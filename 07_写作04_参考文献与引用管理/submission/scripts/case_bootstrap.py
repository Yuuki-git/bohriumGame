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
    extract_pdf_text,
    has_cjk,
    preserve_output_contract,
    probe_environment,
    read_json,
    read_text,
    sha256_file,
    utc_now_iso,
    write_json_atomic,
)

BIB_EXTENSIONS = {".bib", ".ris", ".enw", ".nbib", ".net", ".csv", ".tsv"}
MANUSCRIPT_EXTENSIONS = {".md", ".markdown", ".tex", ".docx"}


def sniff_text_file_role(path: Path) -> Tuple[str, str]:
    """Return (role, format_hint) for a .txt or ambiguous text file."""
    text = read_text(path)
    sample = text[:4000]
    lines = [ln.strip() for ln in sample.splitlines() if ln.strip()]
    if not lines:
        return ("other", "empty")

    # BibTeX inside .txt
    if re.search(r"@\s*(?:article|inproceedings|book|misc|phdthesis|techreport|incollection)\s*\{", sample, re.I):
        return ("library", "bibtex")
    # RIS
    if sum(1 for ln in lines[:30] if re.match(r"^[A-Z0-9]{2}\s{2}-\s", ln)) >= 3:
        return ("library", "ris")
    # ENW (EndNote tagged)
    if sum(1 for ln in lines[:30] if re.match(r"^%[0A-Z!@]\s", ln)) >= 3:
        return ("library", "enw")
    # CNKI Refworks (RT / SR / A1 / T1 / JF / YR)
    if sum(1 for ln in lines[:30] if re.match(r"^(?:RT|SR|A1|T1|JF|YR|VO|IS|OP|DO|AB|K1|AD)\s+", ln)) >= 3:
        return ("library", "cnki_refworks")
    # CNKI E-Study / Plain tagged
    if sum(1 for ln in lines[:30] if re.match(r"^(?:SrcDatabase|Title-题名|Author-作者|Source-文献来源|PubTime-发表时间|Summary-摘要)", ln)) >= 2:
        return ("library", "cnki_estudy")
    # CNKI NoteFirst XML
    if "<Bibliography" in sample or "<Bibliographies" in sample:
        return ("library", "cnki_xml")
    # Formatted reference list (majority of non-empty lines start with [1] or 1. and have years/type markers)
    ref_like = sum(
        1 for ln in lines[:40]
        if re.match(r"^(?:\[\d+\]|\d+\.)\s+", ln) and (re.search(r"\b(?:19|20)\d{2}\b", ln) or re.search(r"\[(?:J|C|M|D|R|S|P|EB/OL)\]", ln))
    )
    if len(lines) >= 2 and ref_like / min(len(lines), 40) >= 0.55:
        # Check if there are section headings indicating a full manuscript rather than a standalone ref list
        has_sections = any(re.match(r"^(?:#{1,3}\s+|(?:Abstract|Introduction|Methods|Results|Discussion|摘要|引言|方法|结果|讨论)\b)", ln, re.I) for ln in lines[:20])
        if not has_sections:
            return ("library", "formatted_list")

    return ("manuscript", "plain_text")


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
        if any(len(set(it.keys()) & bib_keys) >= 2 for it in items[:5]):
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
    if explicit_style in ("gbt7714_numeric", "gbt7714_author_year", "apa7", "ieee", "nature", "vancouver"):
        style = explicit_style
    elif "gb/t 7714" in combined_l or "gbt 7714" in combined_l or "gbt7714" in combined_l or "国标" in combined:
        if "著者" in combined or "author-year" in combined_l or "author_year" in combined_l or "出版年制" in combined:
            style = "gbt7714_author_year"
        else:
            style = "gbt7714_numeric"
    elif "apa" in combined_l:
        style = "apa7"
    elif "ieee" in combined_l:
        style = "ieee"
    elif "nature" in combined_l:
        style = "nature"
    elif "vancouver" in combined_l or "icmje" in combined_l:
        style = "vancouver"
    elif "著者" in combined or "author-year" in combined_l:
        style = "gbt7714_author_year" if has_cjk(manuscript_sample) else "apa7"
    else:
        # Fallback based on manuscript language
        style = "gbt7714_numeric" if has_cjk(manuscript_sample) else "ieee"

    # Notation mode
    explicit_notation = str(case_data.get("notation_mode") or "").strip().lower()
    if explicit_notation in ("bracket_numeric", "superscript_numeric", "author_year", "latex_cite", "footnote"):
        notation = explicit_notation
    elif manuscript_ext == ".tex" and "plain numeric" not in combined_l:
        notation = "latex_cite"
    elif style in ("gbt7714_author_year", "apa7"):
        notation = "author_year"
    elif "脚注" in combined or "footnote" in combined_l:
        notation = "footnote"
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
        ("format_conversion", ["格式", "转换", "gb/t", "7714", "apa", "ieee", "nature", "vancouver", "bibtex", "ris", "cnki", "endnote", "convert"]),
        ("metadata_verification", ["核验", "真实", "元数据", "doi", "编造", "verify", "metadata", "fabricat", "audit"]),
        ("claim_alignment", ["论断", "匹配", "对得上", "证据", "alignment", "claim", "support", "逐句"]),
    ]
    for name, keywords in checks:
        if any(kw in tl for kw in keywords):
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


def collect_explicit_paths(case_data: Dict[str, Any], input_dir: Path) -> Dict[str, List[Path]]:
    explicit: Dict[str, List[Path]] = {"manuscripts": [], "libraries": [], "source_pdfs": []}
    key_map = {
        "manuscripts": ("manuscript", "manuscript_file", "manuscript_path", "manuscripts", "draft", "draft_file"),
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
                p = Path(item)
                if not p.is_absolute():
                    p = (input_dir / p).resolve()
                if p.exists() and p.is_file() and p not in explicit[role]:
                    explicit[role].append(p)
    return explicit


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
        except Exception as exc:
            case_data = {"case_id": input_dir.name, "parse_error": str(exc)}
    else:
        case_data = {"case_id": input_dir.name}

    task_text = read_text(task_md_path) if task_md_path.exists() else ""

    explicit = collect_explicit_paths(case_data, input_dir)
    manuscripts: List[Dict[str, Any]] = []
    libraries: List[Dict[str, Any]] = []
    source_pdfs: List[Dict[str, Any]] = []
    other_files: List[Dict[str, Any]] = []

    seen: set[Path] = set()

    def register(path: Path, role: str, fmt: str) -> None:
        rp = path.resolve()
        if rp in seen:
            return
        seen.add(rp)
        rel = str(rp.relative_to(input_dir)) if str(rp).startswith(str(input_dir)) else rp.name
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
        if rp in seen:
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
            parent_l = p.parent.name.lower()
            if any(k in name_l for k in ("manuscript", "draft", "稿件", "论文初稿")) and not manuscripts:
                register(p, "manuscript", "pdf")
            elif any(k in parent_l for k in ("paper", "source", "ref", "literature", "文献")):
                register(p, "source_pdf", "pdf")
            else:
                source_pdfs.append({
                    "path": str(rp),
                    "relative_path": str(rp.relative_to(input_dir)).replace("\\", "/"),
                    "name": rp.name,
                    "extension": ".pdf",
                    "format_hint": "pdf",
                    "size_bytes": rp.stat().st_size,
                    "sha256": sha256_file(rp),
                })
                seen.add(rp)
        else:
            register(p, "other", ext.lstrip(".") or "binary")

    # If no text/docx/tex manuscript was found, promote first PDF if any
    if not manuscripts and source_pdfs:
        promoted = source_pdfs.pop(0)
        manuscripts.append(promoted)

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

    detected = detect_target_style(case_data, task_text, manuscript_sample, primary_ext)
    target_style = style_override or detected["target_style"]
    notation_mode = notation_override or detected["notation_mode"]
    requested_actions = detect_requested_actions(task_text, case_data)

    manifest: Dict[str, Any] = {
        "schema_version": "1.0",
        "bootstrapped_at": utc_now_iso(),
        "case_id": case_data.get("case_id", input_dir.name),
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
        "primary_manuscript": manuscripts[0] if manuscripts else None,
        "manuscripts": manuscripts,
        "libraries": libraries,
        "source_pdfs": source_pdfs,
        "other_files": other_files,
        "environment": probe_environment(),
    }

    write_json_atomic(work_dir / "manifest.json", manifest)

    # Early honest partial checkpoint in output_dir/result.json
    sources = []
    for group_name, items in (("manuscript", manuscripts), ("library", libraries), ("source_pdf", source_pdfs)):
        for it in items:
            sources.append({
                "role": group_name,
                "path": it["relative_path"],
                "format": it["format_hint"],
                "sha256": it["sha256"],
            })

    early_result = preserve_output_contract(
        case_data,
        {
            "status": "partial",
            "stage": "bootstrapped",
            "target_style": target_style,
            "notation_mode": notation_mode,
            "summary": (
                f"Case bootstrapped: discovered {len(manuscripts)} manuscript(s), "
                f"{len(libraries)} library file(s), and {len(source_pdfs)} source PDF(s). "
                "Awaiting library deduplication, citation analysis, synchronization, and audit."
            ),
            "sources": sources,
            "uncertainty": [
                {
                    "type": "workflow_incomplete",
                    "severity": "info",
                    "message": "Early partial checkpoint created during Turn-1 bootstrap; final sync and 7-axis audit not yet completed.",
                }
            ],
            "change_records": [],
            "artifacts": [],
        },
    )
    write_json_atomic(output_dir / "result.json", early_result)
    return manifest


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
    print(json.dumps({
        "ok": True,
        "case_id": manifest["case_id"],
        "target_style": manifest["target_style"],
        "notation_mode": manifest["notation_mode"],
        "manuscripts": [m["relative_path"] for m in manifest["manuscripts"]],
        "libraries": [l["relative_path"] for l in manifest["libraries"]],
        "source_pdfs": [p["relative_path"] for p in manifest["source_pdfs"]],
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
