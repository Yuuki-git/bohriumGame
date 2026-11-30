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


def _parse_corpus_manifest(manifest_path: Path) -> List[Dict[str, Any]]:
    """Parse corpus-manifest.json across diverse valid field layouts (list, documents/papers/sources/items/corpus, or keyed dicts)."""
    raw = read_json(manifest_path)
    entries_raw: List[Tuple[Optional[str], Dict[str, Any]]] = []

    def _is_paper_dict(d: Any) -> bool:
        return isinstance(d, dict) and any(
            fld in d
            for fld in (
                "doi", "DOI", "title", "paper_title", "article_title", "source_id", "paper_id", "doc_id",
                "file", "material_file", "material_path", "json_file", "path", "authors", "creators",
                "hash", "sha256", "source_hash", "license", "licence", "identifiers", "metadata",
            )
        )

    if isinstance(raw, list):
        for item in raw:
            if isinstance(item, dict):
                entries_raw.append((None, item))
    elif isinstance(raw, dict):
        list_key = None
        for candidate in ("papers", "sources", "documents", "corpus", "entries", "items", "materials", "files", "articles"):
            val = raw.get(candidate)
            if isinstance(val, list):
                list_key = candidate
                break
            if isinstance(val, dict):
                # e.g. {"corpus": {"paper_1": {...}, "paper_2": {...}}}
                nested_items = [(k, v) for k, v in val.items() if _is_paper_dict(v)]
                if nested_items:
                    entries_raw.extend(nested_items)
                    list_key = "__nested_dict__"
                    break
        if list_key and list_key != "__nested_dict__":
            for item in raw[list_key]:
                if isinstance(item, dict):
                    entries_raw.append((None, item))
        elif not list_key:
            # Dict keyed by source_id or role ('primary' / 'secondary') -> metadata dict
            for k, v in raw.items():
                if _is_paper_dict(v):
                    entries_raw.append((k, v))

    parsed: List[Dict[str, Any]] = []
    for idx, (key_hint, item) in enumerate(entries_raw):
        meta_sub = item.get("metadata") if isinstance(item.get("metadata"), dict) else {}
        ident_sub = item.get("identifiers") if isinstance(item.get("identifiers"), dict) else {}
        role_raw = str(item.get("role") or item.get("slot") or item.get("kind") or meta_sub.get("role") or "").lower()
        if not role_raw:
            if key_hint and key_hint.lower() in ("primary", "secondary"):
                role_raw = key_hint.lower()
            else:
                role_raw = "primary" if idx == 0 else ("secondary" if idx == 1 else f"paper_{idx + 1}")
        source_id = str(
            item.get("source_id")
            or item.get("id")
            or item.get("paper_id")
            or item.get("doc_id")
            or item.get("document_id")
            or meta_sub.get("source_id")
            or key_hint
            or role_raw
        ).strip()
        doi_val = item.get("doi") or item.get("DOI") or ident_sub.get("doi") or ident_sub.get("DOI") or meta_sub.get("doi")
        title_val = item.get("title") or item.get("paper_title") or item.get("article_title") or meta_sub.get("title")
        authors_raw = item.get("authors") or item.get("creators") or item.get("author_list") or meta_sub.get("authors")
        mat_file = (
            item.get("material_file")
            or item.get("material_path")
            or item.get("source_file")
            or item.get("file")
            or item.get("path")
            or item.get("relpath")
            or item.get("json_file")
            or item.get("json_path")
            or item.get("filename")
        )
        xml_file = (
            item.get("xml_file")
            or item.get("publisher_xml")
            or item.get("jats_xml")
            or item.get("jats_file")
            or item.get("xml_path")
        )
        parsed.append({
            "source_id": source_id,
            "role": role_raw,
            "doi": doi_val,
            "title": title_val,
            "authors": _normalize_authors(authors_raw),
            "year": item.get("year") or item.get("publication_year") or meta_sub.get("year"),
            "journal": item.get("journal") or item.get("venue") or item.get("publisher") or meta_sub.get("journal"),
            "license": item.get("license") or item.get("licence") or meta_sub.get("license"),
            "source_hash": item.get("sha256") or item.get("source_hash") or item.get("hash") or item.get("content_hash") or meta_sub.get("sha256"),
            "material_file": mat_file,
            "xml_file": xml_file,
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
        if not sid or not isinstance(obj, dict):
            return
        cur = embedded_meta.setdefault(sid, {})
        sources_to_check = [obj]
        for mk in ("metadata", "meta", "article_meta", "bibliographic", "header"):
            if isinstance(obj.get(mk), dict):
                sources_to_check.append(obj[mk])
        for src_obj in sources_to_check:
            idents = src_obj.get("identifiers") if isinstance(src_obj.get("identifiers"), dict) else {}
            for k_out, keys_in in [
                ("doi", ("doi", "DOI")),
                ("title", ("title", "paper_title", "article_title")),
                ("year", ("year", "publication_year")),
                ("journal", ("journal", "venue", "publisher")),
                ("license", ("license", "licence")),
            ]:
                if not cur.get(k_out):
                    for ki in keys_in:
                        if src_obj.get(ki):
                            cur[k_out] = src_obj[ki]
                            break
                        if k_out == "doi" and idents.get(ki):
                            cur[k_out] = idents[ki]
                            break
            if not cur.get("authors"):
                auth_raw = src_obj.get("authors") or src_obj.get("creators") or src_obj.get("author_list")
                if auth_raw:
                    cur["authors"] = _normalize_authors(auth_raw)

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
        eff_pid = str(pid or f"p-{idx + 1}").strip()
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
                add_para(sid_ctx, f"p-{i + 1}", item, sec_ctx, idx=i)
            elif isinstance(item, dict):
                # If item is actually a nested section dict inside body/sections list
                if any(isinstance(item.get(sk), list) for sk in ("paragraphs", "sections", "subsections", "blocks")) and not any(
                    isinstance(item.get(tk), str) for tk in ("text", "content", "raw_text", "paragraph")
                ):
                    walk_sections_list([item], sid_ctx, sec_ctx)
                    continue
                item_sid = (
                    item.get("source_id")
                    or item.get("source")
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
                    or f"p-{i + 1}"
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

    def walk_sections_list(sec_list: List[Any], sid_ctx: Optional[str], parent_sec: str = "") -> None:
        for s_idx, sec in enumerate(sec_list):
            if not isinstance(sec, dict):
                continue
            sec_sid = sec.get("source_id") or sec.get("source") or sec.get("paper_id") or sec.get("doc_id") or sid_ctx
            local_title = str(sec.get("title") or sec.get("heading") or sec.get("section_title") or sec.get("id") or f"Section {s_idx + 1}")
            full_title = f"{parent_sec} / {local_title}" if (parent_sec and local_title and parent_sec != local_title) else (local_title or parent_sec)
            had_children = False
            for pk in ("paragraphs", "blocks", "chunks", "items", "passages", "content"):
                if isinstance(sec.get(pk), list):
                    handle_para_list(sec[pk], str(sec_sid) if sec_sid else None, full_title)
                    had_children = True
            for subk in ("sections", "subsections"):
                if isinstance(sec.get(subk), list):
                    walk_sections_list(sec[subk], str(sec_sid) if sec_sid else None, full_title)
                    had_children = True
            if not had_children and isinstance(sec.get("text") or sec.get("content"), str):
                add_para(
                    sec_sid,
                    sec.get("paragraph_id") or sec.get("jats_id") or sec.get("id") or f"sec-{s_idx + 1}-p1",
                    sec.get("text") or sec.get("content"),
                    full_title,
                    extra=sec,
                    idx=s_idx,
                )

    def walk_doc(obj: Any, sid_hint: Optional[str]) -> None:
        if isinstance(obj, list):
            if obj and isinstance(obj[0], dict) and any(
                k in obj[0] for k in ("paragraphs", "sections", "blocks", "chunks", "body")
            ):
                for doc in obj:
                    if isinstance(doc, dict):
                        dsid = doc.get("source_id") or doc.get("source") or doc.get("paper_id") or doc.get("doc_id") or doc.get("id") or sid_hint
                        if dsid:
                            record_meta(str(dsid), doc)
                        walk_doc(doc, str(dsid) if dsid else sid_hint)
            else:
                handle_para_list(obj, sid_hint)
            return

        if not isinstance(obj, dict):
            return

        cur_sid = obj.get("source_id") or obj.get("source") or obj.get("paper_id") or obj.get("doc_id") or obj.get("document_id") or sid_hint
        if cur_sid:
            record_meta(str(cur_sid), obj)

        # Wrapper object (e.g., {"article": {...}} or {"document": {...}})
        for wrap_key in ("article", "document", "paper"):
            if isinstance(obj.get(wrap_key), dict):
                w = obj[wrap_key]
                wsid = w.get("source_id") or w.get("paper_id") or w.get("id") or cur_sid
                if wsid:
                    record_meta(str(wsid), w)
                walk_doc(w, str(wsid) if wsid else cur_sid)
                return

        # Nested documents/papers list
        for doc_list_key in ("documents", "papers", "sources", "articles", "corpus"):
            if isinstance(obj.get(doc_list_key), list):
                for doc in obj[doc_list_key]:
                    if isinstance(doc, dict):
                        dsid = doc.get("source_id") or doc.get("source") or doc.get("paper_id") or doc.get("doc_id") or doc.get("id") or cur_sid
                        if dsid:
                            record_meta(str(dsid), doc)
                        walk_doc(doc, str(dsid) if dsid else cur_sid)
                return
            if isinstance(obj.get(doc_list_key), dict):
                # e.g., {"papers": {"paper_alpha": {"paragraphs": [...]}, "paper_beta": {...}}}
                any_subdoc = False
                for k, v in obj[doc_list_key].items():
                    if isinstance(v, (dict, list)):
                        any_subdoc = True
                        if isinstance(v, dict):
                            record_meta(str(k), v)
                        walk_doc(v, str(k))
                if any_subdoc:
                    return

        # Direct paragraph containers (including body as list or dict!)
        found_container = False
        for pkey in ("paragraphs", "blocks", "chunks", "items", "records", "passages", "entries", "body"):
            val = obj.get(pkey)
            if isinstance(val, list):
                handle_para_list(val, str(cur_sid) if cur_sid else None)
                found_container = True
            elif isinstance(val, dict):
                if any(k in val for k in ("paragraphs", "sections", "blocks", "chunks")):
                    walk_doc(val, str(cur_sid) if cur_sid else None)
                else:
                    for idx, (pk, pv) in enumerate(val.items()):
                        if isinstance(pv, str):
                            add_para(str(cur_sid) if cur_sid else None, pk, pv, idx=idx)
                        elif isinstance(pv, dict):
                            add_para(
                                pv.get("source_id") or pv.get("source") or cur_sid,
                                pv.get("paragraph_id") or pv.get("jats_id") or pv.get("para_id") or pv.get("pid") or pk,
                                pv.get("text") or pv.get("content") or pv.get("body"),
                                str(pv.get("section") or pv.get("section_title") or ""),
                                extra=pv,
                                idx=idx,
                            )
                found_container = True

        # Sections container (supports nested subsections!)
        if isinstance(obj.get("sections"), list):
            walk_sections_list(obj["sections"], str(cur_sid) if cur_sid else None)
            found_container = True

        # Abstract if present (string, dict, or list of paragraphs) and not already inside paragraphs
        abs_val = obj.get("abstract")
        if isinstance(abs_val, str) and abs_val.strip():
            abs_text = normalize_whitespace(abs_val)
            already = any(abs_text[:80] in p["text"] for p in paragraphs if p["source_id"] == str(cur_sid or ""))
            if not already:
                add_para(str(cur_sid) if cur_sid else None, "abstract-p1", abs_text, "Abstract")
                found_container = True
        elif isinstance(abs_val, dict):
            atxt = abs_val.get("text") or abs_val.get("content")
            if isinstance(atxt, str) and atxt.strip():
                add_para(str(cur_sid) if cur_sid else None, abs_val.get("paragraph_id") or abs_val.get("id") or "abstract-p1", atxt, "Abstract", extra=abs_val)
                found_container = True
            elif isinstance(abs_val.get("paragraphs"), list):
                handle_para_list(abs_val["paragraphs"], str(cur_sid) if cur_sid else None, "Abstract")
                found_container = True
        elif isinstance(abs_val, list):
            handle_para_list(abs_val, str(cur_sid) if cur_sid else None, "Abstract")
            found_container = True

        # Fallback: top-level text/body string
        if not found_container and isinstance(obj.get("text") or obj.get("body"), str):
            raw_body = str(obj.get("text") or obj.get("body"))
            chunks = [c.strip() for c in re.split(r"\n\s*\n", raw_body) if c.strip()]
            for i, ch in enumerate(chunks):
                add_para(str(cur_sid) if cur_sid else None, f"p-{i + 1}", ch, idx=i)

    walk_doc(data, default_source_id)
    return paragraphs, embedded_meta


def _extract_paragraphs_from_pdf(pdf_path: Path, source_id: str) -> Tuple[List[Dict[str, Any]], List[str]]:
    """Fallback real PDF parser using pymupdf (fitz) or pypdf — sets real pdf_page numbers."""
    warnings: List[str] = []
    paragraphs: List[Dict[str, Any]] = []
    try:
        import fitz  # type: ignore

        doc = fitz.open(str(pdf_path))
        for page_num in range(len(doc)):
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
        return paragraphs, warnings
    except ImportError:
        pass
    except Exception as exc:
        warnings.append(f"pymupdf failed on {pdf_path.name}: {exc}")

    try:
        from pypdf import PdfReader  # type: ignore

        reader = PdfReader(str(pdf_path))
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
        return paragraphs, warnings
    except Exception as exc:
        warnings.append(f"PDF extraction failed on {pdf_path.name} (neither pymupdf nor pypdf succeeded): {exc}")
        return paragraphs, warnings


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
        "figures_extracted": [],
        "display_formulas_extracted": [],
        "xml_elements_by_key": {},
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
            "figure_count": len(xml_rep.get("figures", [])),
            "display_formula_count": len(xml_rep.get("display_formulas", [])),
            "error": xml_rep["error"],
        })
        if not xml_rep["parsed_ok"]:
            continue

        # Identify which paper this XML belongs to (explicit xml_file -> DOI -> role -> text-prefix overlap)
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
        if not target_sids:
            # Deterministic text-prefix overlap scoring across papers
            scores: Dict[str, int] = defaultdict(int)
            xml_prefixes = [
                normalize_for_quote_match(xe["plain_text"]).lower()[:48]
                for xe in xml_rep["paragraphs_ordered"]
                if len(normalize_for_quote_match(xe["plain_text"])) >= 24
            ][:20]
            for p in paragraphs:
                p_norm = normalize_for_quote_match(p["text"]).lower()
                for pref in xml_prefixes:
                    if pref in p_norm:
                        scores[p["source_id"]] += 1
            if scores:
                best_sid = max(scores.items(), key=lambda kv: kv[1])[0]
                if scores[best_sid] >= 1:
                    target_sids.append(best_sid)

        # Fill missing metadata on the matched paper ONLY (never cross-contaminate)
        if len(target_sids) == 1:
            t_paper = papers_by_id[target_sids[0]]
            t_paper["xml_file"] = xml_name
            for fld in ("doi", "title", "year", "journal"):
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
            if len(target_sids) == 1 and tbl.get("table_id"):
                tsid = target_sids[0]
                verification_summary["xml_elements_by_key"][f"{tsid}::{tbl['table_id']}"] = {
                    "source_id": tsid,
                    "paragraph_id": tbl["table_id"],
                    "section": tbl.get("label") or "Table",
                    "text": tbl.get("plain_text", ""),
                    "xml_plain_text": tbl.get("plain_text", ""),
                    "xml_marked_text": tbl.get("marked_text", ""),
                    "xml_verified": True,
                    "xml_file": xml_name,
                    "location_type": "xml_element_id",
                    "origin_file": xml_name,
                }

        for fig in xml_rep.get("figures", []):
            verification_summary["figures_extracted"].append({
                "xml_file": xml_name,
                "target_source_ids": target_sids,
                **fig,
            })
            if len(target_sids) == 1 and fig.get("fig_id"):
                tsid = target_sids[0]
                verification_summary["xml_elements_by_key"][f"{tsid}::{fig['fig_id']}"] = {
                    "source_id": tsid,
                    "paragraph_id": fig["fig_id"],
                    "section": fig.get("label") or "Figure Caption",
                    "text": fig.get("plain_text", ""),
                    "xml_plain_text": fig.get("plain_text", ""),
                    "xml_marked_text": fig.get("marked_text", ""),
                    "xml_verified": True,
                    "xml_file": xml_name,
                    "location_type": "xml_element_id",
                    "origin_file": xml_name,
                }

        for df in xml_rep.get("display_formulas", []):
            verification_summary["display_formulas_extracted"].append({
                "xml_file": xml_name,
                "target_source_ids": target_sids,
                **df,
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

    for sid, pinfo in papers_by_id.items():
        lines: List[str] = [
            f"# Paper Reading Pack: `{sid}`",
            "",
            f"- **Role**: `{pinfo.get('role', 'paper')}`",
            f"- **Title**: {pinfo.get('title') or '[UNREPORTED IN SOURCE]'}",
            f"- **DOI**: `{pinfo.get('doi') or 'UNREPORTED'}`",
            f"- **Authors**: {', '.join(pinfo.get('authors') or []) or '[UNREPORTED]'}",
            f"- **License**: `{pinfo.get('license') or 'UNREPORTED'}`",
            f"- **Source Hash**: `{pinfo.get('source_hash') or 'UNREPORTED'}`",
            f"- **Location Type**: `{pinfo.get('location_type', 'jats_paragraph_id')}` (`no_pdf_pages={no_pdf_pages}`)",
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

        out_path = reading_dir / f"{slugify(sid, 50)}.md"
        write_text_utf8(out_path, "\n".join(lines))
        written.append(str(out_path))

    return written


def _write_alignment_brief(
    work_dir: Path,
    papers_by_id: Dict[str, Dict[str, Any]],
    alignment_candidates: Dict[str, Any],
    xml_verification: Dict[str, Any],
    no_pdf_pages: bool,
) -> Path:
    """Emit a concise, executive /app/work/alignment_brief.md so the authoring agent spots every
    isolated metadata boundary, JATS XML formula correction, cross-paper merge candidate, and
    high-risk non-merge sample/condition pair immediately on Turn 2.
    """
    lines: List[str] = [
        "# Cross-Paper Alignment, XML Formula & Non-Merge Risk Brief",
        "",
        f"- **Independent Papers Detected**: `{len(papers_by_id)}` (`{', '.join(papers_by_id.keys())}`)",
        f"- **Location Anchoring**: `{'jats_paragraph_id (NO PDF PAGES — NEVER write page: 1)' if no_pdf_pages else 'pdf_page'}`",
        "",
        "## 1. Strictly Isolated Paper Metadata (Do NOT Mix Primary & Secondary!)",
        "",
        "| `source_id` | Role | DOI | Title | Authors | Paragraphs | XML File |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for sid, pinfo in papers_by_id.items():
        authors_s = ", ".join(pinfo.get("authors") or [])[:55] or "UNREPORTED"
        lines.append(
            f"| `{sid}` | `{pinfo.get('role')}` | `{pinfo.get('doi') or 'UNREPORTED'}` | "
            f"{(pinfo.get('title') or 'UNREPORTED')[:65]} | {authors_s} | `{pinfo.get('paragraph_count', 0)}` | `{pinfo.get('xml_file') or '-'}` |"
        )

    lines.extend(["", "## 2. JATS Publisher XML Formula / Subscript / Superscript Corrections", ""])
    f_paras = xml_verification.get("formula_enriched_paragraphs") or []
    if f_paras:
        lines.append("Verify every exponent, chemical formula, and inline equation below before recording `quantitative_value` or `conditions`:")
        lines.append("")
        for fp in f_paras[:15]:
            lines.append(f"- **`[{fp['source_id']} | {fp['paragraph_id']}]`**")
            lines.append(f"  - JSON (linearized): `{fp['json_linearized_excerpt'][:170]}`")
            lines.append(f"  - XML (verified): `{fp['xml_marked_excerpt'][:170]}`")
    else:
        lines.append("- No formula/subscript linearization differences detected (or no XML file provided).")

    tables_ext = xml_verification.get("tables_extracted") or []
    if tables_ext:
        lines.extend(["", "### Extracted XML Tables (Text-Verified, Accessible via `xml_element_id`)", ""])
        for tb in tables_ext[:8]:
            lines.append(f"- **`{tb.get('table_id')}`** ({tb.get('label') or 'Table'} in `{tb.get('xml_file')}`): {tb.get('caption') or tb.get('plain_text', '')[:120]}")
            for r in (tb.get("rows") or [])[:5]:
                lines.append(f"  - `| {' | '.join(r)} |`")

    figs_ext = xml_verification.get("figures_extracted") or []
    if figs_ext:
        lines.extend(["", "### Extracted XML Figure Captions (Text Caption ONLY — Image Pixels ABSENT)", ""])
        for fg in figs_ext[:8]:
            lines.append(f"- **`{fg.get('fig_id')}`** ({fg.get('label') or 'Figure'}): {fg.get('caption') or fg.get('plain_text', '')[:140]}")

    lines.extend(["", "## 3. Cross-Paper Acronym Expansions & Canonical Merge Candidates", ""])
    acrs = alignment_candidates.get("acronym_definitions") or []
    if acrs:
        lines.append("### Acronym Definitions Detected")
        for a in acrs[:20]:
            lines.append(f"- `[{a['source_id']} | {a['paragraph_id']}]`: **{a['acronym']}** = {a['full_name']}")
        lines.append("")

    shared = alignment_candidates.get("cross_paper_shared_terms") or []
    if shared:
        lines.append("### Top Shared Cross-Paper Terms (Inspect: Canonical Concept -> `merge_decisions` vs Physical Sample/Condition -> `non_merge_decisions`)")
        lines.append("")
        lines.append("| Canonical Key | Surface Forms | Papers | Sample Paragraphs | Quantitative Context |")
        lines.append("| --- | --- | --- | --- | --- |")
        for st in shared[:20]:
            pmap = "; ".join(f"{s}: {','.join(ps[:3])}" for s, ps in st.get("mentions_by_source", {}).items())
            qmap = "; ".join(f"{s}: {','.join(qs[:3])}" for s, qs in st.get("quantitative_context_by_source", {}).items() if qs) or "-"
            lines.append(f"| `{st['canonical_key']}` | {', '.join(st.get('surface_forms', [])[:4])} | `{', '.join(st['source_ids'])}` | {pmap} | {qmap} |")
    else:
        lines.append("- No automatic shared multi-paper terms detected; check domain synonyms manually.")

    lines.extend(["", "## 4. High-Risk NON-MERGE Candidates & Acronym Collisions (DO NOT Collapse!)", ""])
    collisions = alignment_candidates.get("acronym_collisions") or []
    if collisions:
        for col in collisions:
            lines.append(f"- **[ACRONYM COLLISION]** `{col['acronym']}` -> `{col['expansions_by_source']}` (`reason_code: homonym_or_acronym_collision`)")
    nm_risks = [r for r in (alignment_candidates.get("non_merge_risk_candidates") or []) if "canonical_key" in r]
    if nm_risks:
        for nr in nm_risks[:15]:
            lines.append(
                f"- **[SAMPLE/CONDITION RISK]** term=`{nr['canonical_key']}` ({', '.join(nr.get('surface_forms', [])[:3])}) "
                f"— quantitative contexts differ across papers: `{nr.get('quantitative_context_by_source')}`. Keep distinct paper instances separate and log `non_merge_decisions`!"
            )
    if not collisions and not nm_risks:
        lines.append("- Still inspect all shared `Material`, `Dataset_Cohort`, `Condition`, and parameterized `Method` terms across both papers and log explicit `non_merge_decisions` for distinct samples/conditions!")

    lines.extend([
        "",
        "## 5. Authoring Checklist for Maximum Precision & Recall",
        "",
        "1. Extract rich entities across ALL applicable controlled types (`Researcher`, `Material`, `Method`, `Task`, `Dataset_Cohort`, `Metric`, `Condition`, `Finding_Claim`) from **BOTH** papers (target 20–40 grounded nodes & 25–50 grounded edges when text supports it).",
        "2. Populate Biolink-style edge qualifiers (`conditions`, `quantitative_value`, `sample_size`, `statistical_significance`, `direction_or_aspect`, `temporal_or_scope_qualifier`) whenever explicitly stated in text.",
        "3. Build cleanly in paper-by-paper patches using `kg_workflow.py merge-patch`, then run `kg_workflow.py normalize-kg` before `audit --strict`.",
        "4. Record BOTH `merge_decisions` (canonical cross-paper concepts) AND `non_merge_decisions` (separate physical samples/cohorts/conditions/collisions), plus `conflicts_and_uncertainties` and `unreported_items`.",
    ])

    brief_path = work_dir / "alignment_brief.md"
    write_text_utf8(brief_path, "\n".join(lines) + "\n")
    return brief_path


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
            "location_type": "jats_paragraph_id" if no_pdf_pages else "pdf_page",
            "duplicate_format_files": [],
        }
        role_to_sid[role] = sid
        if entry.get("material_file"):
            file_to_sid[Path(str(entry["material_file"])).name.lower()] = sid

    # Ensure primary / secondary slots exist if primary-material.json / secondary-material.json exist without manifest
    if discovered.get("primary_material") and "primary" not in role_to_sid:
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
                "location_type": "jats_paragraph_id" if no_pdf_pages else "pdf_page",
                "duplicate_format_files": [],
            }
        role_to_sid["primary"] = sid
        file_to_sid[discovered["primary_material"]["name"].lower()] = sid

    if discovered.get("secondary_material") and "secondary" not in role_to_sid:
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
                "location_type": "jats_paragraph_id" if no_pdf_pages else "pdf_page",
                "duplicate_format_files": [],
            }
        role_to_sid["secondary"] = sid
        file_to_sid[discovered["secondary_material"]["name"].lower()] = sid

    # Strictly apply case.json root metadata ONLY to the primary paper (NEVER secondary!)
    primary_sid = role_to_sid.get("primary") or (next(iter(papers_by_id.keys())) if papers_by_id else None)
    if primary_sid and primary_sid in papers_by_id:
        pp = papers_by_id[primary_sid]
        for fld in ("doi", "title", "year", "journal", "license"):
            if not pp.get(fld) and primary_root_meta.get(fld):
                pp[fld] = primary_root_meta[fld]
        if not pp.get("authors") and primary_root_meta.get("authors"):
            pp["authors"] = _normalize_authors(primary_root_meta["authors"])

    # 2. Ingest paragraphs in deterministic priority order:
    #    primary-material.json -> secondary-material.json -> material.json -> fallback files
    all_paragraphs: List[Dict[str, Any]] = []
    seen_keys: Set[Tuple[str, str]] = set()
    text_sig_to_sid: Dict[Tuple[str, str], str] = {}  # (paragraph_id, text_hash) -> source_id
    ingested_file_paths: Set[str] = set()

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
                    # Try matching role hint
                    role_hint = str(p.get("role") or "").lower()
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
                    "xml_file": None,
                    "metadata_origin": p["origin_file"],
                    "location_type": p["location_type"],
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

    # 2c. Any additional manifest-referenced material files not yet ingested
    for entry in manifest_entries:
        mf = entry.get("material_file")
        if not mf:
            continue
        cand = Path(mf)
        if not cand.is_absolute():
            cand = input_dir / mf
        if cand.exists() and str(cand.resolve()) not in ingested_file_paths:
            ingested_file_paths.add(str(cand.resolve()))
            sid = entry["source_id"]
            if cand.suffix.lower() == ".json":
                try:
                    ps, em = _extract_paragraphs_from_json(read_json(cand), sid, cand.name)
                    merge_paragraphs(ps, em)
                except Exception as exc:
                    warnings.append(f"Failed to parse manifest file {cand.name}: {exc}")
            elif cand.suffix.lower() == ".pdf":
                ps, pw = _extract_paragraphs_from_pdf(cand, sid)
                warnings.extend(pw)
                merge_paragraphs(ps, {})
            elif cand.suffix.lower() in (".md", ".txt"):
                ps = _extract_paragraphs_from_text_file(cand, sid)
                merge_paragraphs(ps, {})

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

        if fpath.suffix.lower() == ".pdf":
            new_paras, pw = _extract_paragraphs_from_pdf(fpath, cand_sid)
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
            papers_by_id[duplicate_of]["duplicate_format_files"].append(fpath.name)
            warnings.append(
                f"Detected multi-format duplicate '{fpath.name}' matching existing paper '{duplicate_of}'; "
                f"NOT counted as an independent paper."
            )
            continue

        existing_paper_hashes[full_hash] = cand_sid
        if cand_doi:
            existing_paper_dois[cand_doi] = cand_sid
        merge_paragraphs(new_paras, em)

    # 3. Parse JATS XML files (secondary-publisher.xml, etc.) and cross-check linearized text
    xml_reports: List[Dict[str, Any]] = []
    for xinfo in discovered.get("publisher_xml_files", []):
        xpath = Path(xinfo["path"])
        xml_reports.append(parse_jats_xml(xpath))

    xml_verification = _attach_jats_xml_verification(all_paragraphs, xml_reports, papers_by_id)
    write_json(work_dir / "jats_xml_verification.json", xml_verification)

    # Finalize per-paper paragraph counts & content hashes
    para_count_by_sid: Dict[str, int] = defaultdict(int)
    for p in all_paragraphs:
        para_count_by_sid[p["source_id"]] += 1

    for sid, pinfo in papers_by_id.items():
        pinfo["paragraph_count"] = para_count_by_sid[sid]
        if not pinfo.get("source_hash"):
            joined = " ".join(p["text"] for p in all_paragraphs if p["source_id"] == sid)
            pinfo["source_hash"] = sha256_text(joined)

    # 4. Build cross-paper alignment & non-merge risk hints + executive Markdown brief
    alignment_candidates = _extract_alignment_candidates(all_paragraphs, papers_by_id)
    write_json(work_dir / "alignment_candidates.json", alignment_candidates)
    alignment_brief_path = _write_alignment_brief(
        work_dir, papers_by_id, alignment_candidates, xml_verification, no_pdf_pages
    )

    # 5. Write per-paper reading packs
    reading_files = _write_reading_packs(work_dir, papers_by_id, all_paragraphs, no_pdf_pages)

    # 6. Build corpus_index.json keyed for O(1) audit lookups (including XML table/figure element IDs!)
    paragraphs_by_key: Dict[str, Dict[str, Any]] = {}
    for p in all_paragraphs:
        key = f"{p['source_id']}::{p['paragraph_id']}"
        paragraphs_by_key[key] = p
    for xkey, xelem in (xml_verification.get("xml_elements_by_key") or {}).items():
        if xkey not in paragraphs_by_key:
            paragraphs_by_key[xkey] = xelem

    corpus_index: Dict[str, Any] = {
        "schema_version": "2.0.0",
        "ingested_at_utc": utc_now_iso(),
        "case_id": bootstrap.get("case_id"),
        "bundle_mode": bootstrap.get("bundle_mode"),
        "no_pdf_pages": no_pdf_pages,
        "default_location_type": bootstrap.get("default_location_type"),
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
            "figures_extracted_count": len(xml_verification.get("figures_extracted", [])),
            "display_formulas_extracted_count": len(xml_verification.get("display_formulas_extracted", [])),
        },
        "reading_pack_files": reading_files,
        "alignment_brief_file": str(alignment_brief_path),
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
