#!/usr/bin/env python3
"""Deterministic contract, anti-overclaim novelty, feasibility-assumption, and source-grounding auditor for Ch38."""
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

# Unhedged global novelty / search-miss-as-proof overclaims
GLOBAL_OVERCLAIM_RE = re.compile(
    r"\b(?:globally\s+first|first\s+in\s+the\s+world|completely\s+unprecedented|unprecedented\s+worldwide|"
    r"proves?\s+(?:that\s+)?no\s+prior\s+work\s+exists?|establishes?\s+absolute\s+originality|"
    r"100%\s+novel|guaranteed\s+to\s+succeed|certifies?\s+patentability)\b|"
    r"(?:全球首创|世界首次|证明尚无任何相关研究|完全没有先例|保证实验成功)",
    re.IGNORECASE,
)

NEGATION_GUARD_RE = re.compile(
    r"\b(?:not|no|never|cannot|can't|does\s+not|do\s+not|without|avoid|cannot\s+prove|does\s+not\s+establish)\b|"
    r"(?:不构成|不能证明|不代表|并非|不可宣称|未证明|不保证)",
    re.IGNORECASE,
)

VALID_NOVELTY_TYPES = {
    "method", "mechanism", "method/mechanism", "data", "material", "data/material",
    "application transfer", "transfer", "scale", "condition", "scale/condition",
    "comparison", "evaluation", "comparison/evaluation", "replication", "extension", "interpretation",
}

VALID_FEASIBILITY_STATUSES = {
    "confirmed", "confirmed in supplied material", "evidenced", "user assertion", "user_assertion",
    "asserted", "assumption", "assumed", "missing", "conflicting", "unverified", "unknown",
}

PAGE_REF_RE = re.compile(r"\b(?:page|p\.?|pp\.?)\s*(\d{1,4})\b", re.IGNORECASE)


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
        s = val.strip()
        return any(p.match(s) for p in STRICT_PLACEHOLDER_PATTERNS)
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
        "contrary_evidence", "limitations", "unresolved_assumptions", "closest_works",
        "novelty_claims", "feasibility_dependencies",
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


def _find_list_by_keys(result: Dict[str, Any], keys: tuple[str, ...]) -> List[Dict[str, Any]]:
    for k in keys:
        v = result.get(k)
        if isinstance(v, list):
            return [x for x in v if isinstance(x, dict)]
    for parent in ("assessment", "analysis", "report", "output"):
        sub = result.get(parent)
        if isinstance(sub, dict):
            for k in keys:
                v = sub.get(k)
                if isinstance(v, list):
                    return [x for x in v if isinstance(x, dict)]
    return []


def audit_topic_result(intake: Dict[str, Any], result: Dict[str, Any], output_dir: Optional[pathlib.Path] = None) -> Dict[str, Any]:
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
    for field_path, allowed in (contract.get("allowed_enums") or {}).items():
        if "." not in field_path and field_path in result and result[field_path] is not None:
            if str(result[field_path]) not in allowed:
                c_errs.append(f"enum violation on {field_path}: {result[field_path]!r} not in {allowed}")
    if contract.get("additional_properties") is False and isinstance(contract.get("output_contract"), dict):
        props = (contract["output_contract"].get("properties") or {}).keys()
        if props:
            extras = sorted(set(result.keys()) - set(props))
            if extras:
                c_errs.append(f"forbidden extra keys: {extras}")
    leaks = find_placeholder_leaks(result, contract)
    if leaks:
        c_errs.append(f"placeholder leaks in keys: {leaks}")
    if output_dir is not None:
        for req_f in contract.get("required_files") or []:
            rf = pathlib.Path(req_f)
            target = rf if rf.is_absolute() else (output_dir / rf)
            if not target.exists():
                c_errs.append(f"missing required file: {req_f}")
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

    # 4. Anti-overclaim novelty guard (ignoring explicitly negated disclaimers immediately preceding the phrase)
    ov_errs: List[str] = []
    for text in _collect_strings(result):
        for m in GLOBAL_OVERCLAIM_RE.finditer(text):
            prefix = text[max(0, m.start() - 35):m.start()]
            ctx = text[max(0, m.start() - 35):min(len(text), m.end() + 25)]
            if not NEGATION_GUARD_RE.search(prefix):
                ov_errs.append(f"unhedged global novelty/success overclaim: {ctx.strip()!r}")
    for m in ov_errs:
        errors.append({"check": "anti_overclaim_novelty", "message": m})
    checks["anti_overclaim_novelty"] = {"status": "pass" if not ov_errs else "fail", "error_count": len(ov_errs)}

    # 5. Anchor & evidence-depth grounding
    inv_by_rel = {r["rel_path"]: r for r in (intake.get("inventory") or [])}
    anc_errs: List[str] = []
    comparisons = _find_list_by_keys(result, ("closest_works", "nearest_works", "comparisons", "comparison_matrix", "prior_works"))
    for idx, row in enumerate(comparisons, start=1):
        wid = str(row.get("work_id") or row.get("id") or f"work[{idx}]")
        src = str(row.get("source_file") or row.get("file") or row.get("source") or "")
        loc = str(row.get("locator") or row.get("source_locator") or row.get("location") or "")
        comb = f"{src} {loc}".strip()
        if not comb:
            anc_errs.append(f"{wid}: missing source locator in nearest-work comparison")
        elif inv_by_rel:
            matched = None
            for rel, rec in inv_by_rel.items():
                if rel in comb or pathlib.Path(rel).name in comb:
                    matched = rec
                    break
            if matched is None and src:
                anc_errs.append(f"{wid}: cited source {src!r} does not exist in /input inventory")
            if matched and matched.get("page_count"):
                pc = int(matched["page_count"])
                for pm in PAGE_REF_RE.finditer(comb):
                    pn = int(pm.group(1))
                    if pn < 1 or pn > pc:
                        anc_errs.append(f"{wid}: page {pn} exceeds page_count={pc} of {matched['rel_path']}")
    for m in anc_errs:
        errors.append({"check": "anchor_grounding", "message": m})
    checks["anchor_grounding"] = {"status": "pass" if not anc_errs else "fail", "comparison_count": len(comparisons)}

    # 6. Novelty taxonomy check
    nov_rows = _find_list_by_keys(result, ("novelty_claims", "novelty_assessment", "contributions", "claims"))
    tax_warns = 0
    for idx, row in enumerate(nov_rows, start=1):
        ntype = str(row.get("contribution_type") or row.get("novelty_type") or row.get("type") or "").strip().lower()
        if ntype and not any(v in ntype for v in VALID_NOVELTY_TYPES):
            tax_warns += 1
            warnings.append({"check": "novelty_taxonomy", "message": f"novelty row {idx}: unrecognized contribution_type {ntype!r}"})
    checks["novelty_taxonomy"] = {"status": "pass" if tax_warns == 0 else "warn", "claim_count": len(nov_rows)}

    # 7. Feasibility dependency & assumption discipline
    feas_rows = _find_list_by_keys(result, ("feasibility_dependencies", "feasibility", "feasibility_premises", "dependencies"))
    feas_errs: List[str] = []
    for idx, row in enumerate(feas_rows, start=1):
        fid = str(row.get("premise") or row.get("resource") or row.get("id") or f"feasibility[{idx}]")
        fst = str(row.get("status") or row.get("evidence_status") or "").strip().lower()
        loc = str(row.get("locator") or row.get("source_locator") or row.get("evidence_locator") or "").strip()
        vstep = str(row.get("verification_step") or row.get("next_check") or row.get("action") or "").strip()
        if fst in {"confirmed", "confirmed in supplied material", "evidenced"} and not loc:
            feas_errs.append(f"{fid}: marked '{fst}' without a source locator")
        if fst and fst not in VALID_FEASIBILITY_STATUSES:
            warnings.append({"check": "feasibility_discipline", "message": f"{fid}: non-standard status {fst!r}"})
        if fst in {"assumption", "assumed", "user assertion", "user_assertion", "missing", "unverified", "conflicting"} and not vstep:
            feas_errs.append(f"{fid}: unverified/assumed premise missing concrete verification_step")
    for m in feas_errs:
        errors.append({"check": "feasibility_discipline", "message": m})
    checks["feasibility_discipline"] = {"status": "pass" if not feas_errs else "fail", "premise_count": len(feas_rows)}

    # 8. Uncertainty / scope transparency
    serialized = json.dumps(result, ensure_ascii=False).lower()
    has_scope_note = any(k in serialized for k in ("uncertain", "limitation", "missing", "finite", "unverified", "assumption", "局限", "未核验", "假设", "有限"))
    if not has_scope_note and str(cs).lower() == "completed":
        warnings.append({"check": "scope_transparency", "message": "completed assessment lacks explicit scope/uncertainty boundary disclosure"})
    checks["scope_transparency"] = {"status": "pass" if has_scope_note else "warn"}

    return {
        "passed": len(errors) == 0,
        "error_count": len(errors),
        "warning_count": len(warnings),
        "checks": checks,
        "errors": errors,
        "warnings": warnings,
    }


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Deterministic auditor for Ch38 Topic & Novelty Assessment.")
    parser.add_argument("--intake", required=True, help="Path to topic_intake.json")
    parser.add_argument("--result", required=True, help="Path to /app/output/result.json")
    parser.add_argument("--output-dir", help="Output directory for checking required_files")
    parser.add_argument("--out", help="Optional path to write audit report JSON")
    parser.add_argument("--strict", action="store_true", help="Exit 1 on any error")
    args = parser.parse_args(argv)

    intake = json.loads(pathlib.Path(args.intake).read_text(encoding="utf-8"))
    res_p = pathlib.Path(args.result)
    try:
        result = json.loads(res_p.read_text(encoding="utf-8"))
    except Exception as exc:
        print(json.dumps({"passed": False, "error_count": 1, "errors": [{"check": "json_parse", "message": str(exc)}]}, indent=2))
        return 1 if args.strict else 0
    if not isinstance(result, dict):
        print(json.dumps({"passed": False, "error_count": 1, "errors": [{"check": "json_root", "message": "root must be JSON object"}]}, indent=2))
        return 1 if args.strict else 0

    out_dir = pathlib.Path(args.output_dir) if args.output_dir else res_p.parent
    report = audit_topic_result(intake, result, output_dir=out_dir)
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
