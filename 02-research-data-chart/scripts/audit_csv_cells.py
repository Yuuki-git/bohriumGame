#!/usr/bin/env python3
"""Read-only comparison of final mapping tokens with addressed CSV/TSV cells.

Python 3 standard library only. Writes a JSON report to stdout; never edits files.
Checks is a UTF-8 CSV projection of the FINAL mapping, not a new source extraction.
Default fields: source_record, source_column, source_raw (names are configurable).
Record/column positions start at 1; the source header is record 1. Quoted newlines
belong to one CSV record, not several. Source dialect: double-quoted CSV with an
explicit delimiter. This checks exact decoded cell text, not numeric equivalence,
unit meaning, source authority, mark coverage, geometry, or scientific validity.
Exit 0: all addressed cells and source digest match; 1: mismatch; 2: input error.
"""

import argparse
import csv
import hashlib
import io
import json
from pathlib import Path
import re
import sys


def positive_index(text):
    if not re.fullmatch(r"[1-9][0-9]*", text):
        raise ValueError("expected a one-based positive integer, got " + repr(text))
    return int(text)


def bounded_bytes(path, limit):
    if not path.is_file():
        raise ValueError("not a regular input file: " + str(path))
    with path.open("rb") as handle:
        content = handle.read(limit + 1)
    if len(content) > limit:
        raise ValueError("input exceeds --max-bytes: " + str(path))
    return content


def audit(source_bytes, checks_bytes, expected_digest, delimiter=",",
          source_encoding="utf-8-sig", fields=("source_record", "source_column", "source_raw")):
    if len(delimiter) != 1 or delimiter in "\r\n\x00\"":
        raise ValueError("--delimiter must be one character other than newline, NUL or double quote")
    if not re.fullmatch(r"[0-9a-fA-F]{64}", expected_digest):
        raise ValueError("--source-sha256 must be the 64-hex digest recorded in the mapping")
    if len(set(fields)) != 3 or not all(fields):
        raise ValueError("record, column and raw field names must be distinct and nonempty")

    reader = csv.reader(io.StringIO(checks_bytes.decode("utf-8-sig"), newline=""), strict=True)
    header = next(reader, None)
    if not header or len(set(header)) != len(header):
        raise ValueError("checks CSV needs a nonempty header without duplicate names")
    if not set(fields).issubset(header):
        raise ValueError("checks CSV is missing configured fields: " + ", ".join(fields))
    offsets = [header.index(field) for field in fields]
    pending = {}
    locators = set()
    entry_count = 0
    for check_record, cells in enumerate(reader, 2):
        if len(cells) != len(header):
            raise ValueError("checks CSV record %d has a different width from its header" % check_record)
        record = positive_index(cells[offsets[0]])
        column = positive_index(cells[offsets[1]])
        raw = cells[offsets[2]]  # Do not strip, normalize, parse or round this token.
        pending.setdefault(record, []).append((check_record, column, raw))
        locators.add((record, column))
        entry_count += 1
    if not entry_count:
        raise ValueError("checks CSV has no entries; an empty audit cannot pass")

    actual_digest = hashlib.sha256(source_bytes).hexdigest()
    issues = []
    if actual_digest != expected_digest.lower():
        issues.append({"code": "source_digest_mismatch", "expected": expected_digest.lower(),
                       "actual": actual_digest})
    matched = 0
    record_count = 0
    previous_line = 0
    source_reader = csv.reader(io.StringIO(source_bytes.decode(source_encoding), newline=""),
                               delimiter=delimiter, strict=True)
    for record_count, cells in enumerate(source_reader, 1):
        lines = [previous_line + 1, source_reader.line_num]
        previous_line = source_reader.line_num
        for check_record, column, expected in pending.pop(record_count, []):
            actual = cells[column - 1] if column <= len(cells) else None
            if actual == expected:
                matched += 1
            else:
                issues.append({"code": "column_absent" if actual is None else "raw_mismatch",
                               "check_record": check_record, "source_record": record_count,
                               "source_column": column, "source_lines": lines,
                               "expected": expected, "actual": actual})
    for record in sorted(pending):
        for check_record, column, expected in pending[record]:
            issues.append({"code": "record_absent", "check_record": check_record,
                           "source_record": record, "source_column": column,
                           "expected": expected, "actual": None})
    return {"status": "fail" if issues else "pass", "source_sha256": actual_digest,
            "checks_sha256": hashlib.sha256(checks_bytes).hexdigest(),
            "entries": entry_count, "unique_cells": len(locators), "matched_entries": matched,
            "source_records": record_count, "issues": issues,
            "scope": "Addressed raw cells and source digest only; not coverage, geometry or scientific approval."}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("checks", type=Path)
    parser.add_argument("--source-sha256", required=True, help="Use the digest already recorded in final provenance")
    parser.add_argument("--delimiter", default=",", help="Source delimiter; checks CSV always uses comma")
    parser.add_argument("--source-encoding", default="utf-8-sig")
    parser.add_argument("--record-field", default="source_record")
    parser.add_argument("--column-field", default="source_column")
    parser.add_argument("--raw-field", default="source_raw")
    parser.add_argument("--max-bytes", type=int, default=16 * 1024 * 1024,
                        help="Per-input read limit; raise explicitly if appropriate for the runtime budget")
    args = parser.parse_args(argv)
    try:
        if args.max_bytes <= 0:
            raise ValueError("--max-bytes must be positive")
        source = bounded_bytes(args.source, args.max_bytes)
        checks = bounded_bytes(args.checks, args.max_bytes)
        report = audit(source, checks, args.source_sha256, args.delimiter, args.source_encoding,
                       (args.record_field, args.column_field, args.raw_field))
    except (OSError, ValueError, LookupError, OverflowError, csv.Error) as exc:
        print(json.dumps({"status": "input_error", "error": str(exc)}, ensure_ascii=False))
        return 2
    print(json.dumps(report, ensure_ascii=False, allow_nan=False))
    return 0 if report["status"] == "pass" else 1


if __name__ == "__main__":
    sys.exit(main())
