#!/usr/bin/env python3
"""Deterministic contract, source-immutability, epistemic-boundary, and optional plan-ledger auditor for Ch45."""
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

# Unhedged claims of actual execution, physical inventory, real booking, or granted approval
OVERREACH_RE = re.compile(
    r"\b(?:experiment\s+was\s+(?:already\s+)?(?:performed|executed|completed)|"
    r"measured\s+experimental\s+results?\s+confirmed|"
    r"ethic(?:s|al)\s+approval\s+(?:is|has\s+been)\s+(?:granted|approved)|"
    r"equipment\s+(?:is|has\s+been)\s+(?:already\s+)?booked\s+and\s+confirmed|"
    r"confirmed\s+in\s+physical\s+lab\s+stock)\b|"
    r"(?:实验已(?:完成|执行)|伦理审批已(?:通过|获批)|设备已确认预约|实测结果已证实)",
    re.IGNORECASE,
)

NEGATION_PREFIX_RE = re.compile(
    r"\b(?:not|no|never|cannot|do\s+not|does\s+not|pending|unverified|without|must\s+be|requires?)\b|"
    r"(?:未|尚未|并非|不能|不代表|待确认|需人工)",
    re.IGNORECASE,
)

VAGUE_DOMAIN_RE = re.compile(
    r"\b(?:standard\s+conditions|appropriate\s+dose|optimize\s+as\s+needed|suitable\s+temperature|as\s+appropriate)\b",
    re.IGNORECASE,
)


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
    allow_empty = {"missing_information", "uncertainties", "uncertainty", "warnings", "change_log", "approvals", "failure_modes"}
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


def audit_plan_result(
    intake: Dict[str, Any],
    result: Dict[str, Any],
    output_dir: pathlib.Path,
    ledger_path: Optional[pathlib.Path] = None,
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
                imm_errs.append(f"input file disappeared: {rec['rel_path']}")
            elif sha256_file(p) != rec["sha256"]:
                imm_errs.append(f"input file modified: {rec['rel_path']}")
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

    # 4. Epistemic boundary guard (no fabricated execution/approval/stock) & vague-domain warnings
    ov_errs: List[str] = []
    for txt in _collect_strings(result):
        for m in OVERREACH_RE.finditer(txt):
            prefix = txt[max(0, m.start() - 35):m.start()]
            if not NEGATION_PREFIX_RE.search(prefix):
                ov_errs.append(f"unhedged execution/approval/inventory claim: {m.group(0)!r}")
        for vm in VAGUE_DOMAIN_RE.finditer(txt):
            warnings.append({"check": "finite_parameter_domains", "message": f"vague parameter wording detected: {vm.group(0)!r}"})
    for m in ov_errs:
        errors.append({"check": "epistemic_boundaries", "message": m})
    checks["epistemic_boundaries"] = {"status": "pass" if not ov_errs else "fail", "error_count": len(ov_errs)}

    # 5. Optional embedded or sibling plan ledger validation via root validate_plan_ledger.py
    ledger_check = {"status": "skipped"}
    root_dir = pathlib.Path(__file__).resolve().parents[1]
    if str(root_dir) not in sys.path:
        sys.path.insert(0, str(root_dir))
    ledger_obj = None
    if ledger_path is not None and ledger_path.exists():
        ledger_obj = json.loads(ledger_path.read_text(encoding="utf-8"))
    elif isinstance(result.get("plan_ledger"), dict):
        ledger_obj = result["plan_ledger"]
    if ledger_obj is not None:
        try:
            import validate_plan_ledger as vpl  # type: ignore
            ok, l_errs, l_warns = vpl.validate_ledger(ledger_obj)
            for le in l_errs:
                errors.append({"check": "plan_ledger_arithmetic", "message": le})
            for lw in l_warns:
                warnings.append({"check": "plan_ledger_arithmetic", "message": lw})
            ledger_check = {"status": "pass" if ok else "fail", "error_count": len(l_errs), "warning_count": len(l_warns)}
        except Exception as exc:
            errors.append({"check": "plan_ledger_arithmetic", "message": f"validator error: {exc}"})
            ledger_check = {"status": "fail", "error": str(exc)}
    checks["plan_ledger_arithmetic"] = ledger_check

    return {
        "passed": len(errors) == 0,
        "error_count": len(errors),
        "warning_count": len(warnings),
        "checks": checks,
        "errors": errors,
        "warnings": warnings,
    }


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Deterministic result & ledger auditor for Ch45 Experimental Plan.")
    parser.add_argument("--intake", required=True, help="Path to plan_intake.json")
    parser.add_argument("--result", required=True, help="Path to /app/output/result.json")
    parser.add_argument("--ledger", help="Optional path to editable plan ledger JSON to run validate_plan_ledger")
    parser.add_argument("--output-dir", help="Output directory for required_files (defaults to --result parent)")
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
    lp = pathlib.Path(args.ledger) if args.ledger else None
    report = audit_plan_result(intake, result, out_dir, ledger_path=lp)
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
