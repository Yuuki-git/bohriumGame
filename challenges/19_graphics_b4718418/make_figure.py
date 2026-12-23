#!/usr/bin/env python3
"""Generate publication-ready multi-channel fluorescence microscopy figure plates.

Usage:
    python -X utf8 make_figure.py <input_dir> <output_dir>

Outputs written into <output_dir>:
    - figure.svg        (editable SVG text, native-resolution embedded rasters, exact gids)
    - figure.pdf        (vector text/scalebars, native-resolution embedded rasters)
    - figure.png        (300 dpi composite raster)
    - figure_info.json  (sample calibration, bit depth, shared channel display ranges)
"""
import sys
sys.dont_write_bytecode = True

import argparse
import json
import os
from pathlib import Path
import tempfile

# Ensure sibling helper module imaging.py is importable regardless of CWD.
_PKG_DIR = str(Path(__file__).resolve().parent)
if _PKG_DIR not in sys.path:
    sys.path.insert(0, _PKG_DIR)

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle

from imaging import (
    _ci_get,
    align_and_sort_channels,
    choose_scale_bar,
    compute_shared_display_ranges,
    get_sample_channel_array,
    read_tiff_sample,
    render_grayscale_rgb_u8,
    render_merge_rgb_u8,
)


INCH_PER_CM = 1.0 / 2.54
PT_PER_INCH = 72.0
EXPORT_DPI = 300


def _configure_matplotlib() -> None:
    plt.rcParams['svg.fonttype'] = 'none'
    plt.rcParams['pdf.fonttype'] = 42
    plt.rcParams['ps.fonttype'] = 42
    plt.rcParams['image.composite_image'] = False
    plt.rcParams['font.family'] = 'sans-serif'
    plt.rcParams['font.sans-serif'] = ['Arial', 'Liberation Sans', 'DejaVu Sans']
    plt.rcParams['axes.linewidth'] = 0.0


def _measure_text_pt(text: str, fontsize_pt: float, fontweight: str = 'normal') -> tuple[float, float]:
    """Measure exact rendered text (width_pt, height_pt) using Matplotlib's Agg renderer."""
    fig = plt.figure(figsize=(6.0, 2.0), dpi=PT_PER_INCH)
    try:
        t = fig.text(0.5, 0.5, text, fontsize=fontsize_pt, fontweight=fontweight, ha='center', va='center')
        fig.canvas.draw()
        renderer = fig.canvas.get_renderer()
        bbox = t.get_window_extent(renderer=renderer)
        return float(bbox.width), float(bbox.height)
    finally:
        plt.close(fig)


def _wrap_text_to_width(text: str, fontsize_pt: float, max_width_pt: float, fontweight: str = 'normal') -> str:
    """Wrap multi-word text only when single-line width exceeds max_width_pt.

    Preserves a trailing space before line breaks so naive concatenation of SVG
    <text> nodes retains word separation.
    """
    w_single, _ = _measure_text_pt(text, fontsize_pt, fontweight=fontweight)
    if w_single <= max_width_pt:
        return text

    words = text.split()
    if len(words) <= 1:
        # Fallback for single long hyphenated/underscored token (e.g. Phalloidin-AF568)
        for sep in ('-', '_'):
            if sep in text:
                parts = text.split(sep)
                if len(parts) >= 2:
                    best_split = None
                    best_w = float('inf')
                    for idx in range(1, len(parts)):
                        l1 = sep.join(parts[:idx]) + sep
                        l2 = sep.join(parts[idx:])
                        w1, _ = _measure_text_pt(l1, fontsize_pt, fontweight=fontweight)
                        w2, _ = _measure_text_pt(l2, fontsize_pt, fontweight=fontweight)
                        if max(w1, w2) < best_w:
                            best_w = max(w1, w2)
                            best_split = f'{l1}\n{l2}'
                    if best_split is not None and best_w < w_single:
                        return best_split
        return text

    # Try balanced 2-line split first, then greedy multi-line wrap.
    best_two = None
    best_two_w = float('inf')
    for split_idx in range(1, len(words)):
        line1 = ' '.join(words[:split_idx])
        line2 = ' '.join(words[split_idx:])
        w1, _ = _measure_text_pt(line1, fontsize_pt, fontweight=fontweight)
        w2, _ = _measure_text_pt(line2, fontsize_pt, fontweight=fontweight)
        max_w = max(w1, w2)
        if max_w < best_two_w:
            best_two_w = max_w
            best_two = f'{line1} \n{line2}'
    if best_two is not None and best_two_w <= max_width_pt:
        return best_two

    lines = []
    cur = words[0]
    for word in words[1:]:
        cand = f'{cur} {word}'
        w_cand, _ = _measure_text_pt(cand, fontsize_pt, fontweight=fontweight)
        if w_cand <= max_width_pt:
            cur = cand
        else:
            lines.append(cur)
            cur = word
    lines.append(cur)
    return ' \n'.join(lines)


def _atomic_write_bytes(path: Path, data: bytes) -> None:
    path = Path(path)
    fd, tmp_name = tempfile.mkstemp(prefix='.tmp-', dir=str(path.parent))
    try:
        with os.fdopen(fd, 'wb') as stream:
            stream.write(data)
            stream.flush()
        os.replace(tmp_name, path)
    finally:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)


def _atomic_savefig(fig, path: Path, fmt: str, dpi: int) -> None:
    path = Path(path)
    fd, tmp_name = tempfile.mkstemp(prefix='.tmp-', suffix=f'.{fmt}', dir=str(path.parent))
    os.close(fd)
    try:
        fig.savefig(
            tmp_name,
            format=fmt,
            dpi=dpi,
            bbox_inches=None,
            facecolor='white',
            edgecolor='none',
        )
        os.replace(tmp_name, path)
    finally:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)


def load_figure_spec(input_dir: Path) -> tuple[float, list[dict]]:
    """Load and validate input figure.json."""
    spec_path = input_dir / 'figure.json'
    if not spec_path.is_file():
        raise FileNotFoundError(f'Missing figure.json in {input_dir}')
    raw = json.loads(spec_path.read_text(encoding='utf-8-sig'))
    if not isinstance(raw, dict):
        raise ValueError('figure.json must contain a JSON object')

    width_cm = float(_ci_get(raw, 'width_cm', 'width'))
    if width_cm <= 0:
        raise ValueError(f'Invalid width_cm: {width_cm}')

    raw_samples = _ci_get(raw, 'samples')
    if not isinstance(raw_samples, list) or not raw_samples:
        raise ValueError('figure.json must contain a non-empty samples list')

    samples = []
    for idx, item in enumerate(raw_samples):
        if not isinstance(item, dict):
            raise ValueError(f'Sample entry {idx} in figure.json must be an object')
        name = str(_ci_get(item, 'name', default=f'Sample {idx + 1}')).strip()
        fname = _ci_get(item, 'file')
        if not fname:
            raise ValueError(f'Sample {name!r} missing file path in figure.json')
        samples.append({'name': name, 'file': str(fname)})
    return width_cm, samples


def build_figure(input_dir: Path, output_dir: Path) -> dict:
    """Read inputs, render fluorescence figure, and write all 4 required deliverables."""
    _configure_matplotlib()

    input_dir = Path(input_dir)
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    width_cm, sample_specs = load_figure_spec(input_dir)
    loaded_samples = [
        read_tiff_sample(input_dir / spec['file'], spec['name'])
        for spec in sample_specs
    ]
    ordered_channels = align_and_sort_channels(loaded_samples)
    ranges = compute_shared_display_ranges(ordered_channels, loaded_samples)

    has_merge = len(ordered_channels) >= 2
    col_headers = [ch['name'] for ch in ordered_channels] + (['Merge'] if has_merge else [])
    col_gids = [f'chlabel-{k}' for k in range(1, len(ordered_channels) + 1)] + (['chlabel-merge'] if has_merge else [])
    n_cols = len(col_headers)
    n_rows = len(loaded_samples)

    fig_w_in = width_cm * INCH_PER_CM
    fig_w_pt = fig_w_in * PT_PER_INCH
    is_narrow = width_cm < 12.0

    # Typography sizes strictly within [6.0, 8.0] pt.
    base_name_pt = 6.5 if is_narrow else 7.5
    base_header_pt = 6.5 if is_narrow else 7.5
    base_scale_pt = 6.2 if is_narrow else 6.8

    # Physical spacing (in points -> exact control at publication dimensions).
    margin_left_pt = 4.0
    margin_right_pt = 4.0
    margin_top_pt = 4.5
    margin_bottom_pt = 4.5
    row_label_gap_pt = 5.0 if is_narrow else 7.0
    header_gap_pt = 4.0 if is_narrow else 5.0
    col_gap_pt = 3.0 if (is_narrow and n_cols >= 4) else (3.5 if is_narrow else 4.5)
    row_gap_pt = 3.5 if is_narrow else 5.0

    # 1. Fit sample row labels on the left margin without squeezing image columns excessively.
    max_allowed_name_w_pt = 0.24 * fig_w_pt
    name_pt = base_name_pt
    sample_display_names = [s['name'] for s in loaded_samples]
    measured_names = [_measure_text_pt(nm, name_pt) for nm in sample_display_names]
    max_name_w_pt = max(w for w, _ in measured_names)

    if max_name_w_pt > max_allowed_name_w_pt and name_pt > 6.0:
        name_pt = 6.0
        measured_names = [_measure_text_pt(nm, name_pt) for nm in sample_display_names]
        max_name_w_pt = max(w for w, _ in measured_names)

    if max_name_w_pt > max_allowed_name_w_pt:
        sample_display_names = [
            _wrap_text_to_width(nm, name_pt, max_allowed_name_w_pt)
            for nm in sample_display_names
        ]
        measured_names = [_measure_text_pt(nm, name_pt) for nm in sample_display_names]
        max_name_w_pt = max(w for w, _ in measured_names)

    # Ensure adequate left padding so text never touches x=0.
    left_margin_pt = margin_left_pt + max_name_w_pt + 2.0 + row_label_gap_pt
    grid_w_pt = fig_w_pt - left_margin_pt - margin_right_pt
    if grid_w_pt <= 0:
        raise ValueError(f'Figure width {width_cm} cm too small for sample labels')
    col_w_pt = (grid_w_pt - (n_cols - 1) * col_gap_pt) / float(n_cols)

    # 2. Fit column header labels cleanly inside each column width (no overlap).
    header_pt = base_header_pt
    max_hdr_target_pt = col_w_pt * 0.96
    display_headers = list(col_headers)
    max_hdr_w_pt = max(_measure_text_pt(h, header_pt)[0] for h in display_headers)

    if max_hdr_w_pt > max_hdr_target_pt:
        for cand_pt in (6.5, 6.0):
            if cand_pt < header_pt:
                w_cand = max(_measure_text_pt(h, cand_pt)[0] for h in display_headers)
                header_pt = cand_pt
                max_hdr_w_pt = w_cand
                if max_hdr_w_pt <= max_hdr_target_pt:
                    break

    if max_hdr_w_pt > max_hdr_target_pt:
        display_headers = [
            _wrap_text_to_width(h, header_pt, max_hdr_target_pt)
            for h in display_headers
        ]

    measured_headers = [_measure_text_pt(h, header_pt) for h in display_headers]
    header_h_pt = max(h for _, h in measured_headers) + 2.0

    # 3. Compute exact physical tile dimensions per row preserving native aspect ratio (< 0.001% error).
    max_tile_h_pt = 260.0  # ~9.2 cm cap only affects very wide single-column extreme portrait tiles
    row_geoms = []
    for sample, (_, name_h_pt) in zip(loaded_samples, measured_names):
        h_px, w_px = sample['shape_yx']
        aspect_hw = float(h_px) / float(w_px)
        tile_w_pt = col_w_pt
        tile_h_pt = col_w_pt * aspect_hw
        if tile_h_pt > max_tile_h_pt:
            tile_h_pt = max_tile_h_pt
            tile_w_pt = tile_h_pt / aspect_hw
        row_h_pt = max(tile_h_pt, name_h_pt + 2.0)
        row_geoms.append({
            'h_px': h_px,
            'w_px': w_px,
            'tile_w_pt': tile_w_pt,
            'tile_h_pt': tile_h_pt,
            'row_h_pt': row_h_pt,
        })

    fig_h_pt = (
        margin_top_pt
        + header_h_pt
        + header_gap_pt
        + sum(rg['row_h_pt'] for rg in row_geoms)
        + (n_rows - 1) * row_gap_pt
        + margin_bottom_pt
    )
    fig_h_in = fig_h_pt / PT_PER_INCH

    # 4. Create figure and place all image panels, labels, and calibrated scale bars.
    fig = plt.figure(figsize=(fig_w_in, fig_h_in), dpi=EXPORT_DPI, facecolor='white')

    # Column header centers
    col_lefts_pt = [left_margin_pt + c * (col_w_pt + col_gap_pt) for c in range(n_cols)]
    header_y_bottom_pt = fig_h_pt - margin_top_pt - header_h_pt + 1.0
    for c_idx, (hdr_text, gid) in enumerate(zip(display_headers, col_gids)):
        cx_pt = col_lefts_pt[c_idx] + col_w_pt / 2.0
        fig.text(
            cx_pt / fig_w_pt,
            header_y_bottom_pt / fig_h_pt,
            hdr_text,
            fontsize=header_pt,
            color='#000000',
            ha='center',
            va='bottom',
            linespacing=1.08,
            gid=gid,
        )

    # Rows from top to bottom
    cursor_top_pt = fig_h_pt - margin_top_pt - header_h_pt - header_gap_pt
    for r_idx, (sample, rg, disp_name) in enumerate(zip(loaded_samples, row_geoms, sample_display_names)):
        i_num = r_idx + 1
        row_h_pt = rg['row_h_pt']
        tile_w_pt = rg['tile_w_pt']
        tile_h_pt = rg['tile_h_pt']
        h_px = rg['h_px']
        w_px = rg['w_px']

        row_bottom_pt = cursor_top_pt - row_h_pt
        tile_bottom_pt = row_bottom_pt + (row_h_pt - tile_h_pt) / 2.0
        row_center_y_pt = tile_bottom_pt + tile_h_pt / 2.0

        # Sample row label (gid='name-<i>')
        label_right_x_pt = left_margin_pt - row_label_gap_pt
        fig.text(
            label_right_x_pt / fig_w_pt,
            row_center_y_pt / fig_h_pt,
            disp_name,
            fontsize=name_pt,
            color='#000000',
            ha='right',
            va='center',
            linespacing=1.08,
            gid=f'name-{i_num}',
        )

        # Build tile RGB arrays for each column in this row
        row_tiles = []
        for k_idx, ch in enumerate(ordered_channels, start=1):
            raw_arr = get_sample_channel_array(sample, ch)
            dmin, dmax = ranges[ch['name']]
            rgb_u8 = render_grayscale_rgb_u8(raw_arr, dmin, dmax)
            row_tiles.append((f'img-{i_num}-{k_idx}', rgb_u8))

        if has_merge:
            merge_u8 = render_merge_rgb_u8(sample, ordered_channels, ranges)
            row_tiles.append((f'merge-{i_num}', merge_u8))

        scale_tile_col = len(row_tiles) - 1  # rightmost tile (merge-i if K>=2, else img-i-1)

        for c_idx, (tile_gid, rgb_u8) in enumerate(row_tiles):
            tile_left_pt = col_lefts_pt[c_idx] + (col_w_pt - tile_w_pt) / 2.0
            ax = fig.add_axes([
                tile_left_pt / fig_w_pt,
                tile_bottom_pt / fig_h_pt,
                tile_w_pt / fig_w_pt,
                tile_h_pt / fig_h_pt,
            ])
            ax.set_axis_off()
            im = ax.imshow(
                rgb_u8,
                origin='upper',
                aspect='equal',
                interpolation='none',
                extent=(0.0, float(w_px), float(h_px), 0.0),
                gid=tile_gid,
            )
            im.set_resample(False)
            ax.set_xlim(0.0, float(w_px))
            ax.set_ylim(float(h_px), 0.0)

            if c_idx == scale_tile_col:
                _draw_scale_bar(
                    ax=ax,
                    sample_idx=i_num,
                    w_px=w_px,
                    h_px=h_px,
                    pixel_size_um=sample['pixel_size_um'],
                    tile_w_pt=tile_w_pt,
                    tile_h_pt=tile_h_pt,
                    base_scale_pt=base_scale_pt,
                )

        cursor_top_pt = row_bottom_pt - row_gap_pt

    # 5. Export SVG, PDF, PNG (300 dpi) and exact figure_info.json atomically.
    try:
        _atomic_savefig(fig, output_dir / 'figure.svg', fmt='svg', dpi=EXPORT_DPI)
        _atomic_savefig(fig, output_dir / 'figure.pdf', fmt='pdf', dpi=EXPORT_DPI)
        _atomic_savefig(fig, output_dir / 'figure.png', fmt='png', dpi=EXPORT_DPI)
    finally:
        plt.close(fig)

    figure_info = {
        'samples': [
            {
                'name': sample['name'],
                'pixel_size_um': sample['pixel_size_um'],
                'bit_depth': sample['bit_depth'],
                'channels': [
                    {
                        'name': ch['name'],
                        'display_min': ranges[ch['name']][0],
                        'display_max': ranges[ch['name']][1],
                    }
                    for ch in ordered_channels
                ],
            }
            for sample in loaded_samples
        ]
    }
    info_bytes = (json.dumps(figure_info, ensure_ascii=False, indent=2) + '\n').encode('utf-8')
    _atomic_write_bytes(output_dir / 'figure_info.json', info_bytes)
    return figure_info


def _draw_scale_bar(
    ax,
    sample_idx: int,
    w_px: int,
    h_px: int,
    pixel_size_um: float,
    tile_w_pt: float,
    tile_h_pt: float,
    base_scale_pt: float,
) -> None:
    """Draw a stroke-free exact-length Rectangle scale bar and bounded label inside tile."""
    _, length_px, label_text = choose_scale_bar(w_px, pixel_size_um)

    # Conversion between data pixels and physical points on this tile (exact isotropic scale).
    px_per_pt = float(w_px) / float(tile_w_pt)

    # Padding inside tile edges in physical points.
    pad_pt = min(4.0, max(1.5, 0.05 * min(tile_w_pt, tile_h_pt)))
    pad_x_px = pad_pt * px_per_pt
    pad_y_px = pad_pt * px_per_pt

    # Bar thickness: crisp physical height, zero stroke so visible width == length_px exactly.
    bar_h_pt = min(2.0 if tile_w_pt >= 70.0 else 1.5, max(1.0, 0.08 * tile_h_pt))
    bar_h_px = bar_h_pt * px_per_pt

    x1 = float(w_px) - pad_x_px
    x0 = x1 - length_px
    if x0 < pad_x_px:
        # Center horizontally if very tight padding
        x0 = (float(w_px) - length_px) / 2.0
        x1 = x0 + length_px

    y1 = float(h_px) - pad_y_px
    y0 = y1 - bar_h_px

    rect = Rectangle(
        (x0, y0),
        length_px,
        bar_h_px,
        facecolor='#ffffff',
        edgecolor='none',
        linewidth=0.0,
        antialiased=False,
        zorder=10,
        gid=f'scalebar-{sample_idx}',
    )
    ax.add_patch(rect)

    # Choose scale-label font strictly within [6.0, 8.0] pt so it fits comfortably inside the tile.
    scale_pt = base_scale_pt
    tw_pt, th_pt = _measure_text_pt(label_text, scale_pt)
    if (tw_pt > tile_w_pt - 2.0 * pad_pt or th_pt + bar_h_pt + 2.0 * pad_pt + 1.5 > tile_h_pt) and scale_pt > 6.0:
        scale_pt = 6.0
        tw_pt, th_pt = _measure_text_pt(label_text, scale_pt)

    tw_px = tw_pt * px_per_pt
    th_px = th_pt * px_per_pt
    gap_pt = 1.8 if tile_h_pt >= 24.0 else 1.0
    gap_px = gap_pt * px_per_pt

    # Preferred placement: directly above the scale bar, clamped strictly inside tile bounds.
    label_y_bottom = y0 - gap_px
    if label_y_bottom - th_px >= pad_y_px:
        x_center = x0 + length_px / 2.0
        half_tw = tw_px / 2.0
        min_cx = pad_x_px + half_tw
        max_cx = float(w_px) - pad_x_px - half_tw
        if min_cx <= max_cx:
            x_center = max(min_cx, min(max_cx, x_center))
        else:
            x_center = float(w_px) / 2.0
        ax.text(
            x_center,
            label_y_bottom,
            label_text,
            color='#ffffff',
            fontsize=scale_pt,
            ha='center',
            va='bottom',
            zorder=11,
            gid=f'scalelabel-{sample_idx}',
        )
    else:
        # Ultra-thin landscape tile fallback: place label inline to the left of the scale bar.
        x_right = x0 - gap_px
        y_mid = max(pad_y_px + th_px / 2.0, min(float(h_px) - pad_y_px - th_px / 2.0, y0 + bar_h_px / 2.0))
        if x_right - tw_px >= pad_x_px:
            ax.text(
                x_right,
                y_mid,
                label_text,
                color='#ffffff',
                fontsize=scale_pt,
                ha='right',
                va='center',
                zorder=11,
                gid=f'scalelabel-{sample_idx}',
            )
        else:
            ax.text(
                pad_x_px,
                y_mid,
                label_text,
                color='#ffffff',
                fontsize=scale_pt,
                ha='left',
                va='center',
                zorder=11,
                gid=f'scalelabel-{sample_idx}',
            )


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description='Assemble publication-grade fluorescence microscopy figure panels and scale bars.'
    )
    parser.add_argument('input_dir', help='Directory containing figure.json, TIFFs, and metadata')
    parser.add_argument('output_dir', help='Directory to write figure.svg, figure.pdf, figure.png, figure_info.json')
    args = parser.parse_args(argv)
    build_figure(Path(args.input_dir), Path(args.output_dir))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
