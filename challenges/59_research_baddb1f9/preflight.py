"""Offline package-structure preflight; no case data, search, or network access."""
from __future__ import annotations

import csv
import io
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
MAX_FILE_BYTES = 500 * 1024
MAX_TOTAL_BYTES = 2 * 1024 * 1024
MAX_TEXT_FILES = 50
REQUIRED_FILES = (
    "SKILL.md",
    "SUBMISSION.md",
    "templates/search-ledger.csv",
    "references/search-ledger-field-guide.md",
    "tests/test_structure.py",
)
REQUIRED_COLUMNS = (
    "run_id",
    "entry_id",
    "entry_type",
    "query_text_exact",
    "query_execution_state",
    "response_locator",
    "source_record_id_raw",
    "record_locator",
    "decision",
    "rationale_and_evidence_locator",
    "uncertainty_conflict_or_missingness",
    "coverage_gap_or_omission",
    "recovery_action_and_result",
)
REQUIRED_SKILL_MARKERS = (
    "output_contract",
    "case_id",
    "/input",
    "/app/work",
    "/app/output/result.json",
    "exact query text",
    "zero-result response",
    "not attempted",
    "synthetic fixtures",
    "citation counts",
)


class PreflightError(Exception):
    pass


def check_package() -> list[str]:
    errors: list[str] = []
    for relative in REQUIRED_FILES:
        path = ROOT / relative
        if not path.is_file():
            errors.append(f"missing required file: {relative}")

    regular_files: list[Path] = []
    for path in ROOT.rglob("*"):
        if path.is_symlink():
            errors.append(f"symlink not allowed: {path.relative_to(ROOT)}")
        elif path.is_file():
            regular_files.append(path)
    if len(regular_files) > MAX_TEXT_FILES:
        errors.append(f"too many package files: {len(regular_files)} > {MAX_TEXT_FILES}")

    total = 0
    for path in regular_files:
        relative = path.relative_to(ROOT).as_posix()
        size = path.stat().st_size
        total += size
        if size > MAX_FILE_BYTES:
            errors.append(f"file exceeds 500 KiB: {relative} ({size} bytes)")
        try:
            path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError) as exc:
            errors.append(f"not readable UTF-8 text: {relative}: {exc}")
    if total > MAX_TOTAL_BYTES:
        errors.append(f"total package bytes exceed 2 MiB: {total}")

    skill_path = ROOT / "SKILL.md"
    if skill_path.is_file():
        try:
            skill = skill_path.read_text(encoding="utf-8")
            if not skill.startswith("---\n"):
                errors.append("SKILL.md must begin with YAML frontmatter")
            else:
                frontmatter_end = skill.find("\n---\n", 4)
                if frontmatter_end < 0:
                    errors.append("SKILL.md YAML frontmatter is not closed")
                else:
                    frontmatter = skill[4:frontmatter_end]
                    if "\nname:" not in "\n" + frontmatter:
                        errors.append("SKILL.md frontmatter lacks name")
                    if "\ndescription:" not in "\n" + frontmatter:
                        errors.append("SKILL.md frontmatter lacks description")
            for marker in REQUIRED_SKILL_MARKERS:
                if marker.casefold() not in skill.casefold():
                    errors.append(f"SKILL.md lacks required workflow marker: {marker}")
        except OSError as exc:
            errors.append(f"cannot read SKILL.md: {exc}")

    ledger_path = ROOT / "templates" / "search-ledger.csv"
    if ledger_path.is_file():
        try:
            raw = ledger_path.read_text(encoding="utf-8")
            rows = list(csv.reader(io.StringIO(raw, newline="")))
            if not rows:
                errors.append("search ledger is empty; expected a header row")
            else:
                header = rows[0]
                if len(header) != len(set(header)):
                    errors.append("search ledger has duplicate column names")
                missing = [column for column in REQUIRED_COLUMNS if column not in header]
                if missing:
                    errors.append("search ledger lacks required columns: " + ", ".join(missing))
                if len(rows) != 1 or any(cell.strip() for row in rows[1:] for cell in row):
                    errors.append("search ledger must remain blank apart from its header")
        except (OSError, csv.Error) as exc:
            errors.append(f"cannot parse blank search ledger: {exc}")

    return errors


def main() -> int:
    errors = check_package()
    if errors:
        for error in errors:
            print(f"FAIL: {error}")
        return 1
    print("PASS: UTF-8 package, size limits, Skill structure, and blank ledger validated.")
    print("LIMIT: structural checks only; no case input, literature, retrieval, or benchmark was tested.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
