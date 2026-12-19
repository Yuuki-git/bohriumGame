#!/usr/bin/env python3
"""Offline package preflight, screening-ledger audit, conservative dedup suggestions and count checks."""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import sys
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REQUIRED_HEADERS = {
    "record_ledger.csv": ["record_id", "source_id", "source_record_id", "source_row_locator", "export_path", "export_sha256", "raw_title", "raw_abstract", "raw_doi", "raw_pmid", "raw_authors", "raw_year", "raw_document_type", "version_group_id", "version_relation", "dedup_group_id", "canonical_record_id", "dedup_status", "dedup_rule", "evidence_locator", "operator_id", "decision_time_utc", "metadata_conflict_notes"],
    "query_runs.csv": ["query_id", "source_id", "source_name", "platform", "interface", "field_scope", "exact_query", "limits", "planned_date_utc", "started_at_utc", "completed_at_utc", "result_count", "outcome", "export_path", "export_sha256", "notes"],
    "screening_decisions.csv": ["decision_id", "record_id", "reviewer_id", "reviewer_type", "isolated_pass_id", "protocol_version", "decision", "reason_code", "evidence_field", "evidence_excerpt", "source_field_locator", "decided_at_utc", "supersedes_decision_id", "uncertainty_note"],
    "adjudication_log.csv": ["adjudication_id", "record_id", "decision_id_1", "decision_id_2", "protocol_version", "conflict_type", "evidence_locator", "adjudicator_id", "adjudicator_type", "decision", "reason", "decided_at_utc", "status"],
}


def _read_json(path: Path):
    def unique(pairs):
        out = {}
        for key, value in pairs:
            if key in out:
                raise ValueError("duplicate JSON key")
            out[key] = value
        return out
    return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique)


def preflight(package_root: Path = ROOT):
    errors, warnings = [], []
    required = [package_root / "SKILL.md", package_root / "SUBMISSION.md"] + [package_root / "templates" / n for n in ("protocol.template.json", "reason_codes.json", "record_ledger.csv", "query_runs.csv", "screening_decisions.csv", "adjudication_log.csv", "stage_counts.template.json", "audit_events.txt")]
    for path in required:
        if not path.is_file() or path.is_symlink():
            errors.append(f"required regular file missing: {path.relative_to(package_root)}")
    files = [p for p in package_root.rglob("*") if p.is_file()]
    for path in package_root.rglob("*"):
        if path.is_symlink(): errors.append(f"symlink forbidden: {path.relative_to(package_root)}")
    for path in files:
        try: path.read_bytes().decode("utf-8")
        except (OSError, UnicodeError) as exc: errors.append(f"not readable UTF-8: {path.relative_to(package_root)} ({type(exc).__name__})")
    for name, expected in REQUIRED_HEADERS.items():
        path=package_root/"templates"/name
        if path.is_file():
            try:
                with path.open("r",encoding="utf-8",newline="") as handle: rows=list(csv.reader(handle,strict=True))
                if not rows or rows[0]!=expected: errors.append(f"template header mismatch: {name}")
                elif len(rows)!=1: errors.append(f"template must be header-only: {name}")
            except (OSError,UnicodeError,csv.Error) as exc: errors.append(f"template unreadable: {name} ({type(exc).__name__})")
    for name in ("protocol.template.json","stage_counts.template.json","reason_codes.json"):
        path=package_root/"templates"/name
        if path.is_file():
            try:
                data=_read_json(path)
                if name=="reason_codes.json":
                    codes=data.get("codes",[]) if isinstance(data,dict) else []
                    if not isinstance(codes,list) or any(not isinstance(c,dict) or c.get("enabled") is not False for c in codes): errors.append("generic starter reason codes must remain disabled until protocol-mapped")
            except (OSError,UnicodeError,json.JSONDecodeError,ValueError) as exc: errors.append(f"invalid JSON template {name} ({type(exc).__name__})")
    events=package_root/"templates"/"audit_events.txt"
    if events.is_file() and events.stat().st_size: errors.append("audit event template must be empty")
    files=[p for p in package_root.rglob("*") if p.is_file()]
    total=sum(p.stat().st_size for p in files)
    if len(files)>50: errors.append("package exceeds 50-file limit")
    if total>2*1024*1024: errors.append("package exceeds 2 MiB total size")
    return {"ok":not errors,"file_count":len(files),"total_bytes":total,"errors":errors,"warnings":warnings}


def normalize_doi(raw):
    if not isinstance(raw,str): return None
    value=raw.strip().lower()
    value=re.sub(r"^https?://(?:dx\.)?doi\.org/","",value)
    value=re.sub(r"^doi\s*:\s*","",value).strip().rstrip(".,;)")
    return value if re.fullmatch(r"10\.\d{4,9}/\S+",value) else None


def normalize_title(raw):
    if not isinstance(raw,str): return ""
    value=unicodedata.normalize("NFKC",raw).casefold()
    return " ".join("".join(c if c.isalnum() else " " for c in value).split())


def _lead_author(record):
    value=record.get("authors",record.get("author"))
    if isinstance(value,list): value=value[0] if value else ""
    return normalize_title(value.split(";")[0]) if isinstance(value,str) else ""


def dedup_suggestions(records):
    if not isinstance(records,list): raise ValueError("records must be a list")
    seen,parsed=set(),[]
    for i,record in enumerate(records):
        if not isinstance(record,dict): raise ValueError(f"records[{i}] must be an object")
        rid=record.get("record_id")
        if not isinstance(rid,str) or not rid or rid in seen: raise ValueError("record_id values must be unique nonempty strings")
        seen.add(rid)
        doi=normalize_doi(record.get("doi",record.get("raw_doi")))
        title=normalize_title(record.get("title",record.get("raw_title")))
        year=record.get("year",record.get("raw_year"))
        if isinstance(year,str):
            match=re.match(r"\s*(\d{4})",year); year=match.group(1) if match else ""
        elif isinstance(year,int) and not isinstance(year,bool): year=str(year)
        else: year=""
        parsed.append((rid,doi,title,_lead_author(record),year))
    pairs=[]
    for i,a in enumerate(parsed):
        for b in parsed[i+1:]:
            ai,ad,at,aa,ay=a; bi,bd,bt,ba,by=b
            if ad and bd and ad==bd: pairs.append({"record_ids":[ai,bi],"match_basis":"exact_normalized_doi","decision":"candidate_for_human_review"})
            elif ad and bd and ad!=bd: continue
            elif at and at==bt and aa and aa==ba and ay and ay==by: pairs.append({"record_ids":[ai,bi],"match_basis":"exact_normalized_title_lead_author_year","decision":"candidate_for_human_review"})
    return pairs


def reconcile_counts(counts):
    equations=(("identified",("imported","import_failures")),("imported",("retained_after_dedup","confirmed_duplicate_rows","quarantined_rows")),("retained_after_dedup",("ta_started","ta_not_started")),("ta_started",("final_include","final_exclude","final_unclear","conflict_pending","review_incomplete")))
    if not isinstance(counts,dict): raise ValueError("counts must be an object")
    errors=[]; unknown=[]
    for lhs,rhs in equations:
        fields=(lhs,)+rhs; vals=[counts.get(f) for f in fields]
        if any(v is None for v in vals): unknown.append({"equation":lhs,"fields":list(fields),"status":"unknown_operand"})
        elif any(type(v)is not int or v<0 for v in vals): errors.append({"equation":lhs,"fields":list(fields),"error":"counts must be nonnegative integers or null"})
        elif vals[0]!=sum(vals[1:]): errors.append({"equation":lhs,"fields":list(fields),"error":"count identity does not reconcile"})
    return {"ok":not errors,"errors":errors,"unknown_equations":unknown,"note":"Unknown counts remain unknown; reconciliation does not establish screening correctness."}


def audit_run(run_dir: Path):
    """Audit only local structure/excerpts. Human independence/adjudication cannot be inferred."""
    run_dir=Path(run_dir)
    errors=[]; warnings=[]
    required=["record_ledger.csv","query_runs.csv","screening_decisions.csv","adjudication_log.csv","stage_counts.json"]
    tables={}
    for name in required[:-1]:
        path=run_dir/name
        if not path.is_file(): errors.append(f"missing run artifact: {name}"); continue
        try:
            with path.open("r",encoding="utf-8",newline="") as h:
                reader=csv.DictReader(h,strict=True)
                rows=list(reader)
                if reader.fieldnames is None: errors.append(f"missing header: {name}")
                tables[name]=rows
        except (OSError,UnicodeError,csv.Error): errors.append(f"unreadable CSV: {name}")
    try: counts=_read_json(run_dir/"stage_counts.json")
    except (OSError,UnicodeError,json.JSONDecodeError,ValueError):
        counts=None; errors.append("missing or invalid stage_counts.json")
    if counts is not None:
        cr=reconcile_counts(counts); errors.extend(cr["errors"]); warnings.extend(f"unknown count equation: {x['equation']}" for x in cr["unknown_equations"])
    records=tables.get("record_ledger.csv",[])
    record_ids=[r.get("record_id","") for r in records]
    if any(not x for x in record_ids): errors.append("record ledger has empty record_id")
    if len(record_ids)!=len(set(record_ids)): errors.append("record ledger has duplicate record_id")
    record_set=set(record_ids)
    decisions=tables.get("screening_decisions.csv",[])
    seen_decisions=set(); by_record={}
    for i,row in enumerate(decisions,1):
        did=row.get("decision_id",""); rid=row.get("record_id",""); reviewer=row.get("reviewer_id",""); protocol=row.get("protocol_version","")
        if not did or did in seen_decisions: errors.append(f"screening decision row {i}: missing/duplicate decision_id")
        seen_decisions.add(did)
        if rid not in record_set: errors.append(f"screening decision row {i}: unknown record_id")
        key=(rid,reviewer,protocol)
        by_record.setdefault(rid,[]).append(row)
        if row.get("decision") not in {"include","exclude","unclear"}: errors.append(f"screening decision row {i}: invalid decision")
        if row.get("reviewer_type")=="human" and not row.get("isolated_pass_id"): errors.append(f"screening decision row {i}: missing isolated_pass_id")
        if row.get("reviewer_type")=="ai_proposal" and not row.get("reviewer_id","").lower().startswith(("ai","model")): warnings.append(f"screening decision row {i}: AI proposal reviewer label should be explicit")
        if row.get("decision") in {"include","exclude"}:
            source_field=row.get("evidence_field",""); excerpt=row.get("evidence_excerpt","")
            if source_field not in {"title","abstract","metadata"} or not excerpt: errors.append(f"screening decision row {i}: include/exclude needs evidence field/excerpt")
    adjudications=tables.get("adjudication_log.csv",[])
    for i,row in enumerate(adjudications,1):
        if row.get("status")=="resolved":
            if row.get("adjudicator_type")!="human" or not row.get("adjudicator_id"): errors.append(f"adjudication row {i}: resolution must identify actual human adjudicator")
            if row.get("decision_id_1") not in seen_decisions or row.get("decision_id_2") not in seen_decisions: errors.append(f"adjudication row {i}: missing linked reviewer decision")
    reviewer_pairs=[]
    for rid,rows in by_record.items():
        by_protocol={}
        for row in rows: by_protocol.setdefault(row.get("protocol_version"),{}).setdefault(row.get("reviewer_id"),row)
        for protocol,reviewers in by_protocol.items():
            if len(reviewers)>=2:
                vals=list(reviewers.values())
                if vals[0].get("reviewer_id")==vals[1].get("reviewer_id"): continue
                if vals[0].get("decision")!=vals[1].get("decision"):
                    resolved=any(a.get("record_id")==rid and a.get("protocol_version")==protocol and a.get("status")=="resolved" for a in adjudications)
                    if not resolved: warnings.append(f"record {rid}: reviewer conflict remains pending human adjudication")
    return {"ok":not errors,"errors":errors,"warnings":warnings,
            "counts":{"records":len(records),"decisions":len(decisions),"adjudications":len(adjudications)},
            "semantic_screening_correctness_verified":False,
            "reviewer_independence_verified":False,
            "adjudication_truth_verified":False}


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    sub=parser.add_subparsers(dest="command",required=True)
    sub.add_parser("preflight")
    p=sub.add_parser("dedup-check"); p.add_argument("input_json",type=Path)
    c=sub.add_parser("reconcile"); c.add_argument("input_json",type=Path)
    a=sub.add_parser("audit"); a.add_argument("run_directory",type=Path)
    args=parser.parse_args(argv)
    if args.command=="preflight":
        result=preflight(); print(json.dumps(result,ensure_ascii=False,indent=2)); return 0 if result["ok"] else 1
    try:
        if args.command=="dedup-check": result={"candidate_pairs":dedup_suggestions(_read_json(args.input_json))}
        elif args.command=="reconcile": result=reconcile_counts(_read_json(args.input_json))
        else: result=audit_run(args.run_directory)
    except (OSError,UnicodeError,json.JSONDecodeError,ValueError,RecursionError) as exc:
        print(json.dumps({"ok":False,"error":type(exc).__name__},ensure_ascii=False)); return 2
    print(json.dumps(result,ensure_ascii=False,indent=2))
    return 0 if result.get("ok",False) else 1


if __name__=="__main__": raise SystemExit(main())
