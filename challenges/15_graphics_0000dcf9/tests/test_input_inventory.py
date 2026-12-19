#!/usr/bin/env python3
"""Synthetic tests for deterministic file inventory; no real image processing."""

import contextlib
import hashlib
import io
import sys
import tempfile
import unittest
from unittest import mock
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPT_DIR))
from input_inventory import inventory, main  # noqa: E402


class InputInventoryTests(unittest.TestCase):
    def test_nested_files_are_hashed_and_sorted_deterministically(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "z-task.md").write_bytes(b"synthetic task only")
            (root / "assets").mkdir()
            image_marker = b"synthetic image bytes; not a decodable image"
            (root / "assets" / "source.bin").write_bytes(image_marker)

            first = inventory(root)
            second = inventory(root)

            self.assertEqual(first, second)
            self.assertEqual(first["inventory_status"], "ok")
            self.assertEqual([row["path"] for row in first["entries"]], ["assets/source.bin", "z-task.md"])
            self.assertEqual(first["entries"][0]["size_bytes"], len(image_marker))
            self.assertEqual(first["entries"][0]["sha256"], hashlib.sha256(image_marker).hexdigest())
            self.assertTrue(all(row["status"] == "hashed" for row in first["entries"]))

    def test_symlink_root_is_rejected_before_resolution(self):
        # Simulate the filesystem flag; never create links or require privileges.
        with mock.patch.object(Path, "is_symlink", return_value=True),                 mock.patch.object(Path, "resolve") as resolve:
            with self.assertRaisesRegex(ValueError, "symlink"):
                inventory(Path("synthetic-input-alias"))
            resolve.assert_not_called()

    def test_cli_preserves_unresolved_root_for_validation(self):
        supplied = Path("synthetic-input-alias")
        with mock.patch("input_inventory._is_inside", return_value=False),                 mock.patch("input_inventory.inventory", side_effect=ValueError("symlink root")) as inspect,                 mock.patch("input_inventory.write_json") as write,                 contextlib.redirect_stderr(io.StringIO()):
            rc = main(["--root", str(supplied), "--out", "synthetic-output.json"])
        self.assertEqual(rc, 2)
        inspect.assert_called_once_with(supplied)
        write.assert_not_called()

    def test_cli_rejects_output_under_input_without_writing(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            destination = root / "inventory.json"
            with contextlib.redirect_stderr(io.StringIO()):
                rc = main(["--root", str(root), "--out", str(destination)])
            self.assertEqual(rc, 2)
            self.assertFalse(destination.exists())

    def test_missing_root_is_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            missing = Path(temp) / "absent"
            with self.assertRaises(ValueError):
                inventory(missing)


if __name__ == "__main__":
    unittest.main(verbosity=2)
