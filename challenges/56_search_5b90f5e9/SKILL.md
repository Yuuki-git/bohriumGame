---
name: reproducible-systematic-screening
description: Run a bounded, reproducible systematic-review search-record and title/abstract screening workflow with versioned criteria, conservative deduplication, independent decisions, evidence excerpts, human-only conflict adjudication, and auditable counts. Use for systematic/scoping review search protocols and title/abstract inclusion-exclusion; not for full-text quality appraisal, data extraction, analysis, or manuscript writing.
---

# Reproducible Systematic Screening

## Purpose and boundaries

This Skill governs a finite, auditable search-record and title/abstract screening workflow. It is not a substitute for a reviewer's scientific judgment. It does not perform full-text quality appraisal, risk-of-bias assessment, data extraction, statistical analysis, evidence synthesis, or manuscript writing; those tasks are outside this Skill. Never claim global recall, a comprehensive live search, or full-text review from a finite snapshot.

For the associated Harbor challenge, obey the concrete scope in the supplied guide: use the actual fixed research question(s), actual supplied query inputs, and the provided finite snapshot; inspect the actual case/material files; do not search the network or infer sources/papers from labels. Do not prepare answer records in advance. No fixture or template in this package is a case answer.

## Non-negotiable integrity rules

- Use only sources and records actually supplied or explicitly searched with authorization. For the fixed challenge snapshot, do not make live database/web/API searches. A planned, inaccessible, failed, not-run, or unknown source must be reported as such, never as searched with zero results.
- Do not invent or complete citation metadata, titles, abstracts, source records, search dates, reviewer identities, decisions, adjudications, counts, agreement statistics, or benchmark results. Keep unknown distinct from zero and not-searched distinct from searched-empty.
- Preserve every raw export and its original row locator; compute and record a SHA-256 hash. Work on a copy under `/app/work`. Never overwrite the source snapshot.
- Keep all original source occurrences in the record ledger. Deduplication is a documented linkage decision, not deletion. Do not merge on fuzzy title similarity, topical similarity, author overlap, or year alone. A matching identifier is a candidate, not permission for silent merge; inspect contradictory metadata and keep the candidate unresolved when needed.
- Keep a preprint, journal article, correction, translation, or other version as a separate bibliographic record unless the protocol explicitly defines a different unit and evidence supports the link. Record the version relation/group without erasing the source record. Do not confuse a version of a work with a duplicate database export of the same bibliographic record.
- Freeze a protocol before screening. Every decision cites its exact protocol version. A substantive change creates a new immutable version and an amendment entry; identify and re-screen every earlier record affected by that change. Never silently apply new criteria to old labels.
- Two reviewers must make separate blinded decisions. Do not expose reviewer 1's label/reason to reviewer 2 before both submit. Use distinct reviewer IDs and preserve actual pass/context provenance. Repeated self-prompting in one visible context is not independent review. If two genuinely isolated reviewer passes are unavailable, record the second review as pending; do not manufacture it. Label model outputs as model/AI proposals, not human reviews.
- A disagreement is not settled by majority, averaging, model preference, or a silent merge. Only an actual human adjudicator may resolve a conflict. If no human adjudicator has supplied a decision, keep it `pending_human_adjudication`; never fill an adjudicator name or decision on their behalf.
- At title/abstract stage, each include/exclude judgment has a protocol-defined reason code and a literal, short excerpt from the title or abstract that supports that reason. Quote exactly and identify the field. Do not fabricate a quotation or paraphrase it as if quoted. For an allowed metadata-based rule, cite the actual metadata field/value and mark `evidence_field=metadata:<raw field name>`. If the text is absent or insufficient, use `unclear`/pending and state why; do not infer a negative result from an empty abstract.
- The unit and meaning of every count must be explicit. Reconcile source occurrences, imported rows, duplicate rows, retained version-level records, screened records, decisions, and unresolved records. Do not force counts to balance by treating unknown as zero.

## Runtime contract and paths

At execution, read `/input/case.json`, `/input/task.md`, and every actual supplied source/material before forming results. Do not trust file labels as evidence of contents. Read the complete official `output_contract` and preserve every original required field and its expected type/meaning; preserve the actual `case_id`. Do not replace, rename, omit, or fabricate contract fields. If a contract field cannot be truthfully completed, use its permitted partial/unknown representation and document the limit; if its schema does not permit that, stop at an honest partial and explain the blocker rather than inventing a value.

Use `/app/work` for working copies, protocol versions, immutable source snapshots, logs, and intermediate files. Put actual final deliverables under `/app/output`, including `/app/output/result.json` with `case_id` and all original `output_contract` fields. After reading the complete contract, write an early partial `/app/output/result.json` only if it already satisfies every required field/type, the exact `case_id`, required artifacts, and an allowed partial status; otherwise keep the honest draft under `/app/work` and report the blocker through an allowed channel. Finalize only in the exact official structure. Do not claim a complete result while review, source access, or reconciliation is pending. Platform runtime/model/case metadata and traces are platform-owned: do not invent them.

## Workflow: reproducible screening procedure

### 1. Initialize and establish evidence boundaries

1. Read the case, task, supplied data, and available resource manifest. List actual files and their contents/format; distinguish source records from instructions and synthetic fixtures. If material is missing, corrupt, unreadable, or permission-restricted, log its exact path and status.
2. Copy original input files to a run-specific directory under `/app/work`; preserve originals, filenames, byte content, and SHA-256. Record the real capture time in UTC, or `unknown` if unavailable. Never infer a search date from a file timestamp unless explicitly labelled as a filesystem timestamp rather than search date.
3. Inspect the complete official `output_contract` and exact `case_id`. Save a minimal partial `/app/output/result.json` before extensive screening only if it already satisfies every required field/type, exact case ID, required artifacts, and an allowed partial status; otherwise retain the partial in `/app/work` and report the blocker through a permitted channel. Revise incrementally only in contract-valid form.
4. State the review stage and boundaries. The default endpoint is duplicate-resolved title/abstract screening. An ambiguous title/abstract can be marked `unclear`/retrieve-for-next-stage if the requested workflow includes it; do not conduct full-text appraisal, data extraction, analysis, synthesis, or manuscript writing in this workflow.

### 2. Freeze a reproducible protocol

Create a protocol snapshot from `templates/protocol.template.json` under `/app/work` and complete it from the actual research question, not from assumed topic conventions. The minimum snapshot records:

- stable `protocol_id`, semantic `version`, status (`draft`, `frozen`, `amended`), actual author/approver, UTC timestamps, and a concise change history;
- verbatim question and review objective, review unit (bibliographic record/version or study), population/concept/context/design/publication/language/date criteria as applicable, explicit include/exclude rules, and edge-case rules;
- operational definitions and enabled reason-code dictionary. Every enabled code has one criterion, an unambiguous definition, and when it applies. Exclude by the first decisive rule or a predeclared deterministic priority; do not use `irrelevant`/`not relevant` as a reason;
- planned source(s), platform, fields, exact query string, limits, and planned date, clearly marked planned rather than executed;
- two reviewer roles, blinding procedure, treatment of uncertainty, human-only adjudication, and the stage-count definitions;
- any exclusions outside scope, including no full-text quality appraisal, data extraction, analysis, synthesis, or manuscript writing.

`templates/reason_codes.json` contains only generic starter codes. Edit the code definitions to fit the actual frozen criteria and mark unused codes disabled. Do not imply that a generic code is valid for a case until mapped to an actual criterion. Save each approved version separately (for example `protocol-v1.0.0.json`) and never edit that snapshot in place. Each amendment records old/new version, date, author, rationale, exact rule changed, affected record IDs, and whether/how all affected records were re-screened. Decisions remain linked to the protocol version under which they were made.

### 3. Record actual searches and input coverage

Use `templates/query_runs.csv` to record each source/query run. Store exact source/database and interface, field scope, literal query as executed, all limits, start/end timestamps, actual result count or `unknown`, export path and SHA-256, and outcome (`searched`, `not_searched`, `unknown`, or `failed`). A successful query returning no rows is `searched` with count 0; it is not the same as a source that was not searched. Preserve query changes as separate runs. Do not claim a database, date range, language, or source was covered unless the actual execution record supports it. For the challenge's finite supplied snapshot, identify the supplied source/export and do not imply that the snapshot is a live or exhaustive search.

### 4. Import and resolve duplicates conservatively

1. Preserve each export and map each source row to a stable `record_id`; keep `source_id`, source record identifier, original row/page locator, export hash, and unmodified title/abstract/metadata. Empty or malformed fields stay empty and are flagged, not repaired with guesses.
2. Compare normalized exact identifiers (for example DOI/PMID) to generate candidates. An exact identifier match with compatible metadata is a candidate for human-confirmed same-record deduplication; conflicting titles, years, authors, or identifiers are a metadata conflict requiring review. A missing DOI is not a reason to discard a record. No fuzzy title-only automatic match is allowed.
3. Do not delete merged source rows. Record the candidate pair/group, rule code, identifier(s), actual evidence, reviewer/operator, and disposition (`candidate`, `confirmed_same_record`, `confirmed_distinct`, `same_work_different_version`, `uncertain`). Preserve a canonical record link and every source locator. A confirmed duplicate counts as one retained bibliographic record and a separately counted duplicate source row.
4. Keep distinct versions as separate bibliographic records. A `version_group_id` is assigned only when actual metadata/source evidence supports a relationship; store relation (for example preprint/published version/correction) and its evidence. Never collapse version records into a duplicate-export count. If the review unit is a study, define the study-level grouping separately while retaining each version row.
5. Use `scripts/ledger_tool.py dedup-check` only for conservative candidate suggestions. Its output never confirms a merge.

### 5. Conduct title/abstract screening independently

Create separate screening decision rows from `templates/screening_decisions.csv`. Use one active decision per `(record_id, reviewer_id, protocol_version)`; corrections are appended as a new decision that names the superseded decision. For each record that enters this stage:

- both independent reviewers work from the same frozen protocol and same title/abstract snapshot, without seeing the other's decisions;
- each decision is `include`, `exclude`, or `unclear`; record reviewer ID/type, isolated pass ID, protocol version, timestamp, one primary reason code and evidence field/excerpt. If multiple exclusions are permitted, define priority before screening and preserve the primary-code rule consistently;
- quote the exact title/abstract span (or actual allowed metadata value) supporting the reason. Record the source field and source record ID. The quote must match the stored source text; an audit can verify literal substring matches;
- if title/abstract evidence is insufficient, use `unclear` and state the missing information. Do not use a potentially out-of-scope full-text inference to convert it to an exclusion;
- an AI-generated first-pass suggestion is visibly `reviewer_type=ai_proposal` and cannot be represented as a human reviewer. Two AI reviews may be described only as independent AI passes if they were actually run in separate blinded contexts. Never create fake reviewer names or report agreement that was not calculated from actual saved decisions.

### 6. Adjudicate disagreement with a human only

Compare the two saved decisions only after both have been submitted. Agreement is a descriptive agreement at the record level, not proof of correctness. For disagreements, create an `adjudication_log.csv` row linking both decision IDs, protocol version, conflict type, evidence, actual human adjudicator ID, UTC decision time, and adjudicator's reasoned resolution. The adjudicator must be a human and should not be either of the two original reviewers. No automated tie-break is allowed. If a human has not adjudicated, create a pending status with no adjudicator identity or result, and report that record as unresolved. A decision that requires full text remains outside the default scope and is not resolved by guessing.

### 7. Reconcile counts, audit, and recover

Maintain `stage_counts.json` using counts of source occurrences/rows, not just unique papers. Use `null` for unavailable values and list the reason; use explicit `not_searched`/`unknown` source states. The identities checked by the audit tool are:

- `identified = imported + import_failures`;
- `imported = retained_after_dedup + confirmed_duplicate_rows + quarantined_rows`;
- `retained_after_dedup = ta_started + ta_not_started`;
- `ta_started = final_include + final_exclude + final_unclear + conflict_pending + review_incomplete`.

Definitions are in `templates/stage_counts.template.json`. A row counted as final requires two qualifying independent decisions and, for a conflict, a recorded human adjudication. Machine agreement alone does not make a final human-confirmed disposition. A partial ledger may leave a check unknown; report the unknown rather than coercing it to zero. Reconcile per-source counts and total counts, and explain any exclusion/quarantine category.

Keep an append-only audit-event ledger in `templates/audit_events.txt` (JSON Lines text; intentionally empty in the package). Each actual event should record UTC time if observed, actor/tool, event type, object IDs, protocol version, source/hash references, and previous-event hash. A hash chain can detect edits/order changes, not prove event truth. Corrections are new events; do not rewrite history. The bundled local helper does **not** validate completed screening bundles, evidence excerpts, adjudications, or the event hash chain; perform these checks using the documented procedure and an authorized reviewer until a separately tested audit command is available. Recover by rerunning deterministically from preserved raw exports, protocol snapshot, mapping/version log, and recorded software version; compare hashes/counts with the prior run and record differences.


### 8. Return the structured result and honest limits

Return `/app/output/result.json` with every original `output_contract` field, actual `case_id`, and only evidence-supported contents. Link each screened record to its source row, protocol version, decision/reason/evidence, dedup status, and review state. Include source/query coverage, counts/reconciliation, unresolved conflicts, missing/unknown information, and a concise change log in contract-compatible fields. Keep detailed editable artifacts (protocol snapshot, query log, source manifest, ledgers, adjudications, count reconciliation, audit log, and an audit report) under `/app/output` or its subdirectories. Ensure no fixture/test record is copied into actual output.

Status must distinguish at least `complete`, `partial`, `blocked`, and `not_started` according to actual progress. A finite snapshot screened to completion is not a global literature search. If any input/source was not searched, is unavailable, or lacks necessary metadata, name it and its exact status. If two independent reviews or human conflict adjudication are pending, say so and do not report final labels or agreement for those records. Save honest partials early and update them as work proceeds.

## Validation

Before completing a live run, verify that each actual input/source is accounted for; the protocol is frozen/versioned; every original occurrence remains represented; merges have explicit evidence; each screened decision uses the correct protocol version and exact source excerpt; reviewer independence is evidenced rather than assumed; disagreements remain pending until a real human adjudicates; and all stage counts reconcile or remain explicitly unknown. Confirm the audit log/template and counts match what was actually observed, not a default. Validate the final JSON, case ID, required artifacts, types and enums against the full actual output contract. The local helper checks only package templates, conservative dedup suggestions, and count identities; it does not validate completed screening evidence or the event chain.

## Package resources

- `templates/protocol.template.json`: blank protocol snapshot scaffold; complete and freeze it per run.
- `templates/reason_codes.json`: generic starter dictionary, not case criteria.
- `templates/record_ledger.csv`: blank source-record/version and dedup ledger.
- `templates/query_runs.csv`: blank planned/actual search run ledger.
- `templates/screening_decisions.csv`: blank decision ledger, one row per reviewer decision.
- `templates/adjudication_log.csv`: blank human-only conflict-resolution ledger.
- `templates/stage_counts.template.json`: blank, explicitly unknown count scaffold.
- `templates/audit_events.txt`: intentionally empty JSON Lines text event-ledger template (kept with `.txt` extension for text-only package compatibility). The local helper checks it remains empty and does not validate any populated hash chain.
- `scripts/ledger_tool.py`: standard-library-only package-template preflight, conservative exact-identifier / strict title-author-year candidate suggestions, and count-identity checks. Suggestions never merge; count unknowns remain unknown. The helper does not execute searches, authenticate reviewers, inspect screening evidence, validate adjudication, or validate the append-only event chain.
- `tests/test_ledger_tool.py`: synthetic fixtures only; not case answers or benchmark evidence.

Run the local checks from the package root with:

```text
PYTHONDONTWRITEBYTECODE=1 python -u -B -m unittest discover -s tests -v
PYTHONDONTWRITEBYTECODE=1 python -u -B scripts/ledger_tool.py preflight
```

No network access or third-party Python package is required by this package.
