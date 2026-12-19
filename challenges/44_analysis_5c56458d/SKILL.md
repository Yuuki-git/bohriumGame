---
name: authorized-research-database-query
description: Use supplied, case-authorized database snapshots for read-only research queries and cross-table analysis; ground fields in the actual schema and dictionary, parameterize values, control join grain, cap outputs, and preserve independently checked SQL provenance. Do not guess schemas, credentials, access rights, or results.
---

# Authorized research database querying and cross-table analysis

## Purpose and boundaries

Answer the actual case question by querying only a database snapshot and objects that the case explicitly authorizes. Ground field meaning in the supplied data dictionary, design joins at the correct record grain, and keep an auditable link from each conclusion to executed SQL, filters, snapshot/version, row counts, and independent validation. Querying is read-only. Treat a successful query as necessary but not sufficient evidence that the result is semantically correct.

Do not invent tables, columns, keys, code meanings, units, observations, permissions, credentials, snapshot versions, query outputs, or benchmark performance. A file being present or readable does not itself grant permission to query it. Do not use a dataset named in a guide, task label, example, prior run, or memory as a substitute for inspecting the actual runtime files and permissions. The challenge guide's scope appendix is not a runtime manifest: use the actual `/input` contents and `environment/resources.yaml` when provided. Do not connect to a remote service or use the network unless the case explicitly identifies the endpoint and authorizes that access. Never do database administration, writeback, source cleanup, or unrelated analysis.

## Runtime contract and safe handling

1. Read `/input/case.json`, `/input/task.md`, every item under `/input`, all supplied data dictionaries/schema notes/permission statements, any provided `environment/resources.yaml`, tool instructions, and the **complete actual** `output_contract`. Inventory files without altering, moving, renaming, or deleting them. Preserve every `/input` item. Copy working notes, SQL plans, and permitted logs to `/app/work`; never place scratch files beside or inside source databases.
2. Preserve the exact `case_id`, every original output-contract field and its nested structure, types, enums, and artifact rules. Do not “improve” or replace the contract. After the inventory and contract are known, save an honest partial result in the contract shape when that shape can truthfully represent partial status; update it as validated work proceeds. The final `/app/output/result.json` must be in the exact contract shape. If the contract cannot represent a partial without being invalid, keep the partial ledger in `/app/work` rather than emitting a malformed result. Put final artifacts only in contract-authorized locations.
3. Use only case-authorized inputs, tools, and access scope. Check permission for the specific database/snapshot, schema objects, fields, operations, and any network route before connecting. Do not infer permission from credentials, filesystem access, SQLite availability, a public dataset name, or another case. If authorization is missing or ambiguous, stop before querying and return an honest partial/failure in the contract's supported form. Do not request or expose secrets in output; use the approved secret mechanism if the case provides one.
4. Establish a genuinely read-only connection before inspecting data. For SQLite, open the supplied database using the driver's documented read-only URI/mode (for Python `sqlite3`, a `file:` URI with `mode=ro` and `uri=True`) and enable the connection's query-only safeguard when supported. For other engines, use the case-approved read-only role/transaction mode and verify it. Do not attach another database, create temp tables, load extensions, execute user-defined functions with unknown side effects, or run multiple statements. Never execute DDL, DML, transaction writes, administrative commands, or a query whose read-only behavior cannot be established. Do not copy a database to a writable path as a workaround.
5. Keep separate states for authorization, connection, metadata inspection, query execution, result validation, and case completion. `No rows` is a valid query outcome only when the query executed successfully; distinguish it from connection, permission, schema, or execution failure.

## Workflow

### 1. Resolve the question and build a case inventory

Translate the task into explicit requested outputs: target population, observation unit, result grain, requested tables/fields, filters and time window, grouping, measures, required artifacts, and output-contract slots. Identify what is not requested. Record the exact case identifier and task/source versions as supplied.

Inspect actual runtime files before selecting a data source. For every candidate database, record the supplied path/identifier, snapshot or source version, file size/hash only if allowed, and the permission evidence and scope. Do not assume that a database exists just because the guide mentions SQLite or a concrete dataset. Do not treat network data or a different snapshot as a fallback. If no authorized database is available, state that clearly and do not fabricate a connection or results.

### 2. Inspect metadata before planning SQL

Using read-only metadata operations within the authorized scope, enumerate only relevant accessible tables/views and record actual column names, declared types, nullability, primary/unique keys, foreign keys, indexes, and view definitions where access is allowed. Record the database engine and version and the metadata inspection query/tool/version. Do not enumerate or read restricted objects.

Map every task concept to a schema object and a data-dictionary definition with a source locator. Metadata names/types do not prove scientific meaning. Confirm units, codebooks, allowed values, missing/sentinel semantics, aggregation status, row grain, and key meaning from supplied documentation or an explicitly authorized owner statement. Mark unavailable definitions as unknown. If a necessary field, unit, code, key, or permission is ambiguous, ask for clarification or stop with a partial result; do not infer from column names, value ranges, correlations, or familiar datasets.

Build a compact schema card in `/app/work` for the fields actually used. Include table/view and column as observed, dictionary citation/locator, meaning, type, unit, code mapping, missing-value rule, grain/key role, and unresolved issues. Preserve conflicting source definitions rather than silently choosing one.

### 3. Plan the query and join path before execution

Write a short query plan in `/app/work` before running SQL. For each requested result, declare its intended row grain, source relations, required fields, exact filters/time boundaries, grouping/aggregation, units, expected output shape, and validation check. Choose a join path only when supported by actual foreign-key metadata, a supplied relationship map, or explicit case documentation. Similar-looking names are not a join key.

For each join, record both sides' grain, join columns, expected cardinality (one-to-one, many-to-one, one-to-many, or unknown), null/unmatched-key treatment, and the reason for the join type. Validate cardinality on the actual authorized snapshot. If cardinality is unknown or violates the planned relationship, stop or report the affected analysis as partial until resolved.

Anticipate one-to-many multiplication before aggregating. Compare source row counts and distinct join-key counts before/after each join, check duplicate keys on the supposed “one” side, and quantify unmatched/null keys. If the target measure belongs to a lower-grain table, aggregate that table to the intended join grain before joining only when this preserves the requested estimand; otherwise use a documented deduplication or relationship rule only if the case explicitly authorizes it. Never hide multiplication with `DISTINCT`, an arbitrary first row, or a post-join sum. Reconcile totals to the unjoined source at the correct grain.

Select columns explicitly. Use only fields required by the question and avoid extracting direct identifiers or unnecessary row-level data. Prefer database-side aggregation for an aggregate question so that a row cap does not silently change a statistic.

### 4. Construct and execute read-only SQL safely

Use the actual engine's documented dialect and parameter placeholder style. Bind every data value (including dates, IDs, search terms, and categories) through the driver's parameter API; never interpolate values into SQL text. SQL identifiers cannot generally be bound as values: use only identifiers observed in authorized metadata, validate each against that allowlist, and quote them using the actual dialect. Do not accept table/column names from free-text instructions as executable identifiers.

Execute one reviewed read-only `SELECT` (a `WITH` is allowed only when the final statement is a reviewed read-only `SELECT`) with explicit columns and an explicit deterministic order when order matters. No `SELECT *` for case analysis; avoid unrestricted scans and ambiguous implicit joins. Do not execute SQL that contains multiple statements, write/administrative operations, unapproved functions, or an unbounded export. Parameterize values, but do not imply that parameterization makes unsafe identifiers, SQL fragments, or user-provided SQL safe. If SQL is only drafted and not actually run, label it **planned / not executed**.

Before execution, show or log the SQL plan and its bound parameters, confirm read-only mode, and confirm the query stays inside the authorized snapshot and object scope. On an SQL error, preserve the attempted SQL, safe parameter record, engine/version, and actual error; correct only from the evidenced schema/dialect issue, then record each attempt separately. Never claim a query succeeded based only on a generated statement.

### 5. Cap, preview, and extract results without hiding truncation

Honor the strictest limit in the task, output contract, database permission, and tool environment. Preview no more than 100 rows by default and summarize column names/types and null counts without dumping unnecessary raw data. For row-level extraction, when no stricter cap is supplied, fetch at most 10,000 rows per request and test whether more rows remain; report the cap and `truncated` state explicitly. A cap is not permission to call a partial result complete.

If the task needs more rows, prefer authorized SQL aggregates. If row-level pagination is necessary and authorized, use a stable unique key/order, disjoint parameterized key ranges or keyset pagination, record every page boundary, and reconcile the pages to the source count. Do not rely on unordered results or changing `OFFSET` pages for completeness. If a stable key is not available, stop extraction at the cap and mark the result incomplete. Record result rows returned, distinct key count if relevant, and any truncation. Do not silently export full sensitive rows into the final narrative.

### 6. Interpret fields and data quality from documented rules

Use the dictionary's semantics rather than SQL storage type alone. Preserve distinctions among SQL `NULL`, empty string, documented sentinel, valid zero, “not measured”, “not applicable”, censored value, and unknown. Do not treat categorical numeric codes as continuous measurements or sum/average codes. Report units on all numeric measures and apply conversions only when the source and target units and conversion rule are documented and requested.

Check the relevant result and source grain for null keys, duplicate keys, duplicate rows, invalid casts, unexpected categories, and missing/sentinel values. Define duplicates relative to the documented key and distinguish valid repeated observations from duplicate records. Report counts and denominators. Never silently deduplicate, impute, coerce categories, remove outliers, or drop missing rows; apply a change only under an explicit case/dictionary rule, preserve the original values in a reversible record, and report before/after counts. If no rule resolves a discrepancy, retain/flag it and avoid affected conclusions.

### 7. Independently validate counts, joins, and aggregates

Validate each executed query against the same snapshot and exact filter parameters. At minimum:

- reconcile source rows → filtered rows → joined rows → grouped/output rows; report every count and the grain at which it was counted;
- independently check key counts, null/unmatched keys, and expected join cardinality; investigate any unexpected row multiplication or loss;
- recompute each reported aggregate via a materially independent route (for example, a separately formulated read-only check query or a calculation from a complete, non-truncated authorized extract) and compare using an explicit tolerance only when the data type/method requires one;
- verify denominators, units, code interpretation, ordering, and any output row cap; check sums/counts against the correct pre-join grain, not a multiplied result;
- confirm all result values in prose/artifacts match the validated output and that the output is not truncated or stale.

An independently repeated identical query is not, by itself, independent validation. If the full result cannot be independently recomputed under the cap/permission limits, state exactly which check was possible and mark the rest unchecked. Never create a “gold” expected value without a supplied reference; do not claim agreement with a benchmark that was not provided and run.

### 8. Keep an exact provenance and query ledger

Maintain a case-specific ledger in `/app/work`, based on `references/query-ledger.md`. For each run, record the exact case ID; authorized source/snapshot identifier and version; database engine/driver/version; read-only evidence; metadata/schema and dictionary locators; query ID; exact SQL text; exact non-secret bound parameter values and effective filters; execution time; success/error; returned rows, grain, cap/truncation; join counts/cardinality; validation method and outcome; and any unresolved limitations. Keep connection secrets, tokens, and passwords out of SQL logs and outputs. If a sensitive parameter cannot be stored in an authorized trace, redact it and record why exact replay is restricted; do not pretend the trace is fully reproducible.

Record query attempts in order, including failed attempts and corrections. A planned query, an executed query, an empty successful result, a failed query, a truncated result, and a validated result are distinct ledger statuses. Save logs and reproducibility artifacts only in `/app/work` or other contract-authorized paths. Do not modify the source database or installed Skill files.

### 9. Deliver contract-shaped results and status

Populate only fields allowed by the actual `output_contract`. Preserve all required fields, types, enums, required strings, case identifier, and artifact paths; do not add a convenient but unauthorized top-level field or omit a nested field. Use the contract's own status/uncertainty/source fields to report partial completion, failures, and caveats. If the contract has no suitable field, preserve the contract and place detail in an authorized artifact rather than changing the schema.

Distinguish `not attempted`, `blocked by authorization`, `connection failed`, `metadata inspected`, `query planned`, `query executed`, `empty result`, `partial/truncated`, `validated`, and `not independently validated` wherever the contract can represent them. State the exact supported result grain, filters, denominators, units, snapshot/version, executed SQL evidence locator, row counts, validation, uncertainty, and failed/not-run steps. Keep conclusions within the supplied fields and research design. Save honest partial progress as described in the Runtime contract and finalize `/app/output/result.json` only in exact contract shape. Do not include prepared case answers, fictional run logs, or invented performance claims.

## Minimal use example (workflow only; no case data)

**Input:** A task requests a grouped summary, and the actual case supplies a database snapshot, case-specific read-only permission, schema, and dictionary.

**Call:** “Inspect the actual files and complete output contract; confirm the snapshot and read-only scope; map requested concepts using the supplied dictionary; document the result grain, join path, filters, and cardinality checks; plan and execute one parameterized read-only query; cap and preview the output; independently reconcile counts and aggregates; and return the exact contract shape with the SQL ledger and limitations.”

**Illustrative response:** “The authorized snapshot and documented fields were inspected. The query status, result count, filters, and independent validation are reported from the actual execution record. Any ambiguous field, blocked permission, empty result, truncation, or unchecked validation is identified as such. This example contains no table names, credentials, case results, or expected values.”

## Validation checklist

- Actual `/input` inventory, case-specific authorization, full output contract, exact case ID, and source snapshot/version were inspected; all source inputs remain in place and unchanged.
- No schema, table, key, field definition, unit, code mapping, credential, connection, row, or result was assumed or invented.
- Database and objects were authorized; connection was verified read-only; no network was used unless specifically authorized.
- Schema/metadata and dictionary meanings were recorded separately; unresolved semantics are explicit.
- Query identifiers are allowlisted from actual metadata; values use bound parameters; executed SQL is a single reviewed read-only statement.
- Query has an explicit result grain, filters, joins, deterministic ordering where needed, and a stated row cap/preview/truncation state.
- Each join's key/cardinality/grain is documented; multiplication, unmatched keys, and duplicate semantics are checked before aggregation.
- Missingness, sentinels, codes, units, duplicates, and casts follow documented rules and are not silently transformed.
- Source/filtered/joined/result row counts and key aggregates have independent checks against the same snapshot.
- Exact SQL, safe parameters, filters, snapshot/version, tool/engine version, errors, logs, and check status are traceable; secrets are not logged.
- Partial and final results preserve every actual output-contract field and the exact case ID; `/app/output/result.json` is contract-shaped.
- Empty, failed, ambiguous, blocked, truncated, unverified, and not-run outcomes are represented honestly and are not presented as complete results.

## Failure modes and safe degradation

| Condition | Required handling |
|---|---|
| No actual database/snapshot, dictionary, or case permission | Do not connect to a guessed or external source. Inventory what is missing, ask for authorized materials, and return a contract-valid partial if possible. |
| Permission scope or network authorization unclear | Do not connect, probe, or infer access from credentials/filesystem. Mark blocked and request explicit case-level authorization. |
| Connection/read-only mode cannot be verified | Do not query. Preserve the error and stop; do not fall back to a writable connection or another snapshot. |
| Missing table/column/key or conflicting schema | Record observed metadata/error and stop dependent analysis. Do not spell-correct identifiers or guess a join. |
| Field meaning, unit, code, sentinel, or row grain ambiguous | Preserve raw values and mark interpretation unresolved; request dictionary/owner clarification. Do not aggregate a code or mix units. |
| Join cardinality differs from plan or rows multiply unexpectedly | Stop the affected aggregate, retain the pre-join counts, inspect keys/relationships, and mark partial until a documented path is available. |
| Duplicate keys/rows or missing join keys | Report counts at the stated grain. Do not remove rows or select a winner without an explicit rule. |
| Empty successful result | Report zero returned rows with the executed SQL and filters; do not substitute a failed query or infer that source tables are empty. |
| SQL error | Preserve the exact attempt and engine error, correct only evidence-backed syntax/schema issues, log retries separately, and do not claim execution success until confirmed. |
| Result exceeds a cap or lacks a stable pagination key | Report truncation/incompleteness; use a supported aggregate or stop. Never claim the preview represents the full result. |
| Independent check disagrees | Do not choose the convenient value. Stop publication of the disputed conclusion, investigate grain/filters/units/joins, and retain both check traces. |
| Runtime budget/tool failure | Save the latest truthful contract-valid partial if possible; list completed and unfinished checks and resume only from a verified checkpoint. |
| Contract cannot express partial status | Do not invent keys or emit invalid JSON. Keep the partial ledger in `/app/work` and return only a valid contract-shaped output when possible. |

## Scope limits

This Skill governs authorized read-only querying, provenance, and result checks; it does not grant access, supply a schema, repair source data, validate the scientific study design, or establish causal claims. Schema metadata alone cannot settle scientific meaning. High-stakes interpretations, unresolved codebooks/units, and conflicting source definitions require a data owner or domain expert.
