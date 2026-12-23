"""Multi-instrument battery cycler CSV parser and electrochemistry calculator.

Supports Neware, Land (蓝电), Arbin, Biologic (EC-Lab), and custom Chinese/English
CSV exports with arbitrary column order, embedded header units, single or dual
capacity columns, CC+CV step stitching, optional Step Type column (falling back
to Current sign), rest exclusion, missing cycles, and partial half-cycles.
"""
from __future__ import annotations

from dataclasses import dataclass
import json
import math
from pathlib import Path
import re
import sys
from typing import Any

sys.dont_write_bytecode = True

import numpy as np
import pandas as pd


class ParseError(ValueError):
    """Raised when input data or requirements JSON violates required invariants."""


@dataclass
class RequestSpec:
    active_mass: float
    active_mass_unit: str
    mass_g: float
    cycles: list[int]
    retention_base_cycle: int
    retention_of: str  # "discharge" | "charge"
    coulombic_efficiency: str  # "discharge/charge" | "charge/discharge"
    width_cm: float


@dataclass
class HalfCycleCurve:
    cycle: int
    phase: str  # "charge" | "discharge"
    capacity: np.ndarray  # specific capacity in mAh g^-1, starting from ~0
    voltage: np.ndarray  # voltage in V
    max_capacity: float  # final / max specific capacity in mAh g^-1


@dataclass
class ParsedBatteryData:
    cycles_present: list[int]  # sorted unique cycle numbers with >=1 valid half-cycle
    charge_curves: dict[int, HalfCycleCurve]
    discharge_curves: dict[int, HalfCycleCurve]
    charge_capacities: dict[int, float]
    discharge_capacities: dict[int, float]
    retention_cycles: list[int]
    retention_values: list[float]
    ce_cycles: list[int]
    ce_values: list[float]
    selected_cycles_present: list[int]
    detected_columns: dict[str, Any]


def load_request(req_path: Path) -> RequestSpec:
    """Load and validate the official v2 request JSON."""
    if not req_path.is_file():
        raise ParseError(f"Request JSON does not exist: {req_path}")
    raw = json.loads(req_path.read_text(encoding="utf-8-sig"))
    if not isinstance(raw, dict):
        raise ParseError("Request JSON root must be a JSON object")

    # Active mass and unit
    if "active_mass" not in raw:
        raise ParseError("Missing required key 'active_mass'")
    active_mass = float(raw["active_mass"])
    if not math.isfinite(active_mass) or active_mass <= 0:
        raise ParseError(f"active_mass must be positive, got {active_mass}")

    unit_raw = str(raw.get("active_mass_unit", "mg")).strip().replace("μ", "µ").lower()
    mass_factors = {
        "mg": 1e-3,
        "milligram": 1e-3,
        "milligrams": 1e-3,
        "g": 1.0,
        "gram": 1.0,
        "grams": 1.0,
        "ug": 1e-6,
        "µg": 1e-6,
        "kg": 1e3,
    }
    if unit_raw not in mass_factors:
        raise ParseError(f"Unsupported active_mass_unit: {raw.get('active_mass_unit')}")
    mass_g = active_mass * mass_factors[unit_raw]

    # Selected cycles (preserve order, deduplicate)
    raw_cycles = raw.get("cycles", [])
    if not isinstance(raw_cycles, list):
        raise ParseError("'cycles' must be a list of integers")
    cycles: list[int] = []
    seen_c: set[int] = set()
    for item in raw_cycles:
        c = int(round(float(item)))
        if c not in seen_c:
            seen_c.add(c)
            cycles.append(c)

    if "retention_base_cycle" not in raw:
        raise ParseError("Missing required key 'retention_base_cycle'")
    retention_base_cycle = int(round(float(raw["retention_base_cycle"])))

    retention_of = str(raw.get("retention_of", "discharge")).strip().lower()
    if retention_of not in ("discharge", "charge"):
        raise ParseError(f"retention_of must be 'discharge' or 'charge', got {retention_of!r}")

    ce_raw = str(raw.get("coulombic_efficiency", "discharge/charge")).strip().lower()
    ce_norm = re.sub(r"\s+", "", ce_raw)
    if ce_norm not in ("discharge/charge", "charge/discharge"):
        raise ParseError(
            f"coulombic_efficiency must be 'discharge/charge' or 'charge/discharge', got {ce_raw!r}"
        )

    width_cm = float(raw.get("width_cm", 8.3))
    if not math.isfinite(width_cm) or width_cm <= 0:
        raise ParseError(f"width_cm must be positive, got {width_cm}")

    return RequestSpec(
        active_mass=active_mass,
        active_mass_unit=unit_raw,
        mass_g=mass_g,
        cycles=cycles,
        retention_base_cycle=retention_base_cycle,
        retention_of=retention_of,
        coulombic_efficiency=ce_norm,
        width_cm=width_cm,
    )


# ---------------------------------------------------------------------------
# Header & unit parsing helpers
# ---------------------------------------------------------------------------

_UNIT_BRACKET_RE = re.compile(r"[\(\[（【]\s*([^\)\]）】]+?)\s*[\)\]）】]")


def _extract_unit_candidates(header: str, *, allow_suffix_token: bool = True) -> list[str]:
    """Return candidate unit strings from (...), [...], trailing '/unit', or suffix token."""
    cands: list[str] = []
    for m in _UNIT_BRACKET_RE.finditer(header):
        cands.append(m.group(1).strip())
    # Also inspect trailing '/...' (Biologic / Land style: Voltage/mV, Q charge/mA.h, 容量/mAh, Capacity/mAh/g)
    if "/" in header:
        stripped = _UNIT_BRACKET_RE.sub("", header).strip()
        if "/" in stripped:
            parts = [p.strip() for p in stripped.split("/") if p.strip()]
            if len(parts) >= 2:
                if len(parts) >= 3:
                    cands.append(parts[-2] + "/" + parts[-1])
                cands.append(parts[-1])
    if allow_suffix_token and not cands:
        # Handle underscore/space separated trailing unit like Voltage_mV, Capacity_Ah, Current mA
        tokens = [t for t in re.split(r"[\s_]+", header.strip()) if t]
        if len(tokens) >= 2:
            cands.append(tokens[-1])
    return cands


def _strip_header_unit(header: str) -> str:
    """Strip embedded units and normalize column name for semantic matching."""
    s = header.strip()
    s = _UNIT_BRACKET_RE.sub(" ", s)
    # Remove trailing '/unit' if the last segment looks like an electrochemistry unit
    if "/" in s:
        head, tail = s.rsplit("/", 1)
        tail_norm = _compact_unit(tail)
        if tail_norm in {
            "v", "mv", "uv", "a", "ma", "ua", "mah", "ah", "uah", "c",
            "mah/g", "ah/kg", "ah/g", "mah/mg", "s", "min", "h", "wh", "mwh", "w", "mw",
            "c", "°c", "k", "g", "mg",
        } or re.fullmatch(r"(m|u|µ)?a\.?h(/k?g)?", tail_norm):
            s = head
            # Handle double slash like Capacity/mAh/g
            if "/" in s and _compact_unit(s.rsplit("/", 1)[1]) in {"mah", "ah", "uah"}:
                s = s.rsplit("/", 1)[0]
    s = s.replace("<", " ").replace(">", " ")
    s = re.sub(r"[_\-\.\s]+", " ", s).strip().lower()
    parts = s.split()
    if len(parts) >= 2 and parts[-1] in {"mv", "uv", "ma", "ua", "mah", "ah", "uah"}:
        s = " ".join(parts[:-1])
    return s


def _compact_unit(raw_unit: str) -> str:
    u = raw_unit.strip().replace("μ", "µ").replace("·", "").replace("•", "").replace("*", "")
    u = u.replace("⁻¹", "-1").replace("−1", "-1")
    u = re.sub(r"\s+", "", u).lower()
    # Normalize mA.h -> mah, A.h -> ah, uA.h -> uah
    u = re.sub(r"(^|[^a-z])([muµ]?)a\.h", r"\1\2ah", u)
    return u


def _parse_voltage_unit(header: str) -> float | None:
    """Return multiplicative scale to Volts, or None if not explicitly specified."""
    for raw_u in _extract_unit_candidates(header):
        u = _compact_unit(raw_u)
        if u == "mv":
            return 1e-3
        if u in ("uv", "µv"):
            return 1e-6
        if u == "v":
            return 1.0
    return None


def _parse_current_unit(header: str) -> float | None:
    """Return multiplicative scale to Amps, or None if not explicitly specified."""
    for raw_u in _extract_unit_candidates(header):
        u = _compact_unit(raw_u)
        if u == "ma":
            return 1e-3
        if u in ("ua", "µa"):
            return 1e-6
        if u == "a":
            return 1.0
    return None


def _parse_capacity_unit(header: str, *, allow_coulomb: bool = False) -> tuple[str, float] | None:
    """Return (kind, factor) where kind is 'abs' (to mAh) or 'spec' (to mAh/g)."""
    for raw_u in _extract_unit_candidates(header):
        u = _compact_unit(raw_u)
        # Check specific capacity units FIRST (before absolute!)
        if u in ("mah/g", "mahg-1", "ah/kg", "ahkg-1", "uah/mg", "µah/mg"):
            return ("spec", 1.0)
        if u in ("ah/g", "ahg-1", "mah/mg", "mahmg-1"):
            return ("spec", 1000.0)
        if u in ("uah/g", "µah/g", "uahg-1", "µahg-1"):
            return ("spec", 1e-3)
        # Check absolute capacity units (mAh / uAh BEFORE Ah!)
        if u == "mah":
            return ("abs", 1.0)
        if u in ("uah", "µah"):
            return ("abs", 1e-3)
        if u == "ah":
            return ("abs", 1000.0)
        if allow_coulomb and u == "c":
            return ("abs", 1.0 / 3.6)
    return None


def classify_step_token(val: Any) -> str | None:
    """Map a step-type string to 'charge', 'discharge', 'rest', or None."""
    if val is None or (isinstance(val, float) and math.isnan(val)):
        return "rest"
    s = str(val).strip().lower()
    if not s or s in ("nan", "none", "null", "-"):
        return "rest"

    # 1. Rest / OCV / Pause
    rest_keywords = (
        "rest", "ocv", "ocp", "pause", "idle", "wait", "standby", "open circuit",
        "open_circuit", "静置", "搁置", "开路", "暂停", "休眠", "等待",
    )
    for kw in rest_keywords:
        if kw in s:
            return "rest"

    # 2. Discharge MUST be checked BEFORE charge (since 'discharge' contains 'charge')
    if "放电" in s or ("放" in s and any(k in s for k in ("恒流", "恒压", "恒功率", "脉冲"))):
        return "discharge"
    if re.search(
        r"(discharge|dischg|disch|dchg|dsg|dis[\s_\-]*chg|"
        r"(?:cc|cv|cccv|cc[\s_\-]*cv|cp|cr)[\s_\-]*d(?=$|[\s_\-/0-9])|"
        r"\b(?:ccd|cvd|cccvd)\b)",
        s,
    ):
        return "discharge"

    # 3. Charge
    if "充电" in s or ("充" in s and any(k in s for k in ("恒流", "恒压", "恒功率", "脉冲"))):
        return "charge"
    if re.search(
        r"(charge|chg|"
        r"(?:cc|cv|cccv|cc[\s_\-]*cv|cp|cr)[\s_\-]*c(?=$|[\s_\-/0-9])|"
        r"\b(?:ccc|cvc|cccvc)\b)",
        s,
    ):
        return "charge"

    return None


# ---------------------------------------------------------------------------
# Column detection
# ---------------------------------------------------------------------------

def _is_numeric_series(s: pd.Series) -> bool:
    conv = pd.to_numeric(s, errors="coerce")
    return bool(conv.notna().mean() >= 0.8 and conv.notna().any())


def _detect_columns(df: pd.DataFrame) -> dict[str, Any]:
    cols = list(df.columns)
    bases = {c: _strip_header_unit(c) for c in cols}

    # 1. Cycle column
    cycle_col = None
    cycle_score = -1
    cycle_forbid = (
        "time", "energy", "power", "cap", "volt", "curr", "temp", "half",
        "eff", "ret", "时间", "容量", "电压", "电流", "温度", "能量", "半",
    )
    cycle_exact = {
        "cycle id": 100, "cycle index": 100, "cycle number": 100, "cycle no": 95,
        "cycle num": 95, "cycle": 90, "cyc": 80, "cyc id": 85, "cyc no": 85, "cyc#": 85,
        "循环号": 100, "圈号": 100, "循环圈数": 95, "循环序号": 95, "圈数": 90,
        "循环次数": 90, "循环": 85,
    }
    for c in cols:
        b = bases[c]
        if any(f in b for f in cycle_forbid):
            continue
        if not _is_numeric_series(df[c]):
            continue
        sc = cycle_exact.get(b, -1)
        if sc < 0 and ("cycle" in b or "循环" in b or "圈" in b):
            sc = 60
        if sc > cycle_score:
            cycle_score = sc
            cycle_col = c
    if cycle_col is None:
        raise ParseError(f"Could not detect cycle column in headers: {cols}")

    # 2. Voltage column
    volt_col = None
    volt_score = -1
    volt_forbid = (
        "dq", "dv", "diff", "step", "cycle", "time", "temp", "energy", "power",
        "cap", "curr", "charge", "discharge", "容量", "电流", "时间", "温度", "微分",
    )
    volt_exact = {
        "voltage": 100, "ecell": 95, "ewe": 95, "cell voltage": 95, "working voltage": 90,
        "potential": 90, "volt": 85, "v": 80, "e": 70,
        "电压": 100, "工作电压": 95, "电池电压": 95, "电位": 90,
    }
    for c in cols:
        if c == cycle_col:
            continue
        b = bases[c]
        low_raw = c.lower()
        if "dq/dv" in low_raw or "dv/dq" in low_raw or "dq" in b:
            continue
        if any(f in b for f in volt_forbid):
            continue
        if not _is_numeric_series(df[c]):
            continue
        sc = volt_exact.get(b, -1)
        if sc < 0 and ("volt" in b or "电压" in b or "potential" in b or "电位" in b):
            sc = 65
        if _parse_voltage_unit(c) is not None and sc > 0:
            sc += 10
        if sc > volt_score:
            volt_score = sc
            volt_col = c
    if volt_col is None:
        raise ParseError(f"Could not detect voltage column in headers: {cols}")
    volt_scale = _parse_voltage_unit(volt_col)

    # 3. Current column (optional if Step Type exists)
    curr_col = None
    curr_score = -1
    curr_forbid = (
        "density", "specific", "cap", "volt", "time", "temp", "energy", "power",
        "cycle", "step", "密度", "容量", "电压", "时间", "温度",
    )
    curr_exact = {
        "current": 100, "cell current": 95, "curr": 90, "i": 85,
        "电流": 100, "工作电流": 95,
    }
    for c in cols:
        if c in (cycle_col, volt_col):
            continue
        b = bases[c]
        if any(f in b for f in curr_forbid):
            continue
        if not _is_numeric_series(df[c]):
            continue
        sc = curr_exact.get(b, -1)
        if sc < 0 and ("current" in b or "电流" in b):
            sc = 65
        if _parse_current_unit(c) is not None and sc > 0:
            sc += 10
        if sc > curr_score:
            curr_score = sc
            curr_col = c
    curr_scale = _parse_current_unit(curr_col) if curr_col is not None else None

    # 4. Step Type column (optional — validate actual string tokens!)
    step_type_col = None
    step_type_score = -1
    step_type_forbid = (
        "step id", "step index", "step no", "step num", "step number", "step time",
        "工步号", "工步序号", "工步时间", "record", "cycle", "time", "volt", "curr", "cap",
    )
    step_type_exact = {
        "step type": 100, "steptype": 100, "工步状态": 100, "工步类型": 100,
        "step name": 95, "step state": 95, "工步名称": 95, "step status": 90,
        "step mode": 90, "state": 85, "status": 80, "工步": 80, "状态": 80,
        "step": 75, "mode": 70, "模式": 70,
    }
    for c in cols:
        if c in (cycle_col, volt_col, curr_col):
            continue
        b = bases[c]
        if any(f in b for f in step_type_forbid):
            continue
        sc = step_type_exact.get(b, -1)
        if sc < 0 and any(k in b for k in ("step", "state", "status", "工步", "状态")):
            sc = 55
        if sc < 0:
            continue
        # Validate values actually represent charge/discharge/rest tokens (not pure numbers!)
        sample_vals = df[c].dropna()
        if sample_vals.empty:
            continue
        uniq = sample_vals.astype(str).unique()
        mapped = {u: classify_step_token(u) for u in uniq}
        has_active = any(v in ("charge", "discharge") for v in mapped.values())
        if not has_active:
            continue
        # Check coverage across rows
        known_mask = sample_vals.astype(str).map(mapped).notna()
        if known_mask.mean() < 0.5:
            continue
        if sc > step_type_score:
            step_type_score = sc
            step_type_col = c

    # 5. Step ID column (optional boundary helper)
    step_id_col = None
    step_id_exact = {
        "step id", "stepid", "step index", "step no", "step num", "step number",
        "ns", "工步号", "工步序号",
    }
    for c in cols:
        if c in (cycle_col, volt_col, curr_col, step_type_col):
            continue
        b = bases[c]
        if "time" in b or "时间" in b:
            continue
        if b in step_id_exact:
            step_id_col = c
            break

    # 6. Capacity column(s): single vs dual (charge + discharge)
    cap_forbid = (
        "energy", "wh", "mwh", "power", "watt", "volt", "curr", "time", "temp",
        "dq", "dv", "efficiency", "retention", "能量", "功率", "电压", "电流",
        "时间", "温度", "效率", "保持率",
    )
    single_cands: list[tuple[int, str, tuple[str, float]]] = []
    chg_cands: list[tuple[int, str, tuple[str, float]]] = []
    dchg_cands: list[tuple[int, str, tuple[str, float]]] = []

    for c in cols:
        if c in (cycle_col, volt_col, curr_col, step_type_col, step_id_col):
            continue
        b = bases[c]
        low_raw = c.lower()
        if "dq/dv" in low_raw or "dv/dq" in low_raw:
            continue
        if any(f in b for f in cap_forbid):
            continue
        if not _is_numeric_series(df[c]):
            continue

        is_cap_name = bool(
            any(k in b for k in ("capacity", "cap", "容量"))
            or re.search(r"(^|[\s_\-/])q($|[\s_\-/])", b)
            or b.startswith("q ")
            or "q-qo" in low_raw
        )
        unit_info = _parse_capacity_unit(c, allow_coulomb=is_cap_name)
        if not is_cap_name and unit_info is None:
            continue

        if unit_info is None:
            # Infer specific vs absolute from name
            if "specific" in b or "比容量" in b:
                unit_info = ("spec", 1.0)
            else:
                unit_info = ("abs", 1.0)

        # Prefer absolute capacity over specific capacity when active_mass is provided
        base_score = 100 if unit_info[0] == "abs" else 50
        if _parse_capacity_unit(c, allow_coulomb=is_cap_name) is not None:
            base_score += 20

        has_dchg = bool(
            "放电" in b
            or re.search(r"(discharge|dischg|disch|dchg|dsg)", b)
        )
        # Check charge excluding discharge tokens
        b_no_dchg = re.sub(r"(discharge|dischg|disch|dchg|dsg|放电)", " ", b)
        has_chg = bool(
            "充电" in b_no_dchg
            or re.search(r"(charge|chg)", b_no_dchg)
        )

        if has_chg and has_dchg:
            # e.g. Biologic "Q charge/discharge/mA.h" or "充放电容量(mAh)"
            single_cands.append((base_score + 5, c, unit_info))
        elif has_dchg:
            dchg_cands.append((base_score, c, unit_info))
        elif has_chg:
            chg_cands.append((base_score, c, unit_info))
        else:
            single_cands.append((base_score + 10, c, unit_info))

    cap_mode: str
    cap_info: dict[str, Any]
    if chg_cands and dchg_cands:
        chg_cands.sort(key=lambda x: x[0], reverse=True)
        dchg_cands.sort(key=lambda x: x[0], reverse=True)
        cap_mode = "dual"
        cap_info = {
            "charge_col": chg_cands[0][1],
            "charge_unit": chg_cands[0][2],
            "discharge_col": dchg_cands[0][1],
            "discharge_unit": dchg_cands[0][2],
        }
    elif single_cands:
        single_cands.sort(key=lambda x: x[0], reverse=True)
        cap_mode = "single"
        cap_info = {
            "cap_col": single_cands[0][1],
            "cap_unit": single_cands[0][2],
        }
    else:
        raise ParseError(f"Could not detect capacity column(s) in headers: {cols}")

    if step_type_col is None and curr_col is None:
        raise ParseError(
            "Neither Step Type column nor Current column could be detected; "
            "cannot separate charge/discharge/rest phases."
        )

    return {
        "cycle_col": cycle_col,
        "volt_col": volt_col,
        "volt_scale": volt_scale,
        "curr_col": curr_col,
        "curr_scale": curr_scale,
        "step_type_col": step_type_col,
        "step_id_col": step_id_col,
        "cap_mode": cap_mode,
        "cap_info": cap_info,
    }


# ---------------------------------------------------------------------------
# Phase classification & capacity stitching
# ---------------------------------------------------------------------------

def _to_specific_capacity(raw: np.ndarray, unit_info: tuple[str, float], mass_g: float) -> np.ndarray:
    kind, factor = unit_info
    if kind == "spec":
        return raw * factor
    # kind == "abs": factor converts raw -> mAh; divide by mass_g -> mAh g^-1
    return (raw * factor) / mass_g


def _normalize_segment_capacity(seg_q: np.ndarray) -> np.ndarray:
    """Ensure a single contiguous sub-step capacity runs non-negatively from ~0 upward."""
    if len(seg_q) == 0:
        return seg_q
    q_min = float(np.nanmin(seg_q))
    q_max = float(np.nanmax(seg_q))
    if q_min < -1e-9 and q_max <= 1e-9:
        # Purely negative (e.g. negative discharge capacity)
        return -seg_q
    if len(seg_q) >= 2 and seg_q[-1] < seg_q[0] - 1e-6:
        diffs = np.diff(seg_q)
        if np.mean(diffs <= 1e-9) >= 0.9:
            # Monotonically decreasing cumulative counter (e.g. Biologic Q-Qo during discharge)
            return seg_q[0] - seg_q
    return seg_q.copy()


def _detect_cross_phase_cumulative(
    cycles: np.ndarray,
    phases: np.ndarray,
    q_spec: np.ndarray,
) -> bool:
    """Detect if a single capacity column accumulates across opposite phases without resetting."""
    # Find contiguous runs of non-rest phase
    valid = (phases == 1) | (phases == -1)
    idx = np.flatnonzero(valid)
    if len(idx) < 4:
        return False
    # Identify phase transitions
    p_valid = phases[idx]
    q_valid = q_spec[idx]
    c_valid = cycles[idx]
    transitions = 0
    cumulative_hits = 0
    for i in range(1, len(idx)):
        if p_valid[i] != p_valid[i - 1] and c_valid[i] == c_valid[i - 1]:
            prev_end = float(q_valid[i - 1])
            curr_start = float(q_valid[i])
            if prev_end > 1e-3:
                transitions += 1
                if curr_start >= 0.85 * prev_end and curr_start <= 1.15 * prev_end:
                    cumulative_hits += 1
    return transitions >= 2 and (cumulative_hits / transitions) >= 0.8


def _detect_cross_cycle_cumulative(
    cycles: np.ndarray,
    phases: np.ndarray,
    q_spec: np.ndarray,
    target_phase: int,
) -> bool:
    """Detect if a dual capacity column accumulates across cycles without per-cycle reset."""
    mask = phases == target_phase
    if not np.any(mask):
        return False
    c_sub = cycles[mask]
    q_sub = q_spec[mask]
    # Group by cycle in order of appearance
    uniq_c = []
    firsts = []
    lasts = []
    change = np.concatenate(([0], np.flatnonzero(c_sub[1:] != c_sub[:-1]) + 1, [len(c_sub)]))
    seen: set[int] = set()
    for a, b in zip(change[:-1], change[1:]):
        cyc = int(c_sub[a])
        if cyc in seen:
            continue
        seen.add(cyc)
        uniq_c.append(cyc)
        firsts.append(float(q_sub[a]))
        lasts.append(float(q_sub[b - 1]))
    if len(uniq_c) < 3:
        return False
    transitions = 0
    cumulative_hits = 0
    for i in range(1, len(uniq_c)):
        prev_end = lasts[i - 1]
        curr_start = firsts[i]
        if prev_end > 1e-3:
            transitions += 1
            if curr_start >= 0.85 * prev_end:
                cumulative_hits += 1
    return transitions >= 2 and (cumulative_hits / transitions) >= 0.8


def _extract_half_cycle_curve(
    cycle: int,
    phase_name: str,
    orig_idx: np.ndarray,
    q_raw: np.ndarray,
    v_raw: np.ndarray,
    step_ids: np.ndarray | None,
    step_types: np.ndarray | None,
    subtract_initial: bool = False,
) -> HalfCycleCurve | None:
    """Extract and CC+CV stitch one half-cycle curve starting from ~0 specific capacity."""
    finite = np.isfinite(q_raw) & np.isfinite(v_raw)
    if not np.any(finite):
        return None
    idx = orig_idx[finite]
    q = q_raw[finite]
    v = v_raw[finite]
    s_id = step_ids[finite] if step_ids is not None else None
    s_ty = step_types[finite] if step_types is not None else None

    n = len(q)
    if n == 0:
        return None

    max_abs_q = float(np.nanmax(np.abs(q))) if n > 0 else 0.0

    # Identify sub-step boundaries (CC -> CV, step ID change, non-contiguous gap, or sharp reset)
    splits = [0]
    for i in range(1, n):
        is_split = False
        if idx[i] != idx[i - 1] + 1:
            is_split = True
        elif s_id is not None and s_id[i] != s_id[i - 1]:
            is_split = True
        elif s_ty is not None and s_ty[i] != s_ty[i - 1]:
            is_split = True
        elif q[i - 1] > 1e-4 * max_abs_q and q[i] >= 0 and q[i] < q[i - 1] * 0.5:
            is_split = True
        if is_split:
            splits.append(i)
    splits.append(n)

    stitched_q_parts: list[np.ndarray] = []
    stitched_v_parts: list[np.ndarray] = []
    cum_q = 0.0

    for seg_i, (a, b) in enumerate(zip(splits[:-1], splits[1:])):
        seg_q = _normalize_segment_capacity(q[a:b])
        seg_v = v[a:b]
        if seg_i == 0:
            if subtract_initial and len(seg_q) > 0:
                seg_q = np.maximum(0.0, seg_q - seg_q[0])
            cur_q = seg_q
        else:
            # Auto-detect whether this sub-step reset to 0 (single-column CC+CV)
            # or continued cumulatively from cum_q (dual-column CC+CV).
            if cum_q > 0.0 and seg_q[0] < cum_q * 0.5:
                cur_q = seg_q + cum_q
            else:
                if subtract_initial and len(stitched_q_parts) > 0:
                    # Maintain consistent baseline shift
                    cur_q = np.maximum(cum_q, seg_q - q[splits[0]])
                else:
                    cur_q = seg_q
        seg_max = float(np.nanmax(cur_q))
        if seg_max > cum_q:
            cum_q = seg_max
        stitched_q_parts.append(cur_q)
        stitched_v_parts.append(seg_v)

    full_q = np.concatenate(stitched_q_parts)
    full_v = np.concatenate(stitched_v_parts)
    max_q = float(np.nanmax(full_q))
    if not math.isfinite(max_q) or max_q <= 0.0:
        return None

    return HalfCycleCurve(
        cycle=cycle,
        phase=phase_name,
        capacity=full_q,
        voltage=full_v,
        max_capacity=max_q,
    )


def parse_battery_csv(csv_path: Path, req: RequestSpec) -> ParsedBatteryData:
    """Parse raw cycler CSV and compute curves, retention, and Coulombic efficiency."""
    if not csv_path.is_file():
        raise ParseError(f"CSV file does not exist: {csv_path}")

    df = pd.read_csv(csv_path, encoding="utf-8-sig", low_memory=False)
    df.columns = [str(c).strip() for c in df.columns]
    if df.empty:
        raise ParseError("CSV file has no data rows")

    det = _detect_columns(df)

    # Extract numeric arrays fast via pandas/numpy
    cyc_num = pd.to_numeric(df[det["cycle_col"]], errors="coerce")
    volt_raw = pd.to_numeric(df[det["volt_col"]], errors="coerce").to_numpy(dtype=np.float64)
    volt_scale = det["volt_scale"]
    if volt_scale is None:
        finite_v = volt_raw[np.isfinite(volt_raw)]
        volt_scale = 1e-3 if (len(finite_v) > 0 and float(np.nanmax(np.abs(finite_v))) > 50.0) else 1.0
    voltage_v = volt_raw * volt_scale

    # Classify every row: +1 charge, -1 discharge, 0 rest
    n_rows = len(df)
    phases = np.zeros(n_rows, dtype=np.int8)
    raw_step_types: np.ndarray | None = None

    if det["step_type_col"] is not None:
        st_series = df[det["step_type_col"]].fillna("").astype(str).str.strip()
        raw_step_types = st_series.to_numpy(dtype=object)
        uniq_tokens = st_series.unique()
        tok_map: dict[str, int] = {}
        for tok in uniq_tokens:
            cls = classify_step_token(tok)
            if cls == "charge":
                tok_map[tok] = 1
            elif cls == "discharge":
                tok_map[tok] = -1
            else:
                tok_map[tok] = 0
        phases = st_series.map(tok_map).fillna(0).to_numpy(dtype=np.int8)
    else:
        curr_raw = pd.to_numeric(df[det["curr_col"]], errors="coerce").to_numpy(dtype=np.float64)
        curr_scale = det["curr_scale"] if det["curr_scale"] is not None else 1.0
        curr_a = curr_raw * curr_scale
        finite_i = curr_a[np.isfinite(curr_a)]
        if len(finite_i) == 0:
            raise ParseError("Current column contains no finite numeric values")
        max_abs_i = float(np.max(np.abs(finite_i)))
        eps = max(1e-12, 1e-5 * max_abs_i)
        phases[curr_a > eps] = 1
        phases[curr_a < -eps] = -1

    step_ids = (
        df[det["step_id_col"]].fillna("").astype(str).to_numpy(dtype=object)
        if det["step_id_col"] is not None
        else None
    )

    # Drop rows with missing cycle ID
    valid_cyc_mask = cyc_num.notna().to_numpy()
    if not np.any(valid_cyc_mask):
        raise ParseError("Cycle column contains no valid cycle numbers")
    cycles_int = np.rint(cyc_num.fillna(-1).to_numpy(dtype=np.float64)).astype(np.int64)
    orig_indices = np.arange(n_rows, dtype=np.int64)

    # Convert capacity column(s) to specific capacity (mAh g^-1)
    cap_info = det["cap_info"]
    if det["cap_mode"] == "single":
        raw_cap = pd.to_numeric(df[cap_info["cap_col"]], errors="coerce").to_numpy(dtype=np.float64)
        q_spec_chg = _to_specific_capacity(raw_cap, cap_info["cap_unit"], req.mass_g)
        q_spec_dchg = q_spec_chg
        cross_phase_cum = _detect_cross_phase_cumulative(cycles_int, phases, q_spec_chg)
        sub_init_chg = cross_phase_cum
        sub_init_dchg = cross_phase_cum
    else:
        raw_chg = pd.to_numeric(df[cap_info["charge_col"]], errors="coerce").to_numpy(dtype=np.float64)
        raw_dchg = pd.to_numeric(df[cap_info["discharge_col"]], errors="coerce").to_numpy(dtype=np.float64)
        q_spec_chg = _to_specific_capacity(raw_chg, cap_info["charge_unit"], req.mass_g)
        q_spec_dchg = _to_specific_capacity(raw_dchg, cap_info["discharge_unit"], req.mass_g)
        sub_init_chg = _detect_cross_cycle_cumulative(cycles_int, phases, q_spec_chg, 1)
        sub_init_dchg = _detect_cross_cycle_cumulative(cycles_int, phases, q_spec_dchg, -1)

    # Group active rows by cycle (O(N) via numpy grouping — fast even for 100k rows!)
    active_mask = valid_cyc_mask & (cycles_int >= 1) & ((phases == 1) | (phases == -1))
    active_pos = np.flatnonzero(active_mask)
    if len(active_pos) == 0:
        raise ParseError("No valid charge or discharge rows found in CSV")

    # Bucket positions per cycle while preserving exact original row order
    by_cycle: dict[int, list[int]] = {}
    cyc_active = cycles_int[active_pos]
    # Fast run-length grouping to avoid Python loop over every single row
    run_starts = np.concatenate(([0], np.flatnonzero(cyc_active[1:] != cyc_active[:-1]) + 1, [len(cyc_active)]))
    cycle_slices: dict[int, list[np.ndarray]] = {}
    for a, b in zip(run_starts[:-1], run_starts[1:]):
        c = int(cyc_active[a])
        cycle_slices.setdefault(c, []).append(active_pos[a:b])

    charge_curves: dict[int, HalfCycleCurve] = {}
    discharge_curves: dict[int, HalfCycleCurve] = {}
    charge_caps: dict[int, float] = {}
    discharge_caps: dict[int, float] = {}

    for cyc in sorted(cycle_slices.keys()):
        pos = np.concatenate(cycle_slices[cyc]) if len(cycle_slices[cyc]) > 1 else cycle_slices[cyc][0]
        p_cyc = phases[pos]

        # Charge half-cycle
        chg_sel = pos[p_cyc == 1]
        if len(chg_sel) > 0:
            curve = _extract_half_cycle_curve(
                cycle=cyc,
                phase_name="charge",
                orig_idx=orig_indices[chg_sel],
                q_raw=q_spec_chg[chg_sel],
                v_raw=voltage_v[chg_sel],
                step_ids=step_ids[chg_sel] if step_ids is not None else None,
                step_types=raw_step_types[chg_sel] if raw_step_types is not None else None,
                subtract_initial=sub_init_chg,
            )
            if curve is not None:
                charge_curves[cyc] = curve
                charge_caps[cyc] = curve.max_capacity

        # Discharge half-cycle
        dchg_sel = pos[p_cyc == -1]
        if len(dchg_sel) > 0:
            curve = _extract_half_cycle_curve(
                cycle=cyc,
                phase_name="discharge",
                orig_idx=orig_indices[dchg_sel],
                q_raw=q_spec_dchg[dchg_sel],
                v_raw=voltage_v[dchg_sel],
                step_ids=step_ids[dchg_sel] if step_ids is not None else None,
                step_types=raw_step_types[dchg_sel] if raw_step_types is not None else None,
                subtract_initial=sub_init_dchg,
            )
            if curve is not None:
                discharge_curves[cyc] = curve
                discharge_caps[cyc] = curve.max_capacity

    cycles_present = sorted(set(charge_caps.keys()) | set(discharge_caps.keys()))
    if not cycles_present:
        raise ParseError("No valid cycles with positive charge or discharge capacity found")

    # Retention (%)
    ret_source = discharge_caps if req.retention_of == "discharge" else charge_caps
    if req.retention_base_cycle not in ret_source or ret_source[req.retention_base_cycle] <= 0:
        raise ParseError(
            f"Retention baseline cycle {req.retention_base_cycle} lacks valid "
            f"{req.retention_of} capacity"
        )
    base_cap = ret_source[req.retention_base_cycle]
    retention_cycles: list[int] = []
    retention_values: list[float] = []
    for cyc in cycles_present:
        q_val = ret_source.get(cyc)
        if q_val is not None and q_val > 0:
            retention_cycles.append(cyc)
            retention_values.append(100.0 * q_val / base_cap)

    # Coulombic efficiency (%) — ONLY for cycles having BOTH valid charge AND discharge!
    ce_cycles: list[int] = []
    ce_values: list[float] = []
    for cyc in cycles_present:
        qc = charge_caps.get(cyc)
        qd = discharge_caps.get(cyc)
        if qc is not None and qd is not None and qc > 0 and qd > 0:
            if req.coulombic_efficiency == "discharge/charge":
                ce_val = 100.0 * qd / qc
            else:
                ce_val = 100.0 * qc / qd
            ce_cycles.append(cyc)
            ce_values.append(ce_val)

    # Selected cycles that actually exist in the data (preserve request order)
    present_set = set(cycles_present)
    selected_present = [c for c in req.cycles if c in present_set]

    return ParsedBatteryData(
        cycles_present=cycles_present,
        charge_curves=charge_curves,
        discharge_curves=discharge_curves,
        charge_capacities=charge_caps,
        discharge_capacities=discharge_caps,
        retention_cycles=retention_cycles,
        retention_values=retention_values,
        ce_cycles=ce_cycles,
        ce_values=ce_values,
        selected_cycles_present=selected_present,
        detected_columns=det,
    )
