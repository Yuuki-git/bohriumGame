"""Standard-library configuration, requirement normalization, and safe-path utilities."""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
import sys
import tempfile
from pathlib import Path

sys.dont_write_bytecode = True


class Invalid(ValueError):
    """Raised on invalid specification, unsafe path, or unrecoverable export error."""


def _no_duplicate_pairs(pairs):
    out = {}
    for key, value in pairs:
        if key in out:
            raise Invalid("duplicate JSON key: " + key)
        out[key] = value
    return out


def read_json(path):
    path = Path(path)
    if path.stat().st_size > 8_000_000:
        raise Invalid("JSON exceeds 8 MB safety limit")
    return json.loads(
        path.read_text(encoding="utf-8-sig"),
        object_pairs_hook=_no_duplicate_pairs,
        parse_constant=lambda value: (_ for _ in ()).throw(Invalid("nonfinite JSON")),
    )


def write_json(path, value):
    path = Path(path)
    no_links(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    fd, name = tempfile.mkstemp(prefix=".json-", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def sha256(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def no_links(path):
    path = Path(os.path.abspath(path))
    if path.is_symlink() or (hasattr(path, "is_junction") and path.is_junction()):
        raise Invalid("symlink/junction path refused")
    return path


def safe_name(name):
    bad = re.search(r'[\/:<>"|?*\x00-\x1f]', name) if isinstance(name, str) else True
    if (
        not isinstance(name, str)
        or not name
        or name != name.strip()
        or len(name) > 180
        or bad
        or name in {".", ".."}
        or name.endswith((".", " "))
        or re.match(r"^(con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\.|$)", name, re.I)
    ):
        raise Invalid("file_name must be a safe simple basename")
    return name


def number(value, label, minimum=0.0, maximum=1e12):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise Invalid(label + " must be numeric")
    if not math.isfinite(value) or value < minimum or value > maximum:
        raise Invalid(label + " outside supported range")
    return float(value)


def _coerce_bool(value, label):
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        low = value.strip().lower()
        if low in ("true", "yes", "1", "on", "allow", "allowed", "preserve"):
            return True
        if low in ("false", "no", "0", "off", "none", "flatten", "opaque", "disallow", "disallowed"):
            return False
    raise Invalid(label + " must be boolean")


_UNIT_TO_MM = {
    "mm": 1.0,
    "millimeter": 1.0,
    "millimeters": 1.0,
    "millimetre": 1.0,
    "millimetres": 1.0,
    "cm": 10.0,
    "centimeter": 10.0,
    "centimeters": 10.0,
    "centimetre": 10.0,
    "centimetres": 10.0,
    "in": 25.4,
    "inch": 25.4,
    "inches": 25.4,
    "pt": 25.4 / 72.0,
    "pts": 25.4 / 72.0,
    "point": 25.4 / 72.0,
    "points": 25.4 / 72.0,
}


def _parse_size_pair(val, default_unit="mm"):
    if isinstance(val, (list, tuple)) and len(val) == 2:
        u = default_unit.lower()
        if u not in _UNIT_TO_MM:
            raise Invalid("dimension unit must be mm/cm/in/pt")
        return (
            number(val[0], "width", 0.01, 25000) * _UNIT_TO_MM[u],
            number(val[1], "height", 0.01, 25000) * _UNIT_TO_MM[u],
        )
    if isinstance(val, str):
        m = re.fullmatch(
            r"\s*([0-9]+(?:\.[0-9]+)?)\s*[xX×,]\s*([0-9]+(?:\.[0-9]+)?)\s*([a-zA-Z]*)\s*",
            val,
        )
        if not m:
            raise Invalid("unrecognized size string: " + val)
        u = (m.group(3) or default_unit).lower()
        if u not in _UNIT_TO_MM:
            raise Invalid("dimension unit must be mm/cm/in/pt")
        return float(m.group(1)) * _UNIT_TO_MM[u], float(m.group(2)) * _UNIT_TO_MM[u]
    if isinstance(val, dict):
        for suffix, u in (("_mm", "mm"), ("_cm", "cm"), ("_in", "in"), ("_inch", "in"), ("_inches", "in")):
            wk, hk = "width" + suffix, "height" + suffix
            if wk in val and hk in val:
                return (
                    number(val[wk], wk, 0.01, 25000) * _UNIT_TO_MM[u],
                    number(val[hk], hk, 0.01, 25000) * _UNIT_TO_MM[u],
                )
        if "width" in val and "height" in val:
            u = str(val.get("unit", val.get("units", default_unit))).strip().lower()
            if u not in _UNIT_TO_MM:
                raise Invalid("dimension unit must be mm/cm/in/pt")
            return (
                number(val["width"], "width", 0.01, 25000) * _UNIT_TO_MM[u],
                number(val["height"], "height", 0.01, 25000) * _UNIT_TO_MM[u],
            )
        raise Invalid("size object requires width and height")
    raise Invalid("unsupported size specification")


def _clean_num_display(val):
    if val is None:
        return None
    f = float(val)
    if abs(f - round(f)) < 1e-9:
        return int(round(f))
    return round(f, 6)


def normalize(raw):
    """Normalize official v2 12-field requirements JSON (plus common aliases)."""
    if not isinstance(raw, dict):
        raise Invalid("requirements must be a JSON object")
    used = set()

    def take(*keys, default=None, required=False, convert=lambda x: x):
        found = [(key, convert(raw[key])) for key in keys if key in raw and raw[key] is not None]
        used.update(key for key in keys if key in raw)
        if not found:
            if required:
                raise Invalid("missing requirement: " + keys[0])
            return default
        if any(value != found[0][1] for _, value in found):
            raise Invalid("conflicting aliases: " + "/".join(keys))
        return found[0][1]

    def enum_text(value):
        if not isinstance(value, str):
            raise Invalid("expected string")
        return value.strip().upper()

    ext_formats = {".tif": "TIFF", ".tiff": "TIFF", ".pdf": "PDF", ".eps": "EPS"}
    default_exts = {"TIFF": ".tif", "PDF": ".pdf", "EPS": ".eps"}

    journal = take("journal", "venue", "title", "description", "notes", "comments")

    raw_fname = take("file_name", "filename", "output_file", "output_name", "output_filename", "target_file", "name")
    raw_fmt = take("format", "file_format", "output_format", "target_format", "type", convert=enum_text)
    if raw_fmt == "TIF":
        raw_fmt = "TIFF"
    elif raw_fmt == "PS":
        raw_fmt = "EPS"

    if raw_fname is None:
        if raw_fmt not in ("TIFF", "PDF", "EPS"):
            raise Invalid("missing requirement: file_name")
        raw_fname = "figure" + default_exts[raw_fmt]
    fname = safe_name(raw_fname)
    ext = Path(fname).suffix.lower()
    if not ext and raw_fmt in default_exts:
        fname = fname + default_exts[raw_fmt]
        ext = default_exts[raw_fmt]
    if ext not in ext_formats:
        raise Invalid("file_name extension must be .tif/.tiff/.pdf/.eps")
    fmt = raw_fmt if raw_fmt is not None else ext_formats[ext]
    if fmt not in ("TIFF", "PDF", "EPS"):
        raise Invalid("format must be TIFF, PDF or EPS")
    if fmt != ext_formats[ext]:
        raise Invalid("format and file_name extension disagree")

    # Dimensions: official v2 uses width_mm + max_height_mm; also support explicit height_mm & size aliases.
    w_mm = None
    h_mm = None
    max_h_mm = None

    size_obj = take("size", "dimensions", "physical_size", "figure_size", "figsize")
    size_mm = take("size_mm")
    size_cm = take("size_cm")
    size_in = take("size_in", "size_inch", "size_inches")
    flat_unit = take("unit", "units", convert=lambda x: str(x).strip().lower())

    if size_mm is not None:
        w_mm, h_mm = _parse_size_pair(size_mm, "mm")
    elif size_cm is not None:
        w_mm, h_mm = _parse_size_pair(size_cm, "cm")
    elif size_in is not None:
        w_mm, h_mm = _parse_size_pair(size_in, "in")
    elif size_obj is not None:
        du = flat_unit or ("in" if "figsize" in raw and "size" not in raw and "dimensions" not in raw else "mm")
        w_mm, h_mm = _parse_size_pair(size_obj, du)
    else:
        raw_w_mm = take("width_mm")
        raw_h_mm = take("height_mm")
        raw_max_h_mm = take("max_height_mm", "max_height")
        raw_w_cm = take("width_cm")
        raw_h_cm = take("height_cm")
        raw_w_in = take("width_in", "width_inch", "width_inches")
        raw_h_in = take("height_in", "height_inch", "height_inches")
        raw_w = take("width")
        raw_h = take("height")

        if raw_w_mm is not None:
            w_mm = number(raw_w_mm, "width_mm", 5.0, 2500.0)
        elif raw_w_cm is not None:
            w_mm = number(raw_w_cm, "width_cm", 0.5, 250.0) * 10.0
        elif raw_w_in is not None:
            w_mm = number(raw_w_in, "width_in", 0.2, 100.0) * 25.4
        elif raw_w is not None:
            u = flat_unit or "mm"
            if u not in _UNIT_TO_MM:
                raise Invalid("dimension unit must be mm/cm/in/pt")
            w_mm = number(raw_w, "width", 0.01, 25000.0) * _UNIT_TO_MM[u]

        if raw_h_mm is not None:
            h_mm = number(raw_h_mm, "height_mm", 5.0, 2500.0)
        elif raw_h_cm is not None:
            h_mm = number(raw_h_cm, "height_cm", 0.5, 250.0) * 10.0
        elif raw_h_in is not None:
            h_mm = number(raw_h_in, "height_in", 0.2, 100.0) * 25.4
        elif raw_h is not None:
            u = flat_unit or "mm"
            if u not in _UNIT_TO_MM:
                raise Invalid("dimension unit must be mm/cm/in/pt")
            h_mm = number(raw_h, "height", 0.01, 25000.0) * _UNIT_TO_MM[u]

        if raw_max_h_mm is not None:
            max_h_mm = number(raw_max_h_mm, "max_height_mm", 5.0, 2500.0)
    if max_h_mm is None:
        raw_max_h_mm2 = take("max_height_mm", "max_height")
        if raw_max_h_mm2 is not None:
            max_h_mm = number(raw_max_h_mm2, "max_height_mm", 5.0, 2500.0)

    # DPI
    raw_dpi = take("dpi", "resolution", "resolution_dpi", "target_dpi", "export_dpi", "ppi")
    raw_min_dpi = take("min_dpi", "minimum_dpi", "min_resolution_dpi")
    if raw_dpi is not None:
        dpi = number(raw_dpi, "dpi", 36.0, 4800.0)
        dpi_required = dpi
    elif raw_min_dpi is not None:
        dpi = number(raw_min_dpi, "min_dpi", 36.0, 4800.0)
        dpi_required = dpi
    else:
        dpi = 300.0
        dpi_required = None

    # Color mode: canonical labels "RGB", "CMYK", "Grayscale", "RGBA"
    raw_color = take("color_mode", "color_space", "colorspace", "colour_mode", "colour_space", "mode", convert=enum_text)
    color_map = {
        "RGB": "RGB",
        "SRGB": "RGB",
        "RGBA": "RGBA",
        "CMYK": "CMYK",
        "GRAYSCALE": "Grayscale",
        "GREYSCALE": "Grayscale",
        "GRAY": "Grayscale",
        "GREY": "Grayscale",
        "L": "Grayscale",
        "MONO": "Grayscale",
        "MONOCHROME": "Grayscale",
    }
    if raw_color is not None:
        if raw_color not in color_map:
            raise Invalid("color_mode must be RGB, CMYK, or Grayscale")
        color_mode = color_map[raw_color]
        color_mode_required = color_mode
    else:
        color_mode = "RGB"
        color_mode_required = None

    # Compression: official v2 uses "LZW" or null for TIFF; also accept DEFLATE/PackBits/none
    raw_comp = take("compression", "tiff_compression", "compress")
    comp_map = {
        "NONE": "none",
        "UNCOMPRESSED": "none",
        "RAW": "none",
        "LZW": "LZW",
        "TIFF_LZW": "LZW",
        "ZIP": "DEFLATE",
        "DEFLATE": "DEFLATE",
        "FLATE": "DEFLATE",
        "TIFF_ADOBE_DEFLATE": "DEFLATE",
        "ADOBE_DEFLATE": "DEFLATE",
        "PACKBITS": "PackBits",
        "TIFF_PACKBITS": "PackBits",
    }
    if raw_comp is None or raw_comp is False:
        compression = None
    elif isinstance(raw_comp, str):
        ck = raw_comp.strip().upper()
        if ck not in comp_map:
            raise Invalid("unsupported compression: " + raw_comp)
        compression = comp_map[ck]
    else:
        raise Invalid("compression must be string or null")

    # Transparency: official v2 uses `transparency_allowed` (bool)
    raw_ta = take("transparency_allowed", "allow_transparency")
    raw_flatten = take("flatten_transparency")
    raw_trans = take("transparency", "transparent", "alpha")
    transparency_allowed = True
    transparency_checked = False
    if raw_ta is not None:
        transparency_allowed = _coerce_bool(raw_ta, "transparency_allowed")
        transparency_checked = True
    elif raw_flatten is not None:
        transparency_allowed = not _coerce_bool(raw_flatten, "flatten_transparency")
        transparency_checked = True
    elif raw_trans is not None:
        if isinstance(raw_trans, bool):
            transparency_allowed = raw_trans
            transparency_checked = True
        elif isinstance(raw_trans, str):
            low = raw_trans.strip().lower()
            if low in ("flatten", "opaque", "none", "no", "false", "disallow", "disallowed", "flat", "off"):
                transparency_allowed = False
                transparency_checked = True
            elif low in ("allow", "allowed", "preserve", "keep", "yes", "true", "on"):
                transparency_allowed = True
                transparency_checked = True
            else:
                raise Invalid("unrecognized transparency value: " + raw_trans)
        else:
            raise Invalid("transparency must be boolean or string")

    # Fonts: official v2 uses "embed", "outline", or null
    raw_fonts = take("fonts", "font", "typography")
    raw_embed = take("embed_fonts", "font_embedding")
    raw_font_family = take("font_family", "font_families")
    raw_min_font_pt = take("min_font_size_pt", "min_font_pt")
    raw_font_type = take("font_type")
    take("vector_text", "editable_text")

    fonts_mode = None  # "embed" | "outline" | None
    font_family = None
    min_font_size_pt = number(raw_min_font_pt, "min_font_size_pt", 0.5, 200.0) if raw_min_font_pt is not None else None

    if isinstance(raw_fonts, str):
        fl = raw_fonts.strip().lower()
        if fl in ("embed", "embedded", "truetype", "type42", "subset", "full"):
            fonts_mode = "embed"
        elif fl in ("outline", "outlines", "path", "paths", "curve", "curves", "convert_to_outlines"):
            fonts_mode = "outline"
        elif fl:
            font_family = raw_fonts.strip()
    elif isinstance(raw_fonts, dict):
        if raw_fonts.get("mode"):
            fm = str(raw_fonts["mode"]).strip().lower()
            if fm in ("embed", "embedded"):
                fonts_mode = "embed"
            elif fm in ("outline", "outlines", "path", "paths", "curves"):
                fonts_mode = "outline"
        if raw_fonts.get("embedded") is True or raw_fonts.get("embed") is True:
            fonts_mode = "embed"
        if raw_fonts.get("family"):
            font_family = str(raw_fonts["family"]).strip()
        if raw_fonts.get("min_size_pt") is not None and min_font_size_pt is None:
            min_font_size_pt = number(raw_fonts["min_size_pt"], "font.min_size_pt", 0.5, 200.0)
    elif isinstance(raw_fonts, list) and raw_fonts:
        font_family = str(raw_fonts[0]).strip()

    if fonts_mode is None and raw_embed is not None:
        fonts_mode = "embed" if _coerce_bool(raw_embed, "embed_fonts") else None
    if fonts_mode is None and fmt in ("PDF", "EPS"):
        fonts_mode = "embed"
    if isinstance(raw_font_family, str) and raw_font_family.strip():
        font_family = raw_font_family.strip()
    elif isinstance(raw_font_family, list) and raw_font_family:
        font_family = str(raw_font_family[0]).strip()

    # Minimum line width (pt)
    raw_lw = take("min_line_width_pt", "min_linewidth_pt", "line_width_min_pt", "min_stroke_pt", "min_stroke_width_pt")
    raw_lw_obj = take("line_width")
    min_lw = None
    if raw_lw is not None:
        min_lw = number(raw_lw, "min_line_width_pt", 0.01, 20.0)
    elif isinstance(raw_lw_obj, (int, float)) and not isinstance(raw_lw_obj, bool):
        min_lw = number(raw_lw_obj, "line_width", 0.01, 20.0)
    elif isinstance(raw_lw_obj, dict):
        for lk in ("min_pt", "min", "min_width_pt", "min_linewidth_pt"):
            if lk in raw_lw_obj and raw_lw_obj[lk] is not None:
                min_lw = number(raw_lw_obj[lk], "line_width." + lk, 0.01, 20.0)
                break

    # Max file size (MB, 1 MB = 1024 * 1024 bytes)
    raw_max_mb = take("max_file_size_mb", "max_size_mb", "max_mb")
    raw_max_bytes = take("max_file_size_bytes", "max_size_bytes", "max_bytes")
    raw_max_kb = take("max_file_size_kb", "max_size_kb")
    raw_fs = take("file_size")
    max_file_size_mb = None
    if raw_max_mb is not None:
        max_file_size_mb = number(raw_max_mb, "max_file_size_mb", 1e-9, 10000.0)
    elif raw_max_bytes is not None:
        max_file_size_mb = number(raw_max_bytes, "max_file_size_bytes", 1.0, 1e12) / 1_048_576.0
    elif raw_max_kb is not None:
        max_file_size_mb = number(raw_max_kb, "max_file_size_kb", 1e-6, 1e9) / 1024.0
    elif isinstance(raw_fs, dict):
        if raw_fs.get("max_mb") is not None:
            max_file_size_mb = number(raw_fs["max_mb"], "file_size.max_mb", 1e-9, 10000.0)
        elif raw_fs.get("max_bytes") is not None:
            max_file_size_mb = number(raw_fs["max_bytes"], "file_size.max_bytes", 1.0, 1e12) / 1_048_576.0

    # Extra metadata / passthrough keys
    case_id = take("case_id", "id", "task_id")
    output_contract = take("output_contract")
    icc_profile = take("icc_profile")
    background = take("background", default="white")
    take("preserve_vector", "vector", "keep_vector", "require_vector", "vector_only", "vector_primitives", "layout", "result_schema", "source_requirements", "min_image_dpi")

    return {
        "journal": journal,
        "file_name": fname,
        "format": fmt,
        "width_mm": w_mm,
        "height_mm": h_mm,
        "max_height_mm": max_h_mm,
        "dpi": dpi,
        "dpi_required": dpi_required,
        "color_mode": color_mode,
        "color_mode_required": color_mode_required,
        "compression": compression,
        "transparency_allowed": transparency_allowed,
        "transparency_checked": transparency_checked,
        "fonts": fonts_mode if fmt in ("PDF", "EPS") else None,
        "font_family": font_family,
        "min_font_size_pt": min_font_size_pt,
        "min_line_width_pt": min_lw if fmt in ("PDF", "EPS") else min_lw,
        "max_file_size_mb": max_file_size_mb,
        "background": background,
        "icc_profile": icc_profile,
        "case_id": case_id,
        "output_contract": output_contract,
        "ignored_keys": sorted(set(raw) - used),
        "raw_display": {
            "width_mm": _clean_num_display(w_mm),
            "height_mm": _clean_num_display(h_mm),
            "max_height_mm": _clean_num_display(max_h_mm),
            "dpi": _clean_num_display(dpi_required if dpi_required is not None else dpi),
            "min_line_width_pt": _clean_num_display(min_lw),
            "max_file_size_mb": _clean_num_display(max_file_size_mb),
        },
    }


def make_check(required, measured, passed):
    return {
        "required": required,
        "measured": measured,
        "pass": bool(passed),
    }


def summarize(report):
    checks = report.get("checks", {})
    report["all_pass"] = bool(checks) and all(item.get("pass") is True for item in checks.values())
    return report
