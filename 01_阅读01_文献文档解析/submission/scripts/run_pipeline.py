#!/usr/bin/env python3
"""End-to-End Orchestrator for Literature Document Parsing (V3).

Runs Steps 1-7 in a single deterministic invocation across:
- Single scientific PDF (fast path)
- Multi-PDF scientific corpora (all PDFs parsed and indexed under documents[])
- Polymorphic non-PDF inputs (JATS XML, material.json, corpus-manifest.json,
  DOCX, Markdown, TXT, LaTeX, HTML, or inline case.json text) with page=null
  and zero fake page fabrication.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

from _common import utc_now_iso, write_json_atomic, write_text_atomic
from case_bootstrap import resolve_input_file, run_bootstrap
from layout_extractor import run_layout_extraction
from ocr_fallback import run_ocr_fallback
from pdf_triage import run_triage
from polymorphic_ingest import merge_parsed_documents, parse_non_pdf_source
from structure_builder import run_structure_build
from table_extractor import run_table_extraction
from verify_and_pack import run_verify_and_pack


def _run_single_pdf_stages(
    target_pdf: Path,
    stage_dir: Path,
    crops_dir: Path,
    page_spec: Optional[str],
    enable_ocr: bool,
    render_crops: bool,
    ocr_lang: str,
    force_backend: str,
    doc_id: str,
    changes: List[Dict[str, Any]],
) -> Dict[str, Any]:
    triage_out = stage_dir / "triage" / "triage_report.json"
    layout_out = stage_dir / "layout" / "layout_blocks.json"
    tables_out = stage_dir / "tables" / "tables.json"
    ocr_out = stage_dir / "ocr" / "ocr_results.json"
    struct_json = stage_dir / "structure" / "parsed_document.json"
    struct_md = stage_dir / "structure" / "parsed_document.md"

    triage = run_triage(
        pdf_path=target_pdf,
        out_path=triage_out,
        page_spec=page_spec,
        force_backend=force_backend if force_backend in ("auto", "pymupdf", "poppler", "pypdf") else "auto",
    )
    changes.append({
        "timestamp": utc_now_iso(),
        "stage": "pdf_triage",
        "action": f"Triaged {target_pdf.name} (readable={triage['readable']}, class={triage['summary']['document_class']}).",
        "details": {
            "doc_id": doc_id,
            "page_count": triage.get("page_count", 0),
            "classification_counts": triage["summary"].get("classification_counts", {}),
            "needs_ocr_pages": triage["summary"].get("needs_ocr_pages", []),
            "garbled_pages": triage["summary"].get("garbled_pages", []),
        },
    })
    if not triage.get("readable"):
        return {
            "doc_id": doc_id,
            "readable": False,
            "triage": triage,
            "parsed_document": None,
            "parsed_markdown": "",
            "tables_document": None,
            "ocr_document": None,
            "doc_summary": {
                "doc_id": doc_id,
                "name": target_pdf.name,
                "path": str(target_pdf),
                "source_kind": "pdf",
                "readable": False,
                "error": triage.get("error"),
                "page_count": triage.get("page_count", 0),
            },
        }

    layout = run_layout_extraction(
        pdf_path=target_pdf,
        out_path=layout_out,
        page_spec=page_spec,
        force_backend=force_backend,
    )
    changes.append({
        "timestamp": utc_now_iso(),
        "stage": "layout_extractor",
        "action": f"Extracted layout blocks for {target_pdf.name} via {layout['backend_used']}.",
        "details": {
            "doc_id": doc_id,
            "block_count": len(layout.get("blocks", [])),
            "running_element_count": len(layout.get("running_elements", [])),
            "footnote_count": len(layout.get("footnotes", [])),
            "stitched_paragraph_count": len(layout.get("stitched_paragraphs", [])),
        },
    })

    tables = run_table_extraction(
        pdf_path=target_pdf,
        layout_path=layout_out,
        out_path=tables_out,
        crops_dir=crops_dir,
        page_spec=page_spec,
        render_crops=render_crops,
    )
    changes.append({
        "timestamp": utc_now_iso(),
        "stage": "table_extractor",
        "action": (
            f"Extracted {tables['table_count']} tables ({tables['stitched_table_count']} stitched, "
            f"{tables.get('missing_table_segment_count', 0)} missing_segments) for {target_pdf.name}."
        ),
        "details": {
            "doc_id": doc_id,
            "backend_used": tables["backend_used"],
            "table_count": tables["table_count"],
            "stitched_table_count": tables["stitched_table_count"],
            "image_only_table_count": tables["image_only_table_count"],
            "missing_table_segment_count": tables.get("missing_table_segment_count", 0),
        },
    })

    ocr_res = run_ocr_fallback(
        pdf_path=target_pdf,
        triage_path=triage_out,
        out_path=ocr_out,
        crops_dir=crops_dir,
        dpi=300,
        lang=ocr_lang,
        enable_ocr=enable_ocr,
    )
    if ocr_res["pages_requested"]:
        changes.append({
            "timestamp": utc_now_iso(),
            "stage": "ocr_fallback",
            "action": f"Processed {len(ocr_res['pages'])} flagged page(s) in {target_pdf.name} (ocr_available={ocr_res['ocr_available']}).",
            "details": {
                "doc_id": doc_id,
                "pages_requested": ocr_res["pages_requested"],
                "statuses": {str(p["page_pdf_index"]): p["status"] for p in ocr_res["pages"]},
            },
        })

    parsed = run_structure_build(
        triage_path=triage_out,
        layout_path=layout_out,
        tables_path=tables_out,
        ocr_path=ocr_out,
        out_json=struct_json,
        out_md=struct_md,
        crops_dir=crops_dir,
        render_equation_crops=render_crops,
    )
    parsed_md = struct_md.read_text(encoding="utf-8") if struct_md.is_file() else ""
    changes.append({
        "timestamp": utc_now_iso(),
        "stage": "structure_builder",
        "action": f"Built hierarchical document JSON and provenance-anchored Markdown for {target_pdf.name}.",
        "details": {
            "doc_id": doc_id,
            "section_count": len(parsed["sections"]),
            "equation_count": len(parsed["equations"]),
            "figure_caption_count": len(parsed["figure_captions"]),
            "reference_count": len(parsed["references"]),
        },
    })

    return {
        "doc_id": doc_id,
        "readable": True,
        "triage": triage,
        "parsed_document": parsed,
        "parsed_markdown": parsed_md,
        "tables_document": tables,
        "ocr_document": ocr_res,
        "doc_summary": {
            "doc_id": doc_id,
            "name": target_pdf.name,
            "path": str(target_pdf),
            "sha256": triage.get("sha256"),
            "size_bytes": triage.get("size_bytes"),
            "source_kind": "pdf",
            "location_type": "pdf_page_bbox",
            "readable": True,
            "page_count": triage.get("page_count", 0),
            "document_class": triage.get("summary", {}).get("document_class"),
            "extraction_backend": parsed.get("source_pdf", {}).get("backend_used") or triage.get("backend_used"),
            "title": parsed.get("metadata", {}).get("title"),
            "section_count": len(parsed.get("sections", [])),
            "table_count": len(parsed.get("tables", [])),
            "equation_count": len(parsed.get("equations", [])),
        },
    }


def run_pipeline(
    case_path: Optional[Path],
    task_path: Optional[Path],
    pdf_path: Optional[Path],
    work_dir: Path,
    output_dir: Path,
    page_spec: Optional[str] = None,
    enable_ocr: bool = True,
    render_crops: bool = True,
    ocr_lang: str = "auto",
    force_backend: str = "auto",
    resources_yaml: Optional[Path] = None,
    contract_values_path: Optional[Path] = None,
) -> Dict[str, Any]:
    changes: List[Dict[str, Any]] = []

    # Step 1: Bootstrap & early partial checkpoint
    manifest = run_bootstrap(
        case_path=case_path,
        task_path=task_path,
        pdf_path=pdf_path,
        work_dir=work_dir,
        output_dir=output_dir,
        resources_yaml=resources_yaml,
    )

    pdf_records = manifest.get("pdf_files", [])
    non_pdf_sources = manifest.get("non_pdf_sources", [])

    if not pdf_records and not non_pdf_sources:
        return run_verify_and_pack(
            case_path=case_path,
            task_path=task_path,
            work_dir=work_dir,
            output_dir=output_dir,
            change_records=changes,
            contract_values_path=contract_values_path,
        )

    crops_dir = work_dir / "crops"

    # Fast path: single PDF and no separate non-PDF content sources
    if len(pdf_records) == 1 and not non_pdf_sources:
        target_pdf = Path(pdf_records[0]["path"])
        _run_single_pdf_stages(
            target_pdf=target_pdf,
            stage_dir=work_dir,
            crops_dir=crops_dir,
            page_spec=page_spec,
            enable_ocr=enable_ocr,
            render_crops=render_crops,
            ocr_lang=ocr_lang,
            force_backend=force_backend,
            doc_id="doc1",
            changes=changes,
        )
        return run_verify_and_pack(
            case_path=case_path,
            task_path=task_path,
            work_dir=work_dir,
            output_dir=output_dir,
            change_records=changes,
            contract_values_path=contract_values_path,
        )

    # Multi-PDF and/or polymorphic non-PDF path
    doc_entries: List[Dict[str, Any]] = []
    unreadable_entries: List[Dict[str, Any]] = []
    merged_ocr_pages: List[Dict[str, Any]] = []
    combined_triage_pages: List[Dict[str, Any]] = []
    combined_needs_ocr: List[int] = []
    combined_garbled: List[int] = []
    total_pdf_pages = 0

    doc_counter = 0
    for pf_rec in pdf_records:
        doc_counter += 1
        did = f"doc{doc_counter}"
        sub_dir = work_dir / "docs" / did
        res = _run_single_pdf_stages(
            target_pdf=Path(pf_rec["path"]),
            stage_dir=sub_dir,
            crops_dir=crops_dir,
            page_spec=page_spec,
            enable_ocr=enable_ocr,
            render_crops=render_crops,
            ocr_lang=ocr_lang,
            force_backend=force_backend,
            doc_id=did,
            changes=changes,
        )
        if res["readable"] and res["parsed_document"] is not None:
            doc_entries.append(res)
            tr = res["triage"]
            total_pdf_pages += int(tr.get("page_count", 0))
            for tp in tr.get("pages", []):
                tp_cp = dict(tp)
                tp_cp["doc_id"] = did
                combined_triage_pages.append(tp_cp)
            if res["ocr_document"]:
                for op in res["ocr_document"].get("pages", []):
                    op_cp = dict(op)
                    op_cp["doc_id"] = did
                    merged_ocr_pages.append(op_cp)
            combined_needs_ocr.extend(tr.get("summary", {}).get("needs_ocr_pages", []))
            combined_garbled.extend(tr.get("summary", {}).get("garbled_pages", []))
        else:
            unreadable_entries.append(res)

    for ns in non_pdf_sources:
        doc_counter += 1
        did = f"doc{doc_counter}"
        try:
            parsed_bundle = parse_non_pdf_source(ns, doc_id=did)
            pd = parsed_bundle["parsed_document"]
            summary = {
                "doc_id": did,
                "name": ns.get("name"),
                "path": ns.get("path"),
                "sha256": ns.get("sha256"),
                "size_bytes": ns.get("size_bytes"),
                "source_kind": ns.get("kind"),
                "location_type": pd["source_pdf"].get("location_type"),
                "readable": True,
                "page_count": 0,
                "has_pdf_pages": False,
                "document_class": parsed_bundle["triage"]["summary"]["document_class"],
                "extraction_backend": pd["source_pdf"].get("backend_used"),
                "title": pd.get("metadata", {}).get("title"),
                "section_count": len(pd.get("sections", [])),
                "table_count": len(pd.get("tables", [])),
                "equation_count": len(pd.get("equations", [])),
            }
            sub_dir = work_dir / "docs" / did
            write_json_atomic(sub_dir / "parsed_document.json", pd)
            write_text_atomic(sub_dir / "parsed_document.md", parsed_bundle["parsed_markdown"])
            doc_entries.append({
                "doc_id": did,
                "readable": True,
                "triage": parsed_bundle["triage"],
                "parsed_document": pd,
                "parsed_markdown": parsed_bundle["parsed_markdown"],
                "tables_document": parsed_bundle["tables_document"],
                "ocr_document": None,
                "doc_summary": summary,
            })
            changes.append({
                "timestamp": utc_now_iso(),
                "stage": "polymorphic_ingest",
                "action": f"Parsed non-PDF source {ns.get('name')} ({ns.get('kind')}) with location_type={summary['location_type']} and page=null.",
                "details": {
                    "doc_id": did,
                    "block_count": len(pd.get("blocks", [])),
                    "section_count": len(pd.get("sections", [])),
                    "table_count": len(pd.get("tables", [])),
                },
            })
        except Exception as exc:
            unreadable_entries.append({
                "doc_id": did,
                "readable": False,
                "triage": {"readable": False, "error": str(exc), "pdf_path": ns.get("path"), "pdf_name": ns.get("name")},
                "doc_summary": {
                    "doc_id": did,
                    "name": ns.get("name"),
                    "path": ns.get("path"),
                    "source_kind": ns.get("kind"),
                    "readable": False,
                    "error": str(exc),
                },
            })

    if doc_entries:
        merged = merge_parsed_documents(doc_entries)
        write_json_atomic(work_dir / "structure" / "parsed_document.json", merged["parsed_document"])
        write_text_atomic(work_dir / "structure" / "parsed_document.md", merged["parsed_markdown"])
        write_json_atomic(work_dir / "tables" / "tables.json", merged["tables_document"])
        write_json_atomic(
            work_dir / "ocr" / "ocr_results.json",
            {
                "schema_version": "1.1.0",
                "ocr_available": manifest["backends"].get("ocr_available", False),
                "pages_requested": [p.get("page_pdf_index") for p in merged_ocr_pages],
                "pages": merged_ocr_pages,
            },
        )
        has_pdf = any(d["doc_summary"].get("source_kind") == "pdf" for d in doc_entries)
        primary_triage = doc_entries[0]["triage"]
        pdf_cross_checks = [
            d["triage"]["cross_engine_sanity"]
            for d in doc_entries
            if d["doc_summary"].get("source_kind") == "pdf"
            and isinstance(d["triage"].get("cross_engine_sanity"), dict)
        ]
        if any(c.get("discrepancy") for c in pdf_cross_checks):
            bad_cc = next(c for c in pdf_cross_checks if c.get("discrepancy"))
            agg_cross_engine = dict(bad_cc)
        elif any(c.get("status") == "ok" for c in pdf_cross_checks):
            ok_cc = next(c for c in pdf_cross_checks if c.get("status") == "ok")
            agg_cross_engine = dict(ok_cc)
        elif any(c.get("status") == "single_backend_only" for c in pdf_cross_checks):
            agg_cross_engine = dict(next(c for c in pdf_cross_checks if c.get("status") == "single_backend_only"))
        else:
            agg_cross_engine = {
                "status": "skipped",
                "primary_backend": primary_triage.get("backend_used"),
                "secondary_backend": None,
                "ratio": None,
                "discrepancy": False,
                "detail": "Skipped cross-engine PDF sanity check (non-PDF or scanned corpus).",
            }
        agg_triage = {
            "readable": True,
            "multi_document": len(doc_entries) + len(unreadable_entries) > 1,
            "has_pdf_pages": has_pdf,
            "pdf_name": primary_triage.get("pdf_name"),
            "pdf_path": primary_triage.get("pdf_path"),
            "sha256": primary_triage.get("sha256"),
            "size_bytes": primary_triage.get("size_bytes"),
            "page_count": total_pdf_pages if has_pdf else 0,
            "backend_used": "multi_document" if len(doc_entries) > 1 else primary_triage.get("backend_used"),
            "pages": combined_triage_pages,
            "documents": [d["doc_summary"] for d in doc_entries] + [u["doc_summary"] for u in unreadable_entries],
            "unreadable_documents": [u["doc_summary"] for u in unreadable_entries],
            "cross_engine_sanity": agg_cross_engine,
            "summary": {
                "document_class": (
                    "multi_document_corpus"
                    if len(doc_entries) > 1
                    else primary_triage.get("summary", {}).get("document_class", "polymorphic_document")
                ),
                "classification_counts": primary_triage.get("summary", {}).get("classification_counts", {}),
                "needs_ocr_pages": combined_needs_ocr,
                "garbled_pages": combined_garbled,
                "large_document_mode": total_pdf_pages > 40,
                "cross_engine_status": agg_cross_engine.get("status"),
                "cross_engine_ratio": agg_cross_engine.get("ratio"),
            },
        }
        write_json_atomic(work_dir / "triage" / "triage_report.json", agg_triage)
    elif unreadable_entries:
        write_json_atomic(work_dir / "triage" / "triage_report.json", unreadable_entries[0]["triage"])

    return run_verify_and_pack(
        case_path=case_path,
        task_path=task_path,
        work_dir=work_dir,
        output_dir=output_dir,
        change_records=changes,
        contract_values_path=contract_values_path,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Run complete literature document parsing pipeline (V3).")
    parser.add_argument("--case", default=None, help="Path to case.json (default: /input/case.json)")
    parser.add_argument("--task", default=None, help="Path to task.md (default: /input/task.md)")
    parser.add_argument("--pdf", default=None, help="Explicit path to target PDF file")
    parser.add_argument("--work-dir", default="/app/work", help="Working directory (default: /app/work)")
    parser.add_argument("--output-dir", default="/app/output", help="Output directory (default: /app/output)")
    parser.add_argument("--pages", default=None, help="Optional 1-based page range, e.g. 1-10")
    parser.add_argument("--enable-ocr", dest="enable_ocr", action="store_true", default=True, help="Enable OCR fallback (default: true)")
    parser.add_argument("--no-ocr", dest="enable_ocr", action="store_false", help="Disable OCR execution (render PNGs only)")
    parser.add_argument("--render-crops", dest="render_crops", action="store_true", default=True, help="Render PNG crops for equations/raster tables")
    parser.add_argument("--no-crops", dest="render_crops", action="store_false", help="Disable PNG crop rendering")
    parser.add_argument("--ocr-lang", default="auto", help="Tesseract language pack (default: auto)")
    parser.add_argument("--force-backend", default="auto", choices=["auto", "pymupdf", "pdfplumber", "poppler", "pypdf"])
    parser.add_argument("--resources-yaml", default=None, help="Optional path to environment/resources.yaml")
    parser.add_argument("--contract-values", default=None, help="Optional JSON file overriding top-level output_contract fields")
    args = parser.parse_args()

    case_path = resolve_input_file(args.case, [Path("/input/case.json"), Path("case.json")])
    task_default = [Path("/input/task.md"), Path("task.md")]
    if case_path:
        task_default.insert(0, case_path.parent / "task.md")
    task_path = resolve_input_file(args.task, task_default)

    packed = run_pipeline(
        case_path=case_path,
        task_path=task_path,
        pdf_path=Path(args.pdf) if args.pdf else None,
        work_dir=Path(args.work_dir),
        output_dir=Path(args.output_dir),
        page_spec=args.pages,
        enable_ocr=args.enable_ocr,
        render_crops=args.render_crops,
        ocr_lang=args.ocr_lang,
        force_backend=args.force_backend,
        resources_yaml=Path(args.resources_yaml) if args.resources_yaml else None,
        contract_values_path=Path(args.contract_values) if args.contract_values else None,
    )
    print(
        f"[pipeline] DONE case_id={packed['case_id']} parse_status={packed.get('parse_status')} "
        f"case_status={packed.get('case_status')} status={packed['status']} "
        f"uncertainties={len(packed.get('uncertainty', []))} artifacts={len(packed.get('artifacts', []))}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
