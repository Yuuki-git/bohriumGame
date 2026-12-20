#!/usr/bin/env python3
"""Synthetic-only structural tests for the systematic-review Skill package."""
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]


class SystematicReviewSkillTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.skill = (ROOT / "SKILL.md").read_text(encoding="utf-8")
        cls.submission = (ROOT / "SUBMISSION.md").read_text(encoding="utf-8")
        cls.ledger = (ROOT / "references" / "review-ledger.md").read_text(encoding="utf-8")

    def test_frontmatter_and_core_workflow(self):
        self.assertTrue(self.skill.startswith("---\nname: auditable-systematic-review-workflow\n"))
        self.assertIn("\ndescription:", self.skill[:2200])
        for section in ("## Runtime contract", "## Workflow", "## Validation", "## Failure modes"):
            self.assertIn(section, self.skill)

    def test_actual_case_contract_checkpoint_and_identity(self):
        for required in (
            "`/input/case.json`", "`/input/task.md`", "Recursively enumerate every item",
            "exact `case_id`", "entire actual `output_contract`", "/app/work", "/app/output/result.json",
        ):
            self.assertIn(required, self.skill)

    def test_search_and_protocol_separate_planning_from_execution(self):
        for required in (
            "prospective protocol", "database/platform", "exact query string",
            "prospective, unexecuted", "Do not infer a search was run",
            "language/date filter planned", "protocol amendment",
        ):
            self.assertIn(required, self.skill)

    def test_two_stage_screening_reasons_and_appraisal_are_auditable(self):
        for required in (
            "Record-level/title-abstract stage", "Full-text stage",
            "primary exclusion reason", "reviewer identities/roles", "not independent",
            "design-appropriate appraisal", "not assessable", "exact evidence locator",
        ):
            self.assertIn(required, self.skill)
        self.assertIn("Deduplication, record-level, and full-text screening ledger", self.ledger)
        self.assertIn("criterion-coded reason", self.ledger)
        self.assertIn("Design-appropriate appraisal", self.ledger)

    def test_bounded_evidence_conflicts_gaps_and_stop_states(self):
        for required in (
            "finite supplied packet is not a global search", "never “first” or “novel”",
            "bounded proposal", "conflicting evidence", "not searched/not accessible",
            "complete_within_declared_scope", "last completed stage",
        ):
            self.assertIn(required, self.skill)

    def test_synthetic_example_only_and_no_claimed_benchmark(self):
        self.assertIn("Minimal invocation example (synthetic only)", self.skill)
        self.assertIn("no official fixed case was run", self.submission.lower())
        self.assertIn("no measured comparison", self.submission)
        url_file = ROOT / "GITHUB_URL.txt"
        self.assertTrue(url_file.is_file())
        lines = [line.strip() for line in url_file.read_text(encoding="utf-8").splitlines() if line.strip()]
        self.assertTrue(lines[0].startswith("https://github.com/Yuuki-git/bohriumGame/tree/new/challenges/"))
        self.assertEqual(lines[1], "SKILL.md")


if __name__ == "__main__":
    unittest.main(verbosity=2)
