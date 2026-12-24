#!/usr/bin/env python3
"""Structural checks for statistical-analysis skill; no case outputs."""
from __future__ import annotations

import sys

sys.dont_write_bytecode = True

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
        for heading in (
            "## Runtime & Budget Discipline",
            "## Workflow",
            "## Validation",
            "## Failure Modes & 900s Degradation Order",
        ):
            self.assertIn(heading, self.skill)
        for phrase in ("actual `output_contract`", "exact `case_id`", "`/app/work`", "inspect_stats_case.py", "stat_checks.py", "audit_stats_result.py"):
            self.assertIn(phrase, self.skill)

    def test_scripts_disable_bytecode(self):
        for rel in ("scripts/inspect_stats_case.py", "scripts/stat_checks.py", "scripts/audit_stats_result.py"):
            p = ROOT / rel
            self.assertTrue(p.is_file(), f"Missing {rel}")
            self.assertIn("sys.dont_write_bytecode = True", p.read_text(encoding="utf-8"))

    def test_design_assumptions_and_effect_size_boundaries(self):
        for phrase in ("unit of observation", "paired", "clustered", "sentinel codes", "do not treat measurements as independent"):
            self.assertIn(phrase, self.skill)
        for phrase in ("effect size matched to design", "confidence interval", "not effect magnitude", "Do not turn a non-significant result into evidence of equivalence"):
            self.assertIn(phrase, self.skill)
        self.assertIn("Analysis population and target scope", self.ledger)

    def test_no_performance_claim_and_github_url(self):
        self.assertIn("未运行官方固定案例", self.submission)
        self.assertIn("无准确率、效率或平台分数主张", self.submission)
        url_file = ROOT / "GITHUB_URL.txt"
        self.assertTrue(url_file.is_file())
        lines = [line.strip() for line in url_file.read_text(encoding="utf-8").splitlines() if line.strip()]
        self.assertTrue(lines[0].startswith("https://github.com/Yuuki-git/bohriumGame/tree/new/challenges/"))
        self.assertEqual(lines[1], "SKILL.md")


if __name__ == "__main__":
    unittest.main(verbosity=2)
