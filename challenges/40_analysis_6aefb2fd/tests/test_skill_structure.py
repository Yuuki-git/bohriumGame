#!/usr/bin/env python3
"""Structural tests for multistep analysis guidance; no dataset outputs."""
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]


class MultistepAnalysisTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.skill = (ROOT / "SKILL.md").read_text(encoding="utf-8")
        cls.ledger = (ROOT / "references" / "stage-ledger.md").read_text(encoding="utf-8")
        cls.submission = (ROOT / "SUBMISSION.md").read_text(encoding="utf-8")

    def test_frontmatter_contract_and_failure_sections(self):
        self.assertTrue(self.skill.startswith("---\nname: auditable-multistep-scientific-analysis\n"))
        self.assertIn("\ndescription:", self.skill[:1800])
        for heading in ("## Runtime contract", "## Workflow", "## Validation checklist", "## Failure modes"):
            self.assertIn(heading, self.skill)

    def test_dependencies_and_checkpoints_are_explicit(self):
        self.assertIn("stage graph", self.skill)
        self.assertIn("stale dependent stage", self.skill)
        self.assertIn("last valid artifact", self.skill)
        self.assertIn("Last validated checkpoint", self.ledger)

    def test_aggregates_and_actual_case_identity_are_protected(self):
        self.assertIn("aggregate table", self.skill)
        self.assertIn("actual `case_id`", self.skill)
        self.assertIn("Actual inputs supersede generic labels", self.skill)
        self.assertIn("legacy baseline", self.skill)

    def test_no_unverified_legacy_or_performance_claim(self):
        self.assertIn("Concrete/Iris/Wine", self.submission)
        self.assertIn("未运行官方固定案例", self.submission)
        self.assertIn("无质量、效率或平台得分主张", self.submission)
        url_file = ROOT / "GITHUB_URL.txt"
        self.assertTrue(url_file.is_file())
        lines = [line.strip() for line in url_file.read_text(encoding="utf-8").splitlines() if line.strip()]
        self.assertTrue(lines[0].startswith("https://github.com/Yuuki-git/bohriumGame/tree/new/challenges/"))
        self.assertEqual(lines[1], "SKILL.md")


if __name__ == "__main__":
    unittest.main(verbosity=2)
