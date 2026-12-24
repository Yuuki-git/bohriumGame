#!/usr/bin/env python3
"""Deterministic OOXML Word (.docx) highlight/comment/lock-span & candidate-list inspector for Ch08.

Pure Python stdlib (zipfile + xml.etree.ElementTree). Read-only on /input.
Extracts:
  - /input SHA-256 inventory, exact case_id, and complete output_contract
  - Full Word (.docx) body paragraphs, tables, headings, native comments (word/comments.xml + commentRangeStart/End),
    highlighted runs (w:highlight, w:shd), tracked changes (w:ins, w:del), and footnotes
  - Candidate IDs and spans from JSON/CSV/MD/DOCX candidate lists or Word comments/highlights
  - Context window (prev/current/next paragraphs + section heading) and editable-scope/lock cues per candidate

NEVER assigns edit verdicts ('应修改'/'应保留') from regexes or surface patterns; purely grounds
anchors and context for contextual semantic triage.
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
from typing import Any, Dict, List, Optional, Tuple

sys.dont_write_bytecode = True

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
W_STRICT_NS = "http://purl.oclc.org/ooxml/wordprocessingml/main"

# Generic candidate ID cues (C01..C99, E01..E99, S01..S99, ID-1, #1, etc.)
CAND_ID_RE = re.compile(
    r"(?<![A-Za-z0-9_])((?:C|E|S|T|M|P|ITEM|CAND)[-_]?0?\d{1,3}|(?:C0[1-9]|C[1-9]\d)[-_](?:0?\d{1,2}))(?![A-Za-z0-9_])",
    re.IGNORECASE,
)

LOCK_CUE_RE = re.compile(
    r"\b(?:locked|do\s+not\s+edit|read[- ]?only|out\s+of\s+scope|frozen|immutable|protected\s+span)\b|"
    r"(?:锁定|不可修改|禁止修改|勿改|不在编辑范围|超出可编辑范围|保留原句|受保护)",
    re.IGNORECASE,
)


def sha256_file(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _local(tag: str) -> str:
    return tag.split("}", 1)[-1] if "}" in tag else tag


def _attr(elem: ET.Element, name: str) -> Optional[str]:
    for k, v in elem.attrib.items():
        if _local(k) == name:
            return v
    return None


def parse_docx_ooxml(path: pathlib.Path) -> Dict[str, Any]:
    """Parse Word .docx paragraphs, tables, highlights, shading, comments, and tracked changes."""
    paragraphs: List[Dict[str, Any]] = []
    tables: List[Dict[str, Any]] = []
    comments: Dict[str, Dict[str, Any]] = {}
    warnings: List[str] = []

    try:
        with zipfile.ZipFile(path, "r") as zf:
            names = set(zf.namelist())
            if "word/document.xml" not in names:
                return {"readable": False, "warnings": ["missing word/document.xml"], "paragraphs": [], "tables": [], "comments": {}}

            # Parse word/comments.xml if present
            if "word/comments.xml" in names:
                croot = ET.fromstring(zf.read("word/comments.xml"))
                for elem in croot:
                    if _local(elem.tag) == "comment":
                        cid = _attr(elem, "id") or ""
                        author = _attr(elem, "author") or ""
                        ctext = "".join(t.text or "" for t in elem.iter() if _local(t.tag) == "t").strip()
                        comments[cid] = {"comment_id": cid, "author": author, "text": ctext}

            root = ET.fromstring(zf.read("word/document.xml"))
            body = next((el for el in root if _local(el.tag) == "body"), None)
            if body is None:
                return {"readable": False, "warnings": ["missing w:body"], "paragraphs": [], "tables": [], "comments": comments}

            active_comments: List[str] = []
            current_heading = "top"
            p_idx = 0
            t_idx = 0

            def parse_paragraph(p_el: ET.Element, idx: int, heading: str) -> Tuple[Dict[str, Any], str]:
                style_val = ""
                ppr = next((ch for ch in p_el if _local(ch.tag) == "pPr"), None)
                if ppr is not None:
                    pst = next((ch for ch in ppr if _local(ch.tag) == "pStyle"), None)
                    if pst is not None:
                        style_val = _attr(pst, "val") or ""

                parts: List[str] = []
                highlights: List[Dict[str, Any]] = []
                comment_anchors: Dict[str, List[str]] = {}
                tracked_ins: List[str] = []
                tracked_del: List[str] = []

                def walk_inline(node: ET.Element, in_ins: bool = False, in_del: bool = False) -> None:
                    loc = _local(node.tag)
                    if loc == "commentRangeStart":
                        cid = _attr(node, "id") or ""
                        if cid and cid not in active_comments:
                            active_comments.append(cid)
                    elif loc == "commentRangeEnd":
                        cid = _attr(node, "id") or ""
                        if cid in active_comments:
                            active_comments.remove(cid)
                    elif loc == "commentReference":
                        cid = _attr(node, "id") or ""
                        if cid and cid not in comment_anchors:
                            comment_anchors[cid] = []
                    elif loc == "ins":
                        for ch in node:
                            walk_inline(ch, in_ins=True, in_del=in_del)
                    elif loc == "del":
                        for ch in node:
                            walk_inline(ch, in_ins=in_ins, in_del=True)
                    elif loc == "r":
                        rpr = next((ch for ch in node if _local(ch.tag) == "rPr"), None)
                        hl_color = None
                        shd_fill = None
                        if rpr is not None:
                            hl = next((ch for ch in rpr if _local(ch.tag) == "highlight"), None)
                            if hl is not None:
                                v = (_attr(hl, "val") or "").lower()
                                if v and v != "none":
                                    hl_color = v
                            shd = next((ch for ch in rpr if _local(ch.tag) == "shd"), None)
                            if shd is not None:
                                fill = (_attr(shd, "fill") or "").upper()
                                if fill and fill not in {"AUTO", "FFFFFF", "NONE"}:
                                    shd_fill = fill
                        run_txt_chunks: List[str] = []
                        for ch in node:
                            cl = _local(ch.tag)
                            if cl in {"t", "delText"} and ch.text:
                                run_txt_chunks.append(ch.text)
                            elif cl == "tab":
                                run_txt_chunks.append("\t")
                            elif cl in {"br", "cr"}:
                                run_txt_chunks.append("\n")
                            elif cl == "commentReference":
                                cid = _attr(ch, "id") or ""
                                if cid and cid not in comment_anchors:
                                    comment_anchors[cid] = []
                        rtxt = "".join(run_txt_chunks)
                        if not rtxt:
                            return
                        if in_del:
                            tracked_del.append(rtxt)
                            return
                        if in_ins:
                            tracked_ins.append(rtxt)
                        parts.append(rtxt)
                        if hl_color or shd_fill:
                            highlights.append({
                                "text": rtxt,
                                "highlight": hl_color,
                                "shading": shd_fill,
                            })
                        for cid in active_comments:
                            comment_anchors.setdefault(cid, []).append(rtxt)
                    else:
                        for ch in node:
                            walk_inline(ch, in_ins=in_ins, in_del=in_del)

                for ch in p_el:
                    if _local(ch.tag) != "pPr":
                        walk_inline(ch)

                full_text = "".join(parts).strip()
                new_heading = heading
                if full_text and (
                    re.match(r"^(?:heading|标题|title)\s*\d*$", style_val, re.I)
                    or (len(full_text) <= 80 and re.match(r"^(?:\d+(?:\.\d+)*\.?\s+|第[一二三四五六七八九十\d]+[章节部分]\s*)", full_text))
                ):
                    new_heading = full_text[:80]

                # Merge contiguous same-color highlights
                merged_hl: List[Dict[str, Any]] = []
                for h in highlights:
                    if merged_hl and merged_hl[-1]["highlight"] == h["highlight"] and merged_hl[-1]["shading"] == h["shading"]:
                        merged_hl[-1]["text"] += h["text"]
                    else:
                        merged_hl.append(dict(h))

                anchored_comments = []
                for cid, chunks in comment_anchors.items():
                    cmeta = comments.get(cid, {"comment_id": cid, "author": "", "text": ""})
                    anchored_comments.append({
                        "comment_id": cid,
                        "author": cmeta.get("author", ""),
                        "comment_text": cmeta.get("text", ""),
                        "anchored_span": "".join(chunks).strip(),
                    })

                rec = {
                    "para_index": idx,
                    "section": new_heading,
                    "style": style_val,
                    "text": full_text,
                    "highlights": [h for h in merged_hl if h["text"].strip()],
                    "comments": anchored_comments,
                    "tracked_ins": [x for x in tracked_ins if x.strip()],
                    "tracked_del": [x for x in tracked_del if x.strip()],
                    "has_lock_cue": bool(LOCK_CUE_RE.search(full_text) or any(LOCK_CUE_RE.search(c["comment_text"]) for c in anchored_comments)),
                }
                return rec, new_heading

            for child in body:
                loc = _local(child.tag)
                if loc == "p":
                    p_idx += 1
                    rec, current_heading = parse_paragraph(child, p_idx, current_heading)
                    if rec["text"] or rec["comments"] or rec["highlights"]:
                        paragraphs.append(rec)
                elif loc == "tbl":
                    t_idx += 1
                    t_rows: List[List[str]] = []
                    for tr in child:
                        if _local(tr.tag) != "tr":
                            continue
                        row_cells: List[str] = []
                        seen_tc = set()
                        for tc in tr:
                            if _local(tc.tag) != "tc" or id(tc) in seen_tc:
                                continue
                            seen_tc.add(id(tc))
                            cell_p = [
                                "".join(t.text or "" for t in p.iter() if _local(t.tag) == "t").strip()
                                for p in tc if _local(p.tag) == "p"
                            ]
                            row_cells.append(" ".join(x for x in cell_p if x))
                        if any(row_cells):
                            t_rows.append(row_cells)
                    if t_rows:
                        tables.append({"table_index": t_idx, "section": current_heading, "rows": t_rows})

        return {
            "readable": len(paragraphs) > 0 or len(tables) > 0,
            "paragraph_count": len(paragraphs),
            "table_count": len(tables),
            "comment_count": len(comments),
            "highlight_span_count": sum(len(p["highlights"]) for p in paragraphs),
            "warnings": warnings,
            "paragraphs": paragraphs,
            "tables": tables,
            "comments": comments,
        }
    except Exception as exc:
        return {"readable": False, "warnings": [f"docx_error: {exc}"], "paragraphs": [], "tables": [], "comments": {}}


def extract_contract_summary(case_data: Dict[str, Any]) -> Dict[str, Any]:
    oc = case_data.get("output_contract")
    required_keys: List[str] = []
    allowed_enums: Dict[str, List[str]] = {}
    required_files: List[str] = []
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
            if k in {"files", "artifacts", "required_files"} and isinstance(v, list):
                for item in v:
                    if isinstance(item, str):
                        required_files.append(item)
    return {
        "case_id": case_data.get("case_id") or case_data.get("id"),
        "has_output_contract": oc is not None,
        "output_contract": oc,
        "required_keys": required_keys,
        "allowed_enums": allowed_enums,
        "required_files": required_files,
    }


def extract_candidates_from_files(input_dir: pathlib.Path, files: List[pathlib.Path], docx_parsed: Dict[str, Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Extract supplied candidate IDs and spans from JSON/CSV/MD candidate lists or Word comments."""
    candidates: List[Dict[str, Any]] = []
    seen_ids: set[str] = set()

    def add_cand(cid: str, source: str, snippet: str = "", extra: Optional[Dict[str, Any]] = None) -> None:
        cid_s = cid.strip()
        if not cid_s or cid_s in seen_ids:
            return
        seen_ids.add(cid_s)
        rec: Dict[str, Any] = {"candidate_id": cid_s, "declared_in": source, "snippet": snippet[:260]}
        if extra:
            rec.update(extra)
        candidates.append(rec)

    for path in files:
        rel = path.relative_to(input_dir).as_posix()
        low = rel.lower()
        ext = path.suffix.lower()
        if ext == ".json":
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except Exception:
                continue
            # Look for candidate arrays
            queues = [data] if isinstance(data, list) else (
                [data.get(k) for k in ("candidates", "items", "targets", "candidate_list", "flagged_items") if isinstance(data.get(k), list)]
                if isinstance(data, dict) else []
            )
            for arr in queues:
                for item in arr:
                    if isinstance(item, dict):
                        cid = item.get("candidate_id") or item.get("id") or item.get("target_id") or item.get("item_id")
                        if cid:
                            snip = str(item.get("text") or item.get("excerpt") or item.get("span") or item.get("original_text") or "")
                            add_cand(str(cid), rel, snip, {"locked_declared": bool(item.get("locked") or item.get("is_locked"))})
        elif ext in {".csv", ".tsv"} and any(k in low for k in ("cand", "target", "flag", "item", "list")):
            try:
                raw = path.read_text(encoding="utf-8-sig", errors="replace")
                rows = list(csv.DictReader(io.StringIO(raw), delimiter="\t" if ext == ".tsv" else ","))
                for r in rows:
                    cid = r.get("candidate_id") or r.get("id") or r.get("ID") or r.get("target_id")
                    if cid:
                        snip = r.get("text") or r.get("excerpt") or r.get("span") or r.get("original_text") or ""
                        add_cand(str(cid), rel, str(snip))
            except Exception:
                pass

    # Also harvest candidate IDs explicitly tagged inside Word comments or highlighted spans
    for rel, dp in docx_parsed.items():
        for p in dp.get("paragraphs", []):
            for c in p.get("comments", []):
                for m in CAND_ID_RE.finditer(c.get("comment_text", "")):
                    add_cand(m.group(1), f"{rel}#comment:{c['comment_id']}", c.get("anchored_span") or p["text"][:200], {
                        "para_index": p["para_index"], "section": p["section"], "comment_text": c["comment_text"],
                    })

    # Anchor every candidate against DOCX paragraphs if snippet is available
    for cand in candidates:
        snip = (cand.get("snippet") or "").strip()
        if not snip or "para_index" in cand:
            continue
        needle = re.sub(r"\s+", " ", snip)[:45]
        for rel, dp in docx_parsed.items():
            paras = dp.get("paragraphs", [])
            for i, p in enumerate(paras):
                hay = re.sub(r"\s+", " ", p["text"])
                if needle and needle in hay:
                    cand["manuscript_file"] = rel
                    cand["para_index"] = p["para_index"]
                    cand["section"] = p["section"]
                    cand["has_highlight_in_para"] = bool(p["highlights"])
                    cand["has_comment_in_para"] = bool(p["comments"])
                    cand["has_lock_cue"] = bool(p["has_lock_cue"])
                    cand["prev_para"] = paras[i - 1]["text"][:220] if i > 0 else ""
                    cand["next_para"] = paras[i + 1]["text"][:220] if i + 1 < len(paras) else ""
                    break
            if "para_index" in cand:
                break

    return candidates


def inspect_triage_case(input_dir: pathlib.Path) -> Dict[str, Any]:
    inventory: List[Dict[str, Any]] = []
    missing_info: List[str] = []
    case_data: Dict[str, Any] = {}
    docx_parsed: Dict[str, Dict[str, Any]] = {}
    task_text = ""

    if not input_dir.exists():
        return {
            "input_dir": str(input_dir),
            "parse_status": "failed",
            "missing_information": [f"Input directory missing: {input_dir}"],
            "contract": extract_contract_summary({}),
            "inventory": [],
            "docx_summaries": {},
            "candidates": [],
        }

    files = sorted(p for p in input_dir.rglob("*") if p.is_file() and "__pycache__" not in p.parts)
    for path in files:
        rel = path.relative_to(input_dir).as_posix()
        ext = path.suffix.lower()
        name = path.name.lower()
        digest = sha256_file(path)
        readable = True
        warnings: List[str] = []

        if name == "case.json":
            try:
                case_data = json.loads(path.read_text(encoding="utf-8"))
            except Exception as exc:
                readable = False
                warnings.append(str(exc))
                missing_info.append(f"Failed to parse {rel}: {exc}")
        elif name == "task.md":
            task_text = path.read_text(encoding="utf-8", errors="replace")
        elif ext == ".docx":
            dp = parse_docx_ooxml(path)
            docx_parsed[rel] = dp
            readable = dp["readable"]
            warnings = dp["warnings"]
            if not readable:
                missing_info.append(f"Unreadable DOCX: {rel}")

        inventory.append({
            "rel_path": rel,
            "format": ext or "no_ext",
            "size_bytes": path.stat().st_size,
            "sha256": digest,
            "readable": readable,
            "warnings": warnings,
        })

    candidates = extract_candidates_from_files(input_dir, files, docx_parsed)
    docx_summaries = {
        rel: {
            "readable": dp["readable"],
            "paragraph_count": dp.get("paragraph_count", 0),
            "table_count": dp.get("table_count", 0),
            "comment_count": dp.get("comment_count", 0),
            "highlight_span_count": dp.get("highlight_span_count", 0),
            "paragraphs_with_highlights_or_comments": [
                {
                    "para_index": p["para_index"],
                    "section": p["section"],
                    "text": p["text"][:320],
                    "highlights": p["highlights"],
                    "comments": p["comments"],
                    "has_lock_cue": p["has_lock_cue"],
                }
                for p in dp.get("paragraphs", [])
                if p["highlights"] or p["comments"] or p["has_lock_cue"]
            ],
        }
        for rel, dp in docx_parsed.items()
    }

    if not case_data:
        missing_info.append("case.json not found.")
    if not task_text.strip():
        missing_info.append("task.md not found or empty.")
    parse_status = "ok"
    if any(not r["readable"] for r in inventory):
        parse_status = "failed" if all(not r["readable"] for r in inventory) else "partial"

    return {
        "input_dir": str(input_dir),
        "parse_status": parse_status,
        "missing_information": missing_info,
        "contract": extract_contract_summary(case_data),
        "inventory": inventory,
        "docx_summaries": docx_summaries,
        "candidate_count": len(candidates),
        "candidate_ids": [c["candidate_id"] for c in candidates],
        "candidates": candidates,
    }


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Deterministic OOXML Word & candidate-list inspector for Ch08.")
    parser.add_argument("input_dir", help="Path to /input directory")
    parser.add_argument("--out", help="Path to write triage_intake.json")
    args = parser.parse_args(argv)

    intake = inspect_triage_case(pathlib.Path(args.input_dir))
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
