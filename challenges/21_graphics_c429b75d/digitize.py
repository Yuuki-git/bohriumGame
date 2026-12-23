#!/usr/bin/env python3
"""2D curve/stick/bar chart pixel digitization and editable SVG redraw engine."""
from collections import deque
import csv
import hashlib
import importlib.metadata
import json
import math
import os
from pathlib import Path
import re
import sys
import tempfile
import time
import xml.etree.ElementTree as ET

sys.dont_write_bytecode = True

VERSION = '3.0.0'
SCHEMA = 'digitize-input/1'

_CHINESE_COLORS = {
    '红': 'red', '红色': 'red', '深红': 'darkred', '暗红': 'darkred', '洋红': 'magenta',
    '蓝': 'blue', '蓝色': 'blue', '深蓝': 'navy', '天蓝': 'deepskyblue', '浅蓝': 'skyblue',
    '绿': 'green', '绿色': 'green', '深绿': 'darkgreen', '浅绿': 'lightgreen', '翠绿': 'mediumseagreen',
    '橙': 'orange', '橙色': 'orange', '橘': 'orange', '橘色': 'orange',
    '紫': 'purple', '紫色': 'purple', '深紫': 'indigo',
    '黑': 'black', '黑色': 'black',
    '灰': 'gray', '灰色': 'gray', '深灰': 'dimgray', '浅灰': 'lightgray',
    '青': 'cyan', '青色': 'cyan', '青绿': 'teal',
    '黄': 'gold', '黄色': 'gold', '金': 'gold', '金色': 'gold',
    '棕': 'brown', '棕色': 'brown', '褐': 'brown', '褐色': 'brown',
    '粉': 'pink', '粉色': 'pink', '玫红': 'deeppink',
}

_LINE_TYPES = {
    'line', 'lines', 'line_chart', 'line-chart', 'lineplot', 'line_plot',
    'curve', 'curves', 'curve_chart', 'xy', 'xy_line', 'polyline', 'series',
    '折线', '折线图', '曲线', '曲线图',
}
_STICK_TYPES = {
    'stick', 'sticks', 'stick_chart', 'stick-chart', 'stickplot', 'stick_plot',
    'stem', 'stems', 'stem_plot', 'stemplot', 'impulse', 'impulses',
    'spike', 'spikes', 'vline', 'vlines', 'peak', 'peaks', 'spectrum_sticks',
    '竖线', '棒状', '脉冲', '谱线',
}
_BAR_TYPES = {
    'bar', 'bars', 'bar_chart', 'bar-chart', 'barplot', 'bar_plot',
    'vertical_bar', 'vertical_bars', 'vertical-bar', 'column', 'columns', 'column_chart',
    '竖棒', '竖棒图', '柱状图', '柱图', '条形图',
}
_LINEAR_SCALES = {
    '', 'linear', 'lin', 'numeric', 'value', 'continuous', 'category', 'categorical', 'normal', '线性', '线性轴',
}
_LOG_SCALES = {
    'log', 'log10', 'log_10', 'log-10', 'logarithmic', 'logarithm', 'semilogy', '对数', '对数轴',
}
_HEIGHT_SCALES = {
    'height', 'relative', 'normalized', 'norm', 'fraction', 'ratio', 'proportion',
    'height_ratio', 'box_height_ratio', 'frame_height_ratio', 'relative_height',
    'axis_fraction', 'coords_fraction', 'box_ratio', 'plot_height_ratio',
    '坐标框高度比例', '高度比例', '相对高度', '比例',
}

_KNOWN_TOP_KEYS = {
    'schema', 'case_id', 'id', 'task_id', 'digitizer_input', 'output_contract',
    'title', 'chart_title', 'figure_title', 'plot_title',
    'chart_type', 'plot_type', 'type', 'kind', 'chart_kind', 'figure_type',
    'plot', 'plot_box', 'plot_bbox', 'plot_rect', 'plot_area', 'axes_box', 'bbox', 'roi',
    'axes', 'x_axis', 'xaxis', 'x', 'y_axis', 'yaxis', 'y',
    'x_label', 'xlabel', 'x_name', 'x_title', 'x_unit', 'xunit',
    'x_ticks', 'xticks', 'x_tick_labels', 'xticklabels', 'x_categories', 'categories',
    'x_range', 'xrange', 'xlim', 'x_lim', 'x_bounds', 'x_domain', 'x_min', 'xmin', 'x_max', 'xmax',
    'x_scale', 'xscale', 'x_type', 'xtype',
    'y_label', 'ylabel', 'y_name', 'y_title', 'y_unit', 'yunit',
    'y_ticks', 'yticks', 'y_tick_labels', 'yticklabels',
    'y_range', 'yrange', 'ylim', 'y_lim', 'y_bounds', 'y_domain', 'y_min', 'ymin', 'y_max', 'ymax',
    'y_scale', 'yscale', 'y_type', 'ytype', 'height_range', 'y_height_range',
    'series', 'curves', 'datasets', 'traces', 'legend', 'items', 'lines', 'bars', 'sticks', 'data_series',
    'provenance', 'exclusions', 'inset_px', 'color_margin_rgb', 'unresolved_regions',
    'description', 'notes', 'source', 'image', 'image_path', 'image_file',
}


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def number(v):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        raise ValueError('Expected finite numeric value')
    return float(v)


def _try_parse_number(v):
    """Parse int/float or formatted numeric string (including 10^k, 1e-3, Unicode superscripts)."""
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v) if math.isfinite(v) else None
    if not isinstance(v, str):
        return None
    s = v.strip().replace(',', '').replace('−', '-').replace('–', '-')
    if not s:
        return None
    try:
        val = float(s)
        return val if math.isfinite(val) else None
    except ValueError:
        pass
    m = re.fullmatch(r'10\s*(?:\^|\*\*)\s*\{?\s*([+-]?\d+(?:\.\d+)?)\s*\}?', s)
    if m:
        exp = float(m.group(1))
        val = 10.0 ** exp
        return val if math.isfinite(val) else None
    sup_map = str.maketrans('⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻', '0123456789+-')
    if s.startswith('10') and len(s) > 2:
        rest = s[2:].translate(sup_map)
        try:
            exp = float(rest)
            val = 10.0 ** exp
            return val if math.isfinite(val) else None
        except ValueError:
            pass
    return None


def _clean_tick_label(val):
    if abs(val) >= 1e6 or (0 < abs(val) < 1e-4):
        return format(val, '.4g')
    if abs(val - round(val)) < 1e-9:
        return str(int(round(val)))
    return format(val, '.6g')


def runs(values):
    groups = []
    for v in values:
        v = int(v)
        if not groups or v != groups[-1][-1] + 1:
            groups.append([v])
        else:
            groups[-1].append(v)
    return groups


def _runs_with_gap(indices, max_gap=1):
    groups = []
    for v in indices:
        v = int(v)
        if not groups or v - groups[-1][-1] > max_gap + 1:
            groups.append([v])
        else:
            groups[-1].append(v)
    return groups


def _connected_components(mask):
    """Return 8-connected components as list of (ys_array, xs_array) pairs (scipy optional)."""
    import numpy as np
    if not np.any(mask):
        return []
    try:
        from scipy import ndimage
        struct = np.ones((3, 3), dtype=int)
        labeled, n_comp = ndimage.label(mask, structure=struct)
        if n_comp == 0:
            return []
        slices = ndimage.find_objects(labeled)
        comps = []
        for cid, sl in enumerate(slices, start=1):
            if sl is None:
                continue
            ys, xs = np.nonzero(labeled[sl] == cid)
            comps.append((ys + sl[0].start, xs + sl[1].start))
        return comps
    except Exception:
        pass
    h, w = mask.shape
    ys_all, xs_all = np.nonzero(mask)
    unvisited = set(zip(ys_all.tolist(), xs_all.tolist()))
    comps = []
    while unvisited:
        seed = unvisited.pop()
        q = deque([seed])
        cy, cx = [seed[0]], [seed[1]]
        while q:
            y, x = q.popleft()
            for dy in (-1, 0, 1):
                ny = y + dy
                if ny < 0 or ny >= h:
                    continue
                for dx in (-1, 0, 1):
                    if dy == 0 and dx == 0:
                        continue
                    nx = x + dx
                    if 0 <= nx < w and (ny, nx) in unvisited:
                        unvisited.remove((ny, nx))
                        q.append((ny, nx))
                        cy.append(ny)
                        cx.append(nx)
        comps.append((np.array(cy, dtype=int), np.array(cx, dtype=int)))
    return comps


def parse_color_rgb(spec):
    """Parse hex, RGB list/tuple/dict, CSS/matplotlib/Chinese color name -> (hex_str, (r,g,b), is_named)."""
    from PIL import ImageColor
    if isinstance(spec, dict):
        if 'hex' in spec:
            return parse_color_rgb(spec['hex'])
        if 'rgb' in spec:
            return parse_color_rgb(spec['rgb'])
        if all(k in spec for k in ('r', 'g', 'b')):
            return parse_color_rgb([spec['r'], spec['g'], spec['b']])
        raise ValueError(f'Unsupported color dict: {spec}')
    if isinstance(spec, (list, tuple)) and len(spec) in (3, 4):
        vals = [number(c) for c in spec[:3]]
        if all(0.0 <= c <= 1.0 for c in vals) and any(isinstance(c, float) and 0.0 < c < 1.0 for c in spec[:3]):
            rgb = tuple(int(round(c * 255)) for c in vals)
        elif all(0.0 <= c <= 255.0 for c in vals):
            rgb = tuple(int(round(c)) for c in vals)
        else:
            raise ValueError(f'RGB values out of range: {spec}')
        return '#{:02x}{:02x}{:02x}'.format(*rgb), rgb, False
    if not isinstance(spec, str) or not spec.strip():
        raise ValueError(f'Invalid color specification: {spec!r}')
    raw = spec.strip()
    mapped = _CHINESE_COLORS.get(raw, raw)
    low = mapped.lower().strip()
    if re.fullmatch(r'#[0-9a-f]{8}', low):
        rgb = (int(low[1:3], 16), int(low[3:5], 16), int(low[5:7], 16))
        return '#{:02x}{:02x}{:02x}'.format(*rgb), rgb, False
    if re.fullmatch(r'#[0-9a-f]{6}', low):
        rgb = (int(low[1:3], 16), int(low[3:5], 16), int(low[5:7], 16))
        return low, rgb, False
    if re.fullmatch(r'#[0-9a-f]{3}', low):
        rgb = (int(low[1] * 2, 16), int(low[2] * 2, 16), int(low[3] * 2, 16))
        return '#{:02x}{:02x}{:02x}'.format(*rgb), rgb, False
    m = re.fullmatch(r'rgba?\(\s*([0-9.]+)\s*,\s*([0-9.]+)\s*,\s*([0-9.]+)(?:\s*,\s*[0-9.]+)?\s*\)', low)
    if m:
        return parse_color_rgb([float(m.group(1)), float(m.group(2)), float(m.group(3))])
    try:
        from matplotlib import colors as mcolors
        r, g, b = mcolors.to_rgb(low)
        rgb = (int(round(r * 255)), int(round(g * 255)), int(round(b * 255)))
        return '#{:02x}{:02x}{:02x}'.format(*rgb), rgb, True
    except Exception:
        pass
    try:
        rgb = ImageColor.getrgb(low)[:3]
        return '#{:02x}{:02x}{:02x}'.format(*rgb), tuple(int(c) for c in rgb), True
    except Exception:
        pass
    if re.fullmatch(r'[0-9a-f]{6}', low):
        rgb = (int(low[0:2], 16), int(low[2:4], 16), int(low[4:6], 16))
        return '#' + low, rgb, False
    raise ValueError(f'Unrecognized color: {spec!r}')


def _rgb_to_hsv(r, g, b):
    rf, gf, bf = r / 255.0, g / 255.0, b / 255.0
    mx, mn = max(rf, gf, bf), min(rf, gf, bf)
    df = mx - mn
    if df == 0:
        h = 0.0
    elif mx == rf:
        h = (60.0 * ((gf - bf) / df) + 360.0) % 360.0
    elif mx == gf:
        h = (60.0 * ((bf - rf) / df) + 120.0) % 360.0
    else:
        h = (60.0 * ((rf - gf) / df) + 240.0) % 360.0
    s = 0.0 if mx == 0 else df / mx
    return h, s, mx


def _normalize_chart_type(val, default='line'):
    if val is None:
        return default
    s = str(val).strip().lower()
    if s in _STICK_TYPES:
        return 'sticks'
    if s in _LINE_TYPES:
        return 'line'
    if s in _BAR_TYPES:
        return 'bar'
    if any(k in s for k in ('stick', 'stem', 'impulse', 'vline', 'spike', '竖线', '谱线')):
        return 'sticks'
    if any(k in s for k in ('bar', 'column', '柱', '棒')):
        return 'bar'
    if any(k in s for k in ('line', 'curve', '折线', '曲线')):
        return 'line'
    return default


def _normalize_scale(val, axis_name):
    if val is None:
        return 'linear'
    s = str(val).strip().lower()
    if s in _LINEAR_SCALES:
        return 'linear'
    if s in _LOG_SCALES:
        return 'log'
    if s in _HEIGHT_SCALES:
        return 'height'
    if 'log' in s or '对数' in s:
        return 'log'
    if axis_name == 'y' and any(k in s for k in ('height', 'ratio', 'fraction', 'relat', 'norm', '比例', '高度')):
        return 'height'
    return s


def _extract_1d_bands(mask, lum, bg_l, horizontal, min_len, edge_skip):
    """Find contiguous dark achromatic line bands along rows (horizontal=True) or cols."""
    import numpy as np
    h, w = mask.shape
    primary_n = h if horizontal else w
    start_i = edge_skip
    end_i = primary_n - edge_skip
    raw_lines = []
    for idx in range(start_i, end_i):
        line_mask = mask[idx, :] if horizontal else mask[:, idx]
        nz = np.flatnonzero(line_mask)
        if nz.size < min_len:
            continue
        segs = _runs_with_gap(nz, max_gap=1)
        best = max(segs, key=lambda g: g[-1] - g[0])
        a, b = best[0], best[-1]
        span = b - a + 1
        if span < min_len:
            continue
        density = len(best) / float(span)
        if density < 0.80:
            continue
        prof = lum[idx, a:b + 1] if horizontal else lum[a:b + 1, idx]
        darkness = float(bg_l - np.mean(prof))
        if darkness < 35.0:
            continue
        raw_lines.append((idx, a, b, span, darkness))
    if not raw_lines:
        return []
    bands = []
    for item in raw_lines:
        idx, a, b, span, darkness = item
        placed = False
        for band in bands:
            if idx - band['indices'][-1] <= 3:
                ov = min(b, band['max_b']) - max(a, band['min_a']) + 1
                denom = max(1, min(span, band['max_b'] - band['min_a'] + 1))
                if ov / denom >= 0.6:
                    band['items'].append(item)
                    band['indices'].append(idx)
                    band['min_a'] = min(band['min_a'], a)
                    band['max_b'] = max(band['max_b'], b)
                    placed = True
                    break
        if not placed:
            bands.append({'items': [item], 'indices': [idx], 'min_a': a, 'max_b': b})
    out = []
    for band in bands:
        items = band['items']
        max_d = max(it[4] for it in items)
        core = [it for it in items if it[4] >= max_d * 0.65]
        weights = [max(1.0, it[4]) for it in core]
        center = sum(it[0] * wt for it, wt in zip(core, weights)) / sum(weights)
        darkest = max(core, key=lambda it: (it[4], it[3]))
        a = min(it[1] for it in core if it[4] >= max_d * 0.85)
        b = max(it[2] for it in core if it[4] >= max_d * 0.85)
        if abs(a - darkest[1]) > 4:
            a = darkest[1]
        if abs(b - darkest[2]) > 4:
            b = darkest[2]
        out.append({
            'center': center,
            'a': int(a),
            'b': int(b),
            'length': int(b - a),
            'darkness': float(max_d),
            'lo_idx': int(min(band['indices'])),
            'hi_idx': int(max(band['indices'])),
            'half_thick': max(1, int(math.ceil((max(band['indices']) - min(band['indices']) + 1) / 2.0))),
        })
    return out


def detect_plot_box(rgb):
    """Auto-detect [left, top, right, bottom] plot frame for 4-spine boxed and 2-spine L-shaped axes."""
    import numpy as np
    h, w = rgb.shape[:2]
    lum = 0.299 * rgb[..., 0] + 0.587 * rgb[..., 1] + 0.114 * rgb[..., 2]
    chroma = rgb.max(axis=2) - rgb.min(axis=2)
    bg_l = float(np.percentile(lum, 90))
    min_h_len = max(25, int(0.24 * w))
    min_v_len = max(25, int(0.22 * h))
    ctol = max(8, int(0.03 * max(w, h)))

    for strict_pass in (True, False):
        if strict_pass:
            dark = (lum < min(175.0, bg_l - 55.0)) & (chroma < 45.0)
        else:
            dark = (lum < min(205.0, bg_l - 28.0)) & (chroma < 70.0)
        for edge_skip in (1, 0):
            h_bands = _extract_1d_bands(dark, lum, bg_l, True, min_h_len, edge_skip)
            v_bands = _extract_1d_bands(dark, lum, bg_l, False, min_v_len, edge_skip)
            if not h_bands or not v_bands:
                continue
            best_pair = None
            best_score = -1.0
            for lb in v_bands:
                if lb['center'] > 0.55 * w:
                    continue
                for bb in h_bands:
                    if bb['center'] < 0.40 * h:
                        continue
                    if abs(lb['center'] - bb['a']) > ctol or abs(bb['center'] - lb['b']) > ctol:
                        continue
                    l_est = lb['center']
                    b_est = bb['center']
                    r_est = float(bb['b'])
                    t_est = float(lb['a'])
                    if r_est - l_est < min_h_len or b_est - t_est < min_v_len:
                        continue
                    top_match = None
                    for tb in h_bands:
                        if tb is bb:
                            continue
                        if (abs(tb['center'] - t_est) <= ctol and
                                abs(tb['a'] - l_est) <= ctol and
                                abs(tb['b'] - r_est) <= ctol):
                            if top_match is None or tb['darkness'] > top_match['darkness']:
                                top_match = tb
                    right_match = None
                    for rb in v_bands:
                        if rb is lb:
                            continue
                        if (abs(rb['center'] - r_est) <= ctol and
                                abs(rb['a'] - t_est) <= ctol and
                                abs(rb['b'] - b_est) <= ctol):
                            if right_match is None or rb['darkness'] > right_match['darkness']:
                                right_match = rb
                    min_dark = min(lb['darkness'], bb['darkness'])
                    dark_factor = 0.4 + 0.6 * min(1.0, min_dark / 180.0)
                    span_score = (bb['length'] / float(w) + lb['length'] / float(h))
                    area_score = ((r_est - l_est) * (b_est - t_est)) / float(w * h)
                    box_bonus = 0.25 if (top_match and right_match) else 0.0
                    score = (span_score + area_score) * dark_factor + box_bonus
                    if score > best_score:
                        best_score = score
                        best_pair = (lb, bb, top_match, right_match)
            if best_pair is not None:
                lb, bb, tb, rb = best_pair
                l = int(round(lb['center']))
                b = int(round(bb['center']))
                t = int(round(tb['center'])) if tb is not None else int(lb['a'])
                r = int(round(rb['center'])) if rb is not None else int(bb['b'])
                l = max(0, min(l, w - 2))
                r = max(l + 1, min(r, w - 1))
                t = max(0, min(t, h - 2))
                b = max(t + 1, min(b, h - 1))
                pads = {
                    'left': lb['half_thick'],
                    'bottom': bb['half_thick'],
                    'top': tb['half_thick'] if tb is not None else 0,
                    'right': rb['half_thick'] if rb is not None else 0,
                }
                edges = {
                    'left_lo': lb['lo_idx'], 'left_hi': lb['hi_idx'],
                    'bottom_lo': bb['lo_idx'], 'bottom_hi': bb['hi_idx'],
                    'top_lo': tb['lo_idx'] if tb is not None else t,
                    'top_hi': tb['hi_idx'] if tb is not None else t,
                    'right_lo': rb['lo_idx'] if rb is not None else r,
                    'right_hi': rb['hi_idx'] if rb is not None else r,
                }
                return [l, t, r, b], {
                    'method': 'spine_detection',
                    'spines': 'box' if (tb is not None and rb is not None) else 'L',
                    'spine_pads': pads,
                    'spine_edges': edges,
                    'score': round(best_score, 4),
                }
            left_cands = [v for v in v_bands if v['center'] < 0.5 * w]
            bot_cands = [hb for hb in h_bands if hb['center'] > 0.45 * h]
            if left_cands and bot_cands:
                lb = max(left_cands, key=lambda v: v['length'] * v['darkness'])
                bb = max(bot_cands, key=lambda hb: hb['length'] * hb['darkness'])
                l = int(round(lb['center']))
                b = int(round(bb['center']))
                t = int(lb['a'])
                r = int(bb['b'])
                if 0 <= l < r < w and 0 <= t < b < h:
                    return [l, t, r, b], {
                        'method': 'detached_spine_fallback',
                        'spines': 'L',
                        'spine_pads': {'left': lb['half_thick'], 'bottom': bb['half_thick'], 'top': 0, 'right': 0},
                        'spine_edges': {
                            'left_lo': lb['lo_idx'], 'left_hi': lb['hi_idx'],
                            'bottom_lo': bb['lo_idx'], 'bottom_hi': bb['hi_idx'],
                            'top_lo': t, 'top_hi': t, 'right_lo': r, 'right_hi': r,
                        },
                    }

    panel = (lum >= 195.0) & (lum <= 246.0) & (chroma < 20.0)
    row_frac = panel.mean(axis=1)
    col_frac = panel.mean(axis=0)
    ys = np.flatnonzero(row_frac > 0.35)
    xs = np.flatnonzero(col_frac > 0.35)
    if ys.size >= min_v_len and xs.size >= min_h_len:
        yg = max(_runs_with_gap(ys, max_gap=4), key=lambda g: g[-1] - g[0])
        xg = max(_runs_with_gap(xs, max_gap=4), key=lambda g: g[-1] - g[0])
        if (yg[-1] - yg[0] + 1) >= min_v_len and (xg[-1] - xg[0] + 1) >= min_h_len:
            l, t, r, b = int(xg[0]), int(yg[0]), int(xg[-1]), int(yg[-1])
            return [l, t, r, b], {
                'method': 'gray_panel_fallback',
                'spines': 'panel',
                'spine_pads': {'left': 1, 'bottom': 1, 'top': 1, 'right': 1},
                'spine_edges': {
                    'left_lo': l, 'left_hi': l, 'bottom_lo': b, 'bottom_hi': b,
                    'top_lo': t, 'top_hi': t, 'right_lo': r, 'right_hi': r,
                },
            }

    raise ValueError('Could not auto-detect plot bounding box from image; supply plot ROI in meta.json')


def _scan_tick_blobs(lum, chroma, bg_l, plot, axis_name, direction, spine_edges):
    """Trace attached dark achromatic tick marks outward or inward from the bottom (x) or left (y) spine."""
    import numpy as np
    h, w = lum.shape
    l, t, r, b = plot
    span = (r - l) if axis_name == 'x' else (b - t)
    max_len = max(6, min(16, int(round(0.032 * max(h, w)))))
    max_w = max(6, min(12, int(round(0.018 * span))))

    dark_soft = (lum < min(215.0, bg_l - 22.0)) & (chroma < 65.0)
    darkness_map = np.maximum(0.0, bg_l - lum) * (chroma < 65.0)

    if axis_name == 'x':
        u0 = max(0, l - 2)
        u1 = min(w - 1, r + 2)
        if direction == 'out':
            base = (spine_edges.get('bottom_hi', b) if spine_edges else b) + 1
            while base < h - 2 and float(dark_soft[base, l:r + 1].mean()) > 0.50:
                base += 1
            step = 1
        else:
            base = (spine_edges.get('bottom_lo', b) if spine_edges else b) - 1
            while base > t + 2 and float(dark_soft[base, l:r + 1].mean()) > 0.50:
                base -= 1
            step = -1
        lengths = np.zeros(u1 - u0 + 1, dtype=int)
        strengths = np.zeros(u1 - u0 + 1, dtype=float)
        for idx, x in enumerate(range(u0, u1 + 1)):
            k = 0
            s_val = 0.0
            for d in range(max_len):
                y = base + d * step
                if y < 0 or y >= h:
                    break
                if dark_soft[y, x]:
                    k += 1
                    s_val += float(darkness_map[y, x])
                else:
                    if d == 0 and y + step >= 0 and y + step < h and dark_soft[y + step, x]:
                        continue
                    break
            lengths[idx] = k
            strengths[idx] = s_val
    else:
        u0 = max(0, t - 2)
        u1 = min(h - 1, b + 2)
        if direction == 'out':
            base = (spine_edges.get('left_lo', l) if spine_edges else l) - 1
            while base > 1 and float(dark_soft[t:b + 1, base].mean()) > 0.50:
                base -= 1
            step = -1
        else:
            base = (spine_edges.get('left_hi', l) if spine_edges else l) + 1
            while base < r - 2 and float(dark_soft[t:b + 1, base].mean()) > 0.50:
                base += 1
            step = 1
        lengths = np.zeros(u1 - u0 + 1, dtype=int)
        strengths = np.zeros(u1 - u0 + 1, dtype=float)
        for idx, y in enumerate(range(u0, u1 + 1)):
            k = 0
            s_val = 0.0
            for d in range(max_len):
                x = base + d * step
                if x < 0 or x >= w:
                    break
                if dark_soft[y, x]:
                    k += 1
                    s_val += float(darkness_map[y, x])
                else:
                    if d == 0 and x + step >= 0 and x + step < w and dark_soft[y, x + step]:
                        continue
                    break
            lengths[idx] = k
            strengths[idx] = s_val

    # Reject long solid lines / curve crossings touching inward spine (max_len reached)
    min_req_len = 2 if int(lengths.max()) >= 2 else 1
    valid_u = np.flatnonzero((lengths >= min_req_len) & (lengths < max_len) & (strengths >= 45.0))
    if valid_u.size == 0:
        return []
    blobs = []
    for g in runs(valid_u):
        if len(g) > max_w:
            continue
        sub_l = lengths[g]
        sub_s = strengths[g]
        peak_l = int(sub_l.max())
        # Weighted subpixel centroid emphasizing the core longest tick pixels
        core_mask = sub_l >= max(1, peak_l - 1)
        g_arr = np.array(g, dtype=float)
        w_arr = np.where(core_mask, sub_s, sub_s * 0.25)
        w_sum = float(w_arr.sum())
        if w_sum <= 0:
            continue
        center = float(u0 + np.sum(g_arr * w_arr) / w_sum)
        blobs.append({
            'center': center,
            'len': peak_l,
            'strength': float(sub_s.sum()),
            'width': len(g),
        })
    return blobs


def _fit_ticks_to_blobs(blobs, vals_sorted, fwd, lo, hi, direction_bonus, direction='out'):
    """Match N expected ticks against detected tick blobs via affine model search + LSQ refinement."""
    n = len(vals_sorted)
    span = float(hi - lo)
    if len(blobs) < min(2, n) or span <= 10.0:
        return None
    tol_px = max(2.0, min(3.5, 0.006 * span))
    max_len_all = max(b['len'] for b in blobs)

    # Build candidate pools: major-length ticks first (handles log-axis minor ticks!), then all ticks
    pools = []
    if len(blobs) > n and max_len_all >= 4:
        major_thr = max(3, int(math.floor(0.75 * max_len_all + 0.01)))
        majors = [b for b in blobs if b['len'] >= major_thr]
        if len(majors) >= max(2, n - 2):
            pools.append((majors, True))
    pools.append((blobs, False))

    best_solution = None
    best_score = None

    for pool, is_major_pool in pools:
        m = len(pool)
        if n == 2:
            if m == 2:
                c0, c1 = pool[0]['center'], pool[1]['center']
                if c1 - c0 >= 0.30 * span and (c0 - lo) <= 0.35 * span and (hi - c1) <= 0.35 * span:
                    if lo - 2.5 <= c0 <= hi + 2.5 and lo - 2.5 <= c1 <= hi + 2.5:
                        score = (2, 1 if is_major_pool else 0, direction_bonus,
                                 0.5 * (pool[0]['len'] + pool[1]['len']), 0.0, (c1 - c0) / span)
                        if best_score is None or score > best_score:
                            best_score = score
                            best_solution = [
                                {'pixel': float(c0), 'value': float(vals_sorted[0])},
                                {'pixel': float(c1), 'value': float(vals_sorted[1])},
                            ]
            continue

        # N >= 3: hypothesize affine mapping from index pairs (i, j)
        anchor_idx_pairs = [(0, n - 1)]
        if n >= 4:
            anchor_idx_pairs.extend([(0, n - 2), (1, n - 1), (1, n - 2)])

        centers = [b['center'] for b in pool]
        major_ref_len = max(3, int(round(0.80 * max_len_all))) if max_len_all >= 4 else max_len_all

        for i_idx, j_idx in anchor_idx_pairs:
            df_ij = fwd[j_idx] - fwd[i_idx]
            if df_ij == 0:
                continue
            for a_idx in range(m):
                pa = centers[a_idx]
                for b_idx in range(a_idx + 1, m):
                    pb = centers[b_idx]
                    dp = pb - pa
                    if dp <= 0.15 * span:
                        continue
                    slope_p_per_f = dp / df_ij
                    p_preds = [pa + (fk - fwd[i_idx]) * slope_p_per_f for fk in fwd]
                    if p_preds[0] < lo - 2.5 or p_preds[-1] > hi + 2.5:
                        continue
                    pred_span = p_preds[-1] - p_preds[0]
                    if pred_span < 0.25 * span:
                        continue

                    matched_pairs = []
                    used_b = set()
                    for k_idx, pp in enumerate(p_preds):
                        best_bi = None
                        best_d = tol_px + 1e-9
                        for bi, bc in enumerate(centers):
                            if bi in used_b:
                                continue
                            d = abs(bc - pp)
                            if d < best_d:
                                best_d = d
                                best_bi = bi
                        if best_bi is not None:
                            used_b.add(best_bi)
                            matched_pairs.append((k_idx, best_bi))

                    matched_ks = {k for k, _ in matched_pairs}
                    # On boxed plots with inward ticks, corner ticks at lo/hi merge into the perpendicular spines
                    missing_ks = [k for k in range(n) if k not in matched_ks]
                    inward_corners_only = (
                        direction == 'in' and n >= 4 and len(matched_pairs) >= max(2, n - 2) and
                        all(k in (0, n - 1) for k in missing_ks) and
                        all((abs(p_preds[k] - lo) <= 3.5 if k == 0 else abs(p_preds[k] - hi) <= 3.5) for k in missing_ks)
                    )
                    min_needed = n if n <= 3 else max(3, int(math.ceil(0.75 * n)))
                    if len(matched_pairs) < min_needed and not inward_corners_only:
                        continue

                    fs = [fwd[k] for k, _ in matched_pairs]
                    ps = [centers[bi] for _, bi in matched_pairs]
                    fm = sum(fs) / len(fs)
                    pm = sum(ps) / len(ps)
                    denom = sum((fv - fm) ** 2 for fv in fs)
                    if denom <= 0:
                        continue
                    slope_pf = sum((fv - fm) * (pv - pm) for fv, pv in zip(fs, ps)) / denom
                    if slope_pf == 0:
                        continue
                    inter_p = pm - slope_pf * fm
                    res = [abs(slope_pf * fv + inter_p - pv) for fv, pv in zip(fs, ps)]
                    max_res = max(res)
                    if max_res > (1.2 if inward_corners_only else 1.8):
                        continue
                    rms_res = math.sqrt(sum(r * r for r in res) / len(res))

                    fitted_all = [slope_pf * fk + inter_p for fk in fwd]
                    if fitted_all[0] < lo - 2.5 or fitted_all[-1] > hi + 2.5:
                        continue
                    if not all(fitted_all[k + 1] > fitted_all[k] + 1.0 for k in range(n - 1)):
                        continue

                    unmatched_major_in = 0
                    matched_centers = [centers[bi] for _, bi in matched_pairs]
                    for b_obj in blobs:
                        if b_obj['len'] < major_ref_len:
                            continue
                        bc = b_obj['center']
                        if fitted_all[0] - 1.5 <= bc <= fitted_all[-1] + 1.5:
                            if all(abs(bc - mc) > tol_px + 1.0 for mc in matched_centers):
                                unmatched_major_in += 1

                    if unmatched_major_in >= max(2, n // 2):
                        continue

                    avg_len = sum(pool[bi]['len'] for _, bi in matched_pairs) / len(matched_pairs)
                    full_match = 1 if (len(matched_pairs) == n or inward_corners_only) else 0
                    score = (
                        full_match,
                        len(matched_pairs),
                        -unmatched_major_in,
                        round(avg_len, 2),
                        direction_bonus,
                        -round(rms_res, 3),
                        round((fitted_all[-1] - fitted_all[0]) / span, 3),
                    )
                    if best_score is None or score > best_score:
                        best_score = score
                        matched_map = {k: centers[bi] for k, bi in matched_pairs}
                        best_solution = [
                            {'pixel': float(matched_map.get(k, fitted_all[k])), 'value': float(vals_sorted[k])}
                            for k in range(n)
                        ]
    return best_solution


def _detect_axis_tick_pixels(rgb, plot, axis_name, tick_values, axis_kind, spine_pads, spine_edges=None):
    """Detect outward (or fallback inward) tick marks along bottom (x) or left (y) spine."""
    import numpy as np
    if len(tick_values) < 2 or axis_kind == 'height':
        return None
    l, t, r, b = plot
    lum = 0.299 * rgb[..., 0] + 0.587 * rgb[..., 1] + 0.114 * rgb[..., 2]
    chroma = rgb.max(axis=2) - rgb.min(axis=2)
    bg_l = float(np.percentile(lum, 90))

    if axis_name == 'x':
        lo, hi = float(l), float(r)
        vals_sorted = sorted(tick_values)
    else:
        lo, hi = float(t), float(b)
        vals_sorted = sorted(tick_values, reverse=True)
    fwd = [math.log10(v) if axis_kind == 'log' else float(v) for v in vals_sorted]

    for direction, dir_bonus in (('out', 1), ('in', 0)):
        blobs = _scan_tick_blobs(lum, chroma, bg_l, plot, axis_name, direction, spine_edges)
        if not blobs:
            continue
        fitted = _fit_ticks_to_blobs(blobs, vals_sorted, fwd, lo, hi, dir_bonus, direction=direction)
        if fitted is not None:
            return fitted
    return None


def _estimate_bg_rgb(crop):
    """Estimate background RGB inside the plot crop (handles white, off-white, seaborn/ggplot gray)."""
    import numpy as np
    flat = crop.reshape(-1, 3)
    lum = 0.299 * flat[:, 0] + 0.587 * flat[:, 1] + 0.114 * flat[:, 2]
    chroma = flat.max(axis=1) - flat.min(axis=1)
    q75 = float(np.percentile(lum, 75))
    bg_mask = (lum >= q75) & (chroma < 28.0)
    if int(bg_mask.sum()) >= 20:
        return np.median(flat[bg_mask], axis=0)
    return np.array([255.0, 255.0, 255.0], dtype=float)


def _calibrate_series_colors(rgb, plot, spine_pads, series_list):
    """For flexible-mode named/shifted colors with few matches, calibrate internal _match_rgb (preserving declared hex)."""
    import numpy as np
    l, t, r, b = plot
    lp = max(2, spine_pads.get('left', 1) + 1)
    rp = max(2, spine_pads.get('right', 1) + 1)
    tp = max(2, spine_pads.get('top', 1) + 1)
    bp = max(2, spine_pads.get('bottom', 1) + 1)
    if (r - rp) <= (l + lp) or (b - bp) <= (t + tp):
        return
    interior = rgb[t + tp:b - bp + 1, l + lp:r - rp + 1]
    bg_rgb = _estimate_bg_rgb(interior)
    flat = interior.reshape(-1, 3)

    need_idx = []
    for idx, s in enumerate(series_list):
        if s.get('_explicit_tolerance'):
            continue
        target = np.array(s['_match_rgb'], dtype=float)
        # Check CORE ink matches (strict perp & alpha>=0.45 or Euclidean<=55) so faint fringes don't mask palette mismatch
        d_vec = target - bg_rgb
        d_len2 = float(np.dot(d_vec, d_vec))
        euc = np.linalg.norm(flat - target, axis=1)
        if d_len2 > 225.0:
            diff = flat - bg_rgb
            alpha = np.dot(diff, d_vec) / d_len2
            proj = np.clip(alpha, 0.0, 1.15)[:, None] * d_vec[None, :]
            e_perp = np.linalg.norm(diff - proj, axis=1)
            chroma_t = max(target) - min(target)
            if chroma_t >= 30.0:
                p_chroma = flat.max(axis=1) - flat.min(axis=1)
                core_ok = (euc <= 55.0) | ((e_perp <= 18.0) & (alpha >= 0.45) & (p_chroma >= 20.0))
            else:
                core_ok = (euc <= 50.0) | ((e_perp <= 18.0) & (alpha >= 0.50))
            count = int(core_ok.sum())
        else:
            count = int((euc <= 55.0).sum())
        if count < 15:
            need_idx.append(idx)
    if not need_idx:
        return

    lum = 0.299 * flat[:, 0] + 0.587 * flat[:, 1] + 0.114 * flat[:, 2]
    chroma = flat.max(axis=1) - flat.min(axis=1)
    bg_l = float(0.299 * bg_rgb[0] + 0.587 * bg_rgb[1] + 0.114 * bg_rgb[2])
    ink_mask = (chroma >= 28.0) | ((lum < bg_l - 95.0) & (flat.min(axis=1) < 160.0))
    ink = flat[ink_mask]
    if ink.shape[0] < 10:
        return

    q = (ink // 16).astype(int)
    keys, inv, counts = np.unique(q, axis=0, return_inverse=True, return_counts=True)
    order = np.argsort(-counts)
    clusters = []
    for k_idx in order:
        if counts[k_idx] < 5:
            break
        pts = ink[inv == k_idx]
        med = np.median(pts, axis=0)
        merged = False
        for cl in clusters:
            if float(np.linalg.norm(med - cl['rgb'])) <= 42.0:
                cl['count'] += int(counts[k_idx])
                merged = True
                break
        if not merged:
            hsv = _rgb_to_hsv(float(med[0]), float(med[1]), float(med[2]))
            clusters.append({'rgb': med, 'hsv': hsv, 'count': int(counts[k_idx])})
        if len(clusters) >= 24:
            break
    if not clusters:
        return

    taken_clusters = set()
    for idx, s in enumerate(series_list):
        if idx in need_idx:
            continue
        target = np.array(s['_match_rgb'], dtype=float)
        for ci, cl in enumerate(clusters):
            if float(np.linalg.norm(cl['rgb'] - target)) <= 45.0:
                taken_clusters.add(ci)

    pairs = []
    for idx in need_idx:
        decl_rgb = series_list[idx]['_rgb']
        dh0, ds0, dv0 = _rgb_to_hsv(*decl_rgb)
        for ci, cl in enumerate(clusters):
            if ci in taken_clusters:
                continue
            ch, cs, cv = cl['hsv']
            rgb_dist = float(np.linalg.norm(cl['rgb'] - np.array(decl_rgb, dtype=float)))
            if ds0 >= 0.2:
                if cs < 0.15:
                    continue
                hue_diff = min(abs(dh0 - ch), 360.0 - abs(dh0 - ch))
                if hue_diff > 65.0:
                    continue
                cost = hue_diff * 2.5 + (rgb_dist / 255.0) * 60.0 + abs(dv0 - cv) * 20.0
            else:
                if cs > 0.25:
                    continue
                if abs(dv0 - cv) > 0.45:
                    continue
                cost = abs(dv0 - cv) * 100.0 + (rgb_dist / 255.0) * 40.0
            pairs.append((cost, idx, ci))
    pairs.sort(key=lambda x: x[0])
    assigned_s = set()
    for _, idx, ci in pairs:
        if idx in assigned_s or ci in taken_clusters:
            continue
        cl = clusters[ci]
        rgb_t = tuple(int(round(v)) for v in cl['rgb'])
        hex_c = '#{:02x}{:02x}{:02x}'.format(*rgb_t)
        series_list[idx]['declared_color'] = series_list[idx]['color']
        series_list[idx]['_match_rgb'] = rgb_t
        # Preserve exact declared hex in SVG; only update SVG color if user gave a generic color name
        if series_list[idx].get('_is_named_color'):
            series_list[idx]['color'] = hex_c
        series_list[idx]['color_calibrated'] = True
        assigned_s.add(idx)
        taken_clusters.add(ci)


class Axis:
    def __init__(self, spec, lo, hi, name, strict_mode=True):
        self.kind, self.name = spec['type'], spec['label']
        self.explicit_empty_ticks = bool(spec.get('explicit_empty_ticks', False))
        if name == 'x' and self.kind not in ('linear', 'log'):
            raise ValueError('Only linear or log x supported')
        if self.kind not in ('linear', 'log', 'height'):
            raise ValueError('Unsupported axis type')
        if self.kind == 'height':
            low, high = map(number, spec['height_range'])
            calibration = [{'pixel': hi, 'value': low}, {'pixel': lo, 'value': high}]
            self.ticks = spec.get('ticks', [])
            if low == high:
                raise ValueError('Degenerate height range')
        else:
            calibration = spec.get('calibration_anchors') or spec['ticks']
            self.ticks = spec.get('ticks', calibration)
        roi_tol = 1e-6 if strict_mode else 3.0
        pairs = sorted((number(t['pixel']), self.forward(number(t['value']))) for t in calibration)
        if len(pairs) < 2 or len({p for p, _ in pairs}) != len(pairs):
            raise ValueError('Need two distinct tick pixel anchors')
        if any(not (lo - roi_tol) <= p <= (hi + roi_tol) for p, _ in pairs):
            raise ValueError('Tick outside plot ROI')
        diffs = [b[1] - a[1] for a, b in zip(pairs, pairs[1:])]
        if not (all(d > 0 for d in diffs) or all(d < 0 for d in diffs)):
            raise ValueError('Tick values must be strictly monotonic with pixel position')
        pm = sum(p for p, v in pairs) / len(pairs)
        vm = sum(v for p, v in pairs) / len(pairs)
        self.a = sum((p - pm) * (v - vm) for p, v in pairs) / sum((p - pm) ** 2 for p, v in pairs)
        self.b = vm - self.a * pm
        self.residual = max(abs((self.a * p + self.b - v) / self.a) for p, v in pairs)
        limit = number(spec.get('max_residual_px', 2))
        if limit < 0 or self.residual > limit:
            raise ValueError('Inconsistent tick calibration exceeds residual tolerance')
        self.anchor_error = number(spec.get('anchor_uncertainty_px', 1))
        if self.anchor_error < 0:
            raise ValueError('Negative anchor uncertainty')
        self.lo = float(lo)
        self.hi = float(hi)
        self.report = {
            'type': self.kind, 'label': self.name,
            'pixel_to_value_formula': '10^(slope*pixel+intercept)' if self.kind == 'log' else 'slope*pixel+intercept',
            'fit': 'log10-space' if self.kind == 'log' else 'value-space',
            'slope': self.a, 'intercept': self.b,
            'pixel_direction': 'increases_with_pixel' if self.a > 0 else 'decreases_with_pixel',
            'value_domain': 'positive_values_only' if self.kind == 'log' else 'all_finite_real_values',
            'anchors': calibration, 'max_residual_px': self.residual,
            'anchor_uncertainty_px': self.anchor_error,
            'plot_endpoint_values': [self.value(lo), self.value(hi)],
            'calibration_source': spec.get('_calibration_source', 'explicit'),
        }
        validated_ticks = []
        for t in self.ticks:
            p, v = number(t['pixel']), number(t['value'])
            if not (lo - roi_tol) <= p <= (hi + roi_tol) or abs(self.pixel(v) - p) > limit:
                raise ValueError('Display tick inconsistent with calibration')
            validated_ticks.append(t)
        self.ticks = validated_ticks

    def forward(self, v):
        if self.kind == 'log':
            if v <= 0:
                raise ValueError('Log ticks must be positive')
            return math.log10(v)
        return v

    def value(self, p):
        v = self.a * p + self.b
        return 10 ** v if self.kind == 'log' else v

    def pixel(self, v):
        return (self.forward(v) - self.b) / self.a

    def interval(self, p, error):
        d = error + self.residual + self.anchor_error
        return sorted([self.value(p - d), self.value(p + d)])


def fmt(value, interval):
    u = max(abs(value - interval[0]), abs(interval[1] - value))
    place = math.floor(math.log10(u)) - 1 if u > 0 else -6
    v = round(value, -place)
    if v == 0:
        v = 0.0
    if abs(v) >= 1e9 or (0 < abs(value) < 1e-6):
        return format(v, '.8g')
    return format(v, f'.{max(0, min(12, -place))}f')


def _parse_plot_roi(local):
    for key in ('plot', 'plot_box', 'plot_bbox', 'plot_rect', 'plot_area', 'axes_box', 'bbox', 'roi'):
        if key not in local or local[key] is None:
            continue
        v = local[key]
        if isinstance(v, (list, tuple)) and len(v) == 4:
            if any(isinstance(p, bool) or not isinstance(p, (int, float)) for p in v):
                raise ValueError('plot needs four numeric image coordinates')
            if key == 'plot' and any(not isinstance(p, int) for p in v):
                raise ValueError('plot needs four integer image coordinates')
            return [int(round(p)) for p in v], key
        if isinstance(v, dict):
            if all(k in v for k in ('left', 'top', 'right', 'bottom')):
                return [int(round(number(v[k]))) for k in ('left', 'top', 'right', 'bottom')], key
            if all(k in v for k in ('x0', 'y0', 'x1', 'y1')):
                return [int(round(number(v[k]))) for k in ('x0', 'y0', 'x1', 'y1')], key
            if all(k in v for k in ('x', 'y', 'width', 'height')):
                x, y, ww, hh = (number(v[k]) for k in ('x', 'y', 'width', 'height'))
                return [int(round(x)), int(round(y)), int(round(x + ww)), int(round(y + hh))], key
            raise ValueError(f'Unsupported plot ROI object: {v}')
        raise ValueError('plot needs four integer image coordinates')
    return None, None


def _parse_range_value(val):
    if val is None:
        return None
    if isinstance(val, (list, tuple)) and len(val) == 2:
        a, b = _try_parse_number(val[0]), _try_parse_number(val[1])
        if a is not None and b is not None:
            return [a, b]
    if isinstance(val, dict):
        lo = val.get('min', val.get('start', val.get('low', val.get('lower'))))
        hi = val.get('max', val.get('end', val.get('high', val.get('upper'))))
        a, b = _try_parse_number(lo), _try_parse_number(hi)
        if a is not None and b is not None:
            return [a, b]
    return None


def _build_flexible_axis(local, axis_name, lo, hi, rgb, plot, spine_pads, spine_edges=None):
    """Normalize plain organizer axis metadata (nested or flat keys) into Axis spec."""
    axes_block = local.get('axes') if isinstance(local.get('axes'), dict) else {}
    raw_axis = None
    for k in (f'{axis_name}_axis', f'{axis_name}axis', axis_name):
        if isinstance(local.get(k), dict):
            raw_axis = local[k]
            break
    if raw_axis is None and isinstance(axes_block.get(axis_name), dict):
        raw_axis = axes_block[axis_name]
    ax = dict(raw_axis) if isinstance(raw_axis, dict) else {}

    # Label (+ optional unit)
    label = None
    for k in ('label', 'name', 'title', 'text'):
        if isinstance(ax.get(k), str) and ax[k].strip():
            label = ax[k].strip()
            break
    if label is None:
        for k in (f'{axis_name}label', f'{axis_name}_label', f'{axis_name}_name', f'{axis_name}_title'):
            if isinstance(local.get(k), str) and local[k].strip():
                label = local[k].strip()
                break
    unit = ax.get('unit') or ax.get('units') or local.get(f'{axis_name}_unit') or local.get(f'{axis_name}unit')
    if label is None:
        label = axis_name.upper()
    if isinstance(unit, str) and unit.strip() and unit.strip() not in label:
        label = f'{label} ({unit.strip()})'

    # Scale / type
    raw_scale = None
    for k in ('type', 'scale', 'mode', 'kind'):
        if ax.get(k) is not None:
            raw_scale = ax[k]
            break
    if raw_scale is None:
        for k in (f'{axis_name}_scale', f'{axis_name}scale', f'{axis_name}_type', f'{axis_name}type'):
            if local.get(k) is not None:
                raw_scale = local[k]
                break
    kind = _normalize_scale(raw_scale, axis_name)

    # Ticks
    raw_ticks = None
    for k in ('ticks', 'tick_values', 'values'):
        if k in ax:
            raw_ticks = ax[k]
            break
    if raw_ticks is None:
        for k in (f'{axis_name}_ticks', f'{axis_name}ticks'):
            if k in local:
                raw_ticks = local[k]
                break
    raw_tick_labels = ax.get('tick_labels', ax.get('labels'))
    if raw_tick_labels is None:
        for k in (f'{axis_name}_tick_labels', f'{axis_name}ticklabels'):
            if k in local:
                raw_tick_labels = local[k]
                break
    if raw_ticks is None and axis_name == 'x':
        for k in ('x_categories', 'categories'):
            if isinstance(local.get(k), list) and local[k]:
                raw_ticks = local[k]
                break

    explicit_empty_ticks = isinstance(raw_ticks, list) and len(raw_ticks) == 0

    # If raw_ticks already has explicit pixel anchors [{'pixel': ..., 'value': ...}, ...]
    if isinstance(raw_ticks, list) and raw_ticks and all(isinstance(t, dict) and 'pixel' in t and 'value' in t for t in raw_ticks):
        spec = dict(ax)
        spec['type'] = kind
        spec['label'] = label
        spec['ticks'] = raw_ticks
        spec['_calibration_source'] = 'explicit_pixel_anchors'
        if kind == 'height' and 'height_range' not in spec:
            vals = [number(t['value']) for t in raw_ticks]
            spec['height_range'] = [min(vals), max(vals)]
        return spec

    # Parse explicit range / limits / min+max
    rng = None
    for k in ('height_range', 'ratio_range', 'range', 'limits', 'lim', 'bounds', 'domain', 'min_max'):
        if k in ax:
            rng = _parse_range_value(ax[k])
            if rng is not None:
                break
    if rng is None:
        lo_v = ax.get('min', ax.get('start', ax.get('low', ax.get('lower'))))
        hi_v = ax.get('max', ax.get('end', ax.get('high', ax.get('upper'))))
        a, b = _try_parse_number(lo_v), _try_parse_number(hi_v)
        if a is not None and b is not None:
            rng = [a, b]
    if rng is None:
        top_keys = [f'{axis_name}_range', f'{axis_name}range', f'{axis_name}lim', f'{axis_name}_lim',
                    f'{axis_name}_bounds', f'{axis_name}_domain']
        if axis_name == 'y':
            top_keys = ['height_range', 'y_height_range'] + top_keys
        for k in top_keys:
            if k in local:
                rng = _parse_range_value(local[k])
                if rng is not None:
                    break
    if rng is None:
        lo_v = local.get(f'{axis_name}_min', local.get(f'{axis_name}min'))
        hi_v = local.get(f'{axis_name}_max', local.get(f'{axis_name}max'))
        a, b = _try_parse_number(lo_v), _try_parse_number(hi_v)
        if a is not None and b is not None:
            rng = [a, b]

    # Parse tick values (numeric or categorical)
    tick_vals = []
    tick_labels = []
    is_categorical = False
    if isinstance(raw_ticks, list) and raw_ticks:
        parsed_nums = []
        parsed_lbls = []
        all_numeric = True
        for i, item in enumerate(raw_ticks):
            if isinstance(item, dict) and 'value' in item:
                nv = _try_parse_number(item['value'])
                lbl = str(item.get('label', item['value']))
            else:
                nv = _try_parse_number(item)
                lbl = str(raw_tick_labels[i]) if isinstance(raw_tick_labels, list) and i < len(raw_tick_labels) else str(item)
            if nv is None:
                all_numeric = False
                break
            parsed_nums.append(nv)
            parsed_lbls.append(lbl)
        if all_numeric and len(parsed_nums) >= 2:
            tick_vals = parsed_nums
            tick_labels = parsed_lbls
        elif axis_name == 'x' and len(raw_ticks) >= 2:
            is_categorical = True
            tick_vals = [float(i) for i in range(len(raw_ticks))]
            tick_labels = [str(item) for item in raw_ticks]

    # Official S05 contract: y_ticks == [] explicitly maps plot box height ratio (bottom 0.0 -> top 1.0)
    if axis_name == 'y' and explicit_empty_ticks and rng is None:
        kind = 'height'

    # Height mode (relative coordinate-box height proportion)
    if kind == 'height':
        if rng is not None:
            h_low, h_high = rng[0], rng[1]
        elif tick_vals:
            h_low, h_high = min(tick_vals), max(tick_vals)
        else:
            h_low, h_high = 0.0, 1.0
        if h_low == h_high:
            raise ValueError('Degenerate height range')
        display_ticks = []
        if tick_vals:
            for v, lbl in zip(tick_vals, tick_labels):
                frac = (v - h_low) / (h_high - h_low)
                px = hi - frac * (hi - lo)
                if lo - 1e-6 <= px <= hi + 1e-6:
                    display_ticks.append({'pixel': float(px), 'value': float(v), 'label': lbl})
        return {
            'type': 'height', 'label': label, 'height_range': [float(h_low), float(h_high)],
            'ticks': display_ticks,
            'explicit_empty_ticks': explicit_empty_ticks or (not display_ticks),
            'max_residual_px': ax.get('max_residual_px', 2),
            'anchor_uncertainty_px': ax.get('anchor_uncertainty_px', 1),
            '_calibration_source': 'box_height_ratio',
        }

    # Linear or Log axis
    # Case 1: Explicit range given -> anchor [lo, hi] directly to range
    if rng is not None:
        v0, v1 = float(rng[0]), float(rng[1])
        if v0 == v1:
            raise ValueError(f'Degenerate {axis_name}_range')
        if kind == 'log' and (v0 <= 0 or v1 <= 0):
            raise ValueError('Log axis bounds must be positive')
        if axis_name == 'x':
            anchors = [{'pixel': float(lo), 'value': v0}, {'pixel': float(hi), 'value': v1}]
        else:
            anchors = [{'pixel': float(hi), 'value': v0}, {'pixel': float(lo), 'value': v1}]
        f0 = math.log10(v0) if kind == 'log' else v0
        f1 = math.log10(v1) if kind == 'log' else v1
        display_ticks = []
        if tick_vals:
            for v, lbl in zip(tick_vals, tick_labels):
                if kind == 'log' and v <= 0:
                    continue
                fv = math.log10(v) if kind == 'log' else v
                frac = (fv - f0) / (f1 - f0)
                px = (lo + frac * (hi - lo)) if axis_name == 'x' else (hi - frac * (hi - lo))
                if lo - 1e-6 <= px <= hi + 1e-6:
                    display_ticks.append({'pixel': float(px), 'value': float(v), 'label': lbl})
        if not display_ticks and not explicit_empty_ticks:
            if kind == 'log':
                e0, e1 = int(math.ceil(min(f0, f1) - 1e-9)), int(math.floor(max(f0, f1) + 1e-9))
                exps = list(range(e0, e1 + 1)) if e1 >= e0 else [f0, f1]
                for e in exps:
                    v = 10.0 ** e
                    frac = (e - f0) / (f1 - f0)
                    px = (lo + frac * (hi - lo)) if axis_name == 'x' else (hi - frac * (hi - lo))
                    if lo - 1e-6 <= px <= hi + 1e-6:
                        display_ticks.append({'pixel': float(px), 'value': float(v), 'label': _clean_tick_label(v)})
            else:
                for k in range(6):
                    frac = k / 5.0
                    v = v0 + frac * (v1 - v0)
                    px = (lo + frac * (hi - lo)) if axis_name == 'x' else (hi - frac * (hi - lo))
                    display_ticks.append({'pixel': float(px), 'value': float(v), 'label': _clean_tick_label(v)})
        return {
            'type': kind, 'label': label, 'calibration_anchors': anchors, 'ticks': display_ticks,
            'explicit_empty_ticks': explicit_empty_ticks,
            'max_residual_px': ax.get('max_residual_px', 2),
            'anchor_uncertainty_px': ax.get('anchor_uncertainty_px', 1),
            '_calibration_source': 'explicit_range',
        }

    # Case 2: Only tick values provided (official S05 layout) -> detect exact tick marks on spine, else map endpoints
    if len(tick_vals) >= 2:
        if kind == 'log' and any(v <= 0 for v in tick_vals):
            raise ValueError('Log ticks must be positive')
        detected = None
        if rgb is not None and plot is not None:
            detected = _detect_axis_tick_pixels(rgb, plot, axis_name, tick_vals, kind, spine_pads, spine_edges)
        if detected is not None:
            lbl_map = {float(v): lbl for v, lbl in zip(tick_vals, tick_labels)}
            for item in detected:
                item['label'] = lbl_map.get(item['value'], _clean_tick_label(item['value']))
            return {
                'type': kind, 'label': label, 'calibration_anchors': detected, 'ticks': detected,
                'explicit_empty_ticks': False,
                'max_residual_px': ax.get('max_residual_px', 2),
                'anchor_uncertainty_px': ax.get('anchor_uncertainty_px', 1),
                '_calibration_source': 'tick_mark_detection',
            }
        if is_categorical:
            v0, v1 = -0.5, float(len(tick_vals)) - 0.5
        else:
            v0, v1 = min(tick_vals), max(tick_vals)
        if v0 == v1:
            raise ValueError(f'Degenerate {axis_name} tick range')
        if axis_name == 'x':
            anchors = [{'pixel': float(lo), 'value': v0}, {'pixel': float(hi), 'value': v1}]
        else:
            anchors = [{'pixel': float(hi), 'value': v0}, {'pixel': float(lo), 'value': v1}]
        f0 = math.log10(v0) if kind == 'log' else v0
        f1 = math.log10(v1) if kind == 'log' else v1
        display_ticks = []
        for v, lbl in zip(tick_vals, tick_labels):
            fv = math.log10(v) if kind == 'log' else v
            frac = (fv - f0) / (f1 - f0)
            px = (lo + frac * (hi - lo)) if axis_name == 'x' else (hi - frac * (hi - lo))
            if lo - 1e-6 <= px <= hi + 1e-6:
                display_ticks.append({'pixel': float(px), 'value': float(v), 'label': lbl})
        return {
            'type': kind, 'label': label, 'calibration_anchors': anchors, 'ticks': display_ticks,
            'explicit_empty_ticks': False,
            'max_residual_px': ax.get('max_residual_px', 2),
            'anchor_uncertainty_px': ax.get('anchor_uncertainty_px', 1),
            '_calibration_source': 'spine_endpoint_fallback',
        }

    raise ValueError(f'Missing {axis_name}_axis calibration (need ticks or range/min+max)')


def _normalize_series_list(local, global_type, strict_mode, ya, plot):
    raw_series = None
    for k in ('series', 'curves', 'datasets', 'traces', 'legend', 'items', 'lines', 'bars', 'sticks', 'data_series'):
        if k in local and local[k]:
            raw_series = local[k]
            break
    if isinstance(raw_series, dict):
        converted = []
        for k, v in raw_series.items():
            if isinstance(v, dict):
                entry = dict(v)
                entry.setdefault('name', str(k))
                converted.append(entry)
            else:
                converted.append({'name': str(k), 'color': v, 'type': global_type})
        raw_series = converted
    if not isinstance(raw_series, list) or not raw_series:
        raise ValueError('Missing series definitions in metadata')

    l, t, r, b = plot
    normalized = []
    seen_names = set()
    for idx, item in enumerate(raw_series):
        if not isinstance(item, dict):
            raise ValueError('Each series entry must be a JSON object')
        name = None
        for k in ('name', 'label', 'id', 'series', 'legend', 'title'):
            if isinstance(item.get(k), str) and item[k].strip():
                name = item[k].strip()
                break
        if name is None:
            if strict_mode:
                raise ValueError('Missing series name')
            name = f'Series {idx + 1}'
        if name in seen_names:
            raise ValueError('Series names must be unique')
        seen_names.add(name)

        raw_type = None
        for k in ('kind', 'type', 'chart_type', 'plot_type'):
            if item.get(k) is not None:
                raw_type = item[k]
                break
        if strict_mode:
            if raw_type not in ('line', 'bar', 'sticks'):
                raise ValueError('Need line/bar/sticks and RGB color')
            stype = raw_type
        else:
            stype = _normalize_chart_type(raw_type, default=global_type)

        raw_color = None
        for k in ('color', 'hex', 'rgb', 'colour', 'stroke_color', 'fill_color', 'line_color', 'bar_color'):
            if item.get(k) is not None:
                raw_color = item[k]
                break
        if raw_color is None:
            raise ValueError(f'Series {name!r} missing color')
        hex_color, rgb_tuple, is_named = parse_color_rgb(raw_color)

        tol_explicit = 'tolerance_rgb' in item
        tol = number(item.get('tolerance_rgb', 65))
        if not 0 < tol <= 150:
            raise ValueError('Invalid RGB tolerance')
        max_run = item.get('max_run_px', 12 if strict_mode else max(28, int(0.10 * (b - t))))
        step = item.get('sample_step_px', 1)
        if max_run < 1 or step < 1:
            raise ValueError('Invalid sampling/stroke settings')
        if isinstance(step, bool) or not isinstance(step, int):
            raise ValueError('sample_step_px must be integer')

        s_out = {
            'name': name,
            'type': stype,
            'color': hex_color,
            '_rgb': rgb_tuple,
            '_match_rgb': rgb_tuple,
            '_is_named_color': is_named,
            '_explicit_tolerance': tol_explicit,
            'tolerance_rgb': tol,
            'max_run_px': max_run,
            'max_jump_px': item.get('max_jump_px', 18 if strict_mode else max(28, int(0.08 * (b - t)))),
            'sample_step_px': step,
            'stroke_width_px': item.get('stroke_width_px', 1.6),
            'min_height_px': item.get('min_height_px', 3),
            'min_width_px': item.get('min_width_px', 1 if stype == 'sticks' else 3),
            'baseline_tolerance_px': item.get('baseline_tolerance_px', 2 if strict_mode else 6),
            'flatness_px': item.get('flatness_px', 2 if strict_mode else 5),
        }
        if stype in ('bar', 'sticks'):
            if 'baseline_pixel' in item:
                bp = number(item['baseline_pixel'])
                if not t <= bp <= b:
                    raise ValueError('Bar baseline needs in-ROI pixel position and provenance')
                if strict_mode and stype == 'bar' and not (isinstance(item.get('baseline'), dict) and item['baseline'].get('source')):
                    raise ValueError('Bar baseline needs in-ROI pixel position and provenance')
                s_out['baseline_pixel'] = bp
            else:
                if strict_mode and stype == 'bar':
                    raise ValueError('Bar baseline needs in-ROI pixel position and provenance')
                bv = item.get('baseline_value')
                if bv is None and isinstance(item.get('baseline'), (int, float)) and not isinstance(item.get('baseline'), bool):
                    bv = item['baseline']
                if bv is not None:
                    bp = ya.pixel(number(bv))
                    s_out['baseline_pixel'] = float(max(t, min(b, bp)))
                else:
                    y_bot, y_top = ya.value(b), ya.value(t)
                    if ya.kind == 'height':
                        s_out['baseline_pixel'] = float(b)
                    elif ya.kind == 'linear' and min(y_bot, y_top) <= 0.0 <= max(y_bot, y_top):
                        s_out['baseline_pixel'] = float(max(t, min(b, ya.pixel(0.0))))
                    else:
                        s_out['baseline_pixel'] = float(b)
        normalized.append(s_out)
    return normalized


def validate_meta(raw, width, height, image=None):
    import numpy as np
    m_in = raw.get('digitizer_input', raw)
    if not isinstance(m_in, dict):
        raise ValueError('Metadata must be a JSON object')

    strict_mode = (m_in.get('schema') == SCHEMA)
    ignored_keys = sorted(k for k in m_in.keys() if k not in _KNOWN_TOP_KEYS)

    case_id = m_in.get('case_id') or raw.get('case_id') or raw.get('id') or raw.get('task_id')
    if strict_mode:
        if not isinstance(m_in.get('case_id'), str) or not m_in['case_id'].strip():
            raise ValueError('A real case_id required')
        prov = m_in.get('provenance', {}).get('mapping', {}) if isinstance(m_in.get('provenance'), dict) else {}
        if not all(prov.get(k) for k in ('plot', 'x_axis', 'y_axis', 'series')):
            raise ValueError('Need provenance.mapping source anchors: plot/x_axis/y_axis/series')
        case_id = m_in['case_id']
    else:
        if not isinstance(case_id, str) or not case_id.strip():
            case_id = 'auto-case'

    rgb = np.asarray(image, dtype=float) if image is not None else None
    plot, plot_key = _parse_plot_roi(m_in)
    roi_info = {
        'method': 'metadata', 'source_key': plot_key, 'spines': 'box',
        'spine_pads': {'left': 1, 'bottom': 1, 'top': 1, 'right': 1},
        'spine_edges': None,
    }
    if plot is None:
        if strict_mode:
            raise ValueError('plot needs four integer image coordinates')
        if rgb is None:
            raise ValueError('plot ROI missing and no image provided for auto-detection')
        plot, roi_info = detect_plot_box(rgb)
    l, t, r, b = plot
    if not (0 <= l < r < width and 0 <= t < b < height):
        raise ValueError('Invalid inclusive plot ROI')

    if strict_mode:
        if 'x_axis' not in m_in or 'y_axis' not in m_in:
            raise ValueError('Missing x_axis or y_axis')
        x_spec = m_in['x_axis']
        y_spec = m_in['y_axis']
        if not isinstance(x_spec, dict) or not isinstance(y_spec, dict):
            raise ValueError('Axis specs must be JSON objects')
        if x_spec.get('type') != 'height' and 'ticks' not in x_spec:
            raise ValueError('Missing x_axis ticks')
        if y_spec.get('type') != 'height' and 'ticks' not in y_spec:
            raise ValueError('Missing y_axis ticks')
    else:
        spine_edges = roi_info.get('spine_edges')
        x_spec = _build_flexible_axis(m_in, 'x', l, r, rgb, plot, roi_info['spine_pads'], spine_edges)
        y_spec = _build_flexible_axis(m_in, 'y', t, b, rgb, plot, roi_info['spine_pads'], spine_edges)

    xa = Axis(x_spec, l, r, 'x', strict_mode=strict_mode)
    ya = Axis(y_spec, t, b, 'y', strict_mode=strict_mode)

    raw_global_type = None
    for k in ('chart_type', 'plot_type', 'type', 'kind', 'chart_kind', 'figure_type'):
        if m_in.get(k) is not None:
            raw_global_type = m_in[k]
            break
    global_type = _normalize_chart_type(raw_global_type, default='line')
    series_list = _normalize_series_list(m_in, global_type, strict_mode, ya, plot)

    if not strict_mode and rgb is not None:
        _calibrate_series_colors(rgb, plot, roi_info['spine_pads'], series_list)

    exclusions = []
    for e in m_in.get('exclusions', []):
        if strict_mode:
            if not e.get('reason') or not e.get('source') or len(e.get('box', [])) != 4:
                raise ValueError('Exclusion needs box/reason/source')
        if not isinstance(e, dict) or len(e.get('box', [])) != 4:
            raise ValueError('Exclusion needs 4-element box')
        a, c, d, f = e['box']
        if not all(isinstance(v, int) and not isinstance(v, bool) for v in e['box']) or not (0 <= a <= d < width and 0 <= c <= f < height):
            raise ValueError('Exclusion outside image')
        exclusions.append(e)

    title = None
    for k in ('title', 'chart_title', 'figure_title', 'plot_title'):
        if isinstance(m_in.get(k), str) and m_in[k].strip():
            title = m_in[k].strip()
            break

    normalized = {
        'schema': SCHEMA if strict_mode else 'flexible',
        'meta_layout': SCHEMA if strict_mode else 'flexible',
        'strict_mode': strict_mode,
        'case_id': case_id,
        'title': title,
        'plot': plot,
        'plot_roi_info': roi_info,
        'x_axis': x_spec,
        'y_axis': y_spec,
        'series': series_list,
        'exclusions': exclusions,
        'inset_px': m_in.get('inset_px', 1),
        '_explicit_inset': 'inset_px' in m_in,
        'color_margin_rgb': m_in.get('color_margin_rgb', 8),
        'unresolved_regions': m_in.get('unresolved_regions'),
        'ignored_keys': ignored_keys,
    }
    return normalized, xa, ya


def point(name, px, py, xerr, yerr, xa, ya):
    x, y = xa.value(px), ya.value(py)
    xi, yi = xa.interval(px, xerr), ya.interval(py, yerr)
    return {
        'series': name, 'pixel': [px, py], 'x': x, 'y': y,
        'x_interval': xi, 'y_interval': yi,
        'csv_x': fmt(x, xi), 'csv_y': fmt(y, yi),
    }


def _match_series_pixels_flexible(crop, ss):
    """Alpha-blend + JPEG-4:2:0 hue-plane color matching in RGB space."""
    import numpy as np
    h, w = crop.shape[:2]
    n_s = len(ss)
    bg_rgb = _estimate_bg_rgb(crop)
    bg_l = float(0.299 * bg_rgb[0] + 0.587 * bg_rgb[1] + 0.114 * bg_rgb[2])
    diff = crop - bg_rgb[None, None, :]
    dev_bg = np.linalg.norm(diff, axis=2)
    pix_chroma = crop.max(axis=2) - crop.min(axis=2)
    pix_lum = 0.299 * crop[..., 0] + 0.587 * crop[..., 1] + 0.114 * crop[..., 2]
    pix_cvec = crop - crop.mean(axis=2, keepdims=True)

    match_rgbs = [np.array(s.get('_match_rgb', s['_rgb']), dtype=float) for s in ss]
    d_vecs = [c - bg_rgb for c in match_rgbs]
    d_norms = [float(np.linalg.norm(d)) for d in d_vecs]
    c_vecs = [c - float(c.mean()) for c in match_rgbs]
    c_norms = [float(np.linalg.norm(cv)) for cv in c_vecs]
    c_lums = [float(0.299 * c[0] + 0.587 * c[1] + 0.114 * c[2]) for c in match_rgbs]
    is_chrom = [float(c.max() - c.min()) >= 30.0 for c in match_rgbs]

    perp_tols = []
    hue_tols = []
    collinear_pairs = set()
    for i in range(n_s):
        min_other = 999.0
        min_hue_other = 999.0
        for j in range(n_s):
            if i == j or d_norms[j] < 15.0 or d_norms[i] < 15.0:
                continue
            cos_ang = float(np.dot(d_vecs[i], d_vecs[j]) / (d_norms[i] * d_norms[j]))
            if cos_ang > 0.978:
                collinear_pairs.add((i, j))
            proj = max(0.0, min(1.1, float(np.dot(d_vecs[i], d_vecs[j]) / (d_norms[j] ** 2)))) * d_vecs[j]
            pdist = float(np.linalg.norm(d_vecs[i] - proj))
            if pdist < min_other:
                min_other = pdist
            if is_chrom[i] and is_chrom[j] and c_norms[i] > 15.0 and c_norms[j] > 15.0:
                u_j = c_vecs[j] / c_norms[j]
                hproj = max(0.0, float(np.dot(c_vecs[i], u_j))) * u_j
                hdist = float(np.linalg.norm(c_vecs[i] - hproj))
                if hdist < min_hue_other:
                    min_hue_other = hdist
        base_tol = 40.0 if is_chrom[i] else 32.0
        if min_other < 85.0 and not any((i, j) in collinear_pairs for j in range(n_s)):
            base_tol = max(14.0, min(base_tol, 0.45 * min_other))
        perp_tols.append(base_tol)
        htol = 24.0
        if min_hue_other < 60.0:
            htol = max(10.0, min(htol, 0.40 * min_hue_other))
        hue_tols.append(htol)

    alphas = np.zeros((n_s, h, w), dtype=float)
    e_perps = np.full((n_s, h, w), np.inf, dtype=float)
    euc_dists = np.stack([np.linalg.norm(crop - c[None, None, :], axis=2) for c in match_rgbs])
    candidates = np.zeros((n_s, h, w), dtype=bool)

    for i in range(n_s):
        if d_norms[i] < 15.0:
            e_perps[i] = euc_dists[i]
            alphas[i] = np.clip(1.0 - euc_dists[i] / 120.0, 0.0, 1.0)
            candidates[i] = euc_dists[i] <= 40.0
            continue
        alpha = np.tensordot(diff, d_vecs[i], axes=([2], [0])) / (d_norms[i] ** 2)
        alpha_c = np.clip(alpha, 0.0, 1.18)
        proj = alpha_c[..., None] * d_vecs[i][None, None, :]
        e_perp = np.linalg.norm(diff - proj, axis=2)

        if is_chrom[i] and c_norms[i] >= 18.0:
            u_i = c_vecs[i] / c_norms[i]
            s_proj = np.tensordot(pix_cvec, u_i, axes=([2], [0]))
            sat_ratio = s_proj / c_norms[i]
            c_proj = np.maximum(0.0, s_proj)[..., None] * u_i[None, None, :]
            e_hue = np.linalg.norm(pix_cvec - c_proj, axis=2)
            eff_alpha = np.maximum(alpha, np.where((e_hue <= hue_tols[i]) & (sat_ratio >= 0.22), np.minimum(1.15, alpha * 0.65 + sat_ratio * 0.55), 0.0))
            alphas[i] = eff_alpha
            e_perps[i] = np.minimum(e_perp, e_hue + 0.15 * np.abs(pix_lum - c_lums[i]))

            min_dev = min(26.0, 0.24 * d_norms[i])
            min_chr = min(14.0, 0.25 * float(match_rgbs[i].max() - match_rgbs[i].min()))
            cand_line = (
                (e_perp <= perp_tols[i]) &
                (alpha >= 0.20) & (alpha <= 1.30) &
                (dev_bg >= min_dev) &
                (pix_chroma >= min_chr)
            )
            lum_ok = (pix_lum >= c_lums[i] - 60.0) & (pix_lum <= bg_l - 6.0)
            cand_hue = (
                (e_hue <= hue_tols[i]) &
                (sat_ratio >= 0.22) & (sat_ratio <= 1.35) &
                (pix_chroma >= min_chr) &
                (dev_bg >= min_dev) &
                lum_ok
            )
            cand = cand_line | cand_hue | ((euc_dists[i] <= min(48.0, float(ss[i].get('tolerance_rgb', 65)))) & (pix_chroma >= min_chr))
        elif is_chrom[i]:
            alphas[i] = alpha
            e_perps[i] = e_perp
            min_dev = min(26.0, 0.24 * d_norms[i])
            min_chr = min(14.0, 0.25 * float(match_rgbs[i].max() - match_rgbs[i].min()))
            cand = (
                (e_perp <= perp_tols[i]) &
                (alpha >= 0.20) & (alpha <= 1.30) &
                (dev_bg >= min_dev) &
                (pix_chroma >= min_chr)
            )
        else:
            alphas[i] = alpha
            e_perps[i] = e_perp
            cand = (
                (e_perp <= perp_tols[i]) &
                (alpha >= 0.42) & (alpha <= 1.25) &
                (pix_chroma <= 38.0) &
                (dev_bg >= 65.0)
            )
        candidates[i] = cand

    scores = e_perps + 0.08 * euc_dists
    for i, j in collinear_pairs:
        both = candidates[i] & candidates[j]
        scores[i] = np.where(both, euc_dists[i], scores[i])
        scores[j] = np.where(both, euc_dists[j], scores[j])

    eligible = np.where(candidates, scores, np.inf)
    nearest = eligible.argmin(axis=0)
    best = eligible.min(axis=0)
    shared = (candidates & (scores <= best[None, :, :] + 3.5)).sum(axis=0) > 1
    return candidates, nearest, shared, alphas, bg_rgb


def _detect_inplot_legend_masks(crop, bg_rgb, ss, masks, valid_interior):
    """Detect framed or frameless in-plot legend handles + text without masking real curves/sticks."""
    import numpy as np
    h, w = crop.shape[:2]
    n_s = len(ss)
    lum = 0.299 * crop[..., 0] + 0.587 * crop[..., 1] + 0.114 * crop[..., 2]
    chroma = crop.max(axis=2) - crop.min(axis=2)
    bg_l = float(0.299 * bg_rgb[0] + 0.587 * bg_rgb[1] + 0.114 * bg_rgb[2])

    any_chrom_series = np.zeros((h, w), dtype=bool)
    is_chrom = []
    for i, s in enumerate(ss):
        c = np.array(s.get('_match_rgb', s['_rgb']), dtype=float)
        chr_i = float(c.max() - c.min()) >= 30.0
        is_chrom.append(chr_i)
        if chr_i:
            any_chrom_series |= masks[i]
    # Use strict darkness (bg_l - 55) so light-gray #cccccc legend borders are NOT counted as text glyphs
    dark_text = (lum < bg_l - 55.0) & (chroma < 55.0) & (~any_chrom_series) & valid_interior

    min_hw = max(7, int(round(0.015 * w)))
    max_hw = min(85, max(32, int(round(0.22 * w))))
    max_line_hh = max(12, int(round(0.055 * h)))
    max_patch_hh = max(18, int(round(0.08 * h)))
    margin_xy = 3

    handle_cands = []
    for i, s in enumerate(ss):
        sm = masks[i] & valid_interior
        total_px = int(sm.sum())
        if total_px < 20:
            continue
        raw_pieces = []
        for ys, xs in _connected_components(sm):
            area = int(ys.size)
            if area < 4:
                continue
            x0, x1 = int(xs.min()), int(xs.max())
            y0, y1 = int(ys.min()), int(ys.max())
            cw, ch = x1 - x0 + 1, y1 - y0 + 1
            if cw > max_hw or ch > max(max_line_hh, max_patch_hh):
                continue
            if x0 < margin_xy or x1 > w - 1 - margin_xy or y0 < margin_xy or y1 > h - 1 - margin_xy:
                continue
            raw_pieces.append({'ys': ys, 'xs': xs, 'x0': x0, 'x1': x1, 'y0': y0, 'y1': y1, 'ym': 0.5 * (y0 + y1), 'area': area})

        raw_pieces.sort(key=lambda p: (round(p['ym'] / 3.0), p['x0']))
        merged_pieces = []
        for pc in raw_pieces:
            merged = False
            for mp in merged_pieces:
                if abs(pc['ym'] - mp['ym']) <= 2.2 and 0 < pc['x0'] - mp['x1'] <= 12:
                    new_w = pc['x1'] - mp['x0'] + 1
                    if new_w <= max_hw:
                        mp['ys'] = np.concatenate([mp['ys'], pc['ys']])
                        mp['xs'] = np.concatenate([mp['xs'], pc['xs']])
                        mp['x1'] = max(mp['x1'], pc['x1'])
                        mp['y0'] = min(mp['y0'], pc['y0'])
                        mp['y1'] = max(mp['y1'], pc['y1'])
                        mp['ym'] = 0.5 * (mp['y0'] + mp['y1'])
                        mp['area'] += pc['area']
                        merged = True
                        break
            if not merged:
                merged_pieces.append(dict(pc))

        for mp in merged_pieces:
            ys, xs = mp['ys'], mp['xs']
            x0, x1, y0, y1 = mp['x0'], mp['x1'], mp['y0'], mp['y1']
            cw, ch, area, ym = x1 - x0 + 1, y1 - y0 + 1, mp['area'], mp['ym']
            if cw < min_hw or cw > max_hw or area < 6:
                continue
            if (total_px - area) < max(15, int(1.2 * area)):
                continue

            is_line_handle = False
            is_patch_handle = False
            if ch <= max_line_hh:
                col_meds = []
                for xx in range(x0, x1 + 1):
                    col_ys = ys[xs == xx]
                    if col_ys.size:
                        col_meds.append(float(np.median(col_ys)))
                if len(col_meds) >= max(5, int(0.45 * cw)):
                    spread = float(np.percentile(col_meds, 90) - np.percentile(col_meds, 10))
                    if spread <= 3.0:
                        is_line_handle = True
            if not is_line_handle and 4 <= ch <= max_patch_hh and cw >= 0.8 * ch:
                fill_ratio = area / float(cw * ch)
                if fill_ratio >= 0.62 and y1 < h - max(10, int(0.05 * h)):
                    is_patch_handle = True

            if not (is_line_handle or is_patch_handle):
                continue

            band_y0, band_y1 = max(0, int(round(ym)) - 5), min(h, int(round(ym)) + 6)
            left_zone = sm[band_y0:band_y1, max(0, x0 - 18):max(0, x0 - 1)]
            right_zone = sm[band_y0:band_y1, min(w, x1 + 2):min(w, x1 + 19)]
            collinear_same = (int(left_zone.sum()) >= 5) or (int(right_zone.sum()) >= 5)

            ty0 = max(2, int(round(ym)) - 7)
            ty1 = min(h - 2, int(round(ym)) + 8)
            tx_start = x1 + 2
            tx_probe_end = min(w - 2, x1 + 22)
            has_text = False
            text_x1 = x1
            text_y0, text_y1 = y0, y1
            if tx_probe_end > tx_start + 2 and ty1 > ty0 + 3:
                probe = dark_text[ty0:ty1, tx_start:tx_probe_end]
                if int(probe.sum()) >= 5:
                    scan_end = min(w - 2, x1 + max(40, int(0.48 * w)))
                    strip = dark_text[ty0:ty1, tx_start:scan_end]
                    col_has = np.flatnonzero(strip.any(axis=0))
                    if col_has.size >= 4 and int(col_has[0]) <= 18:
                        tgroups = _runs_with_gap(col_has, max_gap=12)
                        first_g = tgroups[0]
                        if len(first_g) >= 4:
                            sub_strip = strip[:, first_g[0]:first_g[-1] + 1]
                            t_ys = np.flatnonzero(sub_strip.any(axis=1))
                            if t_ys.size >= 3 and (int(t_ys[-1]) - int(t_ys[0]) + 1) <= 16:
                                has_text = True
                                text_x1 = tx_start + int(first_g[-1])
                                text_y0 = min(y0, ty0 + int(t_ys[0]))
                                text_y1 = max(y1, ty0 + int(t_ys[-1]))

            handle_cands.append({
                'series': i, 'x0': x0, 'y0': y0, 'x1': x1, 'y1': y1,
                'cw': cw, 'ch': ch, 'ym': ym, 'area': area,
                'has_text': has_text, 'text_x1': text_x1,
                'text_y0': text_y0, 'text_y1': text_y1,
                'collinear_same': collinear_same,
                'is_patch': is_patch_handle,
            })

    if not handle_cands:
        return [np.zeros((h, w), dtype=bool) for _ in range(n_s)], []

    confirmed_groups = []
    used = set()

    if n_s >= 2:
        for idx_a, ca in enumerate(handle_cands):
            if idx_a in used:
                continue
            grp = [idx_a]
            grp_series = {ca['series']}
            for idx_b, cb in enumerate(handle_cands):
                if idx_b == idx_a or idx_b in used or cb['series'] in grp_series:
                    continue
                x_ov = min(ca['x1'], cb['x1']) - max(ca['x0'], cb['x0']) + 1
                x_aligned = abs(ca['x0'] - cb['x0']) <= 6 and (
                    abs(ca['x1'] - cb['x1']) <= 8 or (x_ov >= 0.5 * min(ca['cw'], cb['cw']) and (ca['has_text'] or cb['has_text']))
                )
                if x_aligned and 4.0 <= abs(ca['ym'] - cb['ym']) <= max(44.0, 0.22 * h):
                    grp.append(idx_b)
                    grp_series.add(cb['series'])
            if len(grp) >= 2:
                members = [handle_cands[k] for k in grp]
                members.sort(key=lambda c: c['ym'])
                max_dy = max(members[k + 1]['ym'] - members[k]['ym'] for k in range(len(members) - 1))
                if max_dy <= max(38.0, 0.16 * h) and (any(c['has_text'] for c in members) or max(c['cw'] for c in members) - min(c['cw'] for c in members) <= 4):
                    confirmed_groups.append(members)
                    used.update(grp)

        for idx_a, ca in enumerate(handle_cands):
            if idx_a in used or not ca['has_text']:
                continue
            grp = [idx_a]
            grp_series = {ca['series']}
            for idx_b, cb in enumerate(handle_cands):
                if idx_b == idx_a or idx_b in used or cb['series'] in grp_series or not cb['has_text']:
                    continue
                if abs(ca['ym'] - cb['ym']) <= 5.0 and abs(ca['cw'] - cb['cw']) <= 6:
                    grp.append(idx_b)
                    grp_series.add(cb['series'])
            if len(grp) >= 2:
                confirmed_groups.append([handle_cands[k] for k in grp])
                used.update(grp)

    for idx_a, ca in enumerate(handle_cands):
        if idx_a in used:
            continue
        if not ca['has_text'] or ca['collinear_same']:
            continue
        sm = masks[ca['series']] & valid_interior
        above = sm[max(0, ca['y0'] - 6):max(0, ca['y0'] - 1), ca['x0']:ca['x1'] + 1]
        below = sm[min(h, ca['y1'] + 2):min(h, ca['y1'] + 7), ca['x0']:ca['x1'] + 1]
        if int(above.sum()) >= 4 or int(below.sum()) >= 4:
            continue
        bx0 = max(1, ca['x0'] - 10)
        bx1 = min(w - 2, ca['text_x1'] + 12)
        by0 = max(1, ca['text_y0'] - 10)
        by1 = min(h - 2, ca['text_y1'] + 10)
        frame_border = (lum < bg_l - 15.0) & (chroma < 35.0)
        has_top = bool(any(frame_border[yy, ca['x0']:ca['text_x1'] + 1].mean() > 0.65 for yy in range(by0, ca['text_y0'])))
        has_bot = bool(any(frame_border[yy, ca['x0']:ca['text_x1'] + 1].mean() > 0.65 for yy in range(ca['text_y1'] + 1, by1 + 1)))
        near_corner = ((ca['x0'] < 0.35 * w or ca['text_x1'] > 0.60 * w) and
                       (ca['y0'] < 0.35 * h or ca['y1'] > 0.65 * h))
        if (has_top and has_bot) or near_corner:
            confirmed_groups.append([ca])
            used.add(idx_a)

    exclude_masks = [np.zeros((h, w), dtype=bool) for _ in range(n_s)]
    detected_boxes = []
    for grp in confirmed_groups:
        gx0 = max(1, min(c['x0'] for c in grp) - 4)
        gy0 = max(1, min(c['text_y0'] for c in grp) - 4)
        gx1 = min(w - 2, max(c['text_x1'] for c in grp) + 5)
        gy1 = min(h - 2, max(c['text_y1'] for c in grp) + 5)
        detected_boxes.append([gx0, gy0, gx1, gy1])

        for c in grp:
            hx0 = max(0, c['x0'] - 2)
            hy0 = max(0, c['y0'] - 3)
            hx1 = min(w - 1, c['x1'] + 2)
            hy1 = min(h - 1, c['y1'] + 3)
            for si in range(n_s):
                exclude_masks[si][hy0:hy1 + 1, hx0:hx1 + 1] = True

        for si in range(n_s):
            if not is_chrom[si]:
                ex_x0, ex_y0 = max(0, gx0 - 5), max(0, gy0 - 5)
                ex_x1, ex_y1 = min(w - 1, gx1 + 5), min(h - 1, gy1 + 5)
                exclude_masks[si][ex_y0:ex_y1 + 1, ex_x0:ex_x1 + 1] = True
            else:
                px0, py0 = max(0, gx0 - 2), max(0, gy0 - 2)
                px1, py1 = min(w - 1, gx1 + 2), min(h - 1, gy1 + 2)
                sm = masks[si]
                perim_hits = (
                    int(sm[py0, px0:px1 + 1].sum()) + int(sm[py1, px0:px1 + 1].sum()) +
                    int(sm[py0:py1 + 1, px0].sum()) + int(sm[py0:py1 + 1, px1].sum())
                )
                if perim_hits == 0:
                    exclude_masks[si][gy0:gy1 + 1, gx0:gx1 + 1] = True
    return exclude_masks, detected_boxes


def _extract_line_flexible(mask, alpha, l, t, s, xa, ya):
    """Multi-branch subpixel line tracker: handles steep cliffs, loops, crossing gaps, and JPEG noise."""
    import numpy as np
    h, w = mask.shape
    issues = []

    # Step 1: Light 2D connected-component speck filter (preserves dotted/dashed curves!)
    clean_mask = mask.copy()
    total_px = int(clean_mask.sum())
    if total_px >= 25:
        for ys, xs in _connected_components(clean_mask):
            if ys.size <= 2:
                clean_mask[ys, xs] = False

    # Step 2: Per-column subpixel alpha^2-weighted vertical runs
    col_runs = []
    for cx in range(w):
        nz = np.flatnonzero(clean_mask[:, cx])
        if nz.size == 0:
            col_runs.append([])
            continue
        groups = _runs_with_gap(nz, max_gap=1)
        c_list = []
        for g in groups:
            g_arr = np.array(g, dtype=float)
            wts = np.clip(alpha[g, cx], 0.05, 1.5) ** 2
            w_sum = float(wts.sum())
            yc = float(np.sum(g_arr * wts) / w_sum) if w_sum > 0 else float(np.median(g_arr))
            c_list.append({
                'cx': cx, 'yc': yc, 'y0': float(g[0]), 'y1': float(g[-1]),
                'span': int(g[-1] - g[0] + 1), 'weight': w_sum,
            })
        col_runs.append(c_list)

    # Step 3: Track continuous trajectories left-to-right (supports single curves, dashes, and multi-branch loops)
    max_gap_cols = 6
    jump_tol = max(14.0, min(36.0, 0.08 * h))
    active_branches = []
    finished_branches = []

    for cx in range(w):
        # Retire stale branches
        still_active = []
        for br in active_branches:
            if cx - br[-1]['cx'] > max_gap_cols:
                finished_branches.append(br)
            else:
                still_active.append(br)
        active_branches = still_active

        runs_cx = col_runs[cx]
        if not runs_cx:
            continue

        # Build candidate (cost, branch_idx, run_idx) pairs
        cand_edges = []
        for bi, br in enumerate(active_branches):
            last = br[-1]
            dx = cx - last['cx']
            if len(br) >= 3:
                dx_prev = br[-1]['cx'] - br[-3]['cx']
                slope = (br[-1]['yc'] - br[-3]['yc']) / float(dx_prev) if dx_prev > 0 else 0.0
                slope = max(-4.0, min(4.0, slope))
            elif len(br) >= 2:
                dx_prev = br[-1]['cx'] - br[-2]['cx']
                slope = (br[-1]['yc'] - br[-2]['yc']) / float(dx_prev) if dx_prev > 0 else 0.0
                slope = max(-4.0, min(4.0, slope))
            else:
                slope = 0.0
            y_pred = last['yc'] + slope * dx
            # Allow slightly larger tolerance over multi-column crossing gaps
            tol = jump_tol + 2.5 * (dx - 1)
            for ri, run in enumerate(runs_cx):
                # Distance from prediction to run's vertical interval [y0, y1] (handles steep cliffs!)
                if run['y0'] <= y_pred <= run['y1']:
                    dist_interval = 0.0
                else:
                    dist_interval = min(abs(y_pred - run['y0']), abs(y_pred - run['y1']))
                dist_last = min(abs(last['yc'] - run['y0']), abs(last['yc'] - run['y1']))
                d_eff = min(dist_interval, dist_last)
                if d_eff <= tol:
                    cost = d_eff + 0.15 * abs(run['yc'] - y_pred) + 0.5 * (dx - 1)
                    cand_edges.append((cost, bi, ri))

        cand_edges.sort(key=lambda item: item[0])
        matched_b = set()
        matched_r = set()
        for _, bi, ri in cand_edges:
            if bi in matched_b or ri in matched_r:
                continue
            matched_b.add(bi)
            matched_r.add(ri)
            active_branches[bi].append(runs_cx[ri])

        for ri, run in enumerate(runs_cx):
            if ri not in matched_r:
                active_branches.append([run])

    finished_branches.extend(active_branches)
    if not finished_branches:
        return [], [], issues, {'segments': 0, 'ambiguous_columns': [], 'unobserved_column_runs': [], 'method': 'subpixel-alpha-branch-tracker'}

    # Step 4: Discard tiny isolated outlier fragments while keeping genuine dashed segments & loops
    total_pts = sum(len(br) for br in finished_branches)
    if total_pts >= 25:
        max_br_len = max(len(br) for br in finished_branches)
        kept = []
        for br in finished_branches:
            if len(br) >= 4:
                kept.append(br)
            elif max_br_len < 12:
                # Dotted/short-dashed series: keep short runs
                kept.append(br)
            else:
                # Keep tiny fragment only if very close in x & y to another kept branch (continuation across crossing)
                bx0, bx1 = br[0]['cx'], br[-1]['cx']
                by_m = sum(p['yc'] for p in br) / len(br)
                near_other = False
                for other in finished_branches:
                    if other is br or len(other) < 4:
                        continue
                    if (0 < bx0 - other[-1]['cx'] <= 12 and abs(by_m - other[-1]['yc']) <= 12) or (
                            0 < other[0]['cx'] - bx1 <= 12 and abs(by_m - other[0]['yc']) <= 12):
                        near_other = True
                        break
                if near_other:
                    kept.append(br)
        branches = kept if kept else finished_branches
    else:
        branches = finished_branches

    branches.sort(key=lambda br: (br[0]['cx'], br[0]['yc']))

    # Step 5: Gentle edge-preserving smoothing + steep-cliff endpoint preservation
    step = s.get('sample_step_px', 1)
    rows = []
    geometries = []
    for sid, br in enumerate(branches):
        ys_raw = [p['yc'] for p in br]
        xs_raw = [p['cx'] for p in br]
        ys_sm = list(ys_raw)
        if len(br) >= 5:
            for k in range(1, len(br) - 1):
                if xs_raw[k] - xs_raw[k - 1] == 1 and xs_raw[k + 1] - xs_raw[k] == 1:
                    if br[k]['span'] <= 5 and abs(ys_raw[k - 1] - 2.0 * ys_raw[k] + ys_raw[k + 1]) <= 1.6:
                        ys_sm[k] = 0.2 * ys_raw[k - 1] + 0.6 * ys_raw[k] + 0.2 * ys_raw[k + 1]

        # Build point list for this branch
        pts_px = []
        selected = list(range(0, len(br), step))
        if selected[-1] != len(br) - 1:
            selected.append(len(br) - 1)
        for j in selected:
            p = br[j]
            px = float(p['cx'] + l)
            py = float(ys_sm[j] + t)
            err = max(0.5, min(2.0, (p['span'] - 1) / 2.0))
            # If this is a tall steep cliff column at the end of a branch, also capture its terminal tip
            if j == len(br) - 1 and p['span'] >= 8 and len(br) >= 2:
                prev_y = ys_sm[j - 1]
                tip_y = p['y1'] if p['yc'] >= prev_y else p['y0']
                if abs(tip_y - ys_sm[j]) >= 3.0:
                    pts_px.append((px, py, err))
                    pts_px.append((px + 0.25, float(tip_y + t), 0.75))
                    continue
            if j == 0 and p['span'] >= 8 and len(br) >= 2:
                next_y = ys_sm[1]
                tip_y = p['y0'] if next_y >= p['yc'] else p['y1']
                if abs(tip_y - ys_sm[0]) >= 3.0:
                    pts_px.append((px - 0.25, float(tip_y + t), 0.75))
                    pts_px.append((px, py, err))
                    continue
            pts_px.append((px, py, err))

        geom_px = []
        geom_data = []
        for px, py, err in pts_px:
            # Clamp slightly inside plot ROI for log safety
            py_clamped = max(float(t), min(float(t + h - 1), py))
            px_clamped = max(float(l), min(float(l + w - 1), px))
            row = point(s['name'], px_clamped, py_clamped, 0.5, err, xa, ya)
            row['segment'] = sid
            rows.append(row)
            geom_px.append((px_clamped, py_clamped))
            geom_data.append((row['x'], row['y']))
        geometries.append({'type': 'line', 'points': geom_px, 'data_points': geom_data})

    rows.sort(key=lambda row: (row['x'], row['pixel'][0]))
    if len(branches) > 1:
        issues.append('Multiple curve branches/segments tracked cleanly without fabricating wide gaps')
    extra_rep = {
        'segments': len(branches),
        'ambiguous_columns': [],
        'unobserved_column_runs': [],
        'method': 'subpixel alpha-weighted multi-branch centerline tracker',
    }
    return rows, geometries, issues, extra_rep


def _extract_sticks(mask, alpha, other_ink, l, t, s, xa, ya):
    """Extract vertical sticks (XRD/MS/stem peaks): 1 row per stick with subpixel x-centroid and top y."""
    import numpy as np
    h, w = mask.shape
    issues = []
    base = float(s['baseline_pixel']) - t
    min_h = max(3, int(s.get('min_height_px', 3)))
    base_tol = max(6, int(round(0.03 * h)), int(s.get('baseline_tolerance_px', 6)))

    col_valid = np.zeros(w, dtype=bool)
    col_top = np.full(w, np.nan, dtype=float)
    col_dir = np.zeros(w, dtype=int)
    col_weight = np.zeros(w, dtype=float)
    col_span = np.zeros(w, dtype=int)

    for cx in range(w):
        nz = np.flatnonzero(mask[:, cx])
        if nz.size < min_h:
            continue
        # Bridge small crossing gaps (gridlines or another curve crossing the stick)
        groups = _runs_with_gap(nz, max_gap=6)
        best_g = None
        best_dir = 0
        best_len = 0
        for g in groups:
            g0, g1 = g[0], g[-1]
            span = g1 - g0 + 1
            if span < min_h:
                continue
            # Check upward stick connected to baseline (directly or occluded near baseline by another series)
            up_near_base = abs(g1 - base) <= base_tol
            if not up_near_base and g1 < base and (base - g1) <= max(18, int(0.08 * h)):
                bridge = other_ink[g1 + 1:min(h, int(round(base)) + 1), cx]
                if bridge.size > 0 and float(bridge.mean()) >= 0.45:
                    up_near_base = True
            if up_near_base and g0 < base - min_h + 1:
                if span > best_len:
                    best_len = span
                    best_g = g
                    best_dir = -1
                continue
            # Check downward stick from baseline
            dn_near_base = abs(g0 - base) <= base_tol
            if dn_near_base and g1 > base + min_h - 1:
                if span > best_len:
                    best_len = span
                    best_g = g
                    best_dir = 1
        if best_g is None:
            continue
        # Subpixel tip refinement using alpha immediately past the tip pixel
        if best_dir == -1:
            tip_i = int(best_g[0])
            tip_f = float(tip_i)
            a_tip = float(max(0.15, alpha[tip_i, cx]))
            if tip_i > 0:
                a_above = float(alpha[tip_i - 1, cx])
                if 0.08 < a_above < a_tip * 1.1:
                    tip_f -= min(0.6, a_above / max(a_tip, 0.25))
        else:
            tip_i = int(best_g[-1])
            tip_f = float(tip_i)
            a_tip = float(max(0.15, alpha[tip_i, cx]))
            if tip_i + 1 < h:
                a_below = float(alpha[tip_i + 1, cx])
                if 0.08 < a_below < a_tip * 1.1:
                    tip_f += min(0.6, a_below / max(a_tip, 0.25))
        col_valid[cx] = True
        col_top[cx] = tip_f
        col_dir[cx] = best_dir
        col_span[cx] = best_len
        col_weight[cx] = float(np.clip(alpha[best_g, cx], 0.05, 1.5).sum())

    raw_comps = runs(np.flatnonzero(col_valid))
    # Split wide components that have multiple sharp stick peaks separated by a deep ink valley (JPEG bleed)
    comps = []
    for cols in raw_comps:
        if len(cols) >= 6:
            wts = [col_weight[cx] for cx in cols]
            peaks = []
            for k in range(len(cols)):
                left_ok = (k == 0) or (wts[k] >= wts[k - 1])
                right_ok = (k == len(cols) - 1) or (wts[k] >= wts[k + 1])
                if left_ok and right_ok and wts[k] > 0.35 * max(wts):
                    if not peaks or k - peaks[-1] >= 3:
                        peaks.append(k)
            if len(peaks) >= 2:
                splits = []
                for pi in range(len(peaks) - 1):
                    a_k, b_k = peaks[pi], peaks[pi + 1]
                    valley_k = min(range(a_k + 1, b_k), key=lambda k: wts[k])
                    if wts[valley_k] < 0.45 * min(wts[a_k], wts[b_k]):
                        splits.append(valley_k)
                if splits:
                    prev = 0
                    for sp in splits:
                        if sp > prev:
                            comps.append(cols[prev:sp])
                        prev = sp + 1
                    if prev < len(cols):
                        comps.append(cols[prev:])
                    continue
        comps.append(cols)

    rows = []
    geometries = []
    y_base_val = ya.value(base + t)
    for cols in comps:
        if not cols:
            continue
        wts = np.array([col_weight[cx] for cx in cols], dtype=float)
        if float(wts.sum()) < 0.6:
            continue
        max_w = float(wts.max())
        # Core columns (exclude thin anti-aliased fringe columns from top-height measurement)
        core_cols = [cx for cx, wt in zip(cols, wts) if wt >= 0.48 * max_w]
        if not core_cols:
            core_cols = cols
        d_sign = int(np.sign(sum(col_dir[cx] for cx in core_cols))) or -1
        # Check if stem has a circular/square marker head wider than its shaft
        px = float(np.sum(np.array(cols, dtype=float) * wts) / float(wts.sum())) + l
        if d_sign == -1:
            top_raw = min(float(col_top[cx]) for cx in core_cols)
            shaft_widths = []
            y_mid_lo = int(min(h - 1, round(top_raw + 7)))
            y_mid_hi = int(min(h, round(base - 2)))
            if y_mid_hi > y_mid_lo + 4 and len(cols) >= 5:
                for yy in range(y_mid_lo, y_mid_hi):
                    rw = int(mask[yy, cols[0]:cols[-1] + 1].sum())
                    if rw > 0:
                        shaft_widths.append(rw)
            head_top = int(max(0, math.floor(top_raw)))
            head_bot = int(min(h, head_top + 8))
            head_widths = [int(mask[yy, cols[0]:cols[-1] + 1].sum()) for yy in range(head_top, head_bot)]
            if shaft_widths and head_widths and (max(head_widths) >= np.median(shaft_widths) + 3):
                # Stem marker head detected: use vertical centroid of the wide marker rows
                wide_ys = [head_top + k for k, hw in enumerate(head_widths) if hw >= np.median(shaft_widths) + 2]
                py = float(np.mean(wide_ys)) + t
            else:
                py = top_raw + t
        else:
            py = max(float(col_top[cx]) for cx in core_cols) + t

        py = max(float(t), min(float(t + h - 1), py))
        px = max(float(l), min(float(l + w - 1), px))
        row = point(s['name'], px, py, max(0.5, len(cols) / 4.0), 0.75, xa, ya)
        row['stick_pixel'] = [px, py, base + t]
        rows.append(row)
        geometries.append({
            'type': 'stick',
            'px': px, 'py': py, 'py_base': base + t,
            'x': row['x'], 'y': row['y'], 'y_base': y_base_val,
        })

    rows.sort(key=lambda row: (row['x'], row['pixel'][0]))
    extra_rep = {
        'sticks_recovered': len(rows),
        'method': 'subpixel vertical stick top-edge and weight-centroid detector',
    }
    return rows, geometries, issues, extra_rep


def extract(image, m, xa, ya):
    import numpy as np
    rgb = np.asarray(image, dtype=float)
    l, t, r, b = m['plot']
    crop = rgb[t:b + 1, l:r + 1]
    ss = m['series']
    strict_mode = bool(m.get('strict_mode', m.get('schema') == SCHEMA))
    roi_info = m.get('plot_roi_info') or {}
    spine_pads = roi_info.get('spine_pads') or {'left': 1, 'bottom': 1, 'top': 1, 'right': 1}
    auto_roi = (roi_info.get('method', 'metadata') != 'metadata')

    valid_base = np.zeros(crop.shape[:2], dtype=bool)
    inset = m.get('inset_px', 1)
    if isinstance(inset, bool) or not isinstance(inset, int) or not 0 <= inset < min(r - l, b - t) / 2:
        raise ValueError('Invalid axis inset')
    if auto_roi and not m.get('_explicit_inset'):
        lp = max(inset, spine_pads.get('left', 1) + 1)
        rp = max(inset, spine_pads.get('right', 0) + (1 if spine_pads.get('right', 0) > 0 else 0))
        tp = max(inset, spine_pads.get('top', 0) + (1 if spine_pads.get('top', 0) > 0 else 0))
        bp = max(inset, spine_pads.get('bottom', 1) + 1)
    else:
        lp = rp = tp = bp = inset
    valid_base[tp:valid_base.shape[0] - bp if bp else None, lp:valid_base.shape[1] - rp if rp else None] = True
    valid_bar = np.zeros(crop.shape[:2], dtype=bool)
    bar_bp = max(1, spine_pads.get('bottom', 1)) if auto_roi else inset
    bar_tp = max(1, spine_pads.get('top', 0)) if auto_roi else inset
    valid_bar[bar_tp:valid_bar.shape[0] - bar_bp if bar_bp else None, lp:valid_bar.shape[1] - rp if rp else None] = True

    for e in m.get('exclusions', []):
        a, c, d, f = e['box']
        if max(a, l) <= min(d, r) and max(c, t) <= min(f, b):
            sl_y = slice(max(c, t) - t, min(f, b) - t + 1)
            sl_x = slice(max(a, l) - l, min(d, r) - l + 1)
            valid_base[sl_y, sl_x] = False
            valid_bar[sl_y, sl_x] = False

    if strict_mode:
        series_rgbs = [s['_rgb'] if '_rgb' in s else parse_color_rgb(s['color'])[1] for s in ss]
        distances = np.stack([np.linalg.norm(crop - np.array(c, dtype=float), axis=2) for c in series_rgbs])
        tolerances = np.array([s.get('tolerance_rgb', 65) for s in ss])[:, None, None]
        candidates = distances <= tolerances
        eligible_distances = np.where(candidates, distances, np.inf)
        nearest = eligible_distances.argmin(axis=0)
        best = eligible_distances.min(axis=0)
        margin = number(m.get('color_margin_rgb', 8))
        if margin < 0:
            raise ValueError('Negative color margin')
        shared = (candidates & (distances <= best[None, :, :] + margin)).sum(axis=0) > 1
        alphas = np.ones_like(distances)
        legend_excludes = [np.zeros(crop.shape[:2], dtype=bool) for _ in ss]
        m['auto_legend_boxes'] = []
    else:
        candidates, nearest, shared, alphas, bg_rgb = _match_series_pixels_flexible(crop, ss)
        raw_masks = [candidates[i] & (nearest == i) & ~shared for i in range(len(ss))]
        legend_excludes, det_boxes = _detect_inplot_legend_masks(crop, bg_rgb, ss, raw_masks, valid_base)
        m['auto_legend_boxes'] = [[b0 + l, b1 + t, b2 + l, b3 + t] for b0, b1, b2, b3 in det_boxes]

    records, reports, geometries = [], [], []
    all_assigned = [candidates[i] & (nearest == i) & ~shared for i in range(len(ss))]

    for i, s in enumerate(ss):
        stype = s['type']
        valid = valid_bar if (stype in ('bar', 'sticks') and auto_roi) else valid_base
        valid_eff = valid & ~legend_excludes[i]
        mask = all_assigned[i] & valid_eff
        ambiguous = candidates[i] & shared & valid_eff
        rows, geometry, issues = [], [], []
        report = {
            'name': s['name'], 'type': stype, 'color': s['color'],
            'candidate_pixels': int((candidates[i] & valid_eff).sum()),
            'assigned_pixels': int(mask.sum()),
            'ambiguous_color_pixels': int(ambiguous.sum()),
            'issues': issues,
        }
        if s.get('color_calibrated'):
            report['declared_color'] = s.get('declared_color')
            report['color_calibrated'] = True
        if ambiguous.any():
            issues.append('Some color evidence cannot be uniquely assigned')

        if stype == 'line':
            if not strict_mode:
                rows, geometry, l_issues, extra_rep = _extract_line_flexible(mask, alphas[i], l, t, s, xa, ya)
                issues.extend(l_issues)
                report.update(extra_rep)
            else:
                samples, gaps = [], []
                max_run_px = s.get('max_run_px', 12)
                for cx in range(mask.shape[1]):
                    groups = runs(np.flatnonzero(mask[:, cx]))
                    if len(groups) == 1 and len(groups[0]) <= max_run_px and not ambiguous[:, cx].any():
                        g = groups[0]
                        samples.append((cx + l, float(np.median(g)) + t, max(0.5, (len(g) - 1) / 2)))
                    else:
                        samples.append(None)
                        if groups:
                            gaps.append({
                                'pixel_x': cx + l,
                                'reason': 'multiple runs/thick stroke/color ambiguity',
                                'candidate_y_runs': [[g[0] + t, g[-1] + t] for g in groups],
                            })
                segments, seg = [], []
                max_jump_px = s.get('max_jump_px', 18)
                for sample in samples:
                    if sample is None:
                        if seg:
                            segments.append(seg)
                            seg = []
                    else:
                        if seg and abs(sample[1] - seg[-1][1]) > max_jump_px:
                            segments.append(seg)
                            seg = []
                            issues.append('Abrupt pixel jump: split, not joined')
                        seg.append(sample)
                if seg:
                    segments.append(seg)
                if len(segments) > 1:
                    issues.append('Visible trace has gaps; never interpolate missing columns')
                step = s.get('sample_step_px', 1)
                for sid, seg in enumerate(segments):
                    selected = list(range(0, len(seg), step))
                    if selected[-1] != len(seg) - 1:
                        selected.append(len(seg) - 1)
                    geom_px = []
                    geom_data = []
                    for j in selected:
                        px, py, err = seg[j]
                        row = point(s['name'], px, py, 0.5, err, xa, ya)
                        row['segment'] = sid
                        rows.append(row)
                        geom_px.append((px, py))
                        geom_data.append((row['x'], row['y']))
                    geometry.append({'type': 'line', 'points': geom_px, 'data_points': geom_data})
                rows.sort(key=lambda row: (row['x'], row['pixel'][0]))
                report.update({
                    'segments': len(segments),
                    'ambiguous_columns': gaps,
                    'unobserved_column_runs': [[g[0] + l, g[-1] + l] for g in runs([j for j, v in enumerate(samples) if v is None])],
                    'method': 'per-column contiguous-color centerline; not original sampling',
                })
                if gaps:
                    issues.append('Some columns have ambiguous pixel geometry')
        elif stype == 'sticks':
            other_ink = np.zeros(crop.shape[:2], dtype=bool)
            for j in range(len(ss)):
                if j != i:
                    other_ink |= all_assigned[j]
            rows, geometry, s_issues, extra_rep = _extract_sticks(mask, alphas[i], other_ink, l, t, s, xa, ya)
            issues.extend(s_issues)
            report.update(extra_rep)
        else:
            # Bar extraction
            base = float(s['baseline_pixel']) - t
            mh = s.get('min_height_px', 3)
            components = runs([cx for cx in range(mask.shape[1]) if mask[:, cx].sum() >= mh])
            report['bar_candidate_column_runs'] = [[c[0] + l, c[-1] + l] for c in components]
            tol = s.get('baseline_tolerance_px', 2 if strict_mode else 6)
            flat_tol = s.get('flatness_px', 2 if strict_mode else 5)
            for cols in components:
                if len(cols) < s.get('min_width_px', 3):
                    issues.append('Narrow component omitted, not assumed bar')
                    continue
                check_cols = cols[1:-1] if (not strict_mode and len(cols) >= 6) else cols
                tops, direction, reason = [], None, None
                for cx in check_cols:
                    nz = np.flatnonzero(mask[:, cx])
                    groups = runs(nz) if strict_mode else _runs_with_gap(nz, max_gap=3)
                    if len(groups) != 1 or (strict_mode and ambiguous[:, cx].any()):
                        if strict_mode:
                            reason = 'Disconnected/overlapped bar column'
                            break
                        continue
                    g = groups[0]
                    if abs(g[-1] - base) <= tol and g[0] < base - mh:
                        d, endpoint = -1, g[0]
                    elif abs(g[0] - base) <= tol and g[-1] > base + mh:
                        d, endpoint = 1, g[-1]
                    else:
                        if strict_mode:
                            reason = 'Component not connected to declared baseline'
                            break
                        continue
                    if direction is not None and direction != d:
                        reason = 'Mixed baseline sides'
                        break
                    direction = d
                    tops.append(endpoint)
                if not strict_mode and not reason:
                    if len(tops) < max(2, int(0.6 * len(check_cols))):
                        reason = 'Component not connected to declared baseline'
                if reason:
                    issues.append(reason)
                    continue
                if not tops:
                    continue
                if strict_mode:
                    spread = max(tops) - min(tops)
                else:
                    q10, q90 = float(np.percentile(tops, 10)), float(np.percentile(tops, 90))
                    spread = q90 - q10
                if spread > flat_tol:
                    issues.append('Nonflat bar top: touching bars or occlusion unresolved')
                    continue
                px = (cols[0] + cols[-1]) / 2.0 + l
                py = float(np.median(tops)) + t
                row = point(s['name'], px, py, 1.0, max(0.5, spread / 2.0), xa, ya)
                row['bar_pixel_box'] = [cols[0] + l, min(py, base + t), cols[-1] + l, max(py, base + t)]
                rows.append(row)
                geometry.append({
                    'type': 'bar',
                    'box': row['bar_pixel_box'],
                    'data_box': [xa.value(cols[0] + l), ya.value(base + t), xa.value(cols[-1] + l), ya.value(py)],
                })
            rows.sort(key=lambda row: (row['x'], row['pixel'][0]))
            report.update({
                'bars_recovered': len(rows),
                'method': 'contiguous filled bar columns with observed baseline connection',
                'count_boundary': 'Visible components only; hidden/zero-height/equal-height touching bars cannot be counted',
            })

        if not rows:
            issues.append('No uniquely recoverable data for this series')
        if m.get('unresolved_regions'):
            issues.append('Runtime reported unresolved regions')
        report['rows'] = len(rows)
        records.extend(rows)
        geometries.append(geometry)
        reports.append(report)
    return records, reports, geometries


def _select_font_family(texts):
    has_cjk = any(any('\u4e00' <= ch <= '\u9fff' for ch in str(txt)) for txt in texts if txt)
    if not has_cjk:
        return ['DejaVu Sans']
    try:
        from matplotlib import font_manager
        installed = {f.name for f in font_manager.fontManager.ttflist}
        cjk_prefs = ['Microsoft YaHei', 'SimHei', 'Noto Sans CJK SC', 'WenQuanYi Zen Hei',
                     'Source Han Sans SC', 'PingFang SC', 'Arial Unicode MS', 'SimSun']
        chosen = [f for f in cjk_prefs if f in installed]
        return chosen + ['DejaVu Sans']
    except Exception:
        return ['DejaVu Sans']


def render(m, xa, ya, geometries, out, write_preview=False):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from matplotlib.lines import Line2D
    from matplotlib.patches import Patch, Rectangle
    from matplotlib.ticker import NullFormatter

    all_texts = [m.get('title'), xa.name, ya.name] + [s['name'] for s in m['series']]
    all_texts += [str(v.get('label', v['value'])) for v in xa.ticks + ya.ticks]
    font_families = _select_font_family(all_texts)

    matplotlib.rcParams.update({
        'svg.fonttype': 'none', 'font.size': 9, 'text.usetex': False,
        'font.family': 'sans-serif', 'font.sans-serif': font_families,
        'axes.unicode_minus': False, 'axes.linewidth': 0.8,
    })
    l, t, r, b = m['plot']
    width = max(6.0, min(14.0, (r - l) / 85.0))
    fig, ax = plt.subplots(figsize=(width, max(4.2, width * (b - t) / (r - l))), layout='constrained')

    # Render in REAL data coordinates with proper scale and guaranteed upright y-axis orientation
    x_lo_val, x_hi_val = xa.value(l), xa.value(r)
    y_bot_val, y_top_val = ya.value(b), ya.value(t)
    if xa.kind == 'log':
        ax.set_xscale('log')
        ax.xaxis.set_minor_formatter(NullFormatter())
    if ya.kind == 'log':
        ax.set_yscale('log')
        ax.yaxis.set_minor_formatter(NullFormatter())
    ax.set_xlim(x_lo_val, x_hi_val)
    ax.set_ylim(y_bot_val, y_top_val)

    ax.set_xlabel(xa.name, parse_math=False)
    ax.set_ylabel(ya.name, parse_math=False)
    if m.get('title'):
        ax.set_title(m['title'], parse_math=False)

    spines_style = (m.get('plot_roi_info') or {}).get('spines')
    if spines_style == 'L':
        ax.spines['top'].set_visible(False)
        ax.spines['right'].set_visible(False)

    for axis, obj in ((ax.xaxis, xa), (ax.yaxis, ya)):
        if obj.explicit_empty_ticks:
            axis.set_ticks([])
        elif obj.ticks:
            axis.set_ticks([v['value'] for v in obj.ticks])
            axis.set_ticklabels([str(v.get('label', _clean_tick_label(v['value']))) for v in obj.ticks], parse_math=False)
        else:
            if obj.kind == 'log':
                v_a, v_b = math.log10(obj.value(obj.lo)), math.log10(obj.value(obj.hi))
                e0, e1 = int(math.ceil(min(v_a, v_b) - 1e-9)), int(math.floor(max(v_a, v_b) + 1e-9))
                vals = [10.0 ** e for e in range(e0, e1 + 1)] if e1 >= e0 else [obj.value(obj.lo), obj.value(obj.hi)]
            else:
                pxs = [obj.lo + k * (obj.hi - obj.lo) / 5.0 for k in range(6)]
                vals = [obj.value(p) for p in pxs]
            axis.set_ticks(vals)
            axis.set_ticklabels([_clean_tick_label(v) for v in vals], parse_math=False)

    handles = []
    for idx, (s, objects) in enumerate(zip(m['series'], geometries)):
        for j, obj in enumerate(objects):
            gid = f'data-series-{idx}-object-{j}'
            if obj['type'] == 'line':
                dpts = obj.get('data_points') or [(xa.value(px), ya.value(py)) for px, py in obj['points']]
                xs_d, ys_d = zip(*dpts)
                artist, = ax.plot(xs_d, ys_d, color=s['color'], linewidth=s.get('stroke_width_px', 1.6),
                                  marker='.' if len(xs_d) == 1 else None, markersize=2)
                artist.set_gid(gid)
            elif obj['type'] == 'stick':
                yb = obj['y_base']
                if ya.kind == 'log' and yb <= 0:
                    yb = min(y_bot_val, y_top_val)
                artist, = ax.plot([obj['x'], obj['x']], [yb, obj['y']], color=s['color'],
                                  linewidth=s.get('stroke_width_px', 1.6))
                artist.set_gid(gid)
            else:
                if 'data_box' in obj:
                    x0_d, y0_d, x1_d, y1_d = obj['data_box']
                else:
                    a, c, d, f = obj['box']
                    x0_d, x1_d = xa.value(a), xa.value(d + 1)
                    y0_d, y1_d = ya.value(f), ya.value(c)
                if ya.kind == 'log':
                    y0_d = max(min(y_bot_val, y_top_val), y0_d)
                    y1_d = max(min(y_bot_val, y_top_val), y1_d)
                rx, ry = min(x0_d, x1_d), min(y0_d, y1_d)
                rw, rh = max(abs(x1_d - x0_d), 1e-9), abs(y1_d - y0_d)
                artist = Rectangle((rx, ry), rw, rh, facecolor=s['color'], edgecolor='none', linewidth=0)
                artist.set_gid(gid)
                ax.add_patch(artist)
        if s['type'] == 'bar':
            handles.append(Patch(facecolor=s['color'], edgecolor='none', label=s['name']))
        else:
            handles.append(Line2D([], [], color=s['color'], linewidth=2, label=s['name']))

    if handles:
        legend = ax.legend(handles=handles, loc='upper left', bbox_to_anchor=(1.01, 1), frameon=False)
        for label in legend.get_texts():
            label.set_parse_math(False)

    fig.savefig(out / 'figure.svg', metadata={'Description': 'Pixel digitization estimates, not original measurements'})
    if write_preview:
        fig.savefig(out / 'preview.png', dpi=130)
    plt.close(fig)


def svg_checks(path):
    root = ET.parse(path).getroot()
    tags = [e.tag.rsplit('}', 1)[-1] for e in root.iter()]
    data = [e for e in root.iter() if e.attrib.get('id', '').startswith('data-series-')]
    return {
        'svg_parse': True,
        'svg_native_text': 'text' in tags,
        'svg_no_raster': 'image' not in tags and 'foreignObject' not in tags,
        'svg_data_objects': len(data),
    }


def _safe_cli_path(raw, label):
    supplied = Path(raw)
    if '..' in supplied.parts:
        raise ValueError(label + ' path must not contain parent traversal')
    absolute = Path(os.path.abspath(os.fspath(supplied)))
    if absolute.is_symlink():
        raise ValueError(label + ' path is a symlink')
    return absolute.resolve()


def _validate_cli_paths(image_arg, meta_arg, output_arg):
    image_path = _safe_cli_path(image_arg, 'image')
    meta_path = _safe_cli_path(meta_arg, 'metadata')
    output = _safe_cli_path(output_arg, 'output')
    if image_path == meta_path:
        raise ValueError('Image and metadata inputs must be distinct files')
    if not image_path.is_file() or not meta_path.is_file():
        raise ValueError('Image and metadata must be existing regular files')
    try:
        if os.path.samefile(image_path, meta_path):
            raise ValueError('Image and metadata inputs must be distinct files')
    except (OSError, NotImplementedError):
        pass
    if output in (image_path, meta_path):
        raise ValueError('Output path aliases an input file')
    for fname in ('data.csv', 'figure.svg', 'preview.png', 'result.json'):
        if (output / fname) in (image_path, meta_path):
            raise ValueError('Output deliverable collides with an input file')
    return image_path, meta_path, output


def _sanitize_meta_for_report(m):
    clean = {}
    for k, v in m.items():
        if k.startswith('_'):
            continue
        if k == 'series':
            clean[k] = [{sk: sv for sk, sv in s.items() if not sk.startswith('_')} for s in v]
        elif k in ('x_axis', 'y_axis') and isinstance(v, dict):
            clean[k] = {sk: sv for sk, sv in v.items() if not sk.startswith('_')}
        else:
            clean[k] = v
    return clean


def _read_optional_sibling_case(meta_path):
    """If a sibling case.json exists in meta_path.parent, read case_id/output_contract read-only."""
    cand = meta_path.parent / 'case.json'
    if cand == meta_path or not cand.is_file():
        return {}
    try:
        obj = json.loads(cand.read_text(encoding='utf-8-sig'))
        return obj if isinstance(obj, dict) else {}
    except Exception:
        return {}


def execute(image_path, meta_path, out, write_preview=False):
    start = time.monotonic()
    image_path, meta_path, out = _validate_cli_paths(image_path, meta_path, out)
    package = Path(__file__).resolve().parent
    if out == package or package in out.parents:
        raise ValueError('Runtime outputs must not enter submission package')
    out.mkdir(parents=True, exist_ok=True)
    result = {
        'schema': 'digitize-runtime/3',
        'tool_version': VERSION,
        'case_id': None,
        'status': 'partial',
        'parse_status': 'failed',
        'case_status': 'partial',
        'scientific_boundary': 'Pixel estimates only; not original measurement records. No hidden-data reconstruction.',
        'ignored_keys': [],
        'verification': [],
        'missing_information': [],
        'artifacts': {},
    }

    def save():
        result['elapsed_seconds'] = round(time.monotonic() - start, 4)
        (out / 'result.json').write_text(
            json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False) + '\n',
            encoding='utf-8',
        )

    save()
    try:
        raw = json.loads(meta_path.read_text(encoding='utf-8-sig'))
        if not isinstance(raw, dict):
            raise ValueError('Metadata must be a JSON object')
        local = raw.get('digitizer_input', raw)
        sibling_case = _read_optional_sibling_case(meta_path)
        case_id = raw.get('case_id', local.get('case_id') if isinstance(local, dict) else None)
        if not (isinstance(case_id, str) and case_id.strip()):
            case_id = sibling_case.get('case_id') or meta_path.stem
        result['case_id'] = str(case_id)
        if 'output_contract' in raw:
            result['output_contract'] = raw['output_contract']
        elif 'output_contract' in sibling_case:
            result['output_contract'] = sibling_case['output_contract']
        save()
        if not isinstance(local, dict):
            raise ValueError('digitizer_input must be a JSON object')
        if ('digitizer_input' in raw and 'case_id' in raw and
                local.get('case_id') is not None and raw['case_id'] != local.get('case_id')):
            raise ValueError('case_id conflict between runtime envelope and normalized input')

        with tempfile.TemporaryDirectory(prefix='digitize-mpl-') as mpl_tmp:
            prev_mpl = os.environ.get('MPLCONFIGDIR')
            os.environ['MPLCONFIGDIR'] = mpl_tmp
            try:
                from PIL import Image
                import numpy  # noqa: F401
                result['dependencies'] = {n: importlib.metadata.version(n) for n in ('Pillow', 'numpy', 'matplotlib')}
                result['sources'] = {
                    'image': {'path': str(image_path), 'sha256': sha(image_path)},
                    'meta': {'path': str(meta_path), 'sha256': sha(meta_path)},
                    'engine_sha256': sha(__file__),
                }
                with Image.open(image_path) as im:
                    if im.format not in ('PNG', 'JPEG'):
                        raise ValueError('Only PNG/JPG supported')
                    if 'A' in im.getbands() or 'transparency' in im.info:
                        image = Image.alpha_composite(Image.new('RGBA', im.size, 'white'), im.convert('RGBA')).convert('RGB')
                    else:
                        image = im.convert('RGB')
                m, xa, ya = validate_meta(raw, *image.size, image=image)
                if m['case_id'] == 'auto-case':
                    m['case_id'] = result['case_id']
                result.update({
                    'case_id': m['case_id'],
                    'parse_status': 'ok',
                    'meta_layout': m['meta_layout'],
                    'ignored_keys': m['ignored_keys'],
                    'plot_roi_info': m['plot_roi_info'],
                    'normalized_input': _sanitize_meta_for_report(m),
                    'calibration': {'x': xa.report, 'y': ya.report},
                    'precision': {
                        'model': 'Conservative pixel intervals, NOT statistical confidence intervals',
                        'confidence_interpretation': 'No statistical confidence level is assigned',
                        'uncertainty_fields': 'point_evidence[].x_interval and point_evidence[].y_interval',
                        'rule': 'stroke half-thickness + anchor uncertainty + max calibration residual',
                        'csv': 'rounded at one tenth of pixel uncertainty; no wide-gap fabrication',
                    },
                })
                save()
                records, reports, geometries = extract(image, m, xa, ya)
                result.update({
                    'auto_legend_boxes': m.get('auto_legend_boxes', []),
                    'series': reports,
                    'point_evidence': records,
                })
                with (out / 'data.csv').open('w', newline='', encoding='utf-8') as f:
                    writer = csv.writer(f)
                    writer.writerow(['series', 'x', 'y'])
                    writer.writerows((p['series'], p['csv_x'], p['csv_y']) for p in records)
                render(m, xa, ya, geometries, out, write_preview=write_preview)
            finally:
                if prev_mpl is None:
                    os.environ.pop('MPLCONFIGDIR', None)
                else:
                    os.environ['MPLCONFIGDIR'] = prev_mpl

        checks = svg_checks(out / 'figure.svg')
        checks.update({
            'csv_header': (out / 'data.csv').read_text(encoding='utf-8').splitlines()[0] == 'series,x,y',
            'finite_data': all(math.isfinite(p[k]) for p in records for k in ('x', 'y')),
            'all_series_have_data': all(s['rows'] > 0 for s in reports),
            'has_data': bool(records),
            'inputs_unchanged': all(sha(p) == result['sources'][k]['sha256']
                                    for p, k in ((image_path, 'image'), (meta_path, 'meta'))),
        })
        checks['svg_data_count'] = checks['svg_data_objects'] == sum(len(g) for g in geometries)
        result['verification'] = [
            {'check': k, 'status': 'pass' if v else 'fail', 'observed': v}
            for k, v in checks.items() if k != 'svg_data_objects'
        ]
        structural = all(v for k, v in checks.items() if k not in ('svg_data_objects', 'all_series_have_data', 'has_data'))
        if not structural or not records:
            result['status'] = 'failed'
            result['case_status'] = 'failed'
        elif not checks['all_series_have_data']:
            result['status'] = 'partial'
            result['case_status'] = 'partial'
        else:
            result['status'] = 'completed'
            result['case_status'] = 'completed'
        art_names = ['data.csv', 'figure.svg'] + (['preview.png'] if write_preview and (out / 'preview.png').is_file() else [])
        result['artifacts'] = {n: {'path': n, 'sha256': sha(out / n)} for n in art_names}
        save()
        return 0 if structural and records else 2
    except Exception as exc:
        result['status'] = 'partial'
        result['case_status'] = 'partial'
        result['missing_information'].append(f'{type(exc).__name__}: {exc}')
        result['verification'].append({'check': 'execution', 'status': 'fail', 'observed': type(exc).__name__})
        save()
        return 2


def main():
    args = sys.argv[1:]
    write_preview = False
    pos = []
    for a in args:
        if a == '--preview':
            write_preview = True
        else:
            pos.append(a)
    if len(pos) != 3:
        print('Usage: digitize.py <PNG/JPG> <meta.json> <output-directory> [--preview]', file=sys.stderr)
        return 2
    try:
        return execute(pos[0], pos[1], pos[2], write_preview=write_preview)
    except (OSError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
