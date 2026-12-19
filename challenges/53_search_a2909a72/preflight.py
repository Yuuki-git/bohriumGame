#!/usr/bin/env python3
"""Preflight the text-only reusable Skill package."""

import csv
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent
REQUIRED = (
    ROOT / "SKILL.md",
    ROOT / "SUBMISSION.md",
    ROOT / "references" / "query-provenance-ledger.csv",
    ROOT / "scripts" / "record_utils.py",
    ROOT / "tests" / "test_record_utils.py",
)
MAX_FILES = 50
MAX_FILE_BYTES = 500 * 1024
MAX_TOTAL_BYTES = 2 * 1024 * 1024
REQUIRED_LEDGER_COLUMNS = {
    "case_id",
    "query_id",
    "source_name",
    "request_query",
    "response_status",
    "response_artifact_path",
    "source_record_id",
    "metadata_field_provenance",
    "reference_edge_id",
    "dedup_decision",
    "decision",
    "limitations",
}


def fail(message):
    raise SystemExit("PREFLIGHT FAIL: " + message)


def main():
    for path in REQUIRED:
        if not path.is_file():
            fail("missing required file: {}".format(path.relative_to(ROOT)))

    all_paths = sorted(ROOT.rglob("*"))
    if any(path.is_symlink() for path in all_paths):
        fail("symlinks are not allowed")
    files = [path for path in all_paths if path.is_file()]
    if len(files) > MAX_FILES:
        fail("{} files exceeds the {}-file limit".format(len(files), MAX_FILES))

    total = 0
    for path in files:
        size = path.stat().st_size
        if size > MAX_FILE_BYTES:
            fail("{} exceeds the 500 KiB per-file limit".format(path.relative_to(ROOT)))
        total += size
        try:
            path.read_text(encoding="utf-8")
        except UnicodeError as exc:
            fail("{} is not valid UTF-8: {}".format(path.relative_to(ROOT), exc))
    if total > MAX_TOTAL_BYTES:
        fail("package exceeds the 2 MiB total text limit")

    skill = (ROOT / "SKILL.md").read_text(encoding="utf-8")
    if not skill.startswith("---\n"):
        fail("SKILL.md lacks YAML frontmatter")
    closing = skill.find("\n---\n", 4)
    if closing < 0:
        fail("SKILL.md frontmatter has no closing delimiter")
    frontmatter = skill[4:closing]
    name = re.search(r"(?m)^name:\s*([a-z0-9-]+)\s*$", frontmatter)
    description = re.search(r"(?m)^description:\s*(\S.*)$", frontmatter)
    if not name or not description:
        fail("frontmatter needs valid name and nonempty description fields")
    if len(name.group(1)) > 64:
        fail("Skill name exceeds 64 characters")

    with (ROOT / "references" / "query-provenance-ledger.csv").open(
        "r", encoding="utf-8", newline=""
    ) as handle:
        rows = list(csv.reader(handle))
    if len(rows) != 1:
        fail("the query/provenance ledger must contain its header only")
    header = rows[0]
    if len(header) != len(set(header)):
        fail("ledger header contains duplicate columns")
    missing = REQUIRED_LEDGER_COLUMNS.difference(header)
    if missing:
        fail("ledger header lacks required columns: {}".format(", ".join(sorted(missing))))

    print(
        "PREFLIGHT PASS: {} UTF-8 text files, {} bytes; Skill frontmatter and blank ledger valid.".format(
            len(files), total
        )
    )
    print("No runtime case data, search results, or benchmark claims are included.")


if __name__ == "__main__":
    main()
