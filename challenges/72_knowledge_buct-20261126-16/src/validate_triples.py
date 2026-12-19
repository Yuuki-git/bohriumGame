#!/usr/bin/env python3
"""Local validator for proposed source-grounded triples; never an extractor.

The input wrapper and validation report are package-local interfaces, not an
official benchmark/ARM schema. No network, model, or package installation is
used. The report preserves optional case_id/output_contract fields verbatim.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

CHALLENGE_ID = "buct-20261126-16"
SCHEMA_VERSION = "local-triple-validation/1.0"
ALLOWED_RELATIONS = ("使用", "属于", "验证", "对比")


def _error(errors: list[dict[str, str]], code: str, path: str, message: str) -> None:
    errors.append({"code": code, "path": path, "message": message})


def _span(
    source: str,
    value: Any,
    expected: str,
    path: str,
    errors: list[dict[str, str]],
) -> tuple[int, int] | None:
    """Validate one local zero-based, end-exclusive source span."""
    if not isinstance(value, dict):
        _error(errors, "span_required", path, "Expected an object with integer start and end offsets.")
        return None
    start, end = value.get("start"), value.get("end")
    if (not isinstance(start, int) or isinstance(start, bool)
            or not isinstance(end, int) or isinstance(end, bool)):
        _error(errors, "span_offsets_must_be_integers", path, "Offsets must be integers, not booleans or other types.")
        return None
    if start < 0 or end <= start or end > len(source):
        _error(errors, "span_out_of_range", path, "Span must be non-empty and within source_text bounds.")
        return None
    if source[start:end] != expected:
        _error(errors, "span_text_mismatch", path, "source_text[start:end] must equal the associated text exactly.")
        return None
    return start, end


def validate_payload(payload: Any) -> dict[str, Any]:
    """Return a mechanical validation report without extracting or rewriting facts."""
    errors: list[dict[str, str]] = []
    if not isinstance(payload, dict):
        _error(errors, "top_level_object_required", "$", "Input must be a JSON object.")
        return {
            "schema_version": SCHEMA_VERSION,
            "challenge_id": CHALLENGE_ID,
            "status": "invalid_local_input",
            "scope": "mechanical_validation_only_not_extraction_or_official_completion",
            "allowed_relations": list(ALLOWED_RELATIONS),
            "triple_count": None,
            "validation_errors": errors,
        }

    source = payload.get("source_text")
    source_is_valid = isinstance(source, str) and bool(source.strip())
    if not isinstance(source, str):
        _error(errors, "source_text_required", "source_text", "source_text must be a string.")
    elif not source.strip():
        _error(errors, "source_text_empty", "source_text", "source_text must contain the actual supplied source text.")

    triples = payload.get("triples")
    if not isinstance(triples, list):
        _error(errors, "triples_list_required", "triples", "triples must be a list of proposed triple objects.")
        triple_count: int | None = None
    else:
        triple_count = len(triples)
        for index, triple in enumerate(triples):
            base = f"triples[{index}]"
            if not isinstance(triple, dict):
                _error(errors, "triple_object_required", base, "Each triple must be an object.")
                continue

            text_values: dict[str, str] = {}
            for field in ("head", "tail", "evidence"):
                value = triple.get(field)
                if not isinstance(value, str) or not value:
                    _error(errors, f"{field}_required", f"{base}.{field}", f"{field} must be a non-empty string.")
                else:
                    text_values[field] = value

            relation = triple.get("relation")
            if not isinstance(relation, str) or relation not in ALLOWED_RELATIONS:
                _error(
                    errors,
                    "relation_not_allowed",
                    f"{base}.relation",
                    "relation must exactly match one of 使用, 属于, 验证, 对比.",
                )

            if not source_is_valid:
                continue
            assert isinstance(source, str)

            head_range = None
            if "head" in text_values:
                head_range = _span(source, triple.get("head_span"), text_values["head"], f"{base}.head_span", errors)
            elif "head_span" not in triple:
                _error(errors, "span_required", f"{base}.head_span", "A head source span is required.")

            tail_range = None
            if "tail" in text_values:
                tail_range = _span(source, triple.get("tail_span"), text_values["tail"], f"{base}.tail_span", errors)
            elif "tail_span" not in triple:
                _error(errors, "span_required", f"{base}.tail_span", "A tail source span is required.")

            evidence_range = None
            if "evidence" in text_values:
                evidence_range = _span(
                    source, triple.get("evidence_span"), text_values["evidence"], f"{base}.evidence_span", errors
                )
                if text_values["evidence"] not in source:
                    _error(
                        errors,
                        "evidence_not_verbatim_in_source",
                        f"{base}.evidence",
                        "evidence must occur verbatim and contiguously in source_text.",
                    )
            elif "evidence_span" not in triple:
                _error(errors, "span_required", f"{base}.evidence_span", "An evidence source span is required.")

            if evidence_range is not None:
                ev_start, ev_end = evidence_range
                for field, entity_range in (("head", head_range), ("tail", tail_range)):
                    if entity_range is not None and not (ev_start <= entity_range[0] and entity_range[1] <= ev_end):
                        _error(
                            errors,
                            "entity_span_outside_evidence",
                            f"{base}.{field}_span",
                            "Both entity spans must fall inside that triple's evidence span.",
                        )

    report: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "challenge_id": CHALLENGE_ID,
        "status": "valid_local_input" if not errors else "invalid_local_input",
        "scope": "mechanical_validation_only_not_extraction_or_official_completion",
        "allowed_relations": list(ALLOWED_RELATIONS),
        "triple_count": triple_count,
        "validation_errors": errors,
        "sentence_completeness": "not_machine_verified; caller must supply the complete original sentence verbatim",
        "relation_semantics_and_exhaustiveness": "not_machine_verified; human review required",
    }
    # Preserve these potentially runtime-owned fields exactly and do not interpret
    # or coerce the output contract. Presence, including an explicit null, matters.
    for key in ("case_id", "output_contract"):
        if key in payload:
            report[key] = payload[key]
    if "output_contract" in payload:
        report["output_contract_status"] = "preserved_opaque_not_interpreted"
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Mechanically validate locally supplied triples against their exact source text; does not extract triples."
    )
    parser.add_argument("--input", required=True, help="Path to a JSON object using this package's local wrapper")
    parser.add_argument("--output", help="Optional path for the local validation report JSON")
    args = parser.parse_args(argv)

    input_path = Path(args.input).expanduser().resolve()
    try:
        payload = json.loads(input_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        print(f"Could not read local JSON input: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2

    report = validate_payload(payload)
    rendered = json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    if args.output:
        output_path = Path(args.output).expanduser().resolve()
        if output_path == input_path:
            print("Refusing to overwrite the supplied input file with a validation report.", file=sys.stderr)
            return 2
        try:
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_text(rendered, encoding="utf-8")
        except OSError as exc:
            print(f"Could not write local validation report: {type(exc).__name__}: {exc}", file=sys.stderr)
            return 2
    else:
        sys.stdout.write(rendered)

    return 0 if report["status"] == "valid_local_input" else 2


if __name__ == "__main__":
    raise SystemExit(main())
