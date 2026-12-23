#!/usr/bin/env python3
"""Deterministic OOXML manuscript target & context inspector.

Parses Word (.docx) body paragraphs, tables, yellow/colored highlights
(w:highlight and w:shd), superscript runs, and native Word comments
(word/comments.xml + commentRangeStart/commentRangeEnd/commentReference)
using pure Python stdlib (zipfile + xml.etree.ElementTree).

Usage:
  PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/inspect_docx_targets.py \
      --input-dir /input --work-dir /app/work
"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse
import hashlib
import json
import os
import re
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
W_STRICT_NS = "http://purl.oclc.org/ooxml/wordprocessingml/main"

# Target ID patterns (E01..E99)
EID_TOKEN_RE = re.compile(r"(?<![A-Za-z0-9])(E0[1-9]|E[1-9]\d)(?![A-Za-z0-9])")
EID_RANGE_RE = re.compile(
    r"(?<![A-Za-z0-9])(E0[1-9]|E[1-9]\d)\s*(?:—|–|-|~|～|至|到|\bto\b)\s*(E0[1-9]|E[1-9]\d)(?![A-Za-z0-9])",
    re.IGNORECASE,
)
LEADING_EID_RE = re.compile(
    r"^\s*(?:[【\[\(（]\s*)?(E0[1-9]|E[1-9]\d)(?:\s*[】\]\)）])?(?:\s*[:：\|｜\.、\-—]\s*|\s+)?"
)
STANDALONE_EID_LABEL_RE = re.compile(
    r"^\s*(?:[【\[\(（]\s*)?(E0[1-9]|E[1-9]\d)(?:\s*[】\]\)）])?\s*[:：\|｜\.、\-—]?\s*$"
)

# Translation table for fullwidth -> halfwidth digits/punctuation
FULLWIDTH_TRANS = str.maketrans(
    {
        "０": "0", "１": "1", "２": "2", "３": "3", "４": "4",
        "５": "5", "６": "6", "７": "7", "８": "8", "９": "9",
        "．": ".", "％": "%", "－": "-", "–": "-", "—": "-", "−": "-",
        "～": "~", "＜": "<", "＞": ">", "＝": "=", "＋": "+", "×": "x",
    }
)
SUPERSCRIPT_TRANS = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹⁻⁺", "0123456789-+")
SUBSCRIPT_TRANS = str.maketrans("₀₁₂₃₄₅₆₇₈₉", "0123456789")

# Citation patterns
BRACKET_NUM_CITE_RE = re.compile(
    r"[\[\［]\s*(\d+(?:\s*[,，\-–—]\s*\d+)*)\s*[\]\］]"
)
PAREN_BLOCK_RE = re.compile(r"[\(（]([^()（）]{3,240})[\)）]")
EN_AUTHOR_YEAR_RE = re.compile(
    r"\b([A-Z][A-Za-zÀ-ÿ'’\-]+(?:\s+(?:et\s+al\.?|(?:&|and)\s+[A-Z][A-Za-zÀ-ÿ'’\-]+))?)"
    r"\s*,?\s*((?:19|20)\d{2}[a-z]?(?:\s*,\s*(?:19|20)\d{2}[a-z]?)*)\b"
)
ZH_AUTHOR_YEAR_RE = re.compile(
    r"([\u4e00-\u9fff]{2,7}(?:等|和[\u4e00-\u9fff]{2,4}|与[\u4e00-\u9fff]{2,4})?)"
    r"(?:\s*[,，]\s*|\s+)((?:19|20)\d{2}[a-z]?)(?!年)"
)
NARRATIVE_EN_CITE_RE = re.compile(
    r"\b([A-Z][A-Za-zÀ-ÿ'’\-]+(?:\s+(?:et\s+al\.?|(?:&|and)\s+[A-Z][A-Za-zÀ-ÿ'’\-]+))?)"
    r"\s*[\(（]\s*((?:19|20)\d{2}[a-z]?(?:\s*[,，]\s*(?:19|20)\d{2}[a-z]?)*)\s*[\)）]"
)
NARRATIVE_ZH_CITE_RE = re.compile(
    r"([\u4e00-\u9fff]{2,7}(?:等)?)\s*[\(（]\s*((?:19|20)\d{2}[a-z]?)(?!年)\s*[\)）]"
)

ZH_LEAD_PHRASES = (
    "根据", "按照", "正如", "结合", "参照", "参考", "如同", "类似", "基于", "针对", "关于",
    "这与", "这和", "表明", "显示", "指出", "发现", "报告", "提出", "认为", "详见", "参见",
)
ZH_LEAD_SINGLE = set("这该此其与和同如据按由经在从向对于而但且并也亦仍均都或及见依仿似像比的得地为是有被把将使让令跟")


def clean_zh_author(raw_author: str) -> str:
    s = raw_author.strip()
    if s.endswith("等") and len(s) >= 3:
        s = s[:-1]
    changed = True
    while changed and len(s) > 2:
        changed = False
        for ph in ZH_LEAD_PHRASES:
            if s.startswith(ph) and len(s) - len(ph) >= 2:
                s = s[len(ph) :]
                changed = True
                break
        if not changed and s and s[0] in ZH_LEAD_SINGLE and len(s) > 2:
            s = s[1:]
            changed = True
    m_co = re.match(r"^([\u4e00-\u9fff]{2,4})[和与][\u4e00-\u9fff]{2,4}$", s)
    if m_co:
        s = m_co.group(1)
    return s

NON_AUTHOR_EN_WORDS: Set[str] = {
    "january", "february", "march", "april", "may", "june", "july", "august",
    "september", "october", "november", "december", "table", "figure", "fig",
    "section", "phase", "stage", "step", "model", "version", "study", "year",
    "since", "from", "until", "before", "after", "during", "between", "in",
    "by", "for", "see", "no", "vol", "case", "appendix", "standard", "iso",
    "gb", "iec", "ieee", "spring", "summer", "autumn", "fall", "winter",
}
NON_AUTHOR_ZH_PREFIXES = (
    "截至", "预计", "自", "于", "在", "至", "从", "仅", "共", "为", "按", "据", "见",
    "表", "图", "第", "阶段", "版本", "模型", "标准", "方案", "年度", "数据", "样本",
    "项目", "计划", "系统", "例如", "包括", "参考", "详见",
)

# Number / unit / range / p-value patterns
NUM_STAT_RE = re.compile(
    r"(?:"
    r"(?:[pPrRnNFtTzZ]|R2|R\^2|CI|SD|SE|IQR)\s*(?:<=|>=|<|>|=)\s*[+-]?(?:\d+(?:\.\d+)?|\.\d+)(?:\^[+-]?\d+|[eE][+-]?\d+|\s*x\s*10\^[+-]?\d+|%)?"
    r"|(?:10\^[+-]?\d+)"
    r"|[+-]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?:\s*x\s*10\^[+-]?\d+|[eE][+-]?\d+)?"
    r"(?:\s*(?:[-~]|to)\s*[+-]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?)?"
    r"(?:\s*(?:%|percent|per\s+cent|°C|℃|km/h|m/s|mg/g|mg|kg|g|mm|cm|km|m|Hz|kHz|MHz|GHz|ms|s|min|h|MW|kW|W|dB|MPa|kPa|Pa|rpm|°))?"
    r"|[+-]?\.\d+(?:[eE][+-]?\d+)?(?:\s*%)?"
    r")"
)

# Modality, study-status, polarity & negation cues
MODALITY_BUCKETS: Dict[str, List[Tuple[str, re.Pattern[str]]]] = {
    "planned_or_proposed": [
        ("zh_planned", re.compile(
            r"拟开展|拟采用|拟验证|拟定|拟建立|拟构建|拟使用|拟|计划开展|计划|概念方案|概念阶段|概念设计|"
            r"初步方案|初步设计|待验证|待冻结|待确定|待确认|待开展|尚未开展|未开展|未验证|尚未验证|"
            r"预期|预计|设想|方案提出|后续验证|后续将|将在|拟于"
        )),
        ("en_planned", re.compile(
            r"\b(?:proposed?|proposing|planned|plan\s+to|plans?\s+to|conceptual|preliminary|"
            r"to\s+be\s+validated|to\s+be\s+frozen|to\s+be\s+tested|to\s+be\s+verified|"
            r"awaiting\s+freeze|not\s+yet\s+conducted|not\s+yet\s+validated|not\s+yet\s+tested|"
            r"will\s+be\s+(?:tested|validated|evaluated|conducted|frozen|examined)|"
            r"research\s+proposal|study\s+proposal|design\s+proposal|intended\s+to|prospective)\b",
            re.IGNORECASE,
        )),
    ],
    "constructed_or_hypothetical": [
        ("zh_constructed", re.compile(
            r"构造示例|虚构示例|假设示例|构造的示例|设想示例|示意性示例|示例对话|示例片段|"
            r"假定情形|假设情形|自述|自我报告|访谈自述|参与者自述"
        )),
        ("en_constructed", re.compile(
            r"\b(?:constructed\s+examples?|hypothetical\s+examples?|illustrative\s+examples?|"
            r"fabricated\s+examples?|worked\s+examples?|thought\s+experiments?|hypothetical|"
            r"constructed\s+excerpts?|self-?reports?|self-?reported)\b",
            re.IGNORECASE,
        )),
    ],
    "hedged_or_bounded": [
        ("zh_hedged", re.compile(
            r"可能|或许|倾向于|提示|初步表明|在一定程度上|仅限于|局限于|尚不足以|尚难|"
            r"未必|不宜外推|不可直接外推|不能直接推广|仅适用于|受限于|相关|伴随"
        )),
        ("en_hedged", re.compile(
            r"\b(?:may|might|could|suggests?|indicates?|consistent\s+with|appears?\s+to|"
            r"tends?\s+to|partially|limited\s+to|within\s+this\s+(?:sample|setting|context|corpus)|"
            r"cannot\s+be\s+generalized|do\s+not\s+generalize|bounded|associated\s+with|correlated)\b",
            re.IGNORECASE,
        )),
    ],
    "completed_or_assertive": [
        ("zh_completed", re.compile(
            r"已验证|已完成验证|已完成|已证实|已证明|实证表明|实证证实|实验证实|确证|普遍适用"
        )),
        ("en_completed", re.compile(
            r"\b(?:has\s+been\s+validated|was\s+validated|were\s+validated|"
            r"has\s+been\s+demonstrated|was\s+demonstrated|demonstrated|confirmed|proved|proven|"
            r"completed\s+study|empirical\s+findings\s+confirm|universally\s+applicable)\b",
            re.IGNORECASE,
        )),
    ],
}

POLARITY_NEGATION_RE = re.compile(
    r"(?:不显著|无显著|未显著|未发现|未观察到|尚未|并未|并非|不是|没有|无|不足以|不能|不得|"
    r"并非全部|例外|除外|相反|反而|而非|而不是|低于|高于|下降|上升|负相关|正相关|减少|增加|"
    r"\b(?:not|no\s+significant|non-?significant|insignificant|never|neither|nor|without|"
    r"lacks?|lacked|fails?|failed|exception|except|unlike|contrary|rather\s+than|instead\s+of|"
    r"whereas|however|decreases?|decreased|increases?|increased|lower|higher|negative|positive|"
    r"smaller|larger)\b)",
    re.IGNORECASE,
)

RETENTION_HINT_RE = re.compile(
    r"原样保留|可保留|保留原句|不必强改|无需改动|retain\s+verbatim|retain\s+unchanged|keep\s+verbatim",
    re.IGNORECASE,
)

EDITORIAL_BRIEF_HINT_RE = re.compile(
    r"编辑要求|作者要求|锁定要求|编辑委托|编辑范围|修改说明|任务说明|锁定范围|保真提示|"
    r"editing\s+instructions?|author\s+scope|locked\s+requirements?|editorial\s+brief|commission",
    re.IGNORECASE,
)

COMMISSION_TABLE_HEADER_RE = re.compile(
    r"编号|目标|编辑委托|编辑要求|修改目标|锁定|保真|问题类型|说明|target|instruction|commission|scope|locked|issue",
    re.IGNORECASE,
)


def local_name(tag: str) -> str:
    if "}" in tag:
        return tag.rsplit("}", 1)[1]
    return tag


def w_attr(elem: ET.Element, name: str, default: str = "") -> str:
    for key in (f"{{{W_NS}}}{name}", f"{{{W_STRICT_NS}}}{name}", name):
        val = elem.attrib.get(key)
        if val is not None:
            return val
    return default


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def is_yellow_or_highlight_hex(hex_str: str, yellow_only: bool = False) -> bool:
    s = hex_str.strip().lstrip("#").upper()
    if s in {"", "AUTO", "NONE", "FFFFFF"}:
        return False
    if not yellow_only:
        return len(s) == 6 and all(c in "0123456789ABCDEF" for c in s)
    if len(s) != 6 or not all(c in "0123456789ABCDEF" for c in s):
        return False
    r = int(s[0:2], 16)
    g = int(s[2:4], 16)
    b = int(s[4:6], 16)
    # Yellow / warm highlight family (FFFF00, FFF2CC, FFE699, FFEB9C, FFD966, FFF3CD, etc.)
    return r >= 220 and g >= 185 and b <= 210 and (r - b) >= 35


def detect_language(text: str) -> str:
    zh_chars = len(re.findall(r"[\u4e00-\u9fff]", text))
    en_chars = len(re.findall(r"[A-Za-z]", text))
    if zh_chars == 0 and en_chars == 0:
        return "unknown"
    if zh_chars >= 10 and en_chars <= zh_chars * 1.5:
        return "zh"
    if en_chars >= 20 and zh_chars <= en_chars * 0.12:
        return "en"
    if zh_chars > en_chars:
        return "zh"
    return "en" if zh_chars == 0 else "mixed"


def strip_ranges_for_eid_scan(text: str) -> str:
    """Replace range expressions like 'E01—E08' with spaces so they are not mistaken for target anchors."""
    return EID_RANGE_RE.sub(" ", text)


def find_eids_in_text(text: str, ignore_ranges: bool = True) -> List[str]:
    scan = strip_ranges_for_eid_scan(text) if ignore_ranges else text
    found: List[str] = []
    for m in EID_TOKEN_RE.finditer(scan):
        eid = m.group(1)
        if eid not in found:
            found.append(eid)
    return found


def strip_leading_eid(text: str, eid: str) -> Tuple[str, str]:
    m = LEADING_EID_RE.match(text)
    if m and m.group(1) == eid:
        prefix = m.group(0)
        rest = text[len(prefix) :].strip()
        if rest:
            return prefix.strip(), rest
    return "", text.strip()


def expand_ref_range(spec: str) -> List[str]:
    out: List[str] = []
    norm = spec.translate(FULLWIDTH_TRANS)
    for part in re.split(r"[,，]", norm):
        part = part.strip()
        if not part:
            continue
        m = re.match(r"^(\d+)\s*-\s*(\d+)$", part)
        if m:
            a, b = int(m.group(1)), int(m.group(2))
            if a <= b and (b - a) <= 50:
                for n in range(a, b + 1):
                    out.append(f"ref:{n}")
            else:
                out.append(f"ref:{a}")
                out.append(f"ref:{b}")
        elif part.isdigit():
            out.append(f"ref:{int(part)}")
    return out


def extract_citations(text: str, superscript_cites: Sequence[str] = ()) -> List[Dict[str, Any]]:
    citations: List[Dict[str, Any]] = []
    seen_keys: Set[str] = set()

    for m in BRACKET_NUM_CITE_RE.finditer(text):
        keys = expand_ref_range(m.group(1))
        for k in keys:
            if k not in seen_keys:
                seen_keys.add(k)
                citations.append({"raw": m.group(0), "canonical": k, "kind": "bracket_numeric"})

    for sc in superscript_cites:
        for k in expand_ref_range(sc):
            if k not in seen_keys:
                seen_keys.add(k)
                citations.append({"raw": f"^{sc}", "canonical": k, "kind": "superscript_numeric"})

    for m in PAREN_BLOCK_RE.finditer(text):
        inner = m.group(1)
        for seg in re.split(r"[;；]", inner):
            seg = seg.strip()
            for am in EN_AUTHOR_YEAR_RE.finditer(seg):
                author = am.group(1).strip()
                first_author = re.split(r"[\s,&]", author)[0].lower()
                if first_author in NON_AUTHOR_EN_WORDS:
                    continue
                for yr in re.findall(r"(?:19|20)\d{2}[a-z]?", am.group(2)):
                    key = f"author_year:{first_author}:{yr}"
                    if key not in seen_keys:
                        seen_keys.add(key)
                        citations.append({"raw": am.group(0), "canonical": key, "kind": "author_year_paren"})
            for am in ZH_AUTHOR_YEAR_RE.finditer(seg):
                author = am.group(1).strip()
                first_author = clean_zh_author(author)
                if not first_author or first_author.startswith(NON_AUTHOR_ZH_PREFIXES):
                    continue
                yr = am.group(2)
                key = f"author_year:{first_author}:{yr}"
                if key not in seen_keys:
                    seen_keys.add(key)
                    citations.append({"raw": am.group(0), "canonical": key, "kind": "author_year_paren_zh"})

    for m in NARRATIVE_EN_CITE_RE.finditer(text):
        author = m.group(1).strip()
        first_author = re.split(r"[\s,&]", author)[0].lower()
        if first_author in NON_AUTHOR_EN_WORDS:
            continue
        for yr in re.findall(r"(?:19|20)\d{2}[a-z]?", m.group(2)):
            key = f"author_year:{first_author}:{yr}"
            if key not in seen_keys:
                seen_keys.add(key)
                citations.append({"raw": m.group(0), "canonical": key, "kind": "author_year_narrative"})

    for m in NARRATIVE_ZH_CITE_RE.finditer(text):
        author = m.group(1).strip()
        first_author = clean_zh_author(author)
        if not first_author or first_author.startswith(NON_AUTHOR_ZH_PREFIXES):
            continue
        yr = m.group(2)
        key = f"author_year:{first_author}:{yr}"
        if key not in seen_keys:
            seen_keys.add(key)
            citations.append({"raw": m.group(0), "canonical": key, "kind": "author_year_narrative_zh"})

    return citations


def extract_numbers_and_units(text: str) -> List[str]:
    """Extract numeric expressions, stats, ranges, and units (excluding E-IDs and bracket citations)."""
    cleaned = EID_TOKEN_RE.sub(" ", text)
    cleaned = BRACKET_NUM_CITE_RE.sub(" ", cleaned)
    cleaned = cleaned.translate(FULLWIDTH_TRANS).translate(SUBSCRIPT_TRANS)
    # Normalize unicode superscripts on powers of 10: 10⁻³ -> 10^-3
    cleaned = re.sub(
        r"10([⁰¹²³⁴⁵⁶⁷⁸⁹⁻⁺]+)",
        lambda m: "10^" + m.group(1).translate(SUPERSCRIPT_TRANS),
        cleaned,
    )
    cleaned = cleaned.translate(SUPERSCRIPT_TRANS)
    found: List[str] = []
    for m in NUM_STAT_RE.finditer(cleaned):
        tok = m.group(0).strip()
        if tok and tok not in found:
            found.append(tok)
    return found


def extract_locked_tokens(text: str, superscript_cites: Sequence[str] = ()) -> Dict[str, Any]:
    numbers = extract_numbers_and_units(text)
    citations = extract_citations(text, superscript_cites=superscript_cites)
    polarity: List[str] = []
    for m in POLARITY_NEGATION_RE.finditer(text):
        val = m.group(0).strip()
        if val not in polarity:
            polarity.append(val)

    modality: Dict[str, List[str]] = {}
    for bucket, patterns in MODALITY_BUCKETS.items():
        hits: List[str] = []
        for _, pat in patterns:
            for m in pat.finditer(text):
                val = m.group(0).strip()
                # Do not classify negated '未验证'/'not yet validated' as completed
                if bucket == "completed_or_assertive":
                    prefix = text[max(0, m.start() - 12) : m.start()].lower()
                    if re.search(r"(?:未|尚未|待|不|not\s+yet|not\s+|never\s+|un)\s*$", prefix):
                        continue
                if val not in hits:
                    hits.append(val)
        if hits:
            modality[bucket] = hits

    return {
        "numbers_and_units": numbers,
        "citations": citations,
        "polarity_and_negation_cues": polarity,
        "modality_and_study_status_cues": modality,
    }


def parse_comments_xml(zf: zipfile.ZipFile) -> Dict[str, Dict[str, Any]]:
    comments: Dict[str, Dict[str, Any]] = {}
    if "word/comments.xml" not in zf.namelist():
        return comments
    raw = zf.read("word/comments.xml")
    root = ET.fromstring(raw)
    for elem in root.iter():
        if local_name(elem.tag) != "comment":
            continue
        cid = w_attr(elem, "id")
        if not cid:
            continue
        author = w_attr(elem, "author")
        date = w_attr(elem, "date")
        initials = w_attr(elem, "initials")
        para_texts: List[str] = []
        for p in elem:
            if local_name(p.tag) == "p":
                para_texts.append(_extract_simple_p_text(p))
        if not para_texts:
            para_texts.append(_extract_simple_p_text(elem))
        text = "\n".join(t for t in para_texts if t).strip()
        comments[cid] = {
            "id": cid,
            "author": author,
            "date": date,
            "initials": initials,
            "text": text,
            "anchored_spans": [],
            "anchored_anchors": [],
        }
    return comments


def _extract_simple_p_text(node: ET.Element) -> str:
    parts: List[str] = []

    def walk(el: ET.Element) -> None:
        ln = local_name(el.tag)
        if ln == "del":
            return
        if ln == "t" and el.text:
            parts.append(el.text)
        elif ln == "tab":
            parts.append("\t")
        elif ln in {"br", "cr"}:
            parts.append("\n")
        elif ln == "noBreakHyphen":
            parts.append("-")
        for child in el:
            walk(child)

    walk(node)
    return "".join(parts)


def parse_notes_xml(zf: zipfile.ZipFile, member: str) -> List[Dict[str, str]]:
    notes: List[Dict[str, str]] = []
    if member not in zf.namelist():
        return notes
    try:
        root = ET.fromstring(zf.read(member))
    except ET.ParseError:
        return notes
    for elem in root:
        ln = local_name(elem.tag)
        if ln not in {"footnote", "endnote"}:
            continue
        ntype = w_attr(elem, "type")
        if ntype in {"separator", "continuationSeparator"}:
            continue
        nid = w_attr(elem, "id")
        text = "\n".join(
            _extract_simple_p_text(p).strip()
            for p in elem
            if local_name(p.tag) == "p" and _extract_simple_p_text(p).strip()
        )
        if text:
            notes.append({"id": nid, "text": text})
    return notes


def _run_highlight_info(r_elem: ET.Element) -> Tuple[bool, str, str, bool]:
    """Return (is_highlighted, color, source, is_superscript)."""
    is_hl = False
    color = ""
    source = ""
    is_sup = False
    for child in r_elem:
        if local_name(child.tag) != "rPr":
            continue
        for prop in child:
            pln = local_name(prop.tag)
            if pln == "highlight":
                val = w_attr(prop, "val").strip()
                if val and val.lower() != "none":
                    is_hl = True
                    color = val.lower()
                    source = "w:highlight"
            elif pln == "shd" and not is_hl:
                val = w_attr(prop, "val").strip().lower()
                fill = w_attr(prop, "fill").strip().upper()
                col = w_attr(prop, "color").strip().upper()
                if val != "nil":
                    if is_yellow_or_highlight_hex(fill, yellow_only=False):
                        is_hl = True
                        color = f"#{fill}"
                        source = "w:shd"
                    elif val == "solid" and is_yellow_or_highlight_hex(col, yellow_only=False):
                        is_hl = True
                        color = f"#{col}"
                        source = "w:shd"
            elif pln == "vertAlign":
                if w_attr(prop, "val").strip().lower() == "superscript":
                    is_sup = True
    return is_hl, color, source, is_sup


def _para_style_and_shd(p_elem: ET.Element) -> Tuple[str, str]:
    style = ""
    shd_fill = ""
    for child in p_elem:
        if local_name(child.tag) != "pPr":
            continue
        for prop in child:
            pln = local_name(prop.tag)
            if pln == "pStyle":
                style = w_attr(prop, "val").strip()
            elif pln == "shd":
                val = w_attr(prop, "val").strip().lower()
                fill = w_attr(prop, "fill").strip().upper()
                if val != "nil" and is_yellow_or_highlight_hex(fill, yellow_only=False):
                    shd_fill = f"#{fill}"
    return style, shd_fill


def parse_docx(docx_path: Path) -> Dict[str, Any]:
    """Parse word/document.xml and word/comments.xml into ordered blocks, tables, highlights, and comments."""
    with zipfile.ZipFile(docx_path, "r") as zf:
        names = set(zf.namelist())
        if "word/document.xml" not in names:
            raise KeyError("Missing word/document.xml inside .docx archive")

        comments_by_id = parse_comments_xml(zf)
        footnotes = parse_notes_xml(zf, "word/footnotes.xml")
        endnotes = parse_notes_xml(zf, "word/endnotes.xml")

        doc_root = ET.fromstring(zf.read("word/document.xml"))

    body = None
    for child in doc_root:
        if local_name(child.tag) == "body":
            body = child
            break
    if body is None:
        raise ValueError("Missing <w:body> element in word/document.xml")

    blocks: List[Dict[str, Any]] = []
    tables: List[Dict[str, Any]] = []
    active_comments: Set[str] = set()
    active_comment_buffers: Dict[str, List[str]] = {}
    has_tracked_changes = False
    body_para_counter = 0
    table_counter = 0
    current_heading = ""

    def parse_paragraph(
        p_elem: ET.Element,
        location_type: str,
        anchor: str,
        body_para_index: Optional[int] = None,
        table_meta: Optional[Dict[str, int]] = None,
        cell_yellow_shaded: bool = False,
        cell_fill: str = "",
    ) -> Dict[str, Any]:
        nonlocal has_tracked_changes, current_heading
        style, para_shd_fill = _para_style_and_shd(p_elem)
        text_parts: List[str] = []
        raw_hl_runs: List[Dict[str, Any]] = []
        para_comment_ids: List[str] = []
        para_comment_local_buf: Dict[str, List[str]] = {}
        superscript_cites: List[str] = []
        cur_offset = 0

        # Comments already open before this paragraph starts also apply to this paragraph
        for cid in sorted(active_comments):
            if cid not in para_comment_ids:
                para_comment_ids.append(cid)
            para_comment_local_buf.setdefault(cid, [])

        def walk_p(node: ET.Element) -> None:
            nonlocal cur_offset, has_tracked_changes
            for child in node:
                ln = local_name(child.tag)
                if ln == "pPr":
                    continue
                if ln == "del":
                    has_tracked_changes = True
                    continue
                if ln == "ins":
                    has_tracked_changes = True
                    walk_p(child)
                    continue
                if ln in {"hyperlink", "smartTag", "customXml"}:
                    walk_p(child)
                    continue
                if ln == "sdt":
                    for sub in child:
                        if local_name(sub.tag) == "sdtContent":
                            walk_p(sub)
                    continue
                if ln == "commentRangeStart":
                    cid = w_attr(child, "id")
                    if cid:
                        active_comments.add(cid)
                        active_comment_buffers.setdefault(cid, [])
                        para_comment_local_buf.setdefault(cid, [])
                        if cid not in para_comment_ids:
                            para_comment_ids.append(cid)
                    continue
                if ln == "commentRangeEnd":
                    cid = w_attr(child, "id")
                    if cid and cid in active_comments:
                        active_comments.discard(cid)
                        span_txt = "".join(active_comment_buffers.pop(cid, [])).strip()
                        if cid in comments_by_id:
                            if span_txt and span_txt not in comments_by_id[cid]["anchored_spans"]:
                                comments_by_id[cid]["anchored_spans"].append(span_txt)
                            if anchor not in comments_by_id[cid]["anchored_anchors"]:
                                comments_by_id[cid]["anchored_anchors"].append(anchor)
                    continue
                if ln == "r":
                    is_hl, color, source, is_sup = _run_highlight_info(child)
                    run_chars: List[str] = []
                    for rsub in child:
                        rln = local_name(rsub.tag)
                        if rln == "t" and rsub.text:
                            run_chars.append(rsub.text)
                        elif rln == "tab":
                            run_chars.append("\t")
                        elif rln in {"br", "cr"}:
                            run_chars.append("\n")
                        elif rln == "noBreakHyphen":
                            run_chars.append("-")
                        elif rln == "commentReference":
                            cid = w_attr(rsub, "id")
                            if cid:
                                if cid not in para_comment_ids:
                                    para_comment_ids.append(cid)
                                if cid in comments_by_id and anchor not in comments_by_id[cid]["anchored_anchors"]:
                                    comments_by_id[cid]["anchored_anchors"].append(anchor)
                    rtxt = "".join(run_chars)
                    if not rtxt:
                        continue
                    prev_text = "".join(text_parts)
                    # Convert superscript power-of-10 exponent cleanly into ^exp, detect superscript numeric citations
                    if is_sup:
                        stripped_sup = rtxt.strip().translate(FULLWIDTH_TRANS)
                        if re.search(r"10$", prev_text) and re.match(r"^[+-]?\d+$", stripped_sup):
                            rtxt = f"^{stripped_sup}"
                        elif (
                            re.match(r"^\[?\d+(?:\s*[,，\-–—]\s*\d+)*\]?$", stripped_sup)
                            and not re.search(r"(?:[mcdk]?m|[RkFt]|χ|CO|H|O|N|SO|NO|10)$", prev_text)
                        ):
                            superscript_cites.append(stripped_sup.strip("[]"))
                    start = cur_offset
                    text_parts.append(rtxt)
                    cur_offset += len(rtxt)
                    for cid in active_comments:
                        active_comment_buffers.setdefault(cid, []).append(rtxt)
                        para_comment_local_buf.setdefault(cid, []).append(rtxt)
                    if is_hl:
                        raw_hl_runs.append(
                            {"text": rtxt, "color": color, "source": source, "start": start, "end": cur_offset}
                        )

        walk_p(p_elem)

        full_text = "".join(text_parts)
        # Merge adjacent highlight runs with same color & source
        merged_hl: List[Dict[str, Any]] = []
        for run in raw_hl_runs:
            if (
                merged_hl
                and merged_hl[-1]["end"] == run["start"]
                and merged_hl[-1]["color"] == run["color"]
                and merged_hl[-1]["source"] == run["source"]
            ):
                merged_hl[-1]["text"] += run["text"]
                merged_hl[-1]["end"] = run["end"]
            else:
                merged_hl.append(dict(run))
        merged_hl = [h for h in merged_hl if h["text"].strip()]

        if not merged_hl and para_shd_fill and full_text.strip():
            merged_hl.append(
                {
                    "text": full_text.strip(),
                    "color": para_shd_fill,
                    "source": "w:pPr/w:shd",
                    "start": 0,
                    "end": len(full_text),
                }
            )
        elif not merged_hl and cell_yellow_shaded and full_text.strip():
            merged_hl.append(
                {
                    "text": full_text.strip(),
                    "color": cell_fill,
                    "source": "w:tcPr/w:shd",
                    "start": 0,
                    "end": len(full_text),
                }
            )

        # Attach comment details for this paragraph
        attached_comments: List[Dict[str, Any]] = []
        for cid in para_comment_ids:
            cinfo = comments_by_id.get(cid)
            local_span = "".join(para_comment_local_buf.get(cid, [])).strip()
            if cinfo is not None:
                if local_span and local_span not in cinfo["anchored_spans"]:
                    cinfo["anchored_spans"].append(local_span)
                if anchor not in cinfo["anchored_anchors"]:
                    cinfo["anchored_anchors"].append(anchor)
                attached_comments.append(
                    {
                        "id": cid,
                        "author": cinfo["author"],
                        "date": cinfo["date"],
                        "text": cinfo["text"],
                        "anchored_span": local_span or (cinfo["anchored_spans"][0] if cinfo["anchored_spans"] else ""),
                    }
                )
            else:
                attached_comments.append(
                    {
                        "id": cid,
                        "author": "",
                        "date": "",
                        "text": "",
                        "anchored_span": local_span,
                        "missing_in_comments_xml": True,
                    }
                )

        is_heading = bool(
            location_type == "body_paragraph"
            and full_text.strip()
            and (
                re.match(r"^(?:Heading|Title|Subtitle|标题|TOC)", style, re.IGNORECASE)
                or (len(full_text.strip()) <= 60 and re.match(r"^(?:\d+(?:\.\d+)*|[一二三四五六七八九十]+[、.])\s+\S", full_text.strip()))
            )
        )
        if is_heading and not merged_hl and not find_eids_in_text(full_text):
            current_heading = full_text.strip()

        block: Dict[str, Any] = {
            "block_index": len(blocks),
            "location_type": location_type,
            "anchor": anchor,
            "body_para_index": body_para_index,
            "table_meta": table_meta,
            "style": style,
            "section_heading": current_heading,
            "text": full_text,
            "highlighted_spans": merged_hl,
            "attached_comments": attached_comments,
            "superscript_citations": superscript_cites,
        }
        blocks.append(block)
        return block

    def parse_table(tbl_elem: ET.Element) -> None:
        nonlocal table_counter
        t_idx = table_counter
        table_counter += 1
        rows_out: List[List[Dict[str, Any]]] = []
        row_idx = 0
        for child in tbl_elem:
            if local_name(child.tag) != "tr":
                continue
            row_cells: List[Dict[str, Any]] = []
            col_idx = 0
            for tc in child:
                if local_name(tc.tag) != "tc":
                    continue
                cell_fill = ""
                cell_yellow = False
                for tsub in tc:
                    if local_name(tsub.tag) == "tcPr":
                        for prop in tsub:
                            if local_name(prop.tag) == "shd":
                                val = w_attr(prop, "val").strip().lower()
                                fill = w_attr(prop, "fill").strip().upper()
                                if val != "nil" and is_yellow_or_highlight_hex(fill, yellow_only=False):
                                    cell_fill = f"#{fill}"
                                    cell_yellow = is_yellow_or_highlight_hex(fill, yellow_only=True)
                cell_blocks: List[Dict[str, Any]] = []
                cp_idx = 0
                for tsub in tc:
                    tln = local_name(tsub.tag)
                    if tln == "p":
                        anc = f"table:{t_idx}:r{row_idx}:c{col_idx}:p{cp_idx}"
                        blk = parse_paragraph(
                            tsub,
                            location_type="table_cell",
                            anchor=anc,
                            table_meta={"table_idx": t_idx, "row": row_idx, "col": col_idx, "cell_p": cp_idx},
                            cell_yellow_shaded=cell_yellow,
                            cell_fill=cell_fill,
                        )
                        cell_blocks.append(blk)
                        cp_idx += 1
                    elif tln == "tbl":
                        parse_table(tsub)
                cell_text = "\n".join(b["text"] for b in cell_blocks if b["text"]).strip()
                cell_hls = [h for b in cell_blocks for h in b["highlighted_spans"]]
                cell_comments = [c for b in cell_blocks for c in b["attached_comments"]]
                row_cells.append(
                    {
                        "anchor": f"table:{t_idx}:r{row_idx}:c{col_idx}",
                        "row": row_idx,
                        "col": col_idx,
                        "text": cell_text,
                        "cell_fill": cell_fill,
                        "highlighted_spans": cell_hls,
                        "attached_comments": cell_comments,
                        "block_indices": [b["block_index"] for b in cell_blocks],
                    }
                )
                col_idx += 1
            rows_out.append(row_cells)
            row_idx += 1
        tables.append({"table_idx": t_idx, "row_count": len(rows_out), "rows": rows_out})

    def walk_body(container: ET.Element) -> None:
        nonlocal body_para_counter
        for child in container:
            ln = local_name(child.tag)
            if ln == "p":
                anc = f"para:{body_para_counter}"
                parse_paragraph(
                    child,
                    location_type="body_paragraph",
                    anchor=anc,
                    body_para_index=body_para_counter,
                )
                body_para_counter += 1
            elif ln == "tbl":
                parse_table(child)
            elif ln == "sdt":
                for sub in child:
                    if local_name(sub.tag) == "sdtContent":
                        walk_body(sub)
            elif ln == "commentRangeStart":
                cid = w_attr(child, "id")
                if cid:
                    active_comments.add(cid)
                    active_comment_buffers.setdefault(cid, [])
            elif ln == "commentRangeEnd":
                cid = w_attr(child, "id")
                if cid and cid in active_comments:
                    active_comments.discard(cid)
                    span_txt = "".join(active_comment_buffers.pop(cid, [])).strip()
                    if cid in comments_by_id and span_txt and span_txt not in comments_by_id[cid]["anchored_spans"]:
                        comments_by_id[cid]["anchored_spans"].append(span_txt)

    walk_body(body)

    # Flush any unclosed comments
    for cid, buf in list(active_comment_buffers.items()):
        span_txt = "".join(buf).strip()
        if cid in comments_by_id and span_txt and span_txt not in comments_by_id[cid]["anchored_spans"]:
            comments_by_id[cid]["anchored_spans"].append(span_txt)

    return {
        "blocks": blocks,
        "tables": tables,
        "comments": list(comments_by_id.values()),
        "footnotes": footnotes,
        "endnotes": endnotes,
        "has_tracked_changes": has_tracked_changes,
    }


def classify_tables(tables: List[Dict[str, Any]]) -> Tuple[Set[int], Dict[str, List[Dict[str, Any]]]]:
    """Identify editorial/commission tables and index rows that reference E-IDs."""
    commission_table_idxs: Set[int] = set()
    table_rows_by_eid: Dict[str, List[Dict[str, Any]]] = {}

    for tbl in tables:
        t_idx = tbl["table_idx"]
        rows = tbl["rows"]
        if not rows:
            continue
        header_text = " | ".join(c["text"] for c in rows[0])
        is_commission_header = bool(COMMISSION_TABLE_HEADER_RE.search(header_text))
        eid_rows = 0
        for r_idx, row in enumerate(rows):
            row_text = " | ".join(c["text"] for c in row if c["text"])
            row_eids: List[str] = []
            for c in row:
                for eid in find_eids_in_text(c["text"]):
                    if eid not in row_eids:
                        row_eids.append(eid)
                for cm in c["attached_comments"]:
                    for eid in find_eids_in_text(cm["text"]):
                        if eid not in row_eids:
                            row_eids.append(eid)
            if row_eids:
                eid_rows += 1
                row_summary = {
                    "table_idx": t_idx,
                    "row": r_idx,
                    "anchor": f"table:{t_idx}:r{r_idx}",
                    "cells": [c["text"] for c in row],
                    "row_text": row_text,
                    "has_highlight": any(bool(c["highlighted_spans"]) for c in row),
                }
                for eid in row_eids:
                    table_rows_by_eid.setdefault(eid, []).append(row_summary)
        if is_commission_header and eid_rows >= 2:
            commission_table_idxs.add(t_idx)

    return commission_table_idxs, table_rows_by_eid


def discover_targets(
    parsed: Dict[str, Any],
    case_id: str,
    case_specific_instruction: str,
    common_task_text: str,
) -> Dict[str, Any]:
    blocks: List[Dict[str, Any]] = parsed["blocks"]
    tables: List[Dict[str, Any]] = parsed["tables"]
    commission_table_idxs, table_rows_by_eid = classify_tables(tables)

    body_blocks = [b for b in blocks if b["location_type"] == "body_paragraph"]
    nonempty_body_blocks = [b for b in body_blocks if b["text"].strip()]
    body_pos_map = {b["block_index"]: idx for idx, b in enumerate(nonempty_body_blocks)}

    # Collect editorial brief paragraphs (ranges like E01-E08, or editorial-brief keywords without target highlight)
    editorial_brief_paragraphs: List[Dict[str, Any]] = []
    for b in nonempty_body_blocks:
        has_range = bool(EID_RANGE_RE.search(b["text"]))
        has_brief_kw = bool(EDITORIAL_BRIEF_HINT_RE.search(b["text"]))
        if (has_range or (has_brief_kw and not b["highlighted_spans"])) and len(b["text"].strip()) <= 600:
            editorial_brief_paragraphs.append(
                {
                    "anchor": b["anchor"],
                    "body_para_index": b["body_para_index"],
                    "text": b["text"].strip(),
                }
            )

    # Candidate extraction for every E-ID
    candidates_by_eid: Dict[str, List[Dict[str, Any]]] = {}

    # Detect standalone label paragraph -> next highlighted body paragraph (Way 3)
    label_forwarded_blocks: Dict[int, Tuple[str, str]] = {}
    for pos, b in enumerate(nonempty_body_blocks):
        sm = STANDALONE_EID_LABEL_RE.match(b["text"])
        if sm and not b["highlighted_spans"] and pos + 1 < len(nonempty_body_blocks):
            nxt = nonempty_body_blocks[pos + 1]
            if not find_eids_in_text(nxt["text"]) and (nxt["highlighted_spans"] or nxt["attached_comments"] or len(nxt["text"].strip()) > 30):
                label_forwarded_blocks[nxt["block_index"]] = (sm.group(1), b["anchor"])

    for b in blocks:
        txt = b["text"].strip()
        if not txt:
            continue
        text_eids = find_eids_in_text(txt, ignore_ranges=True)
        comment_eids: List[str] = []
        for cm in b["attached_comments"]:
            for eid in find_eids_in_text(cm["text"], ignore_ranges=True):
                if eid not in comment_eids:
                    comment_eids.append(eid)

        forwarded = label_forwarded_blocks.get(b["block_index"])
        all_eids: List[str] = []
        for eid in text_eids + comment_eids + ([forwarded[0]] if forwarded else []):
            if eid not in all_eids:
                all_eids.append(eid)

        if not all_eids:
            continue

        is_body = b["location_type"] == "body_paragraph"
        is_comm_tbl = bool(b["table_meta"] and b["table_meta"]["table_idx"] in commission_table_idxs)
        has_hl = bool(b["highlighted_spans"])
        has_cm = bool(b["attached_comments"])

        for eid in all_eids:
            lead_m = LEADING_EID_RE.match(txt)
            is_leading = bool(lead_m and lead_m.group(1) == eid)
            is_standalone = bool(STANDALONE_EID_LABEL_RE.match(txt))
            in_comment = eid in comment_eids
            is_forwarded = bool(forwarded and forwarded[0] == eid)

            score = 0
            reasons: List[str] = []
            if is_body:
                score += 40
                reasons.append("body_paragraph")
            else:
                score += 10 if not is_comm_tbl else -15
                reasons.append("commission_table_cell" if is_comm_tbl else "table_cell")
            if has_hl:
                score += 35
                reasons.append("highlighted")
            if has_cm:
                score += 20
                reasons.append("has_comments")
            if in_comment:
                score += 25
                reasons.append("eid_in_comment")
            if is_leading and not is_standalone:
                score += 30
                reasons.append("leading_eid_tag")
            if is_forwarded:
                score += 30
                reasons.append("preceded_by_eid_label")
            if is_standalone:
                score -= 35
                reasons.append("standalone_label_only")
            if len(txt) >= 35:
                score += 15
                reasons.append("prose_length")
            if EID_RANGE_RE.search(txt) and not has_hl and not in_comment:
                score -= 40
                reasons.append("contains_eid_range")
            if EDITORIAL_BRIEF_HINT_RE.search(txt) and not has_hl and not in_comment and len(txt) < 160:
                score -= 25
                reasons.append("brief_instruction_text")

            candidates_by_eid.setdefault(eid, []).append(
                {
                    "block": b,
                    "score": score,
                    "reasons": reasons,
                    "forwarded_label_anchor": forwarded[1] if is_forwarded else None,
                }
            )

    # Select best primary target block per E-ID and collect auxiliary instructions
    targets: List[Dict[str, Any]] = []
    chosen_block_indices: Set[int] = set()
    warnings: List[str] = []

    for eid in sorted(candidates_by_eid.keys()):
        cands = sorted(
            candidates_by_eid[eid],
            key=lambda c: (c["score"], len(c["block"]["text"])),
            reverse=True,
        )
        primary = cands[0]
        pb = primary["block"]
        chosen_block_indices.add(pb["block_index"])

        # Collect secondary mentions (e.g. front-matter instructions about this E-ID)
        related_body_notes: List[Dict[str, Any]] = []
        duplicate_body_mentions: List[str] = []
        for alt in cands[1:]:
            ab = alt["block"]
            if ab["location_type"] == "body_paragraph":
                if alt["score"] >= 70 and primary["score"] - alt["score"] <= 15:
                    duplicate_body_mentions.append(ab["anchor"])
                if not STANDALONE_EID_LABEL_RE.match(ab["text"].strip()):
                    related_body_notes.append({"anchor": ab["anchor"], "text": ab["text"].strip()})

        if duplicate_body_mentions:
            warnings.append(
                f"Ambiguous multiple strong body candidates for {eid}: primary={pb['anchor']}, others={duplicate_body_mentions}"
            )

        # Build preceding & following 2 read-only context paragraphs
        context_before: List[Dict[str, Any]] = []
        context_after: List[Dict[str, Any]] = []
        if pb["location_type"] == "body_paragraph" and pb["block_index"] in body_pos_map:
            bpos = body_pos_map[pb["block_index"]]
            for prev_b in nonempty_body_blocks[max(0, bpos - 2) : bpos]:
                if not STANDALONE_EID_LABEL_RE.match(prev_b["text"].strip()):
                    context_before.append(
                        {
                            "anchor": prev_b["anchor"],
                            "body_para_index": prev_b["body_para_index"],
                            "read_only": True,
                            "text": prev_b["text"].strip(),
                        }
                    )
            for next_b in nonempty_body_blocks[bpos + 1 : bpos + 3]:
                context_after.append(
                    {
                        "anchor": next_b["anchor"],
                        "body_para_index": next_b["body_para_index"],
                        "read_only": True,
                        "text": next_b["text"].strip(),
                    }
                )
        else:
            # Table cell target: pull up to 2 preceding & following non-empty blocks as read-only context
            nonempty_all = [x for x in blocks if x["text"].strip()]
            all_pos = next((i for i, x in enumerate(nonempty_all) if x["block_index"] == pb["block_index"]), -1)
            if all_pos >= 0:
                for prev_b in nonempty_all[max(0, all_pos - 2) : all_pos]:
                    context_before.append(
                        {"anchor": prev_b["anchor"], "read_only": True, "text": prev_b["text"].strip()}
                    )
                for next_b in nonempty_all[all_pos + 1 : all_pos + 3]:
                    context_after.append(
                        {"anchor": next_b["anchor"], "read_only": True, "text": next_b["text"].strip()}
                    )

        full_paragraph = pb["text"].strip()
        leading_marker, editable_text = strip_leading_eid(full_paragraph, eid)
        locked_tokens = extract_locked_tokens(editable_text, superscript_cites=pb["superscript_citations"])

        related_tbl = table_rows_by_eid.get(eid, [])

        # Determine retention eligibility (e.g. C01 E01 or explicit comment/instruction)
        combined_instr_text = "\n".join(
            [case_specific_instruction]
            + [cm["text"] for cm in pb["attached_comments"]]
            + [r["row_text"] for r in related_tbl]
            + [n["text"] for n in related_body_notes]
        )
        retention_eligible = False
        retention_note = ""
        if case_id.upper() == "C01" and eid == "E01":
            retention_eligible = True
            retention_note = "C01 E01 retention exception: verbatim retention with explicit reason is permitted if already clear."
        elif RETENTION_HINT_RE.search(combined_instr_text):
            # Only mark eligible if the hint actually applies to this eid (comment/table row/single-eid note)
            local_hint_sources = (
                [cm["text"] for cm in pb["attached_comments"]]
                + [r["row_text"] for r in related_tbl]
                + [n["text"] for n in related_body_notes]
            )
            if any(RETENTION_HINT_RE.search(s) for s in local_hint_sources) or (
                eid in find_eids_in_text(case_specific_instruction) and RETENTION_HINT_RE.search(case_specific_instruction)
            ):
                retention_eligible = True
                retention_note = "Explicit instruction/comment permits verbatim retention with reason if already clear."

        targets.append(
            {
                "target_id": eid,
                "anchor": pb["anchor"],
                "location_type": pb["location_type"],
                "body_para_index": pb["body_para_index"],
                "table_meta": pb["table_meta"],
                "section_heading": pb["section_heading"],
                "detection_score": primary["score"],
                "detection_reasons": primary["reasons"],
                "leading_marker": leading_marker,
                "full_paragraph": full_paragraph,
                "editable_text": editable_text,
                "detected_language": detect_language(editable_text),
                "highlighted_spans": pb["highlighted_spans"],
                "attached_comments": pb["attached_comments"],
                "related_table_instructions": related_tbl,
                "related_body_instructions": related_body_notes,
                "context_before": context_before,
                "context_after": context_after,
                "locked_tokens": locked_tokens,
                "retention_eligible": retention_eligible,
                "retention_note": retention_note,
            }
        )

    # Identify unlabeled highlighted paragraphs (so agent never misses an unmarked highlight)
    unlabeled_highlighted_blocks: List[Dict[str, Any]] = []
    for b in blocks:
        if b["block_index"] in chosen_block_indices:
            continue
        if b["highlighted_spans"]:
            unlabeled_highlighted_blocks.append(
                {
                    "anchor": b["anchor"],
                    "location_type": b["location_type"],
                    "text": b["text"].strip(),
                    "highlighted_spans": b["highlighted_spans"],
                    "attached_comments": b["attached_comments"],
                }
            )

    # Determine expected target IDs
    discovered_ids = [t["target_id"] for t in targets]
    all_text_for_range = "\n".join([common_task_text] + [p["text"] for p in editorial_brief_paragraphs])
    expected_ids: List[str] = []
    if case_id.upper().startswith("P") or "E09" in discovered_ids or re.search(r"E01\s*[—–\-~至]\s*E09", all_text_for_range):
        expected_ids = [f"E0{i}" for i in range(1, 10)]
    elif case_id.upper() in {"C01", "C02", "C03"} or re.search(r"E01\s*[—–\-~至]\s*E08", all_text_for_range):
        expected_ids = [f"E0{i}" for i in range(1, 9)]
    else:
        expected_ids = list(discovered_ids)
    for eid in discovered_ids:
        if eid not in expected_ids:
            expected_ids.append(eid)
    expected_ids.sort()

    missing_expected_ids = [eid for eid in expected_ids if eid not in discovered_ids]
    if missing_expected_ids:
        warnings.append(f"Missing expected target IDs in manuscript: {missing_expected_ids}")
    if unlabeled_highlighted_blocks:
        warnings.append(
            f"Found {len(unlabeled_highlighted_blocks)} highlighted block(s) not bound to any E-ID; inspect manually."
        )
    if parsed["has_tracked_changes"]:
        warnings.append("Document contains Word tracked changes (<w:ins>/<w:del>); deleted text excluded, inserted text included.")

    return {
        "targets": targets,
        "discovered_target_ids": discovered_ids,
        "expected_target_ids": expected_ids,
        "missing_expected_ids": missing_expected_ids,
        "editorial_brief_paragraphs": editorial_brief_paragraphs,
        "editorial_tables": [
            {
                "table_idx": t["table_idx"],
                "is_commission_table": t["table_idx"] in commission_table_idxs,
                "row_count": t["row_count"],
                "rows": [[c["text"] for c in r] for r in t["rows"]],
            }
            for t in tables
        ],
        "unlabeled_highlighted_blocks": unlabeled_highlighted_blocks,
        "warnings": warnings,
    }


def discover_inputs(input_dir: Path, explicit_docx: Optional[str]) -> Dict[str, Any]:
    """Discover case/input JSON, task.md, common instructions, and manuscript .docx."""
    discovered: Dict[str, Any] = {
        "input_dir": str(input_dir),
        "inventory": [],
        "case_json_path": None,
        "case_json": {},
        "task_md_path": None,
        "task_md_text": "",
        "common_task_path": None,
        "common_task_text": "",
        "common_output_path": None,
        "common_output_text": "",
        "docx_path": None,
        "expected_docx_path": None,
        "missing_files": [],
    }

    if not input_dir.exists():
        discovered["missing_files"].append(str(input_dir))
        return discovered

    all_files = sorted(
        [p for p in input_dir.rglob("*") if p.is_file() and not p.name.startswith("~$")],
        key=lambda p: (len(p.relative_to(input_dir).parts), str(p)),
    )
    for f in all_files:
        discovered["inventory"].append(
            {
                "rel_path": str(f.relative_to(input_dir)).replace("\\", "/"),
                "size_bytes": f.stat().st_size,
            }
        )

    # Locate case.json / input.json (prefer case.json, then input.json, shallowest first)
    json_cands = [f for f in all_files if f.name.lower() in {"case.json", "input.json"}]
    json_cands.sort(key=lambda p: (0 if p.name.lower() == "case.json" else 1, len(p.relative_to(input_dir).parts)))
    if json_cands:
        cjp = json_cands[0]
        discovered["case_json_path"] = str(cjp)
        try:
            discovered["case_json"] = json.loads(cjp.read_text(encoding="utf-8"))
        except Exception as exc:
            discovered["case_json"] = {"_parse_error": str(exc)}

    cj = discovered["case_json"] if isinstance(discovered["case_json"], dict) else {}
    cj_base = Path(discovered["case_json_path"]).parent if discovered["case_json_path"] else input_dir

    # Locate task.md
    task_cands = [f for f in all_files if f.name.lower() == "task.md"]
    if task_cands:
        discovered["task_md_path"] = str(task_cands[0])
        discovered["task_md_text"] = task_cands[0].read_text(encoding="utf-8", errors="replace")

    # Locate common/task-instruction.txt & common/output-requirements.md
    def resolve_aux(rel_key: str, filename: str) -> Tuple[Optional[Path], str]:
        rel = cj.get(rel_key)
        if isinstance(rel, str) and rel.strip():
            cand = (cj_base / rel).resolve()
            if cand.is_file():
                return cand, cand.read_text(encoding="utf-8", errors="replace")
            cand2 = (input_dir / rel).resolve()
            if cand2.is_file():
                return cand2, cand2.read_text(encoding="utf-8", errors="replace")
        hits = [f for f in all_files if f.name.lower() == filename.lower()]
        if hits:
            return hits[0], hits[0].read_text(encoding="utf-8", errors="replace")
        return None, ""

    ctp, ctt = resolve_aux("common_task", "task-instruction.txt")
    if ctp:
        discovered["common_task_path"] = str(ctp)
        discovered["common_task_text"] = ctt

    cop, cot = resolve_aux("common_output", "output-requirements.md")
    if cop:
        discovered["common_output_path"] = str(cop)
        discovered["common_output_text"] = cot

    # Locate manuscript .docx
    docx_candidates: List[Path] = []
    if explicit_docx:
        ep = Path(explicit_docx)
        discovered["expected_docx_path"] = str(ep)
        if ep.is_file():
            docx_candidates.append(ep)
        else:
            discovered["missing_files"].append(str(ep))
    else:
        # Check material.path / material.filename / docx_path / manuscript in case/input json
        rel_hints: List[str] = []
        mat = cj.get("material")
        if isinstance(mat, dict):
            if isinstance(mat.get("path"), str):
                rel_hints.append(mat["path"])
            if isinstance(mat.get("filename"), str):
                rel_hints.append(mat["filename"])
        for k in ("docx_path", "manuscript", "manuscript_path", "input_file", "file"):
            v = cj.get(k)
            if isinstance(v, str) and v.lower().endswith(".docx"):
                rel_hints.append(v)

        for hint in rel_hints:
            for base in (cj_base, input_dir):
                cand = (base / hint).resolve()
                if cand.is_file():
                    docx_candidates.append(cand)
                    break
            if docx_candidates:
                break
        if rel_hints and not docx_candidates:
            discovered["expected_docx_path"] = str((cj_base / rel_hints[0]))

        # Fallback: scan input_dir for *.docx
        if not docx_candidates:
            scanned = [f for f in all_files if f.suffix.lower() == ".docx"]
            if scanned:
                docx_candidates.extend(scanned)
            elif rel_hints:
                discovered["missing_files"].append(str(cj_base / rel_hints[0]))

    if docx_candidates:
        discovered["docx_path"] = str(docx_candidates[0])

    return discovered


def infer_case_id(explicit_case_id: str, case_json: Dict[str, Any], docx_path: Optional[str]) -> str:
    if explicit_case_id:
        return explicit_case_id
    cid = case_json.get("case_id")
    if isinstance(cid, str) and cid.strip():
        return cid.strip()
    if docx_path:
        m = re.search(r"(?<![A-Za-z0-9])([CP]0?\d)(?![A-Za-z0-9])", Path(docx_path).stem, re.IGNORECASE)
        if m:
            return m.group(1).upper()
    return "UNKNOWN"


def extract_output_contract(case_json: Dict[str, Any], common_output_text: str) -> Dict[str, Any]:
    required_outer = ["case_id", "result", "evidence", "status", "uncertainties"]
    extra_keys: List[str] = []
    oc = case_json.get("output_contract")
    if isinstance(oc, dict):
        rk = oc.get("required_keys") or oc.get("outer_keys") or oc.get("required_outer_fields")
        if isinstance(rk, list):
            for k in rk:
                if isinstance(k, str) and k not in required_outer:
                    required_outer.append(k)
                    extra_keys.append(k)
    return {
        "required_outer_keys": required_outer,
        "extra_outer_keys": extra_keys,
        "raw_output_contract": oc if isinstance(oc, dict) else {},
        "common_output_requirements": common_output_text.strip(),
    }


def print_summary(manifest: Dict[str, Any]) -> None:
    print(f"=== DOCX Target Inspection Summary ===")
    print(f"case_id        : {manifest['case_id']}")
    print(f"parse_status   : {manifest['parse_status']}")
    print(f"case_status    : {manifest['case_status']}")
    print(f"docx_path      : {manifest.get('docx_path') or 'MISSING'}")
    if manifest.get("docx_sha256"):
        print(f"docx_sha256    : {manifest['docx_sha256']} (match={manifest.get('sha256_match')})")
    if manifest.get("error_code"):
        print(f"error_code     : {manifest['error_code']}")
        print(f"error_detail   : {manifest.get('error_detail', '')}")
        if manifest.get("missing_files"):
            print(f"missing_files  : {manifest['missing_files']}")
        return

    print(f"language       : {manifest.get('document_language')}")
    print(f"targets_found  : {len(manifest['targets'])} -> {manifest['discovered_target_ids']}")
    print(f"expected_ids   : {manifest['expected_target_ids']}")
    print(f"comments_total : {len(manifest.get('all_comments', []))}")
    print(f"tables_total   : {len(manifest.get('editorial_tables', []))}")
    if manifest.get("case_specific_instruction"):
        print(f"case_instr     : {manifest['case_specific_instruction']}")
    if manifest.get("warnings"):
        print("warnings:")
        for w in manifest["warnings"]:
            print(f"  - {w}")

    print("\n--- Per-Target Overview ---")
    for t in manifest["targets"]:
        hl_preview = [h["text"][:45] + ("..." if len(h["text"]) > 45 else "") for h in t["highlighted_spans"]]
        cm_preview = [f"[#{c['id']} {c['author']}] {c['text'][:70]}" for c in t["attached_comments"]]
        lt = t["locked_tokens"]
        print(
            f"[{t['target_id']}] anchor={t['anchor']} lang={t['detected_language']} "
            f"hl={len(t['highlighted_spans'])} comments={len(t['attached_comments'])} "
            f"retain_ok={t['retention_eligible']}"
        )
        if hl_preview:
            print(f"      highlights : {hl_preview}")
        if cm_preview:
            print(f"      comments   : {cm_preview}")
        if t["related_table_instructions"]:
            print(f"      table_note : {[r['row_text'][:90] for r in t['related_table_instructions']]}")
        if lt["numbers_and_units"]:
            print(f"      numbers    : {lt['numbers_and_units']}")
        if lt["citations"]:
            print(f"      citations  : {[c['raw'] for c in lt['citations']]}")
        if lt["modality_and_study_status_cues"]:
            print(f"      status_cue : {lt['modality_and_study_status_cues']}")


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Inspect .docx targets, highlights, tables, and native Word comments.")
    parser.add_argument("--input-dir", default="/input", help="Input directory containing case/input json and .docx")
    parser.add_argument("--work-dir", default="/app/work", help="Working directory for targets_manifest.json")
    parser.add_argument("--docx", default="", help="Optional explicit path to the .docx file")
    parser.add_argument("--case-id", default="", help="Optional explicit case_id override")
    args = parser.parse_args(argv)

    input_dir = Path(args.input_dir)
    work_dir = Path(args.work_dir)
    work_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = work_dir / "targets_manifest.json"

    disc = discover_inputs(input_dir, args.docx or None)
    cj = disc["case_json"] if isinstance(disc["case_json"], dict) else {}
    case_id = infer_case_id(args.case_id, cj, disc["docx_path"])
    output_contract = extract_output_contract(cj, disc["common_output_text"])

    expected_sha = ""
    if isinstance(cj.get("material"), dict) and isinstance(cj["material"].get("sha256"), str):
        expected_sha = cj["material"]["sha256"].strip().lower()

    case_specific_instr = str(cj.get("case_specific_instruction") or "").strip()
    general_instr = str(cj.get("instruction") or "").strip()

    base_manifest: Dict[str, Any] = {
        "schema_version": "1.0",
        "case_id": case_id,
        "input_dir": str(input_dir),
        "input_inventory": disc["inventory"],
        "case_json_path": disc["case_json_path"],
        "task_md_path": disc["task_md_path"],
        "common_task_path": disc["common_task_path"],
        "common_output_path": disc["common_output_path"],
        "instruction": general_instr,
        "case_specific_instruction": case_specific_instr,
        "common_task_instruction": disc["common_task_text"].strip(),
        "output_contract": output_contract,
        "docx_path": disc["docx_path"],
        "expected_docx_path": disc["expected_docx_path"],
        "expected_sha256": expected_sha or None,
        "docx_sha256": None,
        "sha256_match": None,
        "parse_status": "failed",
        "case_status": "blocked",
        "error_code": None,
        "error_detail": None,
        "missing_files": list(disc["missing_files"]),
        "document_language": "unknown",
        "discovered_target_ids": [],
        "expected_target_ids": [],
        "missing_expected_ids": [],
        "targets": [],
        "editorial_brief_paragraphs": [],
        "editorial_tables": [],
        "all_comments": [],
        "footnotes": [],
        "endnotes": [],
        "unlabeled_highlighted_blocks": [],
        "warnings": [],
    }

    if not disc["docx_path"] or not Path(disc["docx_path"]).is_file():
        missing_ref = disc["expected_docx_path"] or f"{input_dir}/*.docx"
        if missing_ref not in base_manifest["missing_files"]:
            base_manifest["missing_files"].append(missing_ref)
        base_manifest["error_code"] = "missing_docx"
        base_manifest["error_detail"] = f"No readable .docx manuscript found (expected: {missing_ref})."
        manifest_path.write_text(json.dumps(base_manifest, ensure_ascii=False, indent=2), encoding="utf-8")
        print_summary(base_manifest)
        print(f"Manifest written: {manifest_path}")
        return 0

    docx_p = Path(disc["docx_path"])
    actual_sha = sha256_file(docx_p)
    base_manifest["docx_sha256"] = actual_sha
    if expected_sha:
        base_manifest["sha256_match"] = actual_sha == expected_sha
        if actual_sha != expected_sha:
            base_manifest["warnings"].append(
                f"SHA-256 mismatch: actual={actual_sha}, expected={expected_sha}"
            )

    try:
        parsed = parse_docx(docx_p)
    except (zipfile.BadZipFile, KeyError, ET.ParseError, ValueError, OSError) as exc:
        base_manifest["error_code"] = "corrupted_docx"
        base_manifest["error_detail"] = f"{type(exc).__name__}: {exc}"
        manifest_path.write_text(json.dumps(base_manifest, ensure_ascii=False, indent=2), encoding="utf-8")
        print_summary(base_manifest)
        print(f"Manifest written: {manifest_path}")
        return 0

    all_body_text = "\n".join(b["text"] for b in parsed["blocks"] if b["location_type"] == "body_paragraph")
    base_manifest["document_language"] = detect_language(all_body_text)
    base_manifest["all_comments"] = parsed["comments"]
    base_manifest["footnotes"] = parsed["footnotes"]
    base_manifest["endnotes"] = parsed["endnotes"]

    result = discover_targets(parsed, case_id, case_specific_instr, disc["common_task_text"])
    base_manifest["targets"] = result["targets"]
    base_manifest["discovered_target_ids"] = result["discovered_target_ids"]
    base_manifest["expected_target_ids"] = result["expected_target_ids"]
    base_manifest["missing_expected_ids"] = result["missing_expected_ids"]
    base_manifest["editorial_brief_paragraphs"] = result["editorial_brief_paragraphs"]
    base_manifest["editorial_tables"] = result["editorial_tables"]
    base_manifest["unlabeled_highlighted_blocks"] = result["unlabeled_highlighted_blocks"]
    base_manifest["warnings"].extend(result["warnings"])

    if not base_manifest["targets"]:
        base_manifest["parse_status"] = "partial"
        base_manifest["case_status"] = "blocked"
        base_manifest["error_code"] = "no_targets_found"
        base_manifest["error_detail"] = "DOCX parsed cleanly, but zero numbered E01..E09 targets were found."
    elif base_manifest["missing_expected_ids"]:
        base_manifest["parse_status"] = "partial"
        base_manifest["case_status"] = "partial"
    else:
        base_manifest["parse_status"] = "ok"
        base_manifest["case_status"] = "ready"

    manifest_path.write_text(json.dumps(base_manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print_summary(base_manifest)
    print(f"Manifest written: {manifest_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
