#!/usr/bin/env python3
"""Structural tests for curation guidance; no real papers or expected labels."""
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]


class CurationStructureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.skill = (ROOT / "SKILL.md").read_text(encoding="utf-8")
        cls.ledger = (ROOT / "references" / "curation-ledger.md").read_text(encoding="utf-8")
        cls.submission = (ROOT / "SUBMISSION.md").read_text(encoding="utf-8")

    def test_frontmatter_and_task_boundaries(self):
        self.assertTrue(self.skill.startswith("---\nname: evidence-grounded-reference-library-curation\n"))
        self.assertIn("\ndescription:", self.skill[:1800])
        self.assertIn("not for literature discovery", self.skill[:1200])
        self.assertIn("## Workflow", self.skill)
        self.assertIn("## Validation", self.skill)
        self.assertIn("## Failure modes", self.skill)

    def test_classification_requires_evidence_and_unknowns(self):
        for phrase in ("infer scientific conclusions", "unresolved", "field-level provenance", "original name"):
            self.assertIn(phrase, self.skill)
        self.assertIn("Metadata provenance", self.ledger)

    def test_duplicate_version_supplement_are_distinct(self):
        for phrase in ("exact_byte_duplicate", "same_identifier_candidate", "explicit_version_link", "supplementary_to"):
            self.assertIn(phrase, self.skill)
        self.assertIn("Supplements, datasets, and corrections", self.ledger)

    def test_mutation_is_authorized_and_collision_safe(self):
        for phrase in ("automatically delete, merge, overwrite, or rename files", "dry-run", "Do not overwrite"):
            self.assertIn(phrase, self.skill)
        self.assertIn("未运行官方固定案例", self.submission)
        url_file = ROOT / "GITHUB_URL.txt"
        self.assertTrue(url_file.is_file())
        lines = [line.strip() for line in url_file.read_text(encoding="utf-8").splitlines() if line.strip()]
        self.assertTrue(lines[0].startswith("https://github.com/Yuuki-git/bohriumGame/tree/new/challenges/"))
        self.assertEqual(lines[1], "SKILL.md")


if __name__ == "__main__":
    unittest.main(verbosity=2)
