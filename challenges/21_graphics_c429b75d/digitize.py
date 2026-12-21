#!/usr/bin/env python3
"""2D curve/bar chart pixel digitization and editable SVG redraw engine."""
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

VERSION = '2.0.0'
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
    'series', 'curves', 'datasets', 'traces', 'legend', 'items', 'lines', 'bars', 'data_series',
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
    # 10^k, 10^{k}, 10**k
    m = re.fullmatch(r'10\s*(?:\^|\*\*)\s*\{?\s*([+-]?\d+(?:\.\d+)?)\s*\}?', s)
    if m:
        exp = float(m.group(1))
        val = 10.0 ** exp
        return val if math.isfinite(val) else None
    # Unicode superscripts e.g. 10⁻², 10³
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
    # Hex string (#RGB, #RRGGBB, #RRGGBBAA, or bare 6-digit hex)
    if re.fullmatch(r'#[0-9a-f]{8}', low):
        rgb = (int(low[1:3], 16), int(low[3:5], 16), int(low[5:7], 16))
        return '#{:02x}{:02x}{:02x}'.format(*rgb), rgb, False
    if re.fullmatch(r'#[0-9a-f]{6}', low):
        rgb = (int(low[1:3], 16), int(low[3:5], 16), int(low[5:7], 16))
        return low, rgb, False
    if re.fullmatch(r'#[0-9a-f]{3}', low):
        rgb = (int(low[1] * 2, 16), int(low[2] * 2, 16), int(low[3] * 2, 16))
        return '#{:02x}{:02x}{:02x}'.format(*rgb), rgb, False
    # rgb(r, g, b) / rgba(r, g, b, a)
    m = re.fullmatch(r'rgba?\(\s*([0-9.]+)\s*,\s*([0-9.]+)\s*,\s*([0-9.]+)(?:\s*,\s*[0-9.]+)?\s*\)', low)
    if m:
        return parse_color_rgb([float(m.group(1)), float(m.group(2)), float(m.group(3))])
    # Try matplotlib colors (covers tab:*, C0..C9, CSS4, single letters, xkcd:*)
    try:
        from matplotlib import colors as mcolors
        r, g, b = mcolors.to_rgb(low)
        rgb = (int(round(r * 255)), int(round(g * 255)), int(round(b * 255)))
        return '#{:02x}{:02x}{:02x}'.format(*rgb), rgb, True
    except Exception:
        pass
    # Try PIL ImageColor
    try:
        rgb = ImageColor.getrgb(low)[:3]
        return '#{:02x}{:02x}{:02x}'.format(*rgb), tuple(int(c) for c in rgb), True
    except Exception:
        pass
    # Bare 6-hex string without leading '#'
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
    if s in _LINE_TYPES:
        return 'line'
    if s in _BAR_TYPES:
        return 'bar'
    if 'bar' in s or 'column' in s or '柱' in s or '棒' in s:
        return 'bar'
    if 'line' in s or 'curve' in s or '折线' in s or '曲线' in s:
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
    if axis_name == 'y':
        if 'log' in s or '对数' in s:
            return 'log'
        if any(k in s for k in ('height', 'ratio', 'fraction', 'relat', 'norm', '比例', '高度')):
            return 'height'
    return s


def _extract_1d_bands(mask, lum, bg_l, horizontal, min_len, edge_skip):
    """Find contiguous dark achromatic line bands along rows (horizontal=True) or cols."""
    import numpy as np
    h, w = mask.shape
    primary_n = h if horizontal else w
    secondary_n = w if horizontal else h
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
        if density < 0.82:
            continue
        prof = lum[idx, a:b + 1] if horizontal else lum[a:b + 1, idx]
        darkness = float(bg_l - np.mean(prof))
        if darkness < 40.0:
            continue
        raw_lines.append((idx, a, b, span, darkness))
    if not raw_lines:
        return []
    # Cluster adjacent indices with overlapping spans into bands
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
        # Use darkest row/col for exact endpoints (avoids anti-alias fringe erosion)
        darkest = max(core, key=lambda it: (it[4], it[3]))
        a = min(it[1] for it in core if it[4] >= max_d * 0.85)
        b = max(it[2] for it in core if it[4] >= max_d * 0.85)
        # Keep tight to the darkest line if fringe expanded artificially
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
    """Auto-detect [left, top, right, bottom] plot frame for both 4-spine boxed and 2-spine L-shaped axes."""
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
            dark = (lum < min(200.0, bg_l - 30.0)) & (chroma < 70.0)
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
                    # Bottom-left L corner must meet closely
                    if abs(lb['center'] - bb['a']) > ctol or abs(bb['center'] - lb['b']) > ctol:
                        continue
                    l_est = lb['center']
                    b_est = bb['center']
                    r_est = float(bb['b'])
                    t_est = float(lb['a'])
                    if r_est - l_est < min_h_len or b_est - t_est < min_v_len:
                        continue
                    # Check optional top and right spines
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
                    # Strongly favor true dark spines over light gray gridlines and larger main plot boxes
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
                return [l, t, r, b], {
                    'method': 'spine_detection',
                    'spines': 'box' if (tb is not None and rb is not None) else 'L',
                    'spine_pads': pads,
                    'score': round(best_score, 4),
                }
            # Fallback within pass: leftmost strong vertical + bottommost strong horizontal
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
                    }

    # Final fallback: light-gray filled plot panel (e.g. ggplot2 theme_gray)
    panel = (lum >= 195.0) & (lum <= 246.0) & (chroma < 15.0)
    row_frac = panel.mean(axis=1)
    col_frac = panel.mean(axis=0)
    ys = np.flatnonzero(row_frac > 0.35)
    xs = np.flatnonzero(col_frac > 0.35)
    if ys.size >= min_v_len and xs.size >= min_h_len:
        yg = max(runs(ys), key=len)
        xg = max(runs(xs), key=len)
        if len(yg) >= min_v_len and len(xg) >= min_h_len:
            return [int(xg[0]), int(yg[0]), int(xg[-1]), int(yg[-1])], {
                'method': 'gray_panel_fallback',
                'spines': 'panel',
                'spine_pads': {'left': 1, 'bottom': 1, 'top': 1, 'right': 1},
            }

    raise ValueError('Could not auto-detect plot bounding box from image; supply plot ROI in meta.json')


def _detect_axis_tick_pixels(rgb, plot, axis_name, tick_values, axis_kind, spine_pads):
    """Detect outward tick marks on bottom (x) or left (y) spine when explicit range is absent."""
    import numpy as np
    if len(tick_values) < 2 or axis_kind == 'height':
        return None
    h, w = rgb.shape[:2]
    l, t, r, b = plot
    lum = 0.299 * rgb[..., 0] + 0.587 * rgb[..., 1] + 0.114 * rgb[..., 2]
    chroma = rgb.max(axis=2) - rgb.min(axis=2)
    bg_l = float(np.percentile(lum, 90))
    dark = (lum < min(185.0, bg_l - 45.0)) & (chroma < 50.0)

    if axis_name == 'x':
        pad = spine_pads.get('bottom', 1)
        y0 = b + pad + 1
        y1 = min(h, y0 + 5)
        if y1 - y0 < 2:
            return None
        strip = dark[y0:y1, l:r + 1]
        # A tick mark is dark across the first 2+ rows right below the spine
        hits = np.flatnonzero(strip[:min(3, strip.shape[0]), :].sum(axis=0) >= 2)
        groups = [g for g in runs(hits) if 1 <= len(g) <= 5]
        centers = [l + 0.5 * (g[0] + g[-1]) for g in groups]
        lo, hi = float(l), float(r)
        vals_sorted = sorted(tick_values)
        fwd = [math.log10(v) if axis_kind == 'log' else float(v) for v in vals_sorted]
    else:
        pad = spine_pads.get('left', 1)
        x1 = l - pad
        x0 = max(0, x1 - 5)
        if x1 - x0 < 2:
            return None
        strip = dark[t:b + 1, x0:x1]
        hits = np.flatnonzero(strip[:, max(0, strip.shape[1] - 3):].sum(axis=1) >= 2)
        groups = [g for g in runs(hits) if 1 <= len(g) <= 5]
        centers = [t + 0.5 * (g[0] + g[-1]) for g in groups]
        lo, hi = float(t), float(b)
        # Pixel y increases downward while value decreases downward
        vals_sorted = sorted(tick_values, reverse=True)
        fwd = [math.log10(v) if axis_kind == 'log' else float(v) for v in vals_sorted]

    if len(centers) != len(vals_sorted):
        return None
    # Verify tight collinearity and reasonable inset from spine endpoints (<= 15% margin)
    span = hi - lo
    if centers[0] - lo < -2.0 or centers[0] - lo > 0.15 * span:
        return None
    if hi - centers[-1] < -2.0 or hi - centers[-1] > 0.15 * span:
        return None
    pm = sum(centers) / len(centers)
    vm = sum(fwd) / len(fwd)
    denom = sum((p - pm) ** 2 for p in centers)
    if denom <= 0:
        return None
    a = sum((p - pm) * (v - vm) for p, v in zip(centers, fwd)) / denom
    if a == 0:
        return None
    b_int = vm - a * pm
    max_res = max(abs((a * p + b_int - v) / a) for p, v in zip(centers, fwd))
    if max_res > 1.5:
        return None
    return [{'pixel': float(p), 'value': float(v)} for p, v in zip(centers, vals_sorted)]


def _calibrate_series_colors(rgb, plot, spine_pads, series_list):
    """For flexible-mode series with generic color names or <10 exact matches, snap to dominant interior curve RGB."""
    import numpy as np
    l, t, r, b = plot
    lp = max(2, spine_pads.get('left', 1) + 1)
    rp = max(2, spine_pads.get('right', 1) + 1)
    tp = max(2, spine_pads.get('top', 1) + 1)
    bp = max(2, spine_pads.get('bottom', 1) + 1)
    if (r - rp) <= (l + lp) or (b - bp) <= (t + tp):
        return
    interior = rgb[t + tp:b - bp + 1, l + lp:r - rp + 1]
    flat = interior.reshape(-1, 3)

    # Check which series need calibration
    need_idx = []
    for idx, s in enumerate(series_list):
        if s.get('_explicit_tolerance'):
            continue
        target = np.array(s['_rgb'], dtype=float)
        tol = float(s.get('tolerance_rgb', 65))
        dists = np.linalg.norm(flat - target, axis=1)
        count = int((dists <= tol).sum())
        if count < 10:
            need_idx.append(idx)
    if not need_idx:
        return

    # Extract dominant non-background pixel clusters from interior
    lum = 0.299 * flat[:, 0] + 0.587 * flat[:, 1] + 0.114 * flat[:, 2]
    chroma = flat.max(axis=1) - flat.min(axis=1)
    # Keep chromatic pixels OR dark achromatic pixels (exclude white background & light gray gridlines)
    ink_mask = (chroma >= 28.0) | ((lum < 150.0) & (flat.min(axis=1) < 160.0))
    ink = flat[ink_mask]
    if ink.shape[0] < 10:
        return

    # Quantize to 16-level bins and merge nearby bins into distinct ink color clusters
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

    # Exclude clusters already strongly owned by already-matched series
    taken_clusters = set()
    for idx, s in enumerate(series_list):
        if idx in need_idx:
            continue
        target = np.array(s['_rgb'], dtype=float)
        for ci, cl in enumerate(clusters):
            if float(np.linalg.norm(cl['rgb'] - target)) <= 45.0:
                taken_clusters.add(ci)

    # Greedy 1-to-1 best match in HSV + RGB space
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
        series_list[idx]['color'] = hex_c
        series_list[idx]['_rgb'] = rgb_t
        series_list[idx]['color_calibrated'] = True
        assigned_s.add(idx)
        taken_clusters.add(ci)


class Axis:
    def __init__(self, spec, lo, hi, name):
        self.kind, self.name = spec['type'], spec['label']
        if name == 'x' and self.kind != 'linear':
            raise ValueError('Only linear x supported')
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
        pairs = sorted((number(t['pixel']), self.forward(number(t['value']))) for t in calibration)
        if len(pairs) < 2 or len({p for p, _ in pairs}) != len(pairs):
            raise ValueError('Need two distinct tick pixel anchors')
        if any(not (lo - 1e-6) <= p <= (hi + 1e-6) for p, _ in pairs):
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
        }
        validated_ticks = []
        for t in self.ticks:
            p, v = number(t['pixel']), number(t['value'])
            if not (lo - 1e-6) <= p <= (hi + 1e-6) or abs(self.pixel(v) - p) > limit:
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


def _build_flexible_axis(local, axis_name, lo, hi, rgb, plot, spine_pads):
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
        for k in (f'{axis_name}_label', f'{axis_name}label', f'{axis_name}_name', f'{axis_name}_title'):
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

    # Check if explicit pixel-anchored ticks already supplied
    raw_ticks = ax.get('ticks', ax.get('tick_values', ax.get('values')))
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

    # If raw_ticks already has explicit pixel anchors [{'pixel': ..., 'value': ...}, ...]
    if isinstance(raw_ticks, list) and raw_ticks and all(isinstance(t, dict) and 'pixel' in t and 'value' in t for t in raw_ticks):
        spec = dict(ax)
        spec['type'] = kind
        spec['label'] = label
        spec['ticks'] = raw_ticks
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
            # Categorical x ticks (e.g. bar chart categories)
            is_categorical = True
            tick_vals = [float(i) for i in range(len(raw_ticks))]
            tick_labels = [str(item) for item in raw_ticks]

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
        else:
            for k in range(6):
                frac = k / 5.0
                v = h_low + frac * (h_high - h_low)
                px = hi - frac * (hi - lo)
                display_ticks.append({'pixel': float(px), 'value': float(v), 'label': _clean_tick_label(v)})
        spec = {
            'type': 'height', 'label': label, 'height_range': [float(h_low), float(h_high)],
            'ticks': display_ticks,
            'max_residual_px': ax.get('max_residual_px', 2),
            'anchor_uncertainty_px': ax.get('anchor_uncertainty_px', 1),
        }
        return spec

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
        if not display_ticks:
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
            'max_residual_px': ax.get('max_residual_px', 2),
            'anchor_uncertainty_px': ax.get('anchor_uncertainty_px', 1),
        }

    # Case 2: Only tick values provided (no explicit range) -> try tick-mark detection on spine, else map endpoints
    if len(tick_vals) >= 2:
        if kind == 'log' and any(v <= 0 for v in tick_vals):
            raise ValueError('Log ticks must be positive')
        detected = None
        if rgb is not None and plot is not None:
            detected = _detect_axis_tick_pixels(rgb, plot, axis_name, tick_vals, kind, spine_pads)
        if detected is not None:
            # Attach labels matching sorted tick order
            lbl_map = {float(v): lbl for v, lbl in zip(tick_vals, tick_labels)}
            for item in detected:
                item['label'] = lbl_map.get(item['value'], _clean_tick_label(item['value']))
            return {
                'type': kind, 'label': label, 'calibration_anchors': detected, 'ticks': detected,
                'max_residual_px': ax.get('max_residual_px', 2),
                'anchor_uncertainty_px': ax.get('anchor_uncertainty_px', 1),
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
            'max_residual_px': ax.get('max_residual_px', 2),
            'anchor_uncertainty_px': ax.get('anchor_uncertainty_px', 1),
        }

    raise ValueError(f'Missing {axis_name}_axis calibration (need ticks or range/min+max)')


def _normalize_series_list(local, global_type, strict_mode, ya, plot):
    raw_series = None
    for k in ('series', 'curves', 'datasets', 'traces', 'legend', 'items', 'lines', 'bars', 'data_series'):
        if k in local and local[k]:
            raw_series = local[k]
            break
    if isinstance(raw_series, dict):
        # Support mapping {"Series A": "#1f77b4", ...} or {"Series A": {"color": ...}}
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
        for k in ('type', 'chart_type', 'plot_type', 'kind'):
            if item.get(k) is not None:
                raw_type = item[k]
                break
        if strict_mode:
            if raw_type not in ('line', 'bar'):
                raise ValueError('Need line/bar and RGB color')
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
        max_run = item.get('max_run_px', 12 if strict_mode else max(28, int(0.08 * (b - t))))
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
            '_is_named_color': is_named,
            '_explicit_tolerance': tol_explicit,
            'tolerance_rgb': tol,
            'max_run_px': max_run,
            'max_jump_px': item.get('max_jump_px', 18 if strict_mode else max(28, int(0.08 * (b - t)))),
            'sample_step_px': step,
            'stroke_width_px': item.get('stroke_width_px', 1.5),
            'min_height_px': item.get('min_height_px', 3),
            'min_width_px': item.get('min_width_px', 3),
            'baseline_tolerance_px': item.get('baseline_tolerance_px', 2 if strict_mode else 5),
            'flatness_px': item.get('flatness_px', 2 if strict_mode else 5),
        }
        if stype == 'bar':
            if 'baseline_pixel' in item:
                bp = number(item['baseline_pixel'])
                if not t <= bp <= b:
                    raise ValueError('Bar baseline needs in-ROI pixel position and provenance')
                if strict_mode and not (isinstance(item.get('baseline'), dict) and item['baseline'].get('source')):
                    raise ValueError('Bar baseline needs in-ROI pixel position and provenance')
                s_out['baseline_pixel'] = bp
            else:
                if strict_mode:
                    raise ValueError('Bar baseline needs in-ROI pixel position and provenance')
                # Compute baseline from baseline_value, y=0 if in range, or bottom spine b
                bv = item.get('baseline_value')
                if bv is None and isinstance(item.get('baseline'), (int, float)) and not isinstance(item.get('baseline'), bool):
                    bv = item['baseline']
                if bv is not None:
                    bp = ya.pixel(number(bv))
                    s_out['baseline_pixel'] = float(max(t, min(b, bp)))
                else:
                    y_bot, y_top = ya.value(b), ya.value(t)
                    if ya.kind == 'linear' and min(y_bot, y_top) <= 0.0 <= max(y_bot, y_top):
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

    # Case ID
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

    # Plot ROI: explicit or auto-detected from image
    rgb = np.asarray(image, dtype=float) if image is not None else None
    plot, plot_key = _parse_plot_roi(m_in)
    roi_info = {'method': 'metadata', 'source_key': plot_key, 'spines': 'box',
                'spine_pads': {'left': 1, 'bottom': 1, 'top': 1, 'right': 1}}
    if plot is None:
        if strict_mode:
            raise ValueError('plot needs four integer image coordinates')
        if rgb is None:
            raise ValueError('plot ROI missing and no image provided for auto-detection')
        plot, roi_info = detect_plot_box(rgb)
    l, t, r, b = plot
    if not (0 <= l < r < width and 0 <= t < b < height):
        raise ValueError('Invalid inclusive plot ROI')

    # Axes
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
        x_spec = _build_flexible_axis(m_in, 'x', l, r, rgb, plot, roi_info['spine_pads'])
        y_spec = _build_flexible_axis(m_in, 'y', t, b, rgb, plot, roi_info['spine_pads'])

    xa = Axis(x_spec, l, r, 'x')
    ya = Axis(y_spec, t, b, 'y')

    # Global chart type and series
    raw_global_type = None
    for k in ('chart_type', 'plot_type', 'type', 'kind', 'chart_kind', 'figure_type'):
        if m_in.get(k) is not None:
            raw_global_type = m_in[k]
            break
    global_type = _normalize_chart_type(raw_global_type, default='line')
    series_list = _normalize_series_list(m_in, global_type, strict_mode, ya, plot)

    # In flexible mode, calibrate named/shifted series colors from plot interior if needed
    if not strict_mode and rgb is not None:
        _calibrate_series_colors(rgb, plot, roi_info['spine_pads'], series_list)

    # Exclusions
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

    # Title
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

    series_rgbs = []
    for s in ss:
        if '_rgb' in s:
            series_rgbs.append(s['_rgb'])
        else:
            _, rgb_t, _ = parse_color_rgb(s['color'])
            series_rgbs.append(rgb_t)
    distances = np.stack([np.linalg.norm(crop - np.array(c, dtype=float), axis=2) for c in series_rgbs])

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
    # For bar charts on auto-detected ROIs, allow pixels closer to bottom spine so bars connect cleanly to baseline
    valid_bar = np.zeros(crop.shape[:2], dtype=bool)
    bar_bp = max(1, spine_pads.get('bottom', 1)) if auto_roi else inset
    valid_bar[tp:valid_bar.shape[0] - bar_bp if bar_bp else None, lp:valid_bar.shape[1] - rp if rp else None] = True

    for e in m.get('exclusions', []):
        a, c, d, f = e['box']
        if max(a, l) <= min(d, r) and max(c, t) <= min(f, b):
            sl_y = slice(max(c, t) - t, min(f, b) - t + 1)
            sl_x = slice(max(a, l) - l, min(d, r) - l + 1)
            valid_base[sl_y, sl_x] = False
            valid_bar[sl_y, sl_x] = False

    tolerances = np.array([s.get('tolerance_rgb', 65) for s in ss])[:, None, None]
    candidates = distances <= tolerances
    eligible_distances = np.where(candidates, distances, np.inf)
    nearest = eligible_distances.argmin(axis=0)
    best = eligible_distances.min(axis=0)
    margin = number(m.get('color_margin_rgb', 8))
    if margin < 0:
        raise ValueError('Negative color margin')
    shared = (candidates & (distances <= best[None, :, :] + margin)).sum(axis=0) > 1

    records, reports, geometries = [], [], []
    for i, s in enumerate(ss):
        valid = valid_bar if (s['type'] == 'bar' and auto_roi) else valid_base
        mask = candidates[i] & (nearest == i) & valid & ~shared
        ambiguous = candidates[i] & shared & valid
        rows, geometry, issues = [], [], []
        report = {
            'name': s['name'], 'type': s['type'], 'color': s['color'],
            'candidate_pixels': int((candidates[i] & valid).sum()),
            'assigned_pixels': int(mask.sum()),
            'ambiguous_color_pixels': int(ambiguous.sum()),
            'issues': issues,
        }
        if s.get('color_calibrated'):
            report['declared_color'] = s.get('declared_color')
            report['color_calibrated'] = True
        if ambiguous.any():
            issues.append('Some color evidence cannot be uniquely assigned')

        if s['type'] == 'line':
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
                geom = []
                for j in selected:
                    px, py, err = seg[j]
                    row = point(s['name'], px, py, 0.5, err, xa, ya)
                    row['segment'] = sid
                    rows.append(row)
                    geom.append((px, py))
                geometry.append({'type': 'line', 'points': geom})
            rows.sort(key=lambda row: (row['x'], row['pixel'][0]))
            report.update({
                'segments': len(segments),
                'ambiguous_columns': gaps,
                'unobserved_column_runs': [[g[0] + l, g[-1] + l] for g in runs([j for j, v in enumerate(samples) if v is None])],
                'method': 'per-column contiguous-color centerline; not original sampling',
            })
            if gaps:
                issues.append('Some columns have ambiguous pixel geometry')
        else:
            base = float(s['baseline_pixel']) - t
            mh = s.get('min_height_px', 3)
            components = runs([cx for cx in range(mask.shape[1]) if mask[:, cx].sum() >= mh])
            report['bar_candidate_column_runs'] = [[c[0] + l, c[-1] + l] for c in components]
            tol = s.get('baseline_tolerance_px', 2 if strict_mode else 5)
            flat_tol = s.get('flatness_px', 2 if strict_mode else 5)
            for cols in components:
                if len(cols) < s.get('min_width_px', 3):
                    issues.append('Narrow component omitted, not assumed bar')
                    continue
                # In flexible mode, trim 1px anti-aliased edges on wide bars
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
                geometry.append({'type': 'bar', 'box': row['bar_pixel_box']})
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


def render(m, xa, ya, geometries, out):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from matplotlib.lines import Line2D
    from matplotlib.patches import Patch, Rectangle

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
    ax.set_xlim(l, r)
    ax.set_ylim(b, t)
    ax.set_xlabel(xa.name, parse_math=False)
    ax.set_ylabel(ya.name, parse_math=False)
    if m.get('title'):
        ax.set_title(m['title'], parse_math=False)

    spines_style = (m.get('plot_roi_info') or {}).get('spines')
    if spines_style == 'L':
        ax.spines['top'].set_visible(False)
        ax.spines['right'].set_visible(False)

    for axis, obj in ((ax.xaxis, xa), (ax.yaxis, ya)):
        if obj.ticks:
            axis.set_ticks([v['pixel'] for v in obj.ticks])
            axis.set_ticklabels([str(v.get('label', _clean_tick_label(v['value']))) for v in obj.ticks], parse_math=False)
        else:
            # Generate clean default display ticks across [lo, hi]
            if obj.kind == 'log':
                v_a, v_b = math.log10(obj.value(obj.lo)), math.log10(obj.value(obj.hi))
                e0, e1 = int(math.ceil(min(v_a, v_b) - 1e-9)), int(math.floor(max(v_a, v_b) + 1e-9))
                vals = [10.0 ** e for e in range(e0, e1 + 1)] if e1 >= e0 else [obj.value(obj.lo), obj.value(obj.hi)]
                pxs = [obj.pixel(v) for v in vals]
            else:
                pxs = [obj.lo + k * (obj.hi - obj.lo) / 5.0 for k in range(6)]
                vals = [obj.value(p) for p in pxs]
            axis.set_ticks(pxs)
            axis.set_ticklabels([_clean_tick_label(v) for v in vals], parse_math=False)

    handles = []
    for idx, (s, objects) in enumerate(zip(m['series'], geometries)):
        for j, obj in enumerate(objects):
            gid = f'data-series-{idx}-object-{j}'
            if obj['type'] == 'line':
                xs, ys = zip(*obj['points'])
                artist, = ax.plot(xs, ys, color=s['color'], linewidth=s.get('stroke_width_px', 1.5),
                                  marker='.' if len(xs) == 1 else None, markersize=2)
                artist.set_gid(gid)
            else:
                a, c, d, f = obj['box']
                artist = Rectangle((a, c), d - a + 1, f - c, facecolor=s['color'], edgecolor='none', linewidth=0)
                artist.set_gid(gid)
                ax.add_patch(artist)
        if s['type'] == 'bar':
            handles.append(Patch(facecolor=s['color'], edgecolor='none', label=s['name']))
        else:
            handles.append(Line2D([], [], color=s['color'], linewidth=2, label=s['name']))
    legend = ax.legend(handles=handles, loc='upper left', bbox_to_anchor=(1.01, 1), frameon=False)
    for label in legend.get_texts():
        label.set_parse_math(False)
    fig.savefig(out / 'figure.svg', metadata={'Description': 'Pixel digitization estimates, not original measurements'})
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
    # Ensure none of our deliverables can overwrite either input file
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


def execute(image_path, meta_path, out):
    start = time.monotonic()
    image_path, meta_path, out = _validate_cli_paths(image_path, meta_path, out)
    package = Path(__file__).resolve().parent
    if out == package or package in out.parents:
        raise ValueError('Runtime outputs must not enter submission package')
    out.mkdir(parents=True, exist_ok=True)
    result = {
        'schema': 'digitize-runtime/2',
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
                        'csv': 'rounded at one tenth of pixel uncertainty; no interpolation',
                    },
                })
                save()
                records, reports, geometries = extract(image, m, xa, ya)
                result.update({'series': reports, 'point_evidence': records})
                with (out / 'data.csv').open('w', newline='', encoding='utf-8') as f:
                    writer = csv.writer(f)
                    writer.writerow(['series', 'x', 'y'])
                    writer.writerows((p['series'], p['csv_x'], p['csv_y']) for p in records)
                render(m, xa, ya, geometries, out)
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
        result['artifacts'] = {n: {'path': n, 'sha256': sha(out / n)} for n in ('data.csv', 'figure.svg', 'preview.png')}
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
    if len(sys.argv) != 4:
        print('Usage: digitize.py <PNG/JPG> <meta.json> <output-directory>', file=sys.stderr)
        return 2
    try:
        return execute(*sys.argv[1:])
    except (OSError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
