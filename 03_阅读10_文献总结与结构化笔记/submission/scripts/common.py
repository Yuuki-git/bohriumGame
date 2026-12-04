#!/usr/bin/env python3
"""Shared utilities for the literature-structured-notes Harbor Skill.

Provides cross-platform (Linux/Windows) UTF-8 I/O, environment probing,
text/number normalization, anchor and citation helpers, and Harbor
result.json contract preservation.
"""

from __future__ import annotations

import copy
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
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple

sys.dont_write_bytecode = True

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

_RE_SUPERSCRIPT_BASE10 = re.compile(
    r"(?<![A-Za-z0-9_.])10([\u207a\u207b]?[\u2070\u00b9\u00b2\u00b3\u2074-\u2079]+)"
)
_RE_DOT_SCI_SEP = re.compile(
    r"(?<![A-Za-z0-9_.])([-+]?(?:\d+(?:\.\d+)?|\.\d+))\s*[\u00b7\u22c5]\s*10(?=\s*\^|[\u207a\u207b]?[\u2070\u00b9\u00b2\u00b3\u2074-\u2079])"
)

# Case-sensitive scientific units ordered longest-first (keeps mM vs mm, M vs m, S vs s distinct)
UNIT_PATTERN = (
    r"wt%|mol%|at%|%|‰|ppm|ppb|"
    r"mAh|kWh|Wh|GPa|MPa|kPa|Pa|keV|MeV|GeV|eV|GHz|MHz|kHz|Hz|"
    r"kOhm|MOhm|Ohm|kΩ|MΩ|Ω|"
    r"mS|mV|mA|uA|μA|nA|mW|kW|kJ|mF|uF|μF|nF|"
    r"kg|mg|ug|μg|ng|pg|mmol|umol|μmol|mol|"
    r"km|cm|mm|um|μm|nm|ms|ns|us|μs|"
    r"mL|ml|uL|μL|mM|uM|μM|nM|pM|"
    r"°C|℃|K|C|V|S|W|J|F|L|M|g|m|s|h|"
    r"mins|min|hrs|hr|hours|hour|secs|sec|rpm|"
    r"cycles|cycle|tokens|token|samples|sample|epochs|epoch|steps|step|"
    r"days|day|weeks|week|months|month|years|year|bar|atm|Torr|Å"
)

_RE_NUMERIC_RANGE = re.compile(
    r"(?<![A-Za-z0-9_.\-])"
    r"(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?|\.\d+)"
    r"\s*[-–~]\s*"
    r"(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?|\.\d+)"
    rf"(?:\s*({UNIT_PATTERN})(?![A-Za-z0-9_]))?"
)

_RE_PLUSMINUS_UNIT = re.compile(
    r"(?<![A-Za-z0-9_.])"
    r"([-+]?(?:\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?|\.\d+))"
    r"\s*(?:\+/-|±)\s*"
    r"(\d+(?:\.\d+)?|\.\d+)"
    rf"\s*({UNIT_PATTERN})(?![A-Za-z0-9_])"
)

RE_NUMBER_TOKEN = re.compile(
    r"(?<![A-Za-z0-9_.])"
    r"(?:"
    r"(?P<m_num>[-+]?(?:\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?|\.\d+))"
    r"(?:\s*[x×*·]\s*10\s*\^\s*(?:\{\s*(?P<exp_b>[-+]?\d+)\s*\}|(?P<exp_p>[-+]?\d+))|[eE](?P<exp_e>[-+]?\d+))"
    r"|"
    r"10\s*\^\s*(?:\{\s*(?P<bare_b>[-+]?\d+)\s*\}|(?P<bare_p>[-+]?\d+))"
    r"|"
    r"(?P<s_num>[-+]?(?:\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?|\.\d+))"
    r")"
    rf"(?:\s*(?P<unit>{UNIT_PATTERN})(?![A-Za-z0-9_]))?"
    r"(?![A-Za-z0-9_])"
)

_RE_YEAR_BEFORE_CUE = re.compile(
    r"(?:\(|,\s*|\bin\s+|\bsince\s+|\bfrom\s+|\buntil\s+|\bto\s+|\bby\s+|"
    r"\bpublished(?:\s+in)?\s+|\bpreprint\s+|\byear\s*[:=]?\s*|\bcopyright\s+|©|"
    r"\bet\s+al\.?,?\s+|\b(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?\s+|"
    r"于\s*|自\s*)$",
    re.IGNORECASE,
)
_RE_YEAR_AFTER_CUE = re.compile(r"^\s*(?:\)|[a-z]\)|年|\bto\s+(?:19|20)\d{2}\b)")
_RE_MEASUREMENT_AFTER_NOUN = re.compile(
    r"^\s*(?:cycles?|tokens?|samples?|steps?|epochs?|iterations?|patients?|subjects?|cells?|"
    r"genes?|proteins?|frames?|images?|points?|records?|items?|trials?|runs?|words?|chars?|"
    r"characters?|bytes?|bits?|nodes?|edges?|features?|dimensions?|units?|times?|experiments?|"
    r"replicates?|tests?|cases?|examples?|instances?|queries?|prompts?|layers?|heads?|"
    r"parameters?|params?|次|个|例|步|轮|条|株|颗|词|项|组|天|小时|分钟|秒)\b",
    re.IGNORECASE,
)


def normalize_superscript_exponents(text: str) -> str:
    """Convert Unicode superscript powers of 10 (e.g. 10⁻⁴) to 10^-4 BEFORE NFKC."""
    if not text:
        return ""
    s = _RE_DOT_SCI_SEP.sub(r"\1 × 10", text)
    return _RE_SUPERSCRIPT_BASE10.sub(
        lambda m: f"10^{m.group(1).translate(_SUPERSCRIPT_TRANS)}",
        s,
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
    """Extract numeric tokens with normalized values, units, and year-context flags.

    Normalizes Unicode superscript exponents (10⁻⁴ -> 10^-4) BEFORE NFKC, supports
    bare powers of 10 (10^-4 / 10^{-4} == 1e-4), leading-dot decimals (.05 == 0.05),
    range unit propagation (10-20% -> 10%, 20%), full range masking for pp. 12-18 and
    Figs. 1-3 (without swallowing 'p 0.05'), and hyphenated model/entity ID masking
    (ResNet-50, COVID-19, CIFAR-10, ImageNet-1K).
    """
    if not text:
        return []
    # Normalize superscript powers of 10 BEFORE NFKC so 10⁻⁴ does not become 10-4
    pre = normalize_superscript_exponents(text)
    norm = normalize_text(pre)
    masked = norm

    if ignore_structural_labels:
        # Mask structural labels with full ranges/lists (e.g. Figs. 1-3, Table 1, Eqs. (1)-(3), Section 2.1)
        masked = re.sub(
            r"\b(?:Fig(?:ure|s)?|Tables?|Tab|Eq(?:uation|s)?|Sec(?:tion|s)?|Chapter|Appendix)\.?\s*"
            r"\(?\d+(?:\.\d+)*[A-Za-z]?\)?"
            r"(?:\s*[-–,]\s*\(?\d+(?:\.\d+)*[A-Za-z]?\)?)*",
            " ",
            masked,
            flags=re.IGNORECASE,
        )
        # Mask page references with full ranges (pp. 12-18, p. 4, Page 2) WITHOUT matching bare 'p 0.05'
        masked = re.sub(
            r"\b(?:pp?\.\s*|pages?\s+)\d+(?:\s*[-–,]\s*\d+)*\b",
            " ",
            masked,
            flags=re.IGNORECASE,
        )
        masked = re.sub(
            r"(?:图|表|公式|式|第)\s*\d+(?:\.\d+)*(?:\s*[-–,]\s*\d+(?:\.\d+)*)*[章节条页]?",
            " ",
            masked,
        )
        masked = re.sub(r"\[(?:\d+(?:\s*[-–,]\s*\d+)*)\]", " ", masked)
        masked = re.sub(r"\b(?:d\d+_)?p\d+_b\d+\b", " ", masked)
        masked = re.sub(r"\b(?:d\d+_)?b\d{3,}\b", " ", masked)
        masked = re.sub(r"\b(?:d\d+_)?sec_\d+\b", " ", masked)
        masked = re.sub(r"\b\d+[Dd]\b", " ", masked)
        masked = re.sub(r"\b\d+(?:st|nd|rd|th)\b", " ", masked, flags=re.IGNORECASE)

    # Mask hyphenated model/entity/unit-exponent identifiers (ResNet-50, COVID-19, CIFAR-10, ImageNet-1K, cm-1)
    masked = re.sub(
        r"\b[A-Za-z][A-Za-z0-9]*(?:-[A-Za-z][A-Za-z0-9]*)*-\d+(?:\.\d+)?[A-Za-z0-9]*\b",
        " ",
        masked,
    )

    # Propagate trailing unit across +/- or ± (e.g. 4.8 +/- 0.2 mS -> 4.8 mS +/- 0.2 mS)
    def _expand_pm(m: re.Match[str]) -> str:
        n1, n2, unit = m.group(1), m.group(2), m.group(3)
        sep = "" if unit in {"%", "‰"} else " "
        return f"{n1}{sep}{unit} +/- {n2}{sep}{unit}"

    masked = _RE_PLUSMINUS_UNIT.sub(_expand_pm, masked)

    # Propagate unit across numeric ranges (10-20% -> 10% , 20%; 2.8-4.3 V -> 2.8 V , 4.3 V)
    def _expand_range(m: re.Match[str]) -> str:
        n1, n2, unit = m.group(1), m.group(2), m.group(3)
        if not unit and re.fullmatch(r"(?:19|20)\d{2}", n1) and re.fullmatch(r"(?:19|20)\d{2}", n2) and int(n1) < int(n2):
            return f"{n1} to {n2}"
        if unit:
            sep = "" if unit in {"%", "‰"} else " "
            return f"{n1}{sep}{unit} , {n2}{sep}{unit}"
        return f"{n1} , {n2}"

    masked = _RE_NUMERIC_RANGE.sub(_expand_range, masked)

    results: List[Dict[str, Any]] = []
    for m in RE_NUMBER_TOKEN.finditer(masked):
        unit = m.group("unit") or ""
        if m.group("m_num") is not None:
            raw_num = m.group("m_num")
            exp_val = m.group("exp_b") or m.group("exp_p") or m.group("exp_e")
            val = parse_numeric_value(raw_num, exp_val, None)
            has_exp = True
        elif m.group("bare_b") is not None or m.group("bare_p") is not None:
            raw_num = "1"
            exp_val = m.group("bare_b") or m.group("bare_p")
            val = parse_numeric_value("1", exp_val, None)
            has_exp = True
        else:
            raw_num = m.group("s_num") or ""
            val = parse_numeric_value(raw_num, None, None)
            has_exp = False

        if val is None:
            continue

        is_year_ctx = False
        if (
            not unit
            and not has_exp
            and "." not in raw_num
            and 1900 <= val <= 2099
            and float(int(val)) == val
        ):
            before = masked[max(0, m.start() - 32) : m.start()]
            after = masked[m.end() : min(len(masked), m.end() + 28)]
            if not _RE_MEASUREMENT_AFTER_NOUN.match(after):
                if _RE_YEAR_BEFORE_CUE.search(before) or _RE_YEAR_AFTER_CUE.match(after):
                    is_year_ctx = True

        raw_full = m.group(0).strip()
        results.append(
            {
                "raw": raw_full,
                "value": val,
                "unit": unit,
                "is_percent": unit == "%",
                "has_decimal_or_unit": ("." in raw_num) or bool(unit) or has_exp,
                "is_year_context": is_year_ctx,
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


# ======================================================================
# Two-Tier Placeholder Detection & Harbor Output Contract Preservation
# ======================================================================

_BARE_SCHEMA_TYPE_TOKENS: Set[str] = {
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
_STRICT_INLINE_TODO_RE = re.compile(
    r"(?:\b(?:todo|fixme)\s*[:：]|\[(?:todo|tbd|fixme|fill(?:\s+in)?|placeholder)[^\]]*\])",
    re.IGNORECASE,
)
_STRICT_ANGLE_PLACEHOLDER_RE = re.compile(
    r"^<[A-Za-z_\u4e00-\u9fff][A-Za-z0-9_\-\s/|:.\u4e00-\u9fff]{0,79}>$"
)
_STRICT_MUSTACHE_RE = re.compile(
    r"\{\{\s*[A-Za-z_\u4e00-\u9fff][A-Za-z0-9_.\-\s\u4e00-\u9fff]{0,79}\s*\}\}"
)
_STRICT_PIPE_CHOICE_RE = re.compile(
    r"^[A-Za-z0-9_\-\u4e00-\u9fff]+(?:\s*\|\s*[A-Za-z0-9_\-\u4e00-\u9fff]+)+$"
)
_STRICT_ZH_SENTINEL_RE = re.compile(
    r"(?:^[\[【(（]?\s*(?:请填写|待填写|待补充|待完善|待生成|待确认|请补充|请输入|"
    r"请在此(?:填写|输入|补充)|此处填写|占位符|待定|未填写)|"
    r"[\[【(（]\s*(?:待填|待补|必填|填写处|待补充|待填写)\s*[\]】)）]|"
    r"(?:^|[\s:：,，;；\[【(（])(?:待补充|待填写)(?:$|[\s\]】)）:：。,.，;；]))"
)

# Tier-2 patterns: ONLY used on case.json output_contract template defaults, NEVER on user/agent prose!
_TEMPLATE_EN_DESC_RE = re.compile(
    r"^(?:(?:brief|short|concise|detailed|final|overall|structured)\s+"
    r"(?:summary|description|explanation|answer|verdict|analysis|report|list|overview)\b"
    r"|(?:list|array|map|dict(?:ionary)?|summary|description|explanation|path|url|name|number|count)\s+of\b"
    r"|object\s+containing\b"
    r"|(?:enter|provide|write|fill(?:\s+in)?|insert|specify|describe|summarize|explain)\s+"
    r"(?:a|an|the|your|any|concise|brief|short|detailed|verified)\b"
    r"|one\s+of\s*:|e\.g\.,?\s+|example\s*:|format\s*:|iso[- ]?8601|yyyy[-/]mm[-/]dd)",
    re.IGNORECASE,
)
_TEMPLATE_EN_HINT_RE = re.compile(
    r"(?:\((?:required|optional)\)|\[(?:required|optional)\]|to\s+be\s+filled|replace\s+with|insert\s+here|your\s+answer\s+here)",
    re.IGNORECASE,
)
_TEMPLATE_ZH_DESC_RE = re.compile(
    r"^(?:简要|简述|详细|总结|说明|描述|列出|填写|给出|提供|本任务|最终|核心|主要).{0,50}"
    r"(?:说明|总结|摘要|结论|答案|列表|路径|结果|内容|判断|分析|依据|理由|信息|字段)$"
)
_TEMPLATE_ZH_HINT_RE = re.compile(
    r"(?:(?:请|待)(?:填写|补充|输入|提供|给出|完善|说明)|示例\s*[:：]|格式\s*[:：]|[（(]必填[）)])"
)


def _is_strict_sentinel_string(s: str) -> bool:
    """Check whether a non-empty stripped string is a Tier-1 strict placeholder sentinel."""
    if s.lower() in _BARE_SCHEMA_TYPE_TOKENS:
        return True
    if _STRICT_SENTINEL_EXACT_RE.fullmatch(s) or _STRICT_SENTINEL_PREFIX_RE.match(s):
        return True
    if _STRICT_INLINE_TODO_RE.search(s):
        return True
    if _STRICT_ANGLE_PLACEHOLDER_RE.fullmatch(s) and not re.match(r"^<(?:https?://|urn:|mailto:)", s, re.IGNORECASE):
        return True
    if _STRICT_MUSTACHE_RE.search(s):
        return True
    if _STRICT_PIPE_CHOICE_RE.fullmatch(s):
        return True
    if _STRICT_ZH_SENTINEL_RE.search(s):
        return True
    return False


def _has_nested_strict_sentinel(val: Any) -> bool:
    """Recursively check nested lists/dicts for any Tier-1 strict sentinel (using any(...))."""
    if isinstance(val, str):
        s = val.strip()
        return bool(s) and _is_strict_sentinel_string(s)
    if isinstance(val, list):
        if not val:
            return False
        if any(_has_nested_strict_sentinel(item) for item in val):
            return True
        if all(item is None or (isinstance(item, str) and not item.strip()) for item in val):
            return True
        return False
    if isinstance(val, dict):
        if not val:
            return False
        if any(_has_nested_strict_sentinel(v) for v in val.values()):
            return True
        if all(v is None or (isinstance(v, str) and not v.strip()) for v in val.values()):
            return True
        return False
    return False


def is_strict_placeholder(val: Any) -> bool:
    """Tier-1 strict sentinel detector (safe on real academic prose; recursive any(...) on nested values).

    Returns True for None, blank strings, strict sentinels (TBD, TODO:, FIXME:, <...>,
    {{...}}, ["string"], a|b enum templates, 待补充/待填写), or containers holding any
    nested strict sentinel. Zero false positives on real academic prose such as
    'Placeholder tokens are masked during training.' or 'Summary of experimental setup...'.
    """
    if val is None:
        return True
    if isinstance(val, (bool, int, float)):
        return False
    if isinstance(val, str):
        s = val.strip()
        if not s:
            return True
        return _is_strict_sentinel_string(s)
    if isinstance(val, (list, dict)):
        return _has_nested_strict_sentinel(val)
    return False


def is_template_placeholder(val: Any) -> bool:
    """Tier-2 template detector — ONLY for comparing against case.json output_contract defaults."""
    if is_strict_placeholder(val):
        return True
    if isinstance(val, str):
        s = val.strip()
        if _TEMPLATE_EN_DESC_RE.match(s) or _TEMPLATE_EN_HINT_RE.search(s):
            return True
        if _TEMPLATE_ZH_DESC_RE.match(s) or _TEMPLATE_ZH_HINT_RE.search(s):
            return True
        return False
    if isinstance(val, list):
        return len(val) > 0 and any(is_template_placeholder(item) for item in val)
    if isinstance(val, dict):
        return len(val) > 0 and any(is_template_placeholder(v) for v in val.values())
    return False


def _looks_like_field_spec_container(val: Any) -> bool:
    """Return True if a 'fields' value looks like a schema field declaration container."""
    if isinstance(val, list):
        return all(
            (isinstance(x, str) and bool(x.strip()))
            or (isinstance(x, dict) and any(isinstance(x.get(k), str) and x[k].strip() for k in ("name", "field", "key")))
            for x in val
        )
    if isinstance(val, dict):
        return len(val) > 0 and all(isinstance(v, (dict, str)) for v in val.values())
    return False


def _is_json_schema_object(obj: Any) -> bool:
    """Detect whether an output_contract dict is a JSON Schema / field-spec object vs a flat template."""
    if not isinstance(obj, dict):
        return False
    schema_markers = {"properties", "$schema", "required", "required_fields", "optional_fields", "$defs", "definitions"}
    if any(k in obj for k in schema_markers):
        return True
    if isinstance(obj.get("schema"), dict):
        return True
    if "fields" in obj and _looks_like_field_spec_container(obj["fields"]):
        return True
    return False


def _infer_declared_type_from_value(val: Any) -> Optional[str]:
    if isinstance(val, bool):
        return "boolean"
    if isinstance(val, int):
        return "integer"
    if isinstance(val, float):
        return "number"
    if isinstance(val, str):
        return "string"
    if isinstance(val, list):
        return "array"
    if isinstance(val, dict):
        return "object"
    return None


def value_matches_declared_type(value: Any, declared_type: Any) -> bool:
    """Check whether a candidate value respects a contract field's declared JSON type."""
    if declared_type is None:
        return True
    if isinstance(declared_type, list):
        non_null = [t for t in declared_type if t != "null"]
        if not non_null:
            return True
        return any(value_matches_declared_type(value, t) for t in non_null)
    t = str(declared_type).strip().lower()
    if t in {"any", ""}:
        return True
    if t in {"string", "str"}:
        return isinstance(value, str)
    if t in {"array", "list"}:
        return isinstance(value, list)
    if t in {"object", "dict"}:
        return isinstance(value, dict)
    if t in {"boolean", "bool"}:
        return isinstance(value, bool)
    if t in {"integer", "int"}:
        return isinstance(value, int) and not isinstance(value, bool)
    if t in {"number", "float"}:
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    return True


def extract_contract_spec(case_data: Dict[str, Any]) -> Dict[str, Any]:
    """Parse all Harbor output_contract formats cleanly without fabricating defaults or dropping flat keys.

    Supports:
    - Flat template dict (preserving real business keys like 'title', 'description', 'type')
    - JSON Schema objects (with 'properties', '$schema', 'required', '$defs', etc.)
    - Spec dicts with 'required_fields', 'optional_fields', 'fields', or nested 'schema'
    - Lists of strings (["answer", "summary"]) or lists of dicts ([{"name": "answer", "required": true}])

    NEVER fabricates "" / [] / {} / False for unanswered JSON Schema properties.
    """
    defaults: Dict[str, Any] = {}
    field_names: List[str] = []
    required_fields: List[str] = []
    optional_fields: List[str] = []
    field_specs: Dict[str, Dict[str, Any]] = {}
    literal_tokens: Dict[str, Any] = {}

    def _register(
        k: str,
        default_val: Any = None,
        *,
        is_required: bool = True,
        declared_type: Any = None,
        has_explicit_default: bool = False,
        is_const: bool = False,
        template_val: Any = None,
        schema_spec: Optional[Dict[str, Any]] = None,
    ) -> None:
        if not k:
            return
        if k not in field_specs:
            field_names.append(k)
            field_specs[k] = {
                "required": is_required,
                "type": declared_type,
                "has_explicit_default": has_explicit_default,
                "is_const": is_const,
                "template": copy.deepcopy(template_val),
                "schema": copy.deepcopy(schema_spec) if isinstance(schema_spec, dict) else None,
            }
            defaults[k] = copy.deepcopy(default_val)
        else:
            spec = field_specs[k]
            if is_required:
                spec["required"] = True
            if declared_type is not None and spec.get("type") is None:
                spec["type"] = declared_type
            if has_explicit_default and not spec.get("has_explicit_default"):
                spec["has_explicit_default"] = True
                defaults[k] = copy.deepcopy(default_val)
            if is_const:
                spec["is_const"] = True
                defaults[k] = copy.deepcopy(default_val)
            if template_val is not None and spec.get("template") is None:
                spec["template"] = copy.deepcopy(template_val)
            if isinstance(schema_spec, dict) and spec.get("schema") is None:
                spec["schema"] = copy.deepcopy(schema_spec)

        # Record genuine literal constant tokens (e.g. fixed version/eval tags, numeric constants, const)
        if is_const and default_val is not None:
            literal_tokens[k] = copy.deepcopy(default_val)
        elif has_explicit_default and default_val is not None and not is_template_placeholder(default_val):
            # Empty [] or {} in a template are structural placeholders, not literal constant tokens
            if not (isinstance(default_val, (list, dict)) and len(default_val) == 0):
                literal_tokens[k] = copy.deepcopy(default_val)

    def _register_list_items(items: List[Any], default_required: bool) -> None:
        for item in items:
            if isinstance(item, str) and item.strip():
                _register(item.strip(), None, is_required=default_required)
            elif isinstance(item, dict):
                fname = item.get("name") or item.get("field") or item.get("key")
                if not isinstance(fname, str) or not fname.strip():
                    continue
                fname = fname.strip()
                req = bool(item["required"]) if "required" in item else default_required
                has_const = "const" in item
                has_def = has_const or ("default" in item)
                dval = item["const"] if has_const else (item.get("default") if "default" in item else None)
                _register(
                    fname,
                    dval,
                    is_required=req,
                    declared_type=item.get("type"),
                    has_explicit_default=has_def,
                    is_const=has_const,
                    template_val=dval if has_def else None,
                    schema_spec=item,
                )

    def _register_schema_object(schema_obj: Dict[str, Any]) -> None:
        explicit_req_names: Set[str] = set()
        explicit_opt_names: Set[str] = set()
        has_explicit_req_list = False

        for list_key in ("required", "required_fields"):
            req_list = schema_obj.get(list_key)
            if isinstance(req_list, list):
                has_explicit_req_list = True
                for item in req_list:
                    if isinstance(item, str) and item.strip():
                        explicit_req_names.add(item.strip())
                    elif isinstance(item, dict):
                        fn = item.get("name") or item.get("field") or item.get("key")
                        if isinstance(fn, str) and fn.strip():
                            if item.get("required", True):
                                explicit_req_names.add(fn.strip())
                            else:
                                explicit_opt_names.add(fn.strip())
                _register_list_items(req_list, default_required=True)

        opt_list = schema_obj.get("optional_fields")
        if isinstance(opt_list, list):
            for item in opt_list:
                if isinstance(item, str) and item.strip():
                    explicit_opt_names.add(item.strip())
                elif isinstance(item, dict):
                    fn = item.get("name") or item.get("field") or item.get("key")
                    if isinstance(fn, str) and fn.strip():
                        explicit_opt_names.add(fn.strip())
            _register_list_items(opt_list, default_required=False)

        props = schema_obj.get("properties")
        if isinstance(props, dict):
            for k, spec in props.items():
                if not isinstance(k, str) or not k.strip():
                    continue
                spec_d = spec if isinstance(spec, dict) else {"type": spec}
                has_const = "const" in spec_d
                has_def = has_const or ("default" in spec_d)
                # NEVER fabricate "" / [] / {} / False when neither const nor default is specified
                dval = spec_d["const"] if has_const else (spec_d.get("default") if "default" in spec_d else None)
                if k in explicit_req_names:
                    is_req = True
                elif k in explicit_opt_names:
                    is_req = False
                elif "required" in spec_d and isinstance(spec_d["required"], bool):
                    is_req = spec_d["required"]
                elif has_explicit_req_list:
                    is_req = False
                else:
                    is_req = True
                _register(
                    k,
                    dval,
                    is_required=is_req,
                    declared_type=spec_d.get("type"),
                    has_explicit_default=has_def,
                    is_const=has_const,
                    template_val=dval if has_def else None,
                    schema_spec=spec_d,
                )

        fields_obj = schema_obj.get("fields")
        if isinstance(fields_obj, list):
            _register_list_items(fields_obj, default_required=not has_explicit_req_list)
        elif isinstance(fields_obj, dict):
            for k, v in fields_obj.items():
                if isinstance(v, dict) and any(mk in v for mk in ("type", "description", "required", "default", "const", "properties")):
                    has_const = "const" in v
                    has_def = has_const or ("default" in v)
                    dval = v["const"] if has_const else (v.get("default") if "default" in v else None)
                    is_req = bool(v["required"]) if isinstance(v.get("required"), bool) else (
                        k in explicit_req_names if has_explicit_req_list else (k not in explicit_opt_names)
                    )
                    _register(
                        k,
                        dval,
                        is_required=is_req,
                        declared_type=v.get("type"),
                        has_explicit_default=has_def,
                        is_const=has_const,
                        template_val=dval if has_def else None,
                        schema_spec=v,
                    )
                else:
                    _register(
                        k,
                        v,
                        is_required=(k in explicit_req_names if has_explicit_req_list else (k not in explicit_opt_names)),
                        declared_type=_infer_declared_type_from_value(v),
                        has_explicit_default=(v is not None),
                        template_val=v,
                    )

        if isinstance(schema_obj.get("schema"), dict):
            _register_schema_object(schema_obj["schema"])

        # Only skip meta-keys because schema_obj was identified as a JSON Schema/spec object
        meta_skip = CONTRACT_SCHEMA_META_KEYS | {"fields", "schema", "format"}
        for k, v in schema_obj.items():
            if k not in meta_skip:
                _register(
                    k,
                    v,
                    is_required=True,
                    declared_type=_infer_declared_type_from_value(v),
                    has_explicit_default=(v is not None),
                    template_val=v,
                )

    if not isinstance(case_data, dict):
        return {
            "defaults": defaults,
            "field_names": field_names,
            "required_fields": required_fields,
            "optional_fields": optional_fields,
            "field_specs": field_specs,
            "literal_tokens": literal_tokens,
        }

    if "case_id" in case_data:
        _register(
            "case_id",
            case_data["case_id"],
            is_required=True,
            declared_type="string",
            has_explicit_default=bool(case_data["case_id"]),
            is_const=bool(case_data["case_id"]),
        )

    oc = case_data.get("output_contract")
    if isinstance(oc, dict):
        if _is_json_schema_object(oc):
            _register_schema_object(oc)
        else:
            # Flat template dict: preserve EVERY key including business keys 'title', 'description', 'type'!
            for k, v in oc.items():
                _register(
                    k,
                    v,
                    is_required=True,
                    declared_type=_infer_declared_type_from_value(v),
                    has_explicit_default=(v is not None),
                    template_val=v,
                )
    elif isinstance(oc, list):
        _register_list_items(oc, default_required=True)

    for k in field_names:
        if field_specs[k].get("required", True):
            required_fields.append(k)
        else:
            optional_fields.append(k)

    return {
        "defaults": defaults,
        "field_names": field_names,
        "required_fields": required_fields,
        "optional_fields": optional_fields,
        "field_specs": field_specs,
        "literal_tokens": literal_tokens,
    }


def extract_contract_defaults(case_data: Dict[str, Any]) -> Tuple[Dict[str, Any], List[str]]:
    """Backward-compatible wrapper returning (defaults_map, field_names) from extract_contract_spec."""
    spec = extract_contract_spec(case_data)
    return spec["defaults"], spec["field_names"]


def find_contract_placeholder_leaks(
    payload: Dict[str, Any],
    case_data: Dict[str, Any],
) -> List[Dict[str, Any]]:
    """Detect missing required output_contract fields or leaked placeholder values using two-tier checks.

    Tier 1 (`is_strict_placeholder`): flags None/blank/sentinels/nested sentinels anywhere.
    Tier 2 (`is_template_placeholder`): ONLY flags values still equal to a template default from case.json.
    """
    oc = case_data.get("output_contract") if isinstance(case_data, dict) else None
    if not oc or not isinstance(oc, (dict, list)):
        return []
    if not isinstance(payload, dict):
        return [{"field": "$root", "reason": "missing_root", "value_preview": None}]

    spec_info = extract_contract_spec({"output_contract": oc})
    field_specs = spec_info["field_specs"]
    defaults = spec_info["defaults"]
    leaks: List[Dict[str, Any]] = []

    for key, fspec in field_specs.items():
        is_req = bool(fspec.get("required", True))
        tmpl = fspec.get("template")
        schema_obj = fspec.get("schema")

        if key not in payload:
            if is_req:
                leaks.append({"field": key, "reason": "missing_required_field", "value_preview": None})
            continue

        actual = payload[key]
        if actual is None:
            if is_req:
                leaks.append({"field": key, "reason": "null_required_field", "value_preview": None})
            continue

        # Nested dict template or nested JSON Schema properties
        has_nested_dict_tmpl = isinstance(tmpl, dict) and len(tmpl) > 0
        has_nested_schema = isinstance(schema_obj, dict) and isinstance(schema_obj.get("properties"), dict)
        if has_nested_dict_tmpl or has_nested_schema:
            if not isinstance(actual, dict):
                if tmpl is not None and actual == tmpl and is_template_placeholder(tmpl):
                    leaks.append({"field": key, "reason": "unchanged_template_placeholder", "value_preview": str(actual)[:80]})
                elif is_strict_placeholder(actual):
                    leaks.append({"field": key, "reason": "strict_placeholder_value", "value_preview": str(actual)[:80]})
            else:
                sub_oc = tmpl if has_nested_dict_tmpl else schema_obj
                for sub_lk in find_contract_placeholder_leaks(actual, {"output_contract": sub_oc}):
                    leaks.append(
                        {
                            "field": f"{key}.{sub_lk['field']}",
                            "reason": sub_lk["reason"],
                            "value_preview": sub_lk["value_preview"],
                        }
                    )
            continue

        # Nested list-of-dict template (e.g. [{"metric": "string", "value": "TBD"}])
        if isinstance(tmpl, list) and len(tmpl) == 1 and isinstance(tmpl[0], dict) and isinstance(actual, list):
            if actual == tmpl and is_template_placeholder(tmpl):
                leaks.append({"field": key, "reason": "unchanged_template_placeholder", "value_preview": str(actual)[:80]})
            else:
                for idx_el, elem in enumerate(actual):
                    if isinstance(elem, dict):
                        for sub_lk in find_contract_placeholder_leaks(elem, {"output_contract": tmpl[0]}):
                            leaks.append(
                                {
                                    "field": f"{key}[{idx_el}].{sub_lk['field']}",
                                    "reason": sub_lk["reason"],
                                    "value_preview": sub_lk["value_preview"],
                                }
                            )
            continue

        # Tier-2 check ONLY against unchanged template default from case.json
        if tmpl is not None and actual == tmpl and is_template_placeholder(tmpl):
            # Empty [] or {} on legitimate collection fields is NOT a template leak unless explicitly a sentinel
            if not (isinstance(actual, (list, dict)) and len(actual) == 0):
                leaks.append({"field": key, "reason": "unchanged_template_placeholder", "value_preview": str(actual)[:80]})
                continue

        # Tier-1 strict sentinel check (includes recursive any(...) on nested containers)
        if is_strict_placeholder(actual):
            leaks.append({"field": key, "reason": "strict_placeholder_value", "value_preview": str(actual)[:80]})

    return leaks


def merge_contract_result(
    case_data: Dict[str, Any],
    existing_result: Optional[Dict[str, Any]],
    updates: Dict[str, Any],
    change_record: Optional[Dict[str, Any]] = None,
    contract_answers: Optional[Dict[str, Any]] = None,
    inherit_existing: bool = False,
) -> Dict[str, Any]:
    """Build or update result.json preserving literal contract tokens without fabricating fake defaults.

    - Preserves literal constant tokens from output_contract (e.g. fixed version/eval IDs).
    - NEVER fabricates "" / [] / {} / False for unanswered JSON Schema properties.
    - NEVER dumps raw case_data["output_contract"] into top-level result["output_contract"].
    - Does NOT blindly inherit stale fields from a prior run (carries forward only same-case change_records
      unless inherit_existing=True).
    - Applies explicit contract_answers cleanly before export validation.
    """
    spec = extract_contract_spec(case_data)
    defaults = spec["defaults"]
    contract_fields = spec["field_names"]
    literal_tokens = spec["literal_tokens"]
    field_specs = spec["field_specs"]

    result: Dict[str, Any] = {}

    # 1. Seed literal constant tokens and explicit flat template keys (never fabricating fake schema defaults)
    for k in contract_fields:
        fspec = field_specs[k]
        if k in literal_tokens:
            result[k] = copy.deepcopy(literal_tokens[k])
        elif fspec.get("has_explicit_default") and defaults.get(k) is not None:
            result[k] = copy.deepcopy(defaults[k])

    # 2. Carry forward same-case change_records only (avoid inheriting stale residual fields from prior runs)
    target_case_id = str(
        updates.get("case_id")
        or (case_data.get("case_id") if isinstance(case_data, dict) else "")
        or "standalone_case"
    )
    if isinstance(existing_result, dict):
        if inherit_existing:
            for k, v in existing_result.items():
                if k != "output_contract":
                    result[k] = copy.deepcopy(v)
        else:
            prev_cid = str(existing_result.get("case_id") or "")
            if (not prev_cid or prev_cid == target_case_id) and isinstance(existing_result.get("change_records"), list):
                result["change_records"] = copy.deepcopy(existing_result["change_records"])

    # 3. Apply explicit contract_answers (take precedence over template defaults and auto-mappings)
    if isinstance(contract_answers, dict):
        for k, v in contract_answers.items():
            if k == "output_contract":
                continue
            result[k] = copy.deepcopy(v)

    # 4. Apply stage updates (do not clobber explicit contract_answers or literal non-placeholder tokens)
    protected_answer_keys = set(contract_answers.keys()) if isinstance(contract_answers, dict) else set()
    system_override_keys = {
        "case_id",
        "status",
        "case_status",
        "parse_status",
        "partial_limits",
        "sources",
        "uncertainty",
        "missing_information",
        "verification",
        "verification_summary",
        "document_structure",
        "artifacts",
        "structured_notes_summary",
        "structured_notes_path",
        "structured_notes_json_path",
        "knowledge_items_jsonl_path",
        "paper_card_csv_path",
    }
    for k, v in updates.items():
        if k == "output_contract":
            continue
        if k in protected_answer_keys and k not in system_override_keys:
            continue
        if v is None and k in result and result[k] not in (None, "", [], {}):
            continue
        result[k] = copy.deepcopy(v)

    # 5. Ensure core Harbor contract fields always exist
    if "case_id" not in result or not result["case_id"]:
        result["case_id"] = target_case_id
    result.setdefault("status", "partial")
    result.setdefault("case_status", "partial")
    result.setdefault("parse_status", "partial")
    result.setdefault("sources", [])
    result.setdefault("uncertainty", [])
    result.setdefault("missing_information", [])
    result.setdefault("change_records", [])

    if contract_fields:
        result["preserved_contract_fields"] = contract_fields
    if spec["required_fields"]:
        result["required_contract_fields"] = spec["required_fields"]
    if spec["optional_fields"]:
        result["optional_contract_fields"] = spec["optional_fields"]

    if change_record is not None:
        records = list(result.get("change_records") or [])
        records.append(change_record)
        result["change_records"] = records

    return result
