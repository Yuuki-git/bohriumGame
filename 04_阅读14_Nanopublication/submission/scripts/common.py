#!/usr/bin/env python3
"""Shared utilities for the Nanopublication Builder Harbor Skill (V2).

Pure Python standard library core with optional runtime probes for PDF/DOCX/OCR.
Zero external RDF library dependencies. Never writes Python bytecode.
"""

from __future__ import annotations

import datetime
import hashlib
import json
import math
import os
import re
import shutil
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple

sys.dont_write_bytecode = True

SCRIPT_DIR = Path(__file__).resolve().parent
SKILL_ROOT = SCRIPT_DIR.parent
REFERENCES_DIR = SKILL_ROOT / "references"
SCHEMAS_DIR = SKILL_ROOT / "schemas"
GENERATOR_NAME = "nanopublication-builder-skill"
GENERATOR_VERSION = "2.0.0"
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

_DOI_CORE_RE = re.compile(r"\b(10\.\d{4,9}/[-._;()/:A-Za-z0-9]+)", re.IGNORECASE)
_CC_URL_RE = re.compile(
    r"creativecommons\.org/licenses/(by(?:-(?:nc|nd|sa)){0,2}|zero)/(\d\.\d)",
    re.IGNORECASE,
)

# Output filename patterns requested explicitly in task.md or case.json
_TASK_OUTPUT_FILE_RE = re.compile(
    r"(?:(?:/app/)?output/|`)([A-Za-z0-9][A-Za-z0-9._\-]{1,80}\.(?:trig|jsonld|jsonl|csv|md|json))(?:`|\b)",
    re.IGNORECASE,
)
_EXCLUDED_MIRROR_NAMES = {
    "result.json",
    "case.json",
    "task.md",
    "prompt.md",
    "instructions.md",
    "manifest.json",
    "corpus-manifest.json",
    "corpus_manifest.json",
    "material.json",
    "primary-material.json",
    "secondary-material.json",
    "source_index.json",
    "source_overview.md",
    "candidate_claims.json",
    "claim_workbench.md",
    "nanopubs_draft.json",
    "skill.md",
    "readme.md",
}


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


def effective_word_count(text: str) -> int:
    """Language-fair word count: Latin words count as 1, CJK characters as 0.5 word equivalents."""
    tokens = tokenize_words(text)
    if not tokens:
        return 0
    cjk_count = sum(1 for t in tokens if len(t) == 1 and "\u4e00" <= t <= "\u9fff")
    latin_count = len(tokens) - cjk_count
    return latin_count + math.ceil(cjk_count / 2.0)


def normalize_identifier_core(ident: str) -> str:
    """Strip common URI/prefix wrappers (doi:, https://doi.org/, pmid:, pmcid:, arxiv:)."""
    s = normalize_whitespace(str(ident or "")).strip()
    s = re.sub(r"^https?://(?:dx\.)?doi\.org/", "", s, flags=re.IGNORECASE)
    s = re.sub(r"^(?:doi|pmid|pmcid|pmc|arxiv)\s*:\s*", "", s, flags=re.IGNORECASE)
    return s.strip().rstrip(".,;)]}").lower()


def extract_doi_uri(ident: str) -> Optional[str]:
    """Return a clean W3C-safe https://doi.org/... IRI if `ident` contains a valid DOI."""
    raw = str(ident or "").strip()
    if not raw or raw == NOT_REPORTED:
        return None
    m = _DOI_CORE_RE.search(raw)
    if not m:
        return None
    doi = m.group(1).rstrip(".,;)]}")
    # Ensure strictly legal IRI characters (no whitespace, quotes, or brackets)
    if re.search(r'[\s<>"\{\}|^`\\]', doi):
        return None
    return f"https://doi.org/{doi}"


def normalize_license_str(raw: str) -> str:
    """Normalize Creative Commons URLs or license text into concise SPDX-like labels."""
    s = normalize_whitespace(str(raw or "")).strip()
    if not s:
        return NOT_REPORTED
    m = _CC_URL_RE.search(s)
    if m:
        code = m.group(1).upper()
        ver = m.group(2)
        if code == "ZERO":
            return f"CC0-{ver}"
        return f"CC-{code}-{ver}"
    return s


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
    """Extract normalized quantitative numeric literals while ignoring citations & hyphenated entity IDs."""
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
    # Strip hyphenated alphanumeric entity identifiers like IL-6, PD-1, COVID-19, SARS-CoV-2, HIF-1alpha, CC-BY-4.0
    cleaned_no_cites = re.sub(
        r"\b[A-Za-z]{1,10}(?:-[A-Za-z]{1,10})*-\d+(?:\.\d+)?[A-Za-z0-9\-]*\b",
        " ",
        cleaned_no_cites,
    )
    # Match signed/unsigned integers, thousands-separated ints, decimals, leading-dot decimals (.001), scientific notation
    raw = re.findall(
        r"(?:(?<=^)|(?<=[\s(\[=<>:,;±^]))[-+]?(?:\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?|\.\d+)(?:[eE][-+]?\d+)?%?"
        r"|(?<![A-Za-z0-9_.\-+])(?:\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)(?:[eE][-+]?\d+)?%?",
        cleaned_no_cites,
    )
    out: List[str] = []
    for token in raw:
        norm = token.strip().lstrip("+").replace(",", "")
        if not norm:
            continue
        # Normalize leading-dot decimals: ".001" -> "0.001", "-.05" -> "-0.05"
        if norm.startswith("."):
            norm = "0" + norm
        elif norm.startswith("-."):
            norm = "-0." + norm[2:]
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
        alias_to_id[pid.lower().replace("_", " ")] = pid
        label = entry.get("label", pid).lower()
        alias_to_id[label] = pid
        alias_to_id[label.replace(" ", "_")] = pid
        for alias in entry.get("aliases", []):
            al = alias.lower().strip()
            alias_to_id[al] = pid
            alias_to_id[al.replace("_", " ")] = pid
            alias_to_id[al.replace(" ", "_")] = pid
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


def discover_requested_output_filenames(
    case_data: Optional[Dict[str, Any]],
    task_text: str = "",
) -> Dict[str, List[str]]:
    """Detect explicit non-default output filenames requested in case.json or task.md.

    Returns mapping from canonical artifact key (`trig`, `jsonld`, `jsonl`, `csv`,
    `markdown_report`, `audit_report`) to list of safe output filenames under /app/output/.
    """
    candidates: List[str] = []
    case_data = case_data or {}

    def _collect_from_obj(obj: Any) -> None:
        if isinstance(obj, str):
            s = obj.strip().strip("`\"'")
            if s.lower().startswith("/app/output/"):
                s = s[len("/app/output/") :]
            elif s.lower().startswith("output/"):
                s = s[len("output/") :]
            if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._\-]{1,80}\.(?:trig|jsonld|jsonl|csv|md|json)", s, re.I):
                candidates.append(s)
        elif isinstance(obj, list):
            for x in obj:
                _collect_from_obj(x)
        elif isinstance(obj, dict):
            for k, v in obj.items():
                if str(k).lower() in (
                    "output_files",
                    "expected_outputs",
                    "deliverables",
                    "files",
                    "artifacts",
                    "trig_path",
                    "jsonld_path",
                    "jsonl_path",
                    "csv_path",
                    "report_path",
                    "audit_report_path",
                    "filename",
                    "path",
                ):
                    _collect_from_obj(v)

    for top_key in ("output_files", "expected_outputs", "deliverables", "output_contract"):
        if top_key in case_data:
            _collect_from_obj(case_data[top_key])

    if task_text:
        for m in _TASK_OUTPUT_FILE_RE.finditer(task_text):
            candidates.append(m.group(1))

    canonical_names = {
        "nanopubs.trig",
        "nanopubs.jsonld",
        "nanopubs.jsonl",
        "nanopubs_table.csv",
        "nanopubs_report.md",
        "audit_report.json",
    }

    mirrored: Dict[str, List[str]] = {}
    seen: Set[str] = set()
    for name in candidates:
        base = Path(name).name
        low = base.lower()
        if low in seen or low in canonical_names or low in _EXCLUDED_MIRROR_NAMES:
            continue
        seen.add(low)
        ext = Path(base).suffix.lower()
        if ext == ".trig":
            mirrored.setdefault("trig", []).append(base)
        elif ext == ".jsonld":
            mirrored.setdefault("jsonld", []).append(base)
        elif ext == ".jsonl":
            mirrored.setdefault("jsonl", []).append(base)
        elif ext == ".csv":
            mirrored.setdefault("csv", []).append(base)
        elif ext == ".md":
            mirrored.setdefault("markdown_report", []).append(base)
        elif ext == ".json":
            if any(k in low for k in ("audit", "check", "valid", "verify")):
                mirrored.setdefault("audit_report", []).append(base)
            elif any(k in low for k in ("jsonld", "ld", "graph")):
                mirrored.setdefault("jsonld", []).append(base)
    return mirrored


def _extract_contract_specs(raw_contract: Any) -> Tuple[Dict[str, Any], Dict[str, Dict[str, Any]]]:
    """Parse any Harbor output_contract shape into (template_defaults, field_specs)."""
    defaults: Dict[str, Any] = {}
    specs: Dict[str, Dict[str, Any]] = {}
    if not isinstance(raw_contract, dict):
        return defaults, specs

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
        "additionalProperties",
        "$schema",
        "$id",
        "title",
    }

    # 1. Flat template keys on output_contract itself
    for key, val in raw_contract.items():
        if key not in schema_meta_keys:
            defaults[key] = val
            specs.setdefault(key, {})

    def _register_schema_dict(schema_obj: Dict[str, Any]) -> None:
        for list_key in ("required_fields", "required", "optional_fields"):
            req_list = schema_obj.get(list_key)
            if isinstance(req_list, list):
                for item in req_list:
                    if isinstance(item, str):
                        specs.setdefault(item, {})
                        defaults.setdefault(item, None)
                    elif isinstance(item, dict) and isinstance(item.get("name"), str):
                        fname = item["name"]
                        specs[fname] = dict(item)
                        defaults.setdefault(fname, item.get("default"))

        for map_key in ("fields", "properties"):
            fmap = schema_obj.get(map_key)
            if isinstance(fmap, dict):
                for fname, spec in fmap.items():
                    spec_dict = dict(spec) if isinstance(spec, dict) else {"type": str(spec)}
                    specs[fname] = spec_dict
                    if fname not in defaults:
                        defaults[fname] = spec_dict.get("default")
            elif isinstance(fmap, list):
                for item in fmap:
                    if isinstance(item, str):
                        specs.setdefault(item, {})
                        defaults.setdefault(item, None)
                    elif isinstance(item, dict) and isinstance(item.get("name"), str):
                        fname = item["name"]
                        specs[fname] = dict(item)
                        defaults.setdefault(fname, item.get("default"))

    _register_schema_dict(raw_contract)
    if isinstance(raw_contract.get("schema"), dict):
        _register_schema_dict(raw_contract["schema"])

    return defaults, specs


def preserve_output_contract(
    case_data: Optional[Dict[str, Any]],
    payload: Dict[str, Any],
    contract_values: Optional[Dict[str, Any]] = None,
    task_text: str = "",
) -> Dict[str, Any]:
    """Preserve case_id and auto-populate EVERY original output_contract field without nulls or bloat.

    Supports all Harbor output_contract patterns:
    1. Flat dict with literal defaults/template keys (e.g. {"answer": "", "custom_tag": "v1"})
    2. `required_fields` / `required` lists (strings or {name, type} dicts)
    3. JSON Schema `properties` / `fields` or nested `schema.properties`
    4. Explicit caller-supplied `contract_values` (--contract-values JSON)
    5. Automatic type-aware semantic mapping across Nanopublication result concepts
    """
    result: Dict[str, Any] = {}
    case_data = case_data or {}
    contract_values = contract_values or {}

    raw_contract = case_data.get("output_contract")
    contract_defaults, contract_specs = _extract_contract_specs(raw_contract)
    if isinstance(raw_contract, dict):
        for k, v in contract_defaults.items():
            result[k] = v
        result["output_contract"] = raw_contract

    # Merge core payload fields
    for k, v in payload.items():
        result[k] = v

    # Ensure case_id is always preserved from case.json if available
    if case_data.get("case_id"):
        result["case_id"] = case_data["case_id"]
    elif "case_id" not in result:
        result["case_id"] = "unknown_case"

    # Apply explicit --contract-values overrides (respecting user/agent custom contract answers)
    for k, v in contract_values.items():
        if v is not None:
            result[k] = v

    # Build clean, compact derived views for semantic auto-mapping (zero raw-text bloat!)
    nanopubs: List[Dict[str, Any]] = [
        x for x in (result.get("nanopublications") or []) if isinstance(x, dict)
    ]
    sources: List[Dict[str, Any]] = [
        x for x in (result.get("sources") or []) if isinstance(x, dict)
    ]
    artifacts: Dict[str, Any] = dict(result.get("artifacts") or {})
    audit_summary: Dict[str, Any] = dict(result.get("audit_summary") or {})
    change_records: List[Dict[str, Any]] = list(result.get("change_records") or [])
    uncertainty: List[Dict[str, Any]] = list(result.get("uncertainty") or [])
    summary_str = str(result.get("summary") or result.get("status_reason") or "")
    status_str = str(result.get("status") or "partial")

    compact_assertions = [
        {
            "assertion_id": np_item.get("assertion_id"),
            "nanopub_id": np_item.get("nanopub_id"),
            **(np_item.get("assertion") or {}),
            "doc_id": (np_item.get("evidence") or {}).get("doc_id"),
            "paragraph_id": (np_item.get("evidence") or {}).get("paragraph_id"),
            "page": (np_item.get("evidence") or {}).get("page"),
        }
        for np_item in nanopubs
    ]
    evidence_bindings = [
        {
            "assertion_id": np_item.get("assertion_id"),
            "nanopub_id": np_item.get("nanopub_id"),
            **(np_item.get("evidence") or {}),
        }
        for np_item in nanopubs
    ]
    provenance_by_doc = {
        str(src.get("doc_id") or f"doc{i:02d}"): src for i, src in enumerate(sources, start=1)
    }
    dedup_log: List[Dict[str, Any]] = [
        ch
        for ch in change_records
        if isinstance(ch, dict) and "dedup" in str(ch.get("action") or "").lower()
    ]
    for np_item in nanopubs:
        if np_item.get("merge_history"):
            dedup_log.append(
                {
                    "kept_assertion_id": np_item.get("assertion_id"),
                    "nanopub_id": np_item.get("nanopub_id"),
                    "merged_from": list(np_item.get("merge_history") or []),
                }
            )
    deliverables_list = [
        v for k, v in artifacts.items() if isinstance(v, str) and v
    ]
    if isinstance(artifacts.get("mirrored_outputs"), list):
        deliverables_list.extend(str(x) for x in artifacts["mirrored_outputs"] if x)

    stats_obj = {
        "case_id": result.get("case_id"),
        "status": status_str,
        "sources_count": len(sources),
        "nanopublications_count": len(nanopubs),
        "error_count": audit_summary.get("error_count", 0),
        "warning_count": audit_summary.get("warning_count", 0),
        "grounded_ratio": audit_summary.get("grounded_ratio", 1.0 if nanopubs else 0.0),
        "atomic_ratio": audit_summary.get("atomic_ratio", 1.0 if nanopubs else 0.0),
    }

    def _semantic_value(field_key: str, expected_type: Optional[str]) -> Any:
        kl = field_key.strip().lower()
        if kl in ("nanopublications", "nanopubs", "knowledge_units", "records"):
            return nanopubs
        if kl in ("assertions", "claims", "atomic_claims", "atomic_assertions", "extracted_claims", "statements"):
            return compact_assertions
        if kl in ("evidence_bindings", "evidence", "evidences", "grounding", "evidence_links", "citations", "evidence_spans"):
            return evidence_bindings
        if kl in ("provenance", "provenance_registry", "bibliography", "document_metadata", "source_metadata"):
            return provenance_by_doc if expected_type == "object" else sources
        if kl in ("sources", "documents", "inputs", "source_documents"):
            return sources
        if kl in ("trig_path", "rdf_trig", "trig_file", "trig"):
            return artifacts.get("trig", "nanopubs.trig")
        if kl in ("jsonld_path", "json_ld_path", "jsonld_file", "jsonld"):
            return artifacts.get("jsonld", "nanopubs.jsonld")
        if kl in ("jsonl_path", "jsonl_file", "jsonl"):
            return artifacts.get("jsonl", "nanopubs.jsonl")
        if kl in ("csv_path", "table_path", "csv_file", "csv"):
            return artifacts.get("csv", "nanopubs_table.csv")
        if kl in ("report_path", "markdown_report", "md_path", "report"):
            return artifacts.get("markdown_report", "nanopubs_report.md")
        if kl in ("audit_report_path", "audit_path"):
            return artifacts.get("audit_report", "audit_report.json")
        if kl in ("audit_summary", "audit", "validation", "quality_report", "verification", "audit_metrics"):
            return audit_summary or {"passed": status_str == "completed", "total_nanopubs": len(nanopubs), "error_count": 0}
        if kl in ("dedup_log", "deduplication", "deduplication_log", "merge_log", "merge_history"):
            return dedup_log
        if kl in ("summary", "answer", "conclusion", "response", "overview", "result_summary", "executive_summary"):
            return summary_str
        if kl in ("deliverables", "artifacts", "output_files", "files", "outputs"):
            return deliverables_list if expected_type == "array" else artifacts
        if kl in ("uncertainty", "uncertainties", "limitations", "warnings", "caveats", "gaps", "issues"):
            return uncertainty
        if kl in ("change_records", "changes", "revisions", "changelog", "audit_trail"):
            return change_records
        if kl in ("metadata", "meta", "stats", "metrics", "counts", "statistics"):
            return stats_obj
        if kl in ("status", "state", "outcome"):
            return status_str
        if kl in ("status_reason", "reason", "message"):
            return str(result.get("status_reason") or summary_str)
        if kl in ("case_id", "id"):
            return result.get("case_id")

        # Substring heuristics for Harbor custom field names
        if "trig" in kl and "path" in kl:
            return artifacts.get("trig", "nanopubs.trig")
        if ("jsonld" in kl or "json_ld" in kl) and "path" in kl:
            return artifacts.get("jsonld", "nanopubs.jsonld")
        if "dedup" in kl or "merge" in kl:
            return dedup_log
        if "evidence" in kl:
            return evidence_bindings
        if "provenance" in kl:
            return provenance_by_doc if expected_type == "object" else sources
        if "claim" in kl or "assertion" in kl:
            return compact_assertions
        if "nanopub" in kl:
            return nanopubs
        if "audit" in kl or "valid" in kl:
            return audit_summary or stats_obj
        if "deliverable" in kl or "artifact" in kl or "file" in kl:
            return deliverables_list if expected_type == "array" else artifacts
        if "uncertain" in kl or "limit" in kl:
            return uncertainty
        if "change" in kl or "revision" in kl:
            return change_records
        if "count" in kl or "total" in kl:
            return len(nanopubs) if expected_type in ("integer", "number", None) else str(len(nanopubs))
        if "summary" in kl or "answer" in kl or "report" in kl:
            return summary_str

        # Type-aware non-null fallback so NO declared contract field is ever left null
        if expected_type == "array":
            return []
        if expected_type == "object":
            return {}
        if expected_type == "boolean":
            return bool(audit_summary.get("passed", status_str == "completed"))
        if expected_type in ("integer", "number"):
            return 0
        return summary_str or "not_reported"

    # Fill every declared contract field that is still None or empty string
    for field_key, spec in contract_specs.items():
        if field_key in contract_values and contract_values[field_key] is not None:
            continue
        cur_val = result.get(field_key)
        expected_type = spec.get("type") if isinstance(spec, dict) else None
        if isinstance(expected_type, list):
            expected_type = next((t for t in expected_type if t != "null"), None)
        if cur_val is None or cur_val == "":
            result[field_key] = _semantic_value(field_key, expected_type)

    return result
