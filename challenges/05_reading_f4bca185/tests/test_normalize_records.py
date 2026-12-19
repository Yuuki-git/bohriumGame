#!/usr/bin/env python3
"""Synthetic-only unit tests for normalize_records.py."""
from __future__ import annotations

import copy
import importlib.util
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("normalize_records", ROOT / "scripts" / "normalize_records.py")
assert SPEC is not None and SPEC.loader is not None
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


def rules():
    return json.loads((ROOT / "examples" / "synthetic_rules.json").read_text(encoding="utf-8"))


def record(row_id, value="1.250", unit="g", *, origin="paper_extraction", source_id="SYNTH-PAPER", locator=None, experiment="E1", sample="S1", replicate="R1", condition=None, fmt="dot_decimal", extra_fields=None):
    locator = locator if locator is not None else {"page": 2, "table": "Synthetic Table 1", "row": "1"}
    condition = condition if condition is not None else {"arm": "synthetic-A"}
    fields = {"Analyte": "Synthetic material A", "Endpoint": "mass", "Value": value, "Unit": unit}
    if extra_fields:
        fields.update(extra_fields)
    return {
        "row_id": row_id,
        "record_origin": origin,
        "source": {"source_id": source_id, "citation": "synthetic only", "locator": locator, "quote": "synthetic quote only"},
        "context": {"experiment_id": experiment, "sample_id": sample, "replicate_id": replicate, "condition": condition},
        "number_format_id": fmt,
        "fields": fields,
    }


class NormalizeSyntheticTests(unittest.TestCase):
    def audit(self, rows, rule_set=None):
        return MODULE.audit({"schema_version": "synthetic-test-only", "records": rows}, rule_set or rules())

    def test_exact_conversion_and_raw_preservation(self):
        row = record("SYN-1", "1.250", "g")
        result = self.audit([row])
        out = result["records"][0]
        self.assertEqual(out["normalization"]["value_exact"], "1250")
        self.assertEqual(out["normalization"]["unit"], "mg")
        self.assertEqual(out["normalization"]["raw_value"], "1.250")
        self.assertEqual(out["normalization"]["raw_unit"], "g")
        self.assertEqual(out["input_record"], row)
        self.assertEqual(out["normalization"]["conversion"]["rule_id"], "SYN-U-G-MG-01")
        self.assertEqual(result["case_status"], "partial", "source verification is not faked by the helper")

    def test_region_formats_are_explicit(self):
        comma = record("SYN-DECIMAL", "1,25", "mg", fmt="comma_decimal")
        no_rule = record("SYN-AMBIG", "1,25", "mg", fmt=None)
        result = self.audit([comma, no_rule])
        self.assertEqual(result["records"][0]["normalization"]["value_exact"], "1.25")
        self.assertIsNone(result["records"][1]["normalization"]["value_exact"])
        self.assertIn("unparsed_number", {i["code"] for i in result["records"][1]["issues"]})
        exponent = record("SYN-EXPONENT", "1,25e-2", "mg", fmt="comma_decimal")
        exponent_result = self.audit([exponent])
        self.assertEqual(exponent_result["records"][0]["normalization"]["value_exact"], "0.0125")
        integer_exponent = record("SYN-INT-EXPONENT", "1e-2", "mg", fmt=None)
        integer_exponent_result = self.audit([integer_exponent])
        self.assertEqual(integer_exponent_result["records"][0]["normalization"]["value_exact"], "0.01")

    def test_unknown_unit_stays_pending(self):
        result = self.audit([record("SYN-UNKNOWN-UNIT", "7", "mystery")])
        out = result["records"][0]
        self.assertEqual(out["normalization"]["raw_unit"], "mystery")
        self.assertIsNone(out["normalization"]["value_exact"])
        self.assertIn("unknown_or_ambiguous_unit", {i["code"] for i in out["issues"]})

    def test_missing_value_is_not_imputed(self):
        result = self.audit([record("SYN-MISSING", "", "mg")])
        out = result["records"][0]
        self.assertIsNone(out["normalization"]["value_exact"])
        self.assertEqual(out["normalization"]["status"], "missing")
        self.assertEqual(result["missing_information"][0]["reason"], "blank_in_input")

    def test_header_collision_is_reported(self):
        row = record("SYN-COLLISION", extra_fields={"Value": "1", "Numeric value": "1"})
        result = self.audit([row])
        codes = {issue["code"] for issue in result["records"][0]["issues"]}
        self.assertIn("field_mapping_collision", codes)
        self.assertEqual(result["case_status"], "partial")

    def test_duplicate_extraction_candidate_retains_both_and_origin(self):
        first = record("SYN-PAPER-1", "1", "g", origin="paper_extraction")
        second = record("SYN-ORG-1", "1000", "mg", origin="organizer_augmentation")
        result = self.audit([first, second])
        self.assertEqual(result["record_count_output"], 2)
        self.assertEqual([r["row_id"] for r in result["records"]], ["SYN-PAPER-1", "SYN-ORG-1"])
        self.assertEqual(result["records"][1]["record_origin"], "organizer_augmentation")
        self.assertEqual(result["duplicate_events"][0]["classification"], "duplicate_extraction_candidate")
        self.assertIn("origin_warning", result["duplicate_events"][0])

    def test_conflicting_same_cell_is_not_averaged(self):
        a = record("SYN-CONFLICT-A", "1", "g")
        b = record("SYN-CONFLICT-B", "2", "g")
        result = self.audit([a, b])
        self.assertEqual(result["duplicate_events"][0]["classification"], "same_source_cell_conflict_or_incomparable")
        self.assertEqual([r["normalization"]["value_exact"] for r in result["records"]], ["1000", "2000"])
        self.assertEqual(result["record_count_output"], 2)

    def test_repeated_experiment_is_classified_separately(self):
        a = record("SYN-REP-A", "1", "mg", locator={"page": 2, "table": "Synthetic Table 1", "row": "1"}, replicate="R1")
        b = record("SYN-REP-B", "2", "mg", locator={"page": 2, "table": "Synthetic Table 1", "row": "2"}, replicate="R2")
        result = self.audit([a, b])
        classes = [event["classification"] for event in result["duplicate_events"]]
        self.assertIn("repeated_experiment_candidate", classes)
        self.assertNotIn("duplicate_extraction_candidate", classes)
        self.assertEqual(result["record_count_output"], 2)

    def test_different_conditions_are_never_grouped(self):
        a = record("SYN-COND-A", "1", "mg", condition={"arm": "control"})
        b = record("SYN-COND-B", "1", "mg", condition={"arm": "treated"})
        result = self.audit([a, b])
        self.assertEqual(result["duplicate_events"], [])

    def test_different_sources_are_never_extraction_duplicates(self):
        a = record("SYN-SOURCE-A", "1", "mg", source_id="PAPER-A")
        b = record("SYN-SOURCE-B", "1", "mg", source_id="PAPER-B")
        result = self.audit([a, b])
        self.assertEqual(result["duplicate_events"], [])

    def test_output_is_deterministic(self):
        rows = [record("SYN-DETERMINISTIC", "1,25", "mg", fmt="comma_decimal")]
        self.assertEqual(self.audit(rows), self.audit(rows))

    def test_cli_synthetic_fixture_serializes_utf8_json(self):
        data_path = ROOT / "examples" / "synthetic_input.json"
        rules_path = ROOT / "examples" / "synthetic_rules.json"
        result = MODULE.audit(MODULE.load_json(data_path), MODULE.load_json(rules_path))
        encoded = json.dumps(result, ensure_ascii=False, default=MODULE.json_default)
        reread = json.loads(encoded)
        self.assertEqual(reread["record_count_input"], 2)
        self.assertEqual(reread["record_count_output"], 2)
        self.assertEqual(reread["duplicate_events"][-1]["classification"], "duplicate_extraction_candidate")


if __name__ == "__main__":
    unittest.main(verbosity=2)
