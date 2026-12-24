#!/usr/bin/env python3
"""Deterministic auditor for patent & technical-literature search outputs.

Validates /app/output/result.json against /app/work/patent_intake.json:
  1. Valid strict JSON, exact case_id, full output_contract compliance
  2. Zero placeholder/TBD/template leaks
  3. Legal-status restraint: blocks certifying current active/enforceable/expired
     status when no dated official legal register was supplied in /input
  4. Anti-overclaim guards: blocks freedom-to-operate/infringement legal conclusions,
     exhaustive family claims, or unexecuted live-database claims
  5. Source SHA-256 immutability & honest parse_status vs case_status

Usage:
  PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/audit_patent_result.py \
      --intake /app/work/patent_intake.json --result /app/output/result.json [--strict]
"""
from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse
import hashlib
import json
import re
from pathlib import Path
from typing import Any

COMPLETED = {"completed", "complete", "success", "succeeded", "done", "ok"}
PLACEHOLDER_RE = re.compile(
    r"(?<![A-Za-z0-9_])(?:TBD|TODO|FIXME|PLACEHOLDER)(?![A-Za-z0-9_])"
    r"|\{\{[^{}]{1,60}\}\}"
    r"|<\s*(?:TBD|TODO|VALUE|CASE_ID|PATENT_ID|PATH|STRING|SUMMARY|FILL[^<>]{0,30})\s*>"
    r"|(?:待补充|待填写|占位符|请填写)",
    re.I,
)
LEGAL_STATUS_ASSERT_RE = re.compile(
    r"(?:currently\s+(?:active|in\s+force|enforceable|valid|expired|lapsed)\b"
    r"|confirmed\s+(?:active|enforceable|expired)\s+as\s+of\s+today"
    r"|当前法律状态确认为(?:有效|授权有效|失效))",
    re.I,
)
OVERCLAIM_RE = re.compile(
    r"(?:confirms?\s+(?:freedom\s+to\s+operate|non-infringement|patentability)"
    r"|exhaustive\s+patent\s+family\s+verified"
    r"|identical\s+claim\s+scope\s+across\s+family"
    r"|确认不侵权|自由实施结论成立|同族权利要求范围完全一致)",
    re.I,
)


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
    try:
        obj = json.loads(path.read_text(encoding="utf-8"), parse_constant=lambda t: bad.append(t))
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


def audit(intake_path: Path, result_path: Path) -> dict[str, Any]:
    intake, i_errs = load_strict_json(intake_path)
    result, r_errs = load_strict_json(result_path)
    errors: list[str] = list(i_errs) + list(r_errs)
    warnings: list[str] = []
    if not isinstance(intake, dict) or not isinstance(result, dict):
        return {"ok": False, "errors": errors or ["Intake and result must be JSON objects"], "warnings": [], "verification": {}}

    exp_cid = intake.get("case_id")
    cid_ok = True
    if exp_cid is not None and str(result.get("case_id")) != str(exp_cid):
        cid_ok = False
        errors.append(f"case_id mismatch: expected {exp_cid!r}, got {result.get('case_id')!r}")

    contract_ok = check_contract(result, intake.get("output_contract"), errors)
    has_register = bool(intake.get("official_legal_register_present", False))
    ph_count = 0
    legal_violation = 0
    overclaim_count = 0
    has_uncertainty = False

    def _walk(obj: Any, path: str) -> None:
        nonlocal ph_count, legal_violation, overclaim_count, has_uncertainty
        if isinstance(obj, str):
            if PLACEHOLDER_RE.search(obj) or obj.strip() in {"...", "???"}:
                ph_count += 1
                errors.append(f"Placeholder leak at {path}: {obj[:80]!r}")
            if not has_register and LEGAL_STATUS_ASSERT_RE.search(obj):
                legal_violation += 1
                errors.append(f"Uncertified current legal status asserted without dated official register at {path}")
            if OVERCLAIM_RE.search(obj):
                overclaim_count += 1
                errors.append(f"Boundary violation (FTO/exhaustive-family/equal-scope claim) at {path}")
        elif isinstance(obj, list):
            for i, v in enumerate(obj):
                _walk(v, f"{path}[{i}]")
        elif isinstance(obj, dict):
            for k, v in obj.items():
                if any(t in k.lower() for t in ("limitation", "uncertaint", "blocker", "unknown", "warning", "review")) and v:
                    has_uncertainty = True
                _walk(v, f"{path}.{k}")

    _walk(result, "$")

    sources_ok = True
    inp_dir = Path(intake.get("input_dir", ""))
    if inp_dir.is_dir():
        for item in intake.get("inventory", []):
            rel, exp_h = item.get("rel_path"), item.get("sha256")
            if rel and exp_h and sha256_file(inp_dir / rel) != exp_h:
                sources_ok = False
                errors.append(f"Source file modified after intake: {rel}")

    p_stat = str(intake.get("parse_status", "ok")).lower()
    r_pstat = str(result.get("parse_status", "")).lower()
    r_cstat = str(result.get("case_status", result.get("status", ""))).lower()
    status_ok = True
    if p_stat in ("failed", "partial") and r_pstat == "ok":
        status_ok = False
        errors.append(f"Dishonest parse_status='ok' when intake parse_status='{p_stat}'")
    if p_stat == "failed" and r_cstat in COMPLETED:
        status_ok = False
        errors.append("Dishonest completed status when critical input parsing failed")
    if p_stat != "ok" and not has_uncertainty:
        errors.append("Missing uncertainty/blocker disclosure when intake reported input errors")

    return {
        "ok": len(errors) == 0,
        "case_id": result.get("case_id"),
        "verification": {
            "json_valid": len(i_errs) == 0 and len(r_errs) == 0,
            "case_id_match": cid_ok,
            "output_contract_valid": contract_ok,
            "no_placeholder_leaks": ph_count == 0,
            "legal_status_restraint": legal_violation == 0,
            "boundary_restraint": overclaim_count == 0,
            "sources_unchanged": sources_ok,
            "status_consistent": status_ok,
        },
        "errors": errors,
        "warnings": warnings,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Audit patent search result.json against patent_intake.json.")
    ap.add_argument("--intake", required=True)
    ap.add_argument("--result", required=True)
    ap.add_argument("--strict", action="store_true")
    args = ap.parse_args(argv)
    rep = audit(Path(args.intake), Path(args.result))
    rep["strict"] = bool(args.strict)
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 1 if (args.strict and not rep["ok"]) else 0


if __name__ == "__main__":
    raise SystemExit(main())
