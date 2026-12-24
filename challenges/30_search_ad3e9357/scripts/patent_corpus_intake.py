#!/usr/bin/env python3
"""Deterministic patent & technical-literature corpus intake and identifier parser.

Pure Python 3 standard library. Read-only inventory of /input (SHA-256, case_id,
output_contract, task.md), separates patent records / USPTO facsimiles / scientific
comparison papers / registry responses, extracts raw publication/application/grant/
priority numbers & DOIs without conflating identifier types, checks whether a dated
official legal-status register exists, flags WO/PCT OCR boundary warnings, and
writes <work-dir>/patent_intake.json.

Usage:
  PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/patent_corpus_intake.py \
      --input-dir /input --work-dir /app/work [--init-output /app/output/result.json]
"""
from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse
import csv
import datetime
import hashlib
import json
import re
from pathlib import Path
from typing import Any

PATENT_PUB_RE = re.compile(r"\b((?:US|EP|WO|CN|JP|KR|DE|GB|FR)\s*[-/]?\s*\d{4,12}(?:\s*[A-Z]\d?)?)\b")
DOI_RE = re.compile(r"\b(10\.\d{4,9}/[-._;()/:A-Za-z0-9]+)\b")
IPC_CPC_RE = re.compile(r"\b([A-H]\d{2}[A-Z]\s*\d{1,4}/\d{2,4})\b")
REGISTER_HINT_RE = re.compile(r"(?:official[_\s-]?register|uspto[_\s-]?tsdr|epo[_\s-]?register|patent[_\s-]?center[_\s-]?status|legal[_\s-]?status[_\s-]?register)", re.I)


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


def read_text_safe(path: Path) -> tuple[str | None, str | None]:
    try:
        raw = path.read_bytes()
    except OSError as exc:
        return None, f"{type(exc).__name__}: {exc}"
    if b"\x00" in raw:
        return None, "Binary file"
    for enc in ("utf-8-sig", "utf-8", "gb18030", "latin-1"):
        try:
            return raw.decode(enc), None
        except UnicodeDecodeError:
            pass
    return None, "Unable to decode text"


def normalize_patent_id(raw: str) -> str:
    return re.sub(r"[\s/\-]+", "", raw.strip().upper())


def classify_doc_branch(rel: str, ext: str, text_preview: str = "") -> str:
    low = rel.lower()
    if Path(rel).name.lower() == "case.json":
        return "case_metadata"
    if Path(rel).name.lower() == "task.md":
        return "task_prompt"
    if REGISTER_HINT_RE.search(low):
        return "official_legal_register"
    if ext == ".pdf" and any(k in low for k in ("uspto", "patent", "facsimile", "wo", "ep", "cn", "us")):
        return "patent_facsimile_pdf"
    if any(k in low for k in ("patent", "claim", "uspto", "wipo", "epo", "family", "wo_", "us_")):
        return "patent_record"
    if any(k in low for k in ("paper", "article", "literature", "npl", "journal", "crossref", "epmc", "science")):
        return "technical_literature"
    if PATENT_PUB_RE.search(text_preview[:2000]):
        return "patent_record"
    if DOI_RE.search(text_preview[:2000]):
        return "technical_literature"
    return "other_artifact"


def extract_structured_ids(obj: Any, rel: str) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    items = obj if isinstance(obj, list) else (
        obj.get("patents") or obj.get("records") or obj.get("items") or ([obj] if isinstance(obj, dict) else [])
    )
    if not isinstance(items, list):
        return rows
    for idx, it in enumerate(items, 1):
        if not isinstance(it, dict):
            continue
        pub = it.get("publication_number") or it.get("pub_number") or it.get("patent_number")
        app = it.get("application_number") or it.get("app_number")
        grant = it.get("grant_number")
        prio = it.get("priority_number") or it.get("priority")
        doi = it.get("doi") or it.get("DOI")
        if any(x is not None for x in (pub, app, grant, prio, doi)):
            rows.append({
                "record_key": str(it.get("record_id") or it.get("id") or f"{Path(rel).stem}#{idx}"),
                "source_path": rel,
                "publication_number_raw": str(pub) if pub is not None else None,
                "publication_number_norm": normalize_patent_id(str(pub)) if pub else None,
                "application_number_raw": str(app) if app is not None else None,
                "grant_number_raw": str(grant) if grant is not None else None,
                "priority_number_raw": str(prio) if prio is not None else None,
                "doi_raw": str(doi) if doi is not None else None,
                "ipc_cpc": it.get("ipc") or it.get("cpc") or [],
            })
    return rows


def run_intake(input_dir: Path, work_dir: Path) -> dict[str, Any]:
    work_dir.mkdir(parents=True, exist_ok=True)
    inventory: list[dict[str, Any]] = []
    structured_records: list[dict[str, Any]] = []
    raw_patent_tokens: set[str] = set()
    raw_dois: set[str] = set()
    ipc_cpc_codes: set[str] = set()
    official_register_files: list[str] = []
    ocr_boundary_warnings: list[str] = []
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

            text_preview = ""
            if ext == ".json":
                txt, terr = read_text_safe(p)
                if txt is None:
                    rec["read_status"] = "error"
                    input_errors.append(f"{rel}: {terr}")
                else:
                    text_preview = txt[:4000]
                    try:
                        obj = json.loads(txt)
                        rec["read_status"] = "ok"
                        if p.name.lower() == "case.json" and isinstance(obj, dict):
                            case_data = obj
                        else:
                            structured_records.extend(extract_structured_ids(obj, rel))
                    except json.JSONDecodeError as exc:
                        rec["read_status"] = "error"
                        input_errors.append(f"{rel}: invalid JSON: {exc}")
            elif ext in (".csv", ".tsv"):
                txt, terr = read_text_safe(p)
                if txt is None:
                    rec["read_status"] = "error"
                    input_errors.append(f"{rel}: {terr}")
                else:
                    text_preview = txt[:4000]
                    delim = "\t" if ext == ".tsv" else ","
                    rows = list(csv.DictReader(txt.splitlines(), delimiter=delim))
                    structured_records.extend(extract_structured_ids(rows, rel))
                    rec["read_status"] = "ok"
            elif ext in (".md", ".txt"):
                txt, terr = read_text_safe(p)
                if txt is None:
                    rec["read_status"] = "error"
                    input_errors.append(f"{rel}: {terr}")
                else:
                    text_preview = txt[:4000]
                    rec["read_status"] = "ok"
                    if p.name.lower() == "task.md":
                        task_md = txt
            elif ext == ".pdf":
                try:
                    head = p.read_bytes()[:16]
                    if head.startswith(b"%PDF-"):
                        rec["read_status"] = "ok"
                    else:
                        rec["read_status"] = "error"
                        input_errors.append(f"{rel}: invalid PDF header")
                except OSError as exc:
                    rec["read_status"] = "error"
                    input_errors.append(f"{rel}: {exc}")
            else:
                rec["read_status"] = "ok"

            branch = classify_doc_branch(rel, ext, text_preview)
            rec["branch"] = branch
            if branch == "official_legal_register":
                official_register_files.append(rel)
            if text_preview:
                for m in PATENT_PUB_RE.findall(text_preview):
                    raw_patent_tokens.add(m.strip())
                for m in DOI_RE.findall(text_preview):
                    raw_dois.add(m.rstrip(".,;)").strip())
                for m in IPC_CPC_RE.findall(text_preview):
                    ipc_cpc_codes.add(m.strip())
                if ("wo" in rel.lower() or "pct" in rel.lower()) and ("ocr" in rel.lower() or "ocr" in text_preview.lower()):
                    ocr_boundary_warnings.append(f"{rel}: WO/PCT OCR document; verify claim/document boundaries before attributing text")
            inventory.append(rec)

    ok_cnt = sum(1 for r in inventory if r.get("read_status") == "ok")
    if input_errors and ok_cnt == 0:
        parse_status = "failed"
    elif input_errors:
        parse_status = "partial"
    elif not inventory:
        parse_status = "failed"
        input_errors.append("No readable input files found")
    else:
        parse_status = "ok"

    intake = {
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
        "branch_counts": {
            b: sum(1 for r in inventory if r.get("branch") == b)
            for b in sorted({r.get("branch", "other") for r in inventory})
        },
        "structured_records": structured_records,
        "detected_patent_tokens": sorted(raw_patent_tokens),
        "detected_dois": sorted(raw_dois),
        "detected_ipc_cpc": sorted(ipc_cpc_codes),
        "official_legal_register_present": len(official_register_files) > 0,
        "official_legal_register_files": official_register_files,
        "ocr_boundary_warnings": ocr_boundary_warnings,
        "input_errors": input_errors,
    }
    (work_dir / "patent_intake.json").write_text(json.dumps(intake, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return intake


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Inventory patent & technical-literature corpus.")
    ap.add_argument("--input-dir", required=True)
    ap.add_argument("--work-dir", required=True)
    ap.add_argument("--init-output", default="")
    args = ap.parse_args(argv)

    intake = run_intake(Path(args.input_dir), Path(args.work_dir))
    if args.init_output:
        out_p = Path(args.init_output)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        skel = {
            "case_id": intake["case_id"],
            "parse_status": intake["parse_status"],
            "case_status": intake["initial_case_status"],
            "input_errors": intake["input_errors"],
            "limitations": ["Early patent-corpus intake checkpoint; record reconciliation and legal-status boundary checks pending."],
        }
        out_p.write_text(json.dumps(skel, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print(json.dumps({
        "ok": True,
        "intake_path": str(Path(args.work_dir).resolve() / "patent_intake.json"),
        "case_id": intake["case_id"],
        "parse_status": intake["parse_status"],
        "initial_case_status": intake["initial_case_status"],
        "branch_counts": intake["branch_counts"],
        "structured_record_count": len(intake["structured_records"]),
        "official_legal_register_present": intake["official_legal_register_present"],
        "ocr_boundary_warnings": intake["ocr_boundary_warnings"],
        "input_error_count": len(intake["input_errors"]),
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
