#!/usr/bin/env python3
"""Stage 1: Case bootstrap, input discovery, and initial Harbor contract checkpoint.

Inspects /input/case.json, task.md, and source files (PDF, JATS XML, material.json,
DOCX, Markdown, HTML, LaTeX, TXT, or inline passages inside case.json), detects
translation direction, scope constraints, custom output filenames, and user-provided
glossaries, probes available PDF/OCR backends, initializes /app/work/, and writes an
early honest partial /app/output/result.json preserving all original output_contract
fields and case_id.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from common import (
    ensure_dir,
    extract_custom_output_requests,
    preserve_output_contract,
    probe_environment,
    read_json,
    read_text,
    sha256_file,
    utc_now_iso,
    write_json,
)

SOURCE_EXTENSIONS = {".pdf", ".xml", ".nxml", ".md", ".markdown", ".txt", ".html", ".htm", ".docx", ".tex"}
GLOSSARY_EXTENSIONS = {".json", ".csv", ".tsv", ".md", ".txt", ".yaml", ".yml"}
GLOSSARY_NAME_HINTS = ("glossary", "terminology", "terms", "vocab", "dict", "术语", "词表")
SKIP_JSON_NAMES = {
    "case.json", "manifest.json", "result.json", "schema.json",
    "config.json", "metadata.json", "audit_report.json", "chunk_plan.json",
}
MATERIAL_JSON_KEYS = {
    "title", "abstract", "sections", "paragraphs", "text", "content", "body",
    "full_text", "markdown", "pages", "blocks", "units", "chunks", "segments",
    "documents", "materials", "articles", "papers", "passages", "excerpts",
}


def _looks_like_material_json(path: Path) -> bool:
    """Return True if a .json file holds structured article/material text rather than metadata."""
    lname = path.name.lower()
    if lname in SKIP_JSON_NAMES:
        return False
    if any(h in lname for h in GLOSSARY_NAME_HINTS):
        return False
    try:
        data = read_json(path)
    except Exception:
        return False
    if isinstance(data, dict):
        keys_low = {str(k).lower() for k in data.keys()}
        if keys_low & MATERIAL_JSON_KEYS:
            # Verify there is substantive text content
            serialized = json.dumps(data, ensure_ascii=False)
            return len(serialized) >= 40
    elif isinstance(data, list) and data:
        first = data[0]
        if isinstance(first, str) and len(first.strip()) >= 15:
            return True
        if isinstance(first, dict):
            fk = {str(k).lower() for k in first.keys()}
            if fk & {"text", "content", "paragraph", "source_text", "body", "abstract", "paragraphs", "sections"}:
                return True
    return False


def _extract_paths_from_case_obj(obj: Any, base_dir: Path) -> List[Path]:
    """Recursively look for file path strings in case.json."""
    found: List[Path] = []
    allowed_exts = SOURCE_EXTENSIONS | GLOSSARY_EXTENSIONS | {".json"}
    if isinstance(obj, str):
        s = obj.strip()
        if len(s) <= 300 and "\n" not in s and any(s.lower().endswith(ext) for ext in allowed_exts):
            p = Path(s)
            candidates = [p] if p.is_absolute() else [base_dir / p, base_dir / p.name]
            for c in candidates:
                if c.is_file():
                    found.append(c.resolve())
                    break
    elif isinstance(obj, list):
        for item in obj:
            found.extend(_extract_paths_from_case_obj(item, base_dir))
    elif isinstance(obj, dict):
        for k, v in obj.items():
            if k in ("output_contract", "expected_output", "schema", "output_files", "expected_files", "deliverable_files"):
                continue
            found.extend(_extract_paths_from_case_obj(v, base_dir))
    return found


def _extract_inline_case_source(case_data: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Extract substantive inline literature text/paragraphs embedded directly inside case.json."""
    if not isinstance(case_data, dict):
        return None

    inline_doc: Dict[str, Any] = {}
    has_substantive = False

    # Direct nested article/document dict
    for key in ("document", "article", "paper", "material", "primary_material"):
        val = case_data.get(key)
        if isinstance(val, dict):
            if any(k in val for k in ("title", "abstract", "sections", "paragraphs", "text", "content", "body", "pages", "blocks")):
                return val
        elif isinstance(val, str) and len(val.strip()) >= 60 and not val.strip().endswith((".pdf", ".md", ".json", ".xml", ".docx", ".txt")):
            inline_doc["text"] = val.strip()
            has_substantive = True

    if isinstance(case_data.get("title"), str) and case_data["title"].strip():
        inline_doc["title"] = case_data["title"].strip()

    if isinstance(case_data.get("abstract"), str) and len(case_data["abstract"].strip()) >= 30:
        inline_doc["abstract"] = case_data["abstract"].strip()
        has_substantive = True

    for list_key in ("sections", "paragraphs", "blocks", "passages", "excerpts", "pages", "units"):
        val = case_data.get(list_key)
        if isinstance(val, list) and val:
            # Ensure elements are actual text or structured dicts (not just filenames)
            if isinstance(val[0], dict) or (isinstance(val[0], str) and len(val[0].strip()) >= 25):
                inline_doc[list_key] = val
                has_substantive = True

    if isinstance(case_data.get("materials"), list) and case_data["materials"]:
        mat_dicts = [m for m in case_data["materials"] if isinstance(m, dict) and any(k in m for k in ("text", "content", "paragraphs", "sections", "abstract", "body"))]
        if mat_dicts:
            inline_doc["materials"] = mat_dicts
            has_substantive = True

    for txt_key in ("source_text", "passage", "input_text", "content", "body", "full_text", "text"):
        val = case_data.get(txt_key)
        if isinstance(val, str) and len(val.strip()) >= 40:
            inline_doc["text"] = val.strip()
            has_substantive = True
            break

    return inline_doc if has_substantive else None


def discover_inputs(
    input_dir: Path,
    case_data: Dict[str, Any],
    explicit_sources: Optional[List[str]] = None,
    explicit_glossaries: Optional[List[str]] = None,
) -> Tuple[List[Path], List[Path]]:
    """Discover source literature files and optional glossary files in priority order."""
    explicit_list: List[Path] = []
    case_ref_list: List[Path] = []
    scanned_list: List[Path] = []
    glossaries: List[Path] = []
    seen: set[Path] = set()

    def _add(target: List[Path], p: Path) -> None:
        rp = p.resolve()
        if rp not in seen and rp.is_file():
            seen.add(rp)
            target.append(rp)

    if explicit_sources:
        for s in explicit_sources:
            p = Path(s)
            if not p.is_file():
                p = input_dir / s
            if p.is_file():
                _add(explicit_list, p)

    if explicit_glossaries:
        for g in explicit_glossaries:
            p = Path(g)
            if not p.is_file():
                p = input_dir / g
            if p.is_file():
                _add(glossaries, p)

    # Check paths mentioned in case.json (preserve declared priority)
    for p in _extract_paths_from_case_obj(case_data, input_dir):
        lname = p.name.lower()
        if lname in ("case.json", "task.md", "task.txt"):
            continue
        if any(h in lname for h in GLOSSARY_NAME_HINTS):
            _add(glossaries, p)
        elif p.suffix.lower() in SOURCE_EXTENSIONS:
            _add(case_ref_list, p)
        elif p.suffix.lower() == ".json" and _looks_like_material_json(p):
            _add(case_ref_list, p)

    # Scan input_dir up to depth 3
    if input_dir.is_dir():
        for p in sorted(input_dir.rglob("*")):
            if not p.is_file():
                continue
            try:
                rel_parts = p.relative_to(input_dir).parts
            except ValueError:
                continue
            if len(rel_parts) > 3:
                continue
            if any(part.startswith(".") or part == "__pycache__" for part in rel_parts):
                continue
            lname = p.name.lower()
            if lname in ("case.json", "task.md", "task.txt", "readme.md"):
                continue
            if any(h in lname for h in GLOSSARY_NAME_HINTS) and p.suffix.lower() in GLOSSARY_EXTENSIONS:
                _add(glossaries, p)
            elif p.suffix.lower() in SOURCE_EXTENSIONS:
                _add(scanned_list, p)
            elif p.suffix.lower() == ".json" and _looks_like_material_json(p):
                _add(scanned_list, p)

    # Sort only auto-scanned extras by format richness; preserve explicit & case.json priority!
    if len(scanned_list) > 1:
        order = {
            ".pdf": 0, ".xml": 1, ".nxml": 1, ".docx": 2,
            ".md": 3, ".markdown": 3, ".html": 4, ".htm": 4,
            ".tex": 5, ".json": 6, ".txt": 7,
        }
        scanned_list.sort(key=lambda p: (
            order.get(p.suffix.lower(), 9),
            0 if "primary" in p.name.lower() or "material" in p.name.lower() else 1,
            p.name.lower(),
        ))

    sources = explicit_list + case_ref_list + scanned_list
    return sources, glossaries


def detect_target_language(
    case_data: Dict[str, Any],
    task_text: str,
    override: Optional[str] = None,
) -> Tuple[str, str]:
    """Detect target language ('zh', 'en', or 'auto') and rationale."""
    if override and override.lower() != "auto":
        return override.lower(), f"cli_override:{override}"

    for key in ("target_language", "target_lang", "lang", "translation_target"):
        val = case_data.get(key)
        if isinstance(val, str) and val.strip():
            low = val.strip().lower()
            if any(k in low for k in ("zh", "cn", "chinese", "中文", "汉语")):
                return "zh", f"case_json:{key}={val}"
            if any(k in low for k in ("en", "english", "英文", "英语")):
                return "en", f"case_json:{key}={val}"

    combined = json.dumps(case_data, ensure_ascii=False) + "\n" + task_text
    zh_cues = [
        r"翻译(?:成|为)中文", r"译(?:成|为)中文", r"英译中", r"中英双语", r"英汉",
        r"translate\s+(?:this|the|into|to)\s+chinese", r"en\s*->\s*zh", r"target[:\s]+zh",
    ]
    en_cues = [
        r"翻译(?:成|为)英文", r"译(?:成|为)英文", r"中译英", r"汉译英",
        r"translate\s+(?:this|the|into|to)\s+english", r"zh\s*->\s*en", r"target[:\s]+en",
    ]
    for pat in zh_cues:
        if re.search(pat, combined, re.I):
            return "zh", f"task_cue:{pat}"
    for pat in en_cues:
        if re.search(pat, combined, re.I):
            return "en", f"task_cue:{pat}"

    return "auto", "default_auto_by_source_language"


def detect_scope_constraints(case_data: Dict[str, Any], task_text: str) -> Dict[str, Any]:
    """Parse optional page/section/paragraph range constraints from case.json and task.md."""
    scope: Dict[str, Any] = {
        "mode": "full",
        "pages": None,
        "sections": [],
        "paragraph_range": None,
        "notes": [],
    }

    if isinstance(case_data.get("pages"), (list, str)):
        scope["pages"] = case_data["pages"]
        scope["mode"] = "range"
    if isinstance(case_data.get("sections"), list) and case_data["sections"]:
        scope["sections"] = [str(s) for s in case_data["sections"]]
        scope["mode"] = "range"
    if isinstance(case_data.get("scope"), dict):
        for k, v in case_data["scope"].items():
            scope[k] = v
        if any(scope.get(k) for k in ("pages", "sections", "paragraph_range")):
            scope["mode"] = "range"

    m_pages = re.search(r"(?:pages?|第)\s*(\d+)\s*[-–—~至到]\s*(\d+)\s*(?:页)?", task_text, re.I)
    if m_pages and not scope["pages"]:
        scope["notes"].append(f"detected_page_hint:{m_pages.group(1)}-{m_pages.group(2)}")

    m_paras = re.search(r"(?:paragraphs?|第)\s*(\d+)\s*[-–—~至到]\s*(\d+)\s*(?:段)?", task_text, re.I)
    if m_paras and not scope["paragraph_range"]:
        scope["notes"].append(f"detected_paragraph_hint:{m_paras.group(1)}-{m_paras.group(2)}")

    return scope


def extract_inline_glossary_from_case(case_data: Dict[str, Any], task_text: str) -> List[Dict[str, Any]]:
    """Extract any glossary terms embedded directly inside case.json or task.md."""
    entries: List[Dict[str, Any]] = []

    for key in ("glossary", "terminology", "terms", "locked_terms"):
        raw = case_data.get(key)
        if isinstance(raw, dict):
            for src, tgt in raw.items():
                if isinstance(tgt, str):
                    entries.append({"source_term": str(src).strip(), "target_term": tgt.strip(), "origin": f"case_json:{key}"})
                elif isinstance(tgt, dict):
                    entries.append({
                        "source_term": str(tgt.get("source_term") or src).strip(),
                        "target_term": str(tgt.get("target_term") or tgt.get("translation") or "").strip(),
                        "aliases": tgt.get("aliases", []),
                        "notes": tgt.get("notes", ""),
                        "origin": f"case_json:{key}",
                    })
        elif isinstance(raw, list):
            for item in raw:
                if isinstance(item, dict):
                    src = str(item.get("source_term") or item.get("source") or item.get("term") or item.get("en") or "").strip()
                    tgt = str(item.get("target_term") or item.get("target") or item.get("translation") or item.get("zh") or "").strip()
                    if src:
                        entries.append({
                            "source_term": src,
                            "target_term": tgt,
                            "aliases": item.get("aliases", []),
                            "notes": item.get("notes", ""),
                            "origin": f"case_json:{key}",
                        })

    sec_match = re.search(r"(?:^|\n)#+\s*.*(?:glossary|terminology|术语表|指定译名).*\n([\s\S]*?)(?=\n#+\s|\Z)", task_text, re.I)
    if sec_match:
        block = sec_match.group(1)
        for line in block.splitlines():
            line_s = line.strip()
            if line_s.startswith("|") and line_s.endswith("|"):
                cells = [c.strip() for c in line_s.strip("|").split("|")]
                if len(cells) >= 2 and not re.match(r"^[:\-\s]+$", cells[0]):
                    if cells[0].lower() in ("source", "source_term", "term", "英文", "原文", "术语"):
                        continue
                    src, tgt = cells[0], cells[1]
                    if src and tgt:
                        entries.append({
                            "source_term": src,
                            "target_term": tgt,
                            "origin": "task_md_table",
                        })
            else:
                m_kv = re.match(r"^[\-\*•]\s*`?([^`=:：->→]+?)`?\s*(?:->|→|=>|=|:|：)\s*`?([^`\n]+?)`?\s*$", line_s)
                if m_kv:
                    src, tgt = m_kv.group(1).strip(), m_kv.group(2).strip()
                    if src and tgt and len(src) <= 100:
                        entries.append({
                            "source_term": src,
                            "target_term": tgt,
                            "origin": "task_md_list",
                        })

    return entries


def bootstrap_case(
    input_dir: Path,
    work_dir: Path,
    output_dir: Path,
    explicit_sources: Optional[List[str]] = None,
    explicit_glossaries: Optional[List[str]] = None,
    target_lang_override: Optional[str] = None,
) -> Dict[str, Any]:
    ensure_dir(work_dir)
    for sub in ("extracted", "glossary", "chunks", "translations", "audit"):
        ensure_dir(work_dir / sub)
    ensure_dir(output_dir)

    case_path = input_dir / "case.json"
    case_data: Dict[str, Any] = {}
    case_json_parse_error: Optional[str] = None
    if case_path.is_file():
        try:
            case_data = read_json(case_path)
            if not isinstance(case_data, dict):
                case_data = {"raw_case": case_data}
        except Exception as exc:
            case_json_parse_error = str(exc)
            case_data = {"case_json_parse_error": case_json_parse_error}

    task_path = input_dir / "task.md"
    if not task_path.is_file():
        alt = input_dir / "task.txt"
        task_path = alt if alt.is_file() else task_path
    task_text = read_text(task_path) if task_path.is_file() else str(case_data.get("task", "") or "")

    sources, glossaries = discover_inputs(
        input_dir, case_data, explicit_sources=explicit_sources, explicit_glossaries=explicit_glossaries
    )

    inline_materialized: Optional[Path] = None
    if not sources:
        inline_doc = _extract_inline_case_source(case_data)
        if inline_doc:
            inline_materialized = work_dir / "extracted" / "inline_case_source.json"
            write_json(inline_materialized, inline_doc)
            sources = [inline_materialized.resolve()]

    target_lang, target_lang_reason = detect_target_language(case_data, task_text, override=target_lang_override)
    scope = detect_scope_constraints(case_data, task_text)
    inline_glossary = extract_inline_glossary_from_case(case_data, task_text)
    requested_output_files = extract_custom_output_requests(case_data, task_text)
    env = probe_environment()

    source_records: List[Dict[str, Any]] = []
    for p in sources:
        rec: Dict[str, Any] = {
            "path": str(p),
            "name": p.name,
            "suffix": p.suffix.lower(),
            "size_bytes": p.stat().st_size,
            "sha256": sha256_file(p),
        }
        if inline_materialized and p.resolve() == inline_materialized.resolve():
            rec["origin"] = "inline_case_json"
            rec["source_case_json"] = str(case_path) if case_path.is_file() else None
        source_records.append(rec)

    glossary_records: List[Dict[str, Any]] = []
    for p in glossaries:
        glossary_records.append({
            "path": str(p),
            "name": p.name,
            "suffix": p.suffix.lower(),
            "size_bytes": p.stat().st_size,
            "sha256": sha256_file(p),
        })

    warnings: List[str] = []
    missing_information: List[Dict[str, str]] = []
    if case_json_parse_error:
        warnings.append(f"Failed to parse {case_path.name}: {case_json_parse_error}")
        missing_information.append({
            "field": "case.json",
            "reason_code": "malformed_case_json",
            "detail": f"Malformed case.json could not be parsed: {case_json_parse_error}",
        })
    if not source_records:
        warnings.append("No source literature files or inline passages discovered in input_dir; specify --source explicitly or inspect /input.")
        missing_information.append({
            "field": "sources",
            "reason_code": "missing_source_input",
            "detail": "No source literature files or inline passages discovered in input_dir.",
        })
    if any(r["suffix"] == ".pdf" for r in source_records) and not env["pdf_backends"]:
        warnings.append("PDF input detected but no PDF extraction backend is installed.")
        missing_information.append({
            "field": "pdf_extraction",
            "reason_code": "missing_pdf_backend",
            "detail": "PDF input detected but no PDF extraction backend is installed.",
        })

    case_id = str(case_data.get("case_id") or input_dir.name or "unknown_case")

    manifest: Dict[str, Any] = {
        "schema_version": "2.0",
        "created_at": utc_now_iso(),
        "case_id": case_id,
        "input_dir": str(input_dir),
        "work_dir": str(work_dir),
        "output_dir": str(output_dir),
        "case_json_path": str(case_path) if case_path.is_file() else None,
        "case_json_parse_error": case_json_parse_error,
        "task_md_path": str(task_path) if task_path.is_file() else None,
        "task_excerpt": task_text[:1500],
        "target_lang": target_lang,
        "target_lang_reason": target_lang_reason,
        "scope": scope,
        "sources": source_records,
        "glossary_files": glossary_records,
        "inline_glossary": inline_glossary,
        "requested_output_files": requested_output_files,
        "output_contract_keys": list(case_data["output_contract"].keys()) if isinstance(case_data.get("output_contract"), dict) else [],
        "environment": env,
        "warnings": warnings,
    }
    write_json(work_dir / "manifest.json", manifest)

    # Save an early honest partial/blocked /app/output/result.json checkpoint preserving all output_contract fields + case_id
    initial_uncertainty = [
        {"type": "bootstrap_warning", "detail": w, "unit_id": None, "page": None}
        for w in warnings
    ]
    is_blocked = bool(case_json_parse_error) or not source_records
    if case_json_parse_error and not source_records:
        status_reason = (
            f"Malformed case.json ({case_json_parse_error}) and no source literature files or inline passages found in input directory."
        )
    elif case_json_parse_error:
        status_reason = f"Malformed case.json could not be parsed: {case_json_parse_error}"
    elif not source_records:
        status_reason = "No source literature files or inline passages found in input directory."
    else:
        status_reason = "Case bootstrapped; extraction, glossary locking, translation, and audit pending."

    initial_payload = {
        "case_id": case_id,
        "status": "blocked" if is_blocked else "partial",
        "parse_status": "failed" if is_blocked else "partial",
        "case_status": "blocked" if is_blocked else "partial",
        "status_reason": status_reason,
        "summary": "Initial bootstrap checkpoint written before document segmentation and translation.",
        "translation_direction": f"auto->{target_lang}",
        "scope": scope,
        "sources": source_records,
        "uncertainty": initial_uncertainty,
        "missing_information": missing_information,
        "change_records": [],
        "deliverables": {
            "manifest": str(work_dir / "manifest.json"),
        },
        "updated_at": utc_now_iso(),
    }
    result_checkpoint = preserve_output_contract(case_data, initial_payload)
    write_json(output_dir / "result.json", result_checkpoint)
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description="Bootstrap a literature-translation Harbor case.")
    parser.add_argument("--input-dir", type=Path, default=Path("/input"), help="Case input directory (default: /input)")
    parser.add_argument("--work-dir", type=Path, default=Path("/app/work"), help="Working directory (default: /app/work)")
    parser.add_argument("--output-dir", type=Path, default=Path("/app/output"), help="Output directory (default: /app/output)")
    parser.add_argument("--source", action="append", default=None, help="Explicit source file path(s)")
    parser.add_argument("--glossary", action="append", default=None, help="Explicit glossary file path(s)")
    parser.add_argument("--target-lang", default=None, help="Override target language (zh, en, auto)")
    args = parser.parse_args()

    manifest = bootstrap_case(
        input_dir=args.input_dir,
        work_dir=args.work_dir,
        output_dir=args.output_dir,
        explicit_sources=args.source,
        explicit_glossaries=args.glossary,
        target_lang_override=args.target_lang,
    )
    print(json.dumps({
        "case_id": manifest["case_id"],
        "sources_found": [s["name"] for s in manifest["sources"]],
        "glossary_files": [g["name"] for g in manifest["glossary_files"]],
        "inline_glossary_count": len(manifest["inline_glossary"]),
        "requested_output_files": manifest["requested_output_files"],
        "target_lang": manifest["target_lang"],
        "pdf_backends": manifest["environment"]["pdf_backends"],
        "ocr_available": manifest["environment"]["ocr_available"],
        "manifest_path": str(args.work_dir / "manifest.json"),
        "warnings": manifest["warnings"],
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
