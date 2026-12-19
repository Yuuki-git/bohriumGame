"""Synthetic structural/safety checks only; no service, network, DB, or case calls."""
from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[1]


class SkillSafetyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.skill = (ROOT / "SKILL.md").read_text(encoding="utf-8")
        cls.submission = (ROOT / "SUBMISSION.md").read_text(encoding="utf-8")
        cls.ledger = (ROOT / "references" / "case-ledger-template.md").read_text(encoding="utf-8")

    def test_frontmatter_and_required_contract_inputs(self):
        self.assertRegex(self.skill, r"(?s)^---\nname: [a-z0-9-]+\ndescription: .+?\n---\n")
        for phrase in (
            "/input/case.json", "/input/task.md", "complete actual `output_contract`",
            "environment/resources.yaml", "every supplied input", "/app/work", "/app/output",
            "exact actual `case_id`",
        ):
            self.assertIn(phrase, self.skill)

    def test_exact_three_sources_and_retention(self):
        for phrase in (
            "exactly three actual published sources", "full source file",
            "byte-identical", "SHA-256", "observed attribution", "Do not replace a missing source",
        ):
            self.assertIn(phrase, self.skill)
        source_rows = [line for line in self.ledger.splitlines() if re.match(r"\| [123] \|", line)]
        self.assertEqual(len(source_rows), 3)

    def test_transaction_restore_checkpoint_and_conflict_gates(self):
        for phrase in (
            "actual initial database target", "explicit transaction", "dry-run diff",
            "baseline snapshot/checkpoint", "before/after hashes", "read back",
            "restore only changes made by this run", "do not restore the whole database",
            "keep both observed versions", "do not silently merge",
        ):
            self.assertIn(phrase.lower(), self.skill.lower())

    def test_datasette_http_modes_are_all_required(self):
        for phrase in ("Pagination", "Filtering", "CSV", "HTML", "organizer-local target", "Do not construct likely"):
            self.assertIn(phrase, self.skill)
        self.assertIn("CSV/HTML/SQLite parity", self.skill)

    def test_no_external_service_or_fabricated_evidence(self):
        for phrase in (
            "live external", "Bohrium scientific space", "Never probe guessed endpoints",
            "Never fabricate a source", "Never reconstruct missing native traces",
            "does not calculate or claim scores",
        ):
            self.assertIn(phrase, self.skill)
        self.assertNotRegex(self.skill, r"https?://")
        self.assertIn("未运行三个官方案例", self.submission)
        self.assertIn("未公开的内部硬阈值", self.submission)

    def test_original_sixteen_rubric_values_are_unchanged(self):
        values = [int(value) for value in re.findall(r"\|\s*\d+\s*\|[^|]+\|\s*(\d+)\s*\|", self.submission)]
        self.assertEqual(values, [15, 15, 5, 5, 15, 5, 5, 5, 5, 5, 3, 4, 3, 3, 4, 3])
        self.assertEqual(sum(values), 100)


if __name__ == "__main__":
    unittest.main(verbosity=2)
