#!/usr/bin/env python3
"""Validate Methods claim-to-source coverage without drafting Methods prose."""
from __future__ import annotations

import argparse
import copy
import json
import re
import sys
from pathlib import Path
from typing import Any

SCHEMA_VERSION = "methods-evidence-map-v1"
REQUIRED_FIELDS = {
    "design": (
        "study_design",
        "setting",
        "population_and_eligibility",
        "sampling_or_allocation",
        "groups_and_procedures",
        "outcomes_and_measurement",
        "target_sample_size",
        "sample_size_basis",
    ),
    "statistics": (
        "analysis_population",
        "tests_and_comparisons",
        "descriptive_statistics",
        "assumption_or_model_handling",
        "alpha_and_multiplicity",
        "missing_data_handling",
        "software_and_version",
    ),
    "ethics": (
        "review_determination",
        "review_body_and_reference",
        "consent_or_waiver",
        "participant_protections",
    ),
}
SOURCE_KINDS = {
    "protocol_record",
    "methods_record",
    "analysis_plan",
    "ethics_record",
    "sample_count_only",
    "results_only",
    "unknown",
}
SECTION_SOURCE_KINDS = {
    "design": {"protocol_record", "methods_record", "sample_count_only"},
    "statistics": {"protocol_record", "methods_record", "analysis_plan"},
    "ethics": {"protocol_record", "methods_record", "ethics_record"},
}
TODO_RE = re.compile(r"^\s*(?:TODO|TBD|TBC)\b", re.IGNORECASE)
COUNT_ONLY_RE = re.compile(
    r"^\s*(?:(?:the\s+)?(?:sample\s+size\s+(?:was|of)\s*)?|n\s*=\s*)?"
    r"\d+(?:\s*(?:participants?|patients?|subjects?|cases?|records?|samples?))?"
    r"\s*[.!]?\s*$",
    re.IGNORECASE,
)
GROUP_OR_TEST_COUNT_RE = re.compile(
    r"^\s*(?:(?:there\s+were|a\s+total\s+of|the\s+study\s+included)\s+)?"
    r"(?:\d+|zero|one|two|three|four|five|six|seven|eight|nine|ten|several|multiple)\s+"
    r"(?:(?:comparator|control|treatment|statistical)\s+)?(?:groups?|tests?)"
    r"(?:\s+(?:were|was|are|is)\s+(?:used|conducted|performed|included|allocated))?"
    r"[.!]?\s*$",
    re.IGNORECASE,
)


def _todo(value: Any) -> bool:
    return not isinstance(value, str) or not value.strip() or bool(TODO_RE.match(value))


def _is_count_only_quote(quote: str) -> bool:
    compact = " ".join(quote.split())
    return bool(COUNT_ONLY_RE.fullmatch(compact))


def _is_group_or_test_count_quote(quote: str) -> bool:
    compact = " ".join(quote.split())
    return bool(GROUP_OR_TEST_COUNT_RE.fullmatch(compact))


def _add_error(errors: list[dict[str, str]], code: str, path: str, message: str) -> None:
    errors.append({"code": code, "path": path, "message": message})


def validate(document: Any) -> dict[str, Any]:
    """Return evidence-coverage states and exact-span validation findings."""
    errors: list[dict[str, str]] = []
    if not isinstance(document, dict):
        return {
            "schema_version": SCHEMA_VERSION,
            "overall_status": "BLOCKED",
            "sections": {},
            "errors": [{"code": "root_not_object", "path": "$", "message": "Input must be a JSON object."}],
            "identity": {},
            "evidence_coverage_only": True,
        }

    if document.get("schema_version") != SCHEMA_VERSION:
        _add_error(errors, "schema_version", "$.schema_version", f"Expected {SCHEMA_VERSION!r}.")

    sources_by_id: dict[str, dict[str, Any]] = {}
    invalid_source_ids: set[str] = set()
    sources = document.get("sources", [])
    if not isinstance(sources, list):
        _add_error(errors, "sources_not_list", "$.sources", "sources must be a list.")
        sources = []
    for index, source in enumerate(sources):
        path = f"$.sources[{index}]"
        if not isinstance(source, dict):
            _add_error(errors, "source_not_object", path, "Each source must be an object.")
            continue
        source_id = source.get("source_id")
        if not isinstance(source_id, str) or not source_id.strip() or _todo(source_id):
            _add_error(errors, "source_id_missing", f"{path}.source_id", "Supply a stable, non-placeholder source_id.")
            continue
        if source_id in sources_by_id:
            _add_error(errors, "duplicate_source_id", f"{path}.source_id", f"Duplicate source_id {source_id!r}.")
            continue
        source_kind = source.get("source_kind")
        text = source.get("text")
        if not isinstance(source_kind, str) or source_kind not in SOURCE_KINDS:
            _add_error(errors, "source_kind_invalid", f"{path}.source_kind", "Use a documented source_kind from the template.")
            invalid_source_ids.add(source_id)
        if not isinstance(text, str) or not text.strip() or _todo(text):
            _add_error(errors, "source_text_missing", f"{path}.text", "Paste the supplied source text verbatim; a TODO is not evidence.")
            invalid_source_ids.add(source_id)
        sources_by_id[source_id] = source

    claims = document.get("claims", [])
    if not isinstance(claims, list):
        _add_error(errors, "claims_not_list", "$.claims", "claims must be a list.")
        claims = []

    valid_fields: dict[str, set[str]] = {section: set() for section in REQUIRED_FIELDS}
    section_errors: dict[str, list[dict[str, str]]] = {section: [] for section in REQUIRED_FIELDS}
    seen_claim_ids: set[str] = set()

    for index, claim in enumerate(claims):
        path = f"$.claims[{index}]"
        if not isinstance(claim, dict):
            _add_error(errors, "claim_not_object", path, "Each claim must be an object.")
            continue
        claim_id = claim.get("claim_id")
        if not isinstance(claim_id, str) or not claim_id.strip() or _todo(claim_id):
            _add_error(errors, "claim_id_missing", f"{path}.claim_id", "Supply a stable, non-placeholder claim_id.")
            continue
        if claim_id in seen_claim_ids:
            _add_error(errors, "duplicate_claim_id", f"{path}.claim_id", f"Duplicate claim_id {claim_id!r}.")
            continue
        seen_claim_ids.add(claim_id)

        section = claim.get("section")
        field = claim.get("field")
        if not isinstance(section, str) or section not in REQUIRED_FIELDS:
            _add_error(errors, "section_invalid", f"{path}.section", "section must be design, statistics, or ethics.")
            continue
        if not isinstance(field, str) or field not in REQUIRED_FIELDS[section]:
            error = {"code": "field_invalid", "path": f"{path}.field", "message": f"Unknown required field for section {section!r}."}
            errors.append(error)
            section_errors[section].append(error)
            continue

        statement = claim.get("statement")
        evidence = claim.get("evidence", [])
        if statement is None or (isinstance(statement, str) and _todo(statement)):
            if evidence not in ([], None):
                error = {"code": "todo_has_evidence", "path": f"{path}.evidence", "message": "A TODO placeholder is not a claim and must not carry evidence."}
                errors.append(error)
                section_errors[section].append(error)
            continue
        if not isinstance(statement, str):
            error = {"code": "statement_invalid", "path": f"{path}.statement", "message": "statement must be a single non-placeholder Methods sentence."}
            errors.append(error)
            section_errors[section].append(error)
            continue
        if not isinstance(evidence, list) or not evidence:
            error = {"code": "evidence_missing", "path": f"{path}.evidence", "message": "Every non-TODO claim needs at least one exact direct evidence span."}
            errors.append(error)
            section_errors[section].append(error)
            continue

        claim_valid = True
        for evidence_index, item in enumerate(evidence):
            evidence_path = f"{path}.evidence[{evidence_index}]"
            if not isinstance(item, dict):
                error = {"code": "evidence_not_object", "path": evidence_path, "message": "Each evidence pointer must be an object."}
                errors.append(error)
                section_errors[section].append(error)
                claim_valid = False
                continue
            source_id = item.get("source_id")
            source = sources_by_id.get(source_id) if isinstance(source_id, str) else None
            if source is None:
                error = {"code": "source_not_found", "path": f"{evidence_path}.source_id", "message": "Evidence must point to a supplied source_id."}
                errors.append(error)
                section_errors[section].append(error)
                claim_valid = False
                continue
            if source_id in invalid_source_ids:
                error = {"code": "source_invalid", "path": f"{evidence_path}.source_id", "message": "This source has invalid metadata or placeholder text and cannot support a claim."}
                errors.append(error)
                section_errors[section].append(error)
                claim_valid = False
                continue

            start, end, quote = item.get("start"), item.get("end"), item.get("quote")
            source_text = source.get("text")
            if (not isinstance(start, int) or isinstance(start, bool) or not isinstance(end, int)
                    or isinstance(end, bool) or not isinstance(quote, str) or not isinstance(source_text, str)
                    or start < 0 or end <= start or end > len(source_text) or source_text[start:end] != quote):
                error = {"code": "span_not_exact", "path": evidence_path, "message": "start/end must identify quote exactly in the verbatim source text (0-based Python character offsets; end exclusive)."}
                errors.append(error)
                section_errors[section].append(error)
                claim_valid = False
                continue

            if item.get("relation") != "direct":
                error = {"code": "relation_not_direct", "path": f"{evidence_path}.relation", "message": "Only explicitly direct evidence is accepted; inferred/indirect links are not."}
                errors.append(error)
                section_errors[section].append(error)
                claim_valid = False

            source_kind = source.get("source_kind")
            if not isinstance(source_kind, str) or source_kind == "results_only" or source_kind not in SECTION_SOURCE_KINDS[section]:
                error = {"code": "source_kind_not_eligible", "path": f"{evidence_path}.source_id", "message": f"{source_kind!r} evidence cannot support a {section} Methods claim."}
                errors.append(error)
                section_errors[section].append(error)
                claim_valid = False
            if source_kind == "sample_count_only" and not (section == "design" and field == "target_sample_size"):
                error = {"code": "sample_count_overreach", "path": evidence_path, "message": "A sample count alone can support only the target_sample_size field; it cannot establish design, tests, or ethics."}
                errors.append(error)
                section_errors[section].append(error)
                claim_valid = False
            count_is_sample_size = _is_count_only_quote(quote) and section == "design" and field == "target_sample_size"
            if (_is_count_only_quote(quote) and not count_is_sample_size) or _is_group_or_test_count_quote(quote):
                error = {"code": "count_quote_overreach", "path": evidence_path, "message": "A sample-size count may support only target_sample_size; group/test counts alone support no Methods field."}
                errors.append(error)
                section_errors[section].append(error)
                claim_valid = False

        if claim_valid:
            valid_fields[section].add(field)

    sections: dict[str, dict[str, Any]] = {}
    for section, required in REQUIRED_FIELDS.items():
        missing = [field for field in required if field not in valid_fields[section]]
        issues = section_errors[section]
        if not missing and not issues:
            state = "COMPLETE"
        elif valid_fields[section]:
            state = "PARTIAL"
        else:
            state = "BLOCKED"
        sections[section] = {
            "status": state,
            "required_fields": list(required),
            "supported_fields": [field for field in required if field in valid_fields[section]],
            "missing_fields": missing,
            "error_count": len(issues),
        }

    states = [section["status"] for section in sections.values()]
    if all(state == "COMPLETE" for state in states):
        overall = "COMPLETE" if not errors else "PARTIAL"
    elif any(state in {"COMPLETE", "PARTIAL"} for state in states):
        overall = "PARTIAL"
    else:
        overall = "BLOCKED"

    return {
        "schema_version": SCHEMA_VERSION,
        "overall_status": overall,
        "sections": sections,
        "claim_evidence_map": copy.deepcopy(claims),
        "errors": errors,
        "identity": {
            "challenge_id": copy.deepcopy(document.get("challenge_id")),
            "case_id": copy.deepcopy(document.get("case_id")),
            "output_contract": copy.deepcopy(document.get("output_contract")),
        },
        "evidence_coverage_only": True,
        "warning": "COMPLETE means required-field evidence coverage only; it is not scientific, ethical, or semantic approval and does not generate a Methods paragraph.",
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, help="JSON claim/evidence map")
    parser.add_argument("--output", help="Optional path for JSON report; stdout is used otherwise")
    args = parser.parse_args(argv)
    input_path = Path(args.input)
    try:
        document = json.loads(input_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        print(f"input error: {exc}", file=sys.stderr)
        return 2
    report = validate(document)
    rendered = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    if args.output:
        try:
            Path(args.output).write_text(rendered, encoding="utf-8")
        except OSError as exc:
            print(f"output error: {exc}", file=sys.stderr)
            return 2
    else:
        sys.stdout.write(rendered)
    return 2 if report["errors"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
