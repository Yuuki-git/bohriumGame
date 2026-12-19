"""Synthetic package-integrity checks; no official cases or results are included."""
from pathlib import Path
import re
import unittest


ROOT = Path(__file__).resolve().parents[1]


class PackageIntegrityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.skill = (ROOT / "SKILL.md").read_text(encoding="utf-8")
        cls.checklist = (ROOT / "references" / "audit-checklist.md").read_text(encoding="utf-8")
        cls.rubric = (ROOT / "references" / "finding-rubric.md").read_text(encoding="utf-8")
        cls.worksheet = (ROOT / "references" / "issue-worksheet.md").read_text(encoding="utf-8")

    def test_skill_has_loadable_frontmatter_and_boundaries(self):
        self.assertTrue(self.skill.startswith("---\nname: research-methods-statistics-review\n"))
        self.assertIn("\ndescription:", self.skill[:2200])
        self.assertIn("not for", self.skill[:1200].lower())
        self.assertIn("## Workflow", self.skill)
        self.assertIn("## Validation", self.skill)
        self.assertIn("Failure modes", self.skill)

    def test_five_core_review_facets_are_present(self):
        for phrase in ("study design", "variable definitions", "statistical methods", "sample size/power", "results reporting"):
            self.assertIn(phrase, self.skill)
        for section in ("## 1. ", "## 2. ", "## 3. ", "## 4. ", "## 5. "):
            self.assertIn(section, self.checklist)

    def test_kind_category_severity_are_distinct(self):
        self.assertIn("Finding kind", self.rubric)
        self.assertIn("Defect category", self.rubric)
        self.assertIn("Severity", self.rubric)
        for level in ("High", "Medium", "Low"):
            self.assertRegex(self.rubric, rf"(?m)^- \*\*{level}\*\*")
        self.assertIn("does not infer that an unreported analysis was not performed", self.rubric)

    def test_worksheet_is_nonbinding_and_captures_reproducible_evidence(self):
        self.assertIn("illustrative, not an output schema", self.worksheet)
        for field in ("Actual source file and locator", "Short exact text", "Severity", "Specific author action", "Uncertainty"):
            self.assertIn(field, self.worksheet)
        self.assertIn("Do not add these lines as JSON keys", self.worksheet)

    def test_no_fixed_case_answer_or_result_file(self):
        self.assertFalse((ROOT / "result.json").exists())
        for path in ROOT.rglob("*"):
            self.assertNotIn("__pycache__", path.parts)
            self.assertNotIn(path.suffix.lower(), {".pyc", ".pdf", ".docx", ".pptx", ".png", ".svg"})


if __name__ == "__main__":
    unittest.main(verbosity=2)
