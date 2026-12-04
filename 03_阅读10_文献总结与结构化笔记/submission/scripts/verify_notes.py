#!/usr/bin/env python3
"""Stage 4: Deterministic Grounding, Alignment, Numeric & Consistency Auditor.

Verifies notes_draft.json strictly against paper_index.json across 5 axes:
1. Native Section Alignment (coverage, existence, exact native order, no placeholders)
2. Fine-Grained Anchor & Verbatim Quote Grounding (paragraph_id, page, section_id, quote match)
3. Numeric & Quantitative Grounding (numbers/percentages/scientific values appear in cited anchors)
4. Knowledge Item Deduplication, Acronym/Synonym Merging & Contradiction Detection
5. Validity Condition Linkage, Unreported Discipline (reported|not_reported|cannot_determine),
   Extraction-Limit Transparency, and Verification Mode Tagging (machine_checkable|human_review_required)

Emits verification_report.json and human/Agent-readable verification_report.md with exact JSON paths
and actionable repair hints.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

sys.dont_write_bytecode = True

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from common import (  # noqa: E402
    REPORTING_STATUSES,
    VERIFICATION_MODES,
    extract_numbers,
    is_strict_placeholder,
    normalize_for_quote_match,
    normalize_text,
    read_json,
    strip_punct_spaces,
    tokenize_multilingual,
    utc_now_iso,
    write_json,
    write_text_utf8,
)

POSITIVE_POLARITY_WORDS = {
    "increase", "increases", "increased", "increasing",
    "improve", "improves", "improved", "improving", "improvement",
    "higher", "enhance", "enhances", "enhanced", "outperform", "outperforms", "outperformed",
    "gain", "gains", "boost", "boosted", "significant", "supported", "accelerate", "accelerated",
    "提高", "提升", "增加", "增强", "优于", "显著改善", "上升",
}
NEGATIVE_POLARITY_WORDS = {
    "decrease", "decreases", "decreased", "decreasing",
    "degrade", "degrades", "degraded", "degrading", "degradation",
    "lower", "reduce", "reduces", "reduced", "reduction", "worse", "underperform",
    "drop", "drops", "dropped", "decline", "declined", "insignificant", "refuted", "inhibit", "inhibited",
    "降低", "下降", "减少", "恶化", "劣于", "抑制", "衰减",
}
ENTITY_STOPWORDS = {
    "the", "and", "for", "with", "that", "this", "from", "under", "into", "using", "based",
    "method", "model", "system", "study", "paper", "result", "results", "value", "values",
    "effect", "high", "low", "rate", "performance", "between", "during", "after", "before",
    "compared", "baseline", "show", "shows", "showed", "found", "observed", "achieved",
}

# Case-sensitive canonical unit equivalence map (keeps mM != mm, M != m, S != s strictly distinct!)
_UNIT_CANON_MAP: Dict[str, str] = {
    "°C": "C",
    "℃": "C",
    "C": "C",
    "um": "μm",
    "μm": "μm",
    "uM": "μM",
    "μM": "μM",
    "uL": "μL",
    "μL": "μL",
    "ug": "μg",
    "μg": "μg",
    "uA": "μA",
    "μA": "μA",
    "uF": "μF",
    "μF": "μF",
    "us": "μs",
    "μs": "μs",
    "umol": "μmol",
    "μmol": "μmol",
    "ml": "mL",
    "mL": "mL",
    "hr": "h",
    "hrs": "h",
    "hour": "h",
    "hours": "h",
    "h": "h",
    "sec": "s",
    "secs": "s",
    "s": "s",
    "min": "min",
    "mins": "min",
    "Ohm": "Ω",
    "Ω": "Ω",
    "kOhm": "kΩ",
    "kΩ": "kΩ",
    "MOhm": "MΩ",
    "MΩ": "MΩ",
    "cycle": "cycles",
    "cycles": "cycles",
    "token": "tokens",
    "tokens": "tokens",
    "sample": "samples",
    "samples": "samples",
    "epoch": "epochs",
    "epochs": "epochs",
    "step": "steps",
    "steps": "steps",
    "day": "days",
    "days": "days",
    "week": "weeks",
    "weeks": "weeks",
    "month": "months",
    "months": "months",
    "year": "years",
    "years": "years",
}


def _canonicalize_unit(unit: str) -> str:
    u = str(unit or "").strip()
    if not u:
        return ""
    return _UNIT_CANON_MAP.get(u, u)


def _units_compatible(u1: str, u2: str) -> bool:
    """Return True if either side is unitless or both units are case-sensitively equivalent (mM != mm)."""
    c1 = _canonicalize_unit(u1)
    c2 = _canonicalize_unit(u2)
    if not c1 or not c2:
        return True
    return c1 == c2


def _is_placeholder(val: Any) -> bool:
    """Delegate strictly to shared Tier-1 sentinel detector in common.py (zero false positives on real prose)."""
    return is_strict_placeholder(val)


def _tokenize_quote_for_verify(text: str) -> Tuple[List[str], bool]:
    """Tokenize quote using Latin words + contiguous CJK bigrams to prevent paraphrased CJK false passes."""
    s = normalize_for_quote_match(text)
    tokens: List[str] = []
    has_cjk = False
    for match in re.finditer(r"[a-z0-9]+(?:[._/-][a-z0-9]+)*|[\u4e00-\u9fff]+", s):
        tok = match.group(0)
        if re.match(r"^[\u4e00-\u9fff]+$", tok):
            has_cjk = True
            if len(tok) == 1:
                tokens.append(tok)
            else:
                tokens.extend(tok[i : i + 2] for i in range(len(tok) - 1))
        else:
            tokens.append(tok)
    return tokens, has_cjk


def _longest_contiguous_token_run(q_tokens: List[str], p_tokens: List[str]) -> int:
    """Compute longest contiguous token subsequence of q_tokens present in p_tokens."""
    if not q_tokens or not p_tokens:
        return 0
    best = 0
    p_len = len(p_tokens)
    q_len = len(q_tokens)
    positions: Dict[str, List[int]] = defaultdict(list)
    for idx, tok in enumerate(p_tokens):
        positions[tok].append(idx)

    for qi, qtok in enumerate(q_tokens):
        for pi in positions.get(qtok, ()):
            run = 1
            while (qi + run < q_len) and (pi + run < p_len) and (q_tokens[qi + run] == p_tokens[pi + run]):
                run += 1
            if run > best:
                best = run
                if best >= q_len:
                    return best
    return best


def match_quote_in_text(quote: str, source_text: str) -> Tuple[bool, str, float]:
    """Check whether evidence_quote is genuinely grounded in source_text.

    Enforces minimum quote length on exact_normalized (blocking 1-char 'a' false passes)
    and CJK bigram contiguous-run checks (blocking pure CJK paraphrases from scoring 1.0).
    Returns (matched, match_mode, score).
    """
    q_norm = normalize_for_quote_match(quote)
    s_norm = normalize_for_quote_match(source_text)
    if not q_norm or not s_norm:
        return False, "empty", 0.0

    q_compact = strip_punct_spaces(q_norm)
    s_compact = strip_punct_spaces(s_norm)

    # Reject trivially short snippets (e.g. 'a', '1', 'the') unless matching the entire source paragraph
    if len(q_compact) < 4 and q_norm != s_norm:
        return False, "too_short", 0.0

    # 1. Exact normalized substring match
    if q_norm in s_norm:
        return True, "exact_normalized", 1.0

    # 2. Ellipsis-segmented match (allow "..." or "…")
    if "..." in q_norm or "…" in q_norm:
        segs = [seg.strip() for seg in re.split(r"\.{3,}|…+", q_norm) if len(strip_punct_spaces(seg.strip())) >= 4]
        if segs:
            pos = 0
            all_found = True
            for seg in segs:
                idx = s_norm.find(seg, pos)
                if idx == -1:
                    all_found = False
                    break
                pos = idx + len(seg)
            if all_found:
                return True, "ellipsis_ordered", 0.95

    # 3. Punctuation/space stripped substring match (handles PDF spacing glitches)
    if len(q_compact) >= 8 and q_compact in s_compact:
        return True, "compact_alnum", 0.94

    # 4. Token/CJK-bigram overlap + contiguous run check (handles minor OCR / ligature noise)
    q_toks, has_cjk = _tokenize_quote_for_verify(q_norm)
    s_toks, _ = _tokenize_quote_for_verify(s_norm)
    if not q_toks or not s_toks:
        return False, "no_tokens", 0.0

    s_tok_set = set(s_toks)
    overlap_cnt = sum(1 for t in q_toks if t in s_tok_set)
    overlap_ratio = overlap_cnt / len(q_toks)
    max_run = _longest_contiguous_token_run(q_toks, s_toks)

    if has_cjk:
        min_required_run = min(len(q_toks), max(3, int(len(q_toks) * 0.45)))
        if overlap_ratio >= 0.84 and max_run >= min_required_run:
            return True, "fuzzy_cjk_bigram_contiguous", round(overlap_ratio, 3)
        return False, "mismatch", round(min(overlap_ratio, max_run / max(len(q_toks), 1)), 3)

    min_required_run = min(3, len(q_toks))
    if overlap_ratio >= 0.84 and max_run >= min_required_run:
        return True, "fuzzy_token_contiguous", round(overlap_ratio, 3)

    return False, "mismatch", round(overlap_ratio, 3)


def _find_best_paragraph_for_quote(
    quote: str,
    paragraphs: List[Dict[str, Any]],
    exclude_pid: str,
) -> Optional[Dict[str, Any]]:
    """Search other indexed paragraphs to give an actionable repair hint when a quote fails."""
    q_norm = normalize_for_quote_match(quote)
    if len(q_norm) < 8:
        return None
    for para in paragraphs:
        if para["paragraph_id"] == exclude_pid:
            continue
        ok, _, _ = match_quote_in_text(quote, para["text"])
        if ok:
            return para
    return None


def _number_matches_source(claim_num: Dict[str, Any], source_nums: List[Dict[str, Any]]) -> bool:
    """Check if a claimed numeric value AND its unit are supported by cited source paragraphs."""
    cval = float(claim_num["value"])
    cunit = str(claim_num.get("unit") or "")
    for sn in source_nums:
        sval = float(sn["value"])
        sunit = str(sn.get("unit") or "")
        tol = max(1e-12, 0.005 * max(abs(sval), abs(cval)))
        if abs(cval - sval) <= tol and _units_compatible(cunit, sunit):
            return True
        # Handle unitless decimal fraction <-> percentage (e.g., 0.924 vs 92.4%)
        # Guard against matching integer labels (1 from Fig. 1) or unit-bearing numbers (0.34 eV)
        if (
            claim_num.get("is_percent")
            and 0.0 < sval < 1.0
            and "." in str(sn.get("raw", ""))
            and not sunit
        ):
            if abs(cval - sval * 100.0) <= 0.15:
                return True
        if (
            sn.get("is_percent")
            and 0.0 < cval < 1.0
            and "." in str(claim_num.get("raw", ""))
            and not cunit
        ):
            if abs(cval * 100.0 - sval) <= 0.15:
                return True
    return False


def _is_significant_claim_number(num_obj: Dict[str, Any]) -> bool:
    """Decide whether a number in prose is a substantive quantitative claim worth auditing."""
    val = float(num_obj["value"])
    # Always audit decimals, scientific notation, percentages, or numbers with explicit units (incl. cycles/tokens)
    if num_obj.get("has_decimal_or_unit"):
        return True
    # Ignore small bare integers (e.g., "2 regimes", "3 steps", "1 baseline")
    if abs(val) < 10:
        return False
    # Skip 4-digit years ONLY when in explicit year/citation context (never silently drop 2000 cycles / 2048 tokens)
    if num_obj.get("is_year_context"):
        return False
    return True


def _normalize_term_key(term: str) -> str:
    s = normalize_text(term).lower()
    s = re.sub(r"[^0-9a-z\u4e00-\u9fff]+", " ", s).strip()
    return re.sub(r"\s+", " ", s)


def _polarity_of_text(text: str) -> Optional[str]:
    toks = set(tokenize_multilingual(text))
    raw_low = normalize_text(text).lower()
    pos_hit = any((w in toks) or (w in raw_low and "\u4e00" <= w[0] <= "\u9fff") for w in POSITIVE_POLARITY_WORDS)
    neg_hit = any((w in toks) or (w in raw_low and "\u4e00" <= w[0] <= "\u9fff") for w in NEGATIVE_POLARITY_WORDS)
    if pos_hit and not neg_hit:
        return "positive"
    if neg_hit and not pos_hit:
        return "negative"
    return None


def verify_notes(paper_index: Dict[str, Any], notes: Dict[str, Any]) -> Dict[str, Any]:
    """Run all 5 deterministic verification suites on notes against paper_index."""
    issues: List[Dict[str, Any]] = []

    def add_issue(
        severity: str,
        suite: str,
        code: str,
        json_path: str,
        message: str,
        suggested_fix: str,
    ) -> None:
        issues.append(
            {
                "severity": severity,
                "suite": suite,
                "code": code,
                "json_path": json_path,
                "message": message,
                "suggested_fix": suggested_fix,
            }
        )

    documents = paper_index.get("documents", [])
    sections = paper_index.get("sections", [])
    paragraphs = paper_index.get("paragraphs", [])
    figures_tables = paper_index.get("figures_and_tables", [])
    diag = paper_index.get("diagnostics", {})

    doc_by_id = {d["doc_id"]: d for d in documents}
    sec_by_id = {s["section_id"]: s for s in sections}
    para_by_id = {p["paragraph_id"]: p for p in paragraphs}
    child_parent_ids = {s.get("parent_section_id") for s in sections if s.get("parent_section_id")}

    def _is_heading_only_parent(sec: Dict[str, Any]) -> bool:
        if sec["section_id"] not in child_parent_ids:
            return False
        pids = sec.get("paragraph_ids") or []
        return all(para_by_id.get(pid, {}).get("is_heading", False) for pid in pids)

    visual_by_label: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for ft in figures_tables:
        key = re.sub(r"\s+", " ", ft["visual_id"].lower().replace("figure", "fig."))
        visual_by_label[key].append(ft)

    # ------------------------------------------------------------------
    # SUITE A: Native Section Alignment
    # ------------------------------------------------------------------
    required_roles = {"abstract", "body", "limitations", "conclusion"}
    candidate_native_secs = [s for s in sections if s.get("section_role") in required_roles]
    if not candidate_native_secs:
        candidate_native_secs = [s for s in sections if s.get("section_role") != "references" and s.get("paragraph_ids")]

    heading_only_parent_secs = [s for s in candidate_native_secs if _is_heading_only_parent(s)]
    required_native_secs = [s for s in candidate_native_secs if not _is_heading_only_parent(s)]

    required_sec_ids = [s["section_id"] for s in required_native_secs]
    sec_order_map = {s["section_id"]: idx for idx, s in enumerate(sections)}

    note_secs = notes.get("section_summaries") or []
    seen_note_sec_ids: List[str] = []
    valid_order_indices: List[int] = []
    covered_required = set()

    for idx, ns in enumerate(note_secs):
        path = f"section_summaries[{idx}]"
        sid = str(ns.get("section_id") or "").strip()
        if sid not in sec_by_id:
            add_issue(
                "ERROR",
                "section_alignment",
                "FABRICATED_SECTION_ID",
                f"{path}.section_id",
                f"Section ID '{sid}' does not exist in paper_index.json.",
                "Use exact section_id values from paper_index.json / reading_outline.md.",
            )
            continue

        if sid in seen_note_sec_ids:
            add_issue(
                "ERROR",
                "section_alignment",
                "DUPLICATE_SECTION_SUMMARY",
                f"{path}.section_id",
                f"Section '{sid}' appears multiple times in section_summaries.",
                "Merge duplicate entries so each native section appears once.",
            )
        seen_note_sec_ids.append(sid)
        if sid in required_sec_ids:
            covered_required.add(sid)

        order_idx = sec_order_map[sid]
        if valid_order_indices and order_idx < valid_order_indices[-1]:
            add_issue(
                "ERROR",
                "section_alignment",
                "SECTION_ORDER_VIOLATION",
                f"{path}.section_id",
                f"Section '{sid}' (native order #{order_idx}) appears out of native paper order.",
                "Reorder section_summaries to match the exact section order in paper_index.json.",
            )
        valid_order_indices.append(order_idx)

        native_sec = sec_by_id[sid]
        sec_doc = doc_by_id.get(native_sec.get("doc_id", ""), {})
        sec_is_paginated = bool(sec_doc.get("is_paginated", native_sec.get("page_start") is not None))
        ntitle = normalize_text(str(ns.get("native_title") or ""))
        expected_title = normalize_text(str(native_sec.get("title") or ""))
        expected_raw = normalize_text(str(native_sec.get("raw_heading") or ""))
        if ntitle and ntitle.lower() not in {expected_title.lower(), expected_raw.lower()}:
            add_issue(
                "WARNING",
                "section_alignment",
                "SECTION_TITLE_DRIFT",
                f"{path}.native_title",
                f"Section title '{ntitle}' differs from native heading '{expected_raw}'.",
                f"Restore exact native title '{expected_title}'.",
            )

        # Page range validity check (respecting non-PDF page=null)
        ps = ns.get("page_start")
        pe = ns.get("page_end")
        if not sec_is_paginated:
            if ps is not None or pe is not None:
                add_issue(
                    "ERROR",
                    "page_range_validity",
                    "INVALID_PAGE_RANGE",
                    path,
                    f"Non-paginated section '{sid}' has fabricated page_start={ps}/page_end={pe}; must be null.",
                    "Set page_start and page_end to null for non-paginated formats (.md/.txt/.tex/.html/.docx/.json).",
                )
        else:
            doc_pg_cnt = sec_doc.get("page_count")
            bad_types = (
                isinstance(ps, bool)
                or isinstance(pe, bool)
                or not isinstance(ps, int)
                or not isinstance(pe, int)
            )
            if bad_types or ps < 1 or pe < ps or (isinstance(doc_pg_cnt, int) and doc_pg_cnt > 0 and pe > doc_pg_cnt):
                add_issue(
                    "ERROR",
                    "page_range_validity",
                    "INVALID_PAGE_RANGE",
                    path,
                    f"Section '{sid}' has invalid page range {ps}-{pe} (indexed: {native_sec.get('page_start')}-{native_sec.get('page_end')}, doc pages: {doc_pg_cnt}).",
                    f"Set page_start={native_sec.get('page_start')} and page_end={native_sec.get('page_end')}.",
                )

        if _is_placeholder(ns.get("purpose")) or _is_placeholder(ns.get("core_argument_and_methods")):
            add_issue(
                "ERROR",
                "section_alignment",
                "EMPTY_SECTION_SUMMARY",
                path,
                f"Section '{sid}' still has empty or placeholder purpose/core_argument_and_methods.",
                f"Read sections_text/{sid}.txt and fill grounded summary content.",
            )

        # Audit the 4 remaining section_summaries scaffold fields for placeholder leaks
        for sec_field in (
            "key_evidence_and_results",
            "transition_from_previous",
            "transition_to_next",
            "conditions_and_caveats",
        ):
            if _is_placeholder(ns.get(sec_field)):
                add_issue(
                    "ERROR",
                    "placeholder_discipline",
                    "PLACEHOLDER_LEAK",
                    f"{path}.{sec_field}",
                    f"Section '{sid}' field '{sec_field}' is blank or still contains a placeholder sentinel.",
                    f"Replace '{sec_field}' with grounded content (or explicit 'not_applicable' / 'Opening section' / 'Closing section').",
                )

        if ns.get("verification_mode") not in VERIFICATION_MODES:
            add_issue(
                "ERROR",
                "discipline_and_completeness",
                "INVALID_VERIFICATION_MODE",
                f"{path}.verification_mode",
                f"Invalid verification_mode '{ns.get('verification_mode')}' in section '{sid}'.",
                "Set verification_mode to 'machine_checkable' or 'human_review_required'.",
            )

    for req_sec in required_native_secs:
        if req_sec["section_id"] not in covered_required:
            pg_desc = f"p.{req_sec['page_start']}" if req_sec.get("page_start") is not None else "unpaginated"
            add_issue(
                "ERROR",
                "section_alignment",
                "MISSING_NATIVE_SECTION",
                "section_summaries",
                f"Required native section '{req_sec['section_id']}' ('{req_sec['raw_heading']}', {pg_desc}) is missing from section_summaries.",
                f"Add a grounded summary entry for '{req_sec['section_id']}' in its exact native order.",
            )

    # Heading-only parent sections (e.g. '2 Methods' immediately followed by '2.1 Materials') downgrade to WARNING
    for hp_sec in heading_only_parent_secs:
        if hp_sec["section_id"] not in seen_note_sec_ids:
            add_issue(
                "WARNING",
                "section_alignment",
                "MISSING_HEADING_ONLY_PARENT_SECTION",
                "section_summaries",
                f"Heading-only parent section '{hp_sec['section_id']}' ('{hp_sec['raw_heading']}') has no body paragraphs of its own and was omitted from section_summaries.",
                "Optional: add a brief framing summary for this parent container section, or rely on its child subsections.",
            )

    sections_in_order = not any(i["code"] == "SECTION_ORDER_VIOLATION" for i in issues)
    section_coverage_ratio = (
        round(len(covered_required) / len(required_native_secs), 4) if required_native_secs else 1.0
    )

    # ------------------------------------------------------------------
    # SUITE B: Anchor & Verbatim Quote Grounding Helper
    # ------------------------------------------------------------------
    total_anchors = 0
    valid_anchors = 0
    quote_grounded_anchors = 0
    machine_checkable_count = 0
    human_review_count = 0

    def _count_vmode(vmode: Any) -> None:
        nonlocal machine_checkable_count, human_review_count
        if vmode == "machine_checkable":
            machine_checkable_count += 1
        elif vmode == "human_review_required":
            human_review_count += 1

    def _audit_anchors(
        anchors: Any,
        owner_path: str,
        required: bool,
        owner_vmode: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """Validate a list of anchors and return resolved source paragraphs for numeric checks."""
        nonlocal total_anchors, valid_anchors, quote_grounded_anchors
        resolved_paras: List[Dict[str, Any]] = []

        if not isinstance(anchors, list) or len(anchors) == 0:
            if required:
                add_issue(
                    "ERROR",
                    "anchor_grounding",
                    "MISSING_ANCHOR",
                    f"{owner_path}.anchors",
                    f"Required provenance anchor is missing at '{owner_path}'.",
                    "Add at least one anchor with valid paragraph_id, section_id, page, and verbatim evidence_quote.",
                )
            return resolved_paras

        for a_idx, anc in enumerate(anchors):
            total_anchors += 1
            a_path = f"{owner_path}.anchors[{a_idx}]"
            if not isinstance(anc, dict):
                add_issue(
                    "ERROR",
                    "anchor_grounding",
                    "MALFORMED_ANCHOR",
                    a_path,
                    "Anchor entry must be a JSON object.",
                    "Use object format {section_id, page, paragraph_id, evidence_quote}.",
                )
                continue

            pid = str(anc.get("paragraph_id") or "").strip()
            para = para_by_id.get(pid)
            if para is None:
                add_issue(
                    "ERROR",
                    "anchor_grounding",
                    "INVALID_PARAGRAPH_ID",
                    f"{a_path}.paragraph_id",
                    f"Anchor paragraph_id '{pid}' does not exist in paper_index.json.",
                    "Copy the exact [pX_bYYY] paragraph_id from sections_text/*.txt or paper_index.json.",
                )
                continue

            resolved_paras.append(para)
            anchor_ok = True

            # Page check (strictly enforces page=null for non-paginated docs and exact integer page for PDFs)
            anc_page = anc.get("page")
            expected_page = para.get("page")
            page_bad = (
                isinstance(anc_page, bool)
                or anc_page != expected_page
            )
            if page_bad:
                anchor_ok = False
                if expected_page is None:
                    add_issue(
                        "ERROR",
                        "page_range_validity",
                        "WRONG_PAGE_NUMBER",
                        f"{a_path}.page",
                        f"Anchor page '{anc_page}' is fabricated for non-paginated paragraph '{pid}' (expected null).",
                        "Set page to null for non-paginated formats (.md/.txt/.tex/.html/.docx/.json).",
                    )
                else:
                    add_issue(
                        "ERROR",
                        "page_range_validity",
                        "WRONG_PAGE_NUMBER",
                        f"{a_path}.page",
                        f"Anchor page '{anc_page}' does not match indexed page {expected_page} for paragraph '{pid}'.",
                        f"Update page to {expected_page}.",
                    )

            # Section check (allow exact section or its direct parent section)
            anc_sec = str(anc.get("section_id") or "").strip()
            para_sec = para["section_id"]
            parent_sec = sec_by_id.get(para_sec, {}).get("parent_section_id")
            if anc_sec and anc_sec not in {para_sec, parent_sec}:
                anchor_ok = False
                add_issue(
                    "ERROR",
                    "anchor_grounding",
                    "WRONG_SECTION_ID",
                    f"{a_path}.section_id",
                    f"Anchor section_id '{anc_sec}' does not match paragraph '{pid}' section '{para_sec}'.",
                    f"Update section_id to '{para_sec}'.",
                )
            elif not anc_sec:
                anchor_ok = False
                add_issue(
                    "ERROR",
                    "anchor_grounding",
                    "MISSING_SECTION_ID",
                    f"{a_path}.section_id",
                    f"Anchor at '{a_path}' is missing section_id.",
                    f"Set section_id to '{para_sec}'.",
                )

            # Doc ID check if provided
            anc_doc = str(anc.get("doc_id") or "").strip()
            if anc_doc and anc_doc != para["doc_id"]:
                anchor_ok = False
                add_issue(
                    "ERROR",
                    "anchor_grounding",
                    "WRONG_DOC_ID",
                    f"{a_path}.doc_id",
                    f"Anchor doc_id '{anc_doc}' does not match paragraph doc_id '{para['doc_id']}'.",
                    f"Update doc_id to '{para['doc_id']}'.",
                )

            # OCR verification_mode guard
            if para.get("extraction_source") == "ocr" and owner_vmode != "human_review_required":
                add_issue(
                    "WARNING",
                    "discipline_and_completeness",
                    "OCR_REQUIRES_HUMAN_REVIEW",
                    owner_path,
                    f"Anchor '{pid}' comes from OCR-extracted text, so owner should be marked human_review_required.",
                    "Set verification_mode to 'human_review_required' and verify numbers against original PDF image.",
                )

            # Optional visual refs check
            for ref_key in ("figure_id", "table_id", "equation_id"):
                ref_val = str(anc.get(ref_key) or "").strip()
                if ref_val:
                    norm_rv = re.sub(r"\s+", " ", ref_val.lower().replace("figure", "fig."))
                    in_para = norm_rv in normalize_for_quote_match(para["text"])
                    in_vis = norm_rv in visual_by_label
                    if in_vis:
                        for vrec in visual_by_label[norm_rv]:
                            vpara = para_by_id.get(vrec["paragraph_id"])
                            if vpara and vpara not in resolved_paras:
                                resolved_paras.append(vpara)
                    if not in_para and not in_vis:
                        add_issue(
                            "WARNING",
                            "anchor_grounding",
                            "VISUAL_REF_MISMATCH",
                            f"{a_path}.{ref_key}",
                            f"Referenced '{ref_val}' was not found in paragraph '{pid}' or extracted captions.",
                            "Verify the figure/table/equation label or record the visual gap in uncertainty_and_conflicts.",
                        )

            # Verbatim evidence_quote check
            quote = str(anc.get("evidence_quote") or "").strip()
            if not quote:
                anchor_ok = False
                add_issue(
                    "ERROR",
                    "anchor_grounding",
                    "EMPTY_EVIDENCE_QUOTE",
                    f"{a_path}.evidence_quote",
                    f"Anchor '{pid}' has an empty evidence_quote.",
                    "Copy a short verbatim phrase (8-30 words) directly from the cited paragraph.",
                )
            else:
                matched, _, overlap_score = match_quote_in_text(quote, para["text"])
                if matched:
                    quote_grounded_anchors += 1
                else:
                    anchor_ok = False
                    alt = _find_best_paragraph_for_quote(quote, paragraphs, exclude_pid=pid)
                    if alt is not None:
                        hint = (
                            f"Quote was NOT in '{pid}' (p.{para['page']}), but matched paragraph "
                            f"'{alt['paragraph_id']}' (p.{alt['page']}, section '{alt['section_id']}'). Update the anchor."
                        )
                    else:
                        hint = f"Replace evidence_quote with exact verbatim text from paragraph '{pid}'."
                    add_issue(
                        "ERROR",
                        "anchor_grounding",
                        "QUOTE_NOT_GROUNDED",
                        f"{a_path}.evidence_quote",
                        f"Evidence quote does not match paragraph '{pid}' (token overlap={overlap_score}). Quote: '{quote[:90]}'",
                        hint,
                    )

            if anchor_ok:
                valid_anchors += 1

        return resolved_paras

    # ------------------------------------------------------------------
    # SUITE C: Numeric Grounding Helper
    # ------------------------------------------------------------------
    numeric_claims_checked = 0
    numeric_claims_grounded = 0

    def _audit_numbers(claim_text: str, cited_paras: List[Dict[str, Any]], json_path: str) -> None:
        nonlocal numeric_claims_checked, numeric_claims_grounded
        if not claim_text or not cited_paras:
            return
        claim_nums = [
            n for n in extract_numbers(claim_text, ignore_structural_labels=True) if _is_significant_claim_number(n)
        ]
        if not claim_nums:
            return
        source_nums: List[Dict[str, Any]] = []
        for p in cited_paras:
            source_nums.extend(extract_numbers(p["text"], ignore_structural_labels=True))

        seen_raw = set()
        for cn in claim_nums:
            if cn["raw"] in seen_raw:
                continue
            seen_raw.add(cn["raw"])
            numeric_claims_checked += 1
            if _number_matches_source(cn, source_nums):
                numeric_claims_grounded += 1
            else:
                src_sample = ", ".join(sorted({sn["raw"] for sn in source_nums})[:10]) or "(no numbers in cited paragraphs)"
                add_issue(
                    "ERROR",
                    "numeric_consistency",
                    "UNGROUNDED_NUMBER",
                    json_path,
                    f"Claimed number '{cn['raw']}' was not found in cited anchor paragraph(s) "
                    f"{[p['paragraph_id'] for p in cited_paras]}. Numbers in cited source: {src_sample}.",
                    "Verify the exact figure/statistic in the cited paragraph or add the paragraph containing this number as an anchor.",
                )

    # Audit section_summaries anchors + numbers
    for idx, ns in enumerate(note_secs):
        path = f"section_summaries[{idx}]"
        _count_vmode(ns.get("verification_mode"))
        sid = str(ns.get("section_id") or "").strip()
        is_hp = sid in sec_by_id and _is_heading_only_parent(sec_by_id[sid])
        if is_hp and not ns.get("anchors"):
            add_issue(
                "WARNING",
                "anchor_grounding",
                "HEADING_ONLY_PARENT_NO_ANCHOR",
                f"{path}.anchors",
                f"Heading-only parent section '{sid}' has no anchors (downgraded to WARNING).",
                "Optional: cite the parent heading or a representative child paragraph.",
            )
            cited_paras = []
        else:
            cited_paras = _audit_anchors(ns.get("anchors"), path, required=True, owner_vmode=ns.get("verification_mode"))
        ev_text = str(ns.get("key_evidence_and_results") or "")
        if not _is_placeholder(ev_text):
            _audit_numbers(ev_text, cited_paras, f"{path}.key_evidence_and_results")

    # ------------------------------------------------------------------
    # Audit paper_card fields (Completeness, Unreported Discipline, Anchors, Numbers)
    # ------------------------------------------------------------------
    paper_card = notes.get("paper_card") or {}
    if not isinstance(paper_card, dict) or not paper_card:
        add_issue(
            "ERROR",
            "discipline_and_completeness",
            "MISSING_PAPER_CARD",
            "paper_card",
            "paper_card is missing or empty.",
            "Populate all standardized comparable Paper Card fields from the scaffold.",
        )

    numeric_card_fields = {
        "key_quantitative_findings",
        "datasets_materials_and_samples",
        "baselines_and_evaluation_metrics",
        "methods_and_experimental_setup",
    }

    for fkey, fobj in (paper_card.items() if isinstance(paper_card, dict) else []):
        fpath = f"paper_card.{fkey}"
        if not isinstance(fobj, dict):
            add_issue(
                "ERROR",
                "discipline_and_completeness",
                "MALFORMED_CARD_FIELD",
                fpath,
                f"Paper Card field '{fkey}' must be an object with value, reporting_status, verification_mode, and anchors.",
                "Use the structured object format generated by init_notes_scaffold.py.",
            )
            continue

        rstat = fobj.get("reporting_status")
        vmode = fobj.get("verification_mode")
        val = fobj.get("value")
        reason = str(fobj.get("reason_if_unreported") or "").strip()

        if rstat not in REPORTING_STATUSES:
            add_issue(
                "ERROR",
                "discipline_and_completeness",
                "INVALID_REPORTING_STATUS",
                f"{fpath}.reporting_status",
                f"Invalid reporting_status '{rstat}' on paper_card.{fkey}.",
                "Set reporting_status to 'reported', 'not_reported', or 'cannot_determine'.",
            )
            continue

        if vmode not in VERIFICATION_MODES:
            add_issue(
                "ERROR",
                "discipline_and_completeness",
                "INVALID_VERIFICATION_MODE",
                f"{fpath}.verification_mode",
                f"Invalid verification_mode '{vmode}' on paper_card.{fkey}.",
                "Set verification_mode to 'machine_checkable' or 'human_review_required'.",
            )
        else:
            _count_vmode(vmode)

        if rstat == "reported":
            if _is_placeholder(val):
                add_issue(
                    "ERROR",
                    "discipline_and_completeness",
                    "EMPTY_REPORTED_FIELD",
                    f"{fpath}.value",
                    f"paper_card.{fkey} is marked 'reported' but value is blank or still a placeholder sentinel.",
                    "Fill grounded value from source text, or change reporting_status to 'not_reported'/'cannot_determine' with searched scope.",
                )
            if reason and _is_placeholder(reason):
                add_issue(
                    "ERROR",
                    "placeholder_discipline",
                    "PLACEHOLDER_LEAK",
                    f"{fpath}.reason_if_unreported",
                    f"paper_card.{fkey}.reason_if_unreported contains a placeholder sentinel.",
                    "Clear reason_if_unreported when reporting_status is 'reported'.",
                )
            cited = _audit_anchors(fobj.get("anchors"), fpath, required=True, owner_vmode=vmode)
            if fkey in numeric_card_fields and not _is_placeholder(val):
                _audit_numbers(str(val), cited, f"{fpath}.value")
        else:
            # not_reported or cannot_determine must explain searched scope/reason
            if not reason or _is_placeholder(reason):
                add_issue(
                    "ERROR",
                    "discipline_and_completeness",
                    "MISSING_UNREPORTED_REASON",
                    f"{fpath}.reason_if_unreported",
                    f"paper_card.{fkey} is marked '{rstat}' without a concrete searched scope/reason in reason_if_unreported.",
                    "Explain what sections/pages were checked and why the field is unreported or cannot be determined.",
                )
            # Audit any optional supporting anchors if provided (e.g. pointing to a conflicting passage)
            if fobj.get("anchors"):
                _audit_anchors(fobj.get("anchors"), fpath, required=False, owner_vmode=vmode)

    # ------------------------------------------------------------------
    # Audit condition_boundaries ("留得住")
    # ------------------------------------------------------------------
    cond_boundaries = notes.get("condition_boundaries") or []
    has_reported_findings = (
        isinstance(paper_card, dict)
        and (
            (isinstance(paper_card.get("key_quantitative_findings"), dict) and paper_card["key_quantitative_findings"].get("reporting_status") == "reported")
            or (isinstance(paper_card.get("main_conclusions"), dict) and paper_card["main_conclusions"].get("reporting_status") == "reported")
        )
    )
    if has_reported_findings and not cond_boundaries:
        add_issue(
            "ERROR",
            "discipline_and_completeness",
            "MISSING_CONDITION_BOUNDARIES",
            "condition_boundaries",
            "Paper has reported findings/conclusions, but condition_boundaries ledger is empty.",
            "Record the enabling conditions/premises for each major finding (or mark condition_type='not_specified' with reporting_status='not_reported').",
        )

    for idx, cb in enumerate(cond_boundaries):
        cpath = f"condition_boundaries[{idx}]"
        if not isinstance(cb, dict):
            continue
        rstat = cb.get("reporting_status", "reported")
        vmode = cb.get("verification_mode")
        ctype = str(cb.get("condition_type") or "").strip()

        if rstat not in REPORTING_STATUSES:
            add_issue(
                "ERROR",
                "discipline_and_completeness",
                "INVALID_REPORTING_STATUS",
                f"{cpath}.reporting_status",
                f"Invalid reporting_status '{rstat}'.",
                "Use 'reported', 'not_reported', or 'cannot_determine'.",
            )
        if vmode not in VERIFICATION_MODES:
            add_issue(
                "ERROR",
                "discipline_and_completeness",
                "INVALID_VERIFICATION_MODE",
                f"{cpath}.verification_mode",
                f"Invalid verification_mode '{vmode}'.",
                "Use 'machine_checkable' or 'human_review_required'.",
            )
        else:
            _count_vmode(vmode)

        if _is_placeholder(cb.get("claim_ref")):
            add_issue(
                "ERROR",
                "placeholder_discipline",
                "PLACEHOLDER_LEAK",
                f"{cpath}.claim_ref",
                "Condition boundary entry has blank or placeholder claim_ref.",
                "Provide a concise reference to the quantitative finding or conclusion.",
            )

        if _is_placeholder(cb.get("finding_statement")):
            add_issue(
                "ERROR",
                "discipline_and_completeness",
                "INCOMPLETE_CONDITION_BOUNDARY",
                f"{cpath}.finding_statement",
                "Condition boundary entry is missing a concrete finding_statement.",
                "Fill the finding/conclusion statement linked to this validity condition.",
            )

        if _is_placeholder(cb.get("failure_or_exclusion_regime")):
            add_issue(
                "ERROR",
                "placeholder_discipline",
                "PLACEHOLDER_LEAK",
                f"{cpath}.failure_or_exclusion_regime",
                "Condition boundary entry has blank or placeholder failure_or_exclusion_regime.",
                "Record the failure/exclusion regime or explicitly state 'not_reported in source'.",
            )

        cb_reason = str(cb.get("reason_if_unreported") or "").strip()
        if ctype == "not_specified" or rstat in {"not_reported", "cannot_determine"}:
            if not cb_reason or _is_placeholder(cb_reason):
                add_issue(
                    "ERROR",
                    "discipline_and_completeness",
                    "MISSING_UNREPORTED_REASON",
                    f"{cpath}.reason_if_unreported",
                    "Condition boundary marked not_specified/not_reported without concrete searched scope explanation.",
                    "Fill reason_if_unreported with the sections checked.",
                )
            if cb.get("anchors"):
                _audit_anchors(cb.get("anchors"), cpath, required=False, owner_vmode=vmode)
        else:
            if cb_reason and _is_placeholder(cb_reason):
                add_issue(
                    "ERROR",
                    "placeholder_discipline",
                    "PLACEHOLDER_LEAK",
                    f"{cpath}.reason_if_unreported",
                    "Condition boundary reason_if_unreported contains a placeholder sentinel.",
                    "Clear reason_if_unreported when reporting_status is 'reported'.",
                )
            if _is_placeholder(cb.get("enabling_conditions")):
                add_issue(
                    "ERROR",
                    "discipline_and_completeness",
                    "INCOMPLETE_CONDITION_BOUNDARY",
                    f"{cpath}.enabling_conditions",
                    "Condition boundary is missing enabling_conditions.",
                    "Specify the exact premises/conditions making the finding hold, or set condition_type='not_specified'.",
                )
            cited = _audit_anchors(cb.get("anchors"), cpath, required=True, owner_vmode=vmode)
            combined_cb_txt = f"{cb.get('finding_statement', '')} {cb.get('enabling_conditions', '')}"
            if not _is_placeholder(cb.get("enabling_conditions")):
                _audit_numbers(combined_cb_txt, cited, cpath)

    # ------------------------------------------------------------------
    # SUITE D: Knowledge Items — Grounding, Deduplication, Acronym Merging & Contradictions
    # ------------------------------------------------------------------
    knowledge_items = notes.get("knowledge_items") or []
    seen_item_ids: Set[str] = set()
    seen_canonical_keys: Dict[str, str] = {}

    # Build acronym equivalence clusters from paper_index.json
    alias_to_cluster: Dict[str, str] = {}
    for acr_rec in paper_index.get("acronyms", []):
        cluster_key = _normalize_term_key(acr_rec["acronym"])
        for form in [acr_rec["acronym"], acr_rec["canonical_expansion"]] + list(acr_rec.get("aliases", [])):
            nk = _normalize_term_key(form)
            if nk:
                alias_to_cluster[nk] = cluster_key

    # Track which cluster / alias belongs to which item_id
    cluster_owner: Dict[str, Tuple[str, str]] = {}
    alias_owner: Dict[str, Tuple[str, str]] = {}
    duplicate_splits_found = 0
    potential_contradictions_found = 0

    item_profiles: List[Dict[str, Any]] = []

    for idx, ki in enumerate(knowledge_items):
        kpath = f"knowledge_items[{idx}]"
        if not isinstance(ki, dict):
            continue
        iid = str(ki.get("item_id") or f"ki_{idx+1:02d}").strip()
        if iid in seen_item_ids:
            add_issue(
                "ERROR",
                "knowledge_consistency",
                "DUPLICATE_ITEM_ID",
                f"{kpath}.item_id",
                f"Duplicate knowledge item_id '{iid}'.",
                "Assign a unique item_id to every knowledge item.",
            )
        seen_item_ids.add(iid)

        vmode = ki.get("verification_mode")
        if vmode not in VERIFICATION_MODES:
            add_issue(
                "ERROR",
                "discipline_and_completeness",
                "INVALID_VERIFICATION_MODE",
                f"{kpath}.verification_mode",
                f"Invalid verification_mode '{vmode}' on knowledge item '{iid}'.",
                "Set verification_mode to 'machine_checkable' or 'human_review_required'.",
            )
        else:
            _count_vmode(vmode)

        term = str(ki.get("canonical_term") or "").strip()
        summary = str(ki.get("summary") or "").strip()
        if _is_placeholder(term) or _is_placeholder(summary):
            add_issue(
                "ERROR",
                "knowledge_consistency",
                "EMPTY_KNOWLEDGE_ITEM",
                kpath,
                f"Knowledge item '{iid}' has blank or placeholder canonical_term/summary.",
                "Fill a concrete grounded canonical_term and reusable summary.",
            )
        if _is_placeholder(ki.get("conditions_of_validity")):
            add_issue(
                "ERROR",
                "placeholder_discipline",
                "PLACEHOLDER_LEAK",
                f"{kpath}.conditions_of_validity",
                f"Knowledge item '{iid}' has blank or placeholder conditions_of_validity.",
                "State the conditions/scope under which this item holds (or 'not_specified in source').",
            )

        cited = _audit_anchors(ki.get("anchors"), kpath, required=True, owner_vmode=vmode)
        qvals = str(ki.get("quantitative_values") or "").strip()
        if qvals and not _is_placeholder(qvals):
            _audit_numbers(qvals, cited, f"{kpath}.quantitative_values")
        elif ki.get("item_type") in {"finding", "metric", "variable"} and not _is_placeholder(summary):
            _audit_numbers(summary, cited, f"{kpath}.summary")

        # Exact canonical term duplicate check
        tkey = _normalize_term_key(term)
        if tkey:
            if tkey in seen_canonical_keys:
                duplicate_splits_found += 1
                add_issue(
                    "ERROR",
                    "knowledge_consistency",
                    "DUPLICATE_CANONICAL_TERM",
                    f"{kpath}.canonical_term",
                    f"Canonical term '{term}' duplicates existing item '{seen_canonical_keys[tkey]}'.",
                    "Merge duplicate items into a single canonical knowledge item.",
                )
            else:
                seen_canonical_keys[tkey] = iid

        # Acronym / alias equivalence cluster check (WARNING rather than hard ERROR to support polysemous acronyms like RT)
        aliases = [str(a).strip() for a in (ki.get("aliases") or []) if str(a).strip()]
        all_forms = [term] + aliases
        matched_clusters = set()
        for form in all_forms:
            fk = _normalize_term_key(form)
            if not fk:
                continue
            if fk in alias_to_cluster:
                matched_clusters.add(alias_to_cluster[fk])
            # Direct alias overlap with another item's canonical_term or alias
            if fk in alias_owner and alias_owner[fk][0] != iid:
                other_id, other_term = alias_owner[fk]
                duplicate_splits_found += 1
                add_issue(
                    "WARNING",
                    "knowledge_consistency",
                    "ACRONYM_SYNONYM_SPLIT",
                    f"{kpath}.canonical_term",
                    f"Item '{iid}' ('{term}') overlaps alias/term '{form}' already owned by '{other_id}' ('{other_term}').",
                    f"Merge '{iid}' and '{other_id}' into one canonical item unless '{form}' is genuinely polysemous.",
                )
            else:
                alias_owner[fk] = (iid, term)

        for ckey in matched_clusters:
            if ckey in cluster_owner and cluster_owner[ckey][0] != iid:
                other_id, other_term = cluster_owner[ckey]
                duplicate_splits_found += 1
                add_issue(
                    "WARNING",
                    "knowledge_consistency",
                    "ACRONYM_SYNONYM_SPLIT",
                    f"{kpath}.canonical_term",
                    f"Item '{iid}' ('{term}') and item '{other_id}' ('{other_term}') share acronym cluster '{ckey}' detected in the paper.",
                    f"Merge '{iid}' and '{other_id}' if identical, or keep separate with disambiguating canonical terms if polysemous.",
                )
            else:
                cluster_owner[ckey] = (iid, term)

        # Build profile for pairwise near-duplicate & contradiction checks
        term_toks = {t for t in tokenize_multilingual(term) if len(t) > 1 and t not in ENTITY_STOPWORDS}
        sum_toks = {t for t in tokenize_multilingual(summary) if len(t) > 2 and t not in ENTITY_STOPWORDS}
        item_profiles.append(
            {
                "index": idx,
                "item_id": iid,
                "item_type": str(ki.get("item_type") or ""),
                "canonical_term": term,
                "term_tokens": term_toks,
                "summary_tokens": sum_toks,
                "polarity": _polarity_of_text(summary),
                "conditions_key": _normalize_term_key(str(ki.get("conditions_of_validity") or "")),
            }
        )

    # Pairwise near-duplicate & potential contradiction checks
    for i in range(len(item_profiles)):
        for j in range(i + 1, len(item_profiles)):
            a = item_profiles[i]
            b = item_profiles[j]
            if a["term_tokens"] and b["term_tokens"] and a["item_type"] == b["item_type"]:
                inter = len(a["term_tokens"] & b["term_tokens"])
                union = len(a["term_tokens"] | b["term_tokens"])
                jacc = inter / max(union, 1)
                if jacc >= 0.78 and _normalize_term_key(a["canonical_term"]) != _normalize_term_key(b["canonical_term"]):
                    add_issue(
                        "WARNING",
                        "knowledge_consistency",
                        "NEAR_DUPLICATE_TERM",
                        f"knowledge_items[{b['index']}].canonical_term",
                        f"Items '{a['item_id']}' ('{a['canonical_term']}') and '{b['item_id']}' ('{b['canonical_term']}') have high term overlap ({jacc:.2f}).",
                        "Check whether these two items represent the same concept and should be merged.",
                    )

            # Polarity contradiction on overlapping entity/metric under same/unspecified conditions
            if a["polarity"] and b["polarity"] and a["polarity"] != b["polarity"]:
                shared_entity = (a["term_tokens"] | a["summary_tokens"]) & (b["term_tokens"] | b["summary_tokens"])
                if len(shared_entity) >= 3:
                    same_cond = (not a["conditions_key"]) or (not b["conditions_key"]) or (a["conditions_key"] == b["conditions_key"])
                    if same_cond:
                        potential_contradictions_found += 1
                        add_issue(
                            "WARNING",
                            "knowledge_consistency",
                            "POTENTIAL_CONTRADICTION",
                            f"knowledge_items[{b['index']}]",
                            f"Items '{a['item_id']}' ({a['polarity']}) and '{b['item_id']}' ({b['polarity']}) show opposite polarity on shared topic {sorted(shared_entity)[:5]} without distinct conditions_of_validity.",
                            "Clarify differing conditions_of_validity for each item, or record a genuine source conflict in uncertainty_and_conflicts.",
                        )

    # ------------------------------------------------------------------
    # Audit task_specific_answers
    # ------------------------------------------------------------------
    for idx, qa in enumerate(notes.get("task_specific_answers") or []):
        qpath = f"task_specific_answers[{idx}]"
        if not isinstance(qa, dict):
            continue
        rstat = qa.get("reporting_status", "reported")
        vmode = qa.get("verification_mode")
        qa_reason = str(qa.get("reason_if_unreported") or "").strip()

        if rstat not in REPORTING_STATUSES:
            add_issue(
                "ERROR",
                "discipline_and_completeness",
                "INVALID_REPORTING_STATUS",
                f"{qpath}.reporting_status",
                f"Invalid reporting_status '{rstat}' on task_specific_answers[{idx}].",
                "Set reporting_status to 'reported', 'not_reported', or 'cannot_determine'.",
            )
            continue

        if vmode not in VERIFICATION_MODES:
            add_issue(
                "ERROR",
                "discipline_and_completeness",
                "INVALID_VERIFICATION_MODE",
                f"{qpath}.verification_mode",
                f"Invalid verification_mode '{vmode}'.",
                "Use 'machine_checkable' or 'human_review_required'.",
            )
        else:
            _count_vmode(vmode)

        if rstat == "reported":
            if _is_placeholder(qa.get("answer")):
                add_issue(
                    "ERROR",
                    "discipline_and_completeness",
                    "EMPTY_TASK_ANSWER",
                    f"{qpath}.answer",
                    f"Task answer '{qa.get('question_id')}' is blank or placeholder.",
                    "Provide an evidence-grounded answer or mark not_reported/cannot_determine.",
                )
            if qa_reason and _is_placeholder(qa_reason):
                add_issue(
                    "ERROR",
                    "placeholder_discipline",
                    "PLACEHOLDER_LEAK",
                    f"{qpath}.reason_if_unreported",
                    f"Task answer '{qa.get('question_id')}' has placeholder reason_if_unreported.",
                    "Clear reason_if_unreported when reporting_status is 'reported'.",
                )
            cited = _audit_anchors(qa.get("anchors"), qpath, required=True, owner_vmode=vmode)
            if not _is_placeholder(qa.get("answer")):
                _audit_numbers(str(qa.get("answer")), cited, f"{qpath}.answer")
        else:
            if not qa_reason or _is_placeholder(qa_reason):
                add_issue(
                    "ERROR",
                    "discipline_and_completeness",
                    "MISSING_UNREPORTED_REASON",
                    f"{qpath}.reason_if_unreported",
                    f"Task answer '{qa.get('question_id')}' marked '{rstat}' without concrete reason_if_unreported.",
                    "State what sections were searched and why the answer cannot be confirmed from the paper.",
                )
            if qa.get("anchors"):
                _audit_anchors(qa.get("anchors"), qpath, required=False, owner_vmode=vmode)

    # ------------------------------------------------------------------
    # Audit extraction-limit transparency
    # ------------------------------------------------------------------
    uncertainties = notes.get("uncertainty_and_conflicts") or []
    unc_text_blob = " ".join(
        f"{u.get('category', '')} {u.get('description', '')}" for u in uncertainties if isinstance(u, dict)
    ).lower()
    if diag.get("encrypted_docs") and "encrypt" not in unc_text_blob and "加密" not in unc_text_blob:
        add_issue(
            "ERROR",
            "discipline_and_completeness",
            "UNACKNOWLEDGED_EXTRACTION_LIMIT",
            "uncertainty_and_conflicts",
            "Indexed diagnostics flagged encrypted PDF(s), but uncertainty_and_conflicts does not disclose it.",
            "Record the encrypted PDF limitation explicitly in uncertainty_and_conflicts.",
        )
    if diag.get("scanned_pages") and "scan" not in unc_text_blob and "ocr" not in unc_text_blob and "扫描" not in unc_text_blob:
        add_issue(
            "ERROR",
            "discipline_and_completeness",
            "UNACKNOWLEDGED_EXTRACTION_LIMIT",
            "uncertainty_and_conflicts",
            "Indexed diagnostics flagged scanned/image-only page(s), but uncertainty_and_conflicts does not disclose it.",
            "Record the scanned/OCR limitation explicitly in uncertainty_and_conflicts.",
        )
    if diag.get("garbled_pages") and "garbl" not in unc_text_blob and "cid" not in unc_text_blob and "乱码" not in unc_text_blob:
        add_issue(
            "ERROR",
            "discipline_and_completeness",
            "UNACKNOWLEDGED_EXTRACTION_LIMIT",
            "uncertainty_and_conflicts",
            "Indexed diagnostics flagged garbled encoding page(s), but uncertainty_and_conflicts does not disclose it.",
            "Record the garbled text limitation explicitly in uncertainty_and_conflicts.",
        )

    errors = [i for i in issues if i["severity"] == "ERROR"]
    warnings = [i for i in issues if i["severity"] == "WARNING"]

    def _check_entry(err_codes: Set[str], warn_codes: Optional[Set[str]] = None, pass_detail: str = "Passed") -> Dict[str, Any]:
        e_cnt = sum(1 for i in errors if i["code"] in err_codes)
        w_cnt = sum(1 for i in warnings if warn_codes and i["code"] in warn_codes)
        return {
            "status": "pass" if e_cnt == 0 else "fail",
            "errors": e_cnt,
            "warnings": w_cnt,
            "detail": pass_detail if e_cnt == 0 else f"{e_cnt} error(s), {w_cnt} warning(s)",
        }

    checks: Dict[str, Dict[str, Any]] = {
        "required_fields": _check_entry(
            {
                "MISSING_PAPER_CARD",
                "MALFORMED_CARD_FIELD",
                "EMPTY_REPORTED_FIELD",
                "EMPTY_SECTION_SUMMARY",
                "EMPTY_KNOWLEDGE_ITEM",
                "EMPTY_TASK_ANSWER",
                "INCOMPLETE_CONDITION_BOUNDARY",
                "MISSING_CONDITION_BOUNDARIES",
                "INVALID_VERIFICATION_MODE",
                "INVALID_REPORTING_STATUS",
            },
            pass_detail="All required note fields are populated with valid status and verification_mode.",
        ),
        "output_contract_integrity": {
            "status": "pass",
            "errors": 0,
            "warnings": 0,
            "leaked_fields": [],
            "detail": "Evaluated definitively against output_contract during export.",
        },
        "native_section_alignment": _check_entry(
            {
                "FABRICATED_SECTION_ID",
                "DUPLICATE_SECTION_SUMMARY",
                "SECTION_ORDER_VIOLATION",
                "MISSING_NATIVE_SECTION",
                "EMPTY_SECTION_SUMMARY",
            },
            {"SECTION_TITLE_DRIFT", "MISSING_HEADING_ONLY_PARENT_SECTION"},
            pass_detail=f"{len(covered_required)}/{len(required_native_secs)} required native sections covered in order.",
        ),
        "page_range_validity": _check_entry(
            {"WRONG_PAGE_NUMBER", "INVALID_PAGE_RANGE"},
            pass_detail="All paginated page numbers and non-paginated null page locators match paper_index.json.",
        ),
        "anchor_and_quote_grounding": _check_entry(
            {
                "MISSING_ANCHOR",
                "MALFORMED_ANCHOR",
                "INVALID_PARAGRAPH_ID",
                "WRONG_SECTION_ID",
                "MISSING_SECTION_ID",
                "WRONG_DOC_ID",
                "EMPTY_EVIDENCE_QUOTE",
                "QUOTE_NOT_GROUNDED",
            },
            {"VISUAL_REF_MISMATCH", "HEADING_ONLY_PARENT_NO_ANCHOR", "OCR_REQUIRES_HUMAN_REVIEW"},
            pass_detail=f"{valid_anchors}/{total_anchors} anchors and {quote_grounded_anchors}/{total_anchors} verbatim quotes grounded.",
        ),
        "numeric_grounding": _check_entry(
            {"UNGROUNDED_NUMBER"},
            pass_detail=f"{numeric_claims_grounded}/{numeric_claims_checked} quantitative claims verified with unit compatibility.",
        ),
        "knowledge_dedup_and_consistency": _check_entry(
            {"DUPLICATE_ITEM_ID", "DUPLICATE_CANONICAL_TERM"},
            {"ACRONYM_SYNONYM_SPLIT", "NEAR_DUPLICATE_TERM", "POTENTIAL_CONTRADICTION"},
            pass_detail=f"{len(knowledge_items)} knowledge items checked for exact duplicates, acronym splits, and polarity conflicts.",
        ),
        "unreported_and_missing_info_discipline": _check_entry(
            {"INVALID_REPORTING_STATUS", "MISSING_UNREPORTED_REASON"},
            pass_detail="All not_reported/cannot_determine fields carry valid reporting_status and searched-scope reasons.",
        ),
        "placeholder_leak_free": _check_entry(
            {
                "PLACEHOLDER_LEAK",
                "EMPTY_SECTION_SUMMARY",
                "EMPTY_REPORTED_FIELD",
                "EMPTY_KNOWLEDGE_ITEM",
                "EMPTY_TASK_ANSWER",
                "INCOMPLETE_CONDITION_BOUNDARY",
            },
            pass_detail="Zero Tier-1 placeholder sentinels found across all scaffold and authored fields.",
        ),
        "extraction_limit_disclosure": _check_entry(
            {"UNACKNOWLEDGED_EXTRACTION_LIMIT"},
            pass_detail="All encrypted/scanned/garbled extraction limits are transparently disclosed.",
        ),
    }

    metrics = {
        "required_native_sections": len(required_native_secs),
        "covered_native_sections": len(covered_required),
        "section_coverage_ratio": section_coverage_ratio,
        "sections_in_native_order": sections_in_order,
        "total_anchors": total_anchors,
        "valid_anchors": valid_anchors,
        "anchor_pass_rate": round(valid_anchors / total_anchors, 4) if total_anchors else 0.0,
        "quote_grounded_anchors": quote_grounded_anchors,
        "quote_pass_rate": round(quote_grounded_anchors / total_anchors, 4) if total_anchors else 0.0,
        "numeric_claims_checked": numeric_claims_checked,
        "numeric_claims_grounded": numeric_claims_grounded,
        "numeric_pass_rate": round(numeric_claims_grounded / numeric_claims_checked, 4) if numeric_claims_checked else 1.0,
        "knowledge_items_count": len(knowledge_items),
        "duplicate_splits_found": duplicate_splits_found,
        "potential_contradictions_found": potential_contradictions_found,
        "condition_boundaries_count": len(cond_boundaries),
        "machine_checkable_count": machine_checkable_count,
        "human_review_required_count": human_review_count,
        "errors_count": len(errors),
        "warnings_count": len(warnings),
    }

    return {
        "schema_version": "1.1.0",
        "verified_at": utc_now_iso(),
        "passed": len(errors) == 0,
        "summary_metrics": metrics,
        "checks": checks,
        "issues": issues,
    }


def render_verification_markdown(report: Dict[str, Any]) -> str:
    """Format verification_report.json into a concise, actionable Markdown report."""
    m = report["summary_metrics"]
    status_badge = "PASS (0 errors)" if report["passed"] else f"FAIL ({m['errors_count']} error(s), {m['warnings_count']} warning(s))"
    lines = [
        f"# Verification Audit Report — {status_badge}",
        "",
        f"- Verified at: `{report['verified_at']}`",
        "",
        "## Summary Metrics",
        "",
        "| Metric | Value |",
        "| --- | --- |",
        f"| Native Section Coverage | {m['covered_native_sections']} / {m['required_native_sections']} ({m['section_coverage_ratio'] * 100:.1f}%) |",
        f"| Native Section Order Preserved | `{m['sections_in_native_order']}` |",
        f"| Valid Anchors | {m['valid_anchors']} / {m['total_anchors']} ({m['anchor_pass_rate'] * 100:.1f}%) |",
        f"| Verbatim Quotes Grounded | {m['quote_grounded_anchors']} / {m['total_anchors']} ({m['quote_pass_rate'] * 100:.1f}%) |",
        f"| Quantitative Numbers Grounded | {m['numeric_claims_grounded']} / {m['numeric_claims_checked']} ({m['numeric_pass_rate'] * 100:.1f}%) |",
        f"| Knowledge Items / Duplicate Splits / Contradictions | {m['knowledge_items_count']} / {m['duplicate_splits_found']} / {m['potential_contradictions_found']} |",
        f"| Condition-Boundary Entries | {m['condition_boundaries_count']} |",
        f"| Verification Split (Machine / Human Review) | {m['machine_checkable_count']} / {m['human_review_required_count']} |",
        f"| Errors / Warnings | **{m['errors_count']}** / {m['warnings_count']} |",
        "",
    ]

    checks = report.get("checks") or {}
    if isinstance(checks, dict) and checks:
        lines.extend(
            [
                "## Verification Checks Ledger",
                "",
                "| Check | Status | Errors | Warnings | Detail |",
                "| --- | --- | ---: | ---: | --- |",
            ]
        )
        for cname, cobj in checks.items():
            lines.append(
                f"| `{cname}` | `{cobj.get('status', 'unknown')}` | {cobj.get('errors', 0)} | "
                f"{cobj.get('warnings', 0)} | {cobj.get('detail', '')} |"
            )
        lines.append("")

    if not report["issues"]:
        lines.append("## Issues\n\nNo errors or warnings detected. Ready for final export.")
    else:
        lines.append("## Issues Requiring Action")
        lines.append("")
        for idx, iss in enumerate(report["issues"], start=1):
            lines.append(
                f"{idx}. **[{iss['severity']}] `{iss['code']}`** (`{iss['json_path']}`): {iss['message']}"
            )
            lines.append(f"   - *Suggested fix*: {iss['suggested_fix']}")

    return "\n".join(lines) + "\n"


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Stage 4: Deterministic grounding & consistency auditor.")
    parser.add_argument("--index", type=Path, required=True, help="Path to paper_index.json.")
    parser.add_argument("--notes", type=Path, required=True, help="Path to notes_draft.json.")
    parser.add_argument("--report-json", type=Path, default=Path("/app/work/verification_report.json"), help="Output JSON report path.")
    parser.add_argument("--report-md", type=Path, default=Path("/app/work/verification_report.md"), help="Output Markdown report path.")
    parser.add_argument("--strict", action="store_true", help="Exit with code 1 if any ERROR is found.")
    args = parser.parse_args(argv)

    paper_index = read_json(args.index)
    notes = read_json(args.notes)
    report = verify_notes(paper_index, notes)

    write_json(args.report_json, report)
    write_text_utf8(args.report_md, render_verification_markdown(report))

    print(
        json.dumps(
            {
                "passed": report["passed"],
                "report_json": str(args.report_json),
                "report_md": str(args.report_md),
                "summary_metrics": report["summary_metrics"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    if args.strict and not report["passed"]:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
