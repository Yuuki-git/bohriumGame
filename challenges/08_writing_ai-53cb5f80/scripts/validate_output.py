#!/usr/bin/env python3
"""Deterministic output structure checks; never judges manuscript meaning."""

import argparse
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any, Iterable

REQUIRED_OUTER_KEYS = {"case_id", "result", "evidence", "status", "uncertainties"}
ALLOWED_VERDICTS = {"应修改", "应保留"}


def get_path(value: Any, path: str) -> Any:
    """Resolve a dot-separated object path such as result.candidate_judgments."""
    current = value
    for part in path.split("."):
        if not part:
            raise ValueError("path components must not be empty")
        if isinstance(current, dict) and part in current:
            current = current[part]
        else:
            raise KeyError(f"cannot resolve path component {part!r} in {path!r}")
    return current


def validate_payload(
    payload: Any,
    expected_case: str,
    expected_ids: Iterable[str],
    items_path: str,
    id_key: str = "candidate_id",
    verdict_key: str = "verdict",
) -> list[str]:
    """Check required outer keys, case ID, exact ID coverage, and binary enum only."""
    errors: list[str] = []
    if not isinstance(payload, dict):
        return ["top-level JSON value must be an object"]

    missing = sorted(REQUIRED_OUTER_KEYS - payload.keys())
    if missing:
        errors.append(f"missing required outer keys: {', '.join(missing)}")
    if payload.get("case_id") != expected_case:
        errors.append(f"case_id mismatch: expected {expected_case!r}, got {payload.get('case_id')!r}")

    expected = list(expected_ids)
    if any(not isinstance(item, str) or not item for item in expected):
        errors.append("expected IDs must be non-empty strings")
    if len(set(expected)) != len(expected):
        errors.append("the supplied expected-ID inventory contains duplicates")

    try:
        items = get_path(payload, items_path)
    except (KeyError, ValueError) as exc:
        errors.append(f"candidate list path error: {exc}")
        return errors
    if not isinstance(items, list):
        errors.append(f"candidate list at {items_path!r} must be an array")
        return errors

    found_ids: list[str] = []
    for index, item in enumerate(items):
        if not isinstance(item, dict):
            errors.append(f"candidate entry {index} must be an object")
            continue
        candidate_id = item.get(id_key)
        if not isinstance(candidate_id, str) or not candidate_id:
            errors.append(f"candidate entry {index} has no non-empty string {id_key!r}")
        else:
            found_ids.append(candidate_id)
        verdict = item.get(verdict_key)
        if verdict not in ALLOWED_VERDICTS:
            errors.append(
                f"candidate entry {index} has invalid {verdict_key!r}; "
                "expected exactly one permitted binary value"
            )

    if len(set(found_ids)) != len(found_ids):
        errors.append("candidate output contains duplicate IDs")
    expected_counts = Counter(expected)
    found_counts = Counter(found_ids)
    if expected_counts != found_counts:
        missing_ids = sorted((expected_counts - found_counts).elements())
        extra_ids = sorted((found_counts - expected_counts).elements())
        errors.append(f"candidate ID coverage mismatch: missing={missing_ids}, extra={extra_ids}")
    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Check output JSON structure and candidate coverage; no semantic or keyword judgment."
    )
    parser.add_argument("result_json", type=Path, help="Path to the runtime result JSON")
    parser.add_argument("--expected-case", required=True, help="Exact case_id from the runtime input")
    parser.add_argument(
        "--expected-ids", required=True, nargs="+",
        help="Exact candidate IDs inventoried from runtime inputs",
    )
    parser.add_argument(
        "--items-path", default="result.candidate_judgments",
        help="Dot path to the candidate array in the actual contract-shaped result",
    )
    parser.add_argument("--id-key", default="candidate_id", help="Candidate ID field name")
    parser.add_argument("--verdict-key", default="verdict", help="Binary verdict field name")
    args = parser.parse_args(argv)

    try:
        payload = json.loads(args.result_json.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        print(f"FAIL: cannot read valid UTF-8 JSON: {exc}", file=sys.stderr)
        return 2

    errors = validate_payload(
        payload,
        expected_case=args.expected_case,
        expected_ids=args.expected_ids,
        items_path=args.items_path,
        id_key=args.id_key,
        verdict_key=args.verdict_key,
    )
    if errors:
        for error in errors:
            print(f"FAIL: {error}")
        return 1
    print("PASS: required outer keys, case ID, candidate-ID coverage, and binary enum")
    print("NOTE: this does not validate the full runtime output_contract or semantic reasoning")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
