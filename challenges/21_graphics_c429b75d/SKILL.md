---
name: curve-image-digitization
description: >
  Recover numeric curve or vertical-bar data (data.csv) and redraw an editable
  native-vector SVG (figure.svg) from 2D scientific PNG/JPG chart images and
  coordinate metadata (meta.json). Supports direct organizer meta.json layouts
  with automatic 4-spine/2-spine plot-box detection, linear/log10/height-ratio
  y-axes, named or RGB series colors, and explicit digitize-input/1 overrides.
  Not for natural photos, scatter plots, horizontal/stacked bars, invented
  scales, or raster-embedded SVG shortcuts.
---

# S05 | Curve Image Digitization and Editable Vector Redraw

## Purpose and scientific boundary

This Skill guides an AI agent to digitize visible 2D line curves or vertical bars
from a raster chart image (`PNG` or `JPG`) paired with coordinate metadata
(`meta.json`), delivering:

1. `data.csv` — fixed header `series,x,y`, sorted ascending by `x` per series, finite values only.
2. `figure.svg` — editable native `<text>` elements and real SVG vector primitives (`<path>`/`<rect>`), with **zero** embedded `<image>` or `<foreignObject>` raster shortcuts.
3. `result.json` — execution status (`status`, `case_status`, `parse_status`), calibration report, pixel-interval uncertainty, verification checks, artifact hashes, and preserved `output_contract` when supplied.

Recovered numbers are pixel-level visual estimates from the chart image, not the
original laboratory measurement records. Missing or occluded segments remain split
rather than fabricated by interpolation.

## Supported inputs and metadata ingestion

`digitize.py` accepts **both** plain organizer `meta.json` files directly and the
explicit local `digitize-input/1` schema (documented in `ADAPTER.md`):

- **Direct flexible `meta.json` (default)**: no `schema`, `provenance`, or pixel
  `plot` ROI is required. Extra/unknown organizer keys are safely ignored and
  recorded in `result.json` under `ignored_keys`.
  - **Chart type aliases**: `chart_type`, `plot_type`, `type`, `kind`, `chart_kind`,
    `figure_type` (`line`/`curve`/`xy`/`折线图` vs `bar`/`bars`/`column`/`竖棒图`).
  - **Axis aliases**: nested `x_axis`/`xaxis`/`x`/`axes.x` and `y_axis`/`yaxis`/`y`/`axes.y`,
    or flat keys `x_label`/`xlabel`, `x_ticks`/`xticks`, `x_range`/`xlim`/`x_min`/`x_max`,
    `x_scale`/`x_type`, and corresponding `y_*` keys (`title`, `chart_title`).
  - **Y-axis scales**:
    - `linear` (default)
    - `log` / `log10` / `logarithmic` / `对数` (positive values fit in `log10` space)
    - `height` / `relative` / `normalized` / `fraction` / `ratio` / `height_ratio` /
      `box_height_ratio` / `坐标框高度比例` (maps bottom-to-top plot frame height to
      `height_range`, `y_range`, or `[0.0, 1.0]` by default)
  - **Series aliases**: `series`, `curves`, `datasets`, `traces`, `legend`, `items`,
    `lines`, `bars`, `data_series` (list of objects or `{name: color}` map).
    Per-series name keys: `name`/`label`/`id`/`series`/`title`; color keys:
    `color`/`hex`/`rgb`/`colour`/`stroke_color`/`fill_color` accepting `#RRGGBB`,
    `#RGB`, `[r, g, b]` (0–255 or 0–1 floats), `rgb(...)`, matplotlib/CSS names
    (`red`, `blue`, `green`, `orange`, `purple`, `tab:blue`, `navy`, `crimson`,
    `teal`, `gray`, etc.), and common Chinese color names.
  - **Automatic plot ROI & color calibration**: when `plot` ROI is omitted,
    `digitize.py` detects contiguous dark achromatic spines directly from the
    image (handling both 4-spine boxed axes and 2-spine L-shaped open axes while
    avoiding faint gridlines and JPEG noise). When a generic color name such as
    `"blue"` or `"red"` does not land within exact RGB tolerance of the rendered
    palette (e.g. matplotlib `tab:blue`/`tab:red`), interior dominant ink clusters
    are matched 1-to-1 in HSV+RGB space and logged in `series[].color_calibrated`.
- **Explicit `digitize-input/1` override**: when an unusual chart (borderless
  background, dense in-plot legend colliding with curves, custom bar baseline, or
  non-uniform tick positions) needs manual pixel overrides, create a normalized
  JSON outside the package with explicit `plot`, tick pixel anchors, and
  `exclusions` boxes (see `ADAPTER.md`).

## Workflow

### Step 1: Inspect runtime inputs and contract

Read the actual image, `meta.json`, and any `/input/case.json` or `/input/task.md`
before running. Confirm:
- Image format (`PNG` or `JPG`), dimensions, and chart type (line vs vertical bar).
- Supplied axis labels, ranges/ticks, y-axis scale (`linear`, `log`, or `height`),
  and series names/colors.
- Exact `case_id` and `output_contract` (if provided). Do not modify input files.

### Step 2: Run `digitize.py` directly on the 3-argument CLI

Invoke the bundled engine directly with the raw image, `meta.json`, and target
output directory (existing or non-empty output directories are supported safely;
only `data.csv`, `figure.svg`, `preview.png`, and `result.json` are written):

```sh
PYTHONDONTWRITEBYTECODE=1 python -u -B /path/to/skill/digitize.py <image.png|jpg> <meta.json> <output_dir>
```

On Windows PowerShell:

```powershell
$env:PYTHONDONTWRITEBYTECODE="1"; python -u -B digitize.py <image.png|jpg> <meta.json> <output_dir>
```

If a sibling `case.json` resides beside `meta.json`, `digitize.py` reads it
read-only to preserve `case_id` and `output_contract` when absent from `meta.json`.
Temporary Matplotlib config stays in an auto-cleaned system temp directory so
`<output_dir>` remains clean.

### Step 3: Inspect generated outputs and adapt if needed

Inspect `result.json`, `data.csv`, `figure.svg`, and `preview.png`:

1. **Plot box & calibration**: check `plot_roi_info` (`spines`, `method`) and
   `calibration.x` / `calibration.y` (`plot_endpoint_values`, `max_residual_px`,
   `pixel_direction`). Verify `y` decreases with pixel row (`top` = high value,
   `bottom` = low value).
2. **Series separation & counts**: check `series[].rows`, `series[].color`,
   `series[].color_calibrated`, `series[].segments` (or `bars_recovered`), and
   `series[].issues`. Confirm every declared series recovered plausible values.
3. **Visual check on `preview.png` and `figure.svg`**: confirm axis limits, tick
   labels, title, series colors, curve shape or bar heights, and legend match the
   source chart.
4. **Adapt only when evidence warrants**: if automatic ROI detection picked up an
   outer frame, if an in-plot legend box corrupted curve columns, or if two curves
   need tighter `tolerance_rgb` / explicit `exclusions`, write an adapted
   `digitize-input/1` JSON in a scratch directory (e.g., `/app/work/meta_adapted.json`)
   citing exact observed pixel coordinates and re-run `digitize.py` into `<output_dir>`.

### Step 4: Verify contract compliance and deliver

Confirm the final `<output_dir>` contains:
- `data.csv` with header `series,x,y`, sorted ascending by `x` within each series,
  and no `NaN`/`Inf` values.
- `figure.svg` parseable as XML with native `<text>` elements, real `<path>` or
  `<rect>` series objects (`id="data-series-..."`), and zero `<image>` tags.
- `result.json` with `"status": "completed"`, `"case_status": "completed"`,
  `"parse_status": "ok"` (or honest `"partial"` when a series is genuinely
  unrecoverable), aligned with any real platform `output_contract`.

## Validation

Run the synthetic test suite (uses only `tempfile.TemporaryDirectory()`) and
package preflight validator without generating bytecode:

```sh
PYTHONDONTWRITEBYTECODE=1 python -u -B tests/test_digitize.py
PYTHONDONTWRITEBYTECODE=1 python -u -B digitize.py <image> <meta.json> <output_dir>
```

Automated checks emitted in `result.json["verification"]`:
- `svg_parse`: `figure.svg` parses as valid XML.
- `svg_native_text`: native `<text>` nodes exist for editable labels/ticks/legend.
- `svg_no_raster`: zero `<image>` or `<foreignObject>` elements in `figure.svg`.
- `svg_data_count`: exported SVG data object count matches extracted curve segments / bars.
- `csv_header`: line 1 of `data.csv` is strictly `series,x,y`.
- `finite_data`: all recovered `(x, y)` coordinates are finite floats.
- `all_series_have_data` and `has_data`: every declared series produced rows.
- `inputs_unchanged`: SHA-256 hashes of input image and `meta.json` are unchanged.

## Failure modes

| Symptom | Cause | Action |
|---|---|---|
| `Could not auto-detect plot bounding box` | Borderless chart, low-contrast spines, or heavy cropping | Inspect image pixels to locate inner `[left, top, right, bottom]` frame and supply `plot` in an adapted metadata file. |
| `Missing x_axis/y_axis calibration` | Metadata omits both ticks and numeric range (for non-height axis) | Check `task.md` / `meta.json` for axis bounds or tick values; never invent ungrounded scales. |
| Series has `0` rows or wrong curve color | Named/hex color differs strongly from rendered JPEG/RGB pixels or tolerance too tight | Inspect `series[].candidate_pixels` and plot RGB samples; supply exact sampled hex color or adjust `tolerance_rgb` in adapted meta. |
| Curve drops columns around an in-plot legend | Legend swatch shares series color in same columns as trace | Add an explicit `exclusions` rectangle covering the legend box and re-run. |
| Missing/split bar components | Bar baseline offset, touching equal-color bars, or thin outline | Verify `baseline_value` / `baseline_pixel` and `flatness_px`; report unresolvable touching bars honestly. |
| Crossing curves create short gaps | Two series overlap within `color_margin_rgb` at crossing columns | Expected conservative behavior: keep segments separate without interpolating across occlusions; `status` still completes when all series recover data. |
| Non-zero exit code (`rc=2`) | Invalid input path, missing calibration, non-PNG/JPG image, or zero extracted rows | Read `result.json["missing_information"]`, fix input mapping or report honest `partial` status. |

Under tight time constraints: (1) run direct 3-arg `digitize.py` first; (2) verify
`data.csv`, `figure.svg`, and `result.json` exist and pass structural checks;
(3) adapt with explicit ROI/exclusions only if inspection shows a real error.
