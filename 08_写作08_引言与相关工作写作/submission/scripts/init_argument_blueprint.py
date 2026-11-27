#!/usr/bin/env python3
"""Stage 3 blueprint initializer: build structured argument_blueprint.json seeded with verified facts and literature."""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse
import json
import re
from pathlib import Path
from typing import Any, Dict, List, Set, Tuple

from common import normalize_whitespace, read_json, split_sentences, utc_now_iso, write_json_atomic

STOP_TOKENS: Set[str] = {
    "the", "and", "for", "with", "via", "from", "using", "based", "into", "over", "under",
    "study", "method", "methods", "model", "models", "approach", "approaches", "system",
    "analysis", "toward", "towards", "novel", "new", "deep", "learning", "paper", "framework",
    "data", "network", "networks", "research", "application", "performance",
}


def _extract_topic_tokens(work: Dict[str, Any]) -> Set[str]:
    hint = (work.get("method_route_hint") or "") + " " + (work.get("title") or "") + " " + (work.get("abstract_or_notes") or "")[:400]
    words = re.findall(r"[a-zA-Z]{4,}|[\u4e00-\u9fff]{2,4}", hint.lower())
    return {w for w in words if w not in STOP_TOKENS}


def cluster_works_into_routes(works: List[Dict[str, Any]], lang: str) -> List[Tuple[str, List[Dict[str, Any]]]]:
    if not works:
        return []
    if len(works) == 1:
        title = "现有代表性方法路线" if lang == "zh" else "Representative Existing Approaches"
        return [(title, works)]

    # First check if explicit method_route_hint exists on works
    by_hint: Dict[str, List[Dict[str, Any]]] = {}
    for w in works:
        h = (w.get("method_route_hint") or "").strip()
        if h:
            by_hint.setdefault(h, []).append(w)
    if len(by_hint) >= 2 and sum(len(v) for v in by_hint.values()) == len(works):
        return list(by_hint.items())

    # Greedy Jaccard partition into 2..3 thematic routes (never chronological!)
    token_sets = [_extract_topic_tokens(w) for w in works]
    # Pick two maximally dissimilar seed works as initial route centroids
    best_pair = (0, min(1, len(works) - 1))
    min_sim = 2.0
    for i in range(len(works)):
        for j in range(i + 1, len(works)):
            inter = len(token_sets[i] & token_sets[j])
            union = max(1, len(token_sets[i] | token_sets[j]))
            sim = inter / union
            if sim < min_sim:
                min_sim = sim
                best_pair = (i, j)

    k = 3 if len(works) >= 7 else 2
    seeds = [best_pair[0], best_pair[1]]
    if k == 3:
        # Pick 3rd work least similar to both seeds
        best_third = 0
        best_score = 2.0
        for idx in range(len(works)):
            if idx in seeds:
                continue
            s0 = len(token_sets[idx] & token_sets[seeds[0]]) / max(1, len(token_sets[idx] | token_sets[seeds[0]]))
            s1 = len(token_sets[idx] & token_sets[seeds[1]]) / max(1, len(token_sets[idx] | token_sets[seeds[1]]))
            mx = max(s0, s1)
            if mx < best_score:
                best_score = mx
                best_third = idx
        seeds.append(best_third)

    buckets: List[List[Dict[str, Any]]] = [[] for _ in seeds]
    bucket_tokens: List[Set[str]] = [set(token_sets[s]) for s in seeds]

    for idx, w in enumerate(works):
        if idx in seeds:
            b_idx = seeds.index(idx)
            buckets[b_idx].append(w)
            continue
        best_b = 0
        best_overlap = -1.0
        for b_idx in range(len(seeds)):
            inter = len(token_sets[idx] & bucket_tokens[b_idx])
            union = max(1, len(token_sets[idx] | bucket_tokens[b_idx]))
            score = inter / union
            if score > best_overlap:
                best_overlap = score
                best_b = b_idx
        buckets[best_b].append(w)
        bucket_tokens[best_b].update(token_sets[idx])

    out: List[Tuple[str, List[Dict[str, Any]]]] = []
    for idx, b in enumerate(buckets, start=1):
        if not b:
            continue
        rtitle = (
            f"路线 {idx}：[TODO_SYNTHESIZE: 命名该技术路线主题]"
            if lang == "zh"
            else f"Route {idx}: [TODO_SYNTHESIZE: Name this methodological route]"
        )
        out.append((rtitle, b))
    return out


def build_scaffold_blueprint(
    manifest: Dict[str, Any],
    own_facts: Dict[str, Any],
    lit_catalog: Dict[str, Any],
) -> Dict[str, Any]:
    cfg = manifest.get("configuration") or {}
    lang = cfg.get("language", "en")
    primary_lang = "zh" if lang == "zh" else "en"
    task_mode = cfg.get("task_mode", "draft_both")
    section_layout = cfg.get("section_layout", "separate_sections")
    citation_style = cfg.get("citation_style", "ieee")
    output_format = cfg.get("output_format", "md")

    works = lit_catalog.get("works") or []
    clustered = cluster_works_into_routes(works, primary_lang)

    related_groups: List[Dict[str, Any]] = []
    for g_idx, (rtitle, g_works) in enumerate(clustered, start=1):
        work_entries: List[Dict[str, Any]] = []
        for w in g_works:
            ev_lvl = w.get("evidence_level", "metadata_only")
            lim_cues = w.get("extracted_limitation_cues") or []
            abs_sents = split_sentences(w.get("abstract_or_notes") or "")
            default_lim = (
                lim_cues[0]
                if lim_cues
                else (
                    "[METADATA_ONLY_NO_ABSTRACT: derive boundary strictly from title/scope without inventing internal failure modes]"
                    if ev_lvl == "metadata_only"
                    else "[TODO_SYNTHESIZE: state verified limitation from abstract/notes]"
                )
            )
            work_entries.append({
                "work_id": w["work_id"],
                "problem_setting": w.get("problem_setting_hint") or (abs_sents[0] if abs_sents else f"Scoped by title: {w.get('title', '')}"),
                "method_route": w.get("method_route_hint") or "[TODO_SYNTHESIZE: summarize core mechanism]",
                "data_and_eval_regime": w.get("data_and_eval_hint") or ("[METADATA_ONLY]" if ev_lvl == "metadata_only" else "[TODO_SYNTHESIZE: summarize dataset/evaluation regime]"),
                "applicable_conditions": w.get("applicable_conditions_hint") or "[TODO_SYNTHESIZE: state operating assumptions/conditions]",
                "key_findings": abs_sents[1] if len(abs_sents) > 1 else (abs_sents[0] if abs_sents else w.get("title", "")),
                "verified_limitation": default_lim,
                "evidence_level": ev_lvl,
                "evidence_source": f"literature_catalog:{w['work_id']} ({ev_lvl})",
            })
        related_groups.append({
            "group_id": f"G{g_idx}",
            "route_title": rtitle,
            "grouping_rationale": "[TODO_SYNTHESIZE: explain shared formulation or mechanism uniting this route]",
            "shared_comparison_axis": "[TODO_SYNTHESIZE: specify trade-off dimension compared across works in this group]",
            "works": work_entries,
            "cross_work_synthesis": "[TODO_SYNTHESIZE: write comparative trade-off synthesis across works in this group using [cite:work_id]]",
        })

    # Pre-seed gap slot
    if works:
        seed_ids = [w["work_id"] for w in works[:2]]
        gaps = [
            {
                "gap_id": "GAP1",
                "gap_statement": "[TODO_SYNTHESIZE: formulate specific unresolved gap derived from cited works' limitations]",
                "derivation_type": "literature_limitation",
                "derived_from_work_ids": seed_ids,
                "limitation_evidence_summary": "[TODO_SYNTHESIZE: summarize exact limitations in derived_from_work_ids that create this gap]",
                "addressed_by_our_mechanism": "[TODO_SYNTHESIZE: explain how our proposed mechanism closes this gap]",
                "internal_mechanism_anchors": [
                    own_facts["method_components"][0]["component_id"]
                    if own_facts.get("method_components")
                    else (own_facts["valid_internal_anchor_ids"][0] if own_facts.get("valid_internal_anchor_ids") else "[AUTHOR_CONFIRM: method_anchor]")
                ],
            }
        ]
        disclosures: List[Dict[str, Any]] = []
    else:
        gaps = [
            {
                "gap_id": "GAP1",
                "gap_statement": "[TODO_SYNTHESIZE: state working gap qualified explicitly as author judgment]",
                "derivation_type": "author_judgment",
                "derived_from_work_ids": [],
                "limitation_evidence_summary": "No external bibliography supplied in input; derived as working engineering/scientific judgment from own problem statement.",
                "addressed_by_our_mechanism": "[TODO_SYNTHESIZE: explain how our mechanism addresses this bottleneck]",
                "internal_mechanism_anchors": [
                    own_facts["method_components"][0]["component_id"]
                    if own_facts.get("method_components")
                    else "[AUTHOR_CONFIRM: method_anchor]"
                ],
            }
        ]
        disclosures = [
            {
                "disclosure_id": "EP1",
                "claim_location": "GAP1 & Literature Positioning",
                "status": "author_judgment",
                "reason": "Input case contains zero bibliography records; prior-work claims use [CITATION_NEEDED: ...] placeholders and gaps are explicitly labeled as author judgment.",
                "action_for_author": "Supply verified .bib/.ris references to replace [CITATION_NEEDED] placeholders before journal submission.",
            }
        ]

    if not cfg.get("citation_style_explicit", True):
        disclosures.append({
            "disclosure_id": f"EP{len(disclosures) + 1}",
            "claim_location": "Formatting & Citations",
            "status": "style_assumption",
            "reason": f"Target venue citation style was not explicitly specified in case.json/task.md; formatted using '{citation_style}'.",
            "action_for_author": "Confirm target journal citation style if different from default.",
        })

    if "no_verified_experimental_metrics" in (own_facts.get("missing_evidence_flags") or []):
        disclosures.append({
            "disclosure_id": f"EP{len(disclosures) + 1}",
            "claim_location": "Contributions (Experimental Validation)",
            "status": "missing_own_evidence",
            "reason": "Own manuscript materials do not contain quantitative experiment results; no numbers were fabricated.",
            "action_for_author": "Fill in verified experimental metrics at [AUTHOR_CONFIRM] markers once experiments conclude.",
        })

    # Pre-seed contribution slots anchored to discovered own facts
    default_anchors: List[str] = []
    if own_facts.get("method_components"):
        default_anchors.append(own_facts["method_components"][0]["component_id"])
    if own_facts.get("artifacts"):
        default_anchors.append(own_facts["artifacts"][0]["label"])
    if not default_anchors:
        default_anchors = ["[AUTHOR_CONFIRM: internal_section_or_figure]"]

    contributions = [
        {
            "contrib_id": "C1",
            "claim_type": "method",
            "claim_text": "[TODO_SYNTHESIZE: state concrete methodological contribution grounded in own_work_facts]",
            "addresses_gap_ids": ["GAP1"],
            "internal_artifact_anchors": default_anchors[:2],
            "verified_numbers": [],
            "scope_and_boundary": "[TODO_SYNTHESIZE: state applicable domain/dataset regime without overclaiming]",
        },
        {
            "contrib_id": "C2",
            "claim_type": "empirical",
            "claim_text": "[TODO_SYNTHESIZE: state empirical/experimental contribution using ONLY exact numbers from reference_cheatsheet.available_verified_metrics]",
            "addresses_gap_ids": ["GAP1"],
            "internal_artifact_anchors": [
                a["label"] for a in (own_facts.get("artifacts") or []) if a.get("kind") == "table"
            ][:2] or default_anchors[:1],
            "verified_numbers": [],
            "scope_and_boundary": "[TODO_SYNTHESIZE: state evaluated datasets and experimental conditions]",
        },
    ]

    intro_heading = "1 引言" if primary_lang == "zh" else "1. Introduction"
    rw_heading = "2 相关工作" if primary_lang == "zh" else "2. Related Work"

    cheatsheet = {
        "available_work_ids": [
            {
                "work_id": w["work_id"],
                "first_author": w.get("first_author_surname", ""),
                "year": w.get("year", ""),
                "is_recent": w.get("is_recent", False),
                "evidence_level": w.get("evidence_level", "metadata_only"),
                "title": w.get("title", ""),
            }
            for w in works
        ],
        "available_method_components": [
            {"id": m["component_id"], "name": m["name"], "description": m["description"][:180]}
            for m in (own_facts.get("method_components") or [])
        ],
        "available_internal_artifacts": [
            {"canonical_id": a["canonical_id"], "label": a["label"], "context": a["caption_or_context"][:140]}
            for a in (own_facts.get("artifacts") or [])
        ],
        "available_verified_metrics": [
            {"raw": m["raw"], "kind": m["metric_kind"], "ref": m["artifact_ref"], "context": m["context_sentence"][:160]}
            for m in (own_facts.get("verified_metrics") or [])[:40]
        ],
    }

    blueprint = {
        "schema_version": "1.0",
        "blueprint_status": "scaffold_needs_agent_authoring",
        "generated_at": utc_now_iso(),
        "case_id": manifest.get("case_id", "case_001"),
        "language": lang,
        "task_mode": task_mode,
        "section_layout": section_layout,
        "citation_style": citation_style,
        "citation_style_explicit": cfg.get("citation_style_explicit", True),
        "output_format": output_format,
        "target_filename": cfg.get("target_filename", f"introduction_and_related_work.{output_format}"),
        "manuscript_title": own_facts.get("study_title") or "",
        "reference_cheatsheet": cheatsheet,
        "background_framing": (
            {
                "domain_context": (
                    own_facts["problem_context_snippets"][0]["sentence"]
                    if own_facts.get("problem_context_snippets")
                    else "[TODO_SYNTHESIZE: concrete domain context and operational requirement — NO cliches!]"
                ),
                "concrete_technical_bottleneck": "[TODO_SYNTHESIZE: specific unresolved technical constraint under target regime]",
                "why_now_driver": "[TODO_SYNTHESIZE: concrete driver explaining why solving this bottleneck matters now]",
                "supporting_work_ids": [w["work_id"] for w in works[:2]],
                "internal_context_anchor": (
                    own_facts["sections"][0]["section_id"] if own_facts.get("sections") else "task.md"
                ),
            }
            if task_mode != "related_work_only"
            else {
                "domain_context": (
                    own_facts["problem_context_snippets"][0]["sentence"]
                    if own_facts.get("problem_context_snippets")
                    else "Not applicable in related_work_only mode."
                ),
                "concrete_technical_bottleneck": "Scoped via related_work_groups and research_gaps in related_work_only mode.",
                "why_now_driver": "Scoped via related_work_closing_synthesis in related_work_only mode.",
                "supporting_work_ids": [w["work_id"] for w in works[:2]],
                "internal_context_anchor": (
                    own_facts["sections"][0]["section_id"] if own_facts.get("sections") else "task.md"
                ),
            }
        ),
        "comparison_dimensions": [
            "problem_setting",
            "method_route",
            "data_and_eval_regime",
            "applicable_conditions",
            "explicit_limitations",
        ],
        "related_work_groups": related_groups,
        "excluded_work_ids": [],
        "research_gaps": gaps,
        "contributions": contributions if task_mode != "related_work_only" else [],
        "epistemic_disclosures": disclosures,
        "section_prose": {
            "introduction_heading": intro_heading,
            "introduction_paragraphs": (
                [
                    {
                        "para_id": "P_INTRO_1",
                        "role": "grounded_background",
                        "text": "[TODO_SYNTHESIZE: Grounded background opening directly with domain task & bottleneck + [cite:work_id] — NEVER 'In recent years... widespread attention']",
                    },
                    {
                        "para_id": "P_INTRO_2",
                        "role": "prior_routes_tension",
                        "text": "[TODO_SYNTHESIZE: Concise tension across existing methodological routes and why their assumptions break down]",
                    },
                    {
                        "para_id": "P_INTRO_3",
                        "role": "gap_and_our_approach",
                        "text": "[TODO_SYNTHESIZE: Explicit research gap statement linked to our core mechanism and design rationale]",
                    },
                    {
                        "para_id": "P_INTRO_4",
                        "role": "contributions_block",
                        "text": "[TODO_SYNTHESIZE: Bulleted verifiable contributions mapped 1-to-1 to internal sections/tables/figures and exact own metrics]",
                    },
                ]
                if task_mode != "related_work_only"
                else []
            ),
            "related_work_heading": rw_heading,
            "related_work_intro": (
                "[TODO_SYNTHESIZE: Brief roadmap introducing the thematic comparison dimensions]"
                if task_mode != "intro_only"
                else ""
            ),
            "related_work_subsections": (
                [
                    {
                        "group_id": g["group_id"],
                        "subheading": f"2.{idx} {g['route_title']}" if primary_lang == "en" else f"2.{idx} {g['route_title']}",
                        "paragraphs": [
                            "[TODO_SYNTHESIZE: Comparative thematic analysis contrasting works in this route along shared dimensions using [cite:work_id] — NO single-paper laundry lists!]"
                        ],
                    }
                    for idx, g in enumerate(related_groups, start=1)
                ]
                if task_mode != "intro_only"
                else []
            ),
            "related_work_closing_synthesis": (
                "[TODO_SYNTHESIZE: Cross-route synthesis contrasting prior trade-offs with our method's specific positioning]"
                if task_mode != "intro_only"
                else ""
            ),
            "bilingual_secondary_markdown": "",
        },
        "change_log": [
            "Initialized structured argument_blueprint.json from ingested own_work_facts.json and literature_catalog.json."
        ],
    }
    return blueprint


def main() -> int:
    parser = argparse.ArgumentParser(description="Initialize argument_blueprint.json for Introduction & Related Work.")
    parser.add_argument("--work-dir", default="/app/work", help="Working directory containing manifest, own_work_facts, and literature_catalog.")
    parser.add_argument("--force", action="store_true", help="Overwrite existing argument_blueprint.json if present.")
    args = parser.parse_args()

    work_dir = Path(args.work_dir)
    bp_path = work_dir / "argument_blueprint.json"
    if bp_path.exists() and not args.force:
        print(json.dumps({"status": "skipped", "reason": "argument_blueprint.json already exists; pass --force to overwrite.", "path": str(bp_path)}))
        return 0

    manifest = read_json(work_dir / "manifest.json")
    own_facts = read_json(work_dir / "own_work_facts.json")
    lit_catalog = read_json(work_dir / "literature_catalog.json")

    bp = build_scaffold_blueprint(manifest, own_facts, lit_catalog)
    write_json_atomic(bp_path, bp)
    print(json.dumps({
        "status": "ok",
        "blueprint_path": str(bp_path),
        "task_mode": bp["task_mode"],
        "related_work_groups": len(bp["related_work_groups"]),
        "available_works": len(bp["reference_cheatsheet"]["available_work_ids"]),
        "available_metrics": len(bp["reference_cheatsheet"]["available_verified_metrics"]),
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
