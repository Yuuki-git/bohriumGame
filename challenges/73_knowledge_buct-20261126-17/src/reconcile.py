#!/usr/bin/env python3
"""Conservative, read-only reconciliation of explicit graph proposals."""
from __future__ import annotations
import argparse
import hashlib
import json
import os
import stat
import sys
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Any

CHALLENGE_ID = "buct-20261126-17"
SCHEMA_VERSION = "local-graph-reconcile/1.0"
_REPARSE_POINT = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x0400)

class ReconcileError(ValueError):
    """Invalid, unsafe, or incomplete supplied inputs."""

def _reject_constant(value: str) -> None:
    raise ReconcileError(f"non_standard_json_constant:{value}")

def _object_without_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ReconcileError(f"duplicate_json_key:{key}")
        result[key] = value
    return result

def load_json(path: Path) -> Any:
    try:
        raw = path.read_text(encoding="utf-8")
        return json.loads(raw, object_pairs_hook=_object_without_duplicate_keys, parse_constant=_reject_constant)
    except (OSError, UnicodeError, json.JSONDecodeError, ReconcileError) as exc:
        raise ReconcileError(f"invalid_json:{path.name}:{type(exc).__name__}:{exc}") from exc

def safe_relative_input(value: str) -> PurePosixPath:
    """Accept only ordinary relative paths below the declared input root."""
    if not isinstance(value, str) or not value or "\x00" in value:
        raise ReconcileError("input_reference_must_be_a_nonempty_relative_path")
    normalized = value.replace("\\", "/")
    win, posix = PureWindowsPath(value), PurePosixPath(normalized)
    if (posix.is_absolute() or win.is_absolute() or win.drive or normalized.startswith("//")
            or any(part in ("", ".", "..") for part in normalized.split("/"))
            or any(":" in part for part in normalized.split("/"))):
        raise ReconcileError(f"unsafe_input_reference:{value}")
    return posix

def _is_reparse(path: Path) -> bool:
    try:
        info = path.lstat()
    except OSError as exc:
        raise ReconcileError(f"cannot_stat_path:{path}:{type(exc).__name__}") from exc
    return path.is_symlink() or bool(getattr(info, "st_file_attributes", 0) & _REPARSE_POINT)

def _reject_reparse_components(path: Path, *, include_leaf: bool = True) -> None:
    absolute = Path(os.path.abspath(path))
    components = list(reversed(absolute.parents)) + ([absolute] if include_leaf else [])
    for component in components:
        if component.exists() or component.is_symlink():
            if _is_reparse(component):
                raise ReconcileError(f"symlink_or_reparse_component:{component}")

def _sha256_file(path: Path) -> tuple[int, str]:
    digest, size = hashlib.sha256(), 0
    try:
        with path.open("rb") as handle:
            for block in iter(lambda: handle.read(1024 * 1024), b""):
                size += len(block)
                digest.update(block)
    except OSError as exc:
        raise ReconcileError(f"cannot_hash_input:{path.name}:{type(exc).__name__}") from exc
    return size, digest.hexdigest()

def inventory_input_tree(root: Path) -> list[dict[str, Any]]:
    """Inventory every regular file; fail closed on links or special files."""
    root = Path(os.path.abspath(root))
    if os.name == "nt":
        windows_root = PureWindowsPath(str(root))
        if windows_root.drive.startswith(chr(92) * 2):
            raise ReconcileError("network_or_device_input_root_not_allowed")
    if not root.is_dir():
        raise ReconcileError("input_root_must_be_an_existing_directory")
    _reject_reparse_components(root)
    records: list[dict[str, Any]] = []
    def walk_error(error: OSError) -> None:
        raise ReconcileError(f"input_inventory_incomplete:{type(error).__name__}:{error}")
    for current, dirs, files in os.walk(root, topdown=True, onerror=walk_error, followlinks=False):
        current_path = Path(current)
        dirs.sort(); files.sort()
        for name in list(dirs):
            path = current_path / name
            _reject_reparse_components(path)
            if not path.is_dir():
                raise ReconcileError(f"input_tree_contains_non_directory:{path.relative_to(root).as_posix()}")
        for name in files:
            path = current_path / name
            _reject_reparse_components(path)
            if not path.is_file():
                raise ReconcileError(f"input_tree_contains_non_regular_file:{path.relative_to(root).as_posix()}")
            size, digest = _sha256_file(path)
            records.append({"path": path.relative_to(root).as_posix(), "bytes": size,
                            "sha256": digest, "kind": "regular_file"})
    return records

def _resolve_input(root: Path, ref: str) -> Path:
    rel = safe_relative_input(ref)
    path = root.joinpath(*rel.parts)
    _reject_reparse_components(path)
    try:
        path.relative_to(root)
    except ValueError as exc:
        raise ReconcileError(f"input_escapes_root:{ref}") from exc
    if not path.is_file():
        raise ReconcileError(f"input_file_not_found:{ref}")
    return path

def _nonempty_string(value: Any, where: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ReconcileError(f"{where}_must_be_nonempty_string")
    return value

def _string_list(value: Any, where: str) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise ReconcileError(f"{where}_must_be_list_of_strings")
    return [_nonempty_string(item, f"{where}[{index}]") for index, item in enumerate(value)]

def validate_graph(graph: Any) -> tuple[dict[str, dict[str, Any]], list[dict[str, Any]]]:
    if not isinstance(graph, dict):
        raise ReconcileError("graph_must_be_object")
    nodes, edges = graph.get("nodes"), graph.get("edges")
    if not isinstance(nodes, list) or not isinstance(edges, list):
        raise ReconcileError("graph_requires_explicit_nodes_and_edges_lists")
    node_index: dict[str, dict[str, Any]] = {}
    for index, node in enumerate(nodes):
        where = f"graph.nodes[{index}]"
        if not isinstance(node, dict):
            raise ReconcileError(f"{where}_must_be_object")
        node_id = _nonempty_string(node.get("id"), f"{where}.id")
        _nonempty_string(node.get("label"), f"{where}.label")
        _string_list(node.get("aliases", []), f"{where}.aliases")
        if node_id in node_index:
            raise ReconcileError(f"duplicate_observed_node_id:{node_id}")
        node_index[node_id] = node
    edge_ids: set[str] = set()
    for index, edge in enumerate(edges):
        where = f"graph.edges[{index}]"
        if not isinstance(edge, dict):
            raise ReconcileError(f"{where}_must_be_object")
        if "id" in edge:
            edge_id = _nonempty_string(edge.get("id"), f"{where}.id")
            if edge_id in edge_ids:
                raise ReconcileError(f"duplicate_observed_edge_id:{edge_id}")
            edge_ids.add(edge_id)
        source = _nonempty_string(edge.get("source"), f"{where}.source")
        _nonempty_string(edge.get("predicate"), f"{where}.predicate")
        target = _nonempty_string(edge.get("target"), f"{where}.target")
        if source not in node_index or target not in node_index:
            raise ReconcileError(f"observed_edge_has_dangling_node_reference:{index}")
        if "functional_source" in edge and type(edge["functional_source"]) is not bool:
            raise ReconcileError(f"{where}.functional_source_must_be_boolean")
    return node_index, edges

def _validate_ledger_shape(ledger: Any) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    if not isinstance(ledger, dict):
        raise ReconcileError("ledger_must_be_object")
    if ledger.get("schema_version") != "local-graph-proposals/1.0":
        raise ReconcileError("ledger_schema_version_must_be_local_graph_proposals_1_0")
    nodes, edges = ledger.get("nodes"), ledger.get("edges")
    if not isinstance(nodes, list) or not isinstance(edges, list):
        raise ReconcileError("ledger_requires_nodes_and_edges_lists")
    seen: set[str] = set()
    for kind, records in (("nodes", nodes), ("edges", edges)):
        for index, item in enumerate(records):
            where = f"ledger.{kind}[{index}]"
            if not isinstance(item, dict):
                raise ReconcileError(f"{where}_must_be_object")
            proposal_id = _nonempty_string(item.get("proposal_id"), f"{where}.proposal_id")
            if proposal_id in seen:
                raise ReconcileError(f"duplicate_proposal_id:{proposal_id}")
            seen.add(proposal_id)
            if not isinstance(item.get("evidence", []), list):
                raise ReconcileError(f"{where}.evidence_must_be_list")
            if kind == "nodes":
                _nonempty_string(item.get("label"), f"{where}.label")
                _string_list(item.get("aliases", []), f"{where}.aliases")
                if item.get("observed_node_id") is not None:
                    _nonempty_string(item["observed_node_id"], f"{where}.observed_node_id")
            else:
                _nonempty_string(item.get("predicate"), f"{where}.predicate")
                for endpoint_name in ("source", "target"):
                    endpoint = item.get(endpoint_name)
                    if not isinstance(endpoint, dict) or len(endpoint) != 1:
                        raise ReconcileError(f"{where}.{endpoint_name}_must_have_exactly_one_reference")
                    ref_kind, ref_id = next(iter(endpoint.items()))
                    if ref_kind not in ("observed_node_id", "proposal_node_id"):
                        raise ReconcileError(f"{where}.{endpoint_name}_reference_kind_invalid")
                    _nonempty_string(ref_id, f"{where}.{endpoint_name}.{ref_kind}")
                if item.get("observed_edge_id") is not None:
                    _nonempty_string(item["observed_edge_id"], f"{where}.observed_edge_id")
    return nodes, edges

def _verify_evidence(item: dict[str, Any], source_text: str, where: str) -> tuple[list[dict[str, Any]], list[str]]:
    raw_evidence = item.get("evidence", [])
    verified: list[dict[str, Any]] = []
    issues: list[str] = []
    if not raw_evidence:
        return [], [f"{where}:evidence_missing"]
    for index, record in enumerate(raw_evidence):
        if not isinstance(record, dict):
            issues.append(f"{where}:evidence_{index}_not_object")
            continue
        sentence, start = record.get("sentence"), record.get("start_char")
        if not isinstance(sentence, str) or not sentence:
            issues.append(f"{where}:evidence_{index}_sentence_missing")
            continue
        valid_start = type(start) is int and start >= 0
        end = start + len(sentence) if valid_start else None
        exact = valid_start and source_text[start:end] == sentence
        verified.append({"sentence": sentence, "start_char": start if valid_start else None,
                         "end_char": end, "verified_exact_source_span": bool(exact)})
        if not exact:
            issues.append(f"{where}:evidence_{index}_not_exact_source_span")
    if not verified:
        issues.append(f"{where}:no_verifiable_evidence")
    return verified, issues

def _node_alias_candidates(proposal: dict[str, Any], node_index: dict[str, dict[str, Any]]) -> list[str]:
    proposal_terms = {proposal["label"], *_string_list(proposal.get("aliases", []), "proposal.aliases")}
    matches: list[str] = []
    for node_id, node in node_index.items():
        observed_terms = {node["label"], *_string_list(node.get("aliases", []), "graph.node.aliases")}
        if proposal_terms.intersection(observed_terms):
            matches.append(node_id)
    return matches

def _classify_node(proposal: dict[str, Any], node_index: dict[str, dict[str, Any]], source_text: str) -> dict[str, Any]:
    proposal_id, label = proposal["proposal_id"], proposal["label"]
    alias_candidates = _node_alias_candidates(proposal, node_index)
    evidence, evidence_issues = _verify_evidence(proposal, source_text, f"node:{proposal_id}")
    observed_id = proposal.get("observed_node_id")
    reasons: list[str] = []
    if observed_id is not None:
        if observed_id not in node_index:
            base = "unresolved"; reasons.append("referenced_observed_node_id_not_found")
        elif node_index[observed_id]["label"] == label:
            base = "exact_identity"; reasons.append("exact_observed_node_id_and_literal_label_match")
        else:
            base = "conflict"; reasons.append("same_observed_node_id_has_different_literal_label")
    elif alias_candidates:
        base = "alias_candidate"; reasons.append("literal_label_or_alias_overlap_without_exact_identity_reference")
    else:
        base = "addition_candidate"
        reasons.append("no_literal_alias_candidate_or_exact_identity_reference_in_observed_nodes")
    classification = "unresolved" if evidence_issues else base
    if evidence_issues:
        reasons.extend(evidence_issues)
    observed_record = dict(node_index[observed_id]) if observed_id in node_index else None
    alias_records = [dict(node_index[node_id]) for node_id in alias_candidates]
    return {"proposal_id": proposal_id, "classification": classification,
            "pre_evidence_classification": base if evidence_issues else None, "label": label,
            "observed_node_id": observed_id, "observed_node_record": observed_record,
            "alias_candidate_node_ids": alias_candidates, "alias_candidate_records": alias_records,
            "reasons": reasons, "evidence": evidence}

def _resolve_endpoint(endpoint: dict[str, str], node_index: dict[str, dict[str, Any]],
                      node_results: dict[str, dict[str, Any]]) -> dict[str, Any]:
    ref_kind, ref_id = next(iter(endpoint.items()))
    if ref_kind == "observed_node_id":
        if ref_id in node_index:
            return {"state": "observed", "node_id": ref_id, "reference": dict(endpoint)}
        return {"state": "unresolved", "reason": "observed_node_id_not_found", "reference": dict(endpoint)}
    result = node_results.get(ref_id)
    if result is None:
        return {"state": "unresolved", "reason": "proposal_node_id_not_found", "reference": dict(endpoint)}
    classification = result["classification"]
    if classification == "exact_identity":
        return {"state": "observed", "node_id": result["observed_node_id"], "reference": dict(endpoint)}
    if classification == "addition_candidate":
        return {"state": "proposed_addition", "proposal_id": ref_id, "reference": dict(endpoint)}
    return {"state": "unresolved", "reason": f"referenced_node_classification_{classification}",
            "reference": dict(endpoint), "alias_candidate_node_ids": result.get("alias_candidate_node_ids", [])}

def _classify_edge(proposal: dict[str, Any], node_index: dict[str, dict[str, Any]],
                   observed_edges: list[dict[str, Any]], node_results: dict[str, dict[str, Any]],
                   source_text: str) -> dict[str, Any]:
    proposal_id = proposal["proposal_id"]
    evidence, evidence_issues = _verify_evidence(proposal, source_text, f"edge:{proposal_id}")
    source_ep = _resolve_endpoint(proposal["source"], node_index, node_results)
    target_ep = _resolve_endpoint(proposal["target"], node_index, node_results)
    reasons: list[str] = []
    observed_edge_id = proposal.get("observed_edge_id")
    observed_edge_matches: list[str] = []
    conflicting_observed_edge_ids: list[str] = []
    matching_edge_records: list[dict[str, Any]] = []
    conflicting_edge_records: list[dict[str, Any]] = []
    resolved = source_ep["state"] in ("observed", "proposed_addition") and target_ep["state"] in ("observed", "proposed_addition")
    if not resolved:
        base = "unresolved"
        reasons.append("one_or_more_endpoints_not_resolved_to_exact_identity_or_proposed_addition")
    elif source_ep["state"] == "proposed_addition" or target_ep["state"] == "proposed_addition":
        base = "addition_candidate"
        reasons.append("edge_references_a_proposed_new_node_and_was_not_compared_as_an_existing_edge")
    else:
        source_id, target_id, predicate = source_ep["node_id"], target_ep["node_id"], proposal["predicate"]
        triple = (source_id, predicate, target_id)
        edge_by_id = {edge["id"]: edge for edge in observed_edges if isinstance(edge.get("id"), str)}
        matching_triples = [edge for edge in observed_edges
                            if (edge["source"], edge["predicate"], edge["target"]) == triple]
        functional_conflicts = [edge for edge in observed_edges
                                if edge.get("functional_source") is True and edge["source"] == source_id
                                and edge["predicate"] == predicate and edge["target"] != target_id]
        if observed_edge_id is not None:
            matched = edge_by_id.get(observed_edge_id)
            if matched is None:
                base = "unresolved"; reasons.append("referenced_observed_edge_id_not_found")
            elif (matched["source"], matched["predicate"], matched["target"]) != triple:
                base = "conflict"; reasons.append("same_observed_edge_id_has_different_literal_triple")
                conflicting_observed_edge_ids.append(observed_edge_id)
                conflicting_edge_records.append(dict(matched))
            elif functional_conflicts:
                base = "conflict"
                reasons.append("exact_edge_id_exists_but_other_explicit_functional_edge_records_conflict")
                observed_edge_matches.append(observed_edge_id)
                matching_edge_records.append(dict(matched))
                conflicting_observed_edge_ids.extend(edge["id"] for edge in functional_conflicts if "id" in edge)
                conflicting_edge_records.extend(dict(edge) for edge in functional_conflicts)
            else:
                base = "already_present"; reasons.append("exact_observed_edge_id_and_literal_triple_match")
                observed_edge_matches.append(observed_edge_id)
                matching_edge_records.append(dict(matched))
        elif functional_conflicts:
            base = "conflict"
            reasons.append("different_target_for_same_source_and_predicate_explicitly_marked_functional")
            conflicting_observed_edge_ids.extend(edge["id"] for edge in functional_conflicts if "id" in edge)
            conflicting_edge_records.extend(dict(edge) for edge in functional_conflicts)
            observed_edge_matches.extend(edge["id"] for edge in matching_triples if "id" in edge)
            matching_edge_records.extend(dict(edge) for edge in matching_triples)
        elif matching_triples:
            base = "already_present"; reasons.append("literal_source_predicate_target_triple_already_observed")
            observed_edge_matches.extend(edge["id"] for edge in matching_triples if "id" in edge)
            matching_edge_records.extend(dict(edge) for edge in matching_triples)
        else:
            base = "addition_candidate"
            reasons.append("no_exact_edge_or_explicit_functional_source_conflict_in_observed_edge_records")
    classification = "unresolved" if evidence_issues else base
    if evidence_issues:
        reasons.extend(evidence_issues)
    return {"proposal_id": proposal_id, "classification": classification,
            "pre_evidence_classification": base if evidence_issues else None,
            "source_endpoint": source_ep, "predicate": proposal["predicate"],
            "target_endpoint": target_ep, "observed_edge_id": observed_edge_id,
            "matched_observed_edge_ids": observed_edge_matches,
            "matching_observed_edge_records": matching_edge_records,
            "conflicting_observed_edge_ids": conflicting_observed_edge_ids,
            "conflicting_observed_edge_records": conflicting_edge_records,
            "reasons": reasons, "evidence": evidence}

def reconcile(case_data: Any, graph: Any, source_text: str, ledger: Any, *,
              input_inventory: list[dict[str, Any]] | None = None,
              input_roles: dict[str, str] | None = None) -> dict[str, Any]:
    """Return classifications only; graph and ledger objects are never modified."""
    if not isinstance(case_data, dict) or "case_id" not in case_data or "output_contract" not in case_data:
        raise ReconcileError("case_json_must_contain_actual_case_id_and_full_output_contract")
    case_id = case_data["case_id"]
    if not ((isinstance(case_id, str) and bool(case_id.strip())) or type(case_id) is int):
        raise ReconcileError("case_json_case_id_must_be_a_nonempty_string_or_integer")
    if case_data["output_contract"] is None:
        raise ReconcileError("case_json_full_output_contract_must_not_be_null")
    if not isinstance(source_text, str):
        raise ReconcileError("source_text_must_be_utf8_text")
    node_index, observed_edges = validate_graph(graph)
    node_proposals, edge_proposals = _validate_ledger_shape(ledger)
    node_results = [_classify_node(item, node_index, source_text) for item in node_proposals]
    node_result_index = {item["proposal_id"]: item for item in node_results}
    edge_results = [_classify_edge(item, node_index, observed_edges, node_result_index, source_text)
                    for item in edge_proposals]
    counts: dict[str, dict[str, int]] = {"nodes": {}, "edges": {}}
    for kind, records in (("nodes", node_results), ("edges", edge_results)):
        for item in records:
            status = item["classification"]
            counts[kind][status] = counts[kind].get(status, 0) + 1
    return {
        "schema_version": SCHEMA_VERSION,
        "challenge_id": CHALLENGE_ID,
        "execution_scope": "local_conservative_reconciliation_only",
        "case_id": case_data["case_id"],
        "output_contract": case_data["output_contract"],
        "input_provenance": {
            "inventory_complete_for_declared_input_root": input_inventory is not None,
            "inventory": input_inventory or [], "roles": input_roles or {},
            "source_text_sha256": hashlib.sha256(source_text.encode("utf-8")).hexdigest(),
            "source_text_characters": len(source_text),
        },
        "observed_graph": {"node_record_count": len(node_index), "edge_record_count": len(observed_edges),
                           "graph_mutated": False},
        "reconciliation": {"nodes": node_results, "edges": edge_results, "counts": counts},
        "policy": {
            "literal_string_matching_only": True,
            "exact_identity_requires_exact_observed_id_and_literal_label_for_nodes": True,
            "name_overlap_is_only_an_alias_candidate": True,
            "functional_conflict_requires_functional_source_true_on_an_observed_edge": True,
            "no_auto_merge": True, "no_graph_mutation": True,
            "no_nlp_extraction_or_external_knowledge": True,
            "evidence_requires_exact_source_span": True, "score": None,
            "native_trace": "not_generated_by_this_helper",
        },
    }

def _safe_output_path(raw: str, input_root: Path) -> Path:
    if not raw or "\x00" in raw:
        raise ReconcileError("output_path_must_be_nonempty")
    raw_path = Path(raw)
    if not raw_path.is_absolute() or ".." in raw_path.parts:
        raise ReconcileError("output_path_must_be_absolute_without_parent_traversal")
    if os.name == "nt":
        windows_path = PureWindowsPath(raw)
        if windows_path.drive.startswith(chr(92) * 2):
            raise ReconcileError("network_or_device_output_path_not_allowed")
        parts = windows_path.parts[1:] if windows_path.drive else windows_path.parts
        reserved = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)),
                    *(f"LPT{i}" for i in range(1, 10))}
        for part in parts:
            if ":" in part or part.rstrip(" .").split(".")[0].upper() in reserved:
                raise ReconcileError("alternate_stream_or_reserved_device_output_path")
    output = Path(os.path.abspath(raw_path))
    parent = output.parent
    if not parent.is_dir():
        raise ReconcileError("output_parent_must_already_exist")
    _reject_reparse_components(parent)
    if output.exists() or output.is_symlink():
        raise ReconcileError("output_must_not_already_exist")
    resolved_parent, resolved_root = parent.resolve(strict=True), input_root.resolve(strict=True)
    try:
        output.relative_to(resolved_root)
    except ValueError:
        pass
    else:
        raise ReconcileError("output_must_not_be_inside_read_only_input_root")
    try:
        resolved_parent.relative_to(resolved_root)
    except ValueError:
        pass
    else:
        raise ReconcileError("output_parent_must_not_be_inside_read_only_input_root")
    return output

def _write_new_json(path: Path, value: Any) -> None:
    payload = json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False) + "\n"
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    if hasattr(os, "O_BINARY"):
        flags |= os.O_BINARY
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    try:
        descriptor = os.open(path, flags, 0o600)
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(payload)
    except OSError as exc:
        raise ReconcileError(f"cannot_create_new_output:{path}:{type(exc).__name__}") from exc

def run_from_files(args: argparse.Namespace) -> dict[str, Any]:
    input_root = Path(os.path.abspath(args.input_root))
    inventory = inventory_input_tree(input_root)
    refs = {"case_json": args.case_json, "observed_graph": args.graph_json,
            "source_text": args.source_text, "proposal_ledger": args.ledger_json}
    paths = {role: _resolve_input(input_root, ref) for role, ref in refs.items()}
    inventory_paths = {record["path"] for record in inventory}
    for role, ref in refs.items():
        if safe_relative_input(ref).as_posix() not in inventory_paths:
            raise ReconcileError(f"input_role_missing_from_inventory:{role}")
    try:
        with paths["source_text"].open("r", encoding="utf-8", newline="") as source_handle:
            source_text = source_handle.read()
    except (OSError, UnicodeError) as exc:
        raise ReconcileError(f"cannot_read_source_text:{type(exc).__name__}") from exc
    report = reconcile(load_json(paths["case_json"]), load_json(paths["observed_graph"]),
                       source_text, load_json(paths["proposal_ledger"]), input_inventory=inventory,
                       input_roles={role: safe_relative_input(ref).as_posix() for role, ref in refs.items()})
    if inventory_input_tree(input_root) != inventory:
        raise ReconcileError("input_tree_changed_during_reconciliation")
    output_path = _safe_output_path(args.output, input_root)
    _write_new_json(output_path, report)
    return report

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Classify explicit graph proposals; never infer or mutate graph records.")
    parser.add_argument("--input-root", required=True, help="existing read-only root containing all runtime inputs")
    parser.add_argument("--case-json", required=True, help="relative path to actual case.json under input-root")
    parser.add_argument("--graph-json", required=True, help="relative path to explicit observed graph JSON")
    parser.add_argument("--source-text", required=True, help="relative path to actual new source text")
    parser.add_argument("--ledger-json", required=True, help="relative path to proposed items with exact evidence spans")
    parser.add_argument("--output", required=True, help="new absolute output JSON path outside input-root")
    return parser

def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        report = run_from_files(args)
    except ReconcileError as exc:
        print(json.dumps({"status": "blocked", "reason": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2
    print(json.dumps({"status": "local_reconciliation_written", "case_id": report["case_id"],
                      "output_contract_preserved": "output_contract" in report,
                      "output": os.path.abspath(args.output), "graph_mutated": False,
                      "native_trace": "not_generated", "score": None},
                     ensure_ascii=False, sort_keys=True))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
