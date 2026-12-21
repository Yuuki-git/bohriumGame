---
name: fluorescence-panel-scalebar
description: >-
  Assemble full-field 16-bit multipage grayscale TIFF fluorescence microscopy
  plates with verified sample/channel mapping, shared per-channel display ranges
  across all samples, exact pseudocolors, additive/max merges, and physically
  calibrated scale bars. Exports editable-text SVG (with native embedded raster
  panels), PDF, 300 dpi PNG, figure_info.json, and result.json. Works directly
  on plain organizer figure.json layouts (OME-XML, companion JSON, or shared
  metadata) as well as local-fluorescence-v1. Not for segmentation, cell
  counting, diagnosis, cropping, distortion, or generative image repair.
---

# S03 Fluorescence Microscopy Panels & Calibrated Scale Bars

Deterministic microscopy plate engine (`make_figure.py` + `imaging.py`) for S03 multi-sample, multi-channel 16-bit grayscale TIFF fluorescence figures. Preserve raw pixel integrity, unify contrast per channel across all samples, and calibrate every scale bar strictly from physical pixel size.

## Scope and scientific invariants

- **Full-field & aspect fidelity:** Never crop the field of view (FOV), stretch pixels non-uniformly, rotate, denoise, enhance local contrast, or invoke generative image models. Native pixel aspect ratio (`w / h`) is preserved inside grid cells via blank padding.
- **Anisotropic calibration:** Physical X and Y sizes (`pixel_size_um: [x, y]`) are converted to micrometers and recorded verbatim without silently resampling Y.
- **Shared display range:** Each fluorescence channel uses one identical `[vmin, vmax]` range across ALL samples in the plate; per-sample autoscaling is forbidden.
- **Out of scope:** Cell counting, segmentation, pathology diagnosis, silent Z/T projection (`SizeZ > 1` or `SizeT > 1` blocks unless explicitly adapted), registration, or arbitrary statistical plots.

## Direct execution & schema compatibility

Run the exact two-directory CLI from the package directory (no bytecode, no online installs):

```sh
PYTHONDONTWRITEBYTECODE=1 python -u -B make_figure.py <input_dir> <output_dir>
```

1. **Plain organizer `figure.json` (Direct mode — no adapter required):**
   - Directly accepts plain organizer `figure.json` without `"format": "local-fluorescence-v1"`, `"schema"`, or `"provenance"`.
   - Auto-discovers multi-page 16-bit grayscale `.tif`/`.tiff` files when `samples` omits paths or is absent, and resolves metadata across per-file OME-XML (`ImageDescription`), companion `<stem>.json` / `<file>.json`, `metadata.json`, and top-level `figure.json` fields (`pixel_size`, `pixel_size_um`, `pixel_size_nm`, `unit`, `bit_depth`, `channels`).
   - Supports aliases for samples (`samples`/`images`/`rows`/`conditions`), channels (`channels`/`channel_order` with RGB `0..1`, `0..255`, hex `#RRGGBB`, or color names), display rules (`display_range`/`display_ranges`/`contrast`/`vmin`+`vmax`/`percentiles`/`pooled_minmax`), panels (`panels`/`columns`, shorthand like `["DAPI", "GFP", "Merge"]`, `merge_mode` `add_clip`/`max`), and scale bars (`scale_bar`/`scalebar`/`scale_bar_um`, corner aliases such as `bottom_right`).
   - Unknown keys are ignored safely and logged in `diagnostics.ignored_keys`.
2. **Strict `local-fluorescence-v1` & optional `runtime_adapter.py`:**
   - Accepts `"format": "local-fluorescence-v1"` or `"schema": "local-fluorescence-v1"` with explicit `provenance` pointers (see `INPUT_INTERFACE.md`).
   - If a platform harness specifies a custom `output_contract`, author `<output_dir>/runtime_adapter.py` (`make_result`, `validate_result`, `CONTRACT_SOURCE`, `CASE_ID_PATH`; see `runtime_adapter_example.py`). Never import executable code from `<input_dir>`.
3. **Safe existing / non-empty `<output_dir>`:**
   - Pre-existing unrelated files in `<output_dir>` are preserved untouched; all 5 owned deliverables (`figure.svg`, `figure.pdf`, `figure.png`, `figure_info.json`, `result.json`) are staged temporarily and replaced atomically via `os.replace`. Input and output must remain separate, non-nested, and outside the Skill package.

## Workflow

1. **Inventory inputs & contract.** Inspect `<input_dir>` (`case.json`, `figure.json`, `.tif`/`.tiff`, companion `.json`, `metadata.json`, and any `output_contract`). Use existing local Python 3.10+ with `numpy`, `Pillow`, and `matplotlib` (optional `tifffile` fallback; never auto-install).
2. **Normalize configuration.** Use `runtime_adapter.normalize` if supplied; else validate strict `local-fluorescence-v1` if declared; else run `normalize_organizer_figure` to resolve TIFFs, metadata, channels, Merge panels, scale bar, and label-fitting layout while logging ignored keys and inferred defaults in `diagnostics`.
3. **Validate 16-bit pages, mapping & physical calibration.** Verify every selected TIFF page is 2D unsigned 16-bit scalar grayscale (`BitsPerSample=16`, `SamplesPerPixel=1`, `MINISBLACK`, `Orientation=1`, `uint16`). Cross-check channel-to-page mapping between `figure.json`, sidecar, and OME-XML; block on contradictions, reused `(file, page)`, shape mismatch within a sample, missing calibration, unknown unit, or pixels `>= 2**bit_depth`. Convert units (`nm`, `um`/`µm`/`μm`, `mm`, `cm`, `m`, `pm`, `Å`) to micrometers.
4. **Compute shared per-channel display ranges.** Compute `[vmin, vmax]` once per channel across ALL selected samples (`explicit [lo, hi]`, `pooled_minmax`, or exact uint16 histogram `pooled_percentile` using linear quantile `(N - 1) * q / 100` including zeros). Apply `v = clip((I - lo) / (hi - lo), 0, 1)`, optional `v ** (1 / gamma)`, and RGB tint in float64; log ranges and clipping fractions in `figure_info.json`.
5. **Compose single & Merge panels.** Render single-channel panels (`single`) and multi-channel Merge panels (`add_clip`: clipped float RGB sum; `max`: componentwise float RGB maximum). Quantize once at export (`floor(rgb * 255 + 0.5)`).
6. **Draw calibrated scale bars & full-field grid.** Compute exact horizontal raw pixel length per sample: `length_raw_px = scale_bar_um / pixel_size_x_um` (fractional precision retained, butt caps, no integer rounding). Fit full-field panels with `aspect='equal'`, `interpolation='none'`, and vector text/bars (`svg.fonttype='none'`, `pdf.fonttype=42`).
7. **Export, verify & inspect.** Atomically write all 5 files into `<output_dir>`:
   - `figure.svg` (editable `<text>` + native-resolution lossless embedded PNG rasters)
   - `figure.pdf` (vector text/bars + native embedded rasters, `%PDF-`)
   - `figure.png` (300 dpi composite raster)
   - `figure_info.json` (pixel sizes, units, bit depths, channel maps, shared `[vmin, vmax]`, clipping fractions, panel geometry, scale-bar endpoints, SHA-256 hashes, diagnostics, verification)
   - `result.json` (`status: "completed"`, `case_status: "completed"`, `parse_status: "ok"`, artifacts, verification)
   Inspect rendered PNG/PDF visually when available; `visual_review` stays `"not_performed"` until verified visually.

## Validation

Every completed run (`rc=0`) passes all automated gates in `verification`:

| Gate | Requirement |
|---|---|
| `sample_mapping_metadata_uint16` | Unsigned 16-bit scalar grayscale, `max < 2**bit_depth`, consistent OME/sidecar calibration & channel-page map, no reused `(file, page)` |
| `shared_display_ranges` | Identical `[vmin, vmax]` per channel across all samples (`shared_across_samples: true`), `0 <= lo < hi <= 65535` |
| `full_field_aspect_and_bar_geometry` | `bounds.width / bounds.height == w_raw / h_raw` (`rel_tol=1e-10`), `length_raw_px * pixel_size_x_um == scale_bar_um` (`rel_tol=1e-12`) |
| `text_bounds_fit` | Row, column, and scale-bar labels fit within panel/margin bounds with zero truncation |
| `svg_editable_text_and_native_bitmap_integrity` | Decoded SVG PNGs match exact `shape_yx` and pixel SHA-256 of composed arrays; editable `<text>` nodes present |
| `png_300dpi_and_pdf_export` | `figure.png` is 300 dpi with exact canvas size; `figure.pdf` starts with `%PDF-` |
| `input_hashes_unchanged` | All input TIFF/JSON SHA-256 hashes unchanged after execution |

Exit codes: `0` = completed, `2` = blocked (missing/conflicting calibration, unsupported OME dimensions, unrecognized schema), `1` = unexpected runtime failure.

## Failure modes and degradation order

| Symptom | Cause | Action |
|---|---|---|
| Missing/conflicting physical pixel size or unit | Calibration absent or OME/sidecar contradict | Block (`rc=2`) with evidence; never assume `1 um/px` |
| Channel-page mismatch or ambiguous sidecar | Both `<stem>.json` and `<file>.json` exist, or channel missing | Block (`rc=2`); inspect input files and pass explicit `metadata_file`/`planes` |
| Compressed TIFF codec error in Pillow | Unsupported libtiff codec | Try local `tifffile` automatically; if absent, block (`rc=2`), never auto-install |
| `SizeZ > 1`, `SizeT > 1`, or multi-Image OME | Higher-dimensional stack outside 2D scope | Block (`rc=2`); require explicit plane selection, never silently project |
| Scale bar `> 0.8 * width` or label overflow | Layout too tight or bar exceeds FOV | Enlarge `layout` dimensions; never shrink physical bar length or truncate labels |
| Sparse channel causes `p_lo == p_hi` | Pooled percentile collapses | Organizer mode falls back to `pooled_minmax` (`fallback_from` logged); all-constant channel blocks (`rc=2`) |
| Low runtime budget (degradation order) | Limited turns | (1) Preserve exact channel map, shared ranges, and scale-bar calibration; (2) keep default clean layout; (3) never sacrifice full-field integrity or omit the 5 deliverables |

## Files and local verification

- `make_figure.py`: CLI entry point, organizer auto-normalizer, `local-fluorescence-v1` validator, full-field renderer, atomic exporter.
- `imaging.py`: 16-bit TIFF/OME-XML/sidecar/ImageJ reader, unit conversion, pooled histogram quantiles, float colorize & Merge compositor.
- `INPUT_INTERFACE.md` & `runtime_adapter_example.py`: Strict local interface specification and optional contract adapter template.
- `tests/test_core.py`: 38 synthetic tests covering `local-fluorescence-v1`, plain organizer `figure.json`, OME-XML + companion JSON, non-empty output directory, shared ranges, scale bars, SVG pixel hashes, and CLI.
- `SUBMISSION.md`: Chinese submission summary.

```sh
PYTHONDONTWRITEBYTECODE=1 python -u -B tests/test_core.py
```
