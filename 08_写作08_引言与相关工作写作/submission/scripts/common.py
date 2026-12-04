#!/usr/bin/env python3
"""Shared utilities for the Writing the Introduction and Related Work Harbor skill."""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import copy
import csv
import datetime
import hashlib
import importlib.util
import io
import json
import os
import platform
import re
import shutil
import tempfile
import unicodedata
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple

SKILL_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = Path(__file__).resolve().parent
SCHEMAS_DIR = SKILL_ROOT / "schemas"
REFERENCES_DIR = SKILL_ROOT / "references"
EXAMPLES_DIR = SKILL_ROOT / "examples"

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
    "欧阳": "ouyang", "司马": "sima", "上官": "shangguan", "诸葛": "zhuge",
}

CANONICAL_ENTRY_TYPES: Dict[str, str] = {
    "article": "journal_article",
    "journal_article": "journal_article",
    "journal-article": "journal_article",
    "article-journal": "journal_article",
    "article-magazine": "journal_article",
    "article-newspaper": "journal_article",
    "review": "journal_article",
    "jour": "journal_article",
    "ejour": "journal_article",
    "journal article": "journal_article",
    "期刊": "journal_article",
    "j": "journal_article",
    "inproceedings": "conference_paper",
    "conference": "conference_paper",
    "conference_paper": "conference_paper",
    "paper-conference": "conference_paper",
    "proceedings": "conference_paper",
    "proceedings-article": "conference_paper",
    "conf": "conference_paper",
    "cpaper": "conference_paper",
    "conference paper": "conference_paper",
    "会议": "conference_paper",
    "c": "conference_paper",
    "book": "book",
    "m": "book",
    "图书": "book",
    "incollection": "book_chapter",
    "inbook": "book_chapter",
    "book_chapter": "book_chapter",
    "book-chapter": "book_chapter",
    "chapter": "book_chapter",
    "chap": "book_chapter",
    "phdthesis": "thesis",
    "mastersthesis": "thesis",
    "thesis": "thesis",
    "thes": "thesis",
    "dissertation": "thesis",
    "学位论文": "thesis",
    "博士": "thesis",
    "硕士": "thesis",
    "d": "thesis",
    "techreport": "report",
    "report": "report",
    "rprt": "report",
    "r": "report",
    "unpublished": "preprint",
    "preprint": "preprint",
    "manuscript": "preprint",
    "misc": "other",
    "online": "webpage",
    "webpage": "webpage",
    "elec": "webpage",
    "patent": "patent",
    "pat": "patent",
    "standard": "standard",
    "std": "standard",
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
    "other": "Z",
}

SUPPORTED_CITATION_STYLES: Set[str] = {
    "ieee",
    "gbt7714_numeric",
    "gbt7714_author_year",
    "apa7",
    "nature",
    "latex_cite",
}


def utc_now_iso() -> str:
    return datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def sha256_text(text: str) -> str:
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()


def read_text(path: Path) -> str:
    raw = path.read_bytes()
    for enc in ("utf-8-sig", "utf-8", "gb18030", "latin-1"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def write_text_atomic(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=str(path.parent))
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            f.write(content)
        os.replace(str(tmp_path), str(path))
    except Exception:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise


def read_json(path: Path) -> Any:
    return json.loads(read_text(path))


def write_json_atomic(path: Path, obj: Any) -> None:
    text = json.dumps(obj, ensure_ascii=False, indent=2) + "\n"
    write_text_atomic(path, text)


def has_cjk(text: str) -> bool:
    return bool(re.search(r"[\u4e00-\u9fff]", text or ""))


def cjk_ratio(text: str) -> float:
    if not text:
        return 0.0
    non_ws = [ch for ch in text if not ch.isspace()]
    if not non_ws:
        return 0.0
    cjk_count = sum(1 for ch in non_ws if "\u4e00" <= ch <= "\u9fff")
    return cjk_count / len(non_ws)


def detect_language(text: str, default: str = "en") -> str:
    if not text or not text.strip():
        return default
    ratio = cjk_ratio(text)
    if ratio >= 0.12:
        return "zh"
    return "en"


def normalize_whitespace(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip()


def clean_latex_markup(text: str) -> str:
    if not text:
        return ""
    s = text
    # Strip outer braces repeatedly for titles like {{Deep Graph Learning}}
    s = re.sub(r"\\(?:textbf|textit|emph|textrm|texttt|mathrm)\{([^{}]*)\}", r"\1", s)
    s = s.replace("\\&", "&").replace("\\%", "%").replace("\\_", "_")
    s = s.replace("{", "").replace("}", "")
    return normalize_whitespace(s)


def split_sentences(text: str) -> List[str]:
    """Split English or Chinese academic prose into individual sentences cleanly."""
    if not text or not text.strip():
        return []
    # Protect common academic abbreviations before sentence splitting
    protected = text
    abbrev_map = {
        "et al.": "et al<DOT>",
        "e.g.": "e<DOT>g<DOT>",
        "i.e.": "i<DOT>e<DOT>",
        "Fig.": "Fig<DOT>",
        "Figs.": "Figs<DOT>",
        "Tab.": "Tab<DOT>",
        "Eq.": "Eq<DOT>",
        "Eqs.": "Eqs<DOT>",
        "Sec.": "Sec<DOT>",
        "Ref.": "Ref<DOT>",
        "vs.": "vs<DOT>",
        "cf.": "cf<DOT>",
        "al.": "al<DOT>",
    }
    for k, v in abbrev_map.items():
        protected = protected.replace(k, v)
    # Protect decimal numbers and section numbers like 3.2
    protected = re.sub(r"(\d)\.(\d)", r"\1<DEC>\2", protected)

    parts = re.split(r"(?<=[.!?。！？；;])\s+|\n+", protected)
    out: List[str] = []
    for p in parts:
        restored = p.replace("<DOT>", ".").replace("<DEC>", ".").strip()
        if restored:
            out.append(restored)
    return out


def surname_to_slug(surname: str) -> str:
    s = (surname or "").strip()
    if not s:
        return "anon"
    if s[:2] in CJK_SURNAME_PINYIN:
        return CJK_SURNAME_PINYIN[s[:2]]
    if s[0] in CJK_SURNAME_PINYIN:
        return CJK_SURNAME_PINYIN[s[0]]
    ascii_s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode("ascii")
    ascii_s = re.sub(r"[^a-zA-Z0-9]", "", ascii_s).lower()
    if ascii_s:
        return ascii_s
    return "work" + hashlib.md5(s.encode("utf-8")).hexdigest()[:4]


def _load_pymupdf() -> Any:
    if importlib.util.find_spec("pymupdf") is not None:
        import pymupdf  # type: ignore
        return pymupdf
    if importlib.util.find_spec("fitz") is not None:
        import fitz  # type: ignore
        return fitz
    return None


def probe_environment(resources_yaml_path: Optional[Path] = None) -> Dict[str, Any]:
    py_modules = {}
    for mod in ("pymupdf", "fitz", "pypdf", "docx", "reportlab", "matplotlib", "yaml", "lxml"):
        py_modules[mod] = importlib.util.find_spec(mod) is not None

    binaries = {}
    for cmd in ("xelatex", "pdflatex", "lualatex", "soffice", "libreoffice", "pandoc", "pdftoppm"):
        binaries[cmd] = shutil.which(cmd) is not None

    declared_resources: Dict[str, Any] = {}
    candidates: List[Path] = []
    if resources_yaml_path:
        candidates.append(resources_yaml_path)
    candidates.extend([
        Path("/app/environment/resources.yaml"),
        Path("environment/resources.yaml"),
    ])
    for cand in candidates:
        if cand.exists() and cand.is_file():
            raw_yaml = read_text(cand)
            declared_resources["path"] = str(cand)
            if py_modules.get("yaml"):
                try:
                    import yaml  # type: ignore
                    loaded = yaml.safe_load(raw_yaml)
                    if isinstance(loaded, dict):
                        declared_resources["parsed"] = loaded
                except Exception:
                    declared_resources["raw_preview"] = raw_yaml[:1000]
            else:
                declared_resources["raw_preview"] = raw_yaml[:1000]
            break

    return {
        "os": platform.system(),
        "python_version": platform.python_version(),
        "python_modules": py_modules,
        "binaries": binaries,
        "declared_resources": declared_resources,
    }


# ---------------------------------------------------------------------------
# Multi-Format Document & Table Extraction
# ---------------------------------------------------------------------------

def extract_pdf_text(path: Path, max_pages: int = 60) -> str:
    mupdf = _load_pymupdf()
    if mupdf is not None:
        try:
            doc = mupdf.open(str(path))
            pages = []
            for idx in range(min(len(doc), max_pages)):
                page_txt = doc[idx].get_text("text") or ""
                if page_txt.strip():
                    pages.append(f"[Page {idx + 1}]\n{page_txt.strip()}")
            doc.close()
            if pages:
                return "\n\n".join(pages)
        except Exception:
            pass

    if importlib.util.find_spec("pypdf") is not None:
        try:
            from pypdf import PdfReader  # type: ignore
            reader = PdfReader(str(path))
            pages = []
            for idx, page in enumerate(reader.pages[:max_pages]):
                page_txt = page.extract_text() or ""
                if page_txt.strip():
                    pages.append(f"[Page {idx + 1}]\n{page_txt.strip()}")
            if pages:
                return "\n\n".join(pages)
        except Exception:
            pass

    return ""


def extract_docx_text_and_tables(path: Path) -> Tuple[str, List[Dict[str, Any]]]:
    tables_out: List[Dict[str, Any]] = []
    if importlib.util.find_spec("docx") is not None:
        try:
            import docx  # type: ignore
            doc = docx.Document(str(path))
            lines: List[str] = []
            for p in doc.paragraphs:
                txt = (p.text or "").strip()
                if not txt:
                    continue
                style_name = (p.style.name if p.style else "") or ""
                if "Heading 1" in style_name:
                    lines.append(f"# {txt}")
                elif "Heading 2" in style_name:
                    lines.append(f"## {txt}")
                elif "Heading 3" in style_name:
                    lines.append(f"### {txt}")
                else:
                    lines.append(txt)
            for t_idx, tbl in enumerate(doc.tables, start=1):
                rows = []
                for row in tbl.rows:
                    rows.append([normalize_whitespace(cell.text) for cell in row.cells])
                if rows:
                    tables_out.append({
                        "table_index": t_idx,
                        "label": f"Table {t_idx}",
                        "rows": rows,
                    })
                    md_rows = [" | ".join(r) for r in rows]
                    lines.append(f"\n[Table {t_idx}]\n" + "\n".join(md_rows))
            return "\n\n".join(lines), tables_out
        except Exception:
            pass

    # Pure-stdlib XML fallback for .docx
    try:
        with zipfile.ZipFile(path, "r") as zf:
            xml_bytes = zf.read("word/document.xml")
        root = ET.fromstring(xml_bytes)
        ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
        paragraphs: List[str] = []
        for p in root.findall(".//w:body/w:p", ns):
            runs = [t.text for t in p.findall(".//w:t", ns) if t.text]
            txt = "".join(runs).strip()
            if txt:
                paragraphs.append(txt)
        for t_idx, tbl in enumerate(root.findall(".//w:body/w:tbl", ns), start=1):
            rows = []
            for tr in tbl.findall("./w:tr", ns):
                row_cells = []
                for tc in tr.findall("./w:tc", ns):
                    cell_txt = "".join(t.text for t in tc.findall(".//w:t", ns) if t.text)
                    row_cells.append(normalize_whitespace(cell_txt))
                if row_cells:
                    rows.append(row_cells)
            if rows:
                tables_out.append({"table_index": t_idx, "label": f"Table {t_idx}", "rows": rows})
                paragraphs.append(f"[Table {t_idx}]\n" + "\n".join(" | ".join(r) for r in rows))
        return "\n\n".join(paragraphs), tables_out
    except Exception:
        return "", []


def extract_markdown_tables(text: str) -> List[Dict[str, Any]]:
    lines = text.splitlines()
    tables: List[Dict[str, Any]] = []
    i = 0
    t_idx = 0
    while i < len(lines):
        ln = lines[i].strip()
        if ln.startswith("|") and ln.endswith("|") and i + 1 < len(lines):
            sep = lines[i + 1].strip()
            if re.match(r"^\|[\s:\-\|]+\|$", sep):
                t_idx += 1
                caption = ""
                for back in range(max(0, i - 3), i):
                    cand = lines[back].strip()
                    if cand and not cand.startswith("|"):
                        caption = cand
                block_rows: List[List[str]] = []
                header_cells = [c.strip() for c in ln.strip("|").split("|")]
                block_rows.append(header_cells)
                j = i + 2
                while j < len(lines) and lines[j].strip().startswith("|"):
                    row_cells = [c.strip() for c in lines[j].strip().strip("|").split("|")]
                    block_rows.append(row_cells)
                    j += 1
                label_match = re.search(r"(?:Table|Tab\.?|表)\s*([0-9A-Za-z]+)", caption, re.I)
                label = f"Table {label_match.group(1)}" if label_match else f"Table {t_idx}"
                tables.append({
                    "table_index": t_idx,
                    "label": label,
                    "caption": caption,
                    "rows": block_rows,
                })
                i = j
                continue
        i += 1
    return tables


def extract_document_text_and_tables(path: Path) -> Tuple[str, List[Dict[str, Any]]]:
    ext = path.suffix.lower()
    if ext == ".pdf":
        txt = extract_pdf_text(path)
        return txt, extract_markdown_tables(txt)
    if ext == ".docx":
        return extract_docx_text_and_tables(path)
    if ext in (".csv", ".tsv"):
        raw = read_text(path)
        delim = "\t" if ext == ".tsv" else ","
        reader = csv.reader(io.StringIO(raw), delimiter=delim)
        rows = [[c.strip() for c in r] for r in reader if any(c.strip() for c in r)]
        if not rows:
            return "", []
        tbl = {
            "table_index": 1,
            "label": path.stem,
            "caption": path.name,
            "rows": rows,
        }
        rendered = "\n".join(" | ".join(r) for r in rows)
        return rendered, [tbl]
    if ext == ".json":
        try:
            obj = read_json(path)
            return json.dumps(obj, ensure_ascii=False, indent=2), []
        except Exception:
            return read_text(path), []
    txt = read_text(path)
    return txt, extract_markdown_tables(txt)


# ---------------------------------------------------------------------------
# Numeric & Internal Artifact Extraction
# ---------------------------------------------------------------------------

def canonicalize_artifact_ref(token: str) -> Optional[str]:
    """Normalize references like 'Table 1', 'Tab. 1', '表1', 'Fig. 2', 'Eq. (3)', 'Sec. 3.1'."""
    if not token:
        return None
    s = token.strip()
    # LaTeX \ref{...} or \label{...}
    m_tex = re.match(r"^\\(?:ref|eqref|autoref|cref|label)\{([^{}]+)\}$", s, re.I)
    if m_tex:
        return f"label:{m_tex.group(1).strip().lower()}"
    if s.lower().startswith("label:"):
        return s.lower()

    patterns = [
        (r"^(?:table|tab\.?|表)\s*([0-9]+|[ivx]+|[a-z]\d*)\b", "table"),
        (r"^(?:figure|fig\.?|figs\.?|图)\s*([0-9]+|[ivx]+|[a-z]\d*)\b", "figure"),
        (r"^(?:equation|eq\.?|eqs\.?|公式|式)\s*\(?([0-9]+|[a-z]\d*)\)?", "equation"),
        (r"^(?:algorithm|alg\.?|算法)\s*([0-9]+)\b", "algorithm"),
        (r"^(?:section|sec\.?|§|第)\s*([0-9]+(?:\.[0-9]+)*)\s*(?:节|章)?", "section"),
    ]
    for pat, kind in patterns:
        m = re.match(pat, s, re.I)
        if m:
            return f"{kind}:{m.group(1).lower()}"
    return None


def extract_artifact_mentions_from_text(text: str) -> List[Dict[str, str]]:
    """Find all explicit Table/Figure/Equation/Algorithm/Section mentions in text."""
    if not text:
        return []
    mentions: List[Dict[str, str]] = []
    seen: Set[Tuple[str, str]] = set()
    regexes = [
        (r"\b(?:Table|Tab\.)\s*([0-9]+|[A-Z]\d+)\b", "table"),
        (r"表\s*([0-9]+|[A-Z]\d+)", "table"),
        (r"\b(?:Figure|Fig\.|Figs\.)\s*([0-9]+|[A-Z]\d+)\b", "figure"),
        (r"图\s*([0-9]+|[A-Z]\d+)", "figure"),
        (r"\b(?:Equation|Eq\.|Eqs\.)\s*\(?([0-9]+)\)?", "equation"),
        (r"(?:公式|式)\s*[\(（]?([0-9]+)[\)）]?", "equation"),
        (r"\b(?:Algorithm|Alg\.)\s*([0-9]+)\b", "algorithm"),
        (r"算法\s*([0-9]+)", "algorithm"),
        (r"\b(?:Section|Sec\.)\s*([0-9]+(?:\.[0-9]+)*)\b", "section"),
        (r"第\s*([0-9]+(?:\.[0-9]+)*)\s*(?:节|章)", "section"),
        (r"\\(?:ref|eqref|autoref|cref|label)\{([^{}]+)\}", "label"),
    ]
    for pat, kind in regexes:
        for m in re.finditer(pat, text):
            raw = m.group(0).strip()
            ident = m.group(1).strip().lower()
            canon = f"{kind}:{ident}"
            if (canon, raw) not in seen:
                seen.add((canon, raw))
                start = max(0, m.start() - 40)
                end = min(len(text), m.end() + 80)
                mentions.append({
                    "canonical_id": canon,
                    "kind": kind,
                    "raw_label": raw,
                    "context": normalize_whitespace(text[start:end]),
                })
    return mentions


def extract_numbers_with_context(text: str) -> List[Dict[str, Any]]:
    """Extract quantitative metric values, percentages, and multipliers with sentence context."""
    if not text:
        return []
    out: List[Dict[str, Any]] = []
    # Strip [cite:...] and \cite{...} and canonical artifact tokens first so Table 1 / [1] aren't misread as metrics
    cleaned_sents = split_sentences(text)
    ignore_artifact_pat = re.compile(
        r"\b(?:Table|Tab\.?|Figure|Fig\.?|Figs\.?|Equation|Eq\.?|Section|Sec\.?|Algorithm|Alg\.?|Page|Vol\.?|No\.?|pp\.?)\s*\(?[0-9]+(?:\.[0-9]+)*\)?",
        re.I,
    )
    ignore_zh_artifact_pat = re.compile(r"(?:表|图|式|公式|算法|第)\s*[\(（]?[0-9]+(?:\.[0-9]+)*[\)）]?\s*(?:节|章|步|个|类|种|条|篇|维|层|阶段|轮)?")

    num_pat = re.compile(
        r"(?<![A-Za-z0-9_])([+\-]?\d{1,3}(?:,\d{3})+|[+\-]?\d+(?:\.\d+)?)\s*(%|×|x\b|ms\b|s\b|fps\b|Hz\b|dB\b|GB\b|MB\b|kHz\b|mAP\b)?",
        re.I,
    )

    for sent in cleaned_sents:
        scrubbed = re.sub(r"\[cite:[^\]]+\]", " ", sent)
        scrubbed = re.sub(r"\\cite[a-zA-Z]*\{[^{}]+\}", " ", scrubbed)
        scrubbed = re.sub(r"\[\d+(?:\s*[\-,–]\s*\d+)*\]", " ", scrubbed)
        scrubbed = ignore_artifact_pat.sub(" ", scrubbed)
        scrubbed = ignore_zh_artifact_pat.sub(" ", scrubbed)
        # Ignore 2D / 3D / L1 / L2 / ResNet50-like tokens handled by lookbehind, also ignore 4-digit years 1900-2099 without decimals/units
        for m in num_pat.finditer(scrubbed):
            raw_num = m.group(1)
            unit = (m.group(2) or "").strip()
            clean_digits = raw_num.replace(",", "")
            try:
                val = float(clean_digits)
            except ValueError:
                continue
            # Skip standalone years 1950..2035 when unit is empty and no decimal point
            if not unit and "." not in clean_digits and 1950 <= val <= 2035:
                continue
            # Skip small standalone integers 0..10 without decimals or units (e.g. "two routes", "3 modules", "1-to-1")
            if not unit and "." not in clean_digits and abs(val) <= 12:
                continue
            out.append({
                "raw": f"{raw_num}{unit}",
                "numeric_value": val,
                "unit": unit.lower(),
                "is_percent": unit == "%",
                "is_multiplier": unit.lower() in ("x", "×"),
                "has_decimal": "." in clean_digits,
                "context_sentence": normalize_whitespace(sent),
            })
    return out


# ---------------------------------------------------------------------------
# Multi-Format Literature / Bibliography Parsing
# ---------------------------------------------------------------------------

def parse_author_string(raw_author: str) -> List[Dict[str, str]]:
    if not raw_author:
        return []
    s = clean_latex_markup(raw_author)
    if not s:
        return []
    # Split on BibTeX ' and ' / APA ' & ' or Chinese/semicolon separators
    if re.search(r"(?:,\s*|\s+)(?:and|&)\s+", s, re.I):
        raw_parts = re.split(r",?\s+(?:and|&)\s+", s, flags=re.I)
        parts = []
        for rp in raw_parts:
            # Handle multi-author APA prefix like 'Miller, L., Chen, W.'
            parts.extend(re.split(r"(?<=\.)\s*,\s+", rp))
    elif ";" in s or "；" in s:
        parts = re.split(r"[;；]+", s)
    elif has_cjk(s) and ("," in s or "，" in s or "、" in s):
        parts = re.split(r"[,，、]+", s)
    else:
        parts = [s]

    authors: List[Dict[str, str]] = []
    for p in parts:
        p = p.strip().strip(",")
        if not p or p.lower() in ("others", "et al", "et al.", "等"):
            continue
        if has_cjk(p):
            surname = p[:2] if p[:2] in CJK_SURNAME_PINYIN else p[:1]
            given = p[len(surname):]
            authors.append({"family": surname, "given": given, "literal": p})
        elif "," in p:
            segs = [x.strip() for x in p.split(",", 1)]
            authors.append({"family": segs[0], "given": segs[1] if len(segs) > 1 else "", "literal": p})
        else:
            tokens = p.split()
            if len(tokens) == 1:
                authors.append({"family": tokens[0], "given": "", "literal": p})
            else:
                authors.append({"family": tokens[-1], "given": " ".join(tokens[:-1]), "literal": p})
    return authors


def make_canonical_entry(
    raw_fields: Dict[str, Any],
    source_file: str,
    fallback_idx: int = 1,
) -> Dict[str, Any]:
    title = clean_latex_markup(str(raw_fields.get("title") or "")).strip()
    year_raw = str(raw_fields.get("year") or "")
    ym = re.search(r"\b(19\d{2}|20\d{2})\b", year_raw)
    year = ym.group(1) if ym else ""

    authors_in = raw_fields.get("authors")
    if authors_in is None:
        authors_in = raw_fields.get("author")
    authors: List[Dict[str, str]] = []
    if isinstance(authors_in, list):
        for a in authors_in:
            if isinstance(a, dict):
                fam = clean_latex_markup(str(a.get("family") or a.get("last") or ""))
                giv = clean_latex_markup(str(a.get("given") or a.get("first") or ""))
                lit = clean_latex_markup(str(a.get("literal") or a.get("name") or f"{giv} {fam}".strip()))
                if not fam and lit:
                    parsed = parse_author_string(lit)
                    if parsed:
                        authors.append(parsed[0])
                        continue
                if fam or lit:
                    authors.append({"family": fam or lit, "given": giv, "literal": lit or fam})
            elif isinstance(a, str):
                authors.extend(parse_author_string(a))
    elif isinstance(authors_in, str):
        authors = parse_author_string(authors_in)

    first_surname = authors[0]["family"] if authors else ""
    raw_key = str(raw_fields.get("citekey") or raw_fields.get("work_id") or raw_fields.get("id") or "").strip()
    raw_key = re.sub(r"[^A-Za-z0-9_:\-]", "", raw_key)
    if not raw_key:
        title_word = re.findall(r"[A-Za-z0-9]+", title.lower())
        tw = title_word[0] if title_word else f"ref{fallback_idx:02d}"
        raw_key = f"{surname_to_slug(first_surname)}{year or 'nd'}{tw[:10]}"

    raw_type_val = raw_fields.get("entry_type") or raw_fields.get("type")
    if not raw_type_val and raw_fields.get("booktitle"):
        raw_type_val = "inproceedings"
    raw_type = str(raw_type_val or "article").strip().lower()
    entry_type = CANONICAL_ENTRY_TYPES.get(raw_type, "journal_article")

    venue = clean_latex_markup(str(
        raw_fields.get("venue")
        or raw_fields.get("journal")
        or raw_fields.get("booktitle")
        or raw_fields.get("container-title")
        or ""
    ))
    doi = str(raw_fields.get("doi") or raw_fields.get("DOI") or "").strip()
    doi = re.sub(r"^https?://(?:dx\.)?doi\.org/", "", doi, flags=re.I)

    abstract_parts = []
    for k in ("abstract", "notes", "note", "annote", "summary", "key_findings", "limitations", "explicit_limitations"):
        val = raw_fields.get(k)
        if isinstance(val, list):
            val = "; ".join(str(x) for x in val if x)
        if val and str(val).strip():
            abstract_parts.append(clean_latex_markup(str(val)))
    abstract_or_notes = "\n".join(dict.fromkeys(abstract_parts))

    full_text_body = str(raw_fields.get("full_text") or "").strip()
    if full_text_body:
        evidence_level = "full_text"
    elif abstract_or_notes or raw_fields.get("limitations") or raw_fields.get("method_route"):
        evidence_level = "abstract_or_notes"
    else:
        evidence_level = "metadata_only"

    missing_fields = []
    if not authors:
        missing_fields.append("authors")
    if not year:
        missing_fields.append("year")
    if not title:
        missing_fields.append("title")
    if not venue and entry_type in ("journal_article", "conference_paper"):
        missing_fields.append("venue")

    evidence_text_for_nums = "\n".join(filter(None, [title, abstract_or_notes, full_text_body]))
    reported_nums = extract_numbers_with_context(evidence_text_for_nums)

    return {
        "work_id": raw_key,
        "citekey": raw_key,
        "entry_type": entry_type,
        "authors": authors,
        "first_author_surname": first_surname,
        "first_author_pinyin": surname_to_slug(first_surname),
        "year": year,
        "title": title,
        "venue": venue,
        "volume": str(raw_fields.get("volume") or "").strip(),
        "issue": str(raw_fields.get("issue") or raw_fields.get("number") or "").strip(),
        "pages": str(raw_fields.get("pages") or raw_fields.get("page") or "").strip().replace("--", "-"),
        "doi": doi,
        "url": str(raw_fields.get("url") or raw_fields.get("URL") or "").strip(),
        "abstract_or_notes": abstract_or_notes,
        "problem_setting_hint": str(raw_fields.get("problem_setting") or "").strip(),
        "method_route_hint": str(raw_fields.get("method_route") or "").strip(),
        "limitations_hint": str(raw_fields.get("limitations") or raw_fields.get("explicit_limitations") or "").strip(),
        "applicable_conditions_hint": str(raw_fields.get("applicable_conditions") or "").strip(),
        "data_and_eval_hint": str(raw_fields.get("data_and_eval_regime") or "").strip(),
        "reported_numbers": reported_nums,
        "evidence_level": evidence_level,
        "missing_fields": missing_fields,
        "source_files": [source_file],
    }


def parse_bibtex_text(text: str, source_file: str) -> List[Dict[str, Any]]:
    entries: List[Dict[str, Any]] = []
    pos = 0
    n = len(text)
    idx = 0
    while pos < n:
        at = text.find("@", pos)
        if at == -1:
            break
        m_head = re.match(r"@\s*([A-Za-z]+)\s*[\{\(]", text[at:])
        if not m_head:
            pos = at + 1
            continue
        etype = m_head.group(1).lower()
        open_char = text[at + m_head.end() - 1]
        close_char = "}" if open_char == "{" else ")"
        cur = at + m_head.end()
        depth = 1
        in_quotes = False
        while cur < n and depth > 0:
            ch = text[cur]
            if ch == '"' and (cur == 0 or text[cur - 1] != "\\"):
                in_quotes = not in_quotes
            elif not in_quotes:
                if ch == open_char:
                    depth += 1
                elif ch == close_char:
                    depth -= 1
            cur += 1
        body = text[at + m_head.end(): cur - 1].strip()
        pos = cur
        if etype in ("comment", "preamble", "string"):
            continue
        comma = body.find(",")
        if comma == -1:
            continue
        citekey = body[:comma].strip()
        fields_str = body[comma + 1:]
        fields: Dict[str, Any] = {"citekey": citekey, "entry_type": etype}

        fpos = 0
        fn = len(fields_str)
        while fpos < fn:
            m_fn = re.search(r"([A-Za-z0-9_\-]+)\s*=\s*", fields_str[fpos:])
            if not m_fn:
                break
            fname = m_fn.group(1).lower()
            vstart = fpos + m_fn.end()
            while vstart < fn and fields_str[vstart].isspace():
                vstart += 1
            if vstart >= fn:
                break
            if fields_str[vstart] == "{":
                bdepth = 1
                vcur = vstart + 1
                while vcur < fn and bdepth > 0:
                    if fields_str[vcur] == "{":
                        bdepth += 1
                    elif fields_str[vcur] == "}":
                        bdepth -= 1
                    vcur += 1
                fval = fields_str[vstart + 1: vcur - 1]
                fpos = vcur
            elif fields_str[vstart] == '"':
                vcur = vstart + 1
                while vcur < fn:
                    if fields_str[vcur] == '"' and fields_str[vcur - 1] != "\\":
                        break
                    vcur += 1
                fval = fields_str[vstart + 1: vcur]
                fpos = vcur + 1
            else:
                m_bare = re.match(r"([^,\n\r\}]+)", fields_str[vstart:])
                fval = m_bare.group(1).strip() if m_bare else ""
                fpos = vstart + len(fval)

            if fname == "author":
                fields["authors"] = fval
            else:
                fields[fname] = fval

            while fpos < fn and fields_str[fpos] in " \t\r\n,":
                fpos += 1

        idx += 1
        if fields.get("title") or fields.get("authors"):
            entries.append(make_canonical_entry(fields, source_file, fallback_idx=idx))
    return entries


def parse_ris_text(text: str, source_file: str) -> List[Dict[str, Any]]:
    entries: List[Dict[str, Any]] = []
    cur: Dict[str, Any] = {}
    authors: List[str] = []
    last_tag = ""
    idx = 0

    def flush() -> None:
        nonlocal cur, authors, idx
        if cur.get("title") or authors:
            idx += 1
            cur["authors"] = authors
            if cur.get("sp") and cur.get("ep"):
                cur["pages"] = f"{cur['sp']}-{cur['ep']}"
            elif cur.get("sp"):
                cur["pages"] = cur["sp"]
            entries.append(make_canonical_entry(cur, source_file, fallback_idx=idx))
        cur = {}
        authors = []

    for raw_ln in text.splitlines():
        ln = raw_ln.rstrip()
        m = re.match(r"^([A-Z0-9]{2})\s{2}-\s?(.*)$", ln)
        if m:
            tag, val = m.group(1), m.group(2).strip()
            last_tag = tag
            if tag == "TY":
                flush()
                cur["entry_type"] = val
            elif tag == "ER":
                flush()
                last_tag = ""
            elif tag in ("AU", "A1", "A2"):
                authors.append(val)
            elif tag in ("TI", "T1"):
                cur["title"] = val
            elif tag in ("PY", "Y1", "DA"):
                cur["year"] = val
            elif tag in ("JO", "JF", "T2", "JA"):
                cur.setdefault("venue", val)
            elif tag == "VL":
                cur["volume"] = val
            elif tag == "IS":
                cur["issue"] = val
            elif tag == "SP":
                cur["sp"] = val
            elif tag == "EP":
                cur["ep"] = val
            elif tag == "DO":
                cur["doi"] = val
            elif tag == "UR":
                cur["url"] = val
            elif tag in ("AB", "N2"):
                cur["abstract"] = (cur.get("abstract", "") + " " + val).strip()
            elif tag == "N1":
                cur["notes"] = (cur.get("notes", "") + " " + val).strip()
            elif tag == "ID":
                cur["citekey"] = val
        elif ln.strip() and last_tag in ("AB", "N2", "TI", "T1"):
            key = "abstract" if last_tag in ("AB", "N2") else "title"
            cur[key] = (cur.get(key, "") + " " + ln.strip()).strip()
    flush()
    return entries


def parse_enw_text(text: str, source_file: str) -> List[Dict[str, Any]]:
    entries: List[Dict[str, Any]] = []
    cur: Dict[str, Any] = {}
    authors: List[str] = []
    idx = 0

    def flush() -> None:
        nonlocal cur, authors, idx
        if cur.get("title") or authors:
            idx += 1
            cur["authors"] = authors
            entries.append(make_canonical_entry(cur, source_file, fallback_idx=idx))
        cur = {}
        authors = []

    for raw_ln in text.splitlines():
        ln = raw_ln.strip()
        if not ln:
            flush()
            continue
        m = re.match(r"^%([0A-Z!@])\s+(.*)$", ln)
        if not m:
            continue
        tag, val = m.group(1), m.group(2).strip()
        if tag == "0":
            flush()
            cur["entry_type"] = val
        elif tag == "A":
            authors.append(val)
        elif tag == "T":
            cur["title"] = val
        elif tag == "D":
            cur["year"] = val
        elif tag in ("J", "B"):
            cur.setdefault("venue", val)
        elif tag == "V":
            cur["volume"] = val
        elif tag == "N":
            cur["issue"] = val
        elif tag == "P":
            cur["pages"] = val
        elif tag == "R":
            cur["doi"] = val
        elif tag == "U":
            cur["url"] = val
        elif tag == "X":
            cur["abstract"] = val
        elif tag == "Z":
            cur["notes"] = val
        elif tag == "F":
            cur["citekey"] = val
    flush()
    return entries


def parse_cnki_text(text: str, source_file: str) -> List[Dict[str, Any]]:
    entries: List[Dict[str, Any]] = []
    if re.search(r"^(?:SrcDatabase|Title-题名|Author-作者)", text, re.M):
        blocks = re.split(r"\n\s*\n+|(?=^SrcDatabase)", text, flags=re.M)
        for idx, blk in enumerate(blocks, start=1):
            cur: Dict[str, Any] = {"entry_type": "journal_article"}
            for ln in blk.splitlines():
                ln = ln.strip()
                if ln.startswith("Title-题名:"):
                    cur["title"] = ln.split(":", 1)[1].strip()
                elif ln.startswith("Author-作者:"):
                    cur["authors"] = ln.split(":", 1)[1].strip()
                elif ln.startswith("Source-文献来源:"):
                    cur["venue"] = ln.split(":", 1)[1].strip()
                elif ln.startswith("PubTime-发表时间:") or ln.startswith("Year-年:"):
                    cur["year"] = ln.split(":", 1)[1].strip()
                elif ln.startswith("Summary-摘要:"):
                    cur["abstract"] = ln.split(":", 1)[1].strip()
                elif ln.startswith("DOI-DOI:") or ln.upper().startswith("DOI:"):
                    cur["doi"] = ln.split(":", 1)[1].strip()
            if cur.get("title"):
                entries.append(make_canonical_entry(cur, source_file, fallback_idx=idx))
        return entries

    # CNKI Refworks format (RT / T1 / A1 / JF / YR / AB)
    cur_rw: Dict[str, Any] = {}
    authors_rw: List[str] = []
    idx = 0

    def flush_rw() -> None:
        nonlocal cur_rw, authors_rw, idx
        if cur_rw.get("title"):
            idx += 1
            cur_rw["authors"] = authors_rw
            entries.append(make_canonical_entry(cur_rw, source_file, fallback_idx=idx))
        cur_rw = {}
        authors_rw = []

    for ln in text.splitlines():
        ln = ln.strip()
        if not ln:
            flush_rw()
            continue
        m = re.match(r"^(RT|T1|A1|JF|JO|YR|VO|IS|OP|DO|AB|UL)\s+(.*)$", ln)
        if not m:
            continue
        tag, val = m.group(1), m.group(2).strip()
        if tag == "RT":
            flush_rw()
            cur_rw["entry_type"] = val
        elif tag == "T1":
            cur_rw["title"] = val
        elif tag == "A1":
            authors_rw.extend([x.strip() for x in re.split(r"[;；,，]+", val) if x.strip()])
        elif tag in ("JF", "JO"):
            cur_rw["venue"] = val
        elif tag == "YR":
            cur_rw["year"] = val
        elif tag == "VO":
            cur_rw["volume"] = val
        elif tag == "IS":
            cur_rw["issue"] = val
        elif tag == "OP":
            cur_rw["pages"] = val
        elif tag == "DO":
            cur_rw["doi"] = val
        elif tag == "AB":
            cur_rw["abstract"] = val
    flush_rw()
    return entries


def parse_json_literature(data: Any, source_file: str) -> List[Dict[str, Any]]:
    items: List[Dict[str, Any]] = []
    if isinstance(data, list):
        items = [x for x in data if isinstance(x, dict)]
    elif isinstance(data, dict):
        for k in ("works", "papers", "references", "items", "entries", "records", "literature"):
            if isinstance(data.get(k), list):
                items = [x for x in data[k] if isinstance(x, dict)]
                break
    out: List[Dict[str, Any]] = []
    for idx, item in enumerate(items, start=1):
        fields = dict(item)
        if "author" in fields and "authors" not in fields:
            fields["authors"] = fields["author"]
        if "issued" in fields and isinstance(fields["issued"], dict) and not fields.get("year"):
            dp = fields["issued"].get("date-parts")
            if isinstance(dp, list) and dp and isinstance(dp[0], list) and dp[0]:
                fields["year"] = str(dp[0][0])
        if fields.get("title") or fields.get("authors"):
            out.append(make_canonical_entry(fields, source_file, fallback_idx=idx))
    return out


def parse_single_formatted_ref(
    raw_line: str,
    source_file: str,
    fallback_idx: int = 1,
) -> Optional[Dict[str, Any]]:
    s = (raw_line or "").strip()
    if not s:
        return None
    body = re.sub(r"^(?:\[\d+\]|\d+\.|[-*+])\s+", "", s).strip()
    if not body:
        return None

    doi = ""
    dm = re.search(r"(?:doi\s*[:：]\s*|https?://(?:dx\.)?doi\.org/)(10\.\d{4,9}/[^\s,;]+)", body, re.I)
    if dm:
        doi = dm.group(1).rstrip(".")

    ym = re.search(r"\b(19\d{2}|20\d{2})\b", body)
    year = ym.group(1) if ym else ""
    authors_part = ""
    title_part = ""
    venue_part = ""
    entry_type = "journal_article"

    m_apa = re.match(r"^([^\(]+?)\s*\(\s*(19\d{2}|20\d{2})[a-z]?\s*\)\.?\s*([^\.]+?)(?:\.\s*(.*))?$", body)
    m_ieee = re.match(r'^([^"“]+?),\s*["“]([^"”]+)["”],?\s*(.*)$', body)
    m_gbt = re.match(r"^([^.。]+?)[.。]\s*([^.。]+?)\[(J|C|M|D|R|S|P|EB/OL)\][.。]?\s*(.*)$", body, re.I)

    if m_apa:
        authors_part = m_apa.group(1).strip().rstrip(".")
        year = m_apa.group(2)
        title_part = m_apa.group(3).strip().rstrip(".")
        venue_part = (m_apa.group(4) or "").strip()
    elif m_ieee:
        authors_part = m_ieee.group(1).strip().rstrip(",")
        title_part = m_ieee.group(2).strip().rstrip(",.")
        venue_part = m_ieee.group(3).strip()
    elif m_gbt:
        authors_part = m_gbt.group(1).strip()
        title_part = m_gbt.group(2).strip()
        code = m_gbt.group(3).lower()
        entry_type = CANONICAL_ENTRY_TYPES.get(code, "journal_article")
        venue_part = m_gbt.group(4).strip()
    else:
        segs = [x.strip() for x in re.split(r"\.\s+|．\s*|。\s*", body) if x.strip()]
        if len(segs) >= 3:
            authors_part = segs[0]
            title_part = re.sub(r"\[(?:J|C|M|D|R|S|P|EB/OL)\]$", "", segs[1], flags=re.I).strip()
            venue_part = ". ".join(segs[2:])
        elif len(segs) == 2:
            authors_part = segs[0]
            title_part = re.sub(r"\[(?:J|C|M|D|R|S|P|EB/OL)\]$", "", segs[1], flags=re.I).strip()
        elif year or len(body) >= 12:
            title_part = body

    if not title_part and not authors_part:
        return None
    if not entry_type or entry_type == "journal_article":
        if re.search(r"\b(?:proc\.|proceedings|icra|cvpr|eccv|iccv|icml|neurips|iclr|acl|emnlp|aaai|ijcai)\b", venue_part, re.I):
            entry_type = "conference_paper"

    return make_canonical_entry({
        "authors": authors_part,
        "year": year,
        "title": title_part,
        "venue": venue_part,
        "doi": doi,
        "entry_type": entry_type,
    }, source_file, fallback_idx=fallback_idx)


def parse_formatted_ref_list(text: str, source_file: str) -> List[Dict[str, Any]]:
    entries: List[Dict[str, Any]] = []
    idx = 0
    for ln in text.splitlines():
        s = ln.strip()
        m = re.match(r"^(?:\[(\d+)\]|(\d+)\.)\s+(.+)$", s)
        if not m:
            continue
        idx += 1
        ent = parse_single_formatted_ref(s, source_file, fallback_idx=idx)
        if ent is not None:
            entries.append(ent)
    return entries


def parse_literature_file(path: Path, format_hint: str = "") -> List[Dict[str, Any]]:
    ext = path.suffix.lower()
    src = path.name
    if ext == ".bib" or format_hint == "bibtex":
        return parse_bibtex_text(read_text(path), src)
    if ext == ".ris" or format_hint == "ris":
        return parse_ris_text(read_text(path), src)
    if ext == ".enw" or format_hint == "enw":
        return parse_enw_text(read_text(path), src)
    if ext == ".json" or format_hint == "json_literature":
        return parse_json_literature(read_json(path), src)
    if ext in (".csv", ".tsv") and format_hint == "csv_literature":
        raw = read_text(path)
        delim = "\t" if ext == ".tsv" else ","
        reader = csv.DictReader(io.StringIO(raw), delimiter=delim)
        out = []
        for idx, row in enumerate(reader, start=1):
            norm = {k.strip().lower(): (v or "").strip() for k, v in row.items() if k}
            if "author" in norm and "authors" not in norm:
                norm["authors"] = norm["author"]
            if norm.get("title"):
                out.append(make_canonical_entry(norm, src, fallback_idx=idx))
        return out
    if format_hint in ("cnki_estudy", "cnki_refworks"):
        return parse_cnki_text(read_text(path), src)
    if format_hint == "formatted_list":
        return parse_formatted_ref_list(read_text(path), src)

    # Related paper PDF or Markdown/text note
    txt, _ = extract_document_text_and_tables(path)
    if not txt.strip():
        return []
    # Check if text actually embeds BibTeX blocks
    if re.search(r"@\s*(?:article|inproceedings|book|misc)\s*\{", txt, re.I):
        return parse_bibtex_text(txt, src)
    # Check if Markdown note contains multiple '## Paper:' or '### [citekey]' cards
    cards = re.split(r"(?=^#{2,3}\s+(?:\[?[A-Za-z0-9_\-]+\]?|Paper\s*\d+|文献\s*\d+))", txt, flags=re.M)
    if len(cards) >= 3:
        parsed_cards: List[Dict[str, Any]] = []
        for idx, card in enumerate(cards, start=1):
            if not card.strip():
                continue
            lines = [ln.strip() for ln in card.splitlines() if ln.strip()]
            if not lines:
                continue
            head = re.sub(r"^#{2,3}\s+", "", lines[0]).strip()
            fields: Dict[str, Any] = {"title": head, "abstract": "\n".join(lines[1:])}
            for ln in lines[1:]:
                m_kv = re.match(r"^[-*]?\s*\**(citekey|work_id|id|title|authors?|year|venue|journal|doi|problem_setting|method_route|limitations?|key_findings|applicable_conditions)\**\s*[:：]\s*(.+)$", ln, re.I)
                if m_kv:
                    k = m_kv.group(1).lower()
                    v = m_kv.group(2).strip()
                    if k == "author":
                        k = "authors"
                    if k == "limitation":
                        k = "limitations"
                    fields[k] = v
            if fields.get("title"):
                parsed_cards.append(make_canonical_entry(fields, src, fallback_idx=idx))
        if parsed_cards:
            return parsed_cards

    # Single related paper PDF/MD
    lines = [ln.strip() for ln in txt.splitlines() if ln.strip() and not ln.strip().startswith("[Page ")]
    title = re.sub(r"^#+\s*", "", lines[0]) if lines else path.stem
    ym = re.search(r"\b(19\d{2}|20\d{2})\b", path.name + " " + "\n".join(lines[:15]))
    year = ym.group(1) if ym else ""
    authors_guess = lines[1] if len(lines) > 1 and len(lines[1]) < 140 else ""
    return [make_canonical_entry({
        "title": title[:220],
        "authors": authors_guess,
        "year": year,
        "abstract": "\n".join(lines[:30])[:2500],
        "full_text": txt[:12000] if ext == ".pdf" else "",
    }, src, fallback_idx=1)]


# ---------------------------------------------------------------------------
# Inline case.json Material & Literature Extraction
# ---------------------------------------------------------------------------

INLINE_OWN_KEYS: Tuple[str, ...] = (
    "own_materials",
    "own_work",
    "manuscript_materials",
    "materials",
    "own_manuscript",
    "manuscript",
    "draft",
    "existing_draft",
    "method_notes",
    "method",
    "methods",
    "experiments",
    "results",
    "metrics",
    "own_facts",
    "notes",
)

INLINE_LIT_KEYS: Tuple[str, ...] = (
    "references",
    "literature",
    "literature_sources",
    "bibliography",
    "prior_works",
    "papers",
    "cited_works",
    "bibtex",
    "refs",
    "related_papers",
    "related_work_papers",
)

_SEMANTIC_OWN_SECTION_KEYS: Set[str] = {
    "method_notes", "method", "methods", "experiments", "results", "metrics",
    "limitations", "scope_and_limitations", "abstract", "problem_context",
    "background", "datasets", "ablation",
}

_INLINE_PAYLOAD_KEYS: Set[str] = {
    "content", "text", "body", "markdown", "md", "notes", "abstract", "summary",
    "method", "methods", "method_notes", "experiments", "results", "metrics",
    "limitations", "bibtex", "citation", "references", "title", "authors",
    "author", "rows", "tables", "sections", "method_components", "key_findings",
}

_FILE_EXT_RE = re.compile(
    r"^[\w./\\\-]+\.(?:md|markdown|txt|tex|pdf|docx|doc|bib|ris|enw|nbib|json|csv|tsv|xml|yaml|yml)$",
    re.I,
)

_KEY_UNIT_SUFFIXES: Tuple[Tuple[str, str], ...] = (
    ("_ms", "ms"),
    ("_sec", "s"),
    ("_seconds", "s"),
    ("_s", "s"),
    ("_pct", "%"),
    ("_percent", "%"),
    ("_percentage", "%"),
    ("_fps", "fps"),
    ("_khz", "kHz"),
    ("_hz", "Hz"),
    ("_db", "dB"),
    ("_gb", "GB"),
    ("_mb", "MB"),
    ("_speedup", "x"),
    ("_map", "mAP"),
)


def is_file_path_ref(
    val: Any,
    input_dir: Optional[Path] = None,
    known_files: Optional[Set[str]] = None,
) -> bool:
    """Return True if val is a relative/absolute path pointing to a file (not inline content)."""
    if not isinstance(val, str):
        return False
    s = val.strip()
    if not s or "\n" in s or "\r" in s or len(s) > 260:
        return False
    s_norm = s.replace("\\", "/")
    if known_files and (s in known_files or s_norm in known_files):
        return True
    if input_dir is not None:
        try:
            cand = input_dir / s
            if cand.exists() and cand.is_file():
                return True
        except (OSError, ValueError):
            pass
    try:
        p = Path(s)
        if p.is_absolute() and p.exists() and p.is_file():
            return True
    except (OSError, ValueError):
        pass
    if _FILE_EXT_RE.match(s):
        return True
    return False


def _is_file_pointer_dict(
    item: Dict[str, Any],
    input_dir: Optional[Path] = None,
    known_files: Optional[Set[str]] = None,
) -> bool:
    path_val = item.get("path") or item.get("file") or item.get("filename")
    if not path_val or not is_file_path_ref(path_val, input_dir, known_files):
        return False
    for pk in _INLINE_PAYLOAD_KEYS:
        v = item.get(pk)
        if v is not None and v != "" and v != [] and v != {}:
            return False
    return True


EXPLICIT_OWN_ROLES: Set[str] = {
    "own", "own_work", "own_material", "own_materials", "own_manuscript",
    "own_facts", "own_notes", "self", "author", "author_notes",
    "manuscript", "draft", "existing_draft", "experiment", "experiments",
    "method", "methods", "method_notes", "results", "metrics", "notes",
}

LIT_ROLE_HINTS: Tuple[str, ...] = (
    "bib", "ref", "lit", "prior", "related_paper", "related_work_paper",
    "citation", "cited", "source_paper", "paper_note",
)

BIBLIOGRAPHIC_TYPES: Set[str] = (
    set(CANONICAL_ENTRY_TYPES.keys())
    | {
        "review-book",
        "dataset",
        "post-weblog",
        "entry-encyclopedia",
        "monograph",
    }
) - {"manuscript", "j", "c", "m", "d", "r", "s", "p"}


def is_explicit_own_role(role_val: str) -> bool:
    r = (role_val or "").strip().lower()
    if not r:
        return False
    if r in EXPLICIT_OWN_ROLES:
        return True
    return any(w in r for w in ("own", "self", "author_note", "experiment", "method_note"))


def _is_literature_role_dict(item: Dict[str, Any]) -> bool:
    explicit_role = str(item.get("role") or "").strip().lower()
    if is_explicit_own_role(explicit_role):
        return False
    if any(w in explicit_role for w in LIT_ROLE_HINTS):
        return True

    item_type = str(item.get("type") or item.get("entry_type") or "").strip().lower()
    if is_explicit_own_role(item_type):
        return False
    if any(w in item_type for w in LIT_ROLE_HINTS):
        return True

    item_keys = set(item.keys())
    own_keys = {"method_notes", "experiments", "results", "metrics", "own_work", "own_materials", "tables"}
    if item_keys & own_keys:
        return False

    if item_type in BIBLIOGRAPHIC_TYPES:
        return True

    bib_keys = {
        "authors", "author", "doi", "DOI", "venue", "journal", "booktitle",
        "container-title", "citekey", "work_id", "year", "issued", "bibtex",
        "publisher", "ISSN", "ISBN", "page",
    }
    if len(item_keys & bib_keys) >= 2:
        return True
    return False


def _humanize_key(key: str) -> str:
    s = key.replace("_", " ").replace("-", " ").strip()
    if not s:
        return "Notes"
    if has_cjk(s):
        return s
    words = []
    for w in s.split():
        words.append(w.capitalize() if w.islower() else w)
    return " ".join(words)


def _format_scalar_with_key_unit(key: str, val: Any) -> str:
    if isinstance(val, bool):
        return "true" if val else "false"
    if isinstance(val, (int, float)):
        kl = key.lower()
        for suf, unit in _KEY_UNIT_SUFFIXES:
            if kl.endswith(suf):
                return f"{val:g}{unit}" if unit in ("%", "x") else f"{val:g} {unit}"
        m_paren = re.search(r"\((%|ms|s|fps|hz|khz|db|gb|mb|map)\)", kl)
        if m_paren:
            u = m_paren.group(1)
            return f"{val:g}{u}" if u == "%" else f"{val:g} {u}"
        return f"{val:g}"
    return str(val).strip()


def _render_table_obj(obj: Dict[str, Any]) -> Optional[str]:
    rows_raw = obj.get("rows")
    if not isinstance(rows_raw, list) or not rows_raw:
        return None
    headers = obj.get("headers") or obj.get("columns")
    table_rows: List[List[str]] = []
    if isinstance(rows_raw[0], dict):
        hdrs = [str(k) for k in (headers if isinstance(headers, list) and headers else list(rows_raw[0].keys()))]
        table_rows.append(hdrs)
        for r in rows_raw:
            if isinstance(r, dict):
                table_rows.append([str(r.get(h, "")).replace("|", "/") for h in hdrs])
    elif isinstance(rows_raw[0], list):
        if isinstance(headers, list) and headers:
            table_rows.append([str(c).replace("|", "/") for c in headers])
        for r in rows_raw:
            if isinstance(r, list):
                table_rows.append([str(c).replace("|", "/") for c in r])
    else:
        return None
    if len(table_rows) < 2:
        return None
    ncols = max(len(r) for r in table_rows)
    padded = [r + [""] * (ncols - len(r)) for r in table_rows]
    lines: List[str] = []
    cap = str(obj.get("caption") or obj.get("label") or "").strip()
    if cap:
        lines.append(cap)
    lines.append("| " + " | ".join(padded[0]) + " |")
    lines.append("| " + " | ".join(["---"] * ncols) + " |")
    for r in padded[1:]:
        lines.append("| " + " | ".join(r) + " |")
    return "\n".join(lines)


def render_inline_own_value(
    val: Any,
    key_name: str = "",
    heading_level: int = 2,
    skip_lit_keys: bool = False,
) -> str:
    """Recursively render inline case.json own-material values into readable Markdown."""
    if val is None:
        return ""
    if isinstance(val, str):
        s = val.strip()
        if not s:
            return ""
        has_heading = bool(re.search(r"^\s*(?:#{1,4}\s+|\\(?:sub)*section\*?\{)", s, re.M))
        if key_name.lower() in _SEMANTIC_OWN_SECTION_KEYS and not has_heading:
            return f"{'#' * min(heading_level, 4)} {_humanize_key(key_name)}\n{s}"
        return s

    if isinstance(val, (int, float, bool)):
        line = f"- {_humanize_key(key_name)}: {_format_scalar_with_key_unit(key_name, val)}"
        if key_name.lower() in _SEMANTIC_OWN_SECTION_KEYS:
            return f"{'#' * min(heading_level, 4)} {_humanize_key(key_name)}\n{line}"
        return line

    if isinstance(val, list):
        blocks: List[str] = []
        for item in val:
            if item is None or item == "":
                continue
            if isinstance(item, str):
                s = item.strip()
                if s.startswith(("#", "-", "*", "+")) or re.match(r"^\d+\.\s", s):
                    blocks.append(s)
                else:
                    blocks.append(f"- {s}")
            elif isinstance(item, dict):
                tbl_md = _render_table_obj(item)
                if tbl_md:
                    blocks.append(tbl_md)
                else:
                    sub_md = render_inline_own_value(item, key_name="", heading_level=min(heading_level + 1, 4))
                    if sub_md:
                        blocks.append(sub_md)
            else:
                blocks.append(f"- {item}")
        joined = "\n\n".join(blocks).strip()
        if not joined:
            return ""
        has_heading = bool(re.search(r"^\s*#{1,4}\s+", joined, re.M))
        if key_name.lower() in _SEMANTIC_OWN_SECTION_KEYS and not has_heading:
            return f"{'#' * min(heading_level, 4)} {_humanize_key(key_name)}\n{joined}"
        return joined

    if isinstance(val, dict):
        tbl_md = _render_table_obj(val)
        if tbl_md:
            return tbl_md

        # Section wrapper dict: {"heading": "...", "content": "..."}
        sec_head = val.get("heading") or val.get("section")
        sec_body = val.get("content") or val.get("text") or val.get("body") or val.get("markdown") or val.get("md")
        non_meta_keys = set(val.keys()) - {"heading", "section", "title", "content", "text", "body", "markdown", "md", "level", "role", "type", "id", "path", "name"}
        if sec_body and isinstance(sec_body, str) and not non_meta_keys:
            body_s = sec_body.strip()
            head_s = str(sec_head or val.get("title") or "").strip()
            if head_s and not body_s.lstrip().startswith("#"):
                lvl = int(val["level"]) if isinstance(val.get("level"), int) and 1 <= val["level"] <= 4 else min(heading_level, 4)
                return f"{'#' * lvl} {head_s}\n{body_s}"
            return body_s

        # Component definition dict: {"name": "SparseGate", "description": "..."}
        comp_name = val.get("name") or val.get("component")
        comp_desc = val.get("description") or val.get("detail") or val.get("summary") or val.get("mechanism")
        if comp_name and comp_desc and isinstance(comp_name, str) and isinstance(comp_desc, str) and not (set(val.keys()) & {"experiments", "results", "sections", "tables"}):
            extras = [
                str(val[ek]).strip()
                for ek in ("anchor", "section", "artifact", "equation", "figure", "table")
                if val.get(ek)
            ]
            label = f"{comp_name.strip()} ({', '.join(extras)})" if extras else comp_name.strip()
            return f"- **{label}**: {comp_desc.strip()}"

        title_blocks: List[str] = []
        scalar_lines: List[str] = []
        section_blocks: List[str] = []

        for k, v in val.items():
            if v is None or v == "" or v == [] or v == {}:
                continue
            kl = str(k).lower()
            if skip_lit_keys and kl in INLINE_LIT_KEYS:
                continue
            if kl in ("title", "manuscript_title", "paper_title", "study_title") and isinstance(v, str):
                lvl = 1 if heading_level <= 2 else min(heading_level, 4)
                title_blocks.append(f"{'#' * lvl} {v.strip()}")
                continue
            if kl in ("content", "text", "body", "markdown", "md") and isinstance(v, str):
                section_blocks.append(v.strip())
                continue
            if isinstance(v, (int, float, bool)):
                scalar_lines.append(f"- {_humanize_key(k)}: {_format_scalar_with_key_unit(k, v)}")
                continue
            if isinstance(v, str):
                sv = v.strip()
                is_sec_key = bool(re.search(
                    r"(?:method|experiment|result|metric|abstract|problem|background|motivation|limitation|scope|note|draft|summary|dataset|ablation|approach|architecture|framework|algorithm|evaluation)",
                    kl,
                ))
                if sv.lstrip().startswith("#"):
                    section_blocks.append(sv)
                elif "\n" in sv or len(sv) > 100 or is_sec_key:
                    section_blocks.append(f"{'#' * min(heading_level, 4)} {_humanize_key(k)}\n{sv}")
                else:
                    scalar_lines.append(f"- {_humanize_key(k)}: {sv}")
                continue
            if isinstance(v, dict):
                sub_tbl = _render_table_obj(v)
                if sub_tbl:
                    if re.search(r"^(?:Table|Tab\.?|表)\s*", sub_tbl, re.I):
                        section_blocks.append(sub_tbl)
                    else:
                        section_blocks.append(f"{'#' * min(heading_level, 4)} {_humanize_key(k)}\n{sub_tbl}")
                else:
                    sub_md = render_inline_own_value(v, key_name="", heading_level=min(heading_level + 1, 4))
                    if sub_md:
                        section_blocks.append(f"{'#' * min(heading_level, 4)} {_humanize_key(k)}\n{sub_md}")
                continue
            if isinstance(v, list):
                if kl == "sections":
                    sub_md = render_inline_own_value(v, key_name="", heading_level=heading_level)
                    if sub_md:
                        section_blocks.append(sub_md)
                else:
                    sub_md = render_inline_own_value(v, key_name="", heading_level=min(heading_level + 1, 4))
                    if sub_md:
                        section_blocks.append(f"{'#' * min(heading_level, 4)} {_humanize_key(k)}\n{sub_md}")
                continue

        parts: List[str] = []
        if title_blocks:
            parts.extend(title_blocks)
        if scalar_lines:
            parts.append("\n".join(scalar_lines))
        if section_blocks:
            parts.extend(section_blocks)
        rendered = "\n\n".join(p for p in parts if p).strip()
        if not rendered:
            return ""
        has_heading = bool(re.search(r"^\s*#{1,4}\s+", rendered, re.M))
        if key_name.lower() in _SEMANTIC_OWN_SECTION_KEYS and not has_heading:
            return f"{'#' * min(heading_level, 4)} {_humanize_key(key_name)}\n{rendered}"
        return rendered

    return str(val).strip()


def _infer_inline_own_subrole(key: str, text: str) -> str:
    if key.lower() not in ("draft", "existing_draft"):
        return "own_facts_source"
    has_intro_sec = bool(re.search(
        r"(?:^#{1,3}\s*(?:\d+\.?\s*)?(?:Introduction|Related Work|引言|相关工作)|\\section\*?\{(?:Introduction|Related Work|引言|相关工作)\})",
        text[:5000],
        re.I | re.M,
    ))
    has_method_exp_sec = bool(re.search(
        r"(?:^#{1,3}\s*(?:\d+\.?\s*)?(?:Method|Methodology|Proposed|Approach|Experiment|Results|Ablation|方法|本文方法|实验|结果)|\\section\*?\{(?:Method|Methodology|Experiments|Results|方法|实验)\})",
        text,
        re.I | re.M,
    ))
    if key.lower() == "existing_draft" and not has_method_exp_sec:
        return "existing_draft"
    if has_intro_sec and not has_method_exp_sec:
        return "existing_draft"
    return "own_facts_source"


def extract_inline_own_materials(
    case_data: Dict[str, Any],
    input_dir: Optional[Path] = None,
    known_files: Optional[Set[str]] = None,
) -> List[Dict[str, Any]]:
    """Extract inline own-manuscript materials embedded directly inside case.json."""
    if not isinstance(case_data, dict):
        return []
    records: List[Dict[str, Any]] = []
    for key in INLINE_OWN_KEYS:
        val = case_data.get(key)
        if val is None or val == "" or val == [] or val == {}:
            continue
        if isinstance(val, str):
            if is_file_path_ref(val, input_dir, known_files):
                continue
            rendered = render_inline_own_value(val, key_name=key, heading_level=2)
            if rendered:
                records.append({
                    "source_file": f"case.json#{key}",
                    "key": key,
                    "subrole": _infer_inline_own_subrole(key, rendered),
                    "format_hint": "inline_case_json",
                    "text": rendered,
                })
        elif isinstance(val, dict):
            if _is_file_pointer_dict(val, input_dir, known_files):
                continue
            if key == "materials" and _is_literature_role_dict(val):
                continue
            rendered = render_inline_own_value(val, key_name=key, heading_level=2, skip_lit_keys=(key == "materials"))
            if rendered:
                records.append({
                    "source_file": f"case.json#{key}",
                    "key": key,
                    "subrole": _infer_inline_own_subrole(key, rendered),
                    "format_hint": "inline_case_json",
                    "text": rendered,
                })
        elif isinstance(val, list):
            inline_items: List[Tuple[int, Any]] = []
            for idx, item in enumerate(val):
                if item is None or item == "" or item == {}:
                    continue
                if isinstance(item, str) and is_file_path_ref(item, input_dir, known_files):
                    continue
                if isinstance(item, dict):
                    if _is_file_pointer_dict(item, input_dir, known_files):
                        continue
                    if key == "materials" and _is_literature_role_dict(item):
                        continue
                inline_items.append((idx, item))
            if not inline_items:
                continue
            if all(isinstance(it, str) for _, it in inline_items):
                joined = "\n\n".join(str(it).strip() for _, it in inline_items if str(it).strip())
                rendered = render_inline_own_value(joined, key_name=key, heading_level=2)
                if rendered:
                    records.append({
                        "source_file": f"case.json#{key}",
                        "key": key,
                        "subrole": _infer_inline_own_subrole(key, rendered),
                        "format_hint": "inline_case_json",
                        "text": rendered,
                    })
            else:
                for idx, item in inline_items:
                    rendered = render_inline_own_value(item, key_name=key if len(inline_items) == 1 else "", heading_level=2)
                    if rendered:
                        subrole = _infer_inline_own_subrole(key, rendered)
                        if isinstance(item, dict) and "draft" in str(item.get("role") or "").lower():
                            subrole = "existing_draft"
                        records.append({
                            "source_file": f"case.json#{key}[{idx}]",
                            "key": key,
                            "subrole": subrole,
                            "format_hint": "inline_case_json",
                            "text": rendered,
                        })
        elif isinstance(val, (int, float)):
            rendered = render_inline_own_value(val, key_name=key, heading_level=2)
            if rendered:
                records.append({
                    "source_file": f"case.json#{key}",
                    "key": key,
                    "subrole": "own_facts_source",
                    "format_hint": "inline_case_json",
                    "text": rendered,
                })
    return records


def parse_inline_literature_text(
    text: str,
    source_file: str,
    fallback_idx: int = 1,
) -> List[Dict[str, Any]]:
    """Parse an inline literature string (BibTeX, RIS, ENW, CNKI, JSON, or formatted refs)."""
    s = (text or "").strip()
    if not s:
        return []
    lines = [ln.strip() for ln in s.splitlines() if ln.strip()]
    if not lines:
        return []

    if re.search(
        r"@\s*(?:article|inproceedings|book|misc|phdthesis|mastersthesis|techreport|incollection|inbook|unpublished|online|proceedings)\s*[\{\(]",
        s,
        re.I,
    ):
        entries = parse_bibtex_text(s, source_file)
        if entries:
            return entries

    if sum(1 for ln in lines[:35] if re.match(r"^[A-Z0-9]{2}\s{2}-\s", ln)) >= 2:
        entries = parse_ris_text(s, source_file)
        if entries:
            return entries

    if sum(1 for ln in lines[:35] if re.match(r"^%[0A-Z!@]\s", ln)) >= 2:
        entries = parse_enw_text(s, source_file)
        if entries:
            return entries

    if (
        sum(1 for ln in lines[:35] if re.match(r"^(?:SrcDatabase|Title-题名|Author-作者|Source-文献来源|PubTime-发表时间|Summary-摘要)", ln)) >= 2
        or sum(1 for ln in lines[:35] if re.match(r"^(?:RT|SR|A1|T1|JF|YR|VO|IS|OP|DO|AB)\s+", ln)) >= 3
    ):
        entries = parse_cnki_text(s, source_file)
        if entries:
            return entries

    if (s.startswith("[") and s.endswith("]")) or (s.startswith("{") and s.endswith("}")):
        try:
            loaded = json.loads(s)
            entries = parse_inline_literature_item(loaded, source_file, fallback_idx=fallback_idx)
            if entries:
                return entries
        except Exception:
            pass

    numbered = parse_formatted_ref_list(s, source_file)
    if numbered:
        return numbered

    # Key-value text card (e.g. Title: ... \n Author: ... \n Year: ...)
    kv_fields: Dict[str, Any] = {}
    kv_hits = 0
    for ln in lines:
        m_kv = re.match(
            r"^[-*]?\s*\**(citekey|work_id|id|title|authors?|year|venue|journal|booktitle|doi|abstract|summary|notes?|limitations?|method_route|problem_setting)\**\s*[:：]\s*(.+)$",
            ln,
            re.I,
        )
        if m_kv:
            kv_hits += 1
            k = m_kv.group(1).lower()
            v = m_kv.group(2).strip()
            if k == "author":
                k = "authors"
            elif k == "limitation":
                k = "limitations"
            kv_fields[k] = v
    if kv_hits >= 2 and (kv_fields.get("title") or kv_fields.get("authors")):
        return [make_canonical_entry(kv_fields, source_file, fallback_idx=fallback_idx)]

    # Unnumbered formatted citation string(s), one per non-empty line
    out: List[Dict[str, Any]] = []
    for i, ln in enumerate(lines, start=fallback_idx):
        ent = parse_single_formatted_ref(ln, source_file, fallback_idx=i)
        if ent is not None:
            out.append(ent)
    return out


def _normalize_inline_lit_dict(item: Dict[str, Any]) -> Dict[str, Any]:
    fields = dict(item)
    if "author" in fields and "authors" not in fields:
        fields["authors"] = fields["author"]
    if "key" in fields and not (fields.get("citekey") or fields.get("work_id") or fields.get("id")):
        fields["citekey"] = fields["key"]
    if "cite_key" in fields and not (fields.get("citekey") or fields.get("work_id") or fields.get("id")):
        fields["citekey"] = fields["cite_key"]
    if "bibkey" in fields and not (fields.get("citekey") or fields.get("work_id") or fields.get("id")):
        fields["citekey"] = fields["bibkey"]
    if not fields.get("venue"):
        for vk in ("journal", "booktitle", "conference", "publication", "source", "container-title"):
            if fields.get(vk):
                fields["venue"] = fields[vk]
                break
    if not fields.get("year"):
        if isinstance(fields.get("issued"), dict):
            dp = fields["issued"].get("date-parts")
            if isinstance(dp, list) and dp and isinstance(dp[0], list) and dp[0]:
                fields["year"] = str(dp[0][0])
            else:
                for ik in ("raw", "literal", "year"):
                    if fields["issued"].get(ik):
                        fields["year"] = str(fields["issued"][ik])
                        break
        elif fields.get("pub_year"):
            fields["year"] = fields["pub_year"]
        elif fields.get("date"):
            fields["year"] = fields["date"]
    if "page" in fields and not fields.get("pages"):
        fields["pages"] = fields["page"]
    if "URL" in fields and not fields.get("url"):
        fields["url"] = fields["URL"]
    if "limitation" in fields and "limitations" not in fields:
        fields["limitations"] = fields["limitation"]
    if "weakness" in fields and "limitations" not in fields:
        fields["limitations"] = fields["weakness"]
    if "weaknesses" in fields and "limitations" not in fields:
        fields["limitations"] = fields["weaknesses"]
    if "findings" in fields and "key_findings" not in fields:
        fields["key_findings"] = fields["findings"]
    if "method" in fields and "method_route" not in fields:
        fields["method_route"] = fields["method"]
    if "problem" in fields and "problem_setting" not in fields:
        fields["problem_setting"] = fields["problem"]
    if "evaluation" in fields and "data_and_eval_regime" not in fields:
        fields["data_and_eval_regime"] = fields["evaluation"]
    return fields


def parse_inline_literature_item(
    item: Any,
    source_file: str,
    fallback_idx: int = 1,
    input_dir: Optional[Path] = None,
    known_files: Optional[Set[str]] = None,
) -> List[Dict[str, Any]]:
    """Parse a single inline literature item (dict, list, or string) preserving provenance."""
    if item is None or item == "" or item == [] or item == {}:
        return []
    if isinstance(item, str):
        if is_file_path_ref(item, input_dir, known_files):
            return []
        return parse_inline_literature_text(item, source_file, fallback_idx=fallback_idx)
    if isinstance(item, list):
        out: List[Dict[str, Any]] = []
        for idx, sub in enumerate(item):
            out.extend(
                parse_inline_literature_item(
                    sub,
                    f"{source_file}[{idx}]",
                    fallback_idx=idx + 1,
                    input_dir=input_dir,
                    known_files=known_files,
                )
            )
        return out
    if isinstance(item, dict):
        if _is_file_pointer_dict(item, input_dir, known_files):
            return []
        # Container dict wrapping a list under works/papers/references/items/entries/records
        for subk in ("works", "papers", "references", "items", "entries", "records", "literature"):
            if isinstance(item.get(subk), list):
                return parse_inline_literature_item(
                    item[subk],
                    f"{source_file}.{subk}",
                    fallback_idx=fallback_idx,
                    input_dir=input_dir,
                    known_files=known_files,
                )
        # Wrapper dict containing raw bibtex / formatted citation text
        if not (item.get("title") or item.get("authors") or item.get("author")):
            for tk in ("bibtex", "citation", "raw", "text", "content", "entry"):
                if isinstance(item.get(tk), str) and item[tk].strip():
                    return parse_inline_literature_text(item[tk], source_file, fallback_idx=fallback_idx)
            # Dict mapping citekey -> paper dict
            bib_keys = {"title", "author", "authors", "year", "venue", "journal", "booktitle", "doi", "abstract"}
            dict_vals = [(ck, cv) for ck, cv in item.items() if isinstance(cv, dict)]
            if dict_vals and all(bool(set(cv.keys()) & bib_keys) for _, cv in dict_vals):
                mapped_out: List[Dict[str, Any]] = []
                for j, (ck, cv) in enumerate(dict_vals, start=1):
                    sub_fields = _normalize_inline_lit_dict(cv)
                    sub_fields.setdefault("citekey", str(ck))
                    if sub_fields.get("title") or sub_fields.get("authors"):
                        mapped_out.append(make_canonical_entry(sub_fields, f"{source_file}.{ck}", fallback_idx=j))
                if mapped_out:
                    return mapped_out
            return []

        fields = _normalize_inline_lit_dict(item)
        if fields.get("title") or fields.get("authors"):
            return [make_canonical_entry(fields, source_file, fallback_idx=fallback_idx)]
    return []


def extract_inline_literature_entries(
    case_data: Dict[str, Any],
    input_dir: Optional[Path] = None,
    known_files: Optional[Set[str]] = None,
) -> List[Dict[str, Any]]:
    """Extract inline literature entries embedded directly inside case.json."""
    if not isinstance(case_data, dict):
        return []
    entries: List[Dict[str, Any]] = []
    for key in INLINE_LIT_KEYS:
        val = case_data.get(key)
        if val is None or val == "" or val == [] or val == {}:
            continue
        entries.extend(
            parse_inline_literature_item(
                val,
                f"case.json#{key}",
                fallback_idx=len(entries) + 1,
                input_dir=input_dir,
                known_files=known_files,
            )
        )

    mats = case_data.get("materials")
    if isinstance(mats, list):
        for idx, item in enumerate(mats):
            if isinstance(item, dict) and not _is_file_pointer_dict(item, input_dir, known_files) and _is_literature_role_dict(item):
                entries.extend(
                    parse_inline_literature_item(
                        item,
                        f"case.json#materials[{idx}]",
                        fallback_idx=len(entries) + 1,
                        input_dir=input_dir,
                        known_files=known_files,
                    )
                )
    elif isinstance(mats, dict):
        if not _is_file_pointer_dict(mats, input_dir, known_files) and _is_literature_role_dict(mats):
            entries.extend(
                parse_inline_literature_item(
                    mats,
                    "case.json#materials",
                    fallback_idx=len(entries) + 1,
                    input_dir=input_dir,
                    known_files=known_files,
                )
            )
        else:
            for subk in INLINE_LIT_KEYS:
                subv = mats.get(subk)
                if subv is not None and subv != "" and subv != [] and subv != {}:
                    entries.extend(
                        parse_inline_literature_item(
                            subv,
                            f"case.json#materials.{subk}",
                            fallback_idx=len(entries) + 1,
                            input_dir=input_dir,
                            known_files=known_files,
                        )
                    )
    return entries


# ---------------------------------------------------------------------------
# Citation Formatting & Compilation
# ---------------------------------------------------------------------------

def _format_author_ieee(a: Dict[str, str]) -> str:
    fam = a.get("family", "").strip()
    giv = a.get("given", "").strip()
    if has_cjk(fam + giv):
        return a.get("literal") or (fam + giv)
    if not giv:
        return fam
    initials = " ".join(f"{part[0]}." for part in giv.replace(".", " ").split() if part)
    return f"{initials} {fam}".strip()


def _format_author_apa(a: Dict[str, str]) -> str:
    fam = a.get("family", "").strip()
    giv = a.get("given", "").strip()
    if has_cjk(fam + giv):
        return a.get("literal") or (fam + giv)
    if not giv:
        return fam
    initials = " ".join(f"{part[0]}." for part in giv.replace(".", " ").split() if part)
    return f"{fam}, {initials}".strip()


def _format_author_gbt(a: Dict[str, str]) -> str:
    fam = a.get("family", "").strip()
    giv = a.get("given", "").strip()
    if has_cjk(fam + giv):
        return a.get("literal") or (fam + giv)
    if not giv:
        return fam.upper()
    initials = " ".join(part[0].upper() for part in giv.replace(".", " ").split() if part)
    return f"{fam.upper()} {initials}".strip()


def format_inline_author_year(entry: Dict[str, Any], parenthetical: bool = True, lang: str = "en") -> str:
    authors = entry.get("authors") or []
    year = entry.get("year") or ("未知年份" if lang == "zh" else "n.d.")
    disambig = entry.get("year_suffix", "")
    yr_str = f"{year}{disambig}"

    if not authors:
        short_title = (entry.get("title") or entry.get("work_id") or "Untitled")[:24]
        return f"({short_title}, {yr_str})" if parenthetical else f"{short_title} ({yr_str})"

    f0 = authors[0].get("literal") if has_cjk(authors[0].get("family", "")) else authors[0].get("family", "Author")
    if len(authors) == 1:
        who = f0
    elif len(authors) == 2:
        f1 = authors[1].get("literal") if has_cjk(authors[1].get("family", "")) else authors[1].get("family", "")
        if has_cjk(f0 + f1) or lang == "zh":
            who = f"{f0}和{f1}"
        else:
            who = f"{f0} & {f1}" if parenthetical else f"{f0} and {f1}"
    else:
        who = f"{f0}等" if (has_cjk(f0) or lang == "zh") else f"{f0} et al."

    if parenthetical:
        return f"{who}, {yr_str}"
    return f"{who} ({yr_str})"


def format_bibliography_entry(entry: Dict[str, Any], style: str, index: int = 1) -> str:
    authors = entry.get("authors") or []
    title = entry.get("title") or "[Untitled]"
    venue = entry.get("venue") or ""
    year = entry.get("year") or "n.d."
    year_suffix = entry.get("year_suffix", "")
    vol = entry.get("volume") or ""
    issue = entry.get("issue") or ""
    pages = entry.get("pages") or ""
    doi = entry.get("doi") or ""
    etype = entry.get("entry_type") or "journal_article"

    if style in ("gbt7714_numeric", "gbt7714_author_year"):
        a_strs = [_format_author_gbt(a) for a in authors[:3]]
        if len(authors) > 3:
            a_strs.append("等" if any(has_cjk(x) for x in a_strs) else "et al")
        author_block = ", ".join(a_strs) if a_strs else "[佚名]"
        tcode = GBT_TYPE_CODE.get(etype, "J")
        tail_parts = []
        if venue:
            tail_parts.append(venue)
        if year:
            tail_parts.append(f"{year}{year_suffix}")
        loc = ", ".join(tail_parts)
        if vol:
            loc += f", {vol}"
            if issue:
                loc += f"({issue})"
        if pages:
            loc += f": {pages}"
        doi_str = f" DOI: {doi}." if doi else ""
        body = f"{author_block}. {title}[{tcode}]. {loc}.{doi_str}".replace("..", ".")
        if style == "gbt7714_numeric":
            return f"[{index}] {body}"
        return body

    if style == "apa7":
        a_strs = [_format_author_apa(a) for a in authors[:20]]
        if len(a_strs) == 1:
            author_block = a_strs[0]
        elif len(a_strs) == 2:
            author_block = f"{a_strs[0]}, & {a_strs[1]}"
        elif len(a_strs) > 2:
            author_block = ", ".join(a_strs[:-1]) + f", & {a_strs[-1]}"
        else:
            author_block = "Anonymous"
        venue_block = venue
        if vol:
            venue_block += f", {vol}"
            if issue:
                venue_block += f"({issue})"
        if pages:
            venue_block += f", {pages}"
        doi_block = f" https://doi.org/{doi}" if doi else ""
        return f"{author_block} ({year}{year_suffix}). {title}. {venue_block}.{doi_block}".replace("..", ".").strip()

    if style == "nature":
        a_strs = [_format_author_apa(a) for a in authors[:5]]
        if len(authors) > 5:
            author_block = f"{a_strs[0]} et al."
        elif len(a_strs) > 1:
            author_block = ", ".join(a_strs[:-1]) + f" & {a_strs[-1]}"
        elif a_strs:
            author_block = a_strs[0]
        else:
            author_block = "Anonymous"
        loc = f"{venue} " if venue else ""
        if vol:
            loc += f"{vol}, "
        if pages:
            loc += f"{pages} "
        loc += f"({year})"
        doi_block = f". https://doi.org/{doi}" if doi else ""
        return f"{index}. {author_block} {title}. {loc.strip()}{doi_block}."

    # Default: IEEE / numeric
    a_strs = [_format_author_ieee(a) for a in authors[:6]]
    if len(authors) > 6:
        author_block = f"{a_strs[0]} et al."
    elif len(a_strs) == 2:
        author_block = f"{a_strs[0]} and {a_strs[1]}"
    elif len(a_strs) > 2:
        author_block = ", ".join(a_strs[:-1]) + f", and {a_strs[-1]}"
    elif a_strs:
        author_block = a_strs[0]
    else:
        author_block = "Anonymous"
    pieces = [f'{author_block}, "{title},"']
    if venue:
        pieces.append(venue + ",")
    if vol:
        pieces.append(f"vol. {vol},")
    if issue:
        pieces.append(f"no. {issue},")
    if pages:
        pieces.append(f"pp. {pages},")
    pieces.append(f"{year}.")
    if doi:
        pieces.append(f"doi: {doi}.")
    return f"[{index}] " + " ".join(pieces)


def entry_to_bibtex(entry: Dict[str, Any]) -> str:
    btype_map = {
        "journal_article": "article",
        "conference_paper": "inproceedings",
        "book": "book",
        "book_chapter": "incollection",
        "thesis": "phdthesis",
        "report": "techreport",
        "preprint": "misc",
    }
    btype = btype_map.get(entry.get("entry_type", ""), "article")
    citekey = entry.get("citekey") or entry.get("work_id") or "ref"
    authors = entry.get("authors") or []
    author_str = " and ".join(
        f"{a.get('family', '')}, {a.get('given', '')}".strip(", ") if not has_cjk(a.get("literal", "")) else a.get("literal", "")
        for a in authors
    )
    lines = [f"@{btype}{{{citekey},"]
    if author_str:
        lines.append(f"  author = {{{author_str}}},")
    if entry.get("title"):
        lines.append(f"  title = {{{entry['title']}}},")
    if entry.get("venue"):
        venue_field = "booktitle" if btype == "inproceedings" else "journal"
        lines.append(f"  {venue_field} = {{{entry['venue']}}},")
    if entry.get("year"):
        lines.append(f"  year = {{{entry['year']}}},")
    if entry.get("volume"):
        lines.append(f"  volume = {{{entry['volume']}}},")
    if entry.get("issue"):
        lines.append(f"  number = {{{entry['issue']}}},")
    if entry.get("pages"):
        lines.append(f"  pages = {{{entry['pages']}}},")
    if entry.get("doi"):
        lines.append(f"  doi = {{{entry['doi']}}},")
    lines.append("}")
    return "\n".join(lines)


def compress_numeric_ranges(nums: Sequence[int]) -> str:
    if not nums:
        return ""
    uniq = sorted(set(nums))
    ranges: List[str] = []
    start = prev = uniq[0]
    for x in uniq[1:]:
        if x == prev + 1:
            prev = x
        else:
            if prev - start >= 2:
                ranges.append(f"{start}-{prev}")
            elif prev > start:
                ranges.append(f"{start}, {prev}")
            else:
                ranges.append(str(start))
            start = prev = x
    if prev - start >= 2:
        ranges.append(f"{start}-{prev}")
    elif prev > start:
        ranges.append(f"{start}, {prev}")
    else:
        ranges.append(str(start))
    return "[" + ", ".join(ranges) + "]"


# ---------------------------------------------------------------------------
# Harbor Output Contract Preservation, Leak Audit & Payload Compaction
# ---------------------------------------------------------------------------

_SCHEMA_META_KEYS: Set[str] = {
    "$schema", "title", "description", "type", "properties",
    "required", "additionalProperties", "fields", "required_fields",
    "target_filename", "output_filename", "requested_outputs",
}

_CONTRACT_TYPE_MAP: Dict[str, str] = {
    "string": "string", "str": "string", "text": "string", "markdown": "string",
    "md": "string", "latex": "string", "tex": "string", "prose": "string",
    "html": "string", "paragraph": "string", "paragraphs": "string",
    "file": "string", "path": "string", "filepath": "string", "filename": "string",
    "url": "string", "uri": "string", "csv": "string", "bibtex": "string", "bib": "string",
    "array": "array", "list": "array", "files": "array", "paths": "array",
    "items": "array", "records": "array", "entries": "array", "strings": "array",
    "object": "object", "dict": "object", "map": "object", "mapping": "object",
    "record": "object", "json": "object",
    "boolean": "boolean", "bool": "boolean",
    "integer": "integer", "int": "integer", "count": "integer",
    "number": "number", "float": "number", "numeric": "number", "score": "number",
}

_PIPE_ENUM_RE = re.compile(r"^[^|\n]{1,40}(?:\s*\|\s*[^|\n]{1,40})+$")
_COMPOSITE_PLUS_RE = re.compile(
    r"^[A-Za-z0-9_\u4e00-\u9fff][A-Za-z0-9_\-\s\u4e00-\u9fff]{0,40}"
    r"(?:\s*\+\s*[A-Za-z0-9_\u4e00-\u9fff][A-Za-z0-9_\-\s\u4e00-\u9fff]{0,40})+$"
)
_COMPOSITE_SLASH_RE = re.compile(
    r"^(?!https?://|/)[A-Za-z0-9_\u4e00-\u9fff][A-Za-z0-9_\-\s\u4e00-\u9fff]{0,30}"
    r"(?:\s+/\s+[A-Za-z0-9_\u4e00-\u9fff][A-Za-z0-9_\-\s\u4e00-\u9fff]{0,30})+$"
)
_COMPOSITE_MULTI_SLASH_RE = re.compile(
    r"^(?!https?://|/)[A-Za-z0-9_\u4e00-\u9fff][A-Za-z0-9_\-\s\u4e00-\u9fff]{0,28}"
    r"(?:\s*/\s*[A-Za-z0-9_\u4e00-\u9fff][A-Za-z0-9_\-\s\u4e00-\u9fff]{0,28}){2,}$"
)

_EN_DESC_LEAD_RE = re.compile(
    r"^(?:"
    r"(?:list|array|set|collection|table)\s+of\b|"
    r"(?:mapping|map|dict|dictionary)\s+(?:from|of|between)\b|"
    r"(?:object|json)\s+(?:containing|mapping|with|of)\b|"
    r"(?:summary|description|overview|explanation|text|prose|draft|markdown)\s+of\b|"
    r"(?:complete|full|compiled|formatted|verified|structured|edited|final|generated)\s+"
    r"(?:introduction|related\s+work|manuscript|draft|text|prose|markdown|section|sections|bibliography|references|citations|gaps|contributions|matrix|ledger|report|files|outputs|list|summary)\b|"
    r"(?:items|fields|entries|works|claims|gaps|citations|metrics|files|elements)\s+(?:not\s+reported|not\s+found|missing|omitted|requiring|with|from|to|in|for)\b|"
    r"(?:whether|boolean\s+indicating|flag\s+indicating)\b|"
    r"(?:number|count|total\s+number)\s+of\b|"
    r"(?:path|paths|filename|filenames)\s+(?:to|of)\b|"
    r"(?:missing|unreported|unresolved|not\s+reported)\s+(?:items|fields|evidence|metrics|citations|errors|works)\b"
    r")",
    re.I,
)

_ZH_SCHEMA_KEYWORDS_RE = re.compile(
    r"(?:完整的|完整|结构化|文本|正文|初稿|草稿|段落|章节|引言|相关工作|综述|"
    r"列表|数组|集合|映射|字典|对象|表格|矩阵|文件列表|输出文件|路径|清单|"
    r"参考文献|引用|研究空白|空白|贡献|核验|审计|结论|说明|记录|日志|"
    r"未报告|缺失|待确认|待补充|待填写|待完善|占位|数量|总数|计数|布尔|是否|字符串|整数|数值|格式)"
)


def _norm_contract_key(key: str) -> str:
    return re.sub(r"[\s\-]+", "_", (key or "").strip().lower())


def _parse_pipe_enum(text: str) -> Optional[List[str]]:
    s = (text or "").strip()
    if not s or "\n" in s or not _PIPE_ENUM_RE.match(s):
        return None
    opts = [p.strip() for p in s.split("|") if p.strip()]
    if len(opts) < 2:
        return None
    if any(re.search(r"[.!?。！？]", o) for o in opts):
        return None
    return opts


def _infer_type_from_key_name(key_name: str) -> str:
    nk = _norm_contract_key(key_name)
    if nk in (
        "research_gaps", "gaps", "identified_gaps", "contributions", "main_contributions",
        "contribution_list", "related_work_groups", "taxonomy", "comparison_matrix",
        "literature_groups", "thematic_groups", "references", "bibliography",
        "cited_works", "citations", "reference_list", "uncertainties", "uncertainty",
        "epistemic_disclosures", "unreported", "missing_items", "items_not_reported",
        "not_reported", "disclosures", "change_log", "revisions", "change_records",
        "revision_log", "artifacts", "deliverables", "output_files", "files", "generated_files",
    ):
        return "array"
    if nk in ("citation_map", "citation_mapping", "citation_ledger", "citation_mapping_ledger", "fact_and_source_mapping", "audit_summary"):
        return "object"
    if nk in ("audit_passed", "passed", "is_valid", "valid"):
        return "boolean"
    if nk in ("total_errors", "error_count", "audit_errors", "total_warnings", "warning_count", "audit_warnings", "cited_count", "cited_works_count", "total_cited", "catalog_works_count", "total_works"):
        return "integer"
    return "string"


def _classify_scalar_contract_str(val: str, key_name: str = "") -> Dict[str, Any]:
    s = val.strip()
    if not s:
        return {
            "is_placeholder": False,
            "placeholder_class": "",
            "expected_type": "string",
            "enum_values": None,
        }
    sl = s.lower()

    # Class 1: Type / format keywords (exact or parameterized like string[], list[str], array<object>)
    if sl in _CONTRACT_TYPE_MAP:
        return {
            "is_placeholder": True,
            "placeholder_class": "type_keyword",
            "expected_type": _CONTRACT_TYPE_MAP[sl],
            "enum_values": None,
        }
    if re.match(r"^(?:array|list)\s*(?:\[|<|\().*$", sl) or re.match(r"^(?:string|str|object|dict|int|integer|number|float|file|path|bool|boolean)\[\]$", sl):
        return {
            "is_placeholder": True,
            "placeholder_class": "type_keyword",
            "expected_type": "array",
            "enum_values": None,
        }
    if re.match(r"^(?:dict|map|object)\s*[\[<].*[\]>]$", sl):
        return {
            "is_placeholder": True,
            "placeholder_class": "type_keyword",
            "expected_type": "object",
            "enum_values": None,
        }

    # Class 2: Pipe-delimited enum specs (e.g. "pass|partial|fail")
    enum_opts = _parse_pipe_enum(s)
    if enum_opts is not None:
        return {
            "is_placeholder": True,
            "placeholder_class": "pipe_enum",
            "expected_type": "string",
            "enum_values": enum_opts,
        }

    # Class 3: Composite '+' or '/' field-schema descriptions (e.g. "work_id + limitation + gap")
    if (
        len(s) <= 120
        and "\n" not in s
        and (_COMPOSITE_PLUS_RE.match(s) or _COMPOSITE_SLASH_RE.match(s) or _COMPOSITE_MULTI_SLASH_RE.match(s))
        and not _FILE_EXT_RE.match(s)
    ):
        inferred = _infer_type_from_key_name(key_name)
        if inferred == "string":
            inferred = "array"
        return {
            "is_placeholder": True,
            "placeholder_class": "composite_schema",
            "expected_type": inferred,
            "enum_values": None,
        }

    # Class 4: English descriptive placeholders
    if len(s) <= 120 and "\n" not in s:
        if (
            _EN_DESC_LEAD_RE.match(s)
            or re.match(r"^<[A-Za-z0-9_\-\s]{2,50}>$", s)
            or re.match(r"^\[(?:TODO|TBD|PLACEHOLDER)[^\]]*\]$", s, re.I)
            or sl in ("tbd", "todo", "placeholder", "n/a")
            or re.search(r"\b(?:not\s+reported|to\s+be\s+filled)\b", sl)
        ):
            if re.match(r"^(?:list|array|set|collection|table)\s+of\b", sl) or re.match(r"^(?:items|fields|entries|works|claims|gaps|citations|metrics|files|elements|missing|unreported|unresolved|not\s+reported)\b", sl):
                etype = "array"
            elif re.match(r"^(?:mapping|map|dict|dictionary|object|json)\b", sl):
                etype = "object"
            elif re.match(r"^(?:whether|boolean|flag)\b", sl):
                etype = "boolean"
            elif re.match(r"^(?:number|count|total\s+number)\s+of\b", sl):
                etype = "integer"
            else:
                etype = _infer_type_from_key_name(key_name)
            return {
                "is_placeholder": True,
                "placeholder_class": "en_description",
                "expected_type": etype,
                "enum_values": None,
            }

    # Class 5: Chinese descriptive placeholders (short schema descriptions without full-sentence prose)
    if has_cjk(s) and len(s) <= 45 and "\n" not in s and "。" not in s and _ZH_SCHEMA_KEYWORDS_RE.search(s):
        if re.search(r"(?:列表|数组|集合|清单|文件列表|输出文件|路径列表|未报告项|缺失项|若干|多条)", s):
            etype = "array"
        elif re.search(r"(?:映射|字典|对象|对照表)", s):
            etype = "object"
        elif re.search(r"(?:是否|布尔)", s):
            etype = "boolean"
        elif re.search(r"(?:数量|总数|个数|篇数|计数|整数)", s):
            etype = "integer"
        else:
            etype = _infer_type_from_key_name(key_name)
        return {
            "is_placeholder": True,
            "placeholder_class": "zh_description",
            "expected_type": etype,
            "enum_values": None,
        }

    return {
        "is_placeholder": False,
        "placeholder_class": "",
        "expected_type": "string",
        "enum_values": None,
    }


def _is_placeholder_template_value(val: Any, key_name: str = "") -> bool:
    """Recursively check whether a scalar, list, or dict represents a schema placeholder template."""
    if isinstance(val, str):
        return bool(_classify_scalar_contract_str(val, key_name=key_name)["is_placeholder"])
    if isinstance(val, list):
        return bool(val) and all(_is_placeholder_template_value(el, key_name=key_name) for el in val)
    if isinstance(val, dict):
        return bool(val) and all(_is_placeholder_template_value(vv, key_name=str(kk)) for kk, vv in val.items())
    return False


def classify_contract_spec(val: Any, key_name: str = "") -> Dict[str, Any]:
    """Classify whether a flat output_contract value is a schema placeholder vs a real literal tag."""
    if isinstance(val, str):
        return _classify_scalar_contract_str(val, key_name=key_name)
    if isinstance(val, list):
        if not val:
            return {
                "is_placeholder": True,
                "placeholder_class": "empty_array_template",
                "expected_type": "array",
                "enum_values": None,
            }
        if all(_is_placeholder_template_value(el, key_name=key_name) for el in val):
            return {
                "is_placeholder": True,
                "placeholder_class": "array_template",
                "expected_type": "array",
                "enum_values": None,
            }
        return {
            "is_placeholder": False,
            "placeholder_class": "",
            "expected_type": "array",
            "enum_values": None,
        }
    if isinstance(val, dict):
        if not val:
            return {
                "is_placeholder": True,
                "placeholder_class": "empty_object_template",
                "expected_type": "object",
                "enum_values": None,
            }
        if all(_is_placeholder_template_value(vv, key_name=str(kk)) for kk, vv in val.items()):
            return {
                "is_placeholder": True,
                "placeholder_class": "object_template",
                "expected_type": "object",
                "enum_values": None,
            }
        return {
            "is_placeholder": False,
            "placeholder_class": "",
            "expected_type": "object",
            "enum_values": None,
        }
    return {
        "is_placeholder": False,
        "placeholder_class": "",
        "expected_type": "any",
        "enum_values": None,
    }


def _typed_empty_default(expected_type: str) -> Any:
    if expected_type == "array":
        return []
    if expected_type == "object":
        return {}
    if expected_type == "boolean":
        return False
    if expected_type == "integer":
        return 0
    if expected_type == "number":
        return 0.0
    return ""


def _harmonize_enum_value(val: Any, enum_values: Optional[Sequence[Any]]) -> Any:
    if not enum_values or not isinstance(val, str):
        return val
    str_opts = [o for o in enum_values if isinstance(o, str)]
    if not str_opts:
        return val
    vl = val.strip().lower()
    for opt in str_opts:
        if opt.strip().lower() == vl:
            return opt

    synonym_groups = [
        {"pass", "passed", "completed", "complete", "success", "ok", "supported", "valid", "yes", "true"},
        {"partial", "warn", "warning", "incomplete", "uncertain", "mixed", "pending"},
        {"fail", "failed", "error", "invalid", "unsupported", "rejected", "no", "false"},
    ]
    for grp in synonym_groups:
        if vl in grp:
            for opt in str_opts:
                if opt.strip().lower() in grp:
                    return opt
    return val


def _coerce_value_to_type(
    val: Any,
    expected_type: str,
    enum_values: Optional[Sequence[Any]] = None,
) -> Any:
    if val is None:
        return _typed_empty_default(expected_type)

    et = (expected_type or "any").lower()
    if et == "array":
        if isinstance(val, list):
            out_v: Any = copy.deepcopy(val)
        elif isinstance(val, str):
            out_v = [val] if val.strip() else []
        else:
            out_v = [copy.deepcopy(val)]
        return out_v

    if et == "boolean":
        if isinstance(val, bool):
            return val
        if isinstance(val, str):
            sl = val.strip().lower()
            if sl in ("true", "yes", "1", "y", "on"):
                return True
            if sl in ("false", "no", "0", "n", "off"):
                return False
            return val
        if isinstance(val, (int, float)):
            return bool(val)
        return val

    if et == "integer":
        if isinstance(val, bool):
            return int(val)
        if isinstance(val, int):
            return val
        if isinstance(val, float):
            return int(val) if val.is_integer() else val
        if isinstance(val, str):
            s = val.strip()
            try:
                return int(s)
            except ValueError:
                try:
                    f = float(s)
                    return int(f) if f.is_integer() else val
                except ValueError:
                    return val
        return val

    if et == "number":
        if isinstance(val, (int, float)) and not isinstance(val, bool):
            return val
        if isinstance(val, str):
            try:
                return float(val.strip())
            except ValueError:
                return val
        return val

    if et == "object":
        if isinstance(val, dict):
            return copy.deepcopy(val)
        if isinstance(val, str):
            try:
                loaded = json.loads(val)
                if isinstance(loaded, dict):
                    return loaded
            except Exception:
                pass
        return copy.deepcopy(val)

    if et == "string":
        if isinstance(val, str):
            res_s = val
        elif isinstance(val, list):
            if all(isinstance(x, str) for x in val):
                res_s = "\n".join(val)
            else:
                res_s = json.dumps(val, ensure_ascii=False)
        elif isinstance(val, dict):
            res_s = json.dumps(val, ensure_ascii=False)
        else:
            res_s = str(val)
        return _harmonize_enum_value(res_s, enum_values)

    if enum_values:
        return _harmonize_enum_value(val, enum_values)
    return copy.deepcopy(val)


def _schema_prop_expected_type(prop_spec: Any) -> Tuple[str, Optional[List[Any]]]:
    if not isinstance(prop_spec, dict):
        return ("any", None)
    raw_t = prop_spec.get("type")
    if isinstance(raw_t, list):
        non_null = [str(x).lower() for x in raw_t if str(x).lower() != "null"]
        et = non_null[0] if non_null else "string"
    elif isinstance(raw_t, str):
        et = raw_t.lower()
    else:
        et = "any"
    enum_vals = prop_spec.get("enum") if isinstance(prop_spec.get("enum"), list) else None
    return (et, enum_vals)


def _lookup_semantic_value(
    key: str,
    semantic_map: Dict[str, Any],
    expected_type: str = "any",
) -> Tuple[bool, Any]:
    """Exact normalized-key lookup against semantic deliverables (no unsafe fuzzy matching)."""
    nk = _norm_contract_key(key)
    if nk not in semantic_map:
        return (False, None)
    val = semantic_map[nk]
    # Special case: citation_map/ledger requested as array vs object
    if nk in ("citation_map", "citation_mapping", "citation_ledger", "citation_mapping_ledger") and expected_type == "array" and isinstance(val, dict):
        if isinstance(val.get("ordered_bibliography"), list):
            return (True, copy.deepcopy(val["ordered_bibliography"]))
    return (True, copy.deepcopy(val))


def extract_contract_declared_keys(output_contract: Any) -> Set[str]:
    """Collect all top-level field names declared by any output_contract shape."""
    keys: Set[str] = set()
    if isinstance(output_contract, dict):
        if isinstance(output_contract.get("properties"), dict):
            keys.update(str(k) for k in output_contract["properties"].keys())
        if isinstance(output_contract.get("fields"), dict):
            keys.update(str(k) for k in output_contract["fields"].keys())
        for rk in ("required", "required_fields"):
            req = output_contract.get(rk)
            if isinstance(req, list):
                for item in req:
                    if isinstance(item, str) and item.strip():
                        keys.add(item.strip())
        for k in output_contract.keys():
            ks = str(k)
            if ks not in _SCHEMA_META_KEYS:
                keys.add(ks)
    elif isinstance(output_contract, list):
        for item in output_contract:
            if isinstance(item, str) and item.strip():
                keys.add(item.strip())
            elif isinstance(item, dict):
                fname = str(item.get("name") or item.get("field") or item.get("key") or "").strip()
                if fname:
                    keys.add(fname)
    return keys


def find_contract_placeholder_leaks(
    payload: Dict[str, Any],
    output_contract: Any = None,
) -> List[Dict[str, Any]]:
    """Detect any flat-contract, array-template, or object-template schema placeholders leaked into result.json."""
    contract = output_contract if output_contract is not None else payload.get("output_contract")
    leaks: List[Dict[str, Any]] = []
    seen_keys: Set[str] = set()

    def _check_field(k: str, spec_val: Any = None) -> None:
        if k in seen_keys or k == "output_contract" or k not in payload:
            return
        seen_keys.add(k)
        actual = payload[k]
        if actual is None:
            leaks.append({
                "field": k,
                "reason": "null_value",
                "value": None,
            })
            return
        if spec_val is not None:
            spec_info = classify_contract_spec(spec_val, key_name=k)
            if spec_info["is_placeholder"]:
                is_exact_leak = (
                    (isinstance(actual, str) and isinstance(spec_val, str) and bool(spec_val.strip()) and actual.strip() == spec_val.strip())
                    or (isinstance(actual, (list, dict)) and bool(spec_val) and actual == spec_val)
                )
                if is_exact_leak:
                    leaks.append({
                        "field": k,
                        "reason": f"verbatim_{spec_info['placeholder_class']}_leak",
                        "value": actual,
                    })
                    return
        if isinstance(actual, str) and actual.strip():
            act_info = classify_contract_spec(actual, key_name=k)
            if act_info["is_placeholder"]:
                leaks.append({
                    "field": k,
                    "reason": act_info["placeholder_class"],
                    "value": actual,
                })
        elif isinstance(actual, list) and actual:
            act_info = classify_contract_spec(actual, key_name=k)
            if act_info["is_placeholder"]:
                leaks.append({
                    "field": k,
                    "reason": act_info["placeholder_class"],
                    "value": actual,
                })
            else:
                for el in actual:
                    if isinstance(el, (dict, list)) and _is_placeholder_template_value(el, key_name=k):
                        leaks.append({
                            "field": k,
                            "reason": "nested_placeholder_template",
                            "value": el,
                        })
                        break
        elif isinstance(actual, dict) and actual:
            act_info = classify_contract_spec(actual, key_name=k)
            if act_info["is_placeholder"]:
                leaks.append({
                    "field": k,
                    "reason": act_info["placeholder_class"],
                    "value": actual,
                })

    if isinstance(contract, dict):
        if isinstance(contract.get("fields"), dict):
            for k, sv in contract["fields"].items():
                _check_field(str(k), sv)
        if isinstance(contract.get("properties"), dict):
            for k in contract["properties"].keys():
                _check_field(str(k), None)
        if isinstance(contract.get("required_fields"), list):
            for k in contract["required_fields"]:
                if isinstance(k, str):
                    _check_field(k, None)
        if isinstance(contract.get("required"), list):
            for k in contract["required"]:
                if isinstance(k, str):
                    _check_field(k, None)
        for k, sv in contract.items():
            if k not in _SCHEMA_META_KEYS:
                _check_field(str(k), sv)
    elif isinstance(contract, list):
        for item in contract:
            if isinstance(item, str) and item.strip():
                _check_field(item.strip(), None)
            elif isinstance(item, dict) and item.get("name"):
                _check_field(str(item["name"]), item.get("type"))
    else:
        skip_sys = {"case_id", "status", "stage", "summary", "generated_at", "output_contract"}
        for k in payload.keys():
            if str(k) not in skip_sys:
                _check_field(str(k), None)

    return leaks


def preserve_output_contract(
    case_data: Dict[str, Any],
    payload: Dict[str, Any],
    contract_values: Optional[Dict[str, Any]] = None,
    semantic_context: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Ensure result.json retains case_id, fulfills all output_contract shapes, and leaks zero placeholders."""
    out = copy.deepcopy(payload)
    case_id = str(case_data.get("case_id") or out.get("case_id") or "case_unknown")
    out["case_id"] = case_id

    cv_map: Dict[str, Any] = dict(contract_values) if isinstance(contract_values, dict) else {}
    cv_norm_map: Dict[str, str] = {_norm_contract_key(k): k for k in cv_map.keys()}

    sem_norm_map: Dict[str, Any] = {}
    if isinstance(semantic_context, dict):
        for sk, sv in semantic_context.items():
            sem_norm_map[_norm_contract_key(sk)] = sv

    contract = case_data.get("output_contract")
    if contract is not None:
        out["output_contract"] = copy.deepcopy(contract)

    def _get_explicit_cv(key: str) -> Tuple[bool, Any]:
        if key in cv_map:
            return (True, cv_map[key])
        nk = _norm_contract_key(key)
        if nk in cv_norm_map:
            return (True, cv_map[cv_norm_map[nk]])
        return (False, None)

    def _populate_flat_entry(k: str, spec_v: Any) -> None:
        spec_info = classify_contract_spec(spec_v, key_name=k)
        has_cv, cv_val = _get_explicit_cv(k)
        if has_cv:
            target_t = spec_info["expected_type"] if spec_info["is_placeholder"] else "any"
            out[k] = _coerce_value_to_type(cv_val, target_t, spec_info["enum_values"])
            return

        if k in out and out[k] is not None:
            if spec_info["enum_values"]:
                out[k] = _harmonize_enum_value(out[k], spec_info["enum_values"])
            return

        if spec_info["is_placeholder"]:
            found_sem, sem_val = _lookup_semantic_value(k, sem_norm_map, spec_info["expected_type"])
            if found_sem:
                out[k] = _coerce_value_to_type(sem_val, spec_info["expected_type"], spec_info["enum_values"])
            else:
                out[k] = _typed_empty_default(spec_info["expected_type"])
            return

        # Nested schema-like dict whose string values are all placeholders (e.g. {"a": "string"})
        if isinstance(spec_v, dict) and spec_v and all(
            isinstance(vv, str) and classify_contract_spec(vv, key_name=str(kk))["is_placeholder"]
            for kk, vv in spec_v.items()
        ):
            found_sem, sem_val = _lookup_semantic_value(k, sem_norm_map, "object")
            out[k] = _coerce_value_to_type(sem_val, "object") if found_sem else {}
            return

        if spec_v is None:
            found_sem, sem_val = _lookup_semantic_value(k, sem_norm_map, _infer_type_from_key_name(k))
            out[k] = sem_val if (found_sem and sem_val is not None) else _typed_empty_default(_infer_type_from_key_name(k))
            return

        # Real literal static tag (e.g. "custom_benchmark_slot": "zzu_p1_w08", "custom_tag": "v2-literal")
        out[k] = copy.deepcopy(spec_v)

    def _populate_named_field(k: str, expected_type: str = "any", enum_values: Optional[List[Any]] = None) -> None:
        has_cv, cv_val = _get_explicit_cv(k)
        if has_cv:
            out[k] = _coerce_value_to_type(cv_val, expected_type, enum_values)
            return
        if k in out and out[k] is not None:
            if enum_values:
                out[k] = _harmonize_enum_value(out[k], enum_values)
            return
        inferred_t = expected_type if expected_type != "any" else _infer_type_from_key_name(k)
        found_sem, sem_val = _lookup_semantic_value(k, sem_norm_map, inferred_t)
        if found_sem:
            out[k] = _coerce_value_to_type(sem_val, inferred_t, enum_values)
        else:
            out[k] = _typed_empty_default(inferred_t)

    handled_keys: Set[str] = set()

    if isinstance(contract, dict):
        # 1. Explicit fields template dict
        if isinstance(contract.get("fields"), dict):
            for k, default_v in contract["fields"].items():
                ks = str(k)
                _populate_flat_entry(ks, default_v)
                handled_keys.add(ks)

        # 2. JSON Schema style properties/required
        if isinstance(contract.get("properties"), dict):
            for k, prop_spec in contract["properties"].items():
                ks = str(k)
                et, enum_vals = _schema_prop_expected_type(prop_spec)
                _populate_named_field(ks, expected_type=et, enum_values=enum_vals)
                handled_keys.add(ks)

        # 3. Required field names list (both required_fields and JSON Schema required)
        for req_list_key in ("required_fields", "required"):
            req_list = contract.get(req_list_key)
            if isinstance(req_list, list):
                for k in req_list:
                    if isinstance(k, str) and k.strip() and k.strip() not in handled_keys:
                        ks = k.strip()
                        _populate_named_field(ks, expected_type="any", enum_values=None)
                        handled_keys.add(ks)

        # 4. Direct custom / flat description-map contract keys
        for k, v in contract.items():
            ks = str(k)
            if ks not in _SCHEMA_META_KEYS and ks not in handled_keys:
                _populate_flat_entry(ks, v)
                handled_keys.add(ks)

        # Harmonize status enum if schema defines explicit status values (e.g. "success" instead of "completed")
        if isinstance(contract.get("properties"), dict) and isinstance(contract["properties"].get("status"), dict):
            allowed_statuses = contract["properties"]["status"].get("enum")
            if isinstance(allowed_statuses, list) and out.get("status") not in allowed_statuses:
                out["status"] = _harmonize_enum_value(out.get("status"), allowed_statuses)

    elif isinstance(contract, list):
        for item in contract:
            if isinstance(item, str) and item.strip():
                ks = item.strip()
                if ks not in handled_keys:
                    _populate_named_field(ks, expected_type="any", enum_values=None)
                    handled_keys.add(ks)
            elif isinstance(item, dict):
                fname = str(item.get("name") or item.get("field") or item.get("key") or "").strip()
                if fname and fname not in handled_keys:
                    et, enum_vals = _schema_prop_expected_type(item)
                    _populate_named_field(fname, expected_type=et, enum_values=enum_vals)
                    handled_keys.add(fname)

    # Apply any additional explicit --contract-values keys not declared in output_contract
    for ck, cv in cv_map.items():
        if ck not in out and cv is not None:
            out[ck] = copy.deepcopy(cv)

    # Enforce zero top-level None values on result.json
    for k in list(out.keys()):
        if out[k] is None:
            out[k] = _typed_empty_default(_infer_type_from_key_name(k))

    return out


def _json_byte_len(obj: Any) -> int:
    return len((json.dumps(obj, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))


def _truncate_str_with_hint(text: str, max_chars: int, file_hint: str) -> str:
    if len(text) <= max_chars:
        return text
    suffix = f"\n... [truncated; see {file_hint}]"
    keep = max(24, max_chars - len(suffix))
    return text[:keep].rstrip() + suffix


def _trim_nested_obj(obj: Any, max_str: int, max_list: int, file_hint: str) -> Any:
    if isinstance(obj, str):
        return _truncate_str_with_hint(obj, max_str, file_hint)
    if isinstance(obj, list):
        if len(obj) <= max_list:
            return [_trim_nested_obj(x, max_str, max_list, file_hint) for x in obj]
        trimmed = [_trim_nested_obj(x, max_str, max_list, file_hint) for x in obj[:max_list]]
        omitted = len(obj) - max_list
        if trimmed and isinstance(trimmed[0], dict):
            trimmed.append({"_truncated": f"{omitted} more item(s) omitted; see {file_hint}"})
        else:
            trimmed.append(f"... [{omitted} more item(s) omitted; see {file_hint}]")
        return trimmed
    if isinstance(obj, dict):
        return {k: _trim_nested_obj(v, max_str, max_list, file_hint) for k, v in obj.items()}
    return obj


def compact_result_payload(
    payload: Dict[str, Any],
    max_bytes: int = 58000,
    primary_file_hint: str = "",
    protected_extra_keys: Optional[Iterable[str]] = None,
) -> Dict[str, Any]:
    """Compact non-contract internal telemetry when result.json exceeds max_bytes.

    Strictly protects output_contract, core Harbor metadata, ALL contract-declared keys,
    and any explicit protected_extra_keys (--contract-values) from truncation.
    """
    out = copy.deepcopy(payload)
    if _json_byte_len(out) <= max_bytes:
        return out

    hint = primary_file_hint or str(out.get("primary_manuscript_output") or "introduction_and_related_work.md")
    core_protected: Set[str] = {
        "case_id", "status", "stage", "summary", "primary_manuscript_output",
        "audit_overall_status", "audit_summary", "generated_at", "output_contract",
    }
    contract_keys = extract_contract_declared_keys(out.get("output_contract"))
    extra_protected = {str(k) for k in (protected_extra_keys or ())}
    protected_keys = core_protected | contract_keys | extra_protected

    # Never crush core telemetry (uncertainty/sources/fact_and_source_mapping) solely because
    # protected contract-declared prose fields alone already exceed max_bytes.
    protected_bytes = _json_byte_len({k: out[k] for k in protected_keys if k in out})
    target_bytes = max(max_bytes, protected_bytes + 16000)
    if _json_byte_len(out) <= target_bytes:
        return out

    # Step 1: Compact internal artifacts metadata (strip verbose abs_path/sha256) if not contract-protected
    if "artifacts" not in protected_keys and isinstance(out.get("artifacts"), list):
        out["artifacts"] = [
            {
                "role": a.get("role", ""),
                "path": a.get("path", ""),
                "size_bytes": a.get("size_bytes", 0),
            }
            if isinstance(a, dict) else a
            for a in out["artifacts"]
        ]
        if _json_byte_len(out) <= target_bytes:
            return out

    # Step 2: Compact fact_and_source_mapping (preserve file pointers, trim redundant inline sub-arrays)
    if "fact_and_source_mapping" not in protected_keys and isinstance(out.get("fact_and_source_mapping"), dict):
        fsm = out["fact_and_source_mapping"]
        trace_hint = str(fsm.get("traceability_ledger_file") or hint)
        for subk in ("research_gaps_map", "contributions_map"):
            if isinstance(fsm.get(subk), list):
                fsm[subk] = _trim_nested_obj(fsm[subk], max_str=140, max_list=8, file_hint=trace_hint)
        if _json_byte_len(out) <= target_bytes:
            return out
        compacted_fsm: Dict[str, Any] = {}
        for fk, fv in fsm.items():
            if isinstance(fv, str):
                compacted_fsm[fk] = fv
            elif isinstance(fv, list):
                compacted_fsm[f"{fk}_count"] = len(fv)
            else:
                compacted_fsm[fk] = fv
        out["fact_and_source_mapping"] = compacted_fsm
        if _json_byte_len(out) <= target_bytes:
            return out

    # Step 3: Compact sources (strip verbose sha256) if not contract-protected
    if "sources" not in protected_keys and isinstance(out.get("sources"), list):
        out["sources"] = [
            {"role": s.get("role", ""), "path": s.get("path", "")}
            if isinstance(s, dict) else s
            for s in out["sources"]
        ]
        if _json_byte_len(out) <= target_bytes:
            return out

    # Step 4: Progressively compact remaining non-protected internal telemetry fields
    # (change_records, uncertainty, and any non-contract extra keys)
    for str_cap, list_cap in ((400, 15), (220, 8), (120, 4)):
        if _json_byte_len(out) <= target_bytes:
            return out
        for k, v in list(out.items()):
            if k in protected_keys or k == "artifacts":
                continue
            if isinstance(v, str) and len(v) > str_cap:
                out[k] = _truncate_str_with_hint(v, str_cap, hint)
            elif isinstance(v, (list, dict)):
                field_hint = "citation_mapping_ledger.json" if "citation" in k.lower() else hint
                out[k] = _trim_nested_obj(v, max_str=str_cap, max_list=list_cap, file_hint=field_hint)

    return out
