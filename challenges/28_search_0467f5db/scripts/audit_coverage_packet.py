#!/usr/bin/env python3
"""Deterministic search-coverage packet inventory, DOI/title matcher, and iteration counter.

Pure Python 3 standard library. Read-only inspection of /input (SHA-256, case_id,
output_contract, Crossref/Europe PMC/publisher JSON responses, known reference
lists, retained reference graphs, and organizer-local import snapshots). Normalizes
DOIs and titles, computes exact frozen-denominator coverage |M_i|/|K| and net-new
confirmed matches N_i = M_i - M_{i-1} without inflating denominators or claiming
live searches, and writes <work-dir>/coverage_intake.json.

Usage:
  PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/audit_coverage_packet.py \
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

DOI_RE = re.compile(r"\b(10\.\d{4,9}/[-._;()/:A-Za-z0-9]+)\b")
YEAR_RE = re.compile(r"\b((?:19|20)\d{2})\b")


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
        return None, "Binary NUL bytes detected"
    for enc in ("utf-8-sig", "utf-8", "gb18030", "latin-1"):
        try:
            return raw.decode(enc), None
        except UnicodeDecodeError:
            pass
    return None, "Unable to decode text"


def normalize_doi(raw: str | None) -> str | None:
    if not raw or not isinstance(raw, str):
        return None
    s = raw.strip()
    s = re.sub(r"^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)", "", s, flags=re.I)
    s = s.strip().rstrip(".,;)]}")
    m = DOI_RE.search(s)
    return m.group(1).rstrip(".,;)]}").lower() if m else None


def normalize_title(raw: str | None) -> str:
    if not raw or not isinstance(raw, str):
        return ""
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9\u4e00-\u9fff]+", " ", raw.lower())).strip()


def _extract_records_from_obj(obj: Any, source_path: str) -> list[dict[str, Any]]:
    recs: list[dict[str, Any]] = []
    items: list[Any] = []
    if isinstance(obj, list):
        items = obj
    elif isinstance(obj, dict):
        # Crossref message.items, Europe PMC resultList.result, or generic records/items/references/known_set
        msg = obj.get("message")
        if isinstance(msg, dict) and isinstance(msg.get("items"), list):
            items = msg["items"]
        elif isinstance(obj.get("resultList"), dict) and isinstance(obj["resultList"].get("result"), list):
            items = obj["resultList"]["result"]
        else:
            for k in ("records", "items", "results", "references", "known_set", "known_references", "documents", "works"):
                if isinstance(obj.get(k), list):
                    items = obj[k]
                    break
    for idx, it in enumerate(items, 1):
        if not isinstance(it, dict):
            continue
        raw_title = it.get("title")
        if isinstance(raw_title, list):
            raw_title = raw_title[0] if raw_title else ""
        title = str(raw_title or "").strip()
        doi = normalize_doi(str(it.get("DOI") or it.get("doi") or ""))
        year = it.get("year") or it.get("pubYear")
        if not year and isinstance(it.get("issued"), dict):
            dp = it["issued"].get("date-parts")
            if isinstance(dp, list) and dp and isinstance(dp[0], list) and dp[0]:
                year = dp[0][0]
        rec_id = str(it.get("work_id") or it.get("ref_id") or it.get("id") or it.get("pmid") or it.get("pmcid") or f"{Path(source_path).stem}#{idx}")
        if title or doi:
            recs.append({
                "record_id": rec_id,
                "source_path": source_path,
                "doi_norm": doi,
                "title": title,
                "title_norm": normalize_title(title),
                "year": str(year) if year is not None else None,
            })
    return recs


def classify_file_role(rel: str, obj: Any = None) -> str:
    low = rel.lower()
    if Path(rel).name.lower() == "case.json":
        return "case_metadata"
    if Path(rel).name.lower() == "task.md":
        return "task_prompt"
    if any(k in low for k in ("known", "reference_set", "seed", "benchmark_refs", "gold_refs")):
        return "known_reference_set"
    if any(k in low for k in ("graph", "edges", "citation_net")):
        return "reference_graph"
    if any(k in low for k in ("import", "snapshot", "local_state", "cursor", "incremental")):
        return "local_import_state"
    if any(k in low for k in ("crossref", "epmc", "europepmc", "pubmed", "response", "search", "run", "iter", "query")):
        return "search_response"
    if isinstance(obj, dict) and ("message" in obj or "resultList" in obj):
        return "search_response"
    return "source_document_or_artifact"


def compute_coverage_matrix(known: list[dict[str, Any]], runs: dict[str, list[dict[str, Any]]]) -> dict[str, Any]:
    k_ids = [k["record_id"] for k in known]
    if not known:
        return {"denominator": 0, "runs": {}, "cumulative": []}
    run_summaries: dict[str, Any] = {}
    cumulative_matched: set[str] = set()
    cum_trace: list[dict[str, Any]] = []

    for run_name, recs in sorted(runs.items()):
        doi_map: dict[str, list[dict[str, Any]]] = {}
        title_map: dict[str, list[dict[str, Any]]] = {}
        for r in recs:
            if r["doi_norm"]:
                doi_map.setdefault(r["doi_norm"], []).append(r)
            if r["title_norm"]:
                title_map.setdefault(r["title_norm"], []).append(r)

        definite: set[str] = set()
        ambiguous: set[str] = set()
        conflicts: set[str] = set()
        not_located: set[str] = set()
        per_record: list[dict[str, Any]] = []

        for k in known:
            kid = k["record_id"]
            if k["doi_norm"] and k["doi_norm"] in doi_map:
                hit = doi_map[k["doi_norm"]][0]
                if k["title_norm"] and hit["title_norm"] and k["title_norm"][:20] != hit["title_norm"][:20]:
                    conflicts.add(kid)
                    per_record.append({"known_id": kid, "state": "identifier_conflict", "matched_record": hit["record_id"]})
                else:
                    definite.add(kid)
                    per_record.append({"known_id": kid, "state": "definite_match_doi", "matched_record": hit["record_id"]})
            elif k["title_norm"] and k["title_norm"] in title_map:
                hit = title_map[k["title_norm"]][0]
                if k["year"] and hit["year"] and k["year"] == hit["year"]:
                    definite.add(kid)
                    per_record.append({"known_id": kid, "state": "definite_match_title_year", "matched_record": hit["record_id"]})
                else:
                    ambiguous.add(kid)
                    per_record.append({"known_id": kid, "state": "ambiguous_title_only", "matched_record": hit["record_id"]})
            else:
                not_located.add(kid)
                per_record.append({"known_id": kid, "state": "not_located", "matched_record": None})

        net_new = sorted(definite - cumulative_matched)
        cumulative_matched |= definite
        denom = len(k_ids)
        run_summaries[run_name] = {
            "response_record_count": len(recs),
            "definite_matched_count": len(definite),
            "definite_matched_ids": sorted(definite),
            "ambiguous_ids": sorted(ambiguous),
            "conflict_ids": sorted(conflicts),
            "not_located_ids": sorted(not_located),
            "run_coverage": round(len(definite) / denom, 6),
            "per_record": per_record,
        }
        cum_trace.append({
            "run": run_name,
            "denominator": denom,
            "net_new_ids": net_new,
            "net_new_count": len(net_new),
            "cumulative_matched_count": len(cumulative_matched),
            "cumulative_coverage": round(len(cumulative_matched) / denom, 6),
        })

    return {"denominator": len(k_ids), "known_ids": k_ids, "runs": run_summaries, "cumulative": cum_trace}


def run_intake(input_dir: Path, work_dir: Path) -> dict[str, Any]:
    work_dir.mkdir(parents=True, exist_ok=True)
    inventory: list[dict[str, Any]] = []
    known_records: list[dict[str, Any]] = []
    search_runs: dict[str, list[dict[str, Any]]] = {}
    graph_files: list[str] = []
    local_states: list[str] = []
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

            obj: Any = None
            if ext == ".json":
                txt, terr = read_text_safe(p)
                if txt is None:
                    input_errors.append(f"{rel}: {terr}")
                    rec["read_status"] = "error"
                else:
                    try:
                        obj = json.loads(txt)
                        rec["read_status"] = "ok"
                    except json.JSONDecodeError as exc:
                        input_errors.append(f"{rel}: invalid JSON: {exc}")
                        rec["read_status"] = "error"
            elif ext in (".csv", ".tsv"):
                txt, terr = read_text_safe(p)
                if txt is None:
                    input_errors.append(f"{rel}: {terr}")
                    rec["read_status"] = "error"
                else:
                    delim = "\t" if ext == ".tsv" else ","
                    obj = list(csv.DictReader(txt.splitlines(), delimiter=delim))
                    rec["read_status"] = "ok"
            elif ext in (".md", ".txt"):
                txt, terr = read_text_safe(p)
                if txt is None:
                    input_errors.append(f"{rel}: {terr}")
                    rec["read_status"] = "error"
                else:
                    rec["read_status"] = "ok"
                    if p.name.lower() == "task.md":
                        task_md = txt
            else:
                rec["read_status"] = "ok"

            role = classify_file_role(rel, obj)
            rec["role"] = role
            if role == "case_metadata" and isinstance(obj, dict):
                case_data = obj
            elif role == "known_reference_set" and obj is not None:
                known_records.extend(_extract_records_from_obj(obj, rel))
            elif role == "search_response" and obj is not None:
                search_runs[rel] = _extract_records_from_obj(obj, rel)
            elif role == "reference_graph":
                graph_files.append(rel)
            elif role == "local_import_state":
                local_states.append(rel)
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

    cov = compute_coverage_matrix(known_records, search_runs)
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
        "reference_graph_files": graph_files,
        "local_import_state_files": local_states,
        "known_set_count": len(known_records),
        "search_run_count": len(search_runs),
        "coverage_preview": cov,
        "input_errors": input_errors,
    }
    (work_dir / "coverage_intake.json").write_text(json.dumps(intake, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return intake


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Inventory search-coverage packet and compute exact coverage preview.")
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
            "limitations": ["Early search-coverage intake checkpoint; miss attribution and adjudication pending."],
        }
        out_p.write_text(json.dumps(skel, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print(json.dumps({
        "ok": True,
        "intake_path": str(Path(args.work_dir).resolve() / "coverage_intake.json"),
        "case_id": intake["case_id"],
        "parse_status": intake["parse_status"],
        "initial_case_status": intake["initial_case_status"],
        "file_count": len(intake["inventory"]),
        "known_set_count": intake["known_set_count"],
        "search_run_count": intake["search_run_count"],
        "cumulative_preview": intake["coverage_preview"]["cumulative"],
        "input_error_count": len(intake["input_errors"]),
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
