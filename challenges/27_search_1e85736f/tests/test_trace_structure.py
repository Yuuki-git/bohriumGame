#!/usr/bin/env python3
"""Synthetic-only structure checks; no case papers, source calls, or expected answers."""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SKILL = (ROOT / "SKILL.md").read_text(encoding="utf-8")
TEMPLATE = (ROOT / "references" / "trace-ledger-template.md").read_text(encoding="utf-8")


def test_skill_runtime_and_workflows_are_present() -> None:
    for phrase in (
        "name: source-bounded-literature-tracking",
        "output_contract",
        "every item under `/input`",
        "/app/work",
        "/app/output/result.json",
        "Crossref",
        "Europe PMC",
        "organizer-local",
        "reference graph",
        "track_packet_intake.py",
        "audit_tracking_result.py",
        "--strict",
        "## Workflow",
        "## Validation",
        "## Failure Modes",
    ):
        assert phrase.lower() in SKILL.lower(), f"Missing phrase in SKILL.md: {phrase}"


def test_template_keeps_provenance_and_local_scope() -> None:
    for phrase in (
        "**not** the case's `output_contract`",
        "Exact query/request",
        "response locator",
        "citing record → cited target",
        "Prior snapshot/state ID",
        "Safe conclusion (local only)",
        "Do not calculate or report citation counts",
    ):
        assert phrase.lower() in TEMPLATE.lower(), f"Missing phrase in template: {phrase}"


def test_scripts_exist_and_disable_bytecode() -> None:
    for rel in ("scripts/track_packet_intake.py", "scripts/audit_tracking_result.py"):
        p = ROOT / rel
        assert p.is_file(), f"Missing script: {rel}"
        txt = p.read_text(encoding="utf-8")
        assert "sys.dont_write_bytecode = True" in txt, f"Missing dont_write_bytecode in {rel}"


def test_synthetic_graph_and_import_delta_do_not_claim_global_novelty() -> None:
    # Names and values below are invented test tokens, not literature records.
    before = {"SYN-DOC-A": {"local_state": "seen"}}
    after = {
        "SYN-DOC-A": {"local_state": "seen"},
        "SYN-DOC-B": {"local_state": "imported"},
    }
    synthetic_edges = [
        {"citing": "SYN-DOC-A", "cited": "SYN-DOC-B", "locator": "synthetic edge"}
    ]

    assert all(edge["citing"] in after and edge["cited"] in after for edge in synthetic_edges)
    assert all(edge["locator"] for edge in synthetic_edges)
    local_additions = set(after) - set(before)
    assert local_additions == {"SYN-DOC-B"}
    # Local appearance establishes only local snapshot presence, not publication novelty.
    assert "globally_new" not in after["SYN-DOC-B"]


if __name__ == "__main__":
    test_skill_runtime_and_workflows_are_present()
    test_template_keeps_provenance_and_local_scope()
    test_scripts_exist_and_disable_bytecode()
    test_synthetic_graph_and_import_delta_do_not_claim_global_novelty()
    print("test_trace_structure: ALL PASSED")
