#!/usr/bin/env python3
"""Deterministic post-draft manuscript, contract, citation, and ledger auditor.

Standard library only. Never modifies deliverables and never claims visual rendering QA.
Use with --strict to exit 1 on hard errors:
  placeholder_leak, missing_case_id, missing_contract_key,
  dangling_citation, empty_manuscript, dishonest_verification_claim, status_inconsistency.
"""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import argparse
import json
import os
import re
import tempfile
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

VALID_PARSE_STATUS = {"ok", "partial", "failed"}
VALID_CASE_STATUS = {"completed", "partial", "blocked", "failed"}
VALID_CHECK_STATUS = {"pass", "fail", "not_run"}

HARD_ERROR_CODES = {
    "invalid_result_json",
    "missing_case_id",
    "missing_contract_key",
    "placeholder_leak",
    "dangling_citation",
    "empty_manuscript",
    "dishonest_verification_claim",
    "status_inconsistency",
}

ALLOWED_HTML_TAGS = {
    "a", "b", "br", "code", "del", "div", "em", "h1", "h2", "h3", "h4", "h5", "h6",
    "hr", "i", "img", "ins", "li", "mark", "ol", "p", "pre", "s", "span", "strong",
    "sub", "sup", "table", "tbody", "td", "th", "thead", "tr", "u", "ul",
}
SCIENTIFIC_ANGLE_LITERALS = {"lod", "loq", "llod", "lloq", "mdl", "blq", "uloq"}

SECTION_KEYWORDS: list[tuple[str, list[str]]] = [
    ("abstract", ["abstract", "摘要"]),
    ("keywords", ["keywords", "key words", "关键词"]),
    ("introduction", ["introduction", "background", "引言", "前言", "背景"]),
    ("methods", ["methods", "materials and methods", "methodology", "实验方法", "材料与方法", "方法"]),
    ("results", ["results", "findings", "实验结果", "结果"]),
    ("discussion", ["discussion", "讨论"]),
    ("conclusion", ["conclusion", "conclusions", "结论", "总结"]),
    ("references", ["references", "bibliography", "参考文献"]),
    ("declarations", [
        "data availability", "ethics", "competing interests", "conflict of interest",
        "funding", "author contributions", "acknowledgments", "acknowledgements",
        "declarations", "数据可用性", "数据可得性", "伦理", "利益冲突", "资助", "基金", "作者贡献", "致谢", "声明",
    ]),
]

RE_CONFIRM_MARKER = re.compile(
    r"\[(?:待)?作者确认[：:][^\]]+\]|\[Author\s+confirmation[：:][^\]]+\]|\[AUTHOR\s+CONFIRM[：:][^\]]+\]",
    re.IGNORECASE,
)
RE_PLACEHOLDER_WORD = re.compile(r"\b(?:TBD|TODO|FIXME|XXX|PLACEHOLDER)\b", re.IGNORECASE)
RE_BRACKET_STUB = re.compile(
    r"\[\s*(?:TBD|TODO|FIXME|INSERT|FILL\s+IN|待补充|待填|此处填写|请填写)[^\]]*\]|\{\{[^}]+\}\}|<<[^>]+>>",
    re.IGNORECASE,
)
RE_ANGLE_PLACEHOLDER = re.compile(
    r"(?<![A-Za-z0-9_])<(?:(?P<single>[A-Za-z_][A-Za-z0-9_./\-]{1,40})|"
    r"(?P<phrase>(?:insert|fill|replace|your|draft|path|file|title|author|date|value|name|journal|section|number|tbd|todo|placeholder)[A-Za-z0-9_\s./\-]{0,36}))>",
    re.IGNORECASE,
)
RE_STANDALONE_ELLIPSIS = re.compile(r"^(?:\.{3,}|…{1,3}|\[\.{3,}\]|\[…+\])$")

RE_PVAL = re.compile(r"(?<![A-Za-z0-9_])[pP]\s*(?:<=|>=|<|>|=|≤|≥)\s*(?P<val>\d*\.?\d+(?:[eE][+-]?\d+)?)")
RE_SAMPLE_N = re.compile(r"(?<![A-Za-z0-9_])[nN]\s*=\s*(?P<val>\d[\d,]*)(?!\.\d)")
RE_CI = re.compile(
    r"(?:(?P<pct>\d{1,2}(?:\.\d+)?%)\s*)?(?:CI|置信区间)\s*[:：=]?\s*[\[\(]?\s*"
    r"(?P<lo>[+-]?\d[\d,]*(?:\.\d+)?)\s*(?:[-–—~～]|,\s*|，\s*|to\s+|至)\s*"
    r"(?P<hi>[+-]?\d[\d,]*(?:\.\d+)?)\s*[\]\)]?",
    re.IGNORECASE,
)
RE_MEAN_SD = re.compile(
    r"(?P<mean>[+-]?\d[\d,]*(?:\.\d+)?)\s*(?:±|\+/-)\s*(?P<sd>\d[\d,]*(?:\.\d+)?)"
)
RE_STAT_METRIC = re.compile(
    r"(?<![A-Za-z0-9_])(?P<metric>AUROC|AUPRC|AUC|RMSE|MAE|MSE|R2|R\^2|R²|F1|OR|HR|RR|IRR|"
    r"SD|SE|SEM|IQR|SMD|ICC|chi2|χ2|χ²|r|t|F|z|Z)\s*(?:<=|>=|<|>|=|≤|≥)\s*"
    r"(?P<val>[+-]?\d[\d,]*(?:\.\d+)?(?:[eE][+-]?\d+)?)"
)
RE_PERCENT = re.compile(r"(?P<val>[+-]?\d[\d,]*(?:\.\d+)?)\s*%")
RE_QTY_UNIT = re.compile(
    r"(?P<val>[+-]?\d[\d,]*(?:\.\d+)?(?:[eE][+-]?\d+)?)\s*"
    r"(?P<unit>mg/L|µg/mL|μg/mL|ug/mL|mg/mL|mg/kg|g/L|mol/L|mmol/L|µM|μM|mM|nM|pM|"
    r"kg|mg|µg|μg|ng|pg|km|cm|mm|µm|μm|nm|mL|µL|μL|L|ms|min|hrs?|h|s|days?|weeks?|months?|years?|"
    r"°C|℃|K|Hz|kHz|MHz|GHz|kPa|MPa|Pa|mmHg|mV|V|mA|W|kW|J|kJ|kcal|eV|rpm|fold|"
    r"倍|天|周|月|年|小时|分钟|秒|例|名|人|组|次)(?![A-Za-z])"
)
RE_DECIMAL_BODY = re.compile(r"(?<![A-Za-z0-9_./\-vV])(?P<val>[+-]?\d+\.\d+(?:[eE][+-]?\d+)?)(?![A-Za-z0-9_./])")

RE_DOI = re.compile(r"\b(10\.\d{4,9}/[^\s\"'<>\]\)\}]+)", re.IGNORECASE)
RE_NUMERIC_CITE = re.compile(
    r"(?<!\!)\[(\d+(?:\s*[-–—]\s*\d+)?(?:\s*[,;，]\s*\d+(?:\s*[-–—]\s*\d+)?)*)\](?!\()"
)
RE_AUTHOR_YEAR_GROUP = re.compile(
    r"\(([A-Z][A-Za-z'\-]+(?:\s+(?:et\s+al\.|(?:&|and)\s+[A-Z][A-Za-z'\-]+))?,\s*(?:19|20)\d{2}[a-z]?"
    r"(?:;\s*[A-Z][A-Za-z'\-]+(?:\s+(?:et\s+al\.|(?:&|and)\s+[A-Z][A-Za-z'\-]+))?,\s*(?:19|20)\d{2}[a-z]?)*)\)"
)
RE_AUTHOR_YEAR_ITEM = re.compile(
    r"([A-Z][A-Za-z'\-]+)(?:\s+(?:et\s+al\.|(?:&|and)\s+[A-Z][A-Za-z'\-]+))?,\s*((?:19|20)\d{2}[a-z]?)"
)
RE_AUTHOR_YEAR_ZH = re.compile(
    r"[（\(]([\u4e00-\u9fff]{2,4})(?:等)?[,，]\s*((?:19|20)\d{2}[a-z]?)[）\)]"
)
RE_REF_NUM_DEF = re.compile(r"^\s*(?:[-*]\s*)?(?:\[(\d+)\]|(\d+)[.)])\s+\S")
RE_FIG_TABLE_CAPTION = re.compile(
    r"^\s*(?:"
    r"#{1,6}\s+(?:\*\*|__|\*)?(?:(?P<h_en_kind>Figures?|Figs?\.|Tables?)\s*(?P<h_en_id>S?\d+[A-Za-z]?)|(?P<h_zh_kind>图|表)\s*(?P<h_zh_id>S?\d+[A-Za-z]?))"
    r"|(?:\*\*|__)(?:(?P<b_en_kind>Figures?|Figs?\.|Tables?)\s*(?P<b_en_id>S?\d+[A-Za-z]?)|(?P<b_zh_kind>图|表)\s*(?P<b_zh_id>S?\d+[A-Za-z]?))(?:\s*[:：.\-—–])?(?:\*\*|__)"
    r"|(?:(?P<p_en_kind>Figures?|Figs?\.|Tables?)\s*(?P<p_en_id>S?\d+[A-Za-z]?))\s*[:：.\-—–]"
    r"|(?:(?P<p_zh_kind>图|表)\s*(?P<p_zh_id>S?\d+[A-Za-z]?))(?:\s*[:：.\-—–]|\s+(?!显示|表明|总结|可见|给出|展示|对比|列出))"
    r")"
)
RE_FIG_TABLE_REF = re.compile(
    r"(?:\b(?P<en_kind>Figures?|Figs?\.|Tables?)\s*(?P<en_id>S?\d+[A-Za-z]?)\b|"
    r"(?P<zh_kind>图|表)\s*(?P<zh_id>S?\d+[A-Za-z]?))"
)

BOILERPLATE_DECLARATIONS: list[tuple[str, re.Pattern[str], list[str]]] = [
    (
        "competing_interests",
        re.compile(r"(?:declare\s+no\s+(?:competing|conflict)|no\s+conflicts?\s+of\s+interest|无利益冲突|不存在(?:任何)?利益冲突)", re.IGNORECASE),
        ["competing interest", "conflict of interest", "利益冲突", "coi"],
    ),
    (
        "ethics",
        re.compile(r"(?:ethics\s+approval\s+(?:was\s+)?(?:waived|not\s+required|not\s+applicable)|不涉及伦理|无需伦理审批)", re.IGNORECASE),
        ["ethic", "irb", "institutional review", "伦理", "审批"],
    ),
    (
        "funding",
        re.compile(r"(?:received\s+no\s+(?:specific\s+)?(?:funding|grant)|no\s+funding\s+was\s+received|无(?:外部)?资助|未获得(?:任何)?基金资助)", re.IGNORECASE),
        ["funding", "grant", "资助", "基金"],
    ),
    (
        "data_availability",
        re.compile(r"(?:data\s+(?:are|is)\s+available\s+(?:from\s+the\s+corresponding\s+author\s+)?upon\s+reasonable\s+request|数据可根据合理要求(?:向通讯作者)?获取)", re.IGNORECASE),
        ["data availability", "repository", "zenodo", "figshare", "github", "数据可用性", "数据可得性", "数据共享"],
    ),
]

RENDER_CLAIM_RE = re.compile(
    r"\b(?:pdf|docx|pptx|office|render(?:ed|ing)?|visual\s*qa|visual\s+inspect(?:ion)?|png|preview|screenshot|layout\s+check)\b|"
    r"渲染|视觉核查|视觉检查|截图预览|版式检查",
    re.IGNORECASE,
)
RENDER_CONTRADICTION_RE = re.compile(
    r"\b(?:not\s+installed|unavailable|not\s+run|not\s+performed|skipped|cannot\s+render|missing\s+tool)\b|"
    r"未安装|不可用|未执行|跳过|无法渲染",
    re.IGNORECASE,
)
RENDER_EVIDENCE_RE = re.compile(
    r"(?:\.(?:pdf|png|jpg|jpeg|docx|pptx)\b|\b(?:libreoffice|soffice|pdftoppm|xelatex|pdflatex|fitz|pymupdf|ghostscript|gs|page\s*\d+|pages?\s*\d+)\b|第\d+页)",
    re.IGNORECASE,
)


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k, v in pairs:
        if k in out:
            raise ValueError(f"Duplicate JSON key: {k}")
        out[k] = v
    return out


def _reject_constant(val: str) -> None:
    raise ValueError(f"Non-standard JSON constant: {val}")


def _load_strict_json(path: Path) -> Any:
    text = path.read_text(encoding="utf-8")
    return json.loads(text, object_pairs_hook=_unique_object, parse_constant=_reject_constant)


def _atomic_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_name = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", newline="\n", dir=path.parent,
            prefix=f".{path.name}.", suffix=".tmp", delete=False,
        ) as fh:
            tmp_name = fh.name
            json.dump(data, fh, ensure_ascii=False, indent=2, allow_nan=False)
            fh.write("\n")
        os.replace(tmp_name, path)
    finally:
        if tmp_name and Path(tmp_name).exists():
            try:
                Path(tmp_name).unlink(missing_ok=True)
            except OSError:
                pass


def _normalize_num(raw: str) -> str | None:
    cleaned = raw.strip().replace(",", "")
    if not cleaned:
        return None
    try:
        dec = Decimal(cleaned)
    except InvalidOperation:
        return None
    if not dec.is_finite():
        return None
    norm = format(dec.normalize(), "f") if abs(dec) < Decimal("1e12") and (dec == 0 or abs(dec) >= Decimal("1e-6")) else str(dec.normalize())
    if "." in norm:
        norm = norm.rstrip("0").rstrip(".")
    return "0" if norm == "-0" else norm


def _expand_numeric_cite(inner: str) -> list[int]:
    out: list[int] = []
    for part in re.split(r"[,;，]", inner):
        part = part.strip()
        if not part:
            continue
        rng = re.split(r"[-–—]", part)
        if len(rng) == 2 and rng[0].strip().isdigit() and rng[1].strip().isdigit():
            a, b = int(rng[0].strip()), int(rng[1].strip())
            if 0 < a <= b and (b - a) <= 50:
                out.extend(range(a, b + 1))
        elif part.isdigit():
            out.append(int(part))
    return sorted(set(out))


def _matches_json_type(val: Any, expected: str | list[str]) -> bool:
    types = expected if isinstance(expected, list) else [expected]
    for t in types:
        if t == "string" and isinstance(val, str):
            return True
        if t == "array" and isinstance(val, list):
            return True
        if t == "object" and isinstance(val, dict):
            return True
        if t == "boolean" and isinstance(val, bool):
            return True
        if t == "integer" and isinstance(val, int) and not isinstance(val, bool):
            return True
        if t == "number" and isinstance(val, (int, float)) and not isinstance(val, bool):
            return True
        if t == "null" and val is None:
            return True
    return False


def _scan_text_for_placeholders(
    text: str,
    location: str,
    template_descs: set[str],
    protected_literals: set[str],
    original_case_id: str | None,
    check_standalone_ellipsis: bool,
) -> list[dict[str, str]]:
    hits: list[dict[str, str]] = []
    stripped = text.strip()
    if not stripped:
        return hits
    if original_case_id is not None and stripped == original_case_id:
        return hits
    if stripped in protected_literals and stripped not in template_descs:
        return hits

    # Template description echo check
    if stripped in template_descs:
        hits.append({
            "code": "placeholder_leak",
            "location": location,
            "detail": f"Copied output_contract template description verbatim: {stripped[:80]!r}",
        })
        return hits

    # Strip legitimate explicit author-confirmation markers before scanning
    scrubbed = RE_CONFIRM_MARKER.sub("", text)
    if original_case_id:
        scrubbed = scrubbed.replace(original_case_id, "")

    if check_standalone_ellipsis and RE_STANDALONE_ELLIPSIS.match(scrubbed.strip()):
        hits.append({
            "code": "placeholder_leak",
            "location": location,
            "detail": f"Standalone ellipsis placeholder found: {stripped[:60]!r}",
        })

    for m in RE_PLACEHOLDER_WORD.finditer(scrubbed):
        tok = m.group(0)
        hits.append({
            "code": "placeholder_leak",
            "location": location,
            "detail": f"Unresolved placeholder token {tok!r} in {scrubbed.strip()[:100]!r}",
        })

    for m in RE_BRACKET_STUB.finditer(scrubbed):
        hits.append({
            "code": "placeholder_leak",
            "location": location,
            "detail": f"Unresolved template stub {m.group(0)!r}",
        })

    for m in RE_ANGLE_PLACEHOLDER.finditer(scrubbed):
        full = m.group(0)
        inner = (m.group("single") or m.group("phrase") or "").strip()
        low = inner.lower()
        tag_head = low.lstrip("/").split()[0].rstrip("/")
        if tag_head in ALLOWED_HTML_TAGS:
            continue
        if low in SCIENTIFIC_ANGLE_LITERALS:
            continue
        if low.startswith(("http://", "https://", "mailto:")):
            continue
        if full in protected_literals or inner in protected_literals:
            continue
        hits.append({
            "code": "placeholder_leak",
            "location": location,
            "detail": f"Angle-bracket placeholder token {full!r}",
        })

    return hits


def _walk_result_for_placeholders(
    obj: Any,
    path: str,
    template_descs: set[str],
    protected_literals: set[str],
    original_case_id: str | None,
    out: list[dict[str, str]],
) -> None:
    if isinstance(obj, dict):
        for k, v in obj.items():
            if path == "$" and k in {"output_contract", "case_id"}:
                continue
            if path.startswith("$.evidence_map") and k == "quote":
                continue
            if path.startswith("$.change_log") and k == "before":
                continue
            sub = f"{path}.{k}"
            _walk_result_for_placeholders(v, sub, template_descs, protected_literals, original_case_id, out)
    elif isinstance(obj, list):
        for i, item in enumerate(obj):
            _walk_result_for_placeholders(item, f"{path}[{i}]", template_descs, protected_literals, original_case_id, out)
    elif isinstance(obj, str):
        out.extend(
            _scan_text_for_placeholders(
                obj,
                f"result.json:{path}",
                template_descs,
                protected_literals,
                original_case_id,
                check_standalone_ellipsis=True,
            )
        )


def _split_manuscript_sections(lines: list[str]) -> tuple[list[tuple[int, str]], list[tuple[int, str]], list[tuple[int, str]]]:
    """Split into (body_lines, ref_lines, heading_lines), each as (1-based line_no, text)."""
    body: list[tuple[int, str]] = []
    refs: list[tuple[int, str]] = []
    headings: list[tuple[int, str]] = []
    in_refs = False
    in_code = False
    for idx, line in enumerate(lines, 1):
        stripped = line.strip()
        if stripped.startswith("```"):
            in_code = not in_code
            continue
        if in_code:
            continue
        hm = re.match(r"^(#{1,6})\s+(.+?)\s*#*$", stripped)
        alt_sec = None
        if not hm:
            alt_m = re.match(r"^(?:\*\*|__)(Abstract|Introduction|Methods|Materials and Methods|Results|Discussion|Conclusion|Conclusions|References|Declarations|摘要|引言|方法|材料与方法|结果|讨论|结论|参考文献|声明)(?:\*\*|__)[:：]?\s*$", stripped, re.IGNORECASE)
            if alt_m:
                alt_sec = alt_m.group(1)
        if hm or alt_sec:
            htext = hm.group(2).strip() if hm else alt_sec or ""
            headings.append((idx, htext))
            low = htext.lower()
            if any(kw in low for kw in ("references", "bibliography", "参考文献")):
                in_refs = True
                continue
            if in_refs and (hm and len(hm.group(1)) <= 2):
                # A new top-level section after References (e.g., Declarations / Appendix)
                in_refs = False
        if in_refs:
            refs.append((idx, line))
        else:
            body.append((idx, line))
    return body, refs, headings


def _detect_sections_in_headings(headings: list[tuple[int, str]]) -> set[str]:
    found: set[str] = set()
    for _, htext in headings:
        low = htext.lower()
        for sec_id, kws in SECTION_KEYWORDS:
            for kw in kws:
                if (re.search(rf"\b{re.escape(kw)}\b", low) if kw.isascii() else kw in htext):
                    found.add(sec_id)
                    break
    return found


def _resolve_manuscript_text(
    manuscript_path: Path | None,
    result_path: Path,
    result: dict[str, Any],
) -> tuple[str | None, str, bool]:
    """Return (text_or_none, source_label, explicitly_requested)."""
    if manuscript_path is not None:
        if not manuscript_path.is_file():
            return None, str(manuscript_path), True
        return manuscript_path.read_text(encoding="utf-8", errors="replace"), manuscript_path.name, True

    # Auto-discover from result.json deliverables or inline deliverable
    deliverables = result.get("deliverables")
    candidates: list[str] = []
    if isinstance(deliverables, dict):
        for v in deliverables.values():
            if isinstance(v, str):
                candidates.append(v)
            elif isinstance(v, dict) and isinstance(v.get("path"), str):
                candidates.append(v["path"])
    elif isinstance(deliverables, list):
        for item in deliverables:
            if isinstance(item, str):
                candidates.append(item)
            elif isinstance(item, dict) and isinstance(item.get("path"), str):
                candidates.append(item["path"])
    if isinstance(result.get("deliverable"), str):
        candidates.append(result["deliverable"])

    for cand in candidates:
        cand_s = cand.strip()
        if not cand_s:
            continue
        p = Path(cand_s)
        if not p.is_absolute():
            p = result_path.parent / p
        if p.is_file() and p.suffix.lower() in {".md", ".markdown", ".txt", ".tex", ".rst"}:
            return p.read_text(encoding="utf-8", errors="replace"), p.name, False

    # Inline markdown string inside result["deliverable"] if long multi-line prose
    inline = result.get("deliverable")
    if isinstance(inline, str) and ("\n" in inline or len(inline) > 160):
        return inline, "result.json:deliverable", False
    return None, "", False


def _collect_source_corpus_text(digest: dict[str, Any]) -> str:
    parts: list[str] = []
    for mat in digest.get("materials", []):
        if mat.get("role_hint") == "research_material" and mat.get("parse_status") == "parsed":
            details = mat.get("details", {})
            if isinstance(details.get("excerpt"), str):
                parts.append(details["excerpt"])
            for row in details.get("sample_rows", []):
                if isinstance(row, dict) and isinstance(row.get("cells"), list):
                    parts.append(" ".join(str(c) for c in row["cells"]))
                elif isinstance(row, list):
                    parts.append(" ".join(str(c) for c in row))
    return "\n".join(parts).lower()


def _extract_documented_derived_numbers(result: dict[str, Any]) -> set[str]:
    derived: set[str] = set()
    ev = result.get("evidence_map")
    if not isinstance(ev, list):
        return derived
    for item in ev:
        if not isinstance(item, dict):
            continue
        transform = str(item.get("transformation") or item.get("edit") or item.get("calculation") or "").strip()
        if not transform or transform.lower() in {"none", "verbatim", "exact", "无"}:
            continue
        blob = " ".join(str(item.get(k, "")) for k in ("claim", "value", "transformation", "edit", "calculation", "note"))
        for m in re.finditer(r"[+-]?\d[\d,]*(?:\.\d+)?(?:[eE][+-]?\d+)?", blob):
            n = _normalize_num(m.group(0))
            if n is not None:
                derived.add(n)
    return derived


def run_audit(
    digest_path: Path,
    result_path: Path,
    manuscript_path: Path | None = None,
) -> dict[str, Any]:
    hard_errors: list[dict[str, str]] = []
    warnings: list[dict[str, str]] = []
    checks: dict[str, Any] = {}

    if not digest_path.is_file():
        hard_errors.append({"code": "invalid_result_json", "location": str(digest_path), "detail": "materials_digest.json does not exist"})
        return {
            "audit_version": "1.0",
            "ok": False,
            "strict_passed": False,
            "hard_error_count": len(hard_errors),
            "warning_count": 0,
            "hard_errors": hard_errors,
            "warnings": warnings,
            "checks": checks,
        }

    digest = _load_strict_json(digest_path)

    if not result_path.is_file():
        hard_errors.append({"code": "invalid_result_json", "location": str(result_path), "detail": "result.json does not exist"})
        return {
            "audit_version": "1.0",
            "ok": False,
            "strict_passed": False,
            "hard_error_count": len(hard_errors),
            "warning_count": 0,
            "hard_errors": hard_errors,
            "warnings": warnings,
            "checks": checks,
        }

    try:
        result = _load_strict_json(result_path)
    except (OSError, UnicodeError, ValueError, json.JSONDecodeError) as exc:
        hard_errors.append({"code": "invalid_result_json", "location": str(result_path), "detail": f"Invalid result.json: {exc}"})
        return {
            "audit_version": "1.0",
            "ok": False,
            "strict_passed": False,
            "hard_error_count": len(hard_errors),
            "warning_count": 0,
            "hard_errors": hard_errors,
            "warnings": warnings,
            "checks": checks,
        }

    if not isinstance(result, dict):
        hard_errors.append({"code": "invalid_result_json", "location": str(result_path), "detail": "result.json top-level must be a JSON object"})
        return {
            "audit_version": "1.0",
            "ok": False,
            "strict_passed": False,
            "hard_error_count": len(hard_errors),
            "warning_count": 0,
            "hard_errors": hard_errors,
            "warnings": warnings,
            "checks": checks,
        }

    parse_status = result.get("parse_status")
    case_status = result.get("case_status")
    contract_summary = digest.get("contract_summary", {})
    original_case_id = digest.get("original_case_id")
    original_case_id_str = str(original_case_id) if isinstance(original_case_id, str) else None

    # ------------------------------------------------------------------
    # (a1) Contract & case_id preservation
    # ------------------------------------------------------------------
    contract_errs_before = len(hard_errors)
    if digest.get("case_id_present"):
        if "case_id" not in result or result["case_id"] != original_case_id:
            hard_errors.append({
                "code": "missing_case_id",
                "location": "result.json:$.case_id",
                "detail": f"Expected exact case_id {original_case_id!r}, got {result.get('case_id')!r}",
            })
    elif "case_id" not in result:
        missing_items = [str(m.get("item", "")) for m in result.get("missing_information", []) if isinstance(m, dict)]
        if "case_id" not in missing_items:
            warnings.append({
                "code": "undocumented_missing_case_id",
                "location": "result.json:$.missing_information",
                "detail": "case_id was absent from case.json and should be noted in missing_information.",
            })

    if digest.get("output_contract_present"):
        if "output_contract" not in result:
            hard_errors.append({
                "code": "missing_contract_key",
                "location": "result.json:$.output_contract",
                "detail": "Original output_contract is missing from result.json.",
            })
        elif result["output_contract"] != digest.get("original_output_contract"):
            hard_errors.append({
                "code": "missing_contract_key",
                "location": "result.json:$.output_contract",
                "detail": "output_contract was altered or reshaped; it must be preserved verbatim.",
            })

    answers_map = result.get("contract_answers") if isinstance(result.get("contract_answers"), dict) else {}
    required_keys: list[str] = list(contract_summary.get("required_keys", []))
    prop_types: dict[str, Any] = contract_summary.get("property_types", {})
    missing_req_keys: list[str] = []

    for req_key in required_keys:
        if req_key == "output_contract":
            present = req_key in answers_map
            val = answers_map.get(req_key)
        else:
            if req_key in result:
                present = True
                val = result[req_key]
            elif req_key in answers_map:
                present = True
                val = answers_map[req_key]
            else:
                present = False
                val = None

        if not present:
            missing_req_keys.append(req_key)
            hard_errors.append({
                "code": "missing_contract_key",
                "location": f"result.json:$.{req_key}",
                "detail": f"Required contract key {req_key!r} is missing from both root and contract_answers.",
            })
            continue

        if case_status == "completed" and (val is None or (isinstance(val, str) and not val.strip())):
            hard_errors.append({
                "code": "missing_contract_key",
                "location": f"result.json:$.{req_key}",
                "detail": f"Required contract key {req_key!r} is empty/null while case_status is 'completed'.",
            })

        if req_key in prop_types and val is not None:
            if not _matches_json_type(val, prop_types[req_key]):
                warnings.append({
                    "code": "contract_type_mismatch",
                    "location": f"result.json:$.{req_key}",
                    "detail": f"Key {req_key!r} has type {type(val).__name__}, contract expects {prop_types[req_key]!r}.",
                })

    # Check declared file deliverables (if any)
    deliverables_val = result.get("deliverables", {})
    deliverables_blob = json.dumps(deliverables_val, ensure_ascii=False)
    for decl in contract_summary.get("declared_deliverables", []):
        dpath = decl.get("path", "")
        if not dpath or not decl.get("required", True):
            continue
        exists_on_disk = (result_path.parent / dpath).is_file()
        mentioned = dpath in deliverables_blob or Path(dpath).name in deliverables_blob
        if not exists_on_disk and not mentioned and case_status not in {"blocked", "failed"}:
            hard_errors.append({
                "code": "missing_contract_key",
                "location": f"result.json:$.deliverables",
                "detail": f"Required deliverable {dpath!r} neither exists in output directory nor is recorded in deliverables.",
            })

    status_enum = contract_summary.get("status_enum")
    if isinstance(status_enum, list) and status_enum and case_status not in status_enum:
        warnings.append({
            "code": "contract_status_enum_mismatch",
            "location": "result.json:$.case_status",
            "detail": f"case_status {case_status!r} not in contract status_enum {status_enum!r}.",
        })

    checks["contract_preservation"] = {
        "status": "pass" if len(hard_errors) == contract_errs_before else "fail",
        "required_keys_checked": required_keys,
        "missing_required_keys": missing_req_keys,
    }

    # ------------------------------------------------------------------
    # (a2) Status consistency
    # ------------------------------------------------------------------
    status_errs_before = len(hard_errors)
    if parse_status not in VALID_PARSE_STATUS:
        hard_errors.append({
            "code": "status_inconsistency",
            "location": "result.json:$.parse_status",
            "detail": f"Invalid parse_status {parse_status!r}; expected one of {sorted(VALID_PARSE_STATUS)}.",
        })
    if case_status not in VALID_CASE_STATUS:
        hard_errors.append({
            "code": "status_inconsistency",
            "location": "result.json:$.case_status",
            "detail": f"Invalid case_status {case_status!r}; expected one of {sorted(VALID_CASE_STATUS)}.",
        })
    if parse_status == "failed" and case_status == "completed":
        hard_errors.append({
            "code": "status_inconsistency",
            "location": "result.json:$.case_status",
            "detail": "Cannot report case_status='completed' when parse_status='failed'.",
        })

    digest_summary = digest.get("summary", {})
    unparsed_count = int(digest_summary.get("unparsed_files", 0)) + int(digest_summary.get("error_files", 0))
    if unparsed_count > 0 and parse_status == "ok":
        ledger_blob = json.dumps(result.get("verification_ledger", []), ensure_ascii=False).lower()
        if not any(tok in ledger_blob for tok in ("ocr", "pdftotext", "pdftoppm", "visual", "parsed", "extracted")):
            warnings.append({
                "code": "parse_status_optimistic",
                "location": "result.json:$.parse_status",
                "detail": f"Intake left {unparsed_count} unparsed/error file(s), yet parse_status='ok' with no logged external parsing in verification_ledger.",
            })

    if case_status in {"partial", "blocked"}:
        has_explanation = bool(result.get("missing_information")) or bool(result.get("human_confirmation_items")) or bool(str(result.get("status_note", "")).strip())
        if not has_explanation:
            warnings.append({
                "code": "unexplained_incomplete_status",
                "location": "result.json:$.case_status",
                "detail": f"case_status is {case_status!r} without explanation in missing_information, human_confirmation_items, or status_note.",
            })

    checks["status_consistency"] = {
        "status": "pass" if len(hard_errors) == status_errs_before else "fail",
        "parse_status": parse_status,
        "case_status": case_status,
    }

    # ------------------------------------------------------------------
    # (a3) Placeholder leak scan (result.json + manuscript)
    # ------------------------------------------------------------------
    template_descs: set[str] = {
        "copy exact value from case.json",
        "copy the complete original JSON value without reshaping",
    }
    for v in contract_summary.get("template_descriptions", {}).values():
        if isinstance(v, str) and v.strip():
            template_descs.add(v.strip())

    protected_literals: set[str] = set()
    for tok in digest.get("locked_ledger", {}).get("literal_tokens", []):
        if isinstance(tok, str):
            protected_literals.add(tok)
    for tok in contract_summary.get("literal_tokens", []):
        if isinstance(tok, str):
            protected_literals.add(tok)

    placeholder_hits: list[dict[str, str]] = []
    if case_status == "completed" and str(result.get("status_note", "")).startswith("Intake-only draft."):
        placeholder_hits.append({
            "code": "placeholder_leak",
            "location": "result.json:$.status_note",
            "detail": "Stale intake skeleton status_note was not updated before marking case_status='completed'.",
        })

    _walk_result_for_placeholders(result, "$", template_descs, protected_literals, original_case_id_str, placeholder_hits)

    # ------------------------------------------------------------------
    # (b) Manuscript completeness & editable prose
    # ------------------------------------------------------------------
    manuscript_text, manuscript_label, explicit_ms = _resolve_manuscript_text(manuscript_path, result_path, result)
    ms_errs_before = len(hard_errors)

    if manuscript_text is None or not manuscript_text.strip():
        if (not explicit_ms) and case_status in {"blocked", "failed"} and bool(result.get("missing_information")):
            checks["manuscript_completeness"] = {
                "status": "not_run",
                "note": f"Graceful {case_status} state with documented missing_information; no manuscript audited.",
            }
            checks["placeholder_scan"] = {
                "status": "pass" if not placeholder_hits else "fail",
                "leak_count": len(placeholder_hits),
            }
            hard_errors.extend(placeholder_hits)
            checks["numerical_traceability"] = {"status": "not_run", "note": "No manuscript provided in blocked/failed state."}
            checks["citation_resolution"] = {"status": "not_run", "note": "No manuscript provided in blocked/failed state."}
            checks["fig_table_crossref"] = {"status": "not_run", "note": "No manuscript provided in blocked/failed state."}
            _audit_ledgers(result, result_path, case_status, hard_errors, warnings, checks)
            return _finalize_report(hard_errors, warnings, checks)
        else:
            hard_errors.append({
                "code": "empty_manuscript",
                "location": manuscript_label or "manuscript",
                "detail": "Manuscript deliverable is missing or empty.",
            })
            hard_errors.extend(placeholder_hits)
            checks["placeholder_scan"] = {"status": "pass" if not placeholder_hits else "fail", "leak_count": len(placeholder_hits)}
            checks["manuscript_completeness"] = {"status": "fail", "detail": "Missing or empty manuscript."}
            checks["numerical_traceability"] = {"status": "not_run"}
            checks["citation_resolution"] = {"status": "not_run"}
            checks["fig_table_crossref"] = {"status": "not_run"}
            _audit_ledgers(result, result_path, case_status, hard_errors, warnings, checks)
            return _finalize_report(hard_errors, warnings, checks)

    ms_lines = manuscript_text.splitlines()
    # Scan manuscript lines for placeholder leaks (outside code fences)
    in_code = False
    for idx, line in enumerate(ms_lines, 1):
        s = line.strip()
        if s.startswith("```"):
            in_code = not in_code
            continue
        if in_code:
            continue
        # Strip leading markdown heading / list marker to check standalone ellipsis
        content_only = re.sub(r"^(?:#{1,6}\s+|[-*+]\s+|\d+[.)]\s+)", "", s).strip()
        placeholder_hits.extend(
            _scan_text_for_placeholders(
                content_only,
                f"{manuscript_label}:L{idx}",
                template_descs,
                protected_literals,
                original_case_id_str,
                check_standalone_ellipsis=True,
            )
        )

    hard_errors.extend(placeholder_hits)
    checks["placeholder_scan"] = {
        "status": "pass" if not placeholder_hits else "fail",
        "leak_count": len(placeholder_hits),
    }

    body_lines, ref_lines, heading_lines = _split_manuscript_sections(ms_lines)

    bullet_lines = 0
    prose_lines = 0
    prose_chars = 0
    substantive_paragraphs = 0
    table_lines = 0
    cur_para_chars = 0

    for _, line in body_lines:
        s = line.strip()
        if not s:
            if cur_para_chars >= 20:
                substantive_paragraphs += 1
            cur_para_chars = 0
            continue
        if s.startswith("#"):
            if cur_para_chars >= 20:
                substantive_paragraphs += 1
            cur_para_chars = 0
            continue
        if s.startswith("|") and s.endswith("|"):
            table_lines += 1
            continue
        if re.match(r"^(?:[-*+]|\d+[.)])\s+", s):
            bullet_lines += 1
            continue
        prose_lines += 1
        prose_chars += len(s)
        cur_para_chars += len(s)
    if cur_para_chars >= 20:
        substantive_paragraphs += 1

    if prose_chars == 0 and table_lines == 0 and bullet_lines < 2:
        hard_errors.append({
            "code": "empty_manuscript",
            "location": manuscript_label,
            "detail": "Manuscript contains no substantive editable content.",
        })
    elif prose_chars < 60 or (bullet_lines > 0 and prose_lines == 0) or (bullet_lines > 5 and bullet_lines / max(1, bullet_lines + prose_lines) > 0.85 and substantive_paragraphs < 2):
        warnings.append({
            "code": "outline_only_risk",
            "location": manuscript_label,
            "detail": f"Manuscript looks outline-heavy or thin (prose_lines={prose_lines}, bullet_lines={bullet_lines}, prose_chars={prose_chars}); provide editable academic prose.",
        })

    # Check requested sections from task.md
    task_sections = [s for s in digest.get("task_analysis", {}).get("requested_sections", []) if s != "title"]
    found_sections = _detect_sections_in_headings(heading_lines)
    # Also detect inline declarations/keywords even without dedicated markdown heading
    ms_low = manuscript_text.lower()
    if "keywords" in task_sections and "keywords" not in found_sections:
        if re.search(r"(?:^|\n)\s*(?:\*\*)?(?:keywords?|关键词)(?:\*\*)?\s*[:：]", manuscript_text, re.IGNORECASE):
            found_sections.add("keywords")
    missing_sections = [sec for sec in task_sections if sec not in found_sections]
    for msec in missing_sections:
        warnings.append({
            "code": "missing_requested_section",
            "location": manuscript_label,
            "detail": f"Section {msec!r} mentioned in task.md was not detected in manuscript headings.",
        })

    confirm_markers = RE_CONFIRM_MARKER.findall(manuscript_text)

    # Check unverified boilerplate declarations
    source_corpus = _collect_source_corpus_text(digest)
    boilerplate_warnings = 0
    for decl_name, pat, src_kws in BOILERPLATE_DECLARATIONS:
        for line_no, line in body_lines:
            if pat.search(line) and not RE_CONFIRM_MARKER.search(line):
                if not any(kw in source_corpus for kw in src_kws):
                    boilerplate_warnings += 1
                    warnings.append({
                        "code": "unverified_boilerplate_declaration",
                        "location": f"{manuscript_label}:L{line_no}",
                        "detail": f"Boilerplate {decl_name} statement appears unsupported in parsed research materials; use an explicit [作者确认：...] / [Author confirmation: ...] marker if absent from sources.",
                    })

    checks["manuscript_completeness"] = {
        "status": "pass" if len(hard_errors) == ms_errs_before else "fail",
        "manuscript": manuscript_label,
        "prose_lines": prose_lines,
        "bullet_lines": bullet_lines,
        "substantive_paragraphs": substantive_paragraphs,
        "confirmation_markers_found": len(confirm_markers),
        "sections_expected": task_sections,
        "sections_found": sorted(found_sections),
        "sections_missing": missing_sections,
        "unverified_boilerplate_declarations": boilerplate_warnings,
    }

    # ------------------------------------------------------------------
    # (c1) Numerical & statistical traceability against materials_digest
    # ------------------------------------------------------------------
    locked_values = set(digest.get("locked_ledger", {}).get("all_locked_number_values", []))
    derived_values = _extract_documented_derived_numbers(result)

    checked_nums = 0
    anchored_nums = 0
    derived_nums = 0
    unanchored_list: list[dict[str, str]] = []

    for line_no, line in body_lines:
        s = line.strip()
        if not s or s.startswith("#") or re.fullmatch(r"[\|\s:\-]+", s):
            continue
        # Remove citations, confirmation markers, and figure/table ordinals before number scan
        cleaned = RE_CONFIRM_MARKER.sub("", line)
        cleaned = RE_NUMERIC_CITE.sub("", cleaned)
        cleaned = RE_AUTHOR_YEAR_GROUP.sub("", cleaned)
        cleaned = RE_AUTHOR_YEAR_ZH.sub("", cleaned)
        cleaned = RE_FIG_TABLE_REF.sub("", cleaned)
        # Strip leading markdown numbered-list marker
        cleaned = re.sub(r"^\s*\d+[.)]\s+", "", cleaned)

        seen_spans: list[tuple[int, int]] = []

        def _check_val(raw_val: str, raw_expr: str, start: int, end: int) -> None:
            nonlocal checked_nums, anchored_nums, derived_nums
            if any(not (end <= cs or start >= ce) for cs, ce in seen_spans):
                return
            seen_spans.append((start, end))
            norm = _normalize_num(raw_val)
            if norm is None:
                return
            checked_nums += 1
            if norm in locked_values:
                anchored_nums += 1
            elif norm in derived_values:
                derived_nums += 1
            else:
                unanchored_list.append({
                    "location": f"{manuscript_label}:L{line_no}",
                    "raw": raw_expr.strip(),
                    "normalized": norm,
                    "snippet": s[:120],
                })

        for m in RE_CI.finditer(cleaned):
            _check_val(m.group("lo"), m.group(0), m.start("lo"), m.end("lo"))
            _check_val(m.group("hi"), m.group(0), m.start("hi"), m.end("hi"))
        for m in RE_MEAN_SD.finditer(cleaned):
            _check_val(m.group("mean"), m.group(0), m.start("mean"), m.end("mean"))
            _check_val(m.group("sd"), m.group(0), m.start("sd"), m.end("sd"))
        for m in RE_PVAL.finditer(cleaned):
            _check_val(m.group("val"), m.group(0), m.start(), m.end())
        for m in RE_SAMPLE_N.finditer(cleaned):
            _check_val(m.group("val"), m.group(0), m.start(), m.end())
        for m in RE_STAT_METRIC.finditer(cleaned):
            _check_val(m.group("val"), m.group(0), m.start(), m.end())
        for m in RE_PERCENT.finditer(cleaned):
            _check_val(m.group("val"), m.group(0), m.start(), m.end())
        for m in RE_QTY_UNIT.finditer(cleaned):
            _check_val(m.group("val"), m.group(0), m.start(), m.end())
        for m in RE_DECIMAL_BODY.finditer(cleaned):
            _check_val(m.group("val"), m.group(0), m.start(), m.end())

    for item in unanchored_list[:40]:
        warnings.append({
            "code": "unanchored_number",
            "location": item["location"],
            "detail": f"Number {item['raw']!r} (normalized {item['normalized']}) not found in materials_digest locked ledger or documented derived calculations: {item['snippet']!r}",
        })

    trace_ratio = round((anchored_nums + derived_nums) / checked_nums, 4) if checked_nums else 1.0
    checks["numerical_traceability"] = {
        "status": "pass" if not unanchored_list else "warn",
        "total_numbers_checked": checked_nums,
        "anchored_in_digest": anchored_nums,
        "documented_derived": derived_nums,
        "unanchored_count": len(unanchored_list),
        "traceability_ratio": trace_ratio,
    }

    # ------------------------------------------------------------------
    # (c2) In-text citations vs References resolution & DOI traceability
    # ------------------------------------------------------------------
    cite_errs_before = len(hard_errors)
    defined_ref_nums: set[int] = set()
    ref_entries_text: list[str] = []
    ms_dois: list[tuple[int, str]] = []

    for line_no, line in ref_lines:
        s = line.strip()
        if not s:
            continue
        m = RE_REF_NUM_DEF.match(s)
        if m:
            num_s = m.group(1) or m.group(2)
            if num_s and num_s.isdigit():
                defined_ref_nums.add(int(num_s))
        ref_entries_text.append(s)
        for dm in RE_DOI.finditer(s):
            ms_dois.append((line_no, dm.group(1).rstrip(".,;:)]}>\"'").lower()))

    cited_ref_nums: set[int] = set()
    dangling_nums: list[dict[str, Any]] = []
    dangling_ay: list[dict[str, Any]] = []
    author_year_cited_count = 0

    for line_no, line in body_lines:
        scrubbed = RE_CONFIRM_MARKER.sub("", line)
        # Skip markdown reference-style link definitions `[1]: https://...`
        if re.match(r"^\s*\[\d+\]:\s*\S", scrubbed):
            continue
        # Remove statistical intervals like `95% CI [1, 4]` or `IQR [2, 5]` so brackets are not misread as citations
        scrubbed_for_cites = RE_CI.sub("", scrubbed)
        scrubbed_for_cites = re.sub(
            r"\b(?:IQR|range|interval|范围)\s*[:：=]?\s*\[\s*\d+(?:\s*[-–—,，;]\s*\d+)*\s*\]",
            "",
            scrubbed_for_cites,
            flags=re.IGNORECASE,
        )
        for m in RE_NUMERIC_CITE.finditer(scrubbed_for_cites):
            for idx_num in _expand_numeric_cite(m.group(1)):
                cited_ref_nums.add(idx_num)
                if idx_num not in defined_ref_nums:
                    dangling_nums.append({"line": line_no, "citation": m.group(0), "missing_index": idx_num})
                    hard_errors.append({
                        "code": "dangling_citation",
                        "location": f"{manuscript_label}:L{line_no}",
                        "detail": f"In-text numeric citation {m.group(0)} references index [{idx_num}] not defined in References.",
                    })
        for gm in RE_AUTHOR_YEAR_GROUP.finditer(scrubbed):
            for am in RE_AUTHOR_YEAR_ITEM.finditer(gm.group(1)):
                author_year_cited_count += 1
                surname, year = am.group(1), am.group(2)
                matched = any((surname.lower() in entry.lower() and year in entry) for entry in ref_entries_text)
                if not matched:
                    dangling_ay.append({"line": line_no, "citation": f"({surname}, {year})"})
                    hard_errors.append({
                        "code": "dangling_citation",
                        "location": f"{manuscript_label}:L{line_no}",
                        "detail": f"In-text author-year citation ({surname}, {year}) has no matching entry in References.",
                    })
        for zm in RE_AUTHOR_YEAR_ZH.finditer(scrubbed):
            author_year_cited_count += 1
            surname, year = zm.group(1), zm.group(2)
            matched = any((surname in entry and year in entry) for entry in ref_entries_text)
            if not matched:
                dangling_ay.append({"line": line_no, "citation": f"（{surname}, {year}）"})
                hard_errors.append({
                    "code": "dangling_citation",
                    "location": f"{manuscript_label}:L{line_no}",
                    "detail": f"In-text citation （{surname}, {year}） has no matching entry in References.",
                })
        for dm in RE_DOI.finditer(scrubbed):
            ms_dois.append((line_no, dm.group(1).rstrip(".,;:)]}>\"'").lower()))

    unused_refs = sorted(defined_ref_nums - cited_ref_nums)
    for u in unused_refs:
        warnings.append({
            "code": "unused_reference",
            "location": manuscript_label,
            "detail": f"Reference [{u}] is listed in References but never cited in the manuscript body.",
        })

    locked_dois = set(digest.get("locked_ledger", {}).get("dois_found", []))
    verified_ref_dois: set[str] = set()
    for ritem in result.get("reference_map", []) if isinstance(result.get("reference_map"), list) else []:
        if isinstance(ritem, dict) and ritem.get("accessed_in_run") is True:
            for dm in RE_DOI.finditer(json.dumps(ritem, ensure_ascii=False)):
                verified_ref_dois.add(dm.group(1).rstrip(".,;:)]}>\"'").lower())

    for line_no, doi in ms_dois:
        if doi not in locked_dois and doi not in verified_ref_dois:
            warnings.append({
                "code": "unanchored_doi",
                "location": f"{manuscript_label}:L{line_no}",
                "detail": f"DOI {doi!r} does not appear in materials_digest locked DOIs or accessed_in_run reference_map entries.",
            })

    if (cited_ref_nums or author_year_cited_count > 0) and not result.get("reference_map"):
        warnings.append({
            "code": "empty_reference_map",
            "location": "result.json:$.reference_map",
            "detail": "Manuscript contains in-text citations, but result.json reference_map is empty.",
        })

    checks["citation_resolution"] = {
        "status": "pass" if len(hard_errors) == cite_errs_before else "fail",
        "defined_numeric_references": sorted(defined_ref_nums),
        "cited_numeric_references": sorted(cited_ref_nums),
        "author_year_citations_checked": author_year_cited_count,
        "dangling_count": len(dangling_nums) + len(dangling_ay),
        "unused_references": unused_refs,
    }

    # ------------------------------------------------------------------
    # (c3) Figure / Table cross-reference consistency
    # ------------------------------------------------------------------
    captioned: set[str] = set()
    referenced: set[str] = set()

    def _norm_ft(m: re.Match[str]) -> str:
        if m.group("en_kind"):
            kind = "Figure" if m.group("en_kind").lower().startswith("fig") else "Table"
            return f"{kind} {m.group('en_id')}"
        kind = "Figure" if m.group("zh_kind") == "图" else "Table"
        return f"{kind} {m.group('zh_id')}"

    def _norm_ft_cap(m: re.Match[str]) -> str:
        for ek, eid in (("h_en_kind", "h_en_id"), ("b_en_kind", "b_en_id"), ("p_en_kind", "p_en_id")):
            if m.group(ek):
                kind = "Figure" if m.group(ek).lower().startswith("fig") else "Table"
                return f"{kind} {m.group(eid)}"
        for zk, zid in (("h_zh_kind", "h_zh_id"), ("b_zh_kind", "b_zh_id"), ("p_zh_kind", "p_zh_id")):
            if m.group(zk):
                kind = "Figure" if m.group(zk) == "图" else "Table"
                return f"{kind} {m.group(zid)}"
        return ""

    for _, line in body_lines:
        cap_m = RE_FIG_TABLE_CAPTION.match(line)
        if cap_m:
            cap_label = _norm_ft_cap(cap_m)
            if cap_label:
                captioned.add(cap_label)
            # Check remaining text on caption line for cross-references to OTHER figures/tables
            tail = line[cap_m.end():]
            for rm in RE_FIG_TABLE_REF.finditer(tail):
                referenced.add(_norm_ft(rm))
        else:
            for rm in RE_FIG_TABLE_REF.finditer(line):
                referenced.add(_norm_ft(rm))

    unmatched_refs = sorted(referenced - captioned)
    unreferenced_caps = sorted(captioned - referenced)
    for label in unmatched_refs:
        warnings.append({
            "code": "unmatched_fig_table_ref",
            "location": manuscript_label,
            "detail": f"{label} is referenced in body prose, but no matching caption/definition was found.",
        })
    for label in unreferenced_caps:
        warnings.append({
            "code": "unreferenced_fig_table",
            "location": manuscript_label,
            "detail": f"{label} has a caption/definition, but is never referenced in body prose.",
        })

    checks["fig_table_crossref"] = {
        "status": "pass" if (not unmatched_refs and not unreferenced_caps) else "warn",
        "captioned": sorted(captioned),
        "referenced": sorted(referenced),
        "unmatched_refs": unmatched_refs,
        "unreferenced_captions": unreferenced_caps,
    }

    # ------------------------------------------------------------------
    # (d) Verification / evidence / reference / change ledger honesty
    # ------------------------------------------------------------------
    _audit_ledgers(result, result_path, case_status, hard_errors, warnings, checks)

    return _finalize_report(hard_errors, warnings, checks)


def _audit_ledgers(
    result: dict[str, Any],
    result_path: Path,
    case_status: Any,
    hard_errors: list[dict[str, str]],
    warnings: list[dict[str, str]],
    checks: dict[str, Any],
) -> None:
    errs_before = len(hard_errors)
    for key in ("evidence_map", "reference_map", "change_log", "verification_ledger", "human_confirmation_items", "missing_information"):
        if key in result and not isinstance(result[key], list):
            warnings.append({
                "code": "ledger_not_list",
                "location": f"result.json:$.{key}",
                "detail": f"{key} should be a JSON list, got {type(result[key]).__name__}.",
            })

    if case_status == "completed" and not result.get("evidence_map"):
        warnings.append({
            "code": "empty_evidence_map",
            "location": "result.json:$.evidence_map",
            "detail": "case_status is 'completed' but evidence_map is empty.",
        })

    vledger = result.get("verification_ledger")
    checked_v = 0
    if isinstance(vledger, list):
        for i, entry in enumerate(vledger):
            if not isinstance(entry, dict):
                continue
            checked_v += 1
            st = str(entry.get("status", "")).lower()
            if st and st not in VALID_CHECK_STATUS:
                warnings.append({
                    "code": "invalid_verification_status",
                    "location": f"result.json:$.verification_ledger[{i}]",
                    "detail": f"Invalid check status {st!r}; expected pass/fail/not_run.",
                })
            combined = " ".join(str(entry.get(k, "")) for k in ("check", "scope", "evidence", "limitation", "note"))
            evidence_str = str(entry.get("evidence", "")).strip()
            limitation_str = str(entry.get("limitation", "")).strip()
            if st == "pass" and RENDER_CLAIM_RE.search(combined):
                if RENDER_CONTRADICTION_RE.search(evidence_str + " " + limitation_str):
                    hard_errors.append({
                        "code": "dishonest_verification_claim",
                        "location": f"result.json:$.verification_ledger[{i}]",
                        "detail": "verification_ledger claims status='pass' for rendering/visual QA while evidence/limitation states tool unavailable or not run.",
                    })
                elif not evidence_str or not RENDER_EVIDENCE_RE.search(evidence_str + " " + str(entry.get("scope", ""))):
                    hard_errors.append({
                        "code": "dishonest_verification_claim",
                        "location": f"result.json:$.verification_ledger[{i}]",
                        "detail": "verification_ledger claims status='pass' for PDF/DOCX/visual rendering without citing a concrete tool or rendered artifact.",
                    })
                else:
                    # Check if a relative rendered artifact path cited in evidence exists
                    for pm in re.finditer(r"([\w./\-]+\.(?:pdf|png|jpg|jpeg|docx|pptx))", evidence_str):
                        cand = Path(pm.group(1))
                        if not cand.is_absolute():
                            if not (result_path.parent / cand).is_file() and not (result_path.parent.parent / "work" / cand).is_file():
                                warnings.append({
                                    "code": "missing_verified_artifact",
                                    "location": f"result.json:$.verification_ledger[{i}]",
                                    "detail": f"Cited rendered artifact {pm.group(1)!r} was not found under output/work directory.",
                                })

    rmap = result.get("reference_map")
    if isinstance(rmap, list):
        for i, rentry in enumerate(rmap):
            if not isinstance(rentry, dict):
                continue
            accessed = rentry.get("accessed_in_run")
            sup = str(rentry.get("support_status") or rentry.get("claim_support") or "").lower()
            if accessed is False and sup in {"verified", "externally_verified", "confirmed_full_text"}:
                hard_errors.append({
                    "code": "dishonest_verification_claim",
                    "location": f"result.json:$.reference_map[{i}]",
                    "detail": "reference_map claims full-text/external verification while accessed_in_run is false.",
                })

    checks["ledger_honesty"] = {
        "status": "pass" if len(hard_errors) == errs_before else "fail",
        "verification_entries_checked": checked_v,
        "evidence_entries": len(result.get("evidence_map", [])) if isinstance(result.get("evidence_map"), list) else 0,
        "reference_entries": len(result.get("reference_map", [])) if isinstance(result.get("reference_map"), list) else 0,
        "change_log_entries": len(result.get("change_log", [])) if isinstance(result.get("change_log"), list) else 0,
    }


def _finalize_report(
    hard_errors: list[dict[str, str]],
    warnings: list[dict[str, str]],
    checks: dict[str, Any],
) -> dict[str, Any]:
    return {
        "audit_version": "1.0",
        "ok": len(hard_errors) == 0,
        "strict_passed": len(hard_errors) == 0,
        "hard_error_count": len(hard_errors),
        "warning_count": len(warnings),
        "hard_errors": hard_errors,
        "warnings": warnings,
        "checks": checks,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Deterministically audit manuscript completeness, contract fidelity, numbers, citations, and ledger honesty."
    )
    parser.add_argument("--digest", type=Path, required=True, help="Path to /app/work/materials_digest.json")
    parser.add_argument("--manuscript", type=Path, default=None, help="Path to drafted manuscript file (e.g. /app/output/draft.md)")
    parser.add_argument("--result", type=Path, required=True, help="Path to /app/output/result.json")
    parser.add_argument("--report", type=Path, default=None, help="Optional JSON report output path (e.g. /app/work/audit_report.json)")
    parser.add_argument("--strict", action="store_true", help="Exit 1 if any hard error is detected")
    args = parser.parse_args(argv)

    report = run_audit(args.digest, args.result, args.manuscript)
    if args.report is not None:
        _atomic_json(args.report, report)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if args.strict and not report["strict_passed"]:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
