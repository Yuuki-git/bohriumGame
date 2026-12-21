# Metadata Interface: Flexible Ingestion & `digitize-input/1` Override

`digitize.py` supports two complementary metadata layouts through the same CLI:

```text
PYTHONDONTWRITEBYTECODE=1 python -u -B digitize.py <PNG/JPG> <meta.json> <output_dir>
```

## 1. Direct Flexible `meta.json` (Default)

Plain organizer `meta.json` files work directly without `schema`, `provenance`,
or pixel `plot` coordinates. Unrecognized extra keys are safely ignored and
listed in `result.json["ignored_keys"]`.

Example plain organizer input:

```json
{
  "title": "Sample Response Curves",
  "chart_type": "line",
  "x_axis": {
    "label": "Time (s)",
    "scale": "linear",
    "range": [0, 10],
    "ticks": [0, 2, 4, 6, 8, 10]
  },
  "y_axis": {
    "label": "Signal (mV)",
    "scale": "linear",
    "range": [0, 100],
    "ticks": [0, 20, 40, 60, 80, 100]
  },
  "series": [
    {"name": "Control", "color": "blue"},
    {"name": "Treated", "color": "#d62728"}
  ]
}
```

### Supported field aliases

- **Chart type**: `chart_type`, `plot_type`, `type`, `kind`, `chart_kind`, `figure_type`
  - Line: `line`, `lines`, `line_chart`, `curve`, `curves`, `xy`, `折线图`, `曲线图`
  - Bar: `bar`, `bars`, `bar_chart`, `vertical_bar`, `column`, `columns`, `竖棒图`, `柱状图`
- **Plot ROI (optional)**: `plot`, `plot_box`, `plot_bbox`, `plot_rect`, `plot_area`, `axes_box`, `bbox`, `roi`
  - Accepts `[left, top, right, bottom]`, `{"left","top","right","bottom"}`, `{"x0","y0","x1","y1"}`, or `{"x","y","width","height"}`.
  - When omitted, `digitize.py` auto-detects the plot frame from contiguous dark achromatic spines (both 4-spine boxed axes and 2-spine L-shaped open axes).
- **Axes**: nested `x_axis`/`xaxis`/`x`/`axes.x` and `y_axis`/`yaxis`/`y`/`axes.y`, or flat top-level keys (`x_label`/`xlabel`, `x_ticks`/`xticks`, `x_range`/`xlim`/`x_min`/`x_max`, `x_scale`/`x_type`, and corresponding `y_*` keys).
- **Y-axis scales**:
  - `linear` (default)
  - `log`, `log10`, `logarithmic`, `对数` (positive values fit in log10 space)
  - `height`, `relative`, `normalized`, `fraction`, `ratio`, `height_ratio`, `box_height_ratio`, `坐标框高度比例` (maps bottom-to-top plot box height to `height_range`/`y_range`, defaulting to `[0.0, 1.0]`).
- **Series**: `series`, `curves`, `datasets`, `traces`, `legend`, `items`, `lines`, `bars`, `data_series` (list of dicts or `{name: color}` dict).
  - Name: `name`, `label`, `id`, `series`, `legend`, `title`.
  - Color: `color`, `hex`, `rgb`, `colour`, `stroke_color`, `fill_color`, `line_color`, `bar_color` accepting `#RRGGBB`, `#RGB`, `[r, g, b]`, `rgb(...)`, matplotlib/CSS names (`tab:blue`, `navy`, `crimson`, `teal`, `gray`, `red`, `blue`, etc.), and common Chinese color names.
  - Bar baseline (optional): `baseline_pixel` or `baseline_value`; defaults to `y=0` if within linear y-range, else bottom spine.

## 2. Explicit `digitize-input/1` Override Schema

When a chart needs explicit pixel-level ROI, tick anchors, stroke tolerances,
bar baseline pixels, or legend exclusion boxes, pass `"schema": "digitize-input/1"`:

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

When an input envelope wraps `digitizer_input` alongside root `case_id` and
`output_contract`, `digitize.py` preserves `output_contract` verbatim in
`result.json` and stops if root and inner `case_id` conflict.
