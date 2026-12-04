#!/usr/bin/env python3
"""Stage 3: Generate a structure-locked notes_draft.json scaffold from paper_index.json.

Pre-populates:
- Exact native section outline in original paper order (preserving section_id,
  native_number, native_title, level, page span, and paragraph range)
- Standardized cross-paper comparable Paper Card fields (plus any case-specific custom fields)
- Acronym/synonym canonicalization hints from paper_index.json
- Structured slots for condition_boundaries, knowledge_items, task_specific_answers,
  and pre-populated extraction-limit uncertainty records
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

sys.dont_write_bytecode = True

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from common import read_json, utc_now_iso, write_json  # noqa: E402

STANDARD_PAPER_CARD_FIELDS: List[Dict[str, str]] = [
    {
        "key": "title",
        "label": "Title",
        "default_verification_mode": "machine_checkable",
        "guidance": "Exact paper title as written in the source document.",
    },
    {
        "key": "authors",
        "label": "Authors & Affiliations",
        "default_verification_mode": "machine_checkable",
        "guidance": "Author list (and key affiliations if reported).",
    },
    {
        "key": "year",
        "label": "Publication Year",
        "default_verification_mode": "machine_checkable",
        "guidance": "Publication/preprint year, or not_reported if absent from source.",
    },
    {
        "key": "venue_or_source",
        "label": "Venue / Source",
        "default_verification_mode": "machine_checkable",
        "guidance": "Journal, conference, preprint server, or technical report source.",
    },
    {
        "key": "doi_or_identifier",
        "label": "DOI / Identifier",
        "default_verification_mode": "machine_checkable",
        "guidance": "DOI, arXiv ID, or report number; mark not_reported if absent.",
    },
    {
        "key": "domain_and_study_type",
        "label": "Domain & Study Type",
        "default_verification_mode": "human_review_required",
        "guidance": "Research discipline and study design (experimental, theoretical, empirical benchmark, survey, clinical, etc.).",
    },
    {
        "key": "research_problem_and_gap",
        "label": "Research Problem & Gap",
        "default_verification_mode": "human_review_required",
        "guidance": "Core scientific/engineering problem addressed and the specific gap in prior work.",
    },
    {
        "key": "research_questions_or_hypotheses",
        "label": "Research Questions / Hypotheses",
        "default_verification_mode": "human_review_required",
        "guidance": "Explicit research questions, hypotheses, or design objectives.",
    },
    {
        "key": "datasets_materials_and_samples",
        "label": "Datasets / Materials / Samples",
        "default_verification_mode": "machine_checkable",
        "guidance": "Exact datasets, materials, compositions, organisms, sample sizes (n), or splits.",
    },
    {
        "key": "methods_and_experimental_setup",
        "label": "Methods & Experimental Setup",
        "default_verification_mode": "machine_checkable",
        "guidance": "Core methodology, apparatus, algorithms, key parameters, and control protocols.",
    },
    {
        "key": "baselines_and_evaluation_metrics",
        "label": "Baselines & Evaluation Metrics",
        "default_verification_mode": "machine_checkable",
        "guidance": "Baseline comparators, controls, and quantitative evaluation metrics.",
    },
    {
        "key": "key_quantitative_findings",
        "label": "Key Quantitative Findings",
        "default_verification_mode": "machine_checkable",
        "guidance": "Primary numerical results with exact units, baselines, uncertainty/error bars, and statistical tests if reported.",
    },
    {
        "key": "enabling_premises_and_conditions",
        "label": "Enabling Premises & Validity Conditions",
        "default_verification_mode": "human_review_required",
        "guidance": "Explicit environmental, material, statistical, or operational conditions required for the findings to hold.",
    },
    {
        "key": "main_conclusions",
        "label": "Main Conclusions",
        "default_verification_mode": "human_review_required",
        "guidance": "Primary conclusions strictly bounded by reported evidence.",
    },
    {
        "key": "author_stated_limitations",
        "label": "Author-Stated Limitations",
        "default_verification_mode": "machine_checkable",
        "guidance": "Limitations, failure modes, or caveats explicitly acknowledged by the authors.",
    },
    {
        "key": "unreported_or_implicit_limitations",
        "label": "Unreported / Implicit Limitations & Gaps",
        "default_verification_mode": "human_review_required",
        "guidance": "Important methodological details, controls, error bars, or boundary conditions absent from the paper (distinguish clearly from author-stated limits).",
    },
    {
        "key": "code_and_data_availability",
        "label": "Code & Data Availability",
        "default_verification_mode": "machine_checkable",
        "guidance": "Repository URLs, dataset accession IDs, or explicit not_reported status.",
    },
    {
        "key": "applicability_and_generalization_boundaries",
        "label": "Applicability & Generalization Boundaries",
        "default_verification_mode": "human_review_required",
        "guidance": "Where the method/findings apply and where extrapolation is unsupported.",
    },
]


def build_notes_scaffold(
    paper_index: Dict[str, Any],
    manifest: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Build pre-seeded notes_draft.json preserving native section structure and contract hooks."""
    manifest = manifest or {}
    docs = paper_index.get("documents", [])
    sections = paper_index.get("sections", [])
    diag = paper_index.get("diagnostics", {})

    # Detect whether ALL indexed documents are unreadable (encrypted / scanned without OCR / empty / failed)
    unreadable_statuses = {"encrypted_locked", "scanned_no_ocr", "extraction_failed", "empty"}
    all_unreadable = (
        not docs
        or all(d.get("extraction_status") in unreadable_statuses for d in docs)
        or int(diag.get("total_paragraphs", 0)) == 0
    )
    unreadable_reason = ""
    if all_unreadable:
        if docs:
            doc_summary = ", ".join(f"{d.get('filename', '?')} ({d.get('extraction_status', 'unknown')})" for d in docs)
            unreadable_reason = (
                f"Checked all indexed source document(s): {doc_summary}. "
                "No extractable text layer was available (encrypted, image-only without OCR, or empty)."
            )
        else:
            unreadable_reason = "No readable source documents were indexed."

    # Determine which sections require structured summaries
    non_ref_sections = [s for s in sections if s.get("section_role") != "references"]
    has_substantive_sections = any(
        s.get("section_role") in {"abstract", "body", "limitations", "conclusion"} for s in non_ref_sections
    )

    section_summaries: List[Dict[str, Any]] = []
    for sec in non_ref_sections:
        role = sec.get("section_role", "body")
        # Include frontmatter only if there are no body sections or if it's small metadata reference
        if role == "frontmatter" and has_substantive_sections:
            continue
        pids = sec.get("paragraph_ids", [])
        section_summaries.append(
            {
                "section_id": sec["section_id"],
                "doc_id": sec["doc_id"],
                "native_number": sec.get("number", ""),
                "native_title": sec.get("title", ""),
                "raw_heading": sec.get("raw_heading", ""),
                "level": sec.get("level", 1),
                "section_role": role,
                "page_start": sec.get("page_start"),
                "page_end": sec.get("page_end"),
                "paragraph_id_range": f"{pids[0]}..{pids[-1]}" if pids else "",
                "source_text_file": f"sections_text/{sec['section_id']}.txt",
                "purpose": "TODO: State the role/objective of this section in the paper's argument.",
                "core_argument_and_methods": "TODO: Summarize the main argument, design, or analytical steps in this section.",
                "key_evidence_and_results": "TODO: Record concrete evidence, metrics, figures/tables, or state not_applicable if conceptual.",
                "transition_from_previous": "TODO: Explain how this section builds on the preceding section (or 'Opening section').",
                "transition_to_next": "TODO: Explain what question/result this section hands off to the next section (or 'Closing section').",
                "conditions_and_caveats": "TODO: Capture premises, experimental/model conditions, or caveats mentioned in this section.",
                "verification_mode": "machine_checkable",
                "anchors": [],
            }
        )

    # Build Paper Card skeleton (never emit fake 'reported' items when all docs are encrypted/unreadable)
    paper_card: Dict[str, Any] = {}
    for spec in STANDARD_PAPER_CARD_FIELDS:
        if all_unreadable:
            paper_card[spec["key"]] = {
                "label": spec["label"],
                "value": "",
                "reporting_status": "cannot_determine",
                "reason_if_unreported": unreadable_reason,
                "verification_mode": "human_review_required",
                "anchors": [],
                "_guidance": spec["guidance"],
            }
        else:
            paper_card[spec["key"]] = {
                "label": spec["label"],
                "value": "TODO: Fill strictly from source text or set reporting_status to not_reported/cannot_determine.",
                "reporting_status": "reported",
                "reason_if_unreported": "",
                "verification_mode": spec["default_verification_mode"],
                "anchors": [],
                "_guidance": spec["guidance"],
            }

    # Add custom fields requested by case.json
    for cf in manifest.get("custom_fields", []):
        key = cf.strip().lower().replace(" ", "_")
        if key and key not in paper_card:
            if all_unreadable:
                paper_card[key] = {
                    "label": cf,
                    "value": "",
                    "reporting_status": "cannot_determine",
                    "reason_if_unreported": unreadable_reason,
                    "verification_mode": "human_review_required",
                    "anchors": [],
                    "_guidance": f"Case-specified custom field: {cf}",
                }
            else:
                paper_card[key] = {
                    "label": cf,
                    "value": "TODO: Fill strictly from source text or mark not_reported/cannot_determine.",
                    "reporting_status": "reported",
                    "reason_if_unreported": "",
                    "verification_mode": "human_review_required",
                    "anchors": [],
                    "_guidance": f"Case-specified custom field: {cf}",
                }

    # Pre-seed task_specific_answers from bootstrap_manifest.json
    task_answers: List[Dict[str, Any]] = []
    for q in manifest.get("task_questions", []):
        if all_unreadable:
            task_answers.append(
                {
                    "question_id": q["question_id"],
                    "question": q["question"],
                    "answer": "",
                    "reporting_status": "cannot_determine",
                    "reason_if_unreported": unreadable_reason,
                    "verification_mode": "human_review_required",
                    "anchors": [],
                }
            )
        else:
            task_answers.append(
                {
                    "question_id": q["question_id"],
                    "question": q["question"],
                    "answer": "TODO: Answer directly from indexed source text with verbatim anchors.",
                    "reporting_status": "reported",
                    "reason_if_unreported": "",
                    "verification_mode": "human_review_required",
                    "anchors": [],
                }
            )

    # Auto-populate extraction limitations in uncertainty_and_conflicts so they are never missed
    uncertainty_and_conflicts: List[Dict[str, Any]] = []
    issue_idx = 1

    for enc in diag.get("encrypted_docs", []):
        uncertainty_and_conflicts.append(
            {
                "issue_id": f"unc_{issue_idx:02d}",
                "category": "extraction_limit",
                "description": f"Source PDF '{enc}' is password-encrypted and locked; content could not be extracted.",
                "searched_scope": f"Full file {enc}",
                "impact": "Document text unavailable; conclusions cannot be extracted without password or unlocked copy.",
                "human_action_needed": "Provide an unlocked/decrypted copy of the PDF.",
                "related_anchors": [],
            }
        )
        issue_idx += 1

    if diag.get("scanned_pages"):
        pages_desc = ", ".join(f"{p['filename']} p.{p['page']}" for p in diag["scanned_pages"][:15])
        uncertainty_and_conflicts.append(
            {
                "issue_id": f"unc_{issue_idx:02d}",
                "category": "ocr_or_visual_gap",
                "description": f"Scanned/image-only pages with insufficient text layer detected: {pages_desc}.",
                "searched_scope": pages_desc,
                "impact": "Text on scanned pages was not extractable without OCR; any claims from these pages cannot be verified from text layer.",
                "human_action_needed": "Run OCR or manually inspect rendered page images for these pages.",
                "related_anchors": [],
            }
        )
        issue_idx += 1

    if diag.get("garbled_pages"):
        pages_desc = ", ".join(f"{p['filename']} p.{p['page']}" for p in diag["garbled_pages"][:15])
        uncertainty_and_conflicts.append(
            {
                "issue_id": f"unc_{issue_idx:02d}",
                "category": "extraction_limit",
                "description": f"Garbled glyph encoding (CID/replacement characters) detected on: {pages_desc}.",
                "searched_scope": pages_desc,
                "impact": "Some mathematical symbols, units, or text spans on these pages may be corrupted.",
                "human_action_needed": "Visually inspect original PDF pages to verify formulas and numeric symbols.",
                "related_anchors": [],
            }
        )
        issue_idx += 1

    if diag.get("missing_visual_refs"):
        labels = ", ".join(m["ref_label"] for m in diag["missing_visual_refs"][:12])
        uncertainty_and_conflicts.append(
            {
                "issue_id": f"unc_{issue_idx:02d}",
                "category": "ocr_or_visual_gap",
                "description": f"Body text references visual/tabular items without extracted caption blocks: {labels}.",
                "searched_scope": "Full indexed document text layer",
                "impact": "Values shown only inside figure plots, diagrams, or unextracted tables cannot be verified from text alone.",
                "human_action_needed": "Inspect original figure/table graphics in the PDF if exact visual readings are required.",
                "related_anchors": [],
            }
        )
        issue_idx += 1

    scaffold = {
        "schema_version": "1.1.0",
        "metadata": {
            "case_id": manifest.get("case_id", "standalone_case"),
            "generated_at": utc_now_iso(),
            "output_language": manifest.get("output_language", "zh_en_adaptive"),
            "source_documents": [
                {
                    "doc_id": d["doc_id"],
                    "filename": d["filename"],
                    "is_paginated": bool(d.get("is_paginated", True)),
                    "page_count": d.get("page_count"),
                    "extraction_status": d["extraction_status"],
                    "backend": d["backend"],
                }
                for d in docs
            ],
            "tags": [],
            "domains": [],
            "needs_batched_reading": bool(diag.get("needs_batched_reading", False)),
        },
        "canonical_term_hints": [
            {
                "acronym": a["acronym"],
                "canonical_expansion": a["canonical_expansion"],
                "aliases": a["aliases"],
                "first_paragraph_id": a["first_paragraph_id"],
                "first_page": a.get("first_page"),
            }
            for a in paper_index.get("acronyms", [])
        ],
        "paper_card": paper_card,
        "section_summaries": section_summaries,
        "condition_boundaries": (
            []
            if all_unreadable
            else [
                {
                    "boundary_id": "cb_01",
                    "claim_ref": "TODO: Short title/reference to the quantitative finding or conclusion",
                    "finding_statement": "TODO: Concise statement of the claim whose validity conditions are recorded.",
                    "condition_type": "experimental_setup",
                    "enabling_conditions": "TODO: Specific parameters, atmosphere, temperature, dataset split, sample criteria, or theoretical assumptions making the claim hold.",
                    "failure_or_exclusion_regime": "TODO: Regime where the claim fails, degrades, or was not tested (or state not_reported in source).",
                    "reporting_status": "reported",
                    "reason_if_unreported": "",
                    "verification_mode": "machine_checkable",
                    "anchors": [],
                }
            ]
        ),
        "knowledge_items": (
            []
            if all_unreadable
            else [
                {
                    "item_id": "ki_01",
                    "item_type": "concept",
                    "canonical_term": "TODO: Canonical term (merge acronyms/synonyms into aliases instead of creating duplicate items)",
                    "aliases": [],
                    "summary": "TODO: Atomic, self-contained, reusable explanation grounded in the paper.",
                    "quantitative_values": "",
                    "conditions_of_validity": "TODO: Conditions/scope under which this knowledge item holds.",
                    "related_items": [],
                    "tags": [],
                    "verification_mode": "machine_checkable",
                    "anchors": [],
                }
            ]
        ),
        "task_specific_answers": task_answers,
        "uncertainty_and_conflicts": uncertainty_and_conflicts,
    }
    return scaffold


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Stage 3: Generate structure-locked notes_draft.json scaffold.")
    parser.add_argument("--index", type=Path, required=True, help="Path to paper_index.json.")
    parser.add_argument("--manifest", type=Path, default=None, help="Optional path to bootstrap_manifest.json.")
    parser.add_argument("--output", type=Path, default=Path("/app/work/notes_draft.json"), help="Output scaffold path.")
    args = parser.parse_args(argv)

    paper_index = read_json(args.index)
    manifest = read_json(args.manifest) if (args.manifest and args.manifest.exists()) else None
    scaffold = build_notes_scaffold(paper_index, manifest)
    write_json(args.output, scaffold)

    print(
        json.dumps(
            {
                "scaffold_path": str(args.output),
                "paper_card_fields": len(scaffold["paper_card"]),
                "section_summaries_seeded": len(scaffold["section_summaries"]),
                "task_questions_seeded": len(scaffold["task_specific_answers"]),
                "acronym_hints": len(scaffold["canonical_term_hints"]),
                "prepopulated_uncertainties": len(scaffold["uncertainty_and_conflicts"]),
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
