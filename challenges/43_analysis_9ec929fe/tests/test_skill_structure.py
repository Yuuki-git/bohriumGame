#!/usr/bin/env python3
"""Static synthetic package checks; never loads or answers an official case."""
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]


class ReproducibleRunSkillTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.skill = (ROOT / "SKILL.md").read_text(encoding="utf-8")
        cls.ledger = (ROOT / "references" / "reproducibility-ledger.md").read_text(encoding="utf-8")
        cls.submission = (ROOT / "SUBMISSION.md").read_text(encoding="utf-8")

    def test_frontmatter_and_runtime_contract(self):
        self.assertTrue(self.skill.startswith("---\nname: reproducible-research-code-run\n"))
        self.assertIn("\ndescription:", self.skill[:1800])
        for required in (
            "every item under `/input`",
            "complete `output_contract`",
            "Preserve the original `case_id` exactly",
            "`/app/work`",
            "`/app/output/result.json`",
            "save an honest partial result early",
        ):
            self.assertIn(required, self.skill)

    def test_execution_trace_and_no_network_or_install(self):
        for required in (
            "PYTHONDONTWRITEBYTECODE=1 python -u -B",
            "exact command",
            "return code",
            "stdout and stderr",
            "exact versions",
            "random seed",
            "Do not access external networks, fetch data, or install dependencies",
        ):
            self.assertIn(required.lower(), self.skill.lower())

    def test_run_success_is_distinct_from_validation(self):
        for required in (
            "A zero process return code is only evidence",
            "independently recompute",
            "reopened/parsed",
            "visual inspection",
            "original inputs/database files were not changed",
        ):
            self.assertIn(required.lower(), self.skill.lower())
        self.assertIn("visual artifact inspected?", self.ledger.lower())

    def test_dataset_appendix_is_a_notice_not_an_answer_source(self):
        for required in (
            "Concrete (1,030 records)",
            "Iris (150; explicitly the `bezdek` source variant)",
            "Wine (178)",
            "No case values, expected answers, or official test outputs are embedded here",
            "Make no claim that Lin approved",
        ):
            self.assertIn(required, self.skill)
        self.assertIn("do not assume filenames or values", self.ledger.lower())

    def test_submission_discloses_test_scope_and_no_performance_claim(self):
        self.assertIn("synthetic/static checks", self.submission)
        self.assertIn("No official case run", self.submission)
        url_file = ROOT / "GITHUB_URL.txt"
        self.assertTrue(url_file.is_file())
        lines = [line.strip() for line in url_file.read_text(encoding="utf-8").splitlines() if line.strip()]
        self.assertTrue(lines[0].startswith("https://github.com/Yuuki-git/bohriumGame/tree/new/challenges/"))
        self.assertEqual(lines[1], "SKILL.md")
        self.assertFalse((ROOT / "result.json").exists())


if __name__ == "__main__":
    unittest.main(verbosity=2)
