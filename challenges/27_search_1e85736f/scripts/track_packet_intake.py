#!/usr/bin/env python3
"""Deterministic packet intake, provenance extraction, reference-graph parsing,
and organizer-local snapshot diffing for source-bounded literature tracking.

Pure Python standard library only; writes no bytecode.

CLI:
  PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/track_packet_intake.py \
      --input-dir /input --work-dir /app/work
"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse
import csv
import datetime as dt
import hashlib
import html.parser
import io
import json
import os
import re
import shutil
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any


# ---------------------------------------------------------------------------
# Constants & Patterns
# ---------------------------------------------------------------------------

DOI_PREFIX_RE = re.compile(
    r"^(?:https?://(?:dx\.)?doi\.org/|doi\.org/|urn:doi:|doi\s*:\s*)",
    re.IGNORECASE,
)
DOI_VALID_RE = re.compile(r"^10\.\d{4,9}/\S+$")
DOI_TEXT_RE = re.compile(
    r"(?:https?://(?:dx\.)?doi\.org/|doi\.org/|urn:doi:|doi\s*:\s*)?(10\.\d{4,9}/[^\s\"'<>\]\},|]+)",
    re.IGNORECASE,
)
PMID_TEXT_RE = re.compile(r"\bPMID\s*[:#]?\s*(\d{5,9})\b", re.IGNORECASE)
PMCID_TEXT_RE = re.compile(r"\b(PMC\d{5,10})\b", re.IGNORECASE)
ARXIV_TEXT_RE = re.compile(
    r"\barXiv\s*[:#]?\s*((?:\d{4}\.\d{4,5}|[a-z-]+(?:\.[A-Z]{2})?/\d{7})(?:v\d+)?)\b",
    re.IGNORECASE,
)
ISO_DATE_RE = re.compile(
    r"\b(\d{4}(?:-\d{2}(?:-\d{2}(?:[T ]\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:?\d{2})?)?)?)?)\b"
)

PUB_DATE_KEYS = {
    "publication_date", "pub_date", "pubdate", "published", "published_print",
    "published-print", "published_online", "published-online", "issued",
    "firstpublicationdate", "first_publication_date", "electronicpublicationdate",
    "epub_date", "pubyear", "pub_year", "publication_year", "year",
    "cover_date", "date_published", "preprint_date", "posted", "accepted_date",
    "submitted_date", "journal_pub_date", "issue_date", "online_date",
    "citation_publication_date", "citation_online_date", "citation_date",
    "print_pub_date", "published_at", "pub_time", "original_pub_date",
}

LOCAL_INDEX_DATE_KEYS = {
    "imported_at", "import_time", "import_date", "import_timestamp",
    "indexed", "indexed_at", "indexed_date", "firstindexdate", "first_index_date",
    "deposited", "deposited_at", "created", "created_at", "fetched_at",
    "retrieved_at", "captured_at", "snapshot_time", "snapshot_at", "snapshot_date",
    "ingested_at", "ingest_time", "synced_at", "sync_time", "last_seen",
    "last_seen_at", "first_seen", "first_seen_at", "observed_at", "watermark",
    "watermark_time", "updated_in_local_at", "local_updated_at", "recorded_at",
    "added_at", "collected_at", "downloaded_at", "local_import_date",
    "local_imported_at", "local_indexed_at", "database_indexed_at",
    "dateofcreation", "date_indexed", "date_imported",
}

AMBIGUOUS_DATE_KEYS = {
    "date", "updated", "updated_at", "modified", "modified_at",
    "timestamp", "time", "dateofrevision", "revision_date",
}

LOCAL_STATE_MARKER_KEYS = {
    "snapshot_id", "prior_state", "current_state", "previous_snapshot",
    "current_snapshot", "local_state", "local_import_state", "watermark",
    "incremental_state", "imported_at", "import_status", "last_seen_at",
    "subscription_id", "state_version", "before_snapshot", "after_snapshot",
    "snapshots", "import_state", "local_snapshot", "prior_snapshot",
    "local_key", "local_records", "tracked_records", "seen_records",
}

QUERY_LOG_MARKER_KEYS = {
    "query_id", "iteration", "iteration_id", "query_string", "query_text",
    "search_query", "request_params", "queries", "iterations", "search_history",
    "query_history", "query_log", "search_log", "planned_query", "executed_query",
}

GRAPH_CITING_KEYS = ("citing", "citing_id", "citing_doi", "citing_record", "source", "source_id", "from", "from_id", "src")
GRAPH_CITED_KEYS = ("cited", "cited_id", "cited_doi", "cited_raw", "cited_target", "target", "target_id", "to", "to_id", "dst", "reference")

EXPLICIT_RELATION_TYPES = {
    "is-preprint-of", "has-preprint", "is-version-of", "has-version",
    "is-update-to", "updates", "is-retracted-by", "retracts", "retraction-of",
    "is-corrected-by", "corrects", "erratum-of", "corrigendum-of",
    "is-replaced-by", "replaces", "same-as", "is-identical-to",
    "preprint_of", "published_version_of", "version_of", "retraction", "correction",
}

SNAPSHOT_META_IGNORE_FOR_DIFF = {
    "snapshot_id", "snapshot_time", "snapshot_at", "window_start", "window_end",
    "captured_at", "retrieved_at", "locator", "source_locator", "_locator",
}

SUBSTANTIVE_BIBLIO_FIELDS = {
    "title", "authors", "author", "venue", "journal", "doi", "doi_normalized",
    "pmid", "pmcid", "arxiv_id", "publication_date", "pub_date", "pub_year",
    "version", "document_type", "type", "retracted", "is_retracted",
    "retraction_status", "correction_status", "status", "update_type",
    "relation", "relations", "abstract", "content_hash",
}


# ---------------------------------------------------------------------------
# Basic Helpers
# ---------------------------------------------------------------------------

def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def local_tag(tag: str) -> str:
    if "}" in tag:
        return tag.rsplit("}", 1)[1]
    return tag


def norm_key(k: str) -> str:
    return re.sub(r"[\s\-]+", "_", str(k).strip().lower())


def strip_unbalanced_trailing(text: str) -> str:
    """Strip trailing punctuation while preserving balanced parentheses/brackets in DOIs."""
    s = text.strip()
    while s:
        last = s[-1]
        if last in ".,;:'\"`>":
            s = s[:-1]
            continue
        if last == ")" and s.count(")") > s.count("("):
            s = s[:-1]
            continue
        if last == "]" and s.count("]") > s.count("["):
            s = s[:-1]
            continue
        if last == "}" and s.count("}") > s.count("{"):
            s = s[:-1]
            continue
        break
    return s


def normalize_doi(raw: Any) -> dict[str, str] | None:
    """Exact DOI normalization: strip explicit DOI URL / `doi:` wrapper + lowercase.

    Never strips meaningful balanced identifier characters and never fabricates a DOI.
    """
    if not isinstance(raw, str):
        return None
    original = raw
    s = raw.strip()
    if not s:
        return None
    if (s.startswith("<") and s.endswith(">")) or (s.startswith("`") and s.endswith("`")):
        s = s[1:-1].strip()
    if (s.startswith('"') and s.endswith('"')) or (s.startswith("'") and s.endswith("'")):
        s = s[1:-1].strip()

    had_prefix = bool(DOI_PREFIX_RE.match(s))
    s = DOI_PREFIX_RE.sub("", s).strip()
    s = strip_unbalanced_trailing(s)
    norm = s.lower()
    if not DOI_VALID_RE.match(norm):
        return None

    rules: list[str] = []
    if original != original.strip():
        rules.append("strip_whitespace")
    if had_prefix:
        rules.append("strip_doi_prefix")
    if s != norm:
        rules.append("lowercase")
    if not rules:
        rules.append("exact_already_normalized")

    return {
        "raw": original,
        "normalized": norm,
        "rule": "+".join(rules),
    }


def normalize_pmid(raw: Any) -> str | None:
    if raw is None or isinstance(raw, bool):
        return None
    s = str(raw).strip()
    s = re.sub(r"^pmid\s*[:#]?\s*", "", s, flags=re.IGNORECASE).strip()
    if re.fullmatch(r"\d{5,9}", s):
        return s
    return None


def normalize_pmcid(raw: Any) -> str | None:
    if not isinstance(raw, str):
        return None
    s = raw.strip().upper()
    s = re.sub(r"^PMCID\s*[:#]?\s*", "", s).strip()
    if re.fullmatch(r"PMC\d{5,10}", s):
        return s
    return None


def normalize_arxiv(raw: Any) -> dict[str, str | None] | None:
    if not isinstance(raw, str):
        return None
    original = raw
    s = raw.strip()
    s = re.sub(r"^(?:https?://arxiv\.org/(?:abs|pdf)/|arxiv\s*[:#]?\s*)", "", s, flags=re.IGNORECASE).strip()
    s = re.sub(r"\.pdf$", "", s, flags=re.IGNORECASE)
    s = strip_unbalanced_trailing(s)
    m = re.fullmatch(r"(\d{4}\.\d{4,5}|[a-z-]+(?:\.[A-Z]{2})?/\d{7})(v\d+)?", s, flags=re.IGNORECASE)
    if not m:
        return None
    base = m.group(1).lower()
    ver = m.group(2).lower() if m.group(2) else None
    full = f"{base}{ver}" if ver else base
    return {"raw": original, "normalized": full, "base": base, "version": ver}


def normalize_title_for_review(title: str | None) -> str:
    """Title normalization strictly for generating `manual_review` leads (never auto-merge)."""
    if not title:
        return ""
    s = re.sub(r"<[^>]+>", " ", str(title))
    s = re.sub(r"[^0-9a-zA-Z\u4e00-\u9fff]+", " ", s.lower())
    return re.sub(r"\s+", " ", s).strip()


def title_tokens(norm_title: str) -> set[str]:
    return {tok for tok in norm_title.split() if len(tok) >= 2}


def jaccard_sim(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    inter = len(a & b)
    union = len(a | b)
    return inter / union if union else 0.0


def first_author_surname(authors: list[str]) -> str:
    if not authors:
        return ""
    first = authors[0].strip()
    if not first:
        return ""
    if "," in first:
        return re.sub(r"[^a-z\u4e00-\u9fff]+", "", first.split(",", 1)[0].lower())
    parts = first.split()
    return re.sub(r"[^a-z\u4e00-\u9fff]+", "", parts[-1].lower()) if parts else ""


def extract_date_entry(field_name: str, raw_val: Any) -> dict[str, Any] | None:
    """Parse Crossref date-parts, ISO strings, or year ints without inventing precision."""
    if raw_val is None or raw_val == "":
        return None
    raw_repr: Any = raw_val
    iso: str | None = None
    tz: str | None = None
    precision = "raw"

    if isinstance(raw_val, dict):
        if "date-time" in raw_val and isinstance(raw_val["date-time"], str):
            raw_val = raw_val["date-time"]
        elif "date-parts" in raw_val and isinstance(raw_val["date-parts"], list) and raw_val["date-parts"]:
            parts = raw_val["date-parts"][0]
            if isinstance(parts, list) and parts and all(isinstance(x, int) for x in parts if x is not None):
                ints = [x for x in parts if isinstance(x, int)]
                if len(ints) >= 3:
                    iso = f"{ints[0]:04d}-{ints[1]:02d}-{ints[2]:02d}"
                    precision = "day"
                elif len(ints) == 2:
                    iso = f"{ints[0]:04d}-{ints[1]:02d}"
                    precision = "month"
                elif len(ints) == 1:
                    iso = f"{ints[0]:04d}"
                    precision = "year"
                return {
                    "field": field_name,
                    "raw": raw_repr,
                    "iso": iso,
                    "timezone": None,
                    "precision": precision,
                }
        elif "timestamp" in raw_val and isinstance(raw_val["timestamp"], (int, float)):
            ts = raw_val["timestamp"]
            if ts > 1e11:
                ts = ts / 1000.0
            try:
                d = dt.datetime.fromtimestamp(ts, tz=dt.timezone.utc)
                return {
                    "field": field_name,
                    "raw": raw_repr,
                    "iso": d.strftime("%Y-%m-%dT%H:%M:%SZ"),
                    "timezone": "Z",
                    "precision": "datetime",
                }
            except (OverflowError, OSError, ValueError):
                pass

    if isinstance(raw_val, int) and 1800 <= raw_val <= 2100:
        return {
            "field": field_name,
            "raw": raw_repr,
            "iso": f"{raw_val:04d}",
            "timezone": None,
            "precision": "year",
        }

    s = str(raw_val).strip()
    if not s:
        return None
    m_dt = re.match(
        r"^(\d{4}-\d{2}-\d{2})[T ](\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?)(Z|[+-]\d{2}:?\d{2})?$",
        s,
    )
    if m_dt:
        tz = m_dt.group(3)
        return {
            "field": field_name,
            "raw": raw_repr,
            "iso": s,
            "timezone": tz,
            "precision": "datetime",
        }
    m_d = re.match(r"^(\d{4})-(\d{2})-(\d{2})$", s)
    if m_d:
        return {"field": field_name, "raw": raw_repr, "iso": s, "timezone": None, "precision": "day"}
    m_m = re.match(r"^(\d{4})-(\d{2})$", s)
    if m_m:
        return {"field": field_name, "raw": raw_repr, "iso": s, "timezone": None, "precision": "month"}
    m_y = re.match(r"^(\d{4})$", s)
    if m_y and 1800 <= int(m_y.group(1)) <= 2100:
        return {"field": field_name, "raw": raw_repr, "iso": s, "timezone": None, "precision": "year"}
    # Try Month DD, YYYY or YYYY/MM/DD
    m_sl = re.match(r"^(\d{4})/(\d{1,2})/(\d{1,2})$", s)
    if m_sl:
        iso = f"{int(m_sl.group(1)):04d}-{int(m_sl.group(2)):02d}-{int(m_sl.group(3)):02d}"
        return {"field": field_name, "raw": raw_repr, "iso": iso, "timezone": None, "precision": "day"}
    return {"field": field_name, "raw": raw_repr, "iso": None, "timezone": None, "precision": "raw"}


def iso_to_approx_date(iso: str | None) -> dt.date | None:
    if not iso:
        return None
    m = re.match(r"^(\d{4})(?:-(\d{2})(?:-(\d{2}))?)?", iso)
    if not m:
        return None
    y = int(m.group(1))
    mo = int(m.group(2)) if m.group(2) else 6
    da = int(m.group(3)) if m.group(3) else 15
    try:
        return dt.date(y, min(max(mo, 1), 12), min(max(da, 1), 28))
    except ValueError:
        return None


def iso_to_datetime_utc(iso: str | None) -> dt.datetime | None:
    if not iso:
        return None
    s = iso.strip()
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    try:
        d = dt.datetime.fromisoformat(s)
        if d.tzinfo is None:
            return d.replace(tzinfo=dt.timezone.utc)
        return d.astimezone(dt.timezone.utc)
    except ValueError:
        approx = iso_to_approx_date(iso)
        if approx:
            return dt.datetime(approx.year, approx.month, approx.day, tzinfo=dt.timezone.utc)
        return None


def compute_late_import_signal(
    pub_dates: list[dict[str, Any]],
    local_dates: list[dict[str, Any]],
) -> dict[str, Any]:
    pub_candidates = [(iso_to_approx_date(d.get("iso")), d) for d in pub_dates if d.get("iso")]
    loc_candidates = [(iso_to_approx_date(d.get("iso")), d) for d in local_dates if d.get("iso")]
    pub_candidates = [(x, d) for x, d in pub_candidates if x is not None]
    loc_candidates = [(x, d) for x, d in loc_candidates if x is not None]
    if not pub_candidates or not loc_candidates:
        return {"detected": False}
    pub_candidates.sort(key=lambda t: t[0])
    loc_candidates.sort(key=lambda t: t[0])
    pub_dt, pub_entry = pub_candidates[0]
    loc_dt, loc_entry = loc_candidates[-1]
    lag_days = (loc_dt - pub_dt).days
    year_gap = loc_dt.year - pub_dt.year
    if lag_days > 30 or (pub_entry.get("precision") == "year" and year_gap >= 1):
        return {
            "detected": True,
            "publication_date": pub_entry.get("iso"),
            "publication_field": pub_entry.get("field"),
            "local_or_index_date": loc_entry.get("iso"),
            "local_or_index_field": loc_entry.get("field"),
            "lag_days_approx": lag_days,
            "note": (
                "Local/indexing timestamp postdates publication date; local appearance "
                "represents a delayed local import/indexing event, not newly published literature."
            ),
        }
    return {"detected": False}


def extract_identifiers_from_text(text: str) -> dict[str, list[Any]]:
    dois_seen: dict[str, dict[str, str]] = {}
    for m in DOI_TEXT_RE.finditer(text):
        info = normalize_doi(m.group(0))
        if info and info["normalized"] not in dois_seen:
            dois_seen[info["normalized"]] = info
    pmids = sorted({m.group(1) for m in PMID_TEXT_RE.finditer(text)})
    pmcids = sorted({m.group(1).upper() for m in PMCID_TEXT_RE.finditer(text)})
    arxivs_seen: dict[str, dict[str, str | None]] = {}
    for m in ARXIV_TEXT_RE.finditer(text):
        info = normalize_arxiv(m.group(1))
        if info and info["normalized"] not in arxivs_seen:
            arxivs_seen[str(info["normalized"])] = info
    return {
        "dois": list(dois_seen.values()),
        "pmids": pmids,
        "pmcids": pmcids,
        "arxivs": list(arxivs_seen.values()),
    }


# ---------------------------------------------------------------------------
# HTML / BibTeX / RIS / PDF Lightweight Stdlib Parsers
# ---------------------------------------------------------------------------

class ArticleHTMLParser(html.parser.HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.in_title = False
        self.skip_depth = 0
        self.title_parts: list[str] = []
        self.text_parts: list[str] = []
        self.meta: dict[str, list[str]] = {}

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        if t == "title":
            self.in_title = True
        elif t in {"script", "style", "noscript"}:
            self.skip_depth += 1
        elif t == "meta":
            ad = {k.lower(): (v or "") for k, v in attrs}
            key = (ad.get("name") or ad.get("property") or "").strip().lower()
            val = ad.get("content", "").strip()
            if key and val:
                self.meta.setdefault(key, []).append(val)

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t == "title":
            self.in_title = False
        elif t in {"script", "style", "noscript"} and self.skip_depth > 0:
            self.skip_depth -= 1

    def handle_data(self, data: str) -> None:
        if self.in_title:
            self.title_parts.append(data)
        if self.skip_depth == 0:
            s = data.strip()
            if s:
                self.text_parts.append(s)


def parse_bibtex(text: str) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    for m in re.finditer(r"@(\w+)\s*\{\s*([^,\s]+)\s*,(.*?)\n\s*\}", text, re.S):
        entry_type = m.group(1).lower()
        cite_key = m.group(2).strip()
        body = m.group(3)
        fields: dict[str, Any] = {"_entry_type": entry_type, "id": cite_key}
        for fm in re.finditer(r"(\w+)\s*=\s*(?:\{((?:[^{}]|\{[^{}]*\})*)\}|\"([^\"]*)\"|(\d+))", body, re.S):
            k = fm.group(1).lower()
            v = fm.group(2) if fm.group(2) is not None else (fm.group(3) if fm.group(3) is not None else fm.group(4))
            fields[k] = re.sub(r"\s+", " ", (v or "").strip())
        entries.append(fields)
    return entries


def parse_ris(text: str) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    cur: dict[str, Any] = {}
    tag_map = {
        "TY": "document_type", "TI": "title", "T1": "title", "DO": "doi",
        "PY": "pub_year", "Y1": "publication_date", "DA": "publication_date",
        "JO": "venue", "JF": "venue", "T2": "venue", "AB": "abstract",
        "ID": "id", "AN": "source_record_id", "UR": "url",
    }
    for line in text.splitlines():
        m = re.match(r"^([A-Z0-9]{2})\s{1,2}-\s?(.*)$", line)
        if not m:
            continue
        tag, val = m.group(1), m.group(2).strip()
        if tag == "ER":
            if cur:
                entries.append(cur)
                cur = {}
            continue
        if tag in {"AU", "A1"}:
            cur.setdefault("authors", []).append(val)
        elif tag in tag_map:
            cur[tag_map[tag]] = val
    if cur:
        entries.append(cur)
    return entries


def extract_pdf_text_best_effort(path: Path, raw_bytes: bytes) -> tuple[str, str, dict[str, Any]]:
    """Best-effort PDF extraction using pdftotext if on PATH, else raw PDF metadata scan."""
    meta: dict[str, Any] = {}
    pdftotext = shutil.which("pdftotext")
    if pdftotext:
        try:
            proc = subprocess.run(
                [pdftotext, str(path), "-"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=15,
            )
            if proc.returncode == 0 and proc.stdout.strip():
                meta["extractor"] = "pdftotext"
                return proc.stdout, "binary_pdf_text_extracted", meta
            meta["pdftotext_error"] = (proc.stderr or f"exit={proc.returncode}").strip()[:200]
        except Exception as exc:
            meta["pdftotext_error"] = f"{type(exc).__name__}: {exc}"

    # Fallback: scan ASCII/Latin-1 header/info dict and uncompressed text for DOIs/Title
    latin = raw_bytes.decode("latin-1", errors="ignore")
    t_match = re.search(r"/Title\s*\(([^()]{3,300})\)", latin)
    a_match = re.search(r"/Author\s*\(([^()]{2,200})\)", latin)
    if t_match:
        meta["pdf_info_title"] = t_match.group(1).strip()
    if a_match:
        meta["pdf_info_author"] = a_match.group(1).strip()
    meta["extractor"] = "stdlib_pdf_header_fallback"
    return latin, "binary_pdf_needs_pdf_tool", meta


def parse_markdown_tables(text: str) -> list[dict[str, Any]]:
    """Extract simple GitHub-flavored Markdown tables with exact 1-based line numbers."""
    lines = text.splitlines()
    tables: list[dict[str, Any]] = []
    i = 0
    while i < len(lines) - 1:
        line = lines[i].strip()
        nxt = lines[i + 1].strip()
        if line.startswith("|") and "|" in line[1:] and re.match(r"^\|[\s:\-|]+\|$", nxt):
            headers = [c.strip() for c in line.strip("|").split("|")]
            rows: list[dict[str, Any]] = []
            j = i + 2
            while j < len(lines) and lines[j].strip().startswith("|"):
                vals = [c.strip() for c in lines[j].strip().strip("|").split("|")]
                row = {headers[k]: (vals[k] if k < len(vals) else "") for k in range(len(headers))}
                row["_line"] = j + 1
                rows.append(row)
                j += 1
            tables.append({"headers": headers, "rows": rows, "start_line": i + 1})
            i = j
            continue
        i += 1
    return tables


def parse_markdown_frontmatter(text: str) -> tuple[dict[str, Any], str]:
    m = re.match(r"^---\r?\n(.*?)\r?\n---\r?\n(.*)$", text, re.S)
    if not m:
        return {}, text
    fm: dict[str, Any] = {}
    for line in m.group(1).splitlines():
        kv = re.match(r"^([A-Za-z0-9_\-]+)\s*:\s*(.+?)\s*$", line)
        if kv:
            val = kv.group(2).strip().strip("\"'")
            fm[kv.group(1).strip()] = val
    return fm, m.group(2)


# ---------------------------------------------------------------------------
# Output Contract Analyzer
# ---------------------------------------------------------------------------

def analyze_output_contract(contract: Any) -> dict[str, Any]:
    if contract is None:
        return {
            "present": False,
            "kind": "absent",
            "required_fields": [],
            "allowed_fields": [],
            "additional_properties_allowed": None,
            "enum_constraints": {},
            "expected_output_paths": [],
            "partial_allowed": None,
        }

    info: dict[str, Any] = {
        "present": True,
        "kind": "unknown",
        "required_fields": [],
        "allowed_fields": [],
        "additional_properties_allowed": None,
        "enum_constraints": {},
        "expected_output_paths": [],
        "partial_allowed": None,
    }

    if isinstance(contract, dict):
        is_json_schema = (
            "$schema" in contract
            or ("properties" in contract and isinstance(contract.get("properties"), dict))
            or (contract.get("type") == "object" and ("required" in contract or "properties" in contract))
        )
        if is_json_schema:
            info["kind"] = "json_schema"
            props = contract.get("properties") if isinstance(contract.get("properties"), dict) else {}
            req = contract.get("required") if isinstance(contract.get("required"), list) else []
            info["required_fields"] = [str(x) for x in req]
            info["allowed_fields"] = sorted(str(k) for k in props.keys())
            if "additionalProperties" in contract:
                info["additional_properties_allowed"] = bool(contract["additionalProperties"])
            enums: dict[str, list[Any]] = {}
            for k, v in props.items():
                if isinstance(v, dict) and isinstance(v.get("enum"), list):
                    enums[str(k)] = v["enum"]
            info["enum_constraints"] = enums
        else:
            info["kind"] = "dict_template"
            # Check for nested schema/fields conventions
            if isinstance(contract.get("required_fields"), list):
                info["required_fields"] = [str(x) for x in contract["required_fields"]]
            elif isinstance(contract.get("fields"), dict):
                info["required_fields"] = list(contract["fields"].keys())
                info["allowed_fields"] = list(contract["fields"].keys())
            else:
                info["required_fields"] = [str(k) for k in contract.keys()]
                info["allowed_fields"] = [str(k) for k in contract.keys()]
            if isinstance(contract.get("additional_properties"), bool):
                info["additional_properties_allowed"] = contract["additional_properties"]
            elif isinstance(contract.get("additionalProperties"), bool):
                info["additional_properties_allowed"] = contract["additionalProperties"]

        # Look for expected output paths & partial support clues anywhere in contract
        raw_dump = json.dumps(contract, ensure_ascii=False)
        paths = sorted(set(re.findall(r"/app/output/[A-Za-z0-9_.\-/]+", raw_dump)))
        info["expected_output_paths"] = paths
        if re.search(r"\bpartial\b", raw_dump, re.IGNORECASE):
            info["partial_allowed"] = True

    elif isinstance(contract, list):
        info["kind"] = "field_list"
        req_fields: list[str] = []
        all_fields: list[str] = []
        enums = {}
        for item in contract:
            if isinstance(item, str):
                req_fields.append(item)
                all_fields.append(item)
            elif isinstance(item, dict):
                name = item.get("name") or item.get("field") or item.get("key")
                if name:
                    name_s = str(name)
                    all_fields.append(name_s)
                    if item.get("required", True):
                        req_fields.append(name_s)
                    if isinstance(item.get("enum"), list):
                        enums[name_s] = item["enum"]
        info["required_fields"] = req_fields
        info["allowed_fields"] = all_fields
        info["enum_constraints"] = enums

    return info


# ---------------------------------------------------------------------------
# Record & Date Extraction from Arbitrary Structured Objects
# ---------------------------------------------------------------------------

def extract_authors(obj: dict[str, Any]) -> list[str]:
    for key in ("authors", "author", "authorString", "author_list", "creators", "citation_author"):
        val = obj.get(key)
        if not val:
            continue
        if isinstance(val, str):
            parts = [p.strip() for p in re.split(r";|\band\b|,", val) if p.strip()]
            return parts if len(parts) <= 50 else parts[:50]
        if isinstance(val, list):
            out: list[str] = []
            for a in val:
                if isinstance(a, str) and a.strip():
                    out.append(a.strip())
                elif isinstance(a, dict):
                    full = a.get("fullName") or a.get("name") or a.get("full_name")
                    if not full:
                        fam = a.get("family") or a.get("lastName") or a.get("surname") or ""
                        giv = a.get("given") or a.get("firstName") or a.get("initials") or ""
                        full = f"{fam}, {giv}".strip(", ")
                    if full:
                        out.append(str(full).strip())
            if out:
                return out
    return []


def extract_title(obj: dict[str, Any]) -> str | None:
    for key in ("citation_title", "article_title", "paper_title", "document_title", "dc.title", "title", "name"):
        val = obj.get(key)
        if isinstance(val, str) and val.strip():
            return re.sub(r"\s+", " ", val.strip())
        if isinstance(val, list) and val and isinstance(val[0], str) and val[0].strip():
            return re.sub(r"\s+", " ", val[0].strip())
    return None


def extract_venue(obj: dict[str, Any]) -> str | None:
    for key in ("container-title", "journalTitle", "journal_title", "journal", "venue", "publisher", "source_journal", "citation_journal_title"):
        val = obj.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip()
        if isinstance(val, list) and val and isinstance(val[0], str) and val[0].strip():
            return val[0].strip()
        if isinstance(val, dict):
            for sk in ("title", "name", "isoabbreviation"):
                if isinstance(val.get(sk), str) and val[sk].strip():
                    return val[sk].strip()
    return None


def extract_identifiers_from_dict(obj: dict[str, Any]) -> dict[str, Any]:
    doi_info: dict[str, str] | None = None
    pmid: str | None = None
    pmcid: str | None = None
    arxiv_info: dict[str, str | None] | None = None
    other_ids: dict[str, Any] = {}

    # Flatten nested identifiers/external_ids dict or list
    candidate_pairs: list[tuple[str, Any]] = list(obj.items())
    for nested_k in ("identifiers", "external_ids", "externalIds", "ids", "articleIds"):
        nv = obj.get(nested_k)
        if isinstance(nv, dict):
            candidate_pairs.extend(nv.items())
        elif isinstance(nv, list):
            for item in nv:
                if isinstance(item, dict):
                    t = item.get("type") or item.get("id_type") or item.get("scheme")
                    v = item.get("value") or item.get("id")
                    if t and v is not None:
                        candidate_pairs.append((str(t), v))

    for k, v in candidate_pairs:
        nk = norm_key(k)
        if v is None or v == "":
            continue
        if nk in {"doi", "doi_raw", "doi_normalized", "citation_doi", "prism_doi"}:
            if doi_info is None:
                cand = v[0] if isinstance(v, list) and v else v
                doi_info = normalize_doi(str(cand))
        elif nk in {"pmid", "pubmed_id", "citation_pmid"}:
            if pmid is None:
                pmid = normalize_pmid(v)
        elif nk in {"pmcid", "pmc_id", "pmc"}:
            if pmcid is None:
                pmcid = normalize_pmcid(str(v))
        elif nk in {"arxiv", "arxiv_id", "eprint"}:
            if arxiv_info is None:
                arxiv_info = normalize_arxiv(str(v))
        elif nk in {"id", "uid", "record_id", "source_record_id", "local_key", "paper_id", "doc_id", "document_id", "work_id", "openalex_id", "s2_id", "isbn", "issn"}:
            if isinstance(v, (str, int)):
                other_ids[nk] = str(v)
                # Also check if generic `id` itself is an exact DOI/PMCID/arXiv (never guess PMID from generic int!)
                sv = str(v)
                if doi_info is None and sv.lower().startswith(("10.", "doi:", "http://doi.org/", "https://doi.org/")):
                    doi_info = normalize_doi(sv)
                if pmcid is None and re.fullmatch(r"PMC\d{5,10}", sv.strip(), re.IGNORECASE):
                    pmcid = normalize_pmcid(sv)
                if arxiv_info is None and sv.lower().startswith("arxiv:"):
                    arxiv_info = normalize_arxiv(sv)
        elif nk == "url" and isinstance(v, str):
            if doi_info is None and "doi.org/10." in v.lower():
                doi_info = normalize_doi(v)
            if arxiv_info is None and "arxiv.org/" in v.lower():
                arxiv_info = normalize_arxiv(v)

    # Europe PMC uses `source: "MED"` + `id: "38123456"`
    if pmid is None and str(obj.get("source", "")).upper() == "MED" and obj.get("id"):
        pmid = normalize_pmid(obj.get("id"))

    return {
        "doi_raw": doi_info["raw"] if doi_info else None,
        "doi_normalized": doi_info["normalized"] if doi_info else None,
        "doi_normalization_rule": doi_info["rule"] if doi_info else None,
        "pmid": pmid,
        "pmcid": pmcid,
        "arxiv_raw": arxiv_info["raw"] if arxiv_info else None,
        "arxiv_normalized": arxiv_info["normalized"] if arxiv_info else None,
        "arxiv_base": arxiv_info["base"] if arxiv_info else None,
        "arxiv_version": arxiv_info["version"] if arxiv_info else None,
        "other_ids": other_ids,
    }


def extract_dates_from_dict(obj: dict[str, Any]) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    pub_dates: list[dict[str, Any]] = []
    local_dates: list[dict[str, Any]] = []
    other_dates: list[dict[str, Any]] = []

    for k, v in obj.items():
        if v is None or v == "":
            continue
        nk = norm_key(k)
        if nk in PUB_DATE_KEYS or k in PUB_DATE_KEYS:
            entry = extract_date_entry(k, v)
            if entry:
                pub_dates.append(entry)
        elif nk in LOCAL_INDEX_DATE_KEYS or k in LOCAL_INDEX_DATE_KEYS:
            entry = extract_date_entry(k, v)
            if entry:
                local_dates.append(entry)
        elif nk in AMBIGUOUS_DATE_KEYS or k in AMBIGUOUS_DATE_KEYS:
            entry = extract_date_entry(k, v)
            if entry:
                entry["semantics"] = "ambiguous_requires_verification"
                other_dates.append(entry)
    return pub_dates, local_dates, other_dates


def extract_relations_and_status(obj: dict[str, Any], locator: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    relations: list[dict[str, Any]] = []
    statuses: list[dict[str, Any]] = []

    # Crossref `relation` dict: {"is-preprint-of": [{"id-type": "doi", "id": "..."}]}
    rel_obj = obj.get("relation") or obj.get("relations")
    if isinstance(rel_obj, dict):
        for rtype, rlist in rel_obj.items():
            items = rlist if isinstance(rlist, list) else [rlist]
            for idx, it in enumerate(items):
                if isinstance(it, dict):
                    tid = it.get("id") or it.get("doi") or it.get("target")
                    ttype = it.get("id-type") or it.get("id_type") or it.get("type") or "unknown"
                    if tid:
                        dnorm = normalize_doi(str(tid)) if str(ttype).lower() == "doi" or str(tid).lower().startswith("10.") else None
                        relations.append({
                            "relation_type": str(rtype).lower(),
                            "target_id_raw": str(tid),
                            "target_id_normalized": dnorm["normalized"] if dnorm else str(tid).strip(),
                            "target_id_type": str(ttype).lower(),
                            "locator": f"{locator}.relation.{rtype}[{idx}]",
                        })
                elif isinstance(it, str) and it.strip():
                    dnorm = normalize_doi(it)
                    relations.append({
                        "relation_type": str(rtype).lower(),
                        "target_id_raw": it,
                        "target_id_normalized": dnorm["normalized"] if dnorm else it.strip(),
                        "target_id_type": "doi" if dnorm else "unknown",
                        "locator": f"{locator}.relation.{rtype}[{idx}]",
                    })
    elif isinstance(rel_obj, list):
        for idx, it in enumerate(rel_obj):
            if isinstance(it, dict):
                rtype = it.get("type") or it.get("relation") or it.get("relation_type")
                tid = it.get("target") or it.get("id") or it.get("doi")
                if rtype and tid:
                    dnorm = normalize_doi(str(tid))
                    relations.append({
                        "relation_type": str(rtype).lower(),
                        "target_id_raw": str(tid),
                        "target_id_normalized": dnorm["normalized"] if dnorm else str(tid).strip(),
                        "target_id_type": "doi" if dnorm else str(it.get("id_type", "unknown")),
                        "locator": f"{locator}.relations[{idx}]",
                    })

    # Explicit flat relation keys
    for flat_k, rtype in (
        ("preprint_doi", "has-preprint"),
        ("published_doi", "is-preprint-of"),
        ("published_version_doi", "is-preprint-of"),
        ("retraction_of", "retraction-of"),
        ("retracted_by", "is-retracted-by"),
        ("correction_of", "correction-of"),
        ("supersedes", "replaces"),
    ):
        if obj.get(flat_k):
            tid = str(obj[flat_k])
            dnorm = normalize_doi(tid)
            relations.append({
                "relation_type": rtype,
                "target_id_raw": tid,
                "target_id_normalized": dnorm["normalized"] if dnorm else tid.strip(),
                "target_id_type": "doi" if dnorm else "unknown",
                "locator": f"{locator}.{flat_k}",
            })

    # Crossref `update-to` / `updated-by`
    for uk in ("update-to", "updated-by", "updates"):
        uval = obj.get(uk)
        if isinstance(uval, list):
            for idx, u in enumerate(uval):
                if isinstance(u, dict):
                    utype = str(u.get("type") or u.get("label") or uk).lower()
                    udoi = u.get("DOI") or u.get("doi")
                    statuses.append({
                        "kind": utype,
                        "raw_value": u,
                        "locator": f"{locator}.{uk}[{idx}]",
                    })
                    if udoi:
                        dnorm = normalize_doi(str(udoi))
                        relations.append({
                            "relation_type": utype,
                            "target_id_raw": str(udoi),
                            "target_id_normalized": dnorm["normalized"] if dnorm else str(udoi).strip(),
                            "target_id_type": "doi" if dnorm else "unknown",
                            "locator": f"{locator}.{uk}[{idx}]",
                        })

    # Explicit retraction / correction / version / status flags
    for sk in ("is_retracted", "retracted", "retraction_status", "correction_status", "version", "publication_status", "update_type", "pubType", "type"):
        if sk in obj and obj[sk] not in (None, "", False):
            sv = str(obj[sk]).lower()
            if sk in {"is_retracted", "retracted", "retraction_status", "correction_status", "version", "update_type"} or any(
                tok in sv for tok in ("retract", "errat", "corrigend", "withdraw", "preprint", "posted-content", "correction")
            ):
                statuses.append({
                    "kind": norm_key(sk),
                    "raw_value": obj[sk],
                    "locator": f"{locator}.{sk}",
                })

    return relations, statuses


def build_canonical_record(
    rec_uid: str,
    obj: dict[str, Any],
    origin_category: str,
    provider: str,
    locator: str,
    file_sha256: str,
) -> dict[str, Any]:
    ids = extract_identifiers_from_dict(obj)
    pub_dates, local_dates, other_dates = extract_dates_from_dict(obj)
    relations, statuses = extract_relations_and_status(obj, locator)
    title = extract_title(obj)
    authors = extract_authors(obj)
    venue = extract_venue(obj)
    doc_type = obj.get("type") or obj.get("document_type") or obj.get("pubType") or obj.get("_entry_type")
    if isinstance(doc_type, list):
        doc_type = ", ".join(str(x) for x in doc_type)

    source_record_id = (
        obj.get("source_record_id")
        or obj.get("record_id")
        or obj.get("local_key")
        or obj.get("id")
        or obj.get("uid")
        or ids["doi_normalized"]
        or ids["pmid"]
        or ids["pmcid"]
        or ids["arxiv_normalized"]
    )
    abstract_val = obj.get("abstract") or obj.get("abstractText")
    full_text_val = obj.get("full_text") or obj.get("fullText") or obj.get("body") or obj.get("text")

    missing_or_null: list[str] = []
    for k in ("title", "authors", "doi", "abstract", "venue"):
        if k == "title" and not title:
            missing_or_null.append("title:absent")
        elif k == "authors" and not authors:
            missing_or_null.append("authors:absent")
        elif k == "doi" and not ids["doi_normalized"]:
            raw_d = obj.get("doi") if "doi" in obj else obj.get("DOI")
            missing_or_null.append("doi:explicit_null" if ("doi" in obj or "DOI" in obj) and raw_d is None else "doi:absent")
        elif k == "abstract" and not abstract_val:
            missing_or_null.append("abstract:absent")
        elif k == "venue" and not venue:
            missing_or_null.append("venue:absent")

    return {
        "record_uid": rec_uid,
        "origin_category": origin_category,
        "provider": provider,
        "source_record_id": str(source_record_id) if source_record_id is not None else None,
        "locator": locator,
        "source_file_sha256": file_sha256,
        "title": title,
        "authors": authors,
        "venue": venue,
        "document_type": str(doc_type) if doc_type is not None else None,
        "identifiers": ids,
        "publication_dates": pub_dates,
        "local_or_indexing_timestamps": local_dates,
        "other_dates": other_dates,
        "late_import_signal": compute_late_import_signal(pub_dates, local_dates),
        "explicit_relations": relations,
        "status_signals": statuses,
        "abstract_present": bool(abstract_val and str(abstract_val).strip()),
        "full_text_present": bool(full_text_val and str(full_text_val).strip()),
        "null_or_missing_fields": missing_or_null,
    }


# ---------------------------------------------------------------------------
# File Loading & Format Parsing
# ---------------------------------------------------------------------------

def load_file_content(path: Path, rel_path: str) -> dict[str, Any]:
    raw_bytes = path.read_bytes()
    size_bytes = len(raw_bytes)
    digest_sha = sha256_bytes(raw_bytes)
    ext = path.suffix.lower()

    entry: dict[str, Any] = {
        "rel_path": rel_path,
        "abs_path": str(path),
        "size_bytes": size_bytes,
        "sha256": digest_sha,
        "ext": ext,
        "detected_format": "unknown",
        "readability": "readable",
        "parse_status": "ok",
        "parse_error": None,
        "parsed": None,
        "raw_text": None,
        "extra_meta": {},
    }

    if size_bytes == 0:
        entry["readability"] = "empty"
        entry["parse_status"] = "empty"
        return entry

    if ext == ".pdf" or raw_bytes.startswith(b"%PDF-"):
        entry["detected_format"] = "pdf"
        text, readability, pdf_meta = extract_pdf_text_best_effort(path, raw_bytes)
        entry["readability"] = readability
        entry["parse_status"] = "ok" if readability == "binary_pdf_text_extracted" else "partial_binary_header_only"
        entry["raw_text"] = text
        entry["extra_meta"] = pdf_meta
        return entry

    # Decode text
    try:
        text = raw_bytes.decode("utf-8")
    except UnicodeDecodeError:
        if b"\x00" in raw_bytes[:4096]:
            entry["detected_format"] = "binary"
            entry["readability"] = "unreadable_binary"
            entry["parse_status"] = "unreadable_binary"
            return entry
        text = raw_bytes.decode("latin-1", errors="replace")
        entry["extra_meta"]["encoding_fallback"] = "latin-1"

    entry["raw_text"] = text
    stripped = text.lstrip()

    if ext == ".json" or (ext == "" and stripped.startswith(("{", "["))):
        entry["detected_format"] = "json"
        try:
            entry["parsed"] = json.loads(text)
        except json.JSONDecodeError as exc:
            entry["readability"] = "parse_error"
            entry["parse_status"] = "parse_error"
            entry["parse_error"] = f"JSONDecodeError line {exc.lineno} col {exc.colno}: {exc.msg}"
        return entry

    if ext in {".jsonl", ".ndjson"}:
        entry["detected_format"] = "jsonl"
        items: list[dict[str, Any]] = []
        line_errors: list[dict[str, Any]] = []
        for idx, line in enumerate(text.splitlines(), start=1):
            s = line.strip()
            if not s:
                continue
            try:
                obj = json.loads(s)
                items.append({"_line": idx, "value": obj})
            except json.JSONDecodeError as exc:
                line_errors.append({"line": idx, "error": exc.msg})
        entry["parsed"] = items
        if line_errors:
            entry["parse_status"] = "partial_parse_error" if items else "parse_error"
            entry["readability"] = "partial_parse_error" if items else "parse_error"
            entry["parse_error"] = f"{len(line_errors)} malformed JSONL line(s); first at line {line_errors[0]['line']}"
            entry["extra_meta"]["line_errors"] = line_errors[:20]
        return entry

    if ext in {".csv", ".tsv"}:
        entry["detected_format"] = "tsv" if ext == ".tsv" else "csv"
        delim = "\t" if ext == ".tsv" else ","
        try:
            reader = csv.DictReader(io.StringIO(text), delimiter=delim)
            headers = list(reader.fieldnames or [])
            rows: list[dict[str, Any]] = []
            for r_idx, row in enumerate(reader, start=2):
                rows.append({"_row": r_idx, "data": dict(row)})
            entry["parsed"] = {"headers": headers, "rows": rows}
        except Exception as exc:
            entry["readability"] = "parse_error"
            entry["parse_status"] = "parse_error"
            entry["parse_error"] = f"CSV parse error: {exc}"
        return entry

    if ext in {".xml", ".nxml", ".graphml"} or (stripped.startswith("<?xml") and ext not in {".html", ".htm"}):
        entry["detected_format"] = "xml"
        try:
            root = ET.fromstring(text)
            entry["parsed"] = root
            entry["extra_meta"]["xml_root_tag"] = local_tag(root.tag)
        except ET.ParseError as exc:
            entry["readability"] = "parse_error"
            entry["parse_status"] = "parse_error"
            entry["parse_error"] = f"XML ParseError: {exc}"
        return entry

    if ext in {".html", ".htm"} or stripped.lower().startswith(("<!doctype html", "<html")):
        entry["detected_format"] = "html"
        parser = ArticleHTMLParser()
        try:
            parser.feed(text)
            entry["parsed"] = {
                "title": re.sub(r"\s+", " ", "".join(parser.title_parts)).strip(),
                "meta": parser.meta,
                "text": "\n".join(parser.text_parts),
            }
        except Exception as exc:
            entry["readability"] = "parse_error"
            entry["parse_status"] = "parse_error"
            entry["parse_error"] = f"HTML parse error: {exc}"
        return entry

    if ext == ".bib":
        entry["detected_format"] = "bibtex"
        entry["parsed"] = parse_bibtex(text)
        return entry

    if ext == ".ris":
        entry["detected_format"] = "ris"
        entry["parsed"] = parse_ris(text)
        return entry

    if ext in {".md", ".markdown"}:
        entry["detected_format"] = "markdown"
        fm, body = parse_markdown_frontmatter(text)
        tables = parse_markdown_tables(text)
        headings = [m.group(2).strip() for m in re.finditer(r"^(#{1,6})\s+(.+)$", body, re.M)]
        entry["parsed"] = {"frontmatter": fm, "headings": headings, "tables": tables, "body": body}
        return entry

    if ext in {".txt", ".rst", ".yaml", ".yml"}:
        entry["detected_format"] = "yaml" if ext in {".yaml", ".yml"} else "text"
        entry["parsed"] = {"text": text}
        return entry

    entry["detected_format"] = "text"
    entry["parsed"] = {"text": text}
    return entry


# ---------------------------------------------------------------------------
# Content-First Packet File Classification
# ---------------------------------------------------------------------------

def _is_edge_dict(d: Any) -> bool:
    if not isinstance(d, dict):
        return False
    nks = {norm_key(k) for k in d.keys()}
    has_citing = any(k in nks for k in GRAPH_CITING_KEYS)
    has_cited = any(k in nks for k in GRAPH_CITED_KEYS)
    return has_citing and has_cited


def _is_crossref_payload(obj: Any) -> bool:
    if not isinstance(obj, dict):
        return False
    if obj.get("message-type") in {"work-list", "work", "journal", "member"}:
        return True
    msg = obj.get("message")
    if isinstance(msg, dict) and ("items" in msg or "DOI" in msg or "total-results" in msg):
        return True
    return False


def _is_europepmc_payload(obj: Any) -> bool:
    if not isinstance(obj, dict):
        return False
    if "resultList" in obj and isinstance(obj.get("resultList"), dict):
        return True
    if "referenceList" in obj or "citationList" in obj:
        return True
    if "hitCount" in obj and ("request" in obj or "version" in obj):
        return True
    return False


def _detect_provider_name(obj: Any, rel_path: str) -> str:
    low_path = rel_path.lower()
    if isinstance(obj, dict):
        for k in ("provider", "source_api", "api", "source", "service"):
            v = obj.get(k)
            if isinstance(v, str) and v.strip():
                vl = v.lower()
                if "crossref" in vl:
                    return "crossref"
                if "europe" in vl or "epmc" in vl:
                    return "europe_pmc"
                if "pubmed" in vl or "ncbi" in vl:
                    return "pubmed"
                if "arxiv" in vl:
                    return "arxiv"
                if "openalex" in vl:
                    return "openalex"
                if "semantic" in vl:
                    return "semantic_scholar"
                return vl.strip()
        if _is_crossref_payload(obj) or _is_crossref_payload(obj.get("response") or obj.get("payload") or obj.get("body")):
            return "crossref"
        if _is_europepmc_payload(obj) or _is_europepmc_payload(obj.get("response") or obj.get("payload") or obj.get("body")):
            return "europe_pmc"
    if "crossref" in low_path:
        return "crossref"
    if "europepmc" in low_path or "europe_pmc" in low_path or "epmc" in low_path:
        return "europe_pmc"
    if "pubmed" in low_path:
        return "pubmed"
    if "arxiv" in low_path:
        return "arxiv"
    if "publisher" in low_path or "nature" in low_path or "springer" in low_path or "elsevier" in low_path or "wiley" in low_path:
        return "publisher"
    return "provider_unknown"


def classify_packet_file(finfo: dict[str, Any]) -> tuple[str, list[str], list[str]]:
    """Classify a file into one of the 6 canonical categories using content first."""
    rel = finfo["rel_path"]
    low = rel.lower()
    fname = Path(rel).name.lower()
    fmt = finfo["detected_format"]
    parsed = finfo["parsed"]
    reasons: list[str] = []
    secondary: list[str] = []

    # 0. Exact root control files
    if rel == "case.json" or fname == "case.json":
        return "other", ["root_case_manifest"], ["case_metadata"]
    if rel in {"task.md", "prompt.md", "instructions.md"} or fname == "task.md":
        return "other", ["task_instruction_file"], ["task_instruction"]

    # 1. PDF -> source_documents (unless clearly an instruction/non-paper)
    if fmt == "pdf":
        return "source_documents", ["pdf_document"], secondary

    # 2. XML classification
    if fmt == "xml" and isinstance(parsed, ET.Element):
        root_tag = local_tag(parsed.tag).lower()
        if root_tag == "graphml" or parsed.find(".//{*}edge") is not None:
            return "reference_graphs", [f"xml_root:{root_tag}"], secondary
        if root_tag in {"responsewrapper", "pubmedarticleset", "esearchresult", "esummaryresult", "feed"}:
            return "provider_responses", [f"xml_provider_root:{root_tag}"], secondary
        if root_tag in {"article", "pmc-articleset", "jats"}:
            return "source_documents", [f"xml_article_root:{root_tag}"], ["embedded_references_possible"]
        if any(tok in low for tok in ("response", "crossref", "europepmc", "epmc", "provider", "publisher_resp")):
            return "provider_responses", ["xml_path_provider_hint"], secondary
        if any(tok in low for tok in ("graph", "edge", "citation")):
            return "reference_graphs", ["xml_path_graph_hint"], secondary
        return "source_documents", [f"xml_generic_document:{root_tag}"], secondary

    # 3. HTML classification
    if fmt == "html" and isinstance(parsed, dict):
        meta = parsed.get("meta") or {}
        has_article_meta = any(k.startswith(("citation_", "dc.", "prism.")) for k in meta.keys())
        if any(tok in low for tok in ("response", "provider", "api/", "crossref", "europepmc", "epmc", "publisher_resp")):
            if has_article_meta:
                secondary.append("contains_article_metadata")
            return "provider_responses", ["html_provider_response"], secondary
        if has_article_meta or any(tok in low for tok in ("doc", "paper", "article", "source", "corpus", "fulltext")):
            return "source_documents", ["html_scientific_article"], secondary
        return "other", ["html_other"], secondary

    # 4. JSON classification
    if fmt == "json" and parsed is not None:
        if isinstance(parsed, dict):
            nks = {norm_key(k) for k in parsed.keys()}
            inner = parsed.get("response") or parsed.get("payload") or parsed.get("body") or parsed.get("data")

            # 4a. Reference graph JSON
            for ek in ("edges", "links", "citation_edges", "reference_edges"):
                ev = parsed.get(ek)
                if isinstance(ev, list) and (not ev or _is_edge_dict(ev[0])):
                    return "reference_graphs", [f"json_has_{ek}"], secondary
            if "nodes" in nks and ("edges" in nks or "links" in nks):
                return "reference_graphs", ["json_nodes_and_edges"], secondary

            # 4b. Explicit provider response (Crossref / Europe PMC / envelope)
            if _is_crossref_payload(parsed) or _is_crossref_payload(inner):
                if "request" in nks or "query" in nks or (isinstance(parsed.get("message"), dict) and "query" in parsed["message"]):
                    secondary.append("query_log_embedded")
                return "provider_responses", ["crossref_payload_signature"], secondary
            if _is_europepmc_payload(parsed) or _is_europepmc_payload(inner):
                if "request" in nks:
                    secondary.append("query_log_embedded")
                return "provider_responses", ["europepmc_payload_signature"], secondary
            if any(k in nks for k in ("provider", "source_api", "http_status", "status_code")) and (
                any(k in nks for k in ("response", "payload", "body", "items", "results", "records", "hits", "error", "articles", "works"))
                or any(tok in low for tok in ("response", "provider", "crossref", "europepmc", "publisher"))
            ):
                if any(k in nks for k in ("request", "query", "query_string", "endpoint")):
                    secondary.append("query_log_embedded")
                return "provider_responses", ["provider_response_envelope"], secondary

            # 4c. Organizer-local incremental-import state
            state_hits = nks & LOCAL_STATE_MARKER_KEYS
            if state_hits or any(
                tok in low for tok in ("snapshot", "local_state", "import_state", "watermark", "incremental", "prior_state", "current_state", "sync_state", "state_")
            ):
                return "local_import_states", [f"local_state_keys:{sorted(state_hits)[:4]}"], secondary
            # Check dict-of-dicts representing {record_id: {local_state / imported_at / seen}}
            if parsed and all(isinstance(v, dict) for v in list(parsed.values())[:5]):
                sample_subkeys = set()
                for v in list(parsed.values())[:5]:
                    sample_subkeys.update(norm_key(sk) for sk in v.keys())
                if sample_subkeys & {"local_state", "imported_at", "import_status", "last_seen", "last_seen_at", "seen", "watermark"}:
                    return "local_import_states", ["dict_of_local_state_records"], secondary

            # 4d. Query log JSON
            q_hits = nks & QUERY_LOG_MARKER_KEYS
            if q_hits or any(tok in low for tok in ("query_log", "queries", "search_log", "iteration", "requests", "search_history")):
                return "query_logs", [f"query_log_keys:{sorted(q_hits)[:4]}"], secondary

            # 4e. Source document(s) JSON
            if any(k in nks for k in ("source_documents", "documents", "papers", "articles")) and not any(
                k in nks for k in ("provider", "http_status", "status_code", "hitcount", "total_results")
            ):
                return "source_documents", ["json_source_document_bundle"], secondary
            if any(k in nks for k in ("abstract", "full_text", "sections", "body", "methods", "results")) or (
                ("title" in nks and ("doi" in nks or "authors" in nks or "pmid" in nks))
                and any(tok in low for tok in ("doc", "paper", "source", "article", "corpus"))
            ):
                return "source_documents", ["json_single_source_document"], secondary

            if any(tok in low for tok in ("response", "crossref", "europepmc", "epmc", "publisher", "provider")):
                return "provider_responses", ["json_path_provider_hint"], secondary

        elif isinstance(parsed, list):
            if parsed and _is_edge_dict(parsed[0]):
                return "reference_graphs", ["json_list_of_edges"], secondary
            if parsed and isinstance(parsed[0], dict):
                k0 = {norm_key(k) for k in parsed[0].keys()}
                if k0 & {"snapshot_id", "local_state", "imported_at", "import_status", "last_seen_at", "watermark"}:
                    return "local_import_states", ["json_list_of_local_states"], secondary
                if k0 & {"query_id", "iteration", "iteration_id", "query_string", "search_query", "planned_query"} and not (k0 & {"abstract", "authors", "resultlist"}):
                    return "query_logs", ["json_list_of_queries"], secondary
                if any(tok in low for tok in ("snapshot", "state", "import", "watermark")):
                    return "local_import_states", ["json_list_state_path"], secondary
                if any(tok in low for tok in ("response", "provider", "crossref", "europepmc", "publisher")):
                    return "provider_responses", ["json_list_provider_path"], secondary
                if any(tok in low for tok in ("query", "search_log", "iteration")):
                    return "query_logs", ["json_list_query_path"], secondary
                if any(k in k0 for k in ("title", "doi", "abstract", "full_text", "authors")):
                    return "source_documents", ["json_list_of_source_documents"], secondary

    # 5. JSONL classification
    if fmt == "jsonl" and isinstance(parsed, list):
        sample = [it["value"] for it in parsed[:5] if isinstance(it, dict) and isinstance(it.get("value"), dict)]
        if sample:
            if _is_edge_dict(sample[0]):
                return "reference_graphs", ["jsonl_edges"], secondary
            k0 = {norm_key(k) for k in sample[0].keys()}
            if k0 & {"snapshot_id", "local_state", "imported_at", "import_status", "last_seen_at", "watermark"} or any(
                tok in low for tok in ("snapshot", "state", "import", "watermark")
            ):
                return "local_import_states", ["jsonl_local_states"], secondary
            if k0 & {"query_id", "iteration", "query_string", "search_query"} or any(tok in low for tok in ("query", "iteration", "search_log")):
                return "query_logs", ["jsonl_query_logs"], secondary
            if any(tok in low for tok in ("response", "provider", "crossref", "europepmc", "publisher")):
                return "provider_responses", ["jsonl_provider_responses"], secondary
            if any(k in k0 for k in ("title", "doi", "abstract", "full_text")):
                return "source_documents", ["jsonl_source_documents"], secondary

    # 6. CSV / TSV classification
    if fmt in {"csv", "tsv"} and isinstance(parsed, dict):
        nh = {norm_key(h) for h in parsed.get("headers", [])}
        if any(k in nh for k in GRAPH_CITING_KEYS) and any(k in nh for k in GRAPH_CITED_KEYS):
            return "reference_graphs", ["tabular_citing_cited_columns"], secondary
        if (nh & {"snapshot_id", "local_state", "imported_at", "import_status", "last_seen_at", "watermark", "prior_state", "current_state"}) or any(
            tok in low for tok in ("snapshot", "state", "import", "watermark")
        ):
            return "local_import_states", ["tabular_local_import_state"], secondary
        if (nh & {"query_id", "iteration", "iteration_id", "query_string", "search_query", "endpoint"}) or any(
            tok in low for tok in ("query", "iteration", "search_log")
        ):
            return "query_logs", ["tabular_query_log"], secondary
        if any(tok in low for tok in ("response", "provider", "crossref", "europepmc", "publisher")):
            return "provider_responses", ["tabular_provider_response"], secondary
        if nh & {"title", "doi", "pmid", "abstract"}:
            return "source_documents", ["tabular_source_documents"], secondary

    # 7. BibTeX / RIS
    if fmt in {"bibtex", "ris"}:
        if any(tok in low for tok in ("response", "provider", "crossref", "europepmc", "publisher")):
            return "provider_responses", [f"{fmt}_provider_export"], secondary
        return "source_documents", [f"{fmt}_bibliographic_source"], secondary

    # 8. Markdown / Text
    if fmt in {"markdown", "text", "yaml"}:
        if any(tok in low for tok in ("graph", "reference_graph", "citation_graph", "edges")):
            return "reference_graphs", ["text_graph_path_hint"], secondary
        if any(tok in low for tok in ("snapshot", "local_state", "import_state", "watermark", "incremental_state")):
            return "local_import_states", ["text_local_state_path_hint"], secondary
        if any(tok in low for tok in ("query_log", "queries", "search_log", "iterations", "search_history")):
            return "query_logs", ["text_query_log_path_hint"], secondary
        if any(tok in low for tok in ("response", "crossref", "europepmc", "publisher_resp")):
            return "provider_responses", ["text_provider_response_path_hint"], secondary
        if any(tok in low for tok in ("doc", "paper", "source", "article", "corpus", "fulltext")):
            return "source_documents", ["text_source_document_path_hint"], secondary
        # Content check for standalone scientific document in MD/TXT
        raw_t = finfo.get("raw_text") or ""
        if re.search(r"\babstract\b", raw_t, re.IGNORECASE) and (
            DOI_TEXT_RE.search(raw_t) or re.search(r"\b(references|introduction|methods|results)\b", raw_t, re.IGNORECASE)
        ):
            return "source_documents", ["text_scientific_document_structure"], secondary

    # Path fallbacks when parse failed (e.g., malformed JSON response!)
    if finfo["parse_status"] in {"parse_error", "unreadable_binary"}:
        if any(tok in low for tok in ("response", "provider", "crossref", "europepmc", "epmc", "publisher")):
            return "provider_responses", ["malformed_provider_response_by_path"], secondary
        if any(tok in low for tok in ("snapshot", "state", "import", "watermark")):
            return "local_import_states", ["malformed_local_state_by_path"], secondary
        if any(tok in low for tok in ("graph", "edge", "citation")):
            return "reference_graphs", ["malformed_graph_by_path"], secondary
        if any(tok in low for tok in ("query", "search_log", "iteration")):
            return "query_logs", ["malformed_query_log_by_path"], secondary
        if any(tok in low for tok in ("doc", "paper", "source", "article", "corpus")):
            return "source_documents", ["unreadable_source_doc_by_path"], secondary

    return "other", ["unclassified_auxiliary"], secondary


# ---------------------------------------------------------------------------
# Specialized Extractors (Source Docs, Provider Responses, Queries, Graphs, States)
# ---------------------------------------------------------------------------

class IntakeEngine:
    def __init__(self, input_dir: Path, expected_docs: int = 9) -> None:
        self.input_dir = input_dir
        self.expected_docs = expected_docs
        self.inventory: list[dict[str, Any]] = []
        self.files_by_category: dict[str, list[str]] = {
            "source_documents": [],
            "provider_responses": [],
            "reference_graphs": [],
            "query_logs": [],
            "local_import_states": [],
            "other": [],
        }
        self.records: list[dict[str, Any]] = []
        self.source_docs: list[dict[str, Any]] = []
        self.provider_branches: list[dict[str, Any]] = []
        self.query_trace: list[dict[str, Any]] = []
        self.raw_edges: list[dict[str, Any]] = []
        self.snapshots: list[dict[str, Any]] = []
        self.warnings: list[str] = []
        self.case_info: dict[str, Any] = {
            "case_id": None,
            "case_json_path": None,
            "case_json_parse_status": "not_found",
            "output_contract": None,
            "output_contract_analysis": analyze_output_contract(None),
            "task_md_path": None,
            "task_summary": {},
        }
        # Complete identifier universe across ALL /input files
        self.universe_dois_norm: set[str] = set()
        self.universe_dois_raw: set[str] = set()
        self.universe_pmids: set[str] = set()
        self.universe_pmcids: set[str] = set()
        self.universe_arxiv_full: set[str] = set()
        self.universe_arxiv_base: set[str] = set()
        self.universe_source_ids: set[str] = set()

        self._rec_seq = 0
        self._edge_seq = 0

    def _next_rec_uid(self) -> str:
        self._rec_seq += 1
        return f"rec_{self._rec_seq:04d}"

    def _next_edge_id(self) -> str:
        self._edge_seq += 1
        return f"edge_{self._edge_seq:04d}"

    def _register_ids(self, ids: dict[str, Any]) -> None:
        if ids.get("doi_normalized"):
            self.universe_dois_norm.add(ids["doi_normalized"])
        if ids.get("doi_raw"):
            self.universe_dois_raw.add(ids["doi_raw"])
        if ids.get("pmid"):
            self.universe_pmids.add(ids["pmid"])
        if ids.get("pmcid"):
            self.universe_pmcids.add(ids["pmcid"])
        if ids.get("arxiv_normalized"):
            self.universe_arxiv_full.add(ids["arxiv_normalized"])
        if ids.get("arxiv_base"):
            self.universe_arxiv_base.add(ids["arxiv_base"])
        for v in (ids.get("other_ids") or {}).values():
            if v:
                self.universe_source_ids.add(str(v))

    def _register_text_ids(self, text: str | None) -> dict[str, list[Any]]:
        if not text:
            return {"dois": [], "pmids": [], "pmcids": [], "arxivs": []}
        found = extract_identifiers_from_text(text)
        for d in found["dois"]:
            self.universe_dois_norm.add(d["normalized"])
            self.universe_dois_raw.add(d["raw"])
        self.universe_pmids.update(found["pmids"])
        self.universe_pmcids.update(found["pmcids"])
        for a in found["arxivs"]:
            if a.get("normalized"):
                self.universe_arxiv_full.add(str(a["normalized"]))
            if a.get("base"):
                self.universe_arxiv_base.add(str(a["base"]))
        return found

    def run(self) -> dict[str, Any]:
        if not self.input_dir.exists() or not self.input_dir.is_dir():
            self.warnings.append(f"Input directory does not exist: {self.input_dir}")
            return self._finalize()

        loaded_files: list[dict[str, Any]] = []
        for path in sorted(self.input_dir.rglob("*")):
            if path.is_dir():
                continue
            rel = path.relative_to(self.input_dir).as_posix()
            if path.is_symlink():
                self.inventory.append({
                    "rel_path": rel,
                    "size_bytes": 0,
                    "sha256": None,
                    "ext": path.suffix.lower(),
                    "detected_format": "symlink",
                    "readability": "symlink_skipped",
                    "parse_status": "skipped_symlink",
                    "parse_error": "Symlink inside /input skipped for safety",
                    "category": "other",
                    "classification_reasons": ["symlink"],
                    "secondary_roles": [],
                })
                self.files_by_category["other"].append(rel)
                self.warnings.append(f"Skipped symlink: {rel}")
                continue
            try:
                finfo = load_file_content(path, rel)
            except PermissionError as exc:
                self.inventory.append({
                    "rel_path": rel,
                    "size_bytes": 0,
                    "sha256": None,
                    "ext": path.suffix.lower(),
                    "detected_format": "unknown",
                    "readability": "permission_error",
                    "parse_status": "permission_error",
                    "parse_error": str(exc),
                    "category": "other",
                    "classification_reasons": ["permission_error"],
                    "secondary_roles": [],
                })
                self.files_by_category["other"].append(rel)
                self.warnings.append(f"PermissionError reading {rel}: {exc}")
                continue

            cat, reasons, secondary = classify_packet_file(finfo)
            finfo["category"] = cat
            finfo["classification_reasons"] = reasons
            finfo["secondary_roles"] = secondary
            loaded_files.append(finfo)

            self.files_by_category[cat].append(rel)
            self.inventory.append({
                "rel_path": rel,
                "size_bytes": finfo["size_bytes"],
                "sha256": finfo["sha256"],
                "ext": finfo["ext"],
                "detected_format": finfo["detected_format"],
                "readability": finfo["readability"],
                "parse_status": finfo["parse_status"],
                "parse_error": finfo["parse_error"],
                "category": cat,
                "classification_reasons": reasons,
                "secondary_roles": secondary,
            })

            # Scan all readable text for complete identifier universe
            self._register_text_ids(finfo.get("raw_text"))

        # Pass 1: case.json & task.md
        for finfo in loaded_files:
            fname = Path(finfo["rel_path"]).name.lower()
            if finfo["rel_path"] == "case.json" or (fname == "case.json" and self.case_info["case_json_path"] is None):
                self._extract_case_json(finfo)
            elif finfo["rel_path"] == "task.md" or (fname == "task.md" and self.case_info["task_md_path"] is None):
                self._extract_task_md(finfo)

        # Pass 2: category-specific deterministic parsing
        for finfo in loaded_files:
            cat = finfo["category"]
            if cat == "source_documents":
                self._process_source_document_file(finfo)
            elif cat == "provider_responses":
                self._process_provider_response_file(finfo)
            elif cat == "reference_graphs":
                self._process_reference_graph_file(finfo)
            elif cat == "query_logs":
                self._process_query_log_file(finfo)
            elif cat == "local_import_states":
                self._process_local_import_state_file(finfo)

        return self._finalize()

    # -- case.json & task.md --
    def _extract_case_json(self, finfo: dict[str, Any]) -> None:
        self.case_info["case_json_path"] = finfo["rel_path"]
        self.case_info["case_json_sha256"] = finfo["sha256"]
        self.case_info["case_json_parse_status"] = finfo["parse_status"]
        obj = finfo.get("parsed")
        if not isinstance(obj, dict):
            self.warnings.append(f"case.json at {finfo['rel_path']} is not a valid JSON object.")
            return
        cid = obj.get("case_id")
        if cid is None:
            cid = obj.get("id")
        self.case_info["case_id"] = cid
        contract = obj.get("output_contract")
        if contract is None:
            contract = obj.get("output_schema") if "output_schema" in obj else obj.get("contract")
        self.case_info["output_contract"] = contract
        self.case_info["output_contract_analysis"] = analyze_output_contract(contract)
        self.case_info["top_level_keys"] = sorted(obj.keys())
        for k in ("expected_artifacts", "topic", "window", "date_window", "timezone", "budget", "expected_source_documents"):
            if k in obj:
                self.case_info[k] = obj[k]
        if isinstance(obj.get("expected_source_documents"), int):
            self.expected_docs = obj["expected_source_documents"]

    def _extract_task_md(self, finfo: dict[str, Any]) -> None:
        self.case_info["task_md_path"] = finfo["rel_path"]
        self.case_info["task_md_sha256"] = finfo["sha256"]
        text = finfo.get("raw_text") or ""
        headings = [m.group(2).strip() for m in re.finditer(r"^(#{1,6})\s+(.+)$", text, re.M)]
        dates = sorted(set(ISO_DATE_RE.findall(text)))
        ids = extract_identifiers_from_text(text)
        providers_mentioned = []
        low = text.lower()
        for p_label, toks in (
            ("crossref", ("crossref",)),
            ("europe_pmc", ("europe pmc", "europepmc", "epmc")),
            ("pubmed", ("pubmed",)),
            ("arxiv", ("arxiv",)),
            ("publisher", ("publisher", "nature", "springer", "elsevier", "wiley")),
        ):
            if any(t in low for t in toks):
                providers_mentioned.append(p_label)
        doc_count_match = re.search(r"\b(\d+)\s+(?:real|actual|attributed|scientific|source)\s+(?:scientific\s+)?(?:source\s+)?documents?\b", text, re.IGNORECASE)
        task_mentioned_count = int(doc_count_match.group(1)) if doc_count_match else None
        self.case_info["task_summary"] = {
            "char_length": len(text),
            "line_count": len(text.splitlines()),
            "headings": headings[:20],
            "dates_mentioned": dates[:20],
            "providers_mentioned": providers_mentioned,
            "identifiers_mentioned": {
                "dois": [d["normalized"] for d in ids["dois"]],
                "pmids": ids["pmids"],
                "pmcids": ids["pmcids"],
                "arxivs": [a["normalized"] for a in ids["arxivs"]],
            },
            "mentioned_document_count": task_mentioned_count,
        }

    # -- Source documents --
    def _process_source_document_file(self, finfo: dict[str, Any]) -> None:
        rel = finfo["rel_path"]
        sha = finfo["sha256"]
        fmt = finfo["detected_format"]
        parsed = finfo["parsed"]

        if finfo["parse_status"] in {"parse_error", "unreadable_binary"}:
            self.source_docs.append({
                "doc_id": f"doc_{len(self.source_docs)+1:03d}",
                "rel_path": rel,
                "locator": rel,
                "sha256": sha,
                "size_bytes": finfo["size_bytes"],
                "format": fmt,
                "readability": finfo["readability"],
                "parse_status": finfo["parse_status"],
                "parse_error": finfo["parse_error"],
                "title": None,
                "authors": [],
                "identifiers": {},
                "publication_dates": [],
                "local_or_indexing_timestamps": [],
            })
            return

        if fmt == "json":
            docs_list: list[tuple[str, dict[str, Any]]] = []
            if isinstance(parsed, list):
                for idx, item in enumerate(parsed):
                    if isinstance(item, dict):
                        docs_list.append((f"{rel}#$[{idx}]", item))
            elif isinstance(parsed, dict):
                bundled = False
                for bk in ("source_documents", "documents", "papers", "articles"):
                    if isinstance(parsed.get(bk), list):
                        for idx, item in enumerate(parsed[bk]):
                            if isinstance(item, dict):
                                docs_list.append((f"{rel}#$.{bk}[{idx}]", item))
                        bundled = True
                        break
                if not bundled:
                    docs_list.append((f"{rel}#$", parsed))
            for loc, dobj in docs_list:
                self._add_structured_source_doc(dobj, rel, loc, sha, finfo["size_bytes"], fmt, finfo["readability"])
            return

        if fmt == "jsonl" and isinstance(parsed, list):
            for it in parsed:
                val = it.get("value")
                if isinstance(val, dict):
                    self._add_structured_source_doc(
                        val, rel, f"{rel}#line:{it['_line']}", sha, finfo["size_bytes"], fmt, finfo["readability"]
                    )
            return

        if fmt in {"csv", "tsv"} and isinstance(parsed, dict):
            for row_wrap in parsed.get("rows", []):
                self._add_structured_source_doc(
                    row_wrap["data"], rel, f"{rel}#row:{row_wrap['_row']}", sha, finfo["size_bytes"], fmt, finfo["readability"]
                )
            return

        if fmt in {"bibtex", "ris"} and isinstance(parsed, list):
            for idx, item in enumerate(parsed):
                self._add_structured_source_doc(
                    item, rel, f"{rel}#entry:{idx+1}", sha, finfo["size_bytes"], fmt, finfo["readability"]
                )
            return

        if fmt == "xml" and isinstance(parsed, ET.Element):
            self._extract_jats_xml_doc(parsed, finfo)
            return

        if fmt == "html" and isinstance(parsed, dict):
            meta = parsed.get("meta") or {}
            flat: dict[str, Any] = {}
            for mk, mv in meta.items():
                flat[mk] = mv if len(mv) > 1 else mv[0]
            if not flat.get("citation_title") and not flat.get("dc.title") and parsed.get("title"):
                flat["title"] = parsed.get("title")
            elif parsed.get("title"):
                flat["html_page_title"] = parsed.get("title")
            if parsed.get("text"):
                flat["full_text"] = parsed["text"]
            self._add_structured_source_doc(flat, rel, rel, sha, finfo["size_bytes"], fmt, finfo["readability"])
            # Extract citation_reference meta tags if present
            citing_id = flat.get("citation_doi") or rel
            for idx, cref in enumerate(meta.get("citation_reference", [])):
                cids = extract_identifiers_from_text(cref)
                cited_doi = cids["dois"][0]["normalized"] if cids["dois"] else None
                self.raw_edges.append({
                    "edge_id": self._next_edge_id(),
                    "citing_raw": str(citing_id),
                    "citing_doi": (normalize_doi(str(citing_id)) or {}).get("normalized"),
                    "cited_raw": cref,
                    "cited_doi": cited_doi,
                    "cited_pmid": cids["pmids"][0] if cids["pmids"] else None,
                    "cited_pmcid": cids["pmcids"][0] if cids["pmcids"] else None,
                    "cited_arxiv": cids["arxivs"][0]["base"] if cids["arxivs"] else None,
                    "direction": "citing_to_cited",
                    "edge_origin": "source_document_reference",
                    "locator": f"{rel}#meta[citation_reference][{idx}]",
                })
            return

        # PDF / Markdown / Text single document
        raw_text = finfo.get("raw_text") or ""
        fm = parsed.get("frontmatter", {}) if isinstance(parsed, dict) else {}
        headings = parsed.get("headings", []) if isinstance(parsed, dict) else []
        text_ids = extract_identifiers_from_text(raw_text)
        flat_doc: dict[str, Any] = dict(fm)
        if not flat_doc.get("title"):
            if finfo.get("extra_meta", {}).get("pdf_info_title"):
                flat_doc["title"] = finfo["extra_meta"]["pdf_info_title"]
            elif headings:
                flat_doc["title"] = headings[0]
            else:
                # First non-empty short line if readable text
                if finfo["readability"] in {"readable", "binary_pdf_text_extracted"}:
                    for ln in raw_text.splitlines()[:15]:
                        s = ln.strip()
                        if 8 <= len(s) <= 220 and not s.lower().startswith(("doi:", "http", "pmid:")):
                            flat_doc["title"] = s
                            break
        # Check key:value header lines in first 40 lines
        if finfo["readability"] in {"readable", "binary_pdf_text_extracted"}:
            for ln in raw_text.splitlines()[:40]:
                kv = re.match(r"^(Title|Authors?|DOI|PMID|PMCID|arXiv|Journal|Venue|Published|Publication Date|Imported|Indexed)\s*:\s*(.+)$", ln.strip(), re.I)
                if kv:
                    k = norm_key(kv.group(1))
                    if k not in flat_doc:
                        flat_doc[k] = kv.group(2).strip()
        if not flat_doc.get("doi") and text_ids["dois"]:
            # First DOI in header region (first 2500 chars) is usually the document's own DOI
            head_ids = extract_identifiers_from_text(raw_text[:2500])
            if head_ids["dois"]:
                flat_doc["doi"] = head_ids["dois"][0]["raw"]
        if not flat_doc.get("pmid") and text_ids["pmids"]:
            head_ids = extract_identifiers_from_text(raw_text[:2500])
            if head_ids["pmids"]:
                flat_doc["pmid"] = head_ids["pmids"][0]
        if not flat_doc.get("pmcid") and text_ids["pmcids"]:
            head_ids = extract_identifiers_from_text(raw_text[:2500])
            if head_ids["pmcids"]:
                flat_doc["pmcid"] = head_ids["pmcids"][0]
        if not flat_doc.get("arxiv_id") and text_ids["arxivs"]:
            head_ids = extract_identifiers_from_text(raw_text[:2500])
            if head_ids["arxivs"]:
                flat_doc["arxiv_id"] = head_ids["arxivs"][0]["raw"]
        if finfo["readability"] in {"readable", "binary_pdf_text_extracted"}:
            flat_doc["full_text"] = raw_text[:2000]

        rec = self._add_structured_source_doc(flat_doc, rel, rel, sha, finfo["size_bytes"], fmt, finfo["readability"])

        # Extract references section if explicitly present in readable MD/text/PDF text
        if finfo["readability"] in {"readable", "binary_pdf_text_extracted"}:
            ref_m = re.search(r"(?:^|\n)#{1,3}\s*References\b(.*)", raw_text, re.I | re.S)
            if not ref_m:
                ref_m = re.search(r"(?:^|\n)References\s*\n(.*)", raw_text, re.S)
            if ref_m:
                ref_block = ref_m.group(1)
                start_offset = raw_text[:ref_m.start(1)].count("\n") + 1
                citing_key = rec["identifiers"].get("doi_normalized") or rec["source_record_id"] or rel
                for off, rline in enumerate(ref_block.splitlines()):
                    s = rline.strip()
                    if len(s) < 12:
                        continue
                    if not (re.match(r"^(?:\[\d+\]|\d+\.|\-|\*)\s+", s) or DOI_TEXT_RE.search(s) or PMID_TEXT_RE.search(s)):
                        continue
                    rids = extract_identifiers_from_text(s)
                    self.raw_edges.append({
                        "edge_id": self._next_edge_id(),
                        "citing_raw": citing_key,
                        "citing_doi": rec["identifiers"].get("doi_normalized"),
                        "cited_raw": s[:400],
                        "cited_doi": rids["dois"][0]["normalized"] if rids["dois"] else None,
                        "cited_pmid": rids["pmids"][0] if rids["pmids"] else None,
                        "cited_pmcid": rids["pmcids"][0] if rids["pmcids"] else None,
                        "cited_arxiv": rids["arxivs"][0]["base"] if rids["arxivs"] else None,
                        "direction": "citing_to_cited",
                        "edge_origin": "source_document_reference",
                        "locator": f"{rel}#line:{start_offset + off}",
                    })

    def _add_structured_source_doc(
        self,
        dobj: dict[str, Any],
        rel: str,
        locator: str,
        sha: str,
        size_bytes: int,
        fmt: str,
        readability: str,
    ) -> dict[str, Any]:
        rec = build_canonical_record(
            self._next_rec_uid(), dobj, "source_documents", "source_document", locator, sha
        )
        self._register_ids(rec["identifiers"])
        if rec["source_record_id"]:
            self.universe_source_ids.add(rec["source_record_id"])
        self.records.append(rec)

        self.source_docs.append({
            "doc_id": f"doc_{len(self.source_docs)+1:03d}",
            "record_uid": rec["record_uid"],
            "rel_path": rel,
            "locator": locator,
            "sha256": sha,
            "size_bytes": size_bytes,
            "format": fmt,
            "readability": readability,
            "parse_status": "ok" if readability in {"readable", "binary_pdf_text_extracted"} else readability,
            "title": rec["title"],
            "authors": rec["authors"][:10],
            "venue": rec["venue"],
            "identifiers": rec["identifiers"],
            "publication_dates": rec["publication_dates"],
            "local_or_indexing_timestamps": rec["local_or_indexing_timestamps"],
        })

        # Extract embedded references if present on the source document object
        refs = dobj.get("references") or dobj.get("reference")
        if isinstance(refs, list):
            citing_key = rec["identifiers"].get("doi_normalized") or rec["source_record_id"] or rel
            for idx, r in enumerate(refs):
                self._append_reference_item(
                    r,
                    citing_raw=citing_key,
                    citing_doi=rec["identifiers"].get("doi_normalized"),
                    edge_origin="source_document_reference",
                    locator=f"{locator}.references[{idx}]",
                )
        return rec

    def _extract_jats_xml_doc(self, root: ET.Element, finfo: dict[str, Any]) -> None:
        rel = finfo["rel_path"]
        sha = finfo["sha256"]
        articles = [root] if local_tag(root.tag).lower() == "article" else [
            el for el in root.iter() if local_tag(el.tag).lower() == "article"
        ]
        if not articles:
            articles = [root]
        for a_idx, art in enumerate(articles):
            loc = rel if len(articles) == 1 else f"{rel}#article[{a_idx}]"
            dobj: dict[str, Any] = {}
            for el in art.iter():
                lt = local_tag(el.tag).lower()
                if lt == "article-title" and not dobj.get("title"):
                    dobj["title"] = "".join(el.itertext()).strip()
                elif lt == "article-id":
                    id_t = (el.attrib.get("pub-id-type") or "").lower()
                    txt = (el.text or "").strip()
                    if id_t == "doi":
                        dobj["doi"] = txt
                    elif id_t == "pmid":
                        dobj["pmid"] = txt
                    elif id_t in {"pmc", "pmcid"}:
                        dobj["pmcid"] = txt if txt.upper().startswith("PMC") else f"PMC{txt}"
                elif lt == "journal-title" and not dobj.get("venue"):
                    dobj["venue"] = "".join(el.itertext()).strip()
                elif lt == "abstract" and not dobj.get("abstract"):
                    dobj["abstract"] = re.sub(r"\s+", " ", "".join(el.itertext()).strip())[:1000]
                elif lt == "pub-date":
                    ptype = el.attrib.get("pub-type") or el.attrib.get("date-type") or "publication_date"
                    y = next((c.text.strip() for c in el if local_tag(c.tag) == "year" and c.text), "")
                    m = next((c.text.strip() for c in el if local_tag(c.tag) == "month" and c.text), "")
                    d = next((c.text.strip() for c in el if local_tag(c.tag) == "day" and c.text), "")
                    if y:
                        iso = f"{y}-{m.zfill(2)}-{d.zfill(2)}" if (m and d) else (f"{y}-{m.zfill(2)}" if m else y)
                        key = "published_online" if "epub" in ptype.lower() else "publication_date"
                        dobj.setdefault(key, iso)
            authors: list[str] = []
            for contrib in art.iter():
                if local_tag(contrib.tag).lower() == "contrib" and contrib.attrib.get("contrib-type", "author") == "author":
                    sn = next(("".join(c.itertext()).strip() for c in contrib.iter() if local_tag(c.tag) == "surname"), "")
                    gn = next(("".join(c.itertext()).strip() for c in contrib.iter() if local_tag(c.tag) == "given-names"), "")
                    if sn:
                        authors.append(f"{sn}, {gn}".strip(", "))
            if authors:
                dobj["authors"] = authors
            dobj["full_text"] = "jats_xml"
            rec = self._add_structured_source_doc(dobj, rel, loc, sha, finfo["size_bytes"], "xml", finfo["readability"])

            citing_key = rec["identifiers"].get("doi_normalized") or rec["source_record_id"] or rel
            for r_idx, ref_el in enumerate(el for el in art.iter() if local_tag(el.tag).lower() == "ref"):
                ref_text = re.sub(r"\s+", " ", "".join(ref_el.itertext()).strip())
                rdoi = None
                rpmid = None
                for pid in ref_el.iter():
                    if local_tag(pid.tag).lower() == "pub-id":
                        pt = (pid.attrib.get("pub-id-type") or "").lower()
                        if pt == "doi" and pid.text:
                            dn = normalize_doi(pid.text)
                            rdoi = dn["normalized"] if dn else None
                        elif pt == "pmid" and pid.text:
                            rpmid = normalize_pmid(pid.text)
                if not rdoi:
                    tids = extract_identifiers_from_text(ref_text)
                    rdoi = tids["dois"][0]["normalized"] if tids["dois"] else None
                    rpmid = rpmid or (tids["pmids"][0] if tids["pmids"] else None)
                self.raw_edges.append({
                    "edge_id": self._next_edge_id(),
                    "citing_raw": citing_key,
                    "citing_doi": rec["identifiers"].get("doi_normalized"),
                    "cited_raw": ref_text[:400] or ref_el.attrib.get("id", ""),
                    "cited_doi": rdoi,
                    "cited_pmid": rpmid,
                    "cited_pmcid": None,
                    "cited_arxiv": None,
                    "direction": "citing_to_cited",
                    "edge_origin": "source_document_reference",
                    "locator": f"{loc}#ref[{r_idx}]",
                })

    # -- Provider responses --
    def _process_provider_response_file(self, finfo: dict[str, Any]) -> None:
        rel = finfo["rel_path"]
        sha = finfo["sha256"]
        fmt = finfo["detected_format"]
        parsed = finfo["parsed"]

        if finfo["parse_status"] in {"parse_error", "unreadable_binary"}:
            self.provider_branches.append({
                "provider": _detect_provider_name(None, rel),
                "response_locator": rel,
                "response_sha256": sha,
                "branch_status": "malformed",
                "http_status": None,
                "query_text": None,
                "retrieved_at": None,
                "observed_record_count": 0,
                "reported_total_hits": None,
                "error_detail": finfo["parse_error"],
            })
            return

        if fmt == "json":
            self._process_provider_json(parsed, rel, sha)
        elif fmt == "jsonl" and isinstance(parsed, list):
            provider = _detect_provider_name(None, rel)
            count = 0
            for it in parsed:
                val = it.get("value")
                if isinstance(val, dict):
                    rec = build_canonical_record(
                        self._next_rec_uid(), val, "provider_responses", provider, f"{rel}#line:{it['_line']}", sha
                    )
                    self._register_ids(rec["identifiers"])
                    self.records.append(rec)
                    count += 1
                    self._extract_embedded_provider_refs(val, rec, f"{rel}#line:{it['_line']}")
            self.provider_branches.append({
                "provider": provider,
                "response_locator": rel,
                "response_sha256": sha,
                "branch_status": "observed_ok" if finfo["parse_status"] == "ok" else "partial_malformed",
                "http_status": None,
                "query_text": None,
                "retrieved_at": None,
                "observed_record_count": count,
                "reported_total_hits": None,
                "error_detail": finfo["parse_error"],
            })
        elif fmt in {"csv", "tsv"} and isinstance(parsed, dict):
            provider = _detect_provider_name(None, rel)
            rows = parsed.get("rows", [])
            for rw in rows:
                rec = build_canonical_record(
                    self._next_rec_uid(), rw["data"], "provider_responses", provider, f"{rel}#row:{rw['_row']}", sha
                )
                self._register_ids(rec["identifiers"])
                self.records.append(rec)
            self.provider_branches.append({
                "provider": provider,
                "response_locator": rel,
                "response_sha256": sha,
                "branch_status": "observed_ok",
                "http_status": None,
                "query_text": None,
                "retrieved_at": None,
                "observed_record_count": len(rows),
                "reported_total_hits": None,
                "error_detail": None,
            })
        elif fmt == "xml" and isinstance(parsed, ET.Element):
            self._process_provider_xml(parsed, rel, sha)
        elif fmt == "html" and isinstance(parsed, dict):
            provider = _detect_provider_name(None, rel)
            meta = parsed.get("meta") or {}
            flat: dict[str, Any] = {}
            for mk, mv in meta.items():
                flat[mk] = mv if len(mv) > 1 else mv[0]
            if not flat.get("citation_title") and not flat.get("dc.title") and parsed.get("title"):
                flat["title"] = parsed.get("title")
            rec = build_canonical_record(self._next_rec_uid(), flat, "provider_responses", provider, rel, sha)
            self._register_ids(rec["identifiers"])
            self.records.append(rec)
            self.provider_branches.append({
                "provider": provider,
                "response_locator": rel,
                "response_sha256": sha,
                "branch_status": "observed_ok",
                "http_status": None,
                "query_text": None,
                "retrieved_at": None,
                "observed_record_count": 1,
                "reported_total_hits": None,
                "error_detail": None,
            })

    def _process_provider_json(self, parsed: Any, rel: str, sha: str) -> None:
        if isinstance(parsed, list):
            # Could be list of response envelopes or list of bibliographic items
            if parsed and isinstance(parsed[0], dict) and (
                "response" in parsed[0] or "resultList" in parsed[0] or "message" in parsed[0]
            ):
                for idx, env in enumerate(parsed):
                    if isinstance(env, dict):
                        self._process_provider_json_obj(env, f"{rel}#$[{idx}]", sha)
                return
            provider = _detect_provider_name(None, rel)
            count = 0
            for idx, item in enumerate(parsed):
                if isinstance(item, dict):
                    loc = f"{rel}#$[{idx}]"
                    rec = build_canonical_record(self._next_rec_uid(), item, "provider_responses", provider, loc, sha)
                    self._register_ids(rec["identifiers"])
                    self.records.append(rec)
                    self._extract_embedded_provider_refs(item, rec, loc)
                    count += 1
            self.provider_branches.append({
                "provider": provider,
                "response_locator": rel,
                "response_sha256": sha,
                "branch_status": "observed_ok",
                "http_status": None,
                "query_text": None,
                "retrieved_at": None,
                "observed_record_count": count,
                "reported_total_hits": None,
                "error_detail": None,
            })
            return

        if isinstance(parsed, dict):
            self._process_provider_json_obj(parsed, f"{rel}#$", sha)

    def _process_provider_json_obj(self, obj: dict[str, Any], base_loc: str, sha: str) -> None:
        provider = _detect_provider_name(obj, base_loc)
        http_status = obj.get("http_status") or obj.get("status_code")
        error_detail = obj.get("error") or obj.get("error_message")
        retrieved_at = obj.get("retrieved_at") or obj.get("fetched_at") or obj.get("captured_at") or obj.get("timestamp")
        req_obj = obj.get("request") if isinstance(obj.get("request"), dict) else {}
        query_text = (
            req_obj.get("queryString")
            or req_obj.get("query")
            or req_obj.get("q")
            or obj.get("query")
            or obj.get("query_string")
        )
        endpoint = req_obj.get("endpoint") or req_obj.get("url") or obj.get("endpoint") or obj.get("url")
        pagination = {
            k: v
            for k, v in {
                "page": req_obj.get("page") or obj.get("page"),
                "page_size": req_obj.get("pageSize") or req_obj.get("rows") or obj.get("page_size") or obj.get("limit"),
                "cursor": req_obj.get("cursorMark") or obj.get("nextCursorMark") or obj.get("next_cursor"),
            }.items()
            if v is not None
        }

        # Unwrap envelope if present
        payload = obj
        payload_loc = base_loc
        for wrap_k in ("response", "payload", "body"):
            if isinstance(obj.get(wrap_k), dict):
                payload = obj[wrap_k]
                payload_loc = f"{base_loc}.{wrap_k}"
                break

        items: list[tuple[str, dict[str, Any]]] = []
        reported_total: int | None = None

        # Crossref work-list or single work
        if _is_crossref_payload(payload):
            msg = payload.get("message") if isinstance(payload.get("message"), dict) else {}
            if isinstance(msg.get("total-results"), int):
                reported_total = msg["total-results"]
            if not query_text and isinstance(msg.get("query"), dict):
                query_text = msg["query"].get("search-terms")
            if isinstance(msg.get("next-cursor"), str):
                pagination["next_cursor"] = msg["next-cursor"]
            if isinstance(msg.get("items"), list):
                for idx, it in enumerate(msg["items"]):
                    if isinstance(it, dict):
                        items.append((f"{payload_loc}.message.items[{idx}]", it))
            elif msg.get("DOI") or msg.get("title"):
                items.append((f"{payload_loc}.message", msg))

        # Europe PMC JSON
        elif _is_europepmc_payload(payload):
            if isinstance(payload.get("hitCount"), int):
                reported_total = payload["hitCount"]
            ep_req = payload.get("request") if isinstance(payload.get("request"), dict) else {}
            if not query_text:
                query_text = ep_req.get("queryString")
            if payload.get("nextCursorMark"):
                pagination["next_cursor"] = payload["nextCursorMark"]
            rl = payload.get("resultList")
            if isinstance(rl, dict) and isinstance(rl.get("result"), list):
                for idx, it in enumerate(rl["result"]):
                    if isinstance(it, dict):
                        items.append((f"{payload_loc}.resultList.result[{idx}]", it))
            # Europe PMC referenceList (backward references)
            refl = payload.get("referenceList")
            if isinstance(refl, dict) and isinstance(refl.get("reference"), list):
                citing_id = str(payload.get("id") or ep_req.get("id") or base_loc)
                for idx, r in enumerate(refl["reference"]):
                    if isinstance(r, dict):
                        self._append_reference_item(
                            r,
                            citing_raw=citing_id,
                            citing_doi=(normalize_doi(citing_id) or {}).get("normalized"),
                            edge_origin="provider_backward_reference",
                            locator=f"{payload_loc}.referenceList.reference[{idx}]",
                        )
            # Europe PMC citationList (forward citations explicitly supplied)
            citl = payload.get("citationList")
            if isinstance(citl, dict) and isinstance(citl.get("citation"), list):
                target_id = str(payload.get("id") or ep_req.get("id") or base_loc)
                target_doi = (normalize_doi(target_id) or {}).get("normalized")
                for idx, c in enumerate(citl["citation"]):
                    if isinstance(c, dict):
                        c_doi = (normalize_doi(str(c.get("doi") or "")) or {}).get("normalized")
                        c_id = c_doi or str(c.get("id") or c.get("pmid") or f"{payload_loc}.citationList.citation[{idx}]")
                        self.raw_edges.append({
                            "edge_id": self._next_edge_id(),
                            "citing_raw": c_id,
                            "citing_doi": c_doi,
                            "cited_raw": target_id,
                            "cited_doi": target_doi,
                            "cited_pmid": normalize_pmid(target_id),
                            "cited_pmcid": normalize_pmcid(target_id),
                            "cited_arxiv": None,
                            "direction": "citing_to_cited",
                            "edge_origin": "provider_forward_citation",
                            "locator": f"{payload_loc}.citationList.citation[{idx}]",
                        })
        else:
            # Generic provider list container
            for lk in ("items", "results", "records", "works", "articles", "entries", "hits", "data"):
                val = payload.get(lk)
                if isinstance(val, list):
                    for idx, it in enumerate(val):
                        if isinstance(it, dict):
                            items.append((f"{payload_loc}.{lk}[{idx}]", it))
                    break
            else:
                if any(k in payload for k in ("DOI", "doi", "title", "pmid")):
                    items.append((payload_loc, payload))
            for tk in ("total", "total_results", "total_hits", "hit_count", "count"):
                if isinstance(payload.get(tk), int):
                    reported_total = payload[tk]
                    break

        for loc, item in items:
            rec = build_canonical_record(self._next_rec_uid(), item, "provider_responses", provider, loc, sha)
            # Propagate response retrieval time if record lacks one
            if retrieved_at and not any(d["field"] == "retrieved_at" for d in rec["local_or_indexing_timestamps"]):
                de = extract_date_entry("retrieved_at", retrieved_at)
                if de:
                    rec["local_or_indexing_timestamps"].append(de)
                    rec["late_import_signal"] = compute_late_import_signal(
                        rec["publication_dates"], rec["local_or_indexing_timestamps"]
                    )
            self._register_ids(rec["identifiers"])
            self.records.append(rec)
            self._extract_embedded_provider_refs(item, rec, loc)

        branch_status = "observed_ok"
        if error_detail or (isinstance(http_status, int) and http_status >= 400):
            if http_status == 429 or (isinstance(error_detail, str) and "rate" in error_detail.lower()):
                branch_status = "rate_limited"
            elif http_status in {401, 403}:
                branch_status = "access_denied"
            elif http_status in {408, 504} or (isinstance(error_detail, str) and "timeout" in error_detail.lower()):
                branch_status = "timeout"
            else:
                branch_status = "observed_error"

        branch = {
            "provider": provider,
            "response_locator": base_loc,
            "response_sha256": sha,
            "branch_status": branch_status,
            "http_status": http_status,
            "endpoint": endpoint,
            "query_text": query_text,
            "pagination": pagination,
            "retrieved_at": retrieved_at,
            "observed_record_count": len(items),
            "reported_total_hits": reported_total,
            "error_detail": error_detail,
        }
        self.provider_branches.append(branch)
        if query_text or endpoint or req_obj:
            self.query_trace.append({
                "iteration_id": obj.get("iteration_id") or obj.get("query_id") or f"obs_q_{len(self.query_trace)+1:02d}",
                "state": "observed",
                "provider": provider,
                "query_text": query_text,
                "endpoint": endpoint,
                "pagination": pagination,
                "http_status": http_status,
                "branch_status": branch_status,
                "observed_record_count": len(items),
                "retrieved_at": retrieved_at,
                "locator": base_loc,
            })

    def _process_provider_xml(self, root: ET.Element, rel: str, sha: str) -> None:
        rtag = local_tag(root.tag).lower()
        provider = _detect_provider_name(None, rel)
        if rtag == "responsewrapper":
            provider = "europe_pmc"
        elif rtag in {"pubmedarticleset", "esearchresult"}:
            provider = "pubmed"
        elif rtag == "feed":
            provider = "arxiv"

        count = 0
        if rtag == "responsewrapper":
            for idx, res in enumerate(el for el in root.iter() if local_tag(el.tag).lower() == "result"):
                obj = {local_tag(c.tag): (c.text or "").strip() for c in res if (c.text or "").strip()}
                loc = f"{rel}#result[{idx}]"
                rec = build_canonical_record(self._next_rec_uid(), obj, "provider_responses", provider, loc, sha)
                self._register_ids(rec["identifiers"])
                self.records.append(rec)
                count += 1
        elif rtag == "pubmedarticleset":
            for idx, art in enumerate(el for el in root.iter() if local_tag(el.tag).lower() == "pubmedarticle"):
                obj: dict[str, Any] = {}
                for el in art.iter():
                    lt = local_tag(el.tag).lower()
                    if lt == "pmid" and "pmid" not in obj and el.text:
                        obj["pmid"] = el.text.strip()
                    elif lt == "articletitle" and "title" not in obj:
                        obj["title"] = "".join(el.itertext()).strip()
                    elif lt == "articleid":
                        idt = (el.attrib.get("IdType") or "").lower()
                        if idt == "doi" and el.text:
                            obj["doi"] = el.text.strip()
                        elif idt == "pmc" and el.text:
                            obj["pmcid"] = el.text.strip()
                    elif lt == "title" and "venue" not in obj and el.text:
                        obj["venue"] = el.text.strip()
                loc = f"{rel}#PubmedArticle[{idx}]"
                rec = build_canonical_record(self._next_rec_uid(), obj, "provider_responses", provider, loc, sha)
                self._register_ids(rec["identifiers"])
                self.records.append(rec)
                count += 1
        elif rtag == "feed":
            for idx, ent in enumerate(el for el in root.iter() if local_tag(el.tag).lower() == "entry"):
                obj = {}
                authors = []
                for c in ent:
                    lt = local_tag(c.tag).lower()
                    if lt == "id" and c.text:
                        obj["arxiv_id"] = c.text.strip()
                    elif lt == "title" and c.text:
                        obj["title"] = re.sub(r"\s+", " ", c.text.strip())
                    elif lt == "summary" and c.text:
                        obj["abstract"] = re.sub(r"\s+", " ", c.text.strip())
                    elif lt == "published" and c.text:
                        obj["published_online"] = c.text.strip()
                    elif lt == "updated" and c.text:
                        obj["updated"] = c.text.strip()
                    elif lt == "doi" and c.text:
                        obj["doi"] = c.text.strip()
                    elif lt == "author":
                        nm = next((cc.text.strip() for cc in c if local_tag(cc.tag).lower() == "name" and cc.text), "")
                        if nm:
                            authors.append(nm)
                if authors:
                    obj["authors"] = authors
                loc = f"{rel}#entry[{idx}]"
                rec = build_canonical_record(self._next_rec_uid(), obj, "provider_responses", provider, loc, sha)
                self._register_ids(rec["identifiers"])
                self.records.append(rec)
                count += 1

        self.provider_branches.append({
            "provider": provider,
            "response_locator": rel,
            "response_sha256": sha,
            "branch_status": "observed_ok",
            "http_status": None,
            "query_text": None,
            "retrieved_at": None,
            "observed_record_count": count,
            "reported_total_hits": None,
            "error_detail": None,
        })

    def _extract_embedded_provider_refs(self, item: dict[str, Any], rec: dict[str, Any], rec_loc: str) -> None:
        citing_key = rec["identifiers"].get("doi_normalized") or rec["source_record_id"] or rec_loc
        for rk in ("reference", "references"):
            refs = item.get(rk)
            if isinstance(refs, list):
                for idx, r in enumerate(refs):
                    self._append_reference_item(
                        r,
                        citing_raw=citing_key,
                        citing_doi=rec["identifiers"].get("doi_normalized"),
                        edge_origin="provider_backward_reference",
                        locator=f"{rec_loc}.{rk}[{idx}]",
                    )

    def _append_reference_item(
        self,
        ref_item: Any,
        citing_raw: str,
        citing_doi: str | None,
        edge_origin: str,
        locator: str,
    ) -> None:
        if isinstance(ref_item, str):
            rids = extract_identifiers_from_text(ref_item)
            self.raw_edges.append({
                "edge_id": self._next_edge_id(),
                "citing_raw": citing_raw,
                "citing_doi": citing_doi,
                "cited_raw": ref_item,
                "cited_doi": rids["dois"][0]["normalized"] if rids["dois"] else None,
                "cited_pmid": rids["pmids"][0] if rids["pmids"] else None,
                "cited_pmcid": rids["pmcids"][0] if rids["pmcids"] else None,
                "cited_arxiv": rids["arxivs"][0]["base"] if rids["arxivs"] else None,
                "cited_title": None,
                "direction": "citing_to_cited",
                "edge_origin": edge_origin,
                "locator": locator,
            })
        elif isinstance(ref_item, dict):
            raw_doi = ref_item.get("DOI") or ref_item.get("doi")
            dinfo = normalize_doi(str(raw_doi)) if raw_doi else None
            pmid = normalize_pmid(ref_item.get("pmid") or ref_item.get("PMID"))
            pmcid = normalize_pmcid(str(ref_item.get("pmcid") or ref_item.get("PMCID") or ""))
            arxiv = normalize_arxiv(str(ref_item.get("arxiv_id") or ref_item.get("arxiv") or ""))
            cited_title = ref_item.get("article-title") or ref_item.get("title") or ref_item.get("unstructured")
            cited_raw = (
                raw_doi
                or ref_item.get("unstructured")
                or ref_item.get("article-title")
                or ref_item.get("title")
                or ref_item.get("key")
                or ref_item.get("id")
                or json.dumps(ref_item, ensure_ascii=False)[:240]
            )
            if not dinfo and isinstance(cited_raw, str):
                tids = extract_identifiers_from_text(cited_raw)
                if tids["dois"]:
                    dinfo = tids["dois"][0]
                if not pmid and tids["pmids"]:
                    pmid = tids["pmids"][0]
                if not pmcid and tids["pmcids"]:
                    pmcid = tids["pmcids"][0]
                if not arxiv and tids["arxivs"]:
                    arxiv = tids["arxivs"][0]
            self.raw_edges.append({
                "edge_id": self._next_edge_id(),
                "citing_raw": citing_raw,
                "citing_doi": citing_doi,
                "cited_raw": str(cited_raw),
                "cited_doi": dinfo["normalized"] if dinfo else None,
                "cited_pmid": pmid,
                "cited_pmcid": pmcid,
                "cited_arxiv": arxiv["base"] if arxiv else None,
                "cited_title": str(cited_title) if cited_title else None,
                "direction": "citing_to_cited",
                "edge_origin": edge_origin,
                "locator": locator,
            })

    # -- Reference graph files --
    def _process_reference_graph_file(self, finfo: dict[str, Any]) -> None:
        rel = finfo["rel_path"]
        fmt = finfo["detected_format"]
        parsed = finfo["parsed"]
        if finfo["parse_status"] in {"parse_error", "unreadable_binary"} or parsed is None:
            return

        edge_dicts: list[tuple[str, dict[str, Any]]] = []
        if fmt == "json":
            if isinstance(parsed, list):
                for idx, e in enumerate(parsed):
                    if isinstance(e, dict):
                        edge_dicts.append((f"{rel}#$[{idx}]", e))
            elif isinstance(parsed, dict):
                # Optional nodes list can register node IDs/DOIs
                nodes = parsed.get("nodes")
                if isinstance(nodes, list):
                    for n_idx, n in enumerate(nodes):
                        if isinstance(n, dict) and (n.get("doi") or n.get("title") or n.get("id")):
                            rec = build_canonical_record(
                                self._next_rec_uid(), n, "reference_graphs", "retained_graph_node", f"{rel}#$.nodes[{n_idx}]", finfo["sha256"]
                            )
                            self._register_ids(rec["identifiers"])
                            if rec["source_record_id"]:
                                self.universe_source_ids.add(rec["source_record_id"])
                            self.records.append(rec)
                for ek in ("edges", "links", "citation_edges", "reference_edges"):
                    ev = parsed.get(ek)
                    if isinstance(ev, list):
                        for idx, e in enumerate(ev):
                            if isinstance(e, dict):
                                edge_dicts.append((f"{rel}#$.{ek}[{idx}]", e))
                        break
        elif fmt == "jsonl" and isinstance(parsed, list):
            for it in parsed:
                if isinstance(it.get("value"), dict):
                    edge_dicts.append((f"{rel}#line:{it['_line']}", it["value"]))
        elif fmt in {"csv", "tsv"} and isinstance(parsed, dict):
            for rw in parsed.get("rows", []):
                edge_dicts.append((f"{rel}#row:{rw['_row']}", rw["data"]))
        elif fmt == "markdown" and isinstance(parsed, dict):
            for t in parsed.get("tables", []):
                for row in t.get("rows", []):
                    edge_dicts.append((f"{rel}#line:{row.get('_line', t['start_line'])}", row))
        elif fmt == "xml" and isinstance(parsed, ET.Element):
            for idx, el in enumerate(e for e in parsed.iter() if local_tag(e.tag).lower() == "edge"):
                src = el.attrib.get("source") or el.attrib.get("citing")
                dst = el.attrib.get("target") or el.attrib.get("cited")
                if src and dst:
                    edge_dicts.append((f"{rel}#edge[{idx}]", {"citing": src, "cited": dst}))

        for loc, ed in edge_dicts:
            nk_map = {norm_key(k): v for k, v in ed.items()}
            citing = next((nk_map[k] for k in GRAPH_CITING_KEYS if nk_map.get(k) not in (None, "")), None)
            cited = next((nk_map[k] for k in GRAPH_CITED_KEYS if nk_map.get(k) not in (None, "")), None)
            if citing is None or cited is None:
                continue
            citing_s = str(citing).strip()
            cited_s = str(cited).strip()
            citing_doi = (normalize_doi(citing_s) or {}).get("normalized") or (normalize_doi(str(nk_map.get("citing_doi") or "")) or {}).get("normalized")
            cited_doi_raw = nk_map.get("cited_doi") or nk_map.get("target_doi") or cited_s
            cited_doi = (normalize_doi(str(cited_doi_raw)) or {}).get("normalized")
            cited_pmid = normalize_pmid(nk_map.get("cited_pmid") or cited_s)
            cited_pmcid = normalize_pmcid(str(nk_map.get("cited_pmcid") or cited_s))
            cited_arxiv_info = normalize_arxiv(str(nk_map.get("cited_arxiv") or cited_s))
            cited_title = nk_map.get("cited_title") or nk_map.get("target_title")
            if not cited_doi:
                tids = extract_identifiers_from_text(cited_s)
                cited_doi = tids["dois"][0]["normalized"] if tids["dois"] else None
                cited_pmid = cited_pmid or (tids["pmids"][0] if tids["pmids"] else None)
                cited_pmcid = cited_pmcid or (tids["pmcids"][0] if tids["pmcids"] else None)
                if not cited_arxiv_info and tids["arxivs"]:
                    cited_arxiv_info = tids["arxivs"][0]
            self.raw_edges.append({
                "edge_id": self._next_edge_id(),
                "citing_raw": citing_s,
                "citing_doi": citing_doi,
                "cited_raw": cited_s,
                "cited_doi": cited_doi,
                "cited_pmid": cited_pmid,
                "cited_pmcid": cited_pmcid,
                "cited_arxiv": cited_arxiv_info["base"] if cited_arxiv_info else None,
                "cited_title": str(cited_title) if cited_title else None,
                "direction": "citing_to_cited",
                "edge_origin": "retained_graph_file",
                "supplied_resolution": nk_map.get("resolution"),
                "locator": loc,
            })

    # -- Query logs --
    def _process_query_log_file(self, finfo: dict[str, Any]) -> None:
        rel = finfo["rel_path"]
        fmt = finfo["detected_format"]
        parsed = finfo["parsed"]
        if parsed is None:
            return
        rows: list[tuple[str, dict[str, Any]]] = []
        if fmt == "json":
            if isinstance(parsed, list):
                for idx, it in enumerate(parsed):
                    if isinstance(it, dict):
                        rows.append((f"{rel}#$[{idx}]", it))
            elif isinstance(parsed, dict):
                for lk in ("queries", "iterations", "requests", "query_log", "search_history", "entries"):
                    if isinstance(parsed.get(lk), list):
                        for idx, it in enumerate(parsed[lk]):
                            if isinstance(it, dict):
                                rows.append((f"{rel}#$.{lk}[{idx}]", it))
                        break
                else:
                    rows.append((f"{rel}#$", parsed))
        elif fmt == "jsonl" and isinstance(parsed, list):
            for it in parsed:
                if isinstance(it.get("value"), dict):
                    rows.append((f"{rel}#line:{it['_line']}", it["value"]))
        elif fmt in {"csv", "tsv"} and isinstance(parsed, dict):
            for rw in parsed.get("rows", []):
                rows.append((f"{rel}#row:{rw['_row']}", rw["data"]))
        elif fmt == "markdown" and isinstance(parsed, dict):
            for t in parsed.get("tables", []):
                for row in t.get("rows", []):
                    rows.append((f"{rel}#line:{row.get('_line', t['start_line'])}", row))

        for loc, q in rows:
            nk = {norm_key(k): v for k, v in q.items()}
            has_resp = bool(nk.get("response_locator") or nk.get("response_file") or nk.get("http_status") or nk.get("status_code"))
            state = str(nk.get("state") or nk.get("status") or ("observed" if has_resp else "logged_in_packet"))
            self.query_trace.append({
                "iteration_id": str(nk.get("iteration_id") or nk.get("iteration") or nk.get("query_id") or f"log_q_{len(self.query_trace)+1:02d}"),
                "state": state,
                "provider": str(nk.get("provider") or nk.get("source") or "unspecified"),
                "query_text": nk.get("query_text") or nk.get("query_string") or nk.get("query") or nk.get("search_query"),
                "endpoint": nk.get("endpoint") or nk.get("url"),
                "http_status": nk.get("http_status") or nk.get("status_code"),
                "observed_record_count": nk.get("observed_record_count") or nk.get("result_count") or nk.get("returned_count"),
                "retrieved_at": nk.get("retrieved_at") or nk.get("executed_at") or nk.get("timestamp"),
                "response_locator": nk.get("response_locator") or nk.get("response_file"),
                "reason_or_change": nk.get("reason") or nk.get("change_from_prior"),
                "locator": loc,
            })

    # -- Organizer-local import state files --
    def _process_local_import_state_file(self, finfo: dict[str, Any]) -> None:
        rel = finfo["rel_path"]
        sha = finfo["sha256"]
        fmt = finfo["detected_format"]
        parsed = finfo["parsed"]
        if finfo["parse_status"] in {"parse_error", "unreadable_binary"} or parsed is None:
            self.warnings.append(f"Local import state file unreadable/malformed: {rel}")
            return

        if fmt == "json":
            if isinstance(parsed, dict):
                # Pattern A1: Single file containing prior & current snapshots
                prior_obj = next((parsed[k] for k in ("prior_snapshot", "previous_snapshot", "prior_state", "previous_state", "before", "baseline") if isinstance(parsed.get(k), dict)), None)
                curr_obj = next((parsed[k] for k in ("current_snapshot", "latest_snapshot", "current_state", "after", "current") if isinstance(parsed.get(k), dict)), None)
                if prior_obj is not None or curr_obj is not None:
                    shared_meta = {
                        k: parsed.get(k)
                        for k in ("owner_scope", "scope", "subscription_id", "topic_id", "config_version", "schema_version", "importer_version", "timezone")
                        if k in parsed
                    }
                    if prior_obj is not None:
                        self._register_snapshot_obj(prior_obj, rel, f"{rel}#$.prior", sha, role_hint="prior", parent_meta=shared_meta)
                    if curr_obj is not None:
                        self._register_snapshot_obj(curr_obj, rel, f"{rel}#$.current", sha, role_hint="current", parent_meta=shared_meta)
                    return

                # Pattern A2: Single file containing list of snapshots
                for sk in ("snapshots", "states", "runs", "history"):
                    if isinstance(parsed.get(sk), list) and parsed[sk] and isinstance(parsed[sk][0], dict):
                        shared_meta = {
                            k: parsed.get(k)
                            for k in ("owner_scope", "scope", "subscription_id", "topic_id", "config_version", "schema_version", "importer_version", "timezone")
                            if k in parsed
                        }
                        for idx, snap in enumerate(parsed[sk]):
                            if isinstance(snap, dict):
                                self._register_snapshot_obj(snap, rel, f"{rel}#$.{sk}[{idx}]", sha, role_hint=None, parent_meta=shared_meta)
                        return

                # Pattern B: One snapshot per JSON file
                self._register_snapshot_obj(parsed, rel, f"{rel}#$", sha, role_hint=self._role_hint_from_path(rel))
                return

            if isinstance(parsed, list):
                # Could be list of snapshots OR list of state records in one snapshot
                if parsed and isinstance(parsed[0], dict) and any(k in parsed[0] for k in ("records", "items", "entries", "tracked_records", "local_records")):
                    for idx, snap in enumerate(parsed):
                        if isinstance(snap, dict):
                            self._register_snapshot_obj(snap, rel, f"{rel}#$[{idx}]", sha, role_hint=None)
                else:
                    self._register_snapshot_rows(
                        [(f"{rel}#$[{idx}]", row) for idx, row in enumerate(parsed) if isinstance(row, dict)],
                        rel, sha, role_hint=self._role_hint_from_path(rel)
                    )
                return

        elif fmt == "jsonl" and isinstance(parsed, list):
            rows = [(f"{rel}#line:{it['_line']}", it["value"]) for it in parsed if isinstance(it.get("value"), dict)]
            self._register_snapshot_rows(rows, rel, sha, role_hint=self._role_hint_from_path(rel))
        elif fmt in {"csv", "tsv"} and isinstance(parsed, dict):
            rows = [(f"{rel}#row:{rw['_row']}", rw["data"]) for rw in parsed.get("rows", [])]
            self._register_snapshot_rows(rows, rel, sha, role_hint=self._role_hint_from_path(rel))
        elif fmt == "markdown" and isinstance(parsed, dict):
            for t in parsed.get("tables", []):
                rows = [(f"{rel}#line:{r.get('_line', t['start_line'])}", r) for r in t.get("rows", [])]
                self._register_snapshot_rows(rows, rel, sha, role_hint=self._role_hint_from_path(rel))

    @staticmethod
    def _role_hint_from_path(rel: str) -> str | None:
        low = rel.lower()
        if any(tok in low for tok in ("prior", "prev", "before", "baseline", "_t0", "_v1", "old")):
            return "prior"
        if any(tok in low for tok in ("current", "after", "latest", "_t1", "_v2", "new")):
            return "current"
        return None

    def _register_snapshot_rows(
        self,
        rows: list[tuple[str, dict[str, Any]]],
        rel: str,
        sha: str,
        role_hint: str | None = None,
    ) -> None:
        # Check if rows carry distinct `snapshot_id` values (Pattern E)
        snap_groups: dict[str, list[tuple[str, dict[str, Any]]]] = {}
        for loc, r in rows:
            sid = r.get("snapshot_id") or r.get("state_id")
            if sid is not None and str(sid).strip():
                snap_groups.setdefault(str(sid).strip(), []).append((loc, r))
        if len(snap_groups) >= 2:
            for sid, grp in snap_groups.items():
                first = grp[0][1]
                snap_obj = {
                    "snapshot_id": sid,
                    "subscription_id": first.get("subscription_id"),
                    "config_version": first.get("config_version"),
                    "snapshot_time": first.get("snapshot_time") or first.get("window_end"),
                    "window_start": first.get("window_start"),
                    "window_end": first.get("window_end"),
                    "timezone": first.get("timezone"),
                    "_rows_with_locators": grp,
                }
                self._register_snapshot_obj(snap_obj, rel, f"{rel}#snapshot_id={sid}", sha, role_hint=self._role_hint_from_path(sid))
            return

        snap_obj = {"snapshot_id": Path(rel).stem, "_rows_with_locators": rows}
        self._register_snapshot_obj(snap_obj, rel, rel, sha, role_hint=role_hint)

    def _register_snapshot_obj(
        self,
        snap: dict[str, Any],
        rel: str,
        locator: str,
        sha: str,
        role_hint: str | None = None,
        parent_meta: dict[str, Any] | None = None,
    ) -> None:
        pm = parent_meta or {}
        role = snap.get("role") or snap.get("snapshot_role") or role_hint or self._role_hint_from_path(str(snap.get("snapshot_id") or rel))
        if isinstance(role, str):
            rl = role.lower()
            if rl in {"prior", "previous", "before", "baseline"}:
                role = "prior"
            elif rl in {"current", "after", "latest"}:
                role = "current"

        # Extract record entries with locators
        entries: list[tuple[str | None, str, dict[str, Any]]] = []
        if "_rows_with_locators" in snap:
            for loc, r in snap["_rows_with_locators"]:
                entries.append((None, loc, r))
        else:
            found_container = False
            for ck in ("records", "items", "entries", "tracked_records", "local_records", "seen_records", "documents"):
                cv = snap.get(ck)
                if isinstance(cv, list):
                    for idx, item in enumerate(cv):
                        if isinstance(item, dict):
                            entries.append((None, f"{locator}.{ck}[{idx}]", item))
                    found_container = True
                    break
                if isinstance(cv, dict):
                    for k, item in cv.items():
                        if isinstance(item, dict):
                            entries.append((str(k), f"{locator}.{ck}.{k}", item))
                        else:
                            entries.append((str(k), f"{locator}.{ck}.{k}", {"value": item}))
                    found_container = True
                    break
            if not found_container:
                # Top-level dict mapping record IDs to state dicts
                meta_keys = {
                    "snapshot_id", "state_id", "owner_scope", "scope", "subscription_id",
                    "topic_id", "config_version", "schema_version", "importer_version",
                    "snapshot_time", "snapshot_at", "captured_at", "window_start",
                    "window_end", "timezone", "watermark", "delivery_log", "notifications",
                    "role", "snapshot_role",
                }
                for k, v in snap.items():
                    if k not in meta_keys and isinstance(v, dict):
                        entries.append((str(k), f"{locator}.{k}", v))

        records_by_key: dict[str, dict[str, Any]] = {}
        duplicate_keys: list[str] = []
        for explicit_map_key, rloc, robj in entries:
            ids = extract_identifiers_from_dict(robj)
            self._register_ids(ids)
            key_val = (
                explicit_map_key
                or robj.get("local_key")
                or robj.get("record_key")
                or robj.get("dedup_key")
                or robj.get("record_id")
                or robj.get("id")
                or robj.get("uid")
            )
            key_basis = "supplied_local_key" if key_val is not None else None
            if key_val is None:
                if ids["doi_normalized"]:
                    key_val = f"doi:{ids['doi_normalized']}"
                    key_basis = "exact_normalized_doi"
                elif ids["pmid"]:
                    key_val = f"pmid:{ids['pmid']}"
                    key_basis = "exact_pmid"
                elif ids["pmcid"]:
                    key_val = f"pmcid:{ids['pmcid']}"
                    key_basis = "exact_pmcid"
                elif ids["arxiv_normalized"]:
                    key_val = f"arxiv:{ids['arxiv_normalized']}"
                    key_basis = "exact_arxiv"
                else:
                    key_val = f"row_hash:{sha256_bytes(json.dumps(robj, sort_keys=True, ensure_ascii=False).encode('utf-8'))[:16]}"
                    key_basis = "content_hash_fallback"
            key_str = str(key_val)
            self.universe_source_ids.add(key_str)

            pub_d, loc_d, oth_d = extract_dates_from_dict(robj)
            if key_str in records_by_key:
                duplicate_keys.append(key_str)
            # Clean comparison dict (preserve exact values, drop wrapper locator noise)
            compared_fields = {
                k: v for k, v in robj.items()
                if norm_key(k) not in SNAPSHOT_META_IGNORE_FOR_DIFF and not str(k).startswith("_")
            }
            records_by_key[key_str] = {
                "local_key": key_str,
                "key_basis": key_basis,
                "locator": rloc,
                "identifiers": ids,
                "title": extract_title(robj),
                "publication_dates": pub_d,
                "local_or_indexing_timestamps": loc_d,
                "other_dates": oth_d,
                "late_import_signal": compute_late_import_signal(pub_d, loc_d),
                "compared_fields": compared_fields,
                "fields_hash": sha256_bytes(json.dumps(compared_fields, sort_keys=True, ensure_ascii=False).encode("utf-8")),
            }

        snap_id = str(snap.get("snapshot_id") or snap.get("state_id") or Path(rel).stem)
        self.snapshots.append({
            "snapshot_id": snap_id,
            "rel_path": rel,
            "locator": locator,
            "sha256": sha,
            "role_hint": role,
            "owner_scope": snap.get("owner_scope") or snap.get("scope") or pm.get("owner_scope") or pm.get("scope") or "organizer_local",
            "subscription_id": snap.get("subscription_id") or pm.get("subscription_id"),
            "topic_id": snap.get("topic_id") or pm.get("topic_id"),
            "config_version": snap.get("config_version") or pm.get("config_version"),
            "schema_version": snap.get("schema_version") or pm.get("schema_version"),
            "importer_version": snap.get("importer_version") or pm.get("importer_version"),
            "snapshot_time": snap.get("snapshot_time") or snap.get("snapshot_at") or snap.get("captured_at"),
            "window_start": snap.get("window_start"),
            "window_end": snap.get("window_end"),
            "timezone": snap.get("timezone") or pm.get("timezone"),
            "watermark": snap.get("watermark"),
            "delivery_log_present": bool(snap.get("delivery_log") or snap.get("notification_delivery_log")),
            "record_count": len(records_by_key),
            "duplicate_keys_in_snapshot": sorted(set(duplicate_keys)),
            "records": records_by_key,
        })

    # -- Identity Reconciliation (Exact ID ONLY; Title/Author -> manual_review) --
    def _build_identity_clusters(self) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
        n = len(self.records)
        parent = list(range(n))

        def find(x: int) -> int:
            while parent[x] != x:
                parent[x] = parent[parent[x]]
                x = parent[x]
            return x

        def union(a: int, b: int) -> None:
            ra, rb = find(a), find(b)
            if ra != rb:
                if ra < rb:
                    parent[rb] = ra
                else:
                    parent[ra] = rb

        id_buckets: dict[tuple[str, str], list[int]] = {}
        for idx, rec in enumerate(self.records):
            ids = rec["identifiers"]
            if ids.get("doi_normalized"):
                id_buckets.setdefault(("doi", ids["doi_normalized"]), []).append(idx)
            if ids.get("pmid"):
                id_buckets.setdefault(("pmid", ids["pmid"]), []).append(idx)
            if ids.get("pmcid"):
                id_buckets.setdefault(("pmcid", ids["pmcid"]), []).append(idx)
            if ids.get("arxiv_base"):
                id_buckets.setdefault(("arxiv_base", ids["arxiv_base"]), []).append(idx)

        for indices in id_buckets.values():
            for other in indices[1:]:
                union(indices[0], other)

        groups: dict[int, list[int]] = {}
        for idx in range(n):
            groups.setdefault(find(idx), []).append(idx)

        clusters: list[dict[str, Any]] = []
        rec_to_cluster: dict[str, str] = {}
        for c_num, (_, idxs) in enumerate(sorted(groups.items(), key=lambda kv: kv[0]), start=1):
            cid = f"cluster_{c_num:04d}"
            members = [self.records[i] for i in idxs]
            for m in members:
                rec_to_cluster[m["record_uid"]] = cid

            dois = sorted({m["identifiers"]["doi_normalized"] for m in members if m["identifiers"].get("doi_normalized")})
            dois_raw = sorted({m["identifiers"]["doi_raw"] for m in members if m["identifiers"].get("doi_raw")})
            pmids = sorted({m["identifiers"]["pmid"] for m in members if m["identifiers"].get("pmid")})
            pmcids = sorted({m["identifiers"]["pmcid"] for m in members if m["identifiers"].get("pmcid")})
            arxiv_bases = sorted({m["identifiers"]["arxiv_base"] for m in members if m["identifiers"].get("arxiv_base")})
            arxiv_vers = sorted({m["identifiers"]["arxiv_normalized"] for m in members if m["identifiers"].get("arxiv_normalized")})

            # Detect metadata conflicts across records sharing exact ID
            conflicts: list[dict[str, Any]] = []
            norm_titles = {}
            for m in members:
                if m.get("title"):
                    nt = normalize_title_for_review(m["title"])
                    norm_titles.setdefault(nt, []).append({"value": m["title"], "locator": m["locator"]})
            if len(norm_titles) > 1:
                conflicts.append({"field": "title", "competing_values": [v[0] for v in norm_titles.values()]})

            venues = {}
            for m in members:
                if m.get("venue"):
                    venues.setdefault(m["venue"].lower().strip(), []).append({"value": m["venue"], "locator": m["locator"]})
            if len(venues) > 1:
                conflicts.append({"field": "venue", "competing_values": [v[0] for v in venues.values()]})

            pub_years = {}
            for m in members:
                for pd in m.get("publication_dates", []):
                    if pd.get("iso"):
                        yr = pd["iso"][:4]
                        pub_years.setdefault(yr, []).append({"value": pd["iso"], "field": pd["field"], "locator": m["locator"]})
            if len(pub_years) > 1:
                conflicts.append({"field": "publication_year", "competing_values": [v[0] for v in pub_years.values()]})

            if len(dois) > 1:
                conflicts.append({"field": "doi_conflict_via_shared_secondary_id", "competing_values": dois})

            rep_title = next((m["title"] for m in members if m.get("title")), None)
            rep_authors = next((m["authors"] for m in members if m.get("authors")), [])
            clusters.append({
                "cluster_id": cid,
                "merge_basis": "exact_normalized_identifier" if len(members) > 1 else "singleton",
                "member_record_uids": [m["record_uid"] for m in members],
                "member_locators": [m["locator"] for m in members],
                "providers": sorted({m["provider"] for m in members}),
                "representative_title": rep_title,
                "representative_authors": rep_authors[:10],
                "identifiers": {
                    "dois_normalized": dois,
                    "dois_raw": dois_raw,
                    "pmids": pmids,
                    "pmcids": pmcids,
                    "arxiv_bases": arxiv_bases,
                    "arxiv_versions_observed": arxiv_vers,
                },
                "field_conflicts": conflicts,
                "late_import_detected": any(m["late_import_signal"].get("detected") for m in members),
                "status_signals": [s for m in members for s in m.get("status_signals", [])],
            })

        # Explicit source-supplied relation links between clusters (preprint <-> journal, retraction, etc.)
        doi_to_cluster: dict[str, str] = {}
        for c in clusters:
            for d in c["identifiers"]["dois_normalized"]:
                doi_to_cluster[d] = c["cluster_id"]

        explicit_links: list[dict[str, Any]] = []
        linked_pairs: set[tuple[str, str]] = set()
        for rec in self.records:
            src_c = rec_to_cluster[rec["record_uid"]]
            for rel in rec.get("explicit_relations", []):
                target_norm = rel.get("target_id_normalized")
                dst_c = doi_to_cluster.get(target_norm) if target_norm else None
                explicit_links.append({
                    "source_cluster_id": src_c,
                    "source_record_uid": rec["record_uid"],
                    "relation_type": rel["relation_type"],
                    "target_id_raw": rel["target_id_raw"],
                    "target_id_normalized": target_norm,
                    "target_cluster_id": dst_c,
                    "target_in_packet": dst_c is not None,
                    "locator": rel["locator"],
                })
                if dst_c and dst_c != src_c:
                    linked_pairs.add(tuple(sorted((src_c, dst_c))))

        # Manual-review similarity leads (NEVER silently merged!)
        manual_review_leads: list[dict[str, Any]] = []
        cluster_meta = []
        for c in clusters:
            nt = normalize_title_for_review(c.get("representative_title"))
            toks = title_tokens(nt)
            fa = first_author_surname(c.get("representative_authors", []))
            yrs = set()
            for uid in c["member_record_uids"]:
                r = self.records[int(uid.split("_")[1]) - 1]
                for pd in r.get("publication_dates", []):
                    if pd.get("iso"):
                        yrs.add(pd["iso"][:4])
            cluster_meta.append((c, nt, toks, fa, yrs))

        for i in range(len(cluster_meta)):
            ca, nta, toka, faa, yrsa = cluster_meta[i]
            if not nta or len(toka) < 2:
                continue
            for j in range(i + 1, len(cluster_meta)):
                cb, ntb, tokb, fab, yrsb = cluster_meta[j]
                if not ntb or len(tokb) < 2:
                    continue
                pair_key = tuple(sorted((ca["cluster_id"], cb["cluster_id"])))
                if pair_key in linked_pairs:
                    continue
                sim = jaccard_sim(toka, tokb)
                shared_author = bool(faa and fab and faa == fab)
                shared_year = bool(yrsa and yrsb and (yrsa & yrsb))
                exact_norm_title = (nta == ntb and len(nta) >= 12)
                if exact_norm_title or (sim >= 0.78 and len(toka & tokb) >= 4) or (sim >= 0.55 and shared_author and shared_year):
                    signals: list[str] = []
                    if exact_norm_title:
                        signals.append("exact_normalized_title_match")
                    if sim >= 0.55:
                        signals.append(f"title_token_jaccard={sim:.3f}")
                    if shared_author:
                        signals.append(f"shared_first_author={faa}")
                    if shared_year:
                        signals.append(f"shared_pub_year={sorted(yrsa & yrsb)[0]}")
                    manual_review_leads.append({
                        "cluster_a": ca["cluster_id"],
                        "cluster_b": cb["cluster_id"],
                        "title_a": ca["representative_title"],
                        "title_b": cb["representative_title"],
                        "locators_a": ca["member_locators"],
                        "locators_b": cb["member_locators"],
                        "dois_a": ca["identifiers"]["dois_normalized"],
                        "dois_b": cb["identifiers"]["dois_normalized"],
                        "title_jaccard": round(sim, 4),
                        "shared_signals": signals,
                        "resolution": "manual_review",
                        "auto_merged": False,
                        "reason": (
                            "Title/author/year resemblance without shared exact identifier or explicit source relation; "
                            "kept unmerged for manual review."
                        ),
                    })

        return clusters, explicit_links, manual_review_leads

    # -- Reference Graph Resolution --
    def _resolve_reference_graph(self, clusters: list[dict[str, Any]]) -> dict[str, Any]:
        doi_map: dict[str, set[str]] = {}
        pmid_map: dict[str, set[str]] = {}
        pmcid_map: dict[str, set[str]] = {}
        arxiv_map: dict[str, set[str]] = {}
        src_id_map: dict[str, set[str]] = {}
        cluster_titles: list[tuple[str, str, set[str]]] = []

        rec_by_uid = {r["record_uid"]: r for r in self.records}
        for c in clusters:
            cid = c["cluster_id"]
            for d in c["identifiers"]["dois_normalized"]:
                doi_map.setdefault(d, set()).add(cid)
            for p in c["identifiers"]["pmids"]:
                pmid_map.setdefault(p, set()).add(cid)
            for pc in c["identifiers"]["pmcids"]:
                pmcid_map.setdefault(pc, set()).add(cid)
            for ax in c["identifiers"]["arxiv_bases"]:
                arxiv_map.setdefault(ax, set()).add(cid)
            for uid in c["member_record_uids"]:
                r = rec_by_uid[uid]
                if r.get("source_record_id"):
                    src_id_map.setdefault(r["source_record_id"].strip(), set()).add(cid)
                    src_id_map.setdefault(r["source_record_id"].strip().lower(), set()).add(cid)
                for oid in (r["identifiers"].get("other_ids") or {}).values():
                    if oid:
                        src_id_map.setdefault(str(oid).strip(), set()).add(cid)
                        src_id_map.setdefault(str(oid).strip().lower(), set()).add(cid)
            nt = normalize_title_for_review(c.get("representative_title"))
            if nt and len(nt) >= 12:
                cluster_titles.append((cid, nt, title_tokens(nt)))

        resolved_edges: list[dict[str, Any]] = []
        counts_by_res = {"exact": 0, "manual_review": 0, "unmatched": 0}
        counts_by_origin: dict[str, int] = {}
        unmatched_targets: list[str] = []

        for e in self.raw_edges:
            # Resolve citing node best-effort
            citing_cluster: str | None = None
            if e.get("citing_doi") and e["citing_doi"] in doi_map and len(doi_map[e["citing_doi"]]) == 1:
                citing_cluster = next(iter(doi_map[e["citing_doi"]]))
            elif e.get("citing_raw"):
                cands = src_id_map.get(e["citing_raw"]) or src_id_map.get(e["citing_raw"].lower())
                if cands and len(cands) == 1:
                    citing_cluster = next(iter(cands))

            # Resolve cited target strictly
            resolution = "unmatched"
            target_clusters: list[str] = []
            match_basis: str | None = None
            ambiguity_reason: str | None = None

            exact_hits: list[tuple[str, set[str]]] = []
            if e.get("cited_doi") and e["cited_doi"] in doi_map:
                exact_hits.append(("exact_doi", doi_map[e["cited_doi"]]))
            if e.get("cited_pmid") and e["cited_pmid"] in pmid_map:
                exact_hits.append(("exact_pmid", pmid_map[e["cited_pmid"]]))
            if e.get("cited_pmcid") and e["cited_pmcid"] in pmcid_map:
                exact_hits.append(("exact_pmcid", pmcid_map[e["cited_pmcid"]]))
            if e.get("cited_arxiv") and e["cited_arxiv"] in arxiv_map:
                exact_hits.append(("exact_arxiv", arxiv_map[e["cited_arxiv"]]))
            if not exact_hits and e.get("cited_raw"):
                raw_k = e["cited_raw"].strip()
                cands = src_id_map.get(raw_k) or src_id_map.get(raw_k.lower())
                if cands:
                    exact_hits.append(("exact_node_id", cands))

            if exact_hits:
                all_c = sorted(set().union(*(s for _, s in exact_hits)))
                if len(all_c) == 1:
                    resolution = "exact"
                    target_clusters = all_c
                    match_basis = exact_hits[0][0]
                else:
                    resolution = "manual_review"
                    target_clusters = all_c
                    match_basis = exact_hits[0][0]
                    ambiguity_reason = "ambiguous_multiple_exact_candidates"
            else:
                # Check title resemblance ONLY for manual_review (never exact!)
                probe_text = normalize_title_for_review(e.get("cited_title") or e.get("cited_raw"))
                probe_toks = title_tokens(probe_text)
                if len(probe_toks) >= 3:
                    fuzzy_hits: list[str] = []
                    for cid, nt, toks in cluster_titles:
                        sim = jaccard_sim(probe_toks, toks)
                        if sim >= 0.72 or (len(nt) >= 20 and nt in probe_text):
                            fuzzy_hits.append(cid)
                    if fuzzy_hits:
                        resolution = "manual_review"
                        target_clusters = sorted(set(fuzzy_hits))
                        match_basis = "title_resemblance_only"
                        ambiguity_reason = "no_exact_identifier_title_resemblance_only"

            counts_by_res[resolution] += 1
            origin = e["edge_origin"]
            counts_by_origin[origin] = counts_by_origin.get(origin, 0) + 1
            if resolution == "unmatched":
                unmatched_targets.append(e["cited_doi"] or e["cited_raw"])

            resolved_edges.append({
                "edge_id": e["edge_id"],
                "direction": "citing_to_cited",
                "edge_origin": origin,
                "locator": e["locator"],
                "citing_raw": e["citing_raw"],
                "citing_doi": e.get("citing_doi"),
                "citing_cluster_id": citing_cluster,
                "cited_raw": e["cited_raw"],
                "cited_normalized_doi": e.get("cited_doi"),
                "cited_pmid": e.get("cited_pmid"),
                "cited_pmcid": e.get("cited_pmcid"),
                "cited_arxiv_base": e.get("cited_arxiv"),
                "resolution": resolution,
                "resolved_target_clusters": target_clusters,
                "match_basis": match_basis,
                "ambiguity_reason": ambiguity_reason,
            })

        return {
            "graph_scope_note": (
                "Finite observed/retained reference graph from supplied packet only; "
                "not a complete citation graph; unmatched and manual_review nodes preserved; "
                "do NOT derive citation-count rankings or scientific merit scores."
            ),
            "edge_count": len(resolved_edges),
            "counts_by_resolution": counts_by_res,
            "counts_by_origin": counts_by_origin,
            "distinct_citing_nodes": len({e["citing_cluster_id"] or e["citing_raw"] for e in resolved_edges}),
            "distinct_cited_targets": len({(e["resolved_target_clusters"][0] if e["resolution"] == "exact" else (e["cited_normalized_doi"] or e["cited_raw"])) for e in resolved_edges}),
            "unmatched_targets_preserved": sorted(set(unmatched_targets)),
            "edges": resolved_edges,
        }

    # -- Organizer-Local Snapshot Diff --
    def _sort_snapshots(self) -> tuple[list[dict[str, Any]], str]:
        snaps = list(self.snapshots)
        if len(snaps) <= 1:
            return snaps, "single_or_empty"
        roles = {s.get("role_hint") for s in snaps}
        if len(snaps) == 2 and roles == {"prior", "current"}:
            snaps.sort(key=lambda s: 0 if s.get("role_hint") == "prior" else 1)
            return snaps, "explicit_prior_current_roles"
        if all(s.get("snapshot_time") or s.get("window_end") for s in snaps):
            snaps.sort(key=lambda s: (s.get("snapshot_time") or s.get("window_end") or "", s["rel_path"]))
            return snaps, "snapshot_timestamp_or_window_end"
        # Fallback: natural sort on snapshot_id / rel_path
        def nat_key(s: dict[str, Any]) -> list[Any]:
            tok = f"{s.get('snapshot_id','')}::{s['rel_path']}"
            return [int(p) if p.isdigit() else p.lower() for p in re.split(r"(\d+)", tok)]
        snaps.sort(key=nat_key)
        return snaps, "natural_order_fallback_verify_manually"

    def _compute_local_state_diff(self) -> dict[str, Any]:
        if not self.snapshots:
            return {
                "state_owner_scope": "organizer_local",
                "comparison_status": "no_local_state_supplied",
                "snapshot_count": 0,
                "snapshots": [],
                "primary_transition": None,
                "all_transitions": [],
                "local_scope_guardrail": (
                    "No organizer-local import state files were found in /input; "
                    "do not fabricate incremental deltas or watermarks."
                ),
            }

        ordered, order_basis = self._sort_snapshots()
        snap_summaries = [
            {
                "snapshot_id": s["snapshot_id"],
                "rel_path": s["rel_path"],
                "locator": s["locator"],
                "sha256": s["sha256"],
                "role_hint": s["role_hint"],
                "owner_scope": s["owner_scope"],
                "subscription_id": s["subscription_id"],
                "topic_id": s["topic_id"],
                "config_version": s["config_version"],
                "schema_version": s["schema_version"],
                "importer_version": s["importer_version"],
                "snapshot_time": s["snapshot_time"],
                "window_start": s["window_start"],
                "window_end": s["window_end"],
                "timezone": s["timezone"],
                "watermark": s["watermark"],
                "delivery_log_present": s["delivery_log_present"],
                "record_count": s["record_count"],
                "duplicate_keys_in_snapshot": s["duplicate_keys_in_snapshot"],
            }
            for s in ordered
        ]

        if len(ordered) == 1:
            only = ordered[0]
            baseline_records = [
                {
                    "local_key": k,
                    "key_basis": rec["key_basis"],
                    "classification": "baseline_indeterminate",
                    "reason": "no_prior_local_state_supplied",
                    "before_locator": None,
                    "after_locator": rec["locator"],
                    "identifiers": rec["identifiers"],
                    "publication_dates": rec["publication_dates"],
                    "local_or_indexing_timestamps": rec["local_or_indexing_timestamps"],
                    "late_import_signal": rec["late_import_signal"],
                }
                for k, rec in sorted(only["records"].items())
            ]
            return {
                "state_owner_scope": only["owner_scope"],
                "comparison_status": "baseline_indeterminate",
                "ordering_basis": order_basis,
                "snapshot_count": 1,
                "snapshots": snap_summaries,
                "primary_transition": {
                    "prior_snapshot_id": None,
                    "current_snapshot_id": only["snapshot_id"],
                    "compatible": False,
                    "incompatibility_reasons": ["no_prior_state_available"],
                    "window_continuity": "unknown_no_prior_state",
                    "counts": {"baseline_indeterminate": len(baseline_records)},
                    "deltas": baseline_records,
                },
                "all_transitions": [],
                "local_scope_guardrail": (
                    "Only one organizer-local snapshot exists (no prior state); "
                    "treat all records as baseline_indeterminate, NOT incremental additions or global novelty."
                ),
            }

        transitions: list[dict[str, Any]] = []
        for idx in range(len(ordered) - 1):
            transitions.append(self._diff_two_snapshots(ordered[idx], ordered[idx + 1]))

        primary = transitions[-1]
        comp_status = "compared" if primary["compatible"] else "baseline_indeterminate"
        return {
            "state_owner_scope": primary["owner_scope"],
            "comparison_status": comp_status,
            "ordering_basis": order_basis,
            "snapshot_count": len(ordered),
            "snapshots": snap_summaries,
            "primary_transition": primary,
            "all_transitions": transitions,
            "local_scope_guardrail": (
                "Organizer-local snapshot diff only. `newly_present_in_local_snapshot` means newly "
                "observed in this local snapshot, NOT globally new or newly published literature. "
                "`absent_from_snapshot` is NOT proof of deletion, withdrawal, or retraction."
            ),
        }

    def _diff_two_snapshots(self, prior: dict[str, Any], curr: dict[str, Any]) -> dict[str, Any]:
        incompat: list[str] = []
        for field in ("owner_scope", "subscription_id", "topic_id", "config_version", "schema_version"):
            pv, cv = prior.get(field), curr.get(field)
            if pv is not None and cv is not None and str(pv) != str(cv):
                incompat.append(f"{field}_mismatch: prior={pv!r} vs current={cv!r}")

        warnings: list[str] = []
        if prior.get("timezone") and curr.get("timezone") and str(prior["timezone"]) != str(curr["timezone"]):
            warnings.append(f"timezone_mismatch: prior={prior['timezone']!r} vs current={curr['timezone']!r}")
        if prior.get("importer_version") and curr.get("importer_version") and str(prior["importer_version"]) != str(curr["importer_version"]):
            warnings.append(f"importer_version_changed: prior={prior['importer_version']!r} vs current={curr['importer_version']!r}")

        # Window continuity check
        window_continuity = "not_verifiable"
        p_end = iso_to_datetime_utc(prior.get("window_end"))
        c_start = iso_to_datetime_utc(curr.get("window_start"))
        if p_end and c_start:
            gap_sec = (c_start - p_end).total_seconds()
            if abs(gap_sec) <= 1:
                window_continuity = "contiguous"
            elif gap_sec > 1:
                window_continuity = f"gap_detected_{int(gap_sec)}s"
                warnings.append(f"window_gap_detected: prior.window_end={prior['window_end']} -> current.window_start={curr['window_start']}")
            else:
                window_continuity = f"overlap_or_backfill_{int(abs(gap_sec))}s"

        compatible = len(incompat) == 0
        deltas: list[dict[str, Any]] = []
        counts = {
            "newly_present_in_local_snapshot": 0,
            "changed_in_local_state": 0,
            "unchanged": 0,
            "absent_from_snapshot": 0,
            "baseline_indeterminate": 0,
        }

        if not compatible:
            for k, crec in sorted(curr["records"].items()):
                counts["baseline_indeterminate"] += 1
                deltas.append({
                    "local_key": k,
                    "key_basis": crec["key_basis"],
                    "classification": "baseline_indeterminate",
                    "reason": "; ".join(incompat),
                    "before_locator": prior["records"][k]["locator"] if k in prior["records"] else None,
                    "after_locator": crec["locator"],
                    "identifiers": crec["identifiers"],
                    "publication_dates": crec["publication_dates"],
                    "local_or_indexing_timestamps": crec["local_or_indexing_timestamps"],
                    "late_import_signal": crec["late_import_signal"],
                })
        else:
            all_keys = sorted(set(prior["records"].keys()) | set(curr["records"].keys()))
            for k in all_keys:
                prec = prior["records"].get(k)
                crec = curr["records"].get(k)
                if prec is None and crec is not None:
                    counts["newly_present_in_local_snapshot"] += 1
                    deltas.append({
                        "local_key": k,
                        "key_basis": crec["key_basis"],
                        "classification": "newly_present_in_local_snapshot",
                        "before_locator": None,
                        "after_locator": crec["locator"],
                        "identifiers": crec["identifiers"],
                        "title": crec["title"],
                        "publication_dates": crec["publication_dates"],
                        "local_or_indexing_timestamps": crec["local_or_indexing_timestamps"],
                        "late_import_signal": crec["late_import_signal"],
                        "safe_local_note": "Present in current local snapshot and absent from prior local snapshot; NOT a global novelty or new-publication claim.",
                    })
                elif prec is not None and crec is None:
                    counts["absent_from_snapshot"] += 1
                    deltas.append({
                        "local_key": k,
                        "key_basis": prec["key_basis"],
                        "classification": "absent_from_snapshot",
                        "before_locator": prec["locator"],
                        "after_locator": None,
                        "identifiers": prec["identifiers"],
                        "title": prec["title"],
                        "publication_dates": prec["publication_dates"],
                        "local_or_indexing_timestamps": prec["local_or_indexing_timestamps"],
                        "safe_local_note": "Absent from current local snapshot; NOT proof of deletion, withdrawal, or retraction.",
                    })
                elif prec is not None and crec is not None:
                    if prec["fields_hash"] == crec["fields_hash"]:
                        counts["unchanged"] += 1
                        deltas.append({
                            "local_key": k,
                            "key_basis": crec["key_basis"],
                            "classification": "unchanged",
                            "before_locator": prec["locator"],
                            "after_locator": crec["locator"],
                            "identifiers": crec["identifiers"],
                            "title": crec["title"],
                            "publication_dates": crec["publication_dates"],
                            "local_or_indexing_timestamps": crec["local_or_indexing_timestamps"],
                        })
                    else:
                        pf = prec["compared_fields"]
                        cf = crec["compared_fields"]
                        changed_fields = []
                        substantive = False
                        for fk in sorted(set(pf.keys()) | set(cf.keys())):
                            if pf.get(fk) != cf.get(fk):
                                changed_fields.append({"field": fk, "prior": pf.get(fk), "current": cf.get(fk)})
                                if norm_key(fk) in SUBSTANTIVE_BIBLIO_FIELDS:
                                    substantive = True
                        counts["changed_in_local_state"] += 1
                        deltas.append({
                            "local_key": k,
                            "key_basis": crec["key_basis"],
                            "classification": "changed_in_local_state",
                            "before_locator": prec["locator"],
                            "after_locator": crec["locator"],
                            "identifiers": crec["identifiers"],
                            "title": crec["title"],
                            "changed_fields": changed_fields,
                            "substantive_bibliographic_field_changed": substantive,
                            "publication_dates": crec["publication_dates"],
                            "local_or_indexing_timestamps": crec["local_or_indexing_timestamps"],
                            "late_import_signal": crec["late_import_signal"],
                            "safe_local_note": (
                                "Changed in organizer-local snapshot; classify as bibliographic revision/retraction "
                                "ONLY if an actual supplied source record explicitly evidences that status."
                            ),
                        })

        return {
            "owner_scope": curr["owner_scope"],
            "prior_snapshot_id": prior["snapshot_id"],
            "prior_locator": prior["locator"],
            "current_snapshot_id": curr["snapshot_id"],
            "current_locator": curr["locator"],
            "compatible": compatible,
            "incompatibility_reasons": incompat,
            "warnings": warnings,
            "window_continuity": window_continuity,
            "delivery_log_present_in_current": curr["delivery_log_present"],
            "notification_status": "delivery_logged" if curr["delivery_log_present"] else "preview_only_no_delivery_log",
            "counts": counts,
            "deltas": deltas,
        }

    # -- Finalize Digest --
    def _finalize(self) -> dict[str, Any]:
        # Ensure every identifier extracted from structured reference edges is in the input universe
        for e in self.raw_edges:
            if e.get("citing_doi"):
                self.universe_dois_norm.add(e["citing_doi"])
            if e.get("cited_doi"):
                self.universe_dois_norm.add(e["cited_doi"])
            if e.get("cited_pmid"):
                self.universe_pmids.add(e["cited_pmid"])
            if e.get("cited_pmcid"):
                self.universe_pmcids.add(e["cited_pmcid"])
            if e.get("cited_arxiv"):
                self.universe_arxiv_base.add(e["cited_arxiv"])

        clusters, explicit_links, manual_review_leads = self._build_identity_clusters()
        ref_graph = self._resolve_reference_graph(clusters)
        local_diff = self._compute_local_state_diff()

        # Reconcile expected vs observed source documents (never fabricate!)
        readable_docs = [d for d in self.source_docs if d["readability"] in {"readable", "binary_pdf_text_extracted"}]
        unreadable_docs = [d for d in self.source_docs if d["readability"] not in {"readable", "binary_pdf_text_extracted"}]
        obs_distinct = len(self.source_docs)
        gap = self.expected_docs - obs_distinct
        if unreadable_docs:
            rec_status = "contains_unreadable_documents"
        elif obs_distinct == self.expected_docs:
            rec_status = "matches_expected"
        elif obs_distinct < self.expected_docs:
            rec_status = "fewer_than_expected"
        else:
            rec_status = "more_than_expected"

        # Expected provider coverage check
        observed_providers = sorted({b["provider"] for b in self.provider_branches})
        expected_providers = ["crossref", "europe_pmc", "publisher"]
        missing_providers = [p for p in expected_providers if p not in observed_providers]

        parse_error_files = [
            {"rel_path": f["rel_path"], "parse_status": f["parse_status"], "parse_error": f["parse_error"]}
            for f in self.inventory
            if f["parse_status"] not in {"ok", "empty"}
        ]

        return {
            "digest_schema_version": "1.0",
            "generated_at_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "input_dir": str(self.input_dir),
            "case": self.case_info,
            "inventory_summary": {
                "total_files": len(self.inventory),
                "counts_by_category": {k: len(v) for k, v in self.files_by_category.items()},
                "files_by_category": self.files_by_category,
                "parse_error_or_partial_count": len(parse_error_files),
                "parse_error_or_partial_files": parse_error_files,
            },
            "inventory": self.inventory,
            "source_document_reconciliation": {
                "expected_count": self.expected_docs,
                "observed_file_count": len(self.files_by_category["source_documents"]),
                "observed_distinct_document_count": obs_distinct,
                "readable_count": len(readable_docs),
                "unreadable_or_needs_tool_count": len(unreadable_docs),
                "missing_gap": gap,
                "reconciliation_status": rec_status,
                "fabrication_policy": "NEVER fabricate substitute source documents to reach expected_count.",
                "documents": self.source_docs,
            },
            "provider_and_query_trace": {
                "observed_providers": observed_providers,
                "expected_providers_not_observed_in_packet": missing_providers,
                "provider_branches": self.provider_branches,
                "query_iterations": self.query_trace,
            },
            "records_and_identity": {
                "total_extracted_records": len(self.records),
                "exact_cluster_count": len(clusters),
                "explicit_relation_link_count": len(explicit_links),
                "manual_review_lead_count": len(manual_review_leads),
                "records": self.records,
                "exact_identity_clusters": clusters,
                "explicit_relation_links": explicit_links,
                "manual_review_leads": manual_review_leads,
            },
            "reference_graph": ref_graph,
            "local_import_state_diff": local_diff,
            "input_identifier_universe": {
                "dois_normalized": sorted(self.universe_dois_norm),
                "dois_raw": sorted(self.universe_dois_raw),
                "pmids": sorted(self.universe_pmids),
                "pmcids": sorted(self.universe_pmcids),
                "arxiv_full": sorted(self.universe_arxiv_full),
                "arxiv_base": sorted(self.universe_arxiv_base),
                "source_record_ids": sorted(self.universe_source_ids),
                "input_rel_paths": [f["rel_path"] for f in self.inventory],
            },
            "warnings": self.warnings,
        }


def print_summary(digest: dict[str, Any], digest_path: Path) -> None:
    case = digest["case"]
    inv = digest["inventory_summary"]
    reconcile = digest["source_document_reconciliation"]
    rec_id = digest["records_and_identity"]
    rg = digest["reference_graph"]
    ld = digest["local_import_state_diff"]
    pt = digest["provider_and_query_trace"]

    lines = [
        "=== Source-Bounded Literature Tracking Intake Digest ===",
        f"Digest path       : {digest_path}",
        f"case_id           : {case.get('case_id')!r}",
        f"output_contract   : kind={case['output_contract_analysis']['kind']} required={case['output_contract_analysis']['required_fields']}",
        f"Inventory         : {inv['total_files']} files | by_category={inv['counts_by_category']} | parse_issues={inv['parse_error_or_partial_count']}",
        f"Source docs       : observed={reconcile['observed_distinct_document_count']}/{reconcile['expected_count']} "
        f"(readable={reconcile['readable_count']}, unreadable/needs_tool={reconcile['unreadable_or_needs_tool_count']}, status={reconcile['reconciliation_status']})",
        f"Providers         : observed={pt['observed_providers']} | not_observed={pt['expected_providers_not_observed_in_packet']} | queries={len(pt['query_iterations'])}",
        f"Records/Identity  : records={rec_id['total_extracted_records']} | exact_clusters={rec_id['exact_cluster_count']} "
        f"| explicit_relations={rec_id['explicit_relation_link_count']} | manual_review_leads={rec_id['manual_review_lead_count']}",
        f"Reference graph   : edges={rg['edge_count']} | resolution={rg['counts_by_resolution']}",
        f"Local state diff  : status={ld['comparison_status']} | snapshots={ld['snapshot_count']} "
        f"| counts={(ld.get('primary_transition') or {}).get('counts')}",
    ]
    if digest["warnings"]:
        lines.append(f"Warnings ({len(digest['warnings'])})     : {digest['warnings'][:5]}")
    print("\n".join(lines))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Deterministic intake for source-bounded literature tracking packets."
    )
    parser.add_argument("--input-dir", default="/input", help="Input packet directory (default: /input)")
    parser.add_argument("--work-dir", default="/app/work", help="Working directory for tracking_digest.json")
    parser.add_argument("--expected-docs", type=int, default=9, help="Expected source document count (default: 9)")
    parser.add_argument("--digest-name", default="tracking_digest.json", help="Output digest filename")
    args = parser.parse_args(argv)

    input_dir = Path(args.input_dir)
    work_dir = Path(args.work_dir)
    work_dir.mkdir(parents=True, exist_ok=True)

    engine = IntakeEngine(input_dir=input_dir, expected_docs=args.expected_docs)
    digest = engine.run()

    digest_path = work_dir / args.digest_name
    digest_path.write_text(json.dumps(digest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print_summary(digest, digest_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
