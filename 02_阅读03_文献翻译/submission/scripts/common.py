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
sys.dont_write_bytecode = True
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
    r"nm|μm|um|mm|cm|dm|km|Å|pm|fm|m\^?[23]|m[²³]|"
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
_UNIT_EXP = r"(?:\^?\s*\{?[\-−]?\d+\}?|[⁻⁺]?[⁰¹²³⁴⁵⁶⁷⁸⁹]+)"
_SUP_TRANS = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹⁻⁺", "0123456789-+")
_SUP_SEQ_RE = re.compile(r"([⁻⁺]?[⁰¹²³⁴⁵⁶⁷⁸⁹]+)")

_SCI_SUFFIX_PART = (
    r"(?:"
    r"\s*(?:[×xX]|\\times)\s*10(?:\^?\s*\{?[\-−+]?\d+\}?|[⁻⁺]?[⁰¹²³⁴⁵⁶⁷⁸⁹]+)"
    r"|[eE][\-−+]?\d+"
    r"|\^\s*\{?[\-−+]?\d+\}?"
    r"|[⁻⁺]?[⁰¹²³⁴⁵⁶⁷⁸⁹]+"
    r")"
)

_UNIT_AFTER_NUM_RE = re.compile(
    rf"(?:(?:\d+(?:\.\d+)?)\s*(?:(?:±|\+/-)\s*\d+(?:\.\d+)?)?(?:{_SCI_SUFFIX_PART})?\s*)"
    rf"((?:{_SIMPLE_UNITS})(?:{_UNIT_EXP})?"
    rf"(?:(?:\s*[·⋅/]\s*{_UNIT_TOKEN}(?:{_UNIT_EXP})?)|(?:\s+{_UNIT_TOKEN}{_UNIT_EXP})){{0,3}})"
    rf"(?![A-Za-z])"
)

_PVALUE_RE = re.compile(
    r"(?<![A-Za-z])("
    r"[pP]\s*(?:<=|>=|≤|≥|<|>|=|＜|＞|＝)\s*(?:"
    r"\d+(?:\.\d+)?\s*(?:[×xX]|\\times)\s*10(?:\^?\s*\{?[\-−+]?\d+\}?|[⁻⁺]?[⁰¹²³⁴⁵⁶⁷⁸⁹]+)|"
    r"10(?:\^\s*\{?[\-−+]?\d+\}?|[⁻⁺]?[⁰¹²³⁴⁵⁶⁷⁸⁹]+)|"
    r"\d+(?:\.\d+)?[eE][\-−+]?\d+|"
    r"0?\.\d+(?:[eE][\-−+]?\d+)?"
    r")|"
    r"[Rr]\^?\{?2\}?\s*(?:=|＝)\s*0?\.\d+)"
)


def normalize_pvalue_str(raw: str) -> str:
    """Normalize whitespace, fullwidth math operators, scientific notation, and surrounding $ for p-value / R^2 comparison."""
    s = re.sub(r"\s+", "", raw or "")
    s = (
        s.replace("$", "")
        .replace("＜", "<")
        .replace("＞", ">")
        .replace("＝", "=")
        .replace("−", "-")
        .replace("≤", "<=")
        .replace("≥", ">=")
        .replace("\\times", "×")
        .replace("{", "")
        .replace("}", "")
    )
    s = re.sub(
        r"(<=|>=|<|>|=)(\d+(?:\.\d+)?(?:[×xX]10(?:\^?[\-+]?\d+|[⁻⁺]?[⁰¹²³⁴⁵⁶⁷⁸⁹]+)|[eE][\-+]?\d+)|10(?:\^[\-+]?\d+|[⁻⁺]?[⁰¹²³⁴⁵⁶⁷⁸⁹]+))",
        lambda m: f"{m.group(1)}{canonicalize_number(m.group(2))}",
        s,
    )
    return s.lower()

_PERCENT_RE = re.compile(r"(?<![\w.])([\-−+]?\d+(?:,\d{3})*(?:\.\d+)?\s*(?:%|wt%|vol%|at%|mol%))")

_SCI_NUM_RE = re.compile(
    r"(?<![A-Za-z0-9.])("
    r"[\-−+]?\d+(?:\.\d+)?\s*(?:(?:[×xX]|\\times)\s*10(?:\^?\s*\{?[\-−+]?\d+\}?|[⁻⁺]?[⁰¹²³⁴⁵⁶⁷⁸⁹]+)|[eE][\-−+]?\d+)|"
    r"[\-−+]?10(?:\^\s*\{?[\-−+]?\d+\}?|[⁻⁺]?[⁰¹²³⁴⁵⁶⁷⁸⁹]+)"
    r")"
)

_UNCERTAINTY_NUM_RE = re.compile(
    r"(?<![A-Za-z0-9.])(\d+(?:,\d{3})*(?:\.\d+)?\s*(?:±|\+/-)\s*\d+(?:\.\d+)?)"
)

_UNCERTAINTY_WITH_UNIT_RE = re.compile(
    rf"(?<![A-Za-z0-9.])(\d+(?:,\d{{3}})*(?:\.\d+)?\s*(?:±|\+/-)\s*\d+(?:\.\d+)?"
    rf"(?:\s*(?:{_SIMPLE_UNITS})(?:{_UNIT_EXP})?"
    rf"(?:(?:\s*[·⋅/]\s*{_UNIT_TOKEN}(?:{_UNIT_EXP})?)|(?:\s+{_UNIT_TOKEN}{_UNIT_EXP})){{0,3}})?)"
    rf"(?![A-Za-z])"
)

_NUMBER_RE = re.compile(
    r"(?<![A-Za-z0-9_.,^])([\-−]?\d+(?:,\d{3})*(?:\.\d+)?)(?![A-Za-z0-9_])"
)

_BRACKET_CITE_RE = re.compile(
    r"\[(\s*\d+(?:\s*[\-–—,，]\s*\d+)*\s*)\]"
)

_NON_AUTHOR_WORDS = {
    "in", "on", "at", "by", "for", "from", "since", "after", "before", "during", "until",
    "between", "through", "about", "around", "circa", "year", "years", "vol", "volume",
    "issue", "no", "fig", "figs", "figure", "table", "tab", "eq", "equation", "section",
    "sec", "page", "part", "version", "release", "edition", "copyright", "jan", "january",
    "feb", "february", "mar", "march", "apr", "april", "may", "jun", "june", "jul", "july",
    "aug", "august", "sep", "sept", "september", "oct", "october", "nov", "november", "dec", "december",
}

_AUTHOR_ENTITY_PAT = (
    r"(?:[A-Z][A-Za-z\-']+"
    r"(?:\s*(?:et\s+al\.|等|&\s*[A-Z][A-Za-z\-']+|and\s+[A-Z][A-Za-z\-']+|(?:和|与)\s*[A-Z][A-Za-z\-']+))?"
    r"|[\u4e00-\u9fff]{2,4}(?:等|(?:和|与)[\u4e00-\u9fff]{2,4}))"
)
_YEAR_SPEC_PAT = r"(?:19|20)\d{2}[a-z]?(?:\s*[,，]\s*(?:19|20)\d{2}[a-z]?)*"
_AUTHOR_YEAR_ITEM_PAT = rf"{_AUTHOR_ENTITY_PAT}\s*[,，]?\s*{_YEAR_SPEC_PAT}"

_AUTHOR_YEAR_CITE_RE = re.compile(
    rf"[\(（]({_AUTHOR_YEAR_ITEM_PAT}(?:\s*[;；]\s*{_AUTHOR_YEAR_ITEM_PAT})*)[\)）]"
)

_NARRATIVE_AUTHOR_YEAR_RE = re.compile(
    rf"(?<![A-Za-z])([A-Z][A-Za-z\-']+"
    rf"(?:\s*(?:et\s+al\.|等|&\s*[A-Z][A-Za-z\-']+|and\s+[A-Z][A-Za-z\-']+|(?:和|与)\s*[A-Z][A-Za-z\-']+))?"
    rf"|[\u4e00-\u9fff]{{2,4}}等)\s*[\(（]({_YEAR_SPEC_PAT})[\)）]"
)


def _is_valid_author_lead(text: str) -> bool:
    """Filter out non-author capitalized lead words like 'In (2020)' or '(January, 2020)'."""
    s = (text or "").strip()
    if not s:
        return False
    m = re.match(r"^([A-Za-z\-']+)", s)
    if m and m.group(1).lower() in _NON_AUTHOR_WORDS:
        return False
    return True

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
    r"(?<![A-Za-z0-9])((?:[gnompt]\-)?(?:[A-Z][a-z]?\d*){1,6}(?:/(?:[gnompt]\-)?(?:[A-Z][a-z]?\d*){1,6})?)(?![A-Za-z0-9])"
)
_CHEM_PREFIX_RE = re.compile(r"^[gnompt]-")
_IUPAC_ELEMENTS = {
    # Period 1 (2)
    "H", "He",
    # Period 2 (8)
    "Li", "Be", "B", "C", "N", "O", "F", "Ne",
    # Period 3 (8)
    "Na", "Mg", "Al", "Si", "P", "S", "Cl", "Ar",
    # Period 4 (18)
    "K", "Ca", "Sc", "Ti", "V", "Cr", "Mn", "Fe", "Co", "Ni", "Cu", "Zn", "Ga", "Ge", "As", "Se", "Br", "Kr",
    # Period 5 (18)
    "Rb", "Sr", "Y", "Zr", "Nb", "Mo", "Tc", "Ru", "Rh", "Pd", "Ag", "Cd", "In", "Sn", "Sb", "Te", "I", "Xe",
    # Period 6 (32)
    "Cs", "Ba", "La", "Ce", "Pr", "Nd", "Pm", "Sm", "Eu", "Gd", "Tb", "Dy", "Ho", "Er", "Tm", "Yb", "Lu",
    "Hf", "Ta", "W", "Re", "Os", "Ir", "Pt", "Au", "Hg", "Tl", "Pb", "Bi", "Po", "At", "Rn",
    # Period 7 (32)
    "Fr", "Ra", "Ac", "Th", "Pa", "U", "Np", "Pu", "Am", "Cm", "Bk", "Cf", "Es", "Fm", "Md", "No", "Lr",
    "Rf", "Db", "Sg", "Bh", "Hs", "Mt", "Ds", "Rg", "Cn", "Nh", "Fl", "Mc", "Lv", "Ts", "Og",
}
_DIATOMIC_CHEMS = {"H2", "O2", "N2", "F2", "Cl2", "Br2", "I2", "O3", "S8"}
_NON_CHEM_CODES = {
    "COVID19", "SARS2", "GPT4", "GPT3", "HTTP2", "UTF8", "MP3", "MP4", "IEEE", "ISO", "R2",
    "FP16", "FP32", "BF16", "FP8", "FP4", "INT8", "INT4",
}


def _is_chemical_formula(tok: str) -> bool:
    """Distinguish genuine chemical formulas (TiO2, CO2, H2O, g-C3N4, BiVO4, Pt/TiO2) from labels/acronyms.

    Enforces a strict whitelist of all 118 IUPAC element symbols (with g-/n-/o-/m-/p-/t- prefix support)
    so AI/engineering abbreviations like ViT16, MoE8, LoRA2, CoT2 never falsely match.
    """
    if not tok or not re.search(r"\d", tok):
        return False
    if re.search(r"\d{3,}", tok):
        return False
    if tok.upper() in _NON_CHEM_CODES:
        return False
    if re.match(r"^(?:S\d+|P\d+|Fig\d+|Eq\d+|Tab\d+|U\d+|R2|H\d+|A\d+|B\d+|C\d+|T\d+)$", tok):
        return tok in _DIATOMIC_CHEMS
    if re.match(r"^[A-Z]{4,}\d+$", tok):
        return False
    if tok in _DIATOMIC_CHEMS:
        return True

    parts = tok.split("/")
    if len(parts) > 2:
        return False
    all_elems: List[str] = []
    for part in parts:
        core = _CHEM_PREFIX_RE.sub("", part)
        if not core or not re.fullmatch(r"(?:[A-Z][a-z]?\d*)+", core):
            return False
        part_elems = re.findall(r"[A-Z][a-z]?", core)
        if not part_elems or any(el not in _IUPAC_ELEMENTS for el in part_elems):
            return False
        all_elems.extend(part_elems)

    return len(all_elems) >= 2 and bool(re.search(r"[A-Za-z]\d", tok))

_INLINE_LATEX_RE = re.compile(
    r"(\$\$[^$\n]{1,300}?\$\$|(?<!\\)\$(?!\s)([^$\n]{1,200}?)(?<!\s)\$|\\\((.{1,200}?)\\\)|\\\[(.{1,300}?)\\\])"
)

_PLACEHOLDER_TOKEN_RE = re.compile(r"[\{｛]\s*v(\d+)\s*[\}｝]")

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
            re.compile(r"(?<!not\s)\b(?:only|solely|exclusively|merely)\b", re.I),
            re.compile(r"\b(?:except(?:\s+for)?|unless|restricted\s+to|limited\s+to|confined\s+to)\b", re.I),
            re.compile(r"\b(?:at\s+most|at\s+least|no\s+more\s+than|no\s+less\s+than|less\s+than|more\s+than|fewer\s+than|up\s+to)\b", re.I),
        ],
        "zh": [
            re.compile(r"仅在|仅仅|只是|仅|只|唯独|唯有|方才|专门|独有"),
            re.compile(r"除非|除了|除外|限于|局限于|仅限于|限定于"),
            re.compile(r"至多|最多|至少|最少|起码|不超过|不高于|不低于|不少于|少于|低于|高于|多于|高达|多达|以内"),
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
    """Canonicalize numeric tokens (including LaTeX/Unicode scientific notation & bare 10^k) for cross-lingual comparison."""
    s = raw.strip()
    s = s.replace(",", "").replace("−", "-").replace("–", "-").replace(" ", "")
    s = s.replace("\\times", "x").replace("×", "x").replace("X", "x")
    # Convert Unicode superscript exponents before translation so 10³ becomes 10^3 (not 103)
    s = _SUP_SEQ_RE.sub(lambda m: "^" + m.group(1).translate(_SUP_TRANS), s)
    s = re.sub(r"x10\^?\{?([\-+]?\d+)\}?", r"e\1", s)
    s = re.sub(r"^([\-+]?)10\^\{?([\-+]?\d+)\}?$", r"\g<1>1e\2", s)
    s = s.lower()
    s = re.sub(r"e\+(\d+)", r"e\1", s)
    return s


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


def _is_valid_inline_formula(full_match: str, inner: str) -> bool:
    """Distinguish genuine inline LaTeX math from prose between two currency dollar signs."""
    s = inner.strip()
    if not s:
        return False
    # Exclude bare currency amounts like $100 or $12.50
    if full_match.startswith("$") and not full_match.startswith("$$"):
        if re.match(r"^\d+(?:,\d{3})*(?:\.\d+)?$", s):
            return False
        # Exclude prose spans containing >= 4 normal words and zero math cues
        has_math_cue = bool(re.search(r"[\\_^=<>±×÷∑∫≈≤≥∞α-ωΑ-Ω]|(?:\d\s*[+\-*/]\s*\d)", s))
        prose_words = re.findall(r"\b[A-Za-z]{3,}\b", s)
        if not has_math_cue and len(prose_words) >= 3:
            return False
    return True


def extract_inline_formulas(text: str) -> List[str]:
    """Extract inline/display LaTeX formulas ($...$, $$...$$, \\(...\\), \\[...\\])."""
    if not text:
        return []
    found: List[str] = []
    for m in _INLINE_LATEX_RE.finditer(text):
        full = m.group(1)
        inner = m.group(2) or m.group(3) or m.group(4) or full.strip("$")
        if _is_valid_inline_formula(full, inner):
            found.append(full.strip())
    return _dedupe_preserve(found)


def extract_protected_tokens(text: str) -> Dict[str, List[str]]:
    """Extract numbers, units, p-values, citations, fig/table/eq refs, URLs/DOIs, chemicals, and formulas."""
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
            "inline_formulas": [],
        }

    inline_formulas = extract_inline_formulas(text)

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
        inner = m.group(1).strip()
        if not _is_valid_author_lead(inner):
            continue
        citations.append(f"({inner})")
        years = re.findall(r"(?:19|20)\d{2}[a-z]?", inner)
        citation_ids.extend(years)
    for m in _NARRATIVE_AUTHOR_YEAR_RE.finditer(masked):
        lead = m.group(1).strip()
        yr_part = m.group(2).strip()
        if not _is_valid_author_lead(lead):
            continue
        citations.append(f"{lead} ({yr_part})")
        years = re.findall(r"(?:19|20)\d{2}[a-z]?", yr_part)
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
    masked_nums = _AUTHOR_YEAR_CITE_RE.sub(lambda m: " " if _is_valid_author_lead(m.group(1)) else m.group(0), masked_nums)
    masked_nums = _NARRATIVE_AUTHOR_YEAR_RE.sub(lambda m: " " if _is_valid_author_lead(m.group(1)) else m.group(0), masked_nums)

    # P-values & R^2
    p_values = _dedupe_preserve(
        normalize_pvalue_str(m.group(1))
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

    # Mask inline LaTeX formulas from plain number/chemical parsing to avoid noisy double-alerts
    # (inline_formulas themselves are verified verbatim in audit!)
    masked_no_latex = masked_nums
    for fm in inline_formulas:
        masked_no_latex = masked_no_latex.replace(fm, " ")

    # Scientific notation numbers (including inside prose or simple math)
    sci_nums = [canonicalize_number(m.group(1)) for m in _SCI_NUM_RE.finditer(masked_nums)]

    # Chemical formulas (mask before plain numbers so H2O / TiO2 / CO2 don't emit bare digits)
    chemicals = _dedupe_preserve(
        m.group(1)
        for m in _CHEM_RE.finditer(masked_no_latex)
        if _is_chemical_formula(m.group(1))
    )
    masked_for_plain = _SCI_NUM_RE.sub(" ", masked_no_latex)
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
        "inline_formulas": inline_formulas,
    }


def build_protected_spans(text: str) -> Tuple[str, List[Dict[str, str]]]:
    """PDFMathTranslate-inspired deterministic span masker ({v0}, {v1}, ...).

    Masks verbatim-immutable spans (inline LaTeX formulas, URLs/DOIs, uncertainty+unit
    measurements, p-values, citation brackets/author-year markers, and chemical formulas)
    into ordered non-overlapping placeholders {v0}, {v1}, ... while leaving translatable
    prose and cross-lingual labels (like Fig. 1 -> 图1) natural.
    """
    if not text:
        return "", []

    # Candidate (start, end, priority, kind, raw_text)
    candidates: List[Tuple[int, int, int, str, str]] = []

    for m in _INLINE_LATEX_RE.finditer(text):
        full = m.group(1)
        inner = m.group(2) or m.group(3) or m.group(4) or full.strip("$")
        if _is_valid_inline_formula(full, inner):
            candidates.append((m.start(1), m.end(1), 0, "formula", full))

    for m in _URL_DOI_RE.finditer(text):
        raw = m.group(1).rstrip(".,;:")
        end = m.start(1) + len(raw)
        candidates.append((m.start(1), end, 1, "url_doi", raw))

    for m in _UNCERTAINTY_WITH_UNIT_RE.finditer(text):
        candidates.append((m.start(1), m.end(1), 2, "uncertainty", m.group(1)))

    for m in _PVALUE_RE.finditer(text):
        candidates.append((m.start(1), m.end(1), 3, "pvalue", m.group(1)))

    for m in _BRACKET_CITE_RE.finditer(text):
        candidates.append((m.start(0), m.end(0), 4, "citation", m.group(0)))

    for m in _AUTHOR_YEAR_CITE_RE.finditer(text):
        if _is_valid_author_lead(m.group(1)):
            candidates.append((m.start(0), m.end(0), 4, "citation", m.group(0)))

    for m in _CHEM_RE.finditer(text):
        tok = m.group(1)
        if _is_chemical_formula(tok):
            candidates.append((m.start(1), m.end(1), 5, "chemical", tok))

    if not candidates:
        return text, []

    # Resolve overlaps: highest priority first, then longest span, then earliest start
    candidates.sort(key=lambda c: (c[2], -(c[1] - c[0]), c[0]))
    accepted: List[Tuple[int, int, str, str]] = []
    for start, end, _prio, kind, raw in candidates:
        if any(not (end <= a_s or start >= a_e) for a_s, a_e, _, _ in accepted):
            continue
        accepted.append((start, end, kind, raw))

    # Order left-to-right for readable {v0}, {v1}, ...
    accepted.sort(key=lambda item: item[0])

    spans: List[Dict[str, str]] = []
    out_parts: List[str] = []
    cursor = 0
    for idx, (start, end, kind, raw) in enumerate(accepted):
        pid = f"{{v{idx}}}"
        out_parts.append(text[cursor:start])
        out_parts.append(pid)
        cursor = end
        spans.append({"id": pid, "kind": kind, "text": raw})
    out_parts.append(text[cursor:])
    return "".join(out_parts), spans


def restore_protected_spans(
    text: str,
    spans: Sequence[Dict[str, str]],
) -> Tuple[str, List[str], List[str]]:
    """Restore {v0}/{v1} placeholders back to exact verbatim source spans.

    If `text` uses no {vN} placeholders (direct translation mode), returns `(text, [], [])`.
    If `text` uses one or more {vN} placeholders, restores all valid ones and reports any
    dropped placeholders (whose verbatim text is also absent) or unknown placeholder IDs.
    """
    if not text or not spans:
        return text, [], []

    found_nums = _PLACEHOLDER_TOKEN_RE.findall(text)
    if not found_nums:
        return text, [], []

    span_by_id = {sp["id"]: sp["text"] for sp in spans if sp.get("id") and "text" in sp}
    unknown: List[str] = []
    used_ids: set[str] = set()

    def _repl(match: re.Match) -> str:
        pid = f"{{v{match.group(1)}}}"
        if pid in span_by_id:
            used_ids.add(pid)
            return span_by_id[pid]
        unknown.append(pid)
        return match.group(0)

    restored = _PLACEHOLDER_TOKEN_RE.sub(_repl, text)

    missing: List[str] = []
    for sp in spans:
        pid = sp.get("id", "")
        raw = sp.get("text", "")
        if pid and pid not in used_ids:
            # Allow translator to have written the verbatim span directly instead of {vN}
            if raw and raw not in restored and re.sub(r"\s+", "", raw) not in re.sub(r"\s+", "", restored):
                missing.append(f"{pid} ({raw})")

    return restored, _dedupe_preserve(missing), _dedupe_preserve(unknown)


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


def extract_custom_output_requests(case_data: Optional[Dict[str, Any]], task_text: str) -> List[str]:
    """Detect explicit output filenames requested under /app/output or by filename in case/task."""
    requested: List[str] = []
    combined = json.dumps(case_data or {}, ensure_ascii=False) + "\n" + (task_text or "")

    # Look for /app/output/<filename> or explicit output file paths
    for m in re.finditer(r"(?:/app/output/|output/)([A-Za-z0-9_\-./]+\.(?:md|json|csv|tsv|txt|docx|html))", combined, re.I):
        rel = m.group(1).strip().lstrip("/")
        if rel and rel != "result.json":
            requested.append(rel)

    # Check explicit output_files / deliverable_files fields in case.json
    if isinstance(case_data, dict):
        for key in ("output_files", "expected_files", "required_files", "deliverable_files"):
            val = case_data.get(key)
            if isinstance(val, list):
                for item in val:
                    if isinstance(item, str) and item.strip():
                        name = Path(item.strip()).name if "/app/output/" in item else item.strip()
                        if name and name != "result.json":
                            requested.append(name)

    return _dedupe_preserve(requested)


_PLACEHOLDER_SENTINELS = {
    "TBD", "TODO", "FIXME", "TBA", "N/A", "NA", "<FILL>", "STRING", "STR", "TEXT",
    "NONE", "NULL", "NIL", "BOOLEAN", "BOOL", "NUMBER", "INT", "INTEGER",
    "FLOAT", "OBJECT", "ARRAY", "LIST", "DICT", "JSON", "MARKDOWN", "PATH",
    "FILE", "FILEPATH", "URL", "ANY", "PLACEHOLDER", "EMPTY", "PENDING",
    "UNFILLED", "待填", "待补充", "占位符", "字符串", "文本", "列表", "对象",
    "布尔值", "路径",
}

_EN_TEMPLATE_PREFIX_RE = re.compile(
    r"^(?:(?:brief|short|concise)\s+)?(?:path\s+to|file\s+path\s+(?:to|for|of)|list\s+of|array\s+of|dict\s+of|map\s+of|"
    r"object\s+containing|summary\s+of|description\s+of|boolean\s+(?:indicating|flag)|"
    r"string\s+(?:indicating|describing)|optional\s+|required\s+|enter\s+|insert\s+|fill\s+in\s+)",
    re.IGNORECASE,
)

_EN_TEMPLATE_DESC_RE = re.compile(
    r"\b(?:bilingual|markdown|glossary|terminology|term|verification|audit|quality|"
    r"manual\s+review|missing\s+information|parse|case|output|translation|translated|"
    r"evidence|provenance|uncertainty|change|deliverable|artifact)\b.*"
    r"\b(?:translation|text|markdown|json|path|file|list|table|entries|items|report|"
    r"summary|metrics|status|object|dict|array|pairs|units|flag|boolean|checklist|"
    r"map|result|records|log|string|value|field|output)\b",
    re.IGNORECASE,
)

_EN_FINITE_PROSE_RE = re.compile(
    r"\b(?:is|are|was|were|has|have|had|achieved|yielded|observed|measured|translated|verified|found|showed)\b",
    re.IGNORECASE,
)

_ZH_TEMPLATE_TOPIC_RE = re.compile(
    r"(?:术语|词汇|双语|翻译|译文|核验|审计|质量|复核|审核|人工|缺失|不确定|解析|任务|输出|交付|证据|溯源|变更|修改|Markdown|JSON|CSV)",
    re.IGNORECASE,
)
_ZH_TEMPLATE_TYPE_RE = re.compile(
    r"(?:列表|路径|文件路径|对象|字典|数组|文本|字符串|布尔值|标志|表格|对照表|报告|摘要|状态|说明|清单|条目|字段|结果|映射)$"
)

_CONTRACT_SCHEMA_META_KEYS = {
    "required", "required_fields", "properties", "fields",
    "$schema", "title", "description", "additionalProperties",
}

_VALID_EMPTY_LIST_FIELDS = {
    "uncertainty", "uncertainties", "change_records", "change_log", "revisions",
    "warnings", "limitations", "issues", "missing_information",
    "manual_review", "review_items", "citations",
}

_GLOSSARY_LIST_FIELDS = {
    "glossary", "terminology", "terminology_table", "glossary_table",
    "term_table", "terms", "locked_terms",
}


def _is_strict_sentinel_str(val: str) -> bool:
    """Return True only for unambiguous placeholder sentinels (TBD/TODO/FIXME/<...>/{{...}}/a|b/type names)."""
    s = val.strip()
    if not s:
        return False
    # Preserve chemical element symbol "Na" (sodium) while catching uppercase "NA" / "N/A"
    if s == "Na":
        return False
    if s.upper() in _PLACEHOLDER_SENTINELS:
        return True
    if s in ("...", "…", "……", "---"):
        return True
    if re.fullmatch(r"<[^<>]{1,120}>", s):
        return True
    if re.fullmatch(r"\{\{[^{}]{1,120}\}\}", s):
        return True
    if re.fullmatch(r"\[(?:TODO|TBD|FIXME|FILL|PLACEHOLDER|STRING|待填|待补充)[^\]]*\]", s, re.I):
        return True
    # Pipe-delimited enum spec (e.g. "completed|partial|blocked"), excluding Markdown table rows "| a | b |"
    if "|" in s and not s.startswith("|") and not s.endswith("|") and len(s) <= 160:
        parts = [p.strip() for p in s.split("|")]
        if len(parts) >= 2 and all(
            0 < len(p) <= 32 and re.fullmatch(r"[A-Za-z0-9_\u4e00-\u9fff\- ]+", p)
            for p in parts
        ):
            return True
    return False


def _contains_strict_sentinel(val: Any) -> bool:
    """Recursively detect any explicit placeholder sentinel string inside nested containers."""
    if isinstance(val, str):
        return _is_strict_sentinel_str(val)
    if isinstance(val, list):
        return any(_contains_strict_sentinel(item) for item in val)
    if isinstance(val, dict):
        return any(_contains_strict_sentinel(v) for v in val.values())
    return False


def _is_strict_placeholder_value(val: Any) -> bool:
    """Strictly detect unfilled values or explicit placeholder sentinels without flagging real prose.

    For non-empty lists, flags if ANY element is a strict placeholder (e.g. ['real entry', 'TBD']).
    For non-empty dicts, flags if ANY nested value contains an explicit sentinel (e.g. {'ok': 'real', 'missing': 'TBD'})
    or if ALL values are empty/strict placeholders (e.g. {'a': None, 'b': ''}).
    """
    if val is None:
        return True
    if isinstance(val, bool):
        return False
    if isinstance(val, (int, float)):
        return False
    if isinstance(val, str):
        s = val.strip()
        if not s:
            return True
        return _is_strict_sentinel_str(s)
    if isinstance(val, list):
        if not val:
            return True
        return any(_is_strict_placeholder_value(item) for item in val)
    if isinstance(val, dict):
        if not val:
            return True
        if _contains_strict_sentinel(val):
            return True
        return all(_is_strict_placeholder_value(v) for v in val.values())
    return False


def _is_placeholder_value(val: Any) -> bool:
    """Detect template defaults (strict sentinels + EN/ZH schema descriptions) on case.json output_contract.

    Intended ONLY for inspecting `case.json` template defaults—never triggered standalone on Agent prose.
    """
    if _is_strict_placeholder_value(val):
        return True
    if isinstance(val, list):
        return all(_is_placeholder_value(item) for item in val)
    if isinstance(val, dict):
        return all(_is_placeholder_value(v) for v in val.values())
    if isinstance(val, str):
        s = val.strip()
        # Never treat concrete filesystem paths, digits/measurements, or hyphen/underscore evaluator slugs as placeholders
        if s.startswith("/") or re.match(r"^[A-Za-z]:[\\/]", s):
            return False
        if re.fullmatch(r"[A-Za-z0-9]+(?:[-_][A-Za-z0-9]+)+", s):
            return False
        if re.search(r"\d", s) or "=" in s or "%" in s:
            return False
        # EN descriptive schema template strings (e.g. "bilingual markdown translation", "Brief summary of translation")
        if len(s) <= 120 and not re.search(r"[\u4e00-\u9fff]", s):
            clean_en = s.rstrip(".")
            if _EN_TEMPLATE_PREFIX_RE.match(clean_en):
                return True
            words = re.findall(r"[A-Za-z]+", clean_en)
            if 2 <= len(words) <= 9 and _EN_TEMPLATE_DESC_RE.search(clean_en) and not _EN_FINITE_PROSE_RE.search(clean_en):
                return True
        # ZH descriptive schema template strings (e.g. "术语表列表", "双语对照翻译文本", "翻译质量核验报告")
        if len(s) <= 40 and re.search(r"[\u4e00-\u9fff]", s):
            if "。" not in s and "：" not in s and ":" not in s:
                if _ZH_TEMPLATE_TOPIC_RE.search(s) and _ZH_TEMPLATE_TYPE_RE.search(s):
                    return True
    return False


def _get_contract_default_val(contract: Any, field_name: str) -> Any:
    if isinstance(contract, dict) and field_name in contract and field_name not in _CONTRACT_SCHEMA_META_KEYS:
        return contract[field_name]
    return None


def _has_contract_placeholder_leak(val: Any, default_val: Any = None) -> bool:
    """Two-tier leak check: strict sentinels anywhere, or unchanged case.json template defaults."""
    if _is_strict_placeholder_value(val):
        return True
    if default_val is not None:
        if val == default_val and _is_placeholder_value(default_val):
            return True
        if isinstance(val, dict) and isinstance(default_val, dict):
            for k, dv in default_val.items():
                if k in val and _has_contract_placeholder_leak(val[k], dv):
                    return True
        elif isinstance(val, list) and isinstance(default_val, list):
            if len(default_val) == 1 and isinstance(default_val[0], (dict, str)):
                for item in val:
                    if _has_contract_placeholder_leak(item, default_val[0]):
                        return True
    return False


def _choose_typed_alias(template_val: Any, options: Dict[str, Any]) -> Any:
    """Pick list/dict/str/bool representation matching the output_contract placeholder type."""
    if isinstance(template_val, bool) and "bool" in options and options["bool"] is not None:
        return options["bool"]
    if isinstance(template_val, list) and "list" in options and options["list"] is not None:
        return options["list"]
    if isinstance(template_val, dict) and "dict" in options and options["dict"] is not None:
        return options["dict"]
    if isinstance(template_val, str) and "str" in options and options["str"] is not None:
        return options["str"]
    for pref in ("default", "bool", "str", "dict", "list"):
        if pref in options and options[pref] is not None:
            return options[pref]
    return None


def _extract_contract_declared_fields(output_contract: Any) -> List[str]:
    """Extract all concrete data field names declared by dict-shaped, schema-shaped, or list-shaped output_contract."""
    declared: List[str] = []
    if isinstance(output_contract, list):
        for item in output_contract:
            if isinstance(item, str) and item.strip():
                declared.append(item.strip())
            elif isinstance(item, dict):
                fname = item.get("name") or item.get("field")
                if isinstance(fname, str) and fname.strip():
                    declared.append(fname.strip())
    elif isinstance(output_contract, dict):
        is_schema = any(k in output_contract for k in ("properties", "fields", "required", "required_fields", "$schema"))
        meta_skip = set(_CONTRACT_SCHEMA_META_KEYS)
        if is_schema:
            meta_skip.add("type")
        for k in output_contract.keys():
            if isinstance(k, str) and k not in meta_skip:
                declared.append(k)
        for holder in ("properties", "fields"):
            props = output_contract.get(holder)
            if isinstance(props, dict):
                for fname in props.keys():
                    if isinstance(fname, str) and fname.strip():
                        declared.append(fname.strip())
        for req_key in ("required_fields", "required"):
            req_list = output_contract.get(req_key)
            if isinstance(req_list, list):
                for fname in req_list:
                    if isinstance(fname, str) and fname.strip():
                        declared.append(fname.strip())
    return _dedupe_preserve(declared)


def find_contract_placeholder_leaks(
    payload: Dict[str, Any],
    output_contract: Any = None,
) -> List[str]:
    """Detect any unresolved template placeholders remaining on contract-declared fields.

    Distinguishes legitimately empty lists (e.g. uncertainty: [], change_records: [], warnings: [])
    from unfilled placeholders (None, '', ['string'], [{}], 'TBD', 'completed|partial|blocked', etc.),
    and never flags real literal evaluation tokens (e.g. 'preserve-me-exact', 'keep-exact-v2').
    """
    if not isinstance(payload, dict):
        return []
    contract = output_contract if output_contract is not None else payload.get("output_contract")
    declared = _extract_contract_declared_fields(contract)
    if not declared:
        return []

    leaks: List[str] = []
    has_zero_locked_terms = (
        isinstance(payload.get("glossary_summary"), dict)
        and payload["glossary_summary"].get("locked_terms") == []
    )
    for field_name in declared:
        if field_name not in payload:
            leaks.append(field_name)
            continue
        val = payload[field_name]
        low_name = field_name.lower()
        # Allow legitimately empty lists for audit/review/uncertainty/change fields (and empty glossary when 0 terms exist)
        if val == []:
            if low_name in _VALID_EMPTY_LIST_FIELDS:
                continue
            if low_name in _GLOSSARY_LIST_FIELDS and has_zero_locked_terms:
                continue
        default_val = _get_contract_default_val(contract, field_name)
        if _has_contract_placeholder_leak(val, default_val):
            leaks.append(field_name)
    return _dedupe_preserve(leaks)


def preserve_output_contract(
    case_data: Optional[Dict[str, Any]],
    payload: Dict[str, Any],
    contract_values: Optional[Dict[str, Any]] = None,
    alias_context: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Build final result.json preserving ALL original output_contract fields and case_id.

    Rules:
    - Never drop any key declared in case.json['output_contract'] (dict, list, required, required_fields, properties/fields).
    - Auto-map semantic contract aliases (type-aware: list/dict/str/bool) so no contract field
      is left null/empty/placeholder when real pipeline data exists.
    - Apply explicit `--contract-values` overrides cleanly so task-specific answers land exact.
    - Preserve literal non-placeholder evaluator tokens untouched.
    - Always preserve exact case_id from case.json and honest status/sources/uncertainty/change_records.
    """
    result: Dict[str, Any] = {}
    case_data = case_data or {}
    contract = case_data.get("output_contract")
    contract_templates: Dict[str, Any] = {}

    if isinstance(contract, list):
        for item in contract:
            if isinstance(item, str) and item.strip():
                fname = item.strip()
                if fname not in result:
                    result[fname] = None
                    contract_templates[fname] = None
            elif isinstance(item, dict):
                fname = item.get("name") or item.get("field")
                if isinstance(fname, str) and fname.strip() and fname.strip() not in result:
                    st = str(item.get("type", "")).lower()
                    t_hint: Any = [] if st == "array" else ({} if st == "object" else ("" if st == "string" else None))
                    result[fname.strip()] = copy.deepcopy(t_hint)
                    contract_templates[fname.strip()] = copy.deepcopy(t_hint)
    elif isinstance(contract, dict):
        for k, v in contract.items():
            result[k] = copy.deepcopy(v)
            contract_templates[k] = copy.deepcopy(v)
        # Parse properties/fields first so declared JSON Schema types are preserved before required defaults
        for schema_holder in ("properties", "fields"):
            props = contract.get(schema_holder)
            if isinstance(props, dict):
                for field_name, spec in props.items():
                    if isinstance(field_name, str) and field_name not in result:
                        t_hint = None
                        if isinstance(spec, dict):
                            st = str(spec.get("type", "")).lower()
                            t_hint = [] if st == "array" else ({} if st == "object" else ("" if st == "string" else None))
                        result[field_name] = copy.deepcopy(t_hint)
                        contract_templates[field_name] = copy.deepcopy(t_hint)
        for req_key in ("required_fields", "required"):
            req_fields = contract.get(req_key)
            if isinstance(req_fields, list):
                for field_name in req_fields:
                    if isinstance(field_name, str) and field_name not in result:
                        result[field_name] = None
                        contract_templates[field_name] = None

    # Merge payload fields (concrete pipeline outputs override template placeholders)
    for k, v in payload.items():
        if k == "output_contract" and isinstance(contract, (dict, list)):
            result[k] = copy.deepcopy(contract)
        else:
            result[k] = copy.deepcopy(v)

    # Type-aware semantic alias mapping for all declared contract fields still empty/null/placeholder
    ctx = alias_context or {}
    deliv = payload.get("deliverables") or {}
    bilingual_md = deliv.get("bilingual_markdown")
    bilingual_json = deliv.get("bilingual_json")
    glossary_md = deliv.get("glossary_markdown")
    checklist_md = deliv.get("manual_review_checklist")
    audit_md = deliv.get("audit_report_markdown")
    summary_text = payload.get("summary")
    audit_metrics = payload.get("audit_metrics")
    verification_obj = payload.get("verification")
    glossary_summary = payload.get("glossary_summary")
    sources_val = payload.get("sources") or []
    uncertainty_val = payload.get("uncertainty") or []
    missing_info_val = payload.get("missing_information")
    if missing_info_val is None:
        missing_info_val = uncertainty_val
    changes_val = payload.get("change_records") or []
    compact_pairs = ctx.get("compact_bilingual_pairs")
    glossary_list = ctx.get("glossary_list")
    manual_review_list = ctx.get("manual_review_list")
    evidence_list = ctx.get("evidence_list") or sources_val
    parse_status_val = payload.get("parse_status")
    case_status_val = payload.get("case_status") or payload.get("status")
    needs_human_review_val = ctx.get("needs_human_review")
    if needs_human_review_val is None:
        needs_human_review_val = bool(manual_review_list or uncertainty_val or case_status_val != "completed")
    verif_passed_val = (
        verification_obj.get("status") == "pass"
        if isinstance(verification_obj, dict) and "status" in verification_obj
        else (
            bool(audit_metrics.get("passed"))
            if isinstance(audit_metrics, dict) and "passed" in audit_metrics
            else (case_status_val == "completed")
        )
    )

    semantic_aliases: Dict[str, Dict[str, Any]] = {
        "translation": {
            "str": bilingual_md or summary_text,
            "list": compact_pairs,
            "dict": {"file": bilingual_md, "json": bilingual_json, "summary": summary_text},
            "default": bilingual_md or summary_text,
        },
        "bilingual_translation": {
            "str": bilingual_md,
            "list": compact_pairs,
            "dict": {"markdown": bilingual_md, "json": bilingual_json, "summary": summary_text},
            "default": bilingual_md,
        },
        "bilingual": {
            "str": bilingual_md,
            "list": compact_pairs,
            "dict": {"markdown": bilingual_md, "json": bilingual_json, "summary": summary_text},
            "default": bilingual_md,
        },
        "translation_result": {
            "str": bilingual_md or summary_text,
            "list": compact_pairs,
            "dict": {"markdown": bilingual_md, "json": bilingual_json, "summary": summary_text},
            "default": bilingual_md or summary_text,
        },
        "translated_text": {"str": bilingual_md or summary_text, "default": bilingual_md or summary_text},
        "translated_document": {"str": bilingual_md or summary_text, "default": bilingual_md or summary_text},
        "bilingual_pairs": {"list": compact_pairs, "str": bilingual_json or bilingual_md, "default": compact_pairs},
        "bilingual_units": {"list": compact_pairs, "str": bilingual_json or bilingual_md, "default": compact_pairs},
        "segments": {"list": compact_pairs, "str": bilingual_json or bilingual_md, "default": compact_pairs},
        "paragraphs": {"list": compact_pairs, "str": bilingual_json or bilingual_md, "default": compact_pairs},
        "aligned_units": {"list": compact_pairs, "str": bilingual_json or bilingual_md, "default": compact_pairs},
        "translations": {"list": compact_pairs, "str": bilingual_json or bilingual_md, "default": compact_pairs},
        "alignment": {
            "list": compact_pairs,
            "dict": {"file": bilingual_json or bilingual_md, "unit_summary": payload.get("unit_summary")},
            "str": bilingual_json or bilingual_md,
            "default": {"file": bilingual_json or bilingual_md, "unit_summary": payload.get("unit_summary")},
        },
        "glossary": {
            "dict": glossary_summary,
            "list": glossary_list,
            "str": glossary_md,
            "default": glossary_summary,
        },
        "terminology": {
            "dict": glossary_summary,
            "list": glossary_list,
            "str": glossary_md,
            "default": glossary_summary,
        },
        "terminology_table": {
            "list": glossary_list,
            "dict": glossary_summary,
            "str": glossary_md,
            "default": glossary_list,
        },
        "glossary_table": {
            "list": glossary_list,
            "dict": glossary_summary,
            "str": glossary_md,
            "default": glossary_list,
        },
        "term_table": {
            "list": glossary_list,
            "dict": glossary_summary,
            "str": glossary_md,
            "default": glossary_list,
        },
        "terms": {"list": glossary_list, "dict": glossary_summary, "str": glossary_md, "default": glossary_list},
        "locked_terms": {"list": glossary_list, "dict": glossary_summary, "default": glossary_list},
        "quality_report": {"dict": audit_metrics, "str": audit_md, "default": audit_metrics},
        "audit": {"dict": audit_metrics, "str": audit_md, "default": audit_metrics},
        "audit_report": {"dict": audit_metrics, "str": audit_md, "default": audit_metrics},
        "audit_summary": {"dict": audit_metrics, "str": audit_md or summary_text, "default": audit_metrics},
        "quality_metrics": {"dict": audit_metrics, "default": audit_metrics},
        "verification": {"dict": verification_obj or audit_metrics, "str": audit_md, "default": verification_obj or audit_metrics},
        "verification_report": {"dict": verification_obj or audit_metrics, "str": audit_md, "default": verification_obj or audit_metrics},
        "verification_passed": {"bool": verif_passed_val, "default": verif_passed_val},
        "verified": {"bool": verif_passed_val, "default": verif_passed_val},
        "passed": {"bool": verif_passed_val, "default": verif_passed_val},
        "audit_passed": {"bool": verif_passed_val, "default": verif_passed_val},
        "audit_clean": {"bool": verif_passed_val, "default": verif_passed_val},
        "needs_human_review": {"bool": needs_human_review_val, "default": needs_human_review_val},
        "parse_status": {"str": parse_status_val, "default": parse_status_val},
        "case_status": {"str": case_status_val, "default": case_status_val},
        "manual_review": {
            "list": manual_review_list,
            "str": checklist_md,
            "dict": {"checklist": checklist_md, "items": manual_review_list or []},
            "default": checklist_md,
        },
        "review_checklist": {"str": checklist_md, "list": manual_review_list, "default": checklist_md},
        "manual_review_checklist": {"str": checklist_md, "list": manual_review_list, "default": checklist_md},
        "review_items": {"list": manual_review_list, "str": checklist_md, "default": manual_review_list},
        "deliverables": {"dict": deliv, "list": list(deliv.values()), "default": deliv},
        "artifacts": {"dict": deliv, "list": list(deliv.values()), "default": deliv},
        "output_files": {"list": list(deliv.values()), "dict": deliv, "default": list(deliv.values())},
        "summary": {"str": summary_text, "default": summary_text},
        "overview": {"str": summary_text, "default": summary_text},
        "answer": {"str": summary_text, "default": summary_text},
        "result": {"str": summary_text, "dict": {"summary": summary_text, "deliverables": deliv}, "default": summary_text},
        "warnings": {"list": uncertainty_val, "default": uncertainty_val},
        "uncertainties": {"list": uncertainty_val, "default": uncertainty_val},
        "limitations": {"list": uncertainty_val, "default": uncertainty_val},
        "issues": {"list": uncertainty_val, "default": uncertainty_val},
        "missing_information": {
            "list": missing_info_val,
            "str": "; ".join(str(x.get("detail", "")) for x in missing_info_val[:5]) if missing_info_val else "No missing information",
            "default": missing_info_val,
        },
        "evidence": {"list": evidence_list, "default": evidence_list},
        "evidence_map": {
            "list": evidence_list,
            "dict": {"anchor_samples": evidence_list, "sources": sources_val},
            "default": evidence_list,
        },
        "document_structure": {
            "dict": payload.get("document_structure"),
            "default": payload.get("document_structure"),
        },
        "provenance": {"list": sources_val, "default": sources_val},
        "citations": {"list": evidence_list, "default": evidence_list},
        "change_log": {"list": changes_val, "default": changes_val},
        "revisions": {"list": changes_val, "default": changes_val},
    }

    for field_name, tmpl_val in contract_templates.items():
        cur_val = result.get(field_name)
        if not (_is_strict_placeholder_value(cur_val) or (cur_val == tmpl_val and _is_placeholder_value(tmpl_val))):
            continue
        alias_opts = semantic_aliases.get(field_name) or semantic_aliases.get(field_name.lower())
        if alias_opts:
            chosen = _choose_typed_alias(tmpl_val, alias_opts)
            if chosen is not None:
                result[field_name] = copy.deepcopy(chosen)

    # Apply explicit Agent-supplied --contract-values overrides (highest priority for domain fields)
    if isinstance(contract_values, dict):
        for k, v in contract_values.items():
            if k != "case_id":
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
    result.setdefault("missing_information", [])
    result.setdefault("change_records", [])

    return result
