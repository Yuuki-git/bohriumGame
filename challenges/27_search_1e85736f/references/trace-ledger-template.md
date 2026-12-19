# Source-trace worksheet (non-official; work area only)

This is a reusable worksheet for `/app/work`, **not** the case's `output_contract`, a public JSON schema, or case evidence. Copy only sections useful for the actual packet. Replace bracketed prompts with observed values; use `not supplied`, `unreadable`, `unknown`, or the official contract's permitted status as appropriate. Do not leave a placeholder looking like an observed result. Preserve original input/response artifacts unchanged. Never place credentials or tokens here.

## A. Case and contract checkpoint

- Case ID (exactly as supplied): `[value / missing]`
- Task wording and finite scope: `[locator + concise transcription]`
- Output contract: `[exact input locator; extracted in full before output]`
- Required result path/artifacts: `[from contract; no local defaults]`
- Partial result allowed by contract? `[evidence / no / unknown]`
- Contract fields/enums not safely mappable: `[list or none observed]`

## B. Input inventory

One row per actual `/input` item, including instructions and nested items.

| Input path | Actual type/content inspected | Read/parse status | Attribution or role actually present | Locator/hash (algorithm if computed) | Gap/action |
|---|---|---|---|---|---|
| `[path]` | `[observed]` | `[observed]` | `[observed]` | `[path or computed hash]` | `[none / exact issue]` |

Nine-document reconciliation (do not synthesize rows):

- Documents described by challenge scope: 9
- Actual distinct scientific source documents located: `[observed count]`
- Readable and inspected: `[observed count / IDs]`
- Missing, unreadable, duplicate-looking, or attribution conflicts: `[actual evidence]`
- Difference from expected scope and its effect: `[explicit explanation]`

## C. Scope and query plan/history

- Research question as stated: `[task quote/locator]`
- Concepts / task-supported synonyms: `[term → origin in task/material]`
- Explicit inclusion/exclusion rules: `[only supplied rules]`
- Date/window/timezone and date meaning: `[supplied values or unknown]`
- Finite source boundary and authorization basis: `[actual evidence]`

Record planned and observed iterations separately. Never populate an observed-response column from a planned query.

| Iteration ID | State (`observed`, `planned`, or actual contract term) | Source + authorization | Exact query/request as supplied or issued | Fields/filters/sort/page/limit | Reason/change from prior iteration | Actual response locator/status/count/hash | Observed delta, limitation, next action |
|---|---|---|---|---|---|---|---|
| `[ID]` | `[state]` | `[source + proof]` | `[exact text/parameters]` | `[actual values]` | `[reason]` | `[actual evidence or not attempted]` | `[observed only]` |

Iteration use: Q0 transcribe the task; Q1 form concept blocks from task language; Q2 refine only for an evidenced miss/false-positive or explicit constraint; Q3 follow retained backward references and authorized forward-citation evidence; Q4 stop at the stated limits and list unsearched branches. Preserve each version of a query and why it changed. Use provider-specific syntax only when the actual request or authorized connector establishes it.

## D. Source response and candidate provenance

Keep a separate row for each actual source response and each original source record. The supplied provider can be Crossref, Europe PMC, a publisher, or another source only when authorized.

| Source / response ID | Exact request locator | Actual response locator | HTTP/tool outcome (if supplied) | Snapshot/retrieval time (if supplied) | Pagination/limit | Hash of exact bytes (if computed) | Records/fields actually observed | Error or gap |
|---|---|---|---|---|---|---|---|---|
| `[source]` | `[locator]` | `[locator]` | `[observed / not supplied]` | `[observed / not supplied]` | `[observed]` | `[algorithm+value / not computed]` | `[IDs/fields]` | `[none / issue]` |

For each mapped field, retain: original source record ID; original field and value; canonical view, if needed; mapping rule; response locator/hash; selection rationale; competing values. Keep absent, explicit null, empty, unknown, unreadable, and not supplied distinct. Store raw DOI/other identifiers next to any normalization. Do not silently merge records or erase provider-specific metadata.

## E. Retained reference graph

Keep the original supplied graph/reference data and produce only a traceable view. Edge direction is `citing record → cited target`.

| Edge ID | Citing record/source document | Cited raw reference/identifier | Normalized ID (if justified) | Edge locator in actual source | Target record + exact match evidence | Resolution | Remaining ambiguity |
|---|---|---|---|---|---|---|---|
| `[ID]` | `[actual ID]` | `[actual value]` | `[value / not normalized]` | `[actual locator]` | `[target + exact evidence / unresolved]` | `[supported label]` | `[none / issue]` |

Do not fill missing targets with guessed papers. Keep unmatched and manual-review edges. Preserve forward edges only when an actual authorized response supplies them. Describe the graph as the finite retained/observed graph, not a complete citation graph; do not calculate or report citation counts from it.

## F. Organizer-local import-state comparison

Use the actual organizer-local records and their own scope/version. Do not invent a watermark, event type, status enum, window, or subscription ID. Compare only compatible states.

- State owner/scope: `[actual organizer-local evidence]`
- Subscription/config/importer version: `[actual value / not supplied]`
- Prior snapshot/state ID + locator: `[value / no prior state]`
- Current snapshot/state ID + locator: `[value / not supplied]`
- Window, timezone, and boundary semantics: `[supplied values / unknown]`
- State fields actually compared: `[list]`

| Record/local key as supplied | Prior value/state | Current value/state | Directly observed change | Publication vs import date distinction | Safe conclusion (local only) | Unsupported interpretation to avoid |
|---|---|---|---|---|---|---|
| `[actual ID]` | `[actual value / absent]` | `[actual value / absent]` | `[actual difference]` | `[actual dates and meaning]` | `[newly present / changed locally / unchanged / indeterminate, only if supported]` | `[e.g. globally new, retracted, deleted]` |

Absence from a current snapshot is not proof of deletion or withdrawal. A changed local record is not a publication revision without direct source evidence. No prior state means baseline, not an incremental comparison. Record notifications as sent only with an actual delivery log; otherwise call them a proposal/preview only if the contract permits.

## G. Screening and quality review

- Criteria copied from task and locators: `[actual]`
- Candidate accounting: `[every observed record represented or reason missing]`
- Evidence anchor for each decision: `[input file + page/section/record ID/field]`
- Metadata/identity conflicts and unresolved items: `[actual or none observed]`
- Query-to-response trace gaps / failed vs empty vs unattempted branches: `[actual]`
- Reference edges checked / unmatched targets: `[actual, not a completeness claim]`
- Local state comparability and date semantics: `[actual]`
- Output contract conformance check: `[all keys/types/enums/artifacts checked against exact contract]`
- Claims explicitly not supported: `[global novelty/latestness, live coverage, full text, citation count, publication/retraction status, etc. as applicable]`

## H. Change log and final handoff

| Revision | Change from prior partial | Evidence that changed the result | Contract field/artifact updated | Remaining uncertainty |
|---|---|---|---|---|
| `[revision]` | `[specific change]` | `[input/response locator]` | `[per actual contract]` | `[actual unknowns]` |

Final handoff: `[actual result path]`; `[required artifacts per contract]`; `[observed completion/partial/blocker using only permitted status terms]`; `[unsearched or unreadable material]`. Do not claim execution, coverage, or delivery beyond the evidence above.
