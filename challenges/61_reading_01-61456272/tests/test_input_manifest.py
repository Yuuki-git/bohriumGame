"""Synthetic-only structural tests; no PDF, scientific content, or case answers."""
import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "input_manifest.py"
SPEC = importlib.util.spec_from_file_location("input_manifest", SCRIPT)
input_manifest = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(input_manifest)


class InputManifestTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.input_dir = self.root / "input"
        self.work_dir = self.root / "work"
        (self.input_dir / "nested").mkdir(parents=True)

    def write_case(self, value):
        (self.input_dir / "case.json").write_text(json.dumps(value), encoding="utf-8")
        (self.input_dir / "task.md").write_text("Synthetic structural-test task.\n", encoding="utf-8")

    def test_inventories_nested_files_and_preserves_entire_contract(self):
        contract = {
            "type": "object",
            "required": ["answer", "status"],
            "properties": {
                "answer": {"type": "string"},
                "status": {"enum": ["partial", "complete"]},
            },
            "additionalProperties": False,
        }
        case = {"case_id": "SYNTHETIC-ONLY", "output_contract": contract}
        self.write_case(case)
        note = self.input_dir / "nested" / "notes.txt"
        note.write_text("synthetic inventory sentinel\n", encoding="utf-8")

        manifest_path, manifest = input_manifest.build_manifest(self.input_dir, self.work_dir)

        self.assertTrue(manifest_path.is_file())
        self.assertEqual(manifest["case_id"], "SYNTHETIC-ONLY")
        self.assertEqual(manifest["output_contract"], contract)
        self.assertTrue(manifest["inventory_complete"])
        paths = {row["path"] for row in manifest["files_and_entries"]}
        self.assertEqual(paths, {"case.json", "task.md", "nested/notes.txt"})
        note_row = next(row for row in manifest["files_and_entries"] if row["path"] == "nested/notes.txt")
        expected = hashlib.sha256(note.read_bytes()).hexdigest()
        self.assertEqual(note_row["sha256"], expected)
        self.assertFalse((self.root / "output" / "result.json").exists())

    def test_missing_contract_is_explicit_and_not_invented(self):
        self.write_case({"case_id": "SYNTHETIC-ONLY"})

        _, manifest = input_manifest.build_manifest(self.input_dir, self.work_dir)

        self.assertFalse(manifest["output_contract_present"])
        self.assertIsNone(manifest["output_contract"])
        self.assertFalse(manifest["inventory_complete"])
        self.assertTrue(any("no output_contract" in issue for issue in manifest["issues"]))

    def test_null_contract_is_captured_but_marked_unusable(self):
        self.write_case({"case_id": "SYNTHETIC-ONLY", "output_contract": None})

        _, manifest = input_manifest.build_manifest(self.input_dir, self.work_dir)

        self.assertIsNone(manifest["output_contract"])
        self.assertFalse(manifest["output_contract_present"])
        self.assertFalse(manifest["inventory_complete"])
        self.assertTrue(any("output_contract is null" in issue for issue in manifest["issues"]))

    def test_malformed_case_json_keeps_inventory_but_marks_failure(self):
        (self.input_dir / "case.json").write_text("{bad json", encoding="utf-8")
        (self.input_dir / "task.md").write_text("Synthetic task.\n", encoding="utf-8")
        (self.input_dir / "nested" / "evidence.txt").write_text("synthetic only\n", encoding="utf-8")

        _, manifest = input_manifest.build_manifest(self.input_dir, self.work_dir)

        self.assertFalse(manifest["inventory_complete"])
        self.assertIsNone(manifest["case_id"])
        self.assertIsNone(manifest["output_contract"])
        self.assertIn("nested/evidence.txt", {row["path"] for row in manifest["files_and_entries"]})
        self.assertTrue(any("cannot parse case.json" in issue for issue in manifest["issues"]))


if __name__ == "__main__":
    unittest.main(verbosity=2)
