# Submission — Authorized research database querying and cross-table analysis

## What this package provides

This package is a reusable, read-only workflow for research database cases. It forces the runtime agent to inspect the actual case inputs, data dictionary, schema, permission scope, and complete output contract before selecting a source or writing SQL. It treats query provenance and data grain as first-class evidence: values are bound as parameters, identifiers are checked against observed metadata, output is capped and labeled, one-to-many joins are checked for multiplication, and reported aggregates are independently reconciled.

`references/query-ledger.md` is a blank, per-case schema/query/provenance ledger. It contains no database names, records, credentials, expected answers, or formal case outputs. It is a reusable structure that the runtime agent copies into `/app/work` and fills only from actual authorized evidence.

## Runtime use

1. Load `SKILL.md` as the active Skill.
2. Read `/input/case.json`, `/input/task.md`, every supplied `/input` item, the complete `output_contract`, permission statements, dictionary/schema material, and any actual `environment/resources.yaml`. Preserve all input items and do not treat the challenge guide's dataset appendix as a runtime manifest.
3. Work under `/app/work`, inventory and record the actual authorized snapshot, and save a truthful partial contract-shaped result when possible. Keep the source database and all input files unchanged.
4. Inspect only authorized metadata through a verified read-only connection. Build the schema card and resolve field meanings, units, codes, missing values, keys, grain, and relationships from actual documentation. If authorization or semantics are missing, stop affected work and report the limitation.
5. Write and review a query plan before execution. Verify join cardinality and pre-join grain. Use explicit observed identifiers, driver-bound values, one reviewed read-only `SELECT`/`WITH` statement, explicit filters, and an explicit cap or aggregate strategy.
6. Record exact SQL, non-secret parameters, filters, snapshot/version, tool versions, row counts, join counts, errors, and validation in a case ledger. Preview results without claiming a truncated result is complete.
7. Independently reconcile source/filtered/joined/grouped counts and key aggregates using a materially different check route. Distinguish not-run, blocked, failed, empty, partial, unvalidated, and validated states.
8. Write only the exact actual output-contract shape to `/app/output/result.json`; preserve the exact `case_id` and every contract field. Never include a prepared case answer or invented run evidence.

## Guardrails and limits

The Skill does not grant access, supply credentials, create a schema, choose undocumented code meanings, repair source data, or permit network use. It never writes to a database and does not use a familiar UCI/SQLite dataset merely because a label suggests one. Actual runtime files and permission evidence control. Missing dictionaries, ambiguous fields/units, unknown row grain, failed read-only verification, unexpected join multiplication, permission failure, empty results, and disagreements between checks remain visible and can block a conclusion.

No official fixed case, benchmark, whiteboard, result, score, A/B comparison, speedup, or correctness claim was run or included in this package. The tests are structural/synthetic-only and do not stand in for the organizer's cases. The package does not create a GitHub link, commit, push, or submission record.

## Verification

From the repository root, use the required no-bytecode invocation:

```text
PYTHONDONTWRITEBYTECODE=1 python -u -B challenges/44_analysis_5c56458d/tests/test_skill_structure.py
PYTHONDONTWRITEBYTECODE=1 python -u -B _tools/preflight_pkg.py challenges/44_analysis_5c56458d --no-github
```

These checks validate package structure and text contracts only. They do not connect to a database or generate a result JSON.
