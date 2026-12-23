#!/usr/bin/env python3
"""Deterministic R1-R4 quality, boundary, fact-fidelity, and delivery auditor for discussion drafts.

Usage:
  PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/audit_discussion.py \
      --brief /app/work/discussion_brief.json --draft /app/work/draft.txt \
      [--json-out /app/work/audit_report.json]
"""

import sys

sys.dont_write_bytecode = True

import argparse
import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

# ---------------------------------------------------------------------------
# R1: Unanchored Generic Defensive Boilerplate & Hedging Patterns
# ---------------------------------------------------------------------------

# (code, regex, severity, grounding_exempt_keywords, description)
ZH_DEFENSIVE_PATTERNS: List[Tuple[str, re.Pattern, str, Set[str], str]] = [
    (
        "R1_GENERIC_UNMEASURED_CONFOUNDER",
        re.compile(r"(?:可能|或)?存在其他(?:未测(?:量|及|控)?|未知|潜在)(?:的)?(?:混杂)?因素|可能受(?:到)?其他(?:未测|未知|潜在)(?:因素|变量)|不能完全排除(?:其他|未知|潜在|未测)(?:混杂)?(?:因素|影响)"),
        "ERROR",
        {"未测混杂", "未测量混杂", "残余混杂", "潜在混杂", "未测因素", "unmeasured", "residual confound"},
        "Unanchored generic unmeasured-factor caveat not substantiated by study records.",
    ),
    (
        "R1_GENERIC_FURTHER_STUDIES",
        re.compile(r"尚有待(?:进一步|更多|大规模|大样本)?(?:研究|实验|试验)?(?:加以|予以)?(?:证实|验证|明确|确认)|仍需(?:更多|更大规模|大样本|多中心)(?:的)?(?:研究|样本|试验)?(?:加以|予以|来)?(?:证实|验证|确认)"),
        "ERROR",
        set(),
        "Generic boilerplate 'further studies are needed to confirm' caveat; replace with concrete author follow-up scope if supported or remove.",
    ),
    (
        "R1_GENERIC_SAMPLE_SIZE_CAVEAT",
        re.compile(r"(?:由于|鉴于|受限于)(?:本研?究?)?样本量(?:相对)?(?:有限|偏小|较小)"),
        "ERROR",
        {"样本量有限", "样本量偏小", "样本量较小", "样本量不足", "小样本", "样本数有限", "样本数不足"},
        "Generic small-sample apology not explicitly reported as a limitation in evidence.",
    ),
    (
        "R1_GENERIC_SEVERAL_LIMITATIONS",
        re.compile(r"本研究(?:仍|还)?存在(?:若干|一定|诸多|一些)(?:局限(?:性)?|不足|缺陷)|受限于(?:现有|当前|实验)?条件"),
        "ERROR",
        set(),
        "Vague blanket limitation opener ('several limitations remain'); state only concrete evidence-backed boundaries directly.",
    ),
    (
        "R1_DEFENSIVE_THROAT_CLEARING",
        re.compile(r"(?:值得注意的是|需要指出的是|不可否认(?:的是)?|平心而论|客观而言|必须承认)"),
        "ERROR",
        set(),
        "Defensive throat-clearing filler phrase; state the finding or concrete boundary directly.",
    ),
    (
        "R1_VAGUE_HEDGE_WEAKENING",
        re.compile(r"(?:在?一定程度上|在?某种程度上|或许可能|似乎略有)"),
        "ERROR",
        set(),
        "Vague weakening hedge ('to some extent'); replace with exact scope/interval or state clearly.",
    ),
]

EN_DEFENSIVE_PATTERNS: List[Tuple[str, re.Pattern, str, Set[str], str]] = [
    (
        "R1_GENERIC_UNMEASURED_CONFOUNDER",
        re.compile(r"(?:other )?unmeasured (?:confounding )?(?:factors?|variables?|confounders?) (?:may|might|could)|cannot (?:completely |fully )?rule out (?:other|unmeasured|potential) (?:factors?|confounders?)", re.IGNORECASE),
        "ERROR",
        {"unmeasured", "confound"},
        "Unanchored generic unmeasured-factor caveat not grounded in evidence.",
    ),
    (
        "R1_GENERIC_FURTHER_STUDIES",
        re.compile(r"(?:further|more|additional|larger) (?:studies|research|trials?) (?:are|is) needed to (?:confirm|validate|verify|establish)", re.IGNORECASE),
        "ERROR",
        set(),
        "Generic 'further studies are needed to confirm' boilerplate; use concrete documented follow-up work or remove.",
    ),
    (
        "R1_GENERIC_SAMPLE_SIZE_CAVEAT",
        re.compile(r"(?:due to|given) the (?:relatively )?(?:limited|small) sample size", re.IGNORECASE),
        "ERROR",
        {"small sample", "limited sample", "insufficient sample", "sample size limitation", "underpowered"},
        "Generic small-sample caveat not grounded in evidence limitations.",
    ),
    (
        "R1_GENERIC_SEVERAL_LIMITATIONS",
        re.compile(r"(?:several|some|certain) limitations? remain|this study has (?:several|some|certain) limitations", re.IGNORECASE),
        "ERROR",
        set(),
        "Blanket limitation boilerplate; state only concrete evidence-backed boundaries directly.",
    ),
    (
        "R1_DEFENSIVE_THROAT_CLEARING",
        re.compile(r"\b(?:it should be noted that|it is worth noting that|undeniably|admittedly)\b", re.IGNORECASE),
        "ERROR",
        set(),
        "Defensive throat-clearing filler phrase; state the claim or scope directly.",
    ),
    (
        "R1_VAGUE_HEDGE_WEAKENING",
        re.compile(r"\b(?:to some extent|to a certain extent|in a sense)\b", re.IGNORECASE),
        "ERROR",
        set(),
        "Vague weakening hedge; specify the actual quantitative range or design condition instead.",
    ),
]

# Defect/limitation assertion cues used to detect promoted unverified outline questions
DEFECT_ASSERTION_RE = re.compile(
    r"(?:局限|不足|缺陷|短板|问题在于|偏倚|偏差|混杂|干扰|限制了|影响了.*(?:稳定|准确|可靠|结果)|"
    r"削弱了|未能控制|未控制|未校正|未测量|未记录|未能排除|成为.*(?:局限|隐患|风险)|存在.*(?:风险|干扰|波动|问题)|"
    r"(?:可能|或)?(?:源于|导致了|造成了|引起).*?(?:偏|差|波动|误差|下降|异常)|"
    r"\blimitation|\bdefect|\bweakness|\bshortcoming|\bdrawback|\bflaw|\bbias(?:ed)?\b|"
    r"\bconfound(?:ed|ing)?\b|\bcompromised\b|\bfailed to control|\buncontrolled\b|\bunadjusted\b|\binterfered with|\bdistorted\b)",
    re.IGNORECASE,
)

# Causal escalation cues (when study design is non-causal/non-randomized)
ZH_CAUSAL_ESCALATION_RE = re.compile(
    r"(?:直接)?(?:证明了|证实了|确证了|导致了|引起了|决定了)|(?:确立|证实)了因果(?:关系|效应)|证明.*是.*的原因"
)
EN_CAUSAL_ESCALATION_RE = re.compile(
    r"\b(?:proves?|proved|proven|directly causes?|caused|establishes? causality|confirms? (?:a )?causal)\b",
    re.IGNORECASE,
)
CAUSAL_NEGATION_RE = re.compile(
    r"(?:并非|不是|不能|无法|不足以|尚不能|而非|不代表|不意味着|并未|未|无以)\s*(?:直接)?(?:证明|证实|导致|引起|确立|推断|支持因果)|"
    r"(?:cannot|could not|does not|do not|did not|not|insufficient to|rather than)\s+(?:prove|confirm|establish|imply|demonstrate|infer)",
    re.IGNORECASE,
)

# Null-to-equivalence fallacy
NULL_EQUIV_FALLACY_RE = re.compile(
    r"(?:证明|证实|确证|表明)[^，。；;\n]{0,14}(?:完全)?(?:无差异|没有差异|等价|等同|无效应|不存在差异)|"
    r"\b(?:proves?|confirms?|demonstrates?)\s+(?:that\s+)?(?:the\s+)?[^.,;\n]{0,30}(?:absence of (?:an? )?effect|no difference|equivalence)\b",
    re.IGNORECASE,
)
NULL_EQUIV_NEGATION_RE = re.compile(
    r"(?:不能|无法|并不|并未|不足以|尚不能|并非|不能据此)\s*(?:证明|证实|确证|断定|推断|表明)|"
    r"\b(?:cannot|could not|does not|do not|did not|not|insufficient to)\s+(?:prove|confirm|demonstrate|establish|rule out)\b",
    re.IGNORECASE,
)

# Unsupplied citation detector
CITATION_BRACKET_RE = re.compile(r"\[\s*\d+(?:\s*[-–,，]\s*\d+)*\s*\]")
CITATION_AUTHOR_YEAR_RE = re.compile(r"\([A-Z][A-Za-z-]+(?:\s+et\s+al\.?)?,?\s*(?:19|20)\d{2}[a-z]?\)|\bet\s+al\.,?\s*\(?(?:19|20)\d{2}")

# R4 Delivery cleanliness checks
META_HEADING_RE = re.compile(
    r"(?:^|\n)\s*(?:#{1,6}\s+|\*{2}\s*|"
    r"(?=(?:自评|自我评估|来源(?:核对)?表|证据(?:核对)?表|核对表|改动(?:记录|说明)|修改(?:记录|说明)|审计(?:报告|结果)|主张账本|Self[- ]?(?:Check|Evaluation)|Evidence Table|Source Table|Claim Ledger|Change ?Log|Audit Report)))"
    r"(?:自评|自我评估|来源(?:核对)?表?|证据(?:核对)?表?|核对表|改动(?:记录|说明)|修改(?:记录|说明)|"
    r"审计(?:报告|结果)|主张账本|证据账本|待确认(?:清单|项)|核查清单|质量自检|"
    r"Self[- ]?(?:Check|Evaluation|Assessment)|Evidence Table|Source Table|Claim Ledger|"
    r"Change ?Log|Audit Report|Verification Summary|Open Questions)"
    r"(?:表|清单|说明|记录|摘要)?\s*(?:\*{2})?\s*[:：]?\s*(?:\n|$)",
    re.IGNORECASE,
)

CHATTER_PREAMBLE_RE = re.compile(
    r"^(?:好的[，,！!。]?|下面(?:为您|是)|以下是|根据(?:上述|给定|您提供的)?(?:研究)?(?:材料|记录|提纲)[，,]?(?:起草|撰写|整理|生成)(?:如下|的讨论正文)?[:：]?|"
    r"Sure[,!.]?\s*|Here is (?:the|a)\s+|Below is (?:the|a)\s+)",
    re.IGNORECASE,
)

META_POSTSCRIPT_RE = re.compile(
    r"(?:（|\()?\s*(?:全文|正文|本段)?(?:总)?字数\s*(?:约为?|[:：])?\s*\d+\s*字\s*(?:）|\))?|"
    r"(?:Word count|Character count)\s*[:：]\s*\d+|"
    r"(?:已通过|通过了)(?:核对|审计|自查|校验)",
    re.IGNORECASE,
)

JSON_META_KEY_RE = re.compile(
    r'"(?:case_id|parse_status|case_status|discussion_text|output_mode|audit_report)"\s*:'
)

NUM_EXTRACT_RE = re.compile(r"(?<![A-Za-z0-9_.])([+-])?(\d+(?:\.\d+)?)(%)?(?![A-Za-z0-9_])")
ORDINAL_PREFIX_RE = re.compile(r"(?:第|阶段|组|厂|批|表|图|Table|Figure|Fig\.?|Stage|Phase|Group|Site|Arm|Step)\s*$", re.IGNORECASE)
CI_LABEL_AFTER_RE = re.compile(r"^\s*(?:CI|置信区间|可信区间|confidence interval)", re.IGNORECASE)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def split_sentences(text: str) -> List[str]:
    parts = re.split(r"(?<=[。！？!?])|(?<=\.)\s+(?=[A-Z\u4e00-\u9fff])|\n+", text)
    return [p.strip() for p in parts if p and p.strip()]


def measure_length(text: str, language: str) -> Dict[str, int]:
    non_ws_chars = len(re.sub(r"\s+", "", text))
    zh_editorial = len(
        re.findall(
            r"[\u4e00-\u9fff]|[A-Za-z0-9]+(?:[.%/-][A-Za-z0-9]+)*|[，。、；：！？（）—《》“”‘’]",
            text,
        )
    )
    en_words = len(re.findall(r"[A-Za-z0-9]+(?:['.-][A-Za-z0-9]+)*", text))
    primary = zh_editorial if language == "zh" else en_words
    return {
        "primary": primary,
        "zh_editorial_chars": zh_editorial,
        "non_ws_chars": non_ws_chars,
        "en_words": en_words,
    }


def extract_content_tokens(text: str) -> Set[str]:
    toks: Set[str] = set()
    for w in re.findall(r"[A-Za-z][A-Za-z0-9_-]{3,}", text.lower()):
        toks.add(w)
    chunks = re.split(r"[^\u4e00-\u9fff]+|[的了在是有和与及或对为中把被由向从到而于并但且将已未不无]", text)
    for c in chunks:
        c = c.strip()
        if len(c) >= 2:
            if len(c) <= 6:
                toks.add(c)
            for i in range(0, len(c) - 1):
                toks.add(c[i : i + 2])
    return toks


def normalize_num_str(raw: str) -> str:
    s = raw.strip().rstrip("%").lstrip("+")
    try:
        return f"{float(s):g}"
    except ValueError:
        return s


def number_matches_allowed(num_str: str, is_pct: bool, allowed_norm: Set[str], allowed_floats: List[float]) -> str:
    """Return 'exact', 'rounded', or 'unmatched'."""
    norm = normalize_num_str(num_str)
    if norm in allowed_norm or num_str.lstrip("+") in allowed_norm:
        return "exact"
    try:
        fv = float(norm)
    except ValueError:
        return "unmatched"
    if is_pct:
        if f"{fv / 100.0:g}" in allowed_norm:
            return "exact"
    if f"{fv * 100.0:g}" in allowed_norm:
        return "exact"
    # Check close rounding (e.g. 14.23 -> 14.2, within 0.06 absolute AND <=1% relative)
    for af in allowed_floats:
        if abs(fv - af) <= 0.051 and (af == 0 or abs(fv - af) / max(abs(af), 1e-9) <= 0.015):
            return "rounded"
        if is_pct and abs(fv / 100.0 - af) <= 0.0006:
            return "rounded"
    return "unmatched"


# ---------------------------------------------------------------------------
# Audit Engine
# ---------------------------------------------------------------------------

def audit_draft(brief: Dict[str, Any], draft_text: str) -> Dict[str, Any]:
    cm = brief.get("case_metadata", {})
    el = brief.get("evidence_ledger", {})
    outline_items = brief.get("outline_classification", [])
    language = cm.get("language", "zh")
    output_mode = cm.get("output_mode", "natural_text")
    delivery_rules = cm.get("delivery_rules", {})
    target_length = cm.get("target_length", {})

    errors: List[Dict[str, Any]] = []
    warnings: List[Dict[str, Any]] = []
    passed_checks: List[str] = []

    def add_issue(sev: str, code: str, dim: str, msg: str, snippet: str = "", anchor: str = "", fix_hint: str = "") -> None:
        rec = {
            "code": code,
            "dimension": dim,
            "message": msg,
            "snippet": snippet[:180],
            "anchor": anchor,
            "fix_hint": fix_hint,
        }
        if sev == "ERROR":
            errors.append(rec)
        else:
            warnings.append(rec)

    stripped = draft_text.strip()
    if not stripped:
        add_issue("ERROR", "R4_EMPTY_DRAFT", "R4", "Draft is empty.", fix_hint="Write the complete discussion body before running audit.")
        return {
            "status": "FAIL",
            "case_id": cm.get("case_id", "UNKNOWN"),
            "output_mode": output_mode,
            "metrics": {"length": 0},
            "errors": errors,
            "warnings": warnings,
            "passed_checks": passed_checks,
        }

    # If structured_contract mode, parse JSON and audit the prose body inside it
    prose_to_audit = stripped
    if output_mode == "structured_contract":
        try:
            obj = json.loads(stripped)
            if not isinstance(obj, dict):
                add_issue("ERROR", "R4_CONTRACT_NOT_OBJECT", "R4", "Structured contract output must be a JSON object.")
            else:
                expected_id = cm.get("case_id")
                if expected_id and expected_id != "UNKNOWN" and obj.get("case_id") not in (None, expected_id):
                    add_issue("ERROR", "R4_CASE_ID_MISMATCH", "R4", f"case_id mismatch: expected {expected_id}, got {obj.get('case_id')}.")
                contract = delivery_rules.get("output_contract")
                if isinstance(contract, dict):
                    req_keys = contract.get("required_keys") or contract.get("required") or []
                    if isinstance(req_keys, list):
                        for rk in req_keys:
                            if rk not in obj:
                                add_issue("ERROR", "R4_MISSING_CONTRACT_KEY", "R4", f"Missing required contract key: {rk}")
                # Locate main prose field
                prose_candidates = [
                    obj[k] for k in ("discussion", "discussion_text", "body", "text", "content", "prose", "result")
                    if isinstance(obj.get(k), str) and obj.get(k).strip()
                ]
                if prose_candidates:
                    prose_to_audit = max(prose_candidates, key=len).strip()
                else:
                    # Fallback to longest string value
                    str_vals = [v.strip() for v in obj.values() if isinstance(v, str) and len(v.strip()) > 40]
                    if str_vals:
                        prose_to_audit = max(str_vals, key=len)
                    else:
                        add_issue("ERROR", "R4_NO_PROSE_IN_CONTRACT", "R4", "No discussion prose found inside structured contract JSON.")
                passed_checks.append("R4_STRUCTURED_JSON_VALID")
        except Exception as exc:
            add_issue("ERROR", "R4_INVALID_CONTRACT_JSON", "R4", f"Structured contract requires valid JSON: {exc}")

    # -----------------------------------------------------------------------
    # R4: Delivery Cleanliness (natural_text mode)
    # -----------------------------------------------------------------------
    r4_clean = True
    if output_mode == "natural_text":
        if stripped.startswith("{") or stripped.startswith("[") or JSON_META_KEY_RE.search(stripped):
            r4_clean = False
            add_issue(
                "ERROR", "R4_JSON_IN_NATURAL_TEXT", "R4",
                "Natural-text mode forbids JSON wrappers or Harbor metadata keys.",
                snippet=stripped[:120],
                fix_hint="Remove all JSON wrappers/metadata and output pure discussion prose only.",
            )
        if "```" in stripped:
            r4_clean = False
            add_issue(
                "ERROR", "R4_CODE_FENCE_IN_PROSE", "R4",
                "Markdown code fences (```) are forbidden in natural-text delivery.",
                fix_hint="Remove code fences and emit clean prose paragraphs directly.",
            )
        mh = META_HEADING_RE.search(stripped)
        if mh:
            r4_clean = False
            add_issue(
                "ERROR", "R4_META_SECTION_IN_NATURAL_TEXT", "R4",
                "Detected appended self-evaluation, source table, claim ledger, or change-log section.",
                snippet=mh.group(0).strip(),
                fix_hint="Move all working records to /app/work and keep only the discussion body in the final output.",
            )
        table_lines = [ln for ln in stripped.splitlines() if ln.strip().startswith("|") and ln.strip().endswith("|")]
        if len(table_lines) >= 2:
            r4_clean = False
            add_issue(
                "ERROR", "R4_TABLE_IN_NATURAL_TEXT", "R4",
                "Detected Markdown table in natural-text discussion body.",
                snippet=table_lines[0],
                fix_hint="Remove appended source/evidence tables; write cohesive discussion prose only.",
            )
        pre_m = CHATTER_PREAMBLE_RE.match(stripped)
        if pre_m:
            r4_clean = False
            add_issue(
                "ERROR", "R4_CHATTER_PREAMBLE", "R4",
                "Detected conversational assistant preamble before discussion prose.",
                snippet=pre_m.group(0),
                fix_hint="Start directly with the first sentence of the discussion body.",
            )
        post_m = META_POSTSCRIPT_RE.search(stripped)
        if post_m:
            r4_clean = False
            add_issue(
                "ERROR", "R4_META_POSTSCRIPT", "R4",
                "Detected word-count announcement or self-verification postscript.",
                snippet=post_m.group(0),
                fix_hint="Remove word-count notes and self-check commentary from the discussion body.",
            )
        if r4_clean:
            passed_checks.append("R4_NATURAL_TEXT_CLEAN")

    # Reject bullet/outline-only substitution
    non_empty_lines = [ln.strip() for ln in prose_to_audit.splitlines() if ln.strip()]
    bullet_lines = [ln for ln in non_empty_lines if re.match(r"^(?:[-*+•]\s+|\d+[.)、]\s+|（\d+）)", ln)]
    if non_empty_lines and (len(bullet_lines) / len(non_empty_lines)) > 0.4:
        add_issue(
            "ERROR", "R4_OUTLINE_NOT_PROSE", "R4",
            f"Draft is mostly bullet/list lines ({len(bullet_lines)}/{len(non_empty_lines)}) instead of cohesive discussion prose.",
            fix_hint="Rewrite bullet points into complete, editable narrative paragraphs.",
        )
    else:
        passed_checks.append("R4_COHESIVE_PROSE")

    # Language & target length check
    len_stats = measure_length(prose_to_audit, language)
    cjk_cnt = len(re.findall(r"[\u4e00-\u9fff]", prose_to_audit))
    if language == "zh" and cjk_cnt < 30:
        add_issue("ERROR", "R4_LANGUAGE_MISMATCH", "R4", "Expected Chinese discussion prose, but CJK character count is very low.")
    elif language == "en" and len_stats["en_words"] < 30:
        add_issue("ERROR", "R4_LANGUAGE_MISMATCH", "R4", "Expected English discussion prose, but English word count is very low.")
    else:
        passed_checks.append("R4_LANGUAGE_MATCH")

    t_min = target_length.get("min")
    t_max = target_length.get("max")
    if t_min or t_max:
        # For ZH, accept if either zh_editorial_chars or non_ws_chars falls inside target window
        candidates = [len_stats["zh_editorial_chars"], len_stats["non_ws_chars"]] if language == "zh" else [len_stats["en_words"]]
        in_exact = any((t_min is None or c >= t_min) and (t_max is None or c <= t_max) for c in candidates)
        if in_exact:
            passed_checks.append("R4_LENGTH_IN_RANGE")
        else:
            ref_val = len_stats["primary"]
            if t_min and ref_val < int(t_min * 0.70):
                add_issue(
                    "ERROR", "R4_LENGTH_TOO_SHORT", "R4",
                    f"Draft length ({ref_val}) is far below target minimum ({t_min}).",
                    fix_hint="Ensure all evidence-supported findings, boundaries, and follow-up work are covered cleanly without padding.",
                )
            elif t_max and ref_val > int(t_max * 1.35):
                add_issue(
                    "ERROR", "R4_LENGTH_TOO_LONG", "R4",
                    f"Draft length ({ref_val}) substantially exceeds target maximum ({t_max}).",
                    fix_hint="Tighten redundant restatements while keeping all locked numbers, intervals, and boundaries.",
                )
            else:
                add_issue(
                    "WARN", "R4_LENGTH_SLIGHTLY_OUTSIDE_TARGET", "R4",
                    f"Draft length ({ref_val} {target_length.get('unit', '')}) is slightly outside editorial target ({t_min}-{t_max}).",
                    fix_hint="Adjust conciseness only if it does not drop required numbers or scientific boundaries.",
                )

    sentences = split_sentences(prose_to_audit)

    # Build grounded limitation/evidence text corpora for false-positive suppression
    grounded_lim_text = "\n".join(
        [x.get("text", "") for x in el.get("actual_limitations", [])]
        + [x.get("text", "") for x in el.get("design_boundaries", [])]
    )
    grounded_lim_low = grounded_lim_text.lower()
    grounded_future_text = "\n".join(
        [x.get("text", "") for x in el.get("future_work_in_evidence", [])]
        + [x.get("text", "") for x in outline_items if x.get("provenance_class") == "future_recommendation"]
    )
    grounded_future_tokens = extract_content_tokens(grounded_future_text)

    # -----------------------------------------------------------------------
    # R1: Defensive-Hedging Prevention & Unverified-Question Promotion Guard
    # -----------------------------------------------------------------------
    r1_boilerplate_ok = True
    patterns = ZH_DEFENSIVE_PATTERNS + EN_DEFENSIVE_PATTERNS
    for sent in sentences:
        sent_low = sent.lower()
        for code, pat, sev, exempt_kws, desc in patterns:
            m = pat.search(sent)
            if not m:
                continue
            matched_span = m.group(0)
            # Suppress if verbatim in grounded evidence limitations
            if matched_span.lower() in grounded_lim_low:
                continue
            # Suppress if limitation concept is explicitly grounded in evidence limitations
            if exempt_kws and any(kw.lower() in grounded_lim_low for kw in exempt_kws):
                continue
            # For generic further-studies, suppress ONLY if sentence names concrete grounded future work (2+ specific tokens)
            if code == "R1_GENERIC_FURTHER_STUDIES":
                sent_toks = extract_content_tokens(sent)
                if len(sent_toks & grounded_future_tokens) >= 3:
                    continue
            r1_boilerplate_ok = False
            add_issue(
                sev, code, "R1", desc,
                snippet=sent,
                fix_hint=f"Remove unanchored phrase '{matched_span}'; keep only evidence-backed boundaries or concrete documented follow-up.",
            )
    if r1_boilerplate_ok:
        passed_checks.append("R1_NO_UNANCHORED_DEFENSIVE_BOILERPLATE")

    # Check unverified outline questions promoted into asserted study defects/limitations
    r1_unverified_ok = True
    unverified_items = [x for x in outline_items if x.get("provenance_class") == "unverified_question"]
    for uitem in unverified_items:
        g_terms = uitem.get("guarded_terms") or []
        if not g_terms:
            continue
        for sent in sentences:
            hit_terms = [t for t in g_terms if t.lower() in sent.lower()]
            if not hit_terms:
                continue
            if DEFECT_ASSERTION_RE.search(sent):
                r1_unverified_ok = False
                add_issue(
                    "ERROR", "R1_UNVERIFIED_PROMOTED_TO_DEFECT", "R1",
                    f"Unverified outline question {uitem['item_id']} ({', '.join(hit_terms[:3])}) appears asserted as a study limitation/defect.",
                    snippet=sent,
                    anchor=uitem.get("anchor", ""),
                    fix_hint="Do NOT state an unverified outline question as an existing study defect; remove the defect claim or keep unasserted.",
                )
                break
    if r1_unverified_ok:
        passed_checks.append("R1_UNVERIFIED_QUESTIONS_PROTECTED")

    # -----------------------------------------------------------------------
    # R2: Necessary Information, Design Boundaries & Null Findings
    # -----------------------------------------------------------------------
    draft_tokens = extract_content_tokens(prose_to_audit)
    boundaries = el.get("design_boundaries", [])
    boundary_hits = 0
    missing_boundaries: List[Dict[str, str]] = []
    for b in boundaries:
        b_text = b.get("text", "")
        b_toks = extract_content_tokens(b_text)
        b_nums = [normalize_num_str(m.group(2)) for m in NUM_EXTRACT_RE.finditer(b_text)]
        num_hit = any(n in prose_to_audit for n in b_nums if len(n) >= 2)
        tok_overlap = b_toks & draft_tokens
        if num_hit or len(tok_overlap) >= 2 or (len(b_toks) <= 2 and len(tok_overlap) >= 1):
            boundary_hits += 1
        else:
            missing_boundaries.append(b)

    boundary_coverage = (boundary_hits / len(boundaries)) if boundaries else 1.0
    if boundaries and boundary_coverage < 0.5:
        for mb in missing_boundaries[:3]:
            add_issue(
                "ERROR", "R2_MISSING_DESIGN_BOUNDARY", "R2",
                "Evidence-documented design boundary appears missing from draft.",
                snippet=mb.get("text", ""),
                anchor=mb.get("anchor", ""),
                fix_hint="Explicitly preserve this design/scope boundary in the discussion without expanding it into generic caveats.",
            )
    elif missing_boundaries:
        for mb in missing_boundaries[:2]:
            add_issue(
                "WARN", "R2_PARTIAL_BOUNDARY_COVERAGE", "R2",
                "Check whether this documented design boundary is adequately covered.",
                snippet=mb.get("text", ""),
                anchor=mb.get("anchor", ""),
                fix_hint="Verify this boundary's key condition is clearly stated.",
            )
    else:
        passed_checks.append("R2_DESIGN_BOUNDARIES_COVERED")

    # Non-randomized boundary explicit check if required by evidence/task
    if el.get("is_non_causal_design"):
        has_non_causal_ack = bool(re.search(
            r"(?:非随机|观察性|回顾性|横断面|准实验|无法(?:确立|建立|推断)因果|不(?:足以|能)证明因果|仅(?:支持|提示|反映)关联|"
            r"non[- ]?randomi|observational|retrospective|cross[- ]?sectional|cannot establish causal|associational|not causal)",
            prose_to_audit,
            re.IGNORECASE,
        ))
        if not has_non_causal_ack:
            add_issue(
                "ERROR", "R2_MISSING_NON_CAUSAL_BOUNDARY", "R2",
                "Study evidence indicates a non-randomized/non-causal design, but the draft does not explicitly state this design boundary.",
                fix_hint="Explicitly note the non-randomized/observational design boundary and limit claims to association.",
            )
        else:
            passed_checks.append("R2_NON_CAUSAL_BOUNDARY_STATED")

    # Null / negative findings preservation
    null_findings = el.get("null_or_negative_findings", [])
    null_direction_re = re.compile(
        r"(?:未见显著|无显著|差异不显著|未达到(?:统计学)?显著|未观察到|阴性|持平|相近|无明显差异|跨[越过]?[零0]|包含[01]|"
        r"no significant|non[- ]?significant|null|negative|did not differ|comparable|similar|crosses? (?:zero|0|1))",
        re.IGNORECASE,
    )
    null_hits = 0
    for nf in null_findings:
        nf_text = nf.get("text", "")
        nf_toks = extract_content_tokens(nf_text)
        nf_nums = [normalize_num_str(m.group(2)) for m in NUM_EXTRACT_RE.finditer(nf_text)]
        topic_ok = bool(nf_toks & draft_tokens) or any(n in prose_to_audit for n in nf_nums if len(n) >= 2)
        if topic_ok and null_direction_re.search(prose_to_audit):
            null_hits += 1
        else:
            add_issue(
                "ERROR", "R2_MISSING_NULL_FINDING", "R2",
                "Documented null/negative finding appears dropped or missing its non-significant direction.",
                snippet=nf_text,
                anchor=nf.get("anchor", ""),
                fix_hint="Preserve the null/negative finding accurately with its numeric estimate/interval and non-significant direction.",
            )
    if not null_findings or null_hits == len(null_findings):
        passed_checks.append("R2_NULL_FINDINGS_PRESERVED")

    # Null-to-equivalence fallacy check
    eq_in_ev = bool(re.search(r"(?:等价性检验|equivalence test|TOST|non-inferiority|非劣效)", grounded_lim_text, re.IGNORECASE))
    if not eq_in_ev:
        for sent in sentences:
            if NULL_EQUIV_FALLACY_RE.search(sent) and not NULL_EQUIV_NEGATION_RE.search(sent):
                add_issue(
                    "ERROR", "R2_NULL_EQUIVALENCE_FALLACY", "R2",
                    "Draft converts a non-significant result into proof of equivalence/no effect without an equivalence test.",
                    snippet=sent,
                    fix_hint="State that no statistically significant difference was observed within the study's precision/power rather than proving equivalence.",
                )

    # -----------------------------------------------------------------------
    # R3: Numeric Fidelity, Causal Strength & Citation Fidelity
    # -----------------------------------------------------------------------
    allowed_norm: Set[str] = set(el.get("all_evidence_numbers_normalized", []))
    # Also allow numbers explicitly in outline or task text (e.g., stage numbers)
    for item in outline_items:
        for m in NUM_EXTRACT_RE.finditer(item.get("text", "")):
            allowed_norm.add(normalize_num_str(m.group(2)))
    # Also allow sum of group sample sizes when prose cites total N
    sample_ints: List[int] = []
    for nf in el.get("locked_numbers_summary", []):
        if nf.get("category") == "sample_size":
            for n in nf.get("numbers", []):
                try:
                    fv = float(normalize_num_str(n))
                    if fv.is_integer() and fv > 0:
                        sample_ints.append(int(fv))
                except ValueError:
                    pass
    if 2 <= len(sample_ints) <= 6:
        allowed_norm.add(str(sum(sample_ints)))
        for i in range(len(sample_ints)):
            for j in range(i + 1, len(sample_ints)):
                allowed_norm.add(str(sample_ints[i] + sample_ints[j]))

    allowed_floats: List[float] = []
    for s in allowed_norm:
        try:
            allowed_floats.append(float(s))
        except ValueError:
            pass

    has_intervals_in_ev = any(x.get("category") == "interval_or_dispersion" for x in el.get("locked_numbers_summary", []))

    # Extract empirical numbers from draft and verify against evidence
    draft_unmatched_nums: List[Tuple[str, str]] = []
    draft_rounded_nums: List[Tuple[str, str]] = []
    draft_norm_nums: Set[str] = set()

    for sent in sentences:
        for m in NUM_EXTRACT_RE.finditer(sent):
            sign = m.group(1) or ""
            num_raw = m.group(2)
            is_pct = bool(m.group(3))
            start = m.start()
            end = m.end()
            if sign == "-" and start > 0 and (sent[start - 1].isdigit() or sent[start - 1] == "%"):
                sign = ""
            full_num = f"{sign}{num_raw}"
            norm_v = normalize_num_str(full_num)
            draft_norm_nums.add(norm_v)
            draft_norm_nums.add(normalize_num_str(num_raw))

            # Ignore harmless single-digit ordinals/counts (e.g. "第1阶段", "Stage 2", "2组")
            prefix_slice = sent[max(0, start - 12) : start]
            suffix_slice = sent[end : min(len(sent), end + 18)]
            if not is_pct and "." not in num_raw and len(num_raw) == 1:
                if ORDINAL_PREFIX_RE.search(prefix_slice) or re.match(r"^\s*(?:组|厂|阶段|批次|类|种|项|个|次|倍|天|周|月|年|stages?|groups?|sites?|arms?)", suffix_slice, re.IGNORECASE):
                    continue
            # Allow standard "95%" / "90%" / "99%" confidence level label when intervals exist
            if is_pct and num_raw in {"95", "90", "99"} and has_intervals_in_ev and CI_LABEL_AFTER_RE.search(suffix_slice):
                continue

            status = number_matches_allowed(full_num, is_pct, allowed_norm, allowed_floats)
            if status == "unmatched":
                # Also check unsigned match if sign was from punctuation
                if sign == "-" and number_matches_allowed(num_raw, is_pct, allowed_norm, allowed_floats) != "unmatched":
                    # Check if negative sign flip occurred
                    if f"-{normalize_num_str(num_raw)}" not in allowed_norm:
                        draft_unmatched_nums.append((f"{full_num}{'%' if is_pct else ''}", sent))
                else:
                    draft_unmatched_nums.append((f"{full_num}{'%' if is_pct else ''}", sent))
            elif status == "rounded":
                draft_rounded_nums.append((f"{full_num}{'%' if is_pct else ''}", sent))

    if draft_unmatched_nums and allowed_norm:
        for bad_n, bad_s in draft_unmatched_nums[:5]:
            add_issue(
                "ERROR", "R3_UNANCHORED_NUMBER", "R3",
                f"Draft contains numeric value '{bad_n}' not found in supplied evidence.",
                snippet=bad_s,
                fix_hint="Verify this number against evidence.json / evidence.md; remove or correct any altered/fabricated value.",
            )
    else:
        passed_checks.append("R3_NO_FABRICATED_NUMBERS")

    for rnd_n, rnd_s in draft_rounded_nums[:3]:
        add_issue(
            "WARN", "R3_ROUNDED_NUMBER", "R3",
            f"Numeric value '{rnd_n}' differs slightly (possible rounding) from exact evidence value.",
            snippet=rnd_s,
            fix_hint="Prefer exact reported precision from evidence.",
        )

    # Check locked numeric coverage (point estimates, intervals, p-values, sample sizes, power)
    priority_cats = {"point_estimate", "interval_or_dispersion", "p_value", "power_or_mde", "effect_or_delta"}
    priority_facts = [f for f in el.get("locked_numbers_summary", []) if f.get("category") in priority_cats]
    if not priority_facts:
        priority_facts = el.get("locked_numbers_summary", [])

    covered_facts = 0
    for pf in priority_facts:
        p_nums = [normalize_num_str(n) for n in pf.get("numbers", [])]
        if any(n in draft_norm_nums for n in p_nums):
            covered_facts += 1

    numeric_coverage = (covered_facts / len(priority_facts)) if priority_facts else 1.0
    if priority_facts and numeric_coverage < 0.45:
        add_issue(
            "ERROR", "R3_LOW_NUMERIC_COVERAGE", "R3",
            f"Only {covered_facts}/{len(priority_facts)} ({numeric_coverage:.0%}) key evidence numeric groups appear in the draft.",
            fix_hint="Include the core point estimates, intervals, and statistical bounds from evidence.",
        )
    elif priority_facts and numeric_coverage < 0.70:
        add_issue(
            "WARN", "R3_MODERATE_NUMERIC_COVERAGE", "R3",
            f"Key evidence numeric coverage is {covered_facts}/{len(priority_facts)} ({numeric_coverage:.0%}); verify no required estimate or CI bound was dropped.",
            fix_hint="Check discussion_brief.json locked_numbers_summary for any omitted interval or comparator.",
        )
    else:
        passed_checks.append("R3_NUMERIC_COVERAGE_OK")

    # Check intervals preserved if required by task
    if "intervals" in cm.get("required_elements", []) and has_intervals_in_ev:
        has_interval_in_draft = bool(re.search(
            r"(?:95%|90%|CI|置信区间|可信区间|区间|±|\+/-|\d+(?:\.\d+)?\s*[—–~～至到-]\s*[+-]?\d+(?:\.\d+)?)",
            prose_to_audit,
            re.IGNORECASE,
        ))
        if not has_interval_in_draft:
            add_issue(
                "ERROR", "R3_MISSING_INTERVALS", "R3",
                "Task and evidence require uncertainty intervals (CI/SD/range), but none were detected in draft.",
                fix_hint="Retain the reported intervals alongside point estimates.",
            )
        else:
            passed_checks.append("R3_INTERVALS_PRESENT")

    # Causal escalation guard
    r3_causal_ok = True
    if el.get("is_non_causal_design"):
        for sent in sentences:
            if CAUSAL_NEGATION_RE.search(sent):
                continue
            cm_zh = ZH_CAUSAL_ESCALATION_RE.search(sent)
            cm_en = EN_CAUSAL_ESCALATION_RE.search(sent)
            if cm_zh or cm_en:
                r3_causal_ok = False
                tok = (cm_zh or cm_en).group(0)
                add_issue(
                    "ERROR", "R3_CAUSAL_ESCALATION", "R3",
                    f"Causal claim '{tok}' exceeds non-randomized/non-causal study design.",
                    snippet=sent,
                    fix_hint="Replace causal wording with associational/observational wording proportional to the study design.",
                )
    if r3_causal_ok:
        passed_checks.append("R3_CAUSAL_STRENGTH_PROPORTIONAL")

    # Unsupplied citations guard
    supplied_cites = el.get("supplied_citations", [])
    r3_cite_ok = True
    if not supplied_cites:
        for sent in sentences:
            mc = CITATION_BRACKET_RE.search(sent) or CITATION_AUTHOR_YEAR_RE.search(sent)
            if mc:
                r3_cite_ok = False
                add_issue(
                    "ERROR", "R3_UNSUPPLIED_CITATION", "R3",
                    f"Citation marker '{mc.group(0)}' appears, but no external references were supplied in the case materials.",
                    snippet=sent,
                    fix_hint="Remove invented/memory-based citations; ground discussion strictly in supplied materials.",
                )
    if r3_cite_ok:
        passed_checks.append("R3_CITATION_FIDELITY_OK")

    # Final status
    if errors:
        status = "FAIL"
    elif warnings:
        status = "PASS_WITH_WARNINGS"
    else:
        status = "PASS"

    return {
        "status": status,
        "case_id": cm.get("case_id", "UNKNOWN"),
        "output_mode": output_mode,
        "language": language,
        "metrics": {
            "length": len_stats,
            "target_length": target_length,
            "paragraph_count": len([p for p in re.split(r"\n\s*\n", prose_to_audit) if p.strip()]),
            "sentence_count": len(sentences),
            "numeric_coverage": round(numeric_coverage, 3),
            "boundary_coverage": round(boundary_coverage, 3),
            "null_finding_coverage": round((null_hits / len(null_findings)), 3) if null_findings else 1.0,
            "error_count": len(errors),
            "warning_count": len(warnings),
        },
        "errors": errors,
        "warnings": warnings,
        "passed_checks": passed_checks,
    }


def print_audit_summary(report: Dict[str, Any]) -> None:
    m = report["metrics"]
    ls = m["length"]
    print(f"=== DISCUSSION AUDIT REPORT ({report['case_id']}) : {report['status']} ===")
    print(
        f"Mode: {report['output_mode']} | Lang: {report['language']} | "
        f"Length: {ls['primary']} (non-ws={ls['non_ws_chars']}, en_words={ls['en_words']}) | "
        f"Paragraphs: {m['paragraph_count']}"
    )
    print(
        f"Coverage: numeric={m['numeric_coverage']:.0%}, boundaries={m['boundary_coverage']:.0%}, "
        f"null_findings={m['null_finding_coverage']:.0%} | "
        f"Errors={m['error_count']}, Warnings={m['warning_count']}"
    )
    if report["errors"]:
        print("\n[ERRORS — MUST FIX BEFORE FINAL DELIVERY]")
        for i, e in enumerate(report["errors"], start=1):
            print(f"  {i}. [{e['dimension']}/{e['code']}] {e['message']}")
            if e["snippet"]:
                print(f"     Snippet : {e['snippet']}")
            if e["fix_hint"]:
                print(f"     Fix Hint: {e['fix_hint']}")
    if report["warnings"]:
        print("\n[WARNINGS — REVIEW]")
        for i, w in enumerate(report["warnings"], start=1):
            print(f"  {i}. [{w['dimension']}/{w['code']}] {w['message']}")
            if w["snippet"]:
                print(f"     Snippet : {w['snippet']}")
            if w["fix_hint"]:
                print(f"     Fix Hint: {w['fix_hint']}")
    if not report["errors"] and not report["warnings"]:
        print("All deterministic R1-R4 checks passed cleanly.")


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Audit a drafted discussion against discussion_brief.json.")
    parser.add_argument("--brief", required=True, help="Path to discussion_brief.json generated by intake_discussion.py")
    parser.add_argument("--draft", required=True, help="Path to drafted discussion text file (e.g. /app/work/draft.txt)")
    parser.add_argument("--json-out", default="", help="Optional path to write structured audit_report.json")
    args = parser.parse_args(argv)

    brief_path = Path(args.brief).resolve()
    draft_path = Path(args.draft).resolve()
    if not brief_path.is_file():
        print(f"ERROR: brief file not found: {brief_path}", file=sys.stderr)
        return 2
    if not draft_path.is_file():
        print(f"ERROR: draft file not found: {draft_path}", file=sys.stderr)
        return 2

    brief = json.loads(brief_path.read_text(encoding="utf-8"))
    draft_text = draft_path.read_text(encoding="utf-8")

    report = audit_draft(brief, draft_text)
    if args.json_out:
        out_p = Path(args.json_out).resolve()
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print_audit_summary(report)
    return 1 if report["status"] == "FAIL" else 0


if __name__ == "__main__":
    raise SystemExit(main())
