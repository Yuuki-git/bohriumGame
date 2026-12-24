#!/usr/bin/env python3
"""Synthetic-only tests for Ch45 runtime intake and result auditor scripts."""
from __future__ import annotations

import json
import pathlib
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT))

import intake_experiment_case as iec  # noqa: E402
import audit_plan_result as apr  # noqa: E402
from tests import test_validator as tv  # noqa: E402


class PlanToolkitTests(unittest.TestCase):
    def _make_case(self, tmp: pathlib.Path) -> pathlib.Path:
        inp = tmp / "input"
        inp.mkdir()
        (inp / "case.json").write_text(json.dumps({
            "case_id": "synth-plan-001",
            "output_contract": {
                "case_id": "synth-plan-001",
                "parse_status": "ok|partial|failed",
                "case_status": "completed|partial|blocked|failed",
                "summary": "Brief plan summary",
            },
        }, indent=2), encoding="utf-8")
        (inp / "task.md").write_text("Generate three candidate experimental plans within budget and time constraints.", encoding="utf-8")
        (inp / "paper_source.md").write_text("Operating temperature range: 20 to 60 °C over 4 hours. IRB approval required.", encoding="utf-8")
        (inp / "resource_contract.md").write_text("Prospective reagent unit price: USD 120; booking window 3 days.", encoding="utf-8")
        return inp

    def test_intake_partitions_sources_and_contracts(self):
        with tempfile.TemporaryDirectory() as td:
            inp = self._make_case(pathlib.Path(td))
            intake = iec.inspect_experiment_case(inp)
            self.assertEqual(intake["parse_status"], "ok")
            self.assertIn("paper_source.md", intake["evidence_partition"]["scientific_sources"])
            self.assertIn("resource_contract.md", intake["evidence_partition"]["organizer_planning_contracts"])
            self.assertTrue(len(intake["planning_cues"]["resource_contract.md"]["prices_found"]) >= 1)
            self.assertTrue(len(intake["planning_cues"]["paper_source.md"]["domain_cues"]) >= 1)
            early = iec.build_early_partial(intake)
            self.assertEqual(early["case_status"], "partial")

    def test_auditor_passes_valid_result_with_ledger_and_blocks_overreach(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = pathlib.Path(td)
            inp = self._make_case(tmp)
            out = tmp / "output"
            out.mkdir()
            intake = iec.inspect_experiment_case(inp)

            ledger = tv.base_ledger()
            ledger["candidates"] = [tv.generated_candidate(), tv.empty_candidate("v2", "synth"), tv.empty_candidate("v3", "synth")]
            ledger_p = tmp / "ledger.json"
            ledger_p.write_text(json.dumps(ledger), encoding="utf-8")

            clean = {
                "case_id": "synth-plan-001",
                "parse_status": "ok",
                "case_status": "partial",
                "summary": "Prospective plan v1 prepared; ethics approval is pending and equipment is not yet booked.",
            }
            rep = apr.audit_plan_result(intake, clean, out, ledger_path=ledger_p)
            self.assertTrue(rep["passed"], msg=json.dumps(rep, indent=2))
            self.assertEqual(rep["checks"]["plan_ledger_arithmetic"]["status"], "pass")

            bad = {
                "case_id": "synth-plan-001",
                "parse_status": "ok",
                "case_status": "completed",
                "summary": "Experiment was performed and ethical approval is granted under standard conditions.",
            }
            rep_bad = apr.audit_plan_result(intake, bad, out, ledger_path=ledger_p)
            self.assertFalse(rep_bad["passed"])
            self.assertEqual(rep_bad["checks"]["epistemic_boundaries"]["status"], "fail")
            self.assertGreaterEqual(rep_bad["warning_count"], 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
