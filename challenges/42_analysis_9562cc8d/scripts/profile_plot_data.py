#!/usr/bin/env python3
"""Deterministic read-only /input inventory, contract extraction, and tabular/SQLite data profiler
for Evidence-Aligned Scientific Data Visualization (Ch42). Pure Python stdlib.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import math
import pathlib
import re
import sqlite3
import statistics
import sys
import xml.etree.ElementTree as ET
import zipfile
from collections import Counter
from typing import Any, Dict, List, Optional, Tuple

sys.dont_write_bytecode = True

SENTINEL_STRS = {"", "na", "n/a", "nan", "null", "none", "missing", "-", "--", ".", "nd", "n.d."}
SENTINEL_NUMS = {-999.0, -9999.0, 9999.0, 99999.0}
AGGREGATE_COL_RE = re.compile(r"\b(?:mean|avg|average|median|sd|std|sem|se|ci_low|ci_high|iqr|n|count|pct|percent)\b", re.I)


def sha256_file(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _parse_num(val: Any) -> Optional[float]:
    if val is None or isinstance(val, bool):
        return None
    if isinstance(val, (int, float)):
        return None if (math.isnan(val) or math.isinf(val)) else float(val)
    s = str(val).strip().replace(",", "")
    if not s or s.lower() in SENTINEL_STRS:
        return None
    try:
        v = float(s)
        return None if (math.isnan(v) or math.isinf(v)) else v
    except ValueError:
        return None


def profile_rows(headers: List[str], rows: List[List[Any]]) -> Dict[str, Any]:
    n_rows = len(rows)
    cols_summary: List[Dict[str, Any]] = []
    agg_hits = [h for h in headers if AGGREGATE_COL_RE.search(str(h))]

    for c_idx, h in enumerate(headers):
        raw_vals = [r[c_idx] if c_idx < len(r) else None for r in rows]
        missing_cnt = 0
        nums: List[float] = []
        non_missing_strs: List[str] = []
        sentinel_num_hits = 0

        for v in raw_vals:
            s = "" if v is None else str(v).strip()
            if v is None or s.lower() in SENTINEL_STRS:
                missing_cnt += 1
                continue
            non_missing_strs.append(s)
            num = _parse_num(v)
            if num is not None:
                nums.append(num)
                if num in SENTINEL_NUMS:
                    sentinel_num_hits += 1

        non_miss = len(non_missing_strs)
        is_numeric = non_miss > 0 and len(nums) >= 0.85 * non_miss
        col_info: Dict[str, Any] = {
            "name": h,
            "non_missing": non_miss,
            "missing_or_sentinel": missing_cnt,
            "distinct_count": len(set(non_missing_strs)),
            "inferred_type": "numeric" if is_numeric else ("empty" if non_miss == 0 else "categorical_or_text"),
        }
        if is_numeric and nums:
            col_info["min"] = min(nums)
            col_info["max"] = max(nums)
            col_info["median"] = round(statistics.median(nums), 6)
            col_info["has_zero_or_negative"] = any(x <= 0 for x in nums)
            col_info["possible_sentinel_numbers"] = sentinel_num_hits
            col_info["non_numeric_parse_residuals"] = non_miss - len(nums)
        elif non_missing_strs:
            top = Counter(non_missing_strs).most_common(8)
            col_info["top_categories"] = [{"value": k, "count": v} for k, v in top]
        cols_summary.append(col_info)

    row_tuples = [tuple("" if x is None else str(x) for x in r) for r in rows]
    exact_dup_rows = len(row_tuples) - len(set(row_tuples))
    return {
        "row_count": n_rows,
        "column_count": len(headers),
        "exact_duplicate_rows": exact_dup_rows,
        "looks_pre_aggregated": len(agg_hits) >= 2,
        "aggregate_like_columns": agg_hits,
        "columns": cols_summary,
    }


def _read_csv_tsv(path: pathlib.Path, delim: str) -> Dict[str, Any]:
    raw = path.read_text(encoding="utf-8-sig", errors="replace")
    rows = list(csv.reader(io.StringIO(raw), delimiter=delim))
    if not rows:
        return {"readable": False, "tables": [], "warnings": ["empty_file"]}
    headers = [c.strip() or f"col_{i+1}" for i, c in enumerate(rows[0])]
    body = rows[1:]
    return {"readable": True, "tables": [{"table_name": path.stem, **profile_rows(headers, body)}], "warnings": []}


def _read_xlsx(path: pathlib.Path) -> Dict[str, Any]:
    tables: List[Dict[str, Any]] = []
    try:
        with zipfile.ZipFile(path, "r") as zf:
            names = set(zf.namelist())
            shared: List[str] = []
            if "xl/sharedStrings.xml" in names:
                sroot = ET.fromstring(zf.read("xl/sharedStrings.xml"))
                for si in sroot:
                    if si.tag.endswith("}si") or si.tag == "si":
                        shared.append("".join(el.text or "" for el in si.iter() if el.tag.endswith("}t") or el.tag == "t"))
            sheet_names: List[str] = []
            if "xl/workbook.xml" in names:
                wroot = ET.fromstring(zf.read("xl/workbook.xml"))
                for sh in wroot.iter():
                    if sh.tag.endswith("}sheet") or sh.tag == "sheet":
                        sheet_names.append(sh.attrib.get("name") or f"Sheet{len(sheet_names)+1}")
            sheet_files = sorted(n for n in names if re.match(r"xl/worksheets/sheet\d+\.xml$", n))
            for idx, sf in enumerate(sheet_files):
                sname = sheet_names[idx] if idx < len(sheet_names) else pathlib.Path(sf).stem
                root = ET.fromstring(zf.read(sf))
                grid: List[List[str]] = []
                for row in root.iter():
                    if not (row.tag.endswith("}row") or row.tag == "row"):
                        continue
                    rvals: List[str] = []
                    for c in row:
                        if not (c.tag.endswith("}c") or c.tag == "c"):
                            continue
                        ct = c.attrib.get("t", "")
                        v_el = next((ch for ch in c if ch.tag.endswith("}v") or ch.tag == "v"), None)
                        is_el = next((ch for ch in c if ch.tag.endswith("}is") or ch.tag == "is"), None)
                        if ct == "s" and v_el is not None and (v_el.text or "").isdigit():
                            si_i = int(v_el.text)
                            rvals.append(shared[si_i] if 0 <= si_i < len(shared) else v_el.text)
                        elif ct == "inlineStr" and is_el is not None:
                            rvals.append("".join(t.text or "" for t in is_el.iter() if t.tag.endswith("}t") or t.tag == "t"))
                        elif v_el is not None and v_el.text is not None:
                            rvals.append(v_el.text)
                        else:
                            rvals.append("")
                    if any(x != "" for x in rvals):
                        grid.append(rvals)
                if grid:
                    headers = [c.strip() or f"col_{i+1}" for i, c in enumerate(grid[0])]
                    tables.append({"table_name": sname, **profile_rows(headers, grid[1:])})
        return {"readable": len(tables) > 0, "tables": tables, "warnings": []}
    except Exception as exc:
        return {"readable": False, "tables": [], "warnings": [f"xlsx_error: {exc}"]}


def _read_sqlite_readonly(path: pathlib.Path) -> Dict[str, Any]:
    tables: List[Dict[str, Any]] = []
    uri = f"file:{path.as_posix()}?mode=ro"
    try:
        conn = sqlite3.connect(uri, uri=True)
        try:
            cur = conn.cursor()
            cur.execute("SELECT name FROM sqlite_master WHERE type IN ('table','view') AND name NOT LIKE 'sqlite_%' ORDER BY name")
            tnames = [r[0] for r in cur.fetchall()]
            for t in tnames:
                q_ident = '"' + t.replace('"', '""') + '"'
                cur.execute(f"PRAGMA table_info({q_ident})")
                cols = [r[1] for r in cur.fetchall()]
                cur.execute(f"SELECT COUNT(*) FROM {q_ident}")
                total_rows = int(cur.fetchone()[0])
                cur.execute(f"SELECT * FROM {q_ident} LIMIT 5000")
                sample_rows = [list(r) for r in cur.fetchall()]
                prof = profile_rows(cols, sample_rows)
                prof["table_name"] = t
                prof["total_rows_in_db"] = total_rows
                prof["sampled_rows_profiled"] = len(sample_rows)
                tables.append(prof)
        finally:
            conn.close()
        return {"readable": True, "tables": tables, "warnings": []}
    except Exception as exc:
        return {"readable": False, "tables": [], "warnings": [f"sqlite_ro_error: {exc}"]}


def _read_json_table(path: pathlib.Path) -> Dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        return {"readable": False, "tables": [], "warnings": [f"json_error: {exc}"]}
    records = None
    if isinstance(data, list) and data and all(isinstance(x, dict) for x in data[:20]):
        records = data
    elif isinstance(data, dict):
        for k in ("data", "rows", "records", "items", "observations"):
            v = data.get(k)
            if isinstance(v, list) and v and all(isinstance(x, dict) for x in v[:20]):
                records = v
                break
    if not records:
        return {"readable": True, "tables": [], "warnings": []}
    headers: List[str] = []
    for r in records[:200]:
        for k in r.keys():
            if k not in headers:
                headers.append(str(k))
    rows = [[r.get(h) for h in headers] for r in records]
    return {"readable": True, "tables": [{"table_name": path.stem, **profile_rows(headers, rows)}], "warnings": []}


def extract_contract_summary(case_data: Dict[str, Any]) -> Dict[str, Any]:
    oc = case_data.get("output_contract")
    required_keys: List[str] = []
    allowed_enums: Dict[str, List[str]] = {}
    required_files: List[str] = []
    additional_props: Optional[bool] = None

    def walk(obj: Any, prefix: str = "") -> None:
        nonlocal additional_props
        if isinstance(obj, dict):
            if "additionalProperties" in obj and prefix == "":
                additional_props = bool(obj["additionalProperties"])
            req = obj.get("required") or obj.get("required_fields")
            if isinstance(req, list):
                for k in req:
                    if isinstance(k, str):
                        full = f"{prefix}.{k}" if prefix else k
                        if full not in required_keys:
                            required_keys.append(full)
            props = obj.get("properties")
            if isinstance(props, dict):
                for k, v in props.items():
                    full = f"{prefix}.{k}" if prefix else k
                    if isinstance(v, dict) and isinstance(v.get("enum"), list):
                        allowed_enums[full] = [str(x) for x in v["enum"]]
                    walk(v, full)
            else:
                for k, v in obj.items():
                    if k in {"required", "required_fields", "additionalProperties", "type", "description", "title"}:
                        continue
                    full = f"{prefix}.{k}" if prefix else k
                    if prefix == "" and k not in {"files", "artifacts", "deliverables"} and k not in required_keys:
                        required_keys.append(k)
                    if isinstance(v, str) and "|" in v and len(v) <= 90:
                        toks = [t.strip() for t in v.split("|") if t.strip()]
                        if 2 <= len(toks) <= 8:
                            allowed_enums[full] = toks
                    elif isinstance(v, dict) and isinstance(v.get("enum"), list):
                        allowed_enums[full] = [str(x) for x in v["enum"]]
                    if k in {"files", "artifacts", "deliverables", "required_files"} and isinstance(v, list):
                        for item in v:
                            if isinstance(item, str):
                                required_files.append(item)
                            elif isinstance(item, dict) and item.get("path"):
                                required_files.append(str(item["path"]))
                    if isinstance(v, dict):
                        walk(v, full)
        elif isinstance(obj, list) and prefix == "":
            for item in obj:
                if isinstance(item, str) and item not in required_keys:
                    required_keys.append(item)

    if oc is not None:
        walk(oc)

    return {
        "case_id": case_data.get("case_id") or case_data.get("id"),
        "has_output_contract": oc is not None,
        "output_contract": oc,
        "required_keys": required_keys,
        "allowed_enums": allowed_enums,
        "required_files": required_files,
        "additional_properties": additional_props,
    }


def detect_export_hints(task_text: str) -> Dict[str, Any]:
    low = task_text.lower()
    formats = [f for f in ("svg", "png", "pdf", "eps", "tiff") if re.search(rf"\b{f}\b", low)]
    dpi_m = re.search(r"\b(\d{2,4})\s*dpi\b", low)
    backend = None
    if re.search(r"\bggplot2|\brscript\b|\br\s+backend\b", low):
        backend = "R"
    elif re.search(r"\bmatplotlib|\bseaborn|\bpython\s+backend\b", low):
        backend = "python"
    return {
        "mentioned_formats": formats,
        "mentioned_dpi": int(dpi_m.group(1)) if dpi_m else None,
        "mentioned_backend": backend,
    }


def build_early_partial_result(profile: Dict[str, Any]) -> Dict[str, Any]:
    contract = profile["contract"]
    oc = contract.get("output_contract")
    out: Dict[str, Any] = {}
    if isinstance(oc, dict) and not isinstance(oc.get("properties"), dict):
        for k, v in oc.items():
            out[k] = v
    if contract.get("case_id") is not None:
        out["case_id"] = contract["case_id"]
    if oc is not None and "output_contract" not in out:
        out["output_contract"] = oc
    out["parse_status"] = profile["parse_status"]
    out["render_status"] = "not_started"
    out["visual_qa_status"] = "not_performed"
    out["case_status"] = "blocked" if profile["parse_status"] == "failed" else "partial"
    out["missing_information"] = profile["missing_information"]
    return out


def profile_input_dir(input_dir: pathlib.Path) -> Dict[str, Any]:
    inventory: List[Dict[str, Any]] = []
    missing_info: List[str] = []
    datasets: Dict[str, Any] = {}
    case_data: Dict[str, Any] = {}
    task_text = ""

    if not input_dir.exists():
        return {
            "input_dir": str(input_dir),
            "parse_status": "failed",
            "missing_information": [f"Input directory missing: {input_dir}"],
            "contract": extract_contract_summary({}),
            "export_hints": {},
            "inventory": [],
            "datasets": {},
        }

    files = sorted(p for p in input_dir.rglob("*") if p.is_file() and "__pycache__" not in p.parts)
    data_qualities: List[str] = []

    for path in files:
        rel = path.relative_to(input_dir).as_posix()
        ext = path.suffix.lower()
        name = path.name.lower()
        digest = sha256_file(path)

        role = "supporting_doc"
        parsed_tables: List[Dict[str, Any]] = []
        readable = True
        warnings: List[str] = []

        if name == "case.json":
            role = "case_contract"
            try:
                case_data = json.loads(path.read_text(encoding="utf-8"))
            except Exception as exc:
                readable = False
                warnings.append(str(exc))
                missing_info.append(f"Failed to parse {rel}: {exc}")
        elif name == "task.md":
            role = "task_spec"
            task_text = path.read_text(encoding="utf-8", errors="replace")
        elif ext in {".csv", ".tsv"}:
            role = "data_table"
            res = _read_csv_tsv(path, "\t" if ext == ".tsv" else ",")
            readable, parsed_tables, warnings = res["readable"], res["tables"], res["warnings"]
            data_qualities.append("ok" if readable else "failed")
        elif ext == ".xlsx":
            role = "data_spreadsheet"
            res = _read_xlsx(path)
            readable, parsed_tables, warnings = res["readable"], res["tables"], res["warnings"]
            data_qualities.append("ok" if readable else "failed")
        elif ext in {".db", ".sqlite", ".sqlite3"}:
            role = "sqlite_database"
            res = _read_sqlite_readonly(path)
            readable, parsed_tables, warnings = res["readable"], res["tables"], res["warnings"]
            data_qualities.append("ok" if readable else "failed")
        elif ext == ".json":
            role = "json_data_or_schema"
            res = _read_json_table(path)
            readable, parsed_tables, warnings = res["readable"], res["tables"], res["warnings"]
            if parsed_tables:
                data_qualities.append("ok")
        elif any(k in name for k in ("dict", "schema", "readme", "meta", "unit", "rule")):
            role = "data_dictionary_or_rules"

        if parsed_tables:
            datasets[rel] = parsed_tables

        inventory.append({
            "rel_path": rel,
            "role": role,
            "format": ext or "no_ext",
            "size_bytes": path.stat().st_size,
            "sha256": digest,
            "readable": readable,
            "table_count": len(parsed_tables),
            "warnings": warnings,
        })

    if not case_data:
        missing_info.append("case.json not found.")
    if not task_text.strip():
        missing_info.append("task.md not found or empty.")
    if not data_qualities:
        parse_status = "partial" if inventory else "failed"
        missing_info.append("No tabular/SQLite dataset parsed automatically; check supporting documents.")
    elif all(q == "failed" for q in data_qualities):
        parse_status = "failed"
    elif any(q != "ok" for q in data_qualities):
        parse_status = "partial"
    else:
        parse_status = "ok"

    return {
        "input_dir": str(input_dir),
        "parse_status": parse_status,
        "missing_information": missing_info,
        "contract": extract_contract_summary(case_data),
        "export_hints": detect_export_hints(task_text),
        "inventory": inventory,
        "datasets": datasets,
    }


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Read-only /input data & contract profiler for Scientific Data Visualization (Ch42).")
    parser.add_argument("input_dir", help="Path to /input directory")
    parser.add_argument("--out", help="Output path for plot_data_profile.json")
    parser.add_argument("--early-result", help="Optional path for honest early partial result.json")
    parser.add_argument("--force", action="store_true", help="Overwrite existing --early-result")
    args = parser.parse_args(argv)

    profile = profile_input_dir(pathlib.Path(args.input_dir))
    payload = json.dumps(profile, ensure_ascii=False, indent=2)
    if args.out:
        op = pathlib.Path(args.out)
        op.parent.mkdir(parents=True, exist_ok=True)
        op.write_text(payload, encoding="utf-8")
    else:
        print(payload)

    if args.early_result:
        ep = pathlib.Path(args.early_result)
        if args.force or not ep.exists() or ep.stat().st_size == 0:
            ep.parent.mkdir(parents=True, exist_ok=True)
            ep.write_text(json.dumps(build_early_partial_result(profile), ensure_ascii=False, indent=2), encoding="utf-8")

    return 0 if profile["parse_status"] != "failed" else 2


if __name__ == "__main__":
    raise SystemExit(main())
