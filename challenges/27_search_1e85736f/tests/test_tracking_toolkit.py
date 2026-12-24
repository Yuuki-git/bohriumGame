#!/usr/bin/env python3
"""Comprehensive synthetic tests for track_packet_intake.py and audit_tracking_result.py.

Uses strictly invented synthetic identifiers (10.5555/*, synthetic titles/snapshots).
No official case data, no real papers, no external network calls, zero bytecode.
"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import json
import os
import subprocess
import tempfile
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

import audit_tracking_result as auditor_mod  # noqa: E402
import track_packet_intake as intake_mod  # noqa: E402


def _write_json(path: Path, obj: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _build_synthetic_packet(input_dir: Path, *, include_prior_snapshot: bool = True, incompatible_snapshots: bool = False, include_malformed: bool = True) -> None:
    """Create a rich, realistic synthetic packet covering all 6 categories."""
    # 1. case.json with strict JSON Schema output_contract
    case_obj = {
        "case_id": "synth-track-case-001",
        "output_contract": {
            "type": "object",
            "required": [
                "case_id",
                "parse_status",
                "case_status",
                "source_document_count",
                "candidates",
                "reference_edges",
                "local_state_changes",
                "limitations",
            ],
            "additionalProperties": False,
            "properties": {
                "case_id": {"type": "string"},
                "parse_status": {"type": "string", "enum": ["ok", "partial_parse_error", "parse_error"]},
                "case_status": {"type": "string", "enum": ["complete", "partial", "blocked"]},
                "source_document_count": {"type": "integer"},
                "candidates": {"type": "array"},
                "reference_edges": {"type": "array"},
                "local_state_changes": {"type": "array"},
                "limitations": {"type": "array", "items": {"type": "string"}},
            },
        },
    }
    _write_json(input_dir / "case.json", case_obj)

    # 2. task.md
    _write_text(
        input_dir / "task.md",
        "# Synthetic Literature Tracking Task\n\n"
        "Track synthetic battery catalyst literature across the window 2026-01-01 to 2026-01-15.\n"
        "Compare Crossref, Europe PMC, and publisher responses against 9 attributed scientific source documents.\n",
    )

    # 3. Three synthetic source documents (deliberately < 9 to test honest reconciliation!)
    _write_text(
        input_dir / "documents" / "doc_01.md",
        "---\n"
        "title: Synthetic Catalyst Membrane Stability Under Thermal Cycling\n"
        "doi: https://doi.org/10.5555/CatMem.2024.001\n"
        "publication_date: 2024-03-15\n"
        "---\n\n"
        "# Synthetic Catalyst Membrane Stability Under Thermal Cycling\n\n"
        "## Abstract\nMeasured membrane stability under synthetic thermal cycling.\n\n"
        "## References\n"
        "1. Prior baseline study. DOI: 10.5555/catmem.2022.099\n",
    )
    _write_text(
        input_dir / "documents" / "doc_02.xml",
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        "<article>\n"
        "  <front><article-meta>\n"
        '    <article-id pub-id-type="doi">10.5555/catmem.2022.099</article-id>\n'
        '    <article-id pub-id-type="pmid">39000101</article-id>\n'
        "    <title-group><article-title>Baseline Membrane Thermal Stability Benchmark</article-title></title-group>\n"
        "    <contrib-group><contrib contrib-type='author'><name><surname>Lin</surname><given-names>A</given-names></name></contrib></contrib-group>\n"
        '    <pub-date pub-type="epub"><year>2022</year><month>06</month><day>10</day></pub-date>\n'
        "    <abstract><p>Synthetic XML baseline paper.</p></abstract>\n"
        "  </article-meta></front>\n"
        "  <back><ref-list>\n"
        '    <ref id="R1"><mixed-citation>External historical note. <pub-id pub-id-type="doi">10.5555/external.unmatched.1999</pub-id></mixed-citation></ref>\n'
        "  </ref-list></back>\n"
        "</article>\n",
    )
    _write_text(
        input_dir / "documents" / "doc_03.html",
        "<!doctype html><html><head>\n"
        "<title>Publisher Page</title>\n"
        '<meta name="citation_title" content="Synthetic Catalyst Membrane Stability Under Thermal Cycling">\n'
        '<meta name="citation_author" content="Chen, Wei">\n'
        '<meta name="citation_publication_date" content="2024-03-15">\n'
        "</head><body><p>HTML article without DOI to trigger manual_review lead.</p></body></html>\n",
    )

    # 4. Provider responses: Crossref + Europe PMC + rate-limited publisher + optional malformed JSON
    crossref_resp = {
        "status": "ok",
        "message-type": "work-list",
        "message": {
            "total-results": 2,
            "query": {"search-terms": "synthetic catalyst membrane"},
            "items": [
                {
                    "DOI": "doi:10.5555/catmem.2024.001",
                    "title": ["Synthetic Catalyst Membrane Stability Under Thermal Cycling (Journal Ed.)"],
                    "author": [{"family": "Chen", "given": "Wei"}],
                    "container-title": ["Synthetic Journal of Materials"],
                    "published-print": {"date-parts": [[2024, 3, 15]]},
                    "indexed": {"date-time": "2026-01-10T09:00:00Z"},
                    "relation": {
                        "has-preprint": [{"id-type": "doi", "id": "10.5555/preprint.2023.777"}]
                    },
                    "reference": [
                        {"DOI": "10.5555/catmem.2022.099", "article-title": "Baseline Membrane Thermal Stability Benchmark"},
                        {"unstructured": "External unindexed conference abstract 2018"},
                    ],
                },
                {
                    "DOI": "10.5555/preprint.2023.777",
                    "title": ["Preprint: Catalyst Membrane Stability Study"],
                    "author": [{"family": "Chen", "given": "Wei"}],
                    "type": "posted-content",
                    "published-online": {"date-parts": [[2023, 11, 2]]},
                    "deposited": {"date-time": "2023-11-03T12:00:00Z"},
                    "relation": {
                        "is-preprint-of": [{"id-type": "doi", "id": "10.5555/catmem.2024.001"}]
                    },
                },
            ],
        },
    }
    _write_json(input_dir / "responses" / "crossref_q1.json", crossref_resp)

    epmc_resp = {
        "version": "6.9",
        "hitCount": 1,
        "request": {"queryString": "catalyst membrane thermal", "pageSize": 25},
        "resultList": {
            "result": [
                {
                    "id": "39000101",
                    "source": "MED",
                    "pmid": "39000101",
                    "pmcid": "PMC9900101",
                    "doi": "HTTPS://DOI.ORG/10.5555/CATMEM.2022.099",
                    "title": "Baseline Membrane Thermal Stability Benchmark",
                    "authorString": "Lin A.",
                    "journalTitle": "Synthetic Energy Letters",
                    "firstPublicationDate": "2022-06-10",
                    "firstIndexDate": "2026-01-12",
                }
            ]
        },
        "citationList": {
            "citation": [
                {"doi": "10.5555/catmem.2024.001", "id": "CITE1"}
            ]
        },
        "id": "10.5555/catmem.2022.099",
    }
    _write_json(input_dir / "responses" / "europepmc_q1.json", epmc_resp)

    publisher_429 = {
        "provider": "publisher",
        "http_status": 429,
        "error": "rate limit exceeded",
        "request": {"endpoint": "https://api.example.invalid/search", "query": "catalyst membrane"},
        "retrieved_at": "2026-01-15T00:00:00Z",
        "results": [],
    }
    _write_json(input_dir / "responses" / "publisher_rate_limited.json", publisher_429)

    if include_malformed:
        _write_text(input_dir / "responses" / "provider_truncated.json", '{"provider": "crossref", "items": [broken')

    # 5. Retained reference graph CSV (exact, manual_review title-only, unmatched)
    _write_text(
        input_dir / "graph" / "retained_reference_graph.csv",
        "citing_id,cited_id,cited_title\n"
        "10.5555/catmem.2024.001,10.5555/catmem.2022.099,Baseline Membrane Thermal Stability Benchmark\n"
        "10.5555/catmem.2024.001,NO-ID-REF-1,Baseline Membrane Thermal Stability Benchmark\n"
        "10.5555/catmem.2022.099,10.5555/unknown.node.9999,Unobserved Archival Technical Report\n",
    )

    # 6. Query log JSON
    _write_json(
        input_dir / "logs" / "query_log.json",
        {
            "iterations": [
                {
                    "iteration_id": "Q0",
                    "state": "observed",
                    "provider": "crossref",
                    "query_string": "synthetic catalyst membrane",
                    "http_status": 200,
                    "response_locator": "responses/crossref_q1.json",
                },
                {
                    "iteration_id": "Q2",
                    "state": "planned",
                    "provider": "publisher",
                    "query_string": "catalyst membrane cycling",
                    "reason": "Retry after rate limit",
                },
            ]
        },
    )

    # 7. Organizer-local incremental-import snapshots
    if include_prior_snapshot:
        prior_snap = {
            "snapshot_id": "snap_2026_01_01",
            "role": "prior",
            "owner_scope": "organizer_local",
            "subscription_id": "sub_cat_01",
            "config_version": "cfg_v1",
            "timezone": "UTC",
            "window_start": "2025-12-15T00:00:00Z",
            "window_end": "2026-01-01T00:00:00Z",
            "snapshot_time": "2026-01-01T00:05:00Z",
            "records": [
                {
                    "local_key": "LK-001",
                    "doi": "10.5555/catmem.2024.001",
                    "title": "Synthetic Catalyst Membrane Stability Under Thermal Cycling",
                    "publication_date": "2024-03-15",
                    "imported_at": "2025-12-20T10:00:00Z",
                    "local_state": "imported",
                    "version": "v1",
                },
                {
                    "local_key": "LK-002",
                    "doi": "10.5555/preprint.2023.777",
                    "title": "Preprint: Catalyst Membrane Stability Study",
                    "publication_date": "2023-11-02",
                    "imported_at": "2025-12-18T10:00:00Z",
                    "local_state": "seen",
                },
                {
                    "local_key": "LK-OLD",
                    "doi": "10.5555/external.unmatched.1999",
                    "title": "Historical Dropped Item",
                    "publication_date": "1999-01-01",
                    "imported_at": "2025-12-16T10:00:00Z",
                    "local_state": "seen",
                },
            ],
        }
        _write_json(input_dir / "state" / "local_snapshot_prior.json", prior_snap)

    curr_snap = {
        "snapshot_id": "snap_2026_01_15",
        "role": "current",
        "owner_scope": "organizer_local",
        "subscription_id": "sub_cat_99_DIFF" if incompatible_snapshots else "sub_cat_01",
        "config_version": "cfg_v2" if incompatible_snapshots else "cfg_v1",
        "timezone": "UTC",
        "window_start": "2026-01-01T00:00:00Z",
        "window_end": "2026-01-15T00:00:00Z",
        "snapshot_time": "2026-01-15T00:05:00Z",
        "records": [
            {
                "local_key": "LK-001",
                "doi": "10.5555/catmem.2024.001",
                "title": "Synthetic Catalyst Membrane Stability Under Thermal Cycling",
                "publication_date": "2024-03-15",
                "imported_at": "2025-12-20T10:00:00Z",
                "local_state": "imported",
                "version": "v2",
            },
            {
                "local_key": "LK-002",
                "doi": "10.5555/preprint.2023.777",
                "title": "Preprint: Catalyst Membrane Stability Study",
                "publication_date": "2023-11-02",
                "imported_at": "2025-12-18T10:00:00Z",
                "local_state": "seen",
            },
            {
                "local_key": "LK-003",
                "doi": "10.5555/catmem.2022.099",
                "title": "Baseline Membrane Thermal Stability Benchmark",
                "publication_date": "2022-06-10",
                "imported_at": "2026-01-12T14:30:00Z",
                "local_state": "imported",
            },
        ],
    }
    _write_json(input_dir / "state" / "local_snapshot_current.json", curr_snap)


def test_intake_normalization_graph_and_local_diff() -> None:
    with tempfile.TemporaryDirectory() as td:
        in_dir = Path(td) / "input"
        engine = intake_mod.IntakeEngine(input_dir=in_dir, expected_docs=9)
        _build_synthetic_packet(in_dir, include_prior_snapshot=True, include_malformed=True)
        digest = engine.run()

        # 1. Exact case_id & contract
        assert digest["case"]["case_id"] == "synth-track-case-001"
        assert digest["case"]["output_contract_analysis"]["kind"] == "json_schema"
        assert digest["case"]["output_contract_analysis"]["additional_properties_allowed"] is False

        # 2. 6-category classification & parse issue capture
        inv = digest["inventory_summary"]
        assert inv["counts_by_category"]["source_documents"] == 3
        assert inv["counts_by_category"]["provider_responses"] == 4
        assert inv["counts_by_category"]["reference_graphs"] == 1
        assert inv["counts_by_category"]["query_logs"] == 1
        assert inv["counts_by_category"]["local_import_states"] == 2
        assert inv["parse_error_or_partial_count"] == 1

        # 3. 9-document reconciliation without fabrication
        rec = digest["source_document_reconciliation"]
        assert rec["expected_count"] == 9
        assert rec["observed_distinct_document_count"] == 3
        assert rec["missing_gap"] == 6
        assert rec["reconciliation_status"] == "fewer_than_expected"
        assert all(len(d["sha256"]) == 64 for d in rec["documents"])

        # 4. Provider branch status preservation (rate_limited & malformed never turned into 0 hits ok)
        b_statuses = {b["response_locator"].split("#")[0]: b["branch_status"] for b in digest["provider_and_query_trace"]["provider_branches"]}
        assert b_statuses["responses/crossref_q1.json"] == "observed_ok"
        assert b_statuses["responses/europepmc_q1.json"] == "observed_ok"
        assert b_statuses["responses/publisher_rate_limited.json"] == "rate_limited"
        assert b_statuses["responses/provider_truncated.json"] == "malformed"

        # 5. Exact DOI normalization WITHOUT silent fuzzy merging
        ri = digest["records_and_identity"]
        clusters = ri["exact_identity_clusters"]
        # doc_01.md + crossref item 0 share normalized DOI 10.5555/catmem.2024.001
        c_2024 = [c for c in clusters if "10.5555/catmem.2024.001" in c["identifiers"]["dois_normalized"]]
        assert len(c_2024) == 1
        assert len(c_2024[0]["member_record_uids"]) == 2
        assert "https://doi.org/10.5555/CatMem.2024.001" in c_2024[0]["identifiers"]["dois_raw"]
        assert "doi:10.5555/catmem.2024.001" in c_2024[0]["identifiers"]["dois_raw"]
        # Competing title variants exposed as field_conflicts
        assert any(cf["field"] == "title" for cf in c_2024[0]["field_conflicts"])

        # doc_03.html has SAME title & date as doc_01.md but NO DOI -> MUST NOT merge, MUST be manual_review
        leads = ri["manual_review_leads"]
        assert len(leads) >= 1
        assert any(ld["resolution"] == "manual_review" and ld["auto_merged"] is False for ld in leads)
        assert not any("documents/doc_03.html" in loc for loc in c_2024[0]["member_locators"])

        # Explicit preprint <-> published relation link captured
        rel_links = ri["explicit_relation_links"]
        assert any(rl["relation_type"] == "is-preprint-of" and rl["target_in_packet"] is True for rl in rel_links)

        # Publication date separated from indexing/import date -> late import flagged
        rec_epmc = [r for r in ri["records"] if r["provider"] == "europe_pmc"][0]
        assert rec_epmc["publication_dates"][0]["iso"] == "2022-06-10"
        assert rec_epmc["local_or_indexing_timestamps"][0]["iso"] == "2026-01-12"
        assert rec_epmc["late_import_signal"]["detected"] is True

        # 6. Reference graph edges (exact, manual_review, unmatched, forward citation)
        rg = digest["reference_graph"]
        assert rg["counts_by_resolution"]["exact"] >= 3
        assert rg["counts_by_resolution"]["manual_review"] >= 1
        assert rg["counts_by_resolution"]["unmatched"] >= 2
        assert "provider_forward_citation" in rg["counts_by_origin"]
        assert all(e["direction"] == "citing_to_cited" and e["locator"] for e in rg["edges"])
        assert "10.5555/unknown.node.9999" in rg["unmatched_targets_preserved"]

        # 7. Organizer-local snapshot diff (newly_present, changed, unchanged, absent)
        ld = digest["local_import_state_diff"]
        assert ld["comparison_status"] == "compared"
        tr = ld["primary_transition"]
        assert tr["compatible"] is True
        assert tr["window_continuity"] == "contiguous"
        assert tr["counts"]["newly_present_in_local_snapshot"] == 1
        assert tr["counts"]["changed_in_local_state"] == 1
        assert tr["counts"]["unchanged"] == 1
        assert tr["counts"]["absent_from_snapshot"] == 1
        by_key = {d["local_key"]: d for d in tr["deltas"]}
        assert by_key["LK-003"]["classification"] == "newly_present_in_local_snapshot"
        assert by_key["LK-003"]["late_import_signal"]["detected"] is True
        assert by_key["LK-001"]["classification"] == "changed_in_local_state"
        assert by_key["LK-001"]["changed_fields"][0]["field"] == "version"
        assert by_key["LK-002"]["classification"] == "unchanged"
        assert by_key["LK-OLD"]["classification"] == "absent_from_snapshot"


def test_missing_prior_and_incompatible_snapshots_return_baseline_indeterminate() -> None:
    # Case A: Missing prior snapshot
    with tempfile.TemporaryDirectory() as td:
        in_dir = Path(td) / "input"
        _build_synthetic_packet(in_dir, include_prior_snapshot=False, include_malformed=False)
        digest = intake_mod.IntakeEngine(input_dir=in_dir, expected_docs=9).run()
        ld = digest["local_import_state_diff"]
        assert ld["comparison_status"] == "baseline_indeterminate"
        assert ld["snapshot_count"] == 1
        assert all(d["classification"] == "baseline_indeterminate" for d in ld["primary_transition"]["deltas"])

        # Auditor MUST reject illegal newly_present claim when baseline_indeterminate
        illegal_res = {
            "case_id": "synth-track-case-001",
            "parse_status": "ok",
            "case_status": "partial",
            "source_document_count": 3,
            "candidates": [{"doi": "10.5555/catmem.2022.099", "locator": "documents/doc_02.xml"}],
            "reference_edges": [],
            "local_state_changes": [
                {
                    "local_key": "LK-003",
                    "classification": "newly_present_in_local_snapshot",
                    "after_locator": "state/local_snapshot_current.json#$.records[2]",
                }
            ],
            "limitations": ["Only 3 of 9 source documents supplied."],
        }
        rep = auditor_mod.ResultAuditor(digest, illegal_res, strict=True).run()
        assert rep["ok"] is False
        assert any(e["code"] == "UNSUPPORTED_INCREMENTAL_DELTA" for e in rep["errors"])

    # Case B: Incompatible prior vs current subscription/config_version
    with tempfile.TemporaryDirectory() as td:
        in_dir = Path(td) / "input"
        _build_synthetic_packet(in_dir, include_prior_snapshot=True, incompatible_snapshots=True, include_malformed=False)
        digest = intake_mod.IntakeEngine(input_dir=in_dir, expected_docs=9).run()
        ld = digest["local_import_state_diff"]
        assert ld["comparison_status"] == "baseline_indeterminate"
        assert ld["primary_transition"]["compatible"] is False
        assert len(ld["primary_transition"]["incompatibility_reasons"]) >= 2


def test_auditor_accepts_clean_result_and_catches_all_violations() -> None:
    with tempfile.TemporaryDirectory() as td:
        in_dir = Path(td) / "input"
        _build_synthetic_packet(in_dir, include_prior_snapshot=True, include_malformed=True)
        digest = intake_mod.IntakeEngine(input_dir=in_dir, expected_docs=9).run()

        # 1. Clean valid result MUST pass --strict with 0 errors and 0 warnings
        clean_result = {
            "case_id": "synth-track-case-001",
            "parse_status": "partial_parse_error",
            "case_status": "partial",
            "source_document_count": 3,
            "candidates": [
                {
                    "doi_raw": "https://doi.org/10.5555/CatMem.2024.001",
                    "doi_normalized": "10.5555/catmem.2024.001",
                    "publication_date": "2024-03-15",
                    "local_indexed_at": "2026-01-10T09:00:00Z",
                    "locator": "responses/crossref_q1.json#$.message.items[0]",
                },
                {
                    "doi_normalized": "10.5555/catmem.2022.099",
                    "pmid": "39000101",
                    "pmcid": "PMC9900101",
                    "publication_date": "2022-06-10",
                    "local_indexed_at": "2026-01-12",
                    "locator": "responses/europepmc_q1.json#$.resultList.result[0]",
                },
            ],
            "reference_edges": [
                {
                    "citing": "10.5555/catmem.2024.001",
                    "cited": "10.5555/catmem.2022.099",
                    "resolution": "exact",
                    "locator": "graph/retained_reference_graph.csv#row:2",
                },
                {
                    "citing": "10.5555/catmem.2022.099",
                    "cited": "10.5555/unknown.node.9999",
                    "resolution": "unmatched",
                    "locator": "graph/retained_reference_graph.csv#row:4",
                },
            ],
            "local_state_changes": [
                {
                    "local_key": "LK-003",
                    "doi": "10.5555/catmem.2022.099",
                    "classification": "newly_present_in_local_snapshot",
                    "publication_date": "2022-06-10",
                    "imported_at": "2026-01-12T14:30:00Z",
                    "after_locator": "state/local_snapshot_current.json#$.records[2]",
                    "note": "Local snapshot appearance only; not globally new and does not imply live database coverage.",
                }
            ],
            "limitations": [
                "Only 3 of 9 expected source documents were present; no substitutes fabricated.",
                "responses/provider_truncated.json had a JSON parse error; publisher branch was rate-limited (HTTP 429).",
                "No live database coverage, no global novelty claims, and no citation-count ranking.",
            ],
        }
        rep_clean = auditor_mod.ResultAuditor(digest, clean_result, strict=True).run()
        assert rep_clean["ok"] is True, f"Clean result failed: {rep_clean}"
        assert rep_clean["error_count"] == 0
        assert rep_clean["warning_count"] == 0

        # 2. Bad result packed with violations -> auditor MUST catch every class
        bad_result = {
            "case_id": "wrong-id",
            "parse_status": "ok",  # contradicts digest parse error!
            "case_status": "complete",
            "source_document_count": 9,  # fabricated count (only 3 in /input)!
            "extra_forbidden_field": "oops",  # violates additionalProperties: false!
            "candidates": [
                {
                    "doi": "10.9999/fabricated.doi.2026",
                    "pmid": "99999999",
                    "citation_count_rank": 1,
                    "merge_basis": "title_only_fuzzy",
                    "auto_merged": True,
                    "summary": "This paper is globally new with live database coverage and ranked by citation count. TBD",
                    # missing locator!
                },
                {
                    "doi": "10.5555/catmem.2022.099",
                    "publication_date": "2026-01-12",  # conflated local import date into publication_date!
                    "locator": "documents/nonexistent_doc_09.pdf",  # ungrounded path!
                },
            ],
            "reference_edges": [
                {"citing": "10.5555/catmem.2024.001", "cited": "10.5555/catmem.2022.099"}  # missing locator!
            ],
            "local_state_changes": [
                {
                    "local_key": "LK-003",
                    "classification": "globally_new",  # forbidden overclaimed delta label!
                    "after_locator": "state/local_snapshot_current.json#$.records[2]",
                },
                {
                    "local_key": "LK-OLD",
                    "classification": "retracted",  # unsupported retraction!
                    "before_locator": "state/local_snapshot_prior.json#$.records[2]",
                },
            ],
            "limitations": [],
        }
        rep_bad = auditor_mod.ResultAuditor(digest, bad_result, strict=True).run()
        assert rep_bad["ok"] is False
        codes = {e["code"] for e in rep_bad["errors"]}
        for expected_code in (
            "CASE_ID_MISMATCH",
            "CONTRACT_EXTRA_KEY",
            "PLACEHOLDER_LEAK",
            "PARSE_STATUS_CONTRADICTS_DIGEST",
            "FABRICATED_SOURCE_DOCUMENT_COUNT",
            "UNGROUNDED_OR_FABRICATED_DOI",
            "UNGROUNDED_OR_FABRICATED_PMID",
            "UNGROUNDED_LOCATOR_PATH",
            "FORBIDDEN_CITATION_RANKING_KEY",
            "OVERCLAIMED_DELTA_LABEL",
            "UNSUPPORTED_RETRACTION_OR_DELETION_CLAIM",
            "OVERCLAIM_LIVE_COVERAGE_OVERCLAIM",
            "OVERCLAIM_GLOBAL_NOVELTY_OVERCLAIM",
            "OVERCLAIM_CITATION_COUNT_RANKING_OVERCLAIM",
            "MISSING_SOURCE_LOCATOR",
            "SILENT_FUZZY_MERGE_VIOLATION",
            "PUBLICATION_VS_IMPORT_DATE_CONFLATION",
        ):
            assert expected_code in codes, f"Missing expected error code {expected_code}; got {sorted(codes)}"


def test_contract_dict_template_and_field_list_variants() -> None:
    # Dict template contract
    digest_dict = {
        "case": {
            "case_id": "dict-case-01",
            "output_contract": {
                "case_id": "string",
                "parse_status": "string",
                "case_status": "string",
                "summary": {"total_docs": "integer"},
            },
            "output_contract_analysis": intake_mod.analyze_output_contract(
                {"case_id": "string", "parse_status": "string", "case_status": "string", "summary": {"total_docs": "integer"}}
            ),
        },
        "inventory_summary": {"parse_error_or_partial_count": 0},
        "source_document_reconciliation": {"observed_distinct_document_count": 1, "readable_count": 1, "missing_gap": 0, "unreadable_or_needs_tool_count": 0},
        "records_and_identity": {"records": [], "explicit_relation_links": []},
        "local_import_state_diff": {"comparison_status": "no_local_state_supplied"},
        "input_identifier_universe": {"dois_normalized": [], "pmids": [], "pmcids": [], "arxiv_base": [], "input_rel_paths": ["case.json"]},
    }
    ok_res = {"case_id": "dict-case-01", "parse_status": "ok", "case_status": "complete", "summary": {"total_docs": 1}}
    assert auditor_mod.ResultAuditor(digest_dict, ok_res, strict=True).run()["ok"] is True

    bad_nested = {"case_id": "dict-case-01", "parse_status": "ok", "case_status": "complete", "summary": {}}
    rep_nested = auditor_mod.ResultAuditor(digest_dict, bad_nested, strict=True).run()
    assert any(e["code"] == "CONTRACT_MISSING_REQUIRED_FIELD" for e in rep_nested["errors"])

    # Field list contract
    fl_contract = [
        {"name": "case_id", "type": "string", "required": True},
        {"name": "parse_status", "type": "string", "required": True},
        {"name": "case_status", "type": "string", "required": True, "enum": ["complete", "partial"]},
    ]
    digest_list = dict(digest_dict)
    digest_list["case"] = {
        "case_id": "list-case-01",
        "output_contract": fl_contract,
        "output_contract_analysis": intake_mod.analyze_output_contract(fl_contract),
    }
    bad_enum = {"case_id": "list-case-01", "parse_status": "ok", "case_status": "invalid_enum"}
    rep_enum = auditor_mod.ResultAuditor(digest_list, bad_enum, strict=True).run()
    assert any(e["code"] == "CONTRACT_ENUM_VIOLATION" for e in rep_enum["errors"])


def test_cli_subprocess_end_to_end_and_zero_bytecode() -> None:
    with tempfile.TemporaryDirectory() as td:
        in_dir = Path(td) / "input"
        work_dir = Path(td) / "work"
        out_dir = Path(td) / "output"
        out_dir.mkdir(parents=True, exist_ok=True)
        _build_synthetic_packet(in_dir, include_prior_snapshot=True, include_malformed=False)

        env = dict(os.environ)
        env["PYTHONDONTWRITEBYTECODE"] = "1"

        p1 = subprocess.run(
            [sys.executable, "-u", "-B", str(SCRIPTS_DIR / "track_packet_intake.py"), "--input-dir", str(in_dir), "--work-dir", str(work_dir)],
            capture_output=True, text=True, encoding="utf-8", env=env, timeout=30,
        )
        assert p1.returncode == 0, f"intake failed: {p1.stderr}"
        digest_file = work_dir / "tracking_digest.json"
        assert digest_file.is_file()
        assert "synth-track-case-001" in p1.stdout

        result_file = out_dir / "result.json"
        _write_json(
            result_file,
            {
                "case_id": "synth-track-case-001",
                "parse_status": "ok",
                "case_status": "partial",
                "source_document_count": 3,
                "candidates": [{"doi": "10.5555/catmem.2024.001", "locator": "documents/doc_01.md"}],
                "reference_edges": [{"citing": "10.5555/catmem.2024.001", "cited": "10.5555/catmem.2022.099", "locator": "graph/retained_reference_graph.csv#row:2"}],
                "local_state_changes": [{"local_key": "LK-003", "classification": "newly_present_in_local_snapshot", "after_locator": "state/local_snapshot_current.json#$.records[2]"}],
                "limitations": ["Only 3 of 9 source documents supplied."],
            },
        )
        p2 = subprocess.run(
            [sys.executable, "-u", "-B", str(SCRIPTS_DIR / "audit_tracking_result.py"), "--digest", str(digest_file), "--result", str(result_file), "--strict"],
            capture_output=True, text=True, encoding="utf-8", env=env, timeout=30,
        )
        assert p2.returncode == 0, f"strict audit failed: {p2.stdout}\n{p2.stderr}"
        parsed_report = json.loads(p2.stdout)
        assert parsed_report["ok"] is True

        # Ensure zero __pycache__ created inside skill package
        pyc = [p for p in ROOT.rglob("*") if p.name == "__pycache__" or p.suffix in {".pyc", ".pyo"}]
        assert not pyc, f"Unexpected bytecode found: {pyc}"


if __name__ == "__main__":
    test_intake_normalization_graph_and_local_diff()
    test_missing_prior_and_incompatible_snapshots_return_baseline_indeterminate()
    test_auditor_accepts_clean_result_and_catches_all_violations()
    test_contract_dict_template_and_field_list_variants()
    test_cli_subprocess_end_to_end_and_zero_bytecode()
    print("test_tracking_toolkit: ALL PASSED")
