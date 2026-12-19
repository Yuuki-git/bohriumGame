#!/usr/bin/env python3
"""Create a safe intake inventory and honest partial result skeleton.

Standard library only. This script reads input bytes and JSON; it never executes
or imports content from /input. Semantic extraction and final status decisions
remain the writing agent's responsibility.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import tempfile
from pathlib import Path
from typing import Any


class IntakeError(Exception):
    """Raised when the actual case/task cannot be safely read."""


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise IntakeError(f"Duplicate JSON key: {key}")
        result[key] = value
    return result


def _reject_constant(value: str) -> None:
    raise IntakeError(f"Non-standard JSON constant: {value}")


def _json_load(path: Path) -> Any:
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        raise IntakeError(f"Cannot read UTF-8 JSON at {path.name}: {exc}") from exc
    try:
        return json.loads(
            text,
            object_pairs_hook=_unique_object,
            parse_constant=_reject_constant,
        )
    except (json.JSONDecodeError, IntakeError) as exc:
        raise IntakeError(f"Invalid case JSON: {exc}") from exc


def _require_child_file(path: Path, root: Path, label: str) -> Path:
    try:
        candidate = path if path.is_absolute() else root / path
        candidate = Path(os.path.abspath(candidate))
        relative = candidate.relative_to(root)
        cursor = root
        for part in relative.parts:
            cursor = cursor / part
            if cursor.is_symlink():
                raise IntakeError(f"{label} path must not traverse a symlink")
        resolved = candidate.resolve(strict=True)
        resolved.relative_to(root)
    except IntakeError:
        raise
    except (OSError, ValueError) as exc:
        raise IntakeError(f"{label} must be an existing file inside the input root") from exc
    if not resolved.is_file():
        raise IntakeError(f"{label} must be a regular file")
    return resolved


def _atomic_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.is_symlink():
        raise IntakeError(f"Refusing to overwrite symlink: {path.name}")
    tmp_name = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", newline="\n", dir=path.parent,
            prefix=f".{path.name}.", suffix=".tmp", delete=False,
        ) as handle:
            tmp_name = handle.name
            json.dump(data, handle, ensure_ascii=False, indent=2, allow_nan=False)
            handle.write("\n")
        os.replace(tmp_name, path)
    except (OSError, TypeError, ValueError) as exc:
        if tmp_name:
            try:
                Path(tmp_name).unlink(missing_ok=True)
            except OSError:
                pass
        raise IntakeError(f"Cannot write {path.name}: {exc}") from exc


def _inventory(root: Path) -> dict[str, Any]:
    entries: list[dict[str, Any]] = []
    errors: list[dict[str, str]] = []
    for current, dirnames, filenames in os.walk(root, topdown=True, followlinks=False):
        base = Path(current)
        kept_dirs: list[str] = []
        for dirname in sorted(dirnames):
            item = base / dirname
            rel = item.relative_to(root).as_posix()
            if item.is_symlink():
                entries.append({"path": rel, "kind": "symlink_directory", "followed": False})
            else:
                kept_dirs.append(dirname)
        dirnames[:] = kept_dirs
        for filename in sorted(filenames):
            item = base / filename
            rel = item.relative_to(root).as_posix()
            if item.is_symlink():
                entries.append({"path": rel, "kind": "symlink_file", "followed": False})
                continue
            try:
                raw = item.read_bytes()
                try:
                    decoded = raw.decode("utf-8")
                    is_utf8_text = "\x00" not in decoded
                except UnicodeDecodeError:
                    is_utf8_text = False
                entries.append({
                    "path": rel,
                    "kind": "regular_file",
                    "size_bytes": len(raw),
                    "sha256": hashlib.sha256(raw).hexdigest(),
                    "utf8_text_candidate": is_utf8_text,
                })
            except OSError as exc:
                errors.append({"path": rel, "error": str(exc)})
                entries.append({"path": rel, "kind": "unreadable_file"})
    entries.sort(key=lambda row: row["path"])
    return {
        "input_root": str(root),
        "inventory_scope": "all reachable regular files under input root; symlink targets are not followed",
        "files": entries,
        "read_errors": errors,
    }


def run_intake(
    input_root: Path,
    case_path: Path,
    task_path: Path,
    work_dir: Path,
    output_dir: Path,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Inventory actual inputs and write an explicitly partial result.json."""
    try:
        root = input_root.resolve(strict=True)
    except OSError as exc:
        raise IntakeError(f"Input root is unavailable: {exc}") from exc
    if not root.is_dir():
        raise IntakeError("Input root is not a directory")

    case_file = _require_child_file(case_path, root, "case.json")
    task_file = _require_child_file(task_path, root, "task.md")
    case_data = _json_load(case_file)
    if not isinstance(case_data, dict):
        raise IntakeError("case.json top level must be a JSON object")

    inventory = _inventory(root)
    inventory["case_file"] = case_file.relative_to(root).as_posix()
    inventory["task_file"] = task_file.relative_to(root).as_posix()
    inventory["intake_errors"] = []
    try:
        task_file.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        inventory["read_errors"].append({"path": task_file.relative_to(root).as_posix(), "error": f"task.md is not readable as UTF-8 text: {exc}"})
    for required in (case_file, task_file):
        rel = required.relative_to(root).as_posix()
        if not any(row["path"] == rel and row["kind"] == "regular_file" for row in inventory["files"]):
            inventory["intake_errors"].append({"path": rel, "error": "required input missing from readable inventory"})

    result: dict[str, Any] = {
        "parse_status": "partial",
        "case_status": "partial",
        "status_note": "Intake-only draft. Inspect all materials and resources, write the contracted deliverables, then replace these provisional statuses using the validation rules.",
        "deliverables": {},
        "contract_answers": {},
        "evidence_map": [],
        "reference_map": [],
        "change_log": [],
        "human_confirmation_items": [],
        "verification_ledger": [],
        "missing_information": [],
        "input_inventory": "../work/input_inventory.json",
    }
    if "case_id" in case_data:
        result["case_id"] = case_data["case_id"]
    else:
        result["missing_information"].append({
            "item": "case_id",
            "reason": "case.json does not contain the exact case_id field",
            "action": "Do not infer or fabricate an identifier; report the contract/input gap.",
        })
    if "output_contract" in case_data:
        # Preserve the parsed JSON value and its nested structure without normalization.
        result["output_contract"] = case_data["output_contract"]
    else:
        result["missing_information"].append({
            "item": "output_contract",
            "reason": "case.json does not contain the exact output_contract field",
            "action": "Do not invent a substitute contract; inspect task.md and report the gap.",
        })
    if inventory["read_errors"] or inventory["intake_errors"]:
        result["missing_information"].append({
            "item": "input_inventory_readability",
            "reason": "One or more input files could not be read as bytes.",
            "paths": [row["path"] for row in inventory["read_errors"] + inventory["intake_errors"]],
            "action": "Inspect the listed paths with an available format-specific tool; otherwise mark parsing partial or failed.",
        })

    _atomic_json(work_dir / "input_inventory.json", inventory)
    _atomic_json(output_dir / "result.json", result)
    return inventory, result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Inventory actual research-writing inputs and create a partial result skeleton.")
    parser.add_argument("--input-root", type=Path, default=Path("/input"))
    parser.add_argument("--case", type=Path, default=Path("/input/case.json"))
    parser.add_argument("--task", type=Path, default=Path("/input/task.md"))
    parser.add_argument("--work", type=Path, default=Path("/app/work"))
    parser.add_argument("--output", type=Path, default=Path("/app/output"))
    args = parser.parse_args(argv)
    try:
        inventory, result = run_intake(args.input_root, args.case, args.task, args.work, args.output)
    except IntakeError as exc:
        print(f"INTAKE FAILED: {exc}")
        return 2
    print(json.dumps({
        "inventory_file_count": len(inventory["files"]),
        "inventory_read_errors": len(inventory["read_errors"]),
        "intake_errors": len(inventory["intake_errors"]),
        "result_json": str(args.output / "result.json"),
        "parse_status": result["parse_status"],
        "case_status": result["case_status"],
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
