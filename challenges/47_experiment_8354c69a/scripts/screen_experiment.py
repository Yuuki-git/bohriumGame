#!/usr/bin/env python3
"""Deterministic experimental result & anomaly screening toolkit.

Pure Python 3 standard library (including stdlib OOXML .xlsx sheet reader via
zipfile + xml.etree.ElementTree, with optional openpyxl fallback). Profiles
CSV/TSV, JSON/JSONL, .xlsx multi-sheet workbooks, and MATLAB/log text files
under --input-dir; computes group summary stats (n, mean, SD, CV%, median, MAD,
IQR), screens candidate anomalies via modified Z-score (|0.6745*(x-med)/MAD|>3.5)
and Tukey 1.5*IQR fences, flags run-order/batch drift, <LOD/OVR/NaN sentinels,
duplicate IDs, and raw-vs-excluding-anomaly sensitivity deltas without modifying
any raw input file.

Usage:
  PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/screen_experiment.py \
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
import re
import statistics
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any

try:
    csv.field_size_limit(min(sys.maxsize, 10 * 1024 * 1024))
except OverflowError:
    csv.field_size_limit(2**31 - 1)

MISSING_TOKENS = {"", "na", "n/a", "nan", "null", "none", "nil", "missing", "-"}
CENSORED_RE = re.compile(r"^(?:<\s*(?:lod|loq|dl|\d)|>\s*(?:ulq|max|\d)|nd|blq|ovr|sat(?:urated)?|overrange)$", re.I)
GROUP_COL_RE = re.compile(r"(?:^|_)(?:group|batch|plate|channel|condition|treatment|estimator|model|split|fold|sample_?type|control|material)(?:$|_)", re.I)
ORDER_COL_RE = re.compile(r"(?:^|_)(?:run|order|time|cycle|seq|step|timestamp|idx|index)(?:$|_)", re.I)
ID_COL_RE = re.compile(r"(?:^|_)(?:sample_?id|specimen|record_?id|trace_?id|well|id)(?:$|_)", re.I)
UNIT_RE = re.compile(r"\(([^()]{1,32})\)|\[([^\[\]]{1,32})\]")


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
            return raw.decode(fb), fb, f"Decoded using fallback '{fb}'"
        except UnicodeDecodeError:
            pass
    return None, None, "Unable to decode text"


def quantile_r7(sv: list[float], p: float) -> float:
    n = len(sv)
    if n == 0:
        return float("nan")
    if n == 1:
        return sv[0]
    h = (n - 1) * p
    lo = int(math.floor(h))
    hi = min(n - 1, lo + 1)
    return sv[lo] + (h - lo) * (sv[hi] - sv[lo])


def _spearman_r(xs: list[float], ys: list[float]) -> float | None:
    n = len(xs)
    if n < 5:
        return None

    def _rk(vs: list[float]) -> list[float]:
        order = sorted(range(n), key=lambda i: vs[i])
        out = [0.0] * n
        i = 0
        while i < n:
            j = i
            while j + 1 < n and vs[order[j + 1]] == vs[order[i]]:
                j += 1
            av = 0.5 * (i + j) + 1.0
            for k in range(i, j + 1):
                out[order[k]] = av
            i = j + 1
        return out

    rx, ry = _rk(xs), _rk(ys)
    mx, my = statistics.mean(rx), statistics.mean(ry)
    sxx = sum((a - mx) ** 2 for a in rx)
    syy = sum((b - my) ** 2 for b in ry)
    if sxx == 0 or syy == 0:
        return None
    return round(sum((a - mx) * (b - my) for a, b in zip(rx, ry)) / math.sqrt(sxx * syy), 4)


def screen_table(source_label: str, headers: list[str], rows: list[list[str]]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    anomalies: list[dict[str, Any]] = []
    n_rows = len(rows)
    col_summaries: list[dict[str, Any]] = []

    # Identify helper ID / group / order columns
    id_col_idx = next((i for i, h in enumerate(headers) if ID_COL_RE.search(h)), None)
    group_cols = [(i, h) for i, h in enumerate(headers) if GROUP_COL_RE.search(h)]
    order_col_idx = next((i for i, h in enumerate(headers) if ORDER_COL_RE.search(h)), None)

    # Duplicate IDs check
    dup_ids: list[str] = []
    if id_col_idx is not None:
        id_counts = collections.Counter(r[id_col_idx].strip() for r in rows if id_col_idx < len(r) and r[id_col_idx].strip())
        dup_ids = [k for k, c in id_counts.items() if c > 1]
        if dup_ids:
            anomalies.append({
                "anomaly_id": f"{source_label}::DUP_ID",
                "source": source_label,
                "kind": "duplicate_sample_id",
                "severity": "medium",
                "column": headers[id_col_idx],
                "detail": f"Repeated sample IDs detected ({len(dup_ids)} unique repeated): {dup_ids[:8]}",
            })

    for idx, h in enumerate(headers):
        raw_vals = [r[idx].strip() if idx < len(r) else "" for r in rows]
        censored_rows: list[tuple[int, str]] = []
        num_pairs: list[tuple[int, float]] = []
        missing_cnt = 0
        non_num_other = 0
        for r_i, v in enumerate(raw_vals, 1):
            vl = v.lower()
            if vl in MISSING_TOKENS:
                missing_cnt += 1
                continue
            if CENSORED_RE.match(v):
                censored_rows.append((r_i, v))
                continue
            try:
                f = float(v.replace(",", ""))
                if math.isfinite(f):
                    num_pairs.append((r_i, f))
                else:
                    censored_rows.append((r_i, v))
            except ValueError:
                non_num_other += 1

        unit_m = UNIT_RE.search(h)
        unit_hint = (unit_m.group(1) or unit_m.group(2)).strip() if unit_m else None
        col_rec: dict[str, Any] = {
            "name": h,
            "unit_hint": unit_hint,
            "missing_count": missing_cnt,
            "censored_or_sentinel_count": len(censored_rows),
        }
        if censored_rows:
            anomalies.append({
                "anomaly_id": f"{source_label}::{h}::CENSORED",
                "source": source_label,
                "kind": "censored_or_saturated_value",
                "severity": "high",
                "column": h,
                "rows": [ri for ri, _ in censored_rows[:10]],
                "values": [val for _, val in censored_rows[:10]],
                "detail": f"{len(censored_rows)} below-LOD/saturated/sentinel token(s) in '{h}'",
            })

        if num_pairs and non_num_other == 0 and idx != order_col_idx:
            vals = [v for _, v in num_pairs]
            sv = sorted(vals)
            n = len(vals)
            mean = statistics.mean(vals)
            sd = statistics.stdev(vals) if n >= 2 else 0.0
            cv_pct = (100.0 * sd / abs(mean)) if (n >= 2 and abs(mean) > 1e-12) else None
            med = quantile_r7(sv, 0.5)
            q1 = quantile_r7(sv, 0.25)
            q3 = quantile_r7(sv, 0.75)
            iqr = q3 - q1
            mad = statistics.median([abs(x - med) for x in vals])
            lo_f, hi_f = q1 - 1.5 * iqr, q3 + 1.5 * iqr

            flagged_rows: list[dict[str, Any]] = []
            for r_i, x in num_pairs:
                mod_z = (0.6745 * (x - med) / mad) if mad > 1e-12 else 0.0
                iqr_out = bool(iqr > 0 and (x < lo_f or x > hi_f))
                mz_out = bool(abs(mod_z) > 3.5)
                if iqr_out or mz_out:
                    rid = rows[r_i - 1][id_col_idx].strip() if (id_col_idx is not None and id_col_idx < len(rows[r_i - 1])) else f"row_{r_i}"
                    flagged_rows.append({
                        "row": r_i,
                        "record_id": rid,
                        "value": round(x, 6),
                        "mod_z": round(mod_z, 3),
                        "iqr_flag": iqr_out,
                        "mad_flag": mz_out,
                    })

            # Sensitivity delta WITH vs WITHOUT flagged points
            sensitivity = None
            if flagged_rows and n - len(flagged_rows) >= 2:
                flagged_set = {f["row"] for f in flagged_rows}
                clean_vals = [x for ri, x in num_pairs if ri not in flagged_set]
                c_mean = statistics.mean(clean_vals)
                c_med = statistics.median(clean_vals)
                sensitivity = {
                    "n_raw": n,
                    "n_without_flagged": len(clean_vals),
                    "mean_raw": round(mean, 6),
                    "mean_without_flagged": round(c_mean, 6),
                    "mean_delta": round(c_mean - mean, 6),
                    "median_raw": round(med, 6),
                    "median_without_flagged": round(c_med, 6),
                }
                anomalies.append({
                    "anomaly_id": f"{source_label}::{h}::OUTLIER",
                    "source": source_label,
                    "kind": "statistical_outlier_candidate",
                    "severity": "high" if any(f["mad_flag"] and f["iqr_flag"] for f in flagged_rows) else "medium",
                    "column": h,
                    "flagged_count": len(flagged_rows),
                    "examples": flagged_rows[:6],
                    "sensitivity": sensitivity,
                    "detail": f"{len(flagged_rows)} candidate outlier(s) in '{h}' (Tukey 1.5*IQR / MAD |z|>3.5; threshold flag only, not proof of bad sample)",
                })

            # Replicate dispersion check per primary group column
            group_stats: dict[str, Any] = {}
            if group_cols:
                gi, gname = group_cols[0]
                by_g: dict[str, list[float]] = collections.defaultdict(list)
                for r_i, x in num_pairs:
                    gv = rows[r_i - 1][gi].strip() if gi < len(rows[r_i - 1]) else "unknown"
                    by_g[gv].append(x)
                for gv, gvals in sorted(by_g.items()):
                    gm = statistics.mean(gvals)
                    gsd = statistics.stdev(gvals) if len(gvals) >= 2 else 0.0
                    gcv = (100.0 * gsd / abs(gm)) if (len(gvals) >= 2 and abs(gm) > 1e-12) else None
                    group_stats[gv] = {"n": len(gvals), "mean": round(gm, 6), "sd": round(gsd, 6), "cv_pct": round(gcv, 2) if gcv is not None else None}
                    if gcv is not None and gcv > 20.0 and len(gvals) >= 3:
                        anomalies.append({
                            "anomaly_id": f"{source_label}::{h}::{gv}::HIGH_CV",
                            "source": source_label,
                            "kind": "high_replicate_dispersion",
                            "severity": "medium",
                            "column": h,
                            "group": f"{gname}={gv}",
                            "cv_pct": round(gcv, 2),
                            "detail": f"High within-group dispersion (CV={gcv:.1f}% > 20%) in '{h}' for {gname}={gv}",
                        })

            # Monotonic run-order drift check
            drift_rho = None
            if order_col_idx is not None:
                ord_xs, ord_ys = [], []
                for r_i, x in num_pairs:
                    ov = rows[r_i - 1][order_col_idx].strip() if order_col_idx < len(rows[r_i - 1]) else ""
                    try:
                        ord_xs.append(float(ov))
                        ord_ys.append(x)
                    except ValueError:
                        pass
                drift_rho = _spearman_r(ord_xs, ord_ys)
                if drift_rho is not None and abs(drift_rho) >= 0.75 and len(ord_xs) >= 6:
                    anomalies.append({
                        "anomaly_id": f"{source_label}::{h}::DRIFT",
                        "source": source_label,
                        "kind": "monotonic_run_order_drift",
                        "severity": "medium",
                        "column": h,
                        "spearman_rho": drift_rho,
                        "detail": f"Strong monotonic trend with '{headers[order_col_idx]}' (Spearman rho={drift_rho})",
                    })

            col_rec.update({
                "inferred_type": "numeric",
                "n": n,
                "mean": round(mean, 6),
                "sd": round(sd, 6),
                "cv_pct": round(cv_pct, 2) if cv_pct is not None else None,
                "median": round(med, 6),
                "mad": round(mad, 6),
                "iqr": round(iqr, 6),
                "min": round(sv[0], 6),
                "max": round(sv[-1], 6),
                "flagged_outlier_count": len(flagged_rows),
                "run_order_spearman_rho": drift_rho,
                "group_stats": group_stats if len(group_stats) <= 12 else {"group_count": len(group_stats)},
            })
        else:
            non_empty = [v for v in raw_vals if v.lower() not in MISSING_TOKENS]
            col_rec.update({
                "inferred_type": "categorical_or_id",
                "non_missing_count": len(non_empty),
                "unique_count": len(set(non_empty)),
                "top_values": [{"value": k, "count": c} for k, c in collections.Counter(non_empty).most_common(6)],
            })
        col_summaries.append(col_rec)

    return {"row_count": n_rows, "col_count": len(headers), "duplicate_sample_ids": dup_ids[:10], "columns": col_summaries}, anomalies


def read_xlsx_stdlib(path: Path, max_rows_per_sheet: int = 50000) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Pure-stdlib OOXML .xlsx reader supporting multiple sheets without openpyxl."""
    anomalies: list[dict[str, Any]] = []
    try:
        with zipfile.ZipFile(path, "r") as zf:
            names = set(zf.namelist())
            shared: list[str] = []
            if "xl/sharedStrings.xml" in names:
                root = ET.fromstring(zf.read("xl/sharedStrings.xml"))
                for si in root.iter():
                    if si.tag.endswith("}si") or si.tag == "si":
                        shared.append("".join(t.text or "" for t in si.iter() if t.tag.endswith("}t") or t.tag == "t"))
            sheet_entries: list[tuple[str, str]] = []
            if "xl/workbook.xml" in names and "xl/_rels/workbook.xml.rels" in names:
                wb = ET.fromstring(zf.read("xl/workbook.xml"))
                rels = ET.fromstring(zf.read("xl/_rels/workbook.xml.rels"))
                rid_to_target = {r.attrib.get("Id", ""): r.attrib.get("Target", "") for r in rels}
                for sh in wb.iter():
                    if sh.tag.endswith("}sheet") or sh.tag == "sheet":
                        sname = sh.attrib.get("name", "Sheet")
                        rid = next((v for k, v in sh.attrib.items() if k.endswith("}id") or k == "r:id"), "")
                        tgt = rid_to_target.get(rid, "").lstrip("/")
                        if tgt and not tgt.startswith("xl/"):
                            tgt = "xl/" + tgt
                        if tgt in names:
                            sheet_entries.append((sname, tgt))
            if not sheet_entries:
                sheet_entries = [(Path(n).stem, n) for n in sorted(names) if n.startswith("xl/worksheets/sheet") and n.endswith(".xml")]

            sheets_out: list[dict[str, Any]] = []
            for sname, spath in sheet_entries:
                sroot = ET.fromstring(zf.read(spath))
                grid: list[list[str]] = []
                for row_el in sroot.iter():
                    if not (row_el.tag.endswith("}row") or row_el.tag == "row"):
                        continue
                    row_vals: list[str] = []
                    for c_el in row_el:
                        if not (c_el.tag.endswith("}c") or c_el.tag == "c"):
                            continue
                        ctype = c_el.attrib.get("t", "")
                        val = ""
                        if ctype == "inlineStr":
                            val = "".join(t.text or "" for t in c_el.iter() if t.tag.endswith("}t") or t.tag == "t")
                        else:
                            v_el = next((ch for ch in c_el if ch.tag.endswith("}v") or ch.tag == "v"), None)
                            if v_el is not None and v_el.text is not None:
                                if ctype == "s":
                                    idx_s = int(v_el.text)
                                    val = shared[idx_s] if 0 <= idx_s < len(shared) else v_el.text
                                else:
                                    val = v_el.text
                        row_vals.append(val)
                    if any(x.strip() for x in row_vals):
                        grid.append(row_vals)
                    if len(grid) > max_rows_per_sheet:
                        break
                if len(grid) >= 2:
                    headers = [h.strip() or f"col_{i+1}" for i, h in enumerate(grid[0])]
                    tprof, tanoms = screen_table(f"{path.name}::{sname}", headers, grid[1:])
                    tprof["sheet_name"] = sname
                    sheets_out.append(tprof)
                    anomalies.extend(tanoms)
                else:
                    sheets_out.append({"sheet_name": sname, "row_count": len(grid), "col_count": len(grid[0]) if grid else 0, "note": "Header-only or sparse sheet"})
            return {"read_status": "ok", "sheet_count": len(sheets_out), "sheets": sheets_out}, anomalies
    except Exception as exc:
        return {"read_status": "error", "error": f"XLSX parse failed: {type(exc).__name__}: {exc}"}, []


def run_screen(input_dir: Path, work_dir: Path) -> dict[str, Any]:
    work_dir.mkdir(parents=True, exist_ok=True)
    inventory: list[dict[str, Any]] = []
    tables: dict[str, Any] = {}
    workbooks: dict[str, Any] = {}
    anomalies: list[dict[str, Any]] = []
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
            ext = p.suffix.lower()
            rec: dict[str, Any] = {"rel_path": rel, "size_bytes": p.stat().st_size, "sha256": digest, "ext": ext}
            if err:
                rec["read_error"] = err
                input_errors.append(f"{rel}: {err}")
            inventory.append(rec)

            lname = p.name.lower()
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
                txt, enc, warn = read_text_safe(p)
                if txt is None:
                    tables[rel] = {"read_status": "error", "error": warn}
                    input_errors.append(f"{rel}: {warn}")
                else:
                    delim = "\t" if ext == ".tsv" else ","
                    lines = [ln for ln in txt.splitlines() if ln.strip()]
                    if not lines:
                        tables[rel] = {"read_status": "error", "error": "Empty tabular file"}
                        input_errors.append(f"{rel}: empty file")
                    else:
                        if delim == "," and "\t" in lines[0] and "," not in lines[0]:
                            delim = "\t"
                        rdr = list(csv.reader(lines, delimiter=delim))
                        prof, tanoms = screen_table(rel, rdr[0], rdr[1:])
                        prof["read_status"] = "ok"
                        prof["encoding"] = enc
                        tables[rel] = prof
                        anomalies.extend(tanoms)
            elif ext == ".xlsx":
                wprof, wanoms = read_xlsx_stdlib(p)
                workbooks[rel] = wprof
                anomalies.extend(wanoms)
                if wprof.get("read_status") != "ok":
                    input_errors.append(f"{rel}: {wprof.get('error')}")
            elif ext == ".json":
                txt, _, terr = read_text_safe(p)
                if txt is None:
                    input_errors.append(f"{rel}: {terr}")
                else:
                    try:
                        obj = json.loads(txt)
                        if isinstance(obj, list) and obj and all(isinstance(x, dict) for x in obj[:10]):
                            hdrs = sorted({k for row in obj[:200] if isinstance(row, dict) for k in row.keys()})
                            rows_j = [["" if row.get(k) is None else str(row.get(k)) for k in hdrs] for row in obj if isinstance(row, dict)]
                            prof, tanoms = screen_table(rel, hdrs, rows_j)
                            prof["read_status"] = "ok"
                            tables[rel] = prof
                            anomalies.extend(tanoms)
                    except json.JSONDecodeError as exc:
                        input_errors.append(f"{rel}: invalid JSON: {exc}")

    parsed_objs = [*tables.values(), *workbooks.values()]
    ok_objs = [x for x in parsed_objs if x.get("read_status") == "ok"]
    if input_errors and not ok_objs:
        parse_status = "failed"
    elif input_errors or (parsed_objs and len(ok_objs) < len(parsed_objs)):
        parse_status = "partial"
    elif not inventory:
        parse_status = "failed"
        input_errors.append("No readable input files found")
    else:
        parse_status = "ok"

    screen = {
        "schema_version": "1.0",
        "generated_at_utc": utc_now(),
        "input_dir": str(input_dir.resolve()),
        "work_dir": str(work_dir.resolve()),
        "case_id": case_data.get("case_id"),
        "output_contract": case_data.get("output_contract"),
        "task_md_excerpt": task_md[:1500],
        "parse_status": parse_status,
        "initial_case_status": "blocked" if parse_status == "failed" else "partial",
        "inventory": inventory,
        "tables": tables,
        "workbooks": workbooks,
        "anomalies": anomalies,
        "high_severity_anomalies": [a["anomaly_id"] for a in anomalies if a.get("severity") == "high"],
        "input_errors": input_errors,
    }
    (work_dir / "experiment_screen.json").write_text(json.dumps(screen, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return screen


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Screen experimental results & detect candidate anomalies.")
    ap.add_argument("--input-dir", required=True)
    ap.add_argument("--work-dir", required=True)
    ap.add_argument("--init-output", default="", help="Optional early checkpoint result.json path")
    args = ap.parse_args(argv)

    screen = run_screen(Path(args.input_dir), Path(args.work_dir))
    if args.init_output:
        out_p = Path(args.init_output)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        skel = {
            "case_id": screen["case_id"],
            "parse_status": screen["parse_status"],
            "case_status": screen["initial_case_status"],
            "input_errors": screen["input_errors"],
            "anomalies_screened": len(screen["anomalies"]),
            "limitations": ["Early screening checkpoint; cause ranking and verification checks pending."],
        }
        out_p.write_text(json.dumps(skel, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print(json.dumps({
        "ok": True,
        "screen_path": str(Path(args.work_dir).resolve() / "experiment_screen.json"),
        "case_id": screen["case_id"],
        "parse_status": screen["parse_status"],
        "initial_case_status": screen["initial_case_status"],
        "file_count": len(screen["inventory"]),
        "table_count": len(screen["tables"]),
        "workbook_count": len(screen["workbooks"]),
        "anomaly_count": len(screen["anomalies"]),
        "high_severity_anomalies": screen["high_severity_anomalies"],
        "input_error_count": len(screen["input_errors"]),
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
