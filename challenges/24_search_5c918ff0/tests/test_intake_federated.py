#!/usr/bin/env python3
"""Synthetic-only tests for Ch24-search intake_federated_case.py."""
from __future__ import annotations

import json
import pathlib
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import intake_federated_case as ifc  # noqa: E402


class IntakeFederatedTests(unittest.TestCase):
    def test_hashes_inputs_and_separates_exact_doi_from_title_manual_review(self):
        with tempfile.TemporaryDirectory() as td:
            inp = pathlib.Path(td) / "input"
            inp.mkdir()
            (inp / "case.json").write_text(json.dumps({
                "case_id": "SYNTH-FED-01",
                "output_contract": {"case_id": "SYNTH-FED-01", "status": "completed|partial", "records": []},
            }), encoding="utf-8")
            (inp / "task.md").write_text("Federated search across Crossref and EuropePMC snapshots.", encoding="utf-8")
            (inp / "crossref.json").write_text(json.dumps({
                "items": [
                    {"id": "cr-1", "title": "Porous MOF membranes for CO2 separation", "DOI": "https://doi.org/10.1000/ABC.1", "year": 2023},
                    {"id": "cr-2", "title": "Catalytic hydrogenation over supported Pt clusters", "year": 2024},
                ]
            }), encoding="utf-8")
            (inp / "epmc.csv").write_text(
                "id,title,doi,year\nepmc-1,Porous MOF membranes for CO2 separation,10.1000/abc.1,2023\nepmc-2,Catalytic hydrogenation over supported Pt clusters,,2024\n",
                encoding="utf-8",
            )

            intake = ifc.inspect_federated_case(inp)
            self.assertEqual(intake["parse_status"], "ok")
            self.assertEqual(intake["contract"]["case_id"], "SYNTH-FED-01")
            dp = intake["dedup_preview"]
            self.assertEqual(dp["total_records_indexed"], 4)
            self.assertEqual(len(dp["exact_doi_duplicate_groups"]), 1)
            self.assertEqual(dp["exact_doi_duplicate_groups"][0]["normalized_doi"], "10.1000/abc.1")
            self.assertEqual(len(dp["manual_review_title_overlap_groups"]), 1)
            self.assertEqual(dp["manual_review_title_overlap_groups"][0]["decision"], "manual_review")


if __name__ == "__main__":
    unittest.main(verbosity=2)
