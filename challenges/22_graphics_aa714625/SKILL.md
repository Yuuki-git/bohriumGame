---
name: artwork-export-preflight
description: >-
  Export an existing Python/matplotlib make_figure() script to journal-compliant
  TIFF, PDF, or EPS and independently measure the generated file on disk to
  produce preflight.json. Supports exact width_mm/max_height_mm aspect-preserving
  sizing, anti-clipping layout refit, TIFF RGB/CMYK/Grayscale + LZW at native
  DPI, PDF/EPS TrueType font embedding or zero-font vector text outlining,
  minimum stroked line width flooring, alpha transparency flattening onto white,
  embedded bitmap resampling to target DPI, and honest real-file preflight
  reporting.
---

# S06 | Scientific Artwork Standard Export and Real-File Preflight

## Purpose and Scope

This Skill exports an existing Python/matplotlib plotting script (`make_figure() -> matplotlib.figure.Figure`) to a submission-ready `TIFF`, `PDF`, or `EPS` artwork file matching a journal requirements JSON (`<要求.json>`), then independently re-opens the **actual bytes on disk** to emit a truthful `preflight.json` (plus `result.json`).

- **Scientific content stays intact**: data series, values, and visual semantics come strictly from `make_figure()`. Input files are never modified.
- **Allowed technical remediations only**: exact target physical sizing (`width_mm` + aspect-preserving height clamped by `max_height_mm`), gentle font scaling and anti-clipping layout refitting without `bbox_inches='tight'`, lifting thin stroked lines to `>= min_line_width_pt`, white-background alpha flattening (`c_out = alpha * c + (1 - alpha) * 1.0`), TrueType embedding or vector text outlining, and embedded bitmap interpolation/resampling to meet target `dpi`.
- **Self-contained libraries**: uses only `matplotlib`, `numpy`, `Pillow` (`PIL`), `pymupdf` (`fitz`), `pypdf`, and Python stdlib (no Ghostscript, Inkscape, or network access).

## Input Requirements Contract (`<要求.json>`)

Standard 12-field specification (common aliases such as `height_mm`, `size_mm`, `allow_transparency` are also accepted):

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

## Workflow

### Step 1: Execute `export_artwork.py` directly on the 3-argument CLI

Invoke the root script with `<要求.json>`, `<作图脚本.py>`, and `<输出目录>` (existing or non-empty output directories are supported safely; only `<file_name>`, `preflight.json`, and `result.json` are written):

```sh
PYTHONDONTWRITEBYTECODE=1 python -X utf8 -u -B export_artwork.py <要求.json> <作图脚本.py> <输出目录>
```

On Windows PowerShell:

```powershell
$env:PYTHONDONTWRITEBYTECODE="1"; python -X utf8 -u -B export_artwork.py <要求.json> <作图脚本.py> <输出目录>
```

### Step 2: Automated Technical Remediation (`artwork_remediate.py`)

After importing `<作图脚本.py>` via `importlib` (without triggering `if __name__ == '__main__'`) and calling `make_figure()` once:

1. **Override hazardous script-mutated `rcParams`**: forcibly resets `savefig.bbox='standard'`, `savefig.pad_inches=0.0`, `pdf.fonttype=42`, `ps.fonttype=42`, `pdf.use14corefonts=False`, `ps.useafm=False`, and `text.usetex=False` so import-time `plt.rcParams` mutations cannot distort physical width or emit Type 3 fonts.
2. **Exact physical sizing & anti-clipping layout**: sets exact canvas width `width_mm` and preserves original aspect ratio clamped to `<= max_height_mm`. When shrinking to single-column width, scales fonts gently (`max(0.65, scale**0.45)`) including persistent axis `tick_params`, and applies 3-tier anti-clipping refit (`tight_layout` -> `constrained` -> affine axes-position pull-in + oversized single-text shrink) while keeping `figsize` locked.
3. **Minimum stroke width (`min_line_width_pt`)**: lifts every visible positive stroke across `Line2D` (both `linewidth` and `markeredgewidth` for ticks, markers, and errorbar caps), `Spine`, `Tick` (`tick_params`), `Patch` (bars, legend frames, text bboxes, annotation arrows), `Collection` (errorbars, contours, scatter), `Colorbar.outline`, and `hatch.linewidth` to `min_line_width_pt + 0.005` (guarding against IEEE-754 float32 truncation), backed by a Stage-2 PDF/PS renderer guard.
4. **Transparency flattening (`transparency_allowed == false`)**:
   - **PDF/EPS**: composites every semi-transparent artist color (`Line2D`, `Patch`, `Collection`, `QuadMesh`/colorbars, `AxesImage` colormaps & RGBA arrays, `Legend` frames, `Text` bboxes, `Annotation` arrows) onto white using `c_out = alpha * c + (1 - alpha) * 1.0`, clears artist alpha, forces opaque `PdfFile.alphaState((1.0, 1.0))` (eliminating stray `/CA 0` ExtGStates), and white-mattes any RGBA bitmap in `RendererPdf.draw_image` (zero `/SMask`).
   - **TIFF**: renders directly at native `dpi` onto solid white and saves opaque `RGB`, `CMYK`, or `L` (`Grayscale`) with zero alpha band.
5. **Font handling (PDF/EPS)**:
   - `"embed"`: embeds TrueType (Type 42 / Type 0 CIDFontType2) fonts with selectable, extractable text and zero Type 3 fonts.
   - `"outline"`: hooks `RendererPdf` and `RendererPS` `draw_text`/`draw_mathtext` using Matplotlib's `TextToPath` to emit fill-only (`linewidth=0`) vector glyph paths at exact baseline coordinates and rotations — producing zero fonts, zero extractable text, exact layout fidelity, and low RAM.
6. **Embedded raster DPI (PDF/EPS)**: switches `AxesImage` `interpolation='none'` to `'nearest'`, enables `image.composite_image=True` / `set_resample(True)`, and saves at `ceil(dpi * 1.02)` so embedded heatmaps and colorbars measure `>= dpi`.

### Step 3: Independent Real-File Preflight (`artwork_preflight.py`)

`export_artwork.py` closes the figure and independently inspects the actual file bytes on disk (`Pillow` IFD tags & full decode for TIFF; `PyMuPDF` + `pypdf` for PDF; DSC/PostScript parsing for EPS) to write `preflight.json`:

```json
{
  "file": "Fig2.pdf",
  "checks": {
    "format":            {"required": "PDF",    "measured": "PDF",      "pass": true},
    "width_mm":          {"required": 89,       "measured": 89.0,       "pass": true},
    "height_mm":         {"required": "<= 240", "measured": 58.41,      "pass": true},
    "fonts":             {"required": "embed",  "measured": "TrueType", "pass": true},
    "min_line_width_pt": {"required": ">= 0.5", "measured": 0.505,      "pass": true},
    "transparency":      {"required": "none",   "measured": "none",     "pass": true},
    "file_size_mb":      {"required": "<= 5",   "measured": 0.0215,     "pass": true}
  },
  "all_pass": true
}
```

Required `checks` keys match the active requirements:
- Always: `format`, `width_mm`, `height_mm`, `file_size_mb`.
- `TIFF`: `dpi`, `color_mode`, plus `compression` when specified (e.g. `"LZW"`).
- `PDF`/`EPS`: `fonts`, `min_line_width_pt`, plus `dpi` whenever embedded raster images are present in the file.
- `transparency_allowed == false`: `transparency`.

## Validation

Run deliverable verification, unit/synthetic suites, and package self-checks without creating bytecode:

```sh
PYTHONDONTWRITEBYTECODE=1 python -X utf8 -u -B verify_artwork.py <output_dir>
PYTHONDONTWRITEBYTECODE=1 python -X utf8 -u -B tests/test_file_probes.py
PYTHONDONTWRITEBYTECODE=1 python -X utf8 -u -B tests/test_synthetic.py
PYTHONDONTWRITEBYTECODE=1 python -X utf8 -u -B verify_package.py .
```

## Failure Modes

| Symptom | Cause | Action |
|---|---|---|
| `file_size_mb.pass == false` | Exported file exceeds `max_file_size_mb` even after lossless compression (`LZW` for TIFF / Flate for PDF) | Report `all_pass: false` honestly with real measured MB; never fake file size or degrade required DPI/data. |
| `format` / extension mismatch | `req.json` specifies conflicting `format` and `file_name` extension | Fail closed with non-zero exit code before writing corrupt output. |
| `make_figure()` missing or raises | Input script lacks callable `make_figure()` or crashes | Exit non-zero with structured error JSON on stderr; never modify input script. |
| Missing desktop/CJK font glyphs | Container lacks a specific proprietary font requested by script | Matplotlib falls back to installed TrueType fonts (`DejaVu Sans`); real embedded font type is reported truthfully in `preflight.json`. |
