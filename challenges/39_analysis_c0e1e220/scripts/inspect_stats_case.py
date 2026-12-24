#!/usr/bin/env python3
"""Deterministic read-only intake & assumption profiler for statistical analysis cases.

Pure Python 3 standard library. Profiles CSV/TSV, JSON/JSONL, and read-only SQLite
databases under --input-dir, detects missingness/sentinels/duplicate IDs/skewness/
outliers/low categorical counts, extracts case_id and output_contract, writes
<work-dir>/stats_intake.json, and optionally initializes an honest early checkpoint.

Usage:
  PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/inspect_stats_case.py \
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
import json
import math
import os
import re
import sqlite3
import statistics
from pathlib import Path
from typing import Any

try:
    csv.field_size_limit(min(sys.maxsize, 10 * 1024 * 1024))
except OverflowError:
    csv.field_size_limit(2**31 - 1)

MISSING_TOKENS = {"", "na", "n/a", "nan", "null", "none", "nil", "missing", "#n/a", "n.a.", "-", "--"}
SENTINEL_NUMS = {-999.0, -9999.0, -99999.0, 9999.0, 99999.0}
SQLITE_MAGIC = b"SQLite format 3\x00"
UNIT_RE = re.compile(r"\(([^()]{1,32})\)|\[([^\[\]]{1,32})\]")
ID_COL_RE = re.compile(r"(?:^|_)(?:id|subject|patient|sample|specimen|unit|cluster|site|batch|replicate)(?:$|_)", re.I)


def utc_now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def sha256_file(path: Path) -> tuple[str | None, str | None]:
    h = hashlib.sha256()
    try:
        with path.open("rb") as fh:
            for chunk in iter(lambda: fh.read(65536), b""):
                h.update(chunk)
        return h.hexdigest(), None
    except OSError as exc:
        return None, f"{type(exc).__name__}: {exc}"


def read_text_safe(path: Path) -> tuple[str | None, str | None, str | None]:
    try:
        raw = path.read_bytes()
    except OSError as exc:
        return None, None, f"{type(exc).__name__}: {exc}"
    if b"\x00" in raw:
        return None, "binary", "Binary NUL bytes detected"
    for enc in ("utf-8-sig", "utf-8"):
        try:
            return raw.decode(enc), enc, None
        except UnicodeDecodeError:
            pass
    for fb in ("gb18030", "cp1252", "latin-1"):
        try:
            return raw.decode(fb), fb, f"Decoded with fallback '{fb}'"
        except UnicodeDecodeError:
            pass
    return None, None, "Unable to decode text"


def quantile_r7(sorted_vals: list[float], p: float) -> float:
    n = len(sorted_vals)
    if n == 0:
        return float("nan")
    if n == 1:
        return sorted_vals[0]
    h = (n - 1) * p
    lo = int(math.floor(h))
    hi = min(n - 1, lo + 1)
    frac = h - lo
    return sorted_vals[lo] + frac * (sorted_vals[hi] - sorted_vals[lo])


def numeric_summary(vals: list[float]) -> dict[str, Any]:
    n = len(vals)
    if n == 0:
        return {"n": 0}
    sv = sorted(vals)
    mean = sum(sv) / n
    sd = statistics.stdev(sv) if n >= 2 else 0.0
    med = quantile_r7(sv, 0.5)
    q1 = quantile_r7(sv, 0.25)
    q3 = quantile_r7(sv, 0.75)
    iqr = q3 - q1
    lo_fence = q1 - 1.5 * iqr
    hi_fence = q3 + 1.5 * iqr
    outliers = [x for x in sv if x < lo_fence or x > hi_fence] if iqr > 0 else []
    skew = None
    kurt = None
    if n >= 3 and sd > 0:
        m3 = sum(((x - mean) / sd) ** 3 for x in sv) / n
        m4 = sum(((x - mean) / sd) ** 4 for x in sv) / n
        skew = round(m3, 4)
        kurt = round(m4 - 3.0, 4)
    sentinels = sorted({x for x in sv if x in SENTINEL_NUMS})
    return {
        "n": n,
        "min": round(sv[0], 6),
        "q1": round(q1, 6),
        "median": round(med, 6),
        "mean": round(mean, 6),
        "q3": round(q3, 6),
        "max": round(sv[-1], 6),
        "sd": round(sd, 6),
        "iqr": round(iqr, 6),
        "zero_variance": bool(sd == 0.0),
        "skewness": skew,
        "excess_kurtosis": kurt,
        "iqr_outlier_count": len(outliers),
        "suspected_sentinels": sentinels,
        "distribution_hint": (
            "zero_variance"
            if sd == 0.0
            else ("skewed_or_heavy_tailed" if (skew is not None and abs(skew) >= 1.0) or (kurt is not None and abs(kurt) >= 2.0) else "approx_symmetric")
        ),
    }


def profile_columns(headers: list[str], rows: list[list[str]]) -> tuple[dict[str, Any], list[str]]:
    flags: list[str] = []
    n_rows = len(rows)
    col_profiles: list[dict[str, Any]] = []
    for idx, name in enumerate(headers):
        raw_vals = [r[idx].strip() if idx < len(r) else "" for r in rows]
        missing_cnt = sum(1 for v in raw_vals if v.lower() in MISSING_TOKENS)
        non_missing = [v for v in raw_vals if v.lower() not in MISSING_TOKENS]
        num_vals: list[float] = []
        non_num = 0
        for v in non_missing:
            try:
                f = float(v.replace(",", ""))
                if math.isfinite(f):
                    num_vals.append(f)
                else:
                    non_num += 1
            except ValueError:
                non_num += 1
        unit_m = UNIT_RE.search(name)
        unit_hint = (unit_m.group(1) or unit_m.group(2)).strip() if unit_m else None
        uniq_cnt = len(set(non_missing))
        entry: dict[str, Any] = {
            "name": name,
            "missing_count": missing_cnt,
            "missing_rate": round(missing_cnt / n_rows, 4) if n_rows else 0.0,
            "non_missing_count": len(non_missing),
            "unique_count": uniq_cnt,
            "unit_hint": unit_hint,
        }
        if non_missing and non_num == 0:
            entry["inferred_type"] = "numeric"
            ns = numeric_summary(num_vals)
            entry["stats"] = ns
            if ns.get("suspected_sentinels"):
                flags.append(f"Column '{name}' contains suspected sentinel value(s): {ns['suspected_sentinels']}")
            if ns.get("zero_variance"):
                flags.append(f"Column '{name}' has zero variance (all non-missing values equal)")
            if ns.get("iqr_outlier_count", 0) > 0:
                flags.append(f"Column '{name}' has {ns['iqr_outlier_count']} IQR outlier(s)")
        else:
            entry["inferred_type"] = "categorical_or_text"
            counts = collections.Counter(non_missing)
            top_levels = [{"value": k, "count": c} for k, c in counts.most_common(10)]
            entry["top_levels"] = top_levels
            if 1 < uniq_cnt <= 20:
                low_cells = [k for k, c in counts.items() if c < 5]
                if low_cells:
                    entry["low_count_levels"] = low_cells
                    flags.append(f"Categorical column '{name}' has low-count level(s) (<5): {low_cells[:5]}")
        if ID_COL_RE.search(name) and len(non_missing) > 0 and uniq_cnt < len(non_missing):
            entry["repeated_identifier"] = True
            flags.append(
                f"Identifier column '{name}' repeats ({uniq_cnt} unique across {len(non_missing)} rows): check paired/repeated/clustered structure"
            )
        col_profiles.append(entry)
    return {"row_count": n_rows, "col_count": len(headers), "columns": col_profiles}, flags


def profile_csv(path: Path, max_rows: int = 200000) -> tuple[dict[str, Any], list[str]]:
    text, enc, warn = read_text_safe(path)
    if text is None:
        return {"read_status": "error", "error": warn}, [f"Failed to read {path.name}: {warn}"]
    delim = "\t" if path.suffix.lower() == ".tsv" else ","
    lines = text.splitlines()
    if not lines:
        return {"read_status": "error", "error": "Empty tabular file"}, [f"Empty file: {path.name}"]
    if delim == "," and "\t" in lines[0] and "," not in lines[0]:
        delim = "\t"
    reader = csv.reader(lines, delimiter=delim)
    headers = next(reader, [])
    rows: list[list[str]] = []
    truncated = False
    for r in reader:
        if not any(cell.strip() for cell in r):
            continue
        if len(rows) >= max_rows:
            truncated = True
            break
        rows.append(r)
    dup_rows = len(rows) - len({tuple(r) for r in rows})
    prof, flags = profile_columns(headers, rows)
    if dup_rows > 0:
        flags.append(f"{path.name} contains {dup_rows} exact duplicate row(s)")
    prof.update(
        {
            "read_status": "ok",
            "encoding": enc,
            "encoding_warning": warn,
            "delimiter": delim,
            "duplicate_row_count": dup_rows,
            "truncated": truncated,
        }
    )
    return prof, flags


def profile_sqlite(path: Path, max_rows: int = 50000) -> tuple[dict[str, Any], list[str]]:
    flags: list[str] = []
    try:
        head = path.read_bytes()[:16]
        if head != SQLITE_MAGIC:
            return {"read_status": "error", "error": "Invalid SQLite header"}, [f"{path.name}: invalid SQLite header"]
    except OSError as exc:
        return {"read_status": "error", "error": str(exc)}, [f"{path.name}: {exc}"]
    uri = f"file:{path.resolve().as_posix()}?mode=ro"
    try:
        con = sqlite3.connect(uri, uri=True)
        con.execute("PRAGMA query_only = ON")
        cur = con.cursor()
        cur.execute("SELECT name, type FROM sqlite_master WHERE type IN ('table','view') AND name NOT LIKE 'sqlite_%' ORDER BY name")
        objs = cur.fetchall()
        tables: list[dict[str, Any]] = []
        for tname, ttype in objs:
            qname = '"' + tname.replace('"', '""') + '"'
            cnt = cur.execute(f"SELECT COUNT(*) FROM {qname}").fetchone()[0]
            cols_info = cur.execute(f"PRAGMA table_info({qname})").fetchall()
            headers = [c[1] for c in cols_info]
            raw_rows = cur.execute(f"SELECT * FROM {qname} LIMIT {max_rows}").fetchall()
            str_rows = [["" if v is None else str(v) for v in r] for r in raw_rows]
            tprof, tflags = profile_columns(headers, str_rows)
            tprof["name"] = tname
            tprof["object_type"] = ttype
            tprof["total_row_count"] = cnt
            tprof["primary_keys"] = [c[1] for c in cols_info if c[5]]
            tables.append(tprof)
            flags.extend(f"{path.name}.{tname}: {f}" for f in tflags)
        con.close()
        return {"read_status": "ok", "table_count": len(tables), "tables": tables}, flags
    except sqlite3.DatabaseError as exc:
        return {"read_status": "error", "error": f"SQLite error: {exc}"}, [f"{path.name}: SQLite error: {exc}"]


def extract_contract_keys(contract: Any) -> list[str]:
    if isinstance(contract, list):
        return [str(x) for x in contract if isinstance(x, str)]
    if isinstance(contract, dict):
        if isinstance(contract.get("required"), list):
            return [str(x) for x in contract["required"] if isinstance(x, str)]
        if isinstance(contract.get("required_fields"), list):
            return [str(x) for x in contract["required_fields"] if isinstance(x, str)]
        if isinstance(contract.get("properties"), dict):
            return list(contract["properties"].keys())
        return list(contract.keys())
    return []


def build_recommendations(tabular: dict[str, Any], sqlites: dict[str, Any], flags: list[str]) -> list[str]:
    recs: list[str] = []
    has_skew = any("skewed_or_heavy_tailed" in json.dumps(v) for v in (tabular, sqlites))
    has_rep = any("repeats (" in f for f in flags)
    has_low_cell = any("low-count level" in f for f in flags)
    if has_rep:
        recs.append("Repeated IDs detected: verify paired/repeated/clustered structure before using independent-sample tests.")
    if has_skew:
        recs.append("Skewed/heavy-tailed numeric column(s) detected: report median/IQR alongside mean/SD and consider non-parametric (Mann-Whitney / Wilcoxon / Spearman) sensitivity checks.")
    if has_low_cell:
        recs.append("Low categorical cell counts (<5) detected: prefer Fisher's exact test over asymptotic Pearson chi-square.")
    if not recs:
        recs.append("Inspect group sample sizes and variance equality; report effect size + 95% CI alongside exact p-values and multiplicity adjustments.")
    return recs


def run_intake(input_dir: Path, work_dir: Path) -> dict[str, Any]:
    work_dir.mkdir(parents=True, exist_ok=True)
    inventory: list[dict[str, Any]] = []
    tabular: dict[str, Any] = {}
    json_files: dict[str, Any] = {}
    sqlites: dict[str, Any] = {}
    quality_flags: list[str] = []
    input_errors: list[str] = []
    case_data: dict[str, Any] = {}
    task_md = ""

    if not input_dir.is_dir():
        input_errors.append(f"Input directory does not exist: {input_dir}")
    else:
        for p in sorted(input_dir.rglob("*")):
            if not p.is_file() or p.is_symlink():
                continue
            rel = p.relative_to(input_dir).as_posix()
            digest, err = sha256_file(p)
            rec = {"rel_path": rel, "size_bytes": p.stat().st_size, "sha256": digest, "ext": p.suffix.lower()}
            if err:
                rec["read_error"] = err
                input_errors.append(f"{rel}: {err}")
            inventory.append(rec)

            lname = p.name.lower()
            ext = p.suffix.lower()
            if lname == "case.json":
                txt, _, terr = read_text_safe(p)
                if txt is not None:
                    try:
                        case_data = json.loads(txt)
                    except json.JSONDecodeError as exc:
                        input_errors.append(f"{rel}: invalid JSON: {exc}")
                else:
                    input_errors.append(f"{rel}: {terr}")
            elif lname == "task.md":
                txt, _, _ = read_text_safe(p)
                task_md = txt or ""
            elif ext in (".csv", ".tsv"):
                prof, fl = profile_csv(p)
                tabular[rel] = prof
                quality_flags.extend(fl)
                if prof.get("read_status") != "ok":
                    input_errors.append(f"{rel}: {prof.get('error')}")
            elif ext in (".sqlite", ".sqlite3", ".db"):
                prof, fl = profile_sqlite(p)
                sqlites[rel] = prof
                quality_flags.extend(fl)
                if prof.get("read_status") != "ok":
                    input_errors.append(f"{rel}: {prof.get('error')}")
            elif ext == ".json":
                txt, _, terr = read_text_safe(p)
                if txt is None:
                    json_files[rel] = {"read_status": "error", "error": terr}
                    input_errors.append(f"{rel}: {terr}")
                else:
                    try:
                        obj = json.loads(txt)
                        json_files[rel] = {
                            "read_status": "ok",
                            "root_type": type(obj).__name__,
                            "length": len(obj) if isinstance(obj, (dict, list)) else 1,
                            "keys": list(obj.keys())[:30] if isinstance(obj, dict) else [],
                        }
                    except json.JSONDecodeError as exc:
                        json_files[rel] = {"read_status": "error", "error": str(exc)}
                        input_errors.append(f"{rel}: invalid JSON: {exc}")

    data_total = len(tabular) + len(sqlites) + len(json_files)
    data_ok = sum(1 for d in (*tabular.values(), *sqlites.values(), *json_files.values()) if d.get("read_status") == "ok")
    if input_errors and data_ok == 0:
        parse_status = "failed"
    elif input_errors or (data_total > 0 and data_ok < data_total):
        parse_status = "partial"
    elif not inventory:
        parse_status = "failed"
        input_errors.append("No readable input files found")
    else:
        parse_status = "ok"

    case_id = case_data.get("case_id")
    output_contract = case_data.get("output_contract")
    intake = {
        "schema_version": "1.0",
        "generated_at_utc": utc_now(),
        "input_dir": str(input_dir.resolve()),
        "work_dir": str(work_dir.resolve()),
        "case_id": case_id,
        "output_contract": output_contract,
        "required_contract_keys": extract_contract_keys(output_contract),
        "task_md_excerpt": task_md[:1500],
        "parse_status": parse_status,
        "initial_case_status": "blocked" if parse_status == "failed" else "partial",
        "inventory": inventory,
        "datasets": {"tabular": tabular, "sqlite": sqlites, "json": json_files},
        "quality_flags": quality_flags,
        "input_errors": input_errors,
        "method_recommendations": build_recommendations(tabular, sqlites, quality_flags),
    }
    (work_dir / "stats_intake.json").write_text(json.dumps(intake, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return intake


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Inspect and profile statistical analysis case inputs.")
    ap.add_argument("--input-dir", required=True)
    ap.add_argument("--work-dir", required=True)
    ap.add_argument("--init-output", default="", help="Optional path for honest early checkpoint result.json")
    args = ap.parse_args(argv)

    intake = run_intake(Path(args.input_dir), Path(args.work_dir))
    if args.init_output:
        out_p = Path(args.init_output)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        skel: dict[str, Any] = {
            "case_id": intake["case_id"],
            "parse_status": intake["parse_status"],
            "case_status": intake["initial_case_status"],
            "input_errors": intake["input_errors"],
            "quality_flags": intake["quality_flags"],
            "limitations": ["Early intake checkpoint; primary statistical calculations have not been completed yet."],
        }
        out_p.write_text(json.dumps(skel, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    summary = {
        "ok": True,
        "intake_path": str(Path(args.work_dir).resolve() / "stats_intake.json"),
        "case_id": intake["case_id"],
        "parse_status": intake["parse_status"],
        "initial_case_status": intake["initial_case_status"],
        "file_count": len(intake["inventory"]),
        "tabular_count": len(intake["datasets"]["tabular"]),
        "sqlite_count": len(intake["datasets"]["sqlite"]),
        "quality_flag_count": len(intake["quality_flags"]),
        "input_error_count": len(intake["input_errors"]),
        "method_recommendations": intake["method_recommendations"],
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
