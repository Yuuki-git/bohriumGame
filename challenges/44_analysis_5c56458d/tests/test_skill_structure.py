#!/usr/bin/env python3
"""Structural tests only; no database, network, case data, or prepared result is used."""
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]


class QuerySkillStructureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.skill = (ROOT / "SKILL.md").read_text(encoding="utf-8")
        cls.ledger = (ROOT / "references" / "query-ledger.md").read_text(encoding="utf-8")
        cls.submission = (ROOT / "SUBMISSION.md").read_text(encoding="utf-8")

    def test_frontmatter_and_contract_preservation(self):
        self.assertTrue(self.skill.startswith("---\nname: authorized-research-database-query\n"))
        self.assertIn("\ndescription:", self.skill[:1800])
        for phrase in (
            "complete actual** `output_contract`",
            "Preserve the exact `case_id`",
            "Preserve every `/input` item",
            "exact contract shape",
        ):
            self.assertIn(phrase, self.skill)

    def test_read_only_authorization_and_safe_sql(self):
        for phrase in (
            "case-authorized",
            "read-only",
            "mode=ro",
            "parameter",
            "Never execute DDL, DML",
            "Do not connect to a remote service",
        ):
            self.assertIn(phrase.lower(), self.skill.lower())
        self.assertNotIn("CREATE TABLE", self.skill)
        self.assertNotIn("INSERT INTO", self.skill)

    def test_grain_joins_and_validation(self):
        for phrase in (
            "one-to-many multiplication",
            "row grain",
            "cardinality",
            "independently validate",
            "missing/sentinel",
            "categorical numeric codes",
            "duplicate",
        ):
            self.assertIn(phrase.lower(), self.skill.lower())
        for phrase in ("Join and grain plan", "Independent validation ledger", "Query attempt ledger"):
            self.assertIn(phrase, self.ledger)

    def test_failure_and_provenance_requirements(self):
        for phrase in (
            "Empty successful result",
            "SQL error",
            "Permission scope",
            "Independent check disagrees",
            "exact SQL",
            "snapshot/version",
            "secrets",
        ):
            self.assertIn(phrase.lower(), self.skill.lower())
        self.assertIn("No official fixed case", self.submission)
        url_file = ROOT / "GITHUB_URL.txt"
        self.assertTrue(url_file.is_file())
        lines = [line.strip() for line in url_file.read_text(encoding="utf-8").splitlines() if line.strip()]
        self.assertTrue(lines[0].startswith("https://github.com/Yuuki-git/bohriumGame/tree/new/challenges/"))
        self.assertEqual(lines[1], "SKILL.md")


if __name__ == "__main__":
    unittest.main(verbosity=2)
