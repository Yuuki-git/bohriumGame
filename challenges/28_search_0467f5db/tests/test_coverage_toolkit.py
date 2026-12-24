#!/usr/bin/env python3
"""End-to-end synthetic tests for audit_coverage_packet.py and verify_coverage_result.py."""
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
INTAKE_SCRIPT = ROOT / "scripts" / "audit_coverage_packet.py"
VERIFY_SCRIPT = ROOT / "scripts" / "verify_coverage_result.py"


def _run_py(script: Path, args: list[str]) -> subprocess.CompletedProcess[str]:
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    return subprocess.run(
        [sys.executable, "-u", "-B", str(script), *args],
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )


def _write_case(inp: Path, *, corrupt_json: bool = False) -> None:
    inp.mkdir(parents=True, exist_ok=True)
    case = {
        "case_id": "SYN-COV-001",
        "output_contract": {
            "required": ["case_id", "parse_status", "case_status", "coverage_runs", "misses", "limitations"],
            "properties": {
                "case_id": {"type": "string"},
                "parse_status": {"type": "string", "enum": ["ok", "partial", "failed"]},
                "case_status": {"type": "string", "enum": ["completed", "partial", "blocked"]},
                "coverage_runs": {"type": "array"},
                "misses": {"type": "array"},
                "limitations": {"type": "array"},
            },
        },
    }
    (inp / "case.json").write_text(json.dumps(case, indent=2), encoding="utf-8")
    (inp / "task.md").write_text("# Task\nCompute coverage against known_set.json across supplied responses.\n", encoding="utf-8")
    known = [
        {"work_id": "K1", "doi": "https://doi.org/10.9999/syn.k1.", "title": "Porous Carbon Synthesis", "year": 2022},
        {"work_id": "K2", "doi": "10.9999/syn.k2", "title": "Adsorption Hysteresis Review", "year": 2023},
        {"work_id": "K3", "doi": "10.9999/syn.k3", "title": "Micropore Width Measurement", "year": 2024},
    ]
    (inp / "known_set.json").write_text(json.dumps({"known_set": known}, indent=2), encoding="utf-8")
    r1 = {"message": {"items": [{"DOI": "10.9999/SYN.K1", "title": ["Porous Carbon Synthesis"], "issued": {"date-parts": [[2022]]}}]}}
    r2 = {
        "resultList": {
            "result": [
                {"id": "E1", "doi": "10.9999/syn.k1", "title": "Porous Carbon Synthesis", "pubYear": "2022"},
                {"id": "E2", "doi": "10.9999/syn.k2", "title": "Adsorption Hysteresis Review", "pubYear": "2023"},
            ]
        }
    }
    (inp / "run1_crossref_response.json").write_text(json.dumps(r1, indent=2), encoding="utf-8")
    (inp / "run2_epmc_response.json").write_text(json.dumps(r2, indent=2), encoding="utf-8")
    if corrupt_json:
        (inp / "run3_search_broken.json").write_text("{BROKEN_JSON", encoding="utf-8")


class TestCoverageToolkit(unittest.TestCase):
    def test_01_intake_normalizes_doi_and_computes_frozen_denominator_gains(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            inp, work, out = base / "input", base / "work", base / "output"
            _write_case(inp)
            cp = _run_py(
                INTAKE_SCRIPT,
                ["--input-dir", str(inp), "--work-dir", str(work), "--init-output", str(out / "result.json")],
            )
            self.assertEqual(cp.returncode, 0, msg=cp.stderr)
            intake = json.loads((work / "coverage_intake.json").read_text(encoding="utf-8"))
            self.assertEqual(intake["case_id"], "SYN-COV-001")
            self.assertEqual(intake["parse_status"], "ok")
            cum = intake["coverage_preview"]["cumulative"]
            self.assertEqual(len(cum), 2)
            # Run 1 matches K1 (1/3); Run 2 repeats K1 and adds K2 -> net_new=1, cumulative=2/3, denominator stays 3
            self.assertEqual(cum[0]["denominator"], 3)
            self.assertEqual(cum[0]["cumulative_matched_count"], 1)
            self.assertEqual(cum[1]["denominator"], 3)
            self.assertEqual(cum[1]["net_new_ids"], ["K2"])
            self.assertEqual(cum[1]["cumulative_matched_count"], 2)

    def test_02_clean_result_passes_strict(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            inp, work, out = base / "input", base / "work", base / "output"
            out.mkdir(parents=True, exist_ok=True)
            _write_case(inp)
            self.assertEqual(_run_py(INTAKE_SCRIPT, ["--input-dir", str(inp), "--work-dir", str(work)]).returncode, 0)
            res_p = out / "result.json"
            res_p.write_text(json.dumps({
                "case_id": "SYN-COV-001",
                "parse_status": "ok",
                "case_status": "completed",
                "coverage_runs": [
                    {"run": "run1_crossref_response.json", "denominator": 3, "matched_count": 1, "coverage": 0.3333},
                    {"run": "run2_epmc_response.json", "denominator": 3, "matched_count": 2, "coverage": 0.6667},
                ],
                "misses": [{"known_id": "K3", "state": "not_located", "category": "terminology_gap", "next_action": "proposed / not executed"}],
                "limitations": ["Offline local responses only; no live remote database query performed."],
            }, indent=2), encoding="utf-8")
            aud = _run_py(VERIFY_SCRIPT, ["--intake", str(work / "coverage_intake.json"), "--result", str(res_p), "--strict"])
            self.assertEqual(aud.returncode, 0, msg=aud.stdout + aud.stderr)
            self.assertTrue(json.loads(aud.stdout)["ok"])

    def test_03_catches_inflated_coverage_overclaim_and_placeholder(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            inp, work, out = base / "input", base / "work", base / "output"
            out.mkdir(parents=True, exist_ok=True)
            _write_case(inp)
            self.assertEqual(_run_py(INTAKE_SCRIPT, ["--input-dir", str(inp), "--work-dir", str(work)]).returncode, 0)
            res_p = out / "result.json"
            res_p.write_text(json.dumps({
                "case_id": "SYN-COV-001",
                "parse_status": "ok",
                "case_status": "completed",
                "coverage_runs": [{"denominator": 3, "matched_count": 4, "coverage": 1.33}],
                "misses": [{"note": "TBD; executed live Crossref API call to confirm."}],
                # missing limitations
            }, indent=2), encoding="utf-8")
            aud = _run_py(VERIFY_SCRIPT, ["--intake", str(work / "coverage_intake.json"), "--result", str(res_p), "--strict"])
            self.assertEqual(aud.returncode, 1)
            rep = json.loads(aud.stdout)
            self.assertFalse(rep["ok"])
            self.assertFalse(rep["verification"]["coverage_math_valid"])
            self.assertFalse(rep["verification"]["offline_boundary_respected"])
            self.assertFalse(rep["verification"]["no_placeholder_leaks"])
            self.assertFalse(rep["verification"]["output_contract_valid"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
