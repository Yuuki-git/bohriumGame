"""Synthetic-only tests for the protocol-neutral comparison core."""

import copy
from pathlib import Path
import sys
import unittest

# Support the documented direct-file invocation from any working directory.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from reference.compare_reviews import compare_reviews


class CompareReviewsTests(unittest.TestCase):
    def setUp(self):
        # Synthetic in-memory identifiers only; these are not research records.
        self.payload = {
            "task_id": "SYNTHETIC-TASK",
            "record_ids": ["SYNTH-03", "SYNTH-01", "SYNTH-02", "SYNTH-04"],
            "reviewers": [
                {
                    "reviewer_id": "SYNTHETIC-REVIEWER-B",
                    "decisions": [
                        {"record_id": "SYNTH-03", "decision": "exclude", "rationale": "synthetic reason B"},
                        {"record_id": "SYNTH-02", "decision": "uncertain"},
                        {"record_id": "SYNTH-01", "decision": "include"},
                    ],
                },
                {
                    "reviewer_id": "SYNTHETIC-REVIEWER-A",
                    "decisions": [
                        {"record_id": "SYNTH-01", "decision": "include", "rationale": "synthetic reason A"},
                        {"record_id": "SYNTH-03", "decision": "include"},
                    ],
                },
            ],
        }

    def test_reports_all_four_outcomes_and_canonical_order(self):
        result = compare_reviews(self.payload)
        self.assertEqual(result["reviewer_ids"], ["SYNTHETIC-REVIEWER-A", "SYNTHETIC-REVIEWER-B"])
        self.assertEqual(
            [item["record_id"] for item in result["items"]],
            ["SYNTH-01", "SYNTH-02", "SYNTH-03", "SYNTH-04"],
        )
        self.assertEqual(
            [item["status"] for item in result["items"]],
            ["agreement", "missing_review", "disagreement", "unreviewed_by_both"],
        )
        self.assertEqual(
            result["summary"],
            {
                "agreement": 1,
                "disagreement": 1,
                "missing_review": 1,
                "unreviewed_by_both": 1,
            },
        )
        self.assertNotIn("final_decision", result)

    def test_rationales_are_preserved_without_adjudication(self):
        result = compare_reviews(self.payload)
        by_id = {item["record_id"]: item for item in result["items"]}
        self.assertEqual(
            by_id["SYNTH-01"]["reviews"]["SYNTHETIC-REVIEWER-A"]["rationale"],
            "synthetic reason A",
        )
        self.assertEqual(
            by_id["SYNTH-03"]["reviews"]["SYNTHETIC-REVIEWER-B"]["decision"],
            "exclude",
        )
        self.assertIsNone(by_id["SYNTH-04"]["reviews"]["SYNTHETIC-REVIEWER-A"])

    def test_result_does_not_mutate_input(self):
        original = copy.deepcopy(self.payload)
        compare_reviews(self.payload)
        self.assertEqual(self.payload, original)

    def test_output_is_independent_of_reviewer_and_decision_order(self):
        forward = compare_reviews(self.payload)
        reordered = copy.deepcopy(self.payload)
        reordered["reviewers"].reverse()
        for reviewer in reordered["reviewers"]:
            reviewer["decisions"].reverse()
        self.assertEqual(compare_reviews(reordered), forward)

    def test_rejects_wrong_number_of_reviewers(self):
        invalid = copy.deepcopy(self.payload)
        invalid["reviewers"].pop()
        with self.assertRaisesRegex(ValueError, "exactly two"):
            compare_reviews(invalid)

    def test_rejects_duplicate_reviewer_aliases(self):
        invalid = copy.deepcopy(self.payload)
        invalid["reviewers"][1]["reviewer_id"] = invalid["reviewers"][0]["reviewer_id"]
        with self.assertRaisesRegex(ValueError, "distinct"):
            compare_reviews(invalid)

    def test_rejects_duplicate_and_unknown_record_ids(self):
        duplicate = copy.deepcopy(self.payload)
        duplicate["record_ids"].append("SYNTH-01")
        with self.assertRaisesRegex(ValueError, "duplicate record ID"):
            compare_reviews(duplicate)

        unknown = copy.deepcopy(self.payload)
        unknown["reviewers"][0]["decisions"].append(
            {"record_id": "SYNTH-99", "decision": "include"}
        )
        with self.assertRaisesRegex(ValueError, "not in record_ids"):
            compare_reviews(unknown)

    def test_rejects_duplicate_decision_for_one_reviewer(self):
        invalid = copy.deepcopy(self.payload)
        invalid["reviewers"][0]["decisions"].append(
            {"record_id": "SYNTH-01", "decision": "exclude"}
        )
        with self.assertRaisesRegex(ValueError, "duplicate decision"):
            compare_reviews(invalid)

    def test_rejects_invalid_decision_and_rationale_type(self):
        invalid_choice = copy.deepcopy(self.payload)
        invalid_choice["reviewers"][0]["decisions"][0]["decision"] = "maybe"
        with self.assertRaisesRegex(ValueError, "must be one of"):
            compare_reviews(invalid_choice)

        invalid_choice_type = copy.deepcopy(self.payload)
        invalid_choice_type["reviewers"][0]["decisions"][0]["decision"] = []
        with self.assertRaisesRegex(ValueError, "must be one of"):
            compare_reviews(invalid_choice_type)

        invalid_rationale = copy.deepcopy(self.payload)
        invalid_rationale["reviewers"][0]["decisions"][0]["rationale"] = 7
        with self.assertRaisesRegex(ValueError, "rationale must be a string"):
            compare_reviews(invalid_rationale)

    def test_rejects_unknown_fields_and_malformed_payload(self):
        extra = copy.deepcopy(self.payload)
        extra["unreviewed_behavior"] = "auto-resolve"
        with self.assertRaisesRegex(ValueError, "unknown field"):
            compare_reviews(extra)

        mixed_keys = copy.deepcopy(self.payload)
        mixed_keys[7] = "unexpected integer key"
        mixed_keys["other"] = "unexpected string key"
        with self.assertRaisesRegex(ValueError, "unknown field"):
            compare_reviews(mixed_keys)

        with self.assertRaisesRegex(ValueError, "must be a mapping"):
            compare_reviews(None)

    def test_empty_record_universe_is_valid_and_empty(self):
        empty = {
            "task_id": "SYNTHETIC-EMPTY",
            "record_ids": [],
            "reviewers": [
                {"reviewer_id": "SYNTHETIC-A", "decisions": []},
                {"reviewer_id": "SYNTHETIC-B", "decisions": []},
            ],
        }
        result = compare_reviews(empty)
        self.assertEqual(result["items"], [])
        self.assertEqual(sum(result["summary"].values()), 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
