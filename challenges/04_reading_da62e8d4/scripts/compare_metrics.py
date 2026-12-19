#!/usr/bin/env python3
"""Validate and compare two methods' scalar metrics against frozen tolerances.

This tool checks caller-supplied structure and arithmetic only. It does not run
methods or authenticate source, measurement, or preregistration claims.
"""

import argparse
import json
import math
import sys
from pathlib import Path


class InputError(ValueError):
    """Raised when the comparison input cannot be audited safely."""


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise InputError(f"duplicate JSON key: {key!r}")
        result[key] = value
    return result


def _reject_constant(value):
    raise InputError(f"non-standard JSON numeric constant is not allowed: {value}")


def parse_json_text(text):
    try:
        return json.loads(
            text,
            object_pairs_hook=_unique_object,
            parse_constant=_reject_constant,
        )
    except json.JSONDecodeError as exc:
        raise InputError(f"invalid JSON: {exc}") from exc


def _mapping(value, label):
    if not isinstance(value, dict):
        raise InputError(f"{label} must be a JSON object")
    return value


def _nonempty_string(value, label):
    if not isinstance(value, str) or not value.strip():
        raise InputError(f"{label} must be a non-empty string")
    return value.strip()


def _finite_number(value, label, nonnegative=False):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise InputError(f"{label} must be a JSON number (not boolean)")
    if isinstance(value, int):
        # Keep arbitrary-precision JSON integers exact; float conversion would
        # collapse distinct values above 2**53 and could misclassify tolerance.
        number = value
    else:
        try:
            number = float(value)
        except (OverflowError, ValueError) as exc:
            raise InputError(f"{label} is outside the supported numeric range") from exc
        if not math.isfinite(number):
            raise InputError(f"{label} must be finite")
    if nonnegative and number < 0:
        raise InputError(f"{label} must be non-negative")
    return number


def compare_document(document):
    """Validate a comparison document and return an arithmetic-only report."""
    root = _mapping(document, "root")
    case_id = _nonempty_string(root.get("case_id"), "case_id")

    method_ids = root.get("method_ids")
    if not isinstance(method_ids, list) or len(method_ids) != 2:
        raise InputError("method_ids must contain exactly two method identifiers")
    method_ids = [_nonempty_string(item, f"method_ids[{i}]") for i, item in enumerate(method_ids)]
    if method_ids[0] == method_ids[1]:
        raise InputError("method_ids must be distinct")

    plan = _mapping(root.get("tolerance_plan"), "tolerance_plan")
    if plan.get("declared_before_run") is not True:
        raise InputError("tolerance_plan.declared_before_run must be true")
    declared_at = _nonempty_string(plan.get("declared_at"), "tolerance_plan.declared_at")
    evidence = _nonempty_string(plan.get("evidence"), "tolerance_plan.evidence")
    tolerance_metrics = _mapping(plan.get("metrics"), "tolerance_plan.metrics")
    if not tolerance_metrics:
        raise InputError("tolerance_plan.metrics must not be empty")

    reference_metrics = _mapping(root.get("reference_metrics"), "reference_metrics")
    metric_ids = set(tolerance_metrics)
    if metric_ids != set(reference_metrics):
        raise InputError("reference_metrics and tolerance_plan.metrics must have identical metric IDs")

    observations = _mapping(root.get("observations"), "observations")
    if set(observations) != set(method_ids):
        raise InputError("observations must contain exactly the two method_ids")

    normalized = {}
    for metric_id in sorted(metric_ids):
        _nonempty_string(metric_id, "metric ID")
        tolerance = _mapping(tolerance_metrics[metric_id], f"tolerance for {metric_id}")
        abs_tolerance = _finite_number(
            tolerance.get("abs_tolerance"), f"{metric_id}.abs_tolerance", nonnegative=True
        )
        rel_tolerance = _finite_number(
            tolerance.get("rel_tolerance"), f"{metric_id}.rel_tolerance", nonnegative=True
        )

        reference = _mapping(reference_metrics[metric_id], f"reference for {metric_id}")
        reference_value = _finite_number(reference.get("value"), f"{metric_id}.reference.value")
        unit = _nonempty_string(reference.get("unit"), f"{metric_id}.reference.unit")
        anchor = _nonempty_string(
            reference.get("source_anchor"), f"{metric_id}.reference.source_anchor"
        )
        allowed_error = abs_tolerance + rel_tolerance * abs(reference_value)
        if not isinstance(allowed_error, int) and not math.isfinite(allowed_error):
            raise InputError(f"computed allowed error for {metric_id} is not finite")

        per_method = {}
        for method_id in method_ids:
            values = _mapping(observations[method_id], f"observations for {method_id}")
            if set(values) != metric_ids:
                raise InputError(f"{method_id} must provide exactly the declared metrics")
            observed = _finite_number(values[metric_id], f"{method_id}.{metric_id}")
            signed_difference = observed - reference_value
            absolute_difference = abs(signed_difference)
            if (
                (not isinstance(signed_difference, int) and not math.isfinite(signed_difference))
                or (not isinstance(absolute_difference, int) and not math.isfinite(absolute_difference))
            ):
                raise InputError(f"computed difference for {method_id}.{metric_id} is not finite")
            within = absolute_difference <= allowed_error
            per_method[method_id] = {
                "observation": observed,
                "signed_difference": signed_difference,
                "absolute_difference": absolute_difference,
                "allowed_error": allowed_error,
                "decision": (
                    "within_predeclared_tolerance"
                    if within
                    else "outside_predeclared_tolerance"
                ),
            }

        normalized[metric_id] = {
            "reference": reference_value,
            "unit": unit,
            "source_anchor": anchor,
            "abs_tolerance": abs_tolerance,
            "rel_tolerance": rel_tolerance,
            "methods": per_method,
        }

    all_within = all(
        entry["decision"] == "within_predeclared_tolerance"
        for metric in normalized.values()
        for entry in metric["methods"].values()
    )
    return {
        "case_id": case_id,
        "scope": "scalar_metric_arithmetic_only",
        "method_ids": method_ids,
        "tolerance_plan_claim": {
            "declared_before_run": True,
            "declared_at": declared_at,
            "evidence": evidence,
            "independently_verified": False,
        },
        "source_anchors_independently_verified": False,
        "metrics": normalized,
        "all_methods_within_tolerance": all_within,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("comparison_json", help="UTF-8 JSON comparison input")
    args = parser.parse_args(argv)
    try:
        text = Path(args.comparison_json).read_text(encoding="utf-8")
        report = compare_document(parse_json_text(text))
    except (OSError, UnicodeError, InputError) as exc:
        print(f"comparison input error: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
