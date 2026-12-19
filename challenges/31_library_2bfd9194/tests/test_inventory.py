#!/usr/bin/env python3
"""Synthetic-only tests for read-only inventory behavior."""
from __future__ import annotations

import hashlib
import importlib.util
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("inventory", ROOT / "scripts" / "inventory.py")
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class InventoryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name) / "research files"
        self.root.mkdir()

    def tearDown(self):
        self.temp.cleanup()

    def test_exact_bytes_are_grouped_and_all_source_paths_remain(self):
        (self.root / "z copy.txt").write_bytes(b"same synthetic bytes\n")
        (self.root / "a original.txt").write_bytes(b"same synthetic bytes\n")
        result = MODULE.inventory(str(self.root))
        group = result["exact_byte_duplicate_groups"][0]
        self.assertEqual(group["paths"], ["a original.txt", "z copy.txt"])
        self.assertEqual(group["sha256"], hashlib.sha256(b"same synthetic bytes\n").hexdigest())
        self.assertTrue(result["read_only"])

    def test_same_filename_with_different_bytes_is_not_duplicate(self):
        for folder, content in (("run1", b"one"), ("run2", b"two")):
            (self.root / folder).mkdir()
            (self.root / folder / "result.dat").write_bytes(content)
        result = MODULE.inventory(str(self.root))
        self.assertEqual(result["exact_byte_duplicate_groups"], [])
        self.assertEqual(result["summary"]["hashed_files"], 2)

    def test_unicode_names_are_preserved_and_sorted_deterministically(self):
        (self.root / "β data.txt").write_text("synthetic", encoding="utf-8")
        (self.root / "Ä data.txt").write_text("synthetic", encoding="utf-8")
        paths = [row["path"] for row in MODULE.inventory(str(self.root))["records"]]
        self.assertEqual(set(paths), {"β data.txt", "Ä data.txt"})
        self.assertEqual(paths, sorted(paths, key=lambda value: (value.casefold(), value)))

    def test_internal_symlink_is_reported_not_followed_when_supported(self):
        outside = Path(self.temp.name) / "outside"
        outside.mkdir()
        (outside / "secret.txt").write_text("not traversed", encoding="utf-8")
        link = self.root / "linked"
        try:
            link.symlink_to(outside, target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("directory symlink creation unavailable")
        result = MODULE.inventory(str(self.root))
        self.assertIn({"path": "linked", "kind": "link_or_reparse_point", "status": "not_followed"}, result["records"])
        self.assertFalse(any("secret.txt" in row["path"] for row in result["records"]))

    def test_symlink_root_rejected_when_supported(self):
        alias = Path(self.temp.name) / "root-alias"
        try:
            alias.symlink_to(self.root, target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("directory symlink creation unavailable")
        with self.assertRaisesRegex(ValueError, "root path contains a symlink"):
            MODULE.inventory(str(alias))

    def test_missing_or_non_directory_root_rejected(self):
        with self.assertRaisesRegex(ValueError, "cannot inspect root"):
            MODULE.inventory(str(self.root / "missing"))
        file_root = self.root / "not-a-dir"
        file_root.write_text("x", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "root must be a directory"):
            MODULE.inventory(str(file_root))

    def test_cli_nonzero_when_hash_fails(self):
        (self.root / "locked.dat").write_bytes(b"synthetic")
        output = io.StringIO()
        with patch.object(MODULE, "_digest_file", side_effect=PermissionError), \
             patch.object(sys, "argv", ["inventory.py", "--root", str(self.root)]), \
             patch("sys.stdout", output):
            exit_code = MODULE.main()
        report = json.loads(output.getvalue())
        self.assertEqual(exit_code, 1)
        self.assertFalse(report["ok"])
        self.assertEqual(report["summary"]["unreadable_or_error_records"], 1)

    def test_cli_nonzero_when_file_changes_during_hash(self):
        target = self.root / "moving.dat"
        target.write_bytes(b"synthetic")
        output = io.StringIO()
        with patch.object(MODULE, "_digest_file", return_value=(hashlib.sha256(b"synthetic").hexdigest(), 9, True)), \
             patch.object(sys, "argv", ["inventory.py", "--root", str(self.root)]), \
             patch("sys.stdout", output):
            exit_code = MODULE.main()
        report = json.loads(output.getvalue())
        self.assertEqual(exit_code, 1)
        self.assertFalse(report["ok"])
        self.assertEqual(report["summary"]["unstable_files"], 1)

    def test_inventory_does_not_change_source_bytes(self):
        file = self.root / "input.txt"
        file.write_bytes(b"immutable test bytes")
        before = hashlib.sha256(file.read_bytes()).hexdigest()
        MODULE.inventory(str(self.root))
        after = hashlib.sha256(file.read_bytes()).hexdigest()
        self.assertEqual(before, after)
        self.assertEqual({path.name for path in self.root.iterdir()}, {"input.txt"})


if __name__ == "__main__":
    unittest.main(verbosity=2)
