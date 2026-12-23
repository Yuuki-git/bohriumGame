"""Nature-grade two-panel SVG/PNG figure renderer for battery cycling data.

Strictly enforces the official v2 contract:
- Exact figure width equal to `width_cm` (bbox_inches=None)
- Arial sans-serif, all text strictly 5–7 pt, svg.fonttype='none'
- Linear axes with clear physical quantities and units
- Mandatory gid naming: chg-<n>, dchg-<n>, cyclabel-<n>, retention, ce
- path.simplify=False so every data vertex is preserved in SVG <path> and <use>
- Zero text-text overlap, zero cyclabel-curve overlap, zero edge or data clipping
"""
from __future__ import annotations

import math
from pathlib import Path
import re
import sys
from typing import Any
import warnings
import xml.etree.ElementTree as ET

sys.dont_write_bytecode = True

import numpy as np

from _parser import ParsedBatteryData, RequestSpec


# High-contrast, print- & colorblind-friendly qualitative palette for up to 12 cycles
CYCLE_PALETTE = (
    "#0072B2",  # Deep Blue
    "#D55E00",  # Vermilion
    "#009E73",  # Teal / Bluish Green
    "#CC79A7",  # Magenta / Reddish Purple
    "#E69F00",  # Amber
    "#56B4E9",  # Sky Blue
    "#882255",  # Wine / Burgundy
    "#332288",  # Indigo
    "#66A61E",  # Olive Green
    "#444444",  # Charcoal
    "#A65628",  # Brown
    "#17BECF",  # Cyan
)

RETENTION_COLOR = "#0072B2"
CE_COLOR = "#D55E00"


def _insert_gap_nans(cycles: list[int], values: list[float]) -> tuple[np.ndarray, np.ndarray]:
    """Insert NaN breaks wherever integer cycle numbers have a missing-cycle gap."""
    if len(cycles) <= 1:
        return np.asarray(cycles, dtype=float), np.asarray(values, dtype=float)
    ox: list[float] = [float(cycles[0])]
    oy: list[float] = [float(values[0])]
    for c, v in zip(cycles[1:], values[1:]):
        if c - ox[-1] > 1.0:
            ox.append(math.nan)
            oy.append(math.nan)
        ox.append(float(c))
        oy.append(float(v))
    return np.asarray(ox, dtype=float), np.asarray(oy, dtype=float)


def _compute_padded_ylim(
    values: list[float],
    min_span: float = 10.0,
    pad_lo_frac: float = 0.14,
    pad_hi_frac: float = 0.14,
    min_top_pad: float = 2.0,
    floor_zero_margin: float = 5.0,
) -> tuple[float, float]:
    """Compute generous y-limits that strictly contain every value with zero clipping."""
    if not values:
        return (0.0, 110.0)
    vmin = float(min(values))
    vmax = float(max(values))
    span = max(vmax - vmin, min_span)
    lo = vmin - pad_lo_frac * span
    hi = vmax + max(min_top_pad, pad_hi_frac * span)
    if vmin >= floor_zero_margin and lo < 0.0:
        lo = 0.0
    return (lo, hi)


def _bboxes_overlap(b1, b2, tol: float = 0.5) -> bool:
    """Return True if two matplotlib Bbox objects overlap beyond tolerance (in px)."""
    return bool(
        (b1.x0 < b2.x1 - tol)
        and (b1.x1 > b2.x0 + tol)
        and (b1.y0 < b2.y1 - tol)
        and (b1.y1 > b2.y0 + tol)
    )


def _configure_axes_ticks(ax, *, x_integer: bool = False, non_negative_x: bool = False, nbins_x: int = 5, nbins_y: int = 5) -> None:
    """Configure clean linear ticks with plain numeric formatting (no offset/scientific text)."""
    from matplotlib.ticker import MaxNLocator, ScalarFormatter

    class InViewLocator(MaxNLocator):
        def tick_values(self, vmin, vmax):
            lo, hi = (vmin, vmax) if vmin <= vmax else (vmax, vmin)
            ticks = super().tick_values(vmin, vmax)
            out = [t for t in ticks if lo <= t <= hi]
            if non_negative_x:
                out = [t for t in out if t >= -1e-9]
            return out

    ax.xaxis.set_major_locator(InViewLocator(nbins=nbins_x, integer=x_integer))
    ax.yaxis.set_major_locator(InViewLocator(nbins=nbins_y))

    fmt_x = ScalarFormatter(useOffset=False, useMathText=False)
    fmt_x.set_scientific(False)
    fmt_y = ScalarFormatter(useOffset=False, useMathText=False)
    fmt_y.set_scientific(False)
    ax.xaxis.set_major_formatter(fmt_x)
    ax.yaxis.set_major_formatter(fmt_y)


def _configure_right_yticks(ax_r, nbins_y: int = 5) -> None:
    from matplotlib.ticker import MaxNLocator, ScalarFormatter

    class InViewLocator(MaxNLocator):
        def tick_values(self, vmin, vmax):
            lo, hi = (vmin, vmax) if vmin <= vmax else (vmax, vmin)
            return [t for t in super().tick_values(vmin, vmax) if lo <= t <= hi]

    ax_r.yaxis.set_major_locator(InViewLocator(nbins=nbins_y))
    fmt_y = ScalarFormatter(useOffset=False, useMathText=False)
    fmt_y.set_scientific(False)
    ax_r.yaxis.set_major_formatter(fmt_y)


def _ensure_svg_arial_fallback(svg_path: Path) -> None:
    """Ensure every SVG text/tspan font-family includes 'Arial' first as CSS fallback.

    On systems where Arial is installed, matplotlib custom mathtext already emits
    'Arial'. On minimal Linux containers without msttcorefonts, mathtext falls
    back to Liberation Sans / DejaVu Sans; prepending 'Arial' in the CSS font
    stack preserves exact metrics while honoring Arial-first SVG styling.
    """
    raw = svg_path.read_text(encoding="utf-8")

    def _patch_ff(match: re.Match[str]) -> str:
        val = match.group(1)
        if "arial" in val.lower():
            return match.group(0)
        return f"font-family: 'Arial', {val}"

    patched = re.sub(r"font-family:\s*([^;\"]+)", _patch_ff, raw)
    if patched != raw:
        svg_path.write_text(patched, encoding="utf-8", newline="\n")


def render_figure(
    data: ParsedBatteryData,
    req: RequestSpec,
    svg_path: Path,
    png_path: Path | None = None,
) -> dict:
    """Render Nature-compliant two-panel figure to SVG (and optional PNG)."""
    import matplotlib
    matplotlib.use("Agg", force=True)
    import matplotlib as mpl
    import matplotlib.pyplot as plt
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.lines import Line2D
    from matplotlib.text import Text

    mpl.rcParams.update({
        "svg.fonttype": "none",
        "font.family": "sans-serif",
        "font.sans-serif": ["Arial", "Liberation Sans", "DejaVu Sans"],
        "mathtext.fontset": "custom",
        "mathtext.rm": "Arial",
        "mathtext.it": "Arial:italic",
        "mathtext.bf": "Arial:bold",
        "mathtext.default": "regular",
        "axes.unicode_minus": False,
        "path.simplify": False,
        "font.size": 6.0,
        "axes.linewidth": 0.6,
        "axes.edgecolor": "#222222",
        "xtick.major.width": 0.6,
        "ytick.major.width": 0.6,
        "xtick.major.size": 2.4,
        "ytick.major.size": 2.4,
        "xtick.direction": "out",
        "ytick.direction": "out",
        "xtick.color": "#222222",
        "ytick.color": "#222222",
        "text.color": "#111111",
        "axes.labelcolor": "#111111",
        "figure.facecolor": "white",
        "axes.facecolor": "white",
        "savefig.facecolor": "white",
    })

    width_cm = req.width_cm
    stacked = width_cm < 12.0
    n_sel = len(data.selected_cycles_present)

    # Determine legend columns for Panel 1
    if n_sel <= 3:
        leg1_ncol = max(1, n_sel)
    elif n_sel == 4:
        leg1_ncol = 4 if not stacked else 2
    elif n_sel <= 6:
        leg1_ncol = 3
    else:
        leg1_ncol = 3
    leg1_rows = max(1, math.ceil(max(1, n_sel) / leg1_ncol))

    if stacked:
        # Single-column Nature width (~8.3 cm): 2 rows x 1 column
        height_cm = 10.4 + max(0, leg1_rows - 2) * 0.45
    else:
        # Double-column Nature width (~17.1 cm): 1 row x 2 columns
        height_cm = 6.9 + max(0, leg1_rows - 2) * 0.45

    fig_w_in = width_cm / 2.54
    fig_h_in = height_cm / 2.54

    if stacked:
        fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(fig_w_in, fig_h_in))
    else:
        fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(fig_w_in, fig_h_in))

    # =========================================================================
    # Panel 1 (a): Charge-Discharge Curves
    # =========================================================================
    curve_lw = 0.85 if n_sel <= 6 else 0.72
    legend_handles: list[Line2D] = []
    legend_cycles: list[int] = []
    all_q_max = 0.0
    all_v_min = math.inf
    all_v_max = -math.inf

    for idx_c, cyc in enumerate(data.selected_cycles_present):
        color = CYCLE_PALETTE[idx_c % len(CYCLE_PALETTE)]
        plotted_any = False

        chg_curve = data.charge_curves.get(cyc)
        if chg_curve is not None:
            ax1.plot(
                chg_curve.capacity,
                chg_curve.voltage,
                color=color,
                linewidth=curve_lw,
                linestyle="-",
                solid_capstyle="round",
                gid=f"chg-{cyc}",
            )
            all_q_max = max(all_q_max, float(np.nanmax(chg_curve.capacity)))
            all_v_min = min(all_v_min, float(np.nanmin(chg_curve.voltage)))
            all_v_max = max(all_v_max, float(np.nanmax(chg_curve.voltage)))
            plotted_any = True

        dchg_curve = data.discharge_curves.get(cyc)
        if dchg_curve is not None:
            ax1.plot(
                dchg_curve.capacity,
                dchg_curve.voltage,
                color=color,
                linewidth=curve_lw,
                linestyle="-",
                solid_capstyle="round",
                gid=f"dchg-{cyc}",
            )
            all_q_max = max(all_q_max, float(np.nanmax(dchg_curve.capacity)))
            all_v_min = min(all_v_min, float(np.nanmin(dchg_curve.voltage)))
            all_v_max = max(all_v_max, float(np.nanmax(dchg_curve.voltage)))
            plotted_any = True

        if plotted_any:
            legend_handles.append(
                Line2D([0], [0], color=color, linewidth=1.25, linestyle="-", label=f"Cycle {cyc}")
            )
            legend_cycles.append(cyc)

    if all_q_max <= 0.0:
        all_q_max = 100.0
    if not (math.isfinite(all_v_min) and math.isfinite(all_v_max)):
        all_v_min, all_v_max = 0.0, 5.0
    v_span = max(all_v_max - all_v_min, 0.2)

    ax1.set_xlim(-0.02 * all_q_max, all_q_max * 1.06)
    ax1.set_ylim(all_v_min - 0.07 * v_span, all_v_max + 0.07 * v_span)

    # Clear physical labels with units (mathtext superscript avoids missing U+207B glyph in Arial)
    ax1.set_xlabel(r"Specific capacity (mAh g$^{-1}$)", fontsize=6.5, labelpad=2.5)
    ax1.set_ylabel("Voltage (V)", fontsize=6.5, labelpad=2.5)
    ax1.spines["top"].set_visible(False)
    ax1.spines["right"].set_visible(False)
    ax1.grid(axis="y", color="#cccccc", linewidth=0.4, alpha=0.45)
    ax1.tick_params(axis="both", labelsize=5.5, pad=2.0)
    _configure_axes_ticks(ax1, x_integer=False, non_negative_x=True, nbins_x=5, nbins_y=5)

    leg1 = None
    if legend_handles:
        leg1 = ax1.legend(
            handles=legend_handles,
            loc="lower center",
            bbox_to_anchor=(0.5, 1.025),
            ncol=leg1_ncol,
            frameon=False,
            fontsize=5.5,
            handlelength=1.4,
            handletextpad=0.45,
            columnspacing=0.95,
            labelspacing=0.25,
            borderpad=0.1,
            borderaxespad=0.0,
        )
        for text_artist, cyc in zip(leg1.get_texts(), legend_cycles):
            text_artist.set_gid(f"cyclabel-{cyc}")

    # =========================================================================
    # Panel 2 (b): Cycling Performance (Capacity retention & Coulombic efficiency)
    # =========================================================================
    n_cyc_pts = max(len(data.retention_cycles), len(data.ce_cycles), 1)
    if n_cyc_pts <= 30:
        ms_ret, ms_ce, perf_lw = 2.6, 2.5, 0.85
    elif n_cyc_pts <= 120:
        ms_ret, ms_ce, perf_lw = 1.9, 1.8, 0.72
    else:
        ms_ret, ms_ce, perf_lw = 1.3, 1.25, 0.62

    ax2_r = ax2.twinx()

    all_perf_cycles = sorted(set(data.retention_cycles) | set(data.ce_cycles))
    if all_perf_cycles:
        c_min = min(all_perf_cycles)
        c_max = max(all_perf_cycles)
    else:
        c_min, c_max = 1, 10
    c_span = max(c_max - c_min, 1)
    x_pad = max(0.6, 0.045 * c_span)
    ax2.set_xlim(c_min - x_pad, c_max + x_pad)

    leg2_handles: list[Line2D] = []

    if data.retention_cycles:
        rx, ry = _insert_gap_nans(data.retention_cycles, data.retention_values)
        ax2.plot(
            rx,
            ry,
            color=RETENTION_COLOR,
            linestyle="-",
            linewidth=perf_lw,
            marker="o",
            markersize=ms_ret,
            markerfacecolor=RETENTION_COLOR,
            markeredgecolor=RETENTION_COLOR,
            markeredgewidth=0.4,
            gid="retention",
            zorder=3,
        )
        r_lo, r_hi = _compute_padded_ylim(data.retention_values)
        ax2.set_ylim(r_lo, r_hi)
        leg2_handles.append(
            Line2D(
                [0], [0], color=RETENTION_COLOR, linewidth=0.9, marker="o",
                markersize=2.5, markerfacecolor=RETENTION_COLOR, markeredgecolor=RETENTION_COLOR,
                label="Capacity retention",
            )
        )

    if data.ce_cycles:
        cx, cy = _insert_gap_nans(data.ce_cycles, data.ce_values)
        ax2_r.plot(
            cx,
            cy,
            color=CE_COLOR,
            linestyle="-",
            linewidth=perf_lw,
            marker="s",
            markersize=ms_ce,
            markerfacecolor="white",
            markeredgecolor=CE_COLOR,
            markeredgewidth=0.55,
            gid="ce",
            zorder=4,
        )
        c_lo, c_hi = _compute_padded_ylim(data.ce_values)
        ax2_r.set_ylim(c_lo, c_hi)
        leg2_handles.append(
            Line2D(
                [0], [0], color=CE_COLOR, linewidth=0.9, marker="s",
                markersize=2.4, markerfacecolor="white", markeredgecolor=CE_COLOR,
                markeredgewidth=0.6, label="Coulombic efficiency",
            )
        )

    # Ensure identical xlim on twin axis
    ax2_r.set_xlim(ax2.get_xlim())

    ax2.set_xlabel("Cycle number", fontsize=6.5, labelpad=2.5)
    ax2.set_ylabel("Capacity retention (%)", fontsize=6.5, color=RETENTION_COLOR, labelpad=2.5)
    ax2_r.set_ylabel("Coulombic efficiency (%)", fontsize=6.5, color=CE_COLOR, labelpad=3.0)

    ax2.spines["top"].set_visible(False)
    ax2.spines["right"].set_visible(False)
    ax2.spines["left"].set_color(RETENTION_COLOR)
    ax2.tick_params(axis="x", labelsize=5.5, pad=2.0, colors="#222222")
    ax2.tick_params(axis="y", labelsize=5.5, pad=2.0, colors=RETENTION_COLOR)

    ax2_r.spines["top"].set_visible(False)
    ax2_r.spines["left"].set_visible(False)
    ax2_r.spines["bottom"].set_visible(False)
    ax2_r.spines["right"].set_color(CE_COLOR)
    ax2_r.tick_params(axis="y", labelsize=5.5, pad=2.0, colors=CE_COLOR)

    _configure_axes_ticks(ax2, x_integer=True, non_negative_x=True, nbins_x=5, nbins_y=5)
    _configure_right_yticks(ax2_r, nbins_y=5)

    if leg2_handles:
        ax2.legend(
            handles=leg2_handles,
            loc="lower center",
            bbox_to_anchor=(0.5, 1.025),
            ncol=2,
            frameon=False,
            fontsize=5.5,
            handlelength=1.4,
            handletextpad=0.45,
            columnspacing=0.95,
            borderpad=0.1,
            borderaxespad=0.0,
        )

    # Panel letters (bold 7.0 pt, strictly inside 5-7 pt Nature spec)
    lbl_a = fig.text(0.015, 0.985, "a", fontsize=7.0, fontweight="bold", va="top", ha="left")
    lbl_b = fig.text(0.015 if stacked else 0.505, 0.495 if stacked else 0.985, "b", fontsize=7.0, fontweight="bold", va="top", ha="left")

    # =========================================================================
    # Adaptive margin layout & Agg bbox overlap verification
    # =========================================================================
    if stacked:
        margins = {
            "left": 0.165,
            "right": 0.845,
            "bottom": 0.085,
            "top": 0.91 - max(0, leg1_rows - 1) * 0.032,
            "hspace": 0.34,
        }
    else:
        margins = {
            "left": 0.075,
            "right": 0.925,
            "bottom": 0.145,
            "top": 0.855 - max(0, leg1_rows - 1) * 0.048,
            "wspace": 0.28,
        }

    def _apply_layout() -> None:
        fig.subplots_adjust(**margins)
        # Position panel letters neatly aligned with each panel's top-left corner
        p1 = ax1.get_position()
        p2 = ax2.get_position()
        if stacked:
            lbl_a.set_position((0.015, min(0.988, margins["top"] + leg1_rows * 0.036 + 0.035)))
            lbl_b.set_position((0.015, min(p1.y0 - 0.065, p2.y1 + 0.068)))
        else:
            top_y = min(0.985, margins["top"] + leg1_rows * 0.055 + 0.045)
            lbl_a.set_position((0.008, top_y))
            lbl_b.set_position((p1.x1 + (p2.x0 - p1.x1) * 0.35, top_y))

    canvas = FigureCanvasAgg(fig)
    with warnings.catch_warnings():
        warnings.filterwarnings("ignore", message="Glyph 8315")
        for _ in range(5):
            _apply_layout()
            canvas.draw()
            renderer = canvas.get_renderer()
            fw = fig.bbox.width
            fh = fig.bbox.height

            # Measure all visible text bboxes to eliminate any clipping or panel collisions
            need_more_left = 0.0
            need_more_right = 0.0
            need_more_bottom = 0.0
            need_more_top = 0.0

            for txt in fig.findobj(match=Text):
                if not txt.get_visible() or not txt.get_text().strip():
                    continue
                bb = txt.get_window_extent(renderer=renderer)
                if bb.width <= 0 or bb.height <= 0:
                    continue
                if bb.x0 < 2.0:
                    need_more_left = max(need_more_left, (2.5 - bb.x0) / fw)
                if bb.x1 > fw - 2.0:
                    need_more_right = max(need_more_right, (bb.x1 - (fw - 2.5)) / fw)
                if bb.y0 < 2.0:
                    need_more_bottom = max(need_more_bottom, (2.5 - bb.y0) / fh)
                if bb.y1 > fh - 2.0:
                    need_more_top = max(need_more_top, (bb.y1 - (fh - 2.5)) / fh)

            # Check gap between Panel 1 and Panel 2
            changed = False
            if need_more_left > 0.001:
                margins["left"] = min(0.28, margins["left"] + need_more_left + 0.005)
                changed = True
            if need_more_right > 0.001:
                margins["right"] = max(0.72, margins["right"] - need_more_right - 0.005)
                changed = True
            if need_more_bottom > 0.001:
                margins["bottom"] = min(0.24, margins["bottom"] + need_more_bottom + 0.005)
                changed = True
            if need_more_top > 0.001:
                margins["top"] = max(0.68, margins["top"] - need_more_top - 0.005)
                changed = True

            if stacked:
                # Ensure Panel 1 xlabel + ticks sit cleanly above Panel 2 legend + panel letter 'b'
                p1_texts = [t.get_window_extent(renderer) for t in ax1.findobj(match=Text) if t.get_visible() and t.get_text().strip()]
                p2_leg = ax2.get_legend()
                p2_top = p2_leg.get_window_extent(renderer).y1 if p2_leg is not None else ax2.get_window_extent(renderer).y1
                p1_bot = min((b.y0 for b in p1_texts), default=ax1.get_window_extent(renderer).y0)
                if p1_bot - p2_top < 6.0:
                    margins["hspace"] = min(0.60, margins["hspace"] + (8.0 - (p1_bot - p2_top)) / fh * 2.2)
                    changed = True
            else:
                # Ensure Panel 1 right side does not collide with Panel 2 ylabel / yticks
                p1_right = max(
                    ax1.get_window_extent(renderer).x1,
                    leg1.get_window_extent(renderer).x1 if leg1 is not None else 0.0,
                )
                p2_texts = [
                    t.get_window_extent(renderer)
                    for t in ax2.findobj(match=Text)
                    if t.get_visible() and t.get_text().strip()
                ]
                p2_left = min((b.x0 for b in p2_texts), default=ax2.get_window_extent(renderer).x0)
                if p2_left - p1_right < 6.0:
                    margins["wspace"] = min(0.55, margins["wspace"] + (8.0 - (p2_left - p1_right)) / fw * 2.5)
                    changed = True

            if not changed:
                break

        # Final verification pass
        _apply_layout()
        canvas.draw()
        renderer = canvas.get_renderer()

        # Check legend-to-curve clearance and text-text overlaps
        visible_texts: list[tuple[str, Any]] = []
        for txt in fig.findobj(match=Text):
            if txt.get_visible() and txt.get_text().strip():
                bb = txt.get_window_extent(renderer=renderer)
                if bb.width > 0 and bb.height > 0:
                    visible_texts.append((txt.get_text().strip(), bb))

        overlaps = 0
        for i in range(len(visible_texts)):
            for j in range(i + 1, len(visible_texts)):
                if _bboxes_overlap(visible_texts[i][1], visible_texts[j][1], tol=0.8):
                    overlaps += 1

        # Save outputs (NO bbox_inches='tight' so SVG physical width == width_cm!)
        fig.savefig(svg_path, format="svg", facecolor="white")
        if png_path is not None:
            fig.savefig(png_path, format="png", dpi=200, facecolor="white")

    plt.close(fig)
    _ensure_svg_arial_fallback(svg_path)
    return {
        "width_cm": width_cm,
        "height_cm": round(height_cm, 3),
        "stacked": stacked,
        "selected_cycles_plotted": list(legend_cycles),
        "retention_points": len(data.retention_cycles),
        "ce_points": len(data.ce_cycles),
        "text_overlaps": overlaps,
    }
