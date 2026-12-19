#!/usr/bin/env python3
"""Structural-only checks for this package; never judges scientific concepts.

Synthetic records used by --self-test exist only in memory and are unrelated to
porous-material terminology. No case data are generated or modified.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
CASES = ("C01", "C02", "C03")
OUTPUT_FILES = (
    "terms.json", "pending.json", "sources.json", "evidence.json",
    "changes.json", "run-log.json", "summary.md",
)
ALLOWED_EXTENSIONS = {
    ".md", ".txt", ".json", ".yaml", ".yml", ".toml", ".csv",
    ".tex", ".py", ".sh", ".js", ".html", ".css", ".svg",
}
MAX_FILES = 50
MAX_FILE_BYTES = 500 * 1024
MAX_TOTAL_BYTES = 2 * 1024 * 1024
OFFICIAL_DATASET_REL = Path("official_materials/dataset-v1")
OFFICIAL_PUBLIC_MANIFEST_SHA256 = "d02a85d02c3bd5cecb028abb3bca26e9f29e6ad2089574af3d3ea6f4b46c32ac"
CASE_MODES = {"C01": "audit", "C02": "build", "C03": "maintain"}
EXPECTED_MISSING_CASE_ASSETS = {
    "C01": ["materials/existing-library.json", "materials/existing-evidence.json", "materials/sources.json", "materials/provenance.json", "materials/source-cards/"],
    "C02": ["materials/brief.json", "materials/sources.json", "materials/source-cards/"],
    "C03": ["materials/existing-library.json", "materials/existing-evidence.json", "materials/sources.json", "materials/change-requests.json", "materials/source-cards/"],
}


class CheckError(Exception):
    pass


def require(condition: bool, message: str) -> None:
    if not condition:
        raise CheckError(message)


def read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise CheckError(f"invalid UTF-8 JSON {path.relative_to(ROOT)}: {exc}") from exc


def validate_term_record(term: Any, source_ids: set[str], evidence_ids: set[str]) -> None:
    require(isinstance(term, dict), "formal term must be an object")
    required = (
        "term_id", "zh", "en", "subfield", "definition", "boundary",
        "aliases", "source_refs", "evidence_refs", "inclusion_status",
        "review_status",
    )
    for field in required:
        require(field in term, f"formal term missing field: {field}")
    for field in ("term_id", "zh", "en", "subfield", "definition", "boundary", "inclusion_status", "review_status"):
        require(isinstance(term[field], str) and bool(term[field].strip()), f"formal term {field} must be non-empty text")
    require(isinstance(term["aliases"], list), "formal term aliases must be an array")
    require(isinstance(term["source_refs"], list) and bool(term["source_refs"]), "formal term needs source_refs")
    require(isinstance(term["evidence_refs"], list) and bool(term["evidence_refs"]), "formal term needs evidence_refs")
    require(set(term["source_refs"]).issubset(source_ids), f"unresolved source_refs in {term['term_id']}")
    require(set(term["evidence_refs"]).issubset(evidence_ids), f"unresolved evidence_refs in {term['term_id']}")


def validate_official_materials() -> dict[str, Any]:
    dataset_dir = ROOT / OFFICIAL_DATASET_REL
    manifest_path = dataset_dir / "public-manifest.json"
    require(manifest_path.is_file(), "official public-manifest.json missing")
    require(sha256(manifest_path) == OFFICIAL_PUBLIC_MANIFEST_SHA256, "official public manifest SHA-256 differs from pinned challenge metadata")
    manifest = read_json(manifest_path)
    require(manifest.get("schema_version") == "playground-wenyon-public-manifest/v1", "official public manifest schema mismatch")
    resources = manifest.get("resources")
    require(isinstance(resources, list), "official public manifest resources must be an array")
    listed = {}
    for item in resources:
        rel = item.get("staged_path")
        require(isinstance(rel, str) and rel not in listed, "official public manifest has missing/duplicate staged_path")
        path = dataset_dir / rel
        require(path.is_file(), f"official manifest resource missing: {rel}")
        require(path.stat().st_size == item.get("size"), f"official manifest size mismatch: {rel}")
        require(sha256(path) == item.get("sha256"), f"official manifest SHA-256 mismatch: {rel}")
        listed[rel] = item
    require(len(listed) == 6, f"expected 6 pinned public resources, found {len(listed)}")
    for case_id in CASES:
        expected = f"resources/cases/{case_id}/input.json"
        require(expected in listed, f"official case input absent from dataset manifest: {case_id}")
        official_case = dataset_dir / expected
        local_case = ROOT / "cases" / case_id / "input.json"
        require(official_case.read_bytes() == local_case.read_bytes(), f"{case_id}: package input is not byte-identical to downloaded official input")
        case_input = read_json(local_case)
        require(case_input.get("schema_version") == "writing25-input@1.0", f"{case_id}: official case input schema mismatch")
        require(case_input.get("case_id") == case_id, f"{case_id}: official case_id mismatch")
        require(case_input.get("mode") == CASE_MODES[case_id], f"{case_id}: official case mode mismatch")
        require(case_input.get("network_policy") == "offline_materials_only", f"{case_id}: offline policy mismatch")
        status = read_json(ROOT / "cases" / case_id / "material-status.json")
        require(status.get("case_id") == case_id, f"{case_id}: material status case_id mismatch")
        require(status.get("official_case_input", {}).get("sha256") == sha256(local_case), f"{case_id}: official input provenance hash mismatch")
        require(status.get("official_case_input", {}).get("verified") is True, f"{case_id}: official input copy not verified")
        missing = [entry.get("path") for entry in status.get("missing_case_materials", [])]
        require(missing == EXPECTED_MISSING_CASE_ASSETS[case_id], f"{case_id}: expected missing-material list differs")
        for rel in missing:
            require(not (official_case.parent / rel).exists(), f"{case_id}: material marked missing but exists: {rel}")
        require(status.get("case_execution_status") == "blocked_missing_referenced_materials", f"{case_id}: case should remain blocked")
        require(status.get("case_run_attempted") is False, f"{case_id}: no case run should be claimed")
    return {"resource_count": len(listed), "manifest_sha256": sha256(manifest_path), "resources": listed}


def validate_case(case_id: str) -> int:
    case_dir = ROOT / "cases" / case_id
    inp = read_json(case_dir / "input.json")
    require(inp.get("case_id") == case_id, f"{case_id}: input case_id mismatch")
    require(inp.get("mode") == CASE_MODES[case_id], f"{case_id}: input mode mismatch")
    require(inp.get("network_policy") == "offline_materials_only", f"{case_id}: offline material policy mismatch")

    output_dir = case_dir / "output"
    for filename in OUTPUT_FILES:
        require((output_dir / filename).is_file(), f"{case_id}: required output is missing: {filename}")
    terms_doc = read_json(output_dir / "terms.json")
    pending_doc = read_json(output_dir / "pending.json")
    sources_doc = read_json(output_dir / "sources.json")
    evidence_doc = read_json(output_dir / "evidence.json")
    changes_doc = read_json(output_dir / "changes.json")
    run_doc = read_json(output_dir / "run-log.json")
    summary = (output_dir / "summary.md").read_text(encoding="utf-8")

    for doc in (terms_doc, pending_doc, sources_doc, evidence_doc, changes_doc, run_doc):
        require(doc.get("case_id") == case_id, f"{case_id}: output case_id mismatch")
    require(terms_doc.get("case_status") == "blocked_missing_materials", f"{case_id}: terms status is not blocked")
    require("library_version" in terms_doc, f"{case_id}: terms.json must include the required library_version field")
    terms = terms_doc.get("terms")
    require(terms == [], f"{case_id}: missing source materials must not yield fabricated formal terms")
    require(pending_doc.get("case_status") == "blocked_missing_materials", f"{case_id}: pending status is not blocked")
    require(pending_doc.get("terms") == [], f"{case_id}: no candidate terms may be fabricated")
    source_rows = sources_doc.get("sources")
    evidence_rows = evidence_doc.get("evidence")
    require(isinstance(source_rows, list) and source_rows == [], f"{case_id}: missing materials must not yield fabricated source records")
    require(isinstance(evidence_rows, list) and evidence_rows == [], f"{case_id}: missing materials must not yield fabricated evidence")
    require(changes_doc.get("changes") == [], f"{case_id}: no case changes may be fabricated")
    require(run_doc.get("case_execution_status") == "not_run_blocked_missing_materials", f"{case_id}: run-log must not simulate a case run")
    require(run_doc.get("case_run_attempted") is False, f"{case_id}: case_run_attempted must be false")
    require(run_doc.get("case_outputs_are_templates") is True, f"{case_id}: run-log must disclose templates")
    require(run_doc.get("official_case_input_read_and_hash_verified") is True, f"{case_id}: downloaded official case input provenance is missing")
    require("blocked" in summary.lower() and "not" in summary.lower(), f"{case_id}: summary must disclose blocked/non-result status")
    return len(terms) + len(pending_doc["terms"]) + len(source_rows) + len(evidence_rows)


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def package_files() -> list[Path]:
    files: list[Path] = []
    for path in ROOT.rglob("*"):
        require(not path.is_symlink(), f"symlink not allowed: {path.relative_to(ROOT)}")
        if path.is_file():
            files.append(path)
    return sorted(files, key=lambda p: p.relative_to(ROOT).as_posix())


def make_manifest(files: list[Path]) -> dict[str, Any]:
    entries = []
    for path in files:
        rel = path.relative_to(ROOT).as_posix()
        if rel == "manifest.json":
            continue
        entries.append({
            "path": rel,
            "file_version": "package-v1",
            "bytes": path.stat().st_size,
            "sha256": sha256(path),
        })
    data = {
        "schema_version": "1.0",
        "manifest_scope": "All package files except this self-referential manifest; official pinned public resources are preserved under official_materials/, while unavailable referenced case materials are inventoried in cases/C0X/material-status.json.",
        "manifest_file": "manifest.json",
        "manifest_self_hash": "excluded_by_design",
        "files": entries,
        "official_dataset": {
            "dataset_id": "paper2arm-task-challenge-4ca18f1d-03d28a89",
            "version": "1",
            "public_manifest_sha256": OFFICIAL_PUBLIC_MANIFEST_SHA256,
            "download_status": "public_manifest_resources_verified_but_referenced_case_materials_missing"
        },
        "missing_case_bundles": {
            case_id: [item["path"] for item in read_json(ROOT / "cases" / case_id / "material-status.json")["missing_case_materials"]]
            for case_id in CASES
        },
    }
    return data


def check_manifest(files: list[Path]) -> None:
    manifest_path = ROOT / "manifest.json"
    require(manifest_path.is_file(), "manifest.json missing; run --refresh-manifest")
    manifest = read_json(manifest_path)
    require(manifest.get("schema_version") == "1.0", "manifest schema_version mismatch")
    rows = manifest.get("files")
    require(isinstance(rows, list), "manifest files must be an array")
    actual = {p.relative_to(ROOT).as_posix(): p for p in files if p != manifest_path}
    listed = {row.get("path"): row for row in rows if isinstance(row, dict)}
    require(set(actual) == set(listed), "manifest file list differs from package contents")
    for rel, path in actual.items():
        row = listed[rel]
        require(row.get("bytes") == path.stat().st_size, f"manifest byte count mismatch: {rel}")
        require(row.get("sha256") == sha256(path), f"manifest SHA-256 mismatch: {rel}")
        require(isinstance(row.get("file_version"), str) and row["file_version"], f"manifest version missing: {rel}")


def check_package() -> list[str]:
    files = package_files()
    official = validate_official_materials()
    require(len(files) <= MAX_FILES, f"file count exceeds {MAX_FILES}: {len(files)}")
    total = 0
    for path in files:
        rel = path.relative_to(ROOT).as_posix()
        require(path.suffix.lower() in ALLOWED_EXTENSIONS, f"disallowed extension: {rel}")
        size = path.stat().st_size
        require(size <= MAX_FILE_BYTES, f"file exceeds 500 KB: {rel}")
        total += size
        try:
            path.read_text(encoding="utf-8")
        except (UnicodeError, OSError) as exc:
            raise CheckError(f"not readable UTF-8 text: {rel}: {exc}") from exc
        if path.suffix.lower() == ".json":
            read_json(path)
    require(total <= MAX_TOTAL_BYTES, f"package exceeds 2 MB: {total} bytes")
    require((ROOT / "SKILL.md").is_file(), "SKILL.md missing")
    require((ROOT / "SUBMISSION.md").is_file(), "SUBMISSION.md missing")
    require((ROOT / "PACKAGE_STATUS.txt").is_file(), "PACKAGE_STATUS.txt missing")
    for case_id in CASES:
        validate_case(case_id)
    check_manifest(files)
    return [f"UTF-8/text/size/file-count checks: pass ({len(files)} files, {total} bytes)", f"official pinned public dataset manifest/resources verified ({official['resource_count']} resources; referenced case materials still missing)", "C01/C02/C03 blocked-output contracts: pass", "package SHA-256 and file-version links: pass", "academic concept review: not assessed by this checker"]


def self_test() -> list[str]:
    # This in-memory, non-domain record is a synthetic structure test only.
    synthetic = {
        "term_id": "SYNTHETIC-TERM-1", "zh": "synthetic CN", "en": "synthetic EN",
        "subfield": "synthetic test scope", "definition": "synthetic definition",
        "boundary": "synthetic boundary", "aliases": [], "source_refs": ["SYNTHETIC-SOURCE-1"],
        "evidence_refs": ["SYNTHETIC-EVIDENCE-1"], "inclusion_status": "collected",
        "review_status": "not_reviewed",
    }
    validate_term_record(synthetic, {"SYNTHETIC-SOURCE-1"}, {"SYNTHETIC-EVIDENCE-1"})
    failed_as_expected = False
    try:
        validate_term_record(synthetic, set(), {"SYNTHETIC-EVIDENCE-1"})
    except CheckError:
        failed_as_expected = True
    require(failed_as_expected, "self-test did not reject an unresolved source reference")
    return ["in-memory synthetic complete record: pass", "in-memory unresolved source reference rejection: pass", "synthetic values are not written to package data"]


def main() -> int:
    parser = argparse.ArgumentParser(description="Structural-only terminology package checker")
    parser.add_argument("--self-test", action="store_true", help="run in-memory synthetic validator tests")
    parser.add_argument("--check", action="store_true", help="check package structure and manifest")
    parser.add_argument("--refresh-manifest", action="store_true", help="write SHA-256 manifest for current package files")
    args = parser.parse_args()
    if not (args.self_test or args.check or args.refresh_manifest):
        parser.error("choose --self-test, --check, or --refresh-manifest")
    try:
        if args.self_test:
            for line in self_test():
                print(f"PASS: {line}")
        if args.refresh_manifest:
            files = package_files()
            data = make_manifest(files)
            (ROOT / "manifest.json").write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
            print(f"WROTE: manifest.json ({len(data['files'])} files hashed)")
        if args.check:
            for line in check_package():
                print(f"PASS: {line}")
    except CheckError as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
