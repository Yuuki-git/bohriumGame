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
    preserve_output_contract,
    read_json,
    sha256_file,
    utc_now_iso,
    write_json_atomic,
)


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
    for sub in ("triage", "layout", "tables", "structure", "ocr", "crops", "audit"):
        (work_dir / sub).mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)

    case_data: Dict[str, Any] = {}
    case_load_error: Optional[str] = None
    if case_path and case_path.is_file():
        try:
            loaded = read_json(case_path)
            if isinstance(loaded, dict):
                case_data = loaded
            else:
                case_load_error = "case.json root is not a JSON object"
        except Exception as exc:
            case_load_error = f"Failed to parse case.json: {exc}"

    task_text = ""
    if task_path and task_path.is_file():
        try:
            task_text = task_path.read_text(encoding="utf-8", errors="replace")
        except Exception:
            task_text = ""

    backends = detect_backends(resources_yaml)
    pdf_files = discover_input_pdfs(pdf_path, case_path, case_data)

    # Also list any non-PDF input files in the case directory for completeness
    other_inputs: List[Dict[str, Any]] = []
    if case_path and case_path.parent.is_dir():
        for fp in sorted(case_path.parent.iterdir()):
            if fp.is_file() and fp.resolve() not in {p.resolve() for p in pdf_files}:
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

    manifest: Dict[str, Any] = {
        "schema_version": "1.0.0",
        "created_at": ts,
        "skill_root": str(SKILL_ROOT),
        "case_id": case_data.get("case_id", pdf_files[0].stem if pdf_files else "unknown_case"),
        "case_path": str(case_path.resolve()) if case_path and case_path.exists() else None,
        "case_load_error": case_load_error,
        "task_path": str(task_path.resolve()) if task_path and task_path.exists() else None,
        "task_preview": task_text[:1200],
        "task_char_count": len(task_text),
        "has_output_contract": "output_contract" in case_data,
        "pdf_files": pdf_records,
        "primary_pdf": str(pdf_files[0]) if pdf_files else None,
        "other_inputs": other_inputs,
        "backends": backends,
        "work_dir": str(work_dir.resolve()),
        "output_dir": str(output_dir.resolve()),
    }
    write_json_atomic(work_dir / "bootstrap_manifest.json", manifest)

    # Initialize early honest partial result.json in output_dir
    uncertainty: List[Dict[str, Any]] = []
    if not pdf_files:
        uncertainty.append({
            "category": "not_present",
            "page": None,
            "bbox": None,
            "detail": "No PDF input file was discovered during bootstrap.",
            "artifact_path": None,
        })
    if case_load_error:
        uncertainty.append({
            "category": "encrypted_or_blocked",
            "page": None,
            "bbox": None,
            "detail": case_load_error,
            "artifact_path": str(case_path) if case_path else None,
        })
    if not backends["ocr_available"]:
        uncertainty.append({
            "category": "backend_fallback",
            "page": None,
            "bbox": None,
            "detail": "OCR binary (tesseract/pytesseract) not detected; scanned/image-only regions will be rendered to PNG crops and flagged honestly.",
            "artifact_path": None,
        })

    initial_payload: Dict[str, Any] = {
        "case_id": manifest["case_id"],
        "status": "partial" if pdf_files else "blocked",
        "status_reason": (
            "Bootstrap completed; parsing pipeline initialized (early partial checkpoint)."
            if pdf_files
            else "No PDF input file found."
        ),
        "generated_at": ts,
        "sources": [
            {
                "type": "pdf_input",
                "name": rec["name"],
                "path": rec["path"],
                "sha256": rec["sha256"],
                "size_bytes": rec["size_bytes"],
                "extraction_backend": backends["recommended_backend"],
            }
            for rec in pdf_records
        ],
        "uncertainty": uncertainty,
        "change_records": [
            {
                "timestamp": ts,
                "stage": "case_bootstrap",
                "action": "Initialized work/output directories, probed backends, and wrote early partial result checkpoint.",
                "details": {
                    "recommended_backend": backends["recommended_backend"],
                    "extraction_order": backends["extraction_order"],
                    "ocr_available": backends["ocr_available"],
                    "pdf_count": len(pdf_records),
                },
            }
        ],
        "artifacts": [],
    }
    packed = preserve_output_contract(case_data, initial_payload)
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
