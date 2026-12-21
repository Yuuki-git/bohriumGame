"""Standard-library configuration, provenance and safe-path primitives."""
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
    pass


def _pairs(pairs):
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
        object_pairs_hook=_pairs,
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


def within(path, parent):
    try:
        Path(path).resolve().relative_to(Path(parent).resolve())
        return True
    except ValueError:
        return False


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


def number(value, label, minimum=0, maximum=1e12):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise Invalid(label + " must be numeric")
    if not math.isfinite(value) or value < minimum or value > maximum:
        raise Invalid(label + " outside supported range")
    return float(value)


def boolean(value, label):
    if type(value) is not bool:
        raise Invalid(label + " must be boolean")
    return value


def _coerce_bool(value, label):
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        low = value.strip().lower()
        if low in ("true", "yes", "1", "on", "embed", "embedded", "subset", "full", "required"):
            return True
        if low in ("false", "no", "0", "off", "none", "optional"):
            return False
    raise Invalid(label + " must be boolean")


def choice(value, label, values):
    if value not in values:
        raise Invalid(label + " must be one of " + ", ".join(map(str, values)))
    return value


_UNIT_SCALE = {
    "mm": 1.0, "millimeter": 1.0, "millimeters": 1.0, "millimetre": 1.0, "millimetres": 1.0,
    "cm": 10.0, "centimeter": 10.0, "centimeters": 10.0, "centimetre": 10.0, "centimetres": 10.0,
    "in": 25.4, "inch": 25.4, "inches": 25.4,
    "pt": 25.4 / 72.0, "pts": 25.4 / 72.0, "point": 25.4 / 72.0, "points": 25.4 / 72.0,
}


def _parse_size_pair(val, default_unit="mm"):
    """Parse [w, h], {width, height, unit?}, {width_mm, height_mm}, or '90x60mm' -> (w_mm, h_mm)."""
    if isinstance(val, (list, tuple)) and len(val) == 2:
        u = default_unit.lower()
        if u not in _UNIT_SCALE:
            raise Invalid("dimension unit must be mm/cm/in/pt")
        return number(val[0], "width", 0.01, 25000) * _UNIT_SCALE[u], number(val[1], "height", 0.01, 25000) * _UNIT_SCALE[u]
    if isinstance(val, str):
        m = re.fullmatch(r"\s*([0-9]+(?:\.[0-9]+)?)\s*[xX×,]\s*([0-9]+(?:\.[0-9]+)?)\s*([a-zA-Z]*)\s*", val)
        if not m:
            raise Invalid("unrecognized size string: " + val)
        u = (m.group(3) or default_unit).lower()
        if u not in _UNIT_SCALE:
            raise Invalid("dimension unit must be mm/cm/in/pt")
        return float(m.group(1)) * _UNIT_SCALE[u], float(m.group(2)) * _UNIT_SCALE[u]
    if isinstance(val, dict):
        for suffix, u in (("_mm", "mm"), ("_cm", "cm"), ("_in", "in"), ("_inch", "in"), ("_inches", "in")):
            wk, hk = "width" + suffix, "height" + suffix
            if wk in val and hk in val:
                return number(val[wk], wk, 0.01, 25000) * _UNIT_SCALE[u], number(val[hk], hk, 0.01, 25000) * _UNIT_SCALE[u]
        if "width" in val and "height" in val:
            u = str(val.get("unit", val.get("units", default_unit))).strip().lower()
            if u not in _UNIT_SCALE:
                raise Invalid("dimension unit must be mm/cm/in/pt")
            return number(val["width"], "width", 0.01, 25000) * _UNIT_SCALE[u], number(val["height"], "height", 0.01, 25000) * _UNIT_SCALE[u]
        raise Invalid("size object requires width and height")
    raise Invalid("unsupported size specification")


def normalize(raw):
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

    spec = {"file_name": fname, "format": fmt}

    # Physical dimensions: support nested size/dimensions/size_mm/size_cm/size_in and flat width_mm/width_cm/width_in/width+unit
    w_mm = h_mm = None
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
    elif "width_mm" in raw or "height_mm" in raw:
        w_mm = number(take("width_mm", required=True), "width_mm", 0.01, 2500)
        h_mm = number(take("height_mm", required=True), "height_mm", 0.01, 2500)
    elif "width_cm" in raw or "height_cm" in raw:
        w_mm = number(take("width_cm", required=True), "width_cm", 0.001, 250) * 10.0
        h_mm = number(take("height_cm", required=True), "height_cm", 0.001, 250) * 10.0
    elif any(k in raw for k in ("width_in", "height_in", "width_inch", "height_inch", "width_inches", "height_inches")):
        w_mm = number(take("width_in", "width_inch", "width_inches", required=True), "width_in", 0.001, 100) * 25.4
        h_mm = number(take("height_in", "height_inch", "height_inches", required=True), "height_in", 0.001, 100) * 25.4
    elif "width" in raw or "height" in raw:
        u = flat_unit or "mm"
        if u not in _UNIT_SCALE:
            raise Invalid("dimension unit must be mm/cm/in/pt")
        w_mm = number(take("width", required=True), "width", 0.01, 25000) * _UNIT_SCALE[u]
        h_mm = number(take("height", required=True), "height", 0.01, 25000) * _UNIT_SCALE[u]

    if w_mm is not None and h_mm is not None:
        if not (0.5 <= w_mm <= 2500.0 and 0.5 <= h_mm <= 2500.0):
            raise Invalid("physical dimensions outside 0.5..2500 mm safety range")
    spec["width_mm"] = w_mm
    spec["height_mm"] = h_mm
    spec["size_required"] = w_mm is not None and h_mm is not None

    # DPI / resolution
    exact_dpi = take("dpi", "resolution", "resolution_dpi", "target_dpi", "export_dpi", "ppi")
    min_dpi = take("min_dpi", "minimum_dpi", "min_resolution_dpi")
    if exact_dpi is not None:
        dpi_val = number(exact_dpi, "dpi", 10, 4800)
        dpi_req = dpi_val
        dpi_is_min = False
        if min_dpi is not None:
            min_d = number(min_dpi, "min_dpi", 10, 4800)
            dpi_val = max(dpi_val, min_d)
            dpi_req = max(dpi_req, min_d)
    elif min_dpi is not None:
        dpi_val = number(min_dpi, "min_dpi", 10, 4800)
        dpi_req = dpi_val
        dpi_is_min = True
    else:
        dpi_val = 300.0
        dpi_req = None
        dpi_is_min = False

    if w_mm is not None and h_mm is not None:
        if w_mm * h_mm / 25.4 ** 2 * dpi_val ** 2 > 100_000_000:
            raise Invalid("canvas exceeds 100 million native pixels")
    spec["dpi"] = dpi_val
    spec["dpi_required"] = dpi_req
    spec["dpi_is_min"] = dpi_is_min

    # Color mode
    raw_color = take("color_mode", "color_space", "colorspace", "colour_mode", "colour_space", "mode", convert=enum_text)
    if raw_color is not None:
        color = {
            "SRGB": "RGB", "GRAYSCALE": "L", "GREYSCALE": "L",
            "GRAY": "L", "GREY": "L", "MONO": "L", "MONOCHROME": "L",
        }.get(raw_color, raw_color)
        spec["color_mode"] = choice(color, "color_mode", ("RGB", "RGBA", "CMYK", "L"))
        spec["color_mode_required"] = spec["color_mode"]
    else:
        spec["color_mode"] = "RGB"
        spec["color_mode_required"] = None

    # Compression
    raw_comp = take("compression", "tiff_compression", "compress",
                    convert=lambda x: "NONE" if x in (None, False) else enum_text(x))
    cmap = {
        "NONE": "none", "UNCOMPRESSED": "none", "RAW": "none",
        "LZW": "lzw", "TIFF_LZW": "lzw",
        "ZIP": "deflate", "DEFLATE": "deflate", "FLATE": "deflate", "FLATEDECODE": "deflate",
        "TIFF_ADOBE_DEFLATE": "deflate", "ADOBE_DEFLATE": "deflate",
        "PACKBITS": "packbits", "TIFF_PACKBITS": "packbits",
    }
    if raw_comp is not None and raw_comp not in cmap:
        raise Invalid("unsupported compression (no implicit JPEG/lossy export)")
    spec["compression"] = cmap.get(raw_comp)
    if fmt != "TIFF" and spec["compression"] not in (None, "none", "deflate"):
        raise Invalid("LZW/PackBits supported only for TIFF")

    # Transparency
    def _parse_trans(val):
        if isinstance(val, bool):
            return "preserve" if val else "flatten"
        if isinstance(val, str):
            low = val.strip().lower()
            if low in ("flatten", "opaque", "none", "no", "false", "disallow", "disallowed", "flat", "off"):
                return "flatten"
            if low in ("allow", "allowed", "optional"):
                return "allow"
            if low in ("preserve", "keep", "yes", "true", "on"):
                return "preserve"
        raise Invalid("transparency must be preserve/allow/flatten/opaque or boolean")

    trans_val = take("transparency", "transparent", "alpha", convert=_parse_trans)
    allow_t = take("allow_transparency")
    flatten_t = take("flatten_transparency")
    if allow_t is not None:
        allow_b = _coerce_bool(allow_t, "allow_transparency")
        cand = "allow" if allow_b else "flatten"
        if trans_val is not None and trans_val != cand and not (trans_val == "preserve" and cand == "allow"):
            raise Invalid("conflicting transparency aliases")
        if trans_val is None:
            trans_val = cand
    if flatten_t is not None:
        flat_b = _coerce_bool(flatten_t, "flatten_transparency")
        cand = "flatten" if flat_b else "allow"
        if trans_val is not None and trans_val != cand and not (trans_val == "preserve" and cand == "allow"):
            raise Invalid("conflicting transparency aliases")
        if trans_val is None:
            trans_val = cand
    spec["transparency"] = trans_val

    # Vector preservation
    pv = take("preserve_vector", "vector", "keep_vector", "require_vector", "vector_only", "vector_primitives")
    spec["preserve_vector"] = _coerce_bool(pv, "preserve_vector") if pv is not None else (fmt != "TIFF")
    if fmt == "TIFF" and spec["preserve_vector"]:
        raise Invalid("TIFF cannot preserve vector primitives")

    spec["layout"] = choice(take("layout", default="auto"), "layout", ("auto", "preserve", "constrained"))

    # Fonts
    raw_font = take("font", "fonts", "typography", default={})
    font = {}
    if isinstance(raw_font, str) and raw_font.strip():
        font["family"] = raw_font.strip()
    elif isinstance(raw_font, list) and raw_font:
        font["families"] = [str(x).strip() for x in raw_font if str(x).strip()]
    elif isinstance(raw_font, dict):
        if "family" in raw_font or "name" in raw_font or "font_family" in raw_font:
            fam = raw_font.get("family", raw_font.get("name", raw_font.get("font_family")))
            if isinstance(fam, list):
                font["families"] = [str(x).strip() for x in fam if str(x).strip()]
            elif isinstance(fam, str) and fam.strip():
                font["family"] = fam.strip()
        if "families" in raw_font and isinstance(raw_font["families"], list):
            font["families"] = [str(x).strip() for x in raw_font["families"] if str(x).strip()]
        for ek in ("embedded", "embed", "embed_fonts", "font_embedding"):
            if ek in raw_font and raw_font[ek] is not None:
                font["embedded"] = _coerce_bool(raw_font[ek], "font.embedded")
                break
        for tk in ("font_type", "type"):
            if tk in raw_font and raw_font[tk] is not None:
                font["font_type"] = raw_font[tk]
                break
        for mk in ("min_size_pt", "min_size", "min_font_size_pt", "min_pt"):
            if mk in raw_font and raw_font[mk] is not None:
                font["min_size_pt"] = number(raw_font[mk], "font.min_size_pt", 0.5, 200)
                break
        for vk in ("vector_text", "editable_text", "editable"):
            if vk in raw_font and raw_font[vk] is not None:
                font["vector_text"] = _coerce_bool(raw_font[vk], "font.vector_text")
                break

    top_fam = take("font_family", "font_families")
    if top_fam is not None:
        if isinstance(top_fam, list):
            font.setdefault("families", [str(x).strip() for x in top_fam if str(x).strip()])
        elif isinstance(top_fam, str) and top_fam.strip():
            font.setdefault("family", top_fam.strip())
    top_emb = take("embed_fonts", "font_embedding")
    if top_emb is not None:
        font.setdefault("embedded", _coerce_bool(top_emb, "embed_fonts"))
    top_ft = take("font_type")
    if top_ft is not None:
        font.setdefault("font_type", top_ft)
    top_min_f = take("min_font_size_pt", "min_font_pt")
    if top_min_f is not None:
        font.setdefault("min_size_pt", number(top_min_f, "min_font_size_pt", 0.5, 200))
    top_vt = take("vector_text", "editable_text")
    if top_vt is not None:
        font.setdefault("vector_text", _coerce_bool(top_vt, "vector_text"))

    if "font_type" in font:
        t = str(font["font_type"]).strip().lower()
        font["font_type"] = choice(
            {"truetype": 42, "type42": 42, "tt": 42, "42": 42, "3": 3, "type3": 3}.get(t),
            "font.font_type",
            (3, 42),
        )
    if "family" in font and not font.get("families"):
        font["families"] = [font["family"]]
    elif "families" in font and "family" not in font and font["families"]:
        font["family"] = font["families"][0]
    spec["font"] = font

    # Line width
    raw_line = take("line_width", default=None)
    lw_from_obj = None
    if isinstance(raw_line, (int, float)) and not isinstance(raw_line, bool):
        lw_from_obj = number(raw_line, "line_width", 0.01, 20)
    elif isinstance(raw_line, dict):
        for lk in ("min_pt", "min", "min_width_pt", "min_linewidth_pt"):
            if lk in raw_line and raw_line[lk] is not None:
                lw_from_obj = number(raw_line[lk], "line_width." + lk, 0.01, 20)
                break
    lw_flat = take("min_line_width_pt", "min_linewidth_pt", "line_width_min_pt", "min_stroke_pt", "min_stroke_width_pt")
    if lw_flat is not None:
        lw_flat = number(lw_flat, "min_line_width_pt", 0.01, 20)
    if lw_flat is not None and lw_from_obj is not None and abs(lw_flat - lw_from_obj) > 1e-9:
        raise Invalid("conflicting line-width aliases")
    spec["min_linewidth_pt"] = lw_flat if lw_flat is not None else lw_from_obj

    # File size limits
    raw_fs = take("file_size", default={})
    size_rule = {}
    if isinstance(raw_fs, (int, float)) and not isinstance(raw_fs, bool):
        size_rule["max_bytes"] = number(raw_fs, "file_size", 0)
    elif isinstance(raw_fs, dict):
        if "min_bytes" in raw_fs and raw_fs["min_bytes"] is not None:
            size_rule["min_bytes"] = number(raw_fs["min_bytes"], "file_size.min_bytes", 0)
        if "max_bytes" in raw_fs and raw_fs["max_bytes"] is not None:
            size_rule["max_bytes"] = number(raw_fs["max_bytes"], "file_size.max_bytes", 0)
        if "max_mb" in raw_fs and raw_fs["max_mb"] is not None:
            size_rule.setdefault("max_bytes", number(raw_fs["max_mb"], "file_size.max_mb", 1e-6) * 1_048_576)
        if "max_kb" in raw_fs and raw_fs["max_kb"] is not None:
            size_rule.setdefault("max_bytes", number(raw_fs["max_kb"], "file_size.max_kb", 1e-6) * 1024)

    maxbytes = take("max_file_size_bytes", "max_size_bytes", "max_bytes")
    maxmb = take("max_file_size_mb", "max_size_mb", "max_mb")
    maxkb = take("max_file_size_kb", "max_size_kb")
    if maxbytes is not None:
        maxbytes = number(maxbytes, "max_file_size_bytes", 0)
    if maxmb is not None:
        mb_bytes = number(maxmb, "max_file_size_mb", 1e-6) * 1_048_576
        if maxbytes is not None and abs(maxbytes - mb_bytes) > 100_000:
            raise Invalid("conflicting size limits")
        maxbytes = mb_bytes if maxbytes is None else maxbytes
    if maxkb is not None:
        kb_bytes = number(maxkb, "max_file_size_kb", 1e-6) * 1024
        maxbytes = kb_bytes if maxbytes is None else min(maxbytes, kb_bytes)
    if maxbytes is not None:
        size_rule["max_bytes"] = maxbytes
    if size_rule.get("min_bytes", 0) > size_rule.get("max_bytes", float("inf")):
        raise Invalid("min_bytes exceeds max_bytes")
    spec["file_size"] = size_rule

    spec["min_image_dpi"] = number(take("min_image_dpi", default=spec["dpi"]), "min_image_dpi", 1, 4800)
    spec["background"] = take("background", default="white")
    if spec["background"] not in ("white", "black") and not re.fullmatch(r"#[0-9a-fA-F]{6}", str(spec["background"])):
        raise Invalid("background must be white/black/#RRGGBB")
    spec["icc_profile"] = take("icc_profile")
    if spec["icc_profile"] is not None and not isinstance(spec["icc_profile"], str):
        raise Invalid("icc_profile must be a path")
    spec["source_requirements"] = take("source_requirements")
    spec["case_id"] = take("case_id", "id", "task_id")
    spec["output_contract"] = take("output_contract")
    for key in ("result_schema", "description", "notes", "title", "journal", "venue", "comments"):
        take(key)

    spec["ignored_keys"] = sorted(set(raw) - used)
    return spec


def check(required, measured, passed, method, reason=None, status=None):
    return {
        "required": required,
        "measured": measured,
        "pass": bool(passed),
        "status": status or ("pass" if passed else "fail"),
        "method": method,
        **({"reason": reason} if reason else {}),
    }


def summarize(report):
    checks = report.get("checks", {})
    report["all_pass"] = bool(checks) and all(item.get("pass") is True for item in checks.values())
    report["failed_checks"] = [name for name, item in checks.items() if item.get("pass") is not True]
    return report
