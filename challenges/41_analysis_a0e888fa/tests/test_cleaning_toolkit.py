#!/usr/bin/env python3
"""End-to-end synthetic tests for scan_table_faults.py and audit_cleaning.py."""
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
SCAN_SCRIPT = ROOT / "scripts" / "scan_table_faults.py"
AUDIT_SCRIPT = ROOT / "scripts" / "audit_cleaning.py"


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
        "case_id": "SYN-CLN-001",
        "output_contract": {
            "required": ["case_id", "parse_status", "case_status", "change_log", "limitations"],
            "properties": {
                "case_id": {"type": "string"},
                "parse_status": {"type": "string", "enum": ["ok", "partial", "failed"]},
                "case_status": {"type": "string", "enum": ["completed", "partial", "blocked"]},
                "change_log": {"type": "array"},
                "limitations": {"type": "array"},
            },
        },
    }
    (inp / "case.json").write_text(json.dumps(case, indent=2), encoding="utf-8")
    (inp / "task.md").write_text("# Task\nClean encoding faults in agg_table.csv per workorder; do not impute NA.\n", encoding="utf-8")
    (inp / "workorder.md").write_text("Rule R1: convert Unicode minus and comma decimal; keep NA untouched.\n", encoding="utf-8")
    lines = [
        "row_id,metric,value,unit",
        'R1,SYN-M1,"\u22121\u00a0234,5",mg/L',
        "R2,SYN-M1,NA,mg/L",
        "R3,SYN-M2, 42.5 ,µg/L",
    ]
    (inp / "agg_table.csv").write_text("\n".join(lines) + "\n", encoding="utf-8")


class TestCleaningToolkit(unittest.TestCase):
    def test_01_scan_detects_encoding_locale_and_whitespace_faults(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            inp, work, out = base / "input", base / "work", base / "output"
            _write_case(inp)
            cp = _run_py(
                SCAN_SCRIPT,
                ["--input-dir", str(inp), "--work-dir", str(work), "--init-output", str(out / "result.json")],
            )
            self.assertEqual(cp.returncode, 0, msg=cp.stderr)
            scan = json.loads((work / "cleaning_scan.json").read_text(encoding="utf-8"))
            self.assertEqual(scan["case_id"], "SYN-CLN-001")
            self.assertEqual(scan["parse_status"], "ok")
            fc = scan["tables"]["agg_table.csv"]["fault_counts"]
            self.assertIn("unicode_minus_or_dash", fc)
            self.assertIn("comma_decimal_or_locale_space", fc)
            self.assertIn("nbsp_or_zero_width_char", fc)
            self.assertIn("leading_or_trailing_whitespace", fc)
            self.assertIn("micro_sign_u00b5", fc)
            self.assertEqual(json.loads((out / "result.json").read_text(encoding="utf-8"))["case_status"], "partial")

    def test_02_clean_output_and_csv_pass_strict(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            inp, work, out = base / "input", base / "work", base / "output"
            out.mkdir(parents=True, exist_ok=True)
            _write_case(inp)
            self.assertEqual(_run_py(SCAN_SCRIPT, ["--input-dir", str(inp), "--work-dir", str(work)]).returncode, 0)

            cleaned_csv = out / "cleaned.csv"
            cleaned_csv.write_text(
                "row_id,metric,value,unit\nR1,SYN-M1,-1234.5,mg/L\nR2,SYN-M1,NA,mg/L\nR3,SYN-M2,42.5,μg/L\n",
                encoding="utf-8",
            )
            res_p = out / "result.json"
            res_p.write_text(json.dumps({
                "case_id": "SYN-CLN-001",
                "parse_status": "ok",
                "case_status": "completed",
                "change_log": [
                    {"row_id": "R1", "column": "value", "raw_token": "\u22121\u00a0234,5", "new_value": "-1234.5", "rule_id": "R1"},
                ],
                "limitations": ["Published aggregate table transcription; NA at R2 preserved unfilled."],
            }, indent=2), encoding="utf-8")
            aud = _run_py(
                AUDIT_SCRIPT,
                [
                    "--scan", str(work / "cleaning_scan.json"),
                    "--result", str(res_p),
                    "--cleaned-csv", str(cleaned_csv),
                    "--source-table", "agg_table.csv",
                    "--strict",
                ],
            )
            self.assertEqual(aud.returncode, 0, msg=aud.stdout + aud.stderr)
            self.assertTrue(json.loads(aud.stdout)["ok"])

    def test_03_catches_silent_imputation_and_placeholder_strict(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            inp, work, out = base / "input", base / "work", base / "output"
            out.mkdir(parents=True, exist_ok=True)
            _write_case(inp)
            self.assertEqual(_run_py(SCAN_SCRIPT, ["--input-dir", str(inp), "--work-dir", str(work)]).returncode, 0)

            # Silent imputation: NA replaced by 0
            bad_csv = out / "cleaned_bad.csv"
            bad_csv.write_text(
                "row_id,metric,value,unit\nR1,SYN-M1,-1234.5,mg/L\nR2,SYN-M1,0,mg/L\nR3,SYN-M2,42.5,μg/L\n",
                encoding="utf-8",
            )
            res_p = out / "result.json"
            res_p.write_text(json.dumps({
                "case_id": "SYN-CLN-001",
                "parse_status": "ok",
                "case_status": "completed",
                "change_log": [{"note": "TBD"}],
                "limitations": ["None"],
            }, indent=2), encoding="utf-8")
            aud = _run_py(
                AUDIT_SCRIPT,
                [
                    "--scan", str(work / "cleaning_scan.json"),
                    "--result", str(res_p),
                    "--cleaned-csv", str(bad_csv),
                    "--source-table", "agg_table.csv",
                    "--strict",
                ],
            )
            self.assertEqual(aud.returncode, 1)
            rep = json.loads(aud.stdout)
            self.assertFalse(rep["ok"])
            self.assertFalse(rep["verification"]["no_silent_imputation"])
            self.assertFalse(rep["verification"]["no_placeholder_leaks"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
