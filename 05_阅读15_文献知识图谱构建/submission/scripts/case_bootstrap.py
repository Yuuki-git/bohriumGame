#!/usr/bin/env python3
"""Stage 1: Bootstrap case context, detect multi-paper input bundle, isolate primary metadata,
and save an early honest partial result.json preserving all output_contract fields.
"""

import sys

sys.dont_write_bytecode = True

import argparse
from pathlib import Path
from typing import Any, Dict, List, Optional

from common import (
    DEFAULT_INPUT_DIR,
    DEFAULT_OUTPUT_DIR,
    DEFAULT_WORK_DIR,
    discover_requested_output_filenames,
    extract_output_contract_skeleton,
    preserve_output_contract,
    probe_environment,
    read_json,
    read_text_utf8,
    sha256_file,
    utc_now_iso,
    write_json,
)


def _discover_input_files(input_dir: Path) -> Dict[str, Any]:
    """Scan input directory (up to depth 3) and classify known Harbor bundle files."""
    discovered: Dict[str, Any] = {
        "case_json": None,
        "task_md": None,
        "corpus_manifest": None,
        "material_json": None,
        "primary_material": None,
        "secondary_material": None,
        "publisher_xml_files": [],
        "pdf_files": [],
        "other_material_files": [],
        "all_files": [],
    }
    if not input_dir.exists():
        return discovered

    candidates: List[Path] = []
    for p in sorted(input_dir.rglob("*")):
        if not p.is_file():
            continue
        rel_parts = p.relative_to(input_dir).parts
        if len(rel_parts) > 4:
            continue
        if any(part.startswith(".") or part == "__pycache__" for part in rel_parts):
            continue
        candidates.append(p)

    for p in candidates:
        name_l = p.name.lower()
        rel_str = str(p.relative_to(input_dir)).replace("\\", "/")
        info = {
            "path": str(p.resolve()),
            "relative_path": rel_str,
            "name": p.name,
            "size_bytes": p.stat().st_size,
            "sha256": sha256_file(p),
        }
        discovered["all_files"].append(info)

        if name_l == "case.json" and discovered["case_json"] is None:
            discovered["case_json"] = info
        elif name_l == "task.md" and discovered["task_md"] is None:
            discovered["task_md"] = info
        elif name_l in ("corpus-manifest.json", "corpus_manifest.json") and discovered["corpus_manifest"] is None:
            discovered["corpus_manifest"] = info
        elif name_l == "material.json" and discovered["material_json"] is None:
            discovered["material_json"] = info
        elif name_l in ("primary-material.json", "primary_material.json") and discovered["primary_material"] is None:
            discovered["primary_material"] = info
        elif name_l in ("secondary-material.json", "secondary_material.json") and discovered["secondary_material"] is None:
            discovered["secondary_material"] = info
        elif name_l.endswith(".xml"):
            discovered["publisher_xml_files"].append(info)
        elif name_l.endswith(".pdf"):
            discovered["pdf_files"].append(info)
        elif name_l.endswith((".json", ".md", ".txt", ".csv", ".tsv")):
            discovered["other_material_files"].append(info)

    return discovered


def _extract_primary_root_metadata(case_data: Dict[str, Any]) -> Dict[str, Any]:
    """Isolate root DOI/title/authors from case.json — strictly belonging ONLY to the primary paper."""
    if not isinstance(case_data, dict):
        return {}
    nested = {}
    for k in ("primary_paper", "primary_metadata", "paper", "article", "metadata"):
        if isinstance(case_data.get(k), dict):
            nested = case_data[k]
            break
    doi = case_data.get("doi") or case_data.get("DOI") or nested.get("doi") or nested.get("DOI")
    title = case_data.get("title") or case_data.get("paper_title") or nested.get("title") or nested.get("article_title")
    authors = case_data.get("authors") or nested.get("authors")
    year = case_data.get("year") or nested.get("year") or nested.get("publication_year")
    journal = case_data.get("journal") or case_data.get("venue") or nested.get("journal") or nested.get("venue")
    license_str = case_data.get("license") or nested.get("license")
    return {
        "doi": doi,
        "title": title,
        "authors": authors,
        "year": year,
        "journal": journal,
        "license": license_str,
        "scope_rule": "ROOT_PRIMARY_PAPER_ONLY_NEVER_COPY_TO_SECONDARY",
    }


def run_bootstrap(
    input_dir: Path,
    work_dir: Path,
    output_dir: Path,
    skip_partial_result: bool = False,
) -> Dict[str, Any]:
    work_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)

    env_info = probe_environment()
    discovered = _discover_input_files(input_dir)

    case_data: Dict[str, Any] = {}
    warnings: List[str] = []
    if discovered["case_json"]:
        try:
            case_data = read_json(Path(discovered["case_json"]["path"]))
        except Exception as exc:
            warnings.append(f"Failed to parse case.json: {exc}")
    else:
        warnings.append(f"case.json not found under {input_dir}")

    task_text = ""
    if discovered["task_md"]:
        try:
            task_text = read_text_utf8(Path(discovered["task_md"]["path"]))
        except Exception as exc:
            warnings.append(f"Failed to read task.md: {exc}")
    else:
        warnings.append(f"task.md not found under {input_dir}")

    is_revised_jats_bundle = bool(
        discovered["corpus_manifest"]
        or (discovered["primary_material"] and discovered["secondary_material"])
        or discovered["material_json"]
    )
    has_pdf_files = len(discovered["pdf_files"]) > 0
    no_pdf_pages = not has_pdf_files

    primary_root_meta = _extract_primary_root_metadata(case_data)
    case_id = case_data.get("case_id") if isinstance(case_data, dict) else None
    contract_keys = sorted(extract_output_contract_skeleton(case_data).keys())
    requested_filenames = discover_requested_output_filenames(case_data, task_text)

    bootstrap_manifest: Dict[str, Any] = {
        "schema_version": "2.0.0",
        "bootstrapped_at_utc": utc_now_iso(),
        "case_id": case_id,
        "input_dir": str(input_dir.resolve()),
        "work_dir": str(work_dir.resolve()),
        "output_dir": str(output_dir.resolve()),
        "bundle_mode": "revised_multi_paper_jats_bundle" if is_revised_jats_bundle else "generic_document_bundle",
        "no_pdf_pages": no_pdf_pages,
        "default_location_type": "jats_paragraph_id" if (is_revised_jats_bundle and no_pdf_pages) else ("pdf_page" if has_pdf_files else "plain_text_paragraph"),
        "primary_only_root_metadata": primary_root_meta,
        "discovered_files": discovered,
        "task_excerpt": task_text[:2500],
        "output_contract_present": isinstance(case_data, dict) and "output_contract" in case_data,
        "output_contract_keys": contract_keys,
        "requested_output_filenames": requested_filenames,
        "environment": env_info,
        "warnings": warnings,
        "strict_guardrails": [
            "Root DOI/title/authors in case.json belong ONLY to the primary paper; never copy onto secondary papers.",
            "When no_pdf_pages is true, never fabricate PDF page numbers (e.g., page 1 or '原PDF页'); anchor exclusively to JATS paragraph_id.",
            "Verify linearized inline formulas/subscripts/superscripts against secondary-publisher.xml when present.",
            "Do not infer absent image pixels, supplementary files, or raw clinical/experimental data.",
            "Multiple formats of the same paper do NOT count as cross-paper evidence; require >=2 distinct independent source_ids.",
            "Record both merge_decisions and non_merge_decisions; never collapse distinct physical samples, datasets, or experimental conditions.",
        ],
    }

    manifest_path = work_dir / "bootstrap_manifest.json"
    write_json(manifest_path, bootstrap_manifest)

    if not skip_partial_result:
        result_path = output_dir / "result.json"
        existing_res = None
        if result_path.exists():
            try:
                existing_res = read_json(result_path)
            except Exception:
                existing_res = None

        partial_updates = {
            "status": "partial",
            "status_reason": "Bootstrap completed; corpus ingestion, KG extraction, audit, queries, and final export pending.",
            "sources": [
                {
                    "file": f["relative_path"],
                    "sha256": f["sha256"],
                    "size_bytes": f["size_bytes"],
                }
                for f in discovered["all_files"]
            ],
            "uncertainty": [
                "Early bootstrap checkpoint only: entities, relations, cross-paper alignments, and graph queries have not yet been finalized.",
                "Input bundle has no PDF page numbers (no_pdf_pages=true); all forthcoming anchors will use JATS paragraph_id."
                if no_pdf_pages
                else "PDF files detected; page anchoring will use verified PDF page numbers.",
            ],
            "change_records": [
                {
                    "timestamp_utc": utc_now_iso(),
                    "stage": "bootstrap",
                    "action": "Initialized bootstrap_manifest.json and early partial result.json checkpoint preserving output_contract fields.",
                }
            ],
        }
        partial_result = preserve_output_contract(case_data, partial_updates, existing_result=existing_res)
        write_json(result_path, partial_result)

    return bootstrap_manifest


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Bootstrap Literature KG case inputs and early partial checkpoint.")
    parser.add_argument("--input-dir", type=Path, default=DEFAULT_INPUT_DIR)
    parser.add_argument("--work-dir", type=Path, default=DEFAULT_WORK_DIR)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--skip-partial-result", action="store_true")
    args = parser.parse_args(argv)

    manifest = run_bootstrap(
        input_dir=args.input_dir,
        work_dir=args.work_dir,
        output_dir=args.output_dir,
        skip_partial_result=args.skip_partial_result,
    )
    print(
        f"[bootstrap] case_id={manifest.get('case_id')} mode={manifest['bundle_mode']} "
        f"no_pdf_pages={manifest['no_pdf_pages']} files={len(manifest['discovered_files']['all_files'])}"
    )
    if manifest["warnings"]:
        for w in manifest["warnings"]:
            print(f"[bootstrap][WARN] {w}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
