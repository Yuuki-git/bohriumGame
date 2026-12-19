#!/usr/bin/env python3
"""Deterministic, evidence-gated decision helper; never performs retrieval."""
import argparse
import json
import sys
from pathlib import Path

ACTIONS = {"continue_as_planned", "revise_plan", "retry", "backtrack", "stop", "human_handoff"}
YIELDS = {"gained", "none", "unknown"}
SIGNALS = {"consistent", "conflict", "insufficient"}
TOP_KEYS = {
    "run_id", "plan_version", "requested_action", "evidence_refs", "evaluated_response_ids",
    "observed_gap", "marginal_yield", "quality_signal", "pending_required_branches",
    "budget", "request", "retry", "failed_branch_valid", "last_validated_checkpoint",
    "human_required",
}


class StateError(ValueError):
    pass


def _is_nonnegative_int(value):
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def _validate(state):
    if not isinstance(state, dict):
        raise StateError("state must be a JSON object")
    missing = TOP_KEYS - state.keys()
    extra = state.keys() - TOP_KEYS
    if missing or extra:
        raise StateError("state keys mismatch; missing=%s extra=%s" % (sorted(missing), sorted(extra)))
    for key in ("run_id", "plan_version"):
        if not isinstance(state[key], str) or not state[key].strip():
            raise StateError("%s must be a non-empty string" % key)
    if state["requested_action"] not in ACTIONS:
        raise StateError("requested_action is not a supported action")
    for key in ("evidence_refs", "evaluated_response_ids"):
        values = state[key]
        if not isinstance(values, list) or any(not isinstance(x, str) or not x.strip() for x in values):
            raise StateError("%s must be a list of non-empty strings" % key)
    for key in ("observed_gap", "human_required"):
        if not isinstance(state[key], bool):
            raise StateError("%s must be boolean" % key)
    if state["marginal_yield"] not in YIELDS:
        raise StateError("marginal_yield must be gained, none, or unknown")
    if state["quality_signal"] not in SIGNALS:
        raise StateError("quality_signal must be consistent, conflict, or insufficient")
    if not _is_nonnegative_int(state["pending_required_branches"]):
        raise StateError("pending_required_branches must be a non-negative integer")
    budget = state["budget"]
    if not isinstance(budget, dict) or set(budget) != {"calls_used", "calls_limit", "revisions_used", "revisions_limit"}:
        raise StateError("budget must contain exactly calls_used, calls_limit, revisions_used, revisions_limit")
    for key, value in budget.items():
        if not _is_nonnegative_int(value):
            raise StateError("budget.%s must be a non-negative integer" % key)
    if budget["calls_limit"] == 0 or budget["revisions_limit"] == 0:
        raise StateError("call and revision limits must be positive")
    request = state["request"]
    if not isinstance(request, dict) or set(request) != {"prior_fingerprint", "proposed_fingerprint", "idempotency_key"}:
        raise StateError("request must contain exactly prior_fingerprint, proposed_fingerprint, idempotency_key")
    for key, value in request.items():
        if value is not None and (not isinstance(value, str) or not value.strip()):
            raise StateError("request.%s must be a non-empty string or null" % key)
    retry = state["retry"]
    if not isinstance(retry, dict) or set(retry) != {"prior_error_transient", "operation_idempotent", "attempts_for_request"}:
        raise StateError("retry must contain exactly prior_error_transient, operation_idempotent, attempts_for_request")
    for key in ("prior_error_transient", "operation_idempotent"):
        if not isinstance(retry[key], bool):
            raise StateError("retry.%s must be boolean" % key)
    if not _is_nonnegative_int(retry["attempts_for_request"]):
        raise StateError("retry.attempts_for_request must be a non-negative integer")
    if not isinstance(state["failed_branch_valid"], bool):
        raise StateError("failed_branch_valid must be boolean")
    checkpoint = state["last_validated_checkpoint"]
    if checkpoint is not None and (not isinstance(checkpoint, str) or not checkpoint.strip()):
        raise StateError("last_validated_checkpoint must be a non-empty string or null")


def recommend(state):
    """Return a conservative policy recommendation from caller-supplied audited state.

    This guard checks state shape and transition conditions, not truth of evidence refs.
    """
    _validate(state)
    action = state["requested_action"]
    budget = state["budget"]
    evidence_ok = bool(state["evidence_refs"]) and bool(state["evaluated_response_ids"])
    calls_exhausted = budget["calls_used"] >= budget["calls_limit"]
    revisions_exhausted = budget["revisions_used"] >= budget["revisions_limit"]

    def result(decision, reason):
        return {"decision": decision, "reason": reason, "run_id": state["run_id"],
                "plan_version": state["plan_version"], "evidence_refs": state["evidence_refs"]}

    # Mandatory safety exits supersede a requested transition.
    if state["human_required"] or state["quality_signal"] in {"conflict", "insufficient"}:
        return result("human_handoff", "human judgment is required by the recorded quality state")
    if not state["failed_branch_valid"]:
        if state["last_validated_checkpoint"]:
            return result("backtrack", "branch failed validation; restore the last validated checkpoint")
        return result("human_handoff", "invalid branch has no validated checkpoint to restore")
    if calls_exhausted or revisions_exhausted:
        return result("stop", "declared call or strategy-revision budget is exhausted")
    if action != "stop" and not evidence_ok:
        return result("human_handoff", "no evaluated response and evidence locator support continuation")
    if action == "stop":
        return result("stop", "caller requested an explicit stop")
    if action == "human_handoff":
        return result("human_handoff", "caller requested human review")
    if action == "backtrack":
        if state["last_validated_checkpoint"]:
            return result("backtrack", "restore the supplied last validated checkpoint")
        return result("human_handoff", "backtrack requested without a validated checkpoint")
    if action == "retry":
        retry = state["retry"]
        same_request = (state["request"]["prior_fingerprint"] is not None
                        and state["request"]["prior_fingerprint"] == state["request"]["proposed_fingerprint"])
        safe = (retry["prior_error_transient"] and retry["attempts_for_request"] == 1
                and same_request
                and (retry["operation_idempotent"] or state["request"]["idempotency_key"] is not None))
        if safe:
            return result("retry", "one same-request retry is safe under recorded idempotency evidence")
        return result("human_handoff", "retry is not proven transient, idempotent, same-request, and within the one-retry bound")
    if action == "revise_plan":
        req = state["request"]
        materially_different = (req["prior_fingerprint"] is not None
                                and req["proposed_fingerprint"] is not None
                                and req["prior_fingerprint"] != req["proposed_fingerprint"])
        if state["marginal_yield"] == "none" and not state["observed_gap"]:
            return result("stop", "no marginal yield and no observed gap justifies another branch")
        if not state["observed_gap"] or not materially_different:
            return result("stop", "revision lacks both an observed gap and a materially different request")
        if revisions_exhausted:
            return result("stop", "strategy-revision budget is exhausted")
        return result("revise_plan", "recorded gap and materially different request support bounded revision")
    if action == "continue_as_planned":
        if state["pending_required_branches"] == 0:
            return result("stop", "no pending required branch remains")
        return result("continue_as_planned", "evaluated evidence supports continuing a preplanned branch")
    raise StateError("unreachable action")


def main(argv=None):
    parser = argparse.ArgumentParser(description="Recommend a bounded retrieval-loop transition; never searches.")
    parser.add_argument("state_json", help="path to decision-state JSON assembled from the actual run trace")
    args = parser.parse_args(argv)
    try:
        state = json.loads(Path(args.state_json).read_text(encoding="utf-8"))
        print(json.dumps(recommend(state), ensure_ascii=False, sort_keys=True))
    except (OSError, UnicodeError, json.JSONDecodeError, StateError) as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
