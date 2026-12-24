#!/usr/bin/env python3
"""Deterministic contract, candidate-preservation, exclusion-evidence, and epistemic-boundary auditor for Ch26."""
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

OVERCLAIM_RE = re.compile(
    r"\b(?:proves?\s+no\s+relevant\s+literature\s+exists?|global\s+recall\s+achieved|"
    r"ranked\s+by\s+citation\s+count|prioritized\s+by\s+citation\s+counts?)\b|"
    r"(?:证明不存在相关文献|按引用次数排序|全球召回率)",
    re.IGNORECASE,
)

NEGATION_PREFIX_RE = re.compile(
    r"\b(?:not|no|never|cannot|do\s+not|does\s+not|without)\b|(?:不|未|并非|不能|绝不)",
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
    allow_empty = {"missing_information", "uncertainties", "uncertainty", "warnings", "conflicts", "unresolved_queue"}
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


def _find_screened_rows(result: Dict[str, Any]) -> List[Dict[str, Any]]:
    for k in ("candidates", "records", "screened_records", "screening_results", "ranked_records", "items"):
        v = result.get(k)
        if isinstance(v, list):
            return [x for x in v if isinstance(x, dict)]
    return []


def audit_screening_result(intake: Dict[str, Any], result: Dict[str, Any], output_dir: pathlib.Path) -> Dict[str, Any]:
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
        if "." not in rk and rk not in result:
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

    # 3. Candidate preservation & exclusion-evidence check
    cov_errs: List[str] = []
    expected_ids = set(intake.get("candidate_ids") or [])
    rows = _find_screened_rows(result)
    seen_ids: set[str] = set()
    for idx, r in enumerate(rows, start=1):
        rid = str(r.get("record_id") or r.get("candidate_id") or r.get("id") or "").strip()
        if rid:
            seen_ids.add(rid)
        disp = str(r.get("disposition") or r.get("relevance") or r.get("decision") or "").strip().lower()
        ev = str(r.get("evidence") or r.get("evidence_quote") or r.get("rationale") or "").strip()
        loc = str(r.get("locator") or r.get("source_locator") or "").strip()
        if disp in {"not relevant", "not_relevant", "excluded", "exclude"} and (not ev or not loc):
            cov_errs.append(f"excluded candidate {rid or idx} missing failed-criterion evidence or locator")
    if expected_ids and rows:
        missing_cands = sorted(expected_ids - seen_ids)
        if missing_cands:
            cov_errs.append(f"silently dropped supplied candidates: {missing_cands}")
    for m in cov_errs:
        errors.append({"check": "candidate_preservation", "message": m})
    checks["candidate_preservation"] = {"status": "pass" if not cov_errs else "fail", "expected_count": len(expected_ids), "output_count": len(rows)}

    # 4. Epistemic boundaries (no global recall / citation-count ranking)
    ov_errs: List[str] = []
    for txt in _collect_strings(result):
        for m in OVERCLAIM_RE.finditer(txt):
            prefix = txt[max(0, m.start() - 30):m.start()]
            if not NEGATION_PREFIX_RE.search(prefix):
                ov_errs.append(f"epistemic boundary violation: {m.group(0)!r}")
    for m in ov_errs:
        errors.append({"check": "epistemic_boundaries", "message": m})
    checks["epistemic_boundaries"] = {"status": "pass" if not ov_errs else "fail"}

    # 5. Status coherence
    st_errs: List[str] = []
    cs = str(result.get("case_status") or result.get("status") or "").lower()
    if intake.get("parse_status") == "failed" and cs == "completed":
        st_errs.append("status contradiction: intake parse_status='failed' with case_status='completed'")
    if leaks and cs == "completed":
        st_errs.append("status contradiction: placeholder leaks with case_status='completed'")
    for m in st_errs:
        errors.append({"check": "status_coherence", "message": m})
    checks["status_coherence"] = {"status": "pass" if not st_errs else "fail"}

    return {
        "passed": len(errors) == 0,
        "error_count": len(errors),
        "warning_count": len(warnings),
        "checks": checks,
        "errors": errors,
        "warnings": warnings,
    }


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Deterministic screening & contract auditor for Ch26.")
    parser.add_argument("--intake", required=True, help="Path to screening_intake.json")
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
    report = audit_screening_result(intake, result, out_dir)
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
