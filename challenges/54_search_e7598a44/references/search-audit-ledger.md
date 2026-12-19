# Research-search audit ledger (blank, non-official)

Use this worksheet only under `/app/work`. It is not the case's `output_contract`, an official schema, or case evidence. Replace prompts only with observed input, preserve original artifacts, and use the official contract's actual vocabulary. Do not submit unfilled prompts as findings. Never put credentials here.

## A. Case and contract gate

- Exact `case_id` from input: `[copy exact value / missing]`
- Actual task locator and question: `[input path + exact wording]`
- Complete official `output_contract` locator: `[input path + parsed in full]`
- Required result fields, types, enums, nullability, extra-key rule: `[transcribe/checklist]`
- Required result/artifact paths: `[from contract; no local defaults]`
- Contract permits a partial result/status? `[exact evidence / no / unknown]`
- Schema concerns/blockers: `[actual issue or none observed]`

## B. Complete input inventory

One row for every file/item under `/input`, including nested paths and case/task files.

| Input path | Actual content/type inspected | Read/parse status | Role/attribution actually stated | Locator/hash (only if computed) | Gap or consequence |
|---|---|---|---|---|---|
| `[actual path]` | `[observed]` | `[readable / unreadable / parse status]` | `[actual evidence]` | `[locator; hash algorithm+value only if computed]` | `[specific issue or none]` |

Paper-document reconciliation (the scope anticipates nine; do not fabricate rows):

- Distinct attributed scientific source documents actually located: `[count + locators]`
- Readable/inspected: `[count + locators]`
- Candidate records in source responses (count separately): `[observed counts/response locators]`
- Duplicate-looking, unreadable, missing, or attribution-conflict items: `[actual evidence]`
- Difference from nine expected documents and effect: `[actual; do not assume nine result rows]`

## C. Question decomposition and retrieval plan

- Exact task question/constraints: `[quote + locator]`
- Scope dimensions explicitly specified: `[concept/system/mechanism/method/date/language/evidence/source etc.]`
- Unspecified or ambiguous criteria: `[none observed / describe and effect]`
- Explicit inclusion/exclusion rules: `[quote/locator; do not add defaults]`

| Subquestion ID | Answerable subquestion | Needed evidence | Task-grounded criteria | Relevant query branch(es) | Coverage evidence/gap |
|---|---|---|---|---|---|
| `[ID]` | `[derived from actual task]` | `[what would address it]` | `[criterion + task locator]` | `[IDs or not yet planned]` | `[observed evidence or unresolved gap]` |

Dependency plan (record actual dependency or reason branches are independent):

| Plan node/branch | Prerequisite | Can run in parallel? Why? | Planned order | Status grounded in actual input |
|---|---|---|---|---|
| `[branch]` | `[node / none]` | `[yes/no + reason]` | `[order]` | `[observed / proposed / not attempted]` |

## D. Term and variant ledger

Keep observed terms separate from proposed expansions. Record language and where the variant came from. Do not call an unverified translation an established synonym.

| Concept/subquestion | Exact term/variant | Language | Type (core/synonym/abbrev/expanded/spelling/broader/narrower/translation) | Origin locator / rationale | Observed or proposed? | Included in actual query ID(s) |
|---|---|---|---|---|---|---|
| `[ID]` | `[exact text]` | `[language]` | `[type]` | `[source/decision rationale]` | `[observed/proposed]` | `[IDs / none]` |

## E. Query iteration history

A proposal is not an observed query. Preserve exact request text and parameters when present. Record query and response evidence separately.

| Iteration ID | Status (official vocabulary) | Source + authorization evidence | Exact query/request + locator | Fields/filter/date/sort/page/limit as supplied | Subquestion/term mapping | Prior query + exact change/reason | Actual response locator/status/count (only if present) | Observed delta, gap, next step |
|---|---|---|---|---|---|---|---|---|
| `[ID]` | `[observed/planned/failed/not attempted or exact contract term]` | `[actual evidence]` | `[verbatim, not reconstructed]` | `[actual values / not supplied]` | `[IDs]` | `[prior and evidenced revision rationale]` | `[actual evidence / no response artifact]` | `[observed only]` |

Revision audit: `[for every change, identify an actual prior result, documented miss/false positive, ambiguity, or task constraint; otherwise leave as proposal]`

## F. Response, source record, and evidence map

Response inventory (do not assume a status/count if absent):

| Source/response ID | Request locator | Response locator | Outcome as actually represented | Snapshot/time/version (if supplied) | Pagination/limit (if supplied) | Hash (only if computed) | Records/fields observed | Failure/truncation/access gap |
|---|---|---|---|---|---|---|---|---|
| `[ID]` | `[actual]` | `[actual / absent]` | `[verbatim status or unknown]` | `[actual / not supplied]` | `[actual / not supplied]` | `[algorithm+hash / not computed]` | `[actual IDs/fields]` | `[actual]` |

Candidate / evidence mapping (retain each provider record separately):

| Original paper/record ID | Source and record locator | Original title/IDs/date/fields as supplied | Subquestion/criterion | Decision/rationale from supplied evidence | Evidence span + exact locator | Evidence type | Conflict/missing/identity uncertainty |
|---|---|---|---|---|---|---|---|
| `[actual ID]` | `[actual source/locator]` | `[verbatim fields; distinguish absent/null/empty/unknown]` | `[ID + criterion]` | `[contract label or unresolved]` | `[actual quote/field and locator]` | `[metadata/abstract/excerpt/full text/reference/other]` | `[actual conflict/gap]` |

## G. Reference evidence (finite and attributed)

Keep original lists/edges unchanged. Direction: `citing item → cited target`.

| Edge ID | Citing source/record | Cited raw text/identifier | Actual edge locator | Normalized identifier (rule, if any) | Target match evidence | Resolution under actual contract | Remaining ambiguity |
|---|---|---|---|---|---|---|---|
| `[actual ID]` | `[actual source]` | `[verbatim supplied value]` | `[actual]` | `[rule/value or not normalized]` | `[exact ID/source relation or none]` | `[supported label]` | `[unmatched/manual review/etc.]` |

Finite graph boundary: `[input reference data actually inspected; no completeness claim]`

## H. Organizer-local import-state comparison

- State owner/scope as supplied: `[actual organizer-local evidence]`
- Config/subscription/importer/state versions: `[actual / not supplied]`
- Prior state ID + locator: `[actual / no prior state]`
- Current state ID + locator: `[actual / unavailable]`
- Compared interval/timezone/boundaries: `[actual / unknown]`
- Fields compared: `[actual]`

| Local record key | Prior value/state | Current value/state | Directly observed local change | Publication date vs import/index date | Safe local-only interpretation | Not supported |
|---|---|---|---|---|---|---|
| `[actual key]` | `[actual / absent in supplied prior]` | `[actual / absent in current]` | `[exact difference]` | `[actual dates and semantics]` | `[newly present locally/changed locally/unchanged/indeterminate, if supported]` | `[e.g. global novelty/deletion/retraction]` |

## I. Stop, quality, escalation, and change log

- Stated finite boundary / source / budget: `[actual task evidence]`
- Completed subquestions and evidence: `[IDs + locators]`
- Uncovered or unresolved subquestions: `[IDs + specific missing evidence]`
- Stop reason: `[boundary exhausted / no new evidenced branch / other; justify]`
- Scope-limited saturation statement, if warranted: `[exact inspected queries/snapshot only]`
- Escalation needed: `[human/domain review / missing full text / identity conflict / access / contract / none observed]`
- Quality checks: `[all inputs; all queries/response states; term origins; mapping; references; local state compatibility; contract validation]`
- Explicit unsupported claims avoided: `[global coverage/novelty/latestness/full text/citation counts or completeness/human review/etc.]`

| Revision | What changed from last partial | Actual supporting input/response locator | Official fields/artifacts changed | Remaining uncertainty |
|---|---|---|---|---|
| `[revision]` | `[specific change]` | `[actual locator]` | `[per actual contract]` | `[actual]` |
