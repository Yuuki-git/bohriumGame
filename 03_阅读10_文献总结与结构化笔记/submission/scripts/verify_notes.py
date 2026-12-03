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
import difflib
import json
import math
import re
import sys
import unicodedata

sys.dont_write_bytecode = True
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from common import (  # noqa: E402
    LIGATURE_TRANSLATION,
    REPORTING_STATUSES,
    VERIFICATION_MODES,
    extract_numbers,
    extract_table_numbers,
    normalize_for_quote_match,
    normalize_text,
    read_json,
    strip_punct_spaces,
    tokenize_multilingual,
    utc_now_iso,
    write_json,
    write_text_utf8,
)

TODO_MARKERS = ("todo:", "[todo]", "[fill", "placeholder", "tbd")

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


def _is_placeholder(val: Any) -> bool:
    if val is None:
        return True
    s = str(val).strip()
    if not s:
        return True
    low = s.lower()
    return any(low.startswith(m) or (m in low and "todo:" in low) for m in TODO_MARKERS)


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


def _quote_span_preserves_numbers(source_text: str, start: int, end: int) -> bool:
    """Check that a quote's edges do not cut a sign or part of a number off."""
    first = source_text[start]
    starts_with_number = first.isdigit() or (first == "." and source_text[start + 1 : start + 2].isdigit())
    if start and starts_with_number:
        previous = normalize_text(source_text[start - 1])
        if previous.isdigit() or previous in {"+", "-", "±", ".", ","}:
            return False
    if end < len(source_text) and source_text[end - 1].isdigit():
        following = normalize_text(source_text[end])
        if following.isdigit() or following in {"%", "‰"}:
            return False
        if following in {".", ","} and source_text[end + 1 : end + 2].isdigit():
            return False
    return True


def _literal_quote_start(quote: str, source_text: str) -> int:
    if not quote:
        return -1
    for occurrence in re.finditer(re.escape(quote), source_text):
        start, end = occurrence.span()
        if _quote_span_preserves_numbers(source_text, start, end):
            return start
    return -1


def match_quote_in_text(quote: str, source_text: str) -> Tuple[bool, str, float]:
    """Check whether evidence_quote is genuinely grounded in source_text.

    Returns (matched, match_mode, score).
    """
    q_norm = normalize_for_quote_match(quote)
    s_norm = normalize_for_quote_match(source_text)
    if not q_norm or not s_norm:
        return False, "empty", 0.0

    if _literal_quote_start(quote.strip(), source_text) >= 0:
        return True, "exact_normalized", 1.0

    # Match numeric quotes to source spans so values elsewhere in the paragraph
    # cannot ground a number changed inside the quote.
    if _extract_snap_digit_sequence(quote):
        segments = [part.strip() for part in re.split(r"\.{3,}|…+", quote) if part.strip()]
        score = 1.0
        remaining = source_text
        for segment in segments:
            start = _literal_quote_start(segment, remaining)
            if start < 0:
                candidate, similarity = _snap_quote_to_paragraph(segment, remaining)
                if candidate is None:
                    return False, "numeric_mismatch", similarity
                segment = candidate
                start = _literal_quote_start(segment, remaining)
                score = min(score, similarity)
            remaining = remaining[start + len(segment) :]
        return True, "ellipsis_ordered" if len(segments) > 1 else "numeric_span", score

    # 1. Exact normalized substring match
    if q_norm in s_norm:
        return True, "exact_normalized", 1.0

    # 2. Ellipsis-segmented match (allow "..." or "…")
    if "..." in q_norm or "…" in q_norm:
        segs = [seg.strip() for seg in re.split(r"\.{3,}|…+", q_norm) if len(seg.strip()) >= 4]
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
    q_compact = strip_punct_spaces(q_norm)
    s_compact = strip_punct_spaces(s_norm)
    if len(q_compact) >= 8 and q_compact in s_compact:
        return True, "compact_alnum", 0.94

    # 4. Token overlap + contiguous run check (handles minor OCR / ligature noise)
    q_toks = tokenize_multilingual(q_norm)
    s_toks = tokenize_multilingual(s_norm)
    if not q_toks or not s_toks:
        return False, "no_tokens", 0.0

    s_tok_set = set(s_toks)
    overlap_cnt = sum(1 for t in q_toks if t in s_tok_set)
    overlap_ratio = overlap_cnt / len(q_toks)
    max_run = _longest_contiguous_token_run(q_toks, s_toks)
    min_required_run = min(3, len(q_toks))

    if overlap_ratio >= 0.84 and max_run >= min_required_run:
        return True, "fuzzy_token_contiguous", round(overlap_ratio, 3)

    return False, "mismatch", round(overlap_ratio, 3)


_SNAP_TOKEN_RE = re.compile(r"[A-Za-z]+|\d+(?:\.\d+)*|[\u4e00-\u9fff]")


def _fmt_page_loc(page: Any, location_type: Optional[str] = None) -> str:
    """Format page or non-PDF location cleanly without ever emitting 'p.None'."""
    if page is not None:
        return f"p.{page}"
    return f"{location_type or 'non-PDF'} (page=null)"


def _extract_snap_digit_sequence(text: str) -> List[str]:
    """Extract ordered numeric digit sequences (normalizing thousand commas) for exact numeric safety."""
    s = normalize_text(text)
    s = re.sub(r"(?<=\d),(?=\d{3}\b)", "", s)
    return re.findall(r"\d+(?:\.\d+)?", s)


def _extract_snap_numeric_signatures(text: str) -> List[Tuple[float, str]]:
    """Extract ordered values and case-sensitive units for strict quote fidelity."""
    s = normalize_text(text)
    # Normalize JATS chemical subscripts (e.g. Cu_{2}O -> Cu2O) so formula notation stays consistent
    s = re.sub(r"([A-Za-z])_\{(\d+)\}", r"\1\2", s)
    nums = extract_numbers(s, ignore_structural_labels=False)
    return [(float(n["value"]), str(n.get("unit") or "")) for n in nums]


def _normalize_with_source_offsets(source_text: str) -> Tuple[str, List[int], List[int]]:
    """Normalize source_text via NFKC + ligature map while tracking exact original char offsets."""
    norm_chars: List[str] = []
    starts: List[int] = []
    ends: List[int] = []
    for idx, ch in enumerate(source_text):
        mapped = unicodedata.normalize("NFKC", ch).translate(LIGATURE_TRANSLATION)
        for mc in mapped:
            norm_chars.append(mc)
            starts.append(idx)
            ends.append(idx + 1)
    return "".join(norm_chars), starts, ends


def _extend_literal_span_bounds(
    source_text: str,
    orig_start: int,
    orig_end: int,
    q_norm: str,
) -> Tuple[int, int]:
    """Safely extend start/end within source_text to preserve leading signs or trailing %/closing delimiters."""
    if orig_start > 0 and q_norm and q_norm[0] in {"-", "+", "±"}:
        prev_norm = normalize_text(source_text[orig_start - 1])
        if prev_norm in {"-", "+", "±"}:
            orig_start -= 1

    while orig_end < len(source_text):
        nxt = source_text[orig_end]
        nxt_norm = normalize_text(nxt)
        cur = source_text[orig_start:orig_end]
        if nxt_norm in {"%", "‰"} and (q_norm.endswith("%") or q_norm.endswith("‰")):
            orig_end += 1
        elif nxt == "}" and cur.count("{") > cur.count("}"):
            orig_end += 1
        elif nxt_norm == ")" and cur.count("(") > cur.count(")") and q_norm.endswith(")"):
            orig_end += 1
        elif nxt == "]" and cur.count("[") > cur.count("]") and q_norm.endswith("]"):
            orig_end += 1
        else:
            break
    return orig_start, orig_end


def _snap_quote_to_paragraph(quote: str, source_text: str) -> Tuple[Optional[str], float]:
    """Deterministically snap a near-verbatim quote (>=0.92 ordered overlap + exact numbers) to source_text.

    NEVER invents text: returns a literal substring of `source_text`, or None if unsafe.
    Strictly refuses snapping if ANY numeric value, digit sequence, sign, or unit mismatches.
    """
    q_raw = str(quote or "").strip()
    if not q_raw or not source_text:
        return None, 0.0
    if _literal_quote_start(q_raw, source_text) >= 0:
        return None, 1.0  # Already verbatim

    q_norm = normalize_text(q_raw)
    q_toks = [m.group(0).lower() for m in _SNAP_TOKEN_RE.finditer(q_norm)]
    q_digits = _extract_snap_digit_sequence(q_raw)
    if len(q_toks) < (1 if q_digits else 3):
        return None, 0.0

    norm_src, char_starts, char_ends = _normalize_with_source_offsets(source_text)
    tok_spans = [
        (m.group(0).lower(), m.start(), m.end())
        for m in _SNAP_TOKEN_RE.finditer(norm_src)
    ]
    if not tok_spans:
        return None, 0.0

    q_num_sigs = _extract_snap_numeric_signatures(q_raw)
    q_counts = Counter(q_toks)
    q_len = len(q_toks)
    src_toks = [t[0] for t in tok_spans]

    win_min = max(1, int(q_len * 0.85))
    win_max = min(len(tok_spans), int(q_len * 1.25) + 4)

    best_candidate: Optional[str] = None
    best_score = 0.0

    for i in range(len(src_toks)):
        if src_toks[i] not in q_counts and not (i + 1 < len(src_toks) and src_toks[i + 1] in q_counts):
            continue
        w_counts: Dict[str, int] = defaultdict(int)
        common = 0
        end_limit = min(len(src_toks), i + win_max)
        for j in range(i, end_limit):
            tok = src_toks[j]
            prev_c = w_counts[tok]
            if prev_c < q_counts.get(tok, 0):
                common += 1
            w_counts[tok] = prev_c + 1
            w_len = j - i + 1
            if w_len < win_min:
                continue
            upper = (2.0 * common) / (q_len + w_len)
            if upper < 0.92 or upper < best_score:
                continue
            seq_score = difflib.SequenceMatcher(None, q_toks, src_toks[i : j + 1], autojunk=False).ratio()
            if seq_score < 0.92 or seq_score <= best_score:
                continue

            orig_start = char_starts[tok_spans[i][1]]
            orig_end = char_ends[tok_spans[j][2] - 1]
            orig_start, orig_end = _extend_literal_span_bounds(source_text, orig_start, orig_end, q_norm)
            if not _quote_span_preserves_numbers(source_text, orig_start, orig_end):
                continue
            candidate = source_text[orig_start:orig_end].strip()

            # Strict dual numeric fidelity: exact digit sequence AND exact signed value/unit sequence
            if _extract_snap_digit_sequence(candidate) != q_digits:
                continue
            if _extract_snap_numeric_signatures(candidate) != q_num_sigs:
                continue

            best_score = seq_score
            best_candidate = candidate

    if best_candidate and best_candidate != q_raw and best_candidate in source_text:
        return best_candidate, round(best_score, 4)
    return None, round(best_score, 4)


def snap_quotes(paper_index: Dict[str, Any], notes: Dict[str, Any]) -> Dict[str, Any]:
    """Deterministically align anchor metadata (page/section/doc) and snap >=0.92 quotes to exact source substrings."""
    paragraphs = paper_index.get("paragraphs", [])
    para_by_id = {p["paragraph_id"]: p for p in paragraphs}
    para_by_doc_and_src: Dict[Tuple[str, str], Dict[str, Any]] = {}
    src_id_counts: Counter[str] = Counter()
    for p in paragraphs:
        spid = str(p.get("source_paragraph_id") or "").strip()
        if spid:
            para_by_doc_and_src[(str(p.get("doc_id") or ""), spid)] = p
            src_id_counts[spid] += 1
    para_by_unique_src = {
        str(p["source_paragraph_id"]).strip(): p
        for p in paragraphs
        if p.get("source_paragraph_id")
        and src_id_counts[str(p["source_paragraph_id"]).strip()] == 1
        and str(p["source_paragraph_id"]).strip() not in para_by_id
    }

    quotes_snapped = 0
    metadata_aligned = 0
    anchors_checked = 0

    def _visit_anchors(anchors: Any) -> None:
        nonlocal quotes_snapped, metadata_aligned, anchors_checked
        if not isinstance(anchors, list):
            return
        for anc in anchors:
            if not isinstance(anc, dict):
                continue
            anchors_checked += 1
            pid = str(anc.get("paragraph_id") or "").strip()
            anc_doc = str(anc.get("doc_id") or "").strip()
            para = (
                para_by_id.get(pid)
                or (para_by_doc_and_src.get((anc_doc, pid)) if anc_doc else None)
                or para_by_unique_src.get(pid)
            )
            if para is None:
                continue
            if anc.get("paragraph_id") != para["paragraph_id"]:
                anc["paragraph_id"] = para["paragraph_id"]
                metadata_aligned += 1
            if anc.get("page") != para["page"]:
                anc["page"] = para["page"]
                metadata_aligned += 1
            if not anc.get("section_id") or anc.get("section_id") != para["section_id"]:
                anc["section_id"] = para["section_id"]
                metadata_aligned += 1
            if anc.get("doc_id") and anc.get("doc_id") != para["doc_id"]:
                anc["doc_id"] = para["doc_id"]
                metadata_aligned += 1
            if para.get("location_type") and (para["page"] is None or anc.get("location_type")):
                if anc.get("location_type") != para["location_type"]:
                    anc["location_type"] = para["location_type"]

            quote = str(anc.get("evidence_quote") or "").strip()
            if quote:
                snapped, _ = _snap_quote_to_paragraph(quote, para["text"])
                if snapped is not None:
                    anc["evidence_quote"] = snapped
                    quotes_snapped += 1

    for fobj in (notes.get("paper_card") or {}).values():
        if isinstance(fobj, dict):
            _visit_anchors(fobj.get("anchors"))
    for s in notes.get("section_summaries") or []:
        if isinstance(s, dict):
            _visit_anchors(s.get("anchors"))
    for cb in notes.get("condition_boundaries") or []:
        if isinstance(cb, dict):
            _visit_anchors(cb.get("anchors"))
    for ki in notes.get("knowledge_items") or []:
        if isinstance(ki, dict):
            _visit_anchors(ki.get("anchors"))
    for qa in notes.get("task_specific_answers") or []:
        if isinstance(qa, dict):
            _visit_anchors(qa.get("anchors"))

    return {
        "anchors_checked": anchors_checked,
        "quotes_snapped": quotes_snapped,
        "metadata_aligned": metadata_aligned,
    }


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


_SI_PREFIX_SCALE = {
    "p": 1e-12, "n": 1e-9, "u": 1e-6, "μ": 1e-6, "m": 1e-3,
    "c": 1e-2, "h": 1e2, "k": 1e3, "M": 1e6, "G": 1e9,
}
_SI_BASE_UNITS = {"Pa", "Hz", "eV", "mol", "g", "m", "s", "A", "V", "W", "J", "L", "S", "M", "Ah", "Wh"}
_OTHER_UNIT_SCALES = {"min": ("s", 60.0), "h": ("s", 3600.0), "ppm": ("concentration", 1e-6), "ppb": ("concentration", 1e-9)}
_UNIT_FACTOR = re.compile(r"([^\d+^-]+)\^?([+-]?\d+)?$")


def _unit_dimension_and_scale(unit: str) -> Tuple[Tuple[Tuple[str, int], ...], float]:
    """Reduce supported SI symbols and products to case-sensitive dimensions and scale."""
    powers: Counter[str] = Counter()
    scale = 1.0
    for index, part in enumerate(unit.replace("µ", "μ").split("/")):
        sign = -1 if index else 1
        for factor in part.split():
            match = _UNIT_FACTOR.fullmatch(factor)
            if match is None:
                return ((unit, 1),), 1.0
            symbol, power = match.groups()
            if power and len(power.lstrip("+-")) > 3:
                return ((unit, 1),), 1.0
            power_in_product = sign * int(power or "1")
            dimension, multiplier = _OTHER_UNIT_SCALES.get(symbol, (symbol, 1.0))
            if symbol not in _SI_BASE_UNITS and symbol[:1] in _SI_PREFIX_SCALE and symbol[1:] in _SI_BASE_UNITS:
                dimension, multiplier = symbol[1:], _SI_PREFIX_SCALE[symbol[0]]
            try:
                scale *= multiplier ** power_in_product
            except OverflowError:
                return ((unit, 1),), 1.0
            if not 0.0 < scale < math.inf:
                return ((unit, 1),), 1.0
            powers[dimension] += power_in_product
    return tuple(sorted((dimension, power) for dimension, power in powers.items() if power)), scale


def _is_decimal_fraction(number: Dict[str, Any]) -> bool:
    # Keep the existing distinction between decimal fractions and integer labels.
    return not number.get("unit") and 0.0 < float(number["value"]) < 1.0 and "." in str(number.get("raw", ""))


def _number_matches_source(claim_num: Dict[str, Any], source_nums: List[Dict[str, Any]]) -> bool:
    """Check magnitudes and any stated unit against the cited source."""
    claim_value = float(claim_num["value"])
    claim_unit = str(claim_num.get("unit") or "")
    claim_dimension, claim_scale = _unit_dimension_and_scale(claim_unit)
    for source in source_nums:
        source_value = float(source["value"])
        source_unit = str(source.get("unit") or "")
        if not (math.isfinite(claim_value) and math.isfinite(source_value)):
            continue
        # Percentages and unitless decimal fractions use different display scales.
        if claim_unit == "%" and _is_decimal_fraction(source):
            if abs(claim_value - source_value * 100.0) <= 0.15:
                return True
            continue
        if source_unit == "%" and _is_decimal_fraction(claim_num):
            if abs(claim_value * 100.0 - source_value) <= 0.15:
                return True
            continue
        if claim_unit:
            source_dimension, source_scale = _unit_dimension_and_scale(source_unit)
            if not source_unit or claim_dimension != source_dimension:
                continue
            source_in_claim_units = source_value * (source_scale / claim_scale)
            if source_in_claim_units == 0.0 and source_value != 0.0:
                continue
            if math.isfinite(source_in_claim_units) and math.isclose(claim_value, source_in_claim_units, rel_tol=0.005):
                return True
        elif math.isclose(claim_value, source_value, rel_tol=0.005, abs_tol=1e-9):
            # A bare value may omit a unit already stated in a table header or nearby clause.
            return True
    return False


def _is_significant_claim_number(num_obj: Dict[str, Any]) -> bool:
    """Decide whether a number in prose is a substantive quantitative claim worth auditing."""
    val = float(num_obj["value"])
    # Always audit decimals, scientific notation, percentages, or numbers with explicit units
    if num_obj.get("has_decimal_or_unit"):
        return True
    # Ignore small bare integers (e.g., "2 regimes", "3 steps", "1 baseline")
    if abs(val) < 10:
        return False
    # Ignore bare publication years 1900-2099 without unit/decimal
    if 1900 <= val <= 2099 and float(int(val)) == val:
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

    sections = paper_index.get("sections", [])
    paragraphs = paper_index.get("paragraphs", [])
    figures_tables = paper_index.get("figures_and_tables", [])
    diag = paper_index.get("diagnostics", {})

    sec_by_id = {s["section_id"]: s for s in sections}
    para_by_id = {p["paragraph_id"]: p for p in paragraphs}
    visual_by_label: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for ft in figures_tables:
        key = re.sub(r"\s+", " ", ft["visual_id"].lower().replace("figure", "fig."))
        visual_by_label[key].append(ft)

    # ------------------------------------------------------------------
    # SUITE A: Native Section Alignment
    # ------------------------------------------------------------------
    required_roles = {"abstract", "body", "limitations", "conclusion"}
    required_native_secs = [s for s in sections if s.get("section_role") in required_roles]
    if not required_native_secs:
        required_native_secs = [s for s in sections if s.get("section_role") != "references" and s.get("paragraph_ids")]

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

        if _is_placeholder(ns.get("purpose")) or _is_placeholder(ns.get("core_argument_and_methods")):
            add_issue(
                "ERROR",
                "section_alignment",
                "EMPTY_SECTION_SUMMARY",
                path,
                f"Section '{sid}' still has empty or placeholder purpose/core_argument_and_methods.",
                f"Read sections_text/{sid}.txt and fill grounded summary content.",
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
            add_issue(
                "ERROR",
                "section_alignment",
                "MISSING_NATIVE_SECTION",
                "section_summaries",
                f"Required native section '{req_sec['section_id']}' ('{req_sec['raw_heading']}', {_fmt_page_loc(req_sec.get('page_start'), req_sec.get('location_type'))}) is missing from section_summaries.",
                f"Add a grounded summary entry for '{req_sec['section_id']}' in its exact native order.",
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

            # Page check (including anti-fabrication check on non-PDF page=null sources)
            anc_page = anc.get("page")
            if para["page"] is None:
                if anc_page is not None:
                    anchor_ok = False
                    add_issue(
                        "ERROR",
                        "anchor_grounding",
                        "FABRICATED_PAGE_ON_NON_PDF",
                        f"{a_path}.page",
                        f"Anchor fabricated page={anc_page!r} on non-PDF paragraph '{pid}' ({para.get('location_type')}); must be null.",
                        "Set page to null on non-PDF sources (JATS XML, material.json, Markdown, HTML, DOCX) or run `snap-quotes`.",
                    )
            elif anc_page != para["page"]:
                anchor_ok = False
                add_issue(
                    "ERROR",
                    "anchor_grounding",
                    "WRONG_PAGE_NUMBER",
                    f"{a_path}.page",
                    f"Anchor page '{anc_page}' does not match indexed page {para['page']} for paragraph '{pid}'.",
                    f"Update page to {para['page']}.",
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
                            f"Quote was NOT in '{pid}' ({_fmt_page_loc(para.get('page'), para.get('location_type'))}), but matched paragraph "
                            f"'{alt['paragraph_id']}' ({_fmt_page_loc(alt.get('page'), alt.get('location_type'))}, section '{alt['section_id']}'). Update the anchor."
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
            if p.get("location_type") == "jats_paragraph_id" and p.get("caption_type") == "table":
                source_nums.extend(extract_table_numbers(p["text"]))
            else:
                source_nums.extend(extract_numbers(p["text"], ignore_structural_labels=True))

        seen_numbers = set()
        for cn in claim_nums:
            number_key = (cn["raw"], cn["unit"])
            if number_key in seen_numbers:
                continue
            seen_numbers.add(number_key)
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
                    "Check the value and unit against the cited paragraph, or add an anchor that supports both.",
                )

    # Audit section_summaries anchors + numbers
    for idx, ns in enumerate(note_secs):
        path = f"section_summaries[{idx}]"
        _count_vmode(ns.get("verification_mode"))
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
                    f"paper_card.{fkey} is marked 'reported' but value is blank or still a TODO placeholder.",
                    "Fill grounded value from source text, or change reporting_status to 'not_reported'/'cannot_determine' with searched scope.",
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
                    f"paper_card.{fkey} is marked '{rstat}' without explaining searched scope/reason in reason_if_unreported.",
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

        if _is_placeholder(cb.get("finding_statement")):
            add_issue(
                "ERROR",
                "discipline_and_completeness",
                "INCOMPLETE_CONDITION_BOUNDARY",
                f"{cpath}.finding_statement",
                "Condition boundary entry is missing a concrete finding_statement.",
                "Fill the finding/conclusion statement linked to this validity condition.",
            )

        if ctype == "not_specified" or rstat in {"not_reported", "cannot_determine"}:
            if not str(cb.get("reason_if_unreported") or "").strip():
                add_issue(
                    "ERROR",
                    "discipline_and_completeness",
                    "MISSING_UNREPORTED_REASON",
                    f"{cpath}.reason_if_unreported",
                    "Condition boundary marked not_specified/not_reported without searched scope explanation.",
                    "Fill reason_if_unreported with the sections checked.",
                )
            if cb.get("anchors"):
                _audit_anchors(cb.get("anchors"), cpath, required=False, owner_vmode=vmode)
        else:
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

        # Acronym / alias equivalence cluster check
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
                    "ERROR",
                    "knowledge_consistency",
                    "ACRONYM_SYNONYM_SPLIT",
                    f"{kpath}.canonical_term",
                    f"Item '{iid}' ('{term}') overlaps alias/term '{form}' already owned by '{other_id}' ('{other_term}').",
                    f"Merge '{iid}' and '{other_id}' into one canonical item and store synonyms/acronyms in aliases.",
                )
            else:
                alias_owner[fk] = (iid, term)

        for ckey in matched_clusters:
            if ckey in cluster_owner and cluster_owner[ckey][0] != iid:
                other_id, other_term = cluster_owner[ckey]
                duplicate_splits_found += 1
                add_issue(
                    "ERROR",
                    "knowledge_consistency",
                    "ACRONYM_SYNONYM_SPLIT",
                    f"{kpath}.canonical_term",
                    f"Item '{iid}' ('{term}') and item '{other_id}' ('{other_term}') refer to the same acronym/expansion pair ('{ckey}') detected in the paper.",
                    f"Merge '{iid}' and '{other_id}' into a single canonical knowledge item with both forms in canonical_term + aliases.",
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
            cited = _audit_anchors(qa.get("anchors"), qpath, required=True, owner_vmode=vmode)
            if not _is_placeholder(qa.get("answer")):
                _audit_numbers(str(qa.get("answer")), cited, f"{qpath}.answer")
        elif rstat in {"not_reported", "cannot_determine"}:
            if not str(qa.get("reason_if_unreported") or "").strip():
                add_issue(
                    "ERROR",
                    "discipline_and_completeness",
                    "MISSING_UNREPORTED_REASON",
                    f"{qpath}.reason_if_unreported",
                    f"Task answer '{qa.get('question_id')}' marked '{rstat}' without reason_if_unreported.",
                    "State what sections were searched and why the answer cannot be confirmed from the paper.",
                )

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
        "schema_version": "1.0.0",
        "verified_at": utc_now_iso(),
        "passed": len(errors) == 0,
        "summary_metrics": metrics,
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
    parser.add_argument("--snap-quotes", action="store_true", help="Deterministically snap >=0.92 quotes and align anchor metadata before auditing.")
    parser.add_argument("--strict", action="store_true", help="Exit with code 1 if any ERROR is found.")
    args = parser.parse_args(argv)

    paper_index = read_json(args.index)
    notes = read_json(args.notes)
    snap_info = None
    if args.snap_quotes:
        snap_info = snap_quotes(paper_index, notes)
        write_json(args.notes, notes)
    report = verify_notes(paper_index, notes)

    write_json(args.report_json, report)
    write_text_utf8(args.report_md, render_verification_markdown(report))

    print(
        json.dumps(
            {
                "passed": report["passed"],
                "report_json": str(args.report_json),
                "report_md": str(args.report_md),
                "snap_quotes": snap_info,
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
