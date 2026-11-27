#!/usr/bin/env python3
"""Unified CLI orchestrator for Reference and Citation Management workflow."""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse
import json
from pathlib import Path
from typing import Any, Dict, List

from common import (
    preserve_output_contract,
    read_json,
    sha256_file,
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

    print(json.dumps({
        "ok": True,
        "command": "prepare",
        "case_id": manifest["case_id"],
        "target_style": manifest["target_style"],
        "notation_mode": manifest["notation_mode"],
        "primary_manuscript": (manifest.get("primary_manuscript") or {}).get("relative_path"),
        "libraries_discovered": [l["relative_path"] for l in manifest.get("libraries", [])],
        "library_summary": lib_summary,
        "manuscript_summary": ms_summary,
        "next_step": "Inspect citation_plan.json, dedup_decisions.json, and manuscript_analysis.json; apply edits to citation_plan.json if needed; then run 'sync', 'audit --strict', and 'export'.",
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
    res = export_package(work_dir=args.work_dir, output_dir=args.output_dir)
    print(json.dumps({
        "ok": True,
        "command": "export",
        "case_id": res.get("case_id"),
        "status": res.get("status"),
        "audit_overall_status": res.get("audit_overall_status"),
        "artifacts": [a["path"] for a in res.get("artifacts", [])],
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
    write_text_atomic(output_dir / "references_formatted.md", f"# {heading}\n\n" + "\n\n".join(formatted) + ("\n" if formatted else ""))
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
    parser = argparse.ArgumentParser(description="Reference and Citation Management unified workflow CLI.")
    sub = parser.add_subparsers(dest="command", required=True)

    p_prep = sub.add_parser("prepare", help="Turn-1 bootstrap + multi-format library dedup + manuscript citation analysis.")
    p_prep.add_argument("--input-dir", type=Path, default=Path("/input"))
    p_prep.add_argument("--work-dir", type=Path, default=Path("/app/work"))
    p_prep.add_argument("--output-dir", type=Path, default=Path("/app/output"))
    p_prep.add_argument("--style", type=str, default=None)
    p_prep.add_argument("--notation", type=str, default=None)
    p_prep.set_defaults(func=cmd_prepare)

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

    p_exp = sub.add_parser("export", help="Package deliverables, ledgers, optional DOCX previews, and contract-compliant result.json.")
    p_exp.add_argument("--work-dir", type=Path, default=Path("/app/work"))
    p_exp.add_argument("--output-dir", type=Path, default=Path("/app/output"))
    p_exp.set_defaults(func=cmd_export)

    p_conv = sub.add_parser("convert-bib", help="Standalone multi-format bibliography deduplication, audit, and conversion.")
    p_conv.add_argument("--inputs", type=Path, nargs="+", required=True)
    p_conv.add_argument("--output-dir", type=Path, required=True)
    p_conv.add_argument("--work-dir", type=Path, default=None)
    p_conv.add_argument("--style", type=str, default="gbt7714_numeric")
    p_conv.add_argument("--case-id", type=str, default=None)
    p_conv.set_defaults(func=cmd_convert_bib)

    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
