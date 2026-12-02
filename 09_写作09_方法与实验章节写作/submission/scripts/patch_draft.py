#!/usr/bin/env python3
"""Incremental per-section / per-field patch utility for methods_experiments_draft.json.

Prevents 16,384-token truncation by letting agents update one subsection, prose block,
parameter row, or checklist field at a time instead of rewriting the full draft JSON.
"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse
import copy
import json
from pathlib import Path
from typing import Any

from common import atomic_write_json, load_json

_ID_KEYS = ("step_id", "param_id", "item_id", "baseline_id", "limitation_id", "inquiry_id", "id")
_PLACEHOLDER_MARKERS = ("DRAFT_PLACEHOLDER", "REPLACE_WITH_")


def _deep_merge_dict(base: dict[str, Any], patch: dict[str, Any]) -> dict[str, Any]:
    out = copy.deepcopy(base)
    for k, v in patch.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge_dict(out[k], v)
        else:
            out[k] = copy.deepcopy(v)
    return out


def _detect_id_key(items: list[Any], candidate: dict[str, Any]) -> str | None:
    for k in _ID_KEYS:
        if k in candidate:
            return k
    for item in items:
        if isinstance(item, dict):
            for k in _ID_KEYS:
                if k in item:
                    return k
    return None


def _upsert_list_item(
    items: list[Any],
    patch_item: dict[str, Any],
    explicit_id: str = "",
) -> list[Any]:
    out = copy.deepcopy(items)
    id_key = _detect_id_key(out, patch_item)
    target_id = explicit_id.strip() or (str(patch_item.get(id_key) or "").strip() if id_key else "")

    if target_id and id_key:
        for idx, existing in enumerate(out):
            if isinstance(existing, dict) and str(existing.get(id_key) or "").strip() == target_id:
                merged = _deep_merge_dict(existing, patch_item)
                merged[id_key] = target_id
                out[idx] = merged
                return out
        new_item = copy.deepcopy(patch_item)
        new_item.setdefault(id_key, target_id)
        out.append(new_item)
        return out

    out.append(copy.deepcopy(patch_item))
    return out


def _count_placeholders(obj: Any) -> int:
    if isinstance(obj, str):
        return 1 if any(m in obj for m in _PLACEHOLDER_MARKERS) else 0
    if isinstance(obj, list):
        return sum(_count_placeholders(x) for x in obj)
    if isinstance(obj, dict):
        return sum(_count_placeholders(v) for v in obj.values())
    return 0


def apply_draft_patch(
    work_dir: Path,
    *,
    section: str = "",
    patch_value: Any,
    mode: str = "merge",
    upsert_id: str = "",
    note: str = "",
    source_basis: str = "incremental_patch",
) -> dict[str, Any]:
    """Apply a bounded incremental patch to methods_experiments_draft.json and write atomically."""
    work_dir = work_dir.resolve()
    draft_path = work_dir / "methods_experiments_draft.json"
    if not draft_path.exists():
        raise FileNotFoundError(f"Draft not found at {draft_path}; run 'prepare' first.")

    draft: dict[str, Any] = load_json(draft_path)
    target_label = section.strip() or "root"

    if not section.strip():
        if not isinstance(patch_value, dict):
            raise ValueError("Top-level patch without --section/--field must be a JSON object.")
        if mode == "replace":
            draft = copy.deepcopy(patch_value)
        else:
            draft = _deep_merge_dict(draft, patch_value)
        target_label = ",".join(sorted(patch_value.keys()))
    else:
        parts = [p.strip() for p in section.split(".") if p.strip()]
        cursor: Any = draft
        for p in parts[:-1]:
            if not isinstance(cursor, dict):
                raise ValueError(f"Cannot traverse '{p}' inside non-dict while resolving '{section}'.")
            if p not in cursor or not isinstance(cursor[p], dict):
                cursor[p] = {}
            cursor = cursor[p]

        leaf = parts[-1]
        if not isinstance(cursor, dict):
            raise ValueError(f"Parent of '{leaf}' is not a JSON object while resolving '{section}'.")

        existing = cursor.get(leaf)
        if upsert_id:
            if not isinstance(existing, list):
                existing = []
            if not isinstance(patch_value, dict):
                raise ValueError("--upsert-id requires a JSON object payload.")
            cursor[leaf] = _upsert_list_item(existing, patch_value, explicit_id=upsert_id)
        elif mode == "upsert" and isinstance(existing, list):
            items_to_upsert = patch_value if isinstance(patch_value, list) else [patch_value]
            updated_list = existing
            for it in items_to_upsert:
                if isinstance(it, dict):
                    updated_list = _upsert_list_item(updated_list, it)
                else:
                    updated_list = [*updated_list, copy.deepcopy(it)]
            cursor[leaf] = updated_list
        elif mode == "append" and isinstance(existing, list):
            if isinstance(patch_value, list):
                cursor[leaf] = [*existing, *copy.deepcopy(patch_value)]
            else:
                cursor[leaf] = [*existing, copy.deepcopy(patch_value)]
        elif mode == "merge" and isinstance(existing, dict) and isinstance(patch_value, dict):
            cursor[leaf] = _deep_merge_dict(existing, patch_value)
        else:
            cursor[leaf] = copy.deepcopy(patch_value)

    change_log = draft.setdefault("change_log", [])
    if isinstance(change_log, list):
        change_log.append({
            "action": "incremental_patch",
            "target": f"{target_label}#{upsert_id}" if upsert_id else target_label,
            "rationale": note.strip() or f"Applied incremental '{mode}' patch to {target_label}.",
            "source_basis": source_basis,
        })

    atomic_write_json(draft_path, draft)
    return {
        "draft_path": str(draft_path),
        "target": f"{target_label}#{upsert_id}" if upsert_id else target_label,
        "mode": mode,
        "remaining_placeholders": _count_placeholders(draft),
    }


def load_patch_payload(
    *,
    patch_file: Path | None = None,
    json_str: str | None = None,
    text_file: Path | None = None,
    text_str: str | None = None,
) -> tuple[Any, str]:
    """Load patch payload from exactly one CLI source and return (value, source_label)."""
    provided = [
        ("patch_file", patch_file is not None),
        ("json", json_str is not None),
        ("text_file", text_file is not None),
        ("text", text_str is not None),
    ]
    active = [name for name, flag in provided if flag]
    if len(active) != 1:
        raise ValueError(f"Provide exactly one of --patch-file, --json, --text-file, or --text (got {active}).")

    if patch_file is not None:
        return load_json(patch_file), patch_file.name
    if json_str is not None:
        return json.loads(json_str), "inline_json"
    if text_file is not None:
        return text_file.read_text(encoding="utf-8-sig").strip(), text_file.name
    return str(text_str or ""), "inline_text"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Incrementally patch methods_experiments_draft.json.")
    parser.add_argument("--work-dir", required=True, type=Path, help="Working directory (/app/work)")
    parser.add_argument("--section", "--field", dest="section", default="", help="Dotted section/field path")
    parser.add_argument("--patch-file", type=Path, default=None, help="JSON file containing partial patch")
    parser.add_argument("--json", dest="json_str", default=None, help="Inline JSON patch payload")
    parser.add_argument("--text-file", type=Path, default=None, help="Markdown/text file for prose section patch")
    parser.add_argument("--text", dest="text_str", default=None, help="Inline text/markdown value")
    parser.add_argument("--mode", choices=("merge", "replace", "append", "upsert"), default="merge")
    parser.add_argument("--upsert-id", default="", help="Optional item ID (e.g. S1, P01, LIM1) for list upsert")
    parser.add_argument("--note", default="", help="Optional change_log rationale")
    args = parser.parse_args(argv)

    val, basis = load_patch_payload(
        patch_file=args.patch_file,
        json_str=args.json_str,
        text_file=args.text_file,
        text_str=args.text_str,
    )
    res = apply_draft_patch(
        args.work_dir,
        section=args.section,
        patch_value=val,
        mode=args.mode,
        upsert_id=args.upsert_id,
        note=args.note,
        source_basis=basis,
    )
    print(
        f"[patch] OK | target={res['target']} | mode={res['mode']} | "
        f"remaining_placeholders={res['remaining_placeholders']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
