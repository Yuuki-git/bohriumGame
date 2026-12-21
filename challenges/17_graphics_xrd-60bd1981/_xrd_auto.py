#!/usr/bin/env python3
"""Flexible auto-audit and strict-immutability repair helpers for S01 XRD SVGs.

Standard library only. Never modifies experimental curve geometry (d/points) or
element coordinates/transforms; only edits verified leaf text and explicit color
attributes/styles.
"""
from __future__ import annotations

import copy
import hashlib
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from decimal import Decimal, InvalidOperation
from pathlib import Path

sys.dont_write_bytecode = True

SVG_NS = "http://www.w3.org/2000/svg"
GEOM_ATTRS = frozenset((
    "d", "points", "x", "y", "x1", "y1", "x2", "y2",
    "cx", "cy", "r", "rx", "ry", "width", "height",
    "transform", "viewBox", "dx", "dy",
))

CSS_COLORS = {
    "black": "000000", "white": "ffffff", "red": "ff0000", "green": "008000",
    "lime": "00ff00", "blue": "0000ff", "yellow": "ffff00", "cyan": "00ffff",
    "aqua": "00ffff", "magenta": "ff00ff", "fuchsia": "ff00ff",
    "gray": "808080", "grey": "808080", "silver": "c0c0c0",
    "darkgray": "a9a9a9", "darkgrey": "a9a9a9", "lightgray": "d3d3d3",
    "lightgrey": "d3d3d3", "dimgray": "696969", "dimgrey": "696969",
    "maroon": "800000", "olive": "808000", "purple": "800080",
    "teal": "008080", "navy": "000080", "orange": "ffa500",
    "darkorange": "ff8c00", "orangered": "ff4500", "tomato": "ff6347",
    "coral": "ff7f50", "crimson": "dc143c", "darkred": "8b0000",
    "firebrick": "b22222", "indianred": "cd5c5c", "brown": "a52a2a",
    "saddlebrown": "8b4513", "sienna": "a0522d", "chocolate": "d2691e",
    "gold": "ffd700", "goldenrod": "daa520", "darkgoldenrod": "b8860b",
    "darkgreen": "006400", "forestgreen": "228b22", "seagreen": "2e8b57",
    "mediumseagreen": "3cb371", "limegreen": "32cd32", "yellowgreen": "9acd32",
    "darkblue": "00008b", "mediumblue": "0000cd", "royalblue": "4169e1",
    "steelblue": "4682b4", "dodgerblue": "1e90ff", "deepskyblue": "00bfff",
    "skyblue": "87ceeb", "cornflowerblue": "6495ed", "slateblue": "6a5acd",
    "indigo": "4b0082", "blueviolet": "8a2be2", "darkviolet": "9400d3",
    "mediumpurple": "9370db", "violet": "ee82ee", "plum": "dda0dd",
    "orchid": "da70d6", "pink": "ffc0cb", "hotpink": "ff69b4",
    "deeppink": "ff1493", "darkcyan": "008b8b", "cadetblue": "5f9ea0",
    "turquoise": "40e0d0", "darkturquoise": "00ced1", "darkmagenta": "8b008b",
}


def local_tag(tag) -> str:
    if not isinstance(tag, str):
        return ""
    return tag.rsplit("}", 1)[-1]


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def color_key_flexible(value) -> str | None:
    if not isinstance(value, str):
        return None
    s = value.strip().lower()
    if not s or s in ("none", "transparent", "inherit", "currentcolor"):
        return None
    if s in CSS_COLORS:
        return CSS_COLORS[s]
    if re.fullmatch(r"#[0-9a-f]{3}", s):
        return "".join(ch * 2 for ch in s[1:])
    if re.fullmatch(r"#[0-9a-f]{6}", s):
        return s[1:]
    if re.fullmatch(r"#[0-9a-f]{8}", s):
        return s[1:7]
    m = re.fullmatch(r"rgba?\(\s*([0-9.]+%?)\s*,\s*([0-9.]+%?)\s*,\s*([0-9.]+%?)(?:\s*,\s*[0-9.]+%?)?\s*\)", s)
    if m:
        parts = []
        for g in m.groups():
            if g.endswith("%"):
                v = round(float(g[:-1]) * 2.55)
            else:
                v = round(float(g))
            if not 0 <= v <= 255:
                return None
            parts.append(format(v, "02x"))
        return "".join(parts)
    return None


def parse_inline_style(style_str: str) -> list[tuple[str, str]]:
    pairs = []
    if not style_str:
        return pairs
    for chunk in style_str.split(";"):
        chunk = chunk.strip()
        if not chunk or ":" not in chunk:
            continue
        k, v = chunk.split(":", 1)
        pairs.append((k.strip().lower(), v.strip()))
    return pairs


def serialize_inline_style(pairs: list[tuple[str, str]]) -> str:
    return "; ".join(f"{k}: {v}" for k, v in pairs)


def parse_css_rules(svg: ET.Element) -> dict[str, dict[str, str]]:
    rules: dict[str, dict[str, str]] = {}
    for el in svg.iter():
        if local_tag(el.tag) != "style":
            continue
        css = "".join(el.itertext())
        css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
        for m in re.finditer(r"([^{]+)\{([^}]*)\}", css):
            selectors = [s.strip() for s in m.group(1).split(",") if s.strip()]
            props = dict(parse_inline_style(m.group(2)))
            for sel in selectors:
                rules.setdefault(sel, {}).update(props)
    return rules


def own_style_prop(el: ET.Element, prop: str) -> tuple[str | None, str]:
    """Return (value, source_kind) where source_kind is 'style', 'attr', or 'none'."""
    if "style" in el.attrib:
        for k, v in reversed(parse_inline_style(el.attrib["style"])):
            if k == prop:
                return v, "style"
    if prop in el.attrib:
        return el.attrib[prop], "attr"
    return None, "none"


def effective_color(el: ET.Element, prop: str, parent_map: dict, css_rules: dict) -> str | None:
    cur = el
    while cur is not None:
        val, src = own_style_prop(cur, prop)
        if src != "none":
            if val and val.strip().lower() != "inherit":
                return val.strip()
        el_id = cur.attrib.get("id")
        if el_id and f"#{el_id}" in css_rules and prop in css_rules[f"#{el_id}"]:
            return css_rules[f"#{el_id}"][prop]
        cls = cur.attrib.get("class", "")
        for cname in cls.split():
            if f".{cname}" in css_rules and prop in css_rules[f".{cname}"]:
                return css_rules[f".{cname}"][prop]
        tname = local_tag(cur.tag)
        if tname in css_rules and prop in css_rules[tname]:
            return css_rules[tname][prop]
        cur = parent_map.get(cur)
    return None


def set_element_color(el: ET.Element, prop: str, value: str) -> tuple[str, str | None]:
    """Mutate color property cleanly; returns (attr_name_changed, previous_attr_value)."""
    if "style" in el.attrib:
        pairs = parse_inline_style(el.attrib["style"])
        if any(k == prop for k, _ in pairs):
            prev = el.attrib["style"]
            updated = []
            replaced = False
            for k, v in pairs:
                if k == prop and not replaced:
                    updated.append((k, value))
                    replaced = True
                elif k != prop:
                    updated.append((k, v))
            el.set("style", serialize_inline_style(updated))
            return "style", prev
    prev = el.attrib.get(prop)
    el.set(prop, value)
    return prop, prev


def mat_mul(m1: tuple, m2: tuple) -> tuple:
    a1, b1, c1, d1, e1, f1 = m1
    a2, b2, c2, d2, e2, f2 = m2
    return (
        a1 * a2 + c1 * b2,
        b1 * a2 + d1 * b2,
        a1 * c2 + c1 * d2,
        b1 * c2 + d1 * d2,
        a1 * e2 + c1 * f2 + e1,
        b1 * e2 + d1 * f2 + f1,
    )


def apply_mat(m: tuple, x: float, y: float) -> tuple[float, float]:
    a, b, c, d, e, f = m
    return a * x + c * y + e, b * x + d * y + f


def parse_transform(expr: str) -> tuple:
    mat = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)
    if not expr:
        return mat
    for m in re.finditer(r"(translate|scale|rotate|matrix)\s*\(([^)]*)\)", expr):
        kind = m.group(1)
        nums = [float(x) for x in re.findall(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?", m.group(2))]
        if kind == "translate" and nums:
            tx = nums[0]
            ty = nums[1] if len(nums) > 1 else 0.0
            step = (1.0, 0.0, 0.0, 1.0, tx, ty)
        elif kind == "scale" and nums:
            sx = nums[0]
            sy = nums[1] if len(nums) > 1 else sx
            step = (sx, 0.0, 0.0, sy, 0.0, 0.0)
        elif kind == "rotate" and nums:
            ang = math.radians(nums[0])
            ca, sa = math.cos(ang), math.sin(ang)
            if len(nums) >= 3:
                cx, cy = nums[1], nums[2]
                step = mat_mul((1.0, 0.0, 0.0, 1.0, cx, cy), mat_mul((ca, sa, -sa, ca, 0.0, 0.0), (1.0, 0.0, 0.0, 1.0, -cx, -cy)))
            else:
                step = (ca, sa, -sa, ca, 0.0, 0.0)
        elif kind == "matrix" and len(nums) >= 6:
            step = tuple(nums[:6])
        else:
            continue
        mat = mat_mul(mat, step)
    return mat


def _float_attr(el: ET.Element, key: str, default: float = 0.0) -> float:
    raw = el.attrib.get(key)
    if raw is None:
        return default
    m = re.match(r"\s*([-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?)", raw)
    return float(m.group(1)) if m else default


def parse_path_points(d: str) -> list[tuple[float, float]]:
    if not d:
        return []
    tokens = re.findall(r"[MmLlHhVvCcSsQqTtAaZz]|[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?", d)
    pts: list[tuple[float, float]] = []
    cmd = ""
    i = 0
    cx, cy = 0.0, 0.0
    sx, sy = 0.0, 0.0
    n = len(tokens)
    while i < n:
        tok = tokens[i]
        if tok.isalpha():
            cmd = tok
            i += 1
            if cmd in ("Z", "z"):
                cx, cy = sx, sy
            continue
        if not cmd:
            break
        try:
            if cmd in ("M", "m", "L", "l", "T", "t"):
                if i + 1 >= n:
                    break
                x, y = float(tokens[i]), float(tokens[i + 1])
                i += 2
                if cmd.islower():
                    x, y = cx + x, cy + y
                cx, cy = x, y
                if cmd in ("M", "m"):
                    sx, sy = cx, cy
                    cmd = "l" if cmd == "m" else "L"
                pts.append((cx, cy))
            elif cmd in ("H", "h"):
                x = float(tokens[i])
                i += 1
                cx = cx + x if cmd == "h" else x
                pts.append((cx, cy))
            elif cmd in ("V", "v"):
                y = float(tokens[i])
                i += 1
                cy = cy + y if cmd == "v" else y
                pts.append((cx, cy))
            elif cmd in ("C", "c"):
                if i + 5 >= n:
                    break
                x, y = float(tokens[i + 4]), float(tokens[i + 5])
                i += 6
                if cmd == "c":
                    x, y = cx + x, cy + y
                cx, cy = x, y
                pts.append((cx, cy))
            elif cmd in ("S", "s", "Q", "q"):
                if i + 3 >= n:
                    break
                x, y = float(tokens[i + 2]), float(tokens[i + 3])
                i += 4
                if cmd.islower():
                    x, y = cx + x, cy + y
                cx, cy = x, y
                pts.append((cx, cy))
            elif cmd in ("A", "a"):
                if i + 6 >= n:
                    break
                x, y = float(tokens[i + 5]), float(tokens[i + 6])
                i += 7
                if cmd == "a":
                    x, y = cx + x, cy + y
                cx, cy = x, y
                pts.append((cx, cy))
            else:
                i += 1
        except ValueError:
            break
    return pts


def parse_polyline_points(raw: str) -> list[tuple[float, float]]:
    nums = [float(x) for x in re.findall(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?", raw or "")]
    return [(nums[i], nums[i + 1]) for i in range(0, len(nums) - 1, 2)]


def element_points_and_bbox(el: ET.Element, mat: tuple):
    tag = local_tag(el.tag)
    raw_pts: list[tuple[float, float]] = []
    if tag == "path":
        raw_pts = parse_path_points(el.attrib.get("d", ""))
    elif tag in ("polyline", "polygon"):
        raw_pts = parse_polyline_points(el.attrib.get("points", ""))
    elif tag == "line":
        raw_pts = [
            (_float_attr(el, "x1"), _float_attr(el, "y1")),
            (_float_attr(el, "x2"), _float_attr(el, "y2")),
        ]
    elif tag == "rect":
        x, y = _float_attr(el, "x"), _float_attr(el, "y")
        w, h = _float_attr(el, "width"), _float_attr(el, "height")
        raw_pts = [(x, y), (x + w, y), (x + w, y + h), (x, y + h)]
    elif tag == "circle":
        cx, cy, r = _float_attr(el, "cx"), _float_attr(el, "cy"), _float_attr(el, "r")
        raw_pts = [(cx - r, cy - r), (cx + r, cy + r)]
    elif tag == "ellipse":
        cx, cy = _float_attr(el, "cx"), _float_attr(el, "cy")
        rx, ry = _float_attr(el, "rx"), _float_attr(el, "ry")
        raw_pts = [(cx - rx, cy - ry), (cx + rx, cy + ry)]
    if not raw_pts:
        return [], None
    pts = [apply_mat(mat, x, y) for x, y in raw_pts]
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    return pts, (min(xs), min(ys), max(xs), max(ys))


def snapshot_geometry(svg: ET.Element) -> dict:
    """Capture immutable geometry/coordinate signature and experimental curve hashes."""
    all_records = []
    curves = []
    idx = 0

    def walk(el, mat, in_defs):
        nonlocal idx
        tag = local_tag(el.tag)
        if not tag:
            return
        cur_in_defs = in_defs or tag in ("defs", "clipPath", "mask", "marker", "symbol")
        cur_mat = mat_mul(mat, parse_transform(el.attrib.get("transform", "")))
        g_attrs = tuple(sorted((k, v) for k, v in el.attrib.items() if k in GEOM_ATTRS))
        all_records.append((idx, tag, el.attrib.get("id", ""), g_attrs))
        idx += 1
        if not cur_in_defs and tag in ("path", "polyline"):
            raw_geom = el.attrib.get("d" if tag == "path" else "points", "")
            pts, bbox = element_points_and_bbox(el, cur_mat)
            if len(pts) >= 5 and bbox is not None and (bbox[2] - bbox[0]) > 20.0:
                curves.append({
                    "id": el.attrib.get("id", f"curve_index_{len(curves)}"),
                    "tag": tag,
                    "point_count": len(pts),
                    "geometry_sha256": sha256_text(raw_geom),
                    "transform_matrix": [round(v, 6) for v in cur_mat],
                })
        for child in el:
            walk(child, cur_mat, cur_in_defs)

    walk(svg, (1.0, 0.0, 0.0, 1.0, 0.0, 0.0), False)
    return {
        "geometry_sha256": sha256_text(repr(all_records)),
        "element_count": len(all_records),
        "curves": curves,
    }


def verify_curve_immutability(before: dict, after: dict) -> dict:
    geom_equal = before["geometry_sha256"] == after["geometry_sha256"]
    curves_equal = before["curves"] == after["curves"]
    return {
        "verified": bool(geom_equal and curves_equal),
        "geometry_sha256_before": before["geometry_sha256"],
        "geometry_sha256_after": after["geometry_sha256"],
        "geometry_unchanged": geom_equal,
        "all_curves_identical": curves_equal,
        "curve_count": len(before["curves"]),
        "curves": before["curves"],
    }


def inspect_svg_scene(svg: ET.Element) -> dict:
    """Extract texts, experimental curves, legend swatches, and plot boxes."""
    parent_map = {}
    for p in svg.iter():
        for c in p:
            parent_map[c] = p
    css_rules = parse_css_rules(svg)
    vb_raw = svg.attrib.get("viewBox", "")
    vb_nums = [float(x) for x in re.findall(r"[-+]?(?:\d+\.?\d*|\.\d+)", vb_raw)]
    if len(vb_nums) == 4:
        viewbox = tuple(vb_nums)
    else:
        viewbox = (0.0, 0.0, _float_attr(svg, "width", 800.0), _float_attr(svg, "height", 600.0))

    text_nodes = []
    curves = []
    swatches = []
    axes_boxes = []
    element_order = {}
    counter = 0

    def walk(el, mat, in_defs, anc_meta, panel_hint):
        nonlocal counter
        tag = local_tag(el.tag)
        if not tag:
            return
        element_order[el] = counter
        counter += 1
        cur_in_defs = in_defs or tag in ("defs", "clipPath", "mask", "marker", "symbol")
        cur_mat = mat_mul(mat, parse_transform(el.attrib.get("transform", "")))
        el_id = el.attrib.get("id", "")
        el_cls = el.attrib.get("class", "")
        data_meta = " ".join(f"{k}={v}" for k, v in el.attrib.items() if k.startswith("data-"))
        meta = (anc_meta + " " + el_id + " " + el_cls + " " + data_meta).strip()
        low = (el_id + " " + el_cls).lower()
        cur_panel = panel_hint
        if re.search(r"panel[_-]?a|top[_-]?panel|axes_1|experimental", low):
            cur_panel = "panel_a"
        elif re.search(r"panel[_-]?b|bottom[_-]?panel|axes_2|reference|standard|pdf_panel", low):
            cur_panel = "panel_b"

        if not cur_in_defs:
            if tag == "text":
                leaf_nodes = [c for c in el.iter() if local_tag(c.tag) == "tspan" and len(c) == 0]
                if not leaf_nodes:
                    leaf_nodes = [el]
                parts = []
                if el.text:
                    parts.append(el.text)
                for c in el:
                    if local_tag(c.tag) == "tspan":
                        t = "".join(c.itertext())
                        if t:
                            parts.append(t)
                        if c.tail:
                            parts.append(c.tail)
                full_text = "".join(parts)
                tx = _float_attr(el, "x", None)
                ty = _float_attr(el, "y", None)
                if tx is None or ty is None:
                    for c in el:
                        if local_tag(c.tag) == "tspan":
                            if tx is None and "x" in c.attrib:
                                tx = _float_attr(c, "x")
                            if ty is None and "y" in c.attrib:
                                ty = _float_attr(c, "y")
                ax, ay = apply_mat(cur_mat, tx or 0.0, ty or 0.0)
                text_nodes.append({
                    "el": el,
                    "leaf_nodes": leaf_nodes,
                    "full_text": full_text,
                    "x": ax,
                    "y": ay,
                    "id": el_id,
                    "class": el_cls,
                    "meta": meta,
                    "panel": cur_panel,
                    "fill": effective_color(el, "fill", parent_map, css_rules),
                    "order": element_order[el],
                })
            elif tag in ("path", "polyline", "line", "rect", "circle"):
                pts, bbox = element_points_and_bbox(el, cur_mat)
                stroke = effective_color(el, "stroke", parent_map, css_rules)
                fill = effective_color(el, "fill", parent_map, css_rules)
                if bbox is not None:
                    w = bbox[2] - bbox[0]
                    h = bbox[3] - bbox[1]
                    is_curve_meta = bool(re.search(r"curve|xrd|pattern|trace|spectrum|line2d|series", low))
                    is_legend_meta = bool(re.search(r"legend|swatch|key", meta.lower()))
                    if tag in ("path", "polyline") and not is_legend_meta and (
                        (len(pts) >= 5 and w > 30.0) or (is_curve_meta and len(pts) >= 3 and w > 20.0)
                    ):
                        # Distinguish experimental curves from vertical stick clusters:
                        # experimental curves span horizontally with non-constant y or monotonic x.
                        ys = [p[1] for p in pts]
                        curves.append({
                            "el": el,
                            "id": el_id,
                            "class": el_cls,
                            "meta": meta,
                            "panel": cur_panel,
                            "points": pts,
                            "bbox": bbox,
                            "y_median": sorted(ys)[len(ys) // 2],
                            "y_right": pts[-1][1],
                            "y_left": pts[0][1],
                            "stroke": stroke,
                            "fill": fill,
                            "order": element_order[el],
                        })
                    elif (
                        is_legend_meta
                        or (tag == "line" and 4.0 <= w <= 80.0 and h <= 12.0)
                        or (tag == "rect" and 4.0 <= w <= 50.0 and 2.0 <= h <= 30.0)
                        or (tag == "path" and len(pts) <= 4 and 4.0 <= w <= 80.0 and h <= 20.0)
                        or (tag == "circle" and 2.0 <= w <= 24.0)
                    ):
                        swatches.append({
                            "el": el,
                            "tag": tag,
                            "id": el_id,
                            "class": el_cls,
                            "meta": meta,
                            "panel": cur_panel,
                            "bbox": bbox,
                            "cx": 0.5 * (bbox[0] + bbox[2]),
                            "cy": 0.5 * (bbox[1] + bbox[3]),
                            "stroke": stroke,
                            "fill": fill,
                            "order": element_order[el],
                        })
                    if (tag == "rect" and w > 120.0 and h > 60.0) or (tag == "line" and w > 120.0 and h <= 2.0):
                        axes_boxes.append({"el": el, "tag": tag, "bbox": bbox, "panel": cur_panel, "meta": meta})

        for child in el:
            walk(child, cur_mat, cur_in_defs, meta, cur_panel)

    walk(svg, (1.0, 0.0, 0.0, 1.0, 0.0, 0.0), False, "", None)
    return {
        "parent_map": parent_map,
        "css_rules": css_rules,
        "viewbox": viewbox,
        "text_nodes": text_nodes,
        "curves": curves,
        "swatches": swatches,
        "axes_boxes": axes_boxes,
    }


# ---------------------------------------------------------------------------
# Flexible data.json schema normalization
# ---------------------------------------------------------------------------

def _ptr(base: str, key) -> str:
    token = str(key).replace("~", "~0").replace("/", "~1")
    return f"{base}/{token}"


def _pick_key(obj: dict, candidates: tuple[str, ...]):
    if not isinstance(obj, dict):
        return None, None
    for k in candidates:
        if k in obj and obj[k] is not None:
            return k, obj[k]
    low_map = {str(k).lower(): k for k in obj}
    for k in candidates:
        if k.lower() in low_map:
            orig = low_map[k.lower()]
            if obj[orig] is not None:
                return orig, obj[orig]
    return None, None


def _parse_float(val) -> float | None:
    if isinstance(val, bool) or val is None:
        return None
    if isinstance(val, (int, float)):
        return float(val) if math.isfinite(float(val)) else None
    if isinstance(val, str):
        m = re.search(r"[-+]?(?:\d+\.?\d*|\.\d+)", val)
        if m:
            try:
                f = float(m.group(0))
                return f if math.isfinite(f) else None
            except ValueError:
                return None
    return None


def _norm_hkl(val) -> tuple[str | None, str | None]:
    """Return (canonical '(hkl)', raw_str)."""
    if val is None:
        return None, None
    if isinstance(val, (list, tuple)) and len(val) in (3, 4):
        digits = "".join(str(x) for x in val)
        return f"({digits})", f"({digits})"
    s = str(val).strip()
    if not s:
        return None, None
    raw = s
    inner = s.strip("()[]{} ")
    inner_compact = re.sub(r"\s+", "", inner).replace("−", "-").replace("–", "-")
    return f"({inner_compact})", raw


CARD_NUM_RE = re.compile(r"\b(\d{2}-\d{3}-\d{4}|\d{2}-\d{4}|\d{2}-\d{3})\b")


def _extract_card_number(val: str) -> str | None:
    if not isinstance(val, str):
        return None
    m = CARD_NUM_RE.search(val)
    return m.group(1) if m else None


def _canonical_card_core(num: str) -> str:
    """Normalize '00-021-1272' and '21-1272' to core '21-1272' for equivalence checks."""
    parts = num.split("-")
    if len(parts) == 3 and parts[0] == "00":
        return f"{int(parts[1]):02d}-{parts[2]}"
    return num


def _edit_distance(a: str, b: str) -> int:
    if a == b:
        return 0
    if not a:
        return len(b)
    if not b:
        return len(a)
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        curr = [i] + [0] * len(b)
        for j, cb in enumerate(b, 1):
            cost = 0 if ca == cb else 1
            curr[j] = min(prev[j] + 1, curr[j - 1] + 1, prev[j - 1] + cost)
        prev = curr
    return prev[-1]


def extract_xrd_truth(data) -> dict:
    """Parse flexible real data.json layouts into canonical samples/peaks/pdf_cards."""
    samples: list[dict] = []
    peaks: list[dict] = []
    pdf_cards: list[dict] = []
    legend_entries: list[dict] = []
    x_range = None
    parsed_keys: set[str] = set()
    ignored_keys: list[str] = []

    SAMPLE_KEYS = ("samples", "curves", "patterns", "series", "traces", "spectra",
                   "xrd_curves", "experimental_curves", "datasets", "measured")
    PEAK_KEYS = ("peaks", "reflections", "hkl_labels", "peak_labels", "peak_annotations",
                 "annotations", "diffraction_peaks", "characteristic_peaks", "labeled_peaks", "markers")
    CARD_KEYS = ("pdf_cards", "reference_cards", "jcpds", "jcpds_cards", "standards",
                 "standard_cards", "references", "cards", "reference_patterns", "stick_patterns",
                 "panel_b_cards", "phases")
    LEGEND_KEYS = ("legend", "legends", "legend_items", "colors", "color_map", "palette", "styles")
    RANGE_KEYS = ("two_theta_range", "x_range", "xlim", "x_limits", "angle_range")
    CONTAINER_KEYS = ("panel_a", "panel_b", "panels", "top_panel", "bottom_panel",
                      "experimental", "reference", "xrd", "figure", "data", "plot")

    def add_peak(item, ptr: str, sample_name=None, phase_name=None, card_num=None, panel=None, from_card=False):
        if isinstance(item, dict):
            _, pid = _pick_key(item, ("id", "peak_id", "element_id", "svg_id", "label_id"))
            tk, tval = _pick_key(item, ("two_theta", "2theta", "2_theta", "theta2", "angle", "position", "pos", "x", "value"))
            hk, hval = _pick_key(item, ("hkl", "miller", "plane", "index", "indices", "reflection"))
            lk, lval = _pick_key(item, ("label", "text", "display", "full_label"))
            _, sref = _pick_key(item, ("sample", "sample_name", "sample_id", "curve"))
            _, pref = _pick_key(item, ("phase", "phase_name"))
            _, cref = _pick_key(item, ("pdf_card", "card", "card_number", "jcpds"))
            _, dec = _pick_key(item, ("decimals", "precision"))
            t_float = _parse_float(tval)
            t_str = None
            if isinstance(tval, str):
                m = re.search(r"\d+(?:\.\d+)?", tval)
                if m:
                    t_str = m.group(0)
            elif isinstance(tval, (int, float)) and not isinstance(tval, bool) and isinstance(dec, int):
                t_str = format(Decimal(str(tval)), f".{dec}f")
            hkl_norm, hkl_raw = _norm_hkl(hval)
            if t_float is None and hkl_norm is None and not lval:
                return
            peaks.append({
                "index": len(peaks),
                "id": str(pid) if pid is not None else None,
                "two_theta": t_float,
                "two_theta_str": t_str,
                "hkl": hkl_norm,
                "hkl_raw": hkl_raw,
                "label": str(lval) if isinstance(lval, str) and lval.strip() else None,
                "sample": str(sref) if sref is not None else sample_name,
                "phase": str(pref) if pref is not None else phase_name,
                "card_number": str(cref) if cref is not None else card_num,
                "panel": panel,
                "from_card": from_card,
                "source_pointer": _ptr(ptr, tk or hk or lk) if (tk or hk or lk) else ptr,
            })

    def add_card(item, ptr: str, key_hint=None, panel=None):
        if isinstance(item, str):
            cnum = _extract_card_number(item)
            if cnum:
                pdf_cards.append({
                    "index": len(pdf_cards),
                    "id": str(key_hint) if key_hint is not None else None,
                    "card_number": cnum,
                    "raw_card": item.strip(),
                    "phase": None,
                    "label": item.strip(),
                    "color": None,
                    "panel": panel,
                    "source_pointer": ptr,
                })
            return
        if not isinstance(item, dict):
            return
        _, cid = _pick_key(item, ("id", "card_id", "element_id", "svg_id", "label_id"))
        nk, nval = _pick_key(item, ("card_number", "pdf_number", "pdf", "pdf_id", "pdf_card",
                                    "jcpds", "jcpds_number", "number", "code", "card", "reference"))
        _, phase = _pick_key(item, ("phase", "phase_name", "name", "material", "formula", "compound", "title"))
        _, label = _pick_key(item, ("label", "text", "display", "full_label"))
        _, color = _pick_key(item, ("color", "stroke", "fill", "hex"))
        raw_str = str(nval).strip() if nval is not None else (str(label).strip() if label else "")
        cnum = _extract_card_number(raw_str) or (_extract_card_number(str(label)) if label else None)
        if not cnum and not raw_str:
            return
        card_rec = {
            "index": len(pdf_cards),
            "id": str(cid) if cid is not None else (str(key_hint) if key_hint is not None else None),
            "card_number": cnum or raw_str,
            "raw_card": raw_str,
            "phase": str(phase).strip() if isinstance(phase, str) and phase.strip() else None,
            "label": str(label).strip() if isinstance(label, str) and label.strip() else None,
            "color": str(color).strip() if isinstance(color, str) and color.strip() else None,
            "panel": panel,
            "source_pointer": _ptr(ptr, nk) if nk else ptr,
        }
        pdf_cards.append(card_rec)
        pk_key, pk_val = _pick_key(item, ("peaks", "sticks", "lines", "reflections", "hkl_labels"))
        if isinstance(pk_val, list):
            for idx, pk in enumerate(pk_val):
                add_peak(pk, _ptr(_ptr(ptr, pk_key), idx), phase_name=card_rec["phase"],
                         card_num=card_rec["card_number"], panel=panel, from_card=True)

    def add_sample(item, ptr: str, key_hint=None, panel=None):
        if isinstance(item, str):
            samples.append({
                "index": len(samples), "id": str(key_hint) if key_hint is not None else None,
                "name": item.strip(), "color": None, "curve_id": None, "label_id": None,
                "swatch_id": None, "y_offset": None, "two_theta": None, "intensity": None,
                "panel": panel, "source_pointer": ptr, "color_pointer": None,
            })
            return
        if not isinstance(item, dict):
            return
        _, sid = _pick_key(item, ("id", "sample_id", "key"))
        nk, nval = _pick_key(item, ("name", "sample_name", "label", "title", "display_name"))
        ck, cval = _pick_key(item, ("color", "stroke", "line_color", "hex", "legend_color"))
        _, curve_id = _pick_key(item, ("curve_id", "path_id", "svg_id", "element_id"))
        _, label_id = _pick_key(item, ("label_id", "text_id", "sample_label_id", "legend_label_id", "name_id"))
        _, swatch_id = _pick_key(item, ("swatch_id", "legend_swatch_id", "legend_line_id", "legend_id"))
        _, yoff = _pick_key(item, ("y_offset", "offset", "baseline", "shift", "stack_order", "order"))
        _, tarr = _pick_key(item, ("two_theta", "2theta", "x", "angles"))
        _, iarr = _pick_key(item, ("intensity", "y", "counts"))
        name_str = str(nval).strip() if nval is not None else (str(key_hint).strip() if key_hint is not None else "")
        if not name_str:
            return
        srec = {
            "index": len(samples),
            "id": str(sid) if sid is not None else (str(key_hint) if key_hint is not None else None),
            "name": name_str,
            "color": str(cval).strip() if isinstance(cval, str) and cval.strip() else None,
            "curve_id": str(curve_id) if curve_id is not None else None,
            "label_id": str(label_id) if label_id is not None else None,
            "swatch_id": str(swatch_id) if swatch_id is not None else None,
            "y_offset": _parse_float(yoff),
            "two_theta": tarr if isinstance(tarr, list) else None,
            "intensity": iarr if isinstance(iarr, list) else None,
            "panel": panel,
            "source_pointer": _ptr(ptr, nk) if nk else ptr,
            "color_pointer": _ptr(ptr, ck) if ck else None,
        }
        samples.append(srec)
        pk_key, pk_val = _pick_key(item, PEAK_KEYS)
        if isinstance(pk_val, list):
            for idx, pk in enumerate(pk_val):
                add_peak(pk, _ptr(_ptr(ptr, pk_key), idx), sample_name=srec["name"], panel=panel)
        card_k, card_v = _pick_key(item, ("pdf_card", "pdf_number", "jcpds", "reference_card", "standard_card"))
        if card_v is not None:
            add_card(card_v, _ptr(ptr, card_k), key_hint=srec["id"], panel=panel)

    def scan(node, ptr: str, panel=None, is_root=False):
        nonlocal x_range
        if not isinstance(node, dict):
            return
        for k, v in node.items():
            kl = k.lower()
            child_ptr = _ptr(ptr, k)
            if kl in SAMPLE_KEYS:
                parsed_keys.add(k)
                if isinstance(v, list):
                    for idx, item in enumerate(v):
                        add_sample(item, _ptr(child_ptr, idx), panel=panel)
                elif isinstance(v, dict):
                    for sk, sv in v.items():
                        add_sample(sv, _ptr(child_ptr, sk), key_hint=sk, panel=panel)
            elif kl in PEAK_KEYS:
                parsed_keys.add(k)
                if isinstance(v, list):
                    for idx, item in enumerate(v):
                        add_peak(item, _ptr(child_ptr, idx), panel=panel)
                elif isinstance(v, dict):
                    for pk, pv in v.items():
                        add_peak(pv, _ptr(child_ptr, pk), panel=panel)
            elif kl in CARD_KEYS:
                parsed_keys.add(k)
                if isinstance(v, list):
                    for idx, item in enumerate(v):
                        add_card(item, _ptr(child_ptr, idx), panel=panel)
                elif isinstance(v, dict):
                    if _pick_key(v, ("card_number", "pdf_number", "pdf", "jcpds", "number"))[0] is not None:
                        add_card(v, child_ptr, panel=panel)
                    else:
                        for ck, cv in v.items():
                            add_card(cv, _ptr(child_ptr, ck), key_hint=ck, panel=panel)
                elif isinstance(v, str):
                    add_card(v, child_ptr, panel=panel)
            elif kl in LEGEND_KEYS:
                parsed_keys.add(k)
                if isinstance(v, list):
                    for idx, item in enumerate(v):
                        legend_entries.append({"item": item, "ptr": _ptr(child_ptr, idx), "idx": idx})
                elif isinstance(v, dict):
                    for lk, lv in v.items():
                        legend_entries.append({"key": lk, "item": lv, "ptr": _ptr(child_ptr, lk)})
            elif kl in RANGE_KEYS:
                parsed_keys.add(k)
                if isinstance(v, list) and len(v) == 2:
                    lo, hi = _parse_float(v[0]), _parse_float(v[1])
                    if lo is not None and hi is not None and hi > lo:
                        x_range = (lo, hi)
                elif isinstance(v, dict):
                    lo = _parse_float(v.get("min") if "min" in v else v.get("start"))
                    hi = _parse_float(v.get("max") if "max" in v else v.get("end"))
                    if lo is not None and hi is not None and hi > lo:
                        x_range = (lo, hi)
            elif kl in CONTAINER_KEYS:
                parsed_keys.add(k)
                sub_panel = "panel_a" if "a" in kl or "top" in kl or "exp" in kl else ("panel_b" if "b" in kl or "bot" in kl or "ref" in kl else panel)
                if isinstance(v, dict):
                    scan(v, child_ptr, panel=sub_panel)
                elif isinstance(v, list):
                    for idx, item in enumerate(v):
                        if isinstance(item, dict):
                            pid = str(item.get("id", item.get("name", ""))).lower()
                            sp = "panel_a" if ("a" in pid or idx == 0) else "panel_b"
                            scan(item, _ptr(child_ptr, idx), panel=sp)
            elif is_root:
                ignored_keys.append(k)

    if isinstance(data, dict):
        scan(data, "", is_root=True)
        # Check root-level x_min / x_max aliases
        if x_range is None:
            lo = _parse_float(data.get("x_min", data.get("two_theta_min")))
            hi = _parse_float(data.get("x_max", data.get("two_theta_max")))
            if lo is not None and hi is not None and hi > lo:
                x_range = (lo, hi)

    # Merge legend/colors entries onto samples
    for entry in legend_entries:
        item = entry["item"]
        ptr = entry["ptr"]
        if "key" in entry:
            lk = str(entry["key"])
            col = item if isinstance(item, str) else (item.get("color") if isinstance(item, dict) else None)
            matched = next((s for s in samples if s["name"] == lk or s["id"] == lk), None)
            if matched and isinstance(col, str) and not matched["color"]:
                matched["color"] = col.strip()
                matched["color_pointer"] = ptr
            elif not matched and isinstance(col, str):
                samples.append({
                    "index": len(samples), "id": lk, "name": lk, "color": col.strip(),
                    "curve_id": None, "label_id": None, "swatch_id": None, "y_offset": None,
                    "two_theta": None, "intensity": None, "panel": "panel_a",
                    "source_pointer": ptr, "color_pointer": ptr,
                })
        elif isinstance(item, str):
            idx = entry.get("idx", -1)
            if 0 <= idx < len(samples) and not samples[idx]["color"]:
                samples[idx]["color"] = item.strip()
                samples[idx]["color_pointer"] = ptr
        elif isinstance(item, dict):
            _, sid = _pick_key(item, ("sample_id", "id", "curve_id"))
            _, sname = _pick_key(item, ("name", "label", "sample", "sample_name", "text"))
            ck, cval = _pick_key(item, ("color", "stroke", "fill", "hex"))
            _, sw_id = _pick_key(item, ("swatch_id", "element_id", "svg_id", "line_id"))
            _, lb_id = _pick_key(item, ("label_id", "text_id"))
            idx = entry.get("idx", -1)
            matched = None
            if sid is not None:
                matched = next((s for s in samples if s["id"] == str(sid) or s["curve_id"] == str(sid)), None)
            if matched is None and sname is not None:
                matched = next((s for s in samples if s["name"] == str(sname).strip()), None)
            if matched is None and 0 <= idx < len(samples):
                matched = samples[idx]
            if matched is not None:
                if isinstance(cval, str) and not matched["color"]:
                    matched["color"] = cval.strip()
                    matched["color_pointer"] = _ptr(ptr, ck) if ck else ptr
                if sw_id is not None and not matched["swatch_id"]:
                    matched["swatch_id"] = str(sw_id)
                if lb_id is not None and not matched["label_id"]:
                    matched["label_id"] = str(lb_id)
            elif sname is not None:
                samples.append({
                    "index": len(samples), "id": str(sid) if sid is not None else None,
                    "name": str(sname).strip(), "color": str(cval).strip() if isinstance(cval, str) else None,
                    "curve_id": None, "label_id": str(lb_id) if lb_id is not None else None,
                    "swatch_id": str(sw_id) if sw_id is not None else None,
                    "y_offset": None, "two_theta": None, "intensity": None, "panel": "panel_a",
                    "source_pointer": ptr, "color_pointer": _ptr(ptr, ck) if ck else None,
                })

    # Derive x_range from sample two_theta arrays if absent
    if x_range is None:
        all_t = []
        for s in samples:
            if isinstance(s["two_theta"], list):
                for v in s["two_theta"]:
                    f = _parse_float(v)
                    if f is not None:
                        all_t.append(f)
        if len(all_t) >= 2 and max(all_t) > min(all_t):
            x_range = (min(all_t), max(all_t))

    return {
        "samples": samples,
        "peaks": peaks,
        "pdf_cards": pdf_cards,
        "x_range": x_range,
        "parsed_keys": sorted(parsed_keys),
        "ignored_keys": sorted(set(ignored_keys)),
    }


# ---------------------------------------------------------------------------
# X-axis 2-theta <-> SVG x calibration
# ---------------------------------------------------------------------------

def _linear_fit(xs: list[float], ys: list[float]):
    n = len(xs)
    if n < 2:
        return None
    mx = sum(xs) / n
    my = sum(ys) / n
    sxx = sum((x - mx) ** 2 for x in xs)
    syy = sum((y - my) ** 2 for y in ys)
    if sxx <= 1e-12 or syy <= 1e-12:
        return None
    sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    slope = sxy / sxx
    intercept = my - slope * mx
    r2 = (sxy * sxy) / (sxx * syy)
    return slope, intercept, r2


def calibrate_x_axis(scene: dict, truth: dict):
    """Return dict {'slope': dx/d2theta, 'intercept': x0, 'method': str, 'tick_nodes': set} or None."""
    numeric_nodes = []
    for tn in scene["text_nodes"]:
        txt = tn["full_text"].strip()
        m = re.fullmatch(r"(\d{1,3}(?:\.\d+)?)\s*°?", txt)
        if m:
            val = float(m.group(1))
            if 0.0 <= val <= 180.0:
                numeric_nodes.append((tn, val))

    # Cluster numeric labels by similar y coordinate (horizontal tick rows)
    rows: list[list[tuple[dict, float]]] = []
    for item in sorted(numeric_nodes, key=lambda p: p[0]["y"]):
        placed = False
        for row in rows:
            if abs(item[0]["y"] - row[0][0]["y"]) <= 6.0:
                row.append(item)
                placed = True
                break
        if not placed:
            rows.append([item])

    best_fit = None
    tick_elements = set()
    for row in rows:
        if len(row) < 3:
            continue
        row_sorted = sorted(row, key=lambda p: p[0]["x"])
        vals = [p[1] for p in row_sorted]
        xs = [p[0]["x"] for p in row_sorted]
        if not all(vals[i] < vals[i + 1] for i in range(len(vals) - 1)):
            continue
        if not all(xs[i] < xs[i + 1] for i in range(len(xs) - 1)):
            continue
        fit = _linear_fit(vals, xs)
        if fit is None:
            continue
        slope, intercept, r2 = fit
        if slope > 0.5 and r2 >= 0.995:
            for tn, _ in row_sorted:
                tick_elements.add(tn["el"])
            score = (len(row_sorted), r2)
            if best_fit is None or score > best_fit["score"]:
                best_fit = {
                    "slope": slope,
                    "intercept": intercept,
                    "r2": r2,
                    "method": "svg_x_ticks",
                    "score": score,
                    "tick_elements": tick_elements,
                }
    if best_fit is not None:
        return best_fit

    # Fallback: use curve/frame x-span + truth x_range
    if truth["x_range"] is not None:
        t_min, t_max = truth["x_range"]
        if scene["curves"]:
            x_min = min(c["bbox"][0] for c in scene["curves"])
            x_max = max(c["bbox"][2] for c in scene["curves"])
        elif scene["axes_boxes"]:
            box = max(scene["axes_boxes"], key=lambda b: b["bbox"][2] - b["bbox"][0])
            x_min, x_max = box["bbox"][0], box["bbox"][2]
        else:
            x_min, x_max = None, None
        if x_min is not None and x_max - x_min > 30.0:
            slope = (x_max - x_min) / (t_max - t_min)
            intercept = x_min - slope * t_min
            return {
                "slope": slope,
                "intercept": intercept,
                "r2": 1.0,
                "method": "frame_x_range",
                "tick_elements": tick_elements,
            }
    return None


# ---------------------------------------------------------------------------
# Four-category XRD auto-auditors
# ---------------------------------------------------------------------------

AXIS_OR_DECOR_RE = re.compile(
    r"^(?:2\s*[θΘ]|2theta|intensity|counts|rel\.?\s*int|a\.u\.|\(a\)|\(b\)|\(c\)|a|b|degree|deg|°|diffraction\s+angle|relative\s+intensity)$",
    re.I,
)
MILLER_RE = re.compile(r"\(\s*[-−–]?\d\s*[-−–]?\d\s*[-−–]?\d(?:\s*[-−–]?\d)?\s*\)")
ANGLE_DEG_RE = re.compile(r"(?:2\s*[θΘ]\s*=\s*)?(\d{1,3}(?:\.\d+)?)\s*°")
BARE_NUM_RE = re.compile(r"^\s*(\d{1,3}(?:\.\d+)?)\s*$")


def _is_axis_or_tick(tn: dict, tick_elements: set) -> bool:
    if tn["el"] in tick_elements:
        return True
    txt = tn["full_text"].strip()
    if not txt:
        return True
    low_meta = tn["meta"].lower()
    if re.search(r"tick|axis[_-]?label|xlabel|ylabel|panel[_-]?tag|title", low_meta):
        return True
    if AXIS_OR_DECOR_RE.match(txt):
        return True
    if re.search(r"2\s*[θΘ].*\(|intensity.*\(a\.u\.\)|counts\s*\(", txt, re.I):
        return True
    return False


def _match_curves_to_samples(scene: dict, samples: list[dict]) -> dict[int, dict]:
    """Map sample index -> SVG curve dict using ID, color, y-offset/order."""
    curves = list(scene["curves"])
    if not curves or not samples:
        return {}
    mapping: dict[int, dict] = {}
    used_curves: set[int] = set()

    # Pass 1: explicit curve_id or sample id match
    for s in samples:
        idx = s["index"]
        for ci, c in enumerate(curves):
            if ci in used_curves:
                continue
            cid = c["id"].lower()
            if not cid:
                continue
            if s["curve_id"] and cid == s["curve_id"].lower():
                mapping[idx] = c
                used_curves.add(ci)
                break
            if s["id"] and (cid == s["id"].lower() or cid.endswith("_" + s["id"].lower()) or cid.endswith("-" + s["id"].lower())):
                mapping[idx] = c
                used_curves.add(ci)
                break

    # Pass 2: unique color match for remaining samples
    for s in samples:
        idx = s["index"]
        if idx in mapping or not s["color"]:
            continue
        skey = color_key_flexible(s["color"])
        if not skey:
            continue
        cands = [ci for ci, c in enumerate(curves) if ci not in used_curves and color_key_flexible(c["stroke"]) == skey]
        if len(cands) == 1:
            mapping[idx] = curves[cands[0]]
            used_curves.add(cands[0])

    # Pass 3: remaining samples by y_offset (larger y_offset = smaller SVG y) or document order
    rem_s = [s for s in samples if s["index"] not in mapping]
    rem_c = [c for ci, c in enumerate(curves) if ci not in used_curves]
    if rem_s and rem_c:
        if all(s["y_offset"] is not None for s in rem_s):
            rem_s = sorted(rem_s, key=lambda s: s["y_offset"])
            rem_c = sorted(rem_c, key=lambda c: -c["y_median"])
        for s, c in zip(rem_s, rem_c):
            mapping[s["index"]] = c
    return mapping


def _discover_legend_pairs(scene: dict, tick_elements: set) -> list[dict]:
    """Pair legend swatches with their adjacent legend text nodes."""
    parent_map = scene["parent_map"]
    swatches = scene["swatches"]
    texts = [tn for tn in scene["text_nodes"] if not _is_axis_or_tick(tn, tick_elements)]
    pairs: list[dict] = []
    used_sw = set()
    used_tx = set()

    # Pass 1: shared parent <g> containing exactly 1 swatch and 1 text
    by_parent_sw: dict = {}
    by_parent_tx: dict = {}
    for si, sw in enumerate(swatches):
        p = parent_map.get(sw["el"])
        if p is not None and local_tag(p.tag) == "g":
            by_parent_sw.setdefault(p, []).append(si)
    for ti, tn in enumerate(texts):
        p = parent_map.get(tn["el"])
        if p is not None and local_tag(p.tag) == "g":
            by_parent_tx.setdefault(p, []).append(ti)
    for p, sis in by_parent_sw.items():
        tis = by_parent_tx.get(p, [])
        if len(sis) == 1 and len(tis) == 1:
            si, ti = sis[0], tis[0]
            sw, tn = swatches[si], texts[ti]
            # Confirm horizontal legend geometry or legend metadata
            if ("legend" in (sw["meta"] + " " + tn["meta"]).lower()
                    or (abs(tn["y"] - sw["cy"]) <= 20.0 and -10.0 <= tn["x"] - sw["bbox"][2] <= 120.0)):
                pairs.append({"swatch": sw, "text": tn, "binding": "shared_group"})
                used_sw.add(si)
                used_tx.add(ti)

    # Pass 2: spatial matching for remaining swatches (legend-tagged or short horizontal swatches)
    for si, sw in enumerate(swatches):
        if si in used_sw:
            continue
        is_leg = "legend" in sw["meta"].lower() or "swatch" in sw["meta"].lower()
        best = None
        for ti, tn in enumerate(texts):
            if ti in used_tx:
                continue
            if not is_leg and "legend" not in tn["meta"].lower():
                continue
            dy = abs(tn["y"] - sw["cy"])
            dx = tn["x"] - sw["bbox"][2]
            if dy <= 16.0 and -8.0 <= dx <= 90.0:
                dist = dy * 3.0 + max(0.0, dx)
                if best is None or dist < best[0]:
                    best = (dist, ti)
        if best is not None:
            ti = best[1]
            pairs.append({"swatch": sw, "text": texts[ti], "binding": "spatial_legend"})
            used_sw.add(si)
            used_tx.add(ti)

    pairs.sort(key=lambda p: (round(p["swatch"]["cy"], 1), p["swatch"]["cx"]))
    return pairs


def _swatch_color_prop(sw: dict) -> tuple[str, str | None]:
    tag = sw["tag"]
    stroke_key = color_key_flexible(sw["stroke"])
    fill_key = color_key_flexible(sw["fill"])
    if tag in ("line", "path"):
        if stroke_key:
            return "stroke", sw["stroke"]
        if fill_key:
            return "fill", sw["fill"]
        return "stroke", sw["stroke"]
    # rect / circle
    if fill_key and fill_key != "ffffff":
        return "fill", sw["fill"]
    if stroke_key:
        return "stroke", sw["stroke"]
    return "fill", sw["fill"]


def _audit_pdf_cards(scene: dict, truth: dict, tick_elements: set, claimed_texts: set):
    checks, edits = [], []
    cards = truth["pdf_cards"]
    if not cards:
        return checks, edits

    candidates = []
    for tn in scene["text_nodes"]:
        if tn["el"] in tick_elements:
            continue
        txt = tn["full_text"].strip()
        if not txt:
            continue
        low_meta = tn["meta"].lower()
        has_pdf_kw = bool(re.search(r"\b(?:pdf|jcpds|icdd|card)\b|标准卡", txt, re.I))
        has_card_num = CARD_NUM_RE.search(txt) is not None
        has_card_meta = bool(re.search(r"pdf|jcpds|card|standard|ref_label", low_meta))
        if has_pdf_kw or has_card_num or has_card_meta:
            candidates.append(tn)

    used_cards: set[int] = set()
    matched_pairs: list[tuple[dict, dict, str]] = []

    # Pass 1: explicit ID or phase match
    for tn in candidates:
        matched = None
        reason = ""
        tid = tn["id"].lower()
        for c in cards:
            if c["index"] in used_cards:
                continue
            if c["id"] and tid and (tid == c["id"].lower() or tid.endswith("_" + c["id"].lower())):
                matched, reason = c, f"Matched by explicit ID '{tn['id']}'"
                break
        if matched is None:
            for c in cards:
                if c["index"] in used_cards:
                    continue
                if c["phase"] and c["phase"].lower() in tn["full_text"].lower():
                    matched, reason = c, f"Matched by phase name '{c['phase']}'"
                    break
        if matched is not None:
            used_cards.add(matched["index"])
            matched_pairs.append((tn, matched, reason))

    # Pass 2: match remaining candidates by exact card number or closest edit distance / vertical order
    rem_tn = [tn for tn in candidates if all(tn is not p[0] for p in matched_pairs)]
    rem_cards = [c for c in cards if c["index"] not in used_cards]
    for tn in list(rem_tn):
        obs_num = _extract_card_number(tn["full_text"])
        if not obs_num:
            continue
        obs_core = _canonical_card_core(obs_num)
        exact = [c for c in rem_cards if _canonical_card_core(c["card_number"]) == obs_core]
        if len(exact) == 1:
            c = exact[0]
            rem_cards.remove(c)
            rem_tn.remove(tn)
            matched_pairs.append((tn, c, f"Matched by PDF card number '{obs_num}'"))

    if len(rem_tn) == 1 and len(rem_cards) == 1:
        matched_pairs.append((rem_tn[0], rem_cards[0], "Matched unique remaining PDF card label"))
        rem_tn, rem_cards = [], []
    elif rem_tn and rem_cards:
        # Pair by closest card-number edit distance, tie-breaking by top-to-bottom order
        rem_tn_sorted = sorted(rem_tn, key=lambda t: t["y"])
        for tn in rem_tn_sorted:
            if not rem_cards:
                break
            obs_num = _extract_card_number(tn["full_text"]) or tn["full_text"].strip()
            best_c = min(rem_cards, key=lambda c: _edit_distance(_canonical_card_core(obs_num), _canonical_card_core(c["card_number"])))
            rem_cards.remove(best_c)
            matched_pairs.append((tn, best_c, "Matched remaining PDF card label by closest card number and order"))

    for tn, card, reason in matched_pairs:
        claimed_texts.add(tn["el"])
        obs_full = tn["full_text"]
        obs_num = _extract_card_number(obs_full)
        exp_num = card["card_number"]
        el_id = tn["id"] or f"text_order_{tn['order']}"
        if obs_num is not None:
            same = (_canonical_card_core(obs_num) == _canonical_card_core(exp_num))
            if not same:
                # Choose replacement preserving 9-digit vs 6-digit format if card specifies it
                new_full = obs_full.replace(obs_num, exp_num, 1)
                checks.append({
                    "category": "pdf_card", "element_id": el_id, "field": "text",
                    "source_pointer": card["source_pointer"], "evidence": reason,
                    "observed": obs_full, "expected": new_full,
                    "verdict": "mismatch", "repair_status": "repaired",
                })
                edits.append({
                    "category": "pdf_card", "el": tn["el"], "leaf_nodes": tn["leaf_nodes"],
                    "element_id": el_id, "field": "text", "old_sub": obs_num, "new_sub": exp_num,
                    "expected": new_full, "observed": obs_full,
                    "source_pointer": card["source_pointer"], "evidence": reason,
                })
            else:
                checks.append({
                    "category": "pdf_card", "element_id": el_id, "field": "text",
                    "source_pointer": card["source_pointer"], "evidence": reason,
                    "observed": obs_full, "expected": obs_full,
                    "verdict": "match", "repair_status": "unchanged",
                })
        elif card["label"] and obs_full.strip() != card["label"].strip():
            checks.append({
                "category": "pdf_card", "element_id": el_id, "field": "text",
                "source_pointer": card["source_pointer"], "evidence": reason,
                "observed": obs_full, "expected": card["label"],
                "verdict": "mismatch", "repair_status": "repaired",
            })
            edits.append({
                "category": "pdf_card", "el": tn["el"], "leaf_nodes": tn["leaf_nodes"],
                "element_id": el_id, "field": "text", "old_sub": None, "new_sub": None,
                "expected": card["label"], "observed": obs_full,
                "source_pointer": card["source_pointer"], "evidence": reason,
            })
        else:
            checks.append({
                "category": "pdf_card", "element_id": el_id, "field": "text",
                "source_pointer": card["source_pointer"], "evidence": reason,
                "observed": obs_full, "expected": obs_full,
                "verdict": "match", "repair_status": "unchanged",
            })
    return checks, edits


def _audit_sample_names_and_legend(scene: dict, truth: dict, tick_elements: set, claimed_texts: set):
    """Audit both sample_name (curve/legend labels) and legend_curve (swatch colors)."""
    checks, edits = [], []
    samples = truth["samples"]
    if not samples:
        return checks, edits

    curve_map = _match_curves_to_samples(scene, samples)
    legend_pairs = _discover_legend_pairs(scene, tick_elements)
    legend_text_els = {p["text"]["el"] for p in legend_pairs}
    parent_map = scene["parent_map"]
    valid_names = {s["name"] for s in samples}
    sample_by_name = {s["name"]: s for s in samples}
    repaired_text_by_el: dict = {}

    def record_text_check(tn, sample, reason):
        claimed_texts.add(tn["el"])
        obs = tn["full_text"]
        exp = sample["name"]
        el_id = tn["id"] or f"text_order_{tn['order']}"
        repaired_text_by_el[tn["el"]] = exp
        if obs.strip() != exp:
            checks.append({
                "category": "sample_name", "element_id": el_id, "field": "text",
                "source_pointer": sample["source_pointer"], "evidence": reason,
                "observed": obs, "expected": exp,
                "verdict": "mismatch", "repair_status": "repaired",
            })
            edits.append({
                "category": "sample_name", "el": tn["el"], "leaf_nodes": tn["leaf_nodes"],
                "element_id": el_id, "field": "text", "old_sub": None, "new_sub": None,
                "expected": exp, "observed": obs,
                "source_pointer": sample["source_pointer"], "evidence": reason,
            })
        else:
            checks.append({
                "category": "sample_name", "element_id": el_id, "field": "text",
                "source_pointer": sample["source_pointer"], "evidence": reason,
                "observed": obs, "expected": exp,
                "verdict": "match", "repair_status": "unchanged",
            })

    # 1. Inline / curve-associated sample labels (non-legend, non-PDF, non-peak, non-tick)
    inline_cands = []
    for tn in scene["text_nodes"]:
        if tn["el"] in tick_elements or tn["el"] in claimed_texts or tn["el"] in legend_text_els:
            continue
        txt = tn["full_text"].strip()
        if not txt or MILLER_RE.search(txt) or ANGLE_DEG_RE.search(txt) or BARE_NUM_RE.match(txt):
            continue
        if _is_axis_or_tick(tn, tick_elements):
            continue
        low_meta = tn["meta"].lower()
        is_sample_meta = bool(re.search(r"sample|series|curve_label|trace_label", low_meta))
        # Also detect explicit label_id or same <g> as a curve or fuzzy match to a sample name
        is_explicit = any(s["label_id"] and tn["id"] == s["label_id"] for s in samples)
        same_curve_g = any(parent_map.get(tn["el"]) is parent_map.get(c["el"]) and local_tag(parent_map.get(c["el"]).tag) == "g" for c in curve_map.values() if parent_map.get(c["el"]) is not None)
        close_to_name = any(
            txt == s["name"] or _edit_distance(txt.lower(), s["name"].lower()) <= max(2, len(s["name"]) // 3)
            for s in samples
        )
        if is_sample_meta or is_explicit or same_curve_g or (close_to_name and tn["panel"] != "panel_b"):
            inline_cands.append(tn)

    used_inline_samples: set[int] = set()
    # Match inline labels by: (a) explicit label_id / sample id, (b) same <g> as curve, (c) nearest curve y
    rem_inline = []
    for tn in inline_cands:
        matched = None
        reason = ""
        tid = tn["id"].lower()
        for s in samples:
            if s["index"] in used_inline_samples:
                continue
            if s["label_id"] and tid == s["label_id"].lower():
                matched, reason = s, f"Matched by explicit label_id '{tn['id']}'"
                break
            if s["id"] and tid and (tid == f"sample_label_{s['id']}".lower() or tid == f"label_{s['id']}".lower() or tid.endswith("_" + s["id"].lower())):
                matched, reason = s, f"Matched by sample ID suffix '{s['id']}'"
                break
        if matched is None:
            tp = parent_map.get(tn["el"])
            if tp is not None and local_tag(tp.tag) == "g":
                for s in samples:
                    if s["index"] in used_inline_samples:
                        continue
                    c = curve_map.get(s["index"])
                    if c is not None and parent_map.get(c["el"]) is tp:
                        matched, reason = s, f"Matched via shared SVG group with curve '{c['id']}'"
                        break
        if matched is not None:
            used_inline_samples.add(matched["index"])
            record_text_check(tn, matched, reason)
        else:
            rem_inline.append(tn)

    if rem_inline:
        rem_samples = [s for s in samples if s["index"] not in used_inline_samples]
        # Match remaining inline labels to remaining curves by y-proximity (right/left tail or median y)
        if len(rem_inline) == len(rem_samples) and all(s["index"] in curve_map for s in rem_samples):
            # Pair by vertical y-ordering when stacked vertically
            rem_inline_y = sorted(rem_inline, key=lambda t: t["y"])
            rem_samples_y = sorted(rem_samples, key=lambda s: curve_map[s["index"]]["y_median"])
            for tn, s in zip(rem_inline_y, rem_samples_y):
                used_inline_samples.add(s["index"])
                record_text_check(tn, s, f"Matched inline curve label by vertical stacking order to curve '{curve_map[s['index']]['id']}'")
        else:
            for tn in rem_inline:
                if not rem_samples:
                    break
                # Nearest curve y-distance
                best_s = None
                if all(s["index"] in curve_map for s in rem_samples):
                    best_s = min(rem_samples, key=lambda s: min(
                        abs(tn["y"] - curve_map[s["index"]]["y_right"]),
                        abs(tn["y"] - curve_map[s["index"]]["y_left"]),
                        abs(tn["y"] - curve_map[s["index"]]["y_median"]),
                    ))
                    reason = "Matched inline label to nearest curve baseline"
                else:
                    best_s = min(rem_samples, key=lambda s: _edit_distance(tn["full_text"].strip().lower(), s["name"].lower()))
                    reason = "Matched inline label by closest sample name"
                rem_samples.remove(best_s)
                used_inline_samples.add(best_s["index"])
                record_text_check(tn, best_s, reason)

    # 2. Legend items: resolve sample identity for each (swatch, text) pair, fix typos/swaps & swatch colors!
    legend_sample_map: dict[int, dict] = {}
    used_leg_samples: set[int] = set()

    # Pass A: explicit ID bindings on legend text or swatch
    for pi, pair in enumerate(legend_pairs):
        sw, tn = pair["swatch"], pair["text"]
        sw_id, tx_id = sw["id"].lower(), tn["id"].lower()
        for s in samples:
            if s["index"] in used_leg_samples:
                continue
            if (s["label_id"] and tx_id == s["label_id"].lower()) or (s["swatch_id"] and sw_id == s["swatch_id"].lower()):
                legend_sample_map[pi] = s
                used_leg_samples.add(s["index"])
                record_text_check(tn, s, f"Legend item matched by explicit ID ('{tn['id'] or sw['id']}')")
                break
            if s["id"] and ((tx_id and tx_id.endswith("_" + s["id"].lower())) or (sw_id and sw_id.endswith("_" + s["id"].lower()))):
                legend_sample_map[pi] = s
                used_leg_samples.add(s["index"])
                record_text_check(tn, s, f"Legend item matched by sample ID suffix '{s['id']}'")
                break

    # Pass B: exact valid sample name in legend text
    for pi, pair in enumerate(legend_pairs):
        if pi in legend_sample_map:
            continue
        tn = pair["text"]
        txt = tn["full_text"].strip()
        if txt in sample_by_name and sample_by_name[txt]["index"] not in used_leg_samples:
            s = sample_by_name[txt]
            legend_sample_map[pi] = s
            used_leg_samples.add(s["index"])
            record_text_check(tn, s, f"Legend text matches sample '{s['name']}'")

    # Pass C: unmatched legend items (typos / wrong names / duplicates) -> match by swatch color or edit distance
    rem_leg_samples = [s for s in samples if s["index"] not in used_leg_samples]
    for pi, pair in enumerate(legend_pairs):
        if pi in legend_sample_map or not rem_leg_samples:
            continue
        sw, tn = pair["swatch"], pair["text"]
        _, sw_col = _swatch_color_prop(sw)
        sw_key = color_key_flexible(sw_col)
        matched = None
        reason = ""
        if sw_key:
            col_cands = []
            for s in rem_leg_samples:
                c = curve_map.get(s["index"])
                c_key = color_key_flexible(c["stroke"]) if c else color_key_flexible(s["color"])
                if c_key == sw_key:
                    col_cands.append(s)
            if len(col_cands) == 1:
                matched = col_cands[0]
                reason = f"Legend text matched to sample '{matched['name']}' via swatch/curve color '{sw_col}'"
        if matched is None:
            matched = min(rem_leg_samples, key=lambda s: _edit_distance(tn["full_text"].strip().lower(), s["name"].lower()))
            reason = f"Legend text matched to remaining sample '{matched['name']}' by closest name similarity"
        rem_leg_samples.remove(matched)
        used_leg_samples.add(matched["index"])
        legend_sample_map[pi] = matched
        record_text_check(tn, matched, reason)

    # 3. Audit legend swatch colors against corresponding curve stroke / data.json color
    for pi, pair in enumerate(legend_pairs):
        s = legend_sample_map.get(pi)
        if s is None:
            continue
        sw = pair["swatch"]
        c = curve_map.get(s["index"])
        # Determine authoritative color: curve stroke (cross-checked with data.json color)
        curve_col = c["stroke"] if c is not None else None
        data_col = s["color"]
        if data_col and color_key_flexible(data_col):
            expected_col = data_col
            ptr = s["color_pointer"] or s["source_pointer"]
            col_ev = f"Expected color '{data_col}' for sample '{s['name']}' from data.json"
            # If curve itself has a different stroke from data.json while legend already matched data.json, keep curve color check honest
            if curve_col and color_key_flexible(curve_col) and color_key_flexible(curve_col) != color_key_flexible(data_col):
                # Prefer curve's actual stroke unless legend already matches data.json
                _, sw_obs_tmp = _swatch_color_prop(sw)
                if color_key_flexible(sw_obs_tmp) != color_key_flexible(data_col):
                    expected_col = curve_col
                    col_ev = f"Matched legend swatch to experimental curve stroke '{curve_col}' for sample '{s['name']}'"
        elif curve_col and color_key_flexible(curve_col):
            expected_col = curve_col
            ptr = s["source_pointer"]
            col_ev = f"Matched legend swatch to experimental curve stroke '{curve_col}' for sample '{s['name']}'"
        else:
            continue

        prop, obs_col = _swatch_color_prop(sw)
        sw_id = sw["id"] or f"swatch_order_{sw['order']}"
        obs_key = color_key_flexible(obs_col)
        exp_key = color_key_flexible(expected_col)
        if obs_key != exp_key:
            checks.append({
                "category": "legend_curve", "element_id": sw_id, "field": prop,
                "source_pointer": ptr, "evidence": col_ev,
                "observed": obs_col or "", "expected": expected_col,
                "verdict": "mismatch", "repair_status": "repaired",
            })
            edits.append({
                "category": "legend_curve", "el": sw["el"], "leaf_nodes": None,
                "element_id": sw_id, "field": prop, "old_sub": None, "new_sub": None,
                "expected": expected_col, "observed": obs_col or "",
                "source_pointer": ptr, "evidence": col_ev,
            })
        else:
            checks.append({
                "category": "legend_curve", "element_id": sw_id, "field": prop,
                "source_pointer": ptr, "evidence": col_ev,
                "observed": obs_col or "", "expected": expected_col,
                "verdict": "match", "repair_status": "unchanged",
            })

    return checks, edits


def _format_two_theta(val: float, preferred_str: str | None, obs_num_str: str | None) -> str:
    if preferred_str is not None and "." in preferred_str:
        decimals = len(preferred_str.split(".", 1)[1])
    elif obs_num_str is not None and "." in obs_num_str:
        decimals = len(obs_num_str.split(".", 1)[1])
    elif preferred_str is not None:
        decimals = 0
    else:
        decimals = 1
    try:
        return format(Decimal(str(val)), f".{decimals}f")
    except InvalidOperation:
        return f"{val:.{decimals}f}"


def _audit_peak_labels(scene: dict, truth: dict, cal: dict | None, tick_elements: set, claimed_texts: set):
    checks, edits = [], []
    all_peaks = truth["peaks"]
    if not all_peaks:
        return checks, edits
    # Prefer explicit peaks over card-derived sticks if both exist
    primary_peaks = [p for p in all_peaks if not p["from_card"]]
    peaks = primary_peaks if primary_peaks else all_peaks

    candidates = []
    for tn in scene["text_nodes"]:
        if tn["el"] in tick_elements or tn["el"] in claimed_texts:
            continue
        if _is_axis_or_tick(tn, tick_elements):
            continue
        txt = tn["full_text"].strip()
        if not txt:
            continue
        low_meta = tn["meta"].lower()
        is_peak_meta = bool(re.search(r"peak|hkl|miller|reflection|annot", low_meta))
        has_miller = MILLER_RE.search(txt) is not None
        has_angle = ANGLE_DEG_RE.search(txt) is not None
        is_bare_num = BARE_NUM_RE.match(txt) is not None
        if is_peak_meta or has_miller or has_angle or (is_bare_num and cal is not None):
            candidates.append(tn)

    if not candidates:
        return checks, edits

    used_peaks: set[int] = set()
    matched_pairs: list[tuple[dict, dict, str]] = []

    # Pass 1: explicit ID match
    for tn in list(candidates):
        tid = tn["id"].lower()
        if not tid:
            continue
        for p in peaks:
            if p["index"] in used_peaks:
                continue
            if p["id"] and (tid == p["id"].lower() or tid.endswith("_" + p["id"].lower())):
                used_peaks.add(p["index"])
                matched_pairs.append((tn, p, f"Matched peak label by explicit ID '{tn['id']}'"))
                candidates.remove(tn)
                break

    # Pass 2: calibrated x-axis position matching (handles BOTH wrong angle text AND wrong (hkl) text!)
    if cal is not None and candidates:
        slope, intercept = cal["slope"], cal["intercept"]
        rem_peaks = [p for p in peaks if p["index"] not in used_peaks and p["two_theta"] is not None]
        # Score all (tn, peak) pairs by |est_2theta - peak.two_theta| and assign greedily by smallest distance
        scored = []
        for ci, tn in enumerate(candidates):
            est_t = (tn["x"] - intercept) / slope
            for p in rem_peaks:
                dist = abs(est_t - p["two_theta"])
                if dist <= 3.0:
                    scored.append((dist, ci, p, est_t))
        scored.sort(key=lambda item: item[0])
        assigned_ci = set()
        for dist, ci, p, est_t in scored:
            if ci in assigned_ci or p["index"] in used_peaks:
                continue
            assigned_ci.add(ci)
            used_peaks.add(p["index"])
            tn = candidates[ci]
            matched_pairs.append((
                tn, p,
                f"Matched peak label by calibrated SVG x-position (est. 2theta={est_t:.2f} deg vs data {p['two_theta']} deg, diff={dist:.2f} deg)"
            ))
        candidates = [tn for ci, tn in enumerate(candidates) if ci not in assigned_ci]

    # Pass 3: content fallback (unique hkl or unique angle or left-to-right order when counts match)
    rem_peaks = [p for p in peaks if p["index"] not in used_peaks]
    for tn in list(candidates):
        txt = tn["full_text"].strip()
        hm = MILLER_RE.search(txt)
        am = ANGLE_DEG_RE.search(txt) or BARE_NUM_RE.match(txt)
        matched = None
        reason = ""
        if hm:
            obs_hkl, _ = _norm_hkl(hm.group(0))
            hcands = [p for p in rem_peaks if p["hkl"] == obs_hkl]
            if len(hcands) == 1:
                matched, reason = hcands[0], f"Matched peak label by unique Miller index {obs_hkl}"
        if matched is None and am:
            obs_val = float(am.group(1))
            acands = [p for p in rem_peaks if p["two_theta"] is not None and abs(p["two_theta"] - obs_val) <= 0.3]
            if len(acands) == 1:
                matched, reason = acands[0], f"Matched peak label by 2theta value {obs_val}"
        if matched is not None:
            rem_peaks.remove(matched)
            candidates.remove(tn)
            used_peaks.add(matched["index"])
            matched_pairs.append((tn, matched, reason))

    if candidates and rem_peaks and len(candidates) == len(rem_peaks):
        cand_x = sorted(candidates, key=lambda t: t["x"])
        peak_t = sorted(rem_peaks, key=lambda p: p["two_theta"] if p["two_theta"] is not None else p["index"])
        for tn, p in zip(cand_x, peak_t):
            matched_pairs.append((tn, p, "Matched peak label by left-to-right peak ordering"))

    # Inspect and build minimal surgical text replacements
    for tn, p, reason in matched_pairs:
        claimed_texts.add(tn["el"])
        obs_full = tn["full_text"]
        updated = obs_full
        el_id = tn["id"] or f"text_order_{tn['order']}"

        hm = MILLER_RE.search(updated)
        am = ANGLE_DEG_RE.search(updated)
        bm = BARE_NUM_RE.match(updated) if am is None else None

        if hm is not None and p["hkl"] is not None:
            obs_hkl_norm, _ = _norm_hkl(hm.group(0))
            if obs_hkl_norm != p["hkl"]:
                updated = updated[:hm.start()] + p["hkl"] + updated[hm.end():]
        if p["two_theta"] is not None:
            num_match = ANGLE_DEG_RE.search(updated) or (BARE_NUM_RE.match(updated) if hm is None else None)
            if num_match is not None:
                obs_num_str = num_match.group(1)
                obs_val = float(obs_num_str)
                exp_num_str = _format_two_theta(p["two_theta"], p["two_theta_str"], obs_num_str)
                decimals = len(obs_num_str.split(".", 1)[1]) if "." in obs_num_str else 0
                tol = 0.5 * (10 ** (-decimals)) + 1e-6
                if obs_num_str != exp_num_str and abs(obs_val - p["two_theta"]) > tol * 0.5:
                    ns, ne = num_match.span(1)
                    updated = updated[:ns] + exp_num_str + updated[ne:]
        if updated == obs_full and hm is None and am is None and bm is None and p["label"]:
            if obs_full.strip() != p["label"].strip():
                updated = p["label"]

        if updated != obs_full:
            checks.append({
                "category": "peak_label", "element_id": el_id, "field": "text",
                "source_pointer": p["source_pointer"], "evidence": reason,
                "observed": obs_full, "expected": updated,
                "verdict": "mismatch", "repair_status": "repaired",
            })
            edits.append({
                "category": "peak_label", "el": tn["el"], "leaf_nodes": tn["leaf_nodes"],
                "element_id": el_id, "field": "text", "old_sub": None, "new_sub": None,
                "expected": updated, "observed": obs_full,
                "source_pointer": p["source_pointer"], "evidence": reason,
            })
        else:
            checks.append({
                "category": "peak_label", "element_id": el_id, "field": "text",
                "source_pointer": p["source_pointer"], "evidence": reason,
                "observed": obs_full, "expected": obs_full,
                "verdict": "match", "repair_status": "unchanged",
            })
    return checks, edits


def auto_audit_and_plan(data, svg: ET.Element) -> dict:
    """Run flexible 4-category auto-audit on (data.json, figure.svg)."""
    scene = inspect_svg_scene(svg)
    truth = extract_xrd_truth(data)
    cal = calibrate_x_axis(scene, truth)
    tick_elements = set(cal["tick_elements"]) if cal else set()
    claimed_texts: set = set()

    pdf_checks, pdf_edits = _audit_pdf_cards(scene, truth, tick_elements, claimed_texts)
    samp_checks, samp_edits = _audit_sample_names_and_legend(scene, truth, tick_elements, claimed_texts)
    peak_checks, peak_edits = _audit_peak_labels(scene, truth, cal, tick_elements, claimed_texts)

    checks = pdf_checks + samp_checks + peak_checks
    edits = pdf_edits + samp_edits + peak_edits
    return {
        "checks": checks,
        "edits": edits,
        "truth_summary": {
            "samples": len(truth["samples"]),
            "peaks": len(truth["peaks"]),
            "pdf_cards": len(truth["pdf_cards"]),
            "x_range": list(truth["x_range"]) if truth["x_range"] else None,
            "parsed_keys": truth["parsed_keys"],
            "ignored_keys": truth["ignored_keys"],
        },
        "calibration": (
            {"method": cal["method"], "slope": round(cal["slope"], 6), "intercept": round(cal["intercept"], 6), "r2": round(cal["r2"], 6)}
            if cal else None
        ),
    }


def _element_path(root: ET.Element, target: ET.Element) -> tuple[int, ...] | None:
    if root is target:
        return ()
    for idx, child in enumerate(root):
        sub = _element_path(child, target)
        if sub is not None:
            return (idx,) + sub
    return None


def _resolve_path(root: ET.Element, path: tuple[int, ...]) -> ET.Element:
    cur = root
    for idx in path:
        cur = cur[idx]
    return cur


def apply_auto_edits(svg: ET.Element, edits: list[dict], checks: list[dict],
                     parse_svg_fn, svg_signature_fn, blocked_cls) -> tuple[bytes, list[dict], list[dict], dict]:
    """Apply verified text/color edits with reverse-diff + curve-immutability proofs."""
    geom_before = snapshot_geometry(svg)
    edited = copy.deepcopy(svg)
    repairs = []
    undo_stack = []

    for edit in edits:
        el_path = _element_path(svg, edit["el"])
        if el_path is None:
            continue
        target_el = _resolve_path(edited, el_path)
        field = edit["field"]
        if field == "text":
            leaf_nodes = edit.get("leaf_nodes") or [edit["el"]]
            leaf_paths = [_element_path(svg, ln) for ln in leaf_nodes]
            leaf_paths = [lp for lp in leaf_paths if lp is not None]
            if len(leaf_paths) == 1:
                leaf_el = _resolve_path(edited, leaf_paths[0])
                prev_text = leaf_el.text
                if edit.get("old_sub") and edit.get("new_sub") and prev_text and edit["old_sub"] in prev_text:
                    leaf_el.text = prev_text.replace(edit["old_sub"], edit["new_sub"], 1)
                else:
                    leaf_el.text = edit["expected"]
                undo_stack.append(("text", leaf_paths[0], prev_text))
            elif leaf_paths:
                replaced_sub = False
                if edit.get("old_sub") and edit.get("new_sub"):
                    for lp in leaf_paths:
                        leaf_el = _resolve_path(edited, lp)
                        if leaf_el.text and edit["old_sub"] in leaf_el.text:
                            prev_text = leaf_el.text
                            leaf_el.text = prev_text.replace(edit["old_sub"], edit["new_sub"], 1)
                            undo_stack.append(("text", lp, prev_text))
                            replaced_sub = True
                            break
                if not replaced_sub:
                    # Update first non-empty leaf tspan and preserve exact undo state for all leaves
                    first_lp = leaf_paths[0]
                    first_el = _resolve_path(edited, first_lp)
                    undo_stack.append(("text", first_lp, first_el.text))
                    first_el.text = edit["expected"]
                    for lp in leaf_paths[1:]:
                        other_el = _resolve_path(edited, lp)
                        if other_el.text:
                            undo_stack.append(("text", lp, other_el.text))
                            other_el.text = ""
            repairs.append({
                "category": edit["category"],
                "element_id": edit["element_id"],
                "field": "text",
                "source_pointer": edit["source_pointer"],
                "evidence": edit["evidence"],
                "before": edit["observed"],
                "after": edit["expected"],
            })
        elif field in ("stroke", "fill"):
            attr_name, prev_val = set_element_color(target_el, field, edit["expected"])
            undo_stack.append(("attr", el_path, attr_name, prev_val))
            repairs.append({
                "category": edit["category"],
                "element_id": edit["element_id"],
                "field": field,
                "source_pointer": edit["source_pointer"],
                "evidence": edit["evidence"],
                "before": edit["observed"],
                "after": edit["expected"],
            })
        else:
            raise blocked_cls("unsafe_audit_field", "Geometry or unsupported field cannot be edited")

    # 1. Exact reverse-diff preservation proof
    reverted = copy.deepcopy(edited)
    for item in reversed(undo_stack):
        if item[0] == "text":
            _, lp, prev_text = item
            _resolve_path(reverted, lp).text = prev_text
        else:
            _, ep, attr_name, prev_val = item
            rel = _resolve_path(reverted, ep)
            if prev_val is None:
                rel.attrib.pop(attr_name, None)
            else:
                rel.set(attr_name, prev_val)
    if svg_signature_fn(reverted) != svg_signature_fn(svg):
        raise blocked_cls("preservation_failed", "Non-target SVG structure changed during auto-repair")

    # 2. Serialize & re-parse verification
    ET.register_namespace("", SVG_NS)
    repaired_bytes = ET.tostring(edited, encoding="utf-8", xml_declaration=True)
    reparsed = parse_svg_fn(repaired_bytes)
    if svg_signature_fn(reparsed) != svg_signature_fn(edited):
        raise blocked_cls("serialization_changed_svg", "XML serialization altered parsed SVG structure")

    # 3. Strict experimental curve & geometry immutability verification
    geom_after = snapshot_geometry(reparsed)
    curve_integrity = verify_curve_immutability(geom_before, geom_after)
    if not curve_integrity["verified"]:
        raise blocked_cls("curve_immutability_failed", "Experimental curve geometry or coordinates changed!")

    return repaired_bytes, repairs, checks, curve_integrity


# ---------------------------------------------------------------------------
# Converter CLI auto-detection & fallback PNG rendering (only if tool absent)
# ---------------------------------------------------------------------------

def detect_converter_candidates(tool_path: Path) -> list[list[str]]:
    """Inspect tools/svg2png.py source and --help to order candidate CLI patterns."""
    candidates: list[list[str]] = []
    text = ""
    try:
        text = tool_path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        pass
    help_text = ""
    try:
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
        proc = subprocess.run(
            [sys.executable, "-u", "-B", "-I", str(tool_path), "--help"],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            env=env, timeout=15, check=False,
        )
        help_text = (proc.stdout or "") + "\n" + (proc.stderr or "")
    except (OSError, subprocess.TimeoutExpired):
        pass
    combined = help_text + "\n" + text

    def add(pat: list[str]):
        if pat not in candidates:
            candidates.append(pat)

    # Check flag-based CLIs first if clearly required by argparse/help
    if re.search(r"--input\b", combined) and re.search(r"--output\b", combined):
        add(["--input", "{svg}", "--output", "{png}"])
    if re.search(r"(?:^|\s)-i\b", combined) and re.search(r"(?:^|\s)-o\b", combined):
        add(["-i", "{svg}", "-o", "{png}"])
    if re.search(r"--svg\b", combined) and re.search(r"--png\b", combined):
        add(["--svg", "{svg}", "--png", "{png}"])
    if re.search(r"--src\b", combined) and re.search(r"--dst\b", combined):
        add(["--src", "{svg}", "--dst", "{png}"])

    # Standard positional CLI is the canonical organizer convention; prioritize if no required flags
    has_required_flags = bool(re.search(r"required\s*=\s*True|usage:.*(?:-i|--input)\s+\S+\s+(?:-o|--output)", combined, re.I))
    if not has_required_flags:
        candidates.insert(0, ["{svg}", "{png}"])
    else:
        add(["{svg}", "{png}"])
    add(["-i", "{svg}", "-o", "{png}"])
    add(["--input", "{svg}", "--output", "{png}"])
    add(["--svg", "{svg}", "--png", "{png}"])
    return candidates


def render_png_fallback(svg_bytes: bytes, png_dimensions_fn, blocked_cls) -> tuple[bytes, dict]:
    """Fallback PNG renderer used ONLY when tools/svg2png.py is absent."""
    # 1. cairosvg
    try:
        import cairosvg  # type: ignore
        png_raw = cairosvg.svg2png(bytestring=svg_bytes)
        size = png_dimensions_fn(png_raw)
        return png_raw, {"tool": "fallback:cairosvg", "returncode": 0,
                         "png_dimensions": list(size), "png_sha256": hashlib.sha256(png_raw).hexdigest(),
                         "visual_inspection": "not_performed"}
    except Exception:
        pass
    # 2. PyMuPDF (fitz)
    try:
        import fitz  # type: ignore
        doc = fitz.open(stream=svg_bytes, filetype="svg")
        try:
            page = doc[0]
            png_raw = page.get_pixmap(dpi=150).tobytes("png")
        finally:
            doc.close()
        size = png_dimensions_fn(png_raw)
        return png_raw, {"tool": "fallback:pymupdf", "returncode": 0,
                         "png_dimensions": list(size), "png_sha256": hashlib.sha256(png_raw).hexdigest(),
                         "visual_inspection": "not_performed"}
    except Exception:
        pass
    # 3. inkscape CLI
    inkscape = shutil.which("inkscape")
    if inkscape:
        with tempfile.TemporaryDirectory(prefix=".xrd-fb-") as tmp:
            sp = Path(tmp) / "in.svg"
            pp = Path(tmp) / "out.png"
            sp.write_bytes(svg_bytes)
            proc = subprocess.run([inkscape, str(sp), "--export-type=png", f"--export-filename={pp}"],
                                  capture_output=True, timeout=60, check=False)
            if proc.returncode == 0 and pp.is_file():
                png_raw = pp.read_bytes()
                size = png_dimensions_fn(png_raw)
                return png_raw, {"tool": "fallback:inkscape", "returncode": 0,
                                 "png_dimensions": list(size), "png_sha256": hashlib.sha256(png_raw).hexdigest(),
                                 "visual_inspection": "not_performed"}
    raise blocked_cls("converter_unavailable", "tools/svg2png.py is absent and no fallback SVG renderer succeeded")
