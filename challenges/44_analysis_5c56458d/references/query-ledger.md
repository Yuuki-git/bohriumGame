# Query and schema ledger

Use this as a **blank per-case record**, not as a source of tables, values, credentials, expected answers, or defaults. Create the actual ledger under `/app/work` at runtime and fill it only from the case's supplied files, permissions, executed traces, and documented rules.

## Case and input inventory

- `case_id`: `<copy exact value from /input/case.json; do not invent>`
- `task source/version`: `<actual locator/version>`
- `output_contract`: `<preserve the complete actual object; do not replace with this template>`
- `input items`: `<list every /input item with path/type/size or permitted identifier; preserve all>`
- `database/snapshot candidates`: `<actual supplied path or identifier; do not use a guide label as a substitute>`
- `authorized source/snapshot/version`: `<case evidence or UNKNOWN>`
- `permission scope`: `<database, objects, fields, operations, and network scope; cite evidence>`
- `network authorized?`: `<yes/no/unknown; if no or unknown, no network>`
- `source changes observed`: `<none / evidence; never modify source>`

## Question and analysis contract

- `research question`: `<verbatim or faithful case-specific statement>`
- `requested outputs`: `<list>`
- `population/filter/time bounds`: `<exact values and dictionary locators>`
- `target row grain`: `<sample/subject/event/etc.; actual evidence>`
- `required dimensions/measures`: `<actual fields and definitions>`
- `denominator`: `<field/rule or UNKNOWN>`
- `unit and code interpretation`: `<documented meaning; UNKNOWN if absent>`
- `not requested/not run`: `<explicit list>`
- `contract artifact paths`: `<only paths allowed by actual contract>`

## Schema card

| Object as observed | Column as observed | Declared type/nullability | Key or grain role | Dictionary locator | Meaning/unit/codebook | Missing/sentinel rule | Ambiguity/action |
|---|---|---|---|---|---|---|---|
| `<actual object>` | `<actual column>` | `<observed>` | `<actual evidence>` | `<actual locator>` | `<actual definition or UNKNOWN>` | `<actual rule or UNKNOWN>` | `<actual issue>` |

Record only objects that were actually inspected and authorized. Do not fill this with a familiar dataset's schema.

## Join and grain plan

For each relation, record:

- `relation`: `<actual table/view>`
- `input grain/key`: `<documented or observed; include duplicate-key check>`
- `join columns`: `<actual identifiers from metadata>`
- `expected cardinality`: `one-to-one | many-to-one | one-to-many | unknown`
- `why this path is authorized`: `<foreign-key/relationship documentation/owner evidence>`
- `null/unmatched handling`: `<rule; no silent drop>`
- `pre-join rows and distinct keys`: `<actual run values or not run>`
- `post-join rows and distinct keys`: `<actual run values or not run>`
- `multiplication/loss check`: `<calculation, outcome, limitation>`
- `aggregation before/after join`: `<exact rule and estimand rationale>`

## Query attempt ledger

Create one row per attempt, including failures and corrections.

| Query ID/status | Exact SQL (or artifact locator) | Bound parameters / effective filters | Read-only evidence | Rows/grain/cap/truncated | Error or validation outcome |
|---|---|---|---|---|---|
| `<Q-001 planned/executed/empty/failed/partial/validated>` | `<exact executed text; planned must say not executed>` | `<exact non-secret values>` | `<mode/role/query-only check>` | `<actual>` | `<actual>` |

Rules for this table:

- Values are driver-bound parameters, never interpolated into SQL text.
- Identifiers must be observed in the authorized schema and allowlisted before use.
- Exact SQL must be saved before execution and after any evidence-backed correction.
- Keep secrets out of the ledger; if a sensitive value cannot be recorded, say what was redacted and why replay is limited.
- A successful empty result is not a failed query. A preview is not a complete result.

## Independent validation ledger

| Check ID | Claim/result checked | Primary route | Independent route | Source/filter/snapshot match | Counts/aggregate comparison | Status/limitation |
|---|---|---|---|---|---|---|
| `<V-001>` | `<actual result>` | `<Q-ID and locator>` | `<different formulation or complete extract>` | `<yes/no/unknown>` | `<actual values or unavailable>` | `<validated/failed/unchecked>` |

At minimum reconcile source → filtered → joined → grouped rows at declared grain; key uniqueness/null/unmatched counts; one-to-many multiplication; units/denominators; and reported aggregates. An identical rerun is not independent validation.

## Provenance and runtime record

- `engine/driver/tool versions`: `<actual runtime values>`
- `connection mode and verification`: `<actual evidence>`
- `metadata inspection SQL/commands`: `<exact text and locator>`
- `query plan artifact`: `<actual /app/work locator>`
- `execution timestamps`: `<actual timezone/timestamps>`
- `source hash/version`: `<only if authorized and actually measured>`
- `logs/stdout/stderr`: `<actual authorized locators>`
- `output row count and cap`: `<actual>`
- `case status`: `not attempted | blocked | connection failed | metadata inspected | planned | executed | empty | partial | validated | not independently validated`
- `known limitations and human review`: `<actual list>`
- `change record`: `<what was created/updated, why, and when; no source changes>`

## Runtime guardrails

Do not fill unknowns with zero, an empty table, a known dataset's values, or an invented status. If metadata, permission, query execution, or validation fails, retain the evidence and mark downstream results not run or partial. Never put a password, token, or connection secret in this ledger.
