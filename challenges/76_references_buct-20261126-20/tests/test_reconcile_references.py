"""Synthetic-only tests for literal citation reconciliation."""

from __future__ import annotations

import copy
import json
import sys
import unittest
from pathlib import Path

PACKAGE_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PACKAGE_ROOT / "src"))
from reconcile_references import parse_numeric_bracket_span, reconcile  # noqa: E402


def synthetic_input() -> dict:
    return {
        "case_id": "synthetic-case-01",
        "output_contract": {"required": ["summary"], "mode": "synthetic-only"},
        "inventory_status": {"markers": "complete", "bibliography": "complete"},
        "markers": [
            {"span": "[2]", "locator": "synthetic:p1", "ids": ["2"]},
            {"span": "[1, 2]", "locator": "synthetic:p2", "ids": ["1", "2"]},
            {"span": "[2]", "locator": "synthetic:p3", "ids": ["2"]},
        ],
        "bibliography": [
            {"id": "1", "span": "Synthetic bibliography entry one", "locator": "synthetic:b1"},
            {"id": "2", "span": "Synthetic bibliography entry two", "locator": "synthetic:b2"},
            {"id": "3", "span": "Synthetic bibliography entry three", "locator": "synthetic:b3"},
        ],
    }


class ReferenceReconciliationTests(unittest.TestCase):
    def test_parser_accepts_only_exact_simple_bracket_forms(self) -> None:
        self.assertEqual(parse_numeric_bracket_span("[03, 4]"), ["03", "4"])
        self.assertIsNone(parse_numeric_bracket_span("text [3]"))
        self.assertIsNone(parse_numeric_bracket_span("[3-5]"))
        self.assertIsNone(parse_numeric_bracket_span("(3)"))

    def test_preserves_order_duplicate_occurrences_and_repeated_uses(self) -> None:
        result = reconcile(synthetic_input())
        self.assertEqual([item["span"] for item in result["marker_occurrences"]], ["[2]", "[1, 2]", "[2]"])
        self.assertEqual([item["cited_id"] for item in result["citation_uses_in_input_order"]], ["2", "1", "2", "2"])
        repeated = result["repeated_uses"]
        self.assertEqual([item["id"] for item in repeated], ["2"])
        self.assertEqual(repeated[0]["use_count"], 3)
        self.assertEqual(repeated[0]["marker_occurrence_count"], 3)
        self.assertEqual([item["id"] for item in result["uncited_entries"]], ["3"])

    def test_repeated_ids_within_one_marker_remain_separate_uses(self) -> None:
        payload = synthetic_input()
        payload["markers"] = [{"span": "[2, 2]", "ids": ["2", "2"]}]
        result = reconcile(payload)
        self.assertEqual([use["cited_id"] for use in result["citation_uses_in_input_order"]], ["2", "2"])
        self.assertEqual(result["repeated_uses"][0]["use_count"], 2)
        self.assertEqual(result["repeated_uses"][0]["marker_occurrence_count"], 1)

    def test_incomplete_input_does_not_claim_uncited_or_mismatch(self) -> None:
        payload = synthetic_input()
        payload["inventory_status"] = {"markers": "partial", "bibliography": "truncated"}
        payload["markers"] = [{"span": "[9]", "ids": ["9"]}]
        result = reconcile(payload)
        self.assertEqual(result["inventory"]["effective_status"], "truncated")
        self.assertEqual(result["uncited_entries"], [])
        self.assertEqual(len(result["uncited_candidates_not_proven"]), 3)
        self.assertEqual(result["numbering_mismatch_proposals"], [])
        self.assertEqual(result["unresolved_citation_ids"][0]["citation_id"], "9")

    def test_missing_citation_id_generates_review_proposal_only(self) -> None:
        payload = synthetic_input()
        payload["markers"] = [{"span": "[9]", "ids": ["9"]}]
        result = reconcile(payload)
        self.assertEqual(len(result["numbering_mismatch_proposals"]), 1)
        proposal = result["numbering_mismatch_proposals"][0]
        self.assertEqual(proposal["citation_id"], "9")
        self.assertEqual(proposal["unused_bibliography_ids_available_for_review"], ["1", "2", "3"])
        self.assertFalse(proposal["automatic_renumbering_applied"])
        self.assertFalse(result["automatic_renumbering_applied"])
        self.assertEqual([item["id"] for item in result["uncited_entries"]], ["1", "2", "3"])

    def test_unsupported_span_makes_declared_complete_inventory_effectively_partial(self) -> None:
        payload = synthetic_input()
        payload["markers"] = [{"span": "[2-4]", "locator": "synthetic:p1"}]
        result = reconcile(payload)
        self.assertEqual(result["inventory"]["declared_marker_status"], "complete")
        self.assertEqual(result["inventory"]["effective_status"], "partial")
        self.assertFalse(result["inventory"]["complete_inventory"])
        self.assertEqual(result["uncited_entries"], [])
        self.assertEqual(len(result["unresolved_markers"]), 1)

    def test_runtime_context_is_preserved_only_when_supplied(self) -> None:
        payload = synthetic_input()
        original_case = copy.deepcopy(payload["case_id"])
        original_contract = copy.deepcopy(payload["output_contract"])
        result = reconcile(payload)
        self.assertEqual(result["case_id"], original_case)
        self.assertEqual(result["output_contract"], original_contract)

        minimal = synthetic_input()
        del minimal["case_id"]
        del minimal["output_contract"]
        minimal_result = reconcile(minimal)
        self.assertNotIn("case_id", minimal_result)
        self.assertNotIn("output_contract", minimal_result)

    def test_duplicate_bibliography_ids_are_not_collapsed_or_resolved(self) -> None:
        payload = synthetic_input()
        payload["bibliography"].append({"id": "2", "span": "Synthetic duplicate entry"})
        result = reconcile(payload)
        matches = [entry for entry in result["bibliography_entries_in_input_order"] if entry["id"] == "2"]
        self.assertEqual(len(matches), 2)
        self.assertTrue(all(entry["classification"] == "duplicate_bibliography_id_ambiguous" for entry in matches))
        self.assertEqual(result["duplicate_bibliography_ids"][0]["entry_indexes"], [2, 4])

    def test_json_round_trip(self) -> None:
        result = reconcile(synthetic_input())
        self.assertEqual(json.loads(json.dumps(result)), result)

    def test_whitespace_only_identifier_is_rejected(self) -> None:
        payload = synthetic_input()
        payload["bibliography"][0]["id"] = "   "
        with self.assertRaisesRegex(ValueError, "whitespace-only"):
            reconcile(payload)

    def test_output_writer_is_create_only(self) -> None:
        import tempfile
        from reconcile_references import write_new_report
        with tempfile.TemporaryDirectory(prefix="synthetic-reference-reconcile-") as temp:
            output = Path(temp) / "result.json"
            write_new_report(output, '{"synthetic":true}\n')
            self.assertEqual(output.read_text(encoding="utf-8"), '{"synthetic":true}\n')
            with self.assertRaises(FileExistsError):
                write_new_report(output, '{"synthetic":false}\n')
            self.assertEqual(output.read_text(encoding="utf-8"), '{"synthetic":true}\n')


if __name__ == "__main__":
    unittest.main(verbosity=2)
