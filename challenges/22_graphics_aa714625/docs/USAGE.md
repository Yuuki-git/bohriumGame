# Exporter Interface and Preflight Reference

## CLI Entry Points

Standard 3-argument invocation:

```text
PYTHONDONTWRITEBYTECODE=1 python -X utf8 -u -B export_artwork.py <要求.json> <作图脚本.py> <输出目录>
```

Independent deliverable verification:

```text
PYTHONDONTWRITEBYTECODE=1 python -X utf8 -u -B verify_artwork.py <output_dir>
```

Package self-check:

```text
PYTHONDONTWRITEBYTECODE=1 python -X utf8 -u -B verify_package.py <package_dir>
```

Exit codes:
- `export_artwork.py`: exits `0` when `<file_name>` and `preflight.json` are generated and measured cleanly (whether `all_pass` is `true` or honestly `false`); exits `2` on fatal input/execution errors.
- `verify_artwork.py`: exits `0` only when `preflight.json` is consistent with the real file on disk AND `all_pass` is `true`; exits `2` otherwise.

## Official v2 Requirement JSON Fields

```json
{
  "journal": "Example Energy Letters",
  "file_name": "Fig2.pdf",
  "format": "PDF",
  "width_mm": 89,
  "max_height_mm": 240,
  "dpi": 300,
  "color_mode": "RGB",
  "compression": null,
  "transparency_allowed": false,
  "fonts": "embed",
  "min_line_width_pt": 0.5,
  "max_file_size_mb": 5
}
```

| Field | Meaning |
|---|---|
| `journal` | Journal name (informational metadata) |
| `file_name` | Output filename with extension matching `format` (`.tif`/`.tiff`, `.pdf`, `.eps`) |
| `format` | `"TIFF"`, `"PDF"`, or `"EPS"` (single-page; vector content preserved for PDF/EPS) |
| `width_mm` | Target width in mm (measured file must match within `±0.5 mm`) |
| `max_height_mm` | Upper bound on height in mm (preserves original aspect ratio, clamped to `<= max_height_mm`) |
| `dpi` | Resolution (300–1200): native render + IFD DPI for TIFF; minimum effective DPI for embedded bitmaps in PDF/EPS |
| `color_mode` | For TIFF: `"RGB"`, `"CMYK"`, or `"Grayscale"` |
| `compression` | For TIFF: `"LZW"` or `null` (lossless LZW is applied automatically if uncompressed TIFF exceeds `max_file_size_mb`) |
| `transparency_allowed` | When `false`, zero alpha channel (TIFF) and zero alpha ExtGState / SMask / Transparency groups (PDF/EPS); semi-transparent colors are composited onto white (`c_out = alpha * c + (1 - alpha) * 1.0`) |
| `fonts` | For PDF/EPS: `"embed"` (TrueType/Type 42 embedded fonts, selectable text, zero Type 3) or `"outline"` (all text converted to filled vector paths, zero fonts and zero extractable text) |
| `min_line_width_pt` | For PDF/EPS: every stroked vector line (curves, axes, ticks, gridlines, errorbars, bar edges, legend frames, contours) must measure `>= min_line_width_pt` |
| `max_file_size_mb` | Maximum file size in MB (`1 MB = 1024 * 1024` bytes) |

## Real-File Preflight (`preflight.json`)

Every check under `preflight.json["checks"]` is measured directly from the generated file on disk (never copied from inputs) and reports `{"required": ..., "measured": ..., "pass": bool}`:

- **Always**: `format`, `width_mm` (mm), `height_mm` (mm), `file_size_mb` (MB).
- **TIFF**: `dpi`, `color_mode` (`"RGB"` / `"CMYK"` / `"Grayscale"`), plus `compression` when specified (e.g. `"LZW"`).
- **PDF / EPS**: `fonts` (`"TrueType"` / `"Type1"` / `"outline"`), `min_line_width_pt` (pt), plus `dpi` (minimum effective bitmap DPI) whenever embedded raster images are present in the file.
- **When `transparency_allowed` is `false`**: `transparency` (`"none"` when clean).
- **`all_pass`**: strict boolean AND of every check's `pass` field.

## Module Layout

- `export_artwork.py`: 3-argument CLI entry point writing `<file_name>`, `preflight.json`, and `result.json`.
- `artwork_common.py`: requirement normalization, safe paths, atomic JSON I/O, SHA-256.
- `artwork_remediate.py`: Matplotlib figure loading, `rcParams` protection, sizing, anti-clipping layout refit, alpha flattening, linewidth flooring, bitmap resampling, native vector text-to-outline conversion, and TIFF/PDF/EPS export.
- `artwork_preflight.py`: independent Pillow / PyMuPDF / pypdf / PostScript real-file measurement engine.
- `file_probe.py`: stdlib binary magic, TIFF IFD, PDF EOF, and EPS DSC/BoundingBox structural probe.
- `verify_artwork.py`: independent post-export consistency verifier.
- `verify_package.py`: package cleanliness and UTF-8 text-only check.
