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
    compact_result_payload,
    discover_requested_output_files,
    ensure_dir,
    extract_contract_defaults,
    find_contract_placeholder_leaks,
    merge_contract_result,
    read_json,
    utc_now_iso,
    write_json,
    write_text_utf8,
)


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
    elif anc.get("location_type"):
        parts.append(str(anc["location_type"]))
    else:
        parts.append("page=null")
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


def compute_honest_status(
    paper_index: Dict[str, Any],
    verification: Optional[Dict[str, Any]],
) -> Tuple[str, List[str]]:
    """Determine honest Harbor run status ('completed' | 'partial' | 'cannot_determine' | 'failed')."""
    limits: List[str] = []
    docs = paper_index.get("documents", [])
    diag = paper_index.get("diagnostics", {})

    if not docs:
        return "failed", ["No source documents were indexed."]

    statuses = [d.get("extraction_status", "unknown") for d in docs]
    if all(s in {"encrypted_locked", "extraction_failed", "empty"} for s in statuses):
        for d in docs:
            limits.append(f"Document '{d['filename']}' extraction_status={d['extraction_status']}.")
        return "failed", limits

    if all(s == "scanned_no_ocr" for s in statuses):
        limits.append("All source documents are scanned/image-only PDFs without an extractable text layer or OCR output.")
        return "cannot_determine", limits

    has_partial = False
    if any(s in {"scanned_no_ocr", "partial_quality_issues", "encrypted_locked", "empty", "extraction_failed"} for s in statuses):
        has_partial = True
        for d in docs:
            if d.get("extraction_status") != "ok":
                limits.append(f"Document '{d['filename']}' had extraction_status={d['extraction_status']}.")

    if diag.get("scanned_pages"):
        has_partial = True
        limits.append(f"{len(diag['scanned_pages'])} page(s) were scanned/image-only without text layer.")
    if diag.get("garbled_pages"):
        has_partial = True
        limits.append(f"{len(diag['garbled_pages'])} page(s) had garbled glyph encoding.")

    if verification is not None:
        err_cnt = int(verification.get("summary_metrics", {}).get("errors_count", 0))
        if err_cnt > 0:
            has_partial = True
            limits.append(f"Verification audit reported {err_cnt} unresolved error(s); see verification_report.md.")

    if has_partial:
        return "partial", limits
    return "completed", limits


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
        pdisp = (
            f"{ns.get('page_start')}-{ns.get('page_end') if ns.get('page_end') is not None else ns.get('page_start')}"
            if ns.get("page_start") is not None
            else f"non-PDF ({ns.get('location_type') or 'page=null'})"
        )
        lines.append(
            f"*Section ID*: `{ns.get('section_id')}` | *Role*: `{ns.get('section_role')}` | "
            f"*Pages*: {pdisp} | "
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
            f"{a.get('section_id', '')}|{'p.' + str(a['page']) if a.get('page') is not None else (a.get('location_type') or 'page=null')}|{a.get('paragraph_id', '')}"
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


def _render_four_pillar_audit_md(
    case_id: str,
    status: str,
    verification: Optional[Dict[str, Any]],
    leaks: List[str],
    result_bytes: int,
    compacted: bool,
    mirrored: List[str],
) -> str:
    vm = (verification or {}).get("summary_metrics", {})
    lines = [
        f"# Structured Notes Self-Audit Report — `{case_id}`",
        "",
        f"- **Honest Run Status**: `{status}`",
        f"- **Contract Placeholder Leaks**: `{len(leaks)}`",
        f"- **Compact `result.json` Size**: `{result_bytes} bytes` (`compacted={compacted}`)",
    ]
    if mirrored:
        lines.append(f"- **Auto-Mirrored Requested Files**: `{', '.join(mirrored)}`")
    lines.extend([
        "",
        "## Four-Pillar Verification Matrix (`对得上 / 留得住 / 找得回 / 用得上`)",
        "",
        "| Pillar | Deterministic Audit Metric | Value |",
        "| --- | --- | --- |",
        f"| **对得上** | Native Section Coverage & Order | {vm.get('covered_native_sections', 0)}/{vm.get('required_native_sections', 0)} ({vm.get('section_coverage_ratio', 0)*100:.1f}%), order=`{vm.get('sections_in_native_order', 'unverified')}` |",
        f"| **留得住** | Condition Boundaries & Unreported Discipline | boundaries={vm.get('condition_boundaries_count', 0)}, numeric_pass={vm.get('numeric_pass_rate', 1.0)*100:.1f}% |",
        f"| **找得回** | Anchor & Verbatim Quote Grounding | anchors={vm.get('valid_anchors', 0)}/{vm.get('total_anchors', 0)}, quotes={vm.get('quote_grounded_anchors', 0)}/{vm.get('total_anchors', 0)} |",
        f"| **用得上** | Atomic Knowledge Items & Deduplication | items={vm.get('knowledge_items_count', 0)}, dup_splits={vm.get('duplicate_splits_found', 0)}, machine/human={vm.get('machine_checkable_count', 0)}/{vm.get('human_review_required_count', 0)} |",
        f"| **可靠体验** | Errors / Warnings / Contract Leaks | errors={vm.get('errors_count', 'unverified')}, warnings={vm.get('warnings_count', 'unverified')}, leaks={len(leaks)} |",
    ])
    if leaks:
        lines.extend(["", "## Contract Placeholder Leaks (ERROR)", ""])
        for lk in leaks:
            lines.append(f"- {lk}")
    return "\n".join(lines) + "\n"


def export_all(
    notes_path: Path,
    index_path: Path,
    output_dir: Path,
    verification_path: Optional[Path] = None,
    manifest_path: Optional[Path] = None,
    contract_values_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Export all reusable artifacts and update compact Harbor-compliant result.json (non-blocking)."""
    ensure_dir(output_dir)
    notes = read_json(notes_path)
    paper_index = read_json(index_path)
    verification = read_json(verification_path) if (verification_path and verification_path.exists()) else None
    manifest = read_json(manifest_path) if (manifest_path and manifest_path.exists()) else {}
    explicit_contract_values = read_json(contract_values_path) if (contract_values_path and contract_values_path.exists()) else None

    case_data = manifest.get("case_data") if isinstance(manifest, dict) else {}
    if not isinstance(case_data, dict):
        case_data = {}
    task_text = str(manifest.get("task_text") or "") if isinstance(manifest, dict) else ""

    status, partial_limits = compute_honest_status(paper_index, verification)
    cleaned_notes = _clean_notes_for_export(notes)
    if verification is not None:
        cleaned_notes["verification_summary"] = verification.get("summary_metrics", {})

    # 1. structured_notes.md
    md_path = output_dir / "structured_notes.md"
    md_text = render_structured_markdown(cleaned_notes, paper_index, verification, status)
    write_text_utf8(md_path, md_text)

    # 2. structured_notes.json
    json_path = output_dir / "structured_notes.json"
    write_json(json_path, cleaned_notes)

    # 3. knowledge_items.jsonl
    jsonl_path = output_dir / "knowledge_items.jsonl"
    ki_count = write_knowledge_jsonl(jsonl_path, cleaned_notes, paper_index)

    # 4. paper_card_row.csv
    csv_path = output_dir / "paper_card_row.csv"
    write_paper_card_csv(csv_path, cleaned_notes, paper_index, status)

    # Auto-mirror any explicit deliverable filenames requested in case.json or task.md
    requested_files = discover_requested_output_files(case_data, task_text)
    standard_names = {
        "result.json", "structured_notes.md", "structured_notes.json",
        "knowledge_items.jsonl", "paper_card_row.csv", "audit_report.md",
    }
    mirrored_files: List[str] = []
    for rel in requested_files:
        if rel in standard_names:
            continue
        dst = output_dir / rel
        if dst.exists():
            continue
        ext = dst.suffix.lower()
        if ext in {".md", ".txt"}:
            write_text_utf8(dst, md_text)
            mirrored_files.append(rel)
        elif ext == ".json":
            write_json(dst, cleaned_notes)
            mirrored_files.append(rel)
        elif ext == ".jsonl":
            write_text_utf8(dst, jsonl_path.read_text(encoding="utf-8"))
            mirrored_files.append(rel)
        elif ext == ".csv":
            write_text_utf8(dst, csv_path.read_text(encoding="utf-8"))
            mirrored_files.append(rel)

    # 5. result.json (strictly preserving ALL original output_contract fields + zero placeholder leaks)
    result_path = output_dir / "result.json"
    existing_result = read_json(result_path) if result_path.exists() else None
    _, contract_fields = extract_contract_defaults(case_data)

    combined_uncertainty: List[Dict[str, Any]] = []
    for u in cleaned_notes.get("uncertainty_and_conflicts") or []:
        combined_uncertainty.append(u)
    for fkey, fobj in (cleaned_notes.get("paper_card") or {}).items():
        if isinstance(fobj, dict) and fobj.get("reporting_status") in {"not_reported", "cannot_determine"}:
            combined_uncertainty.append(
                {
                    "category": fobj["reporting_status"],
                    "field": f"paper_card.{fkey}",
                    "description": fobj.get("reason_if_unreported") or f"Field '{fkey}' is {fobj['reporting_status']} in source.",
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
            "has_pdf_pages": d.get("has_pdf_pages", d.get("location_type") == "pdf_page"),
            "location_type": d.get("location_type", "pdf_page" if d.get("page_count", 0) > 0 else "non_pdf"),
            "page_count": d["page_count"],
            "extraction_status": d["extraction_status"],
        }
        for d in paper_index.get("documents", [])
    ]

    audit_md_path = output_dir / "audit_report.md"
    artifacts_list = [
        {"name": "structured_notes.md", "path": str(md_path), "format": "markdown"},
        {"name": "structured_notes.json", "path": str(json_path), "format": "json"},
        {"name": "knowledge_items.jsonl", "path": str(jsonl_path), "format": "jsonl"},
        {"name": "paper_card_row.csv", "path": str(csv_path), "format": "csv"},
        {"name": "audit_report.md", "path": str(audit_md_path), "format": "markdown"},
    ]
    for mf in mirrored_files:
        artifacts_list.append({"name": mf, "path": str(output_dir / mf), "format": Path(mf).suffix.lstrip(".")})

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

    case_id = manifest.get("case_id") or cleaned_notes.get("metadata", {}).get("case_id") or "standalone_case"
    updates: Dict[str, Any] = {
        "case_id": case_id,
        "status": status,
        "partial_limits": partial_limits,
        "sources": sources_list,
        "uncertainty": combined_uncertainty,
        "artifacts": artifacts_list,
        "structured_notes_summary": {
            "title": _get_card_scalar(pc, "title", ""),
            "section_summaries_count": len(cleaned_notes.get("section_summaries") or []),
            "condition_boundaries_count": len(cleaned_notes.get("condition_boundaries") or []),
            "knowledge_items_count": ki_count,
            "task_specific_answers_count": len(cleaned_notes.get("task_specific_answers") or []),
            "total_provenance_anchors": len(flat_anchors),
        },
        "verification_summary": (verification or {}).get("summary_metrics", {}),
        "structured_notes_path": str(md_path),
        "structured_notes_json_path": str(json_path),
        "knowledge_items_jsonl_path": str(jsonl_path),
        "paper_card_csv_path": str(csv_path),
    }

    vm = (verification or {}).get("summary_metrics", {})
    verification_passed = (
        bool(verification.get("passed", int(vm.get("errors_count", 0)) == 0))
        if verification is not None
        else (status == "completed")
    )
    verdict_val = (
        "supported"
        if status == "completed"
        else ("uncertain" if status in {"partial", "cannot_determine"} else "unsupported")
    )
    section_count = len(cleaned_notes.get("section_summaries") or [])
    boundary_count = len(cleaned_notes.get("condition_boundaries") or [])
    anchor_count = len(flat_anchors)

    bounded_md = md_text[:10000] + ("\n\n[Truncated for compact result.json; see structured_notes.md]" if len(md_text) > 10000 else "")
    auto_alias_pool = {
        "summary": concise_summary or f"Structured notes generated for {case_id} (status={status}).",
        "overview": concise_summary or f"Structured notes generated for {case_id} (status={status}).",
        "digest": concise_summary or f"Structured notes generated for {case_id} (status={status}).",
        "paper_summary": concise_summary or f"Structured notes generated for {case_id} (status={status}).",
        "verdict": verdict_val,
        "structured_notes": cleaned_notes,
        "notes": cleaned_notes,
        "paper_card": pc,
        "card": pc,
        "note_card": pc,
        "sections": cleaned_notes.get("section_summaries") or [],
        "section_summaries": cleaned_notes.get("section_summaries") or [],
        "section_digest": cleaned_notes.get("section_summaries") or [],
        "outline": cleaned_notes.get("section_summaries") or [],
        "conditions": cleaned_notes.get("condition_boundaries") or [],
        "condition_boundaries": cleaned_notes.get("condition_boundaries") or [],
        "validity_conditions": cleaned_notes.get("condition_boundaries") or [],
        "premises": cleaned_notes.get("condition_boundaries") or [],
        "boundaries": cleaned_notes.get("condition_boundaries") or [],
        "knowledge_items": cleaned_notes.get("knowledge_items") or [],
        "knowledge": cleaned_notes.get("knowledge_items") or [],
        "concepts": cleaned_notes.get("knowledge_items") or [],
        "key_points": cleaned_notes.get("knowledge_items") or [],
        "answers": cleaned_notes.get("task_specific_answers") or [],
        "task_answers": cleaned_notes.get("task_specific_answers") or [],
        "task_specific_answers": cleaned_notes.get("task_specific_answers") or [],
        "qa": cleaned_notes.get("task_specific_answers") or [],
        "evidence": flat_anchors,
        "evidence_anchors": flat_anchors,
        "evidence_locations": flat_anchors,
        "locations": flat_anchors,
        "citations": flat_anchors,
        "anchors": flat_anchors,
        "provenance": flat_anchors,
        "uncertainty": combined_uncertainty,
        "uncertainties": combined_uncertainty,
        "unreported": combined_uncertainty,
        "unreported_items": combined_uncertainty,
        "gaps": combined_uncertainty,
        "missing_items": combined_uncertainty,
        "conflicts": combined_uncertainty,
        "limitations": combined_uncertainty,
        "deliverables": artifacts_list,
        "artifacts": artifacts_list,
        "output_files": artifacts_list,
        "sources": sources_list,
        "verification_summary": vm,
        "verification_passed": verification_passed,
        "audit_passed": verification_passed,
        "section_count": section_count,
        "sections_count": section_count,
        "num_sections": section_count,
        "total_sections": section_count,
        "knowledge_items_count": ki_count,
        "knowledge_count": ki_count,
        "num_knowledge_items": ki_count,
        "anchor_count": anchor_count,
        "anchors_count": anchor_count,
        "total_anchors": anchor_count,
        "condition_boundaries_count": boundary_count,
        "source_count": len(sources_list),
        "notes_markdown": bounded_md,
        "markdown": bounded_md,
        "notes_markdown_path": str(md_path),
        "markdown_path": str(md_path),
        "notes_path": str(md_path),
    }

    final_result = merge_contract_result(
        case_data=case_data,
        existing_result=existing_result,
        updates=updates,
        change_record={
            "timestamp": utc_now_iso(),
            "stage": "export",
            "action": (
                f"Exported structured notes (status={status}, sections={len(cleaned_notes.get('section_summaries') or [])}, "
                f"knowledge_items={ki_count}, verification_errors={vm.get('errors_count', 'unverified')})."
            ),
            "artifacts": [str(md_path), str(json_path), str(jsonl_path), str(csv_path), str(result_path)],
        },
        auto_alias_pool=auto_alias_pool,
        contract_values=explicit_contract_values if isinstance(explicit_contract_values, dict) else None,
    )
    final_result, was_compacted, res_bytes = compact_result_payload(
        final_result,
        max_bytes=58000,
        protected_keys=list(explicit_contract_values.keys()) if isinstance(explicit_contract_values, dict) else None,
    )
    leaks = find_contract_placeholder_leaks(case_data, final_result)
    write_text_utf8(
        audit_md_path,
        _render_four_pillar_audit_md(case_id, status, verification, leaks, res_bytes, was_compacted, mirrored_files),
    )
    write_json(result_path, final_result)

    return {
        "status": status,
        "partial_limits": partial_limits,
        "result_json": str(result_path),
        "result_json_bytes": res_bytes,
        "compacted": was_compacted,
        "contract_placeholder_leaks": leaks,
        "mirrored_files": mirrored_files,
        "audit_report_md": str(audit_md_path),
        "structured_notes_md": str(md_path),
        "structured_notes_json": str(json_path),
        "knowledge_items_jsonl": str(jsonl_path),
        "paper_card_row_csv": str(csv_path),
        "knowledge_items_exported": ki_count,
        "preserved_contract_fields": contract_fields,
    }


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Stage 5: Multi-format export and Harbor result.json packing.")
    parser.add_argument("--notes", type=Path, required=True, help="Path to verified notes_draft.json.")
    parser.add_argument("--index", type=Path, required=True, help="Path to paper_index.json.")
    parser.add_argument("--verification", type=Path, default=None, help="Path to verification_report.json.")
    parser.add_argument("--manifest", type=Path, default=None, help="Path to bootstrap_manifest.json.")
    parser.add_argument("--output-dir", type=Path, default=Path("/app/output"), help="Output directory.")
    parser.add_argument("--contract-values", type=Path, default=None, help="Optional JSON file overriding top-level output_contract fields.")
    args = parser.parse_args(argv)

    summary = export_all(
        notes_path=args.notes,
        index_path=args.index,
        output_dir=args.output_dir,
        verification_path=args.verification,
        manifest_path=args.manifest,
        contract_values_path=args.contract_values,
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
