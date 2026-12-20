# SUBMISSION.md — Evidence-Bounded Retrieval Loop

## Intended use

This package is a reusable Agent Skill for bounded source retrieval and auditable iteration, not a set of prepared case answers. Its distinctive control loop is explicit: plan a finite branch → execute an authorized tool call or inspect a supplied response → evaluate only observed evidence → revise for a recorded gap, backtrack to the last validated checkpoint, stop, or hand off. It rejects cosmetic re-queries as iteration, bounds retries, and never converts a missing source, tool error, or permission denial into “zero results.”

The supplied challenge guide describes a finite source-repair setting with actual scientific documents and Crossref/Europe PMC/publisher responses, retained reference edges, iteration evidence, and organizer-local import states. At runtime the Skill requires the Agent to discover and inspect the actual inputs rather than assume this inventory is present. It forbids live network search for this challenge, global/current coverage claims, and invented documents, queries, results, metrics, or traces. The local import state remains local evidence only.

## Files

- `SKILL.md` is the runtime entrypoint. It specifies intake, full contract inspection, finite plans, actual-call logging, evidence-linked evaluation, bounded strategy revision, idempotent retry, backtracking, stopping/handoff, and exact-contract finalization.
- `templates/run-trace.template.yaml` is a blank trace scaffold with no events or case answers.
- `templates/run-trace.schema.json` is a JSON Schema structural aid for a trace. It does not verify that an event or evidence reference is true.
- `scripts/loop_gate.py` is a standard-library-only local policy guard. It consumes a decision-state JSON created by the Agent from the real trace; it never searches, reads case files, sends requests, derives relevance, counts results, or calculates search-quality metrics. It returns a next-action recommendation or rejects malformed state.
- `tests/test_loop_gate.py` uses synthetic policy states and `synthetic://` locators only. It contains no paper/case fixtures, simulated search results, or run traces.

## Runtime use

1. Load this Skill. Read all files beneath `/input`, including actual `/input/case.json`, task, source responses, documents, graph/material artifacts and manifests. Do not infer content from filenames.
2. Read the entire actual `output_contract` and preserve its exact `case_id`. Work only under `/app/work` and `/app/output`. Save `/app/output/result.json` early only if the truthful partial satisfies the complete contract; otherwise keep it under `/app/work` and state the blocker through an allowed channel. Finalize against the exact contract, not the trace template.
3. Freeze a finite branch plan and limits. For every actual tool invocation, log exact non-secret parameters before the call and the actual response or error after it, including identifiers/locators and observed truncation/access status. Supplied-response inspection is not a new search. Keep the log append-only.
4. Evaluate each branch against concrete task blocks and actual evidence locators. Revise only for an observed gap and a materially different authorized strategy. If no evidence-backed distinct branch is allowed, report a partial/stopped loop rather than inventing iteration.
5. Retry only an observed transient failure when idempotency is documented or keyed, with the same request fingerprint and at most one retry. Preserve each attempt separately. Backtrack only to an identified validated checkpoint; do not lose valid partial evidence.
6. Stop on the declared budget, no marginal yield without an outstanding justified branch, unresolved contradictory signals, or an access/contract/integrity blocker. Hand off the exact unresolved question and evidence packet; never fabricate a human decision.

### Optional guard invocation

Create a decision-state JSON in `/app/work` from actual logged work, then run from this package root:

```text
PYTHONDONTWRITEBYTECODE=1 python -u -B scripts/loop_gate.py /app/work/gate-state.json
```

The input object has exactly these top-level keys: `run_id`, `plan_version`, `requested_action`, `evidence_refs`, `evaluated_response_ids`, `observed_gap`, `marginal_yield`, `quality_signal`, `pending_required_branches`, `budget`, `request`, `retry`, `failed_branch_valid`, `last_validated_checkpoint`, and `human_required`. `budget` contains `calls_used`, `calls_limit`, `revisions_used`, `revisions_limit`; `request` contains prior/proposed fingerprints and an optional `idempotency_key`; `retry` contains the observed-transient flag, idempotency flag, and attempts for that request. The guard requires at least one evidence locator and evaluated response ID before continuing, revising, or retrying. For an authorized retry it requires matching fingerprints, a stable key, transient/idempotent evidence and exactly one prior attempt. A revision needs an observed gap and a materially different request. The guard routes quality conflicts/insufficiency to handoff, and invalid branches to the last validated checkpoint where possible.

**Example policy input only — synthetic, not a trace, query execution, candidate, or case result:**

```json
{"run_id":"synthetic-demo","plan_version":"p1","requested_action":"revise_plan","evidence_refs":["synthetic://response/r1"],"evaluated_response_ids":["synthetic-r1"],"observed_gap":true,"marginal_yield":"gained","quality_signal":"consistent","pending_required_branches":1,"budget":{"calls_used":1,"calls_limit":4,"revisions_used":0,"revisions_limit":2},"request":{"prior_fingerprint":"synthetic-q1","proposed_fingerprint":"synthetic-q2","idempotency_key":null},"retry":{"prior_error_transient":false,"operation_idempotent":false,"attempts_for_request":0},"failed_branch_valid":true,"last_validated_checkpoint":"synthetic-cp1","human_required":false}
```

Expected illustrative recommendation, not evidence: `{"decision":"revise_plan", ...}`. The guard cannot verify whether caller-supplied evidence references or booleans are truthful; those must be checked against actual tool traces and source artifacts by the Agent. Its output is a policy recommendation, never an automatic search authorization.

## Local checks and limits

Run from this directory using Python 3.9+ and the standard library only:

```text
PYTHONDONTWRITEBYTECODE=1 python -u -B -m unittest discover -s tests -v
```

The tests exercise only decision-guard branches and malformed states. They do not execute retrieval, validate an actual trace against the schema, parse a case `output_contract`, assess scientific relevance, establish source coverage, or show benchmark improvement. Package authoring did not produce an actual case result, search trace, source metric, or platform score; those require the official runtime case inputs and native tool evidence. No network access is needed by the package.

## Safety and known limitations

The helper is deliberately a conservative recommendation gate, not a retrieval orchestrator. It cannot authenticate evidence, decide whether a query is scientifically relevant, validate source IDs, enforce an external tool's real budget, or guarantee that the caller's claimed gap/quality signal is supported. Keep actual call/response evidence and human choices in the append-only trace and independently check them. The official result schema varies by case; only that case's complete `output_contract` defines valid `/app/output/result.json` fields and partial state. No GitHub URL is supplied or claimed.
