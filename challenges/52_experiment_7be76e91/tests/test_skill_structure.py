#!/usr/bin/env python3
"""Structural tests for plan comparison guidance; no experiment case data."""
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]


class PlanComparisonTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.skill = (ROOT / "SKILL.md").read_text(encoding="utf-8")
        cls.ledger = (ROOT / "references" / "comparison-ledger.md").read_text(encoding="utf-8")
        cls.submission = (ROOT / "SUBMISSION.md").read_text(encoding="utf-8")

    def test_frontmatter_contract_and_workflow(self):
        self.assertTrue(self.skill.startswith("---\nname: evidence-grounded-experiment-plan-comparison\n"))
        self.assertIn("complete `output_contract`", self.skill)
        self.assertIn("Preserve original `case_id`", self.skill)
        self.assertIn("/app/work", self.skill)
        self.assertIn("/app/output/result.json", self.skill)
        for heading in ("## Workflow", "## Validation checklist", "## Failure modes"):
            self.assertIn(heading, self.skill)

    def test_hard_constraints_are_noncompensatory(self):
        self.assertIn("**Hard constraints are gates", self.skill)
        self.assertIn("do not invent an aggregate score", self.skill)
        self.assertIn("unknowns are not passes", self.skill.lower())

    def test_contracts_and_approvals_are_not_fabricated(self):
        self.assertIn("not actual lab stock", self.skill)
        self.assertIn("approval", self.skill.lower())
        self.assertIn("no experiment or approval is falsely claimed", self.skill)
        self.assertIn("未运行官方固定案例", self.submission)
        url_file = ROOT / "GITHUB_URL.txt"
        self.assertTrue(url_file.is_file())
        lines = [line.strip() for line in url_file.read_text(encoding="utf-8").splitlines() if line.strip()]
        self.assertTrue(lines[0].startswith("https://github.com/Yuuki-git/bohriumGame/tree/new/challenges/"))
        self.assertEqual(lines[1], "SKILL.md")

    def test_comparison_ledger_is_blank_and_auditable(self):
        self.assertIn("Candidate matrix", self.ledger)
        self.assertIn("v1", self.ledger)
        self.assertIn("v2", self.ledger)
        self.assertIn("v3", self.ledger)
        self.assertIn("Organizer planning contracts are prospective", self.ledger)


if __name__ == "__main__":
    unittest.main(verbosity=2)
