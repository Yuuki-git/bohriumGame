#!/usr/bin/env python3
"""Stage 3: Initialize an evidence-grounded Knowledge Graph draft scaffold (kg_draft.json)
from corpus_index.json and ontology.json, pre-populating strictly isolated per-paper metadata
and cross-paper alignment/non-merge hints without fabricating any scientific entities or edges.
"""

import sys

sys.dont_write_bytecode = True

import argparse
from pathlib import Path
from typing import Any, Dict, List, Optional

from common import (
    DEFAULT_WORK_DIR,
    load_ontology,
    read_json,
    utc_now_iso,
    write_json,
)


def run_scaffold(work_dir: Path, overwrite: bool = False) -> Dict[str, Any]:
    corpus_path = work_dir / "corpus_index.json"
    if not corpus_path.exists():
        raise FileNotFoundError(f"corpus_index.json not found at {corpus_path}; run ingest first.")

    draft_path = work_dir / "kg_draft.json"
    if draft_path.exists() and not overwrite:
        return read_json(draft_path)

    corpus = read_json(corpus_path)
    ontology = load_ontology()
    align_path = work_dir / "alignment_candidates.json"
    align_hints = read_json(align_path) if align_path.exists() else {}

    papers_list: List[Dict[str, Any]] = []
    for sid, pinfo in corpus.get("papers", {}).items():
        papers_list.append({
            "source_id": sid,
            "role": pinfo.get("role"),
            "doi": pinfo.get("doi"),
            "title": pinfo.get("title"),
            "authors": pinfo.get("authors") or [],
            "year": pinfo.get("year"),
            "journal": pinfo.get("journal"),
            "license": pinfo.get("license"),
            "source_hash": pinfo.get("source_hash"),
            "location_type": pinfo.get("location_type", corpus.get("default_location_type", "jats_paragraph_id")),
            "xml_file": pinfo.get("xml_file"),
            "paragraph_count": pinfo.get("paragraph_count", 0),
        })

    scaffold: Dict[str, Any] = {
        "schema_version": "1.0.0",
        "case_id": corpus.get("case_id"),
        "created_at_utc": utc_now_iso(),
        "graph_metadata": {
            "topic": "",
            "bundle_mode": corpus.get("bundle_mode"),
            "no_pdf_pages": bool(corpus.get("no_pdf_pages", True)),
            "location_type": corpus.get("default_location_type", "jats_paragraph_id"),
            "independent_paper_count": corpus.get("independent_paper_count", len(papers_list)),
            "ontology_version": ontology.get("schema_version", "1.0.0"),
            "notes": "Populate nodes, edges, merge_decisions, non_merge_decisions, and conflicts_and_uncertainties strictly from reading packs. NEVER fabricate PDF page numbers or infer absent image/supplement/raw data.",
        },
        "papers": papers_list,
        "controlled_vocabulary_reference": {
            "entity_types": list(ontology["entity_types"].keys()),
            "relation_types": list(ontology["relation_types"].keys()),
            "attribution_values": ontology["attribution_values"],
            "evidence_strength_values": ontology["evidence_strength_values"],
            "merge_decision_types": ontology["merge_decision_types"],
            "non_merge_reason_codes": ontology["non_merge_reason_codes"],
        },
        "nodes": [],
        "edges": [],
        "merge_decisions": [],
        "non_merge_decisions": [],
        "conflicts_and_uncertainties": [],
        "unreported_items": [
            "No raw image pixels, supplementary files, or underlying experimental/clinical datasets are included in the text bundle; values absent from source paragraphs remain explicitly unreported."
        ],
        "alignment_review_queue": {
            "acronym_collisions_to_guard": align_hints.get("acronym_collisions", [])[:15],
            "top_cross_paper_shared_terms": align_hints.get("cross_paper_shared_terms", [])[:25],
            "non_merge_risk_candidates": align_hints.get("non_merge_risk_candidates", [])[:20],
        },
        "planned_queries": [
            {
                "query_id": "Q1",
                "query_type": "cross_paper_compare",
                "question": "Which canonical concepts/methods/metrics align across independent papers, and which shared-term instances were intentionally kept separate (non-merged) due to distinct samples, cohorts, or conditions?",
            },
            {
                "query_id": "Q2",
                "query_type": "multi_hop_path",
                "question": "What multi-hop evidence chains link materials/methods through tasks/conditions to measured metrics or reported findings?",
            },
            {
                "query_id": "Q3",
                "query_type": "conflict_and_condition_audit",
                "question": "Where do papers report divergent, conditional, or contradicting findings, and what experimental/contextual conditions separate them?",
            },
            {
                "query_id": "Q4",
                "query_type": "attribution_evidence_audit",
                "question": "How do extracted relations partition across author_direct, cited_prior_work, and speculative_hypothesis with quantitative qualifiers?",
            },
            {
                "query_id": "Q5",
                "query_type": "hub_community_analysis",
                "question": "Which high-degree hub entities act as structural bridges across papers versus paper-specific clusters?",
            },
            {
                "query_id": "Q6",
                "query_type": "gap_honesty_check",
                "question": "What clinically/experimentally relevant details, head-to-head comparisons, or absent modalities cannot be determined from the text bundle alone?",
            },
        ],
    }

    write_json(draft_path, scaffold)
    return scaffold


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Initialize kg_draft.json scaffold from corpus_index.json.")
    parser.add_argument("--work-dir", type=Path, default=DEFAULT_WORK_DIR)
    parser.add_argument("--overwrite", action="store_true")
    args = parser.parse_args(argv)

    sc = run_scaffold(args.work_dir, overwrite=args.overwrite)
    print(
        f"[scaffold] wrote kg_draft.json with {len(sc['papers'])} papers, "
        f"{len(sc['alignment_review_queue']['top_cross_paper_shared_terms'])} cross-paper term hints, "
        f"{len(sc['alignment_review_queue']['non_merge_risk_candidates'])} non-merge risk hints."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
