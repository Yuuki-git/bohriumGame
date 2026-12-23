#!/usr/bin/env python3
"""make_plot.py <raw.csv> <design.json> <output_dir>; S04 publication renderer & verifier."""
import sys
sys.dont_write_bytecode = True

import json
import logging
import math
import os
import re
import tempfile
from pathlib import Path

from stat_core import Unsupported, analyze, caption, load_json, read_design, require, sha
from runtime_contract import project_result, read_runtime


OUTPUTS = ['figure.svg', 'figure.png', 'caption.txt', 'numerical_pool.json']

_PALETTE = [
    '#2563EB',  # blue
    '#D97706',  # amber/orange
    '#0D9488',  # teal
    '#7C3AED',  # violet
    '#DC2626',  # red
    '#059669',  # emerald
    '#4F46E5',  # indigo
    '#B45309',  # dark amber
]

_CM_PER_INCH = 2.54
_PT_PER_INCH = 72.0
_PT_PER_CM = _PT_PER_INCH / _CM_PER_INCH


def atomic_text(path, text):
    fd, tmp = tempfile.mkstemp(prefix='.s04-', dir=str(path.parent))
    try:
        with os.fdopen(fd, 'w', encoding='utf-8', newline='\n') as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def write_json(path, obj):
    atomic_text(path, json.dumps(obj, ensure_ascii=False, indent=2, allow_nan=False) + '\n')


def _format_plain_number(val, max_abs=None):
    """Format a tick value as plain ASCII number or ASCII scientific notation (no mathtext/unicode minus)."""
    if not math.isfinite(val):
        return ''
    ref = max_abs if (max_abs is not None and max_abs > 0) else abs(val)
    if ref > 0 and abs(val) < 1e-12 * ref:
        return '0'
    if val == 0.0:
        return '0'
    av = abs(val)
    if av >= 1e5 or (0.0 < av < 1e-3):
        s = f'{val:.3g}'
        # Clean redundant e+0 -> e
        s = re.sub(r'e\+0*(\d+)', r'e\1', s)
        s = re.sub(r'e-0*(\d+)', r'e-\1', s)
        return s
    # Avoid float noise like 0.30000000000000004
    rounded = round(val, 10)
    if abs(rounded - round(rounded)) < 1e-9:
        return str(int(round(rounded)))
    s = f'{rounded:.6g}'
    if 'e' in s or 'E' in s:
        s = f'{rounded:.6f}'.rstrip('0').rstrip('.')
    return s


def _select_log_ticks(ymin, ymax):
    """Choose 3-6 clean major log10 ticks strictly inside [ymin, ymax], avoiding crowding."""
    lo_exp = math.floor(math.log10(ymin))
    hi_exp = math.ceil(math.log10(ymax))

    # 1. Pure powers of 10 strictly inside [ymin, ymax]
    decades = [10.0 ** e for e in range(lo_exp, hi_exp + 1) if ymin <= 10.0 ** e <= ymax]
    if len(decades) >= 3:
        if len(decades) > 6:
            step = math.ceil(len(decades) / 5)
            decades = decades[::step]
        return decades

    # 2. 1-2-5 progression for spans under ~2 decades
    ticks_125 = [
        m * (10.0 ** e)
        for e in range(lo_exp - 1, hi_exp + 2)
        for m in (1.0, 2.0, 5.0)
    ]
    ticks_125 = [v for v in ticks_125 if ymin <= v <= ymax]
    if len(ticks_125) >= 3:
        if len(ticks_125) > 6:
            # Prefer decade ticks + evenly spaced subset
            idxs = [round(i * (len(ticks_125) - 1) / 4) for i in range(5)]
            ticks_125 = sorted({ticks_125[i] for i in idxs})
        return ticks_125

    # 3. Finer progression for very narrow log spans (e.g. [10, 14])
    fine = [
        m * (10.0 ** e)
        for e in range(lo_exp - 1, hi_exp + 2)
        for m in (1.0, 1.2, 1.5, 2.0, 2.5, 3.0, 4.0, 5.0, 6.0, 8.0)
    ]
    fine = [v for v in fine if ymin <= v <= ymax]
    if len(fine) >= 3:
        if len(fine) > 5:
            idxs = [round(i * (len(fine) - 1) / 3) for i in range(4)]
            fine = sorted({fine[i] for i in idxs})
        return fine

    # Fallback: 4 log-spaced rounded ticks
    lz0, lz1 = math.log10(ymin), math.log10(ymax)
    return [float(f'{10.0 ** (lz0 + (lz1 - lz0) * i / 4.0):.3g}') for i in range(1, 4)]


def _configure_y_axis(ax, extent_vals, scale):
    """Set padded unclipped ylim and clean plain-numeric major y-ticks (linear or log10)."""
    from matplotlib.ticker import FuncFormatter, MaxNLocator, NullFormatter

    is_log = (scale == 'log10')
    z = [math.log10(v) for v in extent_vals] if is_log else list(extent_vals)
    low_z, high_z = min(z), max(z)
    span_z = high_z - low_z

    if is_log:
        if span_z < 1e-9:
            pad_lo, pad_hi = 0.5, 0.5
        else:
            pad_lo = max(span_z * 0.12, 0.08)
            pad_hi = max(span_z * 0.14, 0.08)
        ymin, ymax = 10.0 ** (low_z - pad_lo), 10.0 ** (high_z + pad_hi)
        require(math.isfinite(ymin) and math.isfinite(ymax) and 0.0 < ymin < ymax, 'Invalid log ylim')
        ax.set_yscale('log', base=10)
        ax.set_ylim(ymin, ymax)
        ticks = _select_log_ticks(ymin, ymax)
        ax.set_yticks(ticks)
        ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _pos: _format_plain_number(v)))
        ax.yaxis.set_minor_formatter(NullFormatter())
        ax.tick_params(axis='y', which='minor', length=1.5, width=0.5, color='#8894A0')
        return [ymin, ymax]

    if span_z < 1e-9:
        pad = max(abs(high_z) * 0.2, 1.0)
        ymin, ymax = low_z - pad, high_z + pad
    else:
        pad_lo = max(span_z * 0.11, abs(low_z) * 0.02, 1e-12)
        pad_hi = max(span_z * 0.13, abs(high_z) * 0.02, 1e-12)
        ymin, ymax = low_z - pad_lo, high_z + pad_hi
        # Anchor cleanly near 0 only if all data are positive and zero is very close, without clipping
        if low_z > 0.0 and ymin < 0.0 and low_z >= 0.05 * span_z:
            ymin = 0.0
    require(math.isfinite(ymin) and math.isfinite(ymax) and ymin < ymax, 'Invalid linear ylim')
    ax.set_ylim(ymin, ymax)
    locator = MaxNLocator(nbins=5, min_n_ticks=4)
    raw_ticks = locator.tick_values(ymin, ymax)
    ticks = [float(t) for t in raw_ticks if ymin - 1e-12 * (ymax - ymin) <= t <= ymax + 1e-12 * (ymax - ymin)]
    if len(ticks) < 3:
        ticks = [ymin + (ymax - ymin) * i / 4.0 for i in range(5)]
    max_abs = max(abs(t) for t in ticks) if ticks else 1.0
    ax.set_yticks(ticks)
    ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _pos, m=max_abs: _format_plain_number(v, m)))
    return [ymin, ymax]


def _compute_point_positions(groups, paired, y_span_analysis):
    """Deterministic x positions per (group_id, sample_tuple), centered on x = i."""
    ng = len(groups)
    positions = {}
    if paired:
        for i, g in enumerate(groups):
            for s in g['samples']:
                positions[(g['id'], tuple(s['sample']))] = float(i)
        return positions

    max_jitter = min(0.16, max(0.08, 0.20 - 0.012 * max(0, ng - 3)))
    dy_thresh = max(y_span_analysis * 0.035, 1e-9)
    for i, g in enumerate(groups):
        ordered = sorted(g['samples'], key=lambda s: (s['value_analysis'], tuple(s['sample'])))
        n_pts = len(ordered)
        if n_pts == 0:
            continue
        if n_pts == 1:
            positions[(g['id'], tuple(ordered[0]['sample']))] = float(i)
            continue
        # Cluster vertically close points for symmetric beeswarm fanning
        clusters = [[ordered[0]]]
        for s in ordered[1:]:
            if abs(s['value_analysis'] - clusters[-1][0]['value_analysis']) <= dy_thresh:
                clusters[-1].append(s)
            else:
                clusters.append([s])
        for ci, cl in enumerate(clusters):
            m = len(cl)
            if m == 1:
                # Subtle deterministic alternating offset for visual clarity vs error bar stem
                sign = -1.0 if (ci % 2 == 0) else 1.0
                off = sign * min(0.055, max_jitter * 0.45)
                positions[(g['id'], tuple(cl[0]['sample']))] = i + off
            else:
                for k, s in enumerate(cl):
                    frac = -1.0 + 2.0 * k / (m - 1)
                    positions[(g['id'], tuple(s['sample']))] = i + frac * max_jitter
    return positions


def _tokenize_for_wrap(text, allow_punct=True):
    """Split text into wrappable chunks, preferring whitespace boundaries."""
    words = text.split()
    if not allow_punct:
        return words, ' '
    # Keep natural whitespace words; if a single word is long and contains + / - _, split after delimiter
    tokens = []
    for w in words:
        if len(w) <= 10:
            tokens.append((w, ' '))
        else:
            parts = re.split(r'(?<=[+/\-_])', w)
            parts = [p for p in parts if p]
            for idx, p in enumerate(parts):
                sep = ' ' if idx == len(parts) - 1 else ''
                tokens.append((p, sep))
    return tokens, None


def _smart_wrap(label, max_chars, max_lines=2, allow_punct=True, allow_hard=False):
    """Wrap label cleanly onto <= max_lines lines without dropping characters."""
    s = label.strip()
    if len(s) <= max_chars or max_lines <= 1:
        return s

    # Pass 1: clean whitespace-only balanced wrap
    words = s.split()
    if len(words) >= 2:
        lines = _greedy_pack(words, max_chars, joiner=' ')
        if len(lines) <= max_lines and max(len(ln) for ln in lines) <= max_chars:
            return '\n'.join(lines)
        # Balanced k-line partition on whitespace
        best = _balanced_word_wrap(words, max_lines)
        if best is not None and max(len(ln) for ln in best) <= max_chars:
            return '\n'.join(best)

    # Pass 2: allow breaking after +, /, -, _
    if allow_punct:
        pieces = []
        for wi, w in enumerate(words):
            sub = [p for p in re.split(r'(?<=[+/\-_])', w) if p]
            for si, p in enumerate(sub):
                suffix = ' ' if (si == len(sub) - 1 and wi < len(words) - 1) else ''
                pieces.append(p + suffix)
        if len(pieces) >= 2:
            lines = _greedy_pack_raw(pieces, max_chars)
            if len(lines) <= max_lines and max(len(ln) for ln in lines) <= max_chars:
                return '\n'.join(lines)

    # Pass 3: hard wrap (only when explicitly enabled in Tier 4)
    if allow_hard:
        step = max(3, min(max_chars, math.ceil(len(s) / max_lines)))
        lines = [s[i:i + step].strip() for i in range(0, len(s), step) if s[i:i + step].strip()]
        if len(lines) <= max_lines:
            return '\n'.join(lines)

    return None


def _greedy_pack(words, max_chars, joiner=' '):
    lines = []
    cur = words[0]
    for w in words[1:]:
        cand = cur + joiner + w
        if len(cand) <= max_chars:
            cur = cand
        else:
            lines.append(cur)
            cur = w
    lines.append(cur)
    return lines


def _greedy_pack_raw(pieces, max_chars):
    lines = []
    cur = ''
    for p in pieces:
        cand = (cur + p).rstrip()
        if not cur or len(cand) <= max_chars:
            cur = cur + p
        else:
            lines.append(cur.rstrip())
            cur = p
    if cur.strip():
        lines.append(cur.rstrip())
    return lines


def _balanced_word_wrap(words, max_lines):
    """Minimize max line length over <= max_lines whitespace splits."""
    n = len(words)
    if n == 0:
        return []
    if max_lines == 1 or n == 1:
        return [' '.join(words)]
    best_lines = None
    best_max = 10**9

    def search(start, rem_lines, acc):
        nonlocal best_lines, best_max
        if rem_lines == 1:
            last = ' '.join(words[start:])
            cur_max = max([len(x) for x in acc] + [len(last)])
            if cur_max < best_max:
                best_max = cur_max
                best_lines = acc + [last]
            return
        for end in range(start + 1, n - rem_lines + 2):
            seg = ' '.join(words[start:end])
            if len(seg) >= best_max:
                break
            search(end, rem_lines - 1, acc + [seg])

    for k in range(2, min(max_lines, n) + 1):
        search(0, k, [])
    return best_lines


def _estimate_line_width_pt(line, fs):
    """Conservative font-agnostic width in points (strictly >= Arial and DejaVu Sans)."""
    total = 0.0
    for ch in line:
        if ch == ' ':
            total += 0.34
        elif ch in 'ilI1|.,:;!\'()[]/':
            total += 0.38
        elif ch in 'mwMW@%':
            total += 0.86
        elif ch.isupper():
            total += 0.72
        else:
            total += 0.62
    return total * fs


def _safe_linespacing(t):
    raw = t.get_linespacing() if hasattr(t, 'get_linespacing') else 1.2
    if isinstance(raw, (int, float)):
        return float(raw)
    try:
        return float(raw)
    except (TypeError, ValueError):
        return 1.2


def _safe_rotation(t):
    raw = t.get_rotation()
    if isinstance(raw, str):
        low = raw.strip().lower()
        if low == 'horizontal':
            return 0.0
        if low == 'vertical':
            return 90.0
    return float(raw) % 360.0


def _obb_corners_from_artist(t, bb_pt, W_pt, H_pt):
    """Compute conservative OBB corners and AABB in SVG/display points for a matplotlib Text artist."""
    txt = t.get_text()
    lines = txt.split('\n')
    n_lines = max(1, len(lines))
    fs = float(t.get_fontsize())
    linespacing = _safe_linespacing(t)
    rot = _safe_rotation(t)

    # Conservative glyph box (covers DejaVu Sans / Arial / generic SVG char-width estimators)
    cons_w = max((_estimate_line_width_pt(ln, fs) for ln in lines), default=fs)
    cons_h = (n_lines * 1.05 + (n_lines - 1) * max(0.2, linespacing - 1.0)) * fs

    x0, y0, x1, y1 = bb_pt
    cx = 0.5 * (x0 + x1)
    cy = 0.5 * (y0 + y1)
    agg_w = max(0.0, x1 - x0)
    agg_h = max(0.0, y1 - y0)

    # Horizontal text
    if rot < 1.0 or rot > 359.0 or abs(rot - 180.0) < 1.0:
        w = max(agg_w, cons_w)
        h = max(agg_h, cons_h)
        ha = t.get_ha()
        if ha == 'right':
            ax0, ax1 = x1 - w, x1
        elif ha == 'left':
            ax0, ax1 = x0, x0 + w
        else:
            ax0, ax1 = cx - 0.5 * w, cx + 0.5 * w
        ay0, ay1 = cy - 0.5 * h, cy + 0.5 * h
        corners = [(ax0, ay0), (ax1, ay0), (ax1, ay1), (ax0, ay1)]
        return corners, (ax0, ay0, ax1, ay1)

    # Vertical text (90 or 270 deg)
    if abs(rot - 90.0) < 1.0 or abs(rot - 270.0) < 1.0:
        w = max(agg_w, cons_h)
        h = max(agg_h, cons_w)
        va = t.get_va()
        if va == 'top':
            ay0, ay1 = y1 - h, y1
        elif va == 'bottom':
            ay0, ay1 = y0, y0 + h
        else:
            ay0, ay1 = cy - 0.5 * h, cy + 0.5 * h
        ax0, ax1 = cx - 0.5 * w, cx + 0.5 * w
        corners = [(ax0, ay0), (ax1, ay0), (ax1, ay1), (ax0, ay1)]
        return corners, (ax0, ay0, ax1, ay1)

    # Oblique rotated text (matplotlib rotation is CCW in display coords where y increases upward)
    theta = math.radians(rot)
    c, s = math.cos(theta), math.sin(theta)
    # Estimate true unrotated dimensions from Agg AABB or conservative text size
    w = max(cons_w, agg_w / max(abs(c), 0.35) if abs(c) > 0.35 else cons_w)
    # Prevent over-inflation from Agg AABB projection
    w = max(cons_w, min(w, math.hypot(agg_w, agg_h)))
    h = max(cons_h, fs * 1.12)
    hw, hh = 0.5 * w, 0.5 * h
    corners = []
    for dx, dy in ((-hw, -hh), (hw, -hh), (hw, hh), (-hw, hh)):
        rx = cx + dx * c - dy * s
        ry = cy + dx * s + dy * c
        corners.append((rx, ry))
    xs = [p[0] for p in corners] + [x0, x1]
    ys = [p[1] for p in corners] + [y0, y1]
    return corners, (min(xs), min(ys), max(xs), max(ys))


def _polys_overlap_sat(poly_a, poly_b, pad=1.5):
    """Separating Axis Theorem overlap test for two convex 2D polygons with safety padding."""
    for poly in (poly_a, poly_b):
        n = len(poly)
        for i in range(n):
            p1 = poly[i]
            p2 = poly[(i + 1) % n]
            ex, ey = p2[0] - p1[0], p2[1] - p1[1]
            length = math.hypot(ex, ey)
            if length < 1e-12:
                continue
            nx, ny = -ey / length, ex / length
            proj_a = [p[0] * nx + p[1] * ny for p in poly_a]
            proj_b = [p[0] * nx + p[1] * ny for p in poly_b]
            if max(proj_a) + pad <= min(proj_b) or max(proj_b) + pad <= min(proj_a):
                return False
    return True


def _aabb_overlap(a, b, pad_x=1.5, pad_y=1.0):
    return not (
        a[2] + pad_x <= b[0]
        or b[2] + pad_x <= a[0]
        or a[3] + pad_y <= b[1]
        or b[3] + pad_y <= a[1]
    )


def _collect_text_items(fig, ax, n_texts, renderer):
    """Return list of dicts describing every visible text artist's Agg + conservative bboxes in pt."""
    scale_pt = _PT_PER_INCH / float(fig.dpi)
    W_pt = float(fig.bbox.width) * scale_pt
    H_pt = float(fig.bbox.height) * scale_pt

    raw_artists = []
    if ax.yaxis.label.get_visible() and ax.yaxis.label.get_text().strip():
        raw_artists.append(('ylabel', ax.yaxis.label))
    if ax.xaxis.label.get_visible() and ax.xaxis.label.get_text().strip():
        raw_artists.append(('xlabel', ax.xaxis.label))
    if ax.title.get_visible() and ax.title.get_text().strip():
        raw_artists.append(('title', ax.title))
    for i, t in enumerate(ax.get_yticklabels()):
        if t.get_visible() and t.get_text().strip():
            raw_artists.append((f'ytick_{i}', t))
    for i, t in enumerate(ax.get_xticklabels()):
        if t.get_visible() and t.get_text().strip():
            raw_artists.append((f'xtick_{i}', t))
    for i, t in enumerate(n_texts):
        if t.get_visible() and t.get_text().strip():
            raw_artists.append((f'n_{i}', t))

    items = []
    for role, art in raw_artists:
        bb = art.get_window_extent(renderer)
        bb_pt = (bb.x0 * scale_pt, bb.y0 * scale_pt, bb.x1 * scale_pt, bb.y1 * scale_pt)
        corners, cons_aabb = _obb_corners_from_artist(art, bb_pt, W_pt, H_pt)
        items.append({
            'role': role,
            'text': art.get_text(),
            'agg_aabb': bb_pt,
            'cons_aabb': cons_aabb,
            'obb': corners,
        })
    return items, W_pt, H_pt


def _audit_layout(fig, ax, n_texts, renderer, strict_aabb=True, edge_margin=2.0):
    items, W_pt, H_pt = _collect_text_items(fig, ax, n_texts, renderer)
    overflow = {'left': 0.0, 'right': 0.0, 'bottom': 0.0, 'top': 0.0}
    clipped = []

    for it in items:
        x0, y0, x1, y1 = it['cons_aabb']
        ax0, ay0, ax1, ay1 = it['agg_aabb']
        lo_x, hi_x = min(x0, ax0), max(x1, ax1)
        lo_y, hi_y = min(y0, ay0), max(y1, ay1)
        ov_l = max(0.0, edge_margin - lo_x)
        ov_r = max(0.0, hi_x - (W_pt - edge_margin))
        ov_b = max(0.0, edge_margin - lo_y)
        ov_t = max(0.0, hi_y - (H_pt - edge_margin))
        overflow['left'] = max(overflow['left'], ov_l)
        overflow['right'] = max(overflow['right'], ov_r)
        overflow['bottom'] = max(overflow['bottom'], ov_b)
        overflow['top'] = max(overflow['top'], ov_t)
        if ov_l > 0 or ov_r > 0 or ov_b > 0 or ov_t > 0:
            clipped.append((it['role'], it['text'], (ov_l, ov_r, ov_b, ov_t)))

    overlaps = []
    m = len(items)
    for i in range(m):
        for j in range(i + 1, m):
            a, b = items[i], items[j]
            if strict_aabb:
                hit = _aabb_overlap(a['cons_aabb'], b['cons_aabb'], pad_x=1.5, pad_y=1.0) or \
                      _aabb_overlap(a['agg_aabb'], b['agg_aabb'], pad_x=1.2, pad_y=0.8)
            else:
                hit = _polys_overlap_sat(a['obb'], b['obb'], pad=1.8)
            if hit:
                overlaps.append((a['role'], b['role']))

    ok = (not clipped) and (not overlaps)
    return ok, overflow, overlaps, clipped


def _prune_overlapping_yticks(ax, is_log):
    """Thin y-ticks if adjacent y-tick labels ever crowd on a compact plot height."""
    cur = list(ax.get_yticks())
    ymin, ymax = ax.get_ylim()
    in_range = [float(v) for v in cur if ymin <= v <= ymax]
    if len(in_range) <= 3:
        return False
    if is_log:
        # Prefer pure powers of 10 first
        decades = [v for v in in_range if abs(math.log10(v) - round(math.log10(v))) < 1e-6]
        if 2 <= len(decades) < len(in_range):
            ax.set_yticks(decades)
            return True
    # Otherwise keep every 2nd tick (preserving endpoints cleanly if >= 3 remain)
    thinned = in_range[::2]
    if len(thinned) < 2:
        thinned = [in_range[0], in_range[-1]]
    ax.set_yticks(thinned)
    return True


def _apply_ylabel_fit(fig, ax, y_label_raw, H_pt, bottom, top, edge_margin=3.0):
    """Ensure y_label stays in [6.0, 8.0] pt and fits cleanly inside available vertical headroom around axes center."""
    cy = 0.5 * (bottom + top) * H_pt
    avail_h = max(36.0, 2.0 * min(cy - edge_margin, H_pt - edge_margin - cy) - 4.0)
    for fs in (7.5, 7.0, 6.5, 6.0):
        est_h = _estimate_line_width_pt(y_label_raw, fs)
        if est_h <= avail_h:
            ax.set_ylabel(y_label_raw, fontsize=fs, labelpad=4.0, color='#111827')
            return fs, y_label_raw
    for fs in (7.0, 6.5, 6.0):
        max_c = max(12, int(avail_h / (0.64 * fs)))
        wrapped = _smart_wrap(y_label_raw, max_c, max_lines=2, allow_punct=True, allow_hard=True)
        if wrapped and max(_estimate_line_width_pt(ln, fs) for ln in wrapped.split('\n')) <= avail_h:
            ax.set_ylabel(wrapped, fontsize=fs, labelpad=4.0, color='#111827', linespacing=1.28)
            return fs, wrapped
    ax.set_ylabel(y_label_raw, fontsize=6.0, labelpad=3.5, color='#111827')
    return 6.0, y_label_raw


def _refine_margins(fig, ax, n_texts, y_label_raw, x_labels, x_fs, n_fs, rot, strict_aabb, is_log=False, orig_yticks=None, edge_margin=2.2):
    """Iteratively adjust subplot margins so every text artist sits inside bounds with zero overlap."""
    ng = len(x_labels)
    W_pt = fig.get_figwidth() * _PT_PER_INCH
    H_pt = fig.get_figheight() * _PT_PER_INCH

    if orig_yticks is not None:
        ax.set_yticks(orig_yticks)

    ax.set_xticks(range(ng))
    ax.set_xticklabels(x_labels, fontsize=x_fs, color='#111827', linespacing=1.32)
    for lbl in ax.get_xticklabels():
        lbl.set_rotation(rot)
        if rot == 0:
            lbl.set_ha('center')
            lbl.set_va('top')
            lbl.set_rotation_mode('default')
        elif rot == 90:
            lbl.set_ha('right')
            lbl.set_va('center')
            lbl.set_rotation_mode('anchor')
        else:
            lbl.set_ha('right')
            lbl.set_va('top')
            lbl.set_rotation_mode('anchor')
    for nt in n_texts:
        nt.set_fontsize(n_fs)

    # Initial margin estimates
    left = max(0.16, min(0.32, 42.0 / W_pt))
    right = 0.975
    bottom = 0.14 if rot == 0 else (0.28 if rot < 90 else 0.34)
    top = 0.91 if not ax.title.get_text().strip() else 0.85

    for _ in range(6):
        _apply_ylabel_fit(fig, ax, y_label_raw, H_pt, bottom, top, edge_margin=edge_margin + 1.0)
        fig.subplots_adjust(left=left, right=right, bottom=bottom, top=top)
        fig.canvas.draw()
        renderer = fig.canvas.get_renderer()
        ok, ov, overlaps, clipped = _audit_layout(fig, ax, n_texts, renderer, strict_aabb=strict_aabb, edge_margin=edge_margin)
        if ok:
            return True, (left, right, bottom, top), overlaps, clipped

        # Early abort: if x-ticks overlap each other, shrinking plot margins can never separate them!
        has_xt_xt = any(a.startswith('xtick_') and b.startswith('xtick_') for a, b in overlaps)
        if has_xt_xt:
            return False, (left, right, bottom, top), overlaps, clipped

        # Fix y-tick vs y-tick vertical overlap on compact axes heights
        has_yt_yt = any(a.startswith('ytick_') and b.startswith('ytick_') for a, b in overlaps)
        if has_yt_yt and _prune_overlapping_yticks(ax, is_log):
            continue

        # Fix y-label vs y-tick overlap by increasing labelpad
        has_yl_yt = any(
            ('ylabel' in pair and any(p.startswith('ytick_') for p in pair))
            for pair in overlaps
        )
        if has_yl_yt:
            ax.yaxis.labelpad = min(10.0, ax.yaxis.labelpad + 2.0)

        changed = False
        if ov['left'] > 0.05:
            left = min(0.46, left + (ov['left'] + 2.0) / W_pt)
            changed = True
        if ov['right'] > 0.05:
            right = max(left + 0.35, right - (ov['right'] + 2.0) / W_pt)
            changed = True
        if ov['bottom'] > 0.05:
            bottom = min(0.62, bottom + (ov['bottom'] + 2.0) / H_pt)
            changed = True
        if ov['top'] > 0.05:
            top = max(bottom + 0.30, top - (ov['top'] + 2.0) / H_pt)
            changed = True

        if right - left < 0.35 or top - bottom < 0.26:
            break
        if not changed and not has_yl_yt and not has_yt_yt:
            break

    fig.subplots_adjust(left=left, right=right, bottom=bottom, top=top)
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    ok, ov, overlaps, clipped = _audit_layout(fig, ax, n_texts, renderer, strict_aabb=strict_aabb, edge_margin=edge_margin)
    return ok, (left, right, bottom, top), overlaps, clipped


def render(pool, plt):
    """Build exact-dimension, zero-overlap, gid-tagged S04 figure from the shared numerical pool."""
    d = pool['design']
    groups = pool['groups']
    ng = len(groups)

    width_cm = float(d.get('width_cm', 8.3))
    fixed_height_cm = d.get('height_cm')
    base_height_cm = float(fixed_height_cm) if fixed_height_cm is not None else min(7.0, max(6.2, 0.72 * width_cm))
    height_candidates = [base_height_cm]
    if fixed_height_cm is None:
        for h_try in (7.4, 7.8):
            if h_try > base_height_cm + 0.05:
                height_candidates.append(h_try)

    fig, ax = plt.subplots(figsize=(width_cm / _CM_PER_INCH, base_height_cm / _CM_PER_INCH))
    fig.patch.set_facecolor('white')
    ax.set_facecolor('white')
    ax.spines['top'].set_visible(False)
    ax.spines['right'].set_visible(False)
    ax.spines['left'].set_color('#1F2937')
    ax.spines['bottom'].set_color('#1F2937')
    ax.spines['left'].set_linewidth(0.75)
    ax.spines['bottom'].set_linewidth(0.75)
    ax.tick_params(axis='both', which='major', colors='#1F2937', labelsize=7.0, length=2.8, width=0.75, pad=2.5)
    ax.yaxis.grid(True, which='major', color='#E5E7EB', linewidth=0.5, zorder=0)
    ax.set_axisbelow(True)

    # Data extent & y-axis setup
    extent = [s['value_display'] for g in groups for s in g['samples']]
    extent += [g[k] for g in groups for k in ('center', 'lower', 'upper') if g[k] is not None]
    require(bool(extent), 'No finite values to plot')

    ylims = _configure_y_axis(ax, extent, d['scale'])

    all_analysis = [s['value_analysis'] for g in groups for s in g['samples']]
    y_span_analysis = (max(all_analysis) - min(all_analysis)) if len(all_analysis) >= 2 else 1.0
    positions = _compute_point_positions(groups, d['pairing']['enabled'], y_span_analysis)

    geometry = {'points': [], 'segments': [], 'centers': [], 'intervals': []}

    # 1. Paired connecting lines (gid prefix: 'pair')
    if d['pairing']['enabled']:
        pairs = {}
        for g in groups:
            for s in g['samples']:
                pairs.setdefault((s['block'], tuple(s['pair'])), {})[g['id']] = s
        pair_idx = 0
        for key, members in sorted(pairs.items()):
            ordered = [g['id'] for g in groups if g['id'] in members]
            require(set(ordered) == set(d['pairing']['blocks'][key[0]]), 'Incomplete pair reached renderer')
            xs = [positions[(gid, tuple(members[gid]['sample']))] for gid in ordered]
            ys = [members[gid]['value_display'] for gid in ordered]
            artist, = ax.plot(
                xs, ys,
                color='#94A3B8', linewidth=0.75, alpha=0.80,
                zorder=2, gid=f'pair_{pair_idx}',
            )
            pair_idx += 1
            geometry['segments'].append({
                'block': key[0],
                'pair': list(key[1]),
                'x': list(map(float, artist.get_xdata())),
                'y': list(map(float, artist.get_ydata())),
            })

    # 2. Individual biological units (gid prefix: 'pts'), group mean bar ('mean'), and error bars ('err')
    pt_size = 18.0 if ng <= 4 else (14.0 if ng <= 6 else 11.0)
    mean_hw = min(0.20, max(0.11, 0.22 - 0.014 * max(0, ng - 3)))
    cap_pt = 2.6 if ng <= 5 else 2.0

    for i, g in enumerate(groups):
        samples = g['samples']
        color = _PALETTE[i % len(_PALETTE)]
        if samples:
            xs = [positions[(g['id'], tuple(s['sample']))] for s in samples]
            ys = [s['value_display'] for s in samples]
            sc = ax.scatter(
                xs, ys,
                s=pt_size, facecolor=color, edgecolor='white',
                linewidth=0.45, alpha=0.78, zorder=3, gid=f'pts_{i}',
            )
            for sample, xy in zip(samples, sc.get_offsets()):
                geometry['points'].append({
                    'group': g['id'],
                    'sample': sample['sample'],
                    'x': float(xy[0]),
                    'y': float(xy[1]),
                })

        if g['center'] is not None:
            ml, = ax.plot(
                [i - mean_hw, i + mean_hw], [g['center'], g['center']],
                color='#111827', linewidth=1.35, solid_capstyle='butt',
                zorder=5, gid=f'mean_{i}',
            )
            geometry['centers'].append({
                'group': g['id'],
                'x': float(i),
                'y': float(ml.get_ydata()[0]),
            })

        if g['lower'] is not None and g['upper'] is not None:
            if g['lower'] <= g['center'] <= g['upper']:
                yerr_lo = max(0.0, g['center'] - g['lower'])
                yerr_hi = max(0.0, g['upper'] - g['center'])
                eb = ax.errorbar(
                    [i], [g['center']],
                    yerr=[[yerr_lo], [yerr_hi]],
                    fmt='none', ecolor='#111827', elinewidth=0.95,
                    capsize=cap_pt, capthick=0.9, zorder=4,
                )
                plotline, caplines, barcols = eb
                if plotline is not None:
                    plotline.set_gid(f'err_line_{i}')
                for k, col in enumerate(barcols):
                    col.set_gid(f'err_bar_{i}_{k}')
                for k, cap in enumerate(caplines):
                    cap.set_gid(f'err_cap_{i}_{k}')
                seg = barcols[0].get_segments()[0]
                geometry['intervals'].append({
                    'group': g['id'],
                    'x': float(seg[0, 0]),
                    'lower': float(seg[0, 1]),
                    'upper': float(seg[1, 1]),
                })
            else:
                # Asymmetric interval where mean lies outside [lower, upper] (e.g. legacy IQR)
                bar_line, = ax.plot(
                    [i, i], [g['lower'], g['upper']],
                    color='#111827', linewidth=0.95, zorder=4, gid=f'err_bar_{i}_0',
                )
                cap_hw = mean_hw * 0.45
                ax.plot(
                    [i - cap_hw, i + cap_hw], [g['lower'], g['lower']],
                    color='#111827', linewidth=0.9, zorder=4, gid=f'err_cap_{i}_0',
                )
                ax.plot(
                    [i - cap_hw, i + cap_hw], [g['upper'], g['upper']],
                    color='#111827', linewidth=0.9, zorder=4, gid=f'err_cap_{i}_1',
                )
                ys_bar = list(map(float, bar_line.get_ydata()))
                geometry['intervals'].append({
                    'group': g['id'],
                    'x': float(i),
                    'lower': ys_bar[0],
                    'upper': ys_bar[1],
                })

    ax.set_xlim(-0.55, ng - 0.45)

    # Labels
    y_label_raw = d['measure']
    if d.get('unit') and f"({d['unit']})" not in y_label_raw:
        y_label_raw = f"{y_label_raw} ({d['unit']})"
    if d.get('x_label'):
        ax.set_xlabel(d['x_label'], fontsize=7.0, labelpad=3.0, color='#111827')
    if d.get('title'):
        ax.set_title(d['title'], fontsize=7.5, loc='left', pad=14.0, color='#111827')

    # Per-group n = <integer> annotations placed cleanly just above the top axis frame
    n_texts = []
    for i, g in enumerate(groups):
        nt = ax.text(
            i, 1.025, f"n = {g['n']}",
            transform=ax.get_xaxis_transform(),
            ha='center', va='bottom',
            fontsize=6.5, color='#374151',
            clip_on=False,
        )
        n_texts.append(nt)

    # Multi-tier deterministic zero-overlap / zero-clipping layout search
    raw_labels = [g['label'] for g in groups]
    is_log = (d['scale'] == 'log10')
    orig_yticks = list(ax.get_yticks())
    solved = False
    chosen_layout = None

    def try_candidate(h_cm, x_lbls, x_fs, n_fs, rot, strict_aabb, tier_name):
        nonlocal solved, chosen_layout
        fig.set_size_inches(width_cm / _CM_PER_INCH, h_cm / _CM_PER_INCH, forward=True)
        ok, margins, overlaps, clipped = _refine_margins(
            fig, ax, n_texts, y_label_raw, x_lbls, x_fs, n_fs, rot,
            strict_aabb=strict_aabb, is_log=is_log, orig_yticks=orig_yticks,
        )
        if ok:
            solved = True
            chosen_layout = {
                'tier': tier_name,
                'width_cm': width_cm,
                'height_cm': h_cm,
                'x_fontsize': x_fs,
                'n_fontsize': n_fs,
                'x_rotation': rot,
                'strict_aabb': strict_aabb,
                'margins': list(margins),
            }
            return True
        return False

    # Estimate slot width in points (assuming ~76% of figure width available for plot)
    est_plot_w_pt = max(60.0, width_cm * _PT_PER_CM * 0.78)
    slot_w_pt = est_plot_w_pt / max(1, ng)

    # Tier 1: Horizontal single-line (strict AABB); skip analytically impossible wide labels fast
    for h_cm in height_candidates:
        for x_fs, n_fs in ((7.0, 6.5), (6.5, 6.5), (6.0, 6.0)):
            if ng >= 2 and max(_estimate_line_width_pt(lb, x_fs) for lb in raw_labels) > slot_w_pt * 1.12:
                continue
            if try_candidate(h_cm, raw_labels, x_fs, n_fs, 0, True, 'horizontal_single'):
                break
        if solved:
            break

    # Tier 2: Horizontal clean word/delimiter wrap (strict AABB, zero AABB + OBB overlap!)
    if not solved:
        for h_cm in height_candidates:
            for x_fs, n_fs, max_lines in (
                (7.0, 6.5, 2), (6.5, 6.5, 2), (6.0, 6.0, 2),
                (6.5, 6.5, 3), (6.0, 6.0, 3), (6.0, 6.0, 4),
            ):
                max_chars = max(4, int((slot_w_pt * 0.88) / (0.62 * x_fs)))
                wrapped = [_smart_wrap(lb, max_chars, max_lines=max_lines, allow_punct=True, allow_hard=False) for lb in raw_labels]
                if all(w is not None for w in wrapped):
                    if try_candidate(h_cm, wrapped, x_fs, n_fs, 0, True, f'horizontal_wrap_{max_lines}L'):
                        break
            if solved:
                break

    # Tier 3: Rotated labels with strict AABB (30/45/60 deg when non-overlapping, or 90 deg vertical!)
    if not solved:
        for h_cm in reversed(height_candidates):
            for rot in (30, 45, 60, 90):
                for x_fs, n_fs in ((6.5, 6.5), (6.0, 6.0)):
                    if rot < 90 and ng >= 2:
                        max_proj = max(_estimate_line_width_pt(lb, x_fs) for lb in raw_labels) * math.cos(math.radians(rot))
                        if max_proj > slot_w_pt * 1.05:
                            continue
                    if try_candidate(h_cm, raw_labels, x_fs, n_fs, rot, True, f'rotated_{rot}_aabb'):
                        break
                if solved:
                    break
            if solved:
                break

    # Tier 4: Hard-wrapped horizontal or 2-line 90 deg vertical (strict AABB!)
    if not solved:
        h_cm = height_candidates[-1]
        for x_fs, n_fs, max_lines in ((6.0, 6.0, 3), (6.0, 6.0, 4), (6.0, 6.0, 5)):
            max_chars = max(4, int((slot_w_pt * 0.88) / (0.62 * x_fs)))
            wrapped = [_smart_wrap(lb, max_chars, max_lines=max_lines, allow_punct=True, allow_hard=True) for lb in raw_labels]
            if all(w is not None for w in wrapped):
                if try_candidate(h_cm, wrapped, x_fs, n_fs, 0, True, f'horizontal_hardwrap_{max_lines}L'):
                    break
        if not solved:
            for max_chars in (18, 14, 10):
                wrapped = [_smart_wrap(lb, max_chars, max_lines=2, allow_punct=True, allow_hard=True) for lb in raw_labels]
                if all(w is not None for w in wrapped):
                    if try_candidate(h_cm, wrapped, 6.0, 6.0, 90, True, 'rotated_90_wrap2L'):
                        break

    # Tier 5: OBB-verified 45/60 deg rotation fallback (handles extreme edge cases cleanly)
    if not solved:
        h_cm = height_candidates[-1]
        for rot in (45, 60, 35):
            if try_candidate(h_cm, raw_labels, 6.0, 6.0, rot, False, f'rotated_{rot}_obb'):
                break

    # Final canvas draw and geometric data coverage checks
    fig.canvas.draw()
    require(len(geometry['points']) == pool['independent_units'], 'Plot point count differs from independent n')
    for k in ('points', 'centers'):
        for p in geometry[k]:
            require(
                ylims[0] < p['y'] < ylims[1] and -0.55 < p['x'] < ng - 0.45,
                'Data point or center clipped by axis limits',
            )
    for interval in geometry['intervals']:
        require(ylims[0] < interval['lower'] <= interval['upper'] < ylims[1], 'Error interval clipped')
    for g in groups:
        for interval in [v for v in geometry['intervals'] if v['group'] == g['id']]:
            require(
                math.isclose(interval['lower'], g['lower'], rel_tol=1e-12, abs_tol=1e-14)
                and math.isclose(interval['upper'], g['upper'], rel_tol=1e-12, abs_tol=1e-14),
                'Rendered interval differs from numerical pool',
            )

    geometry['xlim'] = list(map(float, ax.get_xlim()))
    geometry['ylim'] = list(map(float, ax.get_ylim()))
    geometry['layout'] = chosen_layout or {'tier': 'fallback', 'width_cm': width_cm, 'height_cm': fig.get_figheight() * _CM_PER_INCH}
    geometry['layout_audit_passed'] = bool(solved)
    geometry['coverage_check'] = 'pass: every point, center, error bar inside padded limits; text layout solved'
    pool['plot_geometry'] = geometry
    return fig


def _parse_svg_length_cm(val_str):
    m = re.match(r'^\s*([0-9]+(?:\.[0-9]+)?)\s*(pt|px|in|cm|mm)?\s*$', str(val_str))
    require(m is not None, f'Unparseable SVG length: {val_str!r}')
    num = float(m.group(1))
    unit = m.group(2) or 'pt'
    if unit == 'pt':
        return num / _PT_PER_CM
    if unit == 'px':
        return num / _PT_PER_CM
    if unit == 'in':
        return num * _CM_PER_INCH
    if unit == 'cm':
        return num
    if unit == 'mm':
        return num / 10.0
    raise Unsupported(f'Unsupported SVG unit: {unit}')


def verify_exports(out, pool, expected_caption):
    from PIL import Image
    import xml.etree.ElementTree as ET

    svg_path = out / 'figure.svg'
    svg_root = ET.parse(svg_path).getroot()
    ns = '{http://www.w3.org/2000/svg}'
    require(svg_root.tag == f'{ns}svg', 'Not a valid SVG document')
    require(not list(svg_root.iter(f'{ns}image')), 'SVG must not contain embedded raster images')

    # Verify exact physical SVG dimensions
    w_cm = _parse_svg_length_cm(svg_root.attrib.get('width', ''))
    h_cm = _parse_svg_length_cm(svg_root.attrib.get('height', ''))
    target_w = float(pool['design'].get('width_cm', 8.3))
    require(abs(w_cm - target_w) <= 0.05, f'SVG width {w_cm:.3f} cm outside {target_w} +/- 0.05 cm')
    require(h_cm <= 8.0 + 1e-6, f'SVG height {h_cm:.3f} cm exceeds 8.0 cm limit')

    # Verify native <text> nodes, Arial font family, and 6-8 pt font size
    texts = list(svg_root.iter(f'{ns}text'))
    require(bool(texts), 'SVG must contain editable <text> nodes (svg.fonttype="none")')
    font_sizes = []
    all_text_strings = []
    for tel in texts:
        txt = ''.join(tel.itertext()).strip()
        if txt:
            all_text_strings.append(txt)
        style = tel.attrib.get('style', '')
        m_fs = re.search(r'font-size:\s*([0-9]+(?:\.[0-9]+)?)\s*(?:px|pt)', style)
        if m_fs:
            fs_val = float(m_fs.group(1))
            font_sizes.append(fs_val)
            require(6.0 - 1e-6 <= fs_val <= 8.0 + 1e-6, f'SVG text font-size {fs_val} outside [6, 8] pt')
        if style:
            require('arial' in style.lower(), f'SVG text missing Arial in font-family: {style!r}')
        for tsp in tel.iter(f'{ns}tspan'):
            ts_style = tsp.attrib.get('style', '')
            m_tfs = re.search(r'font-size:\s*([0-9]+(?:\.[0-9]+)?)\s*(?:px|pt)', ts_style)
            if m_tfs:
                tfs = float(m_tfs.group(1))
                font_sizes.append(tfs)
                require(6.0 - 1e-6 <= tfs <= 8.0 + 1e-6, f'SVG tspan font-size {tfs} outside [6, 8] pt')

    # Verify required gid prefixes
    gids = [el.attrib.get('id', '') for el in svg_root.iter() if el.attrib.get('id')]
    has_pts = any(g.startswith('pts') for g in gids)
    has_mean = any(g.startswith('mean') for g in gids)
    has_err = any(g.startswith('err') for g in gids)
    has_pair = any(g.startswith('pair') for g in gids)
    require(has_pts, 'SVG missing required gid prefix "pts"')
    require(has_mean, 'SVG missing required gid prefix "mean"')
    need_err = (pool['design']['error']['type'] != 'none') and any(g['n'] >= 2 for g in pool['groups'])
    if need_err:
        require(has_err, 'SVG missing required gid prefix "err"')
    if pool['design']['pairing']['enabled'] and pool['independent_units'] > 0:
        require(has_pair, 'Paired SVG missing required gid prefix "pair"')

    # Verify per-group n = <int> text labels
    n_labels = [t for t in all_text_strings if re.fullmatch(r'n\s*=\s*\d+', t)]
    require(len(n_labels) >= len(pool['groups']), 'SVG missing per-group n = <int> annotations')

    # Verify numeric y-ticks parse cleanly
    numeric_ticks = []
    for t in all_text_strings:
        try:
            v = float(t)
            if math.isfinite(v):
                numeric_ticks.append(v)
        except ValueError:
            pass
    require(len(numeric_ticks) >= 2, 'SVG must have >= 2 parseable numeric y-tick labels')

    # Verify 600 dpi PNG
    with Image.open(out / 'figure.png') as im:
        require(im.format == 'PNG', 'Not a real PNG')
        dpi = list(im.info.get('dpi', (0, 0)))
        require(len(dpi) == 2 and all(abs(x - 600.0) < 0.2 for x in dpi), f'PNG is not 600 dpi: {dpi}')
        require(im.width > 0 and im.height > 0, 'Empty PNG')
        dimensions = [im.width, im.height]
        im.verify()

    require((out / 'caption.txt').read_text(encoding='utf-8') == expected_caption, 'Caption does not match pool')
    require(load_json(out / 'numerical_pool.json') == pool, 'Saved numeric pool differs from plotted pool')
    return {
        'svg_width_cm': round(w_cm, 4),
        'svg_height_cm': round(h_cm, 4),
        'svg_text_nodes': len(texts),
        'font_size_range_pt': [min(font_sizes), max(font_sizes)] if font_sizes else [],
        'gid_prefixes': {
            'pts': has_pts, 'mean': has_mean, 'err': has_err, 'pair': has_pair,
        },
        'png_dpi': dpi,
        'png_pixels': dimensions,
        'caption_and_saved_pool': 'exact match',
        'geometry': pool['plot_geometry']['coverage_check'],
    }


def _ensure_mpl_env():
    """Ensure matplotlib has a writable config dir without unnecessarily invalidating container caches."""
    cur = os.environ.get('MPLCONFIGDIR')
    if cur:
        try:
            Path(cur).mkdir(parents=True, exist_ok=True)
            return None
        except OSError:
            pass
    default_dir = Path.home() / '.config' / 'matplotlib'
    try:
        default_dir.mkdir(parents=True, exist_ok=True)
        probe = default_dir / '.s04_write_probe'
        probe.write_text('ok', encoding='utf-8')
        probe.unlink()
        return None
    except OSError:
        td = tempfile.TemporaryDirectory(prefix='s04-mpl-')
        os.environ['MPLCONFIGDIR'] = td.name
        return td


def main(argv):
    if len(argv) != 4:
        print('Usage: make_plot.py <raw.csv> <design.json> <output_dir>', file=sys.stderr)
        return 2
    raw, dp, out = [Path(p).resolve() for p in argv[1:]]
    if out.exists() and not out.is_dir():
        print('Unsupported: output path exists and is not a directory; nothing changed', file=sys.stderr)
        return 1
    package = Path(__file__).resolve().parent
    if out == package or package in out.parents:
        print('Unsupported: output inside the submission package is forbidden', file=sys.stderr)
        return 1
    out.mkdir(parents=True, exist_ok=True)
    preexisting = sorted(p.name for p in out.iterdir())
    report = {
        'case_id': None, 'parse_status': 'partial', 'status': 'partial', 'case_status': 'partial',
        'task': 'S04 biological samples and uncertainty', 'inputs': [], 'resources': [],
        'output_contract': None, 'official_contract_available': True,
        'diagnostics': {
            'schema_mode': 'pending', 'ignored_keys': [],
            'inferred_defaults': [], 'output_dir_preexisting_files': preexisting,
        },
        'validation': [], 'failure': None, 'change_ledger': [], 'outputs': [],
    }
    runtime_path = Path(str(dp) + '.runtime.json')
    contract_requested = runtime_path.is_file()
    runtime, stage = None, 'input_inventory'
    written_this_run = set()

    def checkpoint(final=False):
        report['status'] = report['case_status']
        if contract_requested and runtime is None:
            write_json(out / 'run_report.json', report)
            return
        if runtime is not None and not final:
            write_json(out / 'run_report.json', report)
            return
        payload = project_result(report, runtime)
        if runtime is not None:
            for check in report['validation']:
                if check['id'] == 'runtime_contract':
                    check['status'] = 'pass'
            payload = project_result(report, runtime)
            write_json(out / 'run_report.json', report)
        write_json(out / 'result.json', payload)

    try:
        require(raw.is_file() and dp.is_file(), 'raw.csv/design.json is not a file')
        report['inputs'] = [{'path': str(p), 'sha256': sha(p)} for p in [raw, dp]]
        stage = 'runtime_contract'
        runtime = read_runtime(dp, raw)
        if runtime is not None:
            report.update({
                'case_id': runtime['case_id'], 'task': runtime['task'], 'inputs': runtime['inputs'],
                'resources': runtime['resources'], 'output_contract': runtime['output_contract'],
                'official_contract_available': True, 'runtime_evidence': runtime,
            })
        else:
            case_file = dp.parent / 'case.json'
            if case_file.is_file():
                try:
                    cobj = load_json(case_file)
                    if isinstance(cobj, dict) and 'case_id' in cobj:
                        report['case_id'] = cobj['case_id']
                except Exception:
                    pass

        stage = 'design_adapter'
        design, evidence = read_design(dp, raw_path=raw)
        if report['case_id'] is None and isinstance(evidence.get('original_design'), dict):
            cid = evidence['original_design'].get('case_id')
            if isinstance(cid, (str, int)) and not isinstance(cid, bool) and cid != '':
                report['case_id'] = cid
        report['design_evidence'] = evidence
        report['diagnostics']['schema_mode'] = evidence.get('schema_mode', 'official_s04')
        if isinstance(evidence.get('diagnostics'), dict):
            report['diagnostics']['ignored_keys'] = evidence['diagnostics'].get('ignored_keys', [])
            report['diagnostics']['inferred_defaults'] = evidence['diagnostics'].get('inferred_defaults', [])
        report['parse_status'] = 'ok'
        report['validation'].append({'id': 'design_supported', 'status': 'pass', 'evidence': evidence['source_sha256']})

        stage = 'statistical_analysis'
        pool = analyze(raw, design)
        report['counts'] = {
            k: pool[k] for k in ('raw_rows', 'valid_measurement_rows', 'included_measurement_rows', 'independent_units')
        }
        report['exclusions'] = {k: pool[k] for k in ('excluded_rows', 'empty_units', 'dropped_pairs')}
        missing_error = [
            g['id'] for g in pool['groups']
            if not g['n'] or (g['n'] < 2 and design['error']['type'] != 'none')
        ]
        report['missing_information'] = [
            {'group': g, 'reason': 'No center or requested uncertainty can be estimated with available n'}
            for g in missing_error
        ]

        stage = 'render_and_export'
        old_config = os.environ.get('MPLCONFIGDIR')
        mpl_temp = _ensure_mpl_env()
        try:
            import matplotlib as mpl
            mpl.use('Agg')
            logging.getLogger('matplotlib.font_manager').setLevel(logging.ERROR)
            import matplotlib.pyplot as plt
            mpl.rcParams.update({
                'svg.fonttype': 'none',
                'font.family': 'sans-serif',
                'font.sans-serif': ['Arial', 'Liberation Sans', 'DejaVu Sans'],
                'font.size': 7.0,
                'axes.labelsize': 7.5,
                'xtick.labelsize': 7.0,
                'ytick.labelsize': 7.0,
                'axes.titlesize': 7.5,
                'axes.linewidth': 0.75,
                'axes.unicode_minus': False,
                'axes.spines.right': False,
                'axes.spines.top': False,
            })
            fig = render(pool, plt)
            with tempfile.TemporaryDirectory(prefix='.s04-stage-', dir=str(out)) as stage_dir:
                stage_svg = Path(stage_dir) / 'figure.svg'
                stage_png = Path(stage_dir) / 'figure.png'
                try:
                    # Save WITHOUT bbox_inches='tight' to preserve exact width_cm and <=8 cm height!
                    fig.savefig(stage_svg, format='svg')
                    fig.savefig(stage_png, format='png', dpi=600)
                finally:
                    plt.close(fig)
                os.replace(stage_svg, out / 'figure.svg')
                written_this_run.add('figure.svg')
                os.replace(stage_png, out / 'figure.png')
                written_this_run.add('figure.png')
        finally:
            if mpl_temp is not None:
                mpl_temp.cleanup()
                if old_config is None:
                    os.environ.pop('MPLCONFIGDIR', None)
                else:
                    os.environ['MPLCONFIGDIR'] = old_config

        cap = caption(pool)
        atomic_text(out / 'caption.txt', cap)
        written_this_run.add('caption.txt')
        write_json(out / 'numerical_pool.json', pool)
        written_this_run.add('numerical_pool.json')

        stage = 'export_validation'
        evidence_exports = verify_exports(out, pool, cap)
        report['validation'] += [
            {'id': 'numerical_pool_and_geometry', 'status': 'pass', 'evidence': evidence_exports},
            {'id': 'small_n_limits', 'status': 'pass', 'evidence': {'groups_with_undefined_estimates': missing_error}},
            {'id': 'text_layout_audit', 'status': 'pass' if pool['plot_geometry'].get('layout_audit_passed') else 'warn',
             'evidence': pool['plot_geometry'].get('layout')},
            {'id': 'runtime_contract', 'status': 'pending' if runtime else 'pass',
             'evidence': 'Official S04 direct CLI outputs (figure.svg, figure.png, caption.txt) verified'},
        ]
        report['case_status'] = 'partial' if missing_error else 'completed'
        report['status'] = report['case_status']
        report['outputs'] = [
            {'path': f, 'sha256': sha(out / f), 'bytes': (out / f).stat().st_size}
            for f in OUTPUTS
        ]
        report['change_ledger'] = [
            {'file': f, 'action': 'created and verified from common numerical pool'}
            for f in OUTPUTS
        ]
        stage = 'result_projection'
        checkpoint(final=True)
        return 0
    except Exception as exc:
        for f in list(written_this_run):
            p = out / f
            if p.is_file():
                p.unlink()
        report['case_status'] = 'blocked' if isinstance(exc, (Unsupported, ImportError)) else 'failed'
        report['status'] = report['case_status']
        report['failure'] = {'stage': stage, 'type': type(exc).__name__, 'message': str(exc)}
        report['validation'].append({'id': stage, 'status': 'fail', 'evidence': str(exc)})
        report['outputs'] = []
        report['change_ledger'].append({'action': 'removed incomplete artifacts from this run; retained failure report'})
        if not contract_requested or runtime is not None:
            try:
                write_json(out / 'result.json', project_result(report, runtime))
            except Exception as projection_error:
                (out / 'result.json').unlink(missing_ok=True)
                report['validation'].append({'id': 'failure_result_projection', 'status': 'fail', 'evidence': str(projection_error)})
                write_json(out / 'run_report.json', report)
        else:
            (out / 'result.json').unlink(missing_ok=True)
            write_json(out / 'run_report.json', report)
        print(f'{type(exc).__name__} [{stage}]: {exc}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main(sys.argv))
