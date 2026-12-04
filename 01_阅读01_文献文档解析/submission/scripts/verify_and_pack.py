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
    _extract_contract_specs,
    find_contract_placeholder_leaks,
    preserve_output_contract,
    safe_read_json,
    utc_now_iso,
    write_json_atomic,
)


def _table_headers(tbl: Dict[str, Any]) -> List[str]:
    mat = tbl.get("matrix") or []
    if not mat or not mat[0]:
        return []
    hr = max(1, min(int(tbl.get("header_rows") or 1), len(mat)))
    ncols = len(mat[0])
    if hr == 1:
        return [str(c) for c in mat[0]]
    headers: List[str] = []
    for c in range(ncols):
        parts = []
        for r in range(hr):
            v = str(mat[r][c]).strip() if c < len(mat[r]) else ""
            if v and (not parts or parts[-1] != v):
                parts.append(v)
        headers.append(" / ".join(parts))
    return headers


def build_document_structure(triage: Dict[str, Any], parsed: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Build compact, provenance-traceable top-level document_structure (Topic #108)."""
    if parsed is None:
        return {
            "title": None,
            "authors": None,
            "abstract": None,
            "page_count": int(triage.get("page_count", 0) or 0),
            "sections": [],
            "tables": [],
            "stitched_tables": [],
            "figures": [],
            "equations": [],
            "footnotes": [],
            "references_count": 0,
            "running_elements_count": 0,
        }

    meta = parsed.get("metadata") or {}
    abs_raw = meta.get("abstract")
    abstract_compact = (abs_raw[:1200] if isinstance(abs_raw, str) else None)
    return {
        "title": meta.get("title"),
        "authors": meta.get("authors"),
        "abstract": abstract_compact,
        "page_count": int(triage.get("page_count", 0) or 0),
        "sections": [
            {
                "section_id": s["section_id"],
                "level": s["level"],
                "number": s.get("number"),
                "heading": s["heading"],
                "page_span": s.get("page_span"),
                "start_page": s["start_anchor"].get("page_pdf_index") if isinstance(s.get("start_anchor"), dict) else None,
                "block_count": len(s.get("block_ids", [])),
            }
            for s in parsed.get("sections", [])
        ],
        "tables": [
            {
                "table_id": t["table_id"],
                "table_number": t.get("table_number"),
                "caption": t.get("caption"),
                "headers": _table_headers(t),
                "row_count": int(t.get("row_count", 0) or 0),
                "col_count": int(t.get("col_count", 0) or 0),
                "pages": [t["page_pdf_index"]] if t.get("page_pdf_index") is not None else [],
                "extraction_mode": t.get("extraction_mode"),
            }
            for t in parsed.get("tables", [])
        ],
        "stitched_tables": [
            {
                "stitched_table_id": st["stitched_table_id"],
                "table_number": st.get("table_number"),
                "caption": st.get("caption"),
                "headers": _table_headers(st),
                "row_count": int(st.get("row_count", 0) or 0),
                "col_count": int(st.get("col_count", 0) or 0),
                "pages": (
                    list(range(st["page_span"][0], st["page_span"][1] + 1))
                    if isinstance(st.get("page_span"), list) and len(st["page_span"]) == 2
                    else []
                ),
                "segment_ids": st.get("segment_ids", []),
            }
            for st in parsed.get("stitched_tables", [])
        ],
        "figures": [
            {
                "caption_id": fc.get("caption_id"),
                "figure_number": fc.get("figure_number"),
                "page": fc.get("page_pdf_index"),
                "block_id": fc.get("block_id"),
                "caption": fc.get("text"),
            }
            for fc in parsed.get("figure_captions", [])
        ],
        "equations": [
            {
                "equation_id": eq["equation_id"],
                "label": eq.get("label"),
                "page": eq.get("page_pdf_index"),
                "block_id": eq.get("block_id"),
                "expression": eq.get("expression"),
                "symbol_fidelity": eq.get("symbol_fidelity"),
            }
            for eq in parsed.get("equations", [])
        ],
        "footnotes": [
            {
                "footnote_id": fn.get("footnote_id"),
                "marker": fn.get("marker"),
                "page": fn.get("page_pdf_index"),
                "text": fn.get("text"),
            }
            for fn in parsed.get("footnotes", [])
        ],
        "references_count": len(parsed.get("references", [])),
        "running_elements_count": len(parsed.get("running_elements", [])),
    }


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

    is_non_pdf = triage.get("source_format") == "non_pdf_text"
    page_count = int(triage.get("page_count", 0) or 0)
    if not is_non_pdf:
        page_count = max(1, page_count)
    blocks = parsed.get("blocks", [])
    pages = parsed.get("pages", [])
    sections = parsed.get("sections", [])
    tables = parsed.get("tables", [])
    equations = parsed.get("equations", [])
    running_elements = parsed.get("running_elements", [])

    # 1. Anchor validity audit (non-PDF inputs MUST keep page_pdf_index=None; never fabricate page=1)
    bad_anchors = 0
    total_anchors = 0
    geom_expected = (not is_non_pdf) and any(p.get("geometry_available") for p in pages)
    for b in blocks:
        total_anchors += 1
        p = b.get("page_pdf_index")
        bb = b.get("bbox")
        if is_non_pdf:
            if p is not None:
                bad_anchors += 1
        else:
            if not isinstance(p, int) or p < 1 or p > page_count:
                bad_anchors += 1
            elif geom_expected and b.get("provenance", {}).get("geometry_available", True):
                if not isinstance(bb, list) or len(bb) != 4 or bb[2] < bb[0] or bb[3] < bb[1]:
                    bad_anchors += 1
    for t in tables:
        total_anchors += 1
        p = t.get("page_pdf_index")
        bb = t.get("bbox")
        if is_non_pdf:
            if p is not None:
                bad_anchors += 1
        elif not isinstance(p, int) or p < 1 or p > page_count or not isinstance(bb, list) or len(bb) != 4:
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

    # Determine honest overall_status (NEVER completed if 0 structured blocks)
    if bad_anchors > 0:
        overall = "partial"
    elif unresolved_image_pages > 0 or low_conf_ocr_pages > 0 or len(image_only_tables) > 0 or len(garbled_blocks) > 0:
        overall = "partial"
    elif len(blocks) == 0:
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
            "low_conf_ocr_pages": low_conf_ocr_pages,
            "image_only_tables": len(image_only_tables),
            "ragged_tables": ragged_tables,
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


def _clean_stale_output_artifacts(output_dir: Path) -> None:
    """Remove stale parsed deliverables/previews when current input is unreadable/blocked."""
    for rel in ("parsed_document.json", "parsed_document.md", "tables.json"):
        p = output_dir / rel
        if p.is_file():
            try:
                p.unlink()
            except OSError:
                pass
    previews_dir = output_dir / "previews"
    if previews_dir.is_dir():
        for png in previews_dir.glob("*.png"):
            try:
                png.unlink()
            except OSError:
                pass


def compute_exit_code(
    packed: Dict[str, Any],
    strict: bool = False,
    allow_partial: bool = False,
) -> int:
    """Determine CLI exit code under --strict and --allow-partial semantics.

    - --strict without --allow-partial: exit 1 if verification fails or contract leaks exist.
    - --allow-partial (even alongside --strict): exit 0 when an honest result.json was written.
    - default (neither flag): exit 0.
    """
    if allow_partial:
        return 0
    if strict:
        verif = packed.get("verification") if isinstance(packed.get("verification"), dict) else {}
        oci = verif.get("output_contract_integrity") if isinstance(verif.get("output_contract_integrity"), dict) else {}
        if verif.get("status") != "pass" or oci.get("status") != "pass" or oci.get("leak_count", 0) > 0:
            return 1
        if packed.get("case_status") != "completed":
            return 1
    return 0


def run_verify_and_pack(
    case_path: Optional[Path],
    work_dir: Path,
    output_dir: Path,
    change_records: Optional[List[Dict[str, Any]]] = None,
    contract_values_path: Optional[Path] = None,
    contract_values: Optional[Dict[str, Any]] = None,
    strict: bool = False,
    allow_partial: bool = False,
) -> Dict[str, Any]:
    ts = utc_now_iso()
    output_dir.mkdir(parents=True, exist_ok=True)
    (work_dir / "audit").mkdir(parents=True, exist_ok=True)

    case_data: Dict[str, Any] = {}
    case_load_error: Optional[str] = None
    if case_path and case_path.is_file():
        loaded_case, err = safe_read_json(case_path)
        if err:
            case_load_error = err
        elif isinstance(loaded_case, dict):
            case_data = loaded_case
        else:
            case_load_error = "case.json root is not a JSON object."

    cv_data: Dict[str, Any] = {}
    cv_error: Optional[str] = None
    if contract_values_path is not None:
        if not contract_values_path.is_file():
            cv_error = f"contract-values file not found: {contract_values_path}"
        else:
            loaded_cv, err = safe_read_json(contract_values_path)
            if err:
                cv_error = err
            elif isinstance(loaded_cv, dict):
                cv_data.update(loaded_cv)
            else:
                cv_error = "contract-values JSON root must be a JSON object."
    if isinstance(contract_values, dict):
        cv_data.update(contract_values)

    manifest_path = work_dir / "bootstrap_manifest.json"
    loaded_manifest, _ = safe_read_json(manifest_path)
    manifest: Dict[str, Any] = loaded_manifest if isinstance(loaded_manifest, dict) else {}
    if not case_load_error and manifest.get("case_load_error"):
        case_load_error = str(manifest["case_load_error"])

    triage_path = work_dir / "triage" / "triage_report.json"
    loaded_triage, triage_err = safe_read_json(triage_path)
    if isinstance(loaded_triage, dict):
        triage = loaded_triage
    else:
        triage = {
            "readable": False,
            "error": triage_err or "Triage report missing.",
            "summary": {"document_class": "unreadable_or_missing"},
        }

    parsed_src = work_dir / "structure" / "parsed_document.json"
    parsed_md_src = work_dir / "structure" / "parsed_document.md"
    tables_src = work_dir / "tables" / "tables.json"
    ocr_src = work_dir / "ocr" / "ocr_results.json"

    triage_readable = bool(triage.get("readable")) and (case_load_error is None)

    # Reuse-directory anti-contamination guard: NEVER read stale parsed/tables/crops when unreadable!
    if triage_readable:
        loaded_parsed, _ = safe_read_json(parsed_src)
        loaded_tables, _ = safe_read_json(tables_src)
        loaded_ocr, _ = safe_read_json(ocr_src)
        parsed = loaded_parsed if isinstance(loaded_parsed, dict) else None
        tables_doc = loaded_tables if isinstance(loaded_tables, dict) else None
        ocr_doc = loaded_ocr if isinstance(loaded_ocr, dict) else None
    else:
        parsed = None
        tables_doc = None
        ocr_doc = None
        _clean_stale_output_artifacts(output_dir)

    audit = audit_parsed_document(triage, parsed, tables_doc, ocr_doc)
    uncertainties: List[Dict[str, Any]] = list(audit.get("uncertainties", []))
    missing_information: List[Dict[str, Any]] = []

    if case_load_error:
        uncertainties.append({
            "category": "encrypted_or_blocked",
            "page": None,
            "bbox": None,
            "detail": case_load_error,
            "artifact_path": str(case_path) if case_path else None,
        })
        missing_information.append({
            "field": "case.json",
            "reason_code": "parse_failed",
            "detail": case_load_error,
        })

    if cv_error:
        uncertainties.append({
            "category": "not_present",
            "page": None,
            "bbox": None,
            "detail": cv_error,
            "artifact_path": str(contract_values_path) if contract_values_path else None,
        })
        missing_information.append({
            "field": "contract_values",
            "reason_code": "parse_failed",
            "detail": cv_error,
        })

    if len(manifest.get("pdf_files", [])) > 1:
        pdf_names = [pf.get("name", "?") for pf in manifest["pdf_files"]]
        uncertainties.append({
            "category": "low_confidence_structure",
            "page": None,
            "bbox": None,
            "detail": (
                f"Multiple PDF files discovered ({len(pdf_names)} files: {', '.join(pdf_names)}); "
                f"primary pipeline parsed '{triage.get('pdf_name') or pdf_names[0]}'."
            ),
            "artifact_path": triage.get("pdf_path"),
        })

    if not triage_readable and not case_load_error:
        missing_information.append({
            "field": "source_document",
            "reason_code": "encrypted_or_blocked" if triage.get("needs_password") else "parse_failed",
            "detail": triage.get("error") or "Source document could not be read or parsed.",
        })
    elif triage_readable and parsed is not None:
        for u in uncertainties:
            cat = u.get("category")
            if cat in ("image_only", "garbled_glyph", "ocr_low_confidence"):
                missing_information.append({
                    "field": f"page_{u['page']}" if u.get("page") is not None else "document_content",
                    "reason_code": cat,
                    "detail": u.get("detail", ""),
                })

    # Copy key deliverables and rendered crops into output_dir ONLY when readable
    artifacts: List[Dict[str, Any]] = []
    copy_candidates = [
        (triage_path, "triage_report.json", "triage_json", "Per-page PDF diagnostics and classification"),
    ]
    if triage_readable and parsed is not None:
        copy_candidates = [
            (parsed_src, "parsed_document.json", "structured_json", "Complete structured document with page+bbox provenance"),
            (parsed_md_src, "parsed_document.md", "markdown", "Clean provenance-anchored Markdown representation"),
            (tables_src, "tables.json", "tables_json", "Extracted & cross-page stitched tables (JSON/HTML/Markdown)"),
        ] + copy_candidates

    for src, rel_name, kind, desc in copy_candidates:
        dst = _copy_if_exists(src, output_dir / rel_name)
        if dst:
            artifacts.append({
                "path": rel_name,
                "type": kind,
                "size_bytes": dst.stat().st_size,
                "description": desc,
            })

    # Copy rendered PNG crops/page previews into output_dir/previews/ ONLY when readable
    crops_src_dir = work_dir / "crops"
    if triage_readable and crops_src_dir.is_dir():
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
        src_type = "non_pdf_input" if triage.get("source_format") == "non_pdf_text" else "pdf_input"
        sources.append({
            "type": src_type,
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
        primary_resolved = str(Path(triage["pdf_path"]).resolve()) if Path(triage["pdf_path"]).exists() else str(triage["pdf_path"])
        for pf in manifest.get("pdf_files", []):
            pf_path = pf.get("path")
            if pf_path and pf_path != primary_resolved and pf_path != triage.get("pdf_path"):
                sources.append({"type": "pdf_input_secondary", **pf})
    elif manifest.get("pdf_files"):
        for pf in manifest["pdf_files"]:
            sources.append({"type": "pdf_input", **pf})
    elif manifest.get("non_pdf_files"):
        for nf in manifest["non_pdf_files"]:
            sources.append({"type": "non_pdf_input", **nf})

    # Build concise summary, document_structure, & backward-compatible parsed_result index
    summary_obj: Dict[str, Any] = {
        "document_class": triage.get("summary", {}).get("document_class"),
        "page_count": triage.get("page_count", 0),
        "title": (parsed or {}).get("metadata", {}).get("title"),
        "authors": (parsed or {}).get("metadata", {}).get("authors"),
        "metrics": audit.get("metrics", {}),
        "coverage": audit.get("coverage", {}),
    }
    doc_structure = build_document_structure(triage, parsed)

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

    current_case_id = case_data.get("case_id") or manifest.get("case_id") or "unknown_case"

    # Merge chronological change records & preserved agent fields ONLY when case_id matches!
    prior_changes: List[Dict[str, Any]] = []
    prev_same_case: Optional[Dict[str, Any]] = None
    existing_res_path = output_dir / "result.json"
    if existing_res_path.is_file():
        prev_res, _ = safe_read_json(existing_res_path)
        if isinstance(prev_res, dict) and prev_res.get("case_id") == current_case_id:
            prev_same_case = prev_res
            if isinstance(prev_res.get("change_records"), list):
                prior_changes = list(prev_res["change_records"])

    # Determine three-state parse_status & initial case_status BEFORE contract leak check
    backend_used = (parsed or {}).get("source_pdf", {}).get("backend_used") or triage.get("backend_used")
    if case_load_error or not triage_readable or parsed is None:
        parse_status = "failed"
        case_status = "blocked"
    elif audit["overall_status"] == "completed" and backend_used != "pypdf":
        parse_status = "ok"
        case_status = "completed"
    else:
        parse_status = "partial"
        case_status = "partial"

    all_changes = prior_changes + (change_records or []) + [
        {
            "timestamp": ts,
            "stage": "verify_and_pack",
            "action": f"Ran deterministic audit (parse_status={parse_status}, initial_case_status={case_status}) and packed Harbor result.json.",
            "details": {
                "checks_passed": sum(1 for c in audit["checks"] if c["status"] == "pass"),
                "checks_total": len(audit["checks"]),
                "uncertainty_count": len(uncertainties),
                "artifact_count": len(artifacts) + 1,
            },
        }
    ]

    payload: Dict[str, Any] = {
        "case_id": current_case_id,
        "parse_status": parse_status,
        "case_status": case_status,
        "status": case_status,
        "status_reason": "",
        "generated_at": ts,
        "missing_information": missing_information,
        "document_structure": doc_structure,
        "summary": summary_obj,
        "parsed_result": parsed_result_index,
        "sources": sources,
        "uncertainty": uncertainties,
        "change_records": all_changes,
        "audit_summary": {
            "overall_status": case_status,
            "checks": list(audit["checks"]),
            "metrics": audit.get("metrics", {}),
        },
        "artifacts": artifacts,
    }

    packed = preserve_output_contract(
        case_data,
        payload,
        contract_values=cv_data,
        existing_result=prev_same_case,
    )

    # Run two-tier placeholder leak detection against original output_contract
    orig_contract = case_data.get("output_contract")
    contract_leaks = find_contract_placeholder_leaks(packed, orig_contract) if case_load_error is None else []

    if contract_leaks:
        existing_missing_keys = {(m.get("field"), m.get("reason_code")) for m in packed["missing_information"]}
        for lk in contract_leaks:
            key_pair = (lk["field"], lk["reason"])
            if key_pair not in existing_missing_keys:
                existing_missing_keys.add(key_pair)
                packed["missing_information"].append({
                    "field": lk["field"],
                    "reason_code": lk["reason"],
                    "detail": f"Contract field '{lk['field']}' failed placeholder/completeness gate ({lk['reason']}).",
                })
            packed["uncertainty"].append({
                "category": "not_present",
                "page": None,
                "bbox": None,
                "detail": f"Unfilled or template-leaked output_contract field '{lk['field']}' ({lk['reason']}).",
                "artifact_path": None,
            })

    # Build top-level 7-item verification ledger (pass/fail)
    metrics = audit.get("metrics", {})
    oci_pass = (case_load_error is None) and (cv_error is None) and (len(contract_leaks) == 0)
    req_pop_pass = oci_pass and all(
        packed.get(k) is not None for k in ("case_id", "status", "sources", "uncertainty", "change_records")
    )
    anchor_pass = triage_readable and (parsed is not None) and (metrics.get("bad_anchors", 0) == 0)
    glyph_pass = triage_readable and (parsed is not None) and (metrics.get("garbled_block_count", 0) == 0)
    order_pass = (
        triage_readable
        and (parsed is not None)
        and (metrics.get("interleave_violations", 0) == 0)
        and (metrics.get("leaked_running", 0) == 0)
    )
    table_pass = (
        triage_readable
        and (parsed is not None)
        and (metrics.get("ragged_tables", 0) == 0)
        and (metrics.get("image_only_tables", 0) == 0)
    )
    ocr_pass = (
        triage_readable
        and (parsed is not None)
        and (metrics.get("unresolved_image_pages", 0) == 0)
        and (metrics.get("low_conf_ocr_pages", 0) == 0)
    )

    verif_passed = all((oci_pass, req_pop_pass, anchor_pass, glyph_pass, order_pass, table_pass, ocr_pass))
    verif_status = "pass" if verif_passed else "fail"

    verification: Dict[str, Any] = {
        "status": verif_status,
        "passed": verif_passed,
        "verified": verif_passed,
        "verification_passed": verif_passed,
        "audit_passed": verif_passed,
        "output_contract_integrity": {
            "status": "pass" if oci_pass else "fail",
            "leak_count": len(contract_leaks),
            "leaks": contract_leaks,
            "detail": (
                "All output_contract fields verified with zero template placeholder leaks."
                if oci_pass
                else (case_load_error or cv_error or f"Detected {len(contract_leaks)} unfilled/placeholder contract leak(s).")
            ),
        },
        "required_fields_populated": {
            "status": "pass" if req_pop_pass else "fail",
            "detail": (
                "All required envelope and contract fields populated."
                if req_pop_pass
                else f"Missing or placeholder-leaked required fields ({len(contract_leaks)} leak(s))."
            ),
        },
        "anchor_validity": {
            "status": "pass" if anchor_pass else "fail",
            "detail": (
                f"All extracted anchors valid (bad_anchors={metrics.get('bad_anchors', 0)})."
                if anchor_pass
                else (triage.get("error") or f"Invalid anchors detected (bad_anchors={metrics.get('bad_anchors', 0)}).")
            ),
        },
        "glyph_integrity": {
            "status": "pass" if glyph_pass else "fail",
            "detail": (
                "Zero garbled/unmapped glyph blocks."
                if glyph_pass
                else f"Garbled blocks={metrics.get('garbled_block_count', 0)} or source unreadable."
            ),
        },
        "reading_order_integrity": {
            "status": "pass" if order_pass else "fail",
            "detail": (
                "Zero column-interleaving violations and zero running header/footer leaks."
                if order_pass
                else f"interleave_violations={metrics.get('interleave_violations', 0)}, leaked_running={metrics.get('leaked_running', 0)}."
            ),
        },
        "table_extraction_integrity": {
            "status": "pass" if table_pass else "fail",
            "detail": (
                f"Tables={metrics.get('table_count', 0)}, stitched={metrics.get('stitched_table_count', 0)}, ragged=0, image_only=0."
                if table_pass
                else f"ragged_tables={metrics.get('ragged_tables', 0)}, image_only_tables={metrics.get('image_only_tables', 0)}."
            ),
        },
        "ocr_fallback_honesty": {
            "status": "pass" if ocr_pass else "fail",
            "detail": (
                "Zero unresolved scanned/image-only or low-confidence OCR pages."
                if ocr_pass
                else f"unresolved_image_pages={metrics.get('unresolved_image_pages', 0)}, low_conf_ocr_pages={metrics.get('low_conf_ocr_pages', 0)}."
            ),
        },
    }

    # Anti-contradiction gate: contract leaks or cv_error MUST downgrade completed -> partial
    if (contract_leaks or cv_error) and case_status == "completed":
        case_status = "partial"

    if case_status == "completed":
        reason = "All selected pages parsed cleanly with verified anchors, zero contract leaks, and zero unresolved blockers."
    elif case_status == "blocked":
        reason = case_load_error or triage.get("error") or "Input document is encrypted, corrupted, or unreadable."
    else:
        if contract_leaks:
            leak_fields = [lk["field"] for lk in contract_leaks]
            reason = (
                f"Partial result: document parse_status={parse_status}, but {len(contract_leaks)} "
                f"output_contract field(s) remain unfilled or contain placeholders: {leak_fields}."
            )
        else:
            cats = sorted({u["category"] for u in packed["uncertainty"]})
            reason = f"Partial result: parsed available content honestly; unresolved items in categories {cats}."

    packed["parse_status"] = parse_status
    packed["case_status"] = case_status
    packed["status"] = case_status
    packed["status_reason"] = reason
    packed["verification"] = verification
    packed["verification_passed"] = verif_passed
    for bool_alias in ("verified", "passed", "audit_passed"):
        if bool_alias in packed and isinstance(packed[bool_alias], bool):
            packed[bool_alias] = verif_passed

    # Keep audit_summary & audit_report.json completely synchronized with verification
    audit_checks = list(audit["checks"]) + [
        {
            "check": "output_contract_integrity",
            "status": verification["output_contract_integrity"]["status"],
            "detail": verification["output_contract_integrity"]["detail"],
        }
    ]
    packed["audit_summary"] = {
        "overall_status": case_status,
        "passed": verif_passed,
        "verified": verif_passed,
        "verification_passed": verif_passed,
        "audit_passed": verif_passed,
        "checks": audit_checks,
        "metrics": metrics,
    }

    audit_report = {
        "schema_version": "1.0.0",
        "created_at": ts,
        "parse_status": parse_status,
        "case_status": case_status,
        "overall_status": case_status,
        "passed": verif_passed,
        "verified": verif_passed,
        "verification_passed": verif_passed,
        "audit_passed": verif_passed,
        "checks": audit_checks,
        "coverage": audit.get("coverage", {}),
        "metrics": metrics,
        "verification": verification,
        "uncertainties": packed["uncertainty"],
    }
    write_json_atomic(work_dir / "audit" / "audit_report.json", audit_report)
    audit_out_path = output_dir / "audit_report.json"
    write_json_atomic(audit_out_path, audit_report)
    packed["artifacts"].append({
        "path": "audit_report.json",
        "type": "audit_json",
        "size_bytes": audit_out_path.stat().st_size,
        "description": "Deterministic self-audit checks, verification ledger, and metrics",
    })

    write_json_atomic(output_dir / "result.json", packed)
    return packed


def validate_existing_result(case_path: Optional[Path], result_path: Path) -> Tuple[bool, List[str]]:
    """Validate that an existing /app/output/result.json satisfies Harbor contract invariants."""
    errors: List[str] = []
    if not result_path.is_file():
        return False, [f"Result file not found: {result_path}"]
    res, res_err = safe_read_json(result_path)
    if res_err:
        return False, [res_err]
    if not isinstance(res, dict):
        return False, ["result.json root is not a JSON object."]

    for req_key in ("case_id", "status", "sources", "uncertainty", "change_records"):
        if req_key not in res:
            errors.append(f"Missing required field: {req_key}")

    if res.get("status") not in ("completed", "partial", "blocked", "failed"):
        errors.append(f"Invalid status value: {res.get('status')}")
    if "case_status" in res and res.get("case_status") != res.get("status"):
        errors.append(f"status ({res.get('status')}) disagrees with case_status ({res.get('case_status')})")
    if "parse_status" in res and res.get("parse_status") not in ("ok", "partial", "failed"):
        errors.append(f"Invalid parse_status value: {res.get('parse_status')}")

    if case_path and case_path.is_file():
        case_data, case_err = safe_read_json(case_path)
        if case_err:
            errors.append(case_err)
        elif isinstance(case_data, dict):
            if "case_id" in case_data and res.get("case_id") != case_data["case_id"]:
                errors.append(f"case_id mismatch: expected {case_data['case_id']}, got {res.get('case_id')}")
            if "output_contract" in case_data:
                orig_c = case_data["output_contract"]
                if "output_contract" not in res:
                    errors.append("Missing original output_contract field.")
                elif res["output_contract"] != orig_c:
                    errors.append("output_contract differs from original case.json output_contract.")
                _defs, _specs, literal_keys, flat_meta, is_schema = _extract_contract_specs(orig_c)
                if isinstance(orig_c, dict) and not is_schema:
                    for k in list(literal_keys) + list(flat_meta.keys()):
                        if k not in res:
                            errors.append(f"Missing mirrored output_contract key at top level: {k}")
                leaks = find_contract_placeholder_leaks(res, orig_c)
                for lk in leaks:
                    errors.append(
                        f"Contract placeholder/completeness leak on '{lk['field']}': {lk['reason']} ({lk['value_preview']})"
                    )

    return len(errors) == 0, errors


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify parsed outputs and pack Harbor result.json.")
    parser.add_argument("--case", default=None, help="Path to case.json")
    parser.add_argument("--work-dir", default="/app/work", help="Working directory")
    parser.add_argument("--output-dir", default="/app/output", help="Output directory")
    parser.add_argument("--contract-values", default=None, help="Optional JSON file supplying custom output_contract field values")
    parser.add_argument("--strict", action="store_true", help="Exit 1 on verification failure or contract placeholder leaks (unless --allow-partial)")
    parser.add_argument("--allow-partial", action="store_true", help="Allow honest partial/blocked exit 0 even with --strict")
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

    packed = run_verify_and_pack(
        case_path=case_p,
        work_dir=Path(args.work_dir),
        output_dir=out_dir,
        contract_values_path=Path(args.contract_values) if args.contract_values else None,
        strict=args.strict,
        allow_partial=args.allow_partial,
    )
    print(
        f"[pack] case_id={packed['case_id']} parse_status={packed['parse_status']} "
        f"case_status={packed['case_status']} verification={packed['verification']['status']} "
        f"uncertainties={len(packed['uncertainty'])} artifacts={len(packed['artifacts'])}"
    )
    return compute_exit_code(packed, strict=args.strict, allow_partial=args.allow_partial)


if __name__ == "__main__":
    raise SystemExit(main())
