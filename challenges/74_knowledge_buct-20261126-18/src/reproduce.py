#!/usr/bin/env python3
"""Local, graph-grounded path and question-candidate helper.

This is not an official ARM reproducer or platform-compatible runtime. The
local wrapper is documented in the package README. It never invents graph
facts: every emitted candidate is constructed from a validated directed path.
"""
from __future__ import annotations

import argparse
import json
import os
import stat
import sys
from collections import deque
from pathlib import Path
from typing import Any

CHALLENGE_ID = "buct-20261126-18"
SCHEMA_VERSION = "local-graph-question-helper/1.0"
DEFAULT_MAX_HOPS = 3
DEFAULT_MAX_PATHS = 1000
HARD_MAX_HOPS = 64
HARD_MAX_PATHS = 10000


def _error(errors: list[dict[str, str]], code: str, path: str, message: str) -> None:
    errors.append({"code": code, "path": path, "message": message})


def _is_id(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _closed_world_declaration(payload: dict[str, Any]) -> tuple[bool, str | None, str | None]:
    """Return only a caller-declared closed-world condition; never infer one."""
    if "closed_world_completeness" not in payload:
        return False, None, "No explicit closed_world_completeness declaration was supplied."
    declaration = payload["closed_world_completeness"]
    if not isinstance(declaration, dict):
        return False, None, "closed_world_completeness must be an object with complete=true and a non-empty scope."
    complete = declaration.get("complete")
    scope = declaration.get("scope")
    if complete is not True:
        return False, None, "The caller has not explicitly asserted complete=true."
    if not isinstance(scope, str) or not scope.strip():
        return False, None, "A non-empty caller-declared closed-world scope is required."
    return True, scope, None


def validate_payload(payload: Any) -> list[dict[str, str]]:
    """Validate the package-local graph wrapper and all graph IDs/references."""
    errors: list[dict[str, str]] = []
    if not isinstance(payload, dict):
        _error(errors, "top_level_object_required", "$", "Input must be a JSON object.")
        return errors

    nodes = payload.get("nodes")
    edges = payload.get("edges")
    if not isinstance(nodes, list):
        _error(errors, "nodes_list_required", "nodes", "nodes must be a list of node objects.")
    if not isinstance(edges, list):
        _error(errors, "edges_list_required", "edges", "edges must be a list of edge objects.")

    node_ids: set[str] = set()
    if isinstance(nodes, list):
        for index, node in enumerate(nodes):
            base = f"nodes[{index}]"
            if not isinstance(node, dict):
                _error(errors, "node_object_required", base, "Each node must be an object.")
                continue
            node_id = node.get("id")
            if not _is_id(node_id):
                _error(errors, "node_id_required", f"{base}.id", "Node id must be a non-empty string.")
            elif node_id in node_ids:
                _error(errors, "duplicate_node_id", f"{base}.id", f"Node id {node_id!r} is duplicated.")
            else:
                node_ids.add(node_id)
            if "label" in node and (not isinstance(node["label"], str) or not node["label"].strip()):
                _error(errors, "node_label_invalid", f"{base}.label", "If present, label must be a non-empty string.")

    edge_ids: set[str] = set()
    if isinstance(edges, list):
        for index, edge in enumerate(edges):
            base = f"edges[{index}]"
            if not isinstance(edge, dict):
                _error(errors, "edge_object_required", base, "Each edge must be an object.")
                continue
            edge_id = edge.get("id")
            if not _is_id(edge_id):
                _error(errors, "edge_id_required", f"{base}.id", "Edge id must be a non-empty string.")
            elif edge_id in edge_ids:
                _error(errors, "duplicate_edge_id", f"{base}.id", f"Edge id {edge_id!r} is duplicated.")
            else:
                edge_ids.add(edge_id)
            for field in ("source", "target"):
                ref = edge.get(field)
                if not _is_id(ref):
                    _error(errors, "edge_reference_required", f"{base}.{field}", f"{field} must be a non-empty node ID string.")
                elif isinstance(nodes, list) and ref not in node_ids:
                    # Defer unknown-reference checks until all node IDs have been collected below.
                    pass
            relation = edge.get("relation")
            if not isinstance(relation, str) or not relation.strip():
                _error(errors, "edge_relation_required", f"{base}.relation", "Edge relation must be a non-empty string.")

    if isinstance(nodes, list) and isinstance(edges, list):
        for index, edge in enumerate(edges):
            if not isinstance(edge, dict):
                continue
            for field in ("source", "target"):
                ref = edge.get(field)
                if _is_id(ref) and ref not in node_ids:
                    _error(
                        errors,
                        "edge_reference_unknown_node",
                        f"edges[{index}].{field}",
                        f"Edge {field} ID {ref!r} does not name a declared node.",
                    )

    if "closed_world_completeness" in payload:
        declaration = payload["closed_world_completeness"]
        if not isinstance(declaration, dict):
            _error(
                errors,
                "closed_world_declaration_invalid",
                "closed_world_completeness",
                "Expected an object; it must explicitly state complete=true and a non-empty scope to support a negative conclusion.",
            )
        else:
            if "complete" in declaration and not isinstance(declaration["complete"], bool):
                _error(
                    errors,
                    "closed_world_complete_must_be_boolean",
                    "closed_world_completeness.complete",
                    "complete must be a JSON boolean.",
                )
            if "scope" in declaration and not isinstance(declaration["scope"], str):
                _error(
                    errors,
                    "closed_world_scope_must_be_string",
                    "closed_world_completeness.scope",
                    "scope must be a string.",
                )
            elif declaration.get("complete") is True and not (isinstance(declaration.get("scope"), str) and declaration["scope"].strip()):
                _error(
                    errors,
                    "closed_world_scope_required_for_complete_assertion",
                    "closed_world_completeness.scope",
                    "A complete=true assertion requires a non-empty scope.",
                )
    return errors


def _label(node: dict[str, Any]) -> str:
    label = node.get("label")
    return label if isinstance(label, str) and label.strip() else node["id"]


def _enumerate_paths(
    nodes: list[dict[str, Any]], edges: list[dict[str, Any]], max_hops: int, max_paths: int
) -> tuple[list[dict[str, Any]], bool]:
    node_by_id = {node["id"]: node for node in nodes}
    adjacency: dict[str, list[dict[str, Any]]] = {node["id"]: [] for node in nodes}
    for edge in edges:
        adjacency[edge["source"]].append(edge)

    paths: list[dict[str, Any]] = []
    truncated = False

    def visit(start_id: str, current_id: str, seen: set[str], node_ids: list[str], path_edges: list[dict[str, Any]]) -> None:
        nonlocal truncated
        if truncated or len(path_edges) >= max_hops:
            return
        for edge in adjacency[current_id]:
            next_id = edge["target"]
            # Enumerate simple directed paths, avoiding node repetition and infinite cycles.
            if next_id in seen:
                continue
            next_edges = path_edges + [edge]
            next_nodes = node_ids + [next_id]
            if len(paths) >= max_paths:
                truncated = True
                return
            paths.append({
                "start_id": start_id,
                "node_ids": next_nodes,
                "node_labels": [_label(node_by_id[item]) for item in next_nodes],
                "edges": [
                    {"id": item["id"], "source": item["source"], "target": item["target"], "relation": item["relation"]}
                    for item in next_edges
                ],
            })
            visit(start_id, next_id, seen | {next_id}, next_nodes, next_edges)
            if truncated:
                return

    for node in nodes:
        visit(node["id"], node["id"], {node["id"]}, [node["id"]], [])
        if truncated:
            break
    return paths, truncated


def _question_candidate(path: dict[str, Any]) -> dict[str, Any]:
    start_id = path["node_ids"][0]
    start_label = path["node_labels"][0]
    edge_ids = [edge["id"] for edge in path["edges"]]
    endpoint_id = path["node_ids"][-1]
    endpoint_label = path["node_labels"][-1]
    quoted_start_id = json.dumps(start_id, ensure_ascii=False)
    quoted_start_label = json.dumps(start_label, ensure_ascii=False)
    quoted_edge_ids = json.dumps(edge_ids, ensure_ascii=False)
    return {
        "question_candidate": (
            f"Starting at node {quoted_start_id} ({quoted_start_label}), follow directed edge IDs "
            f"{quoted_edge_ids} in order. Which node is reached?"
        ),
        "answer_candidate": {"node_id": endpoint_id, "label": endpoint_label},
        "support_path": {
            "node_ids": list(path["node_ids"]),
            "edges": [dict(edge) for edge in path["edges"]],
        },
        "review_status": "machine_path_supported_candidate_requires_human_wording_review",
    }


def analyze_payload(payload: Any, max_hops: int = DEFAULT_MAX_HOPS, max_paths: int = DEFAULT_MAX_PATHS) -> dict[str, Any]:
    """Enumerate bounded simple paths and emit only candidates backed by those paths."""
    errors = validate_payload(payload)
    if not isinstance(max_hops, int) or isinstance(max_hops, bool) or not 1 <= max_hops <= HARD_MAX_HOPS:
        errors.append({"code": "max_hops_invalid", "path": "max_hops", "message": f"max_hops must be an integer from 1 through {HARD_MAX_HOPS}."})
    if not isinstance(max_paths, int) or isinstance(max_paths, bool) or not 1 <= max_paths <= HARD_MAX_PATHS:
        errors.append({"code": "max_paths_invalid", "path": "max_paths", "message": f"max_paths must be an integer from 1 through {HARD_MAX_PATHS}."})

    base: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "challenge_id": CHALLENGE_ID,
        "helper_kind": "local_graph_path_candidate_helper_not_official_reproducer",
        "status": "invalid_local_input" if errors else "local_analysis_ready",
        "scope": "directed simple paths over only the supplied nodes and edges; no semantic facts are inferred",
        "max_hops": max_hops if isinstance(max_hops, int) and not isinstance(max_hops, bool) else None,
        "max_paths": max_paths if isinstance(max_paths, int) and not isinstance(max_paths, bool) else None,
        "validation_errors": errors,
    }
    if not isinstance(payload, dict):
        base.update({
            "node_count": None,
            "edge_count": None,
            "enumerated_paths": [],
            "candidate_questions": [],
            "path_enumeration_truncated": False,
        })
        _add_negative_policy(base, False, None, None)
        return base

    # Presence (including an explicit null) is significant; these runtime-owned
    # fields stay opaque and unmodified in the local report.
    for field in ("case_id", "output_contract"):
        if field in payload:
            base[field] = payload[field]

    if errors:
        base.update({
            "node_count": len(payload["nodes"]) if isinstance(payload.get("nodes"), list) else None,
            "edge_count": len(payload["edges"]) if isinstance(payload.get("edges"), list) else None,
            "enumerated_paths": [],
            "candidate_questions": [],
            "path_enumeration_truncated": False,
        })
        complete, scope, _reason = _closed_world_declaration(payload)
        _add_negative_policy(base, complete, scope, _reason)
        return base

    nodes: list[dict[str, Any]] = payload["nodes"]
    edges: list[dict[str, Any]] = payload["edges"]
    paths, truncated = _enumerate_paths(nodes, edges, max_hops, max_paths)
    candidates = [_question_candidate(path) for path in paths]
    base.update({
        "node_count": len(nodes),
        "edge_count": len(edges),
        "enumerated_paths": paths,
        "candidate_questions": candidates,
        "path_enumeration_truncated": truncated,
        "candidate_generation_note": (
            "Each candidate explicitly names the supplied start node and edge IDs; its answer is the final node of the validated support path. "
            "Candidates are local aids, not official benchmark answers or semantic validation."
        ),
    })
    complete, scope, reason = _closed_world_declaration(payload)
    _add_negative_policy(base, complete, scope, reason)
    return base


def _add_negative_policy(report: dict[str, Any], complete: bool, scope: str | None, reason: str | None) -> None:
    report["negative_conclusion_policy"] = {
        "explicit_closed_world_condition_present": complete,
        "caller_declared_scope": scope,
        "absence_of_observed_path": "unknown_not_unanswerable" if not complete else "not_sufficient_by_itself_for_a_global_unanswerability_claim",
        "rule": (
            "A missing path in a supplied or incomplete graph is not evidence that the graph cannot answer a question. "
            "A negative reachability conclusion requires an explicit caller assertion that the graph is complete for the relevant query scope; "
            "the helper cannot verify that assertion."
        ),
        "condition_issue": reason,
    }


def _find_pair_path(
    nodes: list[dict[str, Any]], edges: list[dict[str, Any]], source: str, target: str, max_hops: int
) -> dict[str, Any] | None:
    """Find one shortest non-empty simple directed path with bounded O(V+E) BFS."""
    node_by_id = {node["id"]: node for node in nodes}
    adjacency: dict[str, list[dict[str, Any]]] = {node["id"]: [] for node in nodes}
    for edge in edges:
        adjacency[edge["source"]].append(edge)

    queue: deque[str] = deque([source])
    distance = {source: 0}
    predecessor: dict[str, tuple[str, dict[str, Any]]] = {}
    while queue:
        current = queue.popleft()
        if distance[current] >= max_hops:
            continue
        for edge in adjacency[current]:
            next_id = edge["target"]
            if next_id in distance:
                continue
            distance[next_id] = distance[current] + 1
            predecessor[next_id] = (current, edge)
            if next_id == target:
                node_ids = [target]
                path_edges = []
                cursor = target
                while cursor != source:
                    previous, used_edge = predecessor[cursor]
                    path_edges.append(used_edge)
                    node_ids.append(previous)
                    cursor = previous
                node_ids.reverse()
                path_edges.reverse()
                return {
                    "node_ids": node_ids,
                    "node_labels": [_label(node_by_id[node_id]) for node_id in node_ids],
                    "edges": [
                        {"id": item["id"], "source": item["source"], "target": item["target"], "relation": item["relation"]}
                        for item in path_edges
                    ],
                }
            queue.append(next_id)
    return None


def assess_pair(payload: Any, source_id: str, target_id: str, max_hops: int = DEFAULT_MAX_HOPS) -> dict[str, Any]:
    """Assess directed path evidence for a caller-supplied node pair, without guessing a question."""
    errors = validate_payload(payload)
    if not isinstance(max_hops, int) or isinstance(max_hops, bool) or not 1 <= max_hops <= HARD_MAX_HOPS:
        errors.append({"code": "max_hops_invalid", "path": "max_hops", "message": f"max_hops must be an integer from 1 through {HARD_MAX_HOPS}."})
    if not isinstance(source_id, str) or not source_id.strip():
        errors.append({"code": "query_source_id_invalid", "path": "source_id", "message": "source_id must be a non-empty string."})
    if not isinstance(target_id, str) or not target_id.strip():
        errors.append({"code": "query_target_id_invalid", "path": "target_id", "message": "target_id must be a non-empty string."})

    if not isinstance(payload, dict) or errors:
        return {
            "status": "invalid_local_input",
            "source_id": source_id,
            "target_id": target_id,
            "validation_errors": errors,
            "support_path": None,
            "conclusion_limit": "No graph conclusion is available from invalid input.",
        }

    nodes: list[dict[str, Any]] = payload["nodes"]
    edges: list[dict[str, Any]] = payload["edges"]
    node_ids = {node["id"] for node in nodes}
    query_errors = []
    if source_id not in node_ids:
        query_errors.append({"code": "query_source_unknown_node", "path": "source_id", "message": "source_id is not a declared node ID."})
    if target_id not in node_ids:
        query_errors.append({"code": "query_target_unknown_node", "path": "target_id", "message": "target_id is not a declared node ID."})
    if query_errors:
        return {
            "status": "invalid_query",
            "source_id": source_id,
            "target_id": target_id,
            "validation_errors": query_errors,
            "support_path": None,
            "conclusion_limit": "Both query endpoints must be actual node IDs from the supplied graph.",
        }

    path = _find_pair_path(nodes, edges, source_id, target_id, max_hops)
    complete, scope, reason = _closed_world_declaration(payload)
    if path is not None:
        status = "path_found"
        conclusion_limit = "This pair has at least one supplied directed path within the bound; this does not establish graph completeness."
    else:
        covers_all_simple_path_lengths = max_hops >= max(0, len(nodes) - 1)
        if complete and covers_all_simple_path_lengths:
            status = "no_path_under_caller_asserted_closed_world_scope"
            conclusion_limit = (
                "No non-empty simple directed path exists for this node pair in the caller-declared complete graph. "
                "This conclusion is limited to directed reachability in the declared scope, not arbitrary semantic questions."
            )
        elif complete:
            status = "unknown_bound_may_exclude_longer_path"
            conclusion_limit = (
                "No path was found within max_hops, but the bound is shorter than the maximum simple-path length; "
                "do not call the pair globally unreachable or the graph unable to answer."
            )
        else:
            status = "unknown_no_path_observed_closed_world_condition_missing"
            conclusion_limit = (
                "No path was found in the observed graph. Without an explicit complete=true declaration and non-empty scope, "
                "absence is unknown and is not evidence of unanswerability."
            )
    return {
        "schema_version": SCHEMA_VERSION,
        "status": status,
        "source_id": source_id,
        "target_id": target_id,
        "max_hops": max_hops,
        "support_path": path,
        "explicit_closed_world_condition_present": complete,
        "caller_declared_scope": scope,
        "condition_issue": reason,
        "conclusion_limit": conclusion_limit,
    }


def _assert_no_reparse_components(path: Path) -> None:
    """Reject symlink/junction/reparse components in an explicit local path."""
    absolute = Path(os.path.abspath(str(path)))
    current = Path(absolute.anchor)
    for part in absolute.parts[1:]:
        current = current / part
        try:
            info = current.lstat()
        except FileNotFoundError:
            continue
        attributes = getattr(info, "st_file_attributes", 0)
        if stat.S_ISLNK(info.st_mode) or bool(attributes & 0x0400):
            raise ValueError(f"symlink_or_reparse_component:{current}")


def _write_new_output(path: Path, rendered: str) -> None:
    """Create a new report without following links or overwriting an existing file."""
    output = Path(os.path.abspath(str(path)))
    if not output.parent.is_dir():
        raise ValueError("output_parent_must_already_exist")
    _assert_no_reparse_components(output.parent)
    _assert_no_reparse_components(output)
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    if hasattr(os, "O_BINARY"):
        flags |= os.O_BINARY
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    descriptor = os.open(output, flags, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(rendered)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Validate a package-local graph wrapper and emit only bounded, path-supported question candidates."
    )
    parser.add_argument("--input", required=True, help="JSON object using the local wrapper documented in README.md")
    parser.add_argument("--max-hops", type=int, default=DEFAULT_MAX_HOPS, help=f"maximum edge count per simple path (default: {DEFAULT_MAX_HOPS}, hard max: {HARD_MAX_HOPS})")
    parser.add_argument("--max-paths", type=int, default=DEFAULT_MAX_PATHS, help=f"candidate/path cap (default: {DEFAULT_MAX_PATHS}, hard max: {HARD_MAX_PATHS})")
    parser.add_argument("--output", help="optional destination for the local analysis report JSON")
    args = parser.parse_args(argv)

    input_candidate = Path(args.input).expanduser()
    try:
        _assert_no_reparse_components(input_candidate)
        input_path = input_candidate.resolve(strict=True)
        if not input_path.is_file():
            raise ValueError("input_must_be_a_regular_file")
        payload = json.loads(input_path.read_text(encoding="utf-8"))
    except (OSError, ValueError, UnicodeError, json.JSONDecodeError) as exc:
        print(f"Could not safely read local graph JSON: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2

    report = analyze_payload(payload, max_hops=args.max_hops, max_paths=args.max_paths)
    rendered = json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    if args.output:
        output_candidate = Path(args.output).expanduser()
        output_absolute = Path(os.path.abspath(str(output_candidate)))
        if os.path.normcase(str(output_absolute)) == os.path.normcase(str(input_path)):
            print("Refusing to overwrite the supplied graph input with an analysis report.", file=sys.stderr)
            return 2
        try:
            _write_new_output(output_absolute, rendered)
        except (OSError, ValueError) as exc:
            print(f"Could not create new local analysis report: {type(exc).__name__}: {exc}", file=sys.stderr)
            return 2
    else:
        sys.stdout.write(rendered)
    return 0 if report["status"] == "local_analysis_ready" else 2


if __name__ == "__main__":
    raise SystemExit(main())
