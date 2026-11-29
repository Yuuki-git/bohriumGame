#!/usr/bin/env python3
"""Stage 7: Bilingual alignment exporter and compact Harbor contract packager.

Produces in --output-dir (default /app/output):
- bilingual_translation.md (paragraph-aligned bilingual document with anchors & rationale)
- bilingual_translation.json (structured 1-to-1 aligned records)
- glossary.md & glossary.json (locked reusable domain glossary)
- manual_review_checklist.md (explicit human verification list)
- audit_report.json & audit_report.md (deterministic quality audit copy)
- Any custom output filenames requested by case.json / task.md (incl. optional .docx + PDF/PNG preview)
- result.json (COMPACT < 60 KB executive contract preserving ALL original output_contract
  fields + case_id + --contract-values overrides + honest status/sources/uncertainty/change_records)
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import shutil
import subprocess
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List, Optional

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from audit_translation import audit_translations, load_translations, render_audit_markdown
from build_glossary import render_glossary_markdown, term_matches_text
from common import (
    build_protected_spans,
    ensure_dir,
    extract_custom_output_requests,
    preserve_output_contract,
    read_json,
    read_text,
    restore_protected_spans,
    split_sentences,
    utc_now_iso,
    write_json,
    write_text,
)


def compute_change_records(
    prev_trans_map: Optional[Dict[str, Dict[str, Any]]],
    cur_trans_map: Dict[str, Dict[str, Any]],
    prev_audit: Optional[Dict[str, Any]],
    cur_audit: Dict[str, Any],
    explicit_records: Optional[List[Dict[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    """Build truthful unit-level change records from explicit records and/or before/after diff."""
    records: List[Dict[str, Any]] = list(explicit_records or [])

    if prev_trans_map:
        prev_issues_by_uid: Dict[str, List[str]] = defaultdict(list)
        if prev_audit:
            for iss in prev_audit.get("issues", []):
                if iss.get("unit_id"):
                    prev_issues_by_uid[iss["unit_id"]].append(f"{iss['severity']}:{iss['code']}")
        cur_issues_by_uid: Dict[str, List[str]] = defaultdict(list)
        for iss in cur_audit.get("issues", []):
            if iss.get("unit_id"):
                cur_issues_by_uid[iss["unit_id"]].append(f"{iss['severity']}:{iss['code']}")

        all_uids = sorted(set(prev_trans_map.keys()) | set(cur_trans_map.keys()))
        for uid in all_uids:
            old_txt = str((prev_trans_map.get(uid) or {}).get("target_text") or "").strip()
            new_txt = str((cur_trans_map.get(uid) or {}).get("target_text") or "").strip()
            if old_txt != new_txt:
                records.append({
                    "unit_id": uid,
                    "action": "added_missing_unit" if not old_txt else ("removed_unit" if not new_txt else "repaired_translation"),
                    "issues_before": prev_issues_by_uid.get(uid, []),
                    "issues_after": cur_issues_by_uid.get(uid, []),
                    "before_excerpt": old_txt[:180],
                    "after_excerpt": new_txt[:180],
                    "timestamp": utc_now_iso(),
                })
    elif prev_audit and not records:
        pm = prev_audit.get("metrics", {})
        cm = cur_audit.get("metrics", {})
        if pm != cm:
            records.append({
                "unit_id": None,
                "action": "audit_repair_cycle",
                "critical_before": pm.get("critical_count"),
                "critical_after": cm.get("critical_count"),
                "error_before": pm.get("error_count"),
                "error_after": cm.get("error_count"),
                "timestamp": utc_now_iso(),
            })

    return records


def _format_location(unit: Dict[str, Any]) -> str:
    pages = unit.get("pages") or [unit.get("page", 1)]
    page_str = f"Page {pages[0]}" if len(pages) == 1 else f"Pages {pages[0]}-{pages[-1]}"
    loc = unit.get("bbox_or_line") or {}
    extras: List[str] = []
    if loc.get("source_id"):
        extras.append(f"ID `{loc['source_id']}`")
    if "line_span" in loc:
        ls = loc["line_span"]
        extras.append(f"Lines {ls[0]}-{ls[1]}" if ls[0] != ls[1] else f"Line {ls[0]}")
    elif "bbox" in loc:
        bb = loc["bbox"]
        extras.append(f"BBox [{bb[0]:.0f},{bb[1]:.0f},{bb[2]:.0f},{bb[3]:.0f}]")
    return f"{page_str}, {', '.join(extras)}" if extras else page_str


def render_glossary_csv(glossary_doc: Optional[Dict[str, Any]]) -> str:
    """Render BabelDOC-compatible CSV glossary (source,target,aliases,priority,sections,notes)."""
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(["source", "target", "aliases", "priority", "sections", "notes"])
    for e in (glossary_doc or {}).get("entries", []):
        if e.get("locked") or e.get("target_term"):
            writer.writerow([
                e.get("source_term", ""),
                e.get("target_term", ""),
                "; ".join(e.get("aliases") or []),
                e.get("priority", ""),
                "; ".join(e.get("section_buckets") or []),
                e.get("notes", ""),
            ])
    return buf.getvalue()


def export_bilingual_docx_with_preview(
    docx_path: Path,
    units_doc: Dict[str, Any],
    aligned_units: List[Dict[str, Any]],
    glossary_doc: Optional[Dict[str, Any]],
    audit_report: Dict[str, Any],
) -> Dict[str, Any]:
    """Generate editable bilingual .docx and attempt real PDF/PNG preview rendering."""
    info: Dict[str, Any] = {"docx": str(docx_path), "pdf_preview": None, "png_previews": [], "notes": []}
    try:
        import docx  # type: ignore
    except Exception as exc:
        info["notes"].append(f"python-docx not installed ({exc}); skipped .docx generation.")
        return info

    ensure_dir(docx_path.parent)
    d = docx.Document()
    d.add_heading("Bilingual Aligned Scientific Translation", level=0)
    m = audit_report["metrics"]
    d.add_paragraph(
        f"Source: {units_doc.get('source_file', {}).get('name', 'unknown')} | "
        f"Direction: {units_doc.get('translation_direction', 'auto')} | "
        f"Coverage: {m['translated_units']}/{m['in_scope_units']} | "
        f"Terminology: {m['terminology_consistency_rate']*100:.1f}%"
    )

    last_sec = None
    for au in aligned_units:
        sec_str = " > ".join(au.get("section_path") or ["Document"])
        if sec_str != last_sec:
            d.add_heading(sec_str, level=1)
            last_sec = sec_str
        d.add_heading(f"{au['unit_id']} ({au['unit_type']}, {au['location']})", level=2)
        p_src = d.add_paragraph()
        p_src.add_run("Source: ").bold = True
        p_src.add_run(au["source_text"])
        p_tgt = d.add_paragraph()
        p_tgt.add_run("Translation: ").bold = True
        p_tgt.add_run(au["target_text"] or "[MISSING TRANSLATION]")
        if au.get("rationale"):
            p_rat = d.add_paragraph()
            p_rat.add_run("Rationale: ").italic = True
            p_rat.add_run(au["rationale"])

    if glossary_doc and glossary_doc.get("entries"):
        locked = [e for e in glossary_doc["entries"] if e.get("locked") and e.get("target_term")]
        if locked:
            d.add_heading("Locked Domain Glossary", level=1)
            tbl = d.add_table(rows=1, cols=4)
            hdr = tbl.rows[0].cells
            hdr[0].text, hdr[1].text, hdr[2].text, hdr[3].text = "ID", "Source Term", "Locked Target", "Sections"
            for e in locked[:80]:
                row = tbl.add_row().cells
                row[0].text = str(e.get("term_id", ""))
                row[1].text = str(e.get("source_term", ""))
                row[2].text = str(e.get("target_term", ""))
                row[3].text = ", ".join(e.get("section_buckets") or [])

    d.save(str(docx_path))

    # Render real PDF/PNG preview if soffice/libreoffice is available
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if soffice:
        try:
            subprocess.run(
                [soffice, "--headless", "--convert-to", "pdf", "--outdir", str(docx_path.parent), str(docx_path)],
                capture_output=True,
                timeout=90,
                check=True,
            )
            pdf_cand = docx_path.with_suffix(".pdf")
            if pdf_cand.is_file():
                info["pdf_preview"] = str(pdf_cand)
                try:
                    import pymupdf  # type: ignore

                    pdf_doc = pymupdf.open(str(pdf_cand))
                    for i in range(min(len(pdf_doc), 3)):
                        png_out = docx_path.parent / f"{docx_path.stem}_preview_p{i+1}.png"
                        pix = pdf_doc[i].get_pixmap(dpi=150)
                        pix.save(str(png_out))
                        info["png_previews"].append(str(png_out))
                    pdf_doc.close()
                except Exception as exc:
                    info["notes"].append(f"PDF preview generated, PNG render skipped: {exc}")
        except Exception as exc:
            info["notes"].append(f"soffice PDF preview rendering failed: {exc}")
    else:
        info["notes"].append("LibreOffice (soffice) unavailable in runtime; PDF/PNG preview skipped honestly.")
    return info


def render_bilingual_markdown(
    units_doc: Dict[str, Any],
    aligned_units: List[Dict[str, Any]],
    glossary_doc: Optional[Dict[str, Any]],
    audit_report: Dict[str, Any],
) -> str:
    src_file = units_doc.get("source_file", {})
    m = audit_report["metrics"]
    lines = [
        "# Bilingual Aligned Scientific Translation",
        "",
        "## Document & Verification Summary",
        "",
        f"- **Source Document**: `{src_file.get('name', 'unknown')}` (`sha256:{str(src_file.get('sha256', ''))[:16]}...`)",
        f"- **Extraction Backend**: `{units_doc.get('extraction', {}).get('backend', 'unknown')}` (Pages: {units_doc.get('extraction', {}).get('page_count', 1)})",
        f"- **Translation Direction**: `{units_doc.get('translation_direction', 'auto')}`",
        f"- **Unit Coverage**: {m['translated_units']}/{m['in_scope_units']} ({m['unit_coverage_rate']*100:.1f}%)",
        f"- **Locked Terminology Consistency**: {m['terminology_passed']}/{m['terminology_checks']} ({m['terminology_consistency_rate']*100:.1f}%)",
        f"- **Protected Token Preservation**: {m['protected_token_passed']}/{m['protected_token_checks']} ({m['protected_token_preservation_rate']*100:.1f}%)",
        f"- **Polarity / Limitation Pass Rate**: {m['polarity_passed']}/{m['polarity_checks']} ({m['polarity_pass_rate']*100:.1f}%)",
        f"- **Audit Status**: `{'PASS' if m['passed'] else 'ISSUES_REMAINING'}` (CRITICAL={m['critical_count']}, ERROR={m['error_count']}, WARNING={m['warning_count']}, Manual Review={m['manual_review_count']})",
        "",
        "---",
        "",
    ]

    last_section_key = None
    for au in aligned_units:
        sec_str = " > ".join(au.get("section_path") or ["Document"])
        if sec_str != last_section_key:
            lines.append(f"## Section: {sec_str}")
            lines.append("")
            last_section_key = sec_str

        flags = au.get("quality_flags") or []
        flag_badge = f" · Flags: `{', '.join(flags)}`" if flags else ""
        lines.append(f"### `{au['unit_id']}` · `{au['unit_type']}` · {au['location']}{flag_badge}")
        lines.append("")
        lines.append(f"**Source (`{au['source_lang']}`, {au['source_sentence_count']} sent.)**")
        lines.append("")
        lines.append(f"> {au['source_text'].replace(chr(10), chr(10) + '> ')}")
        lines.append("")
        lines.append(f"**Translation (`{au['target_lang']}`, {au['target_sentence_count']} sent.)**")
        lines.append("")
        lines.append(au["target_text"] or "*[MISSING TRANSLATION]*")
        lines.append("")

        meta_bits: List[str] = []
        if au.get("glossary_hits"):
            g_str = "; ".join(f"`{g['source_term']}` -> `{g['target_term']}`" for g in au["glossary_hits"])
            meta_bits.append(f"- **Locked Glossary Applied**: {g_str}")

        pt = au.get("protected_tokens") or {}
        pt_summary = []
        for k in ("inline_formulas", "p_values", "uncertainties", "percentages", "citations", "fig_tab_refs", "equations", "units"):
            if pt.get(k):
                pt_summary.append(f"{k}={pt[k][:5]}")
        if pt_summary:
            meta_bits.append(f"- **Protected Tokens Checked**: {'; '.join(pt_summary)}")

        if au.get("rationale"):
            meta_bits.append(f"- **Translation Rationale**: {au['rationale']}")
        if au.get("uncertainty_flags"):
            meta_bits.append(f"- **Uncertainty / Review Flags**: {', '.join(au['uncertainty_flags'])}")
        if au.get("audit_issues"):
            iss_str = "; ".join(f"[{i['severity']}:{i['code']}] {i['message']}" for i in au["audit_issues"])
            meta_bits.append(f"- **Remaining Audit Notices**: {iss_str}")

        if meta_bits:
            lines.extend(meta_bits)
            lines.append("")

        lines.append("---")
        lines.append("")

    if glossary_doc and glossary_doc.get("entries"):
        locked_cnt = glossary_doc.get("stats", {}).get("locked_entries", 0)
        lines.append(f"*See `glossary.md` for the full locked terminology table ({locked_cnt} locked entries) and `manual_review_checklist.md` for verification items.*")
        lines.append("")

    return "\n".join(lines)


def render_manual_review_checklist(
    audit_report: Dict[str, Any],
    aligned_units: List[Dict[str, Any]],
) -> str:
    lines = [
        "# Human Verification & Manual Review Checklist",
        "",
        "Items below require human inspection against the original source document (e.g., scanned/image-only pages, OCR low-confidence spans, explicit translator uncertainty tags, or remaining audit notices).",
        "",
    ]

    unit_map = {u["unit_id"]: u for u in aligned_units}
    review_items = audit_report.get("manual_review_items") or []
    unresolved_defects = [i for i in audit_report.get("issues", []) if i["severity"] in ("CRITICAL", "ERROR")]
    warnings = [i for i in audit_report.get("issues", []) if i["severity"] == "WARNING"]

    lines.append(f"- **Image-only / Uncertainty Items**: {len(review_items)}")
    lines.append(f"- **Unresolved CRITICAL/ERROR Audit Defects**: {len(unresolved_defects)}")
    lines.append(f"- **Audit Warnings**: {len(warnings)}")
    lines.append("")

    if review_items:
        lines.extend(["## 1. Uncertainty & Unreadable Source Items", ""])
        for idx, item in enumerate(review_items, start=1):
            uid = item["unit_id"]
            u = unit_map.get(uid, {})
            loc = u.get("location", f"Page {item.get('page')}")
            lines.append(f"- [ ] **Item {idx} — `{uid}`** ({loc}, bucket `{item.get('section_bucket')}`)")
            lines.append(f"  - **Tags**: {', '.join(item.get('tags') or [])}")
            lines.append(f"  - **Reason**: {item.get('reason')}")
            if item.get("excerpt"):
                lines.append(f"  - **Excerpt**: {item['excerpt']}")
        lines.append("")
    else:
        lines.extend(["## 1. Uncertainty & Unreadable Source Items", "", "None flagged.", ""])

    if unresolved_defects:
        lines.extend(["## 2. Unresolved CRITICAL / ERROR Defects", ""])
        for idx, iss in enumerate(unresolved_defects, start=1):
            lines.append(f"- [ ] **[{iss['severity']}] `{iss['code']}` — `{iss['unit_id']}`** (Page {iss.get('page')}): {iss['message']}")
            if iss.get("suggestion"):
                lines.append(f"  - *Recommended Fix*: {iss['suggestion']}")
        lines.append("")
    else:
        lines.extend(["## 2. Unresolved CRITICAL / ERROR Defects", "", "0 unresolved CRITICAL/ERROR defects.", ""])

    if warnings:
        lines.extend(["## 3. Audit Warnings to Spot-Check", ""])
        for iss in warnings:
            lines.append(f"- [ ] **[WARNING] `{iss['code']}` — `{iss['unit_id']}`** (Page {iss.get('page')}): {iss['message']}")
        lines.append("")

    return "\n".join(lines)


def _build_compact_pairs_bounded(aligned_units: List[Dict[str, Any]], max_bytes: int = 42000) -> List[Dict[str, Any]]:
    """Build concise bilingual pair objects ONLY when output_contract explicitly asks for a list."""
    pairs: List[Dict[str, Any]] = []
    used_bytes = 0
    for u in aligned_units:
        entry = {
            "unit_id": u["unit_id"],
            "unit_type": u["unit_type"],
            "page": u["page"],
            "section": " > ".join(u.get("section_path") or []),
            "source_text": u["source_text"],
            "target_text": u["target_text"],
            "uncertainty_flags": u["uncertainty_flags"],
        }
        est = len(json.dumps(entry, ensure_ascii=False).encode("utf-8"))
        if used_bytes + est > max_bytes and pairs:
            pairs.append({
                "unit_id": "_TRUNCATED_FOR_COMPACT_RESULT_JSON",
                "note": f"Remaining {len(aligned_units) - len(pairs)} units stored in full at bilingual_translation.json and bilingual_translation.md.",
            })
            break
        pairs.append(entry)
        used_bytes += est
    return pairs


def _build_anchor_samples(aligned_units: List[Dict[str, Any]], max_samples: int = 10) -> List[Dict[str, Any]]:
    """Select key traceability anchor samples across title, abstract, captions, tables, conclusion, image_only."""
    selected: List[Dict[str, Any]] = []
    seen_ids: set[str] = set()
    priority_buckets = ("title", "abstract", "caption", "table", "conclusion", "image_only")

    for b in priority_buckets:
        for u in aligned_units:
            if u.get("section_bucket") == b and u["unit_id"] not in seen_ids:
                selected.append({
                    "unit_id": u["unit_id"],
                    "unit_type": u["unit_type"],
                    "section_bucket": b,
                    "location": u["location"],
                })
                seen_ids.add(u["unit_id"])
                break

    for u in aligned_units:
        if len(selected) >= max_samples:
            break
        if u["unit_id"] not in seen_ids and u.get("unit_type") == "paragraph":
            selected.append({
                "unit_id": u["unit_id"],
                "unit_type": u["unit_type"],
                "section_bucket": u.get("section_bucket", "body"),
                "location": u["location"],
            })
            seen_ids.add(u["unit_id"])
    return selected[:max_samples]


def main() -> int:
    parser = argparse.ArgumentParser(description="Export bilingual translation deliverables and compact Harbor result.json.")
    parser.add_argument("--manifest", type=Path, default=None, help="manifest.json from case_bootstrap.py")
    parser.add_argument("--case-json", type=Path, default=None, help="Original /input/case.json (auto-resolved from manifest if omitted)")
    parser.add_argument("--units", type=Path, required=True, help="Segmented units.json")
    parser.add_argument("--glossary", type=Path, default=None, help="Locked glossary JSON")
    parser.add_argument("--translations-dir", type=Path, default=None, help="Directory of translated batch JSON files")
    parser.add_argument("--translations-file", action="append", type=Path, default=None, help="Translated JSON file(s)")
    parser.add_argument("--audit-json", type=Path, default=None, help="Existing audit_report.json (computed fresh if omitted)")
    parser.add_argument("--prev-audit", type=Path, default=None, help="Previous audit_report.json before repair (for change_records)")
    parser.add_argument("--prev-translations-dir", type=Path, default=None, help="Previous translations dir before repair (for change_records)")
    parser.add_argument("--change-records", type=Path, default=None, help="Optional JSON list of explicit change records")
    parser.add_argument("--contract-values", type=Path, default=None, help="Optional JSON dict of explicit output_contract field values/answers")
    parser.add_argument("--export-docx", type=Path, default=None, help="Optional explicit .docx export path (also renders PDF/PNG preview when available)")
    parser.add_argument("--allow-partial", action="store_true", help="Allow exporting honest partial deliverables cleanly (default behavior)")
    parser.add_argument("--strict", action="store_true", help="Exit with code 1 if audit has unresolved CRITICAL/ERROR defects")
    parser.add_argument("--output-dir", type=Path, default=Path("/app/output"), help="Final output directory (default: /app/output)")
    args = parser.parse_args()

    ensure_dir(args.output_dir)
    manifest = read_json(args.manifest) if (args.manifest and args.manifest.is_file()) else {}

    case_path = args.case_json
    if case_path is None and manifest.get("case_json_path"):
        cand = Path(manifest["case_json_path"])
        if cand.is_file():
            case_path = cand
    case_data = read_json(case_path) if (case_path and case_path.is_file()) else {}

    task_text = ""
    if manifest.get("task_md_path"):
        tp = Path(manifest["task_md_path"])
        if tp.is_file():
            task_text = read_text(tp)

    contract_values: Optional[Dict[str, Any]] = None
    if args.contract_values and args.contract_values.is_file():
        raw_cv = read_json(args.contract_values)
        if isinstance(raw_cv, dict):
            contract_values = raw_cv

    units_doc = read_json(args.units)
    glossary_doc = read_json(args.glossary) if (args.glossary and args.glossary.is_file()) else None
    parse_errors: List[Dict[str, Any]] = []
    trans_map, duplicates = load_translations(args.translations_dir, args.translations_file, parse_errors=parse_errors)

    if args.audit_json and args.audit_json.is_file():
        audit_report = read_json(args.audit_json)
    else:
        audit_report = audit_translations(units_doc, glossary_doc, trans_map, duplicates, parse_errors=parse_errors)

    prev_audit = read_json(args.prev_audit) if (args.prev_audit and args.prev_audit.is_file()) else None
    prev_trans_map: Optional[Dict[str, Dict[str, Any]]] = None
    if args.prev_translations_dir and args.prev_translations_dir.is_dir():
        prev_trans_map, _ = load_translations(args.prev_translations_dir, None)

    explicit_cr: Optional[List[Dict[str, Any]]] = None
    if args.change_records and args.change_records.is_file():
        raw_cr = read_json(args.change_records)
        if isinstance(raw_cr, list):
            explicit_cr = raw_cr

    change_records = compute_change_records(prev_trans_map, trans_map, prev_audit, audit_report, explicit_cr)

    issues_by_uid: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for iss in audit_report.get("issues", []):
        if iss.get("unit_id"):
            issues_by_uid[iss["unit_id"]].append({
                "severity": iss["severity"],
                "code": iss["code"],
                "message": iss["message"],
            })

    locked_entries = [
        e for e in ((glossary_doc or {}).get("entries") or [])
        if e.get("locked") and (e.get("target_term") or e.get("do_not_translate"))
    ]

    tgt_lang = units_doc.get("target_lang", "zh")
    in_scope_units = [u for u in units_doc.get("units", []) if u.get("in_scope", True)]
    aligned_units: List[Dict[str, Any]] = []
    restored_placeholder_units = 0

    for u in in_scope_units:
        uid = u["unit_id"]
        rec = trans_map.get(uid) or {}
        raw_tgt = str(rec.get("target_text") or "").strip()

        # Automatically unmask any PDFMathTranslate-style {v0}/{v1} placeholders into verbatim spans
        u_spans = u.get("protected_spans")
        if u_spans is None:
            _, u_spans = build_protected_spans(u.get("source_text", ""))
        tgt_text, _missing_ph, _unknown_ph = restore_protected_spans(raw_tgt, u_spans)
        if tgt_text != raw_tgt:
            restored_placeholder_units += 1

        tgt_sents = split_sentences(tgt_text, tgt_lang) if tgt_text else []

        g_hits = []
        if u.get("unit_type") not in ("reference", "image_only"):
            for e in locked_entries:
                pats = [e["source_term"]] + list(e.get("aliases") or [])
                if any(term_matches_text(p, u.get("source_text", "")) for p in pats if p):
                    g_hits.append({
                        "term_id": e.get("term_id"),
                        "source_term": e["source_term"],
                        "target_term": e.get("target_term", ""),
                    })

        aligned_units.append({
            "unit_id": uid,
            "order": u["order"],
            "unit_type": u["unit_type"],
            "section_path": u["section_path"],
            "section_bucket": u["section_bucket"],
            "page": u["page"],
            "pages": u["pages"],
            "location": _format_location(u),
            "bbox_or_line": u.get("bbox_or_line", {}),
            "source_lang": u.get("source_lang", units_doc.get("source_lang", "en")),
            "target_lang": tgt_lang,
            "source_text": u["source_text"],
            "target_text": tgt_text,
            "source_sentences": u.get("sentences", []),
            "target_sentences": tgt_sents,
            "source_sentence_count": u.get("sentence_count", len(u.get("sentences", []))),
            "target_sentence_count": len(tgt_sents),
            "protected_tokens": u.get("protected_tokens", {}),
            "glossary_hits": g_hits,
            "rationale": str(rec.get("rationale") or ""),
            "uncertainty_flags": list(rec.get("uncertainty_flags") or []),
            "quality_flags": list(u.get("quality_flags") or []),
            "audit_issues": issues_by_uid.get(uid, []),
        })

    # Write core deliverables to output_dir
    bilingual_md_path = args.output_dir / "bilingual_translation.md"
    bilingual_json_path = args.output_dir / "bilingual_translation.json"
    glossary_md_path = args.output_dir / "glossary.md"
    glossary_json_path = args.output_dir / "glossary.json"
    checklist_md_path = args.output_dir / "manual_review_checklist.md"
    audit_json_out = args.output_dir / "audit_report.json"
    audit_md_out = args.output_dir / "audit_report.md"

    bilingual_md_text = render_bilingual_markdown(units_doc, aligned_units, glossary_doc, audit_report)
    write_text(bilingual_md_path, bilingual_md_text)

    bilingual_json_obj = {
        "schema_version": "2.0",
        "created_at": utc_now_iso(),
        "case_id": case_data.get("case_id") or manifest.get("case_id") or "unknown_case",
        "source_file": units_doc.get("source_file", {}),
        "translation_direction": units_doc.get("translation_direction"),
        "restored_placeholder_units": restored_placeholder_units,
        "audit_metrics": audit_report["metrics"],
        "units": aligned_units,
    }
    write_json(bilingual_json_path, bilingual_json_obj)

    if glossary_doc:
        glossary_md_text = render_glossary_markdown(glossary_doc)
        write_json(glossary_json_path, glossary_doc)
        write_text(glossary_md_path, glossary_md_text)
    else:
        empty_g = {
            "schema_version": "2.0",
            "created_at": utc_now_iso(),
            "translation_direction": units_doc.get("translation_direction"),
            "locked": False,
            "stats": {"total_entries": 0, "locked_entries": 0, "mandatory_entries": 0},
            "conflicts": [],
            "entries": [],
        }
        glossary_md_text = render_glossary_markdown(empty_g)
        write_json(glossary_json_path, empty_g)
        write_text(glossary_md_path, glossary_md_text)

    checklist_md_text = render_manual_review_checklist(audit_report, aligned_units)
    audit_md_text = render_audit_markdown(audit_report)
    write_text(checklist_md_path, checklist_md_text)
    write_json(audit_json_out, audit_report)
    write_text(audit_md_out, audit_md_text)

    deliverables: Dict[str, Any] = {
        "bilingual_markdown": str(bilingual_md_path),
        "bilingual_json": str(bilingual_json_path),
        "glossary_markdown": str(glossary_md_path),
        "glossary_json": str(glossary_json_path),
        "manual_review_checklist": str(checklist_md_path),
        "audit_report_json": str(audit_json_out),
        "audit_report_markdown": str(audit_md_out),
    }

    # Mirror any custom filenames explicitly requested in case.json / task.md (or --export-docx)
    requested_files = list(manifest.get("requested_output_files") or [])
    for extra in extract_custom_output_requests(case_data, task_text):
        if extra not in requested_files:
            requested_files.append(extra)
    if args.export_docx:
        requested_files.append(str(args.export_docx))

    standard_names = {
        "bilingual_translation.md", "bilingual_translation.json", "glossary.md",
        "glossary.json", "manual_review_checklist.md", "audit_report.json",
        "audit_report.md", "result.json",
    }
    mirrored_files: List[str] = []
    docx_previews: List[Dict[str, Any]] = []

    for req_name in requested_files:
        req_p = Path(req_name)
        target_p = req_p if req_p.is_absolute() else (args.output_dir / req_p)
        if target_p.name in standard_names and target_p.parent.resolve() == args.output_dir.resolve():
            continue
        low_name = target_p.name.lower()
        suf = target_p.suffix.lower()
        if suf == ".docx":
            dinfo = export_bilingual_docx_with_preview(target_p, units_doc, aligned_units, glossary_doc, audit_report)
            docx_previews.append(dinfo)
            mirrored_files.append(str(target_p))
        elif suf == ".csv" and any(k in low_name for k in ("glossary", "term", "vocab")):
            write_text(target_p, render_glossary_csv(glossary_doc))
            mirrored_files.append(str(target_p))
        elif suf in (".md", ".txt"):
            if any(k in low_name for k in ("glossary", "term")):
                write_text(target_p, glossary_md_text)
            elif any(k in low_name for k in ("review", "checklist")):
                write_text(target_p, checklist_md_text)
            elif any(k in low_name for k in ("audit", "quality")):
                write_text(target_p, audit_md_text)
            elif any(k in low_name for k in ("target_only", "mono")):
                mono_txt = "\n\n".join(u["target_text"] for u in aligned_units if u.get("target_text")) + "\n"
                write_text(target_p, mono_txt)
            else:
                write_text(target_p, bilingual_md_text)
            mirrored_files.append(str(target_p))
        elif suf == ".json":
            if any(k in low_name for k in ("glossary", "term")):
                write_json(target_p, glossary_doc or {})
            elif any(k in low_name for k in ("audit", "quality")):
                write_json(target_p, audit_report)
            else:
                write_json(target_p, bilingual_json_obj)
            mirrored_files.append(str(target_p))

    if mirrored_files:
        deliverables["custom_requested_files"] = mirrored_files
    if docx_previews:
        deliverables["docx_previews"] = docx_previews

    # Determine honest Harbor run status
    m = audit_report["metrics"]
    image_only_cnt = sum(1 for u in aligned_units if "image_only" in u["quality_flags"])
    if m["in_scope_units"] == 0 or (m["translated_units"] == 0):
        status = "blocked"
        status_reason = "No translatable in-scope units were extracted or translated."
    elif image_only_cnt == m["in_scope_units"]:
        status = "partial"
        status_reason = f"All {image_only_cnt} in-scope page(s) are image-only without an extractable text layer; flagged [IMAGE_ONLY] for manual inspection/OCR."
    elif m["unit_coverage_rate"] < 1.0 or not m["passed"]:
        status = "partial"
        status_reason = (
            f"Translation coverage {m['translated_units']}/{m['in_scope_units']} with "
            f"{m['critical_count']} CRITICAL and {m['error_count']} ERROR audit defects remaining."
        )
    elif image_only_cnt > 0:
        status = "completed"
        status_reason = (
            f"All {m['in_scope_units']} in-scope units processed with 0 CRITICAL/ERROR defects; "
            f"{image_only_cnt} image-only unit(s) explicitly marked [IMAGE_ONLY] in manual_review_checklist.md."
        )
    else:
        status = "completed"
        status_reason = f"All {m['in_scope_units']} in-scope units translated and verified with 0 CRITICAL/ERROR defects."

    # Build bounded structured uncertainty list (full detail always in manual_review_checklist.md & audit_report.json)
    uncertainty_all: List[Dict[str, Any]] = []
    for item in audit_report.get("manual_review_items", []):
        uncertainty_all.append({
            "type": item.get("reason", "manual_review"),
            "unit_id": item.get("unit_id"),
            "page": item.get("page"),
            "tags": item.get("tags", []),
            "detail": item.get("excerpt", "")[:160],
        })
    for iss in audit_report.get("issues", []):
        if iss["severity"] in ("CRITICAL", "ERROR"):
            uncertainty_all.append({
                "type": f"audit_{iss['severity'].lower()}",
                "code": iss["code"],
                "unit_id": iss.get("unit_id"),
                "page": iss.get("page"),
                "detail": iss["message"][:200],
            })
    uncertainty_bounded = uncertainty_all[:60]

    # Provenance sources list
    src_meta = units_doc.get("source_file", {})
    sources_list = [
        {
            "path": src_meta.get("path"),
            "name": src_meta.get("name"),
            "sha256": src_meta.get("sha256"),
            "size_bytes": src_meta.get("size_bytes"),
            "extraction_backend": units_doc.get("extraction", {}).get("backend"),
            "page_count": units_doc.get("extraction", {}).get("page_count"),
        }
    ]
    for gf in manifest.get("glossary_files") or []:
        sources_list.append({
            "path": gf.get("path"),
            "name": gf.get("name"),
            "sha256": gf.get("sha256"),
            "role": "case_glossary",
        })

    # Compact executive unit_summary (NEVER dumps entire paper prose redundantly into result.json!)
    pages_covered = sorted({p for u in aligned_units for p in (u.get("pages") or [u.get("page", 1)])})
    sections_covered: List[str] = []
    for u in aligned_units:
        sec_str = " > ".join(u.get("section_path") or [])
        if sec_str and sec_str not in sections_covered:
            sections_covered.append(sec_str)
    unit_summary = {
        "total_units": units_doc.get("stats", {}).get("total_units", len(aligned_units)),
        "in_scope_units": len(aligned_units),
        "translated_units": m["translated_units"],
        "pages_covered": pages_covered,
        "sections_covered": sections_covered[:30],
        "anchor_samples": _build_anchor_samples(aligned_units, max_samples=10),
        "full_alignment_files": {
            "markdown": str(bilingual_md_path),
            "json": str(bilingual_json_path),
        },
    }

    # Compact glossary summary (top 40 locked terms; full glossary always in glossary.json / glossary.md)
    locked_terms_compact = [
        {
            "term_id": e.get("term_id"),
            "source_term": e["source_term"],
            "aliases": e.get("aliases", []),
            "target_term": e.get("target_term", ""),
            "priority": e.get("priority"),
            "section_buckets": e.get("section_buckets", []),
            "occurrence_count": e.get("occurrence_count", 0),
        }
        for e in locked_entries[:40]
    ]
    glossary_summary: Dict[str, Any] = {
        "locked": bool(glossary_doc.get("locked")) if glossary_doc else False,
        "stats": glossary_doc.get("stats", {}) if glossary_doc else {},
        "locked_terms": locked_terms_compact,
        "full_glossary_path": str(glossary_json_path),
    }
    if len(locked_entries) > 40:
        glossary_summary["truncated_in_result_json"] = True
        glossary_summary["total_locked_terms"] = len(locked_entries)

    # Only prepare bounded bilingual pairs for contract aliases that explicitly demand a list
    contract = case_data.get("output_contract") if isinstance(case_data, dict) else None
    list_keys = {"bilingual_pairs", "bilingual_units", "segments", "paragraphs", "aligned_units", "translations"}
    needs_pairs_alias = False
    if isinstance(contract, dict):
        req_f = set(contract.get("required_fields") or []) if isinstance(contract.get("required_fields"), list) else set()
        all_contract_keys = set(contract.keys()) | req_f
        if all_contract_keys & list_keys:
            needs_pairs_alias = True
        elif any(isinstance(contract.get(k), list) for k in ("translation", "bilingual_translation", "alignment")):
            needs_pairs_alias = True

    alias_context = {
        "compact_bilingual_pairs": _build_compact_pairs_bounded(aligned_units) if needs_pairs_alias else None,
        "glossary_list": locked_terms_compact,
        "manual_review_list": (audit_report.get("manual_review_items") or [])[:40],
        "evidence_list": unit_summary["anchor_samples"],
    }

    payload: Dict[str, Any] = {
        "case_id": case_data.get("case_id") or manifest.get("case_id") or "unknown_case",
        "status": status,
        "status_reason": status_reason,
        "summary": (
            f"Translated {m['translated_units']}/{m['in_scope_units']} in-scope units "
            f"({units_doc.get('translation_direction')}); terminology consistency "
            f"{m['terminology_consistency_rate']*100:.1f}%, protected token preservation "
            f"{m['protected_token_preservation_rate']*100:.1f}%, polarity pass rate "
            f"{m['polarity_pass_rate']*100:.1f}%. Full aligned bilingual document at {bilingual_md_path}."
        ),
        "translation_direction": units_doc.get("translation_direction"),
        "scope": manifest.get("scope", {"mode": "full"}),
        "deliverables": deliverables,
        "unit_summary": unit_summary,
        "audit_metrics": m,
        "glossary_summary": glossary_summary,
        "sources": sources_list,
        "uncertainty": uncertainty_bounded,
        "change_records": change_records[:40],
        "updated_at": utc_now_iso(),
    }

    final_result = preserve_output_contract(
        case_data,
        payload,
        contract_values=contract_values,
        alias_context=alias_context,
    )
    result_path = args.output_dir / "result.json"
    write_json(result_path, final_result)
    result_bytes = result_path.stat().st_size

    print(json.dumps({
        "status": status,
        "status_reason": status_reason,
        "result_json": str(result_path),
        "result_json_bytes": result_bytes,
        "restored_placeholder_units": restored_placeholder_units,
        "deliverables": deliverables,
        "audit_metrics": m,
        "change_record_count": len(change_records),
        "uncertainty_count": len(uncertainty_all),
    }, ensure_ascii=False, indent=2))

    if args.strict and not m["passed"]:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
