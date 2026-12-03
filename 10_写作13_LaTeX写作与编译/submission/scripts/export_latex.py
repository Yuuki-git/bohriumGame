#!/usr/bin/env python3
"""Stage 6 Exporter (V2): clean LaTeX sources, PDF, PNG previews, requested-filename mirroring, reproducibility & contract result.json."""

import sys

sys.dont_write_bytecode = True

import argparse
import json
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
    rel_posix,
    utc_now_iso,
    write_json,
    write_utf8,
)
from compile_latex import (
    _detect_uses_index,
    render_repro_build_sh,
    render_repro_makefile,
    write_reproducibility_suite,
)
from diagnose_latex import diagnose_project


def _mirror_requested_outputs(
    output_dir: Path,
    project_dir: Path,
    requested_outputs: List[str],
    main_tex_src: Optional[Path],
    primary_bib_src: Optional[Path],
    compiled_pdf_src: Optional[Path],
) -> List[str]:
    """Mirror explicitly requested outputs, resolving exact project_dir files before alias fallbacks."""
    mirrored: List[str] = []
    seen = set()
    proj_root = project_dir.resolve() if project_dir.exists() else None
    for rel_req in requested_outputs:
        norm = rel_req.strip().replace("\\", "/").lstrip("/")
        if not norm or ".." in norm or norm.startswith("latex_src/") or norm in {"result.json"} or norm in seen:
            continue
        dst = output_dir / norm
        suf = dst.suffix.lower()
        src: Optional[Path] = None

        # Keep newly compiled main PDF authoritative if requested directly by jobname (never clobber with stale input PDF)
        if suf == ".pdf" and compiled_pdf_src and compiled_pdf_src.exists() and norm == compiled_pdf_src.name:
            src = compiled_pdf_src

        # 1. Resolve exact relative path inside project_dir first (subfiles like chapters/methods.tex, .bib, .cls, .sty, etc.)
        if src is None and proj_root is not None:
            cand = project_dir / norm
            try:
                cand_res = cand.resolve()
                cand_res.relative_to(proj_root)
            except (OSError, ValueError):
                cand_res = None
            if cand_res is not None and cand.is_file() and not is_aux_artifact(cand):
                src = cand

        # 2. Alias fallback ONLY when norm does not match an actual file in project_dir
        if src is None:
            if suf == ".pdf" and compiled_pdf_src and compiled_pdf_src.exists():
                src = compiled_pdf_src
            elif suf == ".tex" and main_tex_src and main_tex_src.exists():
                src = main_tex_src
            elif suf == ".bib" and primary_bib_src and primary_bib_src.exists():
                src = primary_bib_src
            elif suf == ".md":
                low = dst.name.lower()
                if "change" in low and (output_dir / "latex_change_log.md").exists():
                    src = output_dir / "latex_change_log.md"
                elif "repro" in low and (output_dir / "BUILD_REPRODUCIBILITY.md").exists():
                    src = output_dir / "BUILD_REPRODUCIBILITY.md"

        if src is not None:
            if not (dst.exists() and src.resolve() == dst.resolve()):
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, dst)
            seen.add(norm)
            mirrored.append(norm)
    return mirrored


def export_deliverables(
    work_dir: Path,
    output_dir: Path,
    input_dir: Optional[Path] = None,
    strict: bool = False,
    allow_partial: bool = False,
    simulate_no_compiler: bool = False,
    contract_values: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    output_dir.mkdir(parents=True, exist_ok=True)
    project_dir = work_dir / "project"
    snapshot_dir = work_dir / "original_snapshot"
    compiled_dir = work_dir / "compiled"
    previews_dir = work_dir / "previews"
    logs_dir = work_dir / "build_logs"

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
    layout_qa = build_manifest.get("pdf_inspection", {}).get("layout_qa", {})
    diagnostics = diagnose_project(work_dir=work_dir, pdf_layout_qa=layout_qa if layout_qa else None)
    if build_manifest:
        write_reproducibility_suite(work_dir, build_manifest, diagnostics)

    autofix_path = work_dir / "autofix_report.json"
    autofix_data = read_json(autofix_path) if autofix_path.exists() else {}

    # 1. Export clean editable source tree to output/latex_src/
    out_src_dir = output_dir / "latex_src"
    if out_src_dir.exists():
        shutil.rmtree(out_src_dir)
    out_src_dir.mkdir(parents=True, exist_ok=True)

    exported_sources: List[str] = []
    bib_candidates: List[Path] = []
    if project_dir.exists():
        for src in sorted(project_dir.rglob("*")):
            if src.is_file() and not is_aux_artifact(src):
                rel = rel_posix(src, project_dir)
                dst = out_src_dir / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, dst)
                exported_sources.append(f"latex_src/{rel}")
                if src.suffix.lower() == ".bib":
                    bib_candidates.append(src)

    # Mirror primary main.tex and primary .bib to output root (refresh on every export)
    main_tex_rel = build_manifest.get("main_tex") or diagnostics.get("main_tex")
    main_tex_src: Optional[Path] = (project_dir / main_tex_rel) if (main_tex_rel and (project_dir / main_tex_rel).exists()) else None
    if main_tex_src is not None:
        dst_main_tex = output_dir / main_tex_src.name
        if not (dst_main_tex.exists() and main_tex_src.resolve() == dst_main_tex.resolve()):
            shutil.copy2(main_tex_src, dst_main_tex)

    primary_bib_src: Optional[Path] = bib_candidates[0] if bib_candidates else None
    if primary_bib_src is not None:
        dst_primary_bib = output_dir / primary_bib_src.name
        if not (dst_primary_bib.exists() and primary_bib_src.resolve() == dst_primary_bib.resolve()):
            shutil.copy2(primary_bib_src, dst_primary_bib)

    # 2. Export compiled PDF
    jobname = build_manifest.get("jobname") or (Path(main_tex_rel).stem if main_tex_rel else "main")
    src_pdf = compiled_dir / f"{jobname}.pdf"
    exported_pdf_rel: Optional[str] = None
    exported_pdf_path: Optional[Path] = None
    if src_pdf.exists() and src_pdf.stat().st_size > 0:
        dst_pdf = output_dir / f"{jobname}.pdf"
        shutil.copy2(src_pdf, dst_pdf)
        exported_pdf_rel = dst_pdf.name
        exported_pdf_path = dst_pdf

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
    for fname in (
        "build_manifest.json",
        "BUILD_REPRODUCIBILITY.md",
        "latex_change_log.md",
        "audit_report.json",
        "autofix_report.json",
    ):
        wp = work_dir / fname
        if wp.exists():
            shutil.copy2(wp, output_dir / fname)

    # Mirror any explicit filenames requested by case.json output_contract or task.md
    requested_outputs = list(manifest.get("requested_outputs", []))
    mirrored_outputs = _mirror_requested_outputs(
        output_dir=output_dir,
        project_dir=project_dir,
        requested_outputs=requested_outputs,
        main_tex_src=main_tex_src,
        primary_bib_src=primary_bib_src,
        compiled_pdf_src=exported_pdf_path,
    )

    # Top-level Makefile and build.sh targeting latex_src/ (and flat clean dirs) via shared helpers
    engine = build_manifest.get("engine") or "pdflatex"
    bib_tool = build_manifest.get("bib_tool") or "none"
    tex_workdir = build_manifest.get("tex_workdir") or "."
    sub_cd = f"latex_src/{tex_workdir}" if tex_workdir not in ("", ".") else "latex_src"
    main_name = Path(main_tex_rel).name if main_tex_rel else "main.tex"
    uses_index = _detect_uses_index(work_dir, build_manifest)

    write_utf8(
        output_dir / "Makefile",
        render_repro_makefile(
            engine=engine,
            bib_tool=bib_tool,
            main_name=main_name,
            jobname=jobname,
            target_subdir=sub_cd,
            tex_workdir=tex_workdir,
            uses_index=uses_index,
        ),
    )
    write_utf8(
        output_dir / "build.sh",
        render_repro_build_sh(
            engine=engine,
            bib_tool=bib_tool,
            main_name=main_name,
            jobname=jobname,
            target_subdir=sub_cd,
            tex_workdir=tex_workdir,
            uses_index=uses_index,
        ),
    )

    # 7. Honest final status, change records, uncertainties, and manual review items
    diffs = [
        d
        for d in compute_unified_diffs(snapshot_dir, project_dir)
        if d["file"] not in {"case.json", "task.md"}
    ]
    change_records: List[Dict[str, Any]] = [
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

    # Disclose any host CJK font substitution transparently
    for fsub in autofix_data.get("font_substitutions", []):
        uncertainties.append(
            f"Font substitution applied at {fsub['file']}:{fsub['line']}: '{fsub['original']}' -> '{fsub['substitute']}' ({fsub['reason']})."
        )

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
            uncertainties.append(
                "Required custom document class (.cls) was not provided in input or TeX Live; preserved original \\documentclass without destructive downgrade."
            )
            manual_review.append("Supply the missing custom .cls file in latex_src/ and run 'bash build.sh'.")
    else:
        status = "partial"
        for ax in audit_rep["axes"]:
            if not ax["passed"]:
                for v in ax["violations"][:3]:
                    manual_review.append(f"[{ax['axis']}] {v}")

    sources_list = [item["path"] for item in manifest.get("input_inventory", []) if item["path"] != "case.json"]
    case_id = str(case_data.get("case_id") or manifest.get("case_id") or "case_default")

    remaining_warnings = [
        f"[{d['code']}] {d['file']}:{d['line']} - {d['message']}"
        for d in diagnostics.get("primary_diagnostics", [])
        if d.get("severity") != "error"
    ]
    errors_fixed_summary = [
        f"[{fx['rule_id']}] {fx['file']}:{fx['line']} - {fx['before']} -> {fx['after']}"
        for fx in autofix_data.get("fixes", [])
    ]
    if not errors_fixed_summary and change_records:
        errors_fixed_summary = [
            f"{c['action']} {c['file']} (+{c['added_lines']}/-{c['removed_lines']})" for c in change_records
        ]

    # Pick exact PDF deliverable path if output_contract requested a custom compiled PDF filename
    effective_pdf_for_contract = exported_pdf_rel
    for m_rel in mirrored_outputs:
        if m_rel.lower().endswith(".pdf") and not ((project_dir / m_rel).is_file() and m_rel != exported_pdf_rel):
            effective_pdf_for_contract = m_rel
            break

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
            "mirrored_outputs": mirrored_outputs,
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
            "bib_ok": build_manifest.get("bib_ok", True),
            "index_tool": build_manifest.get("index_tool", "makeindex" if uses_index else "none"),
            "ran_makeindex": bool(build_manifest.get("ran_makeindex", False)),
            "pass_count": build_manifest.get("pass_count", 0),
            "converged": build_manifest.get("converged", False),
            "pdf_sha256": build_manifest.get("pdf_inspection", {}).get("sha256"),
            "pdf_page_count": build_manifest.get("pdf_inspection", {}).get("page_count", 0),
            "layout_qa_passed": layout_qa.get("passed", False),
        },
        "audit_summary": {
            "overall_passed": audit_rep["overall_passed"],
            "passed_axes": audit_rep["passed_axes"],
            "total_axes": audit_rep["total_axes"],
            "failed_axes": [ax["axis"] for ax in audit_rep["axes"] if not ax["passed"]],
        },
    }

    semantic_pool: Dict[str, Any] = {
        "overall_passed": audit_rep["overall_passed"],
        "converged": build_manifest.get("converged", False),
        "compilation_status": build_manifest.get("status", status),
        "status": status,
        "compiled_pdf": effective_pdf_for_contract,
        "main_tex": f"latex_src/{main_tex_rel}" if main_tex_rel else None,
        "clean_source_dir": "latex_src",
        "source_files": exported_sources,
        "page_previews": exported_previews,
        "build_script": "build.sh",
        "makefile": "Makefile",
        "build_manifest": "build_manifest.json",
        "reproducibility_guide": "BUILD_REPRODUCIBILITY.md",
        "change_log": "latex_change_log.md",
        "audit_report": "audit_report.json",
        "change_records": change_records,
        "errors_fixed": errors_fixed_summary,
        "diagnostics_summary": diagnostics.get("summary", {}),
        "warnings": remaining_warnings,
        "layout_qa": layout_qa,
        "engine": engine,
        "bib_tool": bib_tool,
        "pdf_page_count": build_manifest.get("pdf_inspection", {}).get("page_count", 0),
    }

    final_result = preserve_output_contract(
        case_data,
        payload,
        semantic_pool=semantic_pool,
        contract_overrides=contract_values,
    )
    write_json(output_dir / "result.json", final_result)
    return final_result


def _load_contract_overrides(
    contract_values_path: Optional[Path],
    contract_json_str: Optional[str],
) -> Optional[Dict[str, Any]]:
    merged: Dict[str, Any] = {}
    if contract_values_path is not None:
        data = read_json(contract_values_path)
        if isinstance(data, dict):
            merged.update(data)
    if contract_json_str:
        data = json.loads(contract_json_str)
        if isinstance(data, dict):
            merged.update(data)
    return merged if merged else None


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Export clean LaTeX sources, PDF, PNG previews, reproducibility files, and result.json.")
    parser.add_argument("--work-dir", type=Path, default=DEFAULT_WORK_DIR)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--input-dir", type=Path, default=DEFAULT_INPUT_DIR)
    parser.add_argument("--contract-values", type=Path, default=None, help="Path to JSON file with custom output_contract field values")
    parser.add_argument("--contract-json", type=str, default=None, help="Inline JSON object string with custom output_contract field values")
    parser.add_argument("--strict", action="store_true", help="Exit non-zero if 8-axis audit did not fully pass")
    parser.add_argument("--allow-partial", action="store_true", help="Always exit 0 even if strict audit did not fully pass")
    parser.add_argument("--simulate-no-compiler", action="store_true")
    args = parser.parse_args(argv)

    overrides = _load_contract_overrides(args.contract_values, args.contract_json)
    res = export_deliverables(
        work_dir=args.work_dir,
        output_dir=args.output_dir,
        input_dir=args.input_dir,
        strict=args.strict,
        allow_partial=args.allow_partial,
        simulate_no_compiler=args.simulate_no_compiler,
        contract_values=overrides,
    )
    print(
        f"[export] case_id={res['case_id']} status={res['status']} "
        f"audit={res['audit_summary']['passed_axes']}/{res['audit_summary']['total_axes']} "
        f"pdf={res['deliverables']['compiled_pdf']}"
    )
    if args.strict and not args.allow_partial and not res["audit_summary"]["overall_passed"]:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
