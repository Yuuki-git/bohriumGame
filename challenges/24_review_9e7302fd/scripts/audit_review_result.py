#!/usr/bin/env python3
"""Deterministic contract, anchor-grounding, taxonomy, and epistemic-boundary auditor for Ch24 Review outputs."""
from __future__ import annotations

import argparse
import hashlib
import json
import pathlib
import re
import sys
from typing import Any, Dict, List, Optional, Tuple

sys.dont_write_bytecode = True

STRICT_PLACEHOLDER_PATTERNS = [
    re.compile(r"^\s*$"),
    re.compile(r"^(?:tbd|todo|fixme|n/a\s*placeholder|placeholder|lorem\s+ipsum|string|null|none|\.\.\.)\s*$", re.IGNORECASE),
    re.compile(r"^<[^>]{1,80}>$"),
    re.compile(r"^\{\{[^}]{1,80}\}\}$"),
    re.compile(r"^(?:请填写|待补充|待填写|此处填写).*$"),
    re.compile(r"^[a-z_]+\|[a-z_]+(?:\|[a-z_]+)*$"),
]

EDITORIAL_VERDICT_RE = re.compile(
    r"\b(?:recommend\s+(?:acceptance|rejection|accept|reject|major\s+revision|minor\s+revision)|"
    r"decision\s*:\s*(?:accept|reject|major\s+revision|minor\s+revision)|"
    r"should\s+be\s+(?:rejected|accepted)\s+for\s+publication)\b|"
    r"(?:建议(?:拒稿|退稿|录用|接收|大修|小修))",
    re.IGNORECASE,
)

REANALYSIS_CLAIM_RE = re.compile(
    r"\b(?:we\s+(?:re-?calculated|re-?computed|re-?analyzed|re-?ran|calculated\s+the\s+exact)\s+(?:p[- ]?value|confidence\s+interval|ci|power|effect\s+size|t[- ]?test|anova|regression)|"
    r"post[- ]?hoc\s+power\s+(?:was\s+)?calculated\s+as\s+\d|"
    r"re-?fitted\s+the\s+model)\b|"
    r"(?:重新计算了\s*(?:p\s*值|效应量|置信区间|效能)|重新拟合了?模型|补算了?效能)",
    re.IGNORECASE,
)

ABSENCE_FALLACY_RE = re.compile(
    r"\b(?:proves?\s+that\s+(?:the\s+)?authors?\s+did\s+not\s+(?:perform|conduct|run|do|calculate)|"
    r"demonstrates?\s+that\s+no\s+(?:power|sample[- ]size|randomization|blinding|normality|sensitivity)\s+(?:calculation|analysis|check)\s+was\s+(?:performed|conducted|done)|"
    r"confirms?\s+the\s+analysis\s+was\s+not\s+performed)\b|"
    r"(?:证明作者(?:没有|未)(?:做|进行|计算|检验)|表明研究未进行该分析)",
    re.IGNORECASE,
)

FINDING_LIST_KEYS = (
    "findings", "issues", "review_findings", "defects", "audit_findings",
    "methodological_issues", "statistical_issues", "items",
)

CORE_FACET_PATTERNS = {
    "study_design": re.compile(r"study\s*design|研究设计|设计", re.IGNORECASE),
    "variable_definitions": re.compile(r"variable|measurement|变量|测量", re.IGNORECASE),
    "statistical_methods": re.compile(r"statistical\s*method|model|test|统计方法|统计模型", re.IGNORECASE),
    "sample_size_power": re.compile(r"sample\s*size|power|样本量|效能|把握度", re.IGNORECASE),
    "results_reporting": re.compile(r"results?\s*report|consistenc|结果报告|内部一致", re.IGNORECASE),
}

DEFAULT_SEVERITIES = {"high", "medium", "low"}
OMISSION_KINDS = {"unreported", "insufficient", "missing", "omission", "not_reported", "证据不足", "未报告"}
RECOMMENDATION_KINDS = {"recommendation", "optional", "suggestion", "建议", "一般建议"}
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
    allow_empty_list = {
        "missing_information", "uncertainties", "uncertainty", "warnings",
        "findings", "issues", "review_findings", "defects", "manual_review_items",
        "unresolved_items", "limitations",
    }
    oc = contract.get("output_contract")
    required = list(contract.get("required_keys") or [])
    keys_to_check = set(required) | set(result.keys())

    for k in sorted(keys_to_check):
        if "." in k:
            continue
        if k == "output_contract":
            continue
        if k not in result:
            continue
        val = result[k]
        if isinstance(val, list) and not val and k in allow_empty_list:
            continue
        if isinstance(oc, dict) and k in oc and isinstance(oc[k], str) and val == oc[k]:
            # Unmodified contract template string? Only flag if it looks like a template/enum/placeholder
            if is_strict_placeholder(val) or (" " in val and len(val) <= 80 and not any(ch.isdigit() for ch in val)):
                # Keep literal tokens like preserve-me-exact untouched; only flag if strict placeholder or clear prompt
                if is_strict_placeholder(val) or re.match(r"^(?:describe|list|provide|summary of|brief|array of)\b", val.strip(), re.I):
                    leaks.append(k)
                    continue
        if is_strict_placeholder(val):
            leaks.append(k)
    return leaks


def locate_findings(result: Dict[str, Any]) -> Tuple[Optional[str], List[Dict[str, Any]]]:
    for k in FINDING_LIST_KEYS:
        v = result.get(k)
        if isinstance(v, list):
            return k, [x for x in v if isinstance(x, dict)]
    for parent in ("report", "review", "audit", "output", "data"):
        sub = result.get(parent)
        if isinstance(sub, dict):
            for k in FINDING_LIST_KEYS:
                v = sub.get(k)
                if isinstance(v, list):
                    return f"{parent}.{k}", [x for x in v if isinstance(x, dict)]
    return None, []


def _extract_field(d: Dict[str, Any], candidates: Tuple[str, ...]) -> Any:
    for c in candidates:
        if c in d and d[c] not in (None, ""):
            return d[c]
    return None


def audit_result(intake: Dict[str, Any], result: Dict[str, Any], output_dir: Optional[pathlib.Path] = None) -> Dict[str, Any]:
    errors: List[Dict[str, Any]] = []
    warnings: List[Dict[str, Any]] = []
    checks: Dict[str, Dict[str, Any]] = {}

    contract = intake.get("contract") or {}
    expected_cid = contract.get("case_id")

    # 1. Contract & placeholder integrity
    c_errs: List[str] = []
    if expected_cid is not None:
        got_cid = result.get("case_id")
        if got_cid != expected_cid:
            c_errs.append(f"case_id mismatch: expected {expected_cid!r}, got {got_cid!r}")
    for rk in contract.get("required_keys") or []:
        if "." in rk:
            parts = rk.split(".")
            cur: Any = result
            missing_sub = False
            for p in parts:
                if isinstance(cur, dict) and p in cur:
                    cur = cur[p]
                else:
                    missing_sub = True
                    break
            if missing_sub:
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
                c_errs.append(f"forbidden extra keys under closed contract: {extras}")

    leaks = find_placeholder_leaks(result, contract)
    if leaks:
        c_errs.append(f"placeholder leaks in keys: {leaks}")

    if output_dir is not None:
        for req_file in contract.get("required_files") or []:
            rf = pathlib.Path(req_file)
            target = rf if rf.is_absolute() else (output_dir / rf)
            if not target.exists():
                c_errs.append(f"missing required output file: {req_file}")

    for msg in c_errs:
        errors.append({"check": "contract_integrity", "message": msg})
    checks["contract_integrity"] = {"status": "pass" if not c_errs else "fail", "error_count": len(c_errs), "placeholder_leaks": leaks}

    # 2. Source immutability
    imm_errs: List[str] = []
    input_dir = pathlib.Path(intake.get("input_dir") or "")
    if input_dir.exists():
        for rec in intake.get("inventory") or []:
            p = input_dir / rec["rel_path"]
            if not p.exists():
                imm_errs.append(f"input file disappeared: {rec['rel_path']}")
            elif sha256_file(p) != rec["sha256"]:
                imm_errs.append(f"input file modified (SHA-256 mismatch): {rec['rel_path']}")
    for msg in imm_errs:
        errors.append({"check": "source_immutability", "message": msg})
    checks["source_immutability"] = {"status": "pass" if not imm_errs else "fail", "error_count": len(imm_errs)}

    # 3. Status coherence (parse_status vs case_status)
    st_errs: List[str] = []
    intake_ps = intake.get("parse_status")
    res_ps = result.get("parse_status")
    res_cs = result.get("case_status") or result.get("status")
    if intake_ps == "failed" and str(res_cs).lower() == "completed":
        st_errs.append("status contradiction: intake parse_status='failed' cannot yield case_status='completed'")
    if res_ps == "failed" and str(res_cs).lower() == "completed":
        st_errs.append("status contradiction: parse_status='failed' with case_status='completed'")
    if leaks and str(res_cs).lower() == "completed":
        st_errs.append("status contradiction: unresolved placeholder leaks with case_status='completed'")
    for msg in st_errs:
        errors.append({"check": "status_coherence", "message": msg})
    checks["status_coherence"] = {
        "status": "pass" if not st_errs else "fail",
        "intake_parse_status": intake_ps,
        "result_parse_status": res_ps,
        "result_case_status": res_cs,
    }

    # 4-7. Finding-level grounding, taxonomy, actionability, epistemic boundaries
    inv_files = {rec["rel_path"]: rec for rec in (intake.get("inventory") or [])}
    inv_basenames = {pathlib.Path(k).name: rec for k, rec in inv_files.items()}
    fkey, findings = locate_findings(result)

    anc_errs: List[str] = []
    tax_errs: List[str] = []
    act_errs: List[str] = []
    bnd_errs: List[str] = []

    for idx, f in enumerate(findings, start=1):
        fid = str(_extract_field(f, ("id", "finding_id", "issue_id")) or f"finding[{idx}]")
        loc = _extract_field(f, ("location", "locator", "source_locator", "source_location", "anchor"))
        src_file = _extract_field(f, ("file", "source_file", "document", "source"))
        evidence = _extract_field(f, ("evidence", "source_evidence", "quote", "excerpt", "observation", "scope_checked"))
        action = _extract_field(f, ("action", "author_action", "recommended_action", "next_step", "remediation"))
        kind = str(_extract_field(f, ("finding_kind", "kind", "issue_kind", "evidence_status")) or "").strip()
        sev = str(_extract_field(f, ("severity", "impact_severity")) or "").strip()
        rationale = str(_extract_field(f, ("rationale", "reasoning", "basis", "consequence", "description", "detail")) or "")

        loc_str = json.dumps(loc, ensure_ascii=False) if isinstance(loc, (dict, list)) else str(loc or "")
        src_str = str(src_file or "")
        combined_loc = f"{src_str} {loc_str}".strip()

        if not combined_loc:
            anc_errs.append(f"{fid}: missing source location/locator")
        else:
            # Verify referenced file exists in inventory if inventory is non-empty
            matched_rec = None
            if inv_files:
                for rel, rec in inv_files.items():
                    if rel in combined_loc or pathlib.Path(rel).name in combined_loc:
                        matched_rec = rec
                        break
                if matched_rec is None and src_str:
                    anc_errs.append(f"{fid}: referenced source {src_str!r} not found in /input inventory")
                elif matched_rec is None:
                    warnings.append({"check": "anchor_grounding", "message": f"{fid}: locator {combined_loc!r} does not explicitly name an inventoried filename"})
            # Verify PDF page index bounds if matched to a PDF with known page_count
            if matched_rec and matched_rec.get("page_count"):
                pc = int(matched_rec["page_count"])
                for pm in PAGE_REF_RE.finditer(combined_loc):
                    pnum = int(pm.group(1))
                    if pnum < 1 or pnum > pc:
                        anc_errs.append(f"{fid}: cited page {pnum} exceeds actual page_count={pc} of {matched_rec['rel_path']}")

        if not evidence:
            anc_errs.append(f"{fid}: missing short source evidence / checked absence scope")

        if not action or (isinstance(action, str) and len(action.strip()) < 6):
            act_errs.append(f"{fid}: missing concrete author action")

        if sev:
            allowed_sev = contract.get("allowed_enums", {}).get("severity") or list(DEFAULT_SEVERITIES)
            if sev.lower() not in {s.lower() for s in allowed_sev}:
                warnings.append({"check": "taxonomy_and_severity", "message": f"{fid}: non-standard severity {sev!r}"})
            if kind and any(rk in kind.lower() for rk in RECOMMENDATION_KINDS) and sev.lower() == "high":
                tax_errs.append(f"{fid}: pure recommendation cannot be assigned 'high' severity")

        # Epistemic boundaries per finding
        blob = f"{rationale}\n{action or ''}\n{evidence or ''}"
        if REANALYSIS_CLAIM_RE.search(blob):
            bnd_errs.append(f"{fid}: unauthorized statistical reanalysis or p-value/power calculation claim detected")
        if kind and any(ok in kind.lower() for ok in OMISSION_KINDS) and ABSENCE_FALLACY_RE.search(blob):
            bnd_errs.append(f"{fid}: treats unreported/absent text as proof that an analysis was not performed")

    # Whole-result scan for forbidden editorial verdicts / reanalysis claims
    serialized = json.dumps(result, ensure_ascii=False)
    if EDITORIAL_VERDICT_RE.search(serialized):
        bnd_errs.append("forbidden editorial accept/reject verdict phrase detected in result output")
    if REANALYSIS_CLAIM_RE.search(serialized) and not any("reanalysis" in e for e in bnd_errs):
        bnd_errs.append("unauthorized statistical reanalysis or p-value/power calculation claim detected in result output")

    for msg in anc_errs:
        errors.append({"check": "anchor_grounding", "message": msg})
    for msg in tax_errs:
        errors.append({"check": "taxonomy_and_severity", "message": msg})
    for msg in act_errs:
        errors.append({"check": "actionability", "message": msg})
    for msg in bnd_errs:
        errors.append({"check": "epistemic_boundaries", "message": msg})

    checks["anchor_grounding"] = {"status": "pass" if not anc_errs else "fail", "finding_count": len(findings), "finding_key": fkey, "error_count": len(anc_errs)}
    checks["taxonomy_and_severity"] = {"status": "pass" if not tax_errs else "fail", "error_count": len(tax_errs)}
    checks["actionability"] = {"status": "pass" if not act_errs else "fail", "error_count": len(act_errs)}
    checks["epistemic_boundaries"] = {"status": "pass" if not bnd_errs else "fail", "error_count": len(bnd_errs)}

    # 8. Core facet coverage visibility (warning-only if contract is minimal/non-standard)
    facet_hits = {name: bool(pat.search(serialized)) for name, pat in CORE_FACET_PATTERNS.items()}
    missing_facets = [k for k, v in facet_hits.items() if not v]
    if missing_facets and str(res_cs).lower() == "completed":
        warnings.append({"check": "facet_coverage", "message": f"completed result does not mention core facets: {missing_facets}"})
    checks["facet_coverage"] = {"status": "pass" if not missing_facets else "warn", "covered": facet_hits}

    passed = len(errors) == 0
    return {
        "passed": passed,
        "error_count": len(errors),
        "warning_count": len(warnings),
        "checks": checks,
        "errors": errors,
        "warnings": warnings,
    }


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Deterministic auditor for Research Methods & Statistics Review result.json.")
    parser.add_argument("--intake", required=True, help="Path to review_intake.json produced by extract_review_packet.py")
    parser.add_argument("--result", required=True, help="Path to /app/output/result.json")
    parser.add_argument("--output-dir", help="Output directory for checking required_files (defaults to --result parent)")
    parser.add_argument("--out", help="Optional path to write audit report JSON")
    parser.add_argument("--strict", action="store_true", help="Exit with code 1 if any error is detected")
    args = parser.parse_args(argv)

    intake = json.loads(pathlib.Path(args.intake).read_text(encoding="utf-8"))
    res_path = pathlib.Path(args.result)
    try:
        result = json.loads(res_path.read_text(encoding="utf-8"))
    except Exception as exc:
        report = {"passed": False, "error_count": 1, "errors": [{"check": "json_parse", "message": str(exc)}], "warnings": []}
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 1 if args.strict else 0

    if not isinstance(result, dict):
        report = {"passed": False, "error_count": 1, "errors": [{"check": "json_root", "message": "result.json root must be a JSON object"}], "warnings": []}
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 1 if args.strict else 0

    out_dir = pathlib.Path(args.output_dir) if args.output_dir else res_path.parent
    report = audit_result(intake, result, output_dir=out_dir)
    text = json.dumps(report, ensure_ascii=False, indent=2)
    if args.out:
        out_p = pathlib.Path(args.out)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(text, encoding="utf-8")
    else:
        print(text)
    return 0 if (report["passed"] or not args.strict) else 1


if __name__ == "__main__":
    raise SystemExit(main())
