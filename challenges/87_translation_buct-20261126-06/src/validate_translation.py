#!/usr/bin/env python3
"""Validate local translation-review structure, literal glossary use, and spans.

This helper does not translate text or judge semantic correctness. A structurally
ready report still requires a human to compare the actual source and translations.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import stat
import sys
from pathlib import Path
from typing import Any

CHALLENGE_ID = "buct-20261126-06"
SCHEMA_VERSION = "local-translation-review-report/1.0"
TEXT_FIELDS = ("source_text", "chinese_translation", "back_translation")
SPAN_FIELDS = (
    ("source_span", "source_text"),
    ("back_translation_span", "back_translation"),
)
OPTIONAL_SPAN_FIELDS = (("chinese_translation_span", "chinese_translation"),)


class InputError(ValueError):
    """Raised for invalid JSON syntax or an unsafe input/output path."""


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise InputError(f"duplicate JSON key: {key!r}")
        result[key] = value
    return result


def _reject_constant(value: str) -> None:
    raise InputError(f"non-standard JSON numeric constant is not allowed: {value}")


def parse_json_text(text: str) -> Any:
    """Parse JSON while rejecting duplicate object keys and NaN/Infinity."""
    try:
        return json.loads(
            text,
            object_pairs_hook=_unique_object,
            parse_constant=_reject_constant,
        )
    except json.JSONDecodeError as exc:
        raise InputError(f"invalid JSON: {exc}") from exc


def _nonempty_string(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _source_term_count(source: str, term: str) -> int:
    """Count case-insensitive literal terms with ASCII word boundaries."""
    if not term:
        return 0
    plural_s = r"s?" if re.fullmatch(r"[A-Za-z]+", term) and not term.lower().endswith("s") else ""
    pattern = re.compile(
        r"(?<![A-Za-z0-9_])" + re.escape(term) + plural_s + r"(?![A-Za-z0-9_])",
        re.IGNORECASE,
    )
    return sum(1 for _ in pattern.finditer(source))


def _validate_span(
    span: Any,
    text: Any,
    record_path: str,
    field_name: str,
    errors: list[dict[str, str]],
) -> None:
    path = f"{record_path}.{field_name}"
    if not isinstance(span, dict):
        errors.append({"code": "span_object_required", "path": path})
        return
    start = span.get("start")
    end = span.get("end")
    quote = span.get("quote")
    if isinstance(start, bool) or not isinstance(start, int):
        errors.append({"code": "span_start_must_be_integer", "path": path + ".start"})
        return
    if isinstance(end, bool) or not isinstance(end, int):
        errors.append({"code": "span_end_must_be_integer", "path": path + ".end"})
        return
    if not isinstance(text, str):
        errors.append({"code": "span_text_unavailable", "path": path})
        return
    if start < 0 or end <= start or end > len(text):
        errors.append({"code": "span_out_of_bounds_or_empty", "path": path})
        return
    if not isinstance(quote, str) or quote != text[start:end]:
        errors.append({"code": "span_quote_mismatch", "path": path + ".quote"})


def validate_document(document: Any) -> dict[str, Any]:
    """Return a structural report without asserting semantic correctness."""
    errors: list[dict[str, str]] = []
    blocking: list[dict[str, str]] = []
    if not isinstance(document, dict):
        return {
            "schema_version": SCHEMA_VERSION,
            "challenge_id": CHALLENGE_ID,
            "status": "invalid_local_input",
            "validation_errors": [{"code": "root_object_required", "path": "$"}],
            "semantic_assessment": "not_performed_human_review_required",
            "score": None,
        }

    texts: dict[str, Any] = {}
    for field in TEXT_FIELDS:
        value = document.get(field)
        texts[field] = value
        if not isinstance(value, str):
            blocking.append({"code": "text_field_must_be_string", "path": field})
        elif not value.strip():
            blocking.append({"code": "text_field_missing_or_empty", "path": field})

    glossary = document.get("glossary")
    if not isinstance(glossary, dict):
        blocking.append({"code": "glossary_object_required", "path": "glossary"})
        glossary = {}
    else:
        for term, target in glossary.items():
            if not _nonempty_string(term):
                errors.append({"code": "glossary_source_term_must_be_nonempty_string", "path": "glossary"})
            if not _nonempty_string(target):
                errors.append({"code": "glossary_target_must_be_nonempty_string", "path": f"glossary.{term}"})

    glossary_checks: list[dict[str, Any]] = []
    source = texts.get("source_text")
    chinese = texts.get("chinese_translation")
    if isinstance(source, str) and isinstance(chinese, str) and isinstance(glossary, dict):
        for term, target in glossary.items():
            if not _nonempty_string(term) or not _nonempty_string(target):
                continue
            source_count = _source_term_count(source, term)
            target_count = chinese.count(target)
            check = {
                "source_term": term,
                "required_target": target,
                "source_occurrences": source_count,
                "target_literal_occurrences_in_chinese": target_count,
                "check": "not_applicable_source_term_absent" if source_count == 0 else (
                    "target_occurrence_count_sufficient" if target_count >= source_count else "target_occurrence_count_shortfall"
                ),
                "semantic_consistency_verified": False,
            }
            glossary_checks.append(check)
            if source_count > 0 and target_count < source_count:
                errors.append({
                    "code": "glossary_target_occurrence_shortfall_in_chinese_translation",
                    "path": f"glossary.{term}",
                })

    records = document.get("review_records")
    if not isinstance(records, list):
        blocking.append({"code": "review_records_list_required", "path": "review_records"})
        records = []
    else:
        for index, record in enumerate(records):
            record_path = f"review_records[{index}]"
            if not isinstance(record, dict):
                errors.append({"code": "review_record_object_required", "path": record_path})
                continue
            for field in ("observed_difference", "proposed_correction"):
                if not _nonempty_string(record.get(field)):
                    errors.append({"code": "nonempty_string_required", "path": record_path + "." + field})
            for span_field, text_field in SPAN_FIELDS:
                _validate_span(record.get(span_field), texts.get(text_field), record_path, span_field, errors)
            for span_field, text_field in OPTIONAL_SPAN_FIELDS:
                if span_field in record and record.get(span_field) is not None:
                    _validate_span(record.get(span_field), texts.get(text_field), record_path, span_field, errors)

    if blocking:
        status = "blocked_incomplete_input"
    elif errors:
        status = "invalid_local_input"
    else:
        status = "ready_for_human_review"

    report: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "challenge_id": CHALLENGE_ID,
        "status": status,
        "source_text": texts.get("source_text"),
        "chinese_translation": texts.get("chinese_translation"),
        "back_translation": texts.get("back_translation"),
        "glossary": glossary,
        "glossary_checks": glossary_checks,
        "review_records": records,
        "validation_errors": blocking + errors,
        "semantic_assessment": "not_performed_human_review_required",
        "review_record_semantics_independently_verified": False,
        "source_text_preserved_verbatim": isinstance(source, str),
        "score": None,
    }
    # These runtime values are opaque. Preserve full JSON values if supplied;
    # do not infer, shorten, or manufacture either one.
    for field in ("case_id", "output_contract"):
        if field in document:
            report[field] = document[field]
    return report


def _no_reparse(path: Path) -> None:
    absolute = Path(os.path.abspath(str(path)))
    current = Path(absolute.anchor)
    for part in absolute.parts[1:]:
        current = current / part
        try:
            info = current.lstat()
        except FileNotFoundError:
            continue
        if stat.S_ISLNK(info.st_mode) or (getattr(info, "st_file_attributes", 0) & 0x400):
            raise InputError(f"symlink_or_reparse_path: {current}")


def write_new(path: Path, text: str) -> None:
    """Create a new report only; never overwrite or follow a symlink."""
    output = Path(os.path.abspath(str(path)))
    if not output.parent.is_dir():
        raise InputError("output_parent_must_already_exist")
    _no_reparse(output.parent)
    _no_reparse(output)
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(output, flags, 0o600)
    except FileExistsError as exc:
        raise InputError("output_must_not_already_exist") from exc
    with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, help="UTF-8 local JSON input")
    parser.add_argument("--output", help="optional new report path; existing paths are refused")
    args = parser.parse_args(argv)
    try:
        input_path = Path(args.input).expanduser().resolve(strict=True)
        document = parse_json_text(input_path.read_text(encoding="utf-8"))
        report = validate_document(document)
        output_text = json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
        if args.output:
            output_path = Path(args.output).expanduser()
            if output_path.resolve(strict=False) == input_path:
                raise InputError("refusing_to_overwrite_input")
            write_new(output_path, output_text)
        else:
            sys.stdout.write(output_text)
    except (OSError, UnicodeError, InputError, ValueError) as exc:
        print(f"translation input error: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2
    return 0 if report["status"] == "ready_for_human_review" else 2


if __name__ == "__main__":
    raise SystemExit(main())
