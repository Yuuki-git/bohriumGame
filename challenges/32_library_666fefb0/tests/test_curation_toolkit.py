#!/usr/bin/env python3
"""End-to-end synthetic tests for inventory_and_dedup.py and audit_curation.py."""
from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PLAN_SCRIPT = ROOT / "scripts" / "inventory_and_dedup.py"
AUDIT_SCRIPT = ROOT / "scripts" / "audit_curation.py"


def _run_py(script: Path, args: list[str]) -> subprocess.CompletedProcess[str]:
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    return subprocess.run(
        [sys.executable, "-u", "-B", str(script), *args],
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )


def _write_case(inp: Path) -> None:
    inp.mkdir(parents=True, exist_ok=True)
    case = {
        "case_id": "SYN-LIB-001",
        "output_contract": {
            "required": ["case_id", "parse_status", "case_status", "records", "relations", "rename_plan", "limitations"],
            "properties": {
                "case_id": {"type": "string"},
                "parse_status": {"type": "string", "enum": ["ok", "partial", "failed"]},
                "case_status": {"type": "string", "enum": ["completed", "partial", "blocked"]},
                "records": {"type": "array"},
                "relations": {"type": "array"},
                "rename_plan": {"type": "array"},
                "limitations": {"type": "array"},
            },
        },
    }
    (inp / "case.json").write_text(json.dumps(case, indent=2), encoding="utf-8")
    (inp / "task.md").write_text("# Task\nClassify, deduplicate, and create collision-safe rename plan.\n", encoding="utf-8")
    rec_a = {"title": "Porous Carbon Gas Adsorption Benchmarks", "author": "Smith, A.", "year": 2024, "doi": "10.9999/syn.lib.1"}
    (inp / "paper_published.json").write_text(json.dumps(rec_a, indent=2), encoding="utf-8")
    (inp / "paper_copy.json").write_text(json.dumps(rec_a, indent=2), encoding="utf-8")
    rec_pre = {"title": "Porous Carbon Gas Adsorption Benchmarks", "author": "Smith, A.", "year": 2023, "note": "arXiv preprint v1"}
    (inp / "arxiv_preprint.json").write_text(json.dumps(rec_pre, indent=2), encoding="utf-8")
    (inp / "supplementary_table.csv").write_text("sample,area_m2_g\nC1,850\n", encoding="utf-8")


class TestCurationToolkit(unittest.TestCase):
    def test_01_inventory_dedup_collision_safe_and_authorized_staging(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            inp, work, out = base / "input", base / "work", base / "output"
            _write_case(inp)
            cp = _run_py(
                PLAN_SCRIPT,
                [
                    "--input-dir", str(inp),
                    "--work-dir", str(work),
                    "--init-output", str(out / "result.json"),
                    "--apply-to", str(out / "staged"),
                ],
            )
            self.assertEqual(cp.returncode, 0, msg=cp.stderr)
            plan = json.loads((work / "library_plan.json").read_text(encoding="utf-8"))
            self.assertEqual(plan["case_id"], "SYN-LIB-001")
            self.assertEqual(plan["record_count"], 4)
            rel_types = {r["relation"] for r in plan["relations"]}
            self.assertIn("exact_byte_duplicate", rel_types)
            self.assertIn("possible_version", rel_types)
            # Collision resolved deterministically: all proposed paths unique
            targets = [x["proposed_rel_path"].lower() for x in plan["rename_plan"]]
            self.assertEqual(len(targets), len(set(targets)))
            self.assertEqual(len(plan["rollback_manifest"]), 4)
            self.assertTrue(all(x["sha256_verified"] for x in plan["rollback_manifest"]))

    def test_02_clean_result_passes_strict(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            inp, work, out = base / "input", base / "work", base / "output"
            out.mkdir(parents=True, exist_ok=True)
            _write_case(inp)
            self.assertEqual(_run_py(PLAN_SCRIPT, ["--input-dir", str(inp), "--work-dir", str(work)]).returncode, 0)
            plan = json.loads((work / "library_plan.json").read_text(encoding="utf-8"))
            res_p = out / "result.json"
            res_p.write_text(json.dumps({
                "case_id": "SYN-LIB-001",
                "parse_status": "ok",
                "case_status": "completed",
                "records": plan["records"],
                "relations": plan["relations"],
                "rename_plan": plan["rename_plan"],
                "limitations": ["Dry-run plan only; preprint vs published kept separate pending review."],
            }, indent=2), encoding="utf-8")
            aud = _run_py(AUDIT_SCRIPT, ["--plan", str(work / "library_plan.json"), "--result", str(res_p), "--strict"])
            self.assertEqual(aud.returncode, 0, msg=aud.stdout + aud.stderr)
            self.assertTrue(json.loads(aud.stdout)["ok"])

    def test_03_catches_collision_missing_file_and_placeholder_strict(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            inp, work, out = base / "input", base / "work", base / "output"
            out.mkdir(parents=True, exist_ok=True)
            _write_case(inp)
            self.assertEqual(_run_py(PLAN_SCRIPT, ["--input-dir", str(inp), "--work-dir", str(work)]).returncode, 0)
            res_p = out / "result.json"
            res_p.write_text(json.dumps({
                "case_id": "SYN-LIB-001",
                "parse_status": "ok",
                "case_status": "completed",
                "records": [{"record_id": "LIB-001", "original_rel_path": "paper_published.json"}],
                "relations": [],
                "rename_plan": [
                    {"proposed_rel_path": "dup/same_name.json"},
                    {"proposed_rel_path": "dup/same_name.json", "note": "TBD"},
                ],
                "limitations": ["None"],
            }, indent=2), encoding="utf-8")
            aud = _run_py(AUDIT_SCRIPT, ["--plan", str(work / "library_plan.json"), "--result", str(res_p), "--strict"])
            self.assertEqual(aud.returncode, 1)
            rep = json.loads(aud.stdout)
            self.assertFalse(rep["ok"])
            self.assertFalse(rep["verification"]["collision_free_names"])
            self.assertFalse(rep["verification"]["all_files_accounted"])
            self.assertFalse(rep["verification"]["no_placeholder_leaks"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
