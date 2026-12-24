#!/usr/bin/env python3
"""Deterministic read-only intake, contract extraction, evidence-depth tagging, and claim/feasibility indexing
for Evidence-Bounded Research Topic and Novelty Assessment (Ch38).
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
from typing import Any, Dict, List, Optional

sys.dont_write_bytecode = True

TEXT_EXTS = {
    ".txt", ".md", ".markdown", ".rst", ".tex", ".bib", ".ris", ".csv", ".tsv",
    ".json", ".yaml", ".yml", ".xml", ".html", ".htm", ".log",
}

QUALIFIER_RE = re.compile(
    r"\b(?:may|might|could|potentially|preliminary|under\s+condition|in\s+this\s+subset|"
    r"hypothesiz\w*|suggest\w*|appear\w*\s+to|conditional\s+on)\b|"
    r"(?:可能|有望|初步|在特定条件下|假设|子集)",
    re.IGNORECASE,
)

FEASIBILITY_DIMS = [
    ("data_availability_rights", ["dataset", "data access", "permission", "license", "repository", "cohort", "数据权限", "数据可用", "数据集"]),
    ("sample_size_quality", ["sample size", "cohort size", "specimens", "patients", "samples", "样本量", "样本"]),
    ("instruments_compute", ["gpu", "cluster", "compute", "instrument", "microscop", "spectrom", "sequenc", "equipment", "算力", "仪器", "设备"]),
    ("software_dependencies", ["software", "pipeline", "package", "codebase", "api", "tool", "软件", "代码", "工具"]),
    ("timeline_personnel", ["timeline", "months", "weeks", "personnel", "staff", "expertise", "training", "时间表", "周期", "人员"]),
    ("ethics_safety_approval", ["irb", "ethics", "biosafety", "consent", "approval", "regulatory", "伦理", "生物安全", "知情同意", "审批"]),
    ("cost_budget", ["budget", "cost", "funding", "grant", "fee", "经费", "预算", "成本"]),
]

FULLTEXT_SECTIONS_RE = re.compile(
    r"\b(?:methods|materials\s+and\s+methods|experimental|results|discussion|supplementary)\b|(?:研究方法|实验方法|结果与讨论)",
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
                pages.append({"page_index": idx, "char_count": len(txt), "low_text": len(txt) < 40, "text": txt})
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
                pages.append({"page_index": idx, "char_count": len(txt), "low_text": len(txt) < 40, "text": txt})
        except Exception as exc:
            warnings.append(f"pypdf_unavailable: {exc}")
    if not pages:
        return {"readable": False, "parse_quality": "failed", "engine": engine or "none", "page_count": None, "low_text_pages": [], "warnings": warnings or ["no_pdf_extractor"], "text": ""}
    low = [p["page_index"] for p in pages if p["low_text"]]
    qual = "failed" if len(low) == len(pages) else ("partial" if low else "ok")
    text = "\n\n".join(f"[Page {p['page_index']}]\n{p['text']}" for p in pages)
    return {"readable": qual != "failed", "parse_quality": qual, "engine": engine, "page_count": len(pages), "low_text_pages": low, "warnings": warnings, "text": text}


def _extract_docx(path: pathlib.Path) -> Dict[str, Any]:
    try:
        with zipfile.ZipFile(path, "r") as zf:
            if "word/document.xml" not in zf.namelist():
                return {"readable": False, "parse_quality": "failed", "engine": "ooxml", "page_count": None, "low_text_pages": [], "warnings": ["missing word/document.xml"], "text": ""}
            root = ET.fromstring(zf.read("word/document.xml"))
            ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
            paras = ["".join(t.text or "" for t in p.findall(".//w:t", ns)).strip() for p in root.findall(".//w:p", ns)]
            text = "\n".join(p for p in paras if p)
        return {"readable": bool(text), "parse_quality": "ok" if text else "partial", "engine": "ooxml", "page_count": None, "low_text_pages": [], "warnings": [], "text": text}
    except Exception as exc:
        return {"readable": False, "parse_quality": "failed", "engine": "ooxml", "page_count": None, "low_text_pages": [], "warnings": [str(exc)], "text": ""}


def _extract_text(path: pathlib.Path) -> Dict[str, Any]:
    try:
        raw = path.read_text(encoding="utf-8")
        enc = "utf-8"
    except UnicodeDecodeError:
        raw = path.read_text(encoding="latin-1", errors="replace")
        enc = "latin-1"
    except Exception as exc:
        return {"readable": False, "parse_quality": "failed", "engine": "text", "page_count": None, "low_text_pages": [], "warnings": [str(exc)], "text": ""}
    ext = path.suffix.lower()
    if ext in {".html", ".htm"}:
        txt = re.sub(r"(?is)<(script|style).*?>.*?</\1>", " ", raw)
        txt = html.unescape(re.sub(r"(?is)<[^>]+>", " ", txt))
    elif ext in {".csv", ".tsv"}:
        delim = "\t" if ext == ".tsv" else ","
        rows = list(csv.reader(io.StringIO(raw), delimiter=delim))
        txt = "\n".join(f"Row {i}: " + " | ".join(r) for i, r in enumerate(rows[:300], start=1))
    else:
        txt = raw
    return {"readable": bool(txt.strip()), "parse_quality": "ok" if txt.strip() else "partial", "engine": f"text:{enc}", "page_count": None, "low_text_pages": [], "warnings": [], "text": txt}


def classify_source_role(rel: str) -> str:
    low = rel.lower().replace("\\", "/")
    name = pathlib.Path(low).name
    if name == "case.json":
        return "case_contract"
    if name == "task.md":
        return "task_spec"
    if name in {"resources.yaml", "resources.yml"} or "environment/" in low:
        return "environment_resources"
    if any(k in low for k in ("proposal", "idea", "topic", "pitch", "draft", "选题", "开题", "设想")):
        return "proposal"
    if any(k in low for k in ("search", "query", "trace", "log", "retrieval", "检索")):
        return "search_trace"
    if any(k in low for k in ("feasib", "resource", "budget", "protocol", "ethics", "irb", "可行性", "方案", "资源")):
        return "feasibility_or_protocol"
    if any(k in low for k in ("rubric", "criteria", "guideline")):
        return "rubric"
    if any(k in low for k in ("lit", "paper", "ref", "prior", "bib", "abstract", "record", "corpus", "文献", ".bib", ".ris")):
        return "literature_record"
    return "supplied_material"


def assess_evidence_depth(role: str, ext: str, text: str, readable: bool) -> str:
    if not readable:
        return "unreadable"
    if role in {"case_contract", "task_spec", "environment_resources", "rubric"}:
        return "metadata_or_spec"
    if ext in {".bib", ".ris"}:
        return "metadata_only"
    if len(text) < 1800 and not FULLTEXT_SECTIONS_RE.search(text):
        if re.search(r"\b(?:abstract|doi|pmid|arxiv|title)\b|摘要", text, re.I):
            return "abstract_or_metadata_only"
        return "short_excerpt"
    if FULLTEXT_SECTIONS_RE.search(text) and len(text) >= 1800:
        return "full_text"
    return "partial_text"


def extract_contract_summary(case_data: Dict[str, Any]) -> Dict[str, Any]:
    oc = case_data.get("output_contract")
    required_keys: List[str] = []
    allowed_enums: Dict[str, List[str]] = {}
    required_files: List[str] = []
    additional_props: Optional[bool] = None

    def walk(obj: Any, prefix: str = "") -> None:
        nonlocal additional_props
        if isinstance(obj, dict):
            if "additionalProperties" in obj and prefix == "":
                additional_props = bool(obj["additionalProperties"])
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
                        allowed_enums[full] = [str(x) for x in v["enum"]]
                    walk(v, full)
            else:
                for k, v in obj.items():
                    if k in {"required", "required_fields", "additionalProperties", "type", "description", "title"}:
                        continue
                    full = f"{prefix}.{k}" if prefix else k
                    if prefix == "" and k not in {"files", "artifacts", "deliverables"} and k not in required_keys:
                        required_keys.append(k)
                    if isinstance(v, str) and "|" in v and len(v) <= 90:
                        toks = [t.strip() for t in v.split("|") if t.strip()]
                        if 2 <= len(toks) <= 8:
                            allowed_enums[full] = toks
                    elif isinstance(v, dict) and isinstance(v.get("enum"), list):
                        allowed_enums[full] = [str(x) for x in v["enum"]]
                    if k in {"files", "artifacts", "deliverables", "required_files"} and isinstance(v, list):
                        for item in v:
                            if isinstance(item, str):
                                required_files.append(item)
                            elif isinstance(item, dict) and item.get("path"):
                                required_files.append(str(item["path"]))
                    if isinstance(v, dict):
                        walk(v, full)
        elif isinstance(obj, list) and prefix == "":
            for item in obj:
                if isinstance(item, str) and item not in required_keys:
                    required_keys.append(item)

    if oc is not None:
        walk(oc)

    return {
        "case_id": case_data.get("case_id") or case_data.get("id"),
        "has_output_contract": oc is not None,
        "output_contract": oc,
        "required_keys": required_keys,
        "allowed_enums": allowed_enums,
        "required_files": required_files,
        "additional_properties": additional_props,
    }


def extract_claim_and_feasibility_cues(rel: str, text: str) -> Dict[str, Any]:
    lines = text.splitlines()
    claim_cues: List[Dict[str, Any]] = []
    feas_cues: List[Dict[str, Any]] = []
    claim_re = re.compile(
        r"\b(?:propos\w*|hypothes\w*|aim\w*|claim\w*|expect\w*|improv\w*|outperform\w*|novel|first|compar\w*|baseline|metric)\b|"
        r"(?:提出|假设|旨在|创新|预期|改进|优于|对比|基线|指标)",
        re.IGNORECASE,
    )
    for ln, line in enumerate(lines, start=1):
        s = line.strip()
        if len(s) < 15:
            continue
        if claim_re.search(s) and len(claim_cues) < 40:
            quals = sorted({m.group(0).strip() for m in QUALIFIER_RE.finditer(s)})
            claim_cues.append({"file": rel, "line": ln, "text": s[:240], "qualifiers": quals})
        low = s.lower()
        for dim, kws in FEASIBILITY_DIMS:
            if any(k in low for k in kws) and len(feas_cues) < 50:
                feas_cues.append({"file": rel, "line": ln, "dimension": dim, "text": s[:220]})
                break
    return {"claim_cues": claim_cues, "feasibility_cues": feas_cues}


def build_early_partial_result(intake: Dict[str, Any]) -> Dict[str, Any]:
    contract = intake["contract"]
    oc = contract.get("output_contract")
    out: Dict[str, Any] = {}
    if isinstance(oc, dict) and not isinstance(oc.get("properties"), dict):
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
        {"file": r["rel_path"], "role": r["role"], "evidence_depth": r["evidence_depth"], "sha256": r["sha256"]}
        for r in intake["inventory"]
    ]
    return out


def inspect_topic_packet(input_dir: pathlib.Path) -> Dict[str, Any]:
    inventory: List[Dict[str, Any]] = []
    missing_info: List[str] = []
    case_data: Dict[str, Any] = {}
    task_text = ""
    cues_by_file: Dict[str, Any] = {}
    qualities: List[str] = []

    if not input_dir.exists():
        return {
            "input_dir": str(input_dir),
            "parse_status": "failed",
            "missing_information": [f"Input directory missing: {input_dir}"],
            "contract": extract_contract_summary({}),
            "inventory": [],
            "cues_by_file": {},
            "scope_summary": {"total_files": 0, "full_text_sources": 0, "abstract_or_metadata_only": 0},
        }

    files = sorted(p for p in input_dir.rglob("*") if p.is_file() and "__pycache__" not in p.parts)
    if not files:
        missing_info.append("No files present under input directory.")

    for path in files:
        rel = path.relative_to(input_dir).as_posix()
        role = classify_source_role(rel)
        ext = path.suffix.lower()
        digest = sha256_file(path)

        if ext == ".pdf":
            parsed = _extract_pdf(path)
        elif ext == ".docx":
            parsed = _extract_docx(path)
        elif ext in TEXT_EXTS:
            parsed = _extract_text(path)
        else:
            parsed = {"readable": False, "parse_quality": "partial", "engine": "binary", "page_count": None, "low_text_pages": [], "warnings": [f"unparsed_ext:{ext}"], "text": ""}

        if role == "case_contract":
            try:
                case_data = json.loads(path.read_text(encoding="utf-8"))
            except Exception as exc:
                missing_info.append(f"Malformed {rel}: {exc}")
                parsed["readable"] = False
                parsed["parse_quality"] = "failed"
        elif role == "task_spec":
            task_text = parsed.get("text", "")

        depth = assess_evidence_depth(role, ext, parsed.get("text", ""), parsed["readable"])
        if role not in {"case_contract", "task_spec", "environment_resources"}:
            qualities.append(parsed["parse_quality"])
            if parsed["parse_quality"] == "failed":
                missing_info.append(f"Unreadable source: {rel}")
            elif depth in {"metadata_only", "abstract_or_metadata_only"}:
                missing_info.append(f"Limited evidence depth ({depth}) for {rel}: do not infer full-text methods/results.")
            cues_by_file[rel] = extract_claim_and_feasibility_cues(rel, parsed.get("text", ""))

        inventory.append({
            "rel_path": rel,
            "role": role,
            "format": ext or "no_ext",
            "size_bytes": path.stat().st_size,
            "sha256": digest,
            "readable": parsed["readable"],
            "parse_quality": parsed["parse_quality"],
            "evidence_depth": depth,
            "page_count": parsed.get("page_count"),
            "low_text_pages": parsed.get("low_text_pages", []),
            "char_count": len(parsed.get("text", "")),
            "warnings": parsed.get("warnings", []),
        })

    if not case_data:
        missing_info.append("case.json not found under input directory.")
    if not task_text.strip():
        missing_info.append("task.md not found or empty under input directory.")
    if not qualities:
        parse_status = "failed"
        missing_info.append("No proposal or literature sources supplied.")
    elif all(q == "failed" for q in qualities):
        parse_status = "failed"
    elif any(q in {"partial", "failed"} for q in qualities):
        parse_status = "partial"
    else:
        parse_status = "ok"

    full_cnt = sum(1 for r in inventory if r["evidence_depth"] == "full_text")
    abs_cnt = sum(1 for r in inventory if r["evidence_depth"] in {"metadata_only", "abstract_or_metadata_only"})

    return {
        "input_dir": str(input_dir),
        "parse_status": parse_status,
        "missing_information": missing_info,
        "contract": extract_contract_summary(case_data),
        "inventory": inventory,
        "cues_by_file": cues_by_file,
        "scope_summary": {
            "total_files": len(inventory),
            "full_text_sources": full_cnt,
            "abstract_or_metadata_only": abs_cnt,
            "finite_packet_notice": "Supplied files constitute a finite local packet; absence here does not prove global novelty.",
        },
    }


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Deterministic intake for Research Topic & Novelty Assessment.")
    parser.add_argument("input_dir", help="Path to /input directory")
    parser.add_argument("--out", help="Output path for topic_intake.json")
    parser.add_argument("--early-result", help="Optional early partial result.json path")
    parser.add_argument("--force", action="store_true", help="Overwrite existing --early-result")
    args = parser.parse_args(argv)

    intake = inspect_topic_packet(pathlib.Path(args.input_dir))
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
