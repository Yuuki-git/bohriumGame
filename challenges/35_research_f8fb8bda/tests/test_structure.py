"""Synthetic-only package structure checks; no domain or case answer data."""
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]


def check(condition, message):
    if not condition:
        raise AssertionError(message)


def main():
    skill = (ROOT / "SKILL.md").read_text(encoding="utf-8")
    submission = (ROOT / "SUBMISSION.md").read_text(encoding="utf-8")
    worksheet = (ROOT / "WORKSHEET.md").read_text(encoding="utf-8")

    check(skill.startswith("---\nname: "), "SKILL frontmatter must begin with name")
    check("\ndescription: " in skill[:2200], "SKILL frontmatter requires description")
    check(re.search(r"(?m)^## Workflow$", skill) is not None, "explicit workflow section required")
    check(re.search(r"(?m)^## Validation$", skill) is not None, "explicit validation section required")
    for phrase in ("output_contract", "case_id", "/app/work", "/app/output/result.json"):
        check(phrase in skill, f"runtime contract safeguard missing: {phrase}")
    for phrase in ("nine actual sources", "ten records", "global completeness", "external network"):
        check(phrase in skill, f"bounded scope safeguard missing: {phrase}")
    check("Good task" in submission and "Good work" in submission and "Good effect" in submission,
          "submission must explain task, work, and effect")
    for phrase in ("Question graph", "Tool provenance", "Exact-source evidence", "Conflict audit", "Contract and independent audit"):
        check(phrase in worksheet, f"worksheet section missing: {phrase}")
    print("PASS: synthetic package structure checks")


if __name__ == "__main__":
    main()
