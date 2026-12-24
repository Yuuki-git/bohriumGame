#!/usr/bin/env python3
"""Deterministic contract, source-immutability, prospective-contract boundary, blocker sign-off,
and arithmetic/domain auditor for Experimental Feasibility Audit (Ch46).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import pathlib
import re
import sys
from decimal import Decimal, InvalidOperation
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

# Treating prospective contract or plan assertion as executed booking/stock/approval/outcome
PROSPECTIVE_CONFLATION_RE = re.compile(
    r"\b(?:prospective\s+(?:organizer\s+)?contract\s+(?:confirms|proves|establishes)\s+(?:actual\s+lab\s+inventory|executed\s+booking|approved\s+ethics|vendor\s+quote)|"
    r"guarantees?\s+experimental\s+(?:success|outcome)|"
    r"approved\s+by\s+silence)\b|"
    r"(?:前瞻性合同(?:证明|确认)真实库存|保证实验(?:成功|结果)|默认已获伦理批准)",
    re.IGNORECASE,
)

NEGATION_PREFIX_RE = re.compile(
    r"\b(?:not|no|never|cannot|do\s+not|does\s+not|without|must\s+not)\b|(?:不|未|并非|不可|不能)",
    re.IGNORECASE,
)

VAGUE_SIGNOFF_RE = re.compile(r"^(?:confirm\s+with\s+(?:an?\s+)?expert|ask\s+expert|human\s+review|人工确认)\.?$", re.IGNORECASE)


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
        "missing_information", "uncertainties", "uncertainty", "warnings",
        "blockers", "risks", "contradictions", "unknowns", "change_record",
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


def _collect_strings(obj: Any) -> List[str]:
    out: List[str] = []
    if isinstance(obj, str):
        out.append(obj)
    elif isinstance(obj, list):
        for x in obj:
            out.extend(_collect_strings(x))
    elif isinstance(obj, dict):
        for k, v in obj.items():
            if k == "output_contract":
                continue
            out.extend(_collect_strings(v))
    return out


def _find_list(result: Dict[str, Any], keys: tuple[str, ...]) -> List[Dict[str, Any]]:
    for k in keys:
        v = result.get(k)
        if isinstance(v, list):
            return [x for x in v if isinstance(x, dict)]
    for parent in ("audit", "assessment", "report", "output"):
        sub = result.get(parent)
        if isinstance(sub, dict):
            for k in keys:
                v = sub.get(k)
                if isinstance(v, list):
                    return [x for x in v if isinstance(x, dict)]
    return []


def verify_arithmetic_entries(entries: List[Dict[str, Any]]) -> List[str]:
    errs: List[str] = []
    eps = Decimal("0.0001")
    for idx, item in enumerate(entries, start=1):
        cid = str(item.get("id") or item.get("name") or f"calc[{idx}]")
        op = str(item.get("op") or item.get("operation") or "").lower()
        ops = item.get("operands")
        res = item.get("result")
        if op and isinstance(ops, list) and res is not None:
            try:
                decs = [Decimal(str(x)) for x in ops]
                expected = Decimal(str(res))
                if op in {"mul", "multiply", "product"}:
                    calc = Decimal("1")
                    for d in decs:
                        calc *= d
                elif op in {"sum", "add"}:
                    calc = sum(decs, Decimal("0"))
                else:
                    continue
                if abs(calc - expected) > eps:
                    errs.append(f"{cid}: arithmetic mismatch ({op} of {ops} = {calc}, stated {expected})")
            except (InvalidOperation, ValueError):
                errs.append(f"{cid}: non-numeric arithmetic operand or result")
    return errs


def audit_feasibility_result(intake: Dict[str, Any], result: Dict[str, Any], output_dir: pathlib.Path) -> Dict[str, Any]:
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

    # 3. Status coherence
    st_errs: List[str] = []
    ps = result.get("parse_status")
    cs = result.get("case_status") or result.get("status")
    if intake.get("parse_status") == "failed" and str(cs).lower() == "completed":
        st_errs.append("status contradiction: intake parse_status='failed' with case_status='completed'")
    if ps == "failed" and str(cs).lower() == "completed":
        st_errs.append("status contradiction: parse_status='failed' with case_status='completed'")
    if leaks and str(cs).lower() == "completed":
        st_errs.append("status contradiction: placeholder leaks with case_status='completed'")
    for m in st_errs:
        errors.append({"check": "status_coherence", "message": m})
    checks["status_coherence"] = {"status": "pass" if not st_errs else "fail", "parse_status": ps, "case_status": cs}

    # 4. Blocker sign-off & locator discipline
    blk_errs: List[str] = []
    blockers = _find_list(result, ("blockers", "hard_blockers", "blocking_items", "gates"))
    for idx, b in enumerate(blockers, start=1):
        bid = str(b.get("id") or b.get("blocker_id") or f"blocker[{idx}]")
        loc = str(b.get("locator") or b.get("evidence_locator") or b.get("source_locator") or "").strip()
        role = str(b.get("human_signoff_role") or b.get("signoff_role") or b.get("approver_role") or b.get("owner") or "").strip()
        action = str(b.get("action") or b.get("verification_action") or b.get("redesign_action") or "").strip()
        if not loc:
            blk_errs.append(f"{bid}: blocker missing source locator")
        if not role or VAGUE_SIGNOFF_RE.match(role):
            blk_errs.append(f"{bid}: blocker missing exact human sign-off role (got {role!r})")
        if not action:
            blk_errs.append(f"{bid}: blocker missing concrete verification or redesign action")
    for m in blk_errs:
        errors.append({"check": "blocker_signoff_discipline", "message": m})
    checks["blocker_signoff_discipline"] = {"status": "pass" if not blk_errs else "fail", "blocker_count": len(blockers)}

    # 5. Arithmetic verification (if structured arithmetic_ledger present)
    calcs = _find_list(result, ("arithmetic_ledger", "calculations", "derived_calculations"))
    calc_errs = verify_arithmetic_entries(calcs)
    for m in calc_errs:
        errors.append({"check": "arithmetic_recomputation", "message": m})
    checks["arithmetic_recomputation"] = {"status": "pass" if not calc_errs else "fail", "checked_entries": len(calcs)}

    # 6. Prospective-contract boundary guard
    bnd_errs: List[str] = []
    for txt in _collect_strings(result):
        for m in PROSPECTIVE_CONFLATION_RE.finditer(txt):
            prefix = txt[max(0, m.start() - 35):m.start()]
            if not NEGATION_PREFIX_RE.search(prefix):
                bnd_errs.append(f"prospective contract/approval boundary violation: {m.group(0)!r}")
    for m in bnd_errs:
        errors.append({"check": "prospective_boundary", "message": m})
    checks["prospective_boundary"] = {"status": "pass" if not bnd_errs else "fail"}

    return {
        "passed": len(errors) == 0,
        "error_count": len(errors),
        "warning_count": len(warnings),
        "checks": checks,
        "errors": errors,
        "warnings": warnings,
    }


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Deterministic auditor for Ch46 Experimental Feasibility Audit.")
    parser.add_argument("--intake", required=True, help="Path to feasibility_intake.json")
    parser.add_argument("--result", required=True, help="Path to /app/output/result.json")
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

    out_dir = pathlib.Path(args.output_dir) if args.output_dir else res_p.parent
    report = audit_feasibility_result(intake, result, out_dir)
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
