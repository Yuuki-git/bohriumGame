#!/usr/bin/env python3
"""End-to-end synthetic tests for ingest_papers.py and audit_synthesis.py."""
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
INGEST_SCRIPT = ROOT / "scripts" / "ingest_papers.py"
AUDIT_SCRIPT = ROOT / "scripts" / "audit_synthesis.py"


def _run_py(script: Path, args: list[str]) -> subprocess.CompletedProcess[str]:
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    return subprocess.run(
        [sys.executable, "-u", "-B", str(script), *args],
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )


def _write_synthetic_corpus(inp: Path, *, include_corrupt_pdf: bool = False, include_duplicate: bool = False) -> None:
    inp.mkdir(parents=True, exist_ok=True)
    case = {
        "case_id": "SYN-SYNTH-001",
        "title": "Synthetic Multi-Paper Synthesis",
        "output_contract": {
            "required": [
                "case_id",
                "parse_status",
                "case_status",
                "papers",
                "comparison_matrix",
                "conflicts",
                "synthesis_summary",
            ],
            "properties": {
                "case_id": {"type": "string"},
                "parse_status": {"type": "string", "enum": ["ok", "partial", "failed"]},
                "case_status": {"type": "string", "enum": ["completed", "partial", "blocked"]},
                "papers": {"type": "array"},
                "comparison_matrix": {"type": "array"},
                "conflicts": {"type": "array"},
                "synthesis_summary": {"type": "string"},
            },
        },
    }
    (inp / "case.json").write_text(json.dumps(case, indent=2), encoding="utf-8")
    (inp / "task.md").write_text(
        "# Task\nCompare supplied synthetic papers on adsorption capacity, comparability, and conflicts.\n",
        encoding="utf-8",
    )
    p1_text = (
        "# Synthetic Study A: Porous Carbon Adsorption\n"
        "DOI: 10.9999/syn.paper.a\n"
        "Published 2023.\n\n"
        "## Methods\n"
        "[para-a1] Batch adsorption measured at 25 degC and pH 7.0 using n=3 replicates.\n\n"
        "## Results\n"
        "[para-a2] Maximum adsorption capacity reached 142.5 mg/g (Table 1); recovery rate was 94.2%.\n"
        "Table 1: Adsorption capacity of Carbon-A at 25 degC.\n"
    )
    (inp / "paper_a.md").write_text(p1_text, encoding="utf-8")
    if include_duplicate:
        (inp / "paper_a_copy.md").write_text(p1_text, encoding="utf-8")

    p2_obj = {
        "document_id": "DOC-SYN-B",
        "title": "Synthetic Study B: Modified Carbon Under Acidic Conditions",
        "doi": "10.9999/syn.paper.b",
        "year": 2024,
        "sections": [
            {
                "heading": "Methods",
                "paragraphs": [
                    {
                        "paragraph_id": "para-b1",
                        "text": "Measurements performed at 35 degC and pH 4.0; BET surface area was not reported.",
                    }
                ],
            },
            {
                "heading": "Results",
                "paragraphs": [
                    {
                        "paragraph_id": "para-b2",
                        "text": "Adsorption capacity was 0.85 mmol/g and declined after 5 cycles, contradicting stable cycling reported in Carbon-A.",
                    }
                ],
            },
        ],
    }
    (inp / "paper_b.json").write_text(json.dumps(p2_obj, indent=2), encoding="utf-8")
    if include_corrupt_pdf:
        (inp / "paper_c_corrupt.pdf").write_bytes(b"%PDF-1.4\nCORRUPT_BINARY_TRUNCATED")


class TestSynthesisToolkit(unittest.TestCase):
    def test_01_structure_and_scripts_hygiene(self):
        skill = (ROOT / "SKILL.md").read_text(encoding="utf-8")
        self.assertTrue(skill.startswith("---\n"))
        for token in ("ingest_papers.py", "audit_synthesis.py", "--strict", "## Workflow", "## Validation"):
            self.assertIn(token, skill)
        for rel in ("scripts/ingest_papers.py", "scripts/audit_synthesis.py"):
            txt = (ROOT / rel).read_text(encoding="utf-8")
            self.assertIn("sys.dont_write_bytecode = True", txt)
        gh = (ROOT / "GITHUB_URL.txt").read_text(encoding="utf-8").strip().splitlines()
        self.assertTrue(gh[0].startswith("https://github.com/"))

    def test_02_ingest_md_json_and_detect_duplicates(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            inp, work = base / "input", base / "work"
            _write_synthetic_corpus(inp, include_duplicate=True)
            cp = _run_py(INGEST_SCRIPT, ["--input-dir", str(inp), "--work-dir", str(work)])
            self.assertEqual(cp.returncode, 0, msg=cp.stderr)
            manifest = json.loads((work / "corpus_manifest.json").read_text(encoding="utf-8"))
            self.assertEqual(manifest["case_id"], "SYN-SYNTH-001")
            self.assertEqual(manifest["overall_parse_status"], "ok")
            self.assertEqual(len(manifest["papers"]), 3)
            self.assertTrue(len(manifest.get("duplicate_candidates") or []) >= 1)
            self.assertTrue((work / "extracted").is_dir())

    def test_03_clean_synthesis_passes_strict(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            inp, work, out = base / "input", base / "work", base / "output"
            out.mkdir(parents=True, exist_ok=True)
            _write_synthetic_corpus(inp)
            self.assertEqual(_run_py(INGEST_SCRIPT, ["--input-dir", str(inp), "--work-dir", str(work)]).returncode, 0)
            manifest = json.loads((work / "corpus_manifest.json").read_text(encoding="utf-8"))
            pids = [p["paper_id"] for p in manifest["papers"]]
            self.assertEqual(len(pids), 2)

            result = {
                "case_id": "SYN-SYNTH-001",
                "parse_status": "ok",
                "case_status": "completed",
                "papers": [
                    {"paper_id": pids[0], "source_file": manifest["papers"][0]["rel_path"], "status": "included"},
                    {"paper_id": pids[1], "source_file": manifest["papers"][1]["rel_path"], "status": "included"},
                ],
                "comparison_matrix": [
                    {
                        "dimension": "adsorption_capacity",
                        "comparability": "non_comparable",
                        "comparability_note": "Different units (mg/g vs mmol/g) and conditions (25 degC pH 7.0 vs 35 degC pH 4.0); not directly pooled.",
                        "entries": [
                            {"paper_id": pids[0], "value": "142.5 mg/g", "unit": "mg/g", "locator": "Results / para-a2 / Table 1"},
                            {"paper_id": pids[1], "value": "0.85 mmol/g", "unit": "mmol/g", "locator": "Results / para-b2"},
                        ],
                    },
                    {
                        "dimension": "bet_surface_area",
                        "comparability": "unreported",
                        "entries": [
                            {"paper_id": pids[0], "value": "not_reported", "locator": "Methods / para-a1"},
                            {"paper_id": pids[1], "value": "not_reported", "locator": "Methods / para-b1"},
                        ],
                    },
                ],
                "conflicts": [
                    {
                        "topic": "cycling_stability",
                        "contributing_papers": [pids[0], pids[1]],
                        "evidence": [
                            {"paper_id": pids[0], "locator": "Results / para-a2", "claim": "94.2% recovery"},
                            {"paper_id": pids[1], "locator": "Results / para-b2", "claim": "declined after 5 cycles"},
                        ],
                        "resolution": "Unresolved conflict across distinct pH/temperature conditions.",
                    }
                ],
                "synthesis_summary": "Compared both synthetic papers (p < 0.05 not applicable here); capacities are in different units (mg/g vs mmol/g) and therefore kept separate rather than pooled.",
            }
            res_path = out / "result.json"
            res_path.write_text(json.dumps(result, indent=2), encoding="utf-8")
            aud = _run_py(
                AUDIT_SCRIPT,
                ["--manifest", str(work / "corpus_manifest.json"), "--result", str(res_path), "--strict"],
            )
            self.assertEqual(aud.returncode, 0, msg=aud.stdout + aud.stderr)
            rep = json.loads(aud.stdout)
            self.assertTrue(rep["ok"], msg=rep)
            self.assertEqual(rep["errors"], [])

    def test_04_missing_paper_fabricated_id_placeholder_and_contract_fail_strict(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            inp, work, out = base / "input", base / "work", base / "output"
            out.mkdir(parents=True, exist_ok=True)
            _write_synthetic_corpus(inp)
            self.assertEqual(_run_py(INGEST_SCRIPT, ["--input-dir", str(inp), "--work-dir", str(work)]).returncode, 0)
            manifest = json.loads((work / "corpus_manifest.json").read_text(encoding="utf-8"))
            p0 = manifest["papers"][0]["paper_id"]

            bad = {
                "case_id": "WRONG-SYN-ID",
                "parse_status": "ok",
                "case_status": "completed",
                "papers": [{"paper_id": p0}, {"paper_id": "P99"}],
                "comparison_matrix": [{"paper_id": "P99", "value": "100 mg/g"}],
                "conflicts": [],
                "synthesis_summary": "TBD synthesis summary",
            }
            res_path = out / "result.json"
            res_path.write_text(json.dumps(bad, indent=2), encoding="utf-8")
            aud = _run_py(
                AUDIT_SCRIPT,
                ["--manifest", str(work / "corpus_manifest.json"), "--result", str(res_path), "--strict"],
            )
            self.assertEqual(aud.returncode, 1)
            rep = json.loads(aud.stdout)
            self.assertFalse(rep["ok"])
            self.assertTrue(len(rep["errors"]) >= 3, msg=rep["errors"])

    def test_05_corrupt_pdf_honest_partial_vs_dishonest_completed(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            inp, work, out = base / "input", base / "work", base / "output"
            out.mkdir(parents=True, exist_ok=True)
            _write_synthetic_corpus(inp, include_corrupt_pdf=True)
            cp = _run_py(INGEST_SCRIPT, ["--input-dir", str(inp), "--work-dir", str(work)])
            self.assertEqual(cp.returncode, 0, msg=cp.stderr)
            manifest = json.loads((work / "corpus_manifest.json").read_text(encoding="utf-8"))
            self.assertEqual(manifest["overall_parse_status"], "partial")

            pids = [p["paper_id"] for p in manifest["papers"]]
            dishonest = {
                "case_id": "SYN-SYNTH-001",
                "parse_status": "ok",
                "case_status": "completed",
                "papers": [{"paper_id": pid} for pid in pids],
                "comparison_matrix": [],
                "conflicts": [],
                "synthesis_summary": "All three papers parsed completely.",
            }
            res_path = out / "result.json"
            res_path.write_text(json.dumps(dishonest, indent=2), encoding="utf-8")
            aud_bad = _run_py(
                AUDIT_SCRIPT,
                ["--manifest", str(work / "corpus_manifest.json"), "--result", str(res_path), "--strict"],
            )
            self.assertEqual(aud_bad.returncode, 1)

            honest = {
                "case_id": "SYN-SYNTH-001",
                "parse_status": "partial",
                "case_status": "partial",
                "papers": [
                    {"paper_id": p["paper_id"], "status": "excluded_unreadable" if p["parse_status"] == "failed" else "included", "reason": p.get("parse_error") or "readable"}
                    for p in manifest["papers"]
                ],
                "comparison_matrix": [
                    {
                        "dimension": "adsorption_capacity",
                        "comparability": "non_comparable",
                        "entries": [
                            {"paper_id": p["paper_id"], "value": "not_extractable" if p["parse_status"] == "failed" else "reported", "locator": "file_status" if p["parse_status"] == "failed" else "Results"}
                            for p in manifest["papers"]
                        ],
                    }
                ],
                "conflicts": [],
                "synthesis_summary": "Synthesized the two readable synthetic papers; paper_c_corrupt.pdf failed to parse and is disclosed as unreadable.",
            }
            res_path.write_text(json.dumps(honest, indent=2), encoding="utf-8")
            aud_good = _run_py(
                AUDIT_SCRIPT,
                ["--manifest", str(work / "corpus_manifest.json"), "--result", str(res_path), "--strict"],
            )
            self.assertEqual(aud_good.returncode, 0, msg=aud_good.stdout + aud_good.stderr)


if __name__ == "__main__":
    unittest.main(verbosity=2)
