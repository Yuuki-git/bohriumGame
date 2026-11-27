#!/usr/bin/env python3
"""Shared utilities for the Nanopublication Builder Harbor Skill.

Pure Python standard library core with optional runtime probes for PDF/DOCX/OCR.
Zero external RDF library dependencies. Never writes Python bytecode.
"""

from __future__ import annotations

import datetime
import hashlib
import json
import os
import re
import shutil
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

sys.dont_write_bytecode = True

SCRIPT_DIR = Path(__file__).resolve().parent
SKILL_ROOT = SCRIPT_DIR.parent
REFERENCES_DIR = SKILL_ROOT / "references"
SCHEMAS_DIR = SKILL_ROOT / "schemas"
GENERATOR_NAME = "nanopublication-builder-skill"
GENERATOR_VERSION = "1.0.0"
SCHEMA_VERSION = "1.0.0"

NOT_REPORTED = "not_reported"

# Common scientific abbreviations that should not trigger sentence splits
_ABBREV_PATTERN = re.compile(
    r"\b(?:Fig|Figs|Tab|Tabs|Eq|Eqs|Ref|Refs|Sec|Secs|Vol|No|Nos|pp|vs|al|Dr|Prof|Mr|Mrs|Ms|"
    r"approx|ca|cf|etc|e\.g|i\.e|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec|Suppl|Ext)\.$",
    re.IGNORECASE,
)

# Normalize smart quotes/dashes for reliable verbatim grounding
_UNICODE_REPLACEMENTS = str.maketrans(
    {
        "\u2018": "'",
        "\u2019": "'",
        "\u201c": '"',
        "\u201d": '"',
        "\u2013": "-",
        "\u2014": "-",
        "\u2212": "-",
        "\u00a0": " ",
        "\u2009": " ",
        "\u202f": " ",
        "\ufb01": "fi",
        "\ufb02": "fl",
    }
)


def utc_now_iso() -> str:
    """Return deterministic ISO-8601 UTC timestamp."""
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def ensure_dir(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    return path


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def write_text_atomic(path: Path, content: str) -> Path:
    ensure_dir(path.parent)
    fd, tmp_name = tempfile.mkstemp(prefix=".tmp_", suffix=path.suffix, dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(content)
        os.replace(tmp_name, str(path))
    except Exception:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)
        raise
    return path


def write_json_atomic(path: Path, data: Any, indent: int = 2) -> Path:
    serialized = json.dumps(data, ensure_ascii=False, indent=indent) + "\n"
    return write_text_atomic(path, serialized)


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def import_pymupdf() -> Any:
    """Import PyMuPDF via preferred `pymupdf` module with `fitz` fallback."""
    try:
        import pymupdf  # type: ignore

        return pymupdf
    except Exception:
        try:
            import fitz  # type: ignore

            return fitz
        except Exception:
            return None


def probe_environment() -> Dict[str, Any]:
    """Probe available runtime extraction backends without failing."""
    backends: Dict[str, Any] = {
        "python_version": sys.version.split()[0],
        "pymupdf": False,
        "pdfplumber": False,
        "pypdf": False,
        "pdftotext_cli": shutil.which("pdftotext") is not None,
        "pytesseract": False,
        "tesseract_cli": shutil.which("tesseract") is not None,
        "lxml": False,
        "python_docx": False,
    }
    if import_pymupdf() is not None:
        backends["pymupdf"] = True
    for mod_name, key in [
        ("pdfplumber", "pdfplumber"),
        ("pypdf", "pypdf"),
        ("pytesseract", "pytesseract"),
        ("lxml", "lxml"),
        ("docx", "python_docx"),
    ]:
        try:
            __import__(mod_name)
            backends[key] = True
        except Exception:
            backends[key] = False
    return backends


def normalize_whitespace(text: str) -> str:
    """Clean PDF hyphenation artifacts, Unicode spaces, and collapse whitespace."""
    if not text:
        return ""
    cleaned = text.translate(_UNICODE_REPLACEMENTS)
    # Rejoin soft hyphenated line breaks between ASCII letters
    cleaned = re.sub(r"([A-Za-z])-\s*\r?\n\s*([a-z])", r"\1\2", cleaned)
    cleaned = re.sub(r"\r\n|\r", "\n", cleaned)
    cleaned = re.sub(r"[ \t\f\v]+", " ", cleaned)
    cleaned = re.sub(r" *\n *", " ", cleaned)
    return cleaned.strip()


def normalize_for_match(text: str) -> str:
    """Aggressive normalization for verifying verbatim evidence spans against source."""
    s = normalize_whitespace(text).lower()
    # Normalize spaces around punctuation and comparison signs
    s = re.sub(r"\s*([,;:.!?()\[\]%=/<>+-])\s*", r"\1", s)
    s = re.sub(r"\s+", " ", s)
    return s.strip()


def tokenize_words(text: str) -> List[str]:
    """Extract lowercase word tokens supporting Latin, numbers, and CJK characters."""
    s = normalize_whitespace(text).lower()
    return re.findall(r"[a-z0-9]+(?:[-_.][a-z0-9]+)*|[\u4e00-\u9fff]", s)


def split_sentences(text: str) -> List[str]:
    """Split scientific prose into sentences while respecting abbreviations and decimals."""
    cleaned = normalize_whitespace(text)
    if not cleaned:
        return []

    sentences: List[str] = []
    start = 0
    length = len(cleaned)
    i = 0
    while i < length:
        ch = cleaned[i]
        # Chinese sentence terminators
        if ch in "。！？":
            end = i + 1
            while end < length and cleaned[end] in "”’」』)】":
                end += 1
            seg = cleaned[start:end].strip()
            if seg:
                sentences.append(seg)
            start = end
            i = end
            continue

        if ch in ".!?":
            next_idx = i + 1
            # Consume closing quotes/parens/citation brackets attached to sentence end
            while next_idx < length and cleaned[next_idx] in "\"')]}":
                next_idx += 1

            # Check if end of text
            if next_idx >= length:
                seg = cleaned[start:length].strip()
                if seg:
                    sentences.append(seg)
                start = length
                break

            # Must be followed by whitespace to break an English sentence
            if cleaned[next_idx].isspace():
                # Do not split decimals like "3.14" or "p = 0.05"
                if ch == "." and i > 0 and cleaned[i - 1].isdigit():
                    # Look ahead past whitespace: only split if next token starts uppercase or CJK
                    look = next_idx
                    while look < length and cleaned[look].isspace():
                        look += 1
                    if look < length and not (cleaned[look].isupper() or "\u4e00" <= cleaned[look] <= "\u9fff"):
                        i += 1
                        continue

                # Check trailing abbreviation before period
                prefix = cleaned[max(start, i - 20) : i + 1]
                if ch == "." and _ABBREV_PATTERN.search(prefix):
                    i += 1
                    continue

                # Single initial like "J. Smith"
                if ch == "." and i >= 1 and cleaned[i - 1].isupper() and (i == 1 or cleaned[i - 2].isspace()):
                    i += 1
                    continue

                # Check next visible character: uppercase, digit, quote, paren, or CJK
                look = next_idx
                while look < length and cleaned[look].isspace():
                    look += 1
                if look < length and (
                    cleaned[look].isupper()
                    or cleaned[look].isdigit()
                    or cleaned[look] in "\"'([{"
                    or "\u4e00" <= cleaned[look] <= "\u9fff"
                ):
                    seg = cleaned[start:next_idx].strip()
                    if seg:
                        sentences.append(seg)
                    start = look
                    i = look
                    continue
        i += 1

    if start < length:
        tail = cleaned[start:].strip()
        if tail:
            sentences.append(tail)
    return sentences


def extract_numeric_tokens(text: str) -> List[str]:
    """Extract normalized numeric literals (ignoring reference years/bracket citations when obvious)."""
    if not text:
        return []
    cleaned = normalize_whitespace(text)
    # Strip bracketed reference citations like [12], [3, 4], [1-5]
    cleaned_no_cites = re.sub(r"\[\s*\d+(?:\s*[-,–]\s*\d+)*\s*\]", " ", cleaned)
    # Strip figure/table/equation indices like Fig. 2, Table 1, Eq. (3)
    cleaned_no_cites = re.sub(
        r"\b(?:Fig(?:ure)?s?\.?|Table|Tab\.?|Eq(?:uation)?\.?|Section|Sec\.?|Supplementary\s+Fig(?:ure)?\.?)\s*\(?\s*\d+[a-zA-Z]?\s*\)?",
        " ",
        cleaned_no_cites,
        flags=re.IGNORECASE,
    )
    raw = re.findall(
        r"(?<![A-Za-z0-9_])[-+]?\d{1,3}(?:,\d{3})+(?:\.\d+)?%?|(?<![A-Za-z0-9_])[-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?%?",
        cleaned_no_cites,
    )
    out: List[str] = []
    for token in raw:
        # Normalize leading '+' and thousands separators
        norm = token.lstrip("+").replace(",", "")
        # Ignore standalone 4-digit years 1900-2099 when not followed by %
        if re.fullmatch(r"(?:19|20)\d{2}", norm):
            continue
        out.append(norm)
    return out


def load_predicate_vocabulary() -> Dict[str, Any]:
    """Load controlled predicate vocabulary and build fast lookup indices."""
    vocab_path = REFERENCES_DIR / "predicate_vocabulary.json"
    data = read_json(vocab_path)
    by_id: Dict[str, Dict[str, Any]] = {}
    alias_to_id: Dict[str, str] = {}
    for entry in data.get("predicates", []):
        pid = entry["id"]
        by_id[pid] = entry
        alias_to_id[pid.lower()] = pid
        alias_to_id[entry.get("label", pid).lower().replace(" ", "_")] = pid
        for alias in entry.get("aliases", []):
            alias_to_id[alias.lower()] = pid
            alias_to_id[alias.lower().replace("_", " ")] = pid
    data["_by_id"] = by_id
    data["_alias_to_id"] = alias_to_id
    return data


def compute_nanopub_id(
    assertion: Dict[str, Any],
    evidence: Dict[str, Any],
    provenance: Dict[str, Any],
) -> Tuple[str, str]:
    """Compute deterministic Trusty-style SHA-256 Nanopublication URI and full digest."""
    canonical_payload = {
        "assertion": {
            "assertion_text": normalize_whitespace(str(assertion.get("assertion_text", ""))),
            "subject": normalize_whitespace(str(assertion.get("subject", ""))),
            "predicate": normalize_whitespace(str(assertion.get("predicate", ""))),
            "object": normalize_whitespace(str(assertion.get("object", ""))),
            "polarity": str(assertion.get("polarity", "")),
            "conditions_and_scope": normalize_whitespace(str(assertion.get("conditions_and_scope", ""))),
            "quantitative_values": assertion.get("quantitative_values", []),
        },
        "evidence": {
            "doc_id": str(evidence.get("doc_id", "")),
            "section_id": str(evidence.get("section_id", "")),
            "page": evidence.get("page"),
            "paragraph_id": str(evidence.get("paragraph_id", "")),
            "evidence_span": normalize_whitespace(str(evidence.get("evidence_span", ""))),
            "evidence_type": str(evidence.get("evidence_type", "")),
        },
        "provenance": {
            "doc_id": str(provenance.get("doc_id", "")),
            "title": normalize_whitespace(str(provenance.get("title", ""))),
            "authors": provenance.get("authors", NOT_REPORTED),
            "year": provenance.get("year", NOT_REPORTED),
            "identifier": str(provenance.get("identifier", NOT_REPORTED)),
            "version": str(provenance.get("version", NOT_REPORTED)),
            "source_locator": str(provenance.get("source_locator", "")),
        },
    }
    serialized = json.dumps(canonical_payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    digest = sha256_text(serialized)
    return f"urn:nanopub:sha256:{digest[:16]}", digest


def compute_semantic_fingerprint(assertion: Dict[str, Any], doc_id: str = "") -> str:
    """Canonical fingerprint for exact duplicate assertion detection."""
    parts = [
        doc_id.strip().lower(),
        normalize_for_match(str(assertion.get("subject", ""))),
        str(assertion.get("predicate", "")).strip().lower(),
        normalize_for_match(str(assertion.get("object", ""))),
        str(assertion.get("polarity", "")).strip().lower(),
        normalize_for_match(str(assertion.get("conditions_and_scope", ""))),
    ]
    return sha256_text("|".join(parts))[:16]


def jaccard_similarity(tokens_a: Sequence[str], tokens_b: Sequence[str]) -> float:
    set_a = set(tokens_a)
    set_b = set(tokens_b)
    if not set_a and not set_b:
        return 1.0
    if not set_a or not set_b:
        return 0.0
    return len(set_a & set_b) / len(set_a | set_b)


def slugify_id(text: str, max_len: int = 32) -> str:
    s = re.sub(r"[^a-zA-Z0-9]+", "_", text.strip().lower()).strip("_")
    if not s:
        return "untitled"
    return s[:max_len].rstrip("_") or "untitled"


def preserve_output_contract(case_data: Optional[Dict[str, Any]], payload: Dict[str, Any]) -> Dict[str, Any]:
    """Preserve case_id and EVERY original output_contract field from case.json.

    Supports multiple Harbor output_contract patterns:
    1. Dict with literal default/template keys (e.g. {"answer": "", "evidence": []})
    2. Dict with `required_fields` / `fields` list or dict schema
    3. Nested `output_contract` key preserved verbatim for auditability
    """
    result: Dict[str, Any] = {}
    case_data = case_data or {}

    raw_contract = case_data.get("output_contract")
    if isinstance(raw_contract, dict):
        # Copy top-level contract fields if they look like expected result keys
        schema_meta_keys = {
            "required_fields",
            "optional_fields",
            "fields",
            "format",
            "schema",
            "description",
            "type",
            "properties",
            "required",
        }
        for key, val in raw_contract.items():
            if key not in schema_meta_keys:
                result[key] = val

        # Honor explicit `required_fields` or `required` lists
        for list_key in ("required_fields", "required"):
            req_list = raw_contract.get(list_key)
            if isinstance(req_list, list):
                for field_name in req_list:
                    if isinstance(field_name, str) and field_name not in result:
                        result[field_name] = None

        # Honor `fields` / `properties` dict declarations
        for map_key in ("fields", "properties"):
            fmap = raw_contract.get(map_key)
            if isinstance(fmap, dict):
                for field_name, spec in fmap.items():
                    if field_name not in result:
                        if isinstance(spec, dict) and "default" in spec:
                            result[field_name] = spec["default"]
                        elif isinstance(spec, dict) and spec.get("type") == "array":
                            result[field_name] = []
                        elif isinstance(spec, dict) and spec.get("type") == "object":
                            result[field_name] = {}
                        else:
                            result[field_name] = None

        result["output_contract"] = raw_contract

    # Merge payload fields
    for k, v in payload.items():
        result[k] = v

    # Ensure case_id is always preserved from case.json if available
    if case_data.get("case_id"):
        result["case_id"] = case_data["case_id"]
    elif "case_id" not in result:
        result["case_id"] = "unknown_case"

    # Populate common alias keys if required by contract but still None
    alias_fills = {
        "answer": result.get("summary", ""),
        "assertions": result.get("nanopublications", []),
        "claims": result.get("nanopublications", []),
        "evidence": [
            {
                "assertion_id": np_item.get("assertion_id"),
                "nanopub_id": np_item.get("nanopub_id"),
                **(np_item.get("evidence") or {}),
            }
            for np_item in (result.get("nanopublications") or [])
            if isinstance(np_item, dict)
        ],
        "metadata": {
            "case_id": result.get("case_id"),
            "status": result.get("status"),
            "sources_count": len(result.get("sources") or []),
            "nanopublications_count": len(result.get("nanopublications") or []),
        },
    }
    for alias_key, alias_val in alias_fills.items():
        if alias_key in result and (result[alias_key] is None or result[alias_key] == ""):
            result[alias_key] = alias_val

    return result
