---
name: source-bounded-literature-tracking
description: >-
  Use when an Agent must trace literature discoveries against a supplied, finite,
  source-attributed packet, preserve query and reference evidence, and compare
  organizer-local import snapshots. Requires case-grounded inputs and authorized
  source responses. It does not provide live database coverage, global novelty or
  latest-publication claims, full-text access, citation-count ranking, or unsupported
  publication/retraction/status assertions.
---

# Source-bounded literature tracking

## Purpose and evidence boundary

Build a replayable chain from the research question to the supplied source documents, actual source requests/responses, candidate records, reference edges, screening decisions, and any organizer-local incremental-import changes. This Skill is an operating procedure, not a database connector or a bundle of case answers. It contains no prepared papers, API responses, query results, reference graph, import history, or benchmark output.

The challenge scope describes **nine real, attributed scientific source documents**, actual Crossref / Europe PMC / publisher responses, a retained reference graph, and organizer-local incremental-import states. Treat those as expected *runtime evidence to inspect*, not as facts to recreate from memory. Count and read the actual material. If an item, response, or state is absent, unreadable, truncated, contradictory, or unauthorized, record that fact and its impact. Do not create a substitute to reach nine. A source document is not necessarily one search-result record, and a provider response may contain multiple records.

Never imply live database coverage, global novelty, “latest paper” status, complete citation/reference coverage, full-text inspection, citation counts, or publication/retraction/correction status unless the precise claim is supported by supplied or explicitly authorized runtime evidence. A record newly present in an organizer-local import is only newly observed in that local state; it is not thereby a new publication or globally new literature.

## Runtime contract — inspect first, preserve exactly

1. Read `/input/case.json` and `/input/task.md`, then recursively enumerate and inspect **every item under `/input`**. Do not trust filenames, labels, discipline tags, or a manifest in place of the actual contents. Record each item's path, type, readability, and role; mark parsing failures rather than silently skipping them. Read the original scientific/source documents and raw response artifacts themselves wherever readable.
2. Extract the exact `case_id` and the **complete actual `output_contract`** from the input, including every key, nested field, type, enum, nullability, extra-key rule, and requested artifact. Preserve and satisfy that contract; it overrides all templates in this Skill. Never invent a field, schema, status, evidence item, or default. If there is no usable contract, say so in the closest permitted runtime channel; do not present a local template as official schema.
3. Work only in `/app/work` for inventories, working ledgers, intermediate comparisons, and drafts. After contract inspection, save an honest early partial to `/app/output` only if it can already satisfy the contract (including allowed partial status and required fields). If it cannot, keep the partial draft under `/app/work` until it can be represented validly. Write the final actual result to `/app/output/result.json` when the contract permits that path/format, retaining `case_id` and all original `output_contract` fields. Do not make an invalid or guessed result merely to meet a filename convention.
4. Keep official output separate from the audit ledger. Add fields or artifacts only when the actual contract permits them; if it is closed, put permitted supporting files in the locations it names. Never replace the official structure with this Skill's worksheet.
5. Do not reuse another case's records, responses, states, or answer; do not make external requests unless the task explicitly authorizes them and an approved runtime route is available. Never expose credentials or tokens.

## Workflow

### 1. Establish the finite scope and material inventory

Translate the task's actual question into a concise scope: topic/concepts, population or system if specified, evidence/document types, date window and date semantics, language, inclusion/exclusion rules, intended use, and expressly unknown constraints. Do not add criteria merely because they are conventional.

Create an input manifest in `/app/work` covering every `/input` item. For each of the expected nine scientific documents, verify actual content and record the supplied attribution (file/source name, author/title/identifier if actually present, provider or publisher, source record ID, and locator). Keep these distinct from Crossref/Europe PMC/publisher response payloads, reference lists/graphs, query logs, and local import-state files. Report the observed counts and mismatches against the stated nine-document scope. Never infer a document's content or provenance from its name alone.

Keep source artifacts immutable. If a byte-level hash can actually be computed, record the algorithm and hash for the exact original bytes; otherwise cite the stable input path/locator and state that no hash was computed. Do not claim an HTTP status, retrieval timestamp, query, or pagination unless the supplied trace or authorized tool actually records it.

### 2. Reconstruct and, only if authorized, run query iterations

First replay what the packet proves was done; distinguish an observed request/response from a proposed query. For every branch (Crossref, Europe PMC, publisher, or another source only if expressly authorized) maintain a separate record of:

- source and authorization basis;
- the exact request/query as actually recorded, endpoint or interface if supplied, fields/filters/date semantics, sort, page/limit and pagination;
- actual execution time or snapshot/version only when present;
- exact response artifact/locator, actual response status, observed result count if available, and response hash only if computed from exact bytes;
- iteration ID, reason for the iteration, what changed from the previous query, observed additions/removals/overlap, and unresolved gaps.

Use this bounded iteration sequence, adapting it to the real task and source syntax:

1. **Q0 — scope transcription:** preserve the task's search wording and constraints. Record unresolved concepts rather than silently resolving them.
2. **Q1 — concept blocks:** derive core terms and only task-supported synonyms, spelling variants, controlled terms, or identifiers. Record which concepts are combined and why. Use source-specific fields/syntax actually supported by the supplied query log or approved connector; do not invent a successful provider query.
3. **Q2 — targeted refinement:** inspect actual Q1 hits and misses. Add a term, field, or filter only when a documented miss/false-positive pattern or task constraint justifies it. Preserve both old and new exact queries and the reason. Do not change the date window or other hard limits without authorization.
4. **Q3 — reference-led iteration:** follow backward references actually present in the retained source documents/graph. For forward-citation discovery, proceed only if an actual authorized response or approved runtime route supplies it. Record every edge and lookup outcome; unresolved targets stay unresolved. Do not use citation counts as a ranking or quality proxy.
5. **Q4 — stop/coverage check:** stop at the stated source/page/budget boundary. Summarize only the finite sources, snapshots, queries and references inspected; explicitly list branches not run, failed, inaccessible, or outside scope.

If only archived request/response files are supplied, reconstruct their actual history and label any new query as `planned` or `not attempted` according to the contract's real vocabulary. Do not call an archived snapshot a live query. If an explicit authorization and working source tool permit new requests, retain each exact request and response before using it; a tool failure is not an empty result. No remote call is needed to follow this Skill.

### 3. Preserve records, provenance, and conflicts

Maintain the original record from every source independently, with its source record ID and raw artifact locator. Map to canonical fields only as a view over the original: title, author representation, identifiers and identifier types, document type, venue, abstract/text availability, and each supplied date with its meaning (publication, online, issue, indexed/imported, snapshot). Distinguish absent, explicit null, empty, unknown, unreadable, and not supplied. Retain original values and field-level source provenance.

Normalize DOI only for exact comparison: retain the raw string and document the normalization (e.g., case-fold and remove an explicit DOI URL or `doi:` wrapper). Do not trim meaningful identifier characters or silently convert other IDs to DOI. Exact normalized DOI equality is a strong link candidate, but keep all original source records and response provenance. Link versions only when an explicit identifier or supplied source relation supports the relationship. A title/author/year resemblance is a `manual_review` lead, never an automatic merge. Keep competing field values, selection reason, unresolved identity, preprint/journal/version, correction, or retraction relations visible; do not silently pick a winner.

Screen candidate relevance separately from incremental state. Use only the task's criteria and evidence actually present. Quote or locate the smallest decisive source span (file + page/section/record ID/field as available). Title or metadata may support only what they explicitly state; do not infer methods, results, population, quality, or conclusions from them. Keep unresolved distinct from excluded. Rank only by explicit task criteria; if the evidence cannot distinguish candidates, use a tie or stable declared order, not invented scores.

### 4. Retain and audit the reference graph

Preserve the supplied graph or reference lists unchanged as evidence. Create a traceable edge view with direction **citing record → cited target**, the source document/record and exact locator for the edge, raw cited identifier/text as supplied, any normalized identifier, and target resolution (`exact`, `manual_review`, or `unmatched` only when that meaning is supported by the data). Keep unmatched and ambiguous nodes; do not drop them or force a match. Link only targets supported by exact IDs or an explicit source relation. Store forward-citation edges only if the actual supplied/authorized source response contains them.

Describe this as the retained/observed graph for this packet and its stated provenance. Do not claim that it is a complete graph, that no unobserved citations exist, or that an edge proves a paper's quality or influence. Do not derive citation counts or use graph degree to rank scientific merit.

### 5. Compare organizer-local incremental-import state

Use only the organizer's actual local state files, IDs, timestamps, and transition logs. Record the state owner/scope (organizer-local), subscription/config version if supplied, prior/current snapshot or import-state IDs, comparison window and timezone if supplied, source/importer version, and the exact before/after evidence. Preserve the original state representations; any normalized comparison is an additional derived view, not an edit to source state.

Classify changes only to the level evidenced by the two states:

- present in current local state but absent from the supplied prior state → newly present in this local snapshot (not globally new);
- different fields/hash/state with both snapshots available → changed in the local record/state; call it a bibliographic version, correction, retraction, or publication change only if an actual source says so;
- same supplied identity and same compared values → unchanged in the compared local state;
- absent from current state → absent from this snapshot, not proof of deletion, withdrawal, or retraction;
- no prior state or incompatible scope/version → baseline/indeterminate comparison, not an incremental finding.

Separate publication dates from indexing/import timestamps. A late import of an old paper is an import event, not a newly published paper. Never export an organizer-local watermark or state as a global database watermark, coverage guarantee, or novelty claim. Reruns should be reproducible against the same input snapshot and should not create a second notification; report a notification as sent only when a delivery log proves it. Otherwise describe it as a proposed/preview notification, if the contract allows that field.

### 6. Quality and coverage review

Before delivery, perform and record checks that the evidence actually permits:

- reconcile every supplied item and every one of the expected nine source documents; account for unreadable, duplicate-looking, conflicting, or missing items rather than silently dropping them;
- trace each returned candidate and mapped value to a source record, response, or exact input locator; verify quotes/locators against the actual material;
- reconcile each claimed request to its actual response, with exact query, source, page/limit, and result count only when observed; distinguish failed, empty, not authorized, and not attempted branches;
- compare reference edges against the retained input graph/list; preserve unmatched and manual-review links;
- compare local import states only across compatible actual snapshots and keep publication versus import dates distinct;
- confirm screening rationale uses explicit case criteria, duplicates/versions remain traceable, and no citation-count/rank or unsupported status is introduced;
- validate final keys, types, enums, extra-key restrictions, artifact names, and `case_id` against the full official output contract;
- list finite coverage and each material gap, including no source run, no prior state, missing raw response, inaccessible document, or unverified relationship.

Do not claim precision, recall, improved quality/efficiency, complete source coverage, or baseline gains without an actual reference standard and comparable platform evidence. The platform's evaluation—not a self-authored estimate—is the source of official scores.

### 7. Deliver progressively and close the audit trail

Save the inventory and working trace in `/app/work`. After learning the full output contract, save a contract-valid partial early if the contract supports it; otherwise preserve an interim draft in `/app/work` and do not publish a malformed result. Incorporate later evidence incrementally, retaining a concise change log (what changed, why, and which input/response supports it). Finalize `/app/output/result.json` in the original official schema when the contract allows. Include source locators, status, uncertainty and limitations only in permitted fields/artifacts; do not add undocumented defaults or claim a source action was performed when it was only planned.

## Validation

- Every `/input` item was inventoried and inspected or explicitly marked unreadable; original question, `case_id`, and complete `output_contract` govern the output.
- The nine-document expectation is reconciled to actual documents, not met with fabricated entries.
- Every query iteration, source outcome, response, candidate, mapped field, reference edge, and local-state delta has an actual locator or is explicitly marked unknown/not attempted using permitted vocabulary.
- Original records and conflicts remain recoverable; heuristic identity matches are not silently merged.
- Organizer-local changes are not described as global novelty, publication updates, or a live database watermark without direct evidence.
- Reference graph scope is finite and attributed; there are no citation-count, full-text, global coverage/latestness, or unsupported publication/status claims.
- Early partial and final outputs conform to the actual contract; templates never override it.
- No official fixed-case answer, invented record, benchmark score, or external-network result is included in the Skill package.

## Failure modes and safe degradation

| Situation | Handling |
|---|---|
| Contract absent, truncated, or ambiguous | Do not invent a schema or enum. Preserve the blocker in an allowed channel and keep working notes under `/app/work`; write a result file only when a valid contract-compatible representation is possible. |
| Advertised nine documents do not match readable inputs | Report advertised versus actually inspected; continue only on real material and mark affected conclusions partial/blocked as allowed. |
| Provider response missing but query is described | Preserve the query as planned/claimed in the supplied log, not as an observed execution or result. |
| Timeout, rate limit, access denial, malformed response | Record the actual branch outcome and evidence; do not convert a failure to an empty result. Continue only other authorized work. |
| Publisher/source page inaccessible or full text absent | Use metadata only for what it supports; do not infer full-text facts or bypass access controls. |
| DOI conflict or title-only overlap | Keep both records, expose alternatives, and route to manual review. |
| No prior organizer-local state | Treat supplied records as a baseline; no delta or novelty classification. |
| Date/timezone or state version mismatch | Do not compare incompatible windows as continuous. Record the mismatch and ask for the missing boundary/version if needed. |
| Partial run/time budget | Preserve contract validity and real evidence first; save an honest partial when allowed, list unchecked sources/records, and do not mark them passed. |

## Package resources

`references/trace-ledger-template.md` is a non-official worksheet for `/app/work`; it is not an output schema and contains no real case data. `tests/test_trace_structure.py` uses only synthetic identifiers to check a few structural and locality invariants. Neither resource contacts a network or supplies official case results.
