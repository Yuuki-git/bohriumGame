"""Text-only package checks; no runtime case files or external sources are read."""
import csv
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class SkillStructureTests(unittest.TestCase):
    def test_skill_states_runtime_contract_and_stage_boundary(self):
        skill = (ROOT / "SKILL.md").read_text(encoding="utf-8")
        for required in (
            "output_contract", "case_id", "/input", "/app/work", "/app/output/result.json",
            "human-only", "adjudication", "title/abstract", "global recall",
            "full-text quality appraisal", "data extraction", "statistical analysis", "manuscript writing",
            "version", "audit", "count",
        ):
            self.assertIn(required, skill)

    def test_submission_discloses_finite_scope_and_unrun_harness(self):
        text = (ROOT / "SUBMISSION.md").read_text(encoding="utf-8").lower()
        self.assertIn("finite sources", text)
        self.assertIn("does not claim global recall", text)
        self.assertIn("no live search", text)
        self.assertIn("platform-harness success", text)
        self.assertIn("pythondontwritebytecode=1 python -u -b", text)

    def test_csv_templates_have_headers_only_and_no_records(self):
        for path in sorted((ROOT / "templates").glob("*.csv")):
            with path.open("r", encoding="utf-8", newline="") as handle:
                rows = list(csv.reader(handle))
            self.assertEqual(len(rows), 1, path.name)
            self.assertTrue(all(value for value in rows[0]), path.name)

    def test_json_templates_are_blank_scaffolds(self):
        protocol = json.loads((ROOT / "templates" / "protocol.template.json").read_text(encoding="utf-8"))
        self.assertEqual(protocol["status"], "draft")
        self.assertEqual(protocol["version"], "")
        codes = json.loads((ROOT / "templates" / "reason_codes.json").read_text(encoding="utf-8"))
        self.assertTrue(all(row["enabled"] is False for row in codes["codes"]))
        counts = json.loads((ROOT / "templates" / "stage_counts.template.json").read_text(encoding="utf-8"))
        self.assertIsNone(counts["identified"])
        self.assertEqual(counts["per_source"], [])
        self.assertEqual((ROOT / "templates" / "audit_events.txt").read_text(encoding="utf-8"), "")

    def test_no_runtime_case_fixture_files_are_packaged(self):
        files = [path for path in ROOT.rglob("*") if path.is_file()]
        self.assertFalse(any("case.json" in path.name.lower() for path in files))
        self.assertFalse(any(path.name.lower() == "result.json" for path in files))


if __name__ == "__main__":
    unittest.main()
