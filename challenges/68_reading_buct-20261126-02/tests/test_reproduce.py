#!/usr/bin/env python3
"""Synthetic unit fixtures only; no paper, PDF, OCR corpus, or case answer."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SRC = Path(__file__).resolve().parents[1] / "src"
sys.path.insert(0, str(SRC))

import reproduce  # noqa: E402


class SyntheticPageStateTests(unittest.TestCase):
    """SYNTHETIC page states are logic fixtures, not observations of a paper."""

    def test_synthetic_unreadable_and_not_attempted_are_distinct(self):
        self.assertEqual(
            reproduce.classify_page_status(
                has_layer_text=False, ocr_has_text=False,
                ocr_succeeded_empty=True, any_attempt_failed=False,
            ),
            "unreadable_or_blank_unresolved",
        )
        self.assertEqual(
            reproduce.classify_page_status(
                has_layer_text=False, ocr_has_text=False,
                ocr_succeeded_empty=False, any_attempt_failed=False,
            ),
            "not_attempted",
        )

    def test_synthetic_text_and_failed_attempt_states(self):
        self.assertEqual(
            reproduce.classify_page_status(True, False, False, False),
            "text_layer_text",
        )
        self.assertEqual(
            reproduce.classify_page_status(False, True, False, False),
            "ocr_text",
        )
        self.assertEqual(
            reproduce.classify_page_status(False, False, False, True),
            "assessment_failed",
        )


class SyntheticCoverageTests(unittest.TestCase):
    """SYNTHETIC review records test counting only; none are paper content."""

    def test_missing_review_does_not_turn_unknown_into_zero(self):
        report = reproduce.coverage_report(None)
        self.assertEqual(report["status"], "not_assessed_no_human_review")
        self.assertEqual(report["items"][2]["requested_count"], 5)
        for item in report["items"]:
            self.assertIsNone(item["found_count"])
            self.assertIsNone(item["missing_count"])
            self.assertEqual(item["status"], "not_assessed")

    def test_synthetic_review_counts_only_explicit_items(self):
        review = {
            "reviewed_by": "synthetic-test-reviewer",
            "complete": False,
            "expected_reference_entries": 2,
            "items": [
                {"kind": "title", "index": 1, "status": "found", "pages": [1], "text": "SYNTHETIC title"},
                {"kind": "abstract", "index": 1, "status": "unreadable"},
                {"kind": "section_body", "index": 1, "status": "missing"},
                {"kind": "reference_entry", "index": 1, "status": "found", "pages": [2], "text": "SYNTHETIC reference"},
                {"kind": "reference_entry", "index": 2, "status": "not_attempted"},
            ],
        }
        report = reproduce.coverage_report(review)
        by_kind = {item["kind"]: item for item in report["items"]}
        self.assertEqual(by_kind["title"]["found_count"], 1)
        self.assertEqual(by_kind["abstract"]["unreadable_count"], 1)
        self.assertEqual(by_kind["section_body"]["missing_count"], 1)
        self.assertEqual(by_kind["reference_entry"]["found_count"], 1)
        self.assertEqual(by_kind["reference_entry"]["not_attempted_count"], 1)
        self.assertEqual(by_kind["reference_entry"]["unassessed_count"], 0)

    def test_synthetic_page_count_parser(self):
        fixture = "SYNTHETIC TOOL OUTPUT\nPages:          7\nPage size: 612 x 792 pts"
        self.assertEqual(reproduce.parse_page_count(fixture), 7)
        self.assertIsNone(reproduce.parse_page_count("SYNTHETIC no page count"))


class SyntheticSecurityRegressionTests(unittest.TestCase):
    """SYNTHETIC paths and tool declarations exercise input-safety guards only."""

    def test_external_case_cannot_supply_an_executable_path(self):
        with self.assertRaisesRegex(ValueError, "never executable paths"):
            reproduce.resolve_tools({"tools": {"tesseract": "C:/untrusted/evil.exe"}})

    def test_only_allowlisted_names_are_resolved_from_path(self):
        with mock.patch.object(reproduce.shutil, "which", return_value="C:/installed/pdftotext.exe") as which:
            tools = reproduce.resolve_tools({"tools": ["pdftotext"]})
        self.assertEqual(tools["pdftotext"]["executable"], "C:/installed/pdftotext.exe")
        self.assertEqual(tools["pdftotext"]["source"], "PATH")
        self.assertIsNone(tools["tesseract"]["executable"])
        which.assert_called_once_with("pdftotext")
        with self.assertRaisesRegex(ValueError, "unsupported declared tool name"):
            reproduce.resolve_tools({"tools": ["arbitrary-command"]})

    def test_case_input_paths_must_be_relative_and_contained(self):
        with tempfile.TemporaryDirectory(dir=reproduce.PACKAGE_ROOT) as temp_dir:
            root = Path(temp_dir)
            manifest = root / "case.json"
            pdf = root / "scan.pdf"
            pdf.write_bytes(b"SYNTHETIC PATH TEST ONLY")
            self.assertEqual(reproduce._input_case_path(manifest, "scan.pdf"), pdf.resolve())
            for unsafe in ("../outside.pdf", str(pdf.resolve()), r"C:\outside.pdf", "sub/../../outside.pdf"):
                with self.subTest(unsafe=unsafe), self.assertRaises(ValueError):
                    reproduce._input_case_path(manifest, unsafe)

    def test_reparse_component_is_rejected(self):
        with tempfile.TemporaryDirectory(dir=reproduce.PACKAGE_ROOT) as temp_dir:
            root = Path(temp_dir)
            manifest = root / "case.json"
            with mock.patch.object(reproduce, "_is_reparse_point", side_effect=lambda path: path == root / "linked"):
                with self.assertRaisesRegex(ValueError, "symlink/reparse"):
                    reproduce._input_case_path(manifest, "linked/scan.pdf")

    def test_wall_clock_remaining_time_cannot_exceed_tool_timeout(self):
        with mock.patch.object(reproduce.time, "monotonic", return_value=100.0):
            self.assertEqual(reproduce.remaining_timeout(30, 105.0), 5.0)
            self.assertEqual(reproduce.remaining_timeout(3, 105.0), 3.0)
            self.assertEqual(reproduce.remaining_timeout(30, 99.0), 0.0)

    def test_deadline_before_tool_start_prevents_process_launch(self):
        with mock.patch.object(reproduce.time, "monotonic", return_value=500.0), mock.patch.object(reproduce.subprocess, "Popen") as popen:
            result = reproduce._run_to_temp(["synthetic-tool"], 10, 1024, deadline=500.0)
        popen.assert_not_called()
        self.assertFalse(result["process_started"])
        self.assertTrue(result["whole_run_deadline_reached"])
        self.assertEqual(result["effective_timeout_seconds"], 0.0)

    def test_mocked_clock_kills_tool_at_run_deadline(self):
        class FakeProcess:
            killed = False

            def poll(self):
                return -9 if self.killed else None

            def kill(self):
                self.killed = True

            def wait(self):
                return -9

        process = FakeProcess()
        with mock.patch.object(reproduce.time, "monotonic", side_effect=[100.0, 101.0, 105.0, 105.0]):
            with mock.patch.object(reproduce.time, "sleep"):
                with mock.patch.object(reproduce.subprocess, "Popen", return_value=process) as popen:
                    result = reproduce._run_to_temp(["synthetic-tool"], 20, 1024, deadline=105.0)
        popen.assert_called_once()
        self.assertTrue(process.killed)
        self.assertTrue(result["whole_run_deadline_reached"])
        self.assertEqual(result["effective_timeout_seconds"], 5.0)
        self.assertIn("whole-run wall-clock deadline", result["process_error"])

    def test_later_pages_are_explicitly_not_attempted_after_deadline(self):
        records = reproduce.not_attempted_page_records(4, 6, "synthetic deadline reached")
        self.assertEqual([item["page"] for item in records], [4, 5, 6])
        self.assertTrue(all(item["status"] == "not_attempted" for item in records))
        self.assertTrue(all(item["attempts"][0]["status"] == "not_attempted" for item in records))

    def test_case_wall_cap_must_not_exceed_hard_900_second_limit(self):
        with self.assertRaisesRegex(ValueError, "no greater than 900"):
            reproduce._validate_case({"pdf_path": "scan.pdf", "wall_clock_cap_seconds": 900.1})
        self.assertEqual(reproduce._validate_case({"pdf_path": "scan.pdf", "wall_clock_cap_seconds": 12})["wall_clock_cap_seconds"], 12)

    def test_output_reparse_and_out_of_package_targets_are_rejected(self):
        with tempfile.TemporaryDirectory(dir=reproduce.PACKAGE_ROOT) as temp_dir:
            target = Path(temp_dir) / "linked.json"
            with mock.patch.object(reproduce, "_is_reparse_point", side_effect=lambda path: path == target):
                with self.assertRaisesRegex(ValueError, "output file is a symlink/reparse"):
                    reproduce._safe_package_output_path(target)
        outside = Path(reproduce.PACKAGE_ROOT.anchor) / "outside-package" / "result.json"
        with self.assertRaisesRegex(ValueError, "outside the package"):
            reproduce._safe_package_output_path(outside)


if __name__ == "__main__":
    unittest.main(verbosity=2)
