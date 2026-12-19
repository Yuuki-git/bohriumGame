---
name: citation-reference-tracing
description: >-
  Build a bounded, source-provenance-preserving citation trace from case-provided
  seed works and actually available reference/citation evidence. Separate backward
  references, forward citing works, and non-citation related-work signals; link
  identities and versions conservatively; explain paths, coverage gaps, conflicts,
  and stopping limits. Do not assume network/API access or claim exhaustive coverage.
---

# Citation and reference tracing

## Purpose and non-negotiable limits

Use this Skill when a task starts from seed works and asks for reference/citing works, version links, or explainable related-work leads. Produce a finite evidence map of the seed, observed relations, source locators, identity decisions, paths, and remaining gaps.

This is not general literature search, full-text review, citation-context interpretation, or permission to retrieve material. A reference's presence does not explain why it was cited. Keep citation edges separate from related-work signals. Never infer influence, quality, importance, or relevance from citation counts, graph degree, centrality, or venue prestige; never call an incomplete graph exhaustive. Do not claim full-text inspection when only metadata, an abstract, a reference string, or a provider response was available.

Use only the current case's actual inputs and full output contract; never reuse prior-case records or conclusions. The source-bound packet may anticipate nine attributed scientific documents, Crossref / Europe PMC / publisher responses, a retained graph, query/reference/iteration/quality workflows, and organizer-local import states. These are categories to inspect, not guaranteed contents, result counts, or permission to reconstruct missing evidence.

## Runtime contract: inspect before producing any result

1. Read `/input/case.json` and `/input/task.md`; recursively enumerate and inspect every item under `/input`, including nested and raw response artifacts. Do not trust names/manifests. Preserve sources unchanged; record path, type, readability, role, and locator in `/app/work`.
2. Copy the exact `case_id` and inspect the complete official `output_contract`—fields, nesting, types, enums, nullability, extra-key rules, artifact paths, and partial-status vocabulary. It overrides this Skill and examples; never invent a schema or alter the case ID.
3. Keep inventories, edges, identity decisions, paths, conflicts, and drafts in `/app/work`. After reading the full contract, save an honest partial to `/app/output/result.json` early only if it meets every contract requirement, including required artifacts and an allowed partial status. Otherwise keep the draft in `/app/work`; do not emit malformed JSON.
4. Write the final `/app/output/result.json` only in the exact official structure, preserving all required fields and `case_id`; add fields/artifacts only if allowed. The worksheet is not an output schema.
5. Use supplied evidence and explicitly authorized runtime tools only. Source names do not prove API/network access. Do not browse/call remotely unless a tool is actually available and the case/task authorizes that exact retrieval. Otherwise record not attempted/unavailable using permitted status. Do not bypass controls or invent requests, responses, times, statuses, counts, or coverage. Any authorized response supports only its actual source/query/page, not global coverage.

## Workflow

### 1. Inventory evidence and establish the seed

Inventory every actual `/input` item, classifying case/contract, scientific documents, metadata, abstracts, full-text files, queries/requests, responses, publisher material, references/graphs, identity/version relations, and organizer-local state. Count documents, records, responses, edges, and candidates separately; reconcile any expected nine documents against actual readable/attributed items and duplicates or gaps. Never synthesize missing papers or assume nine results.

For each seed, preserve its exact task/source locator and raw identifiers, title, authors, dates, version, and source. Select it only from the case/task or an explicit source relation. If labels or records conflict, retain alternatives and mark identity unresolved. Keep source-record, manifestation/version, and work-cluster IDs distinct; local IDs are bookkeeping only.

Label evidence as **metadata**, **abstract**, **full text**, **reference**, or **other**. A metadata record is not an abstract, and an abstract is not full text. State the scope supporting each claim; do not infer methods, findings, citation context, or full-text coverage from a reference or metadata alone.

### 2. Resolve records and versions conservatively

Retain every source record, raw value, namespace/native ID, response/document locator, and field provenance. Normalize IDs only in a separate comparison field, document the rule, and preserve raw strings.

Link records only on exact equality of the same normalized persistent ID (for that manifestation), a source-native ID in its namespace, or an explicit task/source version relation with a locator. Different version-specific DOIs do not imply one record. Similar titles, authors, years, topics, shared references, or citation edges are review clues—not merge authority. Keep versions separately addressable; never silently collapse preprints, conference/journal editions, corrections, supplements, translations, or expansions.

Preserve provider values and field-level conflicts (including title, author order, dates, venue, and status) with each source locator; do not choose a global winner. Distinguish absent, null, empty, unknown, unreadable, and not supplied. Missing fields are not contradictions, and one provider's non-return does not disprove another's record.

### 3. Build a directed, source-attributed edge ledger

Use one canonical citation-edge orientation throughout:

> **citing item → cited target**

For each observed edge retain at least: local edge ID; raw citing and cited endpoint IDs; any justified record/work linkage; relation wording or field as supplied; source/provider and source version if stated; request/response/document locator; exact record ID/field/page/line locator when available; retrieval time only if observed; whether direction is explicit, derived from documented source semantics, or unknown; whether it is a supplied, retrieved, unresolved, or disputed assertion; and all endpoint/metadata ambiguity.

Determine endpoint roles from actual source semantics, not from guesswork:

- A reference list belonging to work A that names B supports the direction `A → B` when the list's owner and entry are clear.
- A semantically explicit “cited by” response for target B may identify each returned work A as a citing item, supporting `A → B`; preserve the actual response that establishes those roles.
- If a source returns a list but does not identify which endpoint cites which, record the relation as direction-unknown. Do not orient it from word order, API familiarity, or a label alone.

Keep original source edge records intact. Different sources may disagree on endpoints or direction; retain each assertion and mark a source-specific conflict. A source that omits an edge is only silent within that inspected source/snapshot, unless it explicitly provides a comparable complete list. Do not convert omission, failed access, or truncation into “no citation.” Presence of a bibliography entry supports the presence of a cited reference, not the author's reason, endorsement, dependence, influence, or assessment.

### 4. Trace backward and forward without reversing the edge ledger

Keep **edge direction** separate from **traversal direction**:

- **Backward/reference traversal from seed S** follows outgoing citation edges `S → R`, then (if budget allows) `R → R2`. The edge arrows remain citing-to-cited.
- **Forward/citing traversal from seed S** follows incoming edges `C → S` to the citing work C, then incoming edges to C. When the path is written from S toward C, mark that a stored edge was traversed against its arrow; never rewrite the stored edge as `S → C`.
- **Related-work discovery** uses separate signal records, not citation edges. It may produce leads without a direct edge or a citation path.

Only traverse edges whose direction is adequately supported and whose endpoints are linked at the required identity level. Keep unresolved edges in the ledger, but do not use them as confirmed hops. For every candidate, identify whether it is a direct backward neighbor, direct forward citer, indirectly reachable through an observed path, related-work lead only, or unresolved. Do not imply that the seed directly cites or is cited by a remote path endpoint.

### 5. Keep related-work signals separate

A related-work signal is a lead, not a citation edge. Possible signal types include co-citation (two works are cited by the same citing work), bibliographic coupling (two works share cited references), author/institution overlap, shared dataset/task/method as explicitly evidenced, or topic/semantic similarity. For each signal retain its type, both record endpoints, exact supporting record(s)/fields/locators, source and any derivation rule, whether directly observed or computed from supplied data, and uncertainty.

Never turn co-citation into a direct citation between the paired works; never turn bibliographic coupling into an edge between the citing works. A shared author, institution, dataset label, or topic does not establish methodological equivalence or relevance. If a signal is computed, state the exact finite input set and rule so it can be reproduced. Signal frequency may organize a review queue but is not an importance, quality, influence, or relevance score. Label these candidates “related-work signal” rather than “cited by” or “reference.”

### 6. Bound expansion and explain paths

First inspect all supplied input evidence; do not silently skip source artifacts because a candidate budget is small. Bound **graph expansion** separately from input inspection:

1. Follow any explicit case limits and authorized source/page/tool budgets.
2. If the task supplies no expansion limit, set and record before traversal a modest default: at most two citation-edge hops in each direction from each seed and at most 50 newly considered nodes per seed per direction. This is a workload bound, not a recall guarantee. It never authorizes a live request.
3. Prioritize seed-adjacent, direction-resolved edges first, then shorter observed paths, then stable input order. Do not prioritize by citation counts, journal prestige, graph degree, inferred impact, or an unrecorded relevance score. If a task-specific relevance criterion is available, apply it consistently and record its evidence.
4. Record nodes/edges considered, included, unresolved, deferred by the cap, and the remaining frontier. Stop at the first applicable explicit budget/depth/cap, when the supplied finite graph has no new eligible edge, or when additional steps only repeat already-inspected evidence. Record the exact stop condition and source boundary.

For an indirect citation path, provide an ordered node sequence from seed to candidate, each edge ID, each edge's stored citing-to-cited direction, each traversal orientation relative to that arrow, evidence locator, and any version-link hop. Use a reproducible shortest-path rule only over resolved, observed edges (for example breadth-first search, then stable input order for ties). Keep version links and citation edges as different relation types. If no supported citation path exists, state “no path observed in inspected evidence,” not that no path exists. Related-work signals are never a citation path. An incomplete graph is not exhaustive, even when all supplied rows were read.

### 7. Handle source conflicts, coverage, and local states

Preserve each Crossref, Europe PMC, publisher, or other source assertion separately. Build a field-level conflict list for identifiers, title, author list/order, publication/version dates, venue, relation direction, endpoint match, and status when these fields occur. Quote or point to exact source values and locators; explain whether the conflict affects seed identity, edge direction, path validity, or candidate deduplication. Do not resolve conflicts with a global preferred-source rule.

Keep publication dates separate from retrieval, indexing, and import timestamps. Organizer-local incremental state supports only a statement about that local snapshot and its stated owner/version/time scope. “Newly present locally” is not newly published, globally new, recently indexed everywhere, or proof of novelty. An item absent from one snapshot is not deleted, withdrawn, or retracted. Compare states only when scope, version, and interval are compatible; otherwise mark baseline/indeterminate.

For each expected source/branch, report actual status as permitted by the official contract: inspected response, no response artifact, not attempted, failed, inaccessible, partial/truncated, no result in this response, ambiguous, or not applicable. Use only statuses supported by evidence and map to the contract's actual vocabulary. A failed request is not a zero-result response. A zero-result response is limited to the exact request/source/snapshot. Missing edges, unavailable full text, and unresolved identity must remain visible gaps. Do not claim complete forward citation coverage for a recent work or any provider's coverage without evidence specific to the inspected snapshot.

### 8. Select candidates and report explainable evidence

Use the task's actual intended use and criteria to organize candidates. For each returned candidate include the best-supported identity/versions, what route surfaced it, its direct/indirect/related-signal classification, actual evidence scope (metadata/abstract/full text/reference/other), exact provenance locator(s), why it meets or may meet the task criteria, conflicts/uncertainty, and any missing coverage. If relevance cannot be judged from available content, leave it unresolved rather than treating missing text as negative evidence. Citation presence, citation count, graph centrality, and popularity are never proxies for relevance, quality, or influence.

Do not force a numeric score if no task-provided rubric exists. If ranking is requested and evidence supports it, use task-grounded criteria, name the evidence for each criterion, define tie handling, and preserve unassessed dimensions as unknown. Keep candidate order stable when there is no supported preference.

### 9. Contract-valid output and quality check

Map only supported fields to the official `output_contract`. The contract may require structured results, evidence/source locations, status, uncertainty, artifacts, and change records; do not assume names or add an incompatible schema. If permitted, include a concise finite-coverage statement, input/source inventory counts (with denominators and evidence scope), edge/path provenance, identity/version decisions, related-work signals, conflicts, unattempted branches, and precise reason for stopping. Keep the blank ledger as a work aid under `/app/work`; submit it only if the contract explicitly requires it.

Before finalizing:

- reconcile every `/input` item and advertised source/document count against the inventory;
- verify each seed and candidate's raw identifiers and source locators;
- verify every reported citation edge's stored orientation, source semantics, and locator;
- verify forward/backward traversal labels do not reverse the stored edge;
- confirm related-work signals do not masquerade as citation edges or paths;
- recheck identity/version merges and preserve all source-specific conflicting values;
- state whether evidence is metadata, abstract, full text, reference-only, or another source type;
- list failed, absent, inaccessible, truncated, unattempted, and unresolved branches distinctly;
- disclose the finite graph boundary and expansion cap; never call an incomplete graph exhaustive;
- validate the exact complete output contract, case ID, required artifacts, JSON syntax, value types, enums, nullability, and permitted extra keys;
- retain a concise change record for each partial/final revision, with actual supporting input locators.

## Validation

A package-level structure check cannot establish that sources exist, a query ran, an edge is correct, or a path is complete. At runtime, validate only the evidence and output actually available: input coverage, edge direction/locator, source-response provenance, version-link evidence, contract schema, and honest stop status. Report any checks not assessable instead of treating them as passed.

## Failure modes and safe degradation

| Condition | Safe handling |
|---|---|
| Seed is missing, ambiguous, or conflicts with source identity | Preserve candidate seed records and raw fields; state the ambiguity; do not choose a seed from a label alone. |
| Expected source/doc/response is missing or unreadable | Record actual path and failure; continue independent supplied evidence; mark affected coverage unavailable. |
| Citation list has no clear endpoint roles | Preserve the raw relation as direction-unknown; exclude it from directed paths and directional counts. |
| Providers disagree on edge direction or endpoint identity | Retain each assertion separately, cite both locators, and mark path/identity unresolved. |
| Similar titles/authors suggest a duplicate, but no strong identity evidence exists | Keep separate source records and versions; flag manual review. |
| Related-work evidence exists without a direct citation edge | Return it only as a related-work lead with its signal evidence; do not invent an edge. |
| No forward citations in a finite snapshot | Report only that none were observed in the inspected source/snapshot; do not imply no citing works exist. |
| Tool/API absent, disallowed, inaccessible, failed, or rate-limited | Do not retry through an unauthorized route; log actual status, and distinguish failure from an empty response. |
| Abstract/full text is absent | Restrict claims to available metadata/reference evidence; identify text-dependent questions as unresolved. |
| Expansion cap or time budget is reached | Preserve the last valid partial, record deferred frontier and limit, and state that coverage is partial. |
| Contract is missing, malformed, or cannot express partial status | Do not guess a schema or emit malformed JSON; retain work notes and report the blocker through a permitted channel. |

## Package resources and local checks

- `references/citation-tracing-ledger.md` is a blank, non-official work worksheet. It is not a case answer or output schema.
- `tests/test_skill_structure.py` checks package text structure only. It uses synthetic labels in its assertions, reads no papers, calls no tools, and performs no network request.
