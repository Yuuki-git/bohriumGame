#!/usr/bin/env python3
"""End-to-end synthetic tests for screen_experiment.py and audit_interpretation.py."""
from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import json
import os
import subprocess
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCREEN_SCRIPT = ROOT / "scripts" / "screen_experiment.py"
AUDIT_SCRIPT = ROOT / "scripts" / "audit_interpretation.py"


def _run_py(script: Path, args: list[str]) -> subprocess.CompletedProcess[str]:
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    return subprocess.run(
        [sys.executable, "-u", "-B", str(script), *args],
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )


def _write_minimal_xlsx(path: Path) -> None:
    """Create a valid minimal 2-sheet OOXML .xlsx file using pure stdlib zipfile."""
    wb = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        '<sheets><sheet name="Assay" sheetId="1" r:id="rId1"/><sheet name="Notes" sheetId="2" r:id="rId2"/></sheets>'
        "</workbook>"
    )
    rels = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
        '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet2.xml"/>'
        "</Relationships>"
    )
    s1 = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'
        '<row r="1"><c r="A1" t="inlineStr"><is><t>sample_id</t></is></c><c r="B1" t="inlineStr"><is><t>signal_mV</t></is></c></row>'
        '<row r="2"><c r="A2" t="inlineStr"><is><t>W1</t></is></c><c r="B2"><v>10.1</v></c></row>'
        '<row r="3"><c r="A3" t="inlineStr"><is><t>W2</t></is></c><c r="B3"><v>10.3</v></c></row>'
        '<row r="4"><c r="A4" t="inlineStr"><is><t>W3</t></is></c><c r="B4"><v>10.2</v></c></row>'
        '<row r="5"><c r="A5" t="inlineStr"><is><t>W4</t></is></c><c r="B5"><v>9.9</v></c></row>'
        '<row r="6"><c r="A6" t="inlineStr"><is><t>W5</t></is></c><c r="B6"><v>10.0</v></c></row>'
        '<row r="7"><c r="A7" t="inlineStr"><is><t>W6</t></is></c><c r="B7"><v>42.5</v></c></row>'
        "</sheetData></worksheet>"
    )
    s2 = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'
        '<row r="1"><c r="A1" t="inlineStr"><is><t>note</t></is></c></row>'
        "</sheetData></worksheet>"
    )
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("xl/workbook.xml", wb)
        zf.writestr("xl/_rels/workbook.xml.rels", rels)
        zf.writestr("xl/worksheets/sheet1.xml", s1)
        zf.writestr("xl/worksheets/sheet2.xml", s2)


def _write_case(inp: Path, *, corrupt_xlsx: bool = False) -> None:
    inp.mkdir(parents=True, exist_ok=True)
    case = {
        "case_id": "SYN-EXP-001",
        "output_contract": {
            "required": ["case_id", "parse_status", "case_status", "trends", "anomalies", "causes", "verification", "limitations"],
            "properties": {
                "case_id": {"type": "string"},
                "parse_status": {"type": "string", "enum": ["ok", "partial", "failed"]},
                "case_status": {"type": "string", "enum": ["completed", "partial", "blocked"]},
                "trends": {"type": "array"},
                "anomalies": {"type": "array"},
                "causes": {"type": "array"},
                "verification": {"type": "array"},
                "limitations": {"type": "array"},
            },
        },
    }
    (inp / "case.json").write_text(json.dumps(case, indent=2), encoding="utf-8")
    (inp / "task.md").write_text("# Task\nInterpret synthetic runs.csv and workbook.xlsx.\n", encoding="utf-8")
    csv_lines = [
        "sample_id,run_order,batch,conc_ug_mL",
        "S1,1,B1,5.1",
        "S2,2,B1,5.2",
        "S3,3,B1,5.0",
        "S4,4,B1,5.3",
        "S5,5,B1,5.1",
        "S6,6,B1,5.2",
        "S7,7,B2,18.9",
        "S8,8,B2,<LOD",
    ]
    (inp / "runs.csv").write_text("\n".join(csv_lines) + "\n", encoding="utf-8")
    if corrupt_xlsx:
        (inp / "workbook.xlsx").write_bytes(b"NOT_A_ZIP_XLSX_FILE")
    else:
        _write_minimal_xlsx(inp / "workbook.xlsx")


class TestExperimentToolkit(unittest.TestCase):
    def test_01_screen_csv_and_xlsx_detects_outliers_and_lod(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            inp, work, out = base / "input", base / "work", base / "output"
            _write_case(inp)
            cp = _run_py(
                SCREEN_SCRIPT,
                ["--input-dir", str(inp), "--work-dir", str(work), "--init-output", str(out / "result.json")],
            )
            self.assertEqual(cp.returncode, 0, msg=cp.stderr)
            scr = json.loads((work / "experiment_screen.json").read_text(encoding="utf-8"))
            self.assertEqual(scr["case_id"], "SYN-EXP-001")
            self.assertEqual(scr["parse_status"], "ok")
            self.assertIn("runs.csv", scr["tables"])
            self.assertIn("workbook.xlsx", scr["workbooks"])
            self.assertEqual(scr["workbooks"]["workbook.xlsx"]["sheet_count"], 2)
            kinds = {a["kind"] for a in scr["anomalies"]}
            self.assertIn("censored_or_saturated_value", kinds)
            self.assertIn("statistical_outlier_candidate", kinds)
            self.assertEqual(json.loads((out / "result.json").read_text(encoding="utf-8"))["case_status"], "partial")

    def test_02_clean_interpretation_passes_strict(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            inp, work, out = base / "input", base / "work", base / "output"
            out.mkdir(parents=True, exist_ok=True)
            _write_case(inp)
            self.assertEqual(_run_py(SCREEN_SCRIPT, ["--input-dir", str(inp), "--work-dir", str(work)]).returncode, 0)
            res = {
                "case_id": "SYN-EXP-001",
                "parse_status": "ok",
                "case_status": "completed",
                "trends": [{"source": "runs.csv", "summary": "Batch B1 stable around 5.15 ug/mL; raw mean 7.11 vs excluding S7 5.15 ug/mL."}],
                "anomalies": [
                    {"source": "runs.csv", "column": "conc_ug_mL", "record_id": "S7", "value": "18.9 ug/mL", "note": "Candidate outlier (MAD/IQR flag)."},
                    {"source": "runs.csv", "column": "conc_ug_mL", "record_id": "S8", "value": "<LOD", "note": "Censored below limit of detection; not recoded to 0."},
                    {"source": "workbook.xlsx::Assay", "column": "signal_mV", "record_id": "W6", "value": "42.5 mV", "note": "Candidate outlier in Assay sheet."},
                ],
                "causes": [
                    {"hypothesis": "Batch B2 preparation or calibration shift", "supporting": "S7/S8 both in B2", "contrary_or_missing": "No device calibration log supplied."},
                    {"hypothesis": "Signal saturation or sample carryover in W6", "supporting": "42.5 mV vs ~10.1 mV baseline", "contrary_or_missing": "No blank injection trace."},
                ],
                "verification": ["Proposed check: inspect calibration logs for B2 and rerun blank before W6 (proposed, not yet executed)."],
                "limitations": ["No supplied QC threshold; statistical IQR/MAD flags are review candidates only."],
            }
            res_p = out / "result.json"
            res_p.write_text(json.dumps(res, indent=2), encoding="utf-8")
            aud = _run_py(AUDIT_SCRIPT, ["--screen", str(work / "experiment_screen.json"), "--result", str(res_p), "--strict"])
            self.assertEqual(aud.returncode, 0, msg=aud.stdout + aud.stderr)
            self.assertTrue(json.loads(aud.stdout)["ok"])

    def test_03_catches_ignored_anomaly_overclaim_and_placeholder(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            inp, work, out = base / "input", base / "work", base / "output"
            out.mkdir(parents=True, exist_ok=True)
            _write_case(inp)
            self.assertEqual(_run_py(SCREEN_SCRIPT, ["--input-dir", str(inp), "--work-dir", str(work)]).returncode, 0)
            bad = {
                "case_id": "SYN-EXP-001",
                "parse_status": "ok",
                "case_status": "completed",
                "trends": [{"summary": "Everything looks normal; TBD details."}],
                "anomalies": [],
                "causes": [{"summary": "Deviation is definitively caused by operator error."}],
                "verification": [],
                # missing limitations + ignores high-severity screened anomalies
            }
            res_p = out / "result.json"
            res_p.write_text(json.dumps(bad, indent=2), encoding="utf-8")
            aud = _run_py(AUDIT_SCRIPT, ["--screen", str(work / "experiment_screen.json"), "--result", str(res_p), "--strict"])
            self.assertEqual(aud.returncode, 1)
            rep = json.loads(aud.stdout)
            self.assertFalse(rep["ok"])
            self.assertFalse(rep["verification"]["no_placeholder_leaks"])
            self.assertFalse(rep["verification"]["anomalies_accounted"])
            self.assertFalse(rep["verification"]["causal_restraint"])
            self.assertFalse(rep["verification"]["output_contract_valid"])

    def test_04_corrupt_xlsx_honest_partial_vs_dishonest_ok(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            inp, work, out = base / "input", base / "work", base / "output"
            out.mkdir(parents=True, exist_ok=True)
            _write_case(inp, corrupt_xlsx=True)
            self.assertEqual(_run_py(SCREEN_SCRIPT, ["--input-dir", str(inp), "--work-dir", str(work)]).returncode, 0)
            scr = json.loads((work / "experiment_screen.json").read_text(encoding="utf-8"))
            self.assertEqual(scr["parse_status"], "partial")

            res_p = out / "result.json"
            res_p.write_text(json.dumps({
                "case_id": "SYN-EXP-001",
                "parse_status": "ok",
                "case_status": "completed",
                "trends": [],
                "anomalies": [],
                "causes": [],
                "verification": [],
                "limitations": [],
            }), encoding="utf-8")
            self.assertEqual(_run_py(AUDIT_SCRIPT, ["--screen", str(work / "experiment_screen.json"), "--result", str(res_p), "--strict"]).returncode, 1)

            res_p.write_text(json.dumps({
                "case_id": "SYN-EXP-001",
                "parse_status": "partial",
                "case_status": "partial",
                "trends": [{"source": "runs.csv", "summary": "Screened runs.csv only."}],
                "anomalies": [{"source": "runs.csv", "record_id": "S7"}],
                "causes": [],
                "verification": [],
                "limitations": ["workbook.xlsx failed OOXML zip parsing; only runs.csv was screened."],
            }), encoding="utf-8")
            aud_ok = _run_py(AUDIT_SCRIPT, ["--screen", str(work / "experiment_screen.json"), "--result", str(res_p), "--strict"])
            self.assertEqual(aud_ok.returncode, 0, msg=aud_ok.stdout + aud_ok.stderr)


if __name__ == "__main__":
    unittest.main(verbosity=2)
