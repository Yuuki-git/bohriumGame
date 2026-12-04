#!/usr/bin/env python3
"""Deterministic citation synchronization, atomic renumbering, and publication-grade bibliography formatter."""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse
import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

from common import (
    BIBTEX_TYPE_MAP,
    CSL_TYPE_MAP,
    GBT_TYPE_CODE,
    RIS_TYPE_MAP,
    has_cjk,
    is_chinese_record,
    normalize_doi,
    normalize_title,
    normalize_whitespace,
    read_json,
    read_text,
    surname_to_latin_key,
    utc_now_iso,
    validate_doi_syntax,
    write_json_atomic,
    write_text_atomic,
)
from analyze_manuscript_citations import (
    APPENDIX_HEADING_RE,
    REF_HEADING_RE,
    extract_citations_from_text,
    load_manuscript_blocks,
    match_author_year_to_canonical,
    match_parsed_ref_to_canonical,
    score_claim_alignment,
    split_sentences_with_spans,
)


# ---------------------------------------------------------------------------
# Author & Bibliography Formatting (GB/T 7714-2015, APA 7, IEEE, Nature, Vancouver)
# ---------------------------------------------------------------------------

def _select_record_lang_view(rec: Dict[str, Any], target_style: str, prefer_zh: bool) -> Dict[str, Any]:
    """Select appropriate language fields for bilingual-merged records without mutating canonical data."""
    view = dict(rec)
    if rec.get("bilingual_merged"):
        if target_style.startswith("gbt7714") and prefer_zh and rec.get("title_zh"):
            view["title"] = rec["title_zh"]
            if rec.get("authors_zh"):
                view["authors"] = rec["authors_zh"]
            if rec.get("venue_zh"):
                view["venue"] = rec["venue_zh"]
            view["language"] = "zh"
        elif not target_style.startswith("gbt7714") and rec.get("title_en"):
            view["title"] = rec["title_en"]
            if rec.get("authors_en"):
                view["authors"] = rec["authors_en"]
            if rec.get("venue_en"):
                view["venue"] = rec["venue_en"]
            view["language"] = "en"
    return view


def _fmt_author_gbt(a: Dict[str, Any]) -> str:
    if a.get("is_org"):
        return a.get("full") or a.get("family") or ""
    if a.get("is_cjk") or has_cjk(a.get("full") or ""):
        return (a.get("full") or (a.get("family", "") + a.get("given", ""))).replace(" ", "")
    fam = (a.get("family") or "").upper()
    init = " ".join(list(a.get("initials") or ""))
    return f"{fam} {init}".strip() if init else fam


def _fmt_authors_gbt(authors: Sequence[Dict[str, Any]], is_zh: bool, with_dot_on_etal: bool = False) -> str:
    if not authors:
        return "佚名" if is_zh else "ANONYMOUS"
    shown = [_fmt_author_gbt(a) for a in authors[:3]]
    if len(authors) > 3:
        shown.append("等" if is_zh else ("et al." if with_dot_on_etal else "et al"))
    return ", ".join(shown)


def _fmt_author_apa(a: Dict[str, Any]) -> str:
    if a.get("is_org"):
        return a.get("full") or a.get("family") or ""
    if a.get("is_cjk") or has_cjk(a.get("full") or ""):
        return (a.get("full") or "").replace(" ", "")
    fam = a.get("family") or ""
    inits = " ".join(f"{ch}." for ch in (a.get("initials") or ""))
    return f"{fam}, {inits}".strip(", ") if inits else fam


def _fmt_authors_apa(authors: Sequence[Dict[str, Any]]) -> str:
    if not authors:
        return "Anonymous"
    formatted = [_fmt_author_apa(a) for a in authors]
    if len(formatted) == 1:
        return formatted[0]
    if len(formatted) <= 20:
        return ", ".join(formatted[:-1]) + ", & " + formatted[-1]
    return ", ".join(formatted[:19]) + ", ... " + formatted[-1]


def _fmt_author_ieee(a: Dict[str, Any]) -> str:
    if a.get("is_org"):
        return a.get("full") or a.get("family") or ""
    if a.get("is_cjk") or has_cjk(a.get("full") or ""):
        return (a.get("full") or "").replace(" ", "")
    fam = a.get("family") or ""
    inits = " ".join(f"{ch}." for ch in (a.get("initials") or ""))
    return f"{inits} {fam}".strip() if inits else fam


def _fmt_authors_ieee(authors: Sequence[Dict[str, Any]]) -> str:
    if not authors:
        return "Anonymous"
    if len(authors) > 6:
        return f"{_fmt_author_ieee(authors[0])} *et al.*"
    formatted = [_fmt_author_ieee(a) for a in authors]
    if len(formatted) == 1:
        return formatted[0]
    if len(formatted) == 2:
        return f"{formatted[0]} and {formatted[1]}"
    return ", ".join(formatted[:-1]) + ", and " + formatted[-1]


def _fmt_authors_nature(authors: Sequence[Dict[str, Any]]) -> str:
    if not authors:
        return "Anonymous."
    if len(authors) > 5:
        return f"{_fmt_author_apa(authors[0])} *et al.*"
    formatted = [_fmt_author_apa(a) for a in authors]
    if len(formatted) == 1:
        return formatted[0]
    return ", ".join(formatted[:-1]) + " & " + formatted[-1]


def _fmt_author_vancouver(a: Dict[str, Any]) -> str:
    if a.get("is_org"):
        return a.get("full") or a.get("family") or ""
    if a.get("is_cjk") or has_cjk(a.get("full") or ""):
        return (a.get("full") or "").replace(" ", "")
    fam = a.get("family") or ""
    inits = a.get("initials") or ""
    return f"{fam} {inits}".strip() if inits else fam


def _fmt_authors_vancouver(authors: Sequence[Dict[str, Any]]) -> str:
    if not authors:
        return "Anonymous"
    if len(authors) > 6:
        return ", ".join(_fmt_author_vancouver(a) for a in authors[:6]) + ", et al"
    return ", ".join(_fmt_author_vancouver(a) for a in authors)


def _en_dash_pages(pages: str) -> str:
    return re.sub(r"\s*-\s*", "–", pages or "")


def _clean_trailing_dot(text: str) -> str:
    return re.sub(r"\.\.+", ".", text.strip())


def format_reference_entry(
    rec: Dict[str, Any],
    style: str,
    number: Optional[int] = None,
    year_suffix: str = "",
    prefer_zh_bilingual: bool = True,
) -> str:
    """Format a canonical bibliographic record into publication-grade text for target style."""
    v = _select_record_lang_view(rec, style, prefer_zh_bilingual)
    is_zh = is_chinese_record(v)
    rtype = v.get("ref_type", "other")
    title = (v.get("title") or "[Untitled]").rstrip(".")
    venue = (v.get("venue") or "").rstrip(".")
    year_str = f"{v['year']}{year_suffix}" if v.get("year") else ("n.d." if not is_zh else "出版年不详")
    vol = v.get("volume") or ""
    issue = v.get("issue") or ""
    pages = v.get("pages") or ""
    publisher = v.get("publisher") or ""
    place = v.get("place") or ""
    doi_check = validate_doi_syntax(v.get("doi_raw") or v.get("doi") or "")
    doi = doi_check["normalized"] if doi_check["valid"] else ""
    arxiv_id = v.get("arxiv_id") or ""
    url = v.get("url") or ""

    # --- GB/T 7714-2015 (Sequential Numeric & Author-Year) ---
    if style in ("gbt7714_numeric", "gbt7714_author_year"):
        authors_str = _fmt_authors_gbt(v.get("authors") or [], is_zh=is_zh, with_dot_on_etal=(style == "gbt7714_author_year"))
        raw_type_l = str(v.get("raw_type") or "").strip().lower()
        code = GBT_TYPE_CODE.get(rtype, "Z")
        if rtype == "journal_article" and (raw_type_l == "j/ol" or (url and not vol and not pages)):
            code = "J/OL"
        prefix = f"[{number}] " if (style == "gbt7714_numeric" and number is not None) else ""
        head = f"{authors_str}, {year_str}. " if style == "gbt7714_author_year" else f"{authors_str}. "

        if rtype == "journal_article":
            vol_issue = f"{vol}({issue})" if (vol and issue) else (vol if vol else (f"({issue})" if issue else ""))
            if style == "gbt7714_author_year":
                loc = ", ".join(p for p in [venue, vol_issue] if p)
            else:
                loc = ", ".join(p for p in [venue, year_str, vol_issue] if p)
            if pages:
                loc = f"{loc}: {pages}" if loc else pages
            body = f"{head}{title}[{code}]. {loc}." if loc else f"{head}{title}[{code}]."
            if code == "J/OL" and url:
                body += f" {url}."
            if doi:
                body += f" DOI: {doi}."
        elif rtype == "conference_paper":
            pub_part = ": ".join(p for p in [place, publisher] if p)
            tail_parts = [p for p in [pub_part, year_str if style != "gbt7714_author_year" else ""] if p]
            tail = ", ".join(tail_parts)
            if pages:
                tail = f"{tail}: {pages}" if tail else pages
            venue_seg = f"//{venue}" if venue else ""
            body = f"{head}{title}[{code}]{venue_seg}. {tail}." if tail else f"{head}{title}[{code}]{venue_seg}."
            if doi:
                body += f" DOI: {doi}."
        elif rtype == "book_chapter":
            pub_part = ": ".join(p for p in [place, publisher] if p)
            tail = ", ".join(p for p in [pub_part, year_str if style != "gbt7714_author_year" else ""] if p)
            if pages:
                tail = f"{tail}: {pages}" if tail else pages
            venue_seg = f"//{venue}" if venue else ""
            body = f"{head}{title}[{code}]{venue_seg}. {tail}." if tail else f"{head}{title}[{code}]{venue_seg}."
            if doi:
                body += f" DOI: {doi}."
        elif rtype == "book":
            pub_part = ": ".join(p for p in [place, publisher] if p)
            tail = ", ".join(p for p in [pub_part, year_str if style != "gbt7714_author_year" else ""] if p)
            if pages:
                tail = f"{tail}: {pages}" if tail else pages
            body = f"{head}{title}[{code}]. {tail}." if tail else f"{head}{title}[{code}]."
            if doi:
                body += f" DOI: {doi}."
        elif rtype == "thesis":
            inst = publisher or venue
            loc = ": ".join(p for p in [place, inst] if p)
            tail = ", ".join(p for p in [loc, year_str if style != "gbt7714_author_year" else ""] if p)
            body = f"{head}{title}[{code}]. {tail}." if tail else f"{head}{title}[{code}]."
        elif rtype in ("report", "standard", "patent"):
            inst = publisher or venue
            loc = ": ".join(p for p in [place, inst] if p)
            tail = ", ".join(p for p in [loc, year_str if style != "gbt7714_author_year" else ""] if p)
            body = f"{head}{title}[{code}]. {tail}." if tail else f"{head}{title}[{code}]."
            if doi:
                body += f" DOI: {doi}."
        elif rtype in ("preprint", "webpage"):
            locator = f"https://arxiv.org/abs/{arxiv_id}" if (arxiv_id and not url) else (url or (f"https://doi.org/{doi}" if doi else ""))
            date_tag = f"({year_str})" if style != "gbt7714_author_year" else ""
            pre_tag = f"arXiv:{arxiv_id}" if arxiv_id else venue
            parts = [p for p in [pre_tag, date_tag, locator] if p]
            body = f"{head}{title}[{code}]. " + ". ".join(parts) + "."
        else:
            tail = ", ".join(p for p in [venue or publisher, year_str if style != "gbt7714_author_year" else ""] if p)
            body = f"{head}{title}[{code}]. {tail}." if tail else f"{head}{title}[{code}]."
            if doi:
                body += f" DOI: {doi}."

        # Enforce uniform GB/T 7714 half-width bibliographic separator punctuation
        body = _clean_trailing_dot(body)
        return f"{prefix}{body}"

    # --- APA 7th Edition ---
    if style == "apa7":
        authors_str = _fmt_authors_apa(v.get("authors") or [])
        doi_url = f"https://doi.org/{doi}" if doi else (f"https://arxiv.org/abs/{arxiv_id}" if arxiv_id else url)
        p_en = _en_dash_pages(pages)
        if rtype == "journal_article":
            vol_str = f"*{vol}*" if vol else ""
            if vol_str and issue:
                vol_str = f"{vol_str}({issue})"
            elif issue:
                vol_str = f"({issue})"
            source_parts = [p for p in [f"*{venue}*" if venue else "", vol_str, p_en] if p]
            source = ", ".join(source_parts)
            entry = f"{authors_str} ({year_str}). {title}. {source}."
        elif rtype == "conference_paper":
            in_proc = f"In *{venue}*" if venue else ""
            if p_en:
                in_proc += f" (pp. {p_en})"
            pub_seg = f" {publisher}." if publisher else ""
            entry = f"{authors_str} ({year_str}). {title}. {in_proc}.{pub_seg}"
        elif rtype == "book":
            pub_seg = f" {publisher}." if publisher else ""
            entry = f"{authors_str} ({year_str}). *{title}*.{pub_seg}"
        elif rtype == "preprint":
            src = f"arXiv preprint arXiv:{arxiv_id}" if arxiv_id else (venue or "Preprint")
            entry = f"{authors_str} ({year_str}). *{title}*. {src}."
        else:
            src = f"*{venue}*" if venue else publisher
            entry = f"{authors_str} ({year_str}). {title}. {src}." if src else f"{authors_str} ({year_str}). {title}."
        entry = _clean_trailing_dot(entry)
        if doi_url:
            entry = f"{entry} {doi_url}"
        return entry

    # --- IEEE ---
    if style == "ieee":
        prefix = f"[{number}] " if number is not None else ""
        authors_str = _fmt_authors_ieee(v.get("authors") or [])
        p_en = _en_dash_pages(pages)
        if rtype == "journal_article":
            bits = [f'"{title},"']
            if venue:
                bits.append(f"*{venue}*")
            if vol:
                bits.append(f"vol. {vol}")
            if issue:
                bits.append(f"no. {issue}")
            if p_en:
                bits.append(f"pp. {p_en}")
            if v.get("year"):
                bits.append(str(v["year"]))
            if doi:
                bits.append(f"doi: {doi}")
            body = f"{authors_str}, " + ", ".join(bits) + "."
        elif rtype == "conference_paper":
            bits = [f'"{title},"']
            if venue:
                bits.append(f"in *{venue}*")
            if v.get("year"):
                bits.append(str(v["year"]))
            if p_en:
                bits.append(f"pp. {p_en}")
            if doi:
                bits.append(f"doi: {doi}")
            body = f"{authors_str}, " + ", ".join(bits) + "."
        elif rtype == "book":
            bits = [f"*{title}*"]
            if place:
                bits.append(place)
            if publisher:
                bits.append(publisher)
            if v.get("year"):
                bits.append(str(v["year"]))
            if doi:
                bits.append(f"doi: {doi}")
            body = f"{authors_str}, " + ", ".join(bits) + "."
        elif rtype == "preprint":
            tag = f"arXiv preprint arXiv:{arxiv_id}" if arxiv_id else (venue or "preprint")
            body = f'{authors_str}, "{title}," {tag}, {year_str}.'
        else:
            body = f'{authors_str}, "{title}," {venue or publisher}, {year_str}.'
        return f"{prefix}{_clean_trailing_dot(body)}"

    # --- Nature ---
    if style == "nature":
        prefix = f"{number}. " if number is not None else ""
        authors_str = _fmt_authors_nature(v.get("authors") or [])
        sep = " " if authors_str.endswith(".") or authors_str.endswith(".*") else ". "
        p_en = _en_dash_pages(pages)
        if rtype == "journal_article":
            vol_str = f"**{vol}**" if vol else ""
            loc = ", ".join(p for p in [vol_str, p_en] if p)
            venue_part = f"*{venue}* {loc}".strip() if venue else loc
            body = f"{authors_str}{sep}{title}. {venue_part} ({year_str})."
        elif rtype == "preprint":
            src = f"Preprint at https://arxiv.org/abs/{arxiv_id}" if arxiv_id else (f"Preprint at {venue}" if venue else "Preprint")
            body = f"{authors_str}{sep}{title}. {src} ({year_str})."
        else:
            src = f"*{venue}*" if venue else publisher
            body = f"{authors_str}{sep}{title}. {src} ({year_str})." if src else f"{authors_str}{sep}{title} ({year_str})."
        body = _clean_trailing_dot(body)
        if doi:
            body += f" https://doi.org/{doi}"
        return f"{prefix}{body}"

    # --- Vancouver ---
    prefix = f"{number}. " if number is not None else ""
    authors_str = _fmt_authors_vancouver(v.get("authors") or [])
    if rtype == "journal_article":
        vi = f"{vol}({issue})" if (vol and issue) else vol
        vip = f"{year_str};{vi}:{pages}" if (vi and pages) else (f"{year_str};{vi}" if vi else year_str)
        body = f"{authors_str}. {title}. {venue}. {vip}."
    elif rtype == "preprint":
        src = f"arXiv:{arxiv_id}" if arxiv_id else (venue or "Preprint")
        body = f"{authors_str}. {title}. {src}. {year_str}."
    else:
        body = f"{authors_str}. {title}. {venue or publisher}. {year_str}."
    body = _clean_trailing_dot(body)
    if doi:
        body += f" doi:{doi}"
    return f"{prefix}{body}"


# ---------------------------------------------------------------------------
# Structured Library Exports (.bib, .ris, .csl.json)
# ---------------------------------------------------------------------------

def export_bibtex(records: Sequence[Dict[str, Any]]) -> str:
    blocks: List[str] = []
    for rec in records:
        btype = BIBTEX_TYPE_MAP.get(rec.get("ref_type", "other"), "misc")
        key = rec["citekey"]
        fields: Dict[str, Any] = {}
        authors = rec.get("authors") or []
        if authors:
            fields["author"] = " and ".join(
                f"{{{a['full']}}}" if a.get("is_org") else (a["full"] if a.get("is_cjk") else f"{a['family']}, {a['given']}".strip(", "))
                for a in authors
            )
        for field in ("title", "alt_title"):
            if rec.get(field):
                fields[field] = rec[field]
        if rec.get("venue"):
            vfield = "booktitle" if btype in ("inproceedings", "incollection") else ("school" if btype == "phdthesis" else "journal")
            fields[vfield] = rec["venue"]
        for bib_field, record_field in (
            ("year", "year"), ("volume", "volume"), ("number", "issue"),
            ("publisher", "publisher"), ("address", "place"),
        ):
            if rec.get(record_field):
                fields[bib_field] = rec[record_field]
        if rec.get("pages"):
            fields["pages"] = rec["pages"].replace("-", "--")
        doi_ok = validate_doi_syntax(rec.get("doi_raw") or rec.get("doi") or "")
        if doi_ok["valid"]:
            fields["doi"] = doi_ok["normalized"]
        if rec.get("arxiv_id"):
            fields["eprint"] = rec["arxiv_id"]
            fields["archivePrefix"] = "arXiv"
        if rec.get("url"):
            fields["url"] = rec["url"]
        if rec.get("language"):
            fields["language"] = rec["language"]
        notes = []
        if rec.get("note"):
            notes.append(rec["note"])
        if rec.get("preprint_provenance"):
            pp = rec["preprint_provenance"]
            notes.append(f"Consolidated from preprint {pp.get('preprint_arxiv_id') or pp.get('preprint_raw_id')}")
        if notes:
            fields["note"] = "; ".join(notes)
        lines = [f"@{btype}{{{key},"]
        for field, value in fields.items():
            escaped = re.sub(r"(?<!\\)[%&#_]", r"\\\g<0>", str(value))
            lines.append(f"  {field} = {{{escaped}}},")
        lines.append("}")
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks) + ("\n" if blocks else "")


_LATEX_ESCAPE_TABLE = str.maketrans({
    "\\": r"\textbackslash{}", "{": r"\{", "}": r"\}", "%": r"\%",
    "&": r"\&", "#": r"\#", "_": r"\_", "$": r"\$",
    "~": r"\textasciitilde{}", "^": r"\textasciicircum{}",
})


def _latex_reference_text(formatted: str) -> str:
    # The bibliography environment supplies its own entry numbers.
    formatted = re.sub(r"^(?:\[\d+\]|\d+\.)\s+", "", formatted)
    escaped = formatted.translate(_LATEX_ESCAPE_TABLE)
    return re.sub(
        r"(\*{1,2})([^*\n]+)\1",
        lambda m: (r"\textbf{" if m.group(1) == "**" else r"\emph{") + m.group(2) + "}",
        escaped,
    )


def export_ris(records: Sequence[Dict[str, Any]]) -> str:
    blocks: List[str] = []
    for rec in records:
        lines = [f"TY  - {RIS_TYPE_MAP.get(rec.get('ref_type', 'other'), 'GEN')}"]
        lines.append(f"ID  - {rec['citekey']}")
        if rec.get("title"):
            lines.append(f"TI  - {rec['title']}")
        if rec.get("alt_title"):
            lines.append(f"TT  - {rec['alt_title']}")
        for a in rec.get("authors") or []:
            lines.append(f"AU  - {a.get('full') or a.get('family')}")
        if rec.get("venue"):
            lines.append(f"JO  - {rec['venue']}")
        if rec.get("year"):
            lines.append(f"PY  - {rec['year']}")
        if rec.get("volume"):
            lines.append(f"VL  - {rec['volume']}")
        if rec.get("issue"):
            lines.append(f"IS  - {rec['issue']}")
        if rec.get("pages"):
            parts = rec["pages"].split("-", 1)
            lines.append(f"SP  - {parts[0].strip()}")
            if len(parts) > 1 and parts[1].strip():
                lines.append(f"EP  - {parts[1].strip()}")
        if rec.get("publisher"):
            lines.append(f"PB  - {rec['publisher']}")
        if rec.get("place"):
            lines.append(f"CY  - {rec['place']}")
        doi_ok = validate_doi_syntax(rec.get("doi_raw") or rec.get("doi") or "")
        if doi_ok["valid"]:
            lines.append(f"DO  - {doi_ok['normalized']}")
        if rec.get("url"):
            lines.append(f"UR  - {rec['url']}")
        if rec.get("abstract"):
            lines.append(f"AB  - {rec['abstract']}")
        if rec.get("language"):
            lines.append(f"LA  - {rec['language']}")
        for kw in rec.get("keywords") or []:
            lines.append(f"KW  - {kw}")
        lines.append("ER  - ")
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks) + ("\n" if blocks else "")


def export_csl_json(records: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    items: List[Dict[str, Any]] = []
    for rec in records:
        item: Dict[str, Any] = {
            "id": rec["citekey"],
            "type": CSL_TYPE_MAP.get(rec.get("ref_type", "other"), "document"),
            "title": rec.get("title") or "",
        }
        if rec.get("alt_title"):
            item["title-short"] = rec["alt_title"]
        authors = []
        for a in rec.get("authors") or []:
            if a.get("is_org"):
                authors.append({"literal": a.get("full") or a.get("family")})
            elif a.get("is_cjk"):
                authors.append({"family": a.get("family"), "given": a.get("given")})
            else:
                authors.append({"family": a.get("family"), "given": a.get("given")})
        if authors:
            item["author"] = authors
        if rec.get("venue"):
            item["container-title"] = rec["venue"]
        if rec.get("year"):
            item["issued"] = {"date-parts": [[rec["year"]]]}
        if rec.get("volume"):
            item["volume"] = rec["volume"]
        if rec.get("issue"):
            item["issue"] = rec["issue"]
        if rec.get("pages"):
            item["page"] = rec["pages"]
        if rec.get("publisher"):
            item["publisher"] = rec["publisher"]
        if rec.get("place"):
            item["publisher-place"] = rec["place"]
        doi_ok = validate_doi_syntax(rec.get("doi_raw") or rec.get("doi") or "")
        if doi_ok["valid"]:
            item["DOI"] = doi_ok["normalized"]
        if rec.get("url"):
            item["URL"] = rec["url"]
        if rec.get("abstract"):
            item["abstract"] = rec["abstract"]
        if rec.get("language"):
            item["language"] = rec["language"]
        items.append(item)
    return items


# ---------------------------------------------------------------------------
# In-text Marker Formatting & Range Compression
# ---------------------------------------------------------------------------

def compress_numeric_runs(nums: Sequence[int]) -> List[Tuple[int, int]]:
    unique = sorted(set(nums))
    if not unique:
        return []
    runs: List[Tuple[int, int]] = []
    start = prev = unique[0]
    for n in unique[1:]:
        if n == prev + 1:
            prev = n
        else:
            runs.append((start, prev))
            start = prev = n
    runs.append((start, prev))
    return runs


def format_numeric_marker(nums: Sequence[int], style: str, notation: str) -> str:
    runs = compress_numeric_runs(nums)
    if not runs:
        return ""

    if style == "ieee" and notation == "bracket_numeric":
        parts = []
        for s, e in runs:
            if e - s >= 2:
                parts.append(f"[{s}]–[{e}]")
            elif e == s + 1:
                parts.append(f"[{s}], [{e}]")
            else:
                parts.append(f"[{s}]")
        return ", ".join(parts)

    dash = "–" if style == "nature" else "-"
    sep = "," if style == "nature" else ", "
    parts = []
    for s, e in runs:
        if e - s >= 2:
            parts.append(f"{s}{dash}{e}")
        elif e == s + 1:
            parts.append(f"{s}{sep}{e}")
        else:
            parts.append(str(s))
    inner = sep.join(parts)

    if notation == "superscript_numeric":
        if style == "nature":
            return f"<sup>{inner}</sup>"
        return f"^[{inner}]"
    if notation == "footnote":
        return "".join(f"[^{n}]" for n in sorted(set(nums)))
    return f"[{inner}]"


def _author_display_part(rec: Dict[str, Any], style: str, prefer_zh: bool, narrative: bool = False) -> str:
    v = _select_record_lang_view(rec, style, prefer_zh)
    is_zh = is_chinese_record(v) and style.startswith("gbt7714")
    authors = v.get("authors") or []

    def disp(a: Dict[str, Any]) -> str:
        if a.get("is_org") or a.get("is_cjk") or has_cjk(a.get("full") or ""):
            return (a.get("full") or a.get("family") or "").replace(" ", "")
        return a.get("family") or a.get("full") or "Anon"

    if not authors:
        return "佚名" if is_zh else "Anonymous"
    if len(authors) == 1:
        return disp(authors[0])
    if len(authors) == 2:
        joiner = "和" if is_zh else (" and " if narrative else " & ")
        return f"{disp(authors[0])}{joiner}{disp(authors[1])}"
    return f"{disp(authors[0])}等" if is_zh else f"{disp(authors[0])} et al."


def _author_year_label(rec: Dict[str, Any], style: str, year_suffix: str, prefer_zh: bool) -> str:
    v = _select_record_lang_view(rec, style, prefer_zh)
    yr = f"{v['year']}{year_suffix}" if v.get("year") else "n.d."
    a_part = _author_display_part(rec, style, prefer_zh=prefer_zh, narrative=False)
    return f"{a_part}, {yr}"


def _author_year_narrative(rec: Dict[str, Any], style: str, year_suffix: str, prefer_zh: bool) -> str:
    v = _select_record_lang_view(rec, style, prefer_zh)
    yr = f"{v['year']}{year_suffix}" if v.get("year") else "n.d."
    a_part = _author_display_part(rec, style, prefer_zh=prefer_zh, narrative=True)
    return f"{a_part} ({yr})"


# ---------------------------------------------------------------------------
# Section Reordering & Atomic Block Rewriting
# ---------------------------------------------------------------------------

def _reorder_blocks_by_sections(blocks: List[Dict[str, Any]], section_order: Sequence[str]) -> List[Dict[str, Any]]:
    if not section_order:
        return blocks
    # Group blocks by level-2 heading (## Heading or \section{Heading})
    preamble: List[Dict[str, Any]] = []
    sections: List[Tuple[str, List[Dict[str, Any]]]] = []
    postamble: List[Dict[str, Any]] = []
    current_key: Optional[str] = None
    current_list: List[Dict[str, Any]] = []

    for b in blocks:
        if b["section_zone"] in ("references", "appendix", "footnotes"):
            if current_key is not None:
                sections.append((current_key, current_list))
                current_key = None
                current_list = []
            postamble.append(b)
            continue
        is_sec_head = (
            b["type"] == "heading"
            and (re.match(r"^##\s+", b["text"].strip()) or re.match(r"^\\section\*?\{", b["text"].strip()))
        )
        if is_sec_head:
            if current_key is not None:
                sections.append((current_key, current_list))
            current_key = b["text"].strip()
            current_list = [b]
        elif current_key is None:
            preamble.append(b)
        else:
            current_list.append(b)
    if current_key is not None:
        sections.append((current_key, current_list))

    def norm_head(h: str) -> str:
        s = re.sub(r"^(?:#{1,4}\s*|\\section\*?\{)", "", h.strip()).rstrip("}")
        return normalize_whitespace(s).lower()

    ordered_sections: List[Tuple[str, List[Dict[str, Any]]]] = []
    used: Set[int] = set()
    for target in section_order:
        tn = norm_head(target)
        for idx, (hk, hblocks) in enumerate(sections):
            if idx not in used and (norm_head(hk) == tn or tn in norm_head(hk)):
                ordered_sections.append((hk, hblocks))
                used.add(idx)
                break
    for idx, sec in enumerate(sections):
        if idx not in used:
            ordered_sections.append(sec)

    rebuilt = list(preamble)
    for _, hblocks in ordered_sections:
        rebuilt.extend(hblocks)
    rebuilt.extend(postamble)
    return rebuilt


def _cleanup_punctuation_spacing(text: str) -> str:
    text = re.sub(r"[ \t]{2,}", " ", text)
    text = re.sub(r"\s+([,.;:!?。，；：！？])", r"\1", text)
    return text.strip()


def _insert_token_in_text(text: str, token: str, op: Dict[str, Any], is_zh_doc: bool) -> Tuple[str, bool]:
    """Insert a canonical citation token at an exact claim clause or sentence anchor."""
    after_sub = op.get("after_substring") or ""
    before_sub = op.get("before_substring") or ""
    sent_sub = op.get("sentence_substring") or ""

    spacer = "" if is_zh_doc else " "

    if after_sub and after_sub in text:
        idx = text.find(after_sub) + len(after_sub)
        # Avoid double space or inserting before punctuation incorrectly
        ins = f"{spacer}{token}" if (idx > 0 and not text[idx - 1].isspace() and not is_zh_doc) else token
        return text[:idx] + ins + text[idx:], True

    if before_sub and before_sub in text:
        idx = text.find(before_sub)
        ins = f"{spacer}{token}" if (idx > 0 and not text[idx - 1].isspace() and not is_zh_doc) else token
        return text[:idx] + ins + text[idx:], True

    if sent_sub and sent_sub in text:
        idx = text.find(sent_sub) + len(sent_sub)
        # If sent_sub ends with terminal punctuation, step back before punctuation
        if idx > 0 and text[idx - 1] in ".。!?！？":
            idx -= 1
        ins = f"{spacer}{token}" if (idx > 0 and not text[idx - 1].isspace() and not is_zh_doc) else token
        return text[:idx] + ins + text[idx:], True

    return text, False


# ---------------------------------------------------------------------------
# DOCX Writer with Superscript & Italic/Bold Run Support
# ---------------------------------------------------------------------------

def _add_formatted_runs_docx(para: Any, text: str) -> None:
    """Render Markdown bold (**x**), italic (*x*), and superscript (^[x] / <sup>x</sup>) into python-docx runs."""
    token_re = re.compile(r"(\*\*[^*]+\*\*|\*[^*]+\*|\^\[[^\]]+\]|<sup>[^<]+</sup>)")
    pos = 0
    for m in token_re.finditer(text):
        if m.start() > pos:
            para.add_run(text[pos : m.start()])
        tok = m.group(1)
        if tok.startswith("**") and tok.endswith("**"):
            r = para.add_run(tok[2:-2])
            r.bold = True
        elif tok.startswith("*") and tok.endswith("*"):
            r = para.add_run(tok[1:-1])
            r.italic = True
        elif tok.startswith("^[") and tok.endswith("]"):
            r = para.add_run(tok[1:])
            r.font.superscript = True
        elif tok.startswith("<sup>") and tok.endswith("</sup>"):
            r = para.add_run(tok[5:-6])
            r.font.superscript = True
        pos = m.end()
    if pos < len(text):
        para.add_run(text[pos:])


def _write_synced_docx(
    orig_docx_path: Path,
    out_docx_path: Path,
    updated_blocks: Sequence[Dict[str, Any]],
    ref_heading: str,
    formatted_refs: Sequence[str],
) -> None:
    import docx  # type: ignore

    doc = docx.Document(str(orig_docx_path))
    by_idx = {
        b["docx_para_index"]: b["synced_text"]
        for b in updated_blocks
        if "docx_para_index" in b and b["section_zone"] != "references"
    }

    # Locate original References heading index in DOCX so we can remove old ref lines cleanly
    ref_start_idx: Optional[int] = None
    ref_end_idx: Optional[int] = None
    for idx, p in enumerate(doc.paragraphs):
        st = p.text.strip()
        if ref_start_idx is None and REF_HEADING_RE.match(st):
            ref_start_idx = idx
            continue
        if ref_start_idx is not None and ref_end_idx is None:
            style_l = (p.style.name if p.style else "").lower()
            if APPENDIX_HEADING_RE.match(st) and ("heading" in style_l or st.startswith("附录") or st.lower().startswith("appendix")):
                ref_end_idx = idx
        if idx in by_idx:
            p.clear()
            _add_formatted_runs_docx(p, by_idx[idx])

    # Remove old references section paragraphs cleanly (preserving any appendix paragraphs after refs)
    if ref_start_idx is not None:
        slice_end = ref_end_idx if ref_end_idx is not None else len(doc.paragraphs)
        for p in list(doc.paragraphs[ref_start_idx:slice_end]):
            el = p._element
            el.getparent().remove(el)

    # Append synchronized References heading + entries
    doc.add_heading(ref_heading, level=1)
    for line in formatted_refs:
        p = doc.add_paragraph()
        _add_formatted_runs_docx(p, line)

    out_docx_path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(out_docx_path))


# ---------------------------------------------------------------------------
# Main Synchronization Pipeline
# ---------------------------------------------------------------------------

def _sync_bibliography_only(
    work_dir: Path,
    manifest: Dict[str, Any],
    canonical_records: List[Dict[str, Any]],
    plan: Dict[str, Any],
    style_override: Optional[str] = None,
) -> Dict[str, Any]:
    """Handle pure bibliography deduplication, verification, and style formatting when no manuscript is present."""
    target_style = style_override or plan.get("target_style") or manifest.get("target_style") or "gbt7714_numeric"
    is_author_year = target_style in ("apa7", "gbt7714_author_year")
    prefer_zh = target_style.startswith("gbt7714") or any(is_chinese_record(r) for r in canonical_records)

    exclude_cids: Set[str] = set()
    for op in plan.get("operations") or []:
        if (op.get("op") or "").lower() == "delete" and op.get("canonical_id"):
            exclude_cids.add(op["canonical_id"])
    if plan.get("exclude_fabricated"):
        for r in canonical_records:
            if r.get("verification_status") == "suspected_fabricated":
                exclude_cids.add(r["canonical_id"])

    selected = [r for r in canonical_records if r["canonical_id"] not in exclude_cids]

    if is_author_year:
        def ay_sort_key(rec: Dict[str, Any]) -> Tuple[int, str, int, str]:
            v = _select_record_lang_view(rec, target_style, prefer_zh=prefer_zh)
            lang_group = 0 if (target_style == "gbt7714_author_year" and is_chinese_record(v)) else 1
            first_a = surname_to_latin_key(v["authors"][0]) if v.get("authors") else "zzz"
            yr = v.get("year") or 9999
            return (lang_group, first_a, yr, normalize_title(v.get("title") or ""))

        selected.sort(key=ay_sort_key)

    cid_to_year_suffix: Dict[str, str] = {r["canonical_id"]: "" for r in selected}
    if is_author_year:
        groups: Dict[str, List[str]] = {}
        for r in selected:
            lbl = _author_year_label(r, target_style, "", prefer_zh=prefer_zh)
            groups.setdefault(lbl, []).append(r["canonical_id"])
        for cids in groups.values():
            if len(cids) > 1:
                for idx, cid in enumerate(cids):
                    cid_to_year_suffix[cid] = chr(ord("a") + idx)

    formatted_refs = [
        format_reference_entry(
            rec,
            style=target_style,
            number=None if is_author_year else idx,
            year_suffix=cid_to_year_suffix.get(rec["canonical_id"], ""),
            prefer_zh_bilingual=prefer_zh,
        )
        for idx, rec in enumerate(selected, 1)
    ]

    ref_heading = plan.get("references_heading") or ("参考文献" if target_style.startswith("gbt7714") else "References")
    refs_md = f"# {ref_heading}\n\n" + "\n\n".join(formatted_refs) + ("\n" if formatted_refs else "")
    write_text_atomic(work_dir / "references_formatted.md", refs_md)
    write_text_atomic(work_dir / "references_canonical.bib", export_bibtex(selected))
    write_text_atomic(work_dir / "references_canonical.ris", export_ris(selected))
    write_json_atomic(work_dir / "references_canonical.csl.json", export_csl_json(selected))

    entries = [
        {
            "canonical_id": rec["canonical_id"],
            "citekey": rec["citekey"],
            "new_number": None if is_author_year else idx,
            "year_suffix": cid_to_year_suffix.get(rec["canonical_id"], ""),
            "old_keys": rec.get("alias_keys", [])[:3],
            "first_appearance_block": "",
            "cite_count": 0,
            "change_type": "merged_from_duplicate" if len(rec.get("merged_raw_ids", [])) > 1 else "formatted",
            "title": rec.get("title", ""),
        }
        for idx, rec in enumerate(selected, 1)
    ]

    renumbering_map = {
        "schema_version": "2.0",
        "mode": "bibliography_only",
        "generated_at": utc_now_iso(),
        "source_manuscript": None,
        "synced_manuscript": None,
        "target_style": target_style,
        "notation_mode": "standalone_bibliography",
        "total_cited_references": len(selected),
        "total_in_text_citations": 0,
        "entries": entries,
        "removed_old_references": [],
        "applied_operations": [],
        "unresolved_leftovers": [],
    }
    write_json_atomic(work_dir / "renumbering_map.json", renumbering_map)
    return renumbering_map


def sync_and_format(
    work_dir: Path,
    style_override: Optional[str] = None,
    notation_override: Optional[str] = None,
    manuscript_override: Optional[Path] = None,
) -> Dict[str, Any]:
    work_dir = work_dir.resolve()
    manifest = read_json(work_dir / "manifest.json") if (work_dir / "manifest.json").exists() else {}
    canon_data = read_json(work_dir / "library_canonical.json") if (work_dir / "library_canonical.json").exists() else {"records": []}
    canonical_records: List[Dict[str, Any]] = canon_data.get("records", [])
    plan = read_json(work_dir / "citation_plan.json") if (work_dir / "citation_plan.json").exists() else {}

    ms_candidate = manuscript_override or plan.get("manuscript_file") or (manifest.get("primary_manuscript") or {}).get("path")
    if not ms_candidate or (not manuscript_override and plan.get("mode") == "bibliography_only"):
        return _sync_bibliography_only(work_dir, manifest, canonical_records, plan, style_override=style_override)

    manuscript_path = Path(ms_candidate).resolve()
    loaded = load_manuscript_blocks(manuscript_path)
    blocks: List[Dict[str, Any]] = loaded["blocks"]

    target_style = style_override or plan.get("target_style") or manifest.get("target_style") or "gbt7714_numeric"
    notation_mode = notation_override or plan.get("notation_mode") or manifest.get("notation_mode") or (
        "latex_cite" if loaded["is_latex"] else ("author_year" if target_style in ("apa7", "gbt7714_author_year") else "bracket_numeric")
    )
    if target_style in ("apa7", "gbt7714_author_year") and notation_mode not in ("latex_cite", "footnote"):
        notation_mode = "author_year"

    # Build lookup maps
    canon_by_id = {r["canonical_id"]: r for r in canonical_records}
    alias_to_canon: Dict[str, str] = {}
    for r in canonical_records:
        alias_to_canon[r["canonical_id"]] = r["canonical_id"]
        alias_to_canon[r["citekey"]] = r["canonical_id"]
        for ak in r.get("alias_keys") or []:
            alias_to_canon.setdefault(ak, r["canonical_id"])

    old_ref_to_canon: Dict[str, Optional[str]] = dict(plan.get("old_ref_to_canonical") or {})
    for entry in loaded["footnote_entries"]:
        if entry["key"] not in old_ref_to_canon:
            cid, _, _ = match_parsed_ref_to_canonical(entry["parsed"] or {}, canonical_records)
            old_ref_to_canon[entry["key"]] = cid
    operations: List[Dict[str, Any]] = list(plan.get("operations") or [])

    # Check for section reordering
    section_order = list(plan.get("section_order") or [])
    for op in operations:
        if op.get("op") == "reorder_sections" and op.get("section_headings"):
            section_order = list(op["section_headings"])
    if section_order:
        blocks = _reorder_blocks_by_sections(blocks, section_order)

    # Detect overall manuscript language
    body_text_sample = " ".join(b["text"] for b in blocks[:25] if b["section_zone"] == "body")
    is_zh_doc = has_cjk(body_text_sample)

    # Index global delete/replace ops
    global_delete_cids: Set[str] = set()
    global_replace_keys: Dict[str, List[str]] = {}
    block_ops: Dict[str, List[Dict[str, Any]]] = {}

    for op in operations:
        kind = (op.get("op") or "").lower()
        if kind == "delete" and not op.get("block_id") and op.get("canonical_id"):
            global_delete_cids.add(alias_to_canon.get(op["canonical_id"], op["canonical_id"]))
        elif kind == "replace_key" and op.get("old_key"):
            cids = op.get("canonical_ids") or ([op["canonical_id"]] if op.get("canonical_id") else [])
            global_replace_keys[str(op["old_key"])] = [alias_to_canon.get(c, c) for c in cids]
        elif op.get("block_id"):
            block_ops.setdefault(op["block_id"], []).append(op)

    # --- Phase 1: Rewrite every body/caption/appendix block to canonical <<CITE:...>> placeholders ---
    applied_ops_log: List[Dict[str, Any]] = []
    unresolved_leftovers: List[Dict[str, Any]] = []
    cid_old_keys_seen: Dict[str, List[str]] = {}

    for block in blocks:
        if block["type"] in ("references_heading", "code_fence", "code_line", "footnote_def"):
            block["placeholder_text"] = block["text"]
            continue

        text = block["text"]
        bops = block_ops.get(block["block_id"], [])

        # First handle explicit target_raw deletes/replaces on this block
        for op in bops:
            kind = (op.get("op") or "").lower()
            if kind == "delete" and op.get("target_raw"):
                traw = op["target_raw"]
                if traw in text:
                    text = text.replace(traw, "", 1)
                    text = _cleanup_punctuation_spacing(text)
                    applied_ops_log.append({"op": "delete", "block_id": block["block_id"], "target_raw": traw, "status": "applied", "reason": op.get("reason", "")})
            elif kind == "replace" and op.get("target_raw"):
                traw = op["target_raw"]
                cids = [alias_to_canon.get(c, c) for c in (op.get("canonical_ids") or ([op["canonical_id"]] if op.get("canonical_id") else []))]
                if traw in text and cids:
                    tok = f"<<CITE:{','.join(cids)}>>"
                    text = text.replace(traw, tok, 1)
                    applied_ops_log.append({"op": "replace", "block_id": block["block_id"], "target_raw": traw, "canonical_ids": cids, "status": "applied", "reason": op.get("reason", "")})

        # Now convert remaining existing citations to canonical <<CITE:...>> tokens
        cites = extract_citations_from_text(text, is_latex=loaded["is_latex"])
        # Replace from right to left so spans stay valid
        for c in reversed(cites):
            # Skip if already inside a <<CITE:...>> token
            prefix_ctx = text[max(0, c["start"] - 10) : c["start"]]
            if "<<CITE:" in prefix_ctx:
                continue

            resolved: List[str] = []
            unresolved: List[str] = []

            if c["notation"] in ("bracket_numeric", "superscript_numeric"):
                for num in c["targets"]:
                    snum = str(num)
                    if snum in global_replace_keys:
                        for rc in global_replace_keys[snum]:
                            if rc not in global_delete_cids and rc not in resolved:
                                resolved.append(rc)
                        continue
                    cid = old_ref_to_canon.get(snum)
                    if not cid and not loaded["existing_refs_raw"] and 1 <= num <= len(canonical_records):
                        cid = canonical_records[num - 1]["canonical_id"]
                    if cid:
                        if cid in global_delete_cids:
                            continue
                        cid_old_keys_seen.setdefault(cid, [])
                        if snum not in cid_old_keys_seen[cid]:
                            cid_old_keys_seen[cid].append(snum)
                        if cid not in resolved:
                            resolved.append(cid)
                    else:
                        unresolved.append(snum)

            elif c["notation"] == "latex_cite":
                for key in c["targets"]:
                    if key in global_replace_keys:
                        for rc in global_replace_keys[key]:
                            if rc not in global_delete_cids and rc not in resolved:
                                resolved.append(rc)
                        continue
                    cid = alias_to_canon.get(key) or old_ref_to_canon.get(key)
                    if cid:
                        if cid in global_delete_cids:
                            continue
                        cid_old_keys_seen.setdefault(cid, [])
                        if key not in cid_old_keys_seen[cid]:
                            cid_old_keys_seen[cid].append(key)
                        if cid not in resolved:
                            resolved.append(cid)
                    else:
                        unresolved.append(key)

            elif c["notation"] == "author_year":
                for ay in c["targets"]:
                    cid = match_author_year_to_canonical(ay, canonical_records)
                    if cid:
                        if cid in global_delete_cids:
                            continue
                        cid_old_keys_seen.setdefault(cid, [])
                        if ay["raw_clause"] not in cid_old_keys_seen[cid]:
                            cid_old_keys_seen[cid].append(ay["raw_clause"])
                        if cid not in resolved:
                            resolved.append(cid)
                    else:
                        unresolved.append(ay["raw_clause"])

            elif c["notation"] == "footnote":
                for fn_id in c["targets"]:
                    cid = old_ref_to_canon.get(f"footnote:{fn_id}")
                    if cid:
                        if cid not in global_delete_cids and cid not in resolved:
                            resolved.append(cid)
                    else:
                        unresolved.append(f"footnote:{fn_id}")

            narr_suffix = "|narrative" if (c["notation"] == "author_year" and c.get("form") == "narrative") else ""
            if resolved and not unresolved:
                replacement = f"<<CITE:{','.join(resolved)}{narr_suffix}>>"
            elif resolved and unresolved:
                replacement = f"<<CITE:{','.join(resolved)}{narr_suffix}>> <<UNRESOLVED:{','.join(unresolved)}>>"
                unresolved_leftovers.append({"block_id": block["block_id"], "raw": c["raw"], "unresolved": unresolved})
            elif not resolved and not unresolved:
                # All targets in this citation were explicitly deleted
                replacement = ""
            else:
                replacement = f"<<UNRESOLVED:{c['raw']}>>"
                unresolved_leftovers.append({"block_id": block["block_id"], "raw": c["raw"], "unresolved": unresolved})

            text = text[: c["start"]] + replacement + text[c["end"] :]

        # Apply explicit insert operations on this block
        for op in bops:
            if (op.get("op") or "").lower() != "insert":
                continue
            raw_cids = op.get("canonical_ids") or ([op["canonical_id"]] if op.get("canonical_id") else [])
            cids = [alias_to_canon.get(c, c) for c in raw_cids if alias_to_canon.get(c, c) in canon_by_id]
            if not cids:
                applied_ops_log.append({"op": "insert", "block_id": block["block_id"], "status": "skipped_invalid_canonical_id", "requested": raw_cids})
                continue
            tok = f"<<CITE:{','.join(cids)}>>"
            new_text, ok = _insert_token_in_text(text, tok, op, is_zh_doc=is_zh_doc)
            if ok:
                text = new_text
                applied_ops_log.append({"op": "insert", "block_id": block["block_id"], "canonical_ids": cids, "status": "applied", "reason": op.get("reason", "")})
            else:
                applied_ops_log.append({"op": "insert", "block_id": block["block_id"], "canonical_ids": cids, "status": "anchor_not_found", "op_detail": op})

        block["placeholder_text"] = _cleanup_punctuation_spacing(text)

    # --- Phase 2: Global Ordering, Atomic Numbering & Disambiguation ---
    cite_tok_re = re.compile(r"<<CITE:([^>]+)>>")
    ordered_cids_first_seen: List[str] = []
    cite_counts: Dict[str, int] = {}
    first_seen_block: Dict[str, str] = {}

    # Scan strictly in reading order: body (+ inline captions) then appendices
    scan_order_blocks = [b for b in blocks if b["section_zone"] == "body"] + [b for b in blocks if b["section_zone"] == "appendix"]
    for b in scan_order_blocks:
        pt = b.get("placeholder_text", "")
        for m in cite_tok_re.finditer(pt):
            cid_spec = m.group(1).split("|", 1)[0]
            cids = [c.strip() for c in cid_spec.split(",") if c.strip() in canon_by_id]
            for cid in cids:
                cite_counts[cid] = cite_counts.get(cid, 0) + 1
                if cid not in ordered_cids_first_seen:
                    ordered_cids_first_seen.append(cid)
                    first_seen_block[cid] = b["block_id"]

    is_author_year = target_style in ("apa7", "gbt7714_author_year") and notation_mode not in ("latex_cite", "footnote")

    if is_author_year:
        def ay_sort_key(cid: str) -> Tuple[int, str, int, str]:
            rec = _select_record_lang_view(canon_by_id[cid], target_style, prefer_zh=is_zh_doc)
            lang_group = 0 if (target_style == "gbt7714_author_year" and is_chinese_record(rec)) else 1
            first_a = surname_to_latin_key(rec["authors"][0]) if rec.get("authors") else "zzz"
            yr = rec.get("year") or 9999
            return (lang_group, first_a, yr, normalize_title(rec.get("title") or ""))

        final_bib_cids = sorted(ordered_cids_first_seen, key=ay_sort_key)
    else:
        final_bib_cids = list(ordered_cids_first_seen)

    cid_to_number: Dict[str, int] = {cid: idx for idx, cid in enumerate(final_bib_cids, 1)}

    # Compute author-year disambiguation suffixes (2023a, 2023b)
    cid_to_year_suffix: Dict[str, str] = {cid: "" for cid in final_bib_cids}
    if is_author_year:
        label_groups: Dict[str, List[str]] = {}
        for cid in final_bib_cids:
            base_label = _author_year_label(canon_by_id[cid], target_style, "", prefer_zh=is_zh_doc)
            label_groups.setdefault(base_label, []).append(cid)
        for base_label, cids in label_groups.items():
            if len(cids) > 1:
                for idx, cid in enumerate(cids):
                    cid_to_year_suffix[cid] = chr(ord("a") + idx)

    # Render final in-text markers for every block
    for b in blocks:
        pt = b.get("placeholder_text", b["text"])

        def _render_tok(match: re.Match[str]) -> str:
            parts = match.group(1).split("|")
            cid_spec = parts[0]
            is_narr = "narrative" in parts[1:]
            cids = [c.strip() for c in cid_spec.split(",") if c.strip() in canon_by_id]
            # Deduplicate preserving order
            dedup_cids: List[str] = []
            for c in cids:
                if c not in dedup_cids:
                    dedup_cids.append(c)
            if not dedup_cids:
                return ""
            if notation_mode == "latex_cite":
                keys = [canon_by_id[c]["citekey"] for c in dedup_cids]
                if is_narr and len(dedup_cids) == 1:
                    author_part = _author_display_part(canon_by_id[dedup_cids[0]], target_style, prefer_zh=is_zh_doc, narrative=True)
                    return f"{author_part} \\cite{{{keys[0]}}}"
                return r"\cite{" + ",".join(keys) + "}"
            if is_author_year:
                if is_narr and len(dedup_cids) == 1:
                    c0 = dedup_cids[0]
                    return _author_year_narrative(canon_by_id[c0], target_style, cid_to_year_suffix[c0], prefer_zh=is_zh_doc)
                labels = [
                    _author_year_label(canon_by_id[c], target_style, cid_to_year_suffix[c], prefer_zh=is_zh_doc)
                    for c in dedup_cids
                ]
                if target_style == "apa7":
                    labels.sort(key=lambda s: s.lower())
                return "(" + "; ".join(labels) + ")"
            nums = [cid_to_number[c] for c in dedup_cids]
            marker = format_numeric_marker(nums, style=target_style, notation=notation_mode)
            if is_narr and len(dedup_cids) == 1:
                author_part = _author_display_part(canon_by_id[dedup_cids[0]], target_style, prefer_zh=is_zh_doc, narrative=True)
                sep = "" if (notation_mode in ("superscript_numeric", "footnote") or has_cjk(author_part)) else " "
                return f"{author_part}{sep}{marker}"
            return marker

        rendered = cite_tok_re.sub(_render_tok, pt)
        # Clean spacing again (protecting code lines)
        if b["type"] not in ("code_fence", "code_line"):
            rendered = re.sub(r"([ \t]{2,})", " ", rendered)
        b["synced_text"] = rendered

    # --- Phase 3: Render Synchronized Bibliography & Structured Exports ---
    final_records = [canon_by_id[cid] for cid in final_bib_cids]
    formatted_refs: List[str] = []
    for idx, cid in enumerate(final_bib_cids, 1):
        rec = canon_by_id[cid]
        formatted_refs.append(
            format_reference_entry(
                rec,
                style=target_style,
                number=None if is_author_year else idx,
                year_suffix=cid_to_year_suffix.get(cid, ""),
                prefer_zh_bilingual=is_zh_doc,
            )
        )

    ref_heading = plan.get("references_heading") or ("参考文献" if target_style.startswith("gbt7714") else "References")

    # Build renumbering_map.json
    renumbering_entries: List[Dict[str, Any]] = []
    for idx, cid in enumerate(final_bib_cids, 1):
        rec = canon_by_id[cid]
        olds = cid_old_keys_seen.get(cid, [])
        if not olds:
            change_type = "newly_inserted"
        elif len(olds) > 1 or len(rec.get("merged_raw_ids", [])) > 1:
            change_type = "merged_and_renumbered" if (len(olds) != 1 or olds[0] != str(idx)) else "merged_from_duplicate"
        elif olds == [str(idx)] or olds == [rec["citekey"]]:
            change_type = "unchanged"
        else:
            change_type = "renumbered"
        renumbering_entries.append({
            "canonical_id": cid,
            "citekey": rec["citekey"],
            "new_number": None if is_author_year else idx,
            "year_suffix": cid_to_year_suffix.get(cid, ""),
            "old_keys": olds,
            "first_appearance_block": first_seen_block.get(cid, ""),
            "cite_count": cite_counts.get(cid, 0),
            "change_type": change_type,
            "title": rec.get("title", ""),
        })

    # Identify removed / uncited old refs
    cited_set = set(final_bib_cids)
    removed_old_refs = []
    for old_k, mapped_cid in old_ref_to_canon.items():
        if mapped_cid is None or mapped_cid not in cited_set:
            removed_old_refs.append({
                "old_key": old_k,
                "previous_canonical_id": mapped_cid,
                "reason": "unmatched_or_deleted" if mapped_cid is None else "uncited_in_final_manuscript",
            })

    # --- Phase 4: Write Synchronized Manuscript & Reference Files ---
    ext = manuscript_path.suffix.lower()
    if ext in (".md", ".markdown", ".txt", ".pdf"):
        out_ext = ".txt" if ext == ".txt" else ".md"
        out_manuscript = work_dir / f"manuscript_synced{out_ext}"
        out_parts: List[str] = []
        refs_emitted = False

        def build_refs_section() -> str:
            if notation_mode == "footnote":
                return "\n\n".join(f"[^{i}]: {line}" for i, line in enumerate(formatted_refs, 1))
            hdr = f"## {ref_heading}" if not ref_heading.startswith("#") else ref_heading
            return hdr + "\n\n" + "\n\n".join(formatted_refs)

        for b in blocks:
            if b["section_zone"] == "references":
                if not refs_emitted:
                    out_parts.append(build_refs_section())
                    refs_emitted = True
                continue
            if b["type"] == "footnote_def" and (
                notation_mode == "footnote" or old_ref_to_canon.get(f"footnote:{b['footnote_id']}")
            ):
                continue
            out_parts.append(b["synced_text"])

        if not refs_emitted and formatted_refs:
            out_parts.append(build_refs_section())

        write_text_atomic(out_manuscript, "\n\n".join(out_parts) + "\n")

    elif ext == ".tex":
        out_manuscript = work_dir / "manuscript_synced.tex"
        out_lines: List[str] = []
        has_bib_cmd = any("\\bibliography{" in b["text"] for b in blocks)
        refs_emitted = False

        def build_latex_bibliography() -> str:
            bib_lines = [r"\begin{thebibliography}{99}"]
            for record, line in zip(final_records, formatted_refs):
                bib_lines.append(r"\bibitem{" + record["citekey"] + "} " + _latex_reference_text(line))
            bib_lines.append(r"\end{thebibliography}")
            return "\n".join(bib_lines)

        for b in blocks:
            if b["section_zone"] == "references":
                if not refs_emitted:
                    if "\\begin{thebibliography}" in b["text"] or not has_bib_cmd:
                        out_lines.append(build_latex_bibliography())
                    refs_emitted = True
                continue
            txt = b["synced_text"]
            if has_bib_cmd and "\\bibliography{" in txt:
                txt = re.sub(r"\\bibliography\{[^}]*\}", r"\\bibliography{references_canonical}", txt)
            out_lines.append(txt)

        if not refs_emitted and not has_bib_cmd and formatted_refs:
            bibliography = build_latex_bibliography()
            # Insert before \end{document} if present
            joined = "\n\n".join(out_lines)
            if r"\end{document}" in joined:
                joined = joined.replace(r"\end{document}", bibliography + "\n\n\\end{document}", 1)
                write_text_atomic(out_manuscript, joined + "\n")
            else:
                out_lines.append(bibliography)
                write_text_atomic(out_manuscript, "\n\n".join(out_lines) + "\n")
        else:
            write_text_atomic(out_manuscript, "\n\n".join(out_lines) + "\n")

    elif ext == ".docx":
        out_manuscript = work_dir / "manuscript_synced.docx"
        _write_synced_docx(manuscript_path, out_manuscript, blocks, ref_heading, formatted_refs)
    else:
        out_manuscript = work_dir / "manuscript_synced.md"
        write_text_atomic(out_manuscript, "\n\n".join(b["synced_text"] for b in blocks) + "\n")

    # Write standalone formatted references & structured exports
    refs_md = f"# {ref_heading}\n\n" + "\n\n".join(formatted_refs) + ("\n" if formatted_refs else "")
    write_text_atomic(work_dir / "references_formatted.md", refs_md)
    write_text_atomic(work_dir / "references_canonical.bib", export_bibtex(final_records))
    write_text_atomic(work_dir / "references_canonical.ris", export_ris(final_records))
    write_json_atomic(work_dir / "references_canonical.csl.json", export_csl_json(final_records))

    # Sync claim_alignments ledger to cover every final in-text citation point cleanly!
    existing_alignments = plan.get("claim_alignments") or []
    existing_by_key_list: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}
    for al in existing_alignments:
        existing_by_key_list.setdefault((al.get("block_id", ""), al.get("canonical_id", "")), []).append(al)
    consumed_by_key: Dict[Tuple[str, str], int] = {}

    synced_alignments: List[Dict[str, Any]] = []
    cp_idx = 1
    for b in scan_order_blocks:
        if b["type"] not in ("paragraph", "caption"):
            continue
        pt = b.get("placeholder_text", "")
        st = b.get("synced_text", "")
        p_sents = split_sentences_with_spans(pt)
        s_sents = split_sentences_with_spans(st)
        for s_idx, ps in enumerate(p_sents):
            found_cids: List[str] = []
            for m in cite_tok_re.finditer(ps["text"]):
                cid_spec = m.group(1).split("|", 1)[0]
                for c in cid_spec.split(","):
                    c = c.strip()
                    if c in canon_by_id and c not in found_cids:
                        found_cids.append(c)
            rendered_sent = s_sents[s_idx]["text"] if s_idx < len(s_sents) else ps["text"]
            for cid in found_cids:
                k_pair = (b["block_id"], cid)
                prev_list = existing_by_key_list.get(k_pair) or []
                pos_idx = consumed_by_key.get(k_pair, 0)
                prev_al = prev_list[pos_idx] if pos_idx < len(prev_list) else None
                consumed_by_key[k_pair] = pos_idx + 1
                rec = canon_by_id[cid]
                if prev_al and prev_al.get("alignment_status") in ("supported", "partial_support", "mismatch", "insufficient_library_evidence"):
                    entry = dict(prev_al)
                    entry["citation_point_id"] = f"CP{cp_idx:03d}"
                    entry["sentence_text"] = rendered_sent
                    entry["assigned_number"] = None if is_author_year else cid_to_number[cid]
                else:
                    scored = score_claim_alignment(rendered_sent, rec)
                    entry = {
                        "citation_point_id": f"CP{cp_idx:03d}",
                        "block_id": b["block_id"],
                        "sentence_text": rendered_sent,
                        "canonical_id": cid,
                        "citekey": rec["citekey"],
                        "assigned_number": None if is_author_year else cid_to_number[cid],
                        "reference_title": rec.get("title", ""),
                        **scored,
                    }
                synced_alignments.append(entry)
                cp_idx += 1

    # Persist synced alignments back into citation_plan.json and a dedicated ledger JSON
    if plan:
        plan["claim_alignments"] = synced_alignments
        plan["target_style"] = target_style
        plan["notation_mode"] = notation_mode
        write_json_atomic(work_dir / "citation_plan.json", plan)

    renumbering_map = {
        "schema_version": "1.0",
        "generated_at": utc_now_iso(),
        "source_manuscript": str(manuscript_path),
        "synced_manuscript": str(out_manuscript),
        "target_style": target_style,
        "notation_mode": notation_mode,
        "total_cited_references": len(final_bib_cids),
        "total_in_text_citations": sum(cite_counts.values()),
        "entries": renumbering_entries,
        "removed_old_references": removed_old_refs,
        "applied_operations": applied_ops_log,
        "unresolved_leftovers": unresolved_leftovers,
    }
    write_json_atomic(work_dir / "renumbering_map.json", renumbering_map)
    return renumbering_map


def main() -> int:
    parser = argparse.ArgumentParser(description="Apply citation plan, renumber atomically, and format bibliography.")
    parser.add_argument("--work-dir", type=Path, default=Path("/app/work"))
    parser.add_argument("--style", type=str, default=None)
    parser.add_argument("--notation", type=str, default=None)
    parser.add_argument("--manuscript", type=Path, default=None)
    args = parser.parse_args()

    res = sync_and_format(
        work_dir=args.work_dir,
        style_override=args.style,
        notation_override=args.notation,
        manuscript_override=args.manuscript,
    )
    print(json.dumps({
        "ok": True,
        "synced_manuscript": res["synced_manuscript"],
        "target_style": res["target_style"],
        "notation_mode": res["notation_mode"],
        "total_cited_references": res["total_cited_references"],
        "total_in_text_citations": res["total_in_text_citations"],
        "unresolved_leftovers": len(res["unresolved_leftovers"]),
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
