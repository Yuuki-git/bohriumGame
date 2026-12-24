#!/usr/bin/env python3
"""Deterministic read-only /input inventory, contract extraction, and table/PDF/JSON profiler
for Paper Data Normalizer (Ch05). Pure Python stdlib (+ graceful PyMuPDF/pypdf for PDFs).
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import pathlib
import re
import sys
import xml.etree.ElementTree as ET
import zipfile
from typing import Any, Dict, List, Optional

sys.dont_write_bytecode = True

COMMA_DEC_RE = re.compile(r"(?<![\d.])\d+,\d{1,3}(?!\d)")
DOT_DEC_RE = re.compile(r"(?<![\d,])\d+\.\d+")
UNIT_COL_RE = re.compile(r"unit|单位", re.I)


def sha256_file(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _import_pymupdf():
    try:
        import pymupdf  # type: ignore
        return pymupdf
    except Exception:
        try:
            import fitz  # type: ignore
            return fitz
        except Exception:
            return None


def _extract_pdf_info(path: pathlib.Path) -> Dict[str, Any]:
    mod = _import_pymupdf()
    pages = 0
    low_pages: List[int] = []
    if mod is not None:
        try:
            doc = mod.open(str(path))
            pages = len(doc)
            for i, p in enumerate(doc, start=1):
                if len((p.get_text("text") or "").strip()) < 40:
                    low_pages.append(i)
            doc.close()
            qual = "failed" if pages and len(low_pages) == pages else ("partial" if low_pages else "ok")
            return {"readable": qual != "failed", "parse_quality": qual, "page_count": pages, "low_text_pages": low_pages, "engine": "pymupdf"}
        except Exception:
            pass
    try:
        import pypdf  # type: ignore
        r = pypdf.PdfReader(str(path))
        pages = len(r.pages)
        for i, p in enumerate(r.pages, start=1):
            if len((p.extract_text() or "").strip()) < 40:
                low_pages.append(i)
        qual = "failed" if pages and len(low_pages) == pages else ("partial" if low_pages else "ok")
        return {"readable": qual != "failed", "parse_quality": qual, "page_count": pages, "low_text_pages": low_pages, "engine": "pypdf"}
    except Exception as exc:
        return {"readable": False, "parse_quality": "failed", "page_count": None, "low_text_pages": [], "engine": f"unavailable:{exc}"}


def _profile_table(headers: List[str], rows: List[List[str]]) -> Dict[str, Any]:
    comma_hits = 0
    dot_hits = 0
    distinct_units: set[str] = set()
    unit_cols = [i for i, h in enumerate(headers) if UNIT_COL_RE.search(h)]
    for r in rows[:500]:
        for idx, cell in enumerate(r):
            s = str(cell).strip()
            if COMMA_DEC_RE.search(s):
                comma_hits += 1
            if DOT_DEC_RE.search(s):
                dot_hits += 1
            if idx in unit_cols and s:
                distinct_units.add(s)
    return {
        "row_count": len(rows),
        "headers": headers,
        "comma_decimal_cues": comma_hits,
        "dot_decimal_cues": dot_hits,
        "distinct_unit_tokens": sorted(distinct_units)[:40],
    }


def _read_csv_tsv(path: pathlib.Path, delim: str) -> Dict[str, Any]:
    raw = path.read_text(encoding="utf-8-sig", errors="replace")
    rows = list(csv.reader(io.StringIO(raw), delimiter=delim))
    if not rows:
        return {"readable": False, "parse_quality": "partial", "tables": []}
    headers = [c.strip() or f"col_{i+1}" for i, c in enumerate(rows[0])]
    return {"readable": True, "parse_quality": "ok", "tables": [{"name": path.stem, **_profile_table(headers, rows[1:])}]}


def _read_xlsx(path: pathlib.Path) -> Dict[str, Any]:
    tables: List[Dict[str, Any]] = []
    try:
        with zipfile.ZipFile(path, "r") as zf:
            names = set(zf.namelist())
            shared: List[str] = []
            if "xl/sharedStrings.xml" in names:
                sr = ET.fromstring(zf.read("xl/sharedStrings.xml"))
                for si in sr:
                    if si.tag.endswith("}si") or si.tag == "si":
                        shared.append("".join(el.text or "" for el in si.iter() if el.tag.endswith("}t") or el.tag == "t"))
            for sf in sorted(n for n in names if re.match(r"xl/worksheets/sheet\d+\.xml$", n)):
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
                            i = int(v_el.text)
                            rvals.append(shared[i] if 0 <= i < len(shared) else v_el.text)
                        elif ct == "inlineStr" and is_el is not None:
                            rvals.append("".join(t.text or "" for t in is_el.iter() if t.tag.endswith("}t") or t.tag == "t"))
                        elif v_el is not None and v_el.text is not None:
                            rvals.append(v_el.text)
                        else:
                            rvals.append("")
                    if any(x != "" for x in rvals):
                        grid.append(rvals)
                if grid:
                    tables.append({"name": pathlib.Path(sf).stem, **_profile_table(grid[0], grid[1:])})
        return {"readable": len(tables) > 0, "parse_quality": "ok" if tables else "partial", "tables": tables}
    except Exception:
        return {"readable": False, "parse_quality": "failed", "tables": []}


def extract_contract_summary(case_data: Dict[str, Any]) -> Dict[str, Any]:
    oc = case_data.get("output_contract")
    required_keys: List[str] = []
    allowed_enums: Dict[str, List[str]] = {}
    required_files: List[str] = []

    def walk(obj: Any, prefix: str = "") -> None:
        if isinstance(obj, dict):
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
    }


def build_early_partial(intake: Dict[str, Any]) -> Dict[str, Any]:
    contract = intake["contract"]
    oc = contract.get("output_contract")
    out: Dict[str, Any] = {}
    if isinstance(oc, dict) and not isinstance(oc.get("properties"), dict):
        for k, v in oc.items():
            out[k] = v
    if contract.get("case_id") is not None:
        out["case_id"] = contract["case_id"]
    if oc is not None and "output_contract" not in out:
        out["output_contract"] = oc
    out["parse_status"] = intake["parse_status"]
    out["case_status"] = "blocked" if intake["parse_status"] == "failed" else "partial"
    out["missing_information"] = intake["missing_information"]
    out["contract_coverage"] = {"missing": contract.get("required_keys") or []}
    return out


def inspect_records_case(input_dir: pathlib.Path) -> Dict[str, Any]:
    inventory: List[Dict[str, Any]] = []
    missing_info: List[str] = []
    case_data: Dict[str, Any] = {}
    task_text = ""
    extracted_tables: Dict[str, Any] = {}
    qualities: List[str] = []

    if not input_dir.exists():
        return {
            "input_dir": str(input_dir),
            "parse_status": "failed",
            "missing_information": [f"Input directory missing: {input_dir}"],
            "contract": extract_contract_summary({}),
            "inventory": [],
            "extracted_tables": {},
        }

    for path in sorted(p for p in input_dir.rglob("*") if p.is_file() and "__pycache__" not in p.parts):
        rel = path.relative_to(input_dir).as_posix()
        ext = path.suffix.lower()
        name = path.name.lower()
        digest = sha256_file(path)

        role = "supporting_file"
        readable = True
        pq = "ok"
        extra: Dict[str, Any] = {}

        if name == "case.json":
            role = "case_contract"
            try:
                case_data = json.loads(path.read_text(encoding="utf-8"))
            except Exception as exc:
                readable, pq = False, "failed"
                missing_info.append(f"Failed to parse {rel}: {exc}")
        elif name == "task.md":
            role = "task_spec"
            task_text = path.read_text(encoding="utf-8", errors="replace")
        elif ext == ".pdf":
            role = "source_paper_pdf"
            info = _extract_pdf_info(path)
            readable, pq = info["readable"], info["parse_quality"]
            extra = info
            qualities.append(pq)
        elif ext in {".csv", ".tsv"}:
            role = "extracted_records_table"
            info = _read_csv_tsv(path, "\t" if ext == ".tsv" else ",")
            readable, pq = info["readable"], info["parse_quality"]
            extracted_tables[rel] = info["tables"]
            qualities.append(pq)
        elif ext == ".xlsx":
            role = "extracted_records_xlsx"
            info = _read_xlsx(path)
            readable, pq = info["readable"], info["parse_quality"]
            extracted_tables[rel] = info["tables"]
            qualities.append(pq)
        elif ext == ".json":
            role = "rules_or_records_json"
            try:
                jd = json.loads(path.read_text(encoding="utf-8"))
                if isinstance(jd, dict) and isinstance(jd.get("records"), list):
                    role = "extracted_records_json"
                    extracted_tables[rel] = [{"name": path.stem, "row_count": len(jd["records"])}]
                elif isinstance(jd, list) and jd and isinstance(jd[0], dict):
                    role = "extracted_records_json"
                    headers = list(jd[0].keys())
                    rows = [[str(r.get(h, "")) for h in headers] for r in jd]
                    extracted_tables[rel] = [{"name": path.stem, **_profile_table(headers, rows)}]
                elif any(k in name for k in ("rule", "unit", "policy", "region", "alias")):
                    role = "rules_config"
                qualities.append("ok")
            except Exception as exc:
                readable, pq = False, "failed"
                missing_info.append(f"Malformed JSON {rel}: {exc}")
                qualities.append("failed")
        else:
            qualities.append("ok")

        inventory.append({
            "rel_path": rel,
            "role": role,
            "format": ext or "no_ext",
            "size_bytes": path.stat().st_size,
            "sha256": digest,
            "readable": readable,
            "parse_quality": pq,
            **{k: v for k, v in extra.items() if k in {"page_count", "low_text_pages", "engine"}},
        })

    if not case_data:
        missing_info.append("case.json not found.")
    if not task_text.strip():
        missing_info.append("task.md not found or empty.")
    if not qualities:
        parse_status = "failed"
    elif all(q == "failed" for q in qualities):
        parse_status = "failed"
    elif any(q != "ok" for q in qualities):
        parse_status = "partial"
    else:
        parse_status = "ok"

    return {
        "input_dir": str(input_dir),
        "parse_status": parse_status,
        "missing_information": missing_info,
        "contract": extract_contract_summary(case_data),
        "inventory": inventory,
        "extracted_tables": extracted_tables,
    }


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Read-only /input inventory & profiler for Paper Data Normalizer (Ch05).")
    parser.add_argument("input_dir", help="Path to /input directory")
    parser.add_argument("--out", help="Path to write paper_intake.json")
    parser.add_argument("--early-result", help="Optional path for honest early partial result.json")
    parser.add_argument("--force", action="store_true", help="Overwrite existing --early-result")
    args = parser.parse_args(argv)

    intake = inspect_records_case(pathlib.Path(args.input_dir))
    txt = json.dumps(intake, ensure_ascii=False, indent=2)
    if args.out:
        op = pathlib.Path(args.out)
        op.parent.mkdir(parents=True, exist_ok=True)
        op.write_text(txt, encoding="utf-8")
    else:
        print(txt)

    if args.early_result:
        ep = pathlib.Path(args.early_result)
        if args.force or not ep.exists() or ep.stat().st_size == 0:
            ep.parent.mkdir(parents=True, exist_ok=True)
            ep.write_text(json.dumps(build_early_partial(intake), ensure_ascii=False, indent=2), encoding="utf-8")

    return 0 if intake["parse_status"] != "failed" else 2


if __name__ == "__main__":
    raise SystemExit(main())
