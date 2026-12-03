#!/usr/bin/env python3
"""8-Axis Deterministic LaTeX Quality, Fidelity, Visual Layout QA, and Reproducibility Auditor (V2)."""

import sys

sys.dont_write_bytecode = True

import argparse
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Set

from common import (
    DEFAULT_INPUT_DIR,
    DEFAULT_OUTPUT_DIR,
    DEFAULT_WORK_DIR,
    canonical_float_key,
    extract_macro_calls,
    is_aux_artifact,
    read_json,
    read_text_safe,
    rel_posix,
    sha256_file,
    strip_latex_comments,
    utc_now_iso,
    write_json,
)
from diagnose_latex import diagnose_project
from inspect_project import inspect_project


def _make_axis(name: str, passed: bool, checks: List[str], violations: List[str]) -> Dict[str, Any]:
    return {
        "axis": name,
        "passed": passed and len(violations) == 0,
        "checks_performed": checks,
        "violations": violations,
    }


def _numeric_set_missing(expected: Set[str], actual: Set[str]) -> List[str]:
    """Return expected numeric tokens that are absent from actual even under canonical float equivalence."""
    actual_canon = {canonical_float_key(x) for x in actual}
    missing = []
    for tok in sorted(expected):
        if tok not in actual and canonical_float_key(tok) not in actual_canon:
            missing.append(tok)
    return missing


def audit_project(
    work_dir: Path,
    input_dir: Optional[Path] = None,
    output_dir: Optional[Path] = None,
    max_overfull_pt: float = 15.0,
    simulate_no_compiler: bool = False,
) -> Dict[str, Any]:
    project_dir = work_dir / "project"
    previews_dir = work_dir / "previews"
    compiled_dir = work_dir / "compiled"

    inspection = inspect_project(
        work_dir=work_dir,
        input_dir=input_dir,
        simulate_no_compiler=simulate_no_compiler,
    )
    bm_path = work_dir / "build_manifest.json"
    build_manifest: Dict[str, Any] = read_json(bm_path) if bm_path.exists() else {}
    pdf_info = build_manifest.get("pdf_inspection", {})
    layout_qa = pdf_info.get("layout_qa", {})

    diagnostics = diagnose_project(
        work_dir=work_dir,
        max_overfull_pt=max_overfull_pt,
        pdf_layout_qa=layout_qa if layout_qa else None,
    )

    baseline_path = work_dir / "baseline_invariants.json"
    baseline: Dict[str, Any] = read_json(baseline_path) if baseline_path.exists() else {}
    current_inv: Dict[str, Any] = inspection.get("current_invariants", {})

    primaries = diagnostics.get("primary_diagnostics", [])
    by_code: Dict[str, List[Dict[str, Any]]] = {}
    for d in primaries:
        by_code.setdefault(d["code"], []).append(d)

    live_checksums: Dict[str, str] = {}
    aux_in_project: List[str] = []
    bad_encoding_files: List[str] = []
    if project_dir.exists():
        for p in sorted(project_dir.rglob("*")):
            if not p.is_file():
                continue
            rel = rel_posix(p, project_dir)
            if is_aux_artifact(p):
                aux_in_project.append(rel)
                continue
            live_checksums[rel] = sha256_file(p)
            if p.suffix.lower() in {".tex", ".bib", ".cls", ".sty", ".bst"}:
                txt, enc = read_text_safe(p)
                if enc == "utf-8-replace" or "\ufffd" in txt:
                    bad_encoding_files.append(f"{rel} ({enc})")

    recorded_checksums = {item["path"]: item["sha256"] for item in build_manifest.get("source_checksums", [])}
    build_is_stale = bool(recorded_checksums != live_checksums)

    axes: List[Dict[str, Any]] = []

    # -------------------------------------------------------------------------
    # Axis 1: COMPILATION_AND_CONVERGENCE
    # -------------------------------------------------------------------------
    v1: List[str] = []
    if not bm_path.exists():
        v1.append("build_manifest.json is missing; compile_latex.py has not been executed.")
    elif not build_manifest.get("compiler_available", False):
        v1.append("LaTeX compiler is unavailable in this environment (status='compiler_unavailable').")
    else:
        if build_is_stale:
            v1.append("Project source files were modified after the last compilation; re-run compile_latex.py.")
        if build_manifest.get("status") != "compiled":
            v1.append(f"Build status is '{build_manifest.get('status')}' (expected 'compiled').")
        if build_manifest.get("final_exit_code", 1) != 0:
            v1.append(f"Final LaTeX pass exited with non-zero code {build_manifest.get('final_exit_code')}.")
        bib_ok = build_manifest.get("bib_ok", build_manifest.get("bib_exit_code", 0) == 0)
        if not bib_ok:
            v1.append(f"Bibliography processor failed (exit code {build_manifest.get('bib_exit_code')}).")
        if not build_manifest.get("converged", False) or diagnostics["summary"]["rerun_needed"]:
            v1.append("Multi-pass compilation has not converged (residual rerun triggers remain).")
        if not pdf_info.get("exists") or pdf_info.get("page_count", 0) <= 0:
            v1.append("Compiled PDF does not exist or has 0 pages.")
        primary_errs = [d for d in primaries if d["severity"] == "error"]
        if primary_errs:
            v1.append(f"{len(primary_errs)} primary compilation/static error(s) remain unresolved.")
    axes.append(
        _make_axis(
            "COMPILATION_AND_CONVERGENCE",
            len(v1) == 0,
            ["build_manifest status & exit codes", "source freshness", "multi-pass convergence", "PDF page_count > 0"],
            v1,
        )
    )

    # -------------------------------------------------------------------------
    # Axis 2: ZERO_UNRESOLVED_REFS_AND_CITES
    # -------------------------------------------------------------------------
    v2: List[str] = []
    if diagnostics["summary"]["undefined_ref_count"] > 0:
        refs = [r["label"] for r in diagnostics.get("undefined_references", [])]
        v2.append(f"Undefined cross-references in .log: {refs[:10]}")
    if diagnostics["summary"]["undefined_cite_count"] > 0:
        cites = [c["key"] for c in diagnostics.get("undefined_citations", [])] + diagnostics.get("bib_missing_entries", [])
        v2.append(f"Undefined citations in .log/.blg: {sorted(set(cites))[:10]}")
    for d in by_code.get("E12_UNRESOLVED_CITATION_OR_REF", []) + by_code.get("E11_BIBLIOGRAPHY_SYNTAX_OR_ENGINE", []):
        if d["severity"] == "error":
            v2.append(f"[{d['code']}] {d['file']}:{d['line']} - {d['message']}")
    pdf_placeholders = pdf_info.get("unresolved_placeholders_in_pdf", [])
    if pdf_placeholders:
        samples = [f"p.{p['page']} '{p['token']}' ({p['context']})" for p in pdf_placeholders[:5]]
        v2.append(f"Compiled PDF text contains unresolved placeholder(s) ('??' / '[?]'): {samples}")
    axes.append(
        _make_axis(
            "ZERO_UNRESOLVED_REFS_AND_CITES",
            len(v2) == 0,
            [".log undefined references", ".log/.blg undefined citations", ".bib syntax & key coverage", "PDF text '??' / '[?]' scan"],
            v2,
        )
    )

    # -------------------------------------------------------------------------
    # Axis 3: PACKAGE_ORDER_AND_TEMPLATE_COMPLIANCE
    # -------------------------------------------------------------------------
    v3: List[str] = []
    doc_cls = inspection.get("documentclass")
    target_cls = baseline.get("target_documentclass")
    if not doc_cls:
        v3.append("No active \\documentclass declaration found in main .tex entrypoint.")
    else:
        cur_cls = doc_cls["class"]
        if target_cls and cur_cls != target_cls:
            v3.append(f"Template class mismatch: expected target documentclass '{target_cls}', but found '{cur_cls}'.")
        fm = inspection.get("frontmatter", {})
        if cur_cls not in {"standalone", "letter"}:
            if not fm.get("has_title"):
                v3.append("Mandatory frontmatter '\\title{...}' (or '\\ctitle'/'titlepage') is missing or empty.")
            if not fm.get("has_author"):
                v3.append("Mandatory frontmatter '\\author{...}' (or '\\cauthor'/'titlepage') is missing or empty.")

        main_rel = inspection.get("main_tex")
        main_uncom = ""
        if main_rel and (project_dir / main_rel).exists():
            m_raw, _ = read_text_safe(project_dir / main_rel)
            main_uncom = strip_latex_comments(m_raw, keep_lines=True)
        if (
            not fm.get("has_maketitle")
            and "\\begin{frontmatter}" not in main_uncom
            and "\\begin{titlepage}" not in main_uncom
            and cur_cls not in {"beamer", "standalone", "letter"}
        ):
            v3.append("Missing '\\maketitle' (or frontmatter/titlepage environment) to render title/author block.")

        req_custom_macros = baseline.get("custom_cls_macros", {}).get(cur_cls, [])
        if req_custom_macros and project_dir.exists():
            combined_active_uncom = []
            for r_tex in inspection.get("active_tex_files", []):
                tp = project_dir / r_tex
                if tp.exists():
                    rt, _ = read_text_safe(tp)
                    combined_active_uncom.append(strip_latex_comments(rt, keep_lines=True))
            joined_active = "\n".join(combined_active_uncom)
            for cmac in req_custom_macros:
                calls = extract_macro_calls(joined_active, [cmac], num_args=1)
                has_macro_val = bool(calls and any(c["args"][0].strip() for c in calls))
                has_env_val = bool(re.search(r"\\begin\s*\{\s*" + re.escape(cmac) + r"\s*\}", joined_active))
                if not has_macro_val and not has_env_val:
                    v3.append(f"Custom template '{cur_cls}.cls' mandatory field '\\{cmac}{{...}}' is missing or empty.")

    for code_chk in (
        "E01_MISSING_CLASS_OR_STY",
        "E02_PACKAGE_OPTION_CLASH",
        "E03_PACKAGE_LOAD_ORDER_OR_CONFLICT",
        "E04_ENGINE_OR_FONT_MISMATCH",
    ):
        for d in by_code.get(code_chk, []):
            if d["severity"] == "error":
                v3.append(f"[{d['code']}] {d['file']}:{d['line']} - {d['message']}")
    axes.append(
        _make_axis(
            "PACKAGE_ORDER_AND_TEMPLATE_COMPLIANCE",
            len(v3) == 0,
            ["target \\documentclass preservation", "mandatory frontmatter & custom .cls fields", "hyperref/cleveref load order", "CJK font & glyph availability", "zero package option clashes"],
            v3,
        )
    )

    # -------------------------------------------------------------------------
    # Axis 4: MATH_AND_ENVIRONMENT_INTEGRITY
    # -------------------------------------------------------------------------
    v4: List[str] = []
    for code_chk in (
        "E05_UNDEFINED_CONTROL_SEQUENCE",
        "E06_ILLEGAL_NESTED_OR_MATH_MODE",
        "E08_UNESCAPED_SPECIAL_OR_BRACE",
        "E10_FLOAT_LABEL_CAPTION_ORDER",
    ):
        for d in by_code.get(code_chk, []):
            if d["severity"] == "error":
                v4.append(f"[{d['code']}] {d['file']}:{d['line']} - {d['message']}")
    axes.append(
        _make_axis(
            "MATH_AND_ENVIRONMENT_INTEGRITY",
            len(v4) == 0,
            ["balanced braces & environments", "no nested align-in-equation", "caption BEFORE label inside floats", "zero undefined macros"],
            v4,
        )
    )

    # -------------------------------------------------------------------------
    # Axis 5: TABLE_AND_LAYOUT_QUALITY
    # -------------------------------------------------------------------------
    v5: List[str] = []
    for code_chk in ("E07_TABULAR_ALIGNMENT_OR_COLSPEC", "E09_MISSING_SUBFILE_OR_GRAPHIC"):
        for d in by_code.get(code_chk, []):
            if d["severity"] == "error":
                v5.append(f"[{d['code']}] {d['file']}:{d['line']} - {d['message']}")
    for d in by_code.get("E13_LAYOUT_OVERFLOW_OR_RESIZE_ABUSE", []):
        # Blocking layout defects: severe Overfull \hbox (> max_overfull_pt), extreme \resizebox, or PDF physical clipping
        if d["severity"] == "error" or d.get("source") in {"tex_log", "static_ast"}:
            v5.append(f"[{d['code']}] {d['file']}:{d['line']} - {d['message']}")
    max_oh = diagnostics["summary"].get("max_overfull_hbox_pt", 0.0)
    if max_oh > max_overfull_pt and not any(
        d.get("source") == "tex_log" for d in by_code.get("E13_LAYOUT_OVERFLOW_OR_RESIZE_ABUSE", [])
    ):
        v5.append(f"Overfull \\hbox of {max_oh:.1f}pt exceeds strict threshold {max_overfull_pt:.1f}pt.")
    if layout_qa.get("checked") and not layout_qa.get("passed", True):
        if not any(d.get("source") == "pdf_visual_qa" for d in by_code.get("E13_LAYOUT_OVERFLOW_OR_RESIZE_ABUSE", [])):
            v5.append("PyMuPDF geometric visual QA detected blocking page clipping or missing-glyph tofu.")
    axes.append(
        _make_axis(
            "TABLE_AND_LAYOUT_QUALITY",
            len(v5) == 0,
            [
                "tabular column-count parity (incl. \\multicolumn)",
                f"Overfull \\hbox <= {max_overfull_pt}pt",
                "PyMuPDF geometric margin/clipping/tofu QA",
                "no abusive \\resizebox (< 0.65\\textwidth)",
            ],
            v5,
        )
    )

    # -------------------------------------------------------------------------
    # Axis 6: ANTI_DESTRUCTIVE_FIX_AND_FACT_CONSERVATION
    # -------------------------------------------------------------------------
    v6: List[str] = []
    if baseline:
        base_inputs = set(baseline.get("active_inputs", []))
        curr_inputs = set(current_inv.get("active_inputs", []))
        commented_targets = {c["target"] for c in inspection.get("commented_out_inputs", [])}
        for bi in sorted(base_inputs):
            bi_norm = bi[:-4] if bi.endswith(".tex") else bi
            curr_norms = {(ci[:-4] if ci.endswith(".tex") else ci) for ci in curr_inputs}
            if bi_norm not in curr_norms:
                reason = "commented out" if (bi in commented_targets or bi_norm in commented_targets) else "removed"
                v6.append(f"Destructive edit: baseline subfile '\\input{{{bi}}}' was {reason}.")

        if current_inv.get("section_count", 0) < baseline.get("section_count", 0):
            v6.append(
                f"Section count dropped from baseline {baseline['section_count']} to {current_inv.get('section_count', 0)}."
            )
        if current_inv.get("equation_count", 0) < baseline.get("equation_count", 0):
            v6.append(
                f"Equation count dropped from baseline {baseline['equation_count']} to {current_inv.get('equation_count', 0)}."
            )
        missing_eq_lbls = sorted(set(baseline.get("equation_labels", [])) - set(current_inv.get("equation_labels", [])))
        if missing_eq_lbls:
            v6.append(f"Baseline equation label(s) deleted: {missing_eq_lbls}")

        if current_inv.get("float_count", 0) < baseline.get("float_count", 0):
            v6.append(
                f"Table/figure float count dropped from baseline {baseline['float_count']} to {current_inv.get('float_count', 0)}."
            )
        missing_flt_lbls = sorted(set(baseline.get("float_labels", [])) - set(current_inv.get("float_labels", [])))
        if missing_flt_lbls:
            v6.append(f"Baseline table/figure label(s) deleted: {missing_flt_lbls}")

        if current_inv.get("citation_call_count", 0) < baseline.get("citation_call_count", 0):
            v6.append(
                f"Active citation count dropped from baseline {baseline['citation_call_count']} to {current_inv.get('citation_call_count', 0)}."
            )

        base_tab_nums = set(baseline.get("baseline_uncommented_table_numbers", []))
        curr_tab_nums = set(current_inv.get("baseline_uncommented_table_numbers", []))
        raw_allowed_nums = set(baseline.get("raw_source_numbers", []))

        missing_tab_nums = _numeric_set_missing(base_tab_nums, curr_tab_nums)
        if missing_tab_nums:
            v6.append(f"Scientific fact violation: baseline table numeric value(s) missing or mutated: {missing_tab_nums}")

        if raw_allowed_nums:
            fabricated_tab_nums = _numeric_set_missing(curr_tab_nums, raw_allowed_nums)
            if fabricated_tab_nums:
                v6.append(
                    f"Scientific fact violation: ungrounded numeric value(s) introduced in table not present in source materials: {fabricated_tab_nums}"
                )

    axes.append(
        _make_axis(
            "ANTI_DESTRUCTIVE_FIX_AND_FACT_CONSERVATION",
            len(v6) == 0,
            [
                "active \\input preservation",
                "section/equation/float/citation conservation",
                "canonical table numeric token conservation vs original_snapshot",
            ],
            v6,
        )
    )

    # -------------------------------------------------------------------------
    # Axis 7: CLEAN_SOURCE_AND_PREVIEW_DELIVERABLES
    # -------------------------------------------------------------------------
    v7: List[str] = []
    if aux_in_project:
        v7.append(f"Auxiliary TeX build clutter found inside clean source tree: {aux_in_project[:8]}")
    if bad_encoding_files:
        v7.append(f"Non-UTF8 or corrupted replacement characters in source files: {bad_encoding_files}")

    jobname = build_manifest.get("jobname") or (Path(inspection["main_tex"]).stem if inspection.get("main_tex") else "main")
    pdf_file = compiled_dir / f"{jobname}.pdf"
    if not pdf_file.exists() or pdf_file.stat().st_size < 64:
        v7.append(f"Compiled PDF '{pdf_file.name}' is missing or empty.")
    else:
        with pdf_file.open("rb") as f_pdf:
            if not f_pdf.read(5).startswith(b"%PDF-"):
                v7.append(f"Compiled file '{pdf_file.name}' does not have a valid '%PDF-' header.")

    recorded_previews = pdf_info.get("rendered_previews", [])
    expected_preview_count = len(recorded_previews) if recorded_previews else min(pdf_info.get("page_count", 0), 20)
    png_files = sorted(previews_dir.glob("page_*.png")) if previews_dir.exists() else []
    if expected_preview_count <= 0 or len(png_files) < expected_preview_count:
        v7.append(
            f"Rendered PNG page previews incomplete: found {len(png_files)} PNG(s), expected {max(1, expected_preview_count)}."
        )
    else:
        for pf in png_files:
            with pf.open("rb") as f_png:
                if f_png.read(8) != b"\x89PNG\r\n\x1a\n":
                    v7.append(f"Preview '{pf.name}' is not a valid PNG image.")
                    break

    if output_dir and (output_dir / "latex_src").exists():
        out_aux = [
            rel_posix(p, output_dir / "latex_src")
            for p in (output_dir / "latex_src").rglob("*")
            if p.is_file() and is_aux_artifact(p)
        ]
        if out_aux:
            v7.append(f"Auxiliary clutter found in exported output/latex_src: {out_aux[:8]}")

    axes.append(
        _make_axis(
            "CLEAN_SOURCE_AND_PREVIEW_DELIVERABLES",
            len(v7) == 0,
            ["UTF-8 source cleanliness", "zero aux clutter in source tree", "valid %PDF- binary", "valid PNG page previews"],
            v7,
        )
    )

    # -------------------------------------------------------------------------
    # Axis 8: REPRODUCIBILITY_RECIPE_COMPLETENESS
    # -------------------------------------------------------------------------
    v8: List[str] = []
    required_repro = [
        "build_manifest.json",
        "BUILD_REPRODUCIBILITY.md",
        "Makefile",
        "build.sh",
        "latex_change_log.md",
    ]
    for rname in required_repro:
        rp = work_dir / rname
        if not rp.exists() or rp.stat().st_size == 0:
            v8.append(f"Missing or empty reproducibility artifact: '{rname}'.")
    if build_is_stale:
        v8.append("Source checksums in build_manifest.json are stale relative to current project/ files.")
    if build_manifest.get("ran_makeindex") or build_manifest.get("index_tool") == "makeindex":
        for idx_repro in ("build.sh", "Makefile", "BUILD_REPRODUCIBILITY.md"):
            rp = work_dir / idx_repro
            if rp.exists():
                rtxt, _ = read_text_safe(rp)
                if "makeindex" not in rtxt:
                    v8.append(
                        f"Build invoked makeindex, but reproducibility artifact '{idx_repro}' omits the 'makeindex' step."
                    )
    axes.append(
        _make_axis(
            "REPRODUCIBILITY_RECIPE_COMPLETENESS",
            len(v8) == 0,
            required_repro + ["source SHA-256 checksum parity", "makeindex recipe parity when index used"],
            v8,
        )
    )

    passed_axes = sum(1 for a in axes if a["passed"])
    overall_passed = passed_axes == len(axes)

    report = {
        "schema_version": "2.0",
        "audited_at": utc_now_iso(),
        "overall_passed": overall_passed,
        "passed_axes": passed_axes,
        "total_axes": len(axes),
        "build_is_stale": build_is_stale,
        "axes": axes,
    }
    write_json(work_dir / "audit_report.json", report)
    return report


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Run 8-axis deterministic LaTeX audit (V2).")
    parser.add_argument("--work-dir", type=Path, default=DEFAULT_WORK_DIR)
    parser.add_argument("--input-dir", type=Path, default=DEFAULT_INPUT_DIR)
    parser.add_argument("--output-dir", type=Path, default=None)
    parser.add_argument("--max-overfull-pt", type=float, default=15.0)
    parser.add_argument("--simulate-no-compiler", action="store_true")
    parser.add_argument("--strict", action="store_true", help="Return non-zero exit code unless all 8 axes pass")
    args = parser.parse_args(argv)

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

    if args.strict and not rep["overall_passed"]:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
