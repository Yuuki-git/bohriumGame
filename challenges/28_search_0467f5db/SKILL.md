---
name: search-coverage-audit
description: "Audit bibliographic search coverage against a finite, independently sourced known set; match each reference to supplied results, attribute misses to actionable query or source causes, and report only evidenced supplementary gains. Use for fixed-case search coverage and omission analysis. Do not claim live-database recall or global literature completeness."
---

# Search Coverage Audit

## Purpose and boundaries

Use this skill to turn a fixed research question, a finite known-reference set, and the search evidence actually supplied into a reproducible coverage audit. The deliverable is an auditable chain from scope and known-set provenance through query/response evidence, record-level matching, miss attribution, and measured iteration changes.

This is not a live search, systematic-review eligibility or full-text review, nor proof of recall, global novelty, or latest-publication status. A large result list is not a denominator. A missing record is not evidence that it is irrelevant. No result in a supplied response is evidence only about that response, query, source, and declared scope—not about the entire database or field.

Do not submit prepared answers for the organizer's cases. Derive all case-specific records and claims from the actual runtime input.

## Fixed-case evidence handling

The fixed scope specifies nine real, attributed scientific source documents; actual Crossref / Europe PMC / publisher responses; a retained reference graph; concrete query/reference/iteration/quality workflows; and organizer-local incremental-import states. Verify them in the input:

| Supplied evidence, if present | Required handling | Do not claim |
|---|---|---|
| Attributed scientific source documents (the case scope describes nine) | Inventory each actual document; read the actual content with available tools; record its input path, title/attribution as shown, relevant page/section/reference location, and extraction status. Reconcile the observed file/document count with the described nine. Derive the known set from the task's stated reference-set rule or explicit lists, and preserve each reference's source-document lineage. | That nine source documents equal nine denominator records; that a described document was inspected if absent/unreadable; or that their references exhaust a field. |
| Crossref, Europe PMC, and publisher responses | Use the actual supplied request/response artifacts and trace metadata. Record provider, exact query, searched fields, response path/identifier, time/window if supplied, pagination/completeness/error state if supplied, and record IDs. | A live lookup, database-wide coverage, an API status, or a successful query not evidenced by the supplied response. Do not make external network calls. |
| Retained reference graph | Preserve the graph as supplied, including node/edge IDs, direction, provenance, and source locations. Cite the input path or an exact copy retained under `/app/work`. Use only evidenced edges; distinguish an observed edge from a proposed traversal. | Missing edges, citation counts, full-text access, or graph completeness not stated by the artifact. |
| Query, reference, iteration, and quality workflows | Extract the actual query strings, source/field/window, iteration order, reference decisions, quality checks, and outcomes. Keep links to the underlying traces. | A query, review, manual check, or quality result that did not occur or is not evidenced. |
| Organizer-local incremental-import states | Preserve actual state labels/values, timestamps, cursors, counts, and input paths verbatim when present. Describe them as organizer-local snapshot/state evidence. | Live provider state, global synchronization, a completed import, or a state transition that is not explicitly recorded. |

If an expected artifact is absent, unreadable, or incomplete, state that precisely and continue with the available evidence as a partial audit. Do not reconstruct missing responses or source content from titles, labels, domain knowledge, or remembered database behavior.

## Runtime contract (mandatory)

1. **Inventory all input.** Enumerate every item under `/input` recursively, including `case.json`, `task.md`, subdirectories, source documents, response payloads, graphs, logs, and attachments. Inspect every item with the available text/PDF/document tools. Record unreadable or unsupported items rather than silently skipping them. Read the actual `/input/case.json`, `/input/task.md`, and the complete actual `output_contract`; do not infer the contract from a prior case or this Skill.
2. **Respect actual paths and schema.** Work only in `/app/work` for intermediate manifests, copied evidence, ledgers, and checkpoints. Put final results and editable artifacts under `/app/output`. Read the actual schema/contract, including required properties, types, enums, nesting, and additional-field rules. Preserve the full field set defined by the actual `output_contract`, follow its required/optional-field rules, and include the exact `case_id` from the input. Do not invent field names, status values, data, or a substitute schema. Place details only in fields/artifacts the real contract permits.
3. **Checkpoint honestly.** As soon as the actual contract permits a valid partial result, write an early `/app/output/result.json` that preserves the contract-defined field set and exact `case_id`, uses only contract-valid values, and clearly identifies partial state if the contract permits it. Update it in place to the final result. If a partial result cannot satisfy the actual contract, checkpoint the work ledger under `/app/work` and wait until a compatible result can be written; never emit invalid JSON/schema merely to checkpoint. Do not leave a partial result presented as final.
4. **Do not alter source evidence.** Treat `/input` as read-only. Retain provenance and exact source paths. If the workflow requires a working copy of a graph or response under `/app/work`, copy it without changing its contents and record the copy relationship.
5. **No network.** Do not call Crossref, Europe PMC, publishers, or any external service. Analyze only actual supplied responses and local evidence. A planned query is not an executed query; an absent response is not a negative result.

## Workflow

### Step 0 — Deterministic Packet Intake & Frozen-Denominator Preview

Immediately run the read-only packet intake & DOI/title matcher before computing coverage or attributing misses:

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/audit_coverage_packet.py \
  --input-dir /input --work-dir /app/work --init-output /app/output/result.json
```

Inspect `/app/work/coverage_intake.json` for SHA-256 hashes, `case_id`, `output_contract`, Crossref / Europe PMC / publisher responses, reference graph files, local import states, normalized DOI/title matches, and frozen-denominator cumulative gains (`|M_i| / |K|`, `N_i = M_i - M_{i-1}`).

### 1. Define and freeze the audit frame

From the actual task, extract the research question, eligible publication types/population/topic, language/date limits, sources, query budget, baseline, unit of analysis, and requested output. Keep the requested scope distinct from any assumptions. Resolve unclear constraints from the actual input where possible; otherwise record the ambiguity and proceed conservatively.

Create a finite known set **before** comparing it with search results. Use only the case's declared independent reference-list/source method or explicit provided reference list. Search-result rows cannot create the denominator. If the task says attributed source documents define the reference pool, extract the relevant citations from the actual documents and retain a document/page/section reference for every row. Reconcile actual documents inspected with the stated nine-document scope; do not assume all nine are present or that each contributes one reference.

Set the unit of analysis before counting (normally a unique scholarly work, not a database row). Preserve preprints, accepted manuscripts, and versions as linked records unless the task's rule says otherwise; do not merge distinct works because their titles look alike. Deduplicate only with evidence and retain all source-row IDs and variants. Freeze a versioned known set with a stable key per work, the eligibility rule, provenance, and any explicit scope exclusions. Exclude only under a stated scope rule with evidence. Unavailable full text, missing metadata, non-retrieval, an ambiguous identity, or a missing source response is **not** an exclusion. Keep uncertain records in the denominator and label their state.

### 2. Reconstruct actual search evidence

Build an inventory of each query run and each actual source response. For every run retain the literal query, provider/source, field(s), filters/date window, run/iteration ID, response artifact and record IDs, response completeness/error/pagination evidence, and the local-import state if one is present. Distinguish an empty complete response from a missing, truncated, failed, or uninspected response. Never infer completeness from a plausible result count.

Keep candidate records returned by searches separate from the frozen known set. Rank or screen candidates only to the extent requested, with a short per-record relevance/screening reason and source location; missing metadata should remain missing. Do not write fabricated abstract, full-text, citation, retraction, access, or publication-status claims. Report response-sourced metadata as response-sourced, not independently verified unless it was checked against another actual artifact.

### 3. Match every known record to every relevant run

Create a pairwise ledger for every `known_reference × query/source/iteration` combination, including pairs that were not assessed. Use these identity rules in order:

1. **Exact identifier:** normalize DOI (case-fold; remove `doi:` or DOI resolver prefix and surrounding whitespace/trailing citation punctuation) and compare exact DOI strings. Compare other persistent IDs only within the same namespace. Preserve the original value alongside the normalized value.
2. **Conflict check:** if identifiers disagree, or the same identifier maps to materially conflicting title/authors, mark `identifier conflict / manual review`; do not force a match or silently merge.
3. **Candidate identity:** when a persistent ID is absent, compare normalized title plus author(s) and year. A title-only or fuzzy text match is a candidate, not a definite match. Record the compared fields and exact evidence; adjudicate manually if actual evidence permits, otherwise keep `ambiguous`.
4. **No matching evidence:** distinguish `not located in inspected response` (only if that response is actually available and its scope/completeness is evidenced) from `not assessed` (response absent, unreadable, incomplete, or not searched). Never convert either state into irrelevance or exclusion.

Each ledger row must point to the known-set key, run/source/iteration, response artifact and raw result ID (or explicitly explain why none exists), match class, supporting/conflicting fields, decision, reviewer/audit status, and uncertainty. The matrix must account for every frozen known-set record; do not report only matches.

### 4. Attribute omissions at record level

For every record not definitely matched, state a primary actionable category and evidence. Use `observed` only when the artifacts demonstrate the cause; otherwise label it `hypothesis` or `unresolved` and say what would verify it. Useful categories include:

- terminology/concept gap: a documented term or alias in the actual reference is absent from the exact query;
- field restriction: relevant text is present in an available record but the query searched different/narrower fields;
- date/type/language boundary: the actual record conflicts with a declared filter;
- source/response limitation: the record is absent from a specific supplied response, or that response is missing/partial; do not assert database non-indexing without authoritative evidence;
- record/version/identifier problem: conflicting IDs, variant records, parse/extraction failure, or title/author/year mismatch;
- execution/import problem: a supplied trace or organizer-local state explicitly shows a failed, skipped, or incomplete step;
- unresolved: evidence does not support a more specific attribution.

For each miss include: known-set key and citation as supplied; its source lineage; state (`not located`, `ambiguous`, or `not assessed`); exact run/source/field/filter checked; observed evidence; attribution confidence/basis; one targeted next action (query reformulation, field, filter, source-response review, reference-graph edge, or identity adjudication); and whether that action was actually executed. Generic statements such as “database coverage” or “bad keywords” are insufficient without a record-specific link to evidence.

### 5. Run and measure targeted supplementary work

Choose supplementary work from the miss ledger, not by blindly rerunning synonyms. Formulate a concrete query or evidence check from the record's actual title/abstract/author/identifier/reference wording and the diagnosed cause. State the target misses, exact proposed query and fields/source, expected discriminating signal, and budget. Do not make a live query. Execute only against an actual local corpus/response or recorded supplied iteration; otherwise mark `proposed / not executed` and claim no benefit.

For each evidenced iteration `i`, retain the parent/baseline run ID and response path. Let `K` be the frozen eligible known-set IDs, `M_i` the cumulative **definitely matched unique work IDs** through iteration `i`, and `N_i = M_i − M_(i−1)` the newly matched known-set IDs. Report:

- observed known-set coverage: `|M_i| / |K|` (or `N/A` when `|K| = 0`);
- newly evidenced matches: `|N_i|` and the exact IDs;
- unresolved / ambiguous / not-assessed counts separately;
- response completeness and source limitations for each iteration.

The denominator stays fixed across comparable iterations. A repeated row, alternate database copy of an already matched work, an unadjudicated candidate, a synonym rerun with no new definite known-set match, or an unexecuted query earns **zero claimed coverage benefit**. A newly found candidate outside `K` is useful candidate discovery but is not a known-set coverage gain. If independent evidence requires adding a work to the reference set, create a new frozen set version with provenance and the inclusion rule, and recompute all compared iterations against that same new version; show the old-denominator results separately.

Stop when the declared query budget is reached, the actionable miss categories have no locally testable next step, or an iteration yields no new definite known-set matches and no unresolved high-priority identity issue remains. State which condition occurred; do not imply exhaustive searching.

### 6. Quality check and produce result

Before finalizing, verify:

- every `/input` item was inspected or has a recorded reason/status for not being readable;
- actual `case_id` and every actual output-contract field are preserved and schema-valid;
- the known set is independent of returned results, frozen, deduplicated under the stated unit rule, and fully source-attributed;
- every known-set key has a row/state for each relevant run, including unresolved and not-assessed cases;
- confirmed matches have reproducible identity evidence; conflicts and near matches are not silently promoted;
- numerator is a set of unique confirmed works and denominator is the unchanged frozen set;
- every claimed supplementary gain has a supplied execution/response trace and a newly matched key;
- graph edges, database responses, and local import states are cited at their actual paths and not generalized beyond them;
- partial work, missing sources, uncertainty, and remaining misses are explicit; no unperformed work is described as completed.

Audit all ambiguous/conflicting identities. For exact matches, perform the quality checks requested by the input; if a sample is used, record the selection rule, sample size, and actual outcomes. Do not claim agreement or quality metrics without observations. Keep detailed editable ledgers under `/app/output` only where the contract permits them, otherwise under `/app/work` and cite them from an allowed output field. Finalize `/app/output/result.json` only after validating against the actual contract.

## Output content

Use only the actual contract's field names and shape. Where allowed, report scope and known-set version; denominator rule/count; per-run/source evidence and per-record states; ranking basis if requested; miss reasons and targeted action; executed supplementary work and unique additions; source/local-state limits, uncertainty, and change/quality notes. Cite paths/IDs and page/section locations. Use only contract-valid statuses; never invent missing values or fields.

## Validation

Before finalizing `/app/output/result.json`, run the strict deterministic verifier until `"ok": true`:

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/verify_coverage_result.py \
  --intake /app/work/coverage_intake.json --result /app/output/result.json --strict
```

Use `references/coverage-ledger-template.md` as a blank run sheet and field checklist; adapt labels to the real input and output contract. The synthetic-only checks in `tests/test_coverage_invariants.py` and `tests/test_coverage_toolkit.py` require only Python's standard library (`PYTHONDONTWRITEBYTECODE=1 python3 -B`).

## Failure modes and safe degradation

- **No reference list / unclear reference-set rule:** report that the denominator cannot yet be grounded; extract only where the task explicitly defines an independent source method. Ask for clarification if possible. Do not use returned results as a proxy denominator.
- **Source docs missing or unreadable:** list actual missing/unreadable paths; keep the intended scope visible, mark affected known references not assessed, and return a contract-valid partial result if possible.
- **No response or service trace:** record `not assessed` / `not executed`; no zero-result claim, source failure attribution, or supplementary benefit.
- **Incomplete response or local import:** preserve its exact local state and bound conclusions to available records; do not label it a complete provider search.
- **Ambiguous IDs, duplicates, or versions:** preserve separate rows and links pending adjudication; no denominator removal or definite match without evidence.
- **No new match after supplementary work:** record the iteration and `0` new confirmed known-set matches only if an actual response shows this; otherwise say the iteration was not executed. Keep coverage unchanged.
- **Contract mismatch or malformed input:** do not invent fields or silently discard original fields. Preserve working evidence under `/app/work`, explain the incompatibility in any contract-valid partial result, and avoid claiming a valid final result until resolved.
