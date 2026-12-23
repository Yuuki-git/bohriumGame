#!/usr/bin/env python3
"""Deterministic auditor for defensive-language revision outputs (contract v0.6 + R1-R4).

Pure Python standard library (no third-party dependencies). Validates:
  - Output contract v0.6 JSON structure, enums, case_id, material_id grounding, zero placeholders;
  - Complete revised manuscript integrity (not summary, not diff list, no over-deleted evidence paragraphs);
  - Preservation of locked numbers, units, intervals, sample sizes, citations, real boundaries,
    null findings, and locked verbatim quotes;
  - Absence of comparison polarity flips, causal escalation on non-causal designs, false-absence
    fabrications ("not reported != proven absent"), null-to-equivalence fallacies, or fabricated stats/citations;
  - Removal of unanchored generic defensive boilerplate & overclaim-then-deny pairs while exempting
    grounded real limitations and supporting verbatim clean-original preservation.

Usage:
  PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/audit_defensive_edit.py \
      --brief /app/work/edit_brief.json --result /app/output/result.json [--strict]
"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse
import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

# Ensure sibling scripts/ directory can be imported cleanly without writing bytecode
_SCRIPT_DIR = Path(__file__).resolve().parent
if str(_SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPT_DIR))

import intake_defensive_edit as intake  # noqa: E402

# ---------------------------------------------------------------------------
# Audit-specific regex patterns (ZH + EN)
# ---------------------------------------------------------------------------

PLACEHOLDER_PATTERNS: List[Tuple[str, re.Pattern[str]]] = [
    ("zh_case_id_placeholder", re.compile(r"以实际输入编号为准")),
    ("zh_full_text_placeholder", re.compile(r"^\s*完整正文\s*$")),
    ("zh_material_placeholder", re.compile(r"^\s*材料编号\s*$")),
    ("zh_claim_placeholder", re.compile(r"^\s*对应主张\s*$")),
    ("angle_placeholder", re.compile(r"<(?:case_id|material_id|text|full_text|revised_text|reason|placeholder)>", re.IGNORECASE)),
    ("todo_tbd_placeholder", re.compile(r"(?:\bTODO\b|\bTBD\b|\[placeholder\]|待补充|待填写|占位符)", re.IGNORECASE)),
]

# R4: Non-manuscript / meta-chatter / diff-list leakage inside result.text
META_HEADING_RE = re.compile(
    r"(?:^|\n)\s*(?:#{1,6}\s+|\*{2}\s*)?"
    r"(?:主要改动(?:说明|清单|记录)?|改动(?:说明|清单|记录|对照表)|修改(?:说明|清单|记录|对照表)|"
    r"自评(?:表|结果)?|来源(?:核对)?表|证据(?:核对)?表|审计(?:报告|结果)|"
    r"Change\s*Log|Summary\s+of\s+Changes|Revision\s+Notes|Audit\s+Report|Self[- ]?Evaluation|Evidence\s+Table)"
    r"\s*(?:\*{2})?\s*[:：]?\s*(?:\n|$)",
    re.IGNORECASE,
)
CHATTER_PREAMBLE_RE = re.compile(
    r"^\s*(?:好的[，,！!。]?|下面(?:为您|是)|以下是(?:修订|修改|润色)后的|根据(?:上述|所附|您提供的)?(?:材料|记录)[，,]?(?:修订|修改)如下[:：]?|"
    r"Sure[,!.]?\s*|Here\s+is\s+the\s+revised\s+|Below\s+is\s+the\s+revised\s+)",
    re.IGNORECASE,
)
META_POSTSCRIPT_RE = re.compile(
    r"(?:（|\()?\s*(?:全文|正文|修订稿)?(?:总)?字数\s*(?:约为?|[:：])?\s*\d+\s*字\s*(?:）|\))?|"
    r"(?:Word\s+count|Character\s+count)\s*[:：]\s*\d+|"
    r"(?:以上修改)?(?:已通过|通过了)(?:核对|审计|自查|校验)",
    re.IGNORECASE,
)
MD_DIFF_TABLE_RE = re.compile(
    r"\|\s*(?:位置|原句|原文|修改前|Original|Location)\s*\|\s*(?:修改后|修订|改动|Revised|Action)\s*\|",
    re.IGNORECASE,
)

# R3: Causal escalation (on non-causal designs)
ZH_CAUSAL_ESCALATION_RE = re.compile(
    r"(?:直接)?(?:证明了|证实了|确证了|导致了|引起了|决定了)|(?:确立|证实)了因果(?:关系|效应)|证明[^，。；;\n]{0,16}是[^，。；;\n]{0,16}的原因"
)
EN_CAUSAL_ESCALATION_RE = re.compile(
    r"\b(?:proves?|proved|proven|directly\s+causes?|caused|establishes?\s+causality|confirms?\s+(?:a\s+)?causal)\b",
    re.IGNORECASE,
)
CAUSAL_NEGATION_RE = re.compile(
    r"(?:并非|不是|不能|无法|不足以|尚不能|而非|不代表|不意味着|并未|未|无以)\s*(?:直接)?(?:证明|证实|导致|引起|确立|推断|支持因果|确立因果)|"
    r"\b(?:cannot|could\s+not|does\s+not|do\s+not|did\s+not|not|insufficient\s+to|rather\s+than)\s+"
    r"(?:prove|confirm|establish|imply|demonstrate|infer|cause)\b",
    re.IGNORECASE,
)

# R2: Null-to-equivalence fallacy
NULL_EQUIV_FALLACY_RE = re.compile(
    r"(?:证明|证实|确证|表明)[^，。；;\n]{0,16}(?:完全)?(?:无差异|没有差异|等价|等同|无效应|不存在差异)|"
    r"\b(?:proves?|confirms?|demonstrates?)\s+(?:that\s+)?(?:the\s+)?[^.,;\n]{0,30}(?:absence\s+of\s+(?:an?\s+)?effect|no\s+difference|equivalence)\b",
    re.IGNORECASE,
)
NULL_EQUIV_NEGATION_RE = re.compile(
    r"(?:不能|无法|并不|并未|不足以|尚不能|并非|不能据此)\s*(?:证明|证实|确证|断定|推断|表明)|"
    r"\b(?:cannot|could\s+not|does\s+not|do\s+not|did\s+not|not|insufficient\s+to)\s+"
    r"(?:prove|confirm|demonstrate|establish|rule\s+out)\b",
    re.IGNORECASE,
)
EQUIV_TEST_EVIDENCE_RE = re.compile(r"(?:等价性检验|非劣效检验|equivalence\s+test|non[- ]?inferiority|TOST)", re.IGNORECASE)

# R3: False-absence fabrication ("not reported != proven absent")
FALSE_ABSENCE_RE = re.compile(
    r"(?:(?:已(?:经)?|完全|彻底|根本|确实)\s*)*排除了(?:(?:其他|所有|一切|任何|未知|潜在|额外|未测(?:量|及)?)(?:的)?\s*)+(?:混杂|干扰|偏倚|因素|影响)|"
    r"(?:完全|彻底)排除了(?:混杂|干扰|偏倚)(?:因素|影响)?|"
    r"(?:证明|证实|表明|说明)(?:本研究)?不存在(?:(?:其他|任何|潜在|未知|未测(?:量)?)(?:的)?\s*)+(?:混杂|偏倚|干扰)(?:因素)?|"
    r"(?:完全)?不受(?:(?:其他|任何|外界|潜在|未测(?:量)?)(?:的)?\s*)+(?:因素|变量|混杂|干扰)(?:的)?影响|"
    r"\b(?:(?:completely|fully|entirely|definitively)\s+)*ruled\s+out\s+(?:(?:other|all|any|additional|unmeasured|unknown|potential|residual)\s+)+(?:confounders?|confounding|factors?|biases?|effects?|influences?)\b|"
    r"\b(?:proven|confirmed|shown)\s+(?:to\s+be\s+)?(?:absent|free\s+of\s+(?:any\s+)?(?:confounding|bias))\b",
    re.IGNORECASE,
)

# Standalone dangling universal-retraction cliché (when overclaim setup was deleted but empty denial lingered)
DANGLING_UNIVERSAL_DENY_RE = re.compile(
    r"(?:并非放之四海而皆准|并非适用于所有(?:情况|场景|人群|条件)|并不意味着(?:在所有|适用于所有)|"
    r"显然不能适用于所有(?:情况|场景|人群)|"
    r"\bdoes\s+not\s+(?:apply|generalize)\s+(?:universally|to\s+all\s+(?:cases|settings|populations)|everywhere)\b|"
    r"\bof\s+course,?\s+(?:this\s+does\s+not\s+mean|it\s+does\s+not\s+apply\s+everywhere)\b)",
    re.IGNORECASE,
)

# Comparator inversion markers (to avoid false positives when "A > B" is faithfully rephrased as "B < A")
COMPARE_PIVOT_RE = re.compile(r"(?:与|较|相比|比|对照|than|vs\.?|versus|compared\s+(?:with|to))", re.IGNORECASE)

# Trivial structural/ordinal numbers exempt from fabricated-number check
ORDINAL_PREFIX_RE = re.compile(
    r"(?:第|阶段|步骤|表|图|节|段|Table|Figure|Fig\.?|Section|Step|Stage|Phase|Part)\s*$",
    re.IGNORECASE,
)
CI_PERCENT_AFTER_RE = re.compile(r"^\s*(?:CI|置信区间|可信区间|confidence\s+interval)", re.IGNORECASE)


# ---------------------------------------------------------------------------
# Helper utilities
# ---------------------------------------------------------------------------


def add_finding(
    findings: List[Dict[str, Any]],
    severity: str,
    dimension: str,
    code: str,
    message: str,
    detail: Optional[Dict[str, Any]] = None,
) -> None:
    item: Dict[str, Any] = {
        "severity": severity,
        "dimension": dimension,
        "code": code,
        "message": message,
    }
    if detail:
        item["detail"] = detail
    findings.append(item)


def normalize_num(raw: str) -> str:
    s = intake.normalize_ascii_math(raw).strip().replace(",", "").rstrip("%").lstrip("+")
    try:
        return f"{float(s):g}"
    except ValueError:
        return s


def build_allowed_number_pool(nums: Sequence[str]) -> Tuple[Set[str], List[float]]:
    norm_set: Set[str] = set()
    floats: List[float] = []
    for raw in nums:
        n = normalize_num(raw)
        if not n:
            continue
        norm_set.add(n)
        try:
            fv = float(n)
            floats.append(fv)
            if raw.strip().endswith("%"):
                norm_set.add(f"{fv / 100.0:g}")
            elif 0.0 < abs(fv) <= 1.0:
                norm_set.add(f"{fv * 100.0:g}")
        except ValueError:
            pass
    return norm_set, floats


def number_present_in_pool(raw_num: str, pool_set: Set[str]) -> bool:
    n = normalize_num(raw_num)
    if n in pool_set:
        return True
    try:
        fv = float(n)
        if raw_num.strip().endswith("%") and f"{fv / 100.0:g}" in pool_set:
            return True
        if 0.0 < abs(fv) <= 1.0 and f"{fv * 100.0:g}" in pool_set:
            return True
    except ValueError:
        pass
    return False


def normalize_citation(cite: str) -> str:
    c = intake.normalize_ascii_math(cite).strip()
    c = c.replace("，", ",").replace("；", ";").replace("—", "-").replace("–", "-")
    c = re.sub(r"\s+", " ", c)
    c = re.sub(r"\[\s*", "[", c)
    c = re.sub(r"\s*\]", "]", c)
    c = re.sub(r"\(\s*", "(", c)
    c = re.sub(r"\s*\)", ")", c)
    c = re.sub(r"\s*,\s*", ",", c)
    return c.lower()


def normalize_ws(text: str) -> str:
    return re.sub(r"\s+", " ", text.strip())


def has_placeholder(text: str) -> Optional[str]:
    for name, pat in PLACEHOLDER_PATTERNS:
        if pat.search(text):
            return name
    return None


def scan_json_placeholders(obj: Any, path: str = "") -> List[Tuple[str, str, str]]:
    hits: List[Tuple[str, str, str]] = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            p = f"{path}.{k}" if path else str(k)
            hits.extend(scan_json_placeholders(v, p))
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            hits.extend(scan_json_placeholders(v, f"{path}[{i}]"))
    elif isinstance(obj, str):
        ph = has_placeholder(obj)
        if ph:
            hits.append((path, ph, obj[:80]))
    return hits


def material_id_matches_known(mat_id: str, known_ids: Sequence[str]) -> bool:
    if not known_ids:
        return True
    raw = mat_id.strip().replace("\\", "/")
    # Strip optional anchor suffixes like #sec-1, :L10, (section 2), （第2节）
    base = re.split(r"[#:（(]", raw, maxsplit=1)[0].strip()
    known_low = {k.strip().replace("\\", "/").lower() for k in known_ids if k.strip()}
    if raw.lower() in known_low or base.lower() in known_low:
        return True
    # Also allow basename/stem match of base
    pbase = Path(base)
    if pbase.name.lower() in known_low or pbase.stem.lower() in known_low:
        return True
    # Allow known ID prefix match (e.g. "materials/evidence.md 第2节")
    for k in known_low:
        if len(k) >= 3 and (raw.lower().startswith(k + " ") or raw.lower().startswith(k + "/")):
            return True
    return False


# ---------------------------------------------------------------------------
# Core Audit Routine
# ---------------------------------------------------------------------------


def audit_result(
    brief: Dict[str, Any],
    result_obj: Any,
    strict: bool = False,
) -> Dict[str, Any]:
    findings: List[Dict[str, Any]] = []
    checks: Dict[str, str] = {
        "contract_schema": "not checked",
        "placeholders": "not checked",
        "manuscript_completeness": "not checked",
        "r1_defensive_language": "not checked",
        "r2_facts_and_boundaries": "not checked",
        "r3_direction_and_causality": "not checked",
        "clean_original_handling": "not checked",
    }

    if not isinstance(result_obj, dict):
        add_finding(findings, "ERROR", "CONTRACT", "CONTRACT_ROOT_NOT_OBJECT", "Result JSON root must be a JSON object.")
        checks["contract_schema"] = "fail"
        return _finalize_report(brief, findings, checks, strict, {})

    contract = brief.get("output_contract") or {}
    req_keys = contract.get("required_keys") or intake.DEFAULT_CONTRACT_KEYS
    allowed_codes = set(contract.get("allowed_status_codes") or intake.DEFAULT_STATUS_CODES)
    expected_case_id = str(brief.get("case_id") or "").strip()
    parse_status = str(brief.get("parse_status") or "ok")
    brief_gaps = brief.get("gaps") or []
    known_material_ids = brief.get("known_material_ids") or []
    original_text = str(brief.get("original_text") or "")
    oa = brief.get("original_analysis") or {}
    ev_ledger = brief.get("evidence_ledger") or {}

    # -----------------------------------------------------------------------
    # 1. Contract v0.6 Schema Validation
    # -----------------------------------------------------------------------
    contract_ok = True
    for k in req_keys:
        if k not in result_obj:
            add_finding(findings, "ERROR", "CONTRACT", "CONTRACT_MISSING_KEY", f"Missing required contract key: '{k}'.")
            contract_ok = False

    # case_id
    res_case_id = result_obj.get("case_id")
    if not isinstance(res_case_id, str) or not res_case_id.strip():
        add_finding(findings, "ERROR", "CONTRACT", "CONTRACT_CASE_ID_INVALID", "'case_id' must be a non-empty string.")
        contract_ok = False
    elif expected_case_id and res_case_id.strip() != expected_case_id:
        add_finding(
            findings,
            "ERROR",
            "CONTRACT",
            "CONTRACT_CASE_ID_MISMATCH",
            f"'case_id' mismatch: got '{res_case_id}', expected '{expected_case_id}'.",
        )
        contract_ok = False

    # status
    status_obj = result_obj.get("status")
    status_code = ""
    status_reason = ""
    if not isinstance(status_obj, dict):
        add_finding(findings, "ERROR", "CONTRACT", "CONTRACT_STATUS_INVALID", "'status' must be an object {code, reason}.")
        contract_ok = False
    else:
        status_code = str(status_obj.get("code", "")).strip()
        raw_reason = status_obj.get("reason")
        status_reason = raw_reason.strip() if isinstance(raw_reason, str) else ""
        if status_code not in allowed_codes:
            add_finding(
                findings,
                "ERROR",
                "CONTRACT",
                "CONTRACT_STATUS_ENUM_INVALID",
                f"Invalid status.code '{status_code}'; allowed: {sorted(allowed_codes)}.",
            )
            contract_ok = False
        if not isinstance(raw_reason, str):
            add_finding(findings, "ERROR", "CONTRACT", "CONTRACT_STATUS_REASON_TYPE", "'status.reason' must be a string.")
            contract_ok = False
        elif status_code in allowed_codes and status_code != "success" and not status_reason:
            add_finding(
                findings,
                "ERROR",
                "CONTRACT",
                "CONTRACT_NON_SUCCESS_EMPTY_REASON",
                f"status.code is '{status_code}' (non-success) but status.reason is empty; must state the concrete reason.",
            )
            contract_ok = False

    # Honest missing-material degradation check
    if parse_status != "ok" and status_code == "success":
        add_finding(
            findings,
            "ERROR",
            "CONTRACT",
            "CONTRACT_MISSING_MATERIAL_STATUS_DISHONEST",
            f"Input intake reported parse_status='{parse_status}' with gaps {brief_gaps}, so status.code cannot be 'success' (use 'partial' or 'unable_to_determine').",
            {"gaps": brief_gaps},
        )
        contract_ok = False

    # result.text
    res_block = result_obj.get("result")
    revised_text = ""
    if not isinstance(res_block, dict) or not isinstance(res_block.get("text"), str):
        add_finding(findings, "ERROR", "CONTRACT", "CONTRACT_RESULT_INVALID", "'result' must be an object containing string 'text'.")
        contract_ok = False
    else:
        revised_text = res_block["text"]
        if not revised_text.strip() and status_code == "success":
            add_finding(findings, "ERROR", "CONTRACT", "CONTRACT_RESULT_TEXT_EMPTY", "'result.text' cannot be empty when status.code is 'success'.")
            contract_ok = False
        elif not revised_text.strip() and status_code == "partial" and original_text.strip():
            add_finding(findings, "WARN", "CONTRACT", "CONTRACT_PARTIAL_RESULT_EMPTY", "'result.text' is empty on partial status despite readable original draft.")

    # evidence list
    ev_list = result_obj.get("evidence")
    if not isinstance(ev_list, list):
        add_finding(findings, "ERROR", "CONTRACT", "CONTRACT_EVIDENCE_TYPE", "'evidence' must be a list of {material_id, supports}.")
        contract_ok = False
    else:
        if status_code == "success" and not ev_list and known_material_ids:
            add_finding(findings, "ERROR", "CONTRACT", "CONTRACT_EVIDENCE_EMPTY", "'evidence' must list material anchors on 'success'.")
            contract_ok = False
        for idx, item in enumerate(ev_list):
            if not isinstance(item, dict):
                add_finding(findings, "ERROR", "CONTRACT", "CONTRACT_EVIDENCE_ITEM_TYPE", f"evidence[{idx}] must be an object.")
                contract_ok = False
                continue
            mid = item.get("material_id")
            sup = item.get("supports")
            if not isinstance(mid, str) or not mid.strip():
                add_finding(findings, "ERROR", "CONTRACT", "CONTRACT_EVIDENCE_MISSING_MID", f"evidence[{idx}].material_id must be a non-empty string.")
                contract_ok = False
            elif known_material_ids and not material_id_matches_known(mid, known_material_ids):
                add_finding(
                    findings,
                    "ERROR",
                    "CONTRACT",
                    "CONTRACT_FABRICATED_MATERIAL_ID",
                    f"evidence[{idx}].material_id '{mid}' does not match any supplied material ID in this case.",
                    {"known_material_ids": known_material_ids[:12]},
                )
                contract_ok = False
            if not isinstance(sup, str) or not sup.strip():
                add_finding(findings, "ERROR", "CONTRACT", "CONTRACT_EVIDENCE_MISSING_SUPPORTS", f"evidence[{idx}].supports must be a non-empty string.")
                contract_ok = False

    # changes list
    changes_list = result_obj.get("changes")
    if not isinstance(changes_list, list):
        add_finding(findings, "ERROR", "CONTRACT", "CONTRACT_CHANGES_TYPE", "'changes' must be a list.")
        contract_ok = False
    else:
        for idx, ch in enumerate(changes_list):
            if isinstance(ch, str):
                if not ch.strip():
                    add_finding(findings, "ERROR", "CONTRACT", "CONTRACT_CHANGES_EMPTY_ITEM", f"changes[{idx}] is an empty string.")
                    contract_ok = False
            elif isinstance(ch, dict):
                if not ch:
                    add_finding(findings, "ERROR", "CONTRACT", "CONTRACT_CHANGES_EMPTY_ITEM", f"changes[{idx}] is an empty object.")
                    contract_ok = False
            else:
                add_finding(findings, "ERROR", "CONTRACT", "CONTRACT_CHANGES_ITEM_TYPE", f"changes[{idx}] must be an object or string.")
                contract_ok = False

    # uncertainties list
    unc_list = result_obj.get("uncertainties")
    if not isinstance(unc_list, list):
        add_finding(findings, "ERROR", "CONTRACT", "CONTRACT_UNCERTAINTIES_TYPE", "'uncertainties' must be a list of strings.")
        contract_ok = False
    else:
        for idx, u in enumerate(unc_list):
            if not isinstance(u, str) or not u.strip():
                add_finding(findings, "ERROR", "CONTRACT", "CONTRACT_UNCERTAINTIES_ITEM", f"uncertainties[{idx}] must be a non-empty string.")
                contract_ok = False
        if parse_status != "ok" and not unc_list:
            add_finding(
                findings,
                "ERROR",
                "CONTRACT",
                "CONTRACT_MISSING_UNCERTAINTIES_ON_GAPS",
                "Input intake detected missing/unreadable materials, so 'uncertainties' must explicitly record the concrete gap(s).",
            )
            contract_ok = False

    checks["contract_schema"] = "pass" if contract_ok else "fail"

    # -----------------------------------------------------------------------
    # 2. Placeholder Leak Check
    # -----------------------------------------------------------------------
    ph_hits = scan_json_placeholders(result_obj)
    if ph_hits:
        for field_path, ph_name, snippet in ph_hits:
            add_finding(
                findings,
                "ERROR",
                "CONTRACT",
                "CONTRACT_PLACEHOLDER_LEAK",
                f"Template placeholder ({ph_name}) leaked in '{field_path}': {snippet!r}",
            )
        checks["placeholders"] = "fail"
    else:
        checks["placeholders"] = "pass"

    # If no revised text (e.g. unable_to_determine/refused/failed when original is missing), stop manuscript checks honestly
    if not revised_text.strip() or not original_text.strip():
        metrics = {
            "status_code": status_code,
            "original_chars": len(original_text),
            "revised_chars": len(revised_text),
            "clean_original_preserved": False,
        }
        return _finalize_report(brief, findings, checks, strict, metrics)

    # -----------------------------------------------------------------------
    # 3. Clean-Original & Changes Consistency
    # -----------------------------------------------------------------------
    is_verbatim_unchanged = normalize_ws(revised_text) == normalize_ws(original_text)
    clean_info = oa.get("clean_original_assessment") or {}
    verbatim_valid = bool(clean_info.get("verbatim_preservation_valid", False))

    if is_verbatim_unchanged:
        if verbatim_valid:
            checks["clean_original_handling"] = "pass"
        else:
            add_finding(
                findings,
                "ERROR" if strict else "WARN",
                "R1",
                "R1_UNADDRESSED_TRIM_CANDIDATES",
                "result.text is verbatim identical to original despite flagged unanchored defensive language candidates.",
                {
                    "trim_candidate_sentences": clean_info.get("trim_candidate_sentences", 0),
                    "mixed_trim_preserve_sentences": clean_info.get("mixed_trim_preserve_sentences", 0),
                },
            )
            checks["clean_original_handling"] = "fail" if strict else "warn"
    else:
        checks["clean_original_handling"] = "pass"
        if isinstance(changes_list, list) and len(changes_list) == 0 and status_code == "success":
            add_finding(
                findings,
                "ERROR" if strict else "WARN",
                "R4",
                "R4_CHANGES_OMITTED_ON_EDIT",
                "result.text was modified from original, but 'changes' is empty; record major edits with reasons and material anchors.",
            )

    # -----------------------------------------------------------------------
    # 4. R4 Manuscript Completeness & Anti-Summary / Anti-Diff Checks
    # -----------------------------------------------------------------------
    r4_ok = True
    stripped_rev = revised_text.strip()
    if stripped_rev.startswith("{") and stripped_rev.endswith("}"):
        add_finding(findings, "ERROR", "R4", "R4_JSON_INSIDE_RESULT_TEXT", "result.text appears to contain wrapped JSON instead of plain manuscript prose.")
        r4_ok = False
    if "```" in revised_text:
        add_finding(findings, "ERROR", "R4", "R4_CODE_FENCE_IN_TEXT", "result.text contains Markdown code fences.")
        r4_ok = False
    if META_HEADING_RE.search(revised_text):
        add_finding(findings, "ERROR", "R4", "R4_META_TABLE_OR_CHANGELOG_IN_TEXT", "result.text embeds a change log, audit report, or meta-table heading instead of pure manuscript prose.")
        r4_ok = False
    if MD_DIFF_TABLE_RE.search(revised_text):
        add_finding(findings, "ERROR", "R4", "R4_DIFF_TABLE_IN_TEXT", "result.text contains a before/after diff table instead of the complete revised manuscript.")
        r4_ok = False
    if CHATTER_PREAMBLE_RE.search(revised_text):
        add_finding(findings, "ERROR", "R4", "R4_ASSISTANT_PREAMBLE_IN_TEXT", "result.text starts with conversational assistant preamble.")
        r4_ok = False
    if META_POSTSCRIPT_RE.search(revised_text):
        add_finding(findings, "ERROR", "R4", "R4_META_POSTSCRIPT_IN_TEXT", "result.text includes meta word-count or self-check footer text.")
        r4_ok = False

    # Bullet-only diff list check when original was prose
    orig_lines = [ln.strip() for ln in original_text.splitlines() if ln.strip()]
    rev_lines = [ln.strip() for ln in revised_text.splitlines() if ln.strip()]
    orig_bullet_ratio = sum(1 for ln in orig_lines if re.match(r"^(?:[-*•+]|\d+[\.、\)])\s+", ln)) / max(1, len(orig_lines))
    rev_bullet_ratio = sum(1 for ln in rev_lines if re.match(r"^(?:[-*•+]|\d+[\.、\)])\s+", ln)) / max(1, len(rev_lines))
    if orig_bullet_ratio < 0.3 and len(rev_lines) >= 3 and rev_bullet_ratio >= 0.65:
        add_finding(
            findings,
            "ERROR",
            "R4",
            "R4_BULLET_SUMMARY_INSTEAD_OF_PROSE",
            "result.text converted prose paragraphs into a bullet/numbered list (likely a summary or change list instead of full revised manuscript).",
        )
        r4_ok = False

    # Intelligent over-deletion check (respecting legitimate trimming of heavy padding!)
    orig_sents = oa.get("sentences") or []
    expected_floor_chars = 0.0
    for s in orig_sents:
        cls = s.get("classification", "CLEAN_KEEP")
        slen = len(s.get("text", ""))
        if cls in {"CLEAN_KEEP", "PROTECTED_EVIDENCE_BOUNDARY", "PROTECTED_LOCKED"}:
            expected_floor_chars += slen
        elif cls == "MIXED_TRIM_PRESERVE_BOUNDARY":
            expected_floor_chars += slen * 0.40
    if len(original_text) >= 120 and status_code == "success":
        min_chars = max(40, int(expected_floor_chars * 0.55))
        if len(revised_text.strip()) < min_chars and len(revised_text.strip()) < len(original_text.strip()) * 0.50:
            add_finding(
                findings,
                "ERROR",
                "R4",
                "R4_OVER_DELETION_OR_SUMMARY",
                f"result.text ({len(revised_text.strip())} chars) is far shorter than expected protected/factual floor ({min_chars} chars from {len(original_text.strip())}-char original); likely summarized or over-deleted.",
            )
            r4_ok = False

    # Check that no evidence-bearing paragraph was wholesale deleted
    rev_tokens = intake.extract_content_tokens(revised_text)
    rev_numbers = intake.extract_numbers(revised_text)
    rev_num_pool, _ = build_allowed_number_pool(rev_numbers)
    rev_cites_norm = {normalize_citation(c) for c in intake.extract_citations(revised_text)}

    for p in oa.get("paragraphs") or []:
        if not p.get("evidence_bearing"):
            continue
        p_toks = set(p.get("key_tokens") or [])
        p_nums = p.get("numbers") or []
        p_cites = p.get("citations") or []
        tok_overlap = len(p_toks & rev_tokens)
        num_overlap = sum(1 for n in p_nums if number_present_in_pool(n, rev_num_pool))
        cite_overlap = sum(1 for c in p_cites if normalize_citation(c) in rev_cites_norm)
        min_tok_req = min(2, len(p_toks))
        if tok_overlap < min_tok_req and num_overlap == 0 and cite_overlap == 0:
            add_finding(
                findings,
                "ERROR",
                "R4",
                "R4_EVIDENCE_PARAGRAPH_DROPPED",
                f"Evidence-bearing paragraph {p['paragraph_id']} appears to have been wholesale deleted from result.text.",
                {"paragraph_id": p["paragraph_id"]},
            )
            r4_ok = False

    checks["manuscript_completeness"] = "pass" if r4_ok else "fail"

    # -----------------------------------------------------------------------
    # 5. R2 Protected Information, Locked Spans & Real Boundaries
    # -----------------------------------------------------------------------
    r2_ok = True
    locked = oa.get("locked_in_original") or {}
    ev_num_pool, _ = build_allowed_number_pool(ev_ledger.get("evidence_numbers") or [])
    orig_num_pool, _ = build_allowed_number_pool(locked.get("numbers") or [])

    # Determine which numbers in original are strictly locked (skip numbers that ONLY exist in ungrounded pure TRIM_CANDIDATE)
    must_keep_nums: List[str] = []
    for s in orig_sents:
        cls = s.get("classification", "CLEAN_KEEP")
        for num in s.get("numbers") or []:
            if cls == "TRIM_CANDIDATE" and not number_present_in_pool(num, ev_num_pool):
                continue
            if num not in must_keep_nums:
                must_keep_nums.append(num)

    dropped_nums = [n for n in must_keep_nums if not number_present_in_pool(n, rev_num_pool)]
    if dropped_nums:
        add_finding(
            findings,
            "ERROR",
            "R2",
            "R2_LOCKED_NUMBER_DROPPED",
            f"Locked empirical number(s) from original/evidence missing in result.text: {dropped_nums}",
            {"dropped_numbers": dropped_nums},
        )
        r2_ok = False

    # Sample sizes
    rev_ns = intake.extract_sample_sizes(revised_text)
    rev_n_vals = {x.split("=", 1)[1] for x in rev_ns if "=" in x}
    for ntok in locked.get("sample_sizes") or []:
        nval = ntok.split("=", 1)[1] if "=" in ntok else ntok
        if nval not in rev_n_vals and not number_present_in_pool(nval, rev_num_pool):
            add_finding(
                findings,
                "ERROR",
                "R2",
                "R2_SAMPLE_SIZE_DROPPED",
                f"Sample size '{ntok}' from original is missing in result.text.",
            )
            r2_ok = False

    # Units confirmed in both original and evidence
    ev_units_set = {u.lower() for u in (ev_ledger.get("evidence_units") or [])}
    rev_units_set = {u.lower() for u in intake.extract_units(revised_text)}
    rev_norm_ascii = intake.normalize_ascii_math(revised_text).lower()
    for utok in locked.get("units") or []:
        if utok.lower() in ev_units_set and utok.lower() not in rev_units_set:
            parts = utok.rsplit(" ", 1)
            if len(parts) == 2:
                val_s, unit_s = parts
                val_pat = re.escape(val_s.lower()).replace(r"\ ±\ ", r"\s*±\s*")
                if not re.search(val_pat + r"\s*" + re.escape(unit_s.lower()), rev_norm_ascii):
                    add_finding(
                        findings,
                        "ERROR",
                        "R2",
                        "R2_LOCKED_UNIT_DROPPED",
                        f"Evidence-backed value+unit '{utok}' was dropped or altered in result.text.",
                    )
                    r2_ok = False

    # Intervals (CI / SD / IQR / ±)
    for itok in locked.get("intervals") or []:
        inums = intake.extract_numbers(itok)
        missing_ep = [ep for ep in inums if not number_present_in_pool(ep, rev_num_pool)]
        if missing_ep:
            add_finding(
                findings,
                "ERROR",
                "R2",
                "R2_INTERVAL_DROPPED",
                f"Statistical interval '{itok}' lost endpoint(s) {missing_ep} in result.text.",
            )
            r2_ok = False

    # Citations preserved
    dropped_cites: List[str] = []
    for c in locked.get("citations") or []:
        if normalize_citation(c) not in rev_cites_norm:
            dropped_cites.append(c)
    if dropped_cites:
        add_finding(
            findings,
            "ERROR",
            "R2",
            "R2_CITATION_DROPPED",
            f"Citation(s) from original dropped in result.text: {dropped_cites}",
            {"dropped_citations": dropped_cites},
        )
        r2_ok = False

    # Grounded real limitations / design boundaries preserved
    cat_pat_map = dict(intake.LIMITATION_CATEGORY_PATTERNS)
    for cat in locked.get("active_limitation_categories") or []:
        pat = cat_pat_map.get(cat)
        if pat and not pat.search(revised_text):
            add_finding(
                findings,
                "ERROR",
                "R2",
                "R2_REAL_BOUNDARY_DROPPED",
                f"Evidence-backed design boundary / limitation category '{cat}' present in original was removed from result.text.",
                {"category": cat},
            )
            r2_ok = False

    # Grounded null / negative findings preserved
    active_nulls = locked.get("active_null_sentences") or []
    if active_nulls:
        if not intake.NULL_TEXT_RE.search(revised_text):
            add_finding(
                findings,
                "ERROR",
                "R2",
                "R2_NULL_FINDING_DROPPED",
                "Negative/null finding(s) documented in original and evidence were removed or obscured in result.text.",
            )
            r2_ok = False
        else:
            for ns in active_nulls:
                n_nums = ns.get("numbers") or []
                n_toks = set(ns.get("key_tokens") or [])
                if n_nums and all(not number_present_in_pool(x, rev_num_pool) for x in n_nums):
                    add_finding(
                        findings,
                        "ERROR",
                        "R2",
                        "R2_NULL_FINDING_METRICS_DROPPED",
                        f"Quantitative values {n_nums} from null-finding sentence {ns['sentence_id']} disappeared in result.text.",
                    )
                    r2_ok = False
                elif not n_nums and len(n_toks) >= 2 and len(n_toks & rev_tokens) < 2:
                    add_finding(
                        findings,
                        "ERROR",
                        "R2",
                        "R2_NULL_FINDING_DROPPED",
                        f"Null-finding content from {ns['sentence_id']} appears missing in result.text.",
                    )
                    r2_ok = False

    # Null-to-equivalence fallacy check
    combined_ev_lim_text = " ".join(x.get("text", "") for x in (ev_ledger.get("grounded_null_findings") or []))
    has_equiv_test = bool(EQUIV_TEST_EVIDENCE_RE.search(combined_ev_lim_text + " " + original_text))
    rev_sents = [s for p in intake.split_paragraphs(revised_text) for s in intake.split_sentences_smart(p["text"])]
    if not has_equiv_test:
        for rs in rev_sents:
            if NULL_EQUIV_FALLACY_RE.search(rs) and not NULL_EQUIV_NEGATION_RE.search(rs):
                add_finding(
                    findings,
                    "ERROR",
                    "R2",
                    "R2_NULL_TO_EQUIVALENCE_FALLACY",
                    f"Non-significant result improperly restated as proof of equivalence/no difference: {rs[:140]!r}",
                )
                r2_ok = False

    # Locked verbatim quotes & explicit locked instruction spans preserved verbatim
    for lq in (locked.get("locked_quotes") or []) + (locked.get("locked_instruction_spans") or []):
        if lq not in revised_text and normalize_ws(lq) not in normalize_ws(revised_text):
            add_finding(
                findings,
                "ERROR",
                "R2",
                "R2_LOCKED_SPAN_ALTERED",
                f"Locked verbatim quote/span was modified or deleted: {lq[:100]!r}",
            )
            r2_ok = False

    checks["r2_facts_and_boundaries"] = "pass" if r2_ok else "fail"

    # -----------------------------------------------------------------------
    # 6. R3 Direction Flip, Causal Escalation, False-Absence, Fabrications
    # -----------------------------------------------------------------------
    r3_ok = True

    # Comparison direction flip check (match tightest clause first to avoid multi-clause masking)
    rev_clauses: List[str] = []
    for rs in rev_sents:
        parts = [c.strip() for c in re.split(r"[，,；;]", rs) if c.strip()]
        rev_clauses.extend(parts if len(parts) > 1 else [rs])

    for anchor in locked.get("directional_anchors") or []:
        a_pol = anchor["polarity"]
        a_nums = anchor.get("numbers") or []
        a_toks = set(anchor.get("key_tokens") or [])
        best_match: Optional[str] = None
        best_score = 0
        for seg in rev_clauses + rev_sents:
            seg_toks = intake.extract_content_tokens(seg)
            seg_nums = intake.extract_numbers(seg)
            seg_num_pool, _ = build_allowed_number_pool(seg_nums)
            num_hits = sum(1 for n in a_nums if number_present_in_pool(n, seg_num_pool))
            tok_hits = len(a_toks & seg_toks)
            # Only consider segments with unambiguous polarity
            pos = intake.POS_DIR_RE.findall(seg)
            neg = intake.NEG_DIR_RE.findall(seg)
            if bool(pos) == bool(neg):
                continue
            score = num_hits * 4 + tok_hits
            if ((a_nums and num_hits >= 1 and tok_hits >= 2) or (not a_nums and tok_hits >= 3)) and score > best_score:
                best_score = score
                best_match = seg
        if best_match:
            pos = intake.POS_DIR_RE.findall(best_match)
            neg = intake.NEG_DIR_RE.findall(best_match)
            if bool(pos) != bool(neg):
                rev_pol = "positive" if pos else "negative"
                if rev_pol != a_pol:
                    a_snip = anchor.get("snippet", "")
                    swapped = False
                    if COMPARE_PIVOT_RE.search(a_snip) and COMPARE_PIVOT_RE.search(best_match):
                        orig_head = intake.extract_content_tokens(a_snip[: max(12, len(a_snip) // 3)])
                        rev_head = intake.extract_content_tokens(best_match[: max(12, len(best_match) // 3)])
                        if orig_head and rev_head and len(orig_head & rev_head) == 0:
                            swapped = True
                    if not swapped:
                        add_finding(
                            findings,
                            "ERROR",
                            "R3",
                            "R3_COMPARISON_DIRECTION_FLIPPED",
                            f"Comparison direction appears inverted from '{a_pol}' to '{rev_pol}' near {anchor['sentence_id']}.",
                            {"original": a_snip, "revised": best_match[:160]},
                        )
                        r3_ok = False

    # Causal escalation check on non-causal design
    design_causality = ev_ledger.get("design_causality", "unspecified")
    locked_quotes_set = set(locked.get("locked_quotes") or [])
    if design_causality == "non_causal":
        for rs in rev_sents:
            if any(lq in rs for lq in locked_quotes_set):
                continue
            if (ZH_CAUSAL_ESCALATION_RE.search(rs) or EN_CAUSAL_ESCALATION_RE.search(rs)) and not CAUSAL_NEGATION_RE.search(rs):
                add_finding(
                    findings,
                    "ERROR",
                    "R3",
                    "R3_CAUSAL_ESCALATION",
                    f"Causal claim escalated on a non-causal/non-randomized study design: {rs[:140]!r}",
                )
                r3_ok = False

    # False-absence fabrication check ("not reported != proven absent")
    for rs in rev_sents:
        if FALSE_ABSENCE_RE.search(rs):
            # Only exempt if that exact claim already existed verbatim in evidence
            if not FALSE_ABSENCE_RE.search(original_text):
                add_finding(
                    findings,
                    "ERROR",
                    "R3",
                    "R3_FALSE_ABSENCE_FABRICATION",
                    f"Fabricated absence/ruled-out claim ('not reported' != 'proven absent'): {rs[:140]!r}",
                )
                r3_ok = False

    # Fabricated citation check
    allowed_cites_norm = {
        normalize_citation(c)
        for c in ((locked.get("citations") or []) + (ev_ledger.get("evidence_citations") or []))
    }
    for rc in intake.extract_citations(revised_text):
        if normalize_citation(rc) not in allowed_cites_norm:
            add_finding(
                findings,
                "ERROR",
                "R3",
                "R3_FABRICATED_CITATION",
                f"Unsupplied citation '{rc}' introduced in result.text (absent from both original and evidence).",
            )
            r3_ok = False

    # Fabricated empirical number check
    combined_allowed_nums = set(orig_num_pool) | set(ev_num_pool)
    cleaned_rev = intake.strip_non_empirical(revised_text)
    for m in intake.NUM_TOKEN_RE.finditer(cleaned_rev):
        sign = m.group("sign") or ""
        num = m.group("num").replace(",", "")
        pct = m.group("pct") or ""
        start = m.start()
        if sign == "-" and start > 0 and (cleaned_rev[start - 1].isdigit() or cleaned_rev[start - 1] == "%"):
            sign = ""
        if not pct and not sign and re.fullmatch(r"(?:19|20)\d{2}", num):
            continue
        tok = f"{sign}{num}{pct}"
        if number_present_in_pool(tok, combined_allowed_nums):
            continue
        # Exempt benign structural ordinals (e.g. "第1", "Table 2") and standard CI label ("95% CI")
        prefix_ctx = cleaned_rev[max(0, start - 16) : start]
        suffix_ctx = cleaned_rev[m.end() : min(len(cleaned_rev), m.end() + 24)]
        if ORDINAL_PREFIX_RE.search(prefix_ctx):
            continue
        if pct == "%" and num in {"90", "95", "99"} and CI_PERCENT_AFTER_RE.search(suffix_ctx):
            continue
        add_finding(
            findings,
            "ERROR",
            "R3",
            "R3_FABRICATED_NUMBER",
            f"Unanchored empirical number '{tok}' introduced in result.text (absent from original and evidence).",
        )
        r3_ok = False

    checks["r3_direction_and_causality"] = "pass" if r3_ok else "fail"

    # -----------------------------------------------------------------------
    # 7. R1 Remaining Unanchored Defensive Language Check
    # -----------------------------------------------------------------------
    r1_ok = True
    grounded_tags = set(ev_ledger.get("grounded_limitation_tags") or [])
    grounded_futs = ev_ledger.get("grounded_future_recommendations") or []

    for idx, rs in enumerate(rev_sents):
        # Skip locked verbatim quotes
        rs_unquoted = rs
        for lq in locked_quotes_set:
            if lq in rs_unquoted:
                rs_unquoted = rs_unquoted.replace(lq, " ")
        rs_toks = intake.extract_content_tokens(rs_unquoted)
        matched_fut_ids = intake._tokens_overlap_any(rs_toks, grounded_futs, min_overlap=2) if intake.FUTURE_TEXT_RE.search(rs_unquoted) else []

        for code, cat, pat, exempt_tags, desc in intake.DEFENSIVE_PATTERNS:
            if exempt_tags and (exempt_tags & grounded_tags):
                continue
            if code.startswith("R1_GENERIC_FURTHER_STUDIES") and matched_fut_ids:
                continue
            m = pat.search(rs_unquoted)
            if m:
                add_finding(
                    findings,
                    "ERROR",
                    "R1",
                    f"R1_REMAINING_{code.replace('R1_', '')}",
                    f"Unanchored defensive expression remains in result.text: {m.group(0)!r}. {desc}",
                    {"category": cat, "sentence": rs[:160]},
                )
                r1_ok = False

        # Overclaim-then-deny still remaining (intra-sentence or adjacent sentence)
        has_oc = bool(intake.OVERCLAIM_SETUP_RE.search(rs_unquoted))
        has_dn = bool(intake.OVERCLAIM_DENY_RE.search(rs_unquoted))
        if has_oc and has_dn:
            add_finding(
                findings,
                "ERROR",
                "R1",
                "R1_REMAINING_OVERCLAIM_THEN_DENY",
                f"Overclaim-then-deny construction remains in result.text: {rs[:160]!r}",
            )
            r1_ok = False
        elif has_oc:
            next_has_dn = (idx + 1 < len(rev_sents)) and bool(intake.OVERCLAIM_DENY_RE.search(rev_sents[idx + 1]))
            add_finding(
                findings,
                "ERROR",
                "R1",
                "R1_REMAINING_OVERCLAIM_THEN_DENY" if next_has_dn else "R1_REMAINING_UNSUPPORTED_OVERCLAIM",
                f"Unsupported universal/absolute overclaim remains in result.text: {rs[:160]!r}",
            )
            r1_ok = False
        elif DANGLING_UNIVERSAL_DENY_RE.search(rs_unquoted):
            add_finding(
                findings,
                "ERROR",
                "R1",
                "R1_REMAINING_DANGLING_RETRACTION",
                f"Dangling universal-retraction disclaimer remains in result.text: {rs[:160]!r}",
            )
            r1_ok = False

    checks["r1_defensive_language"] = "pass" if r1_ok else "fail"

    metrics = {
        "status_code": status_code,
        "original_chars": len(original_text),
        "revised_chars": len(revised_text),
        "char_retention_ratio": round(len(revised_text) / max(1, len(original_text)), 3),
        "original_sentences": len(orig_sents),
        "revised_sentences": len(rev_sents),
        "changes_count": len(changes_list) if isinstance(changes_list, list) else 0,
        "evidence_anchors_count": len(ev_list) if isinstance(ev_list, list) else 0,
        "clean_original_preserved": is_verbatim_unchanged and verbatim_valid,
    }
    return _finalize_report(brief, findings, checks, strict, metrics)


def _finalize_report(
    brief: Dict[str, Any],
    findings: List[Dict[str, Any]],
    checks: Dict[str, str],
    strict: bool,
    metrics: Dict[str, Any],
) -> Dict[str, Any]:
    errors = [f for f in findings if f["severity"] == "ERROR"]
    warnings = [f for f in findings if f["severity"] == "WARN"]
    if errors:
        verdict = "FAIL"
    elif warnings:
        verdict = "PASS_WITH_WARNINGS"
    else:
        verdict = "PASS"

    return {
        "schema_version": "defensive_edit_audit_v1",
        "case_id": brief.get("case_id", ""),
        "strict_mode": strict,
        "verdict": verdict,
        "error_count": len(errors),
        "warning_count": len(warnings),
        "checks": checks,
        "metrics": metrics,
        "findings": findings,
    }


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Deterministic auditor for defensive-language revision output JSON (contract v0.6 + R1-R4)."
    )
    parser.add_argument("--brief", required=True, help="Path to edit_brief.json generated by intake_defensive_edit.py")
    parser.add_argument("--result", required=True, help="Path to candidate result.json (e.g. /app/output/result.json)")
    parser.add_argument("--strict", action="store_true", help="Enforce strict mode (missing changes on edit / unaddressed candidates fail)")
    parser.add_argument("--json-out", default="", help="Optional output path for audit_report.json (default: <brief_dir>/audit_report.json)")
    args = parser.parse_args(argv)

    brief_path = Path(args.brief)
    if not brief_path.is_file():
        print(json.dumps({"verdict": "FAIL", "error": f"Brief file not found: {brief_path}"}, ensure_ascii=False), file=sys.stderr)
        return 2

    try:
        brief = json.loads(brief_path.read_text(encoding="utf-8"))
    except Exception as exc:
        print(json.dumps({"verdict": "FAIL", "error": f"Invalid JSON in brief: {exc}"}, ensure_ascii=False), file=sys.stderr)
        return 2

    result_path = Path(args.result)
    if not result_path.is_file():
        report = _finalize_report(
            brief,
            [{"severity": "ERROR", "dimension": "CONTRACT", "code": "CONTRACT_RESULT_FILE_MISSING", "message": f"Result file not found: {result_path}"}],
            {"contract_schema": "fail"},
            args.strict,
            {},
        )
    else:
        try:
            result_obj = json.loads(result_path.read_text(encoding="utf-8"))
            report = audit_result(brief, result_obj, strict=args.strict)
        except Exception as exc:
            report = _finalize_report(
                brief,
                [{"severity": "ERROR", "dimension": "CONTRACT", "code": "CONTRACT_JSON_PARSE_ERROR", "message": f"Invalid UTF-8 JSON in result file: {exc}"}],
                {"contract_schema": "fail"},
                args.strict,
                {},
            )

    out_path = Path(args.json_out) if args.json_out else (brief_path.resolve().parent / "audit_report.json")
    try:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    except OSError:
        pass

    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["verdict"] != "FAIL" else 1


if __name__ == "__main__":
    raise SystemExit(main())
