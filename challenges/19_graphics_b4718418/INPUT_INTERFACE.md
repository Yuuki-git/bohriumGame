# Local computation interface and runtime adaptation

## This is not an official schema

The installed guide gives input/output filenames and scientific invariants but
not field names. Neither the guide nor the local meta data includes an official
figure/result schema or usable public case. The format below is a **private,
versioned interface** for deterministic computation, not a reconstruction of a
hidden contract. An Agent reads the real case/task/resources/output_contract
first and performs the small, source-grounded mapping. Normal native calls work;
only genuinely absent/ambiguous required facts are blocked.

## Invocation and environment

Python 3.10+; numpy >=1.24,<3; Pillow >=10,<13; matplotlib >=3.8,<4. These are
implementation support boundaries, NOT a claim that every version was tested.
Locally tested: Python 3.10.8, numpy 2.2.6, Pillow 11.3.0, matplotlib 3.10.9.
Only standard library + these three packages are required. No online calls,
package installation, font download, TeX, image-generation API or tifffile is
needed. tifffile is not installed locally; Pillow's TIFF decoder is used directly.
Uncompressed unsigned 16-bit multipage grayscale is tested. Other compression
requires the corresponding local Pillow/libtiff codec and is not certified here.

From the package directory (POSIX shell, including Git Bash):

```sh
PYTHONDONTWRITEBYTECODE=1 python -u -B make_figure.py /path/to/input /path/to/fresh-output
PYTHONDONTWRITEBYTECODE=1 python -u -B tests/test_core.py
```

For Windows PowerShell:

```powershell
$env:PYTHONDONTWRITEBYTECODE='1'; python -u -B make_figure.py "D:/runtime/input" "D:/runtime/output"
```

Input and output must be separate, non-nested directories. Output must be outside
this package. Use a fresh output directory to avoid stale deliverables. Core does
not delete or overwrite old deliverables. Only runtime_adapter.py and Agent-authored
normalized_input.json may be prepared in the new output before calling the core.
Use trusted runtime-authored code only: the core never imports from input.

CLI return codes: 0 numerical/export completion, 2 blocked, 1 unexpected failure.
When possible, both figure_info.json and actual result.json are written on error.
Invalid/unwritable/unsafe roots or a stale output cannot receive a new checkpoint;
the CLI reports a startup error instead of overwriting existing evidence.

## Normalized plan

For native local usage put this structure in input/figure.json. For an unfamiliar
real figure.json, have runtime_adapter.normalize(input_dir) return this object.
Never alter the original figure.json. Paths refer to actual files under the input
root (absolute or relative, including spaces/Unicode); traversal and symlink escape
are rejected. JSON is UTF-8 (input BOM accepted), duplicate keys/nonfinite numbers
are rejected. Array/page numbering is zero-based TIFF IFD indexing, never inferred
from flattened NumPy axes. case_id is retained as its actual string/integer type.

The following is an **illustrative normalized configuration, not a bundled case**;
no corresponding TIFF, answer or runtime result is shipped:

```json
{
  "format": "local-fluorescence-v1",
  "case_id": "use-the-actual-case-id",
  "samples": [
    {"id": "control", "file": "control.tif", "planes": {"Nucleus": 1, "Marker": 0}},
    {"id": "treated", "file": "treated.tif", "planes": {"Nucleus": 0, "Marker": 1}}
  ],
  "channels": [
    {"id": "Nucleus", "rgb": [0, 0, 1], "range": {"policy": "pooled_percentile", "percentiles": [1, 99]}},
    {"id": "Marker", "rgb": [1, 0, 0], "range": [0, 4095]}
  ],
  "panels": [
    {"label": "Nucleus", "channels": ["Nucleus"], "mode": "single"},
    {"label": "Marker", "channels": ["Marker"], "mode": "single"},
    {"label": "Merge", "channels": ["Nucleus", "Marker"], "mode": "add_clip"}
  ],
  "scale_bar": {"length": 10, "unit": "um", "color": "white", "location": "lower right"},
  "layout": {"cell_width_in": 1.8, "cell_height_in": 1.8, "font_pt": 8, "row_label_width_in": 0.85},
  "provenance": [
    {"field": "case_id", "path": "figure.json", "anchor": "/case_id"},
    {"field": "samples", "path": "figure.json", "anchor": "/samples"},
    {"field": "channels", "path": "figure.json", "anchor": "/channels"},
    {"field": "panels", "path": "figure.json", "anchor": "/panels"},
    {"field": "scale_bar", "path": "figure.json", "anchor": "/scale_bar"}
  ]
}
```

These pointers are only true for the illustrative local structure. Real-case
provenance must instead point to actual case/task/figure source locations. Use
multiple entries per field, including `/samples/0/planes`, `/channels/0/range`,
physical metadata XML paths, and line/section anchors for task text as needed.
The core hashes source files and resolves JSON pointer anchors to confirm they
exist; **semantic equivalence of a new schema mapping is the Agent's responsibility**.
Do not use the example names/colors/range/length as defaults for another case.

### Exact field semantics

- Root required: format, case_id, samples, channels, panels, scale_bar, provenance.
  Unknown root/channel/sample/panel/layout/range-rule keys block, so unsupported
  requests cannot be silently ignored. layout alone is optional.
- `samples`: display row order. id is unique, label is optional (defaults to id).
  file is a scalar gray multi-IFD TIFF. planes maps **each selected channel id**
  to its real TIFF page. Different samples can have different page order, image
  shape and calibration. All selected channels within a sample must share shape.
  Reuse of the same (file,page) across sample/channel mappings is forbidden.
  Unselected page numbers are recorded; no selection is made for visual appeal.
- `channels`: identity and stable color dictionary, unique ids. rgb components
  are explicit floats in [0,1], not byte values or color-name guesses. range is
  either `[lo,hi]`, `{"policy":"pooled_minmax"}` or
  `{"policy":"pooled_percentile","percentiles":[low,high]}`. Pool all raw pixels
  from all selected samples, equal weight per pixel, include zeros. Histogram
  quantiles use the NumPy linear interpolation definition `(N-1)*q/100`, exact
  over the uint16 domain without sampling. Shared lo/hi must be nondegenerate.
  Meaningful 12-bit data stored in uint16 may use range [0,4095], not an inferred
  8-bit conversion. Optional gamma >0 defaults to 1 (linear), explicitly recorded.
  Nonlinear normalization not expressible here must be implemented/tested by the
  runtime Agent, never silently approximated by a different rule.
- `panels`: column order, visible label, channel subset, mode. single requires
  one channel. add_clip = sum(float channel RGBs) then clip componentwise [0,1].
  max = componentwise maximum of float RGBs. Export quantization is deterministic
  round-half-up `floor(255*v+0.5)` once after composition. No uint16 wrap or early
  channel quantization. Multiple merge subsets can be distinct panel columns.
- `scale_bar`: required length/unit/color/location; four corner locations are
  supported, white/black explicit. Horizontal raw pixel length is length_um /
  pixel_size_x_um, fractional precision retained. Source X/Y may be anisotropic;
  the original pixel aspect ratio is preserved and this fact is recorded. Do not
  rescale Y to force physically square pixels. Stroke uses vector butt caps.
- `layout`: cell dimensions in inches; fonts in points (>=5). Defaults are only
  formatting defaults, not scientific metadata. Rows=samples, columns=panels.
  Image dimensions fit each cell with blank padding, no crop or unequal stretch.
  All image objects retain native resolution in SVG (embedded lossless PNG) and
  PDF; the final plate PNG is rendered at 300 dpi. No bbox-tight canvas cropping.
  Measured label overflow blocks and requests a larger cell/label margin.
  Hard local canvas budget: <=80 inches each dimension and <=120M 300-dpi pixels.

## Metadata interface (local sidecar only)

Pillow reads actual page tags and data, not a thumbnail or an 8-bit preview. Each
selected page must have BitsPerSample=16, one sample/pixel, unsigned SampleFormat,
MINISBLACK photometric, orientation=1 and 2D unsigned 2-byte array. Other modes
are blocked rather than silently inverted, rotated, converted or flattened.

Either embed supported OME-XML in TIFF ImageDescription, or supply a local
normalized sidecar: `image.json` or `image.tif.json` (both present is ambiguous,
unless sample.metadata_file explicitly selects the true source). Example fields:

```json
{
  "sample_id": "control",
  "bit_depth": 12,
  "physical_pixel_size": {"x": 200, "y": 300, "unit": "nm"},
  "planes": [
    {"page": 0, "channel": "Marker", "sample_id": "control"},
    {"page": 1, "channel": "Nucleus", "sample_id": "control"}
  ]
}
```

Physical x and y are both required; units can use shared unit or separate unit_x
and unit_y. Accepted exact spellings: um, µm, μm, micrometer, micrometre, nm, pm,
mm, cm, m, Å, angstrom. Missing/unknown units or nonpositive values block.
bit_depth is meaningful integer bits 1..16; raw storage must still be 16 bits.
Observed values must fit the declared bits. Optional shape_yx is cross-checked.
Optional sample_id at root/per-plane must match sample selection if present;
otherwise sample identity comes from the explicit source-backed figure mapping.

For a **different real sidecar schema**, normalize it into `sample.metadata`
(the object above), and provide `sample.metadata_sources` as nonempty objects
with path and exact anchor into the *original* metadata. Do not write a fake
sidecar next to original input or merely copy the example values. metadata and
metadata_file cannot both be supplied. The core records hashes/anchors and still
cross-checks native OME if present. It cannot itself prove the semantic accuracy
of a runtime Agent's unfamiliar-schema translation.

OME support: one Image/Pixels, Type=uint16, scalar Channels, SizeZ=SizeT=1,
valid DimensionOrder, local TiffData with implicit default or explicit IFD,
FirstC and PlaneCount. Channel Name (else ID) must match selected channel ids.
OME PhysicalSizeX/Y are required; omitted unit uses the OME schema's micrometer
default, not a TIFF-resolution guess. SignificantBits defaults to uint16's 16.
SizeX/Y, IFD/channel bounds and uniqueness are checked. XML DTD/entities are
rejected. If both OME and sidecar/adapted metadata exist, physical values, bits
and selected page channel names must agree (physical rel_tol 1e-9); contradictions
block. Z/T stacks, multiple OME Images, UUID/external TIFF references, RGB, Z/T
projections and external OME-XML files need an explicit verified runtime extension.
The shipped parser never chooses a plane or projection silently.

## Actual output contract adaptation

The core always writes the actual runtime outputs itself: figure.svg, figure.pdf, figure.png, figure_info.json and result.json. When an Agent-authored runtime adapter is supplied, the core invokes its result mapper and validator before writing the contract-shaped result.json, and enforces exact case_id preservation using CASE_ID_PATH. Without an adapter, it still writes result.json but marks it local/nonofficial; it is not claimed to be platform-compliant.

Without adapter, the core still writes actual figure_info.json and result.json, but both carry an explicitly local/nonofficial schema marker; result
is an explicitly local runtime record including case_id, parse_status,
case_status, missing_information, absolute source/output paths, SHA-256 hashes,
versions, plan, metadata/ranges/bars/geometry and itemized verification. Local
completed means the deterministic gates passed, not official schema compliance
or a performed visual inspection. `visual_review=not_performed` is honest.

If the real case has a schema/contract:

1. Read all required keys, types, enums, nesting, file/path conventions and
   schema version, including figure_info requirements. Keep exact case_id.
2. Author output/runtime_adapter.py with normalize if needed. Its
   CONTRACT_SOURCE names an actual input-root contract/schema/task file; the
   core hashes it, but a hash alone is not schema validation.
3. Implement make_result(report), validate_result(result), and CASE_ID_PATH: a list/tuple of object keys/array indices locating the real result case_id. The core independently compares that value and exact JSON type with the source case_id; a result that omits or changes it is rejected even if the adapter validator says valid. Map LOCAL statuses
   to the exact official enum. Validate required fields, their values/types,
   files and schema version; failure must raise. Do not add arbitrary official
   fields or empty placeholder values. A validator that simply returns True
   without checking the real contract is not acceptable.
4. If needed, implement make_figure_info(report) and validate_figure_info(info).
   This optional second mapping is used instead of the local figure_info schema.
   Preserve scientific provenance/verification in permitted real fields or a
   contract-authorized auxiliary runtime record. Never discard the evidence.
5. The core writes figure_info before calling the result validator, so artifact
   existence checks can include it. Official completion flag becomes true only
   after actual result validation. If adaptation fails, keep scientific outputs
   but record blocked/failed and explicit local failure record; fix before claiming
   official completion. Even an official adapter cannot assert biological truth.
6. Inspect real PNG and PDF, add actual findings to permitted result fields,
   and revalidate. Do not change raw images, display ranges or scale calculations
   to hide a failure. Never hand-edit an artifact without updating the record.

The example adapter file is deliberately fail-closed until edited by the runtime
Agent. It does NOT run on every ordinary invocation and is NOT an official schema.
