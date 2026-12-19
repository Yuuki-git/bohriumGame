"""Standard-library configuration, provenance and safe-path primitives."""
from __future__ import annotations
import hashlib, json, math, os, re, tempfile
from pathlib import Path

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
    return json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=_pairs,
                      parse_constant=lambda value: (_ for _ in ()).throw(Invalid("nonfinite JSON")))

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
    for part in (path, *path.parents):
        if part.is_symlink() or (hasattr(part, "is_junction") and part.is_junction()):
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
    if (not isinstance(name, str) or not name or name != name.strip() or len(name) > 180
            or bad or name in {".", ".."} or name.endswith((".", " "))
            or re.match(r"^(con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\.|$)", name, re.I)):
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

def choice(value, label, values):
    if value not in values:
        raise Invalid(label + " must be one of " + ", ".join(map(str, values)))
    return value

def normalize(raw):
    if not isinstance(raw, dict):
        raise Invalid("requirements must be a JSON object")
    used = set()

    def take(*keys, default=None, required=False, convert=lambda x: x):
        found = [(key, convert(raw[key])) for key in keys if key in raw]
        used.update(key for key, _ in found)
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

    spec = {"file_name": safe_name(take("file_name", required=True))}
    ext = Path(spec["file_name"]).suffix.lower()
    ext_formats = {".tif": "TIFF", ".tiff": "TIFF", ".pdf": "PDF", ".eps": "EPS"}
    if ext not in ext_formats:
        raise Invalid("file_name extension must be .tif/.tiff/.pdf/.eps")
    fmt = take("format", "file_format", default=ext_formats[ext], convert=enum_text)
    if fmt == "TIF":
        fmt = "TIFF"
    if fmt != ext_formats[ext]:
        raise Invalid("format and file_name extension disagree")
    spec["format"] = fmt

    size = take("size", "dimensions")
    direct = any(k in raw for k in ("width_mm", "height_mm", "width", "height", "unit", "units"))
    if size is not None and direct:
        raise Invalid("size/dimensions cannot be mixed with flat dimension fields")
    if size is not None:
        if not isinstance(size, dict) or set(size) != {"width", "height", "unit"}:
            raise Invalid("size requires exactly width, height, unit")
        width, height, unit = size["width"], size["height"], size["unit"]
    elif "width_mm" in raw or "height_mm" in raw:
        if any(k in raw for k in ("width", "height", "unit", "units")):
            raise Invalid("conflicting dimension forms")
        width, height, unit = take("width_mm", required=True), take("height_mm", required=True), "mm"
    else:
        width = take("width", required=True)
        height = take("height", required=True)
        unit = take("unit", "units", required=True)
    scale = {"mm": 1.0, "cm": 10.0, "in": 25.4, "inch": 25.4, "inches": 25.4}
    if unit not in scale:
        raise Invalid("dimension unit must be mm/cm/in")
    spec["width_mm"] = number(width, "width", .01, 2500) * scale[unit]
    spec["height_mm"] = number(height, "height", .01, 2500) * scale[unit]
    spec["dpi"] = number(take("dpi", "resolution", "resolution_dpi", required=True), "dpi", 10, 4800)
    if spec["width_mm"] * spec["height_mm"] / 25.4 ** 2 * spec["dpi"] ** 2 > 100_000_000:
        raise Invalid("canvas exceeds 100 million native pixels")

    color = take("color_mode", "color_space", "colour_mode", required=True, convert=enum_text)
    color = {"GRAYSCALE": "L", "GREYSCALE": "L", "GRAY": "L", "GREY": "L"}.get(color, color)
    spec["color_mode"] = choice(color, "color_mode", ("RGB", "RGBA", "CMYK", "L"))
    compression = take("compression", convert=lambda x: "NONE" if x is None else enum_text(x))
    cmap = {"NONE": "none", "UNCOMPRESSED": "none", "RAW": "none", "LZW": "lzw",
            "TIFF_LZW": "lzw", "ZIP": "deflate", "DEFLATE": "deflate", "TIFF_ADOBE_DEFLATE": "deflate",
            "ADOBE_DEFLATE": "deflate", "PACKBITS": "packbits", "TIFF_PACKBITS": "packbits"}
    if compression is not None and compression not in cmap:
        raise Invalid("unsupported compression (no implicit JPEG/lossy export)")
    spec["compression"] = cmap.get(compression)
    if fmt != "TIFF" and spec["compression"] not in (None, "none", "deflate"):
        raise Invalid("LZW/PackBits supported only for TIFF")

    trans = take("transparency", "transparent")
    if type(trans) is bool:
        trans = "preserve" if trans else "opaque"
    spec["transparency"] = choice(trans, "transparency", (None, "preserve", "flatten", "opaque"))
    spec["preserve_vector"] = boolean(take("preserve_vector", "vector", default=fmt != "TIFF"), "preserve_vector")
    if fmt == "TIFF" and spec["preserve_vector"]:
        raise Invalid("TIFF cannot preserve vector primitives")
    spec["layout"] = choice(take("layout", default="preserve"), "layout", ("preserve", "constrained"))

    font = take("font", "fonts", default={})
    if isinstance(font, str):
        font = {"family": font}
    if not isinstance(font, dict) or set(font) - {"family", "embedded", "font_type", "min_size_pt"}:
        raise Invalid("font accepts family, embedded, font_type, min_size_pt only")
    font = dict(font)
    for key, aliases in {"family": ("font_family",), "embedded": ("embed_fonts", "font_embedding"),
                         "font_type": ("font_type",), "min_size_pt": ("min_font_size_pt",)}.items():
        extra = take(*aliases)
        if extra is not None:
            if key in font and font[key] != extra:
                raise Invalid("conflicting font aliases")
            font[key] = extra
    if "family" in font and (not isinstance(font["family"], str) or not font["family"].strip()):
        raise Invalid("font.family must be a nonempty exact family name")
    if "embedded" in font:
        boolean(font["embedded"], "font.embedded")
    if "font_type" in font:
        t = str(font["font_type"]).lower()
        font["font_type"] = choice({"truetype": 42, "type42": 42, "42": 42, "3": 3, "type3": 3}.get(t),
                                   "font.font_type", (3, 42))
    if "min_size_pt" in font:
        font["min_size_pt"] = number(font["min_size_pt"], "font.min_size_pt", .5, 200)
    spec["font"] = font

    line = take("line_width", default={})
    if not isinstance(line, dict) or set(line) - {"min_pt"}:
        raise Invalid("line_width accepts min_pt only")
    lw = take("min_linewidth_pt", "line_width_min_pt")
    if lw is not None and line and lw != line.get("min_pt"):
        raise Invalid("conflicting line-width aliases")
    spec["min_linewidth_pt"] = (number(lw if lw is not None else line["min_pt"], "minimum line width", .01, 20)
                                  if lw is not None or line else None)

    size_rule = take("file_size", default={})
    if not isinstance(size_rule, dict) or set(size_rule) - {"min_bytes", "max_bytes"}:
        raise Invalid("file_size accepts min_bytes/max_bytes")
    maxbytes = take("max_file_size_bytes")
    maxmb = take("max_file_size_mb")
    if maxmb is not None:
        n = number(maxmb, "max_file_size_mb", .000001) * 1_000_000
        if maxbytes is not None and maxbytes != n:
            raise Invalid("conflicting size limits")
        maxbytes = n
    if maxbytes is not None:
        if "max_bytes" in size_rule and size_rule["max_bytes"] != maxbytes:
            raise Invalid("conflicting size limits")
        size_rule = dict(size_rule, max_bytes=maxbytes)
    spec["file_size"] = {k: number(v, "file_size." + k, 0) for k, v in size_rule.items()}
    if spec["file_size"].get("min_bytes", 0) > spec["file_size"].get("max_bytes", float("inf")):
        raise Invalid("min_bytes exceeds max_bytes")
    spec["min_image_dpi"] = number(take("min_image_dpi", default=spec["dpi"]), "min_image_dpi", 1, 4800)
    spec["background"] = take("background", default="white")
    if spec["background"] not in ("white", "black") and not re.fullmatch(r"#[0-9a-fA-F]{6}", str(spec["background"])):
        raise Invalid("background must be white/black/#RRGGBB")
    spec["icc_profile"] = take("icc_profile")
    if spec["icc_profile"] is not None and not isinstance(spec["icc_profile"], str):
        raise Invalid("icc_profile must be a path")
    spec["source_requirements"] = take("source_requirements")
    for key in ("output_contract", "result_schema", "description", "notes"):
        take(key)
    unknown = sorted(set(raw) - used)
    if unknown:
        raise Invalid("unknown requirement keys: " + ", ".join(unknown))
    return spec

def check(required, measured, passed, method, reason=None, status=None):
    return {"required": required, "measured": measured, "pass": bool(passed),
            "status": status or ("pass" if passed else "fail"), "method": method,
            **({"reason": reason} if reason else {})}

def summarize(report):
    checks = report.get("checks", {})
    report["all_pass"] = bool(checks) and all(item.get("pass") is True for item in checks.values())
    report["failed_checks"] = [name for name, item in checks.items() if item.get("pass") is not True]
    return report
