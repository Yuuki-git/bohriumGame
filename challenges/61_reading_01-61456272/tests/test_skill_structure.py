#!/usr/bin/env python3
"""Structural checks for web-paper reading guidance only; no real webpage or translation."""
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]


class WebReadingSkillTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.skill = (ROOT / "SKILL.md").read_text(encoding="utf-8")
        cls.ledger = (ROOT / "references" / "paragraph-alignment-ledger.md").read_text(encoding="utf-8")
        cls.submission = (ROOT / "SUBMISSION.md").read_text(encoding="utf-8")

    def test_frontmatter_and_contract_first(self):
        self.assertTrue(self.skill.startswith("---\nname: source-bounded-web-paper-reading\n"))
        self.assertIn("complete actual `output_contract`", self.skill)
        self.assertIn("exact `case_id`", self.skill)
        self.assertIn("/app/work", self.skill)
        self.assertIn("/app/output/result.json", self.skill)
        for heading in ("## Workflow", "## Validation checklist", "## Failure modes"):
            self.assertIn(heading, self.skill)

    def test_page_type_and_access_limits(self):
        self.assertIn("article full text", self.skill)
        self.assertIn("abstract/metadata only", self.skill)
        self.assertIn("Do not bypass a paywall", self.skill)
        self.assertIn("Do not call", self.skill)

    def test_source_alignment_and_translation_provenance(self):
        for phrase in ("stable source segment ID", "paragraph-level units", "original and translation adjacent", "Do not invent missing body text"):
            self.assertIn(phrase.lower(), self.skill.lower())
        self.assertIn("Paragraph-level mapping", self.ledger)
        self.assertIn("Abstract-only or metadata-only limitations", self.ledger)

    def test_concrete_runtime_versions_are_not_assumed(self):
        self.assertIn("Chromium `141.0.7390.37`", self.skill)
        self.assertIn("Playwright `1.56.0`", self.skill)
        self.assertIn("Keep a supplied source snapshot distinct from a live publisher page", self.skill)
        self.assertIn("未运行官方固定案例", self.submission)
        self.assertFalse((ROOT / "GITHUB_URL.txt").exists())


if __name__ == "__main__":
    unittest.main(verbosity=2)
