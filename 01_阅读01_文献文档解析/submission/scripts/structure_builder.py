#!/usr/bin/env python3
"""Step 5: Hierarchical Document Structure Builder.

Assembles the full structured scientific document model from triage, layout,
tables, and optional OCR results:
- Bibliographic metadata (title, authors, affiliations, abstract, keywords)
- Multi-level hierarchical section tree (numbered & unnumbered scientific headings)
- Display & inline equations with equation number tracking and symbol fidelity
- Figure & table caption registry, footnote registry, bibliography reference splitter
- Table-region prose deduplication (replaces in-table text blocks with clean anchors)
- Emits parsed_document.json AND provenance-anchored parsed_document.md
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

from _common import (
    GREEK_RE,
    MATH_SYMBOL_RE,
    bbox_overlap_ratio,
    import_pymupdf,
    join_lines_cleanly,
    read_json,
    utc_now_iso,
    write_json_atomic,
    write_text_atomic,
)
from table_extractor import is_likely_table_caption

DECIMAL_HEADING_RE = re.compile(r"^(\d+(?:\.\d+){0,3})\.?\s+(.+)$")
ROMAN_HEADING_RE = re.compile(r"^([IVXLCDM]+)\.\s+([A-Z].+)$")
LETTER_SUB_RE = re.compile(r"^([A-Z])\.\s+([A-Z].+)$")
CHINESE_HEADING_RE = re.compile(r"^(第[一二三四五六七八九十\d]+[章节部分]|[一二三四五六七八九十]+、)\s*(.+)$")

KNOWN_UNNUMBERED_HEADINGS = {
    "abstract", "summary", "introduction", "background", "related work",
    "materials and methods", "methods", "methodology", "experimental",
    "experimental section", "results", "results and discussion", "discussion",
    "conclusion", "conclusions", "acknowledgments", "acknowledgements",
    "funding", "author contributions", "competing interests", "data availability",
    "code availability", "references", "bibliography", "appendix",
    "supplementary information", "supplementary material", "keywords",
    "摘要", "引言", "绪论", "相关工作", "方法", "材料与方法", "实验",
    "结果", "结果与讨论", "讨论", "结论", "致谢", "参考文献", "附录",
}

FIG_CAPTION_RE = re.compile(
    r"^\s*(?:Figure|Fig\.|Scheme|Algorithm|Chart|图)\s*([A-Za-z]?\d+[A-Za-z]?)\b(.*)",
    re.IGNORECASE,
)
TAB_CAPTION_RE = re.compile(
    r"^\s*(?:Table|Tab\.|表)\s*([A-Za-z]?\d+[A-Za-z]?)\b(.*)",
    re.IGNORECASE,
)
EQ_TRAIL_RE = re.compile(r"^(.*?)\s+(\(\s*[A-Za-z]?\d+(?:\.\d+)?[a-z]?\s*\)|\[\s*\d+(?:\.\d+)?\s*\])\s*$")
AFFILIATION_CUE_RE = re.compile(
    r"(?:University|Institute|Department|School|College|Laboratory|Lab\.|Hospital|Center|Centre|Academy|Corp\.|Inc\.|@|Email|Correspondence|大学|学院|研究所|实验室)",
    re.IGNORECASE,
)
REF_SPLIT_RE = re.compile(r"(?:^|\n)\s*(\[\d{1,4}\]|\d{1,4}\.)\s+")


def _classify_heading(blk: Dict[str, Any], body_size: float, in_references: bool) -> Optional[Dict[str, Any]]:
    """Determine if a block is a section heading and infer its hierarchy level & number."""
    if blk.get("role") in ("caption", "equation", "table_cell"):
        return None
    txt = blk["text"].strip()
    if not txt or len(txt) > 150 or blk["line_count"] > 3:
        return None
    if FIG_CAPTION_RE.match(txt) or TAB_CAPTION_RE.match(txt):
        return None

    avg_sz = float(blk["font_stats"]["avg_size"])
    bold_r = float(blk["font_stats"]["bold_ratio"])
    is_prominent = (avg_sz >= body_size + 0.6) or (bold_r >= 0.75)

    # Check standard unnumbered scientific section headings
    clean_low = re.sub(r"[:\.\s]+$", "", txt).strip().lower()
    if clean_low in KNOWN_UNNUMBERED_HEADINGS:
        if in_references and clean_low not in ("appendix", "supplementary information", "supplementary material", "附录"):
            return None
        return {
            "level": 1,
            "number": None,
            "heading": txt.rstrip(":"),
            "confidence": "high" if is_prominent else "medium",
        }

    # Skip reference items once inside References section
    if in_references:
        return None

    # Decimal numbered heading: 1, 1.1, 2.3.1
    m_dec = DECIMAL_HEADING_RE.match(txt)
    if m_dec:
        num = m_dec.group(1)
        title = m_dec.group(2).strip()
        # Guard against normal numbered list sentences or years like "2024 was..."
        first_int = int(num.split(".")[0])
        if first_int > 50 or len(title) > 120 or (title.endswith(".") and len(title) > 70):
            return None
        if is_prominent or ("." in num and not title.endswith(".")):
            level = min(4, len(num.split(".")))
            return {"level": level, "number": num, "heading": title, "confidence": "high"}

    # Roman numeral heading: I. Introduction
    m_rom = ROMAN_HEADING_RE.match(txt)
    if m_rom and is_prominent and len(m_rom.group(2)) <= 100:
        return {"level": 1, "number": m_rom.group(1), "heading": m_rom.group(2).strip(), "confidence": "high"}

    # Letter subsection heading: A. Dataset
    m_let = LETTER_SUB_RE.match(txt)
    if m_let and is_prominent and len(m_let.group(2)) <= 100:
        return {"level": 2, "number": m_let.group(1), "heading": m_let.group(2).strip(), "confidence": "medium"}

    # Chinese heading
    m_cn = CHINESE_HEADING_RE.match(txt)
    if m_cn and is_prominent:
        return {"level": 1, "number": m_cn.group(1), "heading": m_cn.group(2).strip(), "confidence": "high"}

    return None


def _is_display_equation(blk: Dict[str, Any]) -> Tuple[bool, Optional[str], str]:
    txt = blk["text"].strip()
    if not txt or len(txt) > 350 or blk["line_count"] > 4:
        return False, None, txt
    if blk["features"].get("equation_number_hint"):
        hint = blk["features"]["equation_number_hint"]
        expr = txt.replace(hint, "").strip()
        return True, hint, expr
    m = EQ_TRAIL_RE.match(txt)
    if m:
        expr, label = m.group(1).strip(), m.group(2).strip()
        # Require equation-like content (math operators, =, Greek, or scripts)
        if (
            "=" in expr
            or MATH_SYMBOL_RE.search(expr)
            or blk["features"].get("has_script")
            or re.search(r"[+\-*/^_]", expr)
        ) and len(expr) <= 220:
            return True, label, expr
    # Unnumbered centered display equation (short, rich math symbols & '=' sign, not prose)
    words = txt.split()
    if (
        "=" in txt
        and len(words) <= 18
        and (MATH_SYMBOL_RE.search(txt) or blk["features"].get("has_script"))
        and not txt.endswith(".")
        and not CAPTION_START_HINT(txt)
    ):
        return True, None, txt
    return False, None, txt


def CAPTION_START_HINT(txt: str) -> bool:
    return bool(FIG_CAPTION_RE.match(txt) or TAB_CAPTION_RE.match(txt))


def _extract_metadata(
    blocks: List[Dict[str, Any]],
    body_size: float,
    pdf_meta: Dict[str, Any],
) -> Tuple[Dict[str, Any], set]:
    """Identify title, authors, affiliations, abstract, and keywords on front matter."""
    p1_blocks = [b for b in blocks if b["page_pdf_index"] == 1 and b["role"] != "table_cell"]
    consumed_meta_ids = set()

    title_blocks: List[Dict[str, Any]] = []
    authors_blocks: List[Dict[str, Any]] = []
    affiliation_blocks: List[Dict[str, Any]] = []
    abstract_blocks: List[Dict[str, Any]] = []
    keywords: List[str] = []

    if p1_blocks:
        # Find max font size in top half of page 1 (or first 6 blocks)
        front = p1_blocks[:10]
        max_sz = max(float(b["font_stats"]["max_size"]) for b in front)
        title_thresh = max(body_size + 1.8, max_sz - 1.5)

        first_section_idx = len(p1_blocks)
        for idx, b in enumerate(p1_blocks):
            t = b["text"].strip()
            tl = re.sub(r"[:\.\s]+$", "", t).lower()
            if tl == "abstract" or re.match(r"^abstract\b[:\.\s—-]*", t, re.IGNORECASE):
                first_section_idx = min(first_section_idx, idx)
                break
            if DECIMAL_HEADING_RE.match(t) and (b["font_stats"]["bold_ratio"] >= 0.6 or b["font_stats"]["avg_size"] > body_size):
                first_section_idx = min(first_section_idx, idx)
                break

        # Title: largest prominent blocks before first section
        for idx in range(min(first_section_idx, len(p1_blocks))):
            b = p1_blocks[idx]
            if float(b["font_stats"]["max_size"]) >= title_thresh and len(b["text"]) <= 300:
                title_blocks.append(b)
                consumed_meta_ids.add(b["block_id"])
            elif title_blocks:
                # Blocks between title and Abstract/Section 1 -> authors vs affiliations
                t = b["text"].strip()
                if re.match(r"^keywords?\s*[:：]", t, re.IGNORECASE):
                    kw_raw = re.sub(r"^keywords?\s*[:：]\s*", "", t, flags=re.IGNORECASE)
                    keywords = [k.strip() for k in re.split(r"[;,；，]", kw_raw) if k.strip()]
                    consumed_meta_ids.add(b["block_id"])
                elif AFFILIATION_CUE_RE.search(t):
                    affiliation_blocks.append(b)
                    consumed_meta_ids.add(b["block_id"])
                elif len(t) <= 220 and not t.endswith("."):
                    authors_blocks.append(b)
                    consumed_meta_ids.add(b["block_id"])

        # Abstract extraction
        in_abs = False
        for idx, b in enumerate(p1_blocks):
            t = b["text"].strip()
            tl = re.sub(r"[:\.\s]+$", "", t).lower()
            if tl in ("abstract", "摘要"):
                in_abs = True
                consumed_meta_ids.add(b["block_id"])
                continue
            if re.match(r"^(?:abstract|摘要)\s*[:：\.\—\-]\s*\S", t, re.IGNORECASE):
                abstract_blocks.append(b)
                consumed_meta_ids.add(b["block_id"])
                in_abs = True
                continue
            if in_abs:
                if re.match(r"^(?:keywords?|index\s+terms?|关键词)\s*[:：]", t, re.IGNORECASE):
                    kw_raw = re.sub(r"^(?:keywords?|index\s+terms?|关键词)\s*[:：]\s*", "", t, flags=re.IGNORECASE)
                    keywords = [k.strip() for k in re.split(r"[;,；，]", kw_raw) if k.strip()]
                    consumed_meta_ids.add(b["block_id"])
                    in_abs = False
                    break
                if _classify_heading(b, body_size, in_references=False) is not None:
                    in_abs = False
                    break
                # Stop if abstract switched from spanning band to multi-column body
                if abstract_blocks and abstract_blocks[-1]["is_spanning"] and not b["is_spanning"]:
                    in_abs = False
                    break
                abstract_blocks.append(b)
                consumed_meta_ids.add(b["block_id"])

    title_text = " ".join(b["text"].strip() for b in title_blocks).strip() or pdf_meta.get("title") or None
    authors_text = "; ".join(b["text"].strip() for b in authors_blocks).strip() or pdf_meta.get("author") or None
    affiliations_list = [
        {"text": b["text"].strip(), "page_pdf_index": b["page_pdf_index"], "block_id": b["block_id"], "bbox": b["bbox"]}
        for b in affiliation_blocks
    ]
    abs_text = "\n\n".join(
        re.sub(r"^(?:abstract|摘要)\s*[:：\.\—\-]\s*", "", b["text"].strip(), flags=re.IGNORECASE)
        for b in abstract_blocks
    ).strip() or None

    metadata = {
        "title": title_text,
        "title_anchors": [
            {"page_pdf_index": b["page_pdf_index"], "block_id": b["block_id"], "bbox": b["bbox"]}
            for b in title_blocks
        ],
        "authors": authors_text,
        "author_anchors": [
            {"page_pdf_index": b["page_pdf_index"], "block_id": b["block_id"], "bbox": b["bbox"]}
            for b in authors_blocks
        ],
        "affiliations": affiliations_list,
        "abstract": abs_text,
        "abstract_anchors": [
            {"page_pdf_index": b["page_pdf_index"], "block_id": b["block_id"], "bbox": b["bbox"]}
            for b in abstract_blocks
        ],
        "keywords": keywords,
        "pdf_embedded_metadata": pdf_meta,
    }
    return metadata, consumed_meta_ids


def _extract_references(ref_blocks: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Split bibliography blocks into individual structured reference items."""
    refs: List[Dict[str, Any]] = []
    if not ref_blocks:
        return refs

    cur_blocks: List[Dict[str, Any]] = []

    def flush() -> None:
        if not cur_blocks:
            return
        full_txt = join_lines_cleanly([b["text"] for b in cur_blocks])
        m = re.match(r"^\s*(\[\d{1,4}\]|\d{1,4}\.)\s*(.*)", full_txt)
        marker = m.group(1) if m else f"ref_{len(refs) + 1}"
        refs.append({
            "ref_id": f"ref_{len(refs) + 1}",
            "marker": marker,
            "raw_text": full_txt,
            "page_pdf_index": cur_blocks[0]["page_pdf_index"],
            "block_ids": [b["block_id"] for b in cur_blocks],
            "bbox": cur_blocks[0]["bbox"],
        })

    for b in ref_blocks:
        t = b["text"].strip()
        if re.match(r"^\s*(?:\[\d{1,4}\]|\d{1,4}\.\s+)", t):
            flush()
            cur_blocks = [b]
        else:
            if not cur_blocks:
                cur_blocks = [b]
            else:
                # If previous entry ended with year/page/period and current starts with Author surname pattern
                prev_t = cur_blocks[-1]["text"].strip()
                if prev_t.endswith(".") and re.match(r"^[A-Z][a-z]+,\s+[A-Z]\.", t):
                    flush()
                    cur_blocks = [b]
                else:
                    cur_blocks.append(b)
    flush()
    return refs


def _extract_table_headers(tbl: Dict[str, Any]) -> List[str]:
    mat = tbl.get("matrix")
    if not isinstance(mat, list) or not mat:
        return []
    hdr_rows = max(1, min(int(tbl.get("header_rows") or 1), len(mat)))
    ncols = max((len(r) for r in mat[:hdr_rows] if isinstance(r, list)), default=0)
    if ncols == 0:
        return []
    headers: List[str] = []
    for c in range(ncols):
        parts: List[str] = []
        for r in range(hdr_rows):
            row = mat[r]
            if isinstance(row, list) and c < len(row):
                v = str(row[c] or "").strip()
                if v and (not parts or parts[-1] != v):
                    parts.append(v)
        headers.append(" / ".join(parts))
    return headers


def build_document_structure(parsed_doc: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Build a concise, judge-readable document_structure digest for result.json."""
    if not isinstance(parsed_doc, dict):
        return {
            "title": None,
            "authors": None,
            "has_abstract": False,
            "section_tree": [],
            "figure_captions": [],
            "tables_summary": [],
            "equation_count": 0,
            "equation_pages": [],
            "reference_count": 0,
            "reference_pages": [],
            "stripped_headers_footers": [],
        }

    meta = parsed_doc.get("metadata") if isinstance(parsed_doc.get("metadata"), dict) else {}
    sections = parsed_doc.get("sections") or []
    fig_caps = parsed_doc.get("figure_captions") or []
    tables = parsed_doc.get("tables") or []
    stitched_tables = parsed_doc.get("stitched_tables") or []
    equations = parsed_doc.get("equations") or []
    references = parsed_doc.get("references") or []
    running_elements = parsed_doc.get("running_elements") or []

    section_tree: List[Dict[str, Any]] = []
    for s in sections[:60]:
        if not isinstance(s, dict):
            continue
        sa = s.get("start_anchor") if isinstance(s.get("start_anchor"), dict) else {}
        num = s.get("number")
        h_txt = str(s.get("heading") or "").strip()
        full_heading = f"{num} {h_txt}".strip() if num else h_txt
        loc_id = sa.get("block_id") or sa.get("paragraph_id") or s.get("section_id")
        section_tree.append({
            "heading": full_heading[:160],
            "level": int(s.get("level") or 1),
            "page": sa.get("page_pdf_index"),
            "location_id": loc_id,
        })

    figure_summaries: List[Dict[str, Any]] = []
    for idx, fc in enumerate(fig_caps[:30], start=1):
        if not isinstance(fc, dict):
            continue
        raw_cap = str(fc.get("text") or fc.get("caption") or "").strip()
        figure_summaries.append({
            "id": fc.get("caption_id") or fc.get("paragraph_id") or f"fig_{idx}",
            "page": fc.get("page_pdf_index"),
            "caption_preview": raw_cap[:160],
        })

    # Logical tables summary: stitched cross-page tables + standalone non-stitched tables
    stitched_seg_ids = {
        sid
        for st in stitched_tables
        if isinstance(st, dict)
        for sid in (st.get("segment_ids") or [])
    }
    tables_summary: List[Dict[str, Any]] = []
    for t in tables:
        if not isinstance(t, dict):
            continue
        tid = t.get("table_id")
        if tid in stitched_seg_ids:
            continue
        p = t.get("page_pdf_index")
        tables_summary.append({
            "table_id": tid,
            "caption": (str(t.get("caption"))[:160] if t.get("caption") else None),
            "pages": [p] if isinstance(p, int) else [],
            "headers": _extract_table_headers(t),
            "row_count": int(t.get("row_count") or 0),
            "is_cross_page": False,
            "extraction_mode": t.get("extraction_mode") or "vector_text",
        })
    for st in stitched_tables:
        if not isinstance(st, dict):
            continue
        seg_pages = sorted({
            a["page_pdf_index"]
            for a in (st.get("segment_anchors") or [])
            if isinstance(a, dict) and isinstance(a.get("page_pdf_index"), int)
        })
        if not seg_pages and isinstance(st.get("page_span"), list) and len(st["page_span"]) == 2:
            if all(isinstance(x, int) for x in st["page_span"]):
                seg_pages = list(range(st["page_span"][0], st["page_span"][1] + 1))
        tables_summary.append({
            "table_id": st.get("stitched_table_id"),
            "caption": (str(st.get("caption"))[:160] if st.get("caption") else None),
            "pages": seg_pages,
            "headers": _extract_table_headers(st),
            "row_count": int(st.get("row_count") or 0),
            "is_cross_page": True,
            "extraction_mode": "vector_text_stitched",
            "segment_ids": list(st.get("segment_ids") or []),
        })
    tables_summary.sort(key=lambda x: (x["pages"][0] if x["pages"] else 999999, str(x.get("table_id") or "")))

    eq_pages = sorted({
        e["page_pdf_index"]
        for e in equations
        if isinstance(e, dict) and isinstance(e.get("page_pdf_index"), int)
    })
    ref_pages = sorted({
        r["page_pdf_index"]
        for r in references
        if isinstance(r, dict) and isinstance(r.get("page_pdf_index"), int)
    })

    stripped_hf: List[str] = []
    seen_hf: set = set()
    for relem in running_elements:
        if not isinstance(relem, dict):
            continue
        txt = str(relem.get("text") or "").strip()
        if txt and txt not in seen_hf:
            seen_hf.add(txt)
            stripped_hf.append(txt[:140])
            if len(stripped_hf) >= 25:
                break

    return {
        "title": meta.get("title"),
        "authors": meta.get("authors"),
        "has_abstract": bool(meta.get("abstract") and str(meta.get("abstract")).strip()),
        "section_tree": section_tree,
        "figure_captions": figure_summaries,
        "tables_summary": tables_summary[:30],
        "equation_count": len(equations),
        "equation_pages": eq_pages,
        "reference_count": len(references),
        "reference_pages": ref_pages,
        "stripped_headers_footers": stripped_hf,
    }


def _build_markdown(doc: Dict[str, Any]) -> str:
    """Render clean, structured, provenance-anchored Markdown for both humans and Agents."""
    lines: List[str] = []
    meta = doc["metadata"]
    title = meta.get("title") or doc["source_pdf"]["name"]
    lines.append(f"# {title}")
    lines.append("")
    if meta.get("authors"):
        lines.append(f"**Authors:** {meta['authors']}")
    if meta.get("affiliations"):
        aff_str = " | ".join(a["text"] for a in meta["affiliations"])
        lines.append(f"**Affiliations:** {aff_str}")
    if meta.get("keywords"):
        lines.append(f"**Keywords:** {', '.join(meta['keywords'])}")
    lines.append(
        f"**Source:** `{doc['source_pdf']['name']}` "
        f"({doc['source_pdf']['page_count']} pages, backend: `{doc['source_pdf']['backend_used']}`)"
    )
    lines.append("")

    if meta.get("abstract"):
        anc = ""
        if meta.get("abstract_anchors"):
            a0 = meta["abstract_anchors"][0]
            anc = f" `[p{a0['page_pdf_index']}|{a0['block_id']}]`"
        lines.append(f"## Abstract{anc}")
        lines.append("")
        lines.append(meta["abstract"])
        lines.append("")

    # Table lookup by page + table_id for inline placement notes
    tables_by_id = {t["table_id"]: t for t in doc.get("tables", [])}
    eqs_by_block = {e["block_id"]: e for e in doc.get("equations", [])}
    blocks_by_id = {b["block_id"]: b for b in doc.get("blocks", [])}

    # Render sections in order
    emitted_blocks = set(a["block_id"] for a in meta.get("title_anchors", []))
    emitted_blocks.update(a["block_id"] for a in meta.get("author_anchors", []))
    emitted_blocks.update(a["block_id"] for a in meta.get("affiliations", []))
    emitted_blocks.update(a["block_id"] for a in meta.get("abstract_anchors", []))

    for sec in doc.get("sections", []):
        hashes = "#" * min(6, max(2, sec["level"] + 1))
        num_prefix = f"{sec['number']} " if sec.get("number") else ""
        anc = f"`[p{sec['start_anchor']['page_pdf_index']}|{sec['start_anchor']['block_id']}]`"
        lines.append(f"{hashes} {num_prefix}{sec['heading']} {anc}")
        lines.append("")
        if sec.get("is_references"):
            for ref in doc.get("references", []):
                lines.append(f"- {ref['raw_text']} `[p{ref['page_pdf_index']}|{ref['block_ids'][0]}]`")
            lines.append("")
            continue

        emitted_table_refs = set()
        for bid in sec.get("block_ids", []):
            if bid in emitted_blocks:
                continue
            emitted_blocks.add(bid)
            b = blocks_by_id.get(bid)
            if not b:
                continue
            if b["role"] == "table_cell":
                tid = b.get("linked_table_id")
                if tid and tid not in emitted_table_refs:
                    emitted_table_refs.add(tid)
                    t = tables_by_id.get(tid)
                    if t:
                        cap = t.get("caption") or f"Table ({tid})"
                        lines.append(f"> **[Table Anchor `{tid}` | p{t['page_pdf_index']}]** {cap}")
                        lines.append("")
                        if t.get("markdown"):
                            lines.append(t["markdown"])
                            lines.append("")
                        elif t.get("extraction_mode") == "image_only":
                            lines.append(f"> *[Image-only table — requires visual/OCR inspection; crop: `{t.get('crop_path')}`]*")
                            lines.append("")
                continue

            if bid in eqs_by_block:
                eq = eqs_by_block[bid]
                lbl = f" {eq['label']}" if eq.get("label") else ""
                lines.append(f"$$ {eq['expression']} $$ {lbl} `[p{eq['page_pdf_index']}|{bid}]`")
                lines.append("")
                continue

            anchor = f"`[p{b['page_pdf_index']}|{bid}]`"
            cont_note = ""
            if b.get("continued_to"):
                cont_note = f" *(continues -> `{b['continued_to']}`)*"
            elif b.get("continued_from"):
                cont_note = f" *(continued from `{b['continued_from']}`)*"
            lines.append(f"{b['text']} {anchor}{cont_note}")
            lines.append("")

    # Dedicated Tables registry (including stitched cross-page tables)
    if doc.get("tables") or doc.get("stitched_tables"):
        lines.append("## Extracted Tables Registry")
        lines.append("")
        for st in doc.get("stitched_tables", []):
            lines.append(
                f"### Stitched Table {st.get('table_number') or st['stitched_table_id']} "
                f"(Pages {st['page_span'][0]}-{st['page_span'][1]}, segments: {', '.join(st['segment_ids'])})"
            )
            if st.get("caption"):
                lines.append(f"*{st['caption']}*")
            lines.append("")
            if st.get("markdown"):
                lines.append(st["markdown"])
                lines.append("")
        for t in doc.get("tables", []):
            lines.append(
                f"### Table `{t['table_id']}` (Page {t['page_pdf_index']}, bbox={t['bbox']}, mode=`{t['extraction_mode']}`)"
            )
            if t.get("caption"):
                lines.append(f"*{t['caption']}*")
            lines.append("")
            if t.get("markdown"):
                lines.append(t["markdown"])
                lines.append("")
            elif t.get("extraction_mode") == "image_only":
                lines.append(f"*Image-only table; cell values not fabricated. Crop: `{t.get('crop_path')}`*")
                lines.append("")
            for fn in t.get("footnotes", []):
                lines.append(f"- Table note `[p{t['page_pdf_index']}|{fn['block_id']}]`: {fn['text']}")
            if t.get("footnotes"):
                lines.append("")

    # Equations registry
    if doc.get("equations"):
        lines.append("## Display Equations Registry")
        lines.append("")
        for eq in doc["equations"]:
            lbl = eq.get("label") or "(unnumbered)"
            lines.append(
                f"- **{eq['equation_id']}** {lbl} `[p{eq['page_pdf_index']}|{eq['block_id']}]` "
                f"(fidelity=`{eq['symbol_fidelity']}`): `{eq['expression']}`"
            )
        lines.append("")

    # Figure captions registry
    if doc.get("figure_captions"):
        lines.append("## Figure Captions")
        lines.append("")
        for fc in doc["figure_captions"]:
            lines.append(f"- **Fig. {fc.get('figure_number') or '?'}** `[p{fc['page_pdf_index']}|{fc['block_id']}]`: {fc['text']}")
        lines.append("")

    # Footnotes registry
    if doc.get("footnotes"):
        lines.append("## Footnotes")
        lines.append("")
        for fn in doc["footnotes"]:
            lines.append(f"- `{fn['footnote_id']}` (p{fn['page_pdf_index']}): {fn['text']}")
        lines.append("")

    # OCR pages appendix (if any)
    if doc.get("ocr_pages"):
        lines.append("## OCR / Scanned Page Extracts")
        lines.append("")
        for op in doc["ocr_pages"]:
            lines.append(
                f"### Page {op['page_pdf_index']} (status=`{op['status']}`, "
                f"mean_conf={op.get('mean_confidence')}, render=`{op.get('render_path')}`)"
            )
            lines.append("")
            if op.get("text"):
                lines.append(op["text"])
            else:
                lines.append(f"*No OCR text available (`{op.get('reason', 'ocr_unavailable')}`). Inspect rendered image.*")
            lines.append("")

    return "\n".join(lines).strip() + "\n"


def run_structure_build(
    triage_path: Path,
    layout_path: Path,
    tables_path: Optional[Path],
    ocr_path: Optional[Path],
    out_json: Path,
    out_md: Path,
    crops_dir: Optional[Path] = None,
    render_equation_crops: bool = True,
) -> Dict[str, Any]:
    ts = utc_now_iso()
    triage = read_json(triage_path)
    layout = read_json(layout_path)
    tables_doc = read_json(tables_path) if tables_path and tables_path.is_file() else {"tables": [], "stitched_tables": []}
    ocr_doc = read_json(ocr_path) if ocr_path and ocr_path.is_file() else {"pages": []}

    body_size = float(layout.get("body_font_size") or 10.0)
    blocks: List[Dict[str, Any]] = [dict(b) for b in layout.get("blocks", [])]
    tables: List[Dict[str, Any]] = tables_doc.get("tables", [])
    stitched_tables: List[Dict[str, Any]] = tables_doc.get("stitched_tables", [])

    # Step 1: Mark blocks whose bbox falls substantially inside extracted vector tables
    tables_by_page: Dict[int, List[Dict[str, Any]]] = {}
    for t in tables:
        if t.get("extraction_mode") == "vector_text" and t.get("bbox"):
            tables_by_page.setdefault(t["page_pdf_index"], []).append(t)

    for b in blocks:
        if not b.get("bbox"):
            continue
        pno = b["page_pdf_index"]
        for t in tables_by_page.get(pno, []):
            if b["block_id"] == t.get("caption_block_id"):
                continue
            if bbox_overlap_ratio(b["bbox"], t["bbox"]) >= 0.50:
                b["role"] = "table_cell"
                b["linked_table_id"] = t["table_id"]
                break

    # Step 2: Extract front-matter metadata
    metadata, consumed_meta_ids = _extract_metadata(blocks, body_size, triage.get("pdf_metadata", {}))

    # Step 3: Build hierarchical sections, equations, figure/table captions, and references
    sections: List[Dict[str, Any]] = []
    equations: List[Dict[str, Any]] = []
    figure_captions: List[Dict[str, Any]] = []
    table_captions: List[Dict[str, Any]] = []
    ref_blocks: List[Dict[str, Any]] = []

    current_section: Optional[Dict[str, Any]] = None
    in_references = False
    sec_stack: List[Tuple[int, str]] = []  # (level, section_id)

    # Open PDF optionally to crop garbled/complex display equations
    pymupdf = import_pymupdf()
    pdf_doc = None
    if render_equation_crops and crops_dir and pymupdf and triage.get("readable") and triage.get("pdf_path"):
        try:
            pdf_doc = pymupdf.open(triage["pdf_path"])
        except Exception:
            pdf_doc = None

    try:
        for b in blocks:
            bid = b["block_id"]
            pno = b["page_pdf_index"]
            txt = b["text"].strip()

            # Captions registry
            m_fig = FIG_CAPTION_RE.match(txt)
            if m_fig:
                b["role"] = "figure_caption"
                figure_captions.append({
                    "caption_id": f"fig_cap_{len(figure_captions) + 1}",
                    "figure_number": m_fig.group(1),
                    "page_pdf_index": pno,
                    "printed_page_label": b.get("printed_page_label"),
                    "block_id": bid,
                    "bbox": b["bbox"],
                    "text": txt,
                })
            else:
                m_tab = TAB_CAPTION_RE.match(txt) if is_likely_table_caption(txt, b) else None
                if m_tab:
                    b["role"] = "table_caption"
                    table_captions.append({
                        "caption_id": f"tab_cap_{len(table_captions) + 1}",
                        "table_number": m_tab.group(1),
                        "page_pdf_index": pno,
                        "printed_page_label": b.get("printed_page_label"),
                        "block_id": bid,
                        "bbox": b["bbox"],
                        "text": txt,
                    })

            if bid in consumed_meta_ids:
                continue

            # Check section heading
            h_info = _classify_heading(b, body_size, in_references=in_references)
            if h_info is not None:
                b["role"] = "heading"
                sec_id = f"sec_{len(sections) + 1}"
                lvl = h_info["level"]
                while sec_stack and sec_stack[-1][0] >= lvl:
                    sec_stack.pop()
                parent_id = sec_stack[-1][1] if sec_stack else None
                sec_stack.append((lvl, sec_id))

                is_ref_sec = bool(re.match(r"^(?:references|bibliography|参考文献)\b", h_info["heading"], re.IGNORECASE))
                in_references = is_ref_sec

                current_section = {
                    "section_id": sec_id,
                    "parent_id": parent_id,
                    "level": lvl,
                    "number": h_info["number"],
                    "heading": h_info["heading"],
                    "is_references": is_ref_sec,
                    "page_span": [pno, pno],
                    "start_anchor": {"page_pdf_index": pno, "block_id": bid, "bbox": b["bbox"]},
                    "block_ids": [],
                }
                sections.append(current_section)
                continue

            # Ensure a root section exists if body text starts before any explicit heading
            if current_section is None:
                current_section = {
                    "section_id": "sec_0",
                    "parent_id": None,
                    "level": 1,
                    "number": None,
                    "heading": "Document Body",
                    "is_references": False,
                    "page_span": [pno, pno],
                    "start_anchor": {"page_pdf_index": pno, "block_id": bid, "bbox": b["bbox"]},
                    "block_ids": [],
                }
                sections.append(current_section)

            current_section["page_span"][1] = max(current_section["page_span"][1], pno)
            current_section["block_ids"].append(bid)

            if in_references:
                b["role"] = "reference"
                ref_blocks.append(b)
                continue

            # Check display equation
            if b["role"] != "table_cell":
                is_eq, eq_label, eq_expr = _is_display_equation(b)
                if is_eq:
                    b["role"] = "equation"
                    garble = b["features"]["garble"]
                    fidelity = "garbled_glyph" if garble["is_garbled"] else "reported"
                    crop_path = None
                    if (fidelity == "garbled_glyph" or eq_label is not None) and pdf_doc is not None and b.get("bbox"):
                        try:
                            crops_dir.mkdir(parents=True, exist_ok=True)
                            pg = pdf_doc[pno - 1]
                            x0, y0, x1, y1 = b["bbox"]
                            clip = pymupdf.Rect(max(0, x0 - 6), max(0, y0 - 4), min(pg.rect.width, x1 + 6), min(pg.rect.height, y1 + 4))
                            pix = pg.get_pixmap(dpi=250, clip=clip)
                            out_png = crops_dir / f"eq_p{pno}_{len(equations) + 1}.png"
                            pix.save(str(out_png))
                            crop_path = str(out_png)
                        except Exception:
                            crop_path = None

                    equations.append({
                        "equation_id": f"eq_{len(equations) + 1}",
                        "label": eq_label,
                        "page_pdf_index": pno,
                        "printed_page_label": b.get("printed_page_label"),
                        "block_id": bid,
                        "bbox": b["bbox"],
                        "expression": eq_expr,
                        "raw_text": b["raw_text"],
                        "has_greek": b["features"]["has_greek"],
                        "has_script": b["features"]["has_script"],
                        "symbol_fidelity": fidelity,
                        "crop_path": crop_path,
                    })
    finally:
        if pdf_doc is not None:
            pdf_doc.close()

    references = _extract_references(ref_blocks)

    # Inline math statistics across body blocks
    inline_math_blocks = [
        {
            "block_id": b["block_id"],
            "page_pdf_index": b["page_pdf_index"],
            "has_greek": b["features"]["has_greek"],
            "has_script": b["features"]["has_script"],
            "has_math_symbols": b["features"]["has_math_symbols"],
        }
        for b in blocks
        if b["role"] == "body" and (b["features"]["has_greek"] or b["features"]["has_script"] or b["features"]["has_math_symbols"])
    ]

    parsed_doc: Dict[str, Any] = {
        "schema_version": "1.0.0",
        "created_at": ts,
        "source_pdf": {
            "name": triage.get("pdf_name"),
            "path": triage.get("pdf_path"),
            "sha256": triage.get("sha256"),
            "page_count": triage.get("page_count", 0),
            "document_class": triage.get("summary", {}).get("document_class"),
            "backend_used": layout.get("backend_used"),
            "body_font_size": body_size,
        },
        "metadata": metadata,
        "pages": layout.get("pages", []),
        "sections": sections,
        "blocks": blocks,
        "stitched_paragraphs": layout.get("stitched_paragraphs", []),
        "tables": tables,
        "stitched_tables": stitched_tables,
        "missing_table_segments": tables_doc.get("missing_table_segments", []),
        "equations": equations,
        "inline_math_index": inline_math_blocks,
        "figure_captions": figure_captions,
        "table_captions": table_captions,
        "footnotes": layout.get("footnotes", []),
        "running_elements": layout.get("running_elements", []),
        "references": references,
        "ocr_pages": ocr_doc.get("pages", []),
    }
    parsed_doc["document_structure"] = build_document_structure(parsed_doc)

    write_json_atomic(out_json, parsed_doc)
    md_text = _build_markdown(parsed_doc)
    write_text_atomic(out_md, md_text)
    return parsed_doc


def main() -> int:
    parser = argparse.ArgumentParser(description="Build structured document JSON and Markdown.")
    parser.add_argument("--triage", required=True, help="Path to triage_report.json")
    parser.add_argument("--layout", required=True, help="Path to layout_blocks.json")
    parser.add_argument("--tables", default=None, help="Path to tables.json")
    parser.add_argument("--ocr", default=None, help="Path to ocr_results.json")
    parser.add_argument("--out-json", required=True, help="Output parsed_document.json path")
    parser.add_argument("--out-md", required=True, help="Output parsed_document.md path")
    parser.add_argument("--crops-dir", default=None, help="Directory for equation crop PNGs")
    parser.add_argument("--no-eq-crops", action="store_true", help="Disable equation PNG crop rendering")
    args = parser.parse_args()

    doc = run_structure_build(
        triage_path=Path(args.triage),
        layout_path=Path(args.layout),
        tables_path=Path(args.tables) if args.tables else None,
        ocr_path=Path(args.ocr) if args.ocr else None,
        out_json=Path(args.out_json),
        out_md=Path(args.out_md),
        crops_dir=Path(args.crops_dir) if args.crops_dir else None,
        render_equation_crops=not args.no_eq_crops,
    )
    print(
        f"[structure] sections={len(doc['sections'])} tables={len(doc['tables'])} "
        f"equations={len(doc['equations'])} figs={len(doc['figure_captions'])} refs={len(doc['references'])}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
