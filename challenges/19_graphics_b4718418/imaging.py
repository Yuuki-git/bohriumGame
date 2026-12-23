"""Microscopy TIFF/OME-XML/sidecar reader, LUT normalization, and scale-bar utilities.

Uses only Python stdlib, Pillow (PIL.Image), and NumPy (no tifffile or scikit-image).
"""
import sys
sys.dont_write_bytecode = True

import html
import json
import math
from pathlib import Path
import xml.etree.ElementTree as ET

import numpy as np
from PIL import Image


_UNIT_TO_UM = {
    'um': 1.0,
    '\u00b5m': 1.0,  # micro sign µm
    '\u03bcm': 1.0,  # Greek small letter mu μm
    'micrometer': 1.0,
    'micrometers': 1.0,
    'micrometre': 1.0,
    'micrometres': 1.0,
    'micron': 1.0,
    'microns': 1.0,
    'nm': 1e-3,
    'nanometer': 1e-3,
    'nanometers': 1e-3,
    'nanometre': 1e-3,
    'nanometres': 1e-3,
    'mm': 1e3,
    'millimeter': 1e3,
    'millimeters': 1e3,
    'millimetre': 1e3,
    'millimetres': 1e3,
    'cm': 1e4,
    'centimeter': 1e4,
    'centimeters': 1e4,
    'centimetre': 1e4,
    'centimetres': 1e4,
    'm': 1e6,
    'meter': 1e6,
    'meters': 1e6,
    'metre': 1e6,
    'metres': 1e6,
}


def _clean_float(val: float) -> float:
    """Remove trailing binary floating-point noise while keeping full precision."""
    return float(f'{val:.12g}')


def _ci_get(mapping: dict, *keys, default=None):
    """Case-insensitive and underscore/hyphen-insensitive dictionary lookup."""
    if not isinstance(mapping, dict):
        return default
    lower_map = {}
    norm_map = {}
    for k, v in mapping.items():
        ks = str(k)
        kl = ks.lower()
        kn = kl.replace('_', '').replace('-', '')
        if kl not in lower_map:
            lower_map[kl] = v
        if kn not in norm_map:
            norm_map[kn] = v
    for key in keys:
        kl = key.lower()
        if kl in lower_map and lower_map[kl] is not None:
            return lower_map[kl]
        kn = kl.replace('_', '').replace('-', '')
        if kn in norm_map and norm_map[kn] is not None:
            return norm_map[kn]
    return default


def parse_physical_size_um(value, unit=None) -> float:
    """Convert a physical pixel size value and unit into micrometers."""
    val = float(value)
    if not math.isfinite(val) or val <= 0:
        raise ValueError(f'Invalid positive physical pixel size: {value!r}')
    if unit is None or str(unit).strip() == '':
        unit_str = '\u00b5m'
    else:
        unit_str = html.unescape(str(unit).strip())
    low = unit_str.lower()
    if low in ('nm', 'nanometer', 'nanometers', 'nanometre', 'nanometres'):
        return _clean_float(val / 1000.0)
    if low in ('um', '\u00b5m', '\u03bcm', 'micrometer', 'micrometers',
               'micrometre', 'micrometres', 'micron', 'microns'):
        return _clean_float(val)
    if low in _UNIT_TO_UM:
        return _clean_float(val * _UNIT_TO_UM[low])
    raise ValueError(f'Unsupported physical size unit: {unit!r}')


def _parse_wavelength_nm(value, unit=None) -> float:
    """Parse emission wavelength into nanometers."""
    val = float(value)
    if not math.isfinite(val) or val <= 0:
        raise ValueError(f'Invalid emission wavelength: {value!r}')
    if unit is not None and str(unit).strip():
        u = html.unescape(str(unit).strip()).lower()
        if u in ('um', '\u00b5m', '\u03bcm', 'micrometer', 'micrometers', 'micrometre', 'micrometres'):
            return _clean_float(val * 1000.0)
    return _clean_float(val)


def _local_tag(elem) -> str:
    tag = elem.tag
    if '}' in tag:
        return tag.split('}', 1)[1]
    return tag


def parse_ome_xml(description, n_frames: int):
    """Parse OME-XML from TIFF ImageDescription tag 270; return None if not OME-XML."""
    if isinstance(description, (tuple, list)):
        description = description[0] if description else None
    if description is None:
        return None
    if isinstance(description, bytes):
        description = description.decode('utf-8', errors='replace')
    if not isinstance(description, str):
        return None
    text = description.replace('\x00', '').strip()
    if not text or '<' not in text:
        return None
    try:
        root = ET.fromstring(text)
    except ET.ParseError:
        return None
    if _local_tag(root) != 'OME':
        return None

    image_elem = None
    for child in root:
        if _local_tag(child) == 'Image':
            image_elem = child
            break
    if image_elem is None:
        return None

    pixels_elem = None
    for child in image_elem:
        if _local_tag(child) == 'Pixels':
            pixels_elem = child
            break
    if pixels_elem is None:
        return None

    attrs = pixels_elem.attrib
    phys_raw = _ci_get(attrs, 'PhysicalSizeX', 'PhysicalSizeY')
    if phys_raw is None:
        raise ValueError('OME-XML Pixels element missing PhysicalSizeX')
    phys_unit = _ci_get(attrs, 'PhysicalSizeXUnit', 'PhysicalSizeYUnit', default='\u00b5m')
    pixel_size_um = parse_physical_size_um(phys_raw, phys_unit)

    sig_bits_raw = _ci_get(attrs, 'SignificantBits', default=16)
    bit_depth = int(round(float(sig_bits_raw)))

    ch_elems = [el for el in pixels_elem if _local_tag(el) == 'Channel']
    if not ch_elems:
        raise ValueError('OME-XML Pixels element has no Channel children')

    channels = []
    for idx, ch_el in enumerate(ch_elems):
        ca = ch_el.attrib
        name = _ci_get(ca, 'Name', 'Fluor', 'ID', default=f'Channel {idx + 1}')
        name = str(name).strip()
        em_raw = _ci_get(ca, 'EmissionWavelength')
        if em_raw is None:
            raise ValueError(f'OME-XML Channel {name!r} missing EmissionWavelength')
        em_unit = _ci_get(ca, 'EmissionWavelengthUnit', default='nm')
        channels.append({
            'name': name,
            'emission_nm': _parse_wavelength_nm(em_raw, em_unit),
            'page': idx,
        })

    # Respect explicit TiffData FirstC -> IFD mapping when complete and bijective.
    td_elems = [el for el in pixels_elem if _local_tag(el) == 'TiffData']
    if td_elems:
        c_to_ifd = {}
        explicit_valid = True
        for td in td_elems:
            ta = td.attrib
            if 'IFD' not in ta or 'FirstC' not in ta:
                explicit_valid = False
                break
            first_c = int(ta['FirstC'])
            ifd = int(ta['IFD'])
            plane_count = int(ta.get('PlaneCount', '1'))
            if plane_count < 1:
                explicit_valid = False
                break
            for offset in range(plane_count):
                c_idx = first_c + offset
                p_idx = ifd + offset
                if c_idx in c_to_ifd or not (0 <= c_idx < len(channels)) or not (0 <= p_idx < n_frames):
                    explicit_valid = False
                    break
                c_to_ifd[c_idx] = p_idx
            if not explicit_valid:
                break
        if explicit_valid and len(c_to_ifd) == len(channels) and len(set(c_to_ifd.values())) == len(channels):
            for c_idx, p_idx in c_to_ifd.items():
                channels[c_idx]['page'] = p_idx

    return {
        'source': 'ome-xml',
        'pixel_size_um': pixel_size_um,
        'bit_depth': bit_depth,
        'channels': channels,
    }


def strip_tiff_suffix(filename: str) -> str:
    """Strip .ome.tiff / .ome.tif / .tiff / .tif suffix case-insensitively."""
    low = filename.lower()
    for ext in ('.ome.tiff', '.ome.tif', '.tiff', '.tif'):
        if low.endswith(ext):
            return filename[:-len(ext)]
    return Path(filename).stem


def find_companion_json(tif_path: Path):
    """Locate companion metadata JSON for a plain TIFF file."""
    parent = tif_path.parent
    base = strip_tiff_suffix(tif_path.name)
    candidates = [
        parent / f'{base}.json',
        parent / f'{tif_path.stem}.json',
        parent / f'{tif_path.name}.json',
    ]
    seen = set()
    for cand in candidates:
        key = str(cand).lower()
        if key in seen or cand.name.lower() == 'figure.json':
            continue
        seen.add(key)
        if cand.is_file():
            return cand
    # Case-insensitive fallback scan in same directory (important on Linux).
    target_names = {
        f'{base}.json'.lower(),
        f'{tif_path.stem}.json'.lower(),
        f'{tif_path.name}.json'.lower(),
    }
    target_names.discard('figure.json')
    for entry in sorted(parent.iterdir()):
        if entry.is_file() and entry.name.lower() in target_names:
            return entry
    return None


def parse_companion_json(json_path: Path, n_frames: int) -> dict:
    """Parse companion metadata JSON with case-insensitive keys."""
    raw = json.loads(json_path.read_text(encoding='utf-8-sig'))
    if not isinstance(raw, dict):
        raise ValueError(f'Companion metadata JSON must be an object: {json_path}')

    phys_raw = _ci_get(raw, 'PhysicalSizeX', 'PhysicalSizeY', 'PixelSizeX', 'PixelSize')
    if phys_raw is None:
        raise ValueError(f'Metadata JSON missing PhysicalSizeX: {json_path}')
    phys_unit = _ci_get(
        raw,
        'PhysicalSizeXUnit', 'PhysicalSizeYUnit', 'PhysicalSizeUnit', 'PixelSizeUnit', 'Unit',
        default='\u00b5m',
    )
    pixel_size_um = parse_physical_size_um(phys_raw, phys_unit)

    sig_bits_raw = _ci_get(raw, 'SignificantBits', 'BitDepth', 'BitsPerSample', default=16)
    bit_depth = int(round(float(sig_bits_raw)))

    raw_channels = _ci_get(raw, 'Channels')
    if not isinstance(raw_channels, list) or not raw_channels:
        raise ValueError(f'Metadata JSON missing non-empty Channels list: {json_path}')

    channels = []
    for idx, ch in enumerate(raw_channels):
        if not isinstance(ch, dict):
            raise ValueError(f'Channel entry {idx} in {json_path} must be an object')
        name = _ci_get(ch, 'Name', 'Channel', 'ID', default=f'Channel {idx + 1}')
        name = str(name).strip()
        em_raw = _ci_get(ch, 'EmissionWavelength', 'Emission', 'Wavelength')
        if em_raw is None:
            raise ValueError(f'Channel {name!r} in {json_path} missing EmissionWavelength')
        em_unit = _ci_get(ch, 'EmissionWavelengthUnit', default='nm')
        page_raw = _ci_get(ch, 'Page', 'IFD', 'Index')
        page = int(page_raw) if page_raw is not None else idx
        if not (0 <= page < n_frames):
            raise ValueError(f'Channel {name!r} page {page} out of range 0..{n_frames - 1}')
        channels.append({
            'name': name,
            'emission_nm': _parse_wavelength_nm(em_raw, em_unit),
            'page': page,
        })

    return {
        'source': f'json:{json_path.name}',
        'pixel_size_um': pixel_size_um,
        'bit_depth': bit_depth,
        'channels': channels,
    }


def _frame_to_uint16(im: Image.Image) -> np.ndarray:
    """Convert a single PIL TIFF frame cleanly to a 2D native uint16 array."""
    arr = np.asarray(im)
    if arr.ndim != 2:
        raise ValueError(f'Expected 2D grayscale TIFF page, got shape {arr.shape} (mode={im.mode})')
    if arr.dtype.kind == 'u' and arr.dtype.itemsize == 2:
        return np.array(arr, dtype=np.uint16, copy=True)
    if arr.dtype.kind in ('i', 'u'):
        min_v = int(arr.min())
        max_v = int(arr.max())
        if min_v < 0 or max_v > 65535:
            raise ValueError(f'TIFF pixel range [{min_v}, {max_v}] outside uint16')
        return np.array(arr, dtype=np.uint16, copy=True)
    raise ValueError(f'Unsupported TIFF pixel dtype {arr.dtype} (mode={im.mode})')


def read_tiff_sample(tif_path: Path, sample_name: str) -> dict:
    """Load multi-page 16-bit TIFF and its OME-XML or companion JSON metadata via PIL."""
    tif_path = Path(tif_path)
    if not tif_path.is_file():
        raise FileNotFoundError(f'Missing TIFF file: {tif_path}')

    frames = []
    desc_tag = None
    with Image.open(tif_path) as im:
        n_frames = getattr(im, 'n_frames', 1)
        desc_tag = im.tag_v2.get(270) if hasattr(im, 'tag_v2') else None
        for idx in range(n_frames):
            im.seek(idx)
            frames.append(_frame_to_uint16(im))

    if not frames:
        raise ValueError(f'TIFF contains zero frames: {tif_path}')

    shape_yx = frames[0].shape
    for idx, fr in enumerate(frames[1:], start=1):
        if fr.shape != shape_yx:
            raise ValueError(f'Frame {idx} shape {fr.shape} differs from frame 0 shape {shape_yx} in {tif_path}')

    meta = parse_ome_xml(desc_tag, len(frames))
    if meta is None:
        json_path = find_companion_json(tif_path)
        if json_path is None:
            raise ValueError(f'Neither OME-XML nor companion JSON metadata found for {tif_path.name}')
        meta = parse_companion_json(json_path, len(frames))

    if len(meta['channels']) != len(frames):
        raise ValueError(
            f'Channel metadata count ({len(meta["channels"])}) != TIFF frame count ({len(frames)}) in {tif_path.name}'
        )

    channels_by_exact = {}
    channels_by_lower = {}
    for ch in meta['channels']:
        page = ch['page']
        if not (0 <= page < len(frames)):
            raise ValueError(f'Invalid page index {page} for channel {ch["name"]!r} in {tif_path.name}')
        rec = {
            'name': ch['name'],
            'emission_nm': ch['emission_nm'],
            'page': page,
            'array': frames[page],
        }
        channels_by_exact[ch['name']] = rec
        channels_by_lower[ch['name'].strip().lower()] = rec

    return {
        'name': sample_name,
        'file': tif_path.name,
        'pixel_size_um': meta['pixel_size_um'],
        'bit_depth': meta['bit_depth'],
        'shape_yx': shape_yx,
        'metadata_source': meta['source'],
        'channels_list': meta['channels'],
        'channels_by_exact': channels_by_exact,
        'channels_by_lower': channels_by_lower,
    }


def wavelength_to_rgb(emission_nm: float) -> tuple[float, float, float]:
    """Map emission wavelength (nm) to colorblind-safe fluorescence pseudocolor RGB."""
    if emission_nm < 490.0:
        return (0.0, 0.0, 1.0)  # Blue
    if emission_nm < 560.0:
        return (0.0, 1.0, 0.0)  # Green
    if emission_nm < 640.0:
        return (1.0, 0.0, 1.0)  # Magenta (never red)
    return (1.0, 1.0, 1.0)      # Gray / White


def align_and_sort_channels(loaded_samples: list[dict]) -> list[dict]:
    """Match channels across all samples by name and sort by EmissionWavelength ascending."""
    if not loaded_samples:
        raise ValueError('No samples loaded')

    first = loaded_samples[0]
    canonical = []
    seen_lower = set()
    for ch in first['channels_list']:
        key_exact = ch['name']
        key_lower = key_exact.strip().lower()
        if key_lower in seen_lower:
            raise ValueError(f'Duplicate channel name {key_exact!r} in sample {first["name"]!r}')
        seen_lower.add(key_lower)
        canonical.append({
            'name': key_exact,
            'key_lower': key_lower,
            'emission_nm': ch['emission_nm'],
            'rgb': wavelength_to_rgb(ch['emission_nm']),
        })

    # Verify every sample provides every canonical channel (regardless of TIFF page order).
    for sample in loaded_samples:
        if len(sample['channels_list']) != len(canonical):
            raise ValueError(
                f'Sample {sample["name"]!r} has {len(sample["channels_list"])} channels, '
                f'expected {len(canonical)}'
            )
        for ch in canonical:
            if ch['name'] not in sample['channels_by_exact'] and ch['key_lower'] not in sample['channels_by_lower']:
                raise ValueError(f'Sample {sample["name"]!r} missing channel {ch["name"]!r}')

    canonical.sort(key=lambda c: (c['emission_nm'], c['name']))
    return canonical


def get_sample_channel_array(sample: dict, channel: dict) -> np.ndarray:
    """Retrieve the 2D uint16 pixel array of a canonical channel from a sample."""
    rec = sample['channels_by_exact'].get(channel['name'])
    if rec is None:
        rec = sample['channels_by_lower'][channel['key_lower']]
    return rec['array']


def compute_shared_display_ranges(ordered_channels: list[dict], loaded_samples: list[dict]) -> dict[str, tuple[int, int]]:
    """Compute one shared linear [display_min, display_max] per channel across all samples.

    Guarantees:
      - display_min <= pooled median
      - display_max >= pooled 99th percentile
      - display_max > display_min
    """
    ranges = {}
    for ch in ordered_channels:
        pooled = np.concatenate([
            get_sample_channel_array(sample, ch).ravel()
            for sample in loaded_samples
        ])
        p_med = float(np.median(pooled))
        p_99 = float(np.percentile(pooled, 99.0))
        p_low = float(np.percentile(pooled, 5.0))
        p_high = float(np.percentile(pooled, 99.9))

        dmin = max(0, min(int(math.floor(p_low)), int(math.floor(p_med))))
        dmax = max(int(math.ceil(p_high)), int(math.ceil(p_99)))

        if dmax <= dmin:
            p_min = int(pooled.min())
            p_max = int(pooled.max())
            if p_max > p_min:
                dmin = min(p_min, int(math.floor(p_med)))
                dmax = max(p_max, int(math.ceil(p_99)))
            else:
                dmin = p_min
                dmax = p_min + 1

        # Final mathematical invariant assertions
        if dmin > p_med or dmax < p_99 or dmax <= dmin:
            dmin = int(math.floor(p_med))
            dmax = max(int(math.ceil(p_99)), dmin + 1)

        ranges[ch['name']] = (dmin, dmax)
    return ranges


def normalize_linear(arr: np.ndarray, dmin: float, dmax: float) -> np.ndarray:
    """Strictly linear [dmin, dmax] -> [0, 1] normalization (no gamma)."""
    return np.clip((arr.astype(np.float64) - float(dmin)) / float(dmax - dmin), 0.0, 1.0)


def render_grayscale_rgb_u8(arr: np.ndarray, dmin: float, dmax: float) -> np.ndarray:
    """Render single-channel linear grayscale as lossless RGB uint8 (R=G=B)."""
    norm = normalize_linear(arr, dmin, dmax)
    gray_u8 = np.floor(norm * 255.0 + 0.5).astype(np.uint8)
    return np.stack([gray_u8, gray_u8, gray_u8], axis=-1)


def render_merge_rgb_u8(
    sample: dict,
    ordered_channels: list[dict],
    ranges: dict[str, tuple[int, int]],
) -> np.ndarray:
    """Render additive multi-channel Merge using the exact same shared display ranges."""
    h, w = sample['shape_yx']
    acc = np.zeros((h, w, 3), dtype=np.float64)
    for ch in ordered_channels:
        arr = get_sample_channel_array(sample, ch)
        dmin, dmax = ranges[ch['name']]
        norm = normalize_linear(arr, dmin, dmax)
        r, g, b = ch['rgb']
        if r:
            acc[:, :, 0] += norm * r
        if g:
            acc[:, :, 1] += norm * g
        if b:
            acc[:, :, 2] += norm * b
    acc = np.clip(acc, 0.0, 1.0)
    return np.floor(acc * 255.0 + 0.5).astype(np.uint8)


def choose_scale_bar(width_px: int, pixel_size_um: float) -> tuple[float, float, str]:
    """Select clean 1/2/5 x 10^n scale bar occupying 8%-40% of image width.

    Returns (length_um, length_px, formatted_label) using 'µm' or 'nm'.
    """
    fov_w_um = float(width_px) * float(pixel_size_um)
    candidates = []
    for exp in range(-3, 6):
        scale = 10.0 ** exp
        for mult in (1, 2, 5):
            val_um = mult * scale
            ratio = val_um / fov_w_um
            if 0.08 <= ratio <= 0.40:
                candidates.append((val_um, ratio))

    if not candidates:
        raise ValueError(f'No 1/2/5 x 10^n scale bar fits 8%-40% of FOV width {fov_w_um:.4g} um')

    # Prefer candidates comfortably inside [10%, 35%] and closest in log-space to 20% of image width.
    inner = [c for c in candidates if 0.09 <= c[1] <= 0.36]
    pool = inner if inner else candidates
    best_um, _ = min(pool, key=lambda item: abs(math.log(item[1] / 0.20)))

    length_px = best_um / float(pixel_size_um)
    if best_um >= 1.0 - 1e-12:
        label = f'{int(round(best_um))} \u00b5m'
    else:
        label = f'{int(round(best_um * 1000.0))} nm'
    return _clean_float(best_um), length_px, label
