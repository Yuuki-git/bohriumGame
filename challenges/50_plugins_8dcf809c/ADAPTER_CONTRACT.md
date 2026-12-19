# Adapter contract — protocol-neutral design, pending verification

> **This is not the Science Space custom-plugin protocol.** No official protocol, compatibility list, entry-point definition, manifest, or package specification has been reviewed locally. The Science Space adapter is **unverified and not implemented**. Nothing here establishes desktop-client compatibility or gives permission to install this directory as a plugin.

## 1. Intent and boundary

The proposal is a two-reviewer handoff for a set of stable record IDs. Each reviewer makes an independent screening decision; a local comparison exposes agreement, disagreement, and missing review so the people can continue the work. The reference function is the protocol-neutral core only. The host adapter, if later justified by a real workflow, must be implemented separately against the official documented API.

This is a design hypothesis, not a finding that any real group has this problem. It does not claim measured savings or replace an existing database, review system, human judgment, or audit trail.

### Explicit non-goals

- No authentication, identity verification, authorization, shared storage, synchronization, networking, database, or task persistence.
- No final inclusion decision, recommendation, conflict resolution, automated scientific judgment, or adjudication.
- No loading of files, fetching of records, document parsing, client calls, or in-place edits.
- No promise about any desktop client, plugin format, command, menu item, manifest field, or runtime.

The core function does not prove who authored an input or whether it is a genuine contribution. A future host adapter must not infer contributor identity from a self-entered reviewer label. Any identity/provenance mechanism must be explicitly supported by official host documentation and verified in the client.

## 2. Local core function

The reference implementation exposes:

```python
compare_reviews(payload) -> dict
```

`payload` is an in-memory mapping. It must contain exactly these top-level fields:

- `task_id`: non-empty string identifying the comparison within the caller's context. It is an opaque label; the core does not verify it.
- `record_ids`: list of unique, non-empty string IDs defining the complete record universe for this comparison. IDs are treated as opaque; the function does not look up their source records.
- `reviewers`: list of exactly two reviewer objects.

Each reviewer object must contain exactly:

- `reviewer_id`: distinct, non-empty string alias for this comparison. It is not an authenticated identity.
- `decisions`: list of decision objects. An empty list is allowed and means the reviewer made no decisions in this input.

Each decision object must contain `record_id` and `decision`, and may contain `rationale`:

- `record_id`: one ID in the top-level `record_ids` list; at most one decision per reviewer per record.
- `decision`: exactly one of `include`, `exclude`, or `uncertain` (case-sensitive).
- `rationale`: optional string, copied without editing if provided. Do not put unauthorized or unnecessary personal, confidential, or sensitive material here.

Unknown fields, duplicate IDs, IDs outside the declared universe, duplicate reviewer aliases, invalid decisions, malformed values, or a reviewer count other than two are rejected with `ValueError`. The function does not modify its input.

## 3. Comparison and output semantics

The result is a new in-memory mapping with `task_id`, sorted `reviewer_ids`, `items`, and `summary`. Items are sorted by `record_id` for stable output. Every declared record ID appears exactly once. For each item, `status` is:

- `agreement`: both reviewers supplied the same decision;
- `disagreement`: both supplied different decisions;
- `missing_review`: exactly one reviewer supplied a decision;
- `unreviewed_by_both`: neither supplied a decision.

Each item's `reviews` maps each sorted reviewer alias to that reviewer's `decision` and, only when supplied, its original `rationale`; absent reviews are `null`. The summary counts each status. The result contains **no final decision**. A disagreement is not an error to be silently resolved; a human reconciliation step must preserve each original decision and separately record any jointly agreed disposition, author, date/time, and rationale in a provenance-capable system.

An ID missing from both reviewers is visible only because the caller supplies the complete expected `record_ids` manifest. The core cannot determine whether that manifest itself is complete or correct. The caller must verify the source set and stable-ID mapping before comparing.

## 4. Determinism and data handling

- Given the same validated payload, output is deterministic and independent of the order in which reviewer objects and their decision lists are supplied. Record ordering in the result is canonical by ID.
- The core is pure: it performs no file, network, client, logging, or persistence operations.
- IDs and reviewer aliases are not verified. Prefer opaque aliases and stable IDs that do not expose participant or participant-sensitive information.
- Rationales are returned as supplied and can contain sensitive information. Collect, transfer, retain, or share them only with appropriate authorization; minimize or omit them where possible. Redact shareable evidence and have the relevant people check the sanitized copy.
- Do not treat this component or its synthetic tests as a research sample, contributor evidence, audit proof, or measured result.

## 5. Host-adapter responsibilities after official documentation is obtained

A developer may implement an adapter only after the participant has obtained and read the official custom-plugin guide and compatibility list. For the exact claimed client version, document and test all of the following against those sources:

1. The supported local-task plugin entry point, call contract, event/context shape, and permission model.
2. The official manifest and package/install format, runtime/dependency constraints, and version compatibility.
3. How authorized host inputs map to the core envelope, including the source of the complete record manifest and actor provenance; reject ambiguous or lossy mappings.
4. How the report is returned through documented host APIs, how errors are surfaced, and where users inspect the comparison.
5. Whether data is persisted, where, for how long, and who can access it. Prefer data minimization; do not add network or shared-service behavior unless the real use case requires it and the behavior is documented and authorized.
6. A compatibility test in the actual desktop client and a local task, plus a replay using an authorized sanitized sample. Capture the exact client build/version and test evidence.

Do not guess command names, manifest keys, APIs, package scripts, install steps, UI locations, or supported versions. If the official protocol cannot support this flow, stop and revise the design rather than representing the reference component as a plugin.

## 6. Acceptance gates

This scaffold can be promoted toward a plugin only when all gates below have explicit evidence:

- **Problem gate:** a real collaboration workflow, each participant's role, current friction, existing alternatives, and material permissions are documented with consent.
- **Protocol gate:** official source revisions, supported client version, adapter mapping, package format, and dependency requirements are recorded.
- **Implementation gate:** an adapter and package are built from documented APIs; local core tests and host adapter tests pass.
- **Client gate:** installation, enablement, invocation in a new local task, sample replay, and result inspection are observed in the named client version.
- **Real-use gate:** at least one actual collaborator completes their own step in an authorized real research task, leaving verifiable output; any retained evidence is consented and sanitized.
- **Benefit gate:** a comparable before/after record includes setup, preparation, review, reconciliation, verification, and maintenance cost. Claims match observations, including a result of no net benefit if that is what the evidence shows.
- **Delivery gate:** the actual installable package, sanitized replay sample, actual collaboration artifact, and tested README are assembled in the format required by the guide. The participant personally submits and presents the work.

Current status: the local core and synthetic unit tests exist; all protocol, adapter, client, real-use, benefit, and delivery gates remain open.

## 7. Source references

The challenge guide links the official [custom-plugin use guide](https://dptechnology.feishu.cn/docx/PlgCdRNJmo4DnQxexiUcPVXjnrf), [plugin protocol and compatibility list](https://dptechnology.feishu.cn/docx/I8dzdibpMoXbxnx4TMMcJBp9n9f), and [Agent-readable development Skill package](https://dptechnology.feishu.cn/drive/folder/RyACfk27Ul20F3dk6GccKmbQnAh). Those external documents were not fetched or verified for this scaffold; the above is not a summary or substitute for them.
