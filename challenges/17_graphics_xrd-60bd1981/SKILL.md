---
name: xrd-figure-check
description: >-
  Self-check and minimally repair two-panel XRD artwork packages (figure.svg,
  figure.png, data.json, tools/svg2png.py) via fix_figure.py. Audits and repairs
  sample names, chemical formula subscripts (protecting PDF/JCPDS card numbers),
  peak 2theta values and alignment, curve-calibrated x-axis ticks, panel labels,
  6-8 pt font sizes, per-sample color consistency, layout overlaps and canvas
  overflow, and >=300 dpi PNG physical width while keeping canvas size, all
  element IDs, and curve/stick coordinates strictly unchanged.
---

# S01｜科研绘图·XRD 图稿自查与修复

## Scope and boundaries

This Skill executes deterministic pre-submission self-check and surgical repair on
two-panel XRD artwork packages (`figure.svg`, `figure.png`, `data.json`,
`tools/svg2png.py`) via the root CLI:

```sh
PYTHONDONTWRITEBYTECODE=1 python -X utf8 -B fix_figure.py <图稿包目录> <输出目录>
```

Outputs written atomically to `<输出目录>` (tolerating existing/non-empty directories):
- `figure.svg`: minimally repaired vector figure preserving canvas dimensions,
  all `<g id>`s, exact curve (`curve-a{i}`, `curve-b{i}`) and reference stick
  (`sticks-{i}`) coordinates, and exact text element count.
- `figure.png`: freshly rendered from repaired `figure.svg` at 600 dpi (>= 300 dpi)
  with valid `pHYs` DPI metadata so `pixel_width / dpi == width_cm` (8.3 cm single
  column or 17.1 cm double column).
- `issues.json`: top-level JSON array of `{"element", "problem", "fix"}` entries
  listing only genuinely detected and repaired defects (empty `[]` on clean figures;
  zero false positives).

## Workflow

### Step 1: Audit input `figure.png` and parse `data.json` + `figure.svg`
1. Parse `data.json` (`column`, `width_cm`, `panels.a/b.x_range`, `samples[i]` with
   `name`, `two_theta`, `intensity`, `peaks`, and optional `card`).
2. Inspect input `figure.png` raw `IHDR` + `pHYs` chunks (with CRC verification) for:
   - missing or non-metric `pHYs` DPI tag,
   - resolution `< 300 dpi` or non-square DPI,
   - physical width `pixel_width / dpi * 2.54 != width_cm`,
   - stale/inconsistent bitmap relative to input `figure.svg`.
   Report `{"element": "figure.png", ...}` ONLY if an input PNG defect is actually present.
3. Parse `figure.svg` safely via `lxml.etree` (entities/network disabled; rejects
   `<script>`/`<foreignObject>`/`<!ENTITY>`), extract axes boxes from `<clipPath>`,
   and calibrate `two_theta <-> svg_x` for panels (a) and (b) directly from immutable
   curve vertices (`curve-a*`, `curve-b*`) with clipPath/endpoint fallback.

### Step 2: Run full 9-category audit and surgical repair
1. **Color consistency per sample `i`**: weighted majority vote + global distinctness
   across `curve-a{i}`, `curve-b{i}`, `name-{i}`, `leghandle-{i}`, `sticks-{i}`,
   `card-{i}` (and colored `legend-{i}` if applicable). Updates `stroke`/`fill` only;
   never modifies curve/stick path coordinates.
2. **Font sizes (`6–8 pt` body text)**: audits all non-subscript/non-superscript
   characters across `xtick-*`, `xlabel-*`, `ylabel-*`, `name-*`, `plabel-*`,
   `card-*`, `legend-*` strictly within `6–8 pt`, and allows matching template
   `panel-a`/`panel-b` labels in `6–10 pt` while still fixing undersized (`<6 pt`),
   oversized (`>10.5 pt`), or mismatched panel labels. Fixes out-of-range sizes to
   valid sibling/body median sizes.
3. **Panel labels & axis titles**: verifies `panel-a` is `"(a)"` and `panel-b` is
   `"(b)"`, and checks `xlabel-a/b` / `ylabel-a/b` for swapped or missing titles.
4. **Sample names, reference cards, and chemical subscripts**: compares reading-order
   text and per-character subscript masks (handling plain `<text>`, `<tspan dy>`,
   Unicode subscripts, and Matplotlib out-of-order mathtext `<tspan x y>`). Enforces
   IUPAC stoichiometric subscripts (including decimals such as `CoS1.097` and
   `LiNi0.5Mn1.5O4`, parentheses `(NH4)2SO4`, hydrates `CuSO4·5H2O`, prefixes
   `g-C3N4`/`α-Fe2O3`/`1T-MoS2`) while strictly protecting `PDF#...`/`JCPDS` card
   numbers, temperatures, and sample numbering series (`S1/S2`, `N1/N2`, `P25`, `ZIF-8`).
   Rewrites subscripted elements in reading order with PyMuPDF-measured advance widths
   so left/center/right alignment renders accurately in both SVG and PNG.
5. **Peak 2θ labels (`plabel-{i}-{j}`)**: verifies 1-decimal text against
   `data.json["samples"][i-1]["peaks"][j-1]` and peak-top alignment against calibrated
   curve peak coordinates.
6. **X-axis ticks (`xtick-a{k}`, `xtick-b{k}`)**: verifies every tick label against
   curve-calibrated true `two_theta` at the sibling tick mark `x`.
7. **Layout overlaps & canvas bounds**: measures exact 288-dpi tight glyph ink masks
   (with `stroke-linejoin="round"` and clipped obstacle masks) in a single tiled-sheet
   PyMuPDF pass plus exact segment-vs-rect intersection checks. Detects and minimally
   relocates text overlapping curves/sticks/legend handles, text-text overlaps, or
   text exceeding canvas bounds, updating rotation pivots and mathtext transforms.

### Step 3: Verify invariants and export `figure.png`
1. Assert canvas `width`/`height`/`viewBox`, full element ID set, every `curve-*`
   and `sticks-*` path `d`/transform, and semantic text group list are unchanged.
2. Export `<out_dir>/figure.png` at 600 dpi via `<pkg_dir>/tools/svg2png.py` (without
   `-I`, preserving container `PYTHONPATH`; exact PyMuPDF fallback if absent).
3. Verify exported PNG `pHYs` DPI >= 300 and source `<pkg_dir>` SHA-256 unchanged.

## Validation

Run the full synthetic v2 test suite (zero bytecode, temp-only):

```sh
PYTHONDONTWRITEBYTECODE=1 python -X utf8 -u -B tests/test_xrd_v2.py
```

And verify on any real artwork package that a second run on the repaired output
produces `issues.json == []` (idempotency / zero false positives).

## Failure modes / 降级

| Condition | Action |
|---|---|
| `tools/svg2png.py` absent or nonzero exit | Falls back directly to identical PyMuPDF `stroke-linejoin="round"` + `set_dpi(600, 600)` renderer and validates resulting PNG chunks/DPI. |
| Matplotlib curve path simplified (`len(svg_pts) != len(two_theta)`) | Degrades automatically from Tier-1 vertex fit to Tier-2 `<clipPath>` + `x_range` (peak cross-checked) and Tier-3 curve endpoint regression. |
| `<out_dir>` already exists or contains unrelated files | Safely allowed; atomically writes only `figure.svg`, `figure.png`, and `issues.json`. |
| Invariant violation (canvas/ID/curve-stick mutation) | Aborts immediately with `RuntimeError` before publishing broken outputs. |
| Non-formula codes (`P25`, `ZIF-8`, `NCM811`, `S1/S2`, `PDF#71-2194`) | Strictly protected from subscripting via IUPAC multi-element parsing, card-span protection, and cross-sample numbering series detection. |
