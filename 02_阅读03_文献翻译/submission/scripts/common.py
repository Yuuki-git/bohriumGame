#!/usr/bin/env python3
"""Shared utilities for the literature-translation Harbor Skill.

All paths are resolved dynamically relative to this file so the Skill runs
identically whether installed at /skills/weekly-skill (Harbor Linux container)
or tested locally on Windows/macOS/Linux.
"""

from __future__ import annotations

import copy
import hashlib
import json
import os
import re
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

SKILL_ROOT = Path(__file__).resolve().parent.parent

# Standard uncertainty / review tags enforced across the pipeline
UNCERTAINTY_TAGS = (
    "[IMAGE_ONLY]",
    "[OCR_LOW_CONFIDENCE]",
    "[MANUAL_REVIEW]",
    "[AMBIGUOUS_TERM]",
    "[UNVERIFIED]",
    "[TRUNCATED_SOURCE]",
)

# Common abbreviations that must NOT trigger English sentence splitting
_EN_ABBREV = (
    "Fig", "Figs", "Eq", "Eqs", "Tab", "Tabs", "Ref", "Refs", "Sec", "Secs",
    "No", "Nos", "Vol", "pp", "et al", "e.g", "i.e", "vs", "cf", "ca",
    "Dr", "Prof", "Mr", "Mrs", "Ms", "Inc", "Ltd", "Co", "Dept", "Univ",
    "Jan", "Feb", "Mar", "Apr", "Jun", "Jul", "Aug", "Sep", "Sept", "Oct", "Nov", "Dec",
    "approx", "est", "min", "max", "avg", "std", "var", "resp", "Suppl", "Ext",
)

# Scientific units pattern (attached after a number or standalone compound unit)
_SIMPLE_UNITS = (
    r"mmol|μmol|umol|nmol|pmol|mol|"
    r"kJ|MJ|mJ|J|eV|keV|MeV|GeV|meV|"
    r"nm|μm|um|mm|cm|dm|km|Å|pm|fm|"
    r"mL|μL|uL|nL|dL|L|"
    r"kg|mg|μg|ug|ng|pg|g|"
    r"GPa|MPa|kPa|hPa|Pa|bar|mbar|atm|Torr|mmHg|"
    r"GHz|MHz|kHz|Hz|"
    r"kW|mW|μW|uW|W|kV|mV|μV|V|mA|μA|uA|nA|A|MΩ|kΩ|Ω|mS|μS|S|"
    r"ms|μs|us|ns|ps|fs|min|hr|hrs|h|s|"
    r"°C|℃|K|°F|"
    r"wt%|vol%|at%|mol%|%RH|"
    r"ppm|ppb|ppt|rpm|dpi|kDa|Da|bp|kb|Mb|Gb|"
    r"mM|μM|uM|nM|pM|M|N|CFU|PFU|OD"
)

_UNIT_TOKEN = rf"(?:{_SIMPLE_UNITS}|m|g|h|s|L|cm|mm|mol|kg|min|hr|d|K)"
_UNIT_EXP = r"(?:\^?\s*[\-−]?\d+|[⁻⁺]?[⁰¹²³⁴⁵⁶⁷⁸⁹]+)"

_UNIT_AFTER_NUM_RE = re.compile(
    rf"(?:(?:\d+(?:\.\d+)?)\s*(?:(?:±|\+/-)\s*\d+(?:\.\d+)?)?\s*)"
    rf"((?:{_SIMPLE_UNITS})(?:{_UNIT_EXP})?"
    rf"(?:(?:\s*[·⋅/]\s*{_UNIT_TOKEN}(?:{_UNIT_EXP})?)|(?:\s+{_UNIT_TOKEN}{_UNIT_EXP})){{0,3}})"
    rf"(?![A-Za-z])"
)

_PVALUE_RE = re.compile(
    r"(?<![A-Za-z])([pP]\s*(?:<=|>=|≤|≥|<|>|=)\s*0?\.\d+(?:[eE][\-+]?\d+)?|"
    r"[pP]\s*(?:<=|>=|≤|≥|<|>|=)\s*\d+(?:\.\d+)?\s*[×xX]\s*10\^?[\-−]?\d+|"
    r"[Rr]\^?2\s*=\s*0?\.\d+)"
)

_PERCENT_RE = re.compile(r"(?<![\w.])([\-−+]?\d+(?:,\d{3})*(?:\.\d+)?\s*(?:%|wt%|vol%|at%|mol%))")

_SCI_NUM_RE = re.compile(
    r"(?<![A-Za-z0-9.])([\-−+]?\d+(?:\.\d+)?\s*(?:[×xX]\s*10(?:\^?[\-−+]?\d+|[⁻⁺]?[⁰¹²³⁴⁵⁶⁷⁸⁹]+)|[eE][\-+]?\d+))"
)

_UNCERTAINTY_NUM_RE = re.compile(
    r"(?<![A-Za-z0-9.])(\d+(?:,\d{3})*(?:\.\d+)?\s*(?:±|\+/-)\s*\d+(?:\.\d+)?)"
)

_NUMBER_RE = re.compile(
    r"(?<![A-Za-z0-9_.,^])([\-−]?\d+(?:,\d{3})*(?:\.\d+)?)(?![A-Za-z0-9_])"
)

_BRACKET_CITE_RE = re.compile(
    r"\[(\s*\d+(?:\s*[\-–—,，]\s*\d+)*\s*)\]"
)

_AUTHOR_YEAR_CITE_RE = re.compile(
    r"\(([A-Z][A-Za-z\-]+(?:\s+(?:et\s+al\.|&\s+[A-Z][A-Za-z\-]+|and\s+[A-Z][A-Za-z\-]+))?,?\s*(?:19|20)\d{2}[a-z]?"
    r"(?:\s*;\s*[A-Z][A-Za-z\-]+(?:\s+(?:et\s+al\.|&\s+[A-Z][A-Za-z\-]+|and\s+[A-Z][A-Za-z\-]+))?,?\s*(?:19|20)\d{2}[a-z]?)*)\)"
)

_FIG_REF_RE = re.compile(
    r"(?:(?:Supplementary|Extended\s+Data)\s+)?"
    r"(?:Figs?\.?|Figures?|图|附图)\s*([Ss]?\d+[a-zA-Z]?(?:\s*[\-–—,，]\s*[Ss]?\d+[a-zA-Z]?)?)",
    re.IGNORECASE,
)

_TAB_REF_RE = re.compile(
    r"(?:(?:Supplementary|Extended\s+Data)\s+)?"
    r"(?:Tabs?\.?|Tables?|表|附表)\s*([Ss]?\d+[a-zA-Z]?(?:\s*[\-–—,，]\s*[Ss]?\d+[a-zA-Z]?)?)",
    re.IGNORECASE,
)

_EQ_REF_RE = re.compile(
    r"(?:Eqs?\.?|Equations?|公式|方程|式)\s*\(?(\d+[a-zA-Z]?(?:\s*[\-–—]\s*\d+[a-zA-Z]?)?)\)?",
    re.IGNORECASE,
)

_URL_DOI_RE = re.compile(
    r"(https?://[^\s\)\]>]+|10\.\d{4,9}/[^\s\)\]>.,;]+)"
)

_CHEM_RE = re.compile(
    r"(?<![A-Za-z0-9])((?:[A-Z][a-z]?\d+){1,4}(?:[\-/][A-Z][a-z]?\d*)*|g\-C3N4|[A-Z][a-z]?\d+[A-Z][a-z]?\d*)(?![A-Za-z0-9])"
)

# Polarity / logic cues for both English and Chinese
POLARITY_PATTERNS: Dict[str, Dict[str, List[re.Pattern]]] = {
    "negation": {
        "en": [
            re.compile(r"\bnot\s+statistically\s+significant\b", re.I),
            re.compile(r"\bno\s+(?:statistically\s+)?significant\b", re.I),
            re.compile(r"\bfailed\s+to\b|\bfails?\s+to\b", re.I),
            re.compile(r"\b(?:did|does|do|was|were|is|are|has|have|had|could|would|should|will)\s+not\b", re.I),
            re.compile(r"\b(?:cannot|can't|couldn't|didn't|doesn't|don't|wasn't|weren't|isn't|aren't|won't)\b", re.I),
            re.compile(r"\b(?:without|neither|nor|never|none|no\s+longer|unable\s+to|absence\s+of|lack(?:s|ed|ing)?\s+of|free\s+of)\b", re.I),
            re.compile(r"\b(?:not|no)\s+[a-z]+", re.I),
            re.compile(r"\b(?:negligible|hardly|rarely|seldom|scarcely)\b", re.I),
        ],
        "zh": [
            re.compile(r"不显著|无显著|没有显著|未见显著|并无显著"),
            re.compile(r"未能|无法|不能|不可|并未|没有|未曾|尚未|不再|缺乏|缺少|不含|免于|无明显"),
            re.compile(r"既不|也不|并非|非|不是|未|无|不|否"),
            re.compile(r"可忽略|微乎其微|几乎不|罕见|极少"),
        ],
    },
    "limitation": {
        "en": [
            re.compile(r"\b(?:only|solely|exclusively|merely)\b", re.I),
            re.compile(r"\b(?:except(?:\s+for)?|unless|restricted\s+to|limited\s+to|confined\s+to)\b", re.I),
            re.compile(r"\b(?:at\s+most|at\s+least|no\s+more\s+than|no\s+less\s+than|less\s+than|more\s+than|fewer\s+than|up\s+to)\b", re.I),
        ],
        "zh": [
            re.compile(r"仅在|仅仅|只是|仅|只|唯独|专门|独有"),
            re.compile(r"除非|除了|除外|限于|局限于|仅限于|限定于"),
            re.compile(r"至多|最多|至少|最少|不超过|不低于|少于|低于|高于|多于|高达|多达|以内"),
        ],
    },
    "contrast": {
        "en": [
            re.compile(r"\b(?:however|although|though|even\s+though|whereas|while|unlike|nevertheless|nonetheless)\b", re.I),
            re.compile(r"\b(?:in\s+contrast|by\s+contrast|on\s+the\s+other\s+hand|despite|in\s+spite\s+of|conversely|instead|yet)\b", re.I),
        ],
        "zh": [
            re.compile(r"然而|但是|但|不过|却|尽管如此|相反|反之|相比之下|与之相反|另一方面"),
            re.compile(r"尽管|虽然|虽|不同于|与.+不同|而非|而不是|而"),
        ],
    },
    "hedging": {
        "en": [
            re.compile(r"\b(?:may|might|could|suggests?|indicates?|likely|probably|possibly|potentially|appears?\s+to|seems?\s+to|tentatively|preliminary)\b", re.I),
        ],
        "zh": [
            re.compile(r"可能|或许|也许|提示|表明|暗示|倾向于|似乎|大约|初步|潜在|有可能|大概"),
        ],
    },
    "causality": {
        "en": [
            re.compile(r"\b(?:because|therefore|thus|hence|consequently|due\s+to|owing\s+to|attributed\s+to|leads?\s+to|results?\s+in|as\s+a\s+result)\b", re.I),
        ],
        "zh": [
            re.compile(r"因为|由于|因此|因而|从而|所以|致使|导致|归因于|源于|由此|结果是"),
        ],
    },
}


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def ensure_dir(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    return path


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def write_text(path: Path, content: str) -> None:
    ensure_dir(path.parent)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(content, encoding="utf-8", newline="\n")
    os.replace(tmp, path)


def read_json(path: Path) -> Any:
    return json.loads(read_text(path))


def write_json(path: Path, data: Any, indent: int = 2) -> None:
    text = json.dumps(data, ensure_ascii=False, indent=indent) + "\n"
    write_text(path, text)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def probe_environment() -> Dict[str, Any]:
    """Probe available Python libraries and CLI utilities cleanly."""
    py_mods: Dict[str, bool] = {}
    for mod_name in ("pymupdf", "pdfplumber", "pypdf", "docx", "lxml", "yaml", "PIL", "pytesseract"):
        try:
            __import__(mod_name)
            py_mods[mod_name] = True
        except Exception:
            if mod_name == "pymupdf":
                try:
                    import warnings
                    with warnings.catch_warnings():
                        warnings.simplefilter("ignore")
                        __import__("fitz")
                    py_mods[mod_name] = True
                except Exception:
                    py_mods[mod_name] = False
            else:
                py_mods[mod_name] = False

    cli_tools = {
        tool: bool(shutil.which(tool))
        for tool in ("pdftotext", "pdftoppm", "tesseract", "soffice", "libreoffice")
    }
    pdf_backends: List[str] = []
    if py_mods["pymupdf"]:
        pdf_backends.append("pymupdf")
    if py_mods["pdfplumber"]:
        pdf_backends.append("pdfplumber")
    if cli_tools["pdftotext"]:
        pdf_backends.append("pdftotext")
    if py_mods["pypdf"]:
        pdf_backends.append("pypdf")

    ocr_available = bool(
        (py_mods["pytesseract"] and cli_tools["tesseract"]) or cli_tools["tesseract"]
    )
    return {
        "python_version": sys.version.split()[0],
        "platform": sys.platform,
        "skill_root": str(SKILL_ROOT),
        "python_modules": py_mods,
        "cli_tools": cli_tools,
        "pdf_backends": pdf_backends,
        "ocr_available": ocr_available,
    }


def detect_language(text: str) -> str:
    """Detect primary language of a text span: zh, en, mixed, or unknown."""
    if not text or not text.strip():
        return "unknown"
    cjk = len(re.findall(r"[\u4e00-\u9fff]", text))
    latin = len(re.findall(r"[A-Za-z]", text))
    total = cjk + latin
    if total == 0:
        return "unknown"
    cjk_ratio = cjk / total
    latin_ratio = latin / total
    if cjk >= 6 and cjk_ratio >= 0.45 and latin_ratio < 0.45:
        return "zh"
    if latin >= 6 and latin_ratio >= 0.65 and cjk_ratio < 0.20:
        return "en"
    if cjk > 0 and latin > 0:
        if cjk_ratio >= 0.25 and latin_ratio >= 0.25:
            return "mixed"
        return "zh" if cjk_ratio > latin_ratio else "en"
    return "zh" if cjk > latin else "en"


def estimate_tokens(text: str) -> int:
    if not text:
        return 0
    cjk = len(re.findall(r"[\u4e00-\u9fff]", text))
    non_cjk = max(0, len(text) - cjk)
    return max(1, int(cjk * 1.15 + non_cjk / 3.5))


def normalize_whitespace(text: str, keep_newlines: bool = False) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = text.replace("\u00a0", " ").replace("\u200b", "").replace("\ufeff", "")
    if keep_newlines:
        lines = [re.sub(r"[ \t]+", " ", ln).strip() for ln in text.split("\n")]
        return "\n".join(lines).strip()
    return re.sub(r"\s+", " ", text).strip()


def split_sentences(text: str, lang: Optional[str] = None) -> List[Dict[str, Any]]:
    """Split a paragraph into traceable sentences without breaking scientific abbreviations."""
    clean = normalize_whitespace(text, keep_newlines=False)
    if not clean:
        return []
    lang = lang or detect_language(clean)

    # Protect abbreviations and decimals before splitting
    protected = clean
    placeholder_map: Dict[str, str] = {}
    idx = 0

    def _mask(match: re.Match) -> str:
        nonlocal idx
        key = f"__SENTPROT{idx}__"
        idx += 1
        placeholder_map[key] = match.group(0)
        return key

    # Mask URLs/DOIs, decimals, et al., scientific abbreviations
    protected = _URL_DOI_RE.sub(_mask, protected)
    protected = re.sub(r"\d+\.\d+", _mask, protected)
    abbrev_pat = r"\b(?:" + "|".join(re.escape(a) for a in _EN_ABBREV) + r")\."
    protected = re.sub(abbrev_pat, _mask, protected)
    # Single-letter initials like "J. Smith"
    protected = re.sub(r"\b[A-Z]\.(?=\s+[A-Z])", _mask, protected)

    # Split on Chinese terminal punctuation or English sentence boundaries
    raw_parts = re.split(r"(?<=[。！？!?])\s*|(?<=\.)(?=\s+(?:[A-Z0-9\[\(]|[\u4e00-\u9fff]))", protected)

    sentences: List[Dict[str, Any]] = []
    for part in raw_parts:
        s = part.strip()
        if not s:
            continue
        for key, orig in placeholder_map.items():
            s = s.replace(key, orig)
        if sentences and len(s) <= 3 and not re.search(r"[\u4e00-\u9fffA-Za-z0-9]", s):
            sentences[-1]["text"] += s
        else:
            sentences.append({"sent_id": f"S{len(sentences) + 1:02d}", "text": s})
    return sentences


def canonicalize_number(raw: str) -> str:
    """Canonicalize numeric tokens for cross-lingual comparison."""
    s = raw.strip()
    s = s.replace(",", "").replace("−", "-").replace("–", "-").replace(" ", "")
    # Normalize scientific notation
    s = s.replace("×", "x").replace("X", "x")
    # Convert unicode superscripts to ascii digits
    sup_map = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹⁻⁺", "0123456789-+")
    s = s.translate(sup_map)
    s = re.sub(r"x10\^?([\-+]?\d+)", r"e\1", s)
    return s.lower()


def _dedupe_preserve(items: Iterable[str]) -> List[str]:
    seen = set()
    out: List[str] = []
    for item in items:
        if item and item not in seen:
            seen.add(item)
            out.append(item)
    return out


def expand_citation_indices(bracket_content: str) -> List[str]:
    """Expand '[1, 3-5]' into canonical sorted index list ['1', '3', '4', '5']."""
    tokens = re.split(r"[,，]+", bracket_content.strip())
    nums: List[str] = []
    for tok in tokens:
        tok = tok.strip()
        if not tok:
            continue
        m = re.match(r"^(\d+)\s*[\-–—]\s*(\d+)$", tok)
        if m:
            a, b = int(m.group(1)), int(m.group(2))
            if 0 <= b - a <= 30:
                nums.extend(str(n) for n in range(a, b + 1))
            else:
                nums.extend([str(a), str(b)])
        elif tok.isdigit():
            nums.append(tok)
    return _dedupe_preserve(nums)


def extract_protected_tokens(text: str) -> Dict[str, List[str]]:
    """Extract numbers, units, p-values, citations, fig/table/eq refs, URLs/DOIs, and formulas."""
    if not text:
        return {
            "numbers": [],
            "uncertainties": [],
            "percentages": [],
            "p_values": [],
            "units": [],
            "citations": [],
            "citation_ids": [],
            "equations": [],
            "fig_tab_refs": [],
            "urls_dois": [],
            "chemical_or_symbols": [],
        }

    urls_dois = _dedupe_preserve(m.group(1).rstrip(".,;:") for m in _URL_DOI_RE.finditer(text))
    # Mask URLs/DOIs before extracting numbers/citations so DOIs don't pollute numbers
    masked = _URL_DOI_RE.sub(" ", text)

    # Citations
    citations: List[str] = []
    citation_ids: List[str] = []
    for m in _BRACKET_CITE_RE.finditer(masked):
        citations.append(f"[{m.group(1).strip()}]")
        citation_ids.extend(expand_citation_indices(m.group(1)))
    for m in _AUTHOR_YEAR_CITE_RE.finditer(masked):
        citations.append(f"({m.group(1).strip()})")
        years = re.findall(r"(?:19|20)\d{2}[a-z]?", m.group(1))
        citation_ids.extend(years)
    citations = _dedupe_preserve(citations)
    citation_ids = _dedupe_preserve(citation_ids)

    # Mask bracket citations so citation indices are not double-counted as measurements
    masked_no_cites = _BRACKET_CITE_RE.sub(" ", masked)

    # Fig / Table / Equation references (canonical cross-lingual IDs)
    fig_tab_refs: List[str] = []
    for m in _FIG_REF_RE.finditer(masked_no_cites):
        fig_id = re.sub(r"\s+", "", m.group(1)).lower()
        fig_tab_refs.append(f"fig:{fig_id}")
    for m in _TAB_REF_RE.finditer(masked_no_cites):
        tab_id = re.sub(r"\s+", "", m.group(1)).lower()
        fig_tab_refs.append(f"table:{tab_id}")
    fig_tab_refs = _dedupe_preserve(fig_tab_refs)

    equations: List[str] = []
    for m in _EQ_REF_RE.finditer(masked_no_cites):
        eq_id = re.sub(r"\s+", "", m.group(1)).lower()
        equations.append(f"eq:{eq_id}")
    # Also trailing display equation tag like "(1)" or "(2a)" at end of line
    m_end_eq = re.search(r"(?:^|\s)\((\d+[a-z]?)\)\s*$", masked_no_cites)
    if m_end_eq and len(masked_no_cites) < 260 and re.search(r"[=+\-*/∑∫≈≤≥±×]", masked_no_cites):
        equations.append(f"eq:{m_end_eq.group(1).lower()}")
    equations = _dedupe_preserve(equations)

    # Mask fig/tab/eq markers before generic numbers
    masked_nums = _FIG_REF_RE.sub(" ", masked_no_cites)
    masked_nums = _TAB_REF_RE.sub(" ", masked_nums)
    masked_nums = _EQ_REF_RE.sub(" ", masked_nums)
    # Also mask author-year citations so publication years aren't confused with data numbers
    masked_nums = _AUTHOR_YEAR_CITE_RE.sub(" ", masked_nums)

    # P-values & R^2
    p_values = _dedupe_preserve(
        re.sub(r"\s+", "", m.group(1)).replace("≤", "<=").replace("≥", ">=").lower()
        for m in _PVALUE_RE.finditer(masked_nums)
    )

    # Uncertainties (e.g. 12.4 ± 0.3)
    uncertainties = _dedupe_preserve(
        re.sub(r"\s+", "", m.group(1)).replace("+/-", "±")
        for m in _UNCERTAINTY_NUM_RE.finditer(masked_nums)
    )

    # Percentages
    percentages = _dedupe_preserve(
        re.sub(r"\s+", "", m.group(1)).replace("−", "-")
        for m in _PERCENT_RE.finditer(masked_nums)
    )

    # Scientific notation numbers
    sci_nums = [canonicalize_number(m.group(1)) for m in _SCI_NUM_RE.finditer(masked_nums)]

    # Chemical formulas (mask before plain numbers so H2O doesn't emit '2')
    chemicals = _dedupe_preserve(
        m.group(1)
        for m in _CHEM_RE.finditer(masked_nums)
        if not re.match(r"^(?:S\d+|P\d+|Fig\d+|Eq\d+|Tab\d+|U\d+)$", m.group(1))
    )
    masked_for_plain = _SCI_NUM_RE.sub(" ", masked_nums)
    for chem in chemicals:
        masked_for_plain = masked_for_plain.replace(chem, " ")

    # Extract plain numbers
    plain_nums: List[str] = []
    for m in _NUMBER_RE.finditer(masked_for_plain):
        val = canonicalize_number(m.group(1))
        if val:
            plain_nums.append(val)

    all_numbers = _dedupe_preserve(sci_nums + plain_nums)

    # Units attached to numbers
    units_found: List[str] = []
    for m in _UNIT_AFTER_NUM_RE.finditer(masked_no_cites):
        u = re.sub(r"\s+", " ", m.group(1)).strip()
        # Drop trailing punctuation or single stray letters
        u = re.sub(r"[\.,;:]+$", "", u).strip()
        if u:
            units_found.append(u)
    units_found = _dedupe_preserve(units_found)

    return {
        "numbers": all_numbers,
        "uncertainties": uncertainties,
        "percentages": percentages,
        "p_values": p_values,
        "units": units_found,
        "citations": citations,
        "citation_ids": citation_ids,
        "equations": equations,
        "fig_tab_refs": fig_tab_refs,
        "urls_dois": urls_dois,
        "chemical_or_symbols": chemicals,
    }


def extract_polarity_cues(text: str, lang: Optional[str] = None) -> Dict[str, List[str]]:
    """Detect negation, limitation, contrast, hedging, and causality markers."""
    lang = lang or detect_language(text)
    langs_to_scan = ["en", "zh"] if lang in ("mixed", "unknown") else [lang]
    found: Dict[str, List[str]] = {}
    for category, lang_map in POLARITY_PATTERNS.items():
        hits: List[str] = []
        for lg in langs_to_scan:
            for pat in lang_map.get(lg, []):
                for m in pat.finditer(text):
                    hits.append(m.group(0).strip())
        found[category] = _dedupe_preserve(hits)
    return found


def preserve_output_contract(
    case_data: Optional[Dict[str, Any]],
    payload: Dict[str, Any],
) -> Dict[str, Any]:
    """Build final result.json preserving ALL original output_contract fields and case_id.

    Rules:
    - Never drop any key declared in case.json['output_contract'].
    - If output_contract lists 'required_fields', ensure every listed key exists at top level.
    - Always preserve exact case_id from case.json.
    - Always include honest status, sources, uncertainty, and change_records.
    """
    result: Dict[str, Any] = {}
    case_data = case_data or {}
    contract = case_data.get("output_contract")

    if isinstance(contract, dict):
        # Copy all original fields as baseline so nothing is ever lost
        for k, v in contract.items():
            result[k] = copy.deepcopy(v)
        # If contract explicitly declares required_fields, ensure they exist
        req_fields = contract.get("required_fields")
        if isinstance(req_fields, list):
            for field_name in req_fields:
                if isinstance(field_name, str) and field_name not in result:
                    result[field_name] = None

    # Merge payload fields (concrete outputs override template placeholders)
    for k, v in payload.items():
        if k == "output_contract" and isinstance(contract, dict):
            # Keep original output_contract intact if it was nested
            result[k] = copy.deepcopy(contract)
        else:
            result[k] = copy.deepcopy(v)

    # Guarantee case_id matches case.json verbatim when provided
    if "case_id" in case_data and case_data["case_id"] is not None:
        result["case_id"] = case_data["case_id"]
    elif "case_id" not in result:
        result["case_id"] = "unknown_case"

    # Guarantee required Harbor audit fields exist
    result.setdefault("status", "partial")
    result.setdefault("sources", [])
    result.setdefault("uncertainty", [])
    result.setdefault("change_records", [])

    # Also mirror core deliverables onto common contract alias keys if those keys were
    # originally declared as null/empty placeholders in output_contract
    if isinstance(contract, dict):
        alias_map = {
            "translation": payload.get("deliverables", {}).get("bilingual_markdown") or payload.get("summary"),
            "bilingual_translation": payload.get("deliverables", {}).get("bilingual_markdown"),
            "glossary": payload.get("glossary_summary"),
            "audit": payload.get("audit_metrics"),
            "review_checklist": payload.get("deliverables", {}).get("manual_review_checklist"),
            "answer": payload.get("summary"),
            "result": payload.get("summary"),
        }
        for alias, value in alias_map.items():
            if alias in contract and value is not None:
                cur = result.get(alias)
                if cur is None or cur == "" or cur == [] or cur == {}:
                    result[alias] = copy.deepcopy(value)

    return result
