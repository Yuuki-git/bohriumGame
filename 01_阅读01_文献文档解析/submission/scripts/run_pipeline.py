#!/usr/bin/env python3
"""End-to-End Orchestrator for Literature Document Parsing.

Runs Steps 1-7 in a single deterministic invocation:
  1. case_bootstrap      -> discover inputs, probe backends, write early partial result.json
  2. pdf_triage          -> inspect encryption/corruption, classify pages
  3. layout_extractor    -> multi-column reading order, header/footer & footnote separation, scripts/symbols
  4. table_extractor     -> complex & booktabs tables, merged cells, cross-page stitching, raster detection
  5. ocr_fallback        -> targeted 300-DPI rendering & OCR for scanned/hybrid/garbled pages
  6. structure_builder   -> metadata, hierarchical sections, equations, captions, references, Markdown/JSON
  7. verify_and_pack     -> self-audit & Harbor result.json contract packaging
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

from _common import extract_non_pdf_document, utc_now_iso, write_json_atomic, write_text_atomic
from case_bootstrap import resolve_input_file, run_bootstrap
from layout_extractor import run_layout_extraction
from ocr_fallback import run_ocr_fallback
from pdf_triage import run_triage
from structure_builder import _build_markdown, run_structure_build
from table_extractor import run_table_extraction
from verify_and_pack import compute_exit_code, run_verify_and_pack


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
    strict: bool = False,
    allow_partial: bool = False,
) -> Dict[str, Any]:
    changes: List[Dict[str, Any]] = []

    # Step 1: Bootstrap & early non-completed checkpoint
    manifest = run_bootstrap(
        case_path=case_path,
        task_path=task_path,
        pdf_path=pdf_path,
        work_dir=work_dir,
        output_dir=output_dir,
        resources_yaml=resources_yaml,
    )

    if manifest.get("case_load_error"):
        return run_verify_and_pack(
            case_path=case_path,
            work_dir=work_dir,
            output_dir=output_dir,
            change_records=changes,
            contract_values_path=contract_values_path,
            strict=strict,
            allow_partial=allow_partial,
        )

    triage_out = work_dir / "triage" / "triage_report.json"
    layout_out = work_dir / "layout" / "layout_blocks.json"
    tables_out = work_dir / "tables" / "tables.json"
    ocr_out = work_dir / "ocr" / "ocr_results.json"
    struct_json = work_dir / "structure" / "parsed_document.json"
    struct_md = work_dir / "structure" / "parsed_document.md"
    crops_dir = work_dir / "crops"

    primary_pdf_str = manifest.get("primary_pdf")
    if not primary_pdf_str:
        primary_non_pdf_str = manifest.get("primary_non_pdf")
        if primary_non_pdf_str:
            np_path = Path(primary_non_pdf_str)
            triage_doc, parsed_doc, tables_doc = extract_non_pdf_document(np_path)
            write_json_atomic(triage_out, triage_doc)
            write_json_atomic(tables_out, tables_doc)
            if triage_doc.get("readable"):
                write_json_atomic(struct_json, parsed_doc)
                write_text_atomic(struct_md, _build_markdown(parsed_doc))
            changes.append({
                "timestamp": utc_now_iso(),
                "stage": "non_pdf_extract",
                "action": f"Extracted non-PDF input '{np_path.name}' with strict page=null anchors (blocks={len(parsed_doc['blocks'])}).",
                "details": {
                    "source_format": "non_pdf_text",
                    "readable": triage_doc["readable"],
                    "block_count": len(parsed_doc["blocks"]),
                },
            })
        return run_verify_and_pack(
            case_path=case_path,
            work_dir=work_dir,
            output_dir=output_dir,
            change_records=changes,
            contract_values_path=contract_values_path,
            strict=strict,
            allow_partial=allow_partial,
        )

    target_pdf = Path(primary_pdf_str)

    # Step 2: PDF Triage
    triage = run_triage(
        pdf_path=target_pdf,
        out_path=triage_out,
        page_spec=page_spec,
        force_backend=force_backend if force_backend in ("auto", "pymupdf", "pdfplumber", "poppler", "pypdf") else "auto",
    )
    changes.append({
        "timestamp": utc_now_iso(),
        "stage": "pdf_triage",
        "action": f"Triaged PDF (readable={triage['readable']}, class={triage['summary']['document_class']}).",
        "details": {
            "page_count": triage.get("page_count", 0),
            "classification_counts": triage["summary"].get("classification_counts", {}),
            "needs_ocr_pages": triage["summary"].get("needs_ocr_pages", []),
            "garbled_pages": triage["summary"].get("garbled_pages", []),
        },
    })

    if not triage.get("readable"):
        return run_verify_and_pack(
            case_path=case_path,
            work_dir=work_dir,
            output_dir=output_dir,
            change_records=changes,
            contract_values_path=contract_values_path,
            strict=strict,
            allow_partial=allow_partial,
        )

    # Step 3: Layout-Aware Multi-Column Extraction
    layout = run_layout_extraction(
        pdf_path=target_pdf,
        out_path=layout_out,
        page_spec=page_spec,
        force_backend=force_backend,
    )
    changes.append({
        "timestamp": utc_now_iso(),
        "stage": "layout_extractor",
        "action": f"Extracted layout blocks via {layout['backend_used']} with multi-column ordering and running element separation.",
        "details": {
            "block_count": len(layout.get("blocks", [])),
            "running_element_count": len(layout.get("running_elements", [])),
            "footnote_count": len(layout.get("footnotes", [])),
            "stitched_paragraph_count": len(layout.get("stitched_paragraphs", [])),
        },
    })

    # Step 4: Complex & Cross-Page Table Extraction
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
        "action": f"Extracted {tables['table_count']} tables ({tables['stitched_table_count']} stitched across pages).",
        "details": {
            "backend_used": tables["backend_used"],
            "table_count": tables["table_count"],
            "stitched_table_count": tables["stitched_table_count"],
            "image_only_table_count": tables["image_only_table_count"],
        },
    })

    # Step 5: Targeted OCR & Page Render Fallback (for scanned/hybrid/garbled pages)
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
            "action": f"Processed {len(ocr_res['pages'])} flagged page(s) (ocr_available={ocr_res['ocr_available']}).",
            "details": {
                "pages_requested": ocr_res["pages_requested"],
                "statuses": {str(p["page_pdf_index"]): p["status"] for p in ocr_res["pages"]},
            },
        })

    # Step 6: Structure Builder (JSON + Markdown)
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
    changes.append({
        "timestamp": utc_now_iso(),
        "stage": "structure_builder",
        "action": "Built hierarchical document JSON and provenance-anchored Markdown.",
        "details": {
            "section_count": len(parsed["sections"]),
            "equation_count": len(parsed["equations"]),
            "figure_caption_count": len(parsed["figure_captions"]),
            "reference_count": len(parsed["references"]),
        },
    })

    # Step 7: Deterministic Self-Audit & Harbor Packing
    return run_verify_and_pack(
        case_path=case_path,
        work_dir=work_dir,
        output_dir=output_dir,
        change_records=changes,
        contract_values_path=contract_values_path,
        strict=strict,
        allow_partial=allow_partial,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Run complete literature PDF parsing pipeline.")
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
    parser.add_argument("--contract-values", default=None, help="Optional JSON file supplying custom output_contract field values")
    parser.add_argument("--strict", action="store_true", help="Exit 1 on verification failure or contract placeholder leaks (unless --allow-partial)")
    parser.add_argument("--allow-partial", action="store_true", help="Allow honest partial/blocked exit 0 even with --strict")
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
        strict=args.strict,
        allow_partial=args.allow_partial,
    )
    print(
        f"[pipeline] DONE case_id={packed['case_id']} parse_status={packed.get('parse_status')} "
        f"case_status={packed.get('case_status', packed['status'])} "
        f"verification={packed.get('verification', {}).get('status')} "
        f"uncertainties={len(packed.get('uncertainty', []))} artifacts={len(packed.get('artifacts', []))}"
    )
    return compute_exit_code(packed, strict=args.strict, allow_partial=args.allow_partial)


if __name__ == "__main__":
    raise SystemExit(main())
