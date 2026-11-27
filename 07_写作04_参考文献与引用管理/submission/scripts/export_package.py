#!/usr/bin/env python3
"""Package final deliverables, human-readable ledgers, optional DOCX previews, and contract-compliant result.json."""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse
import json
import shutil
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Optional

from common import (
    preserve_output_contract,
    read_json,
    read_text,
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

    # Fallback 1: render clean multi-page PDF + PNG preview directly via PyMuPDF
    try:
        import html
        import docx  # type: ignore
        try:
            import pymupdf as _pdf_mod  # type: ignore
        except ImportError:
            import fitz as _pdf_mod  # type: ignore

        doc = docx.Document(str(docx_path))
        html_blocks: List[str] = [
            "<html><head><style>"
            "body { font-family: sans-serif; font-size: 10.5pt; line-height: 1.45; }"
            "h1, h2, h3 { margin-top: 12pt; margin-bottom: 6pt; }"
            "p { margin-top: 0; margin-bottom: 7pt; }"
            "</style></head><body>"
        ]
        for para in doc.paragraphs:
            if not para.text.strip():
                continue
            style_l = (para.style.name if para.style else "").lower()
            parts: List[str] = []
            for run in para.runs:
                esc = html.escape(run.text or "")
                if not esc:
                    continue
                if run.font.superscript:
                    esc = f"<sup>{esc}</sup>"
                if run.bold:
                    esc = f"<b>{esc}</b>"
                if run.italic:
                    esc = f"<i>{esc}</i>"
                parts.append(esc)
            inner = "".join(parts) if parts else html.escape(para.text)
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
            "note": f"LibreOffice unavailable ({soffice_err}); generated real PDF/PNG preview via PyMuPDF.",
            "pdf": f"previews/{pdf_path.name}",
            "pngs": png_paths,
        }
    except Exception as pymupdf_err:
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


def export_package(work_dir: Path, output_dir: Path) -> Dict[str, Any]:
    work_dir = work_dir.resolve()
    output_dir = output_dir.resolve()
    output_dir.mkdir(parents=True, exist_ok=True)

    manifest = read_json(work_dir / "manifest.json") if (work_dir / "manifest.json").exists() else {}
    dedup = read_json(work_dir / "dedup_decisions.json") if (work_dir / "dedup_decisions.json").exists() else {}
    meta_audit = read_json(work_dir / "metadata_audit.json") if (work_dir / "metadata_audit.json").exists() else {}
    analysis = read_json(work_dir / "manuscript_analysis.json") if (work_dir / "manuscript_analysis.json").exists() else {}
    plan = read_json(work_dir / "citation_plan.json") if (work_dir / "citation_plan.json").exists() else {}
    renum = read_json(work_dir / "renumbering_map.json") if (work_dir / "renumbering_map.json").exists() else {}
    audit = read_json(work_dir / "citation_audit_report.json") if (work_dir / "citation_audit_report.json").exists() else {}

    artifacts: List[Dict[str, Any]] = []

    def copy_artifact(src: Path, dest_name: str, role: str) -> Optional[Path]:
        if not src.exists():
            return None
        dest = output_dir / dest_name
        shutil.copy2(src, dest)
        artifacts.append({
            "role": role,
            "path": dest_name,
            "size_bytes": dest.stat().st_size,
            "sha256": sha256_file(dest),
        })
        return dest

    # 1. Editable synchronized manuscript
    preview_info: Optional[Dict[str, Any]] = None
    synced_ms_str = renum.get("synced_manuscript")
    synced_ms_out_name = ""
    if synced_ms_str and Path(synced_ms_str).exists():
        src_ms = Path(synced_ms_str)
        synced_ms_out_name = src_ms.name
        dest_ms = copy_artifact(src_ms, src_ms.name, "editable_manuscript")
        if dest_ms and dest_ms.suffix.lower() == ".docx":
            preview_info = _try_render_docx_preview(dest_ms, output_dir / "previews")
            if preview_info.get("pdf"):
                pdf_file = output_dir / preview_info["pdf"]
                if pdf_file.exists():
                    artifacts.append({"role": "docx_preview_pdf", "path": preview_info["pdf"], "size_bytes": pdf_file.stat().st_size, "sha256": sha256_file(pdf_file)})
            for png_rel in preview_info.get("pngs") or []:
                png_file = output_dir / png_rel
                if png_file.exists():
                    artifacts.append({"role": "docx_preview_png", "path": png_rel, "size_bytes": png_file.stat().st_size, "sha256": sha256_file(png_file)})

    # 2. Bibliography & structured exports
    copy_artifact(work_dir / "references_formatted.md", "references_formatted.md", "synchronized_bibliography")
    copy_artifact(work_dir / "references_canonical.bib", "references_canonical.bib", "bibtex_export")
    copy_artifact(work_dir / "references_canonical.ris", "references_canonical.ris", "ris_export")
    copy_artifact(work_dir / "references_canonical.csl.json", "references_canonical.csl.json", "csl_json_export")
    copy_artifact(work_dir / "citation_audit_report.json", "citation_audit_report.json", "audit_report_json")
    copy_artifact(work_dir / "dedup_decisions.json", "dedup_decisions.json", "dedup_decisions_json")
    copy_artifact(work_dir / "renumbering_map.json", "renumbering_map.json", "renumbering_map_json")

    # 3. Human-readable verification & traceability reports
    dedup_report_md = build_dedup_and_sync_report(manifest, dedup, meta_audit, renum, audit)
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

    # Build traceable sources list
    sources: List[Dict[str, Any]] = []
    for role, key in (("manuscript", "manuscripts"), ("library", "libraries"), ("source_pdf", "source_pdfs")):
        for item in manifest.get(key, []):
            sources.append({
                "role": role,
                "path": item.get("relative_path") or item.get("name"),
                "format": item.get("format_hint"),
                "sha256": item.get("sha256"),
            })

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

    audit_status = audit.get("overall_status", "FAIL")
    final_status = "completed" if audit_status in ("PASS", "PASS_WITH_WARNINGS") else "partial"

    case_data = manifest.get("case_data") or {"case_id": manifest.get("case_id", "unknown_case")}
    payload: Dict[str, Any] = {
        "status": final_status,
        "stage": "exported",
        "target_style": renum.get("target_style", manifest.get("target_style", "")),
        "notation_mode": renum.get("notation_mode", manifest.get("notation_mode", "")),
        "primary_manuscript_output": synced_ms_out_name,
        "bibliography_output": "references_formatted.md",
        "summary": (
            f"Processed {dedup.get('summary', {}).get('raw_records', 0)} raw records into "
            f"{dedup.get('summary', {}).get('canonical_records', 0)} canonical entries "
            f"({dedup.get('summary', {}).get('duplicates_collapsed', 0)} duplicates collapsed, "
            f"{dedup.get('summary', {}).get('rejected_near_duplicates_count', 0)} homonymous-author non-merges protected). "
            f"Synchronized {renum.get('total_cited_references', 0)} cited references in {renum.get('target_style', '')} "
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
    }

    result_json = preserve_output_contract(case_data, payload)
    write_json_atomic(output_dir / "result.json", result_json)
    return result_json


def main() -> int:
    parser = argparse.ArgumentParser(description="Export final synchronized citation deliverables and result.json.")
    parser.add_argument("--work-dir", type=Path, default=Path("/app/work"))
    parser.add_argument("--output-dir", type=Path, default=Path("/app/output"))
    args = parser.parse_args()

    res = export_package(work_dir=args.work_dir, output_dir=args.output_dir)
    print(json.dumps({
        "ok": True,
        "case_id": res.get("case_id"),
        "status": res.get("status"),
        "audit_overall_status": res.get("audit_overall_status"),
        "artifacts_count": len(res.get("artifacts", [])),
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
