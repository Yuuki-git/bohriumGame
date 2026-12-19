#!/usr/bin/env python3
"""Offline, conservative audit of paper-extracted JSON records."""
from __future__ import annotations

import argparse
import copy
import json
import re
import sys
from collections import defaultdict
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any


def canonical_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def load_json(path: Path) -> Any:
    with path.open("r", encoding="utf-8") as stream:
        return json.load(stream, parse_float=Decimal, parse_int=int)


def json_default(value: Any) -> Any:
    if isinstance(value, Decimal):
        return str(value)
    raise TypeError("not JSON serializable: " + type(value).__name__)


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(value, ensure_ascii=False, indent=2, default=json_default) + "\n"
    path.write_text(text, encoding="utf-8", newline="\n")


def token(value: Any) -> str:
    return str(value).strip().casefold()


def index_aliases(rules: dict) -> tuple[dict[str, str], list[str]]:
    index: dict[str, str] = {}
    errors: list[str] = []
    aliases = rules.get("field_aliases", {})
    if not isinstance(aliases, dict):
        return {}, ["field_aliases must be an object"]
    for canonical, entries in aliases.items():
        if not isinstance(canonical, str) or not isinstance(entries, list):
            errors.append("field_aliases entries must map string canonical names to lists")
            continue
        for alias in [canonical, *entries]:
            if not isinstance(alias, str):
                errors.append("field alias must be a string")
                continue
            key = token(alias)
            prior = index.get(key)
            if prior is not None and prior != canonical:
                errors.append(f"alias {alias!r} maps to both {prior!r} and {canonical!r}")
            else:
                index[key] = canonical
    return index, errors


def parse_number(raw: Any, format_id: Any, formats: dict, default_id: Any) -> tuple[Decimal | None, str | None]:
    if isinstance(raw, bool) or raw is None:
        return None, "value is not a number string"
    raw_text = str(raw).strip()
    if not raw_text:
        return None, "value is blank"
    exponent = ""
    exponent_match = re.search(r"([eE][+-]?\d+)$", raw_text)
    if exponent_match:
        exponent = exponent_match.group(1)
        raw_text = raw_text[:exponent_match.start()]
    if "e" in raw_text.casefold():
        return None, "invalid scientific-notation exponent"
    fmt_id = format_id if format_id is not None else default_id
    if fmt_id is None:
        unformatted = raw_text + exponent
        if re.fullmatch(r"[+-]?\d+(?:[eE][+-]?\d+)?", unformatted):
            try:
                return Decimal(unformatted), None
            except InvalidOperation:
                return None, "invalid numeric literal"
        return None, "punctuation-bearing value has no explicit number_format_id"
    fmt = formats.get(fmt_id)
    if not isinstance(fmt, dict):
        return None, f"unknown number_format_id {fmt_id!r}"
    decimal_sep = fmt.get("decimal_separator")
    grouping_sep = fmt.get("grouping_separator")
    if not isinstance(decimal_sep, str) or len(decimal_sep) != 1:
        return None, f"number format {fmt_id!r} lacks a one-character decimal_separator"
    if grouping_sep is not None and (not isinstance(grouping_sep, str) or len(grouping_sep) != 1 or grouping_sep == decimal_sep):
        return None, f"number format {fmt_id!r} has an invalid grouping_separator"
    if raw_text.count(decimal_sep) > 1:
        return None, "multiple decimal separators"
    parts = raw_text.split(decimal_sep)
    integer_part = parts[0]
    fractional_part = parts[1] if len(parts) == 2 else None
    signless = integer_part.lstrip("+-")
    if grouping_sep and grouping_sep in signless:
        grouped = signless.split(grouping_sep)
        if not grouped or not (1 <= len(grouped[0]) <= 3) or not grouped[0].isdigit() or any(len(g) != 3 or not g.isdigit() for g in grouped[1:]):
            return None, "grouping separator does not follow groups of three"
        integer_part = integer_part.replace(grouping_sep, "")
    elif grouping_sep and grouping_sep in raw_text and grouping_sep in (fractional_part or ""):
        return None, "grouping separator appears in fraction"
    if not re.fullmatch(r"[+-]?\d+", integer_part):
        return None, "invalid integer part"
    if fractional_part is not None and not fractional_part.isdigit():
        return None, "invalid fractional part"
    normalized = integer_part + ("." + fractional_part if fractional_part is not None else "") + exponent
    try:
        return Decimal(normalized), None
    except InvalidOperation:
        return None, "invalid decimal value"


def decimal_text(number: Decimal) -> str:
    if number == number.to_integral_value():
        return str(int(number))
    return format(number.normalize(), "f")


def number_value(number: Decimal) -> int | float:
    if number == number.to_integral_value():
        return int(number)
    return float(number)


def nested_get(record: dict, *keys: str) -> Any:
    current: Any = record
    for key in keys:
        if not isinstance(current, dict) or key not in current:
            return None
        current = current[key]
    return current


def map_fields(fields: Any, alias_index: dict, synonym_rules: list, row_issues: list, row_changes: list) -> dict:
    result: dict[str, Any] = {}
    if not isinstance(fields, dict):
        row_issues.append({"code": "invalid_fields", "detail": "fields must be an object"})
        return result
    hits: dict[str, list[str]] = defaultdict(list)
    for header in fields:
        if isinstance(header, str) and token(header) in alias_index:
            hits[alias_index[token(header)]].append(header)
    for canonical, headers in hits.items():
        if len(headers) > 1:
            row_issues.append({"code": "field_mapping_collision", "detail": f"headers {headers!r} all map to {canonical!r}"})
    for header, raw in fields.items():
        canonical = alias_index.get(token(header)) if isinstance(header, str) else None
        if canonical is None:
            row_issues.append({"code": "unmapped_field", "detail": f"source header {header!r} has no explicit alias"})
            continue
        if canonical in result:
            continue
        value = raw
        rule_id = "MAP-ALIAS:" + canonical + ":" + str(header)
        if canonical in {"entity", "measure"} and isinstance(raw, str):
            matches = [r for r in synonym_rules if isinstance(r, dict) and r.get("field") == canonical and isinstance(r.get("alias"), str) and token(r["alias"]) == token(raw)]
            if len(matches) > 1:
                row_issues.append({"code": "synonym_rule_collision", "detail": f"multiple synonym rules match {canonical}={raw!r}"})
            elif matches:
                rule = matches[0]
                if not isinstance(rule.get("rule_id"), str) or not isinstance(rule.get("canonical"), str):
                    row_issues.append({"code": "invalid_synonym_rule", "detail": "synonym rule needs string rule_id and canonical"})
                else:
                    value = rule["canonical"]
                    rule_id = rule["rule_id"]
        result[canonical] = value
        row_changes.append({"field": canonical, "source_header": header, "raw_value": raw, "normalized_value": value, "rule_id": rule_id})
    return result


def missing_meaning(raw: Any, markers: Any) -> str | None:
    if not isinstance(markers, list):
        return None
    for item in markers:
        if isinstance(item, dict) and "marker" in item and raw == item["marker"]:
            return str(item.get("meaning", "missing_marker"))
    return None


def exact_unit_rule(rules: list, measure: Any, unit: Any) -> tuple[dict | None, str | None]:
    matches = [r for r in rules if isinstance(r, dict) and r.get("measure") == measure and isinstance(r.get("source_units"), list) and unit in r["source_units"]]
    if len(matches) > 1:
        return None, "multiple unit rules match this measure and exact unit"
    if not matches:
        return None, "no explicit unit rule for this measure and exact source unit"
    rule = matches[0]
    if not isinstance(rule.get("rule_id"), str) or not isinstance(rule.get("target_unit"), str):
        return None, "unit rule lacks a string rule_id or target_unit"
    try:
        Decimal(str(rule["factor"]))
        Decimal(str(rule.get("offset", "0")))
    except (InvalidOperation, KeyError):
        return None, "unit rule factor/offset is not a valid decimal"
    return rule, None


def identity_key(record: dict) -> tuple | None:
    source_id = nested_get(record, "source", "source_id")
    locator = nested_get(record, "source", "locator")
    context = record.get("context")
    if not source_id or not isinstance(locator, dict) or not locator or not isinstance(context, dict) or not context:
        return None
    fields = record.get("canonical_fields", {})
    entity, measure = fields.get("entity"), fields.get("measure")
    if entity in (None, "") or measure in (None, ""):
        return None
    return source_id, canonical_json(locator), canonical_json(context), canonical_json(entity), canonical_json(measure)


def comparable_value(record: dict) -> tuple | None:
    norm = record.get("normalization", {})
    if norm.get("value_exact") is None:
        return None
    return norm.get("value_exact"), norm.get("unit")


def audit(data: Any, rules: Any) -> dict:
    if not isinstance(data, dict) or not isinstance(data.get("records"), list):
        raise ValueError("input must be an object with a records array")
    if not isinstance(rules, dict):
        raise ValueError("rules must be a JSON object")
    alias_index, rule_errors = index_aliases(rules)
    if rule_errors:
        raise ValueError("invalid field aliases: " + "; ".join(rule_errors))
    input_records = data["records"]
    records_out: list[dict] = []
    changes: list[dict] = []
    pending: list[dict] = []
    missing_info: list[dict] = []
    row_ids: list[Any] = []
    seen_ids: set[str] = set()
    duplicate_events: list[dict] = []
    pending_review = False
    synonym_rules = rules.get("synonym_rules", [])
    unit_rules = rules.get("unit_rules", [])
    number_formats = rules.get("number_formats", {})
    missing_markers = rules.get("missing_markers", [])

    for source_record in input_records:
        original = copy.deepcopy(source_record)
        record = copy.deepcopy(source_record) if isinstance(source_record, dict) else {"invalid_record_value": source_record}
        row_id = record.get("row_id")
        row_ids.append(row_id)
        row_issues: list[dict] = []
        row_changes: list[dict] = []
        if not isinstance(row_id, str) or not row_id:
            row_issues.append({"code": "missing_row_id", "detail": "row_id must be a non-empty supplied string"})
            pending_review = True
        elif row_id in seen_ids:
            row_issues.append({"code": "duplicate_row_id", "detail": "row_id is not unique"})
            pending_review = True
        else:
            seen_ids.add(row_id)
        accepted = rules.get("accepted_record_origins", ["paper_extraction", "organizer_augmentation", "unknown"])
        origin = record.get("record_origin", "unknown")
        if origin not in accepted:
            row_issues.append({"code": "unknown_record_origin", "detail": "preserve and confirm supplied record_origin"})
            pending_review = True
        canonical = map_fields(record.get("fields"), alias_index, synonym_rules if isinstance(synonym_rules, list) else [], row_issues, row_changes)
        raw_value = canonical.get("value")
        raw_unit = canonical.get("unit")
        measure = canonical.get("measure")
        number = None
        value_exact = None
        normalized_unit = raw_unit
        conversion = None
        missing = missing_meaning(raw_value, missing_markers)
        if missing is not None:
            row_issues.append({"code": "missing_value", "detail": f"input marker means {missing}; no value imputed"})
            pending.append({"row_id": row_id, "kind": "missing_value", "reason": missing})
            missing_info.append({"row_id": row_id, "field": "value", "reason": missing})
            pending_review = True
        elif "value" not in canonical:
            row_issues.append({"code": "missing_value_field", "detail": "no canonical value field was mapped"})
            pending.append({"row_id": row_id, "kind": "missing_value_field", "reason": "value field absent"})
            missing_info.append({"row_id": row_id, "field": "value", "reason": "not supplied in mapped fields"})
            pending_review = True
        else:
            number, number_error = parse_number(raw_value, record.get("number_format_id"), number_formats if isinstance(number_formats, dict) else {}, rules.get("default_number_format_id"))
            if number_error:
                row_issues.append({"code": "unparsed_number", "detail": number_error})
                pending.append({"row_id": row_id, "kind": "unparsed_number", "raw_value": raw_value, "reason": number_error})
                pending_review = True
            elif raw_unit in (None, ""):
                row_issues.append({"code": "missing_unit", "detail": "numeric value has no explicit unit"})
                pending.append({"row_id": row_id, "kind": "missing_unit", "raw_value": raw_value, "reason": "unit absent"})
                pending_review = True
            else:
                unit_rule, unit_error = exact_unit_rule(unit_rules if isinstance(unit_rules, list) else [], measure, raw_unit)
                if unit_error:
                    row_issues.append({"code": "unknown_or_ambiguous_unit", "detail": unit_error})
                    pending.append({"row_id": row_id, "kind": "unknown_or_ambiguous_unit", "raw_unit": raw_unit, "measure": measure, "reason": unit_error})
                    pending_review = True
                else:
                    factor = Decimal(str(unit_rule["factor"]))
                    offset = Decimal(str(unit_rule.get("offset", "0")))
                    number = number * factor + offset
                    normalized_unit = unit_rule["target_unit"]
                    value_exact = decimal_text(number)
                    conversion = {"rule_id": unit_rule["rule_id"], "formula": unit_rule.get("formula", "target = source × factor + offset"), "factor": str(factor), "offset": str(offset), "source_unit": raw_unit, "target_unit": normalized_unit}
                    row_changes.append({"field": "value", "raw_value": raw_value, "raw_unit": raw_unit, "normalized_value_exact": value_exact, "normalized_unit": normalized_unit, "rule_id": unit_rule["rule_id"], "formula": conversion["formula"]})
        source = record.get("source") if isinstance(record.get("source"), dict) else {}
        context = record.get("context") if isinstance(record.get("context"), dict) else {}
        if not source.get("source_id") or not isinstance(source.get("locator"), dict) or not source.get("locator"):
            row_issues.append({"code": "source_anchor_incomplete", "detail": "source_id and non-empty locator are required for source grouping; verify against paper"})
            pending.append({"row_id": row_id, "kind": "source_anchor_review", "reason": "source identifier/locator absent or incomplete"})
            pending_review = True
        else:
            pending.append({"row_id": row_id, "kind": "source_anchor_not_verified", "reason": "helper does not open or validate the original paper"})
            pending_review = True
        if not context:
            row_issues.append({"code": "context_incomplete", "detail": "context is absent; no identity comparison will use a wildcard"})
            pending.append({"row_id": row_id, "kind": "context_review", "reason": "context absent"})
            pending_review = True
        canonical["value"] = raw_value if missing is None else None
        canonical["unit"] = raw_unit
        out_row = {
            "row_id": row_id,
            "record_origin": origin,
            "input_record": original,
            "source": copy.deepcopy(source),
            "context": copy.deepcopy(context),
            "canonical_fields": canonical,
            "normalization": {
                "raw_value": raw_value,
                "raw_unit": raw_unit,
                "value_exact": value_exact,
                "value": number_value(Decimal(value_exact)) if value_exact is not None else None,
                "unit": normalized_unit,
                "number_format_id": record.get("number_format_id", rules.get("default_number_format_id")),
                "conversion": conversion,
                "status": "missing" if missing is not None else ("normalized" if value_exact is not None and conversion else "pending")
            },
            "field_changes": row_changes,
            "issues": row_issues
        }
        records_out.append(out_row)
        for change in row_changes:
            changes.append({"row_id": row_id, **change})

    by_source_cell: dict[tuple, list[dict]] = defaultdict(list)
    for row in records_out:
        key = identity_key(row)
        if key is not None:
            by_source_cell[key].append(row)
    for key, group in by_source_cell.items():
        if len(group) < 2:
            continue
        vals = [comparable_value(item) for item in group]
        equal = all(value is not None for value in vals) and len(set(vals)) == 1
        event = {
            "classification": "duplicate_extraction_candidate" if equal else "same_source_cell_conflict_or_incomparable",
            "row_ids": [item.get("row_id") for item in group],
            "basis": {"source_id": key[0], "locator_json": key[1], "context_json": key[2], "entity_json": key[3], "measure_json": key[4]},
            "comparison": "normalized value and unit equal" if equal else "values differ or cannot be safely compared",
            "action": "retain every row; verify provenance and source cell; human decides whether duplicate extraction"
        }
        if len({item.get("record_origin") for item in group}) > 1:
            event["origin_warning"] = "group mixes input record_origin values; organizer variants are not author data"
        duplicate_events.append(event)
        pending.append({"row_ids": event["row_ids"], "kind": event["classification"], "reason": event["action"]})
        pending_review = True

    by_experiment: dict[tuple, list[dict]] = defaultdict(list)
    for row in records_out:
        context = row.get("context", {})
        source_id = nested_get(row, "source", "source_id")
        experiment = context.get("experiment_id") if isinstance(context, dict) else None
        sample = context.get("sample_id", context.get("observation_id")) if isinstance(context, dict) else None
        replicate = context.get("replicate_id") if isinstance(context, dict) else None
        condition = context.get("condition") if isinstance(context, dict) else None
        fields = row.get("canonical_fields", {})
        if source_id and experiment and sample and replicate and condition is not None and fields.get("entity") not in (None, "") and fields.get("measure") not in (None, ""):
            key = (source_id, canonical_json(experiment), canonical_json(sample), canonical_json(condition), canonical_json(fields["entity"]), canonical_json(fields["measure"]))
            by_experiment[key].append(row)
    for key, group in by_experiment.items():
        replicate_ids = {canonical_json(row.get("context", {}).get("replicate_id")) for row in group}
        locations = {canonical_json(nested_get(row, "source", "locator")) for row in group}
        if len(group) > 1 and len(replicate_ids) > 1 and len(locations) > 1:
            event = {
                "classification": "repeated_experiment_candidate",
                "row_ids": [row.get("row_id") for row in group],
                "basis": {"source_id": key[0], "experiment_id": key[1], "sample_id": key[2], "condition": key[3], "entity": key[4], "measure": key[5]},
                "replicate_ids": sorted(replicate_ids),
                "action": "retain each observation; this is not a duplicate-extraction merge"
            }
            duplicate_events.append(event)
            pending.append({"row_ids": event["row_ids"], "kind": event["classification"], "reason": event["action"]})
            pending_review = True

    unique_count = len(seen_ids)
    ledger = [
        {"check": "input_records_array", "status": "pass", "detail": f"read {len(input_records)} input record positions"},
        {"check": "row_id_presence_and_uniqueness", "status": "pass" if unique_count == len(input_records) and all(isinstance(x, str) and x for x in row_ids) else "fail", "detail": f"{unique_count} unique supplied IDs for {len(input_records)} rows"},
        {"check": "original_record_preservation", "status": "pass" if len(records_out) == len(input_records) and all(row.get("input_record") == original for row, original in zip(records_out, input_records)) else "fail", "detail": "each input row is embedded unchanged"},
        {"check": "explicit_rule_application", "status": "fail" if any(issue["code"] in {"unparsed_number", "unknown_or_ambiguous_unit", "field_mapping_collision", "unmapped_field", "synonym_rule_collision"} for row in records_out for issue in row["issues"]) else "pass", "detail": "see row issues and pending_review for unhandled rules"},
        {"check": "source_anchor_verification", "status": "fail", "detail": "not performed by this offline helper; verify every locator and quote against the original paper"},
        {"check": "scientific_merge_adjudication", "status": "fail" if duplicate_events else "pass", "detail": "no rows are merged; candidates require source/context review"}
    ]
    has_blocking = not input_records or any("missing_row_id" in [issue.get("code") for issue in row["issues"]] for row in records_out)
    case_status = "blocked" if has_blocking else "partial" if pending_review or any(entry["status"] == "fail" for entry in ledger) else "completed"
    return {
        "schema_version": "paper-cleaning-audit-v1",
        "ruleset_id": rules.get("ruleset_id"),
        "parse_status": "ok",
        "case_status": case_status,
        "record_count_input": len(input_records),
        "record_count_output": len(records_out),
        "records": records_out,
        "changes": changes,
        "duplicate_events": duplicate_events,
        "pending_review": pending,
        "missing_information": missing_info,
        "verification": ledger,
        "notes": ["This audit is deterministic and offline; it does not verify source quotations or decide scientific equivalence.", "Original input rows are retained. No automatic merge or imputation is performed."]
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("--rules", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        result = audit(load_json(args.input), load_json(args.rules))
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as exc:
        print(f"input/rules error: {exc}", file=sys.stderr)
        return 2
    try:
        write_json(args.output, result)
    except OSError as exc:
        print(f"output error: {exc}", file=sys.stderr)
        return 3
    print(json.dumps({"output": str(args.output), "parse_status": result["parse_status"], "case_status": result["case_status"], "record_count": result["record_count_output"], "pending_review_count": len(result["pending_review"])}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
