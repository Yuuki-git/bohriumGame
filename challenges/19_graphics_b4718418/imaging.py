"""Bounded, deterministic microscopy primitives. No plotting or schema guessing."""
import hashlib
import json
import math
from pathlib import Path
import xml.etree.ElementTree as ET


class Blocked(ValueError):
    """Required metadata, mapping or supported operation is unavailable."""


def require(condition, message):
    if not condition:
        raise Blocked(message)


def sha(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def source(root, name):
    p = Path(name)
    p = p.resolve() if p.is_absolute() else (Path(root) / p).resolve()
    require(p.is_relative_to(Path(root).resolve()), f'Input path escapes input root: {name}')
    require(p.is_file(), f'Missing input file: {p}')
    return p


def read_json(path):
    def pairs(items):
        d = {}
        for key, value in items:
            require(key not in d, f'Duplicate JSON key {key!r} in {path}')
            d[key] = value
        return d
    try:
        return json.loads(Path(path).read_text(encoding='utf-8-sig'),
                          object_pairs_hook=pairs,
                          parse_constant=lambda x: (_ for _ in ()).throw(Blocked(f'Nonfinite JSON: {x}')))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise Blocked(f'Unreadable JSON {path}: {exc}') from exc


def number(value, name, positive=False):
    require(isinstance(value, (int, float)) and not isinstance(value, bool)
            and math.isfinite(value), f'{name} must be finite numeric')
    require(not positive or value > 0, f'{name} must be positive')
    return float(value)


def um(value, unit):
    units = {'um': 1., 'µm': 1., 'μm': 1., 'micrometer': 1., 'micrometre': 1.,
             'nm': .001, 'pm': .000001, 'mm': 1000., 'cm': 10000., 'm': 1e6,
             'Å': .0001, 'angstrom': .0001}
    require(unit in units, f'Unknown physical unit: {unit!r}')
    return number(value, 'physical size', True) * units[unit]


def calibrated(meta):
    require(isinstance(meta, dict), 'Metadata must be an object')
    require('physical_pixel_size' in meta and 'bit_depth' in meta and 'planes' in meta,
            'Metadata needs physical_pixel_size, bit_depth, planes')
    p = meta['physical_pixel_size']
    x = um(p['x'], p.get('unit_x', p.get('unit')))
    y = um(p['y'], p.get('unit_y', p.get('unit')))
    bits = meta['bit_depth']
    require(type(bits) is int and 1 <= bits <= 16, 'Meaningful bit_depth must be integer 1..16')
    return x, y, bits


def ome_metadata(xml):
    """Single-file scalar-C OME, Z=T=1. Explicit IFD/FirstC or legal OME defaults."""
    require('<!DOCTYPE' not in xml.upper() and '<!ENTITY' not in xml.upper(),
            'DTD/entities not accepted in OME-XML')
    try:
        root = ET.fromstring(xml)
    except ET.ParseError as exc:
        raise Blocked(f'Invalid OME XML: {exc}') from exc
    local = lambda e: e.tag.split('}')[-1]
    require(local(root) == 'OME', 'ImageDescription XML is not OME')
    images = [e for e in root if local(e) == 'Image']
    require(len(images) == 1, 'Multiple OME Images need runtime verified adaptation')
    image = images[0]
    pixels = [e for e in image if local(e) == 'Pixels']
    require(len(pixels) == 1, 'OME requires one Pixels element')
    px = pixels[0]
    a = px.attrib
    require(a.get('Type') == 'uint16', 'OME Type must be uint16')
    require(int(a['SizeZ']) == 1 and int(a['SizeT']) == 1,
            'OME Z/T >1 requires explicit runtime plane adaptation; no silent projection')
    require(a.get('DimensionOrder') in ('XYZCT', 'XYZTC', 'XYCZT', 'XYCTZ', 'XYTCZ', 'XYTZC'),
            'Invalid OME DimensionOrder')
    channels = [e for e in px if local(e) == 'Channel']
    require(len(channels) == int(a['SizeC']), 'OME scalar channel count mismatch')
    names = [e.attrib.get('Name', e.attrib.get('ID')) for e in channels]
    require(all(names) and len(set(names)) == len(names), 'Ambiguous OME channel names')
    require(all(int(e.attrib.get('SamplesPerPixel', '1')) == 1 for e in channels),
            'OME packed RGB channels not supported')
    planes = []
    td = [e for e in px if local(e) == 'TiffData']
    require(td, 'OME without TiffData is not a local TIFF mapping')
    for element in td:
        require(len(element) == 0, 'External UUID OME references require runtime adaptation')
        d = element.attrib
        require(int(d.get('FirstZ', 0)) == 0 and int(d.get('FirstT', 0)) == 0,
                'OME FirstZ/FirstT must be zero')
        start = int(d.get('IFD', 0))
        first = int(d.get('FirstC', 0))
        count = int(d.get('PlaneCount', 1 if 'IFD' in d else len(channels)))
        require(start >= 0 and first >= 0 and count > 0 and first + count <= len(channels),
                'OME TiffData channel bounds invalid')
        planes.extend({'page': start + i, 'channel': names[first + i]} for i in range(count))
    require(len(planes) == len(channels) and len({p['page'] for p in planes}) == len(planes)
            and len({p['channel'] for p in planes}) == len(channels),
            'OME TiffData incomplete or duplicated')
    meta = {'physical_pixel_size': {'x': float(a['PhysicalSizeX']),
            'y': float(a['PhysicalSizeY']), 'unit_x': a.get('PhysicalSizeXUnit', 'µm'),
            'unit_y': a.get('PhysicalSizeYUnit', 'µm')},
            'bit_depth': int(a.get('SignificantBits', 16)), 'planes': planes,
            'shape_yx': [int(a['SizeY']), int(a['SizeX'])]}
    calibrated(meta)
    return meta


def load_sample(root, spec, used, np, Image):
    path = source(root, spec['file'])
    evidence = [{'path': str(path), 'sha256': sha(path), 'kind': 'raw_tiff'}]
    try:
        with Image.open(path) as im:
            require(im.format == 'TIFF', f'Not TIFF: {path}')
            nframes = im.n_frames
            description = im.tag_v2.get(270, '')
            if isinstance(description, bytes):
                description = description.decode('utf-8')
            om = ome_metadata(description) if '<OME' in description or ':OME' in description else None
            metadata = spec.get('metadata')
            if metadata is not None:
                refs = spec.get('metadata_sources', [])
                require(refs, 'Adapted metadata must name real metadata_sources')
                for ref in refs:
                    rp = source(root, ref['path'])
                    require(bool(ref.get('anchor')), 'Adapted metadata source needs JSON/XML anchor')
                    evidence.append({'path': str(rp), 'sha256': sha(rp),
                                     'anchor': ref['anchor'], 'kind': 'adapted_metadata'})
            else:
                if 'metadata_file' in spec:
                    candidates = [source(root, spec['metadata_file'])]
                else:
                    candidates = list(dict.fromkeys(p for p in
                        [path.with_suffix('.json'), Path(str(path) + '.json')] if p.is_file()))
                require(len(candidates) <= 1, f'Ambiguous sidecars for {path.name}')
                if candidates:
                    candidates[0] = source(root, str(candidates[0]))
                    metadata = read_json(candidates[0])
                    evidence.append({'path': str(candidates[0]), 'sha256': sha(candidates[0]),
                                     'kind': 'sidecar', 'anchor': '/'})
            require(metadata is not None or om is not None, f'Missing OME/sidecar metadata: {path}')
            if om is not None:
                evidence.append({'path': str(path), 'sha256': evidence[0]['sha256'],
                                 'kind': 'OME-XML', 'anchor': 'Image/Pixels', 'xml': description})
            meta = metadata if metadata is not None else om
            x, y, bits = calibrated(meta)
            require(meta.get('sample_id', spec['id']) == spec['id'], 'Sidecar sample_id mismatch')
            plist = meta['planes']
            require(isinstance(plist, list) and plist, 'Metadata planes must be nonempty list')
            require(all(type(p.get('page')) is int and 0 <= p['page'] < nframes
                        and isinstance(p.get('channel'), str) and p['channel'] for p in plist),
                    'Invalid sidecar page/channel')
            require(len({p['page'] for p in plist}) == len(plist), 'Duplicate metadata page')
            bypage = {p['page']: p for p in plist}
            if om is not None and metadata is not None:
                ox, oy, obits = calibrated(om)
                require(math.isclose(x, ox, rel_tol=1e-9) and math.isclose(y, oy, rel_tol=1e-9)
                        and bits == obits, 'Conflicting OME/sidecar calibration or bit depth')
                op = {p['page']: p['channel'] for p in om['planes']}
                require(all(op.get(p['page']) == p['channel'] for p in plist),
                        'Conflicting OME/sidecar channel mapping')
            arrays, records = {}, []
            for channel, page in spec['planes'].items():
                require(type(page) is int and 0 <= page < nframes, f'Invalid page for {channel}')
                require(page in bypage and bypage[page]['channel'] == channel,
                        f'Channel/page mismatch: {spec["id"]}/{channel}/{page}')
                require(bypage[page].get('sample_id', spec['id']) == spec['id'],
                        'Plane sample_id mismatch')
                key = (str(path), page)
                require(key not in used, f'Duplicate raw page reused across mappings: {key}')
                used.add(key)
                im.seek(page)
                tag = im.tag_v2
                bps = tag.get(258)
                bps = tuple(bps) if isinstance(bps, (list, tuple)) else (bps,)
                require(bps == (16,) and tag.get(277, 1) == 1 and tag.get(262) == 1
                        and tag.get(274, 1) == 1 and tag.get(339, 1) in (1, (1,)),
                        f'Need unsigned 16-bit MINISBLACK scalar orientation=1 TIFF page: {key}')
                arr = np.asarray(im)
                require(arr.ndim == 2 and arr.dtype.kind == 'u' and arr.dtype.itemsize == 2,
                        f'Not uint16 gray array: {key}')
                arr = np.array(arr, dtype=np.uint16, copy=True)
                require(int(arr.max()) < 2 ** bits, 'Pixels exceed declared meaningful bit depth')
                require('shape_yx' not in meta or list(arr.shape) == meta['shape_yx'],
                        'Sidecar shape mismatch')
                require(om is None or list(arr.shape) == om['shape_yx'], 'OME SizeX/SizeY mismatch')
                require(not arrays or arr.shape == next(iter(arrays.values())).shape,
                        'Channels of one sample must share shape; no implicit registration')
                arrays[channel] = arr
                records.append({'channel': channel, 'page': page, 'shape_yx': list(arr.shape),
                                'dtype': 'uint16', 'storage_bits': 16, 'meaningful_bits': bits,
                                'min': int(arr.min()), 'max': int(arr.max()),
                                'array_sha256_le_u16': hashlib.sha256(arr.astype('<u2').tobytes()).hexdigest()})
    except (OSError, EOFError) as exc:
        raise Blocked(f'TIFF codec/read failure {path}: {exc}') from exc
    require(arrays, 'Sample has no selected planes')
    return arrays, {'id': spec['id'], 'source_file': str(path), 'frame_count': nframes,
                    'unselected_pages': sorted(set(range(nframes)) - set(spec['planes'].values())),
                    'physical_pixel_size_original': meta['physical_pixel_size'],
                    'pixel_size_um': [x, y], 'planes': records, 'sources': evidence}


def histogram_percentile(hist, q, np):
    total = int(hist.sum())
    position = (total - 1) * q / 100.
    a, b = math.floor(position), math.ceil(position)
    cum = np.cumsum(hist)
    va = int(np.searchsorted(cum, a + 1))
    vb = int(np.searchsorted(cum, b + 1))
    return va + (vb - va) * (position - a)


def display_ranges(channels, samples, np):
    out = {}
    for ch in channels:
        cid = ch['id']
        rule = ch['range']
        if isinstance(rule, list):
            require(len(rule) == 2, 'Explicit range needs [lo,hi]')
            lo, hi = [number(v, 'display bound') for v in rule]
            policy = {'policy': 'explicit', 'bounds': [lo, hi]}
        else:
            require(rule['policy'] in ('pooled_minmax', 'pooled_percentile'), 'Unknown display policy')
            hist = np.zeros(65536, dtype=np.int64)
            for sample in samples:
                hist += np.bincount(sample[cid].ravel(), minlength=65536)
            if rule['policy'] == 'pooled_minmax':
                nonzero = np.flatnonzero(hist)
                lo, hi = float(nonzero[0]), float(nonzero[-1])
            else:
                q = rule['percentiles']
                require(len(q) == 2, 'Percentiles need [low,high]')
                q = [number(v, 'percentile') for v in q]
                require(0 <= q[0] < q[1] <= 100, 'Invalid percentiles')
                lo, hi = [histogram_percentile(hist, v, np) for v in q]
            policy = dict(rule)
        require(0 <= lo < hi <= 65535, f'Degenerate or out-of-uint16 display range: {cid}')
        out[cid] = {'range': [lo, hi], 'policy': policy, 'gamma': ch.get('gamma', 1),
                    'rgb': ch['rgb'], 'shared_across_samples': True}
    return out


def colorize(arr, channel, np):
    lo, hi = channel['range']
    gray = np.clip((arr.astype(np.float64) - lo) / (hi - lo), 0, 1)
    gray = gray ** (1. / channel['gamma'])
    return gray[:, :, None] * np.asarray(channel['rgb'])[None, None, :]


def compose(rgb_channels, panel, np):
    values = [rgb_channels[c] for c in panel['channels']]
    mode = panel['mode']
    require(mode in ('single', 'add_clip', 'max'), f'Unknown merge mode {mode}')
    require(mode != 'single' or len(values) == 1, 'single panel needs exactly one channel')
    rgb = np.maximum.reduce(values) if mode == 'max' else np.clip(np.sum(values, axis=0), 0, 1)
    return np.floor(rgb * 255 + .5).astype(np.uint8)
