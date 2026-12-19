# Local graph-question helper — `buct-20261126-18`

This package contains a reusable **local graph validator and bounded path/candidate helper**. It is not an official ARM package, benchmark submission, platform-compatible reproducer, or genuine execution trace.

## Authoring-time status: blocked, no case graph

The authoring workspace contains the task description and metadata only. It does **not** contain an actual graph, case-specific runtime input or resource manifest, official ARM schema, or native trace format/session. The task description says 8 nodes and 10 edges and asks for six answerable questions with paths plus two questions the graph cannot answer. Those are targets, not case data.

Accordingly:

- No graph nodes or edges, case questions, paths, answers, or unanswerable questions are asserted here.
- `templates/runtime_input.template.json` and `templates/question_path_ledger.template.json` are intentionally blank placeholders, not graph fixtures or benchmark answers.
- `arm_manifest.json` is a local inventory/status notice, not an official ARM manifest. `characterization.json` records the no-case blocker. No platform compatibility or score is claimed.
- The metadata asks for `trace/trace.jsonl`. That file is intentionally absent because no genuine native trace schema or session is available. `trace/README.md` explains the absence; the local run log and synthetic tests are not substitutes.
- The supplied target counts (8/10/6/2) are recorded only as task targets. They are not used as fabricated case counts.

## Local input contract

`src/reproduce.py` exposes a package-local JSON wrapper. Since the actual runtime schema was not supplied, map a real runtime input to these fields explicitly rather than guessing. Keep the actual `case_id` and full `output_contract` at the top level; when present, including explicit `null`, the helper copies both values unchanged to its report and does not interpret the contract.

Required fields:

- `nodes`: list of objects with unique, non-empty string `id`; optional non-empty string `label` (the ID is used as the display label when omitted).
- `edges`: list of objects with unique, non-empty string `id`, `source` and `target` node IDs that exist in `nodes`, and a non-empty string `relation`.
- Edge direction is exactly `source` → `target`. The helper does not create reverse edges or infer missing relations. Extra fields are ignored.

Optional `closed_world_completeness` declaration:

- `complete`: JSON boolean. Only literal `true` counts as an explicit assertion.
- `scope`: non-empty string describing which graph/query scope the caller asserts complete.

This local wrapper is not an official runtime schema. `templates/runtime_input.template.json` contains `null` node/edge fields deliberately and is not runnable until populated from an actual graph.

## What the helper does

- Validates node IDs, edge IDs, edge endpoint references, relation labels, and optional closed-world declaration structure.
- Enumerates directed **simple** paths (no repeated nodes), bounded by `--max-hops` (default 3; hard maximum 64) and `--max-paths` (default 1000; hard maximum 10000). The output reports when the candidate/path cap truncated enumeration.
- Emits one candidate for each enumerated path. Each candidate names the actual starting node and directed edge IDs, asks for the reached node, and carries the corresponding node/edge path as support. It never fabricates a path or answer from absent data. Candidates still need human review for task fit and wording; they are not official benchmark answers.
- Does not propose negative/unanswerable questions. `assess_pair(...)` can check a caller-supplied pair of actual node IDs. A found path is positive evidence. When no path is found, the result is unknown unless the caller explicitly supplies `closed_world_completeness.complete: true` and a non-empty scope. Even then, a negative directed-reachability conclusion is limited to that declared scope, and only applies after the bound covers every possible simple path (`max_hops >= node_count - 1`). The helper cannot verify the caller's completeness assertion. Absence in an incomplete graph is never treated as proof that the graph cannot answer a question.

## Run on a later-supplied graph

After mapping the actual runtime case into the local wrapper, run from this directory:

```text
PYTHONDONTWRITEBYTECODE=1 python -u -B src/reproduce.py --input "D:\path\to\actual-local-graph.json" --max-hops 3 --max-paths 1000 --output "D:\path\to\local-candidates.json"
```

Without `--output`, the local analysis report is written to stdout. With `--output`, the parent directory must already exist; the helper rejects symlink/junction/reparse components and uses create-only output semantics, refusing to overwrite any existing target. Exit code `0` means the local wrapper passed mechanical validation and local analysis completed; `2` means invalid/unreadable input or invalid bounds. This is not benchmark completion, semantic validation, or score. The helper performs no network calls and installs no packages.

For a pair check from local Python code, import `src/reproduce.py` and call `assess_pair(payload, source_id, target_id, max_hops=...)`. Both endpoints must be IDs in the supplied graph. The result explicitly distinguishes a found path, an absent path without a closed-world condition, a too-short bound, and a no-path result under a caller-declared complete scope.

## Blank ledger and synthetic tests

The ledger template has six empty answerable slots and two empty unanswerable slots because those are the task's requested target counts. Slot labels are ledger-only bookkeeping; every question, answer, path, and completeness basis is blank pending the actual case graph. Do not fill an unanswerable slot from a missing path unless the explicit closed-world condition is established.

Offline tests use a small, explicitly synthetic graph only. It is not the benchmark graph and does not mimic the task's requested 8/10 counts. From this package directory:

```text
PYTHONDONTWRITEBYTECODE=1 python -u -B D:/GAME/21_skill3/challenges/74_knowledge_buct-20261126-18/tests/test_reproduce.py
```

These are helper unit tests only; no case execution or benchmark score is claimed.
