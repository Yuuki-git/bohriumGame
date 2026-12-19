# Exporter interface and evidence contract

`export_artwork.py` accepts exactly three positional paths:

```text
PYTHONDONTWRITEBYTECODE=1 python -u -B export_artwork.py requirements.json plot.py output_dir [--contract case.json] [--result-map result-map.json]
```

The input script must define a no-argument `make_figure()` returning one `matplotlib.figure.Figure`. The exporter invokes it once in a fresh Python `-I -B` process using Agg, a temporary Matplotlib config and temporary working directory. It does not edit the source. Use an empty output directory separate from inputs. It refuses overwrite, path-like names, symlinks/junctions, unknown keys, non-finite values, unsupported settings and conflicting aliases. Exit 0 means every check passes; exit 2 means failure, blocking or not-assessable checks remain. Producing a file does not mean it passed.

## Requirement JSON

The package accepts the explicit schema below; the original JSON hash and keys are recorded. Do not silently rename ambiguous platform fields. Unknown keys or contradictory aliases fail closed.

```json
{
  "file_name": "figure.tif",
  "format": "TIFF",
  "size": {"width": 90, "height": 60, "unit": "mm"},
  "dpi": 600,
  "color_mode": "RGB",
  "compression": "LZW",
  "transparency": "opaque",
  "preserve_vector": false,
  "font": {"family": "DejaVu Sans", "embedded": false, "font_type": 42},
  "line_width": {"min_pt": 0.3},
  "file_size": {"max_bytes": 10000000}
}
```

Required: `file_name`, dimensions (either `size`/`dimensions` with width, height and unit; `width_mm` + `height_mm`; or width + height + unit), `dpi`/`resolution`/`resolution_dpi`, and `color_mode`/`color_space`/`colour_mode`. `format` may be omitted only when the extension is TIFF/PDF/EPS. Format and suffix must agree. Supported units are mm, cm, in/inch/inches. The filename must be a simple basename. Canvas dimensions max at 2,500 mm per side and 100 million native raster pixels.

Supported aliases: `font`/`fonts` or `font_family`, `embed_fonts`/`font_embedding`, `font_type`, `min_font_size_pt`; `line_width: {min_pt}` or `min_linewidth_pt`/`line_width_min_pt`; `max_file_size_bytes`, `max_file_size_mb`, `file_size: {min_bytes,max_bytes}`, `min_image_dpi`, `transparency`/`transparent`, `vector`/`preserve_vector`, `layout`, `background`, `icc_profile`. File-size units are bytes; MB is decimal. Font family must be an exact string. `min_linewidth_pt` raises Figure artist widths below the floor and checks vector PDF/EPS strokes from the file. TIFF can only measure artist widths that generated its pixels; TIFF has no vector stroke-width metadata.

`color_mode` accepts RGB, RGBA, CMYK or L (grayscale). PDF/EPS support RGB and grayscale only; CMYK/RGBA vector output is refused rather than relabeled. TIFF CMYK uses Pillow conversion, optionally with an ICC file; this is not a print proof. Compression accepts NONE/RAW/UNCOMPRESSED, LZW, DEFLATE/ZIP or PACKBITS. Lossy JPEG is unsupported. TIFF compression is read from IFD; PDF filters and EPS text are checked separately. Unsupported compression requirements cannot pass.

Transparency is `preserve`, `flatten`/`opaque`, or omitted. EPS cannot preserve alpha. TIFF alpha preservation requires RGBA. PDF transparency is measured from actual graphics state, soft-mask and transparency-group objects. A pass indicates the relevant output resources were found (or not), not that every viewer renders them identically.

## Output and real result contract

The output directory receives `<file_name>`, `preflight.json`, `result.json`, and `.qa/` previews. The package contains no runtime artifacts. Checks contain `required`, `measured`, `pass`, `status` and method; `all_pass` is strict AND. Measurements include signatures, TIFF IFD/pixels, PDF MediaBox/content/resources/font programs/drawings via PyMuPDF, EPS DSC/operators, bytes and SHA-256. Pillow actually decodes TIFF pixels; PyMuPDF reopens and renders PDF. EPS receives structural parsing only and is marked unreadable/unrendered until a PostScript interpreter is used. No outside-editor compatibility is claimed.

No official platform `output_contract` or `result.json` schema is bundled. If the actual case provides a JSON Schema (directly, `result_schema`, or `output_contract.result_schema`/`result_json_schema`), pass it as `--contract` and make an explicit map for every required output field:

```json
[
  {"target":"/status", "source":"derived.case_status"},
  {"target":"/artifact_name", "source":"report.artifact.file_name"},
  {"target":"/sha256", "source":"report.artifact.sha256"}
]
```

JSON Pointer targets must match the real schema. Sources: `case.<dot.path>` (from actual case JSON), `report.<dot.path>` (measured report), `evidence.<dot.path>`, `derived.parse_status`, `derived.case_status`, `derived.contract_status`, and `constant:<JSON literal>`. Never use constants as measured evidence. For `derived.contract_status`, the adapter uses the schema enum’s explicit equivalent spelling for `not-provided` (`not_provided`, `not-validated`, `not_validated`, `unverified` or `unknown`) or `verified` (`validated` or `valid`) when present; absent a matching enum value, normal validation fails. The schema adapter checks required keys, types, enum/const, additional properties, string/array lengths and numeric bounds. `$ref`, unions, `allOf`, conditionals, patternProperties and dependencies need a reviewed custom adapter; this is not full JSON Schema. A descriptive contract with no discovered schema stays unverified. Without the official contract, result.json explicitly uses local `local_result_v1` and `case_status: partial`, not the platform schema.

## Actual visual review

Actual output previews are saved under `.qa/`. Open every preview at final physical size; inspect every panel and the whole figure for edge-title/tick crops, missing glyphs, collisions, symbols, legend/uncertainty loss and transparency. The text-bounds check only detects text outside canvas, not overlaps or missing glyphs.

After inspection create an external review JSON bound to actual file and preview SHA-256 values:

```json
{
  "artifact_sha256": "<copy from preflight.json>",
  "preview_sha256s": {".qa/figure-page-1.png": "<copy from preflight.json>"},
  "reviewed_at": "2026-12-16T12:00:00Z",
  "panels": [{"panel":"whole figure / panel a", "reviewed":true, "complete":true,
              "text":"pass", "edge_clearance":"pass", "clipping":"none", "overlap":"none"}]
}
```

This record is a human assertion, not computer vision. `verify_artwork.py` cross-checks the hashes and per-panel checklist; it does not inspect an image or generate a review. Use only after looking at the matching preview:

```text
PYTHONDONTWRITEBYTECODE=1 python -u -B verify_artwork.py /app/output --visual /app/work/visual-review.json --contract /input/case.json --result-map /app/work/result-map.json
```

Without a human review, actual rendering, or the official result contract, `all_pass` stays false. Run `verify_package.py <package-dir>` separately to inspect the submitted text package. Run the complete temporary-fixture suite with `PYTHONDONTWRITEBYTECODE=1 python -u -B -I -m unittest discover -s tests -p 'test_*.py'`; fixtures are deleted and are not official case validation.

## Limits and failure behavior

Python `-I` isolates import paths; it is not an OS security sandbox. The AST gate is conservative but cannot prove an arbitrary indirect call is safe. Manually review input code and use platform-level resource, filesystem and network isolation. Source sibling modules/data may not import because the input directory is not added to `sys.path`; do not weaken isolation silently. No installer or alternative plotting backend is invoked; no image is upscaled. Family checks cover Matplotlib font resolution and parsed PDF resource names; font program bytes are extracted from PDF when available. EPS font embedding/metrics are not verified without a PostScript interpreter. Unsupported ICC/profile, color, schema and visual cases stay failed or not-assessable. No official platform case/contract was available during package authoring.
