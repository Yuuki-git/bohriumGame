#!/usr/bin/env python3
"""Deterministic Multi-Pass LaTeX Compiler, PDF Inspector, PNG Preview Renderer, and Reproducibility Generator."""

import sys

sys.dont_write_bytecode = True

import argparse
import hashlib
import re
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from common import (
    DEFAULT_INPUT_DIR,
    DEFAULT_WORK_DIR,
    compute_unified_diffs,
    get_or_probe_toolchain,
    is_aux_artifact,
    prepare_tex_runtime_env,
    read_json,
    read_text_safe,
    rel_posix,
    sha256_file,
    utc_now_iso,
    write_json,
    write_utf8,
)
from diagnose_latex import RERUN_PATTERNS, diagnose_project
from inspect_project import inspect_project

UNRESOLVED_PDF_PATTERNS = [
    re.compile(r"\[\?\]"),
    re.compile(r"\(\?\)"),
    re.compile(r"(?<![\?])\?\?(?![\?])"),
]


def _hash_stage_state(stage_workdir: Path) -> str:
    h = hashlib.sha256()
    for ext in ("*.aux", "*.toc", "*.out", "*.bbl", "*.lof", "*.lot"):
        for p in sorted(stage_workdir.rglob(ext)):
            if p.is_file():
                h.update(rel_posix(p, stage_workdir).encode("utf-8"))
                h.update(p.read_bytes())
    return h.hexdigest()


def _aux_needs_bibtex(stage_workdir: Path) -> bool:
    has_bibdata = False
    has_cite = False
    for aux in stage_workdir.rglob("*.aux"):
        if not aux.is_file():
            continue
        txt, _ = read_text_safe(aux)
        if "\\bibdata{" in txt:
            has_bibdata = True
        if "\\citation{" in txt:
            has_cite = True
    return has_bibdata and has_cite


def _log_requests_rerun(log_path: Path) -> bool:
    if not log_path.exists():
        return False
    txt, _ = read_text_safe(log_path)
    return any(rp.search(txt) for rp in RERUN_PATTERNS)


def _run_step(cmd: List[str], cwd: Path, timeout_sec: int, env: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    t0 = time.monotonic()
    try:
        proc = subprocess.run(
            cmd,
            cwd=str(cwd),
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=timeout_sec,
            check=False,
        )
        dur_ms = int((time.monotonic() - t0) * 1000)
        out_tail = proc.stdout.decode("utf-8", errors="replace")[-1200:]
        return {
            "command": cmd,
            "command_str": " ".join(cmd),
            "exit_code": proc.returncode,
            "timed_out": False,
            "duration_ms": dur_ms,
            "output_tail": out_tail,
        }
    except subprocess.TimeoutExpired as exc:
        dur_ms = int((time.monotonic() - t0) * 1000)
        raw_out = exc.stdout.decode("utf-8", errors="replace")[-1200:] if exc.stdout else ""
        return {
            "command": cmd,
            "command_str": " ".join(cmd),
            "exit_code": 124,
            "timed_out": True,
            "duration_ms": dur_ms,
            "output_tail": raw_out,
        }


def inspect_and_render_pdf(
    pdf_path: Path,
    previews_dir: Path,
    toolchain: Dict[str, Any],
    dpi: int = 150,
    max_preview_pages: int = 20,
) -> Dict[str, Any]:
    """Extract compiled PDF metadata/text and render PNG page previews."""
    if previews_dir.exists():
        shutil.rmtree(previews_dir)
    previews_dir.mkdir(parents=True, exist_ok=True)

    info: Dict[str, Any] = {
        "exists": False,
        "path": pdf_path.as_posix(),
        "size_bytes": 0,
        "sha256": None,
        "page_count": 0,
        "page_dimensions_pt": [],
        "embedded_fonts": [],
        "unresolved_placeholders_in_pdf": [],
        "text_excerpt": "",
        "rendered_previews": [],
        "renderer_used": None,
    }
    if not pdf_path.exists() or pdf_path.stat().st_size == 0:
        return info

    info["exists"] = True
    info["size_bytes"] = pdf_path.stat().st_size
    info["sha256"] = sha256_file(pdf_path)

    full_pages_text: List[str] = []

    if toolchain["python_libs"].get("pymupdf", {}).get("available"):
        import pymupdf

        doc = pymupdf.open(str(pdf_path))
        try:
            info["page_count"] = len(doc)
            fonts_seen = set()
            for p_idx in range(len(doc)):
                page = doc[p_idx]
                rect = page.rect
                info["page_dimensions_pt"].append(
                    {"page": p_idx + 1, "width_pt": round(rect.width, 2), "height_pt": round(rect.height, 2)}
                )
                for f_entry in page.get_fonts():
                    if len(f_entry) >= 4 and f_entry[3]:
                        fonts_seen.add(str(f_entry[3]))
                ptxt = page.get_text("text") or ""
                full_pages_text.append(ptxt)
                for pat in UNRESOLVED_PDF_PATTERNS:
                    for m in pat.finditer(ptxt):
                        ctx_start = max(0, m.start() - 25)
                        ctx_end = min(len(ptxt), m.end() + 25)
                        snippet = re.sub(r"\s+", " ", ptxt[ctx_start:ctx_end]).strip()
                        info["unresolved_placeholders_in_pdf"].append(
                            {"page": p_idx + 1, "token": m.group(0), "context": snippet}
                        )
                if p_idx < max_preview_pages:
                    pix = page.get_pixmap(dpi=dpi)
                    out_png = previews_dir / f"page_{p_idx + 1:02d}.png"
                    pix.save(str(out_png))
                    info["rendered_previews"].append(
                        {"page": p_idx + 1, "file": out_png.name, "size_bytes": out_png.stat().st_size}
                    )
            info["embedded_fonts"] = sorted(fonts_seen)
            info["renderer_used"] = "pymupdf"
        finally:
            doc.close()
    else:
        # Fallback: pypdf for text + pdftoppm for PNG previews
        if toolchain["python_libs"].get("pypdf", {}).get("available"):
            import pypdf

            reader = pypdf.PdfReader(str(pdf_path))
            info["page_count"] = len(reader.pages)
            for p_idx, page in enumerate(reader.pages):
                ptxt = page.extract_text() or ""
                full_pages_text.append(ptxt)
                for pat in UNRESOLVED_PDF_PATTERNS:
                    for m in pat.finditer(ptxt):
                        snippet = re.sub(r"\s+", " ", ptxt[max(0, m.start() - 25) : min(len(ptxt), m.end() + 25)]).strip()
                        info["unresolved_placeholders_in_pdf"].append(
                            {"page": p_idx + 1, "token": m.group(0), "context": snippet}
                        )
        if toolchain["tools"].get("pdftoppm", {}).get("available"):
            ppm_bin = toolchain["tools"]["pdftoppm"]["path"]
            prefix = previews_dir / "page"
            subprocess.run(
                [ppm_bin, "-png", "-r", str(dpi), "-l", str(max_preview_pages), str(pdf_path), str(prefix)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=60,
                check=False,
            )
            for idx_p, gen_png in enumerate(sorted(previews_dir.glob("page*.png")), start=1):
                canonical = previews_dir / f"page_{idx_p:02d}.png"
                if gen_png != canonical:
                    gen_png.rename(canonical)
                info["rendered_previews"].append(
                    {"page": idx_p, "file": canonical.name, "size_bytes": canonical.stat().st_size}
                )
            info["renderer_used"] = "pdftoppm"

    joined_text = "\n".join(full_pages_text)
    info["text_excerpt"] = joined_text[:1500]
    write_utf8(previews_dir.parent / "compiled_pdf_text.txt", joined_text)
    return info


def write_reproducibility_suite(
    work_dir: Path,
    build_manifest: Dict[str, Any],
    diagnostics: Dict[str, Any],
) -> None:
    """Write Makefile, build.sh, BUILD_REPRODUCIBILITY.md, and latex_change_log.md."""
    engine = build_manifest["engine"]
    bib_tool = build_manifest["bib_tool"]
    main_tex = build_manifest["main_tex"] or "main.tex"
    tex_workdir = build_manifest.get("tex_workdir", ".")
    main_name = Path(main_tex).name
    jobname = Path(main_tex).stem
    flags = "-interaction=nonstopmode -file-line-error -no-shell-escape -recorder"

    # 1. Makefile
    cd_prefix = f"cd {tex_workdir} && " if tex_workdir and tex_workdir != "." else ""
    bib_cmd_line = ""
    if bib_tool in {"bibtex", "biber"}:
        bib_cmd_line = f"\t{cd_prefix}{bib_tool} {jobname}\n"

    makefile_text = (
        f"# Reproducible LaTeX Build Makefile (Generated by latex-writing-compilation)\n"
        f"ENGINE ?= {engine}\n"
        f"BIBTOOL ?= {bib_tool}\n"
        f"LATEXFLAGS ?= {flags}\n"
        f"MAIN ?= {main_name}\n"
        f"JOB ?= {jobname}\n\n"
        f".PHONY: all clean\n\n"
        f"all:\n"
        f"\t{cd_prefix}$(ENGINE) $(LATEXFLAGS) $(MAIN)\n"
        f"{bib_cmd_line}"
        f"\t{cd_prefix}$(ENGINE) $(LATEXFLAGS) $(MAIN)\n"
        f"\t{cd_prefix}$(ENGINE) $(LATEXFLAGS) $(MAIN)\n\n"
        f"clean:\n"
        f"\t{cd_prefix}rm -f *.aux *.bbl *.bcf *.blg *.fls *.fdb_latexmk *.log *.out *.run.xml *.toc *.lof *.lot *.synctex.gz\n"
    )
    write_utf8(work_dir / "Makefile", makefile_text)

    # 2. build.sh
    bib_sh = f"{bib_tool} {jobname}\n" if bib_tool in {"bibtex", "biber"} else ""
    cd_sh = f'cd "{tex_workdir}"\n' if tex_workdir and tex_workdir != "." else ""
    build_sh_text = (
        "#!/usr/bin/env bash\n"
        "set -euo pipefail\n"
        f"{cd_sh}"
        f'{engine} {flags} "{main_name}"\n'
        f"{bib_sh}"
        f'{engine} {flags} "{main_name}"\n'
        f'{engine} {flags} "{main_name}"\n'
    )
    write_utf8(work_dir / "build.sh", build_sh_text)

    # 3. BUILD_REPRODUCIBILITY.md
    pkgs = diagnostics.get("loaded_packages", [])
    pkg_lines = "\n".join(f"- `{p['name']}`: {p['version'] or 'version unlisted'}" for p in pkgs[:40]) or "- *(none recorded or compiler unavailable)*"
    fonts_used = build_manifest.get("pdf_inspection", {}).get("embedded_fonts", [])
    font_lines = "\n".join(f"- `{f}`" for f in fonts_used[:30]) or "- *(no PDF fonts recorded)*"
    pass_lines = "\n".join(
        f"{i}. `{p['command_str']}` -> exit `{p['exit_code']}` ({p['duration_ms']} ms)"
        for i, p in enumerate(build_manifest.get("passes", []), start=1)
    ) or "- *(no compiler passes executed)*"
    src_hashes = "\n".join(
        f"- `{item['path']}`: `{item['sha256']}` ({item['size_bytes']} B)"
        for item in build_manifest.get("source_checksums", [])
    ) or "- *(no source files)*"

    repro_md = (
        "# LaTeX Build Reproducibility Specification\n\n"
        "## 1. Toolchain & Environment\n\n"
        f"- **Timestamp (UTC)**: `{build_manifest['built_at']}`\n"
        f"- **Build Status**: `{build_manifest['status']}` (converged: `{build_manifest['converged']}`)\n"
        f"- **TeX Engine**: `{engine}` — `{build_manifest.get('engine_version') or 'unavailable'}`\n"
        f"- **Bibliography Processor**: `{bib_tool}` — `{build_manifest.get('bib_version') or 'not invoked'}`\n"
        f"- **Document Class**: `{diagnostics.get('documentclass_version') or 'unparsed'}`\n"
        f"- **Entrypoint**: `{main_tex}`\n\n"
        "## 2. Exact Multi-Pass Execution Sequence\n\n"
        f"{pass_lines}\n\n"
        "## 3. Loaded Packages & Versions\n\n"
        f"{pkg_lines}\n\n"
        "## 4. Embedded PDF Fonts\n\n"
        f"{font_lines}\n\n"
        "## 5. Source & Output Checksums (SHA-256)\n\n"
        f"- **Compiled PDF**: `{build_manifest.get('pdf_inspection', {}).get('sha256') or 'N/A'}` "
        f"(pages: `{build_manifest.get('pdf_inspection', {}).get('page_count', 0)}`)\n"
        f"{src_hashes}\n\n"
        "## 6. One-Command Reproduction\n\n"
        "```bash\n"
        "bash build.sh\n"
        "# or\n"
        "make all\n"
        "```\n"
    )
    write_utf8(work_dir / "BUILD_REPRODUCIBILITY.md", repro_md)

    # 4. latex_change_log.md
    diffs = compute_unified_diffs(work_dir / "original_snapshot", work_dir / "project")
    # Filter out case.json / task.md snapshot entries from project diff
    diffs = [d for d in diffs if d["file"] not in {"case.json", "task.md"}]
    if not diffs:
        changelog_md = (
            "# LaTeX Source Change Log\n\n"
            "No modifications relative to `original_snapshot` were detected.\n"
        )
    else:
        sections_md = [
            "# LaTeX Source Change Log\n",
            f"- **Updated At (UTC)**: `{utc_now_iso()}`",
            f"- **Modified / Added / Deleted Files**: `{len(diffs)}`\n",
            "## Summary Table\n",
            "| File | Action | +Lines | -Lines |",
            "| --- | --- | ---: | ---: |",
        ]
        for d in diffs:
            sections_md.append(f"| `{d['file']}` | `{d['action']}` | +{d['added_lines']} | -{d['removed_lines']} |")
        sections_md.append("\n## Unified Diffs\n")
        for d in diffs:
            sections_md.append(f"### `{d['file']}` (`{d['action']}`)\n")
            if d["diff"]:
                sections_md.append(f"```diff\n{d['diff']}\n```\n")
            else:
                sections_md.append("*(binary or non-diffable change)*\n")
        changelog_md = "\n".join(sections_md)
    write_utf8(work_dir / "latex_change_log.md", changelog_md)


def compile_project(
    work_dir: Path,
    input_dir: Optional[Path] = None,
    engine: str = "auto",
    bib_tool: str = "auto",
    explicit_main: Optional[str] = None,
    max_passes: int = 4,
    timeout_sec: int = 90,
    dpi: int = 150,
    simulate_no_compiler: bool = False,
) -> Dict[str, Any]:
    project_dir = work_dir / "project"
    stage_dir = work_dir / "build_stage"
    logs_dir = work_dir / "build_logs"
    compiled_dir = work_dir / "compiled"
    previews_dir = work_dir / "previews"

    inspection = inspect_project(
        work_dir=work_dir,
        input_dir=input_dir,
        explicit_main=explicit_main,
        simulate_no_compiler=simulate_no_compiler,
    )
    toolchain = get_or_probe_toolchain(work_dir, simulate_no_compiler=simulate_no_compiler)

    chosen_engine = inspection["recommended_engine"] if engine == "auto" else engine
    chosen_bib = inspection["recommended_bib_tool"] if bib_tool == "auto" else bib_tool
    main_tex = inspection.get("main_tex")
    tex_workdir_rel = inspection.get("tex_workdir", ".")

    # Collect clean source checksums
    source_checksums: List[Dict[str, Any]] = []
    if project_dir.exists():
        for p in sorted(project_dir.rglob("*")):
            if p.is_file() and not is_aux_artifact(p):
                source_checksums.append(
                    {
                        "path": rel_posix(p, project_dir),
                        "size_bytes": p.stat().st_size,
                        "sha256": sha256_file(p),
                    }
                )

    # Graceful fallback when compiler is unavailable or main_tex does not exist
    if not toolchain["compiler_available"] or not toolchain["tools"].get(chosen_engine, {}).get("available"):
        if logs_dir.exists():
            shutil.rmtree(logs_dir)
        logs_dir.mkdir(parents=True, exist_ok=True)
        diagnostics = diagnose_project(work_dir=work_dir)
        build_manifest = {
            "schema_version": "1.0",
            "built_at": utc_now_iso(),
            "status": "compiler_unavailable",
            "compiler_available": False,
            "converged": False,
            "main_tex": main_tex,
            "tex_workdir": tex_workdir_rel,
            "engine": chosen_engine,
            "engine_version": None,
            "bib_tool": chosen_bib,
            "bib_version": None,
            "pass_count": 0,
            "passes": [],
            "pdf_inspection": {"exists": False, "page_count": 0, "rendered_previews": [], "unresolved_placeholders_in_pdf": []},
            "source_checksums": source_checksums,
        }
        write_json(work_dir / "build_manifest.json", build_manifest)
        write_reproducibility_suite(work_dir, build_manifest, diagnostics)
        return build_manifest

    if not main_tex:
        diagnostics = diagnose_project(work_dir=work_dir)
        build_manifest = {
            "schema_version": "1.0",
            "built_at": utc_now_iso(),
            "status": "missing_entrypoint",
            "compiler_available": True,
            "converged": False,
            "main_tex": None,
            "tex_workdir": tex_workdir_rel,
            "engine": chosen_engine,
            "engine_version": toolchain["tools"][chosen_engine]["version"],
            "bib_tool": chosen_bib,
            "bib_version": toolchain["tools"].get(chosen_bib, {}).get("version") if chosen_bib != "none" else None,
            "pass_count": 0,
            "passes": [],
            "pdf_inspection": {"exists": False, "page_count": 0, "rendered_previews": [], "unresolved_placeholders_in_pdf": []},
            "source_checksums": source_checksums,
        }
        write_json(work_dir / "build_manifest.json", build_manifest)
        write_reproducibility_suite(work_dir, build_manifest, diagnostics)
        return build_manifest

    # Fresh clean staging build directory so project/ remains 100% free of TeX aux clutter
    for d in (stage_dir, logs_dir, compiled_dir):
        if d.exists():
            shutil.rmtree(d)
        d.mkdir(parents=True, exist_ok=True)

    for src in sorted(project_dir.rglob("*")):
        if src.is_file() and not is_aux_artifact(src):
            dst = stage_dir / rel_posix(src, project_dir)
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)

    stage_workdir = stage_dir if tex_workdir_rel in ("", ".") else (stage_dir / tex_workdir_rel)
    main_filename = Path(main_tex).name
    jobname = Path(main_tex).stem
    engine_bin = toolchain["tools"][chosen_engine]["path"]
    tex_cmd = [
        engine_bin,
        "-interaction=nonstopmode",
        "-file-line-error",
        "-no-shell-escape",
        "-recorder",
        main_filename,
    ]

    tex_env = prepare_tex_runtime_env(work_dir, toolchain=toolchain)
    step_timeout = max(timeout_sec, 150) if chosen_engine in {"xelatex", "lualatex"} else timeout_sec

    passes: List[Dict[str, Any]] = []
    converged = False

    # Pass 1
    p1 = _run_step(tex_cmd, cwd=stage_workdir, timeout_sec=step_timeout, env=tex_env)
    p1["step_type"] = "latex_pass_1"
    passes.append(p1)
    prev_hash = _hash_stage_state(stage_workdir)
    stage_log = stage_workdir / f"{jobname}.log"
    stage_pdf = stage_workdir / f"{jobname}.pdf"

    # Bibliography pass if requested & needed
    ran_bib = False
    bib_exit = 0
    if chosen_bib == "bibtex" and toolchain["tools"]["bibtex"]["available"] and _aux_needs_bibtex(stage_workdir):
        bib_bin = toolchain["tools"]["bibtex"]["path"]
        pb = _run_step([bib_bin, jobname], cwd=stage_workdir, timeout_sec=timeout_sec, env=tex_env)
        pb["step_type"] = "bibtex"
        passes.append(pb)
        ran_bib = True
        bib_exit = pb["exit_code"]
    elif chosen_bib == "biber" and toolchain["tools"]["biber"]["available"] and (stage_workdir / f"{jobname}.bcf").exists():
        biber_bin = toolchain["tools"]["biber"]["path"]
        pb = _run_step([biber_bin, jobname], cwd=stage_workdir, timeout_sec=max(timeout_sec, 120), env=tex_env)
        pb["step_type"] = "biber"
        passes.append(pb)
        ran_bib = True
        bib_exit = pb["exit_code"]

    # Subsequent LaTeX passes until convergence (skip extra passes if Pass 1 already failed with TeX errors!)
    tex_pass_num = 1
    if p1["exit_code"] != 0:
        converged = False
    else:
        while tex_pass_num < max_passes:
            rerun_flag = _log_requests_rerun(stage_log)
            need_more = ran_bib or rerun_flag
            if tex_pass_num == 1 and not need_more:
                aux_file = stage_workdir / f"{jobname}.aux"
                if aux_file.exists() and "\\newlabel{" in read_text_safe(aux_file)[0]:
                    need_more = True
            if not need_more:
                converged = not rerun_flag and (bib_exit == 0)
                break

            tex_pass_num += 1
            ran_bib = False
            pn = _run_step(tex_cmd, cwd=stage_workdir, timeout_sec=step_timeout, env=tex_env)
            pn["step_type"] = f"latex_pass_{tex_pass_num}"
            passes.append(pn)
            new_hash = _hash_stage_state(stage_workdir)
            still_rerun = _log_requests_rerun(stage_log)
            if pn["exit_code"] != 0:
                converged = False
                break
            if new_hash == prev_hash and not still_rerun:
                converged = bib_exit == 0
                break
            prev_hash = new_hash

    final_tex_passes = [p for p in passes if p["step_type"].startswith("latex_pass_")]
    final_exit_code = final_tex_passes[-1]["exit_code"] if final_tex_passes else 1

    # Archive logs & aux files into build_logs/
    for log_ext in ("*.log", "*.blg", "*.fls", "*.aux", "*.bbl", "*.out", "*.toc"):
        for f_art in stage_workdir.glob(log_ext):
            if f_art.is_file():
                shutil.copy2(f_art, logs_dir / f_art.name)

    # Copy compiled PDF and render real PNG page previews
    out_pdf_path = compiled_dir / f"{jobname}.pdf"
    if stage_pdf.exists() and stage_pdf.stat().st_size > 0:
        shutil.copy2(stage_pdf, out_pdf_path)

    pdf_inspection = inspect_and_render_pdf(
        pdf_path=out_pdf_path,
        previews_dir=previews_dir,
        toolchain=toolchain,
        dpi=dpi,
    )

    diagnostics = diagnose_project(work_dir=work_dir)
    if final_exit_code == 0 and bib_exit == 0 and pdf_inspection["exists"] and not diagnostics["summary"]["rerun_needed"]:
        converged = True
        status = "compiled" if diagnostics["summary"]["primary_error_count"] == 0 else "compiled_with_issues"
    elif pdf_inspection["exists"]:
        status = "compiled_with_errors"
    else:
        status = "failed"

    build_manifest = {
        "schema_version": "1.0",
        "built_at": utc_now_iso(),
        "status": status,
        "compiler_available": True,
        "converged": converged,
        "main_tex": main_tex,
        "jobname": jobname,
        "tex_workdir": tex_workdir_rel,
        "engine": chosen_engine,
        "engine_version": toolchain["tools"][chosen_engine]["version"],
        "bib_tool": chosen_bib,
        "bib_version": toolchain["tools"].get(chosen_bib, {}).get("version") if chosen_bib in {"bibtex", "biber"} else None,
        "final_exit_code": final_exit_code,
        "bib_exit_code": bib_exit,
        "pass_count": len(passes),
        "passes": passes,
        "pdf_inspection": pdf_inspection,
        "diagnostics_summary": diagnostics["summary"],
        "source_checksums": source_checksums,
    }
    write_json(work_dir / "build_manifest.json", build_manifest)
    write_reproducibility_suite(work_dir, build_manifest, diagnostics)
    return build_manifest


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Run convergent multi-pass LaTeX build, PDF inspection, and PNG preview rendering.")
    parser.add_argument("--work-dir", type=Path, default=DEFAULT_WORK_DIR)
    parser.add_argument("--input-dir", type=Path, default=DEFAULT_INPUT_DIR)
    parser.add_argument("--engine", choices=["auto", "pdflatex", "xelatex", "lualatex"], default="auto")
    parser.add_argument("--bib-tool", choices=["auto", "bibtex", "biber", "none"], default="auto")
    parser.add_argument("--main", type=str, default=None)
    parser.add_argument("--max-passes", type=int, default=4)
    parser.add_argument("--timeout", type=int, default=90)
    parser.add_argument("--dpi", type=int, default=150)
    parser.add_argument("--simulate-no-compiler", action="store_true")
    parser.add_argument("--allow-failure", action="store_true", help="Exit 0 even when LaTeX compilation fails (useful for baseline diagnosis)")
    args = parser.parse_args(argv)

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


if __name__ == "__main__":
    raise SystemExit(main())
