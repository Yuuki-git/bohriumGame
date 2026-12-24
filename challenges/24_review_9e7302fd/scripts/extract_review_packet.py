#!/usr/bin/env python3
"""Deterministic intake, contract extraction, and printed-value indexing for Research Methods & Statistics Review.

Read-only with respect to /input. Never recalculates p-values, effect sizes, CIs, or power;
only extracts verbatim printed reporting cues and candidate cross-section comparison anchors
for reviewer verification.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import html
import io
import json
import pathlib
import re
import sys
import xml.etree.ElementTree as ET
import zipfile
from collections import defaultdict
from typing import Any, Dict, List, Optional, Tuple

sys.dont_write_bytecode = True

TEXT_EXTS = {
    ".txt", ".md", ".markdown", ".rst", ".tex", ".bib", ".csv", ".tsv",
    ".json", ".yaml", ".yml", ".xml", ".html", ".htm", ".log", ".r", ".py",
}
CORE_FACETS = [
    ("study_design", ["study design", "randomiz", "blind", "cohort", "case-control", "cross-sectional", "trial", "研究设计", "随机", "盲法", "队列", "对照"]),
    ("variable_definitions", ["variable", "endpoint", "outcome", "exposure", "covariate", "measurement", "cutoff", "变量", "结局", "暴露", "协变量", "测量"]),
    ("statistical_methods", ["statistical", "regression", "anova", "t-test", "t test", "mann-whitney", "wilcoxon", "kruskal", "chi-square", "cox", "mixed-effect", "bonferroni", "fdr", "统计方法", "回归", "方差分析", "多重比较"]),
    ("sample_size_power", ["sample size", "power", "g*power", "dropout", "attrition", "enrolled", "analyz", "样本量", "效能", "把握度", "失访", "入组"]),
    ("results_reporting", ["results", "p-value", "p value", "confidence interval", "effect size", "table", "figure", "consistenc", "结果报告", "置信区间", "效应量", "一致性"]),
]

SECTION_HEADING_RE = re.compile(
    r"^(?:#{1,6}\s+.+|(?:abstract|introduction|background|methods|materials\s+and\s+methods|"
    r"statistical\s+analysis|study\s+design|participants|results|discussion|limitations|"
    r"conclusions?|supplement(?:ary)?|appendix|table\s+\d+|figure\s+\d+|fig\.\s*\d+|"
    r"摘要|引言|方法|研究方法|统计分析|结果|讨论|局限性|结论|附表|附图|补充材料)\b.*)$",
    re.IGNORECASE,
)

SAMPLE_N_RE = re.compile(
    r"(?<![A-Za-z0-9_])([Nn])\s*=\s*(\d{1,7}(?:,\d{3})*)(?!\d)"
)
FRACTION_N_RE = re.compile(
    r"\b(\d{1,6})\s*/\s*(\d{1,6})\s*\(\s*(\d{1,3}(?:\.\d+)?)\s*%\s*\)"
)
P_VALUE_RE = re.compile(
    r"(?<![A-Za-z0-9_])[Pp](?:\s*[- ]?value)?\s*([=<>≤≥])\s*(0?\.\d+(?:[eE][-+]?\d+)?|\d+(?:\.\d+)?\s*[×xX*]\s*10\s*\^?\s*[-−–]?\d+)"
)
CI_RE = re.compile(
    r"(\d{2}(?:\.\d+)?%\s*(?:CI|confidence\s+interval|置信区间)[\s:,=]*[\[\(]?\s*[-−–]?\d+(?:\.\d+)?\s*(?:to|,|–|-|~|至)\s*[-−–]?\d+(?:\.\d+)?\s*[\]\)]?)",
    re.IGNORECASE,
)
TEST_STAT_RE = re.compile(
    r"(?<![A-Za-z0-9_])((?:t|F|χ2|chi2|chi-square|z|Z|U|W|H|r|R2|R\^2|OR|HR|RR|β|beta)\s*(?:\(\s*\d+(?:\.\d+)?(?:\s*,\s*\d+(?:\.\d+)?)?\s*\))?\s*=\s*[-−–]?\d+(?:\.\d+)?)",
    re.IGNORECASE,
)
METHOD_CUE_RE = re.compile(
    r"\b(Student'?s?\s+t[- ]test|paired\s+t[- ]test|independent\s+t[- ]test|Welch'?s?\s+t[- ]test|"
    r"one[- ]way\s+ANOVA|two[- ]way\s+ANOVA|repeated[- ]measures\s+ANOVA|RM-ANOVA|ANCOVA|MANOVA|"
    r"Mann[- ]Whitney|Wilcoxon|Kruskal[- ]Wallis|Friedman|chi[- ]square|Fisher'?s?\s+exact|"
    r"linear\s+regression|logistic\s+regression|Cox\s+proportional\s+hazards|Poisson\s+regression|"
    r"mixed[- ]effects?|GEE|generalized\s+estimating|Kaplan[- ]Meier|log[- ]rank|"
    r"Bonferroni|Holm|Benjamini[- ]Hochberg|FDR|Tukey|Dunnett|"
    r"intention[- ]to[- ]treat|ITT|per[- ]protocol|multiple\s+imputation|LOCF|"
    r"Shapiro[- ]Wilk|Kolmogorov[- ]Smirnov|Levene'?s?|G\*Power)\b",
    re.IGNORECASE,
)


def sha256_file(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _import_pymupdf():
    try:
        import pymupdf  # type: ignore
        return pymupdf
    except Exception:
        try:
            import fitz  # type: ignore
            return fitz
        except Exception:
            return None


def _extract_pdf(path: pathlib.Path) -> Dict[str, Any]:
    pages: List[Dict[str, Any]] = []
    engine = None
    warnings: List[str] = []

    mod = _import_pymupdf()
    if mod is not None:
        engine = "pymupdf"
        try:
            doc = mod.open(str(path))
            for idx, page in enumerate(doc, start=1):
                txt = (page.get_text("text") or "").strip()
                img_count = len(page.get_images(full=False)) if hasattr(page, "get_images") else 0
                low_text = len(txt) < 40
                pages.append({
                    "page_index": idx,
                    "char_count": len(txt),
                    "image_count": img_count,
                    "low_text_flag": low_text,
                    "text": txt,
                })
            doc.close()
        except Exception as exc:
            warnings.append(f"pymupdf_error: {exc}")
            pages = []

    if not pages:
        try:
            import pypdf  # type: ignore
            engine = "pypdf"
            reader = pypdf.PdfReader(str(path))
            for idx, page in enumerate(reader.pages, start=1):
                txt = (page.extract_text() or "").strip()
                pages.append({
                    "page_index": idx,
                    "char_count": len(txt),
                    "image_count": None,
                    "low_text_flag": len(txt) < 40,
                    "text": txt,
                })
        except Exception as exc:
            warnings.append(f"pypdf_unavailable_or_failed: {exc}")

    if not pages:
        return {
            "readable": False,
            "parse_quality": "failed",
            "engine": engine or "none",
            "page_count": None,
            "low_text_pages": [],
            "warnings": warnings or ["no_pdf_extractor_available"],
            "segments": [],
        }

    low_pages = [p["page_index"] for p in pages if p["low_text_flag"]]
    quality = "ok"
    if len(low_pages) == len(pages):
        quality = "failed"
    elif low_pages:
        quality = "partial"

    segments = [
        {"locator": f"page {p['page_index']}", "page_index": p["page_index"], "text": p["text"]}
        for p in pages
    ]
    return {
        "readable": quality != "failed",
        "parse_quality": quality,
        "engine": engine,
        "page_count": len(pages),
        "low_text_pages": low_pages,
        "warnings": warnings,
        "segments": segments,
    }


def _extract_docx(path: pathlib.Path) -> Dict[str, Any]:
    segments: List[Dict[str, Any]] = []
    warnings: List[str] = []
    try:
        with zipfile.ZipFile(path, "r") as zf:
            names = set(zf.namelist())
            if "word/document.xml" not in names:
                return {
                    "readable": False, "parse_quality": "failed", "engine": "ooxml_stdlib",
                    "page_count": None, "warnings": ["missing word/document.xml"], "segments": [],
                }
            root = ET.fromstring(zf.read("word/document.xml"))
            ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
            body = root.find("w:body", ns)
            p_idx = 0
            t_idx = 0
            if body is not None:
                for child in body:
                    tag = child.tag.split("}")[-1]
                    if tag == "p":
                        p_idx += 1
                        txt = "".join(t.text or "" for t in child.findall(".//w:t", ns)).strip()
                        if txt:
                            segments.append({"locator": f"paragraph {p_idx}", "text": txt})
                    elif tag == "tbl":
                        t_idx += 1
                        rows_txt: List[str] = []
                        for r_i, tr in enumerate(child.findall("w:tr", ns), start=1):
                            seen_tc = set()
                            cells: List[str] = []
                            for tc in tr.findall("w:tc", ns):
                                if id(tc) in seen_tc:
                                    continue
                                seen_tc.add(id(tc))
                                c_txt = " ".join(
                                    "".join(t.text or "" for t in p.findall(".//w:t", ns)).strip()
                                    for p in tc.findall(".//w:p", ns)
                                ).strip()
                                cells.append(c_txt)
                            if any(cells):
                                rows_txt.append(f"Row {r_i}: " + " | ".join(cells))
                        if rows_txt:
                            segments.append({"locator": f"table {t_idx}", "text": "\n".join(rows_txt)})
            for extra_part, label in [("word/comments.xml", "comment"), ("word/footnotes.xml", "footnote")]:
                if extra_part in names:
                    eroot = ET.fromstring(zf.read(extra_part))
                    for idx, elem in enumerate(eroot, start=1):
                        etxt = " ".join(t.text or "" for t in elem.findall(".//w:t", ns)).strip()
                        if etxt:
                            segments.append({"locator": f"{label} {idx}", "text": etxt})
        readable = len(segments) > 0
        return {
            "readable": readable,
            "parse_quality": "ok" if readable else "partial",
            "engine": "ooxml_stdlib",
            "page_count": None,
            "paragraph_count": p_idx,
            "table_count": t_idx,
            "warnings": warnings,
            "segments": segments,
        }
    except Exception as exc:
        return {
            "readable": False, "parse_quality": "failed", "engine": "ooxml_stdlib",
            "page_count": None, "warnings": [f"docx_parse_error: {exc}"], "segments": [],
        }


def _extract_xlsx(path: pathlib.Path) -> Dict[str, Any]:
    segments: List[Dict[str, Any]] = []
    try:
        with zipfile.ZipFile(path, "r") as zf:
            names = set(zf.namelist())
            shared: List[str] = []
            if "xl/sharedStrings.xml" in names:
                sroot = ET.fromstring(zf.read("xl/sharedStrings.xml"))
                for si in sroot:
                    if si.tag.endswith("}si") or si.tag == "si":
                        shared.append("".join(el.text or "" for el in si.iter() if el.tag.endswith("}t") or el.tag == "t"))
            sheet_names: List[str] = []
            if "xl/workbook.xml" in names:
                wroot = ET.fromstring(zf.read("xl/workbook.xml"))
                for sh in wroot.iter():
                    if sh.tag.endswith("}sheet") or sh.tag == "sheet":
                        sheet_names.append(sh.attrib.get("name") or f"Sheet{len(sheet_names)+1}")
            sheet_files = sorted(n for n in names if re.match(r"xl/worksheets/sheet\d+\.xml$", n))
            for idx, sf in enumerate(sheet_files):
                sname = sheet_names[idx] if idx < len(sheet_names) else pathlib.Path(sf).stem
                root = ET.fromstring(zf.read(sf))
                rows_out: List[str] = []
                for r_i, row in enumerate(root.iter(), start=1):
                    if not (row.tag.endswith("}row") or row.tag == "row"):
                        continue
                    rnum = row.attrib.get("r") or str(r_i)
                    vals: List[str] = []
                    for c in row:
                        if not (c.tag.endswith("}c") or c.tag == "c"):
                            continue
                        ctype = c.attrib.get("t", "")
                        v_el = next((ch for ch in c if ch.tag.endswith("}v") or ch.tag == "v"), None)
                        is_el = next((ch for ch in c if ch.tag.endswith("}is") or ch.tag == "is"), None)
                        val = ""
                        if ctype == "s" and v_el is not None and (v_el.text or "").isdigit():
                            si_i = int(v_el.text)
                            val = shared[si_i] if 0 <= si_i < len(shared) else v_el.text
                        elif ctype == "inlineStr" and is_el is not None:
                            val = "".join(t.text or "" for t in is_el.iter() if t.tag.endswith("}t") or t.tag == "t")
                        elif v_el is not None and v_el.text is not None:
                            val = v_el.text
                        if val != "":
                            vals.append(f"{c.attrib.get('r', '')}={val}")
                    if vals:
                        rows_out.append(f"Row {rnum}: " + ", ".join(vals))
                if rows_out:
                    segments.append({"locator": f"sheet:{sname}", "text": "\n".join(rows_out[:300])})
        return {
            "readable": len(segments) > 0,
            "parse_quality": "ok" if segments else "partial",
            "engine": "ooxml_xlsx_stdlib",
            "page_count": None,
            "sheet_count": len(segments),
            "warnings": [],
            "segments": segments,
        }
    except Exception as exc:
        return {
            "readable": False, "parse_quality": "failed", "engine": "ooxml_xlsx_stdlib",
            "page_count": None, "warnings": [f"xlsx_parse_error: {exc}"], "segments": [],
        }


def _strip_html(raw: str) -> str:
    cleaned = re.sub(r"(?is)<(script|style).*?>.*?</\1>", " ", raw)
    cleaned = re.sub(r"(?is)<(?:br|/p|/div|/tr|/li|/h[1-6])[^>]*>", "\n", cleaned)
    cleaned = re.sub(r"(?is)<[^>]+>", " ", cleaned)
    return html.unescape(cleaned)


def _extract_text_like(path: pathlib.Path) -> Dict[str, Any]:
    try:
        raw = path.read_text(encoding="utf-8")
        enc = "utf-8"
    except UnicodeDecodeError:
        try:
            raw = path.read_text(encoding="utf-8-sig")
            enc = "utf-8-sig"
        except Exception:
            raw = path.read_text(encoding="latin-1", errors="replace")
            enc = "latin-1"
    except Exception as exc:
        return {
            "readable": False, "parse_quality": "failed", "engine": "text",
            "page_count": None, "warnings": [f"read_error: {exc}"], "segments": [],
        }

    ext = path.suffix.lower()
    if ext in {".html", ".htm"}:
        text = _strip_html(raw)
    elif ext in {".csv", ".tsv"}:
        delim = "\t" if ext == ".tsv" else ","
        rows = list(csv.reader(io.StringIO(raw), delimiter=delim))
        lines = [f"Row {i}: " + " | ".join(r) for i, r in enumerate(rows[:400], start=1)]
        text = "\n".join(lines)
    else:
        text = raw

    lines = text.splitlines()
    segments: List[Dict[str, Any]] = []
    cur_heading = "top"
    cur_start = 1
    buf: List[str] = []

    def flush(end_line: int) -> None:
        if buf:
            segments.append({
                "locator": f"section:{cur_heading} (lines {cur_start}-{end_line})",
                "section": cur_heading,
                "line_start": cur_start,
                "line_end": end_line,
                "text": "\n".join(buf),
            })

    for idx, line in enumerate(lines, start=1):
        stripped = line.strip()
        if stripped and len(stripped) <= 120 and SECTION_HEADING_RE.match(stripped):
            flush(idx - 1)
            cur_heading = re.sub(r"^#+\s*", "", stripped)[:80]
            cur_start = idx
            buf = [line]
        else:
            buf.append(line)
    flush(len(lines))

    if not segments and text.strip():
        segments.append({"locator": f"lines 1-{max(len(lines), 1)}", "section": "body", "text": text})

    return {
        "readable": bool(text.strip()),
        "parse_quality": "ok" if text.strip() else "partial",
        "engine": f"text:{enc}",
        "page_count": None,
        "line_count": len(lines),
        "warnings": [] if text.strip() else ["empty_text_file"],
        "segments": segments,
    }


def classify_role(rel_path: str) -> str:
    low = rel_path.lower().replace("\\", "/")
    name = pathlib.Path(low).name
    if name == "case.json":
        return "case_contract"
    if name == "task.md":
        return "task_spec"
    if name in {"resources.yaml", "resources.yml"} or "environment/" in low:
        return "environment_resources"
    if any(k in low for k in ("supplement", "appendix", "supp_", "s1_", "s2_", "附表", "补充")):
        return "supplement"
    if any(k in low for k in ("rubric", "guideline", "standard", "checklist", "consort", "strobe", "prisma", "arrive")):
        return "supplied_standard"
    if any(k in low for k in ("table", "data", ".csv", ".tsv", ".xlsx")):
        return "table_or_data"
    if pathlib.Path(low).suffix in {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".webp", ".svg"}:
        return "figure_image"
    return "primary_source"


def extract_contract_summary(case_data: Dict[str, Any]) -> Dict[str, Any]:
    oc = case_data.get("output_contract")
    required_keys: List[str] = []
    allowed_statuses: Dict[str, List[str]] = {}
    required_files: List[str] = []
    additional_properties: Optional[bool] = None

    def walk_contract(obj: Any, prefix: str = "") -> None:
        nonlocal additional_properties
        if isinstance(obj, dict):
            if "additionalProperties" in obj and prefix == "":
                additional_properties = bool(obj["additionalProperties"])
            req = obj.get("required") or obj.get("required_fields")
            if isinstance(req, list):
                for k in req:
                    if isinstance(k, str):
                        full = f"{prefix}.{k}" if prefix else k
                        if full not in required_keys:
                            required_keys.append(full)
            props = obj.get("properties")
            if isinstance(props, dict):
                for k, v in props.items():
                    full = f"{prefix}.{k}" if prefix else k
                    if isinstance(v, dict) and isinstance(v.get("enum"), list):
                        allowed_statuses[full] = [str(x) for x in v["enum"]]
                    walk_contract(v, full)
            else:
                for k, v in obj.items():
                    if k in {"required", "required_fields", "additionalProperties", "type", "description", "title"}:
                        continue
                    full = f"{prefix}.{k}" if prefix else k
                    if k not in {"files", "artifacts", "deliverables"} and prefix == "" and k not in required_keys:
                        required_keys.append(k)
                    if isinstance(v, str) and "|" in v and len(v) <= 80:
                        toks = [t.strip() for t in v.split("|") if t.strip()]
                        if 2 <= len(toks) <= 8:
                            allowed_statuses[full] = toks
                    elif isinstance(v, dict) and isinstance(v.get("enum"), list):
                        allowed_statuses[full] = [str(x) for x in v["enum"]]
                    if k in {"files", "artifacts", "deliverables", "required_files"} and isinstance(v, list):
                        for item in v:
                            if isinstance(item, str):
                                required_files.append(item)
                            elif isinstance(item, dict) and item.get("path"):
                                required_files.append(str(item["path"]))
                    if isinstance(v, dict):
                        walk_contract(v, full)
        elif isinstance(obj, list) and prefix == "":
            for item in obj:
                if isinstance(item, str) and item not in required_keys:
                    required_keys.append(item)

    if oc is not None:
        walk_contract(oc)

    return {
        "case_id": case_data.get("case_id") or case_data.get("id"),
        "has_output_contract": oc is not None,
        "output_contract": oc,
        "required_keys": required_keys,
        "allowed_enums": allowed_statuses,
        "required_files": required_files,
        "additional_properties": additional_properties,
    }


def extract_printed_cues(rel_path: str, segments: List[Dict[str, Any]]) -> Dict[str, Any]:
    sample_ns: List[Dict[str, Any]] = []
    fractions: List[Dict[str, Any]] = []
    p_values: List[Dict[str, Any]] = []
    cis: List[Dict[str, Any]] = []
    test_stats: List[Dict[str, Any]] = []
    methods: List[Dict[str, Any]] = []

    for seg in segments:
        txt = seg.get("text") or ""
        loc = seg.get("locator") or "body"
        if not txt:
            continue

        def snippet(m: re.Match) -> str:
            a = max(0, m.start() - 45)
            b = min(len(txt), m.end() + 55)
            return re.sub(r"\s+", " ", txt[a:b]).strip()

        for m in SAMPLE_N_RE.finditer(txt):
            sample_ns.append({
                "file": rel_path, "locator": loc, "symbol": m.group(1),
                "printed_value": m.group(2), "int_value": int(m.group(2).replace(",", "")),
                "context": snippet(m),
            })
        for m in FRACTION_N_RE.finditer(txt):
            fractions.append({
                "file": rel_path, "locator": loc,
                "printed": m.group(0), "numerator": int(m.group(1)),
                "denominator": int(m.group(2)), "printed_pct": m.group(3),
                "context": snippet(m),
            })
        for m in P_VALUE_RE.finditer(txt):
            p_values.append({
                "file": rel_path, "locator": loc,
                "printed": m.group(0).strip(), "context": snippet(m),
            })
        for m in CI_RE.finditer(txt):
            cis.append({
                "file": rel_path, "locator": loc,
                "printed": m.group(1).strip(), "context": snippet(m),
            })
        for m in TEST_STAT_RE.finditer(txt):
            test_stats.append({
                "file": rel_path, "locator": loc,
                "printed": m.group(1).strip(), "context": snippet(m),
            })
        seen_m = set()
        for m in METHOD_CUE_RE.finditer(txt):
            tok = m.group(1).strip()
            low = tok.lower()
            if low not in seen_m:
                seen_m.add(low)
                methods.append({"file": rel_path, "locator": loc, "method": tok, "context": snippet(m)})

    return {
        "sample_sizes": sample_ns[:120],
        "fractions": fractions[:120],
        "p_values": p_values[:120],
        "confidence_intervals": cis[:80],
        "test_statistics": test_stats[:120],
        "statistical_methods_mentioned": methods[:80],
    }


def build_reconciliation_candidates(all_cues: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Surface printed-value variation across locators for reviewer inspection (NO reanalysis)."""
    by_total_N: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    by_lower_n: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    denominators: Dict[int, List[Dict[str, Any]]] = defaultdict(list)

    for cue in all_cues:
        for item in cue["sample_sizes"]:
            if item["symbol"] == "N":
                by_total_N[item["printed_value"]].append({
                    "file": item["file"], "locator": item["locator"], "context": item["context"]
                })
            else:
                by_lower_n[item["printed_value"]].append({
                    "file": item["file"], "locator": item["locator"], "context": item["context"]
                })
        for fr in cue["fractions"]:
            denominators[fr["denominator"]].append({
                "file": fr["file"], "locator": fr["locator"], "printed": fr["printed"], "context": fr["context"]
            })

    candidates: List[Dict[str, Any]] = []
    if len(by_total_N) > 1:
        candidates.append({
            "kind": "multiple_printed_total_N_values",
            "distinct_printed_values": sorted(by_total_N.keys()),
            "occurrences": {k: v[:6] for k, v in by_total_N.items()},
            "note": "Distinct printed N values found across sections; verify whether they reflect enrolled vs analyzed cohorts or an internal reporting discrepancy.",
        })
    if len(denominators) > 1:
        candidates.append({
            "kind": "multiple_printed_denominators",
            "distinct_denominators": sorted(denominators.keys()),
            "occurrences": {str(k): v[:5] for k, v in denominators.items()},
            "note": "Distinct denominators in n/N (%) expressions; verify subgroup vs full-cohort labeling without recalculating statistics.",
        })

    return {
        "no_reanalysis_performed": True,
        "candidate_for_reviewer_verification_only": True,
        "distinct_N_count": len(by_total_N),
        "distinct_n_count": len(by_lower_n),
        "distinct_fraction_denominators": sorted(denominators.keys()),
        "candidates": candidates,
    }


def detect_facets_in_text(text: str) -> Dict[str, bool]:
    low = text.lower()
    return {name: any(k in low for k in kws) for name, kws in CORE_FACETS}


def build_early_partial_result(intake: Dict[str, Any]) -> Dict[str, Any]:
    """Write an honest partial checkpoint preserving exact case_id and output_contract shape."""
    contract = intake["contract"]
    oc = contract.get("output_contract")
    out: Dict[str, Any] = {}
    if isinstance(oc, dict) and not isinstance(oc.get("properties"), dict):
        # Preserve top-level literal structure without leaking template placeholders as completed answers
        for k, v in oc.items():
            out[k] = v
    if contract.get("case_id") is not None:
        out["case_id"] = contract["case_id"]
    if oc is not None and "output_contract" not in out:
        out["output_contract"] = oc
    out["parse_status"] = intake["parse_status"]
    out["case_status"] = "blocked" if intake["parse_status"] == "failed" else "partial"
    out["missing_information"] = intake["missing_information"]
    out["source_inventory_summary"] = [
        {"file": f["rel_path"], "role": f["role"], "parse_quality": f["parse_quality"], "sha256": f["sha256"]}
        for f in intake["inventory"]
    ]
    return out


def inspect_input_dir(input_dir: pathlib.Path) -> Dict[str, Any]:
    inventory: List[Dict[str, Any]] = []
    all_cues: List[Dict[str, Any]] = []
    missing_info: List[str] = []
    case_data: Dict[str, Any] = {}
    task_text = ""

    if not input_dir.exists():
        return {
            "input_dir": str(input_dir),
            "parse_status": "failed",
            "missing_information": [f"Input directory does not exist: {input_dir}"],
            "contract": extract_contract_summary({}),
            "inventory": [],
            "task_facets_detected": {},
            "printed_cues_by_file": {},
            "reconciliation_candidates": {"no_reanalysis_performed": True, "candidates": []},
        }

    files = sorted(p for p in input_dir.rglob("*") if p.is_file() and "__pycache__" not in p.parts)
    if not files:
        missing_info.append("No files found under input directory.")

    printed_by_file: Dict[str, Any] = {}
    source_qualities: List[str] = []

    for path in files:
        rel = path.relative_to(input_dir).as_posix()
        role = classify_role(rel)
        digest = sha256_file(path)
        size = path.stat().st_size
        ext = path.suffix.lower()

        if ext == ".pdf":
            parsed = _extract_pdf(path)
        elif ext == ".docx":
            parsed = _extract_docx(path)
        elif ext == ".xlsx":
            parsed = _extract_xlsx(path)
        elif ext in TEXT_EXTS:
            parsed = _extract_text_like(path)
        elif ext in {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".webp"}:
            parsed = {
                "readable": False, "parse_quality": "partial", "engine": "image_unparsed",
                "page_count": None, "warnings": ["raster_image_requires_visual_or_ocr_inspection"], "segments": [],
            }
        else:
            parsed = {
                "readable": False, "parse_quality": "partial", "engine": "unsupported_binary",
                "page_count": None, "warnings": [f"unsupported_extension:{ext}"], "segments": [],
            }

        if role == "case_contract":
            try:
                case_data = json.loads(path.read_text(encoding="utf-8"))
            except Exception as exc:
                missing_info.append(f"Failed to parse {rel}: {exc}")
                parsed["parse_quality"] = "failed"
                parsed["readable"] = False
        elif role == "task_spec":
            task_text = "\n".join(s.get("text", "") for s in parsed.get("segments", []))

        if role not in {"case_contract", "task_spec", "environment_resources"}:
            source_qualities.append(parsed["parse_quality"])
            if parsed["parse_quality"] == "failed":
                missing_info.append(f"Unreadable source file: {rel} ({'; '.join(parsed.get('warnings', []))})")
            elif parsed.get("low_text_pages"):
                missing_info.append(f"Low-text/possible scan pages in {rel}: {parsed['low_text_pages']}")
            cues = extract_printed_cues(rel, parsed.get("segments", []))
            printed_by_file[rel] = cues
            all_cues.append(cues)

        inventory.append({
            "rel_path": rel,
            "role": role,
            "size_bytes": size,
            "sha256": digest,
            "format": ext or "no_ext",
            "readable": parsed["readable"],
            "parse_quality": parsed["parse_quality"],
            "engine": parsed.get("engine"),
            "page_count": parsed.get("page_count"),
            "low_text_pages": parsed.get("low_text_pages", []),
            "segment_count": len(parsed.get("segments", [])),
            "warnings": parsed.get("warnings", []),
        })

    if not case_data:
        missing_info.append("case.json not found or empty under input directory.")
    if not task_text.strip():
        missing_info.append("task.md not found or empty under input directory.")
    if not source_qualities:
        parse_status = "failed"
        missing_info.append("No scientific source files found beyond metadata/task.")
    elif all(q == "failed" for q in source_qualities):
        parse_status = "failed"
    elif any(q in {"partial", "failed"} for q in source_qualities):
        parse_status = "partial"
    else:
        parse_status = "ok"

    contract = extract_contract_summary(case_data)
    combined_source_text = task_text + "\n" + json.dumps(case_data, ensure_ascii=False)
    return {
        "input_dir": str(input_dir),
        "parse_status": parse_status,
        "missing_information": missing_info,
        "contract": contract,
        "inventory": inventory,
        "task_facets_detected": detect_facets_in_text(combined_source_text),
        "printed_cues_by_file": printed_by_file,
        "reconciliation_candidates": build_reconciliation_candidates(all_cues),
    }


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Deterministic intake & printed-value indexer for Research Methods & Statistics Review.")
    parser.add_argument("input_dir", help="Path to runtime /input directory")
    parser.add_argument("--out", help="Path to write review_intake.json (e.g., /app/work/review_intake.json)")
    parser.add_argument("--early-result", help="Optional path to write honest early partial result.json")
    parser.add_argument("--force", action="store_true", help="Overwrite existing --early-result file")
    args = parser.parse_args(argv)

    intake = inspect_input_dir(pathlib.Path(args.input_dir))
    payload = json.dumps(intake, ensure_ascii=False, indent=2)
    if args.out:
        out_p = pathlib.Path(args.out)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(payload, encoding="utf-8")
    else:
        print(payload)

    if args.early_result:
        er_p = pathlib.Path(args.early_result)
        if args.force or not er_p.exists() or er_p.stat().st_size == 0:
            er_p.parent.mkdir(parents=True, exist_ok=True)
            er_p.write_text(json.dumps(build_early_partial_result(intake), ensure_ascii=False, indent=2), encoding="utf-8")

    return 0 if intake["parse_status"] != "failed" else 2


if __name__ == "__main__":
    raise SystemExit(main())
