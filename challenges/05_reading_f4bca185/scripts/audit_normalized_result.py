#!/usr/bin/env python3
"""Deterministic Harbor result.json contract, row-preservation, immutability, and status-coherence auditor for Ch05."""
from __future__ import annotations

import argparse
import hashlib
import json
import pathlib
import re
import sys
from typing import Any, Dict, List, Optional

sys.dont_write_bytecode = True

STRICT_PLACEHOLDER_PATTERNS = [
    re.compile(r"^\s*$"),
    re.compile(r"^(?:tbd|todo|fixme|placeholder|string|null|none|\.\.\.)\s*$", re.IGNORECASE),
    re.compile(r"^<[^>]{1,80}>$"),
    re.compile(r"^\{\{[^}]{1,80}\}\}$"),
    re.compile(r"^(?:请填写|待补充|待填写|此处填写).*$"),
    re.compile(r"^[a-z_]+\|[a-z_]+(?:\|[a-z_]+)*$"),
]


def sha256_file(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def is_strict_placeholder(val: Any) -> bool:
    if val is None:
        return True
    if isinstance(val, str):
        return any(p.match(val.strip()) for p in STRICT_PLACEHOLDER_PATTERNS)
    if isinstance(val, list):
        return any(is_strict_placeholder(x) for x in val)
    if isinstance(val, dict):
        if not val:
            return False
        return any(is_strict_placeholder(v) for v in val.values())
    return False


def find_placeholder_leaks(result: Dict[str, Any], contract: Dict[str, Any]) -> List[str]:
    leaks: List[str] = []
    allow_empty = {
        "missing_information", "pending_review", "changes", "duplicate_events",
        "uncertainties", "uncertainty", "warnings", "conflicts",
    }
    oc = contract.get("output_contract")
    keys = set(contract.get("required_keys") or []) | set(result.keys())
    for k in sorted(keys):
        if "." in k or k == "output_contract" or k not in result:
            continue
        val = result[k]
        if isinstance(val, list) and not val and k in allow_empty:
            continue
        if isinstance(oc, dict) and k in oc and isinstance(oc[k], str) and val == oc[k]:
            if is_strict_placeholder(val) or re.match(r"^(?:describe|list|provide|summary of|brief|array of)\b", val.strip(), re.I):
                leaks.append(k)
                continue
        if is_strict_placeholder(val):
            leaks.append(k)
    return leaks


def audit_normalized_result(
    intake: Dict[str, Any],
    result: Dict[str, Any],
    output_dir: pathlib.Path,
    cleaning_audit: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    errors: List[Dict[str, Any]] = []
    warnings: List[Dict[str, Any]] = []
    checks: Dict[str, Any] = {}
    contract = intake.get("contract") or {}

    # 1. Contract & placeholder integrity
    c_errs: List[str] = []
    expected_cid = contract.get("case_id")
    if expected_cid is not None and result.get("case_id") != expected_cid:
        c_errs.append(f"case_id mismatch: expected {expected_cid!r}, got {result.get('case_id')!r}")
    for rk in contract.get("required_keys") or []:
        if "." in rk:
            cur: Any = result
            miss = False
            for part in rk.split("."):
                if isinstance(cur, dict) and part in cur:
                    cur = cur[part]
                else:
                    miss = True
                    break
            if miss:
                c_errs.append(f"missing required nested key: {rk}")
        elif rk not in result:
            c_errs.append(f"missing required key: {rk}")
    for fpath, allowed in (contract.get("allowed_enums") or {}).items():
        if "." not in fpath and fpath in result and result[fpath] is not None:
            if str(result[fpath]) not in allowed:
                c_errs.append(f"enum violation on {fpath}: {result[fpath]!r} not in {allowed}")
    leaks = find_placeholder_leaks(result, contract)
    if leaks:
        c_errs.append(f"placeholder leaks in keys: {leaks}")
    for rf in contract.get("required_files") or []:
        p = pathlib.Path(rf)
        target = p if p.is_absolute() else (output_dir / p)
        if not target.exists():
            c_errs.append(f"missing required file: {rf}")
    for m in c_errs:
        errors.append({"check": "contract_integrity", "message": m})
    checks["contract_integrity"] = {"status": "pass" if not c_errs else "fail", "placeholder_leaks": leaks}

    # 2. Source immutability
    imm_errs: List[str] = []
    inp = pathlib.Path(intake.get("input_dir") or "")
    if inp.exists():
        for rec in intake.get("inventory") or []:
            p = inp / rec["rel_path"]
            if not p.exists():
                imm_errs.append(f"missing input file: {rec['rel_path']}")
            elif sha256_file(p) != rec["sha256"]:
                imm_errs.append(f"modified input file: {rec['rel_path']}")
    for m in imm_errs:
        errors.append({"check": "source_immutability", "message": m})
    checks["source_immutability"] = {"status": "pass" if not imm_errs else "fail"}

    # 3. Row preservation & origin-label honesty vs cleaning_audit.json (when provided)
    row_errs: List[str] = []
    if cleaning_audit is not None:
        in_cnt = cleaning_audit.get("record_count_input")
        out_cnt = cleaning_audit.get("record_count_output")
        if in_cnt is not None and out_cnt is not None and in_cnt != out_cnt:
            row_errs.append(f"cleaning_audit dropped rows: input={in_cnt} != output={out_cnt}")
        res_rows = result.get("records") or result.get("normalized_records") or result.get("rows")
        if isinstance(res_rows, list) and in_cnt is not None and len(res_rows) != in_cnt:
            row_errs.append(f"result.json row count ({len(res_rows)}) != input row count ({in_cnt}); destructive merge/drop forbidden")
        # Check organizer_augmentation rows preserved if present in cleaning_audit
        org_ids = {
            r.get("row_id") for r in (cleaning_audit.get("records") or [])
            if isinstance(r, dict) and r.get("record_origin") == "organizer_augmentation"
        }
        if org_ids and isinstance(res_rows, list):
            for r in res_rows:
                if isinstance(r, dict) and r.get("row_id") in org_ids and r.get("record_origin") == "paper_extraction":
                    row_errs.append(f"row {r.get('row_id')}: organizer_augmentation was mislabeled as paper_extraction")
    for m in row_errs:
        errors.append({"check": "row_and_origin_preservation", "message": m})
    checks["row_and_origin_preservation"] = {"status": "pass" if not row_errs else "fail"}

    # 4. Status coherence
    st_errs: List[str] = []
    ps = result.get("parse_status")
    cs = str(result.get("case_status") or result.get("status") or "").lower()
    if intake.get("parse_status") == "failed" and cs == "completed":
        st_errs.append("status contradiction: intake parse_status='failed' with case_status='completed'")
    if ps == "failed" and cs == "completed":
        st_errs.append("status contradiction: parse_status='failed' with case_status='completed'")
    if leaks and cs == "completed":
        st_errs.append("status contradiction: placeholder leaks with case_status='completed'")
    pending = result.get("pending_review")
    if isinstance(pending, list) and len(pending) > 0 and cs == "completed":
        warnings.append({"check": "status_coherence", "message": f"case_status='completed' while {len(pending)} pending_review items remain"})
    for m in st_errs:
        errors.append({"check": "status_coherence", "message": m})
    checks["status_coherence"] = {"status": "pass" if not st_errs else "fail", "parse_status": ps, "case_status": cs}

    return {
        "passed": len(errors) == 0,
        "error_count": len(errors),
        "warning_count": len(warnings),
        "checks": checks,
        "errors": errors,
        "warnings": warnings,
    }


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Deterministic Harbor result.json auditor for Paper Data Normalizer (Ch05).")
    parser.add_argument("--intake", required=True, help="Path to paper_intake.json")
    parser.add_argument("--result", required=True, help="Path to /app/output/result.json")
    parser.add_argument("--cleaning-audit", help="Optional path to cleaning_audit.json from normalize_records.py")
    parser.add_argument("--output-dir", help="Output directory for required_files")
    parser.add_argument("--out", help="Optional path to save audit JSON")
    parser.add_argument("--strict", action="store_true", help="Exit 1 on any error")
    args = parser.parse_args(argv)

    intake = json.loads(pathlib.Path(args.intake).read_text(encoding="utf-8"))
    res_p = pathlib.Path(args.result)
    try:
        result = json.loads(res_p.read_text(encoding="utf-8"))
    except Exception as exc:
        print(json.dumps({"passed": False, "error_count": 1, "errors": [{"check": "json_parse", "message": str(exc)}]}, indent=2))
        return 1 if args.strict else 0

    ca = json.loads(pathlib.Path(args.cleaning_audit).read_text(encoding="utf-8")) if args.cleaning_audit else None
    out_dir = pathlib.Path(args.output_dir) if args.output_dir else res_p.parent
    report = audit_normalized_result(intake, result, out_dir, cleaning_audit=ca)
    txt = json.dumps(report, ensure_ascii=False, indent=2)
    if args.out:
        op = pathlib.Path(args.out)
        op.parent.mkdir(parents=True, exist_ok=True)
        op.write_text(txt, encoding="utf-8")
    else:
        print(txt)
    return 0 if (report["passed"] or not args.strict) else 1


if __name__ == "__main__":
    raise SystemExit(main())
