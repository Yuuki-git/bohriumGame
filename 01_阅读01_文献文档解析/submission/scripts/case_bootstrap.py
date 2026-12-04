#!/usr/bin/env python3
"""Step 1: Case bootstrap and early honest partial deliverable initialization.

Discovers /input/case.json, task.md, PDF/material inputs, probes local & container
backends (plus environment/resources.yaml), initializes /app/work and /app/output,
and writes an early partial result.json that preserves case_id and output_contract.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

from _common import (
    SKILL_ROOT,
    detect_backends,
    discover_input_pdfs,
    discover_non_pdf_inputs,
    find_contract_placeholder_leaks,
    preserve_output_contract,
    safe_read_json,
    sha256_file,
    utc_now_iso,
    write_json_atomic,
)


def _clean_stale_work_subdirs(work_dir: Path) -> None:
    """Remove stale intermediate files when reusing work_dir for a different case_id."""
    for sub in ("triage", "layout", "tables", "structure", "ocr", "crops", "audit"):
        sub_dir = work_dir / sub
        if sub_dir.is_dir():
            for fp in sub_dir.iterdir():
                try:
                    if fp.is_file() or fp.is_symlink():
                        fp.unlink()
                except OSError:
                    pass


def resolve_input_file(explicit: Optional[str], default_candidates: List[Path]) -> Optional[Path]:
    if explicit:
        p = Path(explicit)
        return p if p.exists() else None
    for cand in default_candidates:
        if cand.exists():
            return cand
    return None


def run_bootstrap(
    case_path: Optional[Path],
    task_path: Optional[Path],
    pdf_path: Optional[Path],
    work_dir: Path,
    output_dir: Path,
    resources_yaml: Optional[Path] = None,
) -> Dict[str, Any]:
    ts = utc_now_iso()
    case_data: Dict[str, Any] = {}
    case_load_error: Optional[str] = None
    if case_path and case_path.is_file():
        loaded, err = safe_read_json(case_path)
        if err:
            case_load_error = err
        elif isinstance(loaded, dict):
            case_data = loaded
        else:
            case_load_error = "case.json root is not a JSON object"

    task_text = ""
    if task_path and task_path.is_file():
        try:
            task_text = task_path.read_text(encoding="utf-8", errors="replace")
        except Exception:
            task_text = ""

    backends = detect_backends(resources_yaml)
    pdf_files = discover_input_pdfs(pdf_path, case_path, case_data)
    non_pdf_files = discover_non_pdf_inputs(case_path, case_data, pdf_files)

    resolved_case_id = (
        case_data.get("case_id")
        or (pdf_files[0].stem if pdf_files else (non_pdf_files[0].stem if non_pdf_files else "unknown_case"))
    )

    # Guard against stale work_dir artifacts from a different case_id
    prev_manifest, _ = safe_read_json(work_dir / "bootstrap_manifest.json")
    if isinstance(prev_manifest, dict) and prev_manifest.get("case_id") not in (None, resolved_case_id):
        _clean_stale_work_subdirs(work_dir)

    for sub in ("triage", "layout", "tables", "structure", "ocr", "crops", "audit"):
        (work_dir / sub).mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)

    # Also list any non-PDF input files in the case directory for completeness
    other_inputs: List[Dict[str, Any]] = []
    if case_path and case_path.parent.is_dir():
        pdf_resolved_set = {p.resolve() for p in pdf_files if p.exists()}
        for fp in sorted(case_path.parent.iterdir()):
            if fp.is_file() and fp.resolve() not in pdf_resolved_set:
                other_inputs.append({
                    "name": fp.name,
                    "path": str(fp.resolve()),
                    "size_bytes": fp.stat().st_size,
                })

    pdf_records: List[Dict[str, Any]] = []
    for pf in pdf_files:
        rec: Dict[str, Any] = {
            "name": pf.name,
            "path": str(pf),
            "size_bytes": pf.stat().st_size if pf.exists() else 0,
            "sha256": sha256_file(pf) if pf.is_file() else None,
        }
        pdf_records.append(rec)

    non_pdf_records: List[Dict[str, Any]] = []
    for nf in non_pdf_files:
        non_pdf_records.append({
            "name": nf.name,
            "path": str(nf),
            "size_bytes": nf.stat().st_size if nf.exists() else 0,
            "sha256": sha256_file(nf) if nf.is_file() else None,
        })

    manifest: Dict[str, Any] = {
        "schema_version": "1.0.0",
        "created_at": ts,
        "skill_root": str(SKILL_ROOT),
        "case_id": resolved_case_id,
        "case_path": str(case_path.resolve()) if case_path and case_path.exists() else None,
        "case_load_error": case_load_error,
        "task_path": str(task_path.resolve()) if task_path and task_path.exists() else None,
        "task_preview": task_text[:1200],
        "task_char_count": len(task_text),
        "has_output_contract": "output_contract" in case_data,
        "pdf_files": pdf_records,
        "primary_pdf": str(pdf_files[0]) if pdf_files else None,
        "non_pdf_files": non_pdf_records,
        "primary_non_pdf": str(non_pdf_files[0]) if non_pdf_files else None,
        "other_inputs": other_inputs,
        "backends": backends,
        "work_dir": str(work_dir.resolve()),
        "output_dir": str(output_dir.resolve()),
    }
    write_json_atomic(work_dir / "bootstrap_manifest.json", manifest)

    # Initialize early honest partial/blocked result.json in output_dir (NEVER completed at bootstrap)
    uncertainty: List[Dict[str, Any]] = []
    missing_information: List[Dict[str, Any]] = []
    has_any_doc = bool(pdf_files or non_pdf_files)

    if case_load_error:
        uncertainty.append({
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
    if not has_any_doc:
        uncertainty.append({
            "category": "not_present",
            "page": None,
            "bbox": None,
            "detail": "No PDF or readable text document input was discovered during bootstrap.",
            "artifact_path": None,
        })
        missing_information.append({
            "field": "input_document",
            "reason_code": "not_present",
            "detail": "No PDF or non-PDF text document input was discovered during bootstrap.",
        })
    if len(pdf_files) > 1:
        uncertainty.append({
            "category": "low_confidence_structure",
            "page": None,
            "bbox": None,
            "detail": (
                f"Multiple PDF files discovered ({len(pdf_files)} files: "
                f"{', '.join(p.name for p in pdf_files)}); primary pipeline targets '{pdf_files[0].name}'."
            ),
            "artifact_path": str(pdf_files[0]),
        })
    if pdf_files and not backends["ocr_available"]:
        uncertainty.append({
            "category": "backend_fallback",
            "page": None,
            "bbox": None,
            "detail": "OCR binary (tesseract/pytesseract) not detected; scanned/image-only regions will be rendered to PNG crops and flagged honestly.",
            "artifact_path": None,
        })

    if case_load_error or not has_any_doc:
        parse_status = "failed"
        case_status = "blocked"
        status_reason = case_load_error or "No readable PDF or text input file found."
    else:
        parse_status = "partial"
        case_status = "partial"
        status_reason = "Bootstrap completed; parsing pipeline initialized (early non-completed checkpoint)."

    sources_list = [
        {
            "type": "pdf_input",
            "name": rec["name"],
            "path": rec["path"],
            "sha256": rec["sha256"],
            "size_bytes": rec["size_bytes"],
            "extraction_backend": backends["recommended_backend"],
        }
        for rec in pdf_records
    ]
    if not pdf_records:
        for rec in non_pdf_records:
            sources_list.append({
                "type": "non_pdf_input",
                "name": rec["name"],
                "path": rec["path"],
                "sha256": rec["sha256"],
                "size_bytes": rec["size_bytes"],
                "extraction_backend": "non_pdf_text",
            })

    bootstrap_verification: Dict[str, Any] = {
        "status": "fail",
        "passed": False,
        "verified": False,
        "verification_passed": False,
        "audit_passed": False,
        "output_contract_integrity": {"status": "fail", "detail": "Bootstrap checkpoint only; full verification pending."},
        "required_fields_populated": {"status": "fail", "detail": "Bootstrap checkpoint only; parsing not yet completed."},
        "anchor_validity": {"status": "fail", "detail": "Pending parsing."},
        "glyph_integrity": {"status": "fail", "detail": "Pending parsing."},
        "reading_order_integrity": {"status": "fail", "detail": "Pending parsing."},
        "table_extraction_integrity": {"status": "fail", "detail": "Pending parsing."},
        "ocr_fallback_honesty": {"status": "fail", "detail": "Pending parsing."},
    }

    empty_doc_structure: Dict[str, Any] = {
        "title": None,
        "authors": None,
        "abstract": None,
        "page_count": 0,
        "sections": [],
        "tables": [],
        "stitched_tables": [],
        "figures": [],
        "equations": [],
        "footnotes": [],
        "references_count": 0,
        "running_elements_count": 0,
    }

    initial_payload: Dict[str, Any] = {
        "case_id": manifest["case_id"],
        "parse_status": parse_status,
        "case_status": case_status,
        "status": case_status,
        "status_reason": status_reason,
        "generated_at": ts,
        "missing_information": missing_information,
        "verification": bootstrap_verification,
        "document_structure": empty_doc_structure,
        "sources": sources_list,
        "uncertainty": uncertainty,
        "change_records": [
            {
                "timestamp": ts,
                "stage": "case_bootstrap",
                "action": "Initialized work/output directories, probed backends, and wrote early non-completed result checkpoint.",
                "details": {
                    "recommended_backend": backends["recommended_backend"],
                    "extraction_order": backends["extraction_order"],
                    "ocr_available": backends["ocr_available"],
                    "pdf_count": len(pdf_records),
                    "non_pdf_count": len(non_pdf_records),
                },
            }
        ],
        "artifacts": [],
    }
    existing_res, _ = safe_read_json(output_dir / "result.json")
    packed = preserve_output_contract(
        case_data,
        initial_payload,
        existing_result=existing_res if isinstance(existing_res, dict) else None,
    )
    # Record any unfilled required contract fields in missing_information
    if case_data.get("output_contract") is not None:
        leaks = find_contract_placeholder_leaks(packed, case_data.get("output_contract"))
        existing_missing_fields = {m["field"] for m in packed["missing_information"]}
        for lk in leaks:
            if lk["field"] not in existing_missing_fields:
                packed["missing_information"].append({
                    "field": lk["field"],
                    "reason_code": "unfilled_bootstrap",
                    "detail": f"Required output_contract field '{lk['field']}' not yet populated at bootstrap stage.",
                })
    write_json_atomic(output_dir / "result.json", packed)
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description="Bootstrap literature document parsing workspace.")
    parser.add_argument("--case", default=None, help="Path to case.json (default: /input/case.json)")
    parser.add_argument("--task", default=None, help="Path to task.md (default: /input/task.md)")
    parser.add_argument("--pdf", default=None, help="Explicit path to target PDF file")
    parser.add_argument("--work-dir", default="/app/work", help="Working directory (default: /app/work)")
    parser.add_argument("--output-dir", default="/app/output", help="Output directory (default: /app/output)")
    parser.add_argument("--resources-yaml", default=None, help="Optional path to environment/resources.yaml")
    args = parser.parse_args()

    case_path = resolve_input_file(args.case, [Path("/input/case.json"), Path("case.json")])
    task_default = [Path("/input/task.md"), Path("task.md")]
    if case_path:
        task_default.insert(0, case_path.parent / "task.md")
    task_path = resolve_input_file(args.task, task_default)
    pdf_path = Path(args.pdf) if args.pdf else None
    resources_yaml = Path(args.resources_yaml) if args.resources_yaml else None

    manifest = run_bootstrap(
        case_path=case_path,
        task_path=task_path,
        pdf_path=pdf_path,
        work_dir=Path(args.work_dir),
        output_dir=Path(args.output_dir),
        resources_yaml=resources_yaml,
    )
    print(f"[bootstrap] case_id={manifest['case_id']} primary_pdf={manifest['primary_pdf']} backend={manifest['backends']['recommended_backend']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
