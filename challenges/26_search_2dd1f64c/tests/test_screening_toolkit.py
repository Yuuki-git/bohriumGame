#!/usr/bin/env python3
"""Synthetic-only tests for Ch26 Literature Screening toolkit."""
from __future__ import annotations

import json
import pathlib
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import intake_screening_set as iss  # noqa: E402
import audit_screening_result as asr  # noqa: E402


class ScreeningToolkitTests(unittest.TestCase):
    def _make_case(self, tmp: pathlib.Path) -> pathlib.Path:
        inp = tmp / "input"
        inp.mkdir()
        (inp / "case.json").write_text(json.dumps({
            "case_id": "SYNTH-SCR-01",
            "output_contract": {
                "case_id": "SYNTH-SCR-01",
                "parse_status": "ok|partial|failed",
                "case_status": "completed|partial|blocked|failed",
                "candidates": [],
                "summary": "Brief screening summary",
            },
        }), encoding="utf-8")
        (inp / "task.md").write_text("Screen finite candidate set for aqueous CO2 electroreduction.", encoding="utf-8")
        (inp / "records.json").write_text(json.dumps({
            "candidates": [
                {"record_id": "R1", "title": "Cu catalysts for aqueous CO2 electroreduction", "abstract": "We study copper electrodes in aqueous KHCO3 electrolyte for CO2 reduction.", "doi": "10.1000/co2.1"},
                {"record_id": "R2", "title": "Gas-phase methane steam reforming on Ni", "abstract": "Nickel catalyst for dry and steam methane reforming at 800 C.", "doi": "10.1000/ch4.2"},
                {"record_id": "R3", "title": "Title-only record on copper surfaces", "abstract": ""},
            ]
        }), encoding="utf-8")
        return inp

    def test_intake_preserves_order_and_tags_title_only_records(self):
        with tempfile.TemporaryDirectory() as td:
            inp = self._make_case(pathlib.Path(td))
            intake = iss.inspect_screening_set(inp)
            self.assertEqual(intake["candidate_ids"], ["R1", "R2", "R3"])
            by_id = {c["record_id"]: c for c in intake["candidates"]}
            self.assertTrue(by_id["R1"]["abstract_available"])
            self.assertFalse(by_id["R3"]["abstract_available"])

    def test_auditor_checks_preservation_exclusion_evidence_and_overclaims(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = pathlib.Path(td)
            inp = self._make_case(tmp)
            out = tmp / "output"
            out.mkdir()
            intake = iss.inspect_screening_set(inp)
            good = {
                "case_id": "SYNTH-SCR-01",
                "parse_status": "ok",
                "case_status": "completed",
                "candidates": [
                    {"record_id": "R1", "disposition": "directly relevant", "evidence": "copper electrodes in aqueous KHCO3 for CO2 reduction", "locator": "records.json#R1"},
                    {"record_id": "R2", "disposition": "not relevant", "evidence": "methane steam reforming at 800 C fails CO2 electroreduction criterion", "locator": "records.json#R2"},
                    {"record_id": "R3", "disposition": "unresolved", "evidence": "abstract missing; title-only", "locator": "records.json#R3"},
                ],
                "summary": "Screened 3 supplied candidates; finite set does not prove no relevant literature exists elsewhere.",
            }
            rep = asr.audit_screening_result(intake, good, out)
            self.assertTrue(rep["passed"], msg=json.dumps(rep, indent=2))

            bad = {
                "case_id": "SYNTH-SCR-01",
                "parse_status": "ok",
                "case_status": "completed",
                "candidates": [
                    {"record_id": "R1", "disposition": "directly relevant", "evidence": "matched", "locator": "records.json#R1"},
                    {"record_id": "R2", "disposition": "not relevant", "evidence": "", "locator": ""},
                ],
                "summary": "Ranked by citation count; proves no relevant literature exists.",
            }
            rep_bad = asr.audit_screening_result(intake, bad, out)
            self.assertFalse(rep_bad["passed"])
            joined = json.dumps(rep_bad["errors"])
            self.assertIn("silently dropped supplied candidates", joined)
            self.assertIn("missing failed-criterion evidence", joined)
            self.assertIn("epistemic boundary violation", joined)


if __name__ == "__main__":
    unittest.main(verbosity=2)
