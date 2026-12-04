#!/usr/bin/env python3
"""Stage 1A: Universal Harbor case bootstrapper, polymorphic input discovery, and early checkpoint.

Supports all Harbor input shapes seamlessly without cross-paper metadata leakage:
- corpus-manifest.json / corpus_manifest.json (manifest-driven multi-paper corpora)
- material.json, primary-material.json, secondary-material.json (single or multi-paper bundles)
- Inline case.json passages (source_text, paragraphs, article, materials, documents)
- PDF, JATS/PubMed XML (.xml/.nxml/.jats), Markdown, TXT, HTML, DOCX, JSON, CSV/TSV
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

sys.dont_write_bytecode = True

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from common import (  # noqa: E402
    GENERATOR_NAME,
    GENERATOR_VERSION,
    NOT_REPORTED,
    SCHEMA_VERSION,
    ensure_dir,
    find_contract_placeholder_leaks,
    normalize_license_str,
    normalize_whitespace,
    preserve_output_contract,
    probe_environment,
    read_json,
    read_text,
    sha256_file,
    sha256_text,
    slugify_id,
    utc_now_iso,
    write_json_atomic,
)

SUPPORTED_SOURCE_EXTS = {
    ".pdf",
    ".md",
    ".markdown",
    ".txt",
    ".xml",
    ".nxml",
    ".jats",
    ".html",
    ".htm",
    ".docx",
    ".json",
    ".csv",
    ".tsv",
}

METADATA_ONLY_FILENAMES = {
    "case.json",
    "task.md",
    "prompt.md",
    "instructions.md",
}

CORPUS_MANIFEST_NAMES = {
    "corpus-manifest.json",
    "corpus_manifest.json",
}

_SAFE_SOURCE_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._\-]{1,47}$")


def _clean_doi_label(val: str) -> str:
    s = normalize_whitespace(str(val)).strip().rstrip(".,;)]}")
    s = re.sub(r"^https?://(?:dx\.)?doi\.org/", "", s, flags=re.IGNORECASE)
    if re.match(r"^10\.\d{4,9}/", s):
        return f"doi:{s}"
    return s


def parse_authors_any(raw: Any) -> Optional[List[str]]:
    """Parse author names from strings, string lists, or structured author dicts."""
    if not raw or raw == NOT_REPORTED:
        return None
    out: List[str] = []
    if isinstance(raw, str):
        parts = [a.strip() for a in re.split(r";|\band\b|、", raw) if a.strip()]
        out.extend(parts)
    elif isinstance(raw, list):
        for item in raw:
            if isinstance(item, str) and item.strip():
                out.append(normalize_whitespace(item))
            elif isinstance(item, dict):
                full = (
                    item.get("full_name")
                    or item.get("name")
                    or item.get("display_name")
                    or item.get("literal")
                )
                if isinstance(full, str) and full.strip():
                    out.append(normalize_whitespace(full))
                    continue
                given = str(item.get("given_names") or item.get("given") or item.get("first_name") or "").strip()
                family = str(item.get("surname") or item.get("family") or item.get("last_name") or "").strip()
                joined = f"{given} {family}".strip()
                if joined:
                    out.append(normalize_whitespace(joined))
    return out if out else None


def parse_year_any(raw: Any) -> Optional[int]:
    """Extract verified 4-digit year from int, ISO date string, or dict."""
    if isinstance(raw, int) and 1600 <= raw <= 2100:
        return raw
    if isinstance(raw, dict):
        return parse_year_any(raw.get("year") or raw.get("date"))
    if isinstance(raw, str):
        m = re.search(r"\b((?:19|20)\d{2})\b", raw.strip())
        if m:
            y = int(m.group(1))
            if 1600 <= y <= 2100:
                return y
    return None


def _extract_case_bib_hint(hint: Dict[str, Any]) -> Dict[str, Any]:
    """Capture verified bibliographic metadata explicitly provided for one document without guessing."""
    bib: Dict[str, Any] = {}
    if not isinstance(hint, dict):
        return bib

    # Merge nested metadata container if present (without overriding explicit top-level keys)
    merged: Dict[str, Any] = {}
    for meta_key in ("metadata", "article_meta", "bib", "bibliographic", "front"):
        if isinstance(hint.get(meta_key), dict):
            merged.update(hint[meta_key])
    merged.update(hint)

    for tkey in ("title", "article_title", "paper_title"):
        if isinstance(merged.get(tkey), str) and merged[tkey].strip():
            bib["title"] = normalize_whitespace(merged[tkey])
            break

    auths = parse_authors_any(merged.get("authors") or merged.get("creators") or merged.get("contributors"))
    if auths:
        bib["authors"] = auths

    for ykey in ("year", "pub_year", "publication_year", "published_year", "date", "pub_date", "publication_date"):
        yr = parse_year_any(merged.get(ykey))
        if yr is not None:
            bib["year"] = yr
            break

    for id_key in ("doi", "identifier", "pmcid", "pmc", "pmid", "arxiv_id"):
        val = merged.get(id_key)
        if isinstance(val, str) and val.strip() and val.strip().lower() != NOT_REPORTED:
            cleaned = val.strip()
            if id_key == "doi":
                bib["identifier"] = _clean_doi_label(cleaned)
            elif id_key in ("pmid",) and not cleaned.lower().startswith("pmid:"):
                bib["identifier"] = f"PMID:{cleaned}"
            elif id_key in ("pmcid", "pmc") and not cleaned.upper().startswith("PMC"):
                bib["identifier"] = f"PMC{cleaned}"
            elif id_key == "arxiv_id" and not cleaned.lower().startswith("arxiv:"):
                bib["identifier"] = f"arXiv:{cleaned}"
            else:
                bib["identifier"] = _clean_doi_label(cleaned)
            break

    for opt_key, target_key in [
        ("venue", "venue"),
        ("journal", "venue"),
        ("journal_title", "venue"),
        ("version", "version"),
        ("article_version", "version"),
        ("license", "license"),
        ("licence", "license"),
        ("rights", "license"),
    ]:
        val = merged.get(opt_key)
        if isinstance(val, str) and val.strip() and target_key not in bib:
            bib[target_key] = normalize_license_str(val) if target_key == "license" else normalize_whitespace(val)

    for sid_key in ("source_id", "doc_id", "material_id", "paper_id"):
        val = merged.get(sid_key)
        if isinstance(val, str) and val.strip():
            bib["source_id"] = val.strip()
            break

    return bib


def _extract_path_ref(item: Dict[str, Any]) -> Optional[str]:
    for key in ("path", "file", "filename", "material_path", "relative_path", "local_path", "uri", "href"):
        val = item.get(key)
        if isinstance(val, str) and val.strip():
            s = val.strip()
            # Ignore pure HTTP URLs that aren't local paths
            if re.match(r"^https?://", s, re.IGNORECASE):
                continue
            return s
    return None


def _has_inline_content(obj: Dict[str, Any]) -> bool:
    """Return True if a dict directly embeds textual scientific content."""
    for k in (
        "text",
        "full_text",
        "source_text",
        "content",
        "abstract",
        "paragraphs",
        "sections",
        "blocks",
        "passages",
        "chunks",
        "body",
        "units",
    ):
        val = obj.get(k)
        if isinstance(val, str) and val.strip():
            return True
        if isinstance(val, list) and len(val) > 0:
            return True
        if isinstance(val, dict) and len(val) > 0:
            return True
    return False


def _is_paper_record_dict(obj: Any) -> bool:
    """Distinguish a standalone paper object from a single paragraph dict."""
    if not isinstance(obj, dict):
        return False
    # Explicit multi-paragraph/section container -> definitely a paper record
    if any(isinstance(obj.get(k), (list, dict)) and obj.get(k) for k in ("paragraphs", "sections", "blocks", "passages", "body", "chunks", "units")):
        return True
    # Nested article/paper wrapper
    if any(isinstance(obj.get(k), dict) for k in ("article", "paper", "material", "document")):
        return True
    # Has text/abstract PLUS distinct paper-level bibliographic identity
    has_text = isinstance(obj.get("text") or obj.get("full_text") or obj.get("abstract") or obj.get("source_text"), str)
    has_paper_meta = any(obj.get(k) for k in ("title", "doi", "authors", "metadata", "article_meta", "source_id"))
    return bool(has_text and has_paper_meta)


def _resolve_input_ref(raw_ref: str, base_dir: Path, input_dir: Path) -> Optional[Path]:
    p = Path(raw_ref)
    if p.is_absolute() and p.exists():
        return p.resolve()
    for root in (base_dir, input_dir):
        candidate = (root / raw_ref).resolve()
        if candidate.exists():
            return candidate
    if input_dir.exists():
        matches = list(input_dir.rglob(p.name))
        if matches:
            return matches[0].resolve()
    return None


def _collect_manifest_entries(manifest_obj: Any, base_dir: Path) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Parse a corpus-manifest.json object into (declared_file_refs, inline_paper_dicts)."""
    file_refs: List[Dict[str, Any]] = []
    inline_papers: List[Dict[str, Any]] = []

    raw_items: List[Any] = []
    if isinstance(manifest_obj, list):
        raw_items = manifest_obj
    elif isinstance(manifest_obj, dict):
        for k in ("documents", "materials", "sources", "items", "corpus", "papers", "files", "entries"):
            val = manifest_obj.get(k)
            if isinstance(val, list):
                raw_items.extend(val)
            elif isinstance(val, dict):
                # Map of source_id -> entry dict or path string
                for map_k, map_v in val.items():
                    if isinstance(map_v, dict):
                        entry = dict(map_v)
                        entry.setdefault("source_id", str(map_k))
                        raw_items.append(entry)
                    elif isinstance(map_v, str):
                        raw_items.append({"path": map_v, "source_id": str(map_k)})
        # Check primary_material / secondary_material top-level keys
        for role_key in ("primary_material", "secondary_material", "primary", "secondary"):
            val = manifest_obj.get(role_key)
            if isinstance(val, dict):
                entry = dict(val)
                entry.setdefault("role", role_key)
                raw_items.append(entry)
            elif isinstance(val, str):
                raw_items.append({"path": val, "role": role_key})

    for item in raw_items:
        if isinstance(item, str) and item.strip():
            file_refs.append({"raw_ref": item.strip(), "hint": {}, "base_dir": base_dir})
        elif isinstance(item, dict):
            ref = _extract_path_ref(item)
            if ref:
                file_refs.append({"raw_ref": ref, "hint": item, "base_dir": base_dir})
            elif _has_inline_content(item):
                inline_papers.append(item)

    return file_refs, inline_papers


def _looks_like_file_ref(s: str, input_dir: Path) -> bool:
    """Return True if a short single-line string is a file path rather than prose containing '/' (e.g., Pt/CeO2)."""
    if not s or "\n" in s or len(s) >= 200:
        return False
    if _resolve_input_ref(s, input_dir, input_dir) is not None:
        return True
    if Path(s).suffix.lower() in SUPPORTED_SOURCE_EXTS and len(s.split()) <= 8 and not re.search(r"[,;!?]", s):
        return True
    if ("/" in s or "\\" in s) and not re.search(r"\s", s) and not re.search(r"[,;!?()]", s):
        if s.startswith(("/", "./", "../", ".\\", "..\\")) or re.search(r"\.[A-Za-z0-9]{1,6}$", s):
            return True
    return False


def _collect_case_declarations(
    case_data: Dict[str, Any], input_dir: Path
) -> Tuple[List[Dict[str, Any]], List[Tuple[str, Dict[str, Any]]]]:
    """Extract both declared file references and inline text/passage payloads from case.json."""
    declared_files: List[Dict[str, Any]] = []
    inline_entries: List[Tuple[str, Dict[str, Any]]] = []
    short_single_line_list_strings: List[Tuple[str, Dict[str, Any]]] = []

    has_real_input_files = False
    if input_dir.exists():
        for fp in input_dir.rglob("*"):
            if not fp.is_file():
                continue
            if any(part.startswith(".") for part in fp.relative_to(input_dir).parts):
                continue
            if fp.name.lower() in METADATA_ONLY_FILENAMES and fp.parent == input_dir:
                continue
            if fp.suffix.lower() in SUPPORTED_SOURCE_EXTS:
                has_real_input_files = True
                break

    # 1. File-list / mixed-list keys
    list_keys = ("files", "documents", "sources", "materials", "inputs", "papers", "attachments")
    for key in list_keys:
        val = case_data.get(key)
        if not val:
            continue
        if isinstance(val, str):
            declared_files.append({"raw_ref": val, "hint": {}, "base_dir": input_dir})
        elif isinstance(val, dict):
            ref = _extract_path_ref(val)
            if ref:
                declared_files.append({"raw_ref": ref, "hint": val, "base_dir": input_dir})
            elif _has_inline_content(val):
                inline_entries.append((f"case.json#{key}", val))
        elif isinstance(val, list):
            for idx, item in enumerate(val, start=1):
                if isinstance(item, str):
                    stripped = item.strip()
                    # Check if this string looks like a filename/path vs raw inline passage
                    if _looks_like_file_ref(stripped, input_dir):
                        declared_files.append({"raw_ref": stripped, "hint": {}, "base_dir": input_dir})
                    elif len(stripped) >= 120 or ("\n" in stripped and len(stripped) >= 20):
                        inline_entries.append((f"case.json#{key}[{idx}]", {"text": item}))
                    elif len(stripped) >= 20:
                        # Defer short single-line strings: only materialize if no real files/paths exist
                        short_single_line_list_strings.append((f"case.json#{key}[{idx}]", {"text": item}))
                elif isinstance(item, dict):
                    ref = _extract_path_ref(item)
                    if ref:
                        declared_files.append({"raw_ref": ref, "hint": item, "base_dir": input_dir})
                    elif _has_inline_content(item):
                        sid = str(item.get("source_id") or item.get("doc_id") or f"{key}_{idx}")
                        inline_entries.append((f"case.json#{sid}", item))

    # 2. Direct single-object inline passage keys in case.json
    for obj_key in ("article", "paper", "material", "primary_material", "secondary_material"):
        val = case_data.get(obj_key)
        if isinstance(val, dict):
            ref = _extract_path_ref(val)
            if ref:
                declared_files.append({"raw_ref": ref, "hint": val, "base_dir": input_dir})
            elif _has_inline_content(val):
                inline_entries.append((f"case.json#{obj_key}", val))
        elif isinstance(val, str) and val.strip():
            if len(val) < 200 and Path(val).suffix.lower() in SUPPORTED_SOURCE_EXTS:
                declared_files.append({"raw_ref": val.strip(), "hint": {}, "base_dir": input_dir})
            elif len(val.strip()) >= 20:
                inline_entries.append((f"case.json#{obj_key}", {"text": val}))

    # 3. Direct top-level text/paragraphs/passages in case.json
    direct_inline: Dict[str, Any] = {}
    for tk in ("source_text", "passage", "passages", "paragraphs", "sections", "abstract", "text"):
        val = case_data.get(tk)
        if isinstance(val, str) and val.strip():
            direct_inline[tk] = val
        elif isinstance(val, list) and val:
            direct_inline[tk] = val
    if direct_inline:
        # Carry top-level bibliographic metadata ONLY for this inline payload (if present)
        for bk in ("title", "authors", "year", "doi", "identifier", "venue", "journal", "version", "license", "source_id"):
            if case_data.get(bk) not in (None, "", []):
                direct_inline[bk] = case_data[bk]
        inline_entries.append(("case.json#inline", direct_inline))

    # Materialize short single-line list strings ONLY in inline-only cases (no real files and no declared paths)
    if not has_real_input_files and not declared_files:
        inline_entries.extend(short_single_line_list_strings)

    return declared_files, inline_entries


def _inspect_json_for_multi_paper(path: Path) -> Optional[List[Tuple[str, Dict[str, Any]]]]:
    """If a JSON file bundles >= 2 distinct papers, return [(sub_locator, paper_dict), ...]; else None."""
    try:
        data = read_json(path)
    except Exception:
        return None

    papers: List[Dict[str, Any]] = []
    if isinstance(data, list) and len(data) >= 2 and all(_is_paper_record_dict(x) for x in data):
        papers = data
    elif isinstance(data, dict):
        for key in ("documents", "papers", "materials", "articles", "sources"):
            val = data.get(key)
            if isinstance(val, list) and len(val) >= 2 and all(_is_paper_record_dict(x) for x in val):
                papers = val
                break

    if not papers:
        return None

    out: List[Tuple[str, Dict[str, Any]]] = []
    for idx, pdict in enumerate(papers, start=1):
        sid = str(pdict.get("source_id") or pdict.get("doc_id") or pdict.get("id") or f"item{idx:02d}")
        out.append((sid, pdict))
    return out


def _peek_json_source_id(path: Path) -> Optional[str]:
    """Read an explicit source_id/doc_id from a single-paper JSON material file if present."""
    try:
        data = read_json(path)
    except Exception:
        return None
    if not isinstance(data, dict):
        return None
    for container in (data, data.get("metadata"), data.get("article"), data.get("paper"), data.get("material")):
        if isinstance(container, dict):
            for k in ("source_id", "doc_id", "material_id"):
                v = container.get(k)
                if isinstance(v, str) and v.strip():
                    return v.strip()
    return None


def _assign_doc_id(preferred_source_id: Optional[str], fallback_idx: int, used_ids: Set[str]) -> str:
    """Assign a clean, unique doc_id preserving explicit source_id when safe."""
    if preferred_source_id:
        cand = preferred_source_id.strip()
        if not _SAFE_SOURCE_ID_RE.match(cand):
            cand = slugify_id(cand, max_len=40)
        if cand and cand not in used_ids:
            used_ids.add(cand)
            return cand
        if cand:
            suffix = 2
            while f"{cand}_{suffix}" in used_ids:
                suffix += 1
            final = f"{cand}_{suffix}"
            used_ids.add(final)
            return final
    base = f"doc{fallback_idx:02d}"
    while base in used_ids:
        fallback_idx += 1
        base = f"doc{fallback_idx:02d}"
    used_ids.add(base)
    return base


def bootstrap_case(input_dir: Path, work_dir: Path, output_dir: Path) -> Dict[str, Any]:
    """Discover all inputs polymorphically, write manifest.json, and save early partial result.json."""
    ensure_dir(work_dir)
    ensure_dir(output_dir)

    case_path = input_dir / "case.json"
    task_path = input_dir / "task.md"
    case_data: Dict[str, Any] = {}
    bootstrap_warnings: List[Dict[str, Any]] = []

    if case_path.exists():
        try:
            case_data = read_json(case_path)
        except Exception as exc:
            bootstrap_warnings.append(
                {
                    "scope": "case_bootstrap",
                    "category": "malformed_case_json",
                    "description": f"Failed to parse {case_path.name}: {exc}",
                    "handling": "Proceeded with directory scan and default case metadata.",
                    "source_locator": case_path.name,
                }
            )
    else:
        bootstrap_warnings.append(
            {
                "scope": "case_bootstrap",
                "category": "missing_case_json",
                "description": f"No case.json found in {input_dir}.",
                "handling": "Synthesized minimal manifest from discovered files.",
                "source_locator": str(input_dir),
            }
        )

    task_text = ""
    if task_path.exists():
        task_text = read_text(task_path)
    else:
        for alt_name in ("prompt.md", "instructions.md"):
            alt_path = input_dir / alt_name
            if alt_path.exists():
                task_path = alt_path
                task_text = read_text(alt_path)
                break

    case_id = str(case_data.get("case_id") or input_dir.name or "case_01")

    discovered: List[Dict[str, Any]] = []
    seen_paths: Set[Path] = set()
    manifest_paths_consumed: Set[Path] = set()
    missing_declared: List[str] = []
    inline_papers: List[Tuple[str, Dict[str, Any]]] = []

    # 0. Discover and parse any corpus-manifest.json files first
    corpus_manifest_refs: List[Dict[str, Any]] = []
    if input_dir.exists():
        for cm_path in sorted(input_dir.rglob("*.json")):
            if cm_path.name.lower() in CORPUS_MANIFEST_NAMES:
                try:
                    cm_data = read_json(cm_path)
                    refs, cm_inline = _collect_manifest_entries(cm_data, cm_path.parent)
                    if refs or cm_inline:
                        manifest_paths_consumed.add(cm_path.resolve())
                        corpus_manifest_refs.extend(refs)
                        for idx_in, p_obj in enumerate(cm_inline, start=1):
                            sid = str(p_obj.get("source_id") or p_obj.get("doc_id") or f"manifest_doc{idx_in:02d}")
                            inline_papers.append((f"{cm_path.name}#{sid}", p_obj))
                except Exception as exc:
                    bootstrap_warnings.append(
                        {
                            "scope": cm_path.name,
                            "category": "malformed_corpus_manifest",
                            "description": f"Failed to parse {cm_path.name}: {exc}",
                            "handling": "Fell back to direct file discovery.",
                            "source_locator": cm_path.name,
                        }
                    )

    # 1. Inspect declared files & inline entries in case.json
    case_declared_refs, case_inline = _collect_case_declarations(case_data, input_dir)
    inline_papers.extend(case_inline)

    # Combine declared refs (case.json first, then corpus-manifest.json)
    all_declared_refs = case_declared_refs + corpus_manifest_refs
    for decl in all_declared_refs:
        resolved = _resolve_input_ref(decl["raw_ref"], decl.get("base_dir", input_dir), input_dir)
        if resolved is None or not resolved.is_file():
            missing_declared.append(decl["raw_ref"])
            bootstrap_warnings.append(
                {
                    "scope": decl["raw_ref"],
                    "category": "missing_source_file",
                    "description": f"Declared source file '{decl['raw_ref']}' was not found under {input_dir}.",
                    "handling": "Logged as missing; remaining readable sources will still be processed.",
                    "source_locator": decl["raw_ref"],
                }
            )
            continue
        if resolved in manifest_paths_consumed:
            continue
        # If case.json pointed directly to a corpus-manifest-shaped JSON not named corpus-manifest.json
        if resolved.suffix.lower() == ".json" and resolved.name.lower() in CORPUS_MANIFEST_NAMES:
            manifest_paths_consumed.add(resolved)
            continue
        if resolved in seen_paths:
            # Merge richer metadata hint if earlier entry lacked one
            for existing in discovered:
                if existing["path"] == resolved and decl["hint"]:
                    merged_hint = dict(decl["hint"])
                    merged_hint.update(existing["hint"])
                    existing["hint"] = merged_hint
            continue
        seen_paths.add(resolved)
        discovered.append({"path": resolved, "hint": decl["hint"], "declared": True})

    # 2. Discover any undeclared readable source files in input_dir
    if input_dir.exists():
        for file_path in sorted(input_dir.rglob("*")):
            if not file_path.is_file():
                continue
            if any(part.startswith(".") for part in file_path.relative_to(input_dir).parts):
                continue
            if file_path.name.lower() in METADATA_ONLY_FILENAMES and file_path.parent == input_dir:
                continue
            resolved = file_path.resolve()
            if resolved in seen_paths or resolved in manifest_paths_consumed:
                continue
            if file_path.suffix.lower() in SUPPORTED_SOURCE_EXTS:
                seen_paths.add(resolved)
                discovered.append({"path": resolved, "hint": {}, "declared": False})

    # 3. Build isolated source inventory (splitting multi-paper JSON bundles & materializing inline passages)
    documents: List[Dict[str, Any]] = []
    used_doc_ids: Set[str] = set()
    seq_idx = 0

    for item in discovered:
        fpath: Path = item["path"]
        try:
            rel_path = fpath.relative_to(input_dir.resolve()).as_posix()
        except Exception:
            rel_path = fpath.name
        size_bytes = fpath.stat().st_size

        # Detect multi-paper JSON bundle (split cleanly to prevent cross-paper metadata leakage)
        if fpath.suffix.lower() == ".json" and size_bytes > 0:
            multi = _inspect_json_for_multi_paper(fpath)
            if multi:
                split_dir = ensure_dir(work_dir / "split_inputs")
                parent_hash = sha256_file(fpath)
                for sub_id, pdict in multi:
                    seq_idx += 1
                    bib_hint = _extract_case_bib_hint(pdict)
                    pref_sid = bib_hint.get("source_id") or sub_id
                    doc_id = _assign_doc_id(pref_sid, seq_idx, used_doc_ids)
                    mat_path = split_dir / f"{slugify_id(doc_id, max_len=40)}.json"
                    write_json_atomic(mat_path, pdict)
                    documents.append(
                        {
                            "doc_id": doc_id,
                            "source_id": pref_sid,
                            "filename": f"{fpath.name}#{sub_id}",
                            "rel_path": f"{rel_path}#{sub_id}",
                            "abs_path": str(mat_path.resolve()),
                            "ext": ".json",
                            "size_bytes": mat_path.stat().st_size,
                            "sha256": parent_hash,
                            "readable": True,
                            "declared_in_case": item["declared"],
                            "case_bib_hint": bib_hint,
                        }
                    )
                continue

        seq_idx += 1
        bib_hint = _extract_case_bib_hint(item["hint"])
        file_source_id = bib_hint.get("source_id")
        if not file_source_id and fpath.suffix.lower() == ".json" and size_bytes > 0:
            file_source_id = _peek_json_source_id(fpath)
            if file_source_id:
                bib_hint["source_id"] = file_source_id

        doc_id = _assign_doc_id(file_source_id, seq_idx, used_doc_ids)
        file_hash = sha256_file(fpath) if size_bytes > 0 else ""
        readable = size_bytes > 0
        if not readable:
            bootstrap_warnings.append(
                {
                    "scope": doc_id,
                    "category": "empty_source_file",
                    "description": f"Source file '{rel_path}' is 0 bytes.",
                    "handling": "Marked unreadable; excluded from claim extraction.",
                    "source_locator": rel_path,
                }
            )
        doc_record: Dict[str, Any] = {
            "doc_id": doc_id,
            "filename": fpath.name,
            "rel_path": rel_path,
            "abs_path": str(fpath),
            "ext": fpath.suffix.lower(),
            "size_bytes": size_bytes,
            "sha256": file_hash,
            "readable": readable,
            "declared_in_case": item["declared"],
            "case_bib_hint": bib_hint,
        }
        if file_source_id:
            doc_record["source_id"] = file_source_id
        documents.append(doc_record)

    # 4. Materialize any inline passages from case.json / corpus-manifest.json
    if inline_papers:
        inline_dir = ensure_dir(work_dir / "inline_inputs")
        case_hash = sha256_file(case_path) if case_path.exists() else sha256_text(str(case_data))
        for locator_label, payload_dict in inline_papers:
            seq_idx += 1
            bib_hint = _extract_case_bib_hint(payload_dict)
            pref_sid = bib_hint.get("source_id")
            doc_id = _assign_doc_id(pref_sid, seq_idx, used_doc_ids)
            mat_path = inline_dir / f"{slugify_id(doc_id, max_len=40)}.json"
            write_json_atomic(mat_path, payload_dict)
            doc_record = {
                "doc_id": doc_id,
                "filename": mat_path.name,
                "rel_path": locator_label,
                "abs_path": str(mat_path.resolve()),
                "ext": ".json",
                "size_bytes": mat_path.stat().st_size,
                "sha256": case_hash,
                "readable": True,
                "declared_in_case": True,
                "inline_from_case": True,
                "case_bib_hint": bib_hint,
            }
            if pref_sid:
                doc_record["source_id"] = pref_sid
            documents.append(doc_record)

    env_info = probe_environment()
    manifest = {
        "schema_version": SCHEMA_VERSION,
        "bootstrapped_at": utc_now_iso(),
        "generator": f"{GENERATOR_NAME}/{GENERATOR_VERSION}",
        "case_id": case_id,
        "input_dir": str(input_dir.resolve()) if input_dir.exists() else str(input_dir),
        "work_dir": str(work_dir.resolve()),
        "output_dir": str(output_dir.resolve()),
        "case_json_present": case_path.exists(),
        "task_md_present": bool(task_text),
        "task_excerpt": task_text[:4000],
        "corpus_manifests_parsed": [str(p.name) for p in sorted(manifest_paths_consumed)],
        "case_data": case_data,
        "documents": documents,
        "missing_declared_files": missing_declared,
        "environment": env_info,
        "bootstrap_warnings": bootstrap_warnings,
    }
    write_json_atomic(work_dir / "manifest.json", manifest)

    # Save early honest non-completed result.json checkpoint preserving all output_contract keys
    readable_docs = [d for d in documents if d.get("readable", True)]
    if not readable_docs:
        early_parse_status = "failed"
    elif (
        missing_declared
        or len(readable_docs) < len(documents)
        or any(w.get("category") in ("malformed_case_json", "malformed_corpus_manifest") for w in bootstrap_warnings)
    ):
        early_parse_status = "partial"
    else:
        early_parse_status = "ok"

    # Bootstrap checkpoint MUST NEVER be "completed"
    early_status = "partial" if readable_docs else "unverifiable"
    early_case_status = early_status
    early_reason = (
        f"Bootstrap discovered {len(documents)} source file(s); extraction and Nanopublication audit pending."
        if readable_docs
        else "No readable source documents discovered in input directory."
    )

    missing_information: List[Dict[str, Any]] = []
    for mf in missing_declared:
        missing_information.append(
            {
                "category": "missing_declared_file",
                "target": mf,
                "description": f"Declared source file '{mf}' was not found under input directory.",
                "action_needed": "Provide the missing file or continue with remaining readable sources.",
            }
        )
    for d in documents:
        if not d.get("readable", True):
            missing_information.append(
                {
                    "category": "empty_source_file",
                    "target": d["rel_path"],
                    "doc_id": d["doc_id"],
                    "description": f"Source file '{d['rel_path']}' is 0 bytes and unreadable.",
                    "action_needed": "Replace with a non-empty source file.",
                }
            )

    early_payload = {
        "case_id": case_id,
        "status": early_status,
        "case_status": early_case_status,
        "parse_status": early_parse_status,
        "status_reason": early_reason,
        "summary": early_reason,
        "nanopublications": [],
        "sources": [
            {
                "doc_id": d["doc_id"],
                "source_id": d.get("source_id", d["doc_id"]),
                "source_locator": d["rel_path"],
                "size_bytes": d["size_bytes"],
                "source_sha256": d["sha256"],
                "extraction_status": "pending",
                "title": d["case_bib_hint"].get("title", NOT_REPORTED),
                "authors": d["case_bib_hint"].get("authors", NOT_REPORTED),
                "year": d["case_bib_hint"].get("year", NOT_REPORTED),
                "identifier": d["case_bib_hint"].get("identifier", NOT_REPORTED),
            }
            for d in documents
        ],
        "missing_information": missing_information,
        "uncertainty": bootstrap_warnings,
        "change_records": [
            {
                "timestamp": utc_now_iso(),
                "action": "bootstrap_checkpoint",
                "target": "result.json",
                "reason": "Early non-completed checkpoint saved immediately after case discovery.",
                "details": f"Discovered {len(documents)} source document(s); parse_status={early_parse_status}.",
            }
        ],
        "artifacts": {},
    }
    contract_result = preserve_output_contract(case_data, early_payload, task_text=task_text)
    early_leaks = find_contract_placeholder_leaks(contract_result, case_data.get("output_contract"))
    for lk in early_leaks:
        missing_information.append(
            {
                "category": "unfilled_contract_field",
                "target": lk["field"],
                "reason": lk["reason"],
                "description": f"Output contract field '{lk['field']}' is pending population ({lk['reason']}).",
                "action_needed": "Supply a verified non-placeholder value via --contract-values before final export.",
            }
        )
    contract_result["missing_information"] = missing_information
    # Guarantee bootstrap checkpoint is never marked completed even if contract defaults tried to set it
    if contract_result.get("status") == "completed":
        contract_result["status"] = "partial"
    if contract_result.get("case_status") == "completed":
        contract_result["case_status"] = "partial"
    write_json_atomic(output_dir / "result.json", contract_result)
    return manifest


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Bootstrap Harbor case and save early partial checkpoint.")
    parser.add_argument("--input-dir", type=Path, default=Path("/input"), help="Case input directory.")
    parser.add_argument("--work-dir", type=Path, default=Path("/app/work"), help="Working directory.")
    parser.add_argument("--output-dir", type=Path, default=Path("/app/output"), help="Final output directory.")
    args = parser.parse_args(argv)

    manifest = bootstrap_case(args.input_dir, args.work_dir, args.output_dir)
    print(
        f"[bootstrap] case_id={manifest['case_id']} documents={len(manifest['documents'])} "
        f"warnings={len(manifest['bootstrap_warnings'])}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
