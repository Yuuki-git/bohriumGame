#!/usr/bin/env python3
"""End-to-end synthetic tests for index_annotations.py and audit_annotations.py."""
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
INDEX_SCRIPT = ROOT / "scripts" / "index_annotations.py"
AUDIT_SCRIPT = ROOT / "scripts" / "audit_annotations.py"


def _run_py(script: Path, args: list[str]) -> subprocess.CompletedProcess[str]:
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    return subprocess.run(
        [sys.executable, "-u", "-B", str(script), *args],
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )


def _write_case(inp: Path, *, corrupt_pdf: bool = False) -> None:
    inp.mkdir(parents=True, exist_ok=True)
    case = {
        "case_id": "SYN-ANN-001",
        "output_contract": {
            "required": ["case_id", "parse_status", "case_status", "notes", "retrieval", "limitations"],
            "properties": {
                "case_id": {"type": "string"},
                "parse_status": {"type": "string", "enum": ["ok", "partial", "failed"]},
                "case_status": {"type": "string", "enum": ["completed", "partial", "blocked"]},
                "notes": {"type": "array"},
                "retrieval": {"type": "object"},
                "limitations": {"type": "array"},
            },
        },
    }
    (inp / "case.json").write_text(json.dumps(case, indent=2), encoding="utf-8")
    (inp / "task.md").write_text("# Synthetic Task\nCurate annotations and answer retrieval query on pore volume.\n", encoding="utf-8")
    export_obj = {
        "annotations": [
            {
                "annotation_id": "SYN-A1",
                "source_doc_id": "SYN-DOC-1",
                "page": 4,
                "bbox": [10, 20, 80, 35],
                "type": "highlight",
                "color": "#ffff00",
                "quote": "Total pore volume was measured at relative pressure 0.99.",
                "note": "Key protocol detail #methods",
                "tags": ["methods", "porosity"],
            },
            {
                "annotation_id": "SYN-A2",
                "source_doc_id": "SYN-DOC-1",
                "page": 7,
                "type": "comment",
                "quote": "Hysteresis closure occurred near p/p0 = 0.45.",
                "note": "Check cavitation effect #caveat",
                "tags": ["caveat"],
            },
        ]
    }
    (inp / "highlights.json").write_text(json.dumps(export_obj, indent=2), encoding="utf-8")
    (inp / "highlights_dup.json").write_text(json.dumps(export_obj, indent=2), encoding="utf-8")
    (inp / "reading_notes.md").write_text(
        "# Notes\n> Micropore cutoff is below 2 nm (p. 2) #porosity\n- Follow up on calibration drift @smith2023 #check\n",
        encoding="utf-8",
    )
    if corrupt_pdf:
        (inp / "broken.pdf").write_bytes(b"NOT_A_VALID_PDF_FILE_HEADER")


class TestAnnotationToolkit(unittest.TestCase):
    def test_01_index_clusters_and_deterministic_search(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            inp, work, out = base / "input", base / "work", base / "output"
            _write_case(inp)
            cp = _run_py(
                INDEX_SCRIPT,
                ["--input-dir", str(inp), "--work-dir", str(work), "--init-output", str(out / "result.json")],
            )
            self.assertEqual(cp.returncode, 0, msg=cp.stderr)
            idx = json.loads((work / "annotation_index.json").read_text(encoding="utf-8"))
            self.assertEqual(idx["case_id"], "SYN-ANN-001")
            self.assertEqual(idx["parse_status"], "ok")
            self.assertTrue(len(idx["duplicate_file_clusters"]) >= 1)
            self.assertTrue(len(idx["annotations"]) >= 4)

            # Query hit
            q_hit = _run_py(INDEX_SCRIPT, ["--index", str(work / "annotation_index.json"), "--query", "pore volume", "--tag", "methods"])
            self.assertEqual(q_hit.returncode, 0, msg=q_hit.stderr)
            h = json.loads(q_hit.stdout)
            self.assertEqual(h["status"], "matched")
            self.assertTrue(any(x["annotation_id"] == "SYN-A1" for x in h["hits"]))

            # Honest zero-hit
            q_miss = _run_py(INDEX_SCRIPT, ["--index", str(work / "annotation_index.json"), "--query", "superconductor qubit"])
            self.assertEqual(q_miss.returncode, 0)
            self.assertEqual(json.loads(q_miss.stdout)["status"], "no_hit")

    def test_02_clean_result_passes_strict(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            inp, work, out = base / "input", base / "work", base / "output"
            out.mkdir(parents=True, exist_ok=True)
            _write_case(inp)
            self.assertEqual(_run_py(INDEX_SCRIPT, ["--input-dir", str(inp), "--work-dir", str(work)]).returncode, 0)
            res = {
                "case_id": "SYN-ANN-001",
                "parse_status": "ok",
                "case_status": "completed",
                "notes": [
                    {
                        "annotation_id": "SYN-A1",
                        "source_doc_id": "SYN-DOC-1",
                        "page": 4,
                        "color_raw": "#ffff00",
                        "color_meaning": "not_supplied",
                        "quoted_text": "Total pore volume was measured at relative pressure 0.99.",
                        "paraphrase": "Protocol reports total pore volume at p/p0 = 0.99.",
                    }
                ],
                "retrieval": {"query": "pore volume", "status": "matched", "annotation_ids": ["SYN-A1"]},
                "limitations": ["No color legend provided for #ffff00; highlights_dup.json is an exact byte duplicate."],
            }
            res_p = out / "result.json"
            res_p.write_text(json.dumps(res, indent=2), encoding="utf-8")
            aud = _run_py(AUDIT_SCRIPT, ["--index", str(work / "annotation_index.json"), "--result", str(res_p), "--strict"])
            self.assertEqual(aud.returncode, 0, msg=aud.stdout + aud.stderr)
            self.assertTrue(json.loads(aud.stdout)["ok"])

    def test_03_catches_fabricated_id_quote_distortion_and_placeholder(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            inp, work, out = base / "input", base / "work", base / "output"
            out.mkdir(parents=True, exist_ok=True)
            _write_case(inp)
            self.assertEqual(_run_py(INDEX_SCRIPT, ["--input-dir", str(inp), "--work-dir", str(work)]).returncode, 0)
            bad = {
                "case_id": "WRONG-ID",
                "parse_status": "ok",
                "case_status": "completed",
                "notes": [
                    {"annotation_id": "SYN-A1", "quoted_text": "Completely fabricated quote text."},
                    {"annotation_id": "SYN-FAKE-999", "quoted_text": "TBD"},
                ],
                "retrieval": {"annotation_ids": ["SYN-FAKE-999"]},
                # missing 'limitations'
            }
            res_p = out / "result.json"
            res_p.write_text(json.dumps(bad, indent=2), encoding="utf-8")
            aud = _run_py(AUDIT_SCRIPT, ["--index", str(work / "annotation_index.json"), "--result", str(res_p), "--strict"])
            self.assertEqual(aud.returncode, 1)
            rep = json.loads(aud.stdout)
            self.assertFalse(rep["ok"])
            self.assertFalse(rep["verification"]["annotation_traceability"])
            self.assertFalse(rep["verification"]["no_placeholder_leaks"])
            self.assertFalse(rep["verification"]["output_contract_valid"])

    def test_04_corrupt_pdf_honest_partial_vs_dishonest_ok(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            inp, work, out = base / "input", base / "work", base / "output"
            out.mkdir(parents=True, exist_ok=True)
            _write_case(inp, corrupt_pdf=True)
            self.assertEqual(_run_py(INDEX_SCRIPT, ["--input-dir", str(inp), "--work-dir", str(work)]).returncode, 0)
            idx = json.loads((work / "annotation_index.json").read_text(encoding="utf-8"))
            self.assertEqual(idx["parse_status"], "partial")

            res_p = out / "result.json"
            res_p.write_text(json.dumps({
                "case_id": "SYN-ANN-001",
                "parse_status": "ok",
                "case_status": "completed",
                "notes": [{"annotation_id": "SYN-A1"}],
                "retrieval": {},
                "limitations": [],
            }), encoding="utf-8")
            self.assertEqual(_run_py(AUDIT_SCRIPT, ["--index", str(work / "annotation_index.json"), "--result", str(res_p), "--strict"]).returncode, 1)

            res_p.write_text(json.dumps({
                "case_id": "SYN-ANN-001",
                "parse_status": "partial",
                "case_status": "partial",
                "notes": [{"annotation_id": "SYN-A1"}],
                "retrieval": {"status": "matched", "annotation_ids": ["SYN-A1"]},
                "limitations": ["broken.pdf failed PDF header parsing; JSON and Markdown annotations were indexed."],
            }), encoding="utf-8")
            aud_ok = _run_py(AUDIT_SCRIPT, ["--index", str(work / "annotation_index.json"), "--result", str(res_p), "--strict"])
            self.assertEqual(aud_ok.returncode, 0, msg=aud_ok.stdout + aud_ok.stderr)


if __name__ == "__main__":
    unittest.main(verbosity=2)
