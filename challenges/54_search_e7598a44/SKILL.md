---
name: research-question-search-audit
description: >-
  Plan and audit a bounded, evidence-traceable literature search from a research
  question and supplied source/query artifacts. Decompose the question, map
  task-grounded synonyms and multilingual variants, preserve actual iterations,
  map evidence to subquestions, and compare organizer-local import states. Does
  not perform external searches or claim global coverage, novelty, latestness,
  full-text review, citation completeness, or human adjudication.
---

# Research-question search audit

## Purpose and boundaries

Use this Skill to turn a research question and its supplied search materials into a replayable, finite search-and-evidence record. The task is not complete merely because a list of papers exists: show which subquestion each record can support, which query/source produced or supplied it, what is still missing, and why the work stopped or needs escalation.

The organizer scope anticipates **nine real, attributed papers** plus actual query inputs, Crossref / Europe PMC / publisher responses, reference evidence, and organizer-local import states. Treat these as expected input categories—not as records to reconstruct. Inventory what is actually present and inspect its content. The current case materials are authoritative; never reuse identities, queries, counts, response details, or prior placeholders from another case, run, label, or memory. Nine papers does not mean nine result rows, nine responses, or one paper per source. Report actual counts and reconcile any mismatch.

This Skill analyzes supplied evidence only. Do not make external network requests, claim a query ran unless its actual request/response evidence is present, fabricate papers, queries, search hits, citations, dates, full text, source status, human review, or benchmark results. A query proposal is not an observed query. A provider response is not full-text evidence. An organizer-local import delta is not a global publication or novelty event.

Do not claim global completeness/recall, novelty, latestness, complete citation coverage, full-text review, quality appraisal, or publication/correction/retraction status unless specifically supported by the supplied material. No-result in an inspected finite snapshot means only no result was observed in that snapshot/query; it does not mean no relevant literature exists.

## Runtime contract — inspect before writing results

1. Read `/input/case.json` and `/input/task.md`, then recursively enumerate and inspect **every item under `/input`**, including nested folders and raw/archived source responses. Record each path, actual type/content, readability/parse status, attribution/role, and relevant locator. Do not rely on a manifest or filename instead of reading the item. Preserve source files unchanged; do not infer their content from labels.
2. Extract the exact `case_id` and the **complete official `output_contract`** from the actual input: all fields, nested structures, types, enums, nullability, extra-key rules, artifact requirements, and partial-status vocabulary. Preserve `case_id` exactly. The real contract overrides this Skill and all worksheets. Do not invent or omit required fields, alter the official structure, or treat the ledger as an output schema.
3. Work under `/app/work` for inventory, decomposition, query/evidence ledgers, comparisons, and drafts. After reading the full contract, save an honest partial early to `/app/output` only if it can already satisfy the contract, including required fields/artifacts and an allowed partial status. If not, keep the partial in `/app/work` until it can be represented validly. Produce final `/app/output/result.json` only when that path and JSON are compatible with the official contract; retain every required field and exact `case_id`.
4. Keep the official result separate from audit notes. Include additional fields/artifacts only when the contract permits them. Do not guess absent defaults or enums. If a schema blocker prevents valid output, use the closest permitted channel to state it and do not emit malformed JSON as a pretend result.
5. Use only supplied artifacts and explicitly authorized, available runtime evidence. This Skill does not authorize network access. Do not expose credentials. Never transplant another case's evidence or answers.

## Workflow

### 1. Inventory the actual packet and its finite boundary

Create an input manifest in `/app/work` for every item. Distinguish at least: task/case contract, scientific papers or excerpts, query strings/requests, source responses, publisher materials, reference lists/edges, local-state snapshots/logs, and other instructions. For every paper, record its actual attribution and identifiers only as supplied, source/response locator, actual readable portions, and parse limitations. A paper's filename is not proof of identity or content. Count the observed distinct paper documents separately from candidate records and provider response records; reconcile the expected nine against actual items, duplicates, unreadable files, and attribution conflicts.

Keep source request/query artifacts, responses, source papers, references, and import-state evidence as different evidence classes. Record a stable input path/locator. Compute a hash only if actually calculated over the exact original bytes and name the algorithm; never invent request timestamps, HTTP status, response counts, pagination, or query history.

### 2. Decompose the question and plan dependent retrieval

Transcribe the research question and its hard constraints before expanding it. In `/app/work`, form a concise decomposition that includes only dimensions the task supports:

- central phenomenon/concept and target system/population/material, if specified;
- mechanism, exposure/intervention, comparator, outcome, or relationship, if specified;
- method/design/evidence type and intended evidence use;
- date range and date meaning, language, and document types, if specified;
- explicit inclusions/exclusions, source boundaries, and unresolved ambiguities.

Break the question into answerable subquestions. Each must state the evidence needed, inclusion/exclusion cues grounded in the task, and an observable coverage gap. Do not create subquestions merely to fit a canned framework. Separate hard scope limits from ranking/read-priority preferences. If an important criterion or ambiguous concept is not specified, label it unresolved and request clarification instead of deciding silently.

Build a dependency-aware retrieval plan:

1. **Q0 / scope capture:** retain the exact task wording and constraints; log unresolved concepts.
2. **Q1 / terminology and anchors:** derive term groups from the task and actual packet. Identify core terms, synonyms, abbreviations, spelling/hyphenation variants, expanded abbreviations, controlled or broader/narrower terms, and multilingual equivalents only when grounded in the task/material or explicitly marked as a proposed variant. Keep each term's origin and language. Distinguish observed terms from suggested expansions; do not present unverified translations as standard vocabulary.
3. **Q2 / subquestion queries:** map each actual query branch to one or more subquestions and its evidence need. Record ordering/dependency: a terminology discovery or supplied record may inform a later query; independent branches may be parallel only when their prerequisites are met. Preserve source-specific syntax exactly as supplied. If no query was actually executed, mark it `planned`/`not attempted` only with terms permitted by the official contract.
4. **Q3 / evidenced revision:** revise only after inspecting an actual previous result or documenting a task-supported reason. Record the previous and new exact strings/parameters, the specific observed miss, false-positive, ambiguity, term, or constraint that prompted the change, and the expected coverage effect. Keep old query versions; never rewrite history. Do not widen a date or other hard limit without authorization.
5. **Q4 / finite stop check:** compare subquestion evidence and open gaps with actual queries, responses, references, and the task's source/budget boundary. State which branches were inspected, attempted, failed, inaccessible, or not attempted.

For every query iteration, preserve: stable iteration ID; status; source/authorization basis; exact query/request and endpoint/interface only if supplied; fields, filters, sort, dates/date semantics, language, page/limit/pagination only if supplied; subquestion mapping; prior iteration; reason and exact change; actual request and response locators; outcome/result count only if present; observed overlap/additions/removals; remaining gaps. A described query without response evidence is not a successful run. A timeout/access error/malformed response is not an empty result.

### 3. Preserve source records and map evidence

Keep every supplied source record independently, including provider-specific duplicates and conflicting metadata. For each record, preserve its raw identifier/title/author string/date/venue/type/abstract or text fields as supplied, original record ID, source, response artifact locator, and field-level provenance. Distinguish missing, explicit null, empty, unknown, unreadable, and not supplied. Normalize an identifier only for comparison; retain the original string and state the exact normalization. Exact identifier equality may support a link. Similar title/author/year is only a manual-review lead. Do not silently merge preprint/journal versions or choose a winner between conflicting provider values.

Map each candidate paper/record to the question's subquestions and criteria, using the smallest decisive evidence span available and an exact locator (input path plus record ID/field, page/section/paragraph if actually present). Keep separately:

- relevance/evidence relationship to each subquestion;
- screening disposition and criterion-by-criterion reason;
- source-record provenance and whether the item came from a query response or was supplied independently;
- evidence type (metadata, supplied abstract/excerpt, supplied full text, reference string, or other actual content);
- missing/conflicting values, ambiguity, and human-review need.

Use labels required by the official contract. If it provides none, keep an internal distinction among directly relevant, indirectly useful, not relevant, and unresolved, then map only if a permitted mapping exists. Unresolved is not excluded; missing text is not negative evidence. A title or metadata supports only what it states. Never infer methods, findings, population, impact, or conclusion from a title, journal, or citation/reference presence. Rank only by task-specified criteria. If no evidence-based preference exists, tie or use a declared stable input order; do not invent scores/weights or use citation counts as merit.

### 4. Trace reference evidence without overstating it

Retain supplied reference lists/graphs unchanged and create a trace view only where helpful. For each actual edge, record direction `citing item → cited target`, source record/document, exact locator, raw reference/identifier, any justified normalization, target match evidence, and a resolution state allowed by the real contract. Preserve unmatched and ambiguous references. Resolve only on exact identifiers or explicit source relations; title similarity remains manual review. Forward-citation claims require an actual supplied/authorized response. Describe the result only as the finite references observed in these inputs—not a complete citation graph. Do not calculate citation counts or infer influence, quality, or completeness.

### 5. Compare organizer-local import states

Use only the actual organizer-local snapshots, state records, identifiers, timestamps, and transition evidence. Record their stated owner/scope, versions/configuration, prior and current state IDs, compared interval/time zone and boundary semantics if supplied, and fields actually compared. Preserve source values; present any normalized comparison as a separate derived view.

Classify no further than the evidence supports:

- present in current local snapshot and absent in supplied comparable prior snapshot → **newly present locally**, not newly published or globally new;
- changed values with both comparable states → **changed in compared local state**, not a correction/publication revision without a direct source statement;
- same identity and compared values → **unchanged in compared local state**;
- absent from current snapshot → absent from that snapshot, not deleted/withdrawn/retracted;
- no prior state, incompatible version/scope, or unknown date boundaries → baseline/indeterminate, not an incremental finding.

Keep publication dates separate from indexing/import timestamps. A paper imported late is not thereby a new paper. A proposed notification is not sent; say sent only if an actual delivery log proves it and the contract permits the claim. Never convert a local watermark into a global coverage, novelty, or latestness claim.

### 6. Quality, stopping, and escalation

Before output, use a written quality pass in `/app/work`:

- reconcile every `/input` item and each expected nine-paper source against the actual inventory; account for missing, unreadable, duplicate-looking, and attribution-conflict items;
- confirm every actual query has its true status and response locator, and separate observed, planned, failed, and not-attempted work;
- check every proposed query variant has a traceable origin and appropriate language; distinguish task/source-grounded variants from speculative ones;
- check dependencies and branch order; every query maps to a subquestion/evidence need, and every uncovered subquestion is visible;
- map every reported paper/record and key field to its source and locator; preserve competing metadata and identifiers;
- confirm screening uses explicit criteria and evidence; exclusions have a supported reason; unresolved items remain unresolved;
- compare only compatible organizer-local states and keep publication/import dates distinct;
- verify reference claims against supplied edges and preserve unmatched targets;
- validate the final JSON keys, value types, enums, nullability, extra-key rules, required artifact paths, status, and `case_id` against the full official contract;
- list finite coverage, source branches not run or unavailable, and remaining uncertainty.

**Stop** when the task's stated finite input/source/page/budget boundary has been exhausted and all subquestions are either linked to actual evidence or explicitly recorded as unresolved gaps; when no authorized/evidenced branch remains; or when further iterations would repeat an unchanged query without new evidence. A local saturation statement may describe only the inspected snapshot and exact query set. Never translate saturation into global search completeness.

**Escalate** when the requested answer needs absent full text, a human/domain eligibility judgment, unresolved identity or conflicting source metadata, incompatible local-state versions/time windows, inaccessible material, ambiguous terminology with no grounded expansion, or a query/response that is absent or failed. Preserve the blocker, evidence, and specific decision/action needed; continue independent authorized checks where possible. Do not resolve scientific or identity ambiguity by guessing.

### 7. Progressive delivery and change record

Save the packet inventory, decomposition, query plan/history, evidence mapping, state comparison, and quality checklist under `/app/work`. Keep a concise revision log: what changed from the previous partial, why, which actual input/response supports it, which official fields/artifacts changed, and what remains unresolved. After the full official contract is known, save a contract-valid honest partial early if allowed. Finalize `/app/output/result.json` in the exact official structure only when compatible. Do not leave placeholders in a submitted result and do not report a branch as complete unless the trace supports it.

## Validation

- All actual `/input` items were recursively inventoried and read or marked unreadable; current case content—not prior placeholders—controls.
- The complete original `output_contract` and exact `case_id` govern both partial and final result.
- The expected nine papers were reconciled against actual attributed documents; no missing item was synthesized.
- Question decomposition, term variants, dependencies, query iterations, evidence mappings, and stop/escalation reasons are traceable to actual inputs or explicitly marked proposed/unknown.
- Every query distinguishes actual execution/response from planning, failure, and non-attempt; no response details are invented.
- Every candidate and mapped claim has an evidence locator; metadata conflicts, ambiguous identity, references, and local-state deltas remain recoverable.
- Organizer-local changes are not described as global novelty/latestness or publication events without direct evidence.
- No global recall/completeness, full-text, citation completeness/count, human review, quality result, or platform score is claimed without actual evidence.
- The official output validates; worksheets remain work aids only.

## Failure modes and safe degradation

| Condition | Handling |
|---|---|
| Missing, unreadable, or malformed input item | Record actual path/type and parse/read failure; continue with readable items; mark affected evidence unavailable. |
| Observed paper count differs from nine | Report advertised and actual counts, identities that can be attributed, and consequence; never fill the gap. |
| Query mentioned but no request/response artifact | Preserve it as a reported/planned query only if the input supports that label; do not assert it ran or infer zero hits. |
| Query has error/access denial/truncation | Record the actual outcome; do not call it an empty result; continue only independent supplied evidence. |
| Term ambiguity or unsupported translation | Preserve alternatives and their origins; do not execute/claim a speculative variant; request clarification where material. |
| Conflicting metadata or identifier similarity only | Preserve both source records/values; flag identity/field conflict for review, do not silently merge. |
| No prior or incompatible organizer-local state | Report baseline/indeterminate; no incremental claim. |
| Full text or human adjudication required but absent | Limit claims to supplied metadata/excerpts and record the escalation; do not pretend full-text or human review. |
| Contract missing/ambiguous or partial status not permitted | Do not guess fields/enums or write malformed result; preserve a work-area draft and state blocker through a permitted channel. |
| Time/budget limit | Prioritize valid contract, full item accounting, real query status, evidence locators, and material gaps; mark unchecked branches partial. |

## Package resources

`references/search-audit-ledger.md` is a blank, non-official work worksheet for `/app/work`; it is not a result schema and contains no case answers. `tests/test_skill_structure.py` is a local structural test over package text only. It uses no real papers, response payloads, or network and does not test search quality or case results.
