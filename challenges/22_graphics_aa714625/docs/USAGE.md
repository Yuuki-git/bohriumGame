# Exporter Interface and Preflight Reference

## CLI Entry Points

Standard 3-argument invocation:

```text
PYTHONDONTWRITEBYTECODE=1 python -u -B export_artwork.py <req.json> <plot.py> <output_dir> [--contract case.json] [--result-map result-map.json] [--keep-qa]
```

Independent deliverable verification:

```text
PYTHONDONTWRITEBYTECODE=1 python -u -B verify_artwork.py <output_dir> [--visual review.json] [--contract case.json --result-map result-map.json]
```

Package self-check:

```text
PYTHONDONTWRITEBYTECODE=1 python -u -B verify_package.py <package_dir>
```

Exit codes:
- `0`: export succeeded, real file probed cleanly, and `preflight.json["all_pass"] is True`.
- `2`: one or more real technical checks failed, or input/execution blocked.

## Requirement JSON Schema & Aliases

Unknown/extra keys are ignored safely and listed in `preflight.json["ignored_keys"]`.
Conflicting aliases or format/extension disagreements fail closed.

```json
{
  "file_name": "figure.tif",
  "format": "TIFF",
  "width_mm": 85,
  "height_mm": 60,
  "dpi": 300,
  "color_mode": "CMYK",
  "compression": "LZW",
  "allow_transparency": false,
  "min_line_width_pt": 0.5,
  "max_file_size_mb": 10
}
```

### Supported field aliases

| Concept | Accepted keys | Notes |
|---|---|---|
| File name | `file_name`, `filename`, `output_file`, `output_name`, `output_filename`, `target_file`, `name` | Simple safe basename only; extension must match format |
| Format | `format`, `file_format`, `output_format`, `target_format`, `type` | `TIFF`/`TIF`, `PDF`, `EPS`/`PS` |
| Physical size | `width_mm`+`height_mm`, `width_cm`+`height_cm`, `width_in`+`height_in`, `size_mm`, `size_cm`, `size_in`, `size`/`dimensions`/`physical_size`/`figsize`, or `width`+`height`+`unit` | Units `mm`, `cm`, `in`/`inch`/`inches`, `pt`; optional (defaults to native figure size) |
| Resolution | `dpi`, `resolution`, `resolution_dpi`, `target_dpi`, `export_dpi`, `ppi`, `min_dpi`, `minimum_dpi` | `min_dpi` checks `>=`; optional for vector PDF/EPS (defaults to 300 DPI) |
| Color mode | `color_mode`, `color_space`, `colorspace`, `colour_mode`, `colour_space`, `mode` | `RGB`, `RGBA`, `CMYK` (TIFF), `L`/`Grayscale`/`Greyscale` |
| Compression | `compression`, `tiff_compression`, `compress` | `none`/`raw`/`uncompressed`, `lzw`, `deflate`/`zip`, `packbits` (no lossy JPEG) |
| Transparency | `transparency`, `transparent`, `allow_transparency`, `flatten_transparency`, `alpha` | Normalized to `preserve`, `allow`, or `flatten` |
| Fonts | `font`, `fonts`, `typography`, `font_family`, `font_families`, `embed_fonts`, `font_embedding`, `font_type`, `min_font_size_pt`, `vector_text`, `editable_text` | `font_type`: `42`/`truetype` (default) or `3`/`type3` |
| Line width | `min_line_width_pt`, `min_linewidth_pt`, `line_width_min_pt`, `min_stroke_pt`, `line_width` | Number or `{"min_pt": ...}` |
| File size | `file_size`, `max_file_size_bytes`, `max_size_bytes`, `max_bytes`, `max_file_size_mb`, `max_size_mb`, `max_mb`, `max_file_size_kb` | `min_bytes` / `max_bytes` enforced on actual byte size |
| Vector | `preserve_vector`, `vector`, `keep_vector`, `require_vector`, `vector_only`, `vector_primitives` | Defaults to `true` for PDF/EPS, `false` for TIFF |

## Measured Preflight Checks

Every entry under `preflight.json["checks"]` contains `required`, `measured`, `pass`, `status`, and `method`:

1. `format`: real magic bytes + structural probe + extension check.
2. `readable`: Pillow full pixel decode (TIFF), PyMuPDF page decode & render (PDF), or EPS DSC + PostScript drawing operators + terminator (+ Ghostscript render when available).
3. `physical_size`: TIFF pixel size + IFD resolution tags, PDF MediaBox, or EPS `HiResBoundingBox`/`BoundingBox`.
4. `dpi`: TIFF IFD `X/YResolution` & `ResolutionUnit=2` + embedded image effective PPI; PDF/EPS vector resolution-independence + embedded image PPI.
5. `color_mode`: Pillow sample mode (TIFF), PDF stream/resource color operators, or EPS `setrgbcolor`/`setgray`/`setcmykcolor` operators (distinguishing chromatic vs achromatic grayscale).
6. `compression`: TIFF IFD tag 259, PDF stream filters, or EPS ASCII syntax.
7. `fonts`: PDF `extract_font()` embedded program bytes + selectable text + span sizes; EPS `/FontName`, `/FontType`, `/sfnts`, `selectfont`; TIFF rendered font metrics.
8. `vector_primitives`: PDF `get_drawings()` count or EPS PostScript drawing operator count when `preserve_vector` is true.
9. `transparency`: TIFF alpha channel extrema, PDF ExtGState `/ca`/`/CA`/`/SMask`/`/Transparency`, or EPS alpha operator scan.
10. `min_line_width`: PDF stroked path widths, EPS positive `setlinewidth` values, or TIFF rendered positive artist widths.
11. `file_size`: actual byte length on disk vs configured min/max bounds.
12. `edge_clipping`: Agg canvas text bounding boxes inside exact physical canvas and zero matplotlib missing-glyph warnings.

## Output Directory & Contract Mapping

Existing or non-empty `<output_dir>` directories are supported safely: only
`<file_name>`, `preflight.json`, and `result.json` are written (via atomic
replacement). Temporary QA preview PNGs are created in a temporary directory
and cleaned up automatically unless `--keep-qa` is passed.

When `--contract <case.json>` and `--result-map <map.json>` are supplied,
`contract_adapter.py` binds measured fields to the target JSON Schema via JSON
Pointer rules and validates types, enums, patterns, and required keys. Without
`--contract`, `export_artwork.py` writes clean `result.json` with
`status: "completed"`, `case_status: "completed"`, `parse_status: "ok"` when
`preflight["all_pass"] is True` (preserving `output_contract` if present in
`req.json` or sibling `case.json`).
