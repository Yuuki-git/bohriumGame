#!/usr/bin/env python3
"""Deterministic auditor for experimental result interpretation & anomaly investigation.

Validates /app/output/result.json against /app/work/experiment_screen.json:
  1. Valid strict JSON (no NaN/Infinity), exact case_id, full output_contract compliance
  2. Zero placeholder/TBD/template leaks (safe on p < 0.05 & <LOD tokens)
  3. High-severity anomaly accounting (every high-severity screened anomaly column/source
     addressed or explicitly disclosed)
  4. Causal-overclaiming & silent-deletion guards (warns/blocks single-cause certainty
     without confirmatory evidence or silent outlier removal)
  5. Source immutability (SHA-256 unchanged) & honest parse_status vs case_status

Usage:
  PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/audit_interpretation.py \
      --screen /app/work/experiment_screen.json --result /app/output/result.json [--strict]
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
    r"(?<![A-Za-z0-9_])(?:TBD|TODO|FIXME|PLACEHOLDER|UNFILLED)(?![A-Za-z0-9_])"
    r"|\{\{[^{}]{1,60}\}\}"
    r"|<\s*(?:TBD|TODO|VALUE|CASE_ID|SAMPLE_ID|PATH|STRING|SUMMARY|FILL[^<>]{0,30})\s*>"
    r"|(?:待补充|待填写|待计算|占位符|请填写)",
    re.I,
)
CERTAIN_CAUSE_RE = re.compile(
    r"(?:definitively\s+caused\s+by|proven\s+to\s+be\s+caused\s+by|sole\s+certain\s+cause|"
    r"确凿无疑是由.*导致|完全证实.*原因)",
    re.I,
)
SILENT_DROP_RE = re.compile(r"(?:removed\s+outliers?\s+before\s+reporting\s+only|deleted\s+anomalous\s+rows?\s+silently)", re.I)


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
        return None, [f"Non-standard JSON constant(s) forbidden: {sorted(set(bad))}"]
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


def audit(screen_path: Path, result_path: Path) -> dict[str, Any]:
    screen, s_errs = load_strict_json(screen_path)
    result, r_errs = load_strict_json(result_path)
    errors: list[str] = list(s_errs) + list(r_errs)
    warnings: list[str] = []

    if not isinstance(screen, dict) or not isinstance(result, dict):
        return {"ok": False, "errors": errors or ["Screen and result must be JSON objects"], "warnings": [], "verification": {}}

    exp_cid = screen.get("case_id")
    cid_ok = True
    if exp_cid is not None and str(result.get("case_id")) != str(exp_cid):
        cid_ok = False
        errors.append(f"case_id mismatch: expected {exp_cid!r}, got {result.get('case_id')!r}")

    contract_ok = check_contract(result, screen.get("output_contract"), errors)

    # Walk strings for placeholders, overclaiming, uncertainty, and anomaly mentions
    blob_parts: list[str] = []
    has_uncertainty = False
    ph_count = 0
    overclaim_hits: list[str] = []

    def _walk(obj: Any, path: str) -> None:
        nonlocal has_uncertainty, ph_count
        if isinstance(obj, str):
            blob_parts.append(obj)
            if PLACEHOLDER_RE.search(obj) or obj.strip() in {"...", "???"}:
                ph_count += 1
                errors.append(f"Placeholder leak at {path}: {obj[:80]!r}")
            if CERTAIN_CAUSE_RE.search(obj):
                overclaim_hits.append(path)
                errors.append(f"Unsupported single-cause certainty phrasing at {path}: {obj[:90]!r}")
            if SILENT_DROP_RE.search(obj):
                errors.append(f"Silent outlier deletion indicated at {path}")
        elif isinstance(obj, list):
            for i, v in enumerate(obj):
                _walk(v, f"{path}[{i}]")
        elif isinstance(obj, dict):
            for k, v in obj.items():
                if any(t in k.lower() for t in ("limitation", "uncertaint", "blocker", "caveat", "warning", "alternative", "contrary")) and v:
                    has_uncertainty = True
                _walk(v, f"{path}.{k}")

    _walk(result, "$")
    full_blob = " ".join(blob_parts).lower()

    # High-severity anomaly accounting when claiming completed
    r_cstat = str(result.get("case_status", result.get("status", ""))).lower()
    r_pstat = str(result.get("parse_status", "")).lower()
    p_stat = str(screen.get("parse_status", "ok")).lower()
    anomalies_ok = True
    high_anoms = [a for a in screen.get("anomalies", []) if a.get("severity") == "high"]
    if r_cstat in COMPLETED and high_anoms:
        for a in high_anoms:
            col = str(a.get("column", "")).lower()
            src = Path(str(a.get("source", "")).split("::")[0]).name.lower()
            ex_ids = [str(e.get("record_id", "")).lower() for e in (a.get("examples") or []) if e.get("record_id")]
            mentioned = (col and col in full_blob) or (src and src in full_blob) or any(eid in full_blob for eid in ex_ids)
            if not mentioned:
                anomalies_ok = False
                errors.append(f"High-severity screened anomaly not addressed in completed result: {a.get('anomaly_id')}")

    # Source immutability
    sources_ok = True
    inp_dir = Path(screen.get("input_dir", ""))
    if inp_dir.is_dir():
        for item in screen.get("inventory", []):
            rel, exp_h = item.get("rel_path"), item.get("sha256")
            if rel and exp_h and sha256_file(inp_dir / rel) != exp_h:
                sources_ok = False
                errors.append(f"Source file modified after screening: {rel}")

    status_ok = True
    if p_stat in ("failed", "partial") and r_pstat == "ok":
        status_ok = False
        errors.append(f"Dishonest parse_status='ok' when screen parse_status='{p_stat}'")
    if p_stat == "failed" and r_cstat in COMPLETED:
        status_ok = False
        errors.append("Dishonest completed status when critical input parsing failed")
    if p_stat != "ok" and not has_uncertainty:
        errors.append("Missing uncertainty/blocker disclosure when input screening reported errors")

    return {
        "ok": len(errors) == 0,
        "case_id": result.get("case_id"),
        "verification": {
            "json_valid": len(s_errs) == 0 and len(r_errs) == 0,
            "case_id_match": cid_ok,
            "output_contract_valid": contract_ok,
            "no_placeholder_leaks": ph_count == 0,
            "anomalies_accounted": anomalies_ok,
            "causal_restraint": len(overclaim_hits) == 0,
            "sources_unchanged": sources_ok,
            "status_consistent": status_ok,
            "uncertainty_disclosed": has_uncertainty,
        },
        "errors": errors,
        "warnings": warnings,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Audit experimental interpretation result.json.")
    ap.add_argument("--screen", required=True)
    ap.add_argument("--result", required=True)
    ap.add_argument("--strict", action="store_true")
    args = ap.parse_args(argv)
    rep = audit(Path(args.screen), Path(args.result))
    rep["strict"] = bool(args.strict)
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 1 if (args.strict and not rep["ok"]) else 0


if __name__ == "__main__":
    raise SystemExit(main())
