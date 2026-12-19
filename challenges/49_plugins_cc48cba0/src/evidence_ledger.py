#!/usr/bin/env python3
"""Validate provenance fields in a researcher-curated CSV ledger.

Standalone local reference utility; not a Bohrium desktop plugin. It never
reads referenced research sources, extracts evidence, or contacts a network.
Reports contain row numbers and issue codes, not cell contents.
"""
import argparse
import csv
import json
import sys
from pathlib import Path

SCHEMA_VERSION = "evidence-ledger/1"
FIELDS = (
    "record_id", "claim", "source_ref", "source_locator", "evidence_text",
    "raw_value", "raw_unit", "normalized_value", "normalized_unit",
    "normalization_note", "verification_status", "verification_note",
)
REQUIRED_VALUES = tuple(field for field in FIELDS if field != "verification_note")
ALLOWED_STATUSES = ("pending", "verified")


def _issue(row, column, code):
    return {"row": row, "column": column, "code": code}


def _report(issues, record_count=0, verified_count=0, pending_count=0):
    return {
        "schema": SCHEMA_VERSION,
        "record_count": record_count,
        "verified_count": verified_count,
        "pending_count": pending_count,
        "issue_count": len(issues),
        "issues": issues,
    }


def validate_csv(input_path):
    """Return a content-free validation report for a CSV evidence ledger."""
    path = Path(input_path)
    try:
        stream = path.open("r", encoding="utf-8-sig", newline="")
    except (OSError, UnicodeError):
        return _report([_issue(0, "", "input_unreadable")])

    issues = []
    record_count = 0
    verified_count = 0
    pending_count = 0
    try:
        with stream:
            reader = csv.DictReader(stream, strict=True)
            header = reader.fieldnames
            if header is None:
                return _report([_issue(0, "", "header_missing")])

            seen = set()
            duplicates = set()
            for name in header:
                if name in seen:
                    duplicates.add(name)
                seen.add(name)
            for name in sorted(duplicates):
                issues.append(_issue(0, name, "duplicate_column"))
            for name in FIELDS:
                if name not in seen:
                    issues.append(_issue(0, name, "required_column_missing"))
            for name in header:
                if name not in FIELDS:
                    issues.append(_issue(0, name, "unexpected_column"))
            if issues:
                return _report(issues)

            seen_ids = set()
            for row_number, row in enumerate(reader, start=1):
                if None in row:
                    issues.append(_issue(row_number, "", "extra_fields"))
                    continue
                record_count += 1
                values = {}
                for field in FIELDS:
                    value = row.get(field)
                    values[field] = value.strip() if isinstance(value, str) else ""
                for field in REQUIRED_VALUES:
                    if not values[field]:
                        issues.append(_issue(row_number, field, "value_missing"))

                record_id = values["record_id"]
                if record_id:
                    if record_id in seen_ids:
                        issues.append(_issue(row_number, "record_id", "duplicate_record_id"))
                    seen_ids.add(record_id)

                status = values["verification_status"]
                if status not in ALLOWED_STATUSES:
                    issues.append(_issue(row_number, "verification_status", "invalid_status"))
                elif status == "verified":
                    verified_count += 1
                    if not values["verification_note"]:
                        issues.append(_issue(row_number, "verification_note", "verified_note_missing"))
                else:
                    pending_count += 1
            if record_count == 0:
                issues.append(_issue(0, "", "no_records"))
    except (csv.Error, UnicodeError):
        issues.append(_issue(0, "", "csv_parse_error"))

    return _report(issues, record_count, verified_count, pending_count)


def _json_text(report):
    return json.dumps(report, ensure_ascii=False, indent=2) + "\n"


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Check provenance-field completeness in a researcher-curated evidence CSV."
    )
    subparsers = parser.add_subparsers(dest="command", required=True)
    validate_parser = subparsers.add_parser("validate", help="validate one evidence-ledger CSV")
    validate_parser.add_argument("input_csv", help="researcher-curated CSV path")
    validate_parser.add_argument(
        "--json-out", help="explicit report path; otherwise print the content-free report"
    )
    args = parser.parse_args(argv)

    input_path = Path(args.input_csv)
    report = validate_csv(input_path)
    if args.json_out:
        output_path = Path(args.json_out)
        try:
            if input_path.resolve() == output_path.resolve():
                print("Refusing to overwrite the input CSV with its report.", file=sys.stderr)
                return 2
            output_path.write_text(_json_text(report), encoding="utf-8", newline="\n")
        except (OSError, UnicodeError):
            print("Could not write the requested report path.", file=sys.stderr)
            return 2
        print("Report written; records={}; issues={}.".format(
            report["record_count"], report["issue_count"]
        ))
    else:
        sys.stdout.write(_json_text(report))
    return 0 if report["issue_count"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
