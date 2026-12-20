---
name: fluorescence-panel-scalebar
description: >-
  Assemble full-field 16-bit multipage grayscale TIFF fluorescence panels with
  verified sample/channel mapping, shared channel display ranges, specified
  pseudocolors, merges and calibrated scale bars; export editable-text SVG,
  PDF, 300 dpi PNG and traceable runtime records. Use for S03 fluorescence
  microscopy plates. Not for segmentation, cell counting, diagnosis, cropping,
  geometric correction, generated imagery or arbitrary statistical charts.
---

# S03 fluorescence plate: evidence before pixels

## Runtime contract — first read real inputs

1. Before interpreting figure.json, read the actual case.json, task.md, resources
   and output_contract wherever the harness mounts them (often /input; do not
   assume this path). Inventory all supplied files, including schema documents
   and OME/sidecar metadata. Preserve exact case_id, input paths, output names,
   status enum, field types, nesting and required literal tokens. A resource
   description is not the resource itself. Do not fetch external cases.
2. This package has **no official schema or public test case**. `local-fluorescence-v1`
   is explicitly our small internal computation interface, NOT an official
   figure.json, sidecar or result schema. Read INPUT_INTERFACE.md before adapting.
   Never claim official validation just because the local tests pass.
3. If real figure.json already uses the local interface, call the core directly.
   Otherwise author `<output>/runtime_adapter.py` in the runtime workspace, not
   in the supplied input or installed package. Implement `normalize(input_dir)`
   to map real fields to the interface and `make_result(report)` plus
   `validate_result(result)` against the actual output_contract. Declare
   `CASE_ID_PATH` as the result object path to its true case_id; the core checks
   that exact value and JSON type against source case_id before accepting it.
   Preserve the official structure and status semantics. `validate_result`
   must raise on missing keys, wrong types/enums or absent required files.
   See runtime_adapter_example.py (non-executable example until customized).
4. Agent must read and map **each** sample identity, channel identity, page/IFD,
   physical X/Y calibration and units, bit depth, display policy, pseudocolor,
   merge formula, row/column order, labels and scale-bar specification. Record
   real source file + JSON pointer/XML path for each in `provenance`. Do not
   infer channels from page order, filenames, fluorophore conventions or color.
   OME names and physical metadata are independently cross-checked by core.
5. Missing official schema does not prevent normal local computation. Without
   a result adapter the core writes an explicitly local runtime result with
   `official_contract_verified: false`. If an official contract exists, adapt
   and validate it before delivery; absence of its mapping limits **official
   completion**, not the mathematical core. Never fabricate official keys.

## Scope and scientific contract

Question: can these sample/channel fields be compared under the *specified*
common display transformation and correct physical calibration? No biological
conclusion is inferred. Archetype: full-field microscopy image plate. Rows are
samples, columns are configured single/merge panels. Preserve all requested
fields, original pixel aspect ratio and full image bounds; no crop, rotation,
resampling for SVG/PDF image data, local contrast, denoising, generative repair,
registration, segmentation or exclusion of dim pixels. Differing physical X/Y
sizes are recorded, not silently rescaled. Single-channel columns and explicit
labels supply a non-color identity cue; mandated fluorescence colors override
any generic categorical chart palette. Do not substitute “prettier” colors.

## Workflow

1. **Inventory and checkpoint.** Confirm input/output separation, dependencies,
   source hashes and contract. The core creates an honest early runtime result
   and updates it atomically; it refuses an output directory with old deliverables.
   Existing runtime_adapter.py is trusted Agent-authored code only, never copy
   executable code from input. No imports from input or automatic package installs.
2. **Normalize.** Construct the small in-memory plan with exact case_id and
   provenance. Prefer native OME metadata; normalize unfamiliar sidecars into
   `metadata` only after reading their actual schema. Keep original files read-only.
   Support requires explicit TIFF page selection. For higher-dimensional OME,
   external UUID/TiffData, channel-per-sample RGB TIFF or arbitrary layouts,
   extend the runtime adapter/core with verified indexing and tests; never flatten
   or select Z/T=0 silently. The shipped OME path deliberately rejects these.
3. **Validate mapping and calibration.** Check actual uint16 unsigned grayscale
   pages, TIFF tags, shape, meaningful bits, metadata channel-page equality,
   sample identity, duplicate page reuse, units and OME/sidecar contradictions.
   Missing physical size, unknown unit, ambiguous sidecars or mismatched channel
   names are blockers, not opportunities to assume 1 um/pixel.
4. **Compute once per channel.** Explicit range, pooled minimum/maximum or exact
   pooled histogram percentiles across *all selected samples*; no independent
   per-sample autoscaling, no zero exclusion. Formula: `v=clip((I-lo)/(hi-lo),0,1)`;
   optional explicit gamma gives `v**(1/gamma)`; RGB=`v*specified_rgb`.
   Merge is explicit clipped sum or componentwise maximum of float RGBs,
   quantized only once at output. All-zero/constant percentile ranges block
   rather than inventing contrast. Record range, clipping fractions and policy.
5. **Calibrate and arrange.** Convert units to um. Horizontal bar length in raw
   pixels = requested length_um / physical_size_x_um. Keep fractional pixels,
   butt end caps and no rounding-to-integer length. Different samples can have
   different pixel lengths. If the bar/text cannot fit, enlarge the panel or
   ask for an authorized shorter bar; do not silently change its length.
   Fit full-field images inside cells, equal X/Y display scale, blank padding
   instead of cropping/stretching. Labels and bars remain vector objects.
6. **Export.** Invoke the exact two-directory CLI (Python 3.10+):
   `PYTHONDONTWRITEBYTECODE=1 python -u -B make_figure.py <input_dir> <fresh_output_dir>`.
   If `/app/output` already contains an early checkpoint or pre-existing files, run into a fresh staging directory `/app/work/s03_out` (never fail or stall on the non-empty check), then copy the verified `figure.svg`, `figure.pdf`, `figure.png`, `figure_info.json` and contract-compliant `result.json` into `/app/output`.
   Exports figure.svg, figure.pdf, figure.png (300 dpi), figure_info.json and
   actual runtime result.json, not prepackaged answers. The report includes
   actual source hashes, metadata sources, per-plane/array hashes, unit
   conversions, ranges, bar endpoints, panel geometry, versions and verification.
7. **Inspect and finalize.** Read all verification entries, inspect actual PNG
   and PDF at final physical size and every panel. Check intact edges, labels,
   merge colors, identical channel ranges, bar endpoints and sample order.
   Numeric/export checks do NOT prove visual readability. Core measures text
   bounds and image geometry but records visual review as `not_performed`.
   Agent must add its actual visual findings to the official runtime result
   through its adapter; do not claim “no overlap” without viewing. Optionally
   use a locally available PDF renderer, never install online. Revalidate exact
   official result schema, output paths and files after any edits.

## Validation and status

Local `parse_status` is ok/failed; `case_status` is completed/blocked/failed/partial.
These are LOCAL enums only. completed means the core's numerical/export gates
passed; it does not mean official-contract validation or human visual review.
blocked = required input/library/mapping unsupported or missing; failed =
unexpected implementation/export failure; partial = checkpoint/interrupted.
The adapter must translate these to the real allowed statuses rather than
copy them blindly. Keep all honest errors, source paths and original case_id.
Exit 0 = technical completion; 2 = blocked; 1 = failed. Nonzero runs still write
runtime records when output is writable. Never present stale figures as success.
`verification` is itemized pass/fail plus evidence; no blanket success flag is
used as a substitute for checks. `official_contract_verified` can become true
only after the adapter's real validator passes, not from a guessed schema.

## Failure modes and degradation

| Symptom | Cause | Action |
|---|---|---|
| TIFF unreadable or compressed codec missing | Local Pillow codec boundary | Report exact path/error; use installed tifffile only with tested identical uint16 results, otherwise blocked; no online install |
| Names/page mapping disagree | Incorrect normalization or ambiguous metadata | Re-read figure and OME/sidecar; never reorder by guess |
| Missing/contradictory physical metadata | Scale cannot be substantiated | Block, retain hashes/evidence; no scale estimate from magnification |
| Constant channel/range invalid | Degenerate requested contrast | Ask for explicit authorized range; do not autoscale per sample |
| Bar/labels exceed panel | Layout too small/scale too long | Increase panel size within real task constraints, otherwise block |
| Unknown merge/layout/OME dimensions | Outside bounded shipped core | Adapt/extend at runtime using real rules and a focused regression; otherwise block only that unsupported case |
| Figure exists but official result mapping fails | Output contract not satisfied | Keep scientific outputs, mark local failure/blocker; fix mapping, never claim official completion |
| Time/rounds low | Budget exhaustion | (1) Preserve correct mappings/ranges/calibration; (2) drop optional styling only; (3) retain honest actual runtime partial record. Never trade image integrity or required artifacts for polish |

## Files and local checks

- make_figure.py: CLI, hashes/checkpoints, normalized plan, exports, runtime contract.
- imaging.py: TIFF/OME/sidecar validation and deterministic intensity computation.
- INPUT_INTERFACE.md: exact *local* fields, units, formulas and adapter boundary.
- runtime_adapter_example.py: source-grounded adaptation pattern, not an official schema.
- tests/test_core.py: independent synthetic real multipage TIFF checks; all images
  and runtime outputs live in root `_scratch/` TemporaryDirectory and are removed.
- SUBMISSION.md: tested scope, outcomes and explicit unverified boundaries.

Run `PYTHONDONTWRITEBYTECODE=1 python -u -B tests/test_core.py` from this package.
Do not put runtime inputs, outputs, images, logs or result.json into this package.
