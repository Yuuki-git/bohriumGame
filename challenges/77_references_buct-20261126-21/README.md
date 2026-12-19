# Reproducible literature-search evidence utility

**Status: local tooling only; no case search performed.** The available guide asks for a reproducible search strategy (database, date range, Boolean logic) and inclusion/exclusion reasons for five selected papers. The authoring workspace contains no case-specific topic, search concepts, database list, retrieved papers, case input, runtime contract, official ARM schema, or native trace specification. The task text does not identify a scientific topic, so this package deliberately contains no proposed query, paper, screening decision, or case result.

## What is included

- `src/reproduce.py` validates a caller-supplied local search plan and evidence ledger. It does **not** search databases, fetch papers, create queries, or infer inclusion/exclusion decisions.
- `templates/search-plan.template.json` is an empty field guide, not a real search strategy or case input.
- `templates/screening-ledger.template.json` is empty and contains no papers.
- `tests/test_reproduce.py` uses explicitly synthetic in-memory records only.
- `arm_manifest.json` and `characterization.json` are local inventories and no-case notices, not official ARM outputs.
- `execution/run.log`, `execution/results/README.md`, and `trace/README.md` disclose that no actual case run or native trace exists. `trace/trace.jsonl` is intentionally absent.

## Local helper contract

The local JSON wrapper accepts optional `case_id` and `output_contract` values, preserved without interpretation, plus these fields:

- `topic`, `research_question`, `scope`, `date_range`, and `selection_criteria`: only actual case/user-supplied values belong here.
- `searches`: an ordered list of planned or executed database queries. Each record preserves database and interface, exact Boolean query, fields, limits/date boundaries, status, and execution evidence. `planned` is never treated as `executed`; an executed query needs an actual timestamp and records/response evidence.
- `records`: caller-supplied candidate records with literal bibliographic text, source locator, inclusion/exclusion/unresolved decision, reason, and evidence references. A decision without supplied evidence is mechanically flagged.
- `inventory_status`: `complete`, `partial`, or `truncated`. Missing records are not proof of no search results unless source inventory is explicitly complete.

Run:

```text
PYTHONDONTWRITEBYTECODE=1 python -u -B src/reproduce.py --input path/to/local-plan.json
```

To write a report, pass `--output` to a **new file** whose parent directory already exists; existing files and symlink/junction/reparse paths are rejected. The helper performs no network access and never emits a bibliography or scientific finding by itself. Its report is not an official runtime result and does not certify query reproducibility or literature relevance.

## What remains blocked

A real case run requires the actual topic/question, authorized database names and access conditions, date range, search scope, actual sources/records, and the complete runtime `output_contract`. Until those are supplied, no query can honestly be frozen and no five-paper inclusion/exclusion table can be produced. No search, retrieval, or scoring was performed here. This non-Skill benchmark package has no verified official ARM/native-trace convention; do not treat the local inventory as platform-compatible output.