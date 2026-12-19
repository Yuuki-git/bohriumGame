#!/usr/bin/env python3
"""Synthetic-only tests for local ledger helpers; no case records or reviewer decisions."""
from pathlib import Path
import importlib.util
import unittest

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("ledger_tool", ROOT / "scripts" / "ledger_tool.py")
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class LedgerToolTests(unittest.TestCase):
    def test_blank_templates_pass_package_preflight(self):
        result = MODULE.preflight(ROOT)
        self.assertTrue(result["ok"], result["errors"])
        self.assertEqual(result["errors"], [])

    def test_exact_normalized_doi_only_suggests_manual_review(self):
        records = [
            {"record_id": "SYN-A", "doi": "https://doi.org/10.5555/Demo.1", "title": "first source title"},
            {"record_id": "SYN-B", "raw_doi": " DOI: 10.5555/demo.1 ", "title": "different provider title"},
        ]
        result = MODULE.dedup_suggestions(records)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["match_basis"], "exact_normalized_doi")
        self.assertEqual(result[0]["decision"], "candidate_for_human_review")
        self.assertEqual(len(records), 2)

    def test_conflicting_dois_block_title_fallback(self):
        records = [
            {"record_id": "SYN-A", "doi": "10.5555/alpha", "title": "same synthetic title", "author": "A Person", "year": 2024},
            {"record_id": "SYN-B", "doi": "10.5555/beta", "title": "same synthetic title", "author": "A Person", "year": 2024},
        ]
        self.assertEqual(MODULE.dedup_suggestions(records), [])

    def test_fallback_requires_exact_normalized_title_lead_author_and_year(self):
        records = [
            {"record_id": "SYN-A", "title": "Synthetic Study", "author": "A Person", "year": 2024},
            {"record_id": "SYN-B", "title": "synthetic study!", "authors": ["A Person"], "year": "2024-05-01"},
            {"record_id": "SYN-C", "title": "Synthetic Study", "author": "A Person", "year": 2025},
        ]
        result = MODULE.dedup_suggestions(records)
        self.assertEqual([item["record_ids"] for item in result], [["SYN-A", "SYN-B"]])

    def test_duplicate_record_id_rejected(self):
        with self.assertRaisesRegex(ValueError, "unique"):
            MODULE.dedup_suggestions([{"record_id": "SYN-A"}, {"record_id": "SYN-A"}])

    def test_count_reconciliation_keeps_null_as_unknown(self):
        result = MODULE.reconcile_counts({"identified": None, "imported": None, "import_failures": 0})
        self.assertTrue(result["ok"])
        self.assertTrue(result["unknown_equations"])

    def test_count_reconciliation_detects_mismatch_and_bool_is_invalid(self):
        mismatch = MODULE.reconcile_counts({"identified": 5, "imported": 2, "import_failures": 1})
        self.assertFalse(mismatch["ok"])
        self.assertIn("does not reconcile", mismatch["errors"][0]["error"])
        invalid = MODULE.reconcile_counts({"identified": True, "imported": 1, "import_failures": 0})
        self.assertFalse(invalid["ok"])
        self.assertIn("nonnegative integers", invalid["errors"][0]["error"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
