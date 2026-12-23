"""Comprehensive synthetic test suite for plot_cycles.py (official v2 contract).

Tests all 7 multi-instrument & electrochemical archetypes plus an SVG-XML
Harbor-replica verifier checking exact width, Arial 5-7 pt typography,
mandatory gid naming, curve/metric numerical parity, clipping, and performance.

Run with:
    PYTHONDONTWRITEBYTECODE=1 python -u -B tests/test_cycles.py
"""
from __future__ import annotations

import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time
import unittest
import xml.etree.ElementTree as ET

sys.dont_write_bytecode = True

PKG_DIR = Path(__file__).resolve().parent.parent
if str(PKG_DIR) not in sys.path:
    sys.path.insert(0, str(PKG_DIR))

import numpy as np
import pandas as pd

import plot_cycles


# ---------------------------------------------------------------------------
# Harbor-replica SVG-XML verifier
# ---------------------------------------------------------------------------

def _parse_svg_path_points(d: str) -> list[tuple[float, float]]:
    pts: list[tuple[float, float]] = []
    tokens = re.findall(r"[MLZmlz]|[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?", d)
    i = 0
    cmd = None
    while i < len(tokens):
        if tokens[i] in "MLZmlz":
            cmd = tokens[i]
            i += 1
            if cmd in "Zz":
                continue
        if cmd in ("M", "L"):
            pts.append((float(tokens[i]), float(tokens[i + 1])))
            i += 2
        else:
            i += 1
    return pts


def _calibrate_axis(axis_el: ET.Element, is_x: bool) -> tuple[float, float]:
    prefix = "xtick_" if is_x else "ytick_"
    pairs: list[tuple[float, float]] = []
    for child in axis_el:
        if not child.attrib.get("id", "").startswith(prefix):
            continue
        use_el = next((el for el in child.iter() if el.tag.endswith("use")), None)
        txt_el = next((el for el in child.iter() if el.tag.endswith("text")), None)
        if use_el is None or txt_el is None:
            continue
        raw_txt = "".join(txt_el.itertext()).strip().replace("\u2212", "-")
        try:
            val = float(raw_txt)
        except ValueError:
            continue
        coord = float(use_el.attrib["x" if is_x else "y"])
        pairs.append((coord, val))
    assert len(pairs) >= 2, f"Insufficient ticks to calibrate axis: {pairs}"
    c = np.array([p[0] for p in pairs], dtype=float)
    v = np.array([p[1] for p in pairs], dtype=float)
    slope, intercept = np.polyfit(c, v, 1)
    # Confirm linear scale fit is exact
    pred = slope * c + intercept
    max_resid = float(np.max(np.abs(pred - v)))
    v_span = max(float(np.max(v) - np.min(v)), 1.0)
    assert max_resid / v_span < 1e-4, f"Non-linear tick mapping detected: resid={max_resid}"
    return float(slope), float(intercept)


def _find_axis_child(axes_el: ET.Element, tick_prefix: str) -> ET.Element:
    for child in axes_el:
        if child.attrib.get("id", "").startswith("matplotlib.axis_"):
            if any(c.attrib.get("id", "").startswith(tick_prefix) for c in child):
                return child
    raise AssertionError(f"Could not find axis with {tick_prefix} in {axes_el.attrib.get('id')}")


def verify_svg_contract(
    svg_path: Path,
    expected_width_cm: float,
    expected_chg: dict[int, tuple[np.ndarray, np.ndarray]],
    expected_dchg: dict[int, tuple[np.ndarray, np.ndarray]],
    expected_labels: list[int],
    forbidden_cycles: list[int],
    expected_ret: dict[int, float],
    expected_ce: dict[int, float],
) -> None:
    """Strictly verify all Harbor v2 SVG grading criteria."""
    assert svg_path.is_file(), f"Missing SVG: {svg_path}"
    root = ET.parse(svg_path).getroot()
    assert root.tag.endswith("svg")

    # 1. Exact physical width
    w_pt = float(root.attrib["width"].removesuffix("pt"))
    w_cm = w_pt * 2.54 / 72.0
    assert abs(w_cm - expected_width_cm) < 0.05, f"SVG width {w_cm:.4f} cm != {expected_width_cm} cm"

    # 2. Editable <text>, Arial font, 5-7 pt (superscripts exempted)
    texts = [el for el in root.iter() if el.tag.endswith("text")]
    assert len(texts) >= 15, f"Too few <text> elements ({len(texts)}); was svg.fonttype='none' set?"
    all_text_joined = []
    for t in texts:
        tspans = [el for el in t if el.tag.endswith("tspan")]
        if tspans:
            txt_clean = "".join((ts.text or "") for ts in tspans).replace("\xa0", " ")
        else:
            txt_clean = "".join(t.itertext()).replace("\xa0", " ")
        all_text_joined.append(txt_clean)
        st = t.attrib.get("style", "")
        if st:
            m_sz = re.search(r"font-size:\s*([0-9.]+)", st)
            assert m_sz, f"Missing font-size on <text>: {st}"
            sz = float(m_sz.group(1))
            assert 5.0 <= sz <= 7.0, f"<text> font-size {sz} outside [5, 7] pt"
            assert "arial" in st.lower(), f"Arial missing in <text> font-family: {st}"
        for ts in t.iter():
            if ts.tag.endswith("tspan"):
                ts_st = ts.attrib.get("style", "")
                if "font-family:" in ts_st:
                    assert "arial" in ts_st.lower(), f"Arial missing in <tspan>: {ts_st}"
                m_sz = re.search(r"font-size:\s*([0-9.]+)", ts_st)
                if m_sz:
                    sz = float(m_sz.group(1))
                    # Main text 5-7 pt; superscript -1 at ~4.55 pt allowed
                    y_val = float(ts.attrib.get("y", "0"))
                    if abs(y_val) < 1.0:
                        assert 5.0 <= sz <= 7.0, f"Non-superscript <tspan> font-size {sz} outside [5, 7] pt"

    joined = " ".join(all_text_joined)
    for required_tok in ("Specific capacity", "mAh", "Voltage", "V", "Cycle number", "Capacity retention", "Coulombic efficiency", "%"):
        assert required_tok in joined, f"Missing required axis text token {required_tok!r}"

    # 3. Map clipPaths and element IDs
    clips: dict[str, tuple[float, float, float, float]] = {}
    for cp in root.iter():
        if cp.tag.endswith("clipPath"):
            rect = next((c for c in cp if c.tag.endswith("rect")), None)
            if rect is not None:
                x0 = float(rect.attrib["x"])
                y0 = float(rect.attrib["y"])
                clips[cp.attrib["id"]] = (x0, y0, x0 + float(rect.attrib["width"]), y0 + float(rect.attrib["height"]))

    id_map = {el.attrib["id"]: el for el in root.iter() if "id" in el.attrib}

    # 4. Calibrate axes
    axes_els = [el for el in root.iter() if el.attrib.get("id", "").startswith("axes_")]
    assert len(axes_els) == 3, f"Expected 3 axes groups (ax1, ax2, ax2_r), found {len(axes_els)}"
    ax1, ax2, ax3 = axes_els[0], axes_els[1], axes_els[2]
    ax1_x = _calibrate_axis(_find_axis_child(ax1, "xtick_"), True)
    ax1_y = _calibrate_axis(_find_axis_child(ax1, "ytick_"), False)
    ax2_x = _calibrate_axis(_find_axis_child(ax2, "xtick_"), True)
    ax2_y = _calibrate_axis(_find_axis_child(ax2, "ytick_"), False)
    ax3_y = _calibrate_axis(_find_axis_child(ax3, "ytick_"), False)

    # 5. Verify forbidden cycles have ZERO gids
    for fc in forbidden_cycles:
        for pref in ("chg", "dchg", "cyclabel"):
            assert f"{pref}-{fc}" not in id_map, f"Forbidden gid {pref}-{fc} found in SVG!"

    # 6. Verify expected charge & discharge curves
    p1_clip_box = None
    for pref, expected_map in (("chg", expected_chg), ("dchg", expected_dchg)):
        for cyc, (q_gt, v_gt) in expected_map.items():
            gid = f"{pref}-{cyc}"
            assert gid in id_map, f"Missing curve gid {gid}"
            el = id_map[gid]
            path_el = next(c for c in el if c.tag.endswith("path"))
            pts = _parse_svg_path_points(path_el.attrib["d"])
            clip_id = re.search(r"#([^)]+)", path_el.attrib["clip-path"]).group(1)
            x0, y0, x1, y1 = clips[clip_id]
            p1_clip_box = (x0, y0, x1, y1)
            for px, py in pts:
                assert x0 - 0.5 <= px <= x1 + 0.5 and y0 - 0.5 <= py <= y1 + 0.5, (
                    f"{gid} point ({px},{py}) outside clip box {(x0, y0, x1, y1)}"
                )
            q_rec = np.array([ax1_x[0] * px + ax1_x[1] for px, _ in pts])
            v_rec = np.array([ax1_y[0] * py + ax1_y[1] for _, py in pts])
            assert len(q_rec) == len(q_gt), f"{gid} point count {len(q_rec)} != {len(q_gt)}"
            assert float(np.max(np.abs(q_rec - q_gt))) < 0.05, f"{gid} capacity mismatch"
            assert float(np.max(np.abs(v_rec - v_gt))) < 0.005, f"{gid} voltage mismatch"

    # Also ensure partial cycles don't emit the absent half-cycle gid
    for cyc in expected_labels:
        if cyc not in expected_chg:
            assert f"chg-{cyc}" not in id_map, f"Unexpected chg-{cyc} for cycle without charge"
        if cyc not in expected_dchg:
            assert f"dchg-{cyc}" not in id_map, f"Unexpected dchg-{cyc} for cycle without discharge"

    # 7. Verify cyclabel-<n> presence, text, and non-overlap with curve plot area
    for cyc in expected_labels:
        gid = f"cyclabel-{cyc}"
        assert gid in id_map, f"Missing {gid}"
        lbl_el = id_map[gid]
        txt_el = next(el for el in lbl_el.iter() if el.tag.endswith("text"))
        txt = "".join(txt_el.itertext()).strip()
        assert re.search(rf"\b{cyc}\b", txt), f"{gid} text {txt!r} does not contain cycle {cyc}"
        if p1_clip_box is not None and "y" in txt_el.attrib:
            ly = float(txt_el.attrib["y"])
            # Legend sits ABOVE the Panel 1 clip box (in SVG y-down coords, ly < y0)
            assert ly < p1_clip_box[1], f"{gid} y={ly} is not clear above curve area y0={p1_clip_box[1]}"

    # 8. Verify retention and ce points & strict visibility inside clip box
    for gid, y_cal, gt_map in (("retention", ax2_y, expected_ret), ("ce", ax3_y, expected_ce)):
        assert gid in id_map, f"Missing {gid}"
        el = id_map[gid]
        path_el = next(c for c in el if c.tag.endswith("path"))
        pts = _parse_svg_path_points(path_el.attrib["d"])
        uses = [u for u in el.iter() if u.tag.endswith("use")]
        clip_id = re.search(r"#([^)]+)", path_el.attrib["clip-path"]).group(1)
        x0, y0, x1, y1 = clips[clip_id]
        assert len(pts) == len(gt_map) == len(uses), (
            f"{gid} point count mismatch: path={len(pts)}, use={len(uses)}, gt={len(gt_map)}"
        )
        gt_cycles = sorted(gt_map.keys())
        for (px, py), cyc_gt in zip(pts, gt_cycles):
            assert x0 <= px <= x1 and y0 <= py <= y1, (
                f"{gid} cycle {cyc_gt} clipped outside plot box {(x0, y0, x1, y1)}: ({px}, {py})"
            )
            c_rec = ax2_x[0] * px + ax2_x[1]
            y_rec = y_cal[0] * py + y_cal[1]
            assert abs(c_rec - cyc_gt) < 0.01, f"{gid} cycle mismatch: {c_rec} vs {cyc_gt}"
            assert abs(y_rec - gt_map[cyc_gt]) < 0.05, (
                f"{gid} cycle {cyc_gt} value mismatch: {y_rec:.4f}% vs {gt_map[cyc_gt]:.4f}%"
            )


# ---------------------------------------------------------------------------
# Synthetic cycler dataset generators
# ---------------------------------------------------------------------------

def _voltage_profile(n: int, v_start: float, v_end: float) -> np.ndarray:
    t = np.linspace(0.0, 1.0, n)
    # Smooth S-like electrochemistry plateau curve
    return v_start + (v_end - v_start) * (0.15 * t + 0.7 * (0.5 - 0.5 * np.cos(math.pi * t)) + 0.15 * t**2)


class TestBatteryCyclingSuite(unittest.TestCase):
    def _run_case(self, csv_text: str, req_obj: dict, *, encoding: str = "utf-8", pre_file: str | None = None):
        with tempfile.TemporaryDirectory(prefix="bat_v2_test_") as td:
            tdir = Path(td)
            csv_p = tdir / "data.csv"
            req_p = tdir / "req.json"
            out_d = tdir / "out"
            csv_p.write_text(csv_text, encoding=encoding, newline="\n")
            req_p.write_text(json.dumps(req_obj, indent=2), encoding="utf-8")
            if pre_file is not None:
                out_d.mkdir(parents=True, exist_ok=True)
                (out_d / pre_file).write_text("preserve-me", encoding="utf-8")

            t0 = time.perf_counter()
            rc = plot_cycles.run(str(csv_p), str(req_p), str(out_d))
            elapsed = time.perf_counter() - t0
            self.assertEqual(rc, 0)
            svg_bytes = (out_d / "figure.svg").read_bytes()
            self.assertTrue((out_d / "figure.png").is_file())
            if pre_file is not None:
                self.assertEqual((out_d / pre_file).read_text(encoding="utf-8"), "preserve-me")
            # Copy svg to a temp file we return? Better return bytes + verify inside caller via helper!
            return svg_bytes, elapsed

    def _verify_bytes(self, svg_bytes: bytes, **kwargs) -> None:
        with tempfile.TemporaryDirectory(prefix="bat_svg_chk_") as td:
            p = Path(td) / "figure.svg"
            p.write_bytes(svg_bytes)
            verify_svg_contract(p, **kwargs)

    # 1. Neware single-column with CC_Chg + CV_Chg (reset per step -> stitch!) + Rest + CC_DChg
    def test_01_neware_single_col_cc_cv_stitch_8_3cm(self):
        mass_mg = 2.5
        mass_g = mass_mg / 1000.0
        rows = ["Record ID,Cycle ID,Step ID,Step Type,Time(s),Voltage(V),Current(mA),Capacity(mAh)"]
        rec = 1
        step = 1
        gt_chg, gt_dchg = {}, {}
        gt_q_chg, gt_q_dchg = {}, {}

        # Initial OCV Rest
        for k in range(4):
            rows.append(f"{rec},1,{step},Rest,{k*30},3.400,0.000,0.000")
            rec += 1
        step += 1

        for cyc in range(1, 21):
            q_cc = 0.42 - 0.003 * (cyc - 1)
            q_cv = 0.06 - 0.0005 * (cyc - 1)
            q_dc = (q_cc + q_cv) * (0.88 if cyc == 1 else 0.994)

            # CC_Chg (0 -> q_cc)
            q1 = np.linspace(0.0, q_cc, 15)
            v1 = _voltage_profile(15, 3.45, 4.30)
            for qi, vi in zip(q1, v1):
                rows.append(f"{rec},{cyc},{step},CC_Chg,{rec*10},{vi:.4f},0.2500,{qi:.6f}")
                rec += 1
            step += 1

            # CV_Chg (resets to 0 -> q_cv, constant 4.30 V, decaying current)
            q2 = np.linspace(0.0, q_cv, 8)
            v2 = np.full(8, 4.30)
            i2 = np.linspace(0.24, 0.02, 8)
            for qi, vi, ii in zip(q2, v2, i2):
                rows.append(f"{rec},{cyc},{step},CV_Chg,{rec*10},{vi:.4f},{ii:.4f},{qi:.6f}")
                rec += 1
            step += 1

            # Rest between charge and discharge (with voltage relaxation)
            for k in range(3):
                rows.append(f"{rec},{cyc},{step},Rest,{rec*10},{4.25 - 0.02*k:.4f},0.0000,0.0000")
                rec += 1
            step += 1

            # CC_DChg (positive current as in Neware!, 0 -> q_dc)
            q3 = np.linspace(0.0, q_dc, 15)
            v3 = _voltage_profile(15, 4.18, 2.80)
            for qi, vi in zip(q3, v3):
                rows.append(f"{rec},{cyc},{step},CC_DChg,{rec*10},{vi:.4f},0.2500,{qi:.6f}")
                rec += 1
            step += 1

            q_stitched = np.concatenate([q1, q2 + q_cc]) / mass_g
            v_stitched = np.concatenate([v1, v2])
            gt_q_chg[cyc] = float(np.max(q_stitched))
            gt_q_dchg[cyc] = float(np.max(q3 / mass_g))
            if cyc in (1, 2, 5, 10, 20):
                gt_chg[cyc] = (q_stitched, v_stitched)
                gt_dchg[cyc] = (q3 / mass_g, v3)

        req = {
            "active_mass": mass_mg,
            "active_mass_unit": "mg",
            "cycles": [1, 2, 5, 10, 20],
            "retention_base_cycle": 1,
            "retention_of": "discharge",
            "coulombic_efficiency": "discharge/charge",
            "width_cm": 8.3,
        }
        svg_bytes, _ = self._run_case("\n".join(rows), req)
        gt_ret = {c: 100.0 * gt_q_dchg[c] / gt_q_dchg[1] for c in range(1, 21)}
        gt_ce = {c: 100.0 * gt_q_dchg[c] / gt_q_chg[c] for c in range(1, 21)}
        self._verify_bytes(
            svg_bytes,
            expected_width_cm=8.3,
            expected_chg=gt_chg,
            expected_dchg=gt_dchg,
            expected_labels=[1, 2, 5, 10, 20],
            forbidden_cycles=[50, 100],
            expected_ret=gt_ret,
            expected_ce=gt_ce,
        )

    # 2. Arbin dual-column (Ah), mV voltage, g mass, Temperature(C), NO Step Type (Current sign!)
    def test_02_arbin_dual_col_mv_g_no_step_type_17_1cm(self):
        mass_g = 0.0040  # 4.0 mg given in grams
        rows = [
            "Data_Point,Test_Time(s),Step_Index,Cycle_Index,Current(A),Voltage(mV),"
            "Charge_Capacity(Ah),Discharge_Capacity(Ah),Charge_Energy(Wh),dV/dt(V/s),Temperature(C)"
        ]
        dp = 1
        gt_chg, gt_dchg = {}, {}
        gt_q_chg, gt_q_dchg = {}, {}

        for cyc in range(1, 16):
            # Rest (I = 0)
            for _ in range(3):
                rows.append(f"{dp},{dp*10},1,{cyc},0.0,3400.0,0.0,0.0,0.0,0.0,25.1")
                dp += 1

            q_cc_ah = (0.65 - 0.005 * (cyc - 1)) / 1000.0
            q_cv_ah = 0.08 / 1000.0
            q_dc_ah = (q_cc_ah + q_cv_ah) * (0.90 if cyc == 1 else 0.996)

            # CC charge (Step_Index 2, cumulative Charge_Capacity(Ah))
            q1 = np.linspace(0.0, q_cc_ah, 12)
            v1 = _voltage_profile(12, 3.45, 4.25)
            for qi, vi in zip(q1, v1):
                rows.append(f"{dp},{dp*10},2,{cyc},0.0005,{vi*1000:.2f},{qi:.8f},0.0,0.0,0.001,25.2")
                dp += 1

            # CV charge (Step_Index 3, CONTINUES cumulatively in dual-column Arbin!)
            q2 = np.linspace(q_cc_ah, q_cc_ah + q_cv_ah, 6)
            v2 = np.full(6, 4.25)
            i2 = np.linspace(0.00045, 0.00005, 6)
            for qi, vi, ii in zip(q2, v2, i2):
                rows.append(f"{dp},{dp*10},3,{cyc},{ii:.6f},{vi*1000:.2f},{qi:.8f},0.0,0.0,0.0,25.2")
                dp += 1

            # Rest (Charge_Capacity stays at final value during rest — must be excluded!)
            for _ in range(3):
                rows.append(f"{dp},{dp*10},4,{cyc},0.0,4210.0,{q_cc_ah+q_cv_ah:.8f},0.0,0.0,-0.01,25.1")
                dp += 1

            # Discharge (I < 0, Discharge_Capacity(Ah))
            q3 = np.linspace(0.0, q_dc_ah, 12)
            v3 = _voltage_profile(12, 4.15, 2.75)
            for qi, vi in zip(q3, v3):
                rows.append(f"{dp},{dp*10},5,{cyc},-0.0005,{vi*1000:.2f},{q_cc_ah+q_cv_ah:.8f},{qi:.8f},0.0,-0.001,25.3")
                dp += 1

            q_chg_spec = np.concatenate([q1, q2]) * 1000.0 / mass_g
            v_chg = np.concatenate([v1, v2])
            q_dchg_spec = q3 * 1000.0 / mass_g
            gt_q_chg[cyc] = float(np.max(q_chg_spec))
            gt_q_dchg[cyc] = float(np.max(q_dchg_spec))
            if cyc in (1, 2, 5, 10):
                gt_chg[cyc] = (q_chg_spec, v_chg)
                gt_dchg[cyc] = (q_dchg_spec, v3)

        req = {
            "active_mass": mass_g,
            "active_mass_unit": "g",
            "cycles": [1, 2, 5, 10],
            "retention_base_cycle": 1,
            "retention_of": "discharge",
            "coulombic_efficiency": "discharge/charge",
            "width_cm": 17.1,
        }
        svg_bytes, _ = self._run_case("\n".join(rows), req)
        gt_ret = {c: 100.0 * gt_q_dchg[c] / gt_q_dchg[1] for c in range(1, 16)}
        gt_ce = {c: 100.0 * gt_q_dchg[c] / gt_q_chg[c] for c in range(1, 16)}
        self._verify_bytes(
            svg_bytes,
            expected_width_cm=17.1,
            expected_chg=gt_chg,
            expected_dchg=gt_dchg,
            expected_labels=[1, 2, 5, 10],
            forbidden_cycles=[20, 50],
            expected_ret=gt_ret,
            expected_ce=gt_ce,
        )

    # 3. Biologic EC-Lab shuffled columns + UTF-8 BOM + numeric `mode` + <I>/mA + Q charge/mA.h
    def test_03_biologic_shuffled_bom_headers(self):
        mass_mg = 5.0
        mass_g = mass_mg / 1000.0
        rows = [
            "Q discharge/mA.h,half cycle,mode,dq/mA.h,Ewe/V,cycle number,<I>/mA,Q charge/mA.h,(Q-Qo)/mA.h"
        ]
        gt_chg, gt_dchg = {}, {}
        gt_q_chg, gt_q_dchg = {}, {}

        for cyc in range(1, 11):
            # OCV rest (mode=3, I=0)
            rows.append(f"0.0,0,3,0.0,3.30,{cyc},0.0,0.0,0.0")
            q_c = np.linspace(0.0, 0.90 - 0.01 * cyc, 10)
            v_c = _voltage_profile(10, 3.35, 4.20)
            for qi, vi in zip(q_c, v_c):
                rows.append(f"0.0,0,1,0.01,{vi:.4f},{cyc},0.400,{qi:.6f},{qi:.6f}")
            q_d = np.linspace(0.0, (0.90 - 0.01 * cyc) * 0.96, 10)
            v_d = _voltage_profile(10, 4.10, 2.90)
            for qi, vi in zip(q_d, v_d):
                rows.append(f"{qi:.6f},1,1,-0.01,{vi:.4f},{cyc},-0.400,{q_c[-1]:.6f},{q_c[-1]-qi:.6f}")
            gt_q_chg[cyc] = float(q_c[-1] / mass_g)
            gt_q_dchg[cyc] = float(q_d[-1] / mass_g)
            if cyc in (1, 5, 10):
                gt_chg[cyc] = (q_c / mass_g, v_c)
                gt_dchg[cyc] = (q_d / mass_g, v_d)

        req = {
            "active_mass": mass_mg,
            "active_mass_unit": "mg",
            "cycles": [1, 5, 10],
            "retention_base_cycle": 1,
            "retention_of": "discharge",
            "coulombic_efficiency": "discharge/charge",
            "width_cm": 8.3,
        }
        svg_bytes, _ = self._run_case("\n".join(rows), req, encoding="utf-8-sig")
        gt_ret = {c: 100.0 * gt_q_dchg[c] / gt_q_dchg[1] for c in range(1, 11)}
        gt_ce = {c: 100.0 * gt_q_dchg[c] / gt_q_chg[c] for c in range(1, 11)}
        self._verify_bytes(
            svg_bytes,
            expected_width_cm=8.3,
            expected_chg=gt_chg,
            expected_dchg=gt_dchg,
            expected_labels=[1, 5, 10],
            forbidden_cycles=[2, 20],
            expected_ret=gt_ret,
            expected_ce=gt_ce,
        )

    # 4. Chinese headers (Land / Neware CN) with CC+CV Chinese tokens
    def test_04_chinese_headers_and_steps(self):
        mass_mg = 1.8
        mass_g = mass_mg / 1000.0
        rows = ["循环号,工步状态,电压/V,电流/mA,容量/mA.h,温度(°C)"]
        gt_chg, gt_dchg = {}, {}
        gt_q_chg, gt_q_dchg = {}, {}

        for cyc in range(1, 9):
            rows.append(f"{cyc},静置,3.20,0.0,0.0,25.0")
            q1 = np.linspace(0.0, 0.25 - 0.004 * cyc, 10)
            v1 = _voltage_profile(10, 3.25, 3.65)
            for qi, vi in zip(q1, v1):
                rows.append(f"{cyc},恒流充电,{vi:.4f},0.18,{qi:.6f},25.0")
            q2 = np.linspace(0.0, 0.04, 5)
            v2 = np.full(5, 3.65)
            for qi, vi in zip(q2, v2):
                rows.append(f"{cyc},恒压充电,{vi:.4f},0.05,{qi:.6f},25.0")
            rows.append(f"{cyc},搁置,3.55,0.0,0.0,25.0")
            q3 = np.linspace(0.0, (q1[-1] + q2[-1]) * 0.985, 10)
            v3 = _voltage_profile(10, 3.45, 2.50)
            for qi, vi in zip(q3, v3):
                rows.append(f"{cyc},恒流放电,{vi:.4f},0.18,{qi:.6f},25.0")

            qc_full = np.concatenate([q1, q2 + q1[-1]]) / mass_g
            vc_full = np.concatenate([v1, v2])
            gt_q_chg[cyc] = float(np.max(qc_full))
            gt_q_dchg[cyc] = float(np.max(q3 / mass_g))
            if cyc in (1, 2, 5):
                gt_chg[cyc] = (qc_full, vc_full)
                gt_dchg[cyc] = (q3 / mass_g, v3)

        req = {
            "active_mass": mass_mg,
            "active_mass_unit": "mg",
            "cycles": [1, 2, 5],
            "retention_base_cycle": 1,
            "retention_of": "discharge",
            "coulombic_efficiency": "discharge/charge",
            "width_cm": 8.3,
        }
        svg_bytes, _ = self._run_case("\n".join(rows), req)
        gt_ret = {c: 100.0 * gt_q_dchg[c] / gt_q_dchg[1] for c in range(1, 9)}
        gt_ce = {c: 100.0 * gt_q_dchg[c] / gt_q_chg[c] for c in range(1, 9)}
        self._verify_bytes(
            svg_bytes,
            expected_width_cm=8.3,
            expected_chg=gt_chg,
            expected_dchg=gt_dchg,
            expected_labels=[1, 2, 5],
            forbidden_cycles=[10, 50],
            expected_ret=gt_ret,
            expected_ce=gt_ce,
        )

    # 5. Discharge-first anode half-cell, partial Cycle 1 & Cycle 12, missing Cycle 5,
    #    reverse CE (charge/discharge), retention_of="charge", retention_base_cycle=2,
    #    low CE (~48%) and overcharge CE (>100%), requested non-existent Cycle 500!
    def test_05_discharge_first_missing_and_partial_cycles(self):
        mass_mg = 1.2
        mass_g = mass_mg / 1000.0
        rows = ["Cycle,Step Type,Voltage[V],Current[mA],Capacity[mAh]"]
        gt_chg, gt_dchg = {}, {}
        gt_q_chg, gt_q_dchg = {}, {}

        # Cycle 1: ONLY discharge (initial lithiation)
        q1_d = np.linspace(0.0, 0.54, 12)
        v1_d = _voltage_profile(12, 1.80, 0.01)
        for qi, vi in zip(q1_d, v1_d):
            rows.append(f"1,Discharge,{vi:.4f},-0.12,{qi:.6f}")
        gt_q_dchg[1] = float(q1_d[-1] / mass_g)
        gt_dchg[1] = (q1_d / mass_g, v1_d)

        # Cycles 2..11 (skipping Cycle 5 completely!)
        for cyc in range(2, 12):
            if cyc == 5:
                continue
            qd_end = 0.48 - 0.01 * (cyc - 2)
            if cyc == 2:
                qc_end = qd_end * 0.48  # Very low CE (48%) -> must NOT be clipped!
            elif cyc == 8:
                qc_end = qd_end * 1.075  # CE = 107.5% -> must NOT be clipped!
            else:
                qc_end = qd_end * 0.985

            qd = np.linspace(0.0, qd_end, 10)
            vd = _voltage_profile(10, 1.50, 0.01)
            for qi, vi in zip(qd, vd):
                rows.append(f"{cyc},Discharge,{vi:.4f},-0.12,{qi:.6f}")
            rows.append(f"{cyc},Rest,0.12,0.0,0.0")
            qc = np.linspace(0.0, qc_end, 10)
            vc = _voltage_profile(10, 0.08, 1.50)
            for qi, vi in zip(qc, vc):
                rows.append(f"{cyc},Charge,{vi:.4f},0.12,{qi:.6f}")

            gt_q_dchg[cyc] = float(qd[-1] / mass_g)
            gt_q_chg[cyc] = float(qc[-1] / mass_g)
            if cyc in (2, 10):
                gt_dchg[cyc] = (qd / mass_g, vd)
                gt_chg[cyc] = (qc / mass_g, vc)

        # Cycle 12: ONLY charge (test interrupted before discharge)
        q12_c = np.linspace(0.0, 0.36, 10)
        v12_c = _voltage_profile(10, 0.08, 1.50)
        for qi, vi in zip(q12_c, v12_c):
            rows.append(f"12,Charge,{vi:.4f},0.12,{qi:.6f}")
        gt_q_chg[12] = float(q12_c[-1] / mass_g)

        req = {
            "active_mass": mass_mg,
            "active_mass_unit": "mg",
            "cycles": [1, 2, 5, 10, 500],
            "retention_base_cycle": 2,
            "retention_of": "charge",
            "coulombic_efficiency": "charge/discharge",
            "width_cm": 17.1,
        }
        svg_bytes, _ = self._run_case("\n".join(rows), req)
        # Retention of charge: Cycle 1 has NO charge, Cycle 5 missing, Cycle 12 HAS charge!
        gt_ret = {c: 100.0 * gt_q_chg[c] / gt_q_chg[2] for c in sorted(gt_q_chg.keys())}
        # CE: ONLY cycles having BOTH charge AND discharge (cycles 2,3,4,6,7,8,9,10,11)
        both = sorted(set(gt_q_chg.keys()) & set(gt_q_dchg.keys()))
        gt_ce = {c: 100.0 * gt_q_chg[c] / gt_q_dchg[c] for c in both}
        self.assertNotIn(1, gt_ret)
        self.assertNotIn(5, gt_ret)
        self.assertIn(12, gt_ret)
        self.assertNotIn(1, gt_ce)
        self.assertNotIn(5, gt_ce)
        self.assertNotIn(12, gt_ce)

        self._verify_bytes(
            svg_bytes,
            expected_width_cm=17.1,
            expected_chg=gt_chg,
            expected_dchg=gt_dchg,
            expected_labels=[1, 2, 10],
            forbidden_cycles=[5, 500],
            expected_ret=gt_ret,
            expected_ce=gt_ce,
        )

    # 6. No Step Type AND no Step ID, single capacity resetting on CC->CV, underscore units,
    #    plus non-empty output directory preservation!
    def test_06_no_step_type_no_step_id_cc_cv_value_reset_and_nonempty_outdir(self):
        mass_mg = 3.0
        mass_g = mass_mg / 1000.0
        rows = ["Cycle,Voltage_mV,Current_mA,Capacity_mAh"]
        gt_chg, gt_dchg = {}, {}
        gt_q_chg, gt_q_dchg = {}, {}

        for cyc in range(1, 7):
            rows.append(f"{cyc},3400.0,0.0,0.0")
            q1 = np.linspace(0.0, 0.50, 10)
            v1 = _voltage_profile(10, 3.45, 4.30)
            for qi, vi in zip(q1, v1):
                rows.append(f"{cyc},{vi*1000:.1f},1.500,{qi:.6f}")
            # Immediately followed by CV_Chg where Capacity resets to 0.0 without Step Type/ID!
            q2 = np.linspace(0.0, 0.10, 6)
            v2 = np.full(6, 4.30)
            i2 = np.linspace(1.20, 0.05, 6)
            for qi, vi, ii in zip(q2, v2, i2):
                rows.append(f"{cyc},{vi*1000:.1f},{ii:.3f},{qi:.6f}")
            rows.append(f"{cyc},4220.0,0.0,0.0")
            q3 = np.linspace(0.0, 0.58 - 0.01 * cyc, 10)
            v3 = _voltage_profile(10, 4.15, 2.80)
            for qi, vi in zip(q3, v3):
                rows.append(f"{cyc},{vi*1000:.1f},-1.500,{qi:.6f}")

            q_stitched = np.concatenate([q1, q2 + 0.50]) / mass_g
            v_stitched = np.concatenate([v1, v2])
            gt_q_chg[cyc] = float(np.max(q_stitched))
            gt_q_dchg[cyc] = float(np.max(q3 / mass_g))
            if cyc in (1, 2, 5):
                gt_chg[cyc] = (q_stitched, v_stitched)
                gt_dchg[cyc] = (q3 / mass_g, v3)

        req = {
            "active_mass": mass_mg,
            "active_mass_unit": "mg",
            "cycles": [1, 2, 5],
            "retention_base_cycle": 1,
            "retention_of": "discharge",
            "coulombic_efficiency": "discharge/charge",
            "width_cm": 8.3,
        }
        svg_bytes, _ = self._run_case("\n".join(rows), req, pre_file="keep_me.txt")
        gt_ret = {c: 100.0 * gt_q_dchg[c] / gt_q_dchg[1] for c in range(1, 7)}
        gt_ce = {c: 100.0 * gt_q_dchg[c] / gt_q_chg[c] for c in range(1, 7)}
        self._verify_bytes(
            svg_bytes,
            expected_width_cm=8.3,
            expected_chg=gt_chg,
            expected_dchg=gt_dchg,
            expected_labels=[1, 2, 5],
            forbidden_cycles=[10],
            expected_ret=gt_ret,
            expected_ce=gt_ce,
        )

    # 7. Large dataset performance (300 cycles, 30,600 rows, 9 selected cycles!) at 8.3 cm & 17.1 cm
    def test_07_large_scale_300_cycles_9_selected_performance(self):
        mass_mg = 1.5
        mass_g = mass_mg / 1000.0
        n_cycles = 300
        pts_per_half = 50
        # Build fast with numpy/pandas (30,600 rows)
        cyc_list, st_list, v_list, i_list, q_list = [], [], [], [], []
        v_chg_template = _voltage_profile(pts_per_half, 0.05, 1.20)
        v_dchg_template = _voltage_profile(pts_per_half, 1.15, 0.01)
        sel = [1, 2, 5, 10, 20, 50, 100, 200, 300]
        gt_chg, gt_dchg = {}, {}
        gt_q_chg, gt_q_dchg = {}, {}

        for cyc in range(1, n_cycles + 1):
            q_max_c = 3.60 * (0.85 + 0.15 * math.exp(-cyc / 180.0))  # ~2400 mAh/g (Si-like)
            q_max_d = q_max_c * (0.82 if cyc == 1 else 0.997)
            qc = np.linspace(0.0, q_max_c, pts_per_half)
            qd = np.linspace(0.0, q_max_d, pts_per_half)

            cyc_list.append(np.full(pts_per_half, cyc))
            st_list.append(np.full(pts_per_half, "CC_Chg"))
            v_list.append(v_chg_template)
            i_list.append(np.full(pts_per_half, 0.5))
            q_list.append(qc)

            cyc_list.append(np.array([cyc, cyc]))
            st_list.append(np.array(["Rest", "Rest"]))
            v_list.append(np.array([1.18, 1.16]))
            i_list.append(np.array([0.0, 0.0]))
            q_list.append(np.array([0.0, 0.0]))

            cyc_list.append(np.full(pts_per_half, cyc))
            st_list.append(np.full(pts_per_half, "CC_DChg"))
            v_list.append(v_dchg_template)
            i_list.append(np.full(pts_per_half, -0.5))
            q_list.append(qd)

            gt_q_chg[cyc] = float(q_max_c / mass_g)
            gt_q_dchg[cyc] = float(q_max_d / mass_g)
            if cyc in sel:
                gt_chg[cyc] = (qc / mass_g, v_chg_template)
                gt_dchg[cyc] = (qd / mass_g, v_dchg_template)

        df = pd.DataFrame({
            "Cycle ID": np.concatenate(cyc_list),
            "Step Type": np.concatenate(st_list),
            "Voltage(V)": np.concatenate(v_list),
            "Current(mA)": np.concatenate(i_list),
            "Capacity(mAh)": np.concatenate(q_list),
        })
        self.assertGreaterEqual(len(df), 30000)
        csv_text = df.to_csv(index=False)

        gt_ret = {c: 100.0 * gt_q_dchg[c] / gt_q_dchg[1] for c in range(1, n_cycles + 1)}
        gt_ce = {c: 100.0 * gt_q_dchg[c] / gt_q_chg[c] for c in range(1, n_cycles + 1)}

        for width in (8.3, 17.1):
            req = {
                "active_mass": mass_mg,
                "active_mass_unit": "mg",
                "cycles": sel + [500],
                "retention_base_cycle": 1,
                "retention_of": "discharge",
                "coulombic_efficiency": "discharge/charge",
                "width_cm": width,
            }
            svg_bytes, elapsed = self._run_case(csv_text, req)
            self.assertLess(elapsed, 20.0, f"30k-row render took too long: {elapsed:.2f}s")
            self._verify_bytes(
                svg_bytes,
                expected_width_cm=width,
                expected_chg=gt_chg,
                expected_dchg=gt_dchg,
                expected_labels=sel,
                forbidden_cycles=[500],
                expected_ret=gt_ret,
                expected_ce=gt_ce,
            )

    # 8. Subprocess CLI test (exact Harbor invocation: python -X utf8 plot_cycles.py ...)
    def test_08_subprocess_cli_exact_harbor_invocation(self):
        with tempfile.TemporaryDirectory(prefix="bat_cli_test_") as td:
            tdir = Path(td)
            csv_p = tdir / "cell.csv"
            req_p = tdir / "request.json"
            out_d = tdir / "result_dir"
            csv_p.write_text(
                "Cycle,Step Type,Voltage(V),Current(mA),Capacity(mAh)\n"
                "1,Rest,3.2,0.0,0.0\n"
                "1,CC_Chg,3.4,0.1,0.0\n"
                "1,CC_Chg,4.2,0.1,0.5\n"
                "1,CC_DChg,4.1,0.1,0.0\n"
                "1,CC_DChg,2.8,0.1,0.45\n"
                "2,CC_Chg,3.4,0.1,0.0\n"
                "2,CC_Chg,4.2,0.1,0.46\n"
                "2,CC_DChg,4.1,0.1,0.0\n"
                "2,CC_DChg,2.8,0.1,0.44\n"
                "3,CC_Chg,3.4,0.1,0.0\n"
                "3,CC_Chg,4.2,0.1,0.45\n"
                "3,CC_DChg,4.1,0.1,0.0\n"
                "3,CC_DChg,2.8,0.1,0.43\n",
                encoding="utf-8",
            )
            req_p.write_text(
                json.dumps({
                    "active_mass": 2.5,
                    "active_mass_unit": "mg",
                    "cycles": [1, 2, 3],
                    "retention_base_cycle": 1,
                    "retention_of": "discharge",
                    "coulombic_efficiency": "discharge/charge",
                    "width_cm": 8.3,
                }),
                encoding="utf-8",
            )
            env = dict(os.environ)
            env["PYTHONDONTWRITEBYTECODE"] = "1"
            proc = subprocess.run(
                [sys.executable, "-X", "utf8", "-u", "-B", str(PKG_DIR / "plot_cycles.py"),
                 str(csv_p), str(req_p), str(out_d)],
                capture_output=True,
                text=True,
                encoding="utf-8",
                env=env,
                timeout=60,
            )
            self.assertEqual(proc.returncode, 0, f"stderr={proc.stderr}")
            self.assertTrue((out_d / "figure.svg").is_file())
            self.assertTrue((out_d / "figure.png").is_file())

            # Bad arg count returns non-zero
            bad = subprocess.run(
                [sys.executable, "-X", "utf8", "-u", "-B", str(PKG_DIR / "plot_cycles.py")],
                capture_output=True,
                text=True,
                encoding="utf-8",
                env=env,
                timeout=30,
            )
            self.assertEqual(bad.returncode, 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
