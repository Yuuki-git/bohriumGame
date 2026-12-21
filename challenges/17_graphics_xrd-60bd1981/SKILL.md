---
name: xrd-figure-check
description: >-
  Audit and minimally repair two-panel XRD artwork packages (figure.svg,
  figure.png, data.json, tools/svg2png.py) using fix_figure.py. Detects and
  fixes peak label errors (2theta and hkl), sample name confusions, PDF
  standard card number typos, and legend-curve color mismatches while strictly
  preserving experimental XRD curve geometry (d/points) and coordinates.
  Re-exports figure.png via tools/svg2png.py and emits issues.json and
  result.json. Not for unknown phase identification, crystal structure
  refinement, or modifying measured XRD data.
---

# S01｜XRD 双面板图稿自查与最小修复

## Scope and boundaries

This Skill audits and repairs two-panel XRD artwork packages containing
`figure.svg`, `figure.png`, `data.json`, and `tools/svg2png.py` via the
standard two-argument CLI:

```sh
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/fix_figure.py <pkg_dir> <out_dir>
```

What this Skill covers:
- **Peak labels (`peak_label`)**: wrong 2θ angle text, wrong `(hkl)` Miller
  index, or mismatched peak annotation text relative to `data.json` and the
  calibrated x-axis (`2θ <-> SVG x`).
- **Sample names (`sample_name`)**: typos, swapped curve labels, or confused
  legend names vs. `data.json`.
- **PDF / JCPDS standard card numbers (`pdf_card`)**: digit typos in
  `PDF#...` / `JCPDS ...` / standard card strings vs. `data.json`.
- **Legend-curve color correspondence (`legend_curve`)**: legend swatch
  `stroke`/`fill` (direct attribute or inline CSS `style`) disagreeing with the
  corresponding experimental curve color / `data.json`.
- **Strict curve immutability**: experimental XRD curve `<path d="...">` and
  `<polyline points="...">`, element coordinates (`x`, `y`, `dx`, `dy`),
  `transform`, and `viewBox` are NEVER modified and are SHA-256 verified before
  and after repair.

What this Skill explicitly does **not** do:
- Identify unknown crystalline phases, refine crystal structures, or generate
  new materials-science claims.
- Modify measured XRD intensities, peak coordinates, curve paths, or axis
  geometry to hide a label discrepancy.
- Reconstruct arbitrary non-XRD scientific figures from scratch.

## Workflow

### Step 1: Inspect runtime inputs and contract (read-only)

1. List `<pkg_dir>` and inspect `data.json`, `figure.svg`, `figure.png`, and
   `tools/svg2png.py`. Keep `<pkg_dir>` strictly read-only.
2. Check `/input/case.json` and `task.md` (if present in the runtime container)
   for `case_id`, exact output paths, and `output_contract` fields.
3. Confirm what schema keys `data.json` uses (for example `samples`/`curves`/
   `patterns`, `peaks`/`reflections`/`hkl_labels`, `pdf_cards`/`jcpds`/
   `standards`, `legend`/`colors`, `panels`/`panel_a`/`panel_b`). Unknown
   metadata keys are preserved in `data_summary.ignored_keys` and never block
   execution.

### Step 2: Run auto-audit and repair with `fix_figure.py`

Execute the standard 2-argument command (safe on new or existing/non-empty
`<out_dir>`):

```sh
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/fix_figure.py <pkg_dir> <out_dir>
```

What `fix_figure.py` does automatically:
1. Inventories `<pkg_dir>` with SHA-256 hashes (rejecting symlinks, path
   overlaps with `<out_dir>`, executable `<script>`/`foreignObject`, and
   malicious DTD/ENTITY declarations while accepting standard SVG DOCTYPEs).
2. Parses `figure.svg` (including ancestor `transform` chains, inline `style`,
   `<style>` rules, leaf `<text>` and `<tspan>` nodes) and calibrates the
   `2θ <-> SVG x` axis from rendered x-axis tick labels (or plot frame +
   `two_theta_range` fallback).
3. Audits all four categories (`pdf_card`, `sample_name`, `legend_curve`,
   `peak_label`) against `data.json`, leaving every correct element verbatim.
4. Applies only surgical leaf-text and explicit color edits on a deep copy,
   runs a full **reverse-diff preservation proof** (reverting recorded edits
   must reproduce the original parsed XML signature identically), re-parses the
   serialized XML, and verifies **SHA-256 equality of all geometry attributes
   and every experimental curve `<path>`/`<polyline>`**.
5. Auto-detects `<pkg_dir>/tools/svg2png.py` CLI flags (`<svg> <png>`,
   `-i/-o`, `--input/--output`, `--svg/--png`) via source inspection and
   `--help`, runs it in an isolated staging directory with
   `sys.executable -u -B -I` and `PYTHONDONTWRITEBYTECODE=1`, and validates the
   output PNG chunk structure and CRCs. Only if `tools/svg2png.py` is absent
   does it fall back to `cairosvg` / PyMuPDF (`fitz`) / `inkscape`.
6. Atomically writes `<out_dir>/figure.svg`, `<out_dir>/figure.png`,
   `<out_dir>/issues.json`, and `<out_dir>/result.json`, re-verifies all source
   hashes remained unchanged, and exits `rc=0`.

For read-only inspection without modifying or rendering figures:

```sh
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/fix_figure.py <pkg_dir> <out_dir> --audit-only
```

### Step 3: Verify outputs visually and textually

1. Read `<out_dir>/issues.json`:
   - Confirm `execution_status == "completed"` and `source_integrity == "hashes_and_file_inventory_unchanged"`.
   - Confirm `curve_integrity.verified == true` and `curve_integrity.all_curves_identical == true`.
   - Review every entry in `checks` (both `match` and `mismatch`) and every
     before/after record in `repairs` directly against `<pkg_dir>/data.json`.
   - Confirm no originally correct label, card number, or swatch color was
     falsely flagged or altered.
2. Inspect `<out_dir>/figure.svg` and view `<out_dir>/figure.png` (using an
   image viewer / multimodal inspection tool if available):
   - Check both panels (experimental XRD curves in Panel A and standard PDF
     stick/card panel in Panel B) for complete label accuracy, legend-curve
     color match, legibility, and zero unintended displacement.
   - Verify `figure.png` matches the repaired `figure.svg` (never the stale
     input `figure.png`).
3. Verify `<out_dir>/result.json`:
   - Confirm `status == "completed"`, `case_status == "completed"`,
     `parse_status == "ok"`, and that `case_id` / `output_contract` fields
     match `/input/case.json` when present. If the runtime contract requires
     additional custom keys, update `<out_dir>/result.json` atomically without
     losing verified counts or statuses.

### Step 4: Fine-grained overrides with `--audit-plan` (optional)

If an unusual SVG template uses custom element structures, non-standard peak
positioning, or requires exact JSON-Pointer-to-SVG-ID bindings that auto-audit
does not match cleanly:

1. Construct a hash-bound plan JSON (outside `<pkg_dir>` and `<out_dir>`) with
   `plan_version: 1`, `bindings` (`figure.svg`, `data.json`, `contract`,
   `task` SHA-256 digests), and `checks` entries containing `category`,
   `source_pointer`, `element_id`, `field` (`text`, `fill`, or `stroke`),
   `evidence`, and optional `number_format` (`decimals`, `prefix`, `suffix`).
2. Audit read-only first, then apply with explicit converter arguments if needed:

```sh
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/fix_figure.py <pkg_dir> <out_dir> \
  --contract /input/case.json --contract-pointer /output_contract \
  --task /input/task.md --audit-plan /tmp/plan.json \
  --apply --converter-args '["{svg}", "{png}"]'
```

## Validation

Run the full synthetic unit and end-to-end test suite (zero bytecode, temp-only):

```sh
PYTHONDONTWRITEBYTECODE=1 python -u -B tests/test_fix_figure.py
PYTHONDONTWRITEBYTECODE=1 python -u -B tests/test_repair_fields.py
PYTHONDONTWRITEBYTECODE=1 python -u -B tests/test_auto_repair_e2e.py
```

Runtime completion checklist:
- [ ] All four categories (`peak_label`, `sample_name`, `pdf_card`,
      `legend_curve`) audited against actual `data.json`.
- [ ] Every mismatch accurately repaired; every correct element untouched.
- [ ] `curve_integrity.verified == true` (zero geometry/path/coordinate edits).
- [ ] `<out_dir>/figure.png` freshly exported from repaired `figure.svg` via
      `tools/svg2png.py` and consistent with `figure.svg`.
- [ ] `<out_dir>/issues.json` accurately records every check, repair, and
      immutability proof.
- [ ] `<out_dir>/result.json` conforms to runtime `output_contract` and reports
      truthful status.
- [ ] Source directory `<pkg_dir>` SHA-256 hashes unchanged.

## Failure modes / 降级

| Condition | Action |
|---|---|
| Unrecognized key names in `data.json` | Tolerated and logged in `data_summary.ignored_keys`; if core arrays use bespoke names, inspect `data.json` and pass an explicit `--audit-plan` or minimal working-copy adapter. |
| Outlined text paths (no `<text>` elements) or ambiguous uncalibrated peak positions | Do not guess coordinates or mutate paths; inspect visually and use `--audit-plan` or report exact uncheckable elements honestly in `issues.json`. |
| `<out_dir>` already exists or has unrelated files | Safely allowed; only `figure.svg`, `figure.png`, `issues.json`, and `result.json` are atomically written via temp + `os.replace`. Source/code overlaps and symlinks remain strictly blocked. |
| `tools/svg2png.py` uses custom flags (`-i/-o`, `--input/--output`) | Auto-detected from source/`--help`; if custom flags fail, pass explicit `--converter-args '[...]'`. Never copy the stale input `figure.png`. |
| `tools/svg2png.py` is absent | Falls back to `cairosvg`, PyMuPDF (`fitz`), or `inkscape`; if all fail, exits nonzero without publishing a stale PNG. |
| Geometry or curve hash changes unexpectedly | `curve_immutability_failed` / `preservation_failed` aborts publication immediately; never publish a mutated curve. |
| Tight runtime budget (<180 s) | Run standard 2-arg `fix_figure.py` first, verify `issues.json` and curve hashes, confirm PNG export, and align `result.json` before extra cosmetic checks. |
