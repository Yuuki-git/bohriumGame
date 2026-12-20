"""Synthetic policy-state tests; no papers, cases, searches, or traces are fixtures."""
import importlib.util
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("loop_gate", ROOT / "scripts" / "loop_gate.py")
loop_gate = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(loop_gate)


def state(**changes):
    base = {
        "run_id": "synthetic-policy-test",
        "plan_version": "p1",
        "requested_action": "revise_plan",
        "evidence_refs": ["synthetic://response/r1"],
        "evaluated_response_ids": ["synthetic-r1"],
        "observed_gap": True,
        "marginal_yield": "gained",
        "quality_signal": "consistent",
        "pending_required_branches": 1,
        "budget": {"calls_used": 1, "calls_limit": 4, "revisions_used": 0, "revisions_limit": 2},
        "request": {"prior_fingerprint": "q1", "proposed_fingerprint": "q2", "idempotency_key": None},
        "retry": {"prior_error_transient": False, "operation_idempotent": False, "attempts_for_request": 0},
        "failed_branch_valid": True,
        "last_validated_checkpoint": "cp1",
        "human_required": False,
    }
    base.update(changes)
    return base


class LoopGateTests(unittest.TestCase):
    def test_schema_is_parseable_and_template_has_no_events(self):
        schema = json.loads((ROOT / "templates" / "run-trace.schema.json").read_text(encoding="utf-8"))
        self.assertEqual(schema["type"], "object")
        self.assertIn("events", schema["properties"])
        template = (ROOT / "templates" / "run-trace.template.yaml").read_text(encoding="utf-8")
        self.assertIn("events: []", template)
        self.assertIn("plan_versions: []", template)
        self.assertNotIn("tool_call_started", template)

    def test_evidence_gap_and_distinct_request_permit_revision(self):
        self.assertEqual(loop_gate.recommend(state())["decision"], "revise_plan")

    def test_same_request_cannot_be_called_a_revision(self):
        s = state(request={"prior_fingerprint": "q1", "proposed_fingerprint": "q1", "idempotency_key": None})
        self.assertEqual(loop_gate.recommend(s)["decision"], "stop")

    def test_no_yield_without_observed_gap_stops(self):
        self.assertEqual(loop_gate.recommend(state(marginal_yield="none", observed_gap=False))["decision"], "stop")

    def test_budget_exhaustion_stops(self):
        s = state(budget={"calls_used": 4, "calls_limit": 4, "revisions_used": 0, "revisions_limit": 2})
        self.assertEqual(loop_gate.recommend(s)["decision"], "stop")

    def test_conflicting_quality_signal_hands_off(self):
        self.assertEqual(loop_gate.recommend(state(quality_signal="conflict"))["decision"], "human_handoff")

    def test_invalid_branch_restores_checkpoint(self):
        self.assertEqual(loop_gate.recommend(state(failed_branch_valid=False))["decision"], "backtrack")

    def test_invalid_branch_without_checkpoint_hands_off(self):
        self.assertEqual(loop_gate.recommend(state(failed_branch_valid=False, last_validated_checkpoint=None))["decision"], "human_handoff")

    def test_retry_requires_same_fingerprint_transient_idempotent_and_key(self):
        s = state(
            requested_action="retry",
            request={"prior_fingerprint": "q1", "proposed_fingerprint": "q1", "idempotency_key": "key-1"},
            retry={"prior_error_transient": True, "operation_idempotent": True, "attempts_for_request": 1},
        )
        self.assertEqual(loop_gate.recommend(s)["decision"], "retry")
        s["retry"]["attempts_for_request"] = 2
        self.assertEqual(loop_gate.recommend(s)["decision"], "human_handoff")

    def test_continue_requires_pending_planned_branch(self):
        s = state(requested_action="continue_as_planned", pending_required_branches=0)
        self.assertEqual(loop_gate.recommend(s)["decision"], "stop")

    def test_missing_evaluation_evidence_blocks_continuation(self):
        s = state(evidence_refs=[], evaluated_response_ids=[])
        self.assertEqual(loop_gate.recommend(s)["decision"], "human_handoff")

    def test_invalid_shape_rejected(self):
        s = state()
        s["surprise"] = True
        with self.assertRaises(loop_gate.StateError):
            loop_gate.recommend(s)


if __name__ == "__main__":
    unittest.main()
