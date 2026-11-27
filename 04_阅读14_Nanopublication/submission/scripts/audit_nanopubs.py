#!/usr/bin/env python3
"""Stage 4: Deterministic 7-Dimension Nanopublication Auditor.

Checks:
1. Atomicity & Over-Broad Claim Detection (ATOM_*)
2. Controlled Predicate Vocabulary, Causal Upgrade & Polarity Directionality (PRED_*)
3. Minimal Sufficient Evidence Grounding & Numeric Consistency (EVID_*)
4. Direct vs Indirect Evidence Discipline & Confidence Rationale (TYPE_*)
5. Provenance Completeness & Anti-Fabrication Verification (PROV_*)
6. Exact & Near-Duplicate Assertion Detection (DUP_*)
7. Pure-Python RDF TriG & JSON-LD Serialization Pre-Flight Validation (SERIAL_*)
"""

from __future__ import annotations

import argparse
import re
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

sys.dont_write_bytecode = True

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from common import (  # noqa: E402
    NOT_REPORTED,
    SCHEMA_VERSION,
    compute_semantic_fingerprint,
    extract_numeric_tokens,
    jaccard_similarity,
    load_predicate_vocabulary,
    normalize_for_match,
    normalize_whitespace,
    read_json,
    split_sentences,
    tokenize_words,
    utc_now_iso,
    write_json_atomic,
)
import export_nanopubs  # noqa: E402

# Correlational / observational wording vs interventional / mechanistic wording
CORR_EVIDENCE_RE = re.compile(
    r"\b(?:associated\s+with|correlat(?:ed|es|ion)\s+with|linked\s+to|covaried\s+with|co-occur(?:s|red)?\s+with|"
    r"odds\s+ratio|hazard\s+ratio|observational\s+(?:study|cohort)|cross-sectional|r\s*=\s*-?0?\.\d+|rho\s*=\s*-?0?\.\d+)\b",
    re.IGNORECASE,
)
INTERV_EVIDENCE_RE = re.compile(
    r"\b(?:randomized|knockout|knockdown|CRISPR|ablation|interventional|controlled\s+trial|placebo-controlled|"
    r"mutagenesis|directly\s+inhibit(?:s|ed)|directly\s+activat(?:s|ed)|catalyz(?:es|ed)|"
    r"caus(?:es|ed)\s+by|induc(?:es|ed)\s+by|prevent(?:s|ed)\s+by|treatment\s+with|treated\s+with|"
    r"administered|supplementation\s+with|annealing|passivation|doping|in\s+vitro\s+assay)\b",
    re.IGNORECASE,
)
NULL_EVIDENCE_RE = re.compile(
    r"\b(?:no\s+significant(?:\s+difference|\s+effect|\s+change|\s+association)?|"
    r"no\s+statistically\s+significant|"
    r"did\s+not\s+(?:significantly\s+)?(?:alter|change|increase|decrease|affect|improve|inhibit|activate)|"
    r"failed\s+to\s+(?:improve|inhibit|reduce|increase|alter|replicate)|had\s+no\s+effect\s+on)\b",
    re.IGNORECASE,
)
CONTRAST_RE = re.compile(r"\b(?:but|however|whereas|while|although|yet|conversely|in\s+contrast)\b", re.IGNORECASE)
PRIOR_WORK_ATTR_RE = re.compile(
    r"(?:\b(?:previously\s+(?:reported|shown|demonstrated|observed|found)|"
    r"prior\s+(?:work|studies)\s+(?:showed|reported|found|demonstrated)|"
    r"earlier\s+studies\s+(?:showed|reported|found)|"
    r"[A-Z][a-z]+\s+et\s+al\.\s*(?:\(\d{4}\))?\s+(?:reported|showed|found|demonstrated|observed))\b)",
    re.IGNORECASE,
)
PRESENT_STUDY_RE = re.compile(
    r"\b(?:we\s+(?:found|observed|measured|demonstrated|showed|achieved)|our\s+(?:results|experiments|study|method|model)|here\s+we)\b",
    re.IGNORECASE,
)
STRONG_HYPOTHESIS_RE = re.compile(
    r"\b(?:we\s+hypothesize|hypothesized\s+that|we\s+speculate|remains\s+to\s+be\s+(?:tested|verified|determined)|"
    r"speculative\s+mechanism)\b",
    re.IGNORECASE,
)
SOFT_HEDGE_RE = re.compile(
    r"\b(?:may\s+suggest|might\s+indicate|could\s+potentially|possibly\s+due\s+to|plausibly)\b",
    re.IGNORECASE,
)
COMPOUND_JOINER_RE = re.compile(r"\b(?:whereas|however|furthermore|moreover|in\s+addition)\b", re.IGNORECASE)
FIG_TAB_MENTION_RE = re.compile(r"\b(?:Fig(?:ure)?\.?\s*[S]?\d+|Table\s*[S]?\d+)\b", re.IGNORECASE)


def _has_mid_sentence_contrast(text: str) -> bool:
    """Return True only when a contrast conjunction genuinely splits two clauses (>=4 words on each side)."""
    for match in CONTRAST_RE.finditer(text):
        left_words = tokenize_words(text[: match.start()])
        right_words = tokenize_words(text[match.end() :])
        if len(left_words) >= 4 and len(right_words) >= 4:
            return True
    return False


def _num_equivalent(target: str, pool: Set[str], evidence_text: str) -> bool:
    """Check whether numeric token `target` is grounded in `pool` or `evidence_text`."""
    t_clean = target.strip().lstrip("+")
    if t_clean in pool:
        return True
    t_no_pct = t_clean.rstrip("%")
    # Check float equivalence (e.g. 42.0 == 42, -18 == 18 when signed delta verbalized)
    try:
        t_val = float(t_no_pct)
    except ValueError:
        return t_no_pct in evidence_text

    for cand in pool:
        c_no_pct = cand.strip().lstrip("+").rstrip("%")
        try:
            c_val = float(c_no_pct)
        except ValueError:
            continue
        if abs(t_val - c_val) <= 1e-6:
            return True
        if t_val < 0 and abs(abs(t_val) - c_val) <= 1e-6:
            return True
        # Handle fraction vs percent representation (e.g. 0.42 vs 42%) only if explicitly close? No, keep strict!
    return False


def _verify_span_in_paragraph(evidence_span: str, para_text: str) -> Tuple[bool, str]:
    """Verify verbatim or normalized containment of evidence_span inside paragraph text."""
    norm_span = normalize_whitespace(evidence_span)
    norm_para = normalize_whitespace(para_text)
    if not norm_span:
        return False, "empty_span"
    if norm_span in norm_para:
        return True, "exact"

    m_span = normalize_for_match(norm_span)
    m_para = normalize_for_match(norm_para)
    if m_span and m_span in m_para:
        return True, "normalized"

    # Support explicit ellipsis spans ("... " or "[...]") if every part appears in order
    parts = [p.strip() for p in re.split(r"\[\.\.\.\]|\.\.\.", norm_span) if len(p.strip()) >= 12]
    if len(parts) >= 2:
        cursor = 0
        all_found = True
        for part in parts:
            mp = normalize_for_match(part)
            idx = m_para.find(mp, cursor)
            if idx == -1:
                all_found = False
                break
            cursor = idx + len(mp)
        if all_found:
            return True, "ellipsis_ordered"

    return False, "not_found"


def audit_collection(
    draft: Dict[str, Any],
    source_index: Dict[str, Any],
    case_data: Optional[Dict[str, Any]] = None,
    strict: bool = True,
) -> Dict[str, Any]:
    """Run all 7 deterministic verification dimensions and return structured audit_report."""
    vocab = load_predicate_vocabulary()
    preds_by_id: Dict[str, Dict[str, Any]] = vocab["_by_id"]
    alias_to_id: Dict[str, str] = vocab["_alias_to_id"]
    allowed_polarities = set(vocab.get("polarity_values", []))
    allowed_ev_types = set(vocab.get("evidence_type_values", []))
    allowed_confidences = set(vocab.get("confidence_values", []))

    # Build source lookup indices
    docs_by_id: Dict[str, Dict[str, Any]] = {}
    paras_by_id: Dict[str, Dict[str, Any]] = {}
    doc_full_text_lower: Dict[str, str] = {}
    for doc in source_index.get("documents", []):
        did = doc["doc_id"]
        docs_by_id[did] = doc
        all_texts = [p["text"] for p in doc.get("paragraphs", [])]
        doc_full_text_lower[did] = normalize_whitespace("\n".join(all_texts)).lower()
        for p in doc.get("paragraphs", []):
            paras_by_id[p["paragraph_id"]] = p

    case_json_text = normalize_whitespace(str(case_data or {})).lower()

    nanopubs: List[Dict[str, Any]] = list(draft.get("nanopublications") or [])
    findings: List[Dict[str, Any]] = []

    dimensions = [
        "atomicity",
        "predicate_direction",
        "evidence_grounding",
        "evidence_discipline",
        "provenance",
        "deduplication",
        "serialization",
    ]
    dim_counts: Dict[str, Dict[str, int]] = {d: {"errors": 0, "warnings": 0} for d in dimensions}

    def add_finding(
        dimension: str,
        code: str,
        severity: str,
        assertion_id: str,
        message: str,
        remediation: str,
    ) -> None:
        findings.append(
            {
                "dimension": dimension,
                "code": code,
                "severity": severity,
                "assertion_id": assertion_id,
                "message": message,
                "remediation": remediation,
            }
        )
        if severity == "ERROR":
            dim_counts[dimension]["errors"] += 1
        elif severity == "WARNING":
            dim_counts[dimension]["warnings"] += 1

    atomic_pass = 0
    vocab_pass = 0
    grounded_pass = 0
    prov_pass = 0

    # Track duplicates
    exact_fp_groups: Dict[str, List[str]] = defaultdict(list)
    near_candidates: List[Tuple[str, str, str, str, str, List[str]]] = []

    for idx, np_obj in enumerate(nanopubs, start=1):
        aid = str(np_obj.get("assertion_id") or f"ITEM_{idx:03d}")
        assertion = np_obj.get("assertion") or {}
        evidence = np_obj.get("evidence") or {}
        prov = np_obj.get("provenance") or {}

        item_atomic_ok = True
        item_vocab_ok = True
        item_grounded_ok = True
        item_prov_ok = True

        # ==============================================================
        # DIMENSION 1: Atomicity & Over-Broad Claim Detection
        # ==============================================================
        a_text = normalize_whitespace(str(assertion.get("assertion_text") or ""))
        subj = normalize_whitespace(str(assertion.get("subject") or ""))
        pred = normalize_whitespace(str(assertion.get("predicate") or ""))
        obj = normalize_whitespace(str(assertion.get("object") or ""))
        polarity = str(assertion.get("polarity") or "").strip()
        scope = normalize_whitespace(str(assertion.get("conditions_and_scope") or ""))

        missing_a = [
            fname
            for fname, fval in [
                ("assertion_text", a_text),
                ("subject", subj),
                ("predicate", pred),
                ("object", obj),
                ("conditions_and_scope", scope),
            ]
            if not fval
        ]
        if missing_a:
            item_atomic_ok = False
            add_finding(
                "atomicity",
                "ATOM_MISSING_FIELD",
                "ERROR",
                aid,
                f"Assertion is missing required field(s): {', '.join(missing_a)}.",
                "Populate all required atomic assertion fields; use 'not_specified_in_source' if scope is absent.",
            )

        a_sents = split_sentences(a_text)
        a_words = tokenize_words(a_text)
        if len(a_sents) >= 2:
            item_atomic_ok = False
            add_finding(
                "atomicity",
                "ATOM_MULTI_SENTENCE",
                "ERROR",
                aid,
                f"assertion_text contains {len(a_sents)} sentences instead of 1 atomic falsifiable claim.",
                "Decompose into separate single-sentence Nanopublications, one per falsifiable proposition.",
            )

        if len(a_words) > 55 or len(a_text) > 380:
            item_atomic_ok = False
            add_finding(
                "atomicity",
                "ATOM_TOO_LONG",
                "ERROR",
                aid,
                f"assertion_text is overly broad ({len(a_words)} words, {len(a_text)} chars).",
                "Compress or split into focused atomic assertions (target 8–40 words).",
            )
        elif len(a_words) > 42:
            add_finding(
                "atomicity",
                "ATOM_LENGTH_WARNING",
                "WARNING",
                aid,
                f"assertion_text is lengthy ({len(a_words)} words); review whether it bundles two claims.",
                "Consider splitting secondary outcomes or moving long caveats into conditions_and_scope.",
            )

        # Semicolon compound check
        if ";" in a_text:
            semi_parts = [p.strip() for p in a_text.split(";") if p.strip()]
            if len(semi_parts) >= 2 and all(len(tokenize_words(p)) >= 4 for p in semi_parts[:2]):
                item_atomic_ok = False
                add_finding(
                    "atomicity",
                    "ATOM_COMPOUND_CLAUSE",
                    "ERROR",
                    aid,
                    "assertion_text chains multiple semicolon-separated finite clauses.",
                    "Split semicolon-joined outcomes into independent atomic Nanopublications.",
                )
        elif COMPOUND_JOINER_RE.search(a_text) and len(a_words) >= 18:
            item_atomic_ok = False
            add_finding(
                "atomicity",
                "ATOM_COMPOUND_CLAUSE",
                "ERROR",
                aid,
                "assertion_text appears to bundle contrasting or additive claims using a multi-clause joiner (whereas/however/furthermore).",
                "Split contrasting or additive claims into separate atomic assertions with explicit conditions_and_scope.",
            )

        # ==============================================================
        # DIMENSION 2: Controlled Predicate Vocabulary & Directionality
        # ==============================================================
        pred_entry = preds_by_id.get(pred)
        if pred and pred_entry is None:
            item_vocab_ok = False
            suggestion = alias_to_id.get(pred.lower()) or alias_to_id.get(pred.lower().replace(" ", "_"))
            hint = f" Suggested canonical predicate: '{suggestion}'." if suggestion else ""
            add_finding(
                "predicate_direction",
                "PRED_UNKNOWN_VOCABULARY",
                "ERROR",
                aid,
                f"Predicate '{pred}' is not in references/predicate_vocabulary.json.{hint}",
                "Replace predicate with an exact canonical ID from references/predicate_vocabulary.json.",
            )

        if subj and obj and normalize_for_match(subj) == normalize_for_match(obj):
            item_vocab_ok = False
            add_finding(
                "predicate_direction",
                "PRED_SELF_LOOP",
                "ERROR",
                aid,
                f"Subject and object are identical ('{subj}').",
                "Distinguish the intervention/entity (subject) from the measured outcome/target (object).",
            )

        if polarity not in allowed_polarities:
            item_vocab_ok = False
            add_finding(
                "predicate_direction",
                "PRED_INVALID_POLARITY",
                "ERROR",
                aid,
                f"Invalid polarity '{polarity}'. Allowed: {sorted(allowed_polarities)}.",
                "Set polarity to one of: positive, negative, null_no_effect, neutral, uncertain.",
            )

        ev_span = normalize_whitespace(str(evidence.get("evidence_span") or ""))
        if pred_entry and pred_entry.get("causality_tier") == "causal" and ev_span:
            if CORR_EVIDENCE_RE.search(ev_span) and not INTERV_EVIDENCE_RE.search(ev_span):
                item_vocab_ok = False
                add_finding(
                    "predicate_direction",
                    "PRED_CAUSAL_UPGRADE",
                    "ERROR",
                    aid,
                    f"Causal predicate '{pred}' is backed by correlational/observational evidence without interventional support.",
                    "Downgrade predicate to 'associated_with', 'correlates_with', or 'predicts' to match evidence strength.",
                )

        # Polarity conflict check
        if pred == "has_no_significant_effect_on" and polarity == "positive":
            item_vocab_ok = False
            add_finding(
                "predicate_direction",
                "PRED_POLARITY_CONFLICT",
                "ERROR",
                aid,
                "Predicate 'has_no_significant_effect_on' cannot have polarity='positive'.",
                "Use polarity='null_no_effect' for null / non-significant findings.",
            )
        elif (
            ev_span
            and NULL_EVIDENCE_RE.search(ev_span)
            and not _has_mid_sentence_contrast(ev_span)
            and pred in ("increases", "decreases", "causes", "induces", "activates", "inhibits", "outperforms", "treats")
            and polarity == "positive"
        ):
            item_vocab_ok = False
            add_finding(
                "predicate_direction",
                "PRED_POLARITY_CONFLICT",
                "ERROR",
                aid,
                f"Evidence span states a null/negative result, contradicting positive directional claim ({pred}).",
                "Change predicate to 'has_no_significant_effect_on' (polarity='null_no_effect') or align polarity with evidence.",
            )

        # ==============================================================
        # DIMENSION 3: Minimal Sufficient Evidence Grounding & Numbers
        # ==============================================================
        doc_id = str(evidence.get("doc_id") or "")
        para_id = str(evidence.get("paragraph_id") or "")
        sec_id = str(evidence.get("section_id") or "")
        ev_page = evidence.get("page")

        if doc_id not in docs_by_id:
            item_grounded_ok = False
            add_finding(
                "evidence_grounding",
                "EVID_DOC_NOT_FOUND",
                "ERROR",
                aid,
                f"Cited doc_id '{doc_id}' does not exist in source_index.json.",
                f"Use a valid doc_id from source_index.json: {sorted(docs_by_id.keys())}.",
            )

        para_rec = paras_by_id.get(para_id)
        if para_rec is None or (doc_id and para_rec.get("doc_id") != doc_id):
            item_grounded_ok = False
            add_finding(
                "evidence_grounding",
                "EVID_PARAGRAPH_NOT_FOUND",
                "ERROR",
                aid,
                f"Cited paragraph_id '{para_id}' does not exist under doc_id '{doc_id}' in source_index.json.",
                "Verify paragraph_id against /app/work/source_index.json or /app/work/sections/*.txt.",
            )
        else:
            # Verify page consistency
            indexed_page = para_rec.get("page")
            if indexed_page is not None and ev_page != indexed_page:
                item_grounded_ok = False
                add_finding(
                    "evidence_grounding",
                    "EVID_PAGE_MISMATCH",
                    "ERROR",
                    aid,
                    f"Evidence page={ev_page!r} does not match indexed PDF page={indexed_page} for '{para_id}'.",
                    f"Update evidence.page to {indexed_page}.",
                )
            elif indexed_page is None and ev_page is not None:
                item_grounded_ok = False
                add_finding(
                    "evidence_grounding",
                    "EVID_PAGE_MISMATCH",
                    "ERROR",
                    aid,
                    f"Evidence specifies fabricated page={ev_page!r} for unpaginated source '{doc_id}'.",
                    "Set evidence.page to null for non-PDF unpaginated documents.",
                )

            if sec_id and para_rec.get("section_id") and sec_id != para_rec["section_id"]:
                add_finding(
                    "evidence_grounding",
                    "EVID_SECTION_MISMATCH",
                    "WARNING",
                    aid,
                    f"Evidence section_id '{sec_id}' differs from indexed '{para_rec['section_id']}'.",
                    f"Set evidence.section_id to '{para_rec['section_id']}'.",
                )

            # Paragraph dump check (belongs to Dimension 1 atomicity)
            para_sents = para_rec.get("sentences") or []
            para_words = tokenize_words(para_rec["text"])
            if len(para_sents) >= 2 and len(para_words) >= 30 and a_words:
                overlap = len(set(a_words) & set(para_words)) / max(len(set(para_words)), 1)
                if overlap >= 0.80 and len(a_words) >= int(len(para_words) * 0.75):
                    item_atomic_ok = False
                    add_finding(
                        "atomicity",
                        "ATOM_PARAGRAPH_DUMP",
                        "ERROR",
                        aid,
                        f"assertion_text copies {overlap:.0%} of multi-sentence paragraph '{para_id}'.",
                        "Extract only one atomic claim rather than dumping an entire paragraph.",
                    )

            # Verbatim span grounding check
            span_ok, _ = _verify_span_in_paragraph(ev_span, para_rec["text"])
            if not span_ok:
                item_grounded_ok = False
                # Helpful lookup: check if span exists in another paragraph of the same doc
                found_elsewhere = None
                if doc_id in docs_by_id and ev_span:
                    for other_p in docs_by_id[doc_id].get("paragraphs", []):
                        ok2, _ = _verify_span_in_paragraph(ev_span, other_p["text"])
                        if ok2:
                            found_elsewhere = other_p["paragraph_id"]
                            break
                extra = f" Matching text found in '{found_elsewhere}'." if found_elsewhere else ""
                add_finding(
                    "evidence_grounding",
                    "EVID_SPAN_NOT_GROUNDED",
                    "ERROR",
                    aid,
                    f"evidence_span is not verbatim grounded inside cited paragraph '{para_id}'.{extra}",
                    "Copy the exact minimal verbatim quote directly from source_index.json without paraphrasing.",
                )

            # Minimal sufficient evidence span size check
            ev_sents = split_sentences(ev_span)
            ev_words = tokenize_words(ev_span)
            if len(ev_sents) > 3 or len(ev_words) > 150:
                item_grounded_ok = False
                add_finding(
                    "evidence_grounding",
                    "EVID_SPAN_TOO_BROAD",
                    "ERROR",
                    aid,
                    f"evidence_span is overly broad ({len(ev_sents)} sentences, {len(ev_words)} words).",
                    "Trim evidence_span to the minimal 1–2 verbatim sentences directly justifying this assertion.",
                )
            elif len(ev_sents) >= 3 and len(ev_words) > 90:
                add_finding(
                    "evidence_grounding",
                    "EVID_SPAN_MINIMALITY_WARNING",
                    "WARNING",
                    aid,
                    f"evidence_span contains {len(ev_sents)} sentences ({len(ev_words)} words); check if a tighter 1–2 sentence span suffices.",
                    "Remove flanking sentences not required to entail the assertion.",
                )

        # Numeric consistency check between assertion & evidence_span
        if ev_span:
            ev_nums = set(extract_numeric_tokens(ev_span))
            claim_nums: List[str] = list(extract_numeric_tokens(a_text))
            for qv in assertion.get("quantitative_values") or []:
                if isinstance(qv, dict):
                    for qk in ("value", "uncertainty_or_ci", "p_value", "sample_size"):
                        if qv.get(qk) not in (None, ""):
                            claim_nums.extend(extract_numeric_tokens(str(qv[qk])))

            mismatched_nums = [num for num in dict.fromkeys(claim_nums) if not _num_equivalent(num, ev_nums, ev_span)]
            if mismatched_nums:
                item_grounded_ok = False
                add_finding(
                    "evidence_grounding",
                    "EVID_NUMERIC_CONFLICT",
                    "ERROR",
                    aid,
                    f"Numeric value(s) {mismatched_nums} in assertion/quantitative_values do not appear in evidence_span (evidence numbers: {sorted(ev_nums)}).",
                    "Reconcile numbers with the verbatim source quote or expand evidence_span to the sentence reporting those exact numbers.",
                )

            # Check figure/table anchor hygiene
            if FIG_TAB_MENTION_RE.search(ev_span) and not evidence.get("figure_id") and not evidence.get("table_id"):
                add_finding(
                    "evidence_grounding",
                    "EVID_MISSING_FIGURE_ANCHOR",
                    "WARNING",
                    aid,
                    "evidence_span references a Figure or Table, but both figure_id and table_id are empty.",
                    "Populate evidence.figure_id or evidence.table_id for complete traceability.",
                )

        # ==============================================================
        # DIMENSION 4: Direct vs Indirect Evidence Discipline
        # ==============================================================
        ev_type = str(evidence.get("evidence_type") or "").strip()
        conf = str(evidence.get("confidence") or "").strip()
        rationale = normalize_whitespace(str(evidence.get("confidence_rationale") or ""))

        if ev_type not in allowed_ev_types:
            add_finding(
                "evidence_discipline",
                "TYPE_INVALID_EVIDENCE_TYPE",
                "ERROR",
                aid,
                f"Invalid evidence_type '{ev_type}'. Allowed: {sorted(allowed_ev_types)}.",
                "Classify evidence_type accurately using the controlled 6-value enum.",
            )
        if conf not in allowed_confidences:
            add_finding(
                "evidence_discipline",
                "TYPE_INVALID_CONFIDENCE",
                "ERROR",
                aid,
                f"Invalid confidence '{conf}'. Allowed: {sorted(allowed_confidences)}.",
                "Set confidence to high, medium, low, or uncertain.",
            )
        if len(rationale) < 10:
            add_finding(
                "evidence_discipline",
                "TYPE_MISSING_RATIONALE",
                "ERROR",
                aid,
                "confidence_rationale is missing or too terse (< 10 chars).",
                "State an auditable rationale citing study design, directness, statistics, or caveats.",
            )

        if ev_type == "direct_evidence" and ev_span:
            if PRIOR_WORK_ATTR_RE.search(ev_span) and not PRESENT_STUDY_RE.search(ev_span):
                add_finding(
                    "evidence_discipline",
                    "TYPE_CITED_WORK_AS_DIRECT",
                    "ERROR",
                    aid,
                    "evidence_span attributes the finding to prior literature, yet evidence_type is 'direct_evidence'.",
                    "Reclassify evidence_type to 'cited_prior_work' and record supporting_citations.",
                )
            if STRONG_HYPOTHESIS_RE.search(ev_span):
                add_finding(
                    "evidence_discipline",
                    "TYPE_HEDGED_AS_DIRECT",
                    "ERROR",
                    aid,
                    "evidence_span expresses an untested hypothesis/speculation, yet evidence_type is 'direct_evidence'.",
                    "Reclassify evidence_type to 'author_hypothesis' and lower confidence.",
                )
            elif SOFT_HEDGE_RE.search(ev_span) and conf == "high":
                add_finding(
                    "evidence_discipline",
                    "TYPE_HEDGED_HIGH_CONFIDENCE",
                    "WARNING",
                    aid,
                    "evidence_span uses hedged/speculative wording while confidence is set to 'high'.",
                    "Consider evidence_type='indirect_inference' or confidence='medium'/'low'.",
                )

        # ==============================================================
        # DIMENSION 5: Provenance Completeness & Anti-Fabrication
        # ==============================================================
        req_prov_fields = ("doc_id", "title", "authors", "year", "identifier", "version", "source_locator", "license")
        missing_prov: List[str] = []
        for pf in req_prov_fields:
            val = prov.get(pf)
            if val is None or val == "" or val == []:
                missing_prov.append(pf)
        if missing_prov:
            item_prov_ok = False
            add_finding(
                "provenance",
                "PROV_MISSING_FIELD",
                "ERROR",
                aid,
                f"Provenance is missing/empty required field(s): {', '.join(missing_prov)}.",
                "Fill every verified metadata field from source_index.json, or explicitly write 'not_reported'.",
            )

        if prov.get("doc_id") and doc_id and prov.get("doc_id") != doc_id:
            item_prov_ok = False
            add_finding(
                "provenance",
                "PROV_DOC_MISMATCH",
                "ERROR",
                aid,
                f"provenance.doc_id ('{prov.get('doc_id')}') != evidence.doc_id ('{doc_id}').",
                "Ensure provenance record matches the cited evidence document.",
            )

        # Anti-fabrication check on identifier & year against source_index + full text + case.json
        if doc_id in docs_by_id:
            idx_prov = docs_by_id[doc_id].get("provenance") or {}
            full_lower = doc_full_text_lower.get(doc_id, "")

            ident = str(prov.get("identifier") or "").strip()
            if ident and ident != NOT_REPORTED:
                ident_core = re.sub(r"^(?:doi:|pmid:|arxiv:)\s*", "", ident, flags=re.IGNORECASE).lower()
                idx_ident = str(idx_prov.get("identifier") or "").lower()
                if (
                    ident.lower() != idx_ident
                    and ident_core not in full_lower
                    and ident_core not in case_json_text
                ):
                    item_prov_ok = False
                    add_finding(
                        "provenance",
                        "PROV_FABRICATED_METADATA",
                        "ERROR",
                        aid,
                        f"Provenance identifier '{ident}' was not found in document metadata, text, or case.json.",
                        "Verify identifier strictly against source text; use 'not_reported' if absent.",
                    )

            yr = prov.get("year")
            if isinstance(yr, int):
                idx_yr = idx_prov.get("year")
                yr_str = str(yr)
                if yr != idx_yr and yr_str not in full_lower and yr_str not in case_json_text:
                    item_prov_ok = False
                    add_finding(
                        "provenance",
                        "PROV_FABRICATED_METADATA",
                        "ERROR",
                        aid,
                        f"Provenance year {yr} was not found in document metadata, text, or case.json.",
                        "Use only a year verified in the source document or write 'not_reported'.",
                    )

        if np_obj.get("nanopub_id"):
            if not re.fullmatch(r"urn:nanopub:sha256:[0-9a-f]{16,64}", str(np_obj["nanopub_id"])):
                item_prov_ok = False
                add_finding(
                    "provenance",
                    "PROV_INVALID_NANOPUB_ID",
                    "ERROR",
                    aid,
                    f"Malformed nanopub_id '{np_obj['nanopub_id']}'.",
                    "Let export_nanopubs.py compute canonical urn:nanopub:sha256:<hex16>.",
                )

        # Register for Dimension 6 deduplication
        fp = compute_semantic_fingerprint(assertion, doc_id=doc_id)
        exact_fp_groups[fp].append(aid)
        near_candidates.append(
            (aid, doc_id, pred, polarity, normalize_for_match(scope), tokenize_words(f"{subj} {obj}"))
        )

        if item_atomic_ok:
            atomic_pass += 1
        if item_vocab_ok:
            vocab_pass += 1
        if item_grounded_ok:
            grounded_pass += 1
        if item_prov_ok:
            prov_pass += 1

    # ==============================================================
    # DIMENSION 6: Duplicate & Near-Duplicate Assertion Detection
    # ==============================================================
    duplicate_groups: List[Dict[str, Any]] = []
    exact_pairs: Set[Tuple[str, str]] = set()

    for fp, aids in exact_fp_groups.items():
        if len(aids) > 1:
            duplicate_groups.append(
                {
                    "match_type": "exact",
                    "assertion_ids": aids,
                    "reason": f"Identical canonical (doc_id, subject, predicate, object, polarity, scope) fingerprint '{fp}'.",
                }
            )
            for i_a in range(len(aids)):
                for j_a in range(i_a + 1, len(aids)):
                    exact_pairs.add((aids[i_a], aids[j_a]))
            add_finding(
                "deduplication",
                "DUP_EXACT",
                "ERROR",
                ",".join(aids),
                f"Exact duplicate assertions detected: {aids}.",
                "Merge duplicates into the highest-specificity empirical record (e.g. Results over Abstract) and log in merge_history/change_records.",
            )

    for i_c in range(len(near_candidates)):
        a1, d1, p1, pol1, sc1, tok1 = near_candidates[i_c]
        for j_c in range(i_c + 1, len(near_candidates)):
            a2, d2, p2, pol2, sc2, tok2 = near_candidates[j_c]
            if (a1, a2) in exact_pairs or (a2, a1) in exact_pairs:
                continue
            if d1 == d2 and p1 == p2 and pol1 == pol2 and sc1 == sc2:
                sim = jaccard_similarity(tok1, tok2)
                if sim >= 0.80:
                    duplicate_groups.append(
                        {
                            "match_type": "near_duplicate",
                            "assertion_ids": [a1, a2],
                            "reason": f"Same doc/predicate/polarity/scope with high subject+object overlap (Jaccard={sim:.2f}).",
                        }
                    )
                    add_finding(
                        "deduplication",
                        "DUP_NEAR",
                        "WARNING",
                        f"{a1},{a2}",
                        f"Near-duplicate assertions ({a1}, {a2}) with Jaccard={sim:.2f}.",
                        "Review whether both are distinct findings or merge into one canonical assertion.",
                    )

    # ==============================================================
    # DIMENSION 7: TriG & JSON-LD Serialization Pre-Flight Validator
    # ==============================================================
    try:
        enriched_preview = export_nanopubs.enrich_nanopublications(
            draft, provenance_registry=draft.get("provenance_registry")
        )
        trig_preview = export_nanopubs.serialize_collection_trig(
            enriched_preview, case_id=str(draft.get("case_id") or "audit_preview")
        )
        trig_errs = export_nanopubs.validate_trig_syntax(trig_preview, expected_nanopub_count=len(enriched_preview))
        for te in trig_errs:
            add_finding(
                "serialization",
                "SERIAL_TRIG_INVALID",
                "ERROR",
                "COLLECTION",
                f"RDF TriG validation error: {te}",
                "Inspect special characters, URIs, or malformed fields before exporting.",
            )

        jsonld_preview = export_nanopubs.serialize_collection_jsonld(
            enriched_preview, case_id=str(draft.get("case_id") or "audit_preview")
        )
        if not isinstance(jsonld_preview.get("@context"), dict) or not isinstance(jsonld_preview.get("@graph"), list):
            add_finding(
                "serialization",
                "SERIAL_JSONLD_INVALID",
                "ERROR",
                "COLLECTION",
                "JSON-LD output is missing valid @context or @graph.",
                "Ensure valid Nanopublication structure before serialization.",
            )
    except Exception as exc:
        add_finding(
            "serialization",
            "SERIAL_TRIG_INVALID",
            "ERROR",
            "COLLECTION",
            f"Serialization dry-run crashed: {type(exc).__name__}: {exc}",
            "Inspect malformed data types inside nanopubs_draft.json.",
        )

    total = len(nanopubs)
    err_count = sum(1 for f in findings if f["severity"] == "ERROR")
    warn_count = sum(1 for f in findings if f["severity"] == "WARNING")
    info_count = sum(1 for f in findings if f["severity"] == "INFO")

    dim_scores: Dict[str, Dict[str, Any]] = {}
    for d in dimensions:
        ec = dim_counts[d]["errors"]
        wc = dim_counts[d]["warnings"]
        dim_scores[d] = {
            "errors": ec,
            "warnings": wc,
            "status": "fail" if ec > 0 else ("warn" if wc > 0 else "pass"),
        }

    report = {
        "schema_version": SCHEMA_VERSION,
        "case_id": str(draft.get("case_id") or source_index.get("case_id") or "unknown_case"),
        "audited_at": utc_now_iso(),
        "passed": err_count == 0,
        "strict_mode": strict,
        "summary": {
            "total_nanopubs": total,
            "error_count": err_count,
            "warning_count": warn_count,
            "info_count": info_count,
            "grounded_ratio": round(grounded_pass / total, 4) if total else 1.0,
            "atomic_ratio": round(atomic_pass / total, 4) if total else 1.0,
            "vocabulary_compliance_ratio": round(vocab_pass / total, 4) if total else 1.0,
            "provenance_complete_ratio": round(prov_pass / total, 4) if total else 1.0,
        },
        "dimension_scores": dim_scores,
        "duplicate_groups": duplicate_groups,
        "findings": findings,
    }
    return report


def deduplicate_draft(draft: Dict[str, Any], source_index: Dict[str, Any]) -> Tuple[Dict[str, Any], int]:
    """Deterministically merge exact duplicate Nanopublications, preferring empirical Results over Abstract."""
    paras_by_id = {
        p["paragraph_id"]: p
        for doc in source_index.get("documents", [])
        for p in doc.get("paragraphs", [])
    }

    def priority_key(np_obj: Dict[str, Any]) -> Tuple[int, int, str]:
        e = np_obj.get("evidence") or {}
        p = paras_by_id.get(str(e.get("paragraph_id") or ""), {})
        sec = str(p.get("section_title") or e.get("section_title") or "").lower()
        sec_rank = 3 if any(k in sec for k in ("result", "experiment", "finding", "table")) else (
            2 if "discussion" in sec else (1 if "abstract" in sec else 0)
        )
        qv_count = len((np_obj.get("assertion") or {}).get("quantitative_values") or [])
        return (-sec_rank, -qv_count, str(np_obj.get("assertion_id") or ""))

    groups: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    order: List[str] = []
    for np_obj in draft.get("nanopublications") or []:
        doc_id = str((np_obj.get("evidence") or {}).get("doc_id") or "")
        fp = compute_semantic_fingerprint(np_obj.get("assertion") or {}, doc_id=doc_id)
        if fp not in groups:
            order.append(fp)
        groups[fp].append(np_obj)

    merged_list: List[Dict[str, Any]] = []
    change_records = list(draft.get("change_records") or [])
    merged_count = 0

    for fp in order:
        items = groups[fp]
        if len(items) == 1:
            merged_list.append(items[0])
            continue
        ranked = sorted(items, key=priority_key)
        keeper = dict(ranked[0])
        dropped_ids = [str(x.get("assertion_id") or "dup") for x in ranked[1:]]
        history = list(keeper.get("merge_history") or [])
        history.extend(dropped_ids)
        keeper["merge_history"] = history
        merged_list.append(keeper)
        merged_count += len(dropped_ids)
        change_records.append(
            {
                "timestamp": utc_now_iso(),
                "action": "deduplicate_merge",
                "target": str(keeper.get("assertion_id")),
                "reason": f"Merged {len(dropped_ids)} exact duplicate assertion(s) ({', '.join(dropped_ids)}) into higher-specificity empirical record.",
                "details": f"semantic_fingerprint={fp}",
            }
        )

    out_draft = dict(draft)
    out_draft["nanopublications"] = merged_list
    out_draft["change_records"] = change_records
    return out_draft, merged_count


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Run deterministic 7-dimension Nanopublication auditor.")
    parser.add_argument("--work-dir", type=Path, default=Path("/app/work"), help="Working directory.")
    parser.add_argument("--draft", type=Path, default=None, help="Path to nanopubs_draft.json.")
    parser.add_argument("--strict", action="store_true", help="Exit with code 1 if any ERROR finding exists.")
    args = parser.parse_args(argv)

    manifest = read_json(args.work_dir / "manifest.json")
    source_index = read_json(args.work_dir / "source_index.json")
    draft_path = args.draft or (args.work_dir / "nanopubs_draft.json")
    draft = read_json(draft_path)

    report = audit_collection(
        draft=draft,
        source_index=source_index,
        case_data=manifest.get("case_data"),
        strict=args.strict,
    )
    write_json_atomic(args.work_dir / "audit_report.json", report)

    s = report["summary"]
    print(
        f"[audit] case_id={report['case_id']} passed={report['passed']} "
        f"nanopubs={s['total_nanopubs']} errors={s['error_count']} warnings={s['warning_count']} "
        f"grounded={s['grounded_ratio']:.0%} atomic={s['atomic_ratio']:.0%}"
    )
    for f in report["findings"][:20]:
        print(f"  - [{f['severity']}] {f['code']} ({f['assertion_id']}): {f['message']}")
    if len(report["findings"]) > 20:
        print(f"  ... ({len(report['findings']) - 20} more findings in audit_report.json)")

    if args.strict and not report["passed"]:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
