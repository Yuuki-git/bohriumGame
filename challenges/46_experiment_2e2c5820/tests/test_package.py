import csv
import pathlib
import re
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]


class PackageContractTests(unittest.TestCase):
    def test_required_files_and_text_only(self):
        required = ["SKILL.md", "SUBMISSION.md", "feasibility-matrix.csv", "preflight.py"]
        for name in required:
            path = ROOT / name
            self.assertTrue(path.is_file(), name)
            self.assertFalse(path.is_symlink(), name)
        github_path = ROOT / "GITHUB_URL.txt"
        self.assertTrue(github_path.is_file())
        gh_lines = [line.strip() for line in github_path.read_text(encoding="utf-8").splitlines() if line.strip()]
        self.assertTrue(gh_lines[0].startswith("https://github.com/Yuuki-git/bohriumGame/tree/new/challenges/"))
        self.assertEqual(gh_lines[1], "SKILL.md")
        allowed = {"SKILL.md", "SUBMISSION.md", "GITHUB_URL.txt", "feasibility-matrix.csv", "preflight.py", "scripts", "tests"}
        for path in ROOT.rglob("*"):
            if path.is_dir():
                continue
            self.assertFalse(path.is_symlink(), str(path))
            self.assertIn(path.relative_to(ROOT).parts[0], allowed)
            self.assertNotIn(path.suffix.lower(), {".pdf", ".doc", ".docx", ".ppt", ".pptx", ".png", ".jpg", ".zip"})
            self.assertLessEqual(path.stat().st_size, 500 * 1024, str(path))
        total = sum(p.stat().st_size for p in ROOT.rglob("*") if p.is_file())
        self.assertLessEqual(total, 2 * 1024 * 1024)

    def test_skill_frontmatter_and_required_runtime_rules(self):
        text = (ROOT / "SKILL.md").read_text(encoding="utf-8")
        self.assertTrue(text.startswith("---\n"))
        frontmatter = text.split("\n---\n", 1)[0]
        self.assertRegex(frontmatter, r"(?m)^name: [^\n]+$")
        self.assertRegex(frontmatter, r"(?m)^description: .+$")
        for phrase in (
            "`/input` tree",
            "`output_contract`",
            "`case_id`",
            "/app/work",
            "/app/output/result.json",
            "prospective organizer contract",
            "finite permitted domain",
            "exact human sign-off",
            "Do not invent",
        ):
            self.assertIn(phrase, text)
        for evidence_class in ("Supplied source fact", "Prospective organizer contract", "User/plan assertion", "Unknown", "Contradiction"):
            self.assertIn(evidence_class, text)
        for category in ("Equipment and facilities", "Materials and procurement", "Schedule, bookings, and contracts", "Samples and storage", "Ethics and safety"):
            self.assertIn(category, text)
        for heading in ("## Workflow", "## Validation", "## Failure modes"):
            self.assertIn(heading, text)

    def test_matrix_is_blank_and_reusable(self):
        with (ROOT / "feasibility-matrix.csv").open(newline="", encoding="utf-8") as handle:
            rows = list(csv.reader(handle))
        self.assertEqual(len(rows), 1)
        header = rows[0]
        for column in ("plan_version", "evidence_id", "evidence_class", "evidence_locator", "status", "human_signoff_role"):
            self.assertIn(column, header)
        self.assertEqual(len(set(header)), len(header))

    def test_submission_is_not_a_prepared_case_answer(self):
        text = (ROOT / "SUBMISSION.md").read_text(encoding="utf-8")
        for heading in ("## 好任务", "## 好作品", "## 好效果"):
            self.assertIn(heading, text)
        self.assertIn("不包含固定案例答案", text)
        self.assertNotRegex(text, r"case[_ -]?id\s*[:=]\s*['\"]?[A-Za-z0-9_-]{8,}")
        self.assertNotRegex(text, r"(?i)(api[_ -]?key|password|secret|token)\s*[:=]")


if __name__ == "__main__":
    unittest.main()
