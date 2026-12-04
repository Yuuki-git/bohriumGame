#!/usr/bin/env python3
"""Multi-format bibliographic parser, explainable deduplication engine, and metadata auditor."""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse
import csv
import datetime
import io
import json
import re
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

from common import (
    PLACEHOLDER_PATTERNS,
    author_overlap_score,
    author_surname_set,
    extract_doi_year,
    extract_pdf_text,
    extract_year,
    has_cjk,
    is_chinese_record,
    PUBLICATION_YEAR_PATTERN,
    is_arxiv_eprint,
    is_preprint_doi,
    is_preprint_record,
    make_clean_citekey,
    normalize_arxiv,
    normalize_doi,
    normalize_pages,
    normalize_pmid,
    normalize_ref_type,
    normalize_title,
    normalize_whitespace,
    parse_authors_list,
    read_json,
    read_text,
    strip_latex_braces,
    surname_to_latin_key,
    title_similarity,
    utc_now_iso,
    validate_arxiv_consistency,
    validate_doi_syntax,
    validate_pages,
    write_json_atomic,
)


# ---------------------------------------------------------------------------
# Multi-format native parsers (pure Python stdlib, zero external bib packages)
# ---------------------------------------------------------------------------

def _make_empty_raw(source_file: str, source_format: str, original_key: str = "") -> Dict[str, Any]:
    return {
        "raw_id": "",
        "source_file": source_file,
        "source_format": source_format,
        "original_key": original_key,
        "raw_type": "",
        "ref_type": "other",
        "title": "",
        "alt_title": "",
        "authors": [],
        "authors_raw": "",
        "venue": "",
        "alt_venue": "",
        "year": None,
        "volume": "",
        "issue": "",
        "pages": "",
        "publisher": "",
        "place": "",
        "doi": "",
        "doi_raw": "",
        "arxiv_id": "",
        "pmid": "",
        "url": "",
        "isbn": "",
        "issn": "",
        "abstract": "",
        "keywords": [],
        "note": "",
        "language": "",
        "raw_fields": {},
    }


def _finalize_raw_record(rec: Dict[str, Any]) -> Dict[str, Any]:
    rec["title"] = strip_latex_braces(rec.get("title") or "")
    rec["alt_title"] = strip_latex_braces(rec.get("alt_title") or "")
    rec["venue"] = strip_latex_braces(rec.get("venue") or "")
    rec["alt_venue"] = strip_latex_braces(rec.get("alt_venue") or "")
    rec["publisher"] = strip_latex_braces(rec.get("publisher") or "")
    rec["place"] = strip_latex_braces(rec.get("place") or "")
    rec["abstract"] = strip_latex_braces(rec.get("abstract") or "")
    rec["note"] = strip_latex_braces(rec.get("note") or "")
    rec["volume"] = strip_latex_braces(str(rec.get("volume") or "")).strip()
    rec["issue"] = strip_latex_braces(str(rec.get("issue") or "")).strip()
    rec["pages"] = normalize_pages(rec.get("pages") or "")

    # Extract embedded alt title from note if absent
    if not rec["alt_title"] and rec["note"]:
        m = re.search(r"(?:English\s+title|Translated\s+title|Title\s*\(EN\)|中文题名|英文题名)\s*[:：]\s*([^;\n]+)", rec["note"], re.I)
        if m:
            rec["alt_title"] = normalize_whitespace(m.group(1))

    # Normalize DOI / arXiv / PMID
    rec["doi_raw"] = str(rec.get("doi_raw") or rec.get("doi") or "").strip()
    rec["doi"] = normalize_doi(rec["doi_raw"])

    arxiv_candidates = [
        rec.get("arxiv_id") or "",
        rec["doi_raw"],
        rec.get("url") or "",
        rec["venue"],
        rec["note"],
    ]
    if not rec.get("arxiv_id"):
        for cand in arxiv_candidates:
            if cand and ("arxiv" in cand.lower() or re.match(r"^\d{4}\.\d{4,5}(?:v\d+)?$", cand.strip())):
                aid = normalize_arxiv(cand)
                if aid:
                    rec["arxiv_id"] = aid
                    break
    else:
        rec["arxiv_id"] = normalize_arxiv(rec["arxiv_id"])

    rec["pmid"] = normalize_pmid(rec.get("pmid") or "")
    if not isinstance(rec.get("year"), int):
        rec["year"] = extract_year(rec.get("year"))

    if not rec.get("authors") and rec.get("authors_raw"):
        rec["authors"] = parse_authors_list(rec["authors_raw"])

    rec["ref_type"] = normalize_ref_type(
        rec.get("raw_type") or "",
        venue=rec["venue"],
        doi=rec["doi"],
        url=rec.get("url") or "",
        arxiv_id=rec["arxiv_id"],
    )
    rec["is_preprint"] = is_preprint_record(rec)
    if not rec.get("language"):
        rec["language"] = "zh" if is_chinese_record(rec) else "en"
    else:
        lang_l = rec["language"].lower()
        if any(k in lang_l for k in ("zh", "cn", "chi", "中", "汉")):
            rec["language"] = "zh"
        elif any(k in lang_l for k in ("en", "英")):
            rec["language"] = "en"

    return rec


def _read_bibtex_value(text: str, pos: int, macros: Dict[str, str]) -> Tuple[str, int]:
    """Read a BibTeX field value supporting {braces}, "quotes", bare tokens, and # concatenation."""
    n = len(text)
    parts: List[str] = []

    while pos < n:
        while pos < n and text[pos] in " \t\r\n":
            pos += 1
        if pos >= n:
            break
        ch = text[pos]
        if ch == "{":
            depth = 1
            pos += 1
            start = pos
            while pos < n and depth > 0:
                if text[pos] == "{" and (pos == 0 or text[pos - 1] != "\\"):
                    depth += 1
                elif text[pos] == "}" and (pos == 0 or text[pos - 1] != "\\"):
                    depth -= 1
                pos += 1
            parts.append(text[start : pos - 1])
        elif ch == '"':
            depth = 0
            pos += 1
            start = pos
            while pos < n:
                c = text[pos]
                if c == "{" and (pos == 0 or text[pos - 1] != "\\"):
                    depth += 1
                elif c == "}" and (pos == 0 or text[pos - 1] != "\\"):
                    depth = max(0, depth - 1)
                elif c == '"' and depth == 0 and (pos == 0 or text[pos - 1] != "\\"):
                    break
                pos += 1
            parts.append(text[start:pos])
            if pos < n and text[pos] == '"':
                pos += 1
        else:
            start = pos
            while pos < n and text[pos] not in ",} \t\r\n#":
                pos += 1
            tok = text[start:pos].strip()
            parts.append(macros.get(tok.lower(), tok))

        while pos < n and text[pos] in " \t\r\n":
            pos += 1
        if pos < n and text[pos] == "#":
            pos += 1
            continue
        break

    return "".join(parts), pos


def parse_bibtex(text: str, source_file: str) -> List[Dict[str, Any]]:
    records: List[Dict[str, Any]] = []
    macros: Dict[str, str] = {
        "jan": "January", "feb": "February", "mar": "March", "apr": "April",
        "may": "May", "jun": "June", "jul": "July", "aug": "August",
        "sep": "September", "oct": "October", "nov": "November", "dec": "December",
    }
    n = len(text)
    pos = 0

    while pos < n:
        at_idx = text.find("@", pos)
        if at_idx == -1:
            break
        pos = at_idx + 1
        # Read entry type
        m_type = re.match(r"\s*([A-Za-z]+)\s*([{(])", text[pos:])
        if not m_type:
            continue
        entry_type = m_type.group(1).lower()
        open_delim = m_type.group(2)
        close_delim = "}" if open_delim == "{" else ")"
        pos += m_type.end()

        # Find matching end of entry to bound scanning safely
        depth = 1
        body_start = pos
        scan = pos
        in_quote = False
        while scan < n and depth > 0:
            c = text[scan]
            if c == '"' and depth == 1 and (scan == 0 or text[scan - 1] != "\\"):
                in_quote = not in_quote
            elif not in_quote:
                if c == open_delim:
                    depth += 1
                elif c == close_delim:
                    depth -= 1
            scan += 1
        entry_body = text[body_start : scan - 1]
        pos = scan

        if entry_type in ("comment", "preamble"):
            continue
        if entry_type == "string":
            m_str = re.match(r"\s*([A-Za-z0-9_\-]+)\s*=\s*", entry_body)
            if m_str:
                val, _ = _read_bibtex_value(entry_body, m_str.end(), macros)
                macros[m_str.group(1).lower()] = val
            continue

        # Read citation key up to first comma
        comma_idx = entry_body.find(",")
        if comma_idx == -1:
            continue
        citekey = entry_body[:comma_idx].strip()
        fpos = comma_idx + 1
        fields: Dict[str, str] = {}
        blen = len(entry_body)

        while fpos < blen:
            while fpos < blen and entry_body[fpos] in " \t\r\n,":
                fpos += 1
            if fpos >= blen:
                break
            m_key = re.match(r"([A-Za-z0-9_\-]+)\s*=\s*", entry_body[fpos:])
            if not m_key:
                # Skip to next comma
                nxt = entry_body.find(",", fpos)
                if nxt == -1:
                    break
                fpos = nxt + 1
                continue
            fkey = m_key.group(1).lower()
            fpos += m_key.end()
            fval, fpos = _read_bibtex_value(entry_body, fpos, macros)
            fields[fkey] = normalize_whitespace(fval)

        rec = _make_empty_raw(source_file, "bibtex", original_key=citekey)
        rec["raw_type"] = entry_type
        rec["title"] = fields.get("title", "")
        rec["alt_title"] = (
            fields.get("alt_title")
            or fields.get("title_en")
            or fields.get("title_zh")
            or fields.get("title_cn")
            or fields.get("translated_title")
            or fields.get("origtitle")
            or ""
        )
        rec["authors_raw"] = fields.get("author") or fields.get("editor") or ""
        rec["authors"] = parse_authors_list(rec["authors_raw"])
        rec["venue"] = (
            fields.get("journal")
            or fields.get("journaltitle")
            or fields.get("booktitle")
            or fields.get("school")
            or fields.get("institution")
            or fields.get("howpublished")
            or ""
        )
        rec["year"] = extract_year(fields.get("year") or fields.get("date"))
        rec["volume"] = fields.get("volume", "")
        rec["issue"] = fields.get("number") or fields.get("issue") or ""
        rec["pages"] = fields.get("pages", "")
        rec["publisher"] = fields.get("publisher") or fields.get("school") or fields.get("institution") or ""
        rec["place"] = fields.get("address") or fields.get("location") or ""
        rec["doi_raw"] = fields.get("doi", "")
        rec["arxiv_id"] = fields.get("arxiv") or ""
        eprint = fields.get("eprint", "")
        if eprint and (fields.get("archiveprefix", "").casefold() == "arxiv" or is_arxiv_eprint(eprint)):
            rec["arxiv_id"] = eprint
        rec["pmid"] = fields.get("pmid", "")
        rec["url"] = re.sub(r"\\([%&#_])", r"\1", fields.get("url", ""))
        rec["isbn"] = fields.get("isbn", "")
        rec["issn"] = fields.get("issn", "")
        rec["abstract"] = fields.get("abstract", "")
        rec["note"] = fields.get("note") or fields.get("annote") or ""
        rec["language"] = fields.get("language") or fields.get("langid") or ""
        if fields.get("keywords"):
            rec["keywords"] = [k.strip() for k in re.split(r"[,;，；]+", fields["keywords"]) if k.strip()]
        rec["raw_fields"] = fields
        records.append(_finalize_raw_record(rec))

    return records


def parse_ris(text: str, source_file: str) -> List[Dict[str, Any]]:
    records: List[Dict[str, Any]] = []
    current: Optional[Dict[str, Any]] = None
    authors: List[str] = []
    keywords: List[str] = []
    sp = ""
    ep = ""
    last_tag = ""

    def flush() -> None:
        nonlocal current, authors, keywords, sp, ep
        if current is None:
            return
        if sp and ep and sp != ep:
            current["pages"] = f"{sp}-{ep}"
        elif sp and not current.get("pages"):
            current["pages"] = sp
        current["authors_raw"] = "; ".join(authors)
        current["authors"] = parse_authors_list(authors)
        current["keywords"] = keywords
        if current["title"] or current["authors"] or current["doi_raw"]:
            records.append(_finalize_raw_record(current))
        current = None
        authors = []
        keywords = []
        sp = ""
        ep = ""

    for line in text.splitlines():
        m = re.match(r"^([A-Z0-9]{2})\s{1,2}-\s?(.*)$", line)
        if m:
            tag, val = m.group(1), m.group(2).strip()
            last_tag = tag
            if tag == "TY":
                flush()
                current = _make_empty_raw(source_file, "ris")
                current["raw_type"] = val
                continue
            if tag == "ER":
                flush()
                continue
            if current is None:
                current = _make_empty_raw(source_file, "ris")
            current["raw_fields"].setdefault(tag, [])
            current["raw_fields"][tag].append(val)

            if tag in ("TI", "T1"):
                if not current["title"]:
                    current["title"] = val
            elif tag in ("TT", "ST"):
                if not current["alt_title"]:
                    current["alt_title"] = val
            elif tag in ("AU", "A1", "A2"):
                if val:
                    authors.append(val)
            elif tag in ("JO", "JF", "JA", "T2", "BT"):
                if not current["venue"] or tag in ("JF", "JO"):
                    current["venue"] = val
            elif tag in ("PY", "Y1", "DA"):
                if current["year"] is None:
                    current["year"] = extract_year(val)
            elif tag == "VL":
                current["volume"] = val
            elif tag == "IS":
                current["issue"] = val
            elif tag == "SP":
                sp = val
            elif tag == "EP":
                ep = val
            elif tag == "DO":
                current["doi_raw"] = val
            elif tag in ("UR", "L1", "L2"):
                if not current["url"]:
                    current["url"] = val
            elif tag in ("AB", "N2"):
                current["abstract"] = (current["abstract"] + " " + val).strip()
            elif tag == "N1":
                current["note"] = (current["note"] + " " + val).strip()
            elif tag == "PB":
                current["publisher"] = val
            elif tag == "CY":
                current["place"] = val
            elif tag == "LA":
                current["language"] = val
            elif tag in ("ID", "AN"):
                if not current["original_key"]:
                    current["original_key"] = val
            elif tag == "KW":
                keywords.append(val)
            elif tag == "SN":
                if len(re.sub(r"[^0-9X]", "", val.upper())) >= 10:
                    current["isbn"] = val
                else:
                    current["issn"] = val
        elif current is not None and line.strip() and last_tag in ("AB", "N2", "TI", "T1", "N1"):
            cont = line.strip()
            if last_tag in ("AB", "N2"):
                current["abstract"] = (current["abstract"] + " " + cont).strip()
            elif last_tag in ("TI", "T1"):
                current["title"] = (current["title"] + " " + cont).strip()
            elif last_tag == "N1":
                current["note"] = (current["note"] + " " + cont).strip()

    flush()
    return records


def parse_enw(text: str, source_file: str) -> List[Dict[str, Any]]:
    records: List[Dict[str, Any]] = []
    current: Optional[Dict[str, Any]] = None
    authors: List[str] = []
    keywords: List[str] = []
    last_tag = ""

    def flush() -> None:
        nonlocal current, authors, keywords
        if current is None:
            return
        current["authors_raw"] = "; ".join(authors)
        current["authors"] = parse_authors_list(authors)
        current["keywords"] = keywords
        if current["title"] or current["authors"] or current["doi_raw"]:
            records.append(_finalize_raw_record(current))
        current = None
        authors = []
        keywords = []

    for line in text.splitlines():
        if not line.strip():
            flush()
            last_tag = ""
            continue
        m = re.match(r"^%([0A-Za-z!@+])\s+(.*)$", line)
        if m:
            tag, val = m.group(1), m.group(2).strip()
            last_tag = tag
            if tag == "0":
                flush()
                current = _make_empty_raw(source_file, "enw")
                current["raw_type"] = val
                continue
            if current is None:
                current = _make_empty_raw(source_file, "enw")
            current["raw_fields"].setdefault(tag, []).append(val)

            if tag == "T":
                current["title"] = val
            elif tag in ("!", "Q"):
                if not current["alt_title"]:
                    current["alt_title"] = val
            elif tag == "A":
                authors.append(val)
            elif tag in ("J", "B"):
                if not current["venue"]:
                    current["venue"] = val
            elif tag == "D":
                current["year"] = extract_year(val)
            elif tag == "V":
                current["volume"] = val
            elif tag == "N":
                current["issue"] = val
            elif tag == "P":
                current["pages"] = val
            elif tag == "R":
                current["doi_raw"] = val
            elif tag == "U":
                current["url"] = val
            elif tag == "X":
                current["abstract"] = (current["abstract"] + " " + val).strip()
            elif tag == "Z":
                current["note"] = (current["note"] + " " + val).strip()
            elif tag == "I":
                current["publisher"] = val
            elif tag == "C":
                current["place"] = val
            elif tag == "G":
                current["language"] = val
            elif tag in ("F", "M"):
                if not current["original_key"]:
                    current["original_key"] = val
            elif tag == "K":
                keywords.extend([k.strip() for k in re.split(r"[,;，；]+", val) if k.strip()])
            elif tag == "@":
                current["issn"] = val
        elif current is not None and last_tag in ("X", "T", "Z"):
            cont = line.strip()
            if last_tag == "X":
                current["abstract"] = (current["abstract"] + " " + cont).strip()
            elif last_tag == "T":
                current["title"] = (current["title"] + " " + cont).strip()
            elif last_tag == "Z":
                current["note"] = (current["note"] + " " + cont).strip()

    flush()
    return records


def parse_cnki_refworks(text: str, source_file: str) -> List[Dict[str, Any]]:
    records: List[Dict[str, Any]] = []
    current: Optional[Dict[str, Any]] = None
    authors: List[str] = []
    keywords: List[str] = []

    def flush() -> None:
        nonlocal current, authors, keywords
        if current is None:
            return
        current["authors_raw"] = "; ".join(authors)
        current["authors"] = parse_authors_list("; ".join(authors))
        current["keywords"] = keywords
        if current["title"] or current["authors"] or current["doi_raw"]:
            records.append(_finalize_raw_record(current))
        current = None
        authors = []
        keywords = []

    for line in text.splitlines():
        s = line.strip()
        if not s:
            flush()
            continue
        m = re.match(r"^([A-Z][A-Z0-9])\s+(.*)$", s)
        if not m:
            continue
        tag, val = m.group(1), m.group(2).strip()
        if tag == "RT":
            flush()
            current = _make_empty_raw(source_file, "cnki_refworks")
            current["raw_type"] = val
            continue
        if current is None:
            current = _make_empty_raw(source_file, "cnki_refworks")
        current["raw_fields"].setdefault(tag, []).append(val)

        if tag == "T1":
            current["title"] = val
        elif tag in ("T2", "TT", "ET"):
            if not current["alt_title"]:
                current["alt_title"] = val
        elif tag == "A1":
            authors.extend([a.strip() for a in re.split(r"[;；]+", val) if a.strip()])
        elif tag in ("JF", "JO"):
            current["venue"] = val
        elif tag == "YR":
            current["year"] = extract_year(val)
        elif tag == "VO":
            current["volume"] = val
        elif tag == "IS":
            current["issue"] = val
        elif tag == "OP":
            current["pages"] = val
        elif tag == "DO":
            current["doi_raw"] = val
        elif tag == "AB":
            current["abstract"] = (current["abstract"] + " " + val).strip()
        elif tag == "K1":
            keywords.extend([k.strip() for k in re.split(r"[;；,，]+", val) if k.strip()])
        elif tag == "LA":
            current["language"] = val.strip(";")
        elif tag == "LK":
            current["url"] = val
        elif tag == "PB":
            current["publisher"] = val
        elif tag == "NO":
            current["note"] = (current["note"] + " " + val).strip()
        elif tag == "ID":
            current["original_key"] = val

    flush()
    return records


def parse_cnki_estudy(text: str, source_file: str) -> List[Dict[str, Any]]:
    records: List[Dict[str, Any]] = []
    current: Optional[Dict[str, Any]] = None

    def flush() -> None:
        nonlocal current
        if current is None:
            return
        if current["title"] or current["authors"] or current["doi_raw"]:
            records.append(_finalize_raw_record(current))
        current = None

    for line in text.splitlines():
        s = line.strip()
        if not s:
            flush()
            continue
        m = re.match(r"^([A-Za-z\-一-龥]+)\s*[:：]\s*(.*)$", s)
        if not m:
            continue
        key, val = m.group(1).strip(), m.group(2).strip()
        kl = key.lower()
        if "srcdatabase" in kl or "来源库" in key:
            flush()
            current = _make_empty_raw(source_file, "cnki_estudy")
            current["raw_type"] = val
            continue
        if current is None:
            current = _make_empty_raw(source_file, "cnki_estudy")
        current["raw_fields"][key] = val
        if "title" in kl or "题名" in key:
            if "en" in kl or "英文" in key:
                current["alt_title"] = val
            else:
                current["title"] = val
        elif "author" in kl or "作者" in key:
            current["authors_raw"] = val
            current["authors"] = parse_authors_list(val)
        elif "source" in kl or "文献来源" in key or "期刊" in key:
            current["venue"] = val
        elif "pubtime" in kl or "发表时间" in key or "year" in kl:
            current["year"] = extract_year(val)
        elif "volume" in kl or "卷" in key:
            current["volume"] = val
        elif "period" in kl or "issue" in kl or "期" in key:
            current["issue"] = val
        elif "page" in kl or "页" in key:
            current["pages"] = val
        elif "doi" in kl:
            current["doi_raw"] = val
        elif "summary" in kl or "abstract" in kl or "摘要" in key:
            current["abstract"] = val
        elif "keyword" in kl or "关键词" in key:
            current["keywords"] = [k.strip() for k in re.split(r"[;；,，]+", val) if k.strip()]

    flush()
    return records


def parse_cnki_xml(text: str, source_file: str) -> List[Dict[str, Any]]:
    records: List[Dict[str, Any]] = []
    try:
        root = ET.fromstring(text)
    except ET.ParseError:
        return records

    for bib in root.findall(".//Bibliography"):
        rec = _make_empty_raw(source_file, "cnki_xml")
        rec["raw_type"] = (bib.findtext("Type") or "").strip()
        titles = bib.findall(".//Title")
        for t in titles:
            lang = (t.attrib.get("Lang") or "").lower()
            txt = (t.text or "").strip()
            if not txt:
                continue
            if not rec["title"]:
                rec["title"] = txt
            elif lang in ("en", "eng") or not rec["alt_title"]:
                rec["alt_title"] = txt
        authors_els = [el.text.strip() for el in bib.findall(".//Author/Info/FullName") if el.text and el.text.strip()]
        if not authors_els:
            authors_els = [el.text.strip() for el in bib.findall(".//Author") if el.text and el.text.strip()]
        rec["authors_raw"] = "; ".join(authors_els)
        rec["authors"] = parse_authors_list(authors_els)
        rec["venue"] = (bib.findtext(".//Media") or bib.findtext(".//PrimaryTitle") or "").strip()
        rec["year"] = extract_year(bib.findtext("Year"))
        rec["volume"] = (bib.findtext("Volume") or "").strip()
        rec["issue"] = (bib.findtext("Issue") or "").strip()
        rec["pages"] = (bib.findtext("Pages") or "").strip()
        rec["doi_raw"] = (bib.findtext("DOI") or "").strip()
        rec["abstract"] = (bib.findtext(".//Abstract") or "").strip()
        if rec["title"] or rec["authors"]:
            records.append(_finalize_raw_record(rec))
    return records


def parse_csl_json(text: str, source_file: str) -> List[Dict[str, Any]]:
    records: List[Dict[str, Any]] = []
    data = json.loads(text)
    if isinstance(data, dict):
        items = data.get("items") or data.get("references") or data.get("records") or data.get("entries") or []
    elif isinstance(data, list):
        items = data
    else:
        items = []

    for item in items:
        if not isinstance(item, dict):
            continue
        rec = _make_empty_raw(source_file, "csl_json", original_key=str(item.get("id") or item.get("key") or ""))
        rec["raw_type"] = str(item.get("type") or "")
        rec["title"] = str(item.get("title") or "")
        rec["alt_title"] = str(
            item.get("alt_title")
            or item.get("translated-title")
            or item.get("title_en")
            or item.get("title_zh")
            or ""
        )
        raw_authors = item.get("author") or item.get("authors") or []
        rec["authors"] = parse_authors_list(raw_authors)
        rec["authors_raw"] = "; ".join(a["full"] for a in rec["authors"])
        rec["venue"] = str(item.get("container-title") or item.get("journal") or item.get("venue") or "")
        issued = item.get("issued")
        if isinstance(issued, dict):
            dp = issued.get("date-parts")
            if isinstance(dp, list) and dp and isinstance(dp[0], list) and dp[0]:
                rec["year"] = extract_year(dp[0][0])
            else:
                rec["year"] = extract_year(issued.get("raw") or issued.get("literal"))
        else:
            rec["year"] = extract_year(item.get("year"))
        rec["volume"] = str(item.get("volume") or "")
        rec["issue"] = str(item.get("issue") or item.get("number") or "")
        rec["pages"] = str(item.get("page") or item.get("pages") or "")
        rec["publisher"] = str(item.get("publisher") or "")
        rec["place"] = str(item.get("publisher-place") or "")
        rec["doi_raw"] = str(item.get("DOI") or item.get("doi") or "")
        rec["arxiv_id"] = str(item.get("arxiv") or item.get("arxiv_id") or "")
        rec["pmid"] = str(item.get("PMID") or item.get("pmid") or "")
        rec["url"] = str(item.get("URL") or item.get("url") or "")
        rec["abstract"] = str(item.get("abstract") or "")
        rec["note"] = str(item.get("note") or "")
        rec["language"] = str(item.get("language") or "")
        rec["raw_fields"] = item
        records.append(_finalize_raw_record(rec))
    return records


def parse_csv_bib(text: str, source_file: str, delimiter: str = ",") -> List[Dict[str, Any]]:
    records: List[Dict[str, Any]] = []
    reader = csv.DictReader(io.StringIO(text), delimiter=delimiter)
    for idx, row in enumerate(reader, 1):
        low = {(k or "").strip().lower(): (v or "").strip() for k, v in row.items()}

        def get_any(*keys: str) -> str:
            for k in keys:
                if low.get(k):
                    return low[k]
            return ""

        rec = _make_empty_raw(
            source_file,
            "csv" if delimiter == "," else "tsv",
            original_key=get_any("key", "citekey", "id", "编号") or f"csv_{idx}",
        )
        rec["raw_type"] = get_any("type", "entry_type", "ref_type", "文献类型")
        rec["title"] = get_any("title", "标题", "题名")
        rec["alt_title"] = get_any("alt_title", "title_en", "title_zh", "译题", "英文题名")
        rec["authors_raw"] = get_any("authors", "author", "作者")
        rec["authors"] = parse_authors_list(rec["authors_raw"])
        rec["venue"] = get_any("venue", "journal", "booktitle", "source", "期刊", "来源")
        rec["year"] = extract_year(get_any("year", "pub_year", "年份", "出版年"))
        rec["volume"] = get_any("volume", "vol", "卷")
        rec["issue"] = get_any("issue", "number", "no", "期")
        rec["pages"] = get_any("pages", "page", "页码")
        rec["publisher"] = get_any("publisher", "出版社")
        rec["place"] = get_any("place", "address", "出版地")
        rec["doi_raw"] = get_any("doi")
        rec["arxiv_id"] = get_any("arxiv", "arxiv_id", "eprint")
        rec["pmid"] = get_any("pmid")
        rec["url"] = get_any("url", "link")
        rec["abstract"] = get_any("abstract", "summary", "摘要")
        rec["note"] = get_any("note", "notes", "备注")
        rec["language"] = get_any("language", "lang", "语言")
        rec["raw_fields"] = low
        if rec["title"] or rec["authors"] or rec["doi_raw"]:
            records.append(_finalize_raw_record(rec))
    return records


def parse_nbib(text: str, source_file: str) -> List[Dict[str, Any]]:
    """Parse PubMed MEDLINE / .nbib tagged bibliographic format with 6-space multi-line continuations."""
    records: List[Dict[str, Any]] = []
    current: Optional[Dict[str, Any]] = None
    fau_list: List[str] = []
    au_list: List[str] = []
    keywords: List[str] = []
    pt_types: List[str] = []
    jt_val = ""
    ta_val = ""
    last_tag = ""

    def flush() -> None:
        nonlocal current, fau_list, au_list, keywords, pt_types, jt_val, ta_val, last_tag
        if current is None:
            return
        chosen_authors = fau_list if fau_list else au_list
        current["authors_raw"] = "; ".join(chosen_authors)
        current["authors"] = parse_authors_list(chosen_authors)
        current["venue"] = jt_val or ta_val or current.get("venue") or ""
        current["keywords"] = keywords
        if not current.get("raw_type") and pt_types:
            pt_joined = " ".join(pt_types).lower()
            if "conference" in pt_joined or "congress" in pt_joined:
                current["raw_type"] = "conference_paper"
            elif "preprint" in pt_joined:
                current["raw_type"] = "preprint"
            else:
                current["raw_type"] = "journal_article"
        elif not current.get("raw_type"):
            current["raw_type"] = "journal_article"
        if current["title"] or current["authors"] or current["doi_raw"] or current["pmid"]:
            records.append(_finalize_raw_record(current))
        current = None
        fau_list = []
        au_list = []
        keywords = []
        pt_types = []
        jt_val = ""
        ta_val = ""
        last_tag = ""

    for line in text.splitlines():
        if not line.strip():
            flush()
            continue
        m = re.match(r"^([A-Z]{2,4})\s*-\s+(.*)$", line)
        if m:
            tag, val = m.group(1), m.group(2).strip()
            last_tag = tag
            if tag == "PMID":
                flush()
                current = _make_empty_raw(source_file, "nbib", original_key=f"PMID:{val}")
                current["pmid"] = val
                current["raw_fields"].setdefault("PMID", []).append(val)
                continue
            if current is None:
                current = _make_empty_raw(source_file, "nbib")
            current["raw_fields"].setdefault(tag, []).append(val)

            if tag == "TI":
                current["title"] = (current["title"] + " " + val).strip().rstrip(".")
            elif tag == "TT":
                current["alt_title"] = (current["alt_title"] + " " + val).strip().rstrip(".")
            elif tag == "FAU":
                fau_list.append(val)
            elif tag == "AU":
                au_list.append(val)
            elif tag == "JT":
                jt_val = val
            elif tag == "TA":
                ta_val = val
            elif tag == "DP":
                if current["year"] is None:
                    current["year"] = extract_year(val)
            elif tag == "VI":
                current["volume"] = val
            elif tag == "IP":
                current["issue"] = val
            elif tag == "PG":
                current["pages"] = val
            elif tag in ("AID", "LID"):
                m_doi = re.match(r"^(10\.\d{4,9}/\S+?)\s*\[doi\]", val, re.I)
                if m_doi and not current["doi_raw"]:
                    current["doi_raw"] = m_doi.group(1)
            elif tag == "AB":
                current["abstract"] = (current["abstract"] + " " + val).strip()
            elif tag in ("MH", "OT"):
                kw = val.strip("* ")
                if kw and kw not in keywords:
                    keywords.append(kw)
            elif tag == "LA":
                if not current["language"]:
                    current["language"] = "zh" if val.lower().startswith("chi") else ("en" if val.lower().startswith("eng") else val)
            elif tag == "PT":
                pt_types.append(val)
            elif tag == "PB":
                current["publisher"] = val
            elif tag == "PL":
                current["place"] = val
            elif tag == "IS":
                clean_is = val.split()[0]
                if not current["issn"]:
                    current["issn"] = clean_is
        elif current is not None and line.startswith("   ") and last_tag:
            cont = line.strip()
            if last_tag == "TI":
                current["title"] = (current["title"] + " " + cont).strip().rstrip(".")
            elif last_tag == "TT":
                current["alt_title"] = (current["alt_title"] + " " + cont).strip().rstrip(".")
            elif last_tag == "AB":
                current["abstract"] = (current["abstract"] + " " + cont).strip()
            elif last_tag == "JT":
                jt_val = (jt_val + " " + cont).strip()

    flush()
    return records


def _split_authors_and_title(left: str) -> Tuple[str, str]:
    """Heuristically split '<authors>. <title>' without breaking on Western initials (J. A.) or 'et al.'."""
    s = left.strip()
    if not s:
        return "", ""

    # 1. Explicit 'et al.' or '等.' / '等．' boundary
    m_etal = re.search(r"((?:,\s*|\s+)(?:et\s+al\.?|等))\s*[.．。]\s+(.+)$", s, re.I)
    if m_etal:
        return s[: m_etal.end(1)].strip(), m_etal.group(2).strip()
    m_etal_zh = re.search(r"(等)\s*[.．。]\s*(.+)$", s)
    if m_etal_zh:
        return s[: m_etal_zh.end(1)].strip(), m_etal_zh.group(2).strip()

    # 2. Chinese authors ending in fullwidth dot / period
    for sep in ("．", "。"):
        idx = s.find(sep)
        if 1 <= idx < len(s) - 2:
            return s[:idx].strip(), s[idx + 1 :].strip()

    # 3. Scan every '. ' boundary and skip dots belonging to Western initials or author-list continuations
    for m in re.finditer(r"\.\s+", s):
        pos = m.start()
        before = s[:pos].strip()
        after = s[m.end() :].strip()
        if not before or not after:
            continue
        # If the dot is immediately after a single-letter initial (e.g. "J.")
        # check whether what follows is another initial, "&", "and", "et al", or another "Surname, I."
        if re.search(r"(?:^|[\s,\-])([A-Z])$", before):
            if re.match(r"^(?:[A-Z]\.|&|and\b|et\s+al\b|[A-Z][a-z\-']+,\s*[A-Z]\.)", after):
                continue
        # If what follows starts with lowercase (unlikely title start unless abbreviation), keep scanning
        if re.match(r"^(?:et\s+al\b|and\b|&)", after, re.I):
            continue
        return before, after

    # 4. Chinese period-less dot without space (e.g., "张三, 李四.基于深度学习...")
    m_nodot = re.match(r"^([\u4e00-\u9fff,，、\s]+?)\.\s*([\u4e00-\u9fffA-Za-z].+)$", s)
    if m_nodot:
        return m_nodot.group(1).strip(), m_nodot.group(2).strip()

    return "", s


def parse_formatted_reference_line(line: str, source_file: str, idx: int) -> Optional[Dict[str, Any]]:
    """Parse a single unstructured/formatted reference string (GB/T 7714, APA, IEEE, Nature, Vancouver, Chinese)."""
    raw = normalize_whitespace(line or "")
    if not raw or len(raw) < 12:
        return None

    # Strip leading numbering [1] or 1. or (1) or ①
    orig_num = ""
    m_num = re.match(r"^(?:\[(\d+)\]|(\d+)\.|\((\d+)\))\s+(.*)$", raw)
    body = raw
    if m_num:
        orig_num = m_num.group(1) or m_num.group(2) or m_num.group(3) or ""
        body = m_num.group(4).strip()

    # Restore style delimiters so LaTeX books and journals use the same parser.
    for cmd, literal in ((r"\textasciitilde{}", "~"), (r"\textasciicircum{}", "^"), (r"\textbackslash{}", "\\")):
        body = body.replace(cmd, literal)
    body = re.sub(r"\\(?:emph|textit)\{((?:\\[{}]|[^{}])*)\}", r"*\1*", body)
    body = re.sub(r"\\textbf\{((?:\\[{}]|[^{}])*)\}", r"**\1**", body)

    rec = _make_empty_raw(source_file, "formatted_list", original_key=orig_num or f"line_{idx}")
    rec["raw_fields"] = {"raw_line": raw, "original_number": int(orig_num) if orig_num.isdigit() else None}

    # Extract DOI (handles https://doi.org/..., DOI: ..., doi:...)
    m_doi = re.search(r"(?:https?://(?:dx\.)?doi\.org/|doi\s*[:：]\s*)(10\.\d{4,9}/\S+)", body, re.I)
    if m_doi:
        rec["doi_raw"] = m_doi.group(1).rstrip(".,")
        body_no_doi = (body[: m_doi.start()] + " " + body[m_doi.end() :]).strip()
        body_no_doi = re.sub(r"\s+", " ", body_no_doi).rstrip(" .;,")
    else:
        body_no_doi = body

    # Extract URL (non-DOI URL)
    m_url = re.search(r"(https?://\S+)", body_no_doi)
    if m_url:
        rec["url"] = m_url.group(1).rstrip(".,;)")

    # Extract arXiv
    m_arxiv = re.search(r"arXiv[:\s]*(\d{4}\.\d{4,5}(?:v\d+)?)", body, re.I)
    if m_arxiv:
        rec["arxiv_id"] = m_arxiv.group(1)

    # Extract PMID if present
    m_pmid = re.search(r"\bPMID[:\s]*(\d{5,9})\b", body, re.I)
    if m_pmid:
        rec["pmid"] = m_pmid.group(1)

    # Pattern 1: GB/T 7714 (contains [J], [J/OL], [C], [M], [D], [R], [S], [P], [EB/OL], [N], [Z])
    m_gbt = re.search(r"\[(J/OL|C/OL|M/OL|D/OL|EB/OL|R/OL|S/OL|P/OL|J|C|M|D|R|S|P|N|Z)\]", body_no_doi)
    if m_gbt:
        rec["raw_type"] = m_gbt.group(1)
        left = body_no_doi[: m_gbt.start()].strip()
        right = body_no_doi[m_gbt.end() :].lstrip(".．。 ").strip()
        is_proc_slash = right.startswith("//")
        if is_proc_slash:
            right = right.lstrip("/ ").strip()
        # Handle author-year GB/T 7714: "ZHANG S, 2023. Title[J]..."
        m_gbt_ay = re.match(rf"^(.+?)[,，]\s*({PUBLICATION_YEAR_PATTERN}[a-z]?)\s*[.．。]\s*(.+)$", left)
        if m_gbt_ay:
            rec["authors_raw"] = m_gbt_ay.group(1).strip()
            rec["year"] = extract_year(m_gbt_ay.group(2))
            rec["title"] = m_gbt_ay.group(3).strip()
        else:
            auth_s, title_s = _split_authors_and_title(left)
            rec["authors_raw"] = auth_s
            rec["title"] = title_s
        # Strip access date [YYYY-MM-DD] and URL from right before parsing coordinates
        right_clean = re.sub(r"\[\d{4}-\d{2}-\d{2}\]", "", right)
        right_clean = re.sub(r"https?://\S+", "", right_clean).strip(" .;,")
        m_yr = re.search(rf"\b({PUBLICATION_YEAR_PATTERN})\b", right_clean)
        if m_yr:
            if rec["year"] is None:
                rec["year"] = int(m_yr.group(1))
            venue_part = right_clean[: m_yr.start()].strip(" ,，.．;；:：()")
            # Handle Place: Publisher in [M]/[C]//[D]
            if rec["raw_type"].startswith(("M", "C", "D", "R")) and (":" in venue_part or "：" in venue_part):
                # For [C]//Proceedings. Place: Publisher, Year: Pages
                if ". " in venue_part or "．" in venue_part:
                    vsegs = re.split(r"[.．]\s*", venue_part, maxsplit=1)
                    rec["venue"] = vsegs[0].strip()
                    pp = re.split(r"[:：]", vsegs[1], maxsplit=1)
                    rec["place"] = pp[0].strip()
                    rec["publisher"] = pp[1].strip() if len(pp) > 1 else ""
                else:
                    pp = re.split(r"[:：]", venue_part, maxsplit=1)
                    rec["place"] = pp[0].strip()
                    rec["publisher"] = pp[1].strip() if len(pp) > 1 else ""
                    if rec["raw_type"].startswith("D"):
                        rec["venue"] = rec["publisher"]
            else:
                rec["venue"] = venue_part
            after_yr = right_clean[m_yr.end() :].strip(" ,，.．;；:：)")
            m_vip = re.search(r"(\d+)\s*(?:[（(]([^)）]+)[)）])?\s*[:：]\s*([A-Za-z0-9\-–—]+)", after_yr)
            if m_vip:
                rec["volume"] = m_vip.group(1)
                rec["issue"] = m_vip.group(2) or ""
                rec["pages"] = m_vip.group(3)
            else:
                m_vi = re.match(r"^(\d+)\s*(?:[（(]([^)）]+)[)）])?$", after_yr)
                if m_vi:
                    rec["volume"] = m_vi.group(1)
                    rec["issue"] = m_vi.group(2) or ""
                else:
                    m_p = re.search(r"[:：]\s*([A-Za-z0-9\-–—]+)", after_yr)
                    if m_p:
                        rec["pages"] = m_p.group(1)
                    elif re.match(r"^[A-Za-z]?\d+(?:[-–—][A-Za-z]?\d+)?$", after_yr):
                        rec["pages"] = after_yr
        else:
            # GB/T author-year where year was already in left: Venue, Vol(Issue): Pages
            m_vip = re.search(r"[,，]\s*(\d+)\s*(?:[（(]([^)）]+)[)）])?\s*[:：]\s*([A-Za-z0-9\-–—]+)", right_clean)
            if m_vip:
                rec["venue"] = right_clean[: m_vip.start()].strip(" ,，.．")
                rec["volume"] = m_vip.group(1)
                rec["issue"] = m_vip.group(2) or ""
                rec["pages"] = m_vip.group(3)
            else:
                rec["venue"] = right_clean.strip(" .")
        rec["authors"] = parse_authors_list(rec["authors_raw"])
        return _finalize_raw_record(rec)

    # Pattern 2: APA style: Authors (YYYY). Title. Venue, Vol(Issue), Pages. (with OR without *italics*)
    m_apa = re.match(rf"^(.+?)\s*[（(]({PUBLICATION_YEAR_PATTERN}[a-z]?|n\.d\.)[)）]\s*[.．。]\s+(.+)$", body_no_doi)
    if m_apa:
        rec["authors_raw"] = m_apa.group(1).strip()
        rec["year"] = extract_year(m_apa.group(2))
        rest = re.sub(r"https?://\S+", "", m_apa.group(3)).strip(" .")
        m_ital = re.search(r"\*([^*]+)\*", rest)
        if m_ital and m_ital.start() == 0:
            rec["title"] = m_ital.group(1).strip()
            source = rest[m_ital.end() :].strip(" .,")
            if rec["arxiv_id"] or re.search(r"\b(?:arxiv|preprint)\b", source, re.I):
                rec["raw_type"] = "preprint"
                rec["venue"] = source
            else:
                rec["raw_type"] = "book"
                rec["publisher"] = source
            rec["authors"] = parse_authors_list(rec["authors_raw"])
            return _finalize_raw_record(rec)
        if m_ital:
            pre_ital = rest[: m_ital.start()].strip(" .")
            if pre_ital.lower().endswith(" in"):
                rec["raw_type"] = "conference_paper"
                rec["title"] = pre_ital[:-3].strip(" .")
            elif pre_ital.lower() == "in":
                rec["raw_type"] = "conference_paper"
            else:
                rec["title"] = pre_ital
            rec["venue"] = m_ital.group(1).strip(" ,.")
            tail = rest[m_ital.end() :]
            m_vip = re.search(r"\*?(\d+)\*?\s*(?:\(([^)]+)\))?\s*,\s*([A-Za-z0-9\-–—]+)", tail)
            if m_vip:
                rec["volume"] = m_vip.group(1)
                rec["issue"] = m_vip.group(2) or ""
                rec["pages"] = m_vip.group(3)
            else:
                m_pp = re.search(r"\(pp?\.?\s*([A-Za-z0-9\-–—]+)\)", tail, re.I)
                if m_pp:
                    rec["pages"] = m_pp.group(1)
        else:
            # Plain-text APA without markdown italics: "Title. Venue, 605(7910), 123–129"
            segs = [s.strip() for s in re.split(r"(?<=[a-zA-Z0-9\u4e00-\u9fff?!”\"])\.\s+", rest) if s.strip()]
            if segs:
                rec["title"] = segs[0].rstrip(".")
            if len(segs) >= 2:
                source_seg = ". ".join(segs[1:])
                m_in = re.match(r"^In\s+(.+?)\s*\(pp?\.?\s*([A-Za-z0-9\-–—]+)\)", source_seg, re.I)
                m_plain_vip = re.search(r"^(.+?),\s*(\d+)\s*(?:\(([^)]+)\))?\s*,\s*([A-Za-z0-9\-–—]+)\.?$", source_seg)
                m_plain_v = re.search(r"^(.+?),\s*(\d+)\s*(?:\(([^)]+)\))?\.?$", source_seg)
                if m_in:
                    rec["raw_type"] = "conference_paper"
                    rec["venue"] = m_in.group(1).strip(" ,.")
                    rec["pages"] = m_in.group(2)
                elif m_plain_vip:
                    rec["venue"] = m_plain_vip.group(1).strip(" ,.")
                    rec["volume"] = m_plain_vip.group(2)
                    rec["issue"] = m_plain_vip.group(3) or ""
                    rec["pages"] = m_plain_vip.group(4)
                elif m_plain_v:
                    rec["venue"] = m_plain_v.group(1).strip(" ,.")
                    rec["volume"] = m_plain_v.group(2)
                    rec["issue"] = m_plain_v.group(3) or ""
                else:
                    rec["venue"] = segs[1].strip(" ,.")
        rec["authors"] = parse_authors_list(rec["authors_raw"])
        return _finalize_raw_record(rec)

    # Pattern 3: IEEE style: Authors, "Title," *Venue*, vol. V, no. I, pp. P, YYYY.
    m_ieee = re.match(r'^(.+?),\s*["“]([^"”]+?)[,.]?["”]\s*(.*)$', body_no_doi)
    if m_ieee:
        rec["authors_raw"] = m_ieee.group(1).strip()
        rec["title"] = m_ieee.group(2).strip(" .,")
        tail = m_ieee.group(3).strip()
        if re.match(r"^in\s+", tail, re.I):
            rec["raw_type"] = "conference_paper"
        m_ital = re.search(r"\*([^*]+)\*", tail)
        if m_ital:
            rec["venue"] = m_ital.group(1).strip(" ,.")
        else:
            v_cand = re.sub(r"^in\s+", "", tail.split(",")[0].strip(), flags=re.I)
            rec["venue"] = v_cand.strip(" ,.")
        m_v = re.search(r"\bvol\.?\s*(\d+)", tail, re.I)
        m_n = re.search(r"\bno\.?\s*([A-Za-z0-9]+)", tail, re.I)
        m_p = re.search(r"\bpp?\.?\s*([A-Za-z0-9\-–—]+)", tail, re.I)
        if m_v:
            rec["volume"] = m_v.group(1)
        if m_n:
            rec["issue"] = m_n.group(1)
        if m_p:
            rec["pages"] = m_p.group(1)
        rec["year"] = extract_year(tail)
        rec["authors"] = parse_authors_list(rec["authors_raw"])
        return _finalize_raw_record(rec)

    # IEEE books put the italicized title directly after the authors.
    m_ieee_book = re.match(r"^(.+?),\s*\*([^*]+)\*\s*(?:,\s*(.*?))?\.?$", body_no_doi)
    if m_ieee_book:
        rec["raw_type"] = "book"
        rec["authors_raw"] = m_ieee_book.group(1).strip()
        rec["authors"] = parse_authors_list(rec["authors_raw"])
        rec["title"] = m_ieee_book.group(2).strip()
        tail = m_ieee_book.group(3) or ""
        year_at_end = re.search(rf"(?:^|,\s*)({PUBLICATION_YEAR_PATTERN})$", tail)
        if year_at_end:
            rec["year"] = int(year_at_end.group(1))
            tail = tail[: year_at_end.start()].strip()
        parts = re.split(r":\s+|,\s+", tail)
        rec["publisher"] = parts[-1]
        rec["place"] = ", ".join(parts[:-1])
        return _finalize_raw_record(rec)

    # Pattern 4: Vancouver style: Authors. Title. Journal. YYYY;Vol(Issue):Pages.
    m_vanc = re.search(rf"\.\s*({PUBLICATION_YEAR_PATTERN})\s*;\s*(\d+)\s*(?:\(([^)]+)\))?\s*:\s*([A-Za-z0-9\-–—]+)", body_no_doi)
    if m_vanc:
        rec["year"] = int(m_vanc.group(1))
        rec["volume"] = m_vanc.group(2)
        rec["issue"] = m_vanc.group(3) or ""
        rec["pages"] = m_vanc.group(4)
        left_all = body_no_doi[: m_vanc.start()].strip()
        auth_s, rest_s = _split_authors_and_title(left_all)
        rec["authors_raw"] = auth_s
        # Split rest_s into Title . Journal (last '. ' segment is Journal)
        last_dot = rest_s.rfind(". ")
        if last_dot != -1:
            rec["title"] = rest_s[:last_dot].strip()
            rec["venue"] = rest_s[last_dot + 2 :].strip(" .")
        else:
            rec["title"] = rest_s
        rec["authors"] = parse_authors_list(rec["authors_raw"])
        return _finalize_raw_record(rec)

    # Pattern 5: Nature style: Authors. Title. *Journal* **Vol**, Pages (YYYY).
    m_nat = re.search(rf"\s+\*\*(\d+)\*\*\s*,\s*([A-Za-z0-9\-–—]+)\s*\(({PUBLICATION_YEAR_PATTERN})[a-z]?\)", body_no_doi)
    if not m_nat:
        m_nat = re.search(rf"\s+(\d+)\s*,\s*([A-Za-z0-9\-–—]+)\s*\(({PUBLICATION_YEAR_PATTERN})[a-z]?\)\s*\.?$", body_no_doi)
    if m_nat:
        rec["volume"] = m_nat.group(1)
        rec["pages"] = m_nat.group(2)
        rec["year"] = int(m_nat.group(3))
        left_all = body_no_doi[: m_nat.start()].strip()
        auth_s, rest_s = _split_authors_and_title(left_all)
        rec["authors_raw"] = auth_s
        m_ital = re.search(r"\*([^*]+)\*\s*$", rest_s)
        if m_ital:
            rec["title"] = rest_s[: m_ital.start()].strip(" .")
            rec["venue"] = m_ital.group(1).strip()
        else:
            last_dot = rest_s.rfind(". ")
            if last_dot != -1:
                rec["title"] = rest_s[:last_dot].strip(" .")
                rec["venue"] = rest_s[last_dot + 2 :].strip(" .*")
            else:
                rec["title"] = rest_s
        rec["authors"] = parse_authors_list(rec["authors_raw"])
        return _finalize_raw_record(rec)

    # Pattern 6: Unmarked Chinese / general journal entry: Authors. Title. Journal, YYYY, Vol(Issue): Pages
    m_zh_j = re.search(r"[,，]\s*((?:19|20)\d{2})\s*[,，]\s*(\d+)\s*(?:[（(]([^)）]+)[)）])?\s*[:：]\s*([A-Za-z0-9\-–—]+)", body_no_doi)
    if m_zh_j:
        rec["year"] = int(m_zh_j.group(1))
        rec["volume"] = m_zh_j.group(2)
        rec["issue"] = m_zh_j.group(3) or ""
        rec["pages"] = m_zh_j.group(4)
        left_all = body_no_doi[: m_zh_j.start()].strip()
        auth_s, rest_s = _split_authors_and_title(left_all)
        rec["authors_raw"] = auth_s
        # Last '.' or '．' separates Title and Venue
        m_vsplit = list(re.finditer(r"[.．。]\s*", rest_s))
        if m_vsplit:
            last_m = m_vsplit[-1]
            rec["title"] = rest_s[: last_m.start()].strip()
            rec["venue"] = rest_s[last_m.end() :].strip()
        else:
            rec["title"] = rest_s
        rec["authors"] = parse_authors_list(rec["authors_raw"])
        return _finalize_raw_record(rec)

    # Fallback generic split using smart author/title splitter
    rec["year"] = extract_year(body_no_doi)
    auth_s, rest_s = _split_authors_and_title(body_no_doi)
    if auth_s and rest_s:
        rec["authors_raw"] = auth_s
        rec["authors"] = parse_authors_list(auth_s)
        segs = [s.strip() for s in re.split(r"[.．。]\s+", rest_s) if s.strip()]
        rec["title"] = segs[0] if segs else rest_s
        rec["venue"] = segs[1] if len(segs) >= 2 else ""
    else:
        rec["title"] = body_no_doi
    return _finalize_raw_record(rec)


def parse_formatted_list(text: str, source_file: str) -> List[Dict[str, Any]]:
    """Parse formatted bibliography text, re-joining multi-line wrapped reference entries cleanly."""
    merged_lines: List[str] = []
    num_start_re = re.compile(r"^(?:\[\d+\]|\d+\.|\(\d+\))\s+")
    has_numbered_lines = sum(1 for ln in text.splitlines() if num_start_re.match(ln.strip())) >= 2

    for raw_line in text.splitlines():
        s = raw_line.strip()
        if not s or s.startswith("#"):
            continue
        if has_numbered_lines and merged_lines and not num_start_re.match(s):
            # Continuation line of previous numbered reference entry
            merged_lines[-1] = merged_lines[-1] + " " + s
        elif not has_numbered_lines and merged_lines and re.match(r"^(?:https?://|doi\s*:|arxiv:|pp?\.?\s*\d+|vol\.?\s*\d+)", s, re.I):
            merged_lines[-1] = merged_lines[-1] + " " + s
        else:
            merged_lines.append(s)

    records: List[Dict[str, Any]] = []
    for idx, line in enumerate(merged_lines, 1):
        rec = parse_formatted_reference_line(line, source_file, idx)
        if rec:
            records.append(rec)
    return records


def parse_library_file(path: Path, format_hint: Optional[str] = None) -> List[Dict[str, Any]]:
    text = read_text(path)
    ext = path.suffix.lower()
    fmt = (format_hint or "").lower()
    src = path.name

    if fmt == "bibtex" or ext == ".bib":
        return parse_bibtex(text, src)
    if fmt == "nbib" or ext == ".nbib":
        return parse_nbib(text, src)
    if fmt == "ris" or ext == ".ris":
        return parse_ris(text, src)
    if fmt == "enw" or ext == ".enw":
        return parse_enw(text, src)
    if fmt == "cnki_refworks":
        return parse_cnki_refworks(text, src)
    if fmt == "cnki_estudy":
        return parse_cnki_estudy(text, src)
    if fmt == "cnki_xml" or ext == ".net":
        return parse_cnki_xml(text, src)
    if fmt == "csl_json" or ext == ".json":
        return parse_csl_json(text, src)
    if fmt in ("csv", "tsv") or ext in (".csv", ".tsv"):
        return parse_csv_bib(text, src, delimiter="\t" if (fmt == "tsv" or ext == ".tsv") else ",")
    if fmt == "formatted_list":
        return parse_formatted_list(text, src)

    # Auto-detect from content
    if re.search(r"@\s*(?:article|inproceedings|book|misc|phdthesis|mastersthesis|techreport|incollection)\s*\{", text[:6000], re.I):
        return parse_bibtex(text, src)
    if re.search(r"^PMID\s*-\s+\d+", text[:6000], re.M) or (re.search(r"^TI\s*-\s+", text[:6000], re.M) and re.search(r"^(?:FAU|AU|JT|DP)\s*-\s+", text[:6000], re.M)):
        return parse_nbib(text, src)
    if re.search(r"^TY\s{1,2}-", text[:6000], re.M):
        return parse_ris(text, src)
    if re.search(r"^%0\s+", text[:6000], re.M):
        return parse_enw(text, src)
    if re.search(r"^RT\s+", text[:6000], re.M) and re.search(r"^T1\s+", text[:6000], re.M):
        return parse_cnki_refworks(text, src)
    if "Title-题名" in text[:6000] or "SrcDatabase" in text[:6000]:
        return parse_cnki_estudy(text, src)
    if "<Bibliography" in text[:6000]:
        return parse_cnki_xml(text, src)
    return parse_formatted_list(text, src)


# ---------------------------------------------------------------------------
# Explainable Multi-Signal Deduplication Engine
# ---------------------------------------------------------------------------

def _is_published_doi(doi: str) -> bool:
    if not doi:
        return False
    check = validate_doi_syntax(doi)
    if not check["valid"]:
        return False
    return not is_preprint_doi(check["normalized"])


def _bilingual_title_cross_sim(a: Dict[str, Any], b: Dict[str, Any]) -> Tuple[float, str]:
    pairs = [
        (a.get("title", ""), b.get("alt_title", ""), "a.title<->b.alt_title"),
        (a.get("alt_title", ""), b.get("title", ""), "a.alt_title<->b.title"),
        (a.get("alt_title", ""), b.get("alt_title", ""), "a.alt_title<->b.alt_title"),
    ]
    best_sim = 0.0
    best_pair = ""
    for t1, t2, label in pairs:
        if t1 and t2:
            sim = title_similarity(t1, t2)
            if sim > best_sim:
                best_sim = sim
                best_pair = label
    return best_sim, best_pair


def _first_author_match(a: Dict[str, Any], b: Dict[str, Any]) -> bool:
    aa = a.get("authors") or []
    ab = b.get("authors") or []
    if not aa or not ab:
        return False
    k1 = surname_to_latin_key(aa[0])
    k2 = surname_to_latin_key(ab[0])
    return bool(k1 and k2 and k1 == k2)


def _years_compatible(ya: Optional[int], yb: Optional[int], max_diff: int = 1) -> bool:
    if ya is None or yb is None:
        return True
    return abs(ya - yb) <= max_diff


def evaluate_pair(a: Dict[str, Any], b: Dict[str, Any]) -> Dict[str, Any]:
    """Evaluate two raw records and return merge decision with full explanation."""
    doi_a_check = validate_doi_syntax(a.get("doi_raw") or a.get("doi") or "")
    doi_b_check = validate_doi_syntax(b.get("doi_raw") or b.get("doi") or "")
    doi_a = doi_a_check["normalized"] if doi_a_check["valid"] else ""
    doi_b = doi_b_check["normalized"] if doi_b_check["valid"] else ""

    arxiv_a = a.get("arxiv_id") or ""
    arxiv_b = b.get("arxiv_id") or ""
    pmid_a = a.get("pmid") or ""
    pmid_b = b.get("pmid") or ""

    tsim = title_similarity(a.get("title", ""), b.get("title", ""))
    bsim, bpair = _bilingual_title_cross_sim(a, b)
    a_ov = author_overlap_score(a.get("authors") or [], b.get("authors") or [])
    first_match = _first_author_match(a, b)
    ya, yb = a.get("year"), b.get("year")
    cjk_a, cjk_b = is_chinese_record(a), is_chinese_record(b)
    is_bilingual_pair = (cjk_a != cjk_b)
    pre_a, pre_b = bool(a.get("is_preprint")), bool(b.get("is_preprint"))
    is_preprint_pair = (pre_a != pre_b)

    shared_surnames = sorted(author_surname_set(a.get("authors") or []) & author_surname_set(b.get("authors") or []))

    # --- HARD GUARD: Distinct valid non-preprint DOIs must NEVER merge ---
    if _is_published_doi(doi_a) and _is_published_doi(doi_b) and doi_a != doi_b:
        if a_ov >= 0.5 or first_match or tsim >= 0.45:
            return {
                "merge": False,
                "near_duplicate_rejected": True,
                "reason": "homonymous_author_distinct_work" if (a_ov >= 0.5 or first_match) else "distinct_published_dois",
                "signals": {
                    "doi_a": doi_a,
                    "doi_b": doi_b,
                    "title_similarity": tsim,
                    "author_overlap": a_ov,
                    "shared_surnames": shared_surnames,
                    "year_a": ya,
                    "year_b": yb,
                },
                "explanation": (
                    f"Rejected merge between {a['raw_id']} and {b['raw_id']}: distinct valid published DOIs "
                    f"({doi_a} vs {doi_b}) and title similarity {tsim:.2f}; protected against homonymous-author false merge."
                ),
            }
        return {"merge": False, "near_duplicate_rejected": False}

    # --- Rule 1: Exact valid DOI match ---
    if doi_a and doi_b and doi_a == doi_b:
        corroborated = (
            tsim >= 0.35
            or bsim >= 0.65
            or a_ov >= 0.34
            or first_match
            or (is_bilingual_pair and _years_compatible(ya, yb, 1))
        )
        if corroborated:
            rule = "doi_exact_bilingual" if is_bilingual_pair else "doi_exact"
            return {
                "merge": True,
                "rule": rule,
                "confidence": 1.0,
                "bilingual_merge": is_bilingual_pair,
                "preprint_upgrade": is_preprint_pair,
                "signals": {
                    "matched_doi": doi_a,
                    "title_similarity": tsim,
                    "bilingual_title_similarity": bsim,
                    "author_overlap": a_ov,
                },
                "explanation": f"Exact normalized DOI match ({doi_a}) corroborated by title/author signals.",
            }
        return {
            "merge": False,
            "near_duplicate_rejected": True,
            "reason": "corrupted_doi_collision_suspected",
            "signals": {"doi": doi_a, "title_similarity": tsim, "author_overlap": a_ov},
            "explanation": f"Identical DOI ({doi_a}) but incompatible titles (sim={tsim:.2f}) and zero author overlap; flagged instead of blind merge.",
        }

    # --- Rule 2: Exact arXiv ID or PMID match ---
    if (arxiv_a and arxiv_b and arxiv_a == arxiv_b) or (pmid_a and pmid_b and pmid_a == pmid_b):
        id_type = "arxiv_id" if (arxiv_a and arxiv_a == arxiv_b) else "pmid"
        id_val = arxiv_a if id_type == "arxiv_id" else pmid_a
        return {
            "merge": True,
            "rule": f"{id_type}_exact",
            "confidence": 0.98,
            "bilingual_merge": is_bilingual_pair,
            "preprint_upgrade": is_preprint_pair,
            "signals": {
                id_type: id_val,
                "title_similarity": tsim,
                "author_overlap": a_ov,
            },
            "explanation": f"Exact {id_type} match ({id_val}); consolidating preprint/version records.",
        }

    # --- Rule 3: Preprint vs Published version consolidation ---
    if is_preprint_pair:
        best_t = max(tsim, bsim)
        if best_t >= 0.84 and (a_ov >= 0.5 or first_match) and _years_compatible(ya, yb, 3):
            return {
                "merge": True,
                "rule": "preprint_vs_published_consolidation",
                "confidence": round(min(0.97, 0.80 + 0.17 * best_t), 3),
                "bilingual_merge": is_bilingual_pair,
                "preprint_upgrade": True,
                "signals": {
                    "title_similarity": best_t,
                    "author_overlap": a_ov,
                    "year_a": ya,
                    "year_b": yb,
                    "preprint_raw_id": a["raw_id"] if pre_a else b["raw_id"],
                    "published_raw_id": b["raw_id"] if pre_a else a["raw_id"],
                },
                "explanation": (
                    f"Matched preprint ({a['raw_id'] if pre_a else b['raw_id']}) with formally published version "
                    f"({b['raw_id'] if pre_a else a['raw_id']}) via title similarity {best_t:.2f} and author overlap {a_ov:.2f}."
                ),
            }

    # --- Rule 4: Bilingual CN/EN duplicate detection ---
    if is_bilingual_pair:
        # Signal A: translated/alt title match
        if bsim >= 0.82 and (a_ov >= 0.5 or first_match or _years_compatible(ya, yb, 1)):
            return {
                "merge": True,
                "rule": "bilingual_cn_en_alt_title",
                "confidence": round(min(0.96, 0.82 + 0.14 * bsim), 3),
                "bilingual_merge": True,
                "preprint_upgrade": is_preprint_pair,
                "signals": {
                    "bilingual_pair_field": bpair,
                    "bilingual_title_similarity": bsim,
                    "author_overlap": a_ov,
                    "year_a": ya,
                    "year_b": yb,
                },
                "explanation": (
                    f"Bilingual CN/EN equivalence via {bpair} (similarity {bsim:.2f}) "
                    f"and aligned author surnames ({', '.join(shared_surnames)})."
                ),
            }
        # Signal B: identical publication coordinates (year + volume + pages) + pinyin author match
        same_coords = (
            ya is not None and yb is not None and ya == yb
            and bool(a.get("volume")) and a.get("volume") == b.get("volume")
            and bool(a.get("pages")) and a.get("pages") == b.get("pages")
        )
        if same_coords and (a_ov >= 0.5 or first_match):
            return {
                "merge": True,
                "rule": "bilingual_cn_en_biblio_coordinates",
                "confidence": 0.93,
                "bilingual_merge": True,
                "preprint_upgrade": is_preprint_pair,
                "signals": {
                    "year": ya,
                    "volume": a.get("volume"),
                    "pages": a.get("pages"),
                    "author_overlap": a_ov,
                    "shared_surnames": shared_surnames,
                },
                "explanation": (
                    f"Bilingual CN/EN equivalence via identical publication coordinates "
                    f"(year={ya}, vol={a.get('volume')}, pages={a.get('pages')}) and pinyin author alignment."
                ),
            }

    # --- Rule 5: Same-language exact / near-exact title + author + year ---
    min_len = min(len(normalize_title(a.get("title", ""))), len(normalize_title(b.get("title", ""))))
    if not is_bilingual_pair and tsim >= 0.90 and min_len >= 8:
        authors_ok = (a_ov >= 0.5 or first_match or not a.get("authors") or not b.get("authors"))
        if authors_ok and _years_compatible(ya, yb, 1):
            return {
                "merge": True,
                "rule": "title_author_near_exact",
                "confidence": round(min(0.96, 0.84 + 0.12 * tsim), 3),
                "bilingual_merge": False,
                "preprint_upgrade": is_preprint_pair,
                "signals": {
                    "title_similarity": tsim,
                    "author_overlap": a_ov,
                    "year_a": ya,
                    "year_b": yb,
                },
                "explanation": f"Near-identical normalized titles (sim={tsim:.2f}), matching authors (overlap={a_ov:.2f}), and compatible year.",
            }

    # --- Homonymous-author non-merge audit logging ---
    if a_ov >= 0.5 or first_match:
        return {
            "merge": False,
            "near_duplicate_rejected": True,
            "reason": "homonymous_author_distinct_work",
            "signals": {
                "shared_surnames": shared_surnames,
                "author_overlap": a_ov,
                "title_similarity": tsim,
                "bilingual_title_similarity": bsim,
                "year_a": ya,
                "year_b": yb,
                "doi_a": doi_a,
                "doi_b": doi_b,
            },
            "explanation": (
                f"Did NOT merge {a['raw_id']} and {b['raw_id']} despite shared author(s) {shared_surnames}: "
                f"titles differ (sim={tsim:.2f}, bilingual_sim={bsim:.2f}), years=({ya}, {yb}), "
                f"venues=({a.get('venue','')!r}, {b.get('venue','')!r}). Protected against homonymous-author false merge."
            ),
        }

    return {"merge": False, "near_duplicate_rejected": False}


def _record_priority_score(rec: Dict[str, Any]) -> Tuple[int, int, int]:
    """Higher tuple wins as canonical record in a deduplication cluster."""
    type_rank_map = {
        "journal_article": 6,
        "conference_paper": 5,
        "book": 4,
        "book_chapter": 4,
        "thesis": 4,
        "standard": 4,
        "patent": 4,
        "report": 3,
        "newspaper": 2,
        "preprint": 1,
        "webpage": 1,
        "other": 0,
    }
    pub_rank = 0 if rec.get("is_preprint") else type_rank_map.get(rec.get("ref_type", "other"), 0)
    doi_ok = 1 if validate_doi_syntax(rec.get("doi_raw") or "").get("valid") else 0
    completeness = sum(
        1 for f in ("title", "authors", "venue", "year", "volume", "issue", "pages", "doi", "abstract", "publisher")
        if rec.get(f)
    )
    return (pub_rank, doi_ok, completeness)


def merge_cluster(
    cluster: List[Dict[str, Any]],
    edges: List[Dict[str, Any]],
    used_keys: Set[str],
    canonical_idx: int,
) -> Tuple[Dict[str, Any], Optional[Dict[str, Any]]]:
    """Merge a cluster of raw records into one canonical record with full field provenance."""
    ranked = sorted(cluster, key=_record_priority_score, reverse=True)
    primary = ranked[0]

    canonical: Dict[str, Any] = {
        "canonical_id": f"ref_{canonical_idx:03d}",
        "citekey": "",
        "ref_type": primary["ref_type"],
        "is_preprint": primary["is_preprint"],
        "language": primary["language"],
        "title": primary["title"],
        "alt_title": primary.get("alt_title", ""),
        "title_zh": "",
        "title_en": "",
        "authors": primary["authors"],
        "authors_zh": [],
        "authors_en": [],
        "venue": primary["venue"],
        "venue_zh": "",
        "venue_en": "",
        "year": primary["year"],
        "volume": primary["volume"],
        "issue": primary["issue"],
        "pages": primary["pages"],
        "publisher": primary["publisher"],
        "place": primary["place"],
        "doi": primary["doi"],
        "doi_raw": primary["doi_raw"],
        "arxiv_id": primary["arxiv_id"],
        "pmid": primary["pmid"],
        "url": primary["url"],
        "isbn": primary["isbn"],
        "issn": primary["issn"],
        "abstract": primary["abstract"],
        "keywords": list(primary.get("keywords") or []),
        "note": primary["note"],
        "merged_raw_ids": [r["raw_id"] for r in ranked],
        "source_files": sorted({r["source_file"] for r in ranked}),
        "alias_keys": [],
        "field_provenance": {},
        "preprint_provenance": None,
        "bilingual_merged": False,
    }

    # Collect alias keys (original keys + raw_ids)
    aliases: List[str] = []
    for r in ranked:
        for cand in (r.get("original_key"), r.get("raw_id")):
            if cand and cand not in aliases:
                aliases.append(cand)
    canonical["alias_keys"] = aliases

    # Record initial field provenance from primary
    tracked_fields = ("title", "authors", "venue", "year", "volume", "issue", "pages", "publisher", "place", "doi", "arxiv_id", "pmid", "url", "abstract")
    for f in tracked_fields:
        if canonical.get(f):
            canonical["field_provenance"][f] = primary["raw_id"]

    # Track bilingual variants
    for r in ranked:
        if is_chinese_record(r):
            if not canonical["title_zh"] and r.get("title"):
                canonical["title_zh"] = r["title"]
            if not canonical["title_en"] and r.get("alt_title") and not has_cjk(r["alt_title"]):
                canonical["title_en"] = r["alt_title"]
            if not canonical["authors_zh"] and r.get("authors"):
                canonical["authors_zh"] = r["authors"]
            if not canonical["venue_zh"] and r.get("venue"):
                canonical["venue_zh"] = r["venue"]
        else:
            if not canonical["title_en"] and r.get("title"):
                canonical["title_en"] = r["title"]
            if not canonical["title_zh"] and r.get("alt_title") and has_cjk(r["alt_title"]):
                canonical["title_zh"] = r["alt_title"]
            if not canonical["authors_en"] and r.get("authors"):
                canonical["authors_en"] = r["authors"]
            if not canonical["venue_en"] and r.get("venue"):
                canonical["venue_en"] = r["venue"]

    if canonical["title_zh"] and canonical["title_en"] and len(ranked) > 1:
        canonical["bilingual_merged"] = True
        if not canonical["alt_title"]:
            canonical["alt_title"] = canonical["title_en"] if is_chinese_record(primary) else canonical["title_zh"]

    # Fill missing fields from secondary records (preferring valid DOI, longer abstract, non-empty volume/pages)
    # AND detect cross-source metadata conflicts (year, volume, issue, pages, author order)
    preprints_in_cluster: List[Dict[str, Any]] = []
    field_conflicts: List[Dict[str, Any]] = []

    def _first_surname_seq(rec_obj: Dict[str, Any]) -> List[str]:
        return [surname_to_latin_key(a) for a in (rec_obj.get("authors") or []) if surname_to_latin_key(a)]

    primary_surnames = _first_surname_seq(primary)

    for sec in ranked[1:]:
        is_sec_preprint = bool(sec.get("is_preprint"))
        if is_sec_preprint:
            preprints_in_cluster.append(sec)

        # Check cross-source conflicts on non-preprint peers (expected differences between preprint & published year/venue are NOT errors)
        if not (is_sec_preprint and not canonical["is_preprint"]):
            for cf in ("year", "volume", "issue", "pages"):
                pv = str(canonical.get(cf) or "").strip()
                sv = str(sec.get(cf) or "").strip()
                if pv and sv and pv != sv:
                    field_conflicts.append({
                        "field": cf,
                        "primary_raw_id": primary["raw_id"],
                        "primary_value": pv,
                        "secondary_raw_id": sec["raw_id"],
                        "secondary_value": sv,
                        "detail": f"Cross-source conflict on '{cf}': {primary['raw_id']}={pv!r} vs {sec['raw_id']}={sv!r}.",
                    })
            sec_surnames = _first_surname_seq(sec)
            if (
                len(primary_surnames) >= 2
                and len(sec_surnames) >= 2
                and set(primary_surnames) == set(sec_surnames)
                and primary_surnames != sec_surnames
            ):
                field_conflicts.append({
                    "field": "author_order",
                    "primary_raw_id": primary["raw_id"],
                    "primary_value": primary_surnames,
                    "secondary_raw_id": sec["raw_id"],
                    "secondary_value": sec_surnames,
                    "detail": f"Author order conflict across sources: {primary['raw_id']}={primary_surnames} vs {sec['raw_id']}={sec_surnames}.",
                })

        for f in ("venue", "year", "volume", "issue", "pages", "publisher", "place", "arxiv_id", "pmid", "url", "isbn", "issn"):
            # Do not overwrite published venue with preprint venue
            if f == "venue" and is_sec_preprint and not canonical["is_preprint"]:
                continue
            if not canonical.get(f) and sec.get(f):
                canonical[f] = sec[f]
                canonical["field_provenance"][f] = sec["raw_id"]

        # Upgrade DOI if canonical lacked a valid DOI and secondary has a valid non-preprint DOI (or any valid DOI)
        canon_doi_ok = validate_doi_syntax(canonical.get("doi_raw") or "").get("valid", False)
        sec_doi_ok = validate_doi_syntax(sec.get("doi_raw") or "").get("valid", False)
        if not canon_doi_ok and sec_doi_ok:
            if not (is_sec_preprint and not canonical["is_preprint"]):
                canonical["doi"] = sec["doi"]
                canonical["doi_raw"] = sec["doi_raw"]
                canonical["field_provenance"]["doi"] = sec["raw_id"]

        # Prefer richer abstract & authors list if canonical missed them
        if sec.get("abstract") and len(sec["abstract"]) > len(canonical.get("abstract") or ""):
            canonical["abstract"] = sec["abstract"]
            canonical["field_provenance"]["abstract"] = sec["raw_id"]
        if sec.get("authors") and not canonical.get("authors"):
            canonical["authors"] = sec["authors"]
            canonical["field_provenance"]["authors"] = sec["raw_id"]
        for kw in sec.get("keywords") or []:
            if kw not in canonical["keywords"]:
                canonical["keywords"].append(kw)

    canonical["field_conflicts"] = field_conflicts

    # Log preprint provenance if a preprint was upgraded into a formally published canonical record
    if preprints_in_cluster and not canonical["is_preprint"]:
        pre = preprints_in_cluster[0]
        canonical["preprint_provenance"] = {
            "upgraded_to_published": True,
            "preprint_raw_id": pre["raw_id"],
            "preprint_source_file": pre["source_file"],
            "preprint_venue": pre.get("venue") or "arXiv/Preprint",
            "preprint_year": pre.get("year"),
            "preprint_arxiv_id": pre.get("arxiv_id") or canonical.get("arxiv_id") or "",
            "preprint_doi": pre.get("doi") or "",
        }
        if pre.get("arxiv_id") and not canonical.get("arxiv_id"):
            canonical["arxiv_id"] = pre["arxiv_id"]
            canonical["field_provenance"]["arxiv_id"] = pre["raw_id"]

    # Clean deterministic citekey (prefer an existing clean BibTeX key from primary if alphanumeric)
    raw_k = primary.get("original_key") or ""
    if raw_k and re.match(r"^[A-Za-z][A-Za-z0-9_\-:]{2,40}$", raw_k) and raw_k not in used_keys:
        canonical["citekey"] = raw_k
        used_keys.add(raw_k)
    else:
        canonical["citekey"] = make_clean_citekey(canonical, used_keys)
    if canonical["citekey"] not in canonical["alias_keys"]:
        canonical["alias_keys"].append(canonical["citekey"])

    decision_log = None
    if len(ranked) > 1:
        decision_log = {
            "canonical_id": canonical["canonical_id"],
            "citekey": canonical["citekey"],
            "winning_raw_id": primary["raw_id"],
            "winning_reason": (
                "Published record prioritized over preprint"
                if canonical["preprint_provenance"]
                else "Highest publication-type & metadata-completeness priority"
            ),
            "merged_raw_ids": canonical["merged_raw_ids"],
            "source_files": canonical["source_files"],
            "bilingual_merged": canonical["bilingual_merged"],
            "preprint_provenance": canonical["preprint_provenance"],
            "field_provenance": canonical["field_provenance"],
            "field_conflicts": field_conflicts,
            "merge_edges": edges,
        }
    return canonical, decision_log


def audit_record_metadata(rec: Dict[str, Any]) -> Dict[str, Any]:
    """Deterministic multi-signal metadata completeness, anomaly detection, and anti-fabrication audit."""
    issues: List[Dict[str, Any]] = []
    missing_required: List[str] = []
    missing_recommended: List[str] = []
    current_year = datetime.datetime.now().year
    has_metadata_anomaly = False

    # 1. Placeholder / fabricated checks
    suspected_fabricated = False
    for field_name in ("title", "venue", "doi_raw", "note"):
        val = str(rec.get(field_name) or "")
        for pat in PLACEHOLDER_PATTERNS:
            if pat.search(val):
                suspected_fabricated = True
                issues.append({
                    "code": "suspected_fabricated_marker",
                    "severity": "error",
                    "field": field_name,
                    "detail": f"Detected placeholder/fabricated indicator in {field_name}: {val!r}",
                })
                break

    # 2. DOI syntax check + DOI-encoded year consistency
    doi_check = validate_doi_syntax(rec.get("doi_raw") or "")
    if doi_check["present"] and not doi_check["valid"]:
        sev = "error" if "placeholder_or_fake_doi" in doi_check["issues"] else "warning"
        if "placeholder_or_fake_doi" in doi_check["issues"]:
            suspected_fabricated = True
        else:
            has_metadata_anomaly = True
        issues.append({
            "code": "invalid_doi_syntax",
            "severity": sev,
            "field": "doi",
            "detail": f"DOI {rec.get('doi_raw')!r} failed syntax validation: {', '.join(doi_check['issues'])}",
        })

    yr = rec.get("year")
    if doi_check["valid"] and yr is not None:
        doi_yr = extract_doi_year(doi_check["normalized"])
        if doi_yr is not None and abs(yr - doi_yr) >= 2:
            has_metadata_anomaly = True
            issues.append({
                "code": "doi_year_mismatch",
                "severity": "warning",
                "field": "year",
                "detail": f"Stated publication year ({yr}) conflicts with DOI-encoded year ({doi_yr}) in {doi_check['normalized']}.",
            })

    # 3. Year sanity
    if yr is not None and (yr < 1800 or yr > current_year + 1):
        has_metadata_anomaly = True
        issues.append({
            "code": "suspicious_year",
            "severity": "warning",
            "field": "year",
            "detail": f"Publication year {yr} is outside plausible range [1800, {current_year + 1}].",
        })

    # 4. Page range sanity (inverted ranges like 120-105, zero start, absurd span)
    rtype = rec.get("ref_type", "other")
    page_check = validate_pages(rec.get("pages") or "", ref_type=rtype)
    if page_check["present"] and not page_check["valid"]:
        has_metadata_anomaly = True
        issues.append({
            "code": "invalid_page_range",
            "severity": "warning",
            "field": "pages",
            "detail": f"Suspicious page range {rec.get('pages')!r}: {', '.join(page_check['issues'])}.",
        })

    # 5. arXiv ID syntax & year consistency
    arxiv_check = validate_arxiv_consistency(rec.get("arxiv_id") or "", yr, bool(rec.get("is_preprint")))
    if arxiv_check["present"] and not arxiv_check["valid"]:
        has_metadata_anomaly = True
        issues.append({
            "code": arxiv_check["issues"][0],
            "severity": "warning",
            "field": "arxiv_id",
            "detail": f"arXiv ID {rec.get('arxiv_id')!r} failed consistency check ({', '.join(arxiv_check['issues'])}; stated year={yr}, arxiv_year={arxiv_check['arxiv_year']}).",
        })

    # 6. Author hygiene (duplicate identical authors or corrupted numeric author strings)
    authors_list = rec.get("authors") or []
    seen_auth_keys: Set[str] = set()
    for a in authors_list:
        afull = (a.get("full") or a.get("family") or "").strip()
        if not afull:
            continue
        anorm = re.sub(r"[^a-z0-9\u4e00-\u9fff]", "", afull.lower())
        if anorm and anorm in seen_auth_keys:
            has_metadata_anomaly = True
            issues.append({
                "code": "duplicate_author_in_entry",
                "severity": "warning",
                "field": "authors",
                "detail": f"Duplicate author {afull!r} listed multiple times in the same entry.",
            })
        seen_auth_keys.add(anorm)
        if not a.get("is_org") and (re.search(r"\d{2,}", afull) or "@" in afull):
            has_metadata_anomaly = True
            issues.append({
                "code": "suspicious_author_format",
                "severity": "warning",
                "field": "authors",
                "detail": f"Suspicious non-name characters in author field: {afull!r}.",
            })

    # 7. Cross-source field conflicts detected during deduplication
    for fc in rec.get("field_conflicts") or []:
        has_metadata_anomaly = True
        issues.append({
            "code": f"cross_source_{fc['field']}_conflict",
            "severity": "warning",
            "field": fc["field"],
            "detail": fc["detail"],
        })

    # 8. Required & recommended fields by ref_type
    if not rec.get("title"):
        missing_required.append("title")
    if not rec.get("authors") and rtype not in ("webpage", "standard"):
        missing_required.append("authors")
    if not rec.get("year") and rtype != "webpage":
        missing_required.append("year")

    if rtype == "journal_article":
        if not rec.get("venue"):
            missing_required.append("venue")
        if not rec.get("volume"):
            missing_recommended.append("volume")
        if not rec.get("pages"):
            missing_recommended.append("pages")
        if not doi_check["valid"]:
            missing_recommended.append("doi")
    elif rtype == "conference_paper":
        if not rec.get("venue"):
            missing_required.append("venue")
        if not rec.get("pages"):
            missing_recommended.append("pages")
    elif rtype in ("book", "book_chapter"):
        if not rec.get("publisher"):
            missing_recommended.append("publisher")
    elif rtype == "thesis":
        if not rec.get("publisher") and not rec.get("venue"):
            missing_recommended.append("institution")
    elif rtype == "preprint":
        if not rec.get("arxiv_id") and not rec.get("url") and not doi_check["valid"]:
            missing_required.append("arxiv_id_or_url")
    elif rtype == "webpage":
        if not rec.get("url"):
            missing_required.append("url")

    for f in missing_required:
        issues.append({
            "code": f"missing_required_{f}",
            "severity": "warning",
            "field": f,
            "detail": f"Missing required bibliographic field '{f}' for {rtype}.",
        })
    for f in missing_recommended:
        issues.append({
            "code": f"missing_recommended_{f}",
            "severity": "info",
            "field": f,
            "detail": f"Missing recommended field '{f}' for {rtype}; confirm against original publication.",
        })

    if suspected_fabricated:
        status = "suspected_fabricated"
    elif missing_required or has_metadata_anomaly or missing_recommended:
        status = "incomplete_metadata"
    else:
        status = "verified_in_input_library"

    return {
        "canonical_id": rec["canonical_id"],
        "citekey": rec["citekey"],
        "title": rec.get("title", ""),
        "verification_status": status,
        "external_verification": "offline_not_queried",
        "doi_validation": doi_check,
        "page_validation": page_check,
        "arxiv_validation": arxiv_check,
        "missing_required_fields": missing_required,
        "missing_recommended_fields": missing_recommended,
        "issues": issues,
        "needs_manual_confirmation": status != "verified_in_input_library",
    }


def process_libraries(
    library_specs: Sequence[Dict[str, Any]],
    work_dir: Path,
    source_pdfs: Optional[Sequence[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    work_dir.mkdir(parents=True, exist_ok=True)
    raw_records: List[Dict[str, Any]] = []
    parse_errors: List[Dict[str, Any]] = []

    raw_counter = 1
    for spec in library_specs:
        p = Path(spec["path"])
        fmt = spec.get("format_hint")
        try:
            parsed = parse_library_file(p, format_hint=fmt)
            if not parsed:
                parse_errors.append({"file": spec.get("relative_path") or p.name, "error": "No reference records found."})
            for rec in parsed:
                rec["raw_id"] = f"raw_{raw_counter:04d}"
                raw_counter += 1
                raw_records.append(rec)
        except Exception as exc:
            parse_errors.append({"file": str(p), "error": str(exc)})

    # Optional text harvest from source PDFs (stored separately as evidence context, never fabricating records)
    pdf_evidence: List[Dict[str, Any]] = []
    for pdf_spec in source_pdfs or []:
        p = Path(pdf_spec["path"])
        if p.exists():
            res = extract_pdf_text(p, max_pages=10)
            pdf_evidence.append({
                "file": pdf_spec.get("relative_path") or p.name,
                "ok": res["ok"],
                "engine": res["engine"],
                "page_count": res["page_count"],
                "excerpt": res.get("text", "")[:4000],
            })

    # Union-Find deduplication
    n = len(raw_records)
    parent = list(range(n))
    doi_checks = [validate_doi_syntax(r["doi_raw"]) for r in raw_records]
    cluster_dois = [{c["normalized"]} if c["valid"] else set() for c in doi_checks]

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    cluster_edges: Dict[Tuple[int, int], Dict[str, Any]] = {}
    rejected_near_duplicates: List[Dict[str, Any]] = []

    for i in range(n):
        for j in range(i + 1, n):
            ev = evaluate_pair(raw_records[i], raw_records[j])
            if ev.get("merge"):
                left, right = find(i), find(j)
                combined_dois = cluster_dois[left] | cluster_dois[right]
                if len(combined_dois) > 1:
                    rejected_near_duplicates.append({
                        "raw_id_a": raw_records[i]["raw_id"],
                        "raw_id_b": raw_records[j]["raw_id"],
                        "title_a": raw_records[i].get("title", ""),
                        "title_b": raw_records[j].get("title", ""),
                        "reason": "distinct_dois_in_clusters",
                        "signals": {"cluster_dois": sorted(combined_dois)},
                        "explanation": "Joining these clusters would combine distinct valid DOIs.",
                    })
                    continue
                if left != right:
                    parent[right] = left
                    cluster_dois[left] = combined_dois
                cluster_edges[(i, j)] = {
                    "raw_id_a": raw_records[i]["raw_id"],
                    "raw_id_b": raw_records[j]["raw_id"],
                    "rule": ev["rule"],
                    "confidence": ev["confidence"],
                    "bilingual_merge": ev.get("bilingual_merge", False),
                    "preprint_upgrade": ev.get("preprint_upgrade", False),
                    "signals": ev.get("signals", {}),
                    "explanation": ev.get("explanation", ""),
                }
            elif ev.get("near_duplicate_rejected"):
                rejected_near_duplicates.append({
                    "raw_id_a": raw_records[i]["raw_id"],
                    "raw_id_b": raw_records[j]["raw_id"],
                    "title_a": raw_records[i].get("title", ""),
                    "title_b": raw_records[j].get("title", ""),
                    "reason": ev["reason"],
                    "signals": ev.get("signals", {}),
                    "explanation": ev.get("explanation", ""),
                })

    groups: Dict[int, List[int]] = {}
    for idx in range(n):
        groups.setdefault(find(idx), []).append(idx)

    canonical_records: List[Dict[str, Any]] = []
    merged_clusters: List[Dict[str, Any]] = []
    metadata_audits: List[Dict[str, Any]] = []
    used_keys: Set[str] = set()

    for c_idx, (_, indices) in enumerate(sorted(groups.items(), key=lambda kv: kv[1][0]), 1):
        cluster_recs = [raw_records[idx] for idx in indices]
        idx_set = set(indices)
        edges = [e for (i, j), e in cluster_edges.items() if i in idx_set and j in idx_set]
        canon, dec = merge_cluster(cluster_recs, edges, used_keys, c_idx)
        audit = audit_record_metadata(canon)
        canon["verification_status"] = audit["verification_status"]
        canon["external_verification"] = audit["external_verification"]
        canon["metadata_issues"] = audit["issues"]
        canonical_records.append(canon)
        metadata_audits.append(audit)
        if dec:
            merged_clusters.append(dec)

    raw_snapshot = {
        "schema_version": "1.0",
        "generated_at": utc_now_iso(),
        "input_files": [s.get("relative_path") or Path(s["path"]).name for s in library_specs],
        "raw_count": len(raw_records),
        "parse_errors": parse_errors,
        "records": raw_records,
        "source_pdf_evidence": pdf_evidence,
    }
    canonical_payload = {
        "schema_version": "1.0",
        "generated_at": utc_now_iso(),
        "raw_count": len(raw_records),
        "canonical_count": len(canonical_records),
        "duplicates_removed": len(raw_records) - len(canonical_records),
        "records": canonical_records,
    }
    dedup_decisions = {
        "schema_version": "1.0",
        "generated_at": utc_now_iso(),
        "summary": {
            "raw_records": len(raw_records),
            "canonical_records": len(canonical_records),
            "merged_clusters_count": len(merged_clusters),
            "duplicates_collapsed": len(raw_records) - len(canonical_records),
            "preprint_upgrades_count": sum(1 for c in merged_clusters if c.get("preprint_provenance")),
            "bilingual_merges_count": sum(1 for c in merged_clusters if c.get("bilingual_merged")),
            "rejected_near_duplicates_count": len(rejected_near_duplicates),
        },
        "merged_clusters": merged_clusters,
        "rejected_near_duplicates": rejected_near_duplicates,
    }
    anomaly_codes = {
        "invalid_doi_syntax", "doi_year_mismatch", "suspicious_year", "invalid_page_range",
        "invalid_arxiv_syntax", "invalid_arxiv_month", "arxiv_year_mismatch",
        "published_year_precedes_arxiv", "duplicate_author_in_entry", "suspicious_author_format",
    }
    anomalies_count = sum(
        1
        for a in metadata_audits
        for iss in a.get("issues", [])
        if iss["code"] in anomaly_codes or iss["code"].startswith("cross_source_")
    )
    cross_source_conflicts_count = sum(
        len(c.get("field_conflicts") or [])
        for c in merged_clusters
    )
    metadata_audit_payload = {
        "schema_version": "2.0",
        "generated_at": utc_now_iso(),
        "external_verification_policy": "offline_only_no_fabricated_online_checks",
        "summary": {
            "total_canonical": len(metadata_audits),
            "verified_in_input_library": sum(1 for a in metadata_audits if a["verification_status"] == "verified_in_input_library"),
            "incomplete_metadata": sum(1 for a in metadata_audits if a["verification_status"] == "incomplete_metadata"),
            "suspected_fabricated": sum(1 for a in metadata_audits if a["verification_status"] == "suspected_fabricated"),
            "anomalies_detected": anomalies_count,
            "cross_source_conflicts": cross_source_conflicts_count,
            "needs_manual_confirmation": sum(1 for a in metadata_audits if a["needs_manual_confirmation"]),
        },
        "records": metadata_audits,
    }

    write_json_atomic(work_dir / "library_raw_snapshot.json", raw_snapshot)
    write_json_atomic(work_dir / "library_canonical.json", canonical_payload)
    write_json_atomic(work_dir / "dedup_decisions.json", dedup_decisions)
    write_json_atomic(work_dir / "metadata_audit.json", metadata_audit_payload)

    return {
        "raw_count": len(raw_records),
        "canonical_count": len(canonical_records),
        "dedup_summary": dedup_decisions["summary"],
        "metadata_summary": metadata_audit_payload["summary"],
        "parse_errors": parse_errors,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Parse multi-format reference libraries, deduplicate, and audit metadata.")
    parser.add_argument("--work-dir", type=Path, default=Path("/app/work"))
    parser.add_argument("--inputs", type=Path, nargs="*", default=None, help="Explicit library files (overrides manifest.json)")
    args = parser.parse_args()

    work_dir = args.work_dir.resolve()
    manifest_path = work_dir / "manifest.json"
    source_pdfs: List[Dict[str, Any]] = []

    if args.inputs:
        lib_specs = [{"path": str(p.resolve()), "relative_path": p.name, "format_hint": None} for p in args.inputs]
    elif manifest_path.exists():
        manifest = read_json(manifest_path)
        lib_specs = manifest.get("libraries", [])
        source_pdfs = manifest.get("source_pdfs", [])
    else:
        raise SystemExit("ERROR: Provide --inputs or run case_bootstrap.py first to generate manifest.json.")

    summary = process_libraries(lib_specs, work_dir, source_pdfs=source_pdfs)
    print(json.dumps({"ok": True, **summary}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
