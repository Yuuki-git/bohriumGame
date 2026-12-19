"""Offline synthetic policy tests; bytes and scalar values are not case evidence."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

PACKAGE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PACKAGE))

from library_repair_policy import (  # noqa: E402
    classify_operation_readback,
    classify_search_state,
    expected_document_count_state,
    hard_filters_match,
    restore_is_safe,
    sha256_bytes,
    stable_operation_key,
)


class HardFilterTests(unittest.TestCase):
    def test_all_constraints_must_match(self):
        observed = {"project_code": "SYN-1", "year": 2024, "batch": "B2"}
        filters = [
            {"field": "project_code", "operator": "eq", "value": "SYN-1"},
            {"field": "year", "operator": "gte", "value": 2023},
            {"field": "batch", "operator": "in", "value": ["B1", "B2"]},
        ]
        self.assertTrue(hard_filters_match(observed, filters))
        filters.append({"field": "year", "operator": "lte", "value": 2022})
        self.assertFalse(hard_filters_match(observed, filters))

    def test_missing_null_and_coercion_fail_closed(self):
        self.assertFalse(hard_filters_match({}, [{"field": "year", "operator": "eq", "value": 2024}]))
        self.assertFalse(hard_filters_match({"year": None}, [{"field": "year", "operator": "eq", "value": 2024}]))
        self.assertFalse(hard_filters_match({"year": "2024"}, [{"field": "year", "operator": "eq", "value": 2024}]))
        self.assertFalse(hard_filters_match({"flag": True}, [{"field": "flag", "operator": "eq", "value": 1}]))

    def test_nonfinite_numeric_values_fail_closed(self):
        nonfinite = (float("nan"), float("inf"), float("-inf"))
        for operator in ("gte", "lte"):
            for value in nonfinite:
                self.assertFalse(hard_filters_match({"year": value}, [{"field": "year", "operator": operator, "value": 1}]))
                self.assertFalse(hard_filters_match({"year": 1}, [{"field": "year", "operator": operator, "value": value}]))

    def test_unknown_operator_is_an_error(self):
        with self.assertRaises(ValueError):
            hard_filters_match({"year": 2024}, [{"field": "year", "operator": "approx", "value": 2024}])


class SearchStateTests(unittest.TestCase):
    def classify(self, **overrides):
        values = {
            "in_scope": True,
            "permission": "allowed",
            "index_state": "available",
            "query_state": "complete",
            "coverage_complete": True,
            "candidate_count": 0,
        }
        values.update(overrides)
        return classify_search_state(**values)

    def test_empty_requires_complete_coverage(self):
        self.assertEqual(self.classify(), "empty")
        self.assertEqual(self.classify(coverage_complete=False), "partial")
        self.assertEqual(self.classify(query_state="partial"), "partial")
        self.assertEqual(self.classify(candidate_count=None), "partial")

    def test_access_and_scope_states_are_distinct(self):
        self.assertEqual(self.classify(permission="denied"), "inaccessible")
        self.assertEqual(self.classify(permission="unknown"), "permission_unknown")
        self.assertEqual(self.classify(in_scope=False), "out_of_scope")

    def test_index_and_query_failures_are_not_empty(self):
        self.assertEqual(self.classify(index_state="not_indexed"), "not_indexed_confirmed")
        self.assertEqual(self.classify(index_state="unavailable"), "index_unavailable")
        self.assertEqual(self.classify(index_state="unknown"), "index_state_unknown")
        self.assertEqual(self.classify(query_state="failed"), "retrieval_failed")
        self.assertEqual(self.classify(query_state="not_attempted"), "not_attempted")


class RepairSafetyTests(unittest.TestCase):
    def test_nine_document_count_is_a_reconciliation_not_a_fill_rule(self):
        self.assertEqual(expected_document_count_state(9), "count_matches_workorder")
        self.assertEqual(expected_document_count_state(8), "count_mismatch")
        self.assertEqual(expected_document_count_state(None), "count_unknown")
        with self.assertRaises(ValueError):
            expected_document_count_state(-1)

    def test_hash_and_readback_classification(self):
        before = sha256_bytes(b"synthetic-before")
        after = sha256_bytes(b"synthetic-after")
        unrelated = sha256_bytes(b"synthetic-concurrent")
        self.assertEqual(classify_operation_readback(current_hash=before, before_hash=before, expected_after_hash=after, readback_complete=True), "not_applied")
        self.assertEqual(classify_operation_readback(current_hash=after, before_hash=before, expected_after_hash=after, readback_complete=True), "applied_and_verified")
        self.assertEqual(classify_operation_readback(current_hash=unrelated, before_hash=before, expected_after_hash=after, readback_complete=True), "conflict")
        self.assertEqual(classify_operation_readback(current_hash=None, before_hash=before, expected_after_hash=after, readback_complete=False), "unknown")
        self.assertEqual(classify_operation_readback(current_hash=before, before_hash=before, expected_after_hash=before, readback_complete=True), "verified_noop")

    def test_restore_requires_owned_exact_postimage(self):
        post = sha256_bytes(b"synthetic-postimage")
        other = sha256_bytes(b"synthetic-other")
        self.assertTrue(restore_is_safe(current_hash=post, recorded_post_hash=post, operation_owned_and_verified=True))
        self.assertFalse(restore_is_safe(current_hash=other, recorded_post_hash=post, operation_owned_and_verified=True))
        self.assertFalse(restore_is_safe(current_hash=post, recorded_post_hash=post, operation_owned_and_verified=False))
        self.assertFalse(restore_is_safe(current_hash=None, recorded_post_hash=post, operation_owned_and_verified=True))

    def test_operation_key_is_stable_and_scoped(self):
        args = {"case_id": "SYN-CASE", "run_id": "RUN-1", "action": "set_metadata", "target_locator": "local:syn-1", "source_sha256": "abc"}
        first = stable_operation_key(**args)
        self.assertEqual(first, stable_operation_key(**args))
        changed = dict(args, target_locator="local:syn-2")
        self.assertNotEqual(first, stable_operation_key(**changed))
        with self.assertRaises(ValueError):
            stable_operation_key(case_id="", run_id="RUN-1", action="x", target_locator="y")


if __name__ == "__main__":
    unittest.main(verbosity=2)
