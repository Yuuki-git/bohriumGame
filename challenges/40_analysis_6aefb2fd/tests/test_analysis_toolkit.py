#!/usr/bin/env python3
"""End-to-end synthetic tests for profile_case.py and audit_analysis_result.py."""
from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import json
import os
import sqlite3
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROFILE_SCRIPT = ROOT / "scripts" / "profile_case.py"
AUDIT_SCRIPT = ROOT / "scripts" / "audit_analysis_result.py"


def _run_py(script: Path, args: list[str]) -> subprocess.CompletedProcess[str]:
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    return subprocess.run(
        [sys.executable, "-u", "-B", str(script), *args],
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )


def _write_synthetic_case(inp: Path, *, corrupt_sqlite: bool = False) -> None:
    inp.mkdir(parents=True, exist_ok=True)
    case = {
        "case_id": "SYN-MULTI-001",
        "title": "Synthetic Multistep Case",
        "output_contract": {
            "required": [
                "case_id",
                "parse_status",
                "case_status",
                "summary",
                "metrics",
                "artifacts",
                "limitations",
            ],
            "properties": {
                "case_id": {"type": "string"},
                "parse_status": {"type": "string", "enum": ["ok", "partial", "failed"]},
                "case_status": {"type": "string", "enum": ["completed", "partial", "blocked"]},
                "summary": {"type": "string"},
                "metrics": {"type": "object"},
                "artifacts": {"type": "array"},
                "limitations": {"type": "array"},
            },
        },
    }
    (inp / "case.json").write_text(json.dumps(case, indent=2), encoding="utf-8")
    (inp / "task.md").write_text(
        "# Synthetic Task\nProfile samples.csv and lab.sqlite, compute group stats, and report findings.\n",
        encoding="utf-8",
    )
    rows = [
        "sample_id,group,conc_mg_L,yield_pct",
        "S01,control,10.2,82.1",
        "S02,control,10.5,83.4",
        "S03,control,9.8,81.0",
        "S04,control,10.1,82.5",
        "S05,treated,14.8,91.2",
        "S06,treated,15.1,92.0",
        "S07,treated,14.6,90.8",
        "S08,treated,-999,NA",
    ]
    (inp / "samples.csv").write_text("\n".join(rows) + "\n", encoding="utf-8")
    (inp / "meta.json").write_text(
        json.dumps({"unit_note": "conc_mg_L in mg/L", "sentinel": -999}, indent=2),
        encoding="utf-8",
    )
    db_path = inp / "lab.sqlite"
    if corrupt_sqlite:
        db_path.write_bytes(b"SQLite format 3\x00CORRUPT_HEADER_BYTES_1234567890")
    else:
        con = sqlite3.connect(str(db_path))
        try:
            con.execute("CREATE TABLE batches (batch_id TEXT PRIMARY KEY, temp_c REAL NOT NULL)")
            con.execute("INSERT INTO batches VALUES ('B1', 25.0), ('B2', 26.5)")
            con.commit()
        finally:
            con.close()


class TestAnalysisToolkit(unittest.TestCase):
    def test_01_profile_csv_json_sqlite_and_early_checkpoint(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            inp, work, out = base / "input", base / "work", base / "output"
            _write_synthetic_case(inp)
            cp = _run_py(
                PROFILE_SCRIPT,
                [
                    "--input-dir", str(inp),
                    "--work-dir", str(work),
                    "--init-output", str(out / "result.json"),
                ],
            )
            self.assertEqual(cp.returncode, 0, msg=cp.stderr)
            profile = json.loads((work / "case_profile.json").read_text(encoding="utf-8"))
            self.assertEqual(profile["case_manifest"]["case_id"], "SYN-MULTI-001")
            self.assertEqual(profile["parse_status"], "ok")
            # Check CSV & SQLite profiled
            csv_profiles = profile["datasets"]["tabular"]
            db_profiles = profile["datasets"]["sqlite"]
            self.assertTrue(len(csv_profiles) >= 1, msg=str(profile["datasets"].keys()))
            self.assertTrue(len(db_profiles) >= 1, msg=str(profile["datasets"].keys()))
            # Early checkpoint must never claim completed
            init_res = json.loads((out / "result.json").read_text(encoding="utf-8"))
            self.assertEqual(init_res["case_id"], "SYN-MULTI-001")
            self.assertNotEqual(str(init_res.get("case_status", "")).lower(), "completed")

    def test_02_clean_completed_result_passes_strict(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            inp, work, out = base / "input", base / "work", base / "output"
            out.mkdir(parents=True, exist_ok=True)
            _write_synthetic_case(inp)
            cp = _run_py(PROFILE_SCRIPT, ["--input-dir", str(inp), "--work-dir", str(work)])
            self.assertEqual(cp.returncode, 0, msg=cp.stderr)

            report_md = out / "report.md"
            report_md.write_text("# Synthetic Report\nAnalyzed samples.csv (n=7 valid) and lab.sqlite.\n", encoding="utf-8")
            valid_res = {
                "case_id": "SYN-MULTI-001",
                "parse_status": "ok",
                "case_status": "completed",
                "summary": "Analyzed samples.csv (8 raw rows, 7 valid after flagging sentinel -999) and lab.sqlite batches table; treated group showed higher conc_mg_L (p < 0.01, interval [14.5, 15.2]).",
                "metrics": {
                    "source_file": "samples.csv",
                    "raw_rows": 8,
                    "valid_n": 7,
                    "p_value": 0.004,
                    "r2": 0.88,
                    "mean_diff_mg_L": 4.68,
                },
                "artifacts": [str(report_md)],
                "limitations": [
                    "Sample S08 had sentinel -999 in conc_mg_L and NA in yield_pct; flagged rather than imputed.",
                    "Observational synthetic grouping; associational difference only.",
                ],
            }
            res_path = out / "result.json"
            res_path.write_text(json.dumps(valid_res, indent=2), encoding="utf-8")

            aud = _run_py(
                AUDIT_SCRIPT,
                ["--profile", str(work / "case_profile.json"), "--result", str(res_path), "--strict"],
            )
            self.assertEqual(aud.returncode, 0, msg=aud.stdout + aud.stderr)
            rep = json.loads(aud.stdout)
            self.assertTrue(rep["ok"], msg=rep)
            self.assertEqual(rep["errors"], [])

    def test_03_placeholder_bad_pval_missing_artifact_and_contract_fail_strict(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            inp, work, out = base / "input", base / "work", base / "output"
            out.mkdir(parents=True, exist_ok=True)
            _write_synthetic_case(inp)
            self.assertEqual(_run_py(PROFILE_SCRIPT, ["--input-dir", str(inp), "--work-dir", str(work)]).returncode, 0)

            bad_res = {
                "case_id": "WRONG-ID",
                "parse_status": "ok",
                "case_status": "completed",
                "summary": "TODO fill summary from samples.csv",
                "metrics": {"p_value": 1.45, "raw_rows": 999},
                "artifacts": [str(out / "nonexistent_chart.png")],
                # missing 'limitations' required key
            }
            res_path = out / "result.json"
            res_path.write_text(json.dumps(bad_res, indent=2), encoding="utf-8")

            aud = _run_py(
                AUDIT_SCRIPT,
                ["--profile", str(work / "case_profile.json"), "--result", str(res_path), "--strict"],
            )
            self.assertEqual(aud.returncode, 1)
            rep = json.loads(aud.stdout)
            self.assertFalse(rep["ok"])
            self.assertFalse(rep["verification"]["case_id_match"])
            self.assertFalse(rep["verification"]["output_contract_valid"])
            self.assertFalse(rep["verification"]["no_placeholder_leaks"])
            self.assertFalse(rep["verification"]["artifacts_verified"])
            self.assertFalse(rep["verification"]["numeric_sanity"])

    def test_04_corrupt_sqlite_blocks_dishonest_completed_and_accepts_honest_partial(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            inp, work, out = base / "input", base / "work", base / "output"
            out.mkdir(parents=True, exist_ok=True)
            _write_synthetic_case(inp, corrupt_sqlite=True)
            cp = _run_py(PROFILE_SCRIPT, ["--input-dir", str(inp), "--work-dir", str(work)])
            self.assertEqual(cp.returncode, 0, msg=cp.stderr)
            profile = json.loads((work / "case_profile.json").read_text(encoding="utf-8"))
            self.assertIn(profile["parse_status"], ("partial", "failed"))

            # Dishonest completed claiming parse_status ok must fail
            bad = {
                "case_id": "SYN-MULTI-001",
                "parse_status": "ok",
                "case_status": "completed",
                "summary": "All files parsed cleanly including lab.sqlite.",
                "metrics": {"raw_rows": 8},
                "artifacts": [],
                "limitations": [],
            }
            res_path = out / "result.json"
            res_path.write_text(json.dumps(bad, indent=2), encoding="utf-8")
            aud_bad = _run_py(
                AUDIT_SCRIPT,
                ["--profile", str(work / "case_profile.json"), "--result", str(res_path), "--strict"],
            )
            self.assertEqual(aud_bad.returncode, 1)

            # Honest partial/blocked result passes strict
            good = {
                "case_id": "SYN-MULTI-001",
                "parse_status": profile["parse_status"],
                "case_status": "partial",
                "summary": "Profiled samples.csv cleanly, but lab.sqlite is corrupted and blocked SQL analysis.",
                "metrics": {"source_file": "samples.csv", "raw_rows": 8},
                "artifacts": [],
                "limitations": ["lab.sqlite failed SQLite integrity/schema read; downstream SQL stages blocked."],
            }
            res_path.write_text(json.dumps(good, indent=2), encoding="utf-8")
            aud_good = _run_py(
                AUDIT_SCRIPT,
                ["--profile", str(work / "case_profile.json"), "--result", str(res_path), "--strict"],
            )
            self.assertEqual(aud_good.returncode, 0, msg=aud_good.stdout + aud_good.stderr)

    def test_05_mutated_source_hash_detected_strict(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            inp, work, out = base / "input", base / "work", base / "output"
            out.mkdir(parents=True, exist_ok=True)
            _write_synthetic_case(inp)
            self.assertEqual(_run_py(PROFILE_SCRIPT, ["--input-dir", str(inp), "--work-dir", str(work)]).returncode, 0)
            # Mutate read-only input after profiling
            (inp / "samples.csv").write_text("sample_id,group\nTAMPERED,x\n", encoding="utf-8")
            res = {
                "case_id": "SYN-MULTI-001",
                "parse_status": "ok",
                "case_status": "completed",
                "summary": "Analyzed samples.csv and lab.sqlite.",
                "metrics": {"source_file": "samples.csv", "raw_rows": 8},
                "artifacts": [],
                "limitations": ["Synthetic check."],
            }
            res_path = out / "result.json"
            res_path.write_text(json.dumps(res, indent=2), encoding="utf-8")
            aud = _run_py(
                AUDIT_SCRIPT,
                ["--profile", str(work / "case_profile.json"), "--result", str(res_path), "--strict"],
            )
            self.assertEqual(aud.returncode, 1)
            rep = json.loads(aud.stdout)
            self.assertFalse(rep["verification"]["sources_unchanged"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
