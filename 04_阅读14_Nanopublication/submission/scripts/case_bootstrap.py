#!/usr/bin/env python3
"""Stage 1A: Bootstrap a Harbor case, discover input documents, and save an early checkpoint."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Set

sys.dont_write_bytecode = True

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from common import (  # noqa: E402
    GENERATOR_NAME,
    GENERATOR_VERSION,
    NOT_REPORTED,
    SCHEMA_VERSION,
    ensure_dir,
    preserve_output_contract,
    probe_environment,
    read_json,
    read_text,
    sha256_file,
    utc_now_iso,
    write_json_atomic,
)

SUPPORTED_SOURCE_EXTS = {
    ".pdf",
    ".md",
    ".markdown",
    ".txt",
    ".xml",
    ".nxml",
    ".jats",
    ".html",
    ".htm",
    ".docx",
    ".json",
    ".csv",
    ".tsv",
}

METADATA_ONLY_FILENAMES = {
    "case.json",
    "task.md",
    "prompt.md",
    "instructions.md",
}


def _collect_declared_paths(case_data: Dict[str, Any], input_dir: Path) -> List[Dict[str, Any]]:
    """Collect any file paths explicitly referenced in case.json."""
    declared: List[Dict[str, Any]] = []
    candidate_keys = ("files", "documents", "sources", "materials", "inputs", "papers", "attachments")
    for key in candidate_keys:
        val = case_data.get(key)
        if not val:
            continue
        if isinstance(val, str):
            declared.append({"raw_ref": val, "hint": {}})
        elif isinstance(val, list):
            for item in val:
                if isinstance(item, str):
                    declared.append({"raw_ref": item, "hint": {}})
                elif isinstance(item, dict):
                    ref = item.get("path") or item.get("file") or item.get("filename") or item.get("uri")
                    if isinstance(ref, str):
                        declared.append({"raw_ref": ref, "hint": item})
    return declared


def _resolve_input_ref(raw_ref: str, input_dir: Path) -> Optional[Path]:
    p = Path(raw_ref)
    if p.is_absolute() and p.exists():
        return p.resolve()
    candidate = (input_dir / raw_ref).resolve()
    if candidate.exists():
        return candidate
    # Try basename search under input_dir
    matches = list(input_dir.rglob(p.name))
    if matches:
        return matches[0].resolve()
    return None


def _extract_case_bib_hint(hint: Dict[str, Any]) -> Dict[str, Any]:
    """Capture verified bibliographic metadata explicitly provided in case.json without guessing."""
    bib: Dict[str, Any] = {}
    if not isinstance(hint, dict):
        return bib
    if isinstance(hint.get("title"), str) and hint["title"].strip():
        bib["title"] = hint["title"].strip()
    if isinstance(hint.get("authors"), list) and hint["authors"]:
        bib["authors"] = [str(a).strip() for a in hint["authors"] if str(a).strip()]
    elif isinstance(hint.get("authors"), str) and hint["authors"].strip():
        bib["authors"] = [a.strip() for a in hint["authors"].split(";") if a.strip()]
    year_val = hint.get("year")
    if isinstance(year_val, int) and 1600 <= year_val <= 2100:
        bib["year"] = year_val
    elif isinstance(year_val, str) and year_val.strip().isdigit():
        y = int(year_val.strip())
        if 1600 <= y <= 2100:
            bib["year"] = y
    for id_key in ("identifier", "doi", "arxiv_id", "pmid"):
        val = hint.get(id_key)
        if isinstance(val, str) and val.strip():
            bib["identifier"] = val.strip()
            break
    for opt_key in ("venue", "journal", "version", "license"):
        val = hint.get(opt_key)
        if isinstance(val, str) and val.strip():
            target_key = "venue" if opt_key == "journal" else opt_key
            bib[target_key] = val.strip()
    return bib


def bootstrap_case(input_dir: Path, work_dir: Path, output_dir: Path) -> Dict[str, Any]:
    """Discover inputs, create manifest.json, and emit an early partial result.json checkpoint."""
    ensure_dir(work_dir)
    ensure_dir(output_dir)

    case_path = input_dir / "case.json"
    task_path = input_dir / "task.md"
    case_data: Dict[str, Any] = {}
    bootstrap_warnings: List[Dict[str, Any]] = []

    if case_path.exists():
        try:
            case_data = read_json(case_path)
        except Exception as exc:
            bootstrap_warnings.append(
                {
                    "scope": "case_bootstrap",
                    "category": "malformed_case_json",
                    "description": f"Failed to parse {case_path.name}: {exc}",
                    "handling": "Proceeded with directory scan and default case metadata.",
                    "source_locator": case_path.name,
                }
            )
    else:
        bootstrap_warnings.append(
            {
                "scope": "case_bootstrap",
                "category": "missing_case_json",
                "description": f"No case.json found in {input_dir}.",
                "handling": "Synthesized minimal manifest from discovered files.",
                "source_locator": str(input_dir),
            }
        )

    task_text = ""
    if task_path.exists():
        task_text = read_text(task_path)
    else:
        # Check for alternative task prompt file
        for alt_name in ("prompt.md", "instructions.md"):
            alt_path = input_dir / alt_name
            if alt_path.exists():
                task_path = alt_path
                task_text = read_text(alt_path)
                break

    case_id = str(case_data.get("case_id") or input_dir.name or "case_01")

    discovered: List[Dict[str, Any]] = []
    seen_paths: Set[Path] = set()
    missing_declared: List[str] = []

    # 1. Inspect declared files first (preserving author/case order & metadata hints)
    for decl in _collect_declared_paths(case_data, input_dir):
        resolved = _resolve_input_ref(decl["raw_ref"], input_dir)
        if resolved is None or not resolved.is_file():
            missing_declared.append(decl["raw_ref"])
            bootstrap_warnings.append(
                {
                    "scope": decl["raw_ref"],
                    "category": "missing_source_file",
                    "description": f"Declared source file '{decl['raw_ref']}' was not found under {input_dir}.",
                    "handling": "Logged as missing; remaining readable sources will still be processed.",
                    "source_locator": decl["raw_ref"],
                }
            )
            continue
        if resolved in seen_paths:
            continue
        seen_paths.add(resolved)
        discovered.append({"path": resolved, "hint": decl["hint"], "declared": True})

    # 2. Discover any undeclared readable source files in input_dir
    if input_dir.exists():
        for file_path in sorted(input_dir.rglob("*")):
            if not file_path.is_file():
                continue
            if any(part.startswith(".") for part in file_path.relative_to(input_dir).parts):
                continue
            if file_path.name.lower() in METADATA_ONLY_FILENAMES and file_path.parent == input_dir:
                continue
            resolved = file_path.resolve()
            if resolved in seen_paths:
                continue
            if file_path.suffix.lower() in SUPPORTED_SOURCE_EXTS:
                seen_paths.add(resolved)
                discovered.append({"path": resolved, "hint": {}, "declared": False})

    # Build source inventory
    documents: List[Dict[str, Any]] = []
    for idx, item in enumerate(discovered, start=1):
        fpath: Path = item["path"]
        doc_id = f"doc{idx:02d}"
        try:
            rel_path = fpath.relative_to(input_dir.resolve()).as_posix()
        except Exception:
            rel_path = fpath.name
        size_bytes = fpath.stat().st_size
        file_hash = sha256_file(fpath) if size_bytes > 0 else ""
        readable = size_bytes > 0
        if not readable:
            bootstrap_warnings.append(
                {
                    "scope": doc_id,
                    "category": "empty_source_file",
                    "description": f"Source file '{rel_path}' is 0 bytes.",
                    "handling": "Marked unreadable; excluded from claim extraction.",
                    "source_locator": rel_path,
                }
            )
        documents.append(
            {
                "doc_id": doc_id,
                "filename": fpath.name,
                "rel_path": rel_path,
                "abs_path": str(fpath),
                "ext": fpath.suffix.lower(),
                "size_bytes": size_bytes,
                "sha256": file_hash,
                "readable": readable,
                "declared_in_case": item["declared"],
                "case_bib_hint": _extract_case_bib_hint(item["hint"]),
            }
        )

    env_info = probe_environment()
    manifest = {
        "schema_version": SCHEMA_VERSION,
        "bootstrapped_at": utc_now_iso(),
        "generator": f"{GENERATOR_NAME}/{GENERATOR_VERSION}",
        "case_id": case_id,
        "input_dir": str(input_dir.resolve()) if input_dir.exists() else str(input_dir),
        "work_dir": str(work_dir.resolve()),
        "output_dir": str(output_dir.resolve()),
        "case_json_present": case_path.exists(),
        "task_md_present": bool(task_text),
        "task_excerpt": task_text[:2000],
        "case_data": case_data,
        "documents": documents,
        "missing_declared_files": missing_declared,
        "environment": env_info,
        "bootstrap_warnings": bootstrap_warnings,
    }
    write_json_atomic(work_dir / "manifest.json", manifest)

    # Save early honest partial result.json checkpoint preserving all output_contract keys
    early_status = "partial" if documents else "unverifiable"
    early_reason = (
        f"Bootstrap discovered {len(documents)} source file(s); extraction and Nanopublication audit pending."
        if documents
        else "No readable source documents discovered in input directory."
    )
    early_payload = {
        "case_id": case_id,
        "status": early_status,
        "status_reason": early_reason,
        "summary": early_reason,
        "nanopublications": [],
        "sources": [
            {
                "doc_id": d["doc_id"],
                "source_locator": d["rel_path"],
                "size_bytes": d["size_bytes"],
                "source_sha256": d["sha256"],
                "extraction_status": "pending",
                "title": d["case_bib_hint"].get("title", NOT_REPORTED),
                "authors": d["case_bib_hint"].get("authors", NOT_REPORTED),
                "year": d["case_bib_hint"].get("year", NOT_REPORTED),
                "identifier": d["case_bib_hint"].get("identifier", NOT_REPORTED),
            }
            for d in documents
        ],
        "uncertainty": bootstrap_warnings,
        "change_records": [
            {
                "timestamp": utc_now_iso(),
                "action": "bootstrap_checkpoint",
                "target": "result.json",
                "reason": "Early partial checkpoint saved immediately after case discovery.",
                "details": f"Discovered {len(documents)} source document(s).",
            }
        ],
        "artifacts": {},
    }
    contract_result = preserve_output_contract(case_data, early_payload)
    write_json_atomic(output_dir / "result.json", contract_result)
    return manifest


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Bootstrap Harbor case and save early partial checkpoint.")
    parser.add_argument("--input-dir", type=Path, default=Path("/input"), help="Case input directory.")
    parser.add_argument("--work-dir", type=Path, default=Path("/app/work"), help="Working directory.")
    parser.add_argument("--output-dir", type=Path, default=Path("/app/output"), help="Final output directory.")
    args = parser.parse_args(argv)

    manifest = bootstrap_case(args.input_dir, args.work_dir, args.output_dir)
    print(
        f"[bootstrap] case_id={manifest['case_id']} documents={len(manifest['documents'])} "
        f"warnings={len(manifest['bootstrap_warnings'])}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
