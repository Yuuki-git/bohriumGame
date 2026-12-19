# Desktop adapter contract — unverified, not implemented

## Readiness gate

**Status: UNVERIFIED / NOT IMPLEMENTED.** There is no Bohrium/Science Space adapter, plugin manifest, client-side code, or installable package in this scaffold. No specific client version, protocol API, event name, tool schema, permission, file-selection API, or packaging format is asserted. The challenge guide says to consult the official plugin development guide and compatibility list before source development; neither protocol document is included here. This contract is a requirements checklist, not a protocol specification and not evidence of compatibility.

Do not write a concrete client adapter until the user supplies or obtains the official protocol and compatibility materials. Record the exact source, version/revision and date inspected. If any required capability is unsupported by that protocol, stop and revise the design rather than silently substituting an unverified API.

## Intended task boundary

The only implemented capability is local validation of a researcher-prepared CSV against the field and status rules in `src/evidence_ledger.py`. The intended future client workflow, subject to protocol confirmation, is:

1. The user explicitly chooses or supplies a CSV through a client-supported, user-visible input path.
2. The adapter passes that input to the local validator without changing its contents.
3. The user receives a concise validation report and can inspect the full JSON report.
4. The user remains responsible for checking every claim, source locator, quotation, raw value, normalized value and unit against original research sources.

This is a proposed workflow only. No actual in-client entry point or handoff is known yet. The validator itself does not establish scientific truth, parse cited sources, extract evidence, convert units, or persist client task state.

## Data contract for a future adapter

These are product-level expectations to map to confirmed client capabilities; they are not SDK types or endpoint names.

### Input

- One user-selected UTF-8 or UTF-8-with-BOM CSV file.
- Exact required columns, in any order: `record_id`, `claim`, `source_ref`, `source_locator`, `evidence_text`, `raw_value`, `raw_unit`, `normalized_value`, `normalized_unit`, `normalization_note`, `verification_status`, `verification_note`.
- Current status values: `pending` or `verified`.
- All fields except `verification_note` must be non-empty after trimming. A `verified` row must include a non-empty `verification_note`.
- These rules describe the validator's current implementation; any schema change must update both tests and this contract.

### Output

- A JSON report with `schema`, `record_count`, `verified_count`, `pending_count`, `issue_count`, and `issues`.
- Each issue contains `row`, `column`, and a stable issue `code`. Do not display or log the CSV cell values as part of an error report.
- No automatic correction, source edit, unit conversion, or claim verification.
- If the user requests a saved report, require a distinct output path and preserve the source CSV. The standalone CLI refuses a report path that resolves to the input path.

### Privacy and failure behavior

- Request only the selected file and only the access required by the verified client protocol.
- Do not transmit file contents over a network or include contents in telemetry, diagnostics or error messages.
- Explain unreadable input, invalid headers, malformed CSV and row issues without presenting private cell contents.
- Do not silently rewrite input. Any report write must be an explicit user action with an understandable destination.
- Treat reported `verified` counts as status labels entered by the user, not independently verified findings.

## Protocol mapping required before implementation

Fill this table using the official protocol material; leave unknown entries explicitly unresolved rather than guessing.

| Concern | Confirmed protocol reference | Client/version tested | Implementation mapping | Status |
| --- | --- | --- | --- | --- |
| Extension/plugin package format and manifest | **User to provide / verify** | Not tested | Not implemented | Unverified |
| User-visible task/command entry point | **User to provide / verify** | Not tested | Not implemented | Unverified |
| User-approved local file selection/access | **User to provide / verify** | Not tested | Not implemented | Unverified |
| Invocation of local validation logic | **User to provide / verify** | Not tested | Not implemented | Unverified |
| Result presentation and optional report saving | **User to provide / verify** | Not tested | Not implemented | Unverified |
| Permission, isolation and data-handling constraints | **User to provide / verify** | Not tested | Not implemented | Unverified |
| Installation, enablement, logging and uninstall | **User to provide / verify** | Not tested | Not implemented | Unverified |

## Acceptance criteria after protocol is supplied

A future adapter is not ready until all criteria are demonstrated on a named supported client version:

- The package installs and enables through documented steps, and the supported entry point is visible and repeatable.
- The user explicitly selects a ledger; no implicit workspace-wide file scan occurs.
- The exact CSV is passed to the validator and a report is shown in the documented output surface.
- Private cell values do not appear in UI errors, logs or saved diagnostics; no network transfer occurs unless explicitly required by a confirmed protocol and separately approved by the user.
- A report is not saved over the input; cancellation, unreadable files and malformed data fail safely.
- A second, independently prepared suitable CSV produces independently checked expected results.
- Compatibility is stated only for the exact tested client versions and protocol revisions.

## User-provided materials needed

Before integration, request: (a) official plugin guide, compatibility list and agent-readable development package or protocol excerpt; (b) exact desktop client version and OS; (c) the user's own workflow and bottleneck; (d) a permission-cleared sanitized CSV and independently checked expected output; and (e) the desired client entry point/output behavior if the protocol supports it. Do not invent research context or create a purported real sample on the user's behalf.
