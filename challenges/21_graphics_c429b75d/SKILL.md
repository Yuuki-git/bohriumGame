---
name: curve-image-digitization
description: >
  Recover numeric line-curve, vertical-stick, or vertical-bar data (data.csv)
  and redraw an editable native-vector SVG (figure.svg) from 2D scientific
  PNG/JPG chart images and coordinate metadata (meta.json). Implements the
  official S05 flat meta.json contract (x_ticks, y_ticks including empty [] for
  [0, 1] box-height ratio, linear/log y_scale, xlabel/ylabel/title, per-series
  kind "line"|"sticks"|"bar"), automatic spine/tick-mark calibration, in-plot
  legend masking, JPEG-4:2:0-aware color matching, and upright data-coordinate
  vector SVG redraw.
---

# S05 | Curve Image Digitization and Editable Vector Redraw

## Purpose and scientific boundary

`digitize.py` recovers visible 2D numeric traces (`line`, `sticks`, or `bar`) from
a raster chart image (`PNG` or `JPG`) paired with coordinate metadata (`meta.json`),
writing directly to `<output_dir>`:

1. `data.csv` — UTF-8 CSV with fixed header `series,x,y`, sorted ascending by `x`
   per series, finite values only.
2. `figure.svg` — editable native `<text>` elements (axes labels, ticks, optional
   title, and series legend) and same-color real vector primitives (`<path>` /
   `<rect>`) plotted in upright data coordinates with **zero** embedded `<image>`
   or `<foreignObject>` elements.
3. `result.json` — calibration provenance, detected plot/legend regions, per-series
   diagnostics, pixel-interval uncertainty, and verification checks (`preview.png`
   is only written when `--preview` is explicitly passed).

Recovered values are pixel-level visual estimates, not original experimental raw
tables. Wide occluded gaps remain unfabricated.

## Official S05 `meta.json` contract and ingestion

`digitize.py` natively supports the official flat S05 `meta.json` layout as well
as nested organizer aliases and the explicit `digitize-input/1` override schema
(see `ADAPTER.md`):

```json
{
  "x_ticks": [0, 40, 80, 120, 160],
  "y_ticks": [2.5, 3.0, 3.5, 4.0],
  "y_scale": "linear",
  "xlabel": "Specific capacity (mAh g⁻¹)",
  "ylabel": "Voltage (V)",
  "title": "Optional title",
  "series": [
    {"name": "0.1 C", "color": "#1f77b4", "kind": "line"},
    {"name": "1 C", "color": "#ff7f0e", "kind": "line"}
  ]
}
```

Key contract semantics handled automatically:
- **Axis calibration with margins**: detects 4-spine boxed, 2-spine L-shaped, or
  gray-panel plot frames, then locates outward (or fallback inward) major tick
  marks along the bottom and left spines (separating major ticks from log10 minor
  ticks) to fit exact pixel-to-value calibration even under Matplotlib default 5%
  or asymmetric axis margins. Falls back to spine endpoints only if tick marks are
  absent.
- **`y_ticks: []` (empty list)**: maps coordinate-box height linearly from bottom
  spine `0.0` to top spine `1.0` without inventing fake y-tick labels in `figure.svg`.
- **`y_scale` (`"linear"` | `"log"`)**: fits `log10` space for logarithmic axes
  and renders logarithmic scales in `figure.svg` with native tick labels.
- **Per-series `kind` (`"line"` | `"sticks"` | `"bar"`)**:
  - `"line"`: JPEG-4:2:0-aware hue-plane + alpha-blend color matcher with subpixel
    $\alpha^2$-weighted multi-branch trajectory tracking (supports crossing curves,
    dashed lines, markers, steep cliffs, and multi-branch loops).
  - `"sticks"` (`stick`/`stem`/`stems`/`vlines`): extracts one `(x, y)` peak row
    per vertical stick using ink-weighted subpixel `x`-centroid and subpixel
    top-edge `y` (or marker-head centroid for `stem` charts), redrawn as crisp
    vertical vector sticks from baseline to `(x, y)`.
  - `"bar"`: extracts filled rectangular vertical bars anchored to baseline.
- **Automatic in-plot legend masking**: detects framed and frameless in-plot
  legends (multi-series vertical/horizontal or single-series) and masks legend
  handles and text before digitization without removing real curves or sticks.
- **Flat labels**: reads `xlabel`, `ylabel`, optional `title`, and Unicode glyphs
  (e.g., `mAh g⁻¹`, CJK text) with `parse_math=False` and `svg.fonttype='none'`.

## Workflow

### Step 1: Execute the 3-argument CLI directly

```sh
PYTHONDONTWRITEBYTECODE=1 python -X utf8 -u -B digitize.py <image.png|jpg> <meta.json> <output_dir>
```

On Windows PowerShell:

```powershell
$env:PYTHONDONTWRITEBYTECODE="1"; python -X utf8 -u -B digitize.py <image.png|jpg> <meta.json> <output_dir>
```

Pass `--preview` only if a raster QA preview (`preview.png`) is explicitly wanted.

### Step 2: Inspect calibration and outputs

Verify `<output_dir>/data.csv`, `<output_dir>/figure.svg`, and `<output_dir>/result.json`:
1. `calibration.x.calibration_source` and `calibration.y.calibration_source`
   (`tick_mark_detection`, `box_height_ratio`, `explicit_range`, or `spine_endpoint_fallback`)
   and `calibration.y.pixel_direction == "decreases_with_pixel"`.
2. `auto_legend_boxes` and per-series `rows`, `segments` / `sticks_recovered` /
   `bars_recovered`, and `issues`.
3. `figure.svg` XML validity, upright data-coordinate `<path>` geometry, exact
   declared series hex colors, native `<text>` labels/ticks/legend, and zero
   `<image>` tags.

### Step 3: Override only when needed

For borderless white-background charts or custom pixel exclusions, supply an
explicit `digitize-input/1` JSON (documented in `ADAPTER.md`) outside the skill
package and re-run `digitize.py`.

## Validation

Run the full synthetic benchmark and regression test suite without generating bytecode:

```sh
PYTHONDONTWRITEBYTECODE=1 python -u -B tests/test_digitize.py
```

Automated verification checks recorded in `result.json["verification"]`:
- `svg_parse`, `svg_native_text`, `svg_no_raster`, `svg_data_count`
- `csv_header` (`series,x,y`), `finite_data`, `all_series_have_data`, `has_data`
- `inputs_unchanged` (input SHA-256 verification)

## Failure modes

| Symptom | Cause | Action |
|---|---|---|
| `Could not auto-detect plot bounding box` | Borderless white-background chart with no spines or gray panel | Supply explicit `plot` ROI in an adapted `digitize-input/1` metadata file. |
| `Missing x_axis/y_axis calibration` | Neither ticks nor numeric range supplied (and `y_ticks` is not `[]`) | Provide valid `x_ticks`/`y_ticks` or axis range; never fabricate scales. |
| Series recovers `0` rows | Declared color absent or extreme compression mismatch | Inspect `series[].candidate_pixels` and supply accurate hex color or explicit `tolerance_rgb`. |
| Legend overlap on dense plot | Curve intersects an unusual legend layout | Add explicit `exclusions` rectangle in adapted metadata and re-run. |
| Non-zero exit (`rc=2`) | Invalid CLI path, unsupported image format, or zero recovered data | Inspect `result.json["missing_information"]` and fix input arguments. |
