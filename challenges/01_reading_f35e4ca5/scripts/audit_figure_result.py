#!/usr/bin/env python3
"""Deterministic final audit gate for Scientific Figure Evidence results.

Run with:
  PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/audit_figure_result.py \
      --digest /app/work/figure_case_digest.json --result /app/output/result.json [--strict]

Pure Python standard library only. Never writes bytecode.
Validates:
  (a) Exact case_id, output_contract preservation (dict/list/JSON Schema), valid status enum, zero placeholders;
  (b) Coverage of EVERY required_actual_image_file and EVERY required_literal_source_table_id;
  (c) Claims schema (kind, evidence, source_id, location) and live source_id anchor resolution;
  (d) Literal numeric fidelity against extracted source tables (flags mutated numbers & missing-cell-to-0 conversions),
      honest visual-inspection disclosure, and answered-vs-partial boundary for unprovided_objects.
"""

import sys

sys.dont_write_bytecode = True

import argparse
import json
import math
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple


DEFAULT_STATUS_ENUM = ["answered", "partial", "insufficient_evidence", "input_error"]

PLACEHOLDER_EXACT_RE = re.compile(
    r"(?:\bTBD\b|\bTODO\b|\bFIXME\b|\bXXX\b|REPLACE_ME|\[insert\s+[^\]]+\]|\[placeholder[^\]]*\]"
    r"|SYNTHETIC-FIG-CASE|synthetic illustration only|本次输入中的实际|只根据本次任务与材料得到的)",
    re.IGNORECASE,
)

ANGLE_PLACEHOLDER_RE = re.compile(r"<([a-zA-Z_\u4e00-\u9fff][a-zA-Z0-9_\-\s\u4e00-\u9fff]{1,40})>")

ANGLE_PLACEHOLDER_KEYWORDS = (
    "fill", "insert", "todo", "tbd", "placeholder", "your", "case_id", "table_id",
    "source_id", "paragraph_id", "value", "unit", "anchor", "path", "name",
    "合同", "本次", "实际", "字段", "占位",
)

ALLOWED_HTML_XML_TAGS = {
    "table", "thead", "tbody", "tr", "th", "td", "sub", "sup", "br", "p", "caption",
    "i", "b", "em", "strong", "span", "div", "fig", "label", "math", "mi", "mn", "mo",
}

NUMERIC_TOKEN_RE = re.compile(
    r"(?<![A-Za-z0-9_])[-+]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?:[eE][-+]?\d+)?%?"
)

VISUAL_CLAIM_KINDS = {
    "visually_observed", "visual_observation", "visual_reading", "digitized_estimate",
    "digitized_reading", "pixel_reading", "pixel_estimate", "image_observation",
}

DIRECT_TABLE_CLAIM_KINDS = {
    "directly_reported", "direct_report", "literal_table", "table_value",
    "table_cell", "reported_value", "direct_table", "literal_value",
}

MISSING_STATUS_MARKERS = (
    "missing", "not reported", "not_reported", "unreported", "absent", "na", "n/a", "nd", "nr", "blank",
)

UNPROVIDED_GAP_MARKERS = (
    "unprovided", "not supplied", "not provided", "absent", "missing pixel", "pixels not",
    "未提供", "未给", "缺少像素", "无像素", "未列于实际图片", "缺口", "仅文字", "仅有图注",
)

STRUCTURAL_NUM_PREFIX_RE = re.compile(
    r"(?:table|fig(?:ure)?\.?|panel|row|col(?:umn)?|page|p\.|section|sec\.|eq(?:uation)?\.?|id|#|表|图|第)\s*$",
    re.IGNORECASE,
)

PROSE_COUNT_SUFFIX_RE = re.compile(
    r"^\s*(?:rows?|cols?|columns?|groups?|samples?|conditions?|series|panels?|items?|entries|lines?|footnotes?|tables?|figures?|行|列|组|个|项|条)\b",
    re.IGNORECASE,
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


def parse_pipe_enum(spec_str: Any) -> Optional[List[str]]:
    if isinstance(spec_str, str) and "|" in spec_str:
        toks = [t.strip() for t in spec_str.split("|") if t.strip()]
        if len(toks) >= 2 and all(re.fullmatch(r"[A-Za-z0-9_\-]+", t) for t in toks):
            return toks
    return None


def validate_contract(result: Any, contract: Any, path: str, errors: List[str], warnings: List[str]) -> None:
    if contract is None:
        return

    # 1. List of required keys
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

    # 2. JSON Schema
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

    # 3. Dict-template contract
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
        elif isinstance(tmpl, str):
            enum_vals = parse_pipe_enum(tmpl)
            if enum_vals and val not in enum_vals:
                errors.append(f"Value at {path}.{key}={val!r} not in contract enum {enum_vals}")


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
        if key_name not in ("raw_html", "html", "table_html", "raw_xml") and "</" not in obj:
            for am in ANGLE_PLACEHOLDER_RE.finditer(obj):
                inner = am.group(1).strip()
                head = inner.split()[0].lower()
                if head in ALLOWED_HTML_XML_TAGS:
                    continue
                low_inner = inner.lower()
                if any(kw in low_inner for kw in ANGLE_PLACEHOLDER_KEYWORDS) or "_" in inner:
                    errors.append(f"Template placeholder {am.group(0)!r} leaked at {path}")
                    break


def _parse_float(raw: Any) -> Optional[float]:
    if isinstance(raw, bool):
        return None
    if isinstance(raw, (int, float)):
        return float(raw)
    if isinstance(raw, str):
        s = raw.strip().rstrip("%").replace(",", "")
        try:
            return float(s)
        except ValueError:
            return None
    return None


def _is_zero_literal(val: Any) -> bool:
    if isinstance(val, bool):
        return False
    if isinstance(val, (int, float)):
        return val == 0
    if isinstance(val, str):
        s = val.strip().rstrip("%")
        if re.fullmatch(r"[-+]?0+(?:\.0+)?", s):
            return True
    return False


def _float_in_set(val: float, allowed: Set[float], tol: float = 1e-6) -> bool:
    for a in allowed:
        scale = max(1.0, abs(a), abs(val))
        if math.isclose(val, a, rel_tol=tol, abs_tol=tol * scale):
            return True
    return False


def _extract_claim_source_ids(raw_sid: Any) -> List[str]:
    if isinstance(raw_sid, str):
        s = raw_sid.strip()
        return [s] if s else []
    if isinstance(raw_sid, list):
        out: List[str] = []
        for el in raw_sid:
            if isinstance(el, str) and el.strip():
                out.append(el.strip())
        return out
    return []


def _resolve_source_id(sid: str, valid_exact: Set[str], valid_norm: Set[str]) -> bool:
    if sid in valid_exact:
        return True
    norm = sid.strip().lstrip("./").replace("\\", "/")
    if norm in valid_norm:
        return True
    # Allow comma/semicolon-separated compound IDs only when every part resolves
    if "," in sid or ";" in sid:
        parts = [p.strip() for p in re.split(r"[,;]+", sid) if p.strip()]
        if parts and all(_resolve_source_id(p, valid_exact, valid_norm) for p in parts):
            return True
    return False


def _walk_structured_tables(obj: Any, known_table_ids: Set[str], path: str = "$") -> List[Tuple[str, str, Dict[str, Any]]]:
    """Find dicts in result.json that represent an extracted table keyed to a known table_id."""
    found: List[Tuple[str, str, Dict[str, Any]]] = []
    if isinstance(obj, dict):
        cand_id = (
            obj.get("table_id") or obj.get("paragraph_id") or obj.get("source_id") or obj.get("id")
        )
        if isinstance(cand_id, str) and cand_id.strip() in known_table_ids:
            if any(k in obj for k in ("rows", "cells", "data", "extracted_rows", "values")):
                found.append((path, cand_id.strip(), obj))
        for k, v in obj.items():
            # Also catch dict keyed directly by table_id, e.g. {"C01-P003": {"rows": [...]}}
            if str(k) in known_table_ids and isinstance(v, dict) and any(
                rk in v for rk in ("rows", "cells", "data", "extracted_rows", "values")
            ):
                found.append((f"{path}.{k}", str(k), v))
            elif isinstance(v, (dict, list)):
                found.extend(_walk_structured_tables(v, known_table_ids, f"{path}.{k}"))
    elif isinstance(obj, list):
        for i, item in enumerate(obj):
            if isinstance(item, (dict, list)):
                found.extend(_walk_structured_tables(item, known_table_ids, f"{path}[{i}]"))
    return found


def _scan_generic_zero_fill(obj: Any, path: str, errors: List[str]) -> None:
    if isinstance(obj, dict):
        status_text = " ".join(
            str(obj.get(k) or "") for k in ("status", "provenance", "readout_class", "note", "missing_reason", "cell_status")
        ).lower()
        is_missing_flag = (obj.get("is_missing") is True) or any(m in status_text for m in MISSING_STATUS_MARKERS)
        if is_missing_flag:
            for vk in ("value", "numeric_value", "reported_value"):
                if vk in obj and _is_zero_literal(obj[vk]):
                    errors.append(
                        f"Missing/unreported entry at {path} carries zero numeric value ({vk}={obj[vk]!r}); never substitute 0 for missing cells."
                    )
        for k, v in obj.items():
            if isinstance(v, (dict, list)):
                _scan_generic_zero_fill(v, f"{path}.{k}", errors)
    elif isinstance(obj, list):
        for i, item in enumerate(obj):
            if isinstance(item, (dict, list)):
                _scan_generic_zero_fill(item, f"{path}[{i}]", errors)


def _scan_visual_flags(obj: Any, path: str = "$") -> List[Tuple[str, bool, Optional[str]]]:
    """Collect explicit visual_inspection_performed / visually_inspected booleans with optional associated file."""
    found: List[Tuple[str, bool, Optional[str]]] = []
    if isinstance(obj, dict):
        file_hint = None
        for fk in ("file", "image_file", "path", "source_id", "image"):
            if isinstance(obj.get(fk), str) and obj[fk].strip():
                file_hint = obj[fk].strip()
                break
        for bk in ("visual_inspection_performed", "visually_inspected", "visual_inspection", "pixels_inspected"):
            if isinstance(obj.get(bk), bool):
                found.append((f"{path}.{bk}", obj[bk], file_hint))
        for k, v in obj.items():
            if isinstance(v, (dict, list)):
                found.extend(_scan_visual_flags(v, f"{path}.{k}"))
    elif isinstance(obj, list):
        for i, item in enumerate(obj):
            if isinstance(item, (dict, list)):
                found.extend(_scan_visual_flags(item, f"{path}[{i}]"))
    return found


def _norm_key(s: str) -> str:
    return re.sub(r"\s+", " ", str(s).strip()).lower()


def _header_core_tokens(s: str) -> Set[str]:
    stripped = re.sub(r"\([^)]*\)|\[[^\]]*\]", " ", str(s).lower())
    toks = re.findall(r"[a-z0-9\u4e00-\u9fff]+", stripped)
    stop = {"the", "of", "in", "at", "and", "or", "by", "to", "a", "an", "pct", "percent", "unit"}
    return {t for t in toks if len(t) >= 2 and t not in stop}


def _headers_match(col_key: str, src_header: str) -> bool:
    if _norm_key(col_key) == _norm_key(src_header):
        return True
    tk_a = _header_core_tokens(col_key)
    tk_b = _header_core_tokens(src_header)
    if not tk_a or not tk_b:
        return False
    return tk_a.issubset(tk_b) or tk_b.issubset(tk_a)


def _audit_table_fidelity(
    result: Dict[str, Any],
    digest: Dict[str, Any],
    errors: List[str],
    warnings: List[str],
) -> int:
    tables_by_id: Dict[str, Dict[str, Any]] = {
        str(t["table_id"]): t for t in (digest.get("extracted_tables") or []) if isinstance(t, dict) and t.get("table_id")
    }
    if not tables_by_id:
        return 0

    found_tables = _walk_structured_tables(result, set(tables_by_id.keys()))
    seen_paths: Set[str] = set()
    audited_count = 0

    for tpath, tid, tobj in found_tables:
        if tpath in seen_paths:
            continue
        seen_paths.add(tpath)
        audited_count += 1
        src = tables_by_id[tid]

        # Build allowed numeric values for this source table (exact float + percent equivalent)
        allowed_floats: Set[float] = set()
        for tok in (src.get("cell_numeric_tokens") or []) + (src.get("raw_numeric_tokens") or []):
            fv = tok.get("float_value")
            if isinstance(fv, (int, float)):
                allowed_floats.add(float(fv))
                if tok.get("is_percent"):
                    allowed_floats.add(float(fv) / 100.0)
                elif 0.0 <= abs(float(fv)) <= 1.0:
                    allowed_floats.add(float(fv) * 100.0)

        # Build missing-cell lookup by (row_index, col_index) and (row_label_norm, col_header_norm)
        missing_by_rc: Set[Tuple[int, int]] = set()
        missing_by_lc: Set[Tuple[str, str]] = set()
        missing_cols_by_row_idx: Dict[int, Set[str]] = {}
        for mc in src.get("missing_cells") or []:
            r_i = mc.get("row_index")
            c_i = mc.get("column_index")
            r_l = _norm_key(mc.get("row_label") or "")
            c_h = _norm_key(mc.get("column_header") or "")
            if isinstance(r_i, int) and isinstance(c_i, int):
                missing_by_rc.add((r_i, c_i))
            if r_l and c_h:
                missing_by_lc.add((r_l, c_h))
            if isinstance(r_i, int) and c_h:
                missing_cols_by_row_idx.setdefault(r_i, set()).add(c_h)

        rows = tobj.get("rows") or tobj.get("data") or tobj.get("extracted_rows")
        if not isinstance(rows, list):
            continue

        for r_idx, row in enumerate(rows):
            if isinstance(row, list):
                for c_idx, cell_val in enumerate(row):
                    if (r_idx, c_idx) in missing_by_rc:
                        if _is_zero_literal(cell_val):
                            errors.append(
                                f"Missing cell in source table {tid} (row={r_idx}, col={c_idx}) was converted to 0 at {tpath}.rows[{r_idx}][{c_idx}]."
                            )
                        elif _parse_float(cell_val) is not None:
                            errors.append(
                                f"Missing cell in source table {tid} (row={r_idx}, col={c_idx}) was filled with numeric value {cell_val!r} at {tpath}.rows[{r_idx}][{c_idx}]."
                            )
                    elif allowed_floats:
                        fv = _parse_float(cell_val)
                        if fv is not None and not _float_in_set(fv, allowed_floats):
                            errors.append(
                                f"Literal numeric fidelity error in table {tid} at {tpath}.rows[{r_idx}][{c_idx}]: value {cell_val!r} not found in source table {tid}."
                            )
            elif isinstance(row, dict):
                # Support both {"row_index": ..., "cells": [...]} and flat {col_header: val}
                if isinstance(row.get("cells"), list):
                    eff_r = row.get("row_index", r_idx)
                    eff_rl = _norm_key(row.get("row_label") or "")
                    for c_i, cobj in enumerate(row["cells"]):
                        if isinstance(cobj, dict):
                            eff_c = cobj.get("column_index", c_i)
                            eff_ch = str(cobj.get("column_header") or "")
                            eff_ch_norm = _norm_key(eff_ch)
                            cval = cobj.get("raw") if "raw" in cobj else cobj.get("value")
                            is_mc = (
                                (isinstance(eff_r, int) and isinstance(eff_c, int) and (eff_r, eff_c) in missing_by_rc)
                                or (eff_rl and eff_ch_norm and (eff_rl, eff_ch_norm) in missing_by_lc)
                                or (isinstance(eff_r, int) and any(_headers_match(eff_ch, mc_ch) for mc_ch in missing_cols_by_row_idx.get(eff_r, set())))
                            )
                            if is_mc:
                                if _is_zero_literal(cval):
                                    errors.append(
                                        f"Missing cell in source table {tid} (row={eff_r}, col={eff_ch or eff_c}) was converted to 0 at {tpath}.rows[{r_idx}].cells[{c_i}]."
                                    )
                                elif _parse_float(cval) is not None:
                                    errors.append(
                                        f"Missing cell in source table {tid} (row={eff_r}, col={eff_ch or eff_c}) was filled with numeric value {cval!r} at {tpath}.rows[{r_idx}].cells[{c_i}]."
                                    )
                            elif allowed_floats and cval is not None:
                                fv = _parse_float(cval)
                                if fv is not None and not _float_in_set(fv, allowed_floats):
                                    errors.append(
                                        f"Literal numeric fidelity error in table {tid} at {tpath}.rows[{r_idx}].cells[{c_i}]: value {cval!r} not found in source table {tid}."
                                    )
                else:
                    # Flat dict row: find row label from first string value
                    row_vals_str = [_norm_key(v) for v in row.values() if isinstance(v, str) and v.strip()]
                    for col_k, cval in row.items():
                        ck_norm = _norm_key(col_k)
                        if ck_norm in ("row_index", "index", "note", "notes", "footnote", "derived", "converted_value"):
                            continue
                        is_mc = (
                            any(_headers_match(col_k, mc_ch) for mc_ch in missing_cols_by_row_idx.get(r_idx, set()))
                            or any(_headers_match(col_k, mc_ch) for rl, mc_ch in missing_by_lc if rl in row_vals_str)
                        )
                        if is_mc:
                            if _is_zero_literal(cval):
                                errors.append(
                                    f"Missing cell in source table {tid} (row={r_idx}, col={col_k!r}) was converted to 0 at {tpath}.rows[{r_idx}].{col_k}."
                                )
                                continue
                            if _parse_float(cval) is not None:
                                errors.append(
                                    f"Missing cell in source table {tid} (row={r_idx}, col={col_k!r}) was filled with numeric value {cval!r} at {tpath}.rows[{r_idx}].{col_k}."
                                )
                                continue
                        if allowed_floats and cval is not None:
                            # If cval is pure number or numeric string, verify directly
                            fv = _parse_float(cval)
                            if fv is not None and not _float_in_set(fv, allowed_floats):
                                errors.append(
                                    f"Literal numeric fidelity error in table {tid} at {tpath}.rows[{r_idx}].{col_k}: value {cval!r} not found in source table {tid}."
                                )
                            elif isinstance(cval, str):
                                # Also check numbers inside compound cells like "12.4 ± 0.8"
                                for m in NUMERIC_TOKEN_RE.finditer(cval):
                                    tok_fv = _parse_float(m.group(0))
                                    if tok_fv is not None and not _float_in_set(tok_fv, allowed_floats):
                                        errors.append(
                                            f"Literal numeric fidelity error in table {tid} at {tpath}.rows[{r_idx}].{col_k}: token {m.group(0)!r} not found in source table {tid}."
                                        )
    return audited_count


def audit_figure_result(digest_path: Path, result_path: Path) -> Dict[str, Any]:
    errors: List[str] = []
    warnings: List[str] = []

    if not digest_path.is_file():
        return {"ok": False, "errors": [f"Digest file not found: {digest_path}"], "warnings": []}
    if not result_path.is_file():
        return {"ok": False, "errors": [f"Result file not found: {result_path}"], "warnings": []}

    try:
        digest = json.loads(digest_path.read_text(encoding="utf-8"))
    except Exception as exc:
        return {"ok": False, "errors": [f"Invalid JSON in digest: {exc}"], "warnings": []}

    try:
        result = json.loads(result_path.read_text(encoding="utf-8"))
    except Exception as exc:
        return {"ok": False, "errors": [f"Invalid JSON in result: {exc}"], "warnings": []}

    if not isinstance(result, dict):
        return {"ok": False, "errors": [f"Result root must be a JSON object, got {type(result).__name__}"], "warnings": []}

    # --- (a) Exact case_id, output_contract preservation, status enum, zero placeholders ---
    expected_case_id = digest.get("case_id")
    if expected_case_id is not None:
        actual_case_id = result.get("case_id")
        if actual_case_id is None:
            errors.append(f"Missing case_id in result.json (expected {expected_case_id!r})")
        elif str(actual_case_id) != str(expected_case_id):
            errors.append(f"case_id mismatch: result has {actual_case_id!r}, expected {expected_case_id!r}")

    contract = digest.get("output_contract")
    if contract is not None:
        validate_contract(result, contract, "$", errors, warnings)

    cmeta = digest.get("output_contract_meta") or {}
    allowed_statuses = cmeta.get("allowed_status_values") or DEFAULT_STATUS_ENUM
    actual_status = result.get("status")
    if actual_status is None:
        if "status" in (cmeta.get("required_top_level_keys") or []):
            # Already reported by validate_contract, avoid duplicate unless contract absent
            if contract is None:
                errors.append("Missing required top-level 'status' field")
    elif str(actual_status) not in allowed_statuses:
        errors.append(f"Invalid status={actual_status!r}; allowed values: {allowed_statuses}")

    if isinstance(result.get("result"), dict) and result["result"].get("bootstrap_only") is True:
        errors.append("Result still contains 'bootstrap_only: true'; replace early bootstrap with completed analysis.")

    scan_placeholders(result, "$", "", errors)

    # --- (b) Coverage of required_actual_image_files & required_literal_source_table_ids ---
    serialized_all = json.dumps(result, ensure_ascii=False)
    serialized_lower = serialized_all.lower()

    req_images: List[Dict[str, Any]] = digest.get("required_actual_images") or []
    req_table_ids: List[str] = digest.get("required_literal_source_table_ids") or []
    unprovided_figs: List[Dict[str, Any]] = digest.get("cited_but_unprovided_figures") or []
    health = digest.get("intake_health") or {}

    missing_img_coverage: List[str] = []
    for img in req_images:
        fpath = str(img.get("file") or "")
        rpath = str(img.get("resolved_path") or "")
        bname = Path(fpath).name if fpath else ""
        candidates = [c for c in (fpath, rpath, bname) if c]
        if candidates and not any(c.lower() in serialized_lower for c in candidates):
            missing_img_coverage.append(fpath)
            errors.append(f"Required actual image file not covered in result.json: {fpath}")

    missing_tbl_coverage: List[str] = []
    for tid in req_table_ids:
        if tid not in serialized_all:
            missing_tbl_coverage.append(tid)
            errors.append(f"Required literal source table ID not covered in result.json: {tid}")

    # Check unprovided figures gap disclosure
    if unprovided_figs:
        unc_text = json.dumps(result.get("uncertainties"), ensure_ascii=False).lower()
        res_text = json.dumps(result.get("result"), ensure_ascii=False).lower()
        combined_gap_text = unc_text + " " + res_text
        has_gap_marker = any(m in combined_gap_text for m in UNPROVIDED_GAP_MARKERS)
        mentioned_any_uf = any(
            (uf.get("figure_label") or "").lower() in combined_gap_text
            or any(v.lower() in combined_gap_text for v in (uf.get("mentioned_variants") or []))
            or (uf.get("figure_label") or "").lower().replace("fig ", "figure ") in combined_gap_text
            or (uf.get("figure_label") or "").lower().replace("fig ", "fig. ") in combined_gap_text
            for uf in unprovided_figs
        )
        if not (has_gap_marker and mentioned_any_uf):
            warnings.append(
                f"Digest lists {len(unprovided_figs)} cited_but_unprovided_figures "
                f"({[u['figure_label'] for u in unprovided_figs]}), but uncertainties/result does not clearly disclose them as unprovided gaps."
            )

    # --- (c) Claims validation & live source_id anchor resolution ---
    valid_exact: Set[str] = set(str(s) for s in (digest.get("valid_source_ids") or []) if s)
    valid_norm: Set[str] = {s.strip().lstrip("./").replace("\\", "/") for s in valid_exact}

    tables_by_id: Dict[str, Dict[str, Any]] = {
        str(t["table_id"]): t for t in (digest.get("extracted_tables") or []) if isinstance(t, dict) and t.get("table_id")
    }
    bad_images_set: Set[str] = set()
    for img in req_images:
        if img.get("status") != "ok":
            for c in (img.get("file"), img.get("resolved_path"), Path(str(img.get("file") or "")).name):
                if c:
                    bad_images_set.add(str(c).strip().lstrip("./").replace("\\", "/").lower())

    claims = result.get("claims")
    claims_audited = 0
    req_claim_fields = cmeta.get("claim_required_fields") or ["kind", "evidence", "source_id", "location"]

    if claims is not None:
        if not isinstance(claims, list):
            errors.append(f"'claims' must be a list, got {type(claims).__name__}")
        else:
            if len(claims) == 0 and str(actual_status) == "answered":
                errors.append("'claims' is empty while status='answered'; provide source-anchored claims.")
            for idx, cl in enumerate(claims):
                cpath = f"$.claims[{idx}]"
                if not isinstance(cl, dict):
                    errors.append(f"Claim at {cpath} must be a JSON object, got {type(cl).__name__}")
                    continue
                claims_audited += 1
                for rf in req_claim_fields:
                    val = cl.get(rf)
                    if val is None or (isinstance(val, str) and not val.strip()) or (isinstance(val, list) and not val):
                        errors.append(f"Claim at {cpath} missing required non-empty field {rf!r}")

                sids = _extract_claim_source_ids(cl.get("source_id"))
                for sid in sids:
                    if valid_exact and not _resolve_source_id(sid, valid_exact, valid_norm):
                        errors.append(
                            f"Claim at {cpath} has unresolved source_id={sid!r} (not found in supplied material/input anchors)."
                        )

                # Anti-reconstruction & anti-dishonest visual claims
                ckind = str(cl.get("kind") or "").strip().lower().replace(" ", "_")
                cloc = str(cl.get("location") or "").lower()
                cev = str(cl.get("evidence") or "")

                if ckind in VISUAL_CLAIM_KINDS:
                    # 1) Never claim visual reading for a missing/unreadable required image
                    for sid in sids:
                        snorm = sid.strip().lstrip("./").replace("\\", "/").lower()
                        if snorm in bad_images_set:
                            errors.append(
                                f"Dishonest visual claim at {cpath}: kind={cl.get('kind')!r} references missing/unreadable image {sid!r}."
                            )
                    # 2) Never claim visual/digitized reading for a cited_but_unprovided figure
                    for uf in unprovided_figs:
                        flbl = (uf.get("figure_label") or "").lower()
                        variants = [flbl, flbl.replace("fig ", "figure "), flbl.replace("fig ", "fig. ")] + [
                            v.lower() for v in (uf.get("mentioned_variants") or [])
                        ]
                        cap_ids = set(uf.get("caption_paragraph_ids") or [])
                        if any(s in cap_ids for s in sids) or any(
                            v and re.search(rf"\b{re.escape(v)}\b", cloc) for v in variants
                        ):
                            errors.append(
                                f"Reconstructed unprovided figure at {cpath}: visual/digitized claim targets cited_but_unprovided figure {uf.get('figure_label')!r}."
                            )

                # Direct literal table claim numeric fidelity check
                if ckind in DIRECT_TABLE_CLAIM_KINDS and len(sids) == 1 and sids[0] in tables_by_id:
                    src_tbl = tables_by_id[sids[0]]
                    allowed_floats: Set[float] = set()
                    for tok in (src_tbl.get("cell_numeric_tokens") or []) + (src_tbl.get("raw_numeric_tokens") or []):
                        fv = tok.get("float_value")
                        if isinstance(fv, (int, float)):
                            allowed_floats.add(float(fv))
                            if tok.get("is_percent"):
                                allowed_floats.add(float(fv) / 100.0)
                    if allowed_floats:
                        for m in NUMERIC_TOKEN_RE.finditer(cev):
                            prefix = cev[max(0, m.start() - 18):m.start()]
                            suffix = cev[m.end():m.end() + 24]
                            if STRUCTURAL_NUM_PREFIX_RE.search(prefix):
                                continue
                            if PROSE_COUNT_SUFFIX_RE.search(suffix) and "." not in m.group(0) and "%" not in m.group(0):
                                continue
                            # Skip numbers embedded in paragraph IDs like C01-P003
                            if m.start() > 0 and cev[m.start() - 1] in ("P", "C", "-"):
                                prev_ctx = cev[max(0, m.start() - 6):m.end()]
                                if re.search(r"[A-Za-z]\d{2}-P\d+", prev_ctx):
                                    continue
                            fv = _parse_float(m.group(0))
                            if fv is not None and not _float_in_set(fv, allowed_floats):
                                errors.append(
                                    f"Literal numeric mismatch in direct table claim at {cpath} (source_id={sids[0]!r}): "
                                    f"number {m.group(0)!r} in evidence not found in source table {sids[0]}."
                                )

    # --- (d) Table fidelity, zero-fill check, visual-inspection honesty, answered vs partial ---
    tables_audited = _audit_table_fidelity(result, digest, errors, warnings)
    _scan_generic_zero_fill(result, "$", errors)

    visual_flags = _scan_visual_flags(result)
    # 1) If any required image failed intake, forbid visual_inspection=True for it and forbid status='answered'
    if health.get("has_required_failures"):
        if str(actual_status) == "answered":
            errors.append(
                "Intake recorded missing/unreadable/SHA-mismatched required assets; status MUST NOT be 'answered' (use 'partial', 'insufficient_evidence', or 'input_error')."
            )
        for vpath, vval, fhint in visual_flags:
            if vval is True:
                fhint_norm = fhint.strip().lstrip("./").replace("\\", "/").lower() if fhint else None
                if fhint_norm is None and not health.get("all_required_images_ok"):
                    errors.append(
                        f"Dishonest visual-inspection flag at {vpath}=True while required image(s) failed intake."
                    )
                elif fhint_norm and fhint_norm in bad_images_set:
                    errors.append(
                        f"Dishonest visual-inspection flag at {vpath}=True for missing/unreadable image {fhint!r}."
                    )
    else:
        # All required images and tables passed intake
        if req_images:
            if not visual_flags:
                warnings.append(
                    "No explicit visual_inspection_performed boolean found in result.json; explicitly disclose whether visual inspection occurred."
                )
            elif str(actual_status) == "answered" and any(vval is False for _, vval, _ in visual_flags):
                errors.append(
                    "Result declares status='answered' while also reporting visual_inspection_performed=False on supplied required image(s); use 'partial'."
                )

        # Guard against falsely downgrading 'answered' -> 'partial' solely because unprovided figures exist
        if (
            str(actual_status) == "partial"
            and unprovided_figs
            and not missing_img_coverage
            and not missing_tbl_coverage
            and not any(vval is False for _, vval, _ in visual_flags)
        ):
            warnings.append(
                "All required supplied images and literal source tables are present and covered with no visual-inspection failure, "
                "yet status='partial'. Per organizer_supplied_scope completion rule, do NOT downgrade 'answered' to 'partial' merely because cited_but_unprovided_figures lack pixels."
            )

    # Check uncertainties field presence/non-emptiness when gaps or missing cells exist
    if "uncertainties" in result:
        unc = result["uncertainties"]
        if unc is None:
            errors.append("'uncertainties' must not be null (use a list or structured object).")
        else:
            has_missing_cells = any(
                bool(t.get("missing_cells")) for t in (digest.get("extracted_tables") or []) if t.get("is_required")
            )
            is_empty_unc = (
                (isinstance(unc, list) and len(unc) == 0)
                or (isinstance(unc, dict) and len(unc) == 0)
                or (isinstance(unc, str) and not unc.strip())
            )
            if is_empty_unc and (unprovided_figs or has_missing_cells or health.get("has_required_failures")):
                warnings.append(
                    "'uncertainties' is empty even though unprovided figures, missing table cells, or input issues exist."
                )

    return {
        "ok": len(errors) == 0,
        "case_id": result.get("case_id"),
        "status": actual_status,
        "required_images_checked": len(req_images),
        "required_tables_checked": len(req_table_ids),
        "structured_tables_audited": tables_audited,
        "claims_audited": claims_audited,
        "error_count": len(errors),
        "warning_count": len(warnings),
        "errors": errors,
        "warnings": warnings,
    }


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Audit final result.json against figure_case_digest.json and output_contract.")
    parser.add_argument("--digest", required=True, help="Path to /app/work/figure_case_digest.json")
    parser.add_argument("--result", required=True, help="Path to /app/output/result.json")
    parser.add_argument("--strict", action="store_true", help="Treat warnings as failures (exit code 1)")
    args = parser.parse_args(argv)

    report = audit_figure_result(Path(args.digest), Path(args.result))
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if not report["ok"]:
        return 1
    if args.strict and report["warning_count"] > 0:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
