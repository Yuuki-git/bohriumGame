#!/usr/bin/env python3
"""Structural checks for cross-site workflow guidance; no sites are invoked."""
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]


class CrossSiteSkillTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.skill = (ROOT / "SKILL.md").read_text(encoding="utf-8")
        cls.trace = (ROOT / "references" / "workflow-trace-template.md").read_text(encoding="utf-8")
        cls.submission = (ROOT / "SUBMISSION.md").read_text(encoding="utf-8")

    def test_frontmatter_contract_and_safety_sections(self):
        self.assertTrue(self.skill.startswith("---\nname: bounded-cross-site-research-workflow\n"))
        self.assertIn("actual `case_id` and complete `output_contract`", self.skill)
        self.assertIn("actual `case_id`", self.skill)
        self.assertIn("/app/work", self.skill)
        self.assertIn("/app/output/result.json", self.skill)
        for heading in ("## Workflow", "## Validation checklist", "## Failure modes"):
            self.assertIn(heading, self.skill)

    def test_permissions_state_and_recovery(self):
        for phrase in ("permission", "idempotency key", "last validated checkpoint", "actual contract permits"):
            self.assertIn(phrase.lower(), self.skill.lower())
        self.assertIn("Before/after state", self.trace)
        self.assertIn("do not fill planned actions as completed", self.trace.lower())

    def test_no_claim_of_unobserved_actions(self):
        self.assertIn("Do not infer a URL, API", self.skill)
        self.assertIn("does not itself establish", self.skill)
        self.assertIn("未运行官方案例", self.submission)
        self.assertFalse((ROOT / "GITHUB_URL.txt").exists())


if __name__ == "__main__":
    unittest.main(verbosity=2)
