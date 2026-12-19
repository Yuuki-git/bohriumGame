#!/usr/bin/env python3
"""Read-only, symlink-safe /input inventory and contract snapshot.

Writes only to /app/work/preflight (or explicitly overridden test paths).
Does not modify input files, service state, SQLite databases, or /app/output.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import stat
import sys
from pathlib import Path
from typing import Any


def sha256_file(path: Path) -> tuple[int, str]:
    before = path.stat(follow_symlinks=False)
    digest = hashlib.sha256()
    count = 0
    with path.open("rb") as handle:
        while True:
            chunk = handle.read(1024 * 1024)
            if not chunk:
                break
            digest.update(chunk)
            count += len(chunk)
    after = path.stat(follow_symlinks=False)
    if (before.st_size, before.st_mtime_ns, before.st_ino) != (
        after.st_size,
        after.st_mtime_ns,
        after.st_ino,
    ) or count != after.st_size:
        raise RuntimeError("file_changed_during_hash")
    return count, digest.hexdigest()


def inventory_tree(root: Path) -> tuple[list[dict[str, Any]], list[str]]:
    entries: list[dict[str, Any]] = [{"path": ".", "kind": "directory"}]
    errors: list[str] = []
    stack = [root]
    while stack:
        directory = stack.pop()
        if directory.is_symlink():
            rel = directory.relative_to(root).as_posix() or "."
            entries.append({"path": rel, "kind": "symlink_not_followed"})
            continue
        try:
            children = sorted(os.scandir(directory), key=lambda item: item.name.casefold())
        except OSError as exc:
            rel = directory.relative_to(root).as_posix() or "."
            entries.append({"path": rel, "kind": "unreadable_directory", "error": type(exc).__name__})
            errors.append(f"cannot_list:{rel}:{type(exc).__name__}")
            continue

        child_dirs: list[Path] = []
        for item in children:
            path = Path(item.path)
            rel = path.relative_to(root).as_posix()
            try:
                info = item.stat(follow_symlinks=False)
                if stat.S_ISLNK(info.st_mode):
                    entries.append({"path": rel, "kind": "symlink_not_followed"})
                elif stat.S_ISDIR(info.st_mode):
                    entries.append({"path": rel, "kind": "directory"})
                    child_dirs.append(path)
                elif stat.S_ISREG(info.st_mode):
                    size, digest = sha256_file(path)
                    entries.append({
                        "path": rel,
                        "kind": "file",
                        "size_bytes": size,
                        "sha256": digest,
                    })
                else:
                    entries.append({"path": rel, "kind": "special_file_not_opened"})
            except (OSError, RuntimeError) as exc:
                entries.append({"path": rel, "kind": "unreadable_or_changed", "error": type(exc).__name__})
                errors.append(f"cannot_hash_or_stat:{rel}:{type(exc).__name__}")
        stack.extend(reversed(child_dirs))

    entries.sort(key=lambda row: row["path"].casefold())
    return entries, errors


def find_key_values(value: Any, key: str, path: str = "$ ") -> list[tuple[str, Any]]:
    found: list[tuple[str, Any]] = []
    if isinstance(value, dict):
        for current_key, child in value.items():
            child_path = f"{path.rstrip()} .{current_key}"
            if current_key == key:
                found.append((child_path, child))
            found.extend(find_key_values(child, key, child_path))
    elif isinstance(value, list):
        for index, child in enumerate(value):
            child_path = f"{path.rstrip()}[{index}]"
            found.extend(find_key_values(child, key, child_path))
    return found


def unique_actual_value(document: dict[str, Any], key: str) -> tuple[str, Any]:
    if key in document:
        return f"$.{key}", document[key]
    candidates = find_key_values(document, key)
    if not candidates:
        raise ValueError(f"required_actual_field_missing:{key}")
    if len(candidates) != 1:
        raise ValueError(f"ambiguous_actual_field:{key}")
    return candidates[0]


def canonical_json(value: Any) -> bytes:
    return (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def parse_json_without_duplicate_keys(raw: bytes) -> Any:
    def unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        result: dict[str, Any] = {}
        for key, value in pairs:
            if key in result:
                raise ValueError(f"duplicate_json_key:{key}")
            result[key] = value
        return result

    return json.loads(raw.decode("utf-8"), object_pairs_hook=unique_object)


def write_once(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with path.open("xb") as handle:
            handle.write(data)
    except FileExistsError:
        if path.read_bytes() != data:
            raise FileExistsError(f"existing_evidence_differs_not_overwritten:{path}")


def run(input_dir: Path, work_dir: Path) -> int:
    if input_dir.is_symlink() or not input_dir.is_dir():
        print("PREFLIGHT_BLOCKED: input_root_missing_or_symlink", file=sys.stderr)
        return 2

    root = input_dir.resolve(strict=True)
    entries, errors = inventory_tree(root)
    inventory = {
        "input_root": str(input_dir),
        "complete": not errors,
        "entry_count": len(entries),
        "entries": entries,
        "errors": errors,
    }
    try:
        write_once(work_dir / "preflight" / "input_inventory.json", canonical_json(inventory))
    except (OSError, FileExistsError) as exc:
        print(f"PREFLIGHT_BLOCKED: inventory_write:{type(exc).__name__}", file=sys.stderr)
        return 2

    inventory_hashes = {
        entry["path"]: entry["sha256"]
        for entry in entries
        if entry.get("kind") == "file" and "sha256" in entry
    }
    case_path = root / "case.json"
    task_path = root / "task.md"
    contract_error: str | None = None
    if not case_path.is_file() or case_path.is_symlink():
        contract_error = "required_case_json_missing_or_symlink"
    elif not task_path.is_file() or task_path.is_symlink():
        contract_error = "required_task_md_missing_or_symlink"
    else:
        try:
            case_bytes = case_path.read_bytes()
            task_bytes = task_path.read_bytes()
            case_sha = hashlib.sha256(case_bytes).hexdigest()
            task_sha = hashlib.sha256(task_bytes).hexdigest()
            if inventory_hashes.get("case.json") != case_sha or inventory_hashes.get("task.md") != task_sha:
                raise RuntimeError("case_or_task_changed_after_inventory")
            task_bytes.decode("utf-8")
            case_obj = parse_json_without_duplicate_keys(case_bytes)
            if not isinstance(case_obj, dict):
                raise ValueError("case_json_root_not_object")
            case_id_path, case_id = unique_actual_value(case_obj, "case_id")
            contract_path, output_contract = unique_actual_value(case_obj, "output_contract")
            snapshot = {
                "case_id": case_id,
                "case_id_evidence_path": case_id_path,
                "output_contract": output_contract,
                "output_contract_evidence_path": contract_path,
                "case_json_sha256": case_sha,
                "task_md_sha256": task_sha,
                "note": "Exact parsed values from actual input; inspect the full files before use.",
            }
            write_once(work_dir / "preflight" / "input_contract.json", canonical_json(snapshot))
        except (OSError, UnicodeError, json.JSONDecodeError, ValueError, RuntimeError, FileExistsError) as exc:
            contract_error = f"actual_contract_unresolved:{type(exc).__name__}:{exc}"

    if errors or contract_error:
        for error in errors:
            print(f"INVENTORY_WARNING: {error}", file=sys.stderr)
        if contract_error:
            print(f"PREFLIGHT_BLOCKED: {contract_error}", file=sys.stderr)
        print("No target was touched; no result.json was created.", file=sys.stderr)
        return 2

    print(f"PREFLIGHT_OK: inventoried={len(entries)}")
    print("Contract snapshot saved; no target was touched and no result.json was created.")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-dir", type=Path, default=Path("/input"))
    parser.add_argument("--work-dir", type=Path, default=Path("/app/work"))
    args = parser.parse_args()
    return run(args.input_dir, args.work_dir)


if __name__ == "__main__":
    raise SystemExit(main())
