#!/usr/bin/env python3
"""Stage 1 bootstrap: inspect /input/case.json, task.md, manuscripts, and reference libraries."""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse
import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from common import (
    assess_input_parse,
    build_document_structure,
    build_verification,
    extract_pdf_text,
    extract_requested_output_files,
    find_contract_placeholder_leaks,
    has_cjk,
    preserve_output_contract,
    probe_environment,
    read_json,
    read_text,
    result_sources,
    sha256_file,
    utc_now_iso,
    write_json_atomic,
    write_text_atomic,
)

BIB_EXTENSIONS = {".bib", ".ris", ".enw", ".nbib", ".net", ".csv", ".tsv"}
MANUSCRIPT_EXTENSIONS = {".md", ".markdown", ".tex", ".docx"}
STYLE_PATTERNS = {
    "apa7": re.compile(r"\bapa(?:\s*7(?:th)?)?\b", re.I | re.ASCII),
    "ieee": re.compile(r"\bieee\b", re.I | re.ASCII),
    "nature": re.compile(r"\bnature\b(?:\s+(?:style|citation|reference|journal))?", re.I | re.ASCII),
    "vancouver": re.compile(r"\b(?:vancouver|icmje)\b", re.I | re.ASCII),
}


def sniff_text_content_role(text: str) -> Tuple[str, str]:
    """Return (role, format_hint) from raw text content."""
    sample = (text or "")[:6000]
    lines = [ln.strip() for ln in sample.splitlines() if ln.strip()]
    if not lines:
        return ("other", "empty")

    # BibTeX
    if re.search(r"@\s*(?:article|inproceedings|book|misc|phdthesis|mastersthesis|techreport|incollection|proceedings|unpublished|online)\s*\{", sample, re.I):
        return ("library", "bibtex")
    # PubMed MEDLINE / NBIB (PMID- , TI  - , FAU - , AU  - , JT  - , DP  - , VI  - , PG  - , AID - )
    if sum(1 for ln in lines[:40] if re.match(r"^(?:PMID|TI|FAU|AU|JT|TA|DP|VI|IP|PG|LID|AID|SO|AB|MH|PT|OWN|STAT)\s*-\s+", ln)) >= 3:
        return ("library", "nbib")
    # RIS
    if sum(1 for ln in lines[:35] if re.match(r"^[A-Z0-9]{2}\s{1,2}-\s", ln)) >= 3:
        return ("library", "ris")
    # ENW (EndNote tagged)
    if sum(1 for ln in lines[:35] if re.match(r"^%[0A-Z!@]\s", ln)) >= 3:
        return ("library", "enw")
    # CNKI Refworks (RT / SR / A1 / T1 / JF / YR)
    if sum(1 for ln in lines[:35] if re.match(r"^(?:RT|SR|A1|T1|JF|YR|VO|IS|OP|DO|AB|K1|AD)\s+", ln)) >= 3:
        return ("library", "cnki_refworks")
    # CNKI E-Study / Plain tagged
    if sum(1 for ln in lines[:35] if re.match(r"^(?:SrcDatabase|Title-题名|Author-作者|Source-文献来源|PubTime-发表时间|Summary-摘要)", ln)) >= 2:
        return ("library", "cnki_estudy")
    # CNKI NoteFirst XML
    if "<Bibliography" in sample or "<Bibliographies" in sample:
        return ("library", "cnki_xml")
    # Formatted reference list (numbered [1] / 1. or unnumbered APA/GB/T lines)
    ref_like = sum(
        1 for ln in lines[:40]
        if (
            re.match(r"^(?:\[\d+\]|\d+\.|\(\d+\))\s+", ln)
            and (
                re.search(r"\[(?:J/OL|C/OL|M/OL|EB/OL|J|C|M|D|R|S|P|N|Z)\]", ln)
                or re.search(r"10\.\d{4,9}/", ln)
                or re.search(r"(?:[,.;]\s+|\()\d{4}[a-z]?(?:[).;,:]|$)", ln)
            )
        )
        or (
            re.search(r"\[(?:J/OL|C/OL|M/OL|EB/OL|J|C|M|D|R|S|P)\]", ln)
            and re.search(r"\b(?:19|20)\d{2}\b", ln)
        )
        or (
            re.match(r"^[A-Z][\w\-']+,\s+[A-Z]\..*\((?:\d{4}[a-z]?|n\.d\.)\)\.", ln)
        )
    )
    if ref_like / min(len(lines), 40) >= 0.50:
        has_sections = any(
            re.match(r"^(?:#{1,3}\s+|(?:Abstract|Introduction|Methods|Results|Discussion|摘要|引言|方法|结果|讨论)\b)", ln, re.I)
            for ln in lines[:20]
        )
        if not has_sections:
            return ("library", "formatted_list")

    return ("manuscript", "plain_text")


def sniff_text_file_role(path: Path) -> Tuple[str, str]:
    """Return (role, format_hint) for a .txt or ambiguous text file."""
    return sniff_text_content_role(read_text(path))


def sniff_json_file_role(path: Path) -> Tuple[str, str]:
    try:
        data = read_json(path)
    except Exception:
        return ("other", "invalid_json")

    items = None
    if isinstance(data, list) and data and isinstance(data[0], dict):
        items = data
    elif isinstance(data, dict):
        for k in ("items", "references", "entries", "records"):
            if isinstance(data.get(k), list) and data[k] and isinstance(data[k][0], dict):
                items = data[k]
                break
    if items:
        bib_keys = {"title", "author", "authors", "DOI", "doi", "container-title", "issued", "journal", "year", "type"}
        if any(isinstance(it, dict) and len(it.keys() & bib_keys) >= 2 for it in items[:5]):
            return ("library", "csl_json")
    return ("other", "json_metadata")


def detect_target_style(case_data: Dict[str, Any], task_text: str, manuscript_sample: str, manuscript_ext: str) -> Dict[str, str]:
    """Infer target citation style and in-text notation mode."""
    combined = "\n".join([
        json.dumps(case_data, ensure_ascii=False),
        task_text or "",
    ])
    combined_l = combined.lower()

    # Explicit style key in case.json takes top priority
    explicit_style = str(
        case_data.get("target_style")
        or case_data.get("citation_style")
        or case_data.get("style")
        or ""
    ).strip().lower()

    style = ""
    explicit_alias = next((name for name, pattern in STYLE_PATTERNS.items() if pattern.fullmatch(explicit_style)), "")
    if explicit_style in ("gbt7714_numeric", "gbt7714_author_year"):
        style = explicit_style
    elif explicit_alias:
        style = explicit_alias
    elif "gb/t 7714" in combined_l or "gbt 7714" in combined_l or "gbt7714" in combined_l or "国标" in combined:
        if "著者" in combined or "author-year" in combined_l or "author_year" in combined_l or "出版年制" in combined:
            style = "gbt7714_author_year"
        else:
            style = "gbt7714_numeric"
    else:
        style = next((name for name, pattern in STYLE_PATTERNS.items() if pattern.search(combined)), "")
        if not style:
            if "著者" in combined or "author-year" in combined_l:
                style = "gbt7714_author_year" if has_cjk(manuscript_sample) else "apa7"
            else:
                style = "gbt7714_numeric" if has_cjk(manuscript_sample) else "ieee"

    # Notation mode
    explicit_notation = str(case_data.get("notation_mode") or "").strip().lower()
    if explicit_notation in ("bracket_numeric", "superscript_numeric", "author_year", "latex_cite", "footnote"):
        notation = explicit_notation
    elif manuscript_ext == ".tex" and "plain numeric" not in combined_l:
        notation = "latex_cite"
    elif "脚注" in combined or "footnote" in combined_l:
        notation = "footnote"
    elif style in ("gbt7714_author_year", "apa7"):
        notation = "author_year"
    elif "上标" in combined or "superscript" in combined_l or style == "nature":
        notation = "superscript_numeric"
    else:
        notation = "bracket_numeric"

    return {"target_style": style, "notation_mode": notation}


def detect_requested_actions(task_text: str, case_data: Dict[str, Any]) -> List[str]:
    text = (task_text or "") + " " + json.dumps(case_data, ensure_ascii=False)
    tl = text.lower()
    actions: List[str] = []
    checks = [
        ("deduplicate", ["去重", "重复", "归并", "dedup", "duplicate", "merge", "preprint", "预印本"]),
        ("citation_placement", ["插入", "定位", "挂得对", "insert", "placement", "add citation", "补引"]),
        ("renumber_and_sync", ["编号", "重排", "调序", "删除", "同步", "renumber", "reorder", "sync", "编得顺"]),
        ("format_conversion", ["格式", "转换", "gb/t", "7714", "bibtex", "ris", "cnki", "endnote", "convert"]),
        ("metadata_verification", ["核验", "真实", "元数据", "doi", "编造", "verify", "metadata", "fabricat", "audit"]),
        ("claim_alignment", ["论断", "匹配", "对得上", "证据", "alignment", "claim", "support", "逐句"]),
    ]
    for name, keywords in checks:
        if any(kw in tl for kw in keywords) or (
            name == "format_conversion" and any(pattern.search(text) for pattern in STYLE_PATTERNS.values())
        ):
            actions.append(name)
    if not actions:
        actions = [
            "deduplicate",
            "citation_placement",
            "renumber_and_sync",
            "format_conversion",
            "metadata_verification",
            "claim_alignment",
        ]
    return actions


def _resolve_input_file(input_dir: Path, value: str) -> Optional[Path]:
    if "\n" in value or "\r" in value:
        return None
    try:
        path = (input_dir / value).resolve()
        if path.is_relative_to(input_dir) and path.is_file():
            return path
    except (OSError, ValueError, RuntimeError):
        pass
    return None


def collect_explicit_paths(case_data: Dict[str, Any], input_dir: Path) -> Dict[str, List[Path]]:
    explicit: Dict[str, List[Path]] = {"manuscripts": [], "libraries": [], "source_pdfs": []}
    key_map = {
        "manuscripts": ("manuscript", "manuscript_file", "manuscript_path", "manuscripts", "draft", "draft_file", "document"),
        "libraries": ("library", "library_file", "library_files", "libraries", "bibliography", "references_file", "reference_files", "bib_files"),
        "source_pdfs": ("source_pdfs", "papers", "reference_pdfs"),
    }
    for role, keys in key_map.items():
        for k in keys:
            val = case_data.get(k)
            if not val:
                continue
            vals = val if isinstance(val, list) else [val]
            for item in vals:
                if isinstance(item, dict):
                    item = item.get("path") or item.get("file") or ""
                if not isinstance(item, str) or not item.strip():
                    continue
                p = _resolve_input_file(input_dir, item)
                if p and p not in explicit[role]:
                    explicit[role].append(p)
    return explicit


def _looks_like_bib_dict(d: Any) -> bool:
    if not isinstance(d, dict):
        return False
    bib_keys = {"title", "author", "authors", "DOI", "doi", "container-title", "issued", "journal", "venue", "year", "booktitle", "pmid", "PMID", "arxiv", "arxiv_id"}
    return len(set(d.keys()) & bib_keys) >= 2


def _extract_inline_inputs_from_json(
    obj: Any,
    origin_label: str,
    input_dir: Path,
    inline_dir: Path,
    manuscripts: List[Dict[str, Any]],
    libraries: List[Dict[str, Any]],
    counter: List[int],
) -> None:
    """Discover inline manuscript prose or inline reference lists/dicts inside case.json or material.json."""
    if not isinstance(obj, dict):
        return

    ms_keys = {
        "manuscript_text", "draft_text", "manuscript_content", "paper_text", "article_text",
        "manuscript", "draft", "article", "document", "manuscript_md", "manuscript_body", "body_text",
    }
    ambiguous_ms_keys = {"manuscript", "draft", "article", "document"}
    bib_keys = {
        "references", "bibliography", "library", "reference_list", "bib_entries", "bibtex",
        "ris", "enw", "nbib", "cnki", "raw_references", "library_records", "entries", "records", "papers", "citations",
    }
    nested_containers = {"material", "materials", "input", "inputs", "data", "payload", "context"}

    for k, val in obj.items():
        kl = k.lower()
        if kl in ("output_contract", "expected_outputs", "output_files"):
            continue

        # Recurse into known material/input containers
        if kl in nested_containers and isinstance(val, dict):
            _extract_inline_inputs_from_json(val, f"{origin_label}.{k}", input_dir, inline_dir, manuscripts, libraries, counter)
            continue
        if kl in nested_containers and isinstance(val, list):
            # Could be a list of bib dicts, OR a list of {name, content} material blocks
            if val and all(_looks_like_bib_dict(x) for x in val[: min(3, len(val))]):
                counter[0] += 1
                out_p = inline_dir / f"inline_library_{counter[0]}.json"
                write_json_atomic(out_p, val)
                libraries.append({
                    "path": str(out_p.resolve()),
                    "relative_path": f"{origin_label}#{k}",
                    "name": out_p.name,
                    "extension": ".json",
                    "format_hint": "csl_json",
                    "size_bytes": out_p.stat().st_size,
                    "sha256": sha256_file(out_p),
                    "inline_origin": f"{origin_label}#{k}",
                })
            else:
                for idx, item in enumerate(val):
                    if isinstance(item, dict):
                        _extract_inline_inputs_from_json(item, f"{origin_label}.{k}[{idx}]", input_dir, inline_dir, manuscripts, libraries, counter)
            continue

        # 1. Inline manuscript string (not an existing file path)
        if kl in ms_keys and isinstance(val, str):
            s = val.strip()
            min_length = 80 if kl in ambiguous_ms_keys else 20
            if len(s) >= min_length and not _resolve_input_file(input_dir, s):
                role, fmt = sniff_text_content_role(s)
                if role == "library":
                    counter[0] += 1
                    out_p = inline_dir / f"inline_library_{counter[0]}.txt"
                    write_text_atomic(out_p, s + "\n")
                    libraries.append({
                        "path": str(out_p.resolve()),
                        "relative_path": f"{origin_label}#{k}",
                        "name": out_p.name,
                        "extension": ".txt",
                        "format_hint": fmt,
                        "size_bytes": out_p.stat().st_size,
                        "sha256": sha256_file(out_p),
                        "inline_origin": f"{origin_label}#{k}",
                    })
                elif not manuscripts and role == "manuscript":
                    counter[0] += 1
                    is_tex = "\\documentclass" in s or "\\begin{document}" in s
                    ext = ".tex" if is_tex else ".md"
                    out_p = inline_dir / f"inline_manuscript_{counter[0]}{ext}"
                    write_text_atomic(out_p, s + "\n")
                    manuscripts.append({
                        "path": str(out_p.resolve()),
                        "relative_path": f"{origin_label}#{k}",
                        "name": out_p.name,
                        "extension": ext,
                        "format_hint": "tex" if is_tex else "markdown",
                        "size_bytes": out_p.stat().st_size,
                        "sha256": sha256_file(out_p),
                        "inline_origin": f"{origin_label}#{k}",
                    })
            continue

        # 2. Inline bibliography (list of dicts, list of formatted strings, or raw bib/ris/nbib/formatted string)
        if kl in bib_keys:
            if isinstance(val, list) and val:
                if any(_looks_like_bib_dict(x) for x in val[:5]):
                    counter[0] += 1
                    out_p = inline_dir / f"inline_library_{counter[0]}.json"
                    write_json_atomic(out_p, [x for x in val if isinstance(x, dict)])
                    libraries.append({
                        "path": str(out_p.resolve()),
                        "relative_path": f"{origin_label}#{k}",
                        "name": out_p.name,
                        "extension": ".json",
                        "format_hint": "csl_json",
                        "size_bytes": out_p.stat().st_size,
                        "sha256": sha256_file(out_p),
                        "inline_origin": f"{origin_label}#{k}",
                    })
                elif all(isinstance(x, str) for x in val):
                    val = "\n".join(x.strip() for x in val if x.strip() and not _resolve_input_file(input_dir, x))
            elif isinstance(val, str):
                val = val.strip()
            if isinstance(val, str) and val and not _resolve_input_file(input_dir, val):
                role, fmt = sniff_text_content_role(val)
                if role != "library":
                    continue
                counter[0] += 1
                out_p = inline_dir / f"inline_library_{counter[0]}.txt"
                write_text_atomic(out_p, val + "\n")
                libraries.append({
                    "path": str(out_p.resolve()),
                    "relative_path": f"{origin_label}#{k}",
                    "name": out_p.name,
                    "extension": ".txt",
                    "format_hint": fmt,
                    "size_bytes": out_p.stat().st_size,
                    "sha256": sha256_file(out_p),
                    "inline_origin": f"{origin_label}#{k}",
                })


def _extract_inline_inputs_from_task_md(
    task_text: str,
    inline_dir: Path,
    manuscripts: List[Dict[str, Any]],
    libraries: List[Dict[str, Any]],
    counter: List[int],
) -> None:
    """Fallback: harvest fenced bib/ris/nbib/manuscript code blocks from task.md when no standalone files exist."""
    if not task_text or (manuscripts and libraries):
        return
    fence_re = re.compile(r"```([A-Za-z0-9_\-]*)\r?\n(.*?)```", re.S)
    for m in fence_re.finditer(task_text):
        lang = (m.group(1) or "").strip().lower()
        body = m.group(2).strip()
        if len(body) < 30:
            continue
        role, fmt = sniff_text_content_role(body)
        if role == "library":
            if not libraries:
                counter[0] += 1
                out_p = inline_dir / f"task_inline_library_{counter[0]}.txt"
                write_text_atomic(out_p, body + "\n")
                libraries.append({
                    "path": str(out_p.resolve()),
                    "relative_path": f"task.md#code_block_{counter[0]}",
                    "name": out_p.name,
                    "extension": ".txt",
                    "format_hint": fmt,
                    "size_bytes": out_p.stat().st_size,
                    "sha256": sha256_file(out_p),
                    "inline_origin": f"task.md#code_block_{counter[0]}",
                })
        elif lang in ("markdown", "md", "tex", "latex", "text", "") and len(body) >= 160 and not manuscripts:
            counter[0] += 1
            ext = ".tex" if (lang in ("tex", "latex") or "\\begin{document}" in body) else ".md"
            out_p = inline_dir / f"task_inline_manuscript_{counter[0]}{ext}"
            write_text_atomic(out_p, body + "\n")
            manuscripts.append({
                "path": str(out_p.resolve()),
                "relative_path": f"task.md#code_block_{counter[0]}",
                "name": out_p.name,
                "extension": ext,
                "format_hint": "tex" if ext == ".tex" else "markdown",
                "size_bytes": out_p.stat().st_size,
                "sha256": sha256_file(out_p),
                "inline_origin": f"task.md#code_block_{counter[0]}",
            })


def bootstrap_case(
    input_dir: Path,
    work_dir: Path,
    output_dir: Path,
    style_override: Optional[str] = None,
    notation_override: Optional[str] = None,
) -> Dict[str, Any]:
    input_dir = input_dir.resolve()
    work_dir = work_dir.resolve()
    output_dir = output_dir.resolve()
    work_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)

    case_json_path = input_dir / "case.json"
    task_md_path = input_dir / "task.md"

    case_data: Dict[str, Any] = {}
    if case_json_path.exists():
        try:
            case_data = read_json(case_json_path)
            if not isinstance(case_data, dict):
                raise ValueError("case.json must contain a JSON object")
        except Exception as exc:
            case_data = {"case_id": input_dir.name, "parse_error": str(exc)}
    else:
        case_data = {"case_id": input_dir.name}

    task_text = read_text(task_md_path) if task_md_path.exists() else ""

    explicit = collect_explicit_paths(case_data, input_dir)
    manuscripts: List[Dict[str, Any]] = []
    libraries: List[Dict[str, Any]] = []
    source_pdfs: List[Dict[str, Any]] = []
    pdf_candidates: List[Dict[str, Any]] = []
    other_files: List[Dict[str, Any]] = []

    seen: set[Path] = set()

    def register(path: Path, role: str, fmt: str) -> None:
        rp = path.resolve()
        if rp in seen or not rp.is_relative_to(input_dir):
            return
        seen.add(rp)
        rel = rp.relative_to(input_dir).as_posix()
        info = {
            "path": str(rp),
            "relative_path": rel.replace("\\", "/"),
            "name": rp.name,
            "extension": rp.suffix.lower(),
            "format_hint": fmt,
            "size_bytes": rp.stat().st_size,
            "sha256": sha256_file(rp),
        }
        if role == "manuscript":
            manuscripts.append(info)
        elif role == "library":
            libraries.append(info)
        elif role == "source_pdf":
            source_pdfs.append(info)
        else:
            other_files.append(info)

    # First register explicit pointers from case.json
    for p in explicit["manuscripts"]:
        register(p, "manuscript", p.suffix.lower().lstrip(".") or "text")
    for p in explicit["libraries"]:
        ext = p.suffix.lower()
        fmt = sniff_text_file_role(p)[1] if ext == ".txt" else (ext.lstrip(".") or "unknown")
        register(p, "library", fmt)
    for p in explicit["source_pdfs"]:
        register(p, "source_pdf", "pdf")

    # Walk remaining files in input_dir
    for p in sorted(input_dir.rglob("*")):
        if not p.is_file():
            continue
        rp = p.resolve()
        if rp in seen or not rp.is_relative_to(input_dir):
            continue
        if p.name.startswith(".") or p.name in ("case.json", "task.md"):
            continue
        ext = p.suffix.lower()
        if ext in BIB_EXTENSIONS:
            fmt_map = {".bib": "bibtex", ".ris": "ris", ".enw": "enw", ".nbib": "nbib", ".net": "cnki_xml", ".csv": "csv", ".tsv": "tsv"}
            register(p, "library", fmt_map.get(ext, ext.lstrip(".")))
        elif ext in MANUSCRIPT_EXTENSIONS:
            # Check if a .md file is actually just a standalone formatted bibliography
            if ext in (".md", ".markdown") and any(k in p.stem.lower() for k in ("reference", "biblio", "文献表", "参考文献")):
                role, fmt = sniff_text_file_role(p)
                register(p, role, fmt if role == "library" else "markdown")
            else:
                register(p, "manuscript", ext.lstrip("."))
        elif ext == ".json":
            role, fmt = sniff_json_file_role(p)
            register(p, role, fmt)
        elif ext == ".txt":
            role, fmt = sniff_text_file_role(p)
            register(p, role, fmt)
        elif ext == ".pdf":
            # Decide whether PDF is a manuscript or a source paper
            name_l = p.stem.lower()
            parent_l = p.parent.relative_to(input_dir).as_posix().lower()
            if any(k in name_l for k in ("manuscript", "draft", "稿件", "论文初稿")) and not manuscripts:
                register(p, "manuscript", "pdf")
            elif any(k in parent_l for k in ("paper", "source", "ref", "literature", "文献")):
                register(p, "source_pdf", "pdf")
            else:
                register(p, "source_pdf", "pdf")
                pdf_candidates.append(source_pdfs[-1])
        else:
            register(p, "other", ext.lstrip(".") or "binary")

    # Complete on-disk manuscript discovery before considering inline prose.
    if not manuscripts and pdf_candidates:
        named_draft = next((p for p in pdf_candidates if any(
            word in p["name"].lower() for word in ("paper", "article", "稿", "论文")
        )), None)
        promoted = named_draft or (pdf_candidates[0] if len(pdf_candidates) == 1 or not libraries else None)
        if promoted:
            source_pdfs.remove(promoted)
            manuscripts.append(promoted)

    # Harvest inline manuscripts / inline libraries embedded in case.json, material*.json, or task.md
    inline_dir = work_dir / "_inline_inputs"
    inline_counter = [0]
    _extract_inline_inputs_from_json(case_data, "case.json", input_dir, inline_dir, manuscripts, libraries, inline_counter)
    for of in list(other_files):
        if of["extension"] == ".json" and of["format_hint"] == "json_metadata":
            try:
                jdata = read_json(Path(of["path"]))
                _extract_inline_inputs_from_json(jdata, of["relative_path"], input_dir, inline_dir, manuscripts, libraries, inline_counter)
            except Exception:
                pass
    _extract_inline_inputs_from_task_md(task_text, inline_dir, manuscripts, libraries, inline_counter)

    # Read a sample of primary manuscript to detect language/style
    manuscript_sample = ""
    primary_ext = ""
    if manuscripts:
        pm = Path(manuscripts[0]["path"])
        primary_ext = pm.suffix.lower()
        if primary_ext in (".md", ".markdown", ".txt", ".tex"):
            manuscript_sample = read_text(pm)[:4000]
        elif primary_ext == ".docx":
            try:
                import docx  # type: ignore
                doc = docx.Document(str(pm))
                manuscript_sample = "\n".join(p.text for p in doc.paragraphs[:40])
            except Exception:
                manuscript_sample = ""
        elif primary_ext == ".pdf":
            pdf_res = extract_pdf_text(pm, max_pages=5)
            manuscript_sample = pdf_res.get("text", "")[:4000]
            manuscripts[0]["pdf_page_count"] = pdf_res["page_count"] if pdf_res["ok"] else None
    elif libraries:
        try:
            manuscript_sample = read_text(Path(libraries[0]["path"]))[:2500]
        except Exception:
            manuscript_sample = ""

    detected = detect_target_style(case_data, task_text, manuscript_sample, primary_ext)
    target_style = style_override or detected["target_style"]
    notation_mode = notation_override or detected["notation_mode"]
    requested_actions = detect_requested_actions(task_text, case_data)
    requested_output_files = extract_requested_output_files(case_data, task_text)
    workflow_mode = "manuscript_and_library" if manuscripts else ("bibliography_only" if libraries else "empty_input")

    manifest: Dict[str, Any] = {
        "schema_version": "2.0",
        "bootstrapped_at": utc_now_iso(),
        "case_id": case_data.get("case_id", input_dir.name),
        "workflow_mode": workflow_mode,
        "input_dir": str(input_dir),
        "work_dir": str(work_dir),
        "output_dir": str(output_dir),
        "case_json_present": case_json_path.exists(),
        "task_md_present": task_md_path.exists(),
        "case_data": case_data,
        "task_summary": task_text[:3000],
        "target_style": target_style,
        "notation_mode": notation_mode,
        "requested_actions": requested_actions,
        "requested_output_files": requested_output_files,
        "primary_manuscript": manuscripts[0] if manuscripts else None,
        "manuscripts": manuscripts,
        "libraries": libraries,
        "source_pdfs": source_pdfs,
        "other_files": other_files,
        "environment": probe_environment(),
    }

    write_json_atomic(work_dir / "manifest.json", manifest)

    write_case_checkpoint(manifest, output_dir)
    return manifest


def write_case_checkpoint(
    manifest: Dict[str, Any],
    output_dir: Path,
    analysis: Optional[Dict[str, Any]] = None,
    raw_snapshot: Optional[Dict[str, Any]] = None,
    dedup_summary: Optional[Dict[str, Any]] = None,
    alignments: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    prepared = analysis is not None or raw_snapshot is not None
    workflow_mode = manifest["workflow_mode"]
    parse_status, missing_information = assess_input_parse(manifest, analysis, raw_snapshot)
    case_status = "partial"
    if parse_status == "failed":
        case_status = "blocked" if workflow_mode == "empty_input" else "failed"
    verification = build_verification()
    case_data = manifest["case_data"]
    checkpoint = preserve_output_contract(
        case_data,
        {
            "status": "failed" if case_status == "failed" else "partial",
            "parse_status": parse_status,
            "case_status": case_status,
            "stage": "prepared" if prepared else "bootstrapped",
            "workflow_mode": workflow_mode,
            "target_style": manifest["target_style"],
            "notation_mode": manifest["notation_mode"],
            "summary": (
                f"Discovered {len(manifest['manuscripts'])} manuscript(s), {len(manifest['libraries'])} "
                f"library file(s), and {len(manifest['source_pdfs'])} source PDF(s). "
                "Final synchronization, audit, and contract verification are pending."
            ),
            "sources": result_sources(manifest),
            "uncertainty": [
                {
                    "type": "workflow_incomplete",
                    "severity": "info",
                    "message": "The result is a checkpoint awaiting the remaining workflow stages.",
                }
            ],
            "change_records": [],
            "artifacts": [],
            "missing_information": missing_information,
            "document_structure": build_document_structure(
                manifest, analysis, dedup_summary or (
                    {"raw_records": 0, "canonical_records": 0} if workflow_mode == "empty_input" else None
                ), alignments=alignments or [],
            ),
            "verification": verification,
            "output_contract_integrity": verification["checks"]["output_contract_integrity"],
            "audit_passed": False,
            "citation_audit_passed": False,
            "verification_passed": False,
        },
    )
    checkpoint["contract_leaks"] = find_contract_placeholder_leaks(case_data, checkpoint)
    missing_information.extend({
        "code": leak["reason"], "path": leak["path"], "message": "The contract field still needs a verified value.",
    } for leak in checkpoint["contract_leaks"])
    write_json_atomic(output_dir / "result.json", checkpoint)
    return checkpoint


def main() -> int:
    parser = argparse.ArgumentParser(description="Bootstrap a reference & citation management case.")
    parser.add_argument("--input-dir", type=Path, default=Path("/input"))
    parser.add_argument("--work-dir", type=Path, default=Path("/app/work"))
    parser.add_argument("--output-dir", type=Path, default=Path("/app/output"))
    parser.add_argument("--style", type=str, default=None)
    parser.add_argument("--notation", type=str, default=None)
    args = parser.parse_args()

    manifest = bootstrap_case(
        input_dir=args.input_dir,
        work_dir=args.work_dir,
        output_dir=args.output_dir,
        style_override=args.style,
        notation_override=args.notation,
    )
    checkpoint = read_json(args.output_dir / "result.json")
    print(json.dumps({
        "ok": checkpoint["parse_status"] != "failed",
        "case_id": manifest["case_id"],
        "parse_status": checkpoint["parse_status"],
        "case_status": checkpoint["case_status"],
        "target_style": manifest["target_style"],
        "notation_mode": manifest["notation_mode"],
        "manuscripts": [m["relative_path"] for m in manifest["manuscripts"]],
        "libraries": [l["relative_path"] for l in manifest["libraries"]],
        "source_pdfs": [p["relative_path"] for p in manifest["source_pdfs"]],
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
