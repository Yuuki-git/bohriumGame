#!/usr/bin/env python3
"""Synthetic regression tests for ledger shape checks; no challenge records."""

import csv
import sys
import tempfile
import unittest
from pathlib import Path

PACKAGE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PACKAGE / "scripts"))
from check_ledger import REQUIRED_COLUMNS, validate_ledger  # noqa: E402


def row(**changes):
    item = {column: "" for column in REQUIRED_COLUMNS}
    item.update({
        "question_id": "synthetic-Q",
        "question_language": "pt",
        "question_exact": "Synthetic question text",
        "question_counterpart_language": "en",
        "question_counterpart_exact": "Synthetic counterpart text",
        "counterpart_provenance": "synthetic fixture, not case data",
        "work_id": "synthetic-work",
        "view_id": "synthetic-view",
        "source_locator": "synthetic://source/view",
        "source_or_publisher_as_shown": "synthetic fixture",
        "doi_printed": "not stated",
        "version_as_shown": "not stated",
        "author_attribution_as_shown": "not stated",
        "translator_attribution_as_shown": "not applicable",
        "body_class": "original_full_body",
        "body_language": "pt",
        "body_language_confidence": "high",
        "abstract_language": "not observed",
        "content_present": "synthetic body fixture",
        "body_passage_exact": "",
        "body_passage_language": "",
        "body_passage_locator": "",
        "evidence_view_type": "original_full_body",
        "evidence_alignment": "supported_by_full_body",
        "relevance_decision": "synthetic structural pass",
        "duplicate_of_view_id": "",
        "duplicate_comparison_method": "",
        "limitations_or_conflicts": "synthetic only; no scientific evidence",
    })
    item.update(changes)
    return item


class LedgerCheckerTests(unittest.TestCase):
    def check_rows(self, rows):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "ledger.csv"
            with path.open("w", encoding="utf-8", newline="") as handle:
                writer = csv.DictWriter(handle, fieldnames=sorted(REQUIRED_COLUMNS))
                writer.writeheader()
                writer.writerows(rows)
            return validate_ledger(path)

    def test_header_only_template_is_valid(self):
        template = PACKAGE / "templates" / "bilingual-evidence-ledger.csv"
        self.assertEqual(validate_ledger(template), [])

    def test_cross_language_row_is_valid(self):
        self.assertEqual(self.check_rows([row()]), [])

    def test_abstract_cannot_support_full_body(self):
        errors = self.check_rows([row(
            body_class="english_abstract_only",
            body_language="not observed",
            abstract_language="en",
            evidence_view_type="abstract",
            evidence_alignment="supported_by_full_body",
        )])
        self.assertTrue(any("abstract-only evidence cannot support" in error for error in errors))

    def test_exact_duplicate_requires_same_work_and_target(self):
        original = row(view_id="synthetic-original")
        duplicate = row(
            view_id="synthetic-duplicate",
            source_locator="synthetic://source/duplicate",
            body_class="exact_duplicate",
            evidence_view_type="exact_duplicate",
            duplicate_of_view_id="synthetic-original",
            duplicate_comparison_method="synthetic byte-equality fixture",
        )
        self.assertEqual(self.check_rows([original, duplicate]), [])

    def test_duplicate_cannot_point_to_missing_view(self):
        duplicate = row(
            body_class="exact_duplicate",
            evidence_view_type="exact_duplicate",
            duplicate_of_view_id="absent-view",
            duplicate_comparison_method="synthetic comparison",
        )
        errors = self.check_rows([duplicate])
        self.assertTrue(any("not represented in ledger" in error for error in errors))

    def test_question_languages_must_be_different(self):
        errors = self.check_rows([row(question_counterpart_language="pt")])
        self.assertTrue(any("must differ" in error for error in errors))


if __name__ == "__main__":
    unittest.main(verbosity=2)
