#!/usr/bin/env python3
"""Package-only structural checks; no case data, network, or answer fixtures."""
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]


class TaskFirstAnalysisSkillTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.skill = (ROOT / "SKILL.md").read_text(encoding="utf-8")
        cls.submission = (ROOT / "SUBMISSION.md").read_text(encoding="utf-8")
        cls.ledger = (ROOT / "references" / "run-ledger-template.md").read_text(encoding="utf-8")

    def test_frontmatter_and_task_routing(self):
        self.assertTrue(self.skill.startswith("---\nname: task-first-evidence-led-analysis\n"))
        self.assertIn("\ndescription:", self.skill[:1400])
        for route in ("Cleaning / data preparation", "Statistics / quantitative analysis",
                      "Code execution / computational analysis", "SQLite / database query",
                      "Visualization"):
            self.assertIn(route, self.skill)
        self.assertIn("one primary task", self.skill)

    def test_runtime_contract_and_early_partial_are_explicit(self):
        for phrase in ("`/input/case.json`", "`/input/task.md`", "every file under `/input`",
                       "complete original `output_contract`", "every output field defined by the original `output_contract`", "exact `case_id`",
                       "`/app/work`", "`/app/output/result.json`", "honest partial early"):
            self.assertIn(phrase, self.skill)
        self.assertIn("final actual result belongs at `/app/output/result.json`", self.skill)

    def test_provenance_transformations_failures_and_uncertainty(self):
        for phrase in ("data dictionary", "source/version attribution", "Transformation ledger",
                       "Computation and execution ledger", "successful zero-row result",
                       "A failed operation is not an empty result", "data quality, computational, and scientific uncertainty"):
            self.assertIn(phrase, self.skill)
        for heading in ("## 3. Runtime input inventory and provenance", "## 4. Data dictionary and observed schema",
                        "## 6. Transformation ledger", "## 7. Computation / query / code / figure ledger",
                        "## 8. Failures, uncertainty, and human review", "## 9. Result and contract audit"):
            self.assertIn(heading, self.ledger)

    def test_no_dataset_assumptions_installs_or_answer_claims(self):
        for phrase in ("Do not install dependencies", "Do not invent records", "not proof that any particular data file",
                       "For Python use exactly `PYTHONDONTWRITEBYTECODE=1 python -u -B ...`",
                       "Do not report numeric outputs until actually computed"):
            self.assertIn(phrase, self.skill)
        for phrase in ("没有在 Harbor/DeepSeek Harness 上运行固定案例", "不声明性能、质量增益或平台分数"):
            self.assertIn(phrase, self.submission)
        self.assertFalse((ROOT / "GITHUB_URL.txt").exists())
        self.assertFalse((ROOT / "result.json").exists())

    def test_docs_call_ledger_template_not_answer_fixture(self):
        self.assertIn("alternative result schema", self.skill)
        self.assertIn("blank runtime working aid", self.ledger)
        self.assertIn("no sample dataset, answer fixture, or expected result", self.skill)
        self.assertIn("不包含正式案例、数据或答案", self.submission)


if __name__ == "__main__":
    unittest.main(verbosity=2)
