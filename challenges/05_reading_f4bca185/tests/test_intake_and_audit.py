#!/usr/bin/env python3
"""Synthetic-only tests for Ch05 intake_paper_records.py and audit_normalized_result.py."""
from __future__ import annotations

import json
import pathlib
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import intake_paper_records as ipr  # noqa: E402
import audit_normalized_result as anr  # noqa: E402


class PaperNormalizerToolkitTests(unittest.TestCase):
    def _make_case(self, tmp: pathlib.Path) -> pathlib.Path:
        inp = tmp / "input"
        inp.mkdir()
        (inp / "case.json").write_text(json.dumps({
            "case_id": "synth-norm-001",
            "output_contract": {
                "case_id": "synth-norm-001",
                "parse_status": "ok|partial|failed",
                "case_status": "completed|partial|blocked|failed",
                "records": [],
                "pending_review": [],
                "summary": "Brief normalization summary",
            },
        }, indent=2), encoding="utf-8")
        (inp / "task.md").write_text("Normalize extracted rows strictly under explicit unit and region rules.", encoding="utf-8")
        (inp / "extracted.csv").write_text("row_id,value,unit\nR1,1.25,g\nR2,2,50,mg\n", encoding="utf-8")
        return inp

    def test_intake_profiles_csv_and_builds_honest_early_partial(self):
        with tempfile.TemporaryDirectory() as td:
            inp = self._make_case(pathlib.Path(td))
            intake = ipr.inspect_records_case(inp)
            self.assertEqual(intake["parse_status"], "ok")
            self.assertIn("extracted.csv", intake["extracted_tables"])
            self.assertEqual(intake["extracted_tables"]["extracted.csv"][0]["row_count"], 2)
            early = ipr.build_early_partial(intake)
            self.assertEqual(early["case_status"], "partial")

    def test_auditor_enforces_row_preservation_origin_labels_and_zero_placeholders(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = pathlib.Path(td)
            inp = self._make_case(tmp)
            out = tmp / "output"
            out.mkdir()
            intake = ipr.inspect_records_case(inp)
            cleaning_audit = {
                "record_count_input": 2,
                "record_count_output": 2,
                "records": [
                    {"row_id": "R1", "record_origin": "paper_extraction"},
                    {"row_id": "R2", "record_origin": "organizer_augmentation"},
                ],
            }
            good = {
                "case_id": "synth-norm-001",
                "parse_status": "ok",
                "case_status": "partial",
                "records": [
                    {"row_id": "R1", "record_origin": "paper_extraction"},
                    {"row_id": "R2", "record_origin": "organizer_augmentation"},
                ],
                "pending_review": [{"row_id": "R2", "reason": "ambiguous comma decimal"}],
                "summary": "2 rows retained; 1 converted, 1 pending review.",
            }
            rep = anr.audit_normalized_result(intake, good, out, cleaning_audit=cleaning_audit)
            self.assertTrue(rep["passed"], msg=json.dumps(rep, indent=2))

            # Mislabel organizer_augmentation + drop a row + placeholder leak
            bad = {
                "case_id": "synth-norm-001",
                "parse_status": "ok",
                "case_status": "completed",
                "records": [{"row_id": "R2", "record_origin": "paper_extraction"}],
                "pending_review": [],
                "summary": "TBD",
            }
            rep_bad = anr.audit_normalized_result(intake, bad, out, cleaning_audit=cleaning_audit)
            self.assertFalse(rep_bad["passed"])
            joined = json.dumps(rep_bad["errors"])
            self.assertIn("destructive merge/drop forbidden", joined)
            self.assertIn("mislabeled as paper_extraction", joined)
            self.assertIn("placeholder leaks", joined)


if __name__ == "__main__":
    unittest.main(verbosity=2)
