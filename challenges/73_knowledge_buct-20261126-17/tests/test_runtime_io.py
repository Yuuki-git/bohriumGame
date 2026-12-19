"""Offline synthetic-only filesystem tests; temporary fixtures are not case data."""
from __future__ import annotations
import json
import sys
import tempfile
import unittest
from argparse import Namespace
from pathlib import Path

PACKAGE_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PACKAGE_ROOT))
from src.reconcile import ReconcileError, run_from_files  # noqa: E402

class SyntheticRuntimeIoTests(unittest.TestCase):
    def test_inventory_contract_preservation_and_read_only_input(self) -> None:
        with tempfile.TemporaryDirectory(prefix="synthetic-graph-case-") as temp:
            base = Path(temp)
            input_root, output_root = base / "input", base / "output"
            input_root.mkdir(); output_root.mkdir()
            case = {"case_id": "SYNTHETIC-IO-ONLY", "output_contract": {"nested": [1, {"keep": True}]}}
            graph = {"nodes": [{"id": "s1", "label": "Synthetic Node"}], "edges": []}
            ledger = {"schema_version": "local-graph-proposals/1.0", "nodes": [], "edges": []}
            content = {
                "case.json": json.dumps(case, ensure_ascii=False),
                "graph.json": json.dumps(graph, ensure_ascii=False),
                "source.txt": "Synthetic exact sentence.",
                "ledger.json": json.dumps(ledger, ensure_ascii=False),
            }
            for name, value in content.items():
                (input_root / name).write_text(value, encoding="utf-8", newline="")
            graph_before = (input_root / "graph.json").read_bytes()
            args = Namespace(input_root=str(input_root), case_json="case.json", graph_json="graph.json",
                             source_text="source.txt", ledger_json="ledger.json",
                             output=str(output_root / "result.json"))
            report = run_from_files(args)
            saved = json.loads((output_root / "result.json").read_text(encoding="utf-8"))
            self.assertEqual(report["case_id"], "SYNTHETIC-IO-ONLY")
            self.assertEqual(saved["output_contract"], case["output_contract"])
            self.assertEqual(len(saved["input_provenance"]["inventory"]), 4)
            self.assertEqual((input_root / "graph.json").read_bytes(), graph_before)
            self.assertFalse(saved["observed_graph"]["graph_mutated"])
            with self.assertRaisesRegex(ReconcileError, "output_must_not_already_exist"):
                run_from_files(args)

if __name__ == "__main__":
    unittest.main(verbosity=2)
