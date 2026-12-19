#!/usr/bin/env python3
"""Structural checks for the reusable Skill only; contains no official case answers."""
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]


class SkillStructureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.skill = (ROOT / "SKILL.md").read_text(encoding="utf-8")
        cls.worksheet = (ROOT / "references" / "screening-ledger.md").read_text(encoding="utf-8")
        cls.submission = (ROOT / "SUBMISSION.md").read_text(encoding="utf-8")

    def test_frontmatter_and_invocation_scope(self):
        self.assertTrue(self.skill.startswith("---\nname: evidence-grounded-literature-screening\n"))
        self.assertIn("\ndescription:", self.skill[:1800])
        self.assertIn("## Workflow", self.skill)
        self.assertIn("## Validation", self.skill)
        self.assertIn("## Failure modes", self.skill)
        self.assertIn("not for live database searching", self.skill[:1200])

    def test_preserves_contract_and_partial_result_requirements(self):
        for phrase in ("entire** `output_contract`", "`/app/work`", "honest partial result", "`/app/output/result.json`"):
            self.assertIn(phrase, self.skill)

    def test_disposition_and_priority_are_separate(self):
        self.assertIn("directly relevant", self.skill)
        self.assertIn("indirectly useful", self.skill)
        self.assertIn("unresolved", self.skill)
        self.assertIn("Prioritize only after screening", self.skill)
        self.assertIn("do not invent weights", self.skill)

    def test_missing_evidence_is_not_exclusion_and_limits_are_explicit(self):
        self.assertIn("Missing evidence is not negative evidence", self.skill)
        self.assertIn("no relevant literature existing", self.skill)
        self.assertIn("global recall", self.skill)
        self.assertIn("output schema", self.worksheet)

    def test_submission_makes_no_benchmark_claim(self):
        self.assertIn("未运行官方固定案例", self.submission)
        self.assertIn("没有质量、效率或平台得分主张", self.submission)
        url_file = ROOT / "GITHUB_URL.txt"
        self.assertTrue(url_file.is_file())
        lines = [line.strip() for line in url_file.read_text(encoding="utf-8").splitlines() if line.strip()]
        self.assertTrue(lines[0].startswith("https://github.com/Yuuki-git/bohriumGame/tree/new/challenges/"))
        self.assertEqual(lines[1], "SKILL.md")


if __name__ == "__main__":
    unittest.main(verbosity=2)
