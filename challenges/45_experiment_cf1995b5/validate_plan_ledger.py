#!/usr/bin/env python3
"""Deterministic checks for a case-specific experimental-plan ledger.

This tool validates structure and arithmetic only. It does not verify scientific
claims, source authenticity, safety, availability, booking, or approvals.
It deliberately accepts a blank ledger's three not_generated slots.

Usage:
  PYTHONDONTWRITEBYTECODE=1 python -u -B validate_plan_ledger.py ledger.json
"""
from __future__ import annotations

import json
import math
import sys
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

EPS = Decimal("0.000001")
ALLOWED_PLAN_STATUS = {"generated", "not_generated", "blocked", "partial"}
ALLOWED_PARSE_STATUS = {"ok", "partial", "failed", "unknown", None}
ALLOWED_CASE_STATUS = {"completed", "partial", "blocked", "failed", "unknown", None}


def dec(value: Any, label: str, errors: list[str]) -> Decimal | None:
    if isinstance(value, bool) or value is None:
        errors.append(f"{label}: expected a finite number")
        return None
    try:
        result = Decimal(str(value))
    except (InvalidOperation, ValueError):
        errors.append(f"{label}: expected a finite number")
        return None
    if not result.is_finite():
        errors.append(f"{label}: expected a finite number")
        return None
    return result


def equal(a: Decimal, b: Decimal) -> bool:
    return abs(a - b) <= EPS


def finite_number(value: Any) -> bool:
    try:
        d = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return False
    return not isinstance(value, bool) and d.is_finite()


def validate_domain_membership(value: Any, domain: dict[str, Any], label: str,
                               errors: list[str]) -> None:
    if "values" in domain:
        values = domain["values"]
        if not isinstance(values, list) or not values:
            errors.append(f"{label}: domain.values must be a non-empty list")
            return
        if value not in values:
            errors.append(f"{label}: value {value!r} is outside finite values domain")
        return

    required = {"min", "max", "step"}
    if not required.issubset(domain):
        errors.append(f"{label}: domain needs values or min/max/step")
        return
    if not all(finite_number(domain[k]) for k in required) or not finite_number(value):
        errors.append(f"{label}: interval values and selected value must be finite numbers")
        return
    lo = Decimal(str(domain["min"]))
    hi = Decimal(str(domain["max"]))
    step = Decimal(str(domain["step"]))
    selected = Decimal(str(value))
    if step <= 0 or lo > hi:
        errors.append(f"{label}: invalid closed interval or positive step")
        return
    if selected < lo - EPS or selected > hi + EPS:
        errors.append(f"{label}: value {value!r} is outside [{lo}, {hi}]")
        return
    offset = (selected - lo) / step
    nearest = offset.to_integral_value()
    if abs(offset - nearest) > EPS:
        errors.append(f"{label}: value {value!r} is not on the declared step grid")


def ids_in(section: Any, key: str = "id") -> set[str]:
    if not isinstance(section, list):
        return set()
    return {item[key] for item in section
            if isinstance(item, dict) and isinstance(item.get(key), str)}


def check_references(obj: Any, refs: dict[str, set[str]], path: str,
                     errors: list[str]) -> None:
    if isinstance(obj, dict):
        for key, value in obj.items():
            if key.endswith("_ref") and value is not None:
                if not isinstance(value, str):
                    errors.append(f"{path}.{key}: reference must be a string")
                else:
                    kind = key[:-4]
                    if kind in refs and value not in refs[kind]:
                        errors.append(f"{path}.{key}: unknown {kind} id {value!r}")
            check_references(value, refs, f"{path}.{key}", errors)
    elif isinstance(obj, list):
        for i, value in enumerate(obj):
            check_references(value, refs, f"{path}[{i}]", errors)


def validate_cost(candidate: dict[str, Any], errors: list[str]) -> None:
    cost = candidate.get("cost")
    if not isinstance(cost, dict):
        errors.append(f"{candidate.get('version')}.cost: expected object")
        return
    lines = cost.get("lines", [])
    fees = cost.get("stated_fees", [])
    if not isinstance(lines, list) or not isinstance(fees, list):
        errors.append(f"{candidate.get('version')}.cost: lines and stated_fees must be lists")
        return
    currency = cost.get("currency")
    total = Decimal(0)
    for i, line in enumerate(lines):
        if not isinstance(line, dict):
            errors.append(f"{candidate.get('version')}.cost.lines[{i}]: expected object")
            continue
        q = dec(line.get("quantity"), f"{candidate.get('version')}.cost.lines[{i}].quantity", errors)
        p = dec(line.get("unit_price"), f"{candidate.get('version')}.cost.lines[{i}].unit_price", errors)
        if q is None or p is None:
            continue
        if q < 0 or p < 0:
            errors.append(f"{candidate.get('version')}.cost.lines[{i}]: quantity and price cannot be negative")
        extended = q * p
        if "extended_cost" in line:
            given = dec(line["extended_cost"], f"{candidate.get('version')}.cost.lines[{i}].extended_cost", errors)
            if given is not None and not equal(given, extended):
                errors.append(f"{candidate.get('version')}.cost.lines[{i}]: extended_cost does not equal quantity*unit_price")
        if line.get("currency", currency) != currency:
            errors.append(f"{candidate.get('version')}.cost.lines[{i}]: currency differs from candidate currency")
        total += extended
    for i, fee in enumerate(fees):
        if not isinstance(fee, dict):
            errors.append(f"{candidate.get('version')}.cost.stated_fees[{i}]: expected object")
            continue
        amount = dec(fee.get("amount"), f"{candidate.get('version')}.cost.stated_fees[{i}].amount", errors)
        if amount is None:
            continue
        if amount < 0:
            errors.append(f"{candidate.get('version')}.cost.stated_fees[{i}]: amount cannot be negative")
        if fee.get("currency", currency) != currency:
            errors.append(f"{candidate.get('version')}.cost.stated_fees[{i}]: currency differs from candidate currency")
        total += amount
    if cost.get("total") is not None:
        given_total = dec(cost["total"], f"{candidate.get('version')}.cost.total", errors)
        if given_total is not None and not equal(given_total, total):
            errors.append(f"{candidate.get('version')}.cost.total: expected {total} from line costs and stated fees")
    elif lines or fees:
        errors.append(f"{candidate.get('version')}.cost.total: required when cost lines or fees are present")


def validate_time(candidate: dict[str, Any], errors: list[str]) -> None:
    time = candidate.get("time")
    if not isinstance(time, dict):
        errors.append(f"{candidate.get('version')}.time: expected object")
        return
    tasks = time.get("tasks", [])
    if not isinstance(tasks, list):
        errors.append(f"{candidate.get('version')}.time.tasks: expected list")
        return
    by_id: dict[str, dict[str, Any]] = {}
    for i, task in enumerate(tasks):
        label = f"{candidate.get('version')}.time.tasks[{i}]"
        if not isinstance(task, dict) or not isinstance(task.get("id"), str):
            errors.append(f"{label}: task needs a string id")
            continue
        if task["id"] in by_id:
            errors.append(f"{label}: duplicate task id {task['id']!r}")
            continue
        by_id[task["id"]] = task
        duration = dec(task.get("duration"), f"{label}.duration", errors)
        people = dec(task.get("people", 1), f"{label}.people", errors)
        queue = dec(task.get("queue_duration", 0), f"{label}.queue_duration", errors)
        if duration is not None and duration < 0:
            errors.append(f"{label}.duration: cannot be negative")
        if people is not None and people < 0:
            errors.append(f"{label}.people: cannot be negative")
        if queue is not None and queue < 0:
            errors.append(f"{label}.queue_duration: cannot be negative")
        predecessors = task.get("predecessors", [])
        if not isinstance(predecessors, list) or any(not isinstance(x, str) for x in predecessors):
            errors.append(f"{label}.predecessors: expected list of task ids")
    for task_id, task in by_id.items():
        for pred in task.get("predecessors", []):
            if pred not in by_id:
                errors.append(f"{candidate.get('version')}.time: unknown predecessor {pred!r} for {task_id!r}")

    # Kahn-style evaluation also gives a cycle check and the elapsed critical path.
    finish: dict[str, Decimal] = {}
    remaining = set(by_id)
    while remaining:
        progressed = False
        for task_id in list(remaining):
            task = by_id[task_id]
            preds = task.get("predecessors", [])
            if any(pred not in finish for pred in preds):
                continue
            duration = Decimal(str(task.get("duration", 0)))
            queue = Decimal(str(task.get("queue_duration", 0)))
            start = max((finish[p] for p in preds), default=Decimal(0))
            finish[task_id] = start + queue + duration
            remaining.remove(task_id)
            progressed = True
        if not progressed:
            errors.append(f"{candidate.get('version')}.time: dependency cycle or missing predecessor prevents critical path")
            break

    expected_person = Decimal(0)
    for task in by_id.values():
        if finite_number(task.get("duration")) and finite_number(task.get("people", 1)):
            expected_person += Decimal(str(task["duration"])) * Decimal(str(task.get("people", 1)))
    expected_elapsed = max(finish.values(), default=Decimal(0))
    if time.get("person_time") is not None:
        given = dec(time["person_time"], f"{candidate.get('version')}.time.person_time", errors)
        if given is not None and not equal(given, expected_person):
            errors.append(f"{candidate.get('version')}.time.person_time: expected {expected_person}")
    elif tasks:
        errors.append(f"{candidate.get('version')}.time.person_time: required when tasks are present")
    if time.get("elapsed_time") is not None:
        given = dec(time["elapsed_time"], f"{candidate.get('version')}.time.elapsed_time", errors)
        if given is not None and not equal(given, expected_elapsed):
            errors.append(f"{candidate.get('version')}.time.elapsed_time: expected {expected_elapsed} critical-path time")
    elif tasks:
        errors.append(f"{candidate.get('version')}.time.elapsed_time: required when tasks are present")


def validate_ledger(data: Any) -> tuple[bool, list[str], list[str]]:
    errors: list[str] = []
    warnings: list[str] = []
    if not isinstance(data, dict):
        return False, ["top level must be a JSON object"], []
    required = {"ledger_version", "case_id", "status", "evidence", "parameter_domains", "candidates"}
    missing = sorted(required - set(data))
    if missing:
        errors.append(f"missing top-level keys: {', '.join(missing)}")
    status = data.get("status")
    if isinstance(status, dict):
        if status.get("parse_status") not in ALLOWED_PARSE_STATUS:
            errors.append("status.parse_status has an unsupported value")
        if status.get("case_status") not in ALLOWED_CASE_STATUS:
            errors.append("status.case_status has an unsupported value")
    else:
        errors.append("status must be an object")
    evidence = data.get("evidence")
    if not isinstance(evidence, dict):
        errors.append("evidence must be an object")
        evidence = {}
    for key in ("scientific_sources", "organizer_contracts", "assumptions", "approvals"):
        if not isinstance(evidence.get(key, []), list):
            errors.append(f"evidence.{key} must be a list")
    refs = {
        "source": ids_in(evidence.get("scientific_sources", [])),
        "contract": ids_in(evidence.get("organizer_contracts", [])),
        "assumption": ids_in(evidence.get("assumptions", [])),
        "approval": ids_in(evidence.get("approvals", [])),
    }
    domains = data.get("parameter_domains", [])
    domain_by_name: dict[str, dict[str, Any]] = {}
    if not isinstance(domains, list):
        errors.append("parameter_domains must be a list")
        domains = []
    for i, domain in enumerate(domains):
        if not isinstance(domain, dict) or not isinstance(domain.get("name"), str):
            errors.append(f"parameter_domains[{i}] needs a string name")
            continue
        name = domain["name"]
        if name in domain_by_name:
            errors.append(f"duplicate parameter domain {name!r}")
        domain_by_name[name] = domain
        if "values" not in domain and not {"min", "max", "step"}.issubset(domain):
            errors.append(f"parameter_domains[{i}] needs finite values or min/max/step")
    candidates = data.get("candidates")
    if not isinstance(candidates, list):
        errors.append("candidates must be a list")
        candidates = []
    versions = [c.get("version") for c in candidates if isinstance(c, dict)]
    if set(versions) != {"v1", "v2", "v3"} or len(versions) != 3:
        errors.append("candidates must contain exactly one each of v1, v2, and v3")
    for i, candidate in enumerate(candidates):
        label = f"candidates[{i}]"
        if not isinstance(candidate, dict):
            errors.append(f"{label}: expected object")
            continue
        version = candidate.get("version", label)
        if candidate.get("status") not in ALLOWED_PLAN_STATUS:
            errors.append(f"{label}.status: unsupported value")
        if candidate.get("status") == "not_generated" and not candidate.get("not_generated_reason"):
            errors.append(f"{label}: not_generated requires not_generated_reason")
        parameters = candidate.get("parameters", {})
        if not isinstance(parameters, dict):
            errors.append(f"{label}.parameters: expected object")
        else:
            for name, value in parameters.items():
                if name not in domain_by_name:
                    errors.append(f"{label}.parameters: no declared domain for {name!r}")
                else:
                    validate_domain_membership(value, domain_by_name[name], f"{label}.parameters.{name}", errors)
        validate_cost(candidate, errors)
        validate_time(candidate, errors)
        check_references(candidate, refs, label, errors)
    check_references(data, refs, "ledger", errors)
    if not data.get("case_id"):
        warnings.append("case_id is empty in this blank/template ledger; runtime output must preserve the live case_id")
    if not evidence.get("scientific_sources"):
        warnings.append("no scientific sources are recorded; no scientific claim can be validated")
    if not evidence.get("organizer_contracts"):
        warnings.append("no organizer planning contracts are recorded; prospective costs/booking cannot be validated")
    return not errors, errors, warnings


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: validate_plan_ledger.py LEDGER.json", file=sys.stderr)
        return 2
    path = Path(argv[1])
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        print(json.dumps({"valid": False, "errors": [str(exc)], "warnings": []}, ensure_ascii=False))
        return 1
    valid, errors, warnings = validate_ledger(data)
    print(json.dumps({"valid": valid, "errors": errors, "warnings": warnings}, ensure_ascii=False, indent=2))
    return 0 if valid else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
