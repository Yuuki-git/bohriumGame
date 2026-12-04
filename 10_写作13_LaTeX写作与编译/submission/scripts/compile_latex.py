#!/usr/bin/env python3
"""Deterministic Multi-Pass LaTeX Compiler (V2), PyMuPDF Geometric Layout QA, Preview Renderer & Reproducibility Generator."""

import sys

sys.dont_write_bytecode = True

import argparse
import hashlib
import re
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Set

from common import (
    DEFAULT_INPUT_DIR,
    DEFAULT_WORK_DIR,
    compute_unified_diffs,
    extract_macro_calls,
    get_or_probe_toolchain,
    import_pymupdf_safe,
    is_aux_artifact,
    prepare_tex_runtime_env,
    read_json,
    read_text_safe,
    rel_posix,
    resolve_diff_baseline_dir,
    sha256_file,
    strip_latex_comments,
    utc_now_iso,
    write_json,
    write_utf8,
)
from diagnose_latex import BIBER_RERUN_RE, RERUN_PATTERNS, diagnose_project, parse_blg_log
from inspect_project import inspect_project, resolve_tex_include

DEFAULT_LATEX_FLAGS = "-interaction=nonstopmode -file-line-error -no-shell-escape -recorder"
_INDEX_MACRO_RE = re.compile(r"\\(?:makeindex|printindex)(?![A-Za-z@])")

UNRESOLVED_PDF_PATTERNS = [
    re.compile(r"\[\?\]"),
    re.compile(r"\(\?\)"),
    re.compile(r"(?<![\?])\?\?(?![\?])"),
]


def _hash_stage_state(stage_workdir: Path) -> str:
    h = hashlib.sha256()
    for ext in ("*.aux", "*.toc", "*.out", "*.bbl", "*.bcf", "*.lof", "*.lot", "*.ind"):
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


def _log_requests_biber_rerun(log_path: Path) -> bool:
    if not log_path.exists():
        return False
    txt, _ = read_text_safe(log_path)
    return bool(BIBER_RERUN_RE.search(txt))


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


def _evaluate_bib_ok(bib_tool: str, bib_exit: int, blg_path: Path) -> Dict[str, Any]:
    """Evaluate bibliography processor status distinguishing BibTeX warning exit-1 from real errors."""
    if bib_tool == "none" or not blg_path.exists():
        return {"bib_ok": bib_exit == 0, "error_count": 0 if bib_exit == 0 else 1, "warning_count": 0}
    blg = parse_blg_log(blg_path)
    has_missing = len(blg.get("missing_entries", [])) > 0
    err_cnt = int(blg.get("error_count", 0))
    warn_cnt = int(blg.get("warning_count", 0))
    if bib_tool == "bibtex":
        # BibTeX exits with 0 (clean), 1 (warnings only, valid .bbl produced), 2/3 (errors)
        ok = (bib_exit == 0 or (bib_exit == 1 and err_cnt == 0)) and not has_missing
    else:
        ok = (bib_exit == 0) and (err_cnt == 0) and not has_missing
    return {"bib_ok": ok, "error_count": err_cnt, "warning_count": warn_cnt}


def inspect_and_render_pdf(
    pdf_path: Path,
    previews_dir: Path,
    toolchain: Dict[str, Any],
    dpi: int = 150,
    max_preview_pages: int = 20,
) -> Dict[str, Any]:
    """Extract compiled PDF metadata/text, run PyMuPDF geometric layout QA, and render PNG page previews."""
    if previews_dir.exists():
        shutil.rmtree(previews_dir)
    previews_dir.mkdir(parents=True, exist_ok=True)

    empty_layout_qa: Dict[str, Any] = {
        "checked": False,
        "passed": False,
        "clipped_count": 0,
        "margin_overflow_count": 0,
        "blank_page_count": 0,
        "sparse_page_count": 0,
        "tofu_glyph_count": 0,
        "issues": [],
    }
    info: Dict[str, Any] = {
        "exists": False,
        "path": pdf_path.as_posix(),
        "size_bytes": 0,
        "sha256": None,
        "page_count": 0,
        "page_dimensions_pt": [],
        "embedded_fonts": [],
        "unresolved_placeholders_in_pdf": [],
        "layout_qa": empty_layout_qa,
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

    pymupdf = import_pymupdf_safe() if toolchain["python_libs"].get("pymupdf", {}).get("available") else None
    if pymupdf is not None:
        doc = pymupdf.open(str(pdf_path))
        try:
            n_pages = len(doc)
            info["page_count"] = n_pages
            fonts_seen: Set[str] = set()
            issues: List[Dict[str, Any]] = []
            clipped_count = 0
            margin_overflow_count = 0
            blank_page_count = 0
            sparse_page_count = 0
            tofu_glyph_count = 0
            flagged_pages: Set[int] = set()

            # First pass: collect text, geometry, drawings, images, and dominant body right margin
            page_records: List[Dict[str, Any]] = []
            body_right_samples: List[float] = []

            for p_idx in range(n_pages):
                page = doc[p_idx]
                rect = page.rect
                pw, ph = float(rect.width), float(rect.height)
                info["page_dimensions_pt"].append(
                    {"page": p_idx + 1, "width_pt": round(pw, 2), "height_pt": round(ph, 2)}
                )
                for f_entry in page.get_fonts():
                    if len(f_entry) >= 4 and f_entry[3]:
                        fonts_seen.add(str(f_entry[3]))

                ptxt = page.get_text("text") or ""
                full_pages_text.append(ptxt)

                # Check unresolved ?? / [?] / (?) placeholders
                for pat in UNRESOLVED_PDF_PATTERNS:
                    for m in pat.finditer(ptxt):
                        ctx_start = max(0, m.start() - 25)
                        ctx_end = min(len(ptxt), m.end() + 25)
                        snippet = re.sub(r"\s+", " ", ptxt[ctx_start:ctx_end]).strip()
                        info["unresolved_placeholders_in_pdf"].append(
                            {"page": p_idx + 1, "token": m.group(0), "context": snippet}
                        )

                # Check tofu / Unicode replacement glyph (\ufffd)
                if "\ufffd" in ptxt:
                    cnt_r = ptxt.count("\ufffd")
                    tofu_glyph_count += cnt_r
                    flagged_pages.add(p_idx)
                    issues.append(
                        {
                            "kind": "tofu_glyph",
                            "severity": "error",
                            "page": p_idx + 1,
                            "snippet": f"{cnt_r} replacement glyph(s) (U+FFFD)",
                            "message": f"Page {p_idx + 1} contains {cnt_r} Unicode replacement / tofu glyph(s) indicating missing font coverage.",
                            "suggested_fix": "Verify CJK/Unicode font configuration (xelatex + FandolSong/Noto Serif CJK SC) and recompile.",
                        }
                    )

                tdict = page.get_text("dict")
                line_entries: List[Dict[str, Any]] = []
                min_y = ph
                max_y = 0.0
                for blk in tdict.get("blocks", []):
                    if blk.get("type", 0) != 0:
                        continue
                    for ln_obj in blk.get("lines", []):
                        ltxt = "".join(sp.get("text", "") for sp in ln_obj.get("spans", "")).strip()
                        if not ltxt:
                            continue
                        x0, y0, x1, y1 = ln_obj.get("bbox", (0.0, 0.0, 0.0, 0.0))
                        min_y = min(min_y, y0)
                        max_y = max(max_y, y1)
                        line_entries.append({"x0": x0, "y0": y0, "x1": x1, "y1": y1, "text": ltxt})
                        # Collect right-margin samples only from the right half (avoids left-column collapse in twocolumn layouts)
                        if (0.10 * ph <= y0 <= 0.90 * ph) and (0.62 * pw <= x1 <= 0.96 * pw) and len(ltxt) >= 20:
                            body_right_samples.append(x1)

                drawings = page.get_drawings() or []
                images = page.get_images(full=True) or []
                draw_bboxes: List[Tuple[float, float, float, float]] = []
                for dr in drawings:
                    r = dr.get("rect")
                    if r is not None:
                        draw_bboxes.append((float(r.x0), float(r.y0), float(r.x1), float(r.y1)))
                        min_y = min(min_y, float(r.y0))
                        max_y = max(max_y, float(r.y1))

                img_bboxes: List[Tuple[float, float, float, float]] = []
                for img_info in images:
                    try:
                        for ib in page.get_image_rects(img_info[0]):
                            img_bboxes.append((float(ib.x0), float(ib.y0), float(ib.x1), float(ib.y1)))
                            min_y = min(min_y, float(ib.y0))
                            max_y = max(max_y, float(ib.y1))
                    except Exception:
                        pass

                page_records.append(
                    {
                        "page_idx": p_idx,
                        "pw": pw,
                        "ph": ph,
                        "text_len": len(re.sub(r"\s+", "", ptxt)),
                        "lines": line_entries,
                        "draw_bboxes": draw_bboxes,
                        "img_bboxes": img_bboxes,
                        "img_count": len(images),
                        "draw_count": len(drawings),
                        "coverage_y": max(0.0, (max_y - min_y) / ph) if max_y > min_y and ph > 0 else 0.0,
                    }
                )

            # Dominant body right margin (95th percentile of right-side body lines so twocolumn tracks outer right margin)
            dominant_right: Optional[float] = None
            if len(body_right_samples) >= 3:
                s_sorted = sorted(body_right_samples)
                dominant_right = s_sorted[int(0.95 * (len(s_sorted) - 1))]

            # Second pass: evaluate physical clipping, margin spillover, blank & sparse pages
            for rec in page_records:
                p_num = rec["page_idx"] + 1
                pw, ph = rec["pw"], rec["ph"]

                # Blank page check
                if rec["text_len"] == 0 and rec["img_count"] == 0 and rec["draw_count"] == 0:
                    blank_page_count += 1
                    flagged_pages.add(rec["page_idx"])
                    issues.append(
                        {
                            "kind": "blank_page",
                            "severity": "warning",
                            "page": p_num,
                            "snippet": f"Page {p_num} has 0 text, 0 images, 0 drawings",
                            "message": f"Page {p_num} is completely blank.",
                            "suggested_fix": "Remove stray \\newpage/\\clearpage or check openright/float placement.",
                        }
                    )
                    continue

                # Non-final ultra-sparse page check (e.g. float push-out leaving an almost empty middle page)
                if (
                    n_pages >= 3
                    and 0 < rec["page_idx"] < (n_pages - 1)
                    and rec["coverage_y"] < 0.14
                    and rec["text_len"] < 70
                    and rec["img_count"] == 0
                ):
                    sparse_page_count += 1
                    flagged_pages.add(rec["page_idx"])
                    issues.append(
                        {
                            "kind": "sparse_page",
                            "severity": "warning",
                            "page": p_num,
                            "snippet": f"vertical_coverage={rec['coverage_y']:.2f}, chars={rec['text_len']}",
                            "message": f"Non-final page {p_num} is unusually sparse ({rec['coverage_y'] * 100:.0f}% height, {rec['text_len']} chars).",
                            "suggested_fix": "Relax float placement ([!htbp]) or remove unnecessary forced page breaks.",
                        }
                    )

                # Text clipping & severe right-margin spillover
                page_clip_reported = False
                page_spill_reported = False
                page_severe_spill_reported = False
                for ln in rec["lines"]:
                    x0, y0, x1, y1 = ln["x0"], ln["y0"], ln["x1"], ln["y1"]
                    # Physical clipping beyond paper edge or extreme <12pt paper border intrusion in body zone
                    if x1 > pw - 2.0 or x0 < -2.0 or y1 > ph + 2.0 or y0 < -2.0:
                        clipped_count += 1
                        flagged_pages.add(rec["page_idx"])
                        if not page_clip_reported:
                            page_clip_reported = True
                            issues.append(
                                {
                                    "kind": "clipped_outside_page",
                                    "severity": "error",
                                    "page": p_num,
                                    "snippet": ln["text"][:80],
                                    "message": (
                                        f"Text on page {p_num} clips past the physical page boundary "
                                        f"(x0={x0:.1f}, x1={x1:.1f}, page_width={pw:.1f}pt)."
                                    ),
                                    "suggested_fix": "Wrap wide tables with tabularx/p{...}, reduce \\tabcolsep, or break long equations/URLs (xurl).",
                                }
                            )
                    elif (0.08 * ph <= y0 <= 0.92 * ph) and (
                        x1 > pw - 24.0
                        or (dominant_right is not None and x1 > dominant_right + 28.0 and x1 > 0.90 * pw)
                    ):
                        is_severe = bool(
                            x1 > pw - 16.0
                            or (dominant_right is not None and x1 > dominant_right + 45.0 and x1 > 0.92 * pw)
                        )
                        margin_overflow_count += 1
                        flagged_pages.add(rec["page_idx"])
                        if not page_spill_reported or (is_severe and not page_severe_spill_reported):
                            page_spill_reported = True
                            if is_severe:
                                page_severe_spill_reported = True
                            sev = "error" if is_severe else "warning"
                            issues.append(
                                {
                                    "kind": "margin_overflow",
                                    "severity": sev,
                                    "page": p_num,
                                    "snippet": ln["text"][:80],
                                    "message": (
                                        f"Content on page {p_num} protrudes {'severely ' if is_severe else ''}into the right margin "
                                        f"(x1={x1:.1f}pt vs page_width={pw:.1f}pt)."
                                    ),
                                    "suggested_fix": "Use tabularx/\\small/reduced \\tabcolsep or break long expressions so content stays within textwidth.",
                                }
                            )

                # Image / table-rule physical edge clipping
                for bx0, by0, bx1, by1 in rec["img_bboxes"]:
                    if bx1 > pw - 2.0 or bx0 < -2.0:
                        clipped_count += 1
                        flagged_pages.add(rec["page_idx"])
                        if not page_clip_reported:
                            page_clip_reported = True
                            issues.append(
                                {
                                    "kind": "clipped_outside_page",
                                    "severity": "error",
                                    "page": p_num,
                                    "snippet": f"image bbox x=[{bx0:.1f}, {bx1:.1f}] > {pw:.1f}pt",
                                    "message": f"Graphic on page {p_num} overflows past the physical page edge.",
                                    "suggested_fix": "Constrain graphic width via \\includegraphics[width=\\linewidth]{...}.",
                                }
                            )

            # Choose preview pages (all pages up to max_preview_pages; for >20p docs, first 15 + last 5 + flagged)
            if n_pages <= max_preview_pages:
                pages_to_render = list(range(n_pages))
            else:
                head_cnt = max(1, max_preview_pages - 5)
                selected: Set[int] = set(range(min(head_cnt, n_pages)))
                selected |= set(range(max(0, n_pages - 5), n_pages))
                selected |= flagged_pages
                pages_to_render = sorted(selected)[: max_preview_pages + 5]

            for p_idx in pages_to_render:
                pix = doc[p_idx].get_pixmap(dpi=dpi)
                out_png = previews_dir / f"page_{p_idx + 1:02d}.png"
                pix.save(str(out_png))
                info["rendered_previews"].append(
                    {"page": p_idx + 1, "file": out_png.name, "size_bytes": out_png.stat().st_size}
                )

            has_blocking_layout_err = any(it["severity"] == "error" for it in issues)
            info["embedded_fonts"] = sorted(fonts_seen)
            info["layout_qa"] = {
                "checked": True,
                "passed": not has_blocking_layout_err,
                "clipped_count": clipped_count,
                "margin_overflow_count": margin_overflow_count,
                "blank_page_count": blank_page_count,
                "sparse_page_count": sparse_page_count,
                "tofu_glyph_count": tofu_glyph_count,
                "issues": issues[:25],
            }
            info["renderer_used"] = "pymupdf"
        finally:
            doc.close()
    else:
        if toolchain["python_libs"].get("pypdf", {}).get("available"):
            import pypdf

            reader = pypdf.PdfReader(str(pdf_path))
            info["page_count"] = len(reader.pages)
            tofu_cnt = 0
            fb_issues: List[Dict[str, Any]] = []
            for p_idx, page in enumerate(reader.pages):
                ptxt = page.extract_text() or ""
                full_pages_text.append(ptxt)
                if "\ufffd" in ptxt:
                    tofu_cnt += ptxt.count("\ufffd")
                    fb_issues.append(
                        {
                            "kind": "tofu_glyph",
                            "severity": "error",
                            "page": p_idx + 1,
                            "snippet": "U+FFFD replacement glyph",
                            "message": f"Page {p_idx + 1} contains Unicode replacement/tofu glyphs.",
                            "suggested_fix": "Verify CJK/Unicode fonts and recompile with xelatex.",
                        }
                    )
                for pat in UNRESOLVED_PDF_PATTERNS:
                    for m in pat.finditer(ptxt):
                        snippet = re.sub(
                            r"\s+", " ", ptxt[max(0, m.start() - 25) : min(len(ptxt), m.end() + 25)]
                        ).strip()
                        info["unresolved_placeholders_in_pdf"].append(
                            {"page": p_idx + 1, "token": m.group(0), "context": snippet}
                        )
            info["layout_qa"] = {
                "checked": True,
                "passed": tofu_cnt == 0,
                "clipped_count": 0,
                "margin_overflow_count": 0,
                "blank_page_count": 0,
                "sparse_page_count": 0,
                "tofu_glyph_count": tofu_cnt,
                "issues": fb_issues,
            }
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


def _collect_active_tex_files(work_dir: Path, build_manifest: Dict[str, Any]) -> List[Path]:
    """Return ONLY active .tex files reachable from main_tex via \\input/\\include/\\subfile DAG."""
    project_dir = work_dir / "project"
    if not project_dir.exists():
        return []
    proj_root = project_dir.resolve()
    main_tex = build_manifest.get("main_tex")

    insp_path = work_dir / "project_inspection.json"
    if insp_path.exists():
        try:
            insp = read_json(insp_path)
            insp_main = insp.get("main_tex")
            insp_active = insp.get("active_tex_files")
            if isinstance(insp_active, list) and insp_active and (not main_tex or insp_main == main_tex):
                resolved_list: List[Path] = []
                for rel in insp_active:
                    cand = project_dir / str(rel)
                    try:
                        cand_res = cand.resolve()
                        cand_res.relative_to(proj_root)
                    except (OSError, ValueError):
                        continue
                    if cand.is_file():
                        resolved_list.append(cand)
                if resolved_list:
                    return resolved_list
        except Exception:
            pass

    if not main_tex:
        return []
    main_path = project_dir / str(main_tex)
    if not main_path.is_file():
        return []

    tex_base_dir = main_path.parent
    visited: Set[Path] = set()
    ordered: List[Path] = []

    def _walk(cur_path: Path) -> None:
        try:
            res_p = cur_path.resolve()
            res_p.relative_to(proj_root)
        except (OSError, ValueError):
            return
        if res_p in visited or not res_p.is_file():
            return
        visited.add(res_p)
        ordered.append(res_p)
        raw, _ = read_text_safe(res_p)
        uncom = strip_latex_comments(raw, keep_lines=True, blank_verbatim=True)
        for inc in extract_macro_calls(uncom, ["input", "include", "subfile"], num_args=1):
            target = inc["args"][0].strip()
            child = resolve_tex_include(tex_base_dir, project_dir, target)
            if child is not None:
                _walk(child)

    _walk(main_path)
    return ordered


def _detect_uses_index(work_dir: Path, build_manifest: Dict[str, Any]) -> bool:
    """Return True if makeindex ran / .idx was generated, or active main_tex DAG invokes \\makeindex/\\printindex."""
    if build_manifest.get("index_tool") == "makeindex" or bool(build_manifest.get("ran_makeindex")):
        return True
    passes = build_manifest.get("passes", [])
    for p in passes:
        if str(p.get("step_type", "")).startswith("makeindex"):
            return True

    main_tex = build_manifest.get("main_tex")
    jobname = build_manifest.get("jobname") or (Path(main_tex).stem if main_tex else None)
    tex_workdir_rel = build_manifest.get("tex_workdir", ".")
    if jobname:
        stage_dir = work_dir / "build_stage"
        stage_workdir = stage_dir if tex_workdir_rel in ("", ".") else (stage_dir / tex_workdir_rel)
        idx_candidate = stage_workdir / f"{jobname}.idx"
        if idx_candidate.is_file() and idx_candidate.stat().st_size > 0:
            return True

    # If compilation already ran Pass 1 cleanly without generating a .idx or running makeindex, do not force makeindex
    tex_passes = [p for p in passes if str(p.get("step_type", "")).startswith("latex_pass_")]
    if build_manifest.get("compiler_available") and tex_passes and tex_passes[0].get("exit_code") == 0:
        return False

    # Static fallback (compiler unavailable or failed before .idx): scan ONLY active compiled .tex DAG from main_tex
    for tex_file in _collect_active_tex_files(work_dir, build_manifest):
        raw, _ = read_text_safe(tex_file)
        uncom = strip_latex_comments(raw, keep_lines=True, blank_verbatim=True)
        if _INDEX_MACRO_RE.search(uncom):
            return True
    return False


def render_repro_makefile(
    engine: str,
    bib_tool: str,
    main_name: str,
    jobname: str,
    target_subdir: str = ".",
    tex_workdir: str = ".",
    uses_index: bool = False,
    flags: str = DEFAULT_LATEX_FLAGS,
) -> str:
    """Render portable reproducible Makefile supporting both structured (latex_src/) and flat clean dirs."""
    sub_cd = target_subdir if target_subdir else "."
    clean_tex_workdir = tex_workdir if tex_workdir not in ("", ".") else "."
    uses_latex_src_container = sub_cd == "latex_src" or sub_cd.startswith("latex_src/")

    if uses_latex_src_container:
        env_mk = (
            'TEXINPUTS=".:$$ROOT/latex_src//:$$ROOT//:" '
            'BIBINPUTS=".:$$ROOT/latex_src//:$$ROOT//:" '
            'BSTINPUTS=".:$$ROOT/latex_src//:$$ROOT//:" '
        )
        if clean_tex_workdir != ".":
            cd_mk = (
                f'if [ -d "$(SUB_CD)" ]; then cd "$(SUB_CD)"; '
                f'elif [ -d "{clean_tex_workdir}" ]; then cd "{clean_tex_workdir}"; fi && '
            )
        else:
            cd_mk = 'if [ -d "$(SUB_CD)" ]; then cd "$(SUB_CD)"; fi && '
    else:
        env_mk = 'TEXINPUTS=".:$$ROOT//:" BIBINPUTS=".:$$ROOT//:" BSTINPUTS=".:$$ROOT//:" '
        if sub_cd != ".":
            cd_mk = 'if [ -d "$(SUB_CD)" ]; then cd "$(SUB_CD)"; fi && '
        else:
            cd_mk = ""

    run_prefix = f'\tROOT="$$PWD"; {cd_mk}{env_mk}'
    run_tex = f'{run_prefix}$(ENGINE) $(LATEXFLAGS) "$(MAIN)"\n'

    bib_line = ""
    if bib_tool == "bibtex":
        bib_line = (
            f'{run_prefix}sh -c \'$(BIBTOOL) "$(JOB)"; rc=$$?; [ "$$rc" -eq 0 ] || [ "$$rc" -eq 1 ]\'\n'
        )
    elif bib_tool == "biber":
        bib_line = f'{run_prefix}$(BIBTOOL) "$(JOB)"\n'

    idx_var = "INDEXTOOL ?= makeindex\n" if uses_index else ""
    idx_line = f'\tROOT="$$PWD"; {cd_mk}$(INDEXTOOL) "$(JOB).idx"\n' if uses_index else ""
    idx_rerun_line = idx_line if uses_index else ""

    header_comment = (
        "# Reproducible Build Makefile for exported latex_src/ (also supports flat clean dir)\n"
        if uses_latex_src_container
        else "# Reproducible LaTeX Build Makefile (Generated by latex-writing-compilation V2)\n"
    )
    return (
        f"{header_comment}"
        f"ENGINE ?= {engine}\n"
        f"BIBTOOL ?= {bib_tool}\n"
        f"{idx_var}"
        f"LATEXFLAGS ?= {flags}\n"
        f"MAIN ?= {main_name}\n"
        f"JOB ?= {jobname}\n"
        f"SUB_CD ?= {sub_cd}\n\n"
        f".PHONY: all clean\n\n"
        f"all:\n"
        f"{run_tex}"
        f"{bib_line}"
        f"{idx_line}"
        f"{run_tex}"
        f"{idx_rerun_line}"
        f"{run_tex}\n"
        f"clean:\n"
        f"\t{cd_mk}rm -f *.aux *.bbl *.bcf *.blg *.fls *.fdb_latexmk *.log *.out *.run.xml *.toc *.lof *.lot *.idx *.ind *.ilg *.synctex.gz\n"
    )


def render_repro_build_sh(
    engine: str,
    bib_tool: str,
    main_name: str,
    jobname: str,
    target_subdir: str = ".",
    tex_workdir: str = ".",
    uses_index: bool = False,
    flags: str = DEFAULT_LATEX_FLAGS,
) -> str:
    """Render cross-platform bash build script supporting Linux/macOS, Windows Git Bash, and flat/structured dirs."""
    sub_cd = target_subdir if target_subdir else "."
    clean_tex_workdir = tex_workdir if tex_workdir not in ("", ".") else "."
    uses_latex_src_container = sub_cd == "latex_src" or sub_cd.startswith("latex_src/")

    if uses_latex_src_container:
        if clean_tex_workdir != ".":
            dir_block = (
                'if [ -d "latex_src" ]; then\n'
                '  SRC_ROOT="${ROOT_DIR}/latex_src"\n'
                f'  BUILD_DIR="{sub_cd}"\n'
                "else\n"
                '  SRC_ROOT="${ROOT_DIR}"\n'
                f'  if [ -d "{clean_tex_workdir}" ]; then\n'
                f'    BUILD_DIR="{clean_tex_workdir}"\n'
                "  else\n"
                '    BUILD_DIR="."\n'
                "  fi\n"
                "fi\n"
            )
        else:
            dir_block = (
                'if [ -d "latex_src" ]; then\n'
                '  SRC_ROOT="${ROOT_DIR}/latex_src"\n'
                '  BUILD_DIR="latex_src"\n'
                "else\n"
                '  SRC_ROOT="${ROOT_DIR}"\n'
                '  BUILD_DIR="."\n'
                "fi\n"
            )
    else:
        if sub_cd != ".":
            dir_block = (
                'SRC_ROOT="${ROOT_DIR}"\n'
                f'if [ -d "{sub_cd}" ]; then\n'
                f'  BUILD_DIR="{sub_cd}"\n'
                "else\n"
                '  BUILD_DIR="."\n'
                "fi\n"
            )
        else:
            dir_block = (
                'SRC_ROOT="${ROOT_DIR}"\n'
                'BUILD_DIR="."\n'
            )

    if bib_tool == "bibtex":
        bib_sh = f'bibtex "{jobname}" || {{ rc=$?; [ "$rc" -eq 1 ] || exit "$rc"; }}\n'
    elif bib_tool == "biber":
        bib_sh = f'biber "{jobname}"\n'
    else:
        bib_sh = ""

    idx_sh = f'makeindex "{jobname}.idx"\n' if uses_index else ""
    idx_rerun_sh = idx_sh if uses_index else ""

    return (
        "#!/usr/bin/env bash\n"
        "set -euo pipefail\n"
        'case "$(uname -s 2>/dev/null || echo Linux)" in\n'
        "  MINGW*|MSYS*|CYGWIN*)\n"
        '    ROOT_DIR="$(pwd -W 2>/dev/null || cygpath -m "$(pwd)" 2>/dev/null || pwd)"\n'
        '    PATH_SEP=";"\n'
        "    ;;\n"
        "  *)\n"
        '    ROOT_DIR="$(pwd)"\n'
        '    PATH_SEP=":"\n'
        "    ;;\n"
        "esac\n"
        f"{dir_block}"
        'export TEXINPUTS=".${PATH_SEP}${SRC_ROOT}//${PATH_SEP}${TEXINPUTS:+${TEXINPUTS}${PATH_SEP}}"\n'
        'export BIBINPUTS=".${PATH_SEP}${SRC_ROOT}//${PATH_SEP}${BIBINPUTS:+${BIBINPUTS}${PATH_SEP}}"\n'
        'export BSTINPUTS=".${PATH_SEP}${SRC_ROOT}//${PATH_SEP}${BSTINPUTS:+${BSTINPUTS}${PATH_SEP}}"\n'
        'if [ "${BUILD_DIR}" != "." ]; then\n'
        '  cd "${BUILD_DIR}"\n'
        "fi\n"
        f'{engine} {flags} "{main_name}"\n'
        f"{bib_sh}"
        f"{idx_sh}"
        f'{engine} {flags} "{main_name}"\n'
        f"{idx_rerun_sh}"
        f'{engine} {flags} "{main_name}"\n'
    )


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
    flags = DEFAULT_LATEX_FLAGS
    uses_index = _detect_uses_index(work_dir, build_manifest)

    makefile_text = render_repro_makefile(
        engine=engine,
        bib_tool=bib_tool,
        main_name=main_name,
        jobname=jobname,
        target_subdir=tex_workdir,
        tex_workdir=tex_workdir,
        uses_index=uses_index,
        flags=flags,
    )
    write_utf8(work_dir / "Makefile", makefile_text)

    build_sh_text = render_repro_build_sh(
        engine=engine,
        bib_tool=bib_tool,
        main_name=main_name,
        jobname=jobname,
        target_subdir=tex_workdir,
        tex_workdir=tex_workdir,
        uses_index=uses_index,
        flags=flags,
    )
    write_utf8(work_dir / "build.sh", build_sh_text)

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

    layout_qa = build_manifest.get("pdf_inspection", {}).get("layout_qa", {})
    qa_summary_line = (
        f"checked=`{layout_qa.get('checked', False)}`, passed=`{layout_qa.get('passed', False)}`, "
        f"clipped=`{layout_qa.get('clipped_count', 0)}`, margin_overflows=`{layout_qa.get('margin_overflow_count', 0)}`, "
        f"blank_pages=`{layout_qa.get('blank_page_count', 0)}`, tofu_glyphs=`{layout_qa.get('tofu_glyph_count', 0)}`"
    )

    autofix_path = work_dir / "autofix_report.json"
    autofix_data = read_json(autofix_path) if autofix_path.exists() else {}
    font_subs = autofix_data.get("font_substitutions", [])
    font_sub_md = ""
    if font_subs:
        sub_lines = "\n".join(
            f"- `{fs['file']}:{fs['line']}`: `{fs['original']}` -> `{fs['substitute']}` ({fs['reason']})"
            for fs in font_subs
        )
        font_sub_md = f"\n## 4b. Host Font Substitutions (Cross-Platform CJK Compatibility)\n\n{sub_lines}\n"

    index_tool_label = "makeindex" if uses_index else "none"
    index_ver_label = build_manifest.get("index_version") or ("detected" if uses_index else "not invoked")

    step_cmds: List[str] = []
    if tex_workdir and tex_workdir != ".":
        step_cmds.append(f'cd "{tex_workdir}"')
    step_cmds.append(f'{engine} {flags} "{main_name}"')
    if bib_tool == "bibtex":
        step_cmds.append(f'bibtex "{jobname}" || {{ rc=$?; [ "$rc" -eq 1 ] || exit "$rc"; }}')
    elif bib_tool == "biber":
        step_cmds.append(f'biber "{jobname}"')
    if uses_index:
        step_cmds.append(f'makeindex "{jobname}.idx"')
    step_cmds.append(f'{engine} {flags} "{main_name}"')
    if uses_index:
        step_cmds.append(f'makeindex "{jobname}.idx"')
    step_cmds.append(f'{engine} {flags} "{main_name}"')
    step_cmds_block = "\n".join(step_cmds)

    repro_md = (
        "# LaTeX Build Reproducibility Specification\n\n"
        "## 1. Toolchain & Environment\n\n"
        f"- **Timestamp (UTC)**: `{build_manifest['built_at']}`\n"
        f"- **Build Status**: `{build_manifest['status']}` (converged: `{build_manifest['converged']}`)\n"
        f"- **TeX Engine**: `{engine}` — `{build_manifest.get('engine_version') or 'unavailable'}`\n"
        f"- **Bibliography Processor**: `{bib_tool}` — `{build_manifest.get('bib_version') or 'not invoked'}` (ok: `{build_manifest.get('bib_ok', True)}`)\n"
        f"- **Index Processor**: `{index_tool_label}` — `{index_ver_label}` (ran: `{bool(build_manifest.get('ran_makeindex', False))}`)\n"
        f"- **Document Class**: `{diagnostics.get('documentclass_version') or 'unparsed'}`\n"
        f"- **Entrypoint**: `{main_tex}`\n"
        f"- **PDF Visual & Geometric QA**: {qa_summary_line}\n\n"
        "## 2. Exact Multi-Pass Execution Sequence\n\n"
        f"{pass_lines}\n\n"
        "## 3. Loaded Packages & Versions\n\n"
        f"{pkg_lines}\n\n"
        "## 4. Embedded PDF Fonts\n\n"
        f"{font_lines}\n"
        f"{font_sub_md}\n"
        "## 5. Source & Output Checksums (SHA-256)\n\n"
        f"- **Compiled PDF**: `{build_manifest.get('pdf_inspection', {}).get('sha256') or 'N/A'}` "
        f"(pages: `{build_manifest.get('pdf_inspection', {}).get('page_count', 0)}`)\n"
        f"{src_hashes}\n\n"
        "## 6. One-Command Reproduction\n\n"
        "```bash\n"
        "bash build.sh\n"
        "# or\n"
        "make all\n"
        "```\n\n"
        "### Clean-Directory Step-by-Step Commands\n\n"
        "```bash\n"
        f"{step_cmds_block}\n"
        "```\n"
    )
    write_utf8(work_dir / "BUILD_REPRODUCIBILITY.md", repro_md)

    diff_base_dir = resolve_diff_baseline_dir(work_dir)
    diffs = compute_unified_diffs(diff_base_dir, work_dir / "project")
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
        ]
        if autofix_data.get("fixes"):
            sections_md.append("## Automated Safe Pre-Flight Fixes Applied\n")
            for fx in autofix_data["fixes"]:
                sections_md.append(
                    f"- `[{fx['rule_id']}]` `{fx['file']}:{fx['line']}`: `{fx['before']}` -> `{fx['after']}` ({fx['reason']})"
                )
            sections_md.append("")
        sections_md.extend(
            [
                "## Summary Table\n",
                "| File | Action | +Lines | -Lines |",
                "| --- | --- | ---: | ---: |",
            ]
        )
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
    max_passes: int = 5,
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

    if not toolchain["compiler_available"] or not toolchain["tools"].get(chosen_engine, {}).get("available"):
        if logs_dir.exists():
            shutil.rmtree(logs_dir)
        logs_dir.mkdir(parents=True, exist_ok=True)
        diagnostics = diagnose_project(work_dir=work_dir)
        build_manifest = {
            "schema_version": "2.0",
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
            "bib_ok": True,
            "index_tool": "none",
            "index_version": None,
            "ran_makeindex": False,
            "pass_count": 0,
            "passes": [],
            "pdf_inspection": {
                "exists": False,
                "page_count": 0,
                "rendered_previews": [],
                "unresolved_placeholders_in_pdf": [],
                "layout_qa": {"checked": False, "passed": False, "issues": []},
            },
            "source_checksums": source_checksums,
        }
        write_json(work_dir / "build_manifest.json", build_manifest)
        write_reproducibility_suite(work_dir, build_manifest, diagnostics)
        return build_manifest

    if not main_tex:
        diagnostics = diagnose_project(work_dir=work_dir)
        build_manifest = {
            "schema_version": "2.0",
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
            "bib_ok": True,
            "index_tool": "none",
            "index_version": None,
            "ran_makeindex": False,
            "pass_count": 0,
            "passes": [],
            "pdf_inspection": {
                "exists": False,
                "page_count": 0,
                "rendered_previews": [],
                "unresolved_placeholders_in_pdf": [],
                "layout_qa": {"checked": False, "passed": False, "issues": []},
            },
            "source_checksums": source_checksums,
        }
        write_json(work_dir / "build_manifest.json", build_manifest)
        write_reproducibility_suite(work_dir, build_manifest, diagnostics)
        return build_manifest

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

    # Configure writable caches + recursive TEXINPUTS/BIBINPUTS/BSTINPUTS over build_stage/
    tex_env = prepare_tex_runtime_env(work_dir, toolchain=toolchain, stage_dir=stage_dir)
    step_timeout = max(timeout_sec, 150) if chosen_engine in {"xelatex", "lualatex"} else timeout_sec

    passes: List[Dict[str, Any]] = []
    converged = False

    # Pass 1
    p1 = _run_step(tex_cmd, cwd=stage_workdir, timeout_sec=step_timeout, env=tex_env)
    p1["step_type"] = "latex_pass_1"
    passes.append(p1)
    prev_hash = _hash_stage_state(stage_workdir)
    stage_log = stage_workdir / f"{jobname}.log"
    stage_blg = stage_workdir / f"{jobname}.blg"
    stage_pdf = stage_workdir / f"{jobname}.pdf"

    # Bibliography pass
    ran_bib = False
    bib_exit = 0
    bib_runs = 0
    if chosen_bib == "bibtex" and toolchain["tools"]["bibtex"]["available"] and _aux_needs_bibtex(stage_workdir):
        bib_bin = toolchain["tools"]["bibtex"]["path"]
        pb = _run_step([bib_bin, jobname], cwd=stage_workdir, timeout_sec=timeout_sec, env=tex_env)
        pb["step_type"] = "bibtex"
        passes.append(pb)
        ran_bib = True
        bib_runs += 1
        bib_exit = pb["exit_code"]
    elif chosen_bib == "biber" and toolchain["tools"]["biber"]["available"] and (stage_workdir / f"{jobname}.bcf").exists():
        biber_bin = toolchain["tools"]["biber"]["path"]
        pb = _run_step([biber_bin, jobname], cwd=stage_workdir, timeout_sec=max(timeout_sec, 120), env=tex_env)
        pb["step_type"] = "biber"
        passes.append(pb)
        ran_bib = True
        bib_runs += 1
        bib_exit = pb["exit_code"]

    # Optional makeindex pass if document writes a non-empty .idx index
    idx_file = stage_workdir / f"{jobname}.idx"
    ran_index = False
    used_makeindex = False
    makeindex_runs = 0
    last_idx_hash: Optional[str] = None
    if idx_file.exists() and idx_file.stat().st_size > 0 and toolchain["tools"].get("makeindex", {}).get("available"):
        mi_bin = toolchain["tools"]["makeindex"]["path"]
        pmi = _run_step([mi_bin, f"{jobname}.idx"], cwd=stage_workdir, timeout_sec=60, env=tex_env)
        pmi["step_type"] = "makeindex"
        passes.append(pmi)
        ran_index = True
        used_makeindex = True
        makeindex_runs += 1
        last_idx_hash = sha256_file(idx_file)

    bib_eval = _evaluate_bib_ok(chosen_bib if ran_bib else "none", bib_exit, stage_blg)
    bib_ok = bib_eval["bib_ok"]

    # Subsequent convergent LaTeX passes (skip extra passes if Pass 1 already failed with TeX errors)
    tex_pass_num = 1
    if p1["exit_code"] != 0:
        converged = False
    else:
        while tex_pass_num < max_passes:
            rerun_flag = _log_requests_rerun(stage_log)
            need_more = ran_bib or ran_index or rerun_flag
            if tex_pass_num == 1 and not need_more:
                aux_file = stage_workdir / f"{jobname}.aux"
                if aux_file.exists() and "\\newlabel{" in read_text_safe(aux_file)[0]:
                    need_more = True
            if not need_more:
                converged = (not rerun_flag) and bib_ok
                break

            tex_pass_num += 1
            ran_bib = False
            ran_index = False
            pn = _run_step(tex_cmd, cwd=stage_workdir, timeout_sec=step_timeout, env=tex_env)
            pn["step_type"] = f"latex_pass_{tex_pass_num}"
            passes.append(pn)
            if pn["exit_code"] != 0:
                converged = False
                break

            # If biblatex requests a second Biber pass after Pass 2, run it cleanly once
            if (
                chosen_bib == "biber"
                and bib_runs < 2
                and _log_requests_biber_rerun(stage_log)
                and toolchain["tools"]["biber"]["available"]
            ):
                biber_bin = toolchain["tools"]["biber"]["path"]
                pb2 = _run_step([biber_bin, jobname], cwd=stage_workdir, timeout_sec=max(timeout_sec, 120), env=tex_env)
                pb2["step_type"] = "biber_rerun"
                passes.append(pb2)
                bib_runs += 1
                bib_exit = pb2["exit_code"]
                bib_eval = _evaluate_bib_ok("biber", bib_exit, stage_blg)
                bib_ok = bib_eval["bib_ok"]
                ran_bib = True
                prev_hash = _hash_stage_state(stage_workdir)
                continue

            # If .idx changed after Pass 2+ (e.g., TOC or bibliography shifted pagination), re-run makeindex once
            if (
                idx_file.exists()
                and idx_file.stat().st_size > 0
                and makeindex_runs < 2
                and toolchain["tools"].get("makeindex", {}).get("available")
            ):
                cur_idx_hash = sha256_file(idx_file)
                if cur_idx_hash != last_idx_hash:
                    mi_bin = toolchain["tools"]["makeindex"]["path"]
                    pmi2 = _run_step([mi_bin, f"{jobname}.idx"], cwd=stage_workdir, timeout_sec=60, env=tex_env)
                    pmi2["step_type"] = "makeindex_rerun"
                    passes.append(pmi2)
                    used_makeindex = True
                    ran_index = True
                    makeindex_runs += 1
                    last_idx_hash = cur_idx_hash
                    prev_hash = _hash_stage_state(stage_workdir)
                    continue

            new_hash = _hash_stage_state(stage_workdir)
            still_rerun = _log_requests_rerun(stage_log)
            if new_hash == prev_hash and not still_rerun:
                converged = bib_ok
                break
            prev_hash = new_hash

    final_tex_passes = [p for p in passes if p["step_type"].startswith("latex_pass_")]
    final_exit_code = final_tex_passes[-1]["exit_code"] if final_tex_passes else 1

    # Archive logs & aux files into build_logs/
    for log_ext in ("*.log", "*.blg", "*.fls", "*.aux", "*.bbl", "*.bcf", "*.out", "*.toc", "*.ilg"):
        for f_art in stage_workdir.glob(log_ext):
            if f_art.is_file():
                shutil.copy2(f_art, logs_dir / f_art.name)

    out_pdf_path = compiled_dir / f"{jobname}.pdf"
    if stage_pdf.exists() and stage_pdf.stat().st_size > 0:
        shutil.copy2(stage_pdf, out_pdf_path)

    pdf_inspection = inspect_and_render_pdf(
        pdf_path=out_pdf_path,
        previews_dir=previews_dir,
        toolchain=toolchain,
        dpi=dpi,
    )

    is_clean_tex_build = (
        final_exit_code == 0 and bool(pdf_inspection.get("exists")) and int(pdf_inspection.get("page_count", 0)) > 0
    )
    diagnostics = diagnose_project(
        work_dir=work_dir,
        pdf_layout_qa=pdf_inspection.get("layout_qa"),
        clean_tex_build=is_clean_tex_build,
    )
    if final_exit_code == 0 and bib_ok and pdf_inspection["exists"] and not diagnostics["summary"]["rerun_needed"]:
        converged = True
        status = "compiled" if diagnostics["summary"]["primary_error_count"] == 0 else "compiled_with_issues"
    elif pdf_inspection["exists"]:
        status = "compiled_with_errors"
    else:
        status = "failed"

    build_manifest = {
        "schema_version": "2.0",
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
        "bib_ok": bib_ok,
        "bib_warning_count": bib_eval["warning_count"],
        "index_tool": "makeindex" if used_makeindex else "none",
        "index_version": toolchain["tools"].get("makeindex", {}).get("version") if used_makeindex else None,
        "ran_makeindex": used_makeindex,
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
    parser = argparse.ArgumentParser(description="Run convergent multi-pass LaTeX build, PyMuPDF layout QA, and PNG previews.")
    parser.add_argument("--work-dir", type=Path, default=DEFAULT_WORK_DIR)
    parser.add_argument("--input-dir", type=Path, default=DEFAULT_INPUT_DIR)
    parser.add_argument("--engine", choices=["auto", "pdflatex", "xelatex", "lualatex"], default="auto")
    parser.add_argument("--bib-tool", choices=["auto", "bibtex", "biber", "none"], default="auto")
    parser.add_argument("--main", type=str, default=None)
    parser.add_argument("--max-passes", type=int, default=5)
    parser.add_argument("--timeout", type=int, default=90)
    parser.add_argument("--dpi", type=int, default=150)
    parser.add_argument("--simulate-no-compiler", action="store_true")
    parser.add_argument("--allow-failure", action="store_true")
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


if __name__ == "__main__":
    raise SystemExit(main())
