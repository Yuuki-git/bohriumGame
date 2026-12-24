#!/usr/bin/env python3
"""Deterministic read-only /input inventory, contract extraction, evidence-class partition,
and version/constraint cue indexer for Experimental Feasibility Audit (Ch46).
"""
from __future__ import annotations

import argparse
import csv
import hashlib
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
    ".txt", ".md", ".markdown", ".rst", ".csv", ".tsv", ".json", ".yaml", ".yml",
    ".xml", ".html", ".htm", ".tex", ".bib",
}

VERSION_RE = re.compile(r"\b(?:v[1-9]|version\s*[1-9]|candidate\s*[1-9]|plan\s*[1-9]|方案\s*[1-9]|版本\s*[1-9])\b", re.I)
ETHICS_RE = re.compile(r"\b(?:IRB|IACUC|EHS|biosafety|BSL-[1-4]|ethics|consent|hazard|regulated|approval|permit)\b|(?:伦理|生物安全|危险品|知情同意|审批)", re.I)
PROSPECTIVE_RE = re.compile(r"\b(?:prospective|tentative|conditional|subject\s+to\s+booking|organizer\s+contract|planning\s+term)\b|(?:前瞻性|有条件|拟预约|组织方合同)", re.I)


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
    warnings: List[str] = []
    engine = None
    mod = _import_pymupdf()
    if mod is not None:
        engine = "pymupdf"
        try:
            doc = mod.open(str(path))
            for idx, pg in enumerate(doc, start=1):
                txt = (pg.get_text("text") or "").strip()
                pages.append({"page": idx, "low_text": len(txt) < 40, "text": txt})
            doc.close()
        except Exception as exc:
            warnings.append(f"pymupdf_error: {exc}")
            pages = []
    if not pages:
        try:
            import pypdf  # type: ignore
            engine = "pypdf"
            r = pypdf.PdfReader(str(path))
            for idx, pg in enumerate(r.pages, start=1):
                txt = (pg.extract_text() or "").strip()
                pages.append({"page": idx, "low_text": len(txt) < 40, "text": txt})
        except Exception as exc:
            warnings.append(f"pypdf_unavailable: {exc}")
    if not pages:
        return {"readable": False, "parse_quality": "failed", "engine": engine or "none", "page_count": None, "low_text_pages": [], "warnings": warnings or ["no_pdf_extractor"], "text": ""}
    low = [p["page"] for p in pages if p["low_text"]]
    qual = "failed" if len(low) == len(pages) else ("partial" if low else "ok")
    text = "\n\n".join(f"[Page {p['page']}]\n{p['text']}" for p in pages)
    return {"readable": qual != "failed", "parse_quality": qual, "engine": engine, "page_count": len(pages), "low_text_pages": low, "warnings": warnings, "text": text}


def _extract_docx(path: pathlib.Path) -> Dict[str, Any]:
    try:
        with zipfile.ZipFile(path, "r") as zf:
            if "word/document.xml" not in zf.namelist():
                return {"readable": False, "parse_quality": "failed", "engine": "ooxml", "page_count": None, "low_text_pages": [], "warnings": ["missing document.xml"], "text": ""}
            root = ET.fromstring(zf.read("word/document.xml"))
            ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
            paras = ["".join(t.text or "" for t in p.findall(".//w:t", ns)).strip() for p in root.findall(".//w:p", ns)]
            text = "\n".join(p for p in paras if p)
        return {"readable": bool(text), "parse_quality": "ok" if text else "partial", "engine": "ooxml", "page_count": None, "low_text_pages": [], "warnings": [], "text": text}
    except Exception as exc:
        return {"readable": False, "parse_quality": "failed", "engine": "ooxml", "page_count": None, "low_text_pages": [], "warnings": [str(exc)], "text": ""}


def _extract_xlsx(path: pathlib.Path) -> Dict[str, Any]:
    try:
        lines: List[str] = []
        with zipfile.ZipFile(path, "r") as zf:
            names = set(zf.namelist())
            shared: List[str] = []
            if "xl/sharedStrings.xml" in names:
                sr = ET.fromstring(zf.read("xl/sharedStrings.xml"))
                for si in sr:
                    if si.tag.endswith("}si") or si.tag == "si":
                        shared.append("".join(el.text or "" for el in si.iter() if el.tag.endswith("}t") or el.tag == "t"))
            for sf in sorted(n for n in names if re.match(r"xl/worksheets/sheet\d+\.xml$", n)):
                root = ET.fromstring(zf.read(sf))
                lines.append(f"=== {pathlib.Path(sf).stem} ===")
                for row in root.iter():
                    if not (row.tag.endswith("}row") or row.tag == "row"):
                        continue
                    vals: List[str] = []
                    for c in row:
                        if not (c.tag.endswith("}c") or c.tag == "c"):
                            continue
                        ct = c.attrib.get("t", "")
                        f_el = next((ch for ch in c if ch.tag.endswith("}f") or ch.tag == "f"), None)
                        v_el = next((ch for ch in c if ch.tag.endswith("}v") or ch.tag == "v"), None)
                        is_el = next((ch for ch in c if ch.tag.endswith("}is") or ch.tag == "is"), None)
                        val = ""
                        if ct == "s" and v_el is not None and (v_el.text or "").isdigit():
                            i = int(v_el.text)
                            val = shared[i] if 0 <= i < len(shared) else v_el.text
                        elif ct == "inlineStr" and is_el is not None:
                            val = "".join(t.text or "" for t in is_el.iter() if t.tag.endswith("}t") or t.tag == "t")
                        elif v_el is not None and v_el.text is not None:
                            val = v_el.text
                        if f_el is not None and f_el.text:
                            val = f"{val} [formula:={f_el.text}]"
                        if val != "":
                            vals.append(f"{c.attrib.get('r', '')}={val}")
                    if vals:
                        lines.append(", ".join(vals))
        txt = "\n".join(lines[:400])
        return {"readable": bool(txt), "parse_quality": "ok" if txt else "partial", "engine": "ooxml_xlsx", "page_count": None, "low_text_pages": [], "warnings": [], "text": txt}
    except Exception as exc:
        return {"readable": False, "parse_quality": "failed", "engine": "ooxml_xlsx", "page_count": None, "low_text_pages": [], "warnings": [str(exc)], "text": ""}


def _extract_text(path: pathlib.Path) -> Dict[str, Any]:
    try:
        txt = path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError:
        txt = path.read_text(encoding="latin-1", errors="replace")
    except Exception as exc:
        return {"readable": False, "parse_quality": "failed", "engine": "text", "page_count": None, "low_text_pages": [], "warnings": [str(exc)], "text": ""}
    if path.suffix.lower() in {".csv", ".tsv"}:
        delim = "\t" if path.suffix.lower() == ".tsv" else ","
        rows = list(csv.reader(io.StringIO(txt), delimiter=delim))
        txt = "\n".join(f"Row {i}: " + " | ".join(r) for i, r in enumerate(rows[:300], start=1))
    return {"readable": bool(txt.strip()), "parse_quality": "ok" if txt.strip() else "partial", "engine": "text", "page_count": None, "low_text_pages": [], "warnings": [], "text": txt}


def classify_feasibility_role(rel: str) -> str:
    low = rel.lower().replace("\\", "/")
    name = pathlib.Path(low).name
    if name == "case.json":
        return "case_contract"
    if name == "task.md":
        return "task_spec"
    if any(k in low for k in ("plan", "v1", "v2", "v3", "candidate", "protocol", "draft")):
        return "candidate_plan"
    if any(k in low for k in ("contract", "booking", "calendar", "schedule", "price", "budget", "equipment", "facility", "inventory", "material", "reagent", "sample", "resource")):
        return "prospective_contract_or_resource"
    if any(k in low for k in ("ethics", "irb", "iacuc", "ehs", "safety", "policy", "approval", "rubric", "threshold")):
        return "ethics_safety_or_rubric"
    return "supplied_source"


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


def build_early_partial(intake: Dict[str, Any]) -> Dict[str, Any]:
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
    out["inspected_inventory"] = [
        {"file": r["rel_path"], "role": r["role"], "parse_quality": r["parse_quality"], "sha256": r["sha256"]}
        for r in intake["inventory"]
    ]
    return out


def inspect_feasibility_case(input_dir: pathlib.Path) -> Dict[str, Any]:
    inventory: List[Dict[str, Any]] = []
    missing_info: List[str] = []
    case_data: Dict[str, Any] = {}
    task_text = ""
    detected_versions: set[str] = set()
    ethics_cues: Dict[str, List[str]] = {}
    prospective_files: List[str] = []
    qualities: List[str] = []

    if not input_dir.exists():
        return {
            "input_dir": str(input_dir),
            "parse_status": "failed",
            "missing_information": [f"Input directory missing: {input_dir}"],
            "contract": extract_contract_summary({}),
            "inventory": [],
            "detected_plan_versions": [],
            "ethics_safety_cues": {},
            "prospective_contract_files": [],
        }

    for path in sorted(p for p in input_dir.rglob("*") if p.is_file() and "__pycache__" not in p.parts):
        rel = path.relative_to(input_dir).as_posix()
        role = classify_feasibility_role(rel)
        ext = path.suffix.lower()
        digest = sha256_file(path)

        if ext == ".pdf":
            parsed = _extract_pdf(path)
        elif ext == ".docx":
            parsed = _extract_docx(path)
        elif ext == ".xlsx":
            parsed = _extract_xlsx(path)
        elif ext in TEXT_EXTS:
            parsed = _extract_text(path)
        else:
            parsed = {"readable": False, "parse_quality": "partial", "engine": "binary", "page_count": None, "low_text_pages": [], "warnings": [f"unparsed_ext:{ext}"], "text": ""}

        txt = parsed.get("text", "")
        if role == "case_contract":
            try:
                case_data = json.loads(path.read_text(encoding="utf-8"))
            except Exception as exc:
                missing_info.append(f"Malformed {rel}: {exc}")
                parsed["readable"] = False
                parsed["parse_quality"] = "failed"
        elif role == "task_spec":
            task_text = txt
        else:
            qualities.append(parsed["parse_quality"])
            if parsed["parse_quality"] == "failed":
                missing_info.append(f"Unreadable input file: {rel}")
            for vm in VERSION_RE.finditer(f"{rel} {txt[:6000]}"):
                detected_versions.add(vm.group(0).strip().lower())
            ec = sorted({m.group(0).strip() for m in ETHICS_RE.finditer(txt)})
            if ec:
                ethics_cues[rel] = ec[:20]
            if role == "prospective_contract_or_resource" or PROSPECTIVE_RE.search(txt):
                prospective_files.append(rel)

        inventory.append({
            "rel_path": rel,
            "role": role,
            "format": ext or "no_ext",
            "size_bytes": path.stat().st_size,
            "sha256": digest,
            "readable": parsed["readable"],
            "parse_quality": parsed["parse_quality"],
            "page_count": parsed.get("page_count"),
            "low_text_pages": parsed.get("low_text_pages", []),
            "warnings": parsed.get("warnings", []),
        })

    if not case_data:
        missing_info.append("case.json not found.")
    if not task_text.strip():
        missing_info.append("task.md not found or empty.")
    if not qualities:
        parse_status = "failed"
    elif all(q == "failed" for q in qualities):
        parse_status = "failed"
    elif any(q != "ok" for q in qualities):
        parse_status = "partial"
    else:
        parse_status = "ok"

    return {
        "input_dir": str(input_dir),
        "parse_status": parse_status,
        "missing_information": missing_info,
        "contract": extract_contract_summary(case_data),
        "inventory": inventory,
        "detected_plan_versions": sorted(detected_versions),
        "ethics_safety_cues": ethics_cues,
        "prospective_contract_files": sorted(set(prospective_files)),
    }


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Read-only /input intake for Experimental Feasibility Audit (Ch46).")
    parser.add_argument("input_dir", help="Path to /input directory")
    parser.add_argument("--out", help="Output path for feasibility_intake.json")
    parser.add_argument("--early-result", help="Optional path for honest early partial result.json")
    parser.add_argument("--force", action="store_true", help="Overwrite existing --early-result")
    args = parser.parse_args(argv)

    intake = inspect_feasibility_case(pathlib.Path(args.input_dir))
    txt = json.dumps(intake, ensure_ascii=False, indent=2)
    if args.out:
        op = pathlib.Path(args.out)
        op.parent.mkdir(parents=True, exist_ok=True)
        op.write_text(txt, encoding="utf-8")
    else:
        print(txt)

    if args.early_result:
        ep = pathlib.Path(args.early_result)
        if args.force or not ep.exists() or ep.stat().st_size == 0:
            ep.parent.mkdir(parents=True, exist_ok=True)
            ep.write_text(json.dumps(build_early_partial(intake), ensure_ascii=False, indent=2), encoding="utf-8")

    return 0 if intake["parse_status"] != "failed" else 2


if __name__ == "__main__":
    raise SystemExit(main())
