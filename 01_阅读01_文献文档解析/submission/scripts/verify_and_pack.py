#!/usr/bin/env python3
"""Step 7: Deterministic Self-Audit & Harbor Output Packer.

Audits parsed outputs for:
- Anchor validity (every section/block/table/equation/caption/footnote/reference maps to valid page + bbox)
- Reading-order sanity (checks multi-column pages for column zig-zag interleaving)
- Running header/footer leakage into body prose
- Unmapped CID/PUA/replacement glyph counts & locations
- Structural coverage (title, authors, abstract, sections, tables, equations, captions, footnotes, references)
- Table structural integrity & raster table verification flags

Packs /app/output/result.json strictly preserving EVERY original output_contract field
and case_id, plus honest status, sources, uncertainty, change_records, audit_summary, and artifacts.
"""

from __future__ import annotations

import argparse
import re
import shutil
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

from _common import (
    preserve_output_contract,
    read_json,
    utc_now_iso,
    write_json_atomic,
)


def audit_parsed_document(
    triage: Dict[str, Any],
    parsed: Optional[Dict[str, Any]],
    tables_doc: Optional[Dict[str, Any]],
    ocr_doc: Optional[Dict[str, Any]],
) -> Dict[str, Any]:
    checks: List[Dict[str, Any]] = []
    uncertainties: List[Dict[str, Any]] = []

    if not triage.get("readable") or parsed is None:
        cat = "encrypted_or_blocked"
        detail = triage.get("error") or "Target PDF could not be read or parsed."
        uncertainties.append({
            "category": cat,
            "page": None,
            "bbox": None,
            "detail": detail,
            "artifact_path": triage.get("pdf_path"),
        })
        checks.append({
            "check": "pdf_readability",
            "status": "fail",
            "detail": detail,
        })
        return {
            "overall_status": "blocked",
            "checks": checks,
            "metrics": {"readable": False, "page_count": triage.get("page_count", 0)},
            "uncertainties": uncertainties,
        }

    page_count = max(1, int(triage.get("page_count", 0)))
    blocks = parsed.get("blocks", [])
    pages = parsed.get("pages", [])
    sections = parsed.get("sections", [])
    tables = parsed.get("tables", [])
    equations = parsed.get("equations", [])
    running_elements = parsed.get("running_elements", [])

    # 1. Anchor validity audit
    bad_anchors = 0
    total_anchors = 0
    geom_expected = any(p.get("geometry_available") for p in pages)
    for b in blocks:
        total_anchors += 1
        p = b.get("page_pdf_index")
        bb = b.get("bbox")
        if not isinstance(p, int) or p < 1 or p > page_count:
            bad_anchors += 1
        elif geom_expected and (not isinstance(bb, list) or len(bb) != 4 or bb[2] < bb[0] or bb[3] < bb[1]):
            bad_anchors += 1
    for t in tables:
        total_anchors += 1
        p = t.get("page_pdf_index")
        bb = t.get("bbox")
        if not isinstance(p, int) or p < 1 or p > page_count or not isinstance(bb, list) or len(bb) != 4:
            bad_anchors += 1

    checks.append({
        "check": "anchor_validity",
        "status": "pass" if bad_anchors == 0 else "fail",
        "detail": f"{total_anchors - bad_anchors}/{total_anchors} anchors valid (bad={bad_anchors}).",
    })

    # 2. Reading-order column interleaving check
    interleave_violations = 0
    by_page_band: Dict[Any, List[Dict[str, Any]]] = {}
    for b in blocks:
        if b.get("column_index", -1) >= 0:
            by_page_band.setdefault((b["page_pdf_index"], b.get("band_index", 0)), []).append(b)
    for key, blist in by_page_band.items():
        cols_seen = [b["column_index"] for b in blist]
        # Inside one multi-column band, column_index MUST be monotonically non-decreasing
        for i in range(1, len(cols_seen)):
            if cols_seen[i] < cols_seen[i - 1]:
                interleave_violations += 1
    checks.append({
        "check": "reading_order_column_monotonicity",
        "status": "pass" if interleave_violations == 0 else "warn",
        "detail": f"Column monotonicity violations across multi-column bands: {interleave_violations}.",
    })

    # 3. Running header/footer leakage check
    running_sigs = set()
    for r in running_elements:
        t = r.get("text", "").strip()
        if len(t) >= 8:
            running_sigs.add(re.sub(r"\d+", "<N>", t.lower()))
    leaked_running = 0
    for b in blocks:
        if b.get("role") == "body":
            bt = re.sub(r"\d+", "<N>", b.get("text", "").strip().lower())
            if bt in running_sigs:
                leaked_running += 1
    checks.append({
        "check": "running_header_footer_separation",
        "status": "pass" if leaked_running == 0 else "warn",
        "detail": f"Separated {len(running_elements)} running elements; exact leakage into body={leaked_running}.",
    })

    # 4. Garbled glyph audit
    garbled_blocks = [b for b in blocks if b.get("features", {}).get("garble", {}).get("is_garbled")]
    total_garble_chars = sum(b.get("features", {}).get("garble", {}).get("garble_count", 0) for b in blocks)
    for gb in garbled_blocks:
        uncertainties.append({
            "category": "garbled_glyph",
            "page": gb["page_pdf_index"],
            "bbox": gb.get("bbox"),
            "detail": (
                f"Block {gb['block_id']} contains {gb['features']['garble']['garble_count']} "
                f"unmapped/PUA/CID/replacement characters (ratio={gb['features']['garble']['garble_ratio']})."
            ),
            "artifact_path": None,
        })
    checks.append({
        "check": "glyph_encoding_fidelity",
        "status": "pass" if not garbled_blocks else "warn",
        "detail": f"Garbled blocks={len(garbled_blocks)}, total unmapped glyphs={total_garble_chars}.",
    })

    # 5. OCR / scanned / image-only pages audit
    ocr_pages = (ocr_doc or {}).get("pages", [])
    unresolved_image_pages = 0
    low_conf_ocr_pages = 0
    for op in ocr_pages:
        st = op.get("status")
        if st == "image_only":
            unresolved_image_pages += 1
            uncertainties.append({
                "category": "image_only",
                "page": op["page_pdf_index"],
                "bbox": None,
                "detail": op.get("reason") or "Scanned/image-only page without usable OCR text; inspect rendered PNG.",
                "artifact_path": op.get("render_path"),
            })
        elif st == "ocr_low_confidence":
            low_conf_ocr_pages += 1
            uncertainties.append({
                "category": "ocr_low_confidence",
                "page": op["page_pdf_index"],
                "bbox": None,
                "detail": f"OCR mean confidence is low ({op.get('mean_confidence')}%).",
                "artifact_path": op.get("render_path"),
            })
    # Also check if triage flagged OCR pages that were NOT processed
    processed_ocr_set = {op["page_pdf_index"] for op in ocr_pages}
    for pno in triage.get("summary", {}).get("needs_ocr_pages", []):
        if pno not in processed_ocr_set:
            unresolved_image_pages += 1
            uncertainties.append({
                "category": "image_only",
                "page": pno,
                "bbox": None,
                "detail": f"Page {pno} triaged as scanned/hybrid image-only and was not OCR-processed.",
                "artifact_path": None,
            })

    checks.append({
        "check": "ocr_and_scanned_page_handling",
        "status": "pass" if (unresolved_image_pages == 0 and low_conf_ocr_pages == 0) else "warn",
        "detail": f"OCR pages={len(ocr_pages)}, unresolved_image_only={unresolved_image_pages}, low_conf={low_conf_ocr_pages}.",
    })

    # 6. Table integrity & raster table check
    image_only_tables = [t for t in tables if t.get("extraction_mode") == "image_only"]
    for it in image_only_tables:
        uncertainties.append({
            "category": "image_only",
            "page": it["page_pdf_index"],
            "bbox": it.get("bbox"),
            "detail": f"Table {it['table_id']} ({it.get('caption') or 'unnumbered'}) is raster/image-only; cell values not fabricated.",
            "artifact_path": it.get("crop_path"),
        })
    ragged_tables = sum(
        1 for t in tables
        if t.get("matrix") and len({len(r) for r in t["matrix"]}) > 1
    )
    checks.append({
        "check": "table_integrity",
        "status": "pass" if (ragged_tables == 0 and not image_only_tables) else "warn",
        "detail": (
            f"Tables={len(tables)}, stitched={len(parsed.get('stitched_tables', []))}, "
            f"image_only={len(image_only_tables)}, ragged={ragged_tables}."
        ),
    })

    # 7. Structural element coverage summary (not a failure if a paper genuinely lacks e.g. equations)
    meta = parsed.get("metadata", {})
    coverage = {
        "title": "reported" if meta.get("title") else "not_present",
        "authors": "reported" if meta.get("authors") else "not_present",
        "abstract": "reported" if meta.get("abstract") else "not_present",
        "sections": "reported" if len(sections) > 0 else "not_present",
        "tables": "reported" if len(tables) > 0 else "not_present",
        "equations": "reported" if len(equations) > 0 else "not_present",
        "figure_captions": "reported" if len(parsed.get("figure_captions", [])) > 0 else "not_present",
        "footnotes": "reported" if len(parsed.get("footnotes", [])) > 0 else "not_present",
        "references": "reported" if len(parsed.get("references", [])) > 0 else "not_present",
        "running_elements": "reported" if len(running_elements) > 0 else "not_present",
    }
    checks.append({
        "check": "structural_coverage",
        "status": "pass",
        "detail": ", ".join(f"{k}={v}" for k, v in coverage.items()),
    })

    # Check degraded backend fallback
    if parsed.get("source_pdf", {}).get("backend_used") == "pypdf":
        uncertainties.append({
            "category": "backend_fallback",
            "page": None,
            "bbox": None,
            "detail": "Fell back to pypdf plain-text extractor; bounding boxes and multi-column geometry are unavailable.",
            "artifact_path": None,
        })

    # Determine honest overall_status
    if bad_anchors > 0:
        overall = "partial"
    elif unresolved_image_pages > 0 or len(image_only_tables) > 0 or len(garbled_blocks) > 0:
        overall = "partial"
    elif len(blocks) == 0 and not any(op.get("text") for op in ocr_pages):
        overall = "partial"
    else:
        overall = "completed"

    return {
        "overall_status": overall,
        "checks": checks,
        "coverage": coverage,
        "metrics": {
            "readable": True,
            "page_count": page_count,
            "block_count": len(blocks),
            "section_count": len(sections),
            "table_count": len(tables),
            "stitched_table_count": len(parsed.get("stitched_tables", [])),
            "equation_count": len(equations),
            "figure_caption_count": len(parsed.get("figure_captions", [])),
            "footnote_count": len(parsed.get("footnotes", [])),
            "reference_count": len(parsed.get("references", [])),
            "running_element_count": len(running_elements),
            "stitched_paragraph_count": len(parsed.get("stitched_paragraphs", [])),
            "bad_anchors": bad_anchors,
            "interleave_violations": interleave_violations,
            "leaked_running": leaked_running,
            "garbled_block_count": len(garbled_blocks),
            "unresolved_image_pages": unresolved_image_pages,
            "image_only_tables": len(image_only_tables),
        },
        "uncertainties": uncertainties,
    }


def _copy_if_exists(src: Optional[Path], dst: Path) -> Optional[Path]:
    if src and src.is_file():
        dst.parent.mkdir(parents=True, exist_ok=True)
        if src.resolve() != dst.resolve():
            shutil.copy2(src, dst)
        return dst
    return None


def run_verify_and_pack(
    case_path: Optional[Path],
    work_dir: Path,
    output_dir: Path,
    change_records: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    ts = utc_now_iso()
    output_dir.mkdir(parents=True, exist_ok=True)

    case_data: Dict[str, Any] = {}
    if case_path and case_path.is_file():
        loaded = read_json(case_path)
        if isinstance(loaded, dict):
            case_data = loaded

    manifest_path = work_dir / "bootstrap_manifest.json"
    manifest = read_json(manifest_path) if manifest_path.is_file() else {}

    triage_path = work_dir / "triage" / "triage_report.json"
    triage = read_json(triage_path) if triage_path.is_file() else {"readable": False, "error": "Triage report missing."}

    parsed_src = work_dir / "structure" / "parsed_document.json"
    parsed_md_src = work_dir / "structure" / "parsed_document.md"
    tables_src = work_dir / "tables" / "tables.json"
    ocr_src = work_dir / "ocr" / "ocr_results.json"

    parsed = read_json(parsed_src) if parsed_src.is_file() else None
    tables_doc = read_json(tables_src) if tables_src.is_file() else None
    ocr_doc = read_json(ocr_src) if ocr_src.is_file() else None

    audit = audit_parsed_document(triage, parsed, tables_doc, ocr_doc)
    audit_report = {
        "schema_version": "1.0.0",
        "created_at": ts,
        **audit,
    }
    write_json_atomic(work_dir / "audit" / "audit_report.json", audit_report)
    write_json_atomic(output_dir / "audit_report.json", audit_report)

    # Copy key deliverables and rendered crops into output_dir
    artifacts: List[Dict[str, Any]] = []
    for src, rel_name, kind, desc in [
        (parsed_src, "parsed_document.json", "structured_json", "Complete structured document with page+bbox provenance"),
        (parsed_md_src, "parsed_document.md", "markdown", "Clean provenance-anchored Markdown representation"),
        (tables_src, "tables.json", "tables_json", "Extracted & cross-page stitched tables (JSON/HTML/Markdown)"),
        (triage_path, "triage_report.json", "triage_json", "Per-page PDF diagnostics and classification"),
        (output_dir / "audit_report.json", "audit_report.json", "audit_json", "Deterministic self-audit checks and metrics"),
    ]:
        dst = _copy_if_exists(src, output_dir / rel_name)
        if dst:
            artifacts.append({
                "path": rel_name,
                "type": kind,
                "size_bytes": dst.stat().st_size,
                "description": desc,
            })

    # Copy rendered PNG crops/page previews into output_dir/previews/
    crops_src_dir = work_dir / "crops"
    if crops_src_dir.is_dir():
        for png in sorted(crops_src_dir.glob("*.png")):
            if png.name.endswith("_ocr_prep.png") or "_col" in png.name:
                continue
            rel = f"previews/{png.name}"
            dst = _copy_if_exists(png, output_dir / rel)
            if dst:
                artifacts.append({
                    "path": rel,
                    "type": "image_preview_png",
                    "size_bytes": dst.stat().st_size,
                    "description": f"Rendered PNG preview/crop ({png.name})",
                })

    # Build sources record
    sources: List[Dict[str, Any]] = []
    if triage.get("pdf_path"):
        sources.append({
            "type": "pdf_input",
            "name": triage.get("pdf_name") or Path(triage["pdf_path"]).name,
            "path": triage.get("pdf_path"),
            "sha256": triage.get("sha256"),
            "size_bytes": triage.get("size_bytes"),
            "page_count": triage.get("page_count"),
            "document_class": triage.get("summary", {}).get("document_class"),
            "extraction_backend": (parsed or {}).get("source_pdf", {}).get("backend_used") or triage.get("backend_used"),
            "page_classifications": [
                {"page_pdf_index": p["page_pdf_index"], "classification": p["classification"]}
                for p in triage.get("pages", [])
            ],
        })
    elif manifest.get("pdf_files"):
        for pf in manifest["pdf_files"]:
            sources.append({"type": "pdf_input", **pf})

    # Build concise summary & parsed_result index
    summary_obj: Dict[str, Any] = {
        "document_class": triage.get("summary", {}).get("document_class"),
        "page_count": triage.get("page_count", 0),
        "title": (parsed or {}).get("metadata", {}).get("title"),
        "authors": (parsed or {}).get("metadata", {}).get("authors"),
        "metrics": audit.get("metrics", {}),
        "coverage": audit.get("coverage", {}),
    }

    parsed_result_index: Dict[str, Any] = {}
    if parsed is not None:
        parsed_result_index = {
            "metadata": parsed.get("metadata"),
            "sections": [
                {
                    "section_id": s["section_id"],
                    "parent_id": s["parent_id"],
                    "level": s["level"],
                    "number": s["number"],
                    "heading": s["heading"],
                    "page_span": s["page_span"],
                    "start_anchor": s["start_anchor"],
                    "block_count": len(s.get("block_ids", [])),
                }
                for s in parsed.get("sections", [])
            ],
            "tables_summary": [
                {
                    "table_id": t["table_id"],
                    "table_number": t.get("table_number"),
                    "page_pdf_index": t["page_pdf_index"],
                    "bbox": t.get("bbox"),
                    "caption": t.get("caption"),
                    "row_count": t.get("row_count"),
                    "col_count": t.get("col_count"),
                    "extraction_mode": t.get("extraction_mode"),
                    "requires_visual_or_ocr_verification": t.get("requires_visual_or_ocr_verification"),
                }
                for t in parsed.get("tables", [])
            ],
            "stitched_tables_summary": [
                {
                    "stitched_table_id": st["stitched_table_id"],
                    "table_number": st.get("table_number"),
                    "page_span": st["page_span"],
                    "segment_ids": st["segment_ids"],
                    "row_count": st["row_count"],
                    "col_count": st["col_count"],
                }
                for st in parsed.get("stitched_tables", [])
            ],
            "equations_summary": [
                {
                    "equation_id": eq["equation_id"],
                    "label": eq.get("label"),
                    "page_pdf_index": eq["page_pdf_index"],
                    "bbox": eq.get("bbox"),
                    "expression": eq["expression"],
                    "symbol_fidelity": eq["symbol_fidelity"],
                }
                for eq in parsed.get("equations", [])
            ],
            "figure_captions": parsed.get("figure_captions", []),
            "footnotes_count": len(parsed.get("footnotes", [])),
            "references_count": len(parsed.get("references", [])),
            "running_elements_count": len(parsed.get("running_elements", [])),
            "full_document_json": "parsed_document.json",
            "full_document_markdown": "parsed_document.md",
        }

    # Merge chronological change records (preserving any prior records from bootstrap)
    prior_changes: List[Dict[str, Any]] = []
    existing_res_path = output_dir / "result.json"
    if existing_res_path.is_file():
        try:
            prev_res = read_json(existing_res_path)
            if isinstance(prev_res.get("change_records"), list):
                prior_changes = list(prev_res["change_records"])
        except Exception:
            pass
    all_changes = prior_changes + (change_records or []) + [
        {
            "timestamp": ts,
            "stage": "verify_and_pack",
            "action": f"Ran deterministic audit (overall_status={audit['overall_status']}) and packed Harbor result.json.",
            "details": {
                "checks_passed": sum(1 for c in audit["checks"] if c["status"] == "pass"),
                "checks_total": len(audit["checks"]),
                "uncertainty_count": len(audit["uncertainties"]),
                "artifact_count": len(artifacts),
            },
        }
    ]

    status = audit["overall_status"]
    if status == "completed":
        reason = "All selected pages parsed cleanly with verified anchors and zero unresolved blockers."
    elif status == "blocked":
        reason = triage.get("error") or "Input PDF is encrypted, corrupted, or unreadable."
    else:
        cats = sorted({u["category"] for u in audit["uncertainties"]})
        reason = f"Partial result: parsed available content honestly; unresolved items in categories {cats}."

    payload: Dict[str, Any] = {
        "case_id": case_data.get("case_id") or manifest.get("case_id") or "unknown_case",
        "status": status,
        "status_reason": reason,
        "generated_at": ts,
        "summary": summary_obj,
        "parsed_result": parsed_result_index,
        "sources": sources,
        "uncertainty": audit["uncertainties"],
        "change_records": all_changes,
        "audit_summary": {
            "overall_status": audit["overall_status"],
            "checks": audit["checks"],
            "metrics": audit.get("metrics", {}),
        },
        "artifacts": artifacts,
    }

    packed = preserve_output_contract(case_data, payload)
    write_json_atomic(output_dir / "result.json", packed)
    return packed


def validate_existing_result(case_path: Optional[Path], result_path: Path) -> Tuple[bool, List[str]]:
    """Validate that an existing /app/output/result.json satisfies Harbor contract invariants."""
    errors: List[str] = []
    if not result_path.is_file():
        return False, [f"Result file not found: {result_path}"]
    res = read_json(result_path)
    if not isinstance(res, dict):
        return False, ["result.json root is not a JSON object."]

    for req_key in ("case_id", "status", "sources", "uncertainty", "change_records"):
        if req_key not in res:
            errors.append(f"Missing required field: {req_key}")

    if res.get("status") not in ("completed", "partial", "blocked", "failed"):
        errors.append(f"Invalid status value: {res.get('status')}")

    if case_path and case_path.is_file():
        case_data = read_json(case_path)
        if isinstance(case_data, dict):
            if "case_id" in case_data and res.get("case_id") != case_data["case_id"]:
                errors.append(f"case_id mismatch: expected {case_data['case_id']}, got {res.get('case_id')}")
            if "output_contract" in case_data:
                if "output_contract" not in res:
                    errors.append("Missing original output_contract field.")
                elif res["output_contract"] != case_data["output_contract"]:
                    errors.append("output_contract differs from original case.json output_contract.")
                if isinstance(case_data["output_contract"], dict):
                    for k in case_data["output_contract"]:
                        if k not in res:
                            errors.append(f"Missing mirrored output_contract key at top level: {k}")

    return len(errors) == 0, errors


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify parsed outputs and pack Harbor result.json.")
    parser.add_argument("--case", default=None, help="Path to case.json")
    parser.add_argument("--work-dir", default="/app/work", help="Working directory")
    parser.add_argument("--output-dir", default="/app/output", help="Output directory")
    parser.add_argument("--validate-only", action="store_true", help="Only validate existing output_dir/result.json")
    args = parser.parse_args()

    case_p = Path(args.case) if args.case else (Path("/input/case.json") if Path("/input/case.json").is_file() else None)
    out_dir = Path(args.output_dir)

    if args.validate_only:
        ok, errs = validate_existing_result(case_p, out_dir / "result.json")
        if ok:
            print("[validate] PASS: result.json satisfies Harbor output_contract and required fields.")
            return 0
        for e in errs:
            print(f"[validate] FAIL: {e}", file=sys.stderr)
        return 1

    packed = run_verify_and_pack(case_path=case_p, work_dir=Path(args.work_dir), output_dir=out_dir)
    print(
        f"[pack] case_id={packed['case_id']} status={packed['status']} "
        f"uncertainties={len(packed['uncertainty'])} artifacts={len(packed['artifacts'])}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
