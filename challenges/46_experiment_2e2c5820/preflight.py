#!/usr/bin/env python3
"""Static preflight for the text-only feasibility-audit submission package."""
from __future__ import annotations

import csv
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent
REQUIRED = ("SKILL.md", "SUBMISSION.md", "feasibility-matrix.csv", "preflight.py")
BINARY_SUFFIXES = {".pdf", ".doc", ".docx", ".ppt", ".pptx", ".png", ".jpg", ".jpeg", ".zip", ".exe"}


def fail(message: str) -> None:
    raise AssertionError(message)


def main() -> int:
    checks: list[str] = []
    for name in REQUIRED:
        path = ROOT / name
        if not path.is_file() or path.is_symlink():
            fail(f"missing or symlinked required file: {name}")
        checks.append(f"required:{name}")

    files = [p for p in ROOT.rglob("*") if p.is_file()]
    total = 0
    for path in files:
        if path.is_symlink():
            fail(f"symlink is not allowed: {path.relative_to(ROOT)}")
        if path.suffix.lower() in BINARY_SUFFIXES:
            fail(f"binary submission file is not allowed: {path.relative_to(ROOT)}")
        size = path.stat().st_size
        total += size
        if size > 500 * 1024:
            fail(f"file exceeds 500 KiB: {path.relative_to(ROOT)}")
    if total > 2 * 1024 * 1024:
        fail(f"package exceeds 2 MiB: {total} bytes")
    checks.append(f"text-only:{len(files)} files/{total} bytes")

    skill = (ROOT / "SKILL.md").read_text(encoding="utf-8")
    if not skill.startswith("---\n") or "\n---\n" not in skill:
        fail("SKILL.md lacks YAML frontmatter delimiters")
    frontmatter = skill.split("\n---\n", 1)[0]
    if not re.search(r"(?m)^name: [^\n]+$", frontmatter):
        fail("SKILL.md frontmatter has no name")
    if not re.search(r"(?m)^description: .+$", frontmatter):
        fail("SKILL.md frontmatter has no description")
    required_phrases = (
        "`/input` tree", "`output_contract`", "`case_id`", "/app/work",
        "/app/output/result.json", "prospective organizer contract",
        "finite permitted domain", "exact human sign-off", "Do not invent",
        "## Workflow", "## Validation", "## Failure modes",
    )
    missing = [phrase for phrase in required_phrases if phrase not in skill]
    if missing:
        fail("SKILL.md missing runtime rule(s): " + ", ".join(missing))
    checks.append("skill:frontmatter-and-runtime-rules")

    with (ROOT / "feasibility-matrix.csv").open(newline="", encoding="utf-8") as handle:
        rows = list(csv.reader(handle))
    if len(rows) != 1 or len(rows[0]) < 10 or len(set(rows[0])) != len(rows[0]):
        fail("feasibility matrix must be a unique-column header-only CSV")
    for column in ("plan_version", "evidence_id", "evidence_class", "evidence_locator", "status", "human_signoff_role"):
        if column not in rows[0]:
            fail(f"matrix missing column: {column}")
    checks.append("matrix:blank-header-only")

    submission = (ROOT / "SUBMISSION.md").read_text(encoding="utf-8")
    for heading in ("## 好任务", "## 好作品", "## 好效果"):
        if heading not in submission:
            fail(f"SUBMISSION.md missing heading: {heading}")
    if "不包含固定案例答案" not in submission:
        fail("SUBMISSION.md does not state that it contains no prepared case answers")
    if re.search(r"(?i)(api[_ -]?key|password|secret|token)\s*[:=]", submission):
        fail("possible credential-like assignment in SUBMISSION.md")
    checks.append("submission:required-sections-and-disclosure")

    for check in checks:
        print("PASS", check)
    print("PREFLIGHT PASS")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (AssertionError, OSError, UnicodeError) as exc:
        print(f"PREFLIGHT FAIL: {exc}", file=sys.stderr)
        raise SystemExit(1)
