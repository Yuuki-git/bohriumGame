#!/usr/bin/env python3
"""Complete v2 XRD two-panel figure auditor and surgical repair engine.

Audits and minimally repairs all official requirements:
1. Sample color consistency across curve-a, curve-b, name, leghandle, sticks, card
   (and colored legend texts if used).
2. Font size compliance (6-8 pt; chemical formula subscripts exempt).
3. Sample names (name-i, legend-i) and reference cards (card-i) vs data.json,
   including proper chemical formula subscripts and non-subscript card numbers.
4. Peak 2theta labels (plabel-i-j): 1-decimal accuracy and peak-top alignment.
5. X-axis tick numbers (xtick-a*, xtick-b*) calibrated directly from immutable curves.
6. Panel labels (panel-a = "(a)", panel-b = "(b)") and axis title sanity.
7. Layout violations: text overlapping curves/sticks/handles, text-text overlap,
   and text exceeding canvas bounds.
8. Strict post-repair preservation proof (canvas size, all IDs, immutable curves/sticks,
   and exact text element count).
"""
from __future__ import annotations

import math
import re
import sys
from collections import defaultdict
from decimal import Decimal, ROUND_HALF_UP
import numpy as np
from lxml import etree

sys.dont_write_bytecode = True

from _xrd_chem import (
    SVG_NS,
    SVG_PREFIX,
    expected_subscript_flags,
    extract_group_text_info,
    format_formula_display,
    get_style_prop,
    local_tag,
    normalize_plain_text,
    parse_css_length,
    parse_inline_style,
    rewrite_group_text,
    set_style_prop,
    shift_group_position,
)
from _xrd_layout import BatchWidthMeasurer, LayoutEngine, any_segment_hits_rect, parse_path_segments

CSS_COLORS = {
    "black": "000000", "white": "ffffff", "red": "ff0000", "green": "008000",
    "lime": "00ff00", "blue": "0000ff", "yellow": "ffff00", "cyan": "00ffff",
    "aqua": "00ffff", "magenta": "ff00ff", "fuchsia": "ff00ff",
    "gray": "808080", "grey": "808080", "orange": "ffa500", "purple": "800080",
    "brown": "a52a2a", "pink": "ffc0cb", "teal": "008080", "navy": "000080",
    "maroon": "800000", "olive": "808000", "silver": "c0c0c0",
}

SEMANTIC_TEXT_RE = re.compile(
    r"^(?:xtick-[ab]\d+|xlabel-[ab]|ylabel-[ab]|name-\d+|plabel-\d+-\d+|card-\d+|legend-\d+|panel-[ab])$"
)


def norm_hex_color(val: str | None) -> str | None:
    if not val:
        return None
    s = val.strip().lower()
    if s in ("none", "transparent", "inherit", "currentcolor", ""):
        return None
    if s in CSS_COLORS:
        return "#" + CSS_COLORS[s]
    if re.fullmatch(r"#[0-9a-f]{3}", s):
        return "#" + "".join(c * 2 for c in s[1:])
    if re.fullmatch(r"#[0-9a-f]{6}", s):
        return s
    if re.fullmatch(r"#[0-9a-f]{8}", s):
        return s[:7]
    m = re.fullmatch(r"rgba?\(\s*([0-9.]+%?)\s*,\s*([0-9.]+%?)\s*,\s*([0-9.]+%?)(?:\s*,\s*[0-9.]+%?)?\s*\)", s)
    if m:
        parts = []
        for g in m.groups():
            v = round(float(g[:-1]) * 2.55) if g.endswith("%") else round(float(g))
            parts.append(f"{max(0, min(255, v)):02x}")
        return "#" + "".join(parts)
    return None


def is_black_or_unset(color: str | None) -> bool:
    c = norm_hex_color(color)
    return c is None or c == "#000000"


def parse_svg_canvas(root) -> tuple[float, float, float]:
    """Return (width_pt, height_pt, pt_per_unit)."""
    w_raw = root.attrib.get("width", "")
    h_raw = root.attrib.get("height", "")
    vb_raw = root.attrib.get("viewBox", "")
    vb = [float(x) for x in re.findall(r"[-+]?(?:\d+\.?\d*|\.\d+)", vb_raw)]

    def to_pt(raw: str, fallback: float) -> float:
        m = re.match(r"^\s*([-+]?(?:\d+\.?\d*|\.\d+))\s*(pt|px|cm|mm|in)?\s*$", raw, re.I)
        if not m:
            return fallback
        val = float(m.group(1))
        unit = (m.group(2) or "pt").lower()
        if unit == "pt":
            return val
        if unit == "px":
            return val * 72.0 / 96.0
        if unit == "cm":
            return val / 2.54 * 72.0
        if unit == "mm":
            return val / 25.4 * 72.0
        if unit == "in":
            return val * 72.0
        return val

    w_pt = to_pt(w_raw, vb[2] if len(vb) == 4 else 235.275591)
    h_pt = to_pt(h_raw, vb[3] if len(vb) == 4 else 365.9)
    pt_per_unit = (w_pt / vb[2]) if (len(vb) == 4 and vb[2] > 0) else 1.0
    return w_pt, h_pt, pt_per_unit


def parse_curve_xy(g_el) -> np.ndarray:
    """Extract all (x, y) vertices of the primary <path> inside a curve group."""
    for p in g_el.iter():
        if local_tag(p.tag) == "path":
            d = p.attrib.get("d", "")
            nums = [float(x) for x in re.findall(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?", d)]
            if len(nums) >= 4:
                return np.array(nums[: (len(nums) // 2) * 2], dtype=float).reshape(-1, 2)
    return np.zeros((0, 2), dtype=float)


def get_panel_axes_boxes(root, by_id: dict) -> dict[str, tuple[float, float, float, float]]:
    """Find exact (x0, y0, x1, y1) plot box for panel 'a' and panel 'b' via clipPaths or spines."""
    clips: dict[str, tuple[float, float, float, float]] = {}
    for el in root.iter():
        if local_tag(el.tag) == "clipPath" and "id" in el.attrib:
            for r in el.iter():
                if local_tag(r.tag) == "rect":
                    x = float(r.attrib.get("x", "0"))
                    y = float(r.attrib.get("y", "0"))
                    w = float(r.attrib.get("width", "0"))
                    h = float(r.attrib.get("height", "0"))
                    if w > 10 and h > 10:
                        clips[el.attrib["id"]] = (x, y, x + w, y + h)

    boxes: dict[str, tuple[float, float, float, float]] = {}
    for panel in ("a", "b"):
        # Find clip-path referenced by curve-{panel}1
        for eid, el in by_id.items():
            if eid.startswith(f"curve-{panel}"):
                for p in el.iter():
                    if local_tag(p.tag) == "path":
                        cp = p.attrib.get("clip-path", "")
                        m = re.search(r"#([^\s)]+)", cp)
                        if m and m.group(1) in clips:
                            boxes[panel] = clips[m.group(1)]
                            break
            if panel in boxes:
                break
        if panel not in boxes:
            # Fallback: bounding box of all curves/sticks in that panel
            xs, ys = [], []
            for eid, el in by_id.items():
                if eid.startswith(f"curve-{panel}") or (panel == "a" and eid.startswith("sticks-")):
                    pts = parse_curve_xy(el)
                    if pts.shape[0]:
                        xs.extend([pts[:, 0].min(), pts[:, 0].max()])
                        ys.extend([pts[:, 1].min(), pts[:, 1].max()])
            if xs:
                boxes[panel] = (min(xs), min(ys), max(xs), max(ys))
    return boxes


def calibrate_panel_x(panel: str, data: dict, by_id: dict, axes_boxes: dict) -> tuple[float, float] | None:
    """Calibrate svg_x = slope * two_theta + intercept for panel 'a' or 'b' using immutable curves.

    3-tier solver:
    1. Exact vertex-to-vertex linear regression against data.json['samples'][i]['two_theta'].
    2. Axes clipPath rect + data.json['panels'][panel]['x_range'] cross-checked with peak x.
    3. Direct curve endpoint + highest-peak regression when path simplification occurred.
    """
    xr = data.get("panels", {}).get(panel, {}).get("x_range")
    samples = data.get("samples", [])

    # Tier 1: Exact point-to-point linear fit across samples
    fits = []
    for i, s in enumerate(samples, 1):
        cid = f"curve-{panel}{i}"
        if cid not in by_id:
            continue
        pts = parse_curve_xy(by_id[cid])
        if pts.shape[0] < 3:
            continue
        tt = np.asarray(s.get("two_theta", []), dtype=float)
        if tt.size < 3:
            continue
        candidates = [tt]
        if xr and len(xr) == 2:
            xlo, xhi = float(xr[0]), float(xr[1])
            step = float(np.median(np.diff(tt))) if tt.size >= 2 else 0.05
            candidates.insert(0, tt[(tt >= xlo - 1e-6) & (tt <= xhi + 1e-6)])
            candidates.append(tt[(tt > xlo - 1e-6) & (tt < xhi + 1e-6)])
            candidates.append(tt[(tt >= xlo - step * 1.5) & (tt <= xhi + step * 1.5)])
        for tt_cand in candidates:
            if tt_cand.size == pts.shape[0]:
                slope, intercept = np.polyfit(tt_cand, pts[:, 0], 1)
                resid = float(np.max(np.abs(slope * tt_cand + intercept - pts[:, 0])))
                if slope > 0 and resid < 0.05:
                    fits.append((float(slope), float(intercept), resid))
                    break
    if fits:
        fits.sort(key=lambda r: r[2])
        return fits[0][0], fits[0][1]

    # Tier 1.5: Multi-peak regression when path.simplify dropped vertices or extra clip points exist
    peak_pairs_tt = []
    peak_pairs_x = []
    for i, s in enumerate(samples, 1):
        cid = f"curve-{panel}{i}"
        if cid not in by_id:
            continue
        pts = parse_curve_xy(by_id[cid])
        tt = np.asarray(s.get("two_theta", []), dtype=float)
        inten = np.asarray(s.get("intensity", []), dtype=float)
        if pts.shape[0] < 10 or tt.size != inten.size or tt.size < 10:
            continue
        if xr and len(xr) == 2:
            m_xr = (tt >= float(xr[0]) - 1e-6) & (tt <= float(xr[1]) + 1e-6)
            if np.sum(m_xr) >= 10:
                tt_s, in_s = tt[m_xr], inten[m_xr]
            else:
                tt_s, in_s = tt, inten
        else:
            tt_s, in_s = tt, inten
        # Primary maximum in this curve
        pk_tt = float(tt_s[int(np.argmax(in_s))])
        pk_x = float(pts[int(np.argmin(pts[:, 1])), 0])
        peak_pairs_tt.append(pk_tt)
        peak_pairs_x.append(pk_x)
        # Also try secondary distinct peak in panel a (at least 5 deg away from primary)
        if panel == "a":
            far = np.abs(tt_s - pk_tt) >= 5.0
            if np.any(far):
                idx2_d = int(np.argmax(np.where(far, in_s, -np.inf)))
                # Check if curve has matching secondary peak well separated in x
                x_span = float(pts[:, 0].max() - pts[:, 0].min())
                far_x = np.abs(pts[:, 0] - pk_x) >= 0.08 * x_span
                if np.any(far_x) and in_s[idx2_d] > float(np.median(in_s)) + 0.15 * float(in_s.max() - np.median(in_s)):
                    idx2_s = int(np.argmin(np.where(far_x, pts[:, 1], np.inf)))
                    peak_pairs_tt.append(float(tt_s[idx2_d]))
                    peak_pairs_x.append(float(pts[idx2_s, 0]))
    if len(peak_pairs_tt) >= 2 and (max(peak_pairs_tt) - min(peak_pairs_tt)) >= 3.0:
        arr_tt = np.asarray(peak_pairs_tt, dtype=float)
        arr_x = np.asarray(peak_pairs_x, dtype=float)
        slope_p, intercept_p = np.polyfit(arr_tt, arr_x, 1)
        if slope_p > 0 and float(np.max(np.abs(slope_p * arr_tt + intercept_p - arr_x))) < 1.2:
            # Cross-verify against Tier-2 if axes box agrees closely (prefer exact Tier-2 when consistent!)
            if panel in axes_boxes and xr and len(xr) == 2 and float(xr[1]) > float(xr[0]):
                ax0, _, ax1, _ = axes_boxes[panel]
                sl2 = (ax1 - ax0) / (float(xr[1]) - float(xr[0]))
                ic2 = ax0 - sl2 * float(xr[0])
                if float(np.max(np.abs(sl2 * arr_tt + ic2 - arr_x))) < 1.5:
                    return float(sl2), float(ic2)
            return float(slope_p), float(intercept_p)

    # Tier 2: Axes clipPath + x_range, cross-checked with highest peak
    if panel in axes_boxes and xr and len(xr) == 2 and float(xr[1]) > float(xr[0]):
        ax0, _, ax1, _ = axes_boxes[panel]
        slope = (ax1 - ax0) / (float(xr[1]) - float(xr[0]))
        intercept = ax0 - slope * float(xr[0])
        # Cross-check against tallest peak of curve 1
        verified = True
        for i, s in enumerate(samples, 1):
            cid = f"curve-{panel}{i}"
            if cid not in by_id:
                continue
            pts = parse_curve_xy(by_id[cid])
            tt = np.asarray(s.get("two_theta", []), dtype=float)
            inten = np.asarray(s.get("intensity", []), dtype=float)
            if pts.shape[0] >= 5 and tt.size == inten.size and tt.size >= 5:
                mask = (tt >= float(xr[0]) - 1e-6) & (tt <= float(xr[1]) + 1e-6)
                if np.any(mask):
                    pk_tt = float(tt[mask][int(np.argmax(inten[mask]))])
                    pk_svg_x = float(pts[int(np.argmin(pts[:, 1])), 0])
                    pred_x = slope * pk_tt + intercept
                    if abs(pk_svg_x - pred_x) > 2.5:
                        verified = False
                break
        if verified:
            return float(slope), float(intercept)

    # Tier 3: Endpoint fit from first curve
    for i, s in enumerate(samples, 1):
        cid = f"curve-{panel}{i}"
        if cid not in by_id:
            continue
        pts = parse_curve_xy(by_id[cid])
        tt = np.asarray(s.get("two_theta", []), dtype=float)
        if pts.shape[0] >= 2 and tt.size >= 2:
            if xr and len(xr) == 2:
                tt_sub = tt[(tt >= float(xr[0]) - 1e-6) & (tt <= float(xr[1]) + 1e-6)]
                if tt_sub.size >= 2:
                    tt = tt_sub
            if float(tt[-1]) > float(tt[0]):
                slope = float((pts[-1, 0] - pts[0, 0]) / (tt[-1] - tt[0]))
                intercept = float(pts[0, 0] - slope * tt[0])
                if slope > 0:
                    return slope, intercept
    return None


def _get_group_stroke(g_el) -> str | None:
    for p in g_el.iter():
        if local_tag(p.tag) == "path":
            c = norm_hex_color(get_style_prop(p, "stroke"))
            if c:
                return c
    return norm_hex_color(get_style_prop(g_el, "stroke"))


def _set_group_stroke(g_el, hex_color: str) -> None:
    for p in g_el.iter():
        if local_tag(p.tag) == "path":
            set_style_prop(p, "stroke", hex_color)


def _get_group_fill(g_el) -> str | None:
    has_text = False
    for el in g_el.iter():
        tag = local_tag(el.tag)
        if tag in ("text", "tspan"):
            has_text = True
            c = norm_hex_color(get_style_prop(el, "fill"))
            if c:
                return c
    for el in g_el.iter():
        if local_tag(el.tag) == "g":
            c = norm_hex_color(get_style_prop(el, "fill"))
            if c:
                return c
    # In SVG / Matplotlib, <text> without an explicit fill inherits default black (#000000).
    return "#000000" if has_text else None


def _set_group_fill(g_el, hex_color: str) -> None:
    for el in g_el.iter():
        tag = local_tag(el.tag)
        if tag in ("text", "tspan"):
            set_style_prop(el, "fill", hex_color)
        elif tag == "g" and el is not g_el:
            if get_style_prop(el, "fill") is not None:
                set_style_prop(el, "fill", hex_color)


def snapshot_invariants(root) -> dict:
    """Capture immutable invariants: canvas, all element IDs, curve/stick geometry, text IDs."""
    ids = [el.attrib["id"] for el in root.iter() if "id" in el.attrib]
    curve_stick_paths = {}
    text_group_ids = []
    for el in root.iter():
        eid = el.attrib.get("id", "")
        if not eid:
            continue
        if eid.startswith(("curve-", "sticks-")):
            paths = []
            for p in el.iter():
                if local_tag(p.tag) == "path":
                    paths.append((p.attrib.get("d", ""), p.attrib.get("transform", ""), p.attrib.get("clip-path", "")))
            curve_stick_paths[eid] = (el.attrib.get("transform", ""), tuple(paths))
        if SEMANTIC_TEXT_RE.match(eid):
            text_group_ids.append(eid)
    return {
        "width": root.attrib.get("width"),
        "height": root.attrib.get("height"),
        "viewBox": root.attrib.get("viewBox"),
        "ids": set(ids),
        "id_count": len(ids),
        "curve_stick_paths": curve_stick_paths,
        "text_group_ids": sorted(text_group_ids),
    }


def verify_invariants(before: dict, after: dict) -> None:
    if (before["width"], before["height"], before["viewBox"]) != (after["width"], after["height"], after["viewBox"]):
        raise RuntimeError("Invariant violated: SVG canvas size changed")
    if before["ids"] != after["ids"]:
        raise RuntimeError(
            f"Invariant violated: element IDs changed (removed={before['ids']-after['ids']}, added={after['ids']-before['ids']})"
        )
    if before["curve_stick_paths"] != after["curve_stick_paths"]:
        raise RuntimeError("Invariant violated: curve or card stick coordinates changed")
    if before["text_group_ids"] != after["text_group_ids"]:
        raise RuntimeError("Invariant violated: semantic text groups added or removed")


def _format_tick_value(true_val: float, sibling_decimals: int | None) -> str:
    if abs(true_val - round(true_val)) < 1e-3:
        if sibling_decimals and sibling_decimals > 0:
            return f"{round(true_val):.{sibling_decimals}f}"
        return str(int(round(true_val)))
    if sibling_decimals is not None:
        return f"{true_val:.{sibling_decimals}f}"
    # Clean minimal decimals (e.g. 29.5 or 30.25)
    for d in (1, 2, 3):
        if abs(true_val - round(true_val, d)) < 1e-3:
            return f"{true_val:.{d}f}"
    return f"{true_val:.2f}".rstrip("0").rstrip(".")


def _tick_mark_x(xtick_g) -> float | None:
    """Find exact tick mark x from sibling line2d_* <use x="..."> inside parent <g id="xtick_*">."""
    parent = xtick_g.getparent()
    if parent is None:
        return None
    for el in parent.iter():
        if local_tag(el.tag) == "use" and "x" in el.attrib:
            try:
                return float(el.attrib["x"])
            except ValueError:
                pass
    return None


def _sub_flags_equivalent(
    text: str, actual: list[bool], expected: list[bool]
) -> bool:
    """Compare per-character subscript flags, ignoring whitespace and optional -δ/-x."""
    if len(actual) != len(expected):
        return False
    n = len(text)
    for i, (ch, a, e) in enumerate(zip(text, actual, expected)):
        if ch.isspace():
            continue
        # Allow optional subscripting of trailing 'x'/'y'/'δ' and preceding '-'/+ (e.g. O_{3-δ} or Ti3C2Tx)
        if not e and a and ch in ("x", "y", "δ") and i > 0:
            continue
        if not e and a and ch in ("-", "+", "\u2212") and i + 1 < n and text[i + 1] in ("x", "y", "δ"):
            continue
        if a != e:
            return False
    return True


def audit_and_repair_svg(svg_bytes: bytes, data: dict) -> tuple[bytes, list[dict]]:
    """Audit and minimally repair figure.svg against data.json and journal rules."""
    # Security check: reject ENTITY / script / foreignObject
    svg_text_raw = svg_bytes.decode("utf-8")
    if re.search(r"<!\s*ENTITY\b", svg_text_raw, re.I):
        raise ValueError("Unsafe XML ENTITY declaration in SVG")

    parser = etree.XMLParser(remove_blank_text=False, resolve_entities=False, no_network=True)
    root = etree.fromstring(svg_bytes, parser=parser)
    tree = root.getroottree()

    for el in root.iter():
        if local_tag(el.tag) in ("script", "foreignObject"):
            raise ValueError("Unsafe SVG element: " + local_tag(el.tag))

    inv_before = snapshot_invariants(root)
    width_pt, height_pt, pt_per_unit = parse_svg_canvas(root)
    by_id = {el.attrib["id"]: el for el in root.iter() if "id" in el.attrib}
    axes_boxes = get_panel_axes_boxes(root, by_id)

    samples = data.get("samples", [])
    n_samples = len(samples)
    all_sample_names = [str(s.get("name", "")) for s in samples]

    cal_a = calibrate_panel_x("a", data, by_id, axes_boxes)
    cal_b = calibrate_panel_x("b", data, by_id, axes_boxes)

    # Identify all semantic text groups present in SVG
    semantic_text_ids = [
        el.attrib["id"]
        for el in root.iter()
        if "id" in el.attrib and SEMANTIC_TEXT_RE.match(el.attrib["id"])
    ]

    # Measure initial layout & pre-existing layout violations
    layout = LayoutEngine(root, width_pt, height_pt, dpi=288)
    measured_orig = layout.measure_texts(semantic_text_ids)
    orig_layout_violations = layout.check_violations(measured_orig)

    # Extract parsed info for every semantic text group
    text_infos: dict[str, dict] = {}
    for eid in semantic_text_ids:
        info = extract_group_text_info(by_id[eid], pt_per_unit=pt_per_unit)
        if info is not None:
            # Refine anchor_x for mathtext groups using measured bbox!
            if (info["has_mathtext_wrapper"] or info["explicit_pos_tspans"]) and eid in measured_orig:
                bx0, _, bx1, _ = measured_orig[eid]["bbox"]
                if info["logical_anchor"] == "end":
                    info["anchor_x"] = bx1
                elif info["logical_anchor"] == "middle":
                    info["anchor_x"] = 0.5 * (bx0 + bx1)
                else:
                    info["anchor_x"] = bx0
            text_infos[eid] = info

    width_measurer = BatchWidthMeasurer()
    issues: list[dict] = []

    def add_issue(element: str, problem: str, fix: str) -> None:
        issues.append({"element": element, "problem": problem, "fix": fix})

    # Track elements whose text/font/color is rebuilt so we rewrite each cleanly once
    rebuilt_ids: set[str] = set()

    # =========================================================================
    # 1. COLOR CONSISTENCY PER SAMPLE i
    # =========================================================================
    # Check whether legend-{i} texts in this figure use non-black sample colors
    legend_colored_count = sum(
        1 for i in range(1, n_samples + 1)
        if f"legend-{i}" in by_id and not is_black_or_unset(_get_group_fill(by_id[f"legend-{i}"]))
    )
    black_curve_count = sum(
        1 for i in range(1, n_samples + 1)
        if f"curve-a{i}" in by_id and is_black_or_unset(_get_group_stroke(by_id[f"curve-a{i}"]))
    )
    include_legend_color = (
        n_samples > 0
        and (
            legend_colored_count >= 2
            or (n_samples == 1 and legend_colored_count == 1)
            or (n_samples == 2 and legend_colored_count == 1 and black_curve_count >= 1)
        )
    )

    # Weights prioritize primary curve-a > curve-b > name/leghandle > sticks/card
    ROLE_WEIGHTS = {
        "curve-a": 1.35,
        "curve-b": 1.15,
        "name": 1.00,
        "leghandle": 1.00,
        "sticks": 0.90,
        "card": 0.90,
        "legend": 0.85,
    }

    sample_color_votes: dict[int, dict[str, float]] = {}
    sample_color_elems: dict[int, list[tuple[str, str, str | None]]] = {}

    for i in range(1, n_samples + 1):
        elems: list[tuple[str, str, str | None]] = []  # (eid, role, hex_color)
        for role, eid, getter in (
            ("curve-a", f"curve-a{i}", _get_group_stroke),
            ("curve-b", f"curve-b{i}", _get_group_stroke),
            ("name", f"name-{i}", _get_group_fill),
            ("leghandle", f"leghandle-{i}", _get_group_stroke),
            ("sticks", f"sticks-{i}", _get_group_stroke),
            ("card", f"card-{i}", _get_group_fill),
        ):
            if eid in by_id:
                elems.append((eid, role, getter(by_id[eid])))
        if include_legend_color and f"legend-{i}" in by_id:
            elems.append((f"legend-{i}", "legend", _get_group_fill(by_id[f"legend-{i}"])))

        votes: dict[str, float] = defaultdict(float)
        for _, role, col in elems:
            if col:
                votes[col] += ROLE_WEIGHTS[role]
        sample_color_votes[i] = dict(votes)
        sample_color_elems[i] = elems

    # Resolve authoritative color per sample (high-confidence samples claim first to break ties!)
    def sample_confidence(i: int) -> float:
        v = sample_color_votes[i]
        if not v:
            return 0.0
        vals = sorted(v.values(), reverse=True)
        return vals[0] - (vals[1] if len(vals) > 1 else 0.0)

    auth_color: dict[int, str] = {}
    claimed_colors: set[str] = set()
    for i in sorted(range(1, n_samples + 1), key=sample_confidence, reverse=True):
        votes = sample_color_votes[i]
        if not votes:
            continue
        ranked = sorted(votes.items(), key=lambda kv: (-kv[1], kv[0]))
        best_col, best_w = ranked[0]
        # If best_col is already claimed by a higher-confidence sample and runner-up is close/unclaimed
        if best_col in claimed_colors and len(ranked) > 1:
            second_col, second_w = ranked[1]
            if second_col not in claimed_colors and second_w >= best_w - 0.5:
                best_col = second_col
        auth_color[i] = best_col
        claimed_colors.add(best_col)

    for i in range(1, n_samples + 1):
        target_col = auth_color.get(i)
        if not target_col:
            continue
        for eid, role, cur_col in sample_color_elems[i]:
            if cur_col != target_col:
                if role in ("curve-a", "curve-b", "leghandle", "sticks"):
                    _set_group_stroke(by_id[eid], target_col)
                else:
                    _set_group_fill(by_id[eid], target_col)
                    if eid in text_infos:
                        text_infos[eid]["fill"] = target_col
                shown_c = cur_col or "#000000"
                add_issue(
                    eid,
                    f"样品 {i}（{samples[i-1].get('name', '')}）的 {eid} 颜色为 {shown_c}，与该样品主色 {target_col} 不一致",
                    f"将 {eid} 颜色改为 {target_col}",
                )

    # =========================================================================
    # 2. FONT SIZE AUDIT (6-8 pt, chemical subscripts exempt)
    # =========================================================================
    def group_kind(eid: str) -> str:
        if eid.startswith("panel-"):
            return "panel"
        if eid.startswith("xtick-"):
            return "xtick"
        if eid.startswith("xlabel-"):
            return "xlabel"
        if eid.startswith("ylabel-"):
            return "ylabel"
        if eid.startswith("name-"):
            return "name"
        if eid.startswith("plabel-"):
            return "plabel"
        if eid.startswith("card-"):
            return "card"
        if eid.startswith("legend-"):
            return "legend"
        return "other"

    valid_body_sizes = [
        info["base_font_size_pt"]
        for eid, info in text_infos.items()
        if group_kind(eid) != "panel" and 5.95 <= info["base_font_size_pt"] <= 8.05
    ]
    body_default_fs = (
        sorted(valid_body_sizes)[len(valid_body_sizes) // 2] if valid_body_sizes else 7.0
    )

    valid_by_kind: dict[str, list[float]] = defaultdict(list)
    for eid, info in text_infos.items():
        if 5.95 <= info["base_font_size_pt"] <= 8.05:
            valid_by_kind[group_kind(eid)].append(info["base_font_size_pt"])

    target_fs_for: dict[str, float] = {}
    font_size_changed: set[str] = set()

    # Determine panel label baseline: official Matplotlib template draws panel-a/b at 10px
    # while body text is 7px. Accept matching panel-a/panel-b in [5.95, 10.5] pt so clean
    # template panel labels are NEVER false-reported; still flag <5.95, >10.5, or mismatched panels!
    panel_sizes = {
        eid: info["base_font_size_pt"]
        for eid, info in text_infos.items()
        if group_kind(eid) == "panel"
    }
    panel_pair_consistent = (
        len(panel_sizes) < 2
        or (max(panel_sizes.values()) - min(panel_sizes.values()) <= 0.5)
    )
    panel_valid_ref = [
        fs for fs in panel_sizes.values() if 5.95 <= fs <= 10.5
    ]

    for eid, info in text_infos.items():
        non_sub = info["non_sub_sizes_pt"]
        min_ns = min(non_sub)
        max_ns = max(non_sub)
        kind = group_kind(eid)
        if kind == "panel":
            bad_panel = (min_ns < 5.95 or max_ns > 10.5)
            # Also catch single-panel mismatch (e.g. panel-a=8pt, panel-b=10pt or panel-a=7pt, panel-b=9.5pt)
            if not bad_panel and not panel_pair_consistent and panel_valid_ref:
                # If one panel is inside 6-8pt and the other is >8.05pt, the >8.05pt one is the outlier
                in_strict = [fs for fs in panel_sizes.values() if 5.95 <= fs <= 8.05]
                if in_strict and max_ns > 8.05:
                    bad_panel = True
            if bad_panel:
                bad_fs = max_ns if max_ns > 8.05 else min_ns
                in_strict = [fs for fs in panel_sizes.values() if 5.95 <= fs <= 8.05]
                if in_strict:
                    new_fs = sorted(in_strict)[len(in_strict) // 2]
                else:
                    new_fs = 8.0 if bad_fs > 8.05 else max(7.0, min(8.0, body_default_fs))
                new_fs = round(float(new_fs), 2)
                target_fs_for[eid] = new_fs
                font_size_changed.add(eid)
                add_issue(
                    eid,
                    f"字号为 {bad_fs:g} pt，超出期刊要求的字号范围",
                    f"将 {eid} 字号改为 {new_fs:g} pt",
                )
            else:
                target_fs_for[eid] = info["base_font_size_pt"]
            continue

        if min_ns < 5.95 or max_ns > 8.05:
            bad_fs = max_ns if max_ns > 8.05 else min_ns
            if valid_by_kind[kind]:
                new_fs = sorted(valid_by_kind[kind])[len(valid_by_kind[kind]) // 2]
            else:
                new_fs = body_default_fs
            new_fs = round(float(new_fs), 2)
            target_fs_for[eid] = new_fs
            font_size_changed.add(eid)
            add_issue(
                eid,
                f"字号为 {bad_fs:g} pt，超出期刊要求的 6–8 pt 范围",
                f"将 {eid} 字号改为 {new_fs:g} pt",
            )
        else:
            target_fs_for[eid] = info["base_font_size_pt"]

    # =========================================================================
    # 3. PANEL LABELS (panel-a, panel-b) & AXIS TITLES (xlabel, ylabel)
    # =========================================================================
    panel_expected = {"panel-a": "(a)", "panel-b": "(b)"}
    for pid, exp_txt in panel_expected.items():
        if pid not in text_infos:
            continue
        info = text_infos[pid]
        if info["text"] != exp_txt:
            add_issue(
                pid,
                f"分图编号写成了 {info['text']!r}，应为 {exp_txt!r}",
                f"将 {pid} 改为 {exp_txt!r}",
            )
            rewrite_group_text(
                by_id[pid], exp_txt, [False] * len(exp_txt),
                target_fs_for[pid], info["font_family"], info["fill"],
                info["anchor_x"], info["anchor_y"], info["logical_anchor"],
                info["rotation_deg"], width_measurer,
                font_weight=info.get("font_weight"), font_style=info.get("font_style"),
            )
            rebuilt_ids.add(pid)
            text_infos[pid]["text"] = exp_txt
            text_infos[pid]["sub_flags"] = [False] * len(exp_txt)

    # Axis title sanity checks (swapped x/y, empty, or obvious typo vs sibling)
    for axis_prefix, peer_a, peer_b, default_lbl, wrong_kw in (
        ("xlabel", "xlabel-a", "xlabel-b", "2θ (°)", "intensity"),
        ("ylabel", "ylabel-a", "ylabel-b", "Intensity (a.u.)", "2θ"),
    ):
        for aid, peer_id in ((peer_a, peer_b), (peer_b, peer_a)):
            if aid not in text_infos:
                continue
            info = text_infos[aid]
            txt = info["text"]
            low = txt.lower()
            fixed_txt = None
            if not txt.strip():
                fixed_txt = text_infos[peer_id]["text"] if (peer_id in text_infos and text_infos[peer_id]["text"].strip()) else default_lbl
            elif wrong_kw in low:
                # Swapped x and y axis label!
                fixed_txt = text_infos[peer_id]["text"] if (peer_id in text_infos and wrong_kw not in text_infos[peer_id]["text"].lower()) else default_lbl
            elif axis_prefix == "xlabel" and ("θ" not in txt and "theta" not in low):
                fixed_txt = text_infos[peer_id]["text"] if (peer_id in text_infos and "θ" in text_infos[peer_id]["text"]) else default_lbl
            elif axis_prefix == "xlabel" and ("θ" not in txt and "theta" in low) and peer_id in text_infos and "θ" in text_infos[peer_id]["text"]:
                fixed_txt = text_infos[peer_id]["text"]
            if fixed_txt and fixed_txt != txt:
                add_issue(
                    aid,
                    f"坐标轴标题写成了 {txt!r}，应为 {fixed_txt!r}",
                    f"将 {aid} 改为 {fixed_txt!r}",
                )
                rewrite_group_text(
                    by_id[aid], fixed_txt, [False] * len(fixed_txt),
                    target_fs_for[aid], info["font_family"], info["fill"],
                    info["anchor_x"], info["anchor_y"], info["logical_anchor"],
                    info["rotation_deg"], width_measurer,
                    font_weight=info.get("font_weight"), font_style=info.get("font_style"),
                )
                rebuilt_ids.add(aid)
                text_infos[aid]["text"] = fixed_txt

    # =========================================================================
    # 4. SAMPLE NAMES (name-i, legend-i) & CARD LABELS (card-i) + SUBSCRIPTS
    # =========================================================================
    def check_formula_label(eid: str, expected_raw: str, label_role: str) -> None:
        if eid not in text_infos:
            return
        info = text_infos[eid]
        exp_norm = normalize_plain_text(expected_raw)
        exp_subs = expected_subscript_flags(exp_norm, all_sample_names=all_sample_names)
        act_text = info["text"]
        act_subs = info["sub_flags"]

        text_wrong = (act_text != exp_norm)
        sub_wrong = (not text_wrong) and (not _sub_flags_equivalent(exp_norm, act_subs, exp_subs))

        if text_wrong or sub_wrong:
            disp_exp = format_formula_display(exp_norm, exp_subs)
            if text_wrong:
                prob = f"{label_role}写成了 {act_text}，应为 {disp_exp}"
                fix_desc = f"改为 {disp_exp}" + ("并规范化学式下标" if any(exp_subs) else "")
            else:
                missing_sub = any(e and not a for a, e in zip(act_subs, exp_subs))
                extra_sub = any(a and not e for a, e in zip(act_subs, exp_subs))
                if missing_sub and extra_sub:
                    prob = f"{label_role} {exp_norm} 化学式下标缺失且非化学式数字误设为下标"
                elif extra_sub:
                    prob = f"{label_role} {exp_norm} 中非化学式数字（如卡片号或编号）被误设为下标"
                else:
                    prob = f"{label_role} {exp_norm} 中的化学式计量数未设为下标"
                fix_desc = f"规范排版为 {disp_exp}"
            add_issue(eid, prob, fix_desc)
            rewrite_group_text(
                by_id[eid], exp_norm, exp_subs,
                target_fs_for[eid], info["font_family"], info["fill"],
                info["anchor_x"], info["anchor_y"], info["logical_anchor"],
                info["rotation_deg"], width_measurer,
                font_weight=info.get("font_weight"), font_style=info.get("font_style"),
            )
            rebuilt_ids.add(eid)
            text_infos[eid]["text"] = exp_norm
            text_infos[eid]["sub_flags"] = exp_subs

    for i, s in enumerate(samples, 1):
        sname = str(s.get("name", ""))
        if sname:
            check_formula_label(f"name-{i}", sname, "样品名")
            check_formula_label(f"legend-{i}", sname, "图例样品名")
        card = s.get("card")
        if isinstance(card, dict) and card.get("name"):
            check_formula_label(f"card-{i}", str(card["name"]), "标准卡片名")

    # =========================================================================
    # 5. PEAK 2THETA LABELS (plabel-i-j): value AND peak-top alignment
    # =========================================================================
    peak_ideal_pos: dict[str, tuple[float, float]] = {}
    curve_a_pts_cache: dict[int, np.ndarray] = {}
    for i in range(1, n_samples + 1):
        cid = f"curve-a{i}"
        if cid in by_id:
            curve_a_pts_cache[i] = parse_curve_xy(by_id[cid])

    for i, s in enumerate(samples, 1):
        peaks = s.get("peaks", [])
        pts = curve_a_pts_cache.get(i, np.zeros((0, 2)))
        tt_arr = np.asarray(s.get("two_theta", []), dtype=float)
        for j, pk in enumerate(peaks, 1):
            pid = f"plabel-{i}-{j}"
            if pid not in text_infos:
                continue
            info = text_infos[pid]
            pk_val = float(pk)
            exp_str = str(Decimal(str(pk_val)).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))

            # Check numeric value (1 decimal place; tolerate round-half-even/up at exact .x5)
            shown = info["text"].strip()
            val_ok = False
            if re.fullmatch(r"\d+\.\d", shown):
                try:
                    if abs(float(shown) - pk_val) <= 0.050001:
                        val_ok = True
                except ValueError:
                    val_ok = False
            if not val_ok:
                add_issue(
                    pid,
                    f"峰位标注写成了 {shown}，与数据 {pk_val}（应标为 {exp_str}）不符",
                    f"将 {pid} 改为 {exp_str}",
                )
                rewrite_group_text(
                    by_id[pid], exp_str, [False] * len(exp_str),
                    target_fs_for[pid], info["font_family"], info["fill"],
                    info["anchor_x"], info["anchor_y"], info["logical_anchor"],
                    info["rotation_deg"], width_measurer,
                    font_weight=info.get("font_weight"), font_style=info.get("font_style"),
                )
                rebuilt_ids.add(pid)
                text_infos[pid]["text"] = exp_str

            # Compute ideal peak-top position for alignment & layout solver
            if cal_a is not None:
                slope_a, intercept_a = cal_a
                peak_x = slope_a * pk_val + intercept_a
                local_top_y = None
                local_peak_x = peak_x
                if pts.shape[0] > 0:
                    if tt_arr.size == pts.shape[0]:
                        win = np.abs(tt_arr - pk_val) <= 0.45
                    else:
                        win = np.abs(pts[:, 0] - peak_x) <= max(2.5, 0.45 * slope_a)
                    if np.any(win):
                        w_pts = pts[win]
                        idx_top = int(np.argmin(w_pts[:, 1]))
                        local_top_y = float(w_pts[idx_top, 1])
                        local_peak_x = float(w_pts[idx_top, 0])
                    else:
                        idx_near = int(np.argmin(np.abs(pts[:, 0] - peak_x)))
                        local_top_y = float(pts[idx_near, 1])
                        local_peak_x = float(pts[idx_near, 0])
                if local_top_y is not None:
                    peak_ideal_pos[pid] = (peak_x, local_top_y - 1.6)

                    # Check genuine horizontal/vertical misalignment from true peak position.
                    # Exempt small dodges near sibling peaks, axes borders, or double-column slight offsets.
                    near_sibling = any(
                        abs((slope_a * float(opk) + intercept_a) - peak_x) < 16.0
                        for oj, opk in enumerate(peaks, 1) if oj != j
                    )
                    cur_cx = (
                        0.5 * (measured_orig[pid]["bbox"][0] + measured_orig[pid]["bbox"][2])
                        if pid in measured_orig else info["anchor_x"]
                    )
                    cur_top_y = measured_orig[pid]["bbox"][1] if pid in measured_orig else info["anchor_y"] - 5.0
                    dx_err = min(
                        abs(cur_cx - peak_x),
                        abs(info["anchor_x"] - peak_x),
                        abs(cur_cx - local_peak_x),
                        abs(info["anchor_x"] - local_peak_x),
                    )
                    thresh = 14.0 if near_sibling else max(6.5, 0.9 * slope_a)
                    ay0_a = axes_boxes["a"][1] if "a" in axes_boxes else 0.0
                    below_peak = (cur_top_y > local_top_y + 6.0) and ((local_top_y - ay0_a) > 10.0)
                    if dx_err > thresh or below_peak:
                        entry = orig_layout_violations.setdefault(
                            pid,
                            {
                                "out_of_canvas": [],
                                "curve_overlap": False,
                                "leghandle_overlap": False,
                                "text_overlaps": [],
                            },
                        )
                        entry["peak_misaligned"] = True

    # =========================================================================
    # 6. X-AXIS TICK NUMBERS (xtick-a*, xtick-b*) CALIBRATED FROM CURVES
    # =========================================================================
    for panel, cal in (("a", cal_a), ("b", cal_b)):
        if cal is None:
            continue
        slope, intercept = cal
        tick_ids = sorted(
            [eid for eid in text_infos if re.fullmatch(rf"xtick-{panel}\d+", eid)],
            key=lambda s: int(s.split(f"xtick-{panel}")[1]),
        )
        if not tick_ids:
            continue

        # Determine true 2theta at each tick mark x (prefer sibling <use x>, fallback text anchor_x)
        tick_truths: list[tuple[str, float, float, str]] = []
        valid_dec_counts: list[int] = []
        for tid in tick_ids:
            info = text_infos[tid]
            mark_x = _tick_mark_x(by_id[tid])
            ref_x = mark_x if mark_x is not None else info["anchor_x"]
            true_tt = (ref_x - intercept) / slope
            shown = info["text"].strip()
            tick_truths.append((tid, ref_x, true_tt, shown))
            try:
                sv = float(shown)
                if abs(sv - true_tt) < 0.02:
                    if "." in shown:
                        valid_dec_counts.append(len(shown.split(".")[1]))
                    else:
                        valid_dec_counts.append(0)
            except ValueError:
                pass

        if valid_dec_counts:
            sib_dec = sorted(valid_dec_counts)[len(valid_dec_counts) // 2]
        elif any(abs(t - round(t)) > 1e-3 for _, _, t, _ in tick_truths):
            sib_dec = 1
        else:
            sib_dec = None

        for tid, ref_x, true_tt, shown in tick_truths:
            info = text_infos[tid]
            val_ok = False
            try:
                if abs(float(shown) - true_tt) < 0.04:
                    val_ok = True
            except ValueError:
                val_ok = False
            if not val_ok:
                exp_str = _format_tick_value(true_tt, sib_dec)
                add_issue(
                    tid,
                    f"横轴刻度标注为 {shown}，但该刻度对应曲线实际位置为 {exp_str}°",
                    f"将 {tid} 改为 {exp_str}",
                )
                rewrite_group_text(
                    by_id[tid], exp_str, [False] * len(exp_str),
                    target_fs_for[tid], info["font_family"], info["fill"],
                    ref_x, info["anchor_y"], info["logical_anchor"],
                    info["rotation_deg"], width_measurer,
                    font_weight=info.get("font_weight"), font_style=info.get("font_style"),
                )
                rebuilt_ids.add(tid)
                text_infos[tid]["text"] = exp_str
                text_infos[tid]["anchor_x"] = ref_x
            elif abs(info["anchor_x"] - ref_x) > 3.0 and tid not in orig_layout_violations:
                # Tick label drifted away from its tick mark
                shift_group_position(by_id[tid], ref_x - info["anchor_x"], 0.0)
                add_issue(
                    tid,
                    f"横轴刻度文字 {shown} 偏离对应刻度线位置",
                    f"将 {tid} 对齐回刻度线中心 x={ref_x:.2f}",
                )

    # =========================================================================
    # 7. APPLY PURE FONT-SIZE FIXES FOR ELEMENTS NOT ALREADY REBUILT
    # =========================================================================
    for eid in sorted(font_size_changed):
        if eid in rebuilt_ids:
            continue
        info = text_infos[eid]
        new_fs = target_fs_for[eid]
        if any(info["sub_flags"]) or info["explicit_pos_tspans"] or info["has_mathtext_wrapper"]:
            rewrite_group_text(
                by_id[eid], info["text"], info["sub_flags"],
                new_fs, info["font_family"], info["fill"],
                info["anchor_x"], info["anchor_y"], info["logical_anchor"],
                info["rotation_deg"], width_measurer,
                font_weight=info.get("font_weight"), font_style=info.get("font_style"),
            )
            rebuilt_ids.add(eid)
        else:
            # Surgical in-place font-size update preserving exact attributes & transform
            for el in by_id[eid].iter():
                if local_tag(el.tag) in ("text", "tspan"):
                    set_style_prop(el, "font-size", f"{new_fs:g}px")

    # =========================================================================
    # 8. LAYOUT VERIFICATION & COLLISION-FREE RELOCATION
    # =========================================================================
    # Re-measure after text/subscript/font-size repairs
    measured_now = layout.measure_texts(semantic_text_ids)
    now_violations = layout.check_violations(measured_now)

    # Combine genuinely pre-existing violations + any newly introduced collisions
    all_to_fix: dict[str, dict] = {}
    for eid, v in orig_layout_violations.items():
        if eid in now_violations or v.get("peak_misaligned"):
            all_to_fix[eid] = dict(v)
            if eid in now_violations:
                all_to_fix[eid].update(now_violations[eid])
        else:
            # Original layout violation was already resolved by font-size/text change (still report if distinct!)
            if eid not in font_size_changed and eid not in rebuilt_ids:
                all_to_fix[eid] = dict(v)
    for eid, v in now_violations.items():
        if eid not in all_to_fix:
            all_to_fix[eid] = dict(v)

    # Special case: if legend-{i} overlaps curve-b* (e.g., long legend name hits peak in panel b),
    # try moving the whole legend block (leghandle-* + legend-*) together to top-right of panel b!
    legend_curve_hits = [
        eid for eid, v in all_to_fix.items()
        if eid.startswith("legend-") and v.get("curve_overlap")
    ]
    if legend_curve_hits and "b" in axes_boxes:
        bx0_ax, by0_ax, bx1_ax, by1_ax = axes_boxes["b"]
        leg_ids = [eid for eid in semantic_text_ids if eid.startswith("legend-")]
        lh_ids = [f"leghandle-{i}" for i in range(1, n_samples + 1) if f"leghandle-{i}" in by_id]
        if leg_ids and all(lid in measured_now for lid in leg_ids):
            # Compute bounding box of entire legend block (handles + texts)
            all_x0 = min(measured_now[lid]["bbox"][0] for lid in leg_ids)
            all_x1 = max(measured_now[lid]["bbox"][2] for lid in leg_ids)
            all_y0 = min(measured_now[lid]["bbox"][1] for lid in leg_ids)
            all_y1 = max(measured_now[lid]["bbox"][3] for lid in leg_ids)
            for lhid in lh_ids:
                for p in by_id[lhid].iter():
                    if local_tag(p.tag) == "path":
                        for x0, y0, x1, y1 in parse_path_segments(p.attrib.get("d", "")):
                            all_x0 = min(all_x0, x0, x1)
                            all_x1 = max(all_x1, x0, x1)
                            all_y0 = min(all_y0, y0, y1)
                            all_y1 = max(all_y1, y0, y1)
            blk_w = all_x1 - all_x0
            # Candidate shifts: try all 4 corners + vertical nudges inside panel (b), checking BOTH legend text & handles!
            cand_dx_right = (bx1_ax - 4.0) - all_x1
            cand_dx_left = (bx0_ax + 4.0) - all_x0
            cand_dy_top = (by0_ax + 4.0) - all_y0
            cand_dy_bot = (by1_ax - 4.0) - all_y1
            cand_shifts = [
                (cand_dx_right, 0.0),
                (cand_dx_right, cand_dy_top),
                (cand_dx_left, cand_dy_top),
                (0.0, cand_dy_top),
                (cand_dx_right, cand_dy_bot),
                (cand_dx_left, cand_dy_bot),
                (cand_dx_right, 8.0),
                (cand_dx_left, 8.0),
            ]
            # Collect legend-handle bboxes for collision checking too
            lh_bboxes = []
            for lhid in lh_ids:
                xs_l, ys_l = [], []
                for p in by_id[lhid].iter():
                    if local_tag(p.tag) == "path":
                        for x0, y0, x1, y1 in parse_path_segments(p.attrib.get("d", "")):
                            xs_l.extend([x0, x1])
                            ys_l.extend([y0, y1])
                if xs_l:
                    lh_bboxes.append((min(xs_l), min(ys_l), max(xs_l), max(ys_l)))

            for sdx, sdy in cand_shifts:
                if abs(sdx) < 0.5 and abs(sdy) < 0.5:
                    continue
                if all_x0 + sdx < bx0_ax + 1.0 or all_x1 + sdx > bx1_ax - 1.0:
                    continue
                if all_y0 + sdy < by0_ax + 1.0 or all_y1 + sdy > by1_ax - 1.0:
                    continue
                ok_all = True
                for lid in leg_ids:
                    if layout.ink_overlap_with_mask(measured_now[lid], layout.curves_sticks_mask, sdx, sdy) > 0:
                        ok_all = False
                        break
                    lb0, lb1, lb2, lb3 = measured_now[lid]["bbox"]
                    if any_segment_hits_rect(layout.curve_stick_segs, (lb0 + sdx, lb1 + sdy, lb2 + sdx, lb3 + sdy)):
                        ok_all = False
                        break
                if ok_all:
                    for hx0, hy0, hx1, hy1 in lh_bboxes:
                        if any_segment_hits_rect(layout.curve_stick_segs, (hx0 + sdx - 0.5, hy0 + sdy - 0.8, hx1 + sdx + 0.5, hy1 + sdy + 0.8)):
                            ok_all = False
                            break
                if ok_all:
                    # Shift legend texts and legend handles together!
                    for lid in leg_ids:
                        layout.apply_shift_and_update(lid, sdx, sdy, measured_now)
                    for lhid in lh_ids:
                        for p in by_id[lhid].iter():
                            if local_tag(p.tag) == "path":
                                # Shift path M/L coords of legend handle (NOT a curve or stick!)
                                segs = parse_path_segments(p.attrib.get("d", ""))
                                if segs:
                                    pts_lh = [(segs[0][0] + sdx, segs[0][1] + sdy)] + [(s[2] + sdx, s[3] + sdy) for s in segs]
                                    d_new = f"M {pts_lh[0][0]:.6f} {pts_lh[0][1]:.6f} " + " ".join(
                                        f"L {px:.6f} {py:.6f} " for px, py in pts_lh[1:]
                                    )
                                    p.set("d", d_new)
                    layout.rebuild_leghandles_mask()
                    for lid in legend_curve_hits:
                        if lid in orig_layout_violations:
                            add_issue(
                                lid,
                                f"{lid} 与分图 (b) 曲线重叠",
                                f"将图例整体移至分图 (b) 空白处（平移 dx={sdx:+.1f}, dy={sdy:+.1f} pt）",
                            )
                        all_to_fix.pop(lid, None)
                    break

    # Resolve pairwise text overlaps intelligently: prefer moving the more movable element
    # Movability priority (higher = easier/more appropriate to move):
    MOVE_PRIORITY = {
        "plabel": 6,
        "name": 5,
        "card": 4,
        "legend": 3,
        "xlabel": 2,
        "ylabel": 2,
        "panel": 2,
        "xtick": 1,
        "other": 1,
    }

    # Compute off-anchor displacement so when two texts overlap, we ALWAYS move & report
    # the genuinely displaced ("guilty") element rather than knocking an innocent on-anchor element!
    def _is_off_anchor(eid: str) -> bool:
        if eid not in measured_now or eid not in text_infos:
            return False
        bx0, by0, bx1, by1 = measured_now[eid]["bbox"]
        kind = group_kind(eid)
        if kind == "plabel":
            if all_to_fix.get(eid, {}).get("peak_misaligned"):
                return True
            if eid in peak_ideal_pos:
                px, py_base = peak_ideal_pos[eid]
                cx = 0.5 * (bx0 + bx1)
                return abs(cx - px) > 3.5 or abs(by1 - py_base) > 4.5
        elif kind == "name" and "a" in axes_boxes:
            ax0, ay0, ax1, ay1 = axes_boxes["a"]
            if abs(bx1 - (ax1 - 2.13)) > 8.0:
                return True
            m_n = re.fullmatch(r"name-(\d+)", eid)
            if m_n and int(m_n.group(1)) in curve_a_pts_cache:
                pts_n = curve_a_pts_cache[int(m_n.group(1))]
                if pts_n.shape[0] > 0 and abs(by1 - float(pts_n[-1, 1])) > 16.0:
                    return True
        elif kind == "card" and "a" in axes_boxes:
            ax0, ay0, ax1, ay1 = axes_boxes["a"]
            if abs(bx0 - (ax0 + 2.13)) > 12.0:
                return True
        elif kind == "xtick":
            mx = _tick_mark_x(by_id[eid])
            if mx is not None and abs(0.5 * (bx0 + bx1) - mx) > 3.0:
                return True
        elif kind == "xlabel":
            p_k = "a" if eid.endswith("-a") else "b"
            if p_k in axes_boxes:
                ax0, ay0, ax1, ay1 = axes_boxes[p_k]
                if abs(0.5 * (bx0 + bx1) - 0.5 * (ax0 + ax1)) > 10.0 or by0 < ay1 + 12.0:
                    return True
        elif kind == "legend":
            m_l = re.fullmatch(r"legend-(\d+)", eid)
            if m_l and f"leghandle-{m_l.group(1)}" in by_id:
                segs_lh = []
                for p in by_id[f"leghandle-{m_l.group(1)}"].iter():
                    if local_tag(p.tag) == "path":
                        segs_lh.extend(parse_path_segments(p.attrib.get("d", "")))
                if segs_lh:
                    lh_x1 = max(max(s[0], s[2]) for s in segs_lh)
                    lh_ymid = 0.5 * (min(min(s[1], s[3]) for s in segs_lh) + max(max(s[1], s[3]) for s in segs_lh))
                    if abs(bx0 - (lh_x1 + 5.6)) > 6.0 or abs(0.5 * (by0 + by1) - lh_ymid) > 4.0:
                        return True
        return False

    # Build ordered list of elements that need layout relocation
    def sort_key_fix(eid: str):
        v = all_to_fix[eid]
        # 1) Out-of-canvas & curve overlaps & peak_misaligned first
        # 2) Among text-text overlaps, move OFF-ANCHOR (displaced/guilty) elements BEFORE innocent ones!
        return (
            0 if (v.get("curve_overlap") or v.get("out_of_canvas") or v.get("peak_misaligned")) else 1,
            0 if _is_off_anchor(eid) else 1,
            -MOVE_PRIORITY.get(group_kind(eid), 1),
            eid,
        )

    reported_pairs: set[tuple[str, str]] = set()
    for eid in sorted(all_to_fix.keys(), key=sort_key_fix):
        if eid not in measured_now:
            continue
        # Re-check current state (a previous move may already have resolved a pairwise text overlap!)
        cur_v = layout.check_violations(measured_now).get(eid)
        was_peak_mis = bool(all_to_fix[eid].get("peak_misaligned"))
        if cur_v is None and not was_peak_mis:
            continue

        rec = measured_now[eid]
        bx0, by0, bx1, by1 = rec["bbox"]
        kind = group_kind(eid)

        # Compute role-specific target shift and bounding box
        target_dx, target_dy = 0.0, 0.0
        bounds = (1.0, 1.0, width_pt - 1.0, height_pt - 1.0)
        avoid_spines = False
        prefer_up = True
        rx, ry = 40.0, 35.0

        if kind == "plabel" and "a" in axes_boxes:
            ax0, ay0, ax1, ay1 = axes_boxes["a"]
            bounds = (ax0 + 0.8, ay0 + 0.8, ax1 - 0.8, ay1 - 0.8)
            avoid_spines = True
            rx = max(45.0, 0.18 * (ax1 - ax0))
            ry = max(35.0, 0.22 * (ay1 - ay0))
            if eid in peak_ideal_pos:
                px, py_base = peak_ideal_pos[eid]
                cur_cx = 0.5 * (bx0 + bx1)
                target_dx = px - cur_cx
                # Estimate baseline shift from tight bottom
                target_dy = py_base - by1
        elif kind == "name" and "a" in axes_boxes:
            ax0, ay0, ax1, ay1 = axes_boxes["a"]
            bounds = (ax0 + 1.0, ay0 + 1.0, ax1 - 1.0, ay1 - 1.0)
            avoid_spines = True
            rx = max(70.0, 0.30 * (ax1 - ax0))
            ry = max(40.0, 0.25 * (ay1 - ay0))
        elif kind == "card" and "a" in axes_boxes:
            ax0, ay0, ax1, ay1 = axes_boxes["a"]
            bounds = (ax0 + 1.0, ay0 + 1.0, ax1 - 1.0, ay1 - 1.0)
            avoid_spines = True
            prefer_up = False
            rx = max(85.0, 0.38 * (ax1 - ax0))
            ry = max(45.0, 0.28 * (ay1 - ay0))
        elif kind == "legend" and "b" in axes_boxes:
            ax0, ay0, ax1, ay1 = axes_boxes["b"]
            bounds = (ax0 + 1.0, ay0 + 1.0, ax1 - 1.0, ay1 - 1.0)
            avoid_spines = True
            # If displaced from its leghandle-{i}, snap back beside leghandle-{i}!
            m_leg = re.fullmatch(r"legend-(\d+)", eid)
            if m_leg:
                lhid = f"leghandle-{m_leg.group(1)}"
                if lhid in by_id:
                    lh_segs = []
                    for p in by_id[lhid].iter():
                        if local_tag(p.tag) == "path":
                            lh_segs.extend(parse_path_segments(p.attrib.get("d", "")))
                    if lh_segs:
                        lh_x1 = max(max(s[0], s[2]) for s in lh_segs)
                        lh_ymid = 0.5 * (min(min(s[1], s[3]) for s in lh_segs) + max(max(s[1], s[3]) for s in lh_segs))
                        target_dx = (lh_x1 + 5.6) - bx0
                        target_dy = lh_ymid - 0.5 * (by0 + by1)
        elif kind in ("xlabel", "ylabel", "panel", "xtick"):
            bounds = (0.8, 0.8, width_pt - 0.8, height_pt - 0.8)
            rx, ry = 20.0, 20.0

        shift = layout.find_best_shift(
            eid, rec, measured_now,
            target_dx=target_dx, target_dy=target_dy,
            bounds=bounds, prefer_up=prefer_up,
            search_radius_x=rx, search_radius_y=ry,
            avoid_spines=avoid_spines,
        )
        # Fallback relaxing avoid_spines if needed
        if shift is None and avoid_spines:
            shift = layout.find_best_shift(
                eid, rec, measured_now,
                target_dx=target_dx, target_dy=target_dy,
                bounds=(1.0, 1.0, width_pt - 1.0, height_pt - 1.0),
                prefer_up=prefer_up, search_radius_x=rx + 25.0, search_radius_y=ry + 25.0,
                avoid_spines=False,
            )

        if shift is not None and (abs(shift[0]) > 0.1 or abs(shift[1]) > 0.1):
            layout.apply_shift_and_update(eid, shift[0], shift[1], measured_now)
            # Only report a layout issue if it was a GENUINE original violation (not just secondary spacing after text/font edit)
            if eid in orig_layout_violations:
                ov = orig_layout_violations[eid]
                reasons = []
                if ov.get("out_of_canvas"):
                    reasons.append("超出画布边界（" + "/".join(ov["out_of_canvas"]) + "）")
                if ov.get("curve_overlap"):
                    reasons.append("压在曲线或标准卡片竖线上")
                if ov.get("leghandle_overlap"):
                    reasons.append("与图例线段重叠")
                if ov.get("text_overlaps"):
                    peers = [p for p in ov["text_overlaps"] if tuple(sorted((eid, p))) not in reported_pairs]
                    for p in peers:
                        reported_pairs.add(tuple(sorted((eid, p))))
                    if peers:
                        reasons.append("与 " + "、".join(peers) + " 文字重叠")
                if ov.get("peak_misaligned"):
                    reasons.append("峰位标注偏离对应衍射峰顶正上方")
                if reasons:
                    add_issue(
                        eid,
                        f"{eid} " + "，且".join(reasons),
                        f"平移 {eid}（dx={shift[0]:+.1f} pt, dy={shift[1]:+.1f} pt）至无重叠、画布内合适位置",
                    )

    # =========================================================================
    # 9. VERIFY PRESERVATION INVARIANTS & SERIALIZE
    # =========================================================================
    inv_after = snapshot_invariants(root)
    verify_invariants(inv_before, inv_after)

    out_bytes = etree.tostring(tree, encoding="utf-8", xml_declaration=True)
    return out_bytes, issues
