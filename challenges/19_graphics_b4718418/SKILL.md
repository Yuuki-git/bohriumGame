---
name: fluorescence-panel-scalebar
description: >-
  Generate publication-ready multi-channel 16-bit fluorescence microscopy
  figure panels with aligned wavelengths, shared per-channel linear LUTs across
  samples, colorblind-safe pseudocolor merges (blue/green/magenta/white),
  per-sample physically calibrated scale bars, and exact SVG gid markup.
  Directly runs `python -X utf8 make_figure.py <input_dir> <output_dir>` using
  only Pillow (PIL.Image), NumPy, and Matplotlib (no tifffile or scikit-image),
  exporting figure.svg, figure.pdf, 300 dpi figure.png, and figure_info.json.
---

# S03 Fluorescence Microscopy Panels & Calibrated Scale Bars

Deterministic script package (`make_figure.py` + `imaging.py`) for assembling publication-grade multi-sample, multi-channel 16-bit grayscale TIFF fluorescence microscopy figures at exact journal widths (`8.3 cm` or `17.1 cm`).

## Direct execution contract

Run directly from any working directory (no bytecode, no network access, no `tifffile` or `scikit-image`):

```sh
PYTHONDONTWRITEBYTECODE=1 python -X utf8 -u -B make_figure.py <input_dir> <output_dir>
```

- **Inputs (`<input_dir>`):**
  - `figure.json`: `{"width_cm": 8.3 | 17.1, "samples": [{"name": "...", "file": "..."}, ...]}` (1–4 samples, ordered top-to-bottom).
  - Multi-page 16-bit grayscale `.tif` / `.ome.tif` files read strictly via `PIL.Image` (`Image.open`, `seek(i)`, `tag_v2.get(270)`).
  - Metadata from embedded OME-XML (`ImageDescription` tag `270`, including `&#181;` decoding, default `PhysicalSizeXUnit="µm"`, default `SignificantBits=16`, explicit `TiffData` IFD mapping) or companion `<base>.json` with case-insensitive keys (`PhysicalSizeX`, `PhysicalSizeXUnit`, `SignificantBits`, `Channels`).
- **Outputs (`<output_dir>` — preserves unrelated pre-existing files via atomic replacement):**
  - `figure.svg` (`svg.fonttype = 'none'`, editable `<text>`, native-resolution embedded rasters, exact `gid`s).
  - `figure.pdf` (`pdf.fonttype = 42`, vector text/scale bars, native-resolution embedded rasters).
  - `figure.png` (`300 dpi` composite).
  - `figure_info.json` (`samples` in `figure.json` order, `pixel_size_um`, `bit_depth`, wavelength-ordered `channels` with shared raw `[display_min, display_max]`).

## Scope and scientific invariants

- **Full-field & aspect fidelity:** Never crop, flip, rotate, stretch, denoise, or redraw images. Every sample row preserves its exact native pixel aspect ratio (`< 0.1%` error) even when sample dimensions differ (`256–1024 px`).
- **Shared linear LUT:** Each channel uses one identical strictly linear `[display_min, display_max]` across all samples (no gamma, no per-sample autoscaling), guaranteeing `display_min <= pooled_median` and `display_max >= pooled_p99`.
- **Colorblind-safe wavelength palette (Merge only when `channels >= 2`):**
  - `< 490 nm`: Blue `(0, 0, 1)`
  - `490–560 nm`: Green `(0, 1, 0)`
  - `560–640 nm`: Magenta `(1, 0, 1)` (never red)
  - `>= 640 nm`: Gray/White `(1, 1, 1)`
- **Out of scope:** Cell segmentation, counting, pathology diagnosis, Z/T projection, generative editing, or cropping.

## Workflow

1. **Parse `figure.json` and read TIFF stacks via `PIL.Image`:** Open each sample TIFF, inspect tag `270` on frame 0 for OME-XML (falling back to companion `<base>.json` when tag `270` is absent or non-OME such as ImageJ text), and read every 16-bit grayscale page (`I;16`, `I;16L`, `I;16B`) into native `uint16`.
2. **Convert calibration & align channels:** Convert `nm`, `µm`, `μm`, or `um` to `pixel_size_um`. Match channels across samples by name regardless of TIFF page order, then sort columns by `EmissionWavelength` ascending (`k = 1..K`).
3. **Compute shared linear display ranges:** Pool raw pixels across all samples per channel `k`; choose `[floor(p5), ceil(p99.9)]` clamped so `display_min <= median`, `display_max >= p99`, and `display_max > display_min`.
4. **Render full-resolution tiles:** Map single channels linearly to RGB grayscale `(g, g, g)` and (if `K >= 2`) sum linear wavelength-tinted channels into clipped additive Merge RGB. Embed with `image.composite_image = False`, `interpolation='none'`, and `im.set_resample(False)` so full native pixels are preserved in SVG and PDF.
5. **Layout & typography (`6–8 pt`):** Fix exact canvas width `width_cm` (`bbox_inches=None`). Measure actual rendered text extents to size margins and wrap long headers only when narrow single-column widths require it; keep all fonts within `6.0–8.0 pt`.
6. **Draw per-sample scale bars & mandatory `gid`s:** Select a clean `1 / 2 / 5 × 10^n` length occupying `8%–40%` of each sample's image width using that sample's own `pixel_size_um`. Draw a stroke-free filled `Rectangle(..., linewidth=0, edgecolor='none', gid='scalebar-<i>')` (`0.00%` cap inflation) and Unicode `µm` / `nm` label (`gid='scalelabel-<i>'`) inside the rightmost tile of row `i`. Tag all tiles (`img-<i>-<k>`, `merge-<i>`), headers (`chlabel-<k>`, `chlabel-merge`), and sample names (`name-<i>`).
7. **Export atomically:** Write `figure.svg`, `figure.pdf`, `figure.png`, and `figure_info.json` via temporary files + `os.replace`.

## Validation

| Check | Requirement |
|---|---|
| `gids` | Exact `img-<i>-<k>`, `merge-<i>` (only if `K >= 2`), `chlabel-<k>`, `chlabel-merge` (only if `K >= 2`), `name-<i>`, `scalebar-<i>`, `scalelabel-<i>` |
| `canvas_and_fonts` | SVG width `width_cm ± 0.05 cm`; editable `<text>` (`svg.fonttype='none'`); all text `6–8 pt`; zero tile/text overlap or clipping |
| `pixels_and_lut` | Native embedded PNG resolution `>= min(raw_px, 300 dpi)`; aspect ratio error `< 1%`; shared linear LUT matching `figure_info.json` bit-for-bit |
| `scale_bars` | Per-sample `pixel_size_um`; clean `1/2/5 × 10^n` in `8%–40%` width; unit `µm` or `nm` (never `um`); SVG visible length error `< 1%` |
| `outputs` | `figure.svg`, `figure.pdf` (`%PDF-`), `figure.png` (`300 dpi`), and exact `figure_info.json` schema |

## Failure modes and degradation order

| Failure mode | Cause | Handling / degradation |
|---|---|---|
| Non-OME tag 270 (e.g. ImageJ string) | Plain TIFF exported by Fiji/ImageJ | Detect non-OME XML safely and fall back to companion `<base>.json` |
| Mixed-case JSON keys or omitted defaults | Varying microscope software exports | Case/underscore-insensitive lookup; default unit `µm`, default `SignificantBits=16` |
| Swapped TIFF page order across samples | Different acquisition channel order | Match by channel name and sort globally by `EmissionWavelength` ascending |
| Sparse bright puncta (`p99` << peak) | Punctate markers (< 1% area) | Use `p99.9` upper bound (`>= p99`) with min/max fallback if `dmax <= dmin` |
| Narrow `8.3 cm` multi-column text tightness | 4 channels + Merge + long labels | Step text down within `[6.0, 8.0] pt`, wrap multi-word/hyphenated headers only when needed, place scale label inline left of bar on ultra-thin tiles; never crop tiles or alter scale-bar length |

## Local test suite

```sh
PYTHONDONTWRITEBYTECODE=1 python -u -B tests/test_core.py
```
