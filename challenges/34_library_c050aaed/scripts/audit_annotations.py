#!/usr/bin/env python3
"""Deterministic auditor for source-linked reading-annotation curation results.

Validates /app/output/result.json against /app/work/annotation_index.json:
  1. Valid UTF-8 JSON object & exact case_id match
  2. Full output_contract compliance (dict/list/JSON Schema)
  3. Zero placeholder/TBD/template leaks (safe on real EN/ZH scientific prose)
  4. Traceability: every cited annotation_id resolves to annotation_index.json;
     every quoted_text/quote claiming verbatim extraction matches indexed source text
  5. Source immutability (SHA-256 unchanged) & honest parse_status vs case_status
  6. Uncertainty/unreadable-file disclosure when index has input errors

Usage:
  PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/audit_annotations.py \
      --index /app/work/annotation_index.json --result /app/output/result.json [--strict]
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
    r"|<\s*(?:TBD|TODO|VALUE|CASE_ID|ANNOTATION_ID|PATH|STRING|SUMMARY|FILL[^<>]{0,30})\s*>"
    r"|(?:待补充|待填写|占位符|请填写)",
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


def _norm_ws(s: str) -> str:
    return re.sub(r"\s+", " ", s or "").strip().lower()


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


def walk_check(obj: Any, path: str, errors: list[str], warnings: list[str], ctx: dict[str, Any]) -> None:
    if isinstance(obj, str):
        if PLACEHOLDER_RE.search(obj) or obj.strip() in {"...", "???"}:
            errors.append(f"Placeholder leak at {path}: {obj[:80]!r}")
        return
    if isinstance(obj, list):
        for i, v in enumerate(obj):
            walk_check(v, f"{path}[{i}]", errors, warnings, ctx)
        return
    if isinstance(obj, dict):
        # Check annotation_id resolution & verbatim quote fidelity when annotation_id is present
        aid = obj.get("annotation_id")
        if isinstance(aid, str) and aid.strip():
            ctx["cited_aids"].add(aid.strip())
            if ctx["valid_aids"] and aid.strip() not in ctx["valid_aids"]:
                errors.append(f"Fabricated or unknown annotation_id {aid!r} at {path}")
            elif aid.strip() in ctx["aid_to_rec"]:
                src_rec = ctx["aid_to_rec"][aid.strip()]
                q = obj.get("quoted_text") or obj.get("quote")
                src_q = src_rec.get("quoted_text", "")
                if isinstance(q, str) and q.strip() and src_q:
                    nq, ns = _norm_ws(q), _norm_ws(src_q)
                    if nq not in ns and ns not in nq:
                        errors.append(f"Quote distortion for {aid} at {path}: quote does not match indexed source text")
        aids = obj.get("annotation_ids")
        if isinstance(aids, list):
            for x in aids:
                if isinstance(x, str) and x.strip():
                    ctx["cited_aids"].add(x.strip())
                    if ctx["valid_aids"] and x.strip() not in ctx["valid_aids"]:
                        errors.append(f"Fabricated or unknown annotation_id {x!r} in {path}.annotation_ids")
        for k, v in obj.items():
            kl = k.lower()
            if any(t in kl for t in ("limitation", "uncertaint", "blocker", "error", "unreadable", "warning")) and v:
                ctx["has_uncertainty"] = True
            walk_check(v, f"{path}.{k}", errors, warnings, ctx)


def audit(index_path: Path, result_path: Path) -> dict[str, Any]:
    errors: list[str] = []
    warnings: list[str] = []
    try:
        index = json.loads(index_path.read_text(encoding="utf-8"))
    except Exception as exc:
        return {"ok": False, "errors": [f"Failed to read index: {exc}"], "warnings": [], "verification": {}}
    try:
        result = json.loads(result_path.read_text(encoding="utf-8"))
    except Exception as exc:
        return {"ok": False, "errors": [f"Failed to read/parse result JSON: {exc}"], "warnings": [], "verification": {}}

    if not isinstance(result, dict):
        return {"ok": False, "errors": ["Result root must be a JSON object"], "warnings": [], "verification": {}}

    exp_cid = index.get("case_id")
    cid_ok = True
    if exp_cid is not None and str(result.get("case_id")) != str(exp_cid):
        cid_ok = False
        errors.append(f"case_id mismatch: expected {exp_cid!r}, got {result.get('case_id')!r}")

    contract_ok = check_contract(result, index.get("output_contract"), errors)

    aid_to_rec = {a["annotation_id"]: a for a in index.get("annotations", []) if isinstance(a, dict) and a.get("annotation_id")}
    ctx: dict[str, Any] = {
        "valid_aids": set(aid_to_rec.keys()),
        "aid_to_rec": aid_to_rec,
        "cited_aids": set(),
        "has_uncertainty": False,
    }
    err_before = len(errors)
    walk_check(result, "$", errors, warnings, ctx)
    no_placeholders = not any("Placeholder leak" in e for e in errors[err_before:])
    traceability_ok = not any(("Fabricated or unknown annotation_id" in e or "Quote distortion" in e) for e in errors[err_before:])

    # Coverage check when annotations exist and result claims completed
    p_stat = str(index.get("parse_status", "ok")).lower()
    r_pstat = str(result.get("parse_status", "")).lower()
    r_cstat = str(result.get("case_status", result.get("status", ""))).lower()
    if r_cstat in COMPLETED and aid_to_rec and not ctx["cited_aids"]:
        traceability_ok = False
        errors.append("Completed result cites zero indexed annotation_ids despite annotations present in input")

    # Source immutability
    sources_ok = True
    inp_dir = Path(index.get("input_dir", ""))
    if inp_dir.is_dir():
        for item in index.get("inventory", []):
            rel, exp_h = item.get("rel_path"), item.get("sha256")
            if rel and exp_h and sha256_file(inp_dir / rel) != exp_h:
                sources_ok = False
                errors.append(f"Source file modified after indexing: {rel}")

    status_ok = True
    if p_stat in ("failed", "partial") and r_pstat == "ok":
        status_ok = False
        errors.append(f"Dishonest parse_status='ok' when index parse_status='{p_stat}'")
    if p_stat == "failed" and r_cstat in COMPLETED:
        status_ok = False
        errors.append("Dishonest completed status when critical input parsing failed")
    if p_stat != "ok" and not ctx["has_uncertainty"]:
        errors.append("Missing uncertainty/unreadable disclosure when index reported errors")

    return {
        "ok": len(errors) == 0,
        "case_id": result.get("case_id"),
        "verification": {
            "case_id_match": cid_ok,
            "output_contract_valid": contract_ok,
            "no_placeholder_leaks": no_placeholders,
            "annotation_traceability": traceability_ok,
            "sources_unchanged": sources_ok,
            "status_consistent": status_ok,
            "uncertainty_disclosed": ctx["has_uncertainty"],
        },
        "counts": {
            "indexed_annotations": len(aid_to_rec),
            "cited_annotations": len(ctx["cited_aids"]),
            "errors": len(errors),
            "warnings": len(warnings),
        },
        "errors": errors,
        "warnings": warnings,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Audit reading-annotation curation result.json.")
    ap.add_argument("--index", required=True)
    ap.add_argument("--result", required=True)
    ap.add_argument("--strict", action="store_true")
    args = ap.parse_args(argv)
    rep = audit(Path(args.index), Path(args.result))
    rep["strict"] = bool(args.strict)
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 1 if (args.strict and not rep["ok"]) else 0


if __name__ == "__main__":
    raise SystemExit(main())
