#!/usr/bin/env python3
"""Stage 6: Multi-Format Knowledge Graph Exporter & Harbor Output Contract Publisher.

Exports into --output-dir (default /app/output):
  - knowledge_graph.json
  - nodes.csv & edges.csv
  - knowledge_graph.graphml (valid GraphML XML)
  - knowledge_graph.mmd (Mermaid diagram)
  - query_results.json & query_results.md (if executed)
  - kg_report.md (comprehensive evidence-grounded report)
  - kg_preview.png (rendered diagram preview via matplotlib when available)
  - result.json (strictly preserving ALL output_contract fields + case_id + honest status/sources/uncertainty/change_records)
"""

import sys

sys.dont_write_bytecode = True

import argparse
import csv
import io
import math
import re
import shutil
import xml.etree.ElementTree as ET
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from common import (
    DEFAULT_INPUT_DIR,
    DEFAULT_OUTPUT_DIR,
    DEFAULT_WORK_DIR,
    auto_populate_output_contract,
    discover_requested_output_filenames,
    read_json,
    read_text_utf8,
    utc_now_iso,
    write_json,
    write_text_utf8,
)


def _join_refs(obj: Dict[str, Any]) -> Tuple[str, str, str, str]:
    refs = [r for r in (obj.get("evidence_refs") or []) if isinstance(r, dict)]
    sids = "; ".join(sorted({str(r.get("source_id") or "") for r in refs if r.get("source_id")}))
    pids = "; ".join(f"{r.get('source_id')}:{r.get('paragraph_id')}" for r in refs if r.get("paragraph_id"))
    ltypes = "; ".join(sorted({str(r.get("location_type") or "") for r in refs if r.get("location_type")}))
    quotes = " | ".join(str(r.get("evidence_quote") or "") for r in refs if r.get("evidence_quote"))
    return sids, pids, ltypes, quotes


def _export_csvs(kg: Dict[str, Any], output_dir: Path) -> Tuple[Path, Path]:
    nodes_path = output_dir / "nodes.csv"
    edges_path = output_dir / "edges.csv"

    nbuf = io.StringIO()
    nwriter = csv.writer(nbuf, lineterminator="\n")
    nwriter.writerow([
        "node_id", "canonical_name", "entity_type", "aliases", "attribution",
        "cross_paper", "source_ids", "paragraph_ids", "location_types",
        "evidence_quotes", "experimental_condition", "notes",
    ])
    for n in kg.get("nodes", []):
        if not isinstance(n, dict):
            continue
        sids, pids, ltypes, quotes = _join_refs(n)
        nwriter.writerow([
            n.get("node_id", ""),
            n.get("canonical_name", ""),
            n.get("entity_type", ""),
            "; ".join(str(a) for a in (n.get("aliases") or [])),
            n.get("attribution", ""),
            bool(n.get("cross_paper", False)),
            sids,
            pids,
            ltypes,
            quotes,
            n.get("experimental_condition") or n.get("sample_spec") or "",
            n.get("notes", ""),
        ])
    write_text_utf8(nodes_path, nbuf.getvalue())

    ebuf = io.StringIO()
    ewriter = csv.writer(ebuf, lineterminator="\n")
    ewriter.writerow([
        "edge_id", "source_node_id", "relation_type", "target_node_id",
        "conditions", "quantitative_value", "sample_size", "statistical_significance",
        "direction_or_aspect", "temporal_or_scope_qualifier",
        "attribution", "evidence_strength",
        "cross_paper", "source_ids", "paragraph_ids", "location_types",
        "evidence_quotes", "notes",
    ])
    for e in kg.get("edges", []):
        if not isinstance(e, dict):
            continue
        sids, pids, ltypes, quotes = _join_refs(e)
        ewriter.writerow([
            e.get("edge_id", ""),
            e.get("source_node_id", ""),
            e.get("relation_type", ""),
            e.get("target_node_id", ""),
            e.get("conditions", ""),
            "" if e.get("quantitative_value") is None else str(e.get("quantitative_value")),
            "" if e.get("sample_size") is None else str(e.get("sample_size")),
            "" if e.get("statistical_significance") is None else str(e.get("statistical_significance")),
            "" if e.get("direction_or_aspect") is None else str(e.get("direction_or_aspect")),
            "" if e.get("temporal_or_scope_qualifier") is None else str(e.get("temporal_or_scope_qualifier")),
            e.get("attribution", ""),
            e.get("evidence_strength", ""),
            bool(e.get("cross_paper", False)),
            sids,
            pids,
            ltypes,
            quotes,
            e.get("notes", ""),
        ])
    write_text_utf8(edges_path, ebuf.getvalue())
    return nodes_path, edges_path


def _export_graphml(kg: Dict[str, Any], output_dir: Path) -> Path:
    """Export standards-compliant GraphML XML (flattened homogeneous keys for Cytoscape/Gephi) and self-validate XML parseability."""
    ns = "http://graphml.graphdrawing.org/xmlns"
    ET.register_namespace("", ns)
    root = ET.Element(f"{{{ns}}}graphml")

    node_keys = [
        ("n_name", "canonical_name", "string"),
        ("n_type", "entity_type", "string"),
        ("n_aliases", "aliases", "string"),
        ("n_attr", "attribution", "string"),
        ("n_scope", "scope_level", "string"),
        ("n_cond", "experimental_condition", "string"),
        ("n_cross", "cross_paper", "boolean"),
        ("n_sources", "source_ids", "string"),
        ("n_paras", "paragraph_ids", "string"),
        ("n_quotes", "evidence_quotes", "string"),
    ]
    edge_keys = [
        ("e_rel", "relation_type", "string"),
        ("e_cond", "conditions", "string"),
        ("e_val", "quantitative_value", "string"),
        ("e_n", "sample_size", "string"),
        ("e_stat", "statistical_significance", "string"),
        ("e_dir", "direction_or_aspect", "string"),
        ("e_temp", "temporal_or_scope_qualifier", "string"),
        ("e_attr", "attribution", "string"),
        ("e_str", "evidence_strength", "string"),
        ("e_sources", "source_ids", "string"),
        ("e_paras", "paragraph_ids", "string"),
        ("e_quotes", "evidence_quotes", "string"),
    ]
    for kid, kname, ktype in node_keys:
        ET.SubElement(root, f"{{{ns}}}key", {"id": kid, "for": "node", "attr.name": kname, "attr.type": ktype})
    for kid, kname, ktype in edge_keys:
        ET.SubElement(root, f"{{{ns}}}key", {"id": kid, "for": "edge", "attr.name": kname, "attr.type": ktype})

    graph_el = ET.SubElement(root, f"{{{ns}}}graph", {"id": "literature_kg", "edgedefault": "directed"})

    valid_nids = set()
    for n in kg.get("nodes", []):
        if not isinstance(n, dict) or not n.get("node_id"):
            continue
        nid = str(n["node_id"])
        valid_nids.add(nid)
        sids, pids, _, quotes = _join_refs(n)
        nel = ET.SubElement(graph_el, f"{{{ns}}}node", {"id": nid})
        vals = {
            "n_name": str(n.get("canonical_name", "")),
            "n_type": str(n.get("entity_type", "")),
            "n_aliases": "; ".join(str(a) for a in (n.get("aliases") or [])),
            "n_attr": str(n.get("attribution", "")),
            "n_scope": str(n.get("scope_level") or ""),
            "n_cond": str(n.get("experimental_condition") or n.get("sample_spec") or ""),
            "n_cross": "true" if n.get("cross_paper") else "false",
            "n_sources": sids,
            "n_paras": pids,
            "n_quotes": quotes,
        }
        for kid, val in vals.items():
            d = ET.SubElement(nel, f"{{{ns}}}data", {"key": kid})
            d.text = val

    for e in kg.get("edges", []):
        if not isinstance(e, dict) or not e.get("edge_id"):
            continue
        src = str(e.get("source_node_id") or "")
        tgt = str(e.get("target_node_id") or "")
        if src not in valid_nids or tgt not in valid_nids:
            continue
        sids, pids, _, quotes = _join_refs(e)
        eel = ET.SubElement(graph_el, f"{{{ns}}}edge", {"id": str(e["edge_id"]), "source": src, "target": tgt})
        vals = {
            "e_rel": str(e.get("relation_type", "")),
            "e_cond": str(e.get("conditions") or ""),
            "e_val": "" if e.get("quantitative_value") is None else str(e.get("quantitative_value")),
            "e_n": "" if e.get("sample_size") is None else str(e.get("sample_size")),
            "e_stat": "" if e.get("statistical_significance") is None else str(e.get("statistical_significance")),
            "e_dir": "" if e.get("direction_or_aspect") is None else str(e.get("direction_or_aspect")),
            "e_temp": "" if e.get("temporal_or_scope_qualifier") is None else str(e.get("temporal_or_scope_qualifier")),
            "e_attr": str(e.get("attribution", "")),
            "e_str": str(e.get("evidence_strength", "")),
            "e_sources": sids,
            "e_paras": pids,
            "e_quotes": quotes,
        }
        for kid, val in vals.items():
            d = ET.SubElement(eel, f"{{{ns}}}data", {"key": kid})
            d.text = val

    ET.indent(root, space="  ")
    xml_bytes = ET.tostring(root, encoding="utf-8", xml_declaration=True)
    xml_text = xml_bytes.decode("utf-8") + "\n"
    # Self-verify XML well-formedness
    ET.fromstring(xml_text)

    out_path = output_dir / "knowledge_graph.graphml"
    write_text_utf8(out_path, xml_text)
    return out_path


def _mmd_safe_id(nid: str) -> str:
    return re.sub(r"[^A-Za-z0-9_]", "_", nid)


def _mmd_safe_label(text: str, max_len: int = 44) -> str:
    s = str(text or "").replace('"', "'").replace("\n", " ").strip()
    if len(s) > max_len:
        s = s[: max_len - 3] + "..."
    return s


def _export_mermaid(kg: Dict[str, Any], output_dir: Path) -> Path:
    lines: List[str] = ["flowchart LR"]
    grouped: Dict[str, List[Dict[str, Any]]] = defaultdict(list)

    for n in kg.get("nodes", []):
        if not isinstance(n, dict) or not n.get("node_id"):
            continue
        refs = [r for r in (n.get("evidence_refs") or []) if isinstance(r, dict)]
        sids = sorted({str(r.get("source_id")) for r in refs if r.get("source_id")})
        if len(sids) >= 2 or n.get("cross_paper"):
            grouped["cross_paper_aligned"].append(n)
        elif sids:
            grouped[sids[0]].append(n)
        else:
            grouped["unassigned"].append(n)

    for grp, gnodes in grouped.items():
        title = "Cross-Paper Aligned Canonical Concepts" if grp == "cross_paper_aligned" else f"Paper: {grp}"
        lines.append(f'  subgraph {_mmd_safe_id("sg_" + grp)}["{_mmd_safe_label(title, 55)}"]')
        for n in gnodes:
            mid = _mmd_safe_id(str(n["node_id"]))
            lbl = _mmd_safe_label(f"{n.get('canonical_name')} ({n.get('entity_type')})")
            lines.append(f'    {mid}["{lbl}"]')
        lines.append("  end")

    valid_nids = {str(n["node_id"]) for n in kg.get("nodes", []) if isinstance(n, dict) and n.get("node_id")}
    for e in kg.get("edges", []):
        if not isinstance(e, dict):
            continue
        src = str(e.get("source_node_id") or "")
        tgt = str(e.get("target_node_id") or "")
        if src not in valid_nids or tgt not in valid_nids:
            continue
        rel = _mmd_safe_label(str(e.get("relation_type") or ""), 28)
        qval = e.get("quantitative_value")
        lbl = f"{rel}: {_mmd_safe_label(str(qval), 20)}" if qval is not None and str(qval).strip() else rel
        arrow = "-->" if e.get("relation_type") != "contradicts" else "-.->"
        lines.append(f'  {_mmd_safe_id(src)} {arrow}|"{lbl}"| {_mmd_safe_id(tgt)}')

    for nmd in kg.get("non_merge_decisions", []):
        pair = [p for p in (nmd.get("node_ids") or []) if p in valid_nids]
        if len(pair) >= 2:
            lines.append(f'  {_mmd_safe_id(pair[0])} -. "NON-MERGE: {_mmd_safe_label(nmd.get("reason_code", ""), 26)}" .- {_mmd_safe_id(pair[1])}')

    out_path = output_dir / "knowledge_graph.mmd"
    write_text_utf8(out_path, "\n".join(lines) + "\n")
    return out_path


def _configure_cjk_matplotlib_fonts(plt: Any) -> List[str]:
    """Detect installed CJK fonts dynamically so Chinese/Japanese/Korean labels never render as tofu blocks."""
    preferred = [
        "Microsoft YaHei",
        "SimHei",
        "Noto Sans CJK SC",
        "Noto Sans SC",
        "WenQuanYi Micro Hei",
        "WenQuanYi Zen Hei",
        "PingFang SC",
        "Source Han Sans SC",
        "Hiragino Sans GB",
        "STHeiti",
        "Arial Unicode MS",
        "DejaVu Sans",
    ]
    selected: List[str] = []
    try:
        from matplotlib import font_manager  # type: ignore

        installed = {f.name for f in font_manager.fontManager.ttflist}
        for name in preferred:
            if name in installed and name not in selected:
                selected.append(name)
        if not any(n != "DejaVu Sans" for n in selected):
            # Secondary fuzzy check for any CJK / Hei / Song / Gothic / Noto font family
            for fname in sorted(installed):
                fl = fname.lower()
                if any(tok in fl for tok in ("cjk", "yahei", "simhei", "simsun", "wenquanyi", "han sans", "pingfang", "heiti")):
                    selected.insert(0, fname)
                    break
    except Exception:
        pass
    if "DejaVu Sans" not in selected:
        selected.append("DejaVu Sans")
    plt.rcParams["font.family"] = "sans-serif"
    plt.rcParams["font.sans-serif"] = selected + list(plt.rcParams.get("font.sans-serif", []))
    plt.rcParams["axes.unicode_minus"] = False
    return selected


def _export_preview_png(kg: Dict[str, Any], output_dir: Path) -> Optional[Path]:
    """Render a CJK-safe, publication-grade layered PNG diagram preview using pure matplotlib (no networkx)."""
    try:
        import matplotlib  # type: ignore

        matplotlib.use("Agg")
        import matplotlib.lines as mlines  # type: ignore
        import matplotlib.patches as mpatches  # type: ignore
        import matplotlib.pyplot as plt  # type: ignore
    except Exception:
        return None

    nodes = [n for n in kg.get("nodes", []) if isinstance(n, dict) and n.get("node_id")]
    edges = [e for e in kg.get("edges", []) if isinstance(e, dict) and e.get("edge_id")]
    if not nodes:
        return None

    _configure_cjk_matplotlib_fonts(plt)

    papers = [str(p.get("source_id")) for p in kg.get("papers", []) if isinstance(p, dict) and p.get("source_id")]
    p1 = papers[0] if len(papers) >= 1 else None
    p2 = papers[1] if len(papers) >= 2 else None

    # Partition nodes into 3 clean horizontal provenance zones: Primary (left), Cross-paper (center), Secondary/Other (right)
    left_nodes: List[Dict[str, Any]] = []
    center_nodes: List[Dict[str, Any]] = []
    right_nodes: List[Dict[str, Any]] = []
    node_zone: Dict[str, str] = {}

    for n in nodes:
        nid = str(n["node_id"])
        sids = sorted({str(r.get("source_id")) for r in (n.get("evidence_refs") or []) if isinstance(r, dict) and r.get("source_id")})
        if len(sids) >= 2 or n.get("cross_paper"):
            center_nodes.append(n)
            node_zone[nid] = "cross"
        elif p1 and sids == [p1]:
            left_nodes.append(n)
            node_zone[nid] = "primary"
        else:
            right_nodes.append(n)
            node_zone[nid] = "secondary"

    max_col = max(len(left_nodes), len(center_nodes), len(right_nodes), 1)
    fig_h = max(6.8, min(16.0, max_col * 1.18 + 2.6))
    fig_w = 15.5

    pos: Dict[str, Tuple[float, float]] = {}

    def place_column(col_nodes: List[Dict[str, Any]], x_base: float, jitter: float = 0.055) -> None:
        count = len(col_nodes)
        if count == 0:
            return
        for i, n in enumerate(col_nodes):
            y = 0.96 - (i + 0.5) * (0.92 / count)
            x_off = jitter if (count > 5 and i % 2 == 1) else (-jitter if (count > 5 and i % 2 == 0) else 0.0)
            pos[str(n["node_id"])] = (x_base + x_off, y)

    place_column(left_nodes, 0.16, 0.055)
    place_column(center_nodes, 0.50, 0.045)
    place_column(right_nodes, 0.84, 0.055)

    # Accessible Nature/Okabe-Ito-inspired palette by entity_type
    type_colors = {
        "Researcher": "#6d28d9",
        "Material": "#0284c7",
        "Method": "#059669",
        "Task": "#d97706",
        "Dataset_Cohort": "#be185d",
        "Metric": "#0f766e",
        "Condition": "#475569",
        "Finding_Claim": "#dc2626",
    }
    zone_border = {
        "primary": ("#0369a1", 1.4, "round,pad=0.38"),
        "cross": ("#047857", 2.5, "round4,pad=0.42"),
        "secondary": ("#c2410c", 1.4, "round,pad=0.38"),
    }

    fig, ax = plt.subplots(figsize=(fig_w, fig_h), dpi=180)
    ax.set_xlim(0.0, 1.0)
    ax.set_ylim(-0.12, 1.12)
    ax.axis("off")

    # Background provenance column bands
    ax.axvspan(0.015, 0.315, color="#f0f9ff", alpha=0.72, zorder=0)
    ax.axvspan(0.345, 0.655, color="#ecfdf5", alpha=0.72, zorder=0)
    ax.axvspan(0.685, 0.985, color="#fff7ed", alpha=0.72, zorder=0)

    ax.text(0.165, 1.055, f"Primary Paper ({p1 or 'paper_1'})", ha="center", va="center", fontsize=10.5, fontweight="bold", color="#0369a1")
    ax.text(0.500, 1.055, "Cross-Paper Aligned Canonical Concepts", ha="center", va="center", fontsize=10.5, fontweight="bold", color="#047857")
    ax.text(0.835, 1.055, f"Secondary / Added Paper ({p2 or 'paper_2+'})", ha="center", va="center", fontsize=10.5, fontweight="bold", color="#c2410c")

    # Draw curved non-overlapping edges with Bezier midpoint label staggering
    pair_seen: Dict[Tuple[str, str], int] = defaultdict(int)
    for e in edges:
        src = str(e.get("source_node_id") or "")
        tgt = str(e.get("target_node_id") or "")
        if src not in pos or tgt not in pos:
            continue
        x1, y1 = pos[src]
        x2, y2 = pos[tgt]
        pair_key = tuple(sorted([src, tgt]))
        mult_idx = pair_seen[pair_key]
        pair_seen[pair_key] += 1

        is_contra = e.get("relation_type") == "contradicts"
        is_spec = e.get("attribution") == "speculative_hypothesis"
        col = "#dc2626" if is_contra else ("#9333ea" if is_spec else "#334155")
        ls = "--" if is_contra else (":" if is_spec else "-")

        same_col = abs(x1 - x2) < 0.12
        base_rad = 0.20 if same_col else 0.09
        sign = 1.0 if (mult_idx % 2 == 0) else -1.0
        rad = sign * (base_rad + 0.08 * (mult_idx // 2))
        if same_col and x1 > 0.5:
            rad = -rad

        ax.annotate(
            "",
            xy=(x2, y2),
            xytext=(x1, y1),
            arrowprops=dict(
                arrowstyle="-|>",
                color=col,
                lw=1.35 if is_contra else 1.15,
                ls=ls,
                alpha=0.78,
                shrinkA=28,
                shrinkB=28,
                connectionstyle=f"arc3,rad={rad:.3f}",
            ),
            zorder=2,
        )
        # Offset edge label smoothly along curved arc normal to prevent overlap
        dx, dy = x2 - x1, y2 - y1
        dist = math.hypot(dx, dy) or 1e-6
        nx_v, ny_v = -dy / dist, dx / dist
        offset = rad * dist * 0.42
        mx = (x1 + x2) / 2.0 + nx_v * offset
        my = (y1 + y2) / 2.0 + ny_v * offset
        if same_col:
            mx += 0.042 if x1 < 0.5 else -0.042
        rel_lbl = str(e.get("relation_type", ""))
        qval = e.get("quantitative_value")
        if qval is not None and str(qval).strip() and len(str(qval)) <= 12:
            rel_lbl = f"{rel_lbl} ({qval})"
        ax.text(
            mx,
            my,
            rel_lbl,
            fontsize=6.8,
            ha="center",
            va="center",
            color=col,
            bbox=dict(boxstyle="round,pad=0.14", fc="white", ec="#e2e8f0", lw=0.4, alpha=0.88),
            zorder=3,
        )

    # Draw non-merge dashed red guard links (deduplicated visually if too many)
    for nmd in (kg.get("non_merge_decisions") or [])[:8]:
        pair = [p for p in (nmd.get("node_ids") or []) if p in pos]
        if len(pair) >= 2:
            x1, y1 = pos[pair[0]]
            x2, y2 = pos[pair[1]]
            ax.plot([x1, x2], [y1, y2], color="#b91c1c", linestyle=":", linewidth=1.7, alpha=0.82, zorder=2)
            ax.text(
                (x1 + x2) / 2.0,
                (y1 + y2) / 2.0 - 0.024,
                "NON-MERGE GUARD",
                fontsize=6.6,
                fontweight="bold",
                ha="center",
                va="center",
                color="#b91c1c",
                bbox=dict(boxstyle="round,pad=0.14", fc="#fef2f2", ec="#fca5a5", lw=0.6),
                zorder=4,
            )

    # Draw nodes with distinct provenance borders & cross-paper badge
    for n in nodes:
        nid = str(n["node_id"])
        x, y = pos[nid]
        etype = str(n.get("entity_type") or "Method")
        color = type_colors.get(etype, "#334155")
        zone = node_zone.get(nid, "primary")
        ec, lw, bstyle = zone_border[zone]
        label = str(n.get("canonical_name") or nid)
        if len(label) > 28:
            label = label[:25] + "..."
        badge = f"[{etype} | 2+ Papers]" if zone == "cross" else f"[{etype}]"
        box_text = f"{label}\n{badge}"
        ax.text(
            x,
            y,
            box_text,
            ha="center",
            va="center",
            fontsize=8.0,
            fontweight="bold",
            color="white",
            bbox=dict(boxstyle=bstyle, fc=color, ec=ec, lw=lw),
            zorder=5,
        )

    # Legend (Entity Types + Edge Styles)
    used_types = sorted({str(n.get("entity_type")) for n in nodes if n.get("entity_type")})
    handles: List[Any] = [mpatches.Patch(color=type_colors.get(t, "#334155"), label=t) for t in used_types]
    handles.extend([
        mlines.Line2D([], [], color="#334155", lw=1.4, ls="-", label="Direct / Quantitative Edge"),
        mlines.Line2D([], [], color="#dc2626", lw=1.4, ls="--", label="Contradicts Edge"),
        mlines.Line2D([], [], color="#b91c1c", lw=1.6, ls=":", label="Non-Merge Guard"),
    ])
    ax.legend(handles=handles, loc="lower center", bbox_to_anchor=(0.5, -0.05), ncol=min(len(handles), 6), frameon=False, fontsize=7.8)

    topic = (kg.get("graph_metadata") or {}).get("topic") or kg.get("case_id") or "Literature Knowledge Graph"
    subtitle = (
        f"Papers: {len(kg.get('papers', []))} | Nodes: {len(nodes)} | Edges: {len(edges)} | "
        f"Merges: {len(kg.get('merge_decisions', []))} | Non-Merge Guards: {len(kg.get('non_merge_decisions', []))}"
    )
    ax.set_title(f"Evidence-Grounded Multi-Paper Knowledge Graph: {topic}\n{subtitle}", fontsize=11.5, fontweight="bold", pad=12, color="#0f172a")

    out_path = output_dir / "kg_preview.png"
    fig.savefig(str(out_path), bbox_inches="tight", facecolor="white")
    plt.close(fig)
    return out_path


def _render_kg_report(
    kg: Dict[str, Any],
    audit_report: Optional[Dict[str, Any]],
    query_results: Optional[Dict[str, Any]],
    xml_verif: Optional[Dict[str, Any]],
    inc_log: Optional[Dict[str, Any]],
) -> str:
    gm = kg.get("graph_metadata") or {}
    lines: List[str] = [
        "# Literature Knowledge Graph Construction Report",
        "",
        f"- **Case ID**: `{kg.get('case_id')}`",
        f"- **Topic**: {gm.get('topic') or '[Unspecified]'}",
        f"- **Independent Papers**: `{len(kg.get('papers', []))}`",
        f"- **Location Anchoring Mode**: `{gm.get('location_type', 'jats_paragraph_id')}` (`no_pdf_pages={gm.get('no_pdf_pages', True)}`)",
        f"- **Graph Size**: `{len(kg.get('nodes', []))} nodes`, `{len(kg.get('edges', []))} edges`, `{len(kg.get('merge_decisions', []))} merge decision(s)`, `{len(kg.get('non_merge_decisions', []))} non-merge guard(s)`",
        "",
        "## 1. Independent Papers & Isolated Provenance",
        "",
        "| `source_id` | Role | DOI | Title | Authors | License | Location Type |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for p in kg.get("papers", []):
        authors_str = ", ".join(p.get("authors") or [])[:60] or "UNREPORTED"
        lines.append(
            f"| `{p.get('source_id')}` | `{p.get('role')}` | `{p.get('doi') or 'UNREPORTED'}` | "
            f"{(p.get('title') or 'UNREPORTED')[:70]} | {authors_str} | `{p.get('license') or 'UNREPORTED'}` | `{p.get('location_type')}` |"
        )

    if xml_verif and xml_verif.get("xml_files_parsed"):
        lines.extend([
            "",
            "## 2. JATS Publisher XML Verification (Linearized Formulas / Subscripts / Superscripts)",
            "",
            f"- Matched XML paragraphs: `{xml_verif.get('matched_paragraphs', 0)}`",
            f"- Formula/sub/sup-enriched paragraphs: `{len(xml_verif.get('formula_enriched_paragraphs', []))}`",
            f"- Extracted XML tables: `{len(xml_verif.get('tables_extracted', []))}`",
        ])
        for fp in xml_verif.get("formula_enriched_paragraphs", [])[:8]:
            lines.append(f"  - `[{fp['source_id']} | {fp['paragraph_id']}]`: `{fp['xml_marked_excerpt'][:160]}`")

    lines.extend([
        "",
        "## 3. Cross-Paper Entity Alignment (`merge_decisions`) vs Non-Merge Guards (`non_merge_decisions`)",
        "",
        "### Approved Cross-Paper Merges",
        "",
        "| Decision ID | Canonical Node | Merge Type | Aliases | Independent Papers | Rationale |",
        "| --- | --- | --- | --- | --- | --- |",
    ])
    for md in kg.get("merge_decisions", []):
        lines.append(
            f"| `{md.get('decision_id')}` | `{md.get('canonical_node_id')}` ({md.get('canonical_name', '')}) | "
            f"`{md.get('merge_type')}` | {', '.join(md.get('aliases') or [])} | `{', '.join(md.get('source_ids') or [])}` | {md.get('rationale', '')} |"
        )
    if not kg.get("merge_decisions"):
        lines.append("| *(none)* | - | - | - | - | No cross-paper canonical merges applied. |")

    lines.extend([
        "",
        "### Guarded Non-Merge Decisions (Kept Separate Intentionally)",
        "",
        "| Decision ID | Node IDs | Shared Term | Reason Code | Papers | Rationale |",
        "| --- | --- | --- | --- | --- | --- |",
    ])
    for nmd in kg.get("non_merge_decisions", []):
        lines.append(
            f"| `{nmd.get('decision_id')}` | `{', '.join(nmd.get('node_ids') or [])}` | `{nmd.get('shared_surface_term', '')}` | "
            f"`{nmd.get('reason_code')}` | `{', '.join(nmd.get('source_ids') or [])}` | {nmd.get('rationale', '')} |"
        )
    if not kg.get("non_merge_decisions"):
        lines.append("| *(none)* | - | - | - | - | None recorded. |")

    lines.extend([
        "",
        "## 4. Conflicts, Condition Divergences & Unreported Boundaries",
        "",
    ])
    for c in kg.get("conflicts_and_uncertainties", []):
        if isinstance(c, dict):
            lines.append(f"- **`{c.get('conflict_id', 'conflict')}`** (`{c.get('kind', 'uncertainty')}`): {c.get('summary') or c.get('description')}")
        else:
            lines.append(f"- {c}")
    for u in kg.get("unreported_items", []):
        lines.append(f"- **[Unreported]**: {u}")

    if query_results and query_results.get("queries"):
        lines.extend([
            "",
            f"## 5. Executed Graph Queries ({len(query_results['queries'])} Queries)",
            "",
        ])
        for q in query_results["queries"]:
            sub = q.get("result_subgraph") or {}
            lines.append(f"### `{q['query_id']}` — `{q.get('answer_status')}`")
            lines.append(f"- **Question**: {q.get('question')}")
            lines.append(f"- **Summary**: {q.get('summary')}")
            lines.append(f"- **Subgraph**: `{len(sub.get('node_ids', []))} nodes`, `{len(sub.get('edge_ids', []))} edges`")
            for ev in (q.get("supporting_evidence") or [])[:5]:
                lines.append(f"  - `[{ev['source_id']} | {ev['paragraph_id']}]`: \"{ev['evidence_quote']}\"")
            for u in q.get("undetermined_or_unreported") or []:
                lines.append(f"  - *Boundary*: {u}")
            lines.append("")

    if inc_log:
        lines.extend([
            "## 6. Incremental Update Verification",
            "",
            f"- Preserved base canonical node IDs: `{inc_log.get('preserved_base_node_ids_count')}`",
            f"- Added papers: `{inc_log.get('added_papers')}` | Added nodes: `{len(inc_log.get('added_nodes', []))}` | Added edges: `{len(inc_log.get('added_edges', []))}`",
            f"- Merged aliases: `{len(inc_log.get('merged_aliases', []))}` | Non-merge guarded: `{len(inc_log.get('non_merge_guarded', []))}` | Conflicting edges: `{len(inc_log.get('conflicting_edges', []))}`",
            "",
        ])

    if audit_report:
        lines.extend([
            "## 7. 8-Dimension Deterministic Audit Summary",
            "",
            f"- **Audit Passed**: `{audit_report.get('passed')}` (`errors={audit_report.get('error_count')}`, `warnings={audit_report.get('warning_count')}`)",
            "",
        ])

    return "\n".join(lines) + "\n"


def _mirror_requested_filenames(
    output_dir: Path,
    requested_names: List[str],
    canonical_paths: Dict[str, Optional[Path]],
) -> List[Tuple[str, str]]:
    """Mirror canonical exported files to any explicitly requested custom filenames in case.json / task.md."""
    mirrored: List[Tuple[str, str]] = []
    existing_canon = {p.name.lower() for p in canonical_paths.values() if p is not None and p.exists()}

    for fname in requested_names:
        fl = fname.lower()
        if fl in existing_canon or (output_dir / fname).exists():
            continue
        ext = Path(fname).suffix.lower()
        src_path: Optional[Path] = None
        if ext == ".graphml":
            src_path = canonical_paths.get("graphml")
        elif ext == ".mmd":
            src_path = canonical_paths.get("mermaid")
        elif ext == ".png":
            src_path = canonical_paths.get("preview_png")
        elif ext == ".csv":
            if any(k in fl for k in ("edge", "relat", "triple", "link")):
                src_path = canonical_paths.get("edges_csv")
            else:
                src_path = canonical_paths.get("nodes_csv")
        elif ext == ".md":
            if "quer" in fl:
                src_path = canonical_paths.get("query_md") or canonical_paths.get("report_md")
            else:
                src_path = canonical_paths.get("report_md")
        elif ext == ".json":
            if "quer" in fl:
                src_path = canonical_paths.get("query_json")
            elif "audit" in fl:
                src_path = canonical_paths.get("audit_json")
            elif "update" in fl or "delta" in fl or "increm" in fl:
                src_path = canonical_paths.get("inc_json")
            elif any(k in fl for k in ("kg", "graph", "knowledge", "entity", "network")):
                src_path = canonical_paths.get("kg_json")

        if src_path is not None and src_path.exists():
            dst_path = output_dir / fname
            shutil.copy2(src_path, dst_path)
            mirrored.append((fname, src_path.name))
    return mirrored


def run_export(
    kg_path: Path,
    input_dir: Path,
    work_dir: Path,
    output_dir: Path,
    query_results_path: Optional[Path] = None,
    audit_report_path: Optional[Path] = None,
    contract_values_path: Optional[Path] = None,
    render_preview: bool = True,
    allow_partial: bool = False,
) -> Dict[str, Any]:
    output_dir.mkdir(parents=True, exist_ok=True)
    kg = read_json(kg_path)

    case_data: Dict[str, Any] = {}
    case_json_path = input_dir / "case.json"
    if case_json_path.exists():
        try:
            case_data = read_json(case_json_path)
        except Exception:
            case_data = {}

    task_text = ""
    task_md_path = input_dir / "task.md"
    if task_md_path.exists():
        try:
            task_text = read_text_utf8(task_md_path)
        except Exception:
            task_text = ""

    contract_values: Optional[Dict[str, Any]] = None
    if contract_values_path and contract_values_path.exists():
        try:
            cv = read_json(contract_values_path)
            if isinstance(cv, dict):
                contract_values = cv
        except Exception:
            contract_values = None

    qr_path = query_results_path or (work_dir / "query_results.json")
    query_results = read_json(qr_path) if qr_path.exists() else None

    ar_path = audit_report_path or (work_dir / "audit_report.json")
    audit_report = read_json(ar_path) if ar_path.exists() else None

    xml_path = work_dir / "jats_xml_verification.json"
    xml_verif = read_json(xml_path) if xml_path.exists() else None

    inc_path = work_dir / "incremental_update_log.json"
    inc_log = read_json(inc_path) if inc_path.exists() else None

    # 1. Export canonical knowledge_graph.json
    out_kg_path = output_dir / "knowledge_graph.json"
    write_json(out_kg_path, kg)

    # 2. Export CSVs
    nodes_csv, edges_csv = _export_csvs(kg, output_dir)

    # 3. Export valid GraphML XML
    graphml_path = _export_graphml(kg, output_dir)

    # 4. Export Mermaid diagram
    mmd_path = _export_mermaid(kg, output_dir)

    # 5. Copy query_results.json & query_results.md if available
    artifacts: List[str] = [
        out_kg_path.name,
        nodes_csv.name,
        edges_csv.name,
        graphml_path.name,
        mmd_path.name,
    ]
    out_qr_json: Optional[Path] = None
    out_qr_md: Optional[Path] = None
    out_inc_json: Optional[Path] = None
    out_audit_json: Optional[Path] = None
    if query_results is not None:
        out_qr_json = output_dir / "query_results.json"
        write_json(out_qr_json, query_results)
        artifacts.append("query_results.json")
        qr_md = work_dir / "query_results.md"
        if qr_md.exists():
            out_qr_md = output_dir / "query_results.md"
            write_text_utf8(out_qr_md, qr_md.read_text(encoding="utf-8"))
            artifacts.append("query_results.md")

    if inc_log is not None:
        out_inc_json = output_dir / "incremental_update_log.json"
        write_json(out_inc_json, inc_log)
        artifacts.append("incremental_update_log.json")

    if audit_report is not None:
        out_audit_json = output_dir / "audit_report.json"
        write_json(out_audit_json, audit_report)
        artifacts.append("audit_report.json")

    # 6. Optional rendered CJK-safe PNG preview
    preview_path: Optional[Path] = None
    if render_preview:
        preview_path = _export_preview_png(kg, output_dir)
        if preview_path is not None:
            artifacts.append(preview_path.name)

    # 7. Comprehensive report markdown
    report_md = _render_kg_report(kg, audit_report, query_results, xml_verif, inc_log)
    report_path = output_dir / "kg_report.md"
    write_text_utf8(report_path, report_md)
    artifacts.append(report_path.name)

    # 7b. Mirror explicitly requested custom output filenames from case.json / task.md
    requested_names = discover_requested_output_filenames(case_data, task_text)
    mirrored = _mirror_requested_filenames(
        output_dir,
        requested_names,
        {
            "kg_json": out_kg_path,
            "nodes_csv": nodes_csv,
            "edges_csv": edges_csv,
            "graphml": graphml_path,
            "mermaid": mmd_path,
            "query_json": out_qr_json,
            "query_md": out_qr_md,
            "audit_json": out_audit_json,
            "inc_json": out_inc_json,
            "report_md": report_path,
            "preview_png": preview_path,
        },
    )
    for dst_name, _ in mirrored:
        if dst_name not in artifacts:
            artifacts.append(dst_name)

    # 8. Build honest contract-preserving & auto-populated result.json (ZERO null contract fields!)
    existing_res = None
    res_path = output_dir / "result.json"
    if res_path.exists():
        try:
            existing_res = read_json(res_path)
        except Exception:
            existing_res = None

    audit_passed = bool(audit_report and audit_report.get("passed"))
    queries_count = len((query_results or {}).get("queries", []))
    final_status = "completed" if (audit_passed and queries_count >= 3 and not allow_partial) else ("completed" if (audit_passed and queries_count >= 3) else "partial")

    status_reasons = []
    if not audit_passed:
        status_reasons.append("Deterministic KG audit did not pass cleanly or was not executed.")
    if queries_count < 3:
        status_reasons.append(f"Executed queries count is {queries_count} (< 3 required).")
    status_reason = "All 8 audit dimensions passed and >=3 real grounded graph queries were executed." if final_status == "completed" else "; ".join(status_reasons)

    # Assemble honest uncertainty list
    uncertainty_items: List[str] = []
    for u in kg.get("unreported_items") or []:
        uncertainty_items.append(str(u))
    for c in kg.get("conflicts_and_uncertainties") or []:
        if isinstance(c, dict):
            uncertainty_items.append(str(c.get("summary") or c.get("description") or c))
        else:
            uncertainty_items.append(str(c))
    if audit_report and audit_report.get("warnings"):
        for w in audit_report["warnings"][:8]:
            uncertainty_items.append(f"[Audit Warning {w.get('code')}]: {w.get('message')}")
    if not uncertainty_items:
        uncertainty_items.append("Only provided text paragraphs and JATS XML were analyzed; absent image pixels, supplements, and raw experimental/clinical datasets remain unreported.")

    # Preserve prior change_records + KG normalization/patch records + export record
    change_records = list((existing_res or {}).get("change_records") or [])
    for cr in kg.get("change_records") or []:
        if cr not in change_records:
            change_records.append(cr)
    mirror_note = f"; mirrored custom files: {[m[0] for m in mirrored]}" if mirrored else ""
    change_records.append({
        "timestamp_utc": utc_now_iso(),
        "stage": "export",
        "action": f"Exported knowledge_graph.json, CSVs, GraphML, Mermaid, kg_report.md{', kg_preview.png' if preview_path else ''}, and contract-validated result.json (status={final_status}){mirror_note}.",
    })

    sources_out = [
        {
            "source_id": p.get("source_id"),
            "role": p.get("role"),
            "doi": p.get("doi"),
            "title": p.get("title"),
            "authors": p.get("authors") or [],
            "license": p.get("license"),
            "source_hash": p.get("source_hash"),
            "location_type": p.get("location_type", "jats_paragraph_id"),
            "xml_file": p.get("xml_file"),
        }
        for p in kg.get("papers", [])
    ]

    topic_str = (kg.get("graph_metadata") or {}).get("topic") or "Multi-paper scientific literature knowledge graph"
    exec_summary = (
        f"Constructed an evidence-grounded knowledge graph on '{topic_str}' covering "
        f"{len(kg.get('papers', []))} independent paper(s), {len(kg.get('nodes', []))} node(s), "
        f"{len(kg.get('edges', []))} edge(s), {len(kg.get('merge_decisions', []))} cross-paper merge decision(s), "
        f"and {len(kg.get('non_merge_decisions', []))} guarded non-merge decision(s); executed {queries_count} grounded graph queries "
        f"(audit_passed={audit_passed})."
    )

    result_updates: Dict[str, Any] = {
        "status": final_status,
        "status_reason": status_reason,
        "sources": sources_out,
        "uncertainty": uncertainty_items,
        "change_records": change_records,
        "artifacts": artifacts,
        "kg_summary": {
            "independent_paper_count": len(kg.get("papers", [])),
            "node_count": len(kg.get("nodes", [])),
            "edge_count": len(kg.get("edges", [])),
            "merge_decision_count": len(kg.get("merge_decisions", [])),
            "non_merge_decision_count": len(kg.get("non_merge_decisions", [])),
            "no_pdf_pages": bool((kg.get("graph_metadata") or {}).get("no_pdf_pages", True)),
            "location_type": (kg.get("graph_metadata") or {}).get("location_type", "jats_paragraph_id"),
        },
        "query_summary": {
            "total_queries_executed": queries_count,
            "query_ids": [q.get("query_id") for q in (query_results or {}).get("queries", [])],
            "query_statuses": {q.get("query_id"): q.get("answer_status") for q in (query_results or {}).get("queries", [])},
        },
        "audit_summary": {
            "passed": audit_passed,
            "error_count": audit_report.get("error_count") if audit_report else None,
            "warning_count": audit_report.get("warning_count") if audit_report else None,
        },
        "knowledge_graph_file": "knowledge_graph.json",
        "query_results_file": "query_results.json" if query_results is not None else None,
        "report_file": "kg_report.md",
        "preview_image_file": preview_path.name if preview_path else None,
    }

    context_bundle = {
        "kg": kg,
        "query_results": query_results,
        "audit_report": audit_report,
        "inc_log": inc_log,
        "artifacts": artifacts,
        "sources_out": sources_out,
        "uncertainty": uncertainty_items,
        "change_records": change_records,
        "executive_summary": exec_summary,
    }

    final_result = auto_populate_output_contract(
        case_data=case_data,
        result_updates=result_updates,
        context_bundle=context_bundle,
        contract_values=contract_values,
        existing_result=existing_res,
    )
    write_json(res_path, final_result)
    return final_result


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Export Knowledge Graph artifacts and contract-compliant result.json.")
    parser.add_argument("--kg", type=Path, required=True)
    parser.add_argument("--input-dir", type=Path, default=DEFAULT_INPUT_DIR)
    parser.add_argument("--work-dir", type=Path, default=DEFAULT_WORK_DIR)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--query-results", type=Path, default=None)
    parser.add_argument("--audit-report", type=Path, default=None)
    parser.add_argument("--contract-values", type=Path, default=None, help="Optional JSON file with explicit values for custom output_contract keys.")
    parser.add_argument("--allow-partial", action="store_true", help="Allow exporting honest partial status when audit has errors or queries < 3.")
    parser.add_argument("--no-preview", action="store_true")
    args = parser.parse_args(argv)

    res = run_export(
        kg_path=args.kg,
        input_dir=args.input_dir,
        work_dir=args.work_dir,
        output_dir=args.output_dir,
        query_results_path=args.query_results,
        audit_report_path=args.audit_report,
        contract_values_path=args.contract_values,
        render_preview=not args.no_preview,
        allow_partial=args.allow_partial,
    )
    print(
        f"[export] status={res['status']} artifacts={len(res['artifacts'])} "
        f"preview={res.get('preview_image_file')} -> {args.output_dir / 'result.json'}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
