#!/usr/bin/env python3
"""Unified CLI orchestrator for Methods & Experiments Section Writer (V3)."""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse
from pathlib import Path

from audit_methods_experiments import run_audit
from case_bootstrap import run_bootstrap
from export_sections import add_export_validation_args, export_exit_code, run_export
from extract_artifacts import run_extraction
from init_section_scaffold import build_scaffold
from patch_draft import apply_draft_patch, load_patch_payload


def cmd_prepare(args: argparse.Namespace) -> int:
    manifest = run_bootstrap(args.input_dir, args.work_dir, args.output_dir)
    extracted, cg = run_extraction(args.input_dir, args.work_dir)
    draft = build_scaffold(args.work_dir)
    print(
        f"[prepare] READY | case_id={manifest['case_id']} | domain={manifest['domain_profile']} | "
        f"lang={manifest['language']} | formats={manifest['requested_formats']} | "
        f"facts={extracted['total_facts']} | params={len(draft['parameter_table'])} | "
        f"conflicts={cg['conflict_count']} | gaps={cg['gap_count']}"
    )
    return 0


def cmd_extract(args: argparse.Namespace) -> int:
    extracted, cg = run_extraction(args.input_dir, args.work_dir)
    print(
        f"[extract] facts={extracted['total_facts']} conflicts={cg['conflict_count']} gaps={cg['gap_count']}"
    )
    return 0


def cmd_scaffold(args: argparse.Namespace) -> int:
    draft = build_scaffold(args.work_dir)
    print(
        f"[scaffold] steps={len(draft['method_steps'])} params={len(draft['parameter_table'])} "
        f"inquiries={len(draft['author_inquiry_items'])}"
    )
    return 0


def cmd_patch(args: argparse.Namespace) -> int:
    val, basis = load_patch_payload(
        patch_file=args.patch_file,
        json_str=args.json_str,
        text_file=args.text_file,
        text_str=args.text_str,
    )
    res = apply_draft_patch(
        args.work_dir,
        section=args.section,
        patch_value=val,
        mode=args.mode,
        upsert_id=args.upsert_id,
        note=args.note,
        source_basis=basis,
    )
    print(
        f"[patch] OK | target={res['target']} | mode={res['mode']} | "
        f"remaining_placeholders={res['remaining_placeholders']}"
    )
    return 0


def cmd_audit(args: argparse.Namespace) -> int:
    report = run_audit(args.work_dir, strict=args.strict)
    tag = "PASS" if report["passed"] else "REPAIR_NEEDED"
    print(
        f"[audit] {tag} | critical={report.get('critical_count', 0)} "
        f"errors={report['error_count']} warnings={report['warning_count']}"
    )
    for f in report["findings"]:
        print(f"  - [{f.get('tier', 'HARD')}/{f['severity']}] {f['axis']}::{f['code']} @ {f['location']}: {f['message']}")
    if args.strict and not report["passed"]:
        return 1
    return 0


def cmd_export(args: argparse.Namespace) -> int:
    formats = (
        [tok.strip().lower().lstrip(".") for tok in args.formats.split(",") if tok.strip()]
        if args.formats
        else None
    )
    result = run_export(
        input_dir=args.input_dir,
        work_dir=args.work_dir,
        output_dir=args.output_dir,
        formats_override=formats,
        contract_values_path=args.contract_values,
    )
    print(
        f"[export] status={result['status']} | deliverables={len(result['deliverables'])} | "
        f"audit_passed={result['audit_summary']['passed']} | case_id={result['case_id']}"
    )
    return export_exit_code(result, args)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="methods_workflow.py",
        description="Source-grounded Methods & Experiments authoring, incremental patching, 8-axis audit, and non-blocking export.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_prep = sub.add_parser("prepare", help="Bootstrap case, extract polymorphic artifacts, and build initial scaffold.")
    p_prep.add_argument("--input-dir", required=True, type=Path, help="Input directory (/input)")
    p_prep.add_argument("--work-dir", required=True, type=Path, help="Working directory (/app/work)")
    p_prep.add_argument("--output-dir", required=True, type=Path, help="Output directory (/app/output)")
    p_prep.set_defaults(func=cmd_prepare)

    p_patch = sub.add_parser(
        "patch",
        aliases=["patch-draft", "patch-section"],
        help="Incrementally patch one section, subsection, or item in methods_experiments_draft.json.",
    )
    p_patch.add_argument("--work-dir", required=True, type=Path, help="Working directory (/app/work)")
    p_patch.add_argument("--section", "--field", dest="section", default="", help="Dotted section/field path")
    p_patch.add_argument("--patch-file", type=Path, default=None, help="JSON file with partial patch")
    p_patch.add_argument("--json", dest="json_str", default=None, help="Inline JSON patch string")
    p_patch.add_argument("--text-file", type=Path, default=None, help="Markdown/text file for prose section patch")
    p_patch.add_argument("--text", dest="text_str", default=None, help="Inline raw text/markdown string")
    p_patch.add_argument("--mode", choices=("merge", "replace", "append", "upsert"), default="merge")
    p_patch.add_argument("--upsert-id", default="", help="Optional item ID (S1, P01, LIM1, etc.) for list upsert")
    p_patch.add_argument("--note", default="", help="Optional change_log rationale")
    p_patch.set_defaults(func=cmd_patch)

    p_ext = sub.add_parser("extract", help="Re-run ground-truth fact and conflict/gap extraction.")
    p_ext.add_argument("--input-dir", required=True, type=Path, help="Input directory (/input)")
    p_ext.add_argument("--work-dir", required=True, type=Path, help="Working directory (/app/work)")
    p_ext.set_defaults(func=cmd_extract)

    p_scaf = sub.add_parser("scaffold", help="Regenerate initial 6-pillar draft JSON scaffold.")
    p_scaf.add_argument("--work-dir", required=True, type=Path, help="Working directory (/app/work)")
    p_scaf.set_defaults(func=cmd_scaffold)

    p_aud = sub.add_parser("audit", help="Run 8-axis deterministic audit (writes audit_report.json & audit_report.md).")
    p_aud.add_argument("--work-dir", required=True, type=Path, help="Working directory (/app/work)")
    p_aud.add_argument("--strict", action="store_true", help="Exit 1 if any HARD (CRITICAL/ERROR) finding exists")
    p_aud.set_defaults(func=cmd_audit)

    p_exp = sub.add_parser("export", help="Non-blocking export of manuscripts, tables, checklists, previews, and result.json.")
    p_exp.add_argument("--input-dir", required=False, default=None, type=Path, help="Optional input directory (/input)")
    p_exp.add_argument("--work-dir", required=True, type=Path, help="Working directory (/app/work)")
    p_exp.add_argument("--output-dir", required=True, type=Path, help="Output directory (/app/output)")
    p_exp.add_argument(
        "--formats",
        required=False,
        default="",
        help="Optional comma-separated formats override (e.g., md,tex,docx)",
    )
    p_exp.add_argument(
        "--contract-values",
        required=False,
        default=None,
        type=Path,
        help="Optional JSON file overriding bespoke output_contract top-level fields",
    )
    add_export_validation_args(p_exp)
    p_exp.set_defaults(func=cmd_export)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
