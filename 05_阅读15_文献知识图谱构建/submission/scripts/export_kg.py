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
import copy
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
    extract_contract_specs,
    find_case_json_path,
    find_contract_placeholder_leaks,
    preserve_output_contract,
    read_json,
    sha256_file,
    utc_now_iso,
    write_json,
    write_text_utf8,
)

_XML_ILLEGAL_CTRL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]")
_MMD_RESERVED_IDS = {"end", "subgraph", "graph", "flowchart", "class", "style", "click", "linkstyle", "classdef"}
_DRAFT_SCAFFOLD_KEYS = ("controlled_vocabulary_reference", "alignment_review_queue", "planned_queries")
_SCAFFOLD_NOTES_RE = re.compile(r"Populate\s+nodes,\s*edges,\s*merge_decisions", re.IGNORECASE)


def _sanitize_xml_text(val: Any) -> str:
    """Strip XML 1.0 illegal control characters before GraphML serialization."""
    if val is None:
        return ""
    return _XML_ILLEGAL_CTRL_RE.sub("", str(val))


def _md_table_cell(val: Any, max_len: Optional[int] = None) -> str:
    """Escape pipe characters and newlines for clean Markdown table cells."""
    s = str(val or "").replace("\r\n", " ").replace("\n", " ").replace("\r", " ").strip()
    if max_len is not None and len(s) > max_len:
        s = s[:max_len]
    return s.replace("|", "\\|")


def _strip_draft_scaffold(kg: Dict[str, Any]) -> Dict[str, Any]:
    """Remove draft-only scaffold keys and template instruction notes from exported knowledge_graph.json."""
    cleaned = copy.deepcopy(kg)
    for sk in _DRAFT_SCAFFOLD_KEYS:
        cleaned.pop(sk, None)
    gm = cleaned.get("graph_metadata")
    if isinstance(gm, dict) and isinstance(gm.get("notes"), str):
        if _SCAFFOLD_NOTES_RE.search(gm["notes"]):
            gm.pop("notes", None)
    return cleaned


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
        nid = _sanitize_xml_text(n["node_id"])
        valid_nids.add(nid)
        sids, pids, _, quotes = _join_refs(n)
        nel = ET.SubElement(graph_el, f"{{{ns}}}node", {"id": nid})
        vals = {
            "n_name": _sanitize_xml_text(n.get("canonical_name", "")),
            "n_type": _sanitize_xml_text(n.get("entity_type", "")),
            "n_aliases": _sanitize_xml_text("; ".join(str(a) for a in (n.get("aliases") or []))),
            "n_attr": _sanitize_xml_text(n.get("attribution", "")),
            "n_cross": "true" if n.get("cross_paper") else "false",
            "n_sources": _sanitize_xml_text(sids),
            "n_paras": _sanitize_xml_text(pids),
            "n_quotes": _sanitize_xml_text(quotes),
        }
        for kid, val in vals.items():
            d = ET.SubElement(nel, f"{{{ns}}}data", {"key": kid})
            d.text = val

    for e in kg.get("edges", []):
        if not isinstance(e, dict) or not e.get("edge_id"):
            continue
        src = _sanitize_xml_text(e.get("source_node_id") or "")
        tgt = _sanitize_xml_text(e.get("target_node_id") or "")
        if src not in valid_nids or tgt not in valid_nids:
            continue
        sids, pids, _, quotes = _join_refs(e)
        eel = ET.SubElement(
            graph_el,
            f"{{{ns}}}edge",
            {"id": _sanitize_xml_text(e["edge_id"]), "source": src, "target": tgt},
        )
        vals = {
            "e_rel": _sanitize_xml_text(e.get("relation_type", "")),
            "e_cond": _sanitize_xml_text(e.get("conditions") or ""),
            "e_val": "" if e.get("quantitative_value") is None else _sanitize_xml_text(e.get("quantitative_value")),
            "e_attr": _sanitize_xml_text(e.get("attribution", "")),
            "e_str": _sanitize_xml_text(e.get("evidence_strength", "")),
            "e_sources": _sanitize_xml_text(sids),
            "e_paras": _sanitize_xml_text(pids),
            "e_quotes": _sanitize_xml_text(quotes),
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
    safe = re.sub(r"[^A-Za-z0-9_]", "_", str(nid or "")).strip("_")
    if not safe or safe[0].isdigit() or safe.lower() in _MMD_RESERVED_IDS:
        safe = f"n_{safe or 'node'}"
    return safe


def _mmd_safe_label(text: str, max_len: int = 44) -> str:
    s = str(text or "").replace("\r\n", " ").replace("\n", " ").replace("\r", " ")
    s = s.replace('"', "'").replace("`", "'").replace("#", "&#35;")
    s = s.replace("<", "&lt;").replace(">", "&gt;").replace("|", "/").replace(";", ",")
    s = s.replace("[", "(").replace("]", ")").replace("{", "(").replace("}", ")")
    s = re.sub(r"\s+", " ", s).strip()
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
    """Render a crisp multi-column PNG diagram preview using pure matplotlib (no networkx).

    Wraps all plotting and savefig logic in try/except so rendering failures never crash result.json export.
    """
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

    fig = None
    try:
        def _mpl_safe(s: str) -> str:
            return str(s or "").replace("$", "\\$")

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

        ax.text(0.17, 1.05, _mpl_safe(f"Primary Paper ({p1 or 'paper_1'})"), ha="center", va="center", fontsize=10, fontweight="bold", color="#0369a1")
        ax.text(0.50, 1.05, "Cross-Paper Aligned Concepts", ha="center", va="center", fontsize=10, fontweight="bold", color="#047857")
        ax.text(0.83, 1.05, _mpl_safe(f"Secondary / Added Paper ({p2 or 'paper_2+'})"), ha="center", va="center", fontsize=10, fontweight="bold", color="#c2410c")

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
            ax.text(mx, my + 0.012, _mpl_safe(str(e.get("relation_type", ""))), fontsize=7.0, ha="center", va="center", color=col, bbox=dict(boxstyle="round,pad=0.14", fc="white", ec="none", alpha=0.82), zorder=3)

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
            box_text = _mpl_safe(f"{label}\n[{etype}]")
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
        ax.set_title(_mpl_safe(f"Evidence-Grounded Multi-Paper Knowledge Graph: {topic}"), fontsize=12, fontweight="bold", pad=10, color="#0f172a")

        out_path = output_dir / "kg_preview.png"
        fig.savefig(str(out_path), bbox_inches="tight", facecolor="white")
        return out_path
    except Exception:
        return None
    finally:
        if fig is not None:
            try:
                plt.close(fig)
            except Exception:
                pass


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
        authors_str = _md_table_cell(", ".join(p.get("authors") or []) or "UNREPORTED", 60)
        lines.append(
            f"| `{_md_table_cell(p.get('source_id'))}` | `{_md_table_cell(p.get('role'))}` | `{_md_table_cell(p.get('doi') or 'UNREPORTED')}` | "
            f"{_md_table_cell(p.get('title') or 'UNREPORTED', 70)} | {authors_str} | `{_md_table_cell(p.get('license') or 'UNREPORTED')}` | `{_md_table_cell(p.get('location_type'))}` |"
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
            f"| `{_md_table_cell(md.get('decision_id'))}` | `{_md_table_cell(md.get('canonical_node_id'))}` ({_md_table_cell(md.get('canonical_name', ''))}) | "
            f"`{_md_table_cell(md.get('merge_type'))}` | {_md_table_cell(', '.join(md.get('aliases') or []))} | `{_md_table_cell(', '.join(md.get('source_ids') or []))}` | {_md_table_cell(md.get('rationale', ''))} |"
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
            f"| `{_md_table_cell(nmd.get('decision_id'))}` | `{_md_table_cell(', '.join(nmd.get('node_ids') or []))}` | `{_md_table_cell(nmd.get('shared_surface_term', ''))}` | "
            f"`{_md_table_cell(nmd.get('reason_code'))}` | `{_md_table_cell(', '.join(nmd.get('source_ids') or []))}` | {_md_table_cell(nmd.get('rationale', ''))} |"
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


def _build_document_structure(
    kg: Dict[str, Any],
    corpus_index: Optional[Dict[str, Any]],
) -> Dict[str, Any]:
    """Build compact traceable top-level document_structure summarizing each paper."""
    corpus_papers = (corpus_index or {}).get("papers") or {}
    corpus_paras = (corpus_index or {}).get("paragraphs") or []

    # Per-paper sections & XML-verified paragraph counts from corpus_index
    sec_order_by_sid: Dict[str, List[str]] = defaultdict(list)
    sec_counts_by_sid: Dict[str, Dict[str, int]] = defaultdict(lambda: defaultdict(int))
    xml_verified_by_sid: Dict[str, int] = defaultdict(int)
    para_count_by_sid: Dict[str, int] = defaultdict(int)

    for p in corpus_paras:
        if not isinstance(p, dict):
            continue
        sid = str(p.get("source_id") or "")
        if not sid:
            continue
        para_count_by_sid[sid] += 1
        sec = str(p.get("section") or "Body").strip() or "Body"
        if sec not in sec_counts_by_sid[sid]:
            sec_order_by_sid[sid].append(sec)
        sec_counts_by_sid[sid][sec] += 1
        if p.get("xml_verified"):
            xml_verified_by_sid[sid] += 1

    # Per-paper KG node/edge counts
    kg_nodes_by_sid: Dict[str, int] = defaultdict(int)
    for n in kg.get("nodes") or []:
        if not isinstance(n, dict):
            continue
        sids = {str(r.get("source_id")) for r in (n.get("evidence_refs") or []) if isinstance(r, dict) and r.get("source_id")}
        for sid in sids:
            kg_nodes_by_sid[sid] += 1

    kg_edges_by_sid: Dict[str, int] = defaultdict(int)
    for e in kg.get("edges") or []:
        if not isinstance(e, dict):
            continue
        sids = {str(r.get("source_id")) for r in (e.get("evidence_refs") or []) if isinstance(r, dict) and r.get("source_id")}
        for sid in sids:
            kg_edges_by_sid[sid] += 1

    # Merge ordered paper list from corpus_index + kg.papers
    ordered_sids: List[str] = []
    kg_papers_by_sid: Dict[str, Dict[str, Any]] = {}
    for kp in kg.get("papers") or []:
        if isinstance(kp, dict) and kp.get("source_id"):
            sid = str(kp["source_id"])
            kg_papers_by_sid[sid] = kp
            if sid not in ordered_sids:
                ordered_sids.append(sid)
    for sid in corpus_papers.keys():
        if sid not in ordered_sids:
            ordered_sids.append(sid)

    paper_summaries: List[Dict[str, Any]] = []
    total_paras = 0
    for sid in ordered_sids:
        cp = corpus_papers.get(sid) or {}
        kp = kg_papers_by_sid.get(sid) or {}
        loc_type = kp.get("location_type") or cp.get("location_type") or "jats_paragraph_id"
        page_count = (
            kp.get("page_count") if kp.get("page_count") is not None else cp.get("page_count")
        ) if loc_type == "pdf_page" else None
        p_cnt = para_count_by_sid.get(sid) or int(kp.get("paragraph_count") or cp.get("paragraph_count") or 0)
        total_paras += p_cnt
        sections = [
            {"section": sname, "paragraph_count": sec_counts_by_sid[sid][sname]}
            for sname in sec_order_by_sid.get(sid, [])
        ]
        paper_summaries.append({
            "source_id": sid,
            "role": kp.get("role") or cp.get("role"),
            "title": kp.get("title") or cp.get("title"),
            "authors": kp.get("authors") or cp.get("authors") or [],
            "year": kp.get("year") if kp.get("year") is not None else cp.get("year"),
            "doi": kp.get("doi") or cp.get("doi"),
            "location_type": loc_type,
            "page_count": page_count,
            "paragraph_count": p_cnt,
            "sections": sections,
            "xml_verified_paragraphs": xml_verified_by_sid.get(sid, 0),
            "kg_counts": {
                "nodes": kg_nodes_by_sid.get(sid, 0),
                "edges": kg_edges_by_sid.get(sid, 0),
            },
        })

    return {
        "paper_count": len(paper_summaries),
        "total_paragraphs": total_paras,
        "papers": paper_summaries,
    }


def _compute_parse_status(
    kg: Dict[str, Any],
    corpus_index: Optional[Dict[str, Any]],
) -> str:
    if corpus_index is None:
        return "ok" if kg.get("papers") else "partial"
    papers = corpus_index.get("papers") or {}
    total_paras = int(corpus_index.get("total_paragraphs") or 0)
    if not papers or total_paras == 0:
        return "failed" if not kg.get("nodes") else "partial"
    warnings = [str(w) for w in (corpus_index.get("warnings") or [])]
    parse_err_markers = ("failed to parse", "pdf extraction failed", "xml parseerror")
    has_parse_warn = any(any(m in w.lower() for m in parse_err_markers) for w in warnings)
    any_empty_paper = any(int(p.get("paragraph_count") or 0) == 0 for p in papers.values() if isinstance(p, dict))
    if has_parse_warn or any_empty_paper:
        return "partial"
    return "ok"


def run_export(
    kg_path: Path,
    input_dir: Path,
    work_dir: Path,
    output_dir: Path,
    query_results_path: Optional[Path] = None,
    audit_report_path: Optional[Path] = None,
    render_preview: bool = True,
    contract_answers_path: Optional[Path] = None,
    contract_answers: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    output_dir.mkdir(parents=True, exist_ok=True)
    kg = read_json(kg_path)
    kg_sha256 = sha256_file(kg_path)

    # Locate case.json via bootstrap_manifest.json or depth <= 4 recursive scan
    case_data: Dict[str, Any] = {}
    case_json_path = find_case_json_path(input_dir, work_dir=work_dir)
    if case_json_path and case_json_path.exists():
        try:
            case_data = read_json(case_json_path)
        except Exception:
            case_data = {}

    # Load optional --contract-answers JSON
    merged_contract_answers: Dict[str, Any] = {}
    if contract_answers_path and contract_answers_path.exists():
        loaded_ca = read_json(contract_answers_path)
        if isinstance(loaded_ca, dict):
            merged_contract_answers.update(loaded_ca)
    if isinstance(contract_answers, dict):
        merged_contract_answers.update(contract_answers)

    corpus_path = work_dir / "corpus_index.json"
    corpus_index = read_json(corpus_path) if corpus_path.exists() else None

    qr_path = query_results_path or (work_dir / "query_results.json")
    query_results = read_json(qr_path) if qr_path.exists() else None
    qr_sha256 = sha256_file(qr_path) if qr_path.exists() else None

    ar_path = audit_report_path or (work_dir / "audit_report.json")
    audit_report = read_json(ar_path) if ar_path.exists() else None

    # Auto re-run deterministic audit if audit_report is missing or stale (kg_sha256 / query_results_sha256 mismatch)
    audit_auto_rerun = False
    audit_stale_without_corpus = False
    audit_is_stale = (
        audit_report is None
        or audit_report.get("kg_sha256") != kg_sha256
        or (qr_sha256 is not None and audit_report.get("query_results_sha256") != qr_sha256)
    )
    if audit_is_stale:
        if corpus_path.exists():
            from audit_kg import run_audit

            audit_report = run_audit(
                kg_path=kg_path,
                corpus_index_path=corpus_path,
                work_dir=work_dir,
                query_results_path=qr_path if qr_path.exists() else None,
                require_queries=False,
            )
            audit_auto_rerun = True
        else:
            audit_stale_without_corpus = True

    xml_path = work_dir / "jats_xml_verification.json"
    xml_verif = read_json(xml_path) if xml_path.exists() else None

    inc_path = work_dir / "incremental_update_log.json"
    inc_log = read_json(inc_path) if inc_path.exists() else None

    # 1. Export cleaned canonical knowledge_graph.json (strip draft scaffold keys & template notes)
    clean_kg = _strip_draft_scaffold(kg)
    out_kg_path = output_dir / "knowledge_graph.json"
    write_json(out_kg_path, clean_kg)

    # 2. Export CSVs
    nodes_csv, edges_csv = _export_csvs(clean_kg, output_dir)

    # 3. Export valid GraphML XML (sanitized against XML 1.0 illegal control characters)
    graphml_path = _export_graphml(clean_kg, output_dir)

    # 4. Export Mermaid diagram
    mmd_path = _export_mermaid(clean_kg, output_dir)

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

    # 6. Optional rendered PNG preview (exception-isolated)
    preview_path: Optional[Path] = None
    if render_preview:
        preview_path = _export_preview_png(clean_kg, output_dir)
        if preview_path is not None:
            artifacts.append(preview_path.name)

    # 7. Comprehensive report markdown
    report_md = _render_kg_report(clean_kg, audit_report, query_results, xml_verif, inc_log)
    report_path = output_dir / "kg_report.md"
    write_text_utf8(report_path, report_md)
    artifacts.append(report_path.name)

    # 8. Build Topic #108 decoupled states, document_structure, verification ledger, and contract-checked result.json
    existing_res = None
    res_path = output_dir / "result.json"
    if res_path.exists():
        try:
            existing_res = read_json(res_path)
        except Exception:
            existing_res = None

    parse_status = _compute_parse_status(clean_kg, corpus_index)
    document_structure = _build_document_structure(clean_kg, corpus_index)

    raw_audit_passed = bool(audit_report and audit_report.get("passed") and not audit_stale_without_corpus)
    queries_count = len((query_results or {}).get("queries", []))

    num_trace = (audit_report or {}).get("numeric_traceability") or {
        "checked_edges": 0,
        "checked_numbers": 0,
        "matched_numbers": 0,
        "unmatched_count": 0,
        "status": "pass",
    }
    numeric_trace_ok = num_trace.get("status", "pass") == "pass" and int(num_trace.get("unmatched_count") or 0) == 0

    # Assemble honest uncertainty list
    uncertainty_items: List[str] = []
    for u in clean_kg.get("unreported_items") or []:
        uncertainty_items.append(str(u))
    for c in clean_kg.get("conflicts_and_uncertainties") or []:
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
    if audit_auto_rerun:
        change_records.append({
            "timestamp_utc": utc_now_iso(),
            "stage": "export_auto_audit",
            "action": f"Re-ran deterministic audit automatically on current kg_sha256={kg_sha256[:12]} (passed={raw_audit_passed}).",
        })

    sources_out = [
        {
            "source_id": p.get("source_id"),
            "role": p.get("role"),
            "doi": p.get("doi"),
            "title": p.get("title"),
            "authors": p.get("authors") or [],
            "year": p.get("year"),
            "license": p.get("license"),
            "source_hash": p.get("source_hash"),
            "location_type": p.get("location_type", "jats_paragraph_id"),
            "page_count": p.get("page_count") if p.get("location_type") == "pdf_page" else None,
            "xml_file": p.get("xml_file"),
        }
        for p in clean_kg.get("papers", [])
    ]

    provisional_updates: Dict[str, Any] = {
        "parse_status": parse_status,
        "case_status": "partial",
        "status": "partial",
        "status_reason": "Export verification in progress.",
        "missing_information": [],
        "sources": sources_out,
        "uncertainty": uncertainty_items,
        "change_records": change_records,
        "artifacts": artifacts,
        "document_structure": document_structure,
        "verification": {"status": "pass"},
        "audit_summary": {
            "passed": raw_audit_passed,
            "error_count": audit_report.get("error_count") if audit_report else None,
            "warning_count": audit_report.get("warning_count") if audit_report else None,
        },
        "kg_summary": {
            "independent_paper_count": len(clean_kg.get("papers", [])),
            "node_count": len(clean_kg.get("nodes", [])),
            "edge_count": len(clean_kg.get("edges", [])),
            "merge_decision_count": len(clean_kg.get("merge_decisions", [])),
            "non_merge_decision_count": len(clean_kg.get("non_merge_decisions", [])),
            "no_pdf_pages": bool((clean_kg.get("graph_metadata") or {}).get("no_pdf_pages", True)),
            "location_type": (clean_kg.get("graph_metadata") or {}).get("location_type", "jats_paragraph_id"),
        },
        "query_summary": {
            "total_queries_executed": queries_count,
            "query_ids": [q.get("query_id") for q in (query_results or {}).get("queries", [])],
            "query_statuses": {q.get("query_id"): q.get("answer_status") for q in (query_results or {}).get("queries", [])},
        },
        "knowledge_graph_file": "knowledge_graph.json",
        "query_results_file": "query_results.json" if query_results is not None else None,
        "report_file": "kg_report.md",
        "preview_image_file": preview_path.name if preview_path else None,
    }

    candidate_result = preserve_output_contract(
        case_data,
        provisional_updates,
        existing_result=existing_res,
        contract_answers=merged_contract_answers or None,
    )

    # Run two-tier placeholder leak gate across all declared output_contract fields
    contract_leaks = find_contract_placeholder_leaks(candidate_result, case_data)
    _, contract_specs = extract_contract_specs(case_data.get("output_contract") if isinstance(case_data, dict) else None)
    required_contract_count = sum(1 for sp in contract_specs.values() if not (isinstance(sp, dict) and sp.get("_optional")))

    # Build structured missing_information list
    missing_information: List[Dict[str, str]] = []
    for lk in contract_leaks:
        missing_information.append({
            "field": str(lk["field"]),
            "reason_code": str(lk["reason"]),
            "detail": f"Contract field '{lk['field']}' failed placeholder/completeness gate ({lk['reason']}: {lk.get('value_preview')}).",
        })
    if parse_status == "failed":
        missing_information.append({
            "field": "corpus_materials",
            "reason_code": "parse_failed",
            "detail": "Zero readable source paragraphs were extracted from input materials.",
        })
    if not raw_audit_passed:
        missing_information.append({
            "field": "audit_report",
            "reason_code": "audit_failed",
            "detail": "Deterministic KG audit failed or could not be verified against current knowledge graph.",
        })
    if queries_count < 3:
        missing_information.append({
            "field": "query_results",
            "reason_code": "insufficient_queries",
            "detail": f"Executed queries count is {queries_count} (< 3 required).",
        })
    for ps in document_structure.get("papers", []):
        sid = ps["source_id"]
        if not ps.get("doi"):
            missing_information.append({
                "field": f"papers.{sid}.doi",
                "reason_code": "not_reported_in_source",
                "detail": f"DOI was not reported in available source metadata for '{sid}'.",
            })

    # Build unified verification ledger (all 8 audit dims + numeric_traceability + output_contract_integrity + placeholder_leak_gate)
    audit_dims = [
        "dim1_provenance_and_metadata_isolation",
        "dim2_verbatim_quote_grounding",
        "dim3_cross_paper_coverage_and_multiformat_guard",
        "dim4_alignment_and_non_merge_discipline",
        "dim5_ontology_attribution_and_evidence_strength",
        "dim6_graph_structural_integrity",
        "dim7_query_coverage_and_grounding",
        "dim8_unreported_and_absent_modality_honesty",
    ]
    dim_breakdown = (audit_report or {}).get("dimension_breakdown") or {}
    checks: Dict[str, Dict[str, Any]] = {}
    for dname in audit_dims:
        dc = dim_breakdown.get(dname)
        if audit_report is None or audit_stale_without_corpus or dc is None:
            checks[dname] = {"status": "fail", "errors": None, "warnings": None}
        else:
            d_err = int(dc.get("errors") or 0)
            d_warn = int(dc.get("warnings") or 0)
            d_ok = d_err == 0
            if dname == "dim7_query_coverage_and_grounding" and queries_count < 3:
                d_ok = False
            entry: Dict[str, Any] = {"status": "pass" if d_ok else "fail", "errors": d_err, "warnings": d_warn}
            if dname == "dim7_query_coverage_and_grounding":
                entry["queries_executed"] = queries_count
            checks[dname] = entry

    numeric_check = {
        "status": "pass" if numeric_trace_ok else "fail",
        "checked_edges": int(num_trace.get("checked_edges") or 0),
        "checked_numbers": int(num_trace.get("checked_numbers") or 0),
        "matched_numbers": int(num_trace.get("matched_numbers") or 0),
        "unmatched_count": int(num_trace.get("unmatched_count") or 0),
    }
    contract_integrity_check = {
        "status": "pass" if not contract_leaks else "fail",
        "required_fields_count": required_contract_count,
        "leak_count": len(contract_leaks),
        "leaks": contract_leaks,
    }
    placeholder_gate_check = {
        "status": "pass" if not contract_leaks else "fail",
        "leak_count": len(contract_leaks),
        "leaked_fields": [lk["field"] for lk in contract_leaks],
    }

    checks["numeric_traceability"] = numeric_check
    checks["output_contract_integrity"] = contract_integrity_check
    checks["placeholder_leak_gate"] = placeholder_gate_check

    passed_checks = sum(1 for c in checks.values() if c.get("status") == "pass")
    total_checks = len(checks)
    verification_passed = (passed_checks == total_checks) and raw_audit_passed and (not contract_leaks) and (queries_count >= 3)

    verification: Dict[str, Any] = {
        "status": "pass" if verification_passed else "fail",
        "passed_checks": passed_checks,
        "total_checks": total_checks,
        "checks": checks,
        "numeric_traceability": numeric_check,
        "output_contract_integrity": contract_integrity_check,
        "placeholder_leak_gate": placeholder_gate_check,
    }

    # Anti-contradiction state resolution
    if verification_passed and parse_status != "failed":
        case_status = "completed"
    elif parse_status == "failed" and len(clean_kg.get("nodes", [])) == 0:
        case_status = "blocked"
    else:
        case_status = "partial"
    final_status = case_status

    status_reasons = []
    if not raw_audit_passed:
        status_reasons.append("Deterministic KG audit did not pass cleanly or was stale/not executed.")
    if queries_count < 3:
        status_reasons.append(f"Executed queries count is {queries_count} (< 3 required).")
    if not numeric_trace_ok:
        status_reasons.append(f"Numeric traceability flagged {numeric_check['unmatched_count']} unmatched quantitative value(s).")
    if contract_leaks:
        leaked_names = ", ".join(lk["field"] for lk in contract_leaks[:8])
        status_reasons.append(f"Output contract placeholder leak gate failed on {len(contract_leaks)} field(s): {leaked_names}.")
        uncertainty_items.append(
            f"[Output Contract Leak Gate]: {len(contract_leaks)} contract field(s) unfilled or leaked placeholder values ({leaked_names})."
        )
    if parse_status == "failed":
        status_reasons.append("Corpus parsing failed with zero extracted paragraphs.")

    status_reason = (
        "All 8 audit dimensions, numeric traceability, output_contract integrity, and >=3 grounded graph queries passed."
        if case_status == "completed"
        else "; ".join(status_reasons)
    )

    change_records.append({
        "timestamp_utc": utc_now_iso(),
        "stage": "export",
        "action": f"Exported knowledge_graph.json, CSVs, GraphML, Mermaid, kg_report.md{', kg_preview.png' if preview_path else ''}, and contract-validated result.json (case_status={case_status}, verification={verification['status']}).",
    })

    # Reset bool audit alias whenever verification or contract leak gate fails (zero contradiction!)
    effective_audit_passed = bool(raw_audit_passed and not contract_leaks and verification_passed)
    final_updates: Dict[str, Any] = {
        "parse_status": parse_status,
        "case_status": case_status,
        "status": final_status,
        "status_reason": status_reason,
        "missing_information": missing_information,
        "uncertainty": uncertainty_items,
        "change_records": change_records,
        "verification": verification,
        "audit_summary": {
            "passed": effective_audit_passed,
            "raw_kg_audit_passed": raw_audit_passed,
            "error_count": audit_report.get("error_count") if audit_report else None,
            "warning_count": audit_report.get("warning_count") if audit_report else None,
            "kg_sha256": kg_sha256,
            "auto_rerun": audit_auto_rerun,
        },
    }

    for k, v in final_updates.items():
        candidate_result[k] = v
    if isinstance(case_data, dict) and case_data.get("case_id") is not None:
        candidate_result["case_id"] = case_data["case_id"]
    candidate_result["updated_at_utc"] = utc_now_iso()

    write_json(res_path, candidate_result)
    return candidate_result


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Export Knowledge Graph artifacts and contract-compliant result.json.")
    parser.add_argument("--kg", type=Path, required=True)
    parser.add_argument("--input-dir", type=Path, default=DEFAULT_INPUT_DIR)
    parser.add_argument("--work-dir", type=Path, default=DEFAULT_WORK_DIR)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--query-results", type=Path, default=None)
    parser.add_argument("--audit-report", type=Path, default=None)
    parser.add_argument("--contract-answers", type=Path, default=None)
    parser.add_argument("--strict", action="store_true", help="Exit 1 if audit or output_contract leak gate fails (unless --allow-partial).")
    parser.add_argument("--allow-partial", action="store_true", help="Allow honest partial export with exit code 0.")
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
        contract_answers_path=args.contract_answers,
    )
    ver = res.get("verification") or {}
    print(
        f"[export] parse_status={res.get('parse_status')} case_status={res.get('case_status')} "
        f"verification={ver.get('status')} ({ver.get('passed_checks')}/{ver.get('total_checks')}) "
        f"artifacts={len(res['artifacts'])} preview={res.get('preview_image_file')} -> {args.output_dir / 'result.json'}"
    )
    export_ok = (ver.get("status") == "pass" and res.get("case_status") == "completed")
    if args.strict and not args.allow_partial and not export_ok:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
