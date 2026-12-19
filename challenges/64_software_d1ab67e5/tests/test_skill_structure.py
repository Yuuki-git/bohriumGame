#!/usr/bin/env python3
"""Structural tests only; no scientific software is invoked."""
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]


class SoftwareOperationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.skill=(ROOT/"SKILL.md").read_text(encoding="utf-8")
        cls.ledger=(ROOT/"references"/"operation-ledger.md").read_text(encoding="utf-8")
        cls.submission=(ROOT/"SUBMISSION.md").read_text(encoding="utf-8")

    def test_contract_first_and_boundaries(self):
        self.assertTrue(self.skill.startswith("---\nname: verifiable-scientific-software-operation\n"))
        self.assertIn("Preserve the exact `case_id` and complete actual `output_contract`", self.skill)
        self.assertIn("## Runtime contract", self.skill)
        self.assertIn("do not bypass", self.skill.lower())
        for heading in ("## Workflow", "## Validation checklist", "## Failure modes"):
            self.assertIn(heading, self.skill)

    def test_observed_actions_and_artifact_validation(self):
        self.assertIn("exact permitted command/API/UI operation", self.skill)
        self.assertIn("reopened by an independent reader", self.skill)
        self.assertIn("planned actions are not reported complete", self.skill)
        self.assertIn("Actual stdout/stderr/status", self.ledger)

    def test_no_fabricated_execution_or_performance_claims(self):
        self.assertIn("No software operation was performed here", self.skill)
        self.assertIn("未声称已跑通", self.submission)
        self.assertFalse((ROOT / "GITHUB_URL.txt").exists())


if __name__=="__main__": unittest.main(verbosity=2)
