#!/usr/bin/env python3
"""Unified CLI wrapper for the literature-translation Harbor Skill workflow.

Subcommands:
  prepare        Bootstrap case + segment source + mine candidate glossary
  lock-glossary  Apply confirmed glossary updates, lock terms, and plan translation chunks
  plan           (Re-)generate semantic translation chunks and scaffolds
  audit          Run deterministic 6-pillar quality audit on translated batches
  export         Export bilingual Markdown/JSON, glossary, checklist, and compact Harbor result.json
  status         Summarize current work-dir progress and remaining units
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
sys.dont_write_bytecode = True
from pathlib import Path
from typing import List

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from common import read_json


def _run_py(script_name: str, extra_args: List[str]) -> int:
    cmd = [sys.executable, "-B", str(SCRIPT_DIR / script_name)] + extra_args
    proc = subprocess.run(cmd)
    return proc.returncode


def cmd_prepare(args: argparse.Namespace) -> int:
    work = args.work_dir
    out = args.output_dir
    b_args = ["--input-dir", str(args.input_dir), "--work-dir", str(work), "--output-dir", str(out)]
    for s in args.source or []:
        b_args += ["--source", s]
    for g in args.glossary or []:
        b_args += ["--glossary", g]
    if args.target_lang:
        b_args += ["--target-lang", args.target_lang]
    rc = _run_py("case_bootstrap.py", b_args)
    if rc != 0:
        return rc

    manifest_path = work / "manifest.json"
    manifest = read_json(manifest_path)
    if not manifest.get("sources"):
        print(json.dumps({"status": "blocked", "reason": "No source file or inline passage discovered during bootstrap."}), file=sys.stderr)
        return 2

    units_path = work / "extracted" / "units.json"
    s_args = ["--manifest", str(manifest_path), "--out", str(units_path)]
    if args.ocr:
        s_args.append("--ocr")
    if args.pages:
        s_args += ["--pages", args.pages]
    if args.sections:
        s_args += ["--sections", args.sections]
    if args.unit_range:
        s_args += ["--unit-range", args.unit_range]
    rc = _run_py("segment_source.py", s_args)
    if rc != 0:
        return rc

    g_json = work / "glossary" / "glossary_candidates.json"
    g_md = work / "glossary" / "glossary_draft.md"
    g_args = [
        "--units", str(units_path),
        "--manifest", str(manifest_path),
        "--out-json", str(g_json),
        "--out-md", str(g_md),
    ]
    rc = _run_py("build_glossary.py", g_args)
    if rc != 0:
        return rc

    if args.auto_plan:
        p_args = [
            "--units", str(units_path),
            "--glossary", str(g_json),
            "--out-dir", str(work / "chunks"),
        ]
        if args.protect_tokens:
            p_args.append("--protect-tokens")
        return _run_py("plan_chunks.py", p_args)
    return 0


def cmd_lock_glossary(args: argparse.Namespace) -> int:
    work = args.work_dir
    units_path = work / "extracted" / "units.json"
    manifest_path = work / "manifest.json"
    cand_path = work / "glossary" / "glossary_candidates.json"
    locked_json = work / "glossary" / "glossary_locked.json"
    locked_md = work / "glossary" / "glossary_locked.md"

    g_args = [
        "--units", str(units_path),
        "--out-json", str(locked_json),
        "--out-md", str(locked_md),
        "--lock",
    ]
    if manifest_path.is_file():
        g_args += ["--manifest", str(manifest_path)]
    if cand_path.is_file():
        g_args += ["--base-glossary", str(cand_path)]
    if args.update_from:
        g_args += ["--update-from", str(args.update_from)]
    rc = _run_py("build_glossary.py", g_args)
    if rc != 0:
        return rc

    if args.skip_plan:
        return 0

    p_args = [
        "--units", str(units_path),
        "--glossary", str(locked_json),
        "--out-dir", str(work / "chunks"),
        "--max-chars", str(args.max_chars),
        "--max-units", str(args.max_units),
        "--max-batches", str(args.max_batches),
        "--single-batch-max-units", str(args.single_batch_max_units),
        "--single-batch-max-chars", str(args.single_batch_max_chars),
    ]
    if args.protect_tokens:
        p_args.append("--protect-tokens")
    return _run_py("plan_chunks.py", p_args)


def cmd_plan(args: argparse.Namespace) -> int:
    work = args.work_dir
    units_path = work / "extracted" / "units.json"
    locked_json = work / "glossary" / "glossary_locked.json"
    cand_json = work / "glossary" / "glossary_candidates.json"
    g_path = locked_json if locked_json.is_file() else cand_json
    p_args = [
        "--units", str(units_path),
        "--out-dir", str(work / "chunks"),
        "--max-chars", str(args.max_chars),
        "--max-units", str(args.max_units),
        "--max-batches", str(args.max_batches),
        "--single-batch-max-units", str(args.single_batch_max_units),
        "--single-batch-max-chars", str(args.single_batch_max_chars),
    ]
    if g_path.is_file():
        p_args += ["--glossary", str(g_path)]
    if args.protect_tokens:
        p_args.append("--protect-tokens")
    return _run_py("plan_chunks.py", p_args)


def cmd_audit(args: argparse.Namespace) -> int:
    work = args.work_dir
    units_path = work / "extracted" / "units.json"
    locked_json = work / "glossary" / "glossary_locked.json"
    out_json = work / "audit" / "audit_report.json"
    out_md = work / "audit" / "audit_report.md"

    baseline = work / "audit" / "audit_report_baseline.json"
    if out_json.is_file() and not baseline.is_file():
        baseline.write_text(out_json.read_text(encoding="utf-8"), encoding="utf-8")

    a_args = [
        "--units", str(units_path),
        "--translations-dir", str(args.translations_dir or (work / "translations")),
        "--out-json", str(out_json),
        "--out-md", str(out_md),
    ]
    if locked_json.is_file():
        a_args += ["--glossary", str(locked_json)]
    if args.strict:
        a_args.append("--strict")
    return _run_py("audit_translation.py", a_args)


def cmd_export(args: argparse.Namespace) -> int:
    work = args.work_dir
    out = args.output_dir
    manifest_path = work / "manifest.json"
    units_path = work / "extracted" / "units.json"
    locked_json = work / "glossary" / "glossary_locked.json"
    cand_json = work / "glossary" / "glossary_candidates.json"
    g_path = locked_json if locked_json.is_file() else cand_json
    baseline_audit = work / "audit" / "audit_report_baseline.json"

    e_args = [
        "--units", str(units_path),
        "--translations-dir", str(args.translations_dir or (work / "translations")),
        "--output-dir", str(out),
    ]
    if manifest_path.is_file():
        e_args += ["--manifest", str(manifest_path)]
    if g_path.is_file():
        e_args += ["--glossary", str(g_path)]
    if args.prev_audit:
        e_args += ["--prev-audit", str(args.prev_audit)]
    elif baseline_audit.is_file():
        e_args += ["--prev-audit", str(baseline_audit)]
    if args.prev_translations_dir:
        e_args += ["--prev-translations-dir", str(args.prev_translations_dir)]
    if args.change_records:
        e_args += ["--change-records", str(args.change_records)]
    if args.contract_values:
        e_args += ["--contract-values", str(args.contract_values)]
    if args.export_docx:
        e_args += ["--export-docx", str(args.export_docx)]
    if args.allow_partial:
        e_args.append("--allow-partial")
    if args.strict:
        e_args.append("--strict")
    return _run_py("export_bilingual.py", e_args)


def cmd_status(args: argparse.Namespace) -> int:
    work = args.work_dir
    summary = {
        "manifest_exists": (work / "manifest.json").is_file(),
        "units_exists": (work / "extracted" / "units.json").is_file(),
        "glossary_candidates_exists": (work / "glossary" / "glossary_candidates.json").is_file(),
        "glossary_locked_exists": (work / "glossary" / "glossary_locked.json").is_file(),
        "chunk_plan_exists": (work / "chunks" / "chunk_plan.json").is_file(),
        "translated_batch_files": sorted(p.name for p in (work / "translations").glob("*.json")) if (work / "translations").is_dir() else [],
        "audit_exists": (work / "audit" / "audit_report.json").is_file(),
    }
    if (work / "chunks" / "chunk_plan.json").is_file():
        plan = read_json(work / "chunks" / "chunk_plan.json")
        summary["planning_mode"] = plan.get("planning_mode", "multi_batch")
        summary["planned_batches"] = plan.get("batch_count", 0)
        summary["in_scope_units"] = plan.get("total_in_scope_units", 0)
    if (work / "audit" / "audit_report.json").is_file():
        audit = read_json(work / "audit" / "audit_report.json")
        summary["latest_audit_metrics"] = audit.get("metrics", {})
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Literature Translation Harbor Skill workflow CLI.")
    sub = parser.add_subparsers(dest="command", required=True)

    p_prep = sub.add_parser("prepare", help="Bootstrap case, segment source, and mine candidate glossary")
    p_prep.add_argument("--input-dir", type=Path, default=Path("/input"))
    p_prep.add_argument("--work-dir", type=Path, default=Path("/app/work"))
    p_prep.add_argument("--output-dir", type=Path, default=Path("/app/output"))
    p_prep.add_argument("--source", action="append", default=None)
    p_prep.add_argument("--glossary", action="append", default=None)
    p_prep.add_argument("--target-lang", default=None)
    p_prep.add_argument("--ocr", action="store_true")
    p_prep.add_argument("--pages", default=None)
    p_prep.add_argument("--sections", default=None)
    p_prep.add_argument("--unit-range", default=None)
    p_prep.add_argument("--auto-plan", action="store_true")
    p_prep.add_argument("--protect-tokens", action="store_true")
    p_prep.set_defaults(func=cmd_prepare)

    p_lock = sub.add_parser("lock-glossary", help="Lock confirmed glossary and plan translation batches")
    p_lock.add_argument("--work-dir", type=Path, default=Path("/app/work"))
    p_lock.add_argument("--update-from", type=Path, default=None)
    p_lock.add_argument("--skip-plan", action="store_true")
    p_lock.add_argument("--max-chars", type=int, default=5200)
    p_lock.add_argument("--max-units", type=int, default=18)
    p_lock.add_argument("--max-batches", type=int, default=18)
    p_lock.add_argument("--single-batch-max-units", type=int, default=30)
    p_lock.add_argument("--single-batch-max-chars", type=int, default=9000)
    p_lock.add_argument("--protect-tokens", action="store_true")
    p_lock.set_defaults(func=cmd_lock_glossary)

    p_plan = sub.add_parser("plan", help="Plan translation chunks and scaffolds")
    p_plan.add_argument("--work-dir", type=Path, default=Path("/app/work"))
    p_plan.add_argument("--max-chars", type=int, default=5200)
    p_plan.add_argument("--max-units", type=int, default=18)
    p_plan.add_argument("--max-batches", type=int, default=18)
    p_plan.add_argument("--single-batch-max-units", type=int, default=30)
    p_plan.add_argument("--single-batch-max-chars", type=int, default=9000)
    p_plan.add_argument("--protect-tokens", action="store_true")
    p_plan.set_defaults(func=cmd_plan)

    p_aud = sub.add_parser("audit", help="Run deterministic translation quality audit")
    p_aud.add_argument("--work-dir", type=Path, default=Path("/app/work"))
    p_aud.add_argument("--translations-dir", type=Path, default=None)
    p_aud.add_argument("--strict", action="store_true")
    p_aud.set_defaults(func=cmd_audit)

    p_exp = sub.add_parser("export", help="Export bilingual alignment, glossary, checklist, and compact result.json")
    p_exp.add_argument("--work-dir", type=Path, default=Path("/app/work"))
    p_exp.add_argument("--output-dir", type=Path, default=Path("/app/output"))
    p_exp.add_argument("--translations-dir", type=Path, default=None)
    p_exp.add_argument("--prev-audit", type=Path, default=None)
    p_exp.add_argument("--prev-translations-dir", type=Path, default=None)
    p_exp.add_argument("--change-records", type=Path, default=None)
    p_exp.add_argument("--contract-values", type=Path, default=None)
    p_exp.add_argument("--export-docx", type=Path, default=None)
    p_exp.add_argument("--allow-partial", action="store_true")
    p_exp.add_argument("--strict", action="store_true")
    p_exp.set_defaults(func=cmd_export)

    p_st = sub.add_parser("status", help="Inspect current workflow state")
    p_st.add_argument("--work-dir", type=Path, default=Path("/app/work"))
    p_st.set_defaults(func=cmd_status)

    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
