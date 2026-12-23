#!/usr/bin/env python3
"""PyMuPDF-powered tight ink bbox measurement, overlap detection, and layout solver.

Key properties:
- Uses `stroke-linejoin="round"` identically to `tools/svg2png.py` so noisy XRD
  curves never produce phantom miter-spike overlaps.
- Renders all semantic text groups in a single padded tiled-sheet SVG (one
  `pymupdf.open` call, ~0.3s total) to measure exact tight rendered glyph ink
  bboxes and isolated per-element ink masks even when text overflows the canvas
  or overlaps other elements.
- Evaluates hundreds of relocation candidates in milliseconds by shifting the
  pre-rendered boolean ink mask in NumPy against the exact curve/stick/handle
  obstacle masks and other text bboxes.
"""
from __future__ import annotations

import math
import re
import sys
import warnings
import numpy as np
from lxml import etree

warnings.simplefilter("ignore")
import pymupdf

sys.dont_write_bytecode = True

from _xrd_chem import local_tag, shift_group_position


def _clean_el_xml(el, strip_clip: bool = True) -> str:
    """Serialize an lxml element as standalone SVG snippet."""
    s = etree.tostring(el, encoding="unicode")
    s = re.sub(r'\s+xmlns(?::\w+)?="[^"]*"', "", s)
    if strip_clip:
        s = re.sub(r'\s+clip-path="[^"]*"', "", s)
    return s


def parse_path_segments(d: str) -> list[tuple[float, float, float, float]]:
    """Parse an SVG path d string into line segments [(x0, y0, x1, y1), ...]."""
    if not d:
        return []
    tokens = re.findall(r"[MmLlHhVvZz]|[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?", d)
    segs: list[tuple[float, float, float, float]] = []
    cmd = ""
    i = 0
    cx = cy = sx = sy = 0.0
    n = len(tokens)
    while i < n:
        tok = tokens[i]
        if tok.isalpha():
            cmd = tok
            i += 1
            if cmd in ("Z", "z"):
                if abs(cx - sx) > 1e-6 or abs(cy - sy) > 1e-6:
                    segs.append((cx, cy, sx, sy))
                cx, cy = sx, sy
            continue
        if not cmd:
            break
        if cmd in ("M", "m"):
            if i + 1 >= n:
                break
            x, y = float(tokens[i]), float(tokens[i + 1])
            i += 2
            if cmd == "m":
                x, y = cx + x, cy + y
            cx, cy = x, y
            sx, sy = cx, cy
            cmd = "l" if cmd == "m" else "L"
        elif cmd in ("L", "l"):
            if i + 1 >= n:
                break
            x, y = float(tokens[i]), float(tokens[i + 1])
            i += 2
            if cmd == "l":
                x, y = cx + x, cy + y
            segs.append((cx, cy, x, y))
            cx, cy = x, y
        elif cmd in ("H", "h"):
            x = float(tokens[i])
            i += 1
            nx = cx + x if cmd == "h" else x
            segs.append((cx, cy, nx, cy))
            cx = nx
        elif cmd in ("V", "v"):
            y = float(tokens[i])
            i += 1
            ny = cy + y if cmd == "v" else y
            segs.append((cx, cy, cx, ny))
            cy = ny
        else:
            i += 1
    return segs


def _seg_intersects_rect(
    x0: float, y0: float, x1: float, y1: float,
    rx0: float, ry0: float, rx1: float, ry1: float,
) -> bool:
    """Cohen-Sutherland / Liang-Barsky exact segment vs axis-aligned rectangle test."""
    if max(x0, x1) < rx0 or min(x0, x1) > rx1 or max(y0, y1) < ry0 or min(y0, y1) > ry1:
        return False
    dx = x1 - x0
    dy = y1 - y0
    t0, t1 = 0.0, 1.0
    for p, q in (
        (-dx, x0 - rx0),
        (dx, rx1 - x0),
        (-dy, y0 - ry0),
        (dy, ry1 - y0),
    ):
        if abs(p) < 1e-12:
            if q < 0:
                return False
        else:
            t = q / p
            if p < 0:
                if t > t1:
                    return False
                if t > t0:
                    t0 = t
            else:
                if t < t0:
                    return False
                if t < t1:
                    t1 = t
    return t0 <= t1


def any_segment_hits_rect(segs_arr: np.ndarray, rect: tuple[float, float, float, float]) -> bool:
    """Fast vectorized pre-filter + exact Liang-Barsky segment-rect intersection."""
    if segs_arr.shape[0] == 0:
        return False
    rx0, ry0, rx1, ry1 = rect
    if rx1 <= rx0 or ry1 <= ry0:
        return False
    x0 = segs_arr[:, 0]
    y0 = segs_arr[:, 1]
    x1 = segs_arr[:, 2]
    y1 = segs_arr[:, 3]
    cand = (
        (np.maximum(x0, x1) >= rx0)
        & (np.minimum(x0, x1) <= rx1)
        & (np.maximum(y0, y1) >= ry0)
        & (np.minimum(y0, y1) <= ry1)
    )
    idxs = np.where(cand)[0]
    for idx in idxs:
        if _seg_intersects_rect(
            float(x0[idx]), float(y0[idx]), float(x1[idx]), float(y1[idx]),
            rx0, ry0, rx1, ry1,
        ):
            return True
    return False


class BatchWidthMeasurer:
    """Measure SVG text advance widths in a single batched PyMuPDF SVG open."""

    def __init__(self) -> None:
        self._cache: dict[tuple[str, str, float], float] = {}

    @staticmethod
    def _esc(s: str) -> str:
        return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")

    def measure_many(self, queries: list[tuple[str, str, float]]) -> list[float]:
        missing = []
        seen = set()
        for q in queries:
            if q not in self._cache and q not in seen:
                missing.append(q)
                seen.add(q)
        if missing:
            # Wrap runs as "|txt|" and compare against "||" so leading/trailing spaces are NEVER collapsed!
            sentinels = sorted({(ff, fs) for _, ff, fs in missing})
            rows = []
            for ff, fs in sentinels:
                rows.append(("SENT", ff, fs, "||"))
            for txt, ff, fs in missing:
                rows.append(("RUN", ff, fs, "|" + txt + "|"))

            row_h = 25.0
            total_h = (len(rows) + 1) * row_h
            parts = [
                f'<svg xmlns="http://www.w3.org/2000/svg" width="1200pt" height="{total_h}pt" viewBox="0 0 1200 {total_h}">'
            ]
            for idx, (_, ff, fs, s) in enumerate(rows):
                y = (idx + 1) * row_h - 5.0
                parts.append(
                    f'<text xml:space="preserve" style="font-size: {fs:g}px; font-family: \'{ff}\'; text-anchor: start" '
                    f'x="10" y="{y:g}">{self._esc(s)}</text>'
                )
            parts.append("</svg>")
            doc = pymupdf.open(stream="".join(parts).encode("utf-8"), filetype="svg")
            td = doc[0].get_text("dict")
            row_max_x: dict[int, float] = {}
            for b in td["blocks"]:
                for l in b.get("lines", []):
                    for s in l.get("spans", []):
                        best_i = min(range(len(rows)), key=lambda i: abs(((i + 1) * row_h - 5.0) - s["origin"][1]))
                        row_max_x[best_i] = max(row_max_x.get(best_i, 10.0), s["bbox"][2])

            bar2_w: dict[tuple[str, float], float] = {}
            for idx, (kind, ff, fs, _) in enumerate(rows):
                if kind == "SENT":
                    bar2_w[(ff, fs)] = row_max_x.get(idx, 10.0) - 10.0

            m_idx = len(sentinels)
            for txt, ff, fs in missing:
                w_total = row_max_x.get(m_idx, 10.0) - 10.0
                bw = bar2_w.get((ff, fs), 0.0)
                w = max(0.0, w_total - bw)
                if w <= 0.0 and txt:
                    w = len(txt) * fs * 0.28
                self._cache[(txt, ff, fs)] = w
                m_idx += 1

        return [self._cache[q] for q in queries]


class LayoutEngine:
    """Exact 288-dpi tight glyph ink layout analyzer and minimal-move repair solver."""

    def __init__(self, svg_root, width_pt: float, height_pt: float, dpi: int = 288) -> None:
        self.svg_root = svg_root
        self.W = width_pt
        self.H = height_pt
        self.dpi = dpi
        self.scale = dpi / 72.0

        self.by_id = {el.attrib["id"]: el for el in svg_root.iter() if "id" in el.attrib}
        self._clip_defs_xml = "".join(
            _clean_el_xml(el, strip_clip=False)
            for el in svg_root.iter()
            if local_tag(el.tag) == "clipPath"
        )
        self._clip_rects: dict[str, tuple[float, float, float, float]] = {}
        for el in svg_root.iter():
            if local_tag(el.tag) == "clipPath" and "id" in el.attrib:
                for r in el.iter():
                    if local_tag(r.tag) == "rect":
                        rx = float(r.attrib.get("x", "0"))
                        ry = float(r.attrib.get("y", "0"))
                        rw = float(r.attrib.get("width", "0"))
                        rh = float(r.attrib.get("height", "0"))
                        if rw > 0 and rh > 0:
                            self._clip_rects[el.attrib["id"]] = (rx, ry, rx + rw, ry + rh)
        self.curves_sticks_mask: np.ndarray = np.zeros((1, 1), dtype=bool)
        self.leghandles_mask: np.ndarray = np.zeros((1, 1), dtype=bool)
        self.spines_mask: np.ndarray = np.zeros((1, 1), dtype=bool)
        self.curve_stick_segs: np.ndarray = np.zeros((0, 4), dtype=float)
        self.stick_segs: np.ndarray = np.zeros((0, 4), dtype=float)
        self.leghandle_segs: np.ndarray = np.zeros((0, 4), dtype=float)
        self._build_obstacle_masks()

    def _render_mask(self, elements: list, preserve_clips: bool = False) -> np.ndarray:
        parts = [_clean_el_xml(el, strip_clip=not preserve_clips) for el in elements]
        defs_blk = f"<defs>{self._clip_defs_xml}</defs>" if (preserve_clips and self._clip_defs_xml) else ""
        svg_s = (
            f'<svg stroke-linejoin="round" xmlns="http://www.w3.org/2000/svg" '
            f'width="{self.W}pt" height="{self.H}pt" viewBox="0 0 {self.W} {self.H}">'
            f'{defs_blk}<rect width="{self.W}" height="{self.H}" fill="#ffffff"/>'
            + "".join(parts)
            + "</svg>"
        )
        pm = pymupdf.open(stream=svg_s.encode("utf-8"), filetype="svg")[0].get_pixmap(dpi=self.dpi, alpha=False)
        arr = np.frombuffer(pm.samples, dtype=np.uint8).reshape(pm.height, pm.width, 3)
        return np.any(arr < 195, axis=2)

    def _build_obstacle_masks(self) -> None:
        cs_els = []
        lh_els = []
        sp_els = []
        cs_segs = []
        st_segs = []
        lh_segs = []
        for eid, el in self.by_id.items():
            if eid.startswith(("curve-", "sticks-")):
                cs_els.append(el)
                for p in el.iter():
                    if local_tag(p.tag) == "path":
                        segs = parse_path_segments(p.attrib.get("d", ""))
                        cp = p.attrib.get("clip-path", "")
                        m_cp = re.search(r"#([^\s)]+)", cp)
                        clip_r = self._clip_rects.get(m_cp.group(1)) if m_cp else None
                        if clip_r is not None:
                            rx0, ry0, rx1, ry1 = clip_r
                            segs = [
                                s for s in segs
                                if _seg_intersects_rect(s[0], s[1], s[2], s[3], rx0, ry0, rx1, ry1)
                            ]
                        cs_segs.extend(segs)
                        if eid.startswith("sticks-"):
                            st_segs.extend(segs)
            elif eid.startswith("leghandle-"):
                lh_els.append(el)
                for p in el.iter():
                    if local_tag(p.tag) == "path":
                        lh_segs.extend(parse_path_segments(p.attrib.get("d", "")))
            elif eid.startswith("patch_"):
                # Keep only stroked spine lines (fill: none; stroke: ...)
                for p in el.iter():
                    if local_tag(p.tag) == "path" and "stroke:" in p.attrib.get("style", ""):
                        sp_els.append(el)
                        break

        self.curves_sticks_mask = self._render_mask(cs_els, preserve_clips=True)
        self.leghandles_mask = self._render_mask(lh_els, preserve_clips=False) if lh_els else np.zeros_like(self.curves_sticks_mask)
        self.spines_mask = self._render_mask(sp_els, preserve_clips=False) if sp_els else np.zeros_like(self.curves_sticks_mask)
        self.curve_stick_segs = np.array(cs_segs, dtype=float) if cs_segs else np.zeros((0, 4), dtype=float)
        self.stick_segs = np.array(st_segs, dtype=float) if st_segs else np.zeros((0, 4), dtype=float)
        self.leghandle_segs = np.array(lh_segs, dtype=float) if lh_segs else np.zeros((0, 4), dtype=float)

    def rebuild_leghandles_mask(self) -> None:
        lh_els = [el for eid, el in self.by_id.items() if eid.startswith("leghandle-")]
        lh_segs = []
        for el in lh_els:
            for p in el.iter():
                if local_tag(p.tag) == "path":
                    lh_segs.extend(parse_path_segments(p.attrib.get("d", "")))
        self.leghandles_mask = self._render_mask(lh_els) if lh_els else np.zeros_like(self.curves_sticks_mask)
        self.leghandle_segs = np.array(lh_segs, dtype=float) if lh_segs else np.zeros((0, 4), dtype=float)

    def measure_texts(self, text_eids: list[str]) -> dict[str, dict]:
        """Measure exact tight ink bboxes and isolated ink masks in ONE PyMuPDF open."""
        items = [(eid, self.by_id[eid]) for eid in text_eids if eid in self.by_id]
        if not items:
            return {}

        pad = 120.0
        tile_w = self.W + 2.0 * pad
        tile_h = self.H + 2.0 * pad
        total_h = len(items) * tile_h

        parts = [
            f'<svg stroke-linejoin="round" xmlns="http://www.w3.org/2000/svg" '
            f'width="{tile_w}pt" height="{total_h}pt" viewBox="0 0 {tile_w} {total_h}">',
            f'<rect width="{tile_w}" height="{total_h}" fill="#ffffff"/>',
        ]
        for idx, (_, el) in enumerate(items):
            parts.append(f'<g transform="translate({pad:g} {idx * tile_h + pad:g})">{_clean_el_xml(el)}</g>')
        parts.append("</svg>")

        doc = pymupdf.open(stream="".join(parts).encode("utf-8"), filetype="svg")
        page = doc[0]
        td = page.get_text("dict")

        tile_spans: dict[int, list[tuple[float, float, float, float]]] = {i: [] for i in range(len(items))}
        for b in td["blocks"]:
            for l in b.get("lines", []):
                for s in l.get("spans", []):
                    by_mid = 0.5 * (s["bbox"][1] + s["bbox"][3])
                    tidx = int(by_mid // tile_h)
                    if 0 <= tidx < len(items):
                        tile_spans[tidx].append(tuple(s["bbox"]))

        results: dict[str, dict] = {}
        for idx, (eid, _) in enumerate(items):
            sp = tile_spans[idx]
            if not sp:
                continue
            ox = pad
            oy = idx * tile_h + pad
            # Clip generously around font bboxes
            x0 = max(0.0, min(b[0] for b in sp) - 6.0)
            y0 = max(idx * tile_h, min(b[1] for b in sp) - 6.0)
            x1 = min(tile_w, max(b[2] for b in sp) + 6.0)
            y1 = min((idx + 1) * tile_h, max(b[3] for b in sp) + 6.0)
            clip = pymupdf.Rect(x0, y0, x1, y1)
            pm = page.get_pixmap(dpi=self.dpi, clip=clip, alpha=False)
            arr = np.frombuffer(pm.samples, dtype=np.uint8).reshape(pm.height, pm.width, 3)
            mask = np.any(arr < 195, axis=2)
            ys, xs = np.where(mask)
            if len(xs) == 0:
                continue
            r0, r1 = int(ys.min()), int(ys.max()) + 1
            c0, c1 = int(xs.min()), int(xs.max()) + 1
            tight_mask = mask[r0:r1, c0:c1]
            # Exact pt coordinates of tight_mask's top-left pixel
            tx0 = x0 - ox + c0 / self.scale
            ty0 = y0 - oy + r0 / self.scale
            tx1 = x0 - ox + c1 / self.scale
            ty1 = y0 - oy + r1 / self.scale
            results[eid] = {
                "bbox": (tx0, ty0, tx1, ty1),
                "mask": tight_mask,
                "w": tx1 - tx0,
                "h": ty1 - ty0,
            }
        return results

    def ink_overlap_with_mask(self, text_rec: dict, obstacle_mask: np.ndarray, dx: float = 0.0, dy: float = 0.0) -> int:
        """Count overlapping ink pixels when text_rec is shifted by (dx, dy)."""
        bx0, by0, _, _ = text_rec["bbox"]
        tmask = text_rec["mask"]
        th, tw = tmask.shape
        oh, ow = obstacle_mask.shape
        px0 = int(round((bx0 + dx) * self.scale))
        py0 = int(round((by0 + dy) * self.scale))
        px1 = px0 + tw
        py1 = py0 + th
        # Intersection with obstacle bounds
        ox0 = max(0, px0)
        oy0 = max(0, py0)
        ox1 = min(ow, px1)
        oy1 = min(oh, py1)
        if ox1 <= ox0 or oy1 <= oy0:
            return 0
        sub_obs = obstacle_mask[oy0:oy1, ox0:ox1]
        sub_txt = tmask[oy0 - py0:oy1 - py0, ox0 - px0:ox1 - px0]
        return int(np.sum(sub_obs & sub_txt))

    def check_violations(self, measured: dict[str, dict]) -> dict[str, dict]:
        """Detect genuine layout violations for each measured text element.

        Returns dict[eid -> {'out_of_canvas': list[str], 'curve_overlap': bool,
                             'leghandle_overlap': bool, 'text_overlaps': list[str]}].
        """
        violations: dict[str, dict] = {}
        eids = list(measured.keys())

        for eid in eids:
            rec = measured[eid]
            bx0, by0, bx1, by1 = rec["bbox"]
            ovf = []
            if bx0 < -0.25:
                ovf.append("left")
            if by0 < -0.25:
                ovf.append("top")
            if bx1 > self.W + 0.25:
                ovf.append("right")
            if by1 > self.H + 0.25:
                ovf.append("bottom")

            # Curve / stick collision: either >=6 solid ink pixels at 288dpi OR
            # shrunk inner bbox intersected by a curve/stick segment (catches sticks cutting through spaces)
            ink_cs = self.ink_overlap_with_mask(rec, self.curves_sticks_mask)
            inner_rect = (bx0 + 0.60, by0 + 0.60, bx1 - 0.60, by1 - 0.60)
            seg_cs = any_segment_hits_rect(self.curve_stick_segs, inner_rect)
            curve_ov = (ink_cs >= 6) or seg_cs

            # Legend handle collision
            ink_lh = self.ink_overlap_with_mask(rec, self.leghandles_mask)
            lh_ov = ink_lh >= 6

            text_ovs = []
            for other in eids:
                if other == eid:
                    continue
                obx0, oby0, obx1, oby1 = measured[other]["bbox"]
                ix = min(bx1, obx1) - max(bx0, obx0)
                iy = min(by1, oby1) - max(by0, oby0)
                if ix > 0.50 and iy > 0.50:
                    text_ovs.append(other)

            if ovf or curve_ov or lh_ov or text_ovs:
                violations[eid] = {
                    "out_of_canvas": ovf,
                    "curve_overlap": curve_ov,
                    "leghandle_overlap": lh_ov,
                    "text_overlaps": text_ovs,
                }
        return violations

    def find_best_shift(
        self,
        eid: str,
        rec: dict,
        measured: dict[str, dict],
        target_dx: float = 0.0,
        target_dy: float = 0.0,
        bounds: tuple[float, float, float, float] | None = None,
        prefer_up: bool = True,
        search_radius_x: float = 40.0,
        search_radius_y: float = 35.0,
        avoid_spines: bool = False,
    ) -> tuple[float, float] | None:
        """Fast collision-free candidate search in NumPy around (target_dx, target_dy)."""
        bx0, by0, bx1, by1 = rec["bbox"]
        if bounds is None:
            min_x, min_y, max_x, max_y = 1.0, 1.0, self.W - 1.0, self.H - 1.0
        else:
            min_x, min_y, max_x, max_y = bounds

        other_bboxes = [
            measured[o]["bbox"] for o in measured if o != eid
        ]

        # Build candidate offsets centered on (target_dx, target_dy)
        dy_steps = [0.0]
        step_list_y = [1.0, 2.0, 3.0, 4.0, 5.5, 7.0, 9.0, 11.5, 14.0, 17.0, 20.0, 24.0, 29.0, 35.0, 44.0, 55.0, 70.0]
        for s in step_list_y:
            if s > search_radius_y:
                break
            if prefer_up:
                dy_steps.extend([-s, s])
            else:
                dy_steps.extend([s, -s])

        dx_steps = [0.0]
        step_list_x = [1.5, 3.0, 5.0, 7.5, 10.5, 14.0, 18.0, 23.0, 29.0, 36.0, 45.0, 55.0, 70.0, 90.0, 115.0, 145.0, 180.0]
        for s in step_list_x:
            if s > search_radius_x:
                break
            dx_steps.extend([-s, s])

        # Clamp target_dx/target_dy first to satisfy bounds if needed
        base_dx = target_dx
        base_dy = target_dy
        if bx0 + base_dx < min_x:
            base_dx = min_x - bx0
        elif bx1 + base_dx > max_x:
            base_dx = max_x - bx1
        if by0 + base_dy < min_y:
            base_dy = min_y - by0
        elif by1 + base_dy > max_y:
            base_dy = max_y - by1

        best = None
        best_cost = float("inf")

        for margin in (1.0, 0.35, 0.0):
            for ox in dx_steps:
                dx = base_dx + ox
                nx0, nx1 = bx0 + dx, bx1 + dx
                if nx0 < min_x or nx1 > max_x:
                    continue
                for oy in dy_steps:
                    dy = base_dy + oy
                    ny0, ny1 = by0 + dy, by1 + dy
                    if ny0 < min_y or ny1 > max_y:
                        continue
                    cost = math.hypot(dx - target_dx, dy - target_dy) + 0.05 * abs(ox)
                    if cost >= best_cost:
                        continue

                    # Check text-text overlap with margin
                    hit_text = False
                    for obx0, oby0, obx1, oby1 in other_bboxes:
                        if min(nx1, obx1) - max(nx0, obx0) > -margin and min(ny1, oby1) - max(ny0, oby0) > -margin:
                            hit_text = True
                            break
                    if hit_text:
                        continue

                    # Check curve/stick segment clearance + ink overlap
                    pad_r = max(0.0, margin * 0.7)
                    test_rect = (nx0 - pad_r, ny0 - pad_r, nx1 + pad_r, ny1 + pad_r)
                    if any_segment_hits_rect(self.curve_stick_segs, test_rect):
                        continue
                    if self.ink_overlap_with_mask(rec, self.curves_sticks_mask, dx, dy) > 0:
                        continue
                    if self.ink_overlap_with_mask(rec, self.leghandles_mask, dx, dy) > 0:
                        continue
                    if avoid_spines and self.ink_overlap_with_mask(rec, self.spines_mask, dx, dy) > 0:
                        continue

                    best_cost = cost
                    best = (dx, dy)
            if best is not None:
                return best

        return best

    def apply_shift_and_update(self, eid: str, dx: float, dy: float, measured: dict[str, dict]) -> None:
        if eid not in self.by_id:
            return
        shift_group_position(self.by_id[eid], dx, dy)
        if eid in measured:
            bx0, by0, bx1, by1 = measured[eid]["bbox"]
            measured[eid]["bbox"] = (bx0 + dx, by0 + dy, bx1 + dx, by1 + dy)
