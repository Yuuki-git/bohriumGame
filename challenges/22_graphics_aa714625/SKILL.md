---
name: artwork-export-preflight
description: >-
  Export an existing Python/matplotlib make_figure() to specification-compliant
  TIFF, PDF or EPS and verify the real generated file on disk. Supports flexible
  requirement JSON aliases, exact physical sizing, DPI, RGB/CMYK/Grayscale color
  modes, lossless TIFF compression, TrueType font embedding, vector-preserving
  alpha flattening, minimum stroke/font remediation, edge-clipping control, and
  truthful preflight.json/result.json reporting. Not for inventing scientific
  data, upscaling raster detail, or claiming untested external app compatibility.
---

# S06 | Scientific Artwork Standard Export and Real-File Preflight

## Purpose and scientific boundary

This Skill guides an AI agent to export an existing Python/matplotlib plotting
script (`make_figure() -> matplotlib.figure.Figure`) to a publication-ready
`TIFF`, `PDF`, or `EPS` file according to a JSON specification (`req.json`), and
then independently probe the **actual bytes on disk** to produce:

1. `<file_name>` — exported artwork matching the requested filename and format.
2. `preflight.json` — real measured technical checks (`required`, `measured`, `pass`, `status`, `method` per check) plus top-level `all_pass` (strict AND of all technical checks) and `failed_checks`.
3. `result.json` — execution status (`status`, `case_status`, `parse_status`, `all_pass`, `outputs`, `artifacts`, `verification`), preserving any supplied `output_contract`.

Scientific content, data series, and panel hierarchy come exclusively from the
provided `make_figure()` script. No data is fabricated, input files are never
modified, low-resolution embedded bitmaps are never falsely upscaled, and
`preflight.json` never copies `required` values as `measured`.

## Flexible specification ingestion

`artwork_common.py` normalizes realistic publisher/organizer `req.json` schemas
without failing on extra metadata fields (unrecognized top-level keys are safely
recorded in `ignored_keys`):

- **File & format**: `file_name`/`filename`/`output_file`/`name` and
  `format`/`file_format`/`output_format` (`TIFF`/`TIF`, `PDF`, `EPS`). Extension
  and explicit format must agree; unsafe path characters are rejected.
- **Physical size**: `width_mm`/`height_mm`, `width_cm`/`height_cm`,
  `width_in`/`height_in`, `size_mm`/`size_cm`/`size_in`, nested `size`/`dimensions`
  (`{width, height, unit}`), or flat `width` + `height` + `unit` (`mm`/`cm`/`in`/`pt`).
- **Resolution**: `dpi`/`resolution`/`resolution_dpi`/`min_dpi`/`ppi` (optional
  for vector PDF/EPS; defaults to 300 DPI internally when unconstrained).
- **Color mode**: `color_mode`/`color_space`/`colorspace`/`colour_mode`
  (`RGB`, `RGBA`, `CMYK` for TIFF; `RGB` or `Grayscale`/`L` for PDF/EPS).
- **Compression**: `compression`/`tiff_compression` (`lzw`, `deflate`/`zip`,
  `packbits`, `none`/`uncompressed`; no implicit lossy JPEG).
- **Fonts**: `font`/`fonts`/`font_family`/`embed_fonts`/`font_type` (`42`
  TrueType or `3`), `min_font_size_pt`, `vector_text`/`editable_text`.
- **Transparency**: `transparency`/`transparent`/`allow_transparency`/`flatten_transparency`
  (`preserve`, `allow`, or `flatten`/`opaque`).
- **Stroke, vector & size limits**: `min_line_width_pt`/`min_linewidth_pt`/`line_width`,
  `preserve_vector`/`vector`, `max_file_size_mb`/`max_size_mb`/`max_file_size_bytes`/`file_size`.

## Workflow

### Step 1: Read inputs and inspect the plotting script

Inspect `req.json`, `plot.py`, and any `/input/case.json` or `/input/task.md`:
- Verify `plot.py` defines a synchronous `make_figure()` callable with no
  required arguments and returning a `matplotlib.figure.Figure`.
- Check for forbidden OS/network/write primitives (also enforced automatically
  by `export_artwork.py`'s AST gate before executing in an isolated `-I -B` worker).
- Note any special `output_contract` requirements; never edit input files.

### Step 2: Run `export_artwork.py` directly on the 3-argument CLI

Invoke the exporter directly with the specification JSON, plotting script, and
output directory (existing or non-empty output directories are supported safely;
unrelated files are preserved, and temporary QA renders live in an auto-cleaned
temp directory so `<output_dir>` contains only clean deliverables):

```sh
PYTHONDONTWRITEBYTECODE=1 python -u -B /path/to/skill/export_artwork.py <req.json> <plot.py> <output_dir>
```

On Windows PowerShell:

```powershell
$env:PYTHONDONTWRITEBYTECODE="1"; python -u -B export_artwork.py <req.json> <plot.py> <output_dir>
```

Optional flags:
- `--contract <case.json> --result-map <map.json>`: bind and validate `result.json` against an explicit platform JSON Schema when supplied.
- `--keep-qa`: keep rendered PNG previews under `<output_dir>/.qa/` for manual visual inspection.

### Step 3: Automatic export remediation inside `export_worker.py`

Before saving, the isolated worker applies spec-driven technical remediations
without altering scientific data:
1. **Exact physical dimensions**: sets exact `fig.set_size_inches(...)` (pixel-aligned
   for TIFF, exact millimeter-to-inch for PDF/EPS) and never uses `bbox_inches='tight'`.
2. **Fonts & typography**: configures `pdf.fonttype` / `ps.fonttype` (default `42`
   TrueType), applies requested font family, and lifts text below `min_font_size_pt`.
3. **Line-width floor**: lifts positive stroked artist widths (lines, spines,
   ticks, gridlines, stroked patches/collections) to `>= min_line_width_pt` while
   leaving borderless filled patches untouched.
4. **Vector-preserving alpha flattening**: when transparency is disallowed
   (`flatten`/`opaque` or EPS), composites semi-transparent artist RGBA colors
   against the opaque background into solid RGB vectors so PDF/EPS preserve 100%
   vector primitives with zero transparency objects.
5. **Color-mode export**: converts TIFF accurately to `RGB`/`RGBA`/`CMYK`/`L`
   with requested lossless compression (`LZW`/`DEFLATE`/`PackBits`/`none`), and
   converts PDF/EPS artists cleanly to grayscale when `Grayscale`/`L` is required.
6. **Edge-clipping control**: measures Agg text bounding boxes on the exact
   physical canvas; if any label overhangs the canvas edge, refits layout/subplot
   margins while preserving exact physical figure dimensions.

### Step 4: Real-file probing and independent verification

`export_artwork.py` immediately re-opens the written `<file_name>` from disk and
measures every real technical attribute:
- **TIFF**: `file_probe.py` IFD tags + Pillow full-pixel decode (`mode`,
  `X/YResolution`, `ResolutionUnit`, `Compression` tag 259, alpha extrema).
- **PDF**: `file_probe.py` magic/EOF + PyMuPDF page render, MediaBox dimensions,
  embedded image effective DPI, content-stream color operators, stream filters,
  `extract_font()` embedded font program bytes, selectable text & span sizes,
  `get_drawings()` vector count and stroked path widths, and ExtGState/SMask scan.
- **EPS**: `file_probe.py` DSC header & `HiResBoundingBox`/`BoundingBox` + real
  PostScript parsing of `/FontName`, `/FontType`, `/sfnts`, `selectfont`,
  `setlinewidth`, `setrgbcolor`/`setgray`/`setcmykcolor`, vector drawing commands,
  and alpha-operator scan (plus Ghostscript render if installed on `PATH`).

When every technical check passes, `preflight.json` sets `"all_pass": true`,
`result.json` sets `"status": "completed"`, `"case_status": "completed"`,
`"parse_status": "ok"`, and the command exits `0`. If any real constraint fails,
`all_pass` is truthfully `false` and the command exits `2`.

## Validation

Run the independent deliverable verifier, synthetic test suite, and package
preflight check without creating bytecode:

```sh
PYTHONDONTWRITEBYTECODE=1 python -u -B verify_artwork.py <output_dir>
PYTHONDONTWRITEBYTECODE=1 python -u -B tests/test_file_probes.py
PYTHONDONTWRITEBYTECODE=1 python -u -B tests/test_synthetic.py
PYTHONDONTWRITEBYTECODE=1 python -u -B verify_package.py .
```

`verify_artwork.py <output_dir>` re-reads the exported file independently,
confirms SHA-256, byte count, format magic, and check schema consistency, and
exits `0` when all checks pass (or `2` if tampered or failed).

## Failure modes

| Symptom | Cause | Action |
|---|---|---|
| `file_size` fails (`all_pass: false`, `rc=2`) | Exported file exceeds `max_file_size_bytes` / `max_file_size_mb` | Verify whether lossless compression (`LZW`/`DEFLATE`) is enabled in `req.json`; never fake size or silently drop required DPI/data. |
| `fonts` fails on specific family | Requested desktop font (e.g. proprietary font) is not installed in container | Check `preflight.json["checks"]["fonts"]["measured"]` for actual resolved fonts; install/select an approved available family or report honest failure. |
| `edge_clipping` fails | Complex multi-panel manual axes or missing CJK/symbol glyph warnings | Inspect `outside_count` and `glyph_warnings`; adjust figure margins or font family in a scratch copy if permitted, without altering physical size. |
| `PDF/EPS CMYK` or `TIFF preserve_vector` rejected | Physically unsupported format/capability combination | Report honest `blocked` / `rc=2`; never relabel RGB PDF as CMYK or raster TIFF as vector. |
| `source_audit` rejects `plot.py` | Script imports blocked OS/network modules or writes files | Audit script manually; confirm `make_figure()` is self-contained and side-effect-free. |
| Contract schema mismatch (`--contract`) | Real platform `result.json` schema requires custom keys | Inspect the exact schema and supply an explicit `--result-map` binding every required field to measured evidence. |

When a real technical requirement genuinely cannot be met, keep `preflight.json`
honest (`all_pass: false`, exact `measured` values, `failed_checks` populated)
and never falsify measurements.
