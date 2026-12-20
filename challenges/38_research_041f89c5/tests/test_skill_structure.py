#!/usr/bin/env python3
"""Structural checks for topic-assessment guidance; no research case answers."""
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]


class TopicAssessmentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.skill = (ROOT / "SKILL.md").read_text(encoding="utf-8")
        cls.matrix = (ROOT / "references" / "topic-assessment-ledger.md").read_text(encoding="utf-8")
        cls.submission = (ROOT / "SUBMISSION.md").read_text(encoding="utf-8")

    def test_frontmatter_and_scope(self):
        self.assertTrue(self.skill.startswith("---\nname: evidence-bounded-research-topic-assessment\n"))
        self.assertIn("\ndescription:", self.skill[:1800])
        self.assertIn("not for proving global novelty", self.skill[:1200])
        self.assertIn("## Workflow", self.skill)
        self.assertIn("## Validation checklist", self.skill)
        self.assertIn("## Failure modes", self.skill)

    def test_real_contract_and_input_identity_are_mandatory(self):
        for phrase in ("every supplied proposal", "complete `output_contract`", "exact `case_id`", "`/app/work`", "honest partial result"):
            self.assertIn(phrase, self.skill)

    def test_novelty_types_and_scope_limits(self):
        for phrase in ("method/mechanism", "application transfer", "not proof that no prior work exists"):
            self.assertIn(phrase, self.skill)
        self.assertIn("global originality", self.skill)

    def test_feasibility_is_evidence_bound(self):
        self.assertIn("dependency graph", self.skill)
        self.assertIn("assumption", self.skill)
        self.assertIn("do not invent durations, probabilities, budgets", self.skill)
        self.assertIn("Feasibility dependencies", self.matrix)

    def test_submission_has_no_performance_claim_or_github_link(self):
        self.assertIn("未运行官方固定案例", self.submission)
        self.assertIn("无质量、效率、创新或平台得分主张", self.submission)
        url_file = ROOT / "GITHUB_URL.txt"
        self.assertTrue(url_file.is_file())
        lines = [line.strip() for line in url_file.read_text(encoding="utf-8").splitlines() if line.strip()]
        self.assertTrue(lines[0].startswith("https://github.com/Yuuki-git/bohriumGame/tree/new/challenges/"))
        self.assertEqual(lines[1], "SKILL.md")


if __name__ == "__main__":
    unittest.main(verbosity=2)
