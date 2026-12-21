"""plot_cycles.py <data.csv> <requirements.json> <output_dir>

Supports both structured battery-cycles/1 adapters and flexible organizer
requirements.json + Chinese/English battery cycler CSVs. Produces editable
figure.svg (plus optional figure.png preview) and result.json safely into new
or existing output directories without modifying source inputs.
"""
from __future__ import annotations

import copy
from decimal import Decimal
import hashlib
import json
import math
import os
from pathlib import Path
import sys
import tempfile
import xml.etree.ElementTree as ET

sys.dont_write_bytecode = True
_PKG_DIR = str(Path(__file__).resolve().parent)
if _PKG_DIR not in sys.path:
    sys.path.insert(0, _PKG_DIR)

from _battery import VOLT, Blocked, compute, from_specific, number, validate
from _contract import Context, clean_path, exact_json, inside, need, read_json, sha
from _flexible import build_standalone_result, is_structured_config, normalize_flexible_config

COLORS = ("#2a78d6", "#eb6834", "#1aa672", "#8e5ea2", "#d4a017", "#c44e52", "#4c72b0", "#64b5cd")
_CJK_FONT_CANDIDATES = (
    "Microsoft YaHei", "SimHei", "Noto Sans CJK SC", "WenQuanYi Micro Hei",
    "PingFang SC", "Source Han Sans SC", "Arial Unicode MS",
)


def fmt(value, digits):
    if value is None:
        return "not available"
    return f"{float(value):.{digits}g}"


def _insert_gap_nans(xvals, yvals, break_gaps: bool):
    """Break plotted lines at missing integer cycles rather than bridging across gaps."""
    if not break_gaps or len(xvals) < 2:
        return list(xvals), list(yvals)
    ox, oy = [xvals[0]], [yvals[0]]
    for x, y in zip(xvals[1:], yvals[1:]):
        if x - ox[-1] > 1:
            ox.append(ox[-1] + 1)
            oy.append(math.nan)
        ox.append(x)
        oy.append(y)
    return ox, oy


def _select_font(font_manager, requested_family: str, sample_texts: list[str], flexible: bool):
    def load_font(family: str):
        path = font_manager.findfont(font_manager.FontProperties(family=family), fallback_to_default=False)
        return family, font_manager.get_font(path).get_charmap()

    try:
        fam, glyphs = load_font(requested_family)
    except (ValueError, RuntimeError) as exc:
        if not flexible:
            raise Blocked("Requested font is unavailable") from exc
        fam, glyphs = load_font("DejaVu Sans")

    needed_chars = {ch for txt in sample_texts for ch in txt if not ch.isspace()}
    if flexible and any(ord(ch) not in glyphs for ch in needed_chars):
        for cand in _CJK_FONT_CANDIDATES:
            try:
                cfam, cglyphs = load_font(cand)
                if all(ord(ch) in cglyphs for ch in needed_chars):
                    return cfam, cglyphs
            except (ValueError, RuntimeError):
                continue
    return fam, glyphs


def draw(report, cfg, target, *, flexible: bool = False, png_target: Path | None = None):
    import matplotlib
    matplotlib.use("Agg", force=True)
    import matplotlib as mpl
    import matplotlib.pyplot as plt
    from matplotlib.ticker import FuncFormatter, MaxNLocator
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.text import Text
    from matplotlib import font_manager

    class InViewLocator(MaxNLocator):
        """Emit only ticks inside the view, not invisible out-of-view tick artists."""
        def tick_values(self, vmin, vmax):
            lo, hi = sorted((vmin, vmax))
            return [x for x in super().tick_values(vmin, vmax) if lo <= x <= hi]

    c, audit = cfg, report["audit"]
    sample_texts = [c["plot"]["title"], *audit["series"]]
    chosen_font, glyphs = _select_font(font_manager, c["plot"]["font_family"], sample_texts, flexible)
    mpl.rcParams.update({
        "font.family": chosen_font, "font.size": 10, "svg.fonttype": "none",
        "text.usetex": False, "axes.spines.top": False, "axes.spines.right": False,
        "axes.linewidth": 0.7, "axes.edgecolor": "#969696", "xtick.color": "#454545",
        "ytick.color": "#454545", "text.color": "#252525", "axes.labelcolor": "#252525",
        "legend.frameon": False, "figure.facecolor": "white", "axes.facecolor": "white",
    })

    panel_list = c["plot"]["panels"]
    width = float(number(c["plot"]["width_mm"]) / Decimal("25.4"))
    n_target_segs = sum(1 for seg in audit["segments"] if seg["raw_cycle"] in audit["target_raw"])
    curve_ncol = 2 if (flexible and n_target_segs > 4 and width >= 4.2) else 1
    extra_legend_h = max(0.0, (math.ceil(max(1, n_target_segs) / curve_ncol) - 3) * 0.17) if "curves" in panel_list else 0.0
    fig_height = 2.5 * len(panel_list) + 0.55 + extra_legend_h
    fig, axs = plt.subplots(len(panel_list), 1, figsize=(width, fig_height), squeeze=False)
    axs = [row[0] for row in axs]

    fmt_digits = c["plot"]["precision"]
    display_map = {x["raw"]: x["display"] for x in audit["cycle_map"]}
    series_colors = {name: COLORS[i % len(COLORS)] for i, name in enumerate(audit["series"])}
    line_count = 0
    artist_manifest = []
    marker_pairs = (("o", "s"), ("^", "v"), ("D", "d"), ("P", "X"), ("<", ">"), ("h", "p"))
    cycle_markers = {raw: marker_pairs[i % len(marker_pairs)] for i, raw in enumerate(audit["target_raw"])}
    break_gaps = c["cycles"]["counter"]["mode"] != "ordinal"
    missing_cycles = audit.get("missing_cycles", [])

    for ax, panel in zip(axs, panel_list):
        if panel == "curves":
            for seg in audit["segments"]:
                if seg["raw_cycle"] not in audit["target_raw"]:
                    continue
                x, y = [], []
                for p in seg["points"]:
                    q, v = p["q_mAh_g"], p["voltage_V"]
                    x.append(float(from_specific(q, c["plot"]["curve_capacity_unit"], audit["mass_g"])) if q is not None else math.nan)
                    y.append(float(v) if v is not None else math.nan)
                if not any(math.isfinite(a) and math.isfinite(b) for a, b in zip(x, y)):
                    continue
                style = "-" if seg["phase"] == "charge" else "--"
                marker = cycle_markers[seg["raw_cycle"]][0 if seg["phase"] == "charge" else 1]
                gid = "battery-line-" + str(line_count + 1)
                if flexible and len(audit["series"]) == 1:
                    lbl = f"Cycle {display_map[seg['raw_cycle']]} · {seg['phase']}"
                else:
                    lbl = f"{seg['series']} · {seg['phase']} · cycle {display_map[seg['raw_cycle']]}" + (f" · step {seg['segment']}" if seg["segment"] is not None else "")
                line, = ax.plot(x, y, linestyle=style, marker=marker, markersize=3, linewidth=1.05, color=series_colors[seg["series"]], label=lbl)
                line.set_gid(gid)
                artist_manifest.append({"svg_id": gid, "panel": panel, "series": seg["series"], "raw_cycle": seg["raw_cycle"], "display_cycle": display_map[seg["raw_cycle"]], "phase": seg["phase"], "segment": seg["segment"], "rows": [p["row"] for p in seg["points"]]})
                line_count += 1
            unit = c["plot"]["curve_capacity_unit"]
            ax.set_xlabel("Specific capacity (" + unit + ")")
            ax.set_ylabel("Voltage (" + c["plot"]["voltage_unit"] + ")")
            if c["plot"]["voltage_unit"] != "V":
                factor = float(VOLT[c["plot"]["voltage_unit"]])
                for line in ax.lines:
                    line.set_ydata([v / factor if math.isfinite(v) else v for v in line.get_ydata()])
            if ax.lines:
                ax.legend(loc="lower left", bbox_to_anchor=(0, 1.015), borderaxespad=0, fontsize=7, ncol=curve_ncol)
        else:
            for series in audit["series"]:
                entries = [e for e in audit["metrics"] if e["series"] == series]
                raw_xvals = [e["display_cycle"] for e in entries]
                if panel == "capacity":
                    for phase in c["plot"]["capacity_phases"]:
                        spec = c["plot"]["capacity_unit"]
                        vals = [from_specific(e["phases"][phase]["capacity_mAh_g"], spec, audit["mass_g"]) for e in entries]
                        y_raw = [float(v) if v is not None else math.nan for v in vals]
                        px, py = _insert_gap_nans(raw_xvals, y_raw, break_gaps)
                        style, marker = (("-", "o") if phase == "charge" else ("--", "s"))
                        label = f"{series} · {phase}"
                        line, = ax.plot(px, py, linestyle=style, marker=marker, markersize=3.4, linewidth=1.1, color=series_colors[series], label=label)
                        line.set_gid("battery-line-" + str(line_count + 1))
                        artist_manifest.append({"svg_id": line.get_gid(), "panel": panel, "series": series, "phase": phase, "raw_cycles": [e["raw_cycle"] for e in entries], "rows": [e["phases"][phase]["rows"] for e in entries]})
                        line_count += 1
                    ax.set_ylabel("Capacity (" + c["plot"]["capacity_unit"] + ")")
                elif panel == "retention":
                    phase = c["retention"]["phase"]
                    y_raw = [float(e["retention"]["value"]) if e["retention"]["value"] is not None else math.nan for e in entries]
                    px, py = _insert_gap_nans(raw_xvals, y_raw, break_gaps)
                    line, = ax.plot(px, py, marker="o", markersize=3.4, linewidth=1.15, color=series_colors[series], label=series)
                    line.set_gid("battery-line-" + str(line_count + 1))
                    artist_manifest.append({"svg_id": line.get_gid(), "panel": panel, "series": series, "raw_cycles": [e["raw_cycle"] for e in entries], "definition": c[panel]})
                    line_count += 1
                    ax.set_ylabel("Retention of " + phase + " (" + c["retention"]["unit"] + ")")
                elif panel == "efficiency":
                    y_raw = [float(e["efficiency"]["value"]) if e["efficiency"]["value"] is not None else math.nan for e in entries]
                    px, py = _insert_gap_nans(raw_xvals, y_raw, break_gaps)
                    line, = ax.plot(px, py, marker="o", markersize=3.4, linewidth=1.15, color=series_colors[series], label=series)
                    line.set_gid("battery-line-" + str(line_count + 1))
                    artist_manifest.append({"svg_id": line.get_gid(), "panel": panel, "series": series, "raw_cycles": [e["raw_cycle"] for e in entries], "definition": c[panel]})
                    line_count += 1
                    ax.set_ylabel("Coulombic efficiency (" + c["efficiency"]["unit"] + ")")
            ax.set_xlabel("Cycle (" + c["cycles"]["counter"]["mode"] + " numbering)")
            if ax.lines:
                ticks = sorted({e["display_cycle"] for e in audit["metrics"]})
                stride = max(1, math.ceil(len(ticks) / 8))
                ax.set_xticks(sorted(set(ticks[::stride] + [ticks[-1]])))
                ax.legend(loc="lower left", bbox_to_anchor=(0, 1.015), borderaxespad=0, fontsize=7, ncol=1)
        ax.relim()
        ax.autoscale_view()
        ax.yaxis.set_major_locator(InViewLocator(nbins=5))
        if panel == "curves":
            ax.xaxis.set_major_locator(InViewLocator(nbins=5))
        base_disp = display_map.get(c["retention"]["baseline_raw"], c["retention"]["baseline_raw"])
        gap_note = f" (missing cycle omitted: {len(missing_cycles)})" if (flexible and missing_cycles and panel == "capacity") else ""
        titles = {
            "curves": "Voltage profiles",
            "capacity": "Cycle capacity" + gap_note,
            "retention": c["retention"]["phase"] + " / baseline cycle " + str(base_disp),
            "efficiency": c["efficiency"]["numerator"] + " / " + c["efficiency"]["denominator"],
        }
        ax.set_title(titles[panel], loc="left", fontsize=10, pad=6)
        ax.yaxis.set_major_formatter(FuncFormatter(lambda value, _: fmt(value, fmt_digits)))
        if panel == "curves":
            ax.xaxis.set_major_formatter(FuncFormatter(lambda value, _: fmt(value, fmt_digits)))
        ax.grid(axis="y", color="#e8e8e8", linewidth=0.55)
        ax.tick_params(labelsize=8, width=0.6, length=2.5)

    fig.suptitle(c["plot"]["title"], x=0.06, ha="left", fontsize=11, y=0.995)
    canvas = FigureCanvasAgg(fig)
    for _ in range(4):
        canvas.draw()
        renderer = canvas.get_renderer()
        for ax in axs:
            legend = ax.get_legend()
            if legend is not None:
                ax_h = max(1.0, ax.get_window_extent(renderer).height)
                y = 1.015 + legend.get_window_extent(renderer).height / ax_h + 0.05
                ax.set_title(ax._left_title.get_text(), loc="left", fontsize=10, y=y, pad=6)
        fig.tight_layout(rect=(0.02, 0.01, 0.98, 0.965), h_pad=1.15)
    for item in fig.findobj(match=Text):
        item.set_parse_math(False)
        unsupported = [ch for ch in item.get_text() if not ch.isspace() and ord(ch) not in glyphs]
        need(not unsupported, "Requested font lacks required glyph(s): " + repr(sorted(set(unsupported))))
    canvas = FigureCanvasAgg(fig)
    canvas.draw()
    renderer = canvas.get_renderer()
    bounds_ok = True
    bounds_fail = []
    for item in fig.findobj(match=Text):
        if item.get_visible() and item.get_text():
            box = item.get_window_extent(renderer=renderer)
            if box.width == 0 or box.height == 0:
                continue
            fits = bool(box.x0 >= -1.5 and box.y0 >= -1.5 and box.x1 <= fig.bbox.width + 1.5 and box.y1 <= fig.bbox.height + 1.5)
            bounds_ok = bool(bounds_ok and fits)
            if not fits:
                bounds_fail.append((item.get_text(), tuple(round(float(x), 1) for x in box.extents)))
    need(bounds_ok, "At least one axis/title label exceeds figure canvas: " + repr(bounds_fail[:8]))
    for ax in axs:
        legend = ax.get_legend()
        if legend is not None:
            lb = legend.get_window_extent(renderer)
            ab = ax.get_window_extent(renderer)
            tb = ax._left_title.get_window_extent(renderer)
            need(lb.y0 >= ab.y1 - 1.5 and lb.y1 <= tb.y0 + 1.5, "Legend overlaps a data region or panel title")
    finite_points = sum(sum(math.isfinite(float(x)) and math.isfinite(float(y)) for x, y in zip(ln.get_xdata(), ln.get_ydata())) for ax in axs for ln in ax.lines)
    need(finite_points > 0, "No finite observed values are available for any requested panel")
    report["verification"].update({"renderer_draw": True, "label_bounds": bounds_ok, "legend_clearance": True, "line_count": line_count, "finite_points": finite_points, "visual_review": "not_performed_by_script"})
    report["figure"] = {"file": "figure.svg", "width_mm": number(c["plot"]["width_mm"]), "panels": list(panel_list), "capacity_unit": c["plot"]["capacity_unit"], "curve_capacity_unit": c["plot"]["curve_capacity_unit"], "voltage_unit": c["plot"]["voltage_unit"], "data_series": list(audit["series"]), "target_raw_cycles": list(audit["target_raw"]), "line_count": line_count}
    metadata = json.dumps({
        "source_row_ledger": audit["row_decisions"], "capacity_segments": audit["segments"],
        "cycle_metrics": audit["metrics"], "rules": audit["rules"], "mass_g": audit["mass_g"],
        "missing_cycles": missing_cycles, "ignored_keys": report.get("ignored_keys", []),
        "verification": report["verification"], "source_inventory": audit.get("source_inventory", []),
        "artist_manifest": artist_manifest, "issues": report["issues"],
    }, ensure_ascii=False, separators=(",", ":"), default=str, allow_nan=False)
    fig.savefig(target, format="svg", metadata={"Title": c["plot"]["title"], "Description": metadata}, facecolor="white")
    if png_target is not None:
        fig.savefig(png_target, format="png", dpi=150, facecolor="white")
    plt.close(fig)

    tree = ET.parse(target)
    root = tree.getroot()
    need(root.tag.endswith("svg"), "Exported figure is not an SVG document")
    identifiers = [node.attrib["id"] for node in root.iter() if "id" in node.attrib]
    need(len(identifiers) == len(set(identifiers)), "SVG IDs collide")
    width_pt = float(root.attrib["width"].removesuffix("pt"))
    need(abs(width_pt / 72 * 25.4 - float(number(c["plot"]["width_mm"]))) < 0.01, "SVG physical width changed")
    groups = set(identifiers)
    needed_ids = {ln.get_gid() for ax in axs for ln in ax.lines if ln.get_gid()}
    need(needed_ids <= groups, "SVG does not preserve all ledger-to-curve IDs")
    need({m["svg_id"] for m in artist_manifest} == needed_ids, "Artist manifest does not cover every plotted series")
    for node in root.iter():
        need(not node.tag.lower().endswith("script"), "SVG contains executable script")
        for key, value in node.attrib.items():
            if key.rsplit("}", 1)[-1] == "href":
                need(value.startswith("#"), "SVG has a non-local link")
    all_text = " ".join(node.text or "" for node in root.iter())
    need("source_row_ledger" in all_text, "SVG source-data metadata is missing")
    report["verification"].update({"svg_structure": True, "svg_curve_ids": len(needed_ids), "source_metadata": True, "visual_review": "not_performed_by_script"})


def _atomic_publish(stage: Path, output: Path, names: tuple[str, ...]) -> None:
    """Atomically publish target artifacts into new or existing output directory."""
    output.mkdir(parents=True, exist_ok=True)
    need(output.is_dir(), "Output path exists and is not a directory")
    for name in names:
        dest = output / name
        need(not dest.is_symlink(), f"Refusing to overwrite symlink: {name}")
        need(not (dest.exists() and dest.is_dir()), f"Target path is a directory: {name}")
        raw = (stage / name).read_bytes()
        fd, tmp_name = tempfile.mkstemp(prefix=".bat-out-", dir=str(output))
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(raw)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(tmp_name, dest)
        finally:
            if os.path.exists(tmp_name):
                os.unlink(tmp_name)


def run(data_arg, config_arg, output_arg):
    data_path, cfg_path, output = clean_path(data_arg), clean_path(config_arg), clean_path(output_arg)
    need(data_path.is_file(), "CSV data file does not exist")
    need(cfg_path.is_file(), "Requirements JSON file does not exist")
    package_dir = Path(__file__).resolve().parent
    need(not inside(output, package_dir), "Output directory cannot be inside the Skill package")
    need(not output.exists() or output.is_dir(), "Output path exists and is not a directory")

    raw_req = read_json(cfg_path)
    structured = is_structured_config(raw_req) and all(k in raw_req for k in ("runtime", "contract", "adaptation"))
    flexible = not structured

    if structured:
        cfg = raw_req
        validate(cfg)
        context = Context(cfg, data_path, cfg_path, output)
        report = compute(data_path, cfg, flexible=False)
        report["audit"]["source_inventory"] = copy.deepcopy(context.inventory)
        report["audit"]["resource_bindings"] = copy.deepcopy(context.resources_review)
        report["audit"]["adaptation"] = {
            "path": cfg_path.name,
            "sha256": context.adapter_sha256,
            "design_coverage": copy.deepcopy(cfg["adaptation"]["design_coverage"]),
            "evidence": copy.deepcopy(cfg["adaptation"]["evidence"]),
        }
        need(context.unchanged(), "At least one input changed while being processed")
        png_enabled = bool(cfg.get("plot", {}).get("png_preview", False))
    else:
        need(not inside(data_path, output) and not inside(cfg_path, output),
             "Output directory cannot contain the input CSV or requirements.json")
        csv_sha_before = sha(data_path)
        req_sha_before = sha(cfg_path)
        cfg = raw_req if is_structured_config(raw_req) else normalize_flexible_config(raw_req, data_path)
        report = compute(data_path, cfg, flexible=True)
        report["audit"]["source_inventory"] = [
            {"file": data_path.name, "bytes": data_path.stat().st_size, "sha256": csv_sha_before, "role": "csv"},
            {"file": cfg_path.name, "bytes": cfg_path.stat().st_size, "sha256": req_sha_before, "role": "requirements"},
        ]
        context = None
        png_enabled = bool(cfg.get("plot", {}).get("png_preview", False))

    parent = output.parent
    parent.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix=".battery-cycle-", dir=str(parent)))
    try:
        png_stage = (stage / "figure.png") if png_enabled else None
        draw(report, cfg, stage / "figure.svg", flexible=flexible, png_target=png_stage)
        if context is not None:
            need(context.unchanged(), "At least one input changed during rendering")
            result = context.bind(report)
            need(context.unchanged(), "At least one input changed before publication")
        else:
            need(sha(data_path) == csv_sha_before and sha(cfg_path) == req_sha_before,
                 "At least one input changed during processing")
            result = build_standalone_result(report, cfg, data_path, cfg_path, png_written=png_enabled)

        (stage / "result.json").write_text(exact_json(result, indent=2) + "\n", encoding="utf-8", newline="\n")
        expected_names = ("figure.svg", "result.json", "figure.png") if png_enabled else ("figure.svg", "result.json")
        need({p.name for p in stage.iterdir()} == set(expected_names), "Unexpected runtime output file")
        _atomic_publish(stage, output, expected_names)
    finally:
        if stage.exists():
            for item in stage.iterdir():
                item.unlink()
            stage.rmdir()
    return 0


def main(argv):
    if len(argv) != 4:
        print("Usage: plot_cycles.py <data.csv> <requirements.json> <output_dir>", file=sys.stderr)
        return 2
    try:
        return run(argv[1], argv[2], argv[3])
    except Blocked as exc:
        print("BLOCKED: " + str(exc), file=sys.stderr)
        return 3
    except Exception as exc:
        print("BLOCKED: internal renderer/IO failure: " + type(exc).__name__ + ": " + str(exc), file=sys.stderr)
        return 4


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
