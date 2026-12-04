#!/usr/bin/env python3
"""Shared utilities for Reference and Citation Management skill scripts."""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import datetime
import difflib
import hashlib
import importlib.util
import json
import os
import platform
import re
import shutil
import tempfile
import unicodedata
from pathlib import Path, PureWindowsPath
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple

SKILL_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = Path(__file__).resolve().parent
SCHEMAS_DIR = SKILL_ROOT / "schemas"
REFERENCES_DIR = SKILL_ROOT / "references"

# Common Chinese surnames -> Pinyin (used strictly as a supporting signal for
# bilingual CN/EN matching and pinyin-based author-year sorting).
CJK_SURNAME_PINYIN: Dict[str, str] = {
    "王": "wang", "李": "li", "张": "zhang", "刘": "liu", "陈": "chen",
    "杨": "yang", "赵": "zhao", "黄": "huang", "周": "zhou", "吴": "wu",
    "徐": "xu", "孙": "sun", "胡": "hu", "朱": "zhu", "高": "gao",
    "林": "lin", "何": "he", "郭": "guo", "马": "ma", "罗": "luo",
    "梁": "liang", "宋": "song", "郑": "zheng", "谢": "xie", "韩": "han",
    "唐": "tang", "冯": "feng", "于": "yu", "董": "dong", "萧": "xiao",
    "程": "cheng", "曹": "cao", "袁": "yuan", "邓": "deng", "许": "xu",
    "傅": "fu", "沈": "shen", "曾": "zeng", "彭": "peng", "吕": "lv",
    "苏": "su", "卢": "lu", "蒋": "jiang", "蔡": "cai", "贾": "jia",
    "丁": "ding", "魏": "wei", "薛": "xue", "叶": "ye", "阎": "yan",
    "余": "yu", "潘": "pan", "杜": "du", "戴": "dai", "夏": "xia",
    "钟": "zhong", "汪": "wang", "田": "tian", "任": "ren", "姜": "jiang",
    "范": "fan", "方": "fang", "石": "shi", "姚": "yao", "谭": "tan",
    "廖": "liao", "邹": "zou", "熊": "xiong", "金": "jin", "陆": "lu",
    "郝": "hao", "孔": "kong", "白": "bai", "崔": "cui", "康": "kang",
    "毛": "mao", "邱": "qiu", "秦": "qin", "江": "jiang", "史": "shi",
    "顾": "gu", "侯": "hou", "邵": "shao", "孟": "meng", "龙": "long",
    "万": "wan", "段": "duan", "雷": "lei", "钱": "qian", "汤": "tang",
    "尹": "yin", "黎": "li", "易": "yi", "常": "chang", "武": "wu",
    "乔": "qiao", "贺": "he", "赖": "lai", "龚": "gong", "文": "wen",
    "欧阳": "ouyang", "司马": "sima", "上官": "shangguan", "诸葛": "zhuge",
    "东方": "dongfang", "端木": "duanmu",
}

COMPOUND_SURNAME_PARTICLES: Set[str] = {
    "van", "von", "de", "del", "della", "der", "den", "di", "da", "du",
    "la", "le", "el", "al", "st", "st.", "bin", "ibn", "mac", "mc", "o'",
}

STOPWORDS_EN: Set[str] = {
    "a", "an", "the", "of", "in", "on", "for", "to", "and", "or", "with",
    "by", "from", "at", "as", "is", "are", "was", "were", "be", "via",
    "using", "based", "toward", "towards", "into", "over", "under", "study",
}

CANONICAL_TYPE_MAP: Dict[str, str] = {
    # Canonical names
    "journal_article": "journal_article",
    "conference_paper": "conference_paper",
    "book": "book",
    "book_chapter": "book_chapter",
    "thesis": "thesis",
    "report": "report",
    "standard": "standard",
    "patent": "patent",
    "preprint": "preprint",
    "webpage": "webpage",
    "newspaper": "newspaper",
    "other": "other",
    # BibTeX
    "article": "journal_article",
    "inproceedings": "conference_paper",
    "conference": "conference_paper",
    "proceedings": "conference_paper",
    "incollection": "book_chapter",
    "inbook": "book_chapter",
    "phdthesis": "thesis",
    "mastersthesis": "thesis",
    "techreport": "report",
    "online": "webpage",
    "electronic": "webpage",
    "misc": "other",
    "unpublished": "preprint",
    # RIS
    "jour": "journal_article",
    "ejour": "journal_article",
    "conf": "conference_paper",
    "cpaper": "conference_paper",
    "chap": "book_chapter",
    "thes": "thesis",
    "rprt": "report",
    "std": "standard",
    "pat": "patent",
    "elec": "webpage",
    "news": "newspaper",
    "gen": "other",
    # ENW / CNKI
    "journal article": "journal_article",
    "journal": "journal_article",
    "期刊": "journal_article",
    "conference paper": "conference_paper",
    "conference proceedings": "conference_paper",
    "会议": "conference_paper",
    "book section": "book_chapter",
    "edited book": "book",
    "图书": "book",
    "dissertation": "thesis",
    "硕士": "thesis",
    "博士": "thesis",
    "学位论文": "thesis",
    "technical report": "report",
    "报告": "report",
    "标准": "standard",
    "专利": "patent",
    "web page": "webpage",
    "electronic article": "preprint",
    "newspaper article": "newspaper",
    "报纸": "newspaper",
    # CSL-JSON
    "article-journal": "journal_article",
    "article-magazine": "journal_article",
    "paper-conference": "conference_paper",
    "chapter": "book_chapter",
    "manuscript": "preprint",
    "article": "journal_article",
    # GB/T 7714 codes
    "j": "journal_article",
    "j/ol": "journal_article",
    "c": "conference_paper",
    "c/ol": "conference_paper",
    "m": "book",
    "m/ol": "book",
    "d": "thesis",
    "d/ol": "thesis",
    "r": "report",
    "r/ol": "report",
    "s": "standard",
    "s/ol": "standard",
    "p": "patent",
    "p/ol": "patent",
    "eb/ol": "webpage",
    "n": "newspaper",
    "z": "other",
}

GBT_TYPE_CODE: Dict[str, str] = {
    "journal_article": "J",
    "conference_paper": "C",
    "book": "M",
    "book_chapter": "M",
    "thesis": "D",
    "report": "R",
    "standard": "S",
    "patent": "P",
    "preprint": "EB/OL",
    "webpage": "EB/OL",
    "newspaper": "N",
    "other": "Z",
}

BIBTEX_TYPE_MAP: Dict[str, str] = {
    "journal_article": "article",
    "conference_paper": "inproceedings",
    "book": "book",
    "book_chapter": "incollection",
    "thesis": "phdthesis",
    "report": "techreport",
    "standard": "misc",
    "patent": "misc",
    "preprint": "misc",
    "webpage": "misc",
    "newspaper": "article",
    "other": "misc",
}

RIS_TYPE_MAP: Dict[str, str] = {
    "journal_article": "JOUR",
    "conference_paper": "CPAPER",
    "book": "BOOK",
    "book_chapter": "CHAP",
    "thesis": "THES",
    "report": "RPRT",
    "standard": "STD",
    "patent": "PAT",
    "preprint": "GEN",
    "webpage": "ELEC",
    "newspaper": "NEWS",
    "other": "GEN",
}

CSL_TYPE_MAP: Dict[str, str] = {
    "journal_article": "article-journal",
    "conference_paper": "paper-conference",
    "book": "book",
    "book_chapter": "chapter",
    "thesis": "thesis",
    "report": "report",
    "standard": "standard",
    "patent": "patent",
    "preprint": "article",
    "webpage": "webpage",
    "newspaper": "article-newspaper",
    "other": "document",
}

PREPRINT_VENUES: Tuple[str, ...] = (
    "arxiv", "biorxiv", "medrxiv", "chemrxiv", "ssrn", "preprint",
    "research square", "chinaxiv", "osf preprints", "techrxiv", "eartharxiv",
    "engrxiv", "psyarxiv", "socarxiv", "authorea",
)

PREPRINT_DOI_PREFIXES: Tuple[str, ...] = (
    "10.48550/arxiv.",
    "10.1101/",
    "10.21203/rs.",
    "10.2139/ssrn.",
    "10.26434/chemrxiv",
    "10.31219/osf.io",
    "10.36227/techrxiv",
    "10.20944/preprints",
    "10.22541/au.",
)

TWO_LETTER_SURNAMES: Set[str] = {
    "li", "wu", "he", "xu", "ma", "yu", "hu", "lu", "fu", "su", "ye", "du",
    "gu", "ni", "qi", "ke", "ge", "ji", "bu", "an", "ai", "ba", "bi", "bo",
    "de", "di", "do", "ha", "ho", "im", "ko", "le", "lo", "mo", "na", "ng",
    "oh", "ou", "pi", "po", "pu", "qu", "si", "tu", "vi", "yi", "ze", "lv",
}

PLACEHOLDER_PATTERNS: Tuple[re.Pattern[str], ...] = (
    re.compile(r"\b(?:tbd|todo|placeholder|lorem\s+ipsum|fake\s+paper|dummy\s+ref|hallucinated)\b", re.I),
    re.compile(r"^10\.(?:0000|1234|9999|xxxx)/", re.I),
    re.compile(r"\b(?:xxxx|0000-0000|fake[-_]?doi|invalid[-_]?doi|example\.doi)\b", re.I),
    re.compile(r"(?:待补充|占位文献|测试文献|编造文献|虚假文献|伪造文献)"),
)

LATEX_ACCENT_MAP: Dict[str, str] = {
    r"{\'a}": "á", r"{\'e}": "é", r"{\'i}": "í", r"{\'o}": "ó", r"{\'u}": "ú",
    r"{\`a}": "à", r"{\`e}": "è", r"{\`i}": "ì", r"{\`o}": "ò", r"{\`u}": "ù",
    r'{\"a}': "ä", r'{\"e}': "ë", r'{\"i}': "ï", r'{\"o}': "ö", r'{\"u}': "ü",
    r"{\~n}": "ñ", r"{\c{c}}": "ç", r"{\'c}": "ć", r"{\v{s}}": "š", r"{\v{z}}": "ž",
    r"\&": "&", r"\%": "%", r"\_": "_", r"\#": "#", r"\$": "$",
}


def utc_now_iso() -> str:
    return datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def read_text(path: Path) -> str:
    data = path.read_bytes()
    for enc in ("utf-8-sig", "utf-8", "gb18030", "latin-1"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


def write_text_atomic(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".tmp_", suffix=".txt", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
        os.replace(tmp_name, path)
    except Exception:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)
        raise


def read_json(path: Path) -> Any:
    return json.loads(read_text(path))


def write_json_atomic(path: Path, obj: Any) -> None:
    text = json.dumps(obj, ensure_ascii=False, indent=2) + "\n"
    write_text_atomic(path, text)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def probe_environment() -> Dict[str, Any]:
    pkgs = ["docx", "fitz", "pypdf", "reportlab", "PIL", "yaml", "lxml", "pandas"]
    installed = {p: importlib.util.find_spec(p) is not None for p in pkgs}
    tools = {
        "soffice": shutil.which("soffice") or shutil.which("libreoffice"),
        "pdftoppm": shutil.which("pdftoppm"),
        "xelatex": shutil.which("xelatex"),
        "pdflatex": shutil.which("pdflatex"),
    }
    return {
        "python_version": platform.python_version(),
        "platform": platform.platform(),
        "skill_root": str(SKILL_ROOT),
        "packages": installed,
        "external_tools": {k: bool(v) for k, v in tools.items()},
        "offline_mode_default": True,
    }


def has_cjk(text: str) -> bool:
    return bool(re.search(r"[\u4e00-\u9fff]", text or ""))


def normalize_whitespace(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip())


def strip_latex_braces(text: str, *, normalize_dashes: bool = True) -> str:
    if not text:
        return ""
    out = text
    for k, v in LATEX_ACCENT_MAP.items():
        out = out.replace(k, v)
    if normalize_dashes:
        out = out.replace("---", "—").replace("--", "–")
    # Remove simple LaTeX formatting commands while keeping inner content
    out = re.sub(r"\\(?:textit|textbf|emph|textrm|texttt|textsc)\{([^{}]*)\}", r"\1", out)
    # Iteratively unwrap grouping braces
    prev = None
    while prev != out:
        prev = out
        out = re.sub(r"\{([^{}]*)\}", r"\1", out)
    return normalize_whitespace(out)


def normalize_title(title: str) -> str:
    cleaned = strip_latex_braces(title or "")
    cleaned = unicodedata.normalize("NFKC", cleaned)
    # Strip accents from Latin letters
    decomposed = unicodedata.normalize("NFD", cleaned)
    cleaned = "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")
    cleaned = cleaned.lower()
    # Keep alphanumeric and CJK characters, replace punctuation with space
    cleaned = re.sub(r"[^\w\u4e00-\u9fff]+", " ", cleaned)
    return normalize_whitespace(cleaned)


def title_tokens(title: str) -> Set[str]:
    norm = normalize_title(title)
    tokens: Set[str] = set()
    # Latin words
    for word in re.findall(r"[a-z0-9]+", norm):
        if len(word) >= 2 and word not in STOPWORDS_EN:
            tokens.add(word)
    # CJK bigrams (and unigrams if very short)
    cjk_runs = re.findall(r"[\u4e00-\u9fff]+", norm)
    for run in cjk_runs:
        if len(run) == 1:
            tokens.add(run)
        else:
            for i in range(len(run) - 1):
                tokens.add(run[i : i + 2])
    return tokens


def title_similarity(t1: str, t2: str) -> float:
    n1 = normalize_title(t1)
    n2 = normalize_title(t2)
    if not n1 or not n2:
        return 0.0
    if n1 == n2:
        return 1.0
    seq = difflib.SequenceMatcher(None, n1, n2).ratio()
    tok1 = title_tokens(t1)
    tok2 = title_tokens(t2)
    if tok1 and tok2:
        jaccard = len(tok1 & tok2) / len(tok1 | tok2)
    else:
        jaccard = seq
    return round(0.55 * seq + 0.45 * jaccard, 4)


def normalize_doi(raw: str) -> str:
    if not raw:
        return ""
    s = strip_latex_braces(raw, normalize_dashes=False).strip()
    if s.startswith("<") and s.endswith(">"):
        s = s[1:-1]
    s = re.sub(r"^(?:https?://(?:dx\.)?doi\.org/|doi\s*:\s*)", "", s, flags=re.I)
    s = s.strip()
    if s.startswith("<") and s.endswith(">"):
        s = s[1:-1]
    if not s.startswith("10."):
        m = re.search(r"\b10\.\d{4,9}/\S+", s)
        if m:
            s = m.group()
    s = s.rstrip(".,]}")
    while s.endswith(")") and s.count(")") > s.count("("):
        s = s[:-1]
    return s.lower()


def validate_doi_syntax(raw_doi: str) -> Dict[str, Any]:
    if not raw_doi or not str(raw_doi).strip():
        return {"present": False, "valid": False, "normalized": "", "issues": []}
    norm = normalize_doi(str(raw_doi))
    issues: List[str] = []
    if any(ch.isspace() for ch in norm):
        issues.append("doi_contains_whitespace")
    if not re.fullmatch(r"10\.\d{4,9}/[-._;()/:+<>&#%a-z0-9]+", norm, flags=re.I | re.ASCII):
        issues.append("invalid_doi_syntax")
    for pat in PLACEHOLDER_PATTERNS:
        if pat.search(norm) or pat.search(str(raw_doi)):
            issues.append("placeholder_or_fake_doi")
            break
    if norm.endswith("/") or "//" in norm:
        issues.append("malformed_doi_suffix")
    return {
        "present": True,
        "valid": len(issues) == 0,
        "normalized": norm,
        "issues": sorted(set(issues)),
    }


_ARXIV_ID = r"(?:\d{4}\.\d{4,5}|[a-z\-]+(?:\.[a-z\-]+)?/\d{7})"
_ARXIV_EPRINT_RE = re.compile(rf"(?:arxiv:\s*{_ARXIV_ID}|\d{{4}}\.\d{{4,5}})(?:v[1-9]\d*)?", re.I)


def normalize_arxiv(raw: str) -> str:
    if not raw:
        return ""
    s = str(raw).strip()
    bare = re.fullmatch(rf"({_ARXIV_ID})(?:v[1-9]\d*)?", s, re.I)
    prefixed = bare or re.search(
        rf"\barxiv(?:\s*[:.]\s*|\.org/(?:abs|pdf)/|\s+)({_ARXIV_ID})(?:v[1-9]\d*)?(?![\w/])",
        s, re.I,
    )
    return prefixed.group(1).lower() if prefixed else ""


def is_arxiv_eprint(value: str) -> bool:
    if not _ARXIV_EPRINT_RE.fullmatch(value):
        return False
    arxiv_id = normalize_arxiv(value)
    return bool(arxiv_id) and validate_arxiv_consistency(arxiv_id, None, True)["valid"]


def normalize_pmid(raw: str) -> str:
    if not raw:
        return ""
    m = re.search(r"(?:pmid[:\s]*)?(\d{5,9})\b", str(raw), flags=re.I)
    return m.group(1) if m else ""


PUBLICATION_YEAR_PATTERN = r"(?:1[5-9]\d{2}|20\d{2}|21\d{2})"


def extract_year(raw: Any) -> Optional[int]:
    if raw is None:
        return None
    m = re.search(rf"\b({PUBLICATION_YEAR_PATTERN})[a-z]?\b", str(raw))
    if m:
        return int(m.group(1))
    return None


def normalize_pages(pages: str) -> str:
    if not pages:
        return ""
    p = strip_latex_braces(str(pages))
    p = re.sub(r"^(?:pp?\.?\s*)", "", p, flags=re.I)
    p = re.sub(r"\s*[-–—]+\s*", "-", p)
    return p.strip()


def is_preprint_doi(doi: str) -> bool:
    norm = normalize_doi(doi or "")
    if not norm:
        return False
    return any(norm.startswith(pref) for pref in PREPRINT_DOI_PREFIXES)


def extract_doi_year(doi: str) -> Optional[int]:
    """Extract clearly publisher-encoded publication year from known DOI structures."""
    norm = normalize_doi(doi or "")
    if not norm:
        return None
    # Nature/Springer style: 10.1038/s42256-024-00801-2 or 10.1007/s11432-020-...
    m_nat = re.search(r"10\.(?:1038|1007)/s\d{4,5}-0?(\d{2})-", norm)
    if m_nat:
        yy = int(m_nat.group(1))
        yr = 2000 + yy if yy <= 35 else 1900 + yy
        if 1950 <= yr <= 2035:
            return yr
    # Explicit 4-digit years in these publisher-specific DOI formats
    for pat in (
        r"10\.1016/j\.[a-z0-9\-]+\.((?:19|20)\d{2})\.",
        r"10\.1109/[a-z0-9\-]+\.((?:19|20)\d{2})\.",
        r"10\.11897/[a-z0-9.\-]+\.((?:19|20)\d{2})\.",
    ):
        m = re.search(pat, norm)
        if m:
            yr = int(m.group(1))
            if 1970 <= yr <= 2035:
                return yr
    return None


def validate_pages(pages: str, ref_type: str = "journal_article") -> Dict[str, Any]:
    """Validate page range sanity (detect inverted ranges like 120-105, zero start, or absurd journal span)."""
    norm = normalize_pages(pages or "")
    if not norm:
        return {"present": False, "valid": True, "normalized": "", "issues": []}
    issues: List[str] = []
    m = re.match(r"^(\d+)-(\d+)$", norm)
    if m:
        start_s, end_s = m.group(1), m.group(2)
        start, end = int(start_s), int(end_s)
        if start <= 0 or end <= 0:
            issues.append("non_positive_page_number")
        # Handle abbreviated end pages like 1234-45 ONLY if len(end_s) < len(start_s) and reconstructed end >= start
        if end < start:
            is_abbrev = False
            if len(end_s) < len(start_s):
                reconstructed = int(start_s[: len(start_s) - len(end_s)] + end_s)
                if reconstructed >= start and (reconstructed - start) <= 200:
                    is_abbrev = True
            if not is_abbrev:
                issues.append("inverted_page_range")
        elif ref_type in ("journal_article", "conference_paper") and (end - start) > 1500:
            issues.append("implausibly_large_page_span")
    elif re.match(r"^-?\d+$", norm):
        if int(norm) <= 0:
            issues.append("non_positive_page_number")
    return {"present": True, "valid": len(issues) == 0, "normalized": norm, "issues": issues}


def validate_arxiv_consistency(arxiv_id: str, year: Optional[int], is_preprint: bool) -> Dict[str, Any]:
    """Validate modern/legacy arXiv ID syntax and year consistency."""
    raw = (arxiv_id or "").strip()
    if not raw:
        return {"present": False, "valid": True, "issues": [], "arxiv_year": None}
    issues: List[str] = []
    arxiv_year: Optional[int] = None
    m_mod = re.match(r"^(\d{2})(\d{2})\.(\d{4,5})$", raw)
    if m_mod:
        yy, mm = int(m_mod.group(1)), int(m_mod.group(2))
        if mm < 1 or mm > 12:
            issues.append("invalid_arxiv_month")
        else:
            arxiv_year = (2000 + yy) if yy <= 35 else (1900 + yy)
            if year is not None:
                if is_preprint and abs(year - arxiv_year) >= 2:
                    issues.append("arxiv_year_mismatch")
                elif not is_preprint and year < arxiv_year - 1:
                    issues.append("published_year_precedes_arxiv")
    else:
        legacy = re.fullmatch(r"[a-z\-]+(?:\.[a-z\-]+)?/\d{2}(\d{2})\d{3}", raw, re.I)
        if not legacy:
            issues.append("invalid_arxiv_syntax")
        elif not 1 <= int(legacy.group(1)) <= 12:
            issues.append("invalid_arxiv_month")
    return {"present": True, "valid": len(issues) == 0, "issues": issues, "arxiv_year": arxiv_year}


def normalize_ref_type(raw_type: str, venue: str = "", doi: str = "", url: str = "", arxiv_id: str = "") -> str:
    key = normalize_whitespace(str(raw_type or "")).lower().strip("[]")
    mapped = CANONICAL_TYPE_MAP.get(key, "")
    venue_l = (venue or "").lower()
    doi_l = normalize_doi(doi or "")
    url_l = (url or "").lower()

    if any(pv in venue_l for pv in PREPRINT_VENUES) or is_preprint_doi(doi_l):
        if mapped in ("", "other", "preprint", "webpage", "journal_article"):
            return "preprint"
    if arxiv_id and not venue_l and mapped in ("", "other", "preprint", "webpage"):
        return "preprint"
    if mapped:
        return mapped
    if "proceedings" in venue_l or "conference" in venue_l or "symposium" in venue_l or "会议" in venue_l:
        return "conference_paper"
    if "thesis" in venue_l or "dissertation" in venue_l or "学位论文" in venue_l:
        return "thesis"
    if url_l and not venue_l:
        return "webpage"
    return "journal_article" if venue_l else "other"


def is_preprint_record(rec: Dict[str, Any]) -> bool:
    if rec.get("ref_type") == "preprint":
        return True
    venue_l = (rec.get("venue") or "").lower()
    doi_l = normalize_doi(rec.get("doi") or "")
    url_l = (rec.get("url") or "").lower()
    if any(pv in venue_l for pv in PREPRINT_VENUES):
        return True
    if is_preprint_doi(doi_l):
        return True
    if rec.get("arxiv_id") and (not venue_l or "arxiv" in venue_l or "arxiv.org" in url_l):
        return True
    return False


def is_chinese_record(rec: Dict[str, Any]) -> bool:
    lang = (rec.get("language") or "").lower()
    if lang in ("zh", "zh-cn", "cn", "chinese", "中文", "汉语"):
        return True
    if lang in ("en", "en-us", "en-gb", "english", "英文", "英语"):
        return False
    title = rec.get("title") or ""
    venue = rec.get("venue") or ""
    if has_cjk(title) or has_cjk(venue):
        return True
    authors = rec.get("authors") or []
    for a in authors[:3]:
        name = a.get("full", "") if isinstance(a, dict) else str(a)
        if has_cjk(name):
            return True
    return False


def _initials_from_given(given: str) -> str:
    raw = given.strip()
    if not raw:
        return ""
    # Handle compact all-caps initials like "JA" or "AS" (Vancouver/PubMed AU)
    if re.match(r"^[A-Z]{2,3}$", raw):
        return raw
    parts = [p for p in re.split(r"[\s.\-]+", raw) if p]
    out: List[str] = []
    for p in parts:
        if re.match(r"^[A-Z]{2,3}$", p):
            out.append(p)
        elif p[0].isalpha():
            out.append(p[0].upper())
    return "".join(out)


def _normalize_caps_surname(surname: str) -> str:
    """Convert ALL-CAPS Western surnames like SMITH or VAN DER WAALS to clean Title Case while preserving particles."""
    if not surname or not surname.isupper() or len(surname) < 2:
        return surname
    parts = surname.split()
    out = []
    for idx, p in enumerate(parts):
        low = p.lower()
        if idx < len(parts) - 1 and low in COMPOUND_SURNAME_PARTICLES:
            out.append(low)
        elif "-" in p:
            out.append("-".join(seg.capitalize() for seg in p.split("-")))
        elif "'" in p:
            segs = p.split("'")
            out.append("'".join(seg.capitalize() for seg in segs))
        else:
            out.append(p.capitalize())
    return " ".join(out)


def _looks_like_surname_initials(chunk: str) -> bool:
    """Detect 'SMITH J A', 'Smith J. A.', 'Smith JA', 'Chen M', 'van der Waals J D'."""
    s = chunk.strip()
    if not s or "," in s or has_cjk(s):
        return False
    tokens = s.split()
    if len(tokens) < 2:
        return False
    # Count trailing initial-like tokens
    k = len(tokens)
    while k > 1:
        tok = tokens[k - 1]
        clean_tok = tok.replace(".", "").replace("-", "")
        if not clean_tok or not clean_tok.isalpha():
            break
        if len(clean_tok) == 1 and clean_tok.isupper():
            k -= 1
            continue
        if len(clean_tok) in (2, 3) and clean_tok.isupper() and k == len(tokens):
            # Avoid misclassifying "Ming LI" as Surname=Ming, Initials=LI when LI is a 2-letter surname
            if len(clean_tok) == 2 and clean_tok.lower() in TWO_LETTER_SURNAMES and not tokens[0].isupper():
                break
            k -= 1
            continue
        break
    if k == len(tokens):
        return False
    prefix = tokens[:k]
    # Prefix must end in a multi-letter surname word (not single-letter initial)
    last_pre = re.sub(r"[^A-Za-z]", "", prefix[-1])
    if len(last_pre) < 2:
        return False
    # Guard: if prefix has 2+ words and first word is NOT particle and NOT all-caps, could be "John Smith J" (rare)
    return True


def parse_author_name(raw: str) -> Dict[str, Any]:
    s = strip_latex_braces(raw or "").strip().strip(",;，；.")
    # Preserve trailing initial dot if stripped from e.g. "Smith, J."
    raw_clean = strip_latex_braces(raw or "").strip().strip(",;，；")
    if re.search(r"\b[A-Z]\.$", raw_clean):
        s = raw_clean
    if not s:
        return {"family": "", "given": "", "full": "", "initials": "", "is_cjk": False, "is_org": False}

    # Preserve institutional author if explicitly wrapped in outer braces in raw
    raw_stripped = (raw or "").strip()
    if raw_stripped.startswith("{") and raw_stripped.endswith("}") and "{" not in raw_stripped[1:-1]:
        return {
            "family": s,
            "given": "",
            "full": s,
            "initials": "",
            "is_cjk": has_cjk(s),
            "is_org": True,
        }

    # Chinese name
    if has_cjk(s) and not re.search(r"[A-Za-z]{2,}", s):
        clean_cjk = re.sub(r"[\s,，.。]+", "", s)
        # Check two-char compound surname first
        family = clean_cjk[:2] if len(clean_cjk) >= 3 and clean_cjk[:2] in CJK_SURNAME_PINYIN else clean_cjk[:1]
        given = clean_cjk[len(family):]
        return {
            "family": family,
            "given": given,
            "full": clean_cjk,
            "initials": "",
            "is_cjk": True,
            "is_org": False,
        }

    # Western "Family, Given"
    if "," in s:
        parts = [p.strip() for p in s.split(",", 1)]
        family = _normalize_caps_surname(parts[0])
        given = parts[1] if len(parts) > 1 else ""
        # Handle "Jr." / "III" if three commas existed
        if "," in given:
            given = given.split(",", 1)[0].strip()
        initials = _initials_from_given(given)
        full = f"{family}, {given}".strip(", ")
        return {
            "family": family,
            "given": given,
            "full": full,
            "initials": initials,
            "is_cjk": False,
            "is_org": False,
        }

    # Western "Surname Initials" (GB/T 7714, Vancouver, PubMed AU: "SMITH J A", "Smith JA", "Chen M")
    tokens = s.split()
    if len(tokens) == 1:
        fam = _normalize_caps_surname(tokens[0])
        return {
            "family": fam,
            "given": "",
            "full": fam,
            "initials": "",
            "is_cjk": False,
            "is_org": False,
        }

    if _looks_like_surname_initials(s):
        k = len(tokens)
        while k > 1:
            tok = tokens[k - 1]
            clean_tok = tok.replace(".", "").replace("-", "")
            if len(clean_tok) == 1 and clean_tok.isupper():
                k -= 1
            elif len(clean_tok) in (2, 3) and clean_tok.isupper() and k == len(tokens):
                if len(clean_tok) == 2 and clean_tok.lower() in TWO_LETTER_SURNAMES and not tokens[0].isupper():
                    break
                k -= 1
            else:
                break
        family = _normalize_caps_surname(" ".join(tokens[:k]))
        given_raw = " ".join(tokens[k:])
        initials = _initials_from_given(given_raw)
        given = " ".join(list(initials)) if re.match(r"^[A-Z]{2,3}$", given_raw) else given_raw
        return {
            "family": family,
            "given": given,
            "full": f"{family}, {given}".strip(", "),
            "initials": initials,
            "is_cjk": False,
            "is_org": False,
        }

    # Western "Given Middle Family" (handling particles like van der Waals)
    fam_start = len(tokens) - 1
    while fam_start > 1 and tokens[fam_start - 1].lower() in COMPOUND_SURNAME_PARTICLES:
        fam_start -= 1
    family = _normalize_caps_surname(" ".join(tokens[fam_start:]))
    given = " ".join(tokens[:fam_start])
    initials = _initials_from_given(given)
    return {
        "family": family,
        "given": given,
        "full": f"{family}, {given}",
        "initials": initials,
        "is_cjk": False,
        "is_org": False,
    }


def _split_bibtex_and(raw: str) -> List[str]:
    """Split BibTeX author string on ' and ' outside braces."""
    parts: List[str] = []
    buf: List[str] = []
    depth = 0
    i = 0
    n = len(raw)
    while i < n:
        ch = raw[i]
        if ch == "{":
            depth += 1
            buf.append(ch)
            i += 1
        elif ch == "}":
            depth = max(0, depth - 1)
            buf.append(ch)
            i += 1
        elif depth == 0 and raw[i : i + 5].lower() == " and ":
            parts.append("".join(buf).strip())
            buf = []
            i += 5
        else:
            buf.append(ch)
            i += 1
    if buf:
        parts.append("".join(buf).strip())
    return [p for p in parts if p]


def parse_authors_list(raw: Any) -> List[Dict[str, Any]]:
    if not raw:
        return []
    if isinstance(raw, list):
        out: List[Dict[str, Any]] = []
        for item in raw:
            if isinstance(item, dict):
                if "family" in item or "literal" in item:
                    fam = strip_latex_braces(str(item.get("family") or item.get("literal") or ""))
                    giv = strip_latex_braces(str(item.get("given") or ""))
                    if "literal" in item and not item.get("family"):
                        out.append(parse_author_name("{" + fam + "}"))
                    elif has_cjk(fam + giv):
                        out.append(parse_author_name(fam + giv))
                    else:
                        fam = _normalize_caps_surname(fam)
                        full = f"{fam}, {giv}".strip(", ")
                        out.append({
                            "family": fam,
                            "given": giv,
                            "full": full,
                            "initials": _initials_from_given(giv),
                            "is_cjk": False,
                            "is_org": False,
                        })
                elif "full" in item or "name" in item:
                    out.append(parse_author_name(str(item.get("full") or item.get("name") or "")))
            else:
                out.extend(parse_authors_list(str(item)))
        return [a for a in out if a.get("family") or a.get("full")]

    text = str(raw).strip()
    if not text:
        return []
    # Strip trailing et al / 等 markers (including fullwidth comma)
    text = re.sub(r"(?:[,，]\s*|\s+)(?:et\s+al\.?|等)\s*$", "", text, flags=re.I).strip()
    if not text:
        return []

    # Split on BibTeX ' and ' first if present (outside braces)
    if re.search(r"\s+and\s+", text, flags=re.I) and not has_cjk(text):
        raw_parts = _split_bibtex_and(text)
        # Handle IEEE "J. A. Smith, K. Lee, and M. Chen" where first chunk still has commas
        chunks: List[str] = []
        for rp in raw_parts:
            rp_clean = rp.strip().rstrip(",").strip()
            if not rp_clean:
                continue
            if "," in rp_clean:
                # Recurse on comma-separated sub-chunks unless it's a single "Family, Given"
                sub = [s.strip() for s in rp_clean.split(",") if s.strip()]
                if len(sub) == 2 and not _looks_like_surname_initials(sub[0]) and not re.search(r"\b[A-Z]\.", sub[0]):
                    chunks.append(rp_clean)
                elif len(sub) >= 2 and all(re.search(r"\b[A-Z]\.", x) or len(x.split()) >= 2 for x in sub):
                    chunks.extend(sub)
                else:
                    chunks.append(rp_clean)
            else:
                chunks.append(rp_clean)
    elif ";" in text or "；" in text:
        chunks = [c.strip() for c in re.split(r"[;；]+", text) if c.strip()]
    elif "、" in text:
        chunks = [c.strip() for c in text.split("、") if c.strip()]
    elif has_cjk(text) and ("," in text or "，" in text):
        chunks = [c.strip() for c in re.split(r"[,，]+", text) if c.strip()]
    else:
        # Handle "&" in APA/Nature: "Smith, J. A., Lee, K., & Doe, B." or "Smith, J., & Doe, A."
        if " & " in text:
            amp_parts = [c.strip().rstrip(",").strip() for c in text.split(" & ") if c.strip()]
            chunks = []
            for ap in amp_parts:
                if ap.count(",") >= 2:
                    segs = [s.strip() for s in ap.split(",") if s.strip()]
                    if len(segs) % 2 == 0 and any("." in segs[i] or len(segs[i]) <= 3 for i in range(1, len(segs), 2)):
                        chunks.extend([f"{segs[i]}, {segs[i+1]}" for i in range(0, len(segs), 2)])
                    else:
                        chunks.extend(segs)
                elif ap.count(",") == 1:
                    left_s, right_s = [s.strip() for s in ap.split(",", 1)]
                    if _looks_like_surname_initials(left_s) and _looks_like_surname_initials(right_s):
                        chunks.extend([left_s, right_s])
                    else:
                        chunks.append(ap)
                else:
                    chunks.append(ap)
        elif text.count(",") == 1:
            left_s, right_s = [s.strip() for s in text.split(",", 1)]
            # Two GB/T or Vancouver authors ("Zhang W, Sun Q" / "SMITH J A, LEE K")
            # OR two Western Given-Family authors ("J. Smith, K. Lee" / "John Smith, Jane Doe")
            if (
                (_looks_like_surname_initials(left_s) and _looks_like_surname_initials(right_s))
                or (re.search(r"\b[A-Z]\.", left_s) and len(right_s.split()) >= 2)
                or (len(left_s.split()) >= 2 and len(right_s.split()) >= 2 and not any(w.lower() in COMPOUND_SURNAME_PARTICLES for w in left_s.split()))
            ):
                chunks = [left_s, right_s]
            else:
                chunks = [text]
        elif text.count(",") >= 2:
            segs = [c.strip() for c in text.split(",") if c.strip()]
            # Check if every segment is already a complete author ("SMITH J A", "LEE K", "BROWN A")
            if sum(1 for seg in segs if _looks_like_surname_initials(seg)) >= max(2, len(segs) - 1):
                chunks = segs
            elif all(len(s.split()) <= 3 for s in segs) and len(segs) % 2 == 0 and any("." in segs[i] or len(segs[i]) <= 3 for i in range(1, len(segs), 2)):
                chunks = [f"{segs[i]}, {segs[i+1]}" for i in range(0, len(segs), 2)]
            else:
                chunks = segs
        else:
            chunks = [text]

    return [a for a in (parse_author_name(c) for c in chunks) if a.get("family") or a.get("full")]


def surname_to_latin_key(author: Dict[str, Any]) -> str:
    fam = (author.get("family") or "").strip()
    if not fam:
        return ""
    if author.get("is_cjk") or has_cjk(fam):
        if fam in CJK_SURNAME_PINYIN:
            return CJK_SURNAME_PINYIN[fam]
        if fam[:1] in CJK_SURNAME_PINYIN:
            return CJK_SURNAME_PINYIN[fam[:1]]
        return fam
    decomposed = unicodedata.normalize("NFD", fam)
    ascii_fam = "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")
    return re.sub(r"[^a-z0-9]", "", ascii_fam.lower())


def author_surname_set(authors: Sequence[Dict[str, Any]]) -> Set[str]:
    return {k for k in (surname_to_latin_key(a) for a in authors) if k}


def author_overlap_score(authors_a: Sequence[Dict[str, Any]], authors_b: Sequence[Dict[str, Any]]) -> float:
    sa = author_surname_set(authors_a)
    sb = author_surname_set(authors_b)
    if not sa or not sb:
        return 0.0
    return round(len(sa & sb) / min(len(sa), len(sb)), 4)


def make_clean_citekey(rec: Dict[str, Any], used_keys: Set[str]) -> str:
    authors = rec.get("authors") or []
    if authors:
        first = surname_to_latin_key(authors[0]) or "anon"
        first = re.sub(r"[^a-z0-9]", "", first.lower()) or "anon"
    else:
        first = "anon"
    year = str(rec.get("year") or "nd")
    title = normalize_title(rec.get("title") or rec.get("alt_title") or "ref")
    words = [w for w in re.findall(r"[a-z0-9]+", title) if w not in STOPWORDS_EN and len(w) >= 3]
    kw = words[0][:14] if words else "work"
    base = f"{first}{year}{kw}"
    key = base
    suffix_idx = 0
    while key in used_keys:
        suffix = chr(ord("a") + (suffix_idx % 26))
        if suffix_idx >= 26:
            suffix = f"_{suffix_idx + 1}"
        key = f"{base}{suffix}"
        suffix_idx += 1
    used_keys.add(key)
    return key


def extract_pdf_text(path: Path, max_pages: int = 20) -> Dict[str, Any]:
    """Extract text from a PDF using PyMuPDF or pypdf if available."""
    try:
        try:
            import pymupdf as _pdf_mod  # type: ignore
        except ImportError:
            import fitz as _pdf_mod  # type: ignore
        doc = _pdf_mod.open(str(path))
        pages: List[str] = []
        total = len(doc)
        for i in range(min(total, max_pages)):
            pages.append(doc[i].get_text("text"))
        doc.close()
        return {"ok": True, "engine": "pymupdf", "page_count": total, "text": "\n\n".join(pages), "page_texts": pages}
    except Exception:
        pass
    try:
        import pypdf  # type: ignore
        reader = pypdf.PdfReader(str(path))
        total = len(reader.pages)
        pages = [reader.pages[i].extract_text() or "" for i in range(min(total, max_pages))]
        return {"ok": True, "engine": "pypdf", "page_count": total, "text": "\n\n".join(pages), "page_texts": pages}
    except Exception as exc:
        return {"ok": False, "engine": "none", "page_count": 0, "text": "", "error": str(exc)}


_OUTPUT_EXTENSION = r"(?:md|txt|tex|docx|bib|ris|json|csv|tsv|pdf|png)"
_OUTPUT_PATH_SEGMENT = r"[A-Za-z0-9_\-\u4e00-\u9fff][A-Za-z0-9_.\-\u4e00-\u9fff]*"


def output_relative_path(raw_name: str) -> Optional[str]:
    """Accept only portable, relative output paths without traversal components."""
    if not isinstance(raw_name, str) or not re.fullmatch(rf"(?:{_OUTPUT_PATH_SEGMENT}/)*{_OUTPUT_PATH_SEGMENT}", raw_name):
        return None
    path = Path(raw_name)
    if raw_name.lower() == "result.json" or not re.fullmatch(rf"\.{_OUTPUT_EXTENSION}", path.suffix, re.I):
        return None
    if any(part.endswith(".") or PureWindowsPath(part).is_reserved() for part in path.parts):
        return None
    return raw_name


def extract_requested_output_files(case_data: Dict[str, Any], task_text: str = "") -> List[str]:
    """Extract explicit output filenames requested under /app/output/ from case.json and task.md."""
    found: List[str] = []

    def _add(raw_name: str) -> None:
        s = (raw_name or "").strip().strip("`'\"()[]<>,;:")
        if not s:
            return
        # Strip leading /app/output/ or output/
        s = re.sub(r"^(?:/app/output/|app/output/|output/|\./output/)", "", s, flags=re.I)
        if output_relative_path(s) and s not in found:
            found.append(s)

    # 1. Inspect explicit keys in case.json and output_contract
    def _scan_obj(obj: Any, parent_key: str = "") -> None:
        if isinstance(obj, str):
            pk = parent_key.lower()
            if any(tok in pk for tok in ("output", "deliverable", "artifact", "file", "path", "manuscript", "bib", "report")):
                _add(obj)
            elif "/app/output/" in obj or obj.startswith("output/"):
                _add(obj)
        elif isinstance(obj, list):
            for it in obj:
                _scan_obj(it, parent_key)
        elif isinstance(obj, dict):
            for k, v in obj.items():
                _scan_obj(v, k)

    for top_k in ("output_files", "expected_outputs", "deliverables", "output_artifacts", "output_contract", "outputs"):
        if top_k in case_data:
            _scan_obj(case_data[top_k], top_k)

    # 2. Scan task.md for explicit /app/output/<filename> or output/<filename> paths
    if task_text:
        for m in re.finditer(
            rf"(?:/app/output/|(?<![A-Za-z0-9_/])output/)([\w./\\-]+\.{_OUTPUT_EXTENSION})(?=$|[^\w./\\-]|\.(?=\s|$))",
            task_text, re.I,
        ):
            _add(m.group(1))

    return found



_CONTRACT_META_KEYS = {"required_fields", "properties", "fields", "schema", "required", "$schema", "$id", "$defs", "additionalProperties"}
_AUDIT_BOOL_KEYS = {"audit_passed", "citation_audit_passed", "verification_passed"}
_RESULT_STATE_KEYS = {
    "case_id", "status", "stage", "parse_status", "case_status", "verification",
    "output_contract_integrity", "contract_leaks", "missing_information", "document_structure",
    "audit_overall_status", "output_contract", *_AUDIT_BOOL_KEYS,
}
_CONTRACT_ALIASES = {
    "manuscript_text": ("revised_manuscript_text", "synced_manuscript_text", "manuscript_text", "manuscript_content", "edited_text"),
    "revised_manuscript": ("revised_manuscript", "synced_manuscript", "edited_manuscript", "output_manuscript", "primary_manuscript_output", "manuscript_path", "manuscript_file", "manuscript"),
    "formatted_bibliography_text": ("formatted_bibliography", "bibliography_text", "formatted_references_text", "reference_list_text"),
    "bibliography_output": ("bibliography_output", "bibliography_file", "references_file", "bibliography_path"),
    "references": ("references", "bibliography", "canonical_references", "reference_list", "clean_references", "formatted_references", "bib_entries", "cited_references"),
    "citations": ("citations", "in_text_citations", "citation_points", "citation_list", "citation_map", "inserted_citations"),
    "dedup_decisions": ("dedup_decisions", "deduplication_decisions", "dedup", "deduplication", "dedup_report", "deduplication_report"),
    "merged_clusters": ("merged_clusters", "duplicate_clusters", "duplicates"),
    "renumbering_map": ("renumbering_map", "renumbering", "number_mapping", "citation_renumbering", "sync_map"),
    "claim_alignments": ("claim_alignments", "claim_alignment", "alignment_ledger", "claim_verification", "claim_reference_alignment", "source_mappings", "fact_sources", "evidence_map"),
    "verification_report": ("verification_report", "metadata_audit", "metadata_verification", "audit_report", "audit", "quality_report", "reference_verification"),
    "issues": ("issues", "anomalies", "metadata_issues", "detected_issues", "errors_and_warnings", "conflicts", "discrepancies", "problems", "findings"),
    "uncertainty": ("uncertainties", "limitations", "manual_confirmation", "manual_review", "manual_confirmation_items", "needs_review"),
    "change_records": ("changes", "change_log", "modifications", "edits", "diff", "revision_log"),
    "sources": ("input_sources", "source_files", "provenance", "evidence_sources"),
    "artifacts": ("deliverables", "output_files", "outputs", "files", "generated_files"),
    "summary": ("overview", "conclusion", "result_summary", "executive_summary", "report_summary"),
    "target_style": ("citation_style", "style", "bibliography_style"),
    "notation_mode": ("citation_notation", "in_text_style"),
    "status": ("run_status", "completion_status"),
    "audit_passed": ("audit_ok", "passed_audit", "audit_success"),
    "verification_passed": ("verified", "is_verified", "verification_ok", "passed_verification"),
}
_CONTRACT_VALUE_KEYS = {alias: key for key, aliases in _CONTRACT_ALIASES.items() for alias in aliases}
_CONTRACT_VALUE_KEYS.update({key: key for key in _CONTRACT_ALIASES})
_RESULT_STATE_KEYS.update(alias for alias, key in _CONTRACT_VALUE_KEYS.items() if key in _RESULT_STATE_KEYS)
_JSON_TYPES = {
    "string": (str,), "array": (list,), "object": (dict,), "boolean": (bool,),
    "integer": (int,), "number": (int, float), "null": (type(None),),
}
_DESCRIPTOR_KEYS = {
    "type", "description", "items", "properties", "enum", "required", "format", "default",
    "title", "examples", "example", "placeholder", "nullable", "minLength", "maxLength",
    "minItems", "maxItems", "pattern", "additionalProperties", "$ref", "oneOf", "anyOf", "allOf",
}
_CITATION_PLACEHOLDER_RE = re.compile(r"<<(?:CITE|UNRESOLVED):[^<>]*>>", re.I)
_CONTRACT_SENTINEL_RE = re.compile(
    r"(?:TBD|TODO|placeholder|lorem ipsum|to be (?:determined|filled in)|待填写|待补充|占位符"
    r"|\[\s*[\x22']string[\x22']\s*\]|\.{3}|…)", re.I,
)
_CONTRACT_TEMPLATE_RE = re.compile(
    r"^(?:(?:please\s+)?(?:provide|insert|describe|enter|fill in|replace|write|list|return|summarize|include|specify|output)\s+"
    r"|(?:(?:a|an|the)\s+|(?=(?:brief|concise|full|final)\s))"
    r"(?:(?:short|brief|concise|detailed|complete|full|final|updated|revised|formatted|structured|human-readable)\s+)*"
    r"(?:description|summary|overview|list|array|object|report|path|text|manuscript|bibliography|ledger)\b"
    r"|(?:请)?(?:在此填写|在此填入|填写|填入|提供|列出|在此插入|在此补充|此处填写|此处填入)"
    r"|(?:修订|修改|改写|更新|同步)后的?(?:稿件|正文|文章|参考文献))", re.I,
)


def _is_schema_descriptor(value: Any) -> bool:
    return (
        isinstance(value, dict) and bool(value) and value.keys() <= _DESCRIPTOR_KEYS
        and not (isinstance(value.get("type"), str) and value["type"] not in _JSON_TYPES)
    )


def _contract_fields(contract: Any) -> Dict[str, Tuple[Any, bool]]:
    """Read field declarations while retaining the original contract separately."""
    fields: Dict[str, Tuple[Any, bool]] = {}

    def add(name: Any, spec: Any = None, required: bool = True) -> None:
        if not isinstance(name, str) or not name or name in _CONTRACT_META_KEYS or name == "output_contract":
            return
        previous, was_required = fields.get(name, (None, False))
        fields[name] = (spec if spec is not None else previous, required or was_required)

    def collect(node: Any) -> None:
        if isinstance(node, list):
            for item in node:
                if isinstance(item, str):
                    add(item)
                elif isinstance(item, dict):
                    field_key = next((k for k in ("name", "field", "key", "field_name") if isinstance(item.get(k), str)), None)
                    if field_key:
                        spec = {k: v for k, v in item.items() if k != field_key and (k != "required" or isinstance(v, list))}
                        add(item[field_key], spec or None, item.get("required") is not False)
                    else:
                        collect(item)
        elif isinstance(node, dict):
            schema_root = "$schema" in node or (node.get("type") == "object" and "properties" in node)
            root_metadata = _CONTRACT_META_KEYS | (_DESCRIPTOR_KEYS if schema_root else set())
            for name, spec in node.items():
                if name not in root_metadata:
                    add(name, spec)
            required = node.get("required")
            props = node.get("properties")
            if isinstance(props, dict):
                for name, spec in props.items():
                    add(name, spec, not isinstance(required, list) or name in required)
            for key in ("fields", "schema", "required_fields"):
                collect(node.get(key))
            if isinstance(required, list):
                collect(required)

    collect(contract)
    return fields


def _placeholder_reason(value: str) -> Optional[str]:
    text = value.strip().strip("\x60").strip()
    if _CITATION_PLACEHOLDER_RE.search(text):
        return "unresolved_citation_token"
    if (
        _CONTRACT_SENTINEL_RE.fullmatch(text)
        or re.fullmatch(r"(?:TBD|TODO)\s*[:：](?:\s.*)?", text, re.I | re.S)
        or re.fullmatch(r"<(?!/?(?:br|hr|sup|sub|p|em|strong)\b)[^<>\n:/]+>", text, re.I)
        or re.fullmatch(r"[\w-]+(?:\s*\|\s*[\w-]+)+", text)
    ):
        return "placeholder"
    return None


def _unchanged_template(value: Any, template: Any) -> bool:
    if _is_schema_descriptor(template):
        if "placeholder" in template and template["placeholder"] == value:
            return True
        template = template.get("description")
    elif not (isinstance(template, str) and _CONTRACT_TEMPLATE_RE.match(template.strip())):
        return False
    return isinstance(value, str) and isinstance(template, str) and value.strip() == template.strip()


def _matches_schema_type(value: Any, spec: Any) -> bool:
    if not _is_schema_descriptor(spec):
        return True
    expected = spec.get("type")
    types = expected if isinstance(expected, list) else [expected]
    recognized = [t for t in types if isinstance(t, str) and t in _JSON_TYPES]
    return not recognized or any(type(value) in _JSON_TYPES[t] for t in recognized)


def preserve_output_contract(
    case_data: Dict[str, Any],
    payload: Dict[str, Any],
    semantic_data: Optional[Dict[str, Any]] = None,
    contract_values: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Keep the input contract verbatim and populate only explicitly declared outputs."""
    result = {k: v for k, v in payload.items() if k not in _CONTRACT_META_KEYS and k != "output_contract"}
    sem = {**(semantic_data or {}), **result}
    if "revised_manuscript" not in sem:
        sem["revised_manuscript"] = result.get("primary_manuscript_output")
    cvals = {k: v for k, v in (contract_values or {}).items() if k not in _CONTRACT_META_KEYS | _RESULT_STATE_KEYS}

    for name, (spec, required) in _contract_fields(case_data.get("output_contract")).items():
        if name in cvals or name in result:
            continue
        key = _CONTRACT_VALUE_KEYS.get(name)
        if (
            not _is_schema_descriptor(spec) and spec not in (None, "", [], {})
            and key not in _RESULT_STATE_KEYS
            and not _unchanged_template(spec, spec)
            and not (isinstance(spec, str) and _placeholder_reason(spec))
            and spec != ["string"]
        ):
            result[name] = spec
            continue
        value = sem.get(key) if key else None
        if key == "references" and (isinstance(spec, str) or (_is_schema_descriptor(spec) and spec.get("type") == "string")):
            value = sem.get("formatted_bibliography_text")
        if value is not None and _matches_schema_type(value, spec):
            result[name] = value
        elif required:
            result[name] = None

    result.update(cvals)
    if "output_contract" in case_data:
        result["output_contract"] = case_data["output_contract"]
    result["case_id"] = case_data.get("case_id", result.get("case_id", "unknown_case"))
    result.setdefault("status", "partial")
    result.setdefault("generated_at", utc_now_iso())
    for key in ("sources", "uncertainty", "change_records", "artifacts"):
        result.setdefault(key, [])
    return result


def find_contract_placeholder_leaks(
    case_data: Dict[str, Any],
    result: Dict[str, Any],
    supplied_values: Optional[Dict[str, Any]] = None,
) -> List[Dict[str, str]]:
    """Check required values, then inspect delivered values for tokens and copied template prose."""
    leaks: List[Dict[str, str]] = []

    def inspect(value: Any, spec: Any, path: str, required: bool = False) -> None:
        reason = None
        if required and (value is None or isinstance(value, str) and not value.strip()):
            reason = "missing_required_field"
        elif value is not None and not _matches_schema_type(value, spec):
            reason = "schema_type_mismatch"
        elif _unchanged_template(value, spec):
            reason = "unchanged_template"
        elif isinstance(value, str):
            reason = _placeholder_reason(value)
        elif value == ["string"]:
            reason = "placeholder"
        if reason:
            leaks.append({"path": path, "reason": reason})
            return

        is_schema = _is_schema_descriptor(spec)
        if isinstance(value, dict):
            child_specs = spec.get("properties") if is_schema else spec
            children = child_specs if isinstance(child_specs, dict) else {}
            required_keys = spec.get("required") if is_schema else None
            must_fill = [k for k in required_keys if isinstance(k, str)] if isinstance(required_keys, list) else []
            for key in dict.fromkeys([*value, *must_fill]):
                inspect(value.get(key), children.get(key), f"{path}.{key}", key in must_fill)
        elif isinstance(value, list):
            for index, child in enumerate(value):
                child_spec = spec.get("items") if is_schema else (spec[index] if isinstance(spec, list) and index < len(spec) else None)
                inspect(child, child_spec, f"{path}[{index}]")

    fields = _contract_fields(case_data.get("output_contract"))
    for name in ("summary", *(supplied_values or {})):
        if name not in _RESULT_STATE_KEYS | _CONTRACT_META_KEYS:
            fields.setdefault(name, (None, False))
    for name, (spec, required) in fields.items():
        if required or name in result:
            inspect(result.get(name), spec, name, required)
    return leaks


CITATION_AUDIT_AXES = (
    "bidirectional_sync", "placement_and_notation", "deduplication_integrity",
    "style_conformance", "metadata_and_anti_fabrication", "claim_alignment_ledger",
    "manuscript_body_integrity",
)


def build_verification(
    audit: Optional[Dict[str, Any]] = None,
    contract_leaks: Sequence[Dict[str, str]] = (),
    missing_outputs: Sequence[str] = (),
) -> Dict[str, Any]:
    audit = audit or {}
    checks: Dict[str, Dict[str, Any]] = {}
    for axis in CITATION_AUDIT_AXES:
        detail = audit.get("checks", {}).get(axis)
        if detail is None:
            checks[axis] = {"status": "pending", "passed": False}
        else:
            status = "fail" if not detail.get("passed") else ("not_applicable" if detail.get("applicable") is False else "pass")
            checks[axis] = {**detail, "status": status}
    failures = bool(contract_leaks or missing_outputs or audit.get("overall_status") == "FAIL")
    gate_status = "fail" if failures else ("pass" if audit else "pending")
    checks["output_contract_integrity"] = {
        "status": gate_status,
        "passed": gate_status == "pass",
        "contract_leak_count": len(contract_leaks),
        "missing_requested_outputs": list(missing_outputs),
    }
    states = {check["status"] for check in checks.values()}
    status = "fail" if "fail" in states else ("pending" if "pending" in states else "pass")
    return {"status": status, "checks": checks}


def result_sources(manifest: Dict[str, Any]) -> List[Dict[str, Any]]:
    return [
        {"role": role, "path": item.get("relative_path") or item.get("name"),
         "format": item.get("format_hint"), "sha256": item.get("sha256")}
        for role, key in (("manuscript", "manuscripts"), ("library", "libraries"), ("source_pdf", "source_pdfs"))
        for item in manifest.get(key, [])
    ]


def manuscript_has_text(blocks: Sequence[Dict[str, Any]]) -> bool:
    return any(b["section_zone"] in ("body", "appendix") and b["text"].strip() for b in blocks)


def assess_input_parse(
    manifest: Dict[str, Any],
    analysis: Optional[Dict[str, Any]] = None,
    raw_snapshot: Optional[Dict[str, Any]] = None,
) -> Tuple[str, List[Dict[str, str]]]:
    """Assess usable inputs independently of audit and delivery outcomes."""
    gaps: List[Dict[str, str]] = []
    case_error = manifest.get("case_data", {}).get("parse_error")
    if case_error:
        gaps.append({"code": "invalid_case_json", "message": str(case_error)})

    has_manuscript = bool(manifest.get("primary_manuscript"))
    if analysis is not None:
        has_manuscript = manuscript_has_text(analysis.get("blocks", []))
        for issue in analysis.get("parse_issues", []):
            gaps.append({"code": "manuscript_parse_issue", "message": issue})
        if manifest.get("primary_manuscript") and not has_manuscript and not analysis.get("parse_issues"):
            gaps.append({"code": "manuscript_empty", "message": "The manuscript has no readable text blocks."})

    has_library = bool(manifest.get("libraries"))
    if raw_snapshot is not None:
        has_library = bool(raw_snapshot.get("raw_count") or raw_snapshot.get("records"))
        for error in raw_snapshot.get("parse_errors", []):
            gaps.append({"code": "library_parse_issue", "message": f"{error['file']}: {error['error']}"})

    if not has_manuscript and not has_library:
        gaps.append({"code": "no_usable_input", "message": "No readable manuscript or reference records were found."})
        return "failed", gaps
    return ("partial" if gaps else "ok"), gaps


def _section_tree(blocks: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    roots: List[Dict[str, Any]] = []
    parents: List[Dict[str, Any]] = []
    for block in blocks:
        if block["type"] not in ("heading", "references_heading"):
            continue
        title = block["text"].strip()
        level = block.get("heading_level", 1)
        md = re.match(r"^(#{1,6})\s*(.*?)\s*#*$", title)
        tex = re.match(r"^\\((?:sub){0,2}section|chapter)\*?\{(.+)\}$", title)
        if md:
            level, title = len(md.group(1)), md.group(2)
        elif tex:
            level, title = 1 + tex.group(1).count("sub"), tex.group(2)
        node = {"title": title, "level": level, "block_id": block["block_id"], "children": []}
        for key in ("line_start", "page", "docx_para_index"):
            if key in block:
                node[key] = block[key]
        while parents and parents[-1]["level"] >= level:
            parents.pop()
        (parents[-1]["children"] if parents else roots).append(node)
        parents.append(node)
    return roots


def build_document_structure(
    manifest: Dict[str, Any],
    analysis: Optional[Dict[str, Any]] = None,
    dedup_summary: Optional[Dict[str, Any]] = None,
    renumbering: Optional[Dict[str, Any]] = None,
    alignments: Sequence[Dict[str, Any]] = (),
    audit: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    analysis = analysis or {}
    dedup = dedup_summary or {}
    renum = renumbering or {}
    manuscript = manifest.get("primary_manuscript") or {}
    stats = analysis.get("summary", {})
    sync_check = (audit or {}).get("checks", {}).get("bidirectional_sync", {})
    canonical_count = dedup.get("canonical_records")
    cited_count = renum.get("total_cited_references", stats.get("resolved_unique_canonical_cited"))
    unresolved_count = len(renum.get("unresolved_leftovers", [])) if renum else stats.get("dangling_citations_count")
    has_manuscript = bool(manuscript or analysis.get("manuscript_file"))
    return {
        "manuscript_file": manuscript.get("relative_path") or analysis.get("manuscript_file"),
        "manuscript_format": (analysis.get("extension") or manuscript.get("extension") or "").lstrip(".") or None,
        "sections": _section_tree(analysis.get("blocks", [])),
        "block_count": stats.get("blocks_count"),
        "pdf_page_count": analysis.get("pdf_page_count", manuscript.get("pdf_page_count")),
        "citation_count": sync_check.get("in_text_markers_checked", stats.get("in_text_citation_markers", 0 if not has_manuscript else None)),
        "citation_reference_links": renum.get("total_in_text_citations"),
        "target_style": renum.get("target_style", manifest.get("target_style")),
        "notation_mode": renum.get("notation_mode", manifest.get("notation_mode")),
        "raw_reference_count": dedup.get("raw_records"),
        "canonical_reference_count": canonical_count,
        "unresolved_citation_count": unresolved_count,
        "uncited_reference_count": max(0, canonical_count - cited_count) if has_manuscript and canonical_count is not None and cited_count is not None else None,
        "uncited_original_reference_count": stats.get("uncited_existing_refs_count"),
        "claim_alignment_counts": {
            "total": len(alignments),
            **{state: sum(al.get("alignment_status") == state for al in alignments) for state in (
                "supported", "partial_support", "mismatch", "insufficient_library_evidence",
            )},
        },
    }
