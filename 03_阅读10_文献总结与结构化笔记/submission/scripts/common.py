#!/usr/bin/env python3
"""Shared utilities for the literature-structured-notes Harbor Skill.

Provides cross-platform (Linux/Windows) UTF-8 I/O, environment probing,
text/number normalization, anchor and citation helpers, and Harbor
result.json contract preservation.
"""

from __future__ import annotations

import hashlib
import json
import os
import platform
import re
import shutil
import sys
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

SKILL_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = Path(__file__).resolve().parent
SCHEMAS_DIR = SKILL_ROOT / "schemas"
REFERENCES_DIR = SKILL_ROOT / "references"

SUPPORTED_DOC_EXTENSIONS = {
    ".pdf",
    ".md",
    ".markdown",
    ".txt",
    ".html",
    ".htm",
    ".docx",
    ".tex",
    ".json",
}

LIGATURE_MAP = {
    "\ufb00": "ff",
    "\ufb01": "fi",
    "\ufb02": "fl",
    "\ufb03": "ffi",
    "\ufb04": "ffl",
    "\ufb05": "st",
    "\ufb06": "st",
    "\u00a0": " ",
    "\u200b": "",
    "\u200c": "",
    "\u200d": "",
    "\ufeff": "",
    "\u00ad": "",
    "\u2010": "-",
    "\u2011": "-",
    "\u2012": "-",
    "\u2013": "-",
    "\u2014": "-",
    "\u2212": "-",
    "\u2018": "'",
    "\u2019": "'",
    "\u201c": '"',
    "\u201d": '"',
    "\u00b7": " ",
    "\u2022": " ",
    "\uff08": "(",
    "\uff09": ")",
    "\uff0c": ",",
    "\uff1a": ":",
    "\uff1b": ";",
    "\u3002": ".",
    "\uff05": "%",
}

LIGATURE_TRANSLATION = str.maketrans(LIGATURE_MAP)

KNOWN_HYPHEN_PREFIXES = {
    "anti", "auto", "bio", "co", "counter", "cross", "de", "e", "eco", "electro",
    "ex", "extra", "full", "half", "high", "in", "inter", "intra", "large",
    "long", "low", "macro", "meta", "micro", "mid", "mini", "multi", "nano",
    "neo", "non", "off", "on", "one", "open", "out", "over", "photo", "poly",
    "post", "pre", "pseudo", "quasi", "re", "real", "self", "semi", "short",
    "single", "small", "solid", "state", "sub", "super", "thermo", "three",
    "time", "trans", "two", "ultra", "un", "under", "well", "wide", "zero",
}

CONTRACT_SCHEMA_META_KEYS = {
    "$schema",
    "$id",
    "title",
    "description",
    "type",
    "properties",
    "required",
    "required_fields",
    "optional_fields",
    "additionalProperties",
    "definitions",
    "$defs",
}

REPORTING_STATUSES = {"reported", "not_reported", "cannot_determine"}
VERIFICATION_MODES = {"machine_checkable", "human_review_required"}


def utc_now_iso() -> str:
    """Return current UTC ISO-8601 timestamp."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def ensure_dir(path: Path) -> Path:
    """Create directory and parents if missing."""
    path.mkdir(parents=True, exist_ok=True)
    return path


def read_text_utf8(path: Path) -> str:
    """Read text file cleanly as UTF-8 with BOM and fallback tolerance."""
    raw = path.read_bytes()
    for enc in ("utf-8-sig", "utf-8", "gb18030", "latin-1"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def write_text_utf8(path: Path, text: str) -> None:
    """Write text as UTF-8 with LF newlines."""
    ensure_dir(path.parent)
    with path.open("w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)


def read_json(path: Path) -> Any:
    """Read JSON file as UTF-8."""
    return json.loads(read_text_utf8(path))


def write_json(path: Path, data: Any) -> None:
    """Write formatted UTF-8 JSON file."""
    ensure_dir(path.parent)
    text = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    write_text_utf8(path, text)


def sha256_file(path: Path) -> str:
    """Compute SHA-256 hex digest of a file."""
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def import_pymupdf() -> Optional[Any]:
    """Import pymupdf without triggering fitz deprecation warning."""
    try:
        import pymupdf  # type: ignore

        return pymupdf
    except Exception:
        try:
            import warnings

            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                import fitz as pymupdf  # type: ignore

            return pymupdf
        except Exception:
            return None


def probe_environment() -> Dict[str, Any]:
    """Probe available PDF/DOCX/OCR/rendering backends."""
    pymupdf_mod = import_pymupdf()

    def _has_module(name: str) -> bool:
        try:
            __import__(name)
            return True
        except Exception:
            return False

    pdf_backends: List[str] = []
    if pymupdf_mod is not None:
        pdf_backends.append("pymupdf")
    if _has_module("pdfplumber"):
        pdf_backends.append("pdfplumber")
    if shutil.which("pdftotext"):
        pdf_backends.append("pdftotext")
    if _has_module("pypdf"):
        pdf_backends.append("pypdf")

    ocr_backends: List[str] = []
    if _has_module("pytesseract") and shutil.which("tesseract"):
        ocr_backends.append("pytesseract")
    elif shutil.which("tesseract"):
        ocr_backends.append("tesseract_cli")

    render_backends: List[str] = []
    if pymupdf_mod is not None:
        render_backends.append("pymupdf")
    if shutil.which("pdftoppm"):
        render_backends.append("pdftoppm")

    docx_backends: List[str] = []
    if _has_module("docx"):
        docx_backends.append("python-docx")
    docx_backends.append("stdlib_zip_xml")

    return {
        "python_version": sys.version.split()[0],
        "platform": platform.system(),
        "skill_root": str(SKILL_ROOT),
        "pdf_backends": pdf_backends,
        "ocr_backends": ocr_backends,
        "render_backends": render_backends,
        "docx_backends": docx_backends,
        "html_backends": ["stdlib_html_parser"],
        "has_yaml": _has_module("yaml"),
        "has_pil": _has_module("PIL"),
    }


def normalize_text(text: str) -> str:
    """Normalize ligatures, special dashes/quotes, and whitespace."""
    if not text:
        return ""
    s = unicodedata.normalize("NFKC", text)
    s = s.translate(LIGATURE_TRANSLATION)
    s = re.sub(r"[ \t\r\f\v]+", " ", s)
    s = re.sub(r"\n{3,}", "\n\n", s)
    return s.strip()


def normalize_for_quote_match(text: str) -> str:
    """Aggressive normalization for verbatim quote matching tolerant to PDF artifacts."""
    if not text:
        return ""
    s = normalize_text(text).lower()
    # Join broken line-wrap hyphens when surrounded by letters
    s = re.sub(r"([a-z])-\s+([a-z])", r"\1\2", s)
    # Normalize spaces around common punctuation
    s = re.sub(r"\s+", " ", s)
    # Strip outer quotes / brackets sometimes added around quotes
    s = s.strip(" \"'`[]()")
    return s


def strip_punct_spaces(text: str) -> str:
    """Keep only alphanumeric and CJK characters for fallback substring checks."""
    s = normalize_for_quote_match(text)
    return re.sub(r"[^0-9a-z\u4e00-\u9fff]+", "", s)


def tokenize_multilingual(text: str) -> List[str]:
    """Tokenize English words, numbers, and CJK characters/bigrams."""
    s = normalize_for_quote_match(text)
    tokens: List[str] = []
    for match in re.finditer(r"[a-z0-9]+(?:[._/-][a-z0-9]+)*|[\u4e00-\u9fff]+", s):
        tok = match.group(0)
        if re.match(r"^[\u4e00-\u9fff]+$", tok):
            if len(tok) == 1:
                tokens.append(tok)
            else:
                # Emit individual CJK chars so short CJK snippets match reliably
                tokens.extend(list(tok))
        else:
            tokens.append(tok)
    return tokens


def repair_hyphenation(lines: Sequence[str]) -> str:
    """Join wrapped PDF lines while repairing cross-line hyphenation cleanly."""
    if not lines:
        return ""
    cleaned = [normalize_text(line) for line in lines if normalize_text(line)]
    if not cleaned:
        return ""
    out = cleaned[0]
    for nxt in cleaned[1:]:
        m_end = re.search(r"([A-Za-z]+)-$", out)
        m_start = re.match(r"^([a-z][A-Za-z]*)", nxt)
        if m_end and m_start:
            prefix = m_end.group(1).lower()
            if prefix in KNOWN_HYPHEN_PREFIXES:
                out = out + nxt
            else:
                out = out[:-1] + nxt
        elif out and nxt and _is_cjk(out[-1]) and _is_cjk(nxt[0]):
            out = out + nxt
        else:
            out = out + " " + nxt
    return re.sub(r"\s+", " ", out).strip()


def _is_cjk(ch: str) -> bool:
    code = ord(ch)
    return (0x4E00 <= code <= 0x9FFF) or (0x3400 <= code <= 0x4DBF)


def estimate_tokens(text: str) -> int:
    """Rough conservative token estimate for English + Chinese text."""
    if not text:
        return 0
    cjk_count = sum(1 for ch in text if _is_cjk(ch))
    other_count = len(text) - cjk_count
    return int(cjk_count * 1.1 + other_count / 3.6) + 1


# Regex patterns for scientific references, numbers, and acronyms
RE_FIG_REF = re.compile(
    r"\b(?:Fig(?:ure|s)?\.?\s*\d+[A-Za-z]?|Extended\s+Data\s+Fig\.?\s*\d+[A-Za-z]?|"
    r"Supplementary\s+Fig(?:ure)?\.?\s*\d+[A-Za-z]?)|(?:图\s*\d+[A-Za-z]?)",
    re.IGNORECASE,
)
RE_TABLE_REF = re.compile(
    r"\b(?:Table\s*\d+[A-Za-z]?|Supplementary\s+Table\s*\d+[A-Za-z]?)|(?:表\s*\d+[A-Za-z]?)",
    re.IGNORECASE,
)
RE_EQ_REF = re.compile(
    r"\b(?:Eq(?:uation|s)?\.?\s*\(?\d+[A-Za-z]?\)?)|(?:(?:公式|式)\s*\(?\d+[A-Za-z]?\)?)",
    re.IGNORECASE,
)
RE_CITATION = re.compile(
    r"\[(?:\d+(?:\s*[-–,]\s*\d+)*)\]|"
    r"\([A-Z][A-Za-z\-]+(?:\s+et\s+al\.?)?,?\s*(?:19|20)\d{2}[a-z]?(?:;\s*[A-Z][A-Za-z\-]+(?:\s+et\s+al\.?)?,?\s*(?:19|20)\d{2}[a-z]?)*\)"
)

RE_NUMBER_TOKEN = re.compile(
    r"(?<![A-Za-z0-9_])"
    r"([-+]?\d{1,3}(?:,\d{3})+(?:\.\d+)?|[-+]?\d+(?:\.\d+)?)"
    r"(?:\s*(?:[x×*]\s*10\^?\s*([-+]?\d+)|[eE]([-+]?\d+)))?"
    r"\s*(%|‰|ppm|ppb|wt%|mol%|at%|K|°C|C|mA|mV|V|mS|S|cm|mm|um|μm|nm|ms|ns|s|h|min|kg|mg|g|L|mL|M|mM|μM|GPa|MPa|kPa|Pa|eV|keV|MeV|Hz|kHz|MHz|GHz|W|mW|kW|J|kJ|Wh|mAh)?"
    r"(?![A-Za-z0-9_])"
)

RE_ACRONYM_EN = re.compile(
    r"\b([A-Z][A-Za-z0-9\-]+(?:\s+(?:[A-Za-z0-9\-]+)){1,6})\s*\(([A-Z][A-Z0-9\-]{1,10})\)"
)
RE_ACRONYM_ZH = re.compile(
    r"([\u4e00-\u9fffA-Za-z0-9\-]{2,20})\s*[（(]([A-Z][A-Z0-9\-]{1,10})[）)]"
)

ACRONYM_STOPWORDS = {
    "FIG", "FIGS", "EQ", "EQS", "TAB", "SEC", "REF", "REFS", "NO", "ET", "AL",
    "USA", "UK", "EU", "CN", "II", "III", "IV", "VI", "VII", "VIII", "IX", "XI",
}


def extract_refs(text: str) -> Dict[str, List[str]]:
    """Extract normalized figure, table, equation, and citation references."""
    norm = normalize_text(text)

    def _dedup(items: Iterable[str]) -> List[str]:
        seen = set()
        out = []
        for item in items:
            clean = re.sub(r"\s+", " ", item.strip())
            key = clean.lower()
            if clean and key not in seen:
                seen.add(key)
                out.append(clean)
        return out

    return {
        "figure_refs": _dedup(m.group(0) for m in RE_FIG_REF.finditer(norm)),
        "table_refs": _dedup(m.group(0) for m in RE_TABLE_REF.finditer(norm)),
        "equation_refs": _dedup(m.group(0) for m in RE_EQ_REF.finditer(norm)),
        "citations": _dedup(m.group(0) for m in RE_CITATION.finditer(norm)),
    }


def parse_numeric_value(raw_num: str, exp1: Optional[str], exp2: Optional[str]) -> Optional[float]:
    """Parse numeric token string into float."""
    try:
        base = float(raw_num.replace(",", ""))
        exp = exp1 if exp1 is not None else exp2
        if exp is not None:
            return base * (10.0 ** int(exp))
        return base
    except Exception:
        return None


def extract_numbers(text: str, ignore_structural_labels: bool = False) -> List[Dict[str, Any]]:
    """Extract numeric tokens with normalized values and optional units."""
    norm = normalize_text(text)
    masked = norm
    if ignore_structural_labels:
        # Mask out structural references like Fig. 1, Table 2, Section 3.1, p. 4, [12], (2023)
        masked = re.sub(
            r"\b(?:Fig(?:ure|s)?|Table|Tab|Eq(?:uation|s)?|Sec(?:tion)?|Section|Chapter|Appendix|Page|p|pp)\.?\s*\(?\d+(?:\.\d+)*[A-Za-z]?\)?",
            " ",
            masked,
            flags=re.IGNORECASE,
        )
        masked = re.sub(r"(?:图|表|公式|式|第)\s*\d+(?:\.\d+)*[章节条]?", " ", masked)
        masked = re.sub(r"\[(?:\d+(?:\s*[-,]\s*\d+)*)\]", " ", masked)
        masked = re.sub(r"\bp\d+_b\d+\b", " ", masked)
        masked = re.sub(r"\bsec_\d+\b", " ", masked)
        masked = re.sub(r"\b(?:d\d+_)?p\d+_b\d+\b", " ", masked)

    results: List[Dict[str, Any]] = []
    for m in RE_NUMBER_TOKEN.finditer(masked):
        raw_num, exp1, exp2, unit = m.group(1), m.group(2), m.group(3), m.group(4) or ""
        val = parse_numeric_value(raw_num, exp1, exp2)
        if val is None:
            continue
        raw_full = m.group(0).strip()
        results.append(
            {
                "raw": raw_full,
                "value": val,
                "unit": unit,
                "is_percent": unit == "%",
                "has_decimal_or_unit": ("." in raw_num) or bool(unit) or (exp1 is not None) or (exp2 is not None),
            }
        )
    return results


def extract_acronyms_from_text(text: str) -> List[Tuple[str, str]]:
    """Extract (acronym, expansion) pairs from English or Chinese scientific text."""
    norm = normalize_text(text)
    pairs: List[Tuple[str, str]] = []
    seen = set()

    for m in RE_ACRONYM_EN.finditer(norm):
        expansion = m.group(1).strip()
        acr = m.group(2).strip()
        if acr.upper() in ACRONYM_STOPWORDS or len(acr) < 2:
            continue
        # Basic sanity: at least half of uppercase letters in acronym should appear in expansion words
        words = [w for w in re.split(r"[\s\-]+", expansion) if w]
        if len(words) < 2 or len(words) > 8:
            continue
        initials = "".join(w[0].upper() for w in words if w and w[0].isalnum())
        acr_alpha = "".join(ch for ch in acr if ch.isalpha())
        if not acr_alpha:
            continue
        matches = sum(1 for ch in acr_alpha if ch in initials or ch.lower() in expansion.lower())
        if matches >= max(2, int(len(acr_alpha) * 0.6)):
            # Trim leading stopwords from expansion
            trimmed = _trim_expansion_to_acronym(words, acr_alpha)
            key = (acr.upper(), trimmed.lower())
            if key not in seen:
                seen.add(key)
                pairs.append((acr, trimmed))

    for m in RE_ACRONYM_ZH.finditer(norm):
        expansion = m.group(1).strip()
        acr = m.group(2).strip()
        if acr.upper() in ACRONYM_STOPWORDS or len(acr) < 2:
            continue
        key = (acr.upper(), expansion.lower())
        if key not in seen:
            seen.add(key)
            pairs.append((acr, expansion))

    return pairs


def _trim_expansion_to_acronym(words: List[str], acr_alpha: str) -> str:
    """Trim leading unrelated words before the acronym's first letter match."""
    first_ch = acr_alpha[0].upper()
    for idx in range(len(words) - 1, -1, -1):
        # Find earliest word close to right size starting with first_ch
        if words[idx][0].upper() == first_ch and (len(words) - idx) >= len(acr_alpha) - 1:
            candidate = words[idx:]
            if len(candidate) <= len(acr_alpha) + 3:
                return " ".join(candidate)
    return " ".join(words)


def extract_contract_defaults(case_data: Dict[str, Any]) -> Tuple[Dict[str, Any], List[str]]:
    """Extract all required/template output_contract fields from case.json.

    Returns (defaults_map, field_names) so result.json preserves every original
    output_contract field regardless of whether output_contract is written as
    a flat template dict, a {required_fields: [...]} spec, or a JSON Schema.
    """
    defaults: Dict[str, Any] = {}
    field_names: List[str] = []

    def _add(k: str, v: Any) -> None:
        if k not in defaults:
            defaults[k] = v
            field_names.append(k)

    if not isinstance(case_data, dict):
        return defaults, field_names

    if "case_id" in case_data:
        _add("case_id", case_data["case_id"])

    oc = case_data.get("output_contract")
    if isinstance(oc, dict):
        # JSON Schema style: {"properties": {...}, "required": [...]}
        props = oc.get("properties")
        if isinstance(props, dict):
            for k, spec in props.items():
                default_val: Any = None
                if isinstance(spec, dict):
                    if "default" in spec:
                        default_val = spec["default"]
                    else:
                        t = spec.get("type")
                        if t == "array":
                            default_val = []
                        elif t == "object":
                            default_val = {}
                        elif t == "string":
                            default_val = ""
                        elif t == "boolean":
                            default_val = False
                _add(k, default_val)

        # Explicit fields dict or list
        fields = oc.get("fields")
        if isinstance(fields, dict):
            for k, v in fields.items():
                _add(k, v)
        elif isinstance(fields, list):
            for k in fields:
                if isinstance(k, str):
                    _add(k, None)

        for list_key in ("required", "required_fields", "optional_fields"):
            items = oc.get(list_key)
            if isinstance(items, list):
                for k in items:
                    if isinstance(k, str):
                        _add(k, None)

        # Direct template keys in output_contract
        for k, v in oc.items():
            if k not in CONTRACT_SCHEMA_META_KEYS and k not in {"fields"}:
                _add(k, v)
    elif isinstance(oc, list):
        for k in oc:
            if isinstance(k, str):
                _add(k, None)

    return defaults, field_names


def merge_contract_result(
    case_data: Dict[str, Any],
    existing_result: Optional[Dict[str, Any]],
    updates: Dict[str, Any],
    change_record: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Build or update result.json while strictly preserving all output_contract fields and case_id."""
    defaults, contract_fields = extract_contract_defaults(case_data)
    result: Dict[str, Any] = {}

    # Seed from original output_contract defaults first
    for k, v in defaults.items():
        result[k] = v

    # Preserve previously recorded values
    if isinstance(existing_result, dict):
        for k, v in existing_result.items():
            result[k] = v

    # Apply new updates (do not clobber existing non-empty values with None)
    for k, v in updates.items():
        if v is None and k in result and result[k] not in (None, "", [], {}):
            continue
        result[k] = v

    # Ensure core Harbor contract fields always exist
    if "case_id" not in result or not result["case_id"]:
        result["case_id"] = case_data.get("case_id", "standalone_case")
    result.setdefault("status", "partial")
    result.setdefault("sources", [])
    result.setdefault("uncertainty", [])
    result.setdefault("change_records", [])

    # Preserve original output_contract specification metadata for auditability
    if "output_contract" in case_data and "output_contract" not in result:
        result["output_contract"] = case_data["output_contract"]
    if contract_fields:
        result["preserved_contract_fields"] = contract_fields

    if change_record is not None:
        records = list(result.get("change_records") or [])
        records.append(change_record)
        result["change_records"] = records

    return result
