"""Independent real-file preflight measurement engine for TIFF, PDF, and EPS."""
from __future__ import annotations

import re
import sys
from pathlib import Path

sys.dont_write_bytecode = True

from artwork_common import make_check, summarize
from file_probe import ProbeError, inspect as probe_file


def _import_pymupdf():
    try:
        import pymupdf
        return pymupdf
    except ImportError:
        import fitz
        return fitz


def _fmt_limit(op, value):
    if value is None:
        return "unconstrained"
    f = float(value)
    s = str(int(round(f))) if abs(f - round(f)) < 1e-9 else f"{f:g}"
    return f"{op} {s}"


def _clean_num(value):
    if value is None:
        return None
    f = float(value)
    return int(round(f)) if abs(f - round(f)) < 1e-9 else round(f, 6)


def _probe_tiff(path, spec):
    from PIL import Image

    probe = probe_file(path)
    details = {"file_probe": probe}
    checks = {}

    with Image.open(path) as im:
        n_frames = getattr(im, "n_frames", 1)
        im.load()
        w_px, h_px = im.size
        mode = im.mode
        tags = im.tag_v2

        def _rat(v):
            if v is None:
                return None
            if isinstance(v, tuple) and len(v) == 2:
                return float(v[0]) / float(v[1]) if v[1] else None
            return float(v)

        dx = _rat(tags.get(282))
        dy = _rat(tags.get(283))
        unit = tags.get(296, 2)
        if unit == 3:  # centimeters -> inches
            dx = dx * 2.54 if dx is not None else None
            dy = dy * 2.54 if dy is not None else None
            mm_per_unit = 10.0
            dx_raw = _rat(tags.get(282))
            dy_raw = _rat(tags.get(283))
            w_mm = round(w_px * mm_per_unit / dx_raw, 2) if dx_raw else None
            h_mm = round(h_px * mm_per_unit / dy_raw, 2) if dy_raw else None
        elif unit == 2:  # inches
            w_mm = round(w_px * 25.4 / dx, 2) if dx else None
            h_mm = round(h_px * 25.4 / dy, 2) if dy else None
        else:
            w_mm = None
            h_mm = None

        comp_code = tags.get(259)
        comp_map = {
            1: "none",
            2: "CCITT",
            3: "Group3",
            4: "Group4",
            5: "LZW",
            6: "JPEG",
            7: "JPEG",
            8: "DEFLATE",
            32946: "DEFLATE",
            32773: "PackBits",
            34925: "LZMA",
        }
        comp_label = comp_map.get(comp_code, f"unknown({comp_code})")

        mode_map = {
            "RGB": "RGB",
            "CMYK": "CMYK",
            "L": "Grayscale",
            "1": "Grayscale",
            "RGBA": "RGBA",
            "LA": "Grayscale+Alpha",
        }
        cm_label = mode_map.get(mode, mode)
        has_alpha_band = "A" in im.getbands()
        extra_samples = tags.get(338)
        has_alpha = has_alpha_band or (extra_samples is not None)

    ext_ok = path.suffix.lower() in (".tif", ".tiff")
    fmt_ok = probe["format"] == "TIFF" and ext_ok and n_frames == 1 and w_px > 0 and h_px > 0
    checks["format"] = make_check("TIFF", probe["format"] if n_frames == 1 else f"TIFF ({n_frames} pages)", fmt_ok)

    # Physical width_mm & height_mm
    req_w = spec["width_mm"]
    if req_w is not None:
        w_ok = w_mm is not None and abs(w_mm - req_w) <= 0.5
        checks["width_mm"] = make_check(_clean_num(req_w), w_mm, w_ok)
    else:
        checks["width_mm"] = make_check("native", w_mm, w_mm is not None and w_mm > 0)

    if spec["max_height_mm"] is not None:
        h_ok = h_mm is not None and h_mm <= float(spec["max_height_mm"]) + 0.5
        checks["height_mm"] = make_check(_fmt_limit("<=", spec["max_height_mm"]), h_mm, h_ok)
    elif spec["height_mm"] is not None:
        h_ok = h_mm is not None and abs(h_mm - float(spec["height_mm"])) <= 0.5
        checks["height_mm"] = make_check(_clean_num(spec["height_mm"]), h_mm, h_ok)
    else:
        checks["height_mm"] = make_check("native", h_mm, h_mm is not None and h_mm > 0)

    # DPI (check both resolution tags AND actual pixel count)
    req_dpi = float(spec["dpi"])
    meas_dpi = round(min(dx, dy), 2) if (dx is not None and dy is not None) else None
    dpi_tag_ok = dx is not None and dy is not None and abs(dx - req_dpi) <= 1.0 and abs(dy - req_dpi) <= 1.0
    if req_w is not None:
        expected_w_px = req_w / 25.4 * req_dpi
        px_ok = abs(w_px - expected_w_px) <= max(2.0, 0.5 / 25.4 * req_dpi)
    else:
        px_ok = True
    checks["dpi"] = make_check(_clean_num(req_dpi), _clean_num(meas_dpi) if meas_dpi is not None else None, dpi_tag_ok and px_ok)

    # Color mode
    req_cm = spec["color_mode_required"] or spec["color_mode"]
    checks["color_mode"] = make_check(req_cm, cm_label, cm_label == req_cm)

    # Compression (required whenever specified in req.json, e.g. "LZW")
    if spec["compression"] is not None:
        checks["compression"] = make_check(spec["compression"], comp_label, comp_label.upper() == spec["compression"].upper())

    # Transparency (required whenever transparency_allowed == False)
    if not spec["transparency_allowed"]:
        t_meas = "none" if not has_alpha else f"alpha ({mode})"
        checks["transparency"] = make_check("none", t_meas, not has_alpha)

    details["tiff"] = {
        "pixel_size": [w_px, h_px],
        "n_frames": n_frames,
        "mode": mode,
        "dpi_x": dx,
        "dpi_y": dy,
        "compression": comp_label,
        "has_alpha": has_alpha,
    }
    return checks, details


def _probe_pdf(path, spec, has_text_hint=True):
    fitz = _import_pymupdf()
    probe = probe_file(path)
    details = {"file_probe": probe}
    checks = {}

    doc = fitz.open(str(path))
    try:
        n_pages = doc.page_count
        if n_pages < 1:
            raise ProbeError("PDF has zero pages")
        page = doc[0]
        # Verify page renders cleanly via PyMuPDF
        pix = page.get_pixmap(matrix=fitz.Matrix(1, 1), alpha=False)
        rendered_ok = pix.width > 0 and pix.height > 0

        w_mm = round(float(page.rect.width) * 25.4 / 72.0, 2)
        h_mm = round(float(page.rect.height) * 25.4 / 72.0, 2)

        # Embedded fonts & extractable text
        font_list = page.get_fonts(full=True)
        pdf_fonts = []
        for item in font_list:
            xref = item[0]
            ext_type = item[1]
            subtype = item[2]
            basefont = item[3]
            try:
                _, _, _, fdata = doc.extract_font(xref)
                emb_bytes = len(fdata or b"")
            except Exception:
                emb_bytes = 0
            pdf_fonts.append({
                "basefont": basefont,
                "subtype": subtype,
                "ext": ext_type,
                "embedded": emb_bytes > 0,
                "embedded_bytes": emb_bytes,
            })

        extracted_text = page.get_text("text").strip()

        # Vector drawings & stroked line widths
        drawings = page.get_drawings()
        stroked_widths = []
        for d in drawings:
            if d.get("color") is not None and d.get("width") is not None and d.get("items"):
                w_val = float(d["width"])
                if w_val > 0:
                    stroked_widths.append(w_val)

        # Embedded images & effective DPI
        images = []
        image_smasks = 0
        for item in page.get_images(full=True):
            img_xref, smask_xref, img_w, img_h = item[0], item[1], item[2], item[3]
            if smask_xref and int(smask_xref) > 0:
                image_smasks += 1
            for rect in page.get_image_rects(img_xref):
                if rect.width > 0 and rect.height > 0:
                    eff_x = img_w * 72.0 / float(rect.width)
                    eff_y = img_h * 72.0 / float(rect.height)
                    images.append({
                        "pixel_width": img_w,
                        "pixel_height": img_h,
                        "effective_dpi_x": round(eff_x, 2),
                        "effective_dpi_y": round(eff_y, 2),
                        "min_effective_dpi": round(min(eff_x, eff_y), 2),
                    })

        # Transparency scan across ALL PDF xrefs (ExtGState ca/CA < 1, SMask, Transparency Group)
        alpha_gs_hits = []
        smask_hits = 0
        trans_group_hits = 0
        for xref in range(1, doc.xref_length()):
            try:
                obj = doc.xref_object(xref, compressed=False)
                for am in re.finditer(r"/(ca|CA)\s+([0-9]*\.?[0-9]+)(?:\s|/|>>)", obj):
                    aval = float(am.group(2))
                    if aval < 0.9999:
                        alpha_gs_hits.append((xref, am.group(1), aval))
                if "/SMask" in obj and not re.search(r"/SMask\s+/None\b", obj):
                    smask_hits += 1
                if re.search(r"/S\s+/Transparency\b", obj):
                    trans_group_hits += 1
            except Exception:
                pass
    finally:
        doc.close()

    # Cross-check fonts & transparency with pypdf for double certainty
    pypdf_type3 = False
    try:
        from pypdf import PdfReader

        reader = PdfReader(str(path))
        if len(reader.pages) == 1:
            res = reader.pages[0].get("/Resources")
            if res is not None:
                res_obj = res.get_object()
                fonts_dict = res_obj.get("/Font")
                if fonts_dict is not None:
                    for fref in fonts_dict.get_object().values():
                        fobj = fref.get_object()
                        if str(fobj.get("/Subtype", "")) == "/Type3":
                            pypdf_type3 = True
    except Exception:
        pass

    # Vector integrity check: PDF must have vector drawings (not just a single rasterized full-page image)
    has_vector = len(drawings) > 0
    ext_ok = path.suffix.lower() == ".pdf"
    fmt_ok = probe["format"] == "PDF" and ext_ok and n_pages == 1 and rendered_ok and has_vector
    checks["format"] = make_check("PDF", "PDF" if (n_pages == 1 and rendered_ok) else f"PDF ({n_pages} pages)", fmt_ok)

    # Dimensions
    req_w = spec["width_mm"]
    if req_w is not None:
        checks["width_mm"] = make_check(_clean_num(req_w), w_mm, abs(w_mm - float(req_w)) <= 0.5)
    else:
        checks["width_mm"] = make_check("native", w_mm, w_mm > 0)

    if spec["max_height_mm"] is not None:
        checks["height_mm"] = make_check(_fmt_limit("<=", spec["max_height_mm"]), h_mm, h_mm <= float(spec["max_height_mm"]) + 0.5)
    elif spec["height_mm"] is not None:
        checks["height_mm"] = make_check(_clean_num(spec["height_mm"]), h_mm, abs(h_mm - float(spec["height_mm"])) <= 0.5)
    else:
        checks["height_mm"] = make_check("native", h_mm, h_mm > 0)

    # Fonts
    fonts_req = spec["fonts"] or "embed"
    if fonts_req == "outline":
        no_fonts = len(pdf_fonts) == 0
        no_text = len(extracted_text) == 0
        out_ok = no_fonts and no_text and has_vector
        if out_ok:
            f_meas = "outline"
        else:
            f_meas = f"{len(pdf_fonts)} font(s), {len(extracted_text)} text chars"
        checks["fonts"] = make_check("outline", f_meas, out_ok)
    else:
        has_type3 = pypdf_type3 or any("type3" in f["subtype"].lower() for f in pdf_fonts)
        all_emb = bool(pdf_fonts) and all(f["embedded"] for f in pdf_fonts)
        text_ok = (not has_text_hint) or (len(extracted_text) > 0)
        if not pdf_fonts and not has_text_hint:
            f_meas = "none (no text)"
            f_ok = True
        elif has_type3:
            f_meas = "Type3"
            f_ok = False
        elif not all_emb:
            f_meas = "unembedded" if pdf_fonts else "none"
            f_ok = False
        else:
            exts = {f["ext"].lower() for f in pdf_fonts if f["ext"]}
            subtypes = {f["subtype"] for f in pdf_fonts if f["subtype"]}
            if "ttf" in exts or any("truetype" in s.lower() or "type0" in s.lower() for s in subtypes):
                f_meas = "TrueType"
            elif "cff" in exts or "otf" in exts:
                f_meas = "OpenType/CFF"
            elif any("type1" in s.lower() for s in subtypes):
                f_meas = "Type1"
            else:
                f_meas = ",".join(sorted(subtypes)) or "embedded"
            f_ok = text_ok
        checks["fonts"] = make_check("embed", f_meas, f_ok)

    # Minimum stroked line width (pt)
    min_lw_meas = round(min(stroked_widths), 4) if stroked_widths else None
    req_lw = spec["min_line_width_pt"]
    if req_lw is not None:
        lw_ok = min_lw_meas is None or (min_lw_meas + 1e-4 >= float(req_lw))
        checks["min_line_width_pt"] = make_check(_fmt_limit(">=", req_lw), min_lw_meas, lw_ok)
    else:
        checks["min_line_width_pt"] = make_check("unconstrained", min_lw_meas, True)

    # Embedded raster image effective DPI (included whenever PDF actually contains embedded images)
    if images:
        min_img_dpi = round(min(img["min_effective_dpi"] for img in images), 1)
        req_dpi = float(spec["dpi"])
        checks["dpi"] = make_check(_fmt_limit(">=", req_dpi), min_img_dpi, min_img_dpi >= req_dpi - 1.0)

    # Transparency (required whenever transparency_allowed == False)
    if not spec["transparency_allowed"]:
        has_trans = bool(alpha_gs_hits) or smask_hits > 0 or trans_group_hits > 0 or image_smasks > 0
        if not has_trans:
            t_meas = "none"
        else:
            parts = []
            if alpha_gs_hits:
                parts.append(f"{len(alpha_gs_hits)} alpha ExtGState")
            if smask_hits or image_smasks:
                parts.append(f"{max(smask_hits, image_smasks)} SMask")
            if trans_group_hits:
                parts.append(f"{trans_group_hits} Transparency group")
            t_meas = ", ".join(parts)
        checks["transparency"] = make_check("none", t_meas, not has_trans)

    details["pdf"] = {
        "pages": n_pages,
        "width_mm": w_mm,
        "height_mm": h_mm,
        "fonts": pdf_fonts,
        "extracted_text_chars": len(extracted_text),
        "drawing_count": len(drawings),
        "stroked_count": len(stroked_widths),
        "min_stroked_width_pt": min_lw_meas,
        "embedded_images": images,
        "alpha_gs_count": len(alpha_gs_hits),
        "smask_count": max(smask_hits, image_smasks),
    }
    return checks, details


def _parse_eps_embedded_images(raw_txt):
    """Parse matplotlib EPS `sx sy scale ... W H bits [matrix] ... image/colorimage` placements."""
    images = []
    # Matplotlib emits:
    #   <sx> <sy> scale
    #   /DataString ...
    #   <W> <H> <bits> [ ... ]
    #   ... colorimage | image
    pat = re.compile(
        r"([0-9]+(?:\.[0-9]+)?)\s+([0-9]+(?:\.[0-9]+)?)\s+scale\b[\s\S]{0,250}?"
        r"(\d+)\s+(\d+)\s+\d+\s+\[[^\]]+\][\s\S]{0,160}?\b(?:colorimage|image)\b"
    )
    for m in pat.finditer(raw_txt):
        sx = float(m.group(1))
        sy = float(m.group(2))
        w_px = int(m.group(3))
        h_px = int(m.group(4))
        if sx > 0 and sy > 0 and w_px > 0 and h_px > 0:
            eff_x = w_px * 72.0 / sx
            eff_y = h_px * 72.0 / sy
            images.append({
                "pixel_width": w_px,
                "pixel_height": h_px,
                "effective_dpi_x": round(eff_x, 2),
                "effective_dpi_y": round(eff_y, 2),
                "min_effective_dpi": round(min(eff_x, eff_y), 2),
            })
    return images


def _probe_eps(path, spec, has_text_hint=True):
    probe = probe_file(path)
    details = {"file_probe": probe}
    checks = {}

    raw_bytes = path.read_bytes()
    raw_txt = raw_bytes.decode("latin1", "replace")

    bb = probe.get("hires_bounding_box_points") or probe["bounding_box_points"]
    w_mm = round((bb[2] - bb[0]) * 25.4 / 72.0, 2)
    h_mm = round((bb[3] - bb[1]) * 25.4 / 72.0, 2)

    # Strip embedded font resource payloads and DSC comment lines when scanning drawing/text operators
    body_txt = re.sub(r"%%Begin(?:Font|Resource:\s*font)[\s\S]*?%%End(?:Font|Resource)", "\n", raw_txt)
    body_no_comments = re.sub(r"(?m)^%.*$", "", body_txt)

    vector_ops = len(re.findall(r"\b(?:stroke|fill|eofill|ce|boxfill|lineto|moveto|curveto|l|m|c)\b", body_no_comments))
    pages_m = re.search(r"^%%Pages:\s*(\d+)", raw_txt, re.M)
    n_pages = int(pages_m.group(1)) if pages_m else 1
    ext_ok = path.suffix.lower() == ".eps"
    fmt_ok = probe["format"] == "EPS" and ext_ok and n_pages == 1 and bool(probe.get("has_terminator", True)) and vector_ops > 0
    checks["format"] = make_check("EPS", "EPS" if n_pages == 1 else f"EPS ({n_pages} pages)", fmt_ok)

    # Dimensions
    req_w = spec["width_mm"]
    if req_w is not None:
        checks["width_mm"] = make_check(_clean_num(req_w), w_mm, abs(w_mm - float(req_w)) <= 0.5)
    else:
        checks["width_mm"] = make_check("native", w_mm, w_mm > 0)

    if spec["max_height_mm"] is not None:
        checks["height_mm"] = make_check(_fmt_limit("<=", spec["max_height_mm"]), h_mm, h_mm <= float(spec["max_height_mm"]) + 0.5)
    elif spec["height_mm"] is not None:
        checks["height_mm"] = make_check(_clean_num(spec["height_mm"]), h_mm, abs(h_mm - float(spec["height_mm"])) <= 0.5)
    else:
        checks["height_mm"] = make_check("native", h_mm, h_mm > 0)

    # Fonts (parse actual EPS font definitions & text show operators)
    defined_fonts = set(re.findall(r"/FontName\s+/([^\s/\[\]]+)\s+def", raw_txt))
    defined_fonts.update(re.findall(r"^%%BeginFont:\s*(\S+)", raw_txt, re.M))
    defined_fonts.update(re.findall(r"^%%BeginResource:\s*font\s+(\S+)", raw_txt, re.M))
    font_types = [int(x) for x in re.findall(r"/FontType\s+(\d+)\s+def", raw_txt)]
    has_program = bool(re.search(r"/sfnts\s*\[|%%BeginFont:|/CharProcs\b|definefont\b", raw_txt))
    selectfont_count = len(re.findall(r"\bselectfont\b", body_no_comments))
    findfont_count = len(re.findall(r"\bfindfont\b", body_no_comments))
    show_ops = len(re.findall(r"\b(?:show|glyphshow|ashow|xshow|yshow|xyshow)\b", body_no_comments))

    fonts_req = spec["fonts"] or "embed"
    if fonts_req == "outline":
        no_fonts = len(defined_fonts) == 0 and selectfont_count == 0 and findfont_count == 0 and show_ops == 0
        out_ok = no_fonts and vector_ops > 0
        f_meas = "outline" if out_ok else f"{len(defined_fonts)} font(s), {selectfont_count} selectfont"
        checks["fonts"] = make_check("outline", f_meas, out_ok)
    else:
        has_type3 = 3 in font_types
        if not defined_fonts and not has_text_hint:
            f_meas = "none (no text)"
            f_ok = True
        elif has_type3:
            f_meas = "Type3"
            f_ok = False
        elif not defined_fonts or not has_program:
            f_meas = "unembedded" if defined_fonts else "none"
            f_ok = False
        else:
            if 42 in font_types:
                f_meas = "TrueType"
            elif 1 in font_types:
                f_meas = "Type1"
            else:
                f_meas = "embedded"
            f_ok = (not has_text_hint) or (selectfont_count > 0 or show_ops > 0)
        checks["fonts"] = make_check("embed", f_meas, f_ok)

    # Minimum stroked line width from actual `setlinewidth` operators
    widths = [float(x) for x in re.findall(r"(?<![\w.])([0-9]*\.?[0-9]+)\s+setlinewidth\b", body_no_comments) if float(x) > 0]
    min_lw_meas = round(min(widths), 4) if widths else None
    req_lw = spec["min_line_width_pt"]
    if req_lw is not None:
        lw_ok = min_lw_meas is None or (min_lw_meas + 1e-4 >= float(req_lw))
        checks["min_line_width_pt"] = make_check(_fmt_limit(">=", req_lw), min_lw_meas, lw_ok)
    else:
        checks["min_line_width_pt"] = make_check("unconstrained", min_lw_meas, True)

    # Embedded raster images in EPS (if any)
    images = _parse_eps_embedded_images(body_no_comments)
    if images:
        min_img_dpi = round(min(img["min_effective_dpi"] for img in images), 1)
        req_dpi = float(spec["dpi"])
        checks["dpi"] = make_check(_fmt_limit(">=", req_dpi), min_img_dpi, min_img_dpi >= req_dpi - 1.0)

    # Transparency (EPS does not support alpha; scan for PostScript alpha extensions)
    if not spec["transparency_allowed"]:
        has_alpha_ops = bool(re.search(r"\b(?:\.?setopacityalpha|\.?setshapealpha|setalpha)\b", body_no_comments))
        t_meas = "none" if not has_alpha_ops else "alpha operators present"
        checks["transparency"] = make_check("none", t_meas, not has_alpha_ops)

    details["eps"] = {
        "pages": n_pages,
        "width_mm": w_mm,
        "height_mm": h_mm,
        "defined_fonts": sorted(defined_fonts),
        "font_types": font_types,
        "selectfont_count": selectfont_count,
        "vector_ops": vector_ops,
        "min_setlinewidth_pt": min_lw_meas,
        "embedded_images": images,
    }
    return checks, details


def run_preflight(target_path, spec, has_text_hint=True):
    """Measure the actual file on disk and return (preflight_report, probe_details)."""
    target_path = Path(target_path)
    if not target_path.is_file() or target_path.stat().st_size == 0:
        raise ProbeError("exported file is missing or empty")

    fmt = spec["format"]
    if fmt == "TIFF":
        checks, details = _probe_tiff(target_path, spec)
    elif fmt == "PDF":
        checks, details = _probe_pdf(target_path, spec, has_text_hint=has_text_hint)
    elif fmt == "EPS":
        checks, details = _probe_eps(target_path, spec, has_text_hint=has_text_hint)
    else:
        raise ProbeError("unsupported format: " + str(fmt))

    # File size in MB (1 MB = 1024 * 1024 bytes)
    size_bytes = target_path.stat().st_size
    size_mb = round(size_bytes / 1_048_576.0, 4)
    if size_mb == 0.0 and size_bytes > 0:
        size_mb = round(size_bytes / 1_048_576.0, 6)
    max_mb = spec.get("max_file_size_mb")
    if max_mb is not None:
        fs_ok = (size_bytes / 1_048_576.0) <= float(max_mb)
        checks["file_size_mb"] = make_check(_fmt_limit("<=", max_mb), size_mb, fs_ok)
    else:
        checks["file_size_mb"] = make_check("unconstrained", size_mb, True)

    report = {
        "file": target_path.name,
        "checks": checks,
        "all_pass": False,
    }
    summarize(report)
    details["bytes"] = size_bytes
    return report, details
