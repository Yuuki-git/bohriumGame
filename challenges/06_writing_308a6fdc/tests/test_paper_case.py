#!/usr/bin/env python3
"""Synthetic-only regression tests for paper_case intake scaffolding."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPT_DIR))

from paper_case import IntakeError, run_intake  # noqa: E402


class IntakeTests(unittest.TestCase):
    def make_case(self, root: Path, payload: str = "") -> tuple[Path, Path]:
        (root / "notes").mkdir(parents=True)
        case_file = root / "case.json"
        task_file = root / "task.md"
        case_file.write_text(payload, encoding="utf-8")
        task_file.write_text("Synthetic test task; no scientific facts.", encoding="utf-8")
        (root / "notes" / "record.txt").write_text("SYNTHETIC PLACEHOLDER ONLY", encoding="utf-8")
        return case_file, task_file

    def run_case(self, root: Path, payload: str):
        case_file, task_file = self.make_case(root, payload)
        work = root.parent / "work"
        output = root.parent / "output"
        inventory, result = run_intake(root, case_file, task_file, work, output)
        return inventory, result, work, output

    def test_preserves_nested_contract_and_leaves_partial_skeleton(self):
        with tempfile.TemporaryDirectory(prefix="paper_case_synthetic_") as temp:
            base = Path(temp)
            root = base / "input"
            root.mkdir()
            contract = {
                "files": [{"path": "draft.md", "type": "text/markdown", "required": True}],
                "status_enum": ["completed", "partial", "blocked"],
                "opaque": {"literal": "DO_NOT_NORMALIZE", "number": 0},
            }
            payload = json.dumps({"case_id": "SYNTHETIC-ONLY-01", "output_contract": contract}, ensure_ascii=False)
            inventory, result, work, output = self.run_case(root, payload)
            self.assertEqual(result["case_id"], "SYNTHETIC-ONLY-01")
            self.assertEqual(result["output_contract"], contract)
            self.assertEqual(result["parse_status"], "partial")
            self.assertEqual(result["case_status"], "partial")
            self.assertEqual(result["contract_answers"], {})
            self.assertIn("reference_map", result)
            self.assertEqual(len(inventory["files"]), 3)
            self.assertTrue((work / "input_inventory.json").is_file())
            self.assertTrue((output / "result.json").is_file())
            reread = json.loads((output / "result.json").read_text(encoding="utf-8"))
            self.assertEqual(reread["output_contract"], contract)
            self.assertFalse(any("answer" in key.lower() for key in result["contract_answers"]))

    def test_missing_identity_and_contract_are_not_fabricated(self):
        with tempfile.TemporaryDirectory(prefix="paper_case_synthetic_") as temp:
            base = Path(temp)
            root = base / "input"
            root.mkdir()
            inventory, result, _, _ = self.run_case(root, '{"topic":"synthetic placeholder"}')
            self.assertNotIn("case_id", result)
            self.assertNotIn("output_contract", result)
            self.assertEqual(result["case_status"], "partial")
            missing = {item["item"] for item in result["missing_information"]}
            self.assertEqual(missing, {"case_id", "output_contract"})
            self.assertTrue(any(item["path"] == "task.md" for item in inventory["files"]))

    def test_duplicate_json_keys_are_rejected(self):
        with tempfile.TemporaryDirectory(prefix="paper_case_synthetic_") as temp:
            base = Path(temp)
            root = base / "input"
            root.mkdir()
            case_file, task_file = self.make_case(root, '{"case_id":"A","case_id":"B"}')
            with self.assertRaises(IntakeError):
                run_intake(root, case_file, task_file, base / "work", base / "output")
            self.assertFalse((base / "output" / "result.json").exists())

    def test_case_path_outside_input_is_rejected(self):
        with tempfile.TemporaryDirectory(prefix="paper_case_synthetic_") as temp:
            base = Path(temp)
            root = base / "input"
            root.mkdir()
            _, task_file = self.make_case(root, '{"case_id":"SYNTHETIC-ONLY"}')
            outside = base / "case.json"
            outside.write_text('{"case_id":"OUTSIDE"}', encoding="utf-8")
            with self.assertRaises(IntakeError):
                run_intake(root, outside, task_file, base / "work", base / "output")


if __name__ == "__main__":
    unittest.main(verbosity=2)
