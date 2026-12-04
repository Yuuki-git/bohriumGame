#!/usr/bin/env python3
"""Analyze manuscript structure, extract existing citations & bibliography, identify claim gaps, and scaffold citation_plan.json."""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse
import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

from common import (
    PUBLICATION_YEAR_PATTERN,
    STOPWORDS_EN,
    author_overlap_score,
    extract_pdf_text,
    extract_year,
    has_cjk,
    normalize_doi,
    normalize_title,
    normalize_whitespace,
    parse_author_name,
    read_json,
    read_text,
    surname_to_latin_key,
    title_similarity,
    title_tokens,
    utc_now_iso,
    validate_doi_syntax,
    write_json_atomic,
)
from parse_and_dedup_library import parse_formatted_reference_line, process_libraries

UNICODE_SUP_TRANS = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹⁻", "0123456789-")

REF_HEADING_RE = re.compile(
    r"^(?:#{1,4}\s*|\\section\*?\{)?\s*(?:References|Bibliography|Works\s+Cited|Literature\s+Cited|参考文献|主要参考文献)\s*\}?\s*$",
    re.I,
)
APPENDIX_HEADING_RE = re.compile(
    r"^(?:#{1,4}\s*|\\section\*?\{|\\appendix)?\s*(?:Appendix|Appendices|Supplementary|附录)\b",
    re.I,
)
CAPTION_RE = re.compile(
    r"^(?:\*\*)?(?:Fig(?:ure)?\.?|Table|Tab\.?|Scheme|Algorithm|图|表)\s*[S]?\d+[A-Za-z]?[\s.:：—\-]",
    re.I,
)
PDF_HEADING_RE = re.compile(
    r"^(?:(?P<number>\d+(?:\.\d+)*)[.)]?\s+)?"
    r"(?P<title>Abstract|Introduction|Background|Materials and methods|Methods|Results"
    r"|Discussion|Conclusions?|Acknowledg(?:e)?ments|摘要|引言|背景|材料与方法|方法|结果|讨论|结论)$",
    re.I,
)

# Citation extraction regexes
LATEX_CITE_RE = re.compile(
    r"(\\(?:cite|citep|citet|citealp|citealt|citeauthor|citeyear|autocite|textcite|supercite|parencite)\*?(?:\[[^\]]*\]){0,2}\{([^}]+)\})"
)
SUP_HTML_RE = re.compile(r"<sup>\s*\[?(\d+(?:\s*[-–—]\s*\d+)?(?:\s*[,，]\s*\d+(?:\s*[-–—]\s*\d+)?)*)\]?\s*</sup>", re.I)
SUP_CARET_RE = re.compile(r"(?<!\[)\^(?:\{(\d+(?:\s*[-–—]\s*\d+)?(?:\s*[,，]\s*\d+(?:\s*[-–—]\s*\d+)?)*)\}|\[(\d+(?:\s*[-–—]\s*\d+)?(?:\s*[,，]\s*\d+(?:\s*[-–—]\s*\d+)?)*)\]|(\d+(?:[-–—]\d+)?(?:,\d+(?:[-–—]\d+)?)*))")
SUP_UNICODE_RE = re.compile(r"([⁻⁺]?[¹²³⁴⁵⁶⁷⁸⁹⁰]+(?:[⁻,][¹²³⁴⁵⁶⁷⁸⁹⁰]+)*[⁺⁻]?)")
FOOTNOTE_RE = re.compile(r"\[\^([A-Za-z0-9_\-]+)\](?!:)")
IEEE_RANGE_RE = re.compile(r"\[(\d+)\]\s*[-–—]\s*\[(\d+)\]")
BRACKET_NUM_RE = re.compile(r"(?<!\^)\[(?!0\s*[,，]\s*\d+\])(\d+(?:\s*[-–—]\s*\d+)?(?:\s*[,，;]\s*\d+(?:\s*[-–—]\s*\d+)?)*)\](?!\s*[\(:])")
AY_DATE_PATTERN = rf"(?:{PUBLICATION_YEAR_PATTERN}[a-z]?|n\.d\.)"
PAREN_AY_RE = re.compile(rf"([\(（])([^()（）]{{2,180}}?{AY_DATE_PATTERN}[^()（）]{{0,40}})([\)）])")
NARRATIVE_AY_EN_RE = re.compile(
    r"\b((?:(?:van|von|de|del|della|der|den|di|da|du|la|le)\s+)*[A-Z][A-Za-z\-']+"
    r"(?:\s+(?:and|&)\s+(?:(?:van|von|de|del|della|der|den|di|da|du|la|le)\s+)*[A-Z][A-Za-z\-']+|\s+et\s+al\.?)?)"
    rf"\s*\(({AY_DATE_PATTERN})\)"
)
NARRATIVE_AY_ZH_RE = re.compile(
    rf"([\u4e00-\u9fff]{{1,4}}(?:等)?)\s*[（(]({AY_DATE_PATTERN})[）)]"
)

# Inline/display math and inline code spans excluded from citation matching
PROTECTED_MATH_CODE_RE = re.compile(
    r"``.+?``"
    r"|`[^`\n]+`"
    r"|\$\$(?:\\\$|[^$])+\$\$"
    r"|\\\[[\s\S]+?\\\]"
    r"|\\\([\s\S]+?\\\)"
    r"|(?<!\\)\$(?!\$)(?!\s)(?:\\\$|[^$\n])*?(?:\S)(?<!\\)\$(?!\$)"
)

# Common scientific/SI unit tokens and math function names that take superscript powers rather than citations
SI_UNIT_AND_MATH_TOKENS: Set[str] = {
    "m", "cm", "mm", "km", "dm", "nm", "μm", "um", "pm", "ft", "in",
    "s", "ms", "μs", "ns", "min", "h", "hr",
    "hz", "khz", "mhz", "ghz",
    "g", "kg", "mg", "μg", "ug",
    "l", "ml", "μl", "ul",
    "mol", "mmol", "μmol", "umol",
    "pa", "kpa", "mpa", "gpa",
    "n", "w", "kw", "mw", "v", "mv", "kv", "a", "ma", "k", "j", "kj", "mj", "c", "ω", "Ω", "°",
    "ev", "kev", "mev", "gev", "db", "rad", "sr", "kcal", "cal", "rpm",
    "sin", "cos", "tan", "cot", "sec", "csc", "log", "ln", "exp",
}

# Non-author capitalized words that must not trigger single-word narrative or parenthetical author-year citations
NON_AUTHOR_EN_WORDS: Set[str] = {
    # Prepositions, conjunctions, determiners, pronouns, adverbs, citation prefixes
    "in", "since", "from", "until", "by", "at", "on", "of", "to", "as", "for", "with",
    "after", "before", "during", "between", "through", "around", "about", "over", "under",
    "above", "below", "into", "within", "without", "near", "circa", "the", "an",
    "this", "that", "these", "those", "we", "it", "she", "they", "there", "here",
    "when", "where", "while", "although", "though", "however", "therefore", "moreover",
    "furthermore", "meanwhile", "subsequently", "previously", "recently", "finally",
    "first", "second", "third", "next", "then", "also", "even", "only", "both", "each",
    "every", "some", "many", "most", "all", "no", "not", "if", "or", "and", "but", "yet",
    "so", "see", "cf", "vs", "via", "per", "eg", "ie", "e.g", "i.e",
    # Document structure & scientific artifact nouns
    "table", "tab", "tabs", "tables", "figure", "fig", "figs", "figures",
    "section", "sec", "secs", "sections", "chapter", "chap", "chaps", "chapters",
    "appendix", "app", "appendices", "equation", "eq", "eqs", "equations",
    "algorithm", "alg", "algorithms", "scheme", "theorem", "lemma", "definition",
    "proposition", "corollary", "example", "examples", "box", "panel", "plate", "listing",
    "part", "step", "phase", "stage", "level", "grade", "class", "group", "type",
    "category", "item", "entry", "record", "line", "row", "column",
    "page", "pages", "p", "pp", "vol", "volume", "issue", "number", "num",
    "edition", "ed", "eds", "version", "ver", "versions", "release", "releases",
    "rev", "revision", "draft", "update", "patch",
    "model", "models", "method", "methods", "approach", "framework", "system",
    "architecture", "network", "baseline", "dataset", "datasets", "data", "database",
    "corpus", "benchmark", "benchmarks", "suite", "task", "tasks", "challenge", "track",
    "metric", "metrics", "score", "index", "study", "studies", "paper", "papers",
    "article", "articles", "work", "works", "report", "reports", "survey", "surveys",
    "review", "reviews", "trial", "trials", "experiment", "experiments", "analysis",
    "evaluation", "assessment", "audit", "test", "tests", "case", "cases",
    "sample", "samples", "cohort", "project", "program", "initiative", "protocol",
    "guideline", "guidelines", "standard", "standards", "specification", "policy",
    "act", "law", "directive", "regulation", "code", "rule", "plan", "strategy",
    "agenda", "budget", "census", "forecast", "outlook",
    "year", "years", "period", "era", "decade", "century", "quarter", "term",
    "cycle", "round", "wave", "series", "set", "run", "event", "date", "time",
    "conference", "workshop", "symposium", "summit", "congress", "forum", "meeting",
    "session", "journal", "proceedings", "abstract", "introduction", "background",
    "results", "discussion", "conclusion", "conclusions", "summary", "overview",
    "total", "mean", "median", "average", "range", "rate", "ratio", "value", "values",
    "count", "size", "cost", "gdp", "covid", "sars",
    # Months, weekdays, seasons
    "january", "february", "march", "april", "may", "june",
    "july", "august", "september", "october", "november", "december",
    "jan", "feb", "mar", "apr", "jun", "jul", "aug", "sep", "sept", "oct", "nov", "dec",
    "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday",
    "spring", "summer", "autumn", "fall", "winter",
    # Common adjectives / qualifiers
    "annual", "monthly", "weekly", "daily", "early", "late", "mid", "pre", "post",
    "new", "old", "current", "prior", "previous", "recent", "latest", "original",
    "initial", "final", "updated", "revised", "extended", "full", "high", "low",
    "large", "small", "major", "minor", "primary", "secondary", "main", "key", "core",
    "general", "special", "specific", "public", "private", "open", "free",
    "clinical", "medical", "biological", "chemical", "physical", "digital", "online",
    "web", "cloud", "mobile", "smart", "deep", "neural", "machine", "quantum",
    "statistical", "computational", "experimental", "empirical", "theoretical",
    "global", "world", "national", "international", "china", "japan", "europe", "usa", "uk",
}

NON_AUTHOR_ZH_WORDS: Set[str] = {
    "如图", "如表", "见表", "见图", "截至", "年度", "模型", "版本", "数据", "标准",
    "基准", "报告", "研究", "实验", "方法", "系统", "算法", "公式", "章节", "附录",
    "案例", "样本", "临床", "试验", "统计", "结果", "讨论", "结论", "摘要", "引言",
    "指南", "规范", "政策", "法规", "方案", "计划", "项目", "会议", "期刊", "综述",
    "调查", "评估", "审计", "测试", "分析", "表格", "图表", "数据集", "基准集",
}

CLAIM_CUE_PATTERNS: Tuple[re.Pattern[str], ...] = (
    re.compile(r"\b(?:previous\s+stud|prior\s+work|earlier\s+work|has\s+been\s+shown|have\s+shown|reported\s+that|demonstrated\s+that|well[- ]established|widely\s+used|standard\s+method|benchmark|according\s+to|state[- ]of[- ]the[- ]art|outperforms|estimated\s+that|known\s+to)\b", re.I),
    re.compile(r"(?:研究表明|已有研究|先前研究|前期研究|文献指出|研究显示|普遍认为|广泛采用|经典方法|据报道|标准方法|通常采用|对比基准|现有方法)"),
    re.compile(r"\b\d+(?:\.\d+)?\s*%"),
)

OWN_WORK_PATTERNS: Tuple[re.Pattern[str], ...] = (
    re.compile(r"\b(?:in\s+this\s+(?:study|paper|work)|we\s+(?:propose|present|develop|evaluate|observe|find|found|show|implemented|constructed)|our\s+(?:results|method|model|approach|experiments|findings|framework)|figure\s+\d+\s+shows|table\s+\d+\s+(?:shows|summarizes|lists))\b", re.I),
    re.compile(r"(?:本研究|本文提出|本文采用|本文构建|我们的结果|实验结果表明|如图\s*\d+\s*所示|如表\s*\d+\s*所示|表\s*\d+\s*列出)"),
)


def expand_numeric_spec(spec: str) -> List[int]:
    """Expand '1, 3-5, 8' into [1, 3, 4, 5, 8]."""
    nums: List[int] = []
    cleaned = spec.translate(UNICODE_SUP_TRANS)
    for part in re.split(r"[,，;]+", cleaned):
        part = part.strip()
        if not part:
            continue
        m_range = re.match(r"^(\d+)\s*[-–—]\s*(\d+)$", part)
        if m_range:
            a, b = int(m_range.group(1)), int(m_range.group(2))
            if a <= b and (b - a) <= 50:
                nums.extend(range(a, b + 1))
            else:
                nums.extend([a, b])
        elif part.isdigit():
            nums.append(int(part))
    return nums


def _find_protected_spans(text: str, is_latex: bool) -> List[Tuple[int, int]]:
    spans = [m.span() for m in PROTECTED_MATH_CODE_RE.finditer(text)]
    if is_latex:
        spans.extend(m.span() for m in re.finditer(r"(?<!\\)(?:\\\\)*%[^\n]*", text))
    return spans


def _in_spans(start: int, end: int, spans: Sequence[Tuple[int, int]]) -> bool:
    return any(not (end <= s or start >= e) for s, e in spans)


def _is_non_citation_superscript_context(
    text: str,
    start: int,
    end: int,
    raw_match: str,
    is_explicit_bracketed: bool = False,
) -> bool:
    """Return True when a superscript token is a mathematical power, SI unit exponent, or ion charge rather than a citation."""
    if is_explicit_bracketed:
        return False
    # Reject signed exponents (s⁻¹, m⁻², mol⁻¹, ^-1, ^{-2}) and ion charges (Fe³⁺, SO₄²⁻)
    if raw_match.startswith(("⁻", "⁺", "-")) or raw_match.endswith(("⁺", "⁻")):
        return True
    if raw_match.startswith("^") and re.match(r"^\^\s*\{?\s*-", raw_match):
        return True
    if start > 0 and text[start - 1] in "⁻⁺":
        return True
    if end < len(text) and text[end] in "⁺⁻":
        return True

    prefix = text[:start]
    if not prefix:
        return False
    prev_ch = prefix[-1]
    # Reject powers of numbers (10², 2³, 10^3, 2^{10}) and chemical/math operators
    if prev_ch.isdigit() or prev_ch in "·/*×÷±−-+=^°ΩΩ":
        return True

    # Reject single Latin/Greek math variables (x^2, R^2, n^2, L^2, σ²) and scientific/SI unit tokens (m², cm³, Hz², μm², mol⁻¹)
    m_prev = re.search(r"([A-Za-z\u00b5\u0370-\u03ff\u2126]+)$", prefix)
    if m_prev:
        tok_norm = m_prev.group(1).replace("\u00b5", "μ").replace("\u2126", "Ω")
        if len(tok_norm) == 1:
            return True
        if tok_norm.lower() in SI_UNIT_AND_MATH_TOKENS:
            return True
    return False


def parse_author_year_clause(clause: str, is_narrative: bool = False) -> Optional[Dict[str, Any]]:
    s = clause.strip()
    m = re.fullmatch(rf"(.+?)[,，\s]+(?:({PUBLICATION_YEAR_PATTERN})([a-z])?|(n\.d\.))", s)
    if not m:
        return None
    author_part = m.group(1).strip(" ,;，；")
    year = int(m.group(2)) if m.group(2) else None
    suffix = m.group(3) or ""
    if re.fullmatch(r"\d+", author_part):
        return None

    # Strip leading citation introducers like "e.g.," or "see " ONLY in parenthetical form when an author follows
    author_clean = author_part
    if not is_narrative:
        stripped_intro = re.sub(r"^(?:e\.g\.,?\s+|see\s+|cf\.?\s+|如\s+)", "", author_part, flags=re.I).strip()
        if stripped_intro and stripped_intro != author_part:
            author_clean = stripped_intro
    if not author_clean or (len(author_clean) < 2 and not has_cjk(author_clean)):
        return None

    has_etal = bool(re.search(r"(?:\bet\s+al\.?|等)\s*$", author_clean, re.I))
    has_two = bool(re.search(r"\s+(?:and|&)\s+", author_clean, re.I))

    if has_cjk(author_clean):
        base_zh = re.sub(r"等$", "", author_clean).strip()
        if base_zh in NON_AUTHOR_ZH_WORDS or base_zh in {"自", "于", "截至", "约"}:
            return None
    else:
        first_tok = re.split(r"[\s,&]+", author_clean.lower())[0].strip(".")
        # Always reject pure non-author prepositions/structure/month words unless clearly part of an "et al." author string
        if not has_etal:
            if first_tok in NON_AUTHOR_EN_WORDS:
                return None
            if has_two:
                parts_two = [p.strip() for p in re.split(r"\s+(?:and|&)\s+", author_clean, maxsplit=1, flags=re.I)]
                if len(parts_two) == 2:
                    second_tok = re.split(r"[\s,&]+", parts_two[1].lower())[0].strip(".")
                    if second_tok in NON_AUTHOR_EN_WORDS:
                        return None
        elif first_tok in {"in", "since", "from", "until", "by", "year", "version", "after", "before", "circa", "vol", "no", "p", "pp", "fig", "table", "section", "chapter", "appendix"}:
            return None

    # Extract first surname
    first_author = re.split(r"\s+et\s+al\.?(?:\s|$)|\s+(?:and|&)\s+|等|和|、|,", author_clean, flags=re.I)[0].strip()
    if not first_author:
        return None
    return {
        "raw_clause": s,
        "author_display": author_clean,
        "first_author": first_author,
        "year": year,
        "year_suffix": suffix,
    }


def extract_citations_from_text(text: str, is_latex: bool = False) -> List[Dict[str, Any]]:
    """Extract all in-text citations from a single block/paragraph with exact character spans."""
    found: List[Dict[str, Any]] = []
    occupied: List[Tuple[int, int]] = []
    protected_spans = _find_protected_spans(text, is_latex)

    def overlaps(s: int, e: int) -> bool:
        return any(not (e <= os_ or s >= oe_) for os_, oe_ in occupied)

    def add_hit(s: int, e: int, raw: str, style: str, targets: List[Any], extra: Optional[Dict[str, Any]] = None) -> None:
        if overlaps(s, e) or _in_spans(s, e, protected_spans):
            return
        occupied.append((s, e))
        item = {
            "start": s,
            "end": e,
            "raw": raw,
            "notation": style,
            "targets": targets,
        }
        if extra:
            item.update(extra)
        found.append(item)

    # 1. LaTeX \cite{...}
    for m in LATEX_CITE_RE.finditer(text):
        keys = [k.strip() for k in m.group(2).split(",") if k.strip()]
        add_hit(m.start(), m.end(), m.group(0), "latex_cite", keys)

    # 2. Footnotes [^id]
    for m in FOOTNOTE_RE.finditer(text):
        add_hit(m.start(), m.end(), m.group(0), "footnote", [m.group(1)])

    # 3. HTML superscript <sup>1</sup>
    for m in SUP_HTML_RE.finditer(text):
        nums = expand_numeric_spec(m.group(1))
        if nums:
            add_hit(m.start(), m.end(), m.group(0), "superscript_numeric", nums, {"spec": m.group(1)})

    # 4. Caret superscript ^1, ^[1-3], ^{1,2}
    if not is_latex:
        for m in SUP_CARET_RE.finditer(text):
            is_explicit_bracketed = m.group(2) is not None
            if _is_non_citation_superscript_context(
                text, m.start(), m.end(), m.group(0), is_explicit_bracketed=is_explicit_bracketed
            ):
                continue
            spec = m.group(1) or m.group(2) or m.group(3) or ""
            nums = expand_numeric_spec(spec)
            if nums:
                add_hit(m.start(), m.end(), m.group(0), "superscript_numeric", nums, {"spec": spec})

    # 5. Unicode superscripts ¹⁻³
    for m in SUP_UNICODE_RE.finditer(text):
        if _is_non_citation_superscript_context(
            text, m.start(), m.end(), m.group(1), is_explicit_bracketed=False
        ):
            continue
        nums = expand_numeric_spec(m.group(1))
        if nums:
            add_hit(m.start(), m.end(), m.group(0), "superscript_numeric", nums, {"spec": m.group(1)})

    # 5b. IEEE range syntax [1]-[3] or [1]–[3]
    for m in IEEE_RANGE_RE.finditer(text):
        a, b = int(m.group(1)), int(m.group(2))
        nums = list(range(a, b + 1)) if a <= b and (b - a) <= 50 else [a, b]
        add_hit(m.start(), m.end(), m.group(0), "bracket_numeric", nums, {"spec": f"{a}-{b}"})

    # 6. Bracket numeric [1], [1, 2], [1-3]
    for m in BRACKET_NUM_RE.finditer(text):
        if re.search(r"(?:∈|\\in)\s*$", text[: m.start()]):
            continue
        # Skip if immediately inside a LaTeX \cite[...] option
        if is_latex and m.start() > 0 and text[max(0, m.start() - 12) : m.start()].endswith("cite"):
            continue
        nums = expand_numeric_spec(m.group(1))
        if nums:
            add_hit(m.start(), m.end(), m.group(0), "bracket_numeric", nums, {"spec": m.group(1)})

    # 7. Parenthetical Author-Year (Smith et al., 2020; Zhang, 2023)
    for m in PAREN_AY_RE.finditer(text):
        inner = m.group(2)
        clauses = [c.strip() for c in re.split(r"[;；]+", inner) if c.strip()]
        parsed_clauses = []
        for cl in clauses:
            pcl = parse_author_year_clause(cl, is_narrative=False)
            if pcl:
                parsed_clauses.append(pcl)
        if parsed_clauses and len(parsed_clauses) == len(clauses):
            add_hit(m.start(), m.end(), m.group(0), "author_year", parsed_clauses, {"form": "parenthetical"})

    # 8. Narrative Author-Year: Smith (2020), Smith et al. (2020), O'Brien (2021), or 张伟（2023）/ 张伟等（2023）
    for pat in (NARRATIVE_AY_EN_RE, NARRATIVE_AY_ZH_RE):
        for m in pat.finditer(text):
            pcl = parse_author_year_clause(f"{m.group(1)}, {m.group(2)}", is_narrative=True)
            if pcl:
                add_hit(m.start(), m.end(), m.group(0), "author_year", [pcl], {"form": "narrative"})

    found.sort(key=lambda x: x["start"])
    return found


def split_sentences_with_spans(text: str) -> List[Dict[str, Any]]:
    """Split a paragraph into sentences while respecting academic abbreviations & Chinese punctuation."""
    if not text.strip():
        return []
    abbrevs = ("et al.", "Fig.", "Figs.", "Tab.", "Eq.", "Eqs.", "Dr.", "Prof.", "e.g.", "i.e.", "n.d.", "vs.", "No.", "Vol.", "pp.", "ref.", "Ref.")
    trailing_sup_re = re.compile(
        r"^(?:<sup>\s*\[?\d+(?:\s*[-–—]\s*\d+)?(?:\s*[,，]\s*\d+(?:\s*[-–—]\s*\d+)?)*\]?\s*</sup>"
        r"|\^(?:\{[\d,\s\-–—]+\}|\[[\d,\s\-–—]+\]|\d+(?:[-–—]\d+)?(?:,\d+(?:[-–—]\d+)?)*)"
        r"|[¹²³⁴⁵⁶⁷⁸⁹⁰]+(?:[⁻,][¹²³⁴⁵⁶⁷⁸⁹⁰]+)*)",
        re.I,
    )
    spans: List[Dict[str, Any]] = []
    n = len(text)
    start = 0
    i = 0

    while i < n:
        ch = text[i]
        is_boundary = False
        if ch in "。！？":
            is_boundary = True
        elif ch in ".!?":
            # Check decimal number like 0.05
            if ch == "." and i > 0 and i + 1 < n and text[i - 1].isdigit() and text[i + 1].isdigit():
                is_boundary = False
            elif i + 1 == n or text[i + 1].isspace() or text[i + 1] in '"\')]】”’¹²³⁴⁵⁶⁷⁸⁹⁰^<':
                # Check abbreviations
                prefix = text[max(0, i - 10) : i + 1]
                if not any(prefix.endswith(ab) for ab in abbrevs):
                    is_boundary = True
        if is_boundary:
            end = i + 1
            while end < n and text[end] in '”’"\'':
                end += 1
            # Consume trailing superscript citation attached right after sentence-ending punctuation (e.g. results.² or results.^1)
            m_sup = trailing_sup_re.match(text[end:])
            if m_sup:
                end += m_sup.end()
            seg = text[start:end].strip()
            if seg:
                # Recompute exact start/end in original text
                real_start = text.find(seg, start)
                spans.append({"start": real_start, "end": real_start + len(seg), "text": seg})
            start = end
            while start < n and text[start].isspace():
                start += 1
            i = start
            continue
        i += 1

    if start < n:
        rem = text[start:].strip()
        if rem:
            real_start = text.find(rem, start)
            spans.append({"start": real_start, "end": real_start + len(rem), "text": rem})
    return spans


def load_manuscript_blocks(path: Path) -> Dict[str, Any]:
    """Load manuscript into structured blocks across .md, .txt, .tex, .docx, and .pdf."""
    ext = path.suffix.lower()
    blocks: List[Dict[str, Any]] = []
    existing_refs_raw: List[Dict[str, Any]] = []
    footnotes: Dict[str, str] = {}
    footnote_entries: List[Dict[str, Any]] = []
    parse_issues: List[str] = []
    pdf_page_count: Optional[int] = None
    is_latex = ext == ".tex"
    editable_conversion_needed = False
    raw_lines: List[str] = []

    if ext in (".md", ".markdown", ".txt", ".tex"):
        content = read_text(path)
        raw_lines = content.splitlines()
        in_refs = False
        in_appendix = False
        in_code = False
        in_thebibliography = False
        buf: List[str] = []
        buf_start_line = 1

        def flush_para(end_line: int) -> None:
            nonlocal buf
            if not buf:
                return
            joined = "\n".join(buf)
            first = buf[0].strip()
            btype = "caption" if CAPTION_RE.match(first) or (is_latex and "\\caption{" in joined) else "paragraph"
            blocks.append({
                "block_id": f"B{len(blocks) + 1:03d}",
                "type": btype,
                "section_zone": "appendix" if in_appendix else "body",
                "line_start": buf_start_line,
                "line_end": end_line,
                "text": joined,
            })
            buf = []

        for lineno, line in enumerate(raw_lines, 1):
            stripped = line.strip()
            if stripped.startswith("```"):
                flush_para(lineno - 1)
                in_code = not in_code
                blocks.append({
                    "block_id": f"B{len(blocks) + 1:03d}",
                    "type": "code_fence",
                    "section_zone": "appendix" if in_appendix else "body",
                    "line_start": lineno,
                    "line_end": lineno,
                    "text": line,
                })
                continue
            if in_code:
                blocks.append({
                    "block_id": f"B{len(blocks) + 1:03d}",
                    "type": "code_line",
                    "section_zone": "appendix" if in_appendix else "body",
                    "line_start": lineno,
                    "line_end": lineno,
                    "text": line,
                })
                continue

            # LaTeX thebibliography environment
            if is_latex and re.search(r"\\begin\{thebibliography\}", stripped):
                flush_para(lineno - 1)
                in_refs = True
                in_thebibliography = True
                blocks.append({
                    "block_id": f"B{len(blocks) + 1:03d}",
                    "type": "references_heading",
                    "section_zone": "references",
                    "line_start": lineno,
                    "line_end": lineno,
                    "text": line,
                })
                continue
            if is_latex and in_thebibliography and re.search(r"\\end\{thebibliography\}", stripped):
                in_thebibliography = False
                in_refs = False
                continue

            # Footnote definitions [^1]: ...
            m_fn = re.match(r"^\[\^([A-Za-z0-9_\-]+)\]:\s*(.+)$", stripped)
            if m_fn:
                flush_para(lineno - 1)
                footnotes[m_fn.group(1)] = m_fn.group(2).strip()
                footnote_entries.append({
                    "key": f"footnote:{m_fn.group(1)}",
                    "line_no": lineno,
                    "raw_line": m_fn.group(2),
                    "parsed": parse_formatted_reference_line(m_fn.group(2), path.name, lineno),
                })
                blocks.append({
                    "block_id": f"B{len(blocks) + 1:03d}",
                    "type": "footnote_def",
                    "section_zone": "footnotes",
                    "line_start": lineno,
                    "line_end": lineno,
                    "text": line,
                    "footnote_id": m_fn.group(1),
                })
                continue

            # Detect References heading
            if REF_HEADING_RE.match(stripped):
                flush_para(lineno - 1)
                in_refs = True
                blocks.append({
                    "block_id": f"B{len(blocks) + 1:03d}",
                    "type": "references_heading",
                    "section_zone": "references",
                    "line_start": lineno,
                    "line_end": lineno,
                    "text": line,
                })
                continue

            # Detect Appendix heading (ends References section if appendix follows refs)
            if APPENDIX_HEADING_RE.match(stripped) and (stripped.startswith("#") or stripped.startswith("\\")):
                flush_para(lineno - 1)
                in_refs = False
                in_appendix = True
                blocks.append({
                    "block_id": f"B{len(blocks) + 1:03d}",
                    "type": "heading",
                    "section_zone": "appendix",
                    "line_start": lineno,
                    "line_end": lineno,
                    "text": line,
                })
                continue

            if in_refs:
                if not stripped or (is_latex and stripped.startswith("%")):
                    continue
                if stripped.startswith("#") or (is_latex and stripped.startswith("\\section")):
                    in_refs = False
                    blocks.append({
                        "block_id": f"B{len(blocks) + 1:03d}",
                        "type": "heading",
                        "section_zone": "appendix" if in_appendix else "body",
                        "line_start": lineno,
                        "line_end": lineno,
                        "text": line,
                    })
                    continue
                if is_latex and stripped.startswith("\\bibitem"):
                    m_bi = re.match(r"\\bibitem(?:\[[^\]]*\])?\{([^}]+)\}\s*(.*)", stripped)
                    bkey = m_bi.group(1) if m_bi else f"bibitem_{len(existing_refs_raw) + 1}"
                    btext = m_bi.group(2) if m_bi else stripped
                    existing_refs_raw.append({
                        "line_no": lineno,
                        "raw_line": stripped,
                        "key": bkey,
                        "body_text": btext,
                        "parsed": parse_formatted_reference_line(btext, path.name, lineno),
                    })
                elif (
                    existing_refs_raw
                    and not re.match(r"^(?:\[\d+\]|\d+\.|\(\d+\)|\\bibitem)", stripped)
                    and (
                        re.match(r"^(?:\[\d+\]|\d+\.|\(\d+\)|\\bibitem)", existing_refs_raw[-1]["raw_line"])
                        or re.match(r"^(?:https?://|doi\s*[:：]|arxiv:)", stripped, re.I)
                    )
                ):
                    # Wrapped continuation line of previous reference entry
                    prev = existing_refs_raw[-1]
                    prev["raw_line"] = prev["raw_line"] + " " + stripped
                    btext = re.sub(r"^\\bibitem(?:\[[^\]]*\])?\{[^}]+\}\s*", "", prev["raw_line"]) if is_latex else prev["raw_line"]
                    prev["body_text"] = btext
                    prev["parsed"] = parse_formatted_reference_line(btext, path.name, prev["line_no"])
                else:
                    existing_refs_raw.append({
                        "line_no": lineno,
                        "raw_line": stripped,
                        "key": "",
                        "parsed": parse_formatted_reference_line(stripped, path.name, lineno),
                    })
                continue

            # Headings outside References
            if stripped.startswith("#") or (is_latex and re.match(r"^\\(?:sub)*section\*?\{", stripped)):
                flush_para(lineno - 1)
                blocks.append({
                    "block_id": f"B{len(blocks) + 1:03d}",
                    "type": "heading",
                    "section_zone": "appendix" if in_appendix else "body",
                    "line_start": lineno,
                    "line_end": lineno,
                    "text": line,
                })
                continue

            if not stripped:
                flush_para(lineno - 1)
                continue

            if not buf:
                buf_start_line = lineno
            buf.append(line)

        flush_para(len(raw_lines))

    elif ext == ".docx":
        try:
            import docx  # type: ignore
        except ImportError as exc:
            raise RuntimeError("python-docx is required to parse .docx manuscripts") from exc
        doc = docx.Document(str(path))
        in_refs = False
        in_appendix = False
        for idx, para in enumerate(doc.paragraphs):
            # Reconstruct paragraph text converting superscript numeric runs into ^[n] markers for analysis
            parts: List[str] = []
            for run in para.runs:
                rt = run.text or ""
                rt_s = rt.strip()
                if run.font.superscript and re.match(r"^\[?\d+(?:[-–—,\s]+\d+)*\]?$", rt_s):
                    is_brack = rt_s.startswith("[") and rt_s.endswith("]")
                    prefix_so_far = "".join(parts)
                    if is_brack or not _is_non_citation_superscript_context(
                        prefix_so_far + rt_s,
                        len(prefix_so_far),
                        len(prefix_so_far) + len(rt_s),
                        rt_s,
                        is_explicit_bracketed=False,
                    ):
                        inner = rt_s.strip("[]")
                        parts.append(f"^[{inner}]")
                    else:
                        parts.append(rt)
                else:
                    parts.append(rt)
            text = "".join(parts) if parts else para.text
            stripped = text.strip()
            style_name = (para.style.name if para.style else "").lower()
            if not stripped:
                continue
            if REF_HEADING_RE.match(stripped):
                in_refs = True
                blocks.append({
                    "block_id": f"B{len(blocks) + 1:03d}",
                    "type": "references_heading",
                    "section_zone": "references",
                    "docx_para_index": idx,
                    "text": stripped,
                })
                continue
            if APPENDIX_HEADING_RE.match(stripped) and "heading" in style_name:
                in_refs = False
                in_appendix = True
            if in_refs:
                existing_refs_raw.append({
                    "line_no": idx + 1,
                    "docx_para_index": idx,
                    "raw_line": stripped,
                    "key": "",
                    "parsed": parse_formatted_reference_line(stripped, path.name, idx + 1),
                })
                continue
            btype = "heading" if "heading" in style_name or "title" in style_name else ("caption" if "caption" in style_name or CAPTION_RE.match(stripped) else "paragraph")
            heading_level = re.search(r"heading\s+(\d+)", style_name)
            blocks.append({
                "block_id": f"B{len(blocks) + 1:03d}",
                "type": btype,
                "section_zone": "appendix" if in_appendix else "body",
                "docx_para_index": idx,
                "heading_level": int(heading_level.group(1)) if heading_level else 1,
                "text": stripped,
            })

    elif ext == ".pdf":
        editable_conversion_needed = True
        pdf_res = extract_pdf_text(path, max_pages=50)
        pdf_page_count = pdf_res["page_count"] if pdf_res["ok"] else None
        page_texts = pdf_res.get("page_texts", [])
        if not pdf_res["ok"]:
            parse_issues.append(f"PDF extraction failed: {pdf_res.get('error', 'unknown error')}")
        elif not pdf_res["text"].strip():
            parse_issues.append("PDF contains no extractable text. OCR or a text version is required.")
        elif pdf_page_count > len(page_texts):
            parse_issues.append(f"Extracted {len(page_texts)} of {pdf_page_count} PDF pages.")
        in_refs = False
        in_appendix = False
        for page, page_text in enumerate(page_texts, 1):
            paragraph: List[str] = []

            def flush_pdf_paragraph() -> None:
                if paragraph:
                    text = "\n".join(paragraph)
                    blocks.append({
                        "block_id": f"B{len(blocks) + 1:03d}",
                        "type": "caption" if CAPTION_RE.match(text) else "paragraph",
                        "section_zone": "appendix" if in_appendix else "body",
                        "page": page,
                        "text": text,
                    })
                    paragraph.clear()

            for line_no, line in enumerate(page_text.splitlines(), 1):
                line = line.strip()
                if not line:
                    flush_pdf_paragraph()
                    continue
                is_refs = bool(REF_HEADING_RE.match(line))
                is_appendix = bool(APPENDIX_HEADING_RE.match(line))
                heading = PDF_HEADING_RE.fullmatch(line)
                if is_refs or is_appendix or heading:
                    flush_pdf_paragraph()
                    in_refs = is_refs
                    in_appendix = in_appendix or is_appendix
                    number = heading.group("number") if heading else ""
                    blocks.append({
                        "block_id": f"B{len(blocks) + 1:03d}",
                        "type": "references_heading" if is_refs else "heading",
                        "section_zone": "references" if is_refs else ("appendix" if in_appendix else "body"),
                        "page": page,
                        "heading_level": 1 + number.count(".") if number else 1,
                        "text": heading.group("title") if heading else line,
                    })
                elif in_refs:
                    existing_refs_raw.append({
                        "line_no": line_no,
                        "page": page,
                        "raw_line": line,
                        "key": "",
                        "parsed": parse_formatted_reference_line(line, path.name, line_no),
                    })
                else:
                    paragraph.append(line)
            flush_pdf_paragraph()

    return {
        "file": str(path),
        "extension": ext,
        "is_latex": is_latex,
        "editable_conversion_needed": editable_conversion_needed,
        "blocks": blocks,
        "existing_refs_raw": existing_refs_raw,
        "footnotes": footnotes,
        "footnote_entries": footnote_entries,
        "pdf_page_count": pdf_page_count,
        "parse_issues": parse_issues,
    }


def match_parsed_ref_to_canonical(
    parsed_ref: Dict[str, Any],
    canonical_records: Sequence[Dict[str, Any]],
) -> Tuple[Optional[str], float, str]:
    """Match an existing manuscript bibliography entry to a canonical library record."""
    if not parsed_ref:
        return None, 0.0, "empty_parsed_ref"

    p_doi = normalize_doi(parsed_ref.get("doi_raw") or parsed_ref.get("doi") or "")
    p_arxiv = parsed_ref.get("arxiv_id") or ""
    p_title = parsed_ref.get("title") or ""
    p_authors = parsed_ref.get("authors") or []
    p_year = parsed_ref.get("year")
    p_key = parsed_ref.get("original_key") or ""

    # 1. Exact DOI match
    if p_doi:
        for rec in canonical_records:
            rec_doi = normalize_doi(rec.get("doi") or "")
            pre_doi = normalize_doi((rec.get("preprint_provenance") or {}).get("preprint_doi") or "")
            if p_doi in (rec_doi, pre_doi) and p_doi:
                return rec["canonical_id"], 1.0, "doi_exact"

    # 2. Exact arXiv match
    if p_arxiv:
        for rec in canonical_records:
            rec_arx = rec.get("arxiv_id") or ""
            pre_arx = (rec.get("preprint_provenance") or {}).get("preprint_arxiv_id") or ""
            if p_arxiv in (rec_arx, pre_arx) and p_arxiv:
                return rec["canonical_id"], 0.98, "arxiv_exact"

    # 3. Alias key match (for LaTeX \bibitem{key})
    if p_key and not p_key.isdigit() and not p_key.startswith("line_"):
        for rec in canonical_records:
            if p_key == rec["citekey"] or p_key in (rec.get("alias_keys") or []):
                return rec["canonical_id"], 0.99, "alias_key_exact"

    # 4. Title + author + year similarity
    best_id: Optional[str] = None
    best_score = 0.0
    best_reason = ""
    for rec in canonical_records:
        tsims = [
            title_similarity(p_title, rec.get("title") or ""),
            title_similarity(p_title, rec.get("alt_title") or ""),
            title_similarity(p_title, rec.get("title_zh") or ""),
            title_similarity(p_title, rec.get("title_en") or ""),
        ]
        tsim = max(tsims)
        aov = author_overlap_score(p_authors, rec.get("authors") or [])
        if rec.get("authors_zh"):
            aov = max(aov, author_overlap_score(p_authors, rec["authors_zh"]))
        if rec.get("authors_en"):
            aov = max(aov, author_overlap_score(p_authors, rec["authors_en"]))
        yr_ok = (p_year is None or rec.get("year") is None or abs(p_year - rec["year"]) <= 2)
        score = 0.72 * tsim + 0.28 * aov
        if tsim >= 0.72 and (aov >= 0.4 or not p_authors) and yr_ok and score > best_score:
            best_score = round(score, 4)
            best_id = rec["canonical_id"]
            best_reason = f"title_author_match(tsim={tsim:.2f},aov={aov:.2f})"
        elif tsim >= 0.88 and yr_ok and score > best_score:
            best_score = round(score, 4)
            best_id = rec["canonical_id"]
            best_reason = f"title_near_exact(tsim={tsim:.2f})"

    if best_id:
        return best_id, best_score, best_reason
    return None, 0.0, "unmatched_in_canonical_library"


def author_year_surname_key(display: str) -> str:
    author = parse_author_name(display) if has_cjk(display) else {"family": display}
    return surname_to_latin_key(author)


def match_author_year_to_canonical(
    ay_target: Dict[str, Any],
    canonical_records: Sequence[Dict[str, Any]],
) -> Optional[str]:
    first = ay_target.get("first_author") or ""
    year = ay_target.get("year")
    author_display = ay_target.get("author_display") or ""
    year_suffix = (ay_target.get("year_suffix") or "").lower()
    first_key = author_year_surname_key(first)
    if not first_key:
        return None

    has_etal = bool(re.search(r"(?:\bet\s+al\.?|等)\s*$", author_display, re.I))
    second_key = ""
    if not has_etal:
        parts_two = re.split(r"\s+(?:and|&)\s+|和|、", author_display, maxsplit=1, flags=re.I)
        if len(parts_two) == 2 and parts_two[1].strip():
            s_cand = parts_two[1].strip()
            second_key = author_year_surname_key(s_cand)

    scored_candidates: List[Tuple[int, int, str]] = []
    for idx, rec in enumerate(canonical_records):
        ry = rec.get("year")
        pre_y = (rec.get("preprint_provenance") or {}).get("preprint_year")
        if ry != year and (year is None or pre_y != year):
            continue
        author_lists = [rec.get("authors") or [], rec.get("authors_zh") or [], rec.get("authors_en") or []]
        best_author_score = -1
        for al in author_lists:
            if not (al and surname_to_latin_key(al[0]) == first_key):
                continue
            sc = 0
            if has_etal:
                sc = 3 if len(al) >= 3 else (1 if len(al) == 2 else 0)
            elif second_key:
                if len(al) == 2 and surname_to_latin_key(al[1]) == second_key:
                    sc = 4
                elif len(al) >= 2 and surname_to_latin_key(al[1]) == second_key:
                    sc = 3
                elif len(al) == 2:
                    sc = 1
            else:
                # Single-author citation (e.g. Smith (2020)): strongly prefer 1-author record when disambiguating
                sc = 3 if len(al) == 1 else (1 if len(al) == 2 else 0)
            if sc > best_author_score:
                best_author_score = sc
        if best_author_score >= 0:
            scored_candidates.append((best_author_score, idx, rec["canonical_id"]))

    if not scored_candidates:
        return None
    max_sc = max(c[0] for c in scored_candidates)
    top = [c[2] for c in scored_candidates if c[0] == max_sc]
    if len(top) > 1 and len(year_suffix) == 1 and "a" <= year_suffix <= "z":
        s_idx = ord(year_suffix) - ord("a")
        if 0 <= s_idx < len(top):
            return top[s_idx]
    return top[0]


# Polarity & directional contradiction cues for claim-to-abstract verification
NEGATION_EN_RE = re.compile(
    r"\b(?:"
    r"did\s+not|does\s+not|do\s+not|didn't|doesn't|don't|"
    r"was\s+not|were\s+not|is\s+not|are\s+not|wasn't|weren't|isn't|aren't|"
    r"has\s+not|have\s+not|had\s+not|hasn't|haven't|hadn't|"
    r"will\s+not|would\s+not|won't|wouldn't|"
    r"cannot|can\s+not|can't|could\s+not|couldn't|"
    r"fail(?:ed|s|ing)?\s+to|unable\s+to|"
    r"no\s+significant(?:ly)?|not\s+significantly|"
    r"no\s+(?:clear\s+|statistically\s+significant\s+|meaningful\s+|measurable\s+|detectable\s+|observable\s+)?"
    r"(?:improvement|improvements|effect|effects|difference|differences|benefit|benefits|gain|gains|reduction|increase|evidence|impact|advantage|association|correlation)|"
    r"without\s+(?:improving|significant|reducing|enhancing|increasing|any\s+(?:significant|measurable|clear)\s+(?:improvement|effect|benefit|gain))|"
    r"neither|never|"
    r"lack(?:ed|s|ing)?\s+(?:significant|any|clear|sufficient)|"
    r"not\s+(?:improve|improved|enhance|enhanced|increase|increased|reduce|reduced|shorten|shortened|outperform|outperformed|effective|beneficial|associated|superior|better)"
    r")\b",
    re.I,
)
NEGATION_ZH_RE = re.compile(
    r"(?:未显著|未改善|未提高|未提升|未降低|未减少|未缩短|未能|没能|并未|并没有|并无|"
    r"没有(?:显著|明显|改善|提升|提高|降低|减少|缩短|带来(?:显著|明显)?)|"
    r"无法(?:改善|提升|提高|降低|减少|缩短)|"
    r"并无显著|无明显|无显著|不显著|无改善|无效果|无差异|无益|无效|"
    r"未观察到(?:显著|明显)?|未发现(?:显著|明显)?|未见(?:显著|明显)?|不足以(?:改善|提升|提高|降低|减少|缩短)|"
    r"并未带来(?:显著|明显)?)"
)
SELF_METHOD_NEG_RE = re.compile(
    r"\b(?:we|our\s+(?:study|paper|work|model|method)|this\s+(?:study|paper|work))\s+"
    r"(?:did\s+not|do\s+not|does\s+not|have\s+not|cannot)\s+"
    r"(?:use|adopt|apply|include|consider|evaluate|implement|rely|follow|assume)\b"
    r"|(?:本文|本研究|我们)(?:未|并未|没有)(?:采用|使用|考虑|包含|引入|假设|依赖)",
    re.I,
)
DIR_INCREASE_RE = re.compile(
    r"\b(?:increas(?:ed|es|ing)?|rais(?:ed|es|ing)?|elevat(?:ed|es|ing)?|rose|ris(?:en|es|ing)|grew|grow(?:s|ing)?|boost(?:ed|s|ing)?)\b"
    r"|(?:增加|升高|上升|增高|提高)",
    re.I,
)
DIR_DECREASE_RE = re.compile(
    r"\b(?:decreas(?:ed|es|ing)?|reduc(?:ed|es|ing)?|lower(?:ed|s|ing)?|shorten(?:ed|s|ing)?|drop(?:ped|s|ping)?|declin(?:ed|es|ing)?|fell|fall(?:s|ing)?|diminish(?:ed|es|ing)?)\b"
    r"|(?:减少|降低|缩短|下降|减弱)",
    re.I,
)
DIR_IMPROVE_RE = re.compile(
    r"\b(?:improv(?:ed|es|ing|ement)|enhanc(?:ed|es|ing|ement)|outperform(?:ed|s|ing)?|benefit(?:ed|s|ing)?|superior)\b"
    r"|(?:改善|提升|优化|优于)",
    re.I,
)
DIR_WORSEN_RE = re.compile(
    r"\b(?:worsen(?:ed|s|ing)?|degrad(?:ed|es|ing|ation)|deteriorat(?:ed|es|ing|ion)|harm(?:ed|s|ing|ful)?|inferior|adverse)\b"
    r"|(?:恶化|退化|劣于|损害)",
    re.I,
)
INVERSE_METRICS_RE = re.compile(
    r"\b(?:error|errors|loss|losses|latency|cost|costs|time|noise|risk|mortality|toxicity|complication|complications|failure|failures)\b"
    r"|(?:误差|损失|延迟|耗时|成本|噪声|风险|死亡率|毒性|并发症|失败)",
    re.I,
)
AFFIRMATIVE_OUTCOME_RE = re.compile(
    r"\b(?:improv(?:ed|es|ing)|enhanc(?:ed|es|ing)|increas(?:ed|es|ing)|decreas(?:ed|es|ing)|reduc(?:ed|es|ing)|shorten(?:ed|s|ing)?|"
    r"achiev(?:ed|es|ing)|outperform(?:ed|s|ing)|accelerat(?:ed|es|ing)|demonstrat(?:ed|es)|confirm(?:ed|s)|"
    r"yield(?:ed|s)|significant(?:ly)?|effective(?:ly)?|superior|benefit(?:ed|s)?)\b"
    r"|(?:改善|提升|提高|增加|降低|减少|缩短|实现|达到|加速|显著|有效|优于|证实|表明|显示)",
    re.I,
)

# Clause splitters for multi-metric contrastive/coordinating sentences
CONTRAST_CLAUSE_SPLIT_RE = re.compile(
    r"(?:"
    r";\s*(?:however,?\s*|nevertheless,?\s*|nonetheless,?\s*|yet\s+|while\s+|whereas\s+)?"
    r"|,\s*(?:but|yet|whereas|while|although|though|however)\b\s*"
    r"|\s+(?:but|whereas|yet)\s+"
    r"|(?:\s*,\s*|\s+)and\s+(?=(?:did\s+not|does\s+not|do\s+not|didn't|doesn't|don't|was\s+not|were\s+not|is\s+not|are\s+not|has\s+not|have\s+not|cannot|can\s+not|could\s+not|fail(?:ed|s|ing)?\s+to|no\s+(?:significant|improvement|effect|difference|reduction)|not\s+|never\b))"
    r"|(?:\s*,\s*|\s+)(?=without\s+(?:improving|reducing|increasing|decreasing|enhancing|significant|any\s+(?:significant|measurable|clear)))"
    r"|[；]"
    r"|[，,]?\s*(?:然而|但是|不过|可是|反而|而是|与此同时|另一方面)[，,\s]*"
    r"|[，,]\s*(?:但|而|却)\s*"
    r"|(?<=[\u4e00-\u9fff])(?:但|却|而)(?=(?:并未|并没有|未|没有|不能|无法|无))"
    r")",
    re.I,
)
CLAIM_COORD_PRED_SPLIT_RE = re.compile(
    r"(?:\s*,\s*|\s+)and\s+(?=(?:improv(?:ed|es|ing)|enhanc(?:ed|es|ing)|increas(?:ed|es|ing)|boost(?:ed|s|ing)?|"
    r"reduc(?:ed|es|ing)|decreas(?:ed|es|ing)|lower(?:ed|s|ing)?|shorten(?:ed|s|ing)?|"
    r"worsen(?:ed|s|ing)?|degrad(?:ed|es|ing)|deteriorat(?:ed|es|ing)|accelerat(?:ed|es|ing))\b)"
    r"|[，,]\s*(?:并|并且|同时|而且)\s*(?=(?:提高|提升|改善|增强|增加|降低|减少|缩短|恶化|退化|加速|未|并未|没有))",
    re.I,
)
LEADING_CONCESSION_EN_RE = re.compile(r"^(?:although|though|while|whereas)\s+", re.I)
LEADING_CONCESSION_ZH_RE = re.compile(r"^(?:虽然|尽管|虽)")

# First-predicate finder for isolating shared subject prefixes (e.g. "Adaptive sampling" in "Adaptive sampling improved accuracy...")
CLAUSE_PREDICATE_ANCHOR_RE = re.compile(
    r"\b(?:did\s+not|does\s+not|do\s+not|didn't|doesn't|don't|was\s+not|were\s+not|is\s+not|are\s+not|"
    r"has\s+not|have\s+not|had\s+not|cannot|can\s+not|could\s+not|fail(?:ed|s|ing)?\s+to|unable\s+to|"
    r"significantly\s+(?:improv|enhanc|increas|reduc|decreas|lower|shorten|worsen|degrad|boost|accelerat)|"
    r"improv(?:ed|es|ing)|enhanc(?:ed|es|ing)|increas(?:ed|es|ing)|boost(?:ed|s|ing)?|rais(?:ed|es|ing)?|"
    r"reduc(?:ed|es|ing)|decreas(?:ed|es|ing)|lower(?:ed|s|ing)?|shorten(?:ed|s|ing)?|"
    r"worsen(?:ed|s|ing)?|degrad(?:ed|es|ing)|deteriorat(?:ed|es|ing)|outperform(?:ed|s|ing)?|"
    r"accelerat(?:ed|es|ing)|achiev(?:ed|es|ing)|yield(?:ed|s)|show(?:ed|s)|demonstrat(?:ed|es)|"
    r"affect(?:ed|s|ing)?|impact(?:ed|s|ing)?|without\s+(?:improv|reduc|increas|decreas|enhanc))\b"
    r"|(?:并未|并没有|未能|没能|无法|没有(?:显著|明显|改善|提升|提高|降低|减少|缩短)|"
    r"未(?:显著|改善|提高|提升|降低|减少|缩短)|显著(?:提高|提升|改善|增加|降低|减少|缩短|加速)|"
    r"提高|提升|改善|增强|增加|降低|减少|缩短|加速|恶化|退化|实现|达到)",
    re.I,
)

# Tokens excluded from distinguishing clause-metric overlap (negation function words, discourse markers, generic verbs)
CLAUSE_NEG_AND_FUNC_TOKENS: Set[str] = {
    "did", "not", "does", "do", "didn", "doesn", "don", "was", "were", "is", "are",
    "has", "have", "had", "will", "would", "can", "cannot", "could", "fail", "failed",
    "fails", "failing", "unable", "no", "without", "neither", "nor", "never", "lack",
    "lacked", "lacks", "significant", "significantly", "however", "but", "yet", "whereas",
    "while", "although", "though", "still", "also", "even", "only", "compared", "than",
    "both", "overall", "prior", "work", "showed", "shown", "demonstrated", "reported",
    "found", "study", "studies", "paper", "results", "result", "method", "methods",
    "model", "models", "approach", "system", "it", "they", "this", "that", "these", "those",
    # Predicate verbs (scored separately via predicate concepts so metric/object tokens stay clean)
    "improve", "improved", "improves", "improving", "improvement",
    "enhance", "enhanced", "enhances", "enhancing", "enhancement",
    "increase", "increased", "increases", "increasing",
    "boost", "boosted", "boosts", "boosting",
    "reduce", "reduced", "reduces", "reducing", "reduction",
    "decrease", "decreased", "decreases", "decreasing",
    "lower", "lowered", "lowers", "lowering",
    "shorten", "shortened", "shortens", "shortening",
    "worsen", "worsened", "worsens", "worsening",
    "degrade", "degraded", "degrades", "degrading", "degradation",
    "deteriorate", "deteriorated", "deteriorates", "deteriorating",
    "accelerate", "accelerated", "accelerates", "accelerating",
    "outperform", "outperformed", "outperforms", "achieve", "achieved", "achieves",
    "affect", "affected", "affects", "impact", "impacted", "impacts", "effect", "effects",
    # Chinese negation / generic discourse / predicate bigrams
    "并未", "未能", "没有", "无法", "未改", "未提", "未降", "未减", "未缩", "显著", "明显",
    "研究", "表明", "显示", "结果", "已有", "前期", "先前", "提高", "提升", "改善", "增强",
    "增加", "降低", "减少", "缩短", "下降", "恶化", "退化", "加速", "但是", "然而", "不过",
}

# Bilingual EN<->ZH metric/object concept bridge (used for clause disambiguation & cross-lingual polarity verification)
BILINGUAL_METRIC_CONCEPTS: Tuple[Tuple[str, re.Pattern[str]], ...] = (
    ("c:accuracy", re.compile(r"\baccurac(?:y|ies)\b|准确率|精确度|正确率|精度", re.I)),
    ("c:classification", re.compile(r"\bclassif(?:ication|ier|ying|y)\b|分类", re.I)),
    ("c:training", re.compile(r"\btrain(?:ing)?\b|训练", re.I)),
    ("c:time", re.compile(r"\b(?:time|runtime|duration|overhead)\b|时间|耗时|时长", re.I)),
    ("c:latency", re.compile(r"\blatenc(?:y|ies)\b|延迟|时延", re.I)),
    ("c:speed", re.compile(r"\b(?:speed|velocity)\b|速度|速率", re.I)),
    ("c:throughput", re.compile(r"\bthroughput\b|吞吐量|吞吐率", re.I)),
    ("c:efficiency", re.compile(r"\befficien(?:cy|t)\b|效率|效能", re.I)),
    ("c:memory", re.compile(r"\b(?:memory|ram|vram|footprint)\b|内存|显存", re.I)),
    ("c:cost", re.compile(r"\b(?:cost|costs|flops)\b|成本|计算开销|开销", re.I)),
    ("c:error", re.compile(r"\b(?:error|errors|rmse|mae|mse)\b|误差|错误率", re.I)),
    ("c:loss", re.compile(r"\bloss(?:es)?\b|损失", re.I)),
    ("c:precision", re.compile(r"\bprecision\b|精确率|查准率", re.I)),
    ("c:recall", re.compile(r"\brecall\b|召回率|查全率", re.I)),
    ("c:f1", re.compile(r"\bf1(?:[- ]?score)?\b|f1值|f1分数", re.I)),
    ("c:robustness", re.compile(r"\brobust(?:ness)?\b|鲁棒性|稳健性", re.I)),
    ("c:generalization", re.compile(r"\bgenerali[sz](?:ation|e|ed|ing)\b|泛化", re.I)),
    ("c:convergence", re.compile(r"\bconverg(?:ence|e|ed|ing)\b|收敛", re.I)),
    ("c:stability", re.compile(r"\bstabilit(?:y|ies)|stable\b|稳定性|稳定", re.I)),
    ("c:selectivity", re.compile(r"\bselectivit(?:y|ies)\b|选择性", re.I)),
    ("c:survival", re.compile(r"\bsurvival\b|生存率|生存期|存活率", re.I)),
    ("c:mortality", re.compile(r"\bmortalit(?:y|ies)\b|死亡率|病死率", re.I)),
    ("c:recovery", re.compile(r"\brecover(?:y|ies|ed|ing)\b|康复|恢复", re.I)),
    ("c:toxicity", re.compile(r"\btoxicit(?:y|ies)\b|毒性", re.I)),
    ("c:energy", re.compile(r"\b(?:energy|power)\b|能耗|功耗|能量", re.I)),
    ("c:sensitivity", re.compile(r"\bsensitivit(?:y|ies)\b|灵敏度|敏感性", re.I)),
    ("c:specificity", re.compile(r"\bspecificit(?:y|ies)\b|特异性", re.I)),
    ("c:quality", re.compile(r"\bqualit(?:y|ies)\b|质量", re.I)),
    ("c:scalability", re.compile(r"\bscalab(?:ility|le)\b|可扩展性", re.I)),
    ("c:variance", re.compile(r"\bvariance\b|方差", re.I)),
)

# Bilingual EN<->ZH method/subject concepts (kept separate from metrics so shared subjects never mask clause metrics)
BILINGUAL_METHOD_CONCEPTS: Tuple[Tuple[str, re.Pattern[str]], ...] = (
    ("m:adaptive", re.compile(r"\badaptive\b|自适应", re.I)),
    ("m:sampling", re.compile(r"\bsampl(?:ing|e|ed|es)\b|采样|抽样", re.I)),
    ("m:active_learning", re.compile(r"\bactive\s+learning\b|主动学习", re.I)),
    ("m:diffusion", re.compile(r"\bdiffusion\b|扩散", re.I)),
    ("m:graph_nn", re.compile(r"\bgraph\s+(?:neural|attention)\b|图神经网络|图注意力", re.I)),
    ("m:quantization", re.compile(r"\bquantiz(?:ation|ed|e)\b|量化", re.I)),
    ("m:vitamin_d", re.compile(r"\bvitamin\s*d\b|维生素\s*d", re.I)),
)

# Bilingual EN<->ZH predicate/effect concepts
BILINGUAL_PREDICATE_CONCEPTS: Tuple[Tuple[str, re.Pattern[str]], ...] = (
    ("p:improve", re.compile(r"\b(?:improv(?:ed|es|ing|ement)|enhanc(?:ed|es|ing|ement)|increas(?:ed|es|ing)|boost(?:ed|s|ing)?|rais(?:ed|es|ing)?|elevat(?:ed|es|ing)?|outperform(?:ed|s|ing)?)\b|提高|提升|改善|增强|增加|升高|上升|优化|优于", re.I)),
    ("p:reduce", re.compile(r"\b(?:reduc(?:ed|es|ing|tion)|decreas(?:ed|es|ing)|lower(?:ed|s|ing)?|shorten(?:ed|s|ing)?|minimi[sz](?:ed|es|ing)|drop(?:ped|s|ping)?|declin(?:ed|es|ing)?)\b|减少|降低|缩短|下降|减小|减弱|削减", re.I)),
    ("p:worsen", re.compile(r"\b(?:worsen(?:ed|s|ing)?|degrad(?:ed|es|ing|ation)|deteriorat(?:ed|es|ing|ion)|harm(?:ed|s|ing|ful)?)\b|恶化|退化|损害|劣于", re.I)),
    ("p:accelerate", re.compile(r"\b(?:accelerat(?:ed|es|ing|ion)|speed(?:s|ing)?\s+up|sped\s+up)\b|加速|加快", re.I)),
)


def _find_negation_hit(text: str) -> str:
    m_en = NEGATION_EN_RE.search(text or "")
    if m_en:
        return m_en.group(0)
    m_zh = NEGATION_ZH_RE.search(text or "")
    if m_zh:
        return m_zh.group(0)
    return ""


def _extract_bilingual_concepts(text: str) -> Tuple[Set[str], Set[str], Set[str]]:
    """Return (metric_concepts, predicate_concepts, method_concepts) bridged across EN and ZH."""
    s = text or ""
    metrics = {cid for cid, pat in BILINGUAL_METRIC_CONCEPTS if pat.search(s)}
    preds = {cid for cid, pat in BILINGUAL_PREDICATE_CONCEPTS if pat.search(s)}
    methods = {cid for cid, pat in BILINGUAL_METHOD_CONCEPTS if pat.search(s)}
    return metrics, preds, methods


def _split_polarity_clauses(text: str, split_coord_predicates: bool = False) -> List[str]:
    """Split a sentence into contrastive or independently negated clauses without creating empty stubs."""
    s = (text or "").strip()
    if not s:
        return []
    parts = [p.strip(" ,;，；") for p in CONTRAST_CLAUSE_SPLIT_RE.split(s) if p and p.strip(" ,;，；")]
    # Handle leading concession ("Although A, B" / "虽然A，B") when not already split by a conjunction
    if len(parts) == 1:
        only = parts[0]
        if LEADING_CONCESSION_EN_RE.match(only) and "," in only:
            left, right = only.split(",", 1)
            if len(left.strip()) >= 8 and len(right.strip()) >= 6:
                parts = [left.strip(), right.strip()]
        elif LEADING_CONCESSION_ZH_RE.match(only) and "，" in only:
            left, right = only.split("，", 1)
            if len(left.strip()) >= 4 and len(right.strip()) >= 4:
                parts = [left.strip(), right.strip()]

    if split_coord_predicates:
        expanded: List[str] = []
        for p in parts:
            sub = [sp.strip(" ,;，；") for sp in CLAIM_COORD_PRED_SPLIT_RE.split(p) if sp and sp.strip(" ,;，；")]
            # Only accept coordinated split when the first half already contains a predicate/effect cue
            if len(sub) >= 2 and CLAUSE_PREDICATE_ANCHOR_RE.search(sub[0]):
                expanded.extend(sub)
            else:
                expanded.append(p)
        parts = expanded

    cleaned = [p for p in parts if len(p) >= 3]
    return cleaned if cleaned else [s]


def _fuzzy_token_overlap_count(toks_a: Set[str], toks_b: Set[str]) -> int:
    exact = toks_a & toks_b
    count = len(exact)
    rem_a = [w for w in toks_a - exact if len(w) >= 5 and w.isascii() and w.isalpha()]
    rem_b = [w for w in toks_b - exact if len(w) >= 5 and w.isascii() and w.isalpha()]
    if rem_a and rem_b:
        stems_b = {w[:5] for w in rem_b}
        matched_stems = {w[:5] for w in rem_a if w[:5] in stems_b}
        count += len(matched_stems)
    return count


def _extract_clause_profiles(clauses: Sequence[str]) -> List[Dict[str, Any]]:
    """Build distinguishing metric/object and predicate profiles for each clause, stripping shared subjects."""
    # Identify shared subject prefix from clause 0 ONLY when clause 0 has post-verb object content
    # and the pre-verb prefix does not already carry a topic-fronted metric concept.
    shared_subject_toks: Set[str] = set()
    if len(clauses) >= 2:
        c0 = clauses[0]
        m_pred = CLAUSE_PREDICATE_ANCHOR_RE.search(c0)
        if m_pred and m_pred.start() > 0:
            pre_verb = c0[: m_pred.start()].strip()
            post_verb = c0[m_pred.end() :].strip(" .,;，。；")
            pre_metrics, _, _ = _extract_bilingual_concepts(pre_verb)
            post_toks = title_tokens(post_verb) - CLAUSE_NEG_AND_FUNC_TOKENS
            post_metrics, _, _ = _extract_bilingual_concepts(post_verb)
            if pre_verb and not pre_metrics and (post_toks or post_metrics):
                shared_subject_toks = title_tokens(pre_verb) - CLAUSE_NEG_AND_FUNC_TOKENS

    raw_clause_toks: List[Set[str]] = [title_tokens(cl) - CLAUSE_NEG_AND_FUNC_TOKENS for cl in clauses]
    all_common_toks: Set[str] = set.intersection(*raw_clause_toks) if len(raw_clause_toks) >= 2 else set()

    profiles: List[Dict[str, Any]] = []
    for idx, cl in enumerate(clauses):
        metrics, preds, methods = _extract_bilingual_concepts(cl)
        obj_toks = raw_clause_toks[idx] - all_common_toks
        if idx == 0 and shared_subject_toks:
            obj_toks = obj_toks - shared_subject_toks
        neg_hit = _find_negation_hit(cl)
        profiles.append({
            "index": idx,
            "text": cl,
            "obj_toks": obj_toks,
            "metric_concepts": metrics,
            "pred_concepts": preds,
            "method_concepts": methods,
            "neg_hit": neg_hit,
            "is_neg": bool(neg_hit),
        })
    return profiles


def _evaluate_single_clause_against_profiles(
    claim_clause: str,
    abs_profiles: Sequence[Dict[str, Any]],
    matched_sent: str,
    matched_from_abstract: bool,
) -> Dict[str, Any]:
    """Align a single claim clause against multi-clause opposing-polarity abstract profiles.

    Returns dict with keys:
      outcome: 'matched_supported' | 'matched_mismatch' | 'ambiguous'
      clause_text: matched clause text (or '')
      basis: explanation string
    """
    claim_toks = title_tokens(claim_clause) - CLAUSE_NEG_AND_FUNC_TOKENS
    c_metrics, c_preds, _ = _extract_bilingual_concepts(claim_clause)
    claim_neg_hit = _find_negation_hit(claim_clause)
    claim_neg = bool(claim_neg_hit)

    scored: List[Dict[str, Any]] = []
    for prof in abs_profiles:
        raw_obj_hits = _fuzzy_token_overlap_count(claim_toks, prof["obj_toks"])
        concept_metric_hits = len(c_metrics & prof["metric_concepts"])
        metric_hits = max(raw_obj_hits, concept_metric_hits)
        pred_hits = len(c_preds & prof["pred_concepts"])
        total_score = 2 * metric_hits + pred_hits
        scored.append({
            "prof": prof,
            "metric_hits": metric_hits,
            "pred_hits": pred_hits,
            "score": total_score,
        })

    scored.sort(key=lambda x: (x["score"], x["metric_hits"], x["pred_hits"]), reverse=True)
    best = scored[0]
    best_prof = best["prof"]
    opp_candidates = [x for x in scored[1:] if x["prof"]["is_neg"] != best_prof["is_neg"]]
    best_opp = opp_candidates[0] if opp_candidates else None

    src_label = "abstract" if matched_from_abstract else "title"

    # Require at least one distinguishing metric/object match AND clear separation from opposite-polarity clauses
    is_clear = best["metric_hits"] >= 1 and best["score"] >= 2
    if is_clear and best_opp and best_opp["metric_hits"] >= 1:
        if best["metric_hits"] < best_opp["metric_hits"] * 2 and best["score"] < best_opp["score"] + 3:
            is_clear = False

    if not is_clear:
        return {
            "outcome": "ambiguous",
            "clause_text": "",
            "basis": (
                f'Ambiguous clause-level polarity scope: matched library {src_label} sentence contains '
                f'contrastive clauses with opposing polarities, and the claim does not unambiguously target '
                f'a single clause/metric — verify manually against: "{matched_sent}"'
            ),
        }

    abs_cl_text = best_prof["text"]
    abs_neg = best_prof["is_neg"]
    abs_neg_hit = best_prof["neg_hit"]

    if abs_neg and not claim_neg:
        return {
            "outcome": "matched_mismatch",
            "clause_text": abs_cl_text,
            "basis": (
                f'Polarity contradiction on matched clause ("{abs_cl_text}"): claim asserts an affirmative effect, '
                f'whereas the aligned {src_label} clause reports a negative/null outcome ("{abs_neg_hit}") '
                f'in: "{matched_sent}"'
            ),
        }
    if claim_neg and not abs_neg and not SELF_METHOD_NEG_RE.search(claim_clause):
        if AFFIRMATIVE_OUTCOME_RE.search(abs_cl_text) or best["metric_hits"] >= 1:
            return {
                "outcome": "matched_mismatch",
                "clause_text": abs_cl_text,
                "basis": (
                    f'Polarity contradiction on matched clause ("{abs_cl_text}"): claim negates the finding '
                    f'("{claim_neg_hit}"), whereas the aligned {src_label} clause reports an affirmative outcome '
                    f'in: "{matched_sent}"'
                ),
            }
    if not claim_neg and not abs_neg:
        dir_conflict = _detect_directional_conflict(claim_clause, abs_cl_text)
        if dir_conflict:
            return {
                "outcome": "matched_mismatch",
                "clause_text": abs_cl_text,
                "basis": (
                    f'Polarity contradiction on matched clause ("{abs_cl_text}", {dir_conflict}) '
                    f'in library {src_label}: "{matched_sent}"'
                ),
            }

    pol_desc = "matching negative polarity" if (claim_neg and abs_neg) else "matching affirmative polarity"
    return {
        "outcome": "matched_supported",
        "clause_text": abs_cl_text,
        "basis": (
            f'Clause-scoped alignment ({pol_desc}) verified against matched {src_label} clause '
            f'"{abs_cl_text}" in: "{matched_sent}"'
        ),
    }


def _select_best_evidence_sentence(
    claim_sentence: str,
    claim_toks: Set[str],
    abstract_text: str,
    title_text: str,
) -> Tuple[str, int, bool]:
    """Select the most relevant sentence from abstract_text (or title_text fallback).

    Returns (matched_sentence, fuzzy_overlap_count, from_abstract).
    """
    from_abstract = bool(abstract_text and abstract_text.strip())
    source_text = abstract_text.strip() if from_abstract else (title_text or "").strip()
    if not source_text:
        return "", 0, False

    sent_objs = split_sentences_with_spans(source_text)
    candidates = [s["text"] for s in sent_objs if s.get("text")] or [source_text]
    c_metrics, c_preds, c_methods = _extract_bilingual_concepts(claim_sentence)
    c_concepts = c_metrics | c_preds | c_methods

    best_sent = candidates[0]
    best_ov = 0
    best_rank: Tuple[int, int, float] = (-1, -1, -1.0)
    for cs in candidates:
        cs_toks = title_tokens(cs)
        raw_ov = _fuzzy_token_overlap_count(claim_toks, cs_toks)
        cs_metrics, cs_preds, cs_methods = _extract_bilingual_concepts(cs)
        concept_ov = len(c_concepts & (cs_metrics | cs_preds | cs_methods))
        ov_count = max(raw_ov, concept_ov)
        has_cue = bool(
            _find_negation_hit(cs)
            or DIR_INCREASE_RE.search(cs)
            or DIR_DECREASE_RE.search(cs)
            or DIR_IMPROVE_RE.search(cs)
            or DIR_WORSEN_RE.search(cs)
        )
        density = round(ov_count / max(1, len(cs_toks)), 4)
        rank = (ov_count, 1 if has_cue else 0, density)
        if rank > best_rank:
            best_rank = rank
            best_sent = cs
            best_ov = ov_count
    return best_sent, best_ov, from_abstract


def _detect_directional_conflict(claim_sentence: str, matched_sent: str) -> str:
    """Detect clear directional antonym conflicts between two non-negated sentences."""
    def _axes(txt: str) -> Tuple[Optional[str], Optional[str]]:
        has_inc = bool(DIR_INCREASE_RE.search(txt))
        has_dec = bool(DIR_DECREASE_RE.search(txt))
        has_imp = bool(DIR_IMPROVE_RE.search(txt))
        has_wor = bool(DIR_WORSEN_RE.search(txt))
        quant = "increase" if (has_inc and not has_dec and not has_wor) else ("decrease" if (has_dec and not has_inc and not has_imp) else None)
        val = "improve" if (has_imp and not has_wor and not has_dec) else ("worsen" if (has_wor and not has_imp and not has_inc) else None)
        return quant, val

    c_q, c_v = _axes(claim_sentence)
    a_q, a_v = _axes(matched_sent)

    if (c_q == "increase" and a_q == "decrease") or (c_q == "decrease" and a_q == "increase"):
        return f"directional conflict: claim asserts {c_q} whereas abstract reports {a_q}"
    if (c_v == "improve" and a_v == "worsen") or (c_v == "worsen" and a_v == "improve"):
        return f"directional conflict: claim asserts {c_v} whereas abstract reports {a_v}"

    # Cross-axis (improve vs decrease / increase vs worsen) only when neither sentence discusses an inverse metric like error/latency/mortality
    if not INVERSE_METRICS_RE.search(claim_sentence) and not INVERSE_METRICS_RE.search(matched_sent):
        if c_v == "improve" and a_q == "decrease":
            return "directional conflict: claim asserts improvement whereas abstract reports a decrease"
        if c_q == "increase" and a_v == "worsen":
            return "directional conflict: claim asserts an increase whereas abstract reports worsening"
        if c_v == "worsen" and a_q == "increase":
            return "directional conflict: claim asserts worsening whereas abstract reports an increase"
        if c_q == "decrease" and a_v == "improve":
            return "directional conflict: claim asserts a decrease whereas abstract reports improvement"
    return ""


def score_claim_alignment(sentence: str, rec: Dict[str, Any]) -> Dict[str, Any]:
    """Compute conservative lexical & clause-scoped polarity alignment between a claim sentence and library metadata/abstract."""
    sent_toks = title_tokens(sentence)
    title_text = " ".join(filter(None, [rec.get("title"), rec.get("alt_title"), rec.get("title_zh"), rec.get("title_en")]))
    abstract_text = rec.get("abstract") or ""
    kw_text = " ".join(rec.get("keywords") or [])
    venue_text = rec.get("venue") or ""

    ref_toks = title_tokens(f"{title_text} {abstract_text} {kw_text} {venue_text}")
    overlap = sorted(sent_toks & ref_toks)
    denom = max(1, min(len(sent_toks), 12))
    ratio = round(len(overlap) / denom, 3)

    abs_stripped = abstract_text.strip()
    has_abstract = len(abs_stripped) >= (12 if has_cjk(abs_stripped) else 25)

    matched_sent, matched_ov_count, matched_from_abstract = _select_best_evidence_sentence(
        sentence, sent_toks, abstract_text, title_text
    )

    excerpt = f"Title: {rec.get('title', '')}"
    if matched_sent and matched_from_abstract:
        excerpt += f' | Abstract: "{matched_sent}"'
    elif abs_stripped:
        excerpt += f" | Abstract: {abs_stripped[:240]}{'...' if len(abs_stripped) > 240 else ''}"
    elif rec.get("keywords"):
        excerpt += f" | Keywords: {', '.join(rec['keywords'][:8])}"

    sent_has_cjk = has_cjk(sentence)
    ref_has_cjk = has_cjk(f"{title_text} {abstract_text}")
    is_cross_lingual = sent_has_cjk != ref_has_cjk

    # Bilingual concept overlap for cross-lingual and clause-scoped polarity verification
    c_metrics, c_preds, c_methods = _extract_bilingual_concepts(sentence)
    r_metrics, r_preds, r_methods = _extract_bilingual_concepts(matched_sent or f"{title_text} {abstract_text}")
    concept_overlap_count = len((c_metrics | c_preds | c_methods) & (r_metrics | r_preds | r_methods))
    has_topic_link = (matched_ov_count >= 2) or (len(overlap) >= 2 and matched_ov_count >= 1) or (concept_overlap_count >= 2)

    # Polarity & directional contradiction audit (clause-scoped when matched_sent has opposing-polarity clauses)
    claim_neg_hit = _find_negation_hit(sentence)
    abs_neg_hit = _find_negation_hit(matched_sent) if matched_sent else ""
    claim_neg = bool(claim_neg_hit)
    abs_neg = bool(abs_neg_hit)

    polarity_mismatch_basis = ""
    polarity_ambiguous_basis = ""
    clause_verified_supported_basis = ""

    abs_clauses = _split_polarity_clauses(matched_sent, split_coord_predicates=False) if matched_sent else []
    abs_profiles = _extract_clause_profiles(abs_clauses) if len(abs_clauses) >= 2 else []
    has_opposing_abs_clauses = (
        len(abs_profiles) >= 2
        and any(p["is_neg"] for p in abs_profiles)
        and any(not p["is_neg"] for p in abs_profiles)
    )

    if matched_sent and has_opposing_abs_clauses:
        claim_clauses = _split_polarity_clauses(sentence, split_coord_predicates=True)
        evals = [
            _evaluate_single_clause_against_profiles(cc, abs_profiles, matched_sent, matched_from_abstract)
            for cc in claim_clauses
        ]
        mismatches = [ev for ev in evals if ev["outcome"] == "matched_mismatch"]
        ambiguous = [ev for ev in evals if ev["outcome"] == "ambiguous"]
        supported_evs = [ev for ev in evals if ev["outcome"] == "matched_supported"]
        if mismatches:
            polarity_mismatch_basis = mismatches[0]["basis"]
        elif ambiguous or not supported_evs:
            polarity_ambiguous_basis = (ambiguous[0] if ambiguous else evals[0])["basis"]
        else:
            clause_verified_supported_basis = "; ".join(ev["basis"] for ev in supported_evs)
    elif matched_sent and has_topic_link:
        if abs_neg and not claim_neg:
            polarity_mismatch_basis = (
                f'Polarity contradiction: claim asserts an affirmative effect, whereas the matched library '
                f'{"abstract" if matched_from_abstract else "title"} sentence reports a negative/null result '
                f'("{abs_neg_hit}"): "{matched_sent}"'
            )
        elif claim_neg and not abs_neg and not SELF_METHOD_NEG_RE.search(sentence):
            if AFFIRMATIVE_OUTCOME_RE.search(matched_sent) or matched_ov_count >= 3:
                polarity_mismatch_basis = (
                    f'Polarity contradiction: claim negates the finding ("{claim_neg_hit}"), whereas the matched library '
                    f'{"abstract" if matched_from_abstract else "title"} sentence reports an affirmative outcome: "{matched_sent}"'
                )
        elif not claim_neg and not abs_neg:
            dir_conflict = _detect_directional_conflict(sentence, matched_sent)
            if dir_conflict:
                polarity_mismatch_basis = (
                    f'Polarity contradiction ({dir_conflict}); matched library '
                    f'{"abstract" if matched_from_abstract else "title"} sentence states: "{matched_sent}"'
                )

    if rec.get("verification_status") == "suspected_fabricated":
        status = "mismatch"
        basis = "Cited entry flagged as suspected_fabricated in metadata audit; cannot substantiate claim."
    elif polarity_mismatch_basis:
        status = "mismatch"
        basis = polarity_mismatch_basis
    elif polarity_ambiguous_basis:
        status = "partial_support" if has_topic_link else "insufficient_library_evidence"
        basis = polarity_ambiguous_basis
    elif clause_verified_supported_basis:
        status = "supported"
        basis = clause_verified_supported_basis
    elif len(overlap) >= 4 or (has_abstract and ratio >= 0.25):
        status = "supported"
        if matched_sent and matched_from_abstract:
            pol_note = " and matching negative polarity" if (claim_neg and abs_neg) else ""
            basis = (
                f'Strong topic/terminology{pol_note} alignment ({len(overlap)} shared domain tokens: '
                f'{", ".join(overlap[:8])}) backed by library abstract: "{matched_sent}"'
            )
        else:
            basis = f"Strong topic/terminology alignment ({len(overlap)} shared domain tokens: {', '.join(overlap[:8])}) backed by library {'title+abstract' if has_abstract else 'title/keywords'}."
    elif len(overlap) >= 2 or ratio >= 0.12:
        status = "partial_support"
        if matched_sent and matched_from_abstract:
            basis = (
                f'Moderate lexical alignment ({len(overlap)} shared tokens: {", ".join(overlap[:6])}). '
                f'Matched library abstract sentence: "{matched_sent}" (verify exact quantitative claim manually if needed).'
            )
        else:
            basis = (
                f"Moderate lexical alignment ({len(overlap)} shared tokens: {', '.join(overlap[:6])}). "
                + ("Abstract present; verify exact quantitative claim manually if needed." if has_abstract else "Library record lacks full abstract; confirmed topic relevance from title/metadata only.")
            )
    elif is_cross_lingual:
        # Cross-lingual citation (e.g., Chinese manuscript citing an English journal paper):
        # lexical overlap across scripts cannot diagnose a semantic mismatch unless bridged concepts confirm alignment.
        num_sent = set(re.findall(r"\b\d+(?:\.\d+)?%?\b", sentence))
        num_ref = set(re.findall(r"\b\d+(?:\.\d+)?%?\b", f"{title_text} {abstract_text}"))
        shared_anchors = sorted((num_sent & num_ref) | set(overlap))
        if shared_anchors:
            status = "partial_support"
            basis = f"Cross-lingual citation with shared quantitative/symbol anchors ({', '.join(shared_anchors[:6])}); review semantic alignment against library abstract."
        elif concept_overlap_count >= 2:
            status = "partial_support"
            basis = f'Cross-lingual citation with shared bridged domain concepts ({concept_overlap_count}); review semantic alignment against library abstract: "{matched_sent}"'
        else:
            status = "insufficient_library_evidence"
            basis = "Cross-lingual citation (manuscript and library metadata use different scripts); automated lexical overlap cannot judge semantic equivalence — confirm against library abstract."
    elif not has_abstract:
        status = "insufficient_library_evidence"
        basis = "Library record lacks abstract/full text and shares insufficient title tokens to verify claim automatically."
    else:
        status = "insufficient_library_evidence"
        basis = (
            f"Low lexical overlap ({len(overlap)} shared tokens) against library title and abstract "
            "(may reflect a paraphrased/summary citation or a semantic mismatch); verify semantically against the abstract."
        )

    return {
        "alignment_status": status,
        "lexical_overlap_count": len(overlap),
        "lexical_overlap_tokens": overlap[:10],
        "matched_abstract_sentence": matched_sent if matched_from_abstract else "",
        "evidence_basis": basis,
        "library_excerpt": excerpt,
    }


def rank_candidate_refs_for_sentence(sentence: str, canonical_records: Sequence[Dict[str, Any]], top_k: int = 3) -> List[Dict[str, Any]]:
    sent_toks = title_tokens(sentence)
    if not sent_toks:
        return []
    scored: List[Tuple[float, Dict[str, Any], List[str]]] = []
    for rec in canonical_records:
        if rec.get("verification_status") == "suspected_fabricated":
            continue
        blob = " ".join(filter(None, [
            rec.get("title"), rec.get("alt_title"), rec.get("title_zh"), rec.get("title_en"),
            rec.get("abstract"), " ".join(rec.get("keywords") or []), rec.get("venue"),
        ]))
        rtoks = title_tokens(blob)
        ov = sorted(sent_toks & rtoks)
        if not ov:
            continue
        score = round(len(ov) / max(1, min(len(sent_toks), 12)), 4)
        scored.append((score, rec, ov))
    scored.sort(key=lambda x: x[0], reverse=True)
    return [
        {
            "canonical_id": rec["canonical_id"],
            "citekey": rec["citekey"],
            "title": rec.get("title", ""),
            "year": rec.get("year"),
            "score": sc,
            "shared_tokens": ov[:8],
        }
        for sc, rec, ov in scored[:top_k]
    ]


def analyze_manuscript(work_dir: Path, manuscript_path: Optional[Path] = None) -> Dict[str, Any]:
    work_dir = work_dir.resolve()
    manifest = read_json(work_dir / "manifest.json") if (work_dir / "manifest.json").exists() else {}

    if manuscript_path is None:
        pm = manifest.get("primary_manuscript")
        if not pm:
            raise FileNotFoundError("No primary manuscript found in manifest.json and no --manuscript provided.")
        manuscript_path = Path(pm["path"])
    manuscript_path = manuscript_path.resolve()

    loaded = load_manuscript_blocks(manuscript_path)

    # Load canonical library; if no external library exists, build it from manuscript's embedded ref list!
    canon_path = work_dir / "library_canonical.json"
    if canon_path.exists():
        canon_data = read_json(canon_path)
        canonical_records = canon_data.get("records", [])
    else:
        canonical_records = []

    embedded_refs = loaded["existing_refs_raw"] + [
        entry for entry in loaded["footnote_entries"]
        if entry["parsed"] and (
            entry["parsed"]["authors"] and entry["parsed"]["year"]
            or validate_doi_syntax(entry["parsed"]["doi_raw"])["valid"]
            or entry["parsed"]["arxiv_id"]
        )
    ]
    if not canonical_records and embedded_refs:
        # Write temporary extracted list and run process_libraries so embedded refs get full dedup & metadata audit!
        embedded_txt = work_dir / "_embedded_manuscript_refs.txt"
        embedded_txt.write_text(
            "\n".join(item.get("body_text", item["raw_line"]) for item in embedded_refs),
            encoding="utf-8",
        )
        process_libraries(
            [{"path": str(embedded_txt), "relative_path": f"{manuscript_path.name}#references", "format_hint": "formatted_list"}],
            work_dir,
        )
        canon_data = read_json(canon_path)
        canonical_records = canon_data.get("records", [])

    canon_by_id = {r["canonical_id"]: r for r in canonical_records}
    alias_to_canon: Dict[str, str] = {}
    for r in canonical_records:
        alias_to_canon[r["canonical_id"]] = r["canonical_id"]
        alias_to_canon[r["citekey"]] = r["canonical_id"]
        for ak in r.get("alias_keys") or []:
            alias_to_canon.setdefault(ak, r["canonical_id"])

    # Map existing manuscript end-of-text references -> canonical_id
    # AND detect manuscript-vs-library metadata discrepancies (year/volume/pages/author order)
    old_ref_map: Dict[str, Dict[str, Any]] = {}
    old_ref_to_canonical: Dict[str, Optional[str]] = {}
    unmatched_existing_refs: List[Dict[str, Any]] = []
    canonical_to_old_nums: Dict[str, List[str]] = {}
    manuscript_ref_metadata_conflicts: List[Dict[str, Any]] = []

    for idx, entry in enumerate(loaded["existing_refs_raw"] + loaded["footnote_entries"], 1):
        parsed = entry.get("parsed")
        orig_num = None
        if parsed and parsed.get("raw_fields", {}).get("original_number") is not None:
            orig_num = str(parsed["raw_fields"]["original_number"])
        key = entry.get("key") or orig_num or str(idx)
        cid, score, reason = match_parsed_ref_to_canonical(parsed or {}, canonical_records)
        old_ref_to_canonical[key] = cid
        old_ref_map[key] = {
            "old_key": key,
            "line_no": entry["line_no"],
            "raw_line": entry["raw_line"],
            "canonical_id": cid,
            "match_score": score,
            "match_reason": reason,
        }
        if cid:
            canonical_to_old_nums.setdefault(cid, []).append(key)
            # Compare manuscript ref fields vs canonical library record (skip expected preprint-year difference)
            rec = canon_by_id[cid]
            if parsed and not parsed.get("is_preprint"):
                diffs: List[str] = []
                if parsed.get("year") and rec.get("year") and parsed["year"] != rec["year"]:
                    pre_y = (rec.get("preprint_provenance") or {}).get("preprint_year")
                    if parsed["year"] != pre_y:
                        diffs.append(f"year(manuscript={parsed['year']} vs library={rec['year']})")
                if parsed.get("volume") and rec.get("volume") and str(parsed["volume"]) != str(rec["volume"]):
                    diffs.append(f"volume(manuscript={parsed['volume']} vs library={rec['volume']})")
                if parsed.get("pages") and rec.get("pages") and parsed["pages"] != rec["pages"]:
                    diffs.append(f"pages(manuscript={parsed['pages']} vs library={rec['pages']})")
                p_auths = [surname_to_latin_key(a) for a in (parsed.get("authors") or []) if surname_to_latin_key(a)]
                r_auths = [surname_to_latin_key(a) for a in (rec.get("authors") or []) if surname_to_latin_key(a)]
                if len(p_auths) >= 2 and len(r_auths) >= 2 and set(p_auths) == set(r_auths) and p_auths != r_auths:
                    diffs.append(f"author_order(manuscript={p_auths} vs library={r_auths})")
                if diffs:
                    manuscript_ref_metadata_conflicts.append({
                        "old_key": key,
                        "canonical_id": cid,
                        "citekey": rec["citekey"],
                        "discrepancies": diffs,
                        "raw_line": entry["raw_line"],
                    })
        else:
            unmatched_existing_refs.append(old_ref_map[key])

    # Extract in-text citations across all non-reference blocks
    citation_occurrences: List[Dict[str, Any]] = []
    dangling_citations: List[Dict[str, Any]] = []
    heading_citations: List[Dict[str, Any]] = []
    claim_candidates: List[Dict[str, Any]] = []
    claim_alignments: List[Dict[str, Any]] = []
    cited_old_keys: Set[str] = set()
    cited_canonical_ids: Set[str] = set()
    numeric_appearance_order: List[int] = []

    cite_point_counter = 1
    sent_counter = 1

    for block in loaded["blocks"]:
        if block["type"] in ("references_heading", "code_fence", "code_line", "footnote_def"):
            continue
        text = block["text"]
        cites = extract_citations_from_text(text, is_latex=loaded["is_latex"])
        block["citations"] = cites

        if block["type"] == "heading" and cites:
            heading_citations.append({
                "block_id": block["block_id"],
                "text": text,
                "citations": [c["raw"] for c in cites],
            })

        # Resolve every citation in this block
        for c in cites:
            resolved_ids: List[Optional[str]] = []
            unresolved_targets: List[str] = []
            if c["notation"] in ("bracket_numeric", "superscript_numeric"):
                for num in c["targets"]:
                    if num not in numeric_appearance_order:
                        numeric_appearance_order.append(num)
                    snum = str(num)
                    cited_old_keys.add(snum)
                    if snum in old_ref_to_canonical and old_ref_to_canonical[snum]:
                        cid = old_ref_to_canonical[snum]
                        resolved_ids.append(cid)
                        cited_canonical_ids.add(cid)  # type: ignore[arg-type]
                    elif not loaded["existing_refs_raw"] and 1 <= num <= len(canonical_records):
                        cid = canonical_records[num - 1]["canonical_id"]
                        resolved_ids.append(cid)
                        cited_canonical_ids.add(cid)
                    else:
                        resolved_ids.append(None)
                        unresolved_targets.append(snum)
            elif c["notation"] == "latex_cite":
                for key in c["targets"]:
                    cited_old_keys.add(key)
                    cid = alias_to_canon.get(key) or old_ref_to_canonical.get(key)
                    if cid:
                        resolved_ids.append(cid)
                        cited_canonical_ids.add(cid)
                    else:
                        resolved_ids.append(None)
                        unresolved_targets.append(key)
            elif c["notation"] == "author_year":
                for ay in c["targets"]:
                    cid = match_author_year_to_canonical(ay, canonical_records)
                    if cid:
                        resolved_ids.append(cid)
                        cited_canonical_ids.add(cid)
                    else:
                        resolved_ids.append(None)
                        unresolved_targets.append(ay["raw_clause"])
            elif c["notation"] == "footnote":
                for fn_id in c["targets"]:
                    key = f"footnote:{fn_id}"
                    cited_old_keys.add(key)
                    cid = old_ref_to_canonical.get(key)
                    if cid:
                        resolved_ids.append(cid)
                        cited_canonical_ids.add(cid)
                    else:
                        resolved_ids.append(None)
                        unresolved_targets.append(key)

            occ = {
                "occurrence_id": f"C{len(citation_occurrences) + 1:03d}",
                "block_id": block["block_id"],
                "block_type": block["type"],
                "section_zone": block["section_zone"],
                "raw": c["raw"],
                "notation": c["notation"],
                "start": c["start"],
                "end": c["end"],
                "targets": c["targets"],
                "resolved_canonical_ids": resolved_ids,
                "unresolved_targets": unresolved_targets,
            }
            citation_occurrences.append(occ)
            if unresolved_targets:
                dangling_citations.append({
                    "occurrence_id": occ["occurrence_id"],
                    "block_id": block["block_id"],
                    "raw": c["raw"],
                    "unresolved_targets": unresolved_targets,
                    "context": text[max(0, c["start"] - 60) : min(len(text), c["end"] + 60)],
                })

        # Sentence-level claim analysis & alignment scaffold
        if block["type"] in ("paragraph", "caption"):
            sents = split_sentences_with_spans(text)
            for s in sents:
                sid = f"S{sent_counter:03d}"
                sent_counter += 1
                sent_cites = [
                    occ for occ in citation_occurrences
                    if occ["block_id"] == block["block_id"] and occ["start"] >= s["start"] and occ["end"] <= s["end"] + 2
                ]
                if sent_cites:
                    for occ in sent_cites:
                        for cid in occ["resolved_canonical_ids"]:
                            if not cid or cid not in canon_by_id:
                                continue
                            rec = canon_by_id[cid]
                            al = score_claim_alignment(s["text"], rec)
                            claim_alignments.append({
                                "citation_point_id": f"CP{cite_point_counter:03d}",
                                "sentence_id": sid,
                                "block_id": block["block_id"],
                                "occurrence_id": occ["occurrence_id"],
                                "sentence_text": s["text"],
                                "canonical_id": cid,
                                "citekey": rec["citekey"],
                                "reference_title": rec.get("title", ""),
                                **al,
                            })
                            cite_point_counter += 1
                else:
                    # Classify uncited sentence
                    is_own = any(p.search(s["text"]) for p in OWN_WORK_PATTERNS)
                    is_claim = (not is_own) and any(p.search(s["text"]) for p in CLAIM_CUE_PATTERNS)
                    if is_claim:
                        cands = rank_candidate_refs_for_sentence(s["text"], canonical_records, top_k=3)
                        # Suggest placing before terminal punctuation
                        anchor = s["text"].rstrip(".。!?！？")
                        claim_candidates.append({
                            "sentence_id": sid,
                            "block_id": block["block_id"],
                            "block_type": block["type"],
                            "sentence_text": s["text"],
                            "classification": "likely_needs_citation",
                            "suggested_anchor_substring": anchor[-45:] if len(anchor) > 45 else anchor,
                            "candidate_references": cands,
                        })

    # Detect uncited existing references and duplicate-pointing old numbers
    uncited_existing_refs = [
        info for k, info in old_ref_map.items() if k not in cited_old_keys
    ]
    duplicate_pointing_old_refs = [
        {"canonical_id": cid, "old_keys": keys}
        for cid, keys in canonical_to_old_nums.items()
        if len(keys) > 1
    ]
    out_of_order_numeric = (
        numeric_appearance_order != list(range(1, len(numeric_appearance_order) + 1))
        if numeric_appearance_order
        else False
    )

    analysis = {
        "schema_version": "1.0",
        "generated_at": utc_now_iso(),
        "manuscript_file": str(manuscript_path),
        "extension": loaded["extension"],
        "is_latex": loaded["is_latex"],
        "editable_conversion_needed": loaded["editable_conversion_needed"],
        "pdf_page_count": loaded["pdf_page_count"],
        "parse_issues": loaded["parse_issues"],
        "summary": {
            "blocks_count": len(loaded["blocks"]),
            "in_text_citation_markers": len(citation_occurrences),
            "existing_bibliography_entries": len(loaded["existing_refs_raw"]) + len(loaded["footnote_entries"]),
            "resolved_unique_canonical_cited": len(cited_canonical_ids),
            "dangling_citations_count": len(dangling_citations),
            "uncited_existing_refs_count": len(uncited_existing_refs),
            "unmatched_existing_refs_count": len(unmatched_existing_refs),
            "duplicate_pointing_old_refs_count": len(duplicate_pointing_old_refs),
            "out_of_order_numeric": out_of_order_numeric,
            "numeric_first_appearance_order": numeric_appearance_order,
            "heading_citations_count": len(heading_citations),
            "claim_candidates_needing_citation": len(claim_candidates),
            "manuscript_ref_metadata_conflicts_count": len(manuscript_ref_metadata_conflicts),
        },
        "old_ref_map": old_ref_map,
        "dangling_citations": dangling_citations,
        "uncited_existing_refs": uncited_existing_refs,
        "unmatched_existing_refs": unmatched_existing_refs,
        "duplicate_pointing_old_refs": duplicate_pointing_old_refs,
        "manuscript_ref_metadata_conflicts": manuscript_ref_metadata_conflicts,
        "heading_citations": heading_citations,
        "citation_occurrences": citation_occurrences,
        "claim_candidates": claim_candidates,
        "blocks": loaded["blocks"],
    }
    write_json_atomic(work_dir / "manuscript_analysis.json", analysis)

    # Build editable citation_plan.json scaffold (if one doesn't already exist or overwrite scaffold)
    target_style = manifest.get("target_style", "gbt7714_numeric")
    notation_mode = manifest.get("notation_mode", "latex_cite" if loaded["is_latex"] else "bracket_numeric")

    plan = {
        "schema_version": "1.0",
        "generated_at": utc_now_iso(),
        "manuscript_file": str(manuscript_path),
        "target_style": target_style,
        "notation_mode": notation_mode,
        "references_heading": "参考文献" if target_style.startswith("gbt7714") else "References",
        "old_ref_to_canonical": old_ref_to_canonical,
        "section_order": [],
        "operations": [],
        "claim_alignments": claim_alignments,
        "unresolved_items": [
            {
                "type": "dangling_citation",
                "occurrence_id": d["occurrence_id"],
                "block_id": d["block_id"],
                "raw": d["raw"],
                "targets": d["unresolved_targets"],
                "action_needed": "Verify against library or remove/replace in citation_plan.json operations.",
            }
            for d in dangling_citations
        ] + [
            {
                "type": "unmatched_existing_reference",
                "old_key": u["old_key"],
                "raw_line": u["raw_line"],
                "action_needed": "Not found in input library; confirm provenance or remove.",
            }
            for u in unmatched_existing_refs
        ],
    }
    write_json_atomic(work_dir / "citation_plan.json", plan)
    return analysis


def main() -> int:
    parser = argparse.ArgumentParser(description="Analyze manuscript citations, detect sync issues, and scaffold citation_plan.json.")
    parser.add_argument("--work-dir", type=Path, default=Path("/app/work"))
    parser.add_argument("--manuscript", type=Path, default=None)
    args = parser.parse_args()

    analysis = analyze_manuscript(work_dir=args.work_dir, manuscript_path=args.manuscript)
    print(json.dumps({"ok": True, "summary": analysis["summary"]}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
