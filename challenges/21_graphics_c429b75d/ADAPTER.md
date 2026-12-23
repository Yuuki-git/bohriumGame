# Metadata Interface: Official S05 Flat Contract & `digitize-input/1` Override

`digitize.py` accepts both the official flat S05 `meta.json` contract (plus common
nested organizer layouts) and the explicit `digitize-input/1` override schema via
the same CLI:

```text
PYTHONDONTWRITEBYTECODE=1 python -X utf8 -u -B digitize.py <PNG/JPG> <meta.json> <output_dir> [--preview]
```

## 1. Official S05 Flat `meta.json` (Default)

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

### Supported semantics and aliases

- **Ticks & scales**:
  - `x_ticks`, `y_ticks` (numeric or formatted strings such as `"10^2"`). When no
    explicit `range`/`xlim`/`ylim` is provided, `digitize.py` detects outward (or
    fallback inward) tick marks along the spines and fits exact pixel-to-value
    calibration (handling default Matplotlib 5% margins and log10 minor ticks).
  - `y_ticks: []` (empty list) explicitly maps bottom spine = `0.0` to top spine
    = `1.0` (box height ratio) with no fake y-ticks emitted in `figure.svg`.
  - `y_scale`: `"linear"` (default), `"log"` / `"log10"`, or `"height"` / `"box_height_ratio"`.
- **Labels**: `xlabel` / `x_label`, `ylabel` / `y_label`, optional `title` / `chart_title`
  (or nested `x_axis.label` / `y_axis.label`). Rendered verbatim as native `<text>`
  with `parse_math=False`.
- **Per-series `kind` / `type`**:
  - `"line"` (`curve`, `xy`, `折线`, `曲线`): continuous or dashed/marked 2D curves.
  - `"sticks"` (`stick`, `stem`, `stems`, `vlines`, `impulse`, `竖线`, `谱线`):
    vertical peak sticks measured at subpixel `x`-centroid and subpixel top edge `y`,
    redrawn as vertical vector lines from baseline to `(x, y)`.
  - `"bar"` (`bars`, `column`, `竖棒`, `柱状图`): filled vertical rectangular bars.
- **Colors**: `#RRGGBB`, `#RGB`, `[r, g, b]`, `rgb(...)`, Matplotlib/CSS names,
  and common Chinese color names. Declared hex colors are preserved verbatim in
  `figure.svg`.
- **Optional plot ROI**: `plot`, `plot_box`, `plot_bbox`, `plot_rect`, `axes_box`,
  `bbox`, `roi`. Omitting it triggers automatic 4-spine boxed, 2-spine L-shaped,
  or gray-panel plot detection.
- **Automatic in-plot legend masking**: framed and frameless in-plot legends
  (vertical, horizontal `ncol >= 2`, or single-series) are automatically detected
  and excluded from data extraction without masking real curves or sticks.

## 2. Explicit `digitize-input/1` Override Schema

When an edge-case chart requires explicit pixel ROI, tick anchors, custom RGB
tolerances, or manual `exclusions`, pass `"schema": "digitize-input/1"`:

```json
{
  "schema": "digitize-input/1",
  "case_id": "case-01",
  "plot": [40, 20, 440, 280],
  "x_axis": {
    "type": "linear",
    "label": "Time",
    "ticks": [{"pixel": 40, "value": 0, "label": "0"}, {"pixel": 440, "value": 10, "label": "10"}]
  },
  "y_axis": {
    "type": "linear",
    "label": "Signal",
    "ticks": [{"pixel": 280, "value": 0, "label": "0"}, {"pixel": 20, "value": 1, "label": "1"}]
  },
  "series": [
    {"name": "A", "color": "#d62728", "type": "line", "tolerance_rgb": 45}
  ],
  "exclusions": [
    {"box": [320, 30, 430, 80], "reason": "in-plot legend", "source": "visual pixel inspection"}
  ],
  "provenance": {
    "mapping": {
      "plot": "inspected inner spine box",
      "x_axis": "meta.x_ticks",
      "y_axis": "meta.y_ticks",
      "series": "meta.series"
    }
  }
}
```
