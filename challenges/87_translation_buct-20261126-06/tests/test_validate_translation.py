#!/usr/bin/env python3
"""Synthetic-only tests for the local translation-review validator."""
from __future__ import annotations

import copy
import importlib.util
import unittest
from pathlib import Path

PACKAGE_ROOT = Path(__file__).resolve().parents[1]
MODULE_PATH = PACKAGE_ROOT / "src" / "validate_translation.py"
SPEC = importlib.util.spec_from_file_location("validate_translation", MODULE_PATH)
validate_translation = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(validate_translation)


class TranslationValidatorTests(unittest.TestCase):
    def setUp(self) -> None:
        # Synthetic fixture only; never an organizer passage or result.
        self.document = {
            "schema_version": "local-translation-review-input/1.0",
            "case_id": {"synthetic": "id"},
            "output_contract": {
                "nested": {"keep": ["all", "synthetic", "fields"]},
                "required": ["synthetic-field"],
            },
            "source_text": "A benchmark uses attention and a token.",
            "chinese_translation": "一个基准使用注意力和一个词元。",
            "back_translation": "A benchmark uses attention and a token.",
            "glossary": {
                "benchmark": "基准",
                "attention": "注意力",
                "token": "词元",
            },
            "review_records": [
                {
                    "observed_difference": "Synthetic review note: placeholder semantic difference.",
                    "proposed_correction": "Synthetic proposed correction placeholder.",
                    "source_span": {"start": 2, "end": 11, "quote": "benchmark"},
                    "back_translation_span": {"start": 2, "end": 11, "quote": "benchmark"},
                    "chinese_translation_span": {"start": 2, "end": 4, "quote": "基准"},
                }
            ],
        }

    def test_validates_spans_and_preserves_source_and_opaque_contract(self) -> None:
        report = validate_translation.validate_document(self.document)
        self.assertEqual(report["status"], "ready_for_human_review")
        self.assertEqual(report["source_text"], self.document["source_text"])
        self.assertTrue(report["source_text_preserved_verbatim"])
        self.assertEqual(report["case_id"], self.document["case_id"])
        self.assertEqual(report["output_contract"], self.document["output_contract"])
        self.assertEqual(report["review_records"], self.document["review_records"])
        self.assertFalse(report["review_record_semantics_independently_verified"])
        self.assertEqual(report["semantic_assessment"], "not_performed_human_review_required")

    def test_glossary_occurrence_counts_are_checked_without_semantic_claim(self) -> None:
        report = validate_translation.validate_document(self.document)
        self.assertTrue(all(item["check"] == "target_occurrence_count_sufficient" for item in report["glossary_checks"]))
        self.assertFalse(any(item["semantic_consistency_verified"] for item in report["glossary_checks"]))

    def test_missing_glossary_target_is_flagged_without_semantic_claim(self) -> None:
        document = copy.deepcopy(self.document)
        document["chinese_translation"] = "一个基准使用某机制和一个词元。"
        record = document["review_records"][0]
        record["chinese_translation_span"] = None
        report = validate_translation.validate_document(document)
        self.assertEqual(report["status"], "invalid_local_input")
        self.assertTrue(any(error["code"] == "glossary_target_occurrence_shortfall_in_chinese_translation" for error in report["validation_errors"]))

    def test_glossary_occurrence_shortfall_is_flagged(self) -> None:
        document = copy.deepcopy(self.document)
        document["source_text"] = "Attention matters. Attention shifts."
        document["chinese_translation"] = "注意力很重要，相关机制会变化。"
        document["review_records"] = []
        report = validate_translation.validate_document(document)
        self.assertEqual(report["status"], "invalid_local_input")
        attention = next(item for item in report["glossary_checks"] if item["source_term"] == "attention")
        self.assertEqual(attention["source_occurrences"], 2)
        self.assertEqual(attention["target_literal_occurrences_in_chinese"], 1)
        self.assertEqual(attention["check"], "target_occurrence_count_shortfall")

    def test_mismatched_quote_is_rejected(self) -> None:
        document = copy.deepcopy(self.document)
        document["review_records"][0]["source_span"]["quote"] = "wrong"
        report = validate_translation.validate_document(document)
        self.assertEqual(report["status"], "invalid_local_input")
        self.assertTrue(any(error["code"] == "span_quote_mismatch" for error in report["validation_errors"]))

    def test_empty_template_is_blocked_and_does_not_claim_no_differences(self) -> None:
        template = {
            "case_id": None,
            "output_contract": None,
            "source_text": "",
            "chinese_translation": "",
            "back_translation": "",
            "glossary": {"attention": "注意力", "token": "词元", "benchmark": "基准"},
            "review_records": [],
        }
        report = validate_translation.validate_document(template)
        self.assertEqual(report["status"], "blocked_incomplete_input")
        self.assertEqual(report["review_records"], [])
        self.assertIsNone(report["case_id"])
        self.assertIsNone(report["output_contract"])
        self.assertEqual(report["semantic_assessment"], "not_performed_human_review_required")

    def test_duplicate_json_keys_are_rejected(self) -> None:
        with self.assertRaises(validate_translation.InputError):
            validate_translation.parse_json_text('{"source_text":"a","source_text":"b"}')

    def test_boolean_offsets_are_not_accepted_as_integers(self) -> None:
        document = copy.deepcopy(self.document)
        document["review_records"][0]["source_span"]["start"] = True
        report = validate_translation.validate_document(document)
        self.assertEqual(report["status"], "invalid_local_input")
        self.assertTrue(any(error["code"] == "span_start_must_be_integer" for error in report["validation_errors"]))


if __name__ == "__main__":
    unittest.main(verbosity=2)
