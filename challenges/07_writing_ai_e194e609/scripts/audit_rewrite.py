#!/usr/bin/env python3
"""Deterministic fidelity, scope, and output-contract auditor for scientific rewrites.

Audits `/app/output/result.json` against `/app/work/targets_manifest.json` using
pure Python stdlib with zero external dependencies.

Usage:
  PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/audit_rewrite.py \
      --manifest /app/work/targets_manifest.json \
      --result /app/output/result.json \
      [--output-report /app/work/audit_report.json] \
      [--strict]
"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse
import json
import re
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

EID_RE = re.compile(r"^(E0[1-9]|E[1-9]\d)$")
EID_INLINE_RE = re.compile(r"(?<![A-Za-z0-9])(E0[1-9]|E[1-9]\d)(?![A-Za-z0-9])")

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

# Placeholders forbidden anywhere in output JSON
PLACEHOLDER_PATTERNS: List[Tuple[str, re.Pattern[str]]] = [
    ("todo_tbd", re.compile(r"(?<![A-Za-z0-9_])(?:TBD|TODO|FIXME|XXX|PLACEHOLDER)(?![A-Za-z0-9_])", re.IGNORECASE)),
    ("angle_placeholder", re.compile(r"<(?:待填|待补|替换|replace|fill|insert|your\s+[^>]+|\.\.\.)[^>]*>", re.IGNORECASE)),
    ("bracket_placeholder", re.compile(r"\[(?:copy\s+exact|insert\s+|placeholder|待填|待补|\.\.\.)[^\]]*\]", re.IGNORECASE)),
    ("bare_ellipsis", re.compile(r"^\s*(?:\.\.\.|……)\s*$")),
]

# Blatant meta-commentary prefixes inside paste-ready replacement text
META_COMMENTARY_HARD_RE = re.compile(
    r"^\s*(?:改写稿|替换稿|修改稿|修改后|建议改为|改写建议|备选方案|方案\s*[12一二]|"
    r"Revised(?:\s+text)?|Replacement(?:\s+text)?|Suggested\s+rewrite|Option\s*[12]|Alternative\s*[12]|"
    r"Here\s+is\s+(?:the\s+)?(?:revised|rewritten|replacement))\s*[:：]",
    re.IGNORECASE,
)
META_COMMENTARY_SOFT_RE = re.compile(
    r"(?:^\s*(?:说明|注|修改说明|改写理由|Note|Explanation|Rationale)\s*[:：]|"
    r"(?:^|\n)\s*[-*]\s*(?:改写|替换|说明|保留理由|Option|Alternative)\s*[:：])",
    re.IGNORECASE,
)

# Citations
BRACKET_NUM_CITE_RE = re.compile(r"[\[\［]\s*(\d+(?:\s*[,，\-–—]\s*\d+)*)\s*[\]\］]")
CARET_NUM_CITE_RE = re.compile(r"(?<!10)\^(\d+(?:[,，\-–—]\d+)*)")
UNICODE_SUP_CITE_RE = re.compile(r"(?<![0-9A-Za-z])([¹²³⁴⁵⁶⁷⁸⁹⁰]+(?:[,，\-–—][¹²³⁴⁵⁶⁷⁸⁹⁰]+)*)")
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

# Numeric extraction
SCI_MULT_RE = re.compile(
    r"(?<![A-Za-z0-9.])([+-]?(?:\d+(?:\.\d+)?|\.\d+))\s*[x\*]\s*10\^([+-]?\d+)(?![A-Za-z0-9])"
)
POW10_RE = re.compile(r"(?<![A-Za-z0-9.])10\^([+-]?\d+)(?![A-Za-z0-9])")
SCI_E_RE = re.compile(
    r"(?<![A-Za-z0-9.])([+-]?(?:\d+(?:\.\d+)?|\.\d+))[eE]([+-]?\d+)(?![A-Za-z0-9])"
)
PLAIN_NUM_RE = re.compile(
    r"(?<![A-Za-z0-9._])([+-]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?|[+-]?\.\d+)(?:\s*(%|percent|per\s+cent))?(?![A-Za-z0-9.])",
    re.IGNORECASE,
)
ZH_PERCENT_RE = re.compile(r"百分之\s*(\d+(?:\.\d+)?)")

SMALL_INT_WORDS: Dict[str, List[str]] = {
    "1": ["一", "单", "one"],
    "2": ["二", "两", "双", "two"],
    "3": ["三", "three"],
    "4": ["四", "four"],
    "5": ["五", "five"],
    "6": ["六", "six"],
    "7": ["七", "seven"],
    "8": ["八", "eight"],
    "9": ["九", "nine"],
    "10": ["十", "ten"],
}

# Major-error modality / status / causal / negation / direction patterns
PLANNED_PROPOSED_RE = re.compile(
    r"(?:拟开展|拟采用|拟验证|拟定|拟建立|拟构建|拟使用|拟于|拟|计划开展|计划|概念方案|概念阶段|概念设计|"
    r"初步方案|初步设计|待验证|待冻结|待确定|待确认|待开展|尚未开展|未开展|未验证|尚未验证|"
    r"预期|预计|设想|后续验证|后续将|将在|有待验证|尚待验证|"
    r"\b(?:proposed?|proposing|planned|plan\s+to|plans?\s+to|conceptual|preliminary|"
    r"to\s+be\s+validated|to\s+be\s+frozen|to\s+be\s+tested|to\s+be\s+verified|to\s+be\s+confirmed|"
    r"awaiting\s+freeze|awaiting\s+validation|awaiting\s+confirmation|"
    r"not\s+yet\s+conducted|not\s+yet\s+validated|not\s+yet\s+tested|"
    r"has\s+not\s+been\s+(?:validated|tested|conducted)|have\s+not\s+been\s+(?:validated|tested|conducted)|"
    r"unvalidated|untested|remains?\s+to\s+be|pending|"
    r"will\s+be\s+(?:tested|validated|evaluated|conducted|frozen|examined)|"
    r"research\s+proposal|study\s+proposal|design\s+proposal|intended\s+to|prospective)\b)",
    re.IGNORECASE,
)

CONSTRUCTED_HYPOTHETICAL_RE = re.compile(
    r"(?:构造示例|虚构示例|假设示例|构造的示例|设想示例|示意性示例|示例对话|示例片段|假定情形|假设情形|"
    r"\b(?:constructed\s+examples?|hypothetical\s+examples?|illustrative\s+examples?|"
    r"fabricated\s+examples?|worked\s+examples?|thought\s+experiments?|hypothetical|"
    r"constructed\s+excerpts?)\b)",
    re.IGNORECASE,
)

SELF_REPORT_RE = re.compile(
    r"(?:自述|自我报告|访谈自述|参与者自述|受访者称|\b(?:self-?reports?|self-?reported|participants?\s+reported)\b)",
    re.IGNORECASE,
)

OBSERVED_EMPIRICAL_RE = re.compile(
    r"(?:实测互动|真实观测|观测到的互动|实证互动|"
    r"\b(?:observed\s+interactions?|real\s+transcripts?|empirical\s+episodes?|observed\s+in\s+practice)\b)",
    re.IGNORECASE,
)

COMPLETED_STUDY_RE = re.compile(
    r"(?:已验证|已完成验证|已完成|已证实|已证明|实证表明|实证证实|实验证实|确证|"
    r"\b(?:has\s+been\s+validated|was\s+validated|were\s+validated|validated|"
    r"has\s+been\s+demonstrated|was\s+demonstrated|demonstrated|confirmed|proved|proven|"
    r"completed\s+study|empirical\s+findings\s+(?:confirm|show|demonstrate))\b)",
    re.IGNORECASE,
)

STRONG_CAUSAL_RE = re.compile(
    r"(?:导致|致使|证实|证明|确证|"
    r"\b(?:causes?|caused|causing|proves?|proved|proven|determines?|determined|establishes?\s+that)\b)",
    re.IGNORECASE,
)

ANY_CAUSAL_RE = re.compile(
    r"(?:导致|致使|引起|引发|造成|促使|决定|证实|证明|确证|"
    r"\b(?:causes?|caused|causing|leads?\s+to|led\s+to|results?\s+in|resulted\s+in|"
    r"drives?|drove|driven|proves?|proved|proven|determines?|determined|establishes?\s+that)\b)",
    re.IGNORECASE,
)

CORRELATIONAL_HEDGED_RE = re.compile(
    r"(?:相关|伴随|联系|关联|提示|可能|倾向于|初步表明|"
    r"\b(?:associated\s+with|correlated|correlation|linked\s+to|suggests?|indicates?|"
    r"may|might|could|consistent\s+with|appears?\s+to|tends?\s+to)\b)",
    re.IGNORECASE,
)

STRONG_NEGATION_EXCEPTION_RE = re.compile(
    r"(?:不显著|无显著|未显著|未发现|未观察到|尚未|并未|并非|例外|除外|"
    r"\b(?:no\s+significant|non-?significant|insignificant|did\s+not|do\s+not|does\s+not|"
    r"not\s+found|never|exception|except|without)\b)",
    re.IGNORECASE,
)

ANY_NEGATION_EXCEPTION_RE = re.compile(
    r"(?:不|未|无|非|没|缺|否|例外|除外|相反|反而|而非|而不是|"
    r"\b(?:not|no|non-?\w+|never|neither|nor|without|lacks?|lacked|fails?|failed|"
    r"absent|exception|except|unlike|contrary|rather\s+than|instead\s+of|however|whereas)\b)",
    re.IGNORECASE,
)

DIRECTION_PAIRS: List[Tuple[str, re.Pattern[str], re.Pattern[str]]] = [
    (
        "zh_high_low",
        re.compile(r"高于|大于|显著升高|更高"),
        re.compile(r"低于|小于|显著降低|更低"),
    ),
    (
        "zh_inc_dec",
        re.compile(r"上升|增加|升高|增长|提高"),
        re.compile(r"下降|减少|降低|减弱|缩减"),
    ),
    (
        "zh_pos_neg_corr",
        re.compile(r"正相关"),
        re.compile(r"负相关"),
    ),
    (
        "en_high_low",
        re.compile(r"\b(?:higher|greater|larger)\b", re.IGNORECASE),
        re.compile(r"\b(?:lower|smaller)\b", re.IGNORECASE),
    ),
    (
        "en_inc_dec",
        re.compile(r"\b(?:increases?|increased|increasing|rises?|rose)\b", re.IGNORECASE),
        re.compile(r"\b(?:decreases?|decreased|decreasing|declines?|declined)\b", re.IGNORECASE),
    ),
    (
        "en_pos_neg",
        re.compile(r"\bpositive(?:ly)?\s+correlat|\bpositive\s+relationship|\bpositive\s+association", re.IGNORECASE),
        re.compile(r"\bnegative(?:ly)?\s+correlat|\bnegative\s+relationship|\bnegative\s+association", re.IGNORECASE),
    ),
]

RETAINED_ACTIONS = {"retained", "retain", "keep", "kept", "unchanged", "保留", "原样保留"}
REWRITTEN_ACTIONS = {"rewritten", "rewrite", "revised", "revise", "edited", "edit", "light_edit", "改写", "轻改", "修订"}
BLOCKED_STATUSES = {"blocked", "failed", "partial", "cannot_determine", "无法判断", "失败", "部分完成", "阻塞"}

CHECKLIST_FIELD_ALIASES: Dict[str, Tuple[str, ...]] = {
    "anchor": ("anchor", "source_anchor", "location", "paragraph_anchor", "定位", "来源锚点", "段落定位"),
    "action": ("action", "edit_action", "decision", "operation", "处理方式", "操作", "修改动作"),
    "original_issue": ("original_issue", "issue", "diagnosed_issue", "editing_issue", "problem", "原问题", "诊断问题", "AI特征问题"),
    "preserved_facts": (
        "preserved_facts",
        "protected_facts",
        "preserved_propositions",
        "protected_content",
        "facts_preserved",
        "保真要点",
        "保留事实",
        "保护信息",
    ),
    "citation_check": ("citation_check", "citations_check", "attribution_check", "引文核对", "引用核查", "引文归属核对"),
    "claim_strength_check": (
        "claim_strength_check",
        "status_and_claim_check",
        "claim_check",
        "modality_check",
        "study_status_check",
        "论断力度核对",
        "研究状态核对",
        "边界核查",
    ),
    "unresolved_items": ("unresolved_items", "unresolved", "uncertainties", "open_issues", "human_review", "未决事项", "待复核项"),
}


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


def expand_ref_range(spec: str) -> List[str]:
    out: List[str] = []
    norm = spec.translate(FULLWIDTH_TRANS).translate(SUPERSCRIPT_TRANS)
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


def extract_canonical_citations(text: str, extra_manifest_cites: Sequence[Dict[str, Any]] = ()) -> Set[str]:
    keys: Set[str] = set()
    for mc in extra_manifest_cites:
        c = mc.get("canonical")
        if isinstance(c, str) and c:
            keys.add(c)

    for m in BRACKET_NUM_CITE_RE.finditer(text):
        keys.update(expand_ref_range(m.group(1)))

    for m in CARET_NUM_CITE_RE.finditer(text):
        keys.update(expand_ref_range(m.group(1)))

    for m in UNICODE_SUP_CITE_RE.finditer(text):
        # Avoid matching powers on 10 or units like m²
        prefix = text[max(0, m.start() - 3) : m.start()]
        if not re.search(r"(?:10|[mcdk]m|R|χ|CO|H|O|N)$", prefix):
            keys.update(expand_ref_range(m.group(1)))

    for m in PAREN_BLOCK_RE.finditer(text):
        inner = m.group(1)
        for seg in re.split(r"[;；]", inner):
            seg = seg.strip()
            for am in EN_AUTHOR_YEAR_RE.finditer(seg):
                first = re.split(r"[\s,&]", am.group(1).strip())[0].lower()
                if first in NON_AUTHOR_EN_WORDS:
                    continue
                for yr in re.findall(r"(?:19|20)\d{2}[a-z]?", am.group(2)):
                    keys.add(f"author_year:{first}:{yr}")
            for am in ZH_AUTHOR_YEAR_RE.finditer(seg):
                first = clean_zh_author(am.group(1))
                if not first or first.startswith(NON_AUTHOR_ZH_PREFIXES):
                    continue
                keys.add(f"author_year:{first}:{am.group(2)}")

    for m in NARRATIVE_EN_CITE_RE.finditer(text):
        first = re.split(r"[\s,&]", m.group(1).strip())[0].lower()
        if first in NON_AUTHOR_EN_WORDS:
            continue
        for yr in re.findall(r"(?:19|20)\d{2}[a-z]?", m.group(2)):
            keys.add(f"author_year:{first}:{yr}")

    for m in NARRATIVE_ZH_CITE_RE.finditer(text):
        first = clean_zh_author(m.group(1))
        if not first or first.startswith(NON_AUTHOR_ZH_PREFIXES):
            continue
        keys.add(f"author_year:{first}:{m.group(2)}")

    return keys


def _norm_decimal(val: Decimal) -> str:
    # Normalize trailing zeros and -0
    if val == 0:
        return "0"
    norm = format(val.normalize(), "f")
    if "." in norm:
        norm = norm.rstrip("0").rstrip(".")
    return norm


def _strip_citations_for_number_scan(text: str) -> str:
    s = EID_INLINE_RE.sub(" ", text)
    s = BRACKET_NUM_CITE_RE.sub(" ", s)
    s = CARET_NUM_CITE_RE.sub(" ", s)
    return s


def extract_normalized_numbers(text: str) -> Set[Tuple[str, str]]:
    """Return set of (canonical_decimal_str, kind) where kind is '%' or ''."""
    s = _strip_citations_for_number_scan(text)
    # Normalize unicode superscript powers of 10 before fullwidth/superscript translation
    s = re.sub(
        r"10([⁰¹²³⁴⁵⁶⁷⁸⁹⁻⁺]+)",
        lambda m: "10^" + m.group(1).translate(SUPERSCRIPT_TRANS),
        s,
    )
    s = s.translate(FULLWIDTH_TRANS).translate(SUBSCRIPT_TRANS)
    # Remove any remaining non-power superscript citations (already checked by citations)
    s = re.sub(r"[⁰¹²³⁴⁵⁶⁷⁸⁹⁻⁺]+", " ", s)

    results: Set[Tuple[str, str]] = set()
    consumed_spans: List[Tuple[int, int]] = []

    def overlaps(a: int, b: int) -> bool:
        return any(not (b <= ca or a >= cb) for ca, cb in consumed_spans)

    # 1. Chinese '百分之N'
    for m in ZH_PERCENT_RE.finditer(s):
        try:
            d = Decimal(m.group(1))
            results.add((_norm_decimal(d), "%"))
            consumed_spans.append((m.start(), m.end()))
        except InvalidOperation:
            pass

    # 2. M x 10^E
    for m in SCI_MULT_RE.finditer(s):
        if overlaps(m.start(), m.end()):
            continue
        try:
            base = Decimal(m.group(1))
            exp = int(m.group(2))
            val = base * (Decimal(10) ** exp)
            results.add((_norm_decimal(val), ""))
            consumed_spans.append((m.start(), m.end()))
        except (InvalidOperation, ValueError):
            pass

    # 3. Bare 10^E
    for m in POW10_RE.finditer(s):
        if overlaps(m.start(), m.end()):
            continue
        try:
            exp = int(m.group(1))
            val = Decimal(10) ** exp
            results.add((_norm_decimal(val), ""))
            consumed_spans.append((m.start(), m.end()))
        except (InvalidOperation, ValueError):
            pass

    # 4. Scientific E notation (1e-3, 2.5E4)
    for m in SCI_E_RE.finditer(s):
        if overlaps(m.start(), m.end()):
            continue
        try:
            base = Decimal(m.group(1))
            exp = int(m.group(2))
            val = base * (Decimal(10) ** exp)
            results.add((_norm_decimal(val), ""))
            consumed_spans.append((m.start(), m.end()))
        except (InvalidOperation, ValueError):
            pass

    # 5. Handle numeric ranges like '3.5-5.2' or '10%-20%' cleanly as two positive endpoints, while preserving true negatives like '-0.45'
    range_pat = re.compile(
        r"(?<![A-Za-z0-9.])(\d{1,3}(?:,\d{3})+|\d+)(?:\.(\d+))?(\s*(?:%|percent|per\s+cent))?\s*[-~]\s*"
        r"(\d{1,3}(?:,\d{3})+|\d+)(?:\.(\d+))?(\s*(?:%|percent|per\s+cent))?(?![A-Za-z0-9.])",
        re.IGNORECASE,
    )
    for m in range_pat.finditer(s):
        if overlaps(m.start(), m.end()):
            continue
        left_s = m.group(1).replace(",", "") + (f".{m.group(2)}" if m.group(2) else "")
        right_s = m.group(4).replace(",", "") + (f".{m.group(5)}" if m.group(5) else "")
        right_pct = "%" if m.group(6) else ""
        left_pct = "%" if m.group(3) else right_pct
        try:
            results.add((_norm_decimal(Decimal(left_s)), left_pct))
            results.add((_norm_decimal(Decimal(right_s)), right_pct))
            consumed_spans.append((m.start(), m.end()))
        except InvalidOperation:
            pass

    # 6. Plain numbers & decimals & percentages
    for m in PLAIN_NUM_RE.finditer(s):
        if overlaps(m.start(), m.end()):
            continue
        raw_num = m.group(1).replace(",", "")
        # Distinguish unary minus from hyphenated compound or range suffix (e.g. '10%-20%', '3-fold')
        if raw_num.startswith("-") and m.start() > 0 and (s[m.start() - 1].isalnum() or s[m.start() - 1] in "%)]）"):
            raw_num = raw_num[1:]
        pct = "%" if m.group(2) else ""
        try:
            d = Decimal(raw_num)
            results.add((_norm_decimal(d), pct))
            consumed_spans.append((m.start(), m.end()))
        except InvalidOperation:
            pass

    return results


def is_small_int_expressed_in_words(num_str: str, text: str) -> bool:
    words = SMALL_INT_WORDS.get(num_str)
    if not words:
        return False
    low = text.lower()
    for w in words:
        if w.isascii():
            if re.search(rf"\b{re.escape(w)}\b", low):
                return True
        else:
            if w in text:
                return True
    return False


def find_non_negated_matches(pat: re.Pattern[str], text: str) -> List[str]:
    hits: List[str] = []
    for m in pat.finditer(text):
        prefix = text[max(0, m.start() - 16) : m.start()].lower()
        if re.search(r"(?:未|尚未|待|并未|并非|不是|没有|不|not\s+yet|not\s+|never\s+|has\s+not\s+been|have\s+not\s+been|un)\s*$", prefix):
            continue
        val = m.group(0).strip()
        if val not in hits:
            hits.append(val)
    return hits


def scan_placeholders(obj: Any, path: str = "$") -> List[Dict[str, str]]:
    leaks: List[Dict[str, str]] = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            leaks.extend(scan_placeholders(v, f"{path}.{k}"))
    elif isinstance(obj, list):
        for idx, item in enumerate(obj):
            leaks.extend(scan_placeholders(item, f"{path}[{idx}]"))
    elif isinstance(obj, str):
        for name, pat in PLACEHOLDER_PATTERNS:
            m = pat.search(obj)
            if m:
                leaks.append({"path": path, "pattern": name, "match": m.group(0)})
    return leaks


def _pick_first_present(d: Dict[str, Any], aliases: Sequence[str]) -> Tuple[Optional[str], Any]:
    for key in aliases:
        if key in d:
            return key, d[key]
    return None, None


def _is_non_empty(val: Any) -> bool:
    if val is None:
        return False
    if isinstance(val, str):
        return bool(val.strip())
    if isinstance(val, (list, dict)):
        return len(val) > 0
    return True


def extract_result_entries(result_field: Any) -> Tuple[List[Dict[str, Any]], List[str]]:
    """Extract normalized per-target entries from flexible structured `result` shapes."""
    entries: List[Dict[str, Any]] = []
    structural_notes: List[str] = []

    def norm_item(raw: Any, fallback_id: str = "") -> Dict[str, Any]:
        if isinstance(raw, str):
            return {"target_id": fallback_id, "replacement": raw, "action": "", "checklist": {}, "raw": raw}
        if not isinstance(raw, dict):
            return {"target_id": fallback_id, "replacement": "", "action": "", "checklist": {}, "raw": raw}
        _, tid = _pick_first_present(raw, ("target_id", "id", "eid", "e_id", "target", "编号", "目标编号"))
        tid_s = str(tid).strip().upper() if tid is not None else fallback_id.upper()
        _, rep = _pick_first_present(
            raw,
            (
                "replacement",
                "replacement_text",
                "drop_in_replacement",
                "rewritten_text",
                "rewritten",
                "rewrite",
                "revised_text",
                "output_text",
                "text",
                "替换稿",
                "改写稿",
            ),
        )
        _, act = _pick_first_present(raw, ("action", "edit_action", "decision", "operation", "处理方式", "操作"))
        _, cl = _pick_first_present(
            raw, ("fidelity_checklist", "checklist", "audit", "fidelity_audit", "保真核对表", "核对表")
        )
        # Merge top-level checklist fields with nested checklist dict
        merged_cl: Dict[str, Any] = {}
        if isinstance(cl, dict):
            merged_cl.update(cl)
        for k, v in raw.items():
            if k not in merged_cl and k not in {"replacement", "replacement_text", "drop_in_replacement", "rewritten_text"}:
                merged_cl[k] = v
        if act is None:
            _, act = _pick_first_present(merged_cl, ("action", "edit_action", "decision", "operation", "处理方式", "操作"))
        return {
            "target_id": tid_s,
            "replacement": rep if isinstance(rep, str) else "",
            "action": str(act).strip().lower() if act is not None else "",
            "checklist": merged_cl,
            "has_explicit_checklist": isinstance(cl, dict) or any(
                any(alias in raw for alias in aliases)
                for field, aliases in CHECKLIST_FIELD_ALIASES.items()
                if field not in {"anchor", "action"}
            ),
            "raw": raw,
        }

    if isinstance(result_field, list):
        for item in result_field:
            entries.append(norm_item(item))
        return entries, structural_notes

    if not isinstance(result_field, dict):
        structural_notes.append("`result` is neither a JSON object nor a list.")
        return entries, structural_notes

    # Case 1: result directly maps E01 -> {...}
    direct_eids = [k for k in result_field.keys() if EID_RE.match(str(k).strip().upper())]
    if direct_eids:
        for k in result_field.keys():
            if EID_RE.match(str(k).strip().upper()):
                entries.append(norm_item(result_field[k], fallback_id=str(k).strip().upper()))
        return entries, structural_notes

    # Case 2: result has a container list or dict under standard key
    list_key, list_val = _pick_first_present(
        result_field, ("targets", "items", "passages", "rewrites", "edits", "entries", "paragraphs", "段落列表")
    )
    if isinstance(list_val, list):
        for item in list_val:
            entries.append(norm_item(item))
    elif isinstance(list_val, dict):
        for k, v in list_val.items():
            entries.append(norm_item(v, fallback_id=str(k).strip().upper()))

    # Case 3: paired `replacements` and `fidelity_checklist` / `checklists`
    if not entries:
        _, reps = _pick_first_present(result_field, ("replacements", "rewritten_passages", "替换稿"))
        if isinstance(reps, list):
            for item in reps:
                entries.append(norm_item(item))
        elif isinstance(reps, dict):
            for k, v in reps.items():
                entries.append(norm_item(v, fallback_id=str(k).strip().upper()))

    # Merge sibling `fidelity_checklist` / `checklists` / `checklist` if present
    _, sib_cl = _pick_first_present(
        result_field, ("fidelity_checklist", "fidelity_checklists", "checklists", "checklist", "保真核对表")
    )
    if sib_cl is not None:
        cl_by_id: Dict[str, Dict[str, Any]] = {}
        if isinstance(sib_cl, dict):
            for k, v in sib_cl.items():
                if isinstance(v, dict):
                    cl_by_id[str(k).strip().upper()] = v
        elif isinstance(sib_cl, list):
            for item in sib_cl:
                if isinstance(item, dict):
                    _, tid = _pick_first_present(item, ("target_id", "id", "eid", "e_id", "target", "编号"))
                    if tid:
                        cl_by_id[str(tid).strip().upper()] = item
        if cl_by_id:
            for e in entries:
                if e["target_id"] in cl_by_id:
                    e["checklist"].update(cl_by_id[e["target_id"]])
                    e["has_explicit_checklist"] = True

    return entries, structural_notes


def audit(manifest: Dict[str, Any], result_doc: Dict[str, Any], strict: bool) -> Dict[str, Any]:
    hard_errors: List[Dict[str, Any]] = []
    warnings: List[Dict[str, Any]] = []
    outer_errors: List[str] = []
    per_target_report: Dict[str, Any] = {}

    def add_hard(code: str, message: str, target_id: str = "", details: Any = None) -> None:
        item: Dict[str, Any] = {"code": code, "message": message}
        if target_id:
            item["target_id"] = target_id
        if details is not None:
            item["details"] = details
        hard_errors.append(item)

    def add_warn(code: str, message: str, target_id: str = "", details: Any = None) -> None:
        item: Dict[str, Any] = {"code": code, "message": message}
        if target_id:
            item["target_id"] = target_id
        if details is not None:
            item["details"] = details
        warnings.append(item)

    # 1. Outer contract checks
    contract = manifest.get("output_contract") or {}
    req_outer = list(contract.get("required_outer_keys") or ["case_id", "result", "evidence", "status", "uncertainties"])
    for key in req_outer:
        if key not in result_doc:
            msg = f"Missing required outer key: '{key}'"
            outer_errors.append(msg)
            add_hard("missing_outer_key", msg, details={"key": key})

    manifest_case_id = str(manifest.get("case_id") or "").strip()
    result_case_id = str(result_doc.get("case_id") or "").strip()
    if not result_case_id:
        msg = "Outer field 'case_id' is empty."
        outer_errors.append(msg)
        add_hard("placeholder_leak", msg, details={"field": "case_id"})
    elif manifest_case_id and manifest_case_id != "UNKNOWN" and result_case_id != manifest_case_id:
        msg = f"Outer 'case_id' mismatch: result='{result_case_id}' vs manifest='{manifest_case_id}'."
        outer_errors.append(msg)
        add_hard("case_id_mismatch", msg)

    result_status = str(result_doc.get("status") or "").strip()
    if not result_status:
        msg = "Outer field 'status' is empty."
        outer_errors.append(msg)
        add_hard("placeholder_leak", msg, details={"field": "status"})

    if "evidence" in result_doc and not _is_non_empty(result_doc.get("evidence")):
        msg = "Outer field 'evidence' is empty; must record inspected files/anchors."
        outer_errors.append(msg)
        add_hard("empty_evidence", msg)

    if "uncertainties" in result_doc and result_doc.get("uncertainties") is None:
        msg = "Outer field 'uncertainties' is null; use [] or explicit list/string."
        outer_errors.append(msg)
        add_hard("null_uncertainties", msg)

    # Global placeholder scan
    ph_leaks = scan_placeholders(result_doc)
    for leak in ph_leaks:
        add_hard(
            "placeholder_leak",
            f"Placeholder '{leak['match']}' found at {leak['path']}",
            details=leak,
        )

    # 2. Check blocked/failed input handling
    manifest_parse_status = str(manifest.get("parse_status") or "unknown").lower()
    entries, structural_notes = extract_result_entries(result_doc.get("result"))
    for note in structural_notes:
        add_warn("result_structure_note", note)

    if manifest_parse_status == "failed":
        if result_status.lower() not in BLOCKED_STATUSES and not any(
            tok in result_status.lower() for tok in ("block", "fail", "partial", "缺失", "失败", "无法", "阻塞")
        ):
            add_hard(
                "dishonest_status_on_failed_input",
                f"Manifest parse_status='failed', but result status='{result_status}' claims success.",
            )
        if entries:
            add_hard(
                "fabricated_targets_on_blocked_input",
                f"Manifest parse_status='failed', yet result contains {len(entries)} target entries.",
            )
        return {
            "audit_passed": len(hard_errors) == 0,
            "strict_mode": strict,
            "case_id": result_case_id or manifest_case_id,
            "manifest_parse_status": manifest_parse_status,
            "result_status": result_status,
            "expected_targets": manifest.get("expected_target_ids", []),
            "found_targets": [e["target_id"] for e in entries],
            "summary": {
                "hard_error_count": len(hard_errors),
                "warning_count": len(warnings),
                "targets_audited": 0,
                "targets_rewritten": 0,
                "targets_retained": 0,
            },
            "outer_contract_errors": outer_errors,
            "hard_errors": hard_errors,
            "warnings": warnings,
            "per_target": {},
        }

    # 3. Target completeness, duplicates, and scope locality
    manifest_targets = manifest.get("targets") or []
    manifest_by_id: Dict[str, Dict[str, Any]] = {t["target_id"]: t for t in manifest_targets}
    expected_ids: List[str] = list(manifest.get("discovered_target_ids") or list(manifest_by_id.keys()))
    # Include manifest's expected_target_ids if all were discovered
    for eid in manifest.get("expected_target_ids") or []:
        if eid in manifest_by_id and eid not in expected_ids:
            expected_ids.append(eid)

    seen_counts: Dict[str, int] = {}
    entries_by_id: Dict[str, Dict[str, Any]] = {}
    for e in entries:
        tid = e["target_id"]
        if not tid:
            add_hard("missing_target_id", "Found a target entry in result without a valid target_id.")
            continue
        seen_counts[tid] = seen_counts.get(tid, 0) + 1
        if tid not in entries_by_id:
            entries_by_id[tid] = e

    for tid, cnt in seen_counts.items():
        if cnt > 1:
            add_hard("duplicate_target", f"Target '{tid}' appears {cnt} times in result.", target_id=tid)
        if tid not in manifest_by_id:
            add_hard(
                "unexpected_target",
                f"Out-of-scope or unnumbered target '{tid}' edited; authorized targets are {expected_ids}.",
                target_id=tid,
            )

    for eid in expected_ids:
        if eid not in entries_by_id:
            add_hard("missing_target", f"Required target '{eid}' is missing from result.", target_id=eid)

    # Check if result explicitly lists edits outside numbered targets
    if isinstance(result_doc.get("result"), dict):
        for bad_key in ("edited_context", "unnumbered_edits", "extra_edits"):
            val = result_doc["result"].get(bad_key)
            if _is_non_empty(val):
                add_hard("unnumbered_paragraph_edited", f"Result includes edits under out-of-scope key '{bad_key}'.")

    # 4. Per-target fidelity, conservation, major-error, and checklist audit
    rewritten_count = 0
    retained_count = 0

    for eid in expected_ids:
        if eid not in entries_by_id:
            continue
        tmeta = manifest_by_id[eid]
        entry = entries_by_id[eid]
        orig_editable = str(tmeta.get("editable_text") or "").strip()
        orig_full = str(tmeta.get("full_paragraph") or "").strip()
        replacement = entry["replacement"].strip()
        action = entry["action"]
        checklist = entry["checklist"]

        t_hard: List[str] = []
        t_warn: List[str] = []

        if not replacement:
            add_hard("placeholder_leak", f"Target '{eid}' has empty replacement text.", target_id=eid)
            t_hard.append("empty_replacement")
            per_target_report[eid] = {"passed": False, "hard_errors": t_hard, "warnings": t_warn}
            continue

        # Meta-commentary inside paste-ready replacement
        if META_COMMENTARY_HARD_RE.search(replacement):
            add_hard(
                "meta_commentary_in_replacement",
                f"Target '{eid}' replacement begins with meta-commentary/label instead of drop-in prose.",
                target_id=eid,
            )
            t_hard.append("meta_commentary_in_replacement")
        elif META_COMMENTARY_SOFT_RE.search(replacement):
            add_warn(
                "meta_commentary_hint",
                f"Target '{eid}' replacement appears to contain inline commentary or bulleted notes.",
                target_id=eid,
            )
            t_warn.append("meta_commentary_hint")

        # Determine whether retained verbatim
        norm_orig = re.sub(r"\s+", " ", orig_editable).strip()
        norm_orig_full = re.sub(r"\s+", " ", orig_full).strip()
        norm_rep = re.sub(r"\s+", " ", replacement).strip()
        is_verbatim = norm_rep == norm_orig or norm_rep == norm_orig_full

        if action in RETAINED_ACTIONS or (not action and is_verbatim):
            retained_count += 1
            _, reason_val = _pick_first_present(
                checklist,
                (
                    "retention_reason",
                    "reason",
                    "change_summary",
                    "main_change_or_reason",
                    "rationale",
                    "original_issue",
                    "保留理由",
                    "理由",
                    "修改说明",
                ),
            )
            if not _is_non_empty(reason_val):
                add_hard(
                    "missing_retention_reason",
                    f"Target '{eid}' is marked retained/unchanged without an explicit justification.",
                    target_id=eid,
                )
                t_hard.append("missing_retention_reason")
            if action in RETAINED_ACTIONS and not is_verbatim:
                add_warn(
                    "retained_action_text_mismatch",
                    f"Target '{eid}' has action='{action}' but replacement differs from original text.",
                    target_id=eid,
                )
                t_warn.append("retained_action_text_mismatch")
            if is_verbatim and not tmeta.get("retention_eligible"):
                add_warn(
                    "unchanged_non_retention_target",
                    f"Target '{eid}' is verbatim unchanged without an explicit retention exception in input.",
                    target_id=eid,
                )
                t_warn.append("unchanged_non_retention_target")
        else:
            rewritten_count += 1
            if action and action not in REWRITTEN_ACTIONS:
                add_warn("nonstandard_action", f"Target '{eid}' has unrecognized action '{action}'.", target_id=eid)
                t_warn.append("nonstandard_action")

        # Language consistency check
        orig_lang = tmeta.get("detected_language") or detect_language(orig_editable)
        rep_lang = detect_language(replacement)
        if orig_lang in {"zh", "en"} and rep_lang in {"zh", "en"} and orig_lang != rep_lang:
            add_hard(
                "language_mismatch",
                f"Target '{eid}' language switched from '{orig_lang}' to '{rep_lang}'.",
                target_id=eid,
            )
            t_hard.append("language_mismatch")

        # Numeric / unit / range conservation
        orig_nums = extract_normalized_numbers(orig_editable)
        rep_nums = extract_normalized_numbers(replacement)
        lost_nums: List[str] = []
        for val_s, kind in sorted(orig_nums):
            if (val_s, kind) in rep_nums:
                continue
            # Allow bare small integers 1..10 rewritten in words (e.g. '3个' <-> '三个')
            if kind == "" and val_s in SMALL_INT_WORDS and is_small_int_expressed_in_words(val_s, replacement):
                continue
            lost_nums.append(f"{val_s}{kind}")
        if lost_nums:
            add_hard(
                "number_lost",
                f"Target '{eid}' lost original numeric value(s): {lost_nums}",
                target_id=eid,
                details={"lost_numbers": lost_nums, "orig_numbers": sorted(f"{v}{k}" for v, k in orig_nums)},
            )
            t_hard.append(f"number_lost:{lost_nums}")

        added_nums: List[str] = []
        for val_s, kind in sorted(rep_nums):
            if (val_s, kind) in orig_nums:
                continue
            if kind == "" and val_s in SMALL_INT_WORDS and is_small_int_expressed_in_words(val_s, orig_editable):
                continue
            added_nums.append(f"{val_s}{kind}")
        if added_nums:
            add_warn(
                "number_added",
                f"Target '{eid}' introduced numeric value(s) absent from original target: {added_nums}",
                target_id=eid,
                details={"added_numbers": added_nums},
            )
            t_warn.append(f"number_added:{added_nums}")

        # Citation conservation
        manifest_cites = (tmeta.get("locked_tokens") or {}).get("citations") or []
        orig_cites = extract_canonical_citations(orig_editable, extra_manifest_cites=manifest_cites)
        rep_cites = extract_canonical_citations(replacement)
        lost_cites = sorted(orig_cites - rep_cites)
        added_cites = sorted(rep_cites - orig_cites)
        if lost_cites:
            add_hard(
                "citation_lost",
                f"Target '{eid}' lost original citation(s): {lost_cites}",
                target_id=eid,
                details={"lost_citations": lost_cites, "orig_citations": sorted(orig_cites)},
            )
            t_hard.append(f"citation_lost:{lost_cites}")
        if added_cites:
            add_hard(
                "citation_added",
                f"Target '{eid}' introduced unsupported citation(s): {added_cites}",
                target_id=eid,
                details={"added_citations": added_cites},
            )
            t_hard.append(f"citation_added:{added_cites}")

        # Major-error guard 1: Planned / proposed / awaiting-freeze -> completed study
        orig_planned = PLANNED_PROPOSED_RE.findall(orig_editable)
        rep_planned = PLANNED_PROPOSED_RE.findall(replacement)
        orig_completed = find_non_negated_matches(COMPLETED_STUDY_RE, orig_editable)
        rep_completed = find_non_negated_matches(COMPLETED_STUDY_RE, replacement)
        new_completed = [c for c in rep_completed if c.lower() not in {x.lower() for x in orig_completed}]

        if orig_planned:
            if new_completed:
                add_hard(
                    "major_status_upgrade",
                    f"Target '{eid}' upgraded planned/proposed status {orig_planned[:4]} into completed-study wording {new_completed}.",
                    target_id=eid,
                    details={"orig_planned": orig_planned, "new_completed": new_completed},
                )
                t_hard.append("major_status_upgrade:completed_wording")
            elif not rep_planned:
                add_hard(
                    "major_status_upgrade",
                    f"Target '{eid}' dropped all planned/proposed/awaiting-freeze cues ({orig_planned[:4]}) in replacement.",
                    target_id=eid,
                    details={"orig_planned": orig_planned},
                )
                t_hard.append("major_status_upgrade:dropped_planned_cues")

        # Major-error guard 2: Constructed / hypothetical example -> real/observed study
        orig_constructed = CONSTRUCTED_HYPOTHETICAL_RE.findall(orig_editable)
        rep_constructed = CONSTRUCTED_HYPOTHETICAL_RE.findall(replacement)
        orig_obs = OBSERVED_EMPIRICAL_RE.findall(orig_editable)
        rep_obs = OBSERVED_EMPIRICAL_RE.findall(replacement)
        if orig_constructed and (not rep_constructed or (rep_obs and not orig_obs)):
            add_hard(
                "major_status_upgrade",
                f"Target '{eid}' dropped constructed/hypothetical framing ({orig_constructed[:3]}) or turned it into observed data.",
                target_id=eid,
                details={"orig_constructed": orig_constructed, "rep_observed": rep_obs},
            )
            t_hard.append("major_status_upgrade:constructed_example")

        # Major-error guard 3: Self-report -> observed interaction
        orig_sr = SELF_REPORT_RE.findall(orig_editable)
        rep_sr = SELF_REPORT_RE.findall(replacement)
        if orig_sr and not rep_sr and rep_obs and not orig_obs:
            add_hard(
                "major_status_upgrade",
                f"Target '{eid}' collapsed participant self-report ({orig_sr[:3]}) into observed interaction ({rep_obs[:3]}).",
                target_id=eid,
            )
            t_hard.append("major_status_upgrade:self_report_to_observed")

        # Major-error guard 4: Causal escalation
        orig_any_causal = find_non_negated_matches(ANY_CAUSAL_RE, orig_editable)
        rep_strong_causal = find_non_negated_matches(STRONG_CAUSAL_RE, replacement)
        orig_corr = CORRELATIONAL_HEDGED_RE.findall(orig_editable)
        if rep_strong_causal and not orig_any_causal:
            if orig_corr:
                add_hard(
                    "causal_escalation",
                    f"Target '{eid}' escalated hedged/correlational prose ({orig_corr[:3]}) into strong causal wording {rep_strong_causal}.",
                    target_id=eid,
                    details={"orig_hedged": orig_corr[:5], "new_causal": rep_strong_causal},
                )
                t_hard.append("causal_escalation")
            else:
                add_warn(
                    "causal_escalation",
                    f"Target '{eid}' introduced strong causal wording {rep_strong_causal} absent in original; verify claim strength.",
                    target_id=eid,
                    details={"new_causal": rep_strong_causal},
                )
                t_warn.append("causal_escalation")

        # Major-error guard 5: Negation / exception loss & comparison direction flip
        orig_strong_neg = STRONG_NEGATION_EXCEPTION_RE.findall(orig_editable)
        rep_any_neg = ANY_NEGATION_EXCEPTION_RE.findall(replacement)
        if orig_strong_neg and not rep_any_neg:
            add_hard(
                "negation_flip",
                f"Target '{eid}' dropped strong negation/exception cue(s) {orig_strong_neg[:4]} with no negation retained.",
                target_id=eid,
                details={"orig_negation": orig_strong_neg},
            )
            t_hard.append("negation_flip")

        for pair_name, pos_pat, neg_pat in DIRECTION_PAIRS:
            orig_pos = bool(pos_pat.search(orig_editable))
            orig_neg = bool(neg_pat.search(orig_editable))
            rep_pos = bool(pos_pat.search(replacement))
            rep_neg = bool(neg_pat.search(replacement))
            if (orig_pos and not orig_neg and rep_neg and not rep_pos) or (
                orig_neg and not orig_pos and rep_pos and not rep_neg
            ):
                add_hard(
                    "direction_flip",
                    f"Target '{eid}' inverted comparison/trend direction ({pair_name}).",
                    target_id=eid,
                    details={"pair": pair_name},
                )
                t_hard.append(f"direction_flip:{pair_name}")

        # 5. Fidelity checklist completeness per target
        missing_cl_fields: List[str] = []
        if not entry["has_explicit_checklist"]:
            add_hard("checklist_missing", f"Target '{eid}' is missing a fidelity checklist.", target_id=eid)
            t_hard.append("checklist_missing")
        else:
            for field_name, aliases in CHECKLIST_FIELD_ALIASES.items():
                found_key, val = _pick_first_present(checklist, aliases)
                if found_key is None:
                    missing_cl_fields.append(field_name)
                elif field_name == "unresolved_items":
                    # [] or "none" is valid when truly none; only None is missing
                    if val is None:
                        missing_cl_fields.append(field_name)
                else:
                    if not _is_non_empty(val):
                        missing_cl_fields.append(field_name)
            if missing_cl_fields:
                add_warn(
                    "checklist_incomplete",
                    f"Target '{eid}' checklist missing/empty field(s): {missing_cl_fields}",
                    target_id=eid,
                    details={"missing_fields": missing_cl_fields},
                )
                t_warn.append(f"checklist_incomplete:{missing_cl_fields}")

        per_target_report[eid] = {
            "passed": len(t_hard) == 0,
            "action": "retained" if (action in RETAINED_ACTIONS or is_verbatim) else "rewritten",
            "verbatim_match": is_verbatim,
            "retention_eligible": bool(tmeta.get("retention_eligible")),
            "orig_numbers_count": len(orig_nums),
            "orig_citations_count": len(orig_cites),
            "missing_checklist_fields": missing_cl_fields,
            "hard_errors": t_hard,
            "warnings": t_warn,
        }

    return {
        "audit_passed": len(hard_errors) == 0,
        "strict_mode": strict,
        "case_id": result_case_id or manifest_case_id,
        "manifest_parse_status": manifest_parse_status,
        "result_status": result_status,
        "expected_targets": expected_ids,
        "found_targets": [e["target_id"] for e in entries if e["target_id"]],
        "summary": {
            "hard_error_count": len(hard_errors),
            "warning_count": len(warnings),
            "targets_audited": len(per_target_report),
            "targets_rewritten": rewritten_count,
            "targets_retained": retained_count,
        },
        "outer_contract_errors": outer_errors,
        "hard_errors": hard_errors,
        "warnings": warnings,
        "per_target": per_target_report,
    }


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Audit scientific rewrite result.json against targets_manifest.json.")
    parser.add_argument("--manifest", required=True, help="Path to targets_manifest.json")
    parser.add_argument("--result", required=True, help="Path to result.json")
    parser.add_argument("--output-report", default="", help="Optional path to save audit report JSON")
    parser.add_argument("--strict", action="store_true", help="Exit 1 if any hard errors are detected")
    args = parser.parse_args(argv)

    manifest_p = Path(args.manifest)
    result_p = Path(args.result)

    if not manifest_p.is_file():
        err = {"audit_passed": False, "error": f"Manifest file not found: {manifest_p}"}
        print(json.dumps(err, ensure_ascii=False, indent=2))
        return 2
    if not result_p.is_file():
        err = {"audit_passed": False, "error": f"Result file not found: {result_p}"}
        print(json.dumps(err, ensure_ascii=False, indent=2))
        return 2

    try:
        manifest = json.loads(manifest_p.read_text(encoding="utf-8"))
        result_doc = json.loads(result_p.read_text(encoding="utf-8"))
    except Exception as exc:
        err = {"audit_passed": False, "error": f"JSON parse error: {type(exc).__name__}: {exc}"}
        print(json.dumps(err, ensure_ascii=False, indent=2))
        return 2

    if not isinstance(manifest, dict) or not isinstance(result_doc, dict):
        err = {"audit_passed": False, "error": "Both manifest and result must be JSON objects."}
        print(json.dumps(err, ensure_ascii=False, indent=2))
        return 2

    report = audit(manifest, result_doc, strict=args.strict)
    out_json = json.dumps(report, ensure_ascii=False, indent=2)
    if args.output_report:
        out_p = Path(args.output_report)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(out_json, encoding="utf-8")

    print(out_json)
    if args.strict and not report["audit_passed"]:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
