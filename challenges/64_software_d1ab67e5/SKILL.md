---
name: verifiable-scientific-software-operation
description: Operate a named scientific program only through actually available and authorized tools, validating pre/post state, parameters, outputs, failures, and recovery. Use for bounded software execution tasks; not for claiming GUI/API operations without real traces or for bypassing licensing and access controls.
---

# Verifiable scientific software operation

## Scope and safety

Use this Skill only when a case asks the agent to perform a concrete operation in a scientific program—such as import, configuration, execution, export, or result inspection—and the runtime supplies the program, data, allowed tool/command interface, and permission boundaries. The intended deliverable is verified state and reusable output, not a prose instruction pretending the operation happened.

Do not infer a GUI, CLI, Python API, binary, license, version, environment, or capability from the software name. Never bypass authentication, licensing, sandbox, user approval, or write protection. Do not run arbitrary input scripts, macros, installers, or code extracted from untrusted files. Never claim success from code generation alone, a guessed command, an assumed GUI click, or an output file that was not reopened and inspected. Preserve original inputs and avoid overwriting existing work.

## Runtime contract

1. Read `/input/case.json`, `/input/task.md`, and inventory every supplied file, manifest, configuration, data dictionary, software resource declaration, and target/output requirement. Preserve the exact `case_id` and complete actual `output_contract` (keys, nested types, enums, allowed artifacts, partial states). Current case materials override older examples.
2. Identify the actual software name/version/build and available authorized invocation surface from runtime evidence. Confirm the intended working directory, input/output paths, network policy, resource limit, and write permission. If the declared software, required data, license or interface is unavailable or ambiguous, do not simulate its behavior; return a blocked/partial status in the actual contract.
3. Work under `/app/work`; preserve source files read-only. Before a long operation, save an honest contract-valid partial result early under `/app/output` if permitted. Final `/app/output/result.json` must match the actual schema exactly. Keep code/logs/artifacts only in contract-authorized locations; do not add guessed fields.
4. Treat input code/data as untrusted. Inspect code before execution; invoke only approved executables/tools and pass paths explicitly. Do not install dependencies or access the network unless the case expressly permits it. Keep credentials, license tokens and secrets out of logs and outputs.

## Workflow

### 1. Translate the task into observable state transitions

Define stages only as required by the task:

`inspect inputs → import/load → configure → execute → export → reopen/validate → report`

For each stage record: input artifact/version/hash, expected precondition, exact permitted command/API/UI operation, required parameters and units, expected postcondition, validation method, timeout/resource limit, and safe recovery. Mark dependencies; never proceed to a dependent step if its precondition failed. State unrequested stages as not applicable/not run using the real contract vocabulary.

### 2. Validate inputs and environment

Read actual file formats, schemas and dictionaries; confirm row counts, field names/types, units, encoding, keys, and expected filenames. Record hashes and immutable original paths where permitted. Verify software/runtime versions by an actual version command, runtime manifest or tool response, not memory. Check dependencies are preinstalled before invoking code; if absent, stop instead of installing unapproved packages. For computational environments, record interpreter, OS/runtime, relevant package versions, seed, locale, thread settings, and working directory only when observed.

### 3. Execute one bounded operation at a time

Use the smallest authorized action that satisfies the task. Keep exact commands/API arguments and actual stdout/stderr/exit status or UI state evidence. Use isolated temporary outputs; refuse overwrite by default. For UI operations, require actual tool events/state/visible file results; never infer an operation from a planned click sequence. For commands, use bounded runtime, record timeout/resource exhaustion, and do not hide warnings or errors.

If the operation imports a dataset, verify the opened file path and row/column counts. If configuring parameters, map each task parameter and unit to the actual software setting and read back the configured state. If a long computation runs, record job ID/process state and poll only through authorized tools. Do not state “completed” until a real terminal status and output evidence exist.

### 4. Validate outputs independently

After export, ensure every expected output exists, is nonempty, has the required format and can be reopened by an independent reader or the target program. Compare key fields/values/counts against the input or specified reference; for PDF/image outputs inspect pages at relevant size if requested. Distinguish file existence from content validity, successful computation from scientific correctness, and parse status from case completion.

Use checks appropriate to the task: signature/read-back, schema, row/column counts, units, hashes, output shape, numerical tolerances from the contract, report-to-table reconciliation, and warning/error audit. Do not invent tolerances or golden outputs. If an expected result is not provided and no independent calculation is possible, state that validation is structural only and seek human review.

### 5. Handle failure with checkpoints and safe recovery

Classify failures by stage: input/permission, dependency/environment, import/schema, execution, timeout/resource, export, or validation. Save the last valid artifact and state. Retry only if the operation is known idempotent or a fresh output path/checkpoint makes it safe; do not blindly rerun non-idempotent writes. Preserve the original failure, retry parameters, result, and reason for recovery. On conflict or uncertain partial write, stop and compare current target to the captured pre/post state before any rollback; never erase another process's changes.

### 6. Report actual result, provenance, and remaining work

Follow the actual `output_contract`. Where permitted include software/version, inputs and hashes, parameters and units, environment/dependencies, exact operations, logs/exit state, exported artifacts, validation findings, warnings, failure/recovery steps, partial work, uncertainty and change record. Never include unsupported platform benchmarks or claim installed/running GUI software that was unavailable.

## Validation checklist

- The actual software version and invocation surface were observed and authorized.
- Inputs and output contract were read; case ID and required schema fields are preserved.
- Every executed action has an actual trace/result; planned actions are not reported complete.
- Parameters, paths, units, environment and dependencies are recorded from evidence.
- Source files remain unchanged; no unapproved install/network/write occurred.
- Outputs were reopened and validated against actual requirements, or validation limitations are explicit.
- Failures, retries, partial state, recovery and human review are accurately reported.

## Minimal use example (synthetic only)

**Input:** A fictional task requests that a supplied `SYNTHETIC.csv` be opened in a named program, one documented setting be applied, and a CSV export be produced. No actual software version or execution tool is present in this package-authoring environment.

**Call:** “Inspect the runtime tool manifest and the actual dataset; if the program/interface is available and authorized, perform each stage, capture actual logs, export to a new path, reopen and reconcile. Otherwise return a contract-valid blocked/partial result; do not simulate a run.”

**Illustrative authoring-time status:** “No software operation was performed here because no official case input/runtime was provided. This example has no output values and is not a case result.”

## Failure modes

| Situation | Required handling |
|---|---|
| Program/tool/API absent or version unknown | Stop before execution; identify required runtime or user confirmation. |
| License, account, or directory permission denied | Do not bypass; preserve current state and report the blocked step. |
| Input format/schema mismatch | Do not coerce silently; record actual mismatch and request mapping/format clarification. |
| Process timeout, crash, or unknown completion | Preserve logs/checkpoint; inspect actual process/output before retry. |
| Existing target or output conflict | Refuse overwrite; create a new path or ask for approval. |
| Export exists but cannot reopen or reconcile | Report export failure/validation failure; do not call the task complete. |
| Human or external review unavailable | Mark pending and identify exact check needed; do not self-approve. |

## Limits

A deterministic run can still produce scientifically incorrect results. This Skill verifies execution and artifact consistency only to the degree supported by the supplied data, tool traces, and independent checks. Domain experts must assess scientific validity, model assumptions, and consequential safety decisions.
