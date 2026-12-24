#!/usr/bin/env python3
"""Deterministic statistical-result & output_contract auditor.

Validates /app/output/result.json against /app/work/stats_intake.json:
  1. Strict JSON validity (no NaN/Infinity constants)
  2. Exact case_id match & full output_contract compliance
  3. Zero placeholder/TBD/template leaks (safe on p < 0.05 & intervals [0, 1])
  4. Mathematical validity (0<=p<=1, p_adj>=p_raw, ci_low<=est<=ci_high, -1<=r<=1, n>=0)
  5. Source-file immutability (SHA-256 unchanged) & honest parse_status vs case_status
  6. Statistical fallacy & reporting guards (null-to-equivalence fallacy, causal overclaim
     warning, p-without-effect-size/CI warning, provenance & uncertainty disclosure)

Usage:
  PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/audit_stats_result.py \
      --intake /app/work/stats_intake.json --result /app/output/result.json [--strict]
"""
from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse
import hashlib
import json
import math
import re
from pathlib import Path
from typing import Any

COMPLETED = {"completed", "complete", "success", "succeeded", "done", "ok"}
PLACEHOLDER_RE = re.compile(
    r"(?<![A-Za-z0-9_])(?:TBD|TODO|FIXME|PLACEHOLDER|UNFILLED)(?![A-Za-z0-9_])"
    r"|\{\{[^{}]{1,60}\}\}"
    r"|<\s*(?:TBD|TODO|VALUE|METRIC|CASE_ID|SUMMARY|PATH|STRING|FILL[^<>]{0,30})\s*>"
    r"|(?:待补充|待填写|待计算|占位符|请填写)",
    re.I,
)
NULL_PROOF_RE = re.compile(
    r"(?:proves?\s+(?:no\s+(?:effect|difference)|the\s+null|equivalence)"
    r"|confirms?\s+(?:no\s+(?:effect|difference)|equivalence)"
    r"|证明(?:无差异|没有差异|等价|零假设成立))",
    re.I,
)
EQUIV_MENTION_RE = re.compile(r"(?:TOST|equivalence\s+test|non-inferiority|等效检验|非劣效)", re.I)
CAUSAL_CLAIM_RE = re.compile(r"(?:\bproves?\s+caus(?:al|ation)|\bcauses?\b|\b导致了|\b证明.*因果)", re.I)
RANDOMIZED_RE = re.compile(r"(?:randomiz|RCT|随机对照|随机分配|experimental\s+intervention)", re.I)
PVAL_KEY_RE = re.compile(r"(?:^|_)(?:p_?val(?:ue)?|q_?val(?:ue)?|p_?adj(?:usted)?|fdr|bonferroni_?p|holm_?p)(?:$|_)", re.I)
CORR_KEY_RE = re.compile(r"(?:^|_)(?:pearson_?r|spearman_?rho|kendall_?tau|corr(?:elation)?)(?:$|_)", re.I)
NONNEG_KEY_RE = re.compile(r"(?:^|_)(?:sample_?size|row_?count|n_?rows|sd|std_?dev|variance|iqr|chi2|df)(?:$|_)", re.I)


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
        return None, [f"Missing JSON file: {path}"]
    bad: list[str] = []

    def _bad_const(tok: str) -> Any:
        bad.append(tok)
        return None

    try:
        obj = json.loads(path.read_text(encoding="utf-8"), parse_constant=_bad_const)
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


def walk_audit(obj: Any, path: str, errors: list[str], warnings: list[str], state: dict[str, Any]) -> None:
    if isinstance(obj, str):
        if PLACEHOLDER_RE.search(obj) or obj.strip() in {"...", "???"}:
            errors.append(f"Placeholder leak at {path}: {obj[:80]!r}")
        if NULL_PROOF_RE.search(obj):
            state["null_proof_hits"].append((path, obj[:120]))
        if EQUIV_MENTION_RE.search(obj):
            state["has_equiv_test"] = True
        if CAUSAL_CLAIM_RE.search(obj):
            state["causal_hits"].append((path, obj[:120]))
        if RANDOMIZED_RE.search(obj):
            state["has_randomized_mention"] = True
        for tok in state["provenance_tokens"]:
            if tok and tok in obj:
                state["provenance_hits"].add(tok)
        return
    if isinstance(obj, list):
        for i, v in enumerate(obj):
            walk_audit(v, f"{path}[{i}]", errors, warnings, state)
        return
    if isinstance(obj, dict):
        # Check CI consistency on dict
        ci_pair = None
        for lo_k, hi_k in (("ci_low", "ci_high"), ("ci_lower", "ci_upper"), ("lower", "upper"), ("ci95_low", "ci95_high")):
            if isinstance(obj.get(lo_k), (int, float)) and isinstance(obj.get(hi_k), (int, float)) and not isinstance(obj[lo_k], bool):
                ci_pair = (float(obj[lo_k]), float(obj[hi_k]), lo_k, hi_k)
                break
        if ci_pair is None:
            for k, v in obj.items():
                if "ci" in k.lower() and isinstance(v, list) and len(v) == 2 and all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in v):
                    ci_pair = (float(v[0]), float(v[1]), f"{k}[0]", f"{k}[1]")
                    break
        if ci_pair is not None:
            state["has_ci"] = True
            lo, hi, lk, hk = ci_pair
            if lo > hi + 1e-9:
                errors.append(f"Inverted confidence interval at {path}: {lk}={lo} > {hk}={hi}")
            for est_k in ("estimate", "mean_diff", "effect", "effect_size", "cohens_d", "hedges_g", "r", "odds_ratio"):
                ev = obj.get(est_k)
                if isinstance(ev, (int, float)) and not isinstance(ev, bool):
                    if ev < lo - 1e-6 or ev > hi + 1e-6:
                        errors.append(f"Point estimate {est_k}={ev} outside CI [{lo}, {hi}] at {path}")
                    break

        # Check adjusted p >= raw p on same object
        p_raw = obj.get("p_raw") if isinstance(obj.get("p_raw"), (int, float)) else obj.get("p_value")
        p_adj = obj.get("p_adj") if isinstance(obj.get("p_adj"), (int, float)) else obj.get("p_adjusted")
        if isinstance(p_raw, (int, float)) and isinstance(p_adj, (int, float)) and not isinstance(p_raw, bool) and not isinstance(p_adj, bool):
            if float(p_adj) < float(p_raw) - 1e-9:
                errors.append(f"Adjusted p-value ({p_adj}) < raw p-value ({p_raw}) at {path}")

        for k, v in obj.items():
            kl = k.lower()
            if any(t in kl for t in ("effect_size", "cohens_d", "hedges_g", "cliffs_delta", "cramers_v", "odds_ratio", "r2", "eta_squared")):
                state["has_effect_size"] = True
            if any(t in kl for t in ("limitation", "uncertaint", "caveat", "assumption", "blocker", "warning")) and v:
                state["has_uncertainty"] = True
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                fv = float(v)
                if not math.isfinite(fv):
                    errors.append(f"Non-finite number at {path}.{k}: {v}")
                elif PVAL_KEY_RE.search(k):
                    state["has_pval"] = True
                    if fv < 0.0 or fv > 1.0:
                        errors.append(f"Out-of-range p-value at {path}.{k}: {fv} (must be in [0, 1])")
                elif CORR_KEY_RE.search(k):
                    if fv < -1.0 - 1e-9 or fv > 1.0 + 1e-9:
                        errors.append(f"Out-of-range correlation at {path}.{k}: {fv} (must be in [-1, 1])")
                elif NONNEG_KEY_RE.search(k) or kl == "n":
                    if fv < 0:
                        errors.append(f"Negative count/dispersion at {path}.{k}: {fv}")
            walk_audit(v, f"{path}.{k}", errors, warnings, state)


def audit(intake_path: Path, result_path: Path) -> dict[str, Any]:
    intake, i_errs = load_strict_json(intake_path)
    result, r_errs = load_strict_json(result_path)
    errors: list[str] = list(i_errs) + list(r_errs)
    warnings: list[str] = []

    if not isinstance(intake, dict) or not isinstance(result, dict):
        return {"ok": False, "errors": errors or ["Intake and result must be JSON objects"], "warnings": warnings, "verification": {}}

    # 1. case_id
    exp_cid = intake.get("case_id")
    cid_ok = True
    if exp_cid is not None and str(result.get("case_id")) != str(exp_cid):
        cid_ok = False
        errors.append(f"case_id mismatch: expected {exp_cid!r}, got {result.get('case_id')!r}")

    # 2. output_contract
    contract_ok = check_contract(result, intake.get("output_contract"), errors)

    # 3. Walk placeholders, math validity, fallacies, provenance
    prov_tokens: set[str] = set()
    for item in intake.get("inventory", []):
        rel = item.get("rel_path", "")
        if rel and Path(rel).name.lower() not in ("case.json", "task.md"):
            prov_tokens.add(Path(rel).name)
    state: dict[str, Any] = {
        "provenance_tokens": prov_tokens,
        "provenance_hits": set(),
        "null_proof_hits": [],
        "has_equiv_test": False,
        "causal_hits": [],
        "has_randomized_mention": False,
        "has_pval": False,
        "has_effect_size": False,
        "has_ci": False,
        "has_uncertainty": False,
    }
    err_before_walk = len(errors)
    walk_audit(result, "$", errors, warnings, state)
    no_placeholders = not any("Placeholder leak" in e for e in errors[err_before_walk:])
    math_valid = not any(
        any(tag in e for tag in ("Out-of-range", "Inverted confidence", "Point estimate", "Adjusted p-value", "Non-finite", "Negative count"))
        for e in errors[err_before_walk:]
    )

    # Fallacy guards
    fallacy_ok = True
    if state["null_proof_hits"] and not state["has_equiv_test"]:
        fallacy_ok = False
        errors.append(f"Null-to-equivalence fallacy without equivalence test at {state['null_proof_hits'][0][0]}")
    if state["causal_hits"] and not state["has_randomized_mention"]:
        warnings.append(f"Causal phrasing detected without randomized/experimental design evidence at {state['causal_hits'][0][0]}")
    if state["has_pval"] and not (state["has_effect_size"] or state["has_ci"]):
        warnings.append("p-value reported without accompanying effect size or confidence interval")

    # 4. Source immutability
    sources_ok = True
    inp_dir = Path(intake.get("input_dir", ""))
    if inp_dir.is_dir():
        for item in intake.get("inventory", []):
            rel, exp_h = item.get("rel_path"), item.get("sha256")
            if rel and exp_h:
                cur_h = sha256_file(inp_dir / rel)
                if cur_h != exp_h:
                    sources_ok = False
                    errors.append(f"Source file modified after intake: {rel}")

    # 5. Status consistency
    status_ok = True
    p_stat = str(intake.get("parse_status", "ok")).lower()
    r_pstat = str(result.get("parse_status", "")).lower()
    r_cstat = str(result.get("case_status", result.get("status", ""))).lower()
    if p_stat in ("failed", "partial") and r_pstat == "ok":
        status_ok = False
        errors.append(f"Dishonest parse_status='ok' when intake parse_status='{p_stat}'")
    if p_stat == "failed" and r_cstat in COMPLETED:
        status_ok = False
        errors.append("Dishonest completed status when critical input parsing failed")
    if p_stat != "ok" and not state["has_uncertainty"]:
        errors.append("Missing uncertainty/limitation disclosure when intake reported input errors")
    if r_cstat in COMPLETED and prov_tokens and not state["provenance_hits"]:
        errors.append("Completed result cites zero profiled source files")

    return {
        "ok": len(errors) == 0,
        "case_id": result.get("case_id"),
        "verification": {
            "json_valid": len(i_errs) == 0 and len(r_errs) == 0,
            "case_id_match": cid_ok,
            "output_contract_valid": contract_ok,
            "no_placeholder_leaks": no_placeholders,
            "math_validity": math_valid,
            "fallacy_guards": fallacy_ok,
            "sources_unchanged": sources_ok,
            "status_consistent": status_ok,
            "uncertainty_disclosed": state["has_uncertainty"],
        },
        "errors": errors,
        "warnings": warnings,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Audit statistical analysis result.json against stats_intake.json.")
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
