#!/usr/bin/env python3
"""Deterministic read-only /input inventory, contract extraction, candidate-set parser,
and conservative exact-DOI / title-overlap relation indexer for Literature Screening & Prioritization (Ch26).

Pure Python stdlib. Never drops records, never uses citation counts, never performs live searches.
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
from collections import defaultdict
from typing import Any, Dict, List, Optional

sys.dont_write_bytecode = True

DOI_PREFIX_RE = re.compile(r"^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)", re.I)
DOI_EMBED_RE = re.compile(r"\b(10\.\d{4,9}/[^\s\"'<>\]\)]+)", re.I)


def sha256_file(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def normalize_doi(raw: Optional[str]) -> Optional[str]:
    if not raw or not isinstance(raw, str):
        return None
    s = DOI_PREFIX_RE.sub("", raw.strip()).strip().rstrip(".,;)")
    if not s.startswith("10."):
        m = DOI_EMBED_RE.search(s)
        if not m:
            return None
        s = m.group(1).rstrip(".,;)")
    return s.lower()


def normalize_title_key(title: Optional[str]) -> str:
    if not title or not isinstance(title, str):
        return ""
    return re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "", title.lower())


def parse_candidates_from_file(path: pathlib.Path, rel: str) -> List[Dict[str, Any]]:
    ext = path.suffix.lower()
    out: List[Dict[str, Any]] = []
    if ext == ".json":
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return []
        arr = None
        if isinstance(data, list) and data and isinstance(data[0], dict):
            arr = data
        elif isinstance(data, dict):
            for k in ("candidates", "records", "papers", "items", "works", "articles", "results"):
                v = data.get(k)
                if isinstance(v, list) and v and isinstance(v[0], dict):
                    arr = v
                    break
        if arr:
            for idx, it in enumerate(arr, start=1):
                if not isinstance(it, dict):
                    continue
                rid = it.get("record_id") or it.get("candidate_id") or it.get("id") or it.get("pmid") or f"{path.stem}#{idx}"
                title = it.get("title") or it.get("Title")
                abstract = it.get("abstract") or it.get("Abstract") or it.get("summary")
                doi = it.get("doi") or it.get("DOI")
                yr = it.get("year") or it.get("pub_year") or it.get("publication_year")
                has_abs = isinstance(abstract, str) and len(abstract.strip()) >= 20
                out.append({
                    "order_index": idx,
                    "record_id": str(rid),
                    "source_file": rel,
                    "title": str(title).strip() if title else None,
                    "raw_doi": str(doi).strip() if doi else None,
                    "normalized_doi": normalize_doi(str(doi)) if doi else None,
                    "year": str(yr).strip() if yr is not None else None,
                    "abstract_available": has_abs,
                    "evidence_depth": "abstract_or_text" if has_abs else "title_or_metadata_only",
                })
    elif ext in {".csv", ".tsv"}:
        try:
            raw = path.read_text(encoding="utf-8-sig", errors="replace")
            rows = list(csv.DictReader(io.StringIO(raw), delimiter="\t" if ext == ".tsv" else ","))
            for idx, r in enumerate(rows, start=1):
                rid = r.get("record_id") or r.get("candidate_id") or r.get("id") or r.get("ID") or f"{path.stem}#row{idx}"
                title = r.get("title") or r.get("Title") or r.get("TI")
                abstract = r.get("abstract") or r.get("Abstract") or r.get("AB")
                doi = r.get("doi") or r.get("DOI") or r.get("DI")
                yr = r.get("year") or r.get("Year") or r.get("PY")
                if not any((title, abstract, doi)):
                    continue
                has_abs = isinstance(abstract, str) and len(abstract.strip()) >= 20
                out.append({
                    "order_index": idx,
                    "record_id": str(rid),
                    "source_file": rel,
                    "title": title.strip() if title else None,
                    "raw_doi": doi.strip() if doi else None,
                    "normalized_doi": normalize_doi(doi),
                    "year": yr.strip() if yr else None,
                    "abstract_available": has_abs,
                    "evidence_depth": "abstract_or_text" if has_abs else "title_or_metadata_only",
                })
        except Exception:
            pass
    return out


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
    out["candidate_count"] = intake["candidate_count"]
    return out


def inspect_screening_set(input_dir: pathlib.Path) -> Dict[str, Any]:
    inventory: List[Dict[str, Any]] = []
    missing_info: List[str] = []
    case_data: Dict[str, Any] = {}
    candidates: List[Dict[str, Any]] = []

    if not input_dir.exists():
        return {
            "input_dir": str(input_dir),
            "parse_status": "failed",
            "missing_information": [f"Input directory missing: {input_dir}"],
            "contract": extract_contract_summary({}),
            "inventory": [],
            "candidate_count": 0,
            "candidate_ids": [],
            "candidates": [],
            "relationship_leads": {"exact_doi_groups": [], "title_manual_review_groups": []},
        }

    for path in sorted(p for p in input_dir.rglob("*") if p.is_file() and "__pycache__" not in p.parts):
        rel = path.relative_to(input_dir).as_posix()
        digest = sha256_file(path)
        name = path.name.lower()
        readable = True
        cands: List[Dict[str, Any]] = []

        if name == "case.json":
            try:
                case_data = json.loads(path.read_text(encoding="utf-8"))
            except Exception as exc:
                readable = False
                missing_info.append(f"Malformed {rel}: {exc}")
        elif name != "task.md":
            cands = parse_candidates_from_file(path, rel)
            candidates.extend(cands)

        inventory.append({
            "rel_path": rel,
            "size_bytes": path.stat().st_size,
            "sha256": digest,
            "readable": readable,
            "candidates_found": len(cands),
        })

    by_doi: Dict[str, List[str]] = defaultdict(list)
    by_title: Dict[str, List[str]] = defaultdict(list)
    for c in candidates:
        if c["normalized_doi"]:
            by_doi[c["normalized_doi"]].append(c["record_id"])
        tk = normalize_title_key(c["title"])
        if len(tk) >= 12:
            by_title[tk].append(c["record_id"])

    exact_doi_groups = [{"normalized_doi": k, "record_ids": v} for k, v in sorted(by_doi.items()) if len(v) > 1]
    title_manual = [{"title_key": k[:40], "record_ids": v, "decision": "manual_review"} for k, v in sorted(by_title.items()) if len(v) > 1]

    if not case_data:
        missing_info.append("case.json not found.")
    title_only = [c["record_id"] for c in candidates if not c["abstract_available"]]
    if title_only:
        missing_info.append(f"Records lacking abstract (title/metadata only, do not infer full methods/results): {title_only[:25]}")

    parse_status = "ok"
    if any(not r["readable"] for r in inventory):
        parse_status = "failed" if all(not r["readable"] for r in inventory) else "partial"

    return {
        "input_dir": str(input_dir),
        "parse_status": parse_status,
        "missing_information": missing_info,
        "contract": extract_contract_summary(case_data),
        "inventory": inventory,
        "candidate_count": len(candidates),
        "candidate_ids": [c["record_id"] for c in candidates],
        "candidates": candidates,
        "relationship_leads": {"exact_doi_groups": exact_doi_groups, "title_manual_review_groups": title_manual},
    }


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Read-only /input inventory & candidate indexer for Literature Screening (Ch26).")
    parser.add_argument("input_dir", help="Path to /input directory")
    parser.add_argument("--out", help="Path to write screening_intake.json")
    parser.add_argument("--early-result", help="Optional path for honest early partial result.json")
    parser.add_argument("--force", action="store_true", help="Overwrite existing --early-result")
    args = parser.parse_args(argv)

    intake = inspect_screening_set(pathlib.Path(args.input_dir))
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
