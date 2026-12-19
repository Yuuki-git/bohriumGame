# Known-set coverage ledger — blank reusable template

Use one copy per case/run. This is a worksheet, not a prescribed case answer or fixed output schema. Preserve the real input and adapt these columns to its actual contract. Store detailed rows under `/app/work`; put only contract-permitted fields in `/app/output/result.json`.

## A. Run frame and source inventory

| Field | Value / evidence path |
|---|---|
| Case ID (copy exact input value) | |
| Research question and declared scope | |
| Unit of analysis (work/version rule) | |
| Date/type/language and other eligibility rules | |
| Known-set construction rule, independent of result set | |
| Known-set version / freeze point | |
| Actual input items inventoried (path, type, inspected/read status) | |
| Attributed scientific source documents described by task / actually present / actually inspected | |
| Missing, unreadable, or incomplete input items | |
| Actual output-contract path/shape and validation result | |

## B. Search-source and workflow inventory

One row per actual query/response pair; don't add a row for a plan that was not executed.

| Run / iteration ID | Source/provider as supplied | Exact query | Fields / filters / time window | Request or response path + raw IDs | Pagination / completeness / error evidence | Organizer-local import state (verbatim) | Inspected? |
|---|---|---|---|---|---|---|---|
| | | | | | | | |

Keep a copy or exact path for the retained reference graph. Record its node/edge identifiers, edge direction, provenance, and source locations. Do not infer absent edges.

## C. Frozen known set

One row per unique work under the predeclared unit rule. Retain raw identifiers and source-row variants even when deduplicated. Do not remove a row for non-retrieval, missing full text, missing metadata, or uncertainty.

| Stable known key | Raw citation / title | Raw + normalized persistent IDs | Authors / year as supplied | Eligibility and unit/version decision | Attributed source document + page/section/reference location | Duplicate/version links | State / uncertainty |
|---|---|---|---|---|---|---|---|
| | | | | | | | |

List any exclusion separately and only when a predeclared scope rule and evidence justify it:

| Record | Exact scope rule | Evidence/location | Decision and reviewer |
|---|---|---|---|
| | | | |

## D. Per-record match matrix

Create an explicit row for each `known key × relevant run/source/iteration`, including `not assessed` rows. `Not located` is valid only when the actual response is available and its searched scope/completeness is evidenced.

| Known key | Run/source/iteration | Response path + raw result ID (or why absent) | Compared identifiers/title/authors/year | Match class (exact ID / adjudicated / ambiguous / not located / not assessed / conflict) | Evidence and decision | Audit/reviewer + uncertainty |
|---|---|---|---|---|---|---|
| | | | | | | |

## E. Record-level miss attribution and targeted next step

Use `observed` only when evidence demonstrates the cause; otherwise mark it as a hypothesis or unresolved. A next step is not an executed step until an actual response/trace exists.

| Known key | Current state | Exact run/source/field/filter checked | Cause category | Observed evidence vs hypothesis | Confidence / unresolved point | Targeted query/check and expected signal | Executed? Evidence path |
|---|---|---|---|---|---|---|---|
| | | | | | | | |

Suggested cause labels: terminology gap; field restriction; date/type/language boundary; supplied source-response limitation; identifier/version/parse issue; explicit execution/import issue; unresolved.

## F. Iteration comparison

Let `K` be the frozen eligible known-set keys; `M_i` be cumulative, definitely matched unique known keys through iteration `i`; `N_i = M_i − M_(i−1)`. The denominator remains `|K|` for all comparable iterations. Ambiguous candidates and search-result rows outside `K` are not confirmed coverage gains.

| Iteration | Actual response / parent run evidence | `|K|` fixed | `M_i` definite unique keys | `N_i` new keys (list exact IDs) | Ambiguous / not assessed | Observed coverage `|M_i|/|K|` (or N/A if empty) | Query budget / stop reason |
|---|---|---:|---|---|---|---|---|
| Baseline | | | | — | | | |
| Supplement | | | | | | | |

**Interpretation:** claim supplementary benefit only for exact newly matched known keys supported by the actual response. If an iteration was not executed, say so; do not report a result. If the known set is independently expanded, freeze a new version and recompute every comparison on that same version, separately retaining old-version results.

## G. Synthetic-only arithmetic illustration (not a case result)

Let `K = {SYN-A, SYN-B, SYN-C}`. A baseline response definitely matches `{SYN-A}`, so observed known-set coverage is `1/3`. A supplementary response containing only `SYN-A` adds zero matches and leaves coverage `1/3`. If it actually evidences `SYN-C`, the new set is `{SYN-C}`, the cumulative matched set is `{SYN-A, SYN-C}`, and coverage becomes `2/3`. `SYN-B` remains in `K` if it is not located, ambiguous, or not assessed. These synthetic labels are not real references.
