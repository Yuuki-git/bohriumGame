#!/usr/bin/env python3
"""Unit tests for inventory_case.py, validate_terminology.py, and package hygiene.

All fixtures below are clearly labeled SYNTHETIC TEST FIXTURES created inside
isolated tempfile.TemporaryDirectory() instances. No real unpublished paper quotes
or official case outputs are simulated or fabricated.

Run with:
  PYTHONDONTWRITEBYTECODE=1 python -u -B tests/test_terminology.py
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

sys.dont_write_bytecode = True

PKG_ROOT = Path(__file__).resolve().parent.parent
INVENTORY_SCRIPT = PKG_ROOT / "scripts" / "inventory_case.py"
VALIDATOR_SCRIPT = PKG_ROOT / "scripts" / "validate_terminology.py"


def run_cli(script: Path, *args: str) -> tuple[int, dict[str, Any], str]:
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    proc = subprocess.run(
        [sys.executable, "-u", "-B", str(script), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
        timeout=30,
    )
    parsed: dict[str, Any] = {}
    if proc.stdout.strip():
        parsed = json.loads(proc.stdout)
    return proc.returncode, parsed, proc.stderr


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def write_valid_bundle(
    out_dir: Path,
    *,
    mode: str = "build",
    terms: list[dict[str, Any]] | None = None,
    pending: list[dict[str, Any]] | None = None,
    sources: list[dict[str, Any]] | None = None,
    evidence: list[dict[str, Any]] | None = None,
    changes: list[dict[str, Any]] | None = None,
    run_log_overrides: dict[str, Any] | None = None,
    create_raw: bool = True,
) -> None:
    """Write a complete synthetic 7-file deliverable bundle (+ optional raw/ snapshot)."""
    out_dir.mkdir(parents=True, exist_ok=True)

    default_sources = [
        {
            "source_id": "SYN-SRC-01",
            "work_id": "SYN-WORK-01",
            "title": "Synthetic Reference on Gas Physisorption Nomenclature",
            "authors": ["A. Synthetic"],
            "year": 2020,
            "identifier": "10.0000/syn.work.01",
            "language": "en",
            "url": "https://example.invalid/syn-work-01",
            "read_scope": "excerpt_only",
            "read_status": "excerpt_read",
            "excerpts": [
                {
                    "excerpt_id": "SYN-EX-01",
                    "quote": "Synthetic fixture quote: pores of internal width < 2 nm are classified as micropores.",
                    "locator": "Section 2.1, synthetic fixture paragraph 1",
                }
            ],
        },
        {
            "source_id": "SYN-SRC-02",
            "work_id": "SYN-WORK-02",
            "title": "多孔材料合成测试文献示例",
            "authors": ["测试作者"],
            "year": 2021,
            "identifier": "10.0000/syn.work.02",
            "language": "zh",
            "url": "https://example.invalid/syn-work-02",
            "read_scope": "excerpt_only",
            "read_status": "excerpt_read",
            "excerpts": [
                {
                    "excerpt_id": "SYN-EX-02",
                    "quote": "合成测试摘录：微孔（micropore）指孔径宽度 < 2 nm 的孔道。",
                    "locator": "第 1 节合成测试段",
                }
            ],
        },
    ]

    default_terms = [
        {
            "term_id": "SYN-T01",
            "zh": "微孔",
            "en": "micropore",
            "subfield": "孔尺度与孔径分布",
            "definition": "合成测试定义：内部宽度小于 2 nm 的孔道。",
            "usage_boundary": "适用于孔宽 < 2 nm 区间；区别于 2–50 nm 的介孔与 > 50 nm 的大孔。",
            "aliases": ["micropores"],
            "evidence_ids": ["SYN-EV-01", "SYN-EV-02"],
            "status": "collected",
            "status_reason": "合成测试中英文摘录同时支持定义、孔宽边界与中英对应。",
            "review_status": "not_reviewed",
        }
    ]

    default_pending = [
        {
            "term_id": "SYN-T02",
            "zh": "待补证合成术语",
            "en": "synthetic pending term",
            "subfield": "吸附表征曲线",
            "definition": None,
            "usage_boundary": None,
            "aliases": [],
            "evidence_ids": [],
            "status": "pending",
            "status_reason": "access_failed: 合成测试材料未提供全文与定义摘录，暂移入待补证表。",
        }
    ]

    default_evidence = [
        {
            "evidence_id": "SYN-EV-01",
            "term_id": "SYN-T01",
            "source_id": "SYN-SRC-01",
            "excerpt_id": "SYN-EX-01",
            "quote": "pores of internal width < 2 nm are classified as micropores.",
            "locator": "Section 2.1, synthetic fixture paragraph 1",
            "support_type": "definition",
            "concept_note": "Establishes the < 2 nm width threshold in the synthetic fixture.",
        },
        {
            "evidence_id": "SYN-EV-02",
            "term_id": "SYN-T01",
            "source_id": "SYN-SRC-02",
            "excerpt_id": "SYN-EX-02",
            "quote": "微孔（micropore）指孔径宽度 < 2 nm 的孔道。",
            "locator": "第 1 节合成测试段",
            "support_type": "bilingual_mapping",
            "concept_note": "Pairs 微孔 with micropore under the identical < 2 nm boundary.",
        },
    ]

    run_log: dict[str, Any] = {
        "case_id": f"SYN-{mode.upper()}",
        "mode": mode,
        "model": "synthetic-unit-test-runner",
        "tools": ["inventory_case.py", "validate_terminology.py"],
        "network_policy": "offline_materials_only",
        "network_used": False,
        "started_at": "2026-12-20T00:00:00Z",
        "finished_at": "2026-12-20T00:01:00Z",
        "parse_status": "ok",
        "case_status": "completed",
        "raw_snapshot_dir": "raw",
        "human_revisions": [],
        "known_limitations": ["Synthetic unit-test fixture; collected != academically verified."],
    }
    if run_log_overrides:
        run_log.update(run_log_overrides)

    write_json(
        out_dir / "terms.json",
        {"library_version": "1.0.0-synthetic", "terms": default_terms if terms is None else terms},
    )
    write_json(
        out_dir / "pending.json",
        {"terms": default_pending if pending is None else pending},
    )
    write_json(
        out_dir / "sources.json",
        {"sources": default_sources if sources is None else sources},
    )
    write_json(
        out_dir / "evidence.json",
        {"evidence": default_evidence if evidence is None else evidence},
    )
    write_json(
        out_dir / "changes.json",
        {"changes": [] if changes is None else changes},
    )
    write_json(out_dir / "run-log.json", run_log)
    (out_dir / "summary.md").write_text(
        "# Synthetic Case Summary\n\n- Status: completed (synthetic fixture)\n- Note: collected != verified.\n",
        encoding="utf-8",
    )

    if create_raw:
        raw_dir = out_dir / "raw"
        raw_dir.mkdir(parents=True, exist_ok=True)
        for fname in (
            "terms.json",
            "pending.json",
            "sources.json",
            "evidence.json",
            "changes.json",
            "run-log.json",
            "summary.md",
        ):
            shutil.copy2(out_dir / fname, raw_dir / fname)


class TestInventoryCase(unittest.TestCase):
    def test_inventory_present_missing_sha256_and_duplicate_works(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            case_dir = Path(tmp) / "C03_syn"
            mat_dir = case_dir / "materials"
            cards_dir = mat_dir / "source-cards"
            cards_dir.mkdir(parents=True)

            input_cfg = {
                "schema_version": "writing25-input@1.0",
                "case_id": "SYN-C03",
                "title": "Synthetic Maintain Fixture",
                "mode": "maintain",
                "domain": "材料科学",
                "subfield": "多孔材料的气体吸附与孔结构表征",
                "scope": ["孔尺度与孔径分布", "孔容与表面积"],
                "target_term_count": 7,
                "network_policy": "offline_materials_only",
                "source_index": "materials/sources.json",
                "existing_library": "materials/existing-library.json",
                "evidence_file": "materials/existing-evidence.json",
                "change_requests": "materials/change-requests.json",
                "provenance": "materials/provenance.json",
                "output_directory": "outputs/SYN-C03",
            }
            input_path = case_dir / "input.json"
            write_json(input_path, input_cfg)

            sources_payload = {
                "sources": [
                    {
                        "source_id": "S1",
                        "work_id": "W1",
                        "title": "Synthetic IUPAC Report on Physisorption",
                        "identifier": "10.0000/syn.iupac.01",
                        "url": "https://example.invalid/entrance-a",
                        "read_scope": "excerpt_only",
                        "read_status": "excerpt_read",
                        "excerpts": [{"excerpt_id": "E1", "quote": "synthetic q1", "locator": "p.1"}],
                    },
                    {
                        "source_id": "S1-ALT",
                        "work_id": "W1",
                        "title": "Synthetic IUPAC Report on Physisorption",
                        "identifier": "https://doi.org/10.0000/SYN.IUPAC.01",
                        "url": "https://example.invalid/entrance-b",
                        "read_scope": "excerpt_only",
                        "read_status": "excerpt_read",
                        "excerpts": [],
                    },
                    {
                        "source_id": "S2",
                        "work_id": "W2",
                        "title": "Synthetic Abstract-Only Paper",
                        "identifier": "10.0000/syn.abs.02",
                        "url": "https://example.invalid/paper-2",
                        "read_scope": "abstract_only",
                        "read_status": "access_failed",
                        "excerpts": [],
                    },
                ]
            }
            sources_path = mat_dir / "sources.json"
            write_json(sources_path, sources_payload)

            (cards_dir / "card_w1.md").write_text(
                "# Synthetic IUPAC Report on Physisorption\n"
                "- source_id: S1\n"
                "- work_id: W1\n"
                "- doi: 10.0000/syn.iupac.01\n"
                "- read_scope: excerpt_only\n",
                encoding="utf-8",
            )
            write_json(mat_dir / "existing-library.json", {"terms": [{"term_id": "T1"}, {"term_id": "T2"}]})
            write_json(mat_dir / "existing-evidence.json", {"evidence": [{"evidence_id": "EV1"}]})
            write_json(
                mat_dir / "change-requests.json",
                {"requests": [{"request_id": "REQ-01"}, {"request_id": "REQ-02"}]},
            )

            rc, report, stderr = run_cli(INVENTORY_SCRIPT, str(input_path))
            self.assertEqual(rc, 0, msg=stderr)
            self.assertTrue(report["ok"])

            expected_sha = hashlib.sha256(sources_path.read_bytes()).hexdigest()
            self.assertEqual(report["declared_files"]["source_index"]["status"], "present")
            self.assertEqual(report["declared_files"]["source_index"]["sha256"], expected_sha)
            self.assertEqual(report["declared_files"]["provenance"]["status"], "missing")
            self.assertEqual(len(report["missing_declared_files"]), 1)
            self.assertEqual(report["missing_declared_files"][0]["field"], "provenance")

            dedup = report["deduplication"]
            self.assertEqual(dedup["source_index_count"], 3)
            self.assertEqual(dedup["source_card_count"], 1)
            self.assertEqual(dedup["distinct_work_estimate"], 2)
            self.assertEqual(len(dedup["duplicate_work_clusters"]), 1)
            self.assertEqual(
                dedup["duplicate_work_clusters"][0]["cluster_kind"],
                "alternate_entrance_and_source_card",
            )
            self.assertTrue(
                any(item["source_id"] == "S2" for item in report["access_limited_sources"]),
                "Expected S2 (abstract_only / access_failed) in access_limited_sources",
            )
            self.assertEqual(report["material_summary"]["existing_library"]["term_ids"], ["T1", "T2"])
            self.assertEqual(report["material_summary"]["change_requests"]["request_ids"], ["REQ-01", "REQ-02"])


class TestValidateTerminology(unittest.TestCase):
    def test_valid_build_audit_and_maintain_pass_strict(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)

            # 1) Build mode (C02)
            build_in = root / "c02" / "input.json"
            write_json(
                build_in,
                {"case_id": "SYN-C02", "mode": "build", "network_policy": "offline_materials_only"},
            )
            build_out = root / "c02" / "out"
            write_valid_bundle(build_out, mode="build")
            rc, rep, err = run_cli(VALIDATOR_SCRIPT, str(build_out), "--input-json", str(build_in), "--strict")
            self.assertEqual(rc, 0, msg=f"rep={rep} err={err}")
            self.assertTrue(rep["ok"])
            self.assertEqual(rep["errors"], [])
            self.assertEqual(rep["warnings"], [])
            self.assertTrue(rep["stats"]["raw_snapshot_present"])

            # 2) Audit mode (C01) with explicit merge redirect & move_to_pending
            audit_dir = root / "c01"
            write_json(
                audit_dir / "materials" / "existing-library.json",
                {"terms": [{"term_id": "SYN-T01"}, {"term_id": "SYN-T01-DUP"}, {"term_id": "SYN-T02"}]},
            )
            audit_in = audit_dir / "input.json"
            write_json(
                audit_in,
                {
                    "case_id": "SYN-C01",
                    "mode": "audit",
                    "network_policy": "offline_materials_only",
                    "existing_library": "materials/existing-library.json",
                },
            )
            audit_out = audit_dir / "out"
            write_valid_bundle(
                audit_out,
                mode="audit",
                changes=[
                    {
                        "change_id": "CHG-01",
                        "action": "merge",
                        "target_term_id": "SYN-T01-DUP",
                        "merged_into_term_id": "SYN-T01",
                        "before": {"term_id": "SYN-T01-DUP", "en": "micropores"},
                        "after": {"merged_into_term_id": "SYN-T01", "alias_added": "micropores"},
                        "reason": "Merged plural morphological duplicate into surviving canonical term_id.",
                        "evidence_ids": ["SYN-EV-01"],
                        "actor": "agent",
                    },
                    {
                        "change_id": "CHG-02",
                        "action": "move_to_pending",
                        "target_term_id": "SYN-T02",
                        "before": {"status": "collected", "evidence_ids": []},
                        "after": {"status": "pending"},
                        "reason": "Old note lacked academic source backing.",
                        "evidence_ids": [],
                        "actor": "agent",
                    },
                ],
            )
            rc, rep, err = run_cli(VALIDATOR_SCRIPT, str(audit_out), "--input-json", str(audit_in), "--strict")
            self.assertEqual(rc, 0, msg=f"rep={rep} err={err}")
            self.assertTrue(rep["ok"])

            # 3) Maintain mode (C03) with change requests & runtime result.json bridge
            maint_dir = root / "c03"
            contract = {"schema": "harbor-syn@1", "required_files": ["terms.json", "changes.json"]}
            write_json(
                maint_dir / "materials" / "existing-library.json",
                {"terms": [{"term_id": "SYN-T01"}, {"term_id": "SYN-T01-DUP"}]},
            )
            write_json(
                maint_dir / "materials" / "change-requests.json",
                {
                    "change_requests": [
                        {"request_id": "REQ-MERGE"},
                        {"request_id": "REQ-DEDUP"},
                        {"request_id": "REQ-NEW-PENDING"},
                    ]
                },
            )
            maint_in = maint_dir / "input.json"
            write_json(
                maint_in,
                {
                    "case_id": "SYN-C03",
                    "mode": "maintain",
                    "network_policy": "offline_materials_only",
                    "existing_library": "materials/existing-library.json",
                    "change_requests": "materials/change-requests.json",
                    "output_contract": contract,
                },
            )
            maint_out = maint_dir / "out"
            write_valid_bundle(
                maint_out,
                mode="maintain",
                changes=[
                    {
                        "change_id": "CHG-M1",
                        "request_id": "REQ-MERGE",
                        "action": "merge",
                        "target_term_id": "SYN-T01-DUP",
                        "merged_into_term_id": "SYN-T01",
                        "before": {"term_id": "SYN-T01-DUP", "en": "micropores"},
                        "after": {"merged_into_term_id": "SYN-T01"},
                        "reason": "Consolidated plural form into SYN-T01.",
                        "evidence_ids": ["SYN-EV-01"],
                        "actor": "agent",
                    },
                    {
                        "change_id": "CHG-M2",
                        "request_id": "REQ-DEDUP",
                        "action": "deduplicate_source",
                        "target_term_id": None,
                        "before": {"source_ids": ["SYN-SRC-01", "SYN-SRC-01-ALT"]},
                        "after": {"canonical_source_id": "SYN-SRC-01", "work_id": "SYN-WORK-01"},
                        "reason": "Unified alternate entrance into single logical work_id.",
                        "evidence_ids": ["SYN-EV-01"],
                        "actor": "agent",
                    },
                    {
                        "change_id": "CHG-M3",
                        "request_id": "REQ-NEW-PENDING",
                        "action": "defer_request",
                        "target_term_id": "SYN-T02",
                        "before": None,
                        "after": {"status": "pending"},
                        "reason": "Full text unavailable; routed candidate to pending.json.",
                        "evidence_ids": [],
                        "actor": "agent",
                    },
                ],
            )
            result_json = maint_dir / "result.json"
            write_json(
                result_json,
                {
                    "parse_status": "ok",
                    "case_status": "completed",
                    "output_directory": maint_out.as_posix(),
                    "output_contract": contract,
                },
            )
            rc, rep, err = run_cli(
                VALIDATOR_SCRIPT,
                str(maint_out),
                "--input-json",
                str(maint_in),
                "--result-json",
                str(result_json),
                "--strict",
            )
            self.assertEqual(rc, 0, msg=f"rep={rep} err={err}")
            self.assertTrue(rep["ok"])

    def test_formal_term_without_evidence_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "out"
            write_valid_bundle(
                out_dir,
                terms=[
                    {
                        "term_id": "SYN-T01",
                        "zh": "微孔",
                        "en": "micropore",
                        "subfield": "孔尺度与孔径分布",
                        "definition": "合成定义",
                        "usage_boundary": "< 2 nm",
                        "aliases": [],
                        "evidence_ids": [],
                        "status": "collected",
                        "status_reason": "测试空证据拦截",
                    }
                ],
                evidence=[],
            )
            rc, rep, _ = run_cli(VALIDATOR_SCRIPT, str(out_dir))
            self.assertEqual(rc, 1)
            self.assertFalse(rep["ok"])
            self.assertTrue(any("evidence_ids" in e for e in rep["errors"]))

    def test_broken_source_excerpt_and_paraphrased_quote_fail(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)

            # Paraphrased quote (not verbatim substring of source excerpt)
            out_para = root / "paraphrase"
            write_valid_bundle(
                out_para,
                evidence=[
                    {
                        "evidence_id": "SYN-EV-01",
                        "term_id": "SYN-T01",
                        "source_id": "SYN-SRC-01",
                        "excerpt_id": "SYN-EX-01",
                        "quote": "Editor paraphrase: micropores mean tiny holes under two nanometers.",
                        "locator": "Section 2.1",
                        "support_type": "definition",
                        "concept_note": "Paraphrased quote must be rejected.",
                    },
                    {
                        "evidence_id": "SYN-EV-02",
                        "term_id": "SYN-T01",
                        "source_id": "SYN-SRC-02",
                        "excerpt_id": "SYN-EX-02",
                        "quote": "微孔（micropore）指孔径宽度 < 2 nm 的孔道。",
                        "locator": "第 1 节合成测试段",
                        "support_type": "bilingual_mapping",
                        "concept_note": "Valid verbatim excerpt.",
                    },
                ],
            )
            rc, rep, _ = run_cli(VALIDATOR_SCRIPT, str(out_para))
            self.assertEqual(rc, 1)
            self.assertTrue(any("verbatim-match" in e for e in rep["errors"]))

            # Missing excerpt_id & missing source_id
            out_broken = root / "broken_ref"
            write_valid_bundle(
                out_broken,
                evidence=[
                    {
                        "evidence_id": "SYN-EV-01",
                        "term_id": "SYN-T01",
                        "source_id": "NON-EXISTENT-SRC",
                        "excerpt_id": "SYN-EX-01",
                        "quote": "pores of internal width < 2 nm are classified as micropores.",
                        "locator": "Section 2.1",
                        "support_type": "definition",
                        "concept_note": "Broken source_id.",
                    },
                    {
                        "evidence_id": "SYN-EV-02",
                        "term_id": "SYN-T01",
                        "source_id": "SYN-SRC-02",
                        "excerpt_id": "MISSING-EXCERPT",
                        "quote": "微孔（micropore）指孔径宽度 < 2 nm 的孔道。",
                        "locator": "第 1 节合成测试段",
                        "support_type": "bilingual_mapping",
                        "concept_note": "Broken excerpt_id.",
                    },
                ],
            )
            rc2, rep2, _ = run_cli(VALIDATOR_SCRIPT, str(out_broken))
            self.assertEqual(rc2, 1)
            self.assertTrue(any("source_id" in e for e in rep2["errors"]))
            self.assertTrue(any("excerpt_id" in e for e in rep2["errors"]))

    def test_invalid_support_type_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "out"
            write_valid_bundle(
                out_dir,
                evidence=[
                    {
                        "evidence_id": "SYN-EV-01",
                        "term_id": "SYN-T01",
                        "source_id": "SYN-SRC-01",
                        "excerpt_id": "SYN-EX-01",
                        "quote": "pores of internal width < 2 nm are classified as micropores.",
                        "locator": "Section 2.1",
                        "support_type": "keyword_guess",
                        "concept_note": "Invalid support_type enum.",
                    },
                    {
                        "evidence_id": "SYN-EV-02",
                        "term_id": "SYN-T01",
                        "source_id": "SYN-SRC-02",
                        "excerpt_id": "SYN-EX-02",
                        "quote": "微孔（micropore）指孔径宽度 < 2 nm 的孔道。",
                        "locator": "第 1 节合成测试段",
                        "support_type": "bilingual_mapping",
                        "concept_note": "Valid.",
                    },
                ],
            )
            rc, rep, _ = run_cli(VALIDATOR_SCRIPT, str(out_dir))
            self.assertEqual(rc, 1)
            self.assertTrue(any("support_type" in e for e in rep["errors"]))

    def test_duplicate_work_id_or_doi_in_sources_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "out"
            write_valid_bundle(
                out_dir,
                sources=[
                    {
                        "source_id": "SYN-SRC-01",
                        "work_id": "SYN-WORK-01",
                        "title": "Paper A",
                        "identifier": "10.0000/syn.work.01",
                        "language": "en",
                        "url": "https://example.invalid/a",
                        "read_scope": "excerpt_only",
                        "excerpts": [
                            {
                                "excerpt_id": "SYN-EX-01",
                                "quote": "pores of internal width < 2 nm are classified as micropores.",
                                "locator": "Section 2.1",
                            }
                        ],
                    },
                    {
                        "source_id": "SYN-SRC-01B",
                        "work_id": "SYN-WORK-01",
                        "title": "Paper A alternate URL",
                        "identifier": "10.0000/syn.work.01",
                        "language": "en",
                        "url": "https://example.invalid/a-mirror",
                        "read_scope": "excerpt_only",
                        "excerpts": [],
                    },
                    {
                        "source_id": "SYN-SRC-02",
                        "work_id": "SYN-WORK-02",
                        "title": "Paper B",
                        "identifier": "10.0000/syn.work.02",
                        "language": "zh",
                        "url": "https://example.invalid/b",
                        "read_scope": "excerpt_only",
                        "excerpts": [
                            {
                                "excerpt_id": "SYN-EX-02",
                                "quote": "微孔（micropore）指孔径宽度 < 2 nm 的孔道。",
                                "locator": "第 1 节",
                            }
                        ],
                    },
                ],
            )
            rc, rep, _ = run_cli(VALIDATOR_SCRIPT, str(out_dir))
            self.assertEqual(rc, 1)
            self.assertTrue(any("Duplicate work_id" in e for e in rep["errors"]))

    def test_silent_deletion_fails_and_unhandled_request_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            old_lib = root / "existing-library.json"
            write_json(old_lib, {"terms": [{"term_id": "SYN-T01"}, {"term_id": "SYN-T-DROPPED"}]})
            cr_file = root / "change-requests.json"
            write_json(cr_file, {"requests": [{"request_id": "REQ-01"}, {"request_id": "REQ-02"}]})

            out_dir = root / "out"
            write_valid_bundle(
                out_dir,
                mode="maintain",
                changes=[
                    {
                        "change_id": "CHG-01",
                        "request_id": "REQ-01",
                        "action": "verify",
                        "target_term_id": "SYN-T01",
                        "before": {"term_id": "SYN-T01"},
                        "after": {"term_id": "SYN-T01"},
                        "reason": "Verified SYN-T01.",
                        "evidence_ids": ["SYN-EV-01"],
                        "actor": "agent",
                    }
                ],
            )
            rc, rep, _ = run_cli(
                VALIDATOR_SCRIPT,
                str(out_dir),
                "--existing-library",
                str(old_lib),
                "--change-requests",
                str(cr_file),
            )
            self.assertEqual(rc, 1)
            self.assertTrue(any("Silent deletion" in e and "SYN-T-DROPPED" in e for e in rep["errors"]))
            self.assertTrue(any("Unhandled change request 'REQ-02'" in e for e in rep["errors"]))

    def test_offline_network_used_true_and_unreviewed_verified_fail(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            in_json = root / "input.json"
            write_json(
                in_json,
                {"case_id": "SYN-C02", "mode": "build", "network_policy": "offline_materials_only"},
            )
            out_dir = root / "out"
            write_valid_bundle(
                out_dir,
                mode="build",
                terms=[
                    {
                        "term_id": "SYN-T01",
                        "zh": "微孔",
                        "en": "micropore",
                        "subfield": "孔尺度与孔径分布",
                        "definition": "合成定义",
                        "usage_boundary": "孔宽 < 2 nm",
                        "aliases": [],
                        "evidence_ids": ["SYN-EV-01", "SYN-EV-02"],
                        "status": "collected",
                        "status_reason": "合成测试",
                        "review_status": "verified",
                    }
                ],
                run_log_overrides={"network_used": True},
            )
            rc, rep, _ = run_cli(VALIDATOR_SCRIPT, str(out_dir), "--input-json", str(in_json))
            self.assertEqual(rc, 1)
            self.assertTrue(any("Offline policy violation" in e for e in rep["errors"]))
            self.assertTrue(any("review_status='verified'" in e for e in rep["errors"]))

    def test_result_json_placeholder_leak_and_contract_mismatch_fail(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            in_json = root / "input.json"
            write_json(
                in_json,
                {
                    "case_id": "SYN-C02",
                    "mode": "build",
                    "network_policy": "offline_materials_only",
                    "output_contract": {"version": "1.0", "deliverables": 7},
                },
            )
            out_dir = root / "out"
            write_valid_bundle(out_dir, mode="build")
            res_json = root / "result.json"
            write_json(
                res_json,
                {
                    "parse_status": "ok",
                    "case_status": "completed",
                    "note": "TODO replace before submit",
                    "output_contract": {"version": "TAMPERED"},
                },
            )
            rc, rep, _ = run_cli(
                VALIDATOR_SCRIPT,
                str(out_dir),
                "--input-json",
                str(in_json),
                "--result-json",
                str(res_json),
            )
            self.assertEqual(rc, 1)
            self.assertTrue(any("placeholder leak" in e for e in rep["errors"]))
            self.assertTrue(any("output_contract" in e for e in rep["errors"]))


class TestPackageHygiene(unittest.TestCase):
    def test_github_url_and_package_limits(self) -> None:
        gh_path = PKG_ROOT / "GITHUB_URL.txt"
        self.assertTrue(gh_path.is_file(), "GITHUB_URL.txt must exist at package root")
        lines = [ln.strip() for ln in gh_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
        self.assertEqual(
            lines,
            [
                "https://github.com/Yuuki-git/bohriumGame/tree/new/challenges/11_writing_4ca18f1d",
                "SKILL.md",
            ],
        )

        skill_path = PKG_ROOT / "SKILL.md"
        skill_text = skill_path.read_text(encoding="utf-8")
        self.assertTrue(skill_text.startswith("---\nname:"))
        self.assertLessEqual(len(skill_text.encode("utf-8")), 18 * 1024)

        sub_text = (PKG_ROOT / "SUBMISSION.md").read_text(encoding="utf-8")
        for heading in ("## 好任务", "## 好作品", "## 好效果"):
            self.assertIn(heading, sub_text)

        entries = list(PKG_ROOT.rglob("*"))
        files = [p for p in entries if p.is_file()]
        self.assertLessEqual(len(files), 50)
        self.assertFalse(any(p.is_symlink() for p in entries))
        self.assertFalse(any(p.name == "__pycache__" or p.suffix in {".pyc", ".pyo"} for p in entries))


if __name__ == "__main__":
    unittest.main(verbosity=2)
