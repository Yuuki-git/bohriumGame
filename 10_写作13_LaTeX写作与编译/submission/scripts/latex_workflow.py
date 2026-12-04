#!/usr/bin/env python3
"""Unified CLI orchestrator for the LaTeX Writing and Compilation Harbor Skill (V2)."""

import sys

sys.dont_write_bytecode = True

import argparse
import json
from pathlib import Path
from typing import Any, Dict, List, Optional

from audit_latex import audit_project
from autofix_latex import autofix_project
from case_bootstrap import bootstrap_case
from common import DEFAULT_INPUT_DIR, DEFAULT_OUTPUT_DIR, DEFAULT_WORK_DIR, read_json
from compile_latex import compile_project
from diagnose_latex import diagnose_project
from export_latex import export_deliverables
from inspect_project import inspect_project


def _load_overrides(path_arg: Optional[Path], json_arg: Optional[str]) -> Optional[Dict[str, Any]]:
    merged: Dict[str, Any] = {}
    if path_arg is not None:
        obj = read_json(path_arg)
        if isinstance(obj, dict):
            merged.update(obj)
    if json_arg:
        obj = json.loads(json_arg)
        if isinstance(obj, dict):
            merged.update(obj)
    return merged if merged else None


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        prog="latex_workflow.py",
        description="End-to-end workflow CLI for LaTeX Writing and Compilation (prepare | inspect | autofix | compile | diagnose | audit | export).",
    )
    sub = parser.add_subparsers(dest="subcommand", required=True)

    # 1. prepare
    p_prep = sub.add_parser("prepare", help="Bootstrap /input into /app/work, write early result.json, and inspect project DAG.")
    p_prep.add_argument("--input-dir", type=Path, default=DEFAULT_INPUT_DIR)
    p_prep.add_argument("--work-dir", type=Path, default=DEFAULT_WORK_DIR)
    p_prep.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    p_prep.add_argument("--baseline-compile", action="store_true", help="Also run an initial non-failing baseline compile + diagnose")
    p_prep.add_argument("--simulate-no-compiler", action="store_true")
    p_prep.add_argument("--force-reset", action="store_true")

    # 2. inspect
    p_insp = sub.add_parser("inspect", help="Analyze project DAG, engine/bib needs, CJK fonts, static hazards, and invariants.")
    p_insp.add_argument("--work-dir", type=Path, default=DEFAULT_WORK_DIR)
    p_insp.add_argument("--input-dir", type=Path, default=DEFAULT_INPUT_DIR)
    p_insp.add_argument("--main", type=str, default=None)
    p_insp.add_argument("--simulate-no-compiler", action="store_true")
    p_insp.add_argument("--refresh-baseline", action="store_true")

    # 3. autofix
    p_fix = sub.add_parser("autofix", help="Apply deterministic safe mechanical pre-flight fixes with unified-diff logging.")
    p_fix.add_argument("--work-dir", type=Path, default=DEFAULT_WORK_DIR)
    p_fix.add_argument("--input-dir", type=Path, default=DEFAULT_INPUT_DIR)
    p_fix.add_argument("--dry-run", action="store_true")
    p_fix.add_argument("--no-font-fix", action="store_true")
    p_fix.add_argument("--simulate-no-compiler", action="store_true")

    # 4. compile
    p_comp = sub.add_parser("compile", help="Run convergent multi-pass LaTeX build, PyMuPDF layout QA, and PNG preview rendering.")
    p_comp.add_argument("--work-dir", type=Path, default=DEFAULT_WORK_DIR)
    p_comp.add_argument("--input-dir", type=Path, default=DEFAULT_INPUT_DIR)
    p_comp.add_argument("--engine", choices=["auto", "pdflatex", "xelatex", "lualatex"], default="auto")
    p_comp.add_argument("--bib-tool", choices=["auto", "bibtex", "biber", "none"], default="auto")
    p_comp.add_argument("--main", type=str, default=None)
    p_comp.add_argument("--max-passes", type=int, default=5)
    p_comp.add_argument("--timeout", type=int, default=90)
    p_comp.add_argument("--dpi", type=int, default=150)
    p_comp.add_argument("--simulate-no-compiler", action="store_true")
    p_comp.add_argument("--allow-failure", action="store_true")

    # 5. diagnose
    p_diag = sub.add_parser("diagnose", help="Parse full .log/.blg + static AST + PDF QA and separate root causes from cascades.")
    p_diag.add_argument("--work-dir", type=Path, default=DEFAULT_WORK_DIR)
    p_diag.add_argument("--max-overfull-pt", type=float, default=15.0)

    # 6. audit
    p_aud = sub.add_parser("audit", help="Execute the 8-axis deterministic LaTeX verification gate.")
    p_aud.add_argument("--work-dir", type=Path, default=DEFAULT_WORK_DIR)
    p_aud.add_argument("--input-dir", type=Path, default=DEFAULT_INPUT_DIR)
    p_aud.add_argument("--output-dir", type=Path, default=None)
    p_aud.add_argument("--max-overfull-pt", type=float, default=15.0)
    p_aud.add_argument("--simulate-no-compiler", action="store_true")
    p_aud.add_argument("--strict", action="store_true")

    # 7. export
    p_exp = sub.add_parser("export", help="Export clean source tree, PDF, PNG previews, reproducibility files, and result.json.")
    p_exp.add_argument("--work-dir", type=Path, default=DEFAULT_WORK_DIR)
    p_exp.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    p_exp.add_argument("--input-dir", type=Path, default=DEFAULT_INPUT_DIR)
    p_exp.add_argument("--contract-values", type=Path, default=None)
    p_exp.add_argument("--contract-json", type=str, default=None)
    p_exp.add_argument("--simulate-no-compiler", action="store_true")
    p_exp.add_argument("--strict", action="store_true")
    p_exp.add_argument("--allow-partial", action="store_true")

    args = parser.parse_args(argv)

    if args.subcommand == "prepare":
        manifest = bootstrap_case(
            input_dir=args.input_dir,
            work_dir=args.work_dir,
            output_dir=args.output_dir,
            simulate_no_compiler=args.simulate_no_compiler,
            force_reset=args.force_reset,
        )
        info = inspect_project(
            work_dir=args.work_dir,
            input_dir=args.input_dir,
            simulate_no_compiler=args.simulate_no_compiler,
        )
        fplan = manifest["toolchain"]["fonts"].get("cjk_font_plan", {})
        print(
            f"[prepare] case_id={manifest['case_id']} mode={manifest['task_mode']} "
            f"main={info['main_tex']} engine={info['recommended_engine']} "
            f"bib={info['recommended_bib_tool']} static_hazards={info['static_hazard_count']} "
            f"ctex_fontset={fplan.get('recommended_ctex_fontset')}"
        )
        if args.baseline_compile and info["main_tex"]:
            bm = compile_project(
                work_dir=args.work_dir,
                input_dir=args.input_dir,
                simulate_no_compiler=args.simulate_no_compiler,
            )
            print(f"[prepare:baseline-compile] status={bm['status']} passes={bm['pass_count']}")
        return 0

    if args.subcommand == "inspect":
        info = inspect_project(
            work_dir=args.work_dir,
            input_dir=args.input_dir,
            explicit_main=args.main,
            simulate_no_compiler=args.simulate_no_compiler,
            refresh_baseline=args.refresh_baseline,
        )
        print(
            f"[inspect] main={info['main_tex']} engine={info['recommended_engine']} "
            f"bib={info['recommended_bib_tool']} static_hazards={info['static_hazard_count']}"
        )
        for h in info["static_hazards"][:12]:
            print(f"  - [{h['code']}] {h['file']}:{h['line']} :: {h['message']}")
        return 0

    if args.subcommand == "autofix":
        rep = autofix_project(
            work_dir=args.work_dir,
            input_dir=args.input_dir,
            dry_run=args.dry_run,
            allow_font_fix=not args.no_font_fix,
            simulate_no_compiler=args.simulate_no_compiler,
        )
        print(
            f"[autofix] dry_run={rep['dry_run']} fixes={rep['total_fixes']} "
            f"modified_files={len(rep['modified_files'])} remaining_static_hazards={rep['remaining_static_hazard_count']}"
        )
        for fx in rep["fixes"][:15]:
            print(f"  - [{fx['rule_id']}] {fx['file']}:{fx['line']} :: {fx['before']} -> {fx['after']}")
        return 0

    if args.subcommand == "compile":
        bm = compile_project(
            work_dir=args.work_dir,
            input_dir=args.input_dir,
            engine=args.engine,
            bib_tool=args.bib_tool,
            explicit_main=args.main,
            max_passes=args.max_passes,
            timeout_sec=args.timeout,
            dpi=args.dpi,
            simulate_no_compiler=args.simulate_no_compiler,
        )
        pdf_info = bm.get("pdf_inspection", {})
        lqa = pdf_info.get("layout_qa", {})
        print(
            f"[compile] status={bm['status']} engine={bm['engine']} bib={bm['bib_tool']} "
            f"passes={bm['pass_count']} converged={bm['converged']} "
            f"pdf_pages={pdf_info.get('page_count', 0)} previews={len(pdf_info.get('rendered_previews', []))} "
            f"layout_qa_passed={lqa.get('passed', False)}"
        )
        if args.allow_failure:
            return 0
        if bm["status"] == "compiler_unavailable":
            return 2
        return 0 if bm["status"] == "compiled" else 1

    if args.subcommand == "diagnose":
        rep = diagnose_project(work_dir=args.work_dir, max_overfull_pt=args.max_overfull_pt)
        s = rep["summary"]
        print(
            f"[diagnose] primary_errors={s['primary_error_count']} warnings={s['primary_warning_count']} "
            f"cascades={s['cascade_count']} undef_refs={s['undefined_ref_count']} undef_cites={s['undefined_cite_count']} "
            f"missing_chars={s.get('missing_char_count', 0)}"
        )
        for d in rep["primary_diagnostics"][:15]:
            print(f"  - [{d['id']}][{d['code']}][{d['severity']}] {d['file']}:{d['line']} :: {d['message']}")
            print(f"      Fix: {d['suggested_fix']}")
        return 0

    if args.subcommand == "audit":
        rep = audit_project(
            work_dir=args.work_dir,
            input_dir=args.input_dir,
            output_dir=args.output_dir,
            max_overfull_pt=args.max_overfull_pt,
            simulate_no_compiler=args.simulate_no_compiler,
        )
        print(f"[audit] overall_passed={rep['overall_passed']} ({rep['passed_axes']}/{rep['total_axes']} axes)")
        for ax in rep["axes"]:
            mark = "PASS" if ax["passed"] else "FAIL"
            print(f"  [{mark}] {ax['axis']}")
            for viol in ax["violations"][:5]:
                print(f"      ! {viol}")
        return 1 if (args.strict and not rep["overall_passed"]) else 0

    if args.subcommand == "export":
        overrides = _load_overrides(args.contract_values, args.contract_json)
        res = export_deliverables(
            work_dir=args.work_dir,
            output_dir=args.output_dir,
            input_dir=args.input_dir,
            strict=args.strict,
            allow_partial=args.allow_partial,
            simulate_no_compiler=args.simulate_no_compiler,
            contract_values=overrides,
        )
        oci = res.get("verification", {}).get("output_contract_integrity", {})
        leak_count = int(oci.get("leak_count", 0))
        leaks = oci.get("unresolved_placeholders", [])
        print(
            f"[export] case_id={res['case_id']} status={res['status']} case_status={res.get('case_status', res['status'])} "
            f"audit={res['audit_summary']['passed_axes']}/{res['audit_summary']['total_axes']} "
            f"contract_leaks={leak_count} pdf={res['deliverables']['compiled_pdf']}"
        )
        if args.strict and not args.allow_partial and (not res["audit_summary"]["overall_passed"] or leak_count > 0):
            print(
                f"[export:strict] Failed: audit_passed={res['audit_summary']['overall_passed']}, "
                f"contract_leaks={leaks}",
                file=sys.stderr,
            )
            return 1
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
