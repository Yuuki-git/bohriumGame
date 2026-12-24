#!/usr/bin/env python3
"""Deterministic source-linked literature annotation extractor, indexer, and retriever.

Pure Python 3 standard library with optional graceful PDF annotation extraction
(pymupdf/fitz -> pypdf) when PDFs are present. Inventories all /input files with
SHA-256 & duplicate-copy clusters (keeping distinct versions separate), extracts
annotations from JSON/JSONL, CSV/TSV, Markdown/TXT notes, BibTeX/RIS, and native
PDF annotation layers, writes <work-dir>/annotation_index.json, and supports
deterministic local search (--query / --tag / --doc / --type).

Usage:
  PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/index_annotations.py \
      --input-dir /input --work-dir /app/work [--init-output /app/output/result.json]
  PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/index_annotations.py \
      --index /app/work/annotation_index.json --query "pore volume" [--tag methods]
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
from pathlib import Path
from typing import Any

TAG_RE = re.compile(r"(?<!\w)#([A-Za-z0-9_\-\u4e00-\u9fff]{2,40})")
PAGE_RE = re.compile(r"\b(?:pp?\.?|page|页)\s*(\d+(?:\s*[-–]\s*\d+)?)", re.I)
COLOR_RE = re.compile(r"(#[0-9a-fA-F]{6}\b|\b(?:yellow|green|blue|pink|red|orange|purple|gray|grey)\b)", re.I)
CITE_KEY_RE = re.compile(r"@([A-Za-z][A-Za-z0-9_:-]{1,50})")
TOKEN_RE = re.compile(r"[A-Za-z0-9_]+|[\u4e00-\u9fff]")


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


def _import_pymupdf() -> Any:
    try:
        import pymupdf  # type: ignore
        return pymupdf
    except Exception:
        try:
            import fitz  # type: ignore
            return fitz
        except Exception:
            return None


def extract_pdf_annotations(path: Path, doc_id: str, file_sha: str | None) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    annots: list[dict[str, Any]] = []
    fitz_mod = _import_pymupdf()
    if fitz_mod is not None:
        try:
            doc = fitz_mod.open(str(path))
            if getattr(doc, "needs_pass", False):
                doc.close()
                return [], {"read_status": "error", "error": "Encrypted PDF requires password", "extractor": "pymupdf"}
            page_count = len(doc)
            idx = 0
            for pno in range(page_count):
                page = doc[pno]
                a = page.first_annot
                while a is not None:
                    idx += 1
                    info = a.info or {}
                    atype = (a.type[1] if isinstance(a.type, (tuple, list)) and len(a.type) > 1 else str(a.type)).lower()
                    rect = [round(float(x), 2) for x in a.rect] if getattr(a, "rect", None) else None
                    colors = getattr(a, "colors", {}) or {}
                    col = colors.get("stroke") or colors.get("fill")
                    raw_col = "#{:02x}{:02x}{:02x}".format(*(int(max(0, min(1, c)) * 255) for c in col[:3])) if isinstance(col, (list, tuple)) and len(col) >= 3 else None
                    quoted = page.get_textbox(a.rect).strip() if getattr(a, "rect", None) else ""
                    annots.append({
                        "annotation_id": f"{doc_id}-A{idx:03d}",
                        "source_doc_id": doc_id,
                        "file_sha256": file_sha,
                        "page": pno + 1,
                        "page_indexing": "1-based",
                        "bbox": rect,
                        "annotation_type": atype or "unknown",
                        "color_raw": raw_col,
                        "color_meaning": "not_supplied",
                        "quoted_text": quoted,
                        "note_text": (info.get("content") or "").strip(),
                        "author": info.get("title") or None,
                        "tags": TAG_RE.findall(info.get("content") or ""),
                        "extraction_method": "native_pdf_annotation_layer",
                        "ocr_derived": False,
                    })
                    a = a.next
            doc.close()
            return annots, {"read_status": "ok", "page_count": page_count, "extractor": "pymupdf", "annot_count": len(annots)}
        except Exception as exc:
            return [], {"read_status": "error", "error": f"PDF parse failed ({type(exc).__name__}: {exc})", "extractor": "pymupdf"}

    # Fallback check: verify PDF magic header even without pymupdf
    try:
        head = path.read_bytes()[:16]
        if not head.startswith(b"%PDF-"):
            return [], {"read_status": "error", "error": "Invalid PDF header", "extractor": "stdlib_header"}
        return [], {"read_status": "partial", "error": "PDF library unavailable; native PDF annotations not extracted", "extractor": "stdlib_header"}
    except OSError as exc:
        return [], {"read_status": "error", "error": str(exc), "extractor": "stdlib_header"}


def extract_json_annotations(path: Path, doc_id: str, file_sha: str | None) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    text, enc, warn = read_text_safe(path)
    if text is None:
        return [], {"read_status": "error", "error": warn}
    records: list[dict[str, Any]] = []
    try:
        if path.suffix.lower() == ".jsonl":
            raw_items = [json.loads(ln) for ln in text.splitlines() if ln.strip()]
        else:
            obj = json.loads(text)
            if isinstance(obj, list):
                raw_items = obj
            elif isinstance(obj, dict):
                raw_items = obj.get("annotations") or obj.get("highlights") or obj.get("notes") or obj.get("items") or []
                if not isinstance(raw_items, list):
                    raw_items = []
            else:
                raw_items = []
    except json.JSONDecodeError as exc:
        return [], {"read_status": "error", "error": f"Invalid JSON: {exc}"}

    for idx, item in enumerate(raw_items, 1):
        if not isinstance(item, dict):
            continue
        quote = str(item.get("quote") or item.get("quoted_text") or item.get("text") or item.get("excerpt") or "").strip()
        note = str(item.get("note") or item.get("comment") or item.get("note_text") or item.get("annotation") or "").strip()
        if not quote and not note:
            continue
        raw_tags = item.get("tags") or []
        tags = [str(t).lstrip("#") for t in raw_tags] if isinstance(raw_tags, list) else TAG_RE.findall(str(raw_tags))
        tags = sorted(set(tags + TAG_RE.findall(note)))
        records.append({
            "annotation_id": str(item.get("annotation_id") or item.get("id") or f"{doc_id}-A{idx:03d}"),
            "source_doc_id": str(item.get("source_doc_id") or item.get("doc_id") or item.get("source_id") or doc_id),
            "file_sha256": file_sha,
            "source_version": item.get("version") or item.get("source_version") or None,
            "page": item.get("page") if item.get("page") is not None else item.get("page_number"),
            "bbox": item.get("bbox") or item.get("rect") or item.get("quad_points") or None,
            "annotation_type": str(item.get("type") or item.get("annotation_type") or "export_record").lower(),
            "color_raw": item.get("color") or item.get("color_raw") or None,
            "color_meaning": item.get("color_label") or "not_supplied",
            "quoted_text": quote,
            "note_text": note,
            "tags": tags,
            "extraction_method": str(item.get("extraction_method") or "sidecar_json_export"),
            "ocr_derived": bool(item.get("ocr_derived", False)),
        })
    return records, {"read_status": "ok", "encoding": enc, "annot_count": len(records)}


def extract_csv_annotations(path: Path, doc_id: str, file_sha: str | None) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    text, enc, warn = read_text_safe(path)
    if text is None:
        return [], {"read_status": "error", "error": warn}
    delim = "\t" if path.suffix.lower() == ".tsv" else ","
    reader = csv.DictReader(text.splitlines(), delimiter=delim)
    records: list[dict[str, Any]] = []
    for idx, row in enumerate(reader, 1):
        low = {str(k or "").strip().lower(): (v or "").strip() for k, v in row.items()}
        quote = low.get("quote") or low.get("quoted_text") or low.get("excerpt") or low.get("text") or ""
        note = low.get("note") or low.get("comment") or low.get("note_text") or low.get("annotation") or ""
        if not quote and not note:
            continue
        tags = sorted(set(t.strip().lstrip("#") for t in re.split(r"[;,|]", low.get("tags", "")) if t.strip()) | set(TAG_RE.findall(note)))
        records.append({
            "annotation_id": low.get("annotation_id") or low.get("id") or f"{doc_id}-A{idx:03d}",
            "source_doc_id": low.get("source_doc_id") or low.get("doc_id") or low.get("source_id") or doc_id,
            "file_sha256": file_sha,
            "source_version": low.get("version") or None,
            "page": low.get("page") or low.get("page_number") or None,
            "bbox": low.get("bbox") or low.get("rect") or None,
            "annotation_type": (low.get("type") or low.get("annotation_type") or "csv_export").lower(),
            "color_raw": low.get("color") or None,
            "color_meaning": low.get("color_label") or "not_supplied",
            "quoted_text": quote,
            "note_text": note,
            "tags": tags,
            "extraction_method": "tabular_export",
            "ocr_derived": low.get("ocr_derived", "").lower() in ("true", "1", "yes"),
        })
    return records, {"read_status": "ok", "encoding": enc, "annot_count": len(records)}


def extract_markdown_annotations(path: Path, doc_id: str, file_sha: str | None) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    text, enc, warn = read_text_safe(path)
    if text is None:
        return [], {"read_status": "error", "error": warn}
    records: list[dict[str, Any]] = []
    cur_section = "root"
    idx = 0
    for lineno, raw_line in enumerate(text.splitlines(), 1):
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("#"):
            cur_section = line.lstrip("#").strip()
            continue
        is_quote = line.startswith(">")
        is_bullet = line.startswith(("- ", "* ", "+ "))
        if not (is_quote or is_bullet):
            continue
        body = line[1:].strip() if is_quote else line[2:].strip()
        if not body:
            continue
        idx += 1
        pm = PAGE_RE.search(body)
        cm = COLOR_RE.search(body)
        ck = CITE_KEY_RE.search(body)
        tags = sorted(set(TAG_RE.findall(body)))
        records.append({
            "annotation_id": f"{doc_id}-A{idx:03d}",
            "source_doc_id": ck.group(1) if ck else doc_id,
            "file_sha256": file_sha,
            "page": pm.group(1) if pm else None,
            "section": cur_section,
            "line_number": lineno,
            "annotation_type": "highlight_quote" if is_quote else "margin_note",
            "color_raw": cm.group(1) if cm else None,
            "color_meaning": "not_supplied",
            "quoted_text": body if is_quote else "",
            "note_text": "" if is_quote else body,
            "tags": tags,
            "extraction_method": "markdown_note_parser",
            "ocr_derived": "ocr" in body.lower(),
        })
    return records, {"read_status": "ok", "encoding": enc, "annot_count": len(records)}


def _tokenize(text: str) -> list[str]:
    return [t.lower() for t in TOKEN_RE.findall(text or "")]


def search_index(index: dict[str, Any], query: str = "", tag: str = "", doc_id: str = "", ann_type: str = "", top_k: int = 20) -> dict[str, Any]:
    annots = index.get("annotations", [])
    q_toks = _tokenize(query)
    hits: list[dict[str, Any]] = []
    # Compute simple IDF for deterministic BM25-like ranking
    n_docs = max(1, len(annots))
    df: collections.Counter[str] = collections.Counter()
    doc_toks: list[list[str]] = []
    for a in annots:
        toks = _tokenize(f"{a.get('quoted_text','')} {a.get('note_text','')} {' '.join(a.get('tags') or [])}")
        doc_toks.append(toks)
        for t in set(toks):
            df[t] += 1

    for a, toks in zip(annots, doc_toks):
        if tag and tag.lower().lstrip("#") not in [t.lower() for t in (a.get("tags") or [])]:
            continue
        if doc_id and str(a.get("source_doc_id", "")).lower() != doc_id.lower():
            continue
        if ann_type and str(a.get("annotation_type", "")).lower() != ann_type.lower():
            continue
        if q_toks:
            tf = collections.Counter(toks)
            matched = [t for t in set(q_toks) if tf[t] > 0]
            if not matched:
                continue
            score = sum((1.0 + math.log(tf[t])) * math.log(1.0 + n_docs / (1.0 + df[t])) for t in matched)
            exact_phrase = query.strip().lower() in (f"{a.get('quoted_text','')} {a.get('note_text','')}").lower()
            if exact_phrase:
                score += 2.0
        else:
            matched = []
            score = 1.0
            exact_phrase = False
        hits.append({
            "annotation_id": a["annotation_id"],
            "source_doc_id": a["source_doc_id"],
            "page": a.get("page"),
            "annotation_type": a.get("annotation_type"),
            "color_raw": a.get("color_raw"),
            "quoted_text": a.get("quoted_text", ""),
            "note_text": a.get("note_text", ""),
            "tags": a.get("tags", []),
            "matched_tokens": sorted(matched),
            "exact_phrase_match": exact_phrase,
            "score": round(score, 4),
        })
    hits.sort(key=lambda h: (-h["score"], h["annotation_id"]))
    return {
        "query": query,
        "filters": {"tag": tag or None, "doc_id": doc_id or None, "annotation_type": ann_type or None},
        "hit_count": len(hits),
        "status": "matched" if hits else "no_hit",
        "hits": hits[:top_k],
    }


def build_index(input_dir: Path, work_dir: Path) -> dict[str, Any]:
    work_dir.mkdir(parents=True, exist_ok=True)
    inventory: list[dict[str, Any]] = []
    annotations: list[dict[str, Any]] = []
    input_errors: list[str] = []
    case_data: dict[str, Any] = {}
    task_md = ""
    sha_to_paths: dict[str, list[str]] = collections.defaultdict(list)
    doc_seq = 0

    if not input_dir.is_dir():
        input_errors.append(f"Input directory does not exist: {input_dir}")
    else:
        for p in sorted(input_dir.rglob("*")):
            if not p.is_file() or p.is_symlink():
                continue
            rel = p.relative_to(input_dir).as_posix()
            digest, err = sha256_file(p)
            lname = p.name.lower()
            ext = p.suffix.lower()
            if digest:
                sha_to_paths[digest].append(rel)
            rec: dict[str, Any] = {"rel_path": rel, "size_bytes": p.stat().st_size, "sha256": digest, "ext": ext}
            if err:
                rec["read_error"] = err
                input_errors.append(f"{rel}: {err}")

            if lname == "case.json":
                txt, _, terr = read_text_safe(p)
                if txt is not None:
                    try:
                        case_data = json.loads(txt)
                        rec["role"] = "case_metadata"
                    except json.JSONDecodeError as exc:
                        input_errors.append(f"{rel}: invalid JSON: {exc}")
                else:
                    input_errors.append(f"{rel}: {terr}")
                inventory.append(rec)
                continue
            if lname == "task.md":
                txt, _, _ = read_text_safe(p)
                task_md = txt or ""
                rec["role"] = "task_prompt"
                inventory.append(rec)
                continue

            doc_seq += 1
            doc_id = f"D{doc_seq:02d}"
            rec["doc_id"] = doc_id
            extracted: list[dict[str, Any]] = []
            meta: dict[str, Any] = {"read_status": "ok"}
            if ext == ".pdf":
                extracted, meta = extract_pdf_annotations(p, doc_id, digest)
            elif ext in (".json", ".jsonl"):
                extracted, meta = extract_json_annotations(p, doc_id, digest)
            elif ext in (".csv", ".tsv"):
                extracted, meta = extract_csv_annotations(p, doc_id, digest)
            elif ext in (".md", ".markdown", ".txt"):
                extracted, meta = extract_markdown_annotations(p, doc_id, digest)
            else:
                meta = {"read_status": "ok", "note": "Inventoried non-annotation file"}
            rec.update(meta)
            if meta.get("read_status") == "error":
                input_errors.append(f"{rel}: {meta.get('error')}")
            inventory.append(rec)
            annotations.extend(extracted)

    # Duplicate-copy clusters (exact byte SHA-256) and duplicate-annotation clusters (normalized text)
    dup_files = [{"sha256": h, "paths": ps} for h, ps in sha_to_paths.items() if len(ps) > 1]
    norm_map: dict[str, list[str]] = collections.defaultdict(list)
    for a in annotations:
        key = re.sub(r"\s+", " ", f"{a.get('quoted_text','')}||{a.get('note_text','')}").strip().lower()
        if len(key) >= 6:
            norm_map[key].append(a["annotation_id"])
    dup_annots = [{"normalized_preview": k[:80], "annotation_ids": ids} for k, ids in norm_map.items() if len(ids) > 1]

    data_items = [r for r in inventory if r.get("doc_id")]
    ok_items = [r for r in data_items if r.get("read_status") == "ok"]
    if input_errors and not ok_items:
        parse_status = "failed"
    elif input_errors or (data_items and len(ok_items) < len(data_items)):
        parse_status = "partial"
    elif not inventory:
        parse_status = "failed"
        input_errors.append("No readable input files found")
    else:
        parse_status = "ok"

    index = {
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
        "duplicate_file_clusters": dup_files,
        "duplicate_annotation_clusters": dup_annots,
        "annotations": annotations,
        "input_errors": input_errors,
    }
    (work_dir / "annotation_index.json").write_text(json.dumps(index, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return index


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Extract, index, and search source-linked literature annotations.")
    ap.add_argument("--input-dir", default="")
    ap.add_argument("--work-dir", default="")
    ap.add_argument("--index", default="", help="Existing annotation_index.json for query mode")
    ap.add_argument("--init-output", default="", help="Optional early checkpoint result.json path")
    ap.add_argument("--query", default="")
    ap.add_argument("--tag", default="")
    ap.add_argument("--doc", default="")
    ap.add_argument("--type", default="")
    args = ap.parse_args(argv)

    if args.index and not args.input_dir:
        index = json.loads(Path(args.index).read_text(encoding="utf-8"))
        print(json.dumps(search_index(index, query=args.query, tag=args.tag, doc_id=args.doc, ann_type=args.type), ensure_ascii=False, indent=2))
        return 0

    if not args.input_dir or not args.work_dir:
        print(json.dumps({"ok": False, "error": "Provide --input-dir and --work-dir (or --index for query mode)"}))
        return 2

    index = build_index(Path(args.input_dir), Path(args.work_dir))
    if args.init_output:
        out_p = Path(args.init_output)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        skel = {
            "case_id": index["case_id"],
            "parse_status": index["parse_status"],
            "case_status": index["initial_case_status"],
            "input_errors": index["input_errors"],
            "limitations": ["Early annotation index checkpoint; curation and verification pending."],
        }
        out_p.write_text(json.dumps(skel, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    out_summary: dict[str, Any] = {
        "ok": True,
        "index_path": str(Path(args.work_dir).resolve() / "annotation_index.json"),
        "case_id": index["case_id"],
        "parse_status": index["parse_status"],
        "initial_case_status": index["initial_case_status"],
        "file_count": len(index["inventory"]),
        "annotation_count": len(index["annotations"]),
        "duplicate_file_clusters": len(index["duplicate_file_clusters"]),
        "duplicate_annotation_clusters": len(index["duplicate_annotation_clusters"]),
        "input_error_count": len(index["input_errors"]),
    }
    if args.query or args.tag or args.doc or args.type:
        out_summary["search"] = search_index(index, query=args.query, tag=args.tag, doc_id=args.doc, ann_type=args.type)
    print(json.dumps(out_summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
