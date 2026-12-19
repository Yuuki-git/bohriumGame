#!/usr/bin/env python3
"""Structural checks only; no real patents, claims, or legal status are embedded."""
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]


class PatentSearchSkillTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.skill = (ROOT / "SKILL.md").read_text(encoding="utf-8")
        cls.ledger = (ROOT / "references" / "patent-evidence-ledger.md").read_text(encoding="utf-8")
        cls.submission = (ROOT / "SUBMISSION.md").read_text(encoding="utf-8")

    def test_frontmatter_and_boundaries(self):
        self.assertTrue(self.skill.startswith("---\nname: source-bounded-patent-literature-audit\n"))
        self.assertIn("\ndescription:", self.skill[:1800])
        self.assertIn("not for infringement", self.skill[:1200])
        self.assertIn("## Workflow", self.skill)
        self.assertIn("## Failure modes", self.skill)

    def test_identifier_types_and_family_links_are_separate(self):
        for term in ("publication number", "application number", "grant number", "priority number", "simple-family", "extended-family"):
            self.assertIn(term, self.skill)
        self.assertIn("Observed links are not exhaustive families", self.ledger)

    def test_current_status_requires_dated_primary_evidence(self):
        self.assertIn("authorized, dated official register", self.skill)
        self.assertIn("current status is not established", self.skill)
        self.assertIn("current official legal status", self.ledger)

    def test_contract_provenance_authorization_and_limits(self):
        for term in ("complete `output_contract`", "`case_id`", "authorization", "exact query", "response"):
            self.assertIn(term, self.skill)
        self.assertIn("未运行官方固定案例", self.submission)
        self.assertIn("没有准确率、效率或平台分数主张", self.submission)
        url_file = ROOT / "GITHUB_URL.txt"
        self.assertTrue(url_file.is_file())
        lines = [line.strip() for line in url_file.read_text(encoding="utf-8").splitlines() if line.strip()]
        self.assertTrue(lines[0].startswith("https://github.com/Yuuki-git/bohriumGame/tree/new/challenges/"))
        self.assertEqual(lines[1], "SKILL.md")


if __name__ == "__main__":
    unittest.main(verbosity=2)
