#!/usr/bin/env python3
"""Stage 5: Multi-format reusable export & Harbor runtime-contract packing.

Exports verified notes_draft.json into:
1. structured_notes.md   — Obsidian/Logseq/Notion-ready Markdown with YAML frontmatter,
                           Comparable Paper Card, Native Section-Aligned Digest,
                           Validity Conditions Ledger, Atomic Knowledge Items,
                           Uncertainty Ledger, and Machine-vs-Human Checklist.
2. structured_notes.json — Clean normalized structured JSON (with verification summary).
3. knowledge_items.jsonl — Line-delimited atomic knowledge records for search/RAG/synthesis.
4. paper_card_row.csv    — Single-row cross-paper comparable CSV table.
5. result.json           — Harbor runtime-contract output preserving ALL original
                           output_contract fields + case_id, honest status, sources,
                           uncertainty, verification metrics, and change_records.
"""

from __future__ import annotations

import argparse
import copy
import csv
import io
import json
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

sys.dont_write_bytecode = True

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from common import (  # noqa: E402
    ensure_dir,
    extract_contract_spec,
    find_contract_placeholder_leaks,
    merge_contract_result,
    read_json,
    utc_now_iso,
    value_matches_declared_type,
    write_json,
    write_text_utf8,
)
from index_paper import build_document_structure  # noqa: E402
from verify_notes import render_verification_markdown, verify_notes  # noqa: E402


def _yaml_quote(val: Any) -> str:
    """Safely format a scalar value for YAML frontmatter without requiring PyYAML."""
    if val is None:
        return '""'
    if isinstance(val, bool):
        return "true" if val else "false"
    if isinstance(val, (int, float)):
        return str(val)
    s = str(val).replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ").strip()
    return f'"{s}"'


def _escape_md_cell(val: Any) -> str:
    """Escape pipes and newlines for clean GitHub-Flavored Markdown table cells."""
    if val is None:
        return ""
    s = str(val).replace("|", "\\|").replace("\r\n", " ").replace("\n", " ").strip()
    return re.sub(r"\s+", " ", s)


def format_anchor_inline(anc: Dict[str, Any], include_quote: bool = True) -> str:
    """Format a provenance anchor in canonical human-verifiable syntax."""
    parts: List[str] = []
    if anc.get("doc_id") and anc["doc_id"] != "d1":
        parts.append(str(anc["doc_id"]))
    if anc.get("section_id"):
        parts.append(str(anc["section_id"]))
    if anc.get("page") is not None:
        parts.append(f"p.{anc['page']}")
    if anc.get("paragraph_id"):
        parts.append(str(anc["paragraph_id"]))
    for extra in ("figure_id", "table_id", "equation_id"):
        if anc.get(extra):
            parts.append(str(anc[extra]))
    loc = f"`[{' | '.join(parts)}]`"
    quote = str(anc.get("evidence_quote") or "").strip()
    if include_quote and quote:
        short_q = quote if len(quote) <= 180 else (quote[:177] + "...")
        return f'{loc} "{short_q}"'
    return loc


def _clean_notes_for_export(notes: Dict[str, Any]) -> Dict[str, Any]:
    """Strip internal scaffold guidance keys (_guidance) for clean JSON output."""
    cleaned = json.loads(json.dumps(notes, ensure_ascii=False))
    pc = cleaned.get("paper_card")
    if isinstance(pc, dict):
        for fobj in pc.values():
            if isinstance(fobj, dict):
                fobj.pop("_guidance", None)
    return cleaned


def _get_card_scalar(paper_card: Dict[str, Any], key: str, fallback: str = "") -> str:
    fobj = paper_card.get(key)
    if isinstance(fobj, dict):
        if fobj.get("reporting_status") == "reported" and str(fobj.get("value") or "").strip():
            return str(fobj["value"]).strip()
        return str(fobj.get("reporting_status") or fallback)
    return fallback


def compute_decoupled_states(
    paper_index: Dict[str, Any],
    verification: Optional[Dict[str, Any]],
    manifest: Optional[Dict[str, Any]] = None,
) -> Tuple[str, str, str, List[str]]:
    """Compute Topic #108 decoupled (parse_status, case_status, status, partial_limits).

    - parse_status: 'ok' | 'partial' | 'failed'
    - case_status : 'completed' | 'partial' | 'blocked' | 'failed'
    - status      : 'completed' | 'partial' | 'cannot_determine' | 'failed' (compat mapping)
    """
    limits: List[str] = []
    docs = paper_index.get("documents", [])
    diag = paper_index.get("diagnostics", {})
    case_parse_error = (manifest or {}).get("case_parse_error")

    if case_parse_error:
        limits.append(f"Case metadata parse error: {case_parse_error}")

    if not docs:
        limits.append("No source documents were indexed.")
        return "failed", "failed", "failed", limits

    statuses = [d.get("extraction_status", "unknown") for d in docs]
    if all(s in {"encrypted_locked", "extraction_failed", "empty"} for s in statuses):
        for d in docs:
            limits.append(f"Document '{d['filename']}' extraction_status={d['extraction_status']}.")
        return "failed", "failed", "failed", limits

    if all(s == "scanned_no_ocr" for s in statuses):
        limits.append("All source documents are scanned/image-only PDFs without an extractable text layer or OCR output.")
        return "failed", "blocked", "cannot_determine", limits

    parse_partial = False
    if any(s in {"scanned_no_ocr", "partial_quality_issues", "encrypted_locked", "empty", "extraction_failed"} for s in statuses):
        parse_partial = True
        for d in docs:
            if d.get("extraction_status") != "ok":
                limits.append(f"Document '{d['filename']}' had extraction_status={d['extraction_status']}.")
    if diag.get("scanned_pages"):
        parse_partial = True
        limits.append(f"{len(diag['scanned_pages'])} page(s) were scanned/image-only without text layer.")
    if diag.get("garbled_pages"):
        parse_partial = True
        limits.append(f"{len(diag['garbled_pages'])} page(s) had garbled glyph encoding.")

    parse_status = "partial" if (parse_partial or case_parse_error) else "ok"

    has_partial = parse_partial or bool(case_parse_error)
    if verification is not None:
        err_cnt = int(verification.get("summary_metrics", {}).get("errors_count", 0))
        if err_cnt > 0 or not verification.get("passed", False):
            has_partial = True
            limits.append(f"Verification audit reported {err_cnt} unresolved error(s); see verification_report.md.")

    if has_partial:
        return parse_status, "partial", "partial", limits
    return parse_status, "completed", "completed", limits


def compute_honest_status(
    paper_index: Dict[str, Any],
    verification: Optional[Dict[str, Any]],
) -> Tuple[str, List[str]]:
    """Backward-compatible wrapper returning (status, partial_limits)."""
    _, _, status, limits = compute_decoupled_states(paper_index, verification)
    return status, limits


def render_structured_markdown(
    notes: Dict[str, Any],
    paper_index: Dict[str, Any],
    verification: Optional[Dict[str, Any]],
    status: str,
) -> str:
    """Render Obsidian/Logseq/Notion-ready Markdown notes with YAML frontmatter."""
    meta = notes.get("metadata", {})
    pc = notes.get("paper_card", {})
    vm = (verification or {}).get("summary_metrics", {})

    title = _get_card_scalar(pc, "title", meta.get("case_id", "Untitled Paper"))
    authors = _get_card_scalar(pc, "authors", "not_reported")
    year = _get_card_scalar(pc, "year", "not_reported")
    venue = _get_card_scalar(pc, "venue_or_source", "not_reported")
    doi = _get_card_scalar(pc, "doi_or_identifier", "not_reported")
    source_files = [d["filename"] for d in paper_index.get("documents", [])]

    tags = list(meta.get("tags") or [])
    if not tags:
        # Derive clean tags from knowledge items
        tag_set = []
        for ki in notes.get("knowledge_items", []):
            for t in ki.get("tags", []):
                if t and t not in tag_set:
                    tag_set.append(t)
        tags = tag_set[:12]

    domains = list(meta.get("domains") or [])

    lines: List[str] = [
        "---",
        f"title: {_yaml_quote(title)}",
        f"authors: {_yaml_quote(authors)}",
        f"year: {_yaml_quote(year)}",
        f"venue: {_yaml_quote(venue)}",
        f"doi: {_yaml_quote(doi)}",
        f"case_id: {_yaml_quote(meta.get('case_id', 'standalone_case'))}",
        f"status: {_yaml_quote(status)}",
        f"output_language: {_yaml_quote(meta.get('output_language', 'zh_en_adaptive'))}",
        f"generated_at: {_yaml_quote(utc_now_iso())}",
        "source_files:",
    ]
    for sf in source_files:
        lines.append(f"  - {_yaml_quote(sf)}")
    lines.append("tags:")
    for t in (tags or ["literature-notes"]):
        lines.append(f"  - {_yaml_quote(t)}")
    if domains:
        lines.append("domains:")
        for d in domains:
            lines.append(f"  - {_yaml_quote(d)}")
    if vm:
        lines.append(f"section_coverage_ratio: {vm.get('section_coverage_ratio', 0.0)}")
        lines.append(f"anchor_pass_rate: {vm.get('anchor_pass_rate', 0.0)}")
        lines.append(f"numeric_pass_rate: {vm.get('numeric_pass_rate', 1.0)}")
        lines.append(f"verification_errors: {vm.get('errors_count', 0)}")
        lines.append(f"machine_checkable_items: {vm.get('machine_checkable_count', 0)}")
        lines.append(f"human_review_required_items: {vm.get('human_review_required_count', 0)}")
    lines.extend(["---", "", f"# {title}", ""])
    lines.append(
        f"> **Case ID**: `{meta.get('case_id', 'standalone_case')}` | **Status**: `{status}` | "
        f"**Sources**: {', '.join(f'`{s}`' for s in source_files)}"
    )
    lines.append("")

    # 0. Task-specific answers (if any)
    task_answers = notes.get("task_specific_answers") or []
    if task_answers:
        lines.extend(["## 0. Task-Specific Questions & Grounded Answers", ""])
        for qa in task_answers:
            rstat = qa.get("reporting_status", "reported")
            vmode = qa.get("verification_mode", "human_review_required")
            lines.append(f"### {qa.get('question_id', 'Q')}: {qa.get('question', '')}")
            lines.append(f"- **Status**: `{rstat}` | **Verification**: `{vmode}`")
            if rstat == "reported":
                lines.append(f"- **Answer**: {qa.get('answer', '')}")
            else:
                lines.append(f"- **Answer**: `{rstat}` — {qa.get('reason_if_unreported', '')}")
            if qa.get("anchors"):
                lines.append("- **Provenance Anchors**:")
                for anc in qa["anchors"]:
                    lines.append(f"  - {format_anchor_inline(anc)}")
            lines.append("")

    # 1. Standardized Comparable Paper Card
    lines.extend(
        [
            "## 1. Standardized Comparable Paper Card",
            "",
            "| Field | Status | Verification | Value & Provenance |",
            "| --- | --- | --- | --- |",
        ]
    )
    unreported_card_rows: List[Tuple[str, str, str]] = []
    for fkey, fobj in pc.items():
        if not isinstance(fobj, dict):
            continue
        label = fobj.get("label") or fkey
        rstat = fobj.get("reporting_status", "reported")
        vmode = fobj.get("verification_mode", "human_review_required")
        if rstat == "reported":
            val_txt = str(fobj.get("value") or "").strip()
            anc_txt = "; ".join(format_anchor_inline(a, include_quote=False) for a in (fobj.get("anchors") or []))
            cell = f"{val_txt} {anc_txt}".strip()
        else:
            reason = str(fobj.get("reason_if_unreported") or "").strip()
            cell = f"*{rstat}*: {reason}" if reason else f"*{rstat}*"
            unreported_card_rows.append((label, rstat, reason))
        lines.append(f"| **{_escape_md_cell(label)}** | `{rstat}` | `{vmode}` | {_escape_md_cell(cell)} |")

    lines.append("")

    # Detailed verbatim quotes for Paper Card key claims
    key_quote_fields = [
        "key_quantitative_findings",
        "enabling_premises_and_conditions",
        "main_conclusions",
        "author_stated_limitations",
    ]
    lines.append("### Paper Card Key Evidence Quotes")
    lines.append("")
    for kf in key_quote_fields:
        fobj = pc.get(kf)
        if isinstance(fobj, dict) and fobj.get("anchors"):
            lines.append(f"- **{fobj.get('label', kf)}**:")
            for anc in fobj["anchors"]:
                lines.append(f"  - {format_anchor_inline(anc)}")
    lines.append("")

    # 2. Native Section-Aligned Digest ("对得上")
    lines.extend(["## 2. Native Section-Aligned Digest", ""])
    for ns in notes.get("section_summaries") or []:
        lvl = int(ns.get("level", 1))
        hashes = "#" * min(6, max(3, lvl + 2))
        heading_display = ns.get("raw_heading") or (
            f"{ns.get('native_number', '')} {ns.get('native_title', '')}".strip()
        )
        lines.append(f"{hashes} {heading_display}")
        ps, pe = ns.get("page_start"), ns.get("page_end")
        pages_disp = f"{ps}-{pe}" if ps is not None else "unpaginated"
        lines.append(
            f"*Section ID*: `{ns.get('section_id')}` | *Role*: `{ns.get('section_role')}` | "
            f"*Pages*: {pages_disp} | "
            f"*Paragraphs*: `{ns.get('paragraph_id_range')}` | "
            f"*Verification*: `{ns.get('verification_mode')}`"
        )
        lines.append("")
        lines.append(f"- **Purpose**: {ns.get('purpose', '')}")
        lines.append(f"- **Core Argument & Methods**: {ns.get('core_argument_and_methods', '')}")
        lines.append(f"- **Key Evidence & Results**: {ns.get('key_evidence_and_results', '')}")
        lines.append(f"- **Logical Transition (From Previous)**: {ns.get('transition_from_previous', '')}")
        lines.append(f"- **Logical Transition (To Next)**: {ns.get('transition_to_next', '')}")
        lines.append(f"- **Conditions & Caveats**: {ns.get('conditions_and_caveats', '')}")
        if ns.get("anchors"):
            lines.append("- **Provenance Anchors**:")
            for anc in ns["anchors"]:
                lines.append(f"  - {format_anchor_inline(anc)}")
        lines.append("")

    # 3. Validity Conditions & Boundary Ledger ("留得住")
    lines.extend(
        [
            "## 3. Validity Conditions & Boundary Ledger",
            "",
            "| ID | Claim / Finding | Condition Type | Enabling Conditions | Failure / Exclusion Regime | Status & Mode | Anchors |",
            "| --- | --- | --- | --- | --- | --- | --- |",
        ]
    )
    for cb in notes.get("condition_boundaries") or []:
        anc_str = "; ".join(format_anchor_inline(a, include_quote=False) for a in (cb.get("anchors") or []))
        enabling = cb.get("enabling_conditions", "")
        if cb.get("reporting_status") != "reported":
            enabling = f"*{cb.get('reporting_status')}*: {cb.get('reason_if_unreported', '')}"
        lines.append(
            f"| `{cb.get('boundary_id', '')}` | {_escape_md_cell(cb.get('finding_statement', ''))} | "
            f"`{cb.get('condition_type', '')}` | {_escape_md_cell(enabling)} | "
            f"{_escape_md_cell(cb.get('failure_or_exclusion_regime', ''))} | "
            f"`{cb.get('reporting_status', 'reported')}` / `{cb.get('verification_mode', '')}` | {anc_str} |"
        )
    lines.append("")

    # 4. Atomic Searchable Knowledge Items ("用得上")
    lines.extend(["## 4. Atomic Searchable Knowledge Items", ""])
    for ki in notes.get("knowledge_items") or []:
        aliases = ", ".join(f"`{a}`" for a in (ki.get("aliases") or [])) or "None"
        k_tags = " ".join(f"`#{t}`" for t in (ki.get("tags") or []))
        lines.append(f"### `{ki.get('item_id', '')}` — {ki.get('canonical_term', '')} (`{ki.get('item_type', '')}`)")
        lines.append(
            f"- **Aliases / Acronyms**: {aliases} | **Verification**: `{ki.get('verification_mode', '')}`"
            + (f" | **Tags**: {k_tags}" if k_tags else "")
        )
        lines.append(f"- **Summary**: {ki.get('summary', '')}")
        if ki.get("quantitative_values"):
            lines.append(f"- **Quantitative Values**: {ki['quantitative_values']}")
        lines.append(f"- **Conditions of Validity**: {ki.get('conditions_of_validity', '')}")
        if ki.get("related_items"):
            lines.append(f"- **Related Items**: {', '.join(f'`{r}`' for r in ki['related_items'])}")
        if ki.get("anchors"):
            lines.append("- **Provenance Anchors**:")
            for anc in ki["anchors"]:
                lines.append(f"  - {format_anchor_inline(anc)}")
        lines.append("")

    # 5. Unreported Elements, Conflicts & Uncertainty
    lines.extend(["## 5. Unreported Elements, Material Conflicts & Uncertainty", ""])
    uncertainties = notes.get("uncertainty_and_conflicts") or []
    if unreported_card_rows:
        lines.append("### Paper Card Unreported / Cannot-Determine Fields")
        lines.append("")
        for label, rstat, reason in unreported_card_rows:
            lines.append(f"- **{label}** (`{rstat}`): {reason}")
        lines.append("")

    if uncertainties:
        lines.append("### Extraction Limits, Conflicts & Open Uncertainties")
        lines.append("")
        for u in uncertainties:
            lines.append(
                f"- **`{u.get('issue_id', 'unc')}` [{u.get('category', 'uncertainty')}]**: {u.get('description', '')}"
            )
            if u.get("searched_scope"):
                lines.append(f"  - *Searched scope*: {u['searched_scope']}")
            if u.get("impact"):
                lines.append(f"  - *Impact*: {u['impact']}")
            if u.get("human_action_needed"):
                lines.append(f"  - *Human action needed*: {u['human_action_needed']}")
        lines.append("")
    elif not unreported_card_rows:
        lines.append("No unresolved extraction limits or source conflicts recorded.")
        lines.append("")

    # 6. Machine-Checkable vs Human-Review Verification Checklist
    lines.extend(["## 6. Verification Audit & Machine-vs-Human Review Checklist", ""])
    if vm:
        lines.extend(
            [
                "| Audit Metric | Measured Value |",
                "| --- | --- |",
                f"| Native Section Coverage | {vm.get('covered_native_sections', 0)} / {vm.get('required_native_sections', 0)} ({vm.get('section_coverage_ratio', 0)*100:.1f}%) |",
                f"| Native Order Preserved | `{vm.get('sections_in_native_order', False)}` |",
                f"| Anchor Grounding Pass Rate | {vm.get('valid_anchors', 0)} / {vm.get('total_anchors', 0)} ({vm.get('anchor_pass_rate', 0)*100:.1f}%) |",
                f"| Verbatim Quote Pass Rate | {vm.get('quote_grounded_anchors', 0)} / {vm.get('total_anchors', 0)} ({vm.get('quote_pass_rate', 0)*100:.1f}%) |",
                f"| Numeric Grounding Pass Rate | {vm.get('numeric_claims_grounded', 0)} / {vm.get('numeric_claims_checked', 0)} ({vm.get('numeric_pass_rate', 1)*100:.1f}%) |",
                f"| Duplicate Acronym/Synonym Splits | {vm.get('duplicate_splits_found', 0)} |",
                f"| Potential Contradictions Flagged | {vm.get('potential_contradictions_found', 0)} |",
                f"| Audit Errors / Warnings | {vm.get('errors_count', 0)} / {vm.get('warnings_count', 0)} |",
                "",
            ]
        )

    # Collect human_review_required vs machine_checkable checklist items
    machine_items: List[str] = []
    human_items: List[str] = []
    for fkey, fobj in pc.items():
        if not isinstance(fobj, dict):
            continue
        desc = f"Paper Card — {fobj.get('label', fkey)} (`{fobj.get('reporting_status')}`)"
        if fobj.get("verification_mode") == "human_review_required":
            human_items.append(desc)
        else:
            machine_items.append(desc)
    for cb in notes.get("condition_boundaries") or []:
        desc = f"Condition Boundary `{cb.get('boundary_id')}` — {cb.get('claim_ref', '')}"
        if cb.get("verification_mode") == "human_review_required":
            human_items.append(desc)
        else:
            machine_items.append(desc)
    for ki in notes.get("knowledge_items") or []:
        desc = f"Knowledge Item `{ki.get('item_id')}` — {ki.get('canonical_term', '')}"
        if ki.get("verification_mode") == "human_review_required":
            human_items.append(desc)
        else:
            machine_items.append(desc)

    lines.append("### Machine-Checkable Items (Verified Against Indexed Source)")
    lines.append("")
    for item in machine_items[:40]:
        lines.append(f"- [x] {item}")
    lines.append("")
    lines.append("### Human-Review-Required Items (Domain Judgment / Visual Verification)")
    lines.append("")
    for item in human_items[:40]:
        lines.append(f"- [ ] {item}")
    lines.append("")

    return "\n".join(lines)


def write_knowledge_jsonl(
    path: Path,
    notes: Dict[str, Any],
    paper_index: Dict[str, Any],
) -> int:
    """Export atomic knowledge items as JSON Lines for search/RAG/cross-paper aggregation."""
    meta = notes.get("metadata", {})
    pc = notes.get("paper_card", {})
    title = _get_card_scalar(pc, "title", "")
    year = _get_card_scalar(pc, "year", "")
    source_files = [d["filename"] for d in paper_index.get("documents", [])]

    rows: List[str] = []
    for ki in notes.get("knowledge_items") or []:
        rec = {
            "case_id": meta.get("case_id", "standalone_case"),
            "paper_title": title,
            "paper_year": year,
            "source_files": source_files,
            **ki,
        }
        rows.append(json.dumps(rec, ensure_ascii=False))
    write_text_utf8(path, "\n".join(rows) + ("\n" if rows else ""))
    return len(rows)


def write_paper_card_csv(
    path: Path,
    notes: Dict[str, Any],
    paper_index: Dict[str, Any],
    status: str,
) -> None:
    """Export a single-row comparable CSV table of all Paper Card fields."""
    meta = notes.get("metadata", {})
    pc = notes.get("paper_card", {})
    source_files = "; ".join(d["filename"] for d in paper_index.get("documents", []))

    headers: List[str] = ["case_id", "source_files", "status"]
    row: List[str] = [str(meta.get("case_id", "standalone_case")), source_files, status]

    for fkey, fobj in pc.items():
        if not isinstance(fobj, dict):
            continue
        headers.extend([fkey, f"{fkey}__status", f"{fkey}__anchors"])
        rstat = str(fobj.get("reporting_status", "reported"))
        if rstat == "reported":
            val = str(fobj.get("value") or "").strip()
        else:
            reason = str(fobj.get("reason_if_unreported") or "").strip()
            val = f"{rstat}: {reason}" if reason else rstat
        anc_compact = "; ".join(
            f"{a.get('section_id', '')}|"
            + (f"p.{a['page']}" if a.get("page") is not None else "unpaginated")
            + f"|{a.get('paragraph_id', '')}"
            for a in (fobj.get("anchors") or [])
        )
        row.extend([val, rstat, anc_compact])

    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(headers)
    writer.writerow(row)
    write_text_utf8(path, buf.getvalue())


def _collect_all_anchors_flat(notes: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Collect a deduplicated flat list of provenance anchors across all note views."""
    flat: List[Dict[str, Any]] = []
    seen = set()

    def _add(owner: str, anchors: Any) -> None:
        if not isinstance(anchors, list):
            return
        for a in anchors:
            if not isinstance(a, dict):
                continue
            key = (owner, a.get("paragraph_id"), a.get("page"), a.get("evidence_quote"))
            if key not in seen:
                seen.add(key)
                flat.append({"owner": owner, **a})

    for fkey, fobj in (notes.get("paper_card") or {}).items():
        if isinstance(fobj, dict):
            _add(f"paper_card.{fkey}", fobj.get("anchors"))
    for s in notes.get("section_summaries") or []:
        _add(f"section.{s.get('section_id')}", s.get("anchors"))
    for cb in notes.get("condition_boundaries") or []:
        _add(f"condition_boundary.{cb.get('boundary_id')}", cb.get("anchors"))
    for ki in notes.get("knowledge_items") or []:
        _add(f"knowledge_item.{ki.get('item_id')}", ki.get("anchors"))
    for qa in notes.get("task_specific_answers") or []:
        _add(f"task_answer.{qa.get('question_id')}", qa.get("anchors"))
    return flat


def _build_verification_ledger(
    verification_report: Dict[str, Any],
    contract_leaks: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """Build top-level 10-item verification ledger combining verify_notes checks and output_contract_integrity."""
    raw_checks = copy.deepcopy(verification_report.get("checks") or {})
    check_order = [
        "required_fields",
        "output_contract_integrity",
        "native_section_alignment",
        "page_range_validity",
        "anchor_and_quote_grounding",
        "numeric_grounding",
        "knowledge_dedup_and_consistency",
        "unreported_and_missing_info_discipline",
        "placeholder_leak_free",
        "extraction_limit_disclosure",
    ]
    checks: Dict[str, Dict[str, Any]] = {}
    for cname in check_order:
        if isinstance(raw_checks.get(cname), dict):
            checks[cname] = raw_checks[cname]
        else:
            checks[cname] = {"status": "pass", "errors": 0, "warnings": 0, "detail": "Passed"}

    leaked_fields = [lk["field"] for lk in contract_leaks]
    leak_count = len(contract_leaks)
    oci_entry: Dict[str, Any] = {
        "status": "fail" if leak_count > 0 else "pass",
        "errors": leak_count,
        "warnings": 0,
        "leaked_fields": leaked_fields,
        "detail": (
            "All required output_contract fields populated without placeholder leaks."
            if leak_count == 0
            else f"{leak_count} output_contract field(s) missing or holding placeholder values: {', '.join(leaked_fields)}."
        ),
    }
    checks["output_contract_integrity"] = oci_entry

    # Reflect missing required contract fields and contract placeholder leaks in related checks
    missing_req_leaks = [lk for lk in contract_leaks if lk.get("reason") in {"missing_required_field", "null_required_field", "missing_root"}]
    if missing_req_leaks:
        rf = checks["required_fields"]
        rf["status"] = "fail"
        rf["errors"] = int(rf.get("errors", 0)) + len(missing_req_leaks)
        rf["detail"] = f"{rf['errors']} required field error(s), including contract field(s): {', '.join(lk['field'] for lk in missing_req_leaks)}."

    ph_leaks = [lk for lk in contract_leaks if lk.get("reason") in {"unchanged_template_placeholder", "strict_placeholder_value"}]
    if ph_leaks:
        pl = checks["placeholder_leak_free"]
        pl["status"] = "fail"
        pl["errors"] = int(pl.get("errors", 0)) + len(ph_leaks)
        pl["detail"] = f"{pl['errors']} placeholder leak(s), including contract field(s): {', '.join(lk['field'] for lk in ph_leaks)}."

    passed_checks = sum(1 for c in checks.values() if c.get("status") == "pass")
    failed_checks = sum(1 for c in checks.values() if c.get("status") == "fail")
    overall_passed = (
        failed_checks == 0
        and leak_count == 0
        and bool(verification_report.get("passed", False))
    )

    return {
        "status": "pass" if overall_passed else "fail",
        "passed": overall_passed,
        "total_checks": len(checks),
        "passed_checks": passed_checks,
        "failed_checks": failed_checks,
        "checks": checks,
        "output_contract_integrity": dict(oci_entry),
    }


def export_all(
    notes_path: Path,
    index_path: Path,
    output_dir: Path,
    verification_path: Optional[Path] = None,
    manifest_path: Optional[Path] = None,
    contract_answers_path: Optional[Path] = None,
    strict: bool = False,
    allow_partial: bool = False,
) -> Dict[str, Any]:
    """Export all reusable artifacts and update Harbor-compliant result.json with strict anti-leak gates."""
    ensure_dir(output_dir)
    notes = read_json(notes_path)
    paper_index = read_json(index_path)
    manifest = read_json(manifest_path) if (manifest_path and manifest_path.exists()) else {}

    case_data = manifest.get("case_data") if isinstance(manifest, dict) else {}
    if not isinstance(case_data, dict):
        case_data = {}

    contract_answers: Dict[str, Any] = {}
    if contract_answers_path is not None:
        loaded_ca = read_json(contract_answers_path)
        if not isinstance(loaded_ca, dict):
            raise ValueError(f"--contract-answers must be a JSON object: {contract_answers_path}")
        contract_answers = loaded_ca

    # Auto-rerun verification if missing, malformed, lacking structured checks, or stale relative to notes/index
    resolved_ver_path = verification_path
    if resolved_ver_path is None:
        sibling_ver = notes_path.parent / "verification_report.json"
        if sibling_ver.exists():
            resolved_ver_path = sibling_ver

    verification: Optional[Dict[str, Any]] = None
    verification_auto_rerun = False
    verification_rerun_reason = ""
    if resolved_ver_path is None or not resolved_ver_path.exists():
        verification_auto_rerun = True
        verification_rerun_reason = "verification_report.json missing"
    else:
        try:
            v_mtime = resolved_ver_path.stat().st_mtime
            n_mtime = notes_path.stat().st_mtime
            i_mtime = index_path.stat().st_mtime
            if v_mtime < n_mtime or v_mtime < i_mtime:
                verification_auto_rerun = True
                verification_rerun_reason = "verification_report.json older than notes_draft.json or paper_index.json"
            else:
                loaded_ver = read_json(resolved_ver_path)
                if isinstance(loaded_ver, dict) and isinstance(loaded_ver.get("checks"), dict):
                    verification = loaded_ver
                else:
                    verification_auto_rerun = True
                    verification_rerun_reason = "verification_report.json missing structured checks ledger"
        except Exception as exc:
            verification_auto_rerun = True
            verification_rerun_reason = f"failed to read verification_report.json ({exc})"

    if verification_auto_rerun or verification is None:
        verification = verify_notes(paper_index, notes)
        if resolved_ver_path is not None and resolved_ver_path.parent.exists():
            write_json(resolved_ver_path, verification)
            md_ver_path = resolved_ver_path.with_suffix(".md")
            write_text_utf8(md_ver_path, render_verification_markdown(verification))

    parse_status, case_status, status, partial_limits = compute_decoupled_states(paper_index, verification, manifest)
    if verification_auto_rerun and verification_rerun_reason:
        partial_limits_note = f"Verification auto-rerun triggered during export ({verification_rerun_reason})."
    else:
        partial_limits_note = ""

    cleaned_notes = _clean_notes_for_export(notes)
    cleaned_notes["verification_summary"] = dict(verification.get("summary_metrics", {}))

    # Build or load compact traceable document_structure
    doc_structure = paper_index.get("document_structure")
    if not isinstance(doc_structure, dict):
        doc_structure = build_document_structure(
            paper_index.get("documents", []),
            paper_index.get("sections", []),
            paper_index.get("paragraphs", []),
            paper_index.get("figures_and_tables", []),
        )

    # Paths for the 5 exported artifacts
    md_path = output_dir / "structured_notes.md"
    json_path = output_dir / "structured_notes.json"
    jsonl_path = output_dir / "knowledge_items.jsonl"
    csv_path = output_dir / "paper_card_row.csv"
    result_path = output_dir / "result.json"

    existing_result: Optional[Dict[str, Any]] = None
    if result_path.exists():
        try:
            loaded_prev = read_json(result_path)
            if isinstance(loaded_prev, dict):
                existing_result = loaded_prev
        except Exception:
            existing_result = None

    contract_spec = extract_contract_spec(case_data)
    contract_fields = contract_spec["field_names"]
    field_specs = contract_spec["field_specs"]
    literal_tokens = contract_spec["literal_tokens"]

    # Build structured missing_information ([{field, reason_code, detail}]) and uncertainty list
    missing_information: List[Dict[str, str]] = []
    combined_uncertainty: List[Dict[str, Any]] = []
    for u in cleaned_notes.get("uncertainty_and_conflicts") or []:
        combined_uncertainty.append(u)

    if manifest.get("case_parse_error"):
        missing_information.append(
            {
                "field": "case.json",
                "reason_code": "parse_failed",
                "detail": str(manifest["case_parse_error"]),
            }
        )

    for d in paper_index.get("documents", []):
        ext_st = d.get("extraction_status", "ok")
        if ext_st != "ok":
            missing_information.append(
                {
                    "field": d.get("filename", d.get("doc_id", "source")),
                    "reason_code": str(ext_st),
                    "detail": f"Document '{d.get('filename')}' had extraction_status={ext_st}.",
                }
            )

    for fkey, fobj in (cleaned_notes.get("paper_card") or {}).items():
        if isinstance(fobj, dict) and fobj.get("reporting_status") in {"not_reported", "cannot_determine"}:
            reason_txt = str(fobj.get("reason_if_unreported") or "").strip() or (
                f"Field '{fkey}' is {fobj['reporting_status']} in source."
            )
            combined_uncertainty.append(
                {
                    "category": fobj["reporting_status"],
                    "field": f"paper_card.{fkey}",
                    "description": reason_txt,
                }
            )
            missing_information.append(
                {
                    "field": f"paper_card.{fkey}",
                    "reason_code": str(fobj["reporting_status"]),
                    "detail": reason_txt,
                }
            )

    for qa in cleaned_notes.get("task_specific_answers") or []:
        if isinstance(qa, dict) and qa.get("reporting_status") in {"not_reported", "cannot_determine"}:
            qid = qa.get("question_id", "q")
            reason_txt = str(qa.get("reason_if_unreported") or "").strip() or (
                f"Task question '{qid}' is {qa['reporting_status']} in source."
            )
            missing_information.append(
                {
                    "field": f"task_specific_answers.{qid}",
                    "reason_code": str(qa["reporting_status"]),
                    "detail": reason_txt,
                }
            )

    for lim in partial_limits:
        combined_uncertainty.append({"category": "partial_limit", "description": lim})

    sources_list = [
        {
            "doc_id": d["doc_id"],
            "filename": d["filename"],
            "path": d["path"],
            "sha256": d["sha256"],
            "backend": d["backend"],
            "is_paginated": bool(d.get("is_paginated", True)),
            "page_count": d.get("page_count"),
            "extraction_status": d["extraction_status"],
        }
        for d in paper_index.get("documents", [])
    ]

    artifacts_list = [
        {"name": "structured_notes.md", "path": str(md_path), "format": "markdown"},
        {"name": "structured_notes.json", "path": str(json_path), "format": "json"},
        {"name": "knowledge_items.jsonl", "path": str(jsonl_path), "format": "jsonl"},
        {"name": "paper_card_row.csv", "path": str(csv_path), "format": "csv"},
    ]

    flat_anchors = _collect_all_anchors_flat(cleaned_notes)
    pc = cleaned_notes.get("paper_card", {})
    concise_summary = " | ".join(
        p
        for p in [
            _get_card_scalar(pc, "title", ""),
            _get_card_scalar(pc, "main_conclusions", ""),
        ]
        if p and p not in {"not_reported", "cannot_determine"}
    )

    ki_count = len(cleaned_notes.get("knowledge_items") or [])
    vm_export = dict(verification.get("summary_metrics", {}))
    vm_export["passed"] = bool(verification.get("passed", False))

    base_updates: Dict[str, Any] = {
        "case_id": manifest.get("case_id") or cleaned_notes.get("metadata", {}).get("case_id") or "standalone_case",
        "parse_status": parse_status,
        "case_status": case_status,
        "status": status,
        "partial_limits": list(partial_limits),
        "sources": sources_list,
        "document_structure": doc_structure,
        "uncertainty": combined_uncertainty,
        "missing_information": missing_information,
        "artifacts": artifacts_list,
        "structured_notes_summary": {
            "title": _get_card_scalar(pc, "title", ""),
            "section_summaries_count": len(cleaned_notes.get("section_summaries") or []),
            "condition_boundaries_count": len(cleaned_notes.get("condition_boundaries") or []),
            "knowledge_items_count": ki_count,
            "task_specific_answers_count": len(cleaned_notes.get("task_specific_answers") or []),
            "total_provenance_anchors": len(flat_anchors),
        },
        "verification_summary": vm_export,
        "structured_notes_path": str(md_path),
        "structured_notes_json_path": str(json_path),
        "knowledge_items_jsonl_path": str(jsonl_path),
        "paper_card_csv_path": str(csv_path),
    }

    # Safe, type-checked auto-mappings for declared contract fields:
    # - NEVER fabricates boilerplate summary when concise_summary is empty
    # - NEVER overwrites explicit --contract-answers or literal constant tokens
    # - NEVER breaks declared JSON Schema / template type
    auto_mappings: Dict[str, Any] = {
        "structured_notes": cleaned_notes,
        "paper_card": pc,
        "section_summaries": cleaned_notes.get("section_summaries") or [],
        "condition_boundaries": cleaned_notes.get("condition_boundaries") or [],
        "knowledge_items": cleaned_notes.get("knowledge_items") or [],
        "answers": cleaned_notes.get("task_specific_answers") or [],
        "task_answers": cleaned_notes.get("task_specific_answers") or [],
        "evidence": flat_anchors,
        "evidence_anchors": flat_anchors,
        "anchors": flat_anchors,
        "notes_markdown_path": str(md_path),
        "markdown_path": str(md_path),
        "notes_path": str(md_path),
    }
    if concise_summary:
        auto_mappings["summary"] = concise_summary

    contract_field_set = set(contract_fields)
    for cname, cval in auto_mappings.items():
        if cname not in contract_field_set:
            continue
        if cname in contract_answers:
            continue
        if cname in literal_tokens:
            continue
        declared_type = field_specs.get(cname, {}).get("type")
        if not value_matches_declared_type(cval, declared_type):
            continue
        base_updates[cname] = cval

    # First merge to evaluate output_contract integrity + placeholder leaks
    provisional_ledger = _build_verification_ledger(verification, contract_leaks=[])
    base_updates["verification"] = provisional_ledger

    final_result = merge_contract_result(
        case_data=case_data,
        existing_result=existing_result,
        updates=base_updates,
        contract_answers=contract_answers,
        inherit_existing=False,
    )

    contract_leaks = find_contract_placeholder_leaks(final_result, case_data)
    verification_ledger = _build_verification_ledger(verification, contract_leaks=contract_leaks)
    final_result["verification"] = verification_ledger

    # Anti-contradiction enforcement when contract leaks or verification failure exist
    if contract_leaks or verification_ledger["status"] != "pass":
        if contract_leaks:
            leaked_fields = [lk["field"] for lk in contract_leaks]
            leak_msg = (
                f"Output contract integrity failed with {len(contract_leaks)} unfilled/placeholder field(s): "
                f"{', '.join(leaked_fields)}."
            )
            partial_limits.append(leak_msg)
            combined_uncertainty.append(
                {
                    "category": "output_contract_placeholder_leak",
                    "description": leak_msg,
                    "leaked_fields": leaked_fields,
                }
            )
            for lk in contract_leaks:
                missing_information.append(
                    {
                        "field": lk["field"],
                        "reason_code": lk["reason"],
                        "detail": f"Required/contract field '{lk['field']}' failed integrity check ({lk['reason']}).",
                    }
                )

        if case_status == "completed":
            case_status = "partial"
        if status == "completed":
            status = "partial"

        vm_export["passed"] = False
        vm_export["contract_leak_count"] = len(contract_leaks)

        final_result["case_status"] = case_status
        final_result["status"] = status
        final_result["partial_limits"] = partial_limits
        final_result["uncertainty"] = combined_uncertainty
        final_result["missing_information"] = missing_information
        final_result["verification_summary"] = vm_export
        final_result["verification"] = verification_ledger
        for bool_alias in ("passed", "audit_passed", "verification_passed", "checks_passed"):
            if bool_alias in final_result and isinstance(final_result[bool_alias], bool):
                final_result[bool_alias] = False
    else:
        vm_export["passed"] = True
        vm_export["contract_leak_count"] = 0
        final_result["verification_summary"] = vm_export

    # Append finalized export change_record
    action_parts = [
        f"Exported structured notes (parse_status={parse_status}, case_status={case_status}, status={status}, "
        f"sections={len(cleaned_notes.get('section_summaries') or [])}, knowledge_items={ki_count}, "
        f"verification={verification_ledger['status']}, contract_leaks={len(contract_leaks)})."
    ]
    if partial_limits_note:
        action_parts.append(partial_limits_note)
    change_records = list(final_result.get("change_records") or [])
    change_records.append(
        {
            "timestamp": utc_now_iso(),
            "stage": "export",
            "action": " ".join(action_parts),
            "artifacts": [str(md_path), str(json_path), str(jsonl_path), str(csv_path), str(result_path)],
        }
    )
    final_result["change_records"] = change_records

    # Write all 5 deliverables using finalized honest status & verification metrics
    cleaned_notes["verification_summary"] = dict(vm_export)
    md_text = render_structured_markdown(cleaned_notes, paper_index, verification, status)
    write_text_utf8(md_path, md_text)
    write_json(json_path, cleaned_notes)
    ki_exported = write_knowledge_jsonl(jsonl_path, cleaned_notes, paper_index)
    write_paper_card_csv(csv_path, cleaned_notes, paper_index, status)
    write_json(result_path, final_result)

    gate_failed = bool(
        strict
        and not allow_partial
        and (verification_ledger["status"] != "pass" or bool(contract_leaks))
    )

    return {
        "parse_status": parse_status,
        "case_status": case_status,
        "status": status,
        "verification_status": verification_ledger["status"],
        "verification_auto_rerun": verification_auto_rerun,
        "contract_leaks": contract_leaks,
        "gate_failed": gate_failed,
        "partial_limits": partial_limits,
        "result_json": str(result_path),
        "structured_notes_md": str(md_path),
        "structured_notes_json": str(json_path),
        "knowledge_items_jsonl": str(jsonl_path),
        "paper_card_row_csv": str(csv_path),
        "knowledge_items_exported": ki_exported,
        "preserved_contract_fields": contract_fields,
    }


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Stage 5: Multi-format export and Harbor result.json packing.")
    parser.add_argument("--notes", type=Path, required=True, help="Path to verified notes_draft.json.")
    parser.add_argument("--index", type=Path, required=True, help="Path to paper_index.json.")
    parser.add_argument("--verification", type=Path, default=None, help="Path to verification_report.json.")
    parser.add_argument("--manifest", type=Path, default=None, help="Path to bootstrap_manifest.json.")
    parser.add_argument("--contract-answers", type=Path, default=None, help="Optional JSON file supplying custom output_contract answers.")
    parser.add_argument("--output-dir", type=Path, default=Path("/app/output"), help="Output directory.")
    parser.add_argument("--strict", action="store_true", help="Exit with code 1 if verification fails or output_contract leaks exist (unless --allow-partial is set).")
    parser.add_argument("--allow-partial", action="store_true", help="Permit honest partial export with exit code 0 even when --strict is set.")
    args = parser.parse_args(argv)

    summary = export_all(
        notes_path=args.notes,
        index_path=args.index,
        output_dir=args.output_dir,
        verification_path=args.verification,
        manifest_path=args.manifest,
        contract_answers_path=args.contract_answers,
        strict=args.strict,
        allow_partial=args.allow_partial,
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 1 if summary.get("gate_failed") else 0


if __name__ == "__main__":
    raise SystemExit(main())
