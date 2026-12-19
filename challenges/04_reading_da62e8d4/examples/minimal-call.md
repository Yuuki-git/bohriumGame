# Minimal invocation example (schematic only)

This describes the Skill interface. It contains no fixed-case answer, candidate identity, measured value, or platform result.

## Example input

The runtime provides `/input/case.json`, `/input/task.md`, and the case's actual paper/code/data artifacts under `/input`. The current case must itself identify its two candidate methods and the requested comparison. If the artifacts, source version, reference metric, or executable commands are missing, the Skill records that limitation instead of supplying its own method or number.

## Example call

> Read `/input/case.json`, `/input/task.md`, and all relevant files under `/input`. Preserve the complete `output_contract`. For the two candidate numerical methods actually identified by this case, trace paper/code/data/dependency versions, capture the real runtime and parameter provenance, define and freeze a justified metric tolerance before either run, then execute each supplied candidate when its materials and the runtime permit. Compare only like-for-like measurements, attribute differences only to evidence, and save the contract-conforming case result under `/app/output/result.json`. Clearly label organizer-synthetic evidence and list missing original sources/data; do not claim author-code, physical, original-data, or full PMLB reproduction without evidence.

## Illustrative output shape

The actual runtime output must preserve the exact fields and types in that case's `output_contract`; there is no universal fixed-case JSON to copy. When compatible with the original contract, the result records:

- `case_id` and original contract fields, unchanged;
- `parse_status` and `case_status`, selected from the Skill's defined enums based on evidence;
- the exact two case-supplied candidate IDs, run evidence or honest `not_run` reason, and source/environment/parameter provenance;
- pre-run tolerance plan, metric observations, arithmetic decisions, and evidence-backed or unresolved attribution;
- a scoped run grade, research-reproduction boundary, missing inputs, and uncertainty.

This list is a schema illustration, not a populated result. Empty facts stay unknown; the Skill does not write a prepared answer into the package.
