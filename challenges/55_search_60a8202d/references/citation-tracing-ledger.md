# Citation-tracing edge and evidence ledger (blank, non-official)

Use only under `/app/work` unless the actual output contract explicitly requires an artifact. This worksheet is not the official `output_contract`, is not case evidence, and contains no case records. Replace prompts only with inspected evidence. Preserve raw provider/source values and source files. Do not use this worksheet to claim completeness, influence, or quality.

## A. Case and contract gate

- Exact `case_id`: `[copy exact input value / missing]`
- Task locator and requested trace: `[exact wording + locator]`
- Complete `output_contract` locator and inspected status: `[path / fully read / blocker]`
- Required fields, types, enums, nullability, extra-key policy: `[actual contract]`
- Partial result allowed? `[actual vocabulary / no / unknown]`
- Required output/artifact paths: `[actual contract paths]`
- Contract/permission issue: `[actual issue or none observed]`

## B. Complete input inventory

One row per actual item under `/input`, including nested folders, case/task files, references, raw response payloads, and local-state records.

| Input path | Actual type/content inspected | Read/parse status | Stated source/role | Evidence class and locator | Missing/conflicting fields or consequence |
|---|---|---|---|---|---|
| `[actual path]` | `[observed]` | `[readable/unreadable/parse result]` | `[actual attribution]` | `[metadata/abstract/full text/reference/response/local state/other]` | `[actual issue or none]` |

- Attributed scientific source documents advertised/expected: `[actual case evidence / unspecified]`
- Distinct scientific documents actually found: `[count + locators]`
- Provider source records / responses / reference rows: `[separate actual counts + locators]`
- Missing, unreadable, duplicate-looking, or attribution-conflict items: `[actual evidence]`
- Difference between expected and observed material: `[actual consequence; do not reconstruct]`
- Runtime/tool authorization inspected: `[actual runtime resource/tool and case authorization / no live tool]`

## C. Seed and record inventory

| Local record key | Role (seed/candidate/source record) | Original source + native ID | Raw persistent IDs | Raw title/authors/date/version | Evidence type actually available | Source locator | Identity uncertainty |
|---|---|---|---|---|---|---|---|
| `[actual record]` | `[actual role]` | `[provider/namespace + ID]` | `[verbatim or not supplied]` | `[verbatim or missing/null/unknown]` | `[metadata/abstract/full text/reference/other]` | `[input path + record/field/page]` | `[actual issue or none]` |

Seed selection basis: `[case/task/source relation + exact locator; or unresolved]`

## D. Source and response provenance

| Source/response ID | Source name/namespace | Request/query/tool authorization | Request locator | Response/document locator | Status as actually supplied | Snapshot/version/time (only if supplied) | Pagination/truncation/access limitation |
|---|---|---|---|---|---|---|---|
| `[actual ID]` | `[actual source]` | `[actual authorization; do not infer]` | `[actual / absent]` | `[actual / absent]` | `[verbatim / not supplied]` | `[actual / not supplied]` | `[actual / none observed]` |

## E. Directed citation-edge ledger

Canonical stored direction: `citing item → cited target`. Keep traversal direction in its own field; do not reverse stored edges for forward paths.

| Edge ID | Citing raw record ID | Cited raw target ID/text | Source's relation wording/field | Direction basis (explicit / source semantics / unknown) | Evidence locator | Source/response ID | Endpoint identity evidence | Edge state (contract vocabulary) | Conflict/uncertainty |
|---|---|---|---|---|---|---|---|---|---|
| `[actual edge]` | `[actual or unresolved]` | `[verbatim or unresolved]` | `[actual wording/field]` | `[actual basis]` | `[path + record/field/page/line]` | `[actual source ID]` | `[exact ID/relation/review needed]` | `[actual supported status]` | `[actual issue or none]` |

- Source-specific edge disagreements and their consequences: `[actual values + locators; or none observed]`
- Edges omitted by a source but present elsewhere: `[actual evidence; do not generalize]`
- Unknown-direction/unmatched edges retained but excluded from directed paths: `[IDs + reason]`

## F. Identity and version links

| Link ID | Record/version A | Record/version B | Relation type (same identifier / explicit version relation / possible match) | Raw and normalized IDs | Exact evidence + locator | Decision | Unresolved source conflicts |
|---|---|---|---|---|---|---|---|
| `[actual link]` | `[actual IDs]` | `[actual IDs]` | `[supported relation only]` | `[raw values + documented normalization]` | `[actual source relation/field]` | `[retain separate/link for identifier/review]` | `[actual conflict or none]` |

Merge rule and scope applied: `[actual, conservative; keep version records addressable]`

## G. Related-work signals (not citation edges)

| Signal ID | Signal type (co-citation/coupling/author/institution/dataset/task/topic/other) | Endpoint records | Supporting records/fields | Source + exact locators | Observed or derived; derivation rule | Why it is only a lead / uncertainty |
|---|---|---|---|---|---|---|
| `[actual signal]` | `[actual type]` | `[actual IDs]` | `[actual evidence]` | `[source/locators]` | `[actual method/rule]` | `[actual limitation]` |

## H. Expansion and explainable paths

- Expansion limits from task/runtime: `[actual limits]`
- If no explicit limit: `[record chosen depth/node cap before traversal]`
- Input evidence fully inventoried? `[yes/no + exact remaining items]`

| Candidate record | Route (backward/forward/indirect/related-only/unresolved) | Depth | Ordered path nodes from seed | Edge IDs + each stored citing→cited orientation | Traversal orientation per hop | Evidence locators | Candidate rationale and remaining gap |
|---|---|---:|---|---|---|---|---|
| `[actual candidate]` | `[supported route]` | `[actual]` | `[actual node sequence or no supported path]` | `[actual edge IDs/orientations]` | `[with/against each stored arrow]` | `[actual locators]` | `[task evidence/gap]` |

- Deferred frontier at stop: `[actual nodes/edges; or none observed]`
- Stop condition: `[budget/depth/cap/no new eligible supplied edge/other + locator]`
- Finite graph boundary and explicit non-coverage: `[source/snapshot/query scope; no exhaustive claim]`

## I. Field-level conflicts, coverage, and local states

| Record/field or branch | Source A value/status + locator | Source B value/status + locator | Conflict or gap type | Effect on seed/edge/path/result | Safe resolution or escalation |
|---|---|---|---|---|---|
| `[actual item]` | `[actual / absent]` | `[actual / absent]` | `[actual conflict / omission / access gap]` | `[specific consequence]` | `[retain both / review / not attempted]` |

Organizer-local state (only if supplied): owner/scope `[actual]`; prior state `[ID/locator or none]`; current state `[ID/locator or unavailable]`; interval/time semantics `[actual or unknown]`; compared fields `[actual]`; result `[newly present locally / changed locally / unchanged locally / indeterminate, only if supported]`. Do not convert local import state to a publication, global novelty, deletion, retraction, or current-source claim.

Response/coverage status by branch: `[inspected / no response artifact / not attempted / failed / inaccessible / partial / no result in this response / ambiguous / not applicable, using only contract-permitted values]`

## J. Final checks and change record

- Exact official schema and `case_id` validated: `[actual result]`
- Candidate/seed/source/edge/path locators checked: `[actual result]`
- Metadata/abstract/full-text distinctions checked: `[actual result]`
- Related signals remain separate from citation edges: `[actual result]`
- Identity/version and field-level conflicts retained: `[actual result]`
- Missing/failed/truncated/unattempted work distinguished: `[actual result]`
- Citation count/graph structure not used as influence or quality evidence: `[actual result]`
- Incomplete graph not described as exhaustive: `[actual result]`

| Revision | Change from prior partial | Supporting input/response locator | Official fields/artifacts changed | Remaining uncertainty |
|---|---|---|---|---|
| `[revision]` | `[specific actual change]` | `[actual locator]` | `[per full contract]` | `[actual gap]` |
