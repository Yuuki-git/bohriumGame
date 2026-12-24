#!/usr/bin/env python3
"""Deterministic scientific-case profiler & early checkpoint initializer.

Pure Python 3 standard library. Performs read-only inventory, schema extraction,
data quality profiling (CSV/TSV, JSON/JSONL, SQLite), output_contract parsing,
and optional honest early checkpoint emission (partial/blocked, never completed).

Usage:
  PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/profile_case.py \
      --input-dir /input --work-dir /app/work [--init-output /app/output/result.json]
"""
from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse
import collections
import csv
import datetime
import hashlib
import importlib.metadata
import importlib.util
import json
import math
import os
import re
import sqlite3
import statistics
from pathlib import Path
from typing import Any

# Raise CSV field limit safely on both 64-bit POSIX and 32-bit-long Windows.
try:
    csv.field_size_limit(min(sys.maxsize, 10 * 1024 * 1024))
except OverflowError:
    csv.field_size_limit(2**31 - 1)

MISSING_TOKENS = {
    "",
    "na",
    "n/a",
    "nan",
    "null",
    "none",
    "nil",
    "missing",
    "#n/a",
    "#na",
    "n.a.",
    "-",
    "--",
}
BOOL_TOKENS = {"true", "false", "yes", "no"}
EXTREME_SENTINELS = {-999.0, -9999.0, -99999.0, 9999.0, 99999.0}
MILD_SENTINELS = {-99.0, 999.0}
NON_FINITE_TOKENS = {"nan", "+nan", "-nan", "inf", "+inf", "-inf", "infinity", "+infinity", "-infinity"}

DATE_RE = re.compile(
    r"^\d{4}[-/]\d{1,2}[-/]\d{1,2}(?:[T ]\d{1,2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:?\d{2})?)?$"
)
UNIT_HEADER_RE = re.compile(r"\(([^()]{1,32})\)|\[([^\[\]]{1,32})\]")
UNIT_SUFFIX_RE = re.compile(
    r"(?:^|_)(kg|g|mg|ug|l|ml|m|cm|mm|um|s|ms|min|hr|h|day|days|yr|mpa|kpa|pa|c|k|pct|percent|ppm|ppb)(?:$|_)",
    re.IGNORECASE,
)
SQLITE_MAGIC = b"SQLite format 3\x00"
SCI_PACKAGES = [
    "numpy",
    "pandas",
    "scipy",
    "statsmodels",
    "sklearn",
    "matplotlib",
    "seaborn",
    "openpyxl",
]


def utc_now_iso() -> str:
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def quote_ident(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def sha256_file(path: Path) -> tuple[str | None, str | None]:
    h = hashlib.sha256()
    try:
        with path.open("rb") as fh:
            while True:
                chunk = fh.read(65536)
                if not chunk:
                    break
                h.update(chunk)
        return h.hexdigest(), None
    except OSError as exc:
        return None, f"{type(exc).__name__}: {exc}"


def read_text_with_diagnostics(path: Path) -> tuple[str | None, str | None, str | None]:
    """Return (text, encoding_used, encoding_warning_or_error)."""
    try:
        raw = path.read_bytes()
    except OSError as exc:
        return None, None, f"{type(exc).__name__}: {exc}"
    if b"\x00" in raw:
        return None, "binary", "NUL byte detected; file appears binary"
    for enc in ("utf-8-sig", "utf-8"):
        try:
            return raw.decode(enc), enc, None
        except UnicodeDecodeError:
            pass
    for fallback in ("gb18030", "cp1252", "latin-1"):
        try:
            txt = raw.decode(fallback)
            return txt, fallback, f"Non-UTF-8 encoding detected; decoded using fallback '{fallback}'"
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace"), "utf-8-replace", "Unicode decode failed; replacement characters inserted"


def is_sqlite_file(path: Path) -> bool:
    try:
        with path.open("rb") as fh:
            head = fh.read(16)
        return head == SQLITE_MAGIC
    except OSError:
        return False


def detect_format_and_role(path: Path, rel_posix: str, size_bytes: int) -> tuple[str, str]:
    name_low = path.name.lower()
    ext = path.suffix.lower()
    if size_bytes == 0:
        if name_low == "case.json":
            return "empty", "case_manifest"
        if name_low == "task.md":
            return "empty", "task_spec"
        return "empty", "other"
    if is_sqlite_file(path) or ext in {".db", ".sqlite", ".sqlite3"}:
        return "sqlite", "sqlite_db"
    if name_low == "case.json":
        return "json", "case_manifest"
    if name_low == "task.md":
        return "markdown", "task_spec"
    if ext == ".csv":
        return "csv", "tabular_data"
    if ext == ".tsv":
        return "tsv", "tabular_data"
    if ext == ".json":
        role = "data_dictionary" if any(k in rel_posix.lower() for k in ("dict", "schema", "codebook", "meta")) else "json_data"
        return "json", role
    if ext in {".jsonl", ".ndjson"}:
        return "jsonl", "json_data"
    if ext in {".md", ".markdown"}:
        role = "data_dictionary" if any(k in rel_posix.lower() for k in ("dict", "schema", "codebook", "workorder", "readme")) else "document"
        return "markdown", role
    if ext in {".txt", ".yaml", ".yml", ".sql", ".py", ".r"}:
        role = "data_dictionary" if any(k in rel_posix.lower() for k in ("dict", "schema", "codebook", "workorder")) else "document"
        return "text", role
    return "binary_or_other", "other"


def percentile_r7(sorted_vals: list[float], p: float) -> float:
    n = len(sorted_vals)
    if n == 1:
        return sorted_vals[0]
    pos = p * (n - 1)
    lo = math.floor(pos)
    hi = math.ceil(pos)
    if lo == hi:
        return sorted_vals[lo]
    return sorted_vals[lo] + (sorted_vals[hi] - sorted_vals[lo]) * (pos - lo)


def round_stat(val: float | None, digits: int = 6) -> float | None:
    if val is None or not math.isfinite(val):
        return None
    return round(val, digits)


def extract_unit_hint(header: str) -> str | None:
    m = UNIT_HEADER_RE.search(header)
    if m:
        return (m.group(1) or m.group(2) or "").strip() or None
    m2 = UNIT_SUFFIX_RE.search(header)
    if m2:
        return m2.group(1)
    return None


def parse_numeric_token(s: str) -> tuple[bool, bool, float | None]:
    """Return (is_int, is_float, finite_value)."""
    low = s.lower()
    if low in NON_FINITE_TOKENS:
        return False, False, None
    try:
        iv = int(s)
        return True, True, float(iv)
    except ValueError:
        pass
    try:
        fv = float(s)
        if math.isfinite(fv):
            return False, True, fv
    except ValueError:
        pass
    return False, False, None


def summarize_values(
    col_name: str,
    col_idx: int,
    raw_values: list[Any],
    top_k: int = 10,
) -> dict[str, Any]:
    total = len(raw_values)
    missing_count = 0
    non_finite_count = 0
    int_count = 0
    float_count = 0
    bool_count = 0
    date_count = 0
    str_count = 0

    numeric_vals: list[float] = []
    categorical_counter: collections.Counter[str] = collections.Counter()
    norm_to_raw_variants: dict[str, set[str]] = collections.defaultdict(set)
    missing_token_counts: collections.Counter[str] = collections.Counter()

    for raw in raw_values:
        if raw is None:
            missing_count += 1
            missing_token_counts["<NULL>"] += 1
            continue
        if isinstance(raw, bool):
            bool_count += 1
            sval = "true" if raw else "false"
            categorical_counter[sval] += 1
            continue
        if isinstance(raw, int):
            int_count += 1
            fv = float(raw)
            numeric_vals.append(fv)
            categorical_counter[str(raw)] += 1
            continue
        if isinstance(raw, float):
            if not math.isfinite(raw):
                non_finite_count += 1
                missing_count += 1
                missing_token_counts[str(raw)] += 1
            else:
                float_count += 1
                numeric_vals.append(raw)
                categorical_counter[str(raw)] += 1
            continue

        s_orig = str(raw)
        s = s_orig.strip()
        low = s.lower()
        if low in NON_FINITE_TOKENS:
            non_finite_count += 1
            missing_count += 1
            missing_token_counts[s] += 1
            continue
        if low in MISSING_TOKENS:
            missing_count += 1
            missing_token_counts[s if s else "<EMPTY>"] += 1
            continue

        categorical_counter[s] += 1
        norm_key = re.sub(r"\s+", " ", s_orig).strip().lower()
        if len(norm_to_raw_variants[norm_key]) < 5:
            norm_to_raw_variants[norm_key].add(s_orig)

        if low in BOOL_TOKENS:
            bool_count += 1
            continue
        is_i, is_f, fv = parse_numeric_token(s)
        if is_f and fv is not None:
            if is_i:
                int_count += 1
            else:
                float_count += 1
            numeric_vals.append(fv)
            continue
        if DATE_RE.match(s):
            date_count += 1
            continue
        str_count += 1

    non_null = total - missing_count
    unique_count = len(categorical_counter)
    num_total = int_count + float_count

    if non_null == 0:
        inferred_type = "empty"
    elif num_total == non_null:
        inferred_type = "integer" if float_count == 0 else "float"
    elif bool_count == non_null:
        inferred_type = "boolean"
    elif date_count == non_null:
        inferred_type = "date_or_datetime"
    elif num_total > 0 and (str_count > 0 or bool_count > 0 or date_count > 0):
        inferred_type = "mixed"
    else:
        if unique_count <= max(20, int(0.25 * non_null)):
            inferred_type = "categorical"
        else:
            inferred_type = "text"

    col_info: dict[str, Any] = {
        "index": col_idx,
        "name": col_name,
        "unit_hint": extract_unit_hint(col_name),
        "inferred_type": inferred_type,
        "total_count": total,
        "non_null_count": non_null,
        "missing_count": missing_count,
        "missing_rate": round(missing_count / total, 6) if total > 0 else 0.0,
        "unique_count": unique_count,
        "unique_rate": round(unique_count / non_null, 6) if non_null > 0 else 0.0,
        "type_counts": {
            "integer": int_count,
            "float": float_count,
            "boolean": bool_count,
            "date_or_datetime": date_count,
            "string": str_count,
            "missing_or_null": missing_count,
            "non_finite": non_finite_count,
        },
    }
    if missing_token_counts:
        col_info["missing_tokens_observed"] = dict(missing_token_counts.most_common(6))

    if numeric_vals:
        svals = sorted(numeric_vals)
        n_num = len(svals)
        q1 = percentile_r7(svals, 0.25)
        med = percentile_r7(svals, 0.50)
        q3 = percentile_r7(svals, 0.75)
        iqr = q3 - q1
        mean_v = statistics.fmean(svals)
        sd_v = statistics.stdev(svals) if n_num >= 2 else None
        lo_fence = q1 - 1.5 * iqr
        hi_fence = q3 + 1.5 * iqr
        if n_num >= 4 and iqr > 0:
            outliers = [v for v in svals if v < lo_fence or v > hi_fence]
            outlier_count = len(outliers)
        else:
            outlier_count = 0

        sentinels_found: dict[str, int] = {}
        val_counts = collections.Counter(numeric_vals)
        for sv, cnt in val_counts.items():
            if sv in EXTREME_SENTINELS:
                if (sv < 0 and q1 >= 0) or (iqr > 0 and (sv < lo_fence or sv > hi_fence)) or n_num < 4:
                    sentinels_found[str(int(sv))] = cnt
            elif sv in MILD_SENTINELS and n_num >= 4 and iqr > 0 and (sv < lo_fence or sv > hi_fence):
                sentinels_found[str(int(sv))] = cnt

        col_info["numeric_stats"] = {
            "n": n_num,
            "min": round_stat(svals[0]),
            "q1": round_stat(q1),
            "median": round_stat(med),
            "q3": round_stat(q3),
            "max": round_stat(svals[-1]),
            "mean": round_stat(mean_v),
            "sd": round_stat(sd_v),
            "iqr": round_stat(iqr),
            "iqr_zero": iqr == 0,
            "iqr_lower_fence": round_stat(lo_fence),
            "iqr_upper_fence": round_stat(hi_fence),
            "iqr_outlier_count": outlier_count,
            "iqr_outlier_rate": round(outlier_count / n_num, 6) if n_num > 0 else 0.0,
            "zero_count": sum(1 for v in svals if v == 0.0),
            "negative_count": sum(1 for v in svals if v < 0.0),
            "suspected_sentinels": sentinels_found,
        }

    if inferred_type in {"categorical", "boolean", "text", "mixed", "date_or_datetime"}:
        col_info["top_values"] = [
            {
                "value": val,
                "count": cnt,
                "rate": round(cnt / non_null, 6) if non_null > 0 else 0.0,
            }
            for val, cnt in categorical_counter.most_common(top_k)
        ]
        variants = [sorted(vs) for vs in norm_to_raw_variants.values() if len(vs) > 1]
        if variants:
            col_info["whitespace_or_case_variants"] = variants[:10]

    return col_info


def choose_delimiter(text: str, fmt: str) -> str:
    if fmt == "tsv":
        return "\t"
    lines = [ln for ln in text.splitlines()[:30] if ln.strip()]
    if not lines:
        return ","
    candidates = [",", "\t", ";", "|"]
    best_delim = ","
    best_score = -1.0
    for delim in candidates:
        try:
            rows = list(csv.reader(lines, delimiter=delim))
        except csv.Error:
            continue
        lengths = [len(r) for r in rows if r]
        if not lengths:
            continue
        first_len = lengths[0]
        if first_len <= 1:
            continue
        consistent = sum(1 for ln in lengths if ln == first_len) / len(lengths)
        score = consistent * 100.0 + min(first_len, 50) * 0.5 + (2.0 if delim == "," else 0.0)
        if score > best_score:
            best_score = score
            best_delim = delim
    return best_delim


def profile_delimited_file(path: Path, fmt: str, max_rows: int, top_k: int) -> dict[str, Any]:
    text, enc, enc_warn = read_text_with_diagnostics(path)
    if text is None:
        return {"read_status": "error", "encoding": enc, "error": enc_warn or "Unreadable file"}
    if not text.strip():
        return {
            "read_status": "empty",
            "encoding": enc,
            "encoding_warning": enc_warn,
            "row_count": 0,
            "col_count": 0,
            "headers": [],
            "columns": [],
        }

    delim = choose_delimiter(text, fmt)
    reader = csv.reader(text.splitlines(), delimiter=delim)
    try:
        raw_headers = next(reader)
    except StopIteration:
        return {
            "read_status": "empty",
            "encoding": enc,
            "encoding_warning": enc_warn,
            "row_count": 0,
            "col_count": 0,
            "headers": [],
            "columns": [],
        }

    headers = [h.strip() for h in raw_headers]
    header_whitespace_issues = [h for h in raw_headers if h != h.strip()]
    header_counts = collections.Counter(headers)
    duplicate_headers = sorted([h for h, c in header_counts.items() if c > 1])

    col_count = len(headers)
    col_buckets: list[list[Any]] = [[] for _ in range(col_count)]
    row_hashes: collections.Counter[str] = collections.Counter()
    ragged_rows: list[dict[str, Any]] = []
    total_rows = 0
    profiled_rows = 0
    truncated = False

    for line_no, row in enumerate(reader, start=2):
        if not row or all(cell.strip() == "" for cell in row):
            continue
        total_rows += 1
        if len(row) != col_count:
            if len(ragged_rows) < 20:
                ragged_rows.append({"line": line_no, "observed_cols": len(row), "expected_cols": col_count})
        if profiled_rows < max_rows:
            profiled_rows += 1
            norm_row = list(row[:col_count]) + [""] * max(0, col_count - len(row))
            for idx, val in enumerate(norm_row):
                col_buckets[idx].append(val)
            r_digest = hashlib.sha256("\x1f".join(norm_row).encode("utf-8", errors="replace")).hexdigest()
            row_hashes[r_digest] += 1
        else:
            truncated = True

    duplicate_row_count = sum(c - 1 for c in row_hashes.values() if c > 1)
    columns = [
        summarize_values(headers[idx], idx, col_buckets[idx], top_k=top_k)
        for idx in range(col_count)
    ]
    candidate_keys = [
        c["name"]
        for c in columns
        if profiled_rows > 0 and c["missing_count"] == 0 and c["unique_count"] == profiled_rows
    ]

    result: dict[str, Any] = {
        "read_status": "ok",
        "encoding": enc,
        "delimiter": "\t" if delim == "\t" else delim,
        "row_count": total_rows,
        "profiled_rows": profiled_rows,
        "truncated": truncated,
        "col_count": col_count,
        "headers": headers,
        "duplicate_headers": duplicate_headers,
        "header_whitespace_issues": header_whitespace_issues,
        "ragged_row_count": len(ragged_rows) if len(ragged_rows) < 20 else f">={len(ragged_rows)}",
        "ragged_row_samples": ragged_rows[:10],
        "duplicate_row_count": duplicate_row_count,
        "candidate_key_columns": candidate_keys,
        "columns": columns,
    }
    if enc_warn:
        result["encoding_warning"] = enc_warn
    return result


def json_depth(obj: Any, cap: int = 20) -> int:
    if cap <= 0:
        return 0
    if isinstance(obj, dict) and obj:
        return 1 + max(json_depth(v, cap - 1) for v in obj.values())
    if isinstance(obj, list) and obj:
        return 1 + max(json_depth(v, cap - 1) for v in obj[:50])
    return 0


def profile_records_list(records: list[dict[str, Any]], max_rows: int, top_k: int) -> dict[str, Any]:
    subset = records[:max_rows]
    all_keys: list[str] = []
    seen: set[str] = set()
    for rec in subset:
        for k in rec.keys():
            if k not in seen:
                seen.add(k)
                all_keys.append(k)
    columns = []
    for idx, k in enumerate(all_keys):
        vals = []
        for rec in subset:
            v = rec.get(k, None)
            if isinstance(v, (dict, list)):
                vals.append(json.dumps(v, ensure_ascii=False, sort_keys=True))
            else:
                vals.append(v)
        columns.append(summarize_values(k, idx, vals, top_k=top_k))
    return {
        "record_count": len(records),
        "profiled_records": len(subset),
        "truncated": len(records) > max_rows,
        "keys": all_keys,
        "columns": columns,
    }


def profile_json_file(path: Path, fmt: str, max_rows: int, top_k: int) -> dict[str, Any]:
    text, enc, enc_warn = read_text_with_diagnostics(path)
    if text is None:
        return {"read_status": "error", "encoding": enc, "error": enc_warn or "Unreadable JSON file"}
    if not text.strip():
        return {"read_status": "empty", "encoding": enc, "encoding_warning": enc_warn}

    if fmt == "jsonl":
        records: list[dict[str, Any]] = []
        non_dict_lines = 0
        parse_errors: list[dict[str, Any]] = []
        total_lines = 0
        for line_no, raw_ln in enumerate(text.splitlines(), start=1):
            ln = raw_ln.strip()
            if not ln:
                continue
            total_lines += 1
            try:
                obj = json.loads(ln)
            except json.JSONDecodeError as exc:
                if len(parse_errors) < 10:
                    parse_errors.append({"line": line_no, "error": str(exc)})
                continue
            if isinstance(obj, dict):
                records.append(obj)
            else:
                non_dict_lines += 1
        res: dict[str, Any] = {
            "read_status": "partial" if parse_errors else "ok",
            "encoding": enc,
            "total_non_empty_lines": total_lines,
            "valid_dict_records": len(records),
            "non_dict_records": non_dict_lines,
            "parse_error_count": len(parse_errors),
            "parse_error_samples": parse_errors,
        }
        if records:
            res["tabular_summary"] = profile_records_list(records, max_rows=max_rows, top_k=top_k)
        if enc_warn:
            res["encoding_warning"] = enc_warn
        return res

    non_std_tokens: list[str] = []

    def _capture_const(tok: str) -> float:
        non_std_tokens.append(tok)
        return float(tok)

    try:
        obj = json.loads(text, parse_constant=_capture_const)
    except json.JSONDecodeError as exc:
        return {
            "read_status": "error",
            "encoding": enc,
            "error": f"JSONDecodeError: {exc}",
        }

    res = {
        "read_status": "ok",
        "encoding": enc,
        "root_type": type(obj).__name__,
        "max_depth": json_depth(obj),
    }
    if non_std_tokens:
        res["non_standard_json_tokens"] = sorted(set(non_std_tokens))
    if enc_warn:
        res["encoding_warning"] = enc_warn

    if isinstance(obj, dict):
        res["top_level_keys"] = list(obj.keys())
        res["key_types"] = {k: type(v).__name__ for k, v in obj.items()}
        for k, v in obj.items():
            if isinstance(v, list) and v and all(isinstance(item, dict) for item in v[:50]):
                res.setdefault("nested_record_arrays", {})[k] = profile_records_list(
                    [item for item in v if isinstance(item, dict)],
                    max_rows=max_rows,
                    top_k=top_k,
                )
    elif isinstance(obj, list):
        res["array_length"] = len(obj)
        item_types = collections.Counter(type(item).__name__ for item in obj[:max_rows])
        res["item_type_counts"] = dict(item_types)
        if obj and all(isinstance(item, dict) for item in obj[:50]):
            res["tabular_summary"] = profile_records_list(
                [item for item in obj if isinstance(item, dict)],
                max_rows=max_rows,
                top_k=top_k,
            )
    return res


def profile_sqlite_file(path: Path, max_rows: int, top_k: int) -> dict[str, Any]:
    uri = f"{path.resolve().as_uri()}?mode=ro"
    conn: sqlite3.Connection | None = None
    try:
        conn = sqlite3.connect(uri, uri=True)
        conn.execute("PRAGMA query_only = ON;")
        qc_rows = conn.execute("PRAGMA quick_check(1);").fetchall()
        quick_check = qc_rows[0][0] if qc_rows else "unknown"
        objects = conn.execute(
            "SELECT name, type, sql FROM sqlite_master "
            "WHERE type IN ('table', 'view') AND name NOT LIKE 'sqlite_%' "
            "ORDER BY type, name"
        ).fetchall()
    except sqlite3.Error as exc:
        if conn is not None:
            conn.close()
        return {"read_status": "error", "error": f"SQLiteError: {exc}"}

    tables_out: list[dict[str, Any]] = []
    table_errors: list[str] = []
    table_pk_cols: dict[str, list[str]] = {}
    table_col_names: dict[str, set[str]] = {}

    for obj_name, obj_type, ddl_sql in objects:
        qname = quote_ident(obj_name)
        entry: dict[str, Any] = {
            "name": obj_name,
            "object_type": obj_type,
            "ddl": ddl_sql,
        }
        try:
            pragma_cols = conn.execute(f"PRAGMA table_info({qname});").fetchall()
            col_defs = []
            pk_cols = []
            for cid, cname, ctype, notnull, dflt, pk in pragma_cols:
                col_defs.append(
                    {
                        "cid": cid,
                        "name": cname,
                        "declared_type": ctype or "",
                        "notnull": bool(notnull),
                        "default": dflt,
                        "primary_key_order": pk,
                    }
                )
                if pk:
                    pk_cols.append((pk, cname))
            pk_cols_sorted = [cname for _, cname in sorted(pk_cols)]
            entry["primary_key"] = pk_cols_sorted
            table_pk_cols[obj_name] = pk_cols_sorted
            table_col_names[obj_name] = {c["name"] for c in col_defs}

            fk_rows = conn.execute(f"PRAGMA foreign_key_list({qname});").fetchall()
            entry["foreign_keys"] = [
                {
                    "id": fk[0],
                    "seq": fk[1],
                    "ref_table": fk[2],
                    "from_column": fk[3],
                    "to_column": fk[4],
                    "on_update": fk[5],
                    "on_delete": fk[6],
                }
                for fk in fk_rows
            ]

            unique_indexes = []
            for idx_row in conn.execute(f"PRAGMA index_list({qname});").fetchall():
                idx_name, is_unique = idx_row[1], bool(idx_row[2])
                if is_unique:
                    idx_cols = [r[2] for r in conn.execute(f"PRAGMA index_info({quote_ident(idx_name)});").fetchall()]
                    unique_indexes.append({"index_name": idx_name, "columns": idx_cols})
            entry["unique_indexes"] = unique_indexes

            row_count = int(conn.execute(f"SELECT COUNT(*) FROM {qname};").fetchone()[0])
            entry["row_count"] = row_count
            entry["col_count"] = len(col_defs)

            profiled_rows = min(row_count, max_rows)
            truncated = row_count > max_rows
            entry["profiled_rows"] = profiled_rows
            entry["truncated"] = truncated

            col_names = [c["name"] for c in col_defs]
            col_buckets: list[list[Any]] = [[] for _ in col_names]
            row_hashes: collections.Counter[str] = collections.Counter()

            if col_names and profiled_rows > 0:
                select_cols = ", ".join(quote_ident(c) for c in col_names)
                cur = conn.execute(f"SELECT {select_cols} FROM {qname} LIMIT ?;", (profiled_rows,))
                for row in cur:
                    for idx, val in enumerate(row):
                        if isinstance(val, bytes):
                            col_buckets[idx].append(f"<BLOB:{len(val)}B>")
                        else:
                            col_buckets[idx].append(val)
                    r_digest = hashlib.sha256(
                        "\x1f".join("<NULL>" if v is None else repr(v) for v in row).encode("utf-8", errors="replace")
                    ).hexdigest()
                    row_hashes[r_digest] += 1

            entry["duplicate_row_count"] = sum(c - 1 for c in row_hashes.values() if c > 1)
            profiled_cols = []
            for idx, cdef in enumerate(col_defs):
                cprof = summarize_values(cdef["name"], idx, col_buckets[idx], top_k=top_k)
                cprof["declared_type"] = cdef["declared_type"]
                cprof["notnull"] = cdef["notnull"]
                cprof["primary_key_order"] = cdef["primary_key_order"]
                profiled_cols.append(cprof)

            entry["candidate_key_columns"] = [
                c["name"]
                for c in profiled_cols
                if profiled_rows > 0 and c["missing_count"] == 0 and c["unique_count"] == profiled_rows
            ]
            entry["columns"] = profiled_cols
            entry["read_status"] = "ok"
        except sqlite3.Error as exc:
            entry["read_status"] = "error"
            entry["error"] = f"SQLiteError: {exc}"
            table_errors.append(f"{obj_name}: {exc}")
        tables_out.append(entry)

    conn.close()

    # Cross-table join / implicit FK hints (purely structural, non-binding hints).
    join_hints = []
    t_names = sorted(table_col_names.keys())
    for i, t1 in enumerate(t_names):
        for t2 in t_names[i + 1 :]:
            shared = sorted(table_col_names[t1] & table_col_names[t2])
            if shared:
                join_hints.append({"tables": [t1, t2], "shared_columns": shared})

    status = "ok"
    if quick_check != "ok" or table_errors:
        status = "partial" if any(t.get("read_status") == "ok" for t in tables_out) else "error"

    return {
        "read_status": status,
        "quick_check": quick_check,
        "table_count": sum(1 for t in tables_out if t["object_type"] == "table"),
        "view_count": sum(1 for t in tables_out if t["object_type"] == "view"),
        "tables": tables_out,
        "join_hints": join_hints,
        "table_errors": table_errors,
    }


def extract_output_contract_summary(raw_contract: Any) -> dict[str, Any]:
    """Normalize diverse Harbor output_contract formats into a deterministic summary."""
    summary: dict[str, Any] = {
        "present": raw_contract is not None,
        "format": "none",
        "required_fields": [],
        "optional_fields": [],
        "field_specs": {},
        "additional_properties_allowed": True,
        "required_artifacts": [],
        "raw": raw_contract,
    }
    if raw_contract is None:
        return summary

    target = raw_contract
    if isinstance(raw_contract, dict):
        if isinstance(raw_contract.get("required_artifacts"), list):
            summary["required_artifacts"].extend([str(x) for x in raw_contract["required_artifacts"]])
        if isinstance(raw_contract.get("artifacts"), list):
            for item in raw_contract["artifacts"]:
                if isinstance(item, str):
                    summary["required_artifacts"].append(item)
                elif isinstance(item, dict) and item.get("path"):
                    summary["required_artifacts"].append(str(item["path"]))
        for wrapper_key in ("result_json", "json_schema", "schema", "output_schema"):
            if isinstance(raw_contract.get(wrapper_key), (dict, list)):
                target = raw_contract[wrapper_key]
                break

    if isinstance(target, list):
        summary["format"] = "field_list"
        for item in target:
            if isinstance(item, str):
                summary["required_fields"].append(item)
                summary["field_specs"][item] = {"required": True}
            elif isinstance(item, dict) and item.get("name"):
                fname = str(item["name"])
                req = bool(item.get("required", True))
                if req:
                    summary["required_fields"].append(fname)
                else:
                    summary["optional_fields"].append(fname)
                summary["field_specs"][fname] = dict(item)
        return summary

    if not isinstance(target, dict):
        summary["format"] = "other"
        return summary

    # Shape A: JSON Schema
    if "properties" in target and isinstance(target["properties"], dict):
        summary["format"] = "json_schema"
        req_list = [str(x) for x in target.get("required", []) if isinstance(x, str)]
        summary["required_fields"] = req_list
        summary["additional_properties_allowed"] = target.get("additionalProperties", True) is not False
        for k, spec in target["properties"].items():
            if k not in req_list:
                summary["optional_fields"].append(k)
            if isinstance(spec, dict):
                summary["field_specs"][k] = dict(spec)
            else:
                summary["field_specs"][k] = {"type": str(spec)}
        return summary

    # Shape B: explicit required_fields / optional_fields / fields
    if any(k in target for k in ("required_fields", "fields", "optional_fields", "field_types")):
        summary["format"] = "structured_contract"
        req = [str(x) for x in target.get("required_fields", []) if isinstance(x, str)]
        opt = [str(x) for x in target.get("optional_fields", []) if isinstance(x, str)]
        ftypes = target.get("field_types", {}) if isinstance(target.get("field_types"), dict) else {}
        enums = target.get("enums", {}) if isinstance(target.get("enums"), dict) else {}
        fields_obj = target.get("fields")
        if isinstance(fields_obj, dict):
            for k, spec in fields_obj.items():
                if isinstance(spec, dict):
                    is_req = bool(spec.get("required", True))
                    if is_req and k not in req:
                        req.append(k)
                    elif not is_req and k not in opt and k not in req:
                        opt.append(k)
                    summary["field_specs"][k] = dict(spec)
                elif isinstance(spec, str):
                    if k not in req:
                        req.append(k)
                    summary["field_specs"][k] = {"type": spec}
                elif isinstance(spec, list):
                    if k not in req:
                        req.append(k)
                    summary["field_specs"][k] = {"enum": spec}
        elif isinstance(fields_obj, list):
            for item in fields_obj:
                if isinstance(item, str) and item not in req:
                    req.append(item)
                    summary["field_specs"][item] = {"required": True}
                elif isinstance(item, dict) and item.get("name"):
                    k = str(item["name"])
                    if item.get("required", True) and k not in req:
                        req.append(k)
                    elif k not in opt and k not in req:
                        opt.append(k)
                    summary["field_specs"][k] = dict(item)
        for k in req + opt:
            spec = summary["field_specs"].setdefault(k, {})
            if k in ftypes and "type" not in spec:
                spec["type"] = ftypes[k]
            if k in enums and "enum" not in spec:
                spec["enum"] = enums[k]
        summary["required_fields"] = req
        summary["optional_fields"] = opt
        if target.get("additionalProperties") is False or target.get("additional_properties") is False:
            summary["additional_properties_allowed"] = False
        return summary

    # Shape C: flat key -> type/enum/spec map
    summary["format"] = "flat_spec_map"
    meta_keys = {"version", "description", "notes", "artifacts", "required_artifacts", "additionalProperties"}
    for k, v in target.items():
        if k in meta_keys:
            continue
        if isinstance(v, dict):
            is_req = bool(v.get("required", True))
            if is_req:
                summary["required_fields"].append(k)
            else:
                summary["optional_fields"].append(k)
            summary["field_specs"][k] = dict(v)
        elif isinstance(v, list):
            summary["required_fields"].append(k)
            if v and all(isinstance(x, str) for x in v):
                summary["field_specs"][k] = {"type": "string", "enum": v}
            else:
                summary["field_specs"][k] = {"type": "array"}
        elif isinstance(v, str):
            summary["required_fields"].append(k)
            summary["field_specs"][k] = {"type": v}
        else:
            summary["required_fields"].append(k)
            summary["field_specs"][k] = {"type": type(v).__name__}
    return summary


def parse_case_manifest(path: Path | None) -> dict[str, Any]:
    if path is None or not path.is_file():
        return {
            "found": False,
            "parse_status": "missing",
            "case_id": None,
            "declared_inputs": [],
            "output_contract": extract_output_contract_summary(None),
        }
    text, enc, enc_warn = read_text_with_diagnostics(path)
    if text is None:
        return {
            "found": True,
            "path": str(path),
            "parse_status": "error",
            "error": enc_warn or "Unable to read case.json",
            "case_id": None,
            "declared_inputs": [],
            "output_contract": extract_output_contract_summary(None),
        }
    try:
        obj = json.loads(text)
    except json.JSONDecodeError as exc:
        return {
            "found": True,
            "path": str(path),
            "encoding": enc,
            "parse_status": "error",
            "error": f"JSONDecodeError: {exc}",
            "case_id": None,
            "declared_inputs": [],
            "output_contract": extract_output_contract_summary(None),
        }
    if not isinstance(obj, dict):
        return {
            "found": True,
            "path": str(path),
            "encoding": enc,
            "parse_status": "error",
            "error": f"case.json root must be object, got {type(obj).__name__}",
            "case_id": None,
            "declared_inputs": [],
            "output_contract": extract_output_contract_summary(None),
        }

    case_id = obj.get("case_id") or obj.get("id")
    if not case_id and isinstance(obj.get("case"), dict):
        case_id = obj["case"].get("case_id") or obj["case"].get("id")

    raw_contract = None
    for ck in ("output_contract", "output_schema", "contract", "expected_output"):
        if ck in obj and obj[ck] is not None:
            raw_contract = obj[ck]
            break

    declared_inputs: list[str] = []
    for ik in ("inputs", "input_files", "files", "materials", "datasets"):
        val = obj.get(ik)
        if isinstance(val, list):
            for item in val:
                if isinstance(item, str):
                    declared_inputs.append(item)
                elif isinstance(item, dict):
                    p = item.get("path") or item.get("file") or item.get("filename")
                    if p:
                        declared_inputs.append(str(p))
        elif isinstance(val, dict):
            for v in val.values():
                if isinstance(v, str) and ("." in v or "/" in v):
                    declared_inputs.append(v)

    return {
        "found": True,
        "path": str(path),
        "encoding": enc,
        "encoding_warning": enc_warn,
        "parse_status": "ok",
        "case_id": str(case_id) if case_id is not None else None,
        "title": obj.get("title") or obj.get("name"),
        "top_level_keys": list(obj.keys()),
        "declared_inputs": sorted(set(declared_inputs)),
        "output_contract": extract_output_contract_summary(raw_contract),
    }


def parse_task_spec(path: Path | None) -> dict[str, Any]:
    if path is None or not path.is_file():
        return {"found": False, "parse_status": "missing"}
    text, enc, enc_warn = read_text_with_diagnostics(path)
    if text is None:
        return {"found": True, "path": str(path), "parse_status": "error", "error": enc_warn}
    headings = [ln.strip() for ln in text.splitlines() if ln.strip().startswith("#")]
    low = text.lower()
    stage_hints = {
        "cleaning": any(k in low for k in ("clean", "missing", "imput", "outlier", "duplicate", "sentinel", "清洗", "缺失", "异常", "重复")),
        "statistics_modeling": any(k in low for k in ("stat", "test", "p-value", "anova", "regression", "correlat", "model", "ci", "统计", "检验", "回归", "相关", "建模")),
        "sql_database": any(k in low for k in ("sql", "sqlite", "query", "join", "table", "数据库", "查询")),
        "visualization": any(k in low for k in ("plot", "chart", "figure", "visual", "png", "svg", "graph", "图", "可视化")),
        "report_export": any(k in low for k in ("report", "summary", "markdown", "table", "报告", "总结", "回填")),
    }
    mentioned_files = sorted(
        set(re.findall(r"[A-Za-z0-9_./-]+\.(?:csv|tsv|json|jsonl|db|sqlite|sqlite3|md|txt|png|pdf|svg)", text))
    )
    return {
        "found": True,
        "path": str(path),
        "encoding": enc,
        "encoding_warning": enc_warn,
        "parse_status": "ok",
        "char_count": len(text),
        "line_count": len(text.splitlines()),
        "headings": headings[:30],
        "stage_hints": stage_hints,
        "mentioned_files": mentioned_files[:40],
    }


def detect_installed_packages() -> dict[str, str | None]:
    out: dict[str, str | None] = {}
    for pkg in SCI_PACKAGES:
        spec = importlib.util.find_spec(pkg)
        if spec is None:
            out[pkg] = None
            continue
        dist_name = "scikit-learn" if pkg == "sklearn" else pkg
        try:
            out[pkg] = importlib.metadata.version(dist_name)
        except importlib.metadata.PackageNotFoundError:
            out[pkg] = "installed"
    return out


def _pick_enum(enum_vals: list[Any], preferred: list[str]) -> Any:
    low_map = {str(v).lower(): v for v in enum_vals}
    for cand in preferred:
        if cand in low_map:
            return low_map[cand]
    for v in enum_vals:
        if str(v).lower() not in {"completed", "complete", "success", "succeeded", "ok", "passed"}:
            return v
    return enum_vals[0] if enum_vals else None


def _default_for_spec(
    field_name: str,
    spec: dict[str, Any],
    case_id: str | None,
    parse_status: str,
    case_status: str,
    blockers: list[str],
    profile_path: str,
) -> Any:
    k = field_name.lower()
    if k in {"case_id", "id"}:
        return case_id
    if k == "parse_status":
        enum_v = spec.get("enum")
        if isinstance(enum_v, list) and enum_v:
            prefs = (
                ["failed", "error", "blocked"]
                if parse_status == "failed"
                else (["partial", "warning", "ok"] if parse_status == "partial" else ["ok", "parsed", "success"])
            )
            return _pick_enum(enum_v, prefs)
        return parse_status
    if k in {"case_status", "status", "execution_status", "completion_status"}:
        enum_v = spec.get("enum")
        if isinstance(enum_v, list) and enum_v:
            prefs = (
                ["blocked", "failed", "error", "incomplete", "partial"]
                if case_status == "blocked"
                else ["partial", "in_progress", "incomplete", "pending"]
            )
            return _pick_enum(enum_v, prefs)
        return case_status

    enum_v = spec.get("enum")
    if isinstance(enum_v, list) and enum_v:
        return enum_v[0]

    ftype = spec.get("type")
    if isinstance(ftype, list):
        non_null_types = [t for t in ftype if t != "null"]
        if "null" in ftype and k not in {"summary", "limitations", "blockers"}:
            return None
        ftype = non_null_types[0] if non_null_types else "string"
    ftype_s = str(ftype).lower() if ftype else ""

    if ftype_s in {"array", "list"}:
        if "blocker" in k or "error" in k:
            return list(blockers)
        if "limitation" in k or "uncertaint" in k or "caveat" in k:
            if blockers:
                return list(blockers)
            return ["Early checkpoint after S01 input profiling; downstream cleaning and analysis have not run yet."]
        if "source" in k or "provenance" in k:
            return [profile_path]
        return []

    if ftype_s in {"object", "dict"}:
        obj_out: dict[str, Any] = {}
        props = spec.get("properties")
        req = spec.get("required", [])
        if isinstance(props, dict):
            for rk in req:
                if rk in props and isinstance(props[rk], dict):
                    obj_out[rk] = _default_for_spec(
                        rk, props[rk], case_id, parse_status, case_status, blockers, profile_path
                    )
        return obj_out

    if ftype_s in {"boolean", "bool"}:
        return False

    if ftype_s in {"integer", "int"}:
        lo = spec.get("minimum")
        return int(lo) if isinstance(lo, (int, float)) else 0

    if ftype_s in {"number", "float"}:
        lo = spec.get("minimum")
        return float(lo) if isinstance(lo, (int, float)) else 0.0

    # Default string or untyped field: honest factual text, zero placeholder tokens.
    if blockers:
        return f"Blocked at S01 profiling: {blockers[0]}"
    return "Early checkpoint after S01 deterministic input profiling; downstream analysis stages have not run yet."


def build_initial_checkpoint(profile: dict[str, Any], profile_path: Path) -> dict[str, Any]:
    manifest = profile["case_manifest"]
    contract = manifest["output_contract"]
    case_id = manifest.get("case_id")
    parse_status = profile["parse_status"]
    case_status = profile["initial_case_status"]
    blockers = profile.get("blockers", [])
    profile_path_str = str(profile_path)

    out: dict[str, Any] = {}
    field_specs = contract.get("field_specs", {})
    for req_field in contract.get("required_fields", []):
        spec = field_specs.get(req_field, {})
        out[req_field] = _default_for_spec(
            req_field, spec, case_id, parse_status, case_status, blockers, profile_path_str
        )

    allow_extra = contract.get("additional_properties_allowed", True)
    if allow_extra or not contract.get("present"):
        out.setdefault("case_id", case_id)
        out.setdefault("parse_status", parse_status)
        out.setdefault("case_status", case_status)
        out.setdefault(
            "checkpoint",
            {
                "stage": "S01_inventory_schema",
                "created_at_utc": profile["generated_at_utc"],
                "profile_path": profile_path_str,
                "is_final": False,
            },
        )
        out.setdefault(
            "provenance",
            {
                "profile_artifact": profile_path_str,
                "input_files": [
                    {"rel_path": item["rel_path"], "sha256": item["sha256"], "read_status": item["read_status"]}
                    for item in profile["inventory"]
                ],
            },
        )
        out.setdefault(
            "limitations",
            list(blockers)
            if blockers
            else [
                "Early S01 checkpoint only: deterministic schema and data profiling completed; "
                "cleaning, statistical analysis, visualization, and final reporting remain pending."
            ],
        )
        if blockers:
            out.setdefault("blockers", list(blockers))
    return out


def profile_case(input_dir: Path, work_dir: Path, max_rows: int = 200000, top_k: int = 10) -> dict[str, Any]:
    work_dir.mkdir(parents=True, exist_ok=True)
    input_errors: list[str] = []
    quality_flags: list[str] = []
    blockers: list[str] = []

    if not input_dir.exists() or not input_dir.is_dir():
        msg = f"Input directory does not exist or is not a directory: {input_dir}"
        input_errors.append(msg)
        blockers.append(msg)
        return {
            "schema_version": "1.0",
            "generated_at_utc": utc_now_iso(),
            "input_dir": str(input_dir),
            "work_dir": str(work_dir),
            "runtime_env": {
                "python_version": sys.version.split()[0],
                "packages": detect_installed_packages(),
            },
            "parse_status": "failed",
            "initial_case_status": "blocked",
            "case_manifest": parse_case_manifest(None),
            "task_spec": parse_task_spec(None),
            "inventory": [],
            "datasets": {"tabular": {}, "json": {}, "sqlite": {}},
            "input_reconciliation": {"missing_declared_inputs": [], "extra_files": []},
            "quality_flags": [],
            "input_errors": input_errors,
            "blockers": blockers,
        }

    all_files = sorted(
        [p for p in input_dir.rglob("*") if p.is_file()],
        key=lambda p: p.relative_to(input_dir).as_posix(),
    )

    if not all_files:
        msg = f"Input directory is empty: {input_dir}"
        input_errors.append(msg)
        blockers.append(msg)

    case_json_path: Path | None = (input_dir / "case.json") if (input_dir / "case.json").is_file() else None
    task_md_path: Path | None = (input_dir / "task.md") if (input_dir / "task.md").is_file() else None
    if case_json_path is None:
        for f in all_files:
            if f.name.lower() == "case.json":
                case_json_path = f
                break
    if task_md_path is None:
        for f in all_files:
            if f.name.lower() == "task.md":
                task_md_path = f
                break

    manifest = parse_case_manifest(case_json_path)
    task_spec = parse_task_spec(task_md_path)
    if manifest["parse_status"] == "error":
        err = f"case.json parse error: {manifest.get('error')}"
        input_errors.append(err)
        blockers.append(err)
    elif manifest["parse_status"] == "missing":
        quality_flags.append("case.json not found in input directory")

    if task_spec["parse_status"] == "error":
        err = f"task.md read error: {task_spec.get('error')}"
        input_errors.append(err)
        blockers.append(err)
    elif task_spec["parse_status"] == "missing":
        quality_flags.append("task.md not found in input directory")

    inventory: list[dict[str, Any]] = []
    tabular_profiles: dict[str, Any] = {}
    json_profiles: dict[str, Any] = {}
    sqlite_profiles: dict[str, Any] = {}

    data_files_total = 0
    data_files_ok = 0
    data_files_error = 0

    for fpath in all_files:
        rel_posix = fpath.relative_to(input_dir).as_posix()
        try:
            size_bytes = fpath.stat().st_size
        except OSError as exc:
            size_bytes = -1
            input_errors.append(f"{rel_posix}: stat failed ({exc})")
        digest, hash_err = sha256_file(fpath)
        fmt, role = detect_format_and_role(fpath, rel_posix, max(size_bytes, 0))

        inv_entry: dict[str, Any] = {
            "rel_path": rel_posix,
            "abs_path": str(fpath.resolve()),
            "size_bytes": size_bytes,
            "sha256": digest,
            "ext": fpath.suffix.lower(),
            "format": fmt,
            "role": role,
            "read_status": "error" if hash_err else ("empty" if fmt == "empty" else "ok"),
        }
        if hash_err:
            inv_entry["error"] = hash_err
            input_errors.append(f"{rel_posix}: {hash_err}")
            inventory.append(inv_entry)
            continue

        if fmt in {"csv", "tsv"}:
            data_files_total += 1
            prof = profile_delimited_file(fpath, fmt, max_rows=max_rows, top_k=top_k)
            tabular_profiles[rel_posix] = prof
            inv_entry["read_status"] = prof["read_status"]
            inv_entry["encoding"] = prof.get("encoding")
            if prof["read_status"] == "error":
                data_files_error += 1
                inv_entry["error"] = prof.get("error")
                input_errors.append(f"{rel_posix}: {prof.get('error')}")
            else:
                data_files_ok += 1
                if prof.get("encoding_warning"):
                    quality_flags.append(f"{rel_posix}: {prof['encoding_warning']}")
                if prof.get("duplicate_headers"):
                    quality_flags.append(f"{rel_posix}: duplicate headers {prof['duplicate_headers']}")
                if prof.get("ragged_row_samples"):
                    quality_flags.append(f"{rel_posix}: ragged rows detected ({prof['ragged_row_count']})")
                if prof.get("duplicate_row_count", 0) > 0:
                    quality_flags.append(f"{rel_posix}: {prof['duplicate_row_count']} exact duplicate row(s)")
                for col in prof.get("columns", []):
                    if col["missing_count"] > 0:
                        quality_flags.append(
                            f"{rel_posix}:{col['name']}: {col['missing_count']} missing ({col['missing_rate']:.1%})"
                        )
                    if col["inferred_type"] == "mixed":
                        quality_flags.append(f"{rel_posix}:{col['name']}: mixed data types")
                    nstats = col.get("numeric_stats") or {}
                    if nstats.get("suspected_sentinels"):
                        quality_flags.append(
                            f"{rel_posix}:{col['name']}: suspected sentinel(s) {nstats['suspected_sentinels']}"
                        )
                    if nstats.get("iqr_outlier_count", 0) > 0:
                        quality_flags.append(
                            f"{rel_posix}:{col['name']}: {nstats['iqr_outlier_count']} IQR outlier(s)"
                        )
                    if col.get("whitespace_or_case_variants"):
                        quality_flags.append(
                            f"{rel_posix}:{col['name']}: whitespace/case category variants detected"
                        )

        elif fmt in {"json", "jsonl"} and role != "case_manifest":
            data_files_total += 1
            prof = profile_json_file(fpath, fmt, max_rows=max_rows, top_k=top_k)
            json_profiles[rel_posix] = prof
            inv_entry["read_status"] = prof["read_status"]
            inv_entry["encoding"] = prof.get("encoding")
            if prof["read_status"] == "error":
                data_files_error += 1
                inv_entry["error"] = prof.get("error")
                input_errors.append(f"{rel_posix}: {prof.get('error')}")
            else:
                data_files_ok += 1
                if prof["read_status"] == "partial":
                    quality_flags.append(f"{rel_posix}: {prof.get('parse_error_count')} malformed JSONL line(s)")
                if prof.get("non_standard_json_tokens"):
                    quality_flags.append(f"{rel_posix}: non-standard JSON tokens {prof['non_standard_json_tokens']}")

        elif fmt == "sqlite":
            data_files_total += 1
            prof = profile_sqlite_file(fpath, max_rows=max_rows, top_k=top_k)
            sqlite_profiles[rel_posix] = prof
            inv_entry["read_status"] = prof["read_status"]
            if prof["read_status"] == "error":
                data_files_error += 1
                inv_entry["error"] = prof.get("error")
                input_errors.append(f"{rel_posix}: {prof.get('error')}")
            else:
                data_files_ok += 1
                if prof.get("quick_check") != "ok":
                    quality_flags.append(f"{rel_posix}: SQLite quick_check={prof.get('quick_check')}")
                for terr in prof.get("table_errors", []):
                    input_errors.append(f"{rel_posix}: table error {terr}")
                for tbl in prof.get("tables", []):
                    if tbl.get("row_count") == 0:
                        quality_flags.append(f"{rel_posix}::{tbl['name']}: empty table (0 rows)")
                    if tbl.get("duplicate_row_count", 0) > 0:
                        quality_flags.append(
                            f"{rel_posix}::{tbl['name']}: {tbl['duplicate_row_count']} exact duplicate row(s)"
                        )
                    for col in tbl.get("columns", []):
                        if col["missing_count"] > 0:
                            quality_flags.append(
                                f"{rel_posix}::{tbl['name']}.{col['name']}: {col['missing_count']} null/missing"
                            )

        elif fmt in {"markdown", "text"}:
            _, enc, enc_warn = read_text_with_diagnostics(fpath)
            inv_entry["encoding"] = enc
            if enc_warn:
                quality_flags.append(f"{rel_posix}: {enc_warn}")

        elif fmt == "empty" and role in {"tabular_data", "json_data", "sqlite_db", "case_manifest"}:
            input_errors.append(f"{rel_posix}: file is empty (0 bytes)")

        inventory.append(inv_entry)

    # Reconcile declared inputs in case.json against observed files.
    observed_rel = {item["rel_path"] for item in inventory}
    observed_names = {Path(item["rel_path"]).name for item in inventory}
    missing_declared: list[str] = []
    for decl in manifest.get("declared_inputs", []):
        norm_decl = decl.replace("\\", "/").lstrip("./")
        if norm_decl.startswith("/input/"):
            norm_decl = norm_decl[len("/input/") :]
        if norm_decl not in observed_rel and Path(norm_decl).name not in observed_names:
            missing_declared.append(decl)
            err = f"Declared input file missing from input directory: {decl}"
            input_errors.append(err)
            blockers.append(err)

    # Determine honest parse_status and initial_case_status.
    if not all_files or manifest["parse_status"] == "error" or missing_declared:
        parse_status = "failed"
    elif data_files_total > 0 and data_files_ok == 0:
        parse_status = "failed"
        blockers.append("All structured data files failed to parse.")
    elif data_files_error > 0 or input_errors:
        parse_status = "partial"
    else:
        parse_status = "ok"

    if parse_status == "failed":
        initial_case_status = "blocked"
        if not blockers and input_errors:
            blockers.extend(input_errors[:5])
    else:
        initial_case_status = "partial"

    return {
        "schema_version": "1.0",
        "generated_at_utc": utc_now_iso(),
        "input_dir": str(input_dir.resolve()),
        "work_dir": str(work_dir.resolve()),
        "runtime_env": {
            "python_version": sys.version.split()[0],
            "packages": detect_installed_packages(),
        },
        "parse_status": parse_status,
        "initial_case_status": initial_case_status,
        "case_manifest": manifest,
        "task_spec": task_spec,
        "inventory": inventory,
        "datasets": {
            "tabular": tabular_profiles,
            "json": json_profiles,
            "sqlite": sqlite_profiles,
        },
        "input_reconciliation": {
            "declared_inputs": manifest.get("declared_inputs", []),
            "missing_declared_inputs": missing_declared,
            "observed_file_count": len(inventory),
            "data_files_total": data_files_total,
            "data_files_ok": data_files_ok,
            "data_files_error": data_files_error,
        },
        "quality_flags": quality_flags,
        "input_errors": input_errors,
        "blockers": blockers,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Deterministically profile a scientific analysis case under --input-dir."
    )
    parser.add_argument("--input-dir", required=True, help="Read-only input directory (e.g. /input)")
    parser.add_argument("--work-dir", required=True, help="Writable work directory (e.g. /app/work)")
    parser.add_argument(
        "--init-output",
        default="",
        help="Optional path to write an honest early checkpoint skeleton (e.g. /app/output/result.json)",
    )
    parser.add_argument(
        "--force-init",
        action="store_true",
        help="Overwrite --init-output even if it already exists.",
    )
    parser.add_argument("--max-rows", type=int, default=200000, help="Max rows per table/file to profile in full.")
    parser.add_argument("--top-k", type=int, default=10, help="Top-K frequent values for categorical columns.")
    args = parser.parse_args(argv)

    input_dir = Path(args.input_dir)
    work_dir = Path(args.work_dir)
    profile = profile_case(input_dir, work_dir, max_rows=max(1, args.max_rows), top_k=max(1, args.top_k))

    profile_path = work_dir / "case_profile.json"
    profile_path.write_text(json.dumps(profile, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    init_written = False
    init_skipped_existing = False
    if args.init_output:
        init_path = Path(args.init_output)
        if init_path.exists() and init_path.stat().st_size > 0 and not args.force_init:
            init_skipped_existing = True
        else:
            init_path.parent.mkdir(parents=True, exist_ok=True)
            skeleton = build_initial_checkpoint(profile, profile_path)
            init_path.write_text(json.dumps(skeleton, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            init_written = True

    compact = {
        "profile_path": str(profile_path),
        "case_id": profile["case_manifest"].get("case_id"),
        "parse_status": profile["parse_status"],
        "initial_case_status": profile["initial_case_status"],
        "file_count": len(profile["inventory"]),
        "tabular_files": {
            k: {"rows": v.get("row_count"), "cols": v.get("col_count"), "status": v.get("read_status")}
            for k, v in profile["datasets"]["tabular"].items()
        },
        "json_files": {
            k: {"root_type": v.get("root_type"), "status": v.get("read_status")}
            for k, v in profile["datasets"]["json"].items()
        },
        "sqlite_dbs": {
            k: {
                "status": v.get("read_status"),
                "tables": {t["name"]: t.get("row_count") for t in v.get("tables", [])},
            }
            for k, v in profile["datasets"]["sqlite"].items()
        },
        "required_contract_fields": profile["case_manifest"]["output_contract"].get("required_fields", []),
        "quality_flag_count": len(profile["quality_flags"]),
        "input_error_count": len(profile["input_errors"]),
        "blockers": profile["blockers"],
        "init_output_written": init_written,
        "init_output_skipped_existing": init_skipped_existing,
    }
    print(json.dumps(compact, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
