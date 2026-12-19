#!/usr/bin/env python3
"""Inventory /input without following symlinks; capture the exact case contract.

Writes a work manifest only. This helper never creates a platform result.json and
never extracts or interprets PDF content.
"""

import argparse
import hashlib
import json
import os
from pathlib import Path


def _sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _relative(path, root):
    return path.relative_to(root).as_posix()


def inventory_tree(root):
    """Return all seen entries and issues; symlinks are recorded, never followed."""
    entries = []
    issues = []
    complete = True
    if not root.exists() or not root.is_dir() or root.is_symlink():
        return entries, ["input root is missing, not a directory, or is a symlink"], False

    def onerror(exc):
        nonlocal complete
        complete = False
        issues.append("cannot enumerate directory: " + str(exc))

    for current, dirnames, filenames in os.walk(str(root), topdown=True, followlinks=False, onerror=onerror):
        current_path = Path(current)
        kept_dirs = []
        for name in sorted(dirnames):
            path = current_path / name
            if path.is_symlink():
                entries.append({"path": _relative(path, root), "kind": "symlink", "followed": False})
                issues.append("symlink directory not traversed: " + _relative(path, root))
                complete = False
            else:
                kept_dirs.append(name)
        dirnames[:] = kept_dirs

        for name in sorted(filenames):
            path = current_path / name
            rel = _relative(path, root)
            if path.is_symlink():
                entries.append({"path": rel, "kind": "symlink", "followed": False})
                issues.append("symlink file not read: " + rel)
                complete = False
                continue
            try:
                stat = path.stat()
                if not path.is_file():
                    entries.append({"path": rel, "kind": "non-regular", "size_bytes": stat.st_size})
                    issues.append("non-regular input not read: " + rel)
                    complete = False
                    continue
                entries.append({
                    "path": rel,
                    "kind": "file",
                    "size_bytes": stat.st_size,
                    "sha256": _sha256(path),
                    "readable": True,
                })
            except OSError as exc:
                entries.append({"path": rel, "kind": "file", "readable": False, "error": str(exc)})
                issues.append("cannot read input file: " + rel)
                complete = False

    entries.sort(key=lambda item: item["path"])
    return entries, issues, complete


def build_manifest(input_root, work_root):
    root = Path(input_root)
    work = Path(work_root)
    entries, issues, complete = inventory_tree(root)
    entry_by_path = {entry["path"]: entry for entry in entries}
    case_id = None
    contract = None
    case_id_present = False
    contract_present = False
    case_file = root / "case.json"
    if not case_file.is_file() or case_file.is_symlink():
        issues.append("case.json is missing, unreadable, or a symlink")
        complete = False
    else:
        try:
            case_data = json.loads(case_file.read_text(encoding="utf-8"))
            if isinstance(case_data, dict) and "case_id" in case_data:
                case_id = case_data["case_id"]
                case_id_present = True
                if not isinstance(case_id, str) or not case_id:
                    issues.append("case.json case_id is not a non-empty string")
                    complete = False
            else:
                issues.append("case.json has no case_id field")
                complete = False
            if isinstance(case_data, dict) and "output_contract" in case_data:
                contract = case_data["output_contract"]
                contract_present = contract is not None
                if not contract_present:
                    issues.append("case.json output_contract is null")
                    complete = False
            else:
                issues.append("case.json has no output_contract field")
                complete = False
        except (OSError, UnicodeError, json.JSONDecodeError) as exc:
            issues.append("cannot parse case.json: " + str(exc))
            complete = False

    task_entry = entry_by_path.get("task.md", {})
    task_present = task_entry.get("kind") == "file" and task_entry.get("readable") is True
    if not task_present:
        issues.append("task.md is missing, unreadable, or a symlink")
        complete = False

    manifest = {
        "manifest_version": "pdf-reading-input-manifest/v1",
        "input_root": str(root),
        "case_id": case_id,
        "case_id_present": case_id_present,
        "output_contract": contract,
        "output_contract_present": contract_present,
        "task_md_present": task_present,
        "inventory_complete": complete,
        "files_and_entries": entries,
        "issues": issues,
    }
    work.mkdir(parents=True, exist_ok=True)
    manifest_path = work / "input-manifest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return manifest_path, manifest


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, help="input directory to inventory")
    parser.add_argument("--work", required=True, help="work directory for the manifest; no output directory is touched")
    args = parser.parse_args(argv)
    manifest_path, manifest = build_manifest(args.input, args.work)
    summary = {
        "manifest_path": str(manifest_path),
        "case_id_present": manifest["case_id_present"],
        "output_contract_present": manifest["output_contract_present"],
        "entry_count": len(manifest["files_and_entries"]),
        "inventory_complete": manifest["inventory_complete"],
        "issues": manifest["issues"],
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0 if manifest["inventory_complete"] and manifest["case_id_present"] and manifest["output_contract_present"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
