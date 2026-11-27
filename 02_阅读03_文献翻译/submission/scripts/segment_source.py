#!/usr/bin/env python3
"""Stage 2: Layout-aware source extraction and immutable unit segmentation.

Supports PDF (pymupdf -> pdfplumber -> pdftotext -> pypdf with 2-column reading order,
running header/footer removal, hyphenation repair, cross-page stitching, and scanned
page detection), Markdown, plain text, HTML, DOCX, LaTeX, and structured JSON.
"""

from __future__ import annotations

import argparse
import html.parser
import json
import re
import subprocess
import sys
import warnings
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from common import (
    detect_language,
    estimate_tokens,
    extract_polarity_cues,
    extract_protected_tokens,
    normalize_whitespace,
    read_json,
    read_text,
    sha256_file,
    split_sentences,
    utc_now_iso,
    write_json,
)

# Regex patterns for scientific document structure
_HEADING_NUM_RE = re.compile(
    r"^(?:(?:\d+(?:\.\d+){0,3}\.?|[IVXLCDM]+\.)\s+[A-Z\u4e00-\u9fff].{1,110}|"
    r"(?:Abstract|Introduction|Background|Related\s+Work|Materials?\s+and\s+Methods?|"
    r"Experimental(?:\s+Section)?|Methodology|Methods|Results(?:\s+and\s+Discussion)?|"
    r"Discussion|Conclusions?(?:\s+and\s+Outlook)?|Summary|Acknowledgements?|Acknowledgments?|"
    r"Funding|Author\s+Contributions?|Data\s+Availability|References|Supporting\s+Information|"
    r"Supplementary\s+Information|Appendix(?:\s+[A-Z0-9]+)?|"
    r"摘要|引言|绪论|背景|实验部分|材料与方法|研究方法|方法|结果与讨论|结果|讨论|结论|结语|总结|致谢|参考文献|附录))\s*$",
    re.IGNORECASE,
)

_FIG_CAPTION_RE = re.compile(
    r"^(?:(?:Supplementary|Extended\s+Data)\s+)?(?:Fig(?:ure)?\.?|图|附图)\s*[Ss]?\d+[a-zA-Z]?\s*[\.:\-：]?\s*",
    re.IGNORECASE,
)
_TAB_CAPTION_RE = re.compile(
    r"^(?:(?:Supplementary|Extended\s+Data)\s+)?(?:Tab(?:le)?\.?|表|附表)\s*[Ss]?\d+[a-zA-Z]?\s*[\.:\-：]?\s*",
    re.IGNORECASE,
)
_FOOTNOTE_RE = re.compile(r"^(?:\[\^\w+\]:|\*+\s+|\u2020\s+|\u2021\s+|Note:\s*|注[：:]\s*)", re.IGNORECASE)
_REF_ENTRY_RE = re.compile(r"^(?:\[\d+\]|\d+\.\s+[A-Z][\w\-]+,)")
_PAGE_NUM_RE = re.compile(r"^(?:page\s*)?[\-–—]?\s*\d{1,4}\s*(?:/\s*\d{1,4})?\s*[\-–—]?$", re.IGNORECASE)
_KEEP_HYPHEN_PREFIXES = (
    "self", "non", "co", "re", "pre", "post", "sub", "anti", "multi", "cross",
    "two", "three", "four", "high", "low", "well", "ill", "x", "g", "p", "n", "s", "d", "f",
)


def repair_hyphenation(lines: Sequence[str]) -> str:
    """Join wrapped lines while repairing PDF cross-line hyphenation cleanly."""
    cleaned = [ln.strip() for ln in lines if ln and ln.strip()]
    if not cleaned:
        return ""
    out = cleaned[0]
    for nxt in cleaned[1:]:
        if out.endswith("-") and nxt and re.match(r"^[a-z]", nxt):
            # Inspect word before trailing hyphen
            m_prev = re.search(r"([A-Za-z0-9\-]+)-$", out)
            prev_tok = m_prev.group(1) if m_prev else ""
            if "-" in prev_tok or prev_tok.lower() in _KEEP_HYPHEN_PREFIXES:
                out = out + nxt
            else:
                out = out[:-1] + nxt
        elif re.search(r"[\u4e00-\u9fff]$", out) and re.match(r"^[\u4e00-\u9fff]", nxt):
            out = out + nxt
        else:
            out = out + " " + nxt
    return normalize_whitespace(out)


def _import_pymupdf():
    try:
        import pymupdf  # type: ignore
        return pymupdf
    except ImportError:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            import fitz  # type: ignore
            return fitz


def _run_ocr_on_pixmap(pix_bytes: bytes) -> Tuple[str, Optional[float]]:
    """Run OCR on PNG image bytes if pytesseract or tesseract CLI is available."""
    try:
        import io
        from PIL import Image  # type: ignore
        import pytesseract  # type: ignore

        img = Image.open(io.BytesIO(pix_bytes))
        data = pytesseract.image_to_data(img, output_type=pytesseract.Output.DICT)
        words = []
        confs = []
        for txt, conf in zip(data.get("text", []), data.get("conf", [])):
            t = str(txt).strip()
            if t:
                words.append(t)
                try:
                    c = float(conf)
                    if c >= 0:
                        confs.append(c)
                except ValueError:
                    pass
        avg_conf = (sum(confs) / len(confs)) if confs else None
        return " ".join(words).strip(), avg_conf
    except Exception:
        return "", None


def _order_page_blocks_column_aware(
    blocks: List[Dict[str, Any]], page_width: float
) -> Tuple[List[Dict[str, Any]], str]:
    """Sort blocks in natural reading order handling 1-column and 2-column scientific layouts."""
    if not blocks:
        return [], "single_column"

    mid = page_width / 2.0
    margin_tol = page_width * 0.045

    # Classify blocks into full_width / left / right
    left_blocks = []
    right_blocks = []
    for b in blocks:
        x0, y0, x1, y1 = b["bbox"]
        w = max(1.0, x1 - x0)
        if w > page_width * 0.56 or (x0 < mid - margin_tol and x1 > mid + margin_tol):
            b["column"] = "full"
        elif x1 <= mid + page_width * 0.06:
            b["column"] = "left"
            left_blocks.append(b)
        elif x0 >= mid - page_width * 0.06:
            b["column"] = "right"
            right_blocks.append(b)
        else:
            b["column"] = "full"

    # Determine if page truly has 2 vertical columns (handles pages where one column has 1 tall block)
    is_two_col = False
    if len(left_blocks) >= 1 and len(right_blocks) >= 1:
        l_y0, l_y1 = min(b["bbox"][1] for b in left_blocks), max(b["bbox"][3] for b in left_blocks)
        r_y0, r_y1 = min(b["bbox"][1] for b in right_blocks), max(b["bbox"][3] for b in right_blocks)
        overlap = min(l_y1, r_y1) - max(l_y0, r_y0)
        l_max_x = max(b["bbox"][2] for b in left_blocks)
        r_min_x = min(b["bbox"][0] for b in right_blocks)
        gutter = r_min_x - l_max_x
        if overlap > 30 and (gutter >= 8 or (len(left_blocks) >= 2 and len(right_blocks) >= 2)):
            is_two_col = True

    if not is_two_col:
        for b in blocks:
            b["column"] = "single"
        return sorted(blocks, key=lambda b: (round(b["bbox"][1], 1), round(b["bbox"][0], 1))), "single_column"

    # Partition vertically using full-width blocks as horizontal bands
    full_blocks = sorted([b for b in blocks if b["column"] == "full"], key=lambda b: (b["bbox"][1], b["bbox"][0]))
    col_blocks = [b for b in blocks if b["column"] in ("left", "right")]

    ordered: List[Dict[str, Any]] = []
    band_top = -1e9
    for fb in full_blocks:
        fb_top = fb["bbox"][1]
        in_band = [b for b in col_blocks if band_top <= b["bbox"][1] < fb_top]
        left_in = sorted([b for b in in_band if b["column"] == "left"], key=lambda b: (b["bbox"][1], b["bbox"][0]))
        right_in = sorted([b for b in in_band if b["column"] == "right"], key=lambda b: (b["bbox"][1], b["bbox"][0]))
        ordered.extend(left_in)
        ordered.extend(right_in)
        ordered.append(fb)
        band_top = fb_top

    # Remaining column blocks below the last full-width block
    tail = [b for b in col_blocks if b["bbox"][1] >= band_top]
    left_tail = sorted([b for b in tail if b["column"] == "left"], key=lambda b: (b["bbox"][1], b["bbox"][0]))
    right_tail = sorted([b for b in tail if b["column"] == "right"], key=lambda b: (b["bbox"][1], b["bbox"][0]))
    ordered.extend(left_tail)
    ordered.extend(right_tail)
    return ordered, "two_column"


def extract_pdf_pymupdf(path: Path, enable_ocr: bool = False) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """Extract structured blocks from PDF via pymupdf with 2-column & scanned-page handling."""
    pymupdf = _import_pymupdf()
    doc = pymupdf.open(str(path))
    page_count = len(doc)

    raw_pages: List[Dict[str, Any]] = []
    margin_counter: Counter = Counter()

    for idx in range(page_count):
        page = doc[idx]
        pno = idx + 1
        rect = page.rect
        pw, ph = float(rect.width), float(rect.height)
        pdict = page.get_text("dict")
        images = page.get_images(full=True)

        text_blocks: List[Dict[str, Any]] = []
        total_chars = 0
        image_bboxes: List[List[float]] = []

        for blk in pdict.get("blocks", []):
            btype = blk.get("type", 0)
            bbox = [round(float(v), 1) for v in blk.get("bbox", [0, 0, 0, 0])]
            if btype == 1:
                image_bboxes.append(bbox)
                continue
            if btype != 0:
                continue
            lines_text: List[str] = []
            font_sizes: List[float] = []
            bold_chars = 0
            span_chars = 0
            for ln in blk.get("lines", []):
                ln_parts = []
                for sp in ln.get("spans", []):
                    t = sp.get("text", "")
                    if t:
                        ln_parts.append(t)
                        sz = float(sp.get("size", 10.0))
                        font_sizes.append(sz)
                        n_ch = len(t.strip())
                        span_chars += n_ch
                        flags = int(sp.get("flags", 0))
                        fname = str(sp.get("font", "")).lower()
                        if (flags & 16) or ("bold" in fname) or ("heavy" in fname) or ("black" in fname):
                            bold_chars += n_ch
                joined_ln = "".join(ln_parts).strip()
                if joined_ln:
                    lines_text.append(joined_ln)

            text = repair_hyphenation(lines_text)
            if not text:
                continue
            total_chars += len(re.sub(r"\s+", "", text))
            avg_font = round(sum(font_sizes) / len(font_sizes), 2) if font_sizes else 10.0
            max_font = round(max(font_sizes), 2) if font_sizes else 10.0
            is_bold = (bold_chars / max(1, span_chars)) >= 0.6

            # Candidate running header/footer counting
            y0, y1 = bbox[1], bbox[3]
            if (y0 < ph * 0.085 or y1 > ph * 0.915) and len(text) <= 120:
                norm_margin = re.sub(r"\d+", "#", text).strip().lower()
                margin_counter[norm_margin] += 1

            text_blocks.append({
                "page": pno,
                "bbox": bbox,
                "text": text,
                "lines": lines_text,
                "avg_font": avg_font,
                "max_font": max_font,
                "is_bold": is_bold,
                "page_width": pw,
                "page_height": ph,
                "quality_flags": [],
            })

        raw_pages.append({
            "page": pno,
            "width": pw,
            "height": ph,
            "total_chars": total_chars,
            "image_count": max(len(images), len(image_bboxes)),
            "image_bboxes": image_bboxes,
            "blocks": text_blocks,
        })

    # Compute document body median font size for title/heading heuristics
    all_fonts = [b["avg_font"] for pg in raw_pages for b in pg["blocks"] if len(b["text"]) >= 40]
    body_font = sorted(all_fonts)[len(all_fonts) // 2] if all_fonts else 10.0

    # Assemble cleaned, reading-order blocks across pages
    final_blocks: List[Dict[str, Any]] = []
    page_diagnostics: List[Dict[str, Any]] = []
    stripped_headers_footers = 0

    for pg in raw_pages:
        pno = pg["page"]
        pw, ph = pg["width"], pg["height"]

        # Detect scanned / image-only page
        if pg["total_chars"] < 35 and (pg["image_count"] > 0 or page_count > 0):
            ocr_text = ""
            ocr_conf: Optional[float] = None
            if enable_ocr and pg["image_count"] > 0:
                try:
                    pix = doc[pno - 1].get_pixmap(dpi=250)
                    ocr_text, ocr_conf = _run_ocr_on_pixmap(pix.tobytes("png"))
                except Exception:
                    ocr_text = ""

            if ocr_text and len(re.sub(r"\s+", "", ocr_text)) >= 30:
                flags = ["ocr_derived"]
                if ocr_conf is not None and ocr_conf < 75.0:
                    flags.append("ocr_low_confidence")
                final_blocks.append({
                    "page": pno,
                    "bbox": [0.0, 0.0, round(pw, 1), round(ph, 1)],
                    "column": "full",
                    "text": normalize_whitespace(ocr_text),
                    "avg_font": body_font,
                    "max_font": body_font,
                    "is_bold": False,
                    "forced_type": "paragraph",
                    "quality_flags": flags,
                })
                page_diagnostics.append({
                    "page": pno,
                    "layout": "scanned_ocr",
                    "total_chars": pg["total_chars"],
                    "ocr_chars": len(ocr_text),
                    "ocr_confidence": ocr_conf,
                    "image_count": pg["image_count"],
                })
            else:
                final_blocks.append({
                    "page": pno,
                    "bbox": [0.0, 0.0, round(pw, 1), round(ph, 1)],
                    "column": "full",
                    "text": f"[IMAGE_ONLY] Page {pno} contains no extractable text layer (detected {pg['image_count']} raster image(s); {pg['total_chars']} text chars). Manual visual inspection or OCR is required.",
                    "avg_font": body_font,
                    "max_font": body_font,
                    "is_bold": False,
                    "forced_type": "image_only",
                    "quality_flags": ["image_only", "manual_review"],
                })
                page_diagnostics.append({
                    "page": pno,
                    "layout": "image_only",
                    "total_chars": pg["total_chars"],
                    "image_count": pg["image_count"],
                })
            continue

        kept: List[Dict[str, Any]] = []
        for b in pg["blocks"]:
            y0, y1 = b["bbox"][1], b["bbox"][3]
            txt = b["text"]
            in_margin = y0 < ph * 0.085 or y1 > ph * 0.915
            if in_margin and len(txt) <= 120:
                norm_m = re.sub(r"\d+", "#", txt).strip().lower()
                if _PAGE_NUM_RE.match(txt) or (page_count >= 2 and margin_counter[norm_m] >= 2):
                    stripped_headers_footers += 1
                    continue
            kept.append(b)

        ordered, layout_kind = _order_page_blocks_column_aware(kept, pw)
        final_blocks.extend(ordered)
        page_diagnostics.append({
            "page": pno,
            "layout": layout_kind,
            "total_chars": pg["total_chars"],
            "blocks_kept": len(ordered),
            "image_count": pg["image_count"],
        })

    doc.close()
    meta = {
        "backend": "pymupdf",
        "page_count": page_count,
        "body_font_size": body_font,
        "stripped_headers_footers": stripped_headers_footers,
        "page_diagnostics": page_diagnostics,
    }
    return final_blocks, meta


def extract_pdf_fallback(path: Path) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """Fallback PDF extraction: pdfplumber -> pdftotext -> pypdf."""
    # 1. pdfplumber
    try:
        import pdfplumber  # type: ignore

        blocks: List[Dict[str, Any]] = []
        diags: List[Dict[str, Any]] = []
        with pdfplumber.open(str(path)) as pdf:
            for idx, page in enumerate(pdf.pages):
                pno = idx + 1
                txt = page.extract_text() or ""
                if len(re.sub(r"\s+", "", txt)) < 35:
                    blocks.append({
                        "page": pno,
                        "bbox": [0.0, 0.0, float(page.width), float(page.height)],
                        "column": "full",
                        "text": f"[IMAGE_ONLY] Page {pno} contains no extractable text layer (pdfplumber).",
                        "avg_font": 10.0,
                        "max_font": 10.0,
                        "is_bold": False,
                        "forced_type": "image_only",
                        "quality_flags": ["image_only", "manual_review"],
                    })
                    diags.append({"page": pno, "layout": "image_only", "total_chars": len(txt)})
                    continue
                for para in re.split(r"\n\s*\n", txt):
                    cleaned = repair_hyphenation(para.splitlines())
                    if cleaned:
                        blocks.append({
                            "page": pno,
                            "bbox": None,
                            "column": "unknown",
                            "text": cleaned,
                            "avg_font": 10.0,
                            "max_font": 10.0,
                            "is_bold": False,
                            "quality_flags": [],
                        })
                diags.append({"page": pno, "layout": "fallback_pdfplumber", "total_chars": len(txt)})
            return blocks, {"backend": "pdfplumber", "page_count": len(pdf.pages), "body_font_size": 10.0, "page_diagnostics": diags}
    except Exception:
        pass

    # 2. pdftotext CLI
    try:
        proc = subprocess.run(
            ["pdftotext", "-layout", str(path), "-"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=True,
        )
        pages = proc.stdout.split("\x0c")
        if pages and not pages[-1].strip():
            pages = pages[:-1]
        blocks = []
        diags = []
        for idx, ptxt in enumerate(pages):
            pno = idx + 1
            if len(re.sub(r"\s+", "", ptxt)) < 35:
                blocks.append({
                    "page": pno,
                    "bbox": None,
                    "column": "full",
                    "text": f"[IMAGE_ONLY] Page {pno} contains no extractable text layer (pdftotext).",
                    "avg_font": 10.0,
                    "max_font": 10.0,
                    "is_bold": False,
                    "forced_type": "image_only",
                    "quality_flags": ["image_only", "manual_review"],
                })
                diags.append({"page": pno, "layout": "image_only", "total_chars": len(ptxt)})
                continue
            for para in re.split(r"\n\s*\n", ptxt):
                cleaned = repair_hyphenation(para.splitlines())
                if cleaned:
                    blocks.append({
                        "page": pno,
                        "bbox": None,
                        "column": "unknown",
                        "text": cleaned,
                        "avg_font": 10.0,
                        "max_font": 10.0,
                        "is_bold": False,
                        "quality_flags": [],
                    })
            diags.append({"page": pno, "layout": "fallback_pdftotext", "total_chars": len(ptxt)})
        return blocks, {"backend": "pdftotext", "page_count": len(pages), "body_font_size": 10.0, "page_diagnostics": diags}
    except Exception:
        pass

    # 3. pypdf
    from pypdf import PdfReader  # type: ignore

    reader = PdfReader(str(path))
    blocks = []
    diags = []
    for idx, page in enumerate(reader.pages):
        pno = idx + 1
        txt = page.extract_text() or ""
        if len(re.sub(r"\s+", "", txt)) < 35:
            blocks.append({
                "page": pno,
                "bbox": None,
                "column": "full",
                "text": f"[IMAGE_ONLY] Page {pno} contains no extractable text layer (pypdf).",
                "avg_font": 10.0,
                "max_font": 10.0,
                "is_bold": False,
                "forced_type": "image_only",
                "quality_flags": ["image_only", "manual_review"],
            })
            diags.append({"page": pno, "layout": "image_only", "total_chars": len(txt)})
            continue
        for para in re.split(r"\n\s*\n", txt):
            cleaned = repair_hyphenation(para.splitlines())
            if cleaned:
                blocks.append({
                    "page": pno,
                    "bbox": None,
                    "column": "unknown",
                    "text": cleaned,
                    "avg_font": 10.0,
                    "max_font": 10.0,
                    "is_bold": False,
                    "quality_flags": [],
                })
        diags.append({"page": pno, "layout": "fallback_pypdf", "total_chars": len(txt)})
    return blocks, {"backend": "pypdf", "page_count": len(reader.pages), "body_font_size": 10.0, "page_diagnostics": diags}


def extract_markdown_or_text(path: Path) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """Extract structured blocks from Markdown or plain text files preserving headings, tables, equations."""
    raw = read_text(path)
    lines = raw.replace("\r\n", "\n").replace("\r", "\n").split("\n")

    # Skip YAML frontmatter if present
    start_idx = 0
    if lines and lines[0].strip() == "---":
        for i in range(1, min(len(lines), 80)):
            if lines[i].strip() in ("---", "..."):
                start_idx = i + 1
                break

    blocks: List[Dict[str, Any]] = []
    i = start_idx
    n = len(lines)
    seen_h1 = False

    while i < n:
        ln = lines[i]
        stripped = ln.strip()
        if not stripped:
            i += 1
            continue

        # Display math block $$...$$
        if stripped.startswith("$$"):
            start_ln = i + 1
            eq_lines = [stripped]
            if not (len(stripped) > 2 and stripped.endswith("$$")):
                i += 1
                while i < n:
                    eq_lines.append(lines[i].strip())
                    if lines[i].strip().endswith("$$"):
                        break
                    i += 1
            blocks.append({
                "page": 1,
                "line_span": [start_ln, i + 1],
                "text": "\n".join(eq_lines).strip(),
                "forced_type": "equation",
                "quality_flags": [],
            })
            i += 1
            continue

        # Markdown ATX heading
        m_h = re.match(r"^(#{1,6})\s+(.+?)\s*#*\s*$", stripped)
        if m_h:
            level = len(m_h.group(1))
            htext = m_h.group(2).strip()
            ftype = "title" if (level == 1 and not seen_h1) else "heading"
            if level == 1:
                seen_h1 = True
            blocks.append({
                "page": 1,
                "line_span": [i + 1, i + 1],
                "text": htext,
                "heading_level": level,
                "forced_type": ftype,
                "quality_flags": [],
            })
            i += 1
            continue

        # Markdown pipe table
        if stripped.startswith("|") and stripped.endswith("|") and i + 1 < n and re.match(r"^\|[\s:\-\|]+\|$", lines[i + 1].strip()):
            hdr_line = i + 1
            blocks.append({
                "page": 1,
                "line_span": [hdr_line, hdr_line],
                "text": stripped,
                "forced_type": "table_header",
                "quality_flags": [],
            })
            i += 2  # skip separator row
            while i < n and lines[i].strip().startswith("|") and lines[i].strip().endswith("|"):
                blocks.append({
                    "page": 1,
                    "line_span": [i + 1, i + 1],
                    "text": lines[i].strip(),
                    "forced_type": "table_row",
                    "quality_flags": [],
                })
                i += 1
            continue

        # Footnote line
        if _FOOTNOTE_RE.match(stripped):
            start_ln = i + 1
            fn_lines = [stripped]
            i += 1
            while i < n and lines[i].startswith("  ") and lines[i].strip():
                fn_lines.append(lines[i].strip())
                i += 1
            blocks.append({
                "page": 1,
                "line_span": [start_ln, i],
                "text": normalize_whitespace(" ".join(fn_lines)),
                "forced_type": "footnote",
                "quality_flags": [],
            })
            continue

        # Regular paragraph (accumulate until blank line or structural break)
        start_ln = i + 1
        para_lines = [stripped]
        i += 1
        while i < n:
            nxt = lines[i].strip()
            if not nxt:
                break
            if nxt.startswith("#") or nxt.startswith("$$") or _FOOTNOTE_RE.match(nxt):
                break
            if nxt.startswith("|") and nxt.endswith("|"):
                break
            if _REF_ENTRY_RE.match(nxt) and _REF_ENTRY_RE.match(para_lines[0]):
                break
            para_lines.append(nxt)
            i += 1
        blocks.append({
            "page": 1,
            "line_span": [start_ln, i],
            "text": repair_hyphenation(para_lines),
            "quality_flags": [],
        })

    return blocks, {"backend": "markdown_text", "page_count": 1, "body_font_size": 10.0, "page_diagnostics": []}


def extract_docx(path: Path) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """Extract paragraphs and tables in document order from a .docx file."""
    import docx  # type: ignore
    from docx.oxml.table import CT_Tbl  # type: ignore
    from docx.oxml.text.paragraph import CT_P  # type: ignore
    from docx.table import Table  # type: ignore
    from docx.text.paragraph import Paragraph  # type: ignore

    document = docx.Document(str(path))
    blocks: List[Dict[str, Any]] = []
    idx_counter = 0
    seen_title = False

    for child in document.element.body.iterchildren():
        if isinstance(child, CT_P):
            p = Paragraph(child, document)
            txt = normalize_whitespace(p.text)
            if not txt:
                continue
            idx_counter += 1
            style_name = (p.style.name or "").lower() if p.style else ""
            ftype = None
            hlevel = None
            if "title" in style_name and not seen_title:
                ftype = "title"
                seen_title = True
            elif style_name.startswith("heading"):
                ftype = "heading"
                m = re.search(r"(\d+)", style_name)
                hlevel = int(m.group(1)) if m else 2
            blocks.append({
                "page": 1,
                "line_span": [idx_counter, idx_counter],
                "text": txt,
                "forced_type": ftype,
                "heading_level": hlevel,
                "quality_flags": [],
            })
        elif isinstance(child, CT_Tbl):
            tbl = Table(child, document)
            for r_i, row in enumerate(tbl.rows):
                cells = [normalize_whitespace(c.text) for c in row.cells]
                if not any(cells):
                    continue
                idx_counter += 1
                row_text = "| " + " | ".join(cells) + " |"
                blocks.append({
                    "page": 1,
                    "line_span": [idx_counter, idx_counter],
                    "text": row_text,
                    "forced_type": "table_header" if r_i == 0 else "table_row",
                    "quality_flags": [],
                })

    return blocks, {"backend": "python-docx", "page_count": 1, "body_font_size": 10.0, "page_diagnostics": []}


class _SimpleHTMLBlockParser(html.parser.HTMLParser):
    BLOCK_TAGS = {"h1", "h2", "h3", "h4", "h5", "h6", "p", "figcaption", "caption", "tr", "li"}

    def __init__(self) -> None:
        super().__init__()
        self.blocks: List[Dict[str, Any]] = []
        self._stack: List[str] = []
        self._buf: List[str] = []
        self._skip = False
        self._row_cells: List[str] = []
        self._in_cell = False
        self._cell_buf: List[str] = []
        self._is_header_row = False

    def handle_starttag(self, tag: str, attrs: List[Tuple[str, Optional[str]]]) -> None:
        tag = tag.lower()
        if tag in ("script", "style", "noscript"):
            self._skip = True
            return
        if tag in ("th", "td"):
            self._in_cell = True
            self._cell_buf = []
            if tag == "th":
                self._is_header_row = True
            return
        if tag == "tr":
            self._row_cells = []
            self._is_header_row = False
        if tag in self.BLOCK_TAGS:
            self._stack.append(tag)
            self._buf = []

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if tag in ("script", "style", "noscript"):
            self._skip = False
            return
        if tag in ("th", "td") and self._in_cell:
            self._row_cells.append(normalize_whitespace("".join(self._cell_buf)))
            self._in_cell = False
            self._cell_buf = []
            return
        if tag == "tr":
            if any(self._row_cells):
                self.blocks.append({
                    "page": 1,
                    "line_span": [len(self.blocks) + 1, len(self.blocks) + 1],
                    "text": "| " + " | ".join(self._row_cells) + " |",
                    "forced_type": "table_header" if self._is_header_row else "table_row",
                    "quality_flags": [],
                })
            self._row_cells = []
            if self._stack and self._stack[-1] == "tr":
                self._stack.pop()
            return
        if self._stack and self._stack[-1] == tag:
            self._stack.pop()
            txt = normalize_whitespace("".join(self._buf))
            self._buf = []
            if not txt:
                return
            ftype = None
            hlevel = None
            if tag == "h1":
                ftype = "title"
                hlevel = 1
            elif tag in ("h2", "h3", "h4", "h5", "h6"):
                ftype = "heading"
                hlevel = int(tag[1])
            elif tag in ("figcaption", "caption"):
                ftype = "caption"
            self.blocks.append({
                "page": 1,
                "line_span": [len(self.blocks) + 1, len(self.blocks) + 1],
                "text": txt,
                "forced_type": ftype,
                "heading_level": hlevel,
                "quality_flags": [],
            })

    def handle_data(self, data: str) -> None:
        if self._skip:
            return
        if self._in_cell:
            self._cell_buf.append(data)
        elif self._stack:
            self._buf.append(data)


def extract_html(path: Path) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    parser = _SimpleHTMLBlockParser()
    parser.feed(read_text(path))
    return parser.blocks, {"backend": "html_parser", "page_count": 1, "body_font_size": 10.0, "page_diagnostics": []}


def extract_json_article(path: Path) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    data = read_json(path)
    blocks: List[Dict[str, Any]] = []
    idx = 0

    def _add(txt: str, ftype: Optional[str] = None) -> None:
        nonlocal idx
        t = normalize_whitespace(txt)
        if t:
            idx += 1
            blocks.append({"page": 1, "line_span": [idx, idx], "text": t, "forced_type": ftype, "quality_flags": []})

    if isinstance(data, dict):
        if isinstance(data.get("title"), str):
            _add(data["title"], "title")
        if isinstance(data.get("abstract"), str):
            _add("Abstract", "heading")
            _add(data["abstract"], "abstract")
        for sec in data.get("sections", []) or []:
            if isinstance(sec, dict):
                if sec.get("heading") or sec.get("title"):
                    _add(str(sec.get("heading") or sec.get("title")), "heading")
                if isinstance(sec.get("paragraphs"), list):
                    for p in sec["paragraphs"]:
                        _add(str(p), "paragraph")
                elif isinstance(sec.get("text"), str):
                    for p in re.split(r"\n\s*\n", sec["text"]):
                        _add(p, "paragraph")
        if isinstance(data.get("paragraphs"), list):
            for p in data["paragraphs"]:
                _add(str(p), "paragraph")
        elif isinstance(data.get("text"), str) and not blocks:
            for p in re.split(r"\n\s*\n", data["text"]):
                _add(p, "paragraph")
    return blocks, {"backend": "json_article", "page_count": 1, "body_font_size": 10.0, "page_diagnostics": []}


def _classify_block_type(
    blk: Dict[str, Any],
    idx: int,
    body_font: float,
    current_section: str,
    title_assigned: bool,
) -> str:
    if blk.get("forced_type"):
        return str(blk["forced_type"])

    txt = blk["text"].strip()
    avg_font = float(blk.get("avg_font", body_font))
    max_font = float(blk.get("max_font", body_font))
    is_bold = bool(blk.get("is_bold", False))
    page = int(blk.get("page", 1))
    sec_low = current_section.lower()

    # Title heuristic on page 1
    if not title_assigned and page == 1 and idx <= 2 and (max_font >= body_font * 1.25 or (len(txt) <= 220 and is_bold and not _HEADING_NUM_RE.match(txt))):
        if not _FIG_CAPTION_RE.match(txt) and not _TAB_CAPTION_RE.match(txt):
            return "title"

    # References section entries
    if any(k in sec_low for k in ("reference", "参考文献", "bibliography")):
        if _REF_ENTRY_RE.match(txt) or len(txt) > 25:
            return "reference"

    # Captions
    if _FIG_CAPTION_RE.match(txt):
        return "caption"
    if _TAB_CAPTION_RE.match(txt):
        return "table_caption"

    # Equations (display formula with equation tag or mostly math symbols)
    if re.search(r"\(\d+[a-z]?\)\s*$", txt) and len(txt) <= 240 and re.search(r"[=∑∫≈≤≥±×/]", txt):
        if len(re.findall(r"[A-Za-z]{4,}", txt)) <= 5:
            return "equation"
    if txt.startswith("$$") and txt.endswith("$$"):
        return "equation"

    # Footnotes
    if _FOOTNOTE_RE.match(txt):
        return "footnote"

    # Headings
    if len(txt) <= 130 and not txt.endswith(".") and not txt.endswith("。"):
        if _HEADING_NUM_RE.match(txt):
            return "heading"
        if (avg_font >= body_font * 1.12 or is_bold) and len(txt) <= 95 and not re.search(r"[;；]$", txt):
            # Avoid misclassifying author lists on page 1 as headings
            if not (page == 1 and idx <= 3 and ("," in txt or "@" in txt or "University" in txt or "Institute" in txt)):
                return "heading"

    # Abstract paragraph
    if "abstract" in sec_low or "摘要" in sec_low:
        return "abstract"

    # Table-like line with pipe separators
    if txt.startswith("|") and txt.endswith("|"):
        return "table_row"

    return "paragraph"


def _section_bucket(unit_type: str, section_path: List[str]) -> str:
    if unit_type == "title":
        return "title"
    if unit_type == "abstract":
        return "abstract"
    if unit_type == "caption":
        return "caption"
    if unit_type in ("table_caption", "table_header", "table_row"):
        return "table"
    if unit_type == "equation":
        return "equation"
    if unit_type == "footnote":
        return "footnote"
    if unit_type == "reference":
        return "reference"
    if unit_type == "image_only":
        return "image_only"
    sec_str = " ".join(section_path).lower()
    if any(k in sec_str for k in ("conclusion", "concluding", "summary", "outlook", "结论", "结语", "总结", "展望")):
        return "conclusion"
    if any(k in sec_str for k in ("abstract", "摘要")):
        return "abstract"
    return "body"


def _stitch_split_paragraphs(classified: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Stitch body paragraphs split across column breaks or page breaks."""
    merged: List[Dict[str, Any]] = []
    for item in classified:
        if not merged:
            merged.append(item)
            continue
        prev = merged[-1]
        can_merge = (
            prev["unit_type"] in ("paragraph", "abstract")
            and item["unit_type"] == prev["unit_type"]
            and prev["section_path"] == item["section_path"]
            and "image_only" not in prev["quality_flags"]
            and "image_only" not in item["quality_flags"]
        )
        if can_merge:
            prev_txt = prev["source_text"].rstrip()
            cur_txt = item["source_text"].lstrip()
            ends_terminal = bool(re.search(r"[\.!\?:。！？：”\"\]\)]$", prev_txt))
            starts_continuation = bool(re.match(r"^[a-z,;:\)]", cur_txt))
            cross_boundary = (item["page"] != prev["page"]) or (item.get("column") != prev.get("column"))
            if not ends_terminal and (starts_continuation or (cross_boundary and not re.match(r"^(?:Table|Fig|Figure|Equation|\d+\.)", cur_txt))):
                # Repair trailing hyphen at boundary if present
                if prev_txt.endswith("-") and re.match(r"^[a-z]", cur_txt):
                    prev["source_text"] = prev_txt[:-1] + cur_txt
                elif re.search(r"[\u4e00-\u9fff]$", prev_txt) and re.match(r"^[\u4e00-\u9fff]", cur_txt):
                    prev["source_text"] = prev_txt + cur_txt
                else:
                    prev["source_text"] = prev_txt + " " + cur_txt
                for p in item["pages"]:
                    if p not in prev["pages"]:
                        prev["pages"].append(p)
                flag = "cross_page_merged" if item["page"] != prev["page"] else "cross_column_merged"
                if flag not in prev["quality_flags"]:
                    prev["quality_flags"].append(flag)
                if isinstance(prev.get("bbox_or_line"), dict) and isinstance(item.get("bbox_or_line"), dict):
                    prev["bbox_or_line"].setdefault("continued_spans", []).append(item["bbox_or_line"])
                continue
        merged.append(item)
    return merged


def _parse_int_ranges(spec: Optional[str]) -> Optional[set[int]]:
    if not spec:
        return None
    out: set[int] = set()
    for part in str(spec).split(","):
        part = part.strip()
        if not part:
            continue
        m = re.match(r"^(\d+)\s*[-–—]\s*(\d+)$", part)
        if m:
            a, b = int(m.group(1)), int(m.group(2))
            for x in range(min(a, b), max(a, b) + 1):
                out.add(x)
        elif part.isdigit():
            out.add(int(part))
    return out if out else None


def segment_document(
    source_path: Path,
    enable_ocr: bool = False,
    pages_filter: Optional[str] = None,
    sections_filter: Optional[List[str]] = None,
    unit_range_filter: Optional[str] = None,
    target_lang: str = "auto",
) -> Dict[str, Any]:
    suffix = source_path.suffix.lower()
    if suffix == ".pdf":
        try:
            raw_blocks, extract_meta = extract_pdf_pymupdf(source_path, enable_ocr=enable_ocr)
        except Exception:
            raw_blocks, extract_meta = extract_pdf_fallback(source_path)
    elif suffix in (".md", ".markdown", ".txt", ".tex"):
        raw_blocks, extract_meta = extract_markdown_or_text(source_path)
    elif suffix == ".docx":
        raw_blocks, extract_meta = extract_docx(source_path)
    elif suffix in (".html", ".htm"):
        raw_blocks, extract_meta = extract_html(source_path)
    elif suffix == ".json":
        raw_blocks, extract_meta = extract_json_article(source_path)
    else:
        raw_blocks, extract_meta = extract_markdown_or_text(source_path)

    body_font = float(extract_meta.get("body_font_size", 10.0))
    section_stack: List[Tuple[int, str]] = []
    current_section = "Front Matter"
    title_assigned = False

    classified: List[Dict[str, Any]] = []
    for idx, blk in enumerate(raw_blocks):
        utype = _classify_block_type(blk, idx, body_font, current_section, title_assigned)
        if utype == "title":
            title_assigned = True
            current_section = "Title"
            sec_path = ["Title"]
        elif utype == "heading":
            txt = blk["text"].strip()
            hlevel = blk.get("heading_level")
            if hlevel is None:
                m_num = re.match(r"^(\d+(?:\.\d+)*)", txt)
                hlevel = len(m_num.group(1).split(".")) + 1 if m_num else 2
            while section_stack and section_stack[-1][0] >= hlevel:
                section_stack.pop()
            section_stack.append((hlevel, txt))
            current_section = txt
            sec_path = [s[1] for s in section_stack]
        else:
            sec_path = [s[1] for s in section_stack] if section_stack else [current_section]

        # Handle inline "Abstract: ..." or "Abstract — ..."
        text_val = blk["text"]
        if utype == "paragraph" and re.match(r"^(?:Abstract|摘要)\s*[:：\-—]\s+\S", text_val, re.I):
            utype = "abstract"
            sec_path = ["Abstract"]
            current_section = "Abstract"

        bbox_or_line: Dict[str, Any] = {}
        if blk.get("bbox") is not None:
            bbox_or_line["bbox"] = blk["bbox"]
        if blk.get("line_span") is not None:
            bbox_or_line["line_span"] = blk["line_span"]

        classified.append({
            "unit_type": utype,
            "section_path": sec_path,
            "page": int(blk.get("page", 1)),
            "pages": [int(blk.get("page", 1))],
            "column": blk.get("column", "single"),
            "bbox_or_line": bbox_or_line,
            "source_text": text_val,
            "quality_flags": list(blk.get("quality_flags", [])),
        })

    stitched = _stitch_split_paragraphs(classified)

    # Assign deterministic unit_ids and extract linguistic/protected features
    pages_allowed = _parse_int_ranges(pages_filter)
    units_allowed = _parse_int_ranges(unit_range_filter)
    sec_filters_low = [s.strip().lower() for s in (sections_filter or []) if s.strip()]

    counters: Counter = Counter()
    units: List[Dict[str, Any]] = []
    lang_counter: Counter = Counter()

    type_code = {
        "title": "TITLE",
        "abstract": "ABS",
        "heading": "H",
        "paragraph": "P",
        "caption": "FIG",
        "table_caption": "TABCAP",
        "table_header": "TABHDR",
        "table_row": "TABROW",
        "equation": "EQ",
        "footnote": "FN",
        "reference": "REF",
        "image_only": "IMG",
    }

    for order_idx, item in enumerate(stitched, start=1):
        utype = item["unit_type"]
        counters[utype] += 1
        code = type_code.get(utype, "U")
        uid = f"U{order_idx:04d}_{code}{counters[utype]:02d}"

        src_text = item["source_text"]
        slang = detect_language(src_text)
        if utype in ("title", "abstract", "paragraph", "caption") and slang in ("en", "zh"):
            lang_counter[slang] += len(src_text)

        flags = list(item["quality_flags"])
        if slang == "mixed" and "mixed_language" not in flags:
            flags.append("mixed_language")

        # Mark pure formula/code equations without meaningful prose as verbatim-preserve
        if utype == "equation":
            prose_words = re.findall(r"[A-Za-z]{4,}|[\u4e00-\u9fff]{2,}", src_text)
            if len(prose_words) <= 2 and "do_not_translate_verbatim" not in flags:
                flags.append("do_not_translate_verbatim")

        # Detect obvious garbled/replacement character runs
        if "\ufffd" in src_text or len(re.findall(r"[^\x00-\x7F\u4e00-\u9fff\u3000-\u303f\uff00-\uffef±×÷≤≥≈≠∞°℃μα-ωΑ-ΩÅ·⋅–—‘’“”•†‡§¶⁰¹²³⁴⁵⁶⁷⁸⁹⁻⁺]", src_text)) > max(8, len(src_text) * 0.15):
            if "truncated_or_garbled" not in flags:
                flags.append("truncated_or_garbled")

        in_scope = True
        if pages_allowed is not None:
            if not any(p in pages_allowed for p in item["pages"]):
                in_scope = False
        if sec_filters_low:
            sp_str = " ".join(item["section_path"]).lower()
            if not any(sf in sp_str for sf in sec_filters_low) and utype != "title":
                in_scope = False
        if units_allowed is not None and order_idx not in units_allowed:
            in_scope = False

        sentences = split_sentences(src_text, slang)
        protected = extract_protected_tokens(src_text)
        polarity = extract_polarity_cues(src_text, slang)
        bucket = _section_bucket(utype, item["section_path"])

        units.append({
            "unit_id": uid,
            "order": order_idx,
            "unit_type": utype,
            "section_path": item["section_path"],
            "section_bucket": bucket,
            "page": item["page"],
            "pages": item["pages"],
            "column": item["column"],
            "bbox_or_line": item["bbox_or_line"],
            "source_text": src_text,
            "source_lang": slang,
            "sentences": sentences,
            "sentence_count": len(sentences),
            "protected_tokens": protected,
            "polarity_cues": polarity,
            "quality_flags": flags,
            "in_scope": in_scope,
            "char_count": len(src_text),
            "est_tokens": estimate_tokens(src_text),
        })

    dominant_src_lang = lang_counter.most_common(1)[0][0] if lang_counter else "en"
    resolved_target = target_lang
    if not resolved_target or resolved_target == "auto":
        resolved_target = "zh" if dominant_src_lang == "en" else "en"

    in_scope_units = [u for u in units if u["in_scope"]]
    stats = {
        "total_units": len(units),
        "in_scope_units": len(in_scope_units),
        "by_type": dict(Counter(u["unit_type"] for u in in_scope_units)),
        "by_bucket": dict(Counter(u["section_bucket"] for u in in_scope_units)),
        "image_only_units": sum(1 for u in in_scope_units if "image_only" in u["quality_flags"]),
        "ocr_units": sum(1 for u in in_scope_units if "ocr_derived" in u["quality_flags"]),
        "cross_page_merged_units": sum(1 for u in in_scope_units if "cross_page_merged" in u["quality_flags"]),
        "total_chars_in_scope": sum(u["char_count"] for u in in_scope_units),
        "est_tokens_in_scope": sum(u["est_tokens"] for u in in_scope_units),
    }

    return {
        "schema_version": "1.0",
        "created_at": utc_now_iso(),
        "source_file": {
            "path": str(source_path.resolve()),
            "name": source_path.name,
            "suffix": suffix,
            "size_bytes": source_path.stat().st_size,
            "sha256": sha256_file(source_path),
        },
        "extraction": extract_meta,
        "source_lang": dominant_src_lang,
        "target_lang": resolved_target,
        "translation_direction": f"{dominant_src_lang}->{resolved_target}",
        "stats": stats,
        "units": units,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Extract and segment a scientific source document into immutable units.")
    parser.add_argument("--source", type=Path, default=None, help="Source document path (PDF/MD/TXT/HTML/DOCX/JSON)")
    parser.add_argument("--manifest", type=Path, default=None, help="Optional manifest.json from case_bootstrap.py")
    parser.add_argument("--out", type=Path, required=True, help="Output units.json path")
    parser.add_argument("--ocr", action="store_true", help="Attempt OCR on scanned/image-only PDF pages if available")
    parser.add_argument("--pages", default=None, help="Optional page filter, e.g. '1-3,5'")
    parser.add_argument("--sections", default=None, help="Optional comma-separated section name filter")
    parser.add_argument("--unit-range", default=None, help="Optional unit index filter, e.g. '1-25'")
    parser.add_argument("--target-lang", default=None, help="Override target language (zh, en, auto)")
    args = parser.parse_args()

    manifest: Dict[str, Any] = {}
    if args.manifest and args.manifest.is_file():
        manifest = read_json(args.manifest)

    source_path = args.source
    if source_path is None and manifest.get("sources"):
        source_path = Path(manifest["sources"][0]["path"])
    if source_path is None or not source_path.is_file():
        print(json.dumps({"error": "Source file not found. Provide --source or a valid --manifest."}), file=sys.stderr)
        return 2

    target_lang = args.target_lang or manifest.get("target_lang") or "auto"
    pages_filter = args.pages
    if not pages_filter and isinstance(manifest.get("scope"), dict) and manifest["scope"].get("pages"):
        raw_p = manifest["scope"]["pages"]
        pages_filter = ",".join(str(x) for x in raw_p) if isinstance(raw_p, list) else str(raw_p)

    sections_filter = [s.strip() for s in args.sections.split(",")] if args.sections else None
    if not sections_filter and isinstance(manifest.get("scope"), dict) and manifest["scope"].get("sections"):
        sections_filter = [str(s) for s in manifest["scope"]["sections"]]

    doc_data = segment_document(
        source_path=source_path,
        enable_ocr=args.ocr,
        pages_filter=pages_filter,
        sections_filter=sections_filter,
        unit_range_filter=args.unit_range,
        target_lang=target_lang,
    )
    write_json(args.out, doc_data)

    # Update manifest with resolved direction if present
    if args.manifest and args.manifest.is_file() and manifest:
        manifest["source_lang"] = doc_data["source_lang"]
        manifest["target_lang"] = doc_data["target_lang"]
        manifest["translation_direction"] = doc_data["translation_direction"]
        manifest["units_path"] = str(args.out.resolve())
        write_json(args.manifest, manifest)

    print(json.dumps({
        "source": doc_data["source_file"]["name"],
        "backend": doc_data["extraction"]["backend"],
        "page_count": doc_data["extraction"]["page_count"],
        "translation_direction": doc_data["translation_direction"],
        "stats": doc_data["stats"],
        "units_path": str(args.out),
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
