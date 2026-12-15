"""Synthetic read-only checks; no official data, chart artifacts or external code."""

import csv
import hashlib
import io
import json
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
HELPER = ROOT / "scripts" / "audit_csv_cells.py"
AUDIT = runpy.run_path(str(HELPER))["audit"]
FIELDS = ("source_record", "source_column", "source_raw")


def checks_bytes(rows, header=FIELDS):
    stream = io.StringIO(newline="")
    writer = csv.writer(stream, lineterminator="\r\n")
    writer.writerow(header)
    writer.writerows(rows)
    return stream.getvalue().encode("utf-8")


def audit(source, rows, **kwargs):
    return AUDIT(source, checks_bytes(rows), hashlib.sha256(source).hexdigest(), **kwargs)


class CellAuditTests(unittest.TestCase):
    def test_exact_zero_blank_identifiers_and_censored_tokens(self):
        source = "id,value\n001,0.00\n002,\n003,<LOD\n004,ND\n".encode("utf-8")
        report = audit(source, [(2, 1, "001"), (2, 2, "0.00"), (3, 2, ""),
                                (4, 2, "<LOD"), (5, 2, "ND")])
        self.assertEqual("pass", report["status"])
        self.assertEqual(5, report["matched_entries"])
        self.assertEqual(5, report["unique_cells"])

    def test_raw_text_is_not_numeric_equivalence_or_trimmed(self):
        source = b"id,value\nA,1.50\nB, 2.00 \nC,0\n"
        report = audit(source, [(2, 2, "1.5"), (3, 2, "2.00"), (4, 2, "")])
        self.assertEqual("fail", report["status"])
        self.assertEqual(3, len(report["issues"]))
        self.assertEqual({"raw_mismatch"}, {issue["code"] for issue in report["issues"]})

    def test_blank_is_different_from_absent_record_or_column(self):
        report = audit(b"id,value\nA,\n", [(2, 2, ""), (2, 3, ""), (3, 2, "")])
        self.assertEqual(1, report["matched_entries"])
        self.assertEqual(["column_absent", "record_absent"],
                         [issue["code"] for issue in report["issues"]])

    def test_header_and_multiline_quoted_records_have_explicit_positions(self):
        source = 'label,value\r\n"甲,乙\r\n丙",1.20\r\nZ,0\r\n'.encode("utf-8")
        report = audit(source, [(1, 2, "value"), (2, 1, "甲,乙\r\n丙"), (3, 2, "0")])
        self.assertEqual("pass", report["status"])
        self.assertEqual(3, report["source_records"])
        bad = audit(source, [(2, 2, "wrong")])
        self.assertEqual([2, 3], bad["issues"][0]["source_lines"])

    def test_blank_csv_records_are_counted(self):
        report = audit(b"id,value\n\nA,3\n", [(3, 2, "3")])
        self.assertEqual("pass", report["status"])
        self.assertEqual(3, report["source_records"])

    def test_repeated_cell_for_multiple_marks_is_allowed(self):
        report = audit(b"id,value\nA,1\n", [(2, 2, "1"), (2, 2, "1")])
        self.assertEqual("pass", report["status"])
        self.assertEqual(2, report["entries"])
        self.assertEqual(1, report["unique_cells"])

    def test_positional_cells_disambiguate_duplicate_source_headers(self):
        report = audit(b"value,value\n1,2\n", [(2, 1, "1"), (2, 2, "2")])
        self.assertEqual("pass", report["status"])

    def test_stale_source_digest_fails_even_if_addressed_cell_still_matches(self):
        old = b"id,value\nA,1\nB,2\n"
        new = b"id,value\nA,1\nB,3\n"
        report = AUDIT(new, checks_bytes([(2, 2, "1")]), hashlib.sha256(old).hexdigest())
        self.assertEqual("fail", report["status"])
        self.assertEqual(1, report["matched_entries"])
        self.assertEqual("source_digest_mismatch", report["issues"][0]["code"])

    def test_report_hashes_identify_exact_input_snapshots(self):
        source = b"value\n1\n"
        checks = checks_bytes([(2, 1, "1")])
        report = AUDIT(source, checks, hashlib.sha256(source).hexdigest().upper())
        self.assertEqual("pass", report["status"])
        self.assertEqual(hashlib.sha256(source).hexdigest(), report["source_sha256"])
        self.assertEqual(hashlib.sha256(checks).hexdigest(), report["checks_sha256"])

    def test_explicit_delimiter_encoding_bom_and_configurable_mapping_fields(self):
        source = "label;value\nµ;1,20\n".encode("cp1252")
        checks = b"\xef\xbb\xbf" + checks_bytes([(2, 2, "1,20", "mark-a")], ("row", "col", "raw", "mark"))
        report = AUDIT(source, checks, hashlib.sha256(source).hexdigest(), delimiter=";",
                       source_encoding="cp1252", fields=("row", "col", "raw"))
        self.assertEqual("pass", report["status"])
        tsv = "﻿label\tvalue\n甲\t0\n".encode("utf-8")
        self.assertEqual("pass", audit(tsv, [(2, 1, "甲"), (2, 2, "0")], delimiter="\t")["status"])

    def test_invalid_checks_cannot_silently_pass(self):
        invalid = [b"", checks_bytes([]), b"source_record,source_column,source_raw,source_raw\n",
                   b"source_record,source_column\n2,1\n", checks_bytes([(2, 1)]),
                   checks_bytes([(2, 1, "1", "extra")])]
        for data in invalid:
            with self.subTest(data=data), self.assertRaises((ValueError, csv.Error)):
                AUDIT(b"value\n1\n", data, hashlib.sha256(b"value\n1\n").hexdigest())
        for record, column in [(0, 1), (-1, 1), ("02", 1), ("true", 1), (2, "1.0")]:
            with self.subTest(record=record, column=column), self.assertRaises(ValueError):
                audit(b"value\n1\n", [(record, column, "1")])

    def test_malformed_source_and_mapping_are_input_errors(self):
        with self.assertRaises(csv.Error):
            audit(b'value\n"unterminated', [(2, 1, "x")])
        with self.assertRaises(csv.Error):
            AUDIT(b"value\n1\n", b'source_record,source_column,source_raw\n2,1,"unterminated', "0" * 64)
        with self.assertRaises(UnicodeError):
            audit(b"value\n\xff\n", [(2, 1, "x")])


class CommandTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix=".synthetic-cell-audit-", dir=ROOT)
        self.addCleanup(self.temp.cleanup)
        self.directory = Path(self.temp.name)
        self.source = self.directory / "source.csv"
        self.checks = self.directory / "checks.csv"
        self.source.write_bytes(b"id,value\nA,1.50\n")
        self.checks.write_bytes(checks_bytes([(2, 2, "1.50")]))

    def command(self, *extra):
        return [sys.executable, "-I", "-X", "utf8", "-B", str(HELPER), str(self.source),
                str(self.checks), "--source-sha256", hashlib.sha256(self.source.read_bytes()).hexdigest(), *extra]

    def invoke(self, *extra):
        completed = subprocess.run(self.command(*extra), cwd=ROOT, capture_output=True,
                                   text=True, encoding="utf-8", timeout=15, check=False)
        return completed.returncode, json.loads(completed.stdout)

    def test_cli_pass_mismatch_and_input_error_codes_are_distinct(self):
        code, report = self.invoke()
        self.assertEqual((0, "pass"), (code, report["status"]))
        self.checks.write_bytes(checks_bytes([(2, 2, "1.5")]))
        code, report = self.invoke()
        self.assertEqual((1, "fail"), (code, report["status"]))
        self.checks.write_bytes(b"bad-header\n")
        code, report = self.invoke()
        self.assertEqual((2, "input_error"), (code, report["status"]))

    def test_cli_uses_configured_columns_and_source_dialect(self):
        self.source.write_bytes(b"id;value\nA;1,50\n")
        self.checks.write_bytes(checks_bytes([(2, 2, "1,50")], ("row", "col", "raw")))
        code, report = self.invoke("--delimiter", ";", "--record-field", "row",
                                   "--column-field", "col", "--raw-field", "raw")
        self.assertEqual((0, "pass"), (code, report["status"]))

    def test_cli_is_read_only_on_success_and_failure(self):
        before = {p.name: p.read_bytes() for p in self.directory.iterdir()}
        self.assertEqual(0, self.invoke()[0])
        self.assertEqual(1, self.invoke("--source-sha256", "0" * 64)[0])
        self.assertEqual(before, {p.name: p.read_bytes() for p in self.directory.iterdir()})

    def test_cli_rejects_bad_options_unreadable_inputs_and_oversize(self):
        cases = [("--delimiter", "::"), ("--source-sha256", "not-a-hash"),
                 ("--source-encoding", "unknown-codec"), ("--record-field", "source_raw"),
                 ("--max-bytes", "0"), ("--max-bytes", "1")]
        for args in cases:
            with self.subTest(args=args):
                code, report = self.invoke(*args)
                self.assertEqual((2, "input_error"), (code, report["status"]))
        self.checks.unlink()
        code, report = self.invoke()
        self.assertEqual((2, "input_error"), (code, report["status"]))

    def test_cli_per_input_byte_limit_boundary(self):
        limit = max(self.source.stat().st_size, self.checks.stat().st_size)
        self.assertEqual(0, self.invoke("--max-bytes", str(limit))[0])
        self.assertEqual(2, self.invoke("--max-bytes", str(limit - 1))[0])


if __name__ == "__main__":
    unittest.main()
