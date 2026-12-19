#!/usr/bin/env python3
"""Structural tests for reusable review guidance; no paper results are included."""
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]


class QualityReviewSkillTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.skill = (ROOT / "SKILL.md").read_text(encoding="utf-8")
        cls.worksheet = (ROOT / "references" / "quality-review-worksheet.md").read_text(encoding="utf-8")
        cls.submission = (ROOT / "SUBMISSION.md").read_text(encoding="utf-8")

    def test_frontmatter_and_scope_boundaries(self):
        self.assertTrue(self.skill.startswith("---\nname: evidence-anchored-study-quality-review\n"))
        self.assertIn("\ndescription:", self.skill[:1800])
        self.assertIn("raw-data reanalysis", self.skill[:1200])
        self.assertIn("## Workflow", self.skill)
        self.assertIn("## Validation", self.skill)
        self.assertIn("## Failure modes", self.skill)

    def test_design_appropriate_instrument_and_no_invented_score(self):
        self.assertIn("Do not assume one checklist fits every design", self.skill)
        self.assertIn("do not invent weights or thresholds", self.skill)
        self.assertIn("Never combine domains into a total", self.skill)

    def test_evidence_and_unknowns_are_distinguished(self):
        for phrase in ("not reported / insufficient evidence", "no concern observed in inspected text", "not applicable", "Do not invent page numbers"):
            self.assertIn(phrase, self.skill)
        self.assertIn("A blank cell means unknown/not checked", self.worksheet)

    def test_actual_contract_and_partial_output_are_required(self):
        for phrase in ("complete `output_contract`", "`case_id`", "`/app/work`", "honest partial result", "`/app/output/result.json`"):
            self.assertIn(phrase, self.skill)

    def test_synthetic_example_and_no_benchmark_claim(self):
        self.assertIn("synthetic illustration only", self.skill)
        self.assertIn("未运行官方固定案例", self.submission)
        self.assertIn("没有质量、效率或平台得分主张", self.submission)
        url_file = ROOT / "GITHUB_URL.txt"
        self.assertTrue(url_file.is_file())
        lines = [line.strip() for line in url_file.read_text(encoding="utf-8").splitlines() if line.strip()]
        self.assertTrue(lines[0].startswith("https://github.com/Yuuki-git/bohriumGame/tree/new/challenges/"))
        self.assertEqual(lines[1], "SKILL.md")


if __name__ == "__main__":
    unittest.main(verbosity=2)
