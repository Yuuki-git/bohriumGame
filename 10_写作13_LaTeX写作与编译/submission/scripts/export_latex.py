#!/usr/bin/env python3
"""Stage 6 Exporter: package clean LaTeX sources, compiled PDF, PNG previews, reproducibility artifacts, and result.json."""

import sys

sys.dont_write_bytecode = True

import argparse
import shutil
from pathlib import Path
from typing import Any, Dict, List, Optional

from audit_latex import audit_project
from common import (
    DEFAULT_INPUT_DIR,
    DEFAULT_OUTPUT_DIR,
    DEFAULT_WORK_DIR,
    compute_unified_diffs,
    is_aux_artifact,
    preserve_output_contract,
    read_json,
    read_text_safe,
    rel_posix,
    sha256_file,
    utc_now_iso,
    write_json,
    write_utf8,
)
from compile_latex import write_reproducibility_suite
from diagnose_latex import diagnose_project


def export_deliverables(
    work_dir: Path,
    output_dir: Path,
    input_dir: Optional[Path] = None,
    strict: bool = False,
    simulate_no_compiler: bool = False,
) -> Dict[str, Any]:
    output_dir.mkdir(parents=True, exist_ok=True)
    project_dir = work_dir / "project"
    snapshot_dir = work_dir / "original_snapshot"
    compiled_dir = work_dir / "compiled"
    previews_dir = work_dir / "previews"
    logs_dir = work_dir / "build_logs"

    # Load case metadata
    case_data: Dict[str, Any] = {}
    for cand in [
        (input_dir / "case.json") if input_dir else None,
        snapshot_dir / "case.json",
    ]:
        if cand and cand.exists():
            try:
                case_data = read_json(cand)
                break
            except Exception:
                pass

    manifest_path = work_dir / "manifest.json"
    manifest = read_json(manifest_path) if manifest_path.exists() else {}

    bm_path = work_dir / "build_manifest.json"
    build_manifest = read_json(bm_path) if bm_path.exists() else {}
    diagnostics = diagnose_project(work_dir=work_dir)
    if build_manifest:
        write_reproducibility_suite(work_dir, build_manifest, diagnostics)

    # 1. Export clean editable source tree to output/latex_src/
    out_src_dir = output_dir / "latex_src"
    if out_src_dir.exists():
        shutil.rmtree(out_src_dir)
    out_src_dir.mkdir(parents=True, exist_ok=True)

    exported_sources: List[str] = []
    if project_dir.exists():
        for src in sorted(project_dir.rglob("*")):
            if src.is_file() and not is_aux_artifact(src):
                rel = rel_posix(src, project_dir)
                dst = out_src_dir / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, dst)
                exported_sources.append(f"latex_src/{rel}")

    # Also copy primary main.tex / .bib to output root if convenient and non-conflicting
    main_tex_rel = build_manifest.get("main_tex") or diagnostics.get("main_tex")
    if main_tex_rel and (project_dir / main_tex_rel).exists():
        shutil.copy2(project_dir / main_tex_rel, output_dir / Path(main_tex_rel).name)

    # 2. Export compiled PDF
    jobname = build_manifest.get("jobname") or (Path(main_tex_rel).stem if main_tex_rel else "main")
    src_pdf = compiled_dir / f"{jobname}.pdf"
    exported_pdf_rel: Optional[str] = None
    if src_pdf.exists() and src_pdf.stat().st_size > 0:
        dst_pdf = output_dir / f"{jobname}.pdf"
        shutil.copy2(src_pdf, dst_pdf)
        exported_pdf_rel = dst_pdf.name

    # 3. Export rendered PNG page previews
    out_previews_dir = output_dir / "previews"
    if out_previews_dir.exists():
        shutil.rmtree(out_previews_dir)
    exported_previews: List[str] = []
    if previews_dir.exists():
        out_previews_dir.mkdir(parents=True, exist_ok=True)
        for png in sorted(previews_dir.glob("page_*.png")):
            shutil.copy2(png, out_previews_dir / png.name)
            exported_previews.append(f"previews/{png.name}")

    # 4. Export isolated build_logs/ (separate from clean latex_src/)
    out_logs_dir = output_dir / "build_logs"
    if out_logs_dir.exists():
        shutil.rmtree(out_logs_dir)
    if logs_dir.exists():
        out_logs_dir.mkdir(parents=True, exist_ok=True)
        for lf in sorted(logs_dir.iterdir()):
            if lf.is_file():
                shutil.copy2(lf, out_logs_dir / lf.name)

    # 5. Run authoritative 8-axis audit (including output_dir check)
    audit_rep = audit_project(
        work_dir=work_dir,
        input_dir=input_dir,
        output_dir=output_dir,
        simulate_no_compiler=simulate_no_compiler,
    )

    # 6. Copy reproducibility & audit files to output_dir
    for fname in ("build_manifest.json", "BUILD_REPRODUCIBILITY.md", "latex_change_log.md", "audit_report.json"):
        wp = work_dir / fname
        if wp.exists():
            shutil.copy2(wp, output_dir / fname)

    # Top-level Makefile and build.sh targeting latex_src/ cleanly
    engine = build_manifest.get("engine") or "pdflatex"
    bib_tool = build_manifest.get("bib_tool") or "none"
    tex_workdir = build_manifest.get("tex_workdir") or "."
    sub_cd = f"latex_src/{tex_workdir}" if tex_workdir not in ("", ".") else "latex_src"
    main_name = Path(main_tex_rel).name if main_tex_rel else "main.tex"
    flags = "-interaction=nonstopmode -file-line-error -no-shell-escape -recorder"
    bib_mk = f"\tcd {sub_cd} && {bib_tool} {jobname}\n" if bib_tool in {"bibtex", "biber"} else ""
    bib_sh = f"{bib_tool} {jobname}\n" if bib_tool in {"bibtex", "biber"} else ""

    write_utf8(
        output_dir / "Makefile",
        (
            f"# Reproducible Build Makefile for exported latex_src/\n"
            f"ENGINE ?= {engine}\n"
            f"LATEXFLAGS ?= {flags}\n\n"
            f".PHONY: all clean\n\n"
            f"all:\n"
            f"\tcd {sub_cd} && $(ENGINE) $(LATEXFLAGS) {main_name}\n"
            f"{bib_mk}"
            f"\tcd {sub_cd} && $(ENGINE) $(LATEXFLAGS) {main_name}\n"
            f"\tcd {sub_cd} && $(ENGINE) $(LATEXFLAGS) {main_name}\n\n"
            f"clean:\n"
            f"\tcd {sub_cd} && rm -f *.aux *.bbl *.bcf *.blg *.fls *.fdb_latexmk *.log *.out *.run.xml *.toc *.lof *.lot *.synctex.gz\n"
        ),
    )
    write_utf8(
        output_dir / "build.sh",
        (
            "#!/usr/bin/env bash\n"
            "set -euo pipefail\n"
            f'cd "{sub_cd}"\n'
            f'{engine} {flags} "{main_name}"\n'
            f"{bib_sh}"
            f'{engine} {flags} "{main_name}"\n'
            f'{engine} {flags} "{main_name}"\n'
        ),
    )

    # 7. Determine honest final status, uncertainties, and manual review items
    diffs = [
        d
        for d in compute_unified_diffs(snapshot_dir, project_dir)
        if d["file"] not in {"case.json", "task.md"}
    ]
    change_records = [
        {
            "file": d["file"],
            "action": d["action"],
            "added_lines": d["added_lines"],
            "removed_lines": d["removed_lines"],
        }
        for d in diffs
    ]

    uncertainties: List[str] = []
    manual_review: List[str] = []

    compiler_avail = build_manifest.get("compiler_available", True)
    missing_cls = any(
        d["code"] == "E01_MISSING_CLASS_OR_STY" and ".cls" in d.get("snippet", "") + d.get("message", "")
        for d in diagnostics.get("primary_diagnostics", [])
    )

    if audit_rep["overall_passed"]:
        status = "completed"
    elif not compiler_avail or missing_cls:
        status = "blocked"
        if not compiler_avail:
            uncertainties.append("LaTeX compiler binary was unavailable; static AST verification completed without PDF build.")
            manual_review.append("Run 'bash build.sh' in an environment with TeX Live to produce PDF and PNG previews.")
        if missing_cls:
            uncertainties.append("Required custom document class (.cls) was not provided in input or TeX Live; preserved original \\documentclass without destructive downgrade.")
            manual_review.append("Supply the missing custom .cls file in latex_src/ and run 'bash build.sh'.")
    else:
        status = "partial"
        for ax in audit_rep["axes"]:
            if not ax["passed"]:
                for v in ax["violations"][:3]:
                    manual_review.append(f"[{ax['axis']}] {v}")

    sources_list = [item["path"] for item in manifest.get("input_inventory", []) if item["path"] != "case.json"]

    case_id = str(case_data.get("case_id") or manifest.get("case_id") or "case_default")
    payload: Dict[str, Any] = {
        "case_id": case_id,
        "status": status,
        "exported_at": utc_now_iso(),
        "task_mode": manifest.get("task_mode", "fix_broken_latex"),
        "summary": (
            f"Exported LaTeX project (status='{status}', audit={audit_rep['passed_axes']}/{audit_rep['total_axes']} axes passed, "
            f"engine='{engine}', pdf='{exported_pdf_rel or 'none'}', previews={len(exported_previews)})."
        ),
        "deliverables": {
            "clean_source_dir": "latex_src",
            "main_tex": f"latex_src/{main_tex_rel}" if main_tex_rel else None,
            "source_files": exported_sources,
            "compiled_pdf": exported_pdf_rel,
            "page_previews": exported_previews,
            "build_manifest": "build_manifest.json" if (output_dir / "build_manifest.json").exists() else None,
            "reproducibility_guide": "BUILD_REPRODUCIBILITY.md" if (output_dir / "BUILD_REPRODUCIBILITY.md").exists() else None,
            "makefile": "Makefile",
            "build_script": "build.sh",
            "change_log": "latex_change_log.md",
            "audit_report": "audit_report.json",
            "build_logs_dir": "build_logs" if out_logs_dir.exists() else None,
        },
        "sources": sources_list,
        "fact_and_source_mapping": {
            "baseline_invariants_preserved": next(
                (ax["passed"] for ax in audit_rep["axes"] if ax["axis"] == "ANTI_DESTRUCTIVE_FIX_AND_FACT_CONSERVATION"),
                False,
            ),
            "source_snapshot_dir": "original_snapshot",
            "change_log_file": "latex_change_log.md",
        },
        "change_records": change_records,
        "uncertainties": uncertainties,
        "manual_review_items": manual_review,
        "reproducibility": {
            "engine": engine,
            "engine_version": build_manifest.get("engine_version"),
            "bib_tool": bib_tool,
            "bib_version": build_manifest.get("bib_version"),
            "pass_count": build_manifest.get("pass_count", 0),
            "converged": build_manifest.get("converged", False),
            "pdf_sha256": build_manifest.get("pdf_inspection", {}).get("sha256"),
            "pdf_page_count": build_manifest.get("pdf_inspection", {}).get("page_count", 0),
        },
        "audit_summary": {
            "overall_passed": audit_rep["overall_passed"],
            "passed_axes": audit_rep["passed_axes"],
            "total_axes": audit_rep["total_axes"],
            "failed_axes": [ax["axis"] for ax in audit_rep["axes"] if not ax["passed"]],
        },
    }

    final_result = preserve_output_contract(case_data, payload)
    write_json(output_dir / "result.json", final_result)
    return final_result


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Export clean LaTeX sources, PDF, PNG previews, reproducibility files, and result.json.")
    parser.add_argument("--work-dir", type=Path, default=DEFAULT_WORK_DIR)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--input-dir", type=Path, default=DEFAULT_INPUT_DIR)
    parser.add_argument("--strict", action="store_true", help="Exit non-zero if 8-axis audit did not fully pass")
    parser.add_argument("--simulate-no-compiler", action="store_true")
    args = parser.parse_args(argv)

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
    if args.strict and not res["audit_summary"]["overall_passed"]:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
