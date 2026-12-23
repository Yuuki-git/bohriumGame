# S04 Official Contract & Legacy `s04/v1` Reference

## 1. Confirmed Official S04 Direct CLI Contract (Topic #229)

Harbor locates the shallowest `make_plot.py` (at package root) and runs:

```sh
python -X utf8 make_plot.py <raw.csv> <design.json> <out_dir>
```

### Official `design.json` schema

```json
{
  "columns": {
    "group": "treatment",
    "unit": "mouse",
    "technical": "well",
    "value": "IL6_pg_mL"
  },
  "groups": ["Vehicle", "LPS", "LPS + Dex"],
  "paired": false,
  "error_bar": "SEM",
  "scale": "linear",
  "y_label": "Serum IL-6 (pg/mL)",
  "unit_name": "mice",
  "width_cm": 8.3
}
```

- `columns.technical`: column name string or `null` (no technical replicates).
- `groups`: ordered list of target groups to plot; rows not belonging to `groups` (after whitespace stripping) are excluded.
- `paired`: `false` (biological `unit` IDs unique within each group) or `true` (technical replicates aggregated per `(group, unit)` first; any biological unit missing any target group is excluded from all groups).
- `error_bar`: `SD` (`ddof=1`), `SEM` (`SD / sqrt(n)`), or `CI95` (two-sided 95% Student-t CI with `df = n - 1`).
- `scale`: `linear` or `log` (`log10`-transform positive raw values first, aggregate and summarize in `log10` space, back-transform `10**x` onto a logarithmic y-axis; values `<= 0` excluded without pseudocounts).
- `y_label`: exact y-axis title string.
- `unit_name`: biological unit noun reported in `caption.txt`.
- `width_cm`: exact SVG width (`±0.05 cm`); SVG height must be `<= 8.0 cm`.

### Official output requirements (`<out_dir>`)

- `figure.svg`: `svg.fonttype='none'` (native `<text>`), `Arial` sans-serif, `6–8 pt` across all text nodes, zero text overlap and zero out-of-bounds clipping, width `width_cm ± 0.05 cm`, height `<= 8.0 cm`, plain parseable numeric y-ticks, per-group `n = <integer>`, and required `gid` prefixes `pts`, `mean`, `err` (on both bar collections and caplines), and `pair` (for paired plots).
- `figure.png`: `600 dpi` PNG from the same figure canvas.
- `caption.txt`: English text naming ONLY the single error-bar type used, `unit_name` and per-group `n`, `technical` when `columns.technical` is non-null, and `geometric` when `scale == "log"`.
- `<out_dir>` may already exist and contain unrelated files; unrelated files are preserved and owned files are atomically replaced.

## 2. Backward Compatibility (`s04/v1`, `s04-adapter/v1`)

`stat_core.py` also retains compatibility with explicit `interface: "s04/v1"` designs and hash-bound sibling `<design.json>.adapter.json` (`interface: "s04-adapter/v1"`) files. When `interface` is omitted, `normalize_organizer_design` directly ingests the official `design.json` schema and common column aliases without requiring any sidecar files.
