#!/usr/bin/env python3
"""Structural tests for multistep scientific analysis skill; no dataset outputs."""
from __future__ import annotations

import sys

sys.dont_write_bytecode = True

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
        for heading in (
            "## Runtime & Budget Discipline",
            "## Workflow",
            "## Validation",
            "## Failure Modes & 900s Degradation Order",
        ):
            self.assertIn(heading, self.skill)

    def test_scripts_and_checkpoints_are_explicit(self):
        self.assertIn("stage graph", self.skill)
        self.assertIn("profile_case.py", self.skill)
        self.assertIn("audit_analysis_result.py", self.skill)
        self.assertIn("--strict", self.skill)
        self.assertIn("stale downstream stages", self.skill)
        self.assertIn("Last validated checkpoint", self.ledger)
        for rel in ("scripts/profile_case.py", "scripts/audit_analysis_result.py"):
            p = ROOT / rel
            self.assertTrue(p.is_file(), f"Missing script {rel}")
            self.assertIn("sys.dont_write_bytecode = True", p.read_text(encoding="utf-8"))

    def test_aggregates_and_actual_case_identity_are_protected(self):
        self.assertIn("aggregate table", self.skill)
        self.assertIn("exact `case_id`", self.skill)
        self.assertIn("legacy baselines", self.skill)
        self.assertIn("PRAGMA query_only = ON", self.skill)

    def test_no_unverified_legacy_or_performance_claim(self):
        self.assertIn("Concrete/Iris/Wine", self.submission)
        self.assertIn("未运行官方隐藏固定案例", self.submission)
        self.assertIn("不宣称任何平台测评分数", self.submission)
        url_file = ROOT / "GITHUB_URL.txt"
        self.assertTrue(url_file.is_file())
        lines = [line.strip() for line in url_file.read_text(encoding="utf-8").splitlines() if line.strip()]
        self.assertTrue(lines[0].startswith("https://github.com/Yuuki-git/bohriumGame/tree/new/challenges/"))
        self.assertEqual(lines[1], "SKILL.md")


if __name__ == "__main__":
    unittest.main(verbosity=2)
