#!/usr/bin/env python3
"""Validate and render an authorized, source-specific search plan; never queries sources."""
import argparse
import json
import sys
from pathlib import Path


def validate(plan):
    errors = []
    if not isinstance(plan, dict):
        return ["plan must be a JSON object"]
    for key in ("research_question", "scope", "sources"):
        if key not in plan:
            errors.append(f"missing required key: {key}")
    if not isinstance(plan.get("research_question"), str) or not plan.get("research_question", "").strip():
        errors.append("research_question must be a non-empty string")
    if not isinstance(plan.get("scope"), dict):
        errors.append("scope must be an object that states the finite search scope")
    sources = plan.get("sources")
    if not isinstance(sources, list) or not sources:
        errors.append("sources must be a non-empty list")
        return errors
    names = set()
    for i, source in enumerate(sources):
        at = f"sources[{i}]"
        if not isinstance(source, dict):
            errors.append(f"{at} must be an object")
            continue
        name = source.get("name")
        if not isinstance(name, str) or not name.strip():
            errors.append(f"{at}.name must be a non-empty string")
        elif name in names:
            errors.append(f"duplicate source name: {name}")
        else:
            names.add(name)
        if source.get("authorized") is not True:
            errors.append(f"{at}.authorized must be true before planning a query")
        for key in ("query", "fields", "filters", "sort", "page_limit", "iterations"):
            if key not in source:
                errors.append(f"{at} missing {key}")
        if not isinstance(source.get("query"), str) or not source.get("query", "").strip():
            errors.append(f"{at}.query must be a non-empty source-specific query")
        if not isinstance(source.get("fields"), list) or not source.get("fields"):
            errors.append(f"{at}.fields must list source-specific search/return fields")
        limit = source.get("page_limit")
        if not isinstance(limit, int) or isinstance(limit, bool) or limit < 1:
            errors.append(f"{at}.page_limit must be a positive integer")
        iterations = source.get("iterations")
        if not isinstance(iterations, list) or not iterations:
            errors.append(f"{at}.iterations must be a non-empty list")
        else:
            for j, iteration in enumerate(iterations):
                ia = f"{at}.iterations[{j}]"
                if not isinstance(iteration, dict):
                    errors.append(f"{ia} must be an object")
                    continue
                for key in ("id", "query", "purpose"):
                    if not isinstance(iteration.get(key), str) or not iteration[key].strip():
                        errors.append(f"{ia}.{key} must be a non-empty string")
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
    print(json.dumps({"valid": True, "execution": "not_performed", "plan": plan}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
