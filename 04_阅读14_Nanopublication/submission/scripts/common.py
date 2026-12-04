#!/usr/bin/env python3
"""Shared utilities for the Nanopublication Builder Harbor Skill (V2).

Pure Python standard library core with optional runtime probes for PDF/DOCX/OCR.
Zero external RDF library dependencies. Never writes Python bytecode.
"""

from __future__ import annotations

import copy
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


_SUPERSCRIPT_TRANS = str.maketrans(
    {
        "\u2070": "0",
        "\u00b9": "1",
        "\u00b2": "2",
        "\u00b3": "3",
        "\u2074": "4",
        "\u2075": "5",
        "\u2076": "6",
        "\u2077": "7",
        "\u2078": "8",
        "\u2079": "9",
        "\u207a": "+",
        "\u207b": "-",
    }
)
_SCI_MANTISSA_RE = re.compile(
    r"(?<![A-Za-z0-9_.])([-+]?(?:\d+(?:\.\d+)?|\.\d+))\s*(?:\u00d7|\u00b7|\u22c5|\*|[xX])\s*10"
    r"(?:\s*\^\s*\{\s*([-+]?\d+)\s*\}|\s*\^\s*([-+]?\d+)|([\u207a\u207b]?[\u2070\u00b9\u00b2\u00b3\u2074-\u2079]+))"
)
_SCI_BASE10_RE = re.compile(
    r"(?<![A-Za-z0-9_.])10"
    r"(?:\s*\^\s*\{\s*([-+]?\d+)\s*\}|\s*\^\s*([-+]?\d+)|([\u207a\u207b]?[\u2070\u00b9\u00b2\u00b3\u2074-\u2079]+))"
)


def normalize_scientific_notation(text: str) -> str:
    """Normalize scientific notation variants (1.5 × 10^-3, 1.5×10⁻³, 10^{-4}, 10⁻⁴) to e-notation."""
    if not text:
        return ""
    s = text.translate(_UNICODE_REPLACEMENTS)

    def _repl_mantissa(m: re.Match[str]) -> str:
        mant = m.group(1)
        exp_raw = m.group(2) or m.group(3) or (m.group(4).translate(_SUPERSCRIPT_TRANS) if m.group(4) else "0")
        exp_clean = exp_raw.lstrip("+")
        return f"{mant}e{exp_clean}"

    def _repl_base10(m: re.Match[str]) -> str:
        exp_raw = m.group(1) or m.group(2) or (m.group(3).translate(_SUPERSCRIPT_TRANS) if m.group(3) else "0")
        exp_clean = exp_raw.lstrip("+")
        return f"1e{exp_clean}"

    s = _SCI_MANTISSA_RE.sub(_repl_mantissa, s)
    s = _SCI_BASE10_RE.sub(_repl_base10, s)
    return s


def extract_numeric_tokens(text: str) -> List[str]:
    """Extract normalized quantitative numeric literals while ignoring citations, ordinals, and entity IDs."""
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
    # Exclude non-quantitative dimensional (2D, 3D) and ordinal (1st, 2nd, 3rd, 4th) tokens
    cleaned_no_cites = re.sub(r"\b\d+[Dd]\b", " ", cleaned_no_cites)
    cleaned_no_cites = re.sub(r"\b\d+(?:st|nd|rd|th)\b", " ", cleaned_no_cites, flags=re.IGNORECASE)
    # Normalize scientific notation (1.5 × 10^-3 -> 1.5e-3, 10⁻⁴ -> 1e-4) before range splitting
    cleaned_no_cites = normalize_scientific_notation(cleaned_no_cites)
    # Split numeric range hyphens (e.g. 10-20%, 6.1-10.7, 10 - 20%, -10--5%) without breaking signed numbers or IDs
    cleaned_no_cites = re.sub(
        r"(?<![A-Za-z0-9_])(\d+(?:,\d{3})*(?:\.\d+)?(?:[eE][-+]?\d+)?%?)(?:-(?!\s)|\s+-\s+)(?=[-+]?(?:\d|\.\d))",
        r"\1 ",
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
        # Normalize scientific exponent casing/plus sign: 1.5E-3 -> 1.5e-3, 1e+4 -> 1e4
        norm = re.sub(r"[eE]\+?", lambda m: "e", norm)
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


# Exact canonical key whitelist for root-level mirroring of known payload concepts.
# Arbitrary/custom contract fields are NEVER guessed via substring heuristics or silently fabricated.
_EXACT_SEMANTIC_KEY_MAP: Dict[str, str] = {
    "case_id": "case_id",
    "status": "status",
    "case_status": "case_status",
    "parse_status": "parse_status",
    "status_reason": "status_reason",
    "summary": "summary",
    "answer": "summary",
    "conclusion": "summary",
    "overview": "summary",
    "result_summary": "summary",
    "executive_summary": "summary",
    "nanopublications": "nanopublications",
    "nanopubs": "nanopublications",
    "knowledge_units": "nanopublications",
    "assertions": "compact_assertions",
    "claims": "compact_assertions",
    "atomic_claims": "compact_assertions",
    "atomic_assertions": "compact_assertions",
    "extracted_claims": "compact_assertions",
    "statements": "compact_assertions",
    "evidence_bindings": "evidence_bindings",
    "evidence": "evidence_bindings",
    "evidences": "evidence_bindings",
    "evidence_links": "evidence_bindings",
    "evidence_spans": "evidence_bindings",
    "provenance": "provenance",
    "provenance_registry": "provenance_by_doc",
    "bibliography": "sources",
    "document_metadata": "sources",
    "source_metadata": "sources",
    "sources": "sources",
    "documents": "sources",
    "source_documents": "sources",
    "document_structure": "document_structure",
    "artifacts": "artifacts",
    "deliverables": "deliverables",
    "output_files": "deliverables",
    "trig_path": "trig_path",
    "rdf_trig": "trig_path",
    "trig_file": "trig_path",
    "jsonld_path": "jsonld_path",
    "json_ld_path": "jsonld_path",
    "jsonld_file": "jsonld_path",
    "jsonl_path": "jsonl_path",
    "jsonl_file": "jsonl_path",
    "csv_path": "csv_path",
    "table_path": "csv_path",
    "csv_file": "csv_path",
    "report_path": "report_path",
    "markdown_report": "report_path",
    "md_path": "report_path",
    "audit_report_path": "audit_report_path",
    "audit_path": "audit_report_path",
    "audit_summary": "audit_summary",
    "audit_metrics": "audit_summary",
    "verification": "verification",
    "dedup_log": "dedup_log",
    "deduplication_log": "dedup_log",
    "merge_log": "dedup_log",
    "merge_history": "dedup_log",
    "uncertainty": "uncertainty",
    "uncertainties": "uncertainty",
    "limitations": "uncertainty",
    "missing_information": "missing_information",
    "change_records": "change_records",
    "changelog": "change_records",
    "audit_trail": "change_records",
    "stats": "stats",
    "metrics": "stats",
    "statistics": "stats",
}

_BARE_SCHEMA_TYPE_TOKENS = {
    "string",
    "str",
    "number",
    "float",
    "integer",
    "int",
    "boolean",
    "bool",
    "array",
    "list",
    "object",
    "dict",
    "null",
    "any",
}

_STRICT_SENTINEL_EXACT_RE = re.compile(
    r"^(?:tbd|todo|fixme|placeholder|unfilled|xxx|\?{2,}|\.{3,})$",
    re.IGNORECASE,
)
_STRICT_SENTINEL_PREFIX_RE = re.compile(
    r"^(?:todo|tbd|fixme)\s*[:：\-].*$",
    re.IGNORECASE,
)
_STRICT_ANGLE_PLACEHOLDER_RE = re.compile(
    r"^<[A-Za-z_\u4e00-\u9fff][A-Za-z0-9_\-\s/|:.\u4e00-\u9fff]{0,79}>$"
)
_STRICT_MUSTACHE_RE = re.compile(r"\{\{[^{}]{1,80}\}\}")
_STRICT_PIPE_CHOICE_RE = re.compile(
    r"^[A-Za-z0-9_\-\u4e00-\u9fff]+(?:\s*\|\s*[A-Za-z0-9_\-\u4e00-\u9fff]+)+$"
)
_STRICT_ZH_PROMPT_RE = re.compile(
    r"^(?:[\[【(（]?\s*(?:请填写|待填写|待补充|待完善|待生成|待确认|请补充|请输入|请在此(?:填写|输入|补充)|此处填写|占位符|待定)"
    r"|[\[【(（]\s*(?:待填|待补|必填|填写处)\s*[\]】)）])"
)

_TEMPLATE_EN_DESC_RE = re.compile(
    r"^(?:(?:brief|short|concise|detailed|final|overall|structured)\s+(?:summary|description|explanation|answer|verdict|analysis|report|list|overview)\b"
    r"|(?:list|array|map|dict(?:ionary)?|summary|description|explanation|path|url|name|number|count)\s+of\b"
    r"|object\s+containing\b"
    r"|(?:enter|provide|write|fill(?:\s+in)?|insert|specify|describe|summarize|explain)\s+(?:a|an|the|your|any|concise|brief|short|detailed|verified)\b"
    r"|one\s+of\s*:|e\.g\.,?\s+|example\s*:|format\s*:|iso[- ]?8601|yyyy[-/]mm[-/]dd)",
    re.IGNORECASE,
)
_TEMPLATE_EN_HINT_RE = re.compile(
    r"(?:\((?:required|optional)\)|\[(?:required|optional)\]|to\s+be\s+filled|replace\s+with|insert\s+here|your\s+answer\s+here)",
    re.IGNORECASE,
)
_TEMPLATE_ZH_DESC_RE = re.compile(
    r"^(?:简要|简述|详细|总结|说明|描述|列出|填写|给出|提供|本任务|最终|核心|主要).{0,50}(?:说明|总结|摘要|结论|答案|列表|路径|结果|内容|判断|分析|依据|理由|信息|字段)$"
)
_TEMPLATE_ZH_HINT_RE = re.compile(
    r"(?:(?:请|待)(?:填写|补充|输入|提供|给出|完善|说明)|示例\s*[:：]|格式\s*[:：]|[（(]必填[）)])"
)


def _is_strict_placeholder_value(val: Any) -> bool:
    """Tier-1 strict sentinel detector (safe on real Chinese/English prose — zero false positives)."""
    if val is None:
        return True
    if isinstance(val, str):
        s = val.strip()
        if not s:
            return True
        if s.lower() in _BARE_SCHEMA_TYPE_TOKENS:
            return True
        if _STRICT_SENTINEL_EXACT_RE.fullmatch(s) or _STRICT_SENTINEL_PREFIX_RE.match(s):
            return True
        if _STRICT_ANGLE_PLACEHOLDER_RE.fullmatch(s) and not re.match(r"^<(?:https?://|urn:)", s, re.IGNORECASE):
            return True
        if _STRICT_MUSTACHE_RE.search(s):
            return True
        if _STRICT_PIPE_CHOICE_RE.fullmatch(s):
            return True
        if _STRICT_ZH_PROMPT_RE.match(s):
            return True
        return False
    if isinstance(val, list):
        return len(val) > 0 and all(_is_strict_placeholder_value(item) for item in val)
    if isinstance(val, dict):
        return len(val) > 0 and all(_is_strict_placeholder_value(v) for v in val.values())
    return False


def _is_placeholder_value(val: Any) -> bool:
    """Tier-2 template placeholder detector (used ONLY on case.json output_contract defaults)."""
    if _is_strict_placeholder_value(val):
        return True
    if isinstance(val, str):
        s = val.strip()
        if _TEMPLATE_EN_DESC_RE.match(s) or _TEMPLATE_EN_HINT_RE.search(s):
            return True
        if _TEMPLATE_ZH_DESC_RE.match(s) or _TEMPLATE_ZH_HINT_RE.search(s):
            return True
        return False
    if isinstance(val, list):
        return len(val) > 0 and all(_is_placeholder_value(item) for item in val)
    if isinstance(val, dict):
        return len(val) > 0 and all(_is_placeholder_value(v) for v in val.values())
    return False


def _extract_contract_specs(raw_contract: Any) -> Tuple[Dict[str, Any], Dict[str, Dict[str, Any]]]:
    """Parse all three Harbor output_contract shapes (dict template, list, JSON Schema properties)."""
    defaults: Dict[str, Any] = {}
    specs: Dict[str, Dict[str, Any]] = {}

    # Format 1: list of required field names (or {name, ...} objects)
    if isinstance(raw_contract, list):
        for item in raw_contract:
            if isinstance(item, str) and item.strip():
                fname = item.strip()
                specs.setdefault(fname, {"_optional": False})
                defaults.setdefault(fname, None)
            elif isinstance(item, dict) and isinstance(item.get("name"), str) and item["name"].strip():
                fname = item["name"].strip()
                sd = dict(item)
                sd.setdefault("_optional", False)
                specs[fname] = sd
                defaults.setdefault(fname, item.get("const", item.get("default")))
        return defaults, specs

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

    # Format 2: flat template dict keys on output_contract itself
    for key, val in raw_contract.items():
        if key not in schema_meta_keys:
            defaults[key] = copy.deepcopy(val)
            specs.setdefault(key, {"_optional": False})

    # Format 3: JSON Schema properties / required / required_fields / fields
    def _register_schema_dict(schema_obj: Dict[str, Any]) -> None:
        explicit_required: Set[str] = set()
        for list_key in ("required_fields", "required"):
            req_list = schema_obj.get(list_key)
            if isinstance(req_list, list):
                for item in req_list:
                    if isinstance(item, str) and item.strip():
                        fname = item.strip()
                        explicit_required.add(fname)
                        sd = specs.setdefault(fname, {})
                        sd["_optional"] = False
                        defaults.setdefault(fname, None)
                    elif isinstance(item, dict) and isinstance(item.get("name"), str) and item["name"].strip():
                        fname = item["name"].strip()
                        explicit_required.add(fname)
                        sd = dict(item)
                        sd["_optional"] = False
                        specs[fname] = sd
                        defaults.setdefault(fname, item.get("const", item.get("default")))

        opt_list = schema_obj.get("optional_fields")
        if isinstance(opt_list, list):
            for item in opt_list:
                if isinstance(item, str) and item.strip():
                    fname = item.strip()
                    if fname not in specs:
                        specs[fname] = {"_optional": True}
                        defaults.setdefault(fname, None)
                elif isinstance(item, dict) and isinstance(item.get("name"), str) and item["name"].strip():
                    fname = item["name"].strip()
                    if fname not in specs:
                        sd = dict(item)
                        sd["_optional"] = True
                        specs[fname] = sd
                        defaults.setdefault(fname, item.get("const", item.get("default")))

        for map_key in ("fields", "properties"):
            fmap = schema_obj.get(map_key)
            if isinstance(fmap, dict):
                for fname, spec in fmap.items():
                    spec_dict = dict(spec) if isinstance(spec, dict) else {"type": str(spec)}
                    if explicit_required:
                        spec_dict["_optional"] = fname not in explicit_required and fname not in defaults
                    else:
                        spec_dict["_optional"] = False
                    specs[fname] = spec_dict
                    if fname not in defaults:
                        if "const" in spec_dict:
                            defaults[fname] = copy.deepcopy(spec_dict["const"])
                        else:
                            defaults[fname] = copy.deepcopy(spec_dict.get("default"))
            elif isinstance(fmap, list):
                for item in fmap:
                    if isinstance(item, str) and item.strip():
                        fname = item.strip()
                        sd = specs.setdefault(fname, {})
                        sd["_optional"] = bool(explicit_required) and fname not in explicit_required
                        defaults.setdefault(fname, None)
                    elif isinstance(item, dict) and isinstance(item.get("name"), str) and item["name"].strip():
                        fname = item["name"].strip()
                        sd = dict(item)
                        sd["_optional"] = bool(explicit_required) and fname not in explicit_required
                        specs[fname] = sd
                        defaults.setdefault(fname, item.get("const", item.get("default")))

    _register_schema_dict(raw_contract)
    if isinstance(raw_contract.get("schema"), dict):
        _register_schema_dict(raw_contract["schema"])

    return defaults, specs


def find_contract_placeholder_leaks(
    payload: Dict[str, Any],
    output_contract: Any,
) -> List[Dict[str, Any]]:
    """Detect missing required output_contract fields or leaked placeholder values.

    Flags a contract key ONLY when:
    1. The required key is missing from `payload`, OR
    2. Its value in `payload` still equals the template default from `output_contract`
       and that template default satisfies `_is_placeholder_value`, OR
    3. Its value in `payload` satisfies `_is_strict_placeholder_value`
       (recursing into declared nested dict/list template structures where applicable).

    Real Chinese or English prose supplied via `--contract-values` produces 0 false positives.
    """
    if not output_contract or not isinstance(output_contract, (dict, list)):
        return []
    if not isinstance(payload, dict):
        return [{"field": "$root", "reason": "missing", "value_preview": None}]

    contract_defaults, contract_specs = _extract_contract_specs(output_contract)
    leaks: List[Dict[str, Any]] = []

    for key, spec in contract_specs.items():
        is_optional = bool(spec.get("_optional", False)) if isinstance(spec, dict) else False
        if key not in payload:
            if not is_optional:
                leaks.append({"field": key, "reason": "missing", "value_preview": None})
            continue

        actual = payload[key]
        tmpl = contract_defaults.get(key)

        # Nested dict template or nested JSON Schema properties
        has_nested_dict_template = isinstance(tmpl, dict) and len(tmpl) > 0
        has_nested_schema_props = isinstance(spec, dict) and isinstance(spec.get("properties"), dict)
        if has_nested_dict_template or has_nested_schema_props:
            if not isinstance(actual, dict):
                if tmpl is not None and actual == tmpl and _is_placeholder_value(tmpl):
                    leaks.append(
                        {"field": key, "reason": "unchanged_template_placeholder", "value_preview": str(actual)[:80]}
                    )
                elif _is_strict_placeholder_value(actual):
                    leaks.append(
                        {"field": key, "reason": "strict_placeholder_value", "value_preview": str(actual)[:80]}
                    )
            else:
                sub_contract = tmpl if has_nested_dict_template else spec
                for sub_lk in find_contract_placeholder_leaks(actual, sub_contract):
                    leaks.append(
                        {
                            "field": f"{key}.{sub_lk['field']}",
                            "reason": sub_lk["reason"],
                            "value_preview": sub_lk["value_preview"],
                        }
                    )
            continue

        # Nested list-of-dict template (e.g., [{"metric": "string", "value": "TBD"}])
        if isinstance(tmpl, list) and len(tmpl) == 1 and isinstance(tmpl[0], dict) and isinstance(actual, list):
            if actual == tmpl and _is_placeholder_value(tmpl):
                leaks.append(
                    {"field": key, "reason": "unchanged_template_placeholder", "value_preview": str(actual)[:80]}
                )
            else:
                for idx_el, elem in enumerate(actual):
                    if isinstance(elem, dict):
                        for sub_lk in find_contract_placeholder_leaks(elem, tmpl[0]):
                            leaks.append(
                                {
                                    "field": f"{key}[{idx_el}].{sub_lk['field']}",
                                    "reason": sub_lk["reason"],
                                    "value_preview": sub_lk["value_preview"],
                                }
                            )
            continue

        # Standard field check
        if tmpl is not None and actual == tmpl and _is_placeholder_value(tmpl):
            leaks.append(
                {"field": key, "reason": "unchanged_template_placeholder", "value_preview": str(actual)[:80]}
            )
        elif _is_strict_placeholder_value(actual):
            leaks.append(
                {"field": key, "reason": "strict_placeholder_value", "value_preview": str(actual)[:80]}
            )

    return leaks


def preserve_output_contract(
    case_data: Optional[Dict[str, Any]],
    payload: Dict[str, Any],
    contract_values: Optional[Dict[str, Any]] = None,
    task_text: str = "",
) -> Dict[str, Any]:
    """Preserve case_id, literal contract tokens, explicit contract_values, and exact canonical payload mirrors.

    Supports all three Harbor output_contract formats cleanly:
    1. Flat template dict (key -> literal token or template placeholder)
    2. List of required field names (e.g. ["summary", "nanopublications", "custom_answer"])
    3. JSON Schema properties object ({"type": "object", "properties": {...}} or {"properties": {...}})

    Never uses substring heuristics and never fabricates arbitrary custom fields.
    """
    result: Dict[str, Any] = {}
    case_data = case_data or {}
    contract_values = contract_values or {}

    raw_contract = case_data.get("output_contract")
    contract_defaults, contract_specs = _extract_contract_specs(raw_contract)

    # Copy non-None template defaults (strictly preserving literal tokens like "preserve-me-exact")
    for k, v in contract_defaults.items():
        if v is not None:
            result[k] = copy.deepcopy(v)
    if isinstance(raw_contract, (dict, list)):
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

    # Build clean, compact derived views for exact canonical whitelist mirroring (zero raw-text bloat!)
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
    missing_information: List[Dict[str, Any]] = list(result.get("missing_information") or [])
    document_structure: List[Dict[str, Any]] = list(result.get("document_structure") or [])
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
        v for _, v in artifacts.items() if isinstance(v, str) and v
    ]
    if isinstance(artifacts.get("mirrored_outputs"), list):
        deliverables_list.extend(str(x) for x in artifacts["mirrored_outputs"] if x)

    stats_obj = {
        "case_id": result.get("case_id"),
        "status": status_str,
        "case_status": result.get("case_status", status_str),
        "parse_status": result.get("parse_status"),
        "sources_count": len(sources),
        "nanopublications_count": len(nanopubs),
        "error_count": audit_summary.get("error_count", 0),
        "warning_count": audit_summary.get("warning_count", 0),
        "grounded_ratio": audit_summary.get("grounded_ratio", 1.0 if nanopubs else 0.0),
        "atomic_ratio": audit_summary.get("atomic_ratio", 1.0 if nanopubs else 0.0),
    }

    def _resolve_exact_canonical(selector: str, expected_type: Optional[str]) -> Any:
        if selector == "case_id":
            return result.get("case_id")
        if selector == "status":
            return status_str
        if selector == "case_status":
            return result.get("case_status", status_str)
        if selector == "parse_status":
            return result.get("parse_status")
        if selector == "status_reason":
            return str(result.get("status_reason") or summary_str)
        if selector == "summary":
            return summary_str
        if selector == "nanopublications":
            return nanopubs
        if selector == "compact_assertions":
            return compact_assertions
        if selector == "evidence_bindings":
            return evidence_bindings
        if selector == "provenance":
            return provenance_by_doc if expected_type == "object" else sources
        if selector == "provenance_by_doc":
            return provenance_by_doc
        if selector == "sources":
            return sources
        if selector == "document_structure":
            return document_structure if "document_structure" in result else None
        if selector == "artifacts":
            return artifacts
        if selector == "deliverables":
            return deliverables_list if expected_type == "array" else artifacts
        if selector == "trig_path":
            return artifacts.get("trig", "nanopubs.trig")
        if selector == "jsonld_path":
            return artifacts.get("jsonld", "nanopubs.jsonld")
        if selector == "jsonl_path":
            return artifacts.get("jsonl", "nanopubs.jsonl")
        if selector == "csv_path":
            return artifacts.get("csv", "nanopubs_table.csv")
        if selector == "report_path":
            return artifacts.get("markdown_report", "nanopubs_report.md")
        if selector == "audit_report_path":
            return artifacts.get("audit_report", "audit_report.json")
        if selector == "audit_summary":
            return audit_summary if audit_summary else None
        if selector == "verification":
            return result.get("verification")
        if selector == "dedup_log":
            return dedup_log
        if selector == "uncertainty":
            return uncertainty
        if selector == "missing_information":
            return missing_information
        if selector == "change_records":
            return change_records
        if selector == "stats":
            return stats_obj
        return None

    # Mirror ONLY exact canonical keys when unfilled or holding a template placeholder
    for field_key, spec in contract_specs.items():
        if field_key in contract_values and contract_values[field_key] is not None:
            continue
        kl = field_key.strip().lower()
        selector = _EXACT_SEMANTIC_KEY_MAP.get(kl)
        if not selector:
            continue

        cur_val = result.get(field_key)
        needs_fill = (
            field_key not in result
            or cur_val is None
            or cur_val == ""
            or cur_val == []
            or cur_val == {}
            or _is_placeholder_value(cur_val)
        )
        if not needs_fill:
            continue

        expected_type = spec.get("type") if isinstance(spec, dict) else None
        if isinstance(expected_type, list):
            expected_type = next((t for t in expected_type if t != "null"), None)
        if expected_type is None:
            tmpl_default = contract_defaults.get(field_key)
            if isinstance(tmpl_default, dict):
                expected_type = "object"
            elif isinstance(tmpl_default, list):
                expected_type = "array"

        resolved = _resolve_exact_canonical(selector, expected_type)
        if resolved is not None:
            result[field_key] = resolved

    return result
