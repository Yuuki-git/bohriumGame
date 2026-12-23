#!/usr/bin/env python3
"""Deterministic final audit gate for Paper Equation Audit results.

Run with:
  PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/audit_equation_result.py \
      --inventory /app/work/formula_inventory.json --result /app/output/result.json \
      [--calc-report /app/work/calc_report.json] [--strict]

Pure Python standard library only. Never writes bytecode.
"""

import sys

sys.dont_write_bytecode = True

import argparse
import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


PLACEHOLDER_EXACT_RE = re.compile(
    r"(?:\bTBD\b|\bTODO\b|\bFIXME\b|\bXXX\b|REPLACE_ME|\[insert\s+[^\]]+\]|\[placeholder[^\]]*\]|synthetic-eq-1|Synthetic illustration only|\btoy-2\b)",
    re.IGNORECASE,
)

ANGLE_PLACEHOLDER_RE = re.compile(r"<([a-zA-Z_][a-zA-Z0-9_\-\s]{1,32})>")

ALLOWED_XML_MATHML_TAGS = {
    "math", "mrow", "mi", "mn", "mo", "mtext", "mspace", "mstyle", "mpadded", "mphantom",
    "mfrac", "msub", "msup", "msubsup", "mmultiscripts", "mprescripts", "none",
    "msqrt", "mroot", "mover", "munder", "munderover", "mfenced", "mtable", "mtr",
    "mlabeledtr", "mtd", "semantics", "annotation", "annotation-xml", "menclose",
    "disp-formula", "inline-formula", "formula", "equation", "label", "tex-math",
    "article", "body", "sec", "section", "title", "p", "para", "table", "tr", "td", "th",
    "sub", "sup", "italic", "bold", "xref", "alternatives", "caption", "fig",
}

RAW_XML_FIELD_HINTS = {
    "raw_mathml", "mathml", "mathml_snippet", "source_xml", "xml_snippet", "xml_node",
    "source_representation", "raw_xml", "xml_path",
}

VALID_PARSE_STATUSES = {"ok", "partial", "failed"}
VALID_CASE_STATUSES = {"completed", "partial", "blocked", "failed", "insufficient_evidence"}

PROVENANCE_KEYWORDS = (
    "explicit", "source", "paper", "inference", "context", "standard", "notation",
    "convention", "unknown", "unreported", "not reported", "derived", "author",
)

INSUFFICIENT_MARKERS = (
    "insufficient_evidence", "not_computable", "not computable", "partial",
    "missing", "absent", "not reported", "unavailable", "no formula", "cannot be derived",
)


def is_json_schema(spec: Any) -> bool:
    if not isinstance(spec, dict):
        return False
    return (
        ("properties" in spec and isinstance(spec["properties"], dict))
        or ("required" in spec and isinstance(spec["required"], list))
        or ("type" in spec and spec["type"] in ("object", "array", "string", "number", "integer", "boolean"))
    )


def check_json_type(val: Any, expected: Any) -> bool:
    if isinstance(expected, list):
        return any(check_json_type(val, t) for t in expected)
    if expected == "null":
        return val is None
    if expected == "string":
        return isinstance(val, str)
    if expected == "number":
        return isinstance(val, (int, float)) and not isinstance(val, bool)
    if expected == "integer":
        return isinstance(val, int) and not isinstance(val, bool)
    if expected == "boolean":
        return isinstance(val, bool)
    if expected == "array":
        return isinstance(val, list)
    if expected == "object":
        return isinstance(val, dict)
    return True


def validate_contract(result: Any, contract: Any, path: str, errors: List[str], warnings: List[str]) -> None:
    if contract is None:
        return

    # 1. List of required top-level key names
    if isinstance(contract, list):
        if not isinstance(result, dict):
            errors.append(f"Contract expects object at {path}, got {type(result).__name__}")
            return
        for key in contract:
            if isinstance(key, str) and key not in result:
                errors.append(f"Missing required output_contract key: {path}.{key}")
        return

    if not isinstance(contract, dict):
        return

    # 2. JSON Schema object
    if is_json_schema(contract):
        expected_type = contract.get("type")
        if expected_type and result is not None and not check_json_type(result, expected_type):
            errors.append(f"Type mismatch at {path}: expected {expected_type}, got {type(result).__name__}")
            return
        if "enum" in contract and isinstance(contract["enum"], list):
            if result not in contract["enum"]:
                errors.append(f"Value at {path}={result!r} not in allowed enum {contract['enum']}")
        if isinstance(result, dict):
            props = contract.get("properties") if isinstance(contract.get("properties"), dict) else {}
            req = contract.get("required") if isinstance(contract.get("required"), list) else []
            for rk in req:
                if rk not in result:
                    errors.append(f"Missing required schema property: {path}.{rk}")
            for k, subspec in props.items():
                if k in result:
                    validate_contract(result[k], subspec, f"{path}.{k}", errors, warnings)
            if contract.get("additionalProperties") is False and props:
                extra = [k for k in result.keys() if k not in props]
                if extra:
                    errors.append(f"Unexpected additionalProperties at {path}: {extra}")
        elif isinstance(result, list) and "items" in contract and isinstance(contract["items"], dict):
            for idx, elem in enumerate(result):
                validate_contract(elem, contract["items"], f"{path}[{idx}]", errors, warnings)
        return

    # 3. Dict-template contract style: {"case_id": "string", "equations": [...], ...}
    if not isinstance(result, dict):
        errors.append(f"Contract expects object at {path}, got {type(result).__name__}")
        return
    for key, tmpl in contract.items():
        if key not in result:
            errors.append(f"Missing required output_contract key: {path}.{key}")
            continue
        val = result[key]
        if isinstance(tmpl, dict):
            if val is not None and not isinstance(val, dict):
                errors.append(f"Expected object at {path}.{key}, got {type(val).__name__}")
            elif isinstance(val, dict) and tmpl:
                validate_contract(val, tmpl, f"{path}.{key}", errors, warnings)
        elif isinstance(tmpl, list):
            if val is not None and not isinstance(val, list):
                errors.append(f"Expected list at {path}.{key}, got {type(val).__name__}")


def scan_placeholders(obj: Any, path: str, key_name: str, errors: List[str]) -> None:
    if isinstance(obj, dict):
        for k, v in obj.items():
            scan_placeholders(v, f"{path}.{k}", str(k).lower(), errors)
    elif isinstance(obj, list):
        for i, item in enumerate(obj):
            scan_placeholders(item, f"{path}[{i}]", key_name, errors)
    elif isinstance(obj, str):
        s = obj.strip()
        if s == "...":
            errors.append(f"Placeholder ellipsis '...' leaked at {path}")
            return
        m = PLACEHOLDER_EXACT_RE.search(obj)
        if m:
            errors.append(f"Placeholder token {m.group(0)!r} leaked at {path}")
            return
        # Check angle-bracket template placeholders outside raw XML/MathML fields
        if key_name not in RAW_XML_FIELD_HINTS and "<math" not in obj and "</" not in obj:
            for am in ANGLE_PLACEHOLDER_RE.finditer(obj):
                inner = am.group(1).strip()
                tag_head = inner.split()[0].lower()
                if tag_head in ALLOWED_XML_MATHML_TAGS:
                    continue
                if any(w in inner.lower() for w in (
                    "fill", "insert", "todo", "tbd", "placeholder", "your", "case_id",
                    "equation_id", "value", "unit", "anchor", "latex", "path", "name",
                )) or "_" in inner:
                    errors.append(f"Template angle-bracket placeholder {am.group(0)!r} leaked at {path}")
                    break


def find_equation_records(result: Dict[str, Any]) -> List[Tuple[str, Dict[str, Any]]]:
    found: List[Tuple[str, Dict[str, Any]]] = []
    list_keys = ("equations", "equation_records", "formulas", "formula_records", "parsed_equations")
    for k in list_keys:
        val = result.get(k)
        if isinstance(val, list):
            for idx, item in enumerate(val):
                if isinstance(item, dict):
                    found.append((f"$.{k}[{idx}]", item))
    if isinstance(result.get("equation_record"), dict):
        found.append(("$.equation_record", result["equation_record"]))
    # Also inspect one level down (e.g. result["analysis"]["equations"])
    for k, v in result.items():
        if isinstance(v, dict):
            for lk in list_keys:
                sub = v.get(lk)
                if isinstance(sub, list):
                    for idx, item in enumerate(sub):
                        if isinstance(item, dict):
                            found.append((f"$.{k}.{lk}[{idx}]", item))
    return found


def find_numeric_checks(obj: Any, path: str = "$") -> List[Tuple[str, Dict[str, Any]]]:
    checks: List[Tuple[str, Dict[str, Any]]] = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            kl = k.lower()
            if kl in ("numeric_checks", "calculation_checks", "calculations", "verification_checks") and isinstance(v, list):
                for idx, item in enumerate(v):
                    if isinstance(item, dict):
                        checks.append((f"{path}.{k}[{idx}]", item))
            elif kl in ("numeric_check", "calculation_check", "verification") and isinstance(v, dict):
                checks.append((f"{path}.{k}", v))
            elif isinstance(v, (dict, list)):
                checks.extend(find_numeric_checks(v, f"{path}.{k}"))
    elif isinstance(obj, list):
        for idx, item in enumerate(obj):
            if isinstance(item, (dict, list)):
                checks.extend(find_numeric_checks(item, f"{path}[{idx}]"))
    return checks


def audit_equation_records(
    records: List[Tuple[str, Dict[str, Any]]],
    inventory: Dict[str, Any],
    errors: List[str],
    warnings: List[str],
) -> None:
    inv_by_id: Dict[str, Dict[str, Any]] = {}
    for f in inventory.get("formulas", []):
        if isinstance(f, dict):
            for cid in [f.get("formula_id")] + list(f.get("all_ids") or []):
                if cid:
                    inv_by_id[str(cid)] = f

    for rpath, rec in records:
        eq_id = rec.get("equation_id") or rec.get("formula_id") or rec.get("id")
        anchor = (
            rec.get("source_anchor") or rec.get("anchor") or rec.get("source_location")
            or rec.get("evidence_anchor") or rec.get("xml_path") or rec.get("source_id")
        )
        latex = (
            rec.get("latex") or rec.get("formula_latex") or rec.get("reconstructed_latex")
            or rec.get("expression") or rec.get("structured_expression")
        )

        if not anchor or not str(anchor).strip():
            errors.append(f"Equation record at {rpath} (id={eq_id!r}) is missing a source anchor.")
        if not latex or not str(latex).strip():
            errors.append(f"Equation record at {rpath} (id={eq_id!r}) is missing reconstructed LaTeX/structured expression.")
        elif eq_id and str(eq_id) in inv_by_id:
            inv_f = inv_by_id[str(eq_id)]
            stags = set(inv_f.get("structure_tags") or [])
            lstr = str(latex)
            if "mfrac" in stags and r"\frac" not in lstr and r"\binom" not in lstr:
                errors.append(
                    f"Possible flattened MathML at {rpath} (id={eq_id!r}): source MathML contains <mfrac> but LaTeX lacks \\frac."
                )
            if ("msub" in stags or "msubsup" in stags) and "_" not in lstr:
                errors.append(
                    f"Possible flattened MathML at {rpath} (id={eq_id!r}): source MathML contains <msub>/<msubsup> but LaTeX lacks '_'."
                )
            if ("msup" in stags or "msubsup" in stags) and "^" not in lstr and "'" not in lstr:
                errors.append(
                    f"Possible flattened MathML at {rpath} (id={eq_id!r}): source MathML contains <msup>/<msubsup> but LaTeX lacks '^'."
                )
            if ("msqrt" in stags or "mroot" in stags) and r"\sqrt" not in lstr:
                warnings.append(
                    f"Source MathML at {rpath} (id={eq_id!r}) contains <msqrt>/<mroot> but LaTeX lacks \\sqrt."
                )

        vars_list = rec.get("variables") or rec.get("symbols") or rec.get("variable_table")
        if isinstance(vars_list, list):
            for vidx, v in enumerate(vars_list):
                if not isinstance(v, dict):
                    continue
                vpath = f"{rpath}.variables[{vidx}]"
                sym = v.get("symbol") or v.get("name")
                prov = v.get("provenance") or v.get("evidence_level") or v.get("definition_source")
                vanchor = v.get("evidence_anchor") or v.get("source_anchor") or v.get("anchor")
                meaning = str(v.get("meaning") or v.get("definition") or "").lower()
                if not sym:
                    errors.append(f"Variable entry missing symbol at {vpath}")
                if not prov:
                    warnings.append(f"Variable {sym!r} missing provenance label at {vpath}")
                elif not any(kw in str(prov).lower() for kw in PROVENANCE_KEYWORDS):
                    warnings.append(f"Unrecognized provenance label {prov!r} for {sym!r} at {vpath}")
                if not vanchor and "not reported" not in meaning and "unknown" not in meaning:
                    warnings.append(f"Variable {sym!r} has definition but no source anchor at {vpath}")


def audit_result(
    inventory_path: Path,
    result_path: Path,
    calc_report_path: Optional[Path] = None,
) -> Dict[str, Any]:
    errors: List[str] = []
    warnings: List[str] = []

    if not inventory_path.is_file():
        return {"ok": False, "errors": [f"Inventory file not found: {inventory_path}"], "warnings": []}
    if not result_path.is_file():
        return {"ok": False, "errors": [f"Result file not found: {result_path}"], "warnings": []}

    try:
        inventory = json.loads(inventory_path.read_text(encoding="utf-8"))
    except Exception as exc:
        return {"ok": False, "errors": [f"Invalid JSON in inventory: {exc}"], "warnings": []}

    try:
        result = json.loads(result_path.read_text(encoding="utf-8"))
    except Exception as exc:
        return {"ok": False, "errors": [f"Invalid JSON in result: {exc}"], "warnings": []}

    if not isinstance(result, dict):
        return {"ok": False, "errors": [f"Result root must be a JSON object, got {type(result).__name__}"], "warnings": []}

    # 1. Exact case_id match
    expected_case_id = inventory.get("case_id")
    if expected_case_id is not None:
        actual_case_id = result.get("case_id")
        if actual_case_id is None:
            errors.append(f"Missing case_id in result.json (expected {expected_case_id!r})")
        elif str(actual_case_id) != str(expected_case_id):
            errors.append(f"case_id mismatch: result has {actual_case_id!r}, expected {expected_case_id!r}")

    # 2. Output contract preservation
    contract = inventory.get("output_contract")
    if contract is not None:
        validate_contract(result, contract, "$", errors, warnings)

    # 3. Placeholder leak scan
    scan_placeholders(result, "$", "", errors)

    # 4. parse_status vs case_status consistency
    parse_status = result.get("parse_status")
    case_status = result.get("case_status")
    if parse_status is not None and str(parse_status).lower() not in VALID_PARSE_STATUSES:
        warnings.append(f"Non-standard parse_status value: {parse_status!r}")
    if case_status is not None and str(case_status).lower() not in VALID_CASE_STATUSES:
        warnings.append(f"Non-standard case_status value: {case_status!r}")

    missing_branch = bool(inventory.get("missing_formula_branch", False))
    has_pdf_files = bool(inventory.get("has_pdf_files", False))
    rec_parse = inventory.get("recommended_parse_status")

    result_text_lower = json.dumps(result, ensure_ascii=False).lower()
    numeric_checks = find_numeric_checks(result)
    eq_records = find_equation_records(result)

    if missing_branch:
        if rec_parse == "ok" and parse_status is not None and str(parse_status).lower() == "failed":
            errors.append(
                "Missing-formula branch has readable source material: parse_status must be 'ok', not 'failed'."
            )
        pdf_visual_override = has_pdf_files and len(eq_records) > 0
        if not pdf_visual_override:
            if case_status is not None and str(case_status).lower() == "completed":
                errors.append(
                    "Missing-formula branch detected in inventory: case_status must NOT be 'completed' for uncomputable formula tasks (use 'partial' or 'insufficient_evidence')."
                )
            if not any(tok in result_text_lower for tok in INSUFFICIENT_MARKERS):
                errors.append(
                    "Missing-formula branch result does not explicitly report partial/insufficient_evidence/missing formula boundary."
                )
            for cpath, chk in numeric_checks:
                cst = str(chk.get("status") or "").lower()
                if cst in ("passed", "verified", "matched", "computed", "ok"):
                    errors.append(
                        f"Fabricated calculation claim on missing-formula branch at {cpath}: status={chk.get('status')!r}"
                    )
        else:
            warnings.append(
                "No XML/LaTeX formula nodes were found, but equation records were populated alongside supplied PDF(s); confirm every equation appears verbatim in the PDF and was not inferred from outputs."
            )

    # 5. Zero-substitution fabrication scan on numeric checks
    for cpath, chk in numeric_checks:
        cst = str(chk.get("status") or "").lower()
        missing_vars = chk.get("missing_variables")
        if isinstance(missing_vars, list) and missing_vars and cst in ("passed", "verified", "matched", "computed"):
            errors.append(
                f"Calculation at {cpath} lists missing_variables={missing_vars} but claims status={chk.get('status')!r}."
            )
        vaudit = chk.get("variable_audit") or chk.get("inputs")
        if isinstance(vaudit, dict):
            for vname, vinfo in vaudit.items():
                if isinstance(vinfo, dict):
                    vst = str(vinfo.get("status") or vinfo.get("provenance") or "").lower()
                    if any(m in vst for m in ("missing", "unknown", "unreported")) and vinfo.get("value") == 0 and cst in ("passed", "verified", "computed"):
                        errors.append(
                            f"Possible zero-substitution of missing variable {vname!r} at {cpath}."
                        )

    # 6. Equation records audit
    if eq_records:
        audit_equation_records(eq_records, inventory, errors, warnings)
    elif inventory.get("has_formula_nodes"):
        warnings.append(
            "Inventory contains formula nodes, but no standard equation_records/equations/formulas list was found at top level of result.json."
        )

    # 7. Cross-check against calc_report.json if provided
    if calc_report_path is not None:
        if not calc_report_path.is_file():
            warnings.append(f"Specified calc_report not found: {calc_report_path}")
        else:
            try:
                creport = json.loads(calc_report_path.read_text(encoding="utf-8"))
                by_id = {
                    str(r.get("check_id")): r
                    for r in (creport.get("results") or [])
                    if isinstance(r, dict) and r.get("check_id")
                }
                for cpath, chk in numeric_checks:
                    cid = str(chk.get("check_id") or "")
                    if cid and cid in by_id:
                        actual_st = str(by_id[cid].get("status") or "").lower()
                        claimed_st = str(chk.get("status") or "").lower()
                        if actual_st == "not_computable" and claimed_st in ("passed", "verified", "matched", "computed"):
                            errors.append(
                                f"Result at {cpath} claims {claimed_st!r} for check_id={cid!r}, but calc_report recorded 'not_computable'."
                            )
                        if actual_st == "discrepancy" and claimed_st in ("passed", "verified", "matched"):
                            errors.append(
                                f"Result at {cpath} claims {claimed_st!r} for check_id={cid!r}, but calc_report recorded 'discrepancy'."
                            )
            except Exception as exc:
                warnings.append(f"Could not parse calc_report {calc_report_path}: {exc}")

    return {
        "ok": len(errors) == 0,
        "case_id": result.get("case_id"),
        "missing_formula_branch": missing_branch,
        "equation_records_audited": len(eq_records),
        "numeric_checks_audited": len(numeric_checks),
        "error_count": len(errors),
        "warning_count": len(warnings),
        "errors": errors,
        "warnings": warnings,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit final result.json against formula_inventory.json and contract.")
    parser.add_argument("--inventory", required=True, help="Path to /app/work/formula_inventory.json")
    parser.add_argument("--result", required=True, help="Path to /app/output/result.json")
    parser.add_argument("--calc-report", default=None, help="Optional path to /app/work/calc_report.json")
    parser.add_argument("--strict", action="store_true", help="Treat warnings as failures (exit code 1)")
    args = parser.parse_args()

    report = audit_result(
        inventory_path=Path(args.inventory),
        result_path=Path(args.result),
        calc_report_path=Path(args.calc_report) if args.calc_report else None,
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if not report["ok"]:
        return 1
    if args.strict and report["warning_count"] > 0:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
