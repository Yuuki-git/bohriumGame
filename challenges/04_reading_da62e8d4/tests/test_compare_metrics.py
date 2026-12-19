#!/usr/bin/env python3
"""Synthetic-only unit tests for the metric arithmetic helper."""

import copy
import importlib.util
import math
from pathlib import Path
import unittest


PACKAGE_ROOT = Path(__file__).resolve().parents[1]
MODULE_PATH = PACKAGE_ROOT / "scripts" / "compare_metrics.py"
SPEC = importlib.util.spec_from_file_location("compare_metrics", MODULE_PATH)
compare_metrics = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(compare_metrics)


class CompareMetricsTests(unittest.TestCase):
    def setUp(self):
        # Synthetic fixture only; these are not challenge candidates or results.
        self.document = {
            "case_id": "synthetic-only-self-test",
            "method_ids": ["synthetic_candidate_one", "synthetic_candidate_two"],
            "tolerance_plan": {
                "declared_before_run": True,
                "declared_at": "synthetic fixture only",
                "evidence": "synthetic fixture only",
                "metrics": {
                    "synthetic_metric": {
                        "abs_tolerance": 0.5,
                        "rel_tolerance": 0.01,
                    }
                },
            },
            "reference_metrics": {
                "synthetic_metric": {
                    "value": 10.0,
                    "unit": "synthetic-unit",
                    "source_anchor": "synthetic fixture only",
                }
            },
            "observations": {
                "synthetic_candidate_one": {"synthetic_metric": 10.4},
                "synthetic_candidate_two": {"synthetic_metric": 10.7},
            },
        }

    def test_inclusive_combined_tolerance_and_per_method_decisions(self):
        result = compare_metrics.compare_document(self.document)
        metric = result["metrics"]["synthetic_metric"]
        self.assertAlmostEqual(metric["methods"]["synthetic_candidate_one"]["allowed_error"], 0.6)
        self.assertEqual(
            metric["methods"]["synthetic_candidate_one"]["decision"],
            "within_predeclared_tolerance",
        )
        self.assertEqual(
            metric["methods"]["synthetic_candidate_two"]["decision"],
            "outside_predeclared_tolerance",
        )
        self.assertFalse(result["all_methods_within_tolerance"])
        self.assertFalse(result["source_anchors_independently_verified"])

    def test_large_integer_difference_is_not_rounded_away(self):
        document = copy.deepcopy(self.document)
        document["tolerance_plan"]["metrics"]["synthetic_metric"] = {
            "abs_tolerance": 0,
            "rel_tolerance": 0,
        }
        document["reference_metrics"]["synthetic_metric"]["value"] = 9007199254740992
        document["observations"]["synthetic_candidate_one"]["synthetic_metric"] = 9007199254740993
        document["observations"]["synthetic_candidate_two"]["synthetic_metric"] = 9007199254740992

        result = compare_metrics.compare_document(document)
        method = result["metrics"]["synthetic_metric"]["methods"]["synthetic_candidate_one"]
        self.assertEqual(method["signed_difference"], 1)
        self.assertEqual(method["decision"], "outside_predeclared_tolerance")

    def test_tolerance_must_be_declared_before_run(self):
        document = copy.deepcopy(self.document)
        document["tolerance_plan"]["declared_before_run"] = False
        with self.assertRaises(compare_metrics.InputError):
            compare_metrics.compare_document(document)

    def test_each_method_must_supply_exact_metric_set(self):
        document = copy.deepcopy(self.document)
        document["observations"]["synthetic_candidate_two"] = {}
        with self.assertRaises(compare_metrics.InputError):
            compare_metrics.compare_document(document)

    def test_boolean_is_not_a_numeric_measurement(self):
        document = copy.deepcopy(self.document)
        document["observations"]["synthetic_candidate_one"]["synthetic_metric"] = True
        with self.assertRaises(compare_metrics.InputError):
            compare_metrics.compare_document(document)

    def test_non_finite_measurement_is_rejected(self):
        document = copy.deepcopy(self.document)
        document["observations"]["synthetic_candidate_one"]["synthetic_metric"] = math.inf
        with self.assertRaises(compare_metrics.InputError):
            compare_metrics.compare_document(document)

    def test_duplicate_json_keys_are_rejected(self):
        with self.assertRaises(compare_metrics.InputError):
            compare_metrics.parse_json_text('{"case_id":"synthetic","case_id":"duplicate"}')


if __name__ == "__main__":
    unittest.main(verbosity=2)
