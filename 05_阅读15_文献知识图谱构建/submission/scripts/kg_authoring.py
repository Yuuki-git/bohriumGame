#!/usr/bin/env python3
"""Zero-Friction Knowledge Graph Authoring & Deterministic Normalization Helpers.

Provides:
  1. normalize_kg (CLI: normalize-kg / snap-quotes):
     - Canonicalizes entity_type and relation_type aliases from references/ontology.json
       (without silently rewriting unknown fabricated relations or forbidden co-occurrence values).
     - Deterministically snaps minor punctuation/whitespace/linearization quote drift to exact
       verbatim substrings STRICTLY within the cited (source_id, paragraph_id) when similarity >= 0.90
       (NEVER fabricates quotes below threshold!).
     - Links JATS XML formula verification metadata (xml_verified=True + xml_formula_note) when the
       cited paragraph has XML-verified subscripts/superscripts/formulas.
     - Removes exact duplicate edges while retaining the richest qualifiers & logging change_records.
  2. merge_patch (CLI: merge-patch):
     - Cleanly merges paper-by-paper partial JSON patches into kg_draft.json without truncation risk.
  3. add_entity / add_edge / add_decision:
     - Targeted single-item CLI mutations for rapid self-correction.
"""

import sys

sys.dont_write_bytecode = True

import argparse
import copy
import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

from common import (
    DEFAULT_WORK_DIR,
    load_ontology,
    normalize_whitespace,
    read_json,
    snap_quote_to_paragraph,
    utc_now_iso,
    write_json,
)


def _canonicalize_token(val: str) -> str:
    return normalize_whitespace(str(val or "")).lower().replace("-", "_").replace(" ", "_")


def normalize_kg(
    kg_path: Path,
    corpus_index_path: Path,
    work_dir: Path,
    out_path: Optional[Path] = None,
    min_ratio: float = 0.90,
) -> Dict[str, Any]:
    """Deterministically normalize a KG JSON file and emit normalization_log.json."""
    kg = read_json(kg_path)
    corpus = read_json(corpus_index_path) if corpus_index_path.exists() else {}
    ontology = load_ontology()

    valid_entities = set(ontology["entity_types"].keys())
    valid_relations = set(ontology["relation_types"].keys())
    entity_aliases = {k.lower(): v for k, v in (ontology.get("entity_type_aliases") or {}).items()}
    relation_aliases = {k.lower(): v for k, v in (ontology.get("relation_type_aliases") or {}).items()}
    # Case-insensitive lookup for canonical names too
    entity_ci = {k.lower(): k for k in valid_entities}
    relation_ci = {k.lower(): k for k in valid_relations}

    paragraphs_by_key: Dict[str, Dict[str, Any]] = corpus.get("paragraphs_by_key", {})
    corpus_papers: Dict[str, Dict[str, Any]] = corpus.get("papers", {})
    default_loc = corpus.get("default_location_type", "jats_paragraph_id")

    sid_to_ident: Dict[str, str] = {}
    for sid, pinfo in corpus_papers.items():
        sid_to_ident[sid] = (pinfo.get("doi") or "").strip().lower() or (pinfo.get("source_hash") or "").strip().lower() or sid

    log: Dict[str, Any] = {
        "schema_version": "2.0.0",
        "normalized_at_utc": utc_now_iso(),
        "kg_path": str(kg_path),
        "entity_types_canonicalized": [],
        "relation_types_canonicalized": [],
        "quotes_snapped": [],
        "quotes_unsnapped_below_threshold": [],
        "xml_verified_refs_tagged": 0,
        "duplicate_edges_removed": [],
        "cross_paper_flags_synced": [],
    }

    def normalize_refs(owner_id: str, obj: Dict[str, Any]) -> Set[str]:
        refs = obj.get("evidence_refs")
        if not isinstance(refs, list):
            return set()
        idents: Set[str] = set()
        for r_idx, ref in enumerate(refs):
            if not isinstance(ref, dict):
                continue
            sid = str(ref.get("source_id") or "").strip()
            pid = str(ref.get("paragraph_id") or "").strip()
            quote = str(ref.get("evidence_quote") or "").strip()
            if not ref.get("location_type") and default_loc:
                ref["location_type"] = default_loc
            pkey = f"{sid}::{pid}"
            para = paragraphs_by_key.get(pkey)
            if not para:
                continue
            idents.add(sid_to_ident.get(sid, sid))

            # Deterministic quote snapping strictly inside that exact paragraph
            if quote:
                ok, snapped, mode, score = snap_quote_to_paragraph(
                    quote,
                    para.get("text", ""),
                    xml_annotated_text=para.get("xml_marked_text"),
                    xml_plain_text=para.get("xml_plain_text"),
                    min_ratio=min_ratio,
                )
                if ok and mode.startswith("snapped_verbatim:"):
                    log["quotes_snapped"].append({
                        "target": f"{owner_id}.evidence_refs[{r_idx}]",
                        "source_id": sid,
                        "paragraph_id": pid,
                        "before": quote,
                        "after": snapped,
                        "similarity": score,
                        "mode": mode,
                    })
                    ref["evidence_quote"] = snapped
                elif not ok:
                    log["quotes_unsnapped_below_threshold"].append({
                        "target": f"{owner_id}.evidence_refs[{r_idx}]",
                        "source_id": sid,
                        "paragraph_id": pid,
                        "quote": quote[:120],
                        "best_similarity": score,
                        "mode": mode,
                    })

            # Auto-link JATS XML formula verification metadata
            if para.get("xml_verified"):
                if not ref.get("xml_verified"):
                    ref["xml_verified"] = True
                    log["xml_verified_refs_tagged"] += 1
                if para.get("xml_linearization_differs") and para.get("xml_marked_text") and not ref.get("xml_formula_note"):
                    ref["xml_formula_note"] = f"Verified against {para.get('xml_file', 'JATS XML')} ({para.get('xml_paragraph_id', pid)})"
        return idents

    # 1. Normalize nodes
    for node in kg.get("nodes", []):
        if not isinstance(node, dict):
            continue
        nid = str(node.get("node_id") or "")
        etype_raw = str(node.get("entity_type") or "").strip()
        if etype_raw and etype_raw not in valid_entities:
            tok = _canonicalize_token(etype_raw)
            mapped = entity_ci.get(etype_raw.lower()) or entity_aliases.get(tok)
            if mapped:
                node["entity_type"] = mapped
                log["entity_types_canonicalized"].append({"node_id": nid, "from": etype_raw, "to": mapped})

        idents = normalize_refs(nid, node)
        if len(idents) >= 2 and not node.get("cross_paper"):
            node["cross_paper"] = True
            log["cross_paper_flags_synced"].append({"id": nid, "kind": "node", "cross_paper": True})

    # 2. Normalize edges & remove exact duplicates (retaining richest qualifiers/refs)
    seen_sigs: Dict[Tuple[str, str, str, str, str, str], int] = {}
    cleaned_edges: List[Dict[str, Any]] = []

    def edge_richness(e: Dict[str, Any]) -> Tuple[int, int]:
        qual_fields = ("conditions", "quantitative_value", "sample_size", "statistical_significance", "direction_or_aspect", "temporal_or_scope_qualifier")
        q_count = sum(1 for k in qual_fields if e.get(k) not in (None, ""))
        r_count = len(e.get("evidence_refs") or [])
        return (q_count, r_count)

    for edge in kg.get("edges", []):
        if not isinstance(edge, dict):
            continue
        eid = str(edge.get("edge_id") or "")
        rtype_raw = str(edge.get("relation_type") or "").strip()
        if rtype_raw and rtype_raw not in valid_relations:
            tok = _canonicalize_token(rtype_raw)
            mapped = relation_ci.get(rtype_raw.lower()) or relation_aliases.get(tok)
            if mapped:
                edge["relation_type"] = mapped
                log["relation_types_canonicalized"].append({"edge_id": eid, "from": rtype_raw, "to": mapped})

        idents = normalize_refs(eid, edge)
        if len(idents) >= 2 and not edge.get("cross_paper"):
            edge["cross_paper"] = True
            log["cross_paper_flags_synced"].append({"id": eid, "kind": "edge", "cross_paper": True})

        sids_str = ",".join(sorted({str(r.get("source_id") or "") for r in (edge.get("evidence_refs") or []) if isinstance(r, dict)}))
        cond_norm = normalize_whitespace(str(edge.get("conditions") or "")).lower()
        qval_norm = normalize_whitespace(str(edge.get("quantitative_value") or "")).lower()
        sig = (
            str(edge.get("source_node_id") or ""),
            str(edge.get("relation_type") or ""),
            str(edge.get("target_node_id") or ""),
            sids_str,
            cond_norm,
            qval_norm,
        )
        if sig in seen_sigs:
            prev_idx = seen_sigs[sig]
            prev_edge = cleaned_edges[prev_idx]
            if edge_richness(edge) > edge_richness(prev_edge):
                log["duplicate_edges_removed"].append({
                    "removed_edge_id": prev_edge.get("edge_id"),
                    "kept_edge_id": eid,
                    "reason": "exact_duplicate_replaced_by_richer_edge",
                })
                cleaned_edges[prev_idx] = edge
            else:
                log["duplicate_edges_removed"].append({
                    "removed_edge_id": eid,
                    "kept_edge_id": prev_edge.get("edge_id"),
                    "reason": "exact_duplicate_edge",
                })
            continue
        seen_sigs[sig] = len(cleaned_edges)
        cleaned_edges.append(edge)

    kg["edges"] = cleaned_edges

    # Log normalization into kg.change_records
    change_records = kg.setdefault("change_records", [])
    if isinstance(change_records, list):
        change_records.append({
            "timestamp_utc": utc_now_iso(),
            "stage": "normalize-kg",
            "action": (
                f"Normalized KG: canonicalized {len(log['entity_types_canonicalized'])} entity type(s) & "
                f"{len(log['relation_types_canonicalized'])} relation type(s), snapped {len(log['quotes_snapped'])} quote(s) "
                f"(ratio>={min_ratio}), tagged {log['xml_verified_refs_tagged']} XML-verified ref(s), "
                f"removed {len(log['duplicate_edges_removed'])} exact duplicate edge(s)."
            ),
        })

    dest = out_path or kg_path
    write_json(dest, kg)
    work_dir.mkdir(parents=True, exist_ok=True)
    write_json(work_dir / "normalization_log.json", log)
    return log


def merge_patch(
    kg_path: Path,
    patch_path: Path,
    out_path: Optional[Path] = None,
    overwrite_existing: bool = False,
) -> Dict[str, Any]:
    """Cleanly merge a partial KG JSON patch (e.g., per-paper extraction) into kg_draft.json."""
    kg = read_json(kg_path)
    patch = read_json(patch_path)

    kg.setdefault("nodes", [])
    kg.setdefault("edges", [])
    kg.setdefault("merge_decisions", [])
    kg.setdefault("non_merge_decisions", [])
    kg.setdefault("conflicts_and_uncertainties", [])
    kg.setdefault("unreported_items", [])

    if isinstance(patch.get("graph_metadata"), dict):
        gm = kg.setdefault("graph_metadata", {})
        for k, v in patch["graph_metadata"].items():
            if v not in (None, "") and (overwrite_existing or not gm.get(k)):
                gm[k] = v

    nodes_by_id = {str(n["node_id"]): i for i, n in enumerate(kg["nodes"]) if isinstance(n, dict) and n.get("node_id")}
    edges_by_id = {str(e["edge_id"]): i for i, e in enumerate(kg["edges"]) if isinstance(e, dict) and e.get("edge_id")}

    stats = {
        "nodes_added": 0,
        "nodes_merged_refs": 0,
        "edges_added": 0,
        "edges_updated": 0,
        "merge_decisions_added": 0,
        "non_merge_decisions_added": 0,
        "conflicts_added": 0,
        "unreported_added": 0,
    }

    for n in patch.get("nodes") or []:
        if not isinstance(n, dict) or not n.get("node_id"):
            continue
        nid = str(n["node_id"])
        if nid not in nodes_by_id:
            nodes_by_id[nid] = len(kg["nodes"])
            kg["nodes"].append(copy.deepcopy(n))
            stats["nodes_added"] += 1
        elif overwrite_existing:
            kg["nodes"][nodes_by_id[nid]] = copy.deepcopy(n)
            stats["nodes_merged_refs"] += 1
        else:
            existing = kg["nodes"][nodes_by_id[nid]]
            # Merge aliases and evidence_refs seamlessly (supports building a cross-paper node across 2 patches!)
            ex_aliases = list(existing.get("aliases") or [])
            for a in n.get("aliases") or []:
                if a and a not in ex_aliases and a != existing.get("canonical_name"):
                    ex_aliases.append(a)
            existing["aliases"] = ex_aliases
            ex_refs = list(existing.get("evidence_refs") or [])
            ex_sigs = {(r.get("source_id"), r.get("paragraph_id"), r.get("evidence_quote")) for r in ex_refs if isinstance(r, dict)}
            for r in n.get("evidence_refs") or []:
                if isinstance(r, dict):
                    sig = (r.get("source_id"), r.get("paragraph_id"), r.get("evidence_quote"))
                    if sig not in ex_sigs:
                        ex_refs.append(copy.deepcopy(r))
                        ex_sigs.add(sig)
            existing["evidence_refs"] = ex_refs
            sids = {r.get("source_id") for r in ex_refs if isinstance(r, dict) and r.get("source_id")}
            if len(sids) >= 2:
                existing["cross_paper"] = True
            stats["nodes_merged_refs"] += 1

    for e in patch.get("edges") or []:
        if not isinstance(e, dict) or not e.get("edge_id"):
            continue
        eid = str(e["edge_id"])
        if eid not in edges_by_id:
            edges_by_id[eid] = len(kg["edges"])
            kg["edges"].append(copy.deepcopy(e))
            stats["edges_added"] += 1
        elif overwrite_existing:
            kg["edges"][edges_by_id[eid]] = copy.deepcopy(e)
            stats["edges_updated"] += 1

    existing_md_ids = {str(d.get("decision_id")) for d in kg["merge_decisions"] if isinstance(d, dict)}
    for md in patch.get("merge_decisions") or []:
        if isinstance(md, dict) and str(md.get("decision_id")) not in existing_md_ids:
            kg["merge_decisions"].append(copy.deepcopy(md))
            existing_md_ids.add(str(md.get("decision_id")))
            stats["merge_decisions_added"] += 1

    existing_nmd_ids = {str(d.get("decision_id")) for d in kg["non_merge_decisions"] if isinstance(d, dict)}
    for nmd in patch.get("non_merge_decisions") or []:
        if isinstance(nmd, dict) and str(nmd.get("decision_id")) not in existing_nmd_ids:
            kg["non_merge_decisions"].append(copy.deepcopy(nmd))
            existing_nmd_ids.add(str(nmd.get("decision_id")))
            stats["non_merge_decisions_added"] += 1

    for c in patch.get("conflicts_and_uncertainties") or []:
        if c not in kg["conflicts_and_uncertainties"]:
            kg["conflicts_and_uncertainties"].append(copy.deepcopy(c))
            stats["conflicts_added"] += 1

    for u in patch.get("unreported_items") or []:
        if u not in kg["unreported_items"]:
            kg["unreported_items"].append(u)
            stats["unreported_added"] += 1

    kg.setdefault("change_records", []).append({
        "timestamp_utc": utc_now_iso(),
        "stage": "merge-patch",
        "action": f"Merged patch '{patch_path.name}': +{stats['nodes_added']} nodes ({stats['nodes_merged_refs']} merged refs), +{stats['edges_added']} edges, +{stats['merge_decisions_added']} merges, +{stats['non_merge_decisions_added']} non-merges.",
    })

    write_json(out_path or kg_path, kg)
    return stats


def add_entity_cli(kg_path: Path, entity_json: str) -> Dict[str, Any]:
    kg = read_json(kg_path)
    obj = json.loads(entity_json)
    if not isinstance(obj, dict) or not obj.get("node_id"):
        raise ValueError("Entity JSON must be an object containing 'node_id'.")
    kg.setdefault("nodes", [])
    existing_idx = next((i for i, n in enumerate(kg["nodes"]) if isinstance(n, dict) and n.get("node_id") == obj["node_id"]), None)
    if existing_idx is not None:
        kg["nodes"][existing_idx] = obj
        action = "updated"
    else:
        kg["nodes"].append(obj)
        action = "added"
    write_json(kg_path, kg)
    return {"action": action, "node_id": obj["node_id"], "total_nodes": len(kg["nodes"])}


def add_edge_cli(kg_path: Path, edge_json: str) -> Dict[str, Any]:
    kg = read_json(kg_path)
    obj = json.loads(edge_json)
    if not isinstance(obj, dict) or not obj.get("edge_id"):
        raise ValueError("Edge JSON must be an object containing 'edge_id'.")
    kg.setdefault("edges", [])
    existing_idx = next((i for i, e in enumerate(kg["edges"]) if isinstance(e, dict) and e.get("edge_id") == obj["edge_id"]), None)
    if existing_idx is not None:
        kg["edges"][existing_idx] = obj
        action = "updated"
    else:
        kg["edges"].append(obj)
        action = "added"
    write_json(kg_path, kg)
    return {"action": action, "edge_id": obj["edge_id"], "total_edges": len(kg["edges"])}


def add_decision_cli(kg_path: Path, kind: str, decision_json: str) -> Dict[str, Any]:
    kg = read_json(kg_path)
    obj = json.loads(decision_json)
    if not isinstance(obj, dict):
        raise ValueError("Decision JSON must be an object.")
    target_key = "merge_decisions" if kind == "merge" else "non_merge_decisions"
    kg.setdefault(target_key, [])
    did = obj.get("decision_id")
    existing_idx = next((i for i, d in enumerate(kg[target_key]) if isinstance(d, dict) and did and d.get("decision_id") == did), None)
    if existing_idx is not None:
        kg[target_key][existing_idx] = obj
        action = "updated"
    else:
        kg[target_key].append(obj)
        action = "added"
    write_json(kg_path, kg)
    return {"action": action, "kind": kind, "decision_id": did, "total": len(kg[target_key])}


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Knowledge Graph authoring & deterministic normalization helpers.")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_norm = sub.add_parser("normalize-kg")
    p_norm.add_argument("--kg", type=Path, required=True)
    p_norm.add_argument("--corpus-index", type=Path, default=None)
    p_norm.add_argument("--work-dir", type=Path, default=DEFAULT_WORK_DIR)
    p_norm.add_argument("--out", type=Path, default=None)
    p_norm.add_argument("--min-ratio", type=float, default=0.90)

    p_mp = sub.add_parser("merge-patch")
    p_mp.add_argument("--kg", type=Path, required=True)
    p_mp.add_argument("--patch", type=Path, required=True)
    p_mp.add_argument("--out", type=Path, default=None)
    p_mp.add_argument("--overwrite-existing", action="store_true")

    p_ae = sub.add_parser("add-entity")
    p_ae.add_argument("--kg", type=Path, required=True)
    p_ae.add_argument("--json", required=True)

    p_aed = sub.add_parser("add-edge")
    p_aed.add_argument("--kg", type=Path, required=True)
    p_aed.add_argument("--json", required=True)

    p_ad = sub.add_parser("add-decision")
    p_ad.add_argument("--kg", type=Path, required=True)
    p_ad.add_argument("--kind", choices=["merge", "non-merge"], required=True)
    p_ad.add_argument("--json", required=True)

    args = parser.parse_args(argv)
    if args.cmd == "normalize-kg":
        cidx = args.corpus_index or (args.work_dir / "corpus_index.json")
        log = normalize_kg(args.kg, cidx, args.work_dir, out_path=args.out, min_ratio=args.min_ratio)
        print(
            f"[normalize-kg] snapped_quotes={len(log['quotes_snapped'])} unsnapped={len(log['quotes_unsnapped_below_threshold'])} "
            f"rel_aliases={len(log['relation_types_canonicalized'])} ent_aliases={len(log['entity_types_canonicalized'])} "
            f"dup_edges_removed={len(log['duplicate_edges_removed'])} xml_tagged={log['xml_verified_refs_tagged']}"
        )
        return 0
    if args.cmd == "merge-patch":
        st = merge_patch(args.kg, args.patch, out_path=args.out, overwrite_existing=args.overwrite_existing)
        print(f"[merge-patch] {st}")
        return 0
    if args.cmd == "add-entity":
        print(f"[add-entity] {add_entity_cli(args.kg, args.json)}")
        return 0
    if args.cmd == "add-edge":
        print(f"[add-edge] {add_edge_cli(args.kg, args.json)}")
        return 0
    if args.cmd == "add-decision":
        print(f"[add-decision] {add_decision_cli(args.kg, args.kind, args.json)}")
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
