#!/usr/bin/env python3
"""Synthetic unit tests for 24_search_5c918ff0 (query_plan.py and check_contract.py).

All fixtures below are explicitly synthetic and do not represent official case data.
"""
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.dont_write_bytecode = True

PKG_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = PKG_ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

import check_contract  # noqa: E402
import query_plan  # noqa: E402


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _valid_plan() -> dict:
    return {
        "research_question": "Synthetic test: how do porous MOF membranes separate CO2/N2?",
        "scope": {
            "date_range": "2018-2025",
            "languages": ["en"],
            "authorization_note": "synthetic_offline_snapshot",
        },
        "sources": [
            {
                "name": "Crossref",
                "authorized": True,
                "authorization_basis": "synthetic_organizer_snapshot",
                "query": "query.title=MOF+CO2+N2+membrane",
                "fields": ["DOI", "title", "author", "issued", "container-title"],
                "filters": {"from-pub-date": "2018-01-01"},
                "sort": "relevance",
                "page_limit": 20,
                "iterations": [
                    {
                        "id": "iter-1",
                        "query": "query.title=MOF+CO2+N2+membrane",
                        "purpose": "initial synthetic title search",
                    }
                ],
            },
            {
                "name": "EuropePMC",
                "authorized": True,
                "authorization_basis": "synthetic_organizer_snapshot",
                "query": 'TITLE:"MOF" AND "CO2/N2"',
                "fields": ["doi", "title", "authorString", "pubYear", "journalTitle"],
                "filters": {"PUB_YEAR": "2018-2025"},
                "sort": "RELEVANCE",
                "page_limit": 25,
                "iterations": [
                    {
                        "id": "iter-1",
                        "query": 'TITLE:"MOF" AND "CO2/N2"',
                        "purpose": "initial synthetic query",
                    }
                ],
            },
        ],
    }


def _valid_merged() -> dict:
    h_cr = _sha('{"synthetic":"crossref-response-1"}')
    h_ep = _sha('{"synthetic":"europepmc-response-1"}')
    return {
        "case_id": "SYNTH-CASE-01",
        "contract_disclosure": "non_official_local_interface",
        "parse_status": "ok",
        "case_status": "completed",
        "scope": {
            "research_question": "Synthetic MOF CO2/N2 membrane separation",
            "sources": ["Crossref", "EuropePMC"],
        },
        "source_runs": [
            {
                "source": "Crossref",
                "authorization_basis": "synthetic_offline_snapshot",
                "query": "query.title=MOF+CO2+N2",
                "iteration_id": "iter-1",
                "page": 1,
                "page_limit": 20,
                "snapshot_version": "synthetic-2026-01",
                "status": "ok",
                "http_status": 200,
                "response_sha256": h_cr,
                "result_count": 2,
            },
            {
                "source": "EuropePMC",
                "authorization_basis": "synthetic_offline_snapshot",
                "query": 'TITLE:"MOF"',
                "iteration_id": "iter-1",
                "page": 1,
                "page_limit": 25,
                "snapshot_version": "synthetic-2026-01",
                "status": "ok",
                "http_status": 200,
                "response_sha256": h_ep,
                "result_count": 2,
            },
        ],
        "records": [
            {
                "record_id": "rec-001",
                "source_records": [
                    {
                        "source_name": "Crossref",
                        "source_record_id": "cr-1",
                        "response_sha256": h_cr,
                    },
                    {
                        "source_name": "EuropePMC",
                        "source_record_id": "epmc-1",
                        "response_sha256": h_ep,
                    },
                ],
                "fields": {
                    "doi": {
                        "value": "10.1000/synth.001",
                        "original_field": "DOI",
                        "original_value": "https://doi.org/10.1000/SYNTH.001",
                        "mapping_rule": "normalize_doi_lowercase_strip_prefix",
                        "source_name": "Crossref",
                        "source_record_id": "cr-1",
                        "response_sha256": h_cr,
                        "selection_reason": "canonical_doi_registration_agency",
                        "alternatives": [
                            {
                                "value": "10.1000/synth.001",
                                "source_name": "EuropePMC",
                                "source_record_id": "epmc-1",
                                "response_sha256": h_ep,
                            }
                        ],
                    },
                    "year": {
                        "value": 2023,
                        "original_field": "issued.date-parts[0][0]",
                        "original_value": 2023,
                        "mapping_rule": "crossref_issued_year",
                        "source_name": "Crossref",
                        "source_record_id": "cr-1",
                        "response_sha256": h_cr,
                        "selection_reason": "prefer_crossref_issued_year_over_print_issue_year",
                        "alternatives": [
                            {
                                "value": 2024,
                                "source_name": "EuropePMC",
                                "source_record_id": "epmc-1",
                                "response_sha256": h_ep,
                            }
                        ],
                    },
                    "abstract": {
                        "value": None,
                        "original_field": "abstract",
                        "original_value": None,
                        "mapping_rule": "preserve_explicit_null_distinct_from_empty",
                        "source_name": "Crossref",
                        "source_record_id": "cr-1",
                        "response_sha256": h_cr,
                        "selection_reason": "abstract_absent_in_snapshot",
                    },
                },
                "conflicts": [
                    {
                        "field": "year",
                        "competing_values": [
                            {
                                "value": 2023,
                                "source_name": "Crossref",
                                "source_record_id": "cr-1",
                                "response_sha256": h_cr,
                            },
                            {
                                "value": 2024,
                                "source_name": "EuropePMC",
                                "source_record_id": "epmc-1",
                                "response_sha256": h_ep,
                            },
                        ],
                        "selected_value": 2023,
                        "resolution_status": "resolved_with_provenance",
                        "reason": "Crossref records online publication year (2023) vs EuropePMC print issue year (2024)",
                    }
                ],
                "identity": {
                    "decision": "exact_doi_match",
                    "basis": "exact_normalized_doi",
                    "normalized_doi": "10.1000/synth.001",
                    "source_dois": [
                        {"source_name": "Crossref", "raw_doi": "https://doi.org/10.1000/SYNTH.001"},
                        {"source_name": "EuropePMC", "raw_doi": "doi:10.1000/synth.001."},
                    ],
                },
            },
            {
                "record_id": "rec-002",
                "source_records": [
                    {
                        "source_name": "EuropePMC",
                        "source_record_id": "epmc-2",
                        "response_sha256": h_ep,
                    }
                ],
                "fields": {
                    "title": {
                        "value": "Synthetic Study on Zeolitic Imidazolate Membranes (p < 0.05)",
                        "original_field": "title",
                        "original_value": "Synthetic Study on Zeolitic Imidazolate Membranes (p < 0.05)",
                        "mapping_rule": "verbatim_title",
                        "source_name": "EuropePMC",
                        "source_record_id": "epmc-2",
                        "response_sha256": h_ep,
                        "selection_reason": "single_source_record",
                    }
                },
                "conflicts": [],
                "identity": {
                    "decision": "manual_review",
                    "basis": "title_author_year_resemblance_without_doi",
                    "manual_review_candidates": [
                        {
                            "candidate_record_id": "rec-001",
                            "basis": "overlapping title tokens without DOI",
                            "status": "manual_review",
                        }
                    ],
                },
            },
        ],
        "missing_information": [],
    }


class TestQueryPlan(unittest.TestCase):
    def test_valid_plan_cli_and_api(self):
        plan = _valid_plan()
        self.assertEqual(query_plan.validate(plan), [])
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "plan.json"
            p.write_text(json.dumps(plan), encoding="utf-8")
            env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
            res = subprocess.run(
                [sys.executable, "-u", "-B", str(SCRIPTS_DIR / "query_plan.py"), str(p)],
                capture_output=True,
                text=True,
                encoding="utf-8",
                env=env,
            )
            self.assertEqual(res.returncode, 0, res.stderr)
            out = json.loads(res.stdout)
            self.assertTrue(out["valid"])
            self.assertEqual(out["execution"], "not_performed")
            self.assertEqual(out["source_count"], 2)

    def test_rejects_unauthorized_duplicate_and_credentials(self):
        bad = _valid_plan()
        bad["sources"][0]["authorized"] = False
        bad["sources"][1]["name"] = "crossref"
        bad["sources"][1]["api_key"] = "secret-val"
        bad["sources"][1]["iterations"] = []
        errs = query_plan.validate(bad)
        joined = "\n".join(errs)
        self.assertIn("authorized must be true", joined)
        self.assertIn("duplicate source name", joined)
        self.assertIn("must not embed credentials", joined)
        self.assertIn("iterations must be a non-empty list", joined)


class TestCheckContract(unittest.TestCase):
    def test_normalize_doi_and_cli(self):
        self.assertEqual(check_contract.normalize_doi("https://dx.doi.org/10.1038/s41586-020-2649-2."), "10.1038/s41586-020-2649-2")
        self.assertEqual(check_contract.normalize_doi("doi: 10.1000/XYZ(12)34;"), "10.1000/xyz(12)34")
        self.assertIsNone(check_contract.normalize_doi("not-a-doi"))

        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
        res = subprocess.run(
            [sys.executable, "-u", "-B", str(SCRIPTS_DIR / "check_contract.py"), "--normalize-doi", "https://doi.org/10.1000/Test.1"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            env=env,
        )
        self.assertEqual(res.returncode, 0)
        self.assertEqual(json.loads(res.stdout)["normalized_doi"], "10.1000/test.1")

    def test_valid_merged_passes(self):
        merged = _valid_merged()
        errs = check_contract.validate_merged(merged)
        self.assertEqual(errs, [], f"Unexpected errors: {errs}")

    def test_catches_silent_conflict_overwrite(self):
        merged = _valid_merged()
        merged["records"][0]["conflicts"] = []
        errs = check_contract.validate_merged(merged)
        self.assertTrue(any("silent overwrite" in e for e in errs), errs)

    def test_catches_heuristic_auto_merge(self):
        merged = _valid_merged()
        merged["records"][0]["identity"] = {
            "decision": "manual_review",
            "basis": "title_author_year_fuzzy",
        }
        errs = check_contract.validate_merged(merged)
        self.assertTrue(any("only exact normalized DOI equality" in e for e in errs), errs)

    def test_catches_disguised_failed_source(self):
        merged = _valid_merged()
        merged["source_runs"][1]["http_status"] = 429
        merged["source_runs"][1]["error"] = "rate limit exceeded"
        errs = check_contract.validate_merged(merged)
        self.assertTrue(any("disguised failure" in e for e in errs), errs)

    def test_catches_missing_provenance_anchor(self):
        merged = _valid_merged()
        del merged["records"][0]["fields"]["year"]["response_sha256"]
        errs = check_contract.validate_merged(merged)
        self.assertTrue(any("response_sha256 or non-empty response_locator" in e for e in errs), errs)

    def test_official_contract_placeholders_and_literal_prose(self):
        contract = {
            "case_id": "CASE-SYNTH-99",
            "output_contract": {
                "case_id": "<case_id>",
                "status": "completed|partial|blocked",
                "summary": "string",
                "literal_token": "preserve-me-exact",
                "candidates": [{"title": "string"}],
            },
        }
        good_out = {
            "case_id": "CASE-SYNTH-99",
            "contract_disclosure": "official",
            "status": "completed",
            "summary": "STRING database comparison showed p < 0.05 and q > 0.01 across regimen A|B.",
            "literal_token": "preserve-me-exact",
            "candidates": [{"title": "Synthetic membrane paper"}],
        }
        self.assertEqual(check_contract.validate_merged(good_out, official_contract=contract), [])

        bad_out = dict(good_out)
        bad_out["status"] = "completed|partial|blocked"
        bad_out["summary"] = "TBD"
        errs = check_contract.validate_merged(bad_out, official_contract=contract)
        self.assertTrue(any("pipe-enum" in e for e in errs), errs)
        self.assertTrue(any("placeholder" in e for e in errs), errs)

        with tempfile.TemporaryDirectory() as td:
            mp = Path(td) / "merged.json"
            cp = Path(td) / "contract.json"
            mp.write_text(json.dumps(bad_out), encoding="utf-8")
            cp.write_text(json.dumps(contract), encoding="utf-8")
            env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
            res = subprocess.run(
                [sys.executable, "-u", "-B", str(SCRIPTS_DIR / "check_contract.py"), str(mp), "--official-contract", str(cp)],
                capture_output=True,
                text=True,
                encoding="utf-8",
                env=env,
            )
            self.assertEqual(res.returncode, 1)
            self.assertFalse(json.loads(res.stdout)["valid"])


class TestPackageHygiene(unittest.TestCase):
    def test_github_url_and_no_bytecode(self):
        url_file = PKG_ROOT / "GITHUB_URL.txt"
        self.assertTrue(url_file.is_file(), "GITHUB_URL.txt must exist")
        lines = [ln.strip() for ln in url_file.read_text(encoding="utf-8").splitlines() if ln.strip()]
        self.assertGreaterEqual(len(lines), 1)
        self.assertTrue(lines[0].startswith("https://github.com/Yuuki-git/bohriumGame/tree/new/challenges/24_search_5c918ff0"))
        if len(lines) >= 2:
            self.assertTrue((PKG_ROOT / lines[1]).is_file())
        pyc = [p for p in PKG_ROOT.rglob("*") if p.name == "__pycache__" or p.suffix in {".pyc", ".pyo"}]
        self.assertEqual(pyc, [])


if __name__ == "__main__":
    unittest.main()
