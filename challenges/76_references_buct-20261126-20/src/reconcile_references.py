#!/usr/bin/env python3
"""Reconcile caller-supplied citation markers with bibliography entries.

The utility never reads or guesses a manuscript. Marker spans and bibliography
spans are evidence supplied by the caller; only a conservative numeric
square-bracket parser is provided as a convenience.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import stat
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

INVENTORY_STATES = {"complete", "partial", "truncated"}
_NUMERIC_BRACKET = re.compile(r"\[\s*(\d+(?:\s*,\s*\d+)*)\s*\]")


def parse_numeric_bracket_span(span: str) -> list[str] | None:
    """Parse only forms such as ``[3]`` or ``[3, 7]``; never expands ranges.

    Returns None for unsupported or non-exact forms. IDs are returned as
    strings, preserving textual distinctions such as ``03`` versus ``3``.
    """
    match = _NUMERIC_BRACKET.fullmatch(span)
    if match is None:
        return None
    return [part.strip() for part in match.group(1).split(",")]


def _valid_id(value: Any, where: str) -> str:
    if isinstance(value, bool) or not isinstance(value, (str, int)):
        raise ValueError(f"{where} must be a string or integer identifier")
    result = str(value)
    if result == "" or not result.strip():
        raise ValueError(f"{where} must not be empty or whitespace-only")
    return result


def _require_span(item: dict[str, Any], where: str) -> str:
    span = item.get("span")
    if not isinstance(span, str) or not span:
        raise ValueError(f"{where}.span must be a non-empty exact text span")
    return span


def _ordered_unique(values: list[str]) -> list[str]:
    seen: set[str] = set()
    result = []
    for value in values:
        if value not in seen:
            seen.add(value)
            result.append(value)
    return result


def reconcile(payload: dict[str, Any]) -> dict[str, Any]:
    """Reconcile an explicit inventory without losing input order or repeats."""
    if not isinstance(payload, dict):
        raise ValueError("input must be a JSON object")

    state = payload.get("inventory_status")
    if not isinstance(state, dict):
        raise ValueError("inventory_status must declare markers and bibliography")
    marker_state = state.get("markers")
    bibliography_state = state.get("bibliography")
    if not isinstance(marker_state, str) or marker_state not in INVENTORY_STATES:
        raise ValueError("inventory_status.markers must be complete, partial, or truncated")
    if not isinstance(bibliography_state, str) or bibliography_state not in INVENTORY_STATES:
        raise ValueError("inventory_status.bibliography must be complete, partial, or truncated")

    raw_markers = payload.get("markers")
    raw_bibliography = payload.get("bibliography")
    if not isinstance(raw_markers, list):
        raise ValueError("markers must be an ordered array of marker occurrences")
    if not isinstance(raw_bibliography, list):
        raise ValueError("bibliography must be an ordered array of entries")

    marker_occurrences: list[dict[str, Any]] = []
    flattened_uses: list[dict[str, Any]] = []
    unresolved_markers: list[dict[str, Any]] = []

    for marker_index, raw in enumerate(raw_markers, start=1):
        where = f"markers[{marker_index - 1}]"
        if not isinstance(raw, dict):
            raise ValueError(f"{where} must be an object")
        span = _require_span(raw, where)
        if "ids" in raw:
            raw_ids = raw["ids"]
            if not isinstance(raw_ids, list) or not raw_ids:
                raise ValueError(f"{where}.ids must be a non-empty ordered array")
            ids = [_valid_id(item, f"{where}.ids[{i}]") for i, item in enumerate(raw_ids)]
            parse_basis = "caller_supplied_ids"
        else:
            parsed = parse_numeric_bracket_span(span)
            if parsed is None:
                ids = []
                parse_basis = "unparsed"
                unresolved_markers.append({
                    "marker_index": marker_index,
                    "span": span,
                    "reason": "span is outside the supported exact numeric bracket grammar; supply ids explicitly",
                })
            else:
                ids = parsed
                parse_basis = "strict_numeric_bracket_parser"

        occurrence: dict[str, Any] = {
            "marker_index": marker_index,
            "span": span,
            "ids": list(ids),
            "parse_basis": parse_basis,
        }
        if "locator" in raw:
            occurrence["locator"] = raw["locator"]
        marker_occurrences.append(occurrence)

        for slot_index, cited_id in enumerate(ids, start=1):
            use: dict[str, Any] = {
                "marker_index": marker_index,
                "slot_index": slot_index,
                "cited_id": cited_id,
                "span": span,
            }
            if "locator" in raw:
                use["locator"] = raw["locator"]
            flattened_uses.append(use)

    bibliography: list[dict[str, Any]] = []
    bibliography_ids: list[str] = []
    for entry_index, raw in enumerate(raw_bibliography, start=1):
        where = f"bibliography[{entry_index - 1}]"
        if not isinstance(raw, dict):
            raise ValueError(f"{where} must be an object")
        if "id" not in raw:
            raise ValueError(f"{where}.id is required")
        entry_id = _valid_id(raw["id"], f"{where}.id")
        span = _require_span(raw, where)
        entry: dict[str, Any] = {
            "entry_index": entry_index,
            "id": entry_id,
            "span": span,
        }
        if "locator" in raw:
            entry["locator"] = raw["locator"]
        bibliography.append(entry)
        bibliography_ids.append(entry_id)

    overall_state = _effective_state(marker_state, bibliography_state, bool(unresolved_markers))
    bibliography_counts = Counter(bibliography_ids)
    use_counts = Counter(use["cited_id"] for use in flattened_uses)
    uses_by_id: dict[str, list[dict[str, Any]]] = defaultdict(list)
    marker_indexes_by_id: dict[str, list[int]] = defaultdict(list)
    for use in flattened_uses:
        uses_by_id[use["cited_id"]].append(use)
        if not marker_indexes_by_id[use["cited_id"]] or marker_indexes_by_id[use["cited_id"]][-1] != use["marker_index"]:
            marker_indexes_by_id[use["cited_id"]].append(use["marker_index"])

    cited_ids_in_order = _ordered_unique([use["cited_id"] for use in flattened_uses])
    bibliography_ids_in_order = _ordered_unique(bibliography_ids)
    uncited_bib_ids = [
        entry_id for entry_id in bibliography_ids_in_order if use_counts[entry_id] == 0
    ]

    output_bibliography: list[dict[str, Any]] = []
    uncited_entries: list[dict[str, Any]] = []
    uncited_candidates: list[dict[str, Any]] = []
    for entry in bibliography:
        entry_id = entry["id"]
        count = use_counts[entry_id]
        if count == 0 and overall_state == "complete":
            classification = "uncited"
        elif count == 0:
            classification = "not_observed_in_supplied_markers"
        elif bibliography_counts[entry_id] > 1:
            classification = "duplicate_bibliography_id_ambiguous"
        else:
            classification = "cited"
        enriched = dict(entry)
        enriched["citation_use_count_by_id"] = count
        enriched["citation_marker_occurrence_count_by_id"] = len(marker_indexes_by_id[entry_id])
        enriched["classification"] = classification
        output_bibliography.append(enriched)
        if classification == "uncited":
            uncited_entries.append(dict(enriched))
        elif classification == "not_observed_in_supplied_markers":
            uncited_candidates.append(dict(enriched))

    repeated_uses = []
    for cited_id in cited_ids_in_order:
        uses = uses_by_id[cited_id]
        if len(uses) > 1:
            repeated_uses.append({
                "id": cited_id,
                "use_count": len(uses),
                "marker_occurrence_count": len(marker_indexes_by_id[cited_id]),
                "uses": [dict(use) for use in uses],
            })

    bibliography_id_set = set(bibliography_ids_in_order)
    cited_missing_ids = [
        cited_id for cited_id in cited_ids_in_order if cited_id not in bibliography_id_set
    ]
    mismatch_proposals = []
    unresolved_citation_ids = []
    for cited_id in cited_missing_ids:
        evidence = [dict(use) for use in uses_by_id[cited_id]]
        if overall_state == "complete":
            mismatch_proposals.append({
                "citation_id": cited_id,
                "status": "proposal_for_manual_review",
                "evidence": evidence,
                "unused_bibliography_ids_available_for_review": list(uncited_bib_ids),
                "claim_boundary": (
                    "The literal citation identifier is absent from the declared complete bibliography. "
                    "This does not establish which entry, if any, it should map to."
                ),
                "automatic_renumbering_applied": False,
            })
        else:
            unresolved_citation_ids.append({
                "citation_id": cited_id,
                "evidence": evidence,
                "status": "cannot_confirm_against_incomplete_inventory",
            })

    result: dict[str, Any] = {
        "inventory": {
            "declared_marker_status": marker_state,
            "declared_bibliography_status": bibliography_state,
            "effective_status": overall_state,
            "complete_inventory": overall_state == "complete",
            "marker_occurrence_count": len(marker_occurrences),
            "parsed_citation_use_count": len(flattened_uses),
            "bibliography_entry_count": len(bibliography),
            "unparsed_marker_count": len(unresolved_markers),
        },
        "marker_occurrences": marker_occurrences,
        "citation_uses_in_input_order": flattened_uses,
        "bibliography_entries_in_input_order": output_bibliography,
        "repeated_uses": repeated_uses,
        "uncited_entries": uncited_entries,
        "uncited_candidates_not_proven": uncited_candidates,
        "numbering_mismatch_proposals": mismatch_proposals,
        "unresolved_citation_ids": unresolved_citation_ids,
        "unresolved_markers": unresolved_markers,
        "duplicate_bibliography_ids": [
            {"id": entry_id, "entry_indexes": [
                entry["entry_index"] for entry in bibliography if entry["id"] == entry_id
            ]}
            for entry_id in bibliography_ids_in_order
            if bibliography_counts[entry_id] > 1
        ],
        "automatic_renumbering_applied": False,
        "interpretation_notes": [
            "All comparisons use exact string identifiers; no title, author, semantic, or position-based matching is attempted.",
            "Each supplied marker object is preserved as an occurrence; repeated IDs and repeated marker spans are not deduplicated.",
            "An entry is called uncited only when both declared inventories are complete and all marker spans were parsed.",
            "Completeness is caller-declared; the utility cannot verify that source material was fully transcribed.",
            "Numbering mismatch outputs are review proposals, not verified mappings; no renumbering is performed.",
        ],
    }
    # Pass through runtime context at the JSON-value level only when supplied.
    for key in ("case_id", "output_contract"):
        if key in payload:
            result[key] = payload[key]
    return result


def _effective_state(marker_state: str, bibliography_state: str, has_unparsed: bool) -> str:
    if "truncated" in (marker_state, bibliography_state):
        return "truncated"
    if "partial" in (marker_state, bibliography_state) or has_unparsed:
        return "partial"
    return "complete"


def _assert_no_reparse_components(path: Path) -> None:
    """Reject symlink/junction/reparse components in an explicit output path."""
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


def write_new_report(path: Path, rendered: str) -> None:
    """Create a new local report only; never overwrite or follow links."""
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
    with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as stream:
        stream.write(rendered)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path, help="Caller-supplied JSON inventory")
    parser.add_argument("-o", "--output", type=Path, help="Write result JSON here; default is stdout")
    args = parser.parse_args(argv)
    try:
        payload = json.loads(args.input.read_text(encoding="utf-8"))
        result = reconcile(payload)
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2

    rendered = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    if args.output is None:
        sys.stdout.write(rendered)
    else:
        write_new_report(args.output.expanduser(), rendered)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
