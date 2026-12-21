"""Deterministic Decimal battery ledger. No fitting, integration or imputation."""
from __future__ import annotations

import copy
import csv
from decimal import Decimal, InvalidOperation, localcontext
from pathlib import Path
import sys

sys.dont_write_bytecode = True

from _contract import Blocked, keys, need

PHASES = ("charge", "discharge")
MASS = {"g": Decimal(1), "mg": Decimal("0.001"), "ug": Decimal("0.000001"), "µg": Decimal("0.000001")}
ABS = {"mAh": Decimal(1), "Ah": Decimal(1000), "uAh": Decimal("0.001"), "µAh": Decimal("0.001"), "C": Decimal(1) / Decimal("3.6")}
SPEC = {"mAh/g": Decimal(1), "Ah/kg": Decimal(1), "Ah/g": Decimal(1000), "mAh/mg": Decimal(1000), "C/g": Decimal(1) / Decimal("3.6")}
VOLT = {"V": Decimal(1), "mV": Decimal("0.001")}


def number(value, label="number"):
    need(not isinstance(value, bool) and isinstance(value, (str, int, float, Decimal)), label + " must be numeric")
    try:
        d = Decimal(str(value))
    except InvalidOperation as e:
        raise Blocked(label + " is not a decimal number") from e
    need(d.is_finite(), label + " is non-finite")
    return d


def text(value, label):
    need(isinstance(value, str) and value != "", label + " must be a nonempty string")
    need(not any(ord(c) < 32 for c in value), label + " contains control characters")


def integers(values, label):
    need(isinstance(values, list) and values and all(type(v) is int for v in values), label + " must be a nonempty integer list")
    need(len(values) == len(set(values)), label + " contains duplicate IDs")


def serial(value):
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, dict):
        return {k: serial(v) for k, v in value.items()}
    if isinstance(value, (tuple, list)):
        return [serial(v) for v in value]
    return value


def validate(c, *, ignored_sink=None, flexible=False):
    ignored = ignored_sink if ignored_sink is not None else []
    required_top = ["schema_version", "csv", "columns", "identity", "steps", "stages", "completion",
                    "capacity", "mass", "cycles", "retention", "efficiency", "plot"]
    optional_top = ["runtime", "contract", "adaptation", "_flexible_meta"]
    keys(c, required_top, optional_top, allow_extra=True, ignored_sink=ignored)
    need(c["schema_version"] == "battery-cycles/1", "Unsupported schema_version")
    keys(c["csv"], ["encoding", "delimiter", "decimal", "missing", "trim"],
         allow_extra=True, ignored_sink=ignored, prefix="csv")
    cs = c["csv"]
    allowed_enc = ("utf-8", "utf-8-sig", "gbk", "gb18030") if flexible else ("utf-8", "utf-8-sig")
    need(cs["encoding"] in allowed_enc, "Only explicit UTF-8 CSV encodings are supported")
    need(isinstance(cs["delimiter"], str) and len(cs["delimiter"]) == 1 and cs["delimiter"] not in '\r\n"', "Invalid CSV delimiter")
    need(cs["decimal"] in (".", ",") and cs["decimal"] != cs["delimiter"], "Invalid or conflicting decimal mark")
    need(isinstance(cs["missing"], list) and all(isinstance(s, str) for s in cs["missing"]), "Missing tokens must be strings")
    need(type(cs["trim"]) is bool, "CSV trim must be explicit boolean")
    cols = c["columns"]
    keys(cols, ["cycle", "step", "voltage", "series", "stage", "segment", "complete", "sequence"],
         ["capacity", "charge_capacity", "discharge_capacity", "current"],
         allow_extra=True, ignored_sink=ignored, prefix="columns")
    text(cols["cycle"], "Column cycle")
    if cols["step"] is not None:
        text(cols["step"], "Column step")
    else:
        need(flexible and cols.get("current") is not None, "Column step must be a nonempty string")
    for key in ("series", "stage", "segment", "complete", "sequence"):
        if cols[key] is not None:
            text(cols[key], "Column " + key)
    if cols["voltage"] is not None:
        keys(cols["voltage"], ["column", "unit"], allow_extra=True, ignored_sink=ignored, prefix="columns.voltage")
        text(cols["voltage"]["column"], "Voltage column")
        need(cols["voltage"]["unit"] in VOLT, "Unsupported voltage unit")
    else:
        need(flexible and "curves" not in c["plot"]["panels"], "Voltage column is required when plotting curves")
    keys(c["identity"], ["kind", "single_series", "no_hidden_replicates"],
         allow_extra=True, ignored_sink=ignored, prefix="identity")
    ident = c["identity"]
    need(ident["no_hidden_replicates"] is True, "Unresolved replicate identity")
    need(ident["kind"] in ("single_cell", "independent_cells", "technical_replicates"), "Unresolved series kind")
    if cols["series"] is None:
        need(ident["kind"] == "single_cell", "Multiple cells/replicates require a series column")
        text(ident["single_series"], "Single series identity")
    else:
        need(ident["single_series"] is None, "A series column cannot also have a synthetic single-series identity")
    keys(c["steps"], PHASES + ("ignore",), allow_extra=True, ignored_sink=ignored, prefix="steps")
    tokens = []
    for phase in PHASES + ("ignore",):
        need(isinstance(c["steps"][phase], list) and all(isinstance(s, str) and s != "" for s in c["steps"][phase]), "Steps must be explicit token lists")
        if phase in PHASES and not (flexible and cols["step"] is None):
            need(bool(c["steps"][phase]) or flexible, "Each charge/discharge map needs tokens")
        tokens.extend(c["steps"][phase])
    need(len(tokens) == len(set(tokens)), "Step mappings overlap or contain duplicates")
    if cols["stage"] is None:
        need(c["stages"] is None, "Stage rules require a stage column")
    else:
        keys(c["stages"], ["include", "exclude"], allow_extra=True, ignored_sink=ignored, prefix="stages")
        need(all(isinstance(c["stages"][k], list) for k in ("include", "exclude")), "Stage identities must be token lists")
        stage_tokens = c["stages"]["include"] + c["stages"]["exclude"]
        need(c["stages"]["include"] and all(isinstance(s, str) and s for s in stage_tokens), "Explicit stage identities are required")
        need(len(stage_tokens) == len(set(stage_tokens)), "Stage identities overlap")
    keys(c["completion"], ["mode", "complete_values", "incomplete_values"],
         allow_extra=True, ignored_sink=ignored, prefix="completion")
    comp = c["completion"]
    need(comp["mode"] in ("declared_complete", "column"), "Completion mode must be explicit")
    need(isinstance(comp["complete_values"], list) and isinstance(comp["incomplete_values"], list), "Completion tokens must be lists")
    if comp["mode"] == "column":
        need(cols["complete"] is not None and comp["complete_values"] and comp["incomplete_values"], "Completion column and tokens are required")
        ts = comp["complete_values"] + comp["incomplete_values"]
        need(all(isinstance(t, str) for t in ts) and len(ts) == len(set(ts)), "Invalid completion tokens")
    else:
        need(cols["complete"] is None and not comp["complete_values"] and not comp["incomplete_values"], "declared_complete cannot also interpret a completion column")
    cap = c["capacity"]
    keys(cap, ["layout", "recording", "sign", "phase_metric", "segment_merge", "curve_origin"],
         allow_extra=True, ignored_sink=ignored, prefix="capacity")
    need(cap["layout"] in ("shared", "separate"), "Unsupported capacity layout")
    expected = {"capacity"} if cap["layout"] == "shared" else {"charge_capacity", "discharge_capacity"}
    need(set(cols) & {"capacity", "charge_capacity", "discharge_capacity"} == expected, "Capacity column mapping disagrees with layout")
    for name in expected:
        keys(cols[name], ["column", "unit"], allow_extra=True, ignored_sink=ignored, prefix="columns." + name)
        text(cols[name]["column"], "Capacity column")
        need(cols[name]["unit"] in set(ABS) | set(SPEC), "Unsupported capacity unit")
    keys(cap["sign"], PHASES, allow_extra=True, ignored_sink=ignored, prefix="capacity.sign")
    need(all(type(cap["sign"][p]) is int and cap["sign"][p] in (-1, 1) for p in PHASES), "Capacity signs must be explicit +1 or -1")
    need(cap["segment_merge"] in ("sum", "last", "max", "reject_multiple"), "Unsupported segment merge")
    recording = cap["recording"]
    if recording == "phase_counter":
        need((cap["phase_metric"] in ("last", "max") and cap["curve_origin"] == "recorded") or (cap["phase_metric"] == "last_minus_first" and cap["curve_origin"] == "subtract_first"), "Incompatible phase-counter metric/origin")
    elif recording == "incremental":
        need(cap["phase_metric"] == "sum" and cap["curve_origin"] == "recorded", "Incremental records require sum/recorded")
    elif recording == "run_counter":
        need(cap["layout"] == "shared" and cap["phase_metric"] == "last_minus_previous" and cap["curve_origin"] == "previous_record", "Run counters require shared last_minus_previous/previous_record")
        need(cap["sign"]["charge"] == cap["sign"]["discharge"], "A run counter must have one consistent sign convention")
    else:
        raise Blocked("Unsupported capacity recording type")
    keys(c["mass"], ["value", "unit"], allow_extra=True, ignored_sink=ignored, prefix="mass")
    need(c["mass"]["unit"] in MASS and number(c["mass"]["value"], "Active mass") > 0, "Active mass/unit is invalid")
    cy = c["cycles"]
    keys(cy, ["include", "counter", "targets", "target_space", "validity", "incomplete"],
         allow_extra=True, ignored_sink=ignored, prefix="cycles")
    integers(cy["include"], "Included raw cycles")
    if cy["targets"] or not flexible:
        integers(cy["targets"], "Target cycles")
    max_targets = 24 if flexible else 6
    need(len(cy["targets"]) <= max_targets, "At most six target cycles are supported without a case-specific layout")
    keys(cy["counter"], ["mode", "offset", "order", "ordinal_start"],
         allow_extra=True, ignored_sink=ignored, prefix="cycles.counter")
    counter = cy["counter"]
    need(counter["mode"] in ("raw", "offset", "ordinal") and counter["order"] in ("numeric", "configured"), "Unsupported cycle counter/order")
    need(type(counter["offset"]) is int and type(counter["ordinal_start"]) is int, "Counter parameters must be integers")
    need(counter["mode"] == "offset" or counter["offset"] == 0, "Unused offset must be zero")
    need(counter["mode"] == "ordinal" or counter["ordinal_start"] == 1, "Unused ordinal_start must be one")
    need(cy["target_space"] in ("raw", "display") and cy["validity"] in ("both_phases", "available_phases") and cy["incomplete"] in ("omit_metrics", "use_recorded"), "Unsupported cycle target/validity/incomplete policy")
    keys(c["retention"], ["phase", "baseline_raw", "factor", "unit"],
         allow_extra=True, ignored_sink=ignored, prefix="retention")
    need(c["retention"]["phase"] in PHASES and type(c["retention"]["baseline_raw"]) is int and (flexible or c["retention"]["baseline_raw"] in cy["include"]), "Retention must use an explicit included raw baseline cycle")
    keys(c["efficiency"], ["numerator", "denominator", "factor", "unit"],
         allow_extra=True, ignored_sink=ignored, prefix="efficiency")
    need(c["efficiency"]["numerator"] in PHASES and c["efficiency"]["denominator"] in PHASES, "Unknown CE capacity definition")
    for rule in (c["retention"], c["efficiency"]):
        factor = number(rule["factor"])
        need((factor == 100 and rule["unit"] == "%") or (factor == 1 and rule["unit"] == "fraction"), "Only explicit percent or fraction ratios are supported")
    plot = c["plot"]
    keys(plot, ["width_mm", "panels", "capacity_phases", "capacity_unit", "curve_capacity_unit", "voltage_unit", "precision", "title", "font_family"],
         ["png_preview"], allow_extra=True, ignored_sink=ignored, prefix="plot")
    lo_w, hi_w = (Decimal(50), Decimal(400)) if flexible else (Decimal(70), Decimal(300))
    need(lo_w <= number(plot["width_mm"]) <= hi_w, "Supported target width is 70 to 300 mm")
    need(isinstance(plot["panels"], list) and plot["panels"] and len(plot["panels"]) == len(set(plot["panels"])) and set(plot["panels"]) <= {"curves", "capacity", "retention", "efficiency"}, "Invalid panel selection")
    need(isinstance(plot["capacity_phases"], list) and plot["capacity_phases"] and len(plot["capacity_phases"]) == len(set(plot["capacity_phases"])) and set(plot["capacity_phases"]) <= set(PHASES), "Invalid plotted capacity phases")
    need(plot["capacity_unit"] in set(ABS) | set(SPEC) and plot["curve_capacity_unit"] in SPEC and plot["voltage_unit"] in VOLT, "Unsupported output units")
    need(type(plot["precision"]) is int and 1 <= plot["precision"] <= 12, "Precision is 1 to 12 significant display digits")
    text(plot["title"], "Plot title")
    text(plot["font_family"], "Font family")
    return c


def unit_to_specific(value, unit, mass_g):
    # Division by 3.6 is delayed until the active Decimal context is established.
    if unit == "C":
        return value / Decimal("3.6") / mass_g
    if unit == "C/g":
        return value / Decimal("3.6")
    if unit in ABS:
        return value * ABS[unit] / mass_g
    return value * SPEC[unit]


def from_specific(value, unit, mass_g):
    if value is None:
        return None
    if unit == "C":
        return value * mass_g * Decimal("3.6")
    if unit == "C/g":
        return value * Decimal("3.6")
    if unit in ABS:
        return value * mass_g / ABS[unit]
    return value / SPEC[unit]


def compute(path, cfg, *, flexible=False):
    ignored: list[str] = []
    if isinstance(cfg, dict) and isinstance(cfg.get("_flexible_meta"), dict):
        ignored.extend(cfg["_flexible_meta"].get("ignored_keys", []))
    with localcontext() as ctx:
        ctx.prec = 50
        validated = validate(cfg, ignored_sink=ignored, flexible=flexible)
        return _compute(path, validated, ignored_keys=sorted(set(ignored)), flexible=flexible)


def _compute(path, c, *, ignored_keys=(), flexible=False):
    issues = []
    def issue(code, message, rows=()):
        issues.append({"severity": "partial", "code": code, "message": message, "rows": list(rows)})
    mass_g = number(c["mass"]["value"]) * MASS[c["mass"]["unit"]]
    cols, cs, cp, cy = c["columns"], c["csv"], c["capacity"], c["cycles"]
    use_step_token_segment = cols["segment"] == "__step_token__"
    named = [
        v if isinstance(v, str) else v["column"]
        for k, v in cols.items()
        if v is not None and not (k == "segment" and use_step_token_segment)
    ]
    need(len(named) == len(set(named)), "A source column has more than one scientific role")
    steps = {token: phase for phase, tokens in c["steps"].items() for token in tokens}
    missing = set(cs["missing"])
    def token(s):
        return s.strip() if cs["trim"] else s
    def numeric(s, row, role):
        if s in missing:
            issue("missing_measurement", role + " is missing", [row])
            return None
        if cs["decimal"] == ",":
            need("." not in s, "Ambiguous decimal/thousands notation at row " + str(row))
            s = s.replace(",", ".")
        return number(s, role + " at row " + str(row))
    all_rows, segments, row_ledger = [], [], []
    current, seen_cycles, last_cycle, last_sequence, previous_capacity = {}, {}, {}, {}, {}
    segment_ids = set()
    with Path(path).open("r", encoding=cs["encoding"], newline="") as handle:
        reader = csv.reader(handle, delimiter=cs["delimiter"], strict=True)
        try:
            header = next(reader)
        except StopIteration as e:
            raise Blocked("CSV is empty") from e
        need(len(header) == len(set(header)) and all(h != "" for h in header), "CSV headers are blank or duplicated")
        need(set(named) <= set(header), "Mapped columns not found in CSV: " + ", ".join(sorted(set(named) - set(header))))
        indexes = {h: i for i, h in enumerate(header)}
        for cells in reader:
            rowno = reader.line_num
            need(len(cells) == len(header), "CSV row width differs from header at physical line " + str(rowno))
            row = {h: token(cells[i]) for h, i in indexes.items()}
            sid = row[cols["series"]] if cols["series"] else c["identity"]["single_series"]
            need(sid not in missing and sid != "", "Missing series identity at row " + str(rowno))
            text(sid, "Series identity")
            disposition = {"row": rowno, "series": sid, "decision": None}
            row_ledger.append(disposition)
            if cols["sequence"]:
                seq = numeric(row[cols["sequence"]], rowno, "sequence")
                need(seq is not None and (sid not in last_sequence or seq > last_sequence[sid]), "Non-increasing record order; never sort or merge repeats silently")
                last_sequence[sid] = seq
            raw = row[cols["cycle"]]
            # Never round a fractional cycle identifier.
            need(raw not in missing, "Missing raw cycle identity at row " + str(rowno))
            raw_d = number(raw, "cycle ID")
            need(raw_d == raw_d.to_integral_value(), "Cycle ID is not an integer")
            raw_cycle = int(raw_d)
            disposition["raw_cycle"] = raw_cycle
            disposition["raw_cycle_token"] = raw
            excluded_stage = False
            if cols["stage"]:
                stage = row[cols["stage"]]
                disposition["stage_token"] = stage
                need(stage in c["stages"]["include"] + c["stages"]["exclude"], "Unknown experimental stage at row " + str(rowno))
                excluded_stage = stage in c["stages"]["exclude"]
            if sid in last_cycle and last_cycle[sid] != raw_cycle:
                need(raw_cycle not in seen_cycles[sid], "Cycle ID reappears after a different cycle; identity/reset is ambiguous")
            seen_cycles.setdefault(sid, set()).add(raw_cycle)
            last_cycle[sid] = raw_cycle
            if cols["step"] is not None:
                st = row[cols["step"]]
                need(st in steps, "Unknown charge/discharge step token at row " + str(rowno))
                phase = steps[st]
            else:
                cur_val = numeric(row[cols["current"]["column"]], rowno, "current")
                if cur_val is None or cur_val == 0:
                    st, phase = "I=0", "ignore"
                elif cur_val > 0:
                    st, phase = "I>0", "charge"
                else:
                    st, phase = "I<0", "discharge"
            disposition["phase"] = phase
            disposition["step_token"] = st
            # A run counter's preceding physical record may be rest, an excluded stage, or an unselected cycle.
            cap_spec = cols["capacity"] if cp["layout"] == "shared" else (cols.get(phase + "_capacity") if phase in PHASES else None)
            q = None
            cap_raw = None
            read_capacity = cp["recording"] == "run_counter" or (raw_cycle in cy["include"] and phase != "ignore" and not excluded_stage)
            if cap_spec and read_capacity:
                cap_raw = row[cap_spec["column"]]
                q = numeric(cap_raw, rowno, "capacity")
                if q is not None:
                    sign = cp["sign"][phase] if phase in PHASES else cp["sign"]["charge"]
                    q = unit_to_specific(q * sign, cap_spec["unit"], mass_g)
                    need(q >= 0, "Capacity sign contradicts configured convention at row " + str(rowno))
            preceding = previous_capacity.get(sid)
            if cp["recording"] == "run_counter":
                if q is not None and preceding is not None:
                    need(q >= preceding, "Undeclared global capacity counter reset")
                previous_capacity[sid] = q
            if excluded_stage:
                disposition["decision"] = "stage_excluded"
                current.pop(sid, None)
                continue
            if raw_cycle not in cy["include"] or phase == "ignore":
                disposition["decision"] = "cycle_not_requested" if raw_cycle not in cy["include"] else "step_ignored"
                current.pop(sid, None)
                continue
            disposition["decision"] = "included"
            if cols["voltage"] is not None:
                vraw = row[cols["voltage"]["column"]]
                v = numeric(vraw, rowno, "voltage")
                if v is not None:
                    v *= VOLT[cols["voltage"]["unit"]]
                v_unit = cols["voltage"]["unit"]
            else:
                vraw, v, v_unit = None, None, "V"
            if c["completion"]["mode"] == "column":
                mark = row[cols["complete"]]
                comp = c["completion"]
                if mark in missing:
                    complete = False
                    issue("completion_missing", "Missing completion marker", [rowno])
                else:
                    need(mark in comp["complete_values"] + comp["incomplete_values"], "Unknown completion marker at row " + str(rowno))
                    complete = mark in comp["complete_values"]
            else:
                complete = True
            if use_step_token_segment:
                segid = st
            else:
                segid = row[cols["segment"]] if cols["segment"] else None
                if cols["segment"]:
                    need(segid not in missing and segid != "", "Missing step-instance identity")
            identity = (raw_cycle, phase, segid)
            seg = current.get(sid)
            if seg is None or seg["identity"] != identity:
                if segid is not None:
                    unique = (sid, *identity)
                    need(unique not in segment_ids, "A step-instance ID is reused non-contiguously")
                    segment_ids.add(unique)
                seg = {"series": sid, "raw_cycle": raw_cycle, "phase": phase, "segment": segid, "identity": identity, "preceding_q": preceding, "points": []}
                segments.append(seg)
                current[sid] = seg
            point = {"row": rowno, "raw_capacity": cap_raw, "raw_voltage": vraw, "capacity_unit": cap_spec["unit"], "voltage_unit": v_unit, "q_counter_mAh_g": q, "voltage_V": v, "complete": complete}
            seg["points"].append(point)
            all_rows.append(point)
    need(row_ledger, "CSV contains no records")
    series = sorted({s["series"] for s in segments})
    need(series, "No rows belong to explicitly included cycles and charge/discharge steps")
    max_series = 8 if flexible else 3
    need(len(series) <= max_series, "More than three series requires a case-specific faceted layout; never pool/drop replicates")
    if c["identity"]["kind"] == "single_cell":
        need(len({r["series"] for r in row_ledger}) == 1, "single_cell declaration contradicts multiple series IDs")
    order = sorted(cy["include"]) if cy["counter"]["order"] == "numeric" else list(cy["include"])
    counter = cy["counter"]
    display = {raw: (raw if counter["mode"] == "raw" else raw + counter["offset"] if counter["mode"] == "offset" else i + counter["ordinal_start"]) for i, raw in enumerate(order)}
    target_raw = [raw for raw in order if (raw if cy["target_space"] == "raw" else display[raw]) in cy["targets"]]
    missing_cycles: list[int] = []
    if flexible:
        observed_cycles = sorted({s["raw_cycle"] for s in segments})
        if observed_cycles:
            obs_set = set(observed_cycles)
            for gap_c in range(min(observed_cycles), max(observed_cycles) + 1):
                if gap_c not in obs_set:
                    missing_cycles.append(gap_c)
                    issue("cycle_missing", f"Cycle {gap_c} has no observed records in CSV; never interpolated")
        present_target_keys = {(raw if cy["target_space"] == "raw" else display[raw]) for raw in target_raw if raw in {s["raw_cycle"] for s in segments}}
        for t in cy["targets"]:
            if t not in present_target_keys:
                if t not in missing_cycles:
                    missing_cycles.append(t)
                issue("target_cycle_missing", f"Requested target cycle {t} is absent from CSV; omitted honestly")
        target_raw = [raw for raw in target_raw if raw in {s["raw_cycle"] for s in segments}]
    else:
        need(len(target_raw) == len(cy["targets"]), "Configured targets are outside the chosen cycle numbering domain")
    grouped = {}
    for seg in segments:
        pts = seg["points"]
        vals = [p["q_counter_mAh_g"] for p in pts]
        present = [v for v in vals if v is not None]
        recording = cp["recording"]
        if recording != "incremental":
            need(all(a <= b for a, b in zip(present, present[1:])), "Undeclared within-segment capacity counter reset")
        first, last = vals[0], vals[-1]
        if recording == "incremental":
            total, lost = Decimal(0), False
            for p in pts:
                if p["q_counter_mAh_g"] is None:
                    lost = True
                if not lost:
                    total += p["q_counter_mAh_g"]
                p["q_mAh_g"] = None if lost else total
            metric = None if lost else total
        else:
            base = Decimal(0) if cp["curve_origin"] == "recorded" else first if cp["curve_origin"] == "subtract_first" else seg["preceding_q"]
            if base is None:
                issue("counter_baseline_missing", "Counter baseline is missing; no zero baseline is invented", [pts[0]["row"]])
            for p in pts:
                p["q_mAh_g"] = p["q_counter_mAh_g"] - base if base is not None and p["q_counter_mAh_g"] is not None else None
            if cp["phase_metric"] == "max":
                metric = max(present) if present and last is not None else None
            elif cp["phase_metric"] == "last":
                metric = last
            else:
                metric = last - base if last is not None and base is not None else None
        complete = pts[-1]["complete"] and last is not None and metric is not None
        if not complete:
            issue("incomplete_phase", "Phase endpoint/completion is unconfirmed", [p["row"] for p in pts])
            if cy["incomplete"] == "omit_metrics":
                metric = None
        seg["metric_mAh_g"] = metric
        seg["complete"] = complete
        grouped.setdefault((seg["series"], seg["raw_cycle"], seg["phase"]), []).append(seg)
    metrics = []
    for sid in series:
        for raw in order:
            entry = {"series": sid, "raw_cycle": raw, "display_cycle": display[raw], "phases": {}}
            for phase in PHASES:
                group = grouped.get((sid, raw, phase), [])
                if not group:
                    issue("phase_missing", "Configured phase has no records: " + sid + "/" + str(raw) + "/" + phase)
                    value = None
                else:
                    if len(group) > 1:
                        need(cp["segment_merge"] != "reject_multiple", "Multiple step segments are not allowed by design")
                        need(cols["segment"] is not None, "Multiple phase segments require explicit step-instance identities")
                    values = [g["metric_mAh_g"] for g in group]
                    if any(v is None for v in values):
                        value = None
                    elif cp["segment_merge"] == "sum":
                        value = sum(values, Decimal(0))
                    elif cp["segment_merge"] == "max":
                        value = max(values)
                    else:
                        value = values[-1]
                entry["phases"][phase] = {"capacity_mAh_g": value, "capacity_mAh": value * mass_g if value is not None else None, "complete": bool(group) and all(g["complete"] for g in group), "rows": [p["row"] for g in group for p in g["points"]], "segments": len(group), "aggregation": cp["segment_merge"]}
            entry["valid"] = all(entry["phases"][p]["capacity_mAh_g"] is not None for p in PHASES) if cy["validity"] == "both_phases" else any(entry["phases"][p]["capacity_mAh_g"] is not None for p in PHASES)
            if not entry["valid"]:
                for phase in PHASES:
                    entry["phases"][phase]["excluded_capacity_mAh_g"] = entry["phases"][phase]["capacity_mAh_g"]
                    entry["phases"][phase]["capacity_mAh_g"] = None
                    entry["phases"][phase]["capacity_mAh"] = None
            metrics.append(entry)
    lookup = {(e["series"], e["raw_cycle"]): e for e in metrics}
    for entry in metrics:
        re_rule, ce_rule = c["retention"], c["efficiency"]
        base_entry = lookup.get((entry["series"], re_rule["baseline_raw"]))
        base = base_entry["phases"][re_rule["phase"]]["capacity_mAh_g"] if base_entry is not None else None
        val = entry["phases"][re_rule["phase"]]["capacity_mAh_g"]
        numerator = entry["phases"][ce_rule["numerator"]]["capacity_mAh_g"]
        denominator = entry["phases"][ce_rule["denominator"]]["capacity_mAh_g"]
        entry["retention"] = {"value": val / base * number(re_rule["factor"]) if val is not None and base is not None and base != 0 else None, "capacity_mAh_g": val, "baseline_mAh_g": base, "baseline_raw": re_rule["baseline_raw"], "phase": re_rule["phase"], "factor": number(re_rule["factor"]), "unit": re_rule["unit"]}
        entry["efficiency"] = {"value": numerator / denominator * number(ce_rule["factor"]) if numerator is not None and denominator is not None and denominator != 0 else None, "numerator_mAh_g": numerator, "denominator_mAh_g": denominator, "numerator_phase": ce_rule["numerator"], "denominator_phase": ce_rule["denominator"], "factor": number(ce_rule["factor"]), "unit": ce_rule["unit"]}
        if entry["retention"]["value"] is None:
            issue("retention_undefined", "Missing/zero configured retention baseline or missing numerator; baseline is not replaced")
        if entry["efficiency"]["value"] is None:
            issue("efficiency_undefined", "Missing/zero configured CE denominator or missing numerator")
    for seg in segments:
        del seg["identity"]
    return {
        "parse_status": "partial" if any(i["code"] in ("missing_measurement", "completion_missing") for i in issues) else "ok",
        "case_status": "partial" if issues else "completed",
        "summary": "Computed only observed records under explicit design; no imputation, smoothing, pooling or statistical tests.",
        "figure": None,
        "issues": issues,
        "ignored_keys": list(ignored_keys),
        "missing_cycles": sorted(set(missing_cycles)),
        "audit": {
            "decimal_precision": 50,
            "mass_g": mass_g,
            "mass_source": copy.deepcopy(c["mass"]),
            "columns": copy.deepcopy(cols),
            "rules": {k: copy.deepcopy(c[k]) for k in ("identity", "steps", "stages", "completion", "capacity", "cycles", "retention", "efficiency", "plot")},
            "series": series,
            "cycle_map": [{"raw": raw, "display": display[raw]} for raw in order],
            "target_raw": target_raw,
            "missing_cycles": sorted(set(missing_cycles)),
            "ignored_keys": list(ignored_keys),
            "row_count": len(row_ledger),
            "included_rows": len(all_rows),
            "excluded_rows": len(row_ledger) - len(all_rows),
            "row_decisions": row_ledger,
            "segments": segments,
            "metrics": metrics,
        },
        "verification": {
            "row_conservation": len(all_rows) + sum(r["decision"] != "included" for r in row_ledger) == len(row_ledger),
            "arithmetic": True,
            "renderer_draw": False,
            "svg_structure": False,
            "visual_review": "not_performed",
        },
    }
