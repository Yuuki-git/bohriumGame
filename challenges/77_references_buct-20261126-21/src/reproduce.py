#!/usr/bin/env python3
"""Validate a caller-provided search plan and evidence ledger; performs no search."""
from __future__ import annotations

import argparse
import json
import os
import stat
import sys
from pathlib import Path
from typing import Any

CHALLENGE_ID = "buct-20261126-21"
SCHEMA = "local-search-evidence-report/1.0"
INVENTORY_STATES = {"complete", "partial", "truncated"}
QUERY_STATES = {"planned", "executed", "failed", "not_attempted"}
DECISIONS = {"include", "exclude", "unresolved"}


def _nonempty_string(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _safe_relative_locator(value: Any) -> bool:
    if not isinstance(value, str) or not value.strip():
        return False
    normalized = value.replace("\\", "/")
    parts = normalized.split("#", 1)[0].split("?")[0].split("/")
    return not (normalized.startswith("/") or ":" in parts[0] or any(p == ".." for p in parts))


def validate_payload(payload: Any) -> dict[str, Any]:
    """Perform structural/provenance checks without inventing search facts."""
    errors: list[dict[str, str]] = []
    if not isinstance(payload, dict):
        return {"schema_version": SCHEMA, "challenge_id": CHALLENGE_ID,
                "status": "invalid_local_input", "validation_errors": [
                    {"code": "top_level_object_required", "path": "$", "message": "Input must be an object."}]}

    for field in ("topic", "research_question", "scope", "date_range", "selection_criteria"):
        if not _nonempty_string(payload.get(field)):
            errors.append({"code": "required_case_or_user_field_missing", "path": field,
                           "message": "Use an actual supplied value; do not infer it from the challenge title."})

    inventory = payload.get("inventory_status")
    if inventory not in INVENTORY_STATES:
        errors.append({"code": "inventory_state_invalid", "path": "inventory_status",
                       "message": "Declare complete/partial/truncated from actual source evidence."})

    searches = payload.get("searches")
    if not isinstance(searches, list):
        errors.append({"code": "searches_list_required", "path": "searches", "message": "Provide ordered planned/executed query records."})
        searches = []
    executed_count = 0
    for i, search in enumerate(searches):
        path = f"searches[{i}]"
        if not isinstance(search, dict):
            errors.append({"code": "search_record_object_required", "path": path, "message": "Each search record must be an object."})
            continue
        for field in ("database", "interface", "query", "date_range", "fields"):
            if not _nonempty_string(search.get(field)):
                errors.append({"code": "search_field_missing", "path": f"{path}.{field}", "message": "Record the actual plan/arguments, or do not claim a query was run."})
        state = search.get("status")
        if state not in QUERY_STATES:
            errors.append({"code": "query_status_invalid", "path": f"{path}.status", "message": "Use planned/executed/failed/not_attempted."})
        if state == "executed":
            executed_count += 1
            if not _nonempty_string(search.get("executed_at")):
                errors.append({"code": "executed_query_timestamp_missing", "path": f"{path}.executed_at", "message": "An executed query requires an actual observed timestamp."})
            if not isinstance(search.get("response_record_ids"), list):
                errors.append({"code": "executed_query_response_ids_missing", "path": f"{path}.response_record_ids", "message": "Record the actual returned record IDs/list, including an explicit empty list if observed."})
            if not _nonempty_string(search.get("execution_evidence")):
                errors.append({"code": "executed_query_evidence_missing", "path": f"{path}.execution_evidence", "message": "A plan is not evidence of execution."})

    records = payload.get("records")
    if not isinstance(records, list):
        errors.append({"code": "records_list_required", "path": "records", "message": "Provide only records actually returned/read."})
        records = []
    decisions: dict[str, int] = {item: 0 for item in DECISIONS}
    record_ids: set[str] = set()
    for i, record in enumerate(records):
        path = f"records[{i}]"
        if not isinstance(record, dict):
            errors.append({"code": "record_object_required", "path": path, "message": "Each record must be an object."})
            continue
        rid = record.get("record_id")
        if not _nonempty_string(rid):
            errors.append({"code": "record_id_missing", "path": f"{path}.record_id", "message": "Use an observed stable ID or explicit caller-local ID."})
        elif rid in record_ids:
            errors.append({"code": "duplicate_record_id", "path": f"{path}.record_id", "message": "Record IDs must be unique in this ledger."})
        else:
            record_ids.add(rid)
        if not _nonempty_string(record.get("bibliographic_text")):
            errors.append({"code": "bibliographic_text_missing", "path": f"{path}.bibliographic_text", "message": "Preserve literal supplied/observed citation text."})
        if not _safe_relative_locator(record.get("source_locator")):
            errors.append({"code": "source_locator_invalid", "path": f"{path}.source_locator", "message": "Use a nonempty relative locator, not an absolute path or traversing locator."})
        decision = record.get("decision")
        if decision not in DECISIONS:
            errors.append({"code": "screening_decision_invalid", "path": f"{path}.decision", "message": "Use include/exclude/unresolved."})
        else:
            decisions[decision] += 1
        if not _nonempty_string(record.get("reason")):
            errors.append({"code": "screening_reason_missing", "path": f"{path}.reason", "message": "Decision reason must be explicit and source-grounded."})
        evidence = record.get("evidence")
        if not isinstance(evidence, list) or not evidence:
            errors.append({"code": "screening_evidence_missing", "path": f"{path}.evidence", "message": "No paper decision is evidence-backed by an empty evidence list."})
        else:
            for j, item in enumerate(evidence):
                ep = f"{path}.evidence[{j}]"
                if not isinstance(item, dict) or not _nonempty_string(item.get("quote")) or not _safe_relative_locator(item.get("locator")):
                    errors.append({"code": "evidence_quote_or_locator_invalid", "path": ep, "message": "Evidence requires a literal short quote and source-relative locator."})

    report: dict[str, Any] = {
        "schema_version": SCHEMA,
        "challenge_id": CHALLENGE_ID,
        "status": "valid_local_structure" if not errors else "invalid_local_input",
        "scope": "structural/provenance checks only; no searching, retrieval, relevance judgement, or official case execution",
        "case_findings_claimed": False,
        "score": None,
        "inventory_status": inventory if inventory in INVENTORY_STATES else None,
        "search_record_count": len(searches),
        "executed_search_count": executed_count,
        "record_count": len(records),
        "decision_counts": decisions,
        "five_paper_target_from_task_description_only": 5,
        "target_count_is_not_case_evidence": True,
        "validation_errors": errors,
    }
    for key in ("case_id", "output_contract"):
        if key in payload:
            report[key] = payload[key]
    return report


def _assert_no_reparse(path: Path) -> None:
    absolute = Path(os.path.abspath(str(path)))
    current = Path(absolute.anchor)
    for part in absolute.parts[1:]:
        current = current / part
        try:
            info = current.lstat()
        except FileNotFoundError:
            continue
        if stat.S_ISLNK(info.st_mode) or (getattr(info, "st_file_attributes", 0) & 0x0400):
            raise ValueError(f"symlink_or_reparse_component:{current}")


def write_new(path: Path, text: str) -> None:
    output = Path(os.path.abspath(str(path)))
    if not output.parent.is_dir():
        raise ValueError("output_parent_must_already_exist")
    _assert_no_reparse(output.parent)
    _assert_no_reparse(output)
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(output, flags, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, help="Caller-supplied local JSON plan/ledger; helper does not read a manuscript or call a database")
    parser.add_argument("--output", help="Optional new output path; existing files are never overwritten")
    args = parser.parse_args(argv)
    try:
        input_path = Path(args.input).expanduser().resolve(strict=True)
        payload = json.loads(input_path.read_text(encoding="utf-8"))
        report = validate_payload(payload)
        rendered = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
        if args.output:
            if Path(args.output).expanduser().resolve(strict=False) == input_path:
                raise ValueError("refusing_to_overwrite_input")
            write_new(Path(args.output).expanduser(), rendered)
        else:
            sys.stdout.write(rendered)
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as exc:
        print(f"error: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2
    return 0 if report["status"] == "valid_local_structure" else 2


if __name__ == "__main__":
    raise SystemExit(main())