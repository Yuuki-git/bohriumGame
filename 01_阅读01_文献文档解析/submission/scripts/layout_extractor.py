#!/usr/bin/env python3
"""Step 3: Layout-Aware Multi-Column Extractor.

Supports automatic backend fallback:
  pymupdf -> pdfplumber -> poppler (pdftohtml -xml / pdftotext -bbox-layout) -> pypdf

Key capabilities:
- Cross-page running header, running footer, and page number separation
- Bottom-of-page footnote detection and separation
- Mixed-span (full-width title/abstract/wide-float) + 2-col/3-col gutter decomposition
- Exact reading order reconstruction (no column interleaving)
- Superscript/subscript (^{...}, _{...}), Greek/math symbol, and ligature fidelity
- Unmapped CID/PUA/replacement glyph flagging
- Conservative cross-line de-hyphenation and cross-column/cross-page continuation linking
- Deterministic block IDs (p{page}_b{idx}) with exact bbox and provenance
"""

from __future__ import annotations

import argparse
import math
import re
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

from _common import (
    GREEK_RE,
    MATH_SYMBOL_RE,
    analyze_garble,
    bbox_union,
    detect_backends,
    import_optional,
    import_pymupdf,
    join_lines_cleanly,
    normalize_text,
    parse_page_spec,
    round_bbox,
    should_dehyphenate,
    utc_now_iso,
    write_json_atomic,
)

EQ_NUM_RE = re.compile(r"^\s*(\(\s*[A-Za-z]?\d+(?:\.\d+)?[a-z]?\s*\)|\[\s*\d+(?:\.\d+)?\s*\])\s*$")
PAGE_NUM_RE = re.compile(
    r"^\s*(?:[-–—]\s*\d{1,4}\s*[-–—]|\d{1,4}|page\s+\d{1,4}(?:\s*(?:/|of)\s*\d{1,4})?|"
    r"(?:x{1,3}(?:ix|iv|v?i{0,3})|ix|iv|v?i{1,3}|v))\s*$",
    re.IGNORECASE,
)
COPYRIGHT_CUE_RE = re.compile(r"(?:©|\(c\)|\bcopyright\b)", re.IGNORECASE)
REF_HEADING_RE = re.compile(
    r"^\s*(?:\d+(?:\.\d+)?\.?\s+)?(?:references|bibliography|参考文献)\s*:?\s*$",
    re.IGNORECASE,
)
POST_REF_HEADING_RE = re.compile(
    r"^\s*(?:appendix|supplementary\s+(?:information|material)|附录)\b",
    re.IGNORECASE,
)
CAPTION_START_RE = re.compile(
    r"^\s*(?:Table|Tab\.|Figure|Fig\.|Scheme|Algorithm|Box|Chart|表|图)\s*[A-Za-z]?\d+[A-Za-z]?(?:[\.\:\-\s]|$)",
    re.IGNORECASE,
)
HEADING_START_RE = re.compile(
    r"^\s*(?:(?:\d+(?:\.\d+){0,3}\.?|[IVXLCDM]+\.|[A-Z]\.|第[一二三四五六七八九十\d]+[章节部分]|[一二三四五六七八九十]+、)\s+\S|"
    r"(?:Abstract|Introduction|Background|Related\s+Work|Materials?\s+and\s+Methods?|Methods?|Experimental|"
    r"Results?(?:\s+and\s+Discussion)?|Discussion|Conclusions?|Acknowledgm?ents?|References|Bibliography|"
    r"Appendix|Supplementary\s+(?:Information|Material)|Keywords?|摘要|引言|绪论|方法|实验|结果|讨论|结论|参考文献)\b)",
    re.IGNORECASE,
)
REF_ENTRY_START_RE = re.compile(r"^\s*(?:\[\d{1,4}\]|\d{1,4}\.\s+[A-Z])")
FOOTNOTE_START_RE = re.compile(r"^\s*(?:\*{1,3}|†|‡|§|¶|\[\d{1,2}\]|\d{1,2}\s+[A-Za-z]|[a-z]\s+[A-Z])")
TERMINAL_PUNCT_RE = re.compile(r"[\.\!\?\:\;\。\！\？\”\"\'）\)]\s*$")


def _norm_running_sig(text: str) -> str:
    s = re.sub(r"\d+", "<N>", text.strip().lower())
    s = re.sub(r"\s+", " ", s)
    return s


def _is_bare_year(num_str: str) -> bool:
    if len(num_str) == 4 and num_str.isdigit():
        y = int(num_str)
        return 1900 <= y <= 2099
    return False


def _is_page_number_line(text: str) -> bool:
    t = text.strip()
    if not t or not PAGE_NUM_RE.match(t):
        return False
    # Reject bare 4-digit calendar years (e.g. 2024) as standalone page numbers
    m_bare = re.match(r"^(?:[-–—]\s*)?(\d{4})(?:\s*[-–—])?$", t)
    if m_bare and _is_bare_year(m_bare.group(1)):
        return False
    return True


def _extract_page_label_from_text(text: str) -> Optional[str]:
    t = text.strip()
    m_explicit = re.search(r"\bpage\s+(\d{1,4})(?:\s*(?:/|of)\s*\d+)?\b", t, re.IGNORECASE)
    if m_explicit:
        return m_explicit.group(1)
    # Never extract copyright year (e.g. "© 2024") as a printed page number
    if COPYRIGHT_CUE_RE.search(t):
        return None
    m = re.match(r"^(?:[-–—]\s*)?(\d{1,4})(?:\s*[-–—])?$", t)
    if m:
        return None if _is_bare_year(m.group(1)) else m.group(1)
    m3 = re.search(r"\b(\d{1,4})\s*$", t)
    if m3 and len(t) <= 60:
        return None if _is_bare_year(m3.group(1)) else m3.group(1)
    return None


def _build_line_from_spans(spans: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Assemble a single visual line with superscript/subscript notation and font stats."""
    spans_sorted = sorted(spans, key=lambda s: (s["bbox"][0], s["bbox"][1]))

    # Compute dominant font size and baseline weighted by character length
    size_weights: Counter = Counter()
    baseline_samples: List[Tuple[float, int]] = []
    bold_chars = 0
    italic_chars = 0
    total_chars = 0
    fonts: Counter = Counter()

    for sp in spans_sorted:
        txt = sp["text"]
        n = len(txt.strip())
        if n == 0:
            continue
        sz = round(float(sp["size"]), 1)
        size_weights[sz] += n
        baseline_samples.append((float(sp["baseline"]), n))
        total_chars += n
        if sp.get("is_bold"):
            bold_chars += n
        if sp.get("is_italic"):
            italic_chars += n
        if sp.get("font"):
            fonts[sp["font"]] += n

    dom_size = size_weights.most_common(1)[0][0] if size_weights else 10.0
    dom_spans = [
        sp for sp in spans_sorted
        if len(sp["text"].strip()) > 0 and abs(float(sp["size"]) - dom_size) <= 1.2
    ]
    if dom_spans:
        dom_bases = sorted(float(sp["baseline"]) for sp in dom_spans)
        dom_baseline = dom_bases[len(dom_bases) // 2]
        dom_ycs = sorted((float(sp["bbox"][1]) + float(sp["bbox"][3])) / 2.0 for sp in dom_spans)
        dom_yc = dom_ycs[len(dom_ycs) // 2]
    elif baseline_samples:
        dom_bases = sorted(b for b, _ in baseline_samples)
        dom_baseline = dom_bases[len(dom_bases) // 2]
        dom_yc = (float(spans_sorted[0]["bbox"][1]) + float(spans_sorted[0]["bbox"][3])) / 2.0
    else:
        dom_baseline = float(spans_sorted[0]["bbox"][3])
        dom_yc = (float(spans_sorted[0]["bbox"][1]) + float(spans_sorted[0]["bbox"][3])) / 2.0

    raw_parts: List[str] = []
    fmt_parts: List[str] = []
    has_script = False

    prev_x1: Optional[float] = None
    prev_was_script = False
    for idx, sp in enumerate(spans_sorted):
        raw_t = sp["text"]
        norm_t = normalize_text(raw_t, sp.get("font", ""))
        if not norm_t:
            continue

        stripped = norm_t.strip()
        sz = float(sp["size"])
        base = float(sp["baseline"])
        sp_yc = (float(sp["bbox"][1]) + float(sp["bbox"][3])) / 2.0
        is_small = sz <= dom_size * 0.86 and 0 < len(stripped) <= 24

        is_super = False
        is_sub = False
        if is_small and len(spans_sorted) > 1:
            base_up = dom_baseline - base
            base_dn = base - dom_baseline
            yc_up = dom_yc - sp_yc
            yc_dn = sp_yc - dom_yc
            if (
                sp.get("is_superscript")
                or base_up >= max(1.4, 0.16 * dom_size)
                or yc_up >= max(1.4, 0.16 * dom_size)
            ):
                is_super = True
            elif (
                base_dn >= max(1.0, 0.12 * dom_size)
                or yc_dn >= max(1.2, 0.14 * dom_size)
            ):
                is_sub = True

        # Determine whether a space belongs before this span
        gap = (sp["bbox"][0] - prev_x1) if prev_x1 is not None else 0.0
        if is_super or is_sub:
            # Attach tightly to preceding base symbol when gap is small (e.g. H_{2}, x^{2})
            need_space = (
                prev_x1 is not None
                and gap > max(5.0, 0.55 * dom_size)
                and raw_parts
                and not raw_parts[-1].endswith(" ")
            )
            if need_space:
                raw_parts.append(" ")
                fmt_parts.append(" ")
            raw_parts.append(stripped)
            fmt_parts.append(f"^{{{stripped}}}" if is_super else f"_{{{stripped}}}")
            has_script = True
            prev_was_script = True
        else:
            # Avoid artificial space right after subscript/superscript when continuing formula (e.g. H_{2}O)
            space_thresh = max(4.2, 0.42 * dom_size) if prev_was_script else max(1.8, 0.16 * dom_size)
            need_space = (
                prev_x1 is not None
                and gap > space_thresh
                and raw_parts
                and not raw_parts[-1].endswith(" ")
                and not norm_t.startswith(" ")
            )
            if need_space:
                raw_parts.append(" ")
                fmt_parts.append(" ")
            raw_parts.append(norm_t)
            fmt_parts.append(norm_t)
            prev_was_script = False

        prev_x1 = float(sp["bbox"][2])

    raw_text = re.sub(r"[ \t]+", " ", "".join(raw_parts)).strip()
    fmt_text = re.sub(r"[ \t]+", " ", "".join(fmt_parts)).strip()
    bbox = bbox_union([sp["bbox"] for sp in spans_sorted])

    return {
        "bbox": bbox,
        "text": fmt_text,
        "raw_text": raw_text,
        "font_size": round(dom_size, 2),
        "font_name": fonts.most_common(1)[0][0] if fonts else "",
        "is_bold": (bold_chars / max(1, total_chars)) >= 0.55,
        "is_italic": (italic_chars / max(1, total_chars)) >= 0.55,
        "has_script": has_script,
        "has_math_symbols": bool(MATH_SYMBOL_RE.search(fmt_text)),
        "has_greek": bool(GREEK_RE.search(fmt_text)),
        "span_count": len(spans_sorted),
        "equation_number_hint": None,
    }


def _horizontal_overlap(a: List[float], b: List[float]) -> float:
    return min(a[2], b[2]) - max(a[0], b[0])


def _horizontal_gap(a: List[float], b: List[float]) -> float:
    if a[2] < b[0]:
        return b[0] - a[2]
    if b[2] < a[0]:
        return a[0] - b[2]
    return 0.0


def _cluster_spans_into_lines(spans: List[Dict[str, Any]], page_width: float) -> List[Dict[str, Any]]:
    """Group spans into same-column visual line segments without cross-column smearing.

    3-pass algorithm:
    1. Cluster normal-sized spans requiring strong vertical alignment, zero horizontal
       overlap with existing spans in the segment, and horizontal gap <= gutter threshold.
    2. Attach small superscript/subscript spans to their horizontally adjacent line segment.
    3. Attach right-margin standalone equation labels like (1) or [2] to the nearest
       leftward equation segment on the same visual baseline.
    """
    valid = [s for s in spans if s.get("text", "").strip()]
    if not valid:
        return []

    sizes = sorted(float(s["size"]) for s in valid)
    median_size = sizes[len(sizes) // 2] if sizes else 10.0

    normal_spans: List[Dict[str, Any]] = []
    script_spans: List[Dict[str, Any]] = []
    for sp in valid:
        t = sp["text"].strip()
        if (
            (float(sp["size"]) <= median_size * 0.80 or sp.get("is_superscript"))
            and len(t) <= 12
            and not EQ_NUM_RE.match(t)
        ):
            script_spans.append(sp)
        else:
            normal_spans.append(sp)

    # Sort normal spans top-to-bottom, left-to-right
    normal_spans.sort(key=lambda s: ((s["bbox"][1] + s["bbox"][3]) / 2.0, s["bbox"][0]))

    segments: List[Dict[str, Any]] = []

    def _add_to_seg(seg: Dict[str, Any], sp: Dict[str, Any], update_y: bool = True) -> None:
        seg["spans"].append(sp)
        seg["x0"] = min(seg["x0"], sp["bbox"][0])
        seg["x1"] = max(seg["x1"], sp["bbox"][2])
        if update_y:
            seg["y0"] = min(seg["y0"], sp["bbox"][1])
            seg["y1"] = max(seg["y1"], sp["bbox"][3])

    # Pass 1: Cluster normal spans into horizontal line segments (never crossing column gutters)
    for sp in normal_spans:
        x0, y0, x1, y1 = sp["bbox"]
        yc = (y0 + y1) / 2.0
        sh = max(1.0, y1 - y0)
        dom_sz = max(6.0, float(sp["size"]))
        max_gap = max(18.0, 2.0 * dom_sz)

        best_idx = -1
        best_score = 1e9
        for idx, seg in enumerate(segments):
            cy0, cy1 = seg["y0"], seg["y1"]
            ch = max(1.0, cy1 - cy0)
            cyc = (cy0 + cy1) / 2.0
            y_ov = min(y1, cy1) - max(y0, cy0)
            y_dist = abs(yc - cyc)
            if y_dist > 0.38 * max(sh, ch) and y_ov < 0.45 * min(sh, ch):
                continue
            # Never merge vertically stacked lines that overlap horizontally!
            if any(_horizontal_overlap(sp["bbox"], ex["bbox"]) > 3.0 for ex in seg["spans"]):
                continue
            h_gap = _horizontal_gap(sp["bbox"], [seg["x0"], seg["y0"], seg["x1"], seg["y1"]])
            if h_gap > max_gap:
                continue
            score = y_dist * 3.0 + h_gap
            if score < best_score:
                best_score = score
                best_idx = idx

        if best_idx >= 0:
            _add_to_seg(segments[best_idx], sp, update_y=True)
        else:
            segments.append({"x0": x0, "y0": y0, "x1": x1, "y1": y1, "spans": [sp]})

    # Pass 2: Attach small superscript/subscript spans to their horizontally adjacent parent segment
    orphan_scripts: List[Dict[str, Any]] = []
    for sp in script_spans:
        x0, y0, x1, y1 = sp["bbox"]
        yc = (y0 + y1) / 2.0
        best_idx = -1
        best_score = 1e9
        for idx, seg in enumerate(segments):
            cy0, cy1 = seg["y0"], seg["y1"]
            ch = max(4.0, cy1 - cy0)
            cyc = (cy0 + cy1) / 2.0
            if yc < cy0 - 0.55 * ch or yc > cy1 + 0.55 * ch:
                continue
            if any(_horizontal_overlap(sp["bbox"], ex["bbox"]) > 3.0 for ex in seg["spans"]):
                continue
            # Compute minimum horizontal distance to any span in the segment (handles interior scripts like H_{2}O!)
            min_span_gap = min(_horizontal_gap(sp["bbox"], ex["bbox"]) for ex in seg["spans"])
            if min_span_gap > 14.0:
                continue
            score = min_span_gap * 2.0 + abs(yc - cyc)
            if score < best_score:
                best_score = score
                best_idx = idx
        if best_idx >= 0:
            _add_to_seg(segments[best_idx], sp, update_y=False)
        else:
            orphan_scripts.append(sp)

    # Cluster any truly standalone small spans (e.g. footnote lines with small font!) among themselves
    orphan_scripts.sort(key=lambda s: ((s["bbox"][1] + s["bbox"][3]) / 2.0, s["bbox"][0]))
    for sp in orphan_scripts:
        x0, y0, x1, y1 = sp["bbox"]
        yc = (y0 + y1) / 2.0
        sh = max(1.0, y1 - y0)
        best_idx = -1
        best_score = 1e9
        for idx, seg in enumerate(segments):
            cy0, cy1 = seg["y0"], seg["y1"]
            ch = max(1.0, cy1 - cy0)
            cyc = (cy0 + cy1) / 2.0
            if abs(yc - cyc) > 0.40 * max(sh, ch):
                continue
            if any(_horizontal_overlap(sp["bbox"], ex["bbox"]) > 3.0 for ex in seg["spans"]):
                continue
            h_gap = _horizontal_gap(sp["bbox"], [seg["x0"], seg["y0"], seg["x1"], seg["y1"]])
            if h_gap > max(18.0, 2.0 * float(sp["size"])):
                continue
            score = abs(yc - cyc) * 3.0 + h_gap
            if score < best_score:
                best_score = score
                best_idx = idx
        if best_idx >= 0:
            _add_to_seg(segments[best_idx], sp, update_y=True)
        else:
            segments.append({"x0": x0, "y0": y0, "x1": x1, "y1": y1, "spans": [sp]})

    # Build line objects
    lines: List[Dict[str, Any]] = []
    for seg in segments:
        ln = _build_line_from_spans(seg["spans"])
        if ln["text"]:
            lines.append(ln)

    # Pass 3: Attach standalone right-aligned equation numbers like (1) to their leftward equation line
    consumed_eq_nums = set()
    for i, ln in enumerate(lines):
        if not EQ_NUM_RE.match(ln["text"]):
            continue
        nx0, ny0, nx1, ny1 = ln["bbox"]
        nyc = (ny0 + ny1) / 2.0
        nh = max(6.0, ny1 - ny0)
        # Find nearest line strictly to the left on the same baseline with equation-like content
        best_j = -1
        best_dx = 1e9
        for j, cand in enumerate(lines):
            if i == j or j in consumed_eq_nums:
                continue
            cx0, cy0, cx1, cy1 = cand["bbox"]
            cyc = (cy0 + cy1) / 2.0
            ch = max(6.0, cy1 - cy0)
            if abs(cyc - nyc) > 0.55 * max(nh, ch):
                continue
            dx = nx0 - cx1
            if dx < 4.0 or dx > page_width * 0.55:
                continue
            if dx < best_dx:
                best_dx = dx
                best_j = j
        if best_j >= 0:
            target = lines[best_j]
            t_txt = target["text"]
            is_mathy = (
                "=" in t_txt
                or target["has_math_symbols"]
                or target["has_script"]
                or target["has_greek"]
                or bool(re.search(r"[+\-*/^_]", t_txt))
            )
            if is_mathy and len(t_txt) <= 220:
                eq_tag = ln["text"].strip()
                target["equation_number_hint"] = eq_tag
                target["text"] = f"{target['text']}  {eq_tag}"
                target["raw_text"] = f"{target['raw_text']}  {eq_tag}"
                target["bbox"] = bbox_union([target["bbox"], ln["bbox"]])
                consumed_eq_nums.add(i)

    return [ln for idx, ln in enumerate(lines) if idx not in consumed_eq_nums]


def _extract_raw_pages_pymupdf(pdf_path: Path, selected_pages: List[int]) -> Tuple[List[Dict[str, Any]], int]:
    pymupdf = import_pymupdf()
    doc = pymupdf.open(str(pdf_path))
    try:
        total_pages = len(doc)
        pages_data: List[Dict[str, Any]] = []
        for pno in selected_pages:
            page = doc[pno - 1]
            pw, ph = float(page.rect.width), float(page.rect.height)
            try:
                page_label = page.get_label() or None
            except Exception:
                page_label = None

            raw_dict = page.get_text("dict")
            spans: List[Dict[str, Any]] = []
            for blk in raw_dict.get("blocks", []):
                if blk.get("type") != 0:
                    continue
                for ln in blk.get("lines", []):
                    for sp in ln.get("spans", []):
                        txt = sp.get("text", "")
                        if not txt:
                            continue
                        flags = int(sp.get("flags", 0))
                        font = str(sp.get("font", ""))
                        fl_low = font.lower()
                        is_bold = bool(flags & 16) or any(
                            k in fl_low for k in ("bold", "medi", "demi", "black", "cmbx", "heavy")
                        )
                        is_italic = bool(flags & 2) or any(
                            k in fl_low for k in ("italic", "oblique", "slant", "cmti", "cmmi")
                        )
                        is_super = bool(flags & 1)
                        origin = sp.get("origin")
                        bbox = [float(v) for v in sp["bbox"]]
                        baseline = float(origin[1]) if origin and len(origin) >= 2 else bbox[3]
                        spans.append({
                            "text": txt,
                            "bbox": bbox,
                            "size": float(sp.get("size", 10.0)),
                            "font": font,
                            "flags": flags,
                            "is_bold": is_bold,
                            "is_italic": is_italic,
                            "is_superscript": is_super,
                            "baseline": baseline,
                        })

            # Extract horizontal rules for footnote/header separation
            h_rules: List[List[float]] = []
            try:
                for d in page.get_drawings():
                    r = d.get("rect")
                    if r is None:
                        continue
                    rx0, ry0, rx1, ry1 = float(r.x0), float(r.y0), float(r.x1), float(r.y1)
                    if (ry1 - ry0) <= 3.0 and (rx1 - rx0) >= 35.0:
                        h_rules.append(round_bbox([rx0, ry0, rx1, ry1]))
            except Exception:
                pass

            # Extract image regions
            images: List[Dict[str, Any]] = []
            try:
                for idx_i, img in enumerate(page.get_image_info(xrefs=False)):
                    ib = img.get("bbox")
                    if ib:
                        images.append({
                            "image_index": idx_i,
                            "bbox": round_bbox(ib),
                            "width_px": img.get("width"),
                            "height_px": img.get("height"),
                        })
            except Exception:
                pass

            lines = _cluster_spans_into_lines(spans, pw)
            pages_data.append({
                "page_pdf_index": pno,
                "printed_page_label": page_label,
                "width": round(pw, 2),
                "height": round(ph, 2),
                "lines": lines,
                "horizontal_rules": h_rules,
                "images": images,
                "geometry_available": True,
                "backend_used": "pymupdf",
            })
        return pages_data, total_pages
    finally:
        doc.close()


def _extract_raw_pages_pdfplumber(pdf_path: Path, selected_pages: List[int]) -> Tuple[List[Dict[str, Any]], int]:
    pdfplumber = import_optional("pdfplumber")
    with pdfplumber.open(str(pdf_path)) as pdf:
        total_pages = len(pdf.pages)
        pages_data: List[Dict[str, Any]] = []
        for pno in selected_pages:
            page = pdf.pages[pno - 1]
            pw, ph = float(page.width), float(page.height)
            words = page.extract_words(extra_attrs=["fontname", "size"]) or []
            spans = []
            for w in words:
                font = str(w.get("fontname", ""))
                fl_low = font.lower()
                spans.append({
                    "text": w.get("text", ""),
                    "bbox": [float(w["x0"]), float(w["top"]), float(w["x1"]), float(w["bottom"])],
                    "size": float(w.get("size", 10.0)),
                    "font": font,
                    "flags": 0,
                    "is_bold": any(k in fl_low for k in ("bold", "medi", "demi", "cmbx")),
                    "is_italic": any(k in fl_low for k in ("italic", "oblique", "cmti")),
                    "is_superscript": False,
                    "baseline": float(w["bottom"]),
                })
            h_rules = []
            for ln in getattr(page, "lines", []) or []:
                if abs(float(ln["top"]) - float(ln["bottom"])) <= 3.0 and (float(ln["x1"]) - float(ln["x0"])) >= 35.0:
                    h_rules.append(round_bbox([ln["x0"], ln["top"], ln["x1"], ln["bottom"]]))
            lines = _cluster_spans_into_lines(spans, pw)
            pages_data.append({
                "page_pdf_index": pno,
                "printed_page_label": None,
                "width": round(pw, 2),
                "height": round(ph, 2),
                "lines": lines,
                "horizontal_rules": h_rules,
                "images": [],
                "geometry_available": True,
                "backend_used": "pdfplumber",
            })
        return pages_data, total_pages


def _extract_raw_pages_poppler(
    pdf_path: Path,
    selected_pages: List[int],
    backends: Dict[str, Any],
) -> Tuple[List[Dict[str, Any]], int]:
    pdftohtml = backends["cli_tools"].get("pdftohtml")
    pdftotext = backends["cli_tools"].get("pdftotext")
    pages_data: List[Dict[str, Any]] = []

    if pdftohtml:
        with tempfile.TemporaryDirectory(prefix="poppler_xml_") as tmpdir:
            out_base = Path(tmpdir) / "doc"
            proc = subprocess.run(
                [pdftohtml, "-xml", "-i", "-nodrm", str(pdf_path), str(out_base)],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=120,
                check=False,
            )
            xml_path = Path(str(out_base) + ".xml")
            if proc.returncode == 0 and xml_path.is_file():
                tree = ET.parse(str(xml_path))
                root = tree.getroot()
                page_elems = root.findall("page")
                total_pages = len(page_elems)
                sel_set = set(selected_pages)
                for pe in page_elems:
                    pno = int(pe.attrib.get("number", "0"))
                    if sel_set and pno not in sel_set:
                        continue
                    pw = float(pe.attrib.get("width", "595"))
                    ph = float(pe.attrib.get("height", "842"))
                    fontspecs: Dict[str, Dict[str, Any]] = {}
                    for fs in pe.findall("fontspec"):
                        fontspecs[fs.attrib.get("id", "")] = {
                            "size": float(fs.attrib.get("size", "10")),
                            "family": fs.attrib.get("family", ""),
                        }
                    spans: List[Dict[str, Any]] = []
                    for te in pe.findall("text"):
                        txt = "".join(te.itertext())
                        if not txt.strip():
                            continue
                        left = float(te.attrib.get("left", "0"))
                        top = float(te.attrib.get("top", "0"))
                        width = float(te.attrib.get("width", "10"))
                        height = float(te.attrib.get("height", "10"))
                        finfo = fontspecs.get(te.attrib.get("font", ""), {"size": 10.0, "family": ""})
                        has_b = te.find("b") is not None or "bold" in finfo["family"].lower()
                        has_i = te.find("i") is not None or "italic" in finfo["family"].lower()
                        spans.append({
                            "text": txt,
                            "bbox": [left, top, left + width, top + height],
                            "size": finfo["size"],
                            "font": finfo["family"],
                            "flags": 0,
                            "is_bold": has_b,
                            "is_italic": has_i,
                            "is_superscript": False,
                            "baseline": top + height,
                        })
                    lines = _cluster_spans_into_lines(spans, pw)
                    pages_data.append({
                        "page_pdf_index": pno,
                        "printed_page_label": None,
                        "width": round(pw, 2),
                        "height": round(ph, 2),
                        "lines": lines,
                        "horizontal_rules": [],
                        "images": [],
                        "geometry_available": True,
                        "backend_used": "poppler_pdftohtml",
                    })
                return pages_data, total_pages

    if pdftotext:
        # Fallback to pdftotext -bbox-layout
        proc = subprocess.run(
            [pdftotext, "-bbox-layout", str(pdf_path), "-"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=120,
            check=False,
        )
        if proc.returncode == 0 and proc.stdout.strip():
            # Strip HTML namespace if present
            xml_text = re.sub(r'\sxmlns="[^"]+"', "", proc.stdout, count=1)
            root = ET.fromstring(xml_text)
            page_elems = root.findall(".//page")
            total_pages = len(page_elems)
            sel_set = set(selected_pages)
            for idx_p, pe in enumerate(page_elems, start=1):
                if sel_set and idx_p not in sel_set:
                    continue
                pw = float(pe.attrib.get("width", "595"))
                ph = float(pe.attrib.get("height", "842"))
                spans = []
                for we in pe.findall(".//word"):
                    txt = (we.text or "").strip()
                    if not txt:
                        continue
                    x0 = float(we.attrib["xMin"])
                    y0 = float(we.attrib["yMin"])
                    x1 = float(we.attrib["xMax"])
                    y1 = float(we.attrib["yMax"])
                    spans.append({
                        "text": txt,
                        "bbox": [x0, y0, x1, y1],
                        "size": max(6.0, round(y1 - y0, 1)),
                        "font": "",
                        "flags": 0,
                        "is_bold": False,
                        "is_italic": False,
                        "is_superscript": False,
                        "baseline": y1,
                    })
                lines = _cluster_spans_into_lines(spans, pw)
                pages_data.append({
                    "page_pdf_index": idx_p,
                    "printed_page_label": None,
                    "width": round(pw, 2),
                    "height": round(ph, 2),
                    "lines": lines,
                    "horizontal_rules": [],
                    "images": [],
                    "geometry_available": True,
                    "backend_used": "poppler_pdftotext",
                })
            return pages_data, total_pages

    raise RuntimeError("Poppler extraction failed.")


def _extract_raw_pages_pypdf(pdf_path: Path, selected_pages: List[int]) -> Tuple[List[Dict[str, Any]], int]:
    pypdf = import_optional("pypdf")
    reader = pypdf.PdfReader(str(pdf_path))
    total_pages = len(reader.pages)
    pages_data: List[Dict[str, Any]] = []
    for pno in selected_pages:
        pg = reader.pages[pno - 1]
        pw, ph = float(pg.mediabox.width), float(pg.mediabox.height)
        txt = pg.extract_text() or ""
        lines = []
        y_cursor = 50.0
        for raw_ln in txt.splitlines():
            clean = normalize_text(raw_ln).strip()
            if not clean:
                y_cursor += 12.0
                continue
            lines.append({
                "bbox": [50.0, y_cursor, pw - 50.0, y_cursor + 11.0],
                "text": clean,
                "raw_text": clean,
                "font_size": 10.0,
                "font_name": "",
                "is_bold": False,
                "is_italic": False,
                "has_script": False,
                "has_math_symbols": bool(MATH_SYMBOL_RE.search(clean)),
                "has_greek": bool(GREEK_RE.search(clean)),
                "span_count": 1,
                "equation_number_hint": None,
            })
            y_cursor += 13.0
        pages_data.append({
            "page_pdf_index": pno,
            "printed_page_label": None,
            "width": round(pw, 2),
            "height": round(ph, 2),
            "lines": lines,
            "horizontal_rules": [],
            "images": [],
            "geometry_available": False,
            "backend_used": "pypdf",
        })
    return pages_data, total_pages


def _compute_document_body_font_size(pages_data: List[Dict[str, Any]]) -> float:
    counts: Counter = Counter()
    for pg in pages_data:
        ph = pg["height"]
        for ln in pg["lines"]:
            if ln["bbox"][1] < ph * 0.08 or ln["bbox"][3] > ph * 0.92:
                continue
            n = len(ln["text"])
            if n >= 15:
                counts[round(float(ln["font_size"]), 1)] += n
    if not counts:
        return 10.0
    return float(counts.most_common(1)[0][0])


def _detect_table_rule_bands(h_rules: List[List[float]]) -> List[List[float]]:
    """Identify candidate table vertical bands bounded by pairs of wide horizontal rules."""
    wide = sorted([r for r in h_rules if (r[2] - r[0]) >= 80.0], key=lambda r: (r[1], r[0]))
    bands: List[List[float]] = []
    for i, r0 in enumerate(wide):
        for j in range(i + 1, len(wide)):
            rj = wide[j]
            v_dist = rj[1] - r0[1]
            if v_dist > 680.0:
                break
            if v_dist >= 10.0 and abs(rj[0] - r0[0]) <= 25.0 and abs(rj[2] - r0[2]) <= 25.0:
                bands.append([min(r0[0], rj[0]) - 6.0, r0[1] - 3.0, max(r0[2], rj[2]) + 6.0, rj[3] + 3.0])
    return bands


def _in_table_band(bbox: List[float], bands: List[List[float]]) -> bool:
    xc = (bbox[0] + bbox[2]) / 2.0
    yc = (bbox[1] + bbox[3]) / 2.0
    return any(b[0] <= xc <= b[2] and b[1] <= yc <= b[3] for b in bands)


def _separate_running_elements(pages_data: List[Dict[str, Any]]) -> None:
    """Detect repeating running headers/footers & margin page numbers across pages."""
    num_pages = len(pages_data)
    top_sigs: Dict[Tuple[str, int], set] = defaultdict(set)
    bot_sigs: Dict[Tuple[str, int], set] = defaultdict(set)
    page_table_bands: Dict[int, List[List[float]]] = {}

    # Pass 1: collect candidate margin signatures with preserved y_bin (excluding table bands)
    for pg in pages_data:
        pno = pg["page_pdf_index"]
        ph = max(1.0, pg["height"])
        tbands = _detect_table_rule_bands(pg.get("horizontal_rules", []))
        page_table_bands[pno] = tbands
        for ln in pg["lines"]:
            if tbands and _in_table_band(ln["bbox"], tbands):
                continue
            y0, y1 = ln["bbox"][1], ln["bbox"][3]
            sig = _norm_running_sig(ln["text"])
            if not sig:
                continue
            y_bin = int(round((y0 / ph) * 25))
            if y1 <= ph * 0.105:
                top_sigs[(sig, y_bin)].add(pno)
            elif y0 >= ph * 0.895:
                bot_sigs[(sig, y_bin)].add(pno)

    repeating_top_bins = {(sig, yb) for (sig, yb), pset in top_sigs.items() if len(pset) >= 2}
    repeating_bot_bins = {(sig, yb) for (sig, yb), pset in bot_sigs.items() if len(pset) >= 2}

    # Pass 2: separate running elements from content lines on each page
    for pg in pages_data:
        pno = pg["page_pdf_index"]
        ph = max(1.0, pg["height"])
        tbands = page_table_bands.get(pno, [])
        running: List[Dict[str, Any]] = []
        remaining: List[Dict[str, Any]] = []

        for ln in pg["lines"]:
            if tbands and _in_table_band(ln["bbox"], tbands):
                remaining.append(ln)
                continue
            y0, y1 = ln["bbox"][1], ln["bbox"][3]
            txt = ln["text"].strip()
            sig = _norm_running_sig(txt)
            y_bin = int(round((y0 / ph) * 25))
            role: Optional[str] = None

            if y1 <= ph * 0.105:
                in_rep_top = any((sig, yb) in repeating_top_bins for yb in (y_bin - 1, y_bin, y_bin + 1))
                if in_rep_top and not CAPTION_START_RE.match(txt):
                    role = "page_number" if _is_page_number_line(txt) else "running_header"
                elif y1 <= ph * 0.080 and _is_page_number_line(txt):
                    role = "page_number"
            elif y0 >= ph * 0.895:
                in_rep_bot = any((sig, yb) in repeating_bot_bins for yb in (y_bin - 1, y_bin, y_bin + 1))
                if in_rep_bot and not CAPTION_START_RE.match(txt):
                    role = "page_number" if _is_page_number_line(txt) else "running_footer"
                elif y0 >= ph * 0.905 and _is_page_number_line(txt):
                    role = "page_number"
                elif num_pages >= 2 and y0 >= ph * 0.91 and len(txt) <= 80 and re.search(r"\bpage\s+\d+\b", txt, re.IGNORECASE):
                    role = "running_footer"

            if role:
                item = dict(ln)
                item["role"] = role
                running.append(item)
                if pg.get("printed_page_label") is None:
                    lbl = _extract_page_label_from_text(txt)
                    if lbl:
                        pg["printed_page_label"] = lbl
            else:
                remaining.append(ln)

        pg["running_elements"] = sorted(running, key=lambda x: (x["bbox"][1], x["bbox"][0]))
        pg["content_lines"] = remaining


def _separate_footnotes(
    pg: Dict[str, Any],
    body_size: float,
    in_references: bool = False,
    gutters: Optional[List[float]] = None,
) -> bool:
    """Detect bottom-of-page footnotes while protecting References sections and table rules.

    Returns updated `in_references` state for subsequent pages.
    """
    ph = max(1.0, pg["height"])
    pw = max(1.0, pg["width"])
    lines = pg["content_lines"]
    gutters = gutters or []
    num_cols = len(gutters) + 1
    col_width = pw / num_cols

    def _col_of_x(x_center: float) -> int:
        col = 0
        for g in gutters:
            if x_center >= g:
                col += 1
        return col

    # Determine per-column left margin for strict left-aligned footnote rule check
    col_x0s: Dict[int, List[float]] = defaultdict(list)
    for ln in lines:
        xc = (ln["bbox"][0] + ln["bbox"][2]) / 2.0
        col_x0s[_col_of_x(xc)].append(ln["bbox"][0])
    col_left_edge: Dict[int, float] = {}
    for c_idx in range(num_cols):
        xs = sorted(col_x0s.get(c_idx, []))
        if xs:
            col_left_edge[c_idx] = xs[max(0, int(len(xs) * 0.15))]
        else:
            col_left_edge[c_idx] = gutters[c_idx - 1] if c_idx > 0 else 0.0

    # Detect References & post-References (Appendix) boundaries on this page
    ref_starts: List[Tuple[int, float]] = []
    post_ref_starts: List[Tuple[int, float]] = []
    for ln in sorted(lines, key=lambda x: (x["bbox"][1], x["bbox"][0])):
        txt = ln["text"].strip()
        c_idx = _col_of_x((ln["bbox"][0] + ln["bbox"][2]) / 2.0)
        if REF_HEADING_RE.match(txt):
            ref_starts.append((c_idx, ln["bbox"][1]))
        elif POST_REF_HEADING_RE.match(txt) and len(txt) <= 80:
            post_ref_starts.append((c_idx, ln["bbox"][1]))

    def _is_in_ref_zone(c_idx: int, y0: float) -> bool:
        if in_references:
            # Stay in references unless an Appendix/Supplementary heading appeared earlier on this page
            for pc, py in post_ref_starts:
                if (c_idx > pc) or (c_idx == pc and y0 >= py - 2.0):
                    return False
            return True
        for rc, ry in ref_starts:
            in_after_ref = (c_idx > rc) or (c_idx == rc and y0 >= ry - 2.0) or (num_cols == 1 and y0 >= ry - 2.0)
            if in_after_ref:
                for pc, py in post_ref_starts:
                    if (pc > rc or (pc == rc and py > ry)) and ((c_idx > pc) or (c_idx == pc and y0 >= py - 2.0)):
                        return False
                return True
        return False

    next_in_references = in_references
    if ref_starts:
        next_in_references = True
    if post_ref_starts:
        last_post = max(post_ref_starts)
        last_ref = max(ref_starts) if ref_starts else (-1, -1.0)
        if last_post > last_ref:
            next_in_references = False

    # Also detect dense reference-list pages even if heading was missing or styled differently
    upper_ref_entries = sum(
        1 for ln in lines
        if ln["bbox"][1] < ph * 0.80 and REF_ENTRY_START_RE.match(ln["text"].strip())
    )
    page_looks_like_refs = upper_ref_entries >= 3

    # Exclude rules that belong to tables (paired horizontal rules of matching width)
    all_h_rules = pg.get("horizontal_rules", [])
    table_rule_indices = set()
    for i, r1 in enumerate(all_h_rules):
        for j in range(i + 1, len(all_h_rules)):
            r2 = all_h_rules[j]
            if 10.0 <= abs(r2[1] - r1[1]) <= 680.0 and abs(r1[0] - r2[0]) <= 20.0 and abs(r1[2] - r2[2]) <= 20.0:
                if (r1[2] - r1[0]) >= 80.0:
                    table_rule_indices.add(i)
                    table_rule_indices.add(j)

    # Candidate footnote separator rules: lower 38%, left-aligned to column, width <= 0.45 * col_width
    fn_rules: List[List[float]] = []
    for idx_r, r in enumerate(all_h_rules):
        if idx_r in table_rule_indices:
            continue
        rw = r[2] - r[0]
        if not (ph * 0.62 <= r[1] <= ph * 0.93 and 25.0 <= rw <= 0.45 * col_width):
            continue
        r_col = _col_of_x((r[0] + r[2]) / 2.0)
        expected_left = col_left_edge.get(r_col, 0.0)
        if abs(r[0] - expected_left) <= 25.0:
            fn_rules.append(r)

    footnotes: List[Dict[str, Any]] = []
    remaining: List[Dict[str, Any]] = []
    in_footnote_by_col: Dict[int, bool] = {}

    for ln in sorted(lines, key=lambda x: (x["bbox"][1], x["bbox"][0])):
        x0, y0, x1, y1 = ln["bbox"]
        txt = ln["text"].strip()
        sz = float(ln["font_size"])
        is_small = sz <= body_size * 0.88
        col_bucket = _col_of_x((x0 + x1) / 2.0)

        # Strictly protect References regions from being stolen as footnotes
        if _is_in_ref_zone(col_bucket, y0):
            remaining.append(ln)
            continue
        if page_looks_like_refs and REF_ENTRY_START_RE.match(txt):
            remaining.append(ln)
            continue

        # Check if directly below a valid left-aligned footnote separator rule in its column
        below_rule = False
        for r in fn_rules:
            r_col = _col_of_x((r[0] + r[2]) / 2.0)
            if r_col == col_bucket and y0 >= r[1] - 2.0 and y0 <= ph * 0.95:
                if x0 >= r[0] - 15.0 and x0 <= r[2] + 60.0:
                    below_rule = True
                    break

        starts_fn = (
            bool(FOOTNOTE_START_RE.match(txt))
            and not CAPTION_START_RE.match(txt)
            and not HEADING_START_RE.match(txt)
        )

        if below_rule and (is_small or starts_fn or in_footnote_by_col.get(col_bucket, False)):
            item = dict(ln)
            item["role"] = "footnote"
            footnotes.append(item)
            in_footnote_by_col[col_bucket] = True
        elif y0 >= ph * 0.80 and is_small and starts_fn and not page_looks_like_refs:
            item = dict(ln)
            item["role"] = "footnote"
            footnotes.append(item)
            in_footnote_by_col[col_bucket] = True
        elif y0 >= ph * 0.82 and is_small and in_footnote_by_col.get(col_bucket, False) and not CAPTION_START_RE.match(txt):
            item = dict(ln)
            item["role"] = "footnote"
            footnotes.append(item)
        else:
            remaining.append(ln)

    pg["footnote_lines"] = footnotes
    pg["content_lines"] = remaining
    return next_in_references


def _detect_column_gutters(lines: List[Dict[str, Any]], page_width: float) -> List[float]:
    """Detect vertical column gutter X-centers via horizontal occupancy projection.

    Robust against full-width titles/abstracts AND against narrow multi-column tables.
    Returns sorted list of gutter center X-coordinates (0, 1, or 2 gutters -> 1, 2, or 3 columns).
    """
    if len(lines) < 8 or page_width <= 0:
        return []

    xs0 = [ln["bbox"][0] for ln in lines]
    xs1 = [ln["bbox"][2] for ln in lines]
    min_x = min(xs0)
    max_x = max(xs1)
    content_w = max_x - min_x
    if content_w < page_width * 0.45:
        return []

    # Candidate lines that represent column-width text (exclude full-width spanning lines & tiny 1-2 char tokens)
    col_lines = [
        ln for ln in lines
        if (ln["bbox"][2] - ln["bbox"][0]) <= content_w * 0.54
        and (ln["bbox"][2] - ln["bbox"][0]) >= content_w * 0.14
        and len(ln["text"]) >= 12
    ]
    if len(col_lines) < 8:
        return []

    step = 2.0
    nbins = int(math.ceil(page_width / step)) + 1
    occ = [0] * nbins
    for ln in col_lines:
        b0 = max(0, int(math.floor(ln["bbox"][0] / step)))
        b1 = min(nbins - 1, int(math.ceil(ln["bbox"][2] / step)))
        for b in range(b0, b1 + 1):
            occ[b] += 1

    # Search interior region for clear zero/near-zero valleys
    search_lo = int(math.floor((min_x + content_w * 0.24) / step))
    search_hi = int(math.ceil((max_x - content_w * 0.24) / step))
    max_occ = max(occ[search_lo:search_hi + 1]) if search_hi > search_lo else 0
    if max_occ < 4:
        return []

    valley_thresh = max(0, int(max_occ * 0.06))
    valleys: List[Tuple[int, int]] = []
    in_v = False
    v_start = 0
    for b in range(search_lo, search_hi + 1):
        if occ[b] <= valley_thresh:
            if not in_v:
                in_v = True
                v_start = b
        else:
            if in_v:
                valleys.append((v_start, b - 1))
                in_v = False
    if in_v:
        valleys.append((v_start, search_hi))

    valid_gutters: List[Tuple[float, float]] = []  # (center_x, score)
    for vs, ve in valleys:
        width_pt = (ve - vs + 1) * step
        if width_pt < 8.0:
            continue
        gx = ((vs + ve) / 2.0) * step
        left_cnt = sum(1 for ln in col_lines if ln["bbox"][2] <= gx + 4.0)
        right_cnt = sum(1 for ln in col_lines if ln["bbox"][0] >= gx - 4.0)
        if left_cnt >= 4 and right_cnt >= 4:
            # Verify vertical spread on both sides (avoid mistaking a 2-row table for 2 columns)
            left_ys = [ln["bbox"][1] for ln in col_lines if ln["bbox"][2] <= gx + 4.0]
            right_ys = [ln["bbox"][1] for ln in col_lines if ln["bbox"][0] >= gx - 4.0]
            if (max(left_ys) - min(left_ys)) >= 40.0 and (max(right_ys) - min(right_ys)) >= 40.0:
                balance = min(left_cnt, right_cnt) / max(left_cnt, right_cnt)
                score = width_pt * (0.5 + balance) * min(left_cnt, right_cnt)
                valid_gutters.append((gx, score))

    if not valid_gutters:
        return []

    # Check if 2-column (single central gutter near 50%) vs 3-column (two gutters near 33% & 67%)
    mid_x = min_x + content_w * 0.5
    central = [g for g in valid_gutters if abs(g[0] - mid_x) <= content_w * 0.12]
    if central:
        best = max(central, key=lambda g: g[1])
        return [round(best[0], 2)]

    # Try 3-column pair near 1/3 and 2/3
    t1 = min_x + content_w / 3.0
    t2 = min_x + 2.0 * content_w / 3.0
    g_left = [g for g in valid_gutters if abs(g[0] - t1) <= content_w * 0.10]
    g_right = [g for g in valid_gutters if abs(g[0] - t2) <= content_w * 0.10]
    if g_left and g_right:
        b1 = max(g_left, key=lambda g: g[1])[0]
        b2 = max(g_right, key=lambda g: g[1])[0]
        if (b2 - b1) >= content_w * 0.22:
            return [round(b1, 2), round(b2, 2)]

    # Fallback: single strongest gutter
    best = max(valid_gutters, key=lambda g: g[1])
    return [round(best[0], 2)]


def _assign_bands_and_order_lines(
    lines: List[Dict[str, Any]],
    gutters: List[float],
    page_width: float,
) -> List[Dict[str, Any]]:
    """Decompose page into alternating full-width spanning bands and multi-column bands.

    Ensures full-width titles/abstracts/wide tables appear in exact vertical position
    while multi-column bands read strictly column-by-column left-to-right, top-to-bottom.
    """
    if not lines:
        return []

    if not gutters:
        ordered = sorted(lines, key=lambda ln: (round(ln["bbox"][1], 1), ln["bbox"][0]))
        for ln in ordered:
            ln["column_index"] = 0
            ln["band_index"] = 0
            ln["is_spanning"] = False
        return ordered

    # Tag each line as spanning or belonging to a column index
    tagged: List[Dict[str, Any]] = []
    for ln in lines:
        x0, y0, x1, y1 = ln["bbox"]
        xc = (x0 + x1) / 2.0
        crosses = any((x0 < g - 10.0 and x1 > g + 10.0) for g in gutters)
        item = dict(ln)
        if crosses:
            item["is_spanning"] = True
            item["column_index"] = -1
        else:
            col = 0
            for g in gutters:
                if xc >= g:
                    col += 1
            item["is_spanning"] = False
            item["column_index"] = col
        tagged.append(item)

    # Propagate is_spanning=True to short trailing lines directly beneath a spanning block
    # (prevents truncating the last short line of a full-width Title or Abstract).
    tagged_y = sorted(tagged, key=lambda x: (x["bbox"][1], x["bbox"][0]))
    for idx_t, ln in enumerate(tagged_y):
        if ln["is_spanning"]:
            continue
        ly0, ly1 = ln["bbox"][1], ln["bbox"][3]
        lyc = (ly0 + ly1) / 2.0
        # Find nearest preceding spanning line above ln
        prev_span = None
        for j in range(idx_t - 1, -1, -1):
            cand = tagged_y[j]
            if cand["is_spanning"] and cand["bbox"][3] <= ly0 + 2.5:
                prev_span = cand
                break
        if prev_span is None:
            continue
        prev_h = max(6.0, prev_span["bbox"][3] - prev_span["bbox"][1])
        gap = ly0 - prev_span["bbox"][3]
        if gap > 1.4 * prev_h:
            continue
        if abs(float(ln["font_size"]) - float(prev_span["font_size"])) > 1.5:
            continue
        if HEADING_START_RE.match(ln["text"].strip()):
            continue
        # Ensure no opposite-column line sits at the same Y-level (which would indicate multi-column body)
        has_parallel_col = any(
            (other is not ln)
            and (not other["is_spanning"])
            and (other["column_index"] != ln["column_index"])
            and abs(((other["bbox"][1] + other["bbox"][3]) / 2.0) - lyc) <= 1.2 * prev_h
            for other in tagged_y
        )
        if not has_parallel_col:
            ln["is_spanning"] = True
            ln["column_index"] = -1

    # Sort spanning lines vertically to define Y split boundaries
    spanning_lines = sorted([x for x in tagged if x["is_spanning"]], key=lambda x: (x["bbox"][1], x["bbox"][0]))
    col_lines = [x for x in tagged if not x["is_spanning"]]

    # Merge adjacent spanning lines into contiguous spanning Y-intervals (if no column lines sit between them)
    span_groups: List[Dict[str, Any]] = []
    for sl in spanning_lines:
        if not span_groups:
            span_groups.append({"y0": sl["bbox"][1], "y1": sl["bbox"][3], "lines": [sl]})
        else:
            prev = span_groups[-1]
            # Check if any multi-column lines lie vertically between prev.y1 and sl.y0
            has_col_between = any(
                (cl["bbox"][1] + cl["bbox"][3]) / 2.0 > prev["y1"] + 2.0
                and (cl["bbox"][1] + cl["bbox"][3]) / 2.0 < sl["bbox"][1] - 2.0
                for cl in col_lines
            )
            if not has_col_between:
                prev["y1"] = max(prev["y1"], sl["bbox"][3])
                prev["lines"].append(sl)
            else:
                span_groups.append({"y0": sl["bbox"][1], "y1": sl["bbox"][3], "lines": [sl]})

    # Build alternating vertical bands: [col_band_0, span_0, col_band_1, span_1, ..., col_band_k]
    bands: List[Tuple[float, List[Dict[str, Any]]]] = []
    prev_y = -1e9
    assigned_ids = set()

    for sg in span_groups:
        above = [
            cl for cl in col_lines
            if id(cl) not in assigned_ids and prev_y <= (cl["bbox"][1] + cl["bbox"][3]) / 2.0 < sg["y0"]
        ]
        if above:
            above.sort(key=lambda x: (x["column_index"], round(x["bbox"][1], 1), x["bbox"][0]))
            bands.append((min(x["bbox"][1] for x in above), above))
            assigned_ids.update(id(x) for x in above)

        sg_lines = sorted(sg["lines"], key=lambda x: (round(x["bbox"][1], 1), x["bbox"][0]))
        bands.append((sg["y0"], sg_lines))
        assigned_ids.update(id(x) for x in sg_lines)
        prev_y = sg["y1"]

    below = [cl for cl in col_lines if id(cl) not in assigned_ids and (cl["bbox"][1] + cl["bbox"][3]) / 2.0 >= prev_y]
    if below:
        below.sort(key=lambda x: (x["column_index"], round(x["bbox"][1], 1), x["bbox"][0]))
        bands.append((min(x["bbox"][1] for x in below), below))
        assigned_ids.update(id(x) for x in below)

    # Edge case: any column line whose midpoint fell inside a spanning group's y0..y1 —
    # insert at its true Y coordinate instead of dumping at page end!
    leftovers = [cl for cl in col_lines if id(cl) not in assigned_ids]
    if leftovers:
        leftovers.sort(key=lambda x: (round(x["bbox"][1], 1), x["column_index"], x["bbox"][0]))
        for ln in leftovers:
            bands.append((ln["bbox"][1], [ln]))
        bands.sort(key=lambda item: item[0])

    result: List[Dict[str, Any]] = []
    for b_idx, (_by0, blines) in enumerate(bands):
        for ln in blines:
            ln["band_index"] = b_idx
        result.extend(blines)

    return result


def _group_ordered_lines_into_blocks(
    ordered_lines: List[Dict[str, Any]],
    body_size: float,
    page_no: int,
    printed_label: Optional[str],
    geometry_available: bool,
    backend_used: str,
) -> List[Dict[str, Any]]:
    """Group consecutive ordered lines in the same band+column into coherent blocks."""
    if not ordered_lines:
        return []

    # Estimate typical left margin per (band_index, column_index)
    col_x0s: Dict[Tuple[int, int], List[float]] = defaultdict(list)
    col_widths: Dict[Tuple[int, int], List[float]] = defaultdict(list)
    for ln in ordered_lines:
        key = (ln["band_index"], ln["column_index"])
        col_x0s[key].append(ln["bbox"][0])
        col_widths[key].append(ln["bbox"][2] - ln["bbox"][0])

    col_left: Dict[Tuple[int, int], float] = {
        k: sorted(v)[max(0, int(len(v) * 0.15))] for k, v in col_x0s.items()
    }
    col_max_w: Dict[Tuple[int, int], float] = {
        k: max(v) if v else 200.0 for k, v in col_widths.items()
    }

    raw_groups: List[List[Dict[str, Any]]] = [[ordered_lines[0]]]

    for ln in ordered_lines[1:]:
        prev = raw_groups[-1][-1]
        same_col = (ln["band_index"] == prev["band_index"]) and (ln["column_index"] == prev["column_index"])
        if not same_col:
            raw_groups.append([ln])
            continue

        prev_h = max(6.0, prev["bbox"][3] - prev["bbox"][1])
        v_gap = ln["bbox"][1] - prev["bbox"][3]
        size_diff = abs(ln["font_size"] - prev["font_size"])
        key = (ln["band_index"], ln["column_index"])
        base_x0 = col_left.get(key, ln["bbox"][0])
        max_w = max(50.0, col_max_w.get(key, 200.0))

        prev_txt = prev["text"].strip()
        curr_txt = ln["text"].strip()
        prev_w = prev["bbox"][2] - prev["bbox"][0]

        should_split = False
        # 1. Negative vertical jump or large paragraph gap
        if v_gap < -prev_h * 0.6 or v_gap > max(prev_h * 0.78, 6.5):
            should_split = True
        # 2. Significant font size change
        elif size_diff > 1.1:
            should_split = True
        # 3. Bold heading break
        elif prev["is_bold"] != ln["is_bold"] and (
            (prev["is_bold"] and len(prev_txt) <= 120 and not prev_txt.endswith(","))
            or (ln["is_bold"] and (HEADING_START_RE.match(curr_txt) or CAPTION_START_RE.match(curr_txt)))
        ):
            should_split = True
        # 4. Explicit structural markers
        elif CAPTION_START_RE.match(curr_txt) or REF_ENTRY_START_RE.match(curr_txt):
            should_split = True
        elif HEADING_START_RE.match(curr_txt) and (ln["is_bold"] or ln["font_size"] >= body_size + 0.5):
            should_split = True
        # 5. Equation line isolation
        elif ln.get("equation_number_hint") or prev.get("equation_number_hint"):
            should_split = True
        # 6. First-line paragraph indent after completed previous line
        elif (ln["bbox"][0] - base_x0) >= 8.0 and (
            TERMINAL_PUNCT_RE.search(prev_txt) or prev_w < max_w * 0.82
        ):
            should_split = True
        # 7. Short previous line ending a sentence followed by capitalized new line (flush-left paragraph style)
        elif (
            prev_w < max_w * 0.72
            and TERMINAL_PUNCT_RE.search(prev_txt)
            and curr_txt
            and (curr_txt[0].isupper() or curr_txt[0].isdigit())
            and v_gap > prev_h * 0.22
        ):
            should_split = True

        if should_split:
            raw_groups.append([ln])
        else:
            raw_groups[-1].append(ln)

    blocks: List[Dict[str, Any]] = []
    for idx, grp in enumerate(raw_groups, start=1):
        block_id = f"p{page_no}_b{idx}"
        joined_text = join_lines_cleanly([l["text"] for l in grp])
        joined_raw = "\n".join(l["raw_text"] for l in grp)
        bbox = bbox_union([l["bbox"] for l in grp]) if geometry_available else None
        garble = analyze_garble(joined_raw)
        sizes = [l["font_size"] for l in grp]
        avg_size = round(sum(sizes) / len(sizes), 2)
        bold_ratio = sum(1 for l in grp if l["is_bold"]) / len(grp)
        italic_ratio = sum(1 for l in grp if l["is_italic"]) / len(grp)
        eq_hint = next((l["equation_number_hint"] for l in grp if l.get("equation_number_hint")), None)

        # Preliminary block role
        role = "body"
        if eq_hint:
            role = "equation"
        elif CAPTION_START_RE.match(joined_text):
            role = "caption"

        blocks.append({
            "block_id": block_id,
            "page_pdf_index": page_no,
            "printed_page_label": printed_label,
            "band_index": grp[0]["band_index"],
            "column_index": grp[0]["column_index"],
            "is_spanning": bool(grp[0]["is_spanning"]),
            "role": role,
            "bbox": bbox,
            "line_count": len(grp),
            "text": joined_text,
            "raw_text": joined_raw,
            "font_stats": {
                "avg_size": avg_size,
                "max_size": max(sizes),
                "min_size": min(sizes),
                "bold_ratio": round(bold_ratio, 2),
                "italic_ratio": round(italic_ratio, 2),
                "dominant_font": grp[0].get("font_name", ""),
            },
            "features": {
                "has_script": any(l["has_script"] for l in grp),
                "has_math_symbols": any(l["has_math_symbols"] for l in grp),
                "has_greek": any(l["has_greek"] for l in grp),
                "equation_number_hint": eq_hint,
                "garble": garble,
            },
            "continued_from": None,
            "continued_to": None,
            "provenance": {
                "backend": backend_used,
                "geometry_available": geometry_available,
                "status": "garbled_glyph" if garble["is_garbled"] else "reported",
            },
        })
    return blocks


def _link_cross_column_and_cross_page_continuations(
    all_blocks: List[Dict[str, Any]],
    body_size: float,
) -> List[Dict[str, Any]]:
    """Link paragraphs split across columns or adjacent pages and build stitched logical paragraphs."""
    body_blocks = [b for b in all_blocks if b["role"] == "body"]
    by_id = {b["block_id"]: b for b in all_blocks}

    for i in range(len(body_blocks) - 1):
        prev_b = body_blocks[i]
        curr_b = body_blocks[i + 1]

        same_page_next_col = (
            prev_b["page_pdf_index"] == curr_b["page_pdf_index"]
            and prev_b["band_index"] == curr_b["band_index"]
            and curr_b["column_index"] == prev_b["column_index"] + 1
            and prev_b["column_index"] >= 0
        )
        next_page_first = curr_b["page_pdf_index"] == prev_b["page_pdf_index"] + 1

        if not (same_page_next_col or next_page_first):
            continue

        ptxt = prev_b["text"].strip()
        ctxt = curr_b["text"].strip()
        if not ptxt or not ctxt:
            continue
        # Do not stitch headings, captions, or references
        if (
            HEADING_START_RE.match(ctxt)
            or CAPTION_START_RE.match(ctxt)
            or REF_ENTRY_START_RE.match(ctxt)
            or HEADING_START_RE.match(ptxt) and len(ptxt) < 90
        ):
            continue
        if prev_b["font_stats"]["bold_ratio"] >= 0.8 or curr_b["font_stats"]["bold_ratio"] >= 0.8:
            continue
        if abs(prev_b["font_stats"]["avg_size"] - curr_b["font_stats"]["avg_size"]) > 1.3:
            continue
        if abs(prev_b["font_stats"]["avg_size"] - body_size) > 2.0:
            continue

        ends_hyphen = should_dehyphenate(ptxt, ctxt)
        ends_incomplete = not bool(TERMINAL_PUNCT_RE.search(ptxt))
        starts_lower = bool(re.match(r"^[a-z]", ctxt))
        starts_cjk_or_comma = bool(re.match(r"^[\u4e00-\u9fff,;)\]]", ctxt))

        if ends_hyphen or (ends_incomplete and (starts_lower or starts_cjk_or_comma)):
            prev_b["continued_to"] = curr_b["block_id"]
            curr_b["continued_from"] = prev_b["block_id"]

    # Assemble stitched logical paragraphs
    stitched: List[Dict[str, Any]] = []
    visited = set()
    for b in body_blocks:
        bid = b["block_id"]
        if bid in visited or b["continued_from"] is not None:
            continue
        chain = [b]
        visited.add(bid)
        cur = b
        while cur["continued_to"] and cur["continued_to"] in by_id and cur["continued_to"] not in visited:
            nxt = by_id[cur["continued_to"]]
            chain.append(nxt)
            visited.add(nxt["block_id"])
            cur = nxt
        if len(chain) > 1:
            combined_text = join_lines_cleanly([c["text"] for c in chain])
            stitched.append({
                "stitched_id": f"stitch_{chain[0]['block_id']}_to_{chain[-1]['block_id']}",
                "source_block_ids": [c["block_id"] for c in chain],
                "page_span": [chain[0]["page_pdf_index"], chain[-1]["page_pdf_index"]],
                "text": combined_text,
            })
    return stitched


def run_layout_extraction(
    pdf_path: Path,
    out_path: Path,
    page_spec: Optional[str] = None,
    force_backend: str = "auto",
) -> Dict[str, Any]:
    ts = utc_now_iso()
    backends = detect_backends()

    # Determine page count first to resolve page_spec
    pymupdf = import_pymupdf()
    total_est = 0
    if pymupdf and force_backend in ("auto", "pymupdf"):
        try:
            d = pymupdf.open(str(pdf_path))
            if d.needs_pass and not d.authenticate(""):
                d.close()
                raise RuntimeError("PDF is password-protected.")
            total_est = len(d)
            d.close()
        except Exception:
            total_est = 0

    if total_est == 0:
        pypdf = import_optional("pypdf")
        if pypdf:
            try:
                r = pypdf.PdfReader(str(pdf_path))
                if r.is_encrypted and not r.decrypt(""):
                    raise RuntimeError("PDF is password-protected.")
                total_est = len(r.pages)
            except Exception:
                total_est = 0

    selected = parse_page_spec(page_spec, total_est) if total_est > 0 else []

    chosen_order = (
        [force_backend]
        if force_backend != "auto"
        else backends["extraction_order"]
    )
    pages_data: Optional[List[Dict[str, Any]]] = None
    total_pages = total_est
    backend_used = "none"
    errors: List[str] = []

    for bk in chosen_order:
        try:
            if bk == "pymupdf" and backends["python_libs"]["pymupdf"]:
                pages_data, total_pages = _extract_raw_pages_pymupdf(pdf_path, selected or list(range(1, total_est + 1)))
                backend_used = "pymupdf"
                break
            if bk == "pdfplumber" and backends["python_libs"]["pdfplumber"]:
                pages_data, total_pages = _extract_raw_pages_pdfplumber(pdf_path, selected or list(range(1, total_est + 1)))
                backend_used = "pdfplumber"
                break
            if bk == "poppler" and (backends["cli_tools"]["pdftohtml"] or backends["cli_tools"]["pdftotext"]):
                pages_data, total_pages = _extract_raw_pages_poppler(pdf_path, selected, backends)
                backend_used = pages_data[0]["backend_used"] if pages_data else "poppler"
                break
            if bk == "pypdf" and backends["python_libs"]["pypdf"]:
                pages_data, total_pages = _extract_raw_pages_pypdf(pdf_path, selected or list(range(1, total_est + 1)))
                backend_used = "pypdf"
                break
        except Exception as exc:
            errors.append(f"{bk}: {exc}")

    if pages_data is None:
        result = {
            "schema_version": "1.0.0",
            "created_at": ts,
            "pdf_path": str(pdf_path),
            "success": False,
            "backend_used": "none",
            "errors": errors or ["No PDF extraction backend available."],
            "page_count": total_pages,
            "body_font_size": None,
            "pages": [],
            "blocks": [],
            "running_elements": [],
            "footnotes": [],
            "stitched_paragraphs": [],
        }
        write_json_atomic(out_path, result)
        return result

    body_size = _compute_document_body_font_size(pages_data)
    _separate_running_elements(pages_data)

    all_blocks: List[Dict[str, Any]] = []
    all_running: List[Dict[str, Any]] = []
    all_footnotes: List[Dict[str, Any]] = []
    pages_summary: List[Dict[str, Any]] = []

    in_references = False
    for pg in pages_data:
        pno = pg["page_pdf_index"]
        pw = pg["width"]
        prelim_gutters = _detect_column_gutters(pg["content_lines"], pw) if pg["geometry_available"] else []
        in_references = _separate_footnotes(pg, body_size, in_references=in_references, gutters=prelim_gutters)

        gutters = _detect_column_gutters(pg["content_lines"], pw) if pg["geometry_available"] else []
        ordered_lines = _assign_bands_and_order_lines(pg["content_lines"], gutters, pw)
        page_blocks = _group_ordered_lines_into_blocks(
            ordered_lines=ordered_lines,
            body_size=body_size,
            page_no=pno,
            printed_label=pg.get("printed_page_label"),
            geometry_available=pg["geometry_available"],
            backend_used=pg["backend_used"],
        )

        # Assign deterministic IDs for running elements and footnotes
        for r_idx, relem in enumerate(pg["running_elements"], start=1):
            all_running.append({
                "element_id": f"p{pno}_r{r_idx}",
                "page_pdf_index": pno,
                "printed_page_label": pg.get("printed_page_label"),
                "role": relem["role"],
                "bbox": relem["bbox"],
                "text": relem["text"],
            })

        # Group consecutive footnote lines on the page into footnote blocks
        fn_groups: List[List[Dict[str, Any]]] = []
        for fl in pg["footnote_lines"]:
            if not fn_groups or FOOTNOTE_START_RE.match(fl["text"].strip()):
                fn_groups.append([fl])
            else:
                fn_groups[-1].append(fl)
        for f_idx, fgrp in enumerate(fn_groups, start=1):
            ftext = join_lines_cleanly([l["text"] for l in fgrp])
            m_mark = re.match(r"^\s*(\*{1,3}|†|‡|§|¶|\[\d{1,2}\]|\d{1,2}|[a-z])(?:\s+|$)", ftext)
            all_footnotes.append({
                "footnote_id": f"p{pno}_fn{f_idx}",
                "page_pdf_index": pno,
                "printed_page_label": pg.get("printed_page_label"),
                "marker": m_mark.group(1) if m_mark else None,
                "bbox": bbox_union([l["bbox"] for l in fgrp]) if pg["geometry_available"] else None,
                "text": ftext,
            })

        all_blocks.extend(page_blocks)
        pages_summary.append({
            "page_pdf_index": pno,
            "printed_page_label": pg.get("printed_page_label"),
            "width": pg["width"],
            "height": pg["height"],
            "detected_gutters": gutters,
            "estimated_columns": len(gutters) + 1,
            "block_count": len(page_blocks),
            "running_element_count": len(pg["running_elements"]),
            "footnote_count": len(fn_groups),
            "horizontal_rules": pg.get("horizontal_rules", []),
            "images": pg.get("images", []),
            "geometry_available": pg["geometry_available"],
        })

    stitched = _link_cross_column_and_cross_page_continuations(all_blocks, body_size)

    result = {
        "schema_version": "1.0.0",
        "created_at": ts,
        "pdf_path": str(pdf_path.resolve()),
        "success": True,
        "backend_used": backend_used,
        "fallback_errors": errors,
        "page_count": total_pages,
        "body_font_size": body_size,
        "pages": pages_summary,
        "blocks": all_blocks,
        "running_elements": all_running,
        "footnotes": all_footnotes,
        "stitched_paragraphs": stitched,
    }
    write_json_atomic(out_path, result)
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description="Extract layout-aware blocks and reading order from PDF.")
    parser.add_argument("--pdf", required=True, help="Path to PDF file")
    parser.add_argument("--out", required=True, help="Output layout JSON path")
    parser.add_argument("--pages", default=None, help="Optional 1-based page specification")
    parser.add_argument("--force-backend", default="auto", choices=["auto", "pymupdf", "pdfplumber", "poppler", "pypdf"])
    args = parser.parse_args()

    res = run_layout_extraction(Path(args.pdf), Path(args.out), page_spec=args.pages, force_backend=args.force_backend)
    print(
        f"[layout] success={res['success']} backend={res['backend_used']} "
        f"blocks={len(res['blocks'])} running={len(res['running_elements'])} "
        f"footnotes={len(res['footnotes'])} stitched={len(res['stitched_paragraphs'])}"
    )
    return 0 if res["success"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
