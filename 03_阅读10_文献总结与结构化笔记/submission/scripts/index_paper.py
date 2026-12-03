#!/usr/bin/env python3
"""Stage 2: Layout-aware multi-format extraction & section-faithful source indexing.

Supports PDF (pymupdf -> pdfplumber -> pdftotext -> pypdf + optional OCR fallback),
Markdown, plain text, LaTeX, HTML (stdlib html.parser), DOCX (python-docx with
stdlib zip/XML fallback), and JSON.

Key capabilities:
- Repeating running header/footer detection & stripping (PDF)
- Multi-column (2-column + full-width header/caption) reading-order reconstruction
- Cross-line hyphenation & ligature repair
- Scanned / image-only, encrypted, and garbled-encoding page diagnostics
- Native multi-level section hierarchy preservation (IMRaD & non-IMRaD papers)
- Fine-grained paragraph indexing (p{page}_b{idx:03d}), captions, refs, numbers, acronyms
- Emits paper_index.json, compact reading_outline.md (with reading batches), and
  per-section annotated text files under sections_text/ for low-token DeepSeek reading.
"""

from __future__ import annotations

import argparse
import html.parser
import json
import re
import shutil
import statistics
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
import xml.etree.ElementTree as ET
import zipfile
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from common import (  # noqa: E402
    ensure_dir,
    estimate_tokens,
    extract_acronyms_from_text,
    extract_numbers,
    extract_refs,
    import_pymupdf,
    normalize_text,
    read_json,
    read_text_utf8,
    repair_hyphenation,
    sha256_file,
    utc_now_iso,
    write_json,
    write_text_utf8,
)

# Caption regexes
RE_FIG_CAPTION = re.compile(
    r"^(?:Fig(?:ure)?\.?\s*(\d+[A-Za-z]?)|Extended\s+Data\s+Fig\.?\s*(\d+[A-Za-z]?)|"
    r"Supplementary\s+Fig(?:ure)?\.?\s*(\d+[A-Za-z]?)|图\s*(\d+[A-Za-z]?))\s*[:.\-—]?\s+",
    re.IGNORECASE,
)
RE_TABLE_CAPTION = re.compile(
    r"^(?:Table\s*(\d+[A-Za-z]?)|Supplementary\s+Table\s*(\d+[A-Za-z]?)|表\s*(\d+[A-Za-z]?))\s*[:.\-—]?\s+",
    re.IGNORECASE,
)

# Canonical unnumbered academic section headings (lowercased)
CANONICAL_HEADINGS: Dict[str, str] = {
    "abstract": "abstract",
    "summary": "abstract",
    "摘要": "abstract",
    "内容提要": "abstract",
    "introduction": "body",
    "background": "body",
    "related work": "body",
    "literature review": "body",
    "methods": "body",
    "methodology": "body",
    "materials and methods": "body",
    "experimental": "body",
    "experimental section": "body",
    "experimental design": "body",
    "experimental setup": "body",
    "experiments": "body",
    "results": "body",
    "results and discussion": "body",
    "discussion": "body",
    "analysis": "body",
    "ablation study": "body",
    "limitations": "limitations",
    "limitations and future work": "limitations",
    "limitations and conclusion": "limitations",
    "limitations and conclusions": "limitations",
    "conclusion": "conclusion",
    "conclusions": "conclusion",
    "concluding remarks": "conclusion",
    "summary and conclusions": "conclusion",
    "future work": "conclusion",
    "references": "references",
    "bibliography": "references",
    "works cited": "references",
    "acknowledgments": "backmatter",
    "acknowledgements": "backmatter",
    "funding": "backmatter",
    "data availability": "backmatter",
    "code availability": "backmatter",
    "data and code availability": "backmatter",
    "author contributions": "backmatter",
    "competing interests": "backmatter",
    "conflict of interest": "backmatter",
    "ethics statement": "backmatter",
    "appendix": "appendix",
    "appendices": "appendix",
    "supplementary information": "appendix",
    "supplementary material": "appendix",
    "supporting information": "appendix",
    "引言": "body",
    "绪论": "body",
    "研究背景": "body",
    "相关工作": "body",
    "研究方法": "body",
    "方法": "body",
    "材料与方法": "body",
    "实验设计": "body",
    "实验": "body",
    "结果": "body",
    "结果与讨论": "body",
    "讨论": "body",
    "局限性": "limitations",
    "局限与展望": "limitations",
    "结论": "conclusion",
    "结论与展望": "conclusion",
    "总结": "conclusion",
    "参考文献": "references",
    "致谢": "backmatter",
    "附录": "appendix",
    "数据可用性": "backmatter",
    "代码可用性": "backmatter",
}

RE_NUMBERED_HEADING = re.compile(
    r"^(?P<num>(?:\d+(?:\.\d+){0,3})|(?:[IVX]{1,5}\.)|(?:[A-Z]\.)|(?:[一二三四五六七八九十]+[、\.])|(?:第[一二三四五六七八九十\d]+[章节]))"
    r"\.?\s+(?P<title>.+)$"
)
RE_APPENDIX_HEADING = re.compile(
    r"^(?P<num>(?:Appendix|Supplementary\s+Note|Supplementary\s+Section|附录)\s*[A-Z0-9]+)\s*[:.\-—]?\s*(?P<title>.*)$",
    re.IGNORECASE,
)


def _classify_section_role(title: str, raw_heading: str) -> str:
    """Classify a heading into semantic section role without altering its native title."""
    clean = re.sub(r"[^a-z\u4e00-\u9fff\s]+", " ", title.lower()).strip()
    clean = re.sub(r"\s+", " ", clean)
    if clean in CANONICAL_HEADINGS:
        return CANONICAL_HEADINGS[clean]
    if any(k in clean for k in ("references", "bibliography", "参考文献")):
        return "references"
    if any(k in clean for k in ("abstract", "摘要")):
        return "abstract"
    if any(k in clean for k in ("limitation", "局限")):
        return "limitations"
    if any(k in clean for k in ("conclusion", "concluding", "结论")):
        return "conclusion"
    if any(k in clean for k in ("appendix", "supplementary", "supporting information", "附录")):
        return "appendix"
    if any(
        k in clean
        for k in (
            "acknowledg",
            "funding",
            "data availability",
            "code availability",
            "competing interest",
            "conflict of interest",
            "author contribution",
            "ethics",
            "致谢",
        )
    ):
        return "backmatter"
    if RE_APPENDIX_HEADING.match(raw_heading.strip()):
        return "appendix"
    return "body"


def _detect_caption(text: str) -> Tuple[bool, Optional[str], Optional[str]]:
    """Detect whether a paragraph is a Figure or Table caption."""
    s = text.strip()
    m_fig = RE_FIG_CAPTION.match(s)
    if m_fig:
        num = next((g for g in m_fig.groups() if g), "")
        label = f"Fig. {num}" if num else "Fig."
        return True, "figure", label
    m_tab = RE_TABLE_CAPTION.match(s)
    if m_tab:
        num = next((g for g in m_tab.groups() if g), "")
        label = f"Table {num}" if num else "Table"
        return True, "table", label
    return False, None, None


def _heading_level_from_number(num_str: str) -> int:
    """Infer native heading depth from section numbering."""
    ns = num_str.strip().rstrip(".")
    if re.match(r"^\d+(?:\.\d+)*$", ns):
        return min(4, ns.count(".") + 1)
    if re.match(r"^[IVX]+$", ns):
        return 1
    if re.match(r"^[A-Z]$", ns):
        return 2
    if re.match(r"^第", ns) or re.match(r"^[一二三四五六七八九十]", ns):
        return 1
    return 1


def _detect_heading(
    text: str,
    font_size: Optional[float],
    is_bold: bool,
    body_font_size: Optional[float],
    in_references: bool,
    explicit_level: Optional[int] = None,
    allow_unnumbered_typo: bool = True,
) -> Optional[Tuple[str, str, int]]:
    """Return (number, title, level) if block is a native section heading, else None."""
    s = normalize_text(text)
    if not s or len(s) > 160:
        return None

    # Explicit heading (from Markdown / HTML / DOCX / LaTeX)
    if explicit_level is not None and explicit_level >= 1:
        m_num = RE_NUMBERED_HEADING.match(s)
        if m_num:
            return m_num.group("num").rstrip("."), m_num.group("title").strip(), explicit_level
        m_app = RE_APPENDIX_HEADING.match(s)
        if m_app:
            title = m_app.group("title").strip() or m_app.group("num").strip()
            return m_app.group("num").strip(), title, explicit_level
        return "", s, explicit_level

    # Reject captions or obvious equations/citations
    is_cap, _, _ = _detect_caption(s)
    if is_cap:
        return None
    if re.match(r"^\[\d+\]", s):
        return None

    # Once inside References, only exit if an explicit Appendix / Supplementary heading appears
    if in_references:
        m_app = RE_APPENDIX_HEADING.match(s)
        if m_app:
            title = m_app.group("title").strip() or m_app.group("num").strip()
            return m_app.group("num").strip(), title, 1
        clean_low = re.sub(r"[^a-z\u4e00-\u9fff\s]+", "", s.lower()).strip()
        if clean_low in {"appendix", "appendices", "supplementary information", "supporting information", "附录"}:
            return "", s, 1
        return None

    # Reject multi-sentence body paragraphs
    if s.count(". ") >= 2 or len(s.split()) > 22:
        return None

    # 1. Exact canonical unnumbered heading (with optional trailing colon)
    canonical_key = re.sub(r"[:：]+$", "", s).strip().lower()
    if canonical_key in CANONICAL_HEADINGS:
        return "", re.sub(r"[:：]+$", "", s).strip(), 1

    # 2. Appendix / Supplementary heading
    m_app = RE_APPENDIX_HEADING.match(s)
    if m_app and len(s) <= 100:
        title = m_app.group("title").strip() or m_app.group("num").strip()
        return m_app.group("num").strip(), title, 1

    # 3. Numbered heading (e.g., "1 Introduction", "2.1 Materials and Apparatus")
    m_num = RE_NUMBERED_HEADING.match(s)
    if m_num:
        num_str = m_num.group("num").strip().rstrip(".")
        title_str = m_num.group("title").strip()
        # Reject years or numeric quantities like "2023 results..." or "10 mg sample..."
        if re.match(r"^(?:19|20)\d{2}$", num_str):
            return None
        if re.match(r"^(?:mg|g|kg|ml|l|cm|mm|nm|um|%|mV|V|K|C|s|h|min|wt%|mol%)\b", title_str, re.IGNORECASE):
            return None
        # Reject lowercase narrative continuations unless bold or larger font
        typo_heading = bool(
            is_bold or (font_size is not None and body_font_size is not None and font_size >= body_font_size * 1.04)
        )
        starts_upper_or_cjk = bool(title_str and (title_str[0].isupper() or "\u4e00" <= title_str[0] <= "\u9fff"))
        ends_like_sentence = title_str.endswith(".") and not title_str.endswith("etc.")
        if starts_upper_or_cjk and (not ends_like_sentence or typo_heading):
            # Guard against standalone numbered list items inside body when font metadata proves normal body text
            if font_size is not None and body_font_size is not None:
                # If integer only > 20, probably not a section number
                if re.match(r"^\d+$", num_str) and int(num_str) > 20:
                    return None
                if not typo_heading and len(title_str) > 85:
                    return None
            level = _heading_level_from_number(num_str)
            return num_str, title_str, level

    # 4. Typography-signaled unnumbered heading (for Nature / Science / custom sections)
    if allow_unnumbered_typo and font_size is not None and body_font_size is not None:
        size_ratio = font_size / max(body_font_size, 1.0)
        if len(s) <= 95 and not s.endswith((".", ",", ";", "?", "!")) and not re.match(r"^\d", s):
            if size_ratio >= 1.12 or (is_bold and size_ratio >= 1.01 and len(s.split()) <= 12):
                # Avoid author/affiliation lines containing emails or too many commas
                if "@" not in s and s.count(",") <= 2:
                    lvl = 1 if size_ratio >= 1.18 else 2
                    return "", s, lvl

    return None


def _normalize_header_footer_key(text: str) -> str:
    """Normalize a margin line by replacing digits with # to spot repeating headers/footers."""
    s = normalize_text(text).lower()
    s = re.sub(r"\d+", "#", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def _order_page_blocks(blocks: List[Dict[str, Any]], page_width: float) -> Tuple[List[Dict[str, Any]], str, List[str]]:
    """Reconstruct reading order for single-column or 2-column scientific PDF pages.

    Splits blocks into full-width bands (title, abstract, wide figures/tables) and
    left/right column segments between full-width bands.
    """
    if not blocks or page_width <= 0:
        return blocks, "single_column", []

    mid = page_width * 0.5
    full_blocks: List[Dict[str, Any]] = []
    left_blocks: List[Dict[str, Any]] = []
    right_blocks: List[Dict[str, Any]] = []

    for b in blocks:
        x0, y0, x1, y1 = b["bbox"]
        w = max(0.0, x1 - x0)
        # Full-width if spanning meaningfully across the midline or wide > 58% page width
        if (x0 < page_width * 0.42 and x1 > page_width * 0.58) or (w > page_width * 0.58):
            b["column"] = "full"
            full_blocks.append(b)
        elif x1 <= page_width * 0.54:
            b["column"] = "left"
            left_blocks.append(b)
        elif x0 >= page_width * 0.46:
            b["column"] = "right"
            right_blocks.append(b)
        else:
            # Ambiguous horizontal placement: assign by center
            cx = (x0 + x1) * 0.5
            if cx < mid:
                b["column"] = "left"
                left_blocks.append(b)
            else:
                b["column"] = "right"
                right_blocks.append(b)

    # Confirm genuine 2-column layout by checking vertical overlap between left and right blocks
    has_vertical_overlap = False
    if left_blocks and right_blocks:
        l_min_y = min(b["bbox"][1] for b in left_blocks)
        l_max_y = max(b["bbox"][3] for b in left_blocks)
        r_min_y = min(b["bbox"][1] for b in right_blocks)
        r_max_y = max(b["bbox"][3] for b in right_blocks)
        overlap = min(l_max_y, r_max_y) - max(l_min_y, r_min_y)
        if overlap > 25.0:
            has_vertical_overlap = True

    if not has_vertical_overlap:
        ordered = sorted(blocks, key=lambda b: (round(b["bbox"][1], 1), round(b["bbox"][0], 1)))
        for b in ordered:
            b["column"] = "full"
        return ordered, "single_column", []

    # Two-column ordering segmented by full-width horizontal bands (e.g. Title/Abstract on page 1,
    # or wide figures/tables mid-page or bottom).
    full_sorted = sorted(full_blocks, key=lambda b: (b["bbox"][1], b["bbox"][0]))
    col_blocks = left_blocks + right_blocks
    ordered: List[Dict[str, Any]] = []
    warnings: List[str] = []

    band_bounds: List[Tuple[float, float, Optional[Dict[str, Any]]]] = []
    prev_y = -1e9
    for fb in full_sorted:
        fy0, fy1 = fb["bbox"][1], fb["bbox"][3]
        band_bounds.append((prev_y, fy0, fb))
        prev_y = fy1
    band_bounds.append((prev_y, 1e9, None))

    placed_ids = set()
    for y_start, y_end, band_fb in band_bounds:
        seg_left = [
            b for b in left_blocks
            if id(b) not in placed_ids and y_start - 4.0 <= ((b["bbox"][1] + b["bbox"][3]) * 0.5) < y_end + 2.0
        ]
        seg_right = [
            b for b in right_blocks
            if id(b) not in placed_ids and y_start - 4.0 <= ((b["bbox"][1] + b["bbox"][3]) * 0.5) < y_end + 2.0
        ]
        seg_left.sort(key=lambda b: (b["bbox"][1], b["bbox"][0]))
        seg_right.sort(key=lambda b: (b["bbox"][1], b["bbox"][0]))
        for b in seg_left:
            placed_ids.add(id(b))
            ordered.append(b)
        for b in seg_right:
            placed_ids.add(id(b))
            ordered.append(b)
        if band_fb is not None:
            ordered.append(band_fb)

    # Catch any leftover column blocks
    leftovers = [b for b in col_blocks if id(b) not in placed_ids]
    if leftovers:
        leftovers.sort(key=lambda b: (0 if b["column"] == "left" else 1, b["bbox"][1], b["bbox"][0]))
        ordered.extend(leftovers)

    return ordered, "two_column", warnings


def _detect_page_quality(text: str, image_count: int) -> Tuple[str, List[str]]:
    """Detect scanned/image-only or garbled encoding quality issues on a page."""
    warnings: List[str] = []
    norm = normalize_text(text)
    meaningful = re.findall(r"[A-Za-z0-9\u4e00-\u9fff]", norm)
    char_count = len(meaningful)

    if char_count < 35 and image_count > 0:
        return "scanned_or_image_only", ["Page contains embedded image(s) with almost no extractable text layer."]
    if char_count == 0:
        return "empty_page", ["Page has no extractable text."]

    cid_hits = len(re.findall(r"\(cid:\d+\)", text))
    repl_hits = text.count("\ufffd")
    pua_hits = sum(1 for ch in text if 0xE000 <= ord(ch) <= 0xF8FF)
    garbled_score = (cid_hits * 5 + repl_hits + pua_hits) / max(len(text), 1)
    if garbled_score > 0.04 or cid_hits >= 5:
        warnings.append(f"Garbled glyph encoding detected (cid={cid_hits}, replacement={repl_hits}, pua={pua_hits}).")
        return "garbled_encoding", warnings

    return "ok", warnings


def _run_ocr_on_page_pymupdf(page: Any, dpi: int = 200) -> Optional[str]:
    """Attempt OCR on a single pymupdf page using pytesseract or tesseract CLI."""
    has_tesseract = shutil.which("tesseract") is not None
    if not has_tesseract:
        return None
    try:
        pix = page.get_pixmap(dpi=dpi)
        with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tmp:
            tmp_path = Path(tmp.name)
        try:
            pix.save(str(tmp_path))
            # Try pytesseract first
            try:
                import pytesseract  # type: ignore
                from PIL import Image  # type: ignore

                img = Image.open(tmp_path)
                for lang in ("eng+chi_sim", "eng"):
                    try:
                        txt = pytesseract.image_to_string(img, lang=lang)
                        if txt is not None:
                            return txt
                    except Exception:
                        continue
            except Exception:
                pass
            # Fallback to tesseract CLI
            for lang in ("eng+chi_sim", "eng"):
                proc = subprocess.run(
                    ["tesseract", str(tmp_path), "stdout", "-l", lang],
                    capture_output=True,
                    text=True,
                    timeout=45,
                )
                if proc.returncode == 0 and proc.stdout.strip():
                    return proc.stdout
        finally:
            if tmp_path.exists():
                tmp_path.unlink(missing_ok=True)
    except Exception:
        return None
    return None


def _extract_pdf_pymupdf(
    pdf_path: Path,
    ocr_fallback: bool,
    render_dir: Optional[Path],
) -> Dict[str, Any]:
    """Extract structured blocks from PDF via pymupdf with 2-col ordering and header stripping."""
    pymupdf = import_pymupdf()
    assert pymupdf is not None

    doc = pymupdf.open(str(pdf_path))
    try:
        if doc.is_encrypted:
            unlocked = False
            try:
                unlocked = bool(doc.authenticate(""))
            except Exception:
                unlocked = False
            if not unlocked:
                return {
                    "backend": "pymupdf",
                    "extraction_status": "encrypted_locked",
                    "location_type": "pdf_page",
                    "has_pdf_pages": True,
                    "page_count": len(doc),
                    "pages": [],
                    "stripped_headers_footers": [],
                    "warnings": [
                        f"PDF '{pdf_path.name}' is password-encrypted and could not be unlocked without credentials."
                    ],
                }

        page_count = len(doc)
        raw_pages: List[Dict[str, Any]] = []
        margin_counter: Counter[str] = Counter()

        for p_idx in range(page_count):
            page = doc[p_idx]
            page_num = p_idx + 1
            pw = float(page.rect.width)
            ph = float(page.rect.height)
            images = page.get_images(full=False)
            pdict = page.get_text("dict")

            blocks: List[Dict[str, Any]] = []
            page_raw_text_parts: List[str] = []
            seen_margin_keys_on_page = set()

            for blk in pdict.get("blocks", []):
                if blk.get("type") != 0:
                    continue

                # Extract per-line typography & geometry so tightly-spaced headings,
                # captions, and paragraphs merged by pymupdf split cleanly.
                line_items: List[Dict[str, Any]] = []
                for line in blk.get("lines", []):
                    spans = line.get("spans", [])
                    line_buf: List[str] = []
                    l_sizes: List[float] = []
                    l_bold_chars = 0
                    l_total_chars = 0
                    for sp in spans:
                        t = sp.get("text", "")
                        if not t:
                            continue
                        line_buf.append(t)
                        sz = float(sp.get("size", 0.0))
                        n_ch = len(t.strip())
                        if sz > 0 and n_ch > 0:
                            l_sizes.append(sz)
                            l_total_chars += n_ch
                            flags = int(sp.get("flags", 0))
                            font_name = str(sp.get("font", "")).lower()
                            if (flags & 16) or ("bold" in font_name) or ("black" in font_name) or ("demi" in font_name):
                                l_bold_chars += n_ch
                    joined_line = normalize_text("".join(line_buf))
                    if not joined_line:
                        continue
                    l_bbox = [float(x) for x in line.get("bbox", blk.get("bbox", [0.0, 0.0, 0.0, 0.0]))]
                    l_fs = statistics.median(l_sizes) if l_sizes else None
                    l_bold = (l_bold_chars / max(l_total_chars, 1)) >= 0.55
                    line_items.append(
                        {
                            "text": joined_line,
                            "bbox": l_bbox,
                            "font_size": l_fs,
                            "is_bold": l_bold,
                            "chars": l_total_chars,
                        }
                    )

                if not line_items:
                    continue

                # Partition lines into coherent sub-blocks (splitting heading/body/caption transitions)
                sub_groups: List[List[Dict[str, Any]]] = [[line_items[0]]]
                for li in line_items[1:]:
                    cur_grp = sub_groups[-1]
                    prev_li = cur_grp[-1]
                    grp_text_len = sum(len(x["text"]) for x in cur_grp)
                    split_here = False

                    # 1. Font-size shift (e.g. Title -> Authors, Heading -> Body)
                    if prev_li["font_size"] is not None and li["font_size"] is not None:
                        if abs(li["font_size"] - prev_li["font_size"]) >= 0.9:
                            split_here = True

                    # 2. Bold heading -> normal body (or normal body -> bold heading line)
                    if not split_here and prev_li["is_bold"] != li["is_bold"]:
                        if prev_li["is_bold"] and len(cur_grp) <= 3 and grp_text_len <= 160:
                            split_here = True
                        elif li["is_bold"] and len(li["text"]) <= 120:
                            split_here = True

                    # 3. Clear vertical paragraph gap inside a merged pymupdf block
                    if not split_here:
                        v_gap = li["bbox"][1] - prev_li["bbox"][3]
                        ref_fs = prev_li["font_size"] or li["font_size"] or 10.0
                        if v_gap > max(5.5, ref_fs * 0.65):
                            split_here = True

                    # 4. Caption line starting mid-block
                    if not split_here:
                        is_cap_cur, _, _ = _detect_caption(li["text"])
                        is_cap_prev, _, _ = _detect_caption(cur_grp[0]["text"])
                        if is_cap_cur and not is_cap_prev:
                            split_here = True

                    if split_here:
                        sub_groups.append([li])
                    else:
                        cur_grp.append(li)

                for grp in sub_groups:
                    text = repair_hyphenation([x["text"] for x in grp])
                    if not text:
                        continue
                    bbox = [
                        min(x["bbox"][0] for x in grp),
                        min(x["bbox"][1] for x in grp),
                        max(x["bbox"][2] for x in grp),
                        max(x["bbox"][3] for x in grp),
                    ]
                    sizes = [x["font_size"] for x in grp if x["font_size"] is not None]
                    avg_size = statistics.median(sizes) if sizes else None
                    bold_weight = sum(x["chars"] for x in grp if x["is_bold"])
                    tot_weight = sum(x["chars"] for x in grp)
                    is_bold = (bold_weight / max(tot_weight, 1)) >= 0.55

                    page_raw_text_parts.append(text)
                    in_top_margin = ph > 0 and bbox[3] <= ph * 0.095
                    in_bottom_margin = ph > 0 and bbox[1] >= ph * 0.905
                    margin_zone = "top" if in_top_margin else ("bottom" if in_bottom_margin else None)

                    if margin_zone and len(text) <= 140:
                        mkey = f"{margin_zone}::{_normalize_header_footer_key(text)}"
                        if mkey not in seen_margin_keys_on_page:
                            seen_margin_keys_on_page.add(mkey)
                            margin_counter[mkey] += 1

                    blocks.append(
                        {
                            "bbox": [round(float(x), 2) for x in bbox],
                            "text": text,
                            "font_size": round(avg_size, 2) if avg_size is not None else None,
                            "is_bold": is_bold,
                            "margin_zone": margin_zone,
                            "column": "unknown",
                            "extraction_source": "text_layer",
                            "explicit_level": None,
                        }
                    )

            raw_text = "\n".join(page_raw_text_parts)
            quality, q_warnings = _detect_page_quality(raw_text, len(images))
            ocr_applied = False

            if quality == "scanned_or_image_only":
                if render_dir is not None:
                    ensure_dir(render_dir)
                    try:
                        pix = page.get_pixmap(dpi=150)
                        pix.save(str(render_dir / f"{pdf_path.stem}_page_{page_num:03d}.png"))
                    except Exception:
                        pass
                if ocr_fallback:
                    ocr_text = _run_ocr_on_page_pymupdf(page)
                    if ocr_text and len(normalize_text(ocr_text)) >= 30:
                        ocr_applied = True
                        quality = "ocr_recovered"
                        q_warnings.append("Applied OCR fallback to image-only page; verify extracted values carefully.")
                        blocks = []
                        for para in re.split(r"\n\s*\n+", ocr_text):
                            pt = normalize_text(para)
                            if pt:
                                blocks.append(
                                    {
                                        "bbox": None,
                                        "text": pt,
                                        "font_size": None,
                                        "is_bold": False,
                                        "margin_zone": None,
                                        "column": "unknown",
                                        "extraction_source": "ocr",
                                        "explicit_level": None,
                                    }
                                )
                    else:
                        q_warnings.append("OCR fallback unavailable or produced insufficient text; human review or OCR tool required.")

            raw_pages.append(
                {
                    "page": page_num,
                    "width": round(pw, 2),
                    "height": round(ph, 2),
                    "image_count": len(images),
                    "quality": quality,
                    "ocr_applied": ocr_applied,
                    "warnings": q_warnings,
                    "blocks": blocks,
                }
            )

        # Determine repeating headers/footers when document has >= 3 pages
        repeating_margin_keys = set()
        if page_count >= 3:
            threshold = max(2, int(page_count * 0.4 + 0.5))
            for mkey, cnt in margin_counter.items():
                if cnt >= threshold:
                    repeating_margin_keys.add(mkey)

        stripped_hf_samples: List[str] = []
        seen_stripped = set()
        final_pages: List[Dict[str, Any]] = []
        doc_warnings: List[str] = []

        for rp in raw_pages:
            kept_blocks: List[Dict[str, Any]] = []
            for blk in rp["blocks"]:
                mz = blk.get("margin_zone")
                txt = blk["text"]
                if mz:
                    mkey = f"{mz}::{_normalize_header_footer_key(txt)}"
                    is_standalone_page_num = bool(re.match(r"^(?:page\s*)?\d{1,4}(?:\s*/\s*\d{1,4})?$", txt.strip(), re.IGNORECASE))
                    if mkey in repeating_margin_keys or is_standalone_page_num:
                        if txt not in seen_stripped:
                            seen_stripped.add(txt)
                            stripped_hf_samples.append(txt)
                        continue
                kept_blocks.append(blk)

            if kept_blocks and all(b.get("bbox") is not None for b in kept_blocks):
                ordered_blocks, layout_mode, l_warns = _order_page_blocks(kept_blocks, rp["width"])
            else:
                ordered_blocks, layout_mode, l_warns = kept_blocks, "single_column", []

            rp_warnings = list(rp["warnings"]) + l_warns
            doc_warnings.extend(f"Page {rp['page']}: {w}" for w in rp_warnings)
            final_pages.append(
                {
                    "page": rp["page"],
                    "width": rp["width"],
                    "height": rp["height"],
                    "layout_mode": layout_mode,
                    "image_count": rp["image_count"],
                    "quality": rp["quality"],
                    "ocr_applied": rp["ocr_applied"],
                    "warnings": rp_warnings,
                    "blocks": ordered_blocks,
                }
            )

        # Determine overall document extraction status
        qualities = [p["quality"] for p in final_pages]
        if page_count == 0 or all(q == "empty_page" for q in qualities):
            status = "empty"
        elif all(q == "scanned_or_image_only" for q in qualities):
            status = "scanned_no_ocr"
        elif any(q in {"scanned_or_image_only", "garbled_encoding", "ocr_recovered"} for q in qualities):
            status = "partial_quality_issues"
        else:
            status = "ok"

        return {
            "backend": "pymupdf",
            "extraction_status": status,
            "location_type": "pdf_page",
            "has_pdf_pages": True,
            "page_count": page_count,
            "pages": final_pages,
            "stripped_headers_footers": stripped_hf_samples[:20],
            "warnings": doc_warnings,
        }
    finally:
        doc.close()


def _extract_pdf_fallback(pdf_path: Path) -> Dict[str, Any]:
    """Fallback PDF extraction chain: pdfplumber -> pdftotext -> pypdf."""
    # 1. pdfplumber
    try:
        import pdfplumber  # type: ignore

        pages = []
        with pdfplumber.open(str(pdf_path)) as pdf:
            for idx, page in enumerate(pdf.pages, start=1):
                txt = page.extract_text() or ""
                quality, q_warns = _detect_page_quality(txt, len(getattr(page, "images", [])))
                blocks = [
                    {
                        "bbox": None,
                        "text": normalize_text(p),
                        "font_size": None,
                        "is_bold": False,
                        "column": "unknown",
                        "extraction_source": "text_layer",
                        "explicit_level": None,
                    }
                    for p in re.split(r"\n\s*\n+", txt)
                    if normalize_text(p)
                ]
                pages.append(
                    {
                        "page": idx,
                        "width": float(page.width or 0),
                        "height": float(page.height or 0),
                        "layout_mode": "single_column",
                        "image_count": len(getattr(page, "images", [])),
                        "quality": quality,
                        "ocr_applied": False,
                        "warnings": q_warns,
                        "blocks": blocks,
                    }
                )
        return {
            "backend": "pdfplumber",
            "extraction_status": "ok" if pages else "empty",
            "location_type": "pdf_page",
            "has_pdf_pages": True,
            "page_count": len(pages),
            "pages": pages,
            "stripped_headers_footers": [],
            "warnings": [],
        }
    except Exception:
        pass

    # 2. pdftotext CLI
    if shutil.which("pdftotext"):
        try:
            proc = subprocess.run(
                ["pdftotext", str(pdf_path), "-"],
                capture_output=True,
                text=True,
                timeout=60,
            )
            if proc.returncode == 0:
                raw_pages = proc.stdout.split("\f")
                if raw_pages and not raw_pages[-1].strip():
                    raw_pages = raw_pages[:-1]
                pages = []
                for idx, txt in enumerate(raw_pages, start=1):
                    quality, q_warns = _detect_page_quality(txt, 0)
                    blocks = [
                        {
                            "bbox": None,
                            "text": normalize_text(p),
                            "font_size": None,
                            "is_bold": False,
                            "column": "unknown",
                            "extraction_source": "text_layer",
                            "explicit_level": None,
                        }
                        for p in re.split(r"\n\s*\n+", txt)
                        if normalize_text(p)
                    ]
                    pages.append(
                        {
                            "page": idx,
                            "width": 0.0,
                            "height": 0.0,
                            "layout_mode": "single_column",
                            "image_count": 0,
                            "quality": quality,
                            "ocr_applied": False,
                            "warnings": q_warns,
                            "blocks": blocks,
                        }
                    )
                return {
                    "backend": "pdftotext",
                    "extraction_status": "ok" if pages else "empty",
                    "location_type": "pdf_page",
                    "has_pdf_pages": True,
                    "page_count": len(pages),
                    "pages": pages,
                    "stripped_headers_footers": [],
                    "warnings": [],
                }
        except Exception:
            pass

    # 3. pypdf
    try:
        from pypdf import PdfReader  # type: ignore

        reader = PdfReader(str(pdf_path))
        if reader.is_encrypted:
            try:
                res = reader.decrypt("")
                if not res:
                    return {
                        "backend": "pypdf",
                        "extraction_status": "encrypted_locked",
                        "location_type": "pdf_page",
                        "has_pdf_pages": True,
                        "page_count": 0,
                        "pages": [],
                        "stripped_headers_footers": [],
                        "warnings": [f"PDF '{pdf_path.name}' is encrypted and locked."],
                    }
            except Exception:
                return {
                    "backend": "pypdf",
                    "extraction_status": "encrypted_locked",
                    "location_type": "pdf_page",
                    "has_pdf_pages": True,
                    "page_count": 0,
                    "pages": [],
                    "stripped_headers_footers": [],
                    "warnings": [f"PDF '{pdf_path.name}' is encrypted and locked."],
                }

        pages = []
        for idx, page in enumerate(reader.pages, start=1):
            txt = page.extract_text() or ""
            quality, q_warns = _detect_page_quality(txt, 0)
            blocks = [
                {
                    "bbox": None,
                    "text": normalize_text(p),
                    "font_size": None,
                    "is_bold": False,
                    "column": "unknown",
                    "extraction_source": "text_layer",
                    "explicit_level": None,
                }
                for p in re.split(r"\n\s*\n+", txt)
                if normalize_text(p)
            ]
            pages.append(
                {
                    "page": idx,
                    "width": 0.0,
                    "height": 0.0,
                    "layout_mode": "single_column",
                    "image_count": 0,
                    "quality": quality,
                    "ocr_applied": False,
                    "warnings": q_warns,
                    "blocks": blocks,
                }
            )
        return {
            "backend": "pypdf",
            "extraction_status": "ok" if pages else "empty",
            "location_type": "pdf_page",
            "has_pdf_pages": True,
            "page_count": len(pages),
            "pages": pages,
            "stripped_headers_footers": [],
            "warnings": [],
        }
    except Exception as exc:
        return {
            "backend": "none",
            "extraction_status": "extraction_failed",
            "location_type": "pdf_page",
            "has_pdf_pages": True,
            "page_count": 0,
            "pages": [],
            "stripped_headers_footers": [],
            "warnings": [f"All PDF backends failed for '{pdf_path.name}': {exc}"],
        }


def _extract_markdown_or_text(path: Path) -> Dict[str, Any]:
    """Extract structured blocks with exact line ranges from .md / .txt / .tex."""
    raw = read_text_utf8(path)
    lines = raw.splitlines()
    blocks: List[Dict[str, Any]] = []
    ext = path.suffix.lower()

    buf: List[str] = []
    buf_start = 1

    def _flush(end_line: int) -> None:
        nonlocal buf
        if not buf:
            return
        txt = normalize_text("\n".join(buf))
        if txt:
            blocks.append(
                {
                    "bbox": None,
                    "text": txt,
                    "font_size": None,
                    "is_bold": False,
                    "column": "full",
                    "extraction_source": "text_layer",
                    "explicit_level": None,
                    "line_start": buf_start,
                    "line_end": end_line,
                }
            )
        buf = []

    in_code_fence = False
    for idx, line in enumerate(lines, start=1):
        stripped = line.strip()
        if stripped.startswith("```"):
            in_code_fence = not in_code_fence
            if not buf:
                buf_start = idx
            buf.append(line)
            continue

        if not in_code_fence:
            # Markdown heading
            m_md = re.match(r"^(#{1,6})\s+(.+?)\s*#*$", stripped)
            if m_md and ext in {".md", ".markdown", ".txt"}:
                _flush(idx - 1)
                blocks.append(
                    {
                        "bbox": None,
                        "text": normalize_text(m_md.group(2)),
                        "font_size": None,
                        "is_bold": True,
                        "column": "full",
                        "extraction_source": "text_layer",
                        "explicit_level": len(m_md.group(1)),
                        "line_start": idx,
                        "line_end": idx,
                    }
                )
                continue

            # LaTeX section heading
            if ext == ".tex":
                m_tex = re.match(r"^\\(section|subsection|subsubsection)\*?\{(.+)\}", stripped)
                if m_tex:
                    _flush(idx - 1)
                    lvl_map = {"section": 1, "subsection": 2, "subsubsection": 3}
                    blocks.append(
                        {
                            "bbox": None,
                            "text": normalize_text(m_tex.group(2)),
                            "font_size": None,
                            "is_bold": True,
                            "column": "full",
                            "extraction_source": "text_layer",
                            "explicit_level": lvl_map[m_tex.group(1)],
                            "line_start": idx,
                            "line_end": idx,
                        }
                    )
                    continue

            if not stripped:
                _flush(idx - 1)
                continue

        if not buf:
            buf_start = idx
        buf.append(line)

    _flush(len(lines))

    status = "ok" if blocks else "empty"
    warnings = [] if blocks else [f"Text document '{path.name}' contains no readable text blocks."]
    return {
        "backend": "utf8_text_parser",
        "extraction_status": status,
        "location_type": "line_span",
        "has_pdf_pages": False,
        "page_count": 0,
        "pages": (
            [
                {
                    "page": None,
                    "width": 0.0,
                    "height": 0.0,
                    "layout_mode": "single_column",
                    "image_count": 0,
                    "quality": "ok" if blocks else "empty_page",
                    "ocr_applied": False,
                    "warnings": warnings,
                    "blocks": blocks,
                }
            ]
            if blocks
            else []
        ),
        "stripped_headers_footers": [],
        "warnings": warnings,
    }


class _SimpleHTMLBlockParser(html.parser.HTMLParser):
    """Stdlib HTML parser capturing headings, paragraphs, list items, and captions."""

    BLOCK_TAGS = {"h1", "h2", "h3", "h4", "h5", "h6", "p", "li", "figcaption", "tr", "blockquote", "pre"}
    SKIP_TAGS = {"script", "style", "noscript", "svg"}

    def __init__(self) -> None:
        super().__init__()
        self.blocks: List[Dict[str, Any]] = []
        self._skip_depth = 0
        self._cur_tag: Optional[str] = None
        self._buf: List[str] = []

    def handle_starttag(self, tag: str, attrs: List[Tuple[str, Optional[str]]]) -> None:
        t = tag.lower()
        if t in self.SKIP_TAGS:
            self._skip_depth += 1
            return
        if self._skip_depth > 0:
            return
        if t in self.BLOCK_TAGS:
            self._flush()
            self._cur_tag = t

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t in self.SKIP_TAGS and self._skip_depth > 0:
            self._skip_depth -= 1
            return
        if self._skip_depth > 0:
            return
        if t == self._cur_tag:
            self._flush()
            self._cur_tag = None

    def handle_data(self, data: str) -> None:
        if self._skip_depth > 0:
            return
        if data.strip():
            self._buf.append(data)

    def _flush(self) -> None:
        txt = normalize_text(" ".join(self._buf))
        self._buf = []
        if not txt:
            return
        lvl = None
        is_bold = False
        if self._cur_tag and re.match(r"^h[1-6]$", self._cur_tag):
            lvl = int(self._cur_tag[1])
            is_bold = True
        self.blocks.append(
            {
                "bbox": None,
                "text": txt,
                "font_size": None,
                "is_bold": is_bold,
                "column": "full",
                "extraction_source": "text_layer",
                "explicit_level": lvl,
            }
        )


def _extract_html(path: Path) -> Dict[str, Any]:
    parser = _SimpleHTMLBlockParser()
    parser.feed(read_text_utf8(path))
    parser._flush()
    blocks = parser.blocks
    status = "ok" if blocks else "empty"
    return {
        "backend": "stdlib_html_parser",
        "extraction_status": status,
        "location_type": "html_block_index",
        "has_pdf_pages": False,
        "page_count": 0,
        "pages": (
            [
                {
                    "page": None,
                    "width": 0.0,
                    "height": 0.0,
                    "layout_mode": "single_column",
                    "image_count": 0,
                    "quality": "ok",
                    "ocr_applied": False,
                    "warnings": [],
                    "blocks": blocks,
                }
            ]
            if blocks
            else []
        ),
        "stripped_headers_footers": [],
        "warnings": [] if blocks else [f"HTML file '{path.name}' had no extractable content."],
    }


def _extract_docx(path: Path) -> Dict[str, Any]:
    """Extract headings, paragraphs, and table rows from DOCX with stdlib XML fallback."""
    blocks: List[Dict[str, Any]] = []
    backend = "python-docx"
    try:
        import docx  # type: ignore

        doc = docx.Document(str(path))
        for p in doc.paragraphs:
            txt = normalize_text(p.text)
            if not txt:
                continue
            style_name = (p.style.name or "").lower() if p.style else ""
            lvl = None
            m_h = re.search(r"heading\s*(\d+)", style_name)
            if m_h:
                lvl = int(m_h.group(1))
            elif style_name == "title":
                lvl = 1
            blocks.append(
                {
                    "bbox": None,
                    "text": txt,
                    "font_size": None,
                    "is_bold": lvl is not None,
                    "column": "full",
                    "extraction_source": "text_layer",
                    "explicit_level": lvl,
                }
            )
        for tbl in doc.tables:
            for row in tbl.rows:
                cells = [normalize_text(c.text) for c in row.cells]
                row_txt = " | ".join(c for c in cells if c)
                if row_txt:
                    blocks.append(
                        {
                            "bbox": None,
                            "text": row_txt,
                            "font_size": None,
                            "is_bold": False,
                            "column": "full",
                            "extraction_source": "text_layer",
                            "explicit_level": None,
                        }
                    )
    except Exception:
        backend = "stdlib_zip_xml"
        try:
            with zipfile.ZipFile(str(path), "r") as zf:
                xml_bytes = zf.read("word/document.xml")
            root = ET.fromstring(xml_bytes)
            ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
            for p_elem in root.findall(".//w:p", ns):
                texts = [t.text for t in p_elem.findall(".//w:t", ns) if t.text]
                txt = normalize_text("".join(texts))
                if not txt:
                    continue
                lvl = None
                pstyle = p_elem.find(".//w:pStyle", ns)
                if pstyle is not None:
                    val = pstyle.attrib.get(f"{{{ns['w']}}}val", "")
                    m_h = re.search(r"heading(\d+)", val, re.IGNORECASE)
                    if m_h:
                        lvl = int(m_h.group(1))
                blocks.append(
                    {
                        "bbox": None,
                        "text": txt,
                        "font_size": None,
                        "is_bold": lvl is not None,
                        "column": "full",
                        "extraction_source": "text_layer",
                        "explicit_level": lvl,
                    }
                )
        except Exception as exc:
            return {
                "backend": backend,
                "extraction_status": "extraction_failed",
                "location_type": "docx_paragraph_index",
                "has_pdf_pages": False,
                "page_count": 0,
                "pages": [],
                "stripped_headers_footers": [],
                "warnings": [f"Failed to parse DOCX '{path.name}': {exc}"],
            }

    return {
        "backend": backend,
        "extraction_status": "ok" if blocks else "empty",
        "location_type": "docx_paragraph_index",
        "has_pdf_pages": False,
        "page_count": 0,
        "pages": (
            [
                {
                    "page": None,
                    "width": 0.0,
                    "height": 0.0,
                    "layout_mode": "single_column",
                    "image_count": 0,
                    "quality": "ok",
                    "ocr_applied": False,
                    "warnings": [],
                    "blocks": blocks,
                }
            ]
            if blocks
            else []
        ),
        "stripped_headers_footers": [],
        "warnings": [] if blocks else [f"DOCX '{path.name}' contains no readable text."],
    }


def _xml_strip_ns(tag: str) -> str:
    return tag.split("}", 1)[1] if "}" in tag else tag


def _jats_inline_text(elem: ET.Element, skip_tags: Optional[set] = None) -> str:
    parts: List[str] = []
    if elem.text:
        parts.append(elem.text)
    for child in elem:
        cname = _xml_strip_ns(child.tag).lower()
        if skip_tags and cname in skip_tags:
            if child.tail:
                parts.append(child.tail)
            continue
        inner = _jats_inline_text(child, skip_tags=skip_tags).strip()
        if cname == "sub" and inner:
            parts.append(f"_{{{inner}}}")
        elif cname == "sup" and inner:
            parts.append(f"^{{{inner}}}")
        elif cname in {"inline-formula", "disp-formula"}:
            tex = None
            for sub in child.iter():
                if _xml_strip_ns(sub.tag).lower() == "tex-math" and (sub.text or "").strip():
                    tex = sub.text.strip()
                    break
            parts.append(f" {tex or inner} ")
        else:
            if inner:
                if cname in {"title", "p", "list-item", "label"} and parts and not parts[-1].endswith((" ", "\n")):
                    parts.append(" ")
                parts.append(inner)
        if child.tail:
            parts.append(child.tail)
    return normalize_text("".join(parts))


def _extract_jats_xml(path: Path) -> Dict[str, Any]:
    """Native JATS/PubMed XML extractor preserving paragraph_id, <sub>/<sup>, lists, floats-group, tables, figs, and page=None."""
    try:
        tree = ET.parse(str(path))
        root = tree.getroot()
    except Exception as exc:
        return {
            "backend": "jats_xml_parser",
            "extraction_status": "extraction_failed",
            "location_type": "jats_paragraph_id",
            "has_pdf_pages": False,
            "page_count": 0,
            "pages": [],
            "stripped_headers_footers": [],
            "warnings": [f"Failed to parse XML '{path.name}': {exc}"],
        }

    blocks: List[Dict[str, Any]] = []
    seen_table_elems: set = set()
    seen_fig_elems: set = set()
    seen_list_elems: set = set()
    embed_skip = {"table-wrap", "fig", "list"}

    def add_blk(text: str, explicit_level: Optional[int], native_pid: Optional[str]) -> None:
        t = normalize_text(text)
        if not t:
            return
        blocks.append(
            {
                "bbox": None,
                "text": t,
                "font_size": None,
                "is_bold": explicit_level is not None,
                "column": "full",
                "extraction_source": "text_layer",
                "explicit_level": explicit_level,
                "native_paragraph_id": native_pid,
            }
        )

    def emit_table_wrap(tw: ET.Element, prefix: str) -> None:
        if id(tw) in seen_table_elems:
            return
        seen_table_elems.add(id(tw))
        tw_id = tw.attrib.get("id") or f"{prefix}_tab{len(blocks)+1}"
        lbl, cap = "", ""
        rows_txt: List[str] = []
        foot_txt: List[str] = []
        for sub in tw:
            st = _xml_strip_ns(sub.tag).lower()
            if st == "label":
                lbl = _jats_inline_text(sub)
            elif st == "caption":
                cap = _jats_inline_text(sub)
            elif st == "table-wrap-foot":
                ft = _jats_inline_text(sub)
                if ft:
                    foot_txt.append(ft)
        for tr in tw.iter():
            if _xml_strip_ns(tr.tag).lower() == "tr":
                cells = [_jats_inline_text(c) for c in tr if _xml_strip_ns(c.tag).lower() in {"th", "td"}]
                if cells:
                    rows_txt.append(" | ".join(cells))
        combined = f"{lbl}: {cap}".strip(": ")
        if rows_txt:
            combined = (combined + " — " if combined else "") + " ; ".join(rows_txt)
        if foot_txt:
            combined = (combined + " | " if combined else "") + " ".join(foot_txt)
        add_blk(combined, None, tw_id)

    def emit_fig(fig: ET.Element, prefix: str) -> None:
        if id(fig) in seen_fig_elems:
            return
        seen_fig_elems.add(id(fig))
        fid = fig.attrib.get("id") or f"{prefix}_fig{len(blocks)+1}"
        lbl, cap = "", ""
        for sub in fig:
            st = _xml_strip_ns(sub.tag).lower()
            if st == "label":
                lbl = _jats_inline_text(sub)
            elif st == "caption":
                cap = _jats_inline_text(sub)
        add_blk(f"{lbl}: {cap}".strip(": "), None, fid)

    def emit_embedded_from_p(p_elem: ET.Element, prefix: str, li_counter_box: List[int]) -> None:
        for sub in p_elem:
            st = _xml_strip_ns(sub.tag).lower()
            if st == "table-wrap":
                emit_table_wrap(sub, prefix)
            elif st == "fig":
                emit_fig(sub, prefix)
            elif st == "list":
                emit_list(sub, prefix, li_counter_box)
            else:
                emit_embedded_from_p(sub, prefix, li_counter_box)

    def emit_list(lst: ET.Element, prefix: str, li_counter_box: List[int]) -> None:
        if id(lst) in seen_list_elems:
            return
        seen_list_elems.add(id(lst))
        for li in lst:
            if _xml_strip_ns(li.tag).lower() != "list-item":
                continue
            li_counter_box[0] += 1
            li_num = li_counter_box[0]
            li_lbl = ""
            li_ps: List[ET.Element] = []
            nested_lists: List[ET.Element] = []
            for sub in li:
                st = _xml_strip_ns(sub.tag).lower()
                if st == "label":
                    li_lbl = _jats_inline_text(sub)
                elif st == "p":
                    li_ps.append(sub)
                elif st == "list":
                    nested_lists.append(sub)
                elif st == "table-wrap":
                    emit_table_wrap(sub, prefix)
                elif st == "fig":
                    emit_fig(sub, prefix)
            if li_ps:
                for lp_i, lp in enumerate(li_ps, start=1):
                    pid = (
                        lp.attrib.get("id")
                        or (li.attrib.get("id") if lp_i == 1 else None)
                        or (f"{prefix}_li{li_num}" if lp_i == 1 else f"{prefix}_li{li_num}_p{lp_i}")
                    )
                    txt = _jats_inline_text(lp, skip_tags=embed_skip)
                    if lp_i == 1 and li_lbl and txt and not txt.startswith(li_lbl):
                        txt = f"{li_lbl} {txt}"
                    add_blk(txt, None, pid)
                    emit_embedded_from_p(lp, prefix, li_counter_box)
            else:
                pid = li.attrib.get("id") or f"{prefix}_li{li_num}"
                txt = _jats_inline_text(li, skip_tags=embed_skip)
                add_blk(txt, None, pid)
            for nlst in nested_lists:
                emit_list(nlst, prefix, li_counter_box)

    # Front matter: article-title, authors, abstract
    title_done = False
    authors_names: List[str] = []
    for elem in root.iter():
        etag = _xml_strip_ns(elem.tag).lower()
        if etag == "article-title" and not title_done:
            add_blk(_jats_inline_text(elem), None, elem.attrib.get("id") or "front_title")
            title_done = True
        elif etag == "contrib" and elem.attrib.get("contrib-type", "author") == "author":
            surn, given = "", ""
            for ch in elem.iter():
                ct = _xml_strip_ns(ch.tag).lower()
                if ct == "surname" and ch.text:
                    surn = ch.text.strip()
                elif ct == "given-names" and ch.text:
                    given = ch.text.strip()
            nm = f"{given} {surn}".strip()
            if nm:
                authors_names.append(nm)
    if authors_names:
        add_blk("Authors: " + ", ".join(authors_names), None, "front_authors")

    for elem in root.iter():
        if _xml_strip_ns(elem.tag).lower() == "abstract":
            add_blk("Abstract", 1, "sec_abstract_title")
            p_i = 0
            abs_ps = [ch for ch in elem.iter() if _xml_strip_ns(ch.tag).lower() == "p"]
            if abs_ps:
                for p in abs_ps:
                    p_i += 1
                    add_blk(_jats_inline_text(p), None, p.attrib.get("id") or f"abstract_p{p_i}")
            else:
                add_blk(_jats_inline_text(elem), None, "abstract_p1")
            break

    def walk_sec(sec: ET.Element, lvl: int) -> None:
        raw_sid = sec.attrib.get("id") or f"sec_{len(blocks)+1}"
        for ch in sec:
            ct = _xml_strip_ns(ch.tag).lower()
            if ct == "title":
                add_blk(_jats_inline_text(ch), min(4, lvl), f"{raw_sid}_title")
                break
        p_idx = 0
        li_counter_box = [0]
        for ch in sec:
            ct = _xml_strip_ns(ch.tag).lower()
            if ct == "p":
                p_idx += 1
                pid = ch.attrib.get("id") or f"{raw_sid}_p{p_idx}"
                add_blk(_jats_inline_text(ch, skip_tags=embed_skip), None, pid)
                emit_embedded_from_p(ch, raw_sid, li_counter_box)
            elif ct == "list":
                emit_list(ch, raw_sid, li_counter_box)
            elif ct == "table-wrap":
                emit_table_wrap(ch, raw_sid)
            elif ct == "fig":
                emit_fig(ch, raw_sid)
            elif ct == "sec":
                walk_sec(ch, lvl + 1)

    body = None
    for elem in root.iter():
        if _xml_strip_ns(elem.tag).lower() == "body":
            body = elem
            break
    if body is not None:
        top_p = 0
        body_li_box = [0]
        for ch in body:
            ct = _xml_strip_ns(ch.tag).lower()
            if ct == "sec":
                walk_sec(ch, 1)
            elif ct == "p":
                top_p += 1
                pid = ch.attrib.get("id") or f"body_p{top_p}"
                add_blk(_jats_inline_text(ch, skip_tags=embed_skip), None, pid)
                emit_embedded_from_p(ch, "body", body_li_box)
            elif ct == "list":
                emit_list(ch, "body", body_li_box)
            elif ct == "table-wrap":
                emit_table_wrap(ch, "body")
            elif ct == "fig":
                emit_fig(ch, "body")
    else:
        for ch in root:
            if _xml_strip_ns(ch.tag).lower() == "sec":
                walk_sec(ch, 1)

    # Capture <floats-group> and any <table-wrap>/<fig> outside <body> (deduplicated by element id)
    for elem in root.iter():
        etag = _xml_strip_ns(elem.tag).lower()
        if etag == "floats-group":
            for sub in elem.iter():
                st = _xml_strip_ns(sub.tag).lower()
                if st == "table-wrap":
                    emit_table_wrap(sub, "floats")
                elif st == "fig":
                    emit_fig(sub, "floats")
    for elem in root.iter():
        etag = _xml_strip_ns(elem.tag).lower()
        if etag == "table-wrap":
            emit_table_wrap(elem, "float")
        elif etag == "fig":
            emit_fig(elem, "float")

    # References if present
    refs = [el for el in root.iter() if _xml_strip_ns(el.tag).lower() == "ref"]
    if refs:
        add_blk("References", 1, "sec_references_title")
        for r_idx, r in enumerate(refs, start=1):
            add_blk(_jats_inline_text(r), None, r.attrib.get("id") or f"ref_{r_idx}")

    return {
        "backend": "jats_xml_parser",
        "extraction_status": "ok" if blocks else "empty",
        "location_type": "jats_paragraph_id",
        "has_pdf_pages": False,
        "page_count": 0,
        "pages": (
            [
                {
                    "page": None,
                    "width": 0.0,
                    "height": 0.0,
                    "layout_mode": "single_column",
                    "image_count": 0,
                    "quality": "ok",
                    "ocr_applied": False,
                    "warnings": [],
                    "blocks": blocks,
                }
            ]
            if blocks
            else []
        ),
        "stripped_headers_footers": [],
        "warnings": [] if blocks else [f"XML '{path.name}' had no extractable text blocks."],
    }


def _extract_json_doc(path: Path) -> Dict[str, Any]:
    """Extract Harbor material.json / inline case JSON preserving paragraph_id with page=None."""
    try:
        data = read_json(path)
    except Exception as exc:
        return {
            "backend": "json_parser",
            "extraction_status": "extraction_failed",
            "location_type": "material_paragraph_id",
            "has_pdf_pages": False,
            "page_count": 0,
            "pages": [],
            "stripped_headers_footers": [],
            "warnings": [f"Malformed JSON '{path.name}': {exc}"],
        }

    is_inline = isinstance(data, dict) and bool(data.get("_inline_case_source"))
    loc_type = "inline_case_field" if is_inline else "material_paragraph_id"
    blocks: List[Dict[str, Any]] = []

    def _add_blk(text: str, explicit_level: Optional[int], native_pid: Optional[str]) -> None:
        t = normalize_text(text)
        if not t:
            return
        blocks.append(
            {
                "bbox": None,
                "text": t,
                "font_size": None,
                "is_bold": explicit_level is not None,
                "column": "full",
                "extraction_source": "text_layer",
                "explicit_level": explicit_level,
                "native_paragraph_id": native_pid,
            }
        )

    def _ingest_material(obj: Dict[str, Any], prefix: str = "") -> bool:
        recognized = False
        if isinstance(obj.get("title"), str) and obj["title"].strip():
            _add_blk(obj["title"], None, f"{prefix}title")
            recognized = True
        if obj.get("authors"):
            a = obj["authors"]
            _add_blk("Authors: " + (", ".join(a) if isinstance(a, list) else str(a)), None, f"{prefix}authors")
            recognized = True
        if isinstance(obj.get("abstract"), str) and obj["abstract"].strip():
            _add_blk("Abstract", 1, f"{prefix}abstract_title")
            _add_blk(obj["abstract"], None, f"{prefix}abstract_p1")
            recognized = True
        if isinstance(obj.get("documents"), list):
            for di, subdoc in enumerate(obj["documents"], 1):
                if isinstance(subdoc, dict):
                    if _ingest_material(subdoc, prefix=f"{prefix}doc{di}_"):
                        recognized = True
        if isinstance(obj.get("sections"), list):
            recognized = True
            for si, sec in enumerate(obj["sections"], 1):
                if not isinstance(sec, dict):
                    continue
                heading = str(sec.get("heading") or sec.get("title") or sec.get("name") or f"Section {si}")
                spid = str(sec.get("section_id") or sec.get("id") or f"{prefix}sec{si}")
                lvl = int(sec.get("level", 1) or 1)
                _add_blk(heading, min(4, lvl), f"{spid}_title")
                paras = sec.get("paragraphs") or sec.get("blocks") or []
                if isinstance(paras, list):
                    for pi, p in enumerate(paras, 1):
                        if isinstance(p, dict):
                            pt = str(p.get("text") or p.get("content") or "")
                            ppid = str(p.get("paragraph_id") or p.get("id") or f"{spid}_p{pi}")
                        else:
                            pt = str(p)
                            ppid = f"{spid}_p{pi}"
                        _add_blk(pt, None, ppid)
                elif isinstance(sec.get("text") or sec.get("content"), str):
                    raw = str(sec.get("text") or sec.get("content"))
                    for pi, para in enumerate([x.strip() for x in re.split(r"\n\s*\n+", raw) if x.strip()], 1):
                        _add_blk(para, None, f"{spid}_p{pi}")
        for pkey in ("paragraphs", "blocks"):
            plist = obj.get(pkey)
            if isinstance(plist, list):
                recognized = True
                for pi, p in enumerate(plist, 1):
                    if isinstance(p, dict):
                        pt = str(p.get("text") or p.get("content") or "")
                        ppid = str(p.get("paragraph_id") or p.get("id") or f"{prefix}p{pi}")
                    else:
                        pt = str(p)
                        ppid = f"{prefix}p{pi}"
                    _add_blk(pt, None, ppid)
        for tkey in ("passage", "source_text", "document_text", "manuscript", "full_text", "text", "content", "body"):
            val = obj.get(tkey)
            if isinstance(val, str) and len(val.strip()) >= 10:
                recognized = True
                for pi, para in enumerate([x.strip() for x in re.split(r"\n\s*\n+", val.strip()) if x.strip()], 1):
                    _add_blk(para, None, f"{prefix}{tkey}_p{pi}")
        if isinstance(obj.get("tables"), list):
            recognized = True
            for ti, t in enumerate(obj["tables"], 1):
                if isinstance(t, dict):
                    cap = str(t.get("caption") or f"Table {ti}")
                    mat = t.get("matrix") or t.get("rows") or []
                    rows_s = [" | ".join(str(c) for c in r) for r in mat if isinstance(r, list)]
                    _add_blk(cap + (" — " + " ; ".join(rows_s) if rows_s else ""), None, str(t.get("paragraph_id") or t.get("id") or f"{prefix}table_{ti}"))
        return recognized

    handled = isinstance(data, dict) and _ingest_material(data)
    if not handled:
        def _walk(obj: Any, depth: int = 1) -> None:
            if isinstance(obj, dict):
                for k, v in obj.items():
                    if k == "_inline_case_source":
                        continue
                    if isinstance(v, (dict, list)):
                        _add_blk(str(k), min(4, depth), None)
                        _walk(v, depth + 1)
                    elif v is not None and str(v).strip():
                        _add_blk(f"{k}: {v}", None, None)
            elif isinstance(obj, list):
                for item in obj:
                    _walk(item, depth)
            elif obj is not None and str(obj).strip():
                _add_blk(str(obj), None, None)

        _walk(data)

    return {
        "backend": "material_json_parser" if handled else "json_parser",
        "extraction_status": "ok" if blocks else "empty",
        "location_type": loc_type,
        "has_pdf_pages": False,
        "page_count": 0,
        "pages": (
            [
                {
                    "page": None,
                    "width": 0.0,
                    "height": 0.0,
                    "layout_mode": "single_column",
                    "image_count": 0,
                    "quality": "ok",
                    "ocr_applied": False,
                    "warnings": [],
                    "blocks": blocks,
                }
            ]
            if blocks
            else []
        ),
        "stripped_headers_footers": [],
        "warnings": [] if blocks else [f"JSON '{path.name}' had no text fields."],
    }


def extract_document(path: Path, ocr_fallback: bool, render_dir: Optional[Path]) -> Dict[str, Any]:
    """Dispatch extraction by file extension with resilient fallbacks."""
    ext = path.suffix.lower()
    if ext == ".pdf":
        if import_pymupdf() is not None:
            return _extract_pdf_pymupdf(path, ocr_fallback=ocr_fallback, render_dir=render_dir)
        return _extract_pdf_fallback(path)
    if ext in {".xml", ".nxml"}:
        return _extract_jats_xml(path)
    if ext in {".md", ".markdown", ".txt", ".tex"}:
        return _extract_markdown_or_text(path)
    if ext in {".html", ".htm"}:
        return _extract_html(path)
    if ext == ".docx":
        return _extract_docx(path)
    if ext == ".json":
        return _extract_json_doc(path)
    return _extract_markdown_or_text(path)


def _compute_body_font_size(pages: List[Dict[str, Any]]) -> Optional[float]:
    """Compute character-weighted median body font size across PDF pages."""
    samples: List[float] = []
    for pg in pages:
        for blk in pg.get("blocks", []):
            fs = blk.get("font_size")
            txt = blk.get("text", "")
            if fs is not None and len(txt) >= 35:
                weight = min(10, max(1, len(txt) // 60))
                samples.extend([float(fs)] * weight)
    if not samples:
        return None
    return round(statistics.median(samples), 2)


def build_paper_index(
    source_entries: List[Dict[str, Any]],
    work_dir: Path,
    ocr_fallback: bool = True,
    render_problem_pages: bool = False,
) -> Dict[str, Any]:
    """Extract, segment, and index one or more documents into paper_index.json + reading aids."""
    ensure_dir(work_dir)
    sections_dir = ensure_dir(work_dir / "sections_text")
    render_dir = (work_dir / "renders") if render_problem_pages else None
    multi_doc = len(source_entries) > 1

    documents: List[Dict[str, Any]] = []
    all_sections: List[Dict[str, Any]] = []
    all_paragraphs: List[Dict[str, Any]] = []
    all_figures_tables: List[Dict[str, Any]] = []
    acronym_map: Dict[str, Dict[str, Any]] = {}

    scanned_pages: List[Dict[str, Any]] = []
    garbled_pages: List[Dict[str, Any]] = []
    encrypted_docs: List[str] = []
    two_column_pages: List[Dict[str, Any]] = []
    all_stripped_hf: List[str] = []

    referenced_visuals: Dict[str, List[str]] = defaultdict(list)
    captured_visual_keys = set()

    for doc_idx, entry in enumerate(source_entries, start=1):
        doc_id = entry.get("doc_id") or f"d{doc_idx}"
        doc_path = Path(entry["path"])
        raw_ext = extract_document(doc_path, ocr_fallback=ocr_fallback, render_dir=render_dir)

        pages = raw_ext.get("pages", [])
        body_fs = _compute_body_font_size(pages)
        all_stripped_hf.extend(raw_ext.get("stripped_headers_footers", []))

        if raw_ext["extraction_status"] == "encrypted_locked":
            encrypted_docs.append(doc_path.name)

        # Initialize frontmatter section for this document
        doc_loc_type = raw_ext.get("location_type", "pdf_page")
        sec_counter = 0
        sec_prefix = f"{doc_id}_" if multi_doc else ""
        used_pids_in_doc: set = set()

        def _make_section(
            number: str,
            title: str,
            raw_heading: str,
            level: int,
            role: str,
            page: Optional[int],
            parent_id: Optional[str],
        ) -> Dict[str, Any]:
            nonlocal sec_counter
            sid = f"{sec_prefix}sec_{sec_counter:02d}"
            sec_counter += 1
            return {
                "section_id": sid,
                "doc_id": doc_id,
                "order_index": len(all_sections),
                "number": number,
                "title": title,
                "raw_heading": raw_heading,
                "level": level,
                "parent_section_id": parent_id,
                "section_role": role,
                "location_type": doc_loc_type,
                "page_start": page,
                "page_end": page,
                "paragraph_ids": [],
                "char_count": 0,
                "estimated_tokens": 0,
            }

        current_section: Optional[Dict[str, Any]] = None
        level_stack: List[Tuple[int, str]] = []
        in_references = False
        doc_para_count = 0
        doc_char_count = 0
        doc_section_ids: List[str] = []

        for pg in pages:
            page_num = pg["page"]
            if pg.get("quality") == "scanned_or_image_only":
                scanned_pages.append({"doc_id": doc_id, "filename": doc_path.name, "page": page_num})
            elif pg.get("quality") == "garbled_encoding":
                garbled_pages.append({"doc_id": doc_id, "filename": doc_path.name, "page": page_num})
            if pg.get("layout_mode") == "two_column":
                two_column_pages.append({"doc_id": doc_id, "filename": doc_path.name, "page": page_num})

            for b_idx, blk in enumerate(pg.get("blocks", []), start=1):
                text = blk["text"]
                native_pid = str(blk.get("native_paragraph_id") or "").strip() or None
                if native_pid:
                    cand_pid = f"{doc_id}_{native_pid}" if multi_doc else native_pid
                    if cand_pid in used_pids_in_doc:
                        cand_pid = f"{cand_pid}_{b_idx}"
                    para_id = cand_pid
                elif page_num is not None:
                    para_id = f"{doc_id}_p{page_num}_b{b_idx:03d}" if multi_doc else f"p{page_num}_b{b_idx:03d}"
                else:
                    para_id = f"{doc_id}_b{b_idx:03d}" if multi_doc else f"b{b_idx:03d}"
                used_pids_in_doc.add(para_id)

                # Check if this block is a native section heading
                heading_hit = _detect_heading(
                    text=text,
                    font_size=blk.get("font_size"),
                    is_bold=bool(blk.get("is_bold")),
                    body_font_size=body_fs,
                    in_references=in_references,
                    explicit_level=blk.get("explicit_level"),
                    allow_unnumbered_typo=not ((page_num in (1, None)) and b_idx <= 2 and current_section is None),
                )

                is_heading = False
                if heading_hit is not None:
                    num_str, title_str, lvl = heading_hit
                    role = _classify_section_role(title_str, text)
                    if role == "references":
                        in_references = True
                    elif role == "appendix":
                        in_references = False

                    while level_stack and level_stack[-1][0] >= lvl:
                        level_stack.pop()
                    parent_id = level_stack[-1][1] if level_stack else None

                    # Avoid empty frontmatter if very first block is already a heading
                    sec_obj = _make_section(
                        number=num_str,
                        title=title_str,
                        raw_heading=text,
                        level=lvl,
                        role=role,
                        page=page_num,
                        parent_id=parent_id,
                    )
                    all_sections.append(sec_obj)
                    doc_section_ids.append(sec_obj["section_id"])
                    level_stack.append((lvl, sec_obj["section_id"]))
                    current_section = sec_obj
                    is_heading = True
                elif current_section is None:
                    # Create frontmatter section for title/authors/metadata before first heading
                    sec_obj = _make_section(
                        number="0",
                        title="Title and Front Matter",
                        raw_heading="Title and Front Matter",
                        level=1,
                        role="frontmatter",
                        page=page_num,
                        parent_id=None,
                    )
                    all_sections.append(sec_obj)
                    doc_section_ids.append(sec_obj["section_id"])
                    current_section = sec_obj

                is_cap, cap_type, cap_id = _detect_caption(text)
                refs = extract_refs(text)
                nums = extract_numbers(text, ignore_structural_labels=True)

                para_obj = {
                    "paragraph_id": para_id,
                    "source_paragraph_id": native_pid,
                    "doc_id": doc_id,
                    "page": page_num,
                    "location_type": doc_loc_type,
                    "block_index": b_idx,
                    "section_id": current_section["section_id"],
                    "column": blk.get("column", "unknown"),
                    "bbox": blk.get("bbox"),
                    "line_start": blk.get("line_start"),
                    "line_end": blk.get("line_end"),
                    "is_heading": is_heading,
                    "is_caption": is_cap,
                    "caption_type": cap_type,
                    "caption_id": cap_id,
                    "extraction_source": blk.get("extraction_source", "text_layer"),
                    "text": text,
                    "char_count": len(text),
                    "numbers": [n["raw"] for n in nums[:25]],
                    "figure_refs": refs["figure_refs"],
                    "table_refs": refs["table_refs"],
                    "equation_refs": refs["equation_refs"],
                    "citations": refs["citations"][:30],
                }
                all_paragraphs.append(para_obj)

                current_section["paragraph_ids"].append(para_id)
                if page_num is not None:
                    if current_section["page_end"] is None:
                        current_section["page_start"] = page_num
                        current_section["page_end"] = page_num
                    else:
                        current_section["page_end"] = max(current_section["page_end"], page_num)
                current_section["char_count"] += len(text)
                current_section["estimated_tokens"] += estimate_tokens(text)

                doc_para_count += 1
                doc_char_count += len(text)

                # Track figures/tables captions
                if is_cap and cap_id:
                    norm_cap_key = re.sub(r"\s+", " ", cap_id.lower().replace("figure", "fig."))
                    captured_visual_keys.add(norm_cap_key)
                    all_figures_tables.append(
                        {
                            "visual_id": cap_id,
                            "type": cap_type,
                            "doc_id": doc_id,
                            "page": page_num,
                            "location_type": doc_loc_type,
                            "section_id": current_section["section_id"],
                            "paragraph_id": para_id,
                            "caption": text,
                        }
                    )

                # Track referenced visuals in body paragraphs
                if not is_cap:
                    for fr in refs["figure_refs"]:
                        k = re.sub(r"\s+", " ", fr.lower().replace("figures", "fig.").replace("figure", "fig."))
                        k = re.sub(r"fig\s+(\d)", r"fig. \1", k)
                        referenced_visuals[k].append(para_id)
                    for tr in refs["table_refs"]:
                        k = re.sub(r"\s+", " ", tr.lower())
                        referenced_visuals[k].append(para_id)

                # Extract acronyms
                if not in_references:
                    for acr, expansion in extract_acronyms_from_text(text):
                        akey = acr.upper()
                        if akey not in acronym_map:
                            acronym_map[akey] = {
                                "acronym": acr,
                                "canonical_expansion": expansion,
                                "aliases": sorted({acr, expansion}),
                                "first_paragraph_id": para_id,
                                "first_page": page_num,
                                "location_type": doc_loc_type,
                                "doc_id": doc_id,
                                "occurrences": 1,
                            }
                        else:
                            acronym_map[akey]["occurrences"] += 1
                            if expansion not in acronym_map[akey]["aliases"]:
                                acronym_map[akey]["aliases"].append(expansion)

        documents.append(
            {
                "doc_id": doc_id,
                "filename": doc_path.name,
                "path": str(doc_path),
                "sha256": entry.get("sha256") or sha256_file(doc_path),
                "backend": raw_ext["backend"],
                "extraction_status": raw_ext["extraction_status"],
                "location_type": doc_loc_type,
                "has_pdf_pages": bool(raw_ext.get("has_pdf_pages", doc_loc_type == "pdf_page")),
                "page_count": raw_ext["page_count"],
                "body_font_size": body_fs,
                "paragraph_count": doc_para_count,
                "section_ids": doc_section_ids,
                "char_count": doc_char_count,
                "estimated_tokens": estimate_tokens("x" * doc_char_count),
                "warnings": raw_ext.get("warnings", []),
            }
        )

    # Identify figures/tables referenced in prose but missing an extracted caption
    missing_visual_refs: List[Dict[str, Any]] = []
    for vkey, pids in sorted(referenced_visuals.items()):
        # Match by base figure/table number (e.g. fig. 1a -> fig. 1)
        base_key = re.sub(r"[a-z]$", "", vkey)
        if vkey not in captured_visual_keys and base_key not in captured_visual_keys:
            missing_visual_refs.append(
                {
                    "ref_label": vkey,
                    "referenced_in_paragraphs": pids[:10],
                    "note": "Referenced in body text but no matching caption block was extracted from the text layer.",
                }
            )

    total_chars = sum(d["char_count"] for d in documents)
    total_tokens = sum(s["estimated_tokens"] for s in all_sections)
    needs_batched_reading = total_chars > 25000 or total_tokens > 7500

    # Write per-section annotated text files for clean, low-token Agent reading
    para_by_id = {p["paragraph_id"]: p for p in all_paragraphs}
    for sec in all_sections:
        page_disp = f"{sec['page_start']}-{sec['page_end']}" if sec["page_start"] is not None else "non-PDF (page=null)"
        lines_out = [
            f"# Section {sec['section_id']}: {sec['raw_heading']}",
            f"# Role: {sec['section_role']} | Level: {sec['level']} | Location: {sec.get('location_type', 'pdf_page')} | Pages: {page_disp} | Chars: {sec['char_count']}",
            "",
        ]
        for pid in sec["paragraph_ids"]:
            p = para_by_id[pid]
            if p["page"] is not None:
                tag = f"[{pid} | p.{p['page']} | OCR]" if p["extraction_source"] == "ocr" else f"[{pid} | p.{p['page']}]"
            else:
                tag = f"[{pid} | {p.get('location_type', 'non_pdf')} | page=null]"
            lines_out.append(f"{tag} {p['text']}")
            lines_out.append("")
        write_text_utf8(sections_dir / f"{sec['section_id']}.txt", "\n".join(lines_out))

    # Build reading batches (~10,000 chars per batch, excluding references by default)
    reading_batches: List[Dict[str, Any]] = []
    cur_batch_secs: List[str] = []
    cur_batch_chars = 0
    for sec in all_sections:
        if sec["section_role"] == "references":
            continue
        if cur_batch_secs and (cur_batch_chars + sec["char_count"] > 10500):
            reading_batches.append(
                {
                    "batch_id": len(reading_batches) + 1,
                    "section_ids": cur_batch_secs,
                    "char_count": cur_batch_chars,
                }
            )
            cur_batch_secs = []
            cur_batch_chars = 0
        cur_batch_secs.append(sec["section_id"])
        cur_batch_chars += sec["char_count"]
    if cur_batch_secs:
        reading_batches.append(
            {
                "batch_id": len(reading_batches) + 1,
                "section_ids": cur_batch_secs,
                "char_count": cur_batch_chars,
            }
        )

    index_payload = {
        "schema_version": "1.0.0",
        "indexed_at": utc_now_iso(),
        "documents": documents,
        "sections": all_sections,
        "paragraphs": all_paragraphs,
        "figures_and_tables": all_figures_tables,
        "acronyms": sorted(acronym_map.values(), key=lambda x: (-x["occurrences"], x["acronym"])),
        "reading_batches": reading_batches,
        "diagnostics": {
            "total_documents": len(documents),
            "total_sections": len(all_sections),
            "total_paragraphs": len(all_paragraphs),
            "total_chars": total_chars,
            "estimated_tokens": total_tokens,
            "needs_batched_reading": needs_batched_reading,
            "encrypted_docs": encrypted_docs,
            "scanned_pages": scanned_pages,
            "garbled_pages": garbled_pages,
            "two_column_pages_count": len(two_column_pages),
            "stripped_headers_footers": all_stripped_hf[:20],
            "missing_visual_refs": missing_visual_refs,
        },
    }

    index_path = work_dir / "paper_index.json"
    write_json(index_path, index_payload)

    # Write compact reading_outline.md
    outline_lines = [
        "# Paper Reading Outline & Diagnostics",
        "",
        "## Document Summary",
        "",
        "| Doc ID | File | Backend | Status | Pages | Sections | Paragraphs | Est. Tokens |",
        "| --- | --- | --- | --- | ---: | ---: | ---: | ---: |",
    ]
    for d in documents:
        pages_disp = str(d["page_count"]) if d.get("has_pdf_pages") else f"non-PDF ({d.get('location_type', 'page=null')})"
        outline_lines.append(
            f"| `{d['doc_id']}` | {d['filename']} | `{d['backend']}` | `{d['extraction_status']}` | "
            f"{pages_disp} | {len(d['section_ids'])} | {d['paragraph_count']} | {d['estimated_tokens']} |"
        )

    outline_lines.extend(["", "## Diagnostics & Edge-Case Alerts", ""])
    diag = index_payload["diagnostics"]
    outline_lines.append(f"- **Total estimated tokens**: ~{diag['estimated_tokens']} (`needs_batched_reading={diag['needs_batched_reading']}`)")
    outline_lines.append(f"- **Two-column pages reconstructed**: {diag['two_column_pages_count']}")
    outline_lines.append(f"- **Repeating headers/footers stripped**: {len(diag['stripped_headers_footers'])}")
    if diag["encrypted_docs"]:
        outline_lines.append(f"- **ALERT — Encrypted/locked PDFs**: {', '.join(diag['encrypted_docs'])}")
    if diag["scanned_pages"]:
        outline_lines.append(f"- **ALERT — Scanned/image-only pages (no text layer)**: {diag['scanned_pages']}")
    if diag["garbled_pages"]:
        outline_lines.append(f"- **ALERT — Garbled encoding pages**: {diag['garbled_pages']}")
    if diag["missing_visual_refs"]:
        outline_lines.append(
            f"- **NOTE — Visual refs without extracted captions ({len(diag['missing_visual_refs'])})**: "
            + ", ".join(m["ref_label"] for m in diag["missing_visual_refs"][:12])
        )

    outline_lines.extend(
        [
            "",
            "## Native Section Hierarchy (Preserve This Exact Order!)",
            "",
            "| Section ID | Native Heading | Level | Role | Pages | Paragraphs | Chars | Text File |",
            "| --- | --- | ---: | --- | --- | --- | ---: | --- |",
        ]
    )
    for sec in all_sections:
        pids = sec["paragraph_ids"]
        prange = f"`{pids[0]}..{pids[-1]}` ({len(pids)})" if pids else "(empty)"
        indent = "  " * max(0, sec["level"] - 1)
        pdisp = f"{sec['page_start']}-{sec['page_end']}" if sec["page_start"] is not None else "page=null"
        outline_lines.append(
            f"| `{sec['section_id']}` | {indent}{sec['raw_heading']} | {sec['level']} | `{sec['section_role']}` | "
            f"{pdisp} | {prange} | {sec['char_count']} | `sections_text/{sec['section_id']}.txt` |"
        )

    if reading_batches:
        outline_lines.extend(["", "## Suggested Batched Reading Plan", ""])
        for b in reading_batches:
            outline_lines.append(
                f"- **Batch {b['batch_id']}** (~{b['char_count']} chars): "
                + ", ".join(f"`sections_text/{sid}.txt`" for sid in b["section_ids"])
            )

    if all_figures_tables:
        outline_lines.extend(["", "## Extracted Figures & Tables", ""])
        for ft in all_figures_tables:
            cap_preview = ft["caption"][:140] + ("..." if len(ft["caption"]) > 140 else "")
            ft_page = f"p.{ft['page']}" if ft.get("page") is not None else f"{ft.get('location_type') or 'non-PDF'} (page=null)"
            outline_lines.append(
                f"- **{ft['visual_id']}** (`{ft['paragraph_id']}` | {ft_page} | `{ft['section_id']}`): {cap_preview}"
            )

    if index_payload["acronyms"]:
        outline_lines.extend(["", "## Detected Acronym / Synonym Candidates (Merge Into Single Knowledge Items)", ""])
        for acr in index_payload["acronyms"][:30]:
            acr_page = f"p.{acr['first_page']}" if acr.get("first_page") is not None else f"{acr.get('location_type') or 'non-PDF'} (page=null)"
            outline_lines.append(
                f"- **`{acr['acronym']}`** = {acr['canonical_expansion']} "
                f"(first at `{acr['first_paragraph_id']}`, {acr_page}, count={acr['occurrences']})"
            )

    outline_path = work_dir / "reading_outline.md"
    write_text_utf8(outline_path, "\n".join(outline_lines) + "\n")

    return {
        "index_path": str(index_path),
        "outline_path": str(outline_path),
        "sections_text_dir": str(sections_dir),
        "diagnostics": diag,
        "documents": [
            {
                "doc_id": d["doc_id"],
                "filename": d["filename"],
                "backend": d["backend"],
                "extraction_status": d["extraction_status"],
                "page_count": d["page_count"],
                "paragraph_count": d["paragraph_count"],
            }
            for d in documents
        ],
    }


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Stage 2: Layout-aware extraction and section-faithful indexing.")
    parser.add_argument("--manifest", type=Path, default=None, help="Path to bootstrap_manifest.json.")
    parser.add_argument("--input", type=Path, action="append", default=[], help="Direct input document path(s) if no manifest.")
    parser.add_argument("--work-dir", type=Path, default=Path("/app/work"), help="Working directory.")
    parser.add_argument("--no-ocr-fallback", action="store_true", help="Disable OCR fallback on scanned PDF pages.")
    parser.add_argument("--render-problem-pages", action="store_true", help="Render scanned pages to PNG under work_dir/renders.")
    args = parser.parse_args(argv)

    source_entries: List[Dict[str, Any]] = []
    if args.manifest and args.manifest.exists():
        manifest = read_json(args.manifest)
        source_entries = list(manifest.get("source_files") or [])
    for idx, p in enumerate(args.input, start=len(source_entries) + 1):
        rp = p.resolve()
        source_entries.append(
            {
                "doc_id": f"d{idx}",
                "filename": rp.name,
                "path": str(rp),
                "sha256": sha256_file(rp),
            }
        )

    if not source_entries:
        print(json.dumps({"error": "No input documents provided via --manifest or --input."}, ensure_ascii=False))
        return 1

    summary = build_paper_index(
        source_entries=source_entries,
        work_dir=args.work_dir,
        ocr_fallback=not args.no_ocr_fallback,
        render_problem_pages=args.render_problem_pages,
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
