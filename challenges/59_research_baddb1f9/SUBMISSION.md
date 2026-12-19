# Submission notes — Bounded Literature Search and Screening Audit

## Intended use

This Skill is for a research question that needs a finite, reviewable search and screening record. It guides an agent to inspect the actual packet, decompose the question, scope authorized sources, preserve literal queries and source responses, link each record to source/field locators, screen every required record against explicit criteria, explain ranking, identify missing coverage, and recover without losing the last validated evidence. It is reusable across disciplines because it starts from the current task and records unknowns rather than embedding domain-specific terms or assumed answers.

The challenge guide describes a fixed finite snapshot with actual questions, nine attributed papers, query inputs, and all-record screening. The package treats those as assertions to reconcile against current input, not as preloaded evidence. It does not contain paper data, query results, a whiteboard, or fixed answers. It does not invent detailed subcriteria for the high-level 16-item rubric; any exact rubric in a case must be preserved as provided.

## Contents

- `SKILL.md` — primary runtime workflow and contract-first delivery requirements.
- `templates/search-ledger.csv` — blank, one-header-row event ledger for query/response provenance, record fields, screening, ranking, gaps, and recovery.
- `references/search-ledger-field-guide.md` — row semantics and safe field-use guidance.
- `tests/test_structure.py` — package-only structural checks; no literature, case results, source calls, or network.
- `preflight.py` — standard-library package integrity checks for text encoding/size, Skill frontmatter, and blank ledger structure.

No third-party dependency, source connector, network permission, or runtime script is required. The template is copied to `/app/work` only during an actual run; `/app/output/result.json` must follow that run's exact `output_contract`, not this ledger.

## Runtime behavior and limits

At runtime, inspect every item under `/input`, read the exact `case_id` and entire `output_contract`, and work under `/app/work`. A partial `/app/output/result.json` is saved early only when it already satisfies the full contract; otherwise keep the draft in work. Final output preserves the case ID and every required field. Only the current case/task and an available authorized tool can permit external retrieval; the concrete challenge scope is a finite snapshot, so no live database search is implied. Every actual query and response must be recorded exactly as observed, and every status, count, decision, or source claim must have supporting evidence. The Skill distinguishes supplied, planned, executed, failed, empty-in-response, inaccessible, and unattempted branches; it never invents human review, citation counts, global novelty, exhaustive recall, or platform scores.

## Minimum call example (illustrative template only)

```text
Input: the current /input/case.json, /input/task.md, and every actual item under /input.
Call: load this Skill; inventory all inputs; copy case_id; inspect the complete output_contract; create a bounded work plan and run-specific ledger under /app/work; inspect supplied evidence and make only case/tool-authorized requests; preserve exact query/response and source locators; screen/rank with explicit criteria; write /app/output/result.json only in the exact contract.
Expected shape: the contract's own fields and values, with the original case_id, actual evidence, run status, uncertainties, omissions, and permitted artifacts. No generic JSON schema or example literature result is supplied by this package.
```

## Local checks and evidence boundary

Run from this package root using the requested commands:

```text
PYTHONDONTWRITEBYTECODE=1 python -u -B -m unittest discover -s tests -v
PYTHONDONTWRITEBYTECODE=1 python -u -B preflight.py
```

These tests validate package structure only. They do not run a search, inspect a case, authenticate a source, establish scientific relevance, verify coverage, evaluate a rubric, or measure benchmark improvement. No formal case result, score, actual search, network request, or platform comparison was performed while authoring this package.
