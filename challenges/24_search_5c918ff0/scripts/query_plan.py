#!/usr/bin/env python3
"""Validate and render an authorized, source-specific search plan; never queries sources."""
import argparse
import json
import sys
from pathlib import Path

sys.dont_write_bytecode = True

SENSITIVE_KEYS = {"api_key", "apikey", "token", "access_token", "bearer", "password", "secret", "authorization"}


def _has_non_empty_str(value) -> bool:
    return isinstance(value, str) and bool(value.strip())


def validate(plan):
    errors = []
    if not isinstance(plan, dict):
        return ["plan must be a JSON object"]
    for key in ("research_question", "scope", "sources"):
        if key not in plan:
            errors.append(f"missing required key: {key}")
    if not _has_non_empty_str(plan.get("research_question")):
        errors.append("research_question must be a non-empty string")
    scope = plan.get("scope")
    if not isinstance(scope, dict) or not scope:
        errors.append("scope must be a non-empty object that states the finite search scope")
    else:
        for k in scope:
            if str(k).lower() in SENSITIVE_KEYS and scope[k]:
                errors.append(f"scope.{k} must not embed credentials or tokens")

    sources = plan.get("sources")
    if not isinstance(sources, list) or not sources:
        errors.append("sources must be a non-empty list")
        return errors

    seen_names = set()
    for i, source in enumerate(sources):
        at = f"sources[{i}]"
        if not isinstance(source, dict):
            errors.append(f"{at} must be an object")
            continue
        for k in source:
            if str(k).lower() in SENSITIVE_KEYS and source[k]:
                errors.append(f"{at}.{k} must not embed credentials or tokens")

        name = source.get("name")
        if not _has_non_empty_str(name):
            errors.append(f"{at}.name must be a non-empty string")
        else:
            norm_name = name.strip().lower()
            if norm_name in seen_names:
                errors.append(f"duplicate source name: {name}")
            else:
                seen_names.add(norm_name)

        if source.get("authorized") is not True:
            errors.append(f"{at}.authorized must be true before planning a query")

        if "authorization_basis" in source and not _has_non_empty_str(source.get("authorization_basis")):
            errors.append(f"{at}.authorization_basis, when provided, must be a non-empty string")

        for key in ("query", "fields", "filters", "sort", "page_limit", "iterations"):
            if key not in source:
                errors.append(f"{at} missing {key}")

        if not _has_non_empty_str(source.get("query")):
            errors.append(f"{at}.query must be a non-empty source-specific query")

        fields = source.get("fields")
        if not isinstance(fields, list) or not fields or not all(_has_non_empty_str(f) for f in fields):
            errors.append(f"{at}.fields must be a non-empty list of source-specific field names")

        filters = source.get("filters")
        if "filters" in source and not isinstance(filters, (dict, list)):
            errors.append(f"{at}.filters must be an object or list")

        sort_val = source.get("sort")
        if "sort" in source and sort_val is not None and not isinstance(sort_val, (str, dict)):
            errors.append(f"{at}.sort must be a string, object, or null")

        limit = source.get("page_limit")
        if not isinstance(limit, int) or isinstance(limit, bool) or limit < 1:
            errors.append(f"{at}.page_limit must be a positive integer")

        iterations = source.get("iterations")
        if not isinstance(iterations, list) or not iterations:
            errors.append(f"{at}.iterations must be a non-empty list")
        else:
            seen_iter_ids = set()
            for j, iteration in enumerate(iterations):
                ia = f"{at}.iterations[{j}]"
                if not isinstance(iteration, dict):
                    errors.append(f"{ia} must be an object")
                    continue
                for key in ("id", "query", "purpose"):
                    if not _has_non_empty_str(iteration.get(key)):
                        errors.append(f"{ia}.{key} must be a non-empty string")
                iter_id = iteration.get("id")
                if _has_non_empty_str(iter_id):
                    norm_iter = iter_id.strip()
                    if norm_iter in seen_iter_ids:
                        errors.append(f"{at} duplicate iteration id: {iter_id}")
                    else:
                        seen_iter_ids.add(norm_iter)
    return errors


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan", help="UTF-8 JSON search plan")
    args = parser.parse_args(argv)
    try:
        plan = json.loads(Path(args.plan).read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        print(f"cannot read plan: {exc}", file=sys.stderr)
        return 2
    errors = validate(plan)
    if errors:
        print(json.dumps({"valid": False, "errors": errors}, ensure_ascii=False, indent=2))
        return 1
    total_iterations = sum(len(s.get("iterations", [])) for s in plan.get("sources", []) if isinstance(s, dict))
    print(
        json.dumps(
            {
                "valid": True,
                "execution": "not_performed",
                "source_count": len(plan["sources"]),
                "iteration_count": total_iterations,
                "plan": plan,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
