#!/usr/bin/env python3
"""Deterministic storage/encoding fault scanner for published aggregate-table cleaning.

Pure Python 3 standard library. Read-only inventory of /input (SHA-256, encoding
diagnostics, case_id, output_contract, workorder/dictionary files) + cell-level
storage/encoding fault detection on CSV/TSV/JSON tables:
  - Non-UTF-8 / BOM / mojibake indicators
  - Unicode minus (U+2212 / en-dash / em-dash) in numeric tokens
  - European comma decimal / narrow or non-breaking spaces / fullwidth digits
  - Micro-sign inconsistency (U+00B5 vs U+03BC) or embedded units in numeric cells
  - Leading/trailing whitespace & mixed-case/whitespace near-duplicate rows
  - Missing/censored/sentinel tokens (<LOD, ND, NA, -999) preserved distinct from 0

Usage:
  PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/scan_table_faults.py \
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
import re
from pathlib import Path
from typing import Any

try:
    csv.field_size_limit(min(sys.maxsize, 10 * 1024 * 1024))
except OverflowError:
    csv.field_size_limit(2**31 - 1)

MISSING_TOKENS = {"", "na", "n/a", "nan", "null", "none", "nil", "missing", "nd", "n.d.", "-", "--"}
CENSORED_RE = re.compile(r"^(?:<\s*(?:lod|loq|dl|\d)|>\s*(?:ulq|max|\d)|blq|ovr)$", re.I)
SENTINEL_RE = re.compile(r"^(?:-999|-9999|-99999|9999|99999)(?:\.0+)?$")
UNICODE_MINUS_RE = re.compile(r"[\u2212\u2013\u2014]\s*\d")
COMMA_DEC_RE = re.compile(r"^[+-−–]?\d{1,3}(?:[ \u00a0\u2009]\d{3})*,\d+$|^[+-−–]?\d+,\d+$")
THIN_NBSP_RE = re.compile(r"[\u00a0\u2009\u202f\u200b\ufeff]")
FULLWIDTH_NUM_RE = re.compile(r"[０-９．，－＋]")
MOJIBAKE_RE = re.compile(r"(?:Ã.|Â.|â€|ï»¿|\ufffd)")
EMBEDDED_UNIT_RE = re.compile(r"^[+-−]?\d+(?:[.,]\d+)?\s*(?:%|mg/L|ug/L|μg/L|µg/L|mg/g|mmol/g|kg|g|mg|cm|mm|nm|°C|℃|K|kPa|MPa)$")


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


def read_text_diag(path: Path) -> tuple[str | None, str | None, str | None]:
    try:
        raw = path.read_bytes()
    except OSError as exc:
        return None, None, f"{type(exc).__name__}: {exc}"
    if b"\x00" in raw:
        return None, "binary", "Binary NUL bytes detected"
    has_bom = raw.startswith(b"\xef\xbb\xbf")
    for enc in ("utf-8-sig", "utf-8"):
        try:
            txt = raw.decode(enc)
            return txt, ("utf-8-bom" if has_bom else "utf-8"), ("UTF-8 BOM present" if has_bom else None)
        except UnicodeDecodeError:
            pass
    for fb in ("gb18030", "cp1252", "latin-1"):
        try:
            return raw.decode(fb), fb, f"Non-UTF-8 encoding detected; decoded with '{fb}'"
        except UnicodeDecodeError:
            pass
    return None, None, "Unable to decode text"


def classify_cell_faults(raw: str) -> list[str]:
    faults: list[str] = []
    if raw != raw.strip():
        faults.append("leading_or_trailing_whitespace")
    s = raw.strip()
    if not s:
        return faults
    if THIN_NBSP_RE.search(raw):
        faults.append("nbsp_or_zero_width_char")
    if MOJIBAKE_RE.search(s):
        faults.append("mojibake_or_replacement_char")
    if FULLWIDTH_NUM_RE.search(s):
        faults.append("fullwidth_numeric_chars")
    if UNICODE_MINUS_RE.search(s):
        faults.append("unicode_minus_or_dash")
    if COMMA_DEC_RE.match(s):
        faults.append("comma_decimal_or_locale_space")
    if "\u00b5" in s:
        faults.append("micro_sign_u00b5")
    if EMBEDDED_UNIT_RE.match(s):
        faults.append("embedded_unit_in_numeric_cell")
    if SENTINEL_RE.match(s):
        faults.append("suspected_numeric_sentinel")
    if CENSORED_RE.match(s):
        faults.append("censored_or_lod_token")
    return faults


def scan_csv(path: Path, rel: str) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    txt, enc, warn = read_text_diag(path)
    if txt is None:
        return {"read_status": "error", "error": warn}, []
    delim = "\t" if path.suffix.lower() == ".tsv" else ","
    lines = txt.splitlines()
    if not lines:
        return {"read_status": "error", "error": "Empty tabular file"}, []
    if delim == "," and "\t" in lines[0] and "," not in lines[0]:
        delim = "\t"
    rdr = list(csv.reader(lines, delimiter=delim))
    headers = rdr[0]
    rows = [r for r in rdr[1:] if any(c.strip() for c in r)]

    fault_records: list[dict[str, Any]] = []
    fault_counts: collections.Counter[str] = collections.Counter()
    missing_by_col: dict[str, int] = {h: 0 for h in headers}
    col_faults: dict[str, collections.Counter[str]] = {h: collections.Counter() for h in headers}

    for r_idx, row in enumerate(rows, 1):
        for c_idx, h in enumerate(headers):
            raw = row[c_idx] if c_idx < len(row) else ""
            s = raw.strip()
            if s.lower() in MISSING_TOKENS:
                missing_by_col[h] += 1
            fl = classify_cell_faults(raw)
            if fl:
                for f in fl:
                    fault_counts[f] += 1
                    col_faults[h][f] += 1
                if len(fault_records) < 200:
                    fault_records.append({
                        "file": rel,
                        "row_index": r_idx,
                        "column": h,
                        "raw_token": raw,
                        "faults": fl,
                    })

    # Exact and near-duplicate rows (normalized whitespace & case)
    exact_dups = len(rows) - len({tuple(r) for r in rows})
    norm_rows = [tuple(re.sub(r"\s+", " ", c).strip().lower() for c in r) for r in rows]
    near_dups = len(rows) - len(set(norm_rows))

    summary = {
        "read_status": "ok",
        "encoding": enc,
        "encoding_warning": warn,
        "delimiter": delim,
        "row_count": len(rows),
        "col_count": len(headers),
        "headers": headers,
        "exact_duplicate_rows": exact_dups,
        "near_duplicate_rows": max(0, near_dups - exact_dups),
        "missing_counts_by_column": missing_by_col,
        "fault_counts": dict(fault_counts),
        "faults_by_column": {h: dict(c) for h, c in col_faults.items() if c},
    }
    return summary, fault_records


def run_scan(input_dir: Path, work_dir: Path) -> dict[str, Any]:
    work_dir.mkdir(parents=True, exist_ok=True)
    inventory: list[dict[str, Any]] = []
    tables: dict[str, Any] = {}
    fault_samples: list[dict[str, Any]] = []
    input_errors: list[str] = []
    case_data: dict[str, Any] = {}
    task_md = ""
    docs_found: list[str] = []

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
                txt, _, terr = read_text_diag(p)
                if txt is not None:
                    try:
                        case_data = json.loads(txt)
                    except json.JSONDecodeError as exc:
                        input_errors.append(f"{rel}: invalid JSON: {exc}")
                else:
                    input_errors.append(f"{rel}: {terr}")
            elif lname == "task.md":
                txt, _, _ = read_text_diag(p)
                task_md = txt or ""
            elif ext in (".csv", ".tsv"):
                tsum, tfaults = scan_csv(p, rel)
                tables[rel] = tsum
                fault_samples.extend(tfaults)
                if tsum.get("read_status") != "ok":
                    input_errors.append(f"{rel}: {tsum.get('error')}")
            elif any(k in lname for k in ("dict", "workorder", "rule", "qc", "schema", "readme", "note")):
                docs_found.append(rel)

    ok_tables = [t for t in tables.values() if t.get("read_status") == "ok"]
    if input_errors and not ok_tables:
        parse_status = "failed"
    elif input_errors or (tables and len(ok_tables) < len(tables)):
        parse_status = "partial"
    elif not inventory:
        parse_status = "failed"
        input_errors.append("No readable input files found")
    else:
        parse_status = "ok"

    report = {
        "schema_version": "1.0",
        "generated_at_utc": utc_now(),
        "input_dir": str(input_dir.resolve()),
        "work_dir": str(work_dir.resolve()),
        "case_id": case_data.get("case_id"),
        "output_contract": case_data.get("output_contract"),
        "task_md_excerpt": task_md[:1500],
        "reference_docs_found": docs_found,
        "parse_status": parse_status,
        "initial_case_status": "blocked" if parse_status == "failed" else "partial",
        "inventory": inventory,
        "tables": tables,
        "fault_samples": fault_samples[:200],
        "total_fault_cells_sampled": len(fault_samples),
        "input_errors": input_errors,
    }
    (work_dir / "cleaning_scan.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return report


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Scan aggregate tables for storage/encoding faults.")
    ap.add_argument("--input-dir", required=True)
    ap.add_argument("--work-dir", required=True)
    ap.add_argument("--init-output", default="", help="Optional honest early checkpoint result.json path")
    args = ap.parse_args(argv)

    rep = run_scan(Path(args.input_dir), Path(args.work_dir))
    if args.init_output:
        out_p = Path(args.init_output)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        skel = {
            "case_id": rep["case_id"],
            "parse_status": rep["parse_status"],
            "case_status": rep["initial_case_status"],
            "input_errors": rep["input_errors"],
            "limitations": ["Early fault-scan checkpoint; workorder cleaning and reconciliation pending."],
        }
        out_p.write_text(json.dumps(skel, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print(json.dumps({
        "ok": True,
        "scan_path": str(Path(args.work_dir).resolve() / "cleaning_scan.json"),
        "case_id": rep["case_id"],
        "parse_status": rep["parse_status"],
        "initial_case_status": rep["initial_case_status"],
        "table_count": len(rep["tables"]),
        "total_fault_cells_sampled": rep["total_fault_cells_sampled"],
        "reference_docs_found": rep["reference_docs_found"],
        "input_error_count": len(rep["input_errors"]),
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
