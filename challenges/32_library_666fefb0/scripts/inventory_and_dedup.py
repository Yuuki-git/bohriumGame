#!/usr/bin/env python3
"""Deterministic research-library inventory, deduplication, and collision-safe naming helper.

Pure Python 3 standard library (with optional pymupdf/fitz PDF metadata inspection).
Read-only inventory of /input (SHA-256, size, format, DOI/title/year extraction),
classifies duplicate/version relations conservatively (exact_byte_duplicate vs
same_identifier_candidate vs possible_version vs supplementary_to), builds a
deterministic collision-safe dry-run naming plan, and optionally stages copies to
a separate authorized output tree (--apply-to) with SHA-256 verification and a
reversible rollback manifest—never modifying /input.

Usage:
  PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/inventory_and_dedup.py \
      --input-dir /input --work-dir /app/work [--init-output /app/output/result.json] \
      [--apply-to /app/output/organized_library]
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
import shutil
from pathlib import Path
from typing import Any

DOI_RE = re.compile(r"\b(10\.\d{4,9}/[-._;()/:A-Za-z0-9]+)\b")
YEAR_RE = re.compile(r"\b((?:19|20)\d{2})\b")
FORBIDDEN_FS_RE = re.compile(r'[<>:"/\\|?*\x00-\x1f]+')
SUPP_HINT_RE = re.compile(r"(?:supp(?:lement(?:ary|al)?)?|appendix|dataset|data_table|si[_-]|supporting)", re.I)
PREPRINT_HINT_RE = re.compile(r"(?:arxiv|biorxiv|medrxiv|chemrxiv|ssrn|preprint|v\d+)", re.I)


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


def normalize_doi(raw: str | None) -> str | None:
    if not raw or not isinstance(raw, str):
        return None
    s = re.sub(r"^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)", "", raw.strip(), flags=re.I)
    m = DOI_RE.search(s)
    return m.group(1).rstrip(".,;)]}").lower() if m else None


def normalize_title(raw: str | None) -> str:
    if not raw or not isinstance(raw, str):
        return ""
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9\u4e00-\u9fff]+", " ", raw.lower())).strip()


def sanitize_filename_component(raw: str, max_len: int = 64) -> str:
    s = FORBIDDEN_FS_RE.sub("_", raw.strip())
    s = re.sub(r"\s+", "_", s).strip("._")
    if len(s) > max_len:
        s = s[:max_len].rstrip("._")
    return s or "unnamed"


def inspect_pdf_meta(path: Path) -> dict[str, Any]:
    try:
        head = path.read_bytes()[:16]
        if not head.startswith(b"%PDF-"):
            return {"parse_status": "error", "error": "Invalid PDF header"}
    except OSError as exc:
        return {"parse_status": "error", "error": str(exc)}
    fitz_mod = None
    try:
        import pymupdf as fitz_mod  # type: ignore
    except Exception:
        try:
            import fitz as fitz_mod  # type: ignore
        except Exception:
            fitz_mod = None
    if fitz_mod is None:
        return {"parse_status": "partial", "note": "PDF header valid; PDF parser unavailable for text extraction"}
    try:
        doc = fitz_mod.open(str(path))
        if getattr(doc, "needs_pass", False):
            doc.close()
            return {"parse_status": "error", "error": "Encrypted PDF"}
        meta = doc.metadata or {}
        first_txt = doc[0].get_text("text")[:2000] if len(doc) > 0 else ""
        pages = len(doc)
        doc.close()
        doi = normalize_doi(first_txt)
        return {
            "parse_status": "ok" if first_txt.strip() else "partial",
            "page_count": pages,
            "title_raw": (meta.get("title") or "").strip() or None,
            "author_raw": (meta.get("author") or "").strip() or None,
            "doi_norm": doi,
            "has_text_layer": bool(first_txt.strip()),
        }
    except Exception as exc:
        return {"parse_status": "error", "error": f"PDF parse failed: {type(exc).__name__}: {exc}"}


def infer_local_class(rel: str, ext: str, text_hint: str, has_text: bool = True) -> tuple[str, str]:
    low = rel.lower()
    if ext == ".pdf" and not has_text:
        return "scan_or_unparsed", "pdf_without_text_layer"
    if SUPP_HINT_RE.search(low):
        return ("dataset" if ext in (".csv", ".tsv", ".xlsx", ".parquet", ".sqlite") else "supplementary_material"), "filename_or_ext_hint"
    if ext in (".csv", ".tsv", ".xlsx", ".sqlite", ".db"):
        return "dataset", "tabular_or_db_extension"
    if PREPRINT_HINT_RE.search(low) or PREPRINT_HINT_RE.search(text_hint[:600]):
        return "preprint", "preprint_identifier_or_filename"
    if DOI_RE.search(text_hint[:1500]):
        return "journal_article", "doi_present_in_source"
    return "unresolved", "insufficient_explicit_type_evidence"


def build_curation_plan(input_dir: Path, work_dir: Path, apply_to: Path | None = None) -> dict[str, Any]:
    work_dir.mkdir(parents=True, exist_ok=True)
    records: list[dict[str, Any]] = []
    input_errors: list[str] = []
    case_data: dict[str, Any] = {}
    task_md = ""
    sha_groups: dict[str, list[str]] = collections.defaultdict(list)
    doi_groups: dict[str, list[str]] = collections.defaultdict(list)
    title_groups: dict[str, list[str]] = collections.defaultdict(list)
    seq = 0

    if not input_dir.is_dir():
        input_errors.append(f"Input directory does not exist: {input_dir}")
    else:
        for p in sorted(input_dir.rglob("*")):
            if not p.is_file() or p.is_symlink():
                continue
            rel = p.relative_to(input_dir).as_posix()
            digest, err = sha256_file(p)
            ext = p.suffix.lower()
            lname = p.name.lower()
            if lname == "case.json":
                txt, terr = read_text_safe(p)
                if txt:
                    try:
                        case_data = json.loads(txt)
                    except json.JSONDecodeError as exc:
                        input_errors.append(f"{rel}: invalid JSON: {exc}")
                elif terr:
                    input_errors.append(f"{rel}: {terr}")
                continue
            if lname == "task.md":
                txt, _ = read_text_safe(p)
                task_md = txt or ""
                continue

            seq += 1
            rec_id = f"LIB-{seq:03d}"
            title_raw: str | None = None
            author_raw: str | None = None
            year_raw: str | None = None
            doi_norm: str | None = None
            text_hint = ""
            parse_stat = "ok"
            parse_err: str | None = err
            has_text = True

            if err:
                parse_stat = "error"
                input_errors.append(f"{rel}: {err}")
            elif ext == ".pdf":
                pm = inspect_pdf_meta(p)
                parse_stat = pm.get("parse_status", "ok")
                parse_err = pm.get("error")
                if parse_stat == "error":
                    input_errors.append(f"{rel}: {parse_err}")
                title_raw = pm.get("title_raw")
                author_raw = pm.get("author_raw")
                doi_norm = pm.get("doi_norm")
                has_text = bool(pm.get("has_text_layer", True))
            elif ext == ".json":
                txt, terr = read_text_safe(p)
                if txt is None:
                    parse_stat, parse_err = "error", terr
                    input_errors.append(f"{rel}: {terr}")
                else:
                    text_hint = txt[:2000]
                    try:
                        obj = json.loads(txt)
                        if isinstance(obj, dict):
                            title_raw = str(obj.get("title") or "").strip() or None
                            author_raw = str(obj.get("author") or obj.get("first_author") or "").strip() or None
                            year_raw = str(obj.get("year") or "").strip() or None
                            doi_norm = normalize_doi(str(obj.get("doi") or obj.get("DOI") or ""))
                    except json.JSONDecodeError as exc:
                        parse_stat, parse_err = "error", f"Invalid JSON: {exc}"
                        input_errors.append(f"{rel}: {parse_err}")
            elif ext in (".md", ".txt", ".csv", ".tsv"):
                txt, terr = read_text_safe(p)
                if txt is None:
                    parse_stat, parse_err = "error", terr
                    input_errors.append(f"{rel}: {terr}")
                else:
                    text_hint = txt[:2000]
                    for ln in txt.splitlines()[:10]:
                        if ln.strip().startswith("#"):
                            title_raw = ln.lstrip("#").strip()
                            break
                    doi_norm = normalize_doi(text_hint)
                    ym = YEAR_RE.search(text_hint[:500])
                    if ym:
                        year_raw = ym.group(1)

            local_cls, cls_basis = infer_local_class(rel, ext, text_hint, has_text=has_text)
            if digest:
                sha_groups[digest].append(rec_id)
            if doi_norm:
                doi_groups[doi_norm].append(rec_id)
            tnorm = normalize_title(title_raw)
            if len(tnorm) >= 12:
                title_groups[tnorm].append(rec_id)

            records.append({
                "record_id": rec_id,
                "original_rel_path": rel,
                "size_bytes": p.stat().st_size,
                "sha256": digest,
                "ext": ext,
                "parse_status": parse_stat,
                "parse_error": parse_err,
                "local_class": local_cls,
                "class_evidence": cls_basis,
                "metadata": {
                    "title_raw": title_raw,
                    "author_raw": author_raw,
                    "year_raw": year_raw,
                    "doi_norm": doi_norm,
                },
            })

    # Conservative relation graph
    relations: list[dict[str, Any]] = []
    for h, ids in sorted(sha_groups.items()):
        if len(ids) > 1:
            relations.append({"relation": "exact_byte_duplicate", "evidence": f"sha256={h[:16]}...", "record_ids": ids})
    for d, ids in sorted(doi_groups.items()):
        if len(ids) > 1:
            relations.append({"relation": "same_identifier_candidate", "evidence": f"doi={d}", "record_ids": ids})
    for t, ids in sorted(title_groups.items()):
        if len(ids) > 1:
            shas = {next(r["sha256"] for r in records if r["record_id"] == rid) for rid in ids}
            if len(shas) > 1:
                relations.append({"relation": "possible_version", "evidence": f"title_norm={t[:60]} (distinct bytes)", "record_ids": ids})

    # Deterministic, collision-safe dry-run rename plan
    used_targets: set[str] = set()
    rename_plan: list[dict[str, Any]] = []
    for r in records:
        md = r["metadata"]
        parts = []
        if md["year_raw"]:
            parts.append(sanitize_filename_component(md["year_raw"], 8))
        if md["author_raw"]:
            parts.append(sanitize_filename_component(md["author_raw"].split(",")[0].split()[0], 20))
        if md["title_raw"]:
            parts.append(sanitize_filename_component(md["title_raw"], 48))
        stem = "_".join(parts) if parts else sanitize_filename_component(Path(r["original_rel_path"]).stem, 56)
        folder = r["local_class"]
        cand = f"{folder}/{stem}{r['ext']}"
        collision = False
        if cand.lower() in used_targets:
            collision = True
            suffix = (r["sha256"] or r["record_id"])[:8]
            cand = f"{folder}/{stem}__{suffix}{r['ext']}"
        used_targets.add(cand.lower())
        rename_plan.append({
            "record_id": r["record_id"],
            "source_rel_path": r["original_rel_path"],
            "proposed_rel_path": cand,
            "expected_sha256": r["sha256"],
            "collision_resolved": collision,
            "action": "dry_run_only",
        })

    # Optional authorized copy-stage execution (NEVER modifies /input)
    rollback_manifest: list[dict[str, Any]] = []
    if apply_to is not None:
        apply_to.mkdir(parents=True, exist_ok=True)
        for item in rename_plan:
            src = input_dir / item["source_rel_path"]
            dst = apply_to / item["proposed_rel_path"]
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
            dst_sha, _ = sha256_file(dst)
            verified = bool(dst_sha and dst_sha == item["expected_sha256"])
            item["action"] = "copied_verified" if verified else "copy_hash_mismatch"
            rollback_manifest.append({
                "record_id": item["record_id"],
                "source_rel_path": item["source_rel_path"],
                "staged_path": str(dst.resolve()),
                "sha256_verified": verified,
            })

    ok_recs = [r for r in records if r["parse_status"] == "ok"]
    if input_errors and not ok_recs:
        parse_status = "failed"
    elif input_errors or (records and len(ok_recs) < len(records)):
        parse_status = "partial"
    elif not records and not case_data:
        parse_status = "failed"
        input_errors.append("No readable input files found")
    else:
        parse_status = "ok"

    plan = {
        "schema_version": "1.0",
        "generated_at_utc": utc_now(),
        "input_dir": str(input_dir.resolve()),
        "work_dir": str(work_dir.resolve()),
        "case_id": case_data.get("case_id"),
        "output_contract": case_data.get("output_contract"),
        "task_md_excerpt": task_md[:1500],
        "parse_status": parse_status,
        "initial_case_status": "blocked" if parse_status == "failed" else "partial",
        "record_count": len(records),
        "records": records,
        "relations": relations,
        "rename_plan": rename_plan,
        "rollback_manifest": rollback_manifest,
        "input_errors": input_errors,
    }
    (work_dir / "library_plan.json").write_text(json.dumps(plan, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return plan


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Inventory, deduplicate, and plan collision-safe organization for research library.")
    ap.add_argument("--input-dir", required=True)
    ap.add_argument("--work-dir", required=True)
    ap.add_argument("--init-output", default="")
    ap.add_argument("--apply-to", default="", help="Optional separate authorized output dir to stage verified copies")
    args = ap.parse_args(argv)

    plan = build_curation_plan(
        Path(args.input_dir),
        Path(args.work_dir),
        apply_to=Path(args.apply_to) if args.apply_to else None,
    )
    if args.init_output:
        out_p = Path(args.init_output)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        skel = {
            "case_id": plan["case_id"],
            "parse_status": plan["parse_status"],
            "case_status": plan["initial_case_status"],
            "input_errors": plan["input_errors"],
            "limitations": ["Early library-curation checkpoint; classification review and contract finalization pending."],
        }
        out_p.write_text(json.dumps(skel, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print(json.dumps({
        "ok": True,
        "plan_path": str(Path(args.work_dir).resolve() / "library_plan.json"),
        "case_id": plan["case_id"],
        "parse_status": plan["parse_status"],
        "initial_case_status": plan["initial_case_status"],
        "record_count": plan["record_count"],
        "relation_count": len(plan["relations"]),
        "staged_count": len(plan["rollback_manifest"]),
        "input_error_count": len(plan["input_errors"]),
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
