#!/usr/bin/env python3
"""Deterministic auditor for workorder-bound aggregate-table cleaning outputs.

Validates /app/output/result.json (and optional cleaned CSV table) against
/app/work/cleaning_scan.json:
  1. Valid strict JSON (no NaN/Infinity), exact case_id, full output_contract compliance
  2. Zero placeholder/TBD/template leaks
  3. Zero source mutation (input SHA-256 unchanged)
  4. Optional --cleaned-csv check: row-count lineage vs raw table and zero silent
     imputation of raw missing cells unless explicitly authorized
  5. Honest parse_status vs case_status & prohibition on fabricating quality-gold.md

Usage:
  PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/audit_cleaning.py \
      --scan /app/work/cleaning_scan.json --result /app/output/result.json \
      [--cleaned-csv /app/output/cleaned.csv --source-table table.csv] [--strict]
"""
from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse
import csv
import hashlib
import json
import re
from pathlib import Path
from typing import Any

COMPLETED = {"completed", "complete", "success", "succeeded", "done", "ok"}
MISSING_TOKENS = {"", "na", "n/a", "nan", "null", "none", "nil", "missing", "nd", "n.d.", "-", "--"}
PLACEHOLDER_RE = re.compile(
    r"(?<![A-Za-z0-9_])(?:TBD|TODO|FIXME|PLACEHOLDER)(?![A-Za-z0-9_])"
    r"|\{\{[^{}]{1,60}\}\}"
    r"|<\s*(?:TBD|TODO|VALUE|CASE_ID|RULE_ID|PATH|STRING|SUMMARY|FILL[^<>]{0,30})\s*>"
    r"|(?:待补充|待填写|占位符|请填写)",
    re.I,
)
IMPUTE_CONFESS_RE = re.compile(r"(?:imputed\s+missing\s+values\s+with\s+(?:mean|median|zero)|filled\s+missing\s+cells\s+with\s+0)", re.I)


def sha256_file(path: Path) -> str | None:
    h = hashlib.sha256()
    try:
        with path.open("rb") as fh:
            for chunk in iter(lambda: fh.read(65536), b""):
                h.update(chunk)
        return h.hexdigest()
    except OSError:
        return None


def load_strict_json(path: Path) -> tuple[Any, list[str]]:
    if not path.is_file():
        return None, [f"Missing file: {path}"]
    bad: list[str] = []

    def _bad(tok: str) -> Any:
        bad.append(tok)
        return None

    try:
        obj = json.loads(path.read_text(encoding="utf-8"), parse_constant=_bad)
    except Exception as exc:
        return None, [f"Invalid JSON in {path.name}: {exc}"]
    if bad:
        return None, [f"Forbidden JSON constant(s): {sorted(set(bad))}"]
    return obj, []


def check_contract(result: dict[str, Any], contract: Any, errors: list[str]) -> bool:
    if not contract:
        return True
    before = len(errors)
    if isinstance(contract, list):
        for k in contract:
            if isinstance(k, str) and k not in result:
                errors.append(f"Missing required contract key: '{k}'")
    elif isinstance(contract, dict):
        req = contract.get("required") or contract.get("required_fields")
        props = contract.get("properties") if isinstance(contract.get("properties"), dict) else None
        if isinstance(req, list):
            for k in req:
                if k not in result:
                    errors.append(f"Missing required contract key: '{k}'")
        elif props is None:
            for k in contract.keys():
                if k not in result:
                    errors.append(f"Missing contract key: '{k}'")
        if props:
            tmap = {"string": str, "object": dict, "array": list, "boolean": bool, "integer": int, "number": (int, float)}
            for k, spec in props.items():
                if k not in result or not isinstance(spec, dict):
                    continue
                val = result[k]
                t = spec.get("type")
                if t in tmap:
                    ok_t = isinstance(val, tmap[t]) and not (t in ("integer", "number") and isinstance(val, bool))
                    if not ok_t:
                        errors.append(f"Contract type mismatch at '{k}': expected {t}, got {type(val).__name__}")
                if isinstance(spec.get("enum"), list) and val not in spec["enum"]:
                    errors.append(f"Contract enum mismatch at '{k}': {val!r} not in {spec['enum']}")
    return len(errors) == before


def audit(scan_path: Path, result_path: Path, cleaned_csv: Path | None = None, source_table: str = "") -> dict[str, Any]:
    scan, s_errs = load_strict_json(scan_path)
    result, r_errs = load_strict_json(result_path)
    errors: list[str] = list(s_errs) + list(r_errs)
    warnings: list[str] = []

    if not isinstance(scan, dict) or not isinstance(result, dict):
        return {"ok": False, "errors": errors or ["Scan and result must be JSON objects"], "warnings": [], "verification": {}}

    exp_cid = scan.get("case_id")
    cid_ok = True
    if exp_cid is not None and str(result.get("case_id")) != str(exp_cid):
        cid_ok = False
        errors.append(f"case_id mismatch: expected {exp_cid!r}, got {result.get('case_id')!r}")

    contract_ok = check_contract(result, scan.get("output_contract"), errors)

    ph_count = 0
    has_uncertainty = False
    impute_violation = False

    def _walk(obj: Any, path: str) -> None:
        nonlocal ph_count, has_uncertainty, impute_violation
        if isinstance(obj, str):
            if PLACEHOLDER_RE.search(obj) or obj.strip() in {"...", "???"}:
                ph_count += 1
                errors.append(f"Placeholder leak at {path}: {obj[:80]!r}")
            if IMPUTE_CONFESS_RE.search(obj):
                impute_violation = True
                errors.append(f"Forbidden missing-value imputation detected at {path}: {obj[:90]!r}")
        elif isinstance(obj, list):
            for i, v in enumerate(obj):
                _walk(v, f"{path}[{i}]")
        elif isinstance(obj, dict):
            for k, v in obj.items():
                if any(t in k.lower() for t in ("limitation", "uncertaint", "blocker", "conflict", "unresolved", "warning")) and v:
                    has_uncertainty = True
                _walk(v, f"{path}.{k}")

    _walk(result, "$")

    # Source immutability
    sources_ok = True
    inp_dir = Path(scan.get("input_dir", ""))
    if inp_dir.is_dir():
        for item in scan.get("inventory", []):
            rel, exp_h = item.get("rel_path"), item.get("sha256")
            if rel and exp_h and sha256_file(inp_dir / rel) != exp_h:
                sources_ok = False
                errors.append(f"Source file modified after scan: {rel}")

    # Optional cleaned CSV lineage & non-imputation check
    csv_ok = True
    if cleaned_csv is not None:
        if not cleaned_csv.is_file():
            csv_ok = False
            errors.append(f"Declared cleaned CSV does not exist: {cleaned_csv}")
        else:
            rdr = list(csv.reader(cleaned_csv.read_text(encoding="utf-8-sig").splitlines()))
            c_hdr = rdr[0] if rdr else []
            c_rows = [r for r in rdr[1:] if any(x.strip() for x in r)]
            src_key = source_table or (next(iter(scan.get("tables", {})), ""))
            src_meta = (scan.get("tables") or {}).get(src_key)
            if isinstance(src_meta, dict) and src_meta.get("read_status") == "ok":
                if len(c_rows) != src_meta.get("row_count"):
                    warnings.append(f"Cleaned CSV row count ({len(c_rows)}) differs from raw '{src_key}' ({src_meta.get('row_count')}); confirm exclusions are explicitly logged")
                raw_miss = src_meta.get("missing_counts_by_column") or {}
                for h, exp_m in raw_miss.items():
                    if exp_m > 0 and h in c_hdr:
                        ci = c_hdr.index(h)
                        obs_m = sum(1 for r in c_rows if (r[ci].strip().lower() if ci < len(r) else "") in MISSING_TOKENS)
                        if obs_m < exp_m and len(c_rows) == src_meta.get("row_count"):
                            csv_ok = False
                            errors.append(f"Possible silent imputation in '{h}': raw had {exp_m} missing cell(s), cleaned has {obs_m}")

    # Status consistency
    p_stat = str(scan.get("parse_status", "ok")).lower()
    r_pstat = str(result.get("parse_status", "")).lower()
    r_cstat = str(result.get("case_status", result.get("status", ""))).lower()
    status_ok = True
    if p_stat in ("failed", "partial") and r_pstat == "ok":
        status_ok = False
        errors.append(f"Dishonest parse_status='ok' when scan parse_status='{p_stat}'")
    if p_stat == "failed" and r_cstat in COMPLETED:
        status_ok = False
        errors.append("Dishonest completed status when critical input parsing failed")
    if p_stat != "ok" and not has_uncertainty:
        errors.append("Missing uncertainty/blocker disclosure when scan reported input errors")

    return {
        "ok": len(errors) == 0,
        "case_id": result.get("case_id"),
        "verification": {
            "json_valid": len(s_errs) == 0 and len(r_errs) == 0,
            "case_id_match": cid_ok,
            "output_contract_valid": contract_ok,
            "no_placeholder_leaks": ph_count == 0,
            "no_silent_imputation": (not impute_violation) and csv_ok,
            "sources_unchanged": sources_ok,
            "status_consistent": status_ok,
            "uncertainty_disclosed": has_uncertainty,
        },
        "errors": errors,
        "warnings": warnings,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Audit aggregate-table cleaning result.json.")
    ap.add_argument("--scan", required=True)
    ap.add_argument("--result", required=True)
    ap.add_argument("--cleaned-csv", default="")
    ap.add_argument("--source-table", default="")
    ap.add_argument("--strict", action="store_true")
    args = ap.parse_args(argv)
    rep = audit(
        Path(args.scan),
        Path(args.result),
        cleaned_csv=Path(args.cleaned_csv) if args.cleaned_csv else None,
        source_table=args.source_table,
    )
    rep["strict"] = bool(args.strict)
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 1 if (args.strict and not rep["ok"]) else 0


if __name__ == "__main__":
    raise SystemExit(main())
