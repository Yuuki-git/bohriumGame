#!/usr/bin/env python3
"""Unified CLI orchestrator for Methods & Experiments Section Writer."""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse
from pathlib import Path

from audit_methods_experiments import run_audit
from case_bootstrap import run_bootstrap
from extract_artifacts import run_extraction
from export_sections import run_export
from init_section_scaffold import build_scaffold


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


def cmd_audit(args: argparse.Namespace) -> int:
    report = run_audit(args.work_dir, strict=args.strict)
    tag = "PASS" if report["passed"] else "FAIL"
    print(f"[audit] {tag} | errors={report['error_count']} warnings={report['warning_count']}")
    for f in report["findings"]:
        print(f"  - [{f['severity']}] {f['axis']}::{f['code']} @ {f['location']}: {f['message']}")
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
    )
    print(
        f"[export] status={result['status']} | deliverables={len(result['deliverables'])} | "
        f"case_id={result['case_id']}"
    )
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="methods_workflow.py",
        description="Source-grounded Methods & Experiments authoring, 8-axis auditing, and export workflow.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_prep = sub.add_parser("prepare", help="Bootstrap case, extract artifacts, and build initial scaffold.")
    p_prep.add_argument("--input-dir", required=True, type=Path, help="Input directory (/input)")
    p_prep.add_argument("--work-dir", required=True, type=Path, help="Working directory (/app/work)")
    p_prep.add_argument("--output-dir", required=True, type=Path, help="Output directory (/app/output)")
    p_prep.set_defaults(func=cmd_prepare)

    p_ext = sub.add_parser("extract", help="Re-run ground-truth fact and conflict/gap extraction.")
    p_ext.add_argument("--input-dir", required=True, type=Path, help="Input directory (/input)")
    p_ext.add_argument("--work-dir", required=True, type=Path, help="Working directory (/app/work)")
    p_ext.set_defaults(func=cmd_extract)

    p_scaf = sub.add_parser("scaffold", help="Regenerate initial 6-pillar draft JSON scaffold.")
    p_scaf.add_argument("--work-dir", required=True, type=Path, help="Working directory (/app/work)")
    p_scaf.set_defaults(func=cmd_scaffold)

    p_aud = sub.add_parser("audit", help="Run 8-axis deterministic verification gate.")
    p_aud.add_argument("--work-dir", required=True, type=Path, help="Working directory (/app/work)")
    p_aud.add_argument("--strict", action="store_true", help="Return non-zero exit code if any ERROR exists")
    p_aud.set_defaults(func=cmd_audit)

    p_exp = sub.add_parser("export", help="Export manuscript(s), tables, checklists, previews, and result.json.")
    p_exp.add_argument("--input-dir", required=False, default=None, type=Path, help="Optional input directory (/input)")
    p_exp.add_argument("--work-dir", required=True, type=Path, help="Working directory (/app/work)")
    p_exp.add_argument("--output-dir", required=True, type=Path, help="Output directory (/app/output)")
    p_exp.add_argument(
        "--formats",
        required=False,
        default="",
        help="Optional comma-separated formats override (e.g., md,tex,docx)",
    )
    p_exp.set_defaults(func=cmd_export)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
