"""plot_cycles.py DATA.csv DESIGN_ADAPTER.json OUTPUT_DIR

Reads case inputs and adapter only. Never overwrites files. Output is exactly
figure.svg and result.json when a valid real contract is provided.
"""
from __future__ import annotations

import copy
import json
import math
import os
import sys
import tempfile
import xml.etree.ElementTree as ET
from decimal import Decimal
from pathlib import Path

from _battery import VOLT, Blocked, compute, from_specific, number, validate
from _contract import Context, clean_path, exact_json, need, read_json

COLORS = ("#2a78d6", "#eb6834", "#1aa672")


def fmt(value, digits):
    if value is None:
        return "not available"
    return f"{float(value):.{digits}g}"


def draw(report, cfg, target):
    import matplotlib
    matplotlib.use("Agg", force=True)
    import matplotlib as mpl
    mpl.rcParams.update({"font.family": cfg["plot"]["font_family"], "font.size": 10, "svg.fonttype": "none", "text.usetex": False, "axes.spines.top": False, "axes.spines.right": False, "axes.linewidth": 0.7, "axes.edgecolor": "#969696", "xtick.color": "#454545", "ytick.color": "#454545", "text.color": "#252525", "axes.labelcolor": "#252525", "legend.frameon": False, "figure.facecolor": "white", "axes.facecolor": "white"})
    import matplotlib.pyplot as plt
    from matplotlib.ticker import MaxNLocator

    class InViewLocator(MaxNLocator):
        """Emit only ticks inside the view, not invisible out-of-view tick artists."""
        def tick_values(self, vmin, vmax):
            lo, hi = sorted((vmin, vmax))
            return [x for x in super().tick_values(vmin, vmax) if lo <= x <= hi]

    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.text import Text
    from matplotlib import font_manager
    try:
        font_path = font_manager.findfont(font_manager.FontProperties(family=cfg["plot"]["font_family"]), fallback_to_default=False)
        glyphs = font_manager.get_font(font_path).get_charmap()
    except (ValueError, RuntimeError) as exc:
        raise Blocked("Requested font is unavailable") from exc
    c, audit = cfg, report["audit"]
    panel_list = c["plot"]["panels"]
    width = float(number(c["plot"]["width_mm"]) / Decimal("25.4"))
    fig, axs = plt.subplots(len(panel_list), 1, figsize=(width, 2.5 * len(panel_list) + 0.55), squeeze=False)
    axs = [row[0] for row in axs]
    fmt_digits = c["plot"]["precision"]
    display_map = {x["raw"]: x["display"] for x in audit["cycle_map"]}
    series_colors = {name: COLORS[i] for i, name in enumerate(audit["series"])}
    line_count = 0
    artist_manifest = []
    marker_pairs = (("o", "s"), ("^", "v"), ("D", "d"), ("P", "X"), ("<", ">"), ("h", "p"))
    cycle_markers = {raw: marker_pairs[i] for i, raw in enumerate(audit["target_raw"])}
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
                line, = ax.plot(x, y, linestyle=style, marker=marker, markersize=3, linewidth=1.05, color=series_colors[seg["series"]], label=f"{seg['series']} · {seg['phase']} · cycle {display_map[seg['raw_cycle']]}" + (f" · step {seg['segment']}" if seg['segment'] is not None else ""))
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
                ax.legend(loc="lower left", bbox_to_anchor=(0, 1.015), borderaxespad=0, fontsize=7, ncol=1)
        else:
            for series in audit["series"]:
                entries = [e for e in audit["metrics"] if e["series"] == series]
                xvals = [e["display_cycle"] for e in entries]
                if panel == "capacity":
                    for phase in c["plot"]["capacity_phases"]:
                        spec = c["plot"]["capacity_unit"]
                        vals = [from_specific(e["phases"][phase]["capacity_mAh_g"], spec, audit["mass_g"]) for e in entries]
                        style, marker = (("-", "o") if phase == "charge" else ("--", "s"))
                        label = f"{series} · {phase}"
                        line, = ax.plot(xvals, [float(v) if v is not None else math.nan for v in vals], linestyle=style, marker=marker, markersize=3.4, linewidth=1.1, color=series_colors[series], label=label)
                        line.set_gid("battery-line-" + str(line_count + 1))
                        artist_manifest.append({"svg_id": line.get_gid(), "panel": panel, "series": series, "phase": phase, "raw_cycles": [e["raw_cycle"] for e in entries], "rows": [e["phases"][phase]["rows"] for e in entries]})
                        line_count += 1
                    ax.set_ylabel("Capacity (" + c["plot"]["capacity_unit"] + ")")
                elif panel == "retention":
                    phase = c["retention"]["phase"]
                    vals = [e["retention"]["value"] for e in entries]
                    line, = ax.plot(xvals, [float(v) if v is not None else math.nan for v in vals], marker="o", markersize=3.4, linewidth=1.15, color=series_colors[series], label=series)
                    line.set_gid("battery-line-" + str(line_count + 1))
                    artist_manifest.append({"svg_id": line.get_gid(), "panel": panel, "series": series, "raw_cycles": [e["raw_cycle"] for e in entries], "definition": c[panel]})
                    line_count += 1
                    ax.set_ylabel("Retention of " + phase + " (" + c["retention"]["unit"] + ")")
                elif panel == "efficiency":
                    vals = [e["efficiency"]["value"] for e in entries]
                    line, = ax.plot(xvals, [float(v) if v is not None else math.nan for v in vals], marker="o", markersize=3.4, linewidth=1.15, color=series_colors[series], label=series)
                    line.set_gid("battery-line-" + str(line_count + 1))
                    artist_manifest.append({"svg_id": line.get_gid(), "panel": panel, "series": series, "raw_cycles": [e["raw_cycle"] for e in entries], "definition": c[panel]})
                    line_count += 1
                    ax.set_ylabel("Coulombic efficiency (" + c["efficiency"]["unit"] + ")")
            ax.set_xlabel("Cycle (" + c["cycles"]["counter"]["mode"] + " numbering)")
            if ax.lines:
                ticks = sorted({e["display_cycle"] for e in audit["metrics"]})
                # Tick labels may be sparse; every configured data point stays plotted.
                stride = max(1, math.ceil(len(ticks) / 8))
                ax.set_xticks(sorted(set(ticks[::stride] + [ticks[-1]])))
                ax.legend(loc="lower left", bbox_to_anchor=(0, 1.015), borderaxespad=0, fontsize=7, ncol=1)
        ax.relim()
        ax.autoscale_view()
        ax.yaxis.set_major_locator(InViewLocator(nbins=5))
        if panel == "curves":
            ax.xaxis.set_major_locator(InViewLocator(nbins=5))
        titles = {"curves": "Voltage profiles", "capacity": "Cycle capacity", "retention": c["retention"]["phase"] + " / baseline cycle " + str(display_map[c["retention"]["baseline_raw"]]), "efficiency": c["efficiency"]["numerator"] + " / " + c["efficiency"]["denominator"]}
        ax.set_title(titles[panel], loc="left", fontsize=10, pad=6)
        from matplotlib.ticker import FuncFormatter
        ax.yaxis.set_major_formatter(FuncFormatter(lambda value, _: fmt(value, fmt_digits)))
        if panel == "curves":
            ax.xaxis.set_major_formatter(FuncFormatter(lambda value, _: fmt(value, fmt_digits)))
        ax.grid(axis="y", color="#e8e8e8", linewidth=0.55)
        ax.tick_params(labelsize=8, width=0.6, length=2.5)
    suptitle = fig.suptitle(c["plot"]["title"], x=0.06, ha="left", fontsize=11, y=0.995)
    # Reserve measured space for legends above axes; do not mask observations.
    canvas = FigureCanvasAgg(fig)
    for _ in range(4):
        canvas.draw()
        renderer = canvas.get_renderer()
        for ax in axs:
            legend = ax.get_legend()
            if legend is not None:
                y = 1.015 + legend.get_window_extent(renderer).height / ax.get_window_extent(renderer).height + 0.05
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
            fits = box.x0 >= -1.5 and box.y0 >= -1.5 and box.x1 <= fig.bbox.width + 1.5 and box.y1 <= fig.bbox.height + 1.5
            bounds_ok = bounds_ok and fits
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
    metadata = json.dumps({"source_row_ledger": audit["row_decisions"], "capacity_segments": audit["segments"], "cycle_metrics": audit["metrics"], "rules": audit["rules"], "mass_g": audit["mass_g"], "verification": report["verification"], "source_inventory": audit.get("source_inventory", []), "artist_manifest": artist_manifest, "issues": report["issues"]}, ensure_ascii=False, separators=(",", ":"), default=str, allow_nan=False)
    fig.savefig(target, format="svg", metadata={"Title": c["plot"]["title"], "Description": metadata}, facecolor="white")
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


def run(data_arg, config_arg, output_arg):
    data_path, cfg_path, output = clean_path(data_arg), clean_path(config_arg), clean_path(output_arg)
    cfg = read_json(cfg_path)
    validate(cfg)
    context = Context(cfg, data_path, cfg_path, output)
    # The source case/task/design/resources are immutable snapshots throughout execution.
    report = compute(data_path, cfg)
    report["audit"]["source_inventory"] = copy.deepcopy(context.inventory)
    report["audit"]["resource_bindings"] = copy.deepcopy(context.resources_review)
    report["audit"]["adaptation"] = {"path": cfg_path.name, "sha256": context.adapter_sha256, "design_coverage": copy.deepcopy(cfg["adaptation"]["design_coverage"]), "evidence": copy.deepcopy(cfg["adaptation"]["evidence"])}
    need(context.unchanged(), "At least one input changed while being processed")
    # Render in a private sibling directory; publish neither file until both are valid.
    parent = output.parent
    parent.mkdir(parents=True, exist_ok=True)
    need(not output.exists() or (output.is_dir() and not any(output.iterdir())), "Output directory already contains files; refusing to overwrite")
    stage = Path(tempfile.mkdtemp(prefix=".battery-cycle-", dir=str(parent)))
    try:
        draw(report, cfg, stage / "figure.svg")
        need(context.unchanged(), "At least one input changed during rendering")
        result = context.bind(report)
        need(context.unchanged(), "At least one input changed before publication")
        (stage / "result.json").write_text(exact_json(result, indent=2) + "\n", encoding="utf-8", newline="\n")
        need({p.name for p in stage.iterdir()} == {"figure.svg", "result.json"}, "Unexpected runtime output file")
        # /app/output may already exist as an empty mount. Exclusive creates
        # protect races as well as ordinary existing artifacts.
        made_directory = not output.exists()
        if made_directory:
            output.mkdir()
        created = []
        try:
            for name in ("figure.svg", "result.json"):
                destination = output / name
                with destination.open("xb") as handle:
                    created.append(destination)
                    handle.write((stage / name).read_bytes())
        except Exception:
            for destination in created:
                destination.unlink()
            if made_directory:
                output.rmdir()
            raise
        for item in stage.iterdir():
            item.unlink()
        stage.rmdir()
    except Exception:
        if stage.exists():
            for item in stage.iterdir():
                item.unlink()
            stage.rmdir()
        raise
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
