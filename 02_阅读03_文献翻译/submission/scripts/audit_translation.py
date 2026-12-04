#!/usr/bin/env python3
"""Stage 6: Deterministic 6-pillar scientific translation quality auditor.

Audits translated batches against segmented source units and the locked glossary:
1. Bijection & Completeness (missing, duplicate, unknown, empty, untranslated leakage)
2. Locked Terminology Enforcement (cross-section drift across title/abstract/body/captions/tables/conclusions)
3. Protected Token Fidelity (numbers, uncertainties, percentages, p-values, units, citations, fig/tab/eq refs, DOIs)
4. Polarity, Negation, Limitation & Contrast Guard (EN<->ZH meaning-reversal detection)
5. Length Ratio & Summary/Truncation Anomaly Guard
6. Verifiability & Honest Uncertainty Tagging Audit
"""

from __future__ import annotations

import argparse
import json
import re
import sys
sys.dont_write_bytecode = True
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from build_glossary import term_matches_text
from common import (
    UNCERTAINTY_TAGS,
    build_protected_spans,
    extract_polarity_cues,
    extract_protected_tokens,
    normalize_pvalue_str,
    read_json,
    restore_protected_spans,
    split_sentences,
    utc_now_iso,
    write_json,
    write_text,
)

# Normalized equivalents for unit checking across EN <-> ZH
_UNIT_SYNONYMS: Dict[str, List[str]] = {
    "h": ["h", "hr", "hrs", "小时", "时"],
    "min": ["min", "mins", "分钟", "分"],
    "s": ["s", "sec", "秒"],
    "d": ["d", "day", "days", "天", "日"],
    "°c": ["°c", "℃", "摄氏度"],
    "k": ["k", "开尔文"],
}

_STRONG_STAT_NEG_EN = re.compile(
    r"\b(?:not\s+statistically\s+significant|no\s+(?:statistically\s+)?significant|"
    r"(?:did|does|do)\s+not\s+(?:exhibit|show|display|observe|yield)\s+(?:any\s+)?(?:statistically\s+)?significant)\b",
    re.IGNORECASE,
)
_STRONG_STAT_NEG_ZH = re.compile(
    r"(?:并?无|没有|并非|未见|未出现|未观察到|未发现|未检测到|未发生|未表现出|未显示出|未呈现|不存在|不)(?:任何|具有统计学意义的)?(?:显著|明显)"
)

_STRONG_NEG_EN = re.compile(
    r"\b(?:(?:did|does|do|was|were|is|are)\s+not\b(?!\s+only\b)|"
    r"cannot|can't|couldn't|didn't|doesn't|failed\s+to|fails?\s+to|never|without|"
    r"neither|nor|no\s+longer|unable\s+to|absence\s+of|lack(?:s|ed|ing)?\s+of|free\s+of)\b",
    re.IGNORECASE,
)
_STRONG_NEG_ZH = re.compile(
    r"并未|未能|无法|不能|没有|未曾|不再|缺乏|缺少|不含|不存在|未出现|未观察到|未发现|未检测到|未发生|无明显|不显著|并非|既不"
)

_STRONG_LIM_EN = re.compile(
    r"(?<!not\s)\bonly\b|\b(?:solely|exclusively|except(?:\s+for)?|unless|restricted\s+to|limited\s+to|confined\s+to|at\s+most|at\s+least)\b",
    re.IGNORECASE,
)
_STRONG_LIM_ZH = re.compile(r"仅在|仅仅|仅|只|唯独|唯有|方才|除非|除了|限于|局限于|至多|最多|至少|起码|不超过|不高于|不低于|不少于")

_HEDGING_EN = re.compile(
    r"\b(?:may|might|could|suggests?|suggested|suggesting|indicates?|indicated|indicating|"
    r"likely|possibly|potentially|preliminary|appears?\s+to|seems?\s+to)\b",
    re.IGNORECASE,
)
_HEDGING_ZH = re.compile(
    r"可能|或许|也许|提示|暗示|倾向于|似乎|初步|潜在|有可能|大概|大约|推测|貌似|尚不清楚|有待"
)
_STRONG_ASSERT_SRC_EN = re.compile(
    r"\b(?:confirms?|confirmed|confirming|proves?|proved|proven|proving|"
    r"establishes?|established|establishing|demonstrates?|demonstrated|demonstrating)\b",
    re.IGNORECASE,
)
_STRONG_ASSERT_TGT_EN = re.compile(
    r"\b(?:proves?|proved|proven|confirms?|confirmed|establishes?|established|certainly)\b",
    re.IGNORECASE,
)
_STRONG_ASSERT_ZH = re.compile(r"证实|证明|确证|必然")

_TABLE_UNIT_ABBREVS = {
    "wt", "vol", "at", "mol", "mmol", "umol", "nmol", "pmol", "nm", "um", "mm", "cm", "dm", "km",
    "ml", "ul", "nl", "kg", "mg", "ug", "ng", "pg", "gpa", "mpa", "kpa", "hpa", "pa", "bar", "mbar",
    "atm", "torr", "mmhg", "ghz", "mhz", "khz", "hz", "kw", "mw", "uw", "kv", "mv", "uv", "ma", "ua",
    "na", "ms", "us", "ns", "ps", "fs", "min", "mins", "hr", "hrs", "sec", "ppm", "ppb", "ppt", "rpm",
    "dpi", "kda", "da", "bp", "kb", "mb", "gb", "cfu", "pfu", "od", "sd", "se", "ci", "nd", "ns",
    "ref", "refs", "fig", "figs", "tab", "eq", "et", "al", "vs", "avg", "std", "max", "rel", "abs",
    "cat", "exp", "calc", "obs", "pred", "tot", "opt", "sim", "approx", "est", "temp", "conc", "eff",
    "ph", "ev", "kev", "mev", "gev", "gflops", "flops", "fps", "auc", "acc", "mae", "mse", "rmse",
}

_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
_ORCID_RE = re.compile(r"\bORCID\b|orcid\.org/\d{4}-\d{4}-\d{4}-\d{3}[\dX]", re.IGNORECASE)
_META_LABEL_RE = re.compile(
    r"^(?:\*+|†|‡|§)?\s*(?:Correspondence|Corresponding\s+author|E-?mail(?:\s+address)?|"
    r"DOI|ORCID|Received|Accepted|Published|Author\s+information|Affiliations?)\s*[:：.]",
    re.IGNORECASE,
)
_CORRESP_INLINE_RE = re.compile(r"\b(?:Corresponding\s+author|Correspondence\s*(?:to)?\s*[:：]|E-?mail\s*(?:address)?\s*[:：])", re.IGNORECASE)
_AFFIL_KEYWORD_RE = re.compile(
    r"\b(?:Department\s+of|School\s+of|College\s+of|Faculty\s+of|Institute\s+of|"
    r"Laboratory\s+of|Key\s+Laboratory|State\s+Key\s+Laboratory|University|Academy\s+of\s+Sciences|National\s+Laboratory)\b",
    re.IGNORECASE,
)
_PROSE_VERB_RE = re.compile(
    r"\b(?:we\s+(?:show|report|demonstrate|investigate|propose|present|study|found|observed)|"
    r"this\s+(?:study|paper|work|article)|was\s+observed|were\s+measured|achieved|yielded|demonstrated|indicated|suggested)\b",
    re.IGNORECASE,
)
_LOWER_CONNECTORS = {"and", "of", "for", "the", "in", "at", "on", "de", "van", "von", "la", "le", "da", "del", "der", "et", "al"}


def _is_numeric_or_code_table_row(src_text: str) -> bool:
    """Return True if a table_row contains predominantly numbers/symbols/formulas/codes without English prose sentences."""
    raw = (src_text or "").strip()
    if not raw:
        return False
    cells = [c.strip() for c in raw.strip("|").split("|") if c.strip()] if "|" in raw else [raw]
    if not cells:
        return False

    total_prose = 0
    numeric_or_code_cells = 0
    for cell in cells:
        if re.search(r"[\d%±<>≤≥=/\-\[\]]", cell):
            numeric_or_code_cells += 1
        # Mask URLs/DOIs, hyphen/slash/digit codes (BiVO4/g-C3N4, ViT-B/16, Pt/TiO2-300), and tokens with digits
        cleaned = re.sub(r"https?://\S+|10\.\d{4,9}/\S+", " ", cell)
        cleaned = re.sub(r"[A-Za-z0-9]+(?:[-_/][A-Za-z0-9]+)+", " ", cleaned)
        cleaned = re.sub(r"[A-Za-z]*\d+[A-Za-z0-9]*", " ", cleaned)
        words = re.findall(r"\b[A-Za-z]{2,}\b", cleaned)
        prose_words = [
            w for w in words
            if w.lower() not in _TABLE_UNIT_ABBREVS
            and not (len(w) <= 6 and w.isupper())
            and not re.search(r"[a-z][A-Z]", w)
        ]
        lower_words = [w for w in prose_words if w[0].islower()]
        if len(lower_words) >= 3 or len(prose_words) >= 5:
            return False
        total_prose += len(prose_words)

    return total_prose <= 4 and numeric_or_code_cells >= max(1, (len(cells) + 1) // 2)


def _is_front_matter_metadata(unit: Dict[str, Any]) -> bool:
    """Return True for Page-1 author byline, affiliation, email, ORCID, Correspondence, or DOI metadata lines."""
    utype = unit.get("unit_type", "paragraph")
    if utype in ("abstract", "caption", "table_caption", "table_header", "table_row", "title"):
        return False
    pages = unit.get("pages") or [unit.get("page", 1)]
    if int(unit.get("page", 1)) != 1 and 1 not in pages:
        return False

    src_text = (unit.get("source_text") or "").strip()
    if not src_text or len(src_text) > 500:
        return False
    if _PROSE_VERB_RE.search(src_text):
        return False

    # Count lowercase English prose words (excluding URLs/emails/DOIs and short connectors)
    scrubbed = _EMAIL_RE.sub(" ", src_text)
    scrubbed = re.sub(r"https?://\S+|10\.\d{4,9}/\S+|orcid\.org/\S+", " ", scrubbed, flags=re.IGNORECASE)
    alpha_words = re.findall(r"\b[A-Za-z]{2,}\b", scrubbed)
    lower_prose = [w for w in alpha_words if w[0].islower() and w.lower() not in _LOWER_CONNECTORS]

    # Explicit email / ORCID / Correspondence / DOI header metadata
    if _EMAIL_RE.search(src_text) or _ORCID_RE.search(src_text) or _META_LABEL_RE.match(src_text) or _CORRESP_INLINE_RE.search(src_text):
        if len(lower_prose) <= 8:
            return True

    # Standalone DOI/URL metadata line on Page 1
    if re.search(r"(?:^|\b)(?:doi\s*[:：]?\s*10\.\d{4,9}/|https?://doi\.org/10\.\d{4,9}/)", src_text, re.IGNORECASE):
        if len(lower_prose) <= 6:
            return True

    # Page-1 front-matter affiliation or author byline block (before main body sections)
    sec_str = " ".join(unit.get("section_path") or []).strip().lower()
    in_front_matter = (sec_str in ("front matter", "title", "") or int(unit.get("order", 99)) <= 6)
    if in_front_matter:
        if _AFFIL_KEYWORD_RE.search(src_text) and len(lower_prose) <= 6:
            return True
        # Author byline: multiple capitalized name tokens with commas/semicolons/superscripts, almost no lowercase prose
        if len(alpha_words) >= 4 and len(lower_prose) <= 2 and ("," in src_text or ";" in src_text or "*" in src_text):
            cap_words = [w for w in alpha_words if w[0].isupper()]
            if len(cap_words) / max(1, len(alpha_words)) >= 0.70:
                return True

    return False


def load_translations(
    translations_dir: Optional[Path] = None,
    translations_files: Optional[List[Path]] = None,
    parse_errors: Optional[List[Dict[str, Any]]] = None,
) -> Tuple[Dict[str, Dict[str, Any]], List[Dict[str, Any]]]:
    """Load all translated unit records cleanly; flag duplicate unit_ids and JSON parse errors."""
    files: List[Path] = []
    if translations_dir and translations_dir.is_dir():
        for p in sorted(translations_dir.glob("*.json")):
            if p.name.endswith("_scaffold.json") or p.name == "chunk_plan.json":
                continue
            files.append(p)
    for f in translations_files or []:
        if f.is_file() and f not in files:
            files.append(f)

    records: Dict[str, Dict[str, Any]] = {}
    duplicates: List[Dict[str, Any]] = []

    for f in files:
        try:
            data = read_json(f)
        except Exception as exc:
            if parse_errors is not None:
                parse_errors.append({"file": str(f), "error": str(exc)})
            continue
        batch_id = f.stem
        items: List[Dict[str, Any]] = []
        if isinstance(data, dict):
            batch_id = str(data.get("batch_id") or f.stem)
            if isinstance(data.get("translations"), list):
                items = data["translations"]
            elif isinstance(data.get("units"), list):
                items = data["units"]
            else:
                for k, v in data.items():
                    if re.match(r"^U\d+_", str(k)):
                        if isinstance(v, str):
                            items.append({"unit_id": k, "target_text": v})
                        elif isinstance(v, dict):
                            rec = dict(v)
                            rec.setdefault("unit_id", k)
                            items.append(rec)
        elif isinstance(data, list):
            items = [x for x in data if isinstance(x, dict)]

        for item in items:
            uid = str(item.get("unit_id") or "").strip()
            if not uid:
                continue
            rec = dict(item)
            rec["_source_file"] = str(f)
            rec["_batch_id"] = batch_id
            if uid in records:
                duplicates.append({
                    "unit_id": uid,
                    "first_file": records[uid]["_source_file"],
                    "duplicate_file": str(f),
                })
            records[uid] = rec

    return records, duplicates


def _normalize_unit_str(u: str) -> str:
    s = u.strip().lower()
    s = s.replace("℃", "°c").replace("μ", "u").replace("⋅", " ").replace("·", " ").replace("/", " ")
    sup_map = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹⁻⁺", "0123456789-+")
    s = s.translate(sup_map)
    s = s.replace("−", "-").replace("^", "")
    s = re.sub(r"\s+", " ", s).strip()
    return s


def _unit_present_in_target(src_unit: str, target_text: str, tgt_units: List[str]) -> bool:
    norm_src = _normalize_unit_str(src_unit)
    norm_tgts = [_normalize_unit_str(tu) for tu in tgt_units]
    if norm_src in norm_tgts:
        return True
    # Check token-by-token presence in normalized target text
    norm_text = _normalize_unit_str(target_text)
    if norm_src in norm_text:
        return True
    # Check synonyms for simple single-token time/temp units
    if norm_src in _UNIT_SYNONYMS:
        if any(syn in norm_text for syn in _UNIT_SYNONYMS[norm_src]):
            return True
    # For compound units like "mmol g-1 h-1", check base unit head ("mmol") + key parts
    parts = [p for p in norm_src.split() if len(p) >= 2]
    if parts and all(re.sub(r"[\-+]?\d+$", "", p) in norm_text for p in parts):
        return True
    return False


def _add_issue(
    issues: List[Dict[str, Any]],
    *,
    severity: str,
    category: str,
    code: str,
    unit_id: Optional[str],
    page: Optional[int],
    section_bucket: Optional[str],
    batch_id: Optional[str],
    message: str,
    source_excerpt: str = "",
    target_excerpt: str = "",
    suggestion: str = "",
) -> None:
    issues.append({
        "severity": severity,
        "category": category,
        "code": code,
        "unit_id": unit_id,
        "page": page,
        "section_bucket": section_bucket,
        "batch_id": batch_id,
        "message": message,
        "source_excerpt": source_excerpt[:240],
        "target_excerpt": target_excerpt[:240],
        "suggestion": suggestion,
    })


def audit_translations(
    units_doc: Dict[str, Any],
    glossary_doc: Optional[Dict[str, Any]],
    trans_map: Dict[str, Dict[str, Any]],
    duplicates: List[Dict[str, Any]],
    parse_errors: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    units = units_doc.get("units", [])
    in_scope = [u for u in units if u.get("in_scope", True)]
    unit_by_id = {u["unit_id"]: u for u in units}
    in_scope_ids = {u["unit_id"] for u in in_scope}

    src_lang = units_doc.get("source_lang", "en")
    tgt_lang = units_doc.get("target_lang", "zh")
    locked_terms = [
        e for e in ((glossary_doc or {}).get("entries") or [])
        if e.get("locked") and (e.get("target_term") or e.get("do_not_translate"))
    ]
    locked_chem_targets: Dict[str, List[str]] = defaultdict(list)
    for e in locked_terms:
        t_val = (e.get("target_term") or "").strip()
        if t_val:
            for alias_src in [e["source_term"]] + list(e.get("aliases") or []):
                if alias_src:
                    locked_chem_targets[alias_src.strip().lower()].append(t_val)

    issues: List[Dict[str, Any]] = []
    manual_review_items: List[Dict[str, Any]] = []

    for pe in parse_errors or []:
        _add_issue(
            issues,
            severity="CRITICAL",
            category="completeness",
            code="BATCH_PARSE_ERROR",
            unit_id=None,
            page=None,
            section_bucket=None,
            batch_id=Path(pe["file"]).stem,
            message=f"Failed to parse translation batch file {pe['file']}: {pe['error']}",
            suggestion="Fix JSON syntax in the malformed batch file and re-run audit.",
        )

    # 1. Duplicate and unknown unit_ids
    for dup in duplicates:
        u = unit_by_id.get(dup["unit_id"], {})
        _add_issue(
            issues,
            severity="ERROR",
            category="completeness",
            code="DUPLICATE_UNIT",
            unit_id=dup["unit_id"],
            page=u.get("page"),
            section_bucket=u.get("section_bucket"),
            batch_id=None,
            message=f"Duplicate translation entry for {dup['unit_id']} in {dup['duplicate_file']} (first in {dup['first_file']}).",
            suggestion="Deduplicate batch files so every unit_id appears exactly once.",
        )

    for uid, rec in trans_map.items():
        if uid not in unit_by_id:
            _add_issue(
                issues,
                severity="ERROR",
                category="completeness",
                code="UNKNOWN_UNIT",
                unit_id=uid,
                page=None,
                section_bucket=None,
                batch_id=rec.get("_batch_id"),
                message=f"Translation contains unknown unit_id '{uid}' not present in units.json.",
                suggestion="Remove invented unit_id or align with exact unit_id from chunks/units.json.",
            )

    # Counters for quantitative audit metrics
    covered_units = 0
    term_checks_total = 0
    term_checks_passed = 0
    term_bucket_stats: Dict[str, Dict[str, Set[str]]] = defaultdict(lambda: {"passed": set(), "failed": set()})
    token_checks_total = 0
    token_checks_passed = 0
    polarity_checks_total = 0
    polarity_checks_passed = 0

    for u in in_scope:
        uid = u["unit_id"]
        utype = u.get("unit_type", "paragraph")
        bucket = u.get("section_bucket", "body")
        page = u.get("page")
        src_text = u.get("source_text", "")
        qflags = set(u.get("quality_flags") or [])

        rec = trans_map.get(uid)
        if rec is None:
            _add_issue(
                issues,
                severity="CRITICAL",
                category="completeness",
                code="MISSING_UNIT",
                unit_id=uid,
                page=page,
                section_bucket=bucket,
                batch_id=None,
                message=f"In-scope unit {uid} ({utype}, page {page}) is missing from translations.",
                source_excerpt=src_text,
                suggestion=f"Translate {uid} faithfully and save into its batch JSON.",
            )
            continue

        batch_id = rec.get("_batch_id")
        raw_tgt_text = str(rec.get("target_text") or "").strip()
        u_uncertainty = list(rec.get("uncertainty_flags") or [])

        if not raw_tgt_text:
            _add_issue(
                issues,
                severity="CRITICAL",
                category="completeness",
                code="EMPTY_TRANSLATION",
                unit_id=uid,
                page=page,
                section_bucket=bucket,
                batch_id=batch_id,
                message=f"Unit {uid} has an empty target_text.",
                source_excerpt=src_text,
                suggestion=f"Provide a complete translation (or explicit [IMAGE_ONLY]/[MANUAL_REVIEW] note) for {uid}.",
            )
            continue

        # Restore PDFMathTranslate-style {v0}/{v1} placeholders if translator used masked mode
        u_spans = u.get("protected_spans")
        if u_spans is None:
            _, u_spans = build_protected_spans(src_text)
        tgt_text, missing_ph, unknown_ph = restore_protected_spans(raw_tgt_text, u_spans)
        for mph in missing_ph:
            token_checks_total += 1
            _add_issue(
                issues,
                severity="CRITICAL",
                category="protected_tokens",
                code="PLACEHOLDER_LOST",
                unit_id=uid,
                page=page,
                section_bucket=bucket,
                batch_id=batch_id,
                message=f"Masked placeholder {mph} was dropped in {uid}.",
                source_excerpt=src_text,
                target_excerpt=raw_tgt_text,
                suggestion=f"Restore placeholder or exact verbatim span {mph} in {uid}.",
            )
        for uph in unknown_ph:
            token_checks_total += 1
            _add_issue(
                issues,
                severity="ERROR",
                category="protected_tokens",
                code="PLACEHOLDER_UNKNOWN",
                unit_id=uid,
                page=page,
                section_bucket=bucket,
                batch_id=batch_id,
                message=f"Unknown placeholder {uph} found in {uid} (not defined in unit protected_spans).",
                source_excerpt=src_text,
                target_excerpt=raw_tgt_text,
                suggestion=f"Remove or correct fabricated placeholder {uph} in {uid}.",
            )

        covered_units += 1

        # 6. Verifiability & honest uncertainty check for image_only / ocr_low_confidence
        if "image_only" in qflags:
            has_tag = any(t in tgt_text for t in ("[IMAGE_ONLY]", "[MANUAL_REVIEW]")) or any(
                t in u_uncertainty for t in ("[IMAGE_ONLY]", "[MANUAL_REVIEW]")
            )
            if not has_tag:
                _add_issue(
                    issues,
                    severity="ERROR",
                    category="verifiability",
                    code="UNFLAGGED_IMAGE_ONLY",
                    unit_id=uid,
                    page=page,
                    section_bucket=bucket,
                    batch_id=batch_id,
                    message=f"Image-only unit {uid} (page {page}) must explicitly carry [IMAGE_ONLY] or [MANUAL_REVIEW].",
                    source_excerpt=src_text,
                    target_excerpt=tgt_text,
                    suggestion="Mark [IMAGE_ONLY] and do not fabricate unreadable page content.",
                )
            manual_review_items.append({
                "unit_id": uid,
                "page": page,
                "section_bucket": bucket,
                "reason": "image_only_source",
                "tags": sorted(set(u_uncertainty + ["[IMAGE_ONLY]"])),
                "excerpt": tgt_text[:180],
            })
            continue

        if "ocr_low_confidence" in qflags:
            has_tag = any(t in tgt_text for t in ("[OCR_LOW_CONFIDENCE]", "[MANUAL_REVIEW]")) or any(
                t in u_uncertainty for t in ("[OCR_LOW_CONFIDENCE]", "[MANUAL_REVIEW]")
            )
            if not has_tag:
                _add_issue(
                    issues,
                    severity="WARNING",
                    category="verifiability",
                    code="UNFLAGGED_OCR_LOW_CONF",
                    unit_id=uid,
                    page=page,
                    section_bucket=bucket,
                    batch_id=batch_id,
                    message=f"OCR low-confidence unit {uid} should carry [OCR_LOW_CONFIDENCE] or [MANUAL_REVIEW].",
                    source_excerpt=src_text,
                    target_excerpt=tgt_text,
                    suggestion="Append [OCR_LOW_CONFIDENCE] so reviewers verify digits and terminology against the PDF image.",
                )
            manual_review_items.append({
                "unit_id": uid,
                "page": page,
                "section_bucket": bucket,
                "reason": "ocr_low_confidence",
                "tags": sorted(set(u_uncertainty + ["[OCR_LOW_CONFIDENCE]"])),
                "excerpt": tgt_text[:180],
            })

        # Collect explicit uncertainty tags added by translator
        found_tags = [t for t in UNCERTAINTY_TAGS if (t in tgt_text or t in u_uncertainty)]
        if found_tags and "ocr_low_confidence" not in qflags:
            manual_review_items.append({
                "unit_id": uid,
                "page": page,
                "section_bucket": bucket,
                "reason": "translator_flagged_uncertainty",
                "tags": found_tags,
                "excerpt": tgt_text[:180],
            })

        # Skip strict prose checks on verbatim references/equations
        is_verbatim_type = (utype in ("reference", "equation")) or ("do_not_translate_verbatim" in qflags)
        u_src_lang = u.get("source_lang") if u.get("source_lang") in ("en", "zh") else src_lang
        already_in_target_lang = (u.get("source_lang") == tgt_lang)
        skip_leakage = (
            is_verbatim_type
            or already_in_target_lang
            or (utype == "table_row" and _is_numeric_or_code_table_row(src_text))
            or _is_front_matter_metadata(u)
        )

        # Untranslated source leakage check
        if not skip_leakage and len(src_text) >= 40:
            if u_src_lang == "en" and tgt_lang == "zh":
                cjk_cnt = len(re.findall(r"[\u4e00-\u9fff]", tgt_text))
                if cjk_cnt < 3:
                    _add_issue(
                        issues,
                        severity="ERROR",
                        category="completeness",
                        code="UNTRANSLATED_LEAKAGE",
                        unit_id=uid,
                        page=page,
                        section_bucket=bucket,
                        batch_id=batch_id,
                        message=f"Unit {uid} appears untranslated (expected zh target, found only {cjk_cnt} CJK chars).",
                        source_excerpt=src_text,
                        target_excerpt=tgt_text,
                        suggestion="Translate the full unit into academic Chinese.",
                    )
            elif u_src_lang == "zh" and tgt_lang == "en":
                latin_cnt = len(re.findall(r"[A-Za-z]", tgt_text))
                cjk_cnt = len(re.findall(r"[\u4e00-\u9fff]", tgt_text))
                if latin_cnt < 10 and cjk_cnt > 10:
                    _add_issue(
                        issues,
                        severity="ERROR",
                        category="completeness",
                        code="UNTRANSLATED_LEAKAGE",
                        unit_id=uid,
                        page=page,
                        section_bucket=bucket,
                        batch_id=batch_id,
                        message=f"Unit {uid} appears untranslated (expected en target, still mostly CJK).",
                        source_excerpt=src_text,
                        target_excerpt=tgt_text,
                        suggestion="Translate the full unit into academic English.",
                    )

        # 2. Locked Terminology Enforcement
        if utype != "reference":
            for entry in locked_terms:
                src_term = entry["source_term"]
                aliases = list(entry.get("aliases") or [])
                tgt_term = (entry.get("target_term") or "").strip()
                tgt_aliases = list(entry.get("target_aliases") or [])
                if not tgt_term:
                    continue

                full_matched = term_matches_text(src_term, src_text)
                matched_aliases = [a for a in aliases if term_matches_text(a, src_text)]
                if not full_matched and not matched_aliases:
                    continue

                term_checks_total += 1
                allowed_targets = [tgt_term] + tgt_aliases
                if not full_matched and matched_aliases:
                    # If only acronym appeared in source (e.g. "PHE"), preserving the acronym or using locked full target is valid
                    allowed_targets.extend(matched_aliases)

                hit = any(term_matches_text(at, tgt_text) for at in allowed_targets if at)
                if hit:
                    term_checks_passed += 1
                    term_bucket_stats[src_term]["passed"].add(bucket)
                else:
                    term_bucket_stats[src_term]["failed"].add(bucket)
                    sev = "CRITICAL" if (entry.get("priority") == "mandatory" or bucket in ("title", "abstract", "caption", "table", "conclusion")) else "ERROR"
                    _add_issue(
                        issues,
                        severity=sev,
                        category="terminology",
                        code="TERMINOLOGY_DRIFT",
                        unit_id=uid,
                        page=page,
                        section_bucket=bucket,
                        batch_id=batch_id,
                        message=(
                            f"Locked term '{src_term}' ({entry.get('term_id')}, priority={entry.get('priority')}) "
                            f"requires '{tgt_term}' in {bucket} unit {uid}, but it was not found."
                        ),
                        source_excerpt=src_text,
                        target_excerpt=tgt_text,
                        suggestion=f"Replace inconsistent rendering in {uid} with exact locked translation '{tgt_term}'.",
                    )

        # 3. Protected Token Fidelity
        src_toks = u.get("protected_tokens") or extract_protected_tokens(src_text)
        tgt_toks = extract_protected_tokens(tgt_text)

        # 3a. P-values (normalize fullwidth math symbols ＜/＞/＝/− and surrounding $)
        norm_tgt_pv_text = normalize_pvalue_str(tgt_text)
        norm_tgt_pvs = {normalize_pvalue_str(tpv) for tpv in tgt_toks.get("p_values", [])}
        for pv in src_toks.get("p_values", []):
            token_checks_total += 1
            norm_pv = normalize_pvalue_str(pv)
            if norm_pv in norm_tgt_pvs or norm_pv in norm_tgt_pv_text:
                token_checks_passed += 1
            else:
                _add_issue(
                    issues,
                    severity="CRITICAL",
                    category="protected_tokens",
                    code="PVALUE_MISMATCH",
                    unit_id=uid,
                    page=page,
                    section_bucket=bucket,
                    batch_id=batch_id,
                    message=f"Statistical value '{pv}' from source is missing or altered in {uid}.",
                    source_excerpt=src_text,
                    target_excerpt=tgt_text,
                    suggestion=f"Restore exact statistical notation '{pv}' in {uid}.",
                )

        # 3b. Uncertainties (e.g. 12.4±0.3)
        for unc in src_toks.get("uncertainties", []):
            token_checks_total += 1
            norm_t = re.sub(r"\s+", "", tgt_text).replace("+/-", "±")
            if unc in tgt_toks.get("uncertainties", []) or unc in norm_t:
                token_checks_passed += 1
            else:
                _add_issue(
                    issues,
                    severity="CRITICAL",
                    category="protected_tokens",
                    code="UNCERTAINTY_MISMATCH",
                    unit_id=uid,
                    page=page,
                    section_bucket=bucket,
                    batch_id=batch_id,
                    message=f"Measurement uncertainty '{unc}' from source is missing or altered in {uid}.",
                    source_excerpt=src_text,
                    target_excerpt=tgt_text,
                    suggestion=f"Restore exact value '{unc}' in {uid}.",
                )

        # 3c. Percentages
        for pct in src_toks.get("percentages", []):
            token_checks_total += 1
            norm_t = re.sub(r"\s+", "", tgt_text).replace("−", "-")
            if pct in tgt_toks.get("percentages", []) or pct in norm_t:
                token_checks_passed += 1
            else:
                _add_issue(
                    issues,
                    severity="ERROR",
                    category="protected_tokens",
                    code="PERCENTAGE_MISMATCH",
                    unit_id=uid,
                    page=page,
                    section_bucket=bucket,
                    batch_id=batch_id,
                    message=f"Percentage '{pct}' from source is missing or altered in {uid}.",
                    source_excerpt=src_text,
                    target_excerpt=tgt_text,
                    suggestion=f"Restore exact percentage '{pct}' in {uid}.",
                )

        # 3d. Numbers (decimals, scientific notation, multi-digit measurements)
        tgt_num_set = set(tgt_toks.get("numbers", []))
        tgt_compact = re.sub(r"[,\s]+", "", tgt_text).replace("−", "-")
        for num in src_toks.get("numbers", []):
            # Skip tiny single-digit non-decimal prose counts unless attached to uncertainty/percentage
            is_trivial_single = bool(re.match(r"^[0-9]$", num))
            token_checks_total += 1
            if num in tgt_num_set or (not is_trivial_single and num in tgt_compact.lower()):
                token_checks_passed += 1
            elif is_trivial_single and num in tgt_compact:
                token_checks_passed += 1
            else:
                sev = "WARNING" if is_trivial_single else "CRITICAL"
                _add_issue(
                    issues,
                    severity=sev,
                    category="protected_tokens",
                    code="NUMBER_MISMATCH",
                    unit_id=uid,
                    page=page,
                    section_bucket=bucket,
                    batch_id=batch_id,
                    message=f"Numeric value '{num}' from source is missing or mutated in {uid}.",
                    source_excerpt=src_text,
                    target_excerpt=tgt_text,
                    suggestion=f"Verify and restore exact numeric value '{num}' in {uid}.",
                )

        # 3e. Citations (keep numeric bracket indices strictly conserved; allow standalone year match for 4-digit author-year IDs)
        tgt_cite_ids = set(tgt_toks.get("citation_ids", []))
        for cid in src_toks.get("citation_ids", []):
            token_checks_total += 1
            is_year_cid = bool(re.match(r"^(?:19|20)\d{2}[a-z]?$", cid))
            if (
                cid in tgt_cite_ids
                or f"[{cid}]" in tgt_text
                or (is_year_cid and bool(re.search(rf"(?<!\d){re.escape(cid)}(?![0-9A-Za-z])", tgt_text)))
            ):
                token_checks_passed += 1
            else:
                _add_issue(
                    issues,
                    severity="ERROR",
                    category="protected_tokens",
                    code="CITATION_MISSING",
                    unit_id=uid,
                    page=page,
                    section_bucket=bucket,
                    batch_id=batch_id,
                    message=f"Citation marker/index '{cid}' from source {src_toks.get('citations')} is missing in {uid}.",
                    source_excerpt=src_text,
                    target_excerpt=tgt_text,
                    suggestion=f"Restore original citation marker containing '{cid}' in {uid}.",
                )

        # 3f. Figure / Table / Equation references
        tgt_refs = set(tgt_toks.get("fig_tab_refs", []))
        for ref in src_toks.get("fig_tab_refs", []):
            token_checks_total += 1
            if ref in tgt_refs:
                token_checks_passed += 1
            else:
                _add_issue(
                    issues,
                    severity="ERROR",
                    category="protected_tokens",
                    code="REF_MARKER_MISMATCH",
                    unit_id=uid,
                    page=page,
                    section_bucket=bucket,
                    batch_id=batch_id,
                    message=f"Cross-reference '{ref}' from source is missing or renumbered in {uid}.",
                    source_excerpt=src_text,
                    target_excerpt=tgt_text,
                    suggestion=f"Keep exact figure/table number '{ref}' consistent with source.",
                )

        tgt_eqs = set(tgt_toks.get("equations", []))
        for eq in src_toks.get("equations", []):
            token_checks_total += 1
            eq_num = eq.split(":", 1)[-1]
            if eq in tgt_eqs or f"({eq_num})" in tgt_text or f"（{eq_num}）" in tgt_text:
                token_checks_passed += 1
            else:
                _add_issue(
                    issues,
                    severity="ERROR",
                    category="protected_tokens",
                    code="EQUATION_TAG_MISMATCH",
                    unit_id=uid,
                    page=page,
                    section_bucket=bucket,
                    batch_id=batch_id,
                    message=f"Equation identifier '{eq}' from source is missing in {uid}.",
                    source_excerpt=src_text,
                    target_excerpt=tgt_text,
                    suggestion=f"Preserve equation tag ({eq_num}) in {uid}.",
                )

        # 3g. URLs & DOIs
        for url in src_toks.get("urls_dois", []):
            token_checks_total += 1
            if url in tgt_text:
                token_checks_passed += 1
            else:
                _add_issue(
                    issues,
                    severity="ERROR",
                    category="protected_tokens",
                    code="URL_DOI_MISMATCH",
                    unit_id=uid,
                    page=page,
                    section_bucket=bucket,
                    batch_id=batch_id,
                    message=f"URL/DOI '{url}' from source is missing or modified in {uid}.",
                    source_excerpt=src_text,
                    target_excerpt=tgt_text,
                    suggestion=f"Keep '{url}' verbatim.",
                )

        # 3h. Scientific Units
        for sunit in src_toks.get("units", []):
            token_checks_total += 1
            if _unit_present_in_target(sunit, tgt_text, tgt_toks.get("units", [])):
                token_checks_passed += 1
            else:
                _add_issue(
                    issues,
                    severity="ERROR",
                    category="protected_tokens",
                    code="UNIT_MISMATCH",
                    unit_id=uid,
                    page=page,
                    section_bucket=bucket,
                    batch_id=batch_id,
                    message=f"Scientific unit '{sunit}' from source is missing or altered in {uid}.",
                    source_excerpt=src_text,
                    target_excerpt=tgt_text,
                    suggestion=f"Restore exact unit '{sunit}' in {uid}.",
                )

        # 3i. Inline LaTeX formulas ($...$, \(...\))
        tgt_no_ws = re.sub(r"\s+", "", tgt_text)
        for fm in src_toks.get("inline_formulas", []):
            token_checks_total += 1
            fm_compact = re.sub(r"\s+", "", fm)
            fm_inner = re.sub(r"\s+", "", fm.strip("$"))
            if fm in tgt_text or fm_compact in tgt_no_ws or (len(fm_inner) >= 3 and fm_inner in tgt_no_ws):
                token_checks_passed += 1
            else:
                _add_issue(
                    issues,
                    severity="ERROR",
                    category="protected_tokens",
                    code="FORMULA_MISMATCH",
                    unit_id=uid,
                    page=page,
                    section_bucket=bucket,
                    batch_id=batch_id,
                    message=f"Inline formula '{fm}' from source is missing or altered in {uid}.",
                    source_excerpt=src_text,
                    target_excerpt=tgt_text,
                    suggestion=f"Keep inline formula '{fm}' verbatim (or use its {{vN}} placeholder).",
                )

        # 3j. Chemical formulas / symbols (accept verbatim OR locked glossary target if mapped)
        if utype != "reference":
            for chem in src_toks.get("chemical_or_symbols", []):
                token_checks_total += 1
                alt_targets = locked_chem_targets.get(chem.lower(), [])
                if (
                    chem in tgt_text
                    or chem.lower() in tgt_text.lower()
                    or any(term_matches_text(at, tgt_text) for at in alt_targets)
                ):
                    token_checks_passed += 1
                else:
                    _add_issue(
                        issues,
                        severity="ERROR",
                        category="protected_tokens",
                        code="CHEMICAL_FORMULA_MISMATCH",
                        unit_id=uid,
                        page=page,
                        section_bucket=bucket,
                        batch_id=batch_id,
                        message=f"Chemical formula/symbol '{chem}' from source is missing or altered in {uid}.",
                        source_excerpt=src_text,
                        target_excerpt=tgt_text,
                        suggestion=f"Keep chemical formula '{chem}' verbatim in {uid}.",
                    )

        # 4. Polarity, Negation, Limitation & Contrast Guard (on prose units)
        if utype in ("abstract", "paragraph", "caption", "footnote") and not is_verbatim_type:
            tgt_pol = extract_polarity_cues(tgt_text, tgt_lang)

            # 4a. Critical statistical non-significance guard
            has_stat_neg = bool(_STRONG_STAT_NEG_EN.search(src_text) if u_src_lang == "en" else _STRONG_STAT_NEG_ZH.search(src_text))
            if has_stat_neg:
                polarity_checks_total += 1
                if tgt_pol.get("negation"):
                    polarity_checks_passed += 1
                else:
                    _add_issue(
                        issues,
                        severity="CRITICAL",
                        category="polarity_and_relations",
                        code="NEGATION_REVERSAL",
                        unit_id=uid,
                        page=page,
                        section_bucket=bucket,
                        batch_id=batch_id,
                        message=f"Source states non-significance/negative finding in {uid}, but target contains no negation marker!",
                        source_excerpt=src_text,
                        target_excerpt=tgt_text,
                        suggestion="Verify negation immediately—do not invert a negative scientific finding into a positive claim.",
                    )

            # 4b. General strong negation guard
            elif bool(_STRONG_NEG_EN.search(src_text) if u_src_lang == "en" else _STRONG_NEG_ZH.search(src_text)):
                polarity_checks_total += 1
                if tgt_pol.get("negation"):
                    polarity_checks_passed += 1
                else:
                    _add_issue(
                        issues,
                        severity="ERROR",
                        category="polarity_and_relations",
                        code="NEGATION_MISSING",
                        unit_id=uid,
                        page=page,
                        section_bucket=bucket,
                        batch_id=batch_id,
                        message=f"Source contains strong negation cues {u.get('polarity_cues', {}).get('negation', [])[:3]} in {uid}, but target lacks negation markers.",
                        source_excerpt=src_text,
                        target_excerpt=tgt_text,
                        suggestion="Ensure the negative condition or exclusion is faithfully preserved in the translation.",
                    )

            # 4c. Limitation / exclusive scope guard
            if bool(_STRONG_LIM_EN.search(src_text) if u_src_lang == "en" else _STRONG_LIM_ZH.search(src_text)):
                polarity_checks_total += 1
                if tgt_pol.get("limitation"):
                    polarity_checks_passed += 1
                else:
                    _add_issue(
                        issues,
                        severity="ERROR",
                        category="polarity_and_relations",
                        code="LIMITATION_MISSING",
                        unit_id=uid,
                        page=page,
                        section_bucket=bucket,
                        batch_id=batch_id,
                        message=f"Source contains restrictive/exclusive qualifier {u.get('polarity_cues', {}).get('limitation', [])[:3]} in {uid}, but target lacks matching scope-limiting marker.",
                        source_excerpt=src_text,
                        target_excerpt=tgt_text,
                        suggestion="Preserve exact qualification/restriction (e.g., 仅/只/除非/至少/至多 or only/solely/unless).",
                    )

            # 4d. Contrast / concession guard
            if u.get("polarity_cues", {}).get("contrast"):
                polarity_checks_total += 1
                if tgt_pol.get("contrast"):
                    polarity_checks_passed += 1
                else:
                    _add_issue(
                        issues,
                        severity="WARNING",
                        category="polarity_and_relations",
                        code="CONTRAST_MISSING",
                        unit_id=uid,
                        page=page,
                        section_bucket=bucket,
                        batch_id=batch_id,
                        message=f"Source has contrast/concession cues {u['polarity_cues']['contrast'][:3]} in {uid}, not explicitly detected in target.",
                        source_excerpt=src_text,
                        target_excerpt=tgt_text,
                        suggestion="Verify logical contrast/concession (然而/尽管/相比之下 or however/although/whereas).",
                    )

            # 4e. Non-blocking epistemic hedging escalation guard (WARNING only; never blocks --strict)
            src_has_hedge = bool(_HEDGING_EN.search(src_text) if u_src_lang == "en" else _HEDGING_ZH.search(src_text))
            src_has_strong = bool(_STRONG_ASSERT_SRC_EN.search(src_text) if u_src_lang == "en" else _STRONG_ASSERT_ZH.search(src_text))
            if src_has_hedge and not src_has_strong:
                tgt_has_strong = bool(_STRONG_ASSERT_ZH.search(tgt_text) if tgt_lang == "zh" else _STRONG_ASSERT_TGT_EN.search(tgt_text))
                tgt_has_hedge = bool(_HEDGING_ZH.search(tgt_text) if tgt_lang == "zh" else _HEDGING_EN.search(tgt_text))
                if tgt_has_strong and not tgt_has_hedge:
                    _add_issue(
                        issues,
                        severity="WARNING",
                        category="polarity_and_relations",
                        code="HEDGING_ESCALATION",
                        unit_id=uid,
                        page=page,
                        section_bucket=bucket,
                        batch_id=batch_id,
                        message=f"Source uses hedged epistemic language without strong proof in {uid}, but target escalates to strong assertion without hedging cues.",
                        source_excerpt=src_text,
                        target_excerpt=tgt_text,
                        suggestion="Match epistemic strength faithfully (uncertain/尚不清楚 < may/可能 < suggest/indicate/提示 < show/表明 < confirm/prove/证实).",
                    )

        # 5. Length Ratio & Truncation / Summarization Guard
        if utype in ("abstract", "paragraph", "caption") and len(src_text) >= 180 and not is_verbatim_type and not already_in_target_lang:
            ratio = len(tgt_text) / max(1, len(src_text))
            if u_src_lang == "en" and tgt_lang == "zh":
                if ratio < 0.17:
                    _add_issue(
                        issues,
                        severity="ERROR",
                        category="length_and_completeness",
                        code="POSSIBLE_TRUNCATION_OR_SUMMARY",
                        unit_id=uid,
                        page=page,
                        section_bucket=bucket,
                        batch_id=batch_id,
                        message=f"EN->ZH length ratio {ratio:.2f} in {uid} is abnormally low (<0.17), suggesting summarization or truncation.",
                        source_excerpt=src_text,
                        target_excerpt=tgt_text,
                        suggestion="Translate every sentence completely without summarizing or omitting clauses.",
                    )
                elif ratio > 1.35:
                    _add_issue(
                        issues,
                        severity="WARNING",
                        category="length_and_completeness",
                        code="EXCESSIVE_EXPANSION",
                        unit_id=uid,
                        page=page,
                        section_bucket=bucket,
                        batch_id=batch_id,
                        message=f"EN->ZH length ratio {ratio:.2f} in {uid} is unusually high (>1.35); check for duplicated prose or hallucination.",
                        source_excerpt=src_text,
                        target_excerpt=tgt_text,
                        suggestion="Check for unintended repetition or ungrounded commentary.",
                    )
            elif u_src_lang == "zh" and tgt_lang == "en":
                if ratio < 1.1:
                    _add_issue(
                        issues,
                        severity="ERROR",
                        category="length_and_completeness",
                        code="POSSIBLE_TRUNCATION_OR_SUMMARY",
                        unit_id=uid,
                        page=page,
                        section_bucket=bucket,
                        batch_id=batch_id,
                        message=f"ZH->EN length ratio {ratio:.2f} in {uid} is abnormally low (<1.10), suggesting omission.",
                        source_excerpt=src_text,
                        target_excerpt=tgt_text,
                        suggestion="Translate all source clauses faithfully.",
                    )
                elif ratio > 7.5:
                    _add_issue(
                        issues,
                        severity="WARNING",
                        category="length_and_completeness",
                        code="EXCESSIVE_EXPANSION",
                        unit_id=uid,
                        page=page,
                        section_bucket=bucket,
                        batch_id=batch_id,
                        message=f"ZH->EN length ratio {ratio:.2f} in {uid} is unusually high (>7.5).",
                        source_excerpt=src_text,
                        target_excerpt=tgt_text,
                        suggestion="Check for duplication or extraneous elaboration.",
                    )

            src_sc = u.get("sentence_count", 1)
            tgt_sc = len(split_sentences(tgt_text, tgt_lang))
            if src_sc >= 4 and tgt_sc <= 1:
                _add_issue(
                    issues,
                    severity="WARNING",
                    category="length_and_completeness",
                    code="SENTENCE_COLLAPSE",
                    unit_id=uid,
                    page=page,
                    section_bucket=bucket,
                    batch_id=batch_id,
                    message=f"Source has {src_sc} sentences in {uid}, collapsed into {tgt_sc} target sentence.",
                    source_excerpt=src_text,
                    target_excerpt=tgt_text,
                    suggestion="Preserve sentence boundaries so every sentence can be verified 1-to-1.",
                )

    sev_counts = Counter(i["severity"] for i in issues)
    cat_counts = Counter(i["category"] for i in issues)

    # Build targeted repair queue grouped by unit_id (CRITICAL and ERROR only)
    repair_map: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for iss in issues:
        if iss["severity"] in ("CRITICAL", "ERROR") and iss.get("unit_id"):
            repair_map[iss["unit_id"]].append({
                "severity": iss["severity"],
                "code": iss["code"],
                "message": iss["message"],
                "suggestion": iss["suggestion"],
            })

    repair_queue = [
        {
            "unit_id": uid,
            "page": unit_by_id.get(uid, {}).get("page"),
            "batch_id": trans_map.get(uid, {}).get("_batch_id"),
            "defect_count": len(defs),
            "source_excerpt": (unit_by_id.get(uid, {}).get("source_text") or "")[:280],
            "current_target_excerpt": str((trans_map.get(uid) or {}).get("target_text") or "")[:280],
            "defects": defs,
        }
        for uid, defs in sorted(repair_map.items())
    ]

    # Cross-section terminology summary
    term_cross_section = {
        term: {
            "passed_buckets": sorted(st["passed"]),
            "failed_buckets": sorted(st["failed"]),
            "consistent": len(st["failed"]) == 0,
        }
        for term, st in sorted(term_bucket_stats.items())
    }

    metrics = {
        "in_scope_units": len(in_scope),
        "translated_units": covered_units,
        "unit_coverage_rate": round(covered_units / max(1, len(in_scope)), 4),
        "terminology_checks": term_checks_total,
        "terminology_passed": term_checks_passed,
        "terminology_consistency_rate": round(term_checks_passed / term_checks_total, 4) if term_checks_total else 1.0,
        "protected_token_checks": token_checks_total,
        "protected_token_passed": token_checks_passed,
        "protected_token_preservation_rate": round(token_checks_passed / token_checks_total, 4) if token_checks_total else 1.0,
        "polarity_checks": polarity_checks_total,
        "polarity_passed": polarity_checks_passed,
        "polarity_pass_rate": round(polarity_checks_passed / polarity_checks_total, 4) if polarity_checks_total else 1.0,
        "critical_count": sev_counts.get("CRITICAL", 0),
        "error_count": sev_counts.get("ERROR", 0),
        "warning_count": sev_counts.get("WARNING", 0),
        "manual_review_count": len(manual_review_items),
        "passed": (sev_counts.get("CRITICAL", 0) == 0 and sev_counts.get("ERROR", 0) == 0),
    }

    return {
        "schema_version": "1.0",
        "created_at": utc_now_iso(),
        "translation_direction": units_doc.get("translation_direction", f"{src_lang}->{tgt_lang}"),
        "metrics": metrics,
        "by_category": dict(cat_counts),
        "terminology_cross_section": term_cross_section,
        "repair_queue": repair_queue,
        "manual_review_items": manual_review_items,
        "issues": issues,
    }


def render_audit_markdown(report: Dict[str, Any]) -> str:
    m = report["metrics"]
    lines = [
        "# Translation Quality Audit Report",
        "",
        f"- **Direction**: `{report['translation_direction']}`",
        f"- **Audit Verdict**: `{'PASS (0 CRITICAL/ERROR)' if m['passed'] else 'NEEDS REPAIR'}`",
        f"- **Unit Coverage**: {m['translated_units']}/{m['in_scope_units']} ({m['unit_coverage_rate']*100:.1f}%)",
        f"- **Terminology Consistency**: {m['terminology_passed']}/{m['terminology_checks']} ({m['terminology_consistency_rate']*100:.1f}%)",
        f"- **Protected Token Fidelity**: {m['protected_token_passed']}/{m['protected_token_checks']} ({m['protected_token_preservation_rate']*100:.1f}%)",
        f"- **Polarity / Limitation Pass Rate**: {m['polarity_passed']}/{m['polarity_checks']} ({m['polarity_pass_rate']*100:.1f}%)",
        f"- **Defects**: CRITICAL={m['critical_count']} | ERROR={m['error_count']} | WARNING={m['warning_count']} | Manual Review Items={m['manual_review_count']}",
        "",
    ]
    if report["repair_queue"]:
        lines.extend([
            "## Priority Repair Queue — Pass-2 Targeted Reflection (CRITICAL / ERROR)",
            "",
            "Perform focused reflection repair ONLY on the units below (verify terminology lock, polarity/hedging, numeric/formula exactness, and coreference; then re-run `audit`).",
            "",
        ])
        for item in report["repair_queue"]:
            lines.append(f"### `{item['unit_id']}` (Page {item['page']}, Batch `{item['batch_id']}`)")
            if item.get("source_excerpt"):
                lines.append(f"- **Source**: {item['source_excerpt']}")
            if item.get("current_target_excerpt"):
                lines.append(f"- **Current Target**: {item['current_target_excerpt']}")
            for d in item["defects"]:
                lines.append(f"- **[{d['severity']}] `{d['code']}`**: {d['message']}")
                if d.get("suggestion"):
                    lines.append(f"  - *Fix*: {d['suggestion']}")
            lines.append("")
    else:
        lines.extend(["## Priority Repair Queue", "", "No CRITICAL or ERROR defects detected.", ""])

    warnings_only = [i for i in report["issues"] if i["severity"] == "WARNING"]
    if warnings_only:
        lines.extend(["## Warnings (Verify During Review)", ""])
        for w in warnings_only:
            lines.append(f"- `{w['unit_id']}` (Page {w['page']}) **`{w['code']}`**: {w['message']}")
        lines.append("")

    if report["manual_review_items"]:
        lines.extend(["## Manual Review & Uncertainty Inventory", ""])
        for mr in report["manual_review_items"]:
            lines.append(f"- `{mr['unit_id']}` (Page {mr['page']}, `{mr['section_bucket']}`): {', '.join(mr['tags'])} — {mr['reason']}")
        lines.append("")

    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="Deterministically audit scientific translations.")
    parser.add_argument("--units", type=Path, required=True, help="Segmented units.json")
    parser.add_argument("--glossary", type=Path, default=None, help="Locked glossary JSON")
    parser.add_argument("--translations-dir", type=Path, default=None, help="Directory of translated batch JSON files")
    parser.add_argument("--translations-file", action="append", type=Path, default=None, help="Single translated JSON file(s)")
    parser.add_argument("--out-json", type=Path, required=True, help="Output audit_report.json")
    parser.add_argument("--out-md", type=Path, default=None, help="Output audit_report.md")
    parser.add_argument("--strict", action="store_true", help="Exit with code 1 if any CRITICAL or ERROR defect exists")
    args = parser.parse_args()

    units_doc = read_json(args.units)
    glossary_doc = read_json(args.glossary) if (args.glossary and args.glossary.is_file()) else None
    parse_errors: List[Dict[str, Any]] = []
    trans_map, duplicates = load_translations(args.translations_dir, args.translations_file, parse_errors=parse_errors)

    report = audit_translations(units_doc, glossary_doc, trans_map, duplicates, parse_errors=parse_errors)
    write_json(args.out_json, report)
    if args.out_md:
        write_text(args.out_md, render_audit_markdown(report))

    print(json.dumps({
        "audit_json": str(args.out_json),
        "audit_md": str(args.out_md) if args.out_md else None,
        "metrics": report["metrics"],
        "repair_unit_ids": [r["unit_id"] for r in report["repair_queue"]],
    }, ensure_ascii=False, indent=2))

    if args.strict and not report["metrics"]["passed"]:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
