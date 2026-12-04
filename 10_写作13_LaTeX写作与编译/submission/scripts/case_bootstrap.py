#!/usr/bin/env python3
"""Stage 1 Bootstrap: stage input files, snapshot baseline, probe TeX tools & CJK fonts, and checkpoint result.json."""

import sys

sys.dont_write_bytecode = True

import argparse
import re
import shutil
from pathlib import Path
from typing import Any, Dict, List, Optional, Set

from common import (
    DEFAULT_INPUT_DIR,
    DEFAULT_OUTPUT_DIR,
    DEFAULT_WORK_DIR,
    is_aux_artifact,
    preserve_output_contract,
    probe_toolchain,
    read_json,
    read_text_safe,
    rel_posix,
    sha256_file,
    utc_now_iso,
    write_json,
)

MATERIAL_DRAFT_EXTS: Set[str] = {".md", ".txt", ".json", ".docx", ".csv", ".tsv", ".yaml", ".yml"}
LATEX_ASSET_EXTS: Set[str] = {".tex", ".cls", ".sty", ".bst", ".bib", ".png", ".jpg", ".jpeg", ".pdf", ".eps", ".svg"}


def extract_requested_outputs(case_data: Dict[str, Any], task_text: str) -> List[str]:
    """Identify explicit output filenames mentioned in case.json output_contract or task.md."""
    found: List[str] = []
    seen: Set[str] = set()

    def _add(val: str) -> None:
        v = val.strip().strip("`\"'").replace("\\", "/")
        for prefix in ("/app/output/", "app/output/", "output/", "./"):
            if v.startswith(prefix):
                v = v[len(prefix) :]
        if not v or ".." in v or v.startswith("/") or v in {"result.json"}:
            return
        if re.fullmatch(r"[A-Za-z0-9_./\-]+\.(?:pdf|tex|bib|md|json|sh|cls|sty)", v, re.IGNORECASE):
            if v not in seen:
                seen.add(v)
                found.append(v)

    def _walk_obj(obj: Any) -> None:
        if isinstance(obj, str):
            _add(obj)
        elif isinstance(obj, list):
            for item in obj:
                _walk_obj(item)
        elif isinstance(obj, dict):
            for k, v in obj.items():
                if k in {"case_id", "id", "task_mode", "mode", "engine"}:
                    continue
                _walk_obj(v)

    for top_key in ("output_contract", "expected_outputs", "output_files", "deliverables"):
        if top_key in case_data:
            _walk_obj(case_data[top_key])

    # Extract explicit /app/output/<filename> or output/<filename> paths from task.md
    for m in re.finditer(
        r"(?:/app/output/|(?<![A-Za-z0-9_/])output/)([A-Za-z0-9_./\-]+\.(?:pdf|tex|bib|md|json))",
        task_text,
    ):
        _add(m.group(1))
    return found


def detect_task_mode(
    project_files: List[Path],
    material_files: List[Path],
    case_data: Dict[str, Any],
    task_text: str,
) -> str:
    explicit = str(case_data.get("task_mode") or case_data.get("mode") or "").strip().lower()
    if explicit in {"fix_broken_latex", "migrate_to_template", "author_from_materials", "hybrid"}:
        return explicit

    tex_files = [p for p in project_files if p.suffix.lower() == ".tex"]
    cls_files = [p for p in project_files if p.suffix.lower() == ".cls"]
    draft_files = [
        p
        for p in (project_files + material_files)
        if p.suffix.lower() in MATERIAL_DRAFT_EXTS and p.name not in {"case.json", "task.md"}
    ]

    has_docclass = False
    tex_total_lines = 0
    for tf in tex_files:
        txt, _ = read_text_safe(tf)
        tex_total_lines += len(txt.splitlines())
        if "\\documentclass" in txt:
            has_docclass = True

    t_low = task_text.lower()
    if draft_files and (
        cls_files
        or "template" in t_low
        or "模板" in task_text
        or "迁入" in task_text
        or "迁移" in task_text
        or "migrate" in t_low
        or "convert" in t_low
    ):
        if not has_docclass or tex_total_lines < 90 or "skeleton" in t_low or "draft" in t_low or "模板" in task_text:
            return "migrate_to_template"
        return "hybrid"
    if not tex_files and draft_files:
        return "author_from_materials"
    if has_docclass and (
        "fix" in t_low
        or "compile" in t_low
        or "debug" in t_low
        or "编译" in task_text
        or "报错" in task_text
        or "修复" in task_text
        or not draft_files
    ):
        return "fix_broken_latex"
    return "hybrid" if draft_files and tex_files else "fix_broken_latex"


def _select_unwrappable_subproject(input_dir: Path) -> Optional[Path]:
    """Unwrap input/<subdir> ONLY when it holds the sole LaTeX project without sibling asset dirs."""
    if not input_dir.exists():
        return None
    root_tex = list(input_dir.glob("*.tex"))
    if root_tex:
        return None

    for candidate_name in ("project", "latex", "src", "manuscript"):
        cand = input_dir / candidate_name
        if not cand.is_dir():
            continue
        if not list(cand.rglob("*.tex")):
            continue
        # Do NOT unwrap if sibling files/dirs outside cand contain .cls/.sty/.bib/figures/other .tex
        has_sibling_assets = False
        for item in input_dir.iterdir():
            if item == cand or item.name in {"case.json", "task.md"}:
                continue
            if item.is_file() and item.suffix.lower() in LATEX_ASSET_EXTS:
                has_sibling_assets = True
                break
            if item.is_dir():
                for child in item.rglob("*"):
                    if child.is_file() and child.suffix.lower() in LATEX_ASSET_EXTS:
                        has_sibling_assets = True
                        break
            if has_sibling_assets:
                break
        if not has_sibling_assets:
            return cand
    return None


def bootstrap_case(
    input_dir: Path,
    work_dir: Path,
    output_dir: Path,
    simulate_no_compiler: bool = False,
    force_reset: bool = False,
) -> Dict[str, Any]:
    work_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)

    project_dir = work_dir / "project"
    snapshot_dir = work_dir / "original_snapshot"
    materials_dir = work_dir / "materials"

    if force_reset:
        for d in (project_dir, snapshot_dir, materials_dir):
            if d.exists():
                shutil.rmtree(d)

    case_json_path = input_dir / "case.json"
    task_md_path = input_dir / "task.md"

    case_data: Dict[str, Any] = {}
    if case_json_path.exists():
        try:
            case_data = read_json(case_json_path)
        except Exception as exc:
            case_data = {"case_id": "malformed_case_json", "parse_error": str(exc)}

    task_text = ""
    if task_md_path.exists():
        task_text, _ = read_text_safe(task_md_path)

    sub_project = _select_unwrappable_subproject(input_dir)

    if not snapshot_dir.exists():
        snapshot_dir.mkdir(parents=True, exist_ok=True)
        if input_dir.exists():
            for src in sorted(input_dir.rglob("*")):
                if not src.is_file():
                    continue
                rel = rel_posix(src, input_dir)
                dst = snapshot_dir / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, dst)

    if not project_dir.exists():
        project_dir.mkdir(parents=True, exist_ok=True)
        materials_dir.mkdir(parents=True, exist_ok=True)
        source_base = sub_project if sub_project is not None else input_dir
        if source_base.exists():
            for src in sorted(source_base.rglob("*")):
                if not src.is_file():
                    continue
                if source_base == input_dir and src.name in ("case.json", "task.md"):
                    continue
                if is_aux_artifact(src):
                    continue
                rel = rel_posix(src, source_base)
                dst = project_dir / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, dst)

        if sub_project is not None and input_dir.exists():
            for src in sorted(input_dir.rglob("*")):
                if not src.is_file():
                    continue
                if src.name in ("case.json", "task.md"):
                    continue
                try:
                    src.resolve().relative_to(sub_project.resolve())
                    continue
                except ValueError:
                    pass
                rel = rel_posix(src, input_dir)
                dst = materials_dir / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, dst)

    project_files = [p for p in sorted(project_dir.rglob("*")) if p.is_file()]
    material_files = [p for p in sorted(materials_dir.rglob("*")) if p.is_file()] if materials_dir.exists() else []
    input_inventory: List[Dict[str, Any]] = []
    if snapshot_dir.exists():
        for p in sorted(snapshot_dir.rglob("*")):
            if p.is_file():
                input_inventory.append(
                    {
                        "path": rel_posix(p, snapshot_dir),
                        "size_bytes": p.stat().st_size,
                        "sha256": sha256_file(p),
                    }
                )

    toolchain = probe_toolchain(simulate_no_compiler=simulate_no_compiler, work_dir=work_dir)
    task_mode = detect_task_mode(project_files, material_files, case_data, task_text)
    case_id = str(case_data.get("case_id") or case_data.get("id") or "case_default")
    requested_outputs = extract_requested_outputs(case_data, task_text)

    manifest: Dict[str, Any] = {
        "schema_version": "2.0",
        "bootstrapped_at": utc_now_iso(),
        "case_id": case_id,
        "task_mode": task_mode,
        "requested_outputs": requested_outputs,
        "paths": {
            "input_dir": input_dir.as_posix(),
            "work_dir": work_dir.as_posix(),
            "project_dir": project_dir.as_posix(),
            "snapshot_dir": snapshot_dir.as_posix(),
            "materials_dir": materials_dir.as_posix(),
            "output_dir": output_dir.as_posix(),
            "unwrapped_subdir": sub_project.name if sub_project else None,
        },
        "has_case_json": case_json_path.exists(),
        "has_task_md": task_md_path.exists(),
        "task_excerpt": task_text[:1200],
        "input_inventory": input_inventory,
        "project_file_count": len(project_files),
        "toolchain": toolchain,
    }
    write_json(work_dir / "manifest.json", manifest)

    uncertainties: List[str] = []
    if not toolchain["compiler_available"]:
        uncertainties.append(
            "No LaTeX compiler binary (pdflatex/xelatex/lualatex) was detected on PATH; static AST inspection is active, full PDF build is blocked."
        )
    if not input_inventory:
        uncertainties.append("Input directory contained no files at bootstrap time.")

    early_parse_status = (
        "failed"
        if not input_inventory
        else ("partial" if (case_data.get("parse_error") or not project_files) else "ok")
    )
    early_case_status = "partial" if toolchain["compiler_available"] else "blocked"
    early_payload: Dict[str, Any] = {
        "case_id": case_id,
        "status": early_case_status,
        "parse_status": early_parse_status,
        "case_status": early_case_status,
        "stage": "bootstrapped",
        "task_mode": task_mode,
        "summary": (
            f"Bootstrapped case '{case_id}' in mode '{task_mode}' with {len(project_files)} staged project file(s). "
            f"Compiler available: {toolchain['compiler_available']}."
        ),
        "deliverables": {},
        "sources": [item["path"] for item in input_inventory],
        "change_records": [],
        "uncertainties": uncertainties,
        "uncertainty": list(uncertainties),
        "missing_information": list(uncertainties),
        "manual_review_items": [
            "Initial checkpoint created before compilation and repair loop; final verification pending."
        ],
        "toolchain_summary": {
            "compiler_available": toolchain["compiler_available"],
            "pdflatex": toolchain["tools"]["pdflatex"]["available"],
            "xelatex": toolchain["tools"]["xelatex"]["available"],
            "lualatex": toolchain["tools"]["lualatex"]["available"],
            "bibtex": toolchain["tools"]["bibtex"]["available"],
            "biber": toolchain["tools"]["biber"]["available"],
            "fandol_available": toolchain["fonts"].get("fandol_available", False),
            "recommended_ctex_fontset": toolchain["fonts"].get("cjk_font_plan", {}).get("recommended_ctex_fontset"),
        },
    }
    result_obj = preserve_output_contract(case_data, early_payload)
    write_json(output_dir / "result.json", result_obj)
    return manifest


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Bootstrap Harbor LaTeX case workspace and early checkpoint.")
    parser.add_argument("--input-dir", type=Path, default=DEFAULT_INPUT_DIR)
    parser.add_argument("--work-dir", type=Path, default=DEFAULT_WORK_DIR)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--simulate-no-compiler", action="store_true")
    parser.add_argument("--force-reset", action="store_true")
    args = parser.parse_args(argv)

    manifest = bootstrap_case(
        input_dir=args.input_dir,
        work_dir=args.work_dir,
        output_dir=args.output_dir,
        simulate_no_compiler=args.simulate_no_compiler,
        force_reset=args.force_reset,
    )
    fplan = manifest["toolchain"]["fonts"].get("cjk_font_plan", {})
    print(
        f"[bootstrap] case_id={manifest['case_id']} mode={manifest['task_mode']} "
        f"files={manifest['project_file_count']} compiler={manifest['toolchain']['compiler_available']} "
        f"ctex_fontset={fplan.get('recommended_ctex_fontset')}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
