#!/usr/bin/env python3
"""Stage 4 deterministic 8-axis auditor for Introduction and Related Work blueprints & prose."""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse
import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

from common import (
    REFERENCES_DIR,
    canonicalize_artifact_ref,
    extract_artifact_mentions_from_text,
    extract_numbers_with_context,
    normalize_whitespace,
    read_json,
    split_sentences,
    utc_now_iso,
    write_json_atomic,
)

CITE_MARKER_RE = re.compile(r"\[cite:([^\]]+)\]|\\cite[a-zA-Z]*\{([^{}]+)\}")

COMPARATIVE_OR_ANALYTICAL_RE = re.compile(
    r"(?:\b(?:whereas|while|however|in\s+contrast|by\s+contrast|unlike|compared\s+(?:with|to)|conversely|similarly|both|"
    r"collectively|although|despite|nevertheless|yet|trade-off\w*|at\s+the\s+(?:cost|expense)\s+of|struggle\w*|limit\w*|"
    r"fail\w*|bottleneck\w*|restrict\w*|assum\w+|degrad\w*|cannot|unable|overlook\w*|neglect\w*|on\s+the\s+other\s+hand|"
    r"suffer\w*\s+from|rather\s+than|shared\s+limitation)\b|"
    r"(?:相比|相较于|然而|但是|尽管|虽然|不同于|与[^，。]{1,18}不同|相反|类似地|共同局限|两类|上述(?:方法|工作|研究)|"
    r"代价|受限于|局限|难以|退化|失效|无法|瓶颈|忽略|假设|依赖|权衡|取舍|不足))",
    re.I,
)

SINGLE_WORK_SUMMARY_VERB_RE = re.compile(
    r"(?:\b(?:propos(?:ed|es)|introduc(?:ed|es)|develop(?:ed|s)|present(?:ed|s)|us(?:ed|es)|employ(?:ed|s)|"
    r"design(?:ed|s)|studi(?:ed|es)|investigat(?:ed|es)|appli(?:ed|es)|construct(?:ed|s))\b|"
    r"(?:提出了?|设计了?|采用了?|构建了?|引入了?|利用了?|研究了?|开发了?))",
    re.I,
)

CHRONO_SENT_START_RE = re.compile(
    r"^(?:in\s+(?:19\d{2}|20\d{2})\s*,|(?:19\d{2}|20\d{2})\s*年[，,\s]*)",
    re.I,
)

EPISTEMIC_QUALIFIER_RE = re.compile(
    r"(?:\b(?:author\s+judgment|working\s+hypothesis|we\s+hypothesize|in\s+our\s+assessment|practical\s+deployment\s+observation|"
    r"engineering\s+judgment)\b|\[AUTHOR_JUDGMENT|\bAUTHOR_JUDGMENT\b|作者判断|本文判断|工作假设|工程推演|据本文分析判断)",
    re.I,
)

OUR_WORK_CUE_RE = re.compile(
    r"(?:\b(?:we|our|ours|this\s+paper|this\s+study|this\s+work|proposed\s+(?:framework|method|model|approach))\b|"
    r"本文|本研究|我们|所提(?:方法|模型|框架))",
    re.I,
)


def extract_cite_ids_from_text(text: str) -> List[str]:
    ids: List[str] = []
    for m in CITE_MARKER_RE.finditer(text or ""):
        raw = m.group(1) or m.group(2) or ""
        for part in re.split(r"[,;，；\s]+", raw.strip()):
            tok = part.strip()
            if tok:
                ids.append(tok)
    return ids


def collect_prose_segments(blueprint: Dict[str, Any]) -> Dict[str, str]:
    sp = blueprint.get("section_prose") or {}
    intro_paras = [
        str(p.get("text") or "") if isinstance(p, dict) else str(p)
        for p in (sp.get("introduction_paragraphs") or [])
    ]
    rw_sub_texts: List[str] = []
    for sub in sp.get("related_work_subsections") or []:
        if isinstance(sub, dict):
            for p in sub.get("paragraphs") or []:
                rw_sub_texts.append(str(p))

    intro_full = "\n\n".join(p for p in intro_paras if p.strip())
    rw_full = "\n\n".join(
        x for x in [
            str(sp.get("related_work_intro") or ""),
            *rw_sub_texts,
            str(sp.get("related_work_closing_synthesis") or ""),
        ]
        if x.strip()
    )
    all_prose = "\n\n".join(x for x in [intro_full, rw_full, str(sp.get("bilingual_secondary_markdown") or "")] if x.strip())
    return {
        "intro_first_para": intro_paras[0] if intro_paras else "",
        "intro_full": intro_full,
        "rw_full": rw_full,
        "all_prose": all_prose,
    }


def _scan_for_todos(obj: Any, path_prefix: str = "", skip_prefixes: Tuple[str, ...] = ()) -> List[str]:
    if path_prefix and any(path_prefix == sp or path_prefix.startswith(sp + ".") for sp in skip_prefixes):
        return []
    hits: List[str] = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k == "reference_cheatsheet":
                continue
            hits.extend(_scan_for_todos(v, f"{path_prefix}.{k}" if path_prefix else k, skip_prefixes))
    elif isinstance(obj, list):
        for idx, item in enumerate(obj):
            hits.extend(_scan_for_todos(item, f"{path_prefix}[{idx}]", skip_prefixes))
    elif isinstance(obj, str):
        if "[TODO_" in obj or "TODO_SYNTHESIZE" in obj:
            hits.append(path_prefix)
    return hits


def run_audit(work_dir: Path) -> Dict[str, Any]:
    bp_path = work_dir / "argument_blueprint.json"
    own_path = work_dir / "own_work_facts.json"
    lit_path = work_dir / "literature_catalog.json"

    if not bp_path.exists():
        raise FileNotFoundError(f"Missing {bp_path}. Run init_argument_blueprint.py first.")
    blueprint = read_json(bp_path)
    own_facts = read_json(own_path) if own_path.exists() else {}
    lit_catalog = read_json(lit_path) if lit_path.exists() else {"total_works": 0, "works": [], "alias_to_work_id": {}}
    anti_cliche_cfg = read_json(REFERENCES_DIR / "anti_cliche_patterns.json")

    works_list: List[Dict[str, Any]] = lit_catalog.get("works") or []
    works_by_id: Dict[str, Dict[str, Any]] = {w["work_id"]: w for w in works_list}
    alias_map: Dict[str, str] = lit_catalog.get("alias_to_work_id") or {}
    total_works = len(works_list)

    task_mode = str(blueprint.get("task_mode") or "draft_both")
    section_layout = str(blueprint.get("section_layout") or "separate_sections")
    lang = str(blueprint.get("language") or "en")

    prose = collect_prose_segments(blueprint)
    sp = blueprint.get("section_prose") or {}

    issues: List[Dict[str, Any]] = []
    axis_results: Dict[str, Dict[str, Any]] = {}

    def add_issue(axis: str, severity: str, code: str, message: str, location: str = "", fix_hint: str = "") -> None:
        issues.append({
            "axis": axis,
            "severity": severity,  # "error" | "warning"
            "code": code,
            "location": location,
            "message": message,
            "fix_hint": fix_hint,
        })

    # -----------------------------------------------------------------------
    # AXIS 1: STRUCTURAL_COMPLETENESS
    # -----------------------------------------------------------------------
    ax1 = "STRUCTURAL_COMPLETENESS"
    inactive_prefixes: Tuple[str, ...] = ()
    if task_mode == "related_work_only":
        inactive_prefixes = ("background_framing", "contributions", "section_prose.introduction_paragraphs")
    elif task_mode == "intro_only":
        inactive_prefixes = ("related_work_groups", "section_prose.related_work_intro", "section_prose.related_work_subsections", "section_prose.related_work_closing_synthesis")
    todo_paths = _scan_for_todos(blueprint, skip_prefixes=inactive_prefixes)
    if todo_paths:
        add_issue(
            ax1, "error", "UNFILLED_SCAFFOLD_PLACEHOLDER",
            f"Found {len(todo_paths)} unedited [TODO_SYNTHESIZE] placeholder(s), e.g. at {todo_paths[:4]}.",
            location=", ".join(todo_paths[:4]),
            fix_hint="Replace every [TODO_SYNTHESIZE] slot in argument_blueprint.json with concrete grounded analysis and prose.",
        )

    if task_mode != "related_work_only":
        intro_paras = sp.get("introduction_paragraphs") or []
        if len(intro_paras) < 3:
            add_issue(
                ax1, "error", "INCOMPLETE_INTRODUCTION_STRUCTURE",
                f"Introduction has only {len(intro_paras)} paragraph(s); expected >= 3 covering background, prior tension/gap, and approach/contributions.",
                location="section_prose.introduction_paragraphs",
                fix_hint="Provide structured paragraphs covering grounded background, prior-work limitations/gap, proposed mechanism, and contributions.",
            )
        if not (blueprint.get("contributions") or []):
            add_issue(
                ax1, "error", "MISSING_CONTRIBUTIONS",
                "No contribution items defined in argument_blueprint.json.",
                location="contributions",
                fix_hint="Add >= 2 verifiable contribution items anchored to own_work_facts.",
            )

    if task_mode != "intro_only" and section_layout == "separate_sections":
        rw_subs = sp.get("related_work_subsections") or []
        if total_works > 0 and not rw_subs:
            add_issue(
                ax1, "error", "MISSING_RELATED_WORK_SUBSECTIONS",
                "Related Work has zero thematic subsections despite non-empty literature catalog.",
                location="section_prose.related_work_subsections",
                fix_hint="Organize Related Work into >= 2 thematic/methodological route subsections.",
            )
        closing = str(sp.get("related_work_closing_synthesis") or "").strip()
        if total_works > 0 and (len(closing) < 25 or not OUR_WORK_CUE_RE.search(closing)):
            add_issue(
                ax1, "error", "WEAK_RELATED_WORK_TRANSITION",
                "related_work_closing_synthesis is missing or fails to position our work against prior routes.",
                location="section_prose.related_work_closing_synthesis",
                fix_hint="End Related Work with an explicit synthesis contrasting prior routes' limitations with our proposed mechanism.",
            )

    if task_mode == "revise_and_verify" and len(blueprint.get("change_log") or []) < 2:
        add_issue(
            ax1, "error", "MISSING_REVISION_CHANGE_LOG",
            "Task mode is revise_and_verify, but change_log lacks specific revision records.",
            location="change_log",
            fix_hint="Document concrete structural, factual, and citation changes made to the original draft in change_log.",
        )

    if lang == "bilingual" and len(str(sp.get("bilingual_secondary_markdown") or "").strip()) < 80:
        add_issue(
            ax1, "error", "MISSING_BILINGUAL_COUNTERPART",
            "Bilingual output was requested, but section_prose.bilingual_secondary_markdown is empty or too short.",
            location="section_prose.bilingual_secondary_markdown",
            fix_hint="Populate bilingual_secondary_markdown with the counterpart language version using matching [cite:work_id] markers.",
        )

    # -----------------------------------------------------------------------
    # AXIS 2: ANTI_CLICHE_BACKGROUND (立得住)
    # -----------------------------------------------------------------------
    ax2 = "ANTI_CLICHE_BACKGROUND"
    if task_mode != "related_work_only":
        bg = blueprint.get("background_framing") or {}
        first_para = prose["intro_first_para"]
        first_sents = " ".join(split_sentences(first_para)[:2])
        bg_domain = str(bg.get("domain_context") or "")

        for pat_spec in anti_cliche_cfg.get("opening_cliche_patterns") or []:
            rx = re.compile(pat_spec["regex"])
            if rx.search(first_sents) or rx.search(bg_domain):
                add_issue(
                    ax2, "error", pat_spec["id"],
                    f"Boilerplate cliché opener detected: {pat_spec['reason']}",
                    location="section_prose.introduction_paragraphs[0] / background_framing.domain_context",
                    fix_hint=pat_spec["rewrite_guidance"],
                )

        bottleneck = str(bg.get("concrete_technical_bottleneck") or "").strip()
        if len(bottleneck) < 20:
            add_issue(
                ax2, "error", "VAGUE_TECHNICAL_BOTTLENECK",
                "background_framing.concrete_technical_bottleneck is missing or too vague (< 20 chars).",
                location="background_framing.concrete_technical_bottleneck",
                fix_hint="Specify the concrete physical, algorithmic, or statistical constraint that makes the problem non-trivial.",
            )

        # Check ungrounded sweeping quantitative claims in background paragraph
        own_num_vals = {round(float(m["numeric_value"]), 2) for m in (own_facts.get("verified_metrics") or [])}
        for b_sent in split_sentences(first_para):
            has_cite = bool(extract_cite_ids_from_text(b_sent)) or "[CITATION_NEEDED" in b_sent or "[AUTHOR_CONFIRM" in b_sent
            if not has_cite:
                for nm in extract_numbers_with_context(b_sent):
                    if nm["is_percent"] and round(float(nm["numeric_value"]), 2) not in own_num_vals:
                        add_issue(
                            ax2, "error", "UNGROUNDED_BACKGROUND_STATISTIC",
                            f"Background sentence states percentage '{nm['raw']}' without a verified citation or own-material anchor: '{b_sent[:120]}'",
                            location="section_prose.introduction_paragraphs[0]",
                            fix_hint="Cite a verified catalog entry supporting the statistic, remove the unverified number, or mark [AUTHOR_CONFIRM].",
                        )

    # -----------------------------------------------------------------------
    # AXIS 3: TAXONOMY_VS_LAUNDRY_LIST (分得清)
    # -----------------------------------------------------------------------
    ax3 = "TAXONOMY_VS_LAUNDRY_LIST"
    rw_groups = blueprint.get("related_work_groups") or []
    comp_dims = blueprint.get("comparison_dimensions") or []

    if task_mode != "intro_only" and total_works > 0:
        if len(comp_dims) < 3:
            add_issue(
                ax3, "error", "INSUFFICIENT_COMPARISON_DIMENSIONS",
                f"Only {len(comp_dims)} comparison dimension(s) defined; require >= 3 (e.g. problem_setting, method_route, applicable_conditions, explicit_limitations).",
                location="comparison_dimensions",
                fix_hint="Define at least 3 explicit dimensions for comparing prior works.",
            )
        if total_works >= 3 and len(rw_groups) < 2:
            add_issue(
                ax3, "error", "MISSING_THEMATIC_GROUPING",
                f"Catalog has {total_works} works, but related_work_groups has {len(rw_groups)} group(s); require >= 2 thematic/methodological routes.",
                location="related_work_groups",
                fix_hint="Partition prior works into >= 2 distinct methodological or problem-formulation routes.",
            )

        for g in rw_groups:
            gid = g.get("group_id", "?")
            if len(str(g.get("grouping_rationale") or "").strip()) < 12:
                add_issue(ax3, "error", "EMPTY_GROUP_RATIONALE", f"Group {gid} lacks a clear grouping_rationale.", location=f"related_work_groups[{gid}]")
            if len(str(g.get("cross_work_synthesis") or "").strip()) < 20:
                add_issue(ax3, "error", "EMPTY_CROSS_WORK_SYNTHESIS", f"Group {gid} lacks cross_work_synthesis comparing trade-offs.", location=f"related_work_groups[{gid}]")
            for w_entry in g.get("works") or []:
                wid = w_entry.get("work_id", "?")
                for req_f in ("method_route", "applicable_conditions", "verified_limitation"):
                    if len(str(w_entry.get(req_f) or "").strip()) < 6:
                        add_issue(
                            ax3, "error", "INCOMPLETE_WORK_COMPARISON_CELL",
                            f"Work '{wid}' in group {gid} has empty/minimal '{req_f}'.",
                            location=f"related_work_groups[{gid}].works[{wid}].{req_f}",
                            fix_hint=f"Populate '{req_f}' from catalog abstract/notes (or note metadata_only scope honestly).",
                        )

        # Prose Laundry-List & Chronological Listing Detector
        for sub_idx, sub in enumerate(sp.get("related_work_subsections") or []):
            sub_text = "\n".join(str(p) for p in (sub.get("paragraphs") or []))
            sents = split_sentences(sub_text)
            if not sents:
                add_issue(
                    ax3, "error", "EMPTY_RELATED_WORK_SUBSECTION",
                    f"Related Work subsection {sub_idx + 1} has no prose sentences.",
                    location=f"section_prose.related_work_subsections[{sub_idx}]",
                )
                continue

            chrono_count = sum(1 for s in sents if CHRONO_SENT_START_RE.search(s))
            if chrono_count >= 3:
                add_issue(
                    ax3, "error", "CHRONOLOGICAL_LAUNDRY_LIST",
                    f"Subsection '{sub.get('subheading', sub_idx)}' has {chrono_count} chronological 'In YYYY, ...' openers instead of thematic comparison.",
                    location=f"section_prose.related_work_subsections[{sub_idx}]",
                    fix_hint="Restructure sentences around shared methodological assumptions and trade-offs rather than year-by-year chronology.",
                )

            pure_single_summary = 0
            analytical_or_multi_cite = 0
            all_sub_cites: Set[str] = set()
            for s in sents:
                cids = [alias_map.get(c, alias_map.get(c.lower(), c)) for c in extract_cite_ids_from_text(s)]
                uniq_cids = set(cids)
                all_sub_cites.update(uniq_cids)
                has_comp = bool(COMPARATIVE_OR_ANALYTICAL_RE.search(s))
                has_summary_verb = bool(SINGLE_WORK_SUMMARY_VERB_RE.search(s))
                if len(uniq_cids) >= 2 or has_comp:
                    analytical_or_multi_cite += 1
                elif len(uniq_cids) == 1 and has_summary_verb and not has_comp:
                    pure_single_summary += 1

            if len(sents) >= 3 and (pure_single_summary / len(sents) >= 0.65 or (len(all_sub_cites) >= 2 and analytical_or_multi_cite == 0)):
                add_issue(
                    ax3, "error", "LAUNDRY_LIST_PROSE_DETECTED",
                    f"Subsection '{sub.get('subheading', sub_idx)}' reads like a single-paper laundry list ({pure_single_summary}/{len(sents)} isolated 'Author did X' sentences, {analytical_or_multi_cite} comparative/analytical sentences).",
                    location=f"section_prose.related_work_subsections[{sub_idx}]",
                    fix_hint="Synthesize multiple works together and contrast their trade-offs, operating conditions, and shared limitations using comparative connectors.",
                )

    # -----------------------------------------------------------------------
    # AXIS 4: CITATION_GROUNDING_AND_FIDELITY (事实与文献核验)
    # -----------------------------------------------------------------------
    ax4 = "CITATION_GROUNDING_AND_FIDELITY"
    raw_prose_cite_tokens = extract_cite_ids_from_text(prose["all_prose"])
    resolved_prose_cites: Set[str] = set()

    for tok in raw_prose_cite_tokens:
        resolved = alias_map.get(tok) or alias_map.get(tok.lower())
        if not resolved or resolved not in works_by_id:
            add_issue(
                ax4, "error", "HALLUCINATED_CITATION_ID",
                f"Prose cites unknown work_id '{tok}' which does not exist in literature_catalog.json.",
                location="section_prose",
                fix_hint="Only cite verified work_ids listed in literature_catalog.json / reference_cheatsheet.available_work_ids.",
            )
        else:
            resolved_prose_cites.add(resolved)

    # Check structured blueprint work_id references as well
    bp_ref_spots: List[Tuple[str, str]] = []
    for wid in (blueprint.get("background_framing") or {}).get("supporting_work_ids") or []:
        bp_ref_spots.append(("background_framing.supporting_work_ids", str(wid)))
    for g in rw_groups:
        for w_entry in g.get("works") or []:
            bp_ref_spots.append((f"related_work_groups[{g.get('group_id')}].works", str(w_entry.get("work_id") or "")))
    for gap in blueprint.get("research_gaps") or []:
        for wid in gap.get("derived_from_work_ids") or []:
            bp_ref_spots.append((f"research_gaps[{gap.get('gap_id')}].derived_from_work_ids", str(wid)))

    for loc, wid in bp_ref_spots:
        resolved = alias_map.get(wid) or alias_map.get(wid.lower())
        if not resolved or resolved not in works_by_id:
            add_issue(
                ax4, "error", "HALLUCINATED_BLUEPRINT_WORK_ID",
                f"Blueprint field {loc} references nonexistent work_id '{wid}'.",
                location=loc,
                fix_hint="Remove fabricated work_id or replace with a valid catalog work_id.",
            )

    # Narrative Author & Year Fidelity Check
    # Pattern A: Explicit 'Surname et al. (YYYY) [cite:wid]' or 'Surname (YYYY) [cite:wid]' or 'Surname et al. [cite:wid]' or '张伟等（YYYY）[cite:wid]'
    narrative_en_re = re.compile(
        r"\b([A-Z][a-zA-Z\-']{1,25})(?:(?:\s+et\s+al\.?|\s+(?:and|&)\s+[A-Z][a-zA-Z\-']{1,25})(?:\s*\(\s*(19\d{2}|20\d{2})\s*\))?|\s*\(\s*(19\d{2}|20\d{2})\s*\))\s*\[cite:([A-Za-z0-9_:\-]+)\]"
    )
    narrative_zh_re = re.compile(
        r"([\u4e00-\u9fff]{2,4})(?:等\s*(?:[\(（]\s*(19\d{2}|20\d{2})\s*[\)）])?|[\(（]\s*(19\d{2}|20\d{2})\s*[\)）])\s*\[cite:([A-Za-z0-9_:\-]+)\]"
    )

    for m in narrative_en_re.finditer(prose["all_prose"]):
        claimed_surname = m.group(1).strip().lower()
        claimed_year = (m.group(2) or m.group(3) or "").strip()
        raw_wid = m.group(4).strip()
        wid = alias_map.get(raw_wid) or alias_map.get(raw_wid.lower())
        if wid and wid in works_by_id:
            w = works_by_id[wid]
            valid_surnames = {
                a.get("family", "").lower() for a in (w.get("authors") or [])
            } | {w.get("first_author_pinyin", "").lower()}
            if valid_surnames and claimed_surname not in valid_surnames:
                add_issue(
                    ax4, "error", "PRIOR_WORK_AUTHOR_MISMATCH",
                    f"Narrative citation '{m.group(0)}' attributes '{wid}' to '{m.group(1)}', but catalog authors are {[a.get('family') for a in w.get('authors', [])]}.",
                    location="section_prose",
                    fix_hint=f"Use accurate author surname '{w.get('first_author_surname')}' for [{wid}].",
                )
            if claimed_year and w.get("year") and claimed_year != w["year"]:
                add_issue(
                    ax4, "error", "PRIOR_WORK_YEAR_MISMATCH",
                    f"Narrative citation '{m.group(0)}' states year {claimed_year} for '{wid}', but catalog year is {w['year']}.",
                    location="section_prose",
                    fix_hint=f"Correct publication year of [{wid}] to {w['year']}.",
                )

    for m in narrative_zh_re.finditer(prose["all_prose"]):
        claimed_name = m.group(1).strip()
        claimed_year = (m.group(2) or m.group(3) or "").strip()
        raw_wid = m.group(4).strip()
        wid = alias_map.get(raw_wid) or alias_map.get(raw_wid.lower())
        if wid and wid in works_by_id:
            w = works_by_id[wid]
            valid_zh = {a.get("literal", "") for a in (w.get("authors") or [])} | {a.get("family", "") for a in (w.get("authors") or [])}
            if valid_zh and not any(claimed_name.startswith(v) or v.startswith(claimed_name) for v in valid_zh if v):
                add_issue(
                    ax4, "error", "PRIOR_WORK_AUTHOR_MISMATCH",
                    f"Narrative citation '{m.group(0)}' mismatches catalog authors {[a.get('literal') for a in w.get('authors', [])]}.",
                    location="section_prose",
                )
            if claimed_year and w.get("year") and claimed_year != w["year"]:
                add_issue(
                    ax4, "error", "PRIOR_WORK_YEAR_MISMATCH",
                    f"Narrative citation '{m.group(0)}' states year {claimed_year} for '{wid}', but catalog year is {w['year']}.",
                    location="section_prose",
                )

    # Also check 'In YYYY, ... [cite:single_wid]' year fidelity & prior-work numeric fidelity
    for sent in split_sentences(prose["all_prose"]):
        cids_raw = extract_cite_ids_from_text(sent)
        cids_valid = [
            alias_map.get(c, alias_map.get(c.lower(), ""))
            for c in cids_raw
        ]
        cids_valid = [c for c in cids_valid if c in works_by_id]
        if not cids_valid:
            continue

        if len(set(cids_valid)) == 1 and not OUR_WORK_CUE_RE.search(sent):
            only_w = works_by_id[cids_valid[0]]
            m_yr = re.match(r"^(?:in\s+(19\d{2}|20\d{2})\b|(19\d{2}|20\d{2})\s*年)", sent.strip(), re.I)
            if m_yr:
                s_yr = m_yr.group(1) or m_yr.group(2)
                if only_w.get("year") and s_yr != only_w["year"]:
                    add_issue(
                        ax4, "error", "PRIOR_WORK_YEAR_MISMATCH",
                        f"Sentence attributes year {s_yr} to '{only_w['work_id']}' (actual catalog year: {only_w['year']}): '{sent[:120]}'",
                        location="section_prose",
                    )

        # Numeric fidelity for sentences describing ONLY cited prior works (not our own results)
        if not OUR_WORK_CUE_RE.search(sent) and "[AUTHOR_CONFIRM" not in sent:
            sent_nums = extract_numbers_with_context(sent)
            if sent_nums:
                allowed_prior_vals: List[float] = []
                for cw in set(cids_valid):
                    for rn in works_by_id[cw].get("reported_numbers") or []:
                        allowed_prior_vals.append(float(rn["numeric_value"]))
                # Multi-citation route/background sentences may also reference verified domain constants
                # and regime budgets from own_work_facts (e.g. '905 nm', '77 GHz', 'sub-20 ms'), whereas
                # single-work attributions must match that specific cited work's reported numbers.
                if len(set(cids_valid)) >= 2:
                    allowed_prior_vals.extend(
                        float(m["numeric_value"]) for m in (own_facts.get("verified_metrics") or [])
                    )
                for sn in sent_nums:
                    sval = float(sn["numeric_value"])
                    if not any(abs(sval - pv) <= 0.15 for pv in allowed_prior_vals):
                        add_issue(
                            ax4, "error", "PRIOR_WORK_NUMBER_MISMATCH",
                            f"Sentence attributes unverified number '{sn['raw']}' to prior work {sorted(set(cids_valid))}, which is absent from catalog abstract/notes ({allowed_prior_vals}): '{sent[:130]}'",
                            location="section_prose",
                            fix_hint="Only cite quantitative numbers for prior works that explicitly appear in literature_catalog.json.",
                        )

    # -----------------------------------------------------------------------
    # AXIS 5: GAP_DERIVATION_VALIDITY (说得实)
    # -----------------------------------------------------------------------
    ax5 = "GAP_DERIVATION_VALIDITY"
    gaps = blueprint.get("research_gaps") or []
    disclosures = blueprint.get("epistemic_disclosures") or []
    grouped_work_lims: Dict[str, str] = {}
    for g in rw_groups:
        for w_entry in g.get("works") or []:
            wid = alias_map.get(str(w_entry.get("work_id") or ""), str(w_entry.get("work_id") or ""))
            grouped_work_lims[wid] = str(w_entry.get("verified_limitation") or "").strip()

    if not gaps:
        add_issue(
            ax5, "error", "NO_RESEARCH_GAP_DEFINED",
            "research_gaps is empty; at least one explicit gap is required.",
            location="research_gaps",
        )

    valid_dtypes = {"literature_limitation", "inter_study_conflict", "uncovered_regime", "author_judgment"}
    for gap in gaps:
        gid = gap.get("gap_id", "GAP?")
        dtype = str(gap.get("derivation_type") or "").strip()
        if dtype not in valid_dtypes:
            add_issue(ax5, "error", "INVALID_GAP_DERIVATION_TYPE", f"Gap {gid} has invalid derivation_type '{dtype}'.", location=f"research_gaps[{gid}]")
            continue

        d_ids = [alias_map.get(str(x), str(x)) for x in (gap.get("derived_from_work_ids") or []) if str(x).strip()]
        valid_d_ids = [x for x in d_ids if x in works_by_id]

        if dtype != "author_judgment":
            min_req = 2 if dtype == "inter_study_conflict" else 1
            if len(valid_d_ids) < min_req:
                add_issue(
                    ax5, "error", "UNGROUNDED_RESEARCH_GAP",
                    f"Gap {gid} claims derivation_type='{dtype}' but has {len(valid_d_ids)} valid derived_from_work_ids (need >= {min_req}).",
                    location=f"research_gaps[{gid}]",
                    fix_hint="Link the gap to >= 1 cited catalog work with documented limitations, OR reclassify derivation_type='author_judgment' with explicit disclosure.",
                )
            for wid in valid_d_ids:
                if task_mode != "intro_only" and not grouped_work_lims.get(wid):
                    add_issue(
                        ax5, "error", "GAP_SOURCE_MISSING_LIMITATION",
                        f"Gap {gid} derives from '{wid}', which has no verified_limitation recorded in related_work_groups.",
                        location=f"research_gaps[{gid}]",
                        fix_hint=f"Include '{wid}' in related_work_groups with a verified_limitation supporting {gid}.",
                    )
            if len(str(gap.get("limitation_evidence_summary") or "").strip()) < 15:
                add_issue(
                    ax5, "error", "MISSING_GAP_EVIDENCE_SUMMARY",
                    f"Gap {gid} lacks a concrete limitation_evidence_summary.",
                    location=f"research_gaps[{gid}].limitation_evidence_summary",
                )
        else:
            has_disc = any(
                gid.lower() in str(d.get("claim_location") or "").lower() or str(d.get("status") or "") == "author_judgment"
                for d in disclosures
            )
            if not has_disc:
                add_issue(
                    ax5, "error", "UNDISCLOSED_AUTHOR_JUDGMENT_GAP",
                    f"Gap {gid} uses derivation_type='author_judgment' without a matching entry in epistemic_disclosures.",
                    location="epistemic_disclosures",
                    fix_hint="Add an epistemic_disclosures entry documenting why this gap rests on author judgment.",
                )
            if not EPISTEMIC_QUALIFIER_RE.search(prose["all_prose"]):
                add_issue(
                    ax5, "error", "UNQUALIFIED_AUTHOR_JUDGMENT_IN_PROSE",
                    f"Gap {gid} is marked 'author_judgment', but manuscript prose states it as established fact without an epistemic qualifier (e.g., 'in our assessment' / 'working hypothesis' / '本文判断').",
                    location="section_prose",
                    fix_hint="Explicitly qualify non-literature-derived gap statements as author judgment or working hypothesis in prose.",
                )

        if len(str(gap.get("addressed_by_our_mechanism") or "").strip()) < 15:
            add_issue(
                ax5, "error", "GAP_NOT_PAIRED_WITH_OUR_MECHANISM",
                f"Gap {gid} does not explain how our proposed work addresses it (addressed_by_our_mechanism < 15 chars).",
                location=f"research_gaps[{gid}].addressed_by_our_mechanism",
            )

    # -----------------------------------------------------------------------
    # AXIS 6: CONTRIBUTION_EVIDENCE_ALIGNMENT (对得上)
    # -----------------------------------------------------------------------
    ax6 = "CONTRIBUTION_EVIDENCE_ALIGNMENT"
    if task_mode != "related_work_only":
        contribs = blueprint.get("contributions") or []
        known_canon_artifacts: Set[str] = {
            a["canonical_id"] for a in (own_facts.get("artifacts") or [])
        }
        known_text_anchors: List[str] = (
            [s["section_id"].lower() for s in (own_facts.get("sections") or [])]
            + [s["heading"].lower() for s in (own_facts.get("sections") or [])]
            + [m["component_id"].lower() for m in (own_facts.get("method_components") or [])]
            + [m["name"].lower() for m in (own_facts.get("method_components") or [])]
            + [a["label"].lower() for a in (own_facts.get("artifacts") or [])]
        )
        missing_flags = set(own_facts.get("missing_evidence_flags") or [])
        has_own_files = "no_own_manuscript_files" not in missing_flags

        for c in contribs:
            cid = c.get("contrib_id", "C?")
            anchors = c.get("internal_artifact_anchors") or []
            if not anchors:
                add_issue(
                    ax6, "error", "UNANCHORED_CONTRIBUTION",
                    f"Contribution {cid} has empty internal_artifact_anchors.",
                    location=f"contributions[{cid}].internal_artifact_anchors",
                    fix_hint="Map every contribution to >= 1 concrete method component, section, figure, table, or equation in own_work_facts.json.",
                )
            for anc in anchors:
                anc_str = str(anc).strip()
                if "[AUTHOR_CONFIRM" in anc_str:
                    if has_own_files and known_text_anchors:
                        continue
                    continue
                canon = canonicalize_artifact_ref(anc_str)
                if canon and canon.split(":")[0] in ("table", "figure", "equation", "algorithm"):
                    if has_own_files and canon not in known_canon_artifacts:
                        add_issue(
                            ax6, "error", "NONEXISTENT_INTERNAL_ARTIFACT",
                            f"Contribution {cid} anchors to '{anc_str}' ({canon}), which does NOT exist in own_work_facts.json ({sorted(known_canon_artifacts)}).",
                            location=f"contributions[{cid}].internal_artifact_anchors",
                            fix_hint="Reference only actual tables, figures, equations, or method components extracted in own_work_facts.json.",
                        )
                elif has_own_files and known_text_anchors:
                    anc_l = anc_str.lower()
                    if not any(anc_l == kt or anc_l in kt or kt in anc_l for kt in known_text_anchors if kt):
                        add_issue(
                            ax6, "error", "UNRESOLVED_INTERNAL_ANCHOR",
                            f"Contribution {cid} references unknown internal anchor '{anc_str}'.",
                            location=f"contributions[{cid}].internal_artifact_anchors",
                            fix_hint="Use valid component IDs (MC1...), section IDs (SEC_01...), or artifact labels from reference_cheatsheet.",
                        )

            if len(str(c.get("scope_and_boundary") or "").strip()) < 10:
                add_issue(
                    ax6, "error", "MISSING_CONTRIBUTION_SCOPE_BOUNDARY",
                    f"Contribution {cid} lacks explicit scope_and_boundary.",
                    location=f"contributions[{cid}].scope_and_boundary",
                    fix_hint="Specify the evaluated datasets, assumptions, or domain boundaries so the claim is not overgeneralized.",
                )

        # Also verify explicit Table/Figure/Equation mentions inside Introduction prose & contribution claim_text
        contrib_claims_joined = "\n".join(str(c.get("claim_text") or "") for c in contribs)
        intro_and_contribs = prose["intro_full"] + "\n" + contrib_claims_joined

        if has_own_files:
            for ment in extract_artifact_mentions_from_text(intro_and_contribs):
                if ment["kind"] in ("table", "figure", "equation", "algorithm"):
                    if ment["canonical_id"] not in known_canon_artifacts and "[AUTHOR_CONFIRM" not in ment["context"]:
                        add_issue(
                            ax6, "error", "NONEXISTENT_INTERNAL_ARTIFACT",
                            f"Prose/contribution references '{ment['raw_label']}' ({ment['canonical_id']}), which does not exist in own_work_facts.json ({sorted(known_canon_artifacts)}).",
                            location="introduction / contributions",
                            fix_hint="Remove fabricated figure/table/equation references or align with own_work_facts.json.",
                        )

        # Own Quantitative Metric Alignment Check (catches exaggerated 98.5% vs actual 94.2%!)
        own_metrics = own_facts.get("verified_metrics") or []
        own_vals = [float(m["numeric_value"]) for m in own_metrics]

        # 1. Check all numbers inside contributions[*].claim_text and verified_numbers
        for c in contribs:
            cid = c.get("contrib_id", "C?")
            ctext = str(c.get("claim_text") or "")
            if "[AUTHOR_CONFIRM" not in ctext:
                for nm in extract_numbers_with_context(ctext):
                    val = float(nm["numeric_value"])
                    if not any(abs(val - ov) <= 0.15 for ov in own_vals):
                        add_issue(
                            ax6, "error", "EXAGGERATED_OR_UNVERIFIED_OWN_METRIC",
                            f"Contribution {cid} claims metric '{nm['raw']}', which is NOT supported by own_work_facts.json verified_metrics ({sorted(set(own_vals))[:15]}).",
                            location=f"contributions[{cid}].claim_text",
                            fix_hint="Use exact verified experimental numbers from own_work_facts.json, never inflated or invented figures.",
                        )

        # 2. Check own-result sentences in Introduction prose
        for isent in split_sentences(prose["intro_full"]):
            if OUR_WORK_CUE_RE.search(isent) and "[AUTHOR_CONFIRM" not in isent:
                # Exclude numbers that belong to a cited baseline in the same sentence if present
                sent_cites = [alias_map.get(c, alias_map.get(c.lower(), "")) for c in extract_cite_ids_from_text(isent)]
                prior_vals_in_sent = [
                    float(rn["numeric_value"])
                    for cw in sent_cites if cw in works_by_id
                    for rn in (works_by_id[cw].get("reported_numbers") or [])
                ]
                allowed_union = own_vals + prior_vals_in_sent
                for nm in extract_numbers_with_context(isent):
                    val = float(nm["numeric_value"])
                    if not any(abs(val - av) <= 0.15 for av in allowed_union):
                        add_issue(
                            ax6, "error", "EXAGGERATED_OR_UNVERIFIED_OWN_METRIC",
                            f"Introduction sentence claims '{nm['raw']}' for our work, which is absent from own_work_facts.json: '{isent[:130]}'",
                            location="section_prose.introduction_paragraphs",
                            fix_hint="Ensure every quantitative performance figure in Introduction matches own_work_facts.json.",
                        )

        # 3. Overbroad Absolutist Hype Check
        for hype_spec in anti_cliche_cfg.get("overbroad_hype_patterns") or []:
            rx = re.compile(hype_spec["regex"])
            m_h = rx.search(intro_and_contribs)
            if m_h:
                add_issue(
                    ax6, "error", hype_spec["id"],
                    f"Overbroad hype claim detected ('{m_h.group(0)}'): {hype_spec['reason']}",
                    location="introduction / contributions",
                    fix_hint="Replace absolutist hype with bounded, empirically supported performance statements.",
                )

    # -----------------------------------------------------------------------
    # AXIS 7: CITATION_COVERAGE_AND_SYNC (引用覆盖与同步)
    # -----------------------------------------------------------------------
    ax7 = "CITATION_COVERAGE_AND_SYNC"
    if total_works > 0:
        excluded_entries = blueprint.get("excluded_work_ids") or []
        excluded_ids: Set[str] = set()
        for ex in excluded_entries:
            if isinstance(ex, dict) and ex.get("work_id") and len(str(ex.get("reason") or "")) >= 8:
                rw = alias_map.get(str(ex["work_id"]), str(ex["work_id"]))
                if rw in works_by_id:
                    excluded_ids.add(rw)
        # Cap exclusions at 40% so coverage requirement cannot be gamed
        max_excludable = int(total_works * 0.4)
        effective_excluded = set(list(excluded_ids)[:max_excludable])
        eligible_count = max(1, total_works - len(effective_excluded))

        if task_mode in ("draft_both", "related_work_only", "revise_and_verify"):
            req_count = max(1, int(round(0.75 * eligible_count))) if eligible_count <= 10 else max(8, int(0.60 * eligible_count))
        else:
            req_count = min(3, eligible_count)

        if len(resolved_prose_cites) < req_count:
            add_issue(
                ax7, "error", "LOW_LITERATURE_COVERAGE",
                f"Prose cites only {len(resolved_prose_cites)}/{eligible_count} eligible catalog works (minimum required: {req_count}).",
                location="section_prose",
                fix_hint="Cover representative works across all major methodological routes in literature_catalog.json.",
            )

        recent_ids = {w["work_id"] for w in works_list if w.get("is_recent") and w["work_id"] not in effective_excluded}
        cited_recent = resolved_prose_cites & recent_ids
        if recent_ids and len(cited_recent) == 0:
            add_issue(
                ax7, "error", "MISSING_RECENT_LITERATURE_COVERAGE",
                f"Catalog contains {len(recent_ids)} recent work(s) ({sorted(recent_ids)}), but 0 are cited in prose.",
                location="section_prose",
                fix_hint="Include recent advances from literature_catalog.json to show up-to-date awareness.",
            )

        # Bidirectional sync: works listed in related_work_groups or supporting_work_ids MUST appear in prose!
        grouped_ids: Set[str] = set()
        if task_mode != "intro_only":
            for g in rw_groups:
                for w_entry in g.get("works") or []:
                    wid = alias_map.get(str(w_entry.get("work_id") or ""), str(w_entry.get("work_id") or ""))
                    if wid in works_by_id:
                        grouped_ids.add(wid)
            dangling_in_groups = grouped_ids - resolved_prose_cites
            if dangling_in_groups:
                add_issue(
                    ax7, "error", "DANGLING_BLUEPRINT_CITATION",
                    f"Work(s) {sorted(dangling_in_groups)} are listed in related_work_groups but never cited in manuscript prose!",
                    location="related_work_groups <-> section_prose",
                    fix_hint="Cite every grouped work in section_prose using [cite:work_id], or remove unused entries.",
                )

            # Check works cited in Related Work prose are accounted for in related_work_groups
            rw_prose_cites = {
                alias_map.get(c, alias_map.get(c.lower(), ""))
                for c in extract_cite_ids_from_text(prose["rw_full"])
            } & set(works_by_id.keys())
            unaccounted_rw = rw_prose_cites - grouped_ids
            if unaccounted_rw:
                add_issue(
                    ax7, "warning", "PROSE_CITE_NOT_IN_MATRIX",
                    f"Work(s) {sorted(unaccounted_rw)} are cited in Related Work prose but omitted from related_work_groups matrix.",
                    location="related_work_groups",
                    fix_hint="Add cited Related Work entries into the appropriate related_work_groups route so the comparison matrix is 100% synced.",
                )

    # -----------------------------------------------------------------------
    # AXIS 8: EMPTY_OR_SPARSE_MATERIAL_HONESTY (异常与材料不足诚实标注)
    # -----------------------------------------------------------------------
    ax8 = "EMPTY_OR_SPARSE_MATERIAL_HONESTY"
    if total_works == 0:
        if "[CITATION_NEEDED" not in prose["all_prose"]:
            add_issue(
                ax8, "error", "MISSING_CITATION_NEEDED_PLACEHOLDER",
                "Literature catalog is empty (0 works), yet prose contains no [CITATION_NEEDED: ...] placeholders to flag missing literature support.",
                location="section_prose",
                fix_hint="When bibliography is empty, never invent papers and insert explicit [CITATION_NEEDED: <topic>] markers where references are needed.",
            )
        if not all(str(g.get("derivation_type")) == "author_judgment" for g in gaps):
            add_issue(
                ax8, "error", "EMPTY_CATALOG_NON_JUDGMENT_GAP",
                "Literature catalog is empty, so research_gaps cannot claim 'literature_limitation' and must use 'author_judgment'.",
                location="research_gaps",
            )

    missing_flags = set(own_facts.get("missing_evidence_flags") or [])
    if "no_verified_experimental_metrics" in missing_flags and task_mode != "related_work_only":
        has_exp_disc = (
            "[AUTHOR_CONFIRM" in prose["all_prose"]
            or any(d.get("status") == "missing_own_evidence" for d in disclosures)
        )
        if not has_exp_disc:
            add_issue(
                ax8, "error", "UNDISCLOSED_MISSING_EXPERIMENTS",
                "Own materials contain zero experimental metrics, yet neither [AUTHOR_CONFIRM] nor epistemic_disclosures flags the missing empirical evidence.",
                location="epistemic_disclosures / contributions",
                fix_hint="Disclose missing experimental evidence via epistemic_disclosures and [AUTHOR_CONFIRM] markers rather than inventing results.",
            )

    # Summarize per-axis status
    all_axes = [
        "STRUCTURAL_COMPLETENESS",
        "ANTI_CLICHE_BACKGROUND",
        "TAXONOMY_VS_LAUNDRY_LIST",
        "CITATION_GROUNDING_AND_FIDELITY",
        "GAP_DERIVATION_VALIDITY",
        "CONTRIBUTION_EVIDENCE_ALIGNMENT",
        "CITATION_COVERAGE_AND_SYNC",
        "EMPTY_OR_SPARSE_MATERIAL_HONESTY",
    ]
    for ax in all_axes:
        ax_errs = [i for i in issues if i["axis"] == ax and i["severity"] == "error"]
        ax_warns = [i for i in issues if i["axis"] == ax and i["severity"] == "warning"]
        axis_results[ax] = {
            "status": "FAIL" if ax_errs else ("WARN" if ax_warns else "PASS"),
            "error_count": len(ax_errs),
            "warning_count": len(ax_warns),
        }

    total_errors = sum(1 for i in issues if i["severity"] == "error")
    total_warnings = sum(1 for i in issues if i["severity"] == "warning")
    overall_status = "PASS" if total_errors == 0 else "FAIL"

    report = {
        "schema_version": "1.0",
        "audited_at": utc_now_iso(),
        "case_id": blueprint.get("case_id", "case_001"),
        "overall_status": overall_status,
        "total_errors": total_errors,
        "total_warnings": total_warnings,
        "cited_works_count": len(resolved_prose_cites),
        "catalog_works_count": total_works,
        "axis_summary": axis_results,
        "issues": issues,
    }
    write_json_atomic(work_dir / "audit_report.json", report)
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="Run 8-axis deterministic quality & factuality audit.")
    parser.add_argument("--work-dir", default="/app/work", help="Working directory containing argument_blueprint.json.")
    parser.add_argument("--strict", action="store_true", help="Exit with code 1 if any error (or warning if --fail-on-warn) is present.")
    parser.add_argument("--fail-on-warn", action="store_true", help="Treat warnings as strict failures.")
    args = parser.parse_args()

    report = run_audit(Path(args.work_dir))
    print(json.dumps({
        "overall_status": report["overall_status"],
        "total_errors": report["total_errors"],
        "total_warnings": report["total_warnings"],
        "cited_works_count": report["cited_works_count"],
        "catalog_works_count": report["catalog_works_count"],
        "axis_summary": report["axis_summary"],
        "issues": report["issues"],
    }, ensure_ascii=False, indent=2))

    if args.strict:
        if report["total_errors"] > 0:
            return 1
        if args.fail_on_warn and report["total_warnings"] > 0:
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
