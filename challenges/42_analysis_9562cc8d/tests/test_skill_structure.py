#!/usr/bin/env python3
"""Structural tests for the reproducible visualization workflow only."""
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]


class VisualizationSkillTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.skill = (ROOT / "SKILL.md").read_text(encoding="utf-8")
        cls.ledger = (ROOT / "references" / "visualization-ledger.md").read_text(encoding="utf-8")
        cls.submission = (ROOT / "SUBMISSION.md").read_text(encoding="utf-8")

    def test_frontmatter_and_actual_contract(self):
        self.assertTrue(self.skill.startswith("---\nname: evidence-aligned-scientific-visualization\n"))
        self.assertIn("\ndescription:", self.skill[:1800])
        self.assertIn("complete actual `output_contract`", self.skill)
        self.assertIn("Preserve exact `case_id`", self.skill)
        for heading in ("## Workflow", "## Validation checklist", "## Failure modes"):
            self.assertIn(heading, self.skill)

    def test_chart_form_and_data_encodings_are_explicit(self):
        for phrase in ("Choose chart form", "Do not use a dual y-axis", "fixed category-to-color mapping", "Do not invent observations"):
            self.assertIn(phrase.lower(), self.skill.lower())
        self.assertIn("Data-to-encoding map", self.ledger)

    def test_uncertainty_exports_and_visual_qa_are_distinct(self):
        for phrase in ("Do not silently substitute one for another", "reopen/parse the exported file", "If visual inspection is unavailable", "not visually inspected"):
            self.assertIn(phrase.lower(), self.skill.lower())
        self.assertIn("Inspected at final size?", self.ledger)

    def test_no_performance_claim(self):
        self.assertIn("未运行官方固定案例", self.submission)
        self.assertIn("不声称图件正确率", self.submission)
        url_file = ROOT / "GITHUB_URL.txt"
        self.assertTrue(url_file.is_file())
        lines = [line.strip() for line in url_file.read_text(encoding="utf-8").splitlines() if line.strip()]
        self.assertTrue(lines[0].startswith("https://github.com/Yuuki-git/bohriumGame/tree/new/challenges/"))
        self.assertEqual(lines[1], "SKILL.md")


if __name__ == "__main__":
    unittest.main(verbosity=2)
