#!/usr/bin/env python3
"""Synthetic-only tests for finite domains and ledger arithmetic; not science cases."""
from copy import deepcopy
import importlib.util
import json
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("validate_plan_ledger", ROOT / "scripts" / "validate_plan_ledger.py")
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)
TEMPLATE = json.loads((ROOT / "templates" / "plan_ledger_template.json").read_text(encoding="utf-8"))


def synthetic_ledger():
    ledger = deepcopy(TEMPLATE)
    ledger["case_id"] = "SYNTHETIC-ONLY"
    ledger["evidence_register"] = [{
        "evidence_id": "SYN-E1", "class": "ASSUMPTION",
        "inspection_status": "inspected", "locator": "synthetic fixture"
    }]
    ledger["variables"] = [{
        "variable_id": "SYN-P", "domain": {
            "kind": "step_interval", "min": 1, "max": 3, "step": 1, "endpoint": "inclusive"
        }, "selected_values": [2], "evidence_refs": ["SYN-E1"]
    }]
    first = ledger["candidates"][0]
    first.update({
        "status": "generated", "plan_role": "synthetic balanced",
        "parameter_assignments": [{"variable_id": "SYN-P", "value": 2, "evidence_refs": ["SYN-E1"]}],
        "cost_lines": [{"quantity": 2, "unit_price": 3, "line_total": 6,
                         "currency": "USD", "evidence_ref": "SYN-E1"}],
        "cost_totals": {"status": "estimated", "by_currency": {"USD": 6}},
        "time_tasks": [
            {"task_id": "SYN-T1", "hands_on_minutes": 2, "elapsed_minutes": 5,
             "queue_wait_minutes": 0, "people": 1, "predecessor_ids": []},
            {"task_id": "SYN-T2", "hands_on_minutes": 1, "elapsed_minutes": 3,
             "queue_wait_minutes": 2, "people": 2, "predecessor_ids": ["SYN-T1"]},
        ],
        "time_totals": {"status": "estimated", "person_minutes": 4, "elapsed_minutes": 10},
    })
    for candidate in ledger["candidates"][1:]:
        candidate.update({"status": "not_generated", "not_generated_reason": "synthetic test slot"})
    return ledger


class PlanLedgerTests(unittest.TestCase):
    def test_blank_template_is_structural_only_and_warns(self):
        errors, warnings = MODULE.validate(deepcopy(TEMPLATE))
        self.assertEqual(errors, [])
        self.assertTrue(any("no candidate plan generated" in warning for warning in warnings))

    def test_synthetic_domain_cost_and_time_arithmetic_pass(self):
        errors, warnings = MODULE.validate(synthetic_ledger())
        self.assertEqual(errors, [])
        self.assertEqual(warnings, [])

    def test_out_of_domain_value_and_wrong_cost_are_rejected(self):
        ledger = synthetic_ledger()
        ledger["candidates"][0]["parameter_assignments"][0]["value"] = 4
        ledger["candidates"][0]["cost_lines"][0]["line_total"] = 5
        errors, _ = MODULE.validate(ledger)
        self.assertTrue(any("outside finite step interval" in error for error in errors))
        self.assertTrue(any("does not equal line_total" in error for error in errors))

    def test_dependency_cycle_is_rejected(self):
        ledger = synthetic_ledger()
        tasks = ledger["candidates"][0]["time_tasks"]
        tasks[0]["predecessor_ids"] = ["SYN-T2"]
        errors, _ = MODULE.validate(ledger)
        self.assertTrue(any("dependency cycle" in error for error in errors))


if __name__ == "__main__":
    unittest.main(verbosity=2)
