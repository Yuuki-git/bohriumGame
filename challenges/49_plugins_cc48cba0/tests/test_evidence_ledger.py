"""Synthetic unit tests for the local CSV reference utility; not plugin tests."""
import csv
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

PACKAGE = Path(__file__).resolve().parents[1]
SCRIPT = PACKAGE / "src" / "evidence_ledger.py"
FIELDS = (
    "record_id", "claim", "source_ref", "source_locator", "evidence_text",
    "raw_value", "raw_unit", "normalized_value", "normalized_unit",
    "normalization_note", "verification_status", "verification_note",
)


def row(record_id="r1", status="pending", verification_note=""):
    values = {name: "synthetic-" + name for name in FIELDS}
    values.update({
        "record_id": record_id,
        "verification_status": status,
        "verification_note": verification_note,
    })
    return values


def write_csv(path, headers=FIELDS, rows=()):
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=headers, extrasaction="ignore")
        writer.writeheader()
        for values in rows:
            writer.writerow(values)


class EvidenceLedgerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def test_clean_pending_and_verified_records(self):
        path = self.root / "clean.csv"
        write_csv(path, rows=[row(), row("r2", "verified", "checked against synthetic source")])

        report = self.validate(path)

        self.assertEqual(report["record_count"], 2)
        self.assertEqual(report["pending_count"], 1)
        self.assertEqual(report["verified_count"], 1)
        self.assertEqual(report["issues"], [])

    def test_missing_duplicate_and_unexpected_columns(self):
        path = self.root / "header.csv"
        headers = list(FIELDS[:-1]) + ["record_id", "extra"]
        write_csv(path, headers=headers)

        report = self.validate(path)
        codes = {(issue["column"], issue["code"]) for issue in report["issues"]}
        self.assertIn(("verification_note", "required_column_missing"), codes)
        self.assertIn(("record_id", "duplicate_column"), codes)
        self.assertIn(("extra", "unexpected_column"), codes)
        self.assertEqual(report["record_count"], 0)

    def test_missing_values_invalid_status_and_missing_verification_note(self):
        path = self.root / "issues.csv"
        missing = row()
        missing["claim"] = "   "
        invalid_status = row("r2", "reviewed")
        verified_without_note = row("r3", "verified")
        write_csv(path, rows=[missing, invalid_status, verified_without_note])

        report = self.validate(path)
        issues = {(item["row"], item["column"], item["code"]) for item in report["issues"]}
        self.assertIn((1, "claim", "value_missing"), issues)
        self.assertIn((2, "verification_status", "invalid_status"), issues)
        self.assertIn((3, "verification_note", "verified_note_missing"), issues)

    def test_duplicate_ids_extra_fields_and_no_records(self):
        duplicate_path = self.root / "duplicate.csv"
        write_csv(duplicate_path, rows=[row("same"), row("same")])
        report = self.validate(duplicate_path)
        self.assertIn(
            (2, "record_id", "duplicate_record_id"),
            {(i["row"], i["column"], i["code"]) for i in report["issues"]},
        )

        extra_path = self.root / "extra.csv"
        with extra_path.open("w", encoding="utf-8", newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow(FIELDS)
            writer.writerow([row()[field] for field in FIELDS] + ["surplus"])
        self.assertIn("extra_fields", {item["code"] for item in self.validate(extra_path)["issues"]})

        empty_rows = self.root / "empty-rows.csv"
        write_csv(empty_rows)
        self.assertIn("no_records", {item["code"] for item in self.validate(empty_rows)["issues"]})

    def test_missing_file_empty_file_and_malformed_csv(self):
        report = self.validate(self.root / "absent.csv")
        self.assertEqual(report["issues"][0]["code"], "input_unreadable")

        empty = self.root / "empty.csv"
        empty.write_text("", encoding="utf-8")
        self.assertEqual(self.validate(empty)["issues"][0]["code"], "header_missing")

        malformed = self.root / "malformed.csv"
        malformed.write_text(",".join(FIELDS) + '\n"unterminated\n', encoding="utf-8")
        report = self.validate(malformed)
        self.assertIn("csv_parse_error", {item["code"] for item in report["issues"]})
        self.assertNotIn("unterminated", json.dumps(report))

    def test_cli_json_exit_codes_and_report_safety(self):
        clean = self.root / "clean-cli.csv"
        write_csv(clean, rows=[row()])
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")

        result = subprocess.run(
            [sys.executable, "-u", "-B", str(SCRIPT), "validate", str(clean)],
            capture_output=True, text=True, env=env, check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["issue_count"], 0)

        broken = self.root / "broken-cli.csv"
        write_csv(broken, rows=[row("r1", "unknown")])
        report_path = self.root / "report.json"
        result = subprocess.run(
            [sys.executable, "-u", "-B", str(SCRIPT), "validate", str(broken), "--json-out", str(report_path)],
            capture_output=True, text=True, env=env, check=False,
        )
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertGreater(json.loads(report_path.read_text(encoding="utf-8"))["issue_count"], 0)

        original = clean.read_bytes()
        result = subprocess.run(
            [sys.executable, "-u", "-B", str(SCRIPT), "validate", str(clean), "--json-out", str(clean)],
            capture_output=True, text=True, env=env, check=False,
        )
        self.assertEqual(result.returncode, 2)
        self.assertEqual(clean.read_bytes(), original)

    def test_issue_report_does_not_include_cell_contents(self):
        path = self.root / "private-like.csv"
        secret = "SYNTHETIC-PRIVATE-CELL-MARKER"
        bad = row()
        bad["claim"] = secret
        bad["verification_status"] = "not-a-status"
        write_csv(path, rows=[bad])

        serialized = json.dumps(self.validate(path))
        self.assertNotIn(secret, serialized)

    @staticmethod
    def validate(path):
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
        result = subprocess.run(
            [sys.executable, "-u", "-B", str(SCRIPT), "validate", str(path)],
            capture_output=True, text=True, env=env, check=False,
        )
        # Invalid data intentionally returns exit 1; its JSON report is still useful.
        if result.returncode not in (0, 1):
            raise AssertionError("validator failed unexpectedly: " + result.stderr)
        return json.loads(result.stdout)


if __name__ == "__main__":
    unittest.main()
