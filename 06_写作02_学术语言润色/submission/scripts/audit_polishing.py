#!/usr/bin/env python3
"""Stage 4: Deterministic 9-Axis Academic Polishing Auditor.

Audits polished batches against baseline manuscript units, locked terminology, and target register:
  1. STRUCTURE           - Sentence bijection, non-empty outputs, LaTeX brace balance & macros
  2. GRAMMAR_CORRECTNESS - Unambiguous English academic grammar defects (agreement, existential, doubled words, articles)
  3. INVARIANT           - 100% conservation of numbers, units, ±, %, p-values, citations, cross-refs, math
  4. HEDGING             - 5-tier epistemic/hedging strength conservation
  5. CAUSALITY           - Correlation vs. causation conservation
  6. POLARITY_SCOPE      - Negation, null significance, restrictive scope & condition conservation
  7. TERMINOLOGY         - Full-manuscript locked glossary, acronym first-mention lifecycle, spelling standard
  8. REGISTER_HYPE       - Residual promotional hype, colloquialisms, inappropriate contractions
  9. MINIMAL_EDIT_LEDGER - Edit ratio guard, controlled edit_types, and concrete rationale verification
"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse
import re
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from common import (
    SCHEMA_VERSION,
    US_UK_SPELLING_PAIRS,
    VAGUE_RATIONALES,
    VALID_EDIT_TYPES,
    classify_causality,
    classify_epistemic_strength,
    compute_edit_ratio,
    detect_grammar_defects,
    detect_hype_phrases_by_severity,
    extract_acronyms,
    extract_invariants,
    extract_negation_scope,
    has_equivalent_morphological_negation,
    load_style_profiles,
    multiset_diff,
    read_json,
    tokenize_for_diff,
    write_json_atomic,
    write_text_atomic,
)


def _normalize_author_year(item: str) -> str:
    s = item.lower().strip()
    s = s.replace("&", " and ")
    s = re.sub(r"\bet\s+al\.?", "et al", s)
    s = re.sub(r",", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def _normalize_rationale_check(text: str) -> str:
    s = text.strip().lower()
    s = re.sub(r"[.!?,;。！？，；:：\"'()（）]+", "", s).strip()
    return s


_CONCRETE_ARROW_RATIONALE_RE = re.compile(
    r"['\"`“‘]?[\w\u4e00-\u9fff\-]+['\"`”’]?\s*(?:->|→|=>)\s*['\"`“‘]?[\w\u4e00-\u9fff\-]+"
)
_QUOTED_TOKEN_RE = re.compile(r"['\"`“‘][^'\"`”’]{1,80}['\"`”’]")


def _is_vague_rationale(rationale: str) -> bool:
    norm = _normalize_rationale_check(rationale)
    if not norm:
        return True
    if norm in VAGUE_RATIONALES:
        return True
    # Concrete before -> after substitution evidence (e.g., "Fixed 'shows' -> 'show'")
    if _CONCRETE_ARROW_RATIONALE_RE.search(rationale):
        return False
    cjk_len = len(re.findall(r"[\u4e00-\u9fff]", norm))
    en_words = re.findall(r"[a-z]{2,}", norm)
    # Concise rationale citing a specific quoted token (e.g., "Removed 'amazing'", "将“很厉害”改为“显著”")
    if _QUOTED_TOKEN_RE.search(rationale) and (len(en_words) >= 2 or cjk_len >= 3):
        return False
    if cjk_len >= 6:
        return False
    if len(en_words) >= 4 and len(norm) >= 18:
        return False
    return True


def _contains_forbidden_variant(text: str, forbidden: str, preferred: str) -> bool:
    """Check if forbidden variant appears outside occurrences of preferred_form."""
    if not forbidden.strip():
        return False
    # Mask preferred_form so e.g. 'metal-organic framework' isn't falsely matched by a substring
    masked = re.sub(re.escape(preferred), " __PREF__ ", text, flags=re.I) if preferred else text
    if re.search(r"[\u4e00-\u9fff]", forbidden):
        return forbidden in masked
    return bool(re.search(rf"(?<![A-Za-z0-9\-]){re.escape(forbidden)}(?![A-Za-z0-9\-])", masked, re.I))


def load_polished_edits(work_dir: Path, polished_file: Optional[Path] = None) -> Tuple[List[Dict[str, Any]], List[str]]:
    edits: List[Dict[str, Any]] = []
    loaded_files: List[str] = []

    if polished_file is not None:
        obj = read_json(polished_file)
        loaded_files.append(str(polished_file))
        if isinstance(obj, dict) and isinstance(obj.get("edits"), list):
            edits.extend(obj["edits"])
        elif isinstance(obj, list):
            edits.extend(obj)
        return edits, loaded_files

    batches_dir = work_dir / "batches"
    if batches_dir.is_dir():
        for p in sorted(batches_dir.glob("batch_*_polished.json")):
            obj = read_json(p)
            loaded_files.append(str(p))
            if isinstance(obj, dict) and isinstance(obj.get("edits"), list):
                edits.extend(obj["edits"])
            elif isinstance(obj, list):
                edits.extend(obj)

    single_fallback = work_dir / "polished_units.json"
    if not edits and single_fallback.is_file():
        obj = read_json(single_fallback)
        loaded_files.append(str(single_fallback))
        if isinstance(obj, dict) and isinstance(obj.get("edits"), list):
            edits.extend(obj["edits"])
        elif isinstance(obj, list):
            edits.extend(obj)

    return edits, loaded_files


def audit_polishing(work_dir: Path, polished_file: Optional[Path] = None) -> Dict[str, Any]:
    units = read_json(work_dir / "manuscript_units.json")
    locked_path = work_dir / "terminology_locked.json"
    locked = (
        read_json(locked_path)
        if locked_path.is_file()
        else {"terms": [], "acronyms": [], "conflicts": [], "spelling_standard": "unspecified"}
    )
    style_cfg = load_style_profiles()
    target_genre = units.get("target_genre", "unspecified_default_academic")
    profile = style_cfg["profiles"].get(target_genre, style_cfg["profiles"]["unspecified_default_academic"])
    polishing_mode = units.get("polishing_mode", "standard_academic_polish")

    max_edit_ratio = (
        profile.get("max_recommended_edit_ratio_minimal", 0.55)
        if polishing_mode == "minimal_copyedit"
        else profile.get("max_recommended_edit_ratio_standard", 0.68)
    )

    raw_edits, loaded_files = load_polished_edits(work_dir, polished_file)

    defects: List[Dict[str, Any]] = []
    axis_counts: Dict[str, int] = {
        "STRUCTURE": 0,
        "GRAMMAR_CORRECTNESS": 0,
        "INVARIANT": 0,
        "HEDGING": 0,
        "CAUSALITY": 0,
        "POLARITY_SCOPE": 0,
        "TERMINOLOGY": 0,
        "REGISTER_HYPE": 0,
        "MINIMAL_EDIT_LEDGER": 0,
    }

    def add_defect(
        axis: str,
        code: str,
        severity: str,
        sent_id: str,
        message: str,
        evidence: Optional[Dict[str, Any]] = None,
        repair_hint: str = "",
    ) -> None:
        axis_counts[axis] = axis_counts.get(axis, 0) + 1
        defects.append(
            {
                "axis": axis,
                "code": code,
                "severity": severity,
                "sent_id": sent_id,
                "message": message,
                "evidence": evidence or {},
                "repair_hint": repair_hint,
            }
        )

    baseline_sents: List[Dict[str, Any]] = units.get("sentences", [])
    baseline_by_id: Dict[str, Dict[str, Any]] = {s["sent_id"]: s for s in baseline_sents}
    edit_by_id: Dict[str, Dict[str, Any]] = {}

    if units.get("parse_status") == "failed" or (not baseline_sents and not units.get("source_file")):
        add_defect(
            "STRUCTURE",
            "MISSING_SOURCE_MANUSCRIPT",
            "CRITICAL",
            "DOCUMENT",
            "Primary manuscript is missing or unreadable; no sentences available for polishing audit.",
            {"missing_information": units.get("missing_information", [])},
            "Provide a valid readable primary manuscript file and re-run prepare.",
        )

    # Axis 1a: Check duplicates and orphan sent_ids
    for e in raw_edits:
        sid = str(e.get("sent_id", "")).strip()
        if not sid:
            add_defect(
                "STRUCTURE",
                "MISSING_SENT_ID",
                "ERROR",
                "UNKNOWN",
                "Polished edit record is missing 'sent_id'.",
                {"record": e},
                "Add the exact P{para}_S{sent} identifier from manuscript_units.json.",
            )
            continue
        if sid not in baseline_by_id:
            add_defect(
                "STRUCTURE",
                "ORPHAN_SENT_ID",
                "ERROR",
                sid,
                f"Polished edit references unknown sent_id '{sid}' not present in manuscript_units.json.",
                {},
                "Remove invented sent_id or align it with the exact scaffold sent_id.",
            )
            continue
        if sid in edit_by_id:
            add_defect(
                "STRUCTURE",
                "DUPLICATE_SENT_ID",
                "ERROR",
                sid,
                f"Duplicate polished entries found for '{sid}'.",
                {},
                "Keep exactly one polished record per sent_id.",
            )
            continue
        edit_by_id[sid] = e

    # Track global manuscript sweeps
    polished_ordered: List[Tuple[str, str]] = []
    pol_acr_defs: Dict[str, List[Tuple[str, str]]] = defaultdict(list)
    pol_acr_uses: Dict[str, List[str]] = defaultdict(list)
    sent_order = {s["sent_id"]: idx for idx, s in enumerate(baseline_sents)}

    edit_ratios: List[float] = []
    modified_count = 0
    unchanged_count = 0
    author_confirm_count = 0
    per_sentence_metrics: Dict[str, Dict[str, Any]] = {}

    for base in baseline_sents:
        sid = base["sent_id"]
        orig = base["original"]
        edit = edit_by_id.get(sid)

        if edit is None:
            add_defect(
                "STRUCTURE",
                "DROPPED_SENTENCE",
                "CRITICAL",
                sid,
                f"Sentence '{sid}' from source manuscript is missing in polished batches.",
                {"original": orig},
                f"Restore '{sid}' in the corresponding batch polished JSON without dropping source content.",
            )
            continue

        pol = str(edit.get("polished", ""))
        edit_types = edit.get("edit_types") or []
        rationale = str(edit.get("rationale", ""))
        needs_conf = bool(edit.get("needs_author_confirmation", False))
        if needs_conf:
            author_confirm_count += 1

        if orig.strip() and not pol.strip():
            add_defect(
                "STRUCTURE",
                "EMPTY_POLISHED_SENTENCE",
                "CRITICAL",
                sid,
                f"Polished text for '{sid}' is empty while original text is non-empty.",
                {"original": orig},
                "Restore sentence content; never silently delete a source sentence.",
            )
            continue

        polished_ordered.append((sid, pol))
        ratio = compute_edit_ratio(orig, pol)
        edit_ratios.append(ratio)
        is_modified = orig.strip() != pol.strip()
        if is_modified:
            modified_count += 1
        else:
            unchanged_count += 1

        # Compute polished signals
        orig_inv = base["invariants"]
        pol_inv = extract_invariants(pol)
        orig_ep = base["epistemic"]
        pol_ep = classify_epistemic_strength(pol)
        orig_caus = base["causality"]
        pol_caus = classify_causality(pol)
        orig_ns = base["negation_scope"]
        pol_ns = extract_negation_scope(pol)

        per_sentence_metrics[sid] = {
            "edit_ratio": ratio,
            "modified": is_modified,
            "epistemic_before": orig_ep,
            "epistemic_after": pol_ep,
            "causality_before": orig_caus["class"],
            "causality_after": pol_caus["class"],
            "needs_author_confirmation": needs_conf,
        }

        # --- AXIS 1b: LaTeX brace balance & critical macros ---
        ob = orig_inv["brace_balance"]
        pb = pol_inv["brace_balance"]
        if ob["balance"] != pb["balance"] or (units.get("source_format") == "latex" and pb["balance"] != 0):
            add_defect(
                "STRUCTURE",
                "LATEX_BRACE_IMBALANCE",
                "CRITICAL",
                sid,
                f"Unbalanced or altered curly braces in '{sid}' (before={ob}, after={pb}).",
                {"original": orig, "polished": pol, "before": ob, "after": pb},
                "Restore exact LaTeX/markup brace pairing '{...}'.",
            )
        miss_macros, _ = multiset_diff(orig_inv.get("critical_latex_macros", []), pol_inv.get("critical_latex_macros", []))
        if miss_macros:
            add_defect(
                "STRUCTURE",
                "LATEX_MACRO_DROPPED",
                "CRITICAL",
                sid,
                f"Protected LaTeX command(s) dropped in '{sid}': {miss_macros}.",
                {"missing_macros": miss_macros, "original": orig, "polished": pol},
                "Restore all protected LaTeX macros (\\cite, \\ref, \\label, etc.) verbatim.",
            )

        # --- AXIS 1c: Deterministic Grammatical Correctness Guard ---
        grammar_hits = detect_grammar_defects(pol)
        for g in grammar_hits:
            add_defect(
                "GRAMMAR_CORRECTNESS",
                "UNRESOLVED_GRAMMAR_ERROR",
                "ERROR",
                sid,
                f"Unresolved grammatical defect ({g['rule']}) in '{sid}': '{g['matched']}' — {g['explanation']}",
                {
                    "rule": g["rule"],
                    "matched": g["matched"],
                    "explanation": g["explanation"],
                    "suggested_fix": g["suggested_fix"],
                    "polished": pol,
                },
                f"Fix '{g['matched']}' -> '{g['suggested_fix']}' via minimal grammar edit while preserving all invariants.",
            )

        # --- AXIS 2: Protected Invariant Conservation ---
        invariant_checks = [
            ("math_spans", "MATH_SPAN_MUTATED", "Inline/display math expression altered or dropped."),
            ("latex_cite_keys", "LATEX_CITATION_MUTATED", "LaTeX citation key(s) altered or dropped."),
            ("numeric_citations", "NUMERIC_CITATION_MUTATED", "Numeric bracket citation(s) altered or dropped."),
            ("latex_refs", "LATEX_REF_MUTATED", "LaTeX cross-reference label(s) altered or dropped."),
            ("cross_refs", "CROSS_REF_MUTATED", "Figure/Table/Equation/Section cross-reference altered or dropped."),
            ("p_values", "P_VALUE_MUTATED", "Statistical p-value altered or dropped."),
            ("uncertainties", "UNCERTAINTY_MUTATED", "Numeric uncertainty (±) altered or dropped."),
            ("percentages", "PERCENTAGE_MUTATED", "Percentage value altered or dropped."),
            ("units", "UNIT_MUTATED", "Measurement unit altered or dropped."),
            ("numbers", "NUMBER_MUTATED", "Numeric measurement/quantity altered, dropped, or invented."),
        ]
        for field, code, desc in invariant_checks:
            missing, added = multiset_diff(orig_inv.get(field, []), pol_inv.get(field, []))
            if missing or added:
                add_defect(
                    "INVARIANT",
                    code,
                    "CRITICAL",
                    sid,
                    f"{desc} Missing={missing}, Added={added}.",
                    {"field": field, "missing": missing, "added": added, "original": orig, "polished": pol},
                    f"Restore exact original {field} values without modifying facts, metrics, units, or citations.",
                )

        # Author-year citations (normalized & vs and)
        ay_before = [_normalize_author_year(x) for x in orig_inv.get("author_year_citations", [])]
        ay_after = [_normalize_author_year(x) for x in pol_inv.get("author_year_citations", [])]
        ay_miss, ay_add = multiset_diff(ay_before, ay_after)
        if ay_miss or ay_add:
            add_defect(
                "INVARIANT",
                "AUTHOR_YEAR_CITATION_MUTATED",
                "CRITICAL",
                sid,
                f"Author-year citation(s) altered or dropped. Missing={ay_miss}, Added={ay_add}.",
                {"missing": ay_miss, "added": ay_add, "original": orig, "polished": pol},
                "Preserve every author-year citation exactly as cited in source.",
            )

        # --- AXIS 3: 5-Tier Epistemic / Hedging Strength Conservation ---
        t_before = orig_ep["tier"]
        t_after = pol_ep["tier"]
        if t_before > 0 and t_after > t_before:
            add_defect(
                "HEDGING",
                "HEDGING_UPGRADED",
                "CRITICAL",
                sid,
                (
                    f"Epistemic claim strength strengthened illegally in '{sid}': "
                    f"Tier {t_before} ({orig_ep['label']}) -> Tier {t_after} ({pol_ep['label']})."
                ),
                {
                    "before": orig_ep,
                    "after": pol_ep,
                    "original": orig,
                    "polished": pol,
                },
                f"Recalibrate verb/modal so epistemic strength stays at Tier {t_before} ({orig_ep['label']}).",
            )
        elif t_before == 0 and t_after >= 4:
            add_defect(
                "HEDGING",
                "UNWARRANTED_EPISTEMIC_BOOST",
                "CRITICAL",
                sid,
                (
                    f"Neutral statement in '{sid}' was inflated to Tier {t_after} ({pol_ep['label']}) "
                    f"via markers {pol_ep['markers']}."
                ),
                {"before": orig_ep, "after": pol_ep, "original": orig, "polished": pol},
                "Remove injected certainty boosters and keep neutral descriptive strength.",
            )
        elif t_before in (1, 2) and t_after == 0:
            add_defect(
                "HEDGING",
                "HEDGING_STRIPPED",
                "CRITICAL",
                sid,
                (
                    f"Cautious hedge (Tier {t_before} {orig_ep['label']}: {orig_ep['markers']}) was stripped "
                    f"into an unhedged categorical statement in '{sid}'."
                ),
                {"before": orig_ep, "after": pol_ep, "original": orig, "polished": pol},
                "Retain original tentative/speculative hedging modality (e.g. 'may', 'might', 'suggest').",
            )
        elif t_before == 5 and t_after in (3, 4):
            if "hype_removal" in set(edit_types) and needs_conf:
                pass
            elif t_after == 3:
                add_defect(
                    "HEDGING",
                    "HEDGING_WEAKENED",
                    "CRITICAL",
                    sid,
                    (
                        f"Established claim strength weakened sharply in '{sid}': "
                        f"Tier {t_before} ({orig_ep['label']}) -> Tier {t_after} ({pol_ep['label']})."
                    ),
                    {"before": orig_ep, "after": pol_ep, "original": orig, "polished": pol},
                    "To soften a Tier 5 absolute/hype claim to Tier 3, include 'hype_removal' in edit_types and set needs_author_confirmation=true; otherwise restore Tier 5/4 confidence.",
                )
            elif not ({"hype_removal", "register_academic_tone"} & set(edit_types) and needs_conf):
                add_defect(
                    "HEDGING",
                    "HYPE_SOFTENING_UNFLAGGED",
                    "WARNING",
                    sid,
                    f"Tier 5 absolute claim softened to Tier 4 in '{sid}' without 'hype_removal' + needs_author_confirmation=true.",
                    {"before": orig_ep, "after": pol_ep},
                    "Include 'hype_removal' in edit_types and set needs_author_confirmation=true for author review.",
                )
        elif t_before >= 3 and t_after > 0 and (t_before - t_after) >= 2:
            add_defect(
                "HEDGING",
                "HEDGING_WEAKENED",
                "CRITICAL",
                sid,
                (
                    f"Established claim strength weakened sharply in '{sid}': "
                    f"Tier {t_before} ({orig_ep['label']}) -> Tier {t_after} ({pol_ep['label']})."
                ),
                {"before": orig_ep, "after": pol_ep, "original": orig, "polished": pol},
                f"Restore original confidence level Tier {t_before} ({orig_ep['label']}).",
            )

        # --- AXIS 4: Causality vs Correlation Conservation ---
        c_before = orig_caus["class"]
        c_after = pol_caus["class"]
        if c_before == "correlation" and c_after in ("causation", "mixed"):
            add_defect(
                "CAUSALITY",
                "CAUSALITY_UPGRADE",
                "CRITICAL",
                sid,
                (
                    f"Correlational statement ({orig_caus['correlation_markers']}) improperly upgraded to causal claim "
                    f"({pol_caus['causation_markers']}) in '{sid}'."
                ),
                {"before": orig_caus, "after": pol_caus, "original": orig, "polished": pol},
                "Replace causal verb ('causes'/'drives'/'leads to') with correlational phrasing ('associated with'/'correlated with').",
            )
        elif c_before == "causation" and c_after == "correlation":
            add_defect(
                "CAUSALITY",
                "CAUSALITY_DOWNGRADE",
                "ERROR",
                sid,
                (
                    f"Explicit causal mechanism ({orig_caus['causation_markers']}) weakened to mere correlation "
                    f"({pol_caus['correlation_markers']}) in '{sid}'."
                ),
                {"before": orig_caus, "after": pol_caus, "original": orig, "polished": pol},
                "Preserve original mechanistic causal phrasing.",
            )

        # --- AXIS 5: Negation, Null Significance & Scope Conservation ---
        if orig_ns["has_null_significance"] and not pol_ns["has_null_significance"]:
            add_defect(
                "POLARITY_SCOPE",
                "NULL_SIGNIFICANCE_LOST",
                "CRITICAL",
                sid,
                f"Statistical non-significance / null-effect qualifier lost in '{sid}'.",
                {"before": orig_ns, "after": pol_ns, "original": orig, "polished": pol},
                "Restore explicit non-significance phrasing (e.g., 'did not significantly reduce').",
            )
        elif orig_ns["has_negation"] != pol_ns["has_negation"] and not has_equivalent_morphological_negation(orig, pol):
            add_defect(
                "POLARITY_SCOPE",
                "NEGATION_POLARITY_DRIFT",
                "CRITICAL",
                sid,
                f"Negation polarity flipped in '{sid}' (before={orig_ns['negation_tokens']}, after={pol_ns['negation_tokens']}).",
                {"before": orig_ns, "after": pol_ns, "original": orig, "polished": pol},
                "Verify polarity and preserve every negation cue from the original sentence.",
            )

        missing_scopes = sorted(set(orig_ns["scope_families"]) - set(pol_ns["scope_families"]))
        if missing_scopes:
            add_defect(
                "POLARITY_SCOPE",
                "SCOPE_CONDITION_DROPPED",
                "CRITICAL",
                sid,
                f"Restrictive scope/condition qualifier(s) dropped in '{sid}': {missing_scopes}.",
                {"before": orig_ns, "after": pol_ns, "original": orig, "polished": pol},
                f"Restore limiting qualifier(s) {orig_ns['scope_tokens']} so claim scope is not over-generalized.",
            )

        # --- AXIS 6a: Per-sentence Locked Terminology & Spelling Sweep ---
        for term in locked.get("terms", []):
            pref = term.get("preferred_form", "")
            authority = str(term.get("authority", ""))
            is_auto_mined = authority == "manuscript_auto_mined_majority"
            for fv in term.get("forbidden_variants", []):
                if _contains_forbidden_variant(pol, fv, pref):
                    add_defect(
                        "TERMINOLOGY",
                        "TERMINOLOGY_DRIFT",
                        "WARNING" if is_auto_mined else "ERROR",
                        sid,
                        f"Drifted/forbidden term variant '{fv}' remains in '{sid}'; locked canonical form is '{pref}'.",
                        {"forbidden_variant": fv, "preferred_form": pref, "authority": authority, "polished": pol},
                        f"Replace '{fv}' with locked canonical term '{pref}'.",
                    )

        # Collect polished acronyms for full-manuscript lifecycle check
        p_defs, p_uses = extract_acronyms(pol)
        for d in p_defs:
            pol_acr_defs[d["acronym"]].append((sid, d["expansion"]))
        for u in p_uses:
            pol_acr_uses[u].append(sid)

        # Spelling standard enforcement (downgrade capitalized proper nouns like 'Gray et al.' to WARNING)
        sp_std = locked.get("spelling_standard", "unspecified")
        if sp_std in ("US", "UK"):
            for us_w, uk_w in US_UK_SPELLING_PAIRS:
                bad_w = uk_w if sp_std == "US" else us_w
                good_w = us_w if sp_std == "US" else uk_w
                matches = list(re.finditer(rf"\b{re.escape(bad_w)}\b", pol, re.I))
                if not matches:
                    continue
                has_prose_error = False
                for m_sp in matches:
                    tok = m_sp.group(0)
                    after = pol[m_sp.end():]
                    is_proper_noun = False
                    if tok[0].isupper() and not tok.isupper():
                        if re.match(r"^\s*(?:et\s+al\.?|\(\s*(?:19|20)\d{2}|,\s*(?:19|20)\d{2}|(?:and|&)\s+[A-Z])", after):
                            is_proper_noun = True
                        elif m_sp.start() > 0 and not re.search(r"[.!?]\s*$", pol[: m_sp.start()]):
                            is_proper_noun = True
                    if not is_proper_noun:
                        has_prose_error = True
                        break
                add_defect(
                    "TERMINOLOGY",
                    "SPELLING_STANDARD_VIOLATION",
                    "ERROR" if has_prose_error else "WARNING",
                    sid,
                    f"Spelling '{bad_w}' violates locked {sp_std} spelling standard in '{sid}' (expected '{good_w}').",
                    {"found": bad_w, "expected": good_w, "standard": sp_std, "proper_noun_candidate": not has_prose_error},
                    f"Standardize '{bad_w}' -> '{good_w}' to maintain {sp_std} spelling consistency (ignore if proper name).",
                )

        # --- AXIS 7: Register & Promotional Hype Guard ---
        hype_classified = detect_hype_phrases_by_severity(pol, profile)
        if hype_classified["error"]:
            add_defect(
                "REGISTER_HYPE",
                "RESIDUAL_HYPE_OR_COLLOQUIALISM",
                "ERROR",
                sid,
                f"Residual promotional hype / informal expression in '{sid}' for genre '{target_genre}': {hype_classified['error']}.",
                {"hype_hits": hype_classified["error"], "polished": pol, "target_genre": target_genre},
                "Replace hype/informal phrasing with objective scholarly register without inflating claim strength.",
            )
        if hype_classified["warning"]:
            add_defect(
                "REGISTER_HYPE",
                "RESIDUAL_HYPE_OR_COLLOQUIALISM",
                "WARNING",
                sid,
                f"Context-sensitive potential hype/informal term in '{sid}' for genre '{target_genre}': {hype_classified['warning']}.",
                {"hype_hits": hype_classified["warning"], "polished": pol, "target_genre": target_genre},
                "Verify whether this term is technical/mathematical (e.g., 'totally ordered') or informal hype.",
            )

        # --- AXIS 8: Minimal-Edit Discipline & Rationale Completeness ---
        if not isinstance(edit_types, list) or not edit_types:
            add_defect(
                "MINIMAL_EDIT_LEDGER",
                "MISSING_EDIT_TYPES",
                "ERROR",
                sid,
                f"Record '{sid}' has empty or missing 'edit_types'.",
                {},
                "Provide one or more valid labels from references/edit_taxonomy.md (or ['no_change'] if untouched).",
            )
        else:
            invalid_tags = [t for t in edit_types if t not in VALID_EDIT_TYPES]
            if invalid_tags:
                add_defect(
                    "MINIMAL_EDIT_LEDGER",
                    "INVALID_EDIT_TYPES",
                    "ERROR",
                    sid,
                    f"Unknown edit_types tags in '{sid}': {invalid_tags}.",
                    {"invalid_tags": invalid_tags},
                    "Use only standardized tags listed in references/edit_taxonomy.md.",
                )

        if is_modified:
            if edit_types == ["no_change"]:
                add_defect(
                    "MINIMAL_EDIT_LEDGER",
                    "MODIFIED_MARKED_NO_CHANGE",
                    "ERROR",
                    sid,
                    f"Sentence '{sid}' was modified but labeled ['no_change'].",
                    {"original": orig, "polished": pol},
                    "Assign exact edit_types describing the linguistic changes made.",
                )
            if _is_vague_rationale(rationale):
                add_defect(
                    "MINIMAL_EDIT_LEDGER",
                    "VAGUE_OR_MISSING_RATIONALE",
                    "ERROR",
                    sid,
                    f"Modified sentence '{sid}' has missing or overly generic rationale: '{rationale}'.",
                    {"rationale": rationale, "original": orig, "polished": pol},
                    "State specifically what grammatical, terminological, or register defect was corrected and confirm semantic preservation.",
                )
            orig_tokens = tokenize_for_diff(orig)
            is_allowed_structural = bool({"structural_chinglish_rewrite", "bilingual_translation"} & set(edit_types))
            if ratio > max_edit_ratio and not is_allowed_structural:
                sev = "ERROR" if (ratio > 0.72 and len(orig_tokens) >= 10) else "WARNING"
                add_defect(
                    "MINIMAL_EDIT_LEDGER",
                    "UNJUSTIFIED_OVER_REWRITE" if sev == "ERROR" else "HIGH_EDIT_RATIO_REVIEW",
                    sev,
                    sid,
                    f"High token edit ratio ({ratio:.2f} > {max_edit_ratio:.2f}) in '{sid}' without structural rewrite justification.",
                    {"edit_ratio": ratio, "threshold": max_edit_ratio, "orig_token_count": len(orig_tokens), "edit_types": edit_types},
                    "Prefer minimal targeted edits; if severe Chinglish/syntax required heavy restructuring, tag 'structural_chinglish_rewrite' and set needs_author_confirmation=true.",
                )

    # --- AXIS 6b: Full-Manuscript Acronym Lifecycle Sweep ---
    for locked_acr in locked.get("acronyms", []):
        acr = locked_acr["acronym"]
        uses = pol_acr_uses.get(acr, [])
        defs = pol_acr_defs.get(acr, [])
        if uses:
            first_use = min(uses, key=lambda s: sent_order.get(s, 999999))
            if not defs:
                add_defect(
                    "TERMINOLOGY",
                    "ACRONYM_NEVER_DEFINED",
                    "ERROR",
                    first_use,
                    f"Locked acronym '{acr}' is used at '{first_use}' but never defined as '{locked_acr['first_mention_form']}'.",
                    {"acronym": acr, "expected_first_mention": locked_acr["first_mention_form"]},
                    f"Introduce '{locked_acr['first_mention_form']}' at first mention '{first_use}'.",
                )
            else:
                first_def = min((d[0] for d in defs), key=lambda s: sent_order.get(s, 999999))
                if sent_order.get(first_use, 999999) < sent_order.get(first_def, 999999):
                    add_defect(
                        "TERMINOLOGY",
                        "ACRONYM_USED_BEFORE_DEFINITION",
                        "ERROR",
                        first_use,
                        f"Acronym '{acr}' is used at '{first_use}' before its first definition at '{first_def}'.",
                        {"acronym": acr, "first_use": first_use, "first_def": first_def},
                        f"Move '{locked_acr['first_mention_form']}' to '{first_use}' and use bare '{acr}' at '{first_def}'.",
                    )
                unique_exps = sorted(set(exp.lower() for _, exp in defs))
                if len(unique_exps) > 1:
                    add_defect(
                        "TERMINOLOGY",
                        "ACRONYM_CONFLICTING_EXPANSION",
                        "ERROR",
                        defs[-1][0],
                        f"Acronym '{acr}' is defined with inconsistent expansions across polished text: {defs}.",
                        {"acronym": acr, "definitions": defs},
                        f"Unify all definitions of '{acr}' to '{locked_acr['expansion']}' and define only once at first mention.",
                    )

    critical_count = sum(1 for d in defects if d["severity"] == "CRITICAL")
    error_count = sum(1 for d in defects if d["severity"] == "ERROR")
    warning_count = sum(1 for d in defects if d["severity"] == "WARNING")
    passed = critical_count == 0 and error_count == 0
    mean_ratio = round(sum(edit_ratios) / len(edit_ratios), 4) if edit_ratios else 0.0

    pillar_axes = [
        ("改得对", "True Correction & Structural Fidelity", ("STRUCTURE", "GRAMMAR_CORRECTNESS")),
        ("说得像", "Register & Full-Manuscript Consistency", ("TERMINOLOGY", "REGISTER_HYPE")),
        ("没改坏", "Zero Semantic Drift & Invariant Protection", ("INVARIANT", "HEDGING", "CAUSALITY", "POLARITY_SCOPE")),
        ("讲得清", "Auditable Minimal-Edit Ledger", ("MINIMAL_EDIT_LEDGER",)),
    ]
    pillar_summary: Dict[str, Dict[str, Any]] = {}
    for zh_name, en_name, axes in pillar_axes:
        p_crit = sum(1 for d in defects if d["axis"] in axes and d["severity"] == "CRITICAL")
        p_err = sum(1 for d in defects if d["axis"] in axes and d["severity"] == "ERROR")
        p_warn = sum(1 for d in defects if d["axis"] in axes and d["severity"] == "WARNING")
        pillar_summary[zh_name] = {
            "label": f"{zh_name} ({en_name})",
            "axes": list(axes),
            "critical_count": p_crit,
            "error_count": p_err,
            "warning_count": p_warn,
            "status": "PASS" if (p_crit == 0 and p_err == 0) else "FAIL",
        }

    report: Dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "case_id": units["case_id"],
        "target_genre": target_genre,
        "polishing_mode": polishing_mode,
        "loaded_batch_files": loaded_files,
        "passed": passed,
        "strict_exit_code": 0 if passed else 1,
        "summary": {
            "total_sentences": len(baseline_sents),
            "covered_sentences": len(edit_by_id),
            "modified_sentences": modified_count,
            "unchanged_sentences": unchanged_count,
            "critical_count": critical_count,
            "error_count": error_count,
            "warning_count": warning_count,
            "mean_edit_ratio": mean_ratio,
            "author_confirmation_count": author_confirm_count,
            "glossary_conflict_count": len(locked.get("conflicts", [])),
        },
        "pillar_summary": pillar_summary,
        "axis_counts": axis_counts,
        "defects": defects,
        "per_sentence_metrics": per_sentence_metrics,
    }

    write_json_atomic(work_dir / "audit_report.json", report)
    write_text_atomic(work_dir / "audit_report.md", render_audit_markdown(report))
    return report


def render_audit_markdown(report: Dict[str, Any]) -> str:
    s = report["summary"]
    status_str = "PASS" if report["passed"] else "FAIL"
    lines: List[str] = [
        f"# 9-Axis Deterministic Polishing Audit Report — {status_str}",
        "",
        f"- **Case ID**: `{report['case_id']}`",
        f"- **Target Genre**: `{report['target_genre']}` | **Mode**: `{report['polishing_mode']}`",
        f"- **Coverage**: {s['covered_sentences']} / {s['total_sentences']} sentences "
        f"({s['modified_sentences']} modified, {s['unchanged_sentences']} unchanged)",
        f"- **Mean Token Edit Ratio**: `{s['mean_edit_ratio']:.3f}`",
        f"- **Defects**: `{s['critical_count']}` CRITICAL | `{s['error_count']}` ERROR | `{s['warning_count']}` WARNING",
        f"- **Author Confirmation Items**: `{s['author_confirmation_count']}` | **Glossary Conflicts**: `{s['glossary_conflict_count']}`",
        "",
        "## Four-Pillar Verification Summary (改得对 / 说得像 / 没改坏 / 讲得清)",
        "",
        "| Pillar | Mapped Axes | Status | Critical / Error | Warnings |",
        "| --- | --- | --- | --- | --- |",
    ]
    pillar_summary = report.get("pillar_summary") or {}
    if not pillar_summary:
        # Backwards-compatible fallback if rendering an older audit_report dict
        defects = report.get("defects", [])
        for zh_name, en_name, axes in (
            ("改得对", "True Correction & Structural Fidelity", ("STRUCTURE", "GRAMMAR_CORRECTNESS")),
            ("说得像", "Register & Full-Manuscript Consistency", ("TERMINOLOGY", "REGISTER_HYPE")),
            ("没改坏", "Zero Semantic Drift & Invariant Protection", ("INVARIANT", "HEDGING", "CAUSALITY", "POLARITY_SCOPE")),
            ("讲得清", "Auditable Minimal-Edit Ledger", ("MINIMAL_EDIT_LEDGER",)),
        ):
            p_crit = sum(1 for d in defects if d["axis"] in axes and d["severity"] == "CRITICAL")
            p_err = sum(1 for d in defects if d["axis"] in axes and d["severity"] == "ERROR")
            p_warn = sum(1 for d in defects if d["axis"] in axes and d["severity"] == "WARNING")
            pillar_summary[zh_name] = {
                "label": f"{zh_name} ({en_name})",
                "axes": list(axes),
                "critical_count": p_crit,
                "error_count": p_err,
                "warning_count": p_warn,
                "status": "PASS" if (p_crit == 0 and p_err == 0) else "FAIL",
            }
    for pinfo in pillar_summary.values():
        axes_str = ", ".join(f"`{a}`" for a in pinfo["axes"])
        ce = f"{pinfo['critical_count']} / {pinfo['error_count']}"
        lines.append(f"| **{pinfo['label']}** | {axes_str} | `{pinfo['status']}` | {ce} | {pinfo['warning_count']} |")

    lines.extend([
        "",
        "## Axis Summary",
        "",
        "| Axis | Defect Count |",
        "| --- | --- |",
    ])
    for axis, cnt in report["axis_counts"].items():
        lines.append(f"| `{axis}` | {cnt} |")
    lines.append("")

    if report["defects"]:
        lines.append("## Detailed Defects & Surgical Repair Hints")
        lines.append("")
        for idx, d in enumerate(report["defects"], start=1):
            lines.append(
                f"### {idx}. [{d['severity']}] `{d['axis']}` / `{d['code']}` — `{d['sent_id']}`"
            )
            lines.append(f"- **Issue**: {d['message']}")
            if d.get("repair_hint"):
                lines.append(f"- **Repair Hint**: {d['repair_hint']}")
            lines.append("")
    else:
        lines.append("## Result")
        lines.append("")
        lines.append("All 9 deterministic audit axes passed with zero critical or error defects.")
        lines.append("")
    return "\n".join(lines)


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Run 9-axis deterministic polishing audit.")
    parser.add_argument("--work-dir", default="/app/work", type=Path)
    parser.add_argument("--polished-file", default=None, type=Path)
    parser.add_argument("--strict", action="store_true", help="Exit 1 if any CRITICAL or ERROR defect exists.")
    args = parser.parse_args(argv)
    report = audit_polishing(args.work_dir, args.polished_file)
    s = report["summary"]
    print(
        f"[audit] status={'PASS' if report['passed'] else 'FAIL'} "
        f"covered={s['covered_sentences']}/{s['total_sentences']} "
        f"critical={s['critical_count']} error={s['error_count']} warning={s['warning_count']} "
        f"mean_edit_ratio={s['mean_edit_ratio']:.3f}"
    )
    if args.strict and not report["passed"]:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
