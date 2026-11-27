#!/usr/bin/env python3
"""Stage 7: Bilingual alignment exporter and Harbor contract packager.

Produces in --output-dir (default /app/output):
- bilingual_translation.md (paragraph-aligned bilingual document with anchors & rationale)
- bilingual_translation.json (structured 1-to-1 aligned records)
- glossary.md & glossary.json (locked reusable domain glossary)
- manual_review_checklist.md (explicit human verification list)
- audit_report.json & audit_report.md (deterministic quality audit copy)
- result.json (preserving ALL original output_contract fields + case_id + honest status/sources/uncertainty/change_records)
"""

from __future__ import annotations

import argparse
import json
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
    ensure_dir,
    preserve_output_contract,
    read_json,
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
                    "before_excerpt": old_txt[:220],
                    "after_excerpt": new_txt[:220],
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
    extra = ""
    if "line_span" in loc:
        ls = loc["line_span"]
        extra = f", Lines {ls[0]}-{ls[1]}" if ls[0] != ls[1] else f", Line {ls[0]}"
    elif "bbox" in loc:
        bb = loc["bbox"]
        extra = f", BBox [{bb[0]:.0f},{bb[1]:.0f},{bb[2]:.0f},{bb[3]:.0f}]"
    return f"{page_str}{extra}"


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

        # Traceability metadata block
        meta_bits: List[str] = []
        if au.get("glossary_hits"):
            g_str = "; ".join(f"`{g['source_term']}` -> `{g['target_term']}`" for g in au["glossary_hits"])
            meta_bits.append(f"- **Locked Glossary Applied**: {g_str}")

        pt = au.get("protected_tokens") or {}
        pt_summary = []
        for k in ("p_values", "uncertainties", "percentages", "citations", "fig_tab_refs", "equations", "units"):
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


def main() -> int:
    parser = argparse.ArgumentParser(description="Export bilingual translation deliverables and Harbor result.json.")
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

    units_doc = read_json(args.units)
    glossary_doc = read_json(args.glossary) if (args.glossary and args.glossary.is_file()) else None
    trans_map, duplicates = load_translations(args.translations_dir, args.translations_file)

    # Always run fresh deterministic audit unless exact current audit was provided
    if args.audit_json and args.audit_json.is_file():
        audit_report = read_json(args.audit_json)
    else:
        audit_report = audit_translations(units_doc, glossary_doc, trans_map, duplicates)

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

    # Map audit issues per unit_id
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

    for u in in_scope_units:
        uid = u["unit_id"]
        rec = trans_map.get(uid) or {}
        tgt_text = str(rec.get("target_text") or "").strip()
        tgt_sents = split_sentences(tgt_text, tgt_lang) if tgt_text else []

        # Compute glossary hits present in this unit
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

    # Write deliverables to output_dir
    bilingual_md_path = args.output_dir / "bilingual_translation.md"
    bilingual_json_path = args.output_dir / "bilingual_translation.json"
    glossary_md_path = args.output_dir / "glossary.md"
    glossary_json_path = args.output_dir / "glossary.json"
    checklist_md_path = args.output_dir / "manual_review_checklist.md"
    audit_json_out = args.output_dir / "audit_report.json"
    audit_md_out = args.output_dir / "audit_report.md"

    write_text(bilingual_md_path, render_bilingual_markdown(units_doc, aligned_units, glossary_doc, audit_report))
    write_json(bilingual_json_path, {
        "schema_version": "1.0",
        "created_at": utc_now_iso(),
        "case_id": case_data.get("case_id") or manifest.get("case_id") or "unknown_case",
        "source_file": units_doc.get("source_file", {}),
        "translation_direction": units_doc.get("translation_direction"),
        "audit_metrics": audit_report["metrics"],
        "units": aligned_units,
    })

    if glossary_doc:
        write_json(glossary_json_path, glossary_doc)
        write_text(glossary_md_path, render_glossary_markdown(glossary_doc))
    else:
        empty_g = {
            "schema_version": "1.0",
            "created_at": utc_now_iso(),
            "translation_direction": units_doc.get("translation_direction"),
            "locked": False,
            "stats": {"total_entries": 0, "locked_entries": 0, "mandatory_entries": 0},
            "conflicts": [],
            "entries": [],
        }
        write_json(glossary_json_path, empty_g)
        write_text(glossary_md_path, render_glossary_markdown(empty_g))

    write_text(checklist_md_path, render_manual_review_checklist(audit_report, aligned_units))
    write_json(audit_json_out, audit_report)
    write_text(audit_md_out, render_audit_markdown(audit_report))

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

    # Build structured uncertainty list
    uncertainty: List[Dict[str, Any]] = []
    for item in audit_report.get("manual_review_items", []):
        uncertainty.append({
            "type": item.get("reason", "manual_review"),
            "unit_id": item.get("unit_id"),
            "page": item.get("page"),
            "tags": item.get("tags", []),
            "detail": item.get("excerpt", ""),
        })
    for iss in audit_report.get("issues", []):
        if iss["severity"] in ("CRITICAL", "ERROR"):
            uncertainty.append({
                "type": f"audit_{iss['severity'].lower()}",
                "code": iss["code"],
                "unit_id": iss.get("unit_id"),
                "page": iss.get("page"),
                "detail": iss["message"],
            })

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

    # Compact bilingual overview inside result.json (full detail in bilingual_translation.json)
    compact_units = [
        {
            "unit_id": u["unit_id"],
            "unit_type": u["unit_type"],
            "page": u["page"],
            "section_path": u["section_path"],
            "source_text": u["source_text"],
            "target_text": u["target_text"],
            "glossary_hits": u["glossary_hits"],
            "rationale": u["rationale"],
            "uncertainty_flags": u["uncertainty_flags"],
        }
        for u in aligned_units
    ]

    glossary_summary = {
        "locked": bool(glossary_doc.get("locked")) if glossary_doc else False,
        "stats": glossary_doc.get("stats", {}) if glossary_doc else {},
        "locked_terms": [
            {
                "term_id": e.get("term_id"),
                "source_term": e["source_term"],
                "aliases": e.get("aliases", []),
                "target_term": e.get("target_term", ""),
                "priority": e.get("priority"),
                "section_buckets": e.get("section_buckets", []),
                "occurrence_count": e.get("occurrence_count", 0),
            }
            for e in locked_entries
        ],
    }

    payload = {
        "case_id": case_data.get("case_id") or manifest.get("case_id") or "unknown_case",
        "status": status,
        "status_reason": status_reason,
        "summary": (
            f"Translated {m['translated_units']}/{m['in_scope_units']} in-scope units "
            f"({units_doc.get('translation_direction')}); terminology consistency "
            f"{m['terminology_consistency_rate']*100:.1f}%, protected token preservation "
            f"{m['protected_token_preservation_rate']*100:.1f}%, polarity pass rate "
            f"{m['polarity_pass_rate']*100:.1f}%."
        ),
        "translation_direction": units_doc.get("translation_direction"),
        "scope": manifest.get("scope", {"mode": "full"}),
        "deliverables": {
            "bilingual_markdown": str(bilingual_md_path),
            "bilingual_json": str(bilingual_json_path),
            "glossary_markdown": str(glossary_md_path),
            "glossary_json": str(glossary_json_path),
            "manual_review_checklist": str(checklist_md_path),
            "audit_report_json": str(audit_json_out),
            "audit_report_markdown": str(audit_md_out),
        },
        "audit_metrics": m,
        "glossary_summary": glossary_summary,
        "bilingual_units": compact_units,
        "sources": sources_list,
        "uncertainty": uncertainty,
        "change_records": change_records,
        "updated_at": utc_now_iso(),
    }

    final_result = preserve_output_contract(case_data, payload)
    result_path = args.output_dir / "result.json"
    write_json(result_path, final_result)

    print(json.dumps({
        "status": status,
        "status_reason": status_reason,
        "result_json": str(result_path),
        "deliverables": payload["deliverables"],
        "audit_metrics": m,
        "change_record_count": len(change_records),
        "uncertainty_count": len(uncertainty),
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
