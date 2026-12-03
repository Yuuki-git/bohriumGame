#!/usr/bin/env python3
"""Step 4: Complex Table Extractor & Cross-Page Table Stitcher.

Supports:
- Native PyMuPDF find_tables() with stroke-artifact empty column pruning & merged-cell inference
- Booktabs / three-line academic table reconstruction from horizontal rules + X-column clustering
- pdfplumber fallback when PyMuPDF is unavailable
- Multi-level header detection, rowspan/colspan HTML rendering, GFM Markdown, and JSON matrix output
- Table caption & table-footnote association with exact page + bbox anchors
- Cross-page continued table detection & header-deduplicated stitching
- Image-only / raster table detection with 300-DPI PNG cropping (zero cell fabrication)
"""

from __future__ import annotations

import argparse
import html as html_mod
import math
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

from _common import (
    bbox_area,
    bbox_overlap_ratio,
    bbox_union,
    detect_backends,
    import_optional,
    import_pymupdf,
    normalize_text,
    parse_page_spec,
    read_json,
    round_bbox,
    utc_now_iso,
    write_json_atomic,
)

TABLE_CAPTION_RE = re.compile(
    r"^\s*(?:Table|Tab\.|表)\s*([A-Za-z]?\d+[A-Za-z]?)\b(.*)",
    re.IGNORECASE,
)
CONTINUED_RE = re.compile(r"\b(?:continued|cont\.?|cont'd)\b|续表|（续）|\(续\)", re.IGNORECASE)
TABLE_NOTE_RE = re.compile(r"^\s*(?:Notes?:|Note\.|\*{1,3}|†|‡|§|[a-d]\s+[A-Z]|注[:：])", re.IGNORECASE)
FIG_CAPTION_BREAK_RE = re.compile(
    r"^\s*(?:Figure|Fig\.|Scheme|Algorithm|Chart|图)\s*[A-Za-z]?\d+[A-Za-z]?(?:[\.\:\-\—\–\s]|$)",
    re.IGNORECASE,
)
SECTION_HEADING_BREAK_RE = re.compile(
    r"^\s*(?:(?:\d+(?:\.\d+){0,3}\.?|[IVXLCDM]+\.)\s+[A-Z]|"
    r"(?:Introduction|Background|Methods?|Materials?\s+and\s+Methods?|Results?|Discussion|Conclusions?|References|Appendix)\b)",
    re.IGNORECASE,
)
INLINE_TABLE_REF_EN_RE = re.compile(
    r"^\s+(?:reports?|shows?|summarizes?|lists?|compares?|presents?|gives?|provides?|"
    r"contains?|indicates?|demonstrates?|illustrates?|depicts?|describes?|displays?|"
    r"details?|outlines?|highlights?|reveals?|confirms?|evaluates?|measures?|tabulates?|"
    r"is|are|was|were|has|have|had|can|could|may|might|will|would|also|further|below|above)\b"
)
INLINE_TABLE_REF_ZH_RE = re.compile(
    r"^\s*(?:显示|列出|给出|表明|比较|汇总了|总结了|展示了|呈现了|包含|记录了|中|为|是|的|所示|如下)"
)


def is_likely_table_caption(text: str, block: Optional[Dict[str, Any]] = None) -> bool:
    """Return True if text looks like a genuine Table/表 caption rather than an in-text prose reference."""
    s = (text or "").strip()
    if not s or len(s) > 400:
        return False
    m = TABLE_CAPTION_RE.match(s)
    if not m:
        return False
    raw_rest = m.group(2) or ""
    rest = raw_rest.strip()
    if not rest:
        return True
    if rest[0] in (".", ":", "：", "-", "—", "–", "|"):
        return True
    if rest[0] in ("(", "（") and CONTINUED_RE.search(rest[:40]):
        return True
    if s.startswith("表"):
        return not bool(INLINE_TABLE_REF_ZH_RE.match(rest))
    if INLINE_TABLE_REF_EN_RE.match(raw_rest):
        return False
    bold_ratio = 0.0
    if isinstance(block, dict):
        fs = block.get("font_stats")
        if isinstance(fs, dict):
            bold_ratio = float(fs.get("bold_ratio") or 0.0)
    if bold_ratio >= 0.5:
        return True
    # Unpunctuated English caption (e.g. 'Table 1 Summary of parameters') starts with uppercase/digit/CJK
    if len(s) <= 180 and (rest[0].isupper() or rest[0].isdigit() or ("\u4e00" <= rest[0] <= "\u9fff")):
        return True
    return False


def _clean_cell_text(val: Any) -> str:
    if val is None:
        return ""
    s = normalize_text(str(val))
    s = re.sub(r"\s*\n\s*", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def _render_markdown_table(matrix: List[List[str]], header_rows: int = 1) -> str:
    if not matrix:
        return ""
    ncols = max(len(r) for r in matrix)
    if ncols == 0:
        return ""
    norm = [r + [""] * (ncols - len(r)) for r in matrix]

    def esc(cell: str) -> str:
        return cell.replace("|", "\\|").replace("\n", " ").strip()

    # Collapse multi-row header into single GFM header row joined by " / "
    hdr_count = max(1, min(header_rows, len(norm)))
    if hdr_count == 1:
        hdr = [esc(c) for c in norm[0]]
    else:
        hdr = []
        for c in range(ncols):
            parts = []
            for r in range(hdr_count):
                v = esc(norm[r][c])
                if v and (not parts or parts[-1] != v):
                    parts.append(v)
            hdr.append(" / ".join(parts))

    lines = [
        "| " + " | ".join(hdr) + " |",
        "| " + " | ".join(["---"] * ncols) + " |",
    ]
    for r in norm[hdr_count:]:
        lines.append("| " + " | ".join(esc(c) for c in r) + " |")
    return "\n".join(lines)


def _render_html_table(cells: List[Dict[str, Any]], nrows: int, ncols: int, header_rows: int) -> str:
    if not cells or nrows == 0 or ncols == 0:
        return ""
    by_row: Dict[int, List[Dict[str, Any]]] = {r: [] for r in range(nrows)}
    for c in cells:
        by_row.setdefault(c["row"], []).append(c)
    for r in by_row:
        by_row[r].sort(key=lambda x: x["col"])

    parts = ["<table>"]
    if header_rows > 0:
        parts.append("  <thead>")
        for r in range(min(header_rows, nrows)):
            parts.append("    <tr>")
            for c in by_row.get(r, []):
                attrs = []
                if c["colspan"] > 1:
                    attrs.append(f'colspan="{c["colspan"]}"')
                if c["rowspan"] > 1:
                    attrs.append(f'rowspan="{c["rowspan"]}"')
                attr_s = (" " + " ".join(attrs)) if attrs else ""
                parts.append(f"      <th{attr_s}>{html_mod.escape(c['text'])}</th>")
            parts.append("    </tr>")
        parts.append("  </thead>")

    parts.append("  <tbody>")
    for r in range(min(header_rows, nrows), nrows):
        parts.append("    <tr>")
        for c in by_row.get(r, []):
            attrs = []
            if c["colspan"] > 1:
                attrs.append(f'colspan="{c["colspan"]}"')
            if c["rowspan"] > 1:
                attrs.append(f'rowspan="{c["rowspan"]}"')
            attr_s = (" " + " ".join(attrs)) if attrs else ""
            parts.append(f"      <td{attr_s}>{html_mod.escape(c['text'])}</td>")
        parts.append("    </tr>")
    parts.append("  </tbody>")
    parts.append("</table>")
    return "\n".join(parts)


def _build_cells_from_matrix(
    raw_matrix: List[List[Optional[str]]],
    cell_boxes: Optional[List[List[Optional[List[float]]]]],
    header_rows: int,
) -> Tuple[List[List[str]], List[Dict[str, Any]]]:
    """Prune spurious stroke-artifact empty columns/rows and infer rowspan/colspan."""
    if not raw_matrix:
        return [], []
    nrows = len(raw_matrix)
    ncols = max(len(r) for r in raw_matrix)
    if ncols == 0:
        return [], []

    # Pad ragged rows
    mat: List[List[Optional[str]]] = [list(r) + [None] * (ncols - len(r)) for r in raw_matrix]
    boxes: List[List[Optional[List[float]]]] = []
    if cell_boxes:
        for r in range(nrows):
            row_b = list(cell_boxes[r]) if r < len(cell_boxes) else []
            row_b += [None] * (ncols - len(row_b))
            boxes.append(row_b)
    else:
        boxes = [[None] * ncols for _ in range(nrows)]

    # Identify spurious empty columns (e.g., PyMuPDF 2pt vertical stroke artifact columns)
    keep_cols: List[int] = []
    for c in range(ncols):
        col_texts = [_clean_cell_text(mat[r][c]) for r in range(nrows)]
        has_text = any(t != "" for t in col_texts)
        widths = [
            (boxes[r][c][2] - boxes[r][c][0])
            for r in range(nrows)
            if boxes[r][c] is not None
        ]
        max_w = max(widths) if widths else 20.0
        # Drop if completely empty AND either narrow artifact (<= 8pt) or every cell is empty/None
        if not has_text and (max_w <= 8.0 or all(mat[r][c] in (None, "") for r in range(nrows))):
            continue
        keep_cols.append(c)

    if not keep_cols:
        return [], []

    mat = [[row[c] for c in keep_cols] for row in mat]
    boxes = [[row[c] for c in keep_cols] for row in boxes]

    # Drop completely empty rows
    keep_rows = [
        r for r in range(len(mat))
        if any(_clean_cell_text(mat[r][c]) != "" for c in range(len(keep_cols)))
    ]
    mat = [mat[r] for r in keep_rows]
    boxes = [boxes[r] for r in keep_rows]

    nrows = len(mat)
    ncols = len(keep_cols)
    if nrows == 0 or ncols == 0:
        return [], []

    # Build normalized matrix & infer spans from None continuations / identical bboxes
    covered = [[False] * ncols for _ in range(nrows)]
    cells: List[Dict[str, Any]] = []
    clean_mat: List[List[str]] = [[""] * ncols for _ in range(nrows)]

    for r in range(nrows):
        for c in range(ncols):
            if covered[r][c]:
                continue
            txt = _clean_cell_text(mat[r][c])
            box = boxes[r][c]

            # Infer colspan: adjacent right cells are None (explicit merge) or share identical bbox
            colspan = 1
            while c + colspan < ncols and not covered[r][c + colspan]:
                nxt_val = mat[r][c + colspan]
                nxt_box = boxes[r][c + colspan]
                same_box = (
                    box is not None
                    and nxt_box is not None
                    and all(abs(box[i] - nxt_box[i]) <= 1.5 for i in range(4))
                )
                is_none_merge = (nxt_val is None) and (txt != "") and (r < header_rows or nxt_box is None)
                if same_box or is_none_merge:
                    colspan += 1
                else:
                    break

            # Infer rowspan: cells directly below across colspan are None & share identical bbox (or None box)
            rowspan = 1
            while r + rowspan < nrows:
                can_extend = True
                for cc in range(c, c + colspan):
                    if covered[r + rowspan][cc]:
                        can_extend = False
                        break
                    below_val = mat[r + rowspan][cc]
                    below_box = boxes[r + rowspan][cc]
                    same_box = (
                        box is not None
                        and below_box is not None
                        and all(abs(box[i] - below_box[i]) <= 1.5 for i in range(4))
                    )
                    if not (same_box or (below_val is None and below_box is None and txt != "")):
                        can_extend = False
                        break
                if can_extend:
                    rowspan += 1
                else:
                    break

            for rr in range(r, r + rowspan):
                for cc in range(c, c + colspan):
                    covered[rr][cc] = True
                    clean_mat[rr][cc] = txt if (rr == r and cc == c) else ""

            cells.append({
                "row": r,
                "col": c,
                "rowspan": rowspan,
                "colspan": colspan,
                "text": txt,
                "is_header": r < header_rows,
                "bbox": round_bbox(box) if box is not None else None,
            })

    return clean_mat, cells


def _rule_covered_by_existing_box(rule: List[float], eb: List[float], tol: float = 3.0) -> bool:
    """Return True if a horizontal drawing rule lies within (or within ±tol pt of) an existing table bbox."""
    rx0, ry0, rx1, ry1 = rule
    ex0, ey0, ex1, ey1 = eb
    if not (ry0 >= ey0 - tol and ry1 <= ey1 + tol):
        return False
    if rx0 >= ex0 - tol and rx1 <= ex1 + tol:
        return True
    rlen = max(1.0, rx1 - rx0)
    hov = min(rx1, ex1 + tol) - max(rx0, ex0 - tol)
    return (hov / rlen) >= 0.70


def _extract_page_visual_lines(page: Any) -> List[Dict[str, Any]]:
    """Extract lightweight visual lines on a page for rule-group boundary detection."""
    spans: List[Dict[str, Any]] = []
    try:
        raw_dict = page.get_text("dict")
    except Exception:
        return []
    for blk in raw_dict.get("blocks", []):
        if blk.get("type") != 0:
            continue
        for ln in blk.get("lines", []):
            for sp in ln.get("spans", []):
                t = normalize_text(sp.get("text", ""), sp.get("font", "")).strip()
                if t and sp.get("bbox"):
                    spans.append({"text": t, "bbox": [float(v) for v in sp["bbox"]]})
    if not spans:
        return []
    spans.sort(key=lambda s: ((s["bbox"][1] + s["bbox"][3]) / 2.0, s["bbox"][0]))
    groups: List[List[Dict[str, Any]]] = []
    for sp in spans:
        yc = (sp["bbox"][1] + sp["bbox"][3]) / 2.0
        sh = max(5.0, sp["bbox"][3] - sp["bbox"][1])
        placed = False
        for grp in groups:
            gyc = sum((x["bbox"][1] + x["bbox"][3]) / 2.0 for x in grp) / len(grp)
            if abs(yc - gyc) <= sh * 0.55:
                grp.append(sp)
                placed = True
                break
        if not placed:
            groups.append([sp])

    lines: List[Dict[str, Any]] = []
    for grp in groups:
        grp.sort(key=lambda s: s["bbox"][0])
        bbox = bbox_union([s["bbox"] for s in grp])
        parts: List[str] = []
        token_groups = 1
        prev_x1: Optional[float] = None
        for sp in grp:
            if prev_x1 is not None:
                gap = sp["bbox"][0] - prev_x1
                if gap > 12.0:
                    token_groups += 1
                if gap > 1.8 and parts and not parts[-1].endswith(" ") and not sp["text"].startswith(" "):
                    parts.append(" ")
            parts.append(sp["text"])
            prev_x1 = sp["bbox"][2]
        txt = re.sub(r"\s+", " ", "".join(parts)).strip()
        if txt:
            lines.append({
                "text": txt,
                "bbox": bbox,
                "yc": (bbox[1] + bbox[3]) / 2.0,
                "token_groups": token_groups,
            })
    lines.sort(key=lambda l: (l["yc"], l["bbox"][0]))
    return lines


def _should_split_rule_group(
    grp: List[List[float]],
    r0: List[float],
    rj: List[float],
    page_lines: List[Dict[str, Any]],
) -> bool:
    """Decide whether a subsequent horizontal rule starts a new table rather than extending grp."""
    prev_r = grp[-1]
    band_y0 = prev_r[3] + 1.0
    band_y1 = rj[1] - 1.0
    v_dist = rj[1] - prev_r[1]
    x_lo = min(r0[0], rj[0]) - 20.0
    x_hi = max(r0[2], rj[2]) + 20.0
    rule_w = max(80.0, r0[2] - r0[0])

    full_in_grp = [g for g in grp if abs(g[0] - r0[0]) <= 25.0 and abs(g[2] - r0[2]) <= 25.0]
    inter_lines = [
        ln for ln in page_lines
        if band_y0 < ln["yc"] < band_y1
        and (min(ln["bbox"][2], x_hi) - max(ln["bbox"][0], x_lo)) > 15.0
    ]

    # 1. Always split on intervening table/figure caption, section heading, or post-table footnote
    for ln in inter_lines:
        txt = ln["text"]
        if is_likely_table_caption(txt):
            return True
        if FIG_CAPTION_BREAK_RE.match(txt):
            return True
        if len(full_in_grp) >= 2 and TABLE_NOTE_RE.match(txt):
            return True
        if len(full_in_grp) >= 2 and ln["token_groups"] == 1 and SECTION_HEADING_BREAK_RE.match(txt):
            return True

    # 2. Split on intervening continuous non-table prose once a candidate already has >=2 full rules
    if len(full_in_grp) >= 2:
        for ln in inter_lines:
            lw = ln["bbox"][2] - ln["bbox"][0]
            txt = ln["text"]
            word_cnt = len(txt.split())
            cjk_cnt = len(re.findall(r"[\u4e00-\u9fff]", txt))
            if ln["token_groups"] == 1 and lw >= rule_w * 0.48 and (word_cnt >= 7 or cjk_cnt >= 16):
                return True

    # 3. Closed 3-rule booktabs table (toprule + midrule + bottomrule) followed by a blank gap / separator
    if len(full_in_grp) >= 3:
        if not inter_lines and v_dist >= 32.0:
            return True
        if v_dist >= 55.0 and inter_lines:
            top_pad = inter_lines[0]["bbox"][1] - prev_r[3]
            bot_pad = rj[1] - inter_lines[-1]["bbox"][3]
            if top_pad >= 18.0 or bot_pad >= 18.0:
                return True

    return False


def _detect_booktabs_tables_pymupdf(
    page: Any,
    existing_boxes: List[List[float]],
) -> List[Dict[str, Any]]:
    """Reconstruct academic three-line (booktabs) tables that lack vertical ruling lines."""
    pw, ph = float(page.rect.width), float(page.rect.height)
    h_rules: List[List[float]] = []
    try:
        for d in page.get_drawings():
            r = d.get("rect")
            if r is None:
                continue
            rx0, ry0, rx1, ry1 = float(r.x0), float(r.y0), float(r.x1), float(r.y1)
            if (ry1 - ry0) <= 3.5 and (rx1 - rx0) >= 80.0:
                rule = [rx0, ry0, rx1, ry1]
                # Filter out rules already belonging to existing find_tables() boxes BEFORE grouping!
                if existing_boxes and any(_rule_covered_by_existing_box(rule, eb, tol=3.0) for eb in existing_boxes):
                    continue
                h_rules.append(rule)
    except Exception:
        return []

    if len(h_rules) < 2:
        return []

    # Deduplicate near-identical horizontal lines
    h_rules.sort(key=lambda r: (r[1], r[0]))
    dedup_rules: List[List[float]] = []
    for r in h_rules:
        if dedup_rules and abs(r[1] - dedup_rules[-1][1]) <= 2.5 and abs(r[0] - dedup_rules[-1][0]) <= 10.0:
            dedup_rules[-1][0] = min(dedup_rules[-1][0], r[0])
            dedup_rules[-1][2] = max(dedup_rules[-1][2], r[2])
        else:
            dedup_rules.append(list(r))

    page_lines = _extract_page_visual_lines(page)

    # Group horizontal rules with compatible X-ranges into candidate table envelopes,
    # splitting cleanly across captions, footnotes, intervening prose, or closed 3-rule gaps.
    groups: List[List[List[float]]] = []
    used = [False] * len(dedup_rules)
    for i, r0 in enumerate(dedup_rules):
        if used[i]:
            continue
        grp = [r0]
        used[i] = True
        for j in range(i + 1, len(dedup_rules)):
            if used[j]:
                continue
            rj = dedup_rules[j]
            v_dist = rj[1] - grp[-1][1]
            if v_dist > 260.0:
                break
            # Compatible horizontal band (either full-width rule or interior cmidrule within r0's x-span)
            same_span = abs(rj[0] - r0[0]) <= 25.0 and abs(rj[2] - r0[2]) <= 25.0
            is_cmidrule = rj[0] >= r0[0] - 8.0 and rj[2] <= r0[2] + 8.0 and (rj[2] - rj[0]) >= 30.0
            if (same_span or is_cmidrule) and v_dist >= 8.0:
                if _should_split_rule_group(grp, r0, rj, page_lines):
                    break
                grp.append(rj)
                used[j] = True
        # Require at least 2 full-span rules (top and bottom)
        full_rules = [g for g in grp if abs(g[0] - r0[0]) <= 25.0 and abs(g[2] - r0[2]) <= 25.0]
        if len(full_rules) >= 2 and (full_rules[-1][1] - full_rules[0][1]) >= 22.0:
            groups.append(grp)

    results: List[Dict[str, Any]] = []
    for grp in groups:
        full_rules = sorted(
            [g for g in grp if (g[2] - g[0]) >= max(g2[2] - g2[0] for g2 in grp) * 0.78],
            key=lambda g: g[1],
        )
        if len(full_rules) < 2:
            continue
        tx0 = min(g[0] for g in full_rules) - 4.0
        tx1 = max(g[2] for g in full_rules) + 4.0
        ty0 = full_rules[0][1] - 2.0
        ty1 = full_rules[-1][3] + 2.0
        cand_box = [max(0.0, tx0), max(0.0, ty0), min(pw, tx1), min(ph, ty1)]

        # Skip if already extracted by find_tables()
        if any(bbox_overlap_ratio(cand_box, eb) >= 0.45 or bbox_overlap_ratio(eb, cand_box) >= 0.45 for eb in existing_boxes):
            continue

        # Extract spans inside the rule envelope
        clip_rect = import_pymupdf().Rect(*cand_box)
        raw_dict = page.get_text("dict", clip=clip_rect)
        spans: List[Dict[str, Any]] = []
        for blk in raw_dict.get("blocks", []):
            if blk.get("type") != 0:
                continue
            for ln in blk.get("lines", []):
                for sp in ln.get("spans", []):
                    t = normalize_text(sp.get("text", ""), sp.get("font", "")).strip()
                    if t:
                        spans.append({"text": t, "bbox": [float(v) for v in sp["bbox"]]})

        if len(spans) < 4:
            continue

        # Cluster spans into visual rows by Y-center
        spans.sort(key=lambda s: ((s["bbox"][1] + s["bbox"][3]) / 2.0, s["bbox"][0]))
        rows_spans: List[List[Dict[str, Any]]] = []
        for sp in spans:
            yc = (sp["bbox"][1] + sp["bbox"][3]) / 2.0
            sh = max(5.0, sp["bbox"][3] - sp["bbox"][1])
            placed = False
            for rlist in rows_spans:
                ryc = sum((x["bbox"][1] + x["bbox"][3]) / 2.0 for x in rlist) / len(rlist)
                if abs(yc - ryc) <= sh * 0.55:
                    rlist.append(sp)
                    placed = True
                    break
            if not placed:
                rows_spans.append([sp])

        if len(rows_spans) < 2:
            continue

        # Group horizontally adjacent spans on the same row into cell tokens (gap <= 7pt)
        row_tokens: List[List[Dict[str, Any]]] = []
        for rlist in rows_spans:
            rlist.sort(key=lambda s: s["bbox"][0])
            toks: List[Dict[str, Any]] = []
            for sp in rlist:
                if toks:
                    gap = sp["bbox"][0] - toks[-1]["bbox"][2]
                    if gap <= 7.5:
                        sep = " " if (gap > 1.8 and not toks[-1]["text"].endswith(" ") and not sp["text"].startswith(" ")) else ""
                        toks[-1]["text"] += sep + sp["text"]
                        toks[-1]["bbox"] = bbox_union([toks[-1]["bbox"], sp["bbox"]])
                        continue
                toks.append({"text": sp["text"], "bbox": list(sp["bbox"])})
            row_tokens.append(toks)

        # Determine header_rows from midrule Y position (rule between top and bottom rules)
        midrules = [g for g in full_rules[1:-1] if (g[1] - ty0) <= (ty1 - ty0) * 0.55]
        header_rows = 1
        if midrules:
            mid_y = midrules[0][1]
            hdr_cnt = sum(
                1 for rtoks in row_tokens
                if (sum(t["bbox"][1] for t in rtoks) / len(rtoks)) < mid_y
            )
            if hdr_cnt >= 1:
                header_rows = hdr_cnt

        # Infer column X-boundaries from body rows (or all rows if only 2 rows) using 1pt X-projection
        body_toks = [t for rtoks in row_tokens[header_rows:] for t in rtoks]
        if len(body_toks) < 2:
            body_toks = [t for rtoks in row_tokens for t in rtoks]

        x_min = max(0, int(math.floor(cand_box[0])))
        x_max = int(math.ceil(cand_box[2])) + 1
        occ = [0] * (x_max - x_min + 1)
        for t in body_toks:
            a = max(0, int(math.floor(t["bbox"][0])) - x_min)
            b = min(len(occ) - 1, int(math.ceil(t["bbox"][2])) - x_min)
            for k in range(a, b + 1):
                occ[k] += 1

        # Find contiguous occupied column intervals separated by gaps >= 4pt
        col_intervals: List[Tuple[float, float]] = []
        in_col = False
        cs = 0
        gap_run = 0
        for idx_x, val in enumerate(occ):
            if val > 0:
                if not in_col:
                    in_col = True
                    cs = idx_x
                gap_run = 0
            else:
                if in_col:
                    gap_run += 1
                    if gap_run >= 4:
                        col_intervals.append((float(x_min + cs), float(x_min + idx_x - gap_run)))
                        in_col = False
                        gap_run = 0
        if in_col:
            col_intervals.append((float(x_min + cs), float(x_min + len(occ) - 1)))

        if len(col_intervals) < 2:
            continue

        # Define column boundaries as midpoints between intervals
        col_bounds: List[Tuple[float, float]] = []
        for idx_c, (c0, c1) in enumerate(col_intervals):
            left_b = cand_box[0] if idx_c == 0 else (col_intervals[idx_c - 1][1] + c0) / 2.0
            right_b = cand_box[2] if idx_c == len(col_intervals) - 1 else (c1 + col_intervals[idx_c + 1][0]) / 2.0
            col_bounds.append((left_b, right_b))

        ncols = len(col_bounds)
        nrows = len(row_tokens)
        raw_mat: List[List[Optional[str]]] = [[""] * ncols for _ in range(nrows)]
        raw_boxes: List[List[Optional[List[float]]]] = [[None] * ncols for _ in range(nrows)]

        for r_idx, rtoks in enumerate(row_tokens):
            for tok in rtoks:
                # Find all columns this token substantially overlaps (detects multi-column header spans!)
                overlapped = []
                for c_idx, (cb0, cb1) in enumerate(col_bounds):
                    ov = min(tok["bbox"][2], cb1) - max(tok["bbox"][0], cb0)
                    tok_w = max(1.0, tok["bbox"][2] - tok["bbox"][0])
                    col_w = max(1.0, cb1 - cb0)
                    if ov > 0 and (ov >= 0.25 * col_w or ov >= 0.35 * tok_w):
                        overlapped.append(c_idx)
                if not overlapped:
                    tc = (tok["bbox"][0] + tok["bbox"][2]) / 2.0
                    nearest = min(range(ncols), key=lambda ci: abs(tc - (col_bounds[ci][0] + col_bounds[ci][1]) / 2.0))
                    overlapped = [nearest]

                first_c = overlapped[0]
                if raw_mat[r_idx][first_c]:
                    raw_mat[r_idx][first_c] = f"{raw_mat[r_idx][first_c]} {tok['text']}"
                else:
                    raw_mat[r_idx][first_c] = tok["text"]
                raw_boxes[r_idx][first_c] = tok["bbox"]

                # Mark spanned header columns explicitly as None with identical bbox so colspan is inferred
                if r_idx < header_rows and len(overlapped) > 1:
                    for extra_c in overlapped[1:]:
                        raw_mat[r_idx][extra_c] = None
                        raw_boxes[r_idx][extra_c] = tok["bbox"]

        clean_mat, cells = _build_cells_from_matrix(raw_mat, raw_boxes, header_rows)
        if len(clean_mat) >= 2 and len(clean_mat[0]) >= 2:
            results.append({
                "bbox": round_bbox(cand_box),
                "header_rows": header_rows,
                "matrix": clean_mat,
                "cells": cells,
                "extraction_method": "booktabs_rule_projection",
            })

    return results


def _extract_cell_text_from_spans(page: Any, cell_box: List[float]) -> str:
    """Extract cell text directly from PDF spans inside cell_box.

    Avoids PyMuPDF Table.extract()'s char-level y-sorting bug that scrambles
    decimal points and hyphens (e.g. turning '0.96' into '096 .' or 'F1 Score' into 'F1Score').
    """
    pymupdf = import_pymupdf()
    x0, y0, x1, y1 = cell_box
    if (x1 - x0) <= 1.0 or (y1 - y0) <= 1.0:
        return ""
    # Slight vertical padding to include descenders/ascenders while keeping span centers inside cell
    clip = pymupdf.Rect(x0 - 0.5, y0 - 1.5, x1 + 0.5, y1 + 1.5)
    raw_dict = page.get_text("dict", clip=clip)
    spans: List[Dict[str, Any]] = []
    for blk in raw_dict.get("blocks", []):
        if blk.get("type") != 0:
            continue
        for ln in blk.get("lines", []):
            for sp in ln.get("spans", []):
                txt = normalize_text(sp.get("text", ""), sp.get("font", ""))
                if not txt.strip():
                    continue
                sb = [float(v) for v in sp["bbox"]]
                sxc = (sb[0] + sb[2]) / 2.0
                syc = (sb[1] + sb[3]) / 2.0
                if (x0 - 1.5 <= sxc <= x1 + 1.5) and (y0 - 2.0 <= syc <= y1 + 2.0):
                    spans.append({"text": txt, "bbox": sb})
    if not spans:
        return ""

    # Group spans into visual lines within the cell
    spans.sort(key=lambda s: ((s["bbox"][1] + s["bbox"][3]) / 2.0, s["bbox"][0]))
    line_groups: List[List[Dict[str, Any]]] = []
    for sp in spans:
        yc = (sp["bbox"][1] + sp["bbox"][3]) / 2.0
        sh = max(5.0, sp["bbox"][3] - sp["bbox"][1])
        placed = False
        for lg in line_groups:
            lyc = sum((x["bbox"][1] + x["bbox"][3]) / 2.0 for x in lg) / len(lg)
            if abs(yc - lyc) <= sh * 0.55:
                lg.append(sp)
                placed = True
                break
        if not placed:
            line_groups.append([sp])

    line_strs: List[str] = []
    for lg in line_groups:
        lg.sort(key=lambda s: s["bbox"][0])
        parts: List[str] = []
        prev_x1: Optional[float] = None
        for sp in lg:
            t = sp["text"]
            if prev_x1 is not None:
                gap = sp["bbox"][0] - prev_x1
                if gap > 1.8 and parts and not parts[-1].endswith(" ") and not t.startswith(" "):
                    parts.append(" ")
            parts.append(t)
            prev_x1 = sp["bbox"][2]
        s_line = re.sub(r"[ \t]+", " ", "".join(parts)).strip()
        if s_line:
            line_strs.append(s_line)
    return " ".join(line_strs).strip()


def _extract_tables_page_pymupdf(page: Any) -> List[Dict[str, Any]]:
    extracted: List[Dict[str, Any]] = []
    existing_boxes: List[List[float]] = []

    if hasattr(page, "find_tables"):
        try:
            tf = page.find_tables()
            for t in getattr(tf, "tables", []) or []:
                fallback_mat = t.extract() or []
                raw_mat: List[List[Optional[str]]] = []
                cell_boxes: List[List[Optional[List[float]]]] = []
                rows_obj = getattr(t, "rows", []) or []
                for r_idx, row in enumerate(rows_obj):
                    r_boxes: List[Optional[List[float]]] = []
                    r_vals: List[Optional[str]] = []
                    row_cells = getattr(row, "cells", []) or []
                    for c_idx, c in enumerate(row_cells):
                        if c is None:
                            r_boxes.append(None)
                            r_vals.append(None)
                        else:
                            cbox = [float(v) for v in c]
                            r_boxes.append(cbox)
                            span_txt = _extract_cell_text_from_spans(page, cbox)
                            if not span_txt and r_idx < len(fallback_mat) and c_idx < len(fallback_mat[r_idx]):
                                fb = fallback_mat[r_idx][c_idx]
                                span_txt = _clean_cell_text(fb) if fb is not None else ""
                            r_vals.append(span_txt)
                    cell_boxes.append(r_boxes)
                    raw_mat.append(r_vals)
                if not raw_mat:
                    raw_mat = fallback_mat

                header_rows = 1
                hdr = getattr(t, "header", None)
                if hdr is not None and not getattr(hdr, "external", True):
                    # Estimate multi-row header if row 0 contains None merges
                    if raw_mat and len(raw_mat) >= 3 and any(v is None for v in raw_mat[0]):
                        header_rows = 2

                clean_mat, cells = _build_cells_from_matrix(raw_mat, cell_boxes, header_rows)
                if len(clean_mat) >= 2 and len(clean_mat[0]) >= 2:
                    tbox = round_bbox(t.bbox)
                    existing_boxes.append(tbox)
                    extracted.append({
                        "bbox": tbox,
                        "header_rows": header_rows,
                        "matrix": clean_mat,
                        "cells": cells,
                        "extraction_method": "pymupdf_find_tables_span_clipped",
                    })
        except Exception:
            pass

    # Supplement with booktabs three-line academic table detector
    booktabs = _detect_booktabs_tables_pymupdf(page, existing_boxes)
    extracted.extend(booktabs)
    extracted.sort(key=lambda x: (x["bbox"][1], x["bbox"][0]))
    return extracted


def _extract_tables_page_pdfplumber(page: Any) -> List[Dict[str, Any]]:
    extracted: List[Dict[str, Any]] = []
    try:
        tables = page.find_tables() or []
        for t in tables:
            raw_mat = t.extract() or []
            clean_mat, cells = _build_cells_from_matrix(raw_mat, None, header_rows=1)
            if len(clean_mat) >= 2 and len(clean_mat[0]) >= 2:
                extracted.append({
                    "bbox": round_bbox(t.bbox),
                    "header_rows": 1,
                    "matrix": clean_mat,
                    "cells": cells,
                    "extraction_method": "pdfplumber_find_tables",
                })
    except Exception:
        pass
    return extracted


def _associate_captions_and_footnotes(
    page_tables: List[Dict[str, Any]],
    page_blocks: List[Dict[str, Any]],
    page_images: List[Dict[str, Any]],
    page_no: int,
    printed_label: Optional[str],
    pdf_page_obj: Any,
    crops_dir: Optional[Path],
    render_crops: bool,
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Match captions & footnotes to extracted tables, flag image-only tables, and detect missing table segments."""
    caption_blocks = [
        b for b in page_blocks
        if b.get("bbox") and is_likely_table_caption(b.get("text", ""), b)
    ]
    used_caption_ids = set()
    missing_segments: List[Dict[str, Any]] = []

    for idx, tbl in enumerate(page_tables, start=1):
        tbox = tbl["bbox"]
        best_cap = None
        best_dist = 1e9
        for cb in caption_blocks:
            if cb["block_id"] in used_caption_ids:
                continue
            cbox = cb["bbox"]
            # Prefer caption directly above table (within 75pt), else below within 55pt
            if cbox[3] <= tbox[1] + 8.0 and (tbox[1] - cbox[3]) <= 75.0:
                dist = abs(tbox[1] - cbox[3])
            elif cbox[1] >= tbox[3] - 8.0 and (cbox[1] - tbox[3]) <= 55.0:
                dist = abs(cbox[1] - tbox[3]) + 20.0
            else:
                continue
            # Check horizontal alignment overlap
            h_ov = min(cbox[2], tbox[2]) - max(cbox[0], tbox[0])
            if h_ov < -40.0:
                continue
            if dist < best_dist:
                best_dist = dist
                best_cap = cb

        table_number = None
        is_continued = False
        caption_text = None
        caption_block_id = None
        caption_bbox = None
        if best_cap:
            used_caption_ids.add(best_cap["block_id"])
            caption_text = best_cap["text"]
            caption_block_id = best_cap["block_id"]
            caption_bbox = best_cap["bbox"]
            m = TABLE_CAPTION_RE.match(caption_text)
            if m:
                table_number = m.group(1)
            is_continued = bool(CONTINUED_RE.search(caption_text))

        # Find table footnotes directly below bottom edge (within 40pt)
        notes = []
        for b in page_blocks:
            if not b.get("bbox") or b["block_id"] == caption_block_id:
                continue
            bb = b["bbox"]
            if tbox[3] - 3.0 <= bb[1] <= tbox[3] + 42.0:
                if min(bb[2], tbox[2]) - max(bb[0], tbox[0]) > 20.0:
                    if TABLE_NOTE_RE.match(b["text"]) or b["font_stats"]["avg_size"] <= 9.0:
                        if not is_likely_table_caption(b["text"], b):
                            notes.append({
                                "block_id": b["block_id"],
                                "bbox": bb,
                                "text": b["text"],
                            })

        nrows = len(tbl["matrix"])
        ncols = len(tbl["matrix"][0]) if nrows else 0
        tbl["table_id"] = f"p{page_no}_t{idx}"
        tbl["page_pdf_index"] = page_no
        tbl["printed_page_label"] = printed_label
        tbl["table_number"] = table_number
        tbl["is_continued_caption"] = is_continued
        tbl["caption"] = caption_text
        tbl["caption_block_id"] = caption_block_id
        tbl["caption_bbox"] = caption_bbox
        tbl["footnotes"] = notes
        tbl["row_count"] = nrows
        tbl["col_count"] = ncols
        tbl["markdown"] = _render_markdown_table(tbl["matrix"], tbl["header_rows"])
        tbl["html"] = _render_html_table(tbl["cells"], nrows, ncols, tbl["header_rows"])
        tbl["extraction_mode"] = "vector_text"
        tbl["requires_visual_or_ocr_verification"] = False
        tbl["crop_path"] = None

    # Check unmatched Table captions -> potential image-only / raster tables OR missing table segments!
    extra_idx = len(page_tables)
    for cb in caption_blocks:
        if cb["block_id"] in used_caption_ids:
            continue
        cbox = cb["bbox"]
        # Look for nearby large raster image below or above caption
        matched_img = None
        for img in page_images:
            ib = img["bbox"]
            if bbox_area(ib) < 4000.0:
                continue
            v_below = 0 <= (ib[1] - cbox[3]) <= 90.0
            v_above = 0 <= (cbox[1] - ib[3]) <= 90.0
            if v_below or v_above:
                matched_img = img
                break

        m = TABLE_CAPTION_RE.match(cb["text"])
        tbl_num = m.group(1) if m else None
        if matched_img is not None:
            used_caption_ids.add(cb["block_id"])
            extra_idx += 1
            crop_file = None
            if render_crops and crops_dir and pdf_page_obj is not None:
                try:
                    crops_dir.mkdir(parents=True, exist_ok=True)
                    pymupdf = import_pymupdf()
                    clip = pymupdf.Rect(*bbox_union([cbox, matched_img["bbox"]]))
                    pix = pdf_page_obj.get_pixmap(dpi=300, clip=clip)
                    out_png = crops_dir / f"table_p{page_no}_t{extra_idx}_image_only.png"
                    pix.save(str(out_png))
                    crop_file = str(out_png)
                except Exception:
                    crop_file = None

            page_tables.append({
                "table_id": f"p{page_no}_t{extra_idx}",
                "page_pdf_index": page_no,
                "printed_page_label": printed_label,
                "table_number": tbl_num,
                "is_continued_caption": bool(CONTINUED_RE.search(cb["text"])),
                "caption": cb["text"],
                "caption_block_id": cb["block_id"],
                "caption_bbox": cbox,
                "bbox": matched_img["bbox"],
                "footnotes": [],
                "header_rows": 0,
                "row_count": 0,
                "col_count": 0,
                "matrix": [],
                "cells": [],
                "markdown": "",
                "html": "",
                "extraction_method": "raster_image_detected",
                "extraction_mode": "image_only",
                "requires_visual_or_ocr_verification": True,
                "crop_path": crop_file,
            })
        else:
            missing_segments.append({
                "caption_block_id": cb["block_id"],
                "table_number": tbl_num,
                "page_pdf_index": page_no,
                "printed_page_label": printed_label,
                "bbox": cbox,
                "caption": cb["text"],
                "reason": "missing_table_segment",
                "detail": (
                    f"Captioned table '{cb['text'][:140]}' on page {page_no} has no extracted "
                    f"vector, booktabs, or image-only table segment."
                ),
            })

    return page_tables, missing_segments


def _stitch_continued_tables(
    tables: List[Dict[str, Any]],
    page_heights: Dict[int, float],
) -> List[Dict[str, Any]]:
    """Detect and stitch tables continued across consecutive pages."""
    if len(tables) < 2:
        return []

    stitched: List[Dict[str, Any]] = []
    consumed = set()

    for i, base in enumerate(tables):
        if base["table_id"] in consumed or base["extraction_mode"] != "vector_text":
            continue
        chain = [base]
        cur = base
        for j in range(i + 1, len(tables)):
            nxt = tables[j]
            if nxt["table_id"] in consumed or nxt["extraction_mode"] != "vector_text":
                continue
            if nxt["page_pdf_index"] != cur["page_pdf_index"] + 1:
                continue

            same_num_cont = (
                cur.get("table_number") is not None
                and nxt.get("table_number") == cur.get("table_number")
                and nxt.get("is_continued_caption")
            )
            ph_cur = page_heights.get(cur["page_pdf_index"], 842.0)
            ph_nxt = page_heights.get(nxt["page_pdf_index"], 842.0)
            # Heuristic continuation without caption: cur near bottom, nxt near top, same col_count, no new table number
            geom_cont = (
                nxt.get("table_number") is None
                and cur["col_count"] == nxt["col_count"]
                and cur["bbox"][3] >= ph_cur * 0.50
                and nxt["bbox"][1] <= ph_nxt * 0.35
                and abs(cur["bbox"][0] - nxt["bbox"][0]) <= 35.0
                and abs(cur["bbox"][2] - nxt["bbox"][2]) <= 35.0
            )
            if same_num_cont or geom_cont:
                chain.append(nxt)
                cur = nxt

        if len(chain) > 1:
            for seg in chain:
                consumed.add(seg["table_id"])
            combined_matrix = [list(r) for r in chain[0]["matrix"]]
            header_rows = chain[0]["header_rows"]
            base_hdr_sig = [
                [c.strip().lower() for c in combined_matrix[r]]
                for r in range(min(header_rows, len(combined_matrix)))
            ]
            for seg in chain[1:]:
                seg_mat = seg["matrix"]
                skip = 0
                if seg_mat and len(seg_mat) >= len(base_hdr_sig):
                    seg_hdr_sig = [
                        [c.strip().lower() for c in seg_mat[r]]
                        for r in range(len(base_hdr_sig))
                    ]
                    if seg_hdr_sig == base_hdr_sig:
                        skip = len(base_hdr_sig)
                # Normalize column count if slightly different
                target_cols = len(combined_matrix[0]) if combined_matrix else seg["col_count"]
                for row in seg_mat[skip:]:
                    padded = list(row[:target_cols]) + [""] * max(0, target_cols - len(row))
                    combined_matrix.append(padded)

            clean_mat, cells = _build_cells_from_matrix(
                [[c for c in r] for r in combined_matrix],
                None,
                header_rows=header_rows,
            )
            stitched.append({
                "stitched_table_id": f"stitched_{chain[0]['table_id']}_to_{chain[-1]['table_id']}",
                "table_number": chain[0].get("table_number"),
                "caption": chain[0].get("caption"),
                "page_span": [chain[0]["page_pdf_index"], chain[-1]["page_pdf_index"]],
                "segment_ids": [s["table_id"] for s in chain],
                "segment_anchors": [
                    {"table_id": s["table_id"], "page_pdf_index": s["page_pdf_index"], "bbox": s["bbox"]}
                    for s in chain
                ],
                "header_rows": header_rows,
                "row_count": len(clean_mat),
                "col_count": len(clean_mat[0]) if clean_mat else 0,
                "matrix": clean_mat,
                "cells": cells,
                "markdown": _render_markdown_table(clean_mat, header_rows),
                "html": _render_html_table(cells, len(clean_mat), len(clean_mat[0]) if clean_mat else 0, header_rows),
                "footnotes": [fn for s in chain for fn in s.get("footnotes", [])],
            })

    return stitched


def run_table_extraction(
    pdf_path: Path,
    layout_path: Optional[Path],
    out_path: Path,
    crops_dir: Optional[Path] = None,
    page_spec: Optional[str] = None,
    render_crops: bool = True,
) -> Dict[str, Any]:
    ts = utc_now_iso()
    backends = detect_backends()

    layout_data: Dict[str, Any] = read_json(layout_path) if layout_path and layout_path.is_file() else {}
    blocks_by_page: Dict[int, List[Dict[str, Any]]] = {}
    for b in layout_data.get("blocks", []):
        blocks_by_page.setdefault(b["page_pdf_index"], []).append(b)
    page_meta: Dict[int, Dict[str, Any]] = {
        p["page_pdf_index"]: p for p in layout_data.get("pages", [])
    }

    pymupdf = import_pymupdf()
    pdfplumber = import_optional("pdfplumber")

    all_tables: List[Dict[str, Any]] = []
    all_missing_segments: List[Dict[str, Any]] = []
    page_heights: Dict[int, float] = {}
    backend_used = "none"
    error_msg: Optional[str] = None

    if pymupdf is not None:
        backend_used = "pymupdf"
        try:
            doc = pymupdf.open(str(pdf_path))
            if doc.needs_pass and not doc.authenticate(""):
                doc.close()
                raise RuntimeError("PDF is password-protected.")
            try:
                selected = parse_page_spec(page_spec, len(doc))
                for pno in selected:
                    page = doc[pno - 1]
                    page_heights[pno] = float(page.rect.height)
                    raw_tables = _extract_tables_page_pymupdf(page)
                    p_meta = page_meta.get(pno, {})
                    page_tables, page_missing = _associate_captions_and_footnotes(
                        page_tables=raw_tables,
                        page_blocks=blocks_by_page.get(pno, []),
                        page_images=p_meta.get("images", []),
                        page_no=pno,
                        printed_label=p_meta.get("printed_page_label"),
                        pdf_page_obj=page,
                        crops_dir=crops_dir,
                        render_crops=render_crops,
                    )
                    all_tables.extend(page_tables)
                    all_missing_segments.extend(page_missing)
            finally:
                doc.close()
        except Exception as exc:
            error_msg = str(exc)
    elif pdfplumber is not None:
        backend_used = "pdfplumber"
        try:
            with pdfplumber.open(str(pdf_path)) as pdf:
                selected = parse_page_spec(page_spec, len(pdf.pages))
                for pno in selected:
                    page = pdf.pages[pno - 1]
                    page_heights[pno] = float(page.height)
                    raw_tables = _extract_tables_page_pdfplumber(page)
                    p_meta = page_meta.get(pno, {})
                    page_tables, page_missing = _associate_captions_and_footnotes(
                        page_tables=raw_tables,
                        page_blocks=blocks_by_page.get(pno, []),
                        page_images=p_meta.get("images", []),
                        page_no=pno,
                        printed_label=p_meta.get("printed_page_label"),
                        pdf_page_obj=None,
                        crops_dir=crops_dir,
                        render_crops=False,
                    )
                    all_tables.extend(page_tables)
                    all_missing_segments.extend(page_missing)
        except Exception as exc:
            error_msg = str(exc)
    else:
        error_msg = "No table-capable PDF backend (pymupdf or pdfplumber) available."

    stitched = _stitch_continued_tables(all_tables, page_heights)

    result = {
        "schema_version": "1.0.0",
        "created_at": ts,
        "pdf_path": str(pdf_path.resolve()) if pdf_path.exists() else str(pdf_path),
        "backend_used": backend_used,
        "error": error_msg,
        "table_count": len(all_tables),
        "stitched_table_count": len(stitched),
        "image_only_table_count": sum(1 for t in all_tables if t.get("extraction_mode") == "image_only"),
        "missing_table_segment_count": len(all_missing_segments),
        "tables": all_tables,
        "stitched_tables": stitched,
        "missing_table_segments": all_missing_segments,
    }
    write_json_atomic(out_path, result)
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description="Extract complex and continued tables from PDF.")
    parser.add_argument("--pdf", required=True, help="Path to PDF file")
    parser.add_argument("--layout", default=None, help="Optional layout_blocks.json path for caption/footnote association")
    parser.add_argument("--out", required=True, help="Output tables.json path")
    parser.add_argument("--crops-dir", default=None, help="Directory for raster table PNG crops")
    parser.add_argument("--pages", default=None, help="Optional 1-based page specification")
    parser.add_argument("--no-crops", action="store_true", help="Disable PNG crop rendering for image-only tables")
    args = parser.parse_args()

    res = run_table_extraction(
        pdf_path=Path(args.pdf),
        layout_path=Path(args.layout) if args.layout else None,
        out_path=Path(args.out),
        crops_dir=Path(args.crops_dir) if args.crops_dir else None,
        page_spec=args.pages,
        render_crops=not args.no_crops,
    )
    print(
        f"[tables] backend={res['backend_used']} tables={res['table_count']} "
        f"stitched={res['stitched_table_count']} image_only={res['image_only_table_count']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
