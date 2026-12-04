#!/usr/bin/env python3
"""Stage 1b: Deterministic structural segmentation, invariant/epistemic/causality baseline extraction,
cross-section consistency diagnostics, and bounded editing batch scaffolding."""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse
import re
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from common import (
    SCHEMA_VERSION,
    build_document_structure,
    classify_causality,
    classify_epistemic_strength,
    detect_chinglish_cues,
    detect_grammar_defects,
    detect_hype_phrases,
    detect_spelling_variants,
    extract_acronyms,
    extract_invariants,
    extract_negation_scope,
    load_style_profiles,
    read_json,
    read_text_with_meta,
    split_academic_sentences,
    write_json_atomic,
)

LATEX_PROTECTED_ENVS = {
    "equation", "equation*", "align", "align*", "gather", "gather*",
    "multline", "multline*", "eqnarray", "eqnarray*", "flalign", "flalign*",
    "tikzpicture", "verbatim", "lstlisting", "minted", "tabular", "tabular*",
    "tabularx", "longtable", "bibliography", "thebibliography", "algorithmic",
}

LATEX_TEXT_CMD_RE = re.compile(
    r"^(\s*\\(?:title|section|subsection|subsubsection|paragraph|subparagraph|caption)\*?\{)(.*)(\}\s*(?:%.*)?)$"
)


def _count_prose_words(text: str) -> int:
    en = len(re.findall(r"[A-Za-z]{2,}", text))
    zh = len(re.findall(r"[\u4e00-\u9fff]", text))
    return en + zh


def _extract_balanced_brace_command(line: str) -> Optional[Tuple[str, str, str]]:
    """Parse single-line LaTeX heading/caption command like \\section{Title} % note."""
    m = re.match(r"^(\s*\\(?:title|section|subsection|subsubsection|paragraph|subparagraph|caption)\*?(?:\[[^\]]*\])?\{)", line)
    if not m:
        return None
    prefix = m.group(1)
    depth = 1
    i = len(prefix)
    while i < len(line):
        ch = line[i]
        if ch == "\\" and i + 1 < len(line):
            i += 2
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                inner = line[len(prefix) : i]
                suffix = line[i:]
                return prefix, inner, suffix
        i += 1
    return None


def _segment_markdown(text: str) -> List[Dict[str, Any]]:
    lines = text.splitlines(keepends=True)
    blocks: List[Dict[str, Any]] = []
    section_path = "Document"
    i = 0
    n = len(lines)

    # Optional YAML frontmatter
    if n >= 2 and lines[0].strip() == "---":
        end_idx = None
        for k in range(1, n):
            if lines[k].strip() in ("---", "..."):
                end_idx = k
                break
        if end_idx is not None:
            raw_fm = "".join(lines[: end_idx + 1])
            blocks.append(
                {
                    "block_type": "yaml_frontmatter",
                    "editable": False,
                    "section_path": "Frontmatter",
                    "prefix": "",
                    "suffix": "",
                    "raw_text": raw_fm,
                }
            )
            i = end_idx + 1

    while i < n:
        line = lines[i]
        stripped = line.strip()

        # Blank line
        if not stripped:
            blocks.append(
                {
                    "block_type": "blank",
                    "editable": False,
                    "section_path": section_path,
                    "prefix": "",
                    "suffix": "",
                    "raw_text": line,
                }
            )
            i += 1
            continue

        # Fenced code block
        fence_m = re.match(r"^\s*(`{3,}|~{3,})", line)
        if fence_m:
            fence = fence_m.group(1)[0]
            fence_len = len(fence_m.group(1))
            buf = [line]
            i += 1
            while i < n:
                buf.append(lines[i])
                if re.match(rf"^\s*{re.escape(fence)}{{{fence_len},}}\s*$", lines[i]):
                    i += 1
                    break
                i += 1
            blocks.append(
                {
                    "block_type": "code_fence",
                    "editable": False,
                    "section_path": section_path,
                    "prefix": "",
                    "suffix": "",
                    "raw_text": "".join(buf),
                }
            )
            continue

        # Display math block $$ ... $$
        if stripped.startswith("$$"):
            buf = [line]
            if stripped == "$$" or not stripped.endswith("$$"):
                i += 1
                while i < n:
                    buf.append(lines[i])
                    if lines[i].strip().endswith("$$"):
                        i += 1
                        break
                    i += 1
            else:
                i += 1
            blocks.append(
                {
                    "block_type": "display_math",
                    "editable": False,
                    "section_path": section_path,
                    "prefix": "",
                    "suffix": "",
                    "raw_text": "".join(buf),
                }
            )
            continue

        # Heading
        hm = re.match(r"^(\s*#{1,6}\s+)(.+?)(\r?\n?)$", line)
        if hm:
            prefix, title, eol = hm.group(1), hm.group(2), hm.group(3)
            section_path = title.strip()
            blocks.append(
                {
                    "block_type": "heading",
                    "editable": _count_prose_words(title) >= 2,
                    "section_path": section_path,
                    "prefix": prefix,
                    "suffix": eol,
                    "raw_text": title,
                }
            )
            i += 1
            continue

        # Horizontal rule, HTML comment, or standalone image
        if (
            re.match(r"^\s*(?:[-*_]\s*){3,}$", stripped)
            or stripped.startswith("<!--")
            or re.match(r"^!\[.*\]\(.*\)$", stripped)
        ):
            blocks.append(
                {
                    "block_type": "markup_non_prose",
                    "editable": False,
                    "section_path": section_path,
                    "prefix": "",
                    "suffix": "",
                    "raw_text": line,
                }
            )
            i += 1
            continue

        # Markdown table row (keep structure intact as non-prose unless single-sentence caption)
        if stripped.startswith("|") and stripped.endswith("|") and stripped.count("|") >= 2:
            blocks.append(
                {
                    "block_type": "markdown_table_row",
                    "editable": False,
                    "section_path": section_path,
                    "prefix": "",
                    "suffix": "",
                    "raw_text": line,
                }
            )
            i += 1
            continue

        # List item or blockquote line
        lm = re.match(r"^(\s*(?:[-*+]|\d+[.)]|>)\s+)(.+?)(\r?\n?)$", line)
        if lm:
            prefix, body, eol = lm.group(1), lm.group(2), lm.group(3)
            blocks.append(
                {
                    "block_type": "list_or_quote_item",
                    "editable": _count_prose_words(body) >= 2,
                    "section_path": section_path,
                    "prefix": prefix,
                    "suffix": eol,
                    "raw_text": body,
                }
            )
            i += 1
            continue

        # Regular prose paragraph: gather contiguous plain lines
        para_lines = [line]
        i += 1
        while i < n:
            nxt = lines[i]
            nst = nxt.strip()
            if (
                not nst
                or re.match(r"^\s*#{1,6}\s+", nxt)
                or re.match(r"^\s*(`{3,}|~{3,})", nxt)
                or nst.startswith("$$")
                or (nst.startswith("|") and nst.endswith("|"))
                or re.match(r"^\s*(?:[-*+]|\d+[.)]|>)\s+", nxt)
            ):
                break
            para_lines.append(nxt)
            i += 1

        joined = "".join(para_lines)
        m_eol = re.match(r"^([\s\S]*?)(\r?\n?)$", joined)
        body = m_eol.group(1) if m_eol else joined
        eol = m_eol.group(2) if m_eol else ""
        blocks.append(
            {
                "block_type": "paragraph",
                "editable": _count_prose_words(body) >= 2,
                "section_path": section_path,
                "prefix": "",
                "suffix": eol,
                "raw_text": body,
            }
        )

    return blocks


def _segment_latex(text: str) -> List[Dict[str, Any]]:
    lines = text.splitlines(keepends=True)
    blocks: List[Dict[str, Any]] = []
    section_path = "Document"
    i = 0
    n = len(lines)

    # If \begin{document} exists, protect everything up to and including it as preamble
    begin_doc_idx = None
    for idx, ln in enumerate(lines):
        if r"\begin{document}" in ln:
            begin_doc_idx = idx
            break
    if begin_doc_idx is not None:
        blocks.append(
            {
                "block_type": "latex_preamble",
                "editable": False,
                "section_path": "Preamble",
                "prefix": "",
                "suffix": "",
                "raw_text": "".join(lines[: begin_doc_idx + 1]),
            }
        )
        i = begin_doc_idx + 1

    while i < n:
        line = lines[i]
        stripped = line.strip()

        if r"\end{document}" in line:
            blocks.append(
                {
                    "block_type": "latex_postamble",
                    "editable": False,
                    "section_path": "Postamble",
                    "prefix": "",
                    "suffix": "",
                    "raw_text": "".join(lines[i:]),
                }
            )
            break

        if not stripped:
            blocks.append(
                {
                    "block_type": "blank",
                    "editable": False,
                    "section_path": section_path,
                    "prefix": "",
                    "suffix": "",
                    "raw_text": line,
                }
            )
            i += 1
            continue

        # Full-line LaTeX comment
        if stripped.startswith("%"):
            blocks.append(
                {
                    "block_type": "latex_comment",
                    "editable": False,
                    "section_path": section_path,
                    "prefix": "",
                    "suffix": "",
                    "raw_text": line,
                }
            )
            i += 1
            continue

        # Protected LaTeX environment
        env_m = re.match(r"^\s*\\begin\{([A-Za-z0-9_*]+)\}", stripped)
        if env_m and env_m.group(1) in LATEX_PROTECTED_ENVS:
            env_name = env_m.group(1)
            buf = [line]
            i += 1
            end_pat = rf"\\end\{{{re.escape(env_name)}\}}"
            if not re.search(end_pat, line):
                while i < n:
                    buf.append(lines[i])
                    if re.search(end_pat, lines[i]):
                        i += 1
                        break
                    i += 1
            blocks.append(
                {
                    "block_type": f"latex_env_{env_name}",
                    "editable": False,
                    "section_path": section_path,
                    "prefix": "",
                    "suffix": "",
                    "raw_text": "".join(buf),
                }
            )
            continue

        # Display math \[ ... \]
        if stripped.startswith(r"\["):
            buf = [line]
            i += 1
            if r"\]" not in line:
                while i < n:
                    buf.append(lines[i])
                    if r"\]" in lines[i]:
                        i += 1
                        break
                    i += 1
            blocks.append(
                {
                    "block_type": "latex_display_math",
                    "editable": False,
                    "section_path": section_path,
                    "prefix": "",
                    "suffix": "",
                    "raw_text": "".join(buf),
                }
            )
            continue

        # Single-line section/title/caption commands
        parsed_cmd = _extract_balanced_brace_command(line)
        if parsed_cmd is not None:
            prefix, inner, suffix = parsed_cmd
            if any(k in prefix for k in (r"\section", r"\subsection", r"\subsubsection", r"\title")):
                section_path = inner.strip()
            blocks.append(
                {
                    "block_type": "latex_command_text",
                    "editable": _count_prose_words(inner) >= 2,
                    "section_path": section_path,
                    "prefix": prefix,
                    "suffix": suffix,
                    "raw_text": inner,
                }
            )
            i += 1
            continue

        # Structural non-prose LaTeX command line (e.g. \begin{figure}, \centering, \includegraphics, \label, \maketitle)
        if re.match(
            r"^\s*\\(?:begin|end|centering|includegraphics|label|maketitle|tableofcontents|"
            r"bibliography|bibliographystyle|vspace|hspace|noindent|clearpage|newpage|hline|toprule|midrule|bottomrule)\b",
            stripped,
        ):
            blocks.append(
                {
                    "block_type": "latex_structural_cmd",
                    "editable": False,
                    "section_path": section_path,
                    "prefix": "",
                    "suffix": "",
                    "raw_text": line,
                }
            )
            i += 1
            continue

        # Gather prose paragraph lines until blank line or structural command
        para_lines = [line]
        i += 1
        while i < n:
            nxt = lines[i]
            nst = nxt.strip()
            if (
                not nst
                or nst.startswith("%")
                or nst.startswith(r"\[")
                or r"\end{document}" in nxt
                or _extract_balanced_brace_command(nxt) is not None
                or re.match(
                    r"^\s*\\(?:begin|end|centering|includegraphics|label|maketitle|bibliography|bibliographystyle|hline)\b",
                    nst,
                )
            ):
                break
            para_lines.append(nxt)
            i += 1

        joined = "".join(para_lines)
        m_eol = re.match(r"^([\s\S]*?)(\r?\n?)$", joined)
        body = m_eol.group(1) if m_eol else joined
        eol = m_eol.group(2) if m_eol else ""
        blocks.append(
            {
                "block_type": "latex_paragraph",
                "editable": _count_prose_words(body) >= 2,
                "section_path": section_path,
                "prefix": "",
                "suffix": eol,
                "raw_text": body,
            }
        )

    return blocks


def _segment_docx(path: Path) -> List[Dict[str, Any]]:
    import docx  # type: ignore

    doc = docx.Document(str(path))
    blocks: List[Dict[str, Any]] = []
    section_path = "Document"

    for p_idx, para in enumerate(doc.paragraphs):
        txt = para.text
        style_name = para.style.name if para.style else "Normal"
        if style_name.lower().startswith("heading") and txt.strip():
            section_path = txt.strip()
        blocks.append(
            {
                "block_type": "docx_heading" if style_name.lower().startswith("heading") else "docx_paragraph",
                "editable": _count_prose_words(txt) >= 2,
                "section_path": section_path,
                "prefix": "",
                "suffix": "",
                "raw_text": txt,
                "docx_meta": {"kind": "paragraph", "index": p_idx, "style": style_name},
            }
        )

    seen_tc_ids: set[int] = set()
    for t_idx, table in enumerate(doc.tables):
        for r_idx, row in enumerate(table.rows):
            for c_idx, cell in enumerate(row.cells):
                tc_id = id(cell._tc)
                if tc_id in seen_tc_ids:
                    continue
                seen_tc_ids.add(tc_id)
                for p_idx, para in enumerate(cell.paragraphs):
                    txt = para.text
                    # Only edit prose cells (>= 4 words), leave numeric/label cells untouched
                    blocks.append(
                        {
                            "block_type": "docx_table_cell",
                            "editable": _count_prose_words(txt) >= 4,
                            "section_path": f"{section_path} / Table {t_idx + 1}",
                            "prefix": "",
                            "suffix": "",
                            "raw_text": txt,
                            "docx_meta": {
                                "kind": "table_cell",
                                "table_idx": t_idx,
                                "row_idx": r_idx,
                                "col_idx": c_idx,
                                "para_idx": p_idx,
                            },
                        }
                    )
    return blocks


def _segment_plain_text(text: str) -> List[Dict[str, Any]]:
    parts = re.split(r"(\r?\n\s*\r?\n)", text)
    blocks: List[Dict[str, Any]] = []
    section_path = "Document"
    for part in parts:
        if not part:
            continue
        if not part.strip():
            blocks.append(
                {
                    "block_type": "blank",
                    "editable": False,
                    "section_path": section_path,
                    "prefix": "",
                    "suffix": "",
                    "raw_text": part,
                }
            )
            continue
        stripped = part.strip()
        if len(stripped) <= 80 and "\n" not in stripped and re.match(
            r"^(?:\d+(?:\.\d+)*\.?\s+)?(?:Abstract|Introduction|Background|Methods|Materials and Methods|Results|Discussion|Conclusion|Conclusions|Acknowledgments|References|摘要|引言|方法|结果|讨论|结论)",
            stripped,
            re.I,
        ):
            section_path = stripped
        blocks.append(
            {
                "block_type": "paragraph",
                "editable": _count_prose_words(part) >= 2,
                "section_path": section_path,
                "prefix": "",
                "suffix": "",
                "raw_text": part,
            }
        )
    return blocks


def _extract_pdf_text_with_meta(path: Path) -> Tuple[str, Optional[int]]:
    try:
        try:
            import pymupdf as fitz  # type: ignore
        except Exception:
            import fitz  # type: ignore

        doc = fitz.open(str(path))
        page_count = len(doc)
        pages = [page.get_text("text") for page in doc]
        doc.close()
        return "\n\n".join(pages), page_count
    except Exception:
        import pypdf  # type: ignore

        reader = pypdf.PdfReader(str(path))
        page_count = len(reader.pages)
        return "\n\n".join((p.extract_text() or "") for p in reader.pages), page_count


def _extract_pdf_text(path: Path) -> str:
    txt, _ = _extract_pdf_text_with_meta(path)
    return txt


def _diagnose_terminology_drift(sentences: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Detect hyphenation drift, capitalization drift, spelling mix, and acronym anomalies across sections."""
    full_text = "\n".join(s["original"] for s in sentences)

    # 1. Hyphenation / space compound drift (e.g. metal-organic vs metal organic)
    hyphen_words = Counter(re.findall(r"\b([A-Za-z]{2,}-[A-Za-z]{2,})\b", full_text))
    hyphen_drift: List[Dict[str, Any]] = []
    seen_pairs: set[str] = set()
    for hw, h_cnt in hyphen_words.items():
        low_hw = hw.lower()
        if low_hw in seen_pairs:
            continue
        seen_pairs.add(low_hw)
        spaced = low_hw.replace("-", " ")
        joined = low_hw.replace("-", "")
        spaced_cnt = len(re.findall(rf"\b{re.escape(spaced)}\b", full_text, re.I))
        joined_cnt = len(re.findall(rf"\b{re.escape(joined)}\b", full_text, re.I)) if len(joined) >= 6 else 0
        if spaced_cnt > 0 or joined_cnt > 0:
            variants: Dict[str, int] = {low_hw: h_cnt}
            if spaced_cnt > 0:
                variants[spaced] = spaced_cnt
            if joined_cnt > 0:
                variants[joined] = joined_cnt
            preferred = max(variants.items(), key=lambda kv: (kv[1], "-" in kv[0]))[0]
            hyphen_drift.append(
                {
                    "canonical_candidate": preferred,
                    "variants": variants,
                    "issue": "Inconsistent compound hyphenation/spacing across manuscript.",
                }
            )

    # Also detect classic split/concatenated academic compounds like 'data set' vs 'dataset', 'time-series' vs 'time series'
    classic_compounds = [
        ("dataset", "data set"),
        ("datasets", "data sets"),
        ("workflow", "work flow"),
        ("baseline", "base line"),
        ("benchmark", "bench mark"),
        ("nanoparticle", "nano-particle"),
        ("nanoparticles", "nano-particles"),
        ("photocatalyst", "photo-catalyst"),
        ("photocatalytic", "photo-catalytic"),
        ("electrochemical", "electro-chemical"),
        ("microstructure", "micro-structure"),
        ("pretraining", "pre-training"),
        ("finetuning", "fine-tuning"),
    ]
    for a, b in classic_compounds:
        ca = len(re.findall(rf"\b{re.escape(a)}\b", full_text, re.I))
        cb = len(re.findall(rf"\b{re.escape(b)}\b", full_text, re.I))
        if ca > 0 and cb > 0:
            key = f"{a}|{b}"
            if key not in seen_pairs:
                seen_pairs.add(key)
                pref = a if ca >= cb else b
                hyphen_drift.append(
                    {
                        "canonical_candidate": pref,
                        "variants": {a: ca, b: cb},
                        "issue": "Inconsistent compound word form across manuscript.",
                    }
                )

    # 2. Acronym lifecycle diagnostics
    acr_defs: Dict[str, List[Dict[str, str]]] = defaultdict(list)
    acr_first_use: Dict[str, str] = {}
    acr_all_uses: Dict[str, List[str]] = defaultdict(list)

    for s in sentences:
        sid = s["sent_id"]
        for d in s["acronyms_defined"]:
            acr = d["acronym"]
            acr_defs[acr].append({"sent_id": sid, "expansion": d["expansion"], "surface": d["surface"]})
        for u in s["acronyms_used"]:
            if u not in acr_first_use:
                acr_first_use[u] = sid
            acr_all_uses[u].append(sid)

    sent_order = {s["sent_id"]: idx for idx, s in enumerate(sentences)}
    acronym_anomalies: List[Dict[str, Any]] = []
    acronym_candidates: List[Dict[str, Any]] = []

    for acr, defs in sorted(acr_defs.items()):
        first_def_sid = defs[0]["sent_id"]
        first_use_sid = acr_first_use.get(acr, first_def_sid)
        unique_exps = sorted(set(d["expansion"].lower() for d in defs))
        if sent_order.get(first_use_sid, 999999) < sent_order.get(first_def_sid, 999999):
            acronym_anomalies.append(
                {
                    "acronym": acr,
                    "issue": "used_before_definition",
                    "first_use_sent_id": first_use_sid,
                    "first_def_sent_id": first_def_sid,
                }
            )
        if len(defs) > 1:
            acronym_anomalies.append(
                {
                    "acronym": acr,
                    "issue": "multiple_definitions" if len(unique_exps) == 1 else "conflicting_expansions",
                    "definitions": defs,
                }
            )
        acronym_candidates.append(
            {
                "acronym": acr,
                "expansion": defs[0]["expansion"],
                "first_def_sent_id": first_def_sid,
                "first_use_sent_id": first_use_sid,
                "total_uses": len(acr_all_uses.get(acr, [])),
                "all_expansions": sorted(set(d["expansion"] for d in defs)),
            }
        )

    # 3. Spelling variants
    spelling = detect_spelling_variants(full_text)
    spelling_mixed = bool(spelling["US"] and spelling["UK"])

    return {
        "hyphenation_and_compound_drift": hyphen_drift,
        "acronym_candidates": acronym_candidates,
        "acronym_anomalies": acronym_anomalies,
        "spelling_variants": spelling,
        "spelling_mixed": spelling_mixed,
    }


def _clean_stale_batch_files(work_dir: Path) -> None:
    """Remove stale batch_*_polished.json and batch_*_scaffold.json files before rebuilding batches."""
    batches_dir = work_dir / "batches"
    if not batches_dir.is_dir():
        return
    for pattern in ("batch_*_polished.json", "batch_*_scaffold.json"):
        for stale in batches_dir.glob(pattern):
            try:
                stale.unlink()
            except OSError:
                pass


def _build_batch_plan(
    sentences: List[Dict[str, Any]],
    work_dir: Path,
    max_sents_per_batch: int = 25,
    max_chars_per_batch: int = 4500,
) -> List[Dict[str, Any]]:
    batches_dir = work_dir / "batches"
    batches_dir.mkdir(parents=True, exist_ok=True)
    _clean_stale_batch_files(work_dir)
    plan: List[Dict[str, Any]] = []

    cur: List[Dict[str, Any]] = []
    cur_chars = 0

    def _flush() -> None:
        nonlocal cur, cur_chars
        if not cur:
            return
        idx = len(plan) + 1
        batch_id = f"batch_{idx:02d}"
        scaffold_path = batches_dir / f"{batch_id}_scaffold.json"
        polished_path = batches_dir / f"{batch_id}_polished.json"

        scaffold = {
            "batch_id": batch_id,
            "instructions": (
                "Edit each sentence minimally according to terminology_locked.json and style_profiles.json. "
                "Preserve 100% of numbers, units, p-values, citations, cross-refs, math, epistemic hedging tier, "
                "correlation-vs-causation polarity, and restrictive scope conditions. "
                "Save completed edits to the corresponding *_polished.json path."
            ),
            "edits": [
                {
                    "sent_id": s["sent_id"],
                    "section_path": s["section_path"],
                    "original": s["original"],
                    "polished": s["original"],
                    "edit_types": ["no_change"],
                    "rationale": "",
                    "needs_author_confirmation": False,
                    "confirmation_note": "",
                    "_baseline_hints": {
                        "epistemic_tier": s["epistemic"]["tier"],
                        "epistemic_label": s["epistemic"]["label"],
                        "causality_class": s["causality"]["class"],
                        "has_negation": s["negation_scope"]["has_negation"],
                        "scope_families": s["negation_scope"]["scope_families"],
                        "hype_flags": s["hype_flags"],
                        "chinglish_flags": [c["matched"] for c in s["chinglish_flags"]],
                        "grammar_flags": [
                            f"{g['matched']} -> {g['suggested_fix']}" for g in s.get("grammar_flags", [])
                        ],
                    },
                }
                for s in cur
            ],
        }
        write_json_atomic(scaffold_path, scaffold)
        plan.append(
            {
                "batch_id": batch_id,
                "scaffold_path": str(scaffold_path),
                "polished_path": str(polished_path),
                "sentence_ids": [s["sent_id"] for s in cur],
                "sentence_count": len(cur),
                "char_count": cur_chars,
            }
        )
        cur = []
        cur_chars = 0

    for s in sentences:
        slen = len(s["original"])
        if cur and (len(cur) >= max_sents_per_batch or cur_chars + slen > max_chars_per_batch):
            _flush()
        cur.append(s)
        cur_chars += slen
    _flush()
    return plan


def segment_manuscript(work_dir: Path, max_sents_per_batch: int = 25, max_chars_per_batch: int = 4500) -> Dict[str, Any]:
    manifest = read_json(work_dir / "manifest.json")
    pm = manifest["primary_manuscript"]
    src_path_str = pm.get("path")
    fmt = pm.get("format", "text")
    enc = pm.get("encoding", "utf-8")
    page_count: Optional[int] = pm.get("page_count")
    missing_information: List[str] = list(manifest.get("missing_information", []))

    # Never crash with FileNotFoundError when primary manuscript is missing; emit honest blocked/failed output
    src_path: Optional[Path] = Path(src_path_str) if src_path_str else None
    if src_path is None or not src_path.is_file() or manifest.get("parse_status") == "failed":
        _clean_stale_batch_files(work_dir)
        if not missing_information:
            missing_information.append(
                f"Primary manuscript file is missing or unreadable: {src_path_str or '(none discovered)'}"
            )
        doc_structure = build_document_structure(
            source_format=fmt,
            encoding=enc,
            language_profile=manifest.get("language_profile", {}),
            blocks=[],
            sentences=[],
            page_count=None,
        )
        units_payload: Dict[str, Any] = {
            "schema_version": SCHEMA_VERSION,
            "case_id": manifest["case_id"],
            "parse_status": "failed",
            "case_status": "blocked",
            "missing_information": missing_information,
            "source_file": src_path_str,
            "source_format": fmt,
            "page_count": None,
            "target_genre": manifest["target_genre"],
            "polishing_mode": manifest["polishing_mode"],
            "language_profile": manifest["language_profile"],
            "document_structure": doc_structure,
            "stats": {
                "total_blocks": 0,
                "editable_blocks": 0,
                "total_sentences": 0,
                "total_batches": 0,
                "sentences_with_hype": 0,
                "sentences_with_chinglish": 0,
                "sentences_with_grammar_flags": 0,
                "sentences_with_hedging": 0,
                "sentences_with_correlation": 0,
                "sentences_with_negation_or_scope": 0,
            },
            "blocks": [],
            "sentences": [],
            "batch_plan": [],
        }
        write_json_atomic(work_dir / "manuscript_units.json", units_payload)
        write_json_atomic(
            work_dir / "style_and_term_diagnostics.json",
            {
                "schema_version": SCHEMA_VERSION,
                "case_id": manifest["case_id"],
                "parse_status": "failed",
                "case_status": "blocked",
                "target_genre": manifest["target_genre"],
                "spelling_recommendation": manifest["spelling"],
                "diagnostics": {
                    "hyphenation_and_compound_drift": [],
                    "acronym_candidates": [],
                    "acronym_anomalies": [],
                    "spelling_variants": {"US": [], "UK": []},
                    "spelling_mixed": False,
                },
                "hype_sentences": [],
                "chinglish_sentences": [],
                "grammar_sentences": [],
            },
        )
        return units_payload

    if fmt == "markdown":
        if src_path.suffix.lower() in (".xml", ".nxml", ".html", ".htm"):
            from case_bootstrap import _extract_xml_or_html_text
            raw_text = _extract_xml_or_html_text(src_path)
        else:
            raw_text, _, _ = read_text_with_meta(src_path)
        raw_blocks = _segment_markdown(raw_text)
    elif fmt == "latex":
        raw_text, _, _ = read_text_with_meta(src_path)
        raw_blocks = _segment_latex(raw_text)
    elif fmt == "docx":
        raw_blocks = _segment_docx(src_path)
    elif fmt == "pdf":
        raw_text, pdf_pages = _extract_pdf_text_with_meta(src_path)
        page_count = pdf_pages
        raw_blocks = _segment_plain_text(raw_text)
    elif fmt == "json":
        from case_bootstrap import _extract_json_manuscript_text
        obj = read_json(src_path)
        raw_text = _extract_json_manuscript_text(obj)
        if not raw_text:
            raw_text, _, _ = read_text_with_meta(src_path)
        raw_blocks = _segment_markdown(raw_text)
    else:
        raw_text, _, _ = read_text_with_meta(src_path)
        raw_blocks = _segment_plain_text(raw_text)

    style_cfg = load_style_profiles()
    profile = style_cfg["profiles"].get(manifest["target_genre"], style_cfg["profiles"]["unspecified_default_academic"])
    chinglish_patterns = style_cfg.get("chinglish_diagnostic_patterns", [])

    blocks_out: List[Dict[str, Any]] = []
    sentences_out: List[Dict[str, Any]] = []
    para_counter = 0

    for b_idx, blk in enumerate(raw_blocks):
        block_id = f"B{b_idx + 1:04d}"
        sent_ids: List[str] = []
        if blk["editable"] and blk["raw_text"].strip():
            para_counter += 1
            split_sents = split_academic_sentences(blk["raw_text"])
            for s_idx, item in enumerate(split_sents, start=1):
                stext = item["text"]
                sent_id = f"P{para_counter}_S{s_idx}"
                sent_ids.append(sent_id)
                defs, uses = extract_acronyms(stext)
                sentences_out.append(
                    {
                        "sent_id": sent_id,
                        "block_id": block_id,
                        "section_path": blk["section_path"],
                        "original": stext,
                        "trailing_ws": item["trailing_ws"],
                        "invariants": extract_invariants(stext),
                        "epistemic": classify_epistemic_strength(stext),
                        "causality": classify_causality(stext),
                        "negation_scope": extract_negation_scope(stext),
                        "hype_flags": detect_hype_phrases(stext, profile),
                        "chinglish_flags": detect_chinglish_cues(stext, chinglish_patterns),
                        "grammar_flags": detect_grammar_defects(stext),
                        "acronyms_defined": defs,
                        "acronyms_used": uses,
                        "spelling_variants": detect_spelling_variants(stext),
                    }
                )

        blocks_out.append(
            {
                "block_id": block_id,
                "block_type": blk["block_type"],
                "editable": bool(sent_ids),
                "section_path": blk["section_path"],
                "prefix": blk.get("prefix", ""),
                "suffix": blk.get("suffix", ""),
                "raw_text": blk["raw_text"],
                "sentence_ids": sent_ids,
                "docx_meta": blk.get("docx_meta"),
            }
        )

    diagnostics = _diagnose_terminology_drift(sentences_out)
    batch_plan = _build_batch_plan(
        sentences_out,
        work_dir,
        max_sents_per_batch=max_sents_per_batch,
        max_chars_per_batch=max_chars_per_batch,
    )

    parse_status = manifest.get("parse_status", "ok")
    case_status = manifest.get("case_status", "partial")
    if case_status == "completed":
        case_status = "partial"
    doc_structure = build_document_structure(
        source_format=fmt,
        encoding=enc,
        language_profile=manifest["language_profile"],
        blocks=blocks_out,
        sentences=sentences_out,
        page_count=page_count,
    )

    units_payload: Dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "case_id": manifest["case_id"],
        "parse_status": parse_status,
        "case_status": case_status,
        "missing_information": missing_information,
        "source_file": str(src_path),
        "source_format": fmt,
        "page_count": page_count,
        "target_genre": manifest["target_genre"],
        "polishing_mode": manifest["polishing_mode"],
        "language_profile": manifest["language_profile"],
        "document_structure": doc_structure,
        "stats": {
            "total_blocks": len(blocks_out),
            "editable_blocks": sum(1 for b in blocks_out if b["editable"]),
            "total_sentences": len(sentences_out),
            "total_batches": len(batch_plan),
            "page_count": page_count,
            "sentences_with_hype": sum(1 for s in sentences_out if s["hype_flags"]),
            "sentences_with_chinglish": sum(1 for s in sentences_out if s["chinglish_flags"]),
            "sentences_with_grammar_flags": sum(1 for s in sentences_out if s["grammar_flags"]),
            "sentences_with_hedging": sum(1 for s in sentences_out if s["epistemic"]["tier"] > 0),
            "sentences_with_correlation": sum(1 for s in sentences_out if s["causality"]["class"] in ("correlation", "mixed")),
            "sentences_with_negation_or_scope": sum(
                1 for s in sentences_out if s["negation_scope"]["has_negation"] or s["negation_scope"]["scope_families"]
            ),
        },
        "blocks": blocks_out,
        "sentences": sentences_out,
        "batch_plan": batch_plan,
    }

    write_json_atomic(work_dir / "manuscript_units.json", units_payload)
    write_json_atomic(
        work_dir / "style_and_term_diagnostics.json",
        {
            "schema_version": SCHEMA_VERSION,
            "case_id": manifest["case_id"],
            "target_genre": manifest["target_genre"],
            "spelling_recommendation": manifest["spelling"],
            "diagnostics": diagnostics,
            "hype_sentences": [
                {"sent_id": s["sent_id"], "flags": s["hype_flags"], "original": s["original"]}
                for s in sentences_out
                if s["hype_flags"]
            ],
            "chinglish_sentences": [
                {"sent_id": s["sent_id"], "flags": s["chinglish_flags"], "original": s["original"]}
                for s in sentences_out
                if s["chinglish_flags"]
            ],
            "grammar_sentences": [
                {"sent_id": s["sent_id"], "flags": s["grammar_flags"], "original": s["original"]}
                for s in sentences_out
                if s["grammar_flags"]
            ],
        },
    )
    return units_payload


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Segment source manuscript and extract baseline invariants.")
    parser.add_argument("--work-dir", default="/app/work", type=Path)
    parser.add_argument("--max-sents-per-batch", default=25, type=int)
    parser.add_argument("--max-chars-per-batch", default=4500, type=int)
    args = parser.parse_args(argv)
    units = segment_manuscript(args.work_dir, args.max_sents_per_batch, args.max_chars_per_batch)
    st = units["stats"]
    print(
        f"[segment] case_id={units['case_id']} sentences={st['total_sentences']} "
        f"batches={st['total_batches']} hype={st['sentences_with_hype']} chinglish={st['sentences_with_chinglish']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
