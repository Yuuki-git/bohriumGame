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
    "article-journal": "journal_article",
    "jour": "journal_article",
    "ejour": "journal_article",
    "journal article": "journal_article",
    "期刊": "journal_article",
    "j": "journal_article",
    "inproceedings": "conference_paper",
    "conference": "conference_paper",
    "conference_paper": "conference_paper",
    "paper-conference": "conference_paper",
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
    # Split on BibTeX ' and ' or Chinese/semicolon separators
    if re.search(r"\s+and\s+", s, re.I):
        parts = re.split(r"\s+and\s+", s, flags=re.I)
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

    raw_type = str(raw_fields.get("entry_type") or raw_fields.get("type") or "article").strip().lower()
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
        "pages": str(raw_fields.get("pages") or "").strip().replace("--", "-"),
        "doi": doi,
        "url": str(raw_fields.get("url") or "").strip(),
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


def parse_formatted_ref_list(text: str, source_file: str) -> List[Dict[str, Any]]:
    entries: List[Dict[str, Any]] = []
    idx = 0
    for ln in text.splitlines():
        s = ln.strip()
        m = re.match(r"^(?:\[(\d+)\]|(\d+)\.)\s+(.+)$", s)
        if not m:
            continue
        body = m.group(3).strip()
        ym = re.search(r"\b(19\d{2}|20\d{2})\b", body)
        year = ym.group(1) if ym else ""
        # Heuristic split: Author part before first period or (Year)
        authors_part = ""
        title_part = body
        venue_part = ""
        m_apa = re.match(r"^([^\(]+)\(\s*(19\d{2}|20\d{2})[a-z]?\s*\)\.\s*([^\.]+)\.?\s*(.*)$", body)
        if m_apa:
            authors_part = m_apa.group(1).strip().rstrip(".")
            year = m_apa.group(2)
            title_part = m_apa.group(3).strip()
            venue_part = m_apa.group(4).strip()
        else:
            segs = [x.strip() for x in re.split(r"\.\s+|．\s*", body) if x.strip()]
            if len(segs) >= 3:
                authors_part = segs[0]
                title_part = re.sub(r"\[(?:J|C|M|D|R|S|P|EB/OL)\]$", "", segs[1]).strip()
                venue_part = ". ".join(segs[2:])
            elif len(segs) == 2:
                authors_part = segs[0]
                title_part = segs[1]
        idx += 1
        entries.append(make_canonical_entry({
            "authors": authors_part,
            "year": year,
            "title": title_part,
            "venue": venue_part,
        }, source_file, fallback_idx=idx))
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
# Harbor Output Contract Preservation
# ---------------------------------------------------------------------------

def preserve_output_contract(case_data: Dict[str, Any], payload: Dict[str, Any]) -> Dict[str, Any]:
    """Ensure result.json retains case_id and all original output_contract fields."""
    out = copy.deepcopy(payload)
    case_id = str(case_data.get("case_id") or out.get("case_id") or "case_unknown")
    out["case_id"] = case_id

    contract = case_data.get("output_contract")
    if contract is not None:
        out["output_contract"] = copy.deepcopy(contract)

    if isinstance(contract, dict):
        # 1. Explicit fields template dict
        if isinstance(contract.get("fields"), dict):
            for k, default_v in contract["fields"].items():
                if k not in out:
                    out[k] = copy.deepcopy(default_v)
        # 2. Required field names list
        if isinstance(contract.get("required_fields"), list):
            for k in contract["required_fields"]:
                if isinstance(k, str) and k not in out:
                    out[k] = ""
        # 3. JSON Schema style properties/required
        if isinstance(contract.get("properties"), dict):
            for k, prop_spec in contract["properties"].items():
                if k not in out:
                    ptype = prop_spec.get("type") if isinstance(prop_spec, dict) else None
                    if ptype == "array":
                        out[k] = []
                    elif ptype == "object":
                        out[k] = {}
                    elif ptype == "boolean":
                        out[k] = False
                    elif ptype in ("integer", "number"):
                        out[k] = 0
                    else:
                        out[k] = ""
        # 4. Direct custom contract keys (preserve non-schema keys onto top-level if absent)
        schema_meta_keys = {
            "$schema", "title", "description", "type", "properties",
            "required", "additionalProperties", "fields", "required_fields",
        }
        for k, v in contract.items():
            if k not in schema_meta_keys and k not in out:
                out[k] = copy.deepcopy(v)

        # If output_contract explicitly defines an enum for status (e.g. "success" instead of "completed")
        if isinstance(contract.get("properties"), dict) and isinstance(contract["properties"].get("status"), dict):
            allowed_statuses = contract["properties"]["status"].get("enum")
            if isinstance(allowed_statuses, list) and out.get("status") not in allowed_statuses:
                if out.get("status") == "completed" and "success" in allowed_statuses:
                    out["status"] = "success"
                elif out.get("status") == "failed" and "error" in allowed_statuses:
                    out["status"] = "error"

    return out
