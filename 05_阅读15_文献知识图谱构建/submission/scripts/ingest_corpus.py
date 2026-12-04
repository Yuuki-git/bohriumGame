#!/usr/bin/env python3
"""Stage 2: Unified Multi-Paper Corpus Ingestion & JATS XML Formula Cross-Check.

Handles the Harbor revised two-paper bundle:
  - corpus-manifest.json
  - primary-material.json
  - secondary-material.json
  - material.json (combined paragraph index)
  - secondary-publisher.xml (JATS XML for verifying linearized formulas/sub/sup/tables)
AND gracefully falls back to generic PDF / Markdown / TXT / JSON bundles.

Guarantees:
  - Root DOI/title/authors from case.json are ONLY bound to the primary paper, never secondary papers.
  - Multi-format copies of the same paper are deduplicated under ONE independent source_id.
  - Every paragraph is anchored with exact location_type ('jats_paragraph_id' vs 'pdf_page').
  - Generates per-paper reading files and deterministic cross-paper overlap/non-merge hints.
"""

import sys

sys.dont_write_bytecode = True

import argparse
import re
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

from common import (
    DEFAULT_INPUT_DIR,
    DEFAULT_WORK_DIR,
    canonical_key,
    normalize_for_quote_match,
    normalize_whitespace,
    parse_jats_xml,
    read_json,
    read_text_utf8,
    sha256_file,
    sha256_text,
    slugify,
    utc_now_iso,
    write_json,
    write_text_utf8,
)

STOPWORDS = {
    "the", "and", "for", "with", "that", "this", "from", "were", "was", "are", "has", "have",
    "had", "but", "not", "can", "may", "also", "such", "than", "then", "into", "over", "under",
    "between", "during", "using", "used", "based", "study", "paper", "results", "result", "data",
    "analysis", "method", "methods", "model", "models", "table", "figure", "section", "shown",
    "observed", "found", "reported", "compared", "higher", "lower", "significant", "different",
    "similar", "however", "therefore", "whereas", "while", "after", "before", "within", "across",
    "their", "these", "those", "which", "where", "when", "both", "each", "more", "most", "other",
    "only", "some", "many", "well", "high", "low", "all", "two", "one", "three", "first", "second",
}


def _normalize_authors(val: Any) -> List[str]:
    if val is None:
        return []
    if isinstance(val, str):
        parts = [p.strip() for p in re.split(r";|,(?=\s*[A-Z])|\band\b", val) if p.strip()]
        return parts or ([val.strip()] if val.strip() else [])
    if isinstance(val, list):
        out: List[str] = []
        for item in val:
            if isinstance(item, str) and item.strip():
                out.append(item.strip())
            elif isinstance(item, dict):
                name = item.get("name") or item.get("full_name")
                if not name:
                    given = item.get("given") or item.get("given_names") or item.get("first") or ""
                    family = item.get("family") or item.get("surname") or item.get("last") or ""
                    name = normalize_whitespace(f"{given} {family}")
                if name:
                    out.append(str(name))
        return out
    return [str(val)]


def _normalize_manifest_role(role_raw: str, idx: int) -> str:
    r = re.sub(r"[\s\-]+", "_", (role_raw or "").strip().lower())
    if r in ("primary", "primary_paper", "primary_source", "main", "main_paper", "paper_1", "paper1", "anchor"):
        return "primary"
    if r in ("secondary", "secondary_paper", "secondary_source", "comparison", "comparison_paper", "paper_2", "paper2", "companion"):
        return "secondary"
    if not r:
        return "primary" if idx == 0 else ("secondary" if idx == 1 else f"paper_{idx + 1}")
    return r


def _parse_corpus_manifest(manifest_path: Path) -> List[Dict[str, Any]]:
    """Parse corpus-manifest.json across diverse valid field layouts."""
    raw = read_json(manifest_path)
    entries_raw: List[Tuple[Optional[str], Dict[str, Any]]] = []

    if isinstance(raw, list):
        for item in raw:
            if isinstance(item, dict):
                entries_raw.append((None, item))
    elif isinstance(raw, dict):
        list_key = None
        for candidate in ("papers", "sources", "documents", "corpus", "entries", "items", "materials", "files"):
            if isinstance(raw.get(candidate), list):
                list_key = candidate
                break
        if list_key:
            for item in raw[list_key]:
                if isinstance(item, dict):
                    entries_raw.append((None, item))
        else:
            # Maybe dict keyed by source_id -> metadata dict
            for k, v in raw.items():
                if isinstance(v, dict) and any(
                    fld in v for fld in ("doi", "DOI", "title", "source_id", "file", "material_file", "authors", "hash", "sha256")
                ):
                    entries_raw.append((k, v))

    parsed: List[Dict[str, Any]] = []
    for idx, (key_hint, item) in enumerate(entries_raw):
        role_raw = str(item.get("role") or item.get("slot") or item.get("kind") or "").lower()
        role_norm = _normalize_manifest_role(role_raw, idx)
        source_id = str(
            item.get("source_id")
            or item.get("id")
            or item.get("paper_id")
            or item.get("doc_id")
            or key_hint
            or role_norm
        ).strip()
        parsed.append({
            "source_id": source_id,
            "role": role_norm,
            "doi": item.get("doi") or item.get("DOI"),
            "title": item.get("title") or item.get("paper_title"),
            "authors": _normalize_authors(item.get("authors")),
            "year": item.get("year") or item.get("publication_year"),
            "journal": item.get("journal") or item.get("venue") or item.get("publisher"),
            "license": item.get("license") or item.get("licence"),
            "source_hash": item.get("sha256") or item.get("source_hash") or item.get("hash") or item.get("content_hash"),
            "material_file": item.get("material_file") or item.get("file") or item.get("path") or item.get("json_file") or item.get("filename"),
            "xml_file": item.get("xml_file") or item.get("publisher_xml") or item.get("jats_xml"),
            "metadata_origin": "corpus-manifest.json",
            "raw_entry": item,
        })
    return parsed


def _extract_paragraphs_from_json(
    data: Any,
    default_source_id: Optional[str],
    origin_filename: str,
) -> Tuple[List[Dict[str, Any]], Dict[str, Dict[str, Any]]]:
    """Flexibly extract paragraphs and any embedded per-paper metadata from a JSON material file."""
    paragraphs: List[Dict[str, Any]] = []
    embedded_meta: Dict[str, Dict[str, Any]] = {}

    def record_meta(sid: str, obj: Dict[str, Any]) -> None:
        if not sid:
            return
        cur = embedded_meta.setdefault(sid, {})
        for k_out, keys_in in [
            ("doi", ("doi", "DOI")),
            ("title", ("title", "paper_title", "article_title")),
            ("year", ("year", "publication_year")),
            ("journal", ("journal", "venue")),
            ("license", ("license", "licence")),
        ]:
            if not cur.get(k_out):
                for ki in keys_in:
                    if obj.get(ki):
                        cur[k_out] = obj[ki]
                        break
        if not cur.get("authors") and obj.get("authors"):
            cur["authors"] = _normalize_authors(obj.get("authors"))

    doc_para_counter: Dict[str, int] = defaultdict(int)

    def next_auto_pid(eff_sid: str, sec_ctx: str = "") -> str:
        doc_para_counter[eff_sid] += 1
        n = doc_para_counter[eff_sid]
        if sec_ctx:
            prefix = slugify(sec_ctx, 18)
            if prefix and prefix != "item":
                return f"{prefix}-p{n}"
        return f"p-{n}"

    def add_para(
        sid: Optional[str],
        pid: Optional[str],
        text: Any,
        section: str = "",
        extra: Optional[Dict[str, Any]] = None,
        idx: int = 0,
    ) -> None:
        text_str = normalize_whitespace(str(text)) if text is not None else ""
        if not text_str:
            return
        eff_sid = str(sid or default_source_id or slugify(Path(origin_filename).stem)).strip()
        if pid is not None and str(pid).strip():
            eff_pid = str(pid).strip()
        else:
            eff_pid = next_auto_pid(eff_sid, section)
        rec: Dict[str, Any] = {
            "source_id": eff_sid,
            "paragraph_id": eff_pid,
            "section": normalize_whitespace(section),
            "text": text_str,
            "origin_file": origin_filename,
            "location_type": "jats_paragraph_id",
        }
        if extra:
            if extra.get("page") is not None and str(extra.get("location_type", "")).lower() == "pdf_page":
                rec["pdf_page"] = extra["page"]
                rec["location_type"] = "pdf_page"
            if extra.get("jats_id"):
                rec["jats_id"] = str(extra["jats_id"])
            if extra.get("role"):
                rec["role"] = str(extra["role"])
        paragraphs.append(rec)

    def handle_para_list(plist: List[Any], sid_ctx: Optional[str], sec_ctx: str = "") -> None:
        for i, item in enumerate(plist):
            if isinstance(item, str):
                add_para(sid_ctx, None, item, sec_ctx, idx=i)
            elif isinstance(item, dict):
                item_sid = (
                    item.get("source_id")
                    or item.get("paper_id")
                    or item.get("doc_id")
                    or item.get("document_id")
                    or sid_ctx
                )
                pid = (
                    item.get("paragraph_id")
                    or item.get("jats_paragraph_id")
                    or item.get("jats_id")
                    or item.get("para_id")
                    or item.get("pid")
                    or item.get("id")
                    or item.get("locator")
                )
                sec = (
                    item.get("section")
                    or item.get("section_title")
                    or item.get("heading")
                    or item.get("sec_title")
                    or sec_ctx
                )
                txt = (
                    item.get("text")
                    or item.get("content")
                    or item.get("body")
                    or item.get("raw_text")
                    or item.get("paragraph")
                )
                if txt is None and isinstance(item.get("sentences"), list):
                    txt = " ".join(str(s) for s in item["sentences"])
                add_para(item_sid, pid, txt, str(sec or ""), extra=item, idx=i)

    def walk_sections_list(sec_list: List[Any], sid_ctx: Optional[str], parent_title: str = "") -> None:
        for s_idx, sec in enumerate(sec_list):
            if not isinstance(sec, dict):
                if isinstance(sec, str):
                    add_para(sid_ctx, None, sec, parent_title or f"Section {s_idx + 1}", idx=s_idx)
                continue
            own_title = str(sec.get("title") or sec.get("heading") or sec.get("section_title") or sec.get("id") or f"Section {s_idx + 1}").strip()
            sec_title = f"{parent_title} / {own_title}" if parent_title else own_title
            sec_sid = sec.get("source_id") or sec.get("paper_id") or sid_ctx
            has_nested_paras = False
            for pkey in ("paragraphs", "blocks", "chunks"):
                pval = sec.get(pkey)
                if isinstance(pval, list):
                    handle_para_list(pval, str(sec_sid) if sec_sid else None, sec_title)
                    has_nested_paras = True
                elif isinstance(pval, dict):
                    for idx, (pk, pv) in enumerate(pval.items()):
                        if isinstance(pv, str):
                            add_para(str(sec_sid) if sec_sid else None, pk, pv, sec_title, idx=idx)
                        elif isinstance(pv, dict):
                            add_para(
                                pv.get("source_id") or sec_sid,
                                pv.get("paragraph_id") or pk,
                                pv.get("text") or pv.get("content") or pv.get("body"),
                                str(pv.get("section") or pv.get("section_title") or sec_title),
                                extra=pv,
                                idx=idx,
                            )
                    has_nested_paras = True
            if not has_nested_paras and (sec.get("text") or sec.get("content")):
                add_para(
                    sec_sid,
                    sec.get("paragraph_id") or sec.get("jats_paragraph_id") or None,
                    sec.get("text") or sec.get("content"),
                    sec_title,
                    extra=sec,
                    idx=s_idx,
                )
            for sub_key in ("subsections", "sections"):
                if isinstance(sec.get(sub_key), list):
                    walk_sections_list(sec[sub_key], str(sec_sid) if sec_sid else None, sec_title)

    non_doc_dict_keys = {
        "case_id", "metadata", "meta", "output_contract", "schema_version", "warnings", "config",
        "description", "task", "task_description", "question", "questions", "prompt", "prompts",
        "instruction", "instructions", "expected_output", "rubric", "doi", "title", "authors", "year",
    }

    def walk_doc(obj: Any, sid_hint: Optional[str]) -> None:
        if isinstance(obj, list):
            # Could be list of documents or list of paragraphs
            if obj and isinstance(obj[0], dict) and any(
                k in obj[0] for k in ("paragraphs", "sections", "blocks", "chunks")
            ):
                for doc in obj:
                    if isinstance(doc, dict):
                        dsid = doc.get("source_id") or doc.get("paper_id") or doc.get("id") or sid_hint
                        if dsid:
                            record_meta(str(dsid), doc)
                        walk_doc(doc, str(dsid) if dsid else sid_hint)
            else:
                handle_para_list(obj, sid_hint)
            return

        if not isinstance(obj, dict):
            return

        cur_sid = obj.get("source_id") or obj.get("paper_id") or obj.get("doc_id") or sid_hint
        if cur_sid:
            record_meta(str(cur_sid), obj)

        # Nested documents/papers list or dict
        for doc_list_key in ("documents", "papers", "sources", "articles"):
            dval = obj.get(doc_list_key)
            if isinstance(dval, list):
                for doc in dval:
                    if isinstance(doc, dict):
                        dsid = doc.get("source_id") or doc.get("paper_id") or doc.get("id") or cur_sid
                        if dsid:
                            record_meta(str(dsid), doc)
                        walk_doc(doc, str(dsid) if dsid else cur_sid)
                return
            if isinstance(dval, dict):
                for dkey, doc in dval.items():
                    if isinstance(doc, dict):
                        dsid = doc.get("source_id") or doc.get("paper_id") or dkey
                        record_meta(str(dsid), doc)
                        walk_doc(doc, str(dsid))
                    elif isinstance(doc, list):
                        walk_doc(doc, str(dkey))
                return

        # Direct paragraph containers
        found_container = False
        for pkey in ("paragraphs", "blocks", "chunks", "items", "records", "passages", "entries"):
            val = obj.get(pkey)
            if isinstance(val, list):
                handle_para_list(val, str(cur_sid) if cur_sid else None)
                found_container = True
            elif isinstance(val, dict):
                for idx, (pk, pv) in enumerate(val.items()):
                    if isinstance(pv, str):
                        add_para(str(cur_sid) if cur_sid else None, pk, pv, idx=idx)
                    elif isinstance(pv, dict):
                        add_para(
                            pv.get("source_id") or cur_sid,
                            pv.get("paragraph_id") or pk,
                            pv.get("text") or pv.get("content") or pv.get("body"),
                            str(pv.get("section") or pv.get("section_title") or ""),
                            extra=pv,
                            idx=idx,
                        )
                found_container = True

        # Sections container (recursive for subsections/sections!)
        if isinstance(obj.get("sections"), list):
            walk_sections_list(obj["sections"], str(cur_sid) if cur_sid else None)
            found_container = True

        # Abstract if present and not already inside paragraphs
        if obj.get("abstract") and isinstance(obj["abstract"], str):
            abs_text = normalize_whitespace(obj["abstract"])
            already = any(abs_text[:80] in p["text"] for p in paragraphs if p["source_id"] == str(cur_sid or ""))
            if not already:
                add_para(str(cur_sid) if cur_sid else None, "abstract-p1", abs_text, "Abstract")
                found_container = True

        # Dict-keyed multi-paper layout: e.g. {"paper_alpha": {"paragraphs": [...]}, "paper_beta": [...]}
        if not found_container:
            doc_like_entries: List[Tuple[str, Any]] = []
            for k, v in obj.items():
                if str(k).lower() in non_doc_dict_keys:
                    continue
                if isinstance(v, dict) and any(
                    ck in v for ck in ("paragraphs", "sections", "blocks", "chunks", "text", "body", "abstract", "items", "passages", "entries")
                ):
                    doc_like_entries.append((str(k), v))
                elif isinstance(v, list) and v and all(isinstance(it, (dict, str)) for it in v):
                    doc_like_entries.append((str(k), v))
            if doc_like_entries:
                for dkey, dval in doc_like_entries:
                    if isinstance(dval, dict):
                        dsid = str(dval.get("source_id") or dval.get("paper_id") or dkey)
                        record_meta(dsid, dval)
                        walk_doc(dval, dsid)
                    else:
                        walk_doc(dval, dkey)
                found_container = True

        # Fallback: top-level text/body
        if not found_container and isinstance(obj.get("text") or obj.get("body"), str):
            raw_body = str(obj.get("text") or obj.get("body"))
            chunks = [c.strip() for c in re.split(r"\n\s*\n", raw_body) if c.strip()]
            for i, ch in enumerate(chunks):
                add_para(str(cur_sid) if cur_sid else None, None, ch, idx=i)

    walk_doc(data, default_source_id)
    return paragraphs, embedded_meta


def _extract_paragraphs_from_pdf(pdf_path: Path, source_id: str) -> Tuple[List[Dict[str, Any]], List[str], Optional[int]]:
    """Fallback real PDF parser using pymupdf (fitz) or pypdf — sets real pdf_page numbers and page_count."""
    warnings: List[str] = []
    paragraphs: List[Dict[str, Any]] = []
    page_count: Optional[int] = None

    fitz = None
    try:
        import pymupdf as fitz  # type: ignore
    except ImportError:
        try:
            import fitz  # type: ignore
        except ImportError:
            fitz = None

    if fitz is not None and hasattr(fitz, "open"):
        try:
            doc = fitz.open(str(pdf_path))
            page_count = len(doc)
            for page_num in range(page_count):
                page = doc.load_page(page_num)
                text = page.get_text("text") or ""
                blocks = [normalize_whitespace(b) for b in re.split(r"\n\s*\n", text) if normalize_whitespace(b)]
                for b_idx, blk in enumerate(blocks):
                    paragraphs.append({
                        "source_id": source_id,
                        "paragraph_id": f"page-{page_num + 1}-p{b_idx + 1}",
                        "section": f"Page {page_num + 1}",
                        "text": blk,
                        "origin_file": pdf_path.name,
                        "location_type": "pdf_page",
                        "pdf_page": page_num + 1,
                    })
            doc.close()
            return paragraphs, warnings, page_count
        except Exception as exc:
            warnings.append(f"pymupdf failed on {pdf_path.name}: {exc}")

    try:
        from pypdf import PdfReader  # type: ignore

        reader = PdfReader(str(pdf_path))
        page_count = len(reader.pages)
        for page_num, page in enumerate(reader.pages):
            text = page.extract_text() or ""
            blocks = [normalize_whitespace(b) for b in re.split(r"\n\s*\n", text) if normalize_whitespace(b)]
            for b_idx, blk in enumerate(blocks):
                paragraphs.append({
                    "source_id": source_id,
                    "paragraph_id": f"page-{page_num + 1}-p{b_idx + 1}",
                    "section": f"Page {page_num + 1}",
                    "text": blk,
                    "origin_file": pdf_path.name,
                    "location_type": "pdf_page",
                    "pdf_page": page_num + 1,
                })
        return paragraphs, warnings, page_count
    except Exception as exc:
        warnings.append(f"PDF extraction failed on {pdf_path.name} (neither pymupdf nor pypdf succeeded): {exc}")
        return paragraphs, warnings, page_count


def _extract_paragraphs_from_jats_report(
    xml_rep: Dict[str, Any],
    source_id: str,
) -> Tuple[List[Dict[str, Any]], Dict[str, Dict[str, Any]]]:
    """Convert a parsed JATS XML/NXML article directly into grounded corpus paragraphs + metadata."""
    paragraphs: List[Dict[str, Any]] = []
    meta = xml_rep.get("metadata") or {}
    embedded_meta: Dict[str, Dict[str, Any]] = {
        source_id: {
            "doi": meta.get("doi"),
            "title": meta.get("title"),
            "authors": meta.get("authors") or [],
            "year": meta.get("year"),
            "journal": meta.get("journal"),
            "license": meta.get("license"),
        }
    }
    xml_name = xml_rep.get("xml_file", "article.xml")
    for entry in xml_rep.get("paragraphs_ordered") or []:
        txt = normalize_whitespace(entry.get("plain_text") or "")
        if not txt:
            continue
        paragraphs.append({
            "source_id": source_id,
            "paragraph_id": str(entry["paragraph_id"]),
            "section": normalize_whitespace(entry.get("section_title") or ""),
            "text": txt,
            "origin_file": xml_name,
            "location_type": "jats_paragraph_id",
            "xml_verified": True,
            "xml_file": xml_name,
            "xml_paragraph_id": str(entry["paragraph_id"]),
            "xml_plain_text": entry.get("plain_text"),
            "xml_marked_text": entry.get("marked_text"),
            "xml_formula_annotations": entry.get("annotations") or [],
            "xml_linearization_differs": bool(entry.get("has_formula_or_script")),
        })
    return paragraphs, embedded_meta


def _extract_paragraphs_from_text_file(text_path: Path, source_id: str) -> List[Dict[str, Any]]:
    raw = read_text_utf8(text_path)
    is_md = text_path.suffix.lower() == ".md"
    loc_type = "markdown_section_paragraph" if is_md else "plain_text_paragraph"
    paragraphs: List[Dict[str, Any]] = []
    current_section = "Body"
    buf: List[str] = []
    p_idx = 0

    def flush() -> None:
        nonlocal p_idx
        txt = normalize_whitespace(" ".join(buf))
        buf.clear()
        if txt:
            p_idx += 1
            paragraphs.append({
                "source_id": source_id,
                "paragraph_id": f"{slugify(current_section, 20)}-p{p_idx}",
                "section": current_section,
                "text": txt,
                "origin_file": text_path.name,
                "location_type": loc_type,
            })

    for line in raw.splitlines():
        stripped = line.strip()
        if is_md and stripped.startswith("#"):
            flush()
            current_section = stripped.lstrip("#").strip() or "Section"
        elif not stripped:
            flush()
        else:
            buf.append(stripped)
    flush()
    return paragraphs


def _attach_jats_xml_verification(
    paragraphs: List[Dict[str, Any]],
    xml_reports: List[Dict[str, Any]],
    papers_by_id: Dict[str, Dict[str, Any]],
) -> Dict[str, Any]:
    """Cross-verify linearized JSON paragraphs against JATS publisher XML files (e.g., secondary-publisher.xml)."""
    verification_summary: Dict[str, Any] = {
        "xml_files_parsed": [],
        "matched_paragraphs": 0,
        "formula_enriched_paragraphs": [],
        "unmatched_xml_paragraphs": [],
        "tables_extracted": [],
    }

    for xml_rep in xml_reports:
        xml_name = xml_rep["xml_file"]
        verification_summary["xml_files_parsed"].append({
            "xml_file": xml_name,
            "parsed_ok": xml_rep["parsed_ok"],
            "metadata": xml_rep["metadata"],
            "paragraph_count": len(xml_rep["paragraphs_ordered"]),
            "formula_paragraph_count": xml_rep["formula_paragraph_count"],
            "table_count": len(xml_rep["tables"]),
            "error": xml_rep["error"],
        })
        if not xml_rep["parsed_ok"]:
            continue

        # Identify which paper this XML belongs to (secondary-publisher.xml -> secondary paper, or DOI match)
        target_sids: List[str] = []
        xml_doi = (xml_rep["metadata"].get("doi") or "").strip().lower()
        for sid, pinfo in papers_by_id.items():
            p_xml = str(pinfo.get("xml_file") or "").lower()
            p_doi = str(pinfo.get("doi") or "").strip().lower()
            if p_xml and Path(p_xml).name == xml_name.lower():
                target_sids.append(sid)
            elif xml_doi and p_doi and xml_doi == p_doi:
                target_sids.append(sid)
        if not target_sids and "secondary" in xml_name.lower():
            for sid, pinfo in papers_by_id.items():
                if pinfo.get("role") == "secondary" or "secondary" in sid.lower():
                    target_sids.append(sid)
        if not target_sids and "primary" in xml_name.lower():
            for sid, pinfo in papers_by_id.items():
                if pinfo.get("role") == "primary" or "primary" in sid.lower():
                    target_sids.append(sid)

        # Fill missing metadata on the matched paper ONLY (never cross-contaminate)
        if len(target_sids) == 1:
            t_paper = papers_by_id[target_sids[0]]
            t_paper["xml_file"] = xml_name
            for fld in ("doi", "title", "year", "journal", "license"):
                if not t_paper.get(fld) and xml_rep["metadata"].get(fld):
                    t_paper[fld] = xml_rep["metadata"][fld]
            if not t_paper.get("authors") and xml_rep["metadata"].get("authors"):
                t_paper["authors"] = xml_rep["metadata"]["authors"]

        candidate_paras = [p for p in paragraphs if not target_sids or p["source_id"] in target_sids]
        by_pid: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
        for p in candidate_paras:
            by_pid[p["paragraph_id"]].append(p)

        matched_xml_pids: Set[str] = set()
        for xpid, xentry in xml_rep["paragraphs_by_id"].items():
            matched_targets = by_pid.get(xpid, [])
            if not matched_targets:
                # Fallback fuzzy text prefix match within target paper
                x_norm = normalize_for_quote_match(xentry["plain_text"]).lower()
                if len(x_norm) >= 24:
                    prefix = x_norm[:48]
                    for p in candidate_paras:
                        p_norm = normalize_for_quote_match(p["text"]).lower()
                        if prefix in p_norm or (len(p_norm) >= 24 and p_norm[:48] in x_norm):
                            matched_targets.append(p)
                            break

            if matched_targets:
                matched_xml_pids.add(xpid)
                for p in matched_targets:
                    p["xml_verified"] = True
                    p["xml_file"] = xml_name
                    p["xml_paragraph_id"] = xpid
                    p["xml_plain_text"] = xentry["plain_text"]
                    p["xml_marked_text"] = xentry["marked_text"]
                    p["xml_formula_annotations"] = xentry["annotations"]
                    linearization_differs = xentry["has_formula_or_script"] and (
                        normalize_whitespace(p["text"]) != normalize_whitespace(xentry["marked_text"])
                    )
                    p["xml_linearization_differs"] = linearization_differs
                    verification_summary["matched_paragraphs"] += 1
                    if xentry["has_formula_or_script"]:
                        verification_summary["formula_enriched_paragraphs"].append({
                            "source_id": p["source_id"],
                            "paragraph_id": p["paragraph_id"],
                            "xml_paragraph_id": xpid,
                            "json_linearized_excerpt": p["text"][:240],
                            "xml_marked_excerpt": xentry["marked_text"][:240],
                            "annotations": xentry["annotations"],
                        })
            else:
                verification_summary["unmatched_xml_paragraphs"].append({
                    "xml_file": xml_name,
                    "xml_paragraph_id": xpid,
                    "excerpt": xentry["plain_text"][:160],
                })

        for tbl in xml_rep["tables"]:
            verification_summary["tables_extracted"].append({
                "xml_file": xml_name,
                "target_source_ids": target_sids,
                **tbl,
            })

    return verification_summary


def _extract_alignment_candidates(
    paragraphs: List[Dict[str, Any]],
    papers_by_id: Dict[str, Dict[str, Any]],
) -> Dict[str, Any]:
    """Deterministically detect cross-paper acronyms, shared technical terms, and non-merge risks
    across DISTINCT independent source_ids.
    """
    acronym_defs: List[Dict[str, Any]] = []
    # Pattern: Full Phrase (ACRONYM)
    acr_pat = re.compile(r"\b([A-Z][a-zA-Z0-9\-]+(?:\s+[A-Za-z][a-zA-Z0-9\-]+){1,5})\s*\(([A-Z][A-Z0-9\-]{1,10})\)")
    # Chemical/material/technical phrases & acronyms
    tech_token_pat = re.compile(r"\b(?:[A-Z][a-z]?(?:[0-9]+[A-Z]?[a-z]?)+|[A-Z]{2,8}|[A-Za-z0-9]+(?:-[A-Za-z0-9]+){1,3})\b")
    quant_context_pat = re.compile(r"\b\d+(?:\.\d+)?\s*(?:°C|K|%|mV|V|mA|A|cm|nm|um|μm|mm|mg|g|kg|mol|M|mM|h|min|s|eV|Pa|MPa|GPa|Hz|kHz|MHz|wt%|at%)\b")

    term_hits: Dict[str, Dict[str, List[Dict[str, Any]]]] = defaultdict(lambda: defaultdict(list))
    acronym_to_expansions: Dict[str, Dict[str, Set[str]]] = defaultdict(lambda: defaultdict(set))

    for p in paragraphs:
        sid = p["source_id"]
        pid = p["paragraph_id"]
        text = p["text"]
        has_quant = bool(quant_context_pat.search(text))
        quant_vals = quant_context_pat.findall(text)[:6]

        for m in acr_pat.finditer(text):
            full_phrase = normalize_whitespace(m.group(1))
            acr = m.group(2).strip()
            acronym_defs.append({
                "source_id": sid,
                "paragraph_id": pid,
                "full_name": full_phrase,
                "acronym": acr,
            })
            acronym_to_expansions[acr][sid].add(full_phrase)
            term_hits[canonical_key(acr)][sid].append({
                "surface": acr,
                "paragraph_id": pid,
                "has_quant_context": has_quant,
                "quant_samples": quant_vals,
            })
            term_hits[canonical_key(full_phrase)][sid].append({
                "surface": full_phrase,
                "paragraph_id": pid,
                "has_quant_context": has_quant,
                "quant_samples": quant_vals,
            })

        # Bigrams & technical tokens
        seen_in_para: Set[str] = set()
        for tok in tech_token_pat.findall(text):
            ck = canonical_key(tok)
            if len(ck) < 2 or ck in STOPWORDS or ck.isdigit():
                continue
            if ck in seen_in_para:
                continue
            seen_in_para.add(ck)
            term_hits[ck][sid].append({
                "surface": tok,
                "paragraph_id": pid,
                "has_quant_context": has_quant,
                "quant_samples": quant_vals,
            })

        # Technical 2-word phrases with at least one domain-like word (>=4 chars, non-stopword)
        words = re.findall(r"[A-Za-z][A-Za-z0-9\-]{2,}", text)
        for i in range(len(words) - 1):
            w1, w2 = words[i].lower(), words[i + 1].lower()
            if w1 in STOPWORDS or w2 in STOPWORDS:
                continue
            phrase = f"{words[i]} {words[i + 1]}"
            ck = canonical_key(phrase)
            if ck in seen_in_para:
                continue
            seen_in_para.add(ck)
            term_hits[ck][sid].append({
                "surface": phrase,
                "paragraph_id": pid,
                "has_quant_context": has_quant,
                "quant_samples": quant_vals,
            })

    shared_terms: List[Dict[str, Any]] = []
    non_merge_risks: List[Dict[str, Any]] = []

    for ck, by_sid in term_hits.items():
        distinct_sids = sorted(by_sid.keys())
        if len(distinct_sids) < 2:
            continue
        surfaces = sorted({h["surface"] for sid in distinct_sids for h in by_sid[sid]})
        quant_by_sid = {
            sid: sorted({q for h in by_sid[sid] for q in h["quant_samples"]})
            for sid in distinct_sids
        }
        entry = {
            "canonical_key": ck,
            "surface_forms": surfaces[:8],
            "source_ids": distinct_sids,
            "mentions_by_source": {
                sid: [h["paragraph_id"] for h in by_sid[sid][:6]] for sid in distinct_sids
            },
            "quantitative_context_by_source": quant_by_sid,
        }
        shared_terms.append(entry)

        # Flag as non-merge risk if appears with differing quantitative conditions across papers
        # or if an acronym expands differently across papers
        non_empty_quants = [set(v) for v in quant_by_sid.values() if v]
        if len(non_empty_quants) >= 2 and non_empty_quants[0] != non_empty_quants[1]:
            non_merge_risks.append({
                **entry,
                "risk_reason": "Shared term co-occurs with distinct quantitative/experimental parameters across papers; verify whether physical samples, cohorts, or conditions must remain separate in non_merge_decisions.",
            })

    # Acronym collision check (same acronym, different expansions across papers!)
    acronym_collisions: List[Dict[str, Any]] = []
    for acr, by_sid in acronym_to_expansions.items():
        if len(by_sid) >= 2:
            all_exps = {canonical_key(e) for exps in by_sid.values() for e in exps}
            if len(all_exps) >= 2:
                rec = {
                    "acronym": acr,
                    "expansions_by_source": {sid: sorted(exps) for sid, exps in by_sid.items()},
                    "risk_reason": "Acronym expands to different full phrases across papers; MUST NOT merge blindly.",
                }
                acronym_collisions.append(rec)
                non_merge_risks.append(rec)

    shared_terms.sort(key=lambda x: (-len(x["source_ids"]), -sum(len(v) for v in x["mentions_by_source"].values()), x["canonical_key"]))
    return {
        "independent_source_ids": sorted(papers_by_id.keys()),
        "acronym_definitions": acronym_defs,
        "acronym_collisions": acronym_collisions,
        "cross_paper_shared_terms": shared_terms[:60],
        "non_merge_risk_candidates": non_merge_risks[:40],
    }


def _write_reading_packs(
    work_dir: Path,
    papers_by_id: Dict[str, Dict[str, Any]],
    paragraphs: List[Dict[str, Any]],
    no_pdf_pages: bool,
) -> List[str]:
    """Emit concise per-paper Markdown reading packs with exact [source_id | paragraph_id] anchors."""
    reading_dir = work_dir / "reading"
    reading_dir.mkdir(parents=True, exist_ok=True)
    written: List[str] = []

    by_sid: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for p in paragraphs:
        by_sid[p["source_id"]].append(p)

    used_stems: Set[str] = set()
    for sid, pinfo in papers_by_id.items():
        p_loc_type = pinfo.get("location_type", "jats_paragraph_id")
        p_no_pdf = p_loc_type != "pdf_page"
        lines: List[str] = [
            f"# Paper Reading Pack: `{sid}`",
            "",
            f"- **Role**: `{pinfo.get('role', 'paper')}`",
            f"- **Title**: {pinfo.get('title') or '[UNREPORTED IN SOURCE]'}",
            f"- **DOI**: `{pinfo.get('doi') or 'UNREPORTED'}`",
            f"- **Authors**: {', '.join(pinfo.get('authors') or []) or '[UNREPORTED]'}",
            f"- **Year**: `{pinfo.get('year') or 'UNREPORTED'}`",
            f"- **License**: `{pinfo.get('license') or 'UNREPORTED'}`",
            f"- **Source Hash**: `{pinfo.get('source_hash') or 'UNREPORTED'}`",
            f"- **Location Type**: `{p_loc_type}` (`page_count={pinfo.get('page_count')}`, `no_pdf_pages={p_no_pdf}`)",
            "",
            "> **Grounding Rule**: Cite every node and edge using exact `source_id`, `paragraph_id`, and verbatim `evidence_quote` below. NEVER invent PDF page numbers when `no_pdf_pages=True`.",
            "",
        ]
        for p in by_sid.get(sid, []):
            sec_str = f" — Section: {p['section']}" if p.get("section") else ""
            page_str = f" (PDF page {p['pdf_page']})" if p.get("pdf_page") else ""
            lines.append(f"### `[{sid} | {p['paragraph_id']}]`{sec_str}{page_str}")
            lines.append("")
            lines.append(p["text"])
            if p.get("xml_linearization_differs") and p.get("xml_marked_text"):
                lines.append("")
                lines.append(f"> **[JATS XML Verified Sub/Sup/Formula]** (`{p.get('xml_file')}` / `{p.get('xml_paragraph_id')}`): {p['xml_marked_text']}")
            lines.append("")

        base_stem = slugify(sid, 42)
        has_non_ascii = any(ord(ch) > 127 for ch in str(sid))
        stem = f"{base_stem}_{sha256_text(str(sid))[:8]}" if (has_non_ascii or base_stem == "item" or base_stem in used_stems) else base_stem
        suffix = 2
        while stem in used_stems:
            stem = f"{base_stem}_{sha256_text(str(sid))[:8]}_{suffix}"
            suffix += 1
        used_stems.add(stem)

        out_path = reading_dir / f"{stem}.md"
        write_text_utf8(out_path, "\n".join(lines))
        written.append(str(out_path))

    return written


def run_ingest(input_dir: Path, work_dir: Path) -> Dict[str, Any]:
    work_dir.mkdir(parents=True, exist_ok=True)
    bootstrap_path = work_dir / "bootstrap_manifest.json"
    if not bootstrap_path.exists():
        from case_bootstrap import run_bootstrap

        bootstrap = run_bootstrap(input_dir, work_dir, work_dir / "_bootstrap_out", skip_partial_result=True)
    else:
        bootstrap = read_json(bootstrap_path)

    discovered = bootstrap["discovered_files"]
    primary_root_meta = bootstrap.get("primary_only_root_metadata") or {}
    no_pdf_pages = bool(bootstrap.get("no_pdf_pages", True))
    warnings: List[str] = []

    papers_by_id: Dict[str, Dict[str, Any]] = {}
    role_to_sid: Dict[str, str] = {}
    file_to_sid: Dict[str, str] = {}

    # 1. Load corpus-manifest.json if present (authoritative source_id registry)
    manifest_entries: List[Dict[str, Any]] = []
    if discovered.get("corpus_manifest"):
        mpath = Path(discovered["corpus_manifest"]["path"])
        try:
            manifest_entries = _parse_corpus_manifest(mpath)
        except Exception as exc:
            warnings.append(f"Failed to parse corpus-manifest.json: {exc}")

    for idx, entry in enumerate(manifest_entries):
        sid = entry["source_id"]
        role = entry["role"]
        papers_by_id[sid] = {
            "source_id": sid,
            "role": role,
            "doi": entry.get("doi"),
            "title": entry.get("title"),
            "authors": entry.get("authors") or [],
            "year": entry.get("year"),
            "journal": entry.get("journal"),
            "license": entry.get("license"),
            "source_hash": entry.get("source_hash"),
            "material_files": [entry["material_file"]] if entry.get("material_file") else [],
            "xml_file": entry.get("xml_file"),
            "metadata_origin": "corpus-manifest.json",
            "location_type": "jats_paragraph_id",
            "page_count": None,
            "duplicate_format_files": [],
        }
        role_to_sid[role] = sid
        if entry.get("material_file"):
            file_to_sid[Path(str(entry["material_file"])).name.lower()] = sid

    # Ensure primary / secondary slots exist if primary-material.json / secondary-material.json exist without manifest
    if discovered.get("primary_material"):
        pm_name_l = discovered["primary_material"]["name"].lower()
        if "primary" not in role_to_sid and pm_name_l not in file_to_sid:
            sid = "primary"
            if sid not in papers_by_id:
                papers_by_id[sid] = {
                    "source_id": sid,
                    "role": "primary",
                    "doi": None,
                    "title": None,
                    "authors": [],
                    "year": None,
                    "journal": None,
                    "license": None,
                    "source_hash": discovered["primary_material"]["sha256"],
                    "material_files": [discovered["primary_material"]["name"]],
                    "xml_file": None,
                    "metadata_origin": "primary-material.json",
                    "location_type": "jats_paragraph_id",
                    "page_count": None,
                    "duplicate_format_files": [],
                }
            role_to_sid["primary"] = sid
            file_to_sid[pm_name_l] = sid

    if discovered.get("secondary_material"):
        sm_name_l = discovered["secondary_material"]["name"].lower()
        if "secondary" not in role_to_sid and sm_name_l not in file_to_sid:
            sid = "secondary"
            if sid not in papers_by_id:
                papers_by_id[sid] = {
                    "source_id": sid,
                    "role": "secondary",
                    "doi": None,
                    "title": None,
                    "authors": [],
                    "year": None,
                    "journal": None,
                    "license": None,
                    "source_hash": discovered["secondary_material"]["sha256"],
                    "material_files": [discovered["secondary_material"]["name"]],
                    "xml_file": None,
                    "metadata_origin": "secondary-material.json",
                    "location_type": "jats_paragraph_id",
                    "page_count": None,
                    "duplicate_format_files": [],
                }
            role_to_sid["secondary"] = sid
            file_to_sid[sm_name_l] = sid

    # Strictly apply case.json root metadata ONLY to the primary paper (NEVER secondary!)
    primary_sid = role_to_sid.get("primary")
    if not primary_sid and papers_by_id:
        first_sid = next(iter(papers_by_id.keys()))
        first_role = str(papers_by_id[first_sid].get("role") or "").lower()
        if first_role not in ("secondary", "secondary_paper", "supplement", "supplementary", "added_paper"):
            primary_sid = first_sid
    if primary_sid and primary_sid in papers_by_id and str(papers_by_id[primary_sid].get("role") or "").lower() != "secondary":
        pp = papers_by_id[primary_sid]
        for fld in ("doi", "title", "year", "journal", "license"):
            if not pp.get(fld) and primary_root_meta.get(fld):
                pp[fld] = primary_root_meta[fld]
        if not pp.get("authors") and primary_root_meta.get("authors"):
            pp["authors"] = _normalize_authors(primary_root_meta["authors"])

    # 2. Ingest paragraphs in deterministic priority order:
    #    primary-material.json -> secondary-material.json -> manifest files -> material.json -> fallback files
    all_paragraphs: List[Dict[str, Any]] = []
    seen_keys: Set[Tuple[str, str]] = set()
    text_sig_to_sid: Dict[Tuple[str, str], str] = {}  # (paragraph_id, text_hash) -> source_id
    ingested_file_paths: Set[str] = set()
    pdf_page_counts: Dict[str, int] = {}

    def merge_paragraphs(
        new_paras: List[Dict[str, Any]],
        embedded_meta: Dict[str, Dict[str, Any]],
        origin_is_combined: bool = False,
    ) -> None:
        for sid, em in embedded_meta.items():
            if sid in papers_by_id:
                for fld in ("doi", "title", "year", "journal", "license"):
                    if not papers_by_id[sid].get(fld) and em.get(fld):
                        papers_by_id[sid][fld] = em[fld]
                if not papers_by_id[sid].get("authors") and em.get("authors"):
                    papers_by_id[sid]["authors"] = em["authors"]

        for p in new_paras:
            sid = p["source_id"]
            pid = p["paragraph_id"]
            thash = sha256_text(normalize_for_quote_match(p["text"]))[:16]

            # If combined material.json uses generic sid or lacks sid, match back to existing paper!
            if origin_is_combined and sid not in papers_by_id:
                if (pid, thash) in text_sig_to_sid:
                    sid = text_sig_to_sid[(pid, thash)]
                    p["source_id"] = sid
                else:
                    # Try matching normalized role hint
                    role_hint = _normalize_manifest_role(str(p.get("role") or ""), 99) if p.get("role") else ""
                    if role_hint in role_to_sid:
                        sid = role_to_sid[role_hint]
                        p["source_id"] = sid

            if sid not in papers_by_id:
                # Register newly discovered paper cleanly without copying primary root metadata!
                role = "primary" if len(papers_by_id) == 0 else ("secondary" if len(papers_by_id) == 1 else f"paper_{len(papers_by_id) + 1}")
                em = embedded_meta.get(sid, {})
                papers_by_id[sid] = {
                    "source_id": sid,
                    "role": role,
                    "doi": em.get("doi"),
                    "title": em.get("title"),
                    "authors": em.get("authors") or [],
                    "year": em.get("year"),
                    "journal": em.get("journal"),
                    "license": em.get("license"),
                    "source_hash": None,
                    "material_files": [p["origin_file"]],
                    "xml_file": p.get("xml_file"),
                    "metadata_origin": p["origin_file"],
                    "location_type": p["location_type"],
                    "page_count": None,
                    "duplicate_format_files": [],
                }
                if role not in role_to_sid:
                    role_to_sid[role] = sid

            if p["origin_file"] not in papers_by_id[sid]["material_files"]:
                papers_by_id[sid]["material_files"].append(p["origin_file"])

            if (sid, pid) in seen_keys:
                continue
            seen_keys.add((sid, pid))
            text_sig_to_sid[(pid, thash)] = sid
            p["text_sha256_16"] = thash
            all_paragraphs.append(p)

    # 2a. primary-material.json
    if discovered.get("primary_material"):
        pm_path = Path(discovered["primary_material"]["path"])
        ingested_file_paths.add(str(pm_path.resolve()))
        default_sid = file_to_sid.get(pm_path.name.lower()) or role_to_sid.get("primary") or "primary"
        try:
            pm_paras, pm_meta = _extract_paragraphs_from_json(read_json(pm_path), default_sid, pm_path.name)
            merge_paragraphs(pm_paras, pm_meta)
        except Exception as exc:
            warnings.append(f"Failed to parse primary-material.json: {exc}")

    # 2b. secondary-material.json
    if discovered.get("secondary_material"):
        sm_path = Path(discovered["secondary_material"]["path"])
        ingested_file_paths.add(str(sm_path.resolve()))
        default_sid = file_to_sid.get(sm_path.name.lower()) or role_to_sid.get("secondary") or "secondary"
        try:
            sm_paras, sm_meta = _extract_paragraphs_from_json(read_json(sm_path), default_sid, sm_path.name)
            merge_paragraphs(sm_paras, sm_meta)
        except Exception as exc:
            warnings.append(f"Failed to parse secondary-material.json: {exc}")

    # 2c. Any additional manifest-referenced material files (including .xml/.nxml) not yet ingested
    for entry in manifest_entries:
        sid = entry["source_id"]
        mf = entry.get("material_file")
        cand: Optional[Path] = None
        if mf:
            c = Path(mf)
            if not c.is_absolute():
                c = input_dir / mf
            if c.exists():
                cand = c
        if cand is None and entry.get("xml_file"):
            xc = Path(str(entry["xml_file"]))
            if not xc.is_absolute():
                xc = input_dir / str(entry["xml_file"])
            if xc.exists():
                cand = xc
        if cand is not None and str(cand.resolve()) not in ingested_file_paths:
            ingested_file_paths.add(str(cand.resolve()))
            sfx = cand.suffix.lower()
            if sfx == ".json":
                try:
                    ps, em = _extract_paragraphs_from_json(read_json(cand), sid, cand.name)
                    merge_paragraphs(ps, em)
                except Exception as exc:
                    warnings.append(f"Failed to parse manifest file {cand.name}: {exc}")
            elif sfx == ".pdf":
                ps, pw, pcnt = _extract_paragraphs_from_pdf(cand, sid)
                warnings.extend(pw)
                if pcnt is not None:
                    pdf_page_counts[sid] = pcnt
                merge_paragraphs(ps, {})
            elif sfx in (".md", ".txt"):
                ps = _extract_paragraphs_from_text_file(cand, sid)
                merge_paragraphs(ps, {})
            elif sfx in (".xml", ".nxml"):
                xrep = parse_jats_xml(cand)
                if xrep["parsed_ok"]:
                    ps, em = _extract_paragraphs_from_jats_report(xrep, sid)
                    merge_paragraphs(ps, em)
                elif xrep.get("error"):
                    warnings.append(f"Failed to parse manifest XML {cand.name}: {xrep['error']}")

    # 2d. Combined material.json (deduplicated against primary/secondary!)
    if discovered.get("material_json"):
        mat_path = Path(discovered["material_json"]["path"])
        if str(mat_path.resolve()) not in ingested_file_paths:
            ingested_file_paths.add(str(mat_path.resolve()))
            try:
                mat_paras, mat_meta = _extract_paragraphs_from_json(read_json(mat_path), None, mat_path.name)
                merge_paragraphs(mat_paras, mat_meta, origin_is_combined=True)
            except Exception as exc:
                warnings.append(f"Failed to parse material.json: {exc}")

    # 2e. Fallback generic PDF / MD / TXT / JSON files if not yet ingested (with duplicate-format guard!)
    existing_paper_hashes: Dict[str, str] = {}
    existing_paper_dois: Dict[str, str] = {}
    for sid, pinfo in papers_by_id.items():
        s_paras = [p["text"] for p in all_paragraphs if p["source_id"] == sid]
        if s_paras:
            existing_paper_hashes[sha256_text(normalize_for_quote_match(" ".join(s_paras)))] = sid
        if pinfo.get("doi"):
            existing_paper_dois[str(pinfo["doi"]).strip().lower()] = sid

    fallback_candidates = list(discovered.get("pdf_files", [])) + list(discovered.get("other_material_files", []))
    for finfo in fallback_candidates:
        fpath = Path(finfo["path"])
        if str(fpath.resolve()) in ingested_file_paths:
            continue
        if fpath.name.lower() in ("case.json", "task.md", "corpus-manifest.json", "corpus_manifest.json"):
            continue
        ingested_file_paths.add(str(fpath.resolve()))
        cand_sid = slugify(fpath.stem, 40)
        new_paras: List[Dict[str, Any]] = []
        em: Dict[str, Dict[str, Any]] = {}
        pdf_cnt: Optional[int] = None

        if fpath.suffix.lower() == ".pdf":
            new_paras, pw, pdf_cnt = _extract_paragraphs_from_pdf(fpath, cand_sid)
            warnings.extend(pw)
        elif fpath.suffix.lower() in (".md", ".txt"):
            new_paras = _extract_paragraphs_from_text_file(fpath, cand_sid)
        elif fpath.suffix.lower() == ".json":
            try:
                new_paras, em = _extract_paragraphs_from_json(read_json(fpath), cand_sid, fpath.name)
            except Exception as exc:
                warnings.append(f"Skipping non-material JSON {fpath.name}: {exc}")
                continue

        if not new_paras:
            continue

        # Multi-format same-paper deduplication guard!
        full_norm = normalize_for_quote_match(" ".join(p["text"] for p in new_paras))
        full_hash = sha256_text(full_norm)
        cand_doi = str((em.get(cand_sid) or {}).get("doi") or "").strip().lower()

        duplicate_of: Optional[str] = None
        if full_hash in existing_paper_hashes:
            duplicate_of = existing_paper_hashes[full_hash]
        elif cand_doi and cand_doi in existing_paper_dois:
            duplicate_of = existing_paper_dois[cand_doi]

        if duplicate_of:
            if duplicate_of in papers_by_id:
                papers_by_id[duplicate_of]["duplicate_format_files"].append(fpath.name)
            warnings.append(
                f"Detected multi-format duplicate '{fpath.name}' matching existing paper '{duplicate_of}'; "
                f"NOT counted as an independent paper."
            )
            continue

        eff_sid = new_paras[0]["source_id"]
        existing_paper_hashes[full_hash] = eff_sid
        if cand_doi:
            existing_paper_dois[cand_doi] = eff_sid
        if pdf_cnt is not None:
            pdf_page_counts[eff_sid] = pdf_cnt
        merge_paragraphs(new_paras, em)

    # 3. Parse JATS XML/NXML files (secondary-publisher.xml, standalone JATS XML-only papers, etc.)
    xml_reports: List[Dict[str, Any]] = []
    para_count_pre_xml: Dict[str, int] = defaultdict(int)
    for p in all_paragraphs:
        para_count_pre_xml[p["source_id"]] += 1

    for xinfo in discovered.get("publisher_xml_files", []):
        xpath = Path(xinfo["path"])
        xrep = parse_jats_xml(xpath)
        xml_reports.append(xrep)
        if not xrep["parsed_ok"] or not xrep["paragraphs_ordered"]:
            if xrep.get("error"):
                warnings.append(f"Failed to parse JATS XML {xpath.name}: {xrep['error']}")
            continue

        # Check if this XML belongs to an existing paper or is a standalone JATS XML-only paper
        xml_name_l = xpath.name.lower()
        xml_doi = (xrep["metadata"].get("doi") or "").strip().lower()
        matched_sid: Optional[str] = None
        for sid, pinfo in papers_by_id.items():
            p_xml = str(pinfo.get("xml_file") or "").lower()
            p_doi = str(pinfo.get("doi") or "").strip().lower()
            if p_xml and Path(p_xml).name == xml_name_l:
                matched_sid = sid
                break
            if xml_doi and p_doi and xml_doi == p_doi:
                matched_sid = sid
                break
        if matched_sid is None and "secondary" in xml_name_l and "secondary" in role_to_sid:
            matched_sid = role_to_sid["secondary"]
        if matched_sid is None and "primary" in xml_name_l and "primary" in role_to_sid:
            matched_sid = role_to_sid["primary"]

        if matched_sid is not None and para_count_pre_xml.get(matched_sid, 0) > 0:
            # Companion publisher XML for an already-ingested paper -> enrich via _attach_jats_xml_verification
            continue

        # Either matched_sid has 0 paragraphs OR this is a standalone XML-only paper!
        full_xml_norm = normalize_for_quote_match(" ".join(e["plain_text"] for e in xrep["paragraphs_ordered"]))
        full_xml_hash = sha256_text(full_xml_norm)
        if matched_sid is None:
            if full_xml_hash in existing_paper_hashes:
                dup_sid = existing_paper_hashes[full_xml_hash]
                papers_by_id[dup_sid].setdefault("xml_file", xpath.name)
                continue
            if xml_doi and xml_doi in existing_paper_dois:
                dup_sid = existing_paper_dois[xml_doi]
                papers_by_id[dup_sid].setdefault("xml_file", xpath.name)
                continue

        target_sid = matched_sid or slugify(xpath.stem, 40)
        x_paras, x_meta = _extract_paragraphs_from_jats_report(xrep, target_sid)
        if x_paras:
            merge_paragraphs(x_paras, x_meta)
            if target_sid in papers_by_id:
                papers_by_id[target_sid]["xml_file"] = xpath.name
            para_count_pre_xml[target_sid] += len(x_paras)
            existing_paper_hashes[full_xml_hash] = target_sid
            if xml_doi:
                existing_paper_dois[xml_doi] = target_sid

    xml_verification = _attach_jats_xml_verification(all_paragraphs, xml_reports, papers_by_id)
    write_json(work_dir / "jats_xml_verification.json", xml_verification)

    # 3b. Inline corpus fallback from case.json ONLY when zero external paragraphs were ingested
    if not all_paragraphs and discovered.get("case_json"):
        try:
            case_raw = read_json(Path(discovered["case_json"]["path"]))
        except Exception:
            case_raw = None
        if isinstance(case_raw, dict):
            allowed_inline_keys = ("papers", "documents", "sources", "articles", "materials", "passages", "paragraphs", "sections", "corpus", "texts")
            forbidden_inline_keys = {
                "description", "task", "task_description", "question", "questions",
                "prompt", "prompts", "instruction", "instructions", "output_contract",
                "expected_output", "rubric",
            }
            inline_subset: Dict[str, Any] = {}
            for ck in allowed_inline_keys:
                if ck in case_raw and ck not in forbidden_inline_keys:
                    val = case_raw[ck]
                    # Filter out short filename lists like ["paper1.pdf"] in `materials`
                    if isinstance(val, list):
                        cleaned_list = [
                            it for it in val
                            if isinstance(it, dict)
                            or (
                                isinstance(it, str)
                                and len(it.strip()) >= 40
                                and not re.search(r"\.(?:pdf|json|xml|nxml|md|txt|csv|tsv)$", it.strip(), re.I)
                            )
                        ]
                        if cleaned_list:
                            inline_subset[ck] = cleaned_list
                    elif isinstance(val, dict) and val:
                        inline_subset[ck] = val
            if inline_subset:
                in_paras, in_meta = _extract_paragraphs_from_json(inline_subset, "inline_primary", "case.json")
                if in_paras:
                    merge_paragraphs(in_paras, in_meta)

    # Finalize per-paper paragraph counts, independent location_type & page_count, and content hashes
    paras_by_sid: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for p in all_paragraphs:
        paras_by_sid[p["source_id"]].append(p)

    for sid, pinfo in papers_by_id.items():
        sid_paras = paras_by_sid.get(sid, [])
        pinfo["paragraph_count"] = len(sid_paras)
        has_pdf_paras = any(p.get("location_type") == "pdf_page" or p.get("pdf_page") is not None for p in sid_paras)
        if has_pdf_paras:
            pinfo["location_type"] = "pdf_page"
            pinfo["page_count"] = pdf_page_counts.get(sid) or max(
                (int(p["pdf_page"]) for p in sid_paras if p.get("pdf_page") is not None),
                default=None,
            )
        else:
            if sid_paras:
                pinfo["location_type"] = sid_paras[0].get("location_type") or "jats_paragraph_id"
            else:
                mat_files = [str(f).lower() for f in (pinfo.get("material_files") or [])]
                pinfo["location_type"] = "pdf_page" if any(f.endswith(".pdf") for f in mat_files) else "jats_paragraph_id"
            pinfo["page_count"] = None
        if not pinfo.get("source_hash"):
            joined = " ".join(p["text"] for p in sid_paras)
            pinfo["source_hash"] = sha256_text(joined)

    no_pdf_pages = not any(p.get("location_type") == "pdf_page" for p in papers_by_id.values())
    if papers_by_id:
        loc_types = {p.get("location_type") for p in papers_by_id.values()}
        if loc_types == {"pdf_page"}:
            default_location_type = "pdf_page"
        elif "jats_paragraph_id" in loc_types:
            default_location_type = "jats_paragraph_id"
        else:
            default_location_type = next(iter(loc_types))
    else:
        default_location_type = bootstrap.get("default_location_type", "jats_paragraph_id")

    # 4. Build cross-paper alignment & non-merge risk hints
    alignment_candidates = _extract_alignment_candidates(all_paragraphs, papers_by_id)
    write_json(work_dir / "alignment_candidates.json", alignment_candidates)

    # 5. Write per-paper reading packs
    reading_files = _write_reading_packs(work_dir, papers_by_id, all_paragraphs, no_pdf_pages)

    # 6. Build corpus_index.json keyed for O(1) audit lookups
    paragraphs_by_key: Dict[str, Dict[str, Any]] = {}
    for p in all_paragraphs:
        key = f"{p['source_id']}::{p['paragraph_id']}"
        paragraphs_by_key[key] = p

    corpus_index: Dict[str, Any] = {
        "schema_version": "1.0.0",
        "ingested_at_utc": utc_now_iso(),
        "case_id": bootstrap.get("case_id"),
        "bundle_mode": bootstrap.get("bundle_mode"),
        "no_pdf_pages": no_pdf_pages,
        "default_location_type": default_location_type,
        "primary_only_root_metadata": primary_root_meta,
        "independent_paper_count": len(papers_by_id),
        "independent_source_ids": list(papers_by_id.keys()),
        "papers": papers_by_id,
        "total_paragraphs": len(all_paragraphs),
        "paragraphs": all_paragraphs,
        "paragraphs_by_key": paragraphs_by_key,
        "jats_xml_summary": {
            "xml_files": [x["xml_file"] for x in xml_verification["xml_files_parsed"]],
            "matched_paragraphs": xml_verification["matched_paragraphs"],
            "formula_enriched_count": len(xml_verification["formula_enriched_paragraphs"]),
            "tables_extracted_count": len(xml_verification["tables_extracted"]),
        },
        "reading_pack_files": reading_files,
        "warnings": warnings,
    }
    write_json(work_dir / "corpus_index.json", corpus_index)
    return corpus_index


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Ingest multi-paper corpus and cross-check JATS XML.")
    parser.add_argument("--input-dir", type=Path, default=DEFAULT_INPUT_DIR)
    parser.add_argument("--work-dir", type=Path, default=DEFAULT_WORK_DIR)
    args = parser.parse_args(argv)

    idx = run_ingest(args.input_dir, args.work_dir)
    print(
        f"[ingest] independent_papers={idx['independent_paper_count']} ({', '.join(idx['independent_source_ids'])}) "
        f"paragraphs={idx['total_paragraphs']} no_pdf_pages={idx['no_pdf_pages']} "
        f"xml_formula_enriched={idx['jats_xml_summary']['formula_enriched_count']}"
    )
    for w in idx["warnings"]:
        print(f"[ingest][WARN] {w}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
