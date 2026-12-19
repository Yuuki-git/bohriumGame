#!/usr/bin/env python3
"""Synthetic-only regression tests for validate_plan_ledger.py.

These fixtures are invented shape/arithmetic checks. They are not official cases,
scientific sources, resource quotes, experimental results, or benchmark answers.
"""
from __future__ import annotations

import copy
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import validate_plan_ledger as validator  # noqa: E402


def base_ledger() -> dict:
    return {
        "ledger_version": "1.0",
        "case_id": "synthetic-only",
        "status": {"parse_status": "ok", "case_status": "partial"},
        "objective": {"research_objective": "synthetic shape test"},
        "evidence": {
            "scientific_sources": [{"id": "S1", "locator": "synthetic fixture"}],
            "organizer_contracts": [{"id": "C1", "locator": "synthetic fixture"}],
            "assumptions": [{"id": "A1", "text": "synthetic assumption"}],
            "approvals": [],
        },
        "parameter_domains": [
            {"name": "dose", "min": 0, "max": 2, "step": 1, "unit": "synthetic"},
            {"name": "mode", "values": ["low", "high"]},
        ],
        "controls": [],
        "candidates": [],
        "preference": {"selected_version": None},
        "failure_modes": [],
        "validation": [],
        "change_log": [],
    }


def empty_candidate(version: str, reason: str) -> dict:
    return {
        "version": version,
        "status": "not_generated",
        "role": "synthetic slot",
        "not_generated_reason": reason,
        "parameters": {},
        "steps": [],
        "resources": [],
        "cost": {"currency": None, "lines": [], "stated_fees": [], "total": None},
        "time": {"tasks": [], "person_time": None, "elapsed_time": None},
        "validation": [],
    }


def generated_candidate() -> dict:
    return {
        "version": "v1",
        "status": "generated",
        "role": "synthetic arithmetic fixture",
        "parameters": {"dose": 1, "mode": "low"},
        "steps": [{"id": "step1", "source_ref": "S1", "assumption_ref": "A1"}],
        "resources": [{"id": "r1", "contract_ref": "C1"}],
        "cost": {
            "currency": "SYN",
            "lines": [{"quantity": 2, "unit_price": 3, "extended_cost": 6, "currency": "SYN"}],
            "stated_fees": [{"name": "synthetic fee", "amount": 1, "currency": "SYN"}],
            "total": 7,
        },
        "time": {
            "tasks": [
                {"id": "prep", "duration": 2, "people": 1, "queue_duration": 1, "predecessors": []},
                {"id": "read", "duration": 3, "people": 1, "queue_duration": 0, "predecessors": ["prep"]},
            ],
            "person_time": 5,
            "elapsed_time": 6,
        },
        "validation": [],
    }


def test_valid_synthetic_ledger() -> None:
    ledger = base_ledger()
    ledger["candidates"] = [generated_candidate(), empty_candidate("v2", "not needed in synthetic fixture"), empty_candidate("v3", "not needed in synthetic fixture")]
    valid, errors, _warnings = validator.validate_ledger(ledger)
    assert valid, errors


def test_domain_violation_is_rejected() -> None:
    ledger = base_ledger()
    ledger["candidates"] = [generated_candidate(), empty_candidate("v2", "synthetic"), empty_candidate("v3", "synthetic")]
    ledger["candidates"][0]["parameters"]["dose"] = 1.5
    valid, errors, _warnings = validator.validate_ledger(ledger)
    assert not valid
    assert any("step grid" in error for error in errors), errors


def test_arithmetic_and_cycle_are_rejected() -> None:
    ledger = base_ledger()
    ledger["candidates"] = [generated_candidate(), empty_candidate("v2", "synthetic"), empty_candidate("v3", "synthetic")]
    ledger["candidates"][0]["cost"]["total"] = 8
    ledger["candidates"][0]["time"]["tasks"][0]["predecessors"] = ["read"]
    valid, errors, _warnings = validator.validate_ledger(ledger)
    assert not valid
    assert any("cost.total" in error for error in errors), errors
    assert any("cycle" in error for error in errors), errors


def main() -> int:
    test_valid_synthetic_ledger()
    test_domain_violation_is_rejected()
    test_arithmetic_and_cycle_are_rejected()
    print("synthetic validator tests: PASS (3 tests; no official case data used)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
