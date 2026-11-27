#!/usr/bin/env python3
"""Unified CLI orchestrator for the academic-language-polishing Harbor skill.

Subcommands:
  prepare    - Bootstrap case inputs, detect genre/glossary, segment manuscript, scaffold bounded batches, write early partial result.json
  lock-terms - Merge supplied glossary + mined terms/acronyms, flag internal conflicts, emit terminology_locked.json
  audit      - Run deterministic 8-axis polishing audit (--strict exits 1 on any CRITICAL/ERROR)
  export     - Reassemble clean manuscript in original format + sentence change log + confirmation checklist + Harbor result.json
  status     - Report current batch completion and audit state
"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse
from pathlib import Path
from typing import List, Optional

from audit_polishing import audit_polishing
from case_bootstrap import bootstrap_case
from common import read_json
from export_polished import export_polished
from lock_terminology import lock_terminology
from segment_manuscript import segment_manuscript


def cmd_prepare(args: argparse.Namespace) -> int:
    manifest = bootstrap_case(args.input_dir, args.work_dir, args.output_dir)
    units = segment_manuscript(
        args.work_dir,
        max_sents_per_batch=args.max_sents_per_batch,
        max_chars_per_batch=args.max_chars_per_batch,
    )
    locked = lock_terminology(args.work_dir, args.overrides)
    st = units["stats"]
    print(
        f"[prepare] READY case_id={manifest['case_id']} format={manifest['primary_manuscript']['format']} "
        f"genre={manifest['target_genre']} mode={manifest['polishing_mode']} "
        f"sentences={st['total_sentences']} batches={st['total_batches']} "
        f"locked_terms={len(locked['terms'])} locked_acronyms={len(locked['acronyms'])} "
        f"conflicts={len(locked['conflicts'])}"
    )
    return 0


def cmd_lock_terms(args: argparse.Namespace) -> int:
    locked = lock_terminology(args.work_dir, args.overrides)
    print(
        f"[lock-terms] case_id={locked['case_id']} spelling={locked['spelling_standard']} "
        f"terms={len(locked['terms'])} acronyms={len(locked['acronyms'])} conflicts={len(locked['conflicts'])}"
    )
    return 0


def cmd_audit(args: argparse.Namespace) -> int:
    report = audit_polishing(args.work_dir, args.polished_file)
    s = report["summary"]
    print(
        f"[audit] status={'PASS' if report['passed'] else 'FAIL'} "
        f"covered={s['covered_sentences']}/{s['total_sentences']} "
        f"critical={s['critical_count']} error={s['error_count']} warning={s['warning_count']} "
        f"mean_edit_ratio={s['mean_edit_ratio']:.3f}"
    )
    if args.strict and not report["passed"]:
        return 1
    return 0


def cmd_export(args: argparse.Namespace) -> int:
    res = export_polished(args.work_dir, args.output_dir, args.polished_file, args.allow_partial)
    print(
        f"[export] case_id={res['case_id']} status={res['status']} "
        f"manuscript={res['deliverables']['polished_manuscript']} "
        f"audit_passed={res['audit_summary']['passed']}"
    )
    return 0


def cmd_status(args: argparse.Namespace) -> int:
    work_dir: Path = args.work_dir
    if not (work_dir / "manifest.json").is_file():
        print("[status] Not prepared yet (manifest.json missing).")
        return 0
    manifest = read_json(work_dir / "manifest.json")
    units = read_json(work_dir / "manuscript_units.json") if (work_dir / "manuscript_units.json").is_file() else {}
    plan = units.get("batch_plan", [])
    done_batches = [b["batch_id"] for b in plan if Path(b["polished_path"]).is_file()]
    pending_batches = [b["batch_id"] for b in plan if not Path(b["polished_path"]).is_file()]
    audit_state = "not_run"
    if (work_dir / "audit_report.json").is_file():
        aud = read_json(work_dir / "audit_report.json")
        audit_state = "PASS" if aud.get("passed") else f"FAIL (C={aud['summary']['critical_count']}, E={aud['summary']['error_count']})"
    print(
        f"[status] case_id={manifest['case_id']} genre={manifest['target_genre']} "
        f"batches_done={len(done_batches)}/{len(plan)} pending={pending_batches} audit={audit_state}"
    )
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="polish_workflow.py", description="Academic Language Polishing workflow CLI.")
    sub = parser.add_subparsers(dest="command", required=True)

    p_prep = sub.add_parser("prepare", help="Bootstrap, segment, diagnose, scaffold batches, and pre-lock terminology.")
    p_prep.add_argument("--input-dir", default="/input", type=Path)
    p_prep.add_argument("--work-dir", default="/app/work", type=Path)
    p_prep.add_argument("--output-dir", default="/app/output", type=Path)
    p_prep.add_argument("--overrides", default=None, type=Path)
    p_prep.add_argument("--max-sents-per-batch", default=25, type=int)
    p_prep.add_argument("--max-chars-per-batch", default=4500, type=int)
    p_prep.set_defaults(func=cmd_prepare)

    p_lock = sub.add_parser("lock-terms", help="Rebuild/update locked terminology & acronym registry.")
    p_lock.add_argument("--work-dir", default="/app/work", type=Path)
    p_lock.add_argument("--overrides", default=None, type=Path)
    p_lock.set_defaults(func=cmd_lock_terms)

    p_aud = sub.add_parser("audit", help="Run deterministic 8-axis polishing audit.")
    p_aud.add_argument("--work-dir", default="/app/work", type=Path)
    p_aud.add_argument("--polished-file", default=None, type=Path)
    p_aud.add_argument("--strict", action="store_true")
    p_aud.set_defaults(func=cmd_audit)

    p_exp = sub.add_parser("export", help="Export clean polished manuscript, change ledger, and Harbor result.json.")
    p_exp.add_argument("--work-dir", default="/app/work", type=Path)
    p_exp.add_argument("--output-dir", default="/app/output", type=Path)
    p_exp.add_argument("--polished-file", default=None, type=Path)
    p_exp.add_argument("--allow-partial", action="store_true")
    p_exp.set_defaults(func=cmd_export)

    p_st = sub.add_parser("status", help="Display current workflow progress.")
    p_st.add_argument("--work-dir", default="/app/work", type=Path)
    p_st.set_defaults(func=cmd_status)

    return parser


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
