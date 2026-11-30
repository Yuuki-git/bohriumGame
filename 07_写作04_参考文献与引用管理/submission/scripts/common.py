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
from pathlib import Path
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


def strip_latex_braces(text: str) -> str:
    if not text:
        return ""
    out = text
    for k, v in LATEX_ACCENT_MAP.items():
        out = out.replace(k, v)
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
    s = strip_latex_braces(raw).strip()
    s = re.sub(r"^(?:https?://(?:dx\.)?doi\.org/|doi\s*:\s*)", "", s, flags=re.I)
    s = s.strip().rstrip(".,;)>]}")
    # Extract DOI substring if embedded in text
    m = re.search(r"(10\.\d{4,9}/\S+)", s)
    if m:
        s = m.group(1).rstrip(".,;)>]}")
    return s.lower()


def validate_doi_syntax(raw_doi: str) -> Dict[str, Any]:
    if not raw_doi or not str(raw_doi).strip():
        return {"present": False, "valid": False, "normalized": "", "issues": []}
    norm = normalize_doi(str(raw_doi))
    issues: List[str] = []
    if any(ch.isspace() for ch in norm):
        issues.append("doi_contains_whitespace")
    if not re.match(r"^10\.\d{4,9}/[-._;()/:a-z0-9]+$", norm, flags=re.I):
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


def normalize_arxiv(raw: str) -> str:
    if not raw:
        return ""
    s = str(raw).strip()
    # Match modern arXiv IDs: YYMM.NNNNN(vN)
    m = re.search(r"(?:arxiv[:/\s.]*)?(\d{4}\.\d{4,5})(?:v\d+)?", s, flags=re.I)
    if m:
        return m.group(1)
    # Match legacy arXiv IDs: archive/YYMMNNN
    m2 = re.search(r"arxiv[:/\s]+([a-z\-]+(?:\.[a-z\-]+)?/\d{7})(?:v\d+)?", s, flags=re.I)
    if m2:
        return m2.group(1).lower()
    return ""


def normalize_pmid(raw: str) -> str:
    if not raw:
        return ""
    m = re.search(r"(?:pmid[:\s]*)?(\d{5,9})\b", str(raw), flags=re.I)
    return m.group(1) if m else ""


def extract_year(raw: Any) -> Optional[int]:
    if raw is None:
        return None
    m = re.search(r"\b(1[5-9]\d{2}|20\d{2}|21\d{2})\b", str(raw))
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
    # Explicit 4-digit year delimited in Elsevier/IEEE/CNKI/ACM/Wiley/MDPI/Oxford DOIs
    for pat in (
        r"10\.1016/j\.[a-z0-9\-]+\.((?:19|20)\d{2})\.",
        r"10\.1109/[a-z0-9\-]+\.((?:19|20)\d{2})\.",
        r"10\.11897/[a-z0-9.\-]+\.((?:19|20)\d{2})\.",
        r"10\.\d{4,9}/[a-z0-9.\-_]*[./\-_]((?:19[7-9]\d|20[0-3]\d))[./\-_]",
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
    elif not re.match(r"^[a-z\-]+(?:\.[a-z\-]+)?/\d{7}$", raw, re.I):
        issues.append("invalid_arxiv_syntax")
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
        return {"ok": True, "engine": "pymupdf", "page_count": total, "text": "\n\n".join(pages)}
    except Exception:
        pass
    try:
        import pypdf  # type: ignore
        reader = pypdf.PdfReader(str(path))
        total = len(reader.pages)
        pages = [reader.pages[i].extract_text() or "" for i in range(min(total, max_pages))]
        return {"ok": True, "engine": "pypdf", "page_count": total, "text": "\n\n".join(pages)}
    except Exception as exc:
        return {"ok": False, "engine": "none", "page_count": 0, "text": "", "error": str(exc)}


def extract_requested_output_files(case_data: Dict[str, Any], task_text: str = "") -> List[str]:
    """Extract explicit output filenames requested under /app/output/ from case.json and task.md."""
    found: List[str] = []
    allowed_exts = {".md", ".txt", ".tex", ".docx", ".bib", ".ris", ".json", ".csv", ".tsv", ".pdf"}

    def _add(raw_name: str) -> None:
        s = (raw_name or "").strip().strip("`'\"()[]<>.,;:")
        if not s:
            return
        # Strip leading /app/output/ or output/
        s = re.sub(r"^(?:/app/output/|app/output/|output/|\./output/)", "", s, flags=re.I)
        if not s or "/" in s or "\\" in s or s == "result.json":
            return
        p = Path(s)
        if p.suffix.lower() in allowed_exts and re.match(r"^[A-Za-z0-9_\-\u4e00-\u9fff][A-Za-z0-9_.\-\u4e00-\u9fff]*$", s):
            if s not in found:
                found.append(s)

    # 1. Inspect explicit keys in case.json and output_contract
    def _scan_obj(obj: Any, parent_key: str = "") -> None:
        if isinstance(obj, str):
            pk = parent_key.lower()
            if any(tok in pk for tok in ("output", "deliverable", "artifact", "file", "path", "manuscript", "bib", "report")):
                if re.search(r"\.(?:md|txt|tex|docx|bib|ris|json|csv|tsv|pdf)$", obj.strip(), re.I):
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
        for m in re.finditer(r"(?:/app/output/|(?<![A-Za-z0-9_/])output/)([A-Za-z0-9_\-\u4e00-\u9fff][A-Za-z0-9_.\-\u4e00-\u9fff]*\.(?:md|txt|tex|docx|bib|ris|json|csv|tsv))", task_text):
            _add(m.group(1))

    return found


def _is_schema_descriptor(val: Any) -> bool:
    if not isinstance(val, dict):
        return False
    schema_keys = {"type", "description", "items", "properties", "enum", "required", "format", "default"}
    return bool(val) and "type" in val and set(val.keys()).issubset(schema_keys | {"title", "examples", "nullable"})


def _coerce_for_schema(val: Any, expected_type: Optional[str]) -> Any:
    if not expected_type:
        return val
    t = expected_type.lower()
    if t == "string":
        if val is None:
            return ""
        if isinstance(val, str):
            return val
        if isinstance(val, list):
            return "\n".join(str(x) if isinstance(x, (str, int, float)) else json.dumps(x, ensure_ascii=False) for x in val)
        return json.dumps(val, ensure_ascii=False)
    if t == "array":
        if val is None:
            return []
        if isinstance(val, list):
            return val
        if isinstance(val, dict):
            for k in ("records", "entries", "items", "merged_clusters", "errors", "issues"):
                if isinstance(val.get(k), list):
                    return val[k]
            return [val]
        return [val] if str(val).strip() else []
    if t == "object":
        if isinstance(val, dict):
            return val
        if val is None:
            return {}
        return {"value": val}
    if t in ("integer", "number"):
        if isinstance(val, (int, float)) and not isinstance(val, bool):
            return int(val) if t == "integer" else val
        if isinstance(val, list):
            return len(val)
        return 0
    if t == "boolean":
        return bool(val)
    return val


def _resolve_semantic_contract_value(
    fname: str,
    schema_type: Optional[str],
    payload: Dict[str, Any],
    semantic_data: Dict[str, Any],
    contract_values: Dict[str, Any],
) -> Tuple[bool, Any]:
    """Resolve a contract field name to real computed data (never returning None)."""
    if fname in contract_values and contract_values[fname] is not None:
        return True, _coerce_for_schema(contract_values[fname], schema_type)
    if fname in payload and payload[fname] is not None:
        return True, _coerce_for_schema(payload[fname], schema_type)

    low = fname.lower().strip()
    norm = re.sub(r"[^a-z0-9]+", "_", low).strip("_")

    # Direct lookup in semantic_data
    if norm in semantic_data and semantic_data[norm] is not None:
        return True, _coerce_for_schema(semantic_data[norm], schema_type)

    # Alias table (ordered from specific to general)
    alias_rules: List[Tuple[Tuple[str, ...], str]] = [
        (("revised_manuscript_text", "synced_manuscript_text", "manuscript_text", "manuscript_content", "edited_text"), "manuscript_text"),
        (("revised_manuscript", "synced_manuscript", "edited_manuscript", "output_manuscript", "primary_manuscript_output", "manuscript_path", "manuscript_file", "manuscript"), "revised_manuscript"),
        (("formatted_bibliography", "bibliography_text", "formatted_references_text", "reference_list_text"), "formatted_bibliography_text"),
        (("bibliography_output", "bibliography_file", "references_file", "bibliography_path"), "bibliography_output"),
        (("references", "bibliography", "canonical_references", "reference_list", "clean_references", "formatted_references", "bib_entries", "cited_references"), "references"),
        (("citations", "in_text_citations", "citation_points", "citation_list", "citation_map", "inserted_citations"), "citations"),
        (("dedup_decisions", "deduplication_decisions", "dedup", "deduplication", "dedup_report", "deduplication_report", "merged_clusters", "duplicate_clusters", "duplicates"), "dedup_decisions"),
        (("renumbering_map", "renumbering", "number_mapping", "citation_renumbering", "sync_map"), "renumbering_map"),
        (("claim_alignments", "claim_alignment", "alignment_ledger", "claim_verification", "claim_reference_alignment", "source_mappings", "fact_sources", "evidence_map"), "claim_alignments"),
        (("verification_report", "verification", "metadata_audit", "metadata_verification", "audit_report", "audit", "quality_report", "reference_verification"), "verification_report"),
        (("issues", "anomalies", "metadata_issues", "detected_issues", "errors_and_warnings", "conflicts", "discrepancies", "problems", "findings"), "issues"),
        (("uncertainties", "uncertainty", "limitations", "manual_confirmation", "manual_review", "manual_confirmation_items", "needs_review"), "uncertainty"),
        (("change_records", "changes", "change_log", "modifications", "edits", "diff", "revision_log"), "change_records"),
        (("sources", "input_sources", "source_files", "provenance", "evidence_sources"), "sources"),
        (("artifacts", "deliverables", "output_files", "outputs", "files", "generated_files"), "artifacts"),
        (("summary", "overview", "conclusion", "result_summary", "executive_summary", "report_summary"), "summary"),
        (("target_style", "citation_style", "style", "bibliography_style"), "target_style"),
        (("notation_mode", "citation_notation", "in_text_style"), "notation_mode"),
        (("status", "run_status", "completion_status"), "status"),
    ]

    for aliases, sem_key in alias_rules:
        if norm in aliases and sem_key in semantic_data and semantic_data[sem_key] is not None:
            val = semantic_data[sem_key]
            # If schema asks for string on "revised_manuscript" and we have path, path is already a string;
            # if schema asks for string on "references", use formatted_bibliography_text!
            if sem_key == "references" and schema_type == "string" and semantic_data.get("formatted_bibliography_text"):
                val = semantic_data["formatted_bibliography_text"]
            return True, _coerce_for_schema(val, schema_type)

    # Substring fallback heuristics for unseen custom field names
    substr_rules: List[Tuple[str, str]] = [
        ("manuscript", "revised_manuscript"),
        ("biblio", "references"),
        ("reference", "references"),
        ("dedup", "dedup_decisions"),
        ("duplicat", "dedup_decisions"),
        ("renumber", "renumbering_map"),
        ("align", "claim_alignments"),
        ("claim", "claim_alignments"),
        ("verif", "verification_report"),
        ("audit", "verification_report"),
        ("anomal", "issues"),
        ("issue", "issues"),
        ("conflict", "issues"),
        ("uncert", "uncertainty"),
        ("limit", "uncertainty"),
        ("manual", "uncertainty"),
        ("change", "change_records"),
        ("source", "sources"),
        ("artifact", "artifacts"),
        ("deliverable", "artifacts"),
        ("summary", "summary"),
        ("citation", "citations"),
        ("style", "target_style"),
    ]
    for tok, sem_key in substr_rules:
        if tok in norm and sem_key in semantic_data and semantic_data[sem_key] is not None:
            val = semantic_data[sem_key]
            if sem_key == "references" and schema_type == "string" and semantic_data.get("formatted_bibliography_text"):
                val = semantic_data["formatted_bibliography_text"]
            return True, _coerce_for_schema(val, schema_type)

    return False, _coerce_for_schema(None, schema_type) if schema_type else ""


def preserve_output_contract(
    case_data: Dict[str, Any],
    payload: Dict[str, Any],
    semantic_data: Optional[Dict[str, Any]] = None,
    contract_values: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Build final result.json preserving ALL original output_contract fields and case_id,
    intelligently populating semantic fields so no computable contract key is left null."""
    result: Dict[str, Any] = {}
    sem = dict(semantic_data or {})
    # Populate baseline semantic keys from payload if absent
    for base_k in ("summary", "status", "sources", "uncertainty", "change_records", "artifacts", "target_style", "notation_mode", "primary_manuscript_output", "bibliography_output"):
        if base_k in payload and base_k not in sem:
            sem[base_k] = payload[base_k]
    if "revised_manuscript" not in sem and payload.get("primary_manuscript_output"):
        sem["revised_manuscript"] = payload["primary_manuscript_output"]

    cvals = dict(contract_values or {})
    contract = case_data.get("output_contract")

    if isinstance(contract, dict):
        for k, v in contract.items():
            if k in ("required_fields", "fields") and isinstance(v, list):
                result[k] = v
                for fname in v:
                    if isinstance(fname, str):
                        ok, resolved = _resolve_semantic_contract_value(fname, None, payload, sem, cvals)
                        if fname not in result or result[fname] in (None, ""):
                            result[fname] = resolved if ok else payload.get(fname, "")
            elif k in ("properties", "fields") and isinstance(v, dict):
                result[k] = v
                for fname, fspec in v.items():
                    stype = fspec.get("type") if _is_schema_descriptor(fspec) else None
                    ok, resolved = _resolve_semantic_contract_value(fname, stype, payload, sem, cvals)
                    if ok:
                        result[fname] = resolved
                    elif not _is_schema_descriptor(fspec) and fspec not in (None, ""):
                        result[fname] = fspec
                    else:
                        result[fname] = _coerce_for_schema(None, stype)
            elif k == "schema" and isinstance(v, dict):
                result[k] = v
                props = v.get("properties")
                if isinstance(props, dict):
                    for fname, fspec in props.items():
                        stype = fspec.get("type") if _is_schema_descriptor(fspec) else None
                        ok, resolved = _resolve_semantic_contract_value(fname, stype, payload, sem, cvals)
                        result[fname] = resolved if ok else _coerce_for_schema(None, stype)
                req = v.get("required")
                if isinstance(req, list):
                    for fname in req:
                        if isinstance(fname, str) and (fname not in result or result[fname] in (None, "")):
                            ok, resolved = _resolve_semantic_contract_value(fname, None, payload, sem, cvals)
                            result[fname] = resolved if ok else ""
            elif _is_schema_descriptor(v):
                stype = v.get("type")
                ok, resolved = _resolve_semantic_contract_value(k, stype, payload, sem, cvals)
                result[k] = resolved if ok else _coerce_for_schema(None, stype)
            elif v is None or v == "" or v == [] or v == {}:
                stype = "array" if v == [] else ("object" if v == {} else None)
                ok, resolved = _resolve_semantic_contract_value(k, stype, payload, sem, cvals)
                result[k] = resolved if ok else (v if v is not None else "")
            else:
                # Static contract metadata tag (e.g., contract_version, custom_evaluator_tag) — preserve unless explicitly overridden
                if k in cvals and cvals[k] is not None:
                    result[k] = cvals[k]
                else:
                    result[k] = v
    elif isinstance(contract, list):
        for fname in contract:
            if isinstance(fname, str):
                ok, resolved = _resolve_semantic_contract_value(fname, None, payload, sem, cvals)
                result[fname] = resolved if ok else ""

    # Always preserve original output_contract object itself if present in case_data
    if "output_contract" in case_data:
        result["output_contract"] = case_data["output_contract"]

    # Always preserve case_id
    if "case_id" in case_data:
        result["case_id"] = case_data["case_id"]

    # Merge payload values (overriding default placeholders with real computed values,
    # while respecting explicit contract_values overrides)
    for k, v in payload.items():
        if k == "output_contract":
            continue
        if k in cvals and cvals[k] is not None:
            result[k] = cvals[k]
        else:
            result[k] = v

    # Apply any remaining explicit contract_values overrides
    for k, v in cvals.items():
        if k != "output_contract" and v is not None:
            result[k] = v

    # Ensure core Harbor audit keys exist
    result.setdefault("case_id", case_data.get("case_id", "unknown_case"))
    result.setdefault("status", "partial")
    result.setdefault("sources", [])
    result.setdefault("uncertainty", [])
    result.setdefault("change_records", [])
    result.setdefault("artifacts", [])
    result.setdefault("generated_at", utc_now_iso())
    return result
