#!/usr/bin/env python3
"""Stage 5b: Deterministic Incremental Knowledge Graph Update Engine.

Ingests a newly extracted paper subgraph (delta_kg.json) into an existing base KG
(base_kg.json) while strictly obeying:
  1. Preserve ALL existing canonical node_ids and edge_ids from base_kg (zero ID churn!).
  2. Conservative entity alignment:
     - Merge ONLY canonical concept types (Method, Metric, Task, Researcher, or explicitly tagged
       scope_level='canonical_concept') with exact canonical_key or alias match and compatible entity_type.
     - NEVER merge instance-specific types (Material physical samples, Dataset_Cohort, Condition,
       Finding_Claim) across papers when sample_spec / experimental_condition differs -> automatically
       keep separate node_ids and emit an explicit non_merge_decisions entry!
  3. Conflict detection: detect opposing relations (e.g., supports vs contradicts, reversed outperforms)
     or differing quantitative values on shared metric pairs; preserve BOTH edges with their respective
     conditions and log them in conflicting_edges + conflicts_and_uncertainties.
  4. Emit updated_kg.json + incremental_update_log.json + incremental_update_log.md.
"""

import sys

sys.dont_write_bytecode = True

import argparse
import copy
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

from common import (
    DEFAULT_WORK_DIR,
    canonical_key,
    load_ontology,
    normalize_whitespace,
    read_json,
    utc_now_iso,
    write_json,
    write_text_utf8,
)


def _node_surface_keys(node: Dict[str, Any]) -> Set[str]:
    keys: Set[str] = set()
    for nm in [node.get("canonical_name", "")] + list(node.get("aliases") or []):
        ck = canonical_key(str(nm))
        if ck:
            keys.add(ck)
    return keys


def _node_core_tokens(node: Dict[str, Any]) -> Set[str]:
    stop = {
        "the", "of", "and", "for", "with", "in", "on", "at", "by", "from", "to", "a", "an",
        "sample", "samples", "study", "studies", "paper", "papers", "model", "models",
        "method", "methods", "result", "results", "effect", "effects", "based", "using", "used",
        "buffer", "surface", "phase", "day", "days", "hour", "hours", "time", "temp", "temperature",
        "control", "group", "groups", "test", "testing", "data", "set", "condition", "conditions",
        "solution", "aqueous", "standard", "baseline", "reference", "system", "state", "process",
        "doped", "modified", "bare", "undoped", "pure", "raw", "bulk",
        "catalyst", "nanoparticles", "nanotubes", "nanosheets", "material", "materials",
    }
    toks: Set[str] = set()
    for nm in [node.get("canonical_name", "")] + list(node.get("aliases") or []):
        for t in canonical_key(str(nm)).split():
            if len(t) >= 3 and t not in stop and not t.isdigit():
                toks.add(t)
    return toks


def _extract_source_ids(obj: Dict[str, Any]) -> Set[str]:
    return {
        str(r.get("source_id"))
        for r in (obj.get("evidence_refs") or [])
        if isinstance(r, dict) and r.get("source_id")
    }


def run_incremental_update(
    base_kg_path: Path,
    delta_kg_path: Path,
    out_kg_path: Path,
    log_dir: Path,
) -> Dict[str, Any]:
    base_kg = read_json(base_kg_path)
    delta_kg = read_json(delta_kg_path)
    ontology = load_ontology()

    updated = copy.deepcopy(base_kg)
    updated.setdefault("papers", [])
    updated.setdefault("nodes", [])
    updated.setdefault("edges", [])
    updated.setdefault("merge_decisions", [])
    updated.setdefault("non_merge_decisions", [])
    updated.setdefault("conflicts_and_uncertainties", [])
    updated.setdefault("unreported_items", [])

    # Preserve ALL base canonical IDs!
    preserved_node_ids = [str(n["node_id"]) for n in updated["nodes"] if isinstance(n, dict) and n.get("node_id")]
    preserved_edge_ids = [str(e["edge_id"]) for e in updated["edges"] if isinstance(e, dict) and e.get("edge_id")]

    existing_papers_by_sid = {str(p["source_id"]): p for p in updated["papers"] if isinstance(p, dict) and p.get("source_id")}
    existing_nodes_by_id = {str(n["node_id"]): n for n in updated["nodes"] if isinstance(n, dict) and n.get("node_id")}
    existing_edges_by_id = {str(e["edge_id"]): e for e in updated["edges"] if isinstance(e, dict) and e.get("edge_id")}

    delta_log: Dict[str, Any] = {
        "schema_version": "1.0.0",
        "updated_at_utc": utc_now_iso(),
        "base_kg_path": str(base_kg_path),
        "delta_kg_path": str(delta_kg_path),
        "preserved_base_node_ids_count": len(preserved_node_ids),
        "preserved_base_edge_ids_count": len(preserved_edge_ids),
        "added_papers": [],
        "added_nodes": [],
        "added_edges": [],
        "merged_aliases": [],
        "non_merge_guarded": [],
        "conflicting_edges": [],
        "node_id_remapping": {},
    }

    # 1. Add new papers without overwriting existing paper provenance
    for p in delta_kg.get("papers", []):
        if not isinstance(p, dict) or not p.get("source_id"):
            continue
        sid = str(p["source_id"])
        if sid not in existing_papers_by_sid:
            updated["papers"].append(copy.deepcopy(p))
            existing_papers_by_sid[sid] = p
            delta_log["added_papers"].append(sid)

    if isinstance(updated.get("graph_metadata"), dict):
        updated["graph_metadata"]["independent_paper_count"] = len(existing_papers_by_sid)

    instance_types = {k for k, v in ontology["entity_types"].items() if v.get("instance_specific")}

    # 2. Align or add delta nodes while strictly preserving all base canonical node_ids
    delta_to_canonical: Dict[str, str] = {}

    def allocate_unique_node_id(desired_id: str) -> str:
        if desired_id not in existing_nodes_by_id:
            return desired_id
        suffix = 2
        while f"{desired_id}_inc{suffix}" in existing_nodes_by_id:
            suffix += 1
        return f"{desired_id}_inc{suffix}"

    for dnode in delta_kg.get("nodes", []):
        if not isinstance(dnode, dict) or not dnode.get("node_id"):
            continue
        orig_did = str(dnode["node_id"])
        dtype = str(dnode.get("entity_type") or "")
        dkeys = _node_surface_keys(dnode)
        dtoks = _node_core_tokens(dnode)
        dsids = _extract_source_ids(dnode)
        dscope = str(dnode.get("scope_level") or "").lower()
        dcond = normalize_whitespace(str(dnode.get("experimental_condition") or dnode.get("sample_spec") or "")).lower()

        # Find exact or overlapping candidate in base nodes of the same entity_type
        exact_match_id: Optional[str] = None
        overlap_guard_ids: List[Tuple[str, Set[str]]] = []

        for bnid in preserved_node_ids:
            bnode = existing_nodes_by_id[bnid]
            if str(bnode.get("entity_type") or "") != dtype:
                continue
            bkeys = _node_surface_keys(bnode)
            if dkeys & bkeys:
                exact_match_id = bnid
                break
            btoks = _node_core_tokens(bnode)
            shared_toks = dtoks & btoks
            if shared_toks and dtype in instance_types and dtype != "Finding_Claim":
                overlap_guard_ids.append((bnid, shared_toks))

        # Decide: Merge vs Non-Merge Guard
        can_merge = False
        if exact_match_id is not None:
            bnode = existing_nodes_by_id[exact_match_id]
            bcond = normalize_whitespace(str(bnode.get("experimental_condition") or bnode.get("sample_spec") or "")).lower()
            if dtype == "Finding_Claim":
                can_merge = False
            elif dtype in instance_types and dscope != "canonical_concept":
                # Instance-specific entities (Material sample, Dataset_Cohort, Condition) do NOT merge
                # across papers unless explicitly tagged canonical_concept and identical spec/condition!
                can_merge = False
            elif dcond and bcond and dcond != bcond:
                can_merge = False
            else:
                can_merge = True

        if exact_match_id is not None and can_merge:
            # Merge into existing canonical node_id (preserving base ID!)
            bnode = existing_nodes_by_id[exact_match_id]
            delta_to_canonical[orig_did] = exact_match_id
            delta_log["node_id_remapping"][orig_did] = exact_match_id

            existing_aliases = list(bnode.get("aliases") or [])
            new_aliases_added = []
            for cand_alias in [dnode.get("canonical_name")] + list(dnode.get("aliases") or []):
                if cand_alias and cand_alias != bnode.get("canonical_name") and cand_alias not in existing_aliases:
                    existing_aliases.append(cand_alias)
                    new_aliases_added.append(cand_alias)
            bnode["aliases"] = existing_aliases

            existing_refs = list(bnode.get("evidence_refs") or [])
            existing_ref_sigs = {
                (r.get("source_id"), r.get("paragraph_id"), r.get("evidence_quote"))
                for r in existing_refs if isinstance(r, dict)
            }
            for ref in dnode.get("evidence_refs") or []:
                if isinstance(ref, dict):
                    sig = (ref.get("source_id"), ref.get("paragraph_id"), ref.get("evidence_quote"))
                    if sig not in existing_ref_sigs:
                        existing_refs.append(copy.deepcopy(ref))
                        existing_ref_sigs.add(sig)
            bnode["evidence_refs"] = existing_refs

            merged_sids = sorted(_extract_source_ids(bnode))
            if len(merged_sids) >= 2:
                bnode["cross_paper"] = True
                merge_type = "exact_canonical" if canonical_key(str(dnode.get("canonical_name"))) == canonical_key(str(bnode.get("canonical_name"))) else "acronym_expansion"
                existing_md_sigs = {
                    (str(m.get("canonical_node_id")), tuple(sorted(str(s) for s in (m.get("source_ids") or []))))
                    for m in updated["merge_decisions"]
                    if isinstance(m, dict)
                }
                if (exact_match_id, tuple(merged_sids)) not in existing_md_sigs:
                    md_entry = {
                        "decision_id": f"inc_merge_{len(updated['merge_decisions']) + 1}",
                        "canonical_node_id": exact_match_id,
                        "canonical_name": bnode.get("canonical_name"),
                        "merge_type": merge_type,
                        "aliases": existing_aliases,
                        "source_ids": merged_sids,
                        "rationale": f"Incremental update aligned '{dnode.get('canonical_name')}' ({sorted(dsids)}) into existing canonical {dtype} node '{exact_match_id}' while preserving base canonical node_id.",
                    }
                    updated["merge_decisions"].append(md_entry)
            delta_log["merged_aliases"].append({
                "delta_node_id": orig_did,
                "canonical_node_id": exact_match_id,
                "delta_name": dnode.get("canonical_name"),
                "new_aliases_added": new_aliases_added,
                "merged_source_ids": merged_sids,
            })
        else:
            # Add as a brand new node (keeping base IDs untouched!)
            new_nid = allocate_unique_node_id(orig_did)
            new_node = copy.deepcopy(dnode)
            new_node["node_id"] = new_nid
            updated["nodes"].append(new_node)
            existing_nodes_by_id[new_nid] = new_node
            delta_to_canonical[orig_did] = new_nid
            if new_nid != orig_did:
                delta_log["node_id_remapping"][orig_did] = new_nid
            delta_log["added_nodes"].append({
                "node_id": new_nid,
                "canonical_name": new_node.get("canonical_name"),
                "entity_type": dtype,
                "source_ids": sorted(dsids),
            })

            # If exact match was rejected OR shared core tokens overlapped an instance-specific base node -> record non_merge_decision!
            guard_targets: List[Tuple[str, str]] = []
            if exact_match_id is not None:
                guard_targets.append((exact_match_id, str(dnode.get("canonical_name"))))
            for bnid, stoks in overlap_guard_ids:
                guard_targets.append((bnid, " ".join(sorted(stoks))))

            for bnid, shared_term in guard_targets:
                bnode = existing_nodes_by_id[bnid]
                bsids = _extract_source_ids(bnode)
                if dsids == bsids:
                    continue
                reason_code = (
                    "different_physical_sample" if dtype == "Material"
                    else "different_dataset_or_cohort" if dtype == "Dataset_Cohort"
                    else "different_experimental_condition" if dtype == "Condition"
                    else "paper_specific_finding_must_stay_separate" if dtype == "Finding_Claim"
                    else "different_model_instance"
                )
                nmd_entry = {
                    "decision_id": f"inc_non_merge_{len(updated['non_merge_decisions']) + 1}",
                    "node_ids": [bnid, new_nid],
                    "shared_surface_term": shared_term,
                    "reason_code": reason_code,
                    "source_ids": sorted(bsids | dsids),
                    "rationale": (
                        f"Incremental update guarded '{new_node.get('canonical_name')}' ({sorted(dsids)}) against merging into "
                        f"existing '{bnode.get('canonical_name')}' ({sorted(bsids)}) because {dtype} instances across independent papers "
                        f"represent distinct samples/datasets/conditions."
                    ),
                }
                updated["non_merge_decisions"].append(nmd_entry)
                delta_log["non_merge_guarded"].append(nmd_entry)

    # 3. Add delta edges (remapping endpoints to preserved canonical IDs), deduplicate, and detect conflicts!
    opposing_pairs = {tuple(sorted(pair)) for pair in ontology.get("opposing_relation_pairs", [])}
    preserved_node_id_set = set(preserved_node_ids)

    def _edge_signature(e: Dict[str, Any]) -> Tuple[str, str, str, str, str, str, str]:
        esids = ",".join(sorted(_extract_source_ids(e)))
        econd = normalize_whitespace(str(e.get("conditions") or "")).lower()
        eqval = "" if e.get("quantitative_value") is None else normalize_whitespace(str(e.get("quantitative_value"))).lower()
        eattr = str(e.get("attribution") or "").strip()
        return (
            str(e.get("source_node_id") or ""),
            str(e.get("relation_type") or ""),
            str(e.get("target_node_id") or ""),
            esids,
            econd,
            eqval,
            eattr,
        )

    existing_edge_signatures: Set[Tuple[str, str, str, str, str, str, str]] = {
        _edge_signature(e) for e in updated["edges"] if isinstance(e, dict)
    }

    def allocate_unique_edge_id(desired_id: str) -> str:
        if desired_id not in existing_edges_by_id:
            return desired_id
        suffix = 2
        while f"{desired_id}_inc{suffix}" in existing_edges_by_id:
            suffix += 1
        return f"{desired_id}_inc{suffix}"

    for dedge in delta_kg.get("edges", []):
        if not isinstance(dedge, dict) or not dedge.get("edge_id"):
            continue
        orig_eid = str(dedge["edge_id"])
        raw_src = str(dedge.get("source_node_id") or "")
        raw_tgt = str(dedge.get("target_node_id") or "")
        src_nid = delta_to_canonical.get(raw_src, raw_src)
        tgt_nid = delta_to_canonical.get(raw_tgt, raw_tgt)
        if src_nid not in existing_nodes_by_id or tgt_nid not in existing_nodes_by_id:
            continue

        new_eid = allocate_unique_edge_id(orig_eid)
        new_edge = copy.deepcopy(dedge)
        new_edge["edge_id"] = new_eid
        new_edge["source_node_id"] = src_nid
        new_edge["target_node_id"] = tgt_nid

        # Skip exact duplicate edges already present in base/updated graph
        new_sig = _edge_signature(new_edge)
        if new_sig in existing_edge_signatures:
            delta_log.setdefault("skipped_duplicate_edges", []).append(orig_eid)
            continue

        # Check conflict against existing base edges
        rtype = str(new_edge.get("relation_type") or "")
        qval = new_edge.get("quantitative_value")
        new_sids = _extract_source_ids(new_edge)
        matched_conflict = False

        for beid in preserved_edge_ids:
            bedge = existing_edges_by_id[beid]
            bsrc, btgt, brtype = bedge["source_node_id"], bedge["target_node_id"], bedge["relation_type"]
            bsids = _extract_source_ids(bedge)
            conflict_kind: Optional[str] = None

            # Opposing relation on same endpoints (e.g., supports vs contradicts)
            if (bsrc == src_nid and btgt == tgt_nid) and tuple(sorted([brtype, rtype])) in opposing_pairs:
                conflict_kind = f"opposing_relation:{brtype}_vs_{rtype}"
            # Reversed outperforms between same pair
            elif rtype == "outperforms" and brtype == "outperforms" and bsrc == tgt_nid and btgt == src_nid:
                conflict_kind = "reversed_outperforms_direction"
            # Explicit contradicts edge: require bedge to actually involve src_nid or tgt_nid!
            elif rtype == "contradicts" and (bsrc in (src_nid, tgt_nid) or btgt in (src_nid, tgt_nid)):
                conflict_kind = "explicit_contradicts_edge_on_existing_node"
            # Divergent quantitative value on same (subject, relation, metric) across papers
            elif (
                bsrc == src_nid
                and btgt == tgt_nid
                and brtype == rtype
                and qval is not None
                and bedge.get("quantitative_value") is not None
                and str(qval).strip() != str(bedge.get("quantitative_value")).strip()
                and new_sids != bsids
            ):
                conflict_kind = f"divergent_quantitative_value:{bedge.get('quantitative_value')}_vs_{qval}"

            if conflict_kind:
                matched_conflict = True
                c_rec = {
                    "conflict_kind": conflict_kind,
                    "existing_edge_id": beid,
                    "new_edge_id": new_eid,
                    "existing_source_ids": sorted(bsids),
                    "new_source_ids": sorted(new_sids),
                    "existing_conditions": bedge.get("conditions"),
                    "new_conditions": new_edge.get("conditions"),
                    "resolution_policy": "Preserved BOTH edges separately with their paper-specific conditions and provenance; did not collapse into a single conclusion.",
                }
                delta_log["conflicting_edges"].append(c_rec)
                updated["conflicts_and_uncertainties"].append({
                    "conflict_id": f"inc_conflict_{len(updated['conflicts_and_uncertainties']) + 1}",
                    "kind": conflict_kind,
                    "edge_ids": [beid, new_eid],
                    "source_ids": sorted(bsids | new_sids),
                    "summary": f"Incremental update detected {conflict_kind} between base edge '{beid}' and new edge '{new_eid}'; both preserved with conditions.",
                })
                break

        # Fallback: if contradicts touches an isolated base node with no incident base edges, still log it honestly
        if not matched_conflict and rtype == "contradicts" and (src_nid in preserved_node_id_set or tgt_nid in preserved_node_id_set):
            target_existing_nid = tgt_nid if tgt_nid in preserved_node_id_set else src_nid
            target_sids = _extract_source_ids(existing_nodes_by_id[target_existing_nid])
            c_rec = {
                "conflict_kind": "explicit_contradicts_edge_on_existing_node",
                "existing_edge_id": None,
                "existing_node_id": target_existing_nid,
                "new_edge_id": new_eid,
                "existing_source_ids": sorted(target_sids),
                "new_source_ids": sorted(new_sids),
                "existing_conditions": None,
                "new_conditions": new_edge.get("conditions"),
                "resolution_policy": "Preserved contradicting edge with paper-specific conditions and provenance.",
            }
            delta_log["conflicting_edges"].append(c_rec)
            updated["conflicts_and_uncertainties"].append({
                "conflict_id": f"inc_conflict_{len(updated['conflicts_and_uncertainties']) + 1}",
                "kind": "explicit_contradicts_edge_on_existing_node",
                "node_ids": [target_existing_nid],
                "edge_ids": [new_eid],
                "source_ids": sorted(target_sids | new_sids),
                "summary": f"Incremental update added explicit contradicts edge '{new_eid}' against preserved node '{target_existing_nid}'.",
            })

        updated["edges"].append(new_edge)
        existing_edges_by_id[new_eid] = new_edge
        existing_edge_signatures.add(new_sig)
        delta_log["added_edges"].append({
            "edge_id": new_eid,
            "source_node_id": src_nid,
            "relation_type": rtype,
            "target_node_id": tgt_nid,
            "source_ids": sorted(new_sids),
        })

    # Copy any delta conflicts/unreported items
    for c in delta_kg.get("conflicts_and_uncertainties") or []:
        if c not in updated["conflicts_and_uncertainties"]:
            updated["conflicts_and_uncertainties"].append(copy.deepcopy(c))
    for u in delta_kg.get("unreported_items") or []:
        if u not in updated["unreported_items"]:
            updated["unreported_items"].append(u)

    write_json(out_kg_path, updated)
    log_dir.mkdir(parents=True, exist_ok=True)
    write_json(log_dir / "incremental_update_log.json", delta_log)
    write_text_utf8(log_dir / "incremental_update_log.md", _render_update_markdown(delta_log))
    return delta_log


def _render_update_markdown(log: Dict[str, Any]) -> str:
    lines = [
        "# Incremental Knowledge Graph Update Log",
        "",
        f"- **Updated At (UTC)**: `{log['updated_at_utc']}`",
        f"- **Preserved Base Canonical Node IDs**: `{log['preserved_base_node_ids_count']}` (100% preserved)",
        f"- **Preserved Base Edge IDs**: `{log['preserved_base_edge_ids_count']}` (100% preserved)",
        f"- **Added Papers**: `{log['added_papers']}`",
        f"- **Added Nodes**: `{len(log['added_nodes'])}` | **Added Edges**: `{len(log['added_edges'])}`",
        f"- **Merged Aliases**: `{len(log['merged_aliases'])}` | **Non-Merge Guarded**: `{len(log['non_merge_guarded'])}` | **Conflicting Edges**: `{len(log['conflicting_edges'])}`",
        "",
    ]
    if log["merged_aliases"]:
        lines.append("## Merged Aliases (Preserving Existing Canonical Node IDs)")
        for m in log["merged_aliases"]:
            lines.append(f"- `{m['delta_node_id']}` ('{m['delta_name']}') -> preserved `{m['canonical_node_id']}` (sources={m['merged_source_ids']})")
        lines.append("")
    if log["non_merge_guarded"]:
        lines.append("## Non-Merge Guarded Pairs (Kept Separate)")
        for g in log["non_merge_guarded"]:
            lines.append(f"- `{g['decision_id']}` (`{g['reason_code']}`): nodes={g['node_ids']} term=`{g['shared_surface_term']}` — {g['rationale']}")
        lines.append("")
    if log["conflicting_edges"]:
        lines.append("## Conflicting / Divergent Edges Detected (Both Preserved)")
        for c in log["conflicting_edges"]:
            lines.append(f"- `{c['conflict_kind']}`: existing `{c['existing_edge_id']}` vs new `{c['new_edge_id']}` — {c['resolution_policy']}")
        lines.append("")
    return "\n".join(lines) + "\n"


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Incrementally update a Knowledge Graph with a new paper subgraph.")
    parser.add_argument("--base-kg", type=Path, required=True)
    parser.add_argument("--delta-kg", type=Path, required=True)
    parser.add_argument("--out-kg", type=Path, default=DEFAULT_WORK_DIR / "updated_kg.json")
    parser.add_argument("--work-dir", type=Path, default=DEFAULT_WORK_DIR)
    args = parser.parse_args(argv)

    log = run_incremental_update(args.base_kg, args.delta_kg, args.out_kg, args.work_dir)
    print(
        f"[update] preserved_base_nodes={log['preserved_base_node_ids_count']} "
        f"added_nodes={len(log['added_nodes'])} added_edges={len(log['added_edges'])} "
        f"merged={len(log['merged_aliases'])} non_merge_guarded={len(log['non_merge_guarded'])} "
        f"conflicts={len(log['conflicting_edges'])}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
