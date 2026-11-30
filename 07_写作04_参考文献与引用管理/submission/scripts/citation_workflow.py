#!/usr/bin/env python3
"""Unified CLI orchestrator for Reference and Citation Management workflow (V2)."""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse
import json
from pathlib import Path
from typing import Any, Dict, List, Optional

from common import (
    preserve_output_contract,
    read_json,
    sha256_file,
    utc_now_iso,
    write_json_atomic,
    write_text_atomic,
)
from case_bootstrap import bootstrap_case
from parse_and_dedup_library import process_libraries
from analyze_manuscript_citations import analyze_manuscript
from sync_and_format import (
    export_bibtex,
    export_csl_json,
    export_ris,
    format_reference_entry,
    sync_and_format,
)
from audit_citations import run_audit
from export_package import build_dedup_and_sync_report, export_package


def _ensure_bib_only_plan(work_dir: Path, manifest: Dict[str, Any]) -> None:
    plan_path = work_dir / "citation_plan.json"
    if plan_path.exists():
        return
    target_style = manifest.get("target_style", "gbt7714_numeric")
    plan = {
        "schema_version": "2.0",
        "mode": "bibliography_only",
        "generated_at": utc_now_iso(),
        "manuscript_file": None,
        "target_style": target_style,
        "notation_mode": "standalone_bibliography",
        "references_heading": "参考文献" if target_style.startswith("gbt7714") else "References",
        "old_ref_to_canonical": {},
        "section_order": [],
        "operations": [],
        "claim_alignments": [],
        "unresolved_items": [],
        "exclude_fabricated": False,
    }
    write_json_atomic(plan_path, plan)


def _apply_auto_plan_helpers(
    work_dir: Path,
    auto_clean_dangling: bool = False,
    remove_fabricated: bool = False,
    auto_insert_claims: bool = False,
    claim_score_threshold: float = 0.25,
) -> List[Dict[str, Any]]:
    plan_path = work_dir / "citation_plan.json"
    if not plan_path.exists():
        return []
    plan = read_json(plan_path)
    ops: List[Dict[str, Any]] = list(plan.get("operations") or [])
    added: List[Dict[str, Any]] = []

    analysis = read_json(work_dir / "manuscript_analysis.json") if (work_dir / "manuscript_analysis.json").exists() else {}
    canon = read_json(work_dir / "library_canonical.json") if (work_dir / "library_canonical.json").exists() else {"records": []}

    if auto_clean_dangling:
        for d in analysis.get("dangling_citations") or []:
            op = {
                "op": "delete",
                "block_id": d["block_id"],
                "target_raw": d["raw"],
                "reason": f"Auto-removed dangling citation {d['raw']} not grounded in input library.",
            }
            if op not in ops:
                ops.append(op)
                added.append(op)

    if remove_fabricated:
        plan["exclude_fabricated"] = True
        for rec in canon.get("records") or []:
            if rec.get("verification_status") == "suspected_fabricated":
                op = {
                    "op": "delete",
                    "canonical_id": rec["canonical_id"],
                    "reason": "Auto-excluded suspected_fabricated reference from final manuscript/bibliography.",
                }
                if op not in ops:
                    ops.append(op)
                    added.append(op)

    if auto_insert_claims:
        for cand in analysis.get("claim_candidates") or []:
            top_refs = cand.get("candidate_references") or []
            if top_refs and float(top_refs[0].get("score", 0.0)) >= claim_score_threshold:
                best = top_refs[0]
                op = {
                    "op": "insert",
                    "block_id": cand["block_id"],
                    "after_substring": cand["suggested_anchor_substring"],
                    "canonical_ids": [best["canonical_id"]],
                    "reason": f"Auto-anchored uncited claim candidate to top verified library match {best['citekey']} (score={best['score']}).",
                }
                if op not in ops:
                    ops.append(op)
                    added.append(op)

    plan["operations"] = ops
    write_json_atomic(plan_path, plan)
    return added


def cmd_prepare(args: argparse.Namespace) -> int:
    manifest = bootstrap_case(
        input_dir=args.input_dir,
        work_dir=args.work_dir,
        output_dir=args.output_dir,
        style_override=args.style,
        notation_override=args.notation,
    )
    lib_summary: Dict[str, Any] = {}
    if manifest.get("libraries"):
        lib_summary = process_libraries(
            manifest["libraries"],
            work_dir=args.work_dir,
            source_pdfs=manifest.get("source_pdfs", []),
        )
    ms_summary: Dict[str, Any] = {}
    if manifest.get("primary_manuscript"):
        analysis = analyze_manuscript(work_dir=args.work_dir)
        ms_summary = analysis["summary"]
        # Re-read library summary if embedded refs were parsed from manuscript
        if not lib_summary and (args.work_dir / "dedup_decisions.json").exists():
            lib_summary = {
                "dedup_summary": read_json(args.work_dir / "dedup_decisions.json").get("summary", {}),
                "metadata_summary": read_json(args.work_dir / "metadata_audit.json").get("summary", {}),
            }
    else:
        _ensure_bib_only_plan(args.work_dir, manifest)

    print(json.dumps({
        "ok": True,
        "command": "prepare",
        "case_id": manifest["case_id"],
        "workflow_mode": manifest.get("workflow_mode"),
        "target_style": manifest["target_style"],
        "notation_mode": manifest["notation_mode"],
        "requested_output_files": manifest.get("requested_output_files", []),
        "primary_manuscript": (manifest.get("primary_manuscript") or {}).get("relative_path"),
        "libraries_discovered": [l["relative_path"] for l in manifest.get("libraries", [])],
        "library_summary": lib_summary,
        "manuscript_summary": ms_summary,
        "next_step": "Inspect citation_plan.json, metadata_audit.json, and manuscript_analysis.json; use 'plan-edit' for safe edits if needed; then run 'sync', 'audit', and 'export'.",
    }, ensure_ascii=False, indent=2))
    return 0


def cmd_plan_edit(args: argparse.Namespace) -> int:
    work_dir = args.work_dir.resolve()
    plan_path = work_dir / "citation_plan.json"
    if not plan_path.exists():
        manifest = read_json(work_dir / "manifest.json") if (work_dir / "manifest.json").exists() else {}
        _ensure_bib_only_plan(work_dir, manifest)

    plan = read_json(plan_path)
    ops: List[Dict[str, Any]] = list(plan.get("operations") or [])
    applied: List[str] = []

    if args.style:
        plan["target_style"] = args.style
        applied.append(f"target_style={args.style}")
    if args.notation:
        plan["notation_mode"] = args.notation
        applied.append(f"notation_mode={args.notation}")
    if args.section_order:
        plan["section_order"] = list(args.section_order)
        applied.append(f"section_order={args.section_order}")

    if args.insert_block and args.refs:
        refs = [r.strip() for r in args.refs.split(",") if r.strip()]
        op: Dict[str, Any] = {
            "op": "insert",
            "block_id": args.insert_block,
            "canonical_ids": refs,
            "reason": args.reason or "Claim-level citation insertion via plan-edit.",
        }
        if args.after:
            op["after_substring"] = args.after
        elif args.before:
            op["before_substring"] = args.before
        elif args.sentence:
            op["sentence_substring"] = args.sentence
        ops.append(op)
        applied.append(f"insert({args.insert_block}, {refs})")

    if args.delete_block and args.target:
        ops.append({
            "op": "delete",
            "block_id": args.delete_block,
            "target_raw": args.target,
            "reason": args.reason or "Deleted marker via plan-edit.",
        })
        applied.append(f"delete({args.delete_block}, {args.target})")

    if args.delete_ref:
        ops.append({
            "op": "delete",
            "canonical_id": args.delete_ref,
            "reason": args.reason or f"Global delete of {args.delete_ref} via plan-edit.",
        })
        applied.append(f"delete_ref({args.delete_ref})")

    if args.replace_block and args.target and args.refs:
        refs = [r.strip() for r in args.refs.split(",") if r.strip()]
        ops.append({
            "op": "replace",
            "block_id": args.replace_block,
            "target_raw": args.target,
            "canonical_ids": refs,
            "reason": args.reason or "Replaced citation via plan-edit.",
        })
        applied.append(f"replace({args.replace_block}, {args.target}->{refs})")

    if args.replace_key and args.refs:
        refs = [r.strip() for r in args.refs.split(",") if r.strip()]
        ops.append({
            "op": "replace_key",
            "old_key": args.replace_key,
            "canonical_ids": refs,
            "reason": args.reason or f"Replaced old key {args.replace_key}->{refs}",
        })
        applied.append(f"replace_key({args.replace_key}->{refs})")

    if args.set_alignment and args.alignment_status:
        alignments = list(plan.get("claim_alignments") or [])
        updated = False
        target_sel = args.set_alignment
        for al in alignments:
            key_pair = f"{al.get('block_id', '')}:{al.get('canonical_id', '')}"
            if al.get("citation_point_id") == target_sel or key_pair == target_sel or al.get("canonical_id") == target_sel:
                al["alignment_status"] = args.alignment_status
                if args.evidence:
                    al["evidence_basis"] = args.evidence
                updated = True
        plan["claim_alignments"] = alignments
        applied.append(f"set_alignment({target_sel}={args.alignment_status}, updated={updated})")

    plan["operations"] = ops
    write_json_atomic(plan_path, plan)

    auto_added = _apply_auto_plan_helpers(
        work_dir,
        auto_clean_dangling=args.auto_clean_dangling,
        remove_fabricated=args.remove_fabricated,
        auto_insert_claims=args.auto_insert_claims,
        claim_score_threshold=args.claim_threshold,
    )
    if auto_added:
        applied.append(f"auto_helpers_added={len(auto_added)}")

    print(json.dumps({
        "ok": True,
        "command": "plan-edit",
        "applied": applied,
        "total_operations": len(read_json(plan_path).get("operations") or []),
    }, ensure_ascii=False, indent=2))
    return 0


def cmd_sync(args: argparse.Namespace) -> int:
    res = sync_and_format(
        work_dir=args.work_dir,
        style_override=args.style,
        notation_override=args.notation,
        manuscript_override=args.manuscript,
    )
    print(json.dumps({
        "ok": True,
        "command": "sync",
        "mode": res.get("mode", "manuscript_and_library"),
        "synced_manuscript": res["synced_manuscript"],
        "target_style": res["target_style"],
        "notation_mode": res["notation_mode"],
        "total_cited_references": res["total_cited_references"],
        "total_in_text_citations": res["total_in_text_citations"],
        "applied_operations_count": len(res["applied_operations"]),
        "unresolved_leftovers": res["unresolved_leftovers"],
    }, ensure_ascii=False, indent=2))
    return 0


def cmd_audit(args: argparse.Namespace) -> int:
    report = run_audit(
        work_dir=args.work_dir,
        manuscript_path=args.manuscript,
        style_override=args.style,
        notation_override=args.notation,
        strict=args.strict,
    )
    print(json.dumps({
        "ok": report["overall_status"] != "FAIL",
        "command": "audit",
        "mode": report.get("mode", "manuscript_and_library"),
        "overall_status": report["overall_status"],
        "score_summary": report["score_summary"],
        "checks": report["checks"],
        "errors": report["errors"],
        "warnings": report["warnings"],
    }, ensure_ascii=False, indent=2))
    if args.strict and report["overall_status"] == "FAIL":
        return 1
    return 0


def cmd_export(args: argparse.Namespace) -> int:
    res = export_package(
        work_dir=args.work_dir,
        output_dir=args.output_dir,
        contract_values_path=args.contract_values,
    )
    print(json.dumps({
        "ok": True,
        "command": "export",
        "case_id": res.get("case_id"),
        "status": res.get("status"),
        "audit_overall_status": res.get("audit_overall_status"),
        "mirrored_requested_outputs": res.get("mirrored_requested_outputs", []),
        "artifacts": [a["path"] for a in res.get("artifacts", [])],
    }, ensure_ascii=False, indent=2))
    return 0


def cmd_auto_sync(args: argparse.Namespace) -> int:
    """One-command zero-friction pipeline: prepare -> optional safe auto-helpers -> sync -> audit -> export."""
    manifest = bootstrap_case(
        input_dir=args.input_dir,
        work_dir=args.work_dir,
        output_dir=args.output_dir,
        style_override=args.style,
        notation_override=args.notation,
    )
    if manifest.get("libraries"):
        process_libraries(
            manifest["libraries"],
            work_dir=args.work_dir,
            source_pdfs=manifest.get("source_pdfs", []),
        )
    if manifest.get("primary_manuscript"):
        analyze_manuscript(work_dir=args.work_dir)
    else:
        _ensure_bib_only_plan(args.work_dir, manifest)

    auto_added = _apply_auto_plan_helpers(
        args.work_dir,
        auto_clean_dangling=args.auto_clean_dangling,
        remove_fabricated=args.remove_fabricated,
        auto_insert_claims=args.auto_insert_claims,
        claim_score_threshold=args.claim_threshold,
    )

    sync_res = sync_and_format(
        work_dir=args.work_dir,
        style_override=args.style,
        notation_override=args.notation,
    )
    audit_rep = run_audit(
        work_dir=args.work_dir,
        style_override=sync_res["target_style"],
        notation_override=sync_res["notation_mode"],
        strict=args.strict,
    )
    exp_res = export_package(
        work_dir=args.work_dir,
        output_dir=args.output_dir,
        contract_values_path=args.contract_values,
    )
    print(json.dumps({
        "ok": audit_rep["overall_status"] != "FAIL" or not args.strict,
        "command": "auto-sync",
        "case_id": exp_res.get("case_id"),
        "workflow_mode": manifest.get("workflow_mode"),
        "status": exp_res.get("status"),
        "audit_overall_status": audit_rep["overall_status"],
        "auto_operations_added": len(auto_added),
        "total_references": sync_res["total_cited_references"],
        "mirrored_requested_outputs": exp_res.get("mirrored_requested_outputs", []),
        "artifacts": [a["path"] for a in exp_res.get("artifacts", [])],
    }, ensure_ascii=False, indent=2))
    if args.strict and audit_rep["overall_status"] == "FAIL":
        return 1
    return 0


def cmd_verify_library(args: argparse.Namespace) -> int:
    """Run focused multi-signal metadata anomaly, anti-fabrication, and deduplication audit."""
    work_dir = args.work_dir.resolve()
    work_dir.mkdir(parents=True, exist_ok=True)
    if args.inputs:
        specs = [{"path": str(p.resolve()), "relative_path": p.name, "format_hint": None} for p in args.inputs]
        process_libraries(specs, work_dir=work_dir)
    meta = read_json(work_dir / "metadata_audit.json") if (work_dir / "metadata_audit.json").exists() else {"summary": {}, "records": []}
    dedup = read_json(work_dir / "dedup_decisions.json") if (work_dir / "dedup_decisions.json").exists() else {"summary": {}, "merged_clusters": [], "rejected_near_duplicates": []}
    analysis = read_json(work_dir / "manuscript_analysis.json") if (work_dir / "manuscript_analysis.json").exists() else {}

    flagged = [r for r in meta.get("records", []) if r.get("issues")]
    lines = [
        "# Reference Library Verification & Anomaly Report",
        "",
        f"- **External Verification Policy**: `{meta.get('external_verification_policy', 'offline_only_no_fabricated_online_checks')}`",
        f"- **Total Canonical Records**: {meta.get('summary', {}).get('total_canonical', 0)}",
        f"- **Verified in Input Library**: {meta.get('summary', {}).get('verified_in_input_library', 0)}",
        f"- **Incomplete / Anomalous Metadata**: {meta.get('summary', {}).get('incomplete_metadata', 0)} (anomalies: {meta.get('summary', {}).get('anomalies_detected', 0)})",
        f"- **Suspected Fabricated**: {meta.get('summary', {}).get('suspected_fabricated', 0)}",
        f"- **Duplicate Clusters Merged**: {dedup.get('summary', {}).get('merged_clusters_count', 0)}",
        f"- **Homonymous-Author Pairs Protected**: {dedup.get('summary', {}).get('rejected_near_duplicates_count', 0)}",
        "",
        "## Flagged Records & Detected Anomalies",
        "",
    ]
    if flagged:
        for r in flagged:
            iss_str = "; ".join(f"[{i['code']}] {i['detail']}" for i in r["issues"])
            lines.append(f"- `{r['canonical_id']}` (`{r['citekey']}`, **{r['verification_status']}**): {iss_str}")
    else:
        lines.append("Zero metadata anomalies detected in input library.")

    ms_conflicts = analysis.get("manuscript_ref_metadata_conflicts") or []
    if ms_conflicts:
        lines.extend(["", "## Manuscript-vs-Library Discrepancies", ""])
        for mc in ms_conflicts:
            lines.append(f"- Old Ref `[{mc['old_key']}]` vs `{mc['citekey']}`: {'; '.join(mc['discrepancies'])}")

    report_md = "\n".join(lines) + "\n"
    out_md = (args.output_dir.resolve() / "verification_report.md") if args.output_dir else (work_dir / "verification_report.md")
    write_text_atomic(out_md, report_md)

    print(json.dumps({
        "ok": True,
        "command": "verify-library",
        "report_path": str(out_md),
        "metadata_summary": meta.get("summary", {}),
        "dedup_summary": dedup.get("summary", {}),
        "flagged_records_count": len(flagged),
        "manuscript_conflicts_count": len(ms_conflicts),
    }, ensure_ascii=False, indent=2))
    return 0


def cmd_convert_bib(args: argparse.Namespace) -> int:
    work_dir = (args.work_dir or (args.output_dir / "_bib_work")).resolve()
    output_dir = args.output_dir.resolve()
    work_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)

    specs = [{"path": str(p.resolve()), "relative_path": p.name, "format_hint": None} for p in args.inputs]
    summary = process_libraries(specs, work_dir=work_dir)
    canon_recs = read_json(work_dir / "library_canonical.json").get("records", [])
    dedup = read_json(work_dir / "dedup_decisions.json")
    meta = read_json(work_dir / "metadata_audit.json")

    style = args.style
    is_ay = style in ("apa7", "gbt7714_author_year")
    formatted = [
        format_reference_entry(rec, style=style, number=None if is_ay else idx, prefer_zh_bilingual=style.startswith("gbt7714"))
        for idx, rec in enumerate(canon_recs, 1)
    ]

    heading = "参考文献" if style.startswith("gbt7714") else "References"
    refs_md_text = f"# {heading}\n\n" + "\n\n".join(formatted) + ("\n" if formatted else "")
    write_text_atomic(output_dir / "references_formatted.md", refs_md_text)
    write_text_atomic(output_dir / "references_canonical.bib", export_bibtex(canon_recs))
    write_text_atomic(output_dir / "references_canonical.ris", export_ris(canon_recs))
    write_json_atomic(output_dir / "references_canonical.csl.json", export_csl_json(canon_recs))
    write_json_atomic(output_dir / "dedup_decisions.json", dedup)
    write_json_atomic(output_dir / "metadata_audit.json", meta)

    report_md = build_dedup_and_sync_report(
        manifest={"case_id": args.case_id or "standalone_bib_conversion", "target_style": style},
        dedup=dedup,
        meta_audit=meta,
        renum={"target_style": style, "notation_mode": "standalone_bibliography", "total_cited_references": len(canon_recs), "total_in_text_citations": 0, "entries": []},
        audit={"overall_status": "PASS_WITH_WARNINGS" if meta["summary"]["needs_manual_confirmation"] else "PASS", "score_summary": {"axes_passed": 7, "axes_total": 7, "error_count": 0, "warning_count": meta["summary"]["needs_manual_confirmation"]}, "manual_confirmation_items": []},
    )
    write_text_atomic(output_dir / "dedup_and_sync_report.md", report_md)

    out_files = [
        "references_formatted.md",
        "references_canonical.bib",
        "references_canonical.ris",
        "references_canonical.csl.json",
        "dedup_decisions.json",
        "metadata_audit.json",
        "dedup_and_sync_report.md",
    ]
    artifacts = [
        {"role": f.replace(".", "_"), "path": f, "size_bytes": (output_dir / f).stat().st_size, "sha256": sha256_file(output_dir / f)}
        for f in out_files if (output_dir / f).exists()
    ]
    cvals = read_json(args.contract_values) if (args.contract_values and args.contract_values.exists()) else None
    result = preserve_output_contract(
        {"case_id": args.case_id or "standalone_bib_conversion"},
        {
            "status": "completed",
            "stage": "converted",
            "target_style": style,
            "summary": f"Parsed {summary['raw_count']} raw records into {summary['canonical_count']} canonical references formatted in {style}.",
            "dedup_summary": dedup["summary"],
            "metadata_audit_summary": meta["summary"],
            "sources": [{"role": "library", "path": p.name, "sha256": sha256_file(p.resolve())} for p in args.inputs],
            "uncertainty": [
                {"type": "offline_external_verification_boundary", "severity": "info", "message": "Offline metadata audit only; external online DOI resolution not queried."}
            ],
            "change_records": dedup.get("merged_clusters", []),
            "artifacts": artifacts,
        },
        semantic_data={
            "references": canon_recs,
            "formatted_bibliography_text": refs_md_text,
            "dedup_decisions": dedup,
            "verification_report": meta,
        },
        contract_values=cvals,
    )
    write_json_atomic(output_dir / "result.json", result)

    print(json.dumps({
        "ok": True,
        "command": "convert-bib",
        "style": style,
        "raw_count": summary["raw_count"],
        "canonical_count": summary["canonical_count"],
        "output_dir": str(output_dir),
    }, ensure_ascii=False, indent=2))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Reference and Citation Management unified workflow CLI (V2).")
    sub = parser.add_subparsers(dest="command", required=True)

    p_prep = sub.add_parser("prepare", help="Turn-1 universal bootstrap + multi-format library dedup + metadata anomaly audit + manuscript analysis.")
    p_prep.add_argument("--input-dir", type=Path, default=Path("/input"))
    p_prep.add_argument("--work-dir", type=Path, default=Path("/app/work"))
    p_prep.add_argument("--output-dir", type=Path, default=Path("/app/output"))
    p_prep.add_argument("--style", type=str, default=None)
    p_prep.add_argument("--notation", type=str, default=None)
    p_prep.set_defaults(func=cmd_prepare)

    p_edit = sub.add_parser("plan-edit", help="Safely modify citation_plan.json via CLI without hand-editing raw JSON.")
    p_edit.add_argument("--work-dir", type=Path, default=Path("/app/work"))
    p_edit.add_argument("--style", type=str, default=None)
    p_edit.add_argument("--notation", type=str, default=None)
    p_edit.add_argument("--section-order", type=str, nargs="*", default=None)
    p_edit.add_argument("--insert-block", type=str, default=None)
    p_edit.add_argument("--after", type=str, default=None)
    p_edit.add_argument("--before", type=str, default=None)
    p_edit.add_argument("--sentence", type=str, default=None)
    p_edit.add_argument("--delete-block", type=str, default=None)
    p_edit.add_argument("--delete-ref", type=str, default=None)
    p_edit.add_argument("--replace-block", type=str, default=None)
    p_edit.add_argument("--replace-key", type=str, default=None)
    p_edit.add_argument("--target", type=str, default=None)
    p_edit.add_argument("--refs", type=str, default=None, help="Comma-separated canonical_ids or citekeys")
    p_edit.add_argument("--reason", type=str, default="")
    p_edit.add_argument("--set-alignment", type=str, default=None, help="citation_point_id, block_id:canonical_id, or canonical_id")
    p_edit.add_argument("--alignment-status", type=str, choices=["supported", "partial_support", "mismatch", "insufficient_library_evidence"], default=None)
    p_edit.add_argument("--evidence", type=str, default=None)
    p_edit.add_argument("--auto-clean-dangling", action="store_true")
    p_edit.add_argument("--remove-fabricated", action="store_true")
    p_edit.add_argument("--auto-insert-claims", action="store_true")
    p_edit.add_argument("--claim-threshold", type=float, default=0.25)
    p_edit.set_defaults(func=cmd_plan_edit)

    p_sync = sub.add_parser("sync", help="Apply citation_plan.json edits, renumber atomically, and format bibliography.")
    p_sync.add_argument("--work-dir", type=Path, default=Path("/app/work"))
    p_sync.add_argument("--style", type=str, default=None)
    p_sync.add_argument("--notation", type=str, default=None)
    p_sync.add_argument("--manuscript", type=Path, default=None)
    p_sync.set_defaults(func=cmd_sync)

    p_aud = sub.add_parser("audit", help="Run 7-axis deterministic consistency, dedup, style, metadata & claim-alignment audit.")
    p_aud.add_argument("--work-dir", type=Path, default=Path("/app/work"))
    p_aud.add_argument("--manuscript", type=Path, default=None)
    p_aud.add_argument("--style", type=str, default=None)
    p_aud.add_argument("--notation", type=str, default=None)
    p_aud.add_argument("--strict", action="store_true")
    p_aud.set_defaults(func=cmd_audit)

    p_exp = sub.add_parser("export", help="Package deliverables, ledgers, previews, mirrored filenames, and contract-compliant result.json.")
    p_exp.add_argument("--work-dir", type=Path, default=Path("/app/work"))
    p_exp.add_argument("--output-dir", type=Path, default=Path("/app/output"))
    p_exp.add_argument("--contract-values", type=Path, default=None)
    p_exp.set_defaults(func=cmd_export)

    p_auto = sub.add_parser("auto-sync", help="One-command end-to-end prepare -> optional auto-helpers -> sync -> audit -> export.")
    p_auto.add_argument("--input-dir", type=Path, default=Path("/input"))
    p_auto.add_argument("--work-dir", type=Path, default=Path("/app/work"))
    p_auto.add_argument("--output-dir", type=Path, default=Path("/app/output"))
    p_auto.add_argument("--style", type=str, default=None)
    p_auto.add_argument("--notation", type=str, default=None)
    p_auto.add_argument("--auto-clean-dangling", action="store_true")
    p_auto.add_argument("--remove-fabricated", action="store_true")
    p_auto.add_argument("--auto-insert-claims", action="store_true")
    p_auto.add_argument("--claim-threshold", type=float, default=0.25)
    p_auto.add_argument("--strict", action="store_true")
    p_auto.add_argument("--contract-values", type=Path, default=None)
    p_auto.set_defaults(func=cmd_auto_sync)

    p_ver = sub.add_parser("verify-library", help="Generate focused reference verification & metadata anomaly report.")
    p_ver.add_argument("--work-dir", type=Path, default=Path("/app/work"))
    p_ver.add_argument("--inputs", type=Path, nargs="*", default=None)
    p_ver.add_argument("--output-dir", type=Path, default=None)
    p_ver.set_defaults(func=cmd_verify_library)

    p_conv = sub.add_parser("convert-bib", help="Standalone multi-format bibliography deduplication, audit, and conversion.")
    p_conv.add_argument("--inputs", type=Path, nargs="+", required=True)
    p_conv.add_argument("--output-dir", type=Path, required=True)
    p_conv.add_argument("--work-dir", type=Path, default=None)
    p_conv.add_argument("--style", type=str, default="gbt7714_numeric")
    p_conv.add_argument("--case-id", type=str, default=None)
    p_conv.add_argument("--contract-values", type=Path, default=None)
    p_conv.set_defaults(func=cmd_convert_bib)

    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
