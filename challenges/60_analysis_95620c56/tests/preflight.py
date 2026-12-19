#!/usr/bin/env python3
"""Preflight the submitted text package only; never inspect or synthesize runtime cases."""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
EXPECTED = {
    "SKILL.md",
    "SUBMISSION.md",
    "references/run-ledger-template.md",
    "tests/test_skill_structure.py",
    "tests/preflight.py",
}


def main():
    errors = []
    found = set()
    total_bytes = 0
    for path in ROOT.rglob("*"):
        if path.is_symlink():
            errors.append(f"symlink is not allowed: {path.relative_to(ROOT).as_posix()}")
            continue
        if path.is_file():
            rel = path.relative_to(ROOT).as_posix()
            found.add(rel)
            size = path.stat().st_size
            total_bytes += size
            if size > 500_000:
                errors.append(f"text resource exceeds 500KB: {rel} ({size} bytes)")
            try:
                path.read_text(encoding="utf-8")
            except (UnicodeDecodeError, OSError) as exc:
                errors.append(f"not readable UTF-8 text: {rel}: {exc}")
    if found != EXPECTED:
        errors.append(f"file set differs; missing={sorted(EXPECTED - found)}, unexpected={sorted(found - EXPECTED)}")
    if len(found) > 50:
        errors.append(f"text resource count exceeds 50: {len(found)}")
    if total_bytes > 2_000_000:
        errors.append(f"text resource total exceeds 2MB: {total_bytes} bytes")

    skill_path = ROOT / "SKILL.md"
    if skill_path.exists():
        skill = skill_path.read_text(encoding="utf-8")
        parts = skill.split("---", 2)
        if len(parts) != 3 or parts[0] != "":
            errors.append("SKILL.md YAML frontmatter is not bounded by opening and closing delimiters")
        else:
            frontmatter = parts[1].strip().splitlines()
            if not frontmatter or frontmatter[0] != "name: task-first-evidence-led-analysis":
                errors.append("SKILL.md frontmatter has an invalid name")
            if not any(line.startswith("description:") and len(line) > len("description:") for line in frontmatter):
                errors.append("SKILL.md frontmatter has no non-empty description")
    if errors:
        print("PREFLIGHT FAILED")
        for error in errors:
            print(f"- {error}")
        return 1
    print(f"PREFLIGHT OK: {len(found)} UTF-8 text files, {total_bytes} bytes; no symlinks.")
    print("Runtime case inputs, output contract, and result.json were not fabricated or tested locally.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
