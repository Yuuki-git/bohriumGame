#!/usr/bin/env python3
"""make_figure.py <input_directory> <output_directory>; see INPUT_INTERFACE.md."""
import sys
sys.dont_write_bytecode = True

import argparse
import base64
import copy
import hashlib
import importlib.util
import io
import json
import math
import os
from pathlib import Path
import re
import tempfile
import xml.etree.ElementTree as ET

from imaging import (
    Blocked, require, sha, source, read_json, number, um, canonical_unit,
    extract_pixel_size, extract_bit_depth, extract_planes,
    normalize_sidecar_metadata, probe_tiff_metadata,
    load_sample, display_ranges, colorize, compose,
)

ARTIFACTS = ('figure.svg', 'figure.pdf', 'figure.png')
RECORDS = ('figure_info.json', 'result.json')

_NAMED_COLORS = {
    'blue': [0.0, 0.0, 1.0], 'b': [0.0, 0.0, 1.0],
    'green': [0.0, 1.0, 0.0], 'g': [0.0, 1.0, 0.0],
    'red': [1.0, 0.0, 0.0], 'r': [1.0, 0.0, 0.0],
    'cyan': [0.0, 1.0, 1.0], 'c': [0.0, 1.0, 1.0], 'aqua': [0.0, 1.0, 1.0],
    'magenta': [1.0, 0.0, 1.0], 'm': [1.0, 0.0, 1.0], 'fuchsia': [1.0, 0.0, 1.0],
    'purple': [0.8, 0.0, 1.0], 'violet': [0.6, 0.0, 1.0],
    'yellow': [1.0, 1.0, 0.0], 'y': [1.0, 1.0, 0.0],
    'orange': [1.0, 0.5, 0.0],
    'white': [1.0, 1.0, 1.0], 'w': [1.0, 1.0, 1.0],
    'gray': [1.0, 1.0, 1.0], 'grey': [1.0, 1.0, 1.0], 'grays': [1.0, 1.0, 1.0],
}

_FALLBACK_PALETTE = [
    [0.0, 0.0, 1.0],
    [0.0, 1.0, 0.0],
    [1.0, 0.0, 0.0],
    [1.0, 0.0, 1.0],
    [0.0, 1.0, 1.0],
    [1.0, 1.0, 0.0],
    [1.0, 1.0, 1.0],
]

_ORGANIZER_RECOGNIZED_ROOT_KEYS = {
    'samples', 'images', 'files', 'rows', 'conditions', 'groups',
    'channels', 'channel_order', 'channel_names', 'channel_list',
    'channel_colors', 'channel_styles', 'luts', 'colors', 'pseudocolors', 'colormap',
    'panels', 'columns', 'cols', 'merge', 'merges', 'include_merge', 'show_merge',
    'merge_channels', 'merge_mode', 'merge_label',
    'scale_bar', 'scalebar', 'scale_bar_um', 'scalebar_um', 'scale_bar_length', 'scale',
    'display_range', 'display_ranges', 'ranges', 'contrast', 'intensity_range',
    'intensity_ranges', 'normalization', 'vmin', 'vmax', 'percentiles', 'gamma',
    'pixel_size', 'physical_pixel_size', 'pixel_size_um', 'pixel_size_nm', 'pixel_size_mm',
    'pixel_spacing', 'voxel_size', 'bit_depth', 'significant_bits',
    'layout', 'grid', 'title', 'figure_title', 'case_id', 'metadata', 'metadata_file',
    'figure', 'config', 'plate', 'spec',
}

_KNOWN_ROOT_KEYS = _ORGANIZER_RECOGNIZED_ROOT_KEYS | {
    'format', 'schema', 'version', 'id', 'name', 'description', 'provenance',
    'unit', 'units', 'pixel_size_unit', 'output', 'dpi',
}

_LOCATION_ALIASES = {
    'lower right': 'lower right', 'lower_right': 'lower right', 'lower-right': 'lower right',
    'bottom right': 'lower right', 'bottom_right': 'lower right', 'bottom-right': 'lower right',
    'br': 'lower right', 'lr': 'lower right', 'se': 'lower right', 'southeast': 'lower right',
    'lower left': 'lower left', 'lower_left': 'lower left', 'lower-left': 'lower left',
    'bottom left': 'lower left', 'bottom_left': 'lower left', 'bottom-left': 'lower left',
    'bl': 'lower left', 'll': 'lower left', 'sw': 'lower left', 'southwest': 'lower left',
    'upper right': 'upper right', 'upper_right': 'upper right', 'upper-right': 'upper right',
    'top right': 'upper right', 'top_right': 'upper right', 'top-right': 'upper right',
    'tr': 'upper right', 'ur': 'upper right', 'ne': 'upper right', 'northeast': 'upper right',
    'upper left': 'upper left', 'upper_left': 'upper left', 'upper-left': 'upper left',
    'top left': 'upper left', 'top_left': 'upper left', 'top-left': 'upper left',
    'tl': 'upper left', 'ul': 'upper left', 'nw': 'upper left', 'northwest': 'upper left',
}


def atomic_json(path, value):
    path = Path(path)
    fd, tmp = tempfile.mkstemp(prefix='.s03-', dir=str(path.parent))
    try:
        with os.fdopen(fd, 'w', encoding='utf-8', newline='\n') as stream:
            stream.write(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + '\n')
            stream.flush()
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def keys(obj, allowed, required, name):
    require(isinstance(obj, dict), f'{name} must be an object')
    require(not (set(obj) - set(allowed)), f'Unknown {name} fields: {set(obj) - set(allowed)}')
    require(set(required) <= set(obj), f'Missing {name} fields: {set(required) - set(obj)}')


def text(value, name):
    require(isinstance(value, str) and value.strip() and '\n' not in value
            and all(ord(c) >= 32 for c in value), f'{name} must be nonempty single-line text')


def is_local_v1(obj):
    return isinstance(obj, dict) and (
        obj.get('format') == 'local-fluorescence-v1'
        or obj.get('schema') == 'local-fluorescence-v1'
    )


def validate_plan(plan, root):
    require(isinstance(plan, dict), 'plan must be an object')
    fmt = plan.get('format', plan.get('schema'))
    require(fmt == 'local-fluorescence-v1',
            'Unknown figure schema: runtime Agent must map actual fields; see INPUT_INTERFACE.md')
    fields = ('format', 'schema', 'case_id', 'samples', 'channels', 'panels', 'scale_bar', 'layout', 'provenance')
    required_root = {'case_id', 'samples', 'channels', 'panels', 'scale_bar', 'provenance'}
    keys(plan, fields, required_root, 'plan')
    if 'format' in plan:
        require(plan['format'] == 'local-fluorescence-v1', 'format must be local-fluorescence-v1')
    if 'schema' in plan:
        require(plan['schema'] == 'local-fluorescence-v1', 'schema must be local-fluorescence-v1')
    require(isinstance(plan['case_id'], (str, int)) and not isinstance(plan['case_id'], bool)
            and plan['case_id'] != '', 'Preserve nonempty actual case_id (string or integer)')
    for key in ('samples', 'channels', 'panels'):
        require(isinstance(plan[key], list) and plan[key], f'{key} must be nonempty list')
    for ch in plan['channels']:
        keys(ch, ('id', 'rgb', 'range', 'gamma'), ('id', 'rgb', 'range'), 'channel')
        text(ch['id'], 'channel id')
        require(isinstance(ch['rgb'], list) and len(ch['rgb']) == 3, 'rgb requires three values')
        require(all(0 <= number(v, 'RGB') <= 1 for v in ch['rgb']) and any(ch['rgb']),
                'RGB must be normalized 0..1, not all zero')
        number(ch.get('gamma', 1), 'gamma', True)
        if isinstance(ch['range'], dict):
            rule = ch['range']
            required = ('policy', 'percentiles') if rule.get('policy') == 'pooled_percentile' else ('policy',)
            keys(rule, required, required, 'display rule')
    ids = [c['id'] for c in plan['channels']]
    require(len(ids) == len(set(ids)), 'Duplicate channel ids')
    for sample in plan['samples']:
        keys(sample, ('id', 'label', 'file', 'planes', 'metadata_file', 'metadata', 'metadata_sources'),
             ('id', 'file', 'planes'), 'sample')
        text(sample['id'], 'sample id')
        text(sample.get('label', sample['id']), 'sample label')
        require(isinstance(sample['planes'], dict) and set(sample['planes']) == set(ids),
                'Each sample must explicitly map exactly the selected channels')
        require(not ('metadata' in sample and 'metadata_file' in sample), 'Choose one sidecar adapter path')
    sids = [s['id'] for s in plan['samples']]
    require(len(sids) == len(set(sids)), 'Duplicate sample ids')
    for panel in plan['panels']:
        keys(panel, ('label', 'channels', 'mode'), ('label', 'channels', 'mode'), 'panel')
        text(panel['label'], 'panel label')
        require(isinstance(panel['channels'], list) and panel['channels']
                and len(panel['channels']) == len(set(panel['channels']))
                and set(panel['channels']) <= set(ids), 'Invalid panel channel subset')
        require(panel['mode'] in ('single', 'add_clip', 'max'), 'Unsupported merge rule')
        require(panel['mode'] != 'single' or len(panel['channels']) == 1, 'single requires one channel')
    require(set(ids) == {c for p in plan['panels'] for c in p['channels']},
            'Selected channel omitted from all panels')
    bar = plan['scale_bar']
    keys(bar, ('length', 'unit', 'color', 'location'), ('length', 'unit', 'color', 'location'), 'scale_bar')
    um(bar['length'], bar['unit'])
    require(bar['color'] in ('white', 'black'), 'Bar color must be explicit white or black')
    require(bar['location'] in ('lower right', 'lower left', 'upper right', 'upper left'),
            'Unsupported bar location')
    layout = plan.get('layout', {})
    keys(layout, ('cell_width_in', 'cell_height_in', 'font_pt', 'row_label_width_in'), (), 'layout')
    for k, v in layout.items():
        number(v, k, True)
    require(layout.get('font_pt', 8) >= 5, 'Font must be at least 5 pt')
    refs = plan['provenance']
    require(isinstance(refs, list) and refs, 'Plan needs real source provenance')
    require({'case_id', 'samples', 'channels', 'panels', 'scale_bar'} <= {r['field'] for r in refs},
            'Provenance must cover case_id, samples, channels, panels, scale_bar')
    evidence = []
    for ref in refs:
        text(ref['field'], 'provenance field')
        text(ref['anchor'], 'provenance anchor')
        path = source(root, ref['path'])
        # For JSON anchors verify that the claimed pointer exists, not just its file.
        if path.suffix.lower() == '.json' and ref['anchor'].startswith('/') and ref['anchor'] != '/':
            value = read_json(path)
            try:
                for token in ref['anchor'][1:].split('/'):
                    token = token.replace('~1', '/').replace('~0', '~')
                    value = value[int(token)] if isinstance(value, list) else value[token]
            except (KeyError, IndexError, ValueError, TypeError) as exc:
                raise Blocked(f'Unresolved source pointer {path}#{ref["anchor"]}') from exc
        evidence.append({**ref, 'path': str(path), 'sha256': sha(path)})
    return evidence


def _clean_single_line(val, fallback):
    if isinstance(val, str):
        s = ' '.join(val.replace('\r', ' ').replace('\n', ' ').split())
        if s:
            return s
    return str(fallback)


def _parse_rgb_color(raw_color):
    """Parse RGB list (0..1 or 0..255), hex string, or color name into normalized [r, g, b]."""
    if raw_color is None:
        return None
    if isinstance(raw_color, (list, tuple)) and len(raw_color) >= 3:
        vals = [number(v, 'RGB') for v in raw_color[:3]]
        if any(v > 1.0 for v in vals) and all(0.0 <= v <= 255.0 for v in vals):
            vals = [v / 255.0 for v in vals]
        require(all(0.0 <= v <= 1.0 for v in vals) and any(v > 0 for v in vals),
                f'Invalid RGB color: {raw_color!r}')
        return [float(v) for v in vals]
    if isinstance(raw_color, dict):
        if all(k in raw_color for k in ('r', 'g', 'b')):
            return _parse_rgb_color([raw_color['r'], raw_color['g'], raw_color['b']])
        for k in ('rgb', 'color', 'hex', 'value'):
            if k in raw_color and raw_color[k] is not None:
                return _parse_rgb_color(raw_color[k])
    if isinstance(raw_color, str):
        s = raw_color.strip().lower()
        if not s:
            return None
        if s in _NAMED_COLORS:
            return list(_NAMED_COLORS[s])
        hx = s[2:] if s.startswith('0x') else (s[1:] if s.startswith('#') else None)
        if hx is not None:
            if len(hx) == 3 and all(c in '0123456789abcdef' for c in hx):
                vals = [int(c * 2, 16) / 255.0 for c in hx]
            elif len(hx) in (6, 8) and all(c in '0123456789abcdef' for c in hx):
                vals = [int(hx[i:i + 2], 16) / 255.0 for i in (0, 2, 4)]
            else:
                raise Blocked(f'Invalid hex color: {raw_color!r}')
            require(any(v > 0 for v in vals), f'Color must not be all black: {raw_color!r}')
            return vals
        try:
            from matplotlib import colors as mcolors
            rgb = list(mcolors.to_rgb(s))
            if any(v > 0 for v in rgb):
                return [float(v) for v in rgb]
        except Exception:
            pass
    raise Blocked(f'Unsupported channel color specification: {raw_color!r}')


def _default_channel_rgb(ch_name, index):
    low = ch_name.strip().lower()
    if any(k in low for k in ('dapi', 'hoechst', 'nucle', 'bfp', '405', 'blue')):
        return [0.0, 0.0, 1.0]
    if any(k in low for k in ('gfp', 'egfp', 'fitc', '488', 'green', 'alexa488', 'af488')):
        return [0.0, 1.0, 0.0]
    if any(k in low for k in ('rfp', 'mcherry', 'cy3', 'tritc', '555', '561', '568', '594', 'texas', 'red', 'phalloidin')):
        return [1.0, 0.0, 0.0]
    if any(k in low for k in ('cy5', '647', '640', 'farred', 'far-red', 'far_red', 'magenta', 'purple')):
        return [1.0, 0.0, 1.0]
    if any(k in low for k in ('cfp', 'cyan', '458')):
        return [0.0, 1.0, 1.0]
    if any(k in low for k in ('yfp', 'yellow', '514')):
        return [1.0, 1.0, 0.0]
    if any(k in low for k in ('bf', 'brightfield', 'dic', 'phase', 'gray', 'grey', 'trans')):
        return [1.0, 1.0, 1.0]
    return list(_FALLBACK_PALETTE[index % len(_FALLBACK_PALETTE)])


def _parse_range_rule(val, bit_depth=None):
    """Parse organizer display range into [lo, hi] or {'policy': ...}."""
    if val is None:
        return None
    if isinstance(val, (list, tuple)) and len(val) == 2:
        lo, hi = number(val[0], 'display min'), number(val[1], 'display max')
        return [lo, hi]
    if isinstance(val, str):
        low = val.strip().lower().replace('-', '_')
        if low in ('minmax', 'min_max', 'pooled_minmax', 'full_range', 'data_minmax'):
            return {'policy': 'pooled_minmax'}
        if low in ('bit_depth', 'full_bit_depth', 'full', 'raw'):
            bits = bit_depth if isinstance(bit_depth, int) and 1 <= bit_depth <= 16 else 16
            return [0.0, float((1 << bits) - 1)]
        if low in ('percentile', 'pooled_percentile', 'auto', 'quantile'):
            return {'policy': 'pooled_percentile', 'percentiles': [1.0, 99.0]}
        m = re.match(r'^(?:p|pct|percentile)?\s*(\d+(?:\.\d+)?)\s*[-_,:]\s*(\d+(?:\.\d+)?)$', low)
        if m:
            return {'policy': 'pooled_percentile', 'percentiles': [float(m.group(1)), float(m.group(2))]}
        return None
    if isinstance(val, dict):
        # Explicit numeric bounds
        lo = next((val[k] for k in ('vmin', 'min', 'low', 'lo', 'black', 'lower') if k in val and val[k] is not None), None)
        hi = next((val[k] for k in ('vmax', 'max', 'high', 'hi', 'white', 'upper') if k in val and val[k] is not None), None)
        if lo is not None and hi is not None:
            return [number(lo, 'vmin'), number(hi, 'vmax')]
        for bk in ('bounds', 'limits', 'range', 'clim', 'window', 'display_range'):
            if bk in val and isinstance(val[bk], (list, tuple)) and len(val[bk]) == 2:
                return [number(val[bk][0], 'vmin'), number(val[bk][1], 'vmax')]
        # Percentile policy
        pct = next((val[k] for k in ('percentiles', 'percentile', 'quantiles', 'pct')
                    if k in val and isinstance(val[k], (list, tuple)) and len(val[k]) == 2), None)
        if pct is not None:
            p0, p1 = number(pct[0], 'p_low'), number(pct[1], 'p_high')
            if p1 <= 1.0 and p0 >= 0.0:
                p0, p1 = p0 * 100.0, p1 * 100.0
            return {'policy': 'pooled_percentile', 'percentiles': [p0, p1]}
        plo = next((val[k] for k in ('low_percentile', 'p_low', 'min_percentile', 'lower_percentile')
                    if k in val and val[k] is not None), None)
        phi = next((val[k] for k in ('high_percentile', 'p_high', 'max_percentile', 'upper_percentile')
                    if k in val and val[k] is not None), None)
        if plo is not None and phi is not None:
            return {'policy': 'pooled_percentile', 'percentiles': [number(plo, 'p_low'), number(phi, 'p_high')]}
        pol = val.get('policy') or val.get('method') or val.get('mode') or val.get('type')
        if isinstance(pol, str):
            low = pol.strip().lower().replace('-', '_')
            if low in ('pooled_minmax', 'minmax', 'min_max'):
                return {'policy': 'pooled_minmax'}
            if low in ('pooled_percentile', 'percentile', 'quantile', 'auto'):
                return {'policy': 'pooled_percentile', 'percentiles': [1.0, 99.0]}
            if low in ('explicit', 'fixed', 'manual') and 'bounds' in val:
                return _parse_range_rule(val['bounds'], bit_depth=bit_depth)
    return None


def _discover_tiffs(root):
    root = Path(root)
    top = sorted(
        p for p in root.iterdir()
        if p.is_file() and not p.name.startswith('.') and p.suffix.lower() in ('.tif', '.tiff')
    )
    if top:
        return top
    return sorted(
        p for p in root.rglob('*')
        if p.is_file() and not p.name.startswith('.') and p.suffix.lower() in ('.tif', '.tiff')
    )


def _strip_tiff_stem(name):
    low = name.lower()
    for ext in ('.ome.tiff', '.ome.tif', '.tiff', '.tif'):
        if low.endswith(ext):
            return name[:-len(ext)]
    return Path(name).stem


def _resolve_tiff_path(root, spec_file, sample_id, discovered):
    root = Path(root)
    if spec_file:
        p = Path(spec_file)
        cand = p if p.is_absolute() else root / p
        if cand.is_file():
            return source(root, str(cand))
        for sub in ('images', 'tiffs', 'tif', 'data', 'raw'):
            cand2 = root / sub / p.name
            if cand2.is_file():
                return source(root, str(cand2))
        for d in discovered:
            if d.name.lower() == p.name.lower():
                return source(root, str(d))
        raise Blocked(f'Missing TIFF file for sample {sample_id!r}: {spec_file}')
    # Match by sample_id stem
    target = str(sample_id).strip().lower()
    matches = [d for d in discovered if _strip_tiff_stem(d.name).lower() == target or d.stem.lower() == target]
    if len(matches) == 1:
        return source(root, str(matches[0]))
    if len(matches) > 1:
        raise Blocked(f'Ambiguous TIFF matches for sample {sample_id!r}: {[m.name for m in matches]}')
    raise Blocked(f'Could not find TIFF file for sample {sample_id!r}')


def _find_sidecar_for_tiff(root, tiff_path, explicit_meta_file=None):
    if explicit_meta_file:
        p = source(root, explicit_meta_file)
        return p, read_json(p)
    cands = [tiff_path.with_suffix('.json'), Path(str(tiff_path) + '.json')]
    low = tiff_path.name.lower()
    for ext in ('.ome.tif', '.ome.tiff'):
        if low.endswith(ext):
            cands.append(tiff_path.parent / (tiff_path.name[:-len(ext)] + '.json'))
    found = list(dict.fromkeys(p for p in cands if p.is_file()))
    require(len(found) <= 1, f'Ambiguous sidecars for {tiff_path.name}')
    if found:
        p = source(root, str(found[0]))
        return p, read_json(p)
    return None, None


def _parse_merge_mode(raw_mode, default='add_clip'):
    if raw_mode is None:
        return default
    if isinstance(raw_mode, str):
        low = raw_mode.strip().lower().replace('-', '_')
        if low in ('single', 'gray', 'grayscale', 'mono'):
            return 'single'
        if low in ('add_clip', 'add', 'sum', 'additive', 'linear', 'merge', 'overlay', 'composite', 'rgb'):
            return 'add_clip'
        if low in ('max', 'maximum', 'lighten', 'max_projection'):
            return 'max'
    raise Blocked(f'Unsupported merge mode: {raw_mode!r}')


def _parse_scale_bar_string(s):
    m = re.match(r'^\s*(\d+(?:\.\d+)?)\s*([a-zA-ZµμÅå]+)\s*$', s)
    if not m:
        return None, None
    return float(m.group(1)), m.group(2)


def _choose_auto_scale_bar_um(min_width_um):
    candidates = [0.5, 1, 2, 5, 10, 20, 25, 50, 100, 200, 250, 500, 1000]
    target = min_width_um * 0.2
    valid = [c for c in candidates if c <= min_width_um * 0.65]
    if not valid:
        val = round(min_width_um * 0.2, 3)
        return val if val > 0 else min_width_um * 0.2
    return min(valid, key=lambda c: abs(c - target))


def normalize_organizer_figure(raw, root, Image, case_id_override=None):
    """Normalize plain organizer figure.json into internal plan + shared metadata + diagnostics."""
    require(isinstance(raw, dict), 'figure.json must be a JSON object')
    diagnostics = {
        'schema_mode': 'organizer_auto',
        'ignored_keys': [],
        'inferred_defaults': [],
        'discovered_tiffs': [],
    }
    cfg = raw
    # Unwrap common single-wrapper objects if direct keys absent
    direct_keys = _ORGANIZER_RECOGNIZED_ROOT_KEYS - {'figure', 'config', 'plate', 'spec', 'case_id', 'metadata'}
    if not (set(raw) & direct_keys):
        for wk in ('figure', 'config', 'plate', 'spec'):
            if isinstance(raw.get(wk), dict):
                cfg = raw[wk]
                break

    if not (set(cfg) & _ORGANIZER_RECOGNIZED_ROOT_KEYS):
        raise Blocked('Unknown figure schema: no recognized microscopy configuration keys; see INPUT_INTERFACE.md')

    for k in sorted(set(cfg) - _KNOWN_ROOT_KEYS):
        diagnostics['ignored_keys'].append(f'/{k}')

    # Check explicitly forbidden directives
    layout_raw = cfg.get('layout') if isinstance(cfg.get('layout'), dict) else {}
    if layout_raw.get('crop') is True or cfg.get('crop') is True:
        raise Blocked('Cropping microscopy FOV is forbidden by S03 rules')

    discovered = _discover_tiffs(root)
    diagnostics['discovered_tiffs'] = [str(p.relative_to(root)).replace('\\', '/') for p in discovered]

    # Optional shared metadata from figure.json and/or metadata.json
    shared_meta = {}
    shared_pps = extract_pixel_size(cfg)
    shared_bits = extract_bit_depth(cfg, default=None)
    if shared_pps is not None:
        shared_meta['physical_pixel_size'] = shared_pps
    if shared_bits is not None:
        shared_meta['bit_depth'] = shared_bits

    per_sample_ext_meta = {}
    ext_meta_path = None
    if isinstance(cfg.get('metadata_file'), str):
        ext_meta_path = source(root, cfg['metadata_file'])
    else:
        for cand_name in ('metadata.json', 'meta.json', 'image_metadata.json'):
            cp = root / cand_name
            if cp.is_file():
                ext_meta_path = source(root, str(cp))
                break
    if ext_meta_path is not None:
        ext_obj = read_json(ext_meta_path)
        if isinstance(ext_obj, dict):
            ext_pps = extract_pixel_size(ext_obj)
            ext_bits = extract_bit_depth(ext_obj, default=None)
            if ext_pps is not None and 'physical_pixel_size' not in shared_meta:
                shared_meta['physical_pixel_size'] = ext_pps
                shared_meta['_source_path'] = str(ext_meta_path)
            if ext_bits is not None and 'bit_depth' not in shared_meta:
                shared_meta['bit_depth'] = ext_bits
                shared_meta['_source_path'] = str(ext_meta_path)
            if isinstance(ext_obj.get('samples'), dict):
                per_sample_ext_meta.update(ext_obj['samples'])
            elif isinstance(ext_obj.get('images'), dict):
                per_sample_ext_meta.update(ext_obj['images'])
            else:
                for ek, ev in ext_obj.items():
                    if isinstance(ev, dict):
                        per_sample_ext_meta[ek] = ev

    # 1. Extract sample list
    raw_samples = None
    for sk in ('samples', 'images', 'files', 'rows', 'conditions', 'groups'):
        if sk in cfg and cfg[sk] is not None:
            raw_samples = cfg[sk]
            break

    sample_entries = []
    if raw_samples is None:
        require(discovered, 'No samples declared in figure.json and no TIFF files discovered in input directory')
        diagnostics['inferred_defaults'].append('samples: auto-discovered from TIFF files')
        for p in discovered:
            sid = _strip_tiff_stem(p.name)
            sample_entries.append({'id': sid, 'label': sid, 'file': str(p.relative_to(root)), 'raw': {}})
    elif isinstance(raw_samples, dict):
        for sk, sv in raw_samples.items():
            if isinstance(sv, str):
                sample_entries.append({'id': str(sk), 'label': str(sk), 'file': sv, 'raw': {}})
            elif isinstance(sv, dict):
                sid = str(sv.get('id') or sv.get('sample_id') or sv.get('name') or sk)
                lbl = _clean_single_line(sv.get('label') or sv.get('display_name') or sv.get('title') or sid, sid)
                sf = sv.get('file') or sv.get('filename') or sv.get('path') or sv.get('tiff') or sv.get('tif') or sv.get('image') or sv.get('image_file') or sv.get('src')
                sample_entries.append({'id': sid, 'label': lbl, 'file': sf, 'raw': sv})
    elif isinstance(raw_samples, list) and raw_samples:
        for idx, item in enumerate(raw_samples):
            if isinstance(item, str):
                p_obj = Path(item)
                sid = _strip_tiff_stem(p_obj.name) if p_obj.suffix.lower() in ('.tif', '.tiff') else item.strip()
                sf = item if p_obj.suffix.lower() in ('.tif', '.tiff') else None
                sample_entries.append({'id': sid, 'label': sid, 'file': sf, 'raw': {}})
            elif isinstance(item, dict):
                sf = (item.get('file') or item.get('filename') or item.get('path') or item.get('tiff')
                      or item.get('tif') or item.get('image') or item.get('image_file') or item.get('src'))
                default_id = _strip_tiff_stem(Path(sf).name) if isinstance(sf, str) else f'sample_{idx + 1}'
                sid = _clean_single_line(item.get('id') or item.get('sample_id') or item.get('name')
                                         or item.get('sample') or item.get('key') or default_id, default_id)
                lbl = _clean_single_line(item.get('label') or item.get('display_name') or item.get('title')
                                         or item.get('condition') or item.get('name') or sid, sid)
                sample_entries.append({'id': sid, 'label': lbl, 'file': sf, 'raw': item})
            else:
                raise Blocked(f'Unsupported sample entry at index {idx}: {item!r}')
    else:
        raise Blocked('samples must be a nonempty list or mapping')

    # Probe every sample TIFF + metadata
    probed_samples = []
    for entry in sample_entries:
        tiff_path = _resolve_tiff_path(root, entry['file'], entry['id'], discovered)
        probe = probe_tiff_metadata(tiff_path, Image)
        raw_s = entry['raw']
        explicit_mf = raw_s.get('metadata_file') or raw_s.get('meta_file') or raw_s.get('sidecar') or raw_s.get('json')
        sc_path, sc_raw = _find_sidecar_for_tiff(root, tiff_path, explicit_mf)
        sc_norm = normalize_sidecar_metadata(sc_raw, nframes=probe['nframes'], strict=False) if sc_raw else None
        inline_meta = raw_s.get('metadata') if isinstance(raw_s.get('metadata'), dict) else None
        sample_inline = normalize_sidecar_metadata(inline_meta or raw_s, nframes=probe['nframes'], strict=False)
        ext_sample_meta = (per_sample_ext_meta.get(entry['id'])
                           or per_sample_ext_meta.get(tiff_path.name)
                           or per_sample_ext_meta.get(_strip_tiff_stem(tiff_path.name)))
        ext_norm = normalize_sidecar_metadata(ext_sample_meta, nframes=probe['nframes'], strict=False) if isinstance(ext_sample_meta, dict) else None

        # Determine available planes for this sample
        explicit_planes = extract_planes(raw_s, nframes=probe['nframes'])
        sidecar_planes = sc_norm.get('planes') if sc_norm else None
        ext_planes = ext_norm.get('planes') if ext_norm else None
        ome_planes = probe['embedded'].get('planes') if isinstance(probe.get('embedded'), dict) else None
        avail_planes = explicit_planes or sidecar_planes or ext_planes or ome_planes

        # Determine pixel_size for auto scale-bar sizing
        pps = (extract_pixel_size(raw_s)
               or (sc_norm.get('physical_pixel_size') if sc_norm else None)
               or (ext_norm.get('physical_pixel_size') if ext_norm else None)
               or (probe['embedded'].get('physical_pixel_size') if isinstance(probe.get('embedded'), dict) else None)
               or shared_meta.get('physical_pixel_size'))
        bits = (extract_bit_depth(raw_s)
                or (sc_norm.get('bit_depth') if sc_norm else None)
                or (ext_norm.get('bit_depth') if ext_norm else None)
                or (probe['embedded'].get('bit_depth') if isinstance(probe.get('embedded'), dict) else None)
                or shared_meta.get('bit_depth'))
        probed_samples.append({
            'id': entry['id'],
            'label': entry['label'],
            'path': tiff_path,
            'rel_file': str(tiff_path.relative_to(root)),
            'nframes': probe['nframes'],
            'shape_yx': probe['shape_yx'],
            'planes': avail_planes,
            'pps': pps,
            'bits': bits,
            'raw': raw_s,
            'explicit_mf': explicit_mf,
            'ext_norm': ext_norm,
            'sample_inline': sample_inline,
        })

    # 2. Extract channels (id, color, range, gamma)
    global_colors = {}
    for ck in ('channel_colors', 'colors', 'pseudocolors', 'pseudo_colors', 'luts', 'colormap', 'channel_styles'):
        if isinstance(cfg.get(ck), dict):
            for k, v in cfg[ck].items():
                global_colors[k.strip().lower()] = v

    global_ranges_map = {}
    global_range_default = None
    for rk in ('display_ranges', 'display_range', 'ranges', 'intensity_ranges', 'intensity_range',
               'contrast', 'normalization', 'contrast_limits'):
        rv = cfg.get(rk)
        if rv is None:
            continue
        parsed_global = _parse_range_rule(rv, bit_depth=shared_bits)
        if parsed_global is not None:
            global_range_default = parsed_global
        elif isinstance(rv, dict):
            for k, v in rv.items():
                global_ranges_map[k.strip().lower()] = v
    if global_range_default is None:
        if 'percentiles' in cfg:
            global_range_default = _parse_range_rule({'percentiles': cfg['percentiles']}, bit_depth=shared_bits)
        elif 'vmin' in cfg and 'vmax' in cfg:
            global_range_default = _parse_range_rule([cfg['vmin'], cfg['vmax']], bit_depth=shared_bits)

    global_gamma = number(cfg['gamma'], 'gamma', True) if 'gamma' in cfg and cfg['gamma'] is not None else 1.0

    raw_channels = (cfg.get('channels') if 'channels' in cfg else
                    cfg.get('channel_order') or cfg.get('channel_names') or cfg.get('channel_list'))
    channel_specs = []
    if raw_channels is None:
        # Infer from first sample's discovered planes
        first_planes = probed_samples[0]['planes']
        require(first_planes, 'No channels declared in figure.json and none found in TIFF/sidecar metadata')
        diagnostics['inferred_defaults'].append('channels: derived from TIFF/sidecar plane metadata')
        for p in first_planes:
            channel_specs.append({'id': p['channel'], 'raw': {}})
    elif isinstance(raw_channels, list) and raw_channels:
        for idx, item in enumerate(raw_channels):
            if isinstance(item, str):
                channel_specs.append({'id': item.strip(), 'raw': {}})
            elif isinstance(item, dict):
                cid = (item.get('id') or item.get('name') or item.get('channel')
                       or item.get('label') or item.get('marker') or item.get('fluor') or item.get('fluorophore'))
                require(isinstance(cid, str) and cid.strip(), f'Channel entry {idx} missing name/id')
                channel_specs.append({'id': cid.strip(), 'raw': item})
            else:
                raise Blocked(f'Unsupported channel entry at index {idx}: {item!r}')
    elif isinstance(raw_channels, dict) and raw_channels:
        for ck, cv in raw_channels.items():
            if isinstance(cv, dict):
                channel_specs.append({'id': str(ck).strip(), 'raw': cv})
            else:
                # e.g. {"DAPI": "blue", "GFP": "green"} or {"DAPI": [0, 0, 1]}
                channel_specs.append({'id': str(ck).strip(), 'raw': {'color': cv}})
    else:
        raise Blocked('channels must be a nonempty list or mapping')

    # Deduplicate while keeping order
    seen_cids = set()
    channels_norm = []
    sample_bits_any = next((s['bits'] for s in probed_samples if s['bits'] is not None), shared_bits)
    for idx, cs in enumerate(channel_specs):
        cid = cs['id']
        require(cid not in seen_cids, f'Duplicate channel id: {cid}')
        seen_cids.add(cid)
        rc = cs['raw']
        # Color
        raw_col = None
        for col_k in ('rgb', 'color', 'pseudocolor', 'pseudo_color', 'lut', 'hex', 'colour'):
            if col_k in rc and rc[col_k] is not None:
                raw_col = rc[col_k]
                break
        if raw_col is None and cid.lower() in global_colors:
            raw_col = global_colors[cid.lower()]
        if raw_col is not None:
            rgb = _parse_rgb_color(raw_col)
        else:
            rgb = _default_channel_rgb(cid, idx)
            diagnostics['inferred_defaults'].append(f'channel {cid} rgb: {rgb}')
        # Range
        rng = None
        for rng_k in ('range', 'display_range', 'limits', 'clim', 'window', 'bounds', 'contrast', 'vmin_vmax'):
            if rng_k in rc and rc[rng_k] is not None:
                rng = _parse_range_rule(rc[rng_k], bit_depth=sample_bits_any)
                if rng is not None:
                    break
        if rng is None:
            rng = _parse_range_rule(rc, bit_depth=sample_bits_any)
        if rng is None and cid.lower() in global_ranges_map:
            rng = _parse_range_rule(global_ranges_map[cid.lower()], bit_depth=sample_bits_any)
        if rng is None and global_range_default is not None:
            rng = copy.deepcopy(global_range_default)
        if rng is None:
            rng = {'policy': 'pooled_percentile', 'percentiles': [1.0, 99.0]}
            diagnostics['inferred_defaults'].append(f'channel {cid} range: pooled_percentile [1, 99]')
        gamma = number(rc['gamma'], 'gamma', True) if 'gamma' in rc and rc['gamma'] is not None else global_gamma
        channels_norm.append({'id': cid, 'rgb': rgb, 'range': rng, 'gamma': gamma})

    channel_ids = [c['id'] for c in channels_norm]
    cid_by_lower = {c.lower(): c for c in channel_ids}

    # 3. Map each sample's planes & metadata
    samples_norm = []
    for s in probed_samples:
        avail = s['planes']
        plane_map = {}
        if avail:
            by_exact = {p['channel']: p['page'] for p in avail}
            by_lower = {p['channel'].strip().lower(): p['page'] for p in avail}
            for cid in channel_ids:
                if cid in by_exact:
                    plane_map[cid] = by_exact[cid]
                elif cid.lower() in by_lower:
                    plane_map[cid] = by_lower[cid.lower()]
                else:
                    raise Blocked(f'Sample {s["id"]!r} metadata missing required channel {cid!r}')
        else:
            # No plane names in sample metadata: only map sequentially when count matches nframes
            require(len(channel_ids) == s['nframes'],
                    f'Sample {s["id"]!r} has {s["nframes"]} TIFF pages vs {len(channel_ids)} channels without explicit plane mapping')
            plane_map = {cid: i for i, cid in enumerate(channel_ids)}
            diagnostics['inferred_defaults'].append(f'sample {s["id"]} planes: sequential 0..{s["nframes"] - 1}')

        spec = {'id': s['id'], 'label': s['label'], 'file': s['rel_file'], 'planes': plane_map}
        if s['explicit_mf']:
            spec['metadata_file'] = s['explicit_mf']
        else:
            # Attach inline or external per-sample pixel/bit metadata if present and no sidecar conflicts
            inline_extra = {}
            if s['ext_norm']:
                for k in ('physical_pixel_size', 'bit_depth', 'planes'):
                    if k in s['ext_norm']:
                        inline_extra[k] = s['ext_norm'][k]
            if s['sample_inline']:
                for k in ('physical_pixel_size', 'bit_depth', 'planes'):
                    if k in s['sample_inline']:
                        inline_extra[k] = s['sample_inline'][k]
            if inline_extra:
                spec['_inline_meta'] = inline_extra
        samples_norm.append(spec)

    # 4. Build panels
    default_merge_mode = _parse_merge_mode(
        cfg.get('merge_mode') or (cfg['merge'].get('mode') if isinstance(cfg.get('merge'), dict) else None),
        default='add_clip',
    )
    default_merge_channels = list(channel_ids)
    raw_mc = cfg.get('merge_channels') or (cfg['merge'].get('channels') if isinstance(cfg.get('merge'), dict) else None)
    if isinstance(raw_mc, list) and raw_mc:
        resolved_mc = []
        for mc in raw_mc:
            key = str(mc).strip().lower()
            require(key in cid_by_lower, f'Unknown merge channel: {mc!r}')
            resolved_mc.append(cid_by_lower[key])
        default_merge_channels = resolved_mc
    elif isinstance(cfg.get('merge'), list) and cfg['merge']:
        resolved_mc = []
        for mc in cfg['merge']:
            key = str(mc).strip().lower()
            require(key in cid_by_lower, f'Unknown merge channel: {mc!r}')
            resolved_mc.append(cid_by_lower[key])
        default_merge_channels = resolved_mc

    raw_panels = cfg.get('panels') or cfg.get('columns') or cfg.get('cols')
    panels_norm = []
    if isinstance(raw_panels, list) and raw_panels:
        for idx, p in enumerate(raw_panels):
            if isinstance(p, str):
                ps = p.strip()
                pl = ps.lower()
                if pl in cid_by_lower:
                    cid = cid_by_lower[pl]
                    panels_norm.append({'label': ps, 'channels': [cid], 'mode': 'single'})
                elif pl in ('merge', 'merged', 'overlay', 'composite', 'all'):
                    panels_norm.append({'label': ps, 'channels': list(default_merge_channels), 'mode': default_merge_mode})
                elif '+' in ps:
                    parts = [x.strip() for x in ps.split('+') if x.strip()]
                    cset = [cid_by_lower[x.lower()] for x in parts if x.lower() in cid_by_lower]
                    require(len(cset) == len(parts) and cset, f'Cannot resolve composite panel {ps!r}')
                    panels_norm.append({'label': ps, 'channels': cset, 'mode': 'single' if len(cset) == 1 else default_merge_mode})
                else:
                    raise Blocked(f'Unknown panel specification: {ps!r}')
            elif isinstance(p, dict):
                lbl = _clean_single_line(p.get('label') or p.get('title') or p.get('name') or f'Panel {idx + 1}', f'Panel {idx + 1}')
                pchs = p.get('channels')
                if pchs is None and isinstance(p.get('channel'), str):
                    pchs = [p['channel']]
                if pchs is None:
                    is_merge = (p.get('merge') is True or str(p.get('type', '')).lower() in ('merge', 'overlay', 'composite')
                                or lbl.lower() in ('merge', 'merged', 'overlay', 'composite'))
                    if is_merge:
                        pchs = list(default_merge_channels)
                    elif lbl.lower() in cid_by_lower:
                        pchs = [cid_by_lower[lbl.lower()]]
                    else:
                        raise Blocked(f'Panel {lbl!r} missing channels')
                resolved = []
                for pc in pchs:
                    key = str(pc).strip().lower()
                    require(key in cid_by_lower, f'Panel {lbl!r} references unknown channel {pc!r}')
                    resolved.append(cid_by_lower[key])
                mode_raw = p.get('mode') or p.get('merge_mode') or p.get('blend') or p.get('method')
                mode = _parse_merge_mode(mode_raw, default='single' if len(resolved) == 1 else default_merge_mode)
                if len(resolved) > 1 and mode == 'single':
                    mode = default_merge_mode
                panels_norm.append({'label': lbl, 'channels': resolved, 'mode': mode})
            else:
                raise Blocked(f'Unsupported panel entry at index {idx}: {p!r}')
    else:
        for cid in channel_ids:
            panels_norm.append({'label': cid, 'channels': [cid], 'mode': 'single'})
        want_merge = True
        if cfg.get('include_merge') is False or cfg.get('show_merge') is False or cfg.get('merge') is False:
            want_merge = False
        if isinstance(cfg.get('merge'), dict) and cfg['merge'].get('enabled') is False:
            want_merge = False
        if want_merge and len(default_merge_channels) >= 2:
            mlabel = _clean_single_line(
                cfg.get('merge_label')
                or (cfg['merge'].get('label') if isinstance(cfg.get('merge'), dict) else None)
                or 'Merge',
                'Merge',
            )
            panels_norm.append({'label': mlabel, 'channels': list(default_merge_channels), 'mode': default_merge_mode})
        if isinstance(cfg.get('merges'), list):
            for m_item in cfg['merges']:
                if isinstance(m_item, dict) and m_item.get('channels'):
                    mchs = [cid_by_lower[str(c).strip().lower()] for c in m_item['channels']]
                    mlbl = _clean_single_line(m_item.get('label') or '+'.join(mchs), 'Merge')
                    mmod = _parse_merge_mode(m_item.get('mode') or m_item.get('method'), default=default_merge_mode)
                    panels_norm.append({'label': mlbl, 'channels': mchs, 'mode': mmod})

    # Ensure every channel referenced in channels_norm appears in at least one panel; drop unused extra channels only if explicitly paneled
    used_in_panels = {c for p in panels_norm for c in p['channels']}
    channels_norm = [c for c in channels_norm if c['id'] in used_in_panels]
    for s in samples_norm:
        s['planes'] = {cid: pg for cid, pg in s['planes'].items() if cid in used_in_panels}

    # 5. Parse scale bar
    bar_raw = cfg.get('scale_bar') if 'scale_bar' in cfg else cfg.get('scalebar', cfg.get('scale'))
    bar_len, bar_unit, bar_color, bar_loc = None, None, 'white', 'lower right'
    if isinstance(bar_raw, dict):
        for lk, default_u in (('length', None), ('value', None), ('size', None), ('width', None),
                              ('bar_length', None), ('length_um', 'um'), ('size_um', 'um'), ('length_nm', 'nm')):
            if lk in bar_raw and bar_raw[lk] is not None:
                v = bar_raw[lk]
                if isinstance(v, str):
                    bar_len, parsed_u = _parse_scale_bar_string(v)
                    bar_unit = parsed_u or default_u
                else:
                    bar_len = number(v, f'scale_bar.{lk}', True)
                    bar_unit = default_u
                break
        if bar_raw.get('unit') or bar_raw.get('units'):
            bar_unit = str(bar_raw.get('unit') or bar_raw.get('units')).strip()
        raw_bc = bar_raw.get('color') or bar_raw.get('colour')
        if raw_bc is not None:
            s_bc = str(raw_bc).strip().lower()
            if s_bc in ('black', '#000', '#000000', 'k') or raw_bc == [0, 0, 0]:
                bar_color = 'black'
            else:
                bar_color = 'white'
        raw_loc = bar_raw.get('location') or bar_raw.get('position') or bar_raw.get('corner') or bar_raw.get('loc')
        if isinstance(raw_loc, str) and raw_loc.strip().lower() in _LOCATION_ALIASES:
            bar_loc = _LOCATION_ALIASES[raw_loc.strip().lower()]
    elif isinstance(bar_raw, (int, float)) and not isinstance(bar_raw, bool):
        bar_len = number(bar_raw, 'scale_bar', True)
        bar_unit = str(cfg.get('scale_bar_unit') or 'um')
    elif isinstance(bar_raw, str):
        bar_len, bar_unit = _parse_scale_bar_string(bar_raw)
    if bar_len is None:
        for sk, su in (('scale_bar_um', 'um'), ('scalebar_um', 'um'), ('scale_bar_length_um', 'um'),
                       ('scale_bar_nm', 'nm'), ('scale_bar_length', cfg.get('scale_bar_unit', 'um'))):
            if sk in cfg and cfg[sk] is not None:
                bar_len = number(cfg[sk], sk, True)
                bar_unit = str(su)
                break
    if bar_len is None:
        # Compute sensible auto scale bar from narrowest physical width
        widths_um = []
        for s in probed_samples:
            if s['pps'] is not None and s['shape_yx']:
                px_x = um(s['pps']['x'], s['pps'].get('unit_x', s['pps'].get('unit')))
                widths_um.append(s['shape_yx'][1] * px_x)
        if widths_um:
            bar_len = _choose_auto_scale_bar_um(min(widths_um))
            bar_unit = 'um'
            diagnostics['inferred_defaults'].append(f'scale_bar: auto {bar_len:g} um')
        else:
            bar_len, bar_unit = 10.0, 'um'
            diagnostics['inferred_defaults'].append('scale_bar: default 10 um')
    if not bar_unit:
        bar_unit = 'um'
    um(bar_len, bar_unit)
    scale_bar_norm = {'length': bar_len, 'unit': bar_unit, 'color': bar_color, 'location': bar_loc}

    # 6. Auto-fit layout for organizer mode (never truncating labels or cropping images)
    font_pt = number(layout_raw.get('font_pt', layout_raw.get('font_size', layout_raw.get('fontsize', 8))), 'font_pt', True)
    font_pt = max(font_pt, 6.0)
    max_row_chars = max((len(s['label']) for s in samples_norm), default=6)
    max_col_chars = max((len(p['label']) for p in panels_norm), default=6)
    bar_text_len = len(f'{bar_len:g} {bar_unit}')
    auto_row_w = max(0.95, 0.22 + max_row_chars * font_pt / 72.0 * 0.72)
    auto_cw = max(1.8, 0.35 + max(max_col_chars, bar_text_len + 2) * font_pt / 72.0 * 0.72)
    auto_ch = max(1.8, auto_cw * 0.85)
    # Ensure scale bar text vertically fits shortest aspect ratio
    for s in probed_samples:
        if s['shape_yx']:
            h_px, w_px = s['shape_yx']
            if h_px > 0 and w_px > 0:
                min_he = max(0.65, font_pt * 4.5 / 72.0)
                if auto_cw * (h_px / w_px) < min_he:
                    auto_cw = max(auto_cw, min_he * (w_px / h_px))
                auto_ch = max(auto_ch, min_he)
    layout_norm = {
        'cell_width_in': number(layout_raw.get('cell_width_in', layout_raw.get('panel_width', auto_cw)), 'cell_width_in', True),
        'cell_height_in': number(layout_raw.get('cell_height_in', layout_raw.get('panel_height', auto_ch)), 'cell_height_in', True),
        'font_pt': font_pt,
        'row_label_width_in': number(layout_raw.get('row_label_width_in', layout_raw.get('label_width', auto_row_w)), 'row_label_width_in', True),
    }

    cid_val = case_id_override
    if cid_val is None:
        cid_val = raw.get('case_id', cfg.get('case_id', cfg.get('id', Path(root).name)))
    if not isinstance(cid_val, (str, int)) or isinstance(cid_val, bool) or cid_val == '':
        cid_val = Path(root).name

    provenance = [
        {'field': f, 'path': 'figure.json', 'anchor': '/'}
        for f in ('case_id', 'samples', 'channels', 'panels', 'scale_bar')
    ]
    plan = {
        'format': 'local-fluorescence-v1',
        'case_id': cid_val,
        'samples': samples_norm,
        'channels': channels_norm,
        'panels': panels_norm,
        'scale_bar': scale_bar_norm,
        'layout': layout_norm,
        'provenance': provenance,
    }
    return plan, shared_meta if shared_meta else None, diagnostics


def adapter_module(path):
    spec = importlib.util.spec_from_file_location('runtime_figure_adapter', path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def mark(report, name, evidence):
    report['verification'].append({'check': name, 'status': 'pass', 'evidence': evidence})


def render(plan, arrays, samples, ranges, output, report, np, Image, mpl, plt):
    # Fixed physical canvas: images fit inside cells without crop or unequal scaling.
    cfg = plan.get('layout', {})
    cw, ch = cfg.get('cell_width_in', 1.8), cfg.get('cell_height_in', 1.8)
    font = cfg.get('font_pt', 8)
    left, top, gap, bottom = cfg.get('row_label_width_in', .85), .38, .14, .16
    rows, cols = len(arrays), len(plan['panels'])
    width, height = left + cols * cw + (cols - 1) * gap + .16, top + rows * ch + (rows - 1) * gap + bottom
    require(width <= 80 and height <= 80 and width * height * 300 ** 2 <= 120_000_000,
            'Canvas too large for bounded renderer; adapt layout/budget explicitly')
    mpl.rcParams.update({'svg.fonttype': 'none', 'pdf.fonttype': 42,
                         'font.family': 'DejaVu Sans', 'font.size': font,
                         'text.usetex': False, 'text.parse_math': False,
                         'image.composite_image': False, 'savefig.transparent': False})
    fig = plt.figure(figsize=(width, height), dpi=300, facecolor='white')
    report['figure'] = {'size_inches': [width, height], 'png_dpi': 300,
                        'layout': 'sample_rows_panel_columns', 'full_field': True,
                        'pixel_aspect_preserved': True, 'panels': []}
    labels, bars = [], []
    for col, panel in enumerate(plan['panels']):
        tx = fig.text((left + col * (cw + gap) + cw / 2) / width,
                      1 - .16 / height, panel['label'], ha='center', va='top', fontsize=font)
        labels.append((tx, ((left + col * (cw + gap)) * 300,
                            (height - top) * 300, cw * 300, top * 300), 'column label'))
    bar_um = um(plan['scale_bar']['length'], plan['scale_bar']['unit'])
    location = plan['scale_bar']['location']
    bar_label = f"{plan['scale_bar']['length']:g} {plan['scale_bar']['unit']}"
    for row, (data, sample) in enumerate(zip(arrays, samples)):
        h, w = next(iter(data.values())).shape
        ybase = height - top - row * (ch + gap) - ch
        label = plan['samples'][row].get('label', sample['id'])
        tx = fig.text((left - .10) / width, (ybase + ch / 2) / height, label,
                      ha='right', va='center', fontsize=font)
        labels.append((tx, (0, ybase * 300, (left - .04) * 300, ch * 300), 'sample label'))
        rgb_channels = {cid: colorize(arr, ranges[cid], np) for cid, arr in data.items()}
        length_px = bar_um / sample['pixel_size_um'][0]
        require(length_px <= .8 * w, f'Scale bar too long for sample {sample["id"]}')
        for col, panel in enumerate(plan['panels']):
            scale = min(cw / w, ch / h)
            wi, he = w * scale, h * scale
            xbase = left + col * (cw + gap) + (cw - wi) / 2
            yy = ybase + (ch - he) / 2
            ax = fig.add_axes([xbase / width, yy / height, wi / width, he / height])
            rgb = compose(rgb_channels, panel, np)
            ax.imshow(rgb, extent=(0, w, h, 0), origin='upper', aspect='equal', interpolation='none')
            ax.set_xlim(0, w)
            ax.set_ylim(h, 0)
            ax.set_axis_off()
            x0 = w * .07 if 'left' in location else w * .93 - length_px
            x1 = x0 + length_px
            # Bar/text offsets in actual display points, never deform raw pixel geometry.
            px_per_pt = 1 / (scale * 72)
            y = (font * 2.5 * px_per_pt) if 'upper' in location else h - font * 1.2 * px_per_pt
            label_y = y - font * .55 * px_per_pt
            require(y > font * 2 * px_per_pt and y < h, 'Panel too short for scale bar text')
            line, = ax.plot([x0, x1], [y, y], color=plan['scale_bar']['color'],
                            linewidth=2, solid_capstyle='butt', clip_on=True)
            label_x = x0 if 'left' in location else x1
            tx = ax.text(label_x, label_y, bar_label, color=plan['scale_bar']['color'],
                         ha='left' if 'left' in location else 'right', va='bottom',
                         fontsize=font, clip_on=False)
            bars.append((ax, line, tx, length_px, bar_um, sample['pixel_size_um'][0]))
            info = {'sample_id': sample['id'], 'label': panel['label'],
                    'channels': panel['channels'], 'mode': panel['mode'], 'shape_yx': [h, w],
                    'extent_raw_px': [0, w, h, 0], 'axes_inches': [xbase, yy, wi, he],
                    'display_px_per_raw_px': scale * 300,
                    'rgb_u8_sha256': hashlib.sha256(rgb.tobytes()).hexdigest(),
                    'scale_bar': {'length_original': plan['scale_bar']['length'],
                                  'unit_original': plan['scale_bar']['unit'], 'length_um': bar_um,
                                  'length_raw_px': length_px, 'x0_raw_px': x0, 'x1_raw_px': x1,
                                  'y_raw_px': y, 'length_points': length_px * scale * 72,
                                  'label': bar_label, 'capstyle': 'butt'},
                    'display_ranges': {c: ranges[c]['range'] for c in panel['channels']}}
            report['figure']['panels'].append(info)
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    from matplotlib.transforms import Bbox
    for tx, (x, y, w, h), role in labels:
        bbox = tx.get_window_extent(renderer)
        require(Bbox.from_bounds(x, y, w, h).contains(bbox.x0, bbox.y0)
                and Bbox.from_bounds(x, y, w, h).contains(bbox.x1, bbox.y1),
                f'{role} does not fit; enlarge layout (text is never truncated)')
    for ax, line, tx, length_px, length_um, physical in bars:
        bounds = ax.get_window_extent(renderer)
        bbox = tx.get_window_extent(renderer)
        require(bounds.contains(bbox.x0, bbox.y0) and bounds.contains(bbox.x1, bbox.y1),
                'Scale-bar label does not fit full-field panel; enlarge layout')
        points = ax.transData.transform(np.column_stack([line.get_xdata(), line.get_ydata()]))
        actual = float(abs(points[1, 0] - points[0, 0]))
        expected = length_px * bounds.width / abs(ax.get_xlim()[1] - ax.get_xlim()[0])
        require(math.isclose(actual, expected, rel_tol=1e-10)
                and math.isclose(length_px * physical, length_um, rel_tol=1e-12), 'Bar transform mismatch')
        hraw, wraw = ax.images[0].get_array().shape[:2]
        require(math.isclose(bounds.width / bounds.height, wraw / hraw, rel_tol=1e-10),
                'Image aspect ratio changed')
    mark(report, 'full_field_aspect_and_bar_geometry', {'panel_count': len(bars), 'fractional_pixels': True})
    mark(report, 'text_bounds_fit', 'Measured labels against panel/row/column bounds; not a visual audit')
    with tempfile.TemporaryDirectory(prefix='.render-', dir=output) as temp:
        stage = Path(temp)
        for ext in ('svg', 'pdf', 'png'):
            fig.savefig(stage / f'figure.{ext}', dpi=300, facecolor='white')
        svg = ET.parse(stage / 'figure.svg').getroot()
        images = svg.findall('.//{http://www.w3.org/2000/svg}image')
        texts = svg.findall('.//{http://www.w3.org/2000/svg}text')
        require(len(images) == len(bars) and texts, 'SVG must contain one bitmap per panel and editable text')
        # Decode exported SVG bitmaps and compare actual full native arrays to expected hashes.
        for element, info in zip(images, report['figure']['panels']):
            href = element.attrib.get('{http://www.w3.org/1999/xlink}href', element.attrib.get('href', ''))
            require(href.startswith('data:image/png;base64,'), 'SVG bitmap must be embedded PNG')
            with Image.open(io.BytesIO(base64.b64decode(href.split(',', 1)[1]))) as embedded:
                pixels = np.asarray(embedded.convert('RGB'))
            require(list(pixels.shape[:2]) == info['shape_yx']
                    and hashlib.sha256(pixels.tobytes()).hexdigest() == info['rgb_u8_sha256'],
                    'SVG image pixels changed or full-field dimensions lost')
        with Image.open(stage / 'figure.png') as png:
            dpi = png.info.get('dpi', (0, 0))
            require(all(abs(v - 300) < .02 for v in dpi), f'PNG DPI is not 300: {dpi}')
            expected = (int(width * 300), int(height * 300))
            require(all(abs(a - b) <= 1 for a, b in zip(png.size, expected)), 'PNG canvas size mismatch')
            report['figure']['png_size_px'] = list(png.size)
            report['figure']['png_dpi_actual'] = list(dpi)
        require((stage / 'figure.pdf').read_bytes().startswith(b'%PDF-'), 'Invalid PDF header')
        mark(report, 'svg_editable_text_and_native_bitmap_integrity', {'images': len(images), 'text_nodes': len(texts)})
        mark(report, 'png_300dpi_and_pdf_export', {'png_dpi': list(dpi), 'pdf_header': '%PDF-'})
        for name in ARTIFACTS:
            os.replace(stage / name, output / name)
    plt.close(fig)


def write_info(report, output, adapter):
    info = report
    if adapter is not None and hasattr(adapter, 'make_figure_info'):
        require(hasattr(adapter, 'validate_figure_info'),
                'Mapped figure_info requires actual validate_figure_info')
        info = adapter.make_figure_info(copy.deepcopy(report))
        require(isinstance(info, dict), 'figure_info must be JSON object')
        json.dumps(info, allow_nan=False)
        require(adapter.validate_figure_info(info) is not False, 'figure_info validation returned false')
    atomic_json(output / 'figure_info.json', info)


def result_case_id(result, path):
    require(isinstance(path, (list, tuple)) and path,
            'Runtime adapter must declare nonempty CASE_ID_PATH for the real result schema')
    value = result
    try:
        for token in path:
            value = value[token]
    except (KeyError, IndexError, TypeError) as exc:
        raise Blocked(f'CASE_ID_PATH does not resolve in actual runtime result: {path!r}') from exc
    return value


def finalize(report, output, adapter, root):
    # The internal scientific record is local; output schemas are explicitly adapted.
    report['official_contract_verified'] = False
    write_info(report, output, adapter)
    if adapter is not None and hasattr(adapter, 'make_result'):
        require(hasattr(adapter, 'validate_result') and hasattr(adapter, 'CONTRACT_SOURCE')
                and hasattr(adapter, 'CASE_ID_PATH'),
                'Result adapter needs validate_result, actual CONTRACT_SOURCE and CASE_ID_PATH')
        contract = source(root, adapter.CONTRACT_SOURCE)
        report['contract_source'] = {'path': str(contract), 'sha256': sha(contract)}
        candidate_report = copy.deepcopy(report)
        candidate_report['official_contract_verified'] = True
        result = adapter.make_result(candidate_report)
        require(isinstance(result, dict), 'Official result must be JSON object')
        json.dumps(result, allow_nan=False)
        mapped_case_id = result_case_id(result, adapter.CASE_ID_PATH)
        require(type(mapped_case_id) is type(report['case_id']) and mapped_case_id == report['case_id'],
                'Mapped runtime result does not preserve the exact source case_id')
        require(adapter.validate_result(result) is not False, 'Runtime result validation returned false')
        report['official_contract_verified'] = True
        mark(report, 'runtime_output_contract', report['contract_source'])
    else:
        result = copy.deepcopy(report)
        result['schema_kind'] = 'local_runtime_report_not_official'
    write_info(report, output, adapter)
    atomic_json(output / 'result.json', result)


def run(input_dir, output_dir):
    root, output = Path(input_dir).resolve(), Path(output_dir).resolve()
    package = Path(__file__).resolve().parent
    require(root.is_dir(), 'Input directory does not exist')
    require(not output.is_relative_to(root) and not root.is_relative_to(output),
            'Input/output roots must be separate, not nested')
    require(not output.is_relative_to(package), 'Do not write runtime artifacts inside the submission package')
    require(not output.exists() or output.is_dir(), 'Output path exists and is not a directory')
    output.mkdir(parents=True, exist_ok=True)
    preexisting = sorted(p.name for p in output.iterdir())
    report = {'schema_kind': 'local_scientific_record_not_official', 'case_id': None,
              'input_dir': str(root), 'output_dir': str(output), 'parse_status': 'failed',
              'status': 'partial', 'case_status': 'partial', 'official_contract_verified': False,
              'visual_review': 'not_performed', 'missing_information': [],
              'diagnostics': {'schema_mode': 'pending', 'ignored_keys': [],
                              'inferred_defaults': [], 'output_dir_preexisting_files': preexisting},
              'verification': [], 'artifacts': {}, 'samples': []}
    checkpoint = copy.deepcopy(report)
    checkpoint['schema_kind'] = 'local_runtime_checkpoint_not_official'
    atomic_json(output / 'result.json', checkpoint)
    adapter = None
    try:
        # All actual figure inputs are retained; adapter is never imported from input.
        figure = source(root, 'figure.json')
        raw = read_json(figure)
        report['figure_source'] = {'path': str(figure), 'sha256': sha(figure)}
        case = root / 'case.json'
        if case.is_file():
            real_case = read_json(case)
            report['case_source'] = {'path': str(case), 'sha256': sha(case)}
            if isinstance(real_case, dict) and 'case_id' in real_case:
                report['case_id'] = real_case['case_id']
        ap = output / 'runtime_adapter.py'
        if ap.is_file():
            adapter = adapter_module(ap)
            report['adapter_source'] = {'path': str(ap), 'sha256': sha(ap)}
        try:
            import numpy as np
            import PIL
            from PIL import Image
            import matplotlib as mpl
            mpl.use('Agg')
            import matplotlib.pyplot as plt
        except ImportError as exc:
            raise Blocked(f'Required local library unavailable: {exc}; no automatic install') from exc
        report['versions'] = {'python': sys.version.split()[0], 'numpy': np.__version__,
                              'Pillow': PIL.__version__, 'matplotlib': mpl.__version__}

        if adapter is not None and hasattr(adapter, 'normalize'):
            plan = adapter.normalize(root)
            strict_mode = True
            shared_meta = None
            report['diagnostics']['schema_mode'] = 'runtime_adapter'
        elif is_local_v1(raw):
            plan = raw
            strict_mode = True
            shared_meta = None
            report['diagnostics']['schema_mode'] = 'local-fluorescence-v1'
        else:
            plan, shared_meta, diag = normalize_organizer_figure(
                raw, root, Image, case_id_override=report['case_id']
            )
            strict_mode = False
            report['diagnostics'].update(diag)

        if isinstance(plan, dict) and 'case_id' in plan:
            require(report['case_id'] is None or report['case_id'] == plan['case_id'], 'Actual case_id mismatch')
            report['case_id'] = plan['case_id']

        inline_meta_by_sample = {}
        clean_plan = copy.deepcopy(plan)
        if not strict_mode:
            for sp in clean_plan['samples']:
                if '_inline_meta' in sp:
                    inline_meta_by_sample[sp['id']] = sp.pop('_inline_meta')

        report['provenance'] = validate_plan(clean_plan, root)
        report['normalized_plan'] = clean_plan
        report['parse_status'] = 'ok'
        mark(report, 'plan_and_source_anchors', report['provenance'])

        used, arrays = set(), []
        for spec in clean_plan['samples']:
            sample_shared = shared_meta
            if spec['id'] in inline_meta_by_sample:
                merged_shared = dict(shared_meta or {})
                merged_shared.update(inline_meta_by_sample[spec['id']])
                sample_shared = merged_shared
            data, info = load_sample(root, spec, used, np, Image,
                                     strict=strict_mode, shared_meta=sample_shared)
            arrays.append(data)
            report['samples'].append(info)
            mark(report, f'sample_mapping_metadata_uint16:{spec["id"]}', info)
        ranges = display_ranges(clean_plan['channels'], arrays, np, allow_fallback=not strict_mode)
        report['channels'] = ranges
        for data, info in zip(arrays, report['samples']):
            for plane in info['planes']:
                cid = plane['channel']
                lo, hi = ranges[cid]['range']
                plane['display_range'] = [lo, hi]
                plane['clipped_low_fraction'] = float(np.mean(data[cid] < lo))
                plane['clipped_high_fraction'] = float(np.mean(data[cid] > hi))
        mark(report, 'shared_display_ranges', ranges)
        render(clean_plan, arrays, report['samples'], ranges, output, report, np, Image, mpl, plt)
        for name in ARTIFACTS:
            report['artifacts'][name] = {'path': str(output / name), 'sha256': sha(output / name),
                                          'bytes': (output / name).stat().st_size}
        checked = [report['figure_source']] + report['provenance']
        checked += [s for sample in report['samples'] for s in sample['sources']]
        for evidence in checked:
            require(sha(evidence['path']) == evidence['sha256'],
                    f'Input changed during computation: {evidence["path"]}')
        mark(report, 'input_hashes_unchanged', {'source_records_checked': len(checked)})
        report['case_status'] = 'completed'
        report['status'] = 'completed'
        finalize(report, output, adapter, root)
        return 0
    except Exception as exc:
        expected = isinstance(exc, (Blocked, KeyError, TypeError, ValueError, AttributeError, IndexError))
        report['case_status'] = 'blocked' if expected else 'failed'
        report['status'] = report['case_status']
        report['missing_information'].append(f'{type(exc).__name__}: {exc}')
        report['verification'].append({'check': 'runtime_completion', 'status': 'fail',
                                       'evidence': report['missing_information'][-1]})
        # Try official failure mapping too, but never lose a truthful record if adapter fails.
        try:
            finalize(report, output, adapter, root)
        except Exception as mapping_error:
            report['official_contract_verified'] = False
            report['missing_information'].append(f'Result adapter failure: {type(mapping_error).__name__}: {mapping_error}')
            atomic_json(output / 'figure_info.json', report)
            failure = copy.deepcopy(report)
            failure['schema_kind'] = 'local_failure_not_official'
            atomic_json(output / 'result.json', failure)
        print(report['missing_information'][0], file=sys.stderr)
        return 2 if report['case_status'] == 'blocked' else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('input_directory')
    parser.add_argument('output_directory')
    args = parser.parse_args()
    try:
        return run(args.input_directory, args.output_directory)
    except (Blocked, OSError) as exc:
        # Unsafe/unwritable roots cannot receive a new checkpoint.
        print(f'Cannot start safely: {exc}', file=sys.stderr)
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
