#!/usr/bin/env python3
"""Synthetic-only tests for the package structure checker."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

PACKAGE_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PACKAGE_ROOT / "scripts"))
from validate_package import validate_package  # noqa: E402


REQUIRED = (
    "SKILL.md",
    "SUBMISSION.md",
    "references/decision-process.md",
    "references/source-version-and-scope.md",
    "references/authorization-audit.md",
    "references/usage-shapes.md",
)


def make_synthetic_package(root: Path) -> None:
    for name in REQUIRED:
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        text = "synthetic\n"
        if name == "SKILL.md":
            text = (
                "---\nname: synthetic-skill\n"
                "description: >-\n  Use for a synthetic boundary task. Not for unrelated tasks.\n"
                "---\n\nSynthetic fixture only.\n"
            )
        path.write_text(text, encoding="utf-8")


class PackageValidatorTests(unittest.TestCase):
    def test_accepts_minimal_synthetic_package(self) -> None:
        with tempfile.TemporaryDirectory(dir=PACKAGE_ROOT) as temp:
            root = Path(temp) / "package"
            root.mkdir()
            make_synthetic_package(root)
            self.assertEqual(validate_package(root), [])

    def test_rejects_synthetic_result_file(self) -> None:
        with tempfile.TemporaryDirectory(dir=PACKAGE_ROOT) as temp:
            root = Path(temp) / "package"
            root.mkdir()
            make_synthetic_package(root)
            (root / "result.json").write_text("{}", encoding="utf-8")
            self.assertTrue(any("forbidden file name" in item for item in validate_package(root)))

    def test_rejects_synthetic_binary_extension(self) -> None:
        with tempfile.TemporaryDirectory(dir=PACKAGE_ROOT) as temp:
            root = Path(temp) / "package"
            root.mkdir()
            make_synthetic_package(root)
            (root / "image.png").write_text("synthetic placeholder", encoding="utf-8")
            self.assertTrue(any("unsupported text-file extension" in item for item in validate_package(root)))

    def test_rejects_oversized_synthetic_file(self) -> None:
        with tempfile.TemporaryDirectory(dir=PACKAGE_ROOT) as temp:
            root = Path(temp) / "package"
            root.mkdir()
            make_synthetic_package(root)
            (root / "large.txt").write_text("x" * (500 * 1024 + 1), encoding="utf-8")
            self.assertTrue(any("file exceeds" in item for item in validate_package(root)))


if __name__ == "__main__":
    unittest.main(verbosity=2)
