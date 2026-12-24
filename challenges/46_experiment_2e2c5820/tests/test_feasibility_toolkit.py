#!/usr/bin/env python3
"""Synthetic-only unit tests for Ch46 Experimental Feasibility Audit toolkit."""
from __future__ import annotations

import json
import pathlib
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import intake_feasibility_case as ifc  # noqa: E402
import audit_feasibility_result as afr  # noqa: E402


class FeasibilityToolkitTests(unittest.TestCase):
    def _make_case(self, tmp: pathlib.Path) -> pathlib.Path:
        inp = tmp / "input"
        inp.mkdir()
        (inp / "case.json").write_text(json.dumps({
            "case_id": "synth-feas-001",
            "output_contract": {
                "case_id": "synth-feas-001",
                "parse_status": "ok|partial|failed",
                "case_status": "completed|partial|blocked|failed",
                "blockers": [],
                "arithmetic_ledger": [],
                "summary": "Brief feasibility summary",
            },
        }, indent=2), encoding="utf-8")
        (inp / "task.md").write_text("Audit feasibility of candidate plan versions v1, v2, v3.", encoding="utf-8")
        (inp / "plan_v1.md").write_text("Candidate plan v1 requires 4 runs x 12 samples = 48 samples and IRB ethics approval.", encoding="utf-8")
        (inp / "organizer_contract.md").write_text("Prospective organizer contract: 10 hours facility window subject to booking.", encoding="utf-8")
        return inp

    def test_intake_detects_versions_prospective_contracts_and_ethics(self):
        with tempfile.TemporaryDirectory() as td:
            inp = self._make_case(pathlib.Path(td))
            intake = ifc.inspect_feasibility_case(inp)
            self.assertEqual(intake["parse_status"], "ok")
            self.assertIn("organizer_contract.md", intake["prospective_contract_files"])
            self.assertIn("plan_v1.md", intake["ethics_safety_cues"])
            self.assertTrue(any("v1" in v for v in intake["detected_plan_versions"]))
            early = ifc.build_early_partial(intake)
            self.assertEqual(early["case_status"], "partial")

    def test_auditor_checks_arithmetic_signoff_and_prospective_boundary(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = pathlib.Path(td)
            inp = self._make_case(tmp)
            out = tmp / "output"
            out.mkdir()
            intake = ifc.inspect_feasibility_case(inp)

            clean = {
                "case_id": "synth-feas-001",
                "parse_status": "ok",
                "case_status": "completed",
                "blockers": [
                    {
                        "id": "BLK-1",
                        "locator": "plan_v1.md line 1",
                        "human_signoff_role": "Institutional Review Board (IRB) Chair (identity not provided)",
                        "action": "Submit protocol packet for IRB ethics approval before enrollment.",
                    }
                ],
                "arithmetic_ledger": [
                    {"id": "samples_v1", "op": "mul", "operands": [4, 12], "result": 48},
                ],
                "summary": "v1 conditionally feasible pending IRB approval; prospective contract does not prove executed booking.",
            }
            rep = afr.audit_feasibility_result(intake, clean, out)
            self.assertTrue(rep["passed"], msg=json.dumps(rep, indent=2))

            bad = {
                "case_id": "synth-feas-001",
                "parse_status": "ok",
                "case_status": "completed",
                "blockers": [
                    {"id": "BLK-BAD", "locator": "", "human_signoff_role": "confirm with an expert", "action": ""}
                ],
                "arithmetic_ledger": [
                    {"id": "samples_bad", "op": "mul", "operands": [4, 12], "result": 50},
                ],
                "summary": "Prospective organizer contract confirms actual lab inventory and guarantees experimental success.",
            }
            rep_bad = afr.audit_feasibility_result(intake, bad, out)
            self.assertFalse(rep_bad["passed"])
            joined = json.dumps(rep_bad["errors"])
            self.assertIn("missing source locator", joined)
            self.assertIn("exact human sign-off role", joined)
            self.assertIn("arithmetic mismatch", joined)
            self.assertIn("prospective contract/approval boundary violation", joined)


if __name__ == "__main__":
    unittest.main(verbosity=2)
