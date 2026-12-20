#!/usr/bin/env python3
"""Structural checks for statistical-analysis guidance only; no case outputs."""
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]


class StatisticalSkillTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.skill = (ROOT / "SKILL.md").read_text(encoding="utf-8")
        cls.ledger = (ROOT / "references" / "analysis-ledger.md").read_text(encoding="utf-8")
        cls.submission = (ROOT / "SUBMISSION.md").read_text(encoding="utf-8")

    def test_frontmatter_scope_and_runtime_contract(self):
        self.assertTrue(self.skill.startswith("---\nname: design-aware-statistical-analysis\n"))
        self.assertIn("\ndescription:", self.skill[:1800])
        self.assertIn("not for inventing records", self.skill[:1200])
        for heading in ("## Workflow", "## Validation checklist", "## Failure modes"):
            self.assertIn(heading, self.skill)
        for phrase in ("actual `output_contract`", "exact `case_id`", "`/app/work`", "honest partial output"):
            self.assertIn(phrase, self.skill)

    def test_design_assumptions_and_units_are_explicit(self):
        for phrase in ("unit of observation", "paired", "clustered", "sentinel codes", "do not treat measurements as independent"):
            self.assertIn(phrase, self.skill)
        self.assertIn("Analysis population and target scope", self.ledger)

    def test_effect_size_intervals_and_interpretation_boundaries(self):
        for phrase in ("effect size matched to design", "confidence interval", "not effect magnitude", "Do not turn a non-significant result into evidence of equivalence"):
            self.assertIn(phrase, self.skill)
        self.assertIn("Statistical correctness depends on design", self.skill)

    def test_no_performance_claim_or_github_link(self):
        self.assertIn("未运行官方固定案例", self.submission)
        self.assertIn("无准确率、效率或平台分数主张", self.submission)
        url_file = ROOT / "GITHUB_URL.txt"
        self.assertTrue(url_file.is_file())
        lines = [line.strip() for line in url_file.read_text(encoding="utf-8").splitlines() if line.strip()]
        self.assertTrue(lines[0].startswith("https://github.com/Yuuki-git/bohriumGame/tree/new/challenges/"))
        self.assertEqual(lines[1], "SKILL.md")


if __name__ == "__main__":
    unittest.main(verbosity=2)
