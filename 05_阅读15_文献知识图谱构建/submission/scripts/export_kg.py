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
import re
import xml.etree.ElementTree as ET
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from common import (
    DEFAULT_INPUT_DIR,
    DEFAULT_OUTPUT_DIR,
    DEFAULT_WORK_DIR,
    preserve_output_contract,
    read_json,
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
        "conditions", "quantitative_value", "attribution", "evidence_strength",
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
    """Export standards-compliant GraphML XML and self-validate XML parseability."""
    ns = "http://graphml.graphdrawing.org/xmlns"
    ET.register_namespace("", ns)
    root = ET.Element(f"{{{ns}}}graphml")

    node_keys = [
        ("n_name", "canonical_name", "string"),
        ("n_type", "entity_type", "string"),
        ("n_aliases", "aliases", "string"),
        ("n_attr", "attribution", "string"),
        ("n_cross", "cross_paper", "boolean"),
        ("n_sources", "source_ids", "string"),
        ("n_paras", "paragraph_ids", "string"),
        ("n_quotes", "evidence_quotes", "string"),
    ]
    edge_keys = [
        ("e_rel", "relation_type", "string"),
        ("e_cond", "conditions", "string"),
        ("e_val", "quantitative_value", "string"),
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


def _export_preview_png(kg: Dict[str, Any], output_dir: Path) -> Optional[Path]:
    """Render a crisp multi-column PNG diagram preview using pure matplotlib (no networkx)."""
    try:
        import matplotlib  # type: ignore

        matplotlib.use("Agg")
        import matplotlib.patches as mpatches  # type: ignore
        import matplotlib.pyplot as plt  # type: ignore
    except Exception:
        return None

    nodes = [n for n in kg.get("nodes", []) if isinstance(n, dict) and n.get("node_id")]
    edges = [e for e in kg.get("edges", []) if isinstance(e, dict) and e.get("edge_id")]
    if not nodes:
        return None

    papers = [str(p.get("source_id")) for p in kg.get("papers", []) if isinstance(p, dict) and p.get("source_id")]
    p1 = papers[0] if len(papers) >= 1 else None
    p2 = papers[1] if len(papers) >= 2 else None

    # Partition nodes into 3 clean horizontal zones: Primary (left), Cross-paper (center), Secondary/Other (right)
    left_nodes: List[Dict[str, Any]] = []
    center_nodes: List[Dict[str, Any]] = []
    right_nodes: List[Dict[str, Any]] = []

    for n in nodes:
        sids = sorted({str(r.get("source_id")) for r in (n.get("evidence_refs") or []) if isinstance(r, dict) and r.get("source_id")})
        if len(sids) >= 2 or n.get("cross_paper"):
            center_nodes.append(n)
        elif p1 and sids == [p1]:
            left_nodes.append(n)
        else:
            right_nodes.append(n)

    max_col = max(len(left_nodes), len(center_nodes), len(right_nodes), 1)
    fig_h = max(6.0, min(14.0, max_col * 1.15 + 2.2))
    fig_w = 14.5

    pos: Dict[str, Tuple[float, float]] = {}

    def place_column(col_nodes: List[Dict[str, Any]], x_base: float, jitter: float = 0.22) -> None:
        count = len(col_nodes)
        if count == 0:
            return
        for i, n in enumerate(col_nodes):
            y = 1.0 - (i + 0.5) / count
            x_off = jitter if (count > 5 and i % 2 == 1) else (-jitter if (count > 5 and i % 2 == 0) else 0.0)
            pos[str(n["node_id"])] = (x_base + x_off, y)

    place_column(left_nodes, 0.16, 0.05)
    place_column(center_nodes, 0.50, 0.04)
    place_column(right_nodes, 0.84, 0.05)

    type_colors = {
        "Researcher": "#8b5cf6",
        "Material": "#0284c7",
        "Method": "#059669",
        "Task": "#d97706",
        "Dataset_Cohort": "#db2777",
        "Metric": "#0d9488",
        "Condition": "#64748b",
        "Finding_Claim": "#dc2626",
    }

    fig, ax = plt.subplots(figsize=(fig_w, fig_h), dpi=180)
    ax.set_xlim(0.0, 1.0)
    ax.set_ylim(-0.08, 1.10)
    ax.axis("off")

    # Background column bands
    ax.axvspan(0.02, 0.32, color="#f0f9ff", alpha=0.65, zorder=0)
    ax.axvspan(0.35, 0.65, color="#ecfdf5", alpha=0.65, zorder=0)
    ax.axvspan(0.68, 0.98, color="#fff7ed", alpha=0.65, zorder=0)

    ax.text(0.17, 1.05, f"Primary Paper ({p1 or 'paper_1'})", ha="center", va="center", fontsize=10, fontweight="bold", color="#0369a1")
    ax.text(0.50, 1.05, "Cross-Paper Aligned Concepts", ha="center", va="center", fontsize=10, fontweight="bold", color="#047857")
    ax.text(0.83, 1.05, f"Secondary / Added Paper ({p2 or 'paper_2+'})", ha="center", va="center", fontsize=10, fontweight="bold", color="#c2410c")

    # Draw edges
    for e in edges:
        src = str(e.get("source_node_id") or "")
        tgt = str(e.get("target_node_id") or "")
        if src not in pos or tgt not in pos:
            continue
        x1, y1 = pos[src]
        x2, y2 = pos[tgt]
        is_contra = e.get("relation_type") == "contradicts"
        col = "#dc2626" if is_contra else "#475569"
        ls = "--" if is_contra else "-"
        rad = 0.14 if abs(x1 - x2) < 0.08 else 0.06
        ax.annotate(
            "",
            xy=(x2, y2),
            xytext=(x1, y1),
            arrowprops=dict(arrowstyle="-|>", color=col, lw=1.2, ls=ls, alpha=0.72, shrinkA=26, shrinkB=26, connectionstyle=f"arc3,rad={rad}"),
            zorder=2,
        )
        mx, my = (x1 + x2) / 2.0, (y1 + y2) / 2.0
        if abs(x1 - x2) < 0.08:
            mx += 0.035 if x1 < 0.5 else -0.035
        ax.text(mx, my + 0.012, str(e.get("relation_type", "")), fontsize=7.0, ha="center", va="center", color=col, bbox=dict(boxstyle="round,pad=0.14", fc="white", ec="none", alpha=0.82), zorder=3)

    # Draw non-merge dashed red guard links
    for nmd in kg.get("non_merge_decisions", []):
        pair = [p for p in (nmd.get("node_ids") or []) if p in pos]
        if len(pair) >= 2:
            x1, y1 = pos[pair[0]]
            x2, y2 = pos[pair[1]]
            ax.plot([x1, x2], [y1, y2], color="#b91c1c", linestyle=":", linewidth=1.6, alpha=0.85, zorder=2)
            ax.text((x1 + x2) / 2.0, (y1 + y2) / 2.0 - 0.018, "NON-MERGE GUARD", fontsize=6.8, fontweight="bold", ha="center", va="center", color="#b91c1c", bbox=dict(boxstyle="round,pad=0.14", fc="#fef2f2", ec="#fca5a5", lw=0.6), zorder=4)

    # Draw nodes
    for n in nodes:
        nid = str(n["node_id"])
        x, y = pos[nid]
        etype = str(n.get("entity_type") or "Method")
        color = type_colors.get(etype, "#334155")
        label = str(n.get("canonical_name") or nid)
        if len(label) > 26:
            label = label[:23] + "..."
        box_text = f"{label}\n[{etype}]"
        ax.text(
            x,
            y,
            box_text,
            ha="center",
            va="center",
            fontsize=8.0,
            fontweight="bold",
            color="white",
            bbox=dict(boxstyle="round,pad=0.38", fc=color, ec="#0f172a", lw=0.9),
            zorder=5,
        )

    # Legend
    used_types = sorted({str(n.get("entity_type")) for n in nodes if n.get("entity_type")})
    handles = [mpatches.Patch(color=type_colors.get(t, "#334155"), label=t) for t in used_types]
    if handles:
        ax.legend(handles=handles, loc="lower center", bbox_to_anchor=(0.5, -0.02), ncol=min(len(handles), 6), frameon=False, fontsize=8.0)

    topic = (kg.get("graph_metadata") or {}).get("topic") or kg.get("case_id") or "Literature Knowledge Graph"
    ax.set_title(f"Evidence-Grounded Multi-Paper Knowledge Graph: {topic}", fontsize=12, fontweight="bold", pad=10, color="#0f172a")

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


def run_export(
    kg_path: Path,
    input_dir: Path,
    work_dir: Path,
    output_dir: Path,
    query_results_path: Optional[Path] = None,
    audit_report_path: Optional[Path] = None,
    render_preview: bool = True,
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
    if query_results is not None:
        write_json(output_dir / "query_results.json", query_results)
        artifacts.append("query_results.json")
        qr_md = work_dir / "query_results.md"
        if qr_md.exists():
            write_text_utf8(output_dir / "query_results.md", qr_md.read_text(encoding="utf-8"))
            artifacts.append("query_results.md")

    if inc_log is not None:
        write_json(output_dir / "incremental_update_log.json", inc_log)
        artifacts.append("incremental_update_log.json")

    if audit_report is not None:
        write_json(output_dir / "audit_report.json", audit_report)
        artifacts.append("audit_report.json")

    # 6. Optional rendered PNG preview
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

    # 8. Build honest contract-preserving result.json
    existing_res = None
    res_path = output_dir / "result.json"
    if res_path.exists():
        try:
            existing_res = read_json(res_path)
        except Exception:
            existing_res = None

    audit_passed = bool(audit_report and audit_report.get("passed"))
    queries_count = len((query_results or {}).get("queries", []))
    final_status = "completed" if (audit_passed and queries_count >= 3) else "partial"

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

    # Preserve prior change_records + append export record
    change_records = list((existing_res or {}).get("change_records") or [])
    change_records.append({
        "timestamp_utc": utc_now_iso(),
        "stage": "export",
        "action": f"Exported knowledge_graph.json, CSVs, GraphML, Mermaid, kg_report.md{', kg_preview.png' if preview_path else ''}, and contract-validated result.json (status={final_status}).",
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

    final_result = preserve_output_contract(case_data, result_updates, existing_result=existing_res)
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
    parser.add_argument("--no-preview", action="store_true")
    args = parser.parse_args(argv)

    res = run_export(
        kg_path=args.kg,
        input_dir=args.input_dir,
        work_dir=args.work_dir,
        output_dir=args.output_dir,
        query_results_path=args.query_results,
        audit_report_path=args.audit_report,
        render_preview=not args.no_preview,
    )
    print(
        f"[export] status={res['status']} artifacts={len(res['artifacts'])} "
        f"preview={res.get('preview_image_file')} -> {args.output_dir / 'result.json'}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
