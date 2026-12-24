#!/usr/bin/env python3
"""Structural tests for annotation curation skill; no case records included."""
from __future__ import annotations

import sys

sys.dont_write_bytecode = True

from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]


class AnnotationSkillTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.skill = (ROOT / "SKILL.md").read_text(encoding="utf-8")
        cls.ledger = (ROOT / "references" / "annotation-ledger.md").read_text(encoding="utf-8")
        cls.submission = (ROOT / "SUBMISSION.md").read_text(encoding="utf-8")

    def test_frontmatter_scope_and_workflow(self):
        self.assertTrue(self.skill.startswith("---\nname: source-linked-reading-annotation-curator\n"))
        self.assertIn("\ndescription:", self.skill[:1800])
        self.assertIn("## Workflow", self.skill)
        self.assertIn("## Validation", self.skill)
        self.assertIn("## Failure modes", self.skill)
        self.assertIn("not for literature search", self.skill[:1200])
        for rel in ("scripts/index_annotations.py", "scripts/audit_annotations.py"):
            p = ROOT / rel
            self.assertTrue(p.is_file(), f"Missing {rel}")
            self.assertIn("sys.dont_write_bytecode = True", p.read_text(encoding="utf-8"))

    def test_annotation_anchor_and_type_color_are_preserved(self):
        for phrase in ("bounding box", "page number", "raw annotation text", "color (raw value", "native PDF annotation"):
            self.assertIn(phrase, self.skill)
        self.assertIn("Raw annotation ledger", self.ledger)

    def test_version_and_ocr_uncertainty_are_explicit(self):
        self.assertIn("Do not relocate the highlight", self.skill)
        self.assertIn("OCR-derived", self.skill)
        self.assertIn("Store raw color only", self.skill)
        self.assertIn("version alignment", self.ledger)

    def test_actual_contract_and_no_benchmark_claim(self):
        self.assertIn("entire actual `output_contract`", self.skill)
        self.assertIn("`case_id`", self.skill)
        self.assertIn("未运行官方固定案例", self.submission)
        url_file = ROOT / "GITHUB_URL.txt"
        self.assertTrue(url_file.is_file())
        lines = [line.strip() for line in url_file.read_text(encoding="utf-8").splitlines() if line.strip()]
        self.assertTrue(lines[0].startswith("https://github.com/Yuuki-git/bohriumGame/tree/new/challenges/"))
        self.assertEqual(lines[1], "SKILL.md")


if __name__ == "__main__":
    unittest.main(verbosity=2)
