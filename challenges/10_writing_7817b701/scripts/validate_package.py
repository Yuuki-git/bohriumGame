#!/usr/bin/env python3
"""Check a writing-boundary Skill package using only the Python standard library."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

ALLOWED_SUFFIXES = {".md", ".py", ".json", ".txt", ".yaml", ".yml"}
FORBIDDEN_NAMES = {
    "guide.md",
    "meta.json",
    "requirements.md",
    "requirements.txt",
    "result.json",
    "run.log",
}
REQUIRED_FILES = (
    "SKILL.md",
    "SUBMISSION.md",
    "references/decision-process.md",
    "references/source-version-and-scope.md",
    "references/authorization-audit.md",
    "references/usage-shapes.md",
)
MAX_FILES = 50
MAX_FILE_BYTES = 500 * 1024
MAX_TOTAL_BYTES = 2 * 1024 * 1024


def _walk(root: Path) -> tuple[list[Path], list[str]]:
    files: list[Path] = []
    errors: list[str] = []
    if root.is_symlink():
        return [], ["package root must not be a symlink"]
    if not root.is_dir():
        return [], [f"package directory does not exist: {root}"]

    for current, dirs, names in os.walk(root, topdown=True, followlinks=False):
        current_path = Path(current)
        kept_dirs = []
        for name in dirs:
            path = current_path / name
            if path.is_symlink():
                errors.append(f"symlink forbidden: {path.relative_to(root).as_posix()}")
            else:
                kept_dirs.append(name)
        dirs[:] = kept_dirs
        for name in names:
            path = current_path / name
            if path.is_symlink():
                errors.append(f"symlink forbidden: {path.relative_to(root).as_posix()}")
            elif path.is_file():
                files.append(path)
    return files, errors


def validate_package(root: Path) -> list[str]:
    root = root.resolve()
    files, errors = _walk(root)
    if errors and not files and not root.is_dir():
        return errors

    rels = {path.relative_to(root).as_posix(): path for path in files}
    if len(files) > MAX_FILES:
        errors.append(f"file count {len(files)} exceeds {MAX_FILES}")
    total = sum(path.stat().st_size for path in files)
    if total > MAX_TOTAL_BYTES:
        errors.append(f"total size {total} bytes exceeds {MAX_TOTAL_BYTES}")

    for required in REQUIRED_FILES:
        if required not in rels:
            errors.append(f"required file missing: {required}")

    for rel, path in sorted(rels.items()):
        if path.name.lower() in FORBIDDEN_NAMES:
            errors.append(f"forbidden file name: {rel}")
        if path.suffix.lower() not in ALLOWED_SUFFIXES:
            errors.append(f"unsupported text-file extension: {rel}")
        size = path.stat().st_size
        if size > MAX_FILE_BYTES:
            errors.append(f"file exceeds {MAX_FILE_BYTES} bytes: {rel} ({size})")
        try:
            text = path.read_bytes().decode("utf-8")
        except UnicodeDecodeError:
            errors.append(f"file is not UTF-8: {rel}")
            continue
        if "\x00" in text:
            errors.append(f"NUL byte found in text file: {rel}")

    skill = rels.get("SKILL.md")
    if skill is not None:
        try:
            text = skill.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            text = ""
        if not text.startswith("---\n"):
            errors.append("SKILL.md must start with YAML frontmatter")
        else:
            end = text.find("\n---\n", 4)
            header = text[4:end] if end >= 0 else ""
            if end < 0 or not any(line.startswith("name:") for line in header.splitlines()):
                errors.append("SKILL.md frontmatter must contain name")
            if end < 0 or not any(line.startswith("description:") for line in header.splitlines()):
                errors.append("SKILL.md frontmatter must contain description")
            if "not for" not in header.lower():
                errors.append("SKILL.md description must state a 'not for' boundary")

    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("package", type=Path, help="Skill package directory")
    args = parser.parse_args()
    errors = validate_package(args.package)
    report = {"package": str(args.package.resolve()), "ok": not errors, "errors": errors}
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
