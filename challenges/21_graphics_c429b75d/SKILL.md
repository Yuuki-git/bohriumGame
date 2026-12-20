---
name: curve-image-digitization
description: >
  Use for 2D scientific line-chart or vertical-bar PNG/JPG recovery when image
  pixels and supplied coordinate metadata allow explicit calibration, series
  colors/types and an editable SVG plus CSV are needed. Not for arbitrary photos,
  scatter plots, horizontal/stacked bars, inferred original measurements,
  invented tick scales, or guessing through overlap/occlusion.
---

# S05 curve image recovery and editable redraw

## Harbor runtime contract

This package contains a reusable pixel-processing core, but the actual platform
`case.json`, `task.md`, input resource files and `output_contract` are not
available in this development workspace. The local `digitize-input/1` adapter
in `ADAPTER.md` is a **versioned local interface, not an official schema**.

Before acting, read the real `/input/case.json`, `/input/task.md`, every file
under `/input`, all resources referenced by the case, and the entire literal
`output_contract`. Record `case_id`, file names, required deliverables, key
names/types, status enum, and any source anchors. Never infer or replace
contract literals. If the contract is absent, say so; use the exact available
runtime convention and do not claim validation against an unknown contract.

## Workflow

1. Inventory image/meta/resources and contract. Record source hashes, dimensions,
   color mode, and task restrictions. Distinguish actual supplied facts from
   operator choices. Save an honest partial runtime `result.json` early at the
   exact required output path, retaining the real contract unchanged and adding
   a root mirror only if the task requires one. Carry the actual `case_id` and
   supplied `output_contract` into the local invocation so they survive partial
   failures too; conflicting envelope/normalized IDs must stop processing.
2. Map actual meta to the local adapter in `ADAPTER.md`. The runtime Agent must
   cite the source file/field or image pixels for every normalized plot ROI,
   tick anchor, axis type, label, series name/color/type, bar baseline and
   exclusion. Review the image: confirm plot bounds, tick positions, data-color
   match, legend identity and whether series are separable. Do not automatically
   remove chart furniture unless a cited ROI/meta/pixel decision supports it.
3. If the actual image/meta lacks a required scale, ROI, series mapping, bar
   baseline, or trustworthy separation evidence, do not make it up. Create a
   clearly labeled partial result and report what is missing. `height` y-axis
   mode is valid only when the task/meta explicitly defines a coordinate-height
   proportion and its endpoint values.
4. For a supported case, run exactly:

   ```text
   PYTHONDONTWRITEBYTECODE=1 python -u -B digitize.py <image> <normalized-meta.json> <empty-runtime-output-dir>
   ```

   On Windows set the environment prefix in PowerShell equivalently before
   invoking Python. If `/app/output` already contains an early checkpoint or
   other files, run `digitize.py` into a fresh empty directory such as
   `/app/work/digitize_out` (never stall on the empty-directory check), then
   promote verified `data.csv`, `figure.svg`, `preview.png`, and the
   contract-aligned `result.json` into `/app/output`. Never point the output
   into this submission package or at an input file. Pillow, numpy and
   matplotlib must already be installed; never install packages automatically or
   access the network.
5. Inspect `data.csv`, `figure.svg`, runtime `result.json` and the rendered
   `preview.png`. Confirm series names/colors, units/axis direction, visible
   curve/bar count, discontinuities, legend and labels, uncertainty and
   exclusions. SVG must contain selectable native `<text>` and vector data
   objects, not an embedded source image. Human visual review is a distinct
   check; the script cannot assert that it occurred.
6. Translate the runtime report into the actual `output_contract` without
   changing its required field names, types or status literals. Keep evidence
   (input hashes, anchor mappings, calibration residuals, pixel coordinates,
   pixel uncertainty, ambiguous/unobserved regions, checks and artifact paths)
   traceable. Rerun checks and update the true runtime `result.json`; do not
   place a pre-made result in the Skill package.

## Method and scientific boundary

`digitize.py` performs explicit RGB nearest-color matching inside an inclusive
pixel ROI, per-column centerline recovery for simple lines, and connected
filled-component recovery for baseline-connected vertical bars. It fits pixel
anchors by least squares (linear values or log10 values), checks monotonicity
and anchor residuals, inverts image y coordinates, and reports conservative
pixel uncertainty. Missing columns/ambiguous runs are not bridged. No OCR,
curve smoothing, interpolation, synthetic measurement, or recovery of hidden
marks occurs. Its CSV is an estimate sampled from raster pixels, not the lost
source table. Height mode uses only declared coordinate-frame endpoint values.

A global RGB tolerance is not a substitute for careful input review: anti-alias,
transparency, grid/color collisions, legends inside the plot, overlapping
series, compression, gradients, thick or dashed lines may cause omitted pixels
or false matches. Check per-series evidence and the raster preview. If separation
is not reliable, report `partial`, do not silently alter colors/tolerances or
merge series. Bar components with uncertain/touching geometry remain ambiguous.

## Validation

The executable tests use only synthetic raster pixels created in a temporary
`_scratch/` directory; they are not answer fixtures and never enter the package.
Run:

```text
PYTHONDONTWRITEBYTECODE=1 python -u -B tests/test_digitize.py
PYTHONDONTWRITEBYTECODE=1 python -u -B digitize.py <image> <normalized-meta.json> <empty-output-dir>
PYTHONDONTWRITEBYTECODE=1 python -u -B _tools/preflight_pkg.py challenges/21_graphics_c429b75d --no-github
```

Pass only checks actually run. Report image preview review separately from
programmatic preflight. The runtime result identifies its schema as
`digitize-runtime/1` and marks official contract status `unmapped` until a
runtime Agent checks the real contract.

## Failure modes

| Symptom | Cause | Action |
|---|---|---|
| Unknown meta layout | Official fields have not been mapped | Read actual materials and contract; write a provenance-backed adapter outside the package. If ambiguous, partial. |
| Calibration rejected | Too few anchors, nonmonotonic axes or inconsistent ticks | Verify pixel coordinates/units against the image and supplied metadata; never invent tick values. |
| No trace / too few pixels | Wrong color, tolerance, ROI, anti-aliasing or low resolution | Inspect source color/ROI evidence; adjust only with explicit basis or report unresolved. |
| Gaps, ambiguity, abrupt jump | Occlusion, crossings, broad stroke, overlap | Preserve separate segments, list pixel spans, don't interpolate or assign a color by guess. |
| Bars missing | Baseline unsupported, touching/stacked marks, low height or wrong fill color | Verify declared baseline and visible components; report uncertain bars, do not infer hidden count. |
| SVG fails native vector/text check | Export environment or unexpected artist | Inspect XML; require text nodes and vector series paths/rectangles; never embed the original raster as a shortcut. |
| Runtime outputs missing or contract mismatch | Output directory/contract assumptions differ | Read actual task and adapt output placement/keys; retain exact contract and rerun validation. |

When time is short: (1) preserve contract and truthful partial result; (2) deliver
verified CSV/SVG only where supported; (3) omit unsupported estimates, never
invent values, checks or completed status.
