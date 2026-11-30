#!/usr/bin/env python3
"""Analyze manuscript structure, extract existing citations & bibliography, identify claim gaps, and scaffold citation_plan.json."""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse
import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

from common import (
    STOPWORDS_EN,
    author_overlap_score,
    extract_pdf_text,
    extract_year,
    has_cjk,
    normalize_doi,
    normalize_title,
    normalize_whitespace,
    read_json,
    read_text,
    surname_to_latin_key,
    title_similarity,
    title_tokens,
    utc_now_iso,
    write_json_atomic,
)
from parse_and_dedup_library import parse_formatted_reference_line, process_libraries

UNICODE_SUP_TRANS = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹⁻", "0123456789-")

REF_HEADING_RE = re.compile(
    r"^(?:#{1,4}\s*|\\section\*?\{)?\s*(?:References|Bibliography|Works\s+Cited|Literature\s+Cited|参考文献|主要参考文献)\s*\}?\s*$",
    re.I,
)
APPENDIX_HEADING_RE = re.compile(
    r"^(?:#{1,4}\s*|\\section\*?\{|\\appendix)?\s*(?:Appendix|Appendices|Supplementary|附录)\b",
    re.I,
)
CAPTION_RE = re.compile(
    r"^(?:\*\*)?(?:Fig(?:ure)?\.?|Table|Tab\.?|Scheme|Algorithm|图|表)\s*[S]?\d+[A-Za-z]?[\s.:：—\-]",
    re.I,
)

# Citation extraction regexes
LATEX_CITE_RE = re.compile(
    r"(\\(?:cite|citep|citet|citealp|citealt|citeauthor|citeyear|autocite|textcite|supercite|parencite)\*?(?:\[[^\]]*\]){0,2}\{([^}]+)\})"
)
SUP_HTML_RE = re.compile(r"<sup>\s*\[?(\d+(?:\s*[-–—]\s*\d+)?(?:\s*[,，]\s*\d+(?:\s*[-–—]\s*\d+)?)*)\]?\s*</sup>", re.I)
SUP_CARET_RE = re.compile(r"(?<!\[)\^(?:\{(\d+(?:\s*[-–—]\s*\d+)?(?:\s*[,，]\s*\d+(?:\s*[-–—]\s*\d+)?)*)\}|\[(\d+(?:\s*[-–—]\s*\d+)?(?:\s*[,，]\s*\d+(?:\s*[-–—]\s*\d+)?)*)\]|(\d+(?:[-–—]\d+)?(?:,\d+(?:[-–—]\d+)?)*))")
SUP_UNICODE_RE = re.compile(r"([¹²³⁴⁵⁶⁷⁸⁹⁰]+(?:[⁻,][¹²³⁴⁵⁶⁷⁸⁹⁰]+)*)")
FOOTNOTE_RE = re.compile(r"\[\^([A-Za-z0-9_\-]+)\](?!:)")
IEEE_RANGE_RE = re.compile(r"\[(\d+)\]\s*[-–—]\s*\[(\d+)\]")
BRACKET_NUM_RE = re.compile(r"(?<!\^)\[(\d+(?:\s*[-–—]\s*\d+)?(?:\s*[,，;]\s*\d+(?:\s*[-–—]\s*\d+)?)*)\](?!\s*[\(:])")
PAREN_AY_RE = re.compile(r"([\(（])([^()（）]{3,180}?(?:19|20)\d{2}[a-z]?[^()（）]{0,40})([\)）])")
NARRATIVE_AY_EN_RE = re.compile(
    r"\b([A-Z][A-Za-z\-']+(?:\s+(?:and|&)\s+[A-Z][A-Za-z\-']+|\s+et\s+al\.?))\s*\(((?:19|20)\d{2}[a-z]?)\)"
)
NARRATIVE_AY_ZH_RE = re.compile(
    r"([\u4e00-\u9fff]{2,4}(?:等)?)\s*[（(]((?:19|20)\d{2}[a-z]?)[）)]"
)

CLAIM_CUE_PATTERNS: Tuple[re.Pattern[str], ...] = (
    re.compile(r"\b(?:previous\s+stud|prior\s+work|earlier\s+work|has\s+been\s+shown|have\s+shown|reported\s+that|demonstrated\s+that|well[- ]established|widely\s+used|standard\s+method|benchmark|according\s+to|state[- ]of[- ]the[- ]art|outperforms|estimated\s+that|known\s+to)\b", re.I),
    re.compile(r"(?:研究表明|已有研究|先前研究|前期研究|文献指出|研究显示|普遍认为|广泛采用|经典方法|据报道|标准方法|通常采用|对比基准|现有方法)"),
    re.compile(r"\b\d+(?:\.\d+)?\s*%"),
)

OWN_WORK_PATTERNS: Tuple[re.Pattern[str], ...] = (
    re.compile(r"\b(?:in\s+this\s+(?:study|paper|work)|we\s+(?:propose|present|develop|evaluate|observe|find|found|show|implemented|constructed)|our\s+(?:results|method|model|approach|experiments|findings|framework)|figure\s+\d+\s+shows|table\s+\d+\s+(?:shows|summarizes|lists))\b", re.I),
    re.compile(r"(?:本研究|本文提出|本文采用|本文构建|我们的结果|实验结果表明|如图\s*\d+\s*所示|如表\s*\d+\s*所示|表\s*\d+\s*列出)"),
)


def expand_numeric_spec(spec: str) -> List[int]:
    """Expand '1, 3-5, 8' into [1, 3, 4, 5, 8]."""
    nums: List[int] = []
    cleaned = spec.translate(UNICODE_SUP_TRANS)
    for part in re.split(r"[,，;]+", cleaned):
        part = part.strip()
        if not part:
            continue
        m_range = re.match(r"^(\d+)\s*[-–—]\s*(\d+)$", part)
        if m_range:
            a, b = int(m_range.group(1)), int(m_range.group(2))
            if a <= b and (b - a) <= 50:
                nums.extend(range(a, b + 1))
            else:
                nums.extend([a, b])
        elif part.isdigit():
            nums.append(int(part))
    return nums


def parse_author_year_clause(clause: str) -> Optional[Dict[str, Any]]:
    s = clause.strip()
    m = re.match(r"^(.+?)[,，\s]+((?:19|20)\d{2})([a-z])?$", s)
    if not m:
        return None
    author_part = m.group(1).strip(" ,;，；")
    year = int(m.group(2))
    suffix = m.group(3) or ""
    # Guard against non-citation parentheticals like "(version 2023)" or "(since 2020)"
    bad_prefixes = {"in", "since", "from", "until", "by", "year", "version", "after", "before", "circa", "e.g.", "i.e.", "see", "vol", "no", "p", "pp", "fig", "table", "自", "于", "截至", "约"}
    first_tok = re.split(r"[\s,&]+", author_part.lower())[0].strip(".")
    if first_tok in bad_prefixes or len(author_part) < 2 or re.match(r"^\d+$", author_part):
        return None
    # Strip leading "e.g.," or "see "
    author_clean = re.sub(r"^(?:e\.g\.,?\s*|see\s+|cf\.?\s*|如\s*)", "", author_part, flags=re.I).strip()
    if not author_clean:
        return None
    # Extract first surname
    first_author = re.split(r"\s+et\s+al\.?(?:\s|$)|\s+(?:and|&)\s+|等|和|、|,", author_clean, flags=re.I)[0].strip()
    return {
        "raw_clause": s,
        "author_display": author_clean,
        "first_author": first_author,
        "year": year,
        "year_suffix": suffix,
    }


def extract_citations_from_text(text: str, is_latex: bool = False) -> List[Dict[str, Any]]:
    """Extract all in-text citations from a single block/paragraph with exact character spans."""
    found: List[Dict[str, Any]] = []
    occupied: List[Tuple[int, int]] = []

    def overlaps(s: int, e: int) -> bool:
        return any(not (e <= os_ or s >= oe_) for os_, oe_ in occupied)

    def add_hit(s: int, e: int, raw: str, style: str, targets: List[Any], extra: Optional[Dict[str, Any]] = None) -> None:
        if overlaps(s, e):
            return
        occupied.append((s, e))
        item = {
            "start": s,
            "end": e,
            "raw": raw,
            "notation": style,
            "targets": targets,
        }
        if extra:
            item.update(extra)
        found.append(item)

    # 1. LaTeX \cite{...}
    for m in LATEX_CITE_RE.finditer(text):
        keys = [k.strip() for k in m.group(2).split(",") if k.strip()]
        add_hit(m.start(), m.end(), m.group(0), "latex_cite", keys)

    # 2. Footnotes [^id]
    for m in FOOTNOTE_RE.finditer(text):
        add_hit(m.start(), m.end(), m.group(0), "footnote", [m.group(1)])

    # 3. HTML superscript <sup>1</sup>
    for m in SUP_HTML_RE.finditer(text):
        nums = expand_numeric_spec(m.group(1))
        if nums:
            add_hit(m.start(), m.end(), m.group(0), "superscript_numeric", nums, {"spec": m.group(1)})

    # 4. Caret superscript ^1, ^[1-3], ^{1,2}
    if not is_latex:
        for m in SUP_CARET_RE.finditer(text):
            spec = m.group(1) or m.group(2) or m.group(3) or ""
            nums = expand_numeric_spec(spec)
            if nums:
                add_hit(m.start(), m.end(), m.group(0), "superscript_numeric", nums, {"spec": spec})

    # 5. Unicode superscripts ¹⁻³
    for m in SUP_UNICODE_RE.finditer(text):
        nums = expand_numeric_spec(m.group(1))
        if nums:
            add_hit(m.start(), m.end(), m.group(0), "superscript_numeric", nums, {"spec": m.group(1)})

    # 5b. IEEE range syntax [1]-[3] or [1]–[3]
    for m in IEEE_RANGE_RE.finditer(text):
        a, b = int(m.group(1)), int(m.group(2))
        nums = list(range(a, b + 1)) if a <= b and (b - a) <= 50 else [a, b]
        add_hit(m.start(), m.end(), m.group(0), "bracket_numeric", nums, {"spec": f"{a}-{b}"})

    # 6. Bracket numeric [1], [1, 2], [1-3]
    for m in BRACKET_NUM_RE.finditer(text):
        # Skip if immediately inside a LaTeX \cite[...] option
        if is_latex and m.start() > 0 and text[max(0, m.start() - 12) : m.start()].endswith("cite"):
            continue
        nums = expand_numeric_spec(m.group(1))
        if nums:
            add_hit(m.start(), m.end(), m.group(0), "bracket_numeric", nums, {"spec": m.group(1)})

    # 7. Parenthetical Author-Year (Smith et al., 2020; Zhang, 2023)
    for m in PAREN_AY_RE.finditer(text):
        inner = m.group(2)
        clauses = [c.strip() for c in re.split(r"[;；]+", inner) if c.strip()]
        parsed_clauses = []
        for cl in clauses:
            pcl = parse_author_year_clause(cl)
            if pcl:
                parsed_clauses.append(pcl)
        if parsed_clauses and len(parsed_clauses) == len(clauses):
            add_hit(m.start(), m.end(), m.group(0), "author_year", parsed_clauses, {"form": "parenthetical"})

    # 8. Narrative Author-Year: Smith et al. (2020) or 张伟等（2023）
    for pat in (NARRATIVE_AY_EN_RE, NARRATIVE_AY_ZH_RE):
        for m in pat.finditer(text):
            pcl = parse_author_year_clause(f"{m.group(1)}, {m.group(2)}")
            if pcl:
                add_hit(m.start(), m.end(), m.group(0), "author_year", [pcl], {"form": "narrative"})

    found.sort(key=lambda x: x["start"])
    return found


def split_sentences_with_spans(text: str) -> List[Dict[str, Any]]:
    """Split a paragraph into sentences while respecting academic abbreviations & Chinese punctuation."""
    if not text.strip():
        return []
    # Protect common abbreviations
    protected = text
    abbrevs = ("et al.", "Fig.", "Figs.", "Tab.", "Eq.", "Eqs.", "Dr.", "Prof.", "e.g.", "i.e.", "vs.", "No.", "Vol.", "pp.", "ref.", "Ref.")
    spans: List[Dict[str, Any]] = []
    n = len(text)
    start = 0
    i = 0

    while i < n:
        ch = text[i]
        is_boundary = False
        if ch in "。！？":
            is_boundary = True
        elif ch in ".!?":
            # Check decimal number like 0.05
            if ch == "." and i > 0 and i + 1 < n and text[i - 1].isdigit() and text[i + 1].isdigit():
                is_boundary = False
            elif i + 1 == n or text[i + 1].isspace() or text[i + 1] in '"\')]】”’':
                # Check abbreviations
                prefix = text[max(0, i - 10) : i + 1]
                if not any(prefix.endswith(ab) for ab in abbrevs):
                    is_boundary = True
        if is_boundary:
            end = i + 1
            # Consume trailing closing quotes/brackets or inline citation right after period? Keep standard end.
            while end < n and text[end] in '”’"\'':
                end += 1
            seg = text[start:end].strip()
            if seg:
                # Recompute exact start/end in original text
                real_start = text.find(seg, start)
                spans.append({"start": real_start, "end": real_start + len(seg), "text": seg})
            start = end
            while start < n and text[start].isspace():
                start += 1
            i = start
            continue
        i += 1

    if start < n:
        rem = text[start:].strip()
        if rem:
            real_start = text.find(rem, start)
            spans.append({"start": real_start, "end": real_start + len(rem), "text": rem})
    return spans


def load_manuscript_blocks(path: Path) -> Dict[str, Any]:
    """Load manuscript into structured blocks across .md, .txt, .tex, .docx, and .pdf."""
    ext = path.suffix.lower()
    blocks: List[Dict[str, Any]] = []
    existing_refs_raw: List[Dict[str, Any]] = []
    footnotes: Dict[str, str] = {}
    is_latex = ext == ".tex"
    editable_conversion_needed = False
    raw_lines: List[str] = []

    if ext in (".md", ".markdown", ".txt", ".tex"):
        content = read_text(path)
        raw_lines = content.splitlines()
        in_refs = False
        in_appendix = False
        in_code = False
        in_thebibliography = False
        buf: List[str] = []
        buf_start_line = 1

        def flush_para(end_line: int) -> None:
            nonlocal buf
            if not buf:
                return
            joined = "\n".join(buf)
            first = buf[0].strip()
            btype = "caption" if CAPTION_RE.match(first) or (is_latex and "\\caption{" in joined) else "paragraph"
            blocks.append({
                "block_id": f"B{len(blocks) + 1:03d}",
                "type": btype,
                "section_zone": "appendix" if in_appendix else "body",
                "line_start": buf_start_line,
                "line_end": end_line,
                "text": joined,
            })
            buf = []

        for lineno, line in enumerate(raw_lines, 1):
            stripped = line.strip()
            if stripped.startswith("```"):
                flush_para(lineno - 1)
                in_code = not in_code
                blocks.append({
                    "block_id": f"B{len(blocks) + 1:03d}",
                    "type": "code_fence",
                    "section_zone": "appendix" if in_appendix else "body",
                    "line_start": lineno,
                    "line_end": lineno,
                    "text": line,
                })
                continue
            if in_code:
                blocks.append({
                    "block_id": f"B{len(blocks) + 1:03d}",
                    "type": "code_line",
                    "section_zone": "appendix" if in_appendix else "body",
                    "line_start": lineno,
                    "line_end": lineno,
                    "text": line,
                })
                continue

            # LaTeX thebibliography environment
            if is_latex and re.search(r"\\begin\{thebibliography\}", stripped):
                flush_para(lineno - 1)
                in_refs = True
                in_thebibliography = True
                blocks.append({
                    "block_id": f"B{len(blocks) + 1:03d}",
                    "type": "references_heading",
                    "section_zone": "references",
                    "line_start": lineno,
                    "line_end": lineno,
                    "text": line,
                })
                continue
            if is_latex and in_thebibliography and re.search(r"\\end\{thebibliography\}", stripped):
                in_thebibliography = False
                in_refs = False
                continue

            # Footnote definitions [^1]: ...
            m_fn = re.match(r"^\[\^([A-Za-z0-9_\-]+)\]:\s*(.+)$", stripped)
            if m_fn:
                flush_para(lineno - 1)
                footnotes[m_fn.group(1)] = m_fn.group(2).strip()
                blocks.append({
                    "block_id": f"B{len(blocks) + 1:03d}",
                    "type": "footnote_def",
                    "section_zone": "footnotes",
                    "line_start": lineno,
                    "line_end": lineno,
                    "text": line,
                    "footnote_id": m_fn.group(1),
                })
                continue

            # Detect References heading
            if REF_HEADING_RE.match(stripped):
                flush_para(lineno - 1)
                in_refs = True
                blocks.append({
                    "block_id": f"B{len(blocks) + 1:03d}",
                    "type": "references_heading",
                    "section_zone": "references",
                    "line_start": lineno,
                    "line_end": lineno,
                    "text": line,
                })
                continue

            # Detect Appendix heading (ends References section if appendix follows refs)
            if APPENDIX_HEADING_RE.match(stripped) and (stripped.startswith("#") or stripped.startswith("\\")):
                flush_para(lineno - 1)
                in_refs = False
                in_appendix = True
                blocks.append({
                    "block_id": f"B{len(blocks) + 1:03d}",
                    "type": "heading",
                    "section_zone": "appendix",
                    "line_start": lineno,
                    "line_end": lineno,
                    "text": line,
                })
                continue

            if in_refs:
                if not stripped:
                    continue
                if stripped.startswith("#") or (is_latex and stripped.startswith("\\section")):
                    in_refs = False
                    blocks.append({
                        "block_id": f"B{len(blocks) + 1:03d}",
                        "type": "heading",
                        "section_zone": "appendix" if in_appendix else "body",
                        "line_start": lineno,
                        "line_end": lineno,
                        "text": line,
                    })
                    continue
                if is_latex and stripped.startswith("\\bibitem"):
                    m_bi = re.match(r"\\bibitem(?:\[[^\]]*\])?\{([^}]+)\}\s*(.*)", stripped)
                    bkey = m_bi.group(1) if m_bi else f"bibitem_{len(existing_refs_raw) + 1}"
                    btext = m_bi.group(2) if m_bi else stripped
                    existing_refs_raw.append({
                        "line_no": lineno,
                        "raw_line": stripped,
                        "key": bkey,
                        "parsed": parse_formatted_reference_line(btext, path.name, lineno),
                    })
                elif (
                    existing_refs_raw
                    and not re.match(r"^(?:\[\d+\]|\d+\.|\(\d+\)|\\bibitem)", stripped)
                    and (
                        re.match(r"^(?:\[\d+\]|\d+\.|\(\d+\)|\\bibitem)", existing_refs_raw[-1]["raw_line"])
                        or re.match(r"^(?:https?://|doi\s*[:：]|arxiv:)", stripped, re.I)
                    )
                ):
                    # Wrapped continuation line of previous reference entry
                    prev = existing_refs_raw[-1]
                    prev["raw_line"] = prev["raw_line"] + " " + stripped
                    btext = re.sub(r"^\\bibitem(?:\[[^\]]*\])?\{[^}]+\}\s*", "", prev["raw_line"]) if is_latex else prev["raw_line"]
                    prev["parsed"] = parse_formatted_reference_line(btext, path.name, prev["line_no"])
                else:
                    existing_refs_raw.append({
                        "line_no": lineno,
                        "raw_line": stripped,
                        "key": "",
                        "parsed": parse_formatted_reference_line(stripped, path.name, lineno),
                    })
                continue

            # Headings outside References
            if stripped.startswith("#") or (is_latex and re.match(r"^\\(?:sub)*section\*?\{", stripped)):
                flush_para(lineno - 1)
                blocks.append({
                    "block_id": f"B{len(blocks) + 1:03d}",
                    "type": "heading",
                    "section_zone": "appendix" if in_appendix else "body",
                    "line_start": lineno,
                    "line_end": lineno,
                    "text": line,
                })
                continue

            if not stripped:
                flush_para(lineno - 1)
                continue

            if not buf:
                buf_start_line = lineno
            buf.append(line)

        flush_para(len(raw_lines))

    elif ext == ".docx":
        try:
            import docx  # type: ignore
        except ImportError as exc:
            raise RuntimeError("python-docx is required to parse .docx manuscripts") from exc
        doc = docx.Document(str(path))
        in_refs = False
        in_appendix = False
        for idx, para in enumerate(doc.paragraphs):
            # Reconstruct paragraph text converting superscript numeric runs into ^[n] markers for analysis
            parts: List[str] = []
            for run in para.runs:
                rt = run.text or ""
                if run.font.superscript and re.match(r"^\[?\d+(?:[-–—,\s]+\d+)*\]?$", rt.strip()):
                    inner = rt.strip().strip("[]")
                    parts.append(f"^[{inner}]")
                else:
                    parts.append(rt)
            text = "".join(parts) if parts else para.text
            stripped = text.strip()
            style_name = (para.style.name if para.style else "").lower()
            if not stripped:
                continue
            if REF_HEADING_RE.match(stripped):
                in_refs = True
                blocks.append({
                    "block_id": f"B{len(blocks) + 1:03d}",
                    "type": "references_heading",
                    "section_zone": "references",
                    "docx_para_index": idx,
                    "text": stripped,
                })
                continue
            if APPENDIX_HEADING_RE.match(stripped) and "heading" in style_name:
                in_refs = False
                in_appendix = True
            if in_refs:
                existing_refs_raw.append({
                    "line_no": idx + 1,
                    "docx_para_index": idx,
                    "raw_line": stripped,
                    "key": "",
                    "parsed": parse_formatted_reference_line(stripped, path.name, idx + 1),
                })
                continue
            btype = "heading" if "heading" in style_name or "title" in style_name else ("caption" if "caption" in style_name or CAPTION_RE.match(stripped) else "paragraph")
            blocks.append({
                "block_id": f"B{len(blocks) + 1:03d}",
                "type": btype,
                "section_zone": "appendix" if in_appendix else "body",
                "docx_para_index": idx,
                "text": stripped,
            })

    elif ext == ".pdf":
        editable_conversion_needed = True
        pdf_res = extract_pdf_text(path, max_pages=50)
        text = pdf_res.get("text", "")
        in_refs = False
        for idx, para_txt in enumerate([p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()], 1):
            if REF_HEADING_RE.match(para_txt):
                in_refs = True
                blocks.append({"block_id": f"B{len(blocks) + 1:03d}", "type": "references_heading", "section_zone": "references", "text": para_txt})
                continue
            if in_refs:
                for sub_idx, ln in enumerate(para_txt.splitlines(), 1):
                    if ln.strip():
                        existing_refs_raw.append({
                            "line_no": idx * 100 + sub_idx,
                            "raw_line": ln.strip(),
                            "key": "",
                            "parsed": parse_formatted_reference_line(ln.strip(), path.name, sub_idx),
                        })
            else:
                blocks.append({
                    "block_id": f"B{len(blocks) + 1:03d}",
                    "type": "caption" if CAPTION_RE.match(para_txt) else "paragraph",
                    "section_zone": "body",
                    "text": para_txt,
                })

    return {
        "file": str(path),
        "extension": ext,
        "is_latex": is_latex,
        "editable_conversion_needed": editable_conversion_needed,
        "blocks": blocks,
        "existing_refs_raw": existing_refs_raw,
        "footnotes": footnotes,
    }


def match_parsed_ref_to_canonical(
    parsed_ref: Dict[str, Any],
    canonical_records: Sequence[Dict[str, Any]],
) -> Tuple[Optional[str], float, str]:
    """Match an existing manuscript bibliography entry to a canonical library record."""
    if not parsed_ref:
        return None, 0.0, "empty_parsed_ref"

    p_doi = normalize_doi(parsed_ref.get("doi_raw") or parsed_ref.get("doi") or "")
    p_arxiv = parsed_ref.get("arxiv_id") or ""
    p_title = parsed_ref.get("title") or ""
    p_authors = parsed_ref.get("authors") or []
    p_year = parsed_ref.get("year")
    p_key = parsed_ref.get("original_key") or ""

    # 1. Exact DOI match
    if p_doi:
        for rec in canonical_records:
            rec_doi = normalize_doi(rec.get("doi") or "")
            pre_doi = normalize_doi((rec.get("preprint_provenance") or {}).get("preprint_doi") or "")
            if p_doi in (rec_doi, pre_doi) and p_doi:
                return rec["canonical_id"], 1.0, "doi_exact"

    # 2. Exact arXiv match
    if p_arxiv:
        for rec in canonical_records:
            rec_arx = rec.get("arxiv_id") or ""
            pre_arx = (rec.get("preprint_provenance") or {}).get("preprint_arxiv_id") or ""
            if p_arxiv in (rec_arx, pre_arx) and p_arxiv:
                return rec["canonical_id"], 0.98, "arxiv_exact"

    # 3. Alias key match (for LaTeX \bibitem{key})
    if p_key and not p_key.isdigit() and not p_key.startswith("line_"):
        for rec in canonical_records:
            if p_key == rec["citekey"] or p_key in (rec.get("alias_keys") or []):
                return rec["canonical_id"], 0.99, "alias_key_exact"

    # 4. Title + author + year similarity
    best_id: Optional[str] = None
    best_score = 0.0
    best_reason = ""
    for rec in canonical_records:
        tsims = [
            title_similarity(p_title, rec.get("title") or ""),
            title_similarity(p_title, rec.get("alt_title") or ""),
            title_similarity(p_title, rec.get("title_zh") or ""),
            title_similarity(p_title, rec.get("title_en") or ""),
        ]
        tsim = max(tsims)
        aov = author_overlap_score(p_authors, rec.get("authors") or [])
        if rec.get("authors_zh"):
            aov = max(aov, author_overlap_score(p_authors, rec["authors_zh"]))
        if rec.get("authors_en"):
            aov = max(aov, author_overlap_score(p_authors, rec["authors_en"]))
        yr_ok = (p_year is None or rec.get("year") is None or abs(p_year - rec["year"]) <= 2)
        score = 0.72 * tsim + 0.28 * aov
        if tsim >= 0.72 and (aov >= 0.4 or not p_authors) and yr_ok and score > best_score:
            best_score = round(score, 4)
            best_id = rec["canonical_id"]
            best_reason = f"title_author_match(tsim={tsim:.2f},aov={aov:.2f})"
        elif tsim >= 0.88 and yr_ok and score > best_score:
            best_score = round(score, 4)
            best_id = rec["canonical_id"]
            best_reason = f"title_near_exact(tsim={tsim:.2f})"

    if best_id:
        return best_id, best_score, best_reason
    return None, 0.0, "unmatched_in_canonical_library"


def match_author_year_to_canonical(
    ay_target: Dict[str, Any],
    canonical_records: Sequence[Dict[str, Any]],
) -> Optional[str]:
    first = ay_target.get("first_author") or ""
    year = ay_target.get("year")
    first_key = surname_to_latin_key({"family": first, "is_cjk": has_cjk(first)})
    candidates: List[str] = []
    for rec in canonical_records:
        ry = rec.get("year")
        pre_y = (rec.get("preprint_provenance") or {}).get("preprint_year")
        if year is not None and ry != year and pre_y != year:
            continue
        author_lists = [rec.get("authors") or [], rec.get("authors_zh") or [], rec.get("authors_en") or []]
        matched = False
        for al in author_lists:
            if al and surname_to_latin_key(al[0]) == first_key and first_key:
                matched = True
                break
        if matched:
            candidates.append(rec["canonical_id"])
    return candidates[0] if len(candidates) == 1 else (candidates[0] if candidates else None)


def score_claim_alignment(sentence: str, rec: Dict[str, Any]) -> Dict[str, Any]:
    """Compute conservative lexical evidence alignment between a claim sentence and library metadata/abstract."""
    sent_toks = title_tokens(sentence)
    title_text = " ".join(filter(None, [rec.get("title"), rec.get("alt_title"), rec.get("title_zh"), rec.get("title_en")]))
    abstract_text = rec.get("abstract") or ""
    kw_text = " ".join(rec.get("keywords") or [])
    venue_text = rec.get("venue") or ""

    ref_toks = title_tokens(f"{title_text} {abstract_text} {kw_text} {venue_text}")
    overlap = sorted(sent_toks & ref_toks)
    denom = max(1, min(len(sent_toks), 12))
    ratio = round(len(overlap) / denom, 3)

    has_abstract = len(abstract_text.strip()) >= 40
    excerpt = f"Title: {rec.get('title', '')}"
    if abstract_text:
        excerpt += f" | Abstract: {abstract_text[:240]}{'...' if len(abstract_text) > 240 else ''}"
    elif rec.get("keywords"):
        excerpt += f" | Keywords: {', '.join(rec['keywords'][:8])}"

    sent_has_cjk = has_cjk(sentence)
    ref_has_cjk = has_cjk(f"{title_text} {abstract_text}")
    is_cross_lingual = sent_has_cjk != ref_has_cjk

    if rec.get("verification_status") == "suspected_fabricated":
        status = "mismatch"
        basis = "Cited entry flagged as suspected_fabricated in metadata audit; cannot substantiate claim."
    elif len(overlap) >= 4 or (has_abstract and ratio >= 0.25):
        status = "supported"
        basis = f"Strong topic/terminology alignment ({len(overlap)} shared domain tokens: {', '.join(overlap[:8])}) backed by library {'title+abstract' if has_abstract else 'title/keywords'}."
    elif len(overlap) >= 2 or ratio >= 0.12:
        status = "partial_support"
        basis = (
            f"Moderate lexical alignment ({len(overlap)} shared tokens: {', '.join(overlap[:6])}). "
            + ("Abstract present; verify exact quantitative claim manually if needed." if has_abstract else "Library record lacks full abstract; confirmed topic relevance from title/metadata only.")
        )
    elif is_cross_lingual:
        # Cross-lingual citation (e.g., Chinese manuscript citing an English journal paper):
        # lexical overlap across scripts cannot diagnose a semantic mismatch.
        num_sent = set(re.findall(r"\b\d+(?:\.\d+)?%?\b", sentence))
        num_ref = set(re.findall(r"\b\d+(?:\.\d+)?%?\b", f"{title_text} {abstract_text}"))
        shared_anchors = sorted((num_sent & num_ref) | set(overlap))
        if shared_anchors:
            status = "partial_support"
            basis = f"Cross-lingual citation with shared quantitative/symbol anchors ({', '.join(shared_anchors[:6])}); review semantic alignment against library abstract."
        else:
            status = "insufficient_library_evidence"
            basis = "Cross-lingual citation (manuscript and library metadata use different scripts); automated lexical overlap cannot judge semantic equivalence — confirm against library abstract."
    elif not has_abstract:
        status = "insufficient_library_evidence"
        basis = "Library record lacks abstract/full text and shares insufficient title tokens to verify claim automatically."
    else:
        status = "insufficient_library_evidence"
        basis = (
            f"Low lexical overlap ({len(overlap)} shared tokens) against library title and abstract "
            "(may reflect a paraphrased/summary citation or a semantic mismatch); verify semantically against the abstract."
        )

    return {
        "alignment_status": status,
        "lexical_overlap_count": len(overlap),
        "lexical_overlap_tokens": overlap[:10],
        "evidence_basis": basis,
        "library_excerpt": excerpt,
    }


def rank_candidate_refs_for_sentence(sentence: str, canonical_records: Sequence[Dict[str, Any]], top_k: int = 3) -> List[Dict[str, Any]]:
    sent_toks = title_tokens(sentence)
    if not sent_toks:
        return []
    scored: List[Tuple[float, Dict[str, Any], List[str]]] = []
    for rec in canonical_records:
        if rec.get("verification_status") == "suspected_fabricated":
            continue
        blob = " ".join(filter(None, [
            rec.get("title"), rec.get("alt_title"), rec.get("title_zh"), rec.get("title_en"),
            rec.get("abstract"), " ".join(rec.get("keywords") or []), rec.get("venue"),
        ]))
        rtoks = title_tokens(blob)
        ov = sorted(sent_toks & rtoks)
        if not ov:
            continue
        score = round(len(ov) / max(1, min(len(sent_toks), 12)), 4)
        scored.append((score, rec, ov))
    scored.sort(key=lambda x: x[0], reverse=True)
    return [
        {
            "canonical_id": rec["canonical_id"],
            "citekey": rec["citekey"],
            "title": rec.get("title", ""),
            "year": rec.get("year"),
            "score": sc,
            "shared_tokens": ov[:8],
        }
        for sc, rec, ov in scored[:top_k]
    ]


def analyze_manuscript(work_dir: Path, manuscript_path: Optional[Path] = None) -> Dict[str, Any]:
    work_dir = work_dir.resolve()
    manifest = read_json(work_dir / "manifest.json") if (work_dir / "manifest.json").exists() else {}

    if manuscript_path is None:
        pm = manifest.get("primary_manuscript")
        if not pm:
            raise FileNotFoundError("No primary manuscript found in manifest.json and no --manuscript provided.")
        manuscript_path = Path(pm["path"])
    manuscript_path = manuscript_path.resolve()

    loaded = load_manuscript_blocks(manuscript_path)

    # Load canonical library; if no external library exists, build it from manuscript's embedded ref list!
    canon_path = work_dir / "library_canonical.json"
    if canon_path.exists():
        canon_data = read_json(canon_path)
        canonical_records = canon_data.get("records", [])
    else:
        canonical_records = []

    if not canonical_records and loaded["existing_refs_raw"]:
        # Write temporary extracted list and run process_libraries so embedded refs get full dedup & metadata audit!
        embedded_txt = work_dir / "_embedded_manuscript_refs.txt"
        embedded_txt.write_text(
            "\n".join(item["raw_line"] for item in loaded["existing_refs_raw"]),
            encoding="utf-8",
        )
        process_libraries(
            [{"path": str(embedded_txt), "relative_path": f"{manuscript_path.name}#references", "format_hint": "formatted_list"}],
            work_dir,
        )
        canon_data = read_json(canon_path)
        canonical_records = canon_data.get("records", [])

    canon_by_id = {r["canonical_id"]: r for r in canonical_records}
    alias_to_canon: Dict[str, str] = {}
    for r in canonical_records:
        alias_to_canon[r["canonical_id"]] = r["canonical_id"]
        alias_to_canon[r["citekey"]] = r["canonical_id"]
        for ak in r.get("alias_keys") or []:
            alias_to_canon.setdefault(ak, r["canonical_id"])

    # Map existing manuscript end-of-text references -> canonical_id
    # AND detect manuscript-vs-library metadata discrepancies (year/volume/pages/author order)
    old_ref_map: Dict[str, Dict[str, Any]] = {}
    old_ref_to_canonical: Dict[str, Optional[str]] = {}
    unmatched_existing_refs: List[Dict[str, Any]] = []
    canonical_to_old_nums: Dict[str, List[str]] = {}
    manuscript_ref_metadata_conflicts: List[Dict[str, Any]] = []

    for idx, entry in enumerate(loaded["existing_refs_raw"], 1):
        parsed = entry.get("parsed")
        orig_num = None
        if parsed and parsed.get("raw_fields", {}).get("original_number") is not None:
            orig_num = str(parsed["raw_fields"]["original_number"])
        key = entry.get("key") or orig_num or str(idx)
        cid, score, reason = match_parsed_ref_to_canonical(parsed or {}, canonical_records)
        old_ref_to_canonical[key] = cid
        old_ref_map[key] = {
            "old_key": key,
            "line_no": entry["line_no"],
            "raw_line": entry["raw_line"],
            "canonical_id": cid,
            "match_score": score,
            "match_reason": reason,
        }
        if cid:
            canonical_to_old_nums.setdefault(cid, []).append(key)
            # Compare manuscript ref fields vs canonical library record (skip expected preprint-year difference)
            rec = canon_by_id[cid]
            if parsed and not parsed.get("is_preprint"):
                diffs: List[str] = []
                if parsed.get("year") and rec.get("year") and parsed["year"] != rec["year"]:
                    pre_y = (rec.get("preprint_provenance") or {}).get("preprint_year")
                    if parsed["year"] != pre_y:
                        diffs.append(f"year(manuscript={parsed['year']} vs library={rec['year']})")
                if parsed.get("volume") and rec.get("volume") and str(parsed["volume"]) != str(rec["volume"]):
                    diffs.append(f"volume(manuscript={parsed['volume']} vs library={rec['volume']})")
                if parsed.get("pages") and rec.get("pages") and parsed["pages"] != rec["pages"]:
                    diffs.append(f"pages(manuscript={parsed['pages']} vs library={rec['pages']})")
                p_auths = [surname_to_latin_key(a) for a in (parsed.get("authors") or []) if surname_to_latin_key(a)]
                r_auths = [surname_to_latin_key(a) for a in (rec.get("authors") or []) if surname_to_latin_key(a)]
                if len(p_auths) >= 2 and len(r_auths) >= 2 and set(p_auths) == set(r_auths) and p_auths != r_auths:
                    diffs.append(f"author_order(manuscript={p_auths} vs library={r_auths})")
                if diffs:
                    manuscript_ref_metadata_conflicts.append({
                        "old_key": key,
                        "canonical_id": cid,
                        "citekey": rec["citekey"],
                        "discrepancies": diffs,
                        "raw_line": entry["raw_line"],
                    })
        else:
            unmatched_existing_refs.append(old_ref_map[key])

    # Extract in-text citations across all non-reference blocks
    citation_occurrences: List[Dict[str, Any]] = []
    dangling_citations: List[Dict[str, Any]] = []
    heading_citations: List[Dict[str, Any]] = []
    claim_candidates: List[Dict[str, Any]] = []
    claim_alignments: List[Dict[str, Any]] = []
    cited_old_keys: Set[str] = set()
    cited_canonical_ids: Set[str] = set()
    numeric_appearance_order: List[int] = []

    cite_point_counter = 1
    sent_counter = 1

    for block in loaded["blocks"]:
        if block["type"] in ("references_heading", "code_fence", "code_line", "footnote_def"):
            continue
        text = block["text"]
        cites = extract_citations_from_text(text, is_latex=loaded["is_latex"])
        block["citations"] = cites

        if block["type"] == "heading" and cites:
            heading_citations.append({
                "block_id": block["block_id"],
                "text": text,
                "citations": [c["raw"] for c in cites],
            })

        # Resolve every citation in this block
        for c in cites:
            resolved_ids: List[Optional[str]] = []
            unresolved_targets: List[str] = []
            if c["notation"] in ("bracket_numeric", "superscript_numeric"):
                for num in c["targets"]:
                    if num not in numeric_appearance_order:
                        numeric_appearance_order.append(num)
                    snum = str(num)
                    cited_old_keys.add(snum)
                    if snum in old_ref_to_canonical and old_ref_to_canonical[snum]:
                        cid = old_ref_to_canonical[snum]
                        resolved_ids.append(cid)
                        cited_canonical_ids.add(cid)  # type: ignore[arg-type]
                    elif not loaded["existing_refs_raw"] and 1 <= num <= len(canonical_records):
                        cid = canonical_records[num - 1]["canonical_id"]
                        resolved_ids.append(cid)
                        cited_canonical_ids.add(cid)
                    else:
                        resolved_ids.append(None)
                        unresolved_targets.append(snum)
            elif c["notation"] == "latex_cite":
                for key in c["targets"]:
                    cited_old_keys.add(key)
                    cid = alias_to_canon.get(key) or old_ref_to_canonical.get(key)
                    if cid:
                        resolved_ids.append(cid)
                        cited_canonical_ids.add(cid)
                    else:
                        resolved_ids.append(None)
                        unresolved_targets.append(key)
            elif c["notation"] == "author_year":
                for ay in c["targets"]:
                    cid = match_author_year_to_canonical(ay, canonical_records)
                    if cid:
                        resolved_ids.append(cid)
                        cited_canonical_ids.add(cid)
                    else:
                        resolved_ids.append(None)
                        unresolved_targets.append(ay["raw_clause"])
            elif c["notation"] == "footnote":
                for fn_id in c["targets"]:
                    cited_old_keys.add(fn_id)
                    fn_text = loaded["footnotes"].get(fn_id, "")
                    parsed_fn = parse_formatted_reference_line(fn_text, manuscript_path.name, 0) if fn_text else None
                    cid, _, _ = match_parsed_ref_to_canonical(parsed_fn or {}, canonical_records)
                    if cid:
                        resolved_ids.append(cid)
                        cited_canonical_ids.add(cid)
                    else:
                        resolved_ids.append(None)
                        unresolved_targets.append(f"footnote:{fn_id}")

            occ = {
                "occurrence_id": f"C{len(citation_occurrences) + 1:03d}",
                "block_id": block["block_id"],
                "block_type": block["type"],
                "section_zone": block["section_zone"],
                "raw": c["raw"],
                "notation": c["notation"],
                "start": c["start"],
                "end": c["end"],
                "targets": c["targets"],
                "resolved_canonical_ids": resolved_ids,
                "unresolved_targets": unresolved_targets,
            }
            citation_occurrences.append(occ)
            if unresolved_targets:
                dangling_citations.append({
                    "occurrence_id": occ["occurrence_id"],
                    "block_id": block["block_id"],
                    "raw": c["raw"],
                    "unresolved_targets": unresolved_targets,
                    "context": text[max(0, c["start"] - 60) : min(len(text), c["end"] + 60)],
                })

        # Sentence-level claim analysis & alignment scaffold
        if block["type"] in ("paragraph", "caption"):
            sents = split_sentences_with_spans(text)
            for s in sents:
                sid = f"S{sent_counter:03d}"
                sent_counter += 1
                sent_cites = [
                    occ for occ in citation_occurrences
                    if occ["block_id"] == block["block_id"] and occ["start"] >= s["start"] and occ["end"] <= s["end"] + 2
                ]
                if sent_cites:
                    for occ in sent_cites:
                        for cid in occ["resolved_canonical_ids"]:
                            if not cid or cid not in canon_by_id:
                                continue
                            rec = canon_by_id[cid]
                            al = score_claim_alignment(s["text"], rec)
                            claim_alignments.append({
                                "citation_point_id": f"CP{cite_point_counter:03d}",
                                "sentence_id": sid,
                                "block_id": block["block_id"],
                                "occurrence_id": occ["occurrence_id"],
                                "sentence_text": s["text"],
                                "canonical_id": cid,
                                "citekey": rec["citekey"],
                                "reference_title": rec.get("title", ""),
                                **al,
                            })
                            cite_point_counter += 1
                else:
                    # Classify uncited sentence
                    is_own = any(p.search(s["text"]) for p in OWN_WORK_PATTERNS)
                    is_claim = (not is_own) and any(p.search(s["text"]) for p in CLAIM_CUE_PATTERNS)
                    if is_claim:
                        cands = rank_candidate_refs_for_sentence(s["text"], canonical_records, top_k=3)
                        # Suggest placing before terminal punctuation
                        anchor = s["text"].rstrip(".。!?！？")
                        claim_candidates.append({
                            "sentence_id": sid,
                            "block_id": block["block_id"],
                            "block_type": block["type"],
                            "sentence_text": s["text"],
                            "classification": "likely_needs_citation",
                            "suggested_anchor_substring": anchor[-45:] if len(anchor) > 45 else anchor,
                            "candidate_references": cands,
                        })

    # Detect uncited existing references and duplicate-pointing old numbers
    uncited_existing_refs = [
        info for k, info in old_ref_map.items() if k not in cited_old_keys
    ]
    duplicate_pointing_old_refs = [
        {"canonical_id": cid, "old_keys": keys}
        for cid, keys in canonical_to_old_nums.items()
        if len(keys) > 1
    ]
    out_of_order_numeric = (
        numeric_appearance_order != list(range(1, len(numeric_appearance_order) + 1))
        if numeric_appearance_order
        else False
    )

    analysis = {
        "schema_version": "1.0",
        "generated_at": utc_now_iso(),
        "manuscript_file": str(manuscript_path),
        "extension": loaded["extension"],
        "is_latex": loaded["is_latex"],
        "editable_conversion_needed": loaded["editable_conversion_needed"],
        "summary": {
            "blocks_count": len(loaded["blocks"]),
            "in_text_citation_markers": len(citation_occurrences),
            "existing_bibliography_entries": len(loaded["existing_refs_raw"]),
            "resolved_unique_canonical_cited": len(cited_canonical_ids),
            "dangling_citations_count": len(dangling_citations),
            "uncited_existing_refs_count": len(uncited_existing_refs),
            "unmatched_existing_refs_count": len(unmatched_existing_refs),
            "duplicate_pointing_old_refs_count": len(duplicate_pointing_old_refs),
            "out_of_order_numeric": out_of_order_numeric,
            "numeric_first_appearance_order": numeric_appearance_order,
            "heading_citations_count": len(heading_citations),
            "claim_candidates_needing_citation": len(claim_candidates),
            "manuscript_ref_metadata_conflicts_count": len(manuscript_ref_metadata_conflicts),
        },
        "old_ref_map": old_ref_map,
        "dangling_citations": dangling_citations,
        "uncited_existing_refs": uncited_existing_refs,
        "unmatched_existing_refs": unmatched_existing_refs,
        "duplicate_pointing_old_refs": duplicate_pointing_old_refs,
        "manuscript_ref_metadata_conflicts": manuscript_ref_metadata_conflicts,
        "heading_citations": heading_citations,
        "citation_occurrences": citation_occurrences,
        "claim_candidates": claim_candidates,
        "blocks": loaded["blocks"],
    }
    write_json_atomic(work_dir / "manuscript_analysis.json", analysis)

    # Build editable citation_plan.json scaffold (if one doesn't already exist or overwrite scaffold)
    target_style = manifest.get("target_style", "gbt7714_numeric")
    notation_mode = manifest.get("notation_mode", "latex_cite" if loaded["is_latex"] else "bracket_numeric")

    plan = {
        "schema_version": "1.0",
        "generated_at": utc_now_iso(),
        "manuscript_file": str(manuscript_path),
        "target_style": target_style,
        "notation_mode": notation_mode,
        "references_heading": "参考文献" if target_style.startswith("gbt7714") else "References",
        "old_ref_to_canonical": old_ref_to_canonical,
        "section_order": [],
        "operations": [],
        "claim_alignments": claim_alignments,
        "unresolved_items": [
            {
                "type": "dangling_citation",
                "occurrence_id": d["occurrence_id"],
                "block_id": d["block_id"],
                "raw": d["raw"],
                "targets": d["unresolved_targets"],
                "action_needed": "Verify against library or remove/replace in citation_plan.json operations.",
            }
            for d in dangling_citations
        ] + [
            {
                "type": "unmatched_existing_reference",
                "old_key": u["old_key"],
                "raw_line": u["raw_line"],
                "action_needed": "Not found in input library; confirm provenance or remove.",
            }
            for u in unmatched_existing_refs
        ],
    }
    write_json_atomic(work_dir / "citation_plan.json", plan)
    return analysis


def main() -> int:
    parser = argparse.ArgumentParser(description="Analyze manuscript citations, detect sync issues, and scaffold citation_plan.json.")
    parser.add_argument("--work-dir", type=Path, default=Path("/app/work"))
    parser.add_argument("--manuscript", type=Path, default=None)
    args = parser.parse_args()

    analysis = analyze_manuscript(work_dir=args.work_dir, manuscript_path=args.manuscript)
    print(json.dumps({"ok": True, "summary": analysis["summary"]}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
