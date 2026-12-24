#!/usr/bin/env python3
"""Structural checks for bounded experimental result interpretation skill."""
from __future__ import annotations

import sys

sys.dont_write_bytecode = True

from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]


class ResultInterpretationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.skill = (ROOT / "SKILL.md").read_text(encoding="utf-8")
        cls.ledger = (ROOT / "references" / "result-interpretation-ledger.md").read_text(encoding="utf-8")
        cls.submission = (ROOT / "SUBMISSION.md").read_text(encoding="utf-8")

    def test_frontmatter_contract_and_result_sections(self):
        self.assertTrue(self.skill.startswith("---\nname: evidence-grounded-experimental-result-interpretation\n"))
        self.assertIn("\ndescription:", self.skill[:1800])
        for heading in ("## Runtime contract", "## Workflow", "## Validation checklist", "## Failure modes"):
            self.assertIn(heading, self.skill)
        for phrase in ("exact `case_id`", "full `output_contract`", "/app/work", "/app/output/result.json", "screen_experiment.py", "audit_interpretation.py"):
            self.assertIn(phrase, self.skill)
        for rel in ("scripts/screen_experiment.py", "scripts/audit_interpretation.py"):
            p = ROOT / rel
            self.assertTrue(p.is_file(), f"Missing {rel}")
            self.assertIn("sys.dont_write_bytecode = True", p.read_text(encoding="utf-8"))

    def test_source_provenance_and_anomaly_thresholds(self):
        for phrase in ("197 raw bending traces", "5-split/2-estimator Iris", "Cefixime", "do not invent a numeric cutoff"):
            self.assertIn(phrase.lower(), self.skill.lower())
        self.assertIn("Supporting evidence", self.ledger)
        self.assertIn("Contrary/missing evidence", self.ledger)

    def test_causal_and_replicate_claims_are_bounded(self):
        self.assertIn("does not establish mechanism or causation", self.skill)
        self.assertIn("not wet-lab replicates", self.skill)
        self.assertIn("proposed", self.skill)
        self.assertIn("未运行官方固定案例", self.submission)
        url_file = ROOT / "GITHUB_URL.txt"
        self.assertTrue(url_file.is_file())
        lines = [line.strip() for line in url_file.read_text(encoding="utf-8").splitlines() if line.strip()]
        self.assertTrue(lines[0].startswith("https://github.com/Yuuki-git/bohriumGame/tree/new/challenges/"))
        self.assertEqual(lines[1], "SKILL.md")


if __name__ == "__main__":
    unittest.main(verbosity=2)
