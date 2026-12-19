#!/usr/bin/env python3
"""Validate bounded-plan ledger structure/arithmetic; not scientific or safety review."""
from __future__ import annotations

import argparse
import json
from decimal import Decimal, InvalidOperation
from pathlib import Path

VERSIONS = {"v1", "v2", "v3"}
CANDIDATE_STATUS = {"pending", "generated", "not_generated"}
EVIDENCE_CLASSES = {
    "SOURCE_FACT", "ORGANIZER_PLANNING_CONTRACT", "ASSUMPTION",
    "HUMAN_APPROVAL", "UNKNOWN_NOT_PROVIDED",
}


def _decimal(value, where, errors):
    if isinstance(value, bool) or value is None:
        errors.append(f"{where}: expected finite number")
        return None
    try:
        result = Decimal(str(value))
    except (InvalidOperation, ValueError):
        errors.append(f"{where}: expected finite number")
        return None
    if not result.is_finite():
        errors.append(f"{where}: expected finite number")
        return None
    return result


def _inside_domain(value, domain, where, errors):
    if not isinstance(domain, dict):
        errors.append(f"{where}: domain must be an object")
        return
    kind = domain.get("kind")
    if kind == "set":
        values = domain.get("values")
        if not isinstance(values, list) or not values:
            errors.append(f"{where}: set domain requires nonempty values")
        elif value not in values:
            errors.append(f"{where}: selected value is outside finite set domain")
        return
    if kind != "step_interval":
        errors.append(f"{where}: domain kind must be set or step_interval")
        return
    low = _decimal(domain.get("min"), where + ".domain.min", errors)
    high = _decimal(domain.get("max"), where + ".domain.max", errors)
    step = _decimal(domain.get("step"), where + ".domain.step", errors)
    chosen = _decimal(value, where + ".value", errors)
    if None in (low, high, step, chosen):
        return
    if low > high or step <= 0:
        errors.append(f"{where}: interval bounds/step are invalid")
        return
    span_steps = (high - low) / step
    if span_steps != span_steps.to_integral_value():
        errors.append(f"{where}: step does not divide interval span exactly")
        return
    endpoint = domain.get("endpoint")
    if endpoint != "inclusive":
        errors.append(f"{where}: only explicit inclusive endpoint is supported")
    if chosen < low or chosen > high or (chosen - low) % step != 0:
        errors.append(f"{where}: selected value is outside finite step interval")


def _check_evidence_refs(refs, known, where, errors):
    if not isinstance(refs, list):
        errors.append(f"{where}: evidence_refs must be an array")
        return
    for ref in refs:
        if not isinstance(ref, str) or ref not in known:
            errors.append(f"{where}: unknown evidence reference {ref!r}")


def _critical_path(tasks, where, errors):
    by_id = {}
    for i, task in enumerate(tasks):
        at = f"{where}[{i}]"
        if not isinstance(task, dict):
            errors.append(f"{at}: expected object")
            continue
        task_id = task.get("task_id")
        if not isinstance(task_id, str) or not task_id or task_id in by_id:
            errors.append(f"{at}.task_id: must be unique nonempty string")
            continue
        elapsed = _decimal(task.get("elapsed_minutes"), at + ".elapsed_minutes", errors)
        wait = _decimal(task.get("queue_wait_minutes", 0), at + ".queue_wait_minutes", errors)
        hands = _decimal(task.get("hands_on_minutes"), at + ".hands_on_minutes", errors)
        people = _decimal(task.get("people"), at + ".people", errors)
        if any(x is not None and x < 0 for x in (elapsed, wait, hands, people)):
            errors.append(f"{at}: time and people values must be nonnegative")
        by_id[task_id] = {
            "elapsed": elapsed if elapsed is not None else Decimal(0),
            "wait": wait if wait is not None else Decimal(0),
            "hands": hands if hands is not None else Decimal(0),
            "people": people if people is not None else Decimal(0),
            "preds": task.get("predecessor_ids", []),
        }
    for task_id, item in by_id.items():
        preds = item["preds"]
        if not isinstance(preds, list) or any(not isinstance(x, str) for x in preds):
            errors.append(f"{where}[{task_id}].predecessor_ids: expected string array")
            item["preds"] = []
        else:
            for pred in preds:
                if pred not in by_id:
                    errors.append(f"{where}[{task_id}]: unknown predecessor {pred}")
    visiting, memo = set(), {}

    def path_time(task_id):
        if task_id in visiting:
            errors.append(f"{where}: dependency cycle detected")
            return Decimal(0)
        if task_id in memo:
            return memo[task_id]
        visiting.add(task_id)
        item = by_id[task_id]
        parent = max((path_time(pred) for pred in item["preds"] if pred in by_id), default=Decimal(0))
        visiting.remove(task_id)
        memo[task_id] = parent + item["elapsed"] + item["wait"]
        return memo[task_id]

    for task_id in by_id:
        path_time(task_id)
    person_time = sum(x["hands"] * x["people"] for x in by_id.values())
    elapsed_time = max(memo.values(), default=Decimal(0))
    return person_time, elapsed_time, bool(by_id)


def validate(ledger):
    errors, warnings = [], []
    if not isinstance(ledger, dict):
        return ["root must be an object"], warnings
    case_id = ledger.get("case_id")
    if case_id in (None, ""):
        warnings.append("case_id is blank in this working ledger")
    elif isinstance(case_id, bool) or not isinstance(case_id, (str, int)):
        errors.append("case_id must preserve a nonempty string or integer")

    evidence = ledger.get("evidence_register", [])
    known_evidence = set()
    if not isinstance(evidence, list):
        errors.append("evidence_register must be an array")
        evidence = []
    for i, entry in enumerate(evidence):
        if not isinstance(entry, dict):
            errors.append(f"evidence_register[{i}]: expected object")
            continue
        eid = entry.get("evidence_id")
        if not isinstance(eid, str) or not eid or eid in known_evidence:
            errors.append(f"evidence_register[{i}].evidence_id: must be unique nonempty string")
        else:
            known_evidence.add(eid)
        if entry.get("class") not in EVIDENCE_CLASSES:
            errors.append(f"evidence_register[{i}].class: invalid evidence class")
        if entry.get("inspection_status") not in {"inspected", "partial", "unreadable", "not_provided"}:
            errors.append(f"evidence_register[{i}].inspection_status: invalid status")

    variables = ledger.get("variables", [])
    variable_by_id = {}
    if not isinstance(variables, list):
        errors.append("variables must be an array")
        variables = []
    for i, variable in enumerate(variables):
        if not isinstance(variable, dict):
            errors.append(f"variables[{i}]: expected object")
            continue
        vid = variable.get("variable_id")
        if not isinstance(vid, str) or not vid or vid in variable_by_id:
            errors.append(f"variables[{i}].variable_id: must be unique nonempty string")
            continue
        variable_by_id[vid] = variable
        selected = variable.get("selected_values", [])
        if not isinstance(selected, list):
            errors.append(f"variables[{i}].selected_values: expected array")
            continue
        for j, value in enumerate(selected):
            _inside_domain(value, variable.get("domain"), f"variables[{i}].selected_values[{j}]", errors)
        _check_evidence_refs(variable.get("evidence_refs", []), known_evidence,
                             f"variables[{i}].evidence_refs", errors)

    candidates = ledger.get("candidates")
    if not isinstance(candidates, list):
        return errors + ["candidates must be an array"], warnings
    by_version = {}
    for i, candidate in enumerate(candidates):
        at = f"candidates[{i}]"
        if not isinstance(candidate, dict):
            errors.append(f"{at}: expected object")
            continue
        version = candidate.get("version")
        if version not in VERSIONS or version in by_version:
            errors.append(f"{at}: version must be a unique v1/v2/v3")
            continue
        by_version[version] = candidate
        status = candidate.get("status")
        if status not in CANDIDATE_STATUS:
            errors.append(f"{at}: invalid status")
        if status == "generated":
            if not isinstance(candidate.get("plan_role"), str) or not candidate["plan_role"].strip():
                errors.append(f"{at}: generated candidate needs plan_role")
        elif status == "not_generated" and not isinstance(candidate.get("not_generated_reason"), str):
            errors.append(f"{at}: not_generated candidate needs a reason")
        for field in ("parameter_assignments", "steps", "cost_lines", "time_tasks", "change_record"):
            if not isinstance(candidate.get(field), list):
                errors.append(f"{at}.{field}: expected array")
        assignments = candidate.get("parameter_assignments", [])
        if isinstance(assignments, list):
            for j, assignment in enumerate(assignments):
                aa = f"{at}.parameter_assignments[{j}]"
                if not isinstance(assignment, dict):
                    errors.append(f"{aa}: expected object")
                    continue
                vid = assignment.get("variable_id")
                if vid not in variable_by_id:
                    errors.append(f"{aa}: unknown variable_id {vid!r}")
                else:
                    _inside_domain(assignment.get("value"), variable_by_id[vid].get("domain"), aa, errors)
                _check_evidence_refs(assignment.get("evidence_refs", []), known_evidence, aa, errors)

        cost_lines = candidate.get("cost_lines", [])
        currency_sums = {}
        for j, line in enumerate(cost_lines if isinstance(cost_lines, list) else []):
            lat = f"{at}.cost_lines[{j}]"
            if not isinstance(line, dict):
                errors.append(f"{lat}: expected object")
                continue
            quantity = _decimal(line.get("quantity"), lat + ".quantity", errors)
            unit_price = _decimal(line.get("unit_price"), lat + ".unit_price", errors)
            total = _decimal(line.get("line_total"), lat + ".line_total", errors)
            currency = line.get("currency")
            if not isinstance(currency, str) or not currency.strip():
                errors.append(f"{lat}.currency: required; do not aggregate across currencies")
            elif quantity is not None and unit_price is not None and total is not None:
                if quantity * unit_price != total:
                    errors.append(f"{lat}: quantity × unit_price does not equal line_total")
                currency_sums[currency] = currency_sums.get(currency, Decimal(0)) + total
            if line.get("evidence_ref") is not None and line["evidence_ref"] not in known_evidence:
                errors.append(f"{lat}: unknown evidence_ref")
        totals = candidate.get("cost_totals")
        if currency_sums and isinstance(totals, dict):
            declared = totals.get("by_currency")
            if not isinstance(declared, dict):
                errors.append(f"{at}.cost_totals.by_currency: expected object")
            else:
                for currency, amount in currency_sums.items():
                    parsed = _decimal(declared.get(currency), f"{at}.cost_totals[{currency}]", errors)
                    if parsed is not None and parsed != amount:
                        errors.append(f"{at}.cost_totals[{currency}]: does not match line sum")

        tasks = candidate.get("time_tasks", [])
        if isinstance(tasks, list):
            person_time, elapsed_time, has_tasks = _critical_path(tasks, at + ".time_tasks", errors)
            totals = candidate.get("time_totals")
            if has_tasks and isinstance(totals, dict) and totals.get("status") == "estimated":
                declared_person = _decimal(totals.get("person_minutes"), at + ".time_totals.person_minutes", errors)
                declared_elapsed = _decimal(totals.get("elapsed_minutes"), at + ".time_totals.elapsed_minutes", errors)
                if declared_person is not None and declared_person != person_time:
                    errors.append(f"{at}.time_totals.person_minutes: does not match hands-on sum")
                if declared_elapsed is not None and declared_elapsed != elapsed_time:
                    errors.append(f"{at}.time_totals.elapsed_minutes: does not match dependency critical path")
    missing_versions = set(VERSIONS) - set(by_version)
    if missing_versions:
        warnings.append("missing candidate slots: " + ", ".join(sorted(missing_versions)))
    if not errors and not any(c.get("status") == "generated" for c in by_version.values()):
        warnings.append("no candidate plan generated; template/blocked ledger is structurally valid only")
    return errors, warnings


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ledger", type=Path)
    args = parser.parse_args(argv)
    try:
        value = json.loads(args.ledger.read_text(encoding="utf-8"))
        errors, warnings = validate(value)
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError, RecursionError) as exc:
        print(json.dumps({"ok": False, "errors": [type(exc).__name__], "warnings": []}))
        return 2
    print(json.dumps({"ok": not errors, "errors": errors, "warnings": warnings}, ensure_ascii=False, indent=2))
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
