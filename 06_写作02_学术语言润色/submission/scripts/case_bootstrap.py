#!/usr/bin/env python3
"""Stage 1a: Discover case inputs, detect genre/language/glossary, write manifest & early partial result.json."""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from common import (
    SCHEMA_VERSION,
    SKILL_NAME,
    analyze_language_profile,
    build_document_structure,
    build_verification_ledger,
    compact_result_payload,
    detect_spelling_variants,
    load_style_profiles,
    preserve_output_contract,
    probe_environment,
    read_json,
    read_text_with_meta,
    write_json_atomic,
)

MANUSCRIPT_EXTS = {".md", ".markdown", ".txt", ".tex", ".docx", ".pdf", ".json", ".xml", ".nxml", ".html", ".htm"}
NON_GLOSSARY_EXTS = {".pdf", ".tex"}
GLOSSARY_NAME_HINTS = (
    re.compile(r"(?<![a-z])(?:glossary|terminology|terms|lexicon|dictionary|dict|style)(?![a-z])", re.I),
    re.compile(r"术语|词汇|风格"),
)
METADATA_CONTROL_FILES = {"case.json", "task.md", "instructions.md", "prompt.md", "corpus-manifest.json"}
AUTO_DISCOVERY_EXCLUDED_FILES = {"readme.md", "notes.md", "metadata.json", "schema.json"}

_FILENAME_LIKE_RE = re.compile(
    r"^(?:[A-Za-z]:[\\/]|/|\.{1,2}[\\/]|[\w.\-\\/ ]+\.(?:md|markdown|txt|tex|docx|doc|pdf|json|xml|nxml|html|htm|rtf|odt|csv|tsv))$",
    re.I,
)


def _looks_like_filename_or_path(val: str) -> bool:
    s = val.strip()
    if not s or "\n" in s or len(s) > 260:
        return False
    if _FILENAME_LIKE_RE.match(s):
        return True
    if not re.search(r"[\u4e00-\u9fff]{2,}", s) and len(s.split()) <= 1 and len(s) <= 80:
        if "/" in s or "\\" in s or re.search(r"\.[A-Za-z0-9]{1,5}$", s):
            return True
    return False


def _extract_docx_preview(path: Path) -> Tuple[str, List[Dict[str, Any]]]:
    anomalies: List[Dict[str, Any]] = []
    try:
        import docx  # type: ignore
    except Exception:
        anomalies.append(
            {
                "type": "missing_dependency",
                "file": str(path),
                "detail": "python-docx is not installed; unable to parse .docx directly.",
            }
        )
        return "", anomalies
    doc = docx.Document(str(path))
    parts: List[str] = [p.text for p in doc.paragraphs if p.text.strip()]
    seen_tc_ids: set[int] = set()
    for table in doc.tables:
        for row in table.rows:
            cells: List[str] = []
            for c in row.cells:
                tc_id = id(c._tc)
                if tc_id in seen_tc_ids:
                    continue
                seen_tc_ids.add(tc_id)
                if c.text.strip():
                    cells.append(c.text.strip())
            if cells:
                parts.append(" | ".join(cells))
    return "\n\n".join(parts), anomalies


def _extract_pdf_preview(path: Path) -> Tuple[str, Optional[int], List[Dict[str, Any]]]:
    anomalies: List[Dict[str, Any]] = [
        {
            "type": "pdf_text_extraction_caveat",
            "file": str(path),
            "detail": "Source manuscript is a PDF; extracted text may have line-wrap hyphenation, column-order, or mathematical glyph artifacts requiring author verification.",
        }
    ]
    try:
        try:
            import pymupdf as fitz  # type: ignore
        except Exception:
            import fitz  # type: ignore

        doc = fitz.open(str(path))
        page_count = len(doc)
        pages = [page.get_text("text") for page in doc]
        doc.close()
        return "\n\n".join(pages), page_count, anomalies
    except Exception:
        pass
    try:
        import pypdf  # type: ignore

        reader = pypdf.PdfReader(str(path))
        page_count = len(reader.pages)
        pages = [(p.extract_text() or "") for p in reader.pages]
        return "\n\n".join(pages), page_count, anomalies
    except Exception:
        anomalies.append(
            {
                "type": "missing_dependency",
                "file": str(path),
                "detail": "Neither PyMuPDF (fitz) nor pypdf is installed; unable to extract PDF text.",
            }
        )
        return "", None, anomalies


def _extract_json_manuscript_text(data: Any) -> str:
    if isinstance(data, str):
        return "" if _looks_like_filename_or_path(data) else data
    if isinstance(data, dict):
        for key in ("manuscript", "text", "content", "draft", "body", "source_text", "passage"):
            if key in data and isinstance(data[key], str) and data[key].strip():
                if _looks_like_filename_or_path(data[key]):
                    continue
                return data[key]

        title = str(data.get("title") or "").strip()
        abstract = str(data.get("abstract") or "").strip() if isinstance(data.get("abstract"), str) else ""

        if "sections" in data and isinstance(data["sections"], list):
            chunks: List[str] = []
            if title:
                chunks.append(f"# {title}")
            has_abs_sec = any(
                isinstance(s, dict) and str(s.get("heading") or s.get("title") or "").strip().lower() == "abstract"
                for s in data["sections"]
            )
            if abstract and not has_abs_sec:
                chunks.append("## Abstract")
                chunks.append(abstract)
            for sec in data["sections"]:
                if isinstance(sec, dict):
                    heading = sec.get("heading") or sec.get("title") or ""
                    body = sec.get("content") or sec.get("text") or ""
                    if heading:
                        chunks.append(f"## {heading}")
                    if body:
                        chunks.append(str(body))
                    elif isinstance(sec.get("paragraphs"), list):
                        for p in sec["paragraphs"]:
                            pt = p.get("text") or p.get("content") if isinstance(p, dict) else str(p)
                            if pt and str(pt).strip():
                                chunks.append(str(pt).strip())
                elif isinstance(sec, str) and sec.strip():
                    chunks.append(sec.strip())
            if chunks:
                return "\n\n".join(chunks)

        if "paragraphs" in data and isinstance(data["paragraphs"], list):
            chunks = []
            if title:
                chunks.append(f"# {title}")
            if abstract:
                chunks.append("## Abstract")
                chunks.append(abstract)
            last_sec = ""
            for p in data["paragraphs"]:
                if isinstance(p, dict):
                    sec_name = str(p.get("section") or p.get("heading") or "").strip()
                    if sec_name and sec_name != last_sec:
                        chunks.append(f"## {sec_name}")
                        last_sec = sec_name
                    pt = p.get("text") or p.get("content")
                    if pt and str(pt).strip():
                        chunks.append(str(pt).strip())
                elif isinstance(p, str) and p.strip():
                    chunks.append(p.strip())
            if chunks:
                return "\n\n".join(chunks)

        if abstract:
            return f"# {title}\n\n## Abstract\n\n{abstract}" if title else abstract
    return ""


def _extract_xml_or_html_text(path: Path) -> str:
    import html as html_mod
    import xml.etree.ElementTree as ET

    raw, _, _ = read_text_with_meta(path)
    if path.suffix.lower() in (".xml", ".nxml"):
        try:
            root = ET.fromstring(raw)
            chunks: List[str] = []

            def _walk_xml(node: ET.Element, in_para: bool = False, in_ref_list: bool = False) -> None:
                tag = node.tag.split("}", 1)[-1].lower()
                if tag == "ref-list" or in_ref_list:
                    return
                if tag == "article-title":
                    t = re.sub(r"\s+", " ", "".join(node.itertext())).strip()
                    if t:
                        chunks.append(f"# {t}")
                    return
                if tag == "title":
                    t = re.sub(r"\s+", " ", "".join(node.itertext())).strip()
                    if t:
                        chunks.append(f"## {t}")
                    return
                if tag == "abstract":
                    has_title = any(c.tag.split("}", 1)[-1].lower() == "title" for c in list(node))
                    if not has_title:
                        chunks.append("## Abstract")
                    for child in list(node):
                        _walk_xml(child, in_para=in_para, in_ref_list=in_ref_list)
                    return
                if tag == "p" and not in_para:
                    t = re.sub(r"\s+", " ", "".join(node.itertext())).strip()
                    if t:
                        chunks.append(t)
                    return
                for child in list(node):
                    _walk_xml(child, in_para=in_para or (tag == "p"), in_ref_list=in_ref_list)

            _walk_xml(root)
            if chunks:
                return "\n\n".join(chunks)
        except Exception:
            pass
    cleaned = re.sub(r"<(script|style)[^>]*>.*?</\1>", "", raw, flags=re.DOTALL | re.IGNORECASE)
    cleaned = re.sub(r"</?(?:p|div|br|h[1-6]|li)[^>]*>", "\n\n", cleaned, flags=re.IGNORECASE)
    return html_mod.unescape(re.sub(r"<[^>]+>", " ", cleaned))


def _read_manuscript_preview(path: Path) -> Tuple[str, str, str, Optional[int], List[Dict[str, Any]]]:
    ext = path.suffix.lower()
    if ext == ".docx":
        txt, anom = _extract_docx_preview(path)
        return txt, "docx", "binary-docx", None, anom
    if ext == ".pdf":
        txt, page_count, anom = _extract_pdf_preview(path)
        return txt, "pdf", "binary-pdf", page_count, anom
    if ext in (".xml", ".nxml", ".html", ".htm"):
        _, enc, anom = read_text_with_meta(path)
        txt = _extract_xml_or_html_text(path)
        return txt, "markdown", enc, None, anom
    txt, enc, anom = read_text_with_meta(path)
    if ext == ".tex":
        return txt, "latex", enc, None, anom
    if ext in (".md", ".markdown"):
        return txt, "markdown", enc, None, anom
    if ext == ".json":
        try:
            obj = read_json(path)
            extracted = _extract_json_manuscript_text(obj)
            return extracted, "json", enc, None, anom
        except Exception as exc:
            anom.append({"type": "json_parse_error", "file": str(path), "detail": str(exc)})
            return txt, "text", enc, None, anom
    return txt, "text", enc, None, anom


def _is_glossary_filename(path: Path) -> bool:
    if path.suffix.lower() in NON_GLOSSARY_EXTS:
        return False
    stem = path.stem.lower()
    return any(rx.search(stem) for rx in GLOSSARY_NAME_HINTS)


def _discover_files(input_dir: Path, case_data: Dict[str, Any]) -> Tuple[List[Path], List[Path], List[str]]:
    manuscripts: List[Path] = []
    explicit_primaries: set[Path] = set()
    glossaries: List[Path] = []
    missing_refs: List[str] = []
    seen: set[Path] = set()

    def _register(
        p: Path,
        force_glossary: bool = False,
        is_explicit_primary: bool = False,
        is_auto_discovery: bool = False,
    ) -> None:
        if not p.is_file():
            if is_explicit_primary:
                missing_refs.append(f"Explicitly referenced manuscript path not found: {p}")
            return
        rp = p.resolve()
        if rp.name.lower() in METADATA_CONTROL_FILES:
            return
        if is_auto_discovery and rp.name.lower() in AUTO_DISCOVERY_EXCLUDED_FILES:
            return
        if rp in seen:
            if is_explicit_primary:
                explicit_primaries.add(rp)
                if rp in glossaries:
                    glossaries.remove(rp)
                if rp not in manuscripts and rp.suffix.lower() in MANUSCRIPT_EXTS:
                    manuscripts.append(rp)
            return
        seen.add(rp)
        # Never classify an explicit primary_manuscript into glossaries
        if is_explicit_primary:
            explicit_primaries.add(rp)
            if rp.suffix.lower() in MANUSCRIPT_EXTS:
                manuscripts.append(rp)
            return
        # Never classify .pdf / .tex files into glossaries unless force_glossary
        if force_glossary or (rp.suffix.lower() not in NON_GLOSSARY_EXTS and _is_glossary_filename(rp)):
            glossaries.append(rp)
        elif rp.suffix.lower() in MANUSCRIPT_EXTS:
            manuscripts.append(rp)

    # First prioritize explicitly referenced paths inside case.json
    for key in ("manuscript", "manuscript_path", "source_file", "draft_file", "input_file", "file"):
        val = case_data.get(key)
        if isinstance(val, str) and val.strip():
            # Only treat as a path reference if it looks like a file path (or actually exists on disk)
            cand = Path(val)
            if not cand.is_absolute():
                cand = input_dir / cand
            if cand.is_file() or _looks_like_filename_or_path(val):
                _register(cand, is_explicit_primary=True)

    for key in ("materials", "files", "inputs", "artifacts", "documents"):
        val = case_data.get(key)
        if isinstance(val, list):
            for item in val:
                raw_p = item if isinstance(item, str) else (item.get("path") if isinstance(item, dict) else None)
                if isinstance(raw_p, str) and raw_p.strip():
                    cand = Path(raw_p)
                    if not cand.is_absolute():
                        cand = input_dir / cand
                    role = str(item.get("role", "")).lower() if isinstance(item, dict) else ""
                    is_prim = "primary" in role or "manuscript" in role
                    is_gloss = (not is_prim) and ("gloss" in role or "term" in role or "style" in role)
                    _register(
                        cand,
                        force_glossary=is_gloss,
                        is_explicit_primary=is_prim,
                    )

    for key in ("glossary_file", "glossary_path", "terminology_file", "style_file"):
        val = case_data.get(key)
        if isinstance(val, str) and val.strip():
            cand = Path(val)
            if not cand.is_absolute():
                cand = input_dir / cand
            _register(cand, force_glossary=True)

    # Also inspect corpus-manifest.json if present for referenced material files
    corpus_manifest = input_dir / "corpus-manifest.json"
    if corpus_manifest.is_file():
        try:
            cm_obj = read_json(corpus_manifest)
            if isinstance(cm_obj, dict):
                for key in ("primary_material", "primary", "manuscript"):
                    val = cm_obj.get(key)
                    raw_p = val if isinstance(val, str) else (val.get("path") if isinstance(val, dict) else None)
                    if isinstance(raw_p, str) and raw_p.strip():
                        cand = Path(raw_p)
                        if not cand.is_absolute():
                            cand = input_dir / cand
                        _register(cand, is_explicit_primary=True)
                for key in ("materials", "documents", "files", "items"):
                    val = cm_obj.get(key)
                    if isinstance(val, list):
                        for item in val:
                            raw_p = item if isinstance(item, str) else (item.get("path") if isinstance(item, dict) else None)
                            if isinstance(raw_p, str) and raw_p.strip():
                                cand = Path(raw_p)
                                if not cand.is_absolute():
                                    cand = input_dir / cand
                                role = str(item.get("role", "")).lower() if isinstance(item, dict) else ""
                                _register(cand, is_explicit_primary=("primary" in role or "manuscript" in role))
        except Exception:
            pass

    # Recursive auto-discovery across input_dir (excludes readme.md, notes.md, metadata.json, schema.json)
    if input_dir.exists():
        for p in sorted(input_dir.rglob("*")):
            if p.is_file():
                _register(p, is_auto_discovery=True)

    # Prioritize explicit primary declarations, then structured editable formats over PDF
    format_rank = {
        ".tex": 0, ".md": 1, ".markdown": 1, ".docx": 2,
        ".xml": 3, ".nxml": 3, ".html": 4, ".htm": 4,
        ".txt": 5, ".json": 6, ".pdf": 7,
    }
    manuscripts.sort(
        key=lambda x: (0 if x in explicit_primaries else 1, format_rank.get(x.suffix.lower(), 9), str(x))
    )
    return manuscripts, glossaries, missing_refs


def _detect_genre(
    case_data: Dict[str, Any], task_text: str, manuscript_text: str, lang_profile: Dict[str, Any]
) -> Tuple[str, str, bool]:
    """Return (genre_id, rationale, is_ambiguous)."""
    profiles = load_style_profiles().get("profiles", {})
    explicit_keys = ("target_genre", "genre", "document_type", "register", "manuscript_type", "style_profile")
    for k in explicit_keys:
        val = case_data.get(k)
        if isinstance(val, str) and val.strip():
            norm = val.strip().lower().replace("-", "_").replace(" ", "_")
            if norm in profiles:
                return norm, f"Explicitly set via case.json['{k}']='{val}'.", False

    combined_instructions = f"{task_text}\n{str(case_data.get('description', ''))}".lower()
    checks = [
        ("rebuttal_letter", [r"\brebuttal\b", r"\bresponse\s+to\s+reviewers?\b", r"\bpoint-by-point\b", r"审稿回复", r"审稿意见回复", r"答复审稿"]),
        ("grant_proposal", [r"\bgrant\b", r"\bproposal\b", r"\bnsfc\b", r"基金申请", r"项目申请书", r"申报书"]),
        ("english_abstract", [r"\benglish\s+abstract\b", r"\babstract\s+polish", r"英文摘要", r"摘要润色", r"摘要翻译"]),
        ("thesis", [r"\bthesis\b", r"\bdissertation\b", r"学位论文", r"博士论文", r"硕士论文", r"毕业论文"]),
        ("chinese_academic", [r"中文学术", r"中文论文", r"中文期刊", r"中文润色"]),
        (
            "journal_paper",
            [
                r"\bjournal\s+(?:paper|article|manuscript)\b",
                r"\bresearch\s+(?:article|paper|manuscript)\b",
                r"\bpeer[-\s]reviewed\s+(?:article|paper|manuscript|journal)\b",
                r"\b(?:submi(?:t(?:ted|ting)?|ssion)\s+to|target\s+journal(?:\s*[:=]\s*|\s+is\s+|\s+)|journal(?:\s*[:=]\s*|\s+of\s+|\s+)|published\s+in|(?:manuscript|paper|article)\s+(?:for|to))\s+(?:nature|science|cell)\b",
                r"\b(?:nature\s+(?:journal|communications|methods|materials|energy|chemistry|medicine|biotechnology|genetics|physics|nanotechnology|catalysis|photonics|electronics|sustainability|climate|machine\s+intelligence|portfolio|family|style|format|submission|manuscript|paper|article)|science\s+(?:journal|advances|robotics|immunology|signaling|translational|family|style|format|submission|manuscript|paper|article)|cell\s+(?:press|reports|metabolism|systems|host|chemical|genomics|journal|family|style|format|submission|manuscript|paper|article))\b",
                r"\b(?:nature|science|cell)[-\s](?:style|format|tier|family|series)\b",
                r"\b(?:ieee|elsevier|springer|wiley|lancet|nejm|jama|pnas|plos\s+one|acs\s+(?:nano|catalysis|energy|applied|omega|journal))\b",
                r"期刊论文",
                r"\bsci\s*论文",
                r"学术论文",
            ],
        ),
    ]
    for genre, patterns in checks:
        if any(re.search(pat, combined_instructions, re.I) for pat in patterns):
            return genre, f"Detected genre '{genre}' from task/case instructions.", False

    # Fall back to manuscript structural cues
    if re.search(r"Dear\s+(?:Editor|Reviewer)|Reviewer\s*#?\s*1|Response\s*:", manuscript_text, re.I):
        return "rebuttal_letter", "Inferred 'rebuttal_letter' from manuscript salutation/reviewer structure.", False
    if re.search(r"本项目|拟开展|研究基础与工作条件|立项依据", manuscript_text):
        return "grant_proposal", "Inferred 'grant_proposal' from Chinese grant proposal section markers.", False
    if lang_profile.get("primary_language") == "zh":
        return "chinese_academic", "Inferred 'chinese_academic' from Chinese-dominant manuscript text.", False
    if re.search(r"(?:^|\n)(?:#+\s*|\\section\{)(?:Introduction|Methods|Materials and Methods|Results|Discussion)", manuscript_text, re.I):
        return "journal_paper", "Inferred 'journal_paper' from IMRaD section headings.", False

    # Short abstract-only heuristic
    if 60 <= lang_profile.get("en_word_count", 0) <= 380 and re.search(r"(?:^|\n)#*\s*Abstract\b", manuscript_text, re.I):
        return "english_abstract", "Inferred 'english_abstract' from standalone Abstract structure.", False

    return (
        "unspecified_default_academic",
        "Target genre was not explicitly specified and structural cues were ambiguous; defaulted to conservative academic register.",
        True,
    )


def _detect_polishing_mode(case_data: Dict[str, Any], task_text: str) -> str:
    combined = f"{task_text}\n{str(case_data.get('polishing_mode', ''))}".lower()
    if any(k in combined for k in ("translate", "中译英", "英译中", "双语翻译", "翻译并润色")):
        return "bilingual_translation_polish"
    if any(k in combined for k in ("chinglish", "中式英语", "直译腔", "重排主语", "literal translation")):
        return "chinglish_structural_polish"
    if any(k in combined for k in ("minimal edit", "light copyedit", "proofread only", "最小编辑", "轻度校对")):
        return "minimal_copyedit"
    return "standard_academic_polish"


def _detect_spelling_standard(case_data: Dict[str, Any], task_text: str, manuscript_text: str) -> Dict[str, Any]:
    explicit_sp = str(case_data.get("spelling_standard", "")).strip().lower()
    if explicit_sp in ("us", "us_english", "us english", "american", "american_english", "american english"):
        return {"standard": "US", "source": "explicit_instruction"}
    if explicit_sp in ("uk", "uk_english", "uk english", "british", "british_english", "british english"):
        return {"standard": "UK", "source": "explicit_instruction"}
    combined = f"{task_text}\n{explicit_sp}".lower()
    if re.search(r"\b(?:us\s+english|american\s+english|美式英语|美式拼写)\b", combined):
        return {"standard": "US", "source": "explicit_instruction"}
    if re.search(r"\b(?:uk\s+english|british\s+english|英式英语|英式拼写)\b", combined):
        return {"standard": "UK", "source": "explicit_instruction"}
    variants = detect_spelling_variants(manuscript_text)
    us_n, uk_n = len(variants["US"]), len(variants["UK"])
    if us_n > uk_n:
        return {"standard": "US", "source": "manuscript_majority", "detected_variants": variants}
    if uk_n > us_n:
        return {"standard": "UK", "source": "manuscript_majority", "detected_variants": variants}
    if us_n > 0 and us_n == uk_n:
        return {"standard": "US", "source": "tie_default_US_needs_confirmation", "detected_variants": variants}
    return {"standard": "unspecified", "source": "none_detected", "detected_variants": variants}


def bootstrap_case(input_dir: Path, work_dir: Path, output_dir: Path) -> Dict[str, Any]:
    work_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)

    uncertainty: List[Dict[str, Any]] = []
    sources: List[Dict[str, Any]] = []
    env = probe_environment()

    case_path = input_dir / "case.json"
    if case_path.is_file():
        case_data = read_json(case_path)
        sources.append({"path": str(case_path), "role": "case_metadata", "format": "json", "encoding": "utf-8"})
    else:
        case_data = {"case_id": input_dir.name or "standalone_case"}
        uncertainty.append(
            {
                "category": "missing_case_json",
                "severity": "warning",
                "detail": f"No case.json found in {input_dir}; proceeded with inferred metadata.",
            }
        )

    task_text = ""
    for name in ("task.md", "instructions.md", "prompt.md"):
        tp = input_dir / name
        if tp.is_file():
            task_text, enc, anoms = read_text_with_meta(tp)
            sources.append({"path": str(tp), "role": "task_instructions", "format": "markdown", "encoding": enc})
            for a in anoms:
                uncertainty.append({"category": a["type"], "severity": "warning", "detail": a["detail"]})
            break

    manuscripts, glossaries, missing_refs = _discover_files(input_dir, case_data)
    missing_information: List[str] = list(missing_refs)

    # Support inline manuscript text inside case.json if no separate manuscript file exists
    primary_path: Optional[Path] = None
    primary_text = ""
    primary_format = "text"
    primary_encoding = "utf-8"
    primary_page_count: Optional[int] = None
    primary_anoms: List[Dict[str, Any]] = []

    if manuscripts:
        primary_path = manuscripts[0]
        primary_text, primary_format, primary_encoding, primary_page_count, primary_anoms = _read_manuscript_preview(primary_path)
        sources.append(
            {
                "path": str(primary_path),
                "role": "primary_manuscript",
                "format": primary_format,
                "encoding": primary_encoding,
            }
        )
        for extra in manuscripts[1:]:
            sources.append({"path": str(extra), "role": "secondary_material", "format": extra.suffix.lstrip(".")})
        for a in primary_anoms:
            uncertainty.append({"category": a["type"], "severity": "warning", "detail": a["detail"]})
            if a["type"] == "missing_dependency":
                missing_information.append(a["detail"])
    else:
        inline_text = _extract_json_manuscript_text(case_data)
        if inline_text.strip():
            inline_file = work_dir / "extracted_inline_manuscript.md"
            inline_file.write_text(inline_text, encoding="utf-8")
            primary_path = inline_file
            primary_text = inline_text
            primary_format = "markdown"
            sources.append({"path": str(case_path), "role": "inline_manuscript", "format": "markdown", "encoding": "utf-8"})
        else:
            msg = f"No readable primary manuscript file found in {input_dir} or inline in case.json."
            missing_information.append(msg)
            uncertainty.append(
                {
                    "category": "missing_source_manuscript",
                    "severity": "critical",
                    "detail": msg,
                }
            )

    # Determine decoupled parse_status and case_status (bootstrap MUST NEVER be "completed")
    anom_types = {a.get("type") for a in primary_anoms}
    if primary_path is None or (not primary_text.strip() and "missing_dependency" in anom_types):
        parse_status = "failed"
        case_status = "blocked"
        checkpoint_status = "failed"
    elif not primary_text.strip() or bool({"encoding_decode_loss", "replacement_char_detected", "json_parse_error"} & anom_types):
        parse_status = "partial"
        case_status = "partial"
        checkpoint_status = "partial"
    else:
        parse_status = "ok"
        case_status = "partial"
        checkpoint_status = "partial"

    for gf in glossaries:
        sources.append({"path": str(gf), "role": "supplied_glossary_or_style", "format": gf.suffix.lstrip(".")})

    lang_profile = analyze_language_profile(primary_text)
    target_genre, genre_reason, genre_ambiguous = _detect_genre(case_data, task_text, primary_text, lang_profile)
    if genre_ambiguous:
        uncertainty.append(
            {
                "category": "ambiguous_target_genre",
                "severity": "warning",
                "detail": genre_reason,
                "needs_author_confirmation": True,
            }
        )

    polishing_mode = _detect_polishing_mode(case_data, task_text)
    spelling_info = _detect_spelling_standard(case_data, task_text, primary_text)
    if spelling_info.get("source") == "tie_default_US_needs_confirmation":
        uncertainty.append(
            {
                "category": "spelling_standard_tie",
                "severity": "warning",
                "detail": "Manuscript mixes equal counts of US and UK spelling variants; provisionally defaulting to US spelling pending author confirmation.",
                "needs_author_confirmation": True,
            }
        )

    # Check if user explicitly requested DOCX output
    requested_docx_output = primary_format == "docx" or bool(
        re.search(r"\.docx\b|word\s+document|可编辑\s*word", task_text, re.I)
    )

    doc_structure = build_document_structure(
        source_format=primary_format,
        encoding=primary_encoding,
        language_profile=lang_profile,
        blocks=[],
        sentences=[],
        page_count=primary_page_count,
    )
    verification = build_verification_ledger(
        audit_report=None,
        contract_leaks=[],
        parse_status=parse_status,
        stage="bootstrap",
    )

    manifest: Dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "skill_name": SKILL_NAME,
        "case_id": case_data.get("case_id", "unknown_case"),
        "parse_status": parse_status,
        "case_status": case_status,
        "missing_information": missing_information,
        "input_dir": str(input_dir),
        "work_dir": str(work_dir),
        "output_dir": str(output_dir),
        "environment": env,
        "case_data": case_data,
        "task_text": task_text,
        "primary_manuscript": {
            "path": str(primary_path) if primary_path else None,
            "format": primary_format,
            "encoding": primary_encoding,
            "page_count": primary_page_count,
            "char_count": len(primary_text),
        },
        "secondary_manuscripts": [str(p) for p in manuscripts[1:]],
        "glossary_files": [str(p) for p in glossaries],
        "target_genre": target_genre,
        "genre_detection_reason": genre_reason,
        "genre_ambiguous": genre_ambiguous,
        "polishing_mode": polishing_mode,
        "language_profile": lang_profile,
        "document_structure": doc_structure,
        "spelling": spelling_info,
        "requested_docx_output": requested_docx_output,
        "sources": sources,
        "uncertainty": uncertainty,
    }

    write_json_atomic(work_dir / "manifest.json", manifest)

    # Early honest partial/blocked checkpoint in /app/output/result.json (NEVER "completed")
    early_uncertainties = uncertainty + [
        {
            "category": "partial_checkpoint",
            "severity": "info",
            "detail": "Early bootstrap checkpoint written prior to segmentation, polishing, audit, and export.",
        }
    ]
    early_payload = preserve_output_contract(
        case_data,
        {
            "case_id": manifest["case_id"],
            "status": checkpoint_status,
            "parse_status": parse_status,
            "case_status": case_status,
            "missing_information": missing_information,
            "skill_name": SKILL_NAME,
            "target_genre": target_genre,
            "polishing_mode": polishing_mode,
            "sources": sources,
            "document_structure": doc_structure,
            "verification": verification,
            "deliverables": {
                "polished_manuscript": None,
                "polished_manuscript_markdown": None,
                "sentence_change_log_md": None,
                "sentence_change_log_json": None,
                "terminology_registry_md": None,
                "terminology_registry_json": None,
                "author_confirmation_checklist_md": None,
                "audit_report_md": None,
                "audit_report_json": None,
                "preview_artifacts": [],
            },
            "summary_metrics": {
                "stage": "blocked_missing_manuscript" if case_status == "blocked" else "bootstrapped_only",
                "total_sentences": 0,
                "completed_sentences": 0,
            },
            "terminology_summary": {},
            "audit_summary": {"passed": False, "note": "Audit not yet executed."},
            "change_records": [],
            "uncertainty": early_uncertainties,
            "author_confirmation_items": [],
        },
        auto_alias_pool={
            "verdict": "fail" if case_status == "blocked" else "partial",
            "parse_status": parse_status,
            "case_status": case_status,
            "missing_information": missing_information,
            "document_structure": doc_structure,
            "verification": verification,
            "artifacts": [],
            "deliverables_files": [],
            "evidence_locations": [],
            "unreported": early_uncertainties,
            "gaps": early_uncertainties,
            "uncertainty": early_uncertainties,
        },
    )
    early_payload, _, _ = compact_result_payload(early_payload, max_bytes=58000)
    write_json_atomic(output_dir / "result.json", early_payload)
    return manifest


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Bootstrap an academic language polishing case.")
    parser.add_argument("--input-dir", default="/input", type=Path)
    parser.add_argument("--work-dir", default="/app/work", type=Path)
    parser.add_argument("--output-dir", default="/app/output", type=Path)
    args = parser.parse_args(argv)
    manifest = bootstrap_case(args.input_dir, args.work_dir, args.output_dir)
    print(
        f"[bootstrap] case_id={manifest['case_id']} parse_status={manifest['parse_status']} "
        f"case_status={manifest['case_status']} format={manifest['primary_manuscript']['format']} "
        f"genre={manifest['target_genre']} mode={manifest['polishing_mode']} "
        f"lang={manifest['language_profile']['primary_language']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
