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
)

PLACEHOLDER_PATTERNS: Tuple[re.Pattern[str], ...] = (
    re.compile(r"\b(?:tbd|todo|placeholder|lorem\s+ipsum|fake\s+paper|dummy\s+ref)\b", re.I),
    re.compile(r"^10\.(?:0000|1234|9999|xxxx)/", re.I),
    re.compile(r"\b(?:xxxx|0000-0000|fake[-_]?doi|invalid[-_]?doi)\b", re.I),
    re.compile(r"(?:待补充|占位文献|测试文献|编造文献|虚假文献)"),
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


def normalize_ref_type(raw_type: str, venue: str = "", doi: str = "", url: str = "", arxiv_id: str = "") -> str:
    key = normalize_whitespace(str(raw_type or "")).lower().strip("[]")
    mapped = CANONICAL_TYPE_MAP.get(key, "")
    venue_l = (venue or "").lower()
    doi_l = (doi or "").lower()
    url_l = (url or "").lower()

    if any(pv in venue_l for pv in PREPRINT_VENUES) or doi_l.startswith("10.48550/arxiv.") or doi_l.startswith("10.1101/"):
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
    if doi_l.startswith("10.48550/arxiv.") or doi_l.startswith("10.1101/"):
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
    parts = [p for p in re.split(r"[\s.\-]+", given.strip()) if p]
    return "".join(p[0].upper() for p in parts if p[0].isalpha())


def parse_author_name(raw: str) -> Dict[str, Any]:
    s = strip_latex_braces(raw or "").strip().strip(",;")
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
        clean_cjk = re.sub(r"[\s,，]+", "", s)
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
        family = parts[0]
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

    # Western "Given Middle Family" (handling particles like van der Waals)
    tokens = s.split()
    if len(tokens) == 1:
        return {
            "family": tokens[0],
            "given": "",
            "full": tokens[0],
            "initials": "",
            "is_cjk": False,
            "is_org": False,
        }

    # Detect surname particles preceding last token
    fam_start = len(tokens) - 1
    while fam_start > 1 and tokens[fam_start - 1].lower() in COMPOUND_SURNAME_PARTICLES:
        fam_start -= 1
    family = " ".join(tokens[fam_start:])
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
                        full = f"{fam}, {giv}".strip(", ")
                        out.append({
                            "family": fam,
                            "given": giv,
                            "full": full,
                            "initials": _initials_from_given(giv),
                            "is_cjk": False,
                            "is_org": False,
                        })
                elif "full" in item:
                    out.append(parse_author_name(str(item["full"])))
            else:
                out.extend(parse_authors_list(str(item)))
        return [a for a in out if a.get("family") or a.get("full")]

    text = str(raw).strip()
    if not text:
        return []
    # Strip trailing et al / 等 markers
    text = re.sub(r"(?:,\s*|\s+)(?:et\s+al\.?|等)\s*$", "", text, flags=re.I)

    # Split on BibTeX ' and ' first if present
    if re.search(r"\s+and\s+", text, flags=re.I):
        chunks = _split_bibtex_and(text)
    elif ";" in text or "；" in text:
        chunks = [c.strip() for c in re.split(r"[;；]+", text) if c.strip()]
    elif "、" in text:
        chunks = [c.strip() for c in text.split("、") if c.strip()]
    elif has_cjk(text) and ("," in text or "，" in text):
        chunks = [c.strip() for c in re.split(r"[,，]+", text) if c.strip()]
    else:
        # Handle "Smith, J., Lee, K." or "Smith, John, & Lee, Kevin"
        # Only split on ", " if it does not look like a single "Family, Given"
        if " & " in text:
            chunks = [c.strip() for c in text.split(" & ") if c.strip()]
        elif text.count(",") == 1 and not re.search(r"\b[A-Z]\.\s*,", text):
            chunks = [text]
        elif text.count(",") >= 2:
            # Check if alternating Family, Given, Family, Given
            segs = [c.strip() for c in text.split(",") if c.strip()]
            if all(len(s.split()) <= 2 for s in segs) and len(segs) % 2 == 0 and any("." in segs[i] or len(segs[i]) <= 3 for i in range(1, len(segs), 2)):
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


def preserve_output_contract(case_data: Dict[str, Any], payload: Dict[str, Any]) -> Dict[str, Any]:
    """Build final result.json preserving ALL original output_contract fields and case_id."""
    result: Dict[str, Any] = {}
    contract = case_data.get("output_contract")
    if isinstance(contract, dict):
        # Preserve every top-level key declared in output_contract
        for k, v in contract.items():
            if k in ("required_fields", "fields", "schema", "properties") and isinstance(v, (list, dict)):
                # Also materialize declared required field names if listed inside metadata container
                result[k] = v
                if isinstance(v, list):
                    for fname in v:
                        if isinstance(fname, str) and fname not in result:
                            result[fname] = payload.get(fname, "")
                elif isinstance(v, dict):
                    for fname, fdefault in v.items():
                        if fname not in result:
                            result[fname] = payload.get(fname, fdefault if not isinstance(fdefault, dict) else "")
            else:
                result[k] = v
    elif isinstance(contract, list):
        for fname in contract:
            if isinstance(fname, str):
                result[fname] = payload.get(fname, "")

    # Always preserve original output_contract object itself if present in case_data
    if "output_contract" in case_data:
        result["output_contract"] = case_data["output_contract"]

    # Always preserve case_id
    if "case_id" in case_data:
        result["case_id"] = case_data["case_id"]

    # Merge payload values (overriding default placeholders from output_contract with real computed values)
    for k, v in payload.items():
        if k == "output_contract":
            continue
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
