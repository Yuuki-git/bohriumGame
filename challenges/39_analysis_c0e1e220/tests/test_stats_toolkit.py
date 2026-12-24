#!/usr/bin/env python3
"""End-to-end synthetic tests for inspect_stats_case.py, stat_checks.py, and audit_stats_result.py."""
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
INSPECT_SCRIPT = ROOT / "scripts" / "inspect_stats_case.py"
CHECKS_SCRIPT = ROOT / "scripts" / "stat_checks.py"
AUDIT_SCRIPT = ROOT / "scripts" / "audit_stats_result.py"


def _run_py(script: Path, args: list[str]) -> subprocess.CompletedProcess[str]:
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    return subprocess.run(
        [sys.executable, "-u", "-B", str(script), *args],
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )


def _write_case(inp: Path, *, corrupt_sqlite: bool = False) -> None:
    inp.mkdir(parents=True, exist_ok=True)
    case = {
        "case_id": "SYN-STAT-001",
        "output_contract": {
            "required": ["case_id", "parse_status", "case_status", "results", "limitations"],
            "properties": {
                "case_id": {"type": "string"},
                "parse_status": {"type": "string", "enum": ["ok", "partial", "failed"]},
                "case_status": {"type": "string", "enum": ["completed", "partial", "blocked"]},
                "results": {"type": "object"},
                "limitations": {"type": "array"},
            },
        },
    }
    (inp / "case.json").write_text(json.dumps(case, indent=2), encoding="utf-8")
    (inp / "task.md").write_text("# Synthetic Task\nCompare group A vs B on score_mg.\n", encoding="utf-8")
    csv_lines = [
        "subject_id,group,score_mg",
        "S1,A,10.0",
        "S2,A,10.4",
        "S3,A,9.8",
        "S4,A,10.2",
        "S5,A,10.1",
        "S6,B,14.5",
        "S7,B,15.0",
        "S8,B,14.8",
        "S9,B,15.2",
        "S10,B,14.9",
    ]
    (inp / "trial.csv").write_text("\n".join(csv_lines) + "\n", encoding="utf-8")
    db = inp / "meta.sqlite"
    if corrupt_sqlite:
        db.write_bytes(b"SQLite format 3\x00BAD_CORRUPT_HEADER")
    else:
        con = sqlite3.connect(str(db))
        try:
            con.execute("CREATE TABLE batches (batch_id TEXT PRIMARY KEY, count INT)")
            con.execute("INSERT INTO batches VALUES ('B1', 5), ('B2', 5)")
            con.commit()
        finally:
            con.close()


class TestStatsToolkit(unittest.TestCase):
    def test_01_intake_profiles_csv_sqlite_and_checkpoint(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            inp, work, out = base / "input", base / "work", base / "output"
            _write_case(inp)
            cp = _run_py(
                INSPECT_SCRIPT,
                ["--input-dir", str(inp), "--work-dir", str(work), "--init-output", str(out / "result.json")],
            )
            self.assertEqual(cp.returncode, 0, msg=cp.stderr)
            intake = json.loads((work / "stats_intake.json").read_text(encoding="utf-8"))
            self.assertEqual(intake["case_id"], "SYN-STAT-001")
            self.assertEqual(intake["parse_status"], "ok")
            self.assertIn("trial.csv", intake["datasets"]["tabular"])
            self.assertIn("meta.sqlite", intake["datasets"]["sqlite"])
            init_res = json.loads((out / "result.json").read_text(encoding="utf-8"))
            self.assertEqual(init_res["case_status"], "partial")

    def test_02_stat_checks_math_accuracy(self):
        # Two-group comparison
        cp1 = _run_py(CHECKS_SCRIPT, ["--test", "two-group", "--a", "10.0,10.4,9.8,10.2,10.1", "--b", "14.5,15.0,14.8,15.2,14.9"])
        self.assertEqual(cp1.returncode, 0, msg=cp1.stderr)
        r1 = json.loads(cp1.stdout)
        self.assertLess(r1["mean_diff"], -4.0)
        self.assertLess(r1["welch_t"]["p_value"], 0.001)
        self.assertLess(r1["mann_whitney_u"]["p_value"], 0.02)
        self.assertAlmostEqual(r1["effect_sizes"]["cliffs_delta"], -1.0, places=5)
        self.assertLess(r1["ci_95_mean_diff"][0], r1["mean_diff"])
        self.assertGreater(r1["ci_95_mean_diff"][1], r1["mean_diff"])

        # Exact 2x2 Fisher test (lady tasting tea: 4,0,0,4 -> exact two-sided p = 2/70 = 0.02857143)
        cp2 = _run_py(CHECKS_SCRIPT, ["--test", "contingency", "--counts", "4,0,0,4"])
        self.assertEqual(cp2.returncode, 0, msg=cp2.stderr)
        r2 = json.loads(cp2.stdout)
        self.assertTrue(r2["prefer_fisher_exact"])
        self.assertAlmostEqual(r2["fisher_exact"]["p_value"], 2.0 / 70.0, places=5)

        # Multiplicity adjustment (Bonferroni, Holm, BH-FDR)
        cp3 = _run_py(CHECKS_SCRIPT, ["--test", "adjust", "--pvals", "0.01,0.04,0.20"])
        self.assertEqual(cp3.returncode, 0, msg=cp3.stderr)
        r3 = json.loads(cp3.stdout)
        self.assertEqual(r3["bonferroni"], [0.03, 0.12, 0.6])
        self.assertEqual(r3["holm"], [0.03, 0.08, 0.2])
        self.assertEqual(r3["bh_fdr"], [0.03, 0.06, 0.2])

    def test_03_clean_result_passes_strict(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            inp, work, out = base / "input", base / "work", base / "output"
            out.mkdir(parents=True, exist_ok=True)
            _write_case(inp)
            self.assertEqual(_run_py(INSPECT_SCRIPT, ["--input-dir", str(inp), "--work-dir", str(work)]).returncode, 0)
            cp = _run_py(CHECKS_SCRIPT, ["--test", "two-group", "--csv", str(inp / "trial.csv"), "--value-col", "score_mg", "--group-col", "group"])
            self.assertEqual(cp.returncode, 0, msg=cp.stderr)
            stats_out = json.loads(cp.stdout)

            res = {
                "case_id": "SYN-STAT-001",
                "parse_status": "ok",
                "case_status": "completed",
                "results": {
                    "source": "trial.csv",
                    "comparison": "A vs B (score_mg)",
                    "estimate": stats_out["mean_diff"],
                    "ci_95": stats_out["ci_95_mean_diff"],
                    "p_raw": stats_out["welch_t"]["p_value"],
                    "p_adj": min(1.0, stats_out["welch_t"]["p_value"] * 2.0),
                    "hedges_g": stats_out["effect_sizes"]["hedges_g"],
                    "interpretation": "Associational difference observed (p < 0.001) on trial.csv; no causal claim made.",
                },
                "limitations": ["Small synthetic sample (n=5 per group); no randomization metadata in meta.sqlite."],
            }
            res_p = out / "result.json"
            res_p.write_text(json.dumps(res, indent=2), encoding="utf-8")
            aud = _run_py(AUDIT_SCRIPT, ["--intake", str(work / "stats_intake.json"), "--result", str(res_p), "--strict"])
            self.assertEqual(aud.returncode, 0, msg=aud.stdout + aud.stderr)
            self.assertTrue(json.loads(aud.stdout)["ok"])

    def test_04_catches_math_fallacy_placeholder_and_contract_violations(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            inp, work, out = base / "input", base / "work", base / "output"
            out.mkdir(parents=True, exist_ok=True)
            _write_case(inp)
            self.assertEqual(_run_py(INSPECT_SCRIPT, ["--input-dir", str(inp), "--work-dir", str(work)]).returncode, 0)

            bad = {
                "case_id": "WRONG-ID",
                "parse_status": "ok",
                "case_status": "completed",
                "results": {
                    "source": "trial.csv",
                    "estimate": 10.0,
                    "ci_low": 5.0,
                    "ci_high": 2.0,
                    "p_raw": 0.25,
                    "p_adj": 0.05,
                    "p_value": 1.3,
                    "note": "TBD; p=0.25 proves no difference between groups.",
                },
                # missing 'limitations'
            }
            res_p = out / "result.json"
            res_p.write_text(json.dumps(bad, indent=2), encoding="utf-8")
            aud = _run_py(AUDIT_SCRIPT, ["--intake", str(work / "stats_intake.json"), "--result", str(res_p), "--strict"])
            self.assertEqual(aud.returncode, 1)
            rep = json.loads(aud.stdout)
            self.assertFalse(rep["ok"])
            self.assertFalse(rep["verification"]["case_id_match"])
            self.assertFalse(rep["verification"]["output_contract_valid"])
            self.assertFalse(rep["verification"]["no_placeholder_leaks"])
            self.assertFalse(rep["verification"]["math_validity"])
            self.assertFalse(rep["verification"]["fallacy_guards"])

    def test_05_corrupt_sqlite_blocks_dishonest_ok_and_allows_honest_partial(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            inp, work, out = base / "input", base / "work", base / "output"
            out.mkdir(parents=True, exist_ok=True)
            _write_case(inp, corrupt_sqlite=True)
            self.assertEqual(_run_py(INSPECT_SCRIPT, ["--input-dir", str(inp), "--work-dir", str(work)]).returncode, 0)
            intake = json.loads((work / "stats_intake.json").read_text(encoding="utf-8"))
            self.assertEqual(intake["parse_status"], "partial")

            res_p = out / "result.json"
            res_p.write_text(json.dumps({
                "case_id": "SYN-STAT-001",
                "parse_status": "ok",
                "case_status": "completed",
                "results": {"source": "trial.csv"},
                "limitations": [],
            }), encoding="utf-8")
            self.assertEqual(_run_py(AUDIT_SCRIPT, ["--intake", str(work / "stats_intake.json"), "--result", str(res_p), "--strict"]).returncode, 1)

            res_p.write_text(json.dumps({
                "case_id": "SYN-STAT-001",
                "parse_status": "partial",
                "case_status": "partial",
                "results": {"source": "trial.csv"},
                "limitations": ["meta.sqlite failed header check; only trial.csv was analyzed."],
            }), encoding="utf-8")
            aud_ok = _run_py(AUDIT_SCRIPT, ["--intake", str(work / "stats_intake.json"), "--result", str(res_p), "--strict"])
            self.assertEqual(aud_ok.returncode, 0, msg=aud_ok.stdout + aud_ok.stderr)


if __name__ == "__main__":
    unittest.main(verbosity=2)
