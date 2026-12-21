"""Bounded, deterministic microscopy primitives with flexible OME-XML & sidecar support."""
import sys
sys.dont_write_bytecode = True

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


_UNIT_TO_UM = {
    'um': 1.0, 'µm': 1.0, 'μm': 1.0, 'micrometer': 1.0, 'micrometers': 1.0,
    'micrometre': 1.0, 'micrometres': 1.0, 'micron': 1.0, 'microns': 1.0,
    'nm': 0.001, 'nanometer': 0.001, 'nanometers': 0.001, 'nanometre': 0.001, 'nanometres': 0.001,
    'pm': 0.000001, 'picometer': 0.000001, 'picometers': 0.000001,
    'mm': 1000.0, 'millimeter': 1000.0, 'millimeters': 1000.0, 'millimetre': 1000.0, 'millimetres': 1000.0,
    'cm': 10000.0, 'centimeter': 10000.0, 'centimeters': 10000.0, 'centimetre': 10000.0, 'centimetres': 10000.0,
    'm': 1e6, 'meter': 1e6, 'meters': 1e6, 'metre': 1e6, 'metres': 1e6,
    'å': 0.0001, 'Å': 0.0001, 'angstrom': 0.0001, 'angstroms': 0.0001,
}


def canonical_unit(unit):
    if not isinstance(unit, str):
        return unit
    s = unit.strip()
    if s in _UNIT_TO_UM:
        return s
    low = s.lower()
    if low in _UNIT_TO_UM:
        return low
    return s


def um(value, unit):
    u = canonical_unit(unit)
    require(u in _UNIT_TO_UM, f'Unknown physical unit: {unit!r}')
    return number(value, 'physical size', True) * _UNIT_TO_UM[u]


def calibrated(meta):
    require(isinstance(meta, dict), 'Metadata must be an object')
    require('physical_pixel_size' in meta and 'bit_depth' in meta and 'planes' in meta,
            'Metadata needs physical_pixel_size, bit_depth, planes')
    p = meta['physical_pixel_size']
    require(isinstance(p, dict), 'physical_pixel_size must be an object')
    x = um(p['x'], p.get('unit_x', p.get('unit')))
    y = um(p['y'], p.get('unit_y', p.get('unit')))
    bits = meta['bit_depth']
    require(type(bits) is int and 1 <= bits <= 16, 'Meaningful bit_depth must be integer 1..16')
    return x, y, bits


def _iter_meta_dicts(meta):
    """Yield meta and known nested metadata dicts for flexible organizer lookup."""
    if not isinstance(meta, dict):
        return
    yield meta
    for k in ('metadata', 'pixels', 'Pixels', 'calibration', 'microscope', 'acquisition', 'image', 'physical'):
        sub = meta.get(k)
        if isinstance(sub, dict):
            yield sub


def extract_pixel_size(meta):
    """Extract canonical physical_pixel_size dict from flexible organizer metadata."""
    if not isinstance(meta, dict):
        return None
    for d in _iter_meta_dicts(meta):
        # 1. Canonical physical_pixel_size dict
        pps = d.get('physical_pixel_size')
        if isinstance(pps, dict) and 'x' in pps:
            ux = pps.get('unit_x', pps.get('unit', d.get('pixel_size_unit', d.get('unit'))))
            uy = pps.get('unit_y', pps.get('unit', ux))
            vy = pps.get('y', pps['x'])
            if ux is not None and uy is not None:
                return {'x': number(pps['x'], 'pixel_size x', True),
                        'y': number(vy, 'pixel_size y', True),
                        'unit_x': str(ux), 'unit_y': str(uy)}
        # 2. OME-style PhysicalSizeX / PhysicalSizeY
        if 'PhysicalSizeX' in d or 'physical_size_x' in d:
            vx = d.get('PhysicalSizeX', d.get('physical_size_x'))
            vy = d.get('PhysicalSizeY', d.get('physical_size_y', vx))
            ux = d.get('PhysicalSizeXUnit', d.get('physical_size_x_unit',
                       d.get('PhysicalSizeUnit', d.get('pixel_size_unit', d.get('unit', 'µm')))))
            uy = d.get('PhysicalSizeYUnit', d.get('physical_size_y_unit', ux))
            if vx is not None:
                return {'x': number(float(vx), 'PhysicalSizeX', True),
                        'y': number(float(vy), 'PhysicalSizeY', True),
                        'unit_x': str(ux), 'unit_y': str(uy)}
        # 3. Unit-suffixed keys (um, nm, mm)
        for suffix, unit in (
            ('um', 'um'), ('µm', 'um'), ('μm', 'um'), ('micron', 'um'), ('microns', 'um'),
            ('nm', 'nm'), ('mm', 'mm'), ('cm', 'cm'),
        ):
            kx = f'pixel_size_x_{suffix}'
            ky = f'pixel_size_y_{suffix}'
            if kx in d or ky in d:
                vx = d.get(kx, d.get(ky))
                vy = d.get(ky, vx)
                return {'x': number(float(vx), kx, True), 'y': number(float(vy), ky, True), 'unit': unit}
            for key in (f'pixel_size_{suffix}', f'{suffix}_per_pixel', f'voxel_size_{suffix}',
                        f'spacing_{suffix}', f'pixel_spacing_{suffix}', f'physical_pixel_size_{suffix}'):
                if key in d and d[key] is not None:
                    val = d[key]
                    if isinstance(val, (int, float)) and not isinstance(val, bool):
                        v = number(val, key, True)
                        return {'x': v, 'y': v, 'unit': unit}
                    if isinstance(val, (list, tuple)) and len(val) >= 1:
                        vx = number(val[0], key, True)
                        vy = number(val[1] if len(val) >= 2 else val[0], key, True)
                        return {'x': vx, 'y': vy, 'unit': unit}
                    if isinstance(val, dict) and ('x' in val or 'dx' in val):
                        vx = number(val.get('x', val.get('dx')), key, True)
                        vy = number(val.get('y', val.get('dy', vx)), key, True)
                        return {'x': vx, 'y': vy, 'unit': unit}
        # 4. Generic pixel_size / pixel_spacing / voxel_size + sibling unit
        for key in ('pixel_size', 'physical_pixel_size', 'pixel_spacing', 'voxel_size', 'spacing', 'resolution'):
            if key not in d or d[key] is None:
                continue
            val = d[key]
            sibling_unit = (d.get('pixel_size_unit') or d.get('physical_unit') or d.get('size_unit')
                            or d.get('unit') or d.get('units'))
            if isinstance(val, dict):
                vx = val.get('x', val.get('dx', val.get('width', val.get('value', val.get('size')))))
                vy = val.get('y', val.get('dy', val.get('height', vx)))
                ux = val.get('unit_x', val.get('unit', val.get('units', sibling_unit)))
                uy = val.get('unit_y', val.get('unit', val.get('units', ux)))
                if vx is not None and ux is not None:
                    return {'x': number(float(vx), key, True), 'y': number(float(vy), key, True),
                            'unit_x': str(ux), 'unit_y': str(uy)}
            elif isinstance(val, (int, float)) and not isinstance(val, bool) and sibling_unit is not None:
                v = number(val, key, True)
                return {'x': v, 'y': v, 'unit': str(sibling_unit)}
            elif isinstance(val, (list, tuple)) and len(val) >= 1 and sibling_unit is not None:
                vx = number(val[0], key, True)
                vy = number(val[1] if len(val) >= 2 else val[0], key, True)
                return {'x': vx, 'y': vy, 'unit': str(sibling_unit)}
    return None


def extract_bit_depth(meta, default=None):
    """Extract meaningful integer bit depth 1..16 from flexible metadata."""
    if not isinstance(meta, dict):
        return default
    for d in _iter_meta_dicts(meta):
        for key in ('bit_depth', 'SignificantBits', 'significant_bits', 'effective_bit_depth',
                    'effective_bits', 'bits_per_sample', 'BitsPerSample', 'bits',
                    'dynamic_range_bits', 'sensor_bit_depth'):
            if key in d and d[key] is not None:
                val = d[key]
                if isinstance(val, str) and val.strip().isdigit():
                    val = int(val.strip())
                require(type(val) is int and 1 <= val <= 16, 'Meaningful bit_depth must be integer 1..16')
                return val
        dtype = d.get('dtype') or d.get('Type') or d.get('pixel_type')
        if isinstance(dtype, str):
            low = dtype.strip().lower()
            if low in ('uint16', 'u2', '16-bit', '16bit'):
                return 16
            if low in ('uint12', '12-bit', '12bit'):
                return 12
    return default


def _parse_int_page(val):
    if isinstance(val, bool):
        return None
    if isinstance(val, int):
        return val
    if isinstance(val, str) and val.strip().isdigit():
        return int(val.strip())
    return None


def extract_planes(meta, nframes=None):
    """Extract canonical [{'page': int, 'channel': str, ...}] from flexible metadata."""
    if not isinstance(meta, dict):
        return None
    for d in _iter_meta_dicts(meta):
        for key in ('planes', 'channels', 'channel_names', 'channel_order', 'channel_list',
                    'channel_map', 'plane_map', 'page_map'):
            raw = d.get(key)
            if raw is None:
                continue
            planes = []
            if isinstance(raw, list) and raw:
                if all(isinstance(item, str) and item.strip() for item in raw):
                    planes = [{'page': i, 'channel': item.strip()} for i, item in enumerate(raw)]
                elif all(isinstance(item, dict) for item in raw):
                    for i, item in enumerate(raw):
                        ch = (item.get('channel') or item.get('name') or item.get('id')
                              or item.get('label') or item.get('marker') or item.get('fluor')
                              or item.get('fluorophore'))
                        if not isinstance(ch, str) or not ch.strip():
                            continue
                        pg = None
                        for pk in ('page', 'ifd', 'index', 'page_index', 'channel_index', 'frame', 'slice', 'plane'):
                            if pk in item and item[pk] is not None:
                                pg = _parse_int_page(item[pk])
                                break
                        if pg is None:
                            pg = i
                        entry = {'page': pg, 'channel': ch.strip()}
                        if 'sample_id' in item:
                            entry['sample_id'] = item['sample_id']
                        planes.append(entry)
            elif isinstance(raw, dict) and raw:
                # Could be {'DAPI': 0, 'GFP': 1} or {'0': 'DAPI', '1': 'GFP'} or {'DAPI': {'page': 0}}
                keys_are_ints = all(_parse_int_page(k) is not None for k in raw)
                if keys_are_ints:
                    for k, v in raw.items():
                        pg = _parse_int_page(k)
                        ch = v.get('channel', v.get('name', v.get('id'))) if isinstance(v, dict) else v
                        if isinstance(ch, str) and ch.strip():
                            planes.append({'page': pg, 'channel': ch.strip()})
                else:
                    for i, (k, v) in enumerate(raw.items()):
                        if not isinstance(k, str) or not k.strip():
                            continue
                        pg = _parse_int_page(v)
                        if pg is None and isinstance(v, dict):
                            for pk in ('page', 'ifd', 'index', 'page_index', 'channel_index', 'plane'):
                                if pk in v and v[pk] is not None:
                                    pg = _parse_int_page(v[pk])
                                    break
                        if pg is not None:
                            planes.append({'page': pg, 'channel': k.strip()})
            if planes:
                # If all pages are 1..nframes and 0 is absent, normalize 1-based page indices.
                if nframes is not None:
                    pgs = [p['page'] for p in planes]
                    if min(pgs) == 1 and max(pgs) == nframes and 0 not in pgs:
                        for p in planes:
                            p['page'] -= 1
                planes.sort(key=lambda p: p['page'])
                return planes
    return None


def normalize_sidecar_metadata(raw_meta, nframes=None, strict=True):
    """Normalize local or organizer sidecar JSON into canonical metadata dict."""
    require(isinstance(raw_meta, dict), 'Metadata must be an object')
    if strict and {'physical_pixel_size', 'bit_depth', 'planes'} <= set(raw_meta):
        return raw_meta
    pps = extract_pixel_size(raw_meta)
    bits = extract_bit_depth(raw_meta, default=None)
    planes = extract_planes(raw_meta, nframes=nframes)
    out = dict(raw_meta)
    if pps is not None:
        out['physical_pixel_size'] = pps
    if bits is not None:
        out['bit_depth'] = bits
    if planes is not None:
        out['planes'] = planes
    return out


def ome_metadata(xml, nframes=None):
    """Single-file scalar-C OME, Z=T=1. Supports explicit TiffData or default sequential IFDs."""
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
    px_type = a.get('Type', 'uint16')
    require(px_type.lower() == 'uint16', 'OME Type must be uint16')
    size_z = int(a.get('SizeZ', '1'))
    size_t = int(a.get('SizeT', '1'))
    require(size_z == 1 and size_t == 1,
            'OME Z/T >1 requires explicit runtime plane adaptation; no silent projection')
    dim_order = a.get('DimensionOrder', 'XYCZT')
    require(dim_order in ('XYZCT', 'XYZTC', 'XYCZT', 'XYCTZ', 'XYTCZ', 'XYTZC'),
            'Invalid OME DimensionOrder')
    channels = [e for e in px if local(e) == 'Channel']
    size_c = int(a.get('SizeC', str(len(channels))))
    if channels:
        require(len(channels) == size_c, 'OME scalar channel count mismatch')
        names = [e.attrib.get('Name') or e.attrib.get('Fluor') or e.attrib.get('ID') for e in channels]
        require(all(names) and len(set(names)) == len(names), 'Ambiguous OME channel names')
        require(all(int(e.attrib.get('SamplesPerPixel', '1')) == 1 for e in channels),
                'OME packed RGB channels not supported')
    else:
        require(size_c > 0, 'OME has no channels')
        names = [f'Channel_{i}' for i in range(size_c)]
    planes = []
    td = [e for e in px if local(e) == 'TiffData']
    if td:
        for element in td:
            for child in element:
                if local(child) == 'UUID' and child.attrib.get('FileName'):
                    raise Blocked('External UUID OME references require runtime adaptation')
                elif local(child) != 'UUID':
                    raise Blocked('External UUID OME references require runtime adaptation')
            d = element.attrib
            require(int(d.get('FirstZ', 0)) == 0 and int(d.get('FirstT', 0)) == 0,
                    'OME FirstZ/FirstT must be zero')
            start = int(d.get('IFD', d.get('FirstC', 0)))
            first = int(d.get('FirstC', 0))
            count = int(d.get('PlaneCount', 1 if ('IFD' in d or 'FirstC' in d) else len(names)))
            require(start >= 0 and first >= 0 and count > 0 and first + count <= len(names),
                    'OME TiffData channel bounds invalid')
            planes.extend({'page': start + i, 'channel': names[first + i]} for i in range(count))
    else:
        planes = [{'page': i, 'channel': names[i]} for i in range(len(names))]
    require(len(planes) == len(names) and len({p['page'] for p in planes}) == len(planes)
            and len({p['channel'] for p in planes}) == len(names),
            'OME TiffData incomplete or duplicated')
    require('PhysicalSizeX' in a, 'OME missing PhysicalSizeX')
    phys_x = float(a['PhysicalSizeX'])
    phys_y = float(a.get('PhysicalSizeY', a['PhysicalSizeX']))
    unit_x = a.get('PhysicalSizeXUnit', 'µm')
    unit_y = a.get('PhysicalSizeYUnit', unit_x)
    meta = {
        'physical_pixel_size': {'x': phys_x, 'y': phys_y, 'unit_x': unit_x, 'unit_y': unit_y},
        'bit_depth': int(a.get('SignificantBits', 16)),
        'planes': planes,
    }
    if 'SizeY' in a and 'SizeX' in a:
        meta['shape_yx'] = [int(a['SizeY']), int(a['SizeX'])]
    calibrated(meta)
    return meta


def _parse_imagej_description(description, tag_v2, nframes):
    """Parse ImageJ TIFF description + XResolution/YResolution when unit is explicitly present."""
    if not description or 'ImageJ=' not in description:
        return None
    kv = {}
    for line in description.splitlines():
        if '=' in line:
            k, v = line.split('=', 1)
            kv[k.strip()] = v.strip()
    unit = kv.get('unit')
    if not unit or canonical_unit(unit) not in _UNIT_TO_UM:
        return None
    xres = tag_v2.get(282)
    yres = tag_v2.get(283, xres)
    if not xres:
        return None
    try:
        xr = float(xres)
        yr = float(yres) if yres else xr
    except (TypeError, ValueError):
        return None
    if xr <= 0 or yr <= 0:
        return None
    px, py = 1.0 / xr, 1.0 / yr
    meta = {
        'physical_pixel_size': {'x': px, 'y': py, 'unit': unit},
        'bit_depth': 16,
    }
    return meta


def _read_description_metadata(description, tag_v2, nframes):
    """Parse OME-XML, embedded JSON, or ImageJ metadata from TIFF ImageDescription."""
    if isinstance(description, bytes):
        description = description.decode('utf-8', errors='replace')
    if not isinstance(description, str) or not description.strip():
        return None, None
    s = description.strip()
    if '<OME' in s or ':OME' in s:
        return ome_metadata(s, nframes=nframes), ('OME-XML', s)
    if s.startswith('{') and s.endswith('}'):
        try:
            obj = json.loads(s)
            if isinstance(obj, dict):
                norm = normalize_sidecar_metadata(obj, nframes=nframes, strict=False)
                return norm, ('TIFF-JSON', s)
        except json.JSONDecodeError:
            pass
    ij = _parse_imagej_description(s, tag_v2, nframes)
    if ij is not None:
        return ij, ('ImageJ-TIFF', s)
    return None, None


def _try_tifffile_open(path):
    """Optional tifffile helper if installed (never required)."""
    try:
        import tifffile
    except ImportError:
        return None
    try:
        tf = tifffile.TiffFile(str(path))
        return tf
    except Exception:
        return None


def probe_tiff_metadata(path, Image):
    """Inspect a TIFF file's frame count, shape, and embedded OME/JSON/ImageJ metadata."""
    path = Path(path)
    nframes = 0
    shape_yx = None
    embedded = None
    embedded_kind = None
    try:
        with Image.open(path) as im:
            require(im.format == 'TIFF', f'Not TIFF: {path}')
            nframes = im.n_frames
            shape_yx = [im.size[1], im.size[0]]
            desc = im.tag_v2.get(270, '')
            embedded, kind_info = _read_description_metadata(desc, im.tag_v2, nframes)
            if kind_info is not None:
                embedded_kind = kind_info[0]
    except Exception:
        tf = _try_tifffile_open(path)
        if tf is None:
            raise
        with tf:
            nframes = len(tf.pages)
            shape_yx = list(tf.pages[0].shape[:2])
            desc = tf.ome_metadata or getattr(tf.pages[0], 'description', '') or ''
            embedded, kind_info = _read_description_metadata(desc, {}, nframes)
            if kind_info is not None:
                embedded_kind = kind_info[0]
    return {'nframes': nframes, 'shape_yx': shape_yx, 'embedded': embedded, 'embedded_kind': embedded_kind}


def _match_channel_name(target, available, strict=True):
    """Match requested channel name against metadata channel name."""
    if target == available:
        return True
    if not strict and isinstance(target, str) and isinstance(available, str):
        return target.strip().lower() == available.strip().lower()
    return False


def _merge_metadata_layers(primary, secondary, nframes):
    """Fill missing fields in primary metadata from secondary metadata (organizer mode only)."""
    if primary is None:
        return secondary
    if secondary is None:
        return primary
    out = dict(secondary)
    out.update({k: v for k, v in primary.items() if v is not None})
    if 'physical_pixel_size' not in out:
        pps = extract_pixel_size(primary) or extract_pixel_size(secondary)
        if pps is not None:
            out['physical_pixel_size'] = pps
    if 'bit_depth' not in out:
        bits = extract_bit_depth(primary) or extract_bit_depth(secondary)
        if bits is not None:
            out['bit_depth'] = bits
    if 'planes' not in out:
        planes = extract_planes(primary, nframes=nframes) or extract_planes(secondary, nframes=nframes)
        if planes is not None:
            out['planes'] = planes
    return out


def _read_page_array_pillow(im, page, key, np):
    im.seek(page)
    tag = im.tag_v2
    bps = tag.get(258)
    bps = tuple(bps) if isinstance(bps, (list, tuple)) else (bps,)
    require(bps == (16,) and tag.get(277, 1) == 1 and tag.get(262, 1) == 1
            and tag.get(274, 1) == 1 and tag.get(339, 1) in (1, (1,)),
            f'Need unsigned 16-bit MINISBLACK scalar orientation=1 TIFF page: {key}')
    arr = np.asarray(im)
    require(arr.ndim == 2 and arr.dtype.kind == 'u' and arr.dtype.itemsize == 2,
            f'Not uint16 gray array: {key}')
    return np.array(arr, dtype=np.uint16, copy=True)


def _read_page_array_tifffile(tf, page, key, np):
    pg = tf.pages[page]
    require(pg.bitspersample == 16 and pg.samplesperpixel == 1,
            f'Need unsigned 16-bit MINISBLACK scalar orientation=1 TIFF page: {key}')
    arr = pg.asarray()
    require(arr.ndim == 2 and arr.dtype.kind == 'u' and arr.dtype.itemsize == 2,
            f'Not uint16 gray array: {key}')
    return np.array(arr, dtype=np.uint16, copy=True)


def load_sample(root, spec, used, np, Image, strict=True, shared_meta=None):
    path = source(root, spec['file'])
    evidence = [{'path': str(path), 'sha256': sha(path), 'kind': 'raw_tiff'}]
    use_tifffile = False
    tf_obj = None
    try:
        im = Image.open(path)
        require(im.format == 'TIFF', f'Not TIFF: {path}')
        nframes = im.n_frames
        description = im.tag_v2.get(270, '')
        if isinstance(description, bytes):
            description = description.decode('utf-8', errors='replace')
        tag_v2 = im.tag_v2
    except (OSError, EOFError) as exc:
        tf_obj = _try_tifffile_open(path)
        if tf_obj is None:
            raise Blocked(f'TIFF codec/read failure {path}: {exc}') from exc
        use_tifffile = True
        im = None
        nframes = len(tf_obj.pages)
        description = tf_obj.ome_metadata or getattr(tf_obj.pages[0], 'description', '') or ''
        tag_v2 = {}

    try:
        om, embedded_info = _read_description_metadata(description, tag_v2, nframes)
        if embedded_info is not None and embedded_info[0] != 'OME-XML':
            embedded_non_ome = om
            om = None
        else:
            embedded_non_ome = None

        metadata = spec.get('metadata')
        if metadata is not None:
            refs = spec.get('metadata_sources', [])
            if strict:
                require(refs, 'Adapted metadata must name real metadata_sources')
            for ref in refs:
                rp = source(root, ref['path'])
                require(bool(ref.get('anchor')), 'Adapted metadata source needs JSON/XML anchor')
                evidence.append({'path': str(rp), 'sha256': sha(rp),
                                 'anchor': ref['anchor'], 'kind': 'adapted_metadata'})
            metadata = normalize_sidecar_metadata(metadata, nframes=nframes, strict=strict)
        else:
            if 'metadata_file' in spec:
                candidates = [source(root, spec['metadata_file'])]
            else:
                cands = [path.with_suffix('.json'), Path(str(path) + '.json')]
                if not strict:
                    low_name = path.name.lower()
                    for ome_ext in ('.ome.tif', '.ome.tiff'):
                        if low_name.endswith(ome_ext):
                            cands.append(path.parent / (path.name[:-len(ome_ext)] + '.json'))
                candidates = list(dict.fromkeys(p for p in cands if p.is_file()))
            require(len(candidates) <= 1, f'Ambiguous sidecars for {path.name}')
            if candidates:
                candidates[0] = source(root, str(candidates[0]))
                raw_sidecar = read_json(candidates[0])
                metadata = normalize_sidecar_metadata(raw_sidecar, nframes=nframes, strict=strict)
                evidence.append({'path': str(candidates[0]), 'sha256': sha(candidates[0]),
                                 'kind': 'sidecar', 'anchor': '/'})

        if not strict:
            if embedded_non_ome is not None:
                metadata = _merge_metadata_layers(metadata, embedded_non_ome, nframes)
                evidence.append({'path': str(path), 'sha256': evidence[0]['sha256'],
                                 'kind': embedded_info[0], 'anchor': 'ImageDescription'})
            if om is not None and metadata is not None:
                # Merge missing fields (e.g., sidecar has pixel_size while OME has planes/bit_depth or vice versa)
                if ('physical_pixel_size' not in metadata or 'planes' not in metadata
                        or 'bit_depth' not in metadata):
                    metadata = _merge_metadata_layers(metadata, om, nframes)
            if shared_meta is not None:
                norm_shared = normalize_sidecar_metadata(shared_meta, nframes=nframes, strict=False)
                if metadata is not None:
                    metadata = _merge_metadata_layers(metadata, norm_shared, nframes)
                elif om is None:
                    metadata = norm_shared
                if shared_meta.get('_source_path') and (metadata is not None or om is None):
                    sp = source(root, shared_meta['_source_path'])
                    evidence.append({'path': str(sp), 'sha256': sha(sp),
                                     'kind': 'shared_metadata', 'anchor': '/'})
            # In organizer mode, if planes still missing from metadata but spec['planes'] has explicit map:
            if metadata is not None and 'planes' not in metadata and spec.get('planes'):
                metadata = dict(metadata)
                metadata['planes'] = [{'page': pg, 'channel': ch} for ch, pg in sorted(spec['planes'].items(), key=lambda kv: kv[1])]
            if metadata is not None and 'bit_depth' not in metadata:
                metadata = dict(metadata)
                metadata['bit_depth'] = 16

        require(metadata is not None or om is not None, f'Missing OME/sidecar metadata: {path}')
        if om is not None:
            evidence.append({'path': str(path), 'sha256': evidence[0]['sha256'],
                             'kind': 'OME-XML', 'anchor': 'Image/Pixels', 'xml': description})
        meta = metadata if metadata is not None else om
        x, y, bits = calibrated(meta)
        if strict or 'sample_id' in meta:
            if strict:
                require(meta.get('sample_id', spec['id']) == spec['id'], 'Sidecar sample_id mismatch')
            elif isinstance(meta.get('sample_id'), str) and meta['sample_id'].strip():
                require(meta['sample_id'].strip().lower() == spec['id'].strip().lower()
                        or meta['sample_id'].strip() == Path(spec['file']).stem,
                        'Sidecar sample_id mismatch')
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
            require(all(p['page'] in op and _match_channel_name(p['channel'], op[p['page']], strict=strict)
                        for p in plist),
                    'Conflicting OME/sidecar channel mapping')
        arrays, records = {}, []
        for channel, page in spec['planes'].items():
            require(type(page) is int and 0 <= page < nframes, f'Invalid page for {channel}')
            require(page in bypage and _match_channel_name(channel, bypage[page]['channel'], strict=strict),
                    f'Channel/page mismatch: {spec["id"]}/{channel}/{page}')
            if strict:
                require(bypage[page].get('sample_id', spec['id']) == spec['id'],
                        'Plane sample_id mismatch')
            key = (str(path), page)
            require(key not in used, f'Duplicate raw page reused across mappings: {key}')
            used.add(key)
            if use_tifffile:
                arr = _read_page_array_tifffile(tf_obj, page, key, np)
            else:
                try:
                    arr = _read_page_array_pillow(im, page, key, np)
                except (OSError, EOFError) as exc:
                    tf_fallback = _try_tifffile_open(path)
                    if tf_fallback is None:
                        raise Blocked(f'TIFF codec/read failure {path}: {exc}') from exc
                    with tf_fallback:
                        arr = _read_page_array_tifffile(tf_fallback, page, key, np)
            require(int(arr.max()) < 2 ** bits, 'Pixels exceed declared meaningful bit depth')
            require('shape_yx' not in meta or list(arr.shape) == meta['shape_yx'],
                    'Sidecar shape mismatch')
            require(om is None or 'shape_yx' not in om or list(arr.shape) == om['shape_yx'],
                    'OME SizeX/SizeY mismatch')
            require(not arrays or arr.shape == next(iter(arrays.values())).shape,
                    'Channels of one sample must share shape; no implicit registration')
            arrays[channel] = arr
            records.append({'channel': channel, 'page': page, 'shape_yx': list(arr.shape),
                            'dtype': 'uint16', 'storage_bits': 16, 'meaningful_bits': bits,
                            'min': int(arr.min()), 'max': int(arr.max()),
                            'array_sha256_le_u16': hashlib.sha256(arr.astype('<u2').tobytes()).hexdigest()})
    except (OSError, EOFError) as exc:
        raise Blocked(f'TIFF codec/read failure {path}: {exc}') from exc
    finally:
        if im is not None:
            im.close()
        if tf_obj is not None:
            tf_obj.close()
    require(arrays, 'Sample has no selected planes')
    return arrays, {'id': spec['id'], 'source_file': str(path), 'frame_count': nframes,
                    'unselected_pages': sorted(set(range(nframes)) - set(spec['planes'].values())),
                    'bit_depth': bits,
                    'channel_mapping': dict(spec['planes']),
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


def display_ranges(channels, samples, np, allow_fallback=False):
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
                policy = dict(rule)
            else:
                q = rule['percentiles']
                require(len(q) == 2, 'Percentiles need [low,high]')
                q = [number(v, 'percentile') for v in q]
                require(0 <= q[0] < q[1] <= 100, 'Invalid percentiles')
                lo, hi = [histogram_percentile(hist, v, np) for v in q]
                policy = dict(rule)
                if allow_fallback and lo >= hi:
                    nonzero = np.flatnonzero(hist)
                    lo, hi = float(nonzero[0]), float(nonzero[-1])
                    policy = {'policy': 'pooled_minmax', 'fallback_from': dict(rule)}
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
