"""Synthetic-only package structure checks; no case or literature fixtures."""
import csv
import importlib.util
import io
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("package_preflight", ROOT / "preflight.py")
preflight = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(preflight)


class PackageStructureTests(unittest.TestCase):
    def test_package_preflight_passes_without_case_inputs(self):
        self.assertEqual(preflight.check_package(), [])

    def test_ledger_is_header_only_and_has_provenance_fields(self):
        path = ROOT / "templates" / "search-ledger.csv"
        rows = list(csv.reader(io.StringIO(path.read_text(encoding="utf-8"))))
        self.assertEqual(len(rows), 1)
        header = rows[0]
        self.assertEqual(len(header), len(set(header)))
        for required in (
            "query_text_exact",
            "query_execution_state",
            "response_locator",
            "source_record_id_raw",
            "record_locator",
            "decision",
            "rationale_and_evidence_locator",
            "uncertainty_conflict_or_missingness",
            "coverage_gap_or_omission",
            "recovery_action_and_result",
        ):
            self.assertIn(required, header)

    def test_skill_preserves_runtime_contract_and_scope_guards(self):
        text = (ROOT / "SKILL.md").read_text(encoding="utf-8").casefold()
        for phrase in (
            "every actual item beneath `/input`",
            "entire actual `output_contract`",
            "exact `case_id`",
            "`/app/work`",
            "`/app/output/result.json`",
            "zero-result response",
            "human review",
            "citation counts",
            "synthetic fixtures",
        ):
            self.assertIn(phrase.casefold(), text)

    def test_submission_discloses_structural_test_limits(self):
        text = (ROOT / "SUBMISSION.md").read_text(encoding="utf-8").casefold()
        self.assertIn("no formal case result", text)
        self.assertIn("no live database search is implied", text)
        self.assertIn("structure only", text)


if __name__ == "__main__":
    unittest.main()
