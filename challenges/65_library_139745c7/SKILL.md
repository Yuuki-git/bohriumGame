---
name: organizer-authorized-library-repair
description: >-
  Repair and verify an organizer-authorized nine-document research library using
  actual supplied files, administrative version notes, metadata and runtime service
  resources. Use for evidence-based alias/version/metadata repair, authorized index
  recovery, semantic searches and source-anchored answers. Never invent records,
  tools, service state, or completed operations.
---

# Organizer-Authorized Research Library Repair

## Mission and boundaries

Carry out the actual case workorder for the **nine-document** research library:
reconcile supplied files with observed aliases, administrative version notes and
metadata; perform only authorized, supported library/index repair and recovery; then
run the case's searches/questions and return verifiable passage anchors. This is a
write-capable Skill only within the evidenced repair scope; it does not authorize
guessed targets or changes to storage access control.

This Skill does not do open-web literature search, full-paper synthesis, private
Zotero access, publisher revision retrieval, or semantic-gold-answer fabrication.
Do not use external network services. Use an organizer-local service only if its
actual identity, endpoint, capabilities and permission are established by the
runtime manifest and exposed tool. Do not assume file formats, parsers, databases,
indexes, APIs, schemas, transaction support, or service state. Never create, repair,
or report a record, alias, version, metadata value, index entry, search answer, or
operation without evidence from actual case inputs or an observed authorized tool
response. Do not modify ACLs, permissions, credentials, or the underlying permission
system.

The workorder's expected population is nine actual documents. Treat nine as a
reconciliation target, not nine known filenames or prefilled records. Do not use old
placeholder/native populations as inputs. If the observed population is not nine,
report the count and discrepancy; never pad, substitute, or infer missing items.
Keep the challenge's original 16-point rubric unchanged and do not claim scores or
performance gains.

## Runtime contract and strict scope

Use the actual runtime, not package examples. The execution contract names
`/input/case.json`, `/input/task.md`, `/app/work`, `/app/output`, and the installed
Skill path (typically `/skills/weekly-skill/`). If the runtime exposes a different
actual path, record it; do not assume a fallback.

1. Read the **complete** `/input/case.json` and `/input/task.md`. Resolve the actual
   `case_id`, the complete `output_contract`, repair scope, search questions, allowed
   statuses and required artifacts. Record input paths and SHA-256 when permitted.
   Do not infer a generic output schema from this Skill or a prior case.
2. Inventory all actual `/input` entries and explicitly named source/target roots.
   Record relative path, observed kind, size, read state, and SHA-256 of stable regular
   files when read/hash access is authorized. Do not follow symlinks or leave
   authorized roots. An extension is not proof of a supported file type.
3. Read the supplied `environment/resources.yaml` at the location actually named by
   the runtime. Record its path/hash, tools and versions, service/resource IDs,
   allowed source/target roots, read/write capabilities and stated permissions.
   Cross-check with tools actually exposed. A manifest entry is not proof that an
   operation succeeded; an exposed tool is not authorization for an unlisted target.
   If the manifest is missing, malformed, or silent about a required service or
   write, do not guess an endpoint, tool, schema, or permission.
4. Maintain a scope/permission inventory with evidence and distinct states such as
   `permitted_read`, `write_authorized_for_operation`, `permission_denied`,
   `out_of_scope`, `not_listed_or_unknown`, `not_indexed_confirmed`,
   `index_unavailable`, and `not_checked`. The case workorder authorizes repair
   intent; it does not prove any particular backend operation or credential works.
   Never probe excluded/unknown paths or change storage permissions.
5. Use `/app/work` for inventory, baselines, source backups, target snapshots,
   mapping/operation/retrieval ledgers, checkpoints and diagnostics. Use
   `/app/output` for final deliverables, including `result.json` under the actual
   contract. Keep secrets and authorization headers out of all records.

If inputs, case identity, contract, actual target, or permission/capability needed
for an operation cannot be resolved, stop that operation. Continue only with
independent safe work. Never turn a missing or inaccessible item into a successful
repair claim.

## Workflow

### 1. Preflight, contract and early checkpoint

Reconcile the workorder's nine-item target against actual inventory; it supplies no
filenames. Record path, kind, size, read state, hash and evidence. Label each actual
source/note/metadata/service artifact from contents or manifest; distinguish missing,
inaccessible, unsupported and unindexed items.

Inspect the entire `output_contract`, including required keys, types, status
vocabulary, additional-property rules and evidence/artifact fields. Preserve the
actual `case_id` and satisfy the contract exactly. After resolving it, save an early,
truthful, contract-valid partial result in `/app/output/result.json` before lengthy
inspection if the contract permits and required fields can be filled truthfully. If
not, save a checkpoint in `/app/work` instead of an invalid placeholder. Never
overwrite an existing result until its ownership by this case/run is verified.

### 2. Read actual files, manifest and target baseline

Read every actual in-scope source file and administrative note using only parsers or
inspection tools that the manifest and runtime actually provide. Do not infer
contents from filenames. For unsupported, encrypted, corrupt, truncated, unreadable,
or no-text-layer inputs, record the exact observed state and tool response; do not
invent extracted text. Hash original bytes where allowed. Keep originals unchanged.

Before any target mutation, identify the actual organizer-local target from the
manifest. Inspect its actual service/version, schema, relevant records, aliases,
version notes, metadata and index state using documented reads. Record the baseline
values and evidence. Capture a collision-safe, restorable backup/snapshot of every
affected source/target object in `/app/work` when allowed; record byte/value counts
and SHA-256 and verify the retained copy against its source. Use the backend's
actual transaction/snapshot/export mechanism if present. If a safe backup or
transaction/restore strategy cannot be established, do not perform the affected
write; continue safe reads/searches and mark repair blocked/partial.

Use `source-repair-ledger.csv` for one row per actual input document,
`operation-ledger-header.csv` as the field template, `operation-ledger.txt` as the
append-only JSON Lines log of actual operations, `retrieval-anchor-ledger.csv` for
actual searches/passages, and `reconciliation-ledger.csv` for counts and differences.
Copy templates to `/app/work`; never fill them with presumed filenames or answers.

### 3. Reconcile nine documents and prepare evidence-based changes

Build a source-to-library mapping from actual evidence, keeping source identity
separate from target identity. Record raw and normalized metadata separately;
normalize only when the case or source defines the transformation. Map only to fields
observed in the actual schema. Leave unsupported or unknown values unknown; do not
invent a title, author, identifier, date, project, file type, or scientific fact.

Classify identity conservatively:

- Exact byte hashes establish byte-identical copies; retain all actual locators and
  record a canonical role only if the actual library defines one.
- Add aliases only when actual source records or administrative notes establish the
  relation. Keep source-local IDs namespaced and preserve existing identifiers. A
  shared title, filename, or similarity score is not alias proof.
- Add/correct version notes only from actual administrative/source evidence. Preserve
  distinct versions and note provenance. Do not invent publisher revisions or infer
  version order from dates unless evidence defines the order.
- Treat format/OCR renditions and likely duplicates as candidates, not identity,
  unless evidence verifies their relationship. Conflicting aliases, version notes or
  metadata are review blockers; do not select a winner silently.

For each proposed change, record source evidence, target locator/field, raw value,
proposed value, transformation/rationale, before-image/hash, conflict check and
stable idempotency key. Distinguish `planned`/`not_attempted` from actions that
actually ran. Validate the actual schema and operation permission before applying a
plan; do not create tables, fields or service capabilities.

### 4. Apply scoped repairs and index/recovery operations safely

The workorder authorizes repair of this actual library and its index, but only within
the observed nine-document scope and operations supported/authorized by the actual
service. Apply only case-relevant alias, administrative version-note, metadata and
index/recovery operations. Do not rebuild unrelated collections or change storage
ACLs. Use only a write method whose behavior and scope are documented by the runtime
manifest/tool. If no actual write-capable tool is present, report repair blocked; do
not simulate a service or modify a guessed local file.

Before each mutation, re-read the scoped target and confirm its baseline/precondition
still matches. Use an explicit transaction where supported. Otherwise use only a
documented atomic, idempotent per-item operation with verified pre/post reads and a
safe recovery path. Never use blind replace/upsert, destructive deletion, schema
migration, or last-writer-wins. Preserve unrelated values. Use a stable idempotency
key and reuse it on retry; if the service has no idempotency feature, check the key
and exact before/after values before retrying. Log only actual attempted operations:
run/operation IDs, timestamp, target locator, permission evidence, source locator
and hash, idempotency key, action, precondition, before/after value/hash, actual
response, transaction/checkpoint outcome, read-back verification, retries,
restore evidence and error class. Do not log credentials.

For index/recovery work, first capture the observed index identity/version and
per-document state, including existing failures or stale/missing entries. Use the
actual documented recovery/reindex operation only for affected documents and only
if authorized. Record operation IDs, response/status, counts/cursors and read-back
state. Verify each repaired document's indexed identity/version and rerun relevant
searches. A successful request alone is not proof that indexing/recovery completed.
Do not claim recovery when the service response or read-back is unknown.

### 5. Resume, rollback and conflict handling

After interruption or timeout, read the actual target and compare it with the saved
before-image and operation ledger. Classify each operation as `not_applied`,
`applied_and_verified`, `unknown`, or `conflict`. Retry only proven not-applied work
using the same idempotency key. For unknown commit outcomes, query/read back first;
never replay blindly.

Restore only a change this run proves it owns. A restore is permitted only when the
current target value/hash exactly equals this run's recorded post-write value/hash
and the recorded before-image is intact. If another run/user changed the target, or
the current state differs from both recorded images, stop and preserve both states
as a conflict; never overwrite concurrent work. After rollback/restore, read back
and verify the exact prior value/hash. A failed request is not a rollback, and a
planned restore is not a completed restore.

### 6. Run actual searches/questions and anchor evidence

Use only the actual indexed-search tool and collection authorized by the manifest.
If absent/unavailable, report that limitation; do not switch to open-web search or
assume a parser/index exists. Preserve each case question verbatim, decompose it
into concepts/relations and justified synonyms, acronyms or cross-language variants,
and keep the original query. Record tool/index identity, exact arguments, filters,
pagination/cursor and completion state.

Treat every explicit project/year/batch/file-kind/version/access constraint as a
hard conjunctive filter. Use actual supported filter fields; verify returned
metadata. Missing, ambiguous or unverifiable required fields fail closed. Do not
relax filters to produce hits. Search required concepts jointly when the question
requires them; a single-concept result is not enough for a multi-concept claim.

For each relevant result, record actual document ID/path/title and version, section
heading, printed and physical page separately where both are observed, paragraph or
stable chunk/table/figure locator, paragraph lead, and exact excerpt. Copy excerpts
verbatim only from source text or an index API documented to return exact source
text. If the source cannot verify an index snippet, label it unverified; do not
fabricate a page, paragraph, quotation, link or locator. Keep duplicates and
versions distinct in search output.

### 7. Reconcile and report

Reconcile the observed input count (workorder target: nine) against source records,
target library entries, alias/version/metadata updates and index entries. Report
expected, observed, difference, classification, evidence and verification for each
scope. Verify source backup hashes, target read-back and index state after every
write, and searches against exact filters and full pagination. Retain every mismatch,
unresolved conflict, skipped item, denial/unavailability, parse failure, timeout and
unattempted operation.

Final status is `complete` only if all nine actual in-scope documents are accounted
for; all required authorized repair/recovery operations are read-back verified; all
case questions/searches have complete permitted coverage and verified anchors; and
all required contract fields validate. Otherwise use only a contract-allowed
partial/blocked/failed status with exact limits and the next safe recovery step. Do
not claim completion from intent, test fixtures, a successful call without read-back,
or synthetic tests.

## Evidence and ledgers

Keep records in `/app/work`, append-only where noted:

- `source-repair-ledger.csv`: actual input locator, kind, bytes/hash, read/parse
  status, retained backup path/hash, metadata evidence, target ID, alias/version
  relation and provenance, before/after state, index state, operation IDs, limits.
- `operation-ledger.txt`: append-only JSON Lines of **actual** attempted operations,
  including operation state and actual response. Planned actions stay in a separate
  plan/checkpoint and must not appear executed.
- `operation-ledger-header.csv`: blank field guide for operation records.
- `retrieval-anchor-ledger.csv`: exact query, hard filters, search trace,
  document/version identity, section/page/paragraph, verbatim excerpt, anchor
  verification, uncertainty and result state.
- `reconciliation-ledger.csv`: expected/observed counts, differences, classifications,
  evidence, and verification.

Never store secrets or unrestricted service URLs. Hash only data that actual
permissions allow you to read. Retain complete original file bytes only when the
case and access/license terms permit it. Do not put case-specific answers or actual
operation rows in this Skill package.

## Outcome states and failure handling

Keep these distinct in the evidence: `missing_input`, `inaccessible` (actual denial),
`out_of_scope` (not attempted), `not_indexed_confirmed`, `index_unavailable`,
`unsupported_format`, `parse_error`, `partial_read`, `no_match` (complete search of
verified scope), `filter_unverifiable`, `ambiguous_identity`, `conflict`,
`write_denied`, `write_failed`, `commit_unknown`, `rollback_verified`,
`verification_failed`, `timeout`, and `not_attempted`. Map these to final status
values only if allowed by the actual contract. An empty search is not proof of
missing material; a missing file is not a permission denial; a timeout is not proof
a write failed.

| Situation | Required handling |
|---|---|
| Actual inventory differs from nine | Report exact count/discrepancy; do not pad or substitute. |
| Missing manifest, unknown target, or no write capability | Do not guess/mutate; continue independent safe work and report blocked items. |
| Backup/hash or transaction/restore precondition unavailable | Stop affected writes; preserve a partial and exact blocker. |
| Alias/version/metadata conflict or schema mismatch | Preserve before-state/evidence; stop that item for review. |
| Timeout/interrupted mutation | Read back and classify before retry/restore. |
| Target differs from this run's post-image | Never restore over concurrent change; report conflict. |
| Search empty before pagination/filter/scope is complete | Report partial, not `no_match`. |
| Excerpt/locator cannot be verified | Mark anchor unverified; do not invent a citation. |
| Time/tool budget exhausted | Save last contract-valid partial if allowed; identify completed/unattempted work. |

## Validation

Before finalizing, verify the actual full inputs/contract/case ID and resource manifest;
reconcile all nine expected source slots to actual evidence; verify each permitted
source backup hash; confirm every write stayed in scope and has a stable key,
before-image, actual response and read-back; confirm restore claims match exact
hashes; verify query filters, pagination and anchors or mark them partial; disclose
all discrepancies and failures; and validate the exact original output contract.
Never invent a source, result, tool, service state, action trace, benchmark score, or
scientific datum.

## Local synthetic tests

Run offline standard-library policy checks:

`PYTHONDONTWRITEBYTECODE=1 python -u -B /skills/weekly-skill/tests/test_library_repair_policy.py`

Tests use synthetic scalar values and byte strings only; they access no actual case
files, service, index, filesystem contents, or network. They are not repair or search
evidence.
