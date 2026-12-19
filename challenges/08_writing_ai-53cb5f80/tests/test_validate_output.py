#!/usr/bin/env python3
"""Synthetic structural tests; no case manuscript or reference decisions."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.validate_output import validate_payload


class ValidateOutputTests(unittest.TestCase):
    def setUp(self):
        self.expected_ids = ["SYNTH-A", "SYNTH-B"]
        self.valid = {
            "case_id": "SYNTH-CASE",
            "result": {
                "candidate_judgments": [
                    {"candidate_id": "SYNTH-A", "verdict": "应修改"},
                    {"candidate_id": "SYNTH-B", "verdict": "应保留"},
                ]
            },
            "evidence": [],
            "status": "complete",
            "uncertainties": [],
        }

    def check(self, payload, expected_ids=None):
        return validate_payload(
            payload,
            expected_case="SYNTH-CASE",
            expected_ids=expected_ids or self.expected_ids,
            items_path="result.candidate_judgments",
        )

    def test_valid_synthetic_structure(self):
        self.assertEqual(self.check(self.valid), [])

    def test_missing_outer_key_is_reported(self):
        payload = dict(self.valid)
        del payload["evidence"]
        self.assertTrue(any("evidence" in error for error in self.check(payload)))

    def test_duplicate_or_missing_candidate_is_reported(self):
        payload = dict(self.valid)
        payload["result"] = {
            "candidate_judgments": [
                {"candidate_id": "SYNTH-A", "verdict": "应保留"},
                {"candidate_id": "SYNTH-A", "verdict": "应保留"},
            ]
        }
        errors = self.check(payload)
        self.assertTrue(any("duplicate IDs" in error for error in errors))
        self.assertTrue(any("coverage mismatch" in error for error in errors))

    def test_invalid_binary_value_is_reported(self):
        payload = dict(self.valid)
        payload["result"] = {
            "candidate_judgments": [
                {"candidate_id": "SYNTH-A", "verdict": "undecided"},
                {"candidate_id": "SYNTH-B", "verdict": "应保留"},
            ]
        }
        self.assertTrue(any("invalid 'verdict'" in error for error in self.check(payload)))

    def test_wrong_case_is_reported(self):
        payload = dict(self.valid)
        payload["case_id"] = "OTHER-CASE"
        self.assertTrue(any("case_id mismatch" in error for error in self.check(payload)))

    def test_duplicate_expected_ids_are_reported(self):
        errors = self.check(self.valid, expected_ids=["SYNTH-A", "SYNTH-A"])
        self.assertTrue(any("expected-ID inventory contains duplicates" in error for error in errors))


if __name__ == "__main__":
    unittest.main(verbosity=2)
