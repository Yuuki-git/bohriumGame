#!/usr/bin/env python3
"""Conservative local reference-list audit helper; not a GB/T formatter."""

from __future__ import annotations

import argparse
import itertools
import json
import os
import re
import stat
import sys
from pathlib import Path
from typing import Any

CHALLENGE_ID = "buct-20261126-19"

# Exact, documented substitutions only. Do not replace this with NFKC or
# broad punctuation folding: original text remains available in every record.
_PUNCTUATION_MAP = str.maketrans(
    {
        "，": ",",
        "．": ".",
        "：": ":",
        "；": ";",
        "（": "(",
        "）": ")",
        "［": "[",
        "］": "]",
    }
)

_TYPE_CATEGORIES = {
    "J": "journal_article",
    "M": "monograph",
    "C": "conference_proceedings_or_paper",
    "D": "thesis_or_dissertation",
    "N": "newspaper_item",
    "R": "report",
    "S": "standard",
    "P": "patent",
    "EB/OL": "online_electronic_resource",
}
_TYPE_MARKER = re.compile(r"\[(EB/OL|J|M|C|D|N|R|S|P)\]")
_FIELD_NAMES = ("volume", "issue", "pages", "doi")


def normalize_reference_text(text: str) -> str:
    """Apply only the explicitly listed punctuation and whitespace changes."""
    if not isinstance(text, str):
        return ""
    translated = text.translate(_PUNCTUATION_MAP)
    return " ".join(translated.split())


def _has_value(value: Any) -> bool:
    if value is None:
        return False
    if isinstance(value, str):
        return bool(value.strip())
    return True


def _field_status(record: dict[str, Any], field_name: str) -> dict[str, str]:
    fields = record.get("fields")
    fields = fields if isinstance(fields, dict) else {}
    explicit_missing = record.get("explicitly_missing_fields")
    explicit_missing = explicit_missing if isinstance(explicit_missing, list) else []
    explicitly_marked = field_name in explicit_missing
    is_supplied = field_name in fields
    value = fields.get(field_name)

    if isinstance(value, dict):
        declared = value.get("status")
        if declared in ("missing", "explicitly_missing"):
            explicitly_marked = True
        if declared == "present":
            if _has_value(value.get("value")):
                state = "present"
            else:
                state = "empty"
        elif declared in ("missing", "explicitly_missing"):
            state = "explicitly_missing"
        elif "value" in value:
            state = "present" if _has_value(value.get("value")) else "empty"
        else:
            state = "unknown"
    elif not is_supplied:
        state = "unknown"
    else:
        state = "present" if _has_value(value) else "empty"

    if explicitly_marked:
        if state == "present":
            state = "conflict_explicitly_missing_and_present"
        else:
            state = "explicitly_missing"

    if state == "unknown":
        evidence = "not supplied as structured field"
    elif state == "empty":
        evidence = f"structured fields.{field_name} supplied empty"
    elif state == "explicitly_missing":
        evidence = "explicit missing marker supplied"
    elif state == "conflict_explicitly_missing_and_present":
        evidence = "conflicting structured value and explicit-missing marker"
    else:
        evidence = f"structured fields.{field_name} supplied non-empty"
    return {"status": state, "evidence": evidence}


def _type_assessment(text: str, record: dict[str, Any]) -> dict[str, Any]:
    evidence: list[dict[str, str]] = []
    codes: list[str] = []

    for match in _TYPE_MARKER.finditer(text):
        code = match.group(1)
        codes.append(code)
        evidence.append({"source": "raw_text_marker", "marker": f"[{code}]"})

    supplied_code = record.get("type_code")
    if isinstance(supplied_code, str) and supplied_code.strip():
        candidate = supplied_code.strip()
        if candidate.startswith("[") and candidate.endswith("]"):
            candidate = candidate[1:-1]
        if candidate in _TYPE_CATEGORIES:
            codes.append(candidate)
            evidence.append({"source": "structured_type_code", "marker": f"[{candidate}]"})
        else:
            evidence.append({"source": "unrecognized_structured_type_code", "marker": supplied_code})

    unique_codes = list(dict.fromkeys(codes))
    if len(unique_codes) == 1:
        code = unique_codes[0]
        return {
            "status": "supported_by_explicit_code",
            "type_code": code,
            "category": _TYPE_CATEGORIES[code],
            "evidence": evidence,
        }
    if len(unique_codes) > 1:
        return {
            "status": "ambiguous_conflicting_codes",
            "type_code": None,
            "category": None,
            "evidence": evidence,
        }
    return {
        "status": "unknown_no_recognized_type_evidence",
        "type_code": None,
        "category": None,
        "evidence": evidence,
    }


def analyze_payload(payload: Any) -> dict[str, Any]:
    """Return local analysis only; never merge or render a final bibliography."""
    if not isinstance(payload, dict):
        raise ValueError("Input must be a JSON object in the documented local wrapper.")
    if "references" not in payload or not isinstance(payload["references"], list):
        raise ValueError("Input must contain a 'references' array.")

    result: dict[str, Any] = {
        "package_status": "local_analysis_only_unverified_runtime_contract",
        "challenge_id": CHALLENGE_ID,
        "formatted_references": None,
        "formatting_status": "not_emitted_no_verified_runtime_contract_or_formatter",
        "merge_performed": False,
        "records": [],
        "duplicate_candidates": [],
        "normalization_applied": [
            "trim leading and trailing whitespace",
            "collapse each run of Unicode whitespace to one ASCII space",
            "map exactly: ，→, ．→. ：→: ；→; （→( ）→) ［→[ ］→]",
        ],
        "normalization_not_applied": [
            "no NFKC or broad Unicode compatibility normalization",
            "no case folding, transliteration, author reordering, date inference, DOI lookup, or field extraction from raw citation text",
            "no fuzzy duplicate matching or automatic merging",
        ],
    }
    # Preserve runtime envelope values exactly when the caller actually supplies them.
    for key in ("case_id", "output_contract"):
        if key in payload:
            result[key] = payload[key]

    normalized_by_position: list[tuple[int, str]] = []
    for position, item in enumerate(payload["references"], start=1):
        warnings: list[str] = []
        if isinstance(item, str):
            source_text = item
            source_kind = "string"
            record: dict[str, Any] = {}
            source_id: Any = None
        elif isinstance(item, dict):
            source_kind = "object"
            record = item
            source_id = item.get("id")
            if isinstance(item.get("text"), str):
                source_text = item["text"]
            else:
                source_text = ""
                warnings.append("object has no string 'text'; source text is empty for analysis")
            if "fields" in item and not isinstance(item.get("fields"), dict):
                warnings.append("'fields' is not an object; field states are unknown unless explicitly marked missing")
            if "explicitly_missing_fields" in item and not isinstance(item.get("explicitly_missing_fields"), list):
                warnings.append("'explicitly_missing_fields' is not an array; it was not interpreted")
        else:
            source_kind = "invalid_item"
            source_text = ""
            record = {}
            source_id = None
            warnings.append("reference entry is neither a string nor an object")

        normalized = normalize_reference_text(source_text)
        normalized_by_position.append((position, normalized))
        field_status = {name: _field_status(record, name) for name in _FIELD_NAMES}
        result["records"].append(
            {
                "input_position": position,
                "source_id": source_id,
                "source_kind": source_kind,
                "source_text": source_text,
                "normalized_text": normalized,
                "type_assessment": _type_assessment(source_text, record),
                "field_status": field_status,
                "warnings": warnings,
            }
        )

    for (position_a, text_a), (position_b, text_b) in itertools.combinations(normalized_by_position, 2):
        if text_a and text_a == text_b:
            result["duplicate_candidates"].append(
                {
                    "positions": [position_a, position_b],
                    "basis": "exact equality after documented normalization only",
                    "action": "review manually; not merged",
                }
            )
    return result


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
    """Create a new report only; never overwrite or follow a link."""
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
    parser.add_argument("input_json", help="explicit local JSON wrapper containing a references array")
    parser.add_argument("--output", help="optional path for the local analysis JSON; defaults to stdout")
    args = parser.parse_args(argv)

    try:
        with Path(args.input_json).open("r", encoding="utf-8") as stream:
            payload = json.load(stream)
        result = analyze_payload(payload)
        rendered = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
        if args.output:
            write_new_report(Path(args.output).expanduser(), rendered)
        else:
            sys.stdout.write(rendered)
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
