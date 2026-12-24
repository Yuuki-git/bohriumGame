#!/usr/bin/env python3
"""Deterministic read-only /input inventory, response SHA-256 hasher, contract extractor,
and conservative exact-DOI vs manual-review candidate indexer for Federated Literature Search (Ch24-search).

Pure Python stdlib. Never makes network calls and never auto-merges without exact normalized DOI equality.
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


def extract_records_from_file(path: pathlib.Path, rel: str, digest: str) -> List[Dict[str, Any]]:
    ext = path.suffix.lower()
    recs: List[Dict[str, Any]] = []
    if ext == ".json":
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return []
        items = None
        if isinstance(data, list) and data and isinstance(data[0], dict):
            items = data
        elif isinstance(data, dict):
            for k in ("items", "records", "results", "papers", "works", "entries", "message"):
                v = data.get(k)
                if isinstance(v, list) and v and isinstance(v[0], dict):
                    items = v
                    break
                if isinstance(v, dict) and isinstance(v.get("items"), list):
                    items = v["items"]
                    break
        if items:
            for idx, it in enumerate(items, start=1):
                if not isinstance(it, dict):
                    continue
                title = it.get("title") or it.get("Title") or it.get("article_title")
                if isinstance(title, list) and title:
                    title = str(title[0])
                raw_doi = it.get("doi") or it.get("DOI")
                yr = it.get("year") or it.get("pubYear") or it.get("publication_year")
                rid = it.get("id") or it.get("record_id") or it.get("pmid") or it.get("PMID") or f"{path.stem}#{idx}"
                recs.append({
                    "source_file": rel,
                    "response_sha256": digest,
                    "source_record_id": str(rid),
                    "title": str(title).strip() if title else None,
                    "raw_doi": str(raw_doi).strip() if raw_doi else None,
                    "normalized_doi": normalize_doi(str(raw_doi)) if raw_doi else None,
                    "year": str(yr).strip() if yr is not None else None,
                })
    elif ext in {".csv", ".tsv"}:
        try:
            raw = path.read_text(encoding="utf-8-sig", errors="replace")
            rows = list(csv.DictReader(io.StringIO(raw), delimiter="\t" if ext == ".tsv" else ","))
            for idx, r in enumerate(rows, start=1):
                title = r.get("title") or r.get("Title") or r.get("TI")
                raw_doi = r.get("doi") or r.get("DOI") or r.get("DI")
                yr = r.get("year") or r.get("Year") or r.get("PY")
                rid = r.get("id") or r.get("record_id") or r.get("PMID") or f"{path.stem}#row{idx}"
                if title or raw_doi:
                    recs.append({
                        "source_file": rel,
                        "response_sha256": digest,
                        "source_record_id": str(rid),
                        "title": title.strip() if title else None,
                        "raw_doi": raw_doi.strip() if raw_doi else None,
                        "normalized_doi": normalize_doi(raw_doi),
                        "year": yr.strip() if yr else None,
                    })
        except Exception:
            pass
    return recs


def build_dedup_clusters(records: List[Dict[str, Any]]) -> Dict[str, Any]:
    by_doi: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    by_title: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for r in records:
        if r.get("normalized_doi"):
            by_doi[r["normalized_doi"]].append(r)
        tk = normalize_title_key(r.get("title"))
        if len(tk) >= 12:
            by_title[tk].append(r)

    exact_doi_groups = [
        {
            "normalized_doi": doi,
            "decision": "exact_doi_match_candidate",
            "members": [{"source_file": m["source_file"], "source_record_id": m["source_record_id"], "raw_doi": m["raw_doi"]} for m in grp],
        }
        for doi, grp in sorted(by_doi.items()) if len(grp) > 1
    ]
    manual_review_groups = []
    for tk, grp in sorted(by_title.items()):
        if len(grp) <= 1:
            continue
        dois = {m["normalized_doi"] for m in grp if m.get("normalized_doi")}
        if len(dois) == 1 and all(m.get("normalized_doi") for m in grp):
            continue  # Already covered by exact DOI match
        manual_review_groups.append({
            "title_sample": grp[0].get("title"),
            "decision": "manual_review",
            "reason": "doi_conflict" if len(dois) > 1 else "missing_or_partial_doi_title_overlap",
            "members": [{"source_file": m["source_file"], "source_record_id": m["source_record_id"], "raw_doi": m["raw_doi"], "year": m["year"]} for m in grp],
        })
    return {
        "total_records_indexed": len(records),
        "exact_doi_duplicate_groups": exact_doi_groups,
        "manual_review_title_overlap_groups": manual_review_groups,
    }


def extract_contract_summary(case_data: Dict[str, Any]) -> Dict[str, Any]:
    oc = case_data.get("output_contract")
    required_keys: List[str] = []
    allowed_enums: Dict[str, List[str]] = {}
    if isinstance(oc, dict):
        req = oc.get("required") or oc.get("required_fields")
        if isinstance(req, list):
            required_keys.extend(str(x) for x in req)
        props = oc.get("properties")
        target = props if isinstance(props, dict) else oc
        for k, v in target.items():
            if k in {"required", "required_fields", "additionalProperties", "type", "description", "title"}:
                continue
            if k not in required_keys and not isinstance(props, dict):
                required_keys.append(k)
            if isinstance(v, dict) and isinstance(v.get("enum"), list):
                allowed_enums[k] = [str(x) for x in v["enum"]]
            elif isinstance(v, str) and "|" in v and len(v) <= 90:
                toks = [t.strip() for t in v.split("|") if t.strip()]
                if 2 <= len(toks) <= 8:
                    allowed_enums[k] = toks
    return {
        "case_id": case_data.get("case_id") or case_data.get("id"),
        "has_output_contract": oc is not None,
        "output_contract": oc,
        "required_keys": required_keys,
        "allowed_enums": allowed_enums,
    }


def inspect_federated_case(input_dir: pathlib.Path) -> Dict[str, Any]:
    inventory: List[Dict[str, Any]] = []
    missing_info: List[str] = []
    case_data: Dict[str, Any] = {}
    all_records: List[Dict[str, Any]] = []

    if not input_dir.exists():
        return {
            "input_dir": str(input_dir),
            "parse_status": "failed",
            "missing_information": [f"Input directory missing: {input_dir}"],
            "contract": extract_contract_summary({}),
            "inventory": [],
            "dedup_preview": build_dedup_clusters([]),
        }

    for path in sorted(p for p in input_dir.rglob("*") if p.is_file() and "__pycache__" not in p.parts):
        rel = path.relative_to(input_dir).as_posix()
        digest = sha256_file(path)
        name = path.name.lower()
        readable = True
        recs: List[Dict[str, Any]] = []

        if name == "case.json":
            try:
                case_data = json.loads(path.read_text(encoding="utf-8"))
            except Exception as exc:
                readable = False
                missing_info.append(f"Failed to parse {rel}: {exc}")
        elif name != "task.md":
            recs = extract_records_from_file(path, rel, digest)
            all_records.extend(recs)

        inventory.append({
            "rel_path": rel,
            "size_bytes": path.stat().st_size,
            "sha256": digest,
            "readable": readable,
            "records_extracted": len(recs),
        })

    if not case_data:
        missing_info.append("case.json not found.")
    parse_status = "ok"
    if any(not r["readable"] for r in inventory):
        parse_status = "failed" if all(not r["readable"] for r in inventory) else "partial"

    return {
        "input_dir": str(input_dir),
        "parse_status": parse_status,
        "missing_information": missing_info,
        "contract": extract_contract_summary(case_data),
        "inventory": inventory,
        "dedup_preview": build_dedup_clusters(all_records),
    }


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Read-only /input hasher, contract extractor, and conservative DOI dedup indexer (Ch24-search).")
    parser.add_argument("input_dir", help="Path to /input directory")
    parser.add_argument("--out", help="Path to write federated_intake.json")
    args = parser.parse_args(argv)

    intake = inspect_federated_case(pathlib.Path(args.input_dir))
    txt = json.dumps(intake, ensure_ascii=False, indent=2)
    if args.out:
        op = pathlib.Path(args.out)
        op.parent.mkdir(parents=True, exist_ok=True)
        op.write_text(txt, encoding="utf-8")
    else:
        print(txt)
    return 0 if intake["parse_status"] != "failed" else 2


if __name__ == "__main__":
    raise SystemExit(main())
