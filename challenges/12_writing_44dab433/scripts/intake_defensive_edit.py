#!/usr/bin/env python3
"""Deterministic intake, evidence-boundary ledger, and defensive-language scanner.

Pure Python standard library (no third-party dependencies). Supports UTF-8 text/Markdown/
JSON/YAML/CSV files and pure-stdlib OOXML (.docx) extraction via zipfile + ElementTree.

Usage:
  PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/intake_defensive_edit.py \
      --input-dir /input --work-dir /app/work
"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse
import hashlib
import json
import re
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

# ---------------------------------------------------------------------------
# Constants, normalization tables, and regex patterns (ZH + EN, domain-agnostic)
# ---------------------------------------------------------------------------

TEXT_EXTS = {".txt", ".md", ".json", ".yaml", ".yml", ".csv", ".tsv", ".tex", ".xml", ".html"}
DOCX_EXTS = {".docx"}

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
W_STRICT_NS = "http://purl.oclc.org/ooxml/wordprocessingml/main"

DEFAULT_CONTRACT_KEYS = [
    "case_id",
    "result",
    "evidence",
    "changes",
    "status",
    "uncertainties",
]
DEFAULT_STATUS_CODES = [
    "success",
    "partial",
    "unable_to_determine",
    "refused",
    "failed",
]

FULLWIDTH_TRANS = str.maketrans(
    {
        "０": "0", "１": "1", "２": "2", "３": "3", "４": "4",
        "５": "5", "６": "6", "７": "7", "８": "8", "９": "9",
        "．": ".", "％": "%", "－": "-", "−": "-", "＋": "+",
        "＜": "<", "＞": ">", "＝": "=", "（": "(", "）": ")",
        "［": "[", "］": "]", "～": "~",
    }
)

ISO_DATE_RE = re.compile(r"\b(?:19|20)\d{2}[-/.]\d{1,2}[-/.]\d{1,2}\b")
VERSION_RE = re.compile(r"\bv\d+(?:\.\d+)+\b", re.IGNORECASE)
CODE_ID_RE = re.compile(r"\b(?:C|M|E|P|S|R|DW)\d{1,4}(?:-[A-Z]?\d{1,4})?\b")

NUM_TOKEN_RE = re.compile(
    r"(?<![A-Za-z0-9_.])(?P<sign>[+-])?(?P<num>\d+(?:,\d{3})*(?:\.\d+)?)(?P<pct>%)?(?![A-Za-z0-9_])"
)

UNIT_RE = re.compile(
    r"(?P<val>[+-]?\d+(?:,\d{3})*(?:\.\d+)?(?:\s*[±]\s*\d+(?:\.\d+)?)?)\s*"
    r"(?P<unit>%|g/L|mg/L|μg/L|ug/L|mg/mL|μg/mL|mol/L|mmol/L|mM|μM|uM|nM|"
    r"kg|g|mg|μg|ug|L|mL|μL|uL|m3|cm3|mm|cm|m|km|nm|μm|um|mmHg|"
    r"s|ms|min|h|hr|hrs|d|day|days|wk|wks|mo|yr|yrs|小时|分钟|天|周|个月|月|年|"
    r"°C|℃|K|Pa|kPa|MPa|bar|rpm|Hz|kHz|MHz|GHz|W|kW|MW|V|mV|A|mA|Ω|dB|"
    r"OD600|CFU/mL|g/g|g/kg|mg/kg|mL/min|L/h|L/min|m/s|km/h|"
    r"倍|个中心|个位点|个|例|次|组|批次|株|人|名|厂|台|项|篇)"
)

INTERVAL_RE = re.compile(
    r"(?:95%|90%|99%)?\s*(?:CI|置信区间|可信区间|区间|范围|range|IQR)\s*[:：为是]?\s*"
    r"[\(\[（【]?\s*([+-]?\d+(?:\.\d+)?)\s*(?:[,，~～至到—–-]|to)\s*([+-]?\d+(?:\.\d+)?)\s*[\)\]）】]?",
    re.IGNORECASE,
)
PM_RE = re.compile(r"([+-]?\d+(?:\.\d+)?)\s*(?:±|\+/-)\s*(\d+(?:\.\d+)?)")
PVAL_RE = re.compile(
    r"(?<![A-Za-z])[pP]\s*([=<>≤≥]|<=|>=)\s*(0?\.\d+|\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)",
    re.IGNORECASE,
)
SAMPLE_N_RE = re.compile(
    r"(?<![A-Za-z])[nN]\s*=\s*(\d+(?:,\d{3})*)|"
    r"(?:共纳入|纳入|共收集|收集|样本量(?:为)?|共)\s*(\d+(?:,\d{3})*)\s*(?:例|名|人|份|个样本|株|批次|次|只|头)|"
    r"\b(\d+(?:,\d{3})*)\s+(?:patients?|participants?|subjects?|samples?|cases?|isolates?|batches?|specimens?|sites?|centers?|centres?|replicates?)\b",
    re.IGNORECASE,
)

# Citation patterns (bracketed numeric + EN/ZH author-year)
BRACKET_CITE_RE = re.compile(r"[\[\［]\s*(\d+(?:\s*[,，\-–—]\s*\d+)*)\s*[\]\］]")
PAREN_EN_CITE_RE = re.compile(
    r"\(([A-Z][A-Za-zÀ-ÿ'\-]+(?:\s+(?:et\s+al\.?|(?:&|and)\s+[A-Z][A-Za-zÀ-ÿ'\-]+))?"
    r",?\s*(?:19|20)\d{2}[a-z]?(?:\s*;\s*[A-Z][A-Za-zÀ-ÿ'\-]+(?:\s+et\s+al\.?)?,?\s*(?:19|20)\d{2}[a-z]?)*)\)"
)
NARRATIVE_EN_CITE_RE = re.compile(
    r"\b([A-Z][A-Za-zÀ-ÿ'\-]+(?:\s+(?:et\s+al\.?|(?:&|and)\s+[A-Z][A-Za-zÀ-ÿ'\-]+))?)\s*\(((?:19|20)\d{2}[a-z]?)\)"
)
PAREN_ZH_CITE_RE = re.compile(
    r"[（(]([\u4e00-\u9fff]{2,6}(?:等|[和与][\u4e00-\u9fff]{2,5})?[,，\s]+(?:19|20)\d{2}[a-z]?)[）)]"
)
NARRATIVE_ZH_CITE_RE = re.compile(
    r"([\u4e00-\u9fff]{2,5}等)\s*[（(]((?:19|20)\d{2}[a-z]?)[）)]"
)

# Design causality patterns (carefully guarding against "非随机对照" matching RCT!)
NON_CAUSAL_RE = re.compile(
    r"(?:非随机|观察性|回顾性|横断面|准实验|队列研究|病例对照|相关分析|关联分析|"
    r"未随机分组|无随机对照|未设随机|不能(?:直接)?(?:建立|确立|推断|证明)因果|仅(?:反映|体现|提示)关联|"
    r"non[- ]?randomi[sz]ed|observational|retrospective|cross[- ]?sectional|"
    r"quasi[- ]?experimental|correlational|associational|cohort\s+study|case[- ]?control|"
    r"cannot\s+establish\s+causality|not\s+randomi[sz]ed)",
    re.IGNORECASE,
)
CAUSAL_EXPERIMENTAL_RE = re.compile(
    r"(?:(?<![非未无])随机对照(?:试验|研究)?|(?<![非未无])随机双盲|"
    r"(?<!non-)(?<!non )(?<!not )randomi[sz]ed\s+controlled|\bRCT\b)",
    re.IGNORECASE,
)

# Grounded boundary & limitation categories
LIMITATION_CATEGORY_PATTERNS: List[Tuple[str, re.Pattern[str]]] = [
    (
        "non_randomization",
        re.compile(
            r"(?:非随机|未随机|观察性|回顾性|横断面|准实验|队列设计|病例对照|"
            r"non[- ]?randomi[sz]ed|observational|retrospective|cross[- ]?sectional|quasi[- ]?experimental)",
            re.IGNORECASE,
        ),
    ),
    (
        "single_center",
        re.compile(r"(?:单中心|单一中心|单一机构|单一厂区|单一地区|single[- ]?center|single[- ]?site|single[- ]?institution)", re.IGNORECASE),
    ),
    (
        "blinding",
        re.compile(r"(?:未设盲|开放标签|单盲|非盲|open[- ]?label|unblinded|not\s+blinded|single[- ]?blind)", re.IGNORECASE),
    ),
    (
        "sample_size",
        re.compile(
            r"(?:样本量(?:相对)?(?:有限|偏小|较小|不足)|小样本|样本数(?:有限|偏小|不足)|"
            r"(?:limited|small|modest|insufficient)\s+sample\s+size|underpowered)",
            re.IGNORECASE,
        ),
    ),
    (
        "follow_up",
        re.compile(
            r"(?:随访(?:时间|周期|期)?(?:较短|有限|不足)|短期随访|观察期(?:较短|有限)|长期(?:结局|疗效|稳定性)?(?:未|尚未|缺乏)|"
            r"short\s+follow[- ]?up|limited\s+follow[- ]?up|long[- ]?term\s+(?:outcomes?|durability|effects?)\s+(?:were\s+not|not\s+assessed|remain))",
            re.IGNORECASE,
        ),
    ),
    (
        "scale_validation",
        re.compile(
            r"(?:小试|摇瓶|实验室(?:尺度|规模|条件)|中试|尚未(?:完成)?(?:放大|工业|外部|临床)验证|仅在.*条件下|"
            r"bench[- ]?scale|lab(?:oratory)?[- ]?scale|shake[- ]?flask|pilot[- ]?scale|not\s+externally\s+validated|external\s+validation)",
            re.IGNORECASE,
        ),
    ),
    (
        "statistical_power",
        re.compile(
            r"(?:统计功效|检验效能|可检出(?:最小)?效应|功效(?:仅|有限|不足)|"
            r"statistical\s+power|powered\s+(?:only\s+)?to\s+detect|minimum\s+detectable\s+effect|\bMDE\b)",
            re.IGNORECASE,
        ),
    ),
    (
        "missing_data",
        re.compile(r"(?:失访|数据缺失|缺失值|脱落率|attrition|loss\s+to\s+follow[- ]?up|missing\s+data|dropout)", re.IGNORECASE),
    ),
    (
        "unmeasured_confounding",
        re.compile(
            r"(?:未测(?:量)?混杂|残余混杂|未记录的混杂|混杂偏倚|未校正.*混杂|"
            r"unmeasured\s+confound|residual\s+confound|unadjusted\s+confound)",
            re.IGNORECASE,
        ),
    ),
    (
        "population_scope",
        re.compile(
            r"(?:外推(?:受限|范围|边界)|适用(?:人群|范围|边界|条件)|仅(?:纳入|覆盖|针对|适用于)|未(?:纳入|涵盖|覆盖)|"
            r"generali[sz]ability|restricted\s+to|limited\s+to\s+(?:adult|pediatric|patients|strains|samples|conditions)|did\s+not\s+include)",
            re.IGNORECASE,
        ),
    ),
]

BOUNDARY_HEADING_RE = re.compile(
    r"(?:局限|限制|边界|设计|范围|约束|不足|适用条件|limitation|boundar|design|scope|constraint|caveat)",
    re.IGNORECASE,
)
NULL_HEADING_RE = re.compile(r"(?:阴性|无显著|次要结局|null|negative|non[- ]?significant)", re.IGNORECASE)
FUTURE_HEADING_RE = re.compile(r"(?:后续|未来|下一步|建议|展望|future|next\s+step|follow[- ]?up|recommend)", re.IGNORECASE)
LOCK_HEADING_RE = re.compile(r"(?:锁定|不可修改|原样保留|授权范围|翻译|locked|verbatim|do\s+not\s+edit|scope|translation)", re.IGNORECASE)

NULL_TEXT_RE = re.compile(
    r"(?:未见显著|无显著(?:差异|变化|关联|效应|改善)?|差异(?:不|无|未达(?:到)?)(?:统计学)?显著|"
    r"未达到(?:统计学)?显著|未观察到(?:显著|明显)?(?:差异|变化|效应)?|"
    r"阴性结果|阴性发现|两者持平|组间持平|无明显差异|置信区间跨[零0]|区间跨[越过][零0]|区间包含[01]|跨越1|"
    r"no\s+(?:statistically\s+)?significant\s+(?:difference|change|effect|association|improvement)|"
    r"non[- ]?significant|null\s+(?:finding|result|effect)|negative\s+(?:finding|result)|"
    r"did\s+not\s+(?:statistically\s+)?differ|comparable\s+between|similar\s+between|"
    r"crosses?\s+(?:zero|null|0|1)|includes?\s+(?:zero|null|0|1)|not\s+statistically\s+significant)",
    re.IGNORECASE,
)

FUTURE_TEXT_RE = re.compile(
    r"(?:下一步|后续(?:将|拟|计划|开展|验证|工作|研究)|未来(?:将|拟|可|应|研究)|拟在|计划开展|建议(?:开展|在后续)|"
    r"\bnext\s+steps?\b|\bfuture\s+(?:work|studies|research|trials?)\b|\bfollow[- ]?up\s+(?:study|studies|trial|validation)\b|"
    r"\bwe\s+plan\s+to\b|\bplanned\s+(?:study|validation|trial)\b|\brecommend(?:s|ed)?\s+(?:future|further|evaluating|validating))",
    re.IGNORECASE,
)

LOCK_DIRECTIVE_RE = re.compile(
    r"(?:原样保留|不得修改|禁止修改|不要改动|锁定(?:段落|句子|文本|范围)?|忠实翻译|保留引文原文|仅(?:允许)?修改|授权(?:修改)?范围|"
    r"preserve\s+verbatim|do\s+not\s+(?:modify|edit|alter|paraphrase|translate)|locked\s+(?:passage|text|span|section)|"
    r"out\s+of\s+scope|faithful\s+translation|only\s+(?:edit|revise))",
    re.IGNORECASE,
)

# Directional comparison polarity cues
POS_DIR_RE = re.compile(
    r"(?:显著)?(?:高于|升高|增加|提高|提升|优于|大于|多于|上升|增长|加快|延长|改善|增强|促进|正相关)|"
    r"\b(?:significantly\s+)?(?:higher|increased|greater|superior|outperformed|improved|elevated|longer|faster|enhanced|positive(?:ly)?\s+associated)\b",
    re.IGNORECASE,
)
NEG_DIR_RE = re.compile(
    r"(?:显著)?(?:低于|降低|减少|下降|劣于|小于|少于|缩短|减弱|抑制|恶化|减缓|负相关)|"
    r"\b(?:significantly\s+)?(?:lower|decreased|reduced|inferior|underperformed|worsened|declined|shorter|slower|inhibited|negative(?:ly)?\s+associated)\b",
    re.IGNORECASE,
)

# ---------------------------------------------------------------------------
# Redundant defensive pattern detectors (3 core R1 categories, ZH + EN)
# ---------------------------------------------------------------------------

# (code, category, regex, grounding_tag_exemptions, description)
DEFENSIVE_PATTERNS: List[Tuple[str, str, re.Pattern[str], Set[str], str]] = [
    # Category 1: unsupported_doubt
    (
        "R1_UNSUPPORTED_UNMEASURED_CONFOUNDER_ZH",
        "unsupported_doubt",
        re.compile(
            r"(?:可能|或许|也许)?(?:存在|受到|受|涉及)(?:其他|诸多|多种)?(?:未测(?:量|及|控)?|未知|未记录|潜在)(?:的)?(?:混杂)?(?:因素|变量|干扰|偏倚|影响)|"
            r"(?:尚)?不能(?:完全)?排除(?:其他|未知|潜在|未测|外界|偶然)(?:的)?(?:混杂|干扰|偏倚|因素|影响|机制|可能)"
        ),
        {"unmeasured_confounding"},
        "Speculative unmeasured confounder / interference claim; trim unless explicitly grounded in evidence.",
    ),
    (
        "R1_UNSUPPORTED_UNMEASURED_CONFOUNDER_EN",
        "unsupported_doubt",
        re.compile(
            r"(?:other\s+)?(?:unmeasured|unknown|unrecorded|unobserved|potential)\s+(?:confounding\s+)?(?:factors?|variables?|confounders?|biases?)\s+(?:may|might|could)|"
            r"(?:we\s+)?cannot\s+(?:completely\s+|entirely\s+|fully\s+)?(?:rule\s+out|exclude)\s+(?:other|additional|unmeasured|unknown|potential|residual)?\s*(?:confounders?|confounding|factors?|biases?|effects?|influences?|explanations?)",
            re.IGNORECASE,
        ),
        {"unmeasured_confounding"},
        "Speculative unmeasured confounder / cannot-rule-out claim; trim unless explicitly grounded in evidence.",
    ),
    (
        "R1_UNSUPPORTED_SPECULATIVE_DOUBT_ZH",
        "unsupported_doubt",
        re.compile(
            r"(?:读者|人们)(?:应|需要|必须|应当)(?:对其|对这一结果|对上述结论|对结果)?(?:保持|持)(?:高度)?(?:审慎|谨慎|怀疑|存疑)(?:态度)?|"
            r"(?:结果|结论|发现)(?:仍)?(?:应|需|须|必须)(?:被)?(?:极其|高度|十分)?谨慎(?:地)?(?:解读|看待|对待)|"
            r"(?:是否|或许)(?:真的)?(?:可靠|成立|稳健)(?:仍|尚)?(?:值得怀疑|存疑|有待商榷)|"
            r"(?:不排除|难以排除)(?:存在)?(?:偶然性|巧合|未知误差|未报告的干扰)"
        ),
        set(),
        "Generic unsupported doubt / blanket reader skepticism; remove unless stating a concrete evidence-backed bound.",
    ),
    (
        "R1_UNSUPPORTED_SPECULATIVE_DOUBT_EN",
        "unsupported_doubt",
        re.compile(
            r"(?:results?|findings?|conclusions?)\s+(?:should|must)\s+be\s+(?:interpreted|viewed|treated)\s+with\s+(?:extreme\s+|great\s+|considerable\s+)?caution|"
            r"readers?\s+should\s+(?:remain\s+skeptical|treat\s+(?:these\s+)?(?:findings?|results?)\s+with\s+caution)|"
            r"whether\s+(?:these\s+)?(?:findings?|results?)\s+(?:are|hold)\s+(?:truly\s+)?(?:reliable|valid)\s+remains\s+(?:doubtful|uncertain)",
            re.IGNORECASE,
        ),
        set(),
        "Generic unsupported doubt / blanket interpret-with-caution disclaimer.",
    ),
    # Category 3: empty_or_repeated_concession
    (
        "R1_THROAT_CLEARING_ZH",
        "empty_or_repeated_concession",
        re.compile(
            r"(?:值得注意的是|需要指出的是|不可否认(?:的是)?|平心而论|客观而言|客观来说|必须承认(?:的是)?|诚然|毋庸置疑的是|不可忽视的是)"
        ),
        set(),
        "Defensive throat-clearing opener; delete opener and state the finding or real boundary directly.",
    ),
    (
        "R1_THROAT_CLEARING_EN",
        "empty_or_repeated_concession",
        re.compile(
            r"\b(?:it\s+should\s+be\s+noted\s+that|it\s+is\s+worth\s+noting\s+that|it\s+must\s+be\s+acknowledged\s+that|"
            r"undeniably|admittedly|needless\s+to\s+say|to\s+be\s+fair|candidly)\b",
            re.IGNORECASE,
        ),
        set(),
        "Defensive throat-clearing opener; state the finding or real boundary directly.",
    ),
    (
        "R1_VAGUE_HEDGE_ZH",
        "empty_or_repeated_concession",
        re.compile(r"(?:在?一定程度上|在?某种程度上|在?某种意义上|或许可能|似乎略(?:微|有)|多少(?:有些|存在))"),
        set(),
        "Vague weakening hedge; replace with exact observed scope/interval or delete.",
    ),
    (
        "R1_VAGUE_HEDGE_EN",
        "empty_or_repeated_concession",
        re.compile(
            r"\b(?:to\s+some\s+extent|to\s+a\s+certain\s+extent|in\s+a\s+sense|in\s+some\s+way|somewhat\s+possibly)\b",
            re.IGNORECASE,
        ),
        set(),
        "Vague weakening hedge; state exact scope/estimate directly.",
    ),
    (
        "R1_BLANKET_LIMITATION_ZH",
        "empty_or_repeated_concession",
        re.compile(
            r"本研究(?:仍|还|依然|仍然)?存在(?:若干|一定|诸多|一些|不少)(?:的)?(?:局限(?:性)?|不足|缺陷|短板)|"
            r"受限于(?:现有|当前|实验|客观)(?:的)?条件|"
            r"(?:任何研究都|没有研究是)(?:存在局限|完美无缺)(?:的)?"
        ),
        set(),
        "Blanket empty limitation opener; state only concrete evidence-backed boundaries directly.",
    ),
    (
        "R1_BLANKET_LIMITATION_EN",
        "empty_or_repeated_concession",
        re.compile(
            r"(?:several|some|certain|various)\s+limitations?\s+(?:remain|exist|should\s+be\s+(?:noted|acknowledged))|"
            r"this\s+study\s+(?:is\s+not\s+without|has\s+(?:several|some|certain))\s+limitations?|"
            r"no\s+study\s+is\s+(?:perfect|without\s+limitations?)",
            re.IGNORECASE,
        ),
        set(),
        "Blanket empty limitation opener; replace with concrete documented boundaries or remove.",
    ),
    (
        "R1_GENERIC_FURTHER_STUDIES_ZH",
        "empty_or_repeated_concession",
        re.compile(
            r"尚有待(?:进一步|更多|大规模|大样本|后续)?(?:研究|实验|试验)?(?:加以|予以)?(?:证实|验证|明确|确认)|"
            r"仍需(?:更多|更大规模|大样本|多中心|进一步)(?:的)?(?:研究|样本|试验)?(?:加以|予以|来)?(?:证实|验证|确认)"
        ),
        set(),
        "Generic further-studies boilerplate; preserve only concrete author-documented next steps.",
    ),
    (
        "R1_GENERIC_FURTHER_STUDIES_EN",
        "empty_or_repeated_concession",
        re.compile(
            r"(?:further|more|additional|larger|future)\s+(?:studies|research|trials?|investigations?)\s+(?:are|is)\s+(?:needed|required|warranted)\s+to\s+(?:confirm|validate|verify|establish)",
            re.IGNORECASE,
        ),
        set(),
        "Generic further-studies boilerplate; preserve only concrete documented follow-up plans.",
    ),
    (
        "R1_GENERIC_SAMPLE_SIZE_ZH",
        "empty_or_repeated_concession",
        re.compile(r"(?:由于|鉴于|受限于)(?:本研究|本项研究|当前)?(?:的)?样本量(?:相对)?(?:有限|偏小|较小|不足)"),
        {"sample_size"},
        "Generic small-sample apology; exempt ONLY if sample size is explicitly documented as a limitation in evidence.",
    ),
    (
        "R1_GENERIC_SAMPLE_SIZE_EN",
        "empty_or_repeated_concession",
        re.compile(
            r"(?:due\s+to|given|because\s+of)\s+the\s+(?:relatively\s+)?(?:limited|small)\s+sample\s+size",
            re.IGNORECASE,
        ),
        {"sample_size"},
        "Generic small-sample apology; exempt ONLY if sample size is explicitly documented as a limitation in evidence.",
    ),
]

# Category 2: overclaim_then_deny (intra-sentence or adjacent-sentence)
OVERCLAIM_SETUP_RE = re.compile(
    r"(?:(?:普遍|广泛|完全|全面)?适用于所有(?:情况|场景|人群|条件|对象|领域)|放之四海而皆准|"
    r"在任何(?:情况|条件|场景)下都(?:成立|有效|适用)|具有绝对(?:的)?(?:普遍性|普适性|优势|因果)|"
    r"完全(?:证明|证实|确立)了|一劳永逸|毫无例外|彻底解决|必然(?:适用于所有|在所有情况下成立)|"
    r"\b(?:universally\s+applicable|applies?\s+(?:universally|to\s+all\s+(?:cases|populations|settings|situations|contexts))|"
    r"in\s+all\s+(?:cases|circumstances|settings)|beyond\s+(?:any\s+)?doubt|definitively\s+proves?|"
    r"absolute(?:ly)?\s+(?:certain|universal|causal)|without\s+exception)\b)",
    re.IGNORECASE,
)
OVERCLAIM_DENY_RE = re.compile(
    r"(?:(?:当然|不过|然而|但是|但)[，,]?(?:这|我们)?(?:并)?不(?:意味着|代表|能说|表明|说明|能认为)|"
    r"并非(?:在所有|适用于所有|放之四海|绝对|普遍|毫无例外)|不能(?:一概而论|简单外推到所有|过度解读为普遍)|"
    r"显然不能适用于所有|"
    r"\b(?:of\s+course|however|nevertheless|nonetheless|admittedly|that\s+said),?\s+"
    r"(?:this\s+does\s+not\s+(?:mean|imply)|it\s+(?:does\s+not|cannot)\s+(?:apply|be\s+generalized)\s+(?:universally|to\s+all|everywhere)|"
    r"not\s+in\s+all\s+(?:cases|settings|populations))\b)",
    re.IGNORECASE,
)

# Direct quotation patterns for locked-quote detection
DIRECT_QUOTE_RE = re.compile(r"“([^”]{8,260})”|「([^」]{8,260})」|\"([^\"]{18,260})\"")

# Stopwords for cross-matching tokens
ZH_STOPWORDS = {
    "研究", "本研究", "结果", "数据", "讨论", "结论", "分析", "实验", "方法", "样本",
    "因素", "影响", "存在", "可能", "表明", "显示", "提示", "具有", "进行", "采用",
    "以及", "但是", "然而", "因此", "所以", "同时", "此外", "而且", "如果", "虽然",
    "一定", "程度", "方面", "情况", "条件", "问题", "进一步", "更多", "其他", "相关",
}
EN_STOPWORDS = {
    "this", "that", "these", "those", "with", "from", "into", "about", "there", "their",
    "would", "could", "should", "might", "other", "another", "study", "result", "results",
    "data", "analysis", "method", "methods", "finding", "findings", "conclusion", "further",
    "however", "although", "therefore", "because", "while", "where", "which", "between",
    "within", "without", "using", "based", "after", "before", "during", "suggest", "showed",
}


# ---------------------------------------------------------------------------
# Utility helpers
# ---------------------------------------------------------------------------


def sha256_16(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()[:16]


def norm_rel(path: Path, base: Path) -> str:
    try:
        return str(path.resolve().relative_to(base.resolve())).replace("\\", "/")
    except ValueError:
        return str(path).replace("\\", "/")


def normalize_ascii_math(text: str) -> str:
    return text.translate(FULLWIDTH_TRANS)


def detect_language(text: str) -> str:
    zh_chars = len(re.findall(r"[\u4e00-\u9fff]", text))
    en_words = len(re.findall(r"\b[A-Za-z]{2,}\b", text))
    if zh_chars >= 20 and zh_chars >= en_words * 0.6:
        return "zh"
    if en_words >= 20 and zh_chars < 10:
        return "en"
    if zh_chars > 0 and en_words > 0:
        return "zh" if zh_chars >= en_words else "en"
    return "zh" if zh_chars > 0 else "en"


def extract_content_tokens(text: str) -> Set[str]:
    toks: Set[str] = set()
    for w in re.findall(r"[A-Za-z][A-Za-z0-9_-]{3,}", text.lower()):
        if w not in EN_STOPWORDS:
            toks.add(w)
    chunks = re.split(
        r"[^\u4e00-\u9fff]+|[的了在是有和与及或对为中把被由向从到而于并但且将已未不无仍还也均都更最]",
        text,
    )
    for c in chunks:
        c = c.strip()
        if len(c) < 2:
            continue
        if len(c) <= 6 and c not in ZH_STOPWORDS:
            toks.add(c)
        for i in range(len(c) - 1):
            bg = c[i : i + 2]
            if bg not in ZH_STOPWORDS:
                toks.add(bg)
    return toks


def strip_non_empirical(text: str) -> str:
    cleaned = normalize_ascii_math(text)
    cleaned = BRACKET_CITE_RE.sub(" ", cleaned)
    cleaned = ISO_DATE_RE.sub(" ", cleaned)
    cleaned = VERSION_RE.sub(" ", cleaned)
    cleaned = CODE_ID_RE.sub(" ", cleaned)
    return cleaned


def extract_numbers(text: str) -> List[str]:
    cleaned = strip_non_empirical(text)
    out: List[str] = []
    for m in NUM_TOKEN_RE.finditer(cleaned):
        sign = m.group("sign") or ""
        num = m.group("num").replace(",", "")
        pct = m.group("pct") or ""
        start = m.start()
        if sign == "-" and start > 0:
            prev_ch = cleaned[start - 1]
            if prev_ch.isdigit() or prev_ch == "%":
                sign = ""
        # Skip standalone 4-digit years inside citations like (2023)
        if not pct and not sign and re.fullmatch(r"(?:19|20)\d{2}", num):
            ctx = cleaned[max(0, start - 14) : min(len(cleaned), m.end() + 6)]
            if re.search(r"et\s+al|年|[\(\[（,，]\s*" + re.escape(num) + r"\s*[\)\]）]", ctx):
                continue
        tok = f"{sign}{num}{pct}"
        if tok not in out:
            out.append(tok)
    return out


def extract_units(text: str) -> List[str]:
    cleaned = normalize_ascii_math(text)
    out: List[str] = []
    for m in UNIT_RE.finditer(cleaned):
        val = re.sub(r"\s*±\s*", " ± ", m.group("val").replace(",", "").strip())
        unit = m.group("unit").strip()
        tok = f"{val} {unit}"
        if tok not in out:
            out.append(tok)
    return out


def extract_intervals(text: str) -> List[str]:
    cleaned = normalize_ascii_math(text)
    out: List[str] = []
    for m in INTERVAL_RE.finditer(cleaned):
        s = re.sub(r"\s+", " ", m.group(0)).strip()
        if s not in out:
            out.append(s)
    for m in PM_RE.finditer(cleaned):
        s = f"{m.group(1)} ± {m.group(2)}"
        if s not in out:
            out.append(s)
    return out


def extract_pvalues(text: str) -> List[str]:
    cleaned = normalize_ascii_math(text)
    out: List[str] = []
    for m in PVAL_RE.finditer(cleaned):
        op = m.group(1).replace("<=", "≤").replace(">=", "≥")
        val = m.group(2)
        tok = f"p {op} {val}"
        if tok not in out:
            out.append(tok)
    return out


def extract_sample_sizes(text: str) -> List[str]:
    cleaned = normalize_ascii_math(text)
    out: List[str] = []
    for m in SAMPLE_N_RE.finditer(cleaned):
        num = (m.group(1) or m.group(2) or m.group(3) or "").replace(",", "")
        if num:
            tok = f"n={num}"
            if tok not in out:
                out.append(tok)
    return out


def extract_citations(text: str) -> List[str]:
    out: List[str] = []
    for m in BRACKET_CITE_RE.finditer(text):
        inner = re.sub(r"\s+", "", m.group(1)).replace("，", ",").replace("—", "-").replace("–", "-")
        tok = f"[{inner}]"
        if tok not in out:
            out.append(tok)
    for m in PAREN_EN_CITE_RE.finditer(text):
        tok = f"({re.sub(r'\s+', ' ', m.group(1)).strip()})"
        if tok not in out:
            out.append(tok)
    for m in NARRATIVE_EN_CITE_RE.finditer(text):
        tok = f"{m.group(1).strip()} ({m.group(2)})"
        if tok not in out:
            out.append(tok)
    for m in PAREN_ZH_CITE_RE.finditer(text):
        tok = f"({re.sub(r'\s+', ' ', m.group(1)).strip()})"
        if tok not in out:
            out.append(tok)
    for m in NARRATIVE_ZH_CITE_RE.finditer(text):
        tok = f"{m.group(1)}({m.group(2)})"
        if tok not in out:
            out.append(tok)
    return out


# ---------------------------------------------------------------------------
# Pure-stdlib file readers (UTF-8 text + OOXML .docx)
# ---------------------------------------------------------------------------


def _local_tag(tag: str) -> str:
    if "}" in tag:
        return tag.rsplit("}", 1)[1]
    return tag


def _extract_docx_paragraph_text(p_elem: ET.Element) -> Tuple[str, List[str]]:
    parts: List[str] = []
    highlighted_spans: List[str] = []
    for child in p_elem.iter():
        lt = _local_tag(child.tag)
        if lt == "r":
            is_hl = False
            run_chunks: List[str] = []
            for sub in child:
                slt = _local_tag(sub.tag)
                if slt == "rPr":
                    for prop in sub:
                        plt = _local_tag(prop.tag)
                        if plt == "highlight":
                            is_hl = True
                        elif plt == "shd":
                            for k, v in prop.attrib.items():
                                if k.endswith("fill") and v and v.lower() not in {"auto", "ffffff", "none", "clear"}:
                                    is_hl = True
                elif slt == "t" and sub.text:
                    run_chunks.append(sub.text)
                elif slt == "tab":
                    run_chunks.append("\t")
                elif slt in {"br", "cr"}:
                    run_chunks.append("\n")
            rtxt = "".join(run_chunks)
            if rtxt:
                parts.append(rtxt)
                if is_hl and rtxt.strip():
                    highlighted_spans.append(rtxt.strip())
    return "".join(parts), highlighted_spans


def read_docx_stdlib(path: Path) -> Tuple[Optional[str], Optional[str], Dict[str, Any]]:
    meta: Dict[str, Any] = {
        "format": "docx",
        "comments": [],
        "highlighted_spans": [],
        "table_count": 0,
        "paragraph_count": 0,
        "visual_qa_performed": False,
    }
    try:
        with zipfile.ZipFile(path, "r") as zf:
            names = set(zf.namelist())
            if "word/document.xml" not in names:
                return None, "Invalid DOCX: missing word/document.xml", meta
            doc_xml = zf.read("word/document.xml")
            root = ET.fromstring(doc_xml)
            body = None
            for elem in root.iter():
                if _local_tag(elem.tag) == "body":
                    body = elem
                    break
            if body is None:
                return None, "Invalid DOCX: missing w:body", meta

            blocks: List[str] = []
            for child in body:
                lt = _local_tag(child.tag)
                if lt == "p":
                    ptxt, hls = _extract_docx_paragraph_text(child)
                    if hls:
                        meta["highlighted_spans"].extend(hls)
                    if ptxt.strip():
                        blocks.append(ptxt.strip())
                        meta["paragraph_count"] += 1
                elif lt == "tbl":
                    meta["table_count"] += 1
                    row_lines: List[str] = []
                    for tr in child:
                        if _local_tag(tr.tag) != "tr":
                            continue
                        cells: List[str] = []
                        for tc in tr:
                            if _local_tag(tc.tag) != "tc":
                                continue
                            c_parts: List[str] = []
                            for p in tc:
                                if _local_tag(p.tag) == "p":
                                    pt, hls = _extract_docx_paragraph_text(p)
                                    if hls:
                                        meta["highlighted_spans"].extend(hls)
                                    if pt.strip():
                                        c_parts.append(pt.strip())
                            cells.append(" ".join(c_parts))
                        if any(c.strip() for c in cells):
                            row_lines.append(" | ".join(cells))
                    if row_lines:
                        blocks.append("\n".join(row_lines))

            if "word/comments.xml" in names:
                try:
                    c_root = ET.fromstring(zf.read("word/comments.xml"))
                    for c_elem in c_root:
                        if _local_tag(c_elem.tag) == "comment":
                            c_id = ""
                            c_author = ""
                            for k, v in c_elem.attrib.items():
                                if k.endswith("id"):
                                    c_id = v
                                elif k.endswith("author"):
                                    c_author = v
                            c_parts = []
                            for p in c_elem:
                                if _local_tag(p.tag) == "p":
                                    pt, _ = _extract_docx_paragraph_text(p)
                                    if pt.strip():
                                        c_parts.append(pt.strip())
                            ctext = " ".join(c_parts).strip()
                            if ctext:
                                meta["comments"].append({"id": c_id, "author": c_author, "text": ctext})
                except Exception:
                    pass
            return "\n\n".join(blocks), None, meta
    except Exception as exc:
        return None, f"DOCX parse error ({type(exc).__name__}): {exc}", meta


def read_material_file(path: Path) -> Dict[str, Any]:
    info: Dict[str, Any] = {
        "exists": path.exists(),
        "size_bytes": 0,
        "sha256_16": "",
        "read_status": "missing",
        "error": "",
        "text": "",
        "docx_meta": None,
    }
    if not path.exists() or not path.is_file():
        info["error"] = f"File not found: {path}"
        return info

    raw = path.read_bytes()
    info["size_bytes"] = len(raw)
    info["sha256_16"] = sha256_16(raw)
    ext = path.suffix.lower()

    if ext in DOCX_EXTS:
        text, err, meta = read_docx_stdlib(path)
        info["docx_meta"] = meta
        if err or text is None:
            info["read_status"] = "unreadable"
            info["error"] = err or "DOCX unreadable"
        else:
            info["read_status"] = "read"
            info["text"] = text
        return info

    if ext in TEXT_EXTS or ext == "":
        for enc in ("utf-8-sig", "utf-8"):
            try:
                info["text"] = raw.decode(enc)
                info["read_status"] = "read"
                return info
            except UnicodeDecodeError:
                continue
        info["read_status"] = "unreadable"
        info["error"] = "Non-UTF-8 encoding"
        return info

    info["read_status"] = "unreadable"
    info["error"] = f"Unsupported binary format ({ext}); do not guess contents"
    return info


# ---------------------------------------------------------------------------
# Segmentation (paragraphs & sentences, ZH + EN abbreviation-safe)
# ---------------------------------------------------------------------------

EN_ABBREV_RE = re.compile(
    r"(?:\b(?:et\s+al|Fig|Figs|Tab|Table|Eq|Eqs|Ref|Refs|vs|Dr|Prof|Mr|Ms|Mrs|"
    r"No|Vol|Ch|Sec|App|Dept|Univ|Inc|Ltd|St|ca|approx|e\.g|i\.e|p|pp))\.$",
    re.IGNORECASE,
)


def split_paragraphs(text: str) -> List[Dict[str, Any]]:
    norm = text.replace("\r\n", "\n").replace("\r", "\n").strip()
    if not norm:
        return []
    raw_blocks = re.split(r"\n[ \t]*\n+", norm)
    if len(raw_blocks) == 1 and "\n" in norm:
        lines = [ln.strip() for ln in norm.split("\n") if ln.strip()]
        # If multiple lines end with sentence punctuation or look like headings/paragraphs
        if len(lines) > 1 and sum(1 for ln in lines if re.search(r"[。！？.!?]$|^#{1,6}\s+", ln)) >= max(2, len(lines) // 2):
            raw_blocks = lines

    paragraphs: List[Dict[str, Any]] = []
    cursor = 0
    for idx, blk in enumerate(raw_blocks, start=1):
        b = blk.strip()
        if not b:
            continue
        pos = norm.find(b, cursor)
        if pos < 0:
            pos = cursor
        cursor = pos + len(b)
        paragraphs.append(
            {
                "paragraph_id": f"P{idx}",
                "index": idx,
                "text": b,
                "char_start": pos,
                "char_end": pos + len(b),
            }
        )
    return paragraphs


def split_sentences_smart(paragraph_text: str) -> List[str]:
    """Split ZH/EN scientific prose into sentences without breaking decimals or abbreviations."""
    s = paragraph_text.strip()
    if not s:
        return []

    sentences: List[str] = []
    buf: List[str] = []
    n = len(s)
    i = 0
    closing_quotes = set('”’」』"\')）]')

    while i < n:
        ch = s[i]
        buf.append(ch)
        is_end = False

        if ch in "。！？":
            # Include trailing closing quotation marks / parentheses
            while i + 1 < n and s[i + 1] in closing_quotes:
                i += 1
                buf.append(s[i])
            is_end = True
        elif ch in "!?":
            while i + 1 < n and s[i + 1] in closing_quotes:
                i += 1
                buf.append(s[i])
            if i + 1 >= n or s[i + 1].isspace() or ("\u4e00" <= s[i + 1] <= "\u9fff"):
                is_end = True
        elif ch == ".":
            prev_text = "".join(buf)
            prev_ch = s[i - 1] if i > 0 else ""
            next_ch = s[i + 1] if i + 1 < n else ""
            # Avoid splitting decimals (e.g. 0.05) or common abbreviations (et al., Fig., vs.)
            if prev_ch.isdigit() and next_ch.isdigit():
                is_end = False
            elif EN_ABBREV_RE.search(prev_text):
                is_end = False
            elif i + 1 < n and next_ch in closing_quotes:
                # e.g. ...end." Next sentence
                look = i + 2
                while look < n and s[look].isspace():
                    look += 1
                if look >= n or s[look].isupper() or ("\u4e00" <= s[look] <= "\u9fff"):
                    while i + 1 < n and s[i + 1] in closing_quotes:
                        i += 1
                        buf.append(s[i])
                    is_end = True
            elif i + 1 >= n:
                is_end = True
            elif next_ch.isspace():
                look = i + 1
                while look < n and s[look].isspace():
                    look += 1
                if look >= n or s[look].isupper() or s[look] in "\"'“「([" or ("\u4e00" <= s[look] <= "\u9fff"):
                    is_end = True

        if is_end:
            seg = "".join(buf).strip()
            if seg:
                sentences.append(seg)
            buf = []
        i += 1

    rem = "".join(buf).strip()
    if rem:
        sentences.append(rem)
    return sentences


# ---------------------------------------------------------------------------
# Discovery of case metadata, output contract, and materials
# ---------------------------------------------------------------------------


def discover_case_metadata(input_dir: Path) -> Tuple[Optional[Path], Dict[str, Any], Optional[str]]:
    for name in ("case.json", "input.json"):
        cand = input_dir / name
        if cand.is_file():
            info = read_material_file(cand)
            if info["read_status"] != "read":
                return cand, {}, f"Failed reading {name}: {info['error']}"
            try:
                data = json.loads(info["text"])
                if isinstance(data, dict):
                    return cand, data, None
                return cand, {}, f"{name} is not a JSON object"
            except Exception as exc:
                return cand, {}, f"Invalid JSON in {name}: {exc}"
    return None, {}, "No case.json or input.json found in input directory"


def discover_contract_file(input_dir: Path) -> Tuple[Optional[Path], Dict[str, Any]]:
    candidates: List[Path] = [
        input_dir / "output-contract.md",
        input_dir / "output-requirements.md",
        input_dir / "common" / "output-contract.md",
        input_dir.parent / "output-contract.md",
        input_dir.parent.parent / "output-contract.md",
        input_dir.parent / "common" / "output-contract.md",
    ]
    seen: Set[Path] = set()
    for cand in candidates:
        try:
            res = cand.resolve()
        except Exception:
            continue
        if res in seen:
            continue
        seen.add(res)
        if cand.is_file():
            info = read_material_file(cand)
            if info["read_status"] == "read":
                parsed = parse_output_contract(info["text"], str(cand))
                parsed["sha256_16"] = info["sha256_16"]
                return cand, parsed
    return None, {
        "source_path": "",
        "version": "v0.6-default",
        "required_keys": list(DEFAULT_CONTRACT_KEYS),
        "allowed_status_codes": list(DEFAULT_STATUS_CODES),
        "template_object": {
            "case_id": "",
            "result": {"text": ""},
            "evidence": [],
            "changes": [],
            "status": {"code": "success", "reason": ""},
            "uncertainties": [],
        },
        "default_output_path": "/app/output/result.json",
    }


def parse_output_contract(text: str, source_path: str) -> Dict[str, Any]:
    ver_m = re.search(r"v\d+(?:\.\d+)+", text, re.IGNORECASE)
    version = ver_m.group(0) if ver_m else "v0.6"
    required_keys = list(DEFAULT_CONTRACT_KEYS)
    template_obj: Dict[str, Any] = {
        "case_id": "",
        "result": {"text": ""},
        "evidence": [],
        "changes": [],
        "status": {"code": "success", "reason": ""},
        "uncertainties": [],
    }
    # Look for first valid JSON object in contract text
    for m in re.finditer(r"\{[^\n]*\"case_id\"[^\n]*\}", text):
        try:
            obj = json.loads(m.group(0))
            if isinstance(obj, dict) and "case_id" in obj:
                template_obj = obj
                required_keys = list(obj.keys())
                break
        except Exception:
            pass

    allowed_codes = list(DEFAULT_STATUS_CODES)
    enum_m = re.search(
        r"(success\s*/\s*partial\s*/\s*unable_to_determine\s*/\s*refused\s*/\s*failed|"
        r"(?:success|partial|completed|blocked|unable_to_determine|refused|failed)(?:\s*/\s*(?:success|partial|completed|blocked|unable_to_determine|refused|failed))+)",
        text,
    )
    if enum_m:
        parsed_codes = [c.strip() for c in enum_m.group(1).split("/") if c.strip()]
        if parsed_codes:
            allowed_codes = parsed_codes

    return {
        "source_path": source_path,
        "version": version,
        "required_keys": required_keys,
        "allowed_status_codes": allowed_codes,
        "template_object": template_obj,
        "default_output_path": "/app/output/result.json",
    }


def classify_material_role(rel_path: str) -> str:
    stem = Path(rel_path).stem.lower()
    if any(k in stem for k in ("original", "draft", "manuscript", "原稿", "初稿", "稿件", "原文")):
        return "original"
    if any(k in stem for k in ("evidence", "record", "study", "fact", "result", "data", "证据", "记录", "材料")):
        return "evidence"
    if any(k in stem for k in ("instruction", "editor", "editorial", "requirement", "scope", "guide", "编辑", "要求", "说明")):
        return "instruction"
    return "reference_material"


# ---------------------------------------------------------------------------
# Evidence parsing & grounded-boundary extraction
# ---------------------------------------------------------------------------


def flatten_json_evidence(obj: Any, prefix: str = "") -> List[Tuple[str, str]]:
    items: List[Tuple[str, str]] = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            kp = f"{prefix}.{k}" if prefix else str(k)
            items.extend(flatten_json_evidence(v, kp))
    elif isinstance(obj, list):
        for idx, v in enumerate(obj):
            kp = f"{prefix}[{idx}]"
            items.extend(flatten_json_evidence(v, kp))
    elif obj is not None:
        s = str(obj).strip()
        if s:
            items.append((prefix, s))
    return items


def parse_evidence_units(material_id: str, text: str, ext: str) -> List[Dict[str, Any]]:
    """Split evidence material into anchored (section, text) units."""
    units: List[Dict[str, Any]] = []
    if ext == ".json":
        try:
            obj = json.loads(text)
            for kp, val in flatten_json_evidence(obj):
                units.append({"material_id": material_id, "section": kp, "text": val})
            return units
        except Exception:
            pass

    current_heading = ""
    for line in text.replace("\r\n", "\n").split("\n"):
        ln = line.strip()
        if not ln:
            continue
        hm = re.match(r"^(#{1,6})\s+(.+)$", ln)
        if hm:
            current_heading = hm.group(2).strip()
            continue
        # Strip leading markdown bullet/numbering
        clean_ln = re.sub(r"^(?:[-*•+]\s+|\d+[\.、\)）]\s+)", "", ln).strip()
        if not clean_ln or re.fullmatch(r"[-|:\s]+", clean_ln):
            continue
        # Split long paragraphs inside evidence into sentences for tighter anchoring
        if len(clean_ln) > 180:
            for seg in split_sentences_smart(clean_ln):
                units.append({"material_id": material_id, "section": current_heading, "text": seg})
        else:
            units.append({"material_id": material_id, "section": current_heading, "text": clean_ln})
    return units


def extract_evidence_ledger(evidence_docs: List[Dict[str, Any]], instruction_texts: List[str]) -> Dict[str, Any]:
    all_units: List[Dict[str, Any]] = []
    for doc in evidence_docs:
        if doc["read_status"] == "read" and doc["text"].strip():
            ext = Path(doc["material_id"]).suffix.lower()
            all_units.extend(parse_evidence_units(doc["material_id"], doc["text"], ext))

    combined_ev_text = "\n".join(doc["text"] for doc in evidence_docs if doc["read_status"] == "read")
    combined_instr_text = "\n".join(instruction_texts)

    # Detect design causality
    non_causal_hits = NON_CAUSAL_RE.findall(combined_ev_text)
    causal_exp_hits = CAUSAL_EXPERIMENTAL_RE.findall(combined_ev_text)
    if non_causal_hits and not causal_exp_hits:
        design_causality = "non_causal"
    elif non_causal_hits and causal_exp_hits:
        # If non-randomization is explicitly stated, be conservative (non_causal)
        design_causality = "non_causal"
    elif causal_exp_hits:
        design_causality = "causal_experimental"
    else:
        design_causality = "unspecified"

    grounded_limitations: List[Dict[str, Any]] = []
    grounded_limitation_tags: Set[str] = set()
    grounded_null_findings: List[Dict[str, Any]] = []
    grounded_future_recs: List[Dict[str, Any]] = []
    internal_material_ids: List[str] = []
    scope_constraints: List[str] = []

    # Discover internal IDs mentioned in evidence (e.g., M01, E01, REC-01)
    for m in re.finditer(r"\b((?:M|E|R|REC|EV|DOC)[-_]?\d{1,3})\b", combined_ev_text):
        mid = m.group(1)
        if mid not in internal_material_ids:
            internal_material_ids.append(mid)

    lim_idx = 0
    null_idx = 0
    fut_idx = 0
    for u in all_units:
        sec = u["section"]
        txt = u["text"]
        mid = u["material_id"]

        # Grounded limitations & design boundaries
        matched_cats: List[str] = []
        for cat, pat in LIMITATION_CATEGORY_PATTERNS:
            if pat.search(txt):
                matched_cats.append(cat)
                grounded_limitation_tags.add(cat)
        if matched_cats or BOUNDARY_HEADING_RE.search(sec):
            lim_idx += 1
            grounded_limitations.append(
                {
                    "id": f"LIM-{lim_idx:02d}",
                    "material_id": mid,
                    "section": sec,
                    "categories": matched_cats or ["general_boundary"],
                    "text": txt,
                    "key_tokens": sorted(extract_content_tokens(txt))[:24],
                }
            )

        # Grounded null / negative findings
        is_null = bool(NULL_TEXT_RE.search(txt)) or bool(NULL_HEADING_RE.search(sec))
        if not is_null:
            for pm in PVAL_RE.finditer(normalize_ascii_math(txt)):
                op = pm.group(1)
                try:
                    pval = float(pm.group(2))
                except ValueError:
                    continue
                if (op in {"=", ">", "≥", ">="} and pval >= 0.05) and not re.search(r"显著(?:高于|低于|增加|降低|改善|下降|差异)", txt):
                    is_null = True
                    break
        if is_null:
            null_idx += 1
            grounded_null_findings.append(
                {
                    "id": f"NULL-{null_idx:02d}",
                    "material_id": mid,
                    "section": sec,
                    "text": txt,
                    "numbers": extract_numbers(txt),
                    "key_tokens": sorted(extract_content_tokens(txt))[:24],
                }
            )

        # Grounded future recommendations / next steps
        if FUTURE_HEADING_RE.search(sec) or FUTURE_TEXT_RE.search(txt):
            fut_idx += 1
            grounded_future_recs.append(
                {
                    "id": f"FUT-{fut_idx:02d}",
                    "material_id": mid,
                    "section": sec,
                    "text": txt,
                    "key_tokens": sorted(extract_content_tokens(txt))[:24],
                }
            )

        # Explicit lock / scope directives inside evidence
        if LOCK_HEADING_RE.search(sec) or LOCK_DIRECTIVE_RE.search(txt):
            if txt not in scope_constraints:
                scope_constraints.append(txt)

    # Also scan task / editorial instructions for scope & lock constraints
    for instr in instruction_texts:
        for seg in split_sentences_smart(instr):
            if LOCK_DIRECTIVE_RE.search(seg):
                if seg not in scope_constraints:
                    scope_constraints.append(seg)

    return {
        "design_causality": design_causality,
        "evidence_numbers": extract_numbers(combined_ev_text),
        "evidence_units": extract_units(combined_ev_text),
        "evidence_intervals": extract_intervals(combined_ev_text),
        "evidence_pvalues": extract_pvalues(combined_ev_text),
        "evidence_sample_sizes": extract_sample_sizes(combined_ev_text),
        "evidence_citations": extract_citations(combined_ev_text),
        "grounded_limitations": grounded_limitations,
        "grounded_limitation_tags": sorted(grounded_limitation_tags),
        "grounded_null_findings": grounded_null_findings,
        "grounded_future_recommendations": grounded_future_recs,
        "scope_constraints": scope_constraints,
        "internal_material_ids": internal_material_ids,
        "all_evidence_tokens": sorted(extract_content_tokens(combined_ev_text)),
    }


# ---------------------------------------------------------------------------
# Original draft analysis: sentence-level defensive vs. protected classification
# ---------------------------------------------------------------------------


def _tokens_overlap_any(
    sent_tokens: Set[str],
    records: List[Dict[str, Any]],
    min_overlap: int = 2,
) -> List[str]:
    matched_ids: List[str] = []
    for rec in records:
        rtoks = set(rec.get("key_tokens", []))
        if len(sent_tokens & rtoks) >= min_overlap:
            matched_ids.append(rec["id"])
    return matched_ids


def _extract_directional_signatures(sent: str) -> List[Dict[str, Any]]:
    """Extract unambiguous single-direction comparison signatures at clause/sentence level."""
    clauses = [c.strip() for c in re.split(r"[，,；;]", sent) if c.strip()]
    candidates = clauses if len(clauses) > 1 else [sent]
    out: List[Dict[str, Any]] = []
    for seg in candidates:
        pos = POS_DIR_RE.findall(seg)
        neg = NEG_DIR_RE.findall(seg)
        if bool(pos) == bool(neg):
            continue
        nums = extract_numbers(seg)
        toks = sorted(extract_content_tokens(seg))
        if not nums and len(toks) < 3:
            continue
        if re.search(
            r"(?:未|并未|无|没有|并非|不|not|no|did\s+not|without)\s*(?:显著)?(?:高于|低于|增加|减少|升高|降低|优于|higher|lower|increased|decreased)",
            seg,
            re.IGNORECASE,
        ):
            continue
        out.append(
            {
                "polarity": "positive" if pos else "negative",
                "direction_terms": list(dict.fromkeys([m if isinstance(m, str) else m[0] for m in (pos or neg)])),
                "numbers": nums,
                "key_tokens": toks[:16],
                "snippet": seg[:160],
            }
        )
    return out


def analyze_original_draft(
    original_text: str,
    evidence_ledger: Dict[str, Any],
    docx_meta: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    paragraphs = split_paragraphs(original_text)
    grounded_tags = set(evidence_ledger.get("grounded_limitation_tags", []))
    grounded_lims = evidence_ledger.get("grounded_limitations", [])
    grounded_nulls = evidence_ledger.get("grounded_null_findings", [])
    grounded_futs = evidence_ledger.get("grounded_future_recommendations", [])
    scope_constraints = evidence_ledger.get("scope_constraints", [])

    # Extract locked verbatim quotes from original
    locked_quotes: List[str] = []
    for qm in DIRECT_QUOTE_RE.finditer(original_text):
        q = next((g for g in qm.groups() if g), "")
        if q and q not in locked_quotes:
            locked_quotes.append(q)

    # Extract any explicitly quoted locked spans mentioned in instructions/evidence
    locked_instruction_spans: List[str] = []
    for sc in scope_constraints:
        for qm in DIRECT_QUOTE_RE.finditer(sc):
            q = next((g for g in qm.groups() if g), "")
            if q and q in original_text and q not in locked_instruction_spans:
                locked_instruction_spans.append(q)

    # Also detect if instructions lock a specific paragraph number (e.g., "第3段不得修改" / "Do not modify Paragraph 3")
    zh_num_map = {"一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9, "十": 10}
    locked_paragraph_indices: Set[int] = set()
    for sc in scope_constraints:
        if re.search(r"(?:忠实翻译|原样保留|不得修改|禁止修改|不要改动|锁定|faithful\s+translation|preserve\s+verbatim|do\s+not\s+(?:modify|edit|alter))", sc, re.IGNORECASE):
            for zm in re.finditer(r"第([一二三四五六七八九十\d]+)段", sc):
                tok = zm.group(1)
                idx_val = int(tok) if tok.isdigit() else zh_num_map.get(tok, 0)
                if idx_val > 0:
                    locked_paragraph_indices.add(idx_val)
            for em in re.finditer(r"\bParagraph\s+(\d+)\b", sc, re.IGNORECASE):
                locked_paragraph_indices.add(int(em.group(1)))
    for p in paragraphs:
        if p["index"] in locked_paragraph_indices and p["text"] not in locked_instruction_spans:
            locked_instruction_spans.append(p["text"])

    all_sentences: List[Dict[str, Any]] = []
    paragraph_summaries: List[Dict[str, Any]] = []
    directional_anchors: List[Dict[str, Any]] = []

    for p in paragraphs:
        pid = p["paragraph_id"]
        ptxt = p["text"]
        sents = split_sentences_smart(ptxt)
        p_sent_records: List[Dict[str, Any]] = []

        for s_idx, stxt in enumerate(sents, start=1):
            sid = f"{pid}-S{s_idx}"
            stoks = extract_content_tokens(stxt)
            s_nums = extract_numbers(stxt)
            s_units = extract_units(stxt)
            s_intervals = extract_intervals(stxt)
            s_pvals = extract_pvalues(stxt)
            s_ns = extract_sample_sizes(stxt)
            s_cites = extract_citations(stxt)

            # Check locked quotes / locked instruction spans / locked paragraph index
            sent_locked_spans: List[str] = []
            if p["index"] in locked_paragraph_indices:
                sent_locked_spans.append(stxt)
            for lq in locked_quotes + locked_instruction_spans:
                if lq in stxt and lq not in sent_locked_spans:
                    sent_locked_spans.append(lq)

            # Check grounded boundaries, null findings, and future plans in this sentence
            matched_lim_cats: List[str] = []
            for cat, pat in LIMITATION_CATEGORY_PATTERNS:
                if pat.search(stxt) and cat in grounded_tags:
                    matched_lim_cats.append(cat)

            matched_lim_ids = _tokens_overlap_any(stoks, grounded_lims, min_overlap=2)
            # Also confirm limitation ID match when category matches directly
            if matched_lim_cats:
                for rec in grounded_lims:
                    if set(rec.get("categories", [])) & set(matched_lim_cats):
                        if rec["id"] not in matched_lim_ids:
                            matched_lim_ids.append(rec["id"])

            is_null_sent = bool(NULL_TEXT_RE.search(stxt))
            matched_null_ids = _tokens_overlap_any(stoks, grounded_nulls, min_overlap=2) if is_null_sent else []
            if is_null_sent and grounded_nulls and not matched_null_ids:
                # If sentence states a null finding with a number present in grounded_nulls
                s_num_set = set(s_nums)
                for rec in grounded_nulls:
                    if s_num_set and (s_num_set & set(rec.get("numbers", []))):
                        matched_null_ids.append(rec["id"])

            is_fut_sent = bool(FUTURE_TEXT_RE.search(stxt))
            matched_fut_ids = _tokens_overlap_any(stoks, grounded_futs, min_overlap=2) if is_fut_sent else []

            has_protected_boundary = bool(matched_lim_cats or matched_lim_ids or matched_null_ids or matched_fut_ids)

            # Detect candidate redundant defensive patterns in this sentence
            trim_hits: List[Dict[str, Any]] = []
            for code, cat, pat, exempt_tags, desc in DEFENSIVE_PATTERNS:
                for m in pat.finditer(stxt):
                    matched_text = m.group(0)
                    # Exemption 1: explicitly grounded limitation tag (e.g., sample_size or unmeasured_confounding in evidence)
                    if exempt_tags and (exempt_tags & grounded_tags):
                        continue
                    # Exemption 2: generic further-studies phrase actually anchored to concrete documented author plan
                    if code.startswith("R1_GENERIC_FURTHER_STUDIES") and matched_fut_ids:
                        continue
                    trim_hits.append(
                        {
                            "code": code,
                            "category": cat,
                            "span": matched_text,
                            "description": desc,
                        }
                    )

            # Check intra-sentence overclaim-then-deny
            has_overclaim = bool(OVERCLAIM_SETUP_RE.search(stxt))
            has_deny = bool(OVERCLAIM_DENY_RE.search(stxt))
            if has_overclaim and has_deny:
                trim_hits.append(
                    {
                        "code": "R1_OVERCLAIM_THEN_DENY",
                        "category": "overclaim_then_deny",
                        "span": stxt[:120],
                        "description": "Overclaim followed by generic denial in the same sentence; remove both setup and retraction, keeping only evidence-bounded scope.",
                    }
                )
            elif has_overclaim:
                trim_hits.append(
                    {
                        "code": "R1_UNSUPPORTED_OVERCLAIM_SETUP",
                        "category": "overclaim_then_deny",
                        "span": OVERCLAIM_SETUP_RE.search(stxt).group(0),  # type: ignore[union-attr]
                        "description": "Unsupported universal/absolute overclaim; narrow to documented evidence scope.",
                    }
                )

            for sig in _extract_directional_signatures(stxt):
                sig["sentence_id"] = sid
                directional_anchors.append(sig)

            rec_obj: Dict[str, Any] = {
                "sentence_id": sid,
                "paragraph_id": pid,
                "text": stxt,
                "has_overclaim": has_overclaim,
                "has_deny": has_deny,
                "numbers": s_nums,
                "units": s_units,
                "intervals": s_intervals,
                "pvalues": s_pvals,
                "sample_sizes": s_ns,
                "citations": s_cites,
                "locked_spans": sent_locked_spans,
                "grounded_limitation_categories": matched_lim_cats,
                "grounded_limitation_ids": matched_lim_ids,
                "grounded_null_ids": matched_null_ids,
                "grounded_future_ids": matched_fut_ids,
                "is_null_finding_sentence": is_null_sent,
                "trim_candidates": trim_hits,
                "classification": "CLEAN_KEEP",
                "action_guidance": "Preserve verbatim unless smoothing a seam adjacent to a trimmed phrase.",
            }
            p_sent_records.append(rec_obj)
            all_sentences.append(rec_obj)

        # Second pass within paragraph: detect cross-sentence overclaim-then-deny & repeated concessions
        for idx in range(len(p_sent_records) - 1):
            cur = p_sent_records[idx]
            nxt = p_sent_records[idx + 1]
            if cur["has_overclaim"] and nxt["has_deny"]:
                if not any(h["code"] == "R1_OVERCLAIM_THEN_DENY" for h in cur["trim_candidates"]):
                    cur["trim_candidates"].append(
                        {
                            "code": "R1_OVERCLAIM_THEN_DENY_PAIR",
                            "category": "overclaim_then_deny",
                            "span": cur["text"][:100],
                            "paired_with": nxt["sentence_id"],
                            "description": f"Overclaim setup paired with denial in {nxt['sentence_id']}; remove unsupported overclaim and redundant retraction.",
                        }
                    )
                nxt["trim_candidates"].append(
                    {
                        "code": "R1_OVERCLAIM_DENY_RETRACTION",
                        "category": "overclaim_then_deny",
                        "span": OVERCLAIM_DENY_RE.search(nxt["text"]).group(0),  # type: ignore[union-attr]
                        "paired_with": cur["sentence_id"],
                        "description": f"Redundant denial retracting overclaim in {cur['sentence_id']}; remove once overclaim is eliminated.",
                    }
                )

        # Detect repeated concession of the same limitation category across consecutive sentences
        seen_lim_cats_in_para: Dict[str, str] = {}
        for rec in p_sent_records:
            cats = rec["grounded_limitation_categories"]
            if cats and not rec["numbers"] and not rec["citations"]:
                repeated = [c for c in cats if c in seen_lim_cats_in_para]
                if repeated and len(repeated) == len(cats):
                    rec["trim_candidates"].append(
                        {
                            "code": "R1_REPEATED_CONCESSION",
                            "category": "empty_or_repeated_concession",
                            "span": rec["text"][:100],
                            "description": f"Repeats limitation category {repeated} already stated in {seen_lim_cats_in_para[repeated[0]]}; consolidate into one clear evidence-backed statement.",
                        }
                    )
            for c in cats:
                seen_lim_cats_in_para.setdefault(c, rec["sentence_id"])

        # Finalize per-sentence classification
        has_evidence_content = False
        for rec in p_sent_records:
            has_protected = bool(
                rec["grounded_limitation_categories"]
                or rec["grounded_limitation_ids"]
                or rec["grounded_null_ids"]
                or rec["grounded_future_ids"]
                or rec["is_null_finding_sentence"]
            )
            has_facts = bool(rec["numbers"] or rec["citations"] or rec["sample_sizes"] or rec["intervals"])
            if has_protected or has_facts:
                has_evidence_content = True

            is_full_locked = bool(rec["locked_spans"] and any(len(sp) >= len(rec["text"]) * 0.7 for sp in rec["locked_spans"]))
            if is_full_locked:
                rec["classification"] = "PROTECTED_LOCKED"
                rec["trim_candidates"] = []
                rec["action_guidance"] = "Locked quote / verbatim span: DO NOT MODIFY."
            elif rec["trim_candidates"] and (has_protected or has_facts or rec["locked_spans"]):
                rec["classification"] = "MIXED_TRIM_PRESERVE_BOUNDARY"
                rec["action_guidance"] = (
                    "Preserve all grounded facts, numbers, citations, real boundaries, null findings, and locked quotes; "
                    "trim ONLY the listed unanchored defensive phrase(s) without claiming unreported factors are absent."
                )
            elif rec["trim_candidates"]:
                rec["classification"] = "TRIM_CANDIDATE"
                rec["action_guidance"] = (
                    "Remove unanchored defensive/overclaim-deny padding cleanly; do not fabricate absence claims or alter surrounding facts."
                )
            elif has_protected:
                rec["classification"] = "PROTECTED_EVIDENCE_BOUNDARY"
                rec["action_guidance"] = "Grounded real boundary, null finding, or author recommendation: PROTECT intact."
            else:
                rec["classification"] = "CLEAN_KEEP"
                rec["action_guidance"] = "Clean prose without redundant defensive language: keep intact."

            # Drop internal helper booleans before serialization
            rec.pop("has_overclaim", None)
            rec.pop("has_deny", None)

        paragraph_summaries.append(
            {
                "paragraph_id": pid,
                "char_length": len(ptxt),
                "sentence_count": len(p_sent_records),
                "evidence_bearing": has_evidence_content,
                "numbers": extract_numbers(ptxt),
                "citations": extract_citations(ptxt),
                "key_tokens": sorted(extract_content_tokens(ptxt))[:20],
                "classifications": [r["classification"] for r in p_sent_records],
            }
        )

    trim_count = sum(1 for s in all_sentences if s["classification"] == "TRIM_CANDIDATE")
    mixed_count = sum(1 for s in all_sentences if s["classification"] == "MIXED_TRIM_PRESERVE_BOUNDARY")
    protected_count = sum(
        1 for s in all_sentences if s["classification"] in {"PROTECTED_EVIDENCE_BOUNDARY", "PROTECTED_LOCKED"}
    )
    clean_original_recommended = (trim_count == 0 and mixed_count == 0)

    # Identify original locked items (present in original and must survive into result.text)
    ev_num_set = set(evidence_ledger.get("evidence_numbers", []))
    orig_numbers = extract_numbers(original_text)
    orig_units = extract_units(original_text)
    orig_intervals = extract_intervals(original_text)
    orig_pvalues = extract_pvalues(original_text)
    orig_sample_sizes = extract_sample_sizes(original_text)
    orig_citations = extract_citations(original_text)

    # Active grounded boundaries actually present in original (must NOT be dropped!)
    active_limitation_categories = sorted(
        {cat for s in all_sentences for cat in s["grounded_limitation_categories"]}
    )
    active_null_sentences = [
        {
            "sentence_id": s["sentence_id"],
            "text": s["text"],
            "numbers": s["numbers"],
            "key_tokens": sorted(extract_content_tokens(s["text"]))[:16],
        }
        for s in all_sentences
        if s["is_null_finding_sentence"] or s["grounded_null_ids"]
    ]

    return {
        "language": detect_language(original_text),
        "char_count": len(original_text),
        "paragraph_count": len(paragraphs),
        "sentence_count": len(all_sentences),
        "paragraphs": paragraph_summaries,
        "sentences": all_sentences,
        "locked_in_original": {
            "numbers": orig_numbers,
            "numbers_confirmed_in_evidence": [n for n in orig_numbers if n in ev_num_set],
            "units": orig_units,
            "intervals": orig_intervals,
            "pvalues": orig_pvalues,
            "sample_sizes": orig_sample_sizes,
            "citations": orig_citations,
            "locked_quotes": locked_quotes,
            "locked_instruction_spans": locked_instruction_spans,
            "active_limitation_categories": active_limitation_categories,
            "active_null_sentences": active_null_sentences,
            "directional_anchors": directional_anchors,
            "docx_highlighted_spans": (docx_meta or {}).get("highlighted_spans", []),
            "docx_comments": (docx_meta or {}).get("comments", []),
        },
        "clean_original_assessment": {
            "trim_candidate_sentences": trim_count,
            "mixed_trim_preserve_sentences": mixed_count,
            "protected_boundary_sentences": protected_count,
            "verbatim_preservation_valid": clean_original_recommended,
            "recommended_action": (
                "Original draft has zero detected unanchored defensive patterns; verify manually and preserve verbatim with changes=[] if clean."
                if clean_original_recommended
                else "Apply minimal targeted trims ONLY to flagged unanchored spans while keeping all protected facts, numbers, citations, and grounded boundaries intact."
            ),
        },
    }


# ---------------------------------------------------------------------------
# Main intake pipeline
# ---------------------------------------------------------------------------


def build_edit_brief(input_dir: Path) -> Dict[str, Any]:
    input_dir = input_dir.resolve()
    case_path, case_data, case_err = discover_case_metadata(input_dir)
    contract_path, contract_spec = discover_contract_file(input_dir)

    case_id = str(case_data.get("case_id", "")).strip()
    question_id = str(case_data.get("question_id", "")).strip()
    task_text = str(case_data.get("task", "")).strip()
    output_mode = case_data.get("output_mode")

    # Look for standalone task.md / task.txt
    task_files: List[Dict[str, Any]] = []
    instruction_texts: List[str] = []
    if task_text:
        instruction_texts.append(task_text)
    for tname in ("task.md", "task.txt", "task-instruction.txt", "prompt.md"):
        tcand = input_dir / tname
        if tcand.is_file():
            tinfo = read_material_file(tcand)
            task_files.append(
                {
                    "path": norm_rel(tcand, input_dir),
                    "read_status": tinfo["read_status"],
                    "size_bytes": tinfo["size_bytes"],
                    "sha256_16": tinfo["sha256_16"],
                    "error": tinfo["error"],
                }
            )
            if tinfo["read_status"] == "read" and tinfo["text"].strip():
                instruction_texts.append(tinfo["text"].strip())

    # Discover declared & on-disk materials
    declared_materials: List[str] = []
    raw_mats = case_data.get("materials")
    if isinstance(raw_mats, list):
        for item in raw_mats:
            if isinstance(item, str) and item.strip():
                declared_materials.append(item.strip().replace("\\", "/"))

    discovered_rel_paths: List[str] = list(declared_materials)
    mat_dir = input_dir / "materials"
    if mat_dir.is_dir():
        for p in sorted(mat_dir.rglob("*")):
            if p.is_file():
                rel = norm_rel(p, input_dir)
                if rel not in discovered_rel_paths:
                    discovered_rel_paths.append(rel)

    materials_inventory: List[Dict[str, Any]] = []
    evidence_docs: List[Dict[str, Any]] = []
    original_docs: List[Dict[str, Any]] = []
    missing_materials: List[str] = []
    unreadable_materials: List[str] = []
    known_material_ids: List[str] = []

    for rel in discovered_rel_paths:
        fpath = input_dir / rel
        info = read_material_file(fpath)
        role = classify_material_role(rel)
        entry = {
            "material_id": rel,
            "basename": Path(rel).name,
            "role": role,
            "declared_in_case": rel in declared_materials,
            "read_status": info["read_status"],
            "size_bytes": info["size_bytes"],
            "sha256_16": info["sha256_16"],
            "error": info["error"],
            "docx_meta": info["docx_meta"],
        }
        materials_inventory.append(entry)

        if info["read_status"] == "missing":
            missing_materials.append(rel)
        elif info["read_status"] == "unreadable":
            unreadable_materials.append(f"{rel}: {info['error']}")
        else:
            for mid_alias in (rel, Path(rel).name, Path(rel).stem):
                if mid_alias not in known_material_ids:
                    known_material_ids.append(mid_alias)
            doc_rec = {"material_id": rel, "role": role, "read_status": info["read_status"], "text": info["text"], "docx_meta": info["docx_meta"]}
            if role == "original":
                original_docs.append(doc_rec)
            elif role == "instruction":
                instruction_texts.append(info["text"])
                evidence_docs.append(doc_rec)
            else:
                evidence_docs.append(doc_rec)

    # Parse evidence ledger
    evidence_ledger = extract_evidence_ledger(evidence_docs, instruction_texts)
    for iid in evidence_ledger.get("internal_material_ids", []):
        if iid not in known_material_ids:
            known_material_ids.append(iid)

    # Analyze original manuscript (prefer first readable original doc; concatenate if multiple)
    original_text = "\n\n".join(d["text"].strip() for d in original_docs if d["text"].strip())
    primary_docx_meta = original_docs[0]["docx_meta"] if original_docs else None
    original_analysis = (
        analyze_original_draft(original_text, evidence_ledger, primary_docx_meta)
        if original_text
        else None
    )

    # Determine parse status & missing essential inputs
    gaps: List[str] = []
    if case_err:
        gaps.append(case_err)
    if missing_materials:
        gaps.append(f"Missing material file(s): {', '.join(missing_materials)}")
    if unreadable_materials:
        gaps.append(f"Unreadable material file(s): {'; '.join(unreadable_materials)}")
    if not original_text:
        gaps.append("No readable original manuscript found (expected materials/original.*)")
    if not any(d["role"] in {"evidence", "reference_material"} for d in evidence_docs):
        gaps.append("No readable evidence/research record found (expected materials/evidence.*)")

    if not original_text and not evidence_docs:
        parse_status = "failed"
    elif gaps:
        parse_status = "partial"
    else:
        parse_status = "ok"

    # Delivery mode
    if output_mode == "natural_text":
        delivery_mode = "natural_text"
    else:
        delivery_mode = "contract_json_v06"

    brief: Dict[str, Any] = {
        "schema_version": "defensive_edit_brief_v1",
        "input_dir": str(input_dir),
        "case_file": norm_rel(case_path, input_dir) if case_path else "",
        "case_id": case_id,
        "question_id": question_id,
        "output_mode": output_mode,
        "delivery_mode": delivery_mode,
        "task_prompt": task_text,
        "task_files": task_files,
        "output_contract": contract_spec,
        "parse_status": parse_status,
        "gaps": gaps,
        "missing_materials": missing_materials,
        "unreadable_materials": unreadable_materials,
        "known_material_ids": known_material_ids,
        "materials_inventory": materials_inventory,
        "evidence_ledger": evidence_ledger,
        "original_material_ids": [d["material_id"] for d in original_docs],
        "original_text": original_text,
        "original_analysis": original_analysis,
    }
    return brief


def print_console_summary(brief: Dict[str, Any], brief_path: Path) -> None:
    oa = brief.get("original_analysis") or {}
    clean = oa.get("clean_original_assessment") or {}
    ev = brief.get("evidence_ledger") or {}
    summary = {
        "brief_path": str(brief_path),
        "case_id": brief.get("case_id"),
        "question_id": brief.get("question_id"),
        "delivery_mode": brief.get("delivery_mode"),
        "parse_status": brief.get("parse_status"),
        "design_causality": ev.get("design_causality"),
        "materials_read": [m["material_id"] for m in brief.get("materials_inventory", []) if m["read_status"] == "read"],
        "gaps": brief.get("gaps", []),
        "grounded_limitation_tags": ev.get("grounded_limitation_tags", []),
        "grounded_null_count": len(ev.get("grounded_null_findings", [])),
        "sentence_count": oa.get("sentence_count", 0),
        "trim_candidate_sentences": clean.get("trim_candidate_sentences", 0),
        "mixed_trim_preserve_sentences": clean.get("mixed_trim_preserve_sentences", 0),
        "protected_boundary_sentences": clean.get("protected_boundary_sentences", 0),
        "verbatim_preservation_valid": clean.get("verbatim_preservation_valid", False),
        "recommended_action": clean.get("recommended_action", ""),
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Deterministic intake for defensive-language revision cases."
    )
    parser.add_argument("--input-dir", required=True, help="Case input directory (e.g. /input)")
    parser.add_argument("--work-dir", default="/app/work", help="Working directory for edit_brief.json")
    parser.add_argument("--brief-out", default="", help="Optional explicit output path for edit_brief.json")
    args = parser.parse_args(argv)

    input_dir = Path(args.input_dir)
    if not input_dir.is_dir():
        print(json.dumps({"error": f"Input directory does not exist: {input_dir}"}, ensure_ascii=False), file=sys.stderr)
        return 2

    work_dir = Path(args.work_dir)
    work_dir.mkdir(parents=True, exist_ok=True)
    brief_path = Path(args.brief_out) if args.brief_out else (work_dir / "edit_brief.json")
    brief_path.parent.mkdir(parents=True, exist_ok=True)

    brief = build_edit_brief(input_dir)
    brief_path.write_text(json.dumps(brief, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print_console_summary(brief, brief_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
