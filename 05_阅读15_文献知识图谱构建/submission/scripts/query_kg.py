#!/usr/bin/env python3
"""Stage 5: Pure-Python Deterministic Knowledge Graph Query Engine (zero networkx dependency).

Supports:
  - neighbors / ego subgraph extraction
  - shortest_path / all_paths (BFS/DFS up to max hops with optional relation filters)
  - cross_paper_compare (aligned canonical nodes + non_merge guarded counterparts across independent papers)
  - conflict_and_condition_audit (contradicts edges + cross-paper quantitative/condition divergences)
  - pattern_query (structured subject_type / relation_type / object_type / source_id filter)
  - gap_check (honest check for missing links or absent-modality questions -> undetermined_or_unreported)
  - run-default-suite (automatically runs >= 4 domain-adapted scientific queries + gap honesty check)
  - run-spec (executes custom JSON query specs, e.g., extracted from task.md)
"""

import sys

sys.dont_write_bytecode = True

import argparse
from collections import defaultdict, deque
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

from common import (
    DEFAULT_WORK_DIR,
    canonical_key,
    normalize_whitespace,
    read_json,
    utc_now_iso,
    write_json,
    write_text_utf8,
)


class GraphIndex:
    """Lightweight pure-Python indexed view over a Knowledge Graph JSON."""

    def __init__(self, kg: Dict[str, Any]) -> None:
        self.kg = kg
        self.nodes: Dict[str, Dict[str, Any]] = {}
        self.edges: Dict[str, Dict[str, Any]] = {}
        self.out_adj: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
        self.in_adj: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
        self.undirected_adj: Dict[str, List[Tuple[str, Dict[str, Any], str]]] = defaultdict(list)
        self.name_to_ids: Dict[str, List[str]] = defaultdict(list)

        for n in kg.get("nodes", []):
            if not isinstance(n, dict) or not n.get("node_id"):
                continue
            nid = str(n["node_id"])
            self.nodes[nid] = n
            for nm in [n.get("canonical_name", "")] + list(n.get("aliases") or []):
                ck = canonical_key(str(nm))
                if ck and nid not in self.name_to_ids[ck]:
                    self.name_to_ids[ck].append(nid)

        for e in kg.get("edges", []):
            if not isinstance(e, dict) or not e.get("edge_id"):
                continue
            eid = str(e["edge_id"])
            src = str(e.get("source_node_id") or "")
            tgt = str(e.get("target_node_id") or "")
            if src not in self.nodes or tgt not in self.nodes:
                continue
            self.edges[eid] = e
            self.out_adj[src].append(e)
            self.in_adj[tgt].append(e)
            self.undirected_adj[src].append((tgt, e, "out"))
            self.undirected_adj[tgt].append((src, e, "in"))

    def resolve_node(self, query_str: str) -> Optional[str]:
        if query_str in self.nodes:
            return query_str
        ck = canonical_key(query_str)
        if ck in self.name_to_ids:
            return self.name_to_ids[ck][0]
        # Substring fallback
        for nid, n in self.nodes.items():
            if ck and ck in canonical_key(str(n.get("canonical_name") or "")):
                return nid
            for al in n.get("aliases") or []:
                if ck and ck in canonical_key(str(al)):
                    return nid
        return None

    def collect_evidence(self, node_ids: List[str], edge_ids: List[str]) -> List[Dict[str, Any]]:
        seen: Set[Tuple[str, str, str]] = set()
        evidence: List[Dict[str, Any]] = []

        def add_from(obj: Dict[str, Any], owner_type: str, owner_id: str) -> None:
            for ref in obj.get("evidence_refs") or []:
                if not isinstance(ref, dict):
                    continue
                sid = str(ref.get("source_id") or "")
                pid = str(ref.get("paragraph_id") or "")
                quote = str(ref.get("evidence_quote") or "")
                key = (sid, pid, quote)
                if key in seen:
                    continue
                seen.add(key)
                evidence.append({
                    "owner_type": owner_type,
                    "owner_id": owner_id,
                    "source_id": sid,
                    "paragraph_id": pid,
                    "location_type": ref.get("location_type", "jats_paragraph_id"),
                    "evidence_quote": quote,
                })

        for eid in edge_ids:
            if eid in self.edges:
                add_from(self.edges[eid], "edge", eid)
        for nid in node_ids:
            if nid in self.nodes:
                add_from(self.nodes[nid], "node", nid)
        return evidence

    def node_source_ids(self, nid: str) -> Set[str]:
        n = self.nodes.get(nid, {})
        return {str(r.get("source_id")) for r in (n.get("evidence_refs") or []) if isinstance(r, dict) and r.get("source_id")}

    def edge_source_ids(self, eid: str) -> Set[str]:
        e = self.edges.get(eid, {})
        return {str(r.get("source_id")) for r in (e.get("evidence_refs") or []) if isinstance(r, dict) and r.get("source_id")}


def query_neighbors(
    g: GraphIndex,
    seed: str,
    hops: int = 1,
    query_id: str = "Q_neighbors",
    question: Optional[str] = None,
) -> Dict[str, Any]:
    start_id = g.resolve_node(seed)
    qtext = question or f"Retrieve {hops}-hop ego subgraph and evidence around '{seed}'."
    if not start_id:
        return {
            "query_id": query_id,
            "query_type": "neighbors",
            "question": qtext,
            "parameters": {"seed": seed, "hops": hops},
            "answer_status": "undetermined_or_unreported",
            "summary": f"Entity '{seed}' was not found in the knowledge graph.",
            "result_subgraph": {"node_ids": [], "edge_ids": [], "nodes": [], "edges": []},
            "supporting_evidence": [],
            "undetermined_or_unreported": [f"No node matching '{seed}' is grounded in the provided literature bundle."],
        }

    visited_nodes: Set[str] = {start_id}
    visited_edges: Set[str] = set()
    queue: deque = deque([(start_id, 0)])
    while queue:
        cur, dist = queue.popleft()
        if dist >= hops:
            continue
        for nxt, edge, _ in g.undirected_adj.get(cur, []):
            visited_edges.add(str(edge["edge_id"]))
            if nxt not in visited_nodes:
                visited_nodes.add(nxt)
                queue.append((nxt, dist + 1))

    nids = sorted(visited_nodes)
    eids = sorted(visited_edges)
    ev = g.collect_evidence(nids, eids)
    return {
        "query_id": query_id,
        "query_type": "neighbors",
        "question": qtext,
        "parameters": {"seed": seed, "resolved_node_id": start_id, "hops": hops},
        "answer_status": "answered" if eids else "partially_answered",
        "summary": f"Found {len(nids)} node(s) and {len(eids)} edge(s) within {hops} hop(s) of '{g.nodes[start_id]['canonical_name']}'.",
        "result_subgraph": {
            "node_ids": nids,
            "edge_ids": eids,
            "nodes": [{"node_id": nid, "canonical_name": g.nodes[nid]["canonical_name"], "entity_type": g.nodes[nid]["entity_type"]} for nid in nids],
            "edges": [
                {
                    "edge_id": eid,
                    "source_node_id": g.edges[eid]["source_node_id"],
                    "relation_type": g.edges[eid]["relation_type"],
                    "target_node_id": g.edges[eid]["target_node_id"],
                    "conditions": g.edges[eid].get("conditions"),
                    "quantitative_value": g.edges[eid].get("quantitative_value"),
                }
                for eid in eids
            ],
        },
        "supporting_evidence": ev,
        "undetermined_or_unreported": [
            "Relationships beyond the extracted text statements or absent from supplementary/raw datasets are not inferred."
        ],
    }


def query_paths(
    g: GraphIndex,
    source_query: str,
    target_query: str,
    max_hops: int = 4,
    directed: bool = False,
    relation_filter: Optional[List[str]] = None,
    query_id: str = "Q_path",
    question: Optional[str] = None,
) -> Dict[str, Any]:
    src_id = g.resolve_node(source_query)
    tgt_id = g.resolve_node(target_query)
    qtext = question or f"Find multi-hop evidence paths (<= {max_hops} hops) connecting '{source_query}' and '{target_query}'."

    if not src_id or not tgt_id:
        missing = [x for x, rid in [(source_query, src_id), (target_query, tgt_id)] if not rid]
        return {
            "query_id": query_id,
            "query_type": "multi_hop_path",
            "question": qtext,
            "parameters": {"source": source_query, "target": target_query, "max_hops": max_hops, "directed": directed},
            "answer_status": "undetermined_or_unreported",
            "summary": f"Cannot compute path because entity/entities {missing} are not present in the graph.",
            "paths": [],
            "result_subgraph": {"node_ids": [], "edge_ids": [], "nodes": [], "edges": []},
            "supporting_evidence": [],
            "undetermined_or_unreported": [f"Missing entity(ies) in corpus text: {', '.join(missing)}."],
        }

    if src_id == tgt_id:
        sids = sorted(g.node_source_ids(src_id))
        return {
            "query_id": query_id,
            "query_type": "multi_hop_path",
            "question": qtext,
            "parameters": {"source": src_id, "target": tgt_id, "max_hops": max_hops, "directed": directed},
            "answer_status": "answered",
            "summary": f"Source and target resolve to the same canonical node '{g.nodes[src_id]['canonical_name']}' (0 hops).",
            "paths": [
                {
                    "hop_count": 0,
                    "spans_papers": sids,
                    "is_cross_paper_chain": len(sids) >= 2,
                    "steps": [],
                }
            ],
            "result_subgraph": {
                "node_ids": [src_id],
                "edge_ids": [],
                "nodes": [{"node_id": src_id, "canonical_name": g.nodes[src_id]["canonical_name"], "entity_type": g.nodes[src_id]["entity_type"]}],
                "edges": [],
            },
            "supporting_evidence": g.collect_evidence([src_id], []),
            "undetermined_or_unreported": [],
        }

    rel_set = set(relation_filter) if relation_filter else None
    found_paths: List[List[Tuple[str, Optional[str], Optional[str]]]] = []
    # Bounded level-order BFS guarantees true shortest paths by hop count first.
    # Queue item: (current_node_id, path_list, visited_set)
    queue: deque = deque([(src_id, [(src_id, None, None)], {src_id})])
    expansions = 0
    max_expansions = 2500
    max_paths = 10

    while queue and len(found_paths) < max_paths and expansions < max_expansions:
        cur, path, visited = queue.popleft()
        hops_so_far = len(path) - 1
        if hops_so_far >= max_hops:
            continue
        expansions += 1

        if directed:
            neighbors = [(str(e["target_node_id"]), e, "out") for e in g.out_adj.get(cur, [])]
        else:
            neighbors = g.undirected_adj.get(cur, [])

        for nxt, e, direction in neighbors:
            if rel_set and e.get("relation_type") not in rel_set:
                continue
            if nxt in visited:
                continue
            new_path = path + [(nxt, str(e["edge_id"]), direction)]
            if nxt == tgt_id:
                found_paths.append(new_path)
                if len(found_paths) >= max_paths:
                    break
            elif hops_so_far + 1 < max_hops:
                queue.append((nxt, new_path, visited | {nxt}))

    found_paths.sort(key=len)

    if not found_paths:
        uniq_nids = sorted({src_id, tgt_id})
        return {
            "query_id": query_id,
            "query_type": "multi_hop_path",
            "question": qtext,
            "parameters": {"source": src_id, "target": tgt_id, "max_hops": max_hops, "directed": directed},
            "answer_status": "undetermined_or_unreported",
            "summary": f"No grounded path within {max_hops} hop(s) connects '{g.nodes[src_id]['canonical_name']}' and '{g.nodes[tgt_id]['canonical_name']}'.",
            "paths": [],
            "result_subgraph": {
                "node_ids": uniq_nids,
                "edge_ids": [],
                "nodes": [{"node_id": nid, "canonical_name": g.nodes[nid]["canonical_name"], "entity_type": g.nodes[nid]["entity_type"]} for nid in uniq_nids],
                "edges": [],
            },
            "supporting_evidence": [],
            "undetermined_or_unreported": [
                f"No direct or multi-hop textual evidence within {max_hops} hops links '{g.nodes[src_id]['canonical_name']}' to '{g.nodes[tgt_id]['canonical_name']}'."
            ],
        }

    nids: Set[str] = set()
    eids: Set[str] = set()
    formatted_paths: List[Dict[str, Any]] = []
    for p in found_paths[:5]:
        hops_desc = []
        p_sids: Set[str] = set()
        for step_idx in range(1, len(p)):
            prev_nid = p[step_idx - 1][0]
            cur_nid, eid, direction = p[step_idx]
            nids.update([prev_nid, cur_nid])
            if eid:
                eids.add(eid)
                edge = g.edges[eid]
                p_sids.update(g.edge_source_ids(eid))
                hops_desc.append({
                    "from_node_id": prev_nid,
                    "from_name": g.nodes[prev_nid]["canonical_name"],
                    "edge_id": eid,
                    "relation_type": edge["relation_type"],
                    "direction": direction,
                    "to_node_id": cur_nid,
                    "to_name": g.nodes[cur_nid]["canonical_name"],
                    "conditions": edge.get("conditions"),
                    "quantitative_value": edge.get("quantitative_value"),
                    "source_ids": sorted(g.edge_source_ids(eid)),
                })
        formatted_paths.append({
            "hop_count": len(hops_desc),
            "spans_papers": sorted(p_sids),
            "is_cross_paper_chain": len(p_sids) >= 2,
            "steps": hops_desc,
        })

    nid_list = sorted(nids)
    eid_list = sorted(eids)
    return {
        "query_id": query_id,
        "query_type": "multi_hop_path",
        "question": qtext,
        "parameters": {"source": src_id, "target": tgt_id, "max_hops": max_hops, "directed": directed},
        "answer_status": "answered",
        "summary": f"Found {len(formatted_paths)} grounded path(s) (shortest={formatted_paths[0]['hop_count']} hops) between '{g.nodes[src_id]['canonical_name']}' and '{g.nodes[tgt_id]['canonical_name']}'.",
        "paths": formatted_paths,
        "result_subgraph": {
            "node_ids": nid_list,
            "edge_ids": eid_list,
            "nodes": [{"node_id": nid, "canonical_name": g.nodes[nid]["canonical_name"], "entity_type": g.nodes[nid]["entity_type"]} for nid in nid_list],
            "edges": [{"edge_id": eid, "source_node_id": g.edges[eid]["source_node_id"], "relation_type": g.edges[eid]["relation_type"], "target_node_id": g.edges[eid]["target_node_id"]} for eid in eid_list],
        },
        "supporting_evidence": g.collect_evidence(nid_list, eid_list),
        "undetermined_or_unreported": [
            "Cross-paper chains represent structural bridges through shared canonical concepts/metrics, NOT experimental equivalence across distinct conditions or samples."
        ],
    }


def query_cross_paper_compare(
    g: GraphIndex,
    query_id: str = "Q1_cross_paper_alignment",
    question: Optional[str] = None,
) -> Dict[str, Any]:
    qtext = question or (
        "Which canonical entities align across independent papers, and which shared-term instances "
        "were intentionally kept separate (non-merged) due to different physical samples, cohorts, or experimental conditions?"
    )
    aligned_nodes: List[Dict[str, Any]] = []
    nids: Set[str] = set()
    eids: Set[str] = set()

    for nid, n in g.nodes.items():
        sids = sorted(g.node_source_ids(nid))
        if len(sids) >= 2:
            nids.add(nid)
            incident_by_paper: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
            for nxt, e, direction in g.undirected_adj.get(nid, []):
                eid = str(e["edge_id"])
                eids.add(eid)
                nids.add(nxt)
                for esid in sorted(g.edge_source_ids(eid)):
                    incident_by_paper[esid].append({
                        "edge_id": eid,
                        "relation_type": e["relation_type"],
                        "direction": direction,
                        "neighbor_node_id": nxt,
                        "neighbor_name": g.nodes[nxt]["canonical_name"],
                        "conditions": e.get("conditions"),
                        "quantitative_value": e.get("quantitative_value"),
                    })
            aligned_nodes.append({
                "node_id": nid,
                "canonical_name": n["canonical_name"],
                "entity_type": n["entity_type"],
                "aliases": n.get("aliases") or [],
                "source_ids": sids,
                "incident_relations_by_paper": dict(incident_by_paper),
            })

    merge_decs = list(g.kg.get("merge_decisions") or [])
    non_merge_decs = list(g.kg.get("non_merge_decisions") or [])
    for nmd in non_merge_decs:
        for pnid in nmd.get("node_ids") or []:
            if pnid in g.nodes:
                nids.add(pnid)
                for _, e, _ in g.undirected_adj.get(pnid, []):
                    eids.add(str(e["edge_id"]))

    nid_list = sorted(nids)
    eid_list = sorted(eids)
    status = "answered" if (aligned_nodes or non_merge_decs) else "undetermined_or_unreported"
    undetermined = []
    if not aligned_nodes:
        undetermined.append("No identical canonical concept was directly aligned across >=2 independent papers.")
    if not non_merge_decs:
        undetermined.append("No non_merge_decisions were recorded; check whether any generic terms hide distinct samples/conditions.")
    undetermined.append("Aligned canonical methods/metrics do NOT imply identical experimental protocols, physical samples, or directly poolable numerical outcomes across papers.")

    return {
        "query_id": query_id,
        "query_type": "cross_paper_compare",
        "question": qtext,
        "parameters": {},
        "answer_status": status,
        "summary": (
            f"Identified {len(aligned_nodes)} cross-paper aligned canonical node(s) ({len(merge_decs)} recorded merge decision(s)) "
            f"and {len(non_merge_decs)} explicitly guarded non-merge decision(s) preventing improper sample/condition collapse."
        ),
        "aligned_canonical_nodes": aligned_nodes,
        "merge_decisions": merge_decs,
        "non_merge_decisions": non_merge_decs,
        "result_subgraph": {
            "node_ids": nid_list,
            "edge_ids": eid_list,
            "nodes": [{"node_id": nid, "canonical_name": g.nodes[nid]["canonical_name"], "entity_type": g.nodes[nid]["entity_type"]} for nid in nid_list],
            "edges": [{"edge_id": eid, "source_node_id": g.edges[eid]["source_node_id"], "relation_type": g.edges[eid]["relation_type"], "target_node_id": g.edges[eid]["target_node_id"]} for eid in eid_list],
        },
        "supporting_evidence": g.collect_evidence(nid_list, eid_list),
        "undetermined_or_unreported": undetermined,
    }


def query_conflicts_and_conditions(
    g: GraphIndex,
    query_id: str = "Q3_conflicts_and_conditions",
    question: Optional[str] = None,
) -> Dict[str, Any]:
    qtext = question or (
        "Where do papers exhibit contradicting claims, condition-dependent divergences, "
        "or distinct quantitative results on shared metrics, and what conditions separate them?"
    )
    contradiction_edges: List[Dict[str, Any]] = []
    metric_divergences: List[Dict[str, Any]] = []
    nids: Set[str] = set()
    eids: Set[str] = set()

    for eid, e in g.edges.items():
        if e.get("relation_type") == "contradicts":
            eids.add(eid)
            nids.update([e["source_node_id"], e["target_node_id"]])
            contradiction_edges.append({
                "edge_id": eid,
                "source_node": g.nodes[e["source_node_id"]]["canonical_name"],
                "target_node": g.nodes[e["target_node_id"]]["canonical_name"],
                "conditions": e.get("conditions"),
                "source_ids": sorted(g.edge_source_ids(eid)),
                "notes": e.get("notes"),
            })

    # Find metrics measured across >=2 distinct papers (preserve separate conditions/values!)
    for nid, n in g.nodes.items():
        if n.get("entity_type") != "Metric":
            continue
        measurements = []
        papers_touching: Set[str] = set()
        for other_nid, e, _ in g.undirected_adj.get(nid, []):
            if e.get("relation_type") in ("measured_by", "outperforms", "compared_with"):
                esids = sorted(g.edge_source_ids(str(e["edge_id"])))
                papers_touching.update(esids)
                measurements.append({
                    "edge_id": e["edge_id"],
                    "subject_node_id": other_nid,
                    "subject_name": g.nodes[other_nid]["canonical_name"],
                    "relation_type": e["relation_type"],
                    "quantitative_value": e.get("quantitative_value"),
                    "conditions": e.get("conditions"),
                    "source_ids": esids,
                })
        if len(papers_touching) >= 2:
            nids.add(nid)
            for m in measurements:
                eids.add(m["edge_id"])
                nids.add(m["subject_node_id"])
            metric_divergences.append({
                "metric_node_id": nid,
                "metric_name": n["canonical_name"],
                "papers_reporting": sorted(papers_touching),
                "paper_specific_measurements": measurements,
                "caution": "Measurements come from independent papers under distinct conditions/samples and MUST NOT be averaged or collapsed.",
            })

    declared_conflicts = list(g.kg.get("conflicts_and_uncertainties") or [])
    extra_evidence: List[Dict[str, Any]] = []
    for c_idx, citem in enumerate(declared_conflicts):
        if not isinstance(citem, dict):
            continue
        cid = str(citem.get("conflict_id") or f"conflict_{c_idx + 1}")
        found_direct_ref = False
        # Extract referenced node_ids / edge_ids directly from declared conflict
        for nk in ("node_ids", "nodes"):
            val = citem.get(nk)
            if isinstance(val, list):
                for cnid in val:
                    if str(cnid) in g.nodes:
                        nids.add(str(cnid))
                        found_direct_ref = True
        for single_nk in ("node_id", "subject_node_id", "target_node_id"):
            cnid = citem.get(single_nk)
            if cnid and str(cnid) in g.nodes:
                nids.add(str(cnid))
                found_direct_ref = True
        for ek in ("edge_ids", "edges"):
            val = citem.get(ek)
            if isinstance(val, list):
                for ceid in val:
                    ceid_s = str(ceid)
                    if ceid_s in g.edges:
                        eids.add(ceid_s)
                        nids.update([g.edges[ceid_s]["source_node_id"], g.edges[ceid_s]["target_node_id"]])
                        found_direct_ref = True
        if citem.get("edge_id") and str(citem["edge_id"]) in g.edges:
            ceid_s = str(citem["edge_id"])
            eids.add(ceid_s)
            nids.update([g.edges[ceid_s]["source_node_id"], g.edges[ceid_s]["target_node_id"]])
            found_direct_ref = True

        # Extract inline evidence_refs if attached to the conflict object
        for ref in citem.get("evidence_refs") or []:
            if isinstance(ref, dict) and ref.get("source_id") and ref.get("paragraph_id") and ref.get("evidence_quote"):
                extra_evidence.append({
                    "owner_type": "conflict",
                    "owner_id": cid,
                    "source_id": str(ref.get("source_id")),
                    "paragraph_id": str(ref.get("paragraph_id")),
                    "location_type": ref.get("location_type", "jats_paragraph_id"),
                    "evidence_quote": str(ref.get("evidence_quote")),
                })
                found_direct_ref = True

        # Fallback: match paragraph_ids mentioned on the conflict (or its summary) against grounded KG nodes/edges for its source_ids
        if not found_direct_ref:
            c_sids = {str(s) for s in (citem.get("source_ids") or []) if s}
            c_pids = {str(p) for p in (citem.get("paragraph_ids") or []) if p}
            c_text = str(citem.get("summary") or citem.get("description") or "")
            if c_sids or c_pids:
                for eid, e in g.edges.items():
                    for ref in e.get("evidence_refs") or []:
                        if not isinstance(ref, dict):
                            continue
                        rsid = str(ref.get("source_id") or "")
                        rpid = str(ref.get("paragraph_id") or "")
                        if c_sids and rsid not in c_sids:
                            continue
                        if (c_pids and rpid in c_pids) or (rpid and len(rpid) >= 4 and rpid in c_text):
                            eids.add(eid)
                            nids.update([e["source_node_id"], e["target_node_id"]])
                            found_direct_ref = True
                            break
                if not found_direct_ref:
                    for nid, n in g.nodes.items():
                        for ref in n.get("evidence_refs") or []:
                            if not isinstance(ref, dict):
                                continue
                            rsid = str(ref.get("source_id") or "")
                            rpid = str(ref.get("paragraph_id") or "")
                            if c_sids and rsid not in c_sids:
                                continue
                            if (c_pids and rpid in c_pids) or (rpid and len(rpid) >= 4 and rpid in c_text):
                                nids.add(nid)
                                found_direct_ref = True
                                break

    nid_list = sorted(nids)
    eid_list = sorted(eids)
    supporting_evidence = g.collect_evidence(nid_list, eid_list)
    seen_ev = {(ev["source_id"], ev["paragraph_id"], ev["evidence_quote"]) for ev in supporting_evidence}
    for ev in extra_evidence:
        k = (ev["source_id"], ev["paragraph_id"], ev["evidence_quote"])
        if k not in seen_ev:
            seen_ev.add(k)
            supporting_evidence.append(ev)

    # Never emit 'conflicting_evidence' or 'answered' with empty supporting_evidence!
    if (contradiction_edges or declared_conflicts) and supporting_evidence:
        status = "conflicting_evidence"
    elif metric_divergences and supporting_evidence:
        status = "answered"
    else:
        status = "undetermined_or_unreported"

    undetermined = [
        "Without head-to-head controlled experiments under harmonized conditions, cross-paper numerical differences cannot establish causal superiority across studies."
    ]
    if not contradiction_edges and not metric_divergences:
        undetermined.append("No direct contradicting edges or cross-paper shared-metric comparisons were detected in the extracted graph.")
    if declared_conflicts and not supporting_evidence:
        undetermined.append("Declared conflicts_and_uncertainties lacked linked graph node_ids/edge_ids/evidence_refs; downgraded to undetermined_or_unreported.")

    return {
        "query_id": query_id,
        "query_type": "conflict_and_condition_audit",
        "question": qtext,
        "parameters": {},
        "answer_status": status,
        "summary": (
            f"Found {len(contradiction_edges)} explicit contradiction edge(s), "
            f"{len(metric_divergences)} cross-paper metric comparison cluster(s) with preserved conditions, "
            f"and {len(declared_conflicts)} recorded conflict/uncertainty item(s)."
        ),
        "contradiction_edges": contradiction_edges,
        "cross_paper_metric_comparisons": metric_divergences,
        "declared_conflicts_and_uncertainties": declared_conflicts,
        "result_subgraph": {
            "node_ids": nid_list,
            "edge_ids": eid_list,
            "nodes": [{"node_id": nid, "canonical_name": g.nodes[nid]["canonical_name"], "entity_type": g.nodes[nid]["entity_type"]} for nid in nid_list],
            "edges": [{"edge_id": eid, "source_node_id": g.edges[eid]["source_node_id"], "relation_type": g.edges[eid]["relation_type"], "target_node_id": g.edges[eid]["target_node_id"]} for eid in eid_list],
        },
        "supporting_evidence": supporting_evidence,
        "undetermined_or_unreported": undetermined,
    }


def query_pattern(
    g: GraphIndex,
    subject_type: Optional[str] = None,
    relation_type: Optional[str] = None,
    object_type: Optional[str] = None,
    source_id: Optional[str] = None,
    query_id: str = "Q_pattern",
    question: Optional[str] = None,
) -> Dict[str, Any]:
    qtext = question or (
        f"Match triples matching subject_type={subject_type or '*'}, relation_type={relation_type or '*'}, "
        f"object_type={object_type or '*'}, source_id={source_id or '*'}."
    )
    matches = []
    nids: Set[str] = set()
    eids: Set[str] = set()

    for eid, e in g.edges.items():
        sn = g.nodes[e["source_node_id"]]
        tn = g.nodes[e["target_node_id"]]
        esids = g.edge_source_ids(eid)
        if subject_type and sn.get("entity_type") != subject_type:
            continue
        if relation_type and e.get("relation_type") != relation_type:
            continue
        if object_type and tn.get("entity_type") != object_type:
            continue
        if source_id and source_id not in esids:
            continue
        eids.add(eid)
        nids.update([e["source_node_id"], e["target_node_id"]])
        matches.append({
            "edge_id": eid,
            "subject": f"{sn['canonical_name']} ({sn['entity_type']})",
            "relation_type": e["relation_type"],
            "object": f"{tn['canonical_name']} ({tn['entity_type']})",
            "conditions": e.get("conditions"),
            "quantitative_value": e.get("quantitative_value"),
            "attribution": e.get("attribution"),
            "evidence_strength": e.get("evidence_strength"),
            "source_ids": sorted(esids),
        })

    nid_list = sorted(nids)
    eid_list = sorted(eids)
    return {
        "query_id": query_id,
        "query_type": "pattern_query",
        "question": qtext,
        "parameters": {
            "subject_type": subject_type,
            "relation_type": relation_type,
            "object_type": object_type,
            "source_id": source_id,
        },
        "answer_status": "answered" if matches else "undetermined_or_unreported",
        "summary": f"Matched {len(matches)} grounded triple(s).",
        "matches": matches,
        "result_subgraph": {
            "node_ids": nid_list,
            "edge_ids": eid_list,
            "nodes": [{"node_id": nid, "canonical_name": g.nodes[nid]["canonical_name"], "entity_type": g.nodes[nid]["entity_type"]} for nid in nid_list],
            "edges": [{"edge_id": eid, "source_node_id": g.edges[eid]["source_node_id"], "relation_type": g.edges[eid]["relation_type"], "target_node_id": g.edges[eid]["target_node_id"]} for eid in eid_list],
        },
        "supporting_evidence": g.collect_evidence(nid_list, eid_list),
        "undetermined_or_unreported": [] if matches else ["No triple matching the requested ontology filter exists in the extracted literature graph."],
    }


def query_gap_honesty(
    g: GraphIndex,
    query_id: str = "Q4_unreported_and_gap_boundary",
    question: Optional[str] = None,
) -> Dict[str, Any]:
    qtext = question or (
        "Which direct head-to-head cross-paper causal links, absent-modality measurements (raw data/image pixels/supplements), "
        "or unlinked non-merge entity pairs cannot be determined from the provided text bundle?"
    )
    unreported = list(g.kg.get("unreported_items") or [])
    non_merges = list(g.kg.get("non_merge_decisions") or [])
    gaps: List[str] = list(unreported)

    # Check whether non-merged counterpart pairs have any direct head-to-head outperforms edge
    direct_head_to_head_missing: List[Dict[str, Any]] = []
    for nmd in non_merges:
        pair = [pid for pid in (nmd.get("node_ids") or []) if pid in g.nodes]
        if len(pair) >= 2:
            a, b = pair[0], pair[1]
            has_direct = any(
                (e["source_node_id"] in (a, b) and e["target_node_id"] in (a, b) and e["relation_type"] == "outperforms")
                for e in g.edges.values()
            )
            if not has_direct:
                msg = (
                    f"No direct controlled head-to-head 'outperforms' evidence links '{g.nodes[a]['canonical_name']}' "
                    f"and '{g.nodes[b]['canonical_name']}' under harmonized conditions (kept separate due to {nmd.get('reason_code')})."
                )
                gaps.append(msg)
                direct_head_to_head_missing.append({"node_a": a, "node_b": b, "reason": msg})

    # Check speculative or indirect edges that cannot establish causal certainty
    non_causal_edges = [
        eid for eid, e in g.edges.items()
        if e.get("attribution") == "speculative_hypothesis" or e.get("evidence_strength") == "indirect_inference"
    ]
    if non_causal_edges:
        gaps.append(
            f"{len(non_causal_edges)} edge(s) ({', '.join(non_causal_edges[:6])}) are speculative hypotheses or indirect inferences and remain experimentally unconfirmed in the provided bundle."
        )

    if not gaps:
        gaps.append("Absent modalities (raw experimental/clinical datasets, figure image pixels, supplementary tables) are not provided and cannot be determined.")

    sub_nids_set: Set[str] = set()
    for eid in non_causal_edges:
        sub_nids_set.add(g.edges[eid]["source_node_id"])
        sub_nids_set.add(g.edges[eid]["target_node_id"])
    sub_nids = sorted(sub_nids_set)

    return {
        "query_id": query_id,
        "query_type": "gap_honesty_check",
        "question": qtext,
        "parameters": {},
        "answer_status": "undetermined_or_unreported",
        "summary": f"Explicitly documented {len(gaps)} undetermined/unreported boundary item(s) without extrapolating beyond source text.",
        "missing_head_to_head_comparisons": direct_head_to_head_missing,
        "speculative_or_indirect_edge_ids": non_causal_edges,
        "result_subgraph": {
            "node_ids": sub_nids,
            "edge_ids": non_causal_edges,
            "nodes": [{"node_id": nid, "canonical_name": g.nodes[nid]["canonical_name"], "entity_type": g.nodes[nid]["entity_type"]} for nid in sub_nids],
            "edges": [{"edge_id": eid, "source_node_id": g.edges[eid]["source_node_id"], "relation_type": g.edges[eid]["relation_type"], "target_node_id": g.edges[eid]["target_node_id"]} for eid in non_causal_edges],
        },
        "supporting_evidence": g.collect_evidence(sub_nids, non_causal_edges),
        "undetermined_or_unreported": gaps,
    }


def _select_best_multi_hop_pair(g: GraphIndex) -> Optional[Tuple[str, str]]:
    """Deterministically pick an informative Material/Method -> Metric/Finding pair with >=2 hop path."""
    sources = [nid for nid, n in g.nodes.items() if n.get("entity_type") in ("Material", "Method", "Dataset_Cohort")]
    targets = [nid for nid, n in g.nodes.items() if n.get("entity_type") in ("Finding_Claim", "Metric", "Task")]
    best: Optional[Tuple[int, str, str]] = None

    for s in sources:
        # BFS to find shortest distances from s
        dist: Dict[str, int] = {s: 0}
        q: deque = deque([s])
        while q:
            cur = q.popleft()
            if dist[cur] >= 4:
                continue
            for nxt, _, _ in g.undirected_adj.get(cur, []):
                if nxt not in dist:
                    dist[nxt] = dist[cur] + 1
                    q.append(nxt)
        for t in targets:
            if t == s or t not in dist:
                continue
            d = dist[t]
            if 2 <= d <= 4:
                # Prefer cross-paper endpoints!
                cross_bonus = 10 if (g.node_source_ids(s) != g.node_source_ids(t)) else 0
                score = cross_bonus + d
                if best is None or score > best[0]:
                    best = (score, s, t)

    if best:
        return best[1], best[2]
    # Fallback any connected pair with >=1 hop
    for s in g.nodes:
        for nxt, _, _ in g.undirected_adj.get(s, []):
            if nxt != s:
                return s, nxt
    return None


def run_default_suite(kg_path: Path, work_dir: Path, custom_spec_path: Optional[Path] = None) -> Dict[str, Any]:
    kg = read_json(kg_path)
    g = GraphIndex(kg)

    queries: List[Dict[str, Any]] = []

    # Q1: Cross-paper alignment & non-merge guard comparison
    queries.append(query_cross_paper_compare(g, query_id="Q1_cross_paper_alignment"))

    # Q2: Multi-hop scientific evidence chain
    pair = _select_best_multi_hop_pair(g)
    if pair:
        s_id, t_id = pair
        queries.append(
            query_paths(
                g,
                source_query=s_id,
                target_query=t_id,
                max_hops=4,
                directed=False,
                query_id="Q2_multi_hop_evidence_chain",
                question=f"What multi-hop evidence chain links '{g.nodes[s_id]['canonical_name']}' to '{g.nodes[t_id]['canonical_name']}' across the literature graph?",
            )
        )
    else:
        queries.append(
            query_pattern(
                g,
                relation_type="measured_by",
                query_id="Q2_measurement_relations",
                question="Which entities are measured by quantitative metrics and under what conditions?",
            )
        )

    # Q3: Cross-paper conflict, condition boundaries & metric divergence
    queries.append(query_conflicts_and_conditions(g, query_id="Q3_conflicts_and_conditions"))

    # Q4: Pattern query over quantitative/experimental measurement relations
    q4 = query_pattern(
        g,
        relation_type="measured_by",
        query_id="Q4_quantitative_measurement_audit",
        question="List all grounded 'measured_by' relationships with their quantitative values, conditions, attribution, and paper provenance.",
    )
    if not q4.get("matches"):
        q4 = query_pattern(
            g,
            query_id="Q4_full_provenance_relations",
            question="List all grounded relations with their attribution, evidence strength, and paper provenance.",
        )
    queries.append(q4)

    # Q5: Explicit Gap / Unanswerable Boundary Honesty Check
    queries.append(query_gap_honesty(g, query_id="Q5_unreported_and_gap_boundary"))

    # Append any custom query specs provided by the Agent from task.md
    if custom_spec_path and custom_spec_path.exists():
        specs = read_json(custom_spec_path)
        if isinstance(specs, dict):
            specs = specs.get("queries", [])
        for idx, sp in enumerate(specs or []):
            if not isinstance(sp, dict):
                continue
            qtype = str(sp.get("query_type") or "").lower()
            qid = str(sp.get("query_id") or f"Q_custom_{idx + 1}")
            qtext = sp.get("question")
            if qtype == "neighbors":
                queries.append(query_neighbors(g, str(sp.get("seed", "")), int(sp.get("hops", 1)), qid, qtext))
            elif qtype in ("path", "multi_hop_path", "shortest_path"):
                queries.append(
                    query_paths(
                        g,
                        str(sp.get("source", "")),
                        str(sp.get("target", "")),
                        int(sp.get("max_hops", 4)),
                        bool(sp.get("directed", False)),
                        sp.get("relation_filter"),
                        qid,
                        qtext,
                    )
                )
            elif qtype in ("pattern", "pattern_query"):
                queries.append(
                    query_pattern(
                        g,
                        sp.get("subject_type"),
                        sp.get("relation_type"),
                        sp.get("object_type"),
                        sp.get("source_id"),
                        qid,
                        qtext,
                    )
                )
            elif qtype in ("cross_paper_compare", "cross-paper", "cross_paper"):
                queries.append(query_cross_paper_compare(g, query_id=qid, question=qtext))
            elif qtype in ("conflict_and_condition_audit", "conflicts", "conflict"):
                queries.append(query_conflicts_and_conditions(g, query_id=qid, question=qtext))
            elif qtype in ("gap_honesty_check", "gap-check", "gap_check", "unanswerable_gap_check"):
                queries.append(query_gap_honesty(g, query_id=qid, question=qtext))

    payload = {
        "schema_version": "1.0.0",
        "executed_at_utc": utc_now_iso(),
        "kg_path": str(kg_path),
        "total_queries_executed": len(queries),
        "queries": queries,
    }
    write_json(work_dir / "query_results.json", payload)
    write_text_utf8(work_dir / "query_results.md", render_queries_markdown(payload))
    return payload


def render_queries_markdown(payload: Dict[str, Any]) -> str:
    lines: List[str] = [
        "# Executed Knowledge Graph Queries & Grounded Evidence",
        "",
        f"- **Executed At (UTC)**: `{payload.get('executed_at_utc')}`",
        f"- **Total Queries Executed**: `{payload.get('total_queries_executed')}`",
        "",
    ]
    for q in payload.get("queries", []):
        lines.append(f"## `{q['query_id']}` ({q['query_type']})")
        lines.append("")
        lines.append(f"- **Question**: {q.get('question')}")
        lines.append(f"- **Answer Status**: `{q.get('answer_status')}`")
        lines.append(f"- **Summary**: {q.get('summary')}")
        sub = q.get("result_subgraph") or {}
        lines.append(f"- **Result Subgraph**: `{len(sub.get('node_ids', []))} node(s)`, `{len(sub.get('edge_ids', []))} edge(s)`")
        lines.append("")

        if q.get("paths"):
            lines.append("### Paths")
            for idx, p in enumerate(q["paths"][:3], 1):
                steps = p.get("steps") or []
                if not steps:
                    lines.append(f"{idx}. (0 hops, papers={p.get('spans_papers', [])}): self-node")
                    continue
                parts = [steps[0]["from_name"]]
                for s in steps:
                    if s.get("direction") == "in":
                        parts.append(f"<-[{s['relation_type']}]- {s['to_name']}")
                    else:
                        parts.append(f"-[{s['relation_type']}]-> {s['to_name']}")
                chain = " ".join(parts)
                lines.append(f"{idx}. ({p['hop_count']} hops, papers={p['spans_papers']}): {chain}")
            lines.append("")

        if q.get("aligned_canonical_nodes"):
            lines.append("### Cross-Paper Aligned Canonical Nodes")
            for an in q["aligned_canonical_nodes"]:
                lines.append(f"- `{an['node_id']}` **{an['canonical_name']}** (`{an['entity_type']}`), papers={an['source_ids']}, aliases={an['aliases']}")
            lines.append("")

        if q.get("non_merge_decisions"):
            lines.append("### Guarded Non-Merge Decisions (Kept Separate)")
            for nmd in q["non_merge_decisions"]:
                lines.append(
                    f"- `{nmd.get('decision_id')}` (`{nmd.get('reason_code')}`): shared term `{nmd.get('shared_surface_term')}`, "
                    f"nodes={nmd.get('node_ids')} — {nmd.get('rationale')}"
                )
            lines.append("")

        if q.get("cross_paper_metric_comparisons"):
            lines.append("### Cross-Paper Metric Comparisons (Conditions Preserved)")
            for mc in q["cross_paper_metric_comparisons"]:
                lines.append(f"- Metric **{mc['metric_name']}** (`{mc['metric_node_id']}`):")
                for pm in mc["paper_specific_measurements"]:
                    lines.append(
                        f"  - `{pm['source_ids']}`: `{pm['subject_name']}` ({pm['relation_type']}) value=`{pm.get('quantitative_value')}`, conditions=`{pm.get('conditions')}`"
                    )
            lines.append("")

        if q.get("supporting_evidence"):
            lines.append("### Supporting Evidence")
            for ev in q["supporting_evidence"][:12]:
                lines.append(
                    f"- `[{ev['source_id']} | {ev['paragraph_id']}]` ({ev.get('location_type')}): \"{ev['evidence_quote']}\""
                )
            lines.append("")

        if q.get("undetermined_or_unreported"):
            lines.append("### Undetermined / Unreported Boundaries")
            for u in q["undetermined_or_unreported"]:
                lines.append(f"- {u}")
            lines.append("")

    return "\n".join(lines) + "\n"


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Deterministic pure-Python Knowledge Graph Query Engine.")
    parser.add_argument("--kg", type=Path, required=True)
    parser.add_argument("--work-dir", type=Path, default=DEFAULT_WORK_DIR)
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_def = sub.add_parser("run-default-suite")
    p_def.add_argument("--custom-spec", type=Path, default=None)

    p_nb = sub.add_parser("neighbors")
    p_nb.add_argument("--seed", required=True)
    p_nb.add_argument("--hops", type=int, default=1)

    p_pa = sub.add_parser("path")
    p_pa.add_argument("--source", required=True)
    p_pa.add_argument("--target", required=True)
    p_pa.add_argument("--max-hops", type=int, default=4)
    p_pa.add_argument("--directed", action="store_true")

    p_pat = sub.add_parser("pattern")
    p_pat.add_argument("--subject-type", default=None)
    p_pat.add_argument("--relation-type", default=None)
    p_pat.add_argument("--object-type", default=None)
    p_pat.add_argument("--source-id", default=None)

    sub.add_parser("cross-paper")
    sub.add_parser("conflicts")
    sub.add_parser("gap-check")

    args = parser.parse_args(argv)

    if args.cmd == "run-default-suite":
        res = run_default_suite(args.kg, args.work_dir, custom_spec_path=args.custom_spec)
        print(f"[query] executed {res['total_queries_executed']} queries -> {args.work_dir / 'query_results.json'}")
        return 0

    g = GraphIndex(read_json(args.kg))
    if args.cmd == "neighbors":
        out = query_neighbors(g, args.seed, hops=args.hops)
    elif args.cmd == "path":
        out = query_paths(g, args.source, args.target, max_hops=args.max_hops, directed=args.directed)
    elif args.cmd == "pattern":
        out = query_pattern(g, args.subject_type, args.relation_type, args.object_type, args.source_id)
    elif args.cmd == "cross-paper":
        out = query_cross_paper_compare(g)
    elif args.cmd == "conflicts":
        out = query_conflicts_and_conditions(g)
    else:
        out = query_gap_honesty(g)

    print(f"[query:{args.cmd}] status={out['answer_status']} summary={out['summary']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
