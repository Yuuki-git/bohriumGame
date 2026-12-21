"""Flexible requirements.json and battery cycler CSV auto-normalizer for S02.

Accepts real organizer requirements.json formats (with flexible field aliases
and arbitrary extra metadata keys recorded in ignored_keys) and Chinese/English
battery cycler CSV headers with embedded units, producing a canonical
battery-cycles/1 config for the deterministic Decimal engine in _battery.py.
"""
from __future__ import annotations

import csv
from decimal import Decimal, InvalidOperation
from pathlib import Path
import re
import sys

sys.dont_write_bytecode = True

from _battery import ABS, MASS, SPEC, VOLT, number
from _contract import Blocked, need, read_json


def is_structured_config(cfg) -> bool:
    return isinstance(cfg, dict) and cfg.get("schema_version") == "battery-cycles/1"


def _flatten_search(req: dict):
    """Yield (key_path, key_name, value) for top-level and known sub-containers."""
    containers = ("plot", "figure", "metrics", "battery", "cell", "config", "parameters", "settings", "style", "options")
    out = []
    for k, v in req.items():
        out.append((k, k, v))
        if isinstance(v, dict) and k.lower() in containers:
            for sk, sv in v.items():
                out.append((f"{k}.{sk}", sk, sv))
    return out


def _pick_alias(req: dict, aliases: tuple[str, ...], consumed: set[str]):
    """Find first matching key in top-level (priority) then known sub-containers."""
    lower_aliases = [a.lower() for a in aliases]
    # Top-level pass
    top_low = {str(k).lower(): k for k in req}
    for alias in lower_aliases:
        if alias in top_low:
            orig = top_low[alias]
            if req[orig] is not None:
                consumed.add(orig)
                return orig, req[orig]
    # Sub-container pass
    for full_path, key_name, val in _flatten_search(req):
        if "." not in full_path or val is None:
            continue
        if key_name.lower() in lower_aliases:
            consumed.add(full_path)
            consumed.add(full_path.split(".", 1)[0])
            return full_path, val
    return None, None


def _parse_value_and_unit(raw, default_unit=None):
    if isinstance(raw, dict):
        v = raw.get("value", raw.get("val", raw.get("amount")))
        u = raw.get("unit", raw.get("units", default_unit))
        if v is not None:
            return number(v, "configured value"), (str(u).strip() if u is not None else default_unit)
    if isinstance(raw, str):
        m = re.match(r"^\s*([-+]?(?:\d+\.?\d*|\.\d+))\s*([A-Za-zµμ/°^0-9·\-\s]*)$", raw.strip())
        if m:
            val = number(m.group(1), "configured value")
            u = m.group(2).strip() or default_unit
            return val, u
    return number(raw, "configured value"), default_unit


def _norm_mass_unit(unit: str | None) -> str:
    if not unit:
        return "mg"
    u = unit.strip().replace("μ", "µ").lower()
    if u in ("mg", "milligram", "milligrams"):
        return "mg"
    if u in ("g", "gram", "grams"):
        return "g"
    if u in ("ug", "µg", "microgram", "micrograms"):
        return "ug"
    raise Blocked(f"Unsupported active mass unit: {unit}")


def _resolve_mass(req: dict, consumed: set[str]) -> dict:
    # Explicit unit-suffixed keys first
    for key_aliases, unit in (
        (("active_mass_mg", "mass_mg", "active_material_mass_mg"), "mg"),
        (("active_mass_g", "mass_g", "active_material_mass_g"), "g"),
        (("active_mass_ug", "mass_ug", "active_material_mass_ug"), "ug"),
    ):
        k, val = _pick_alias(req, key_aliases, consumed)
        if k is not None:
            v, u = _parse_value_and_unit(val, unit)
            return {"value": v, "unit": _norm_mass_unit(u)}

    uk, uval = _pick_alias(req, ("mass_unit", "active_mass_unit", "active_material_mass_unit", "active_mass_units"), consumed)
    explicit_unit = str(uval).strip() if isinstance(uval, str) and uval.strip() else None

    k, val = _pick_alias(req, ("active_mass", "active_material_mass", "mass", "electrode_active_mass", "loading_mass"), consumed)
    if k is not None:
        v, u = _parse_value_and_unit(val, explicit_unit)
        return {"value": v, "unit": _norm_mass_unit(u or "mg")}
    return {"value": Decimal("1"), "unit": "g", "_inferred_default": True}


def _resolve_width_mm(req: dict, consumed: set[str]) -> Decimal:
    for key_aliases, factor in (
        (("figure_width_mm", "width_mm", "fig_width_mm"), Decimal("1")),
        (("figure_width_cm", "width_cm", "fig_width_cm"), Decimal("10")),
        (("figure_width_in", "width_in", "width_inch", "fig_width_in", "figure_width_inch"), Decimal("25.4")),
    ):
        k, val = _pick_alias(req, key_aliases, consumed)
        if k is not None:
            v, u = _parse_value_and_unit(val, None)
            if u:
                ul = u.lower()
                if ul == "cm":
                    return v * Decimal("10")
                if ul in ("in", "inch", "inches"):
                    return v * Decimal("25.4")
                if ul == "mm":
                    return v
            return v * factor

    uk, uval = _pick_alias(req, ("width_unit", "figure_width_unit", "fig_width_unit"), consumed)
    w_unit = str(uval).strip().lower() if isinstance(uval, str) and uval.strip() else None

    k, val = _pick_alias(req, ("fig_width", "figure_width", "width", "target_width"), consumed)
    if k is not None:
        v, u = _parse_value_and_unit(val, w_unit)
        ul = (u or "").lower()
        if ul == "mm":
            return v
        if ul == "cm":
            return v * Decimal("10")
        if ul in ("in", "inch", "inches"):
            return v * Decimal("25.4")
        if ul == "pt":
            return v / Decimal("72") * Decimal("25.4")
        if v >= Decimal("40"):
            return v
        if v >= Decimal("8"):
            return v * Decimal("10")
        return v * Decimal("25.4")
    return Decimal("160")


def _resolve_capacity_type(req: dict, consumed: set[str]) -> tuple[str, list[str], str]:
    """Return (retention_phase, capacity_phases, output_capacity_unit)."""
    k, val = _pick_alias(
        req,
        ("capacity_type", "retention_capacity_type", "metric_capacity_type", "capacity_phase", "capacity_mode"),
        consumed,
    )
    uk, uval = _pick_alias(req, ("capacity_unit", "output_capacity_unit", "y_unit"), consumed)
    explicit_unit = str(uval).strip() if isinstance(uval, str) and uval.strip() else None
    out_unit = explicit_unit if explicit_unit in (set(ABS) | set(SPEC)) else "mAh/g"

    if val is None:
        return "discharge", ["charge", "discharge"], out_unit
    s = str(val).strip().lower().replace("-", "_").replace(" ", "_")
    if "absolute" in s or s in ("mah", "ah"):
        if explicit_unit is None:
            out_unit = "mAh"
    if "both" in s or "all" in s or ("charge" in s and "discharge" in s):
        return "discharge", ["charge", "discharge"], out_unit
    if "discharge" in s or "dchg" in s or "放电" in s:
        return "discharge", ["discharge"], out_unit
    if "charge" in s or "chg" in s or "充电" in s:
        return "charge", ["charge"], out_unit
    return "discharge", ["charge", "discharge"], out_unit


def _resolve_ce_definition(req: dict, consumed: set[str]) -> dict:
    k, val = _pick_alias(
        req,
        ("ce_definition", "coulombic_efficiency_definition", "ce_formula", "efficiency_definition",
         "ce_type", "ce_mode", "coulombic_efficiency", "efficiency"),
        consumed,
    )
    uk, uval = _pick_alias(req, ("ce_unit", "efficiency_unit"), consumed)
    unit_hint = str(uval).strip().lower() if isinstance(uval, str) else ""

    if isinstance(val, dict):
        num = str(val.get("numerator", "discharge")).strip().lower()
        den = str(val.get("denominator", "charge")).strip().lower()
        u = str(val.get("unit", "%")).strip()
        fac = number(val.get("factor", 100 if u == "%" else 1))
        if u not in ("%", "fraction"):
            u = "%" if fac == 100 else "fraction"
        return {
            "numerator": "discharge" if "dis" in num or "放" in num else "charge",
            "denominator": "discharge" if "dis" in den or "放" in den else "charge",
            "factor": int(fac) if fac == fac.to_integral_value() else fac,
            "unit": u,
        }

    num, den = "discharge", "charge"
    unit, factor = "%", 100
    if isinstance(val, str) and val.strip():
        s = val.strip().lower()
        if ("fraction" in s or "ratio" in s or "decimal" in s) and "%" not in s and "100" not in s:
            unit, factor = "fraction", 1
        # Check slash formula order carefully
        if "/" in s:
            left, right = s.split("/", 1)
            if ("charge" in left or "chg" in left or "qc" in left or "充电" in left) and "dis" not in left and "放" not in left:
                if "dis" in right or "qd" in right or "放" in right:
                    num, den = "charge", "discharge"
            elif ("dis" in left or "qd" in left or "放" in left) and ("charge" in right or "chg" in right or "qc" in right or "充" in right):
                num, den = "discharge", "charge"
        elif any(tok in s for tok in ("charge_over_discharge", "charge_to_discharge", "c_over_d", "chg_dchg")):
            num, den = "charge", "discharge"
        elif any(tok in s for tok in ("discharge_over_charge", "discharge_to_charge", "d_over_c", "dchg_chg")):
            num, den = "discharge", "charge"

    if unit_hint in ("fraction", "ratio", "1"):
        unit, factor = "fraction", 1
    elif unit_hint in ("%", "percent", "pct", "100"):
        unit, factor = "%", 100
    return {"numerator": num, "denominator": den, "factor": factor, "unit": unit}


# ---------------------------------------------------------------------------
# CSV header unit parsing & column alias resolution
# ---------------------------------------------------------------------------

def _extract_header_unit(header: str) -> tuple[str, str | None]:
    """Return (clean_base_name, normalized_unit_or_None)."""
    h = header.strip()
    unit_raw = None
    # Match trailing (...) or [...] or Chinese （...）
    m = re.search(r"[\(\[（]([^()\[\]（）]+)[\)\]）]\s*$", h)
    if m:
        unit_raw = m.group(1).strip()
        base = h[:m.start()].strip()
    else:
        # Match trailing /unit (e.g. Voltage/V, Capacity/mAh, Specific_Cap/mAh/g)
        m2 = re.search(r"/\s*(mAh\s*/\s*g|mAh\s*g\^?-?1|mAh[·.\s]*g⁻¹|Ah\s*/\s*kg|Ah\s*/\s*g|mAh\s*/\s*mg|C\s*/\s*g|mAh|uAh|µAh|μAh|Ah|mV|V|mA|uA|A|s|min|h)\s*$", h, re.I)
        if m2:
            unit_raw = m2.group(1).strip()
            base = h[:m2.start()].strip()
        else:
            base = h
    if unit_raw is None:
        return base, None
    u = unit_raw.replace("μ", "µ").replace("·", " ").replace("⁻¹", "-1").strip()
    u_compact = re.sub(r"\s+", "", u).lower()
    UNIT_MAP = {
        "mah/g": "mAh/g", "mahg-1": "mAh/g", "mahg^-1": "mAh/g", "mah·g-1": "mAh/g",
        "ah/kg": "Ah/kg", "ahkg-1": "Ah/kg",
        "ah/g": "Ah/g", "ahg-1": "Ah/g",
        "mah/mg": "mAh/mg", "mahmg-1": "mAh/mg",
        "c/g": "C/g", "cg-1": "C/g",
        "mah": "mAh", "ah": "Ah", "uah": "uAh", "µah": "uAh", "c": "C",
        "v": "V", "volt": "V", "volts": "V", "mv": "mV",
        "ma": "mA", "a": "A", "ua": "uA", "µa": "uA",
    }
    return base, UNIT_MAP.get(u_compact)


def _norm_col_name(base: str) -> str:
    return re.sub(r"[\s_\-\./:]+", "", base.strip().lower())


_COL_ALIASES = {
    "cycle": ("cycle", "cycleindex", "cycleid", "cycleno", "cyclenumber", "cyc", "cycno",
              "循环", "循环号", "循环次数", "循环编号", "圈数", "圈号", "周期"),
    "step": ("step", "steptype", "stepname", "state", "mode", "status", "phase", "stepmode", "recordtype",
             "工步", "工步类型", "工步名称", "状态", "充放电状态", "模式"),
    "voltage": ("voltage", "volt", "v", "potential", "ecell", "cellvoltage", "u", "ewe",
                "电压", "电池电压", "电位", "电势"),
    "current": ("current", "curr", "i", "icell", "电流", "充放电电流"),
    "charge_capacity": ("chargecapacity", "chgcapacity", "chargecap", "chgcap", "qcharge", "qchg",
                        "specificchargecapacity", "chargespecificcapacity", "chgspcap",
                        "充电容量", "充电比容量"),
    "discharge_capacity": ("dischargecapacity", "dchgcapacity", "discapacity", "dischargecap", "dchgcap",
                           "qdischarge", "qdchg", "specificdischargecapacity", "dischargespecificcapacity", "dchgspcap",
                           "放电容量", "放电比容量"),
    "capacity": ("capacity", "cap", "q", "specificcapacity", "speccapacity", "speccap", "spcap",
                 "容量", "比容量", "电量", "充放电容量"),
    "series": ("series", "cell", "cellid", "sample", "sampleid", "channel", "device",
               "样品", "样品名", "电池", "电池编号", "通道"),
    "stage": ("stage", "protocol", "regime", "teststage", "测试阶段", "阶段类型"),
    "segment": ("segment", "stepid", "stepindex", "stepinstance", "工步号", "工步序号"),
    "complete": ("complete", "completed", "iscomplete", "valid", "完成", "是否完成"),
}

_MISSING_TOKENS = {"", "NA", "N/A", "na", "n/a", "null", "NULL", "None", "nan", "NaN", "-", "--"}


def _classify_step_token(tok: str) -> str:
    """Classify a CSV step token into 'discharge', 'charge', or 'ignore'."""
    s = tok.strip()
    if s in _MISSING_TOKENS:
        return "ignore"
    low = s.lower()
    # Check ignore/rest tokens first
    if re.search(r"\b(?:rest|ocv|idle|pause|wait|stand|shelve|open[\s_-]*circuit)\b|静置|搁置|开路|暂停|等待", low):
        return "ignore"
    # Check DISCHARGE before CHARGE (because 'discharge' contains 'charge')
    if re.search(r"dis[\s_-]*charg|dchg|dischg|\bdis\b|\bd_cc\b|\bcc_d\b|\bcv_d\b|放电|恒流放|恒压放", low):
        return "discharge"
    if re.search(r"charg|chg|\bc_cc\b|\bcc_c\b|\bcv_c\b|充电|恒流充|恒压充", low):
        return "charge"
    # Exact short codes
    if low in ("d", "dc", "cc-d", "ccd", "-"):
        return "discharge"
    if low in ("c", "cc", "cv", "cc-c", "ccc", "cccv", "cc-cv", "+"):
        return "charge"
    if low in ("r", "o", "0"):
        return "ignore"
    return "ignore"


def _detect_csv_dialect(csv_path: Path, req: dict, consumed: set[str]) -> tuple[str, str, str]:
    raw_bytes = csv_path.read_bytes()
    need(b"\x00" not in raw_bytes, "Binary NUL is unsupported in text CSV")
    k_enc, req_enc = _pick_alias(req, ("encoding", "csv_encoding"), consumed)
    encoding = None
    if isinstance(req_enc, str) and req_enc.strip():
        encoding = req_enc.strip().lower()
        raw_bytes.decode(encoding)
    else:
        for cand in ("utf-8-sig", "utf-8", "gb18030", "gbk"):
            try:
                raw_bytes.decode(cand)
                encoding = cand
                break
            except UnicodeDecodeError:
                continue
    need(encoding is not None, "Unable to decode CSV as UTF-8 or GB18030 text")
    text = raw_bytes.decode(encoding)
    first_line = next((ln for ln in text.splitlines() if ln.strip()), "")
    need(bool(first_line), "CSV is empty")

    _, req_delim = _pick_alias(req, ("delimiter", "csv_delimiter", "sep"), consumed)
    if isinstance(req_delim, str) and len(req_delim) == 1:
        delimiter = req_delim
    else:
        counts = [(first_line.count(d), d) for d in (",", "\t", ";")]
        counts.sort(reverse=True)
        delimiter = counts[0][1] if counts[0][0] > 0 else ","

    _, req_dec = _pick_alias(req, ("decimal", "decimal_mark"), consumed)
    decimal_mark = req_dec if req_dec in (".", ",") and req_dec != delimiter else "."
    return encoding, delimiter, decimal_mark


def _try_decimal(s: str, decimal_mark: str) -> Decimal | None:
    st = s.strip()
    if st in _MISSING_TOKENS:
        return None
    if decimal_mark == ",":
        st = st.replace(",", ".")
    try:
        d = Decimal(st)
        return d if d.is_finite() else None
    except InvalidOperation:
        return None


def _match_columns(header: list[str], req: dict, consumed: set[str]) -> tuple[dict, dict]:
    """Match CSV headers to canonical roles and extract header units."""
    explicit_cols = req.get("columns") if isinstance(req.get("columns"), dict) else {}
    if explicit_cols:
        consumed.add("columns")

    parsed = []
    for h in header:
        base, unit = _extract_header_unit(h)
        parsed.append({"raw": h, "base": base, "norm": _norm_col_name(base), "unit": unit})

    matched: dict[str, str | None] = {k: None for k in _COL_ALIASES}
    units: dict[str, str | None] = {}
    used_headers: set[str] = set()

    # Apply explicit req["columns"] overrides first
    for role, spec in explicit_cols.items():
        if role not in matched:
            continue
        col_name = spec["column"] if isinstance(spec, dict) else spec
        if isinstance(col_name, str) and col_name in header:
            matched[role] = col_name
            used_headers.add(col_name)
            _, hu = _extract_header_unit(col_name)
            units[role] = spec.get("unit", hu) if isinstance(spec, dict) else hu

    # Auto-match remaining roles (exact normalized match first, then substring match)
    role_order = ("cycle", "step", "voltage", "charge_capacity", "discharge_capacity",
                  "capacity", "current", "series", "stage", "segment", "complete")
    for role in role_order:
        if matched[role] is not None:
            continue
        aliases = _COL_ALIASES[role]
        # Pass 1: exact match on normalized base name
        for p in parsed:
            if p["raw"] in used_headers:
                continue
            if p["norm"] in aliases:
                matched[role] = p["raw"]
                units[role] = p["unit"]
                used_headers.add(p["raw"])
                break
        if matched[role] is not None:
            continue
        # Pass 2: prefix/contains match for longer aliases (len >= 4 or Chinese)
        for p in parsed:
            if p["raw"] in used_headers:
                continue
            for a in aliases:
                if (len(a) >= 4 or ord(a[0]) > 127) and a in p["norm"]:
                    # Prevent 'discharge_capacity' matching 'charge_capacity'
                    if role == "charge_capacity" and ("dis" in p["norm"] or "dchg" in p["norm"] or "放" in p["norm"]):
                        continue
                    if role == "capacity" and any(x in p["norm"] for x in ("charge", "chg", "dis", "dchg", "充电", "放电")):
                        continue
                    matched[role] = p["raw"]
                    units[role] = p["unit"]
                    used_headers.add(p["raw"])
                    break
            if matched[role] is not None:
                break

    return matched, units


def normalize_flexible_config(req: dict, csv_path: Path) -> dict:
    """Convert flexible organizer requirements.json + CSV into battery-cycles/1 config."""
    need(isinstance(req, dict), "requirements.json must be a JSON object")
    consumed: set[str] = set()

    encoding, delimiter, decimal_mark = _detect_csv_dialect(csv_path, req, consumed)
    with csv_path.open("r", encoding=encoding, newline="") as handle:
        reader = csv.reader(handle, delimiter=delimiter, strict=True)
        try:
            header = next(reader)
        except StopIteration as e:
            raise Blocked("CSV is empty") from e
        rows = [r for r in reader if any(cell.strip() for cell in r)]

    need(bool(rows), "CSV contains no data rows")
    matched, header_units = _match_columns(header, req, consumed)
    need(matched["cycle"] is not None, "Could not locate Cycle column in CSV headers: " + ", ".join(header))
    need(matched["step"] is not None or matched["current"] is not None,
         "Could not locate Step or Current column in CSV headers: " + ", ".join(header))

    # Determine capacity layout (separate vs shared)
    has_sep = matched["charge_capacity"] is not None and matched["discharge_capacity"] is not None
    has_shared = matched["capacity"] is not None
    need(has_sep or has_shared, "Could not locate Capacity column(s) in CSV headers: " + ", ".join(header))
    layout = "separate" if has_sep else "shared"

    idx_map = {h: i for i, h in enumerate(header)}
    mass = _resolve_mass(req, consumed)
    mass_inferred = bool(mass.pop("_inferred_default", False))
    width_mm = _resolve_width_mm(req, consumed)
    ret_phase, cap_phases, out_cap_unit = _resolve_capacity_type(req, consumed)
    eff_rule = _resolve_ce_definition(req, consumed)

    # Infer input capacity unit from header, or explicit req override, or fallback mAh/mAh/g
    _, req_in_cap_unit = _pick_alias(req, ("input_capacity_unit", "raw_capacity_unit", "csv_capacity_unit"), consumed)
    def pick_cap_unit(role_name: str) -> str:
        hu = header_units.get(role_name)
        if hu in (set(ABS) | set(SPEC)):
            return hu
        if isinstance(req_in_cap_unit, str) and req_in_cap_unit.strip() in (set(ABS) | set(SPEC)):
            return req_in_cap_unit.strip()
        col_low = (matched[role_name] or "").lower()
        if "specific" in col_low or "比容量" in col_low:
            return "mAh/g"
        return "mAh/g" if mass_inferred else "mAh"

    v_unit = header_units.get("voltage") if header_units.get("voltage") in VOLT else "V"
    _, req_v_unit = _pick_alias(req, ("voltage_unit",), consumed)
    if isinstance(req_v_unit, str) and req_v_unit.strip() in VOLT:
        v_unit = req_v_unit.strip()

    # Scan rows to gather unique cycles, step tokens, stage tokens, capacity signs, and counter behavior
    raw_cycles_seen: list[int] = []
    seen_cyc_set: set[int] = set()
    step_tokens: dict[str, set[str]] = {"charge": set(), "discharge": set(), "ignore": set()}
    stage_tokens: set[str] = set()
    series_seen: set[str] = set()
    phase_vals: dict[str, list[Decimal]] = {"charge": [], "discharge": []}
    # Track per-(series, cycle, phase) sequences of (step_token, abs_q) to detect resets / run counters
    seg_traces: list[tuple[str, int, str, str, Decimal]] = []

    for r in rows:
        if len(r) != len(header):
            continue
        cyc_d = _try_decimal(r[idx_map[matched["cycle"]]], decimal_mark)
        if cyc_d is not None and cyc_d == cyc_d.to_integral_value():
            ci = int(cyc_d)
            if ci not in seen_cyc_set:
                seen_cyc_set.add(ci)
                raw_cycles_seen.append(ci)
        sid = r[idx_map[matched["series"]]].strip() if matched["series"] else "cell-1"
        if sid and sid not in _MISSING_TOKENS:
            series_seen.add(sid)
        if matched["stage"]:
            stg = r[idx_map[matched["stage"]]].strip()
            if stg and stg not in _MISSING_TOKENS:
                stage_tokens.add(stg)
        if matched["step"]:
            st = r[idx_map[matched["step"]]].strip()
            ph = _classify_step_token(st)
            if st:
                step_tokens[ph].add(st)
        else:
            cv = _try_decimal(r[idx_map[matched["current"]]], decimal_mark)
            ph = "charge" if (cv is not None and cv > 0) else ("discharge" if (cv is not None and cv < 0) else "ignore")
            st = ph
        if ph in ("charge", "discharge"):
            cap_col = matched["capacity"] if layout == "shared" else matched[ph + "_capacity"]
            qv = _try_decimal(r[idx_map[cap_col]], decimal_mark)
            if qv is not None:
                phase_vals[ph].append(qv)
                if cyc_d is not None and cyc_d == cyc_d.to_integral_value():
                    seg_traces.append((sid, int(cyc_d), ph, st, abs(qv)))

    need(bool(raw_cycles_seen), "No valid integer cycle numbers found in CSV")
    sorted_cycles = sorted(raw_cycles_seen)

    # Determine signs per phase
    sign = {"charge": 1, "discharge": 1}
    for ph in ("charge", "discharge"):
        nonzeros = [v for v in phase_vals[ph] if v != 0]
        if nonzeros and all(v < 0 for v in nonzeros):
            sign[ph] = -1

    # Detect recording mode (phase_counter vs run_counter vs incremental) & CC-CV step-token resets
    _, req_rec = _pick_alias(req, ("capacity_recording", "recording", "counter_mode"), consumed)
    recording = "phase_counter"
    phase_metric = "last"
    curve_origin = "recorded"
    segment_merge = "last"
    use_step_token_seg = False

    if isinstance(req_rec, str) and req_rec.strip().lower() in ("phase_counter", "incremental", "run_counter"):
        recording = req_rec.strip().lower()
        if recording == "incremental":
            phase_metric, curve_origin = "sum", "recorded"
        elif recording == "run_counter":
            phase_metric, curve_origin = "last_minus_previous", "previous_record"
    elif layout == "shared" and len(seg_traces) >= 4:
        # Check if values NEVER decrease across phase/cycle transitions (global run_counter)
        all_qs = [t[4] for t in seg_traces]
        phase_changes = sum(1 for a, b in zip(seg_traces, seg_traces[1:]) if (a[1], a[2]) != (b[1], b[2]))
        if phase_changes >= 2 and all(a <= b for a, b in zip(all_qs, all_qs[1:])) and all_qs[-1] > all_qs[0]:
            # Check if every new phase starts close to the previous phase's end (not 0)
            resets_to_zero = sum(
                1 for a, b in zip(seg_traces, seg_traces[1:])
                if (a[1], a[2]) != (b[1], b[2]) and b[4] < a[4]
            )
            if resets_to_zero == 0 and seg_traces[1][4] >= seg_traces[0][4]:
                # Only classify as run_counter if phase 2 starts >= phase 1 max and > 0
                second_phase_first = next((b[4] for a, b in zip(seg_traces, seg_traces[1:]) if (a[1], a[2]) != (b[1], b[2])), Decimal(0))
                if second_phase_first > 0 and sign["charge"] == sign["discharge"]:
                    recording = "run_counter"
                    phase_metric = "last_minus_previous"
                    curve_origin = "previous_record"

    # Check for CC-CV step-token counter reset within the same (series, cycle, phase)
    if recording == "phase_counter" and matched["segment"] is None and matched["step"] is not None:
        by_scp: dict[tuple, list[tuple[str, Decimal]]] = {}
        for sid, cyc, ph, st, qv in seg_traces:
            by_scp.setdefault((sid, cyc, ph), []).append((st, qv))
        for grp in by_scp.values():
            for (st1, q1), (st2, q2) in zip(grp, grp[1:]):
                if st1 != st2 and q2 < q1:
                    use_step_token_seg = True
                    segment_merge = "sum"
                    break
            if use_step_token_seg:
                break

    # Resolve target cycles
    tk, tval = _pick_alias(
        req,
        ("target_cycles", "cycles", "selected_cycles", "plot_cycles",
         "charge_discharge_cycles", "curve_cycles", "profile_cycles", "voltage_cycles"),
        consumed,
    )
    if isinstance(tval, dict):
        raw_targets = tval.get("targets", tval.get("target_cycles", tval.get("selected")))
    else:
        raw_targets = tval
    if isinstance(raw_targets, list) and raw_targets:
        targets = []
        for x in raw_targets:
            xi = int(number(x, "target cycle"))
            if xi not in targets:
                targets.append(xi)
    else:
        # Default up to 4 representative cycles from CSV
        if len(sorted_cycles) <= 4:
            targets = list(sorted_cycles)
        else:
            idxs = sorted({0, len(sorted_cycles) // 3, (2 * len(sorted_cycles)) // 3, len(sorted_cycles) - 1})
            targets = [sorted_cycles[i] for i in idxs]

    # Resolve retention baseline cycle
    bk, bval = _pick_alias(
        req,
        ("retention_base_cycle", "retention_baseline", "baseline_cycle", "reference_cycle",
         "retention_ref_cycle", "retention_reference_cycle", "base_cycle", "baseline_raw"),
        consumed,
    )
    if bval is None and isinstance(req.get("retention"), dict):
        consumed.add("retention")
        rdict = req["retention"]
        bval = rdict.get("baseline_cycle", rdict.get("base_cycle", rdict.get("baseline_raw", rdict.get("reference_cycle"))))
        if isinstance(rdict.get("phase"), str) and rdict["phase"].lower() in ("charge", "discharge"):
            ret_phase = rdict["phase"].lower()
    baseline_raw = int(number(bval, "retention baseline cycle")) if bval is not None else sorted_cycles[0]

    # Stages configuration
    stages_cfg = None
    if matched["stage"] is not None:
        excl = sorted(t for t in stage_tokens if re.search(r"form|pre|activ|化成|活化", t.lower()))
        incl = sorted(t for t in stage_tokens if t not in excl)
        if not incl:
            incl, excl = sorted(stage_tokens), []
        stages_cfg = {"include": incl, "exclude": excl}

    # Plot title, panels, font, precision, optional PNG preview
    _, title_val = _pick_alias(req, ("title", "figure_title", "plot_title", "name"), consumed)
    title = str(title_val).strip() if isinstance(title_val, str) and title_val.strip() else "Battery Charge-Discharge & Cycling Performance"
    _, panels_val = _pick_alias(req, ("panels",), consumed)
    if isinstance(panels_val, list) and panels_val:
        panels = [str(p) for p in panels_val if str(p) in ("curves", "capacity", "retention", "efficiency")]
    else:
        panels = ["curves", "capacity", "retention", "efficiency"] if matched["voltage"] is not None else ["capacity", "retention", "efficiency"]
    _, font_val = _pick_alias(req, ("font_family", "font"), consumed)
    font_family = str(font_val).strip() if isinstance(font_val, str) and font_val.strip() else "DejaVu Sans"
    _, prec_val = _pick_alias(req, ("precision", "digits"), consumed)
    precision = int(prec_val) if isinstance(prec_val, int) and 1 <= prec_val <= 12 else 4
    _, png_val = _pick_alias(req, ("png_preview", "save_png", "export_png", "output_png"), consumed)
    png_preview = bool(png_val) if isinstance(png_val, bool) else False
    _, case_id_val = _pick_alias(req, ("case_id",), consumed)

    # Record ALL unconsumed top-level keys honestly in ignored_keys
    ignored_keys = sorted(k for k in req if k not in consumed)

    # Build canonical battery-cycles/1 columns block
    cols_cfg: dict = {
        "cycle": matched["cycle"],
        "step": matched["step"],
        "voltage": {"column": matched["voltage"], "unit": v_unit} if matched["voltage"] is not None else None,
        "series": matched["series"],
        "stage": matched["stage"],
        "segment": "__step_token__" if use_step_token_seg else matched["segment"],
        "complete": None,
        "sequence": None,
    }
    if matched["step"] is None and matched["current"] is not None:
        cols_cfg["current"] = {"column": matched["current"], "unit": header_units.get("current") or "mA"}
    if layout == "shared":
        cols_cfg["capacity"] = {"column": matched["capacity"], "unit": pick_cap_unit("capacity")}
    else:
        cols_cfg["charge_capacity"] = {"column": matched["charge_capacity"], "unit": pick_cap_unit("charge_capacity")}
        cols_cfg["discharge_capacity"] = {"column": matched["discharge_capacity"], "unit": pick_cap_unit("discharge_capacity")}

    multi_series = matched["series"] is not None
    identity_cfg = {
        "kind": "independent_cells" if multi_series else "single_cell",
        "single_series": None if multi_series else (sorted(series_seen)[0] if series_seen else "cell-1"),
        "no_hidden_replicates": True,
    }

    return {
        "schema_version": "battery-cycles/1",
        "csv": {
            "encoding": encoding,
            "delimiter": delimiter,
            "decimal": decimal_mark,
            "missing": sorted(_MISSING_TOKENS),
            "trim": True,
        },
        "columns": cols_cfg,
        "identity": identity_cfg,
        "steps": {
            "charge": sorted(step_tokens["charge"]),
            "discharge": sorted(step_tokens["discharge"]),
            "ignore": sorted(step_tokens["ignore"]),
        },
        "stages": stages_cfg,
        "completion": {"mode": "declared_complete", "complete_values": [], "incomplete_values": []},
        "capacity": {
            "layout": layout,
            "recording": recording,
            "sign": sign,
            "phase_metric": phase_metric,
            "segment_merge": segment_merge,
            "curve_origin": curve_origin,
        },
        "mass": mass,
        "cycles": {
            "include": sorted_cycles,
            "counter": {"mode": "raw", "offset": 0, "order": "numeric", "ordinal_start": 1},
            "targets": targets,
            "target_space": "raw",
            "validity": "available_phases",
            "incomplete": "omit_metrics",
        },
        "retention": {"phase": ret_phase, "baseline_raw": baseline_raw, "factor": 100, "unit": "%"},
        "efficiency": eff_rule,
        "plot": {
            "width_mm": width_mm,
            "panels": panels,
            "capacity_phases": cap_phases,
            "capacity_unit": out_cap_unit,
            "curve_capacity_unit": "mAh/g",
            "voltage_unit": v_unit,
            "precision": precision,
            "title": title,
            "font_family": font_family,
            "png_preview": png_preview,
        },
        "_flexible_meta": {
            "ignored_keys": ignored_keys,
            "case_id": case_id_val,
            "mass_inferred_default": mass_inferred,
        },
    }


def _discover_case_json(csv_path: Path, req_path: Path):
    for cand in (Path("/input/case.json"), csv_path.parent / "case.json", req_path.parent / "case.json"):
        try:
            if cand.is_file():
                doc = read_json(cand)
                if isinstance(doc, dict):
                    return doc
        except Exception:
            continue
    return None


def build_standalone_result(report: dict, cfg: dict, csv_path: Path, req_path: Path, png_written: bool = False) -> dict:
    """Build clean platform-ready result.json for flexible requirements.json runs."""
    flex_meta = cfg.get("_flexible_meta") or {}
    case_doc = _discover_case_json(csv_path, req_path)
    case_id = flex_meta.get("case_id")
    if case_id is None and isinstance(case_doc, dict) and "case_id" in case_doc:
        case_id = case_doc["case_id"]

    artifacts = {"figure_svg": "figure.svg"}
    if png_written:
        artifacts["figure_png"] = "figure.png"

    result = {
        "status": "completed",
        "case_status": report["case_status"],
        "parse_status": report["parse_status"],
        "summary": report["summary"],
        "artifacts": artifacts,
        "figure": report["figure"],
        "metrics": report["audit"]["metrics"],
        "missing_cycles": report.get("missing_cycles", []),
        "ignored_keys": report.get("ignored_keys", []),
        "issues": report["issues"],
        "config_resolved": {
            "mass": cfg["mass"],
            "mass_g": report["audit"]["mass_g"],
            "columns": cfg["columns"],
            "steps": cfg["steps"],
            "capacity": cfg["capacity"],
            "retention": cfg["retention"],
            "efficiency": cfg["efficiency"],
            "target_cycles": cfg["cycles"]["targets"],
            "figure_width_mm": cfg["plot"]["width_mm"],
        },
        "verification": report["verification"],
    }
    if case_id is not None:
        result["case_id"] = case_id
    if isinstance(case_doc, dict) and "output_contract" in case_doc:
        result["output_contract"] = case_doc["output_contract"]
    return result
