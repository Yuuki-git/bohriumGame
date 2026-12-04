#!/usr/bin/env python3
"""Unified CLI orchestrator for the Introduction & Related Work Harbor skill."""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse
import json
from pathlib import Path

from audit_intro_related import run_audit
from case_bootstrap import run_bootstrap
from common import read_json, write_json_atomic
from export_manuscript import _load_contract_values_file, run_export
from ingest_materials import run_ingest
from init_argument_blueprint import build_scaffold_blueprint


def cmd_prepare(args: argparse.Namespace) -> int:
    input_dir = Path(args.input_dir)
    work_dir = Path(args.work_dir)
    output_dir = Path(args.output_dir)
    res_yaml = Path(args.resources_yaml) if args.resources_yaml else None

    manifest = run_bootstrap(input_dir, work_dir, output_dir, res_yaml)
    own_facts, lit_catalog = run_ingest(work_dir, output_dir)

    bp_path = work_dir / "argument_blueprint.json"
    if not bp_path.exists() or args.force_blueprint:
        bp = build_scaffold_blueprint(manifest, own_facts, lit_catalog)
        write_json_atomic(bp_path, bp)
    else:
        bp = read_json(bp_path)

    print(json.dumps({
        "status": "prepared",
        "case_id": manifest["case_id"],
        "configuration": manifest["configuration"],
        "own_work_digest": {
            "study_title": own_facts["study_title"],
            "sections_count": len(own_facts["sections"]),
            "method_components": [
                {"id": m["component_id"], "name": m["name"]}
                for m in own_facts["method_components"]
            ],
            "artifacts": [a["label"] for a in own_facts["artifacts"]],
            "verified_metrics_sample": [m["raw"] for m in own_facts["verified_metrics"][:20]],
            "missing_evidence_flags": own_facts["missing_evidence_flags"],
        },
        "literature_digest": {
            "total_works": lit_catalog["total_works"],
            "recent_works_count": lit_catalog["recent_works_count"],
            "metadata_only_count": lit_catalog["metadata_only_count"],
            "work_ids": [
                f"{w['work_id']} ({w.get('first_author_surname', '')}, {w.get('year', '')})"
                for w in lit_catalog["works"]
            ],
        },
        "next_step": f"Inspect {work_dir / 'own_work_facts.json'} & {work_dir / 'literature_catalog.json'}, author {bp_path}, then run 'intro_workflow.py audit --work-dir {work_dir} --strict'.",
    }, ensure_ascii=False, indent=2))
    return 0


def cmd_bootstrap(args: argparse.Namespace) -> int:
    res_yaml = Path(args.resources_yaml) if args.resources_yaml else None
    manifest = run_bootstrap(Path(args.input_dir), Path(args.work_dir), Path(args.output_dir), res_yaml)
    print(json.dumps({"status": "ok", "case_id": manifest["case_id"], "configuration": manifest["configuration"]}, ensure_ascii=False, indent=2))
    return 0


def cmd_ingest(args: argparse.Namespace) -> int:
    own_facts, lit_catalog = run_ingest(Path(args.work_dir), Path(args.output_dir))
    print(json.dumps({
        "status": "ok",
        "method_components": len(own_facts["method_components"]),
        "artifacts": len(own_facts["artifacts"]),
        "verified_metrics": len(own_facts["verified_metrics"]),
        "total_works": lit_catalog["total_works"],
    }, ensure_ascii=False, indent=2))
    return 0


def cmd_blueprint(args: argparse.Namespace) -> int:
    work_dir = Path(args.work_dir)
    bp_path = work_dir / "argument_blueprint.json"
    if bp_path.exists() and not args.force:
        print(json.dumps({"status": "skipped", "path": str(bp_path)}))
        return 0
    manifest = read_json(work_dir / "manifest.json")
    own_facts = read_json(work_dir / "own_work_facts.json")
    lit_catalog = read_json(work_dir / "literature_catalog.json")
    bp = build_scaffold_blueprint(manifest, own_facts, lit_catalog)
    write_json_atomic(bp_path, bp)
    print(json.dumps({"status": "ok", "path": str(bp_path), "groups": len(bp["related_work_groups"])}, ensure_ascii=False, indent=2))
    return 0


def cmd_audit(args: argparse.Namespace) -> int:
    report = run_audit(Path(args.work_dir))
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if args.strict:
        if report["total_errors"] > 0:
            return 1
        if args.fail_on_warn and report["total_warnings"] > 0:
            return 1
    return 0


def cmd_export(args: argparse.Namespace) -> int:
    extra = [x.strip() for x in args.formats.split(",") if x.strip()] if args.formats else None
    cv = _load_contract_values_file(args.contract_values)
    try:
        res = run_export(
            Path(args.work_dir),
            Path(args.output_dir),
            extra_formats=extra,
            allow_partial=args.allow_partial,
            strict=True,
            contract_values=cv,
        )
    except RuntimeError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    print(json.dumps({
        "status": res["status"],
        "primary_manuscript_output": res["primary_manuscript_output"],
        "audit_overall_status": res["audit_overall_status"],
        "artifacts": [a["path"] for a in res["artifacts"]],
    }, ensure_ascii=False, indent=2))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Introduction & Related Work Writing Workflow CLI")
    sub = parser.add_subparsers(dest="subcommand", required=True)

    p_prep = sub.add_parser("prepare", help="Run Turn-1 bootstrap + ingest + scaffold blueprint in one shot.")
    p_prep.add_argument("--input-dir", default="/input")
    p_prep.add_argument("--work-dir", default="/app/work")
    p_prep.add_argument("--output-dir", default="/app/output")
    p_prep.add_argument("--resources-yaml", default=None)
    p_prep.add_argument("--force-blueprint", action="store_true")
    p_prep.set_defaults(func=cmd_prepare)

    p_boot = sub.add_parser("bootstrap", help="Stage 1: classify input files and checkpoint partial result.json.")
    p_boot.add_argument("--input-dir", default="/input")
    p_boot.add_argument("--work-dir", default="/app/work")
    p_boot.add_argument("--output-dir", default="/app/output")
    p_boot.add_argument("--resources-yaml", default=None)
    p_boot.set_defaults(func=cmd_bootstrap)

    p_ing = sub.add_parser("ingest", help="Stage 2: extract own_work_facts.json and literature_catalog.json.")
    p_ing.add_argument("--work-dir", default="/app/work")
    p_ing.add_argument("--output-dir", default="/app/output")
    p_ing.set_defaults(func=cmd_ingest)

    p_bp = sub.add_parser("blueprint", help="Stage 3: initialize structured argument_blueprint.json.")
    p_bp.add_argument("--work-dir", default="/app/work")
    p_bp.add_argument("--force", action="store_true")
    p_bp.set_defaults(func=cmd_blueprint)

    p_aud = sub.add_parser("audit", help="Stage 4: run 8-axis deterministic quality & factuality audit.")
    p_aud.add_argument("--work-dir", default="/app/work")
    p_aud.add_argument("--strict", action="store_true")
    p_aud.add_argument("--fail-on-warn", action="store_true")
    p_aud.set_defaults(func=cmd_audit)

    p_exp = sub.add_parser("export", help="Stage 5: compile citations, render previews, and export deliverables + result.json.")
    p_exp.add_argument("--work-dir", default="/app/work")
    p_exp.add_argument("--output-dir", default="/app/output")
    p_exp.add_argument("--formats", default="")
    p_exp.add_argument("--allow-partial", action="store_true")
    p_exp.add_argument("--strict", action="store_true")
    p_exp.add_argument("--contract-values", default=None)
    p_exp.set_defaults(func=cmd_export)

    args = parser.parse_args()
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
