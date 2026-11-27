#!/usr/bin/env python3
"""Unified CLI orchestrator for the LaTeX Writing and Compilation Harbor Skill."""

import sys

sys.dont_write_bytecode = True

import argparse
from pathlib import Path
from typing import List, Optional

from audit_latex import audit_project
from case_bootstrap import bootstrap_case
from common import DEFAULT_INPUT_DIR, DEFAULT_OUTPUT_DIR, DEFAULT_WORK_DIR
from compile_latex import compile_project
from diagnose_latex import diagnose_project
from export_latex import export_deliverables
from inspect_project import inspect_project


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        prog="latex_workflow.py",
        description="End-to-end workflow CLI for LaTeX Writing and Compilation (prepare | inspect | compile | diagnose | audit | export).",
    )
    sub = parser.add_subparsers(dest="subcommand", required=True)

    # 1. prepare (bootstrap + initial inspect + optional baseline compile)
    p_prep = sub.add_parser("prepare", help="Bootstrap /input into /app/work, write early result.json, and inspect project DAG.")
    p_prep.add_argument("--input-dir", type=Path, default=DEFAULT_INPUT_DIR)
    p_prep.add_argument("--work-dir", type=Path, default=DEFAULT_WORK_DIR)
    p_prep.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    p_prep.add_argument("--baseline-compile", action="store_true", help="Also run an initial non-failing baseline compile + diagnose")
    p_prep.add_argument("--simulate-no-compiler", action="store_true")
    p_prep.add_argument("--force-reset", action="store_true")

    # 2. inspect
    p_insp = sub.add_parser("inspect", help="Analyze project DAG, engine/bib needs, static hazards, and invariants.")
    p_insp.add_argument("--work-dir", type=Path, default=DEFAULT_WORK_DIR)
    p_insp.add_argument("--input-dir", type=Path, default=DEFAULT_INPUT_DIR)
    p_insp.add_argument("--main", type=str, default=None)
    p_insp.add_argument("--simulate-no-compiler", action="store_true")
    p_insp.add_argument("--refresh-baseline", action="store_true")

    # 3. compile
    p_comp = sub.add_parser("compile", help="Run convergent multi-pass LaTeX build, PDF inspection, and PNG preview rendering.")
    p_comp.add_argument("--work-dir", type=Path, default=DEFAULT_WORK_DIR)
    p_comp.add_argument("--input-dir", type=Path, default=DEFAULT_INPUT_DIR)
    p_comp.add_argument("--engine", choices=["auto", "pdflatex", "xelatex", "lualatex"], default="auto")
    p_comp.add_argument("--bib-tool", choices=["auto", "bibtex", "biber", "none"], default="auto")
    p_comp.add_argument("--main", type=str, default=None)
    p_comp.add_argument("--max-passes", type=int, default=4)
    p_comp.add_argument("--timeout", type=int, default=90)
    p_comp.add_argument("--dpi", type=int, default=150)
    p_comp.add_argument("--simulate-no-compiler", action="store_true")
    p_comp.add_argument("--allow-failure", action="store_true")

    # 4. diagnose
    p_diag = sub.add_parser("diagnose", help="Parse full .log/.blg + static AST and separate primary root causes from cascades.")
    p_diag.add_argument("--work-dir", type=Path, default=DEFAULT_WORK_DIR)
    p_diag.add_argument("--max-overfull-pt", type=float, default=15.0)

    # 5. audit
    p_aud = sub.add_parser("audit", help="Execute the 8-axis deterministic LaTeX verification gate.")
    p_aud.add_argument("--work-dir", type=Path, default=DEFAULT_WORK_DIR)
    p_aud.add_argument("--input-dir", type=Path, default=DEFAULT_INPUT_DIR)
    p_aud.add_argument("--output-dir", type=Path, default=None)
    p_aud.add_argument("--max-overfull-pt", type=float, default=15.0)
    p_aud.add_argument("--simulate-no-compiler", action="store_true")
    p_aud.add_argument("--strict", action="store_true")

    # 6. export
    p_exp = sub.add_parser("export", help="Export clean source tree, PDF, PNG previews, reproducibility files, and result.json.")
    p_exp.add_argument("--work-dir", type=Path, default=DEFAULT_WORK_DIR)
    p_exp.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    p_exp.add_argument("--input-dir", type=Path, default=DEFAULT_INPUT_DIR)
    p_exp.add_argument("--simulate-no-compiler", action="store_true")
    p_exp.add_argument("--strict", action="store_true")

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
        print(
            f"[prepare] case_id={manifest['case_id']} mode={manifest['task_mode']} "
            f"main={info['main_tex']} engine={info['recommended_engine']} "
            f"bib={info['recommended_bib_tool']} static_hazards={info['static_hazard_count']}"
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
        print(
            f"[compile] status={bm['status']} engine={bm['engine']} bib={bm['bib_tool']} "
            f"passes={bm['pass_count']} converged={bm['converged']} "
            f"pdf_pages={pdf_info.get('page_count', 0)} previews={len(pdf_info.get('rendered_previews', []))}"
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
            f"cascades={s['cascade_count']} undef_refs={s['undefined_ref_count']} undef_cites={s['undefined_cite_count']}"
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
        res = export_deliverables(
            work_dir=args.work_dir,
            output_dir=args.output_dir,
            input_dir=args.input_dir,
            strict=args.strict,
            simulate_no_compiler=args.simulate_no_compiler,
        )
        print(
            f"[export] case_id={res['case_id']} status={res['status']} "
            f"audit={res['audit_summary']['passed_axes']}/{res['audit_summary']['total_axes']} "
            f"pdf={res['deliverables']['compiled_pdf']}"
        )
        return 1 if (args.strict and not res["audit_summary"]["overall_passed"]) else 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
