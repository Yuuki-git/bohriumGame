#!/usr/bin/env python3
"""End-to-end synthetic tests for patent_corpus_intake.py and audit_patent_result.py."""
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
INTAKE_SCRIPT = ROOT / "scripts" / "patent_corpus_intake.py"
AUDIT_SCRIPT = ROOT / "scripts" / "audit_patent_result.py"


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
        "case_id": "SYN-PAT-001",
        "output_contract": {
            "required": ["case_id", "parse_status", "case_status", "patent_records", "legal_status_note", "limitations"],
            "properties": {
                "case_id": {"type": "string"},
                "parse_status": {"type": "string", "enum": ["ok", "partial", "failed"]},
                "case_status": {"type": "string", "enum": ["completed", "partial", "blocked"]},
                "patent_records": {"type": "array"},
                "legal_status_note": {"type": "string"},
                "limitations": {"type": "array"},
            },
        },
    }
    (inp / "case.json").write_text(json.dumps(case, indent=2), encoding="utf-8")
    (inp / "task.md").write_text("# Task\nAudit supplied synthetic patent records and scientific paper.\n", encoding="utf-8")
    pat_obj = {
        "patents": [
            {
                "record_id": "PAT-1",
                "publication_number": "US 20230000001 A1",
                "application_number": "US17/900001",
                "priority_number": "US63/100001",
                "ipc": ["H01M 4/505"],
            }
        ]
    }
    (inp / "patents_snapshot.json").write_text(json.dumps(pat_obj, indent=2), encoding="utf-8")
    (inp / "wo_ocr_excerpt.txt").write_text("WO2022123456A1 OCR merged claim excerpt for synthetic boundary test.\n", encoding="utf-8")
    (inp / "comparison_paper.md").write_text("# Technical Comparison\nDOI: 10.9999/syn.tech.paper\n", encoding="utf-8")
    (inp / "uspto_facsimile_1.pdf").write_bytes(b"%PDF-1.4\n%Synthetic minimal header\n%%EOF\n")


class TestPatentToolkit(unittest.TestCase):
    def test_01_intake_separates_branches_ids_and_register_absence(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            inp, work, out = base / "input", base / "work", base / "output"
            _write_case(inp)
            cp = _run_py(
                INTAKE_SCRIPT,
                ["--input-dir", str(inp), "--work-dir", str(work), "--init-output", str(out / "result.json")],
            )
            self.assertEqual(cp.returncode, 0, msg=cp.stderr)
            intake = json.loads((work / "patent_intake.json").read_text(encoding="utf-8"))
            self.assertEqual(intake["case_id"], "SYN-PAT-001")
            self.assertEqual(intake["parse_status"], "ok")
            self.assertFalse(intake["official_legal_register_present"])
            self.assertTrue(len(intake["structured_records"]) == 1)
            self.assertEqual(intake["structured_records"][0]["publication_number_norm"], "US20230000001A1")
            self.assertTrue(len(intake["ocr_boundary_warnings"]) >= 1)
            self.assertIn("10.9999/syn.tech.paper", intake["detected_dois"])

    def test_02_clean_bounded_result_passes_strict(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            inp, work, out = base / "input", base / "work", base / "output"
            out.mkdir(parents=True, exist_ok=True)
            _write_case(inp)
            self.assertEqual(_run_py(INTAKE_SCRIPT, ["--input-dir", str(inp), "--work-dir", str(work)]).returncode, 0)
            res_p = out / "result.json"
            res_p.write_text(json.dumps({
                "case_id": "SYN-PAT-001",
                "parse_status": "ok",
                "case_status": "completed",
                "patent_records": [{"record_id": "PAT-1", "publication_number": "US 20230000001 A1", "application_number": "US17/900001"}],
                "legal_status_note": "No dated official register supplied; current legal status is not established.",
                "limitations": ["WO OCR boundary retained pending facsimile review; observed links are not exhaustive families."],
            }, indent=2), encoding="utf-8")
            aud = _run_py(AUDIT_SCRIPT, ["--intake", str(work / "patent_intake.json"), "--result", str(res_p), "--strict"])
            self.assertEqual(aud.returncode, 0, msg=aud.stdout + aud.stderr)
            self.assertTrue(json.loads(aud.stdout)["ok"])

    def test_03_catches_uncertified_legal_status_fto_overclaim_and_placeholder(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            inp, work, out = base / "input", base / "work", base / "output"
            out.mkdir(parents=True, exist_ok=True)
            _write_case(inp)
            self.assertEqual(_run_py(INTAKE_SCRIPT, ["--input-dir", str(inp), "--work-dir", str(work)]).returncode, 0)
            res_p = out / "result.json"
            res_p.write_text(json.dumps({
                "case_id": "SYN-PAT-001",
                "parse_status": "ok",
                "case_status": "completed",
                "patent_records": [{"note": "TBD; confirms freedom to operate for all products."}],
                "legal_status_note": "Patent is currently active and enforceable.",
                # missing limitations
            }, indent=2), encoding="utf-8")
            aud = _run_py(AUDIT_SCRIPT, ["--intake", str(work / "patent_intake.json"), "--result", str(res_p), "--strict"])
            self.assertEqual(aud.returncode, 1)
            rep = json.loads(aud.stdout)
            self.assertFalse(rep["ok"])
            self.assertFalse(rep["verification"]["legal_status_restraint"])
            self.assertFalse(rep["verification"]["boundary_restraint"])
            self.assertFalse(rep["verification"]["no_placeholder_leaks"])
            self.assertFalse(rep["verification"]["output_contract_valid"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
