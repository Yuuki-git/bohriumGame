#!/usr/bin/env python3
"""Comprehensive synthetic test suite for S01 XRD v2 self-check and repair CLI.

Tests ALL official v2 defect classes, double-column side-by-side & single-column
stacked layouts, Matplotlib mathtext out-of-order subscripts, chemical formula edge
cases, PNG resolution/width/stale checks, strict preservation proofs, and zero
false positives (idempotency & clean figures).
"""
from __future__ import annotations

import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import warnings
from pathlib import Path

sys.dont_write_bytecode = True
warnings.simplefilter("ignore")

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import numpy as np
from lxml import etree
from PIL import Image
import pymupdf

from _xrd_chem import expected_subscript_flags, extract_group_text_info, format_formula_display
from _xrd_layout import LayoutEngine
from fix_figure import parse_png_metadata, run_repair


SVG2PNG_CODE = '''"""svg2png.py <in.svg> <out.png> [dpi=600]"""
import sys, warnings
warnings.simplefilter("ignore")
import pymupdf
src, dst = sys.argv[1], sys.argv[2]
dpi = int(sys.argv[3]) if len(sys.argv) > 3 else 600
data = open(src, encoding="utf-8").read().replace("<svg ", '<svg stroke-linejoin="round" ', 1)
pm = pymupdf.open(stream=data.encode("utf-8"), filetype="svg")[0].get_pixmap(dpi=dpi, alpha=False)
pm.set_dpi(dpi, dpi)
pm.save(dst)
'''


def _lorentz_spectrum(tt: np.ndarray, peaks: list[tuple[float, float, float]], base: float = 100.0) -> np.ndarray:
    y = np.full_like(tt, base, dtype=float)
    for pos, height, gamma in peaks:
        y += height / (1.0 + ((tt - pos) / gamma) ** 2)
    return y


def _render_svg_png(svg_text: str, out_png: Path, dpi: int = 600, strip_phys: bool = False, override_dpi: int | None = None) -> None:
    s = svg_text.replace("<svg ", '<svg stroke-linejoin="round" ', 1)
    pm = pymupdf.open(stream=s.encode("utf-8"), filetype="svg")[0].get_pixmap(dpi=dpi, alpha=False)
    if strip_phys:
        im = Image.frombytes("RGB", (pm.width, pm.height), pm.samples)
        im.save(out_png, format="PNG")
    else:
        tag_dpi = override_dpi if override_dpi is not None else dpi
        pm.set_dpi(tag_dpi, tag_dpi)
        pm.save(str(out_png))


def _make_mathtext_group(gid: str, text: str, sub_flags: list[bool], x_anchor: float, y_base: float, anchor: str, fs: float, fill: str | None) -> str:
    """Emit Matplotlib-style OUT-OF-ORDER mathtext <g><text><tspan x y>...</tspan></text></g>."""
    sub_fs = round(fs * 0.7, 2)
    # Approximate widths then place normal chars first and subscript chars last (just like Matplotlib!)
    char_w = {True: sub_fs * 0.56, False: fs * 0.56}
    xs = []
    cx = 0.0
    for ch, is_s in zip(text, sub_flags):
        xs.append(cx)
        w = (fs * 0.28 if ch == " " else (fs * 0.28 if ch in "iIl.1" else char_w[is_s]))
        cx += w
    total_w = cx
    if anchor == "end":
        tx = x_anchor - total_w
    elif anchor == "middle":
        tx = x_anchor - 0.5 * total_w
    else:
        tx = x_anchor
    fill_attr = f"; fill: {fill}" if fill else ""
    g_fill = f' style="fill: {fill}"' if fill else ""
    normal_spans = []
    sub_spans = []
    for ch, is_s, lx in zip(text, sub_flags, xs):
        ch_esc = "\xa0" if ch == " " else ch.replace("&", "&amp;").replace("<", "&lt;")
        if is_s:
            sub_spans.append(
                f'      <tspan x="{lx:.4f}" y="0.15" style="font-size: {sub_fs:g}px; font-family: \'Arial\'{fill_attr}">{ch_esc}</tspan>'
            )
        else:
            normal_spans.append(
                f'      <tspan x="{lx:.4f}" y="-0.90" style="font-size: {fs:g}px; font-family: \'Arial\'{fill_attr}">{ch_esc}</tspan>'
            )
    # Put normal spans FIRST and sub spans LAST — exact Matplotlib mathtext order!
    return (
        f'   <g id="{gid}">\n'
        f'    <g{g_fill} transform="translate({tx:.4f} {y_base + 0.90:.4f})">\n'
        f'     <text>\n'
        + "\n".join(normal_spans + sub_spans)
        + "\n     </text>\n    </g>\n   </g>"
    )


def build_synthetic_package(
    pkg_dir: Path,
    column: str = "single",
    side_by_side: bool = False,
    samples_spec: list[dict] | None = None,
    use_mathtext_subscripts: bool = True,
    png_dpi: int = 600,
    png_strip_phys: bool = False,
    png_override_dpi: int | None = None,
    include_tool: bool = True,
) -> tuple[dict, str]:
    """Generate a complete clean Matplotlib-format XRD package (single or double column)."""
    pkg_dir.mkdir(parents=True, exist_ok=True)
    width_cm = 17.1 if column == "double" else 8.3
    W = width_cm / 2.54 * 72.0
    if side_by_side:
        H = 195.0
        ax_a = (18.0, 14.0, W * 0.55, 165.0)
        ax_b = (W * 0.62, 14.0, W - 6.0, 165.0)
    else:
        H = 365.9
        ax_a = (16.0, 14.0, W - 6.0, 177.5)
        ax_b = (16.0, 217.5, W - 6.0, 339.9)

    xr_a = [20.0, 70.0]
    xr_b = [28.5, 32.5]
    tt_a = np.linspace(20.0, 70.0, 501)

    if samples_spec is None:
        samples_spec = [
            {
                "name": "LiNi0.5Mn1.5O4",
                "color": "#2ca02c",
                "peaks": [30.52, 51.06],
                "peak_defs": [(30.52, 8000, 0.25), (35.4, 2000, 0.25), (51.06, 3000, 0.3)],
            },
            {
                "name": "CoS1.097",
                "color": "#d62728",
                "peaks": [30.60, 51.09],
                "peak_defs": [(30.60, 7000, 0.28), (35.5, 1800, 0.28), (51.09, 2600, 0.3)],
            },
            {
                "name": "ar-air",
                "color": "#1f77b4",
                "peaks": [30.59, 51.03],
                "peak_defs": [(30.59, 9000, 0.22), (35.45, 2200, 0.25), (51.03, 3200, 0.25)],
                "card": {
                    "name": "In2O3 PDF#71-2194",
                    "two_theta": [21.5, 30.585, 35.46, 51.03, 60.67],
                    "intensity": [15.0, 100.0, 30.0, 35.0, 25.0],
                },
            },
        ]

    all_names = [s["name"] for s in samples_spec]
    data_samples = []
    for s in samples_spec:
        inten = _lorentz_spectrum(tt_a, s["peak_defs"])
        rec = {
            "name": s["name"],
            "two_theta": [round(float(v), 4) for v in tt_a],
            "intensity": [round(float(v), 2) for v in inten],
            "peaks": s["peaks"],
        }
        if "card" in s:
            rec["card"] = s["card"]
        data_samples.append(rec)

    data = {
        "column": column,
        "width_cm": width_cm,
        "panels": {"a": {"x_range": xr_a}, "b": {"x_range": xr_b}},
        "samples": data_samples,
    }
    (pkg_dir / "data.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

    # Coordinate maps
    ax0, ay0, ax1, ay1 = ax_a
    bx0, by0, bx1, by1 = ax_b
    sa_x = (ax1 - ax0) / (xr_a[1] - xr_a[0])
    ia_x = ax0 - sa_x * xr_a[0]
    sb_x = (bx1 - bx0) / (xr_b[1] - xr_b[0])
    ib_x = bx0 - sb_x * xr_b[0]

    n_s = len(samples_spec)
    has_any_card = any("card" in s for s in samples_spec)
    stick_h = 26.0 if has_any_card else 0.0
    usable_h_a = (ay1 - ay0) - 20.0 - stick_h
    band_a = usable_h_a / max(1, n_s)
    curve_h_a = band_a * 0.72

    leg_reserve = max(34.0, 12.0 + n_s * 9.0)
    usable_h_b = (by1 - by0) - leg_reserve
    band_b = usable_h_b / max(1, n_s)
    curve_h_b = band_b * 0.72

    lines = [
        '<?xml version="1.0" encoding="utf-8" standalone="no"?>',
        '<!DOCTYPE svg PUBLIC "-//W3C//DTD SVG 1.1//EN" "http://www.w3.org/Graphics/SVG/1.1/DTD/svg11.dtd">',
        f'<svg xmlns:xlink="http://www.w3.org/1999/xlink" width="{W:.6f}pt" height="{H:.6f}pt" viewBox="0 0 {W:.6f} {H:.6f}" xmlns="http://www.w3.org/2000/svg" version="1.1">',
        ' <defs>',
        '  <style type="text/css">*{stroke-linejoin: round; stroke-linecap: butt}</style>',
        f'  <clipPath id="clip_a"><rect x="{ax0:.4f}" y="{ay0:.4f}" width="{ax1-ax0:.4f}" height="{ay1-ay0:.4f}"/></clipPath>',
        f'  <clipPath id="clip_b"><rect x="{bx0:.4f}" y="{by0:.4f}" width="{bx1-bx0:.4f}" height="{by1-by0:.4f}"/></clipPath>',
        '  <path id="tick_mark" d="M 0 0 L 0 3" style="stroke: #000000; stroke-width: 0.75"/>',
        ' </defs>',
        ' <g id="figure_1">',
        f'  <g id="patch_1"><path d="M 0 {H:.4f} L {W:.4f} {H:.4f} L {W:.4f} 0 L 0 0 z" style="fill: #ffffff"/></g>',
        '  <g id="axes_1">',
        f'   <g id="patch_2"><path d="M {ax0:.4f} {ay1:.4f} L {ax1:.4f} {ay1:.4f} L {ax1:.4f} {ay0:.4f} L {ax0:.4f} {ay0:.4f} z" style="fill: #ffffff"/></g>',
    ]

    # Panel a xticks
    ticks_a = [20, 30, 40, 50, 60, 70]
    lines.append('   <g id="matplotlib.axis_1">')
    for k, tv in enumerate(ticks_a, 1):
        tx = sa_x * tv + ia_x
        lines.append(f'    <g id="xtick_{k}">')
        lines.append(f'     <g id="line2d_{k}"><use xlink:href="#tick_mark" x="{tx:.6f}" y="{ay1:.4f}" style="stroke: #000000; stroke-width: 0.75"/></g>')
        lines.append(f'     <g id="xtick-a{k}"><text style="font-size: 7px; font-family: \'Arial\'; text-anchor: middle" x="{tx:.6f}" y="{ay1+11.5:.4f}" transform="rotate(-0 {tx:.6f} {ay1+11.5:.4f})">{tv}</text></g>')
        lines.append('    </g>')
    lines.append(f'    <g id="xlabel-a"><text style="font-size: 7px; font-family: \'Arial\'; text-anchor: middle" x="{0.5*(ax0+ax1):.4f}" y="{ay1+20.0:.4f}" transform="rotate(-0 {0.5*(ax0+ax1):.4f} {ay1+20.0:.4f})">2θ (°)</text></g>')
    lines.append('   </g>')
    lines.append(f'   <g id="ylabel-a"><text style="font-size: 7px; font-family: \'Arial\'; text-anchor: middle" x="{ax0-5.0:.4f}" y="{0.5*(ay0+ay1):.4f}" transform="rotate(-90 {ax0-5.0:.4f} {0.5*(ay0+ay1):.4f})">Intensity (a.u.)</text></g>')

    # Panel a curves, sticks, names, plabels, cards
    for idx, (s, drec) in enumerate(zip(samples_spec, data_samples), 1):
        col = s["color"]
        inten = np.asarray(drec["intensity"], dtype=float)
        inorm = (inten - inten.min()) / max(1e-9, inten.max() - inten.min())
        y_base = ay0 + 18.0 + (idx - 1) * band_a + curve_h_a
        ys = y_base - inorm * curve_h_a
        xs = sa_x * tt_a + ia_x
        d_str = f"M {xs[0]:.4f} {ys[0]:.4f} " + " ".join(f"L {x:.4f} {y:.4f}" for x, y in zip(xs[1:], ys[1:]))
        lines.append(f'   <g id="curve-a{idx}"><path d="{d_str}" clip-path="url(#clip_a)" style="fill: none; stroke: {col}; stroke-width: 0.75; stroke-linecap: square"/></g>')

        if "card" in s:
            c = s["card"]
            s_bot = ay1 - 4.0
            s_max_h = 18.0
            c_int = np.asarray(c["intensity"], dtype=float)
            c_max = max(1e-9, float(c_int.max()))
            st_paths = []
            for ct, ci in zip(c["two_theta"], c["intensity"]):
                sx = sa_x * ct + ia_x
                sy_top = s_bot - (ci / c_max) * s_max_h
                st_paths.append(f'<path d="M {sx:.4f} {s_bot:.4f} L {sx:.4f} {sy_top:.4f}" clip-path="url(#clip_a)" style="fill: none; stroke: {col}; stroke-width: 0.75"/>')
            lines.append(f'   <g id="sticks-{idx}">' + "".join(st_paths) + '</g>')

        # Sample name right-aligned above right end of curve
        name_y = float(ys[-40:].min()) - 2.6
        name_x = ax1 - 2.2
        flags_n = expected_subscript_flags(s["name"], all_names)
        if use_mathtext_subscripts and any(flags_n):
            lines.append(_make_mathtext_group(f"name-{idx}", s["name"], flags_n, name_x, name_y, "end", 7.0, col))
        else:
            lines.append(f'   <g id="name-{idx}"><text style="font-size: 7px; font-family: \'Arial\'; text-anchor: end; fill: {col}" x="{name_x:.4f}" y="{name_y:.4f}" transform="rotate(-0 {name_x:.4f} {name_y:.4f})">{s["name"]}</text></g>')

        # Peak labels
        for j, pk in enumerate(s["peaks"], 1):
            px = sa_x * pk + ia_x
            win = np.abs(tt_a - pk) <= 0.4
            ptop_y = float(ys[win].min())
            py = ptop_y - 1.6
            lines.append(f'   <g id="plabel-{idx}-{j}"><text style="font-size: 7px; font-family: \'Arial\'; text-anchor: middle" x="{px:.4f}" y="{py:.4f}" transform="rotate(-0 {px:.4f} {py:.4f})">{pk:.1f}</text></g>')

        if "card" in s:
            cname = s["card"]["name"]
            card_y = ay1 - 24.5
            card_x = ax0 + 2.2
            flags_c = expected_subscript_flags(cname, all_names)
            if use_mathtext_subscripts and any(flags_c):
                lines.append(_make_mathtext_group(f"card-{idx}", cname, flags_c, card_x, card_y, "start", 7.0, col))
            else:
                lines.append(f'   <g id="card-{idx}"><text style="font-size: 7px; font-family: \'Arial\'; text-anchor: start; fill: {col}" x="{card_x:.4f}" y="{card_y:.4f}" transform="rotate(-0 {card_x:.4f} {card_y:.4f})">{cname}</text></g>')

    # Panel a spines
    lines.append(f'   <g id="patch_3"><path d="M {ax0:.4f} {ay1:.4f} L {ax0:.4f} {ay0:.4f}" style="fill: none; stroke: #000000; stroke-width: 0.75"/></g>')
    lines.append(f'   <g id="patch_4"><path d="M {ax1:.4f} {ay1:.4f} L {ax1:.4f} {ay0:.4f}" style="fill: none; stroke: #000000; stroke-width: 0.75"/></g>')
    lines.append(f'   <g id="patch_5"><path d="M {ax0:.4f} {ay1:.4f} L {ax1:.4f} {ay1:.4f}" style="fill: none; stroke: #000000; stroke-width: 0.75"/></g>')
    lines.append(f'   <g id="patch_6"><path d="M {ax0:.4f} {ay0:.4f} L {ax1:.4f} {ay0:.4f}" style="fill: none; stroke: #000000; stroke-width: 0.75"/></g>')
    lines.append('  </g>')

    # Panel b
    lines.append('  <g id="axes_2">')
    lines.append(f'   <g id="patch_7"><path d="M {bx0:.4f} {by1:.4f} L {bx1:.4f} {by1:.4f} L {bx1:.4f} {by0:.4f} L {bx0:.4f} {by0:.4f} z" style="fill: #ffffff"/></g>')
    ticks_b = [29, 30, 31, 32]
    lines.append('   <g id="matplotlib.axis_3">')
    for k, tv in enumerate(ticks_b, 1):
        tx = sb_x * tv + ib_x
        lines.append(f'    <g id="xtick_{k+10}">')
        lines.append(f'     <g id="line2d_{k+10}"><use xlink:href="#tick_mark" x="{tx:.6f}" y="{by1:.4f}" style="stroke: #000000; stroke-width: 0.75"/></g>')
        lines.append(f'     <g id="xtick-b{k}"><text style="font-size: 7px; font-family: \'Arial\'; text-anchor: middle" x="{tx:.6f}" y="{by1+11.5:.4f}" transform="rotate(-0 {tx:.6f} {by1+11.5:.4f})">{tv}</text></g>')
        lines.append('    </g>')
    lines.append(f'    <g id="xlabel-b"><text style="font-size: 7px; font-family: \'Arial\'; text-anchor: middle" x="{0.5*(bx0+bx1):.4f}" y="{by1+20.0:.4f}" transform="rotate(-0 {0.5*(bx0+bx1):.4f} {by1+20.0:.4f})">2θ (°)</text></g>')
    lines.append('   </g>')
    lines.append(f'   <g id="ylabel-b"><text style="font-size: 7px; font-family: \'Arial\'; text-anchor: middle" x="{bx0-5.0:.4f}" y="{0.5*(by0+by1):.4f}" transform="rotate(-90 {bx0-5.0:.4f} {0.5*(by0+by1):.4f})">Intensity (a.u.)</text></g>')

    mask_b = (tt_a >= xr_b[0]) & (tt_a <= xr_b[1])
    tt_b = tt_a[mask_b]
    for idx, (s, drec) in enumerate(zip(samples_spec, data_samples), 1):
        col = s["color"]
        inten_b = np.asarray(drec["intensity"], dtype=float)[mask_b]
        inorm = (inten_b - inten_b.min()) / max(1e-9, inten_b.max() - inten_b.min())
        y_base = by0 + leg_reserve + (idx - 1) * band_b + curve_h_b
        ys = y_base - inorm * curve_h_b
        xs = sb_x * tt_b + ib_x
        d_str = f"M {xs[0]:.4f} {ys[0]:.4f} " + " ".join(f"L {x:.4f} {y:.4f}" for x, y in zip(xs[1:], ys[1:]))
        lines.append(f'   <g id="curve-b{idx}"><path d="{d_str}" clip-path="url(#clip_b)" style="fill: none; stroke: {col}; stroke-width: 0.75; stroke-linecap: square"/></g>')

    lines.append('   <g id="legend_1">')
    for idx, s in enumerate(samples_spec, 1):
        ly = by0 + 8.5 + (idx - 1) * 9.0
        col = s["color"]
        lines.append(f'    <g id="leghandle-{idx}"><path d="M {bx0+5.0:.4f} {ly:.4f} L {bx0+16.0:.4f} {ly:.4f}" style="fill: none; stroke: {col}; stroke-width: 0.75; stroke-linecap: square"/></g>')
        flags_n = expected_subscript_flags(s["name"], all_names)
        if use_mathtext_subscripts and any(flags_n):
            lines.append(_make_mathtext_group(f"legend-{idx}", s["name"], flags_n, bx0 + 21.6, ly + 2.45, "start", 7.0, None))
        else:
            lines.append(f'    <g id="legend-{idx}"><text style="font-size: 7px; font-family: \'Arial\'; text-anchor: start" x="{bx0+21.6:.4f}" y="{ly+2.45:.4f}" transform="rotate(-0 {bx0+21.6:.4f} {ly+2.45:.4f})">{s["name"]}</text></g>')
    lines.append('   </g>')

    lines.append(f'   <g id="patch_8"><path d="M {bx0:.4f} {by1:.4f} L {bx0:.4f} {by0:.4f}" style="fill: none; stroke: #000000; stroke-width: 0.75"/></g>')
    lines.append(f'   <g id="patch_9"><path d="M {bx1:.4f} {by1:.4f} L {bx1:.4f} {by0:.4f}" style="fill: none; stroke: #000000; stroke-width: 0.75"/></g>')
    lines.append(f'   <g id="patch_10"><path d="M {bx0:.4f} {by1:.4f} L {bx1:.4f} {by1:.4f}" style="fill: none; stroke: #000000; stroke-width: 0.75"/></g>')
    lines.append(f'   <g id="patch_11"><path d="M {bx0:.4f} {by0:.4f} L {bx1:.4f} {by0:.4f}" style="fill: none; stroke: #000000; stroke-width: 0.75"/></g>')
    lines.append('  </g>')

    # Panel labels (clean 8pt inside 6-8pt!)
    lines.append(f'  <g id="panel-a"><text style="font-size: 8px; font-family: \'Arial\'; text-anchor: start" x="{ax0-14.0:.4f}" y="{ay0-4.0:.4f}" transform="rotate(-0 {ax0-14.0:.4f} {ay0-4.0:.4f})">(a)</text></g>')
    lines.append(f'  <g id="panel-b"><text style="font-size: 8px; font-family: \'Arial\'; text-anchor: start" x="{bx0-14.0:.4f}" y="{by0-4.0:.4f}" transform="rotate(-0 {bx0-14.0:.4f} {by0-4.0:.4f})">(b)</text></g>')
    lines.append(' </g>')
    lines.append('</svg>')

    svg_text = "\n".join(lines) + "\n"
    (pkg_dir / "figure.svg").write_text(svg_text, encoding="utf-8")
    _render_svg_png(svg_text, pkg_dir / "figure.png", dpi=png_dpi, strip_phys=png_strip_phys, override_dpi=png_override_dpi)
    if include_tool:
        (pkg_dir / "tools").mkdir(exist_ok=True)
        (pkg_dir / "tools" / "svg2png.py").write_text(SVG2PNG_CODE, encoding="utf-8")
    return data, svg_text


def _assert_idempotent(repaired_dir: Path, src_pkg: Path, dpi: int = 300) -> None:
    """Running fix_figure.py a second time on repaired outputs MUST yield issues == []."""
    with tempfile.TemporaryDirectory() as tmp2:
        p2_in = Path(tmp2) / "in2"
        p2_out = Path(tmp2) / "out2"
        p2_in.mkdir()
        shutil.copy2(repaired_dir / "figure.svg", p2_in / "figure.svg")
        shutil.copy2(repaired_dir / "figure.png", p2_in / "figure.png")
        shutil.copy2(src_pkg / "data.json", p2_in / "data.json")
        issues2 = run_repair(p2_in, p2_out, dpi=dpi)
        assert issues2 == [], f"Idempotency failed! Second pass reported residual/false issues: {issues2}"


class TestChemSubscripts(unittest.TestCase):
    def _disp(self, text: str, all_names: list[str] | None = None) -> str:
        return format_formula_display(text, expected_subscript_flags(text, all_names))

    def test_formulas_and_decimals(self):
        self.assertEqual(self._disp("In2O3"), "In₂O₃")
        self.assertEqual(self._disp("Co9S8"), "Co₉S₈")
        self.assertEqual(self._disp("CoS1.097"), "CoS₁.₀₉₇")
        self.assertEqual(self._disp("LiNi0.5Mn1.5O4"), "LiNi₀.₅Mn₁.₅O₄")
        self.assertEqual(self._disp("Li1.2Ni0.13Co0.13Mn0.54O2"), "Li₁.₂Ni₀.₁₃Co₀.₁₃Mn₀.₅₄O₂")
        self.assertEqual(self._disp("(NH4)2SO4"), "(NH₄)₂SO₄")
        self.assertEqual(self._disp("Na3V2(PO4)3"), "Na₃V₂(PO₄)₃")
        self.assertEqual(self._disp("Ca10(PO4)6(OH)2"), "Ca₁₀(PO₄)₆(OH)₂")
        self.assertEqual(self._disp("Pb(Zr0.52Ti0.48)O3"), "Pb(Zr₀.₅₂Ti₀.₄₈)O₃")
        self.assertEqual(self._disp("CuSO4·5H2O"), "CuSO₄·5H₂O")
        self.assertEqual(self._disp("g-C3N4"), "g-C₃N₄")
        self.assertEqual(self._disp("α-Fe2O3"), "α-Fe₂O₃")
        self.assertEqual(self._disp("1T-MoS2"), "1T-MoS₂")
        self.assertEqual(self._disp("TiO2/g-C3N4"), "TiO₂/g-C₃N₄")
        self.assertEqual(self._disp("Co9S8@C"), "Co₉S₈@C")
        self.assertEqual(self._disp("NiCo2O4-300°C"), "NiCo₂O₄-300°C")
        self.assertEqual(self._disp("10%Co9S8/C"), "10%Co₉S₈/C")
        self.assertEqual(self._disp("Co9S8_1"), "Co₉S₈_1")
        self.assertEqual(self._disp("Co9S8(400°C)"), "Co₉S₈(400°C)")
        self.assertEqual(self._disp("Ti3C2Tx"), "Ti₃C₂Tx")
        self.assertEqual(self._disp("La0.7Sr0.3MnO3-δ"), "La₀.₇Sr₀.₃MnO₃-δ")
        self.assertEqual(self._disp("MAPbI3"), "MAPbI₃")
        self.assertEqual(self._disp("FAPbI3"), "FAPbI₃")
        self.assertEqual(self._disp("Cu2-xS"), "Cu₂-xS")
        self.assertEqual(self._disp("Li1-xCoO2"), "Li₁-xCoO₂")
        self.assertEqual(self._disp("Fe-N4"), "Fe-N₄")
        self.assertEqual(self._disp("In2O3 JCPDS-71-2194"), "In₂O₃ JCPDS-71-2194")
        self.assertEqual(self._disp("Cu2ZnSn(S,Se)4"), "Cu₂ZnSn(S,Se)₄")
        self.assertEqual(self._disp("FA0.85MA0.15PbI3"), "FA₀.₈₅MA₀.₁₅PbI₃")
        self.assertEqual(self._disp("NC2", ["NC", "NC2", "NC5"]), "NC2")

    def test_cards_and_non_formulas_protected(self):
        self.assertEqual(self._disp("In2O3 PDF#71-2194"), "In₂O₃ PDF#71-2194")
        self.assertEqual(self._disp("In2O3-PDF#71-2194"), "In₂O₃-PDF#71-2194")
        self.assertEqual(self._disp("α-Fe2O3 (JCPDS 33-0664)"), "α-Fe₂O₃ (JCPDS 33-0664)")
        for non_f in (
            "Vac", "vac-air", "ar-air", "Sample 1", "Sample-2", "P25", "ZIF-8",
            "UiO-66", "SBA-15", "MCM-41", "NCM811", "NCA80", "PDF#71-2194",
            "JCPDS 00-071-2194", "300 °C", "5 wt%", "2h", "ZnO500",
        ):
            self.assertEqual(self._disp(non_f), non_f, f"False subscript on {non_f!r}")

    def test_sample_series_protection(self):
        series = ["N1", "N2", "N3", "S1", "S2", "NC1", "NC2"]
        for nm in series:
            self.assertEqual(self._disp(nm, series), nm)


class TestEndToEndV2(unittest.TestCase):
    def test_01_clean_figure_zero_false_positives(self):
        """A clean single-column figure with Matplotlib mathtext subscripts yields issues == []."""
        with tempfile.TemporaryDirectory() as tmp:
            pkg = Path(tmp) / "pkg"
            out = Path(tmp) / "out"
            build_synthetic_package(pkg, column="single", use_mathtext_subscripts=True, png_dpi=300, include_tool=False)
            issues = run_repair(pkg, out, dpi=300)
            self.assertEqual(issues, [], f"False positives on clean figure: {issues}")
            self.assertEqual(json.loads((out / "issues.json").read_text(encoding="utf-8")), [])
            meta = parse_png_metadata((out / "figure.png").read_bytes())
            self.assertGreaterEqual(meta["dpi_x"], 299.5)

    def test_02_names_subscripts_and_wrongly_subscripted_card_number(self):
        """Fix wrong sample name, missing decimal subscripts, AND card number wrongly subscripted."""
        with tempfile.TemporaryDirectory() as tmp:
            pkg = Path(tmp) / "pkg"
            out = Path(tmp) / "out"
            build_synthetic_package(pkg, column="single", use_mathtext_subscripts=False, png_dpi=300, include_tool=False)
            svg_p = pkg / "figure.svg"
            root = etree.fromstring(svg_p.read_bytes())
            by_id = {el.attrib["id"]: el for el in root.iter() if "id" in el.attrib}
            by_id["name-2"][0].text = "Co9S8"
            by_id["legend-2"][0].text = "Co9S8"
            card_g = by_id["card-3"]
            old_t = card_g[0]
            cx, cy = float(old_t.attrib["x"]), float(old_t.attrib["y"])
            bad_card = _make_mathtext_group(
                "card-3", "In2O3 PDF#71-2194",
                [False, False, True, False, True, False, False, False, False, False, True, True, False, False, False, False, False],
                cx, cy, "start", 7.0, "#1f77b4",
            )
            parent = card_g.getparent()
            idx = list(parent).index(card_g)
            parent.remove(card_g)
            parent.insert(idx, etree.fromstring(bad_card.replace("<g ", '<g xmlns="http://www.w3.org/2000/svg" ', 1)))
            svg_text = etree.tostring(root.getroottree(), encoding="utf-8", xml_declaration=True).decode("utf-8")
            svg_p.write_text(svg_text, encoding="utf-8")
            _render_svg_png(svg_text, pkg / "figure.png", dpi=300)

            issues = run_repair(pkg, out, dpi=300)
            elems = {i["element"] for i in issues}
            self.assertEqual(elems, {"name-1", "legend-1", "name-2", "legend-2", "card-3"})
            _assert_idempotent(out, pkg)

    def test_03_color_consistency_all_roles(self):
        """Fix swapped leghandle colors, wrong curve-b3 color, wrong card-3 & sticks-3 color without moving curves."""
        with tempfile.TemporaryDirectory() as tmp:
            pkg = Path(tmp) / "pkg"
            out = Path(tmp) / "out"
            build_synthetic_package(pkg, column="single", use_mathtext_subscripts=True, png_dpi=300, include_tool=False)
            svg_p = pkg / "figure.svg"
            orig_root = etree.fromstring(svg_p.read_bytes())
            by_id = {el.attrib["id"]: el for el in orig_root.iter() if "id" in el.attrib}

            orig_d = {
                eid: [p.attrib["d"] for p in by_id[eid].iter() if p.tag.endswith("path")]
                for eid in ("curve-a1", "curve-a2", "curve-a3", "curve-b1", "curve-b2", "curve-b3", "sticks-3")
            }

            by_id["leghandle-1"][0].set("style", "fill: none; stroke: #d62728; stroke-width: 0.75; stroke-linecap: square")
            by_id["leghandle-2"][0].set("style", "fill: none; stroke: #2ca02c; stroke-width: 0.75; stroke-linecap: square")
            by_id["curve-b3"][0].set("style", "fill: none; stroke: #9467bd; stroke-width: 0.75; stroke-linecap: square")
            for p in by_id["sticks-3"]:
                p.set("style", "fill: none; stroke: #000000; stroke-width: 0.75")
            for el in by_id["card-3"].iter():
                if "style" in el.attrib and "fill:" in el.attrib["style"]:
                    el.set("style", el.attrib["style"].replace("#1f77b4", "#ff7f0e"))

            svg_text = etree.tostring(orig_root.getroottree(), encoding="utf-8", xml_declaration=True).decode("utf-8")
            svg_p.write_text(svg_text, encoding="utf-8")
            _render_svg_png(svg_text, pkg / "figure.png", dpi=300)

            issues = run_repair(pkg, out, dpi=300)
            elems = {i["element"] for i in issues}
            self.assertEqual(elems, {"leghandle-1", "leghandle-2", "curve-b3", "sticks-3", "card-3"})

            rep_root = etree.fromstring((out / "figure.svg").read_bytes())
            rep_by_id = {el.attrib["id"]: el for el in rep_root.iter() if "id" in el.attrib}
            for eid, expected_ds in orig_d.items():
                actual_ds = [p.attrib["d"] for p in rep_by_id[eid].iter() if p.tag.endswith("path")]
                self.assertEqual(actual_ds, expected_ds, f"Coordinates changed on {eid}!")
            _assert_idempotent(out, pkg)

    def test_04_peak_values_and_peak_misalignment(self):
        """Fix wrong peak value, wrong decimal format, and horizontally shifted peak label."""
        with tempfile.TemporaryDirectory() as tmp:
            pkg = Path(tmp) / "pkg"
            out = Path(tmp) / "out"
            build_synthetic_package(pkg, column="single", use_mathtext_subscripts=True, png_dpi=300, include_tool=False)
            svg_p = pkg / "figure.svg"
            root = etree.fromstring(svg_p.read_bytes())
            by_id = {el.attrib["id"]: el for el in root.iter() if "id" in el.attrib}

            by_id["plabel-3-2"][0].text = "52.0"
            by_id["plabel-1-1"][0].text = "30.52"
            t21 = by_id["plabel-2-1"][0]
            nx = float(t21.attrib["x"]) + 30.0
            t21.set("x", f"{nx:.4f}")
            t21.set("transform", f"rotate(-0 {nx:.4f} {t21.attrib['y']})")

            svg_text = etree.tostring(root.getroottree(), encoding="utf-8", xml_declaration=True).decode("utf-8")
            svg_p.write_text(svg_text, encoding="utf-8")
            _render_svg_png(svg_text, pkg / "figure.png", dpi=300)

            issues = run_repair(pkg, out, dpi=300)
            elems = {i["element"] for i in issues}
            self.assertEqual(elems, {"plabel-1-1", "plabel-2-1", "plabel-3-2"})
            _assert_idempotent(out, pkg)

    def test_05_xticks_calibrated_from_curves(self):
        """Fix wrong xtick in panel a and globally +1 shifted xticks in panel b."""
        with tempfile.TemporaryDirectory() as tmp:
            pkg = Path(tmp) / "pkg"
            out = Path(tmp) / "out"
            build_synthetic_package(pkg, column="single", use_mathtext_subscripts=True, png_dpi=300, include_tool=False)
            svg_p = pkg / "figure.svg"
            root = etree.fromstring(svg_p.read_bytes())
            by_id = {el.attrib["id"]: el for el in root.iter() if "id" in el.attrib}

            by_id["xtick-a3"][0].text = "45"
            for k, wrong in ((1, "30"), (2, "31"), (3, "32"), (4, "33")):
                by_id[f"xtick-b{k}"][0].text = wrong

            svg_text = etree.tostring(root.getroottree(), encoding="utf-8", xml_declaration=True).decode("utf-8")
            svg_p.write_text(svg_text, encoding="utf-8")
            _render_svg_png(svg_text, pkg / "figure.png", dpi=300)

            issues = run_repair(pkg, out, dpi=300)
            elems = {i["element"] for i in issues}
            self.assertEqual(elems, {"xtick-a3", "xtick-b1", "xtick-b2", "xtick-b3", "xtick-b4"})

            rep_root = etree.fromstring((out / "figure.svg").read_bytes())
            rep_by_id = {el.attrib["id"]: el for el in rep_root.iter() if "id" in el.attrib}
            self.assertEqual(rep_by_id["xtick-a3"][0].text, "40")
            self.assertEqual([rep_by_id[f"xtick-b{k}"][0].text for k in range(1, 5)], ["29", "30", "31", "32"])
            _assert_idempotent(out, pkg)

    def test_06_panel_labels_font_sizes_and_axis_titles(self):
        """Fix swapped (b)/(a), oversized/undersized fonts (10pt, 4.5pt), and swapped axis titles."""
        with tempfile.TemporaryDirectory() as tmp:
            pkg = Path(tmp) / "pkg"
            out = Path(tmp) / "out"
            build_synthetic_package(pkg, column="single", use_mathtext_subscripts=True, png_dpi=300, include_tool=False)
            svg_p = pkg / "figure.svg"
            root = etree.fromstring(svg_p.read_bytes())
            by_id = {el.attrib["id"]: el for el in root.iter() if "id" in el.attrib}

            by_id["panel-a"][0].text = "(b)"
            by_id["panel-b"][0].text = "(a)"
            by_id["panel-a"][0].set("style", "font-size: 14px; font-family: 'Arial'; text-anchor: start")
            by_id["panel-b"][0].set("style", "font-size: 14px; font-family: 'Arial'; text-anchor: start")
            by_id["plabel-1-2"][0].set("style", "font-size: 4.5px; font-family: 'Arial'; text-anchor: middle")
            by_id["xlabel-b"][0].text = "Intensity (a.u.)"
            by_id["ylabel-b"][0].text = "2θ (°)"

            svg_text = etree.tostring(root.getroottree(), encoding="utf-8", xml_declaration=True).decode("utf-8")
            svg_p.write_text(svg_text, encoding="utf-8")
            _render_svg_png(svg_text, pkg / "figure.png", dpi=300)

            issues = run_repair(pkg, out, dpi=300)
            elems = {i["element"] for i in issues}
            self.assertEqual(elems, {"panel-a", "panel-b", "plabel-1-2", "xlabel-b", "ylabel-b"})
            _assert_idempotent(out, pkg)

    def test_07_layout_overlaps_text_text_and_canvas_overflow(self):
        """Fix curve overlap, stick overlap, text-text overlap, and canvas right-edge overflow."""
        with tempfile.TemporaryDirectory() as tmp:
            pkg = Path(tmp) / "pkg"
            out = Path(tmp) / "out"
            samples_clean = [
                {"name": "Vac", "color": "#2ca02c", "peaks": [30.52, 51.06],
                 "peak_defs": [(30.52, 8000, 0.25), (51.06, 3000, 0.3)]},
                {"name": "vac-air", "color": "#d62728", "peaks": [30.60, 51.09],
                 "peak_defs": [(30.60, 7000, 0.28), (51.09, 2600, 0.3)]},
                {"name": "ar-air", "color": "#1f77b4", "peaks": [30.59, 51.03],
                 "peak_defs": [(30.59, 9000, 0.22), (51.03, 3200, 0.25)],
                 "card": {"name": "Cu PDF#04-0836", "two_theta": [21.5, 30.585, 51.03], "intensity": [15.0, 100.0, 35.0]}},
            ]
            build_synthetic_package(pkg, column="single", samples_spec=samples_clean, use_mathtext_subscripts=False, png_dpi=300, include_tool=False)
            svg_p = pkg / "figure.svg"
            root = etree.fromstring(svg_p.read_bytes())
            by_id = {el.attrib["id"]: el for el in root.iter() if "id" in el.attrib}

            # 1) Drop plabel-2-1 down onto curve-a2 peak
            t = by_id["plabel-2-1"][0]
            ny = float(t.attrib["y"]) + 12.0
            t.set("y", f"{ny:.4f}")
            t.set("transform", f"rotate(-0 {t.attrib['x']} {ny:.4f})")

            # 2) Drop card-3 down across tall 30.585 stick
            tc = by_id["card-3"][0]
            nyc = float(tc.attrib["y"]) + 12.0
            tc.set("y", f"{nyc:.4f}")
            tc.set("transform", f"rotate(-0 {tc.attrib['x']} {nyc:.4f})")

            # 3) Push name-1 right outside canvas right edge
            tn = by_id["name-1"][0]
            nxn = float(tn.attrib["x"]) + 20.0
            tn.set("x", f"{nxn:.4f}")
            tn.set("transform", f"rotate(-0 {nxn:.4f} {tn.attrib['y']})")

            # 4) Move xlabel-a right onto xtick-a3 (genuine x+y text-text overlap!)
            txl = by_id["xlabel-a"][0]
            txl_x = float(by_id["xtick-a3"][0].attrib["x"])
            txl_y = float(by_id["xtick-a3"][0].attrib["y"])
            txl.set("x", f"{txl_x:.4f}")
            txl.set("y", f"{txl_y:.4f}")
            txl.set("transform", f"rotate(-0 {txl_x:.4f} {txl_y:.4f})")

            svg_text = etree.tostring(root.getroottree(), encoding="utf-8", xml_declaration=True).decode("utf-8")
            svg_p.write_text(svg_text, encoding="utf-8")
            _render_svg_png(svg_text, pkg / "figure.png", dpi=300)

            issues = run_repair(pkg, out, dpi=300)
            elems = {i["element"] for i in issues}
            self.assertEqual(elems, {"plabel-2-1", "card-3", "name-1", "xlabel-a"})

            rep_root = etree.fromstring((out / "figure.svg").read_bytes())
            W = float(rep_root.attrib["width"].replace("pt", ""))
            H = float(rep_root.attrib["height"].replace("pt", ""))
            le = LayoutEngine(rep_root, W, H, dpi=288)
            m = le.measure_texts(["plabel-2-1", "card-3", "name-1", "name-2", "name-3", "xlabel-a", "xtick-a3", "xtick-a4"])
            self.assertEqual(le.check_violations(m), {})
            _assert_idempotent(out, pkg)

    def test_08_double_column_cli_and_png_defects(self):
        """Double-column 17.1cm side-by-side layout + low DPI (real CLI & tools/svg2png.py), missing pHYs, wrong width, stale PNG."""
        # Full CLI subprocess + real tools/svg2png.py at 600 dpi on low_dpi case
        with tempfile.TemporaryDirectory() as tmp:
            pkg = Path(tmp) / "pkg"
            out = Path(tmp) / "out"
            out.mkdir()
            (out / "keep.txt").write_text("unrelated", encoding="utf-8")
            build_synthetic_package(pkg, column="double", side_by_side=True, png_dpi=150, include_tool=True)

            env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
            proc = subprocess.run(
                [sys.executable, "-X", "utf8", "-u", "-B", str(ROOT / "fix_figure.py"), str(pkg), str(out)],
                env=env, capture_output=True, text=True, timeout=60, check=False,
            )
            self.assertEqual(proc.returncode, 0, f"CLI failed: {proc.stdout}\n{proc.stderr}")
            self.assertEqual((out / "keep.txt").read_text(encoding="utf-8"), "unrelated")
            issues = json.loads((out / "issues.json").read_text(encoding="utf-8"))
            self.assertIsInstance(issues, list)
            self.assertEqual([i["element"] for i in issues], ["figure.png"])

            meta = parse_png_metadata((out / "figure.png").read_bytes())
            self.assertTrue(meta["valid"] and meta["has_phys"])
            self.assertGreaterEqual(meta["dpi_x"], 599.0)
            self.assertAlmostEqual(meta["width"] / meta["dpi_x"] * 2.54, 17.1, delta=0.03)
            _assert_idempotent(out, pkg)

        # In-process checks for missing pHYs, wrong physical width, and stale PNG
        for mode in ("missing_phys", "wrong_width", "stale_png"):
            with tempfile.TemporaryDirectory() as tmp:
                pkg = Path(tmp) / "pkg"
                out = Path(tmp) / "out"
                if mode == "missing_phys":
                    build_synthetic_package(pkg, column="double", side_by_side=True, png_dpi=300, png_strip_phys=True, include_tool=False)
                elif mode == "wrong_width":
                    build_synthetic_package(pkg, column="double", side_by_side=True, png_dpi=300, png_override_dpi=600, include_tool=False)
                elif mode == "stale_png":
                    build_synthetic_package(pkg, column="double", side_by_side=True, png_dpi=300, include_tool=False)
                    # Replace figure.png with a blank black 300-dpi PNG of matching dimensions -> stale!
                    meta0 = parse_png_metadata((pkg / "figure.png").read_bytes())
                    im_stale = Image.new("RGB", (meta0["width"], meta0["height"]), (30, 30, 30))
                    im_stale.save(pkg / "figure.png", format="PNG", dpi=(300, 300))

                issues = run_repair(pkg, out, dpi=300)
                self.assertEqual([i["element"] for i in issues], ["figure.png"], f"Unexpected issues for {mode}: {issues}")
                meta = parse_png_metadata((out / "figure.png").read_bytes())
                self.assertAlmostEqual(meta["width"] / meta["dpi_x"] * 2.54, 17.1, delta=0.04)

    def test_09_fallback_png_without_tool(self):
        """Works cleanly via PyMuPDF fallback when tools/svg2png.py is absent."""
        with tempfile.TemporaryDirectory() as tmp:
            pkg = Path(tmp) / "pkg"
            out = Path(tmp) / "out"
            build_synthetic_package(pkg, column="single", include_tool=False, png_dpi=150)
            issues = run_repair(pkg, out, dpi=600)
            self.assertEqual([i["element"] for i in issues], ["figure.png"])
            meta = parse_png_metadata((out / "figure.png").read_bytes())
            self.assertGreaterEqual(meta["dpi_x"], 599.0)

    def test_10_zero_false_positives_template_10pt_panels_black_sample_and_dense_600dpi(self):
        """Regression for v2.1: 10px template panel-a/b, #000000 black sample, and 5-sample 600dpi PNG yield []."""
        with tempfile.TemporaryDirectory() as tmp:
            pkg = Path(tmp) / "pkg"
            out = Path(tmp) / "out"
            specs = [
                {"name": "Control", "color": "#000000", "peaks": [30.52, 51.06],
                 "peak_defs": [(30.52, 8000, 0.25), (35.4, 2200, 0.25), (51.06, 3000, 0.3)]},
                {"name": "Sample-A", "color": "#1f77b4", "peaks": [30.60, 51.09],
                 "peak_defs": [(30.60, 7200, 0.25), (35.5, 2000, 0.25), (51.09, 2800, 0.3)]},
                {"name": "Sample-B", "color": "#2ca02c", "peaks": [30.55, 51.05],
                 "peak_defs": [(30.55, 7600, 0.25), (35.4, 2100, 0.25), (51.05, 2700, 0.3)]},
                {"name": "Sample-C", "color": "#d62728", "peaks": [30.58, 51.08],
                 "peak_defs": [(30.58, 7000, 0.25), (35.5, 1900, 0.25), (51.08, 2500, 0.3)]},
                {"name": "Sample-D", "color": "#9467bd", "peaks": [30.62, 51.12],
                 "peak_defs": [(30.62, 6800, 0.25), (35.6, 1800, 0.25), (51.12, 2400, 0.3)]},
            ]
            build_synthetic_package(pkg, column="single", samples_spec=specs, use_mathtext_subscripts=True, png_dpi=600, include_tool=False)
            svg_p = pkg / "figure.svg"
            root = etree.fromstring(svg_p.read_bytes())
            by_id = {el.attrib["id"]: el for el in root.iter() if "id" in el.attrib}
            # Simulate Matplotlib omitting explicit fill on black text AND 10px template panel-a/b
            by_id["name-1"][0].set("style", "font-size: 7px; font-family: 'Arial'; text-anchor: end")
            by_id["panel-a"][0].set("style", "font-size: 10px; font-family: 'Arial'; text-anchor: start")
            by_id["panel-b"][0].set("style", "font-size: 10px; font-family: 'Arial'; text-anchor: start")
            svg_text = etree.tostring(root.getroottree(), encoding="utf-8", xml_declaration=True).decode("utf-8")
            svg_p.write_text(svg_text, encoding="utf-8")
            _render_svg_png(svg_text, pkg / "figure.png", dpi=600)

            issues = run_repair(pkg, out, dpi=600)
            self.assertEqual(issues, [], f"Unexpected false positives on clean v2.1 regression case: {issues}")

    def test_11_displaced_name_overlapping_innocent_plabel(self):
        """When name-1 is displaced onto innocent on-anchor plabel-1-2, move & report name-1 (not plabel-1-2)."""
        with tempfile.TemporaryDirectory() as tmp:
            pkg = Path(tmp) / "pkg"
            out = Path(tmp) / "out"
            build_synthetic_package(pkg, column="single", use_mathtext_subscripts=True, png_dpi=300, include_tool=False)
            svg_p = pkg / "figure.svg"
            root = etree.fromstring(svg_p.read_bytes())
            by_id = {el.attrib["id"]: el for el in root.iter() if "id" in el.attrib}
            # Move name-1 directly on top of innocent plabel-1-2
            px = float(by_id["plabel-1-2"][0].attrib["x"])
            py = float(by_id["plabel-1-2"][0].attrib["y"])
            # Shift inner mathtext group of name-1 so it lands squarely on plabel-1-2
            n1_g = by_id["name-1"][0]
            n1_g.set("transform", f"translate({px - 10.0:.4f} {py + 0.90:.4f})")
            svg_text = etree.tostring(root.getroottree(), encoding="utf-8", xml_declaration=True).decode("utf-8")
            svg_p.write_text(svg_text, encoding="utf-8")
            _render_svg_png(svg_text, pkg / "figure.png", dpi=300)

            issues = run_repair(pkg, out, dpi=300)
            elems = {i["element"] for i in issues}
            self.assertEqual(elems, {"name-1"}, f"Expected only displaced name-1 to be moved/reported, got: {issues}")
            _assert_idempotent(out, pkg)


if __name__ == "__main__":
    unittest.main(verbosity=2)
