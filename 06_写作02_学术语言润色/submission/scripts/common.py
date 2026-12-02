#!/usr/bin/env python3
"""Shared deterministic utilities for the academic-language-polishing skill.

Provides dynamic path resolution, encoding-safe atomic I/O, environment probing,
academic sentence segmentation (EN/ZH/mixed/LaTeX), protected invariant extraction,
5-tier epistemic hedging classification, causality-vs-correlation detection,
negation/scope conservation helpers, word-level diffs, and Harbor output contract helpers.
"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import difflib
import json
import os
import re
import shutil
import tempfile
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

SKILL_ROOT = Path(__file__).resolve().parent.parent
REFERENCES_DIR = SKILL_ROOT / "references"
SCHEMAS_DIR = SKILL_ROOT / "schemas"
SKILL_NAME = "academic-language-polishing"
SCHEMA_VERSION = "1.0.0"

VALID_EDIT_TYPES = {
    "grammar_agreement",
    "tense_voice",
    "article_preposition",
    "punctuation_mechanics",
    "collocation_word_choice",
    "modifier_syntax",
    "sentence_structure",
    "conciseness_redundancy",
    "chinglish_idiomaticity",
    "structural_chinglish_rewrite",
    "bilingual_translation",
    "register_academic_tone",
    "hype_removal",
    "terminology_unification",
    "acronym_standardization",
    "cohesion_transition",
    "formatting_markup",
    "no_change",
}

VAGUE_RATIONALES = {
    "improved flow",
    "improved clarity",
    "better wording",
    "better phrasing",
    "better flow",
    "polished",
    "polished text",
    "polished sentence",
    "more academic",
    "more formal",
    "fixed grammar",
    "grammar fix",
    "grammar",
    "edited",
    "revised",
    "rewritten",
    "cleaned up",
    "minor edit",
    "minor edits",
    "style improvement",
    "improved style",
    "润色",
    "润色表达",
    "优化表达",
    "优化语言",
    "语言润色",
    "修改语法",
    "语法修改",
    "更学术",
    "更流畅",
    "改进表达",
}

US_UK_SPELLING_PAIRS: List[Tuple[str, str]] = [
    ("analyze", "analyse"),
    ("analyzed", "analysed"),
    ("analyzing", "analysing"),
    ("optimize", "optimise"),
    ("optimized", "optimised"),
    ("optimizing", "optimising"),
    ("optimization", "optimisation"),
    ("characterize", "characterise"),
    ("characterized", "characterised"),
    ("characterizing", "characterising"),
    ("characterization", "characterisation"),
    ("synthesize", "synthesise"),
    ("synthesized", "synthesised"),
    ("synthesizing", "synthesising"),
    ("catalyze", "catalyse"),
    ("catalyzed", "catalysed"),
    ("catalyzing", "catalysing"),
    ("utilize", "utilise"),
    ("utilized", "utilised"),
    ("utilizing", "utilising"),
    ("utilization", "utilisation"),
    ("summarize", "summarise"),
    ("summarized", "summarised"),
    ("normalize", "normalise"),
    ("normalized", "normalised"),
    ("minimize", "minimise"),
    ("minimized", "minimised"),
    ("maximize", "maximise"),
    ("maximized", "maximised"),
    ("modeling", "modelling"),
    ("modeled", "modelled"),
    ("labeling", "labelling"),
    ("labeled", "labelled"),
    ("behavior", "behaviour"),
    ("behaviors", "behaviours"),
    ("color", "colour"),
    ("colors", "colours"),
    ("favor", "favour"),
    ("favorable", "favourable"),
    ("vapor", "vapour"),
    ("center", "centre"),
    ("centered", "centred"),
    ("fiber", "fibre"),
    ("fibers", "fibres"),
    ("gray", "grey"),
    ("sulfur", "sulphur"),
    ("aluminum", "aluminium"),
    ("aging", "ageing"),
    ("analog", "analogue"),
    ("catalog", "catalogue"),
]

ABBREVIATIONS_RE = re.compile(
    r"(?:^|[\s(\[;])("
    r"Fig|Figs|Tab|Tabs|Eq|Eqs|Ref|Refs|Sec|Secs|Ch|App|Supp|Suppl|"
    r"Dr|Prof|Mr|Mrs|Ms|St|Jr|Sr|No|Vol|Nos|Pp|pp|p|vs|cf|ca|approx|est|"
    r"e\.g|i\.e|etc|al|wt|at|mol|max|min|inc|ltd|dept|univ|"
    r"Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec|[A-Z]"
    r")\.$"
)

EPISTEMIC_TIER_LABELS = {
    0: "neutral",
    1: "speculative",
    2: "tentative",
    3: "moderate",
    4: "strong",
    5: "absolute",
}

EPISTEMIC_PATTERNS: Dict[int, List[Tuple[str, re.Pattern[str]]]] = {
    1: [
        ("might", re.compile(r"\bmight\b", re.I)),
        ("could potentially", re.compile(r"\bcould\s+potentially\b", re.I)),
        ("may possibly", re.compile(r"\bmay\s+possibly\b", re.I)),
        ("possibly", re.compile(r"\bpossibly\b", re.I)),
        ("plausibly", re.compile(r"\bplausibl(?:e|y)\b", re.I)),
        ("speculate", re.compile(r"\bspeculat(?:e|es|ed|ing|ion)\b", re.I)),
        ("hypothesize", re.compile(r"\bhypothesiz(?:e|es|ed|ing)\b", re.I)),
        ("tentatively", re.compile(r"\btentative(?:ly)?\b", re.I)),
        ("raises the possibility", re.compile(r"\brais(?:e|es|ed|ing)\s+the\s+possibility\b", re.I)),
        ("conceivably", re.compile(r"\bconceivabl(?:e|y)\b", re.I)),
        ("或许/推测(ZH)", re.compile(r"可能暗示|或许|初步推测|推测|猜测|存在.{0,8}可能性")),
    ],
    2: [
        ("may", re.compile(r"\bmay\b", re.I)),
        ("could", re.compile(r"\bcould\b", re.I)),
        ("appear to", re.compile(r"\bappear(?:s|ed)?\s+to\b", re.I)),
        ("seem to", re.compile(r"\bseem(?:s|ed)?\s+to\b", re.I)),
        ("suggest", re.compile(r"\bsuggest(?:s|ed|ing)?\b", re.I)),
        ("tend to", re.compile(r"\btend(?:s|ed)?\s+to\b", re.I)),
        ("likely", re.compile(r"\blikely\b", re.I)),
        ("probably", re.compile(r"\bprobably\b", re.I)),
        ("potentially", re.compile(r"\bpotentially\b", re.I)),
        ("consistent with", re.compile(r"\bconsistent\s+with\b", re.I)),
        ("point toward", re.compile(r"\bpoint(?:s|ed)?\s+toward\b", re.I)),
        ("preliminarily", re.compile(r"\bpreliminarily\b", re.I)),
        ("presumably", re.compile(r"\bpresumably\b", re.I)),
        ("可能/提示(ZH)", re.compile(r"可能|似乎|倾向于|提示|初步表明|在一定程度上|与.{0,8}相符")),
    ],
    3: [
        ("indicate", re.compile(r"\bindicat(?:e|es|ed|ing)\b", re.I)),
        ("imply", re.compile(r"\bimpl(?:y|ies|ied|ying)\b", re.I)),
        ("support", re.compile(r"\bsupport(?:s|ed|ing)?\s+(?:the|this|that|a)\b", re.I)),
        ("provide evidence", re.compile(r"\bprovide(?:s|d)?\s+evidence\b", re.I)),
        ("reflect", re.compile(r"\breflect(?:s|ed|ing)?\b", re.I)),
        ("point to", re.compile(r"\bpoint(?:s|ed)?\s+to\b", re.I)),
        ("compatible with", re.compile(r"\bcompatible\s+with\b", re.I)),
        ("表明/显示(ZH)", re.compile(r"表明|显示|反映|支持了|提供了.{0,6}证据")),
    ],
    4: [
        ("demonstrate", re.compile(r"\bdemonstrat(?:e|es|ed|ing)\b", re.I)),
        ("establish", re.compile(r"\bestablish(?:es|ed|ing)?\s+(?:that|the|a)\b", re.I)),
        ("confirm", re.compile(r"\bconfirm(?:s|ed|ing)?\b", re.I)),
        ("verify", re.compile(r"\bverif(?:y|ies|ied|ying)\b", re.I)),
        ("reveal", re.compile(r"\breveal(?:s|ed|ing)?\b", re.I)),
        ("validate", re.compile(r"\bvalidat(?:e|es|ed|ing)\b", re.I)),
        ("clearly show", re.compile(r"\bclearly\s+show(?:s|ed|n)?\b", re.I)),
        ("show that", re.compile(r"\bshow(?:s|ed|n)?\s+that\b", re.I)),
        ("证实/验证(ZH)", re.compile(r"证实|验证|确证|明确显示|充分表明|揭示了")),
    ],
    5: [
        ("prove", re.compile(r"\bprov(?:e|es|ed|en|ing)\b", re.I)),
        ("conclusively", re.compile(r"\bconclusively\b", re.I)),
        ("definitively", re.compile(r"\bdefinitively\b", re.I)),
        ("undoubtedly", re.compile(r"\bundoubtedly\b", re.I)),
        ("unquestionably", re.compile(r"\bunquestionably\b", re.I)),
        ("beyond doubt", re.compile(r"\bbeyond\s+(?:any\s+)?doubt\b", re.I)),
        ("guarantee", re.compile(r"\bguarantee(?:s|d|ing)?\b", re.I)),
        ("certainly", re.compile(r"\bcertainly\b", re.I)),
        ("obviously", re.compile(r"\bobviously\b", re.I)),
        ("always", re.compile(r"\balways\b", re.I)),
        ("never fails", re.compile(r"\bnever\s+fails?\b", re.I)),
        ("绝对/确凿(ZH)", re.compile(r"绝对证明|确凿无疑|毫无疑问|完全证明|彻底证实|显而易见|必然")),
    ],
}

CORRELATION_PATTERNS: List[Tuple[str, re.Pattern[str]]] = [
    ("associated with", re.compile(r"\bassociated\s+with\b", re.I)),
    ("correlated with", re.compile(r"\bcorrelat(?:ed|es|ing)?\s+with\b", re.I)),
    ("correlation", re.compile(r"\bcorrelation\s+(?:between|with)\b", re.I)),
    ("linked to", re.compile(r"\blinked\s+to\b", re.I)),
    ("related to", re.compile(r"\b(?:positively|negatively|inversely|closely|strongly|weakly)\s+related\s+to\b", re.I)),
    ("co-occurs with", re.compile(r"\bco-?occur(?:s|red|ring)?\s+with\b", re.I)),
    ("accompanied by", re.compile(r"\baccompanied\s+by\b", re.I)),
    ("tracks with", re.compile(r"\btracks?\s+with\b", re.I)),
    ("相关(ZH)", re.compile(r"正相关|负相关|显著相关|相关联|与.{0,18}相关|伴随")),
]

CAUSATION_PATTERNS: List[Tuple[str, re.Pattern[str]]] = [
    ("causes", re.compile(r"\bcaus(?:e|es|ed|ing)\b", re.I)),
    ("drives", re.compile(r"\bdriv(?:e|es|en|ing)\b", re.I)),
    ("leads to", re.compile(r"\b(?:lead(?:s|ing)?|led)\s+to\b", re.I)),
    ("induces", re.compile(r"\binduc(?:e|es|ed|ing)\b", re.I)),
    ("triggers", re.compile(r"\btrigger(?:s|ed|ing)?\b", re.I)),
    ("results in", re.compile(r"\bresult(?:s|ed|ing)?\s+in\b", re.I)),
    ("determines", re.compile(r"\bdetermin(?:e|es|ed|ing)\b", re.I)),
    ("provokes", re.compile(r"\bprovok(?:e|es|ed|ing)\b", re.I)),
    ("gives rise to", re.compile(r"\bg(?:ive|ives|ave|iving)\s+rise\s+to\b", re.I)),
    ("directly governs", re.compile(r"\bdirectly\s+govern(?:s|ed|ing)?\b", re.I)),
    ("导致/引起(ZH)", re.compile(r"导致|引起|诱发|驱动|造成|直接决定|引发|促使")),
]

NEGATION_PATTERNS: List[Tuple[str, re.Pattern[str]]] = [
    ("NULL_SIG", re.compile(r"\b(?:did|does|do|was|were)\s+not\s+(?:statistically\s+)?significantly\b|\bnot\s+statistically\s+significant\b|\bno\s+(?:statistically\s+)?significant\b|\bfailed\s+to\s+significantly\b", re.I)),
    ("NEG_WORD", re.compile(r"\b(?:not|no|never|neither|nor|without|cannot|can't|don't|doesn't|didn't|won't|unable|failed\s+to|lack\s+of|absence\s+of|absent|none)\b", re.I)),
    ("NULL_SIG_ZH", re.compile(r"没有显著|未显著|不显著|无显著差异|无统计学意义")),
    ("NEG_ZH", re.compile(r"并非|未能|未见|没有|并未|不具有|不能|不可|无法|缺乏|缺失|无(?=[明显显著明显变化法需])|(?<![从且而])不(?=[同能可易受会存在呈])")),
]

SCOPE_FAMILIES: List[Tuple[str, re.Pattern[str]]] = [
    ("RESTRICT_ONLY", re.compile(r"\b(?:only|solely|exclusively|merely)\b|仅在|仅当|仅仅|只(?:在|有|当|对|适用于)|唯有", re.I)),
    ("COND_UNLESS", re.compile(r"\bunless\b|除非", re.I)),
    ("COND_EXCEPT", re.compile(r"\bexcept(?:\s+for|\s+when|\s+under)?\b|\bexcluding\b|除了|除.{0,8}外", re.I)),
    ("COND_PROVIDED", re.compile(r"\bprovided\s+that\b|\bsubject\s+to\b|\bcontingent\s+(?:on|upon)\b|前提是|在.{0,12}条件下", re.I)),
    ("BOUND_MIN", re.compile(r"\bat\s+least\b|\bno\s+less\s+than\b|至少|不少于", re.I)),
    ("BOUND_MAX", re.compile(r"\bat\s+most\b|\bno\s+more\s+than\b|\bup\s+to\b|至多|不超过", re.I)),
]

UNIT_CORE = (
    r"mW\s*(?:cm\s*\^?\s*-?2|/\s*cm\s*\^?\s*2|·\s*cm\s*[⁻-]?[²2])|"
    r"W\s*(?:m\s*\^?\s*-?2|/\s*m\s*\^?\s*2)|"
    r"mA\s*(?:cm\s*\^?\s*-?2|/\s*cm\s*\^?\s*2)|"
    r"mg\s*(?:L\s*\^?\s*-?1|/\s*L|mL\s*\^?\s*-?1|/\s*mL|kg\s*\^?\s*-?1|/\s*kg)|"
    r"μg\s*(?:mL\s*\^?\s*-?1|/\s*mL|L\s*\^?\s*-?1|/\s*L)|"
    r"ug\s*(?:mL\s*\^?\s*-?1|/\s*mL|L\s*\^?\s*-?1|/\s*L)|"
    r"mol\s*(?:L\s*\^?\s*-?1|/\s*L|kg\s*\^?\s*-?1|/\s*kg)|"
    r"mmol\s*(?:g\s*\^?\s*-?1|/\s*g|L\s*\^?\s*-?1|/\s*L)|"
    r"kJ\s*(?:mol\s*\^?\s*-?1|/\s*mol)|"
    r"m\s*(?:s\s*\^?\s*-?1|/\s*s)|"
    r"cm\s*\^?\s*-?1|cm\s*\^?\s*-?2|cm\s*\^?\s*-?3|"
    r"wt\.?\s*%|at\.?\s*%|vol\.?\s*%|"
    r"°C|℃|GPa|MPa|kPa|Pa|meV|keV|MeV|eV|kV|mV|mA|μA|uA|"
    r"nm|μm|µm|um|mm|cm|km|mL|μL|µL|uL|mg|μg|µg|ug|kg|"
    r"mmol|mol|mM|μM|uM|GHz|MHz|kHz|Hz|ms|μs|ns|ps|fs|"
    r"min|hr|hrs|ppm|ppb|rpm|kW|mW|kJ|kcal|Oe"
)

UNIT_WITH_NUMBER_RE = re.compile(
    r"(?:(?:\d+(?:\.\d+)?)\s*(?:±|\+/-|\\pm)\s*(?:\d+(?:\.\d+)?)|\d+(?:\.\d+)?)\s*(" + UNIT_CORE + r")(?![A-Za-z])"
)

MATH_SPAN_RE = re.compile(
    r"(\$\$[\s\S]+?\$\$|\\\[[\s\S]+?\\\]|\\\([\s\S]+?\\\)|(?<!\\)\$(?!\s)([^\n$]+?)(?<!\s)(?<!\\)\$)"
)

LATEX_CITE_RE = re.compile(
    r"\\(?:cite|citep|citet|citealp|citealt|citeauthor|citeyear|autocite|parencite|textcite|footcite)\*?(?:\[[^\]]*\])*\{([^}]+)\}"
)

LATEX_REF_RE = re.compile(
    r"\\(?:ref|eqref|autoref|cref|Cref|pageref|nameref)\{([^}]+)\}"
)

PROSE_CROSSREF_RE = re.compile(
    r"\b(Figures?|Figs?\.|Tables?|Tabs?\.|Equations?|Eqs?\.|Schemes?|Algorithms?|Sections?|Secs?\.|Appendix|Appendices)\s*"
    r"\(?\s*([A-Za-z]?\d+(?:\.\d+)*[a-zA-Z]?(?:\s*[-–—]\s*[A-Za-z]?\d+[a-zA-Z]?)?)\s*\)?",
    re.I,
)

ZH_CROSSREF_RE = re.compile(
    r"(图|表|公式|式|附录|第\s*\d+\s*节)\s*[（(]?\s*([A-Za-z]?\d+(?:\.\d+)*[a-zA-Z]?)\s*[）)]?"
)

NUMERIC_CITE_RE = re.compile(
    r"(?<!\w)\[\s*(\d{1,3}(?:\s*[-–—]\s*\d{1,3})?(?:\s*[,;]\s*\d{1,3}(?:\s*[-–—]\s*\d{1,3})?)*)\s*\]"
)

AUTHOR_YEAR_CITE_RE = re.compile(
    r"\(([^()]*?\b(?:19|20)\d{2}[a-z]?(?:\s*;\s*[^()]*?\b(?:19|20)\d{2}[a-z]?)*)\)"
)

P_VALUE_RE = re.compile(
    r"\b[pP]\s*([=<>≤≥]|<=|>=)\s*(0?\.\d+(?:[eE][+-]?\d+)?|\d+(?:\.\d+)?\s*[×xX*]\s*10\s*\^?\s*[{-]?\d+\}?)"
)

UNCERTAINTY_RE = re.compile(
    r"(\d+(?:\.\d+)?)\s*(?:±|\+/-|\\pm)\s*(\d+(?:\.\d+)?)"
)

PERCENT_RE = re.compile(r"(\d+(?:\.\d+)?)\s*%")

ACRONYM_DEF_RE = re.compile(
    r"([A-Za-z][A-Za-z0-9\-/]*(?:\s+[A-Za-z0-9\-/]+){0,8})\s*\(([A-Z][A-Z0-9\-]{1,10})\)"
)

ACRONYM_LEAD_STOPWORDS = {
    "a", "an", "the", "this", "that", "these", "those", "our", "their", "its",
    "in", "on", "of", "for", "by", "with", "via", "using", "from", "to", "at",
    "as", "and", "or", "is", "are", "was", "were", "be", "been", "being",
    "novel", "new", "called", "termed", "named", "denoted", "abbreviated",
    "we", "they", "synthesized", "prepared", "developed", "proposed", "employed",
    "reported", "measured", "observed", "investigated", "evaluated", "studied",
}


def _refine_acronym_expansion(candidate: str, acr: str) -> str:
    """Trim leading clause words before (ACR) so expansion aligns cleanly to acronym initials."""
    tokens = candidate.strip().split()
    if not tokens:
        return candidate.strip()

    acr_letters = [ch.lower() for ch in acr if ch.isalpha()]
    # Build sub-word initials (hyphenated words contribute each sub-part, e.g. metal-organic -> m, o)
    if acr_letters:
        best_start: Optional[int] = None
        for start in range(len(tokens)):
            if tokens[start].lower() in ACRONYM_LEAD_STOPWORDS:
                continue
            sub_parts: List[str] = []
            for tok in tokens[start:]:
                for part in re.split(r"[\-/]", tok):
                    if part:
                        sub_parts.append(part.lower())
            # Check if first letter of first sub-part matches first letter of acronym
            if not sub_parts or sub_parts[0][0] != acr_letters[0]:
                continue
            # Check subsequence match of acronym letters across sub_part initials
            idx = 0
            for sp in sub_parts:
                if idx < len(acr_letters) and sp[0] == acr_letters[idx]:
                    idx += 1
            if idx == len(acr_letters):
                best_start = start
        if best_start is not None:
            return " ".join(tokens[best_start:]).strip()

    # Fallback: strip leading stopwords and keep last min(len, max(2, len(acr_letters)+1)) tokens
    while len(tokens) > 1 and tokens[0].lower() in ACRONYM_LEAD_STOPWORDS:
        tokens.pop(0)
    max_len = max(2, len(acr_letters) + 1)
    if len(tokens) > max_len:
        tokens = tokens[-max_len:]
    return " ".join(tokens).strip()

ZH_ACRONYM_DEF_RE = re.compile(
    r"([\u4e00-\u9fff]{2,14})\s*[（(]\s*(?:([A-Za-z][A-Za-z0-9\-\s]{3,60}?)\s*[,，]\s*)?([A-Z][A-Z0-9\-]{1,10})\s*[）)]"
)

ACRONYM_USE_RE = re.compile(r"\b([A-Z]{2,}[A-Z0-9\-]{0,8})\b")

COMMON_NON_ACRONYMS = {
    "II", "III", "IV", "VI", "VII", "VIII", "IX", "XI", "XII",
    "US", "UK", "EU", "UN", "CI", "SD", "SE", "IQR", "ANOVA", "PH",
    "URL", "DOI", "PDF", "CSV", "JSON", "XML", "HTML", "DOCX", "UTF",
    "ASCII", "HTTP", "HTTPS", "FIG", "TAB", "EQ", "REF", "SEC",
    "AM", "PM", "AD", "BC", "ID", "VS", "OK", "NA", "ND", "NS",
    "CO", "NO", "SO", "OH", "CH", "NH", "ZN", "CU", "FE", "AL", "SI", "TI",
}


def load_style_profiles() -> Dict[str, Any]:
    return read_json(REFERENCES_DIR / "style_profiles.json")


def read_text_with_meta(path: Path) -> Tuple[str, str, List[Dict[str, Any]]]:
    """Read a text file resiliently, recording encoding fallback or mojibake anomalies."""
    raw = path.read_bytes()
    anomalies: List[Dict[str, Any]] = []
    encodings = ["utf-8", "utf-8-sig", "gb18030", "gbk", "big5", "latin-1"]
    chosen = "utf-8"
    text = ""

    for enc in encodings:
        try:
            text = raw.decode(enc)
            chosen = enc
            break
        except UnicodeDecodeError:
            continue
    else:
        text = raw.decode("utf-8", errors="replace")
        chosen = "utf-8-replace"
        anomalies.append(
            {
                "type": "encoding_decode_loss",
                "file": str(path),
                "detail": "File could not be cleanly decoded; UTF-8 replacement characters inserted.",
            }
        )

    if chosen not in ("utf-8", "utf-8-sig"):
        anomalies.append(
            {
                "type": "encoding_fallback",
                "file": str(path),
                "encoding": chosen,
                "detail": f"Decoded using fallback encoding '{chosen}' instead of UTF-8.",
            }
        )

    if "\ufffd" in text:
        anomalies.append(
            {
                "type": "replacement_char_detected",
                "file": str(path),
                "count": text.count("\ufffd"),
                "detail": "Unicode replacement character (U+FFFD) present; potential garbled characters require author verification.",
            }
        )

    # Heuristic mojibake detector (e.g. UTF-8 bytes previously misread as Latin-1)
    mojibake_hits = re.findall(r"(?:Ã[\x80-\xbf]|â€[™“”–—]|ï»¿|æ\x9c|ç\x9a)", text)
    if len(mojibake_hits) >= 2:
        anomalies.append(
            {
                "type": "suspected_mojibake",
                "file": str(path),
                "count": len(mojibake_hits),
                "detail": "Suspected mojibake byte sequences detected; inspect original encoding before accepting edits.",
            }
        )

    return text, chosen, anomalies


def write_text_atomic(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".tmp_", suffix=".txt", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(content)
        os.replace(tmp_name, path)
    except Exception:
        if os.path.exists(tmp_name):
            try:
                os.remove(tmp_name)
            except OSError:
                pass
        raise


def read_json(path: Path) -> Any:
    text, _, _ = read_text_with_meta(path)
    return json.loads(text)


def write_json_atomic(path: Path, data: Any) -> None:
    write_text_atomic(path, json.dumps(data, ensure_ascii=False, indent=2) + "\n")


def probe_environment() -> Dict[str, Any]:
    """Probe runtime dependencies without failing on optional packages."""
    def _has_mod(name: str) -> bool:
        try:
            __import__(name)
            return True
        except Exception:
            return False

    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    return {
        "python_version": sys.version.split()[0],
        "platform": sys.platform,
        "has_python_docx": _has_mod("docx"),
        "has_pymupdf": _has_mod("pymupdf") or _has_mod("fitz"),
        "has_pypdf": _has_mod("pypdf"),
        "has_soffice": bool(soffice),
        "soffice_path": soffice,
        "has_xelatex": bool(shutil.which("xelatex")),
        "has_pdflatex": bool(shutil.which("pdflatex")),
        "has_pdftoppm": bool(shutil.which("pdftoppm")),
    }


def analyze_language_profile(text: str) -> Dict[str, Any]:
    en_words = len(re.findall(r"[A-Za-z]{2,}", text))
    han_chars = len(re.findall(r"[\u4e00-\u9fff]", text))
    kana_chars = len(re.findall(r"[\u3040-\u30ff]", text))
    total_units = max(1, en_words + han_chars + kana_chars)
    en_ratio = round(en_words / total_units, 3)
    han_ratio = round(han_chars / total_units, 3)
    kana_ratio = round(kana_chars / total_units, 3)

    if kana_chars >= 2 and (han_chars >= 5 or en_words >= 5):
        primary = "mixed_cjk_en_ja"
    elif han_chars >= 20 and en_words >= 20 and han_ratio >= 0.15 and en_ratio >= 0.15:
        primary = "bilingual_zh_en"
    elif han_ratio >= 0.45:
        primary = "zh"
    else:
        primary = "en"

    return {
        "primary_language": primary,
        "en_word_count": en_words,
        "han_char_count": han_chars,
        "kana_char_count": kana_chars,
        "en_ratio": en_ratio,
        "han_ratio": han_ratio,
        "kana_ratio": kana_ratio,
    }


def detect_spelling_variants(text: str) -> Dict[str, List[str]]:
    us_hits: List[str] = []
    uk_hits: List[str] = []
    for us, uk in US_UK_SPELLING_PAIRS:
        if re.search(rf"\b{re.escape(us)}\b", text, re.I):
            us_hits.append(us)
        if re.search(rf"\b{re.escape(uk)}\b", text, re.I):
            uk_hits.append(uk)
    return {"US": sorted(set(us_hits)), "UK": sorted(set(uk_hits))}


def _mask_protected_spans(text: str) -> Tuple[str, List[Tuple[str, str]]]:
    """Temporarily replace math, URLs, and LaTeX brace commands with equal-length placeholders."""
    spans: List[Tuple[str, str]] = []
    pattern = re.compile(
        r"\$\$[\s\S]+?\$\$|\\\[[\s\S]+?\\\]|\\\([\s\S]+?\\\)|"
        r"(?<!\\)\$(?!\s)[^\n$]+?(?<!\s)(?<!\\)\$|"
        r"https?://[^\s)\]}]+|"
        r"\\(?:cite|citep|citet|ref|eqref|autoref|cref|url|href|label)\*?(?:\[[^\]]*\])*\{[^}]+\}"
    )

    def _repl(match: re.Match[str]) -> str:
        raw = match.group(0)
        token = f"__MSK{len(spans):04d}__"
        # Keep non-punctuation placeholder so sentence splitter ignores inner dots
        spans.append((token, raw))
        return token

    masked = pattern.sub(_repl, text)
    return masked, spans


def _unmask_spans(text: str, spans: Sequence[Tuple[str, str]]) -> str:
    out = text
    for token, raw in spans:
        out = out.replace(token, raw)
    return out


def split_academic_sentences(text: str) -> List[Dict[str, str]]:
    """Split an academic paragraph into sentences while preserving exact whitespace & abbreviations.

    Guarantee: ''.join(item['text'] + item['trailing_ws'] for item in result) == text
    """
    if not text:
        return []

    masked, spans = _mask_protected_spans(text)
    sentences: List[Dict[str, str]] = []
    n = len(masked)
    start = 0
    i = 0

    while i < n:
        ch = masked[i]
        is_split = False
        ws_start = i + 1
        ws_end = i + 1

        # CJK sentence terminators
        if ch in "。！？":
            j = i + 1
            while j < n and masked[j] in "”’」』）)】\"')]}":
                j += 1
            ws_start = j
            k = j
            while k < n and masked[k] in " \t":
                k += 1
            ws_end = k
            if k < n:
                is_split = True

        # ASCII sentence terminators
        elif ch in ".!?":
            # Avoid splitting decimals like 3.14 or versions like v2.1
            prev_ch = masked[i - 1] if i > 0 else ""
            next_ch = masked[i + 1] if i + 1 < n else ""
            if ch == "." and prev_ch.isdigit() and next_ch.isdigit():
                i += 1
                continue
            # Avoid splitting ellipsis ...
            if ch == "." and (next_ch == "." or prev_ch == "."):
                i += 1
                continue

            # Check abbreviations before '.'
            segment_so_far = masked[start : i + 1]
            if ch == "." and ABBREVIATIONS_RE.search(segment_so_far):
                i += 1
                continue

            j = i + 1
            while j < n and masked[j] in "\"')]}”’":
                j += 1
            # Also include immediately attached numeric citations like [1, 2] or masked tokens if period precedes them?
            # Standard academic punctuation has period AFTER [1, 2], so j stops cleanly.
            ws_start = j
            k = j
            while k < n and masked[k] in " \t\n":
                k += 1
            ws_end = k

            if k > j and k < n:
                nxt = masked[k]
                # Require plausible sentence start (capital letter, digit, CJK, opening quote/paren/bracket, LaTeX/mask)
                if (
                    nxt.isupper()
                    or nxt.isdigit()
                    or ("\u4e00" <= nxt <= "\u9fff")
                    or ("\u3040" <= nxt <= "\u30ff")
                    or nxt in "\"'([{\\_$“‘（【"
                ):
                    is_split = True

        if is_split:
            sent_masked = masked[start:ws_start]
            ws_masked = masked[ws_start:ws_end]
            sent_text = _unmask_spans(sent_masked, spans)
            trailing_ws = _unmask_spans(ws_masked, spans)
            if sent_text.strip():
                sentences.append({"text": sent_text, "trailing_ws": trailing_ws})
            elif sentences:
                sentences[-1]["trailing_ws"] += sent_text + trailing_ws
            start = ws_end
            i = ws_end
        else:
            i += 1

    tail_masked = masked[start:]
    if tail_masked:
        tail_text = _unmask_spans(tail_masked, spans)
        # Split trailing whitespace cleanly
        m_tail = re.match(r"^([\s\S]*?)([ \t\r\n]*)$", tail_text)
        body = m_tail.group(1) if m_tail else tail_text
        tws = m_tail.group(2) if m_tail else ""
        if body.strip():
            sentences.append({"text": body, "trailing_ws": tws})
        elif sentences:
            sentences[-1]["trailing_ws"] += tail_text
        else:
            sentences.append({"text": tail_text, "trailing_ws": ""})

    return sentences


def _normalize_unit(unit: str) -> str:
    u = unit.strip()
    u = u.replace("℃", "°C").replace("µ", "μ").replace("·", " ")
    u = u.replace("⁻²", "^-2").replace("⁻¹", "^-1").replace("⁻³", "^-3")
    u = re.sub(r"/\s*cm\s*\^?\s*2", " cm^-2", u)
    u = re.sub(r"/\s*m\s*\^?\s*2", " m^-2", u)
    u = re.sub(r"/\s*L\b", " L^-1", u)
    u = re.sub(r"/\s*mL\b", " mL^-1", u)
    u = re.sub(r"/\s*kg\b", " kg^-1", u)
    u = re.sub(r"/\s*mol\b", " mol^-1", u)
    u = re.sub(r"/\s*g\b", " g^-1", u)
    u = re.sub(r"/\s*s\b", " s^-1", u)
    u = re.sub(r"\s+", " ", u).strip()
    return u


def _normalize_crossref_kind(label: str) -> str:
    low = label.lower().rstrip(".")
    if low in ("fig", "figs", "figure", "figures", "图"):
        return "fig"
    if low in ("tab", "tabs", "table", "tables", "表"):
        return "tab"
    if low in ("eq", "eqs", "equation", "equations", "式", "公式"):
        return "eq"
    if low in ("sec", "secs", "section", "sections") or low.startswith("第"):
        return "sec"
    if low.startswith("scheme"):
        return "scheme"
    if low.startswith("algorithm"):
        return "alg"
    if low.startswith("app") or low == "附录":
        return "app"
    return low


def _normalize_number_token(tok: str) -> str:
    s = tok.strip().replace(",", "")
    if re.fullmatch(r"-?\d+\.\d+", s):
        return s
    return s


def count_unescaped_braces(text: str) -> Dict[str, int]:
    opens = len(re.findall(r"(?<!\\)\{", text))
    closes = len(re.findall(r"(?<!\\)\}", text))
    return {"open": opens, "close": closes, "balance": opens - closes}


def extract_invariants(text: str) -> Dict[str, Any]:
    """Extract all protected scientific invariants from a sentence."""
    math_spans = [m.group(0).strip() for m in MATH_SPAN_RE.finditer(text)]
    text_no_math = MATH_SPAN_RE.sub(" ", text)

    # LaTeX citations
    latex_cite_keys: List[str] = []
    for m in LATEX_CITE_RE.finditer(text_no_math):
        for key in m.group(1).split(","):
            k = key.strip()
            if k:
                latex_cite_keys.append(k)

    # LaTeX refs
    latex_refs = [m.group(1).strip() for m in LATEX_REF_RE.finditer(text_no_math)]

    # Remove LaTeX cite/ref payloads before scanning prose numbers/citations
    text_clean = LATEX_CITE_RE.sub(" ", text_no_math)
    text_clean = LATEX_REF_RE.sub(" ", text_clean)

    # Numeric bracket citations e.g. [1, 2], [3-5]
    numeric_citations: List[str] = []
    for m in NUMERIC_CITE_RE.finditer(text_clean):
        raw_inner = m.group(1)
        # Expand individual indices/ranges in canonical form
        parts = [re.sub(r"\s+", "", p).replace("–", "-").replace("—", "-") for p in re.split(r"[,;]", raw_inner) if p.strip()]
        numeric_citations.extend(parts)

    # Author-year citations
    author_year_citations: List[str] = []
    for m in AUTHOR_YEAR_CITE_RE.finditer(text_clean):
        inner = m.group(1)
        # Filter out pure non-citation parentheticals like "(in 2020)" unless capitalized surname present
        if re.search(r"[A-Z][a-z]+", inner):
            for part in inner.split(";"):
                p = re.sub(r"\s+", " ", part.strip())
                if re.search(r"\b(?:19|20)\d{2}[a-z]?\b", p):
                    author_year_citations.append(p)

    # Cross-references (EN + ZH)
    cross_refs: List[str] = []
    for m in PROSE_CROSSREF_RE.finditer(text_clean):
        kind = _normalize_crossref_kind(m.group(1))
        ident = re.sub(r"\s+", "", m.group(2)).lower().replace("–", "-").replace("—", "-")
        cross_refs.append(f"{kind}:{ident}")
    for m in ZH_CROSSREF_RE.finditer(text_clean):
        kind = _normalize_crossref_kind(m.group(1))
        ident = re.sub(r"\s+", "", m.group(2)).lower()
        cross_refs.append(f"{kind}:{ident}")

    # p-values
    p_values: List[str] = []
    for m in P_VALUE_RE.finditer(text_clean):
        op = m.group(1).replace("<=", "≤").replace(">=", "≥")
        val = re.sub(r"\s+", "", m.group(2)).lower()
        p_values.append(f"p{op}{val}")

    # Uncertainties (24.5 ± 0.8)
    uncertainties: List[str] = []
    for m in UNCERTAINTY_RE.finditer(text_clean):
        uncertainties.append(f"{m.group(1)}±{m.group(2)}")

    # Percentages
    percentages = [m.group(1) + "%" for m in PERCENT_RE.finditer(text_clean)]

    # Units adjacent to numeric measurements
    units = [_normalize_unit(m.group(1)) for m in UNIT_WITH_NUMBER_RE.finditer(text_clean)]

    # Strip bracketed numeric citations before extracting quantitative numbers so [1, 2] isn't double-counted
    text_for_nums = NUMERIC_CITE_RE.sub(" ", text_clean)
    # Capture signed negative measurements (e.g. -15.2 mV, −42.3 kJ, ^-2) without mis-tagging range hyphens (10-20)
    raw_nums = re.findall(
        r"(?:(?<=^)|(?<=[\s(\[=<>≤≥,:;^]))[-−](?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?:[eE][+-]?\d+)?(?![A-Za-z_])|"
        r"(?<![A-Za-z_])(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?:[eE][+-]?\d+)?(?![A-Za-z_])",
        text_for_nums,
    )
    numbers = [_normalize_number_token(x.replace("−", "-")) for x in raw_nums]

    # Critical LaTeX macros (command names)
    latex_commands = re.findall(r"\\([a-zA-Z]+\*?)", text)
    critical_macros = [
        cmd
        for cmd in latex_commands
        if cmd in {"cite", "citep", "citet", "ref", "eqref", "autoref", "cref", "label", "begin", "end", "footnote"}
    ]

    return {
        "math_spans": sorted(math_spans),
        "latex_cite_keys": sorted(latex_cite_keys),
        "latex_refs": sorted(latex_refs),
        "numeric_citations": sorted(numeric_citations),
        "author_year_citations": sorted(author_year_citations),
        "cross_refs": sorted(cross_refs),
        "p_values": sorted(p_values),
        "uncertainties": sorted(uncertainties),
        "percentages": sorted(percentages),
        "units": sorted(units),
        "numbers": sorted(numbers),
        "brace_balance": count_unescaped_braces(text),
        "critical_latex_macros": sorted(critical_macros),
    }


def classify_epistemic_strength(text: str) -> Dict[str, Any]:
    """Classify a sentence on the 5-tier epistemic/hedging scale with modal damping."""
    matched_by_tier: Dict[int, List[str]] = {}
    for tier, patterns in EPISTEMIC_PATTERNS.items():
        hits: List[str] = []
        for label, rx in patterns:
            if rx.search(text):
                hits.append(label)
        if hits:
            matched_by_tier[tier] = hits

    if not matched_by_tier:
        return {
            "tier": 0,
            "label": EPISTEMIC_TIER_LABELS[0],
            "markers": [],
            "modal_damped": False,
        }

    # Modal hedges dampen lexical claim verbs (e.g., 'may indicate' -> tier 2, 'might confirm' -> tier 1)
    has_speculative_hedge = bool(
        re.search(r"\b(?:might|possibly|tentatively|could potentially|may possibly)\b|或许|推测|猜测", text, re.I)
    )
    has_tentative_hedge = bool(
        re.search(r"\b(?:may|could|likely|probably|potentially|appear(?:s|ed)? to|seem(?:s|ed)? to)\b|可能|似乎|倾向于|在一定程度上", text, re.I)
    )

    max_tier = max(matched_by_tier.keys())
    effective_tier = max_tier
    modal_damped = False

    # Do not let modal damping erase explicit tier-5 absolute boosters ('conclusively proves', 'undoubtedly')
    if 5 not in matched_by_tier:
        if has_speculative_hedge and effective_tier > 1:
            effective_tier = 1
            modal_damped = True
        elif has_tentative_hedge and effective_tier > 2:
            effective_tier = 2
            modal_damped = True

    all_markers = [f"T{t}:{m}" for t in sorted(matched_by_tier) for m in matched_by_tier[t]]
    return {
        "tier": effective_tier,
        "label": EPISTEMIC_TIER_LABELS[effective_tier],
        "markers": all_markers,
        "modal_damped": modal_damped,
    }


def classify_causality(text: str) -> Dict[str, Any]:
    corr_hits = [label for label, rx in CORRELATION_PATTERNS if rx.search(text)]
    caus_hits = [label for label, rx in CAUSATION_PATTERNS if rx.search(text)]
    if corr_hits and caus_hits:
        cls = "mixed"
    elif corr_hits:
        cls = "correlation"
    elif caus_hits:
        cls = "causation"
    else:
        cls = "none"
    return {
        "class": cls,
        "correlation_markers": corr_hits,
        "causation_markers": caus_hits,
    }


def extract_negation_scope(text: str) -> Dict[str, Any]:
    neg_tags: List[str] = []
    neg_tokens: List[str] = []
    for tag, rx in NEGATION_PATTERNS:
        matches = rx.findall(text)
        if matches:
            neg_tags.append(tag)
            neg_tokens.extend(m if isinstance(m, str) else " ".join(m) for m in matches)

    scope_families: List[str] = []
    scope_tokens: List[str] = []
    for fam, rx in SCOPE_FAMILIES:
        matches = rx.findall(text)
        if matches:
            scope_families.append(fam)
            scope_tokens.extend(m if isinstance(m, str) else " ".join(m) for m in matches)

    has_null_sig = ("NULL_SIG" in neg_tags) or ("NULL_SIG_ZH" in neg_tags)
    return {
        "has_negation": bool(neg_tokens),
        "has_null_significance": has_null_sig,
        "negation_count": len(neg_tokens),
        "negation_tokens": sorted(set(t.lower() for t in neg_tokens)),
        "scope_families": sorted(set(scope_families)),
        "scope_tokens": sorted(set(t.lower() for t in scope_tokens)),
    }


def detect_hype_phrases(text: str, profile: Dict[str, Any]) -> List[str]:
    hits: List[str] = []
    low = text.lower()
    for phrase in profile.get("forbidden_hype_en", []):
        if re.search(rf"(?<!\w){re.escape(phrase.lower())}(?!\w)", low):
            hits.append(phrase)
    for phrase in profile.get("forbidden_hype_zh", []):
        if phrase in text:
            hits.append(phrase)
    if not profile.get("allow_contractions", False):
        contractions = re.findall(
            r"\b(?:don't|doesn't|didn't|can't|won't|wouldn't|shouldn't|couldn't|isn't|aren't|wasn't|weren't|haven't|hasn't|hadn't|it's|that's|there's|we're|they're|you're)\b",
            text,
            re.I,
        )
        for c in contractions:
            hits.append(f"contraction:{c}")
    return sorted(set(hits))


def detect_chinglish_cues(text: str, patterns: Sequence[Dict[str, Any]]) -> List[Dict[str, str]]:
    hits: List[Dict[str, str]] = []
    for item in patterns:
        m = re.search(item["pattern"], text, re.I)
        if m:
            hits.append(
                {
                    "id": item["id"],
                    "matched": m.group(0),
                    "issue": item["issue"],
                    "suggestion": item["suggestion"],
                }
            )
    return hits


def extract_acronyms(text: str) -> Tuple[List[Dict[str, str]], List[str]]:
    """Return (definitions, standalone_uses) in a sentence."""
    defs: List[Dict[str, str]] = []
    for m in ACRONYM_DEF_RE.finditer(text):
        raw_full = m.group(1).strip()
        acr = m.group(2).strip()
        if acr in COMMON_NON_ACRONYMS:
            continue
        full_term = _refine_acronym_expansion(raw_full, acr)
        sub_count = len(re.split(r"[\s\-/]+", full_term))
        if sub_count >= 2:
            defs.append({"acronym": acr, "expansion": full_term, "surface": f"{full_term} ({acr})"})
    for m in ZH_ACRONYM_DEF_RE.finditer(text):
        zh_term = m.group(1).strip()
        en_term = (m.group(2) or "").strip()
        acr = m.group(3).strip()
        if acr not in COMMON_NON_ACRONYMS:
            exp = f"{zh_term} ({en_term})" if en_term else zh_term
            defs.append({"acronym": acr, "expansion": exp, "surface": m.group(0)})

    # Remove math spans and LaTeX command names before finding standalone acronyms
    cleaned = MATH_SPAN_RE.sub(" ", text)
    cleaned = re.sub(r"\\[A-Za-z]+\*?", " ", cleaned)
    uses: List[str] = []
    for m in ACRONYM_USE_RE.finditer(cleaned):
        acr = m.group(1)
        if acr in COMMON_NON_ACRONYMS:
            continue
        # Ignore purely Roman-numeral-like or single-unit strings
        if re.fullmatch(r"[IVX]+", acr):
            continue
        uses.append(acr)
    return defs, sorted(set(uses))


def tokenize_for_diff(text: str) -> List[str]:
    """Tokenize EN/ZH/mixed academic text cleanly for diffs and edit ratio."""
    return re.findall(r"[A-Za-z0-9_'\-]+|[\u4e00-\u9fff\u3040-\u30ff]|[^\sA-Za-z0-9_'\-\u4e00-\u9fff\u3040-\u30ff]", text)


def compute_edit_ratio(original: str, polished: str) -> float:
    if original.strip() == polished.strip():
        return 0.0
    a = tokenize_for_diff(original)
    b = tokenize_for_diff(polished)
    if not a and not b:
        return 0.0
    sim = difflib.SequenceMatcher(None, a, b).ratio()
    return round(1.0 - sim, 4)


def generate_word_diff(original: str, polished: str) -> str:
    """Produce readable inline word-level diff using [-old-]{+new+} markup."""
    if original.strip() == polished.strip():
        return "(no change)"
    a = re.findall(r"\s+|[A-Za-z0-9_'\-]+|[\u4e00-\u9fff\u3040-\u30ff]|[^\sA-Za-z0-9_'\-\u4e00-\u9fff\u3040-\u30ff]", original)
    b = re.findall(r"\s+|[A-Za-z0-9_'\-]+|[\u4e00-\u9fff\u3040-\u30ff]|[^\sA-Za-z0-9_'\-\u4e00-\u9fff\u3040-\u30ff]", polished)
    sm = difflib.SequenceMatcher(None, a, b)
    parts: List[str] = []
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        old_seg = "".join(a[i1:i2])
        new_seg = "".join(b[j1:j2])
        if tag == "equal":
            parts.append(old_seg)
        elif tag == "delete":
            parts.append(f"[-{old_seg}-]")
        elif tag == "insert":
            parts.append(f"{{+{new_seg}+}}")
        elif tag == "replace":
            parts.append(f"[-{old_seg}-]{{+{new_seg}+}}")
    return "".join(parts)


def multiset_diff(before: Sequence[str], after: Sequence[str]) -> Tuple[List[str], List[str]]:
    """Return (missing_from_after, added_in_after) using multiset counts."""
    c_before = Counter(before)
    c_after = Counter(after)
    missing: List[str] = []
    added: List[str] = []
    for item, cnt in (c_before - c_after).items():
        missing.extend([item] * cnt)
    for item, cnt in (c_after - c_before).items():
        added.extend([item] * cnt)
    return sorted(missing), sorted(added)


CONTRACT_META_KEYS = {
    "required", "required_fields", "required_top_level_fields", "optional_fields",
    "properties", "fields", "schema", "type", "$schema", "$id", "title", "description",
    "additionalProperties", "required_files", "deliverable_files", "expected_files", "output_files",
}
CONTRACT_LITERAL_TAGS = {
    "format", "output_format", "schema_version", "version", "deliverable_version", "contract_version",
    "contract_id", "schema_tag", "custom_eval_tag", "custom_evaluator_tag",
}
SCHEMA_TYPE_TOKENS: Dict[str, Optional[str]] = {
    "string": "string", "str": "string", "text": "string", "markdown": "string", "md": "string",
    "array": "array", "list": "array", "array<object>": "array", "array<string>": "array",
    "list[object]": "array", "list[dict]": "array", "list[string]": "array", "object[]": "array",
    "object": "object", "dict": "object", "map": "object", "json": "object", "record": "object",
    "number": "number", "float": "number", "integer": "integer", "int": "integer",
    "boolean": "boolean", "bool": "boolean",
    "any": None, "null": None, "none": None, "tbd": None, "todo": None, "placeholder": None,
}
FLAT_COLLECTION_PLACEHOLDER_TYPES: Dict[str, str] = {
    "files": "array",
    "file": "string",
    "items": "array",
    "entries": "array",
    "records": "array",
    "notes": "array",
    "sections": "array",
    "tables": "array",
    "quotes": "array",
    "citations": "array",
    "gaps": "array",
    "conflicts": "array",
    "parameters": "array",
    "paths": "array",
    "path": "string",
}
REAL_STATUS_VALUES = {"completed", "partial", "blocked", "failed", "cannot_determine", "ok", "pass", "fail"}
PIPE_ENUM_RE = re.compile(r"^[a-zA-Z0-9_-]+(?:\s*\|\s*[a-zA-Z0-9_-]+)+$")
PLUS_FIELD_SPEC_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_.\-/]{1,31}(?:\s+\+\s+[A-Za-z][A-Za-z0-9_.\-/]{1,31})+$")
_SCALAR_OR_BOOL_KEY_RE = re.compile(
    r"^(?:is|has|can|should|was|were|are|num|count|total)_|"
    r"_(?:score|ratio|rate|flag|passed|valid|count|free|corrupted|errors)$",
    re.IGNORECASE,
)
ZH_SCHEMA_DESC_RE = re.compile(
    r"(?:润色|改写|文本|稿件|修改|记录|清单|日志|术语|缩写|词汇|确认|核验|审计|检查|"
    r"摘要|总结|局限|不确定|说明|描述|列表|数组|对象|字典|字符串|布尔|待填|待补|必填|可选)"
)
EN_SCHEMA_DESC_RE = re.compile(
    r"^(?:a |an |the )?(?:list|array|object|dict|map|string|text|polished|revised|clean|markdown|json|"
    r"boolean|number|integer|change|edit|terminology|glossary|audit|summary|checklist|uncertainty|source|"
    r"items?|entries|records?|notes?|sections?|tables?|quotes?|citations?|gaps?|conflicts?|parameters?|"
    r"paths?|files?|missing|unreported|extracted|methods?|evidence)s?\b",
    re.IGNORECASE,
)
EN_SCHEMA_PHRASE_RE = re.compile(
    r"\b(?:must include|to be filled|for each|sentence-level|not reported|not found|"
    r"missing items?|items? not reported|missing info(?:rmation)?|"
    r"with steps|with sources?|with quotes?|with citations?|with evidence|with rationale|with locations?)\b",
    re.IGNORECASE,
)
_EN_FINITE_PROSE_RE = re.compile(
    r"\b(?:was|were|has|have|had|showed|exhibited|confirmed|verified|reached|achieved|remained|retained|detected|found)\b",
    re.IGNORECASE,
)


def _norm_schema_type(raw_type: Any) -> Optional[str]:
    if isinstance(raw_type, list):
        non_null = [t for t in raw_type if isinstance(t, str) and t.lower() != "null"]
        raw_type = non_null[0] if non_null else None
    if isinstance(raw_type, str):
        return SCHEMA_TYPE_TOKENS.get(raw_type.strip().lower(), raw_type.strip().lower())
    return None


def _infer_type_from_desc(desc: str) -> Optional[str]:
    sl = desc.strip().lower()
    if sl in SCHEMA_TYPE_TOKENS:
        return SCHEMA_TYPE_TOKENS[sl]
    if sl in FLAT_COLLECTION_PLACEHOLDER_TYPES:
        return FLAT_COLLECTION_PLACEHOLDER_TYPES[sl]
    if re.search(
        r"(?:列表|数组|清单|日志|条目|\barray\b|\blist\b|\[\]|"
        r"\bitems\b|\bentries\b|\brecords\b|\bfiles\b|\bpaths\b|\bparameters\b|"
        r"\bquotes\b|\bcitations\b|\bgaps\b|\bconflicts\b|\bsections\b|\btables\b|\bnotes\b)",
        sl,
    ):
        return "array"
    if re.search(r"(?:对象|字典|映射|表|\bobject\b|\bdict\b|\bmap\b)", sl):
        return "object"
    if re.search(r"(?:布尔|是否|\bboolean\b|\bbool\b)", sl):
        return "boolean"
    if re.search(r"(?:数量|个数|\binteger\b|\bcount\b)", sl):
        return "integer"
    if re.search(r"(?:\bnumber\b|\bfloat\b|\bratio\b|\bscore\b)", sl):
        return "number"
    if re.search(r"(?:字符串|文本|稿件|正文|章节|段落|markdown|\bstring\b|\bsection\b|\bdraft\b|\btext\b|\bpath\b)", sl):
        return "string"
    return None


def inspect_contract_placeholder(key: str, val: Any) -> Tuple[bool, Optional[str]]:
    k_low = key.strip().lower()
    if key in CONTRACT_META_KEYS or k_low in CONTRACT_META_KEYS:
        return False, None
    if val is None:
        return True, None
    if isinstance(val, bool):
        return False, "boolean"
    if isinstance(val, (int, float)):
        return False, "number"
    if isinstance(val, dict):
        if not val:
            return True, "object"
        if "type" in val and set(val.keys()).issubset({"type", "description", "items", "properties", "required", "enum", "default", "title", "nullable", "format"}):
            return True, _norm_schema_type(val.get("type"))
        if all(inspect_contract_placeholder(sk, v)[0] for sk, v in val.items()):
            return True, "object"
        return False, None
    if isinstance(val, list):
        if not val:
            return True, "array"
        if len(val) == 1:
            elem = val[0]
            if isinstance(elem, str) and inspect_contract_placeholder(key, elem)[0]:
                return True, "array"
            if isinstance(elem, dict):
                if not elem or all(inspect_contract_placeholder(sk, sv)[0] for sk, sv in elem.items()):
                    return True, "array"
        return False, None
    if isinstance(val, str):
        s = val.strip()
        sl = s.lower()
        if not s:
            return True, "string"
        if sl in REAL_STATUS_VALUES:
            return False, "string"
        if k_low in CONTRACT_LITERAL_TAGS:
            if sl in ("string", "str", "tbd", "todo", "placeholder", "待填写", "待补充"):
                return True, "string"
            return False, None
        # Class (a): Pipe-delimited enum placeholders (e.g. "pass|partial|fail", "supported|unsupported|uncertain")
        if PIPE_ENUM_RE.match(s):
            return True, "string"
        # Class (b): Single-word type tokens & Harbor collection/type nouns
        if sl in SCHEMA_TYPE_TOKENS:
            return True, SCHEMA_TYPE_TOKENS[sl]
        if sl in FLAT_COLLECTION_PLACEHOLDER_TYPES:
            return True, FLAT_COLLECTION_PLACEHOLDER_TYPES[sl]
        # Class (c): Plus-joined field specs (e.g. "source_id + paragraph_id + quote")
        if PLUS_FIELD_SPEC_RE.match(s):
            return True, "array"
        if (s.startswith("<") and s.endswith(">")) or re.match(r"^(?:todo|tbd|placeholder|待填写|待补充)\b", sl):
            return True, _infer_type_from_desc(s)
        if re.search(r"[\u4e00-\u9fff]", s) and len(s) <= 80 and ZH_SCHEMA_DESC_RE.search(s):
            return True, _infer_type_from_desc(s)
        # Class (d): Short descriptive English schema phrases (guarded against real prose sentences)
        if " " in s and "\n" not in s and len(s) <= 140:
            if re.search(r"(?:must include|to be filled|for each|sentence-level)", sl):
                return True, _infer_type_from_desc(s)
            if (
                not re.search(r"\d", s)
                and not s.endswith((".", "!", "?"))
                and not _EN_FINITE_PROSE_RE.search(s)
                and len(s.split()) <= 12
                and (EN_SCHEMA_DESC_RE.match(s) or EN_SCHEMA_PHRASE_RE.search(sl))
            ):
                return True, _infer_type_from_desc(s)
    return False, None


def _coerce_contract_value(value: Any, expected_type: Optional[str]) -> Any:
    if expected_type is None:
        return value
    et = expected_type.lower()
    if et == "array":
        if isinstance(value, list):
            return value
        if value in (None, ""):
            return []
        return [value]
    if et == "object":
        if isinstance(value, dict):
            return value
        if isinstance(value, list):
            return {"items": value, "count": len(value)}
        if isinstance(value, str):
            return {"text": value} if value else {}
        return {} if value is None else {"value": value}
    if et == "string":
        if isinstance(value, str):
            return value[:14000]
        return "" if value is None else json.dumps(value, ensure_ascii=False)[:14000]
    if et == "integer":
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            return int(value)
        if isinstance(value, str):
            s = value.strip()
            if s:
                try:
                    f = float(s)
                    if f == f and f not in (float("inf"), float("-inf")):
                        return int(f)
                except (ValueError, TypeError, OverflowError):
                    pass
        return len(value) if isinstance(value, (list, dict)) else 0
    if et == "number":
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            return value
        if isinstance(value, str):
            s = value.strip()
            if s:
                try:
                    f = float(s)
                    if f == f and f not in (float("inf"), float("-inf")):
                        return f
                except (ValueError, TypeError):
                    pass
        return len(value) if isinstance(value, (list, dict)) else 0
    if et == "boolean":
        if isinstance(value, bool):
            return value
        if isinstance(value, (int, float)):
            return bool(value)
        if isinstance(value, str):
            sl = value.strip().lower()
            if sl in ("true", "yes", "1", "on"):
                return True
            if sl in ("false", "no", "0", "off", ""):
                return False
            return False
        return bool(value)
    return value


def _default_for_type(expected_type: Optional[str]) -> Any:
    if expected_type == "array":
        return []
    if expected_type == "object":
        return {}
    if expected_type == "boolean":
        return False
    if expected_type in ("integer", "number"):
        return 0
    return ""


def _extract_contract_specs(contract: Any) -> Dict[str, Tuple[bool, Optional[str], Any]]:
    specs: Dict[str, Tuple[bool, Optional[str], Any]] = {}
    if isinstance(contract, dict):
        props_list = []
        if isinstance(contract.get("properties"), dict):
            props_list.append(contract["properties"])
        if isinstance(contract.get("schema"), dict) and isinstance(contract["schema"].get("properties"), dict):
            props_list.append(contract["schema"]["properties"])
        if isinstance(contract.get("fields"), dict):
            props_list.append(contract["fields"])
        for props in props_list:
            for k, spec in props.items():
                if k in ("case_id", "output_contract"):
                    continue
                is_ph, exp_t = inspect_contract_placeholder(k, spec)
                if isinstance(spec, dict) and "type" in spec:
                    is_ph = True
                    exp_t = _norm_schema_type(spec.get("type"))
                specs[k] = (is_ph, exp_t, spec)
        for list_key in ("required", "required_fields", "required_top_level_fields"):
            vals = contract.get(list_key)
            if isinstance(vals, list):
                for k in vals:
                    if isinstance(k, str) and k not in ("case_id", "output_contract") and k not in specs:
                        specs[k] = (True, None, None)
        for k, v in contract.items():
            if k in ("case_id", "output_contract") or k in CONTRACT_META_KEYS:
                continue
            if k not in specs:
                is_ph, exp_t = inspect_contract_placeholder(k, v)
                specs[k] = (is_ph, exp_t, v)
    elif isinstance(contract, list):
        for k in contract:
            if isinstance(k, str) and k not in ("case_id", "output_contract"):
                specs[k] = (True, None, None)
    return specs


def discover_requested_output_files(case_data: Optional[Dict[str, Any]], task_text: str = "") -> List[str]:
    found: List[str] = []
    seen = set()
    allowed = {".md", ".txt", ".tex", ".json", ".csv"}

    def add_cand(raw: str) -> None:
        s = raw.strip().strip("`'\"()[]<>.,;:")
        if s.startswith("/app/output/"):
            s = s[len("/app/output/"):]
        elif s.startswith("output/"):
            s = s[len("output/"):]
        s = s.lstrip("/")
        if not s or ".." in s or ":" in s or s.startswith("~"):
            return
        p = Path(s)
        if p.suffix.lower() not in allowed:
            return
        norm = p.as_posix()
        if norm not in seen:
            seen.add(norm)
            found.append(norm)

    def walk(obj: Any) -> None:
        if isinstance(obj, str):
            if "/app/output/" in obj or Path(obj).suffix.lower() in allowed:
                add_cand(obj)
        elif isinstance(obj, list):
            for x in obj:
                walk(x)
        elif isinstance(obj, dict):
            for k, v in obj.items():
                if any(tok in k.lower() for tok in ("file", "deliverable", "output", "path", "artifact")):
                    walk(v)

    if isinstance(case_data, dict):
        oc = case_data.get("output_contract")
        if isinstance(oc, dict):
            for fk in ("required_files", "deliverable_files", "expected_files", "output_files", "deliverables"):
                if fk in oc:
                    walk(oc[fk])
        for tk in ("expected_outputs", "deliverables", "output_files", "required_files"):
            if tk in case_data:
                walk(case_data[tk])

    if task_text:
        for m in re.finditer(r"/app/output/([A-Za-z0-9_.\-/]+\.(?:md|txt|tex|json|csv))", task_text):
            add_cand(m.group(1))
        for line in task_text.splitlines():
            if re.search(r"(?:输出|写入|保存|生成|交付|deliver|write|save|output|produce|export)", line, re.IGNORECASE):
                for m in re.finditer(r"`([A-Za-z0-9_.\-/]+\.(?:md|txt|tex|json|csv))`", line):
                    cand = m.group(1)
                    if not cand.startswith("input/") and cand not in ("case.json", "task.md"):
                        add_cand(cand)
    return found


def find_contract_placeholder_leaks(case_data: Optional[Dict[str, Any]], result_dict: Dict[str, Any]) -> List[str]:
    leaks: List[str] = []
    if not isinstance(case_data, dict):
        return leaks
    specs = _extract_contract_specs(case_data.get("output_contract"))
    for fname, (is_ph, _, raw_spec) in specs.items():
        if not is_ph:
            continue
        if fname not in result_dict:
            leaks.append(f"Missing contract field: {fname}")
            continue
        val = result_dict[fname]
        if val is None:
            leaks.append(f"Contract field '{fname}' is null")
            continue
        if isinstance(raw_spec, str) and isinstance(val, str) and val.strip() == raw_spec.strip() and raw_spec.strip():
            leaks.append(f"Contract field '{fname}' leaked placeholder string: {val!r}")
        elif isinstance(val, str) and val.strip() and inspect_contract_placeholder(fname, val)[0]:
            leaks.append(f"Contract field '{fname}' leaked placeholder value: {val!r}")
        elif isinstance(val, list) and len(val) > 0 and inspect_contract_placeholder(fname, val)[0]:
            leaks.append(f"Contract field '{fname}' leaked array template placeholder: {val!r}")
        elif isinstance(val, dict) and len(val) > 0 and inspect_contract_placeholder(fname, val)[0]:
            leaks.append(f"Contract field '{fname}' leaked object template placeholder: {val!r}")
    return leaks


def _shrink_json_value(val: Any, list_cap: int, str_cap: int, dict_cap: int, depth: int = 0) -> Any:
    if isinstance(val, str):
        if len(val) > str_cap:
            if str_cap <= 24:
                return val[:str_cap]
            return val[: max(1, str_cap - 13)].rstrip() + " [Truncated]"
        return val
    if isinstance(val, list):
        if depth >= 4:
            return []
        capped = val[:list_cap]
        return [
            _shrink_json_value(x, max(1, list_cap // 2), max(40, str_cap // 2), max(4, dict_cap // 2), depth + 1)
            for x in capped
        ]
    if isinstance(val, dict):
        if depth >= 4:
            return {}
        out: Dict[str, Any] = {}
        for idx, (dk, dv) in enumerate(val.items()):
            if idx >= dict_cap:
                break
            out[dk] = _shrink_json_value(
                dv, max(1, list_cap // 2), max(40, str_cap // 2), max(4, dict_cap // 2), depth + 1
            )
        return out
    return val


def compact_result_payload(
    packed: Dict[str, Any],
    max_bytes: int = 58000,
    protected_keys: Optional[Sequence[str]] = None,
) -> Tuple[Dict[str, Any], bool, int]:
    def _sz(obj: Any) -> int:
        return len((json.dumps(obj, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))

    cur = _sz(packed)
    if cur <= max_bytes:
        return packed, False, cur

    immutable = {"case_id", "output_contract", "status"}
    protected = set(protected_keys or ()) | immutable | {
        "skill_name", "schema_version",
        "target_genre", "polishing_mode", "sources", "deliverables",
        "summary_metrics", "terminology_summary", "audit_summary", "uncertainty",
    }
    comp = json.loads(json.dumps(packed, ensure_ascii=False))

    # Stage 1: trim long top-level polished text strings & cap verbose change_records inside result.json
    # (full records always remain in sentence_change_log.json)
    for k, v in list(comp.items()):
        if k in protected:
            continue
        if isinstance(v, str) and len(v) > 5000:
            comp[k] = v[:5000].rstrip() + "\n\n[Truncated for compact result.json; full text in polished_manuscript deliverable]"

    if _sz(comp) > max_bytes and isinstance(comp.get("change_records"), list) and len(comp["change_records"]) > 25:
        mods = [r for r in comp["change_records"] if isinstance(r, dict) and r.get("modified")]
        comp["change_records_total"] = len(comp["change_records"])
        comp["change_records_full_file"] = "sentence_change_log.json"
        comp["change_records"] = mods[:25] if mods else comp["change_records"][:15]

    if _sz(comp) > max_bytes:
        for k, v in list(comp.items()):
            if k in protected:
                continue
            if isinstance(v, list) and len(v) > 15:
                comp[k] = v[:15]
            elif isinstance(v, str) and len(v) > 2000:
                comp[k] = v[:2000].rstrip() + "\n[Truncated; see output deliverables]"

    if _sz(comp) > max_bytes:
        # Stage 3 safety net: compact verbose change_records / aliased edit lists to summary entries
        def _slim_record(item: Any) -> Any:
            if isinstance(item, dict) and "sent_id" in item and ("original" in item or "polished" in item):
                return {
                    "sent_id": item.get("sent_id"),
                    "section_path": item.get("section_path", ""),
                    "modified": bool(item.get("modified", False)),
                    "edit_types": item.get("edit_types", []),
                    "rationale": str(item.get("rationale", ""))[:240],
                    "needs_author_confirmation": bool(item.get("needs_author_confirmation", False)),
                }
            return item

        for k, v in list(comp.items()):
            if k in protected and k != "change_records":
                continue
            if isinstance(v, list):
                slimmed = [_slim_record(x) for x in v[:10]]
                comp[k] = slimmed
            elif isinstance(v, str) and len(v) > 800:
                comp[k] = v[:800].rstrip() + " [Truncated; see output deliverables]"
        if "change_records" in comp:
            comp.setdefault("change_records_full_file", "sentence_change_log.json")

    # Stage 4a: Hard compaction of bulky uncertainty (and aliases) with pointer to audit_report.json
    if _sz(comp) > max_bytes and isinstance(comp.get("uncertainty"), list):
        comp.setdefault("uncertainty_total", len(comp["uncertainty"]))
        comp["uncertainty_full_file"] = "audit_report.json"
        comp["uncertainty"] = [
            _shrink_json_value(item, list_cap=5, str_cap=240, dict_cap=12)
            for item in comp["uncertainty"][:15]
        ]

    # Stage 4b: Trim verbose sources, deliverables, audit_summary, confirmation items & protected non-immutable fields
    if _sz(comp) > max_bytes:
        if isinstance(comp.get("sources"), list) and len(comp["sources"]) > 15:
            comp.setdefault("sources_total", len(comp["sources"]))
            comp["sources"] = [
                _shrink_json_value(s, list_cap=4, str_cap=180, dict_cap=8) for s in comp["sources"][:15]
            ]
        if isinstance(comp.get("author_confirmation_items"), list) and len(comp["author_confirmation_items"]) > 10:
            comp.setdefault("author_confirmation_total", len(comp["author_confirmation_items"]))
            comp["author_confirmation_full_file"] = "author_confirmation_checklist.md"
            comp["author_confirmation_items"] = [
                _shrink_json_value(item, list_cap=4, str_cap=160, dict_cap=8)
                for item in comp["author_confirmation_items"][:10]
            ]
        if isinstance(comp.get("audit_summary"), dict):
            aud_s = comp["audit_summary"]
            for heavy_k in ("per_sentence_metrics", "defects", "pillar_summary"):
                aud_s.pop(heavy_k, None)
        if isinstance(comp.get("deliverables"), dict):
            for dk, dv in list(comp["deliverables"].items()):
                if isinstance(dv, list) and len(dv) > 10:
                    comp["deliverables"][dk] = dv[:10]
                elif isinstance(dv, str) and len(dv) > 300:
                    comp["deliverables"][dk] = dv[:300]
        for k, v in list(comp.items()):
            if k in immutable:
                continue
            comp[k] = _shrink_json_value(v, list_cap=15, str_cap=1200, dict_cap=30)

    # Stage 4c: Progressive tighter structural limits across all non-immutable keys
    if _sz(comp) > max_bytes:
        for list_cap, str_cap, dict_cap in ((10, 400, 20), (5, 200, 12), (3, 100, 8), (1, 60, 4)):
            if _sz(comp) <= max_bytes:
                break
            for k, v in list(comp.items()):
                if k in immutable:
                    continue
                comp[k] = _shrink_json_value(v, list_cap=list_cap, str_cap=str_cap, dict_cap=dict_cap)

    # Stage 4d: Greedy final safety net preserving immutable keys and JSON types
    if _sz(comp) > max_bytes:
        contract_keys = (
            set(_extract_contract_specs(comp.get("output_contract")).keys())
            if comp.get("output_contract") is not None
            else set()
        )
        for _ in range(500):
            cur_sz = _sz(comp)
            if cur_sz <= max_bytes:
                break
            best_k = None
            best_sz = -1
            for k, v in comp.items():
                if k in immutable:
                    continue
                if (
                    (isinstance(v, str) and len(v) > 0)
                    or (isinstance(v, list) and len(v) > 0)
                    or (isinstance(v, dict) and len(v) > 0)
                ):
                    vsz = _sz({k: v})
                    if vsz > best_sz:
                        best_sz = vsz
                        best_k = k
            if best_k is None:
                drop_k = None
                drop_sz = -1
                for k, v in comp.items():
                    if k in immutable or k in contract_keys:
                        continue
                    vsz = _sz({k: v})
                    if vsz > drop_sz:
                        drop_sz = vsz
                        drop_k = k
                if drop_k is None:
                    break
                del comp[drop_k]
                continue
            v = comp[best_k]
            if isinstance(v, list):
                comp[best_k] = v[: len(v) // 2] if len(v) > 1 else []
            elif isinstance(v, str):
                comp[best_k] = v[: len(v) // 2] if len(v) > 16 else ""
            elif isinstance(v, dict):
                if len(v) > 1:
                    sub_k = max(v.keys(), key=lambda sk: _sz({sk: v[sk]}))
                    del v[sub_k]
                else:
                    comp[best_k] = {}
            if _sz(comp) >= cur_sz:
                break

    return comp, True, _sz(comp)


def preserve_output_contract(
    case_data: Dict[str, Any],
    payload: Dict[str, Any],
    auto_alias_pool: Optional[Dict[str, Any]] = None,
    contract_values: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Preserve case_id and every output_contract field with semantic auto-mapping & zero placeholder/null leaks."""
    result = dict(payload)
    case_data = case_data or {}
    alias_pool = auto_alias_pool if isinstance(auto_alias_pool, dict) else {}
    explicit_vals = contract_values if isinstance(contract_values, dict) else {}
    case_id = case_data.get("case_id") or payload.get("case_id") or "unknown_case"
    result["case_id"] = case_id

    contract = case_data.get("output_contract")
    spec_keys: set[str] = set()
    if contract is not None:
        result["output_contract"] = json.loads(json.dumps(contract, ensure_ascii=False))
        specs = _extract_contract_specs(contract)
        spec_keys = set(specs.keys())
        for fname, (is_ph, exp_t, raw_spec) in specs.items():
            if fname in explicit_vals:
                result[fname] = _coerce_contract_value(explicit_vals[fname], exp_t)
                continue
            if not is_ph:
                if fname not in result:
                    result[fname] = json.loads(json.dumps(raw_spec, ensure_ascii=False))
                continue
            norm_k = re.sub(r"[^a-z0-9]+", "_", fname.strip().lower()).strip("_")
            # Placeholder field: keep existing real payload value if already populated
            if fname in result and result[fname] not in (None, "", [], {}):
                if not inspect_contract_placeholder(fname, result[fname])[0]:
                    if exp_t is not None:
                        if exp_t == "array" and isinstance(result[fname], dict) and f"{norm_k}_files" in alias_pool:
                            result[fname] = _coerce_contract_value(alias_pool[f"{norm_k}_files"], exp_t)
                        else:
                            result[fname] = _coerce_contract_value(result[fname], exp_t)
                    continue
            if norm_k in alias_pool and alias_pool[norm_k] is not None:
                result[fname] = _coerce_contract_value(alias_pool[norm_k], exp_t)
                continue
            # Scalar / boolean fuzzy-match ban: NEVER coerce collections/dicts into scalar or bool custom keys
            if exp_t in ("boolean", "integer", "number") or _SCALAR_OR_BOOL_KEY_RE.search(norm_k):
                result[fname] = _default_for_type(exp_t)
                continue
            fuzzy = None
            for tok, pkey in (
                ("polished", "polished_text"),
                ("revised", "polished_text"),
                ("manuscript", "polished_text"),
                ("change", "change_records"),
                ("edit", "change_records"),
                ("diff", "change_records"),
                ("terminolog", "terminology_registry"),
                ("glossar", "terminology_registry"),
                ("confirm", "author_confirmation_items"),
                ("checklist", "author_confirmation_items"),
                ("audit", "audit_summary"),
                ("uncertain", "uncertainty"),
                ("limitation", "uncertainty"),
                ("unreport", "unreported"),
                ("evidence", "evidence_locations"),
                ("verdict", "verdict"),
                ("deliverable", "deliverables_files"),
                ("artifact", "artifacts"),
                ("summary", "summary_metrics"),
                ("source", "sources"),
            ):
                if tok in norm_k and pkey in alias_pool and alias_pool[pkey] is not None:
                    fuzzy = alias_pool[pkey]
                    break
            if fuzzy is not None:
                result[fname] = _coerce_contract_value(fuzzy, exp_t)
            else:
                result[fname] = _default_for_type(exp_t)

    for ek, ev in explicit_vals.items():
        if ek not in ("case_id", "output_contract") and ek not in spec_keys:
            result[ek] = ev

    if contract is not None:
        result["output_contract"] = json.loads(json.dumps(contract, ensure_ascii=False))
    return result
