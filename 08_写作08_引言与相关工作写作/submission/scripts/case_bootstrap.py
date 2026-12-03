#!/usr/bin/env python3
"""Stage 1 bootstrap: inspect case.json, task.md, own manuscript materials, and literature sources."""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse
import csv
import io
import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

from common import (
    BIBLIOGRAPHIC_TYPES,
    INLINE_LIT_KEYS,
    INLINE_OWN_KEYS,
    LIT_ROLE_HINTS,
    SUPPORTED_CITATION_STYLES,
    compact_result_payload,
    detect_language,
    extract_document_text_and_tables,
    extract_inline_literature_entries,
    extract_inline_own_materials,
    has_cjk,
    is_explicit_own_role,
    is_file_path_ref,
    preserve_output_contract,
    probe_environment,
    read_json,
    read_text,
    sha256_file,
    sha256_text,
    utc_now_iso,
    write_json_atomic,
)

LIT_FOLDER_NAMES: Set[str] = {
    "papers", "literature", "related_papers", "related_work_papers",
    "refs", "references", "bib", "bibliography", "prior_work", "文献", "参考文献",
}
LIT_FILENAME_HINTS: Tuple[str, ...] = (
    "ref", "refs", "reference", "references", "bib", "library", "literature",
    "related_papers", "prior_work", "paper_notes", "lit_review_notes", "文献",
)
DRAFT_FILENAME_HINTS: Tuple[str, ...] = (
    "draft_intro", "existing_intro", "rough_draft", "intro_draft",
    "related_work_draft", "original_draft", "初稿", "待改稿",
)


def _sniff_text_role(path: Path) -> Tuple[str, str, str]:
    """Return (category, subrole, format_hint) for a .txt/.md/.tex/.xml file."""
    txt = read_text(path)
    sample = txt[:5000]
    lines = [ln.strip() for ln in sample.splitlines() if ln.strip()]
    if not lines:
        return ("other", "empty", "empty")

    # BibTeX content inside .txt
    if re.search(r"@\s*(?:article|inproceedings|book|misc|phdthesis|techreport|incollection|unpublished)\s*\{", sample, re.I):
        # Make sure it's primarily BibTeX rather than a prose file mentioning @article once
        if len(re.findall(r"@\s*[A-Za-z]+\s*\{", sample)) >= 1 and "=" in sample:
            return ("literature_sources", "bibliography_file", "bibtex")

    # RIS
    if sum(1 for ln in lines[:35] if re.match(r"^[A-Z0-9]{2}\s{2}-\s", ln)) >= 3:
        return ("literature_sources", "bibliography_file", "ris")

    # ENW
    if sum(1 for ln in lines[:35] if re.match(r"^%[0A-Z!@]\s", ln)) >= 3:
        return ("literature_sources", "bibliography_file", "enw")

    # CNKI E-Study
    if sum(1 for ln in lines[:35] if re.match(r"^(?:SrcDatabase|Title-题名|Author-作者|Source-文献来源|PubTime-发表时间|Summary-摘要)", ln)) >= 2:
        return ("literature_sources", "bibliography_file", "cnki_estudy")

    # CNKI Refworks
    if sum(1 for ln in lines[:35] if re.match(r"^(?:RT|SR|A1|T1|JF|YR|VO|IS|OP|DO|AB)\s+", ln)) >= 3:
        return ("literature_sources", "bibliography_file", "cnki_refworks")

    # Standalone formatted reference list
    ref_lines = sum(
        1 for ln in lines[:40]
        if re.match(r"^(?:\[\d+\]|\d+\.)\s+", ln) and re.search(r"\b(?:19|20)\d{2}\b", ln)
    )
    has_prose_headings = any(
        re.match(r"^(?:#{1,3}\s+|\\section\{|(?:Abstract|Introduction|Method|Methods|Experiments|Results|摘要|引言|方法|实验|结果)\b)", ln, re.I)
        for ln in lines[:25]
    )
    if len(lines) >= 2 and ref_lines / min(len(lines), 40) >= 0.55 and not has_prose_headings:
        return ("literature_sources", "bibliography_file", "formatted_list")

    # Check if filename or folder suggests literature notes vs own manuscript
    stem_l = path.stem.lower()
    parent_names = {p.name.lower() for p in path.parents}
    if parent_names & LIT_FOLDER_NAMES or any(stem_l == h or stem_l.startswith(h + "_") or stem_l.endswith("_" + h) for h in LIT_FILENAME_HINTS):
        return ("literature_sources", "related_paper_or_note", "markdown_or_text_note")

    if any(h in stem_l for h in DRAFT_FILENAME_HINTS):
        return ("own_manuscript_materials", "existing_draft", path.suffix.lstrip(".").lower() or "txt")

    # Check if text contains existing Introduction / Related Work draft AND/OR own Methods & Experiments
    has_intro_sec = bool(re.search(r"(?:^#{1,3}\s*(?:\d+\.?\s*)?(?:Introduction|Related Work|引言|相关工作)|\\section\*?\{(?:Introduction|Related Work|引言|相关工作)\})", sample, re.I | re.M))
    has_method_exp_sec = bool(re.search(r"(?:^#{1,3}\s*(?:\d+\.?\s*)?(?:Method|Methodology|Proposed|Approach|Experiment|Results|Ablation|方法|本文方法|实验|结果)|\\section\*?\{(?:Method|Methodology|Experiments|Results|方法|实验)\})", txt, re.I | re.M))

    if has_intro_sec and not has_method_exp_sec:
        return ("own_manuscript_materials", "existing_draft", path.suffix.lstrip(".").lower() or "txt")

    return ("own_manuscript_materials", "own_facts_source", path.suffix.lstrip(".").lower() or "txt")


def _sniff_json_role(path: Path) -> Tuple[str, str, str]:
    try:
        data = read_json(path)
    except Exception:
        return ("other", "invalid_json", "invalid_json")

    candidates: List[Dict[str, Any]] = []
    if isinstance(data, list):
        candidates = [x for x in data if isinstance(x, dict)]
    elif isinstance(data, dict):
        for k in ("works", "papers", "references", "items", "entries", "records", "literature"):
            if isinstance(data.get(k), list) and data[k] and isinstance(data[k][0], dict):
                candidates = data[k]
                break
    if candidates:
        bib_keys = {"title", "author", "authors", "doi", "DOI", "venue", "journal", "container-title", "year", "issued", "citekey", "work_id"}
        if any(len(set(it.keys()) & bib_keys) >= 2 for it in candidates[:5]):
            return ("literature_sources", "bibliography_file", "json_literature")

    return ("own_manuscript_materials", "own_facts_source", "json_own_facts")


def _sniff_csv_role(path: Path) -> Tuple[str, str, str]:
    raw = read_text(path)
    delim = "\t" if path.suffix.lower() == ".tsv" else ","
    try:
        reader = csv.reader(io.StringIO(raw), delimiter=delim)
        header = next(reader, [])
    except Exception:
        header = []
    hset = {c.strip().lower() for c in header if c.strip()}
    lit_cols = {"title", "author", "authors", "doi", "venue", "journal", "citekey", "abstract", "题名", "作者", "期刊"}
    if "title" in hset and len(hset & lit_cols) >= 2:
        return ("literature_sources", "bibliography_file", "csv_literature")
    if "题名" in hset and len(hset & lit_cols) >= 2:
        return ("literature_sources", "bibliography_file", "csv_literature")
    return ("own_manuscript_materials", "experiment_table", "csv_table")


def classify_input_file(path: Path, explicit_map: Dict[str, str], input_dir: Path) -> Tuple[str, str, str]:
    rel_posix = path.relative_to(input_dir).as_posix()
    for key_cand in (rel_posix, path.name):
        if key_cand in explicit_map:
            role = explicit_map[key_cand]
            ext = path.suffix.lower()
            if role == "literature_sources":
                if ext == ".bib":
                    return ("literature_sources", "bibliography_file", "bibtex")
                if ext == ".ris":
                    return ("literature_sources", "bibliography_file", "ris")
                if ext == ".enw":
                    return ("literature_sources", "bibliography_file", "enw")
                if ext == ".json":
                    return ("literature_sources", "bibliography_file", "json_literature")
                if ext in (".csv", ".tsv"):
                    return ("literature_sources", "bibliography_file", "csv_literature")
                cat, sub, fmt = _sniff_text_role(path) if ext in (".txt", ".md") else ("literature_sources", "related_paper_or_note", ext.lstrip("."))
                return ("literature_sources", sub if cat == "literature_sources" else "related_paper_or_note", fmt)
            if role == "existing_draft":
                return ("own_manuscript_materials", "existing_draft", ext.lstrip(".") or "txt")
            return ("own_manuscript_materials", "own_facts_source", ext.lstrip(".") or "txt")

    ext = path.suffix.lower()
    if ext == ".bib":
        return ("literature_sources", "bibliography_file", "bibtex")
    if ext == ".ris":
        return ("literature_sources", "bibliography_file", "ris")
    if ext in (".enw", ".nbib"):
        return ("literature_sources", "bibliography_file", "enw")
    if ext == ".json":
        return _sniff_json_role(path)
    if ext in (".csv", ".tsv"):
        return _sniff_csv_role(path)
    if ext in (".pdf", ".docx"):
        parent_names = {p.name.lower() for p in path.parents}
        stem_l = path.stem.lower()
        if parent_names & LIT_FOLDER_NAMES or any(stem_l.startswith(p) for p in ("paper_", "ref_", "related_", "lit_")):
            return ("literature_sources", "related_paper_or_note", ext.lstrip("."))
        if any(h in stem_l for h in DRAFT_FILENAME_HINTS):
            return ("own_manuscript_materials", "existing_draft", ext.lstrip("."))
        return ("own_manuscript_materials", "own_facts_source", ext.lstrip("."))
    if ext in (".md", ".markdown", ".tex", ".txt", ".xml"):
        return _sniff_text_role(path)

    return ("other", "other", ext.lstrip(".") or "unknown")


def build_explicit_role_map(
    case_data: Dict[str, Any],
    input_dir: Optional[Path] = None,
) -> Dict[str, str]:
    mapping: Dict[str, str] = {}
    own_keys = ("own_materials", "own_files", "manuscript_files", "method_files", "experiment_files")
    lit_keys = (
        "literature_files", "bibliography_files", "reference_files",
        "related_papers", "library_files", "references", "literature_sources", "bibliography",
    )
    draft_keys = ("draft_files", "existing_draft", "draft_path")

    def _looks_like_path_token(val: Any) -> bool:
        if not isinstance(val, str):
            return False
        s = val.strip()
        if not s or "\n" in s or "\r" in s or len(s) > 260:
            return False
        if input_dir is not None:
            return is_file_path_ref(s, input_dir)
        return is_file_path_ref(s, None) or (" " not in s)

    for k in own_keys:
        val = case_data.get(k)
        if isinstance(val, list):
            for x in val:
                if _looks_like_path_token(x):
                    mapping[x.strip()] = "own_manuscript_materials"
        elif _looks_like_path_token(val):
            mapping[val.strip()] = "own_manuscript_materials"

    for k in lit_keys:
        val = case_data.get(k)
        if isinstance(val, list):
            for x in val:
                if _looks_like_path_token(x):
                    mapping[x.strip()] = "literature_sources"
        elif _looks_like_path_token(val):
            mapping[val.strip()] = "literature_sources"

    for k in draft_keys:
        val = case_data.get(k)
        if isinstance(val, list):
            for x in val:
                if _looks_like_path_token(x):
                    mapping[x.strip()] = "existing_draft"
        elif _looks_like_path_token(val):
            mapping[val.strip()] = "existing_draft"

    mats = case_data.get("materials")
    if isinstance(mats, list):
        for item in mats:
            if isinstance(item, dict) and item.get("path"):
                p = str(item["path"])
                explicit_role = str(item.get("role") or "").strip().lower()
                item_type = str(item.get("type") or "").strip().lower()
                if "draft" in explicit_role:
                    mapping[p] = "existing_draft"
                elif is_explicit_own_role(explicit_role):
                    mapping[p] = "own_manuscript_materials"
                elif any(w in explicit_role for w in LIT_ROLE_HINTS):
                    mapping[p] = "literature_sources"
                elif "draft" in item_type:
                    mapping[p] = "existing_draft"
                elif is_explicit_own_role(item_type):
                    mapping[p] = "own_manuscript_materials"
                elif any(w in item_type for w in LIT_ROLE_HINTS) or item_type in BIBLIOGRAPHIC_TYPES:
                    mapping[p] = "literature_sources"
                elif explicit_role or item_type:
                    mapping[p] = "own_manuscript_materials"
    return mapping


def infer_writing_configuration(
    case_data: Dict[str, Any],
    task_text: str,
    own_sample_text: str,
    own_files: List[Dict[str, Any]],
    inline_own_meta: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    # Exclude inline material/reference payloads from metadata keyword sniffing so
    # embedded venue names (e.g. "IEEE"/"Nature") or notes do not pollute config inference.
    meta_case_data = {
        k: v for k, v in case_data.items()
        if k not in INLINE_OWN_KEYS and k not in INLINE_LIT_KEYS
    }
    combined = "\n".join([json.dumps(meta_case_data, ensure_ascii=False), task_text or ""])
    combined_l = combined.lower()

    # 1. Language detection
    explicit_lang = str(case_data.get("language") or case_data.get("target_language") or "").strip().lower()
    if explicit_lang in ("zh", "cn", "zh-cn", "chinese", "中文"):
        language = "zh"
    elif explicit_lang in ("en", "en-us", "english", "英文"):
        language = "en"
    elif explicit_lang in ("bilingual", "zh+en", "双语", "中英双语"):
        language = "bilingual"
    elif re.search(r"(?:中英双语|双语输出|bilingual\s+version|both\s+english\s+and\s+chinese)", combined_l):
        language = "bilingual"
    elif re.search(r"(?:用英文撰写|英文引言|write\s+in\s+english|english\s+manuscript)", combined_l):
        language = "en"
    elif re.search(r"(?:用中文撰写|中文引言|中文论文|write\s+in\s+chinese)", combined_l):
        language = "zh"
    else:
        language = detect_language((task_text or "") + "\n" + own_sample_text[:3000], default="en")

    # 2. Task mode detection
    explicit_mode = str(case_data.get("task_mode") or case_data.get("mode") or "").strip().lower()
    has_existing_draft = (
        any(f.get("subrole") == "existing_draft" for f in own_files)
        or any(m.get("subrole") == "existing_draft" for m in (inline_own_meta or []))
    )
    if explicit_mode in ("draft_both", "intro_only", "related_work_only", "revise_and_verify"):
        task_mode = explicit_mode
    elif re.search(r"(?:仅写相关工作|只写相关工作|only\s+(?:the\s+)?related\s+work|related\s+work\s+section\s+only)", combined_l):
        task_mode = "related_work_only"
    elif re.search(r"(?:仅写引言|只写引言(?:不含相关工作)?|introduction\s+only\s*\(?without\s+related\s+work)", combined_l):
        task_mode = "intro_only"
    elif has_existing_draft or re.search(r"(?:改写现有|修改初稿|校对并重构|revise\s+the\s+existing|polish\s+and\s+verify\s+the\s+draft)", combined_l):
        task_mode = "revise_and_verify"
    else:
        task_mode = "draft_both"

    # 3. Section layout (separate 1. Introduction + 2. Related Work vs Nature-style integrated Introduction)
    explicit_layout = str(case_data.get("section_layout") or "").strip().lower()
    if explicit_layout in ("separate_sections", "integrated_intro"):
        section_layout = explicit_layout
    elif re.search(r"(?:nature|science|cell|lancet|integrated\s+introduction|合并在引言中|不单列相关工作)", combined_l) and task_mode != "related_work_only":
        section_layout = "integrated_intro"
    else:
        section_layout = "separate_sections"

    # 4. Output format detection
    explicit_fmt = str(case_data.get("output_format") or case_data.get("format") or "").strip().lower().lstrip(".")
    has_tex_own = any(f["path"].lower().endswith(".tex") for f in own_files)
    if explicit_fmt in ("md", "markdown"):
        output_format = "md"
    elif explicit_fmt in ("tex", "latex"):
        output_format = "tex"
    elif explicit_fmt in ("docx", "word"):
        output_format = "docx"
    elif explicit_fmt in ("txt", "text"):
        output_format = "txt"
    elif re.search(r"(?:\.docx\b|word\s*文档|word\s*格式|editable\s+docx)", combined_l):
        output_format = "docx"
    elif re.search(r"(?:\.tex\b|latex\s*格式|latex\s+manuscript|output\s+in\s+latex)", combined_l) or (has_tex_own and "markdown" not in combined_l):
        output_format = "tex"
    else:
        output_format = "md"

    # 5. Citation style detection (with explicit vs fallback flag!)
    explicit_style = str(
        case_data.get("citation_style")
        or case_data.get("target_style")
        or case_data.get("reference_style")
        or ""
    ).strip().lower()
    citation_style_explicit = True
    if explicit_style in SUPPORTED_CITATION_STYLES:
        citation_style = explicit_style
    elif "gb/t 7714" in combined_l or "gbt7714" in combined_l or "gbt 7714" in combined_l or "国标" in combined:
        if "著者" in combined or "出版年" in combined or "author-year" in combined_l:
            citation_style = "gbt7714_author_year"
        else:
            citation_style = "gbt7714_numeric"
    elif "apa" in combined_l or "author-year" in combined_l:
        citation_style = "apa7"
    elif "nature" in combined_l:
        citation_style = "nature"
    elif "ieee" in combined_l:
        citation_style = "ieee"
    elif "\\cite{" in combined or explicit_style in ("bibtex", "latex"):
        citation_style = "latex_cite"
    else:
        citation_style_explicit = False
        if output_format == "tex":
            citation_style = "latex_cite"
        elif language == "zh":
            citation_style = "gbt7714_numeric"
        else:
            citation_style = "ieee"

    # 6. Target filename check
    target_filename = str(
        case_data.get("target_filename")
        or case_data.get("output_filename")
        or ""
    ).strip()
    if not target_filename and isinstance(case_data.get("output_contract"), dict):
        oc = case_data["output_contract"]
        target_filename = str(oc.get("target_filename") or oc.get("output_filename") or "").strip()
    if not target_filename:
        target_filename = f"introduction_and_related_work.{output_format}"

    return {
        "language": language,
        "task_mode": task_mode,
        "section_layout": section_layout,
        "output_format": output_format,
        "citation_style": citation_style,
        "citation_style_explicit": citation_style_explicit,
        "target_filename": target_filename,
    }


def run_bootstrap(
    input_dir: Path,
    work_dir: Path,
    output_dir: Path,
    resources_yaml: Optional[Path] = None,
) -> Dict[str, Any]:
    work_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)

    case_json_path = input_dir / "case.json"
    task_md_path = input_dir / "task.md"

    case_data: Dict[str, Any] = {}
    if case_json_path.exists():
        try:
            loaded = read_json(case_json_path)
            if isinstance(loaded, dict):
                case_data = loaded
        except Exception:
            case_data = {}

    task_text = ""
    if task_md_path.exists():
        task_text = read_text(task_md_path)
    elif case_data.get("task") or case_data.get("prompt") or case_data.get("instructions"):
        task_text = str(case_data.get("task") or case_data.get("prompt") or case_data.get("instructions"))

    explicit_map = build_explicit_role_map(case_data, input_dir=input_dir)
    own_files: List[Dict[str, Any]] = []
    lit_files: List[Dict[str, Any]] = []
    other_files: List[Dict[str, Any]] = []

    skip_names = {"case.json", "task.md", "resources.yaml"}
    if input_dir.exists():
        for p in sorted(input_dir.rglob("*")):
            if not p.is_file():
                continue
            if any(part.startswith(".") or part == "__pycache__" for part in p.relative_to(input_dir).parts):
                continue
            if p.parent == input_dir and p.name in skip_names:
                continue
            cat, subrole, fmt_hint = classify_input_file(p, explicit_map, input_dir)
            rec = {
                "path": str(p.resolve()),
                "rel_path": p.relative_to(input_dir).as_posix(),
                "name": p.name,
                "subrole": subrole,
                "format_hint": fmt_hint,
                "size_bytes": p.stat().st_size,
                "sha256": sha256_file(p),
            }
            if cat == "own_manuscript_materials":
                own_files.append(rec)
            elif cat == "literature_sources":
                lit_files.append(rec)
            else:
                other_files.append(rec)

    known_file_refs: Set[str] = set(skip_names)
    for rec in own_files + lit_files + other_files:
        known_file_refs.add(rec["rel_path"])
        known_file_refs.add(rec["name"])

    inline_own_records = extract_inline_own_materials(
        case_data, input_dir=input_dir, known_files=known_file_refs
    )
    inline_lit_entries = extract_inline_literature_entries(
        case_data, input_dir=input_dir, known_files=known_file_refs
    )

    inline_own_meta: List[Dict[str, Any]] = [
        {
            "source_file": rec["source_file"],
            "key": rec["key"],
            "subrole": rec["subrole"],
            "format_hint": rec["format_hint"],
            "char_count": len(rec["text"]),
            "sha256": sha256_text(rec["text"]),
        }
        for rec in inline_own_records
    ]

    case_json_sha = sha256_file(case_json_path) if case_json_path.exists() else ""
    lit_src_counts: Dict[str, int] = {}
    for ent in inline_lit_entries:
        for sf in ent.get("source_files") or ["case.json#references"]:
            lit_src_counts[sf] = lit_src_counts.get(sf, 0) + 1
    inline_lit_meta: List[Dict[str, Any]] = [
        {
            "source_file": sf,
            "key": sf.split("#", 1)[1].split("[", 1)[0].split(".", 1)[0] if "#" in sf else "references",
            "entries_count": cnt,
            "format_hint": "inline_case_json",
            "sha256": case_json_sha or sha256_text(sf),
        }
        for sf, cnt in lit_src_counts.items()
    ]

    own_sample_chunks: List[str] = []
    for f in own_files[:3]:
        txt, _ = extract_document_text_and_tables(Path(f["path"]))
        if txt:
            own_sample_chunks.append(txt[:1500])
    for rec in inline_own_records[:3]:
        if rec["text"]:
            own_sample_chunks.append(rec["text"][:1500])
    own_sample_text = "\n".join(own_sample_chunks)

    config = infer_writing_configuration(
        case_data, task_text, own_sample_text, own_files, inline_own_meta=inline_own_meta
    )
    env_info = probe_environment(resources_yaml)

    case_id = str(case_data.get("case_id") or "case_001")
    manifest: Dict[str, Any] = {
        "schema_version": "1.0",
        "case_id": case_id,
        "bootstrapped_at": utc_now_iso(),
        "input_dir": str(input_dir.resolve()) if input_dir.exists() else str(input_dir),
        "work_dir": str(work_dir.resolve()),
        "output_dir": str(output_dir.resolve()),
        "case_data": case_data,
        "task_text": task_text,
        "configuration": config,
        "own_manuscript_materials": own_files,
        "inline_own_materials": inline_own_meta,
        "literature_sources": lit_files,
        "inline_literature_sources": inline_lit_meta,
        "other_files": other_files,
        "environment": env_info,
    }

    manifest_path = work_dir / "manifest.json"
    write_json_atomic(manifest_path, manifest)

    # Early honest partial checkpoint in output_dir/result.json
    has_own_materials = bool(own_files or inline_own_meta)
    has_lit_sources = bool(lit_files or inline_lit_meta)
    uncertainties: List[Dict[str, Any]] = []
    if not has_own_materials:
        uncertainties.append({
            "type": "missing_own_materials",
            "severity": "high",
            "detail": "No own manuscript/method/experiment files or inline case.json materials detected in input directory; only task instructions/case metadata available.",
        })
    if not has_lit_sources:
        uncertainties.append({
            "type": "empty_literature_sources",
            "severity": "medium",
            "detail": "No external bibliography or inline case.json literature sources detected yet; ingest stage will also check embedded references in own materials.",
        })
    if not config["citation_style_explicit"]:
        uncertainties.append({
            "type": "unspecified_target_style",
            "severity": "low",
            "detail": f"Target venue/citation style was not explicitly specified; defaulting cleanly to '{config['citation_style']}'.",
        })

    sources_summary = (
        [
            {"role": "own_material", "path": f["rel_path"], "sha256": f["sha256"]}
            for f in own_files
        ]
        + [
            {"role": "own_material", "path": m["source_file"], "sha256": m["sha256"]}
            for m in inline_own_meta
        ]
        + [
            {"role": "literature_source", "path": f["rel_path"], "sha256": f["sha256"]}
            for f in lit_files
        ]
        + [
            {"role": "literature_source", "path": m["source_file"], "sha256": m["sha256"]}
            for m in inline_lit_meta
        ]
    )

    own_total = len(own_files) + len(inline_own_meta)
    lit_total = len(lit_files) + len(inline_lit_meta)
    bootstrap_semantic = {
        "introduction_and_related_work": "",
        "manuscript": "",
        "manuscript_text": "",
        "draft": "",
        "content": "",
        "full_text": "",
        "compiled_markdown": "",
        "introduction": "",
        "introduction_draft": "",
        "intro_draft": "",
        "intro_section": "",
        "related_work": "",
        "related_work_draft": "",
        "related_work_section": "",
        "literature_review": "",
        "research_gaps": [],
        "gaps": [],
        "contributions": [],
        "related_work_groups": [],
        "taxonomy": [],
        "comparison_matrix": [],
        "references": [],
        "bibliography": [],
        "cited_works": [],
        "citations": [],
        "citation_map": {},
        "citation_mapping": {},
        "citation_ledger": {},
        "uncertainties": uncertainties,
        "epistemic_disclosures": uncertainties,
        "unreported": uncertainties,
        "missing_items": uncertainties,
        "change_log": [],
        "revisions": [],
        "deliverables": [],
        "output_files": [],
        "files": [],
        "verdict": "partial",
        "audit_status": "partial",
        "audit_passed": False,
        "passed": False,
        "total_errors": 0,
        "error_count": 0,
        "total_warnings": 0,
        "cited_count": 0,
    }
    partial_result = preserve_output_contract(
        case_data,
        {
            "case_id": case_id,
            "status": "partial",
            "stage": "bootstrapped",
            "summary": (
                f"Bootstrapped case '{case_id}' ({config['language']}, mode={config['task_mode']}, "
                f"style={config['citation_style']}): discovered {own_total} own material source(s) "
                f"({len(own_files)} file(s), {len(inline_own_meta)} inline) "
                f"and {lit_total} literature source(s) "
                f"({len(lit_files)} file(s), {len(inline_lit_meta)} inline). Writing & verification in progress."
            ),
            "primary_manuscript_output": "",
            "sources": sources_summary,
            "fact_and_source_mapping": {},
            "uncertainty": uncertainties,
            "change_records": [
                {
                    "timestamp": utc_now_iso(),
                    "stage": "bootstrap",
                    "action": "Classified input materials, inferred writing configuration, and wrote early partial result checkpoint.",
                }
            ],
            "artifacts": [],
            "generated_at": utc_now_iso(),
        },
        semantic_context=bootstrap_semantic,
    )
    partial_result = compact_result_payload(partial_result, max_bytes=58000)
    write_json_atomic(output_dir / "result.json", partial_result)
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description="Bootstrap Introduction & Related Work writing case.")
    parser.add_argument("--input-dir", default="/input", help="Input directory containing case.json, task.md, and materials.")
    parser.add_argument("--work-dir", default="/app/work", help="Working directory for intermediate JSON artifacts.")
    parser.add_argument("--output-dir", default="/app/output", help="Final output directory for deliverables and result.json.")
    parser.add_argument("--resources-yaml", default=None, help="Optional path to environment/resources.yaml.")
    args = parser.parse_args()

    res_yaml = Path(args.resources_yaml) if args.resources_yaml else None
    manifest = run_bootstrap(Path(args.input_dir), Path(args.work_dir), Path(args.output_dir), res_yaml)
    print(json.dumps({
        "status": "ok",
        "case_id": manifest["case_id"],
        "configuration": manifest["configuration"],
        "own_files_count": len(manifest["own_manuscript_materials"]),
        "inline_own_count": len(manifest["inline_own_materials"]),
        "literature_files_count": len(manifest["literature_sources"]),
        "inline_literature_count": len(manifest["inline_literature_sources"]),
        "manifest_path": str(Path(args.work_dir) / "manifest.json"),
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
