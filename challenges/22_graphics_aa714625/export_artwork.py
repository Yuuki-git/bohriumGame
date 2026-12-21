#!/usr/bin/env python3
"""Export matplotlib make_figure() to spec-compliant TIFF/PDF/EPS and measure real deliverables."""
import argparse
import ast
import importlib.util
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.dont_write_bytecode = True
if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent))
from artwork_common import (
    Invalid,
    check,
    no_links,
    normalize,
    read_json,
    sha256,
    summarize,
    write_json,
)
from file_probe import ProbeError, inspect as probe_file

VERSION = "2.0.0"
BLOCK_MODULES = {
    "os", "sys", "subprocess", "socket", "ssl", "urllib", "http", "requests",
    "httpx", "aiohttp", "ftplib", "ctypes", "multiprocessing", "threading",
    "importlib", "builtins", "pickle", "shelve", "webbrowser", "shutil",
    "tempfile", "pathlib",
}
BLOCK_CALLS = {
    "eval", "exec", "compile", "__import__", "system", "popen", "spawn", "fork",
    "remove", "unlink", "rmtree", "write_text", "write_bytes", "chmod", "chown",
}
BENIGN_TOP_CALLS = {
    "use", "update", "filterwarnings", "seed", "rc", "rcdefaults",
    "set_theme", "style", "set_style", "set_context", "set_palette", "set",
}

_SANS_HINTS = ("sans", "arial", "helvetica", "calibri", "tahoma", "verdana", "roboto", "lato", "inter", "noto", "liberation", "nimbus", "dejavusans", "segoe", "yahei", "simhei")
_SERIF_HINTS = ("serif", "times", "georgia", "cambria", "garamond", "palatino", "dejavuserif", "simsun", "song")
_MONO_HINTS = ("mono", "courier", "consolas", "menlo", "fira", "dejavusansmono", "sourcecode")


def _norm_font_token(name):
    return re.sub(r"[\s\-_]+", "", str(name)).casefold()


def _font_matches(requested_families, observed_names):
    if not requested_families:
        return True
    if not observed_names:
        return False
    obs_norm = [_norm_font_token(n) for n in observed_names if n]
    for req in requested_families:
        rlow = req.strip().casefold()
        rn = _norm_font_token(req)
        if rlow in ("sans-serif", "sans"):
            if any(any(h in o for h in _SANS_HINTS) for o in obs_norm):
                return True
        elif rlow == "serif":
            if any(any(h in o for h in _SERIF_HINTS) and "sans" not in o for o in obs_norm):
                return True
        elif rlow in ("monospace", "mono"):
            if any(any(h in o for h in _MONO_HINTS) for o in obs_norm):
                return True
        else:
            if any(rn == o or rn in o or o in rn for o in obs_norm):
                return True
    return False


def audit_source(path):
    raw = path.read_bytes()
    if len(raw) > 2_000_000:
        raise Invalid("source exceeds 2 MB")
    try:
        tree = ast.parse(raw.decode("utf-8-sig"), filename=path.name)
    except (UnicodeDecodeError, SyntaxError) as e:
        raise Invalid("source must be valid UTF-8 Python: " + str(e))
    funcs = [n for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == "make_figure"]
    if len(funcs) != 1 or isinstance(funcs[0], ast.AsyncFunctionDef):
        raise Invalid("source must define exactly one synchronous make_figure()")
    fn = funcs[0]
    req_pos = len(fn.args.posonlyargs) + len(fn.args.args) - len(fn.args.defaults)
    req_kw = sum(1 for d in fn.args.kw_defaults if d is None)
    if req_pos > 0 or req_kw > 0:
        raise Invalid("make_figure() must be callable with no required arguments")
    for node in tree.body:
        if not isinstance(node, (ast.Import, ast.ImportFrom, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Assign, ast.AnnAssign, ast.Expr, ast.If)):
            raise Invalid("top-level executable construct refused: " + type(node).__name__)
        if isinstance(node, ast.Expr) and not isinstance(node.value, ast.Constant):
            allowed_expr = False
            if isinstance(node.value, ast.Call):
                fn_node = node.value.func
                if isinstance(fn_node, ast.Attribute) and fn_node.attr in BENIGN_TOP_CALLS:
                    allowed_expr = True
            if not allowed_expr:
                raise Invalid("top-level expressions refused")
    imports = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            names = [a.name.split(".")[0] for a in node.names] if isinstance(node, ast.Import) else [str(node.module or "").split(".")[0]]
            blocked = set(names) & BLOCK_MODULES
            if blocked:
                raise Invalid("restricted import(s): " + ", ".join(sorted(blocked)))
            imports.extend(names)
        if isinstance(node, ast.Call):
            name = node.func.id if isinstance(node.func, ast.Name) else node.func.attr if isinstance(node.func, ast.Attribute) else ""
            if name in BLOCK_CALLS:
                raise Invalid("restricted call: " + name)
            if name == "open" and len(node.args) > 1 and isinstance(node.args[1], ast.Constant) and isinstance(node.args[1].value, str) and any(c in node.args[1].value for c in "wax+"):
                raise Invalid("opening files for write refused")
    return {"sha256": sha256(path), "bytes": len(raw), "make_figure_line": fn.lineno, "imports": sorted(set(imports))}


def _import_pymupdf():
    try:
        import pymupdf
        return pymupdf
    except ImportError:
        import fitz
        return fitz


def _run_worker(source, target, spec):
    with tempfile.TemporaryDirectory(prefix="artwork-export-") as tmp:
        tmp = Path(tmp)
        spec_path = tmp / "spec.json"
        spec_path.write_text(json.dumps(spec, ensure_ascii=False), encoding="utf-8")
        worker = Path(__file__).with_name("export_worker.py").resolve()
        env = {k: v for k, v in os.environ.items() if k.upper() in ("PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP")}
        env.update({
            "MPLCONFIGDIR": str(tmp / "mplconfig"),
            "MPLBACKEND": "Agg",
            "PYTHONDONTWRITEBYTECODE": "1",
            "PYTHONNOUSERSITE": "1",
            "HOME": str(tmp),
            "USERPROFILE": str(tmp),
        })
        proc = subprocess.run(
            [sys.executable, "-I", "-B", str(worker), str(source), str(target), str(spec_path)],
            cwd=tmp, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120,
        )
        lines = [x for x in proc.stdout.splitlines() if x.strip()]
        try:
            data = json.loads(lines[-1]) if lines else {}
        except json.JSONDecodeError:
            data = {}
        if proc.returncode or not data.get("ok"):
            raise Invalid("worker failed: " + str(data.get("error_type", "WorkerError")) + " " + str(data.get("error", "no structured result")))
        return data


def _binding(schema, bindings, contract, report, evidence):
    if bindings is None:
        return None
    from contract_adapter import apply_bindings, validate_schema
    result = apply_bindings(bindings, contract, report, evidence, schema)
    if schema is None:
        raise Invalid("result map supplied but no result schema found in real contract")
    validate_schema(result, schema)
    return result


def _count_chromatic_rgb(text, pat):
    total = 0
    chromatic = 0
    for m in re.finditer(pat, text):
        total += 1
        r, g, b = float(m.group(1)), float(m.group(2)), float(m.group(3))
        if abs(r - g) > 1e-3 or abs(g - b) > 1e-3 or abs(r - b) > 1e-3:
            chromatic += 1
    return total, chromatic


def _parse_eps_fonts(raw_text):
    fonts = []
    # Match TrueType/Type42 or Type3 font definitions emitted by Matplotlib / PostScript
    defined = set(re.findall(r"/FontName\s+/([^\s/\[\]]+)\s+def", raw_text))
    defined.update(re.findall(r"^%%BeginFont:\s*(\S+)", raw_text, re.M))
    defined.update(re.findall(r"^%%BeginResource:\s*font\s+(\S+)", raw_text, re.M))
    ftypes = re.findall(r"/FontType\s+(\d+)\s+def", raw_text)
    has_program = bool(re.search(r"/sfnts\s*\[|%%BeginFont:|/CharProcs\b|definefont\b", raw_text))
    for i, name in enumerate(sorted(defined)):
        clean = re.sub(r"-\d+$", "", name)
        ft = int(ftypes[i]) if i < len(ftypes) else (int(ftypes[0]) if ftypes else None)
        fonts.append({
            "font_name": name,
            "family_token": clean,
            "font_type": ft,
            "embedded": has_program,
        })
    sizes = [float(x) for x in re.findall(r"/[^\s/\[\]]+\s+([0-9]+(?:\.[0-9]+)?)\s+selectfont\b", raw_text)]
    return fonts, sizes


def measure(path, spec, worker, report, keep_qa=False):
    from PIL import Image

    probe = probe_file(path)
    report["file_probe"] = probe
    size = path.stat().st_size
    report["artifact"] = {
        "file_name": path.name,
        "bytes": size,
        "sha256": sha256(path),
        "format": probe["format"],
    }

    def add(name, required, measured, passed, method, reason=None, status=None):
        report["checks"][name] = check(required, measured, passed, method, reason, status)

    ext_ok = path.suffix.lower() in {"TIFF": (".tif", ".tiff"), "PDF": (".pdf",), "EPS": (".eps",)}[spec["format"]]
    add(
        "format",
        spec["format"],
        {"probed_format": probe["format"], "extension": path.suffix.lower(), "extension_matches": ext_ok},
        probe["format"] == spec["format"] and ext_ok,
        "file magic signature, structural probe and basename extension",
    )

    with tempfile.TemporaryDirectory(prefix="artwork-qa-") as tmp_qa:
        qa_dir = (path.parent / ".qa") if keep_qa else Path(tmp_qa)
        qa_dir.mkdir(parents=True, exist_ok=True)
        render = {"performed": False, "pages": 0, "previews": []}
        dims = dpi_meas = colors = compression = alpha = line = None
        fonts_meas = []
        vector_info = None
        fre = spec["font"]
        req_fams = fre.get("families") or ([fre["family"]] if fre.get("family") else [])
        has_text = worker.get("visible_text_count", 0) > 0

        if spec["format"] == "TIFF":
            with Image.open(path) as im:
                im.load()
                pixels = list(im.size)
                mode = im.mode
                tags = im.tag_v2

                def rat(v):
                    return float(v[0]) / float(v[1]) if isinstance(v, tuple) else float(v)

                xr, yr, unit = tags.get(282), tags.get(283), tags.get(296)
                dx = rat(xr) if xr is not None else None
                dy = rat(yr) if yr is not None else None
                fact = 25.4 if unit == 2 else (10.0 if unit == 3 else None)
                dims = {
                    "width_mm": round(pixels[0] * fact / dx, 4) if fact and dx else None,
                    "height_mm": round(pixels[1] * fact / dy, 4) if fact and dy else None,
                    "pixel_width": pixels[0],
                    "pixel_height": pixels[1],
                }
                dpi_meas = {"x": dx, "y": dy, "resolution_unit": unit, "pixel_width": pixels[0], "pixel_height": pixels[1]}
                cmap = {1: "none", 2: "ccitt", 3: "group3", 4: "group4", 5: "lzw", 6: "jpeg", 7: "jpeg", 8: "deflate", 32946: "deflate", 32773: "packbits", 34925: "lzma"}
                compression = cmap.get(tags.get(259), "unknown")
                alpha_ext = im.getchannel("A").getextrema() if "A" in im.getbands() else None
                alpha = {
                    "alpha_channel": "A" in im.getbands(),
                    "alpha_extrema": list(alpha_ext) if alpha_ext else None,
                    "has_nonopaque_pixels": bool(alpha_ext and alpha_ext[0] < 255),
                }
                preview = qa_dir / (path.stem + "-page-1.png")
                (im.convert("RGB") if mode == "CMYK" else im).save(preview, format="PNG")
                preview_hash = sha256(preview)
                render = {
                    "performed": True,
                    "renderer": "Pillow " + Image.__version__,
                    "pages": 1,
                    "previews": [".qa/" + preview.name] if keep_qa else [],
                    "preview_sha256": preview_hash,
                }
                colors = {"sample_mode": mode, "bits_per_sample": tags.get(258), "samples_per_pixel": tags.get(277)}

            add("readable", True, {"readable": True, "rendered": True, "pixel_size": pixels, "mode": mode}, True, "Pillow opened and decoded full TIFF pixel buffer")

            if spec["size_required"]:
                size_tol = max(0.1, 12.7 / spec["dpi"])
                dp = (
                    dims["width_mm"] is not None
                    and dims["height_mm"] is not None
                    and abs(dims["width_mm"] - spec["width_mm"]) <= size_tol
                    and abs(dims["height_mm"] - spec["height_mm"]) <= size_tol
                )
                req_sz = {"width_mm": spec["width_mm"], "height_mm": spec["height_mm"]}
            else:
                dp = dims["width_mm"] is not None and dims["height_mm"] is not None
                req_sz = "native"
            add("physical_size", req_sz, dims, dp, "TIFF decoded pixel dimensions and IFD resolution tags")

            dpi_req = spec["dpi_required"] if spec["dpi_required"] is not None else spec["dpi"]
            tol = max(0.5, dpi_req * 0.002)
            if spec["dpi_is_min"]:
                dpi_ok = dx is not None and dy is not None and unit == 2 and dx + tol >= dpi_req and dy + tol >= dpi_req
            else:
                dpi_ok = dx is not None and dy is not None and unit == 2 and abs(dx - dpi_req) <= tol and abs(dy - dpi_req) <= tol
            embed = worker["embedded_images"]
            embed_ok = all(min(x["effective_dpi_x"], x["effective_dpi_y"]) + 1e-6 >= spec["min_image_dpi"] for x in embed)
            add("dpi", dpi_req, {**dpi_meas, "embedded_images": embed}, dpi_ok and embed_ok, "TIFF IFD X/YResolution, ResolutionUnit=inch, and embedded image PPI")

            cm_ok = spec["color_mode_required"] is None or colors["sample_mode"] == spec["color_mode_required"]
            add("color_mode", spec["color_mode_required"] or "unconstrained", colors, cm_ok, "Pillow decoded actual TIFF sample mode")
            add("compression", spec["compression"], compression, spec["compression"] is None or compression == spec["compression"], "TIFF IFD Compression tag 259")

            if spec["transparency"] in (None, "allow"):
                treq, tp = "unconstrained", True
            elif spec["transparency"] == "preserve":
                treq, tp = "alpha channel retained", alpha["alpha_channel"]
            else:
                treq, tp = "opaque (no non-opaque pixels)", not alpha["has_nonopaque_pixels"]
            add("transparency", treq, alpha, tp, "Pillow decoded TIFF alpha channel extrema")

            fam_ok = _font_matches(req_fams, worker["font_families"]) if (req_fams and has_text) else True
            emb_ok = fre.get("embedded") is not True
            vt_ok = fre.get("vector_text") is not True
            min_f_req = fre.get("min_size_pt")
            f_sizes = worker.get("text_font_sizes", [])
            min_f_meas = min(f_sizes) if f_sizes else None
            min_f_ok = min_f_req is None or (not has_text) or (min_f_meas is not None and min_f_meas + 1e-6 >= min_f_req)
            fonts_meas = {"resolved_families": worker["font_families"], "min_rendered_font_size_pt": min_f_meas, "rasterized": True}
            add("fonts", fre or "unconstrained", fonts_meas, fam_ok and emb_ok and vt_ok and min_f_ok, "Matplotlib rendered font metrics and raster TIFF capability check")

            vector_info = {"preserve_vector": False, "raster_format": True}
            add("vector_primitives", spec["preserve_vector"], vector_info, not spec["preserve_vector"], "TIFF is a raster format")

            linevals = worker["linewidths_after"]
            line = {
                "minimum_artist_linewidth_pt": min(linevals) if linevals else None,
                "stroked_artist_count": len(linevals),
                "effective_min_raster_stroke_px": (min(linevals) * spec["dpi"] / 72.0) if linevals else None,
            }
            lp = spec["min_linewidth_pt"] is None or (bool(linevals) and min(linevals) + 1e-6 >= spec["min_linewidth_pt"])
            add("min_line_width", spec["min_linewidth_pt"], line, lp, "Rendered matplotlib artist stroke widths at target DPI")

        elif spec["format"] == "PDF":
            fitz = _import_pymupdf()
            doc = fitz.open(str(path))
            try:
                if doc.page_count != 1:
                    raise Invalid("expected exactly one PDF page")
                page = doc[0]
                preview = qa_dir / (path.stem + "-page-1.png")
                page.get_pixmap(matrix=fitz.Matrix(1, 1), alpha=False).save(str(preview))
                preview_hash = sha256(preview)
                dims = {
                    "width_mm": round(page.rect.width * 25.4 / 72.0, 4),
                    "height_mm": round(page.rect.height * 25.4 / 72.0, 4),
                    "page_size_pt": [round(page.rect.width, 4), round(page.rect.height, 4)],
                }
                render = {
                    "performed": True,
                    "renderer": "PyMuPDF " + getattr(fitz, "VersionBind", "2"),
                    "pages": doc.page_count,
                    "previews": [".qa/" + preview.name] if keep_qa else [],
                    "preview_sha256": preview_hash,
                }
                add("readable", True, {"readable": True, "rendered": True, "pages": doc.page_count, "preview_sha256": preview_hash}, True, "PyMuPDF reopened PDF, decoded content and rendered page")

                if spec["size_required"]:
                    dp = doc.page_count == 1 and abs(dims["width_mm"] - spec["width_mm"]) <= 0.15 and abs(dims["height_mm"] - spec["height_mm"]) <= 0.15
                    req_sz = {"width_mm": spec["width_mm"], "height_mm": spec["height_mm"]}
                else:
                    dp = doc.page_count == 1 and dims["width_mm"] > 0 and dims["height_mm"] > 0
                    req_sz = "native"
                add("physical_size", req_sz, dims, dp, "PDF MediaBox parsed from actual file via PyMuPDF")

                images = []
                for item in page.get_images(full=True):
                    for rect in page.get_image_rects(item[0]):
                        if rect.width and rect.height:
                            images.append({
                                "pixel_width": item[2],
                                "pixel_height": item[3],
                                "effective_dpi_x": round(item[2] * 72.0 / rect.width, 2),
                                "effective_dpi_y": round(item[3] * 72.0 / rect.height, 2),
                            })
                dpi_meas = {"vector_content": "resolution-independent", "embedded_image_placements": images}
                add("dpi", spec["min_image_dpi"] if spec["dpi_required"] is not None else "vector", dpi_meas,
                    all(min(x["effective_dpi_x"], x["effective_dpi_y"]) + 1e-6 >= spec["min_image_dpi"] for x in images),
                    "PDF vector content is resolution-independent; embedded images measured via page transforms")

                resources = {"DeviceRGB": 0, "DeviceGray": 0, "DeviceCMYK": 0, "rgb_ops": 0, "chromatic_rgb_ops": 0, "gray_ops": 0, "cmyk_ops": 0}
                filters = 0
                alpha_info = {"nonopaque_graphics_state_objects": 0, "transparency_groups_or_soft_masks": 0}
                rgb_pat = r"(?<![\w.])([-+]?(?:\d*\.\d+|\d+))\s+([-+]?(?:\d*\.\d+|\d+))\s+([-+]?(?:\d*\.\d+|\d+))\s+(?:RG|rg)\b"
                for xref in range(1, doc.xref_length()):
                    try:
                        obj = doc.xref_object(xref, compressed=False)
                        stream = doc.xref_stream(xref)
                        raw_txt = obj + "\n" + (stream or b"").decode("latin1", "ignore")
                        resources["DeviceRGB"] += len(re.findall(r"/DeviceRGB\b", raw_txt))
                        resources["DeviceGray"] += len(re.findall(r"/DeviceGray\b", raw_txt))
                        resources["DeviceCMYK"] += len(re.findall(r"/DeviceCMYK\b", raw_txt))
                        rtot, rchr = _count_chromatic_rgb(raw_txt, rgb_pat)
                        resources["rgb_ops"] += rtot
                        resources["chromatic_rgb_ops"] += rchr
                        resources["gray_ops"] += len(re.findall(r"(?<![\w.])[-+]?(?:\d*\.\d+|\d+)\s+(?:G|g)\b", raw_txt))
                        resources["cmyk_ops"] += len(re.findall(r"(?<![\w.])[-+]?(?:\d*\.\d+|\d+)(?:\s+[-+]?(?:\d*\.\d+|\d+)){3}\s+(?:K|k)\b", raw_txt))
                        if any(x in obj for x in ("/FlateDecode", "/LZWDecode", "/DCTDecode", "/JPXDecode", "/CCITTFaxDecode")):
                            filters += 1
                        for am in re.finditer(r"/(?:ca|CA)\s+([0-9]*\.?[0-9]+)(?:\s|/|>>)", obj):
                            aval = float(am.group(1))
                            if 0.0 < aval < 1.0:
                                alpha_info["nonopaque_graphics_state_objects"] += 1
                        if "/SMask" in obj or "/Transparency" in obj:
                            alpha_info["transparency_groups_or_soft_masks"] += 1
                    except Exception:
                        pass
                colors = resources
                if spec["color_mode_required"] is None or spec["color_mode_required"] == "RGB":
                    colorpass = not colors["DeviceCMYK"] and not colors["cmyk_ops"]
                elif spec["color_mode_required"] == "L":
                    colorpass = not colors["DeviceCMYK"] and not colors["cmyk_ops"] and colors["chromatic_rgb_ops"] == 0
                else:
                    colorpass = False
                add("color_mode", spec["color_mode_required"] or "RGB", colors, colorpass, "parsed PDF resource dictionaries and content streams")

                compression = {"compressed_stream_objects": filters, "image_placements": len(images)}
                cp = spec["compression"] is None or (spec["compression"] == "deflate" and filters > 0) or (spec["compression"] == "none" and filters == 0)
                add("compression", spec["compression"], compression, cp, "actual PDF stream filter inspection")

                pdf_fonts = []
                for item in page.get_fonts(full=True):
                    try:
                        _, _, _, data = doc.extract_font(item[0])
                        pdf_fonts.append({
                            "basefont": item[3],
                            "subtype": item[2],
                            "encoding": item[4],
                            "embedded_program_bytes": len(data or b""),
                            "embedded": bool(data),
                        })
                    except Exception:
                        pdf_fonts.append({"basefont": item[3], "subtype": item[2], "embedded_program_bytes": 0, "embedded": False})
                pdf_text = page.get_text("text").strip()
                pdf_font_names = [re.sub(r"^[A-Z]{6}\+", "", x["basefont"]) for x in pdf_fonts]
                span_sizes = [float(s.get("size", 0)) for blk in page.get_text("dict").get("blocks", []) for ln in blk.get("lines", []) for s in ln.get("spans", []) if s.get("text", "").strip()]
                fam_ok = (not req_fams) or (not has_text) or _font_matches(req_fams, pdf_font_names + worker["font_families"])
                emb_ok = fre.get("embedded") is None or (not has_text) or (bool(pdf_fonts) and all(x["embedded"] for x in pdf_fonts) == fre["embedded"])
                ft_req = fre.get("font_type")
                ft_ok = ft_req is None or (not has_text) or (bool(pdf_fonts) and all((ft_req == 42 and "Type3" not in x["subtype"]) or (ft_req == 3 and "Type3" in x["subtype"]) for x in pdf_fonts))
                vt_ok = (fre.get("vector_text") is not True) or (not has_text) or bool(pdf_text)
                min_f_req = fre.get("min_size_pt")
                min_f_meas = min(span_sizes) if span_sizes else None
                min_f_ok = min_f_req is None or (not has_text) or (min_f_meas is not None and min_f_meas + 0.05 >= min_f_req)
                fonts_meas = {
                    "resolved_families": worker["font_families"],
                    "pdf_fonts": pdf_fonts,
                    "extracted_text_chars": len(pdf_text),
                    "min_text_span_pt": round(min_f_meas, 3) if min_f_meas is not None else None,
                }
                add("fonts", fre or "unconstrained", fonts_meas, fam_ok and emb_ok and ft_ok and vt_ok and min_f_ok, "PyMuPDF extract_font program bytes, PDF text layer and span sizes")

                drawings = page.get_drawings()
                vector_info = {"preserve_vector": spec["preserve_vector"], "drawing_count": len(drawings), "text_chars": len(pdf_text)}
                add("vector_primitives", spec["preserve_vector"], vector_info, (not spec["preserve_vector"]) or len(drawings) > 0, "PyMuPDF parsed actual vector path drawings from PDF")

                alpha_info["has_transparency"] = any(alpha_info.values())
                alpha = alpha_info
                if spec["transparency"] in (None, "allow"):
                    treq, tp = "unconstrained", True
                elif spec["transparency"] == "preserve":
                    treq, tp = "transparency allowed/preserved", True
                else:
                    treq, tp = "no transparency objects (flattened)", not alpha_info["has_transparency"]
                add("transparency", treq, alpha_info, tp, "PDF ExtGState alpha, soft masks and transparency groups")

                widths = [float(d["width"]) for d in drawings if d.get("color") is not None and d.get("width") is not None and float(d["width"]) > 0 and d.get("items")]
                line = {"minimum_pdf_path_width_pt": round(min(widths), 4) if widths else None, "stroked_path_count": len(widths)}
                lp = spec["min_linewidth_pt"] is None or (bool(widths) and min(widths) + 1e-4 >= spec["min_linewidth_pt"])
                add("min_line_width", spec["min_linewidth_pt"], line, lp, "PyMuPDF parsed actual stroked vector path widths from PDF")
            finally:
                doc.close()

        else:  # EPS
            raw_bytes = path.read_bytes()
            raw_txt = raw_bytes[:min(size, 4_000_000)].decode("latin1", "replace")
            bb = probe.get("hires_bounding_box_points") or probe["bounding_box_points"]
            used_hires = probe.get("hires_bounding_box_points") is not None
            dims = {
                "width_mm": round((bb[2] - bb[0]) * 25.4 / 72.0, 4),
                "height_mm": round((bb[3] - bb[1]) * 25.4 / 72.0, 4),
                "bounding_box_points": probe["bounding_box_points"],
                "hires_bounding_box_points": probe.get("hires_bounding_box_points"),
            }
            gs = shutil.which("gswin64c") or shutil.which("gs")
            gs_rendered = False
            if gs:
                try:
                    preview = qa_dir / (path.stem + "-page-1.png")
                    gsp = subprocess.run(
                        [gs, "-dSAFER", "-dBATCH", "-dNOPAUSE", "-dEPSCrop", "-sDEVICE=png16m", "-r100", f"-sOutputFile={preview}", str(path)],
                        capture_output=True, timeout=30,
                    )
                    if gsp.returncode == 0 and preview.is_file() and preview.stat().st_size > 0:
                        gs_rendered = True
                        render = {
                            "performed": True,
                            "renderer": Path(gs).name,
                            "pages": 1,
                            "previews": [".qa/" + preview.name] if keep_qa else [],
                            "preview_sha256": sha256(preview),
                        }
                except Exception:
                    gs_rendered = False

            vector_ops = len(re.findall(r"\b(?:stroke|fill|eofill|ce|boxfill|lineto|moveto|curveto)\b", raw_txt))
            eps_ok = bool(probe.get("has_terminator", True)) and vector_ops > 0
            add(
                "readable",
                True,
                {"readable": eps_ok, "dsc_valid": True, "has_terminator": bool(probe.get("has_terminator", True)), "vector_ops": vector_ops, "ghostscript_rendered": gs_rendered},
                eps_ok,
                "EPS DSC header, BoundingBox, PostScript drawing operators and page terminator" + (" + Ghostscript render" if gs_rendered else ""),
            )

            if spec["size_required"]:
                eps_tol = 0.15 if used_hires else 0.4
                dp = abs(dims["width_mm"] - spec["width_mm"]) <= eps_tol and abs(dims["height_mm"] - spec["height_mm"]) <= eps_tol
                req_sz = {"width_mm": spec["width_mm"], "height_mm": spec["height_mm"]}
            else:
                dp = dims["width_mm"] > 0 and dims["height_mm"] > 0
                req_sz = "native"
            add("physical_size", req_sz, dims, dp, "EPS HiResBoundingBox/BoundingBox points converted to mm")

            images = worker["embedded_images"]
            dpi_meas = {"vector_content": "resolution-independent", "embedded_images": images}
            add("dpi", spec["min_image_dpi"] if spec["dpi_required"] is not None else "vector", dpi_meas,
                all(min(x["effective_dpi_x"], x["effective_dpi_y"]) + 1e-6 >= spec["min_image_dpi"] for x in images),
                "EPS vector content is resolution-independent; embedded images measured from placements")

            rgb_tot, rgb_chr = _count_chromatic_rgb(
                raw_txt, r"(?<![\w.])([-+]?(?:\d*\.\d+|\d+))\s+([-+]?(?:\d*\.\d+|\d+))\s+([-+]?(?:\d*\.\d+|\d+))\s+setrgbcolor\b"
            )
            colors = {
                "rgbcolor_commands": rgb_tot,
                "chromatic_rgbcolor_commands": rgb_chr,
                "cmykcolor_commands": len(re.findall(r"\bsetcmykcolor\b", raw_txt)),
                "setgray_commands": len(re.findall(r"\bsetgray\b", raw_txt)),
            }
            if spec["color_mode_required"] is None or spec["color_mode_required"] == "RGB":
                colorpass = colors["cmykcolor_commands"] == 0
            elif spec["color_mode_required"] == "L":
                colorpass = colors["cmykcolor_commands"] == 0 and colors["chromatic_rgbcolor_commands"] == 0
            else:
                colorpass = False
            add("color_mode", spec["color_mode_required"] or "RGB", colors, colorpass, "PostScript color operators parsed from actual EPS file")

            compression = {"document_stream_compression": "ASCII PostScript"}
            add("compression", spec["compression"], compression, spec["compression"] in (None, "none"), "EPS ASCII PostScript structure")

            eps_fonts, eps_sizes = _parse_eps_fonts(raw_txt)
            eps_font_names = [f["family_token"] for f in eps_fonts]
            fam_ok = (not req_fams) or (not has_text) or _font_matches(req_fams, eps_font_names + worker["font_families"])
            emb_ok = fre.get("embedded") is None or (not has_text) or (bool(eps_fonts) and all(f["embedded"] for f in eps_fonts) == fre["embedded"])
            ft_req = fre.get("font_type")
            ft_ok = ft_req is None or (not has_text) or (bool(eps_fonts) and all(f["font_type"] == ft_req for f in eps_fonts if f["font_type"] is not None))
            vt_ok = (fre.get("vector_text") is not True) or (not has_text) or bool(eps_sizes)
            min_f_req = fre.get("min_size_pt")
            min_f_meas = min(eps_sizes) if eps_sizes else (min(worker["text_font_sizes"]) if worker.get("text_font_sizes") else None)
            min_f_ok = min_f_req is None or (not has_text) or (min_f_meas is not None and min_f_meas + 0.05 >= min_f_req)
            fonts_meas = {
                "resolved_families": worker["font_families"],
                "eps_fonts": eps_fonts,
                "selectfont_count": len(eps_sizes),
                "min_font_size_pt": round(min_f_meas, 3) if min_f_meas is not None else None,
            }
            add("fonts", fre or "unconstrained", fonts_meas, fam_ok and emb_ok and ft_ok and vt_ok and min_f_ok, "Parsed EPS /FontName, /FontType, /sfnts and selectfont operators")

            vector_info = {"preserve_vector": spec["preserve_vector"], "vector_ops": vector_ops}
            add("vector_primitives", spec["preserve_vector"], vector_info, (not spec["preserve_vector"]) or vector_ops > 0, "PostScript vector drawing operators in actual EPS file")

            alpha = {"alpha_operators_present": bool(re.search(r"(?:setopacityalpha|setalpha)\b", raw_txt)), "eps_supports_alpha": False}
            if spec["transparency"] in (None, "allow", "flatten", "opaque"):
                treq, tp = "opaque EPS (no alpha operators)", not alpha["alpha_operators_present"]
            else:
                treq, tp = "preserved transparency", False
            add("transparency", treq, alpha, tp, "EPS PostScript alpha-operator scan")

            widths = [float(x) for x in re.findall(r"(?<![\w.])([-+]?(?:\d*\.\d+|\d+))\s+setlinewidth\b", raw_txt) if float(x) > 0]
            line = {"minimum_eps_setlinewidth_pt": round(min(widths), 4) if widths else None, "stroke_width_command_count": len(widths)}
            lp = spec["min_linewidth_pt"] is None or (bool(widths) and min(widths) + 1e-4 >= spec["min_linewidth_pt"])
            add("min_line_width", spec["min_linewidth_pt"], line, lp, "Actual EPS positive setlinewidth operators")

    lim = spec["file_size"]
    fs_pass = lim.get("min_bytes", 0) <= size <= lim.get("max_bytes", float("inf"))
    add("file_size", lim or "unconstrained", size, fs_pass, "actual filesystem byte length")

    outside = sum(1 for item in worker["text_bounds"] if not item["within_canvas"])
    glyph_warns = worker["glyph_warnings"]
    add(
        "edge_clipping",
        "no text clipped outside canvas and zero missing-glyph warnings",
        {"visible_text_count": len(worker["text_bounds"]), "outside_count": outside, "glyph_warnings": glyph_warns},
        outside == 0 and len(glyph_warns) == 0,
        "Agg renderer text bounding boxes vs exact physical canvas and matplotlib glyph warning capture",
    )

    report["rendering"] = render
    report["measurement"] = {
        "dimensions": dims,
        "resolution": dpi_meas,
        "color": colors,
        "compression": compression,
        "transparency": alpha,
        "fonts": fonts_meas,
        "vector_primitives": vector_info,
        "line_width": line,
        "file_size_bytes": size,
    }
    return probe


def _read_optional_sibling_case(reqpath):
    cand = reqpath.parent / "case.json"
    if cand == reqpath or not cand.is_file():
        return {}
    try:
        obj = read_json(cand)
        return obj if isinstance(obj, dict) else {}
    except Exception:
        return {}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("requirements")
    p.add_argument("plot_script")
    p.add_argument("output_dir")
    p.add_argument("--contract")
    p.add_argument("--result-map")
    p.add_argument("--keep-qa", action="store_true", help="Keep rendered preview PNGs in output_dir/.qa/")
    args = p.parse_args()

    out = Path(args.output_dir).absolute()
    source = Path(args.plot_script).absolute()
    reqpath = Path(args.requirements).absolute()

    report = {
        "schema_version": "preflight-v2",
        "all_pass": False,
        "checks": {},
        "failed_checks": [],
        "ignored_keys": [],
        "artifact": None,
    }
    result = {
        "schema": "local_result_v2",
        "status": "failed",
        "parse_status": "failed",
        "case_status": "blocked",
        "all_pass": False,
        "failed_checks": [],
        "outputs": [],
        "verification": {"status": "blocked", "all_pass": False, "failed_checks": []},
        "missing_information": [],
    }
    can_write = False

    try:
        for path in (out, source, reqpath):
            no_links(path)
        if not source.is_file() or not reqpath.is_file():
            raise Invalid("requirements and plotting source must be existing files")
        if out.resolve() in (source.resolve(), reqpath.resolve()):
            raise Invalid("output_dir cannot alias an input file")
        package = Path(__file__).resolve().parent
        if out.resolve() == package or package in out.resolve().parents:
            raise Invalid("runtime outputs must not enter submission package")

        out.mkdir(parents=True, exist_ok=True)
        if not out.is_dir():
            raise Invalid("output_dir must be a directory")

        raw_req = read_json(reqpath)
        spec = normalize(raw_req)
        report["ignored_keys"] = spec["ignored_keys"]

        target = out / spec["file_name"]
        no_links(target)
        for deliverable in (target, out / "preflight.json", out / "result.json"):
            if deliverable.resolve() in (source.resolve(), reqpath.resolve()):
                raise Invalid("deliverable path collides with an input file")

        source_info = audit_source(source)
        report["input_evidence"] = {
            "requirements_sha256": sha256(reqpath),
            "source_sha256": source_info["sha256"],
            "requirements_file": reqpath.name,
            "source_file": source.name,
            "source_bytes": source_info["bytes"],
            "source_audit": source_info,
        }

        sibling_case = _read_optional_sibling_case(reqpath)
        case_id = spec.get("case_id") or sibling_case.get("case_id")
        if case_id:
            result["case_id"] = case_id
        output_contract = spec.get("output_contract") or sibling_case.get("output_contract")
        if output_contract is not None:
            result["output_contract"] = output_contract

        contract = {}
        schema = None
        bindings = None
        if args.contract:
            contract_path = Path(args.contract).absolute()
            no_links(contract_path)
            if not contract_path.is_file():
                raise Invalid("contract must be an existing file")
            contract = read_json(contract_path)
            report["contract"] = {"provided": True, "sha256": sha256(contract_path), "source_file": contract_path.name}
            from contract_adapter import find_schema
            schema = find_schema(contract)
        else:
            report["contract"] = {"provided": False, "status": "standard-cli"}

        if args.result_map:
            map_path = Path(args.result_map).absolute()
            no_links(map_path)
            if not map_path.is_file():
                raise Invalid("result map must be an existing file")
            bindings = read_json(map_path)
            if not args.contract:
                raise Invalid("--result-map requires --contract")

        if spec["icc_profile"]:
            profile = Path(spec["icc_profile"]).absolute()
            no_links(profile)
            if not profile.is_file():
                raise Invalid("ICC profile must be an existing file")
            profile_bytes = profile.read_bytes()
            if len(profile_bytes) > 8_000_000:
                raise Invalid("ICC profile exceeds 8 MB")
        else:
            profile_bytes = None
            profile = None

        if spec["color_mode"] == "CMYK" and spec["format"] != "TIFF":
            raise Invalid("verified PDF/EPS CMYK vector output is unsupported")
        if spec["format"] in ("PDF", "EPS") and spec["color_mode"] not in ("RGB", "L"):
            raise Invalid("PDF/EPS color mode supports measured RGB or grayscale only")
        if spec["transparency"] == "preserve" and spec["format"] == "EPS":
            raise Invalid("EPS cannot preserve alpha transparency")
        if spec["font"].get("embedded") is True and spec["format"] == "TIFF":
            raise Invalid("raster TIFF cannot embed fonts")
        if spec["transparency"] == "preserve" and spec["format"] == "TIFF" and spec["color_mode"] != "RGBA":
            raise Invalid("preserved TIFF alpha requires RGBA mode")
        if spec["format"] == "PDF" and not (importlib.util.find_spec("pymupdf") or importlib.util.find_spec("fitz")):
            raise Invalid("PDF read/render requires PyMuPDF; package missing")

        worker_spec = {
            "format": spec["format"],
            "width_mm": spec["width_mm"],
            "height_mm": spec["height_mm"],
            "dpi": spec["dpi"],
            "layout": spec["layout"],
            "font_family": spec["font"].get("family"),
            "font_families": spec["font"].get("families", []),
            "min_font_size_pt": spec["font"].get("min_size_pt"),
            "min_linewidth_pt": spec["min_linewidth_pt"],
            "pdf_font_type": spec["font"].get("font_type", 42),
            "ps_font_type": spec["font"].get("font_type", 42),
            "pdf_compression": 0 if spec["compression"] == "none" else 6,
            "transparency": spec["transparency"],
            "color_mode": spec["color_mode"],
            "background": spec["background"],
            "tiff_compression": {"none": "raw", "lzw": "tiff_lzw", "deflate": "tiff_adobe_deflate", "packbits": "packbits"}.get(spec["compression"], "raw"),
            "icc_profile_path": str(profile) if profile_bytes else None,
            "icc_profile_bytes": profile_bytes.hex() if profile_bytes else None,
        }

        can_write = True
        worker = _run_worker(source, target, worker_spec)
        if not target.is_file() or target.stat().st_size == 0:
            raise Invalid("export did not create a nonempty file")

        probe = measure(target, spec, worker, report, keep_qa=args.keep_qa)
        report["artifact"].update({
            "file_name": target.name,
            "bytes": target.stat().st_size,
            "sha256": sha256(target),
            "format": probe["format"],
        })
        report["input_evidence"]["source_executed"] = "make_figure() called once in isolated Python -I -B subprocess"
        report["input_evidence"]["worker_version"] = VERSION

        summarize(report)
        tech_pass = report["all_pass"]

        if args.contract and schema is not None and bindings is not None:
            evidence = {
                "source_executed": True,
                "file_exported": True,
                "checks_pass": tech_pass,
                "contract_valid": True,
                "outputs": [report["artifact"]],
                "all_pass": tech_pass,
                "failed_checks": list(report["failed_checks"]),
            }
            try:
                mapped = _binding(schema, bindings, contract, report, evidence)
                report["checks"]["result_contract"] = check(
                    "real result schema and all required evidence-bound fields",
                    {"validated": True, "fields": sorted(mapped)},
                    True,
                    "runtime JSON Schema subset; explicit source bindings",
                )
                summarize(report)
                result = mapped
            except (Invalid, ValueError, TypeError) as exc:
                report["checks"]["result_contract"] = check(
                    "real result schema", "invalid", False, "runtime schema adapter", str(exc)
                )
                summarize(report)
                result = {
                    "schema": "local_result_v2",
                    "status": "failed",
                    "parse_status": "ok",
                    "case_status": "partial",
                    "all_pass": False,
                    "failed_checks": report["failed_checks"],
                    "outputs": [report["artifact"]],
                    "missing_information": ["Contract mapping failed: " + str(exc)],
                }
        else:
            all_ok = report["all_pass"]
            result = {
                "schema": "local_result_v2",
                "status": "completed" if all_ok else "failed",
                "parse_status": "ok",
                "case_status": "completed" if all_ok else "partial",
                "all_pass": all_ok,
                "failed_checks": report["failed_checks"],
                "ignored_keys": report["ignored_keys"],
                "outputs": [report["artifact"]],
                "artifacts": {
                    "artwork": target.name,
                    "preflight": "preflight.json",
                    "result": "result.json",
                },
                "verification": {
                    "status": "complete" if all_ok else "partial",
                    "all_pass": all_ok,
                    "failed_checks": report["failed_checks"],
                },
            }
            if case_id:
                result["case_id"] = case_id
            if output_contract is not None:
                result["output_contract"] = output_contract

        write_json(out / "preflight.json", report)
        if isinstance(result, dict) and isinstance(result.get("verification"), dict):
            result["verification"]["preflight_sha256"] = sha256(out / "preflight.json")
        write_json(out / "result.json", result)

        print(json.dumps({
            "artifact": target.name,
            "all_pass": report["all_pass"],
            "failed_checks": report["failed_checks"],
        }, ensure_ascii=False))
        return 0 if report["all_pass"] else 2

    except (Invalid, ProbeError, OSError, ValueError, TypeError, KeyError, subprocess.TimeoutExpired) as exc:
        reason = type(exc).__name__ + ": " + str(exc)
        report["fatal_error"] = {"type": type(exc).__name__, "reason": reason[:800]}
        report["checks"]["execution"] = check("real export and measured output", None, False, "runtime", "blocked: " + reason[:700], "blocked")
        summarize(report)
        result["status"] = "failed"
        result["case_status"] = "blocked"
        result["all_pass"] = False
        result["failed_checks"] = report["failed_checks"]
        result.setdefault("missing_information", []).append(reason[:800])
        result["verification"] = {"status": "blocked", "all_pass": False, "failed_checks": report["failed_checks"]}
        if can_write:
            try:
                write_json(out / "preflight.json", report)
                write_json(out / "result.json", result)
            except Exception:
                pass
        print(json.dumps({"error": reason[:800], "all_pass": False}, ensure_ascii=False), file=sys.stderr)
        return 2
    except Exception as exc:
        reason = type(exc).__name__ + ": " + str(exc)
        report["fatal_error"] = {"type": type(exc).__name__, "reason": reason[:800]}
        report["checks"]["execution"] = check("real export and measured output", None, False, "runtime", "unexpected blocker: " + reason[:700], "blocked")
        summarize(report)
        result["status"] = "failed"
        result["case_status"] = "blocked"
        result["all_pass"] = False
        result["failed_checks"] = report["failed_checks"]
        result.setdefault("missing_information", []).append(reason[:800])
        result["verification"] = {"status": "blocked", "all_pass": False, "failed_checks": report["failed_checks"]}
        if can_write:
            try:
                write_json(out / "preflight.json", report)
                write_json(out / "result.json", result)
            except Exception:
                pass
        print(json.dumps({"error": reason[:800], "all_pass": False}, ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
