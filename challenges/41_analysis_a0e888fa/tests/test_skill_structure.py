#!/usr/bin/env python3
"""Structural checks for the workorder-bound cleaning workflow."""
from __future__ import annotations

import sys

sys.dont_write_bytecode = True

from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]


class CleaningSkillTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.skill = (ROOT / "SKILL.md").read_text(encoding="utf-8")
        cls.ledger = (ROOT / "references" / "cleaning-ledger.md").read_text(encoding="utf-8")
        cls.submission = (ROOT / "SUBMISSION.md").read_text(encoding="utf-8")

    def test_frontmatter_and_runtime_contract(self):
        self.assertTrue(self.skill.startswith("---\nname: workorder-bound-data-cleaning-audit\n"))
        self.assertIn("\ndescription:", self.skill[:1800])
        self.assertIn("entire `output_contract`", self.skill)
        self.assertIn("actual `case_id`", self.skill)
        self.assertIn("/app/work", self.skill)
        self.assertIn("/app/output/result.json", self.skill)
        for rel in ("scripts/scan_table_faults.py", "scripts/audit_cleaning.py"):
            p = ROOT / rel
            self.assertTrue(p.is_file(), f"Missing {rel}")
            self.assertIn("sys.dont_write_bytecode = True", p.read_text(encoding="utf-8"))

    def test_no_raw_data_inference_or_imputation(self):
        for phrase in ("published aggregate tables", "not raw experiments", "Do not infer population distributions", "Do not impute missing or invalid source values"):
            self.assertIn(phrase, self.skill)

    def test_per_metric_workorder_rules_and_lineage(self):
        for phrase in ("per-metric unit/QC rules", "explicit workorder", "raw token", "field-specific rule"):
            self.assertIn(phrase, self.skill)
        self.assertIn("Per-metric rules", self.ledger)
        self.assertIn("Stable source row ID", self.ledger)

    def test_no_gold_file_assumption_or_benchmark_claim(self):
        self.assertIn("There is no guaranteed `quality-gold.md`", self.skill)
        self.assertIn("`quality-gold.md`", self.submission)
        url_file = ROOT / "GITHUB_URL.txt"
        self.assertTrue(url_file.is_file())
        lines = [line.strip() for line in url_file.read_text(encoding="utf-8").splitlines() if line.strip()]
        self.assertTrue(lines[0].startswith("https://github.com/Yuuki-git/bohriumGame/tree/new/challenges/"))
        self.assertEqual(lines[1], "SKILL.md")


if __name__ == "__main__":
    unittest.main(verbosity=2)
