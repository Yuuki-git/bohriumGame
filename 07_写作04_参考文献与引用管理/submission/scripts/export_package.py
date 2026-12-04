#!/usr/bin/env python3
"""Package final deliverables, human-readable ledgers, optional DOCX previews, and contract-compliant result.json."""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse
import html as _html
import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional

from common import (
    assess_input_parse,
    build_document_structure,
    build_verification,
    find_contract_placeholder_leaks,
    output_relative_path,
    preserve_output_contract,
    read_json,
    read_text,
    result_sources,
    sha256_file,
    utc_now_iso,
    write_json_atomic,
    write_text_atomic,
)


def _try_render_docx_preview(docx_path: Path, previews_dir: Path) -> Dict[str, Any]:
    """Render real PDF/PNG previews for an editable DOCX deliverable when tools are available."""
    previews_dir.mkdir(parents=True, exist_ok=True)
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    pdf_path = previews_dir / f"{docx_path.stem}.pdf"
    png_paths: List[str] = []

    if soffice:
        try:
            proc = subprocess.run(
                [soffice, "--headless", "--convert-to", "pdf", "--outdir", str(previews_dir), str(docx_path)],
                capture_output=True,
                text=True,
                timeout=90,
                check=False,
            )
            if proc.returncode == 0 and pdf_path.exists():
                png_paths = _render_pdf_to_pngs(pdf_path, previews_dir)
                return {
                    "rendered": True,
                    "renderer": "libreoffice_soffice",
                    "pdf": f"previews/{pdf_path.name}",
                    "pngs": png_paths,
                }
        except Exception as exc:
            soffice_err = str(exc)
    else:
        soffice_err = "soffice_not_installed"

    # Fallback 1: render clean multi-page PDF + PNG preview directly via PyMuPDF (CJK-safe!)
    try:
        import docx  # type: ignore
        try:
            import pymupdf as _pdf_mod  # type: ignore
        except ImportError:
            import fitz as _pdf_mod  # type: ignore

        doc = docx.Document(str(docx_path))
        html_blocks: List[str] = [
            "<html><head><style>"
            "body { font-family: 'china-ss', sans-serif; font-size: 10.5pt; line-height: 1.5; }"
            "h1, h2, h3 { font-family: 'china-ss', sans-serif; margin-top: 12pt; margin-bottom: 6pt; }"
            "p { margin-top: 0; margin-bottom: 7pt; }"
            "</style></head><body>"
        ]
        for para in doc.paragraphs:
            if not para.text.strip():
                continue
            style_l = (para.style.name if para.style else "").lower()
            parts: List[str] = []
            for run in para.runs:
                esc = _html.escape(run.text or "")
                if not esc:
                    continue
                if run.font.superscript:
                    esc = f"<sup>{esc}</sup>"
                if run.bold:
                    esc = f"<b>{esc}</b>"
                if run.italic:
                    esc = f"<i>{esc}</i>"
                parts.append(esc)
            inner = "".join(parts) if parts else _html.escape(para.text)
            tag = "h2" if ("heading" in style_l or "title" in style_l) else "p"
            html_blocks.append(f"<{tag}>{inner}</{tag}>")
        html_blocks.append("</body></html>")

        mediabox = _pdf_mod.paper_rect("a4")
        where = mediabox + (48, 48, -48, -48)
        story = _pdf_mod.Story(html="\n".join(html_blocks))
        writer = _pdf_mod.DocumentWriter(str(pdf_path))
        more = 1
        while more:
            dev = writer.begin_page(mediabox)
            more, _ = story.place(where)
            story.draw(dev)
            writer.end_page()
        writer.close()

        png_paths = _render_pdf_to_pngs(pdf_path, previews_dir)
        return {
            "rendered": True,
            "renderer": "pymupdf_story_fallback",
            "note": f"LibreOffice unavailable ({soffice_err}); generated real CJK-safe PDF/PNG preview via PyMuPDF.",
            "pdf": f"previews/{pdf_path.name}",
            "pngs": png_paths,
        }
    except Exception:
        pass

    # Fallback 2: render plain text preview PDF via reportlab + PNG via PyMuPDF if installed
    try:
        import docx  # type: ignore
        from reportlab.lib.pagesizes import A4  # type: ignore
        from reportlab.pdfgen import canvas  # type: ignore

        doc = docx.Document(str(docx_path))
        c = canvas.Canvas(str(pdf_path), pagesize=A4)
        _, height = A4
        y = height - 48
        c.setFont("Helvetica", 10)
        for para in doc.paragraphs:
            txt = para.text.strip()
            if not txt:
                y -= 8
                continue
            safe_txt = txt.encode("latin-1", errors="replace").decode("latin-1")
            for chunk_start in range(0, len(safe_txt), 90):
                line = safe_txt[chunk_start : chunk_start + 90]
                if y < 48:
                    c.showPage()
                    c.setFont("Helvetica", 10)
                    y = height - 48
                c.drawString(42, y, line)
                y -= 14
            y -= 4
        c.save()
        png_paths = _render_pdf_to_pngs(pdf_path, previews_dir)
        return {
            "rendered": True,
            "renderer": "reportlab_fallback_plain_preview",
            "note": f"LibreOffice unavailable ({soffice_err}); generated fallback preview PDF/PNG.",
            "pdf": f"previews/{pdf_path.name}",
            "pngs": png_paths,
        }
    except Exception as exc:
        return {
            "rendered": False,
            "renderer": "unavailable",
            "note": f"Could not render DOCX preview (soffice={soffice_err}; fallback={exc}).",
            "pdf": None,
            "pngs": [],
        }


def _try_render_tex_preview(tex_path: Path, work_dir: Path, previews_dir: Path) -> Dict[str, Any]:
    """Render real PDF/PNG previews for an editable LaTeX (.tex) deliverable via xelatex/pdflatex or PyMuPDF fallback."""
    previews_dir.mkdir(parents=True, exist_ok=True)
    pdf_path = previews_dir / f"{tex_path.stem}.pdf"
    latex_bin = shutil.which("xelatex") or shutil.which("pdflatex")
    bibtex_bin = shutil.which("bibtex")
    latex_err = "latex_compiler_not_installed"

    if latex_bin:
        try:
            with tempfile.TemporaryDirectory(prefix="tex_prev_") as tmp:
                tmp_dir = Path(tmp)
                tmp_tex = tmp_dir / tex_path.name
                shutil.copy2(tex_path, tmp_tex)
                for bib_cand in (work_dir / "references_canonical.bib",):
                    if bib_cand.exists():
                        shutil.copy2(bib_cand, tmp_dir / bib_cand.name)
                cmd = [latex_bin, "-interaction=nonstopmode", "-halt-on-error", tmp_tex.name]
                p1 = subprocess.run(cmd, cwd=str(tmp_dir), capture_output=True, text=True, timeout=60, check=False)
                if bibtex_bin and (tmp_dir / f"{tex_path.stem}.aux").exists() and (tmp_dir / "references_canonical.bib").exists():
                    subprocess.run([bibtex_bin, tex_path.stem], cwd=str(tmp_dir), capture_output=True, text=True, timeout=30, check=False)
                    subprocess.run(cmd, cwd=str(tmp_dir), capture_output=True, text=True, timeout=60, check=False)
                    subprocess.run(cmd, cwd=str(tmp_dir), capture_output=True, text=True, timeout=60, check=False)
                built_pdf = tmp_dir / f"{tex_path.stem}.pdf"
                if built_pdf.exists() and built_pdf.stat().st_size > 200:
                    shutil.copy2(built_pdf, pdf_path)
                    png_paths = _render_pdf_to_pngs(pdf_path, previews_dir)
                    return {
                        "rendered": True,
                        "renderer": Path(latex_bin).name,
                        "pdf": f"previews/{pdf_path.name}",
                        "pngs": png_paths,
                    }
                latex_err = f"{Path(latex_bin).name}_rc={p1.returncode}"
        except Exception as exc:
            latex_err = str(exc)

    # CJK-safe PyMuPDF Story fallback for LaTeX preview
    try:
        try:
            import pymupdf as _pdf_mod  # type: ignore
        except ImportError:
            import fitz as _pdf_mod  # type: ignore

        tex_src = read_text(tex_path)
        m_body = re.search(r"\\begin\{document\}(.*?)\\end\{document\}", tex_src, re.S)
        body = m_body.group(1) if m_body else tex_src
        html_blocks: List[str] = [
            "<html><head><style>"
            "body { font-family: 'china-ss', sans-serif; font-size: 10.5pt; line-height: 1.5; }"
            "h2 { margin-top: 12pt; margin-bottom: 6pt; }"
            "p { margin-top: 0; margin-bottom: 7pt; }"
            "</style></head><body>"
        ]
        for raw_para in re.split(r"\n\s*\n", body):
            s = raw_para.strip()
            if not s or s.startswith("%"):
                continue
            m_sec = re.match(r"^\\(?:sub)*section\*?\{([^}]+)\}", s)
            if m_sec:
                html_blocks.append(f"<h2>{_html.escape(m_sec.group(1))}</h2>")
                rest = s[m_sec.end() :].strip()
                if rest:
                    html_blocks.append(f"<p>{_html.escape(rest)}</p>")
            else:
                clean = re.sub(r"\\(?:bibliographystyle|bibliography)\{[^}]*\}", "", s).strip()
                if clean:
                    html_blocks.append(f"<p>{_html.escape(clean)}</p>")
        ref_md = work_dir / "references_formatted.md"
        if ref_md.exists():
            html_blocks.append("<h2>Synchronized References</h2>")
            for ln in read_text(ref_md).splitlines():
                st = ln.strip()
                if st and not st.startswith("#"):
                    html_blocks.append(f"<p>{_html.escape(st)}</p>")
        html_blocks.append("</body></html>")

        mediabox = _pdf_mod.paper_rect("a4")
        where = mediabox + (48, 48, -48, -48)
        story = _pdf_mod.Story(html="\n".join(html_blocks))
        writer = _pdf_mod.DocumentWriter(str(pdf_path))
        more = 1
        while more:
            dev = writer.begin_page(mediabox)
            more, _ = story.place(where)
            story.draw(dev)
            writer.end_page()
        writer.close()
        png_paths = _render_pdf_to_pngs(pdf_path, previews_dir)
        return {
            "rendered": True,
            "renderer": "pymupdf_story_tex_fallback",
            "note": f"LaTeX compiler fallback ({latex_err}); generated real PDF/PNG preview via PyMuPDF.",
            "pdf": f"previews/{pdf_path.name}",
            "pngs": png_paths,
        }
    except Exception as exc:
        return {
            "rendered": False,
            "renderer": "unavailable",
            "note": f"Could not render LaTeX preview ({latex_err}; fallback={exc}).",
            "pdf": None,
            "pngs": [],
        }


def _render_pdf_to_pngs(pdf_path: Path, out_dir: Path, max_pages: int = 5) -> List[str]:
    pngs: List[str] = []
    try:
        try:
            import pymupdf as _pdf_mod  # type: ignore
        except ImportError:
            import fitz as _pdf_mod  # type: ignore
        doc = _pdf_mod.open(str(pdf_path))
        for i in range(min(len(doc), max_pages)):
            pix = doc[i].get_pixmap(dpi=150)
            out_png = out_dir / f"{pdf_path.stem}_page_{i + 1}.png"
            pix.save(str(out_png))
            pngs.append(f"previews/{out_png.name}")
        doc.close()
        return pngs
    except Exception:
        pass
    pdftoppm = shutil.which("pdftoppm")
    if pdftoppm:
        try:
            prefix = out_dir / f"{pdf_path.stem}_page"
            subprocess.run(
                [pdftoppm, "-png", "-r", "150", "-f", "1", "-l", str(max_pages), str(pdf_path), str(prefix)],
                capture_output=True,
                timeout=60,
                check=False,
            )
            for p in sorted(out_dir.glob(f"{pdf_path.stem}_page*.png")):
                pngs.append(f"previews/{p.name}")
        except Exception:
            pass
    return pngs


def _md_escape(text: str) -> str:
    return (text or "").replace("|", "\\|").replace("\n", " ").strip()


def build_dedup_and_sync_report(
    manifest: Dict[str, Any],
    dedup: Dict[str, Any],
    meta_audit: Dict[str, Any],
    renum: Dict[str, Any],
    audit: Dict[str, Any],
) -> str:
    dsum = dedup.get("summary", {})
    msum = meta_audit.get("summary", {})
    asum = audit.get("score_summary", {})

    lines: List[str] = [
        "# Deduplication, Synchronization, and Verification Report",
        "",
        f"- **Case ID**: `{manifest.get('case_id', 'unknown')}`",
        f"- **Target Style**: `{renum.get('target_style', manifest.get('target_style', ''))}` (`{renum.get('notation_mode', '')}`)",
        f"- **Audit Verdict**: **{audit.get('overall_status', 'UNKNOWN')}** ({asum.get('axes_passed', 0)}/{asum.get('axes_total', 7)} axes passed, {asum.get('error_count', 0)} errors, {asum.get('warning_count', 0)} warnings)",
        f"- **External Verification Policy**: Offline-safe (`external_verification: offline_not_queried`; zero fabricated online checks)",
        "",
        "## 1. Pipeline Summary",
        "",
        "| Metric | Count |",
        "| --- | ---: |",
        f"| Raw Library Records Ingested | {dsum.get('raw_records', 0)} |",
        f"| Canonical Deduplicated Records | {dsum.get('canonical_records', 0)} |",
        f"| Duplicates Collapsed | {dsum.get('duplicates_collapsed', 0)} |",
        f"| Preprint-to-Published Upgrades | {dsum.get('preprint_upgrades_count', 0)} |",
        f"| Bilingual CN/EN Merges | {dsum.get('bilingual_merges_count', 0)} |",
        f"| Homonymous-Author Near-Duplicates Protected (Not Merged) | {dsum.get('rejected_near_duplicates_count', 0)} |",
        f"| Final Cited References in Manuscript | {renum.get('total_cited_references', 0)} |",
        f"| Total In-Text Citation Occurrences | {renum.get('total_in_text_citations', 0)} |",
        f"| Records Requiring Manual Metadata Confirmation | {msum.get('needs_manual_confirmation', 0)} |",
        "",
        "## 2. Explainable Deduplication Merges",
        "",
    ]

    clusters = dedup.get("merged_clusters", [])
    if clusters:
        lines.extend([
            "| Canonical ID | Citekey | Merged Raw IDs | Winning Raw ID | Merge Rules & Confidence | Preprint / Bilingual Provenance |",
            "| --- | --- | --- | --- | --- | --- |",
        ])
        for cl in clusters:
            rules = "; ".join(f"{e['rule']} ({e['confidence']})" for e in cl.get("merge_edges", []))
            prov_bits = []
            if cl.get("preprint_provenance"):
                pp = cl["preprint_provenance"]
                prov_bits.append(f"Upgraded preprint {pp.get('preprint_raw_id')} ({pp.get('preprint_arxiv_id') or pp.get('preprint_venue')}) -> published")
            if cl.get("bilingual_merged"):
                prov_bits.append("Bilingual CN/EN merged (both language titles preserved)")
            prov_str = "; ".join(prov_bits) or "Standard multi-source merge"
            lines.append(
                f"| `{cl['canonical_id']}` | `{cl['citekey']}` | {', '.join(cl.get('merged_raw_ids', []))} | `{cl.get('winning_raw_id')}` | {_md_escape(rules)} | {_md_escape(prov_str)} |"
            )
    else:
        lines.append("No duplicate clusters were merged.")

    lines.extend(["", "## 3. Homonymous-Author & Near-Duplicate Non-Merge Protection", ""])
    rejected = dedup.get("rejected_near_duplicates", [])
    if rejected:
        lines.extend([
            "| Record A | Record B | Reason | Explanation |",
            "| --- | --- | --- | --- |",
        ])
        for rj in rejected:
            lines.append(
                f"| `{rj['raw_id_a']}` ({_md_escape(rj.get('title_a', '')[:45])}) | `{rj['raw_id_b']}` ({_md_escape(rj.get('title_b', '')[:45])}) | `{rj['reason']}` | {_md_escape(rj.get('explanation', ''))} |"
            )
    else:
        lines.append("No homonymous-author near-duplicate conflicts detected.")

    lines.extend(["", "## 4. Atomic Renumbering & Synchronization Diff", ""])
    rentries = renum.get("entries", [])
    if rentries:
        lines.extend([
            "| Final # / Key | Canonical ID | Old Keys/Numbers | Change Type | First Block | Cites | Title |",
            "| --- | --- | --- | --- | --- | ---: | --- |",
        ])
        for e in rentries:
            num_disp = f"[{e['new_number']}]" if e.get("new_number") is not None else f"`{e['citekey']}`{e.get('year_suffix', '')}"
            old_disp = ", ".join(e.get("old_keys") or []) or "(new)"
            lines.append(
                f"| {num_disp} | `{e['canonical_id']}` | {_md_escape(old_disp)} | `{e['change_type']}` | `{e.get('first_appearance_block', '')}` | {e.get('cite_count', 0)} | {_md_escape(e.get('title', '')[:70])} |"
            )
    else:
        lines.append("No cited references in synchronized manuscript.")

    removed = renum.get("removed_old_references", [])
    if removed:
        lines.extend(["", "### Removed / Uncited Prior References", ""])
        for rm in removed:
            lines.append(f"- Old key `{rm['old_key']}` (previous canonical: `{rm.get('previous_canonical_id')}`): `{rm['reason']}`")

    lines.extend(["", "## 5. Metadata Audit & Manual Confirmation Items", ""])
    manual_items = audit.get("manual_confirmation_items", [])
    meta_records = [r for r in meta_audit.get("records", []) if r.get("needs_manual_confirmation")]
    if meta_records:
        lines.extend([
            "| Canonical ID | Citekey | Verification Status | Issues Requiring Human Confirmation |",
            "| --- | --- | --- | --- |",
        ])
        for mr in meta_records:
            iss = "; ".join(i["detail"] for i in mr.get("issues", []))
            lines.append(f"| `{mr['canonical_id']}` | `{mr['citekey']}` | `{mr['verification_status']}` | {_md_escape(iss)} |")
    else:
        lines.append("All canonical records passed internal metadata completeness and DOI syntax checks (offline external DOI lookup not queried).")

    if manual_items:
        lines.extend(["", "### Additional Reviewer Confirmation Checklist", ""])
        for mi in manual_items:
            lines.append(f"- **[{mi.get('category')}]** `{mi.get('canonical_id')}`: {_md_escape(mi.get('reason') or '; '.join(mi.get('issues', [])))}")

    return "\n".join(lines) + "\n"


def build_claim_alignment_ledger(plan: Dict[str, Any], analysis: Dict[str, Any]) -> str:
    alignments = plan.get("claim_alignments") or []
    lines: List[str] = [
        "# Claim-to-Reference Alignment Ledger",
        "",
        "Every cited sentence in the synchronized manuscript is paired with its cited canonical record and actual library metadata/abstract excerpt.",
        "",
    ]
    if alignments:
        lines.extend([
            "| Point ID | Block | Ref | Verdict | Manuscript Claim Sentence | Evidence Basis & Library Excerpt |",
            "| --- | --- | --- | --- | --- | --- |",
        ])
        for al in alignments:
            ref_disp = f"[{al['assigned_number']}] `{al.get('citekey', '')}`" if al.get("assigned_number") is not None else f"`{al.get('citekey', '')}`"
            ev = f"{al.get('evidence_basis', '')} — {al.get('library_excerpt', '')}"
            lines.append(
                f"| `{al.get('citation_point_id', '')}` | `{al.get('block_id', '')}` | {ref_disp} | `{al.get('alignment_status', '')}` | {_md_escape(al.get('sentence_text', '')[:150])} | {_md_escape(ev[:220])} |"
            )
    else:
        lines.append("No cited claim alignment records available.")

    cands = analysis.get("claim_candidates") or []
    if cands:
        lines.extend([
            "",
            "## Uncited Sentences Flagged During Initial Analysis (Reference Gaps)",
            "",
            "| Sentence ID | Block | Sentence | Top Library Candidates |",
            "| --- | --- | --- | --- |",
        ])
        for c in cands:
            top = ", ".join(f"`{r['canonical_id']}` ({r['citekey']}, score={r['score']})" for r in c.get("candidate_references", [])) or "None in library"
            lines.append(f"| `{c['sentence_id']}` | `{c['block_id']}` | {_md_escape(c['sentence_text'][:140])} | {top} |")

    return "\n".join(lines) + "\n"


def _mirror_requested_output_files(
    requested_files: List[str],
    output_dir: Path,
    synced_ms_path: Optional[Path],
    artifacts: List[Dict[str, Any]],
) -> List[str]:
    """Mirror generated deliverables to any explicit filenames requested in case.json or task.md."""
    mirrored: List[str] = []
    output_dir = output_dir.resolve()
    existing_names = {a["path"] for a in artifacts}
    try:
        previous_result = read_json(output_dir / "result.json")
    except (OSError, ValueError):
        previous_result = {}
    managed_mirrors = {
        item.get("path"): item.get("sha256")
        for item in previous_result.get("artifacts", [])
        if item.get("role") == "requested_output_mirror"
    } if isinstance(previous_result, dict) else {}

    for req_name in requested_files:
        dest = _requested_output_path(output_dir, req_name)
        if dest is None or req_name in existing_names:
            continue
        ext = dest.suffix.lower()
        words = set(re.split(r"[\W_]+", dest.stem.lower()))
        src_cand: Optional[Path] = None

        if ext == ".bib":
            src_cand = output_dir / "references_canonical.bib"
        elif ext == ".ris":
            src_cand = output_dir / "references_canonical.ris"
        elif ext == ".docx":
            if synced_ms_path and synced_ms_path.suffix.lower() == ".docx" and synced_ms_path.exists():
                src_cand = synced_ms_path
        elif ext == ".tex":
            if synced_ms_path and synced_ms_path.suffix.lower() == ".tex" and synced_ms_path.exists():
                src_cand = synced_ms_path
        elif ext in (".pdf", ".png"):
            previews = [a["path"] for a in artifacts if a["role"].endswith(f"_preview_{ext[1:]}")]
            if len(previews) == 1:
                src_cand = output_dir / previews[0]
        elif ext == ".json":
            if words & {"dedup", "deduplication", "duplicates", "merge"}:
                src_cand = output_dir / "dedup_decisions.json"
            elif words & {"renum", "renumber", "renumbering"} or "map" in words and "sync" in words:
                src_cand = output_dir / "renumbering_map.json"
            elif words & {"meta", "metadata", "anomalies"}:
                src_cand = output_dir / "metadata_audit.json"
            elif words & {"audit", "verification"}:
                src_cand = output_dir / "citation_audit_report.json"
            elif words & {"csl", "bib", "bibliography", "references", "refs"} and not words & {"report", "analysis", "ledger", "manuscript"}:
                src_cand = output_dir / "references_canonical.csl.json"
        elif ext in (".md", ".txt"):
            if words & {"align", "alignment", "ledger"}:
                src_cand = output_dir / "claim_alignment_ledger.md"
            elif words & {"report", "verification", "audit", "dedup", "summary", "log"}:
                src_cand = output_dir / "dedup_and_sync_report.md"
            elif words & {"manuscript", "draft", "稿件", "论文", "主稿"}:
                if synced_ms_path and synced_ms_path.suffix.lower() in (".md", ".txt"):
                    src_cand = synced_ms_path
            elif words & {"ref", "refs", "references", "biblio", "bibliography", "参考文献", "文献"}:
                src_cand = output_dir / "references_formatted.md"
            elif synced_ms_path and synced_ms_path.suffix.lower() in (".md", ".txt"):
                src_cand = synced_ms_path
            else:
                src_cand = output_dir / "references_formatted.md"

        digest = sha256_file(dest) if dest.is_file() else None
        source_digest = sha256_file(src_cand) if src_cand and src_cand.is_file() else None
        refresh = digest is not None and managed_mirrors.get(req_name) == digest and digest != source_digest
        if source_digest and (not dest.exists() or refresh):
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src_cand, dest)
            digest = source_digest
        if digest is None:
            continue
        artifact = {"role": "requested_output", "path": req_name, "size_bytes": dest.stat().st_size, "sha256": digest}
        if digest == source_digest:
            artifact.update(role="requested_output_mirror", mirrored_from=src_cand.name)
            mirrored.append(req_name)
        artifacts.append(artifact)
        existing_names.add(req_name)
    return mirrored


def _requested_output_path(output_dir: Path, name: str) -> Optional[Path]:
    if not output_relative_path(name):
        return None
    dest = output_dir / name
    try:
        if dest.resolve().is_relative_to(output_dir):
            return dest
    except (OSError, RuntimeError):
        pass
    return None


def export_package(
    work_dir: Path,
    output_dir: Path,
    contract_values_path: Optional[Path] = None,
    contract_values: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    work_dir = work_dir.resolve()
    output_dir = output_dir.resolve()
    output_dir.mkdir(parents=True, exist_ok=True)

    manifest = read_json(work_dir / "manifest.json") if (work_dir / "manifest.json").exists() else {}
    canon_data = read_json(work_dir / "library_canonical.json") if (work_dir / "library_canonical.json").exists() else {"records": []}
    raw_snapshot = read_json(work_dir / "library_raw_snapshot.json") if (work_dir / "library_raw_snapshot.json").exists() else None
    dedup = read_json(work_dir / "dedup_decisions.json") if (work_dir / "dedup_decisions.json").exists() else {}
    meta_audit = read_json(work_dir / "metadata_audit.json") if (work_dir / "metadata_audit.json").exists() else {}
    analysis = read_json(work_dir / "manuscript_analysis.json") if (work_dir / "manuscript_analysis.json").exists() else {}
    plan = read_json(work_dir / "citation_plan.json") if (work_dir / "citation_plan.json").exists() else {}
    renum = read_json(work_dir / "renumbering_map.json") if (work_dir / "renumbering_map.json").exists() else {}
    audit = read_json(work_dir / "citation_audit_report.json") if (work_dir / "citation_audit_report.json").exists() else {}

    merged_contract_vals: Dict[str, Any] = {}
    if contract_values_path and Path(contract_values_path).exists():
        loaded_cv = read_json(Path(contract_values_path))
        if isinstance(loaded_cv, dict):
            merged_contract_vals.update(loaded_cv)
    if contract_values:
        merged_contract_vals.update(contract_values)

    artifacts: List[Dict[str, Any]] = []

    def copy_artifact(src: Path, dest_name: str, role: str) -> Optional[Path]:
        if not src.exists():
            return None
        dest = output_dir / dest_name
        if src.resolve() != dest.resolve():
            shutil.copy2(src, dest)
        artifacts.append({
            "role": role,
            "path": dest_name,
            "size_bytes": dest.stat().st_size,
            "sha256": sha256_file(dest),
        })
        return dest

    # 1. Editable synchronized manuscript (+ real PDF/PNG previews for BOTH .docx and .tex)
    preview_info: Optional[Dict[str, Any]] = None
    synced_ms_str = renum.get("synced_manuscript")
    synced_ms_out_name = ""
    dest_ms: Optional[Path] = None
    if synced_ms_str and Path(synced_ms_str).exists():
        src_ms = Path(synced_ms_str)
        synced_ms_out_name = src_ms.name
        dest_ms = copy_artifact(src_ms, src_ms.name, "editable_manuscript")
        if dest_ms and dest_ms.suffix.lower() == ".docx":
            preview_info = _try_render_docx_preview(dest_ms, output_dir / "previews")
        elif dest_ms and dest_ms.suffix.lower() == ".tex":
            preview_info = _try_render_tex_preview(dest_ms, work_dir, output_dir / "previews")
        if preview_info:
            role_pref = "docx" if (dest_ms and dest_ms.suffix.lower() == ".docx") else "tex"
            if preview_info.get("pdf"):
                pdf_file = output_dir / preview_info["pdf"]
                if pdf_file.exists():
                    artifacts.append({"role": f"{role_pref}_preview_pdf", "path": preview_info["pdf"], "size_bytes": pdf_file.stat().st_size, "sha256": sha256_file(pdf_file)})
            for png_rel in preview_info.get("pngs") or []:
                png_file = output_dir / png_rel
                if png_file.exists():
                    artifacts.append({"role": f"{role_pref}_preview_png", "path": png_rel, "size_bytes": png_file.stat().st_size, "sha256": sha256_file(png_file)})

    # 2. Bibliography & structured exports
    dest_bib = copy_artifact(work_dir / "references_formatted.md", "references_formatted.md", "synchronized_bibliography")
    copy_artifact(work_dir / "references_canonical.bib", "references_canonical.bib", "bibtex_export")
    copy_artifact(work_dir / "references_canonical.ris", "references_canonical.ris", "ris_export")
    copy_artifact(work_dir / "references_canonical.csl.json", "references_canonical.csl.json", "csl_json_export")
    copy_artifact(work_dir / "citation_audit_report.json", "citation_audit_report.json", "audit_report_json")
    copy_artifact(work_dir / "metadata_audit.json", "metadata_audit.json", "metadata_audit_json")
    copy_artifact(work_dir / "dedup_decisions.json", "dedup_decisions.json", "dedup_decisions_json")
    copy_artifact(work_dir / "renumbering_map.json", "renumbering_map.json", "renumbering_map_json")

    # 3. Human-readable verification & traceability reports
    dedup_report_md = build_dedup_and_sync_report(manifest, dedup, meta_audit, renum, audit)
    ms_conflicts = analysis.get("manuscript_ref_metadata_conflicts") or []
    if ms_conflicts:
        conflict_lines = ["", "## 6. Manuscript-vs-Library Metadata Discrepancies Detected", ""]
        for mc in ms_conflicts:
            conflict_lines.append(f"- Old Ref `{mc['old_key']}` -> `{mc['canonical_id']}` (`{mc['citekey']}`): {'; '.join(mc['discrepancies'])}")
        dedup_report_md += "\n".join(conflict_lines) + "\n"
    dedup_report_path = output_dir / "dedup_and_sync_report.md"
    write_text_atomic(dedup_report_path, dedup_report_md)
    artifacts.append({
        "role": "dedup_and_sync_report",
        "path": "dedup_and_sync_report.md",
        "size_bytes": dedup_report_path.stat().st_size,
        "sha256": sha256_file(dedup_report_path),
    })

    ledger_md = build_claim_alignment_ledger(plan, analysis)
    ledger_path = output_dir / "claim_alignment_ledger.md"
    write_text_atomic(ledger_path, ledger_md)
    artifacts.append({
        "role": "claim_alignment_ledger",
        "path": "claim_alignment_ledger.md",
        "size_bytes": ledger_path.stat().st_size,
        "sha256": sha256_file(ledger_path),
    })

    # 4. Mirror to any explicit filenames requested in case.json or task.md
    requested_files = manifest.get("requested_output_files") or []
    mirrored_files = _mirror_requested_output_files(requested_files, output_dir, dest_ms, artifacts)
    missing_outputs = [
        name for name in requested_files
        if not ((dest := _requested_output_path(output_dir, name)) and dest.is_file())
    ]

    sources = result_sources(manifest)

    # Build honest uncertainty & limitation entries
    uncertainty: List[Dict[str, Any]] = [
        {
            "type": "offline_external_verification_boundary",
            "severity": "info",
            "message": "Metadata verification was executed deterministically offline against the provided input library snapshot; external online CrossRef/DOI resolution was not fabricated.",
        }
    ]
    for err in audit.get("errors", []):
        uncertainty.append({"type": err["code"], "severity": "error", "axis": err["axis"], "message": err["message"]})
    for warn in audit.get("warnings", []):
        uncertainty.append({"type": warn["code"], "severity": "warning", "axis": warn["axis"], "message": warn["message"]})
    for mi in audit.get("manual_confirmation_items", []):
        uncertainty.append({
            "type": mi.get("category", "manual_confirmation"),
            "severity": "warning",
            "canonical_id": mi.get("canonical_id"),
            "message": mi.get("reason") or "; ".join(mi.get("issues", [])),
        })
    for mc in ms_conflicts:
        uncertainty.append({
            "type": "manuscript_vs_library_metadata_conflict",
            "severity": "warning",
            "canonical_id": mc["canonical_id"],
            "message": f"Original manuscript ref [{mc['old_key']}] conflicted with authoritative library record {mc['citekey']}: {'; '.join(mc['discrepancies'])}.",
        })

    # Build structured change_records
    change_records: List[Dict[str, Any]] = []
    for cl in dedup.get("merged_clusters", []):
        change_records.append({
            "category": "deduplication_merge",
            "canonical_id": cl["canonical_id"],
            "citekey": cl["citekey"],
            "merged_raw_ids": cl["merged_raw_ids"],
            "winning_raw_id": cl["winning_raw_id"],
            "preprint_upgraded": bool(cl.get("preprint_provenance")),
            "bilingual_merged": bool(cl.get("bilingual_merged")),
            "field_conflicts_count": len(cl.get("field_conflicts") or []),
        })
    for op in renum.get("applied_operations", []):
        change_records.append({"category": "citation_edit", **op})
    for ent in renum.get("entries", []):
        if ent.get("change_type") != "unchanged":
            change_records.append({
                "category": "renumbering_sync",
                "canonical_id": ent["canonical_id"],
                "citekey": ent["citekey"],
                "old_keys": ent.get("old_keys", []),
                "new_number": ent.get("new_number"),
                "change_type": ent["change_type"],
            })
    for rm in renum.get("removed_old_references", []):
        change_records.append({"category": "reference_removed", **rm})

    audit_status = audit.get("overall_status", "NOT_RUN")
    parse_status, missing_information = assess_input_parse(
        manifest, analysis or None, raw_snapshot,
    )
    case_status = "partial"
    if parse_status == "failed":
        case_status = "failed" if manifest.get("primary_manuscript") or manifest.get("libraries") else "blocked"
    elif parse_status == "ok" and audit_status in ("PASS", "PASS_WITH_WARNINGS") and renum and (dest_ms or dest_bib):
        case_status = "completed"
    if not audit:
        missing_information.append({"code": "audit_not_run", "message": "A citation audit report is unavailable."})
    if not renum:
        missing_information.append({"code": "sync_not_run", "message": "A synchronized result is unavailable."})
    elif renum.get("unresolved_leftovers"):
        missing_information.append({
            "code": "unresolved_citations",
            "message": f"{len(renum['unresolved_leftovers'])} citation marker(s) need a source or correction.",
        })
    for name in missing_outputs:
        missing_information.append({"code": "missing_requested_output", "path": name, "message": "The requested output file is unavailable."})
    if audit_status == "FAIL":
        missing_information.append({"code": "citation_audit_failed", "message": "See citation_audit_report.json for failed checks."})

    # Populate known contract fields from the actual deliverables.
    canon_by_id = {r["canonical_id"]: r for r in canon_data.get("records", [])}
    formatted_bib_text = read_text(dest_bib) if dest_bib else None
    formatted_lines = [ln.strip() for ln in (formatted_bib_text or "").splitlines() if ln.strip() and not ln.strip().startswith("#")]
    structured_refs: List[Dict[str, Any]] = []
    for idx, ent in enumerate(renum.get("entries") or []):
        rec = canon_by_id.get(ent["canonical_id"], {})
        structured_refs.append({
            "canonical_id": ent["canonical_id"],
            "citekey": ent["citekey"],
            "number": ent.get("new_number"),
            "title": rec.get("title") or ent.get("title", ""),
            "authors": [a.get("full") or a.get("family", "") for a in (rec.get("authors") or [])],
            "venue": rec.get("venue", ""),
            "year": rec.get("year"),
            "volume": rec.get("volume", ""),
            "issue": rec.get("issue", ""),
            "pages": rec.get("pages", ""),
            "doi": rec.get("doi", ""),
            "verification_status": rec.get("verification_status", ""),
            "formatted": formatted_lines[idx] if idx < len(formatted_lines) else "",
        })
    if not renum and canon_data.get("records"):
        for idx, rec in enumerate(canon_data["records"]):
            structured_refs.append({
                "canonical_id": rec["canonical_id"],
                "citekey": rec["citekey"],
                "number": idx + 1,
                "title": rec.get("title", ""),
                "authors": [a.get("full") or a.get("family", "") for a in (rec.get("authors") or [])],
                "venue": rec.get("venue", ""),
                "year": rec.get("year"),
                "doi": rec.get("doi", ""),
                "verification_status": rec.get("verification_status", ""),
                "formatted": formatted_lines[idx] if idx < len(formatted_lines) else "",
            })

    ms_text_str = None
    if dest_ms and dest_ms.suffix.lower() in (".md", ".txt", ".tex") and dest_ms.exists():
        ms_text_str = read_text(dest_ms)

    consolidated_issues: List[Dict[str, Any]] = []
    for err in audit.get("errors", []):
        consolidated_issues.append(err)
    for warn in audit.get("warnings", []):
        consolidated_issues.append(warn)
    for rec_a in meta_audit.get("records", []):
        for iss in rec_a.get("issues", []):
            if iss.get("severity") in ("error", "warning"):
                consolidated_issues.append({
                    "canonical_id": rec_a["canonical_id"],
                    "citekey": rec_a["citekey"],
                    **iss,
                })

    semantic_data: Dict[str, Any] = {
        "references": structured_refs,
        "formatted_bibliography_text": formatted_bib_text,
        "citations": plan.get("claim_alignments") or renum.get("entries") or [],
        "dedup_decisions": dedup or None,
        "merged_clusters": dedup.get("merged_clusters"),
        "renumbering_map": renum or None,
        "claim_alignments": plan.get("claim_alignments") or [],
        "verification_report": {
            "overall_status": audit_status,
            "score_summary": audit.get("score_summary", {}),
            "metadata_summary": meta_audit.get("summary", {}),
            "external_verification_policy": "offline_only_no_fabricated_online_checks",
            "records_audited": len(meta_audit.get("records", [])),
            "manuscript_ref_metadata_conflicts": ms_conflicts,
            "errors": audit.get("errors", []),
            "warnings": audit.get("warnings", []),
        } if audit else None,
        "issues": consolidated_issues if audit or meta_audit else None,
        "revised_manuscript": synced_ms_out_name or None,
        "manuscript_text": ms_text_str,
        "bibliography_output": dest_bib.name if dest_bib else None,
    }

    case_data = manifest.get("case_data") or {"case_id": manifest.get("case_id", "unknown_case")}
    payload: Dict[str, Any] = {
        "status": "partial" if case_status == "blocked" else case_status,
        "parse_status": parse_status,
        "case_status": case_status,
        "stage": "exported",
        "workflow_mode": manifest.get("workflow_mode") or renum.get("mode", "manuscript_and_library"),
        "target_style": renum.get("target_style", manifest.get("target_style", "")),
        "notation_mode": renum.get("notation_mode", manifest.get("notation_mode", "")),
        "primary_manuscript_output": synced_ms_out_name or None,
        "bibliography_output": dest_bib.name if dest_bib else None,
        "mirrored_requested_outputs": mirrored_files,
        "summary": (
            f"Processed {dedup.get('summary', {}).get('raw_records', 0)} raw records into "
            f"{dedup.get('summary', {}).get('canonical_records', 0)} canonical entries "
            f"({dedup.get('summary', {}).get('duplicates_collapsed', 0)} duplicates collapsed, "
            f"{dedup.get('summary', {}).get('rejected_near_duplicates_count', 0)} homonymous-author non-merges protected, "
            f"{meta_audit.get('summary', {}).get('anomalies_detected', 0)} metadata anomalies flagged). "
            f"Synchronized {renum.get('total_cited_references', 0)} references in {renum.get('target_style', '')} "
            f"with audit verdict {audit_status} ({audit.get('score_summary', {}).get('axes_passed', 0)}/7 axes passed)."
        ),
        "dedup_summary": dedup.get("summary", {}),
        "metadata_audit_summary": meta_audit.get("summary", {}),
        "audit_summary": audit.get("score_summary", {}),
        "audit_overall_status": audit_status,
        "preview_info": preview_info,
        "sources": sources,
        "uncertainty": uncertainty,
        "change_records": change_records,
        "artifacts": artifacts,
        "missing_information": missing_information,
        "document_structure": build_document_structure(
            manifest, analysis, dedup.get("summary"), renum, plan.get("claim_alignments") or [], audit,
        ),
    }

    provisional_verification = build_verification(audit, missing_outputs=missing_outputs)
    _set_verification_payload(payload, provisional_verification)
    provisional = preserve_output_contract(
        case_data,
        payload,
        semantic_data=semantic_data,
        contract_values=merged_contract_vals,
    )
    contract_leaks = find_contract_placeholder_leaks(case_data, provisional, merged_contract_vals)
    verification = build_verification(audit, contract_leaks, missing_outputs)
    for leak in contract_leaks:
        missing_information.append({
            "code": leak["reason"], "path": leak["path"],
            "message": "Supply a grounded value for this output contract field.",
        })
    if verification["status"] != "pass" and case_status == "completed":
        payload.update(status="partial", case_status="partial")
    payload["contract_leaks"] = contract_leaks
    _set_verification_payload(payload, verification)
    result_json = preserve_output_contract(case_data, payload, semantic_data, merged_contract_vals)
    write_json_atomic(output_dir / "result.json", result_json)
    return result_json


def _set_verification_payload(payload: Dict[str, Any], verification: Dict[str, Any]) -> None:
    passed = verification["status"] == "pass"
    payload.update(
        verification=verification,
        output_contract_integrity=verification["checks"]["output_contract_integrity"],
        audit_passed=passed,
        citation_audit_passed=passed,
        verification_passed=passed,
    )


def add_export_validation_flags(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--strict", action="store_true", help="Exit with code 1 when the exported result is incomplete or fails verification.")
    parser.add_argument("--allow-partial", action="store_true", help="Keep the reported partial or failed status and allow a zero exit code.")


def export_exit_code(result: Dict[str, Any], strict: bool, allow_partial: bool) -> int:
    incomplete = result["case_status"] != "completed" or result["verification"]["status"] != "pass"
    return int(strict and not allow_partial and incomplete)


def main() -> int:
    parser = argparse.ArgumentParser(description="Export final synchronized citation deliverables and result.json.")
    parser.add_argument("--work-dir", type=Path, default=Path("/app/work"))
    parser.add_argument("--output-dir", type=Path, default=Path("/app/output"))
    parser.add_argument("--contract-values", type=Path, default=None, help="Optional JSON file overriding/supplying custom output_contract field values.")
    add_export_validation_flags(parser)
    args = parser.parse_args()

    res = export_package(
        work_dir=args.work_dir,
        output_dir=args.output_dir,
        contract_values_path=args.contract_values,
    )
    exit_code = export_exit_code(res, args.strict, args.allow_partial)
    print(json.dumps({
        "ok": exit_code == 0,
        "case_id": res.get("case_id"),
        "status": res.get("status"),
        "parse_status": res.get("parse_status"),
        "case_status": res.get("case_status"),
        "contract_leaks": res.get("contract_leaks"),
        "audit_overall_status": res.get("audit_overall_status"),
        "mirrored_requested_outputs": res.get("mirrored_requested_outputs", []),
        "artifacts_count": len(res.get("artifacts", [])),
    }, ensure_ascii=False, indent=2))
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
