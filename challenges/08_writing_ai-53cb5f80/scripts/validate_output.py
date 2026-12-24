#!/usr/bin/env python3
"""Deterministic output structure checks; never judges manuscript meaning."""

import argparse
import hashlib
import json
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Any, Iterable, Optional

sys.dont_write_bytecode = True

REQUIRED_OUTER_KEYS = {"case_id", "result", "evidence", "status", "uncertainties"}
ALLOWED_VERDICTS = {"应修改", "应保留"}

PLACEHOLDER_PATTERNS = [
    re.compile(r"^(?:tbd|todo|fixme|placeholder|string|\.\.\.)\s*$", re.IGNORECASE),
    re.compile(r"^<[^>]{1,80}>$"),
    re.compile(r"^\{\{[^}]{1,80}\}\}$"),
    re.compile(r"^(?:请填写|待补充|待填写|此处填写).*$"),
]

REWRITE_LEAK_RE = re.compile(
    r"(?:建议改写为|可改写为|修改后的句子|替换为|改为)\s*[:：]\s*[“\"「][^”\"」]{12,}[”\"」]|"
    r"\b(?:replace\s+with|rewritten\s+(?:sentence|version)|suggested\s+rewrite)\s*:\s*[\"'][^\"']{15,}[\"']",
    re.IGNORECASE,
)


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _has_placeholder(val: Any) -> bool:
    if isinstance(val, str):
        s = val.strip()
        return any(p.match(s) for p in PLACEHOLDER_PATTERNS)
    if isinstance(val, list):
        return any(_has_placeholder(x) for x in val)
    if isinstance(val, dict):
        return any(_has_placeholder(v) for v in val.values())
    return False


def validate_with_intake(payload: dict[str, Any], intake: dict[str, Any], items_path: str) -> list[str]:
    """Additional deterministic checks when triage_intake.json is supplied (no semantic judging)."""
    errors: list[str] = []
    # 1. Source immutability
    inp_dir = Path(intake.get("input_dir") or "")
    if inp_dir.exists():
        for rec in intake.get("inventory") or []:
            p = inp_dir / rec["rel_path"]
            if not p.exists():
                errors.append(f"source immutability failed: missing {rec['rel_path']}")
            elif _sha256_file(p) != rec["sha256"]:
                errors.append(f"source immutability failed: modified {rec['rel_path']}")
    # 2. Placeholder leaks
    if _has_placeholder(payload):
        errors.append("placeholder leak detected (TBD/TODO/<...>/unfilled template string)")
    # 3. Anti-rewrite prose leakage inside handling directions
    try:
        items = get_path(payload, items_path)
    except (KeyError, ValueError):
        items = []
    if isinstance(items, list):
        for idx, item in enumerate(items):
            if not isinstance(item, dict):
                continue
            for k in ("handling_direction", "direction", "guidance", "action", "reason"):
                v = item.get(k)
                if isinstance(v, str) and REWRITE_LEAK_RE.search(v):
                    errors.append(f"candidate entry {idx} ({item.get('candidate_id', '?')}): replacement rewrite prose detected in {k!r}")
    return errors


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
    parser.add_argument("--intake", type=Path, help="Optional triage_intake.json for immutability, placeholder, and anti-rewrite checks")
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
    if args.intake is not None:
        intake = json.loads(args.intake.read_text(encoding="utf-8"))
        if isinstance(payload, dict):
            errors.extend(validate_with_intake(payload, intake, args.items_path))
    if errors:
        for error in errors:
            print(f"FAIL: {error}")
        return 1
    print("PASS: required outer keys, case ID, candidate-ID coverage, and binary enum")
    print("NOTE: this does not validate the full runtime output_contract or semantic reasoning")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
