#!/usr/bin/env python3
"""Stage 6: Format-preserving clean manuscript export, sentence-level change ledger,
DOCX PDF/PNG visual preview rendering, author confirmation checklist, and Harbor result.json."""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse
import csv
import io
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from audit_polishing import audit_polishing, load_polished_edits, render_audit_markdown
from common import (
    SCHEMA_VERSION,
    SKILL_NAME,
    build_document_structure,
    build_verification_ledger,
    classify_epistemic_strength,
    compact_result_payload,
    compute_edit_ratio,
    discover_requested_output_files,
    find_contract_placeholder_leaks,
    generate_word_diff,
    preserve_output_contract,
    probe_environment,
    read_json,
    write_json_atomic,
    write_text_atomic,
)
from lock_terminology import render_terminology_markdown


def _reassemble_text_blocks(
    blocks: List[Dict[str, Any]],
    sent_by_id: Dict[str, Dict[str, Any]],
    edit_by_id: Dict[str, Dict[str, Any]],
) -> str:
    parts: List[str] = []
    for blk in blocks:
        if not blk["editable"] or not blk["sentence_ids"]:
            parts.append(blk["raw_text"])
            continue
        seg_parts: List[str] = []
        for sid in blk["sentence_ids"]:
            base = sent_by_id[sid]
            ed = edit_by_id.get(sid)
            text_out = ed["polished"] if ed and str(ed.get("polished", "")).strip() else base["original"]
            seg_parts.append(text_out + base.get("trailing_ws", ""))
        parts.append(blk.get("prefix", "") + "".join(seg_parts) + blk.get("suffix", ""))
    return "".join(parts)


def _export_docx_manuscript(
    src_docx: Optional[Path],
    out_docx: Path,
    blocks: List[Dict[str, Any]],
    sent_by_id: Dict[str, Dict[str, Any]],
    edit_by_id: Dict[str, Dict[str, Any]],
) -> Tuple[bool, Optional[str]]:
    """Write polished .docx either updating source .docx in place or creating styled .docx."""
    try:
        import docx  # type: ignore
    except Exception:
        return False, "python-docx is not installed; cannot generate .docx deliverable."

    out_docx.parent.mkdir(parents=True, exist_ok=True)
    if src_docx and src_docx.is_file() and src_docx.suffix.lower() == ".docx":
        doc = docx.Document(str(src_docx))
        for blk in blocks:
            if not blk["editable"] or not blk["sentence_ids"]:
                continue
            meta = blk.get("docx_meta") or {}
            new_text = "".join(
                (
                    edit_by_id[sid]["polished"]
                    if sid in edit_by_id and str(edit_by_id[sid].get("polished", "")).strip()
                    else sent_by_id[sid]["original"]
                )
                + sent_by_id[sid].get("trailing_ws", "")
                for sid in blk["sentence_ids"]
            )
            if meta.get("kind") == "paragraph":
                idx = int(meta["index"])
                if 0 <= idx < len(doc.paragraphs):
                    para = doc.paragraphs[idx]
                    if new_text != para.text:
                        para.text = new_text
            elif meta.get("kind") == "table_cell":
                t_idx = int(meta["table_idx"])
                r_idx = int(meta["row_idx"])
                c_idx = int(meta["col_idx"])
                p_idx = int(meta["para_idx"])
                if t_idx < len(doc.tables):
                    cell = doc.tables[t_idx].rows[r_idx].cells[c_idx]
                    if p_idx < len(cell.paragraphs):
                        para = cell.paragraphs[p_idx]
                        if new_text != para.text:
                            para.text = new_text
        doc.save(str(out_docx))
        return True, None

    # Create fresh clean DOCX from reassembled markdown/text blocks
    doc = docx.Document()
    for blk in blocks:
        if blk["block_type"] == "blank":
            continue
        if blk["editable"] and blk["sentence_ids"]:
            txt = "".join(
                (
                    edit_by_id[sid]["polished"]
                    if sid in edit_by_id and str(edit_by_id[sid].get("polished", "")).strip()
                    else sent_by_id[sid]["original"]
                )
                + sent_by_id[sid].get("trailing_ws", "")
                for sid in blk["sentence_ids"]
            ).strip()
        else:
            txt = blk["raw_text"].strip()
        if not txt:
            continue
        if blk["block_type"] == "heading":
            level = min(4, max(1, blk.get("prefix", "#").count("#")))
            doc.add_heading(txt, level=level)
        else:
            doc.add_paragraph(txt)
    doc.save(str(out_docx))
    return True, None


def _render_docx_previews(docx_path: Path, output_dir: Path, env: Dict[str, Any]) -> Tuple[List[str], Optional[Dict[str, Any]]]:
    """Attempt real PDF + PNG rendering of an exported .docx via LibreOffice + PyMuPDF/pdftoppm.
    Never fabricates preview files when rendering tools are missing."""
    preview_paths: List[str] = []
    soffice = env.get("soffice_path")
    if not soffice:
        return [], {
            "category": "docx_preview_unavailable",
            "severity": "info",
            "detail": (
                f"Editable DOCX written to '{docx_path}', but LibreOffice ('soffice') is not available "
                "in this runtime environment to render PDF/PNG previews."
            ),
        }

    preview_dir = output_dir / "previews"
    preview_dir.mkdir(parents=True, exist_ok=True)
    try:
        proc = subprocess.run(
            [soffice, "--headless", "--convert-to", "pdf", "--outdir", str(preview_dir), str(docx_path)],
            capture_output=True,
            text=True,
            timeout=90,
            check=False,
        )
        pdf_path = preview_dir / (docx_path.stem + ".pdf")
        if proc.returncode != 0 or not pdf_path.is_file():
            return [], {
                "category": "docx_preview_render_failed",
                "severity": "warning",
                "detail": f"LibreOffice PDF conversion returned code {proc.returncode}: {proc.stderr.strip()[:300]}",
            }
        preview_paths.append(str(pdf_path))

        # Render PNG page previews via PyMuPDF (fitz) or pdftoppm
        if env.get("has_pymupdf"):
            try:
                import pymupdf as fitz  # type: ignore
            except Exception:
                import fitz  # type: ignore

            pdf_doc = fitz.open(str(pdf_path))
            for idx, page in enumerate(pdf_doc, start=1):
                if idx > 10:
                    break
                pix = page.get_pixmap(dpi=150)
                png_path = preview_dir / f"{docx_path.stem}_page_{idx:02d}.png"
                pix.save(str(png_path))
                preview_paths.append(str(png_path))
            pdf_doc.close()
        elif env.get("has_pdftoppm"):
            subprocess.run(
                ["pdftoppm", "-png", "-r", "150", str(pdf_path), str(preview_dir / f"{docx_path.stem}_page")],
                capture_output=True,
                text=True,
                timeout=60,
                check=False,
            )
            for png in sorted(preview_dir.glob(f"{docx_path.stem}_page*.png")):
                preview_paths.append(str(png))
        return preview_paths, None
    except Exception as exc:
        return preview_paths, {
            "category": "docx_preview_exception",
            "severity": "warning",
            "detail": f"Exception during DOCX preview rendering: {exc}",
        }


def _render_change_log_markdown(
    case_id: str,
    target_genre: str,
    records: List[Dict[str, Any]],
) -> str:
    modified = [r for r in records if r["modified"]]
    unchanged = len(records) - len(modified)
    lines: List[str] = [
        "# Sentence-Level Academic Polishing Change Ledger",
        "",
        f"- **Case ID**: `{case_id}`",
        f"- **Target Genre**: `{target_genre}`",
        f"- **Total Sentences**: {len(records)} (`{len(modified)}` modified, `{unchanged}` retained verbatim)",
        "",
        "## Summary Table (Modified Sentences)",
        "",
        "| Sent ID | Section | Edit Types | Epistemic (Before -> After) | Edit Ratio | Author Confirm | Rationale |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for r in modified:
        et = ", ".join(f"`{t}`" for t in r["edit_types"])
        ep = f"T{r['claim_strength_before']['tier']} ({r['claim_strength_before']['label']}) -> T{r['claim_strength_after']['tier']} ({r['claim_strength_after']['label']})"
        conf = "**YES**" if r["needs_author_confirmation"] else "No"
        rat = r["rationale"].replace("|", "\\|").replace("\n", " ")
        sec = r["section_path"].replace("|", "\\|")
        lines.append(f"| `{r['sent_id']}` | {sec} | {et} | {ep} | {r['edit_ratio']:.2f} | {conf} | {rat} |")

    if not modified:
        lines.append("| — | — | `no_change` | — | 0.00 | No | No sentences required modification. |")

    lines.append("")
    lines.append("## Detailed Sentence-by-Sentence Audit Trail")
    lines.append("")
    for r in records:
        tag = "MODIFIED" if r["modified"] else "RETAINED VERBATIM"
        lines.append(f"### `{r['sent_id']}` ({r['section_path']}) — {tag}")
        lines.append(f"- **Original**: {r['original']}")
        lines.append(f"- **Polished**: {r['polished']}")
        lines.append(f"- **Word Diff**: `{r['word_diff']}`")
        lines.append(f"- **Edit Types**: {', '.join(f'`{t}`' for t in r['edit_types'])}")
        lines.append(
            f"- **Epistemic Strength**: Tier {r['claim_strength_before']['tier']} ({r['claim_strength_before']['label']}) "
            f"-> Tier {r['claim_strength_after']['tier']} ({r['claim_strength_after']['label']})"
        )
        lines.append(f"- **Token Edit Ratio**: `{r['edit_ratio']:.3f}`")
        lines.append(f"- **Rationale**: {r['rationale'] or 'Retained verbatim under minimal-edit policy.'}")
        if r["needs_author_confirmation"]:
            lines.append(f"- **Author Confirmation Required**: YES — {r.get('confirmation_note') or 'Verify scientific nuance/intent.'}")
        lines.append("")
    return "\n".join(lines)


def _render_confirmation_checklist(
    case_id: str,
    confirm_items: List[Dict[str, Any]],
    conflicts: List[Dict[str, Any]],
    uncertainties: List[Dict[str, Any]],
) -> str:
    lines: List[str] = [
        "# Author Confirmation Checklist",
        "",
        f"- **Case ID**: `{case_id}`",
        f"- **Sentence-Level Confirmations**: {len(confirm_items)}",
        f"- **Glossary / Acronym Conflicts**: {len(conflicts)}",
        f"- **Document-Level Uncertainties / Edge Cases**: {len(uncertainties)}",
        "",
    ]

    if conflicts:
        lines.append("## 1. Glossary & Acronym Conflicts Requiring Author Decision")
        lines.append("")
        for idx, c in enumerate(conflicts, start=1):
            lines.append(
                f"- [ ] **Conflict {idx} (`{c['type']}`)**: {c['detail']} "
                f"(Provisional choice applied: `{c.get('provisional_choice', '')}`)"
            )
        lines.append("")

    if confirm_items:
        lines.append("## 2. Sentence-Level Edits Flagged for Author Sign-Off")
        lines.append("")
        for item in confirm_items:
            lines.append(f"- [ ] **`{item['sent_id']}`** ({item.get('section_path', '')}): {item['reason']}")
            lines.append(f"  - Original: {item['original']}")
            lines.append(f"  - Polished: {item['polished']}")
        lines.append("")

    if uncertainties:
        lines.append("## 3. Environment, Encoding, Genre & Extraction Notes")
        lines.append("")
        for u in uncertainties:
            lines.append(f"- [ ] **`{u.get('category', 'note')}`** ({u.get('severity', 'info')}): {u.get('detail', '')}")
        lines.append("")

    if not conflicts and not confirm_items and not uncertainties:
        lines.append("No ambiguities, glossary conflicts, or high-risk edits require manual author sign-off.")
        lines.append("")

    return "\n".join(lines)


def export_polished(
    work_dir: Path,
    output_dir: Path,
    polished_file: Optional[Path] = None,
    allow_partial: bool = False,
    contract_values_path: Optional[Path] = None,
) -> Dict[str, Any]:
    output_dir.mkdir(parents=True, exist_ok=True)
    manifest = read_json(work_dir / "manifest.json")
    units = read_json(work_dir / "manuscript_units.json")
    locked_path = work_dir / "terminology_locked.json"
    locked = (
        read_json(locked_path)
        if locked_path.is_file()
        else {"case_id": manifest["case_id"], "target_genre": manifest["target_genre"], "spelling_standard": "unspecified", "spelling_source": "none", "terms": [], "acronyms": [], "conflicts": []}
    )

    # Run deterministic audit fresh right before export so audit_report is always synchronized
    audit_report = audit_polishing(work_dir, polished_file)
    raw_edits, _ = load_polished_edits(work_dir, polished_file)
    edit_by_id: Dict[str, Dict[str, Any]] = {
        str(e["sent_id"]).strip(): e for e in raw_edits if e.get("sent_id")
    }

    sentences = units["sentences"]
    sent_by_id = {s["sent_id"]: s for s in sentences}
    blocks = units["blocks"]
    fmt = units["source_format"]
    src_path = Path(units["source_file"]) if units.get("source_file") else None

    uncertainties: List[Dict[str, Any]] = list(manifest.get("uncertainty", []))
    env = probe_environment()

    # 1. Reassemble clean manuscript in original format
    deliverables: Dict[str, Any] = {
        "polished_manuscript": None,
        "polished_manuscript_markdown": None,
        "sentence_change_log_md": None,
        "sentence_change_log_json": None,
        "terminology_registry_md": None,
        "terminology_registry_json": None,
        "author_confirmation_checklist_md": None,
        "audit_report_md": None,
        "audit_report_json": None,
        "preview_artifacts": [],
    }

    parse_status_early = str(units.get("parse_status") or manifest.get("parse_status") or "ok")
    if parse_status_early == "failed" and not sentences:
        pass
    elif fmt == "docx":
        out_docx = output_dir / "polished_manuscript.docx"
        ok, err = _export_docx_manuscript(src_path, out_docx, blocks, sent_by_id, edit_by_id)
        if ok:
            deliverables["polished_manuscript"] = str(out_docx)
            previews, prev_unc = _render_docx_previews(out_docx, output_dir, env)
            deliverables["preview_artifacts"] = previews
            if prev_unc:
                uncertainties.append(prev_unc)
        else:
            uncertainties.append({"category": "docx_export_failed", "severity": "warning", "detail": err or "DOCX export failed."})

        # Also write readable Markdown companion
        md_lines: List[str] = []
        for blk in blocks:
            if blk["editable"] and blk["sentence_ids"]:
                txt = "".join(
                    (edit_by_id[sid]["polished"] if sid in edit_by_id else sent_by_id[sid]["original"])
                    + sent_by_id[sid].get("trailing_ws", "")
                    for sid in blk["sentence_ids"]
                ).strip()
            else:
                txt = blk["raw_text"].strip()
            if not txt:
                continue
            if blk["block_type"] == "docx_heading":
                md_lines.append(f"## {txt}")
            else:
                md_lines.append(txt)
        out_md = output_dir / "polished_manuscript.md"
        write_text_atomic(out_md, "\n\n".join(md_lines) + "\n")
        deliverables["polished_manuscript_markdown"] = str(out_md)
        if deliverables["polished_manuscript"] is None:
            deliverables["polished_manuscript"] = str(out_md)
    else:
        ext_map = {"latex": ".tex", "markdown": ".md", "text": ".txt", "json": ".md", "pdf": ".md"}
        out_ext = ext_map.get(fmt, ".md")
        assembled = _reassemble_text_blocks(blocks, sent_by_id, edit_by_id)
        out_main = output_dir / f"polished_manuscript{out_ext}"
        write_text_atomic(out_main, assembled)
        deliverables["polished_manuscript"] = str(out_main)
        if out_ext == ".md":
            deliverables["polished_manuscript_markdown"] = str(out_main)
        else:
            # Also save readable markdown view if primary is .txt
            if out_ext == ".txt":
                out_md = output_dir / "polished_manuscript.md"
                write_text_atomic(out_md, assembled)
                deliverables["polished_manuscript_markdown"] = str(out_md)

        if manifest.get("requested_docx_output"):
            out_docx = output_dir / "polished_manuscript.docx"
            ok, err = _export_docx_manuscript(None, out_docx, blocks, sent_by_id, edit_by_id)
            if ok:
                deliverables["polished_manuscript_docx"] = str(out_docx)
                previews, prev_unc = _render_docx_previews(out_docx, output_dir, env)
                deliverables["preview_artifacts"] = previews
                if prev_unc:
                    uncertainties.append(prev_unc)
            elif err:
                uncertainties.append({"category": "docx_export_failed", "severity": "warning", "detail": err})

    # 2. Build sentence-by-sentence change ledger
    change_records: List[Dict[str, Any]] = []
    confirm_items: List[Dict[str, Any]] = []

    for base in sentences:
        sid = base["sent_id"]
        orig = base["original"]
        ed = edit_by_id.get(sid)
        if ed and str(ed.get("polished", "")).strip():
            pol = str(ed["polished"])
            edit_types = list(ed.get("edit_types") or (["no_change"] if orig.strip() == pol.strip() else []))
            rationale = str(ed.get("rationale", ""))
            needs_conf = bool(ed.get("needs_author_confirmation", False))
            conf_note = str(ed.get("confirmation_note", ""))
            covered = True
        else:
            pol = orig
            edit_types = ["no_change"]
            rationale = "Not yet polished (partial export checkpoint)."
            needs_conf = True
            conf_note = "Sentence was not covered in completed polished batches."
            covered = False

        ep_before = base["epistemic"]
        ep_after = classify_epistemic_strength(pol)
        ratio = compute_edit_ratio(orig, pol)
        modified = orig.strip() != pol.strip()

        rec = {
            "sent_id": sid,
            "section_path": base["section_path"],
            "covered": covered,
            "modified": modified,
            "original": orig,
            "polished": pol,
            "word_diff": generate_word_diff(orig, pol),
            "edit_types": edit_types,
            "rationale": rationale,
            "claim_strength_before": {"tier": ep_before["tier"], "label": ep_before["label"]},
            "claim_strength_after": {"tier": ep_after["tier"], "label": ep_after["label"]},
            "edit_ratio": ratio,
            "needs_author_confirmation": needs_conf,
            "confirmation_note": conf_note,
        }
        change_records.append(rec)

        if needs_conf:
            confirm_items.append(
                {
                    "sent_id": sid,
                    "section_path": base["section_path"],
                    "reason": conf_note or rationale or "Flagged for author review.",
                    "original": orig,
                    "polished": pol,
                }
            )

    # 3. Write companion audit & ledger artifacts into output_dir
    changelog_md = output_dir / "sentence_change_log.md"
    changelog_json = output_dir / "sentence_change_log.json"
    write_text_atomic(changelog_md, _render_change_log_markdown(manifest["case_id"], manifest["target_genre"], change_records))
    write_json_atomic(changelog_json, {"case_id": manifest["case_id"], "records": change_records})
    deliverables["sentence_change_log_md"] = str(changelog_md)
    deliverables["sentence_change_log_json"] = str(changelog_json)

    term_md = output_dir / "terminology_registry.md"
    term_json = output_dir / "terminology_registry.json"
    write_text_atomic(term_md, render_terminology_markdown(locked))
    write_json_atomic(term_json, locked)
    deliverables["terminology_registry_md"] = str(term_md)
    deliverables["terminology_registry_json"] = str(term_json)

    for c in locked.get("conflicts", []):
        uncertainties.append(
            {
                "category": c["type"],
                "severity": "warning",
                "detail": c["detail"],
                "needs_author_confirmation": True,
            }
        )

    checklist_md = output_dir / "author_confirmation_checklist.md"
    write_text_atomic(
        checklist_md,
        _render_confirmation_checklist(manifest["case_id"], confirm_items, locked.get("conflicts", []), uncertainties),
    )
    deliverables["author_confirmation_checklist_md"] = str(checklist_md)

    audit_md_out = output_dir / "audit_report.md"
    audit_json_out = output_dir / "audit_report.json"
    write_text_atomic(audit_md_out, render_audit_markdown(audit_report))
    write_json_atomic(audit_json_out, audit_report)
    deliverables["audit_report_md"] = str(audit_md_out)
    deliverables["audit_report_json"] = str(audit_json_out)

    # 4. Determine decoupled parse_status, case_status, and honest run status
    aud_sum = audit_report["summary"]
    parse_status = str(units.get("parse_status") or manifest.get("parse_status") or "ok")
    missing_information: List[str] = []
    for mi in list(manifest.get("missing_information", [])) + list(units.get("missing_information", [])):
        if mi and mi not in missing_information:
            missing_information.append(mi)

    doc_structure = units.get("document_structure") or manifest.get("document_structure") or build_document_structure(
        source_format=fmt,
        encoding=str(manifest.get("primary_manuscript", {}).get("encoding", "utf-8")),
        language_profile=manifest.get("language_profile", {}),
        blocks=blocks,
        sentences=sentences,
        page_count=units.get("page_count") or manifest.get("primary_manuscript", {}).get("page_count"),
    )

    fully_covered = aud_sum["covered_sentences"] == aud_sum["total_sentences"] and aud_sum["total_sentences"] > 0
    if parse_status == "failed" or (aud_sum["total_sentences"] == 0 and not src_path):
        status = "failed"
        case_status = "blocked"
        if not missing_information:
            missing_information.append("Primary manuscript is missing or unreadable.")
    elif fully_covered and audit_report["passed"]:
        status = "completed"
        case_status = "completed"
    elif allow_partial or aud_sum["covered_sentences"] > 0:
        status = "partial"
        case_status = "partial"
        if not fully_covered:
            uncertainties.append(
                {
                    "category": "incomplete_batch_coverage",
                    "severity": "warning",
                    "detail": (
                        f"Only {aud_sum['covered_sentences']} of {aud_sum['total_sentences']} sentences were polished; "
                        "remaining sentences retained verbatim."
                    ),
                }
            )
        if not audit_report["passed"]:
            uncertainties.append(
                {
                    "category": "unresolved_audit_defects",
                    "severity": "warning",
                    "detail": (
                        f"Audit reported {aud_sum['critical_count']} CRITICAL and {aud_sum['error_count']} ERROR defects. "
                        "See audit_report.md for exact sent_id repair items."
                    ),
                }
            )
    else:
        status = "failed"
        case_status = "failed"

    # 5. Auto-mirror explicit deliverable filenames requested in case.json / task.md (always refresh on repeated export)
    case_data = manifest.get("case_data", {})
    task_text = str(manifest.get("task_text") or "")
    requested_files = discover_requested_output_files(case_data, task_text)
    main_text_for_mirror = ""
    main_ms_path = deliverables.get("polished_manuscript_markdown") or deliverables.get("polished_manuscript")
    if main_ms_path and Path(main_ms_path).is_file() and Path(main_ms_path).suffix.lower() != ".docx":
        main_text_for_mirror = Path(main_ms_path).read_text(encoding="utf-8", errors="replace")

    standard_names = {
        "result.json", "polished_manuscript.md", "polished_manuscript.tex", "polished_manuscript.txt",
        "polished_manuscript.docx", "sentence_change_log.md", "sentence_change_log.json",
        "terminology_registry.md", "terminology_registry.json", "author_confirmation_checklist.md",
        "audit_report.md", "audit_report.json",
    }
    mirrored_files: List[str] = []
    for rel in requested_files:
        if rel in standard_names:
            continue
        dst = output_dir / rel
        ext = dst.suffix.lower()
        low = dst.name.lower()
        if ext in (".md", ".txt", ".tex"):
            if "change" in low or "diff" in low or "log" in low:
                write_text_atomic(dst, changelog_md.read_text(encoding="utf-8"))
            elif "term" in low or "gloss" in low:
                write_text_atomic(dst, term_md.read_text(encoding="utf-8"))
            else:
                write_text_atomic(dst, main_text_for_mirror or changelog_md.read_text(encoding="utf-8"))
            mirrored_files.append(rel)
        elif ext == ".json":
            if "term" in low or "gloss" in low:
                write_json_atomic(dst, locked)
            else:
                write_json_atomic(dst, {"case_id": manifest["case_id"], "records": change_records})
            mirrored_files.append(rel)
        elif ext == ".csv":
            buf = io.StringIO()
            if "term" in low or "gloss" in low:
                writer = csv.writer(buf)
                writer.writerow(["concept", "preferred_form", "acronym", "forbidden_variants", "authority", "needs_author_confirmation"])
                for t in locked.get("terms", []):
                    writer.writerow([
                        t.get("concept", ""),
                        t.get("preferred_form", ""),
                        t.get("acronym", ""),
                        "; ".join(t.get("forbidden_variants", [])),
                        t.get("authority", ""),
                        t.get("needs_author_confirmation", False),
                    ])
            else:
                writer = csv.writer(buf)
                writer.writerow(["sent_id", "section_path", "modified", "edit_types", "original", "polished", "rationale", "needs_author_confirmation"])
                for r in change_records:
                    writer.writerow([
                        r["sent_id"],
                        r["section_path"],
                        r["modified"],
                        "; ".join(r["edit_types"]),
                        r["original"],
                        r["polished"],
                        r["rationale"],
                        r["needs_author_confirmation"],
                    ])
            write_text_atomic(dst, buf.getvalue())
            mirrored_files.append(rel)
    if mirrored_files:
        deliverables["mirrored_requested_files"] = mirrored_files

    # 6. Build Harbor contract-preserving, zero-placeholder-leak compact result.json
    explicit_cv = read_json(contract_values_path) if (contract_values_path and contract_values_path.is_file()) else None
    summary_metrics_obj = {
        "total_sentences": aud_sum["total_sentences"],
        "covered_sentences": aud_sum["covered_sentences"],
        "modified_sentences": aud_sum["modified_sentences"],
        "unchanged_sentences": aud_sum["unchanged_sentences"],
        "mean_edit_ratio": aud_sum["mean_edit_ratio"],
        "author_confirmation_count": len(confirm_items),
    }
    audit_summary_obj = {
        "passed": audit_report["passed"] and parse_status != "failed",
        "critical_count": aud_sum["critical_count"],
        "error_count": aud_sum["error_count"],
        "warning_count": aud_sum["warning_count"],
        "pillar_summary": audit_report.get("pillar_summary", {}),
        "axis_counts": audit_report["axis_counts"],
    }
    verdict_val = "pass" if (status == "completed" and audit_summary_obj["passed"]) else ("partial" if status == "partial" else "fail")
    deliverable_file_list: List[str] = []
    for dv in deliverables.values():
        if isinstance(dv, str) and dv.strip():
            deliverable_file_list.append(dv)
        elif isinstance(dv, list):
            for item in dv:
                if isinstance(item, str) and item.strip():
                    deliverable_file_list.append(item)
    src_label = Path(units["source_file"]).name if units.get("source_file") else manifest["case_id"]
    ev_source_recs = [r for r in change_records if r["modified"]] or change_records[:10]
    evidence_locations = [
        {
            "source_id": src_label,
            "sent_id": r["sent_id"],
            "section_path": r["section_path"],
            "quote": r["original"][:240],
            "polished": r["polished"][:240],
        }
        for r in ev_source_recs[:25]
    ]
    # Keep aliased change lists compact for long manuscripts (>25 sentences) so protected contract keys stay <58 KB
    if len(change_records) > 25:
        mod_recs = [r for r in change_records if r.get("modified")]
        compact_alias_changes = mod_recs[:25] if mod_recs else [
            {
                "sent_id": r["sent_id"],
                "section_path": r["section_path"],
                "modified": r["modified"],
                "edit_types": r["edit_types"],
                "rationale": r["rationale"][:240],
                "needs_author_confirmation": r["needs_author_confirmation"],
            }
            for r in change_records[:25]
        ]
    else:
        compact_alias_changes = change_records

    initial_verification = build_verification_ledger(
        audit_report=audit_report,
        contract_leaks=[],
        parse_status=parse_status,
        stage="export",
    )

    auto_alias_pool = {
        "verdict": verdict_val,
        "parse_status": parse_status,
        "case_status": case_status,
        "missing_information": missing_information,
        "document_structure": doc_structure,
        "verification": initial_verification,
        "polished_text": main_text_for_mirror[:12000],
        "polished_manuscript": main_text_for_mirror[:12000],
        "polished_manuscript_path": deliverables.get("polished_manuscript") or "",
        "revised_text": main_text_for_mirror[:12000],
        "polished_draft": main_text_for_mirror[:12000],
        "output_text": main_text_for_mirror[:12000],
        "change_records": compact_alias_changes,
        "change_log": compact_alias_changes,
        "changes": compact_alias_changes,
        "edit_log": compact_alias_changes,
        "edits": compact_alias_changes,
        "terminology": locked,
        "glossary": locked,
        "terminology_registry": locked,
        "author_confirmation_items": confirm_items,
        "manual_review_items": confirm_items,
        "confirmation_checklist": confirm_items,
        "audit_summary": audit_summary_obj,
        "audit_report": audit_summary_obj,
        "audit_passed": audit_summary_obj["passed"],
        "summary": summary_metrics_obj,
        "summary_metrics": summary_metrics_obj,
        "total_sentences": aud_sum["total_sentences"],
        "covered_sentences": aud_sum["covered_sentences"],
        "modified_sentences": aud_sum["modified_sentences"],
        "total_modified": aud_sum["modified_sentences"],
        "unchanged_sentences": aud_sum["unchanged_sentences"],
        "author_confirmation_count": len(confirm_items),
        "mean_edit_ratio": aud_sum["mean_edit_ratio"],
        "uncertainty": uncertainties,
        "limitations": uncertainties,
        "unreported": uncertainties,
        "gaps": uncertainties,
        "missing_items": uncertainties,
        "unreported_items": uncertainties,
        "evidence_locations": evidence_locations,
        "evidence": evidence_locations,
        "deliverables": deliverables,
        "deliverables_files": deliverable_file_list,
        "artifacts": deliverable_file_list,
        "output_files": deliverable_file_list,
        "files": deliverable_file_list,
        "sources": manifest.get("sources", []),
    }
    payload = preserve_output_contract(
        case_data,
        {
            "case_id": manifest["case_id"],
            "status": status,
            "parse_status": parse_status,
            "case_status": case_status,
            "missing_information": missing_information,
            "skill_name": SKILL_NAME,
            "schema_version": SCHEMA_VERSION,
            "target_genre": manifest["target_genre"],
            "polishing_mode": manifest["polishing_mode"],
            "language_profile": manifest["language_profile"],
            "sources": manifest.get("sources", []),
            "document_structure": doc_structure,
            "verification": initial_verification,
            "deliverables": deliverables,
            "summary_metrics": summary_metrics_obj,
            "terminology_summary": {
                "spelling_standard": locked.get("spelling_standard", "unspecified"),
                "locked_terms_count": len(locked.get("terms", [])),
                "locked_acronyms_count": len(locked.get("acronyms", [])),
                "glossary_conflicts_count": len(locked.get("conflicts", [])),
            },
            "audit_summary": audit_summary_obj,
            "change_records": change_records,
            "uncertainty": uncertainties,
            "author_confirmation_items": confirm_items,
        },
        auto_alias_pool=auto_alias_pool,
        contract_values=explicit_cv if isinstance(explicit_cv, dict) else None,
    )

    # Two-tier zero-leak contract integrity gate
    contract_leaks = find_contract_placeholder_leaks(payload, case_data.get("output_contract"))
    verification = build_verification_ledger(
        audit_report=audit_report,
        contract_leaks=contract_leaks,
        parse_status=parse_status,
        stage="export",
    )

    if contract_leaks:
        if status == "completed":
            status = "partial"
        if case_status == "completed":
            case_status = "partial"
        payload["status"] = status
        payload["case_status"] = case_status

        for pk in list(payload.keys()):
            pk_low = pk.strip().lower()
            if pk_low in ("audit_summary", "audit_report") and isinstance(payload[pk], dict):
                payload[pk]["passed"] = False
                payload[pk]["contract_placeholder_leaks"] = contract_leaks
            elif pk_low == "audit_passed":
                payload[pk] = False
            elif pk_low == "verdict" and payload[pk] == "pass":
                payload[pk] = "partial"

        leak_unc = {
            "category": "output_contract_placeholder_leak",
            "severity": "error",
            "detail": (
                f"Unresolved output_contract fields or placeholder leaks ({len(contract_leaks)}): "
                + "; ".join(contract_leaks[:10])
            ),
            "leaks": contract_leaks,
        }
        if isinstance(payload.get("uncertainty"), list):
            payload["uncertainty"].append(leak_unc)
        else:
            uncertainties.append(leak_unc)

        for lk in contract_leaks:
            if lk not in missing_information:
                missing_information.append(lk)

    payload["parse_status"] = parse_status
    payload["case_status"] = case_status
    payload["missing_information"] = missing_information
    payload["document_structure"] = doc_structure
    payload["verification"] = verification

    payload, _, _ = compact_result_payload(
        payload,
        max_bytes=58000,
        protected_keys=list(explicit_cv.keys()) if isinstance(explicit_cv, dict) else None,
    )

    write_json_atomic(output_dir / "result.json", payload)
    return payload


def _should_fail_strict_export(res: Dict[str, Any]) -> bool:
    ver = res.get("verification") if isinstance(res.get("verification"), dict) else {}
    oci = ver.get("output_contract_integrity") if isinstance(ver.get("output_contract_integrity"), dict) else {}
    if oci.get("status") == "fail":
        return True
    if ver.get("status") != "pass":
        return True
    if res.get("case_status") != "completed" or res.get("status") != "completed":
        return True
    return False


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Export clean polished manuscript, change ledger, and Harbor result.json.")
    parser.add_argument("--work-dir", default="/app/work", type=Path)
    parser.add_argument("--output-dir", default="/app/output", type=Path)
    parser.add_argument("--polished-file", default=None, type=Path)
    parser.add_argument("--allow-partial", action="store_true")
    parser.add_argument("--strict", action="store_true", help="Exit 1 if any output_contract leak or audit/verification check fails.")
    parser.add_argument("--contract-values", default=None, type=Path)
    args = parser.parse_args(argv)
    res = export_polished(args.work_dir, args.output_dir, args.polished_file, args.allow_partial, args.contract_values)
    deliv = res.get("deliverables")
    ms_out = deliv.get("polished_manuscript") if isinstance(deliv, dict) else (deliv[0] if isinstance(deliv, list) and deliv else deliv)
    aud_s = res.get("audit_summary")
    aud_passed = aud_s.get("passed") if isinstance(aud_s, dict) else res.get("audit_passed")
    ver_st = res.get("verification", {}).get("status", "unknown") if isinstance(res.get("verification"), dict) else "unknown"
    print(
        f"[export] case_id={res['case_id']} status={res['status']} case_status={res.get('case_status')} "
        f"parse_status={res.get('parse_status')} verification={ver_st} "
        f"manuscript={ms_out} audit_passed={aud_passed}"
    )
    if args.strict and _should_fail_strict_export(res):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
