# Local normalization adapter: `digitize-input/1`

This is a small, versioned **local adapter**, not an official platform schema. The challenge guide says the runtime supplies PNG/JPG + `meta.json`, but this workspace has no actual `case.json`, `task.md`, test image, meta, or `output_contract`. A runtime Agent must read the actual case/task/all files/resources and exact contract before normalizing; never infer the official field names from this adapter.

## Synthetic/placeholders-only normalized input

The JSON below is a **synthetic illustration with placeholder coordinates,
labels, case ID and source paths**, not an official case or verified field
mapping. Replace every placeholder with actual runtime evidence before use.

```json
{
  "schema": "digitize-input/1",
  "case_id": "actual-runtime-case-id",
  "plot": [40, 20, 440, 280],
  "x_axis": {"type":"linear", "label":"time", "ticks":[{"pixel":40,"value":0,"label":"0"},{"pixel":440,"value":10,"label":"10"}]},
  "y_axis": {"type":"linear", "label":"signal", "ticks":[{"pixel":280,"value":0,"label":"0"},{"pixel":20,"value":1,"label":"1"}]},
  "series": [{"name":"A", "color":"#d62728", "type":"line"}],
  "provenance": {"mapping":{"plot":"meta.plot_rect", "x_axis":"meta.x_ticks", "y_axis":"meta.y_ticks", "series":"meta.series"}}
}
```

When supplied by the real runtime, retain `output_contract` unchanged at the
normalized JSON root; never invent one when it is unavailable. An optional
wrapper may hold the local object under `digitizer_input`, with the exact real
`case_id` and `output_contract` at the wrapper root. The core preserves that
contract structure and ID even when pixel/calibration processing returns
partial, and rejects conflicting wrapper/local IDs. Preservation is not
contract interpretation: the runtime Agent must still validate all actual
required fields/status literals before claiming official completion.

Coordinates are integer `(left, top, right, bottom)`, absolute image pixels, inclusive, origin top-left; each tick's `pixel` is the corresponding absolute x- or y-coordinate. Axis types: `linear`, `log` (y only, values fit in log10-space), or `height` (y only, `height_range: [bottom_value, top_value]` and optional display `ticks`). For `height`, only coordinate-frame endpoints determine values. Do not convert a plotted value into this mode without direct task/meta support.

Series use explicit RGB color and `line` or vertical `bar`. Optional fields: `tolerance_rgb` (default 65), `sample_step_px` (1), `max_run_px` (12), `max_jump_px` (18), `stroke_width_px` (1.5), `baseline_pixel`, and `baseline: {"source":"..."}` for bars; bar controls `baseline_tolerance_px` (2), `min_height_px` (3), `min_width_px` (3), `flatness_px` (2). `inset_px` defaults 1. `exclusions` are explicit image-coordinate boxes with a reason and source anchor. The runtime Agent should include input file names/anchors, decisions, unresolved regions, units, and any task-specific styles in provenance/notes rather than inventing them. The script rejects under-specified provenance.

This nearest-color pixel core is deliberately conservative: a line yields one centerline estimate for each uniquely assigned, contiguous image column (optionally subsampled); gaps/abrupt jumps are separate segments and never interpolated. A bar requires a contiguous color component meeting its declared baseline; only visible components are counted. Color ties, overlapping curves, text/intersections, uncertain ROI, touching bars, missing scales and nonseparable pixels are partial/omitted, not guessed. If these assumptions do not fit the actual case, use an explicitly reviewed alternative mapping/method or return honest partial; don't add ROI/exclusions unsupported by image/meta evidence.

Invocation remains `python digitize.py <PNG/JPG> <normalized-meta.json> <empty-runtime-output-dir>`. It writes runtime `data.csv`, editable-text/native-vector `figure.svg`, a PNG preview for human inspection, and actual `result.json` with hashes, pixel evidence, calibration fit/residual, uncertainty, missing information and checks. Outputs go outside this package; never submit generated case outputs as skill assets. Current official result/output contract is unknown locally. The runtime Agent must map this result to the actual contract, preserve its literal schema/status enum, include required keys, and validate generated artifacts against it. Do not claim official compatibility until actually checked.
