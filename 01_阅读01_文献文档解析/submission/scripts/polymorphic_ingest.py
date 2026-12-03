#!/usr/bin/env python3
"""Polymorphic scientific document discovery & non-PDF structured ingestion.

Handles multi-PDF corpora alongside non-PDF Harbor materials:
- corpus-manifest.json / material.json / primary-material.json / secondary-material.json
- JATS / PubMed XML (.xml, .nxml) preserving paragraph_id, <sub>/<sup>, <table-wrap>, <fig>, <ref-list>
- Markdown / plain text / LaTeX / HTML / DOCX (.md, .txt, .tex, .html, .docx)
- Inline text/document fields inside /input/case.json

Strict anti-fabrication rule:
Non-PDF sources ALWAYS set `page_pdf_index: None` and `printed_page_label: None`,
using honest `location_type` (`jats_paragraph_id`, `material_paragraph_id`,
`docx_paragraph_index`, `line_span`, `inline_case_field`) — NEVER inventing `p.1`.
"""

from __future__ import annotations

import html as html_mod
import json
import re
import sys
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

from _common import normalize_text, read_json, sha256_file, utc_now_iso

NON_PDF_EXTS = {".xml", ".nxml", ".md", ".txt", ".tex", ".html", ".htm", ".docx", ".json"}
MANIFEST_JSON_NAMES = {
    "corpus-manifest.json",
    "material.json",
    "primary-material.json",
    "secondary-material.json",
    "materials.json",
    "documents.json",
}
SKIP_FILENAMES = {
    "case.json",
    "task.md",
    "readme.md",
    "readme.txt",
    "result.json",
    "audit_report.json",
    "bootstrap_manifest.json",
}


def _strip_ns(tag: str) -> str:
    if "}" in tag:
        return tag.split("}", 1)[1]
    return tag


JATS_EMBEDDED_SKIP_TAGS = {"fn", "table-wrap", "fig", "caption"}
JATS_BLOCK_CHILD_TAGS = {"p", "title", "sec", "list-item", "td", "th", "tr", "div", "caption"}


def _xml_inline_text(elem: ET.Element, skip_tags: Optional[set] = None) -> str:
    """Serialize JATS/XML inline text preserving <sub>, <sup>, and <inline-formula>.

    When `skip_tags` is provided (e.g. {'fn', 'table-wrap', 'fig', 'caption'}), nested
    elements with those tags are omitted from the inline text while still preserving
    their trailing `.tail` text so surrounding prose is never truncated or duplicated.
    """
    parts: List[str] = []
    if elem.text:
        parts.append(elem.text)
    for child in elem:
        cname = _strip_ns(child.tag).lower()
        if skip_tags and cname in skip_tags:
            if child.tail:
                parts.append(child.tail)
            continue
        inner = _xml_inline_text(child, skip_tags=skip_tags).strip()
        if cname == "sub" and inner:
            parts.append(f"_{{{inner}}}")
        elif cname == "sup" and inner:
            parts.append(f"^{{{inner}}}")
        elif cname in ("inline-formula", "disp-formula"):
            tex = None
            for sub in child.iter():
                if _strip_ns(sub.tag).lower() == "tex-math" and (sub.text or "").strip():
                    tex = sub.text.strip()
                    break
            parts.append(f" {tex or inner} ")
        elif cname == "xref":
            parts.append(inner)
        elif cname in JATS_BLOCK_CHILD_TAGS:
            if inner:
                parts.append(f" {inner} ")
        else:
            if inner:
                parts.append(inner)
        if child.tail:
            parts.append(child.tail)
    return re.sub(r"\s+", " ", normalize_text("".join(parts))).strip()


def _matrix_to_gfm(matrix: List[List[str]]) -> str:
    if not matrix:
        return ""
    ncols = max((len(r) for r in matrix), default=0)
    if ncols == 0:
        return ""
    norm = [r + [""] * (ncols - len(r)) for r in matrix]
    def esc(cell: str) -> str:
        return str(cell or "").replace("|", "\\|").replace("\n", " ").strip()
    header = "| " + " | ".join(esc(c) for c in norm[0]) + " |"
    sep = "| " + " | ".join("---" for _ in range(ncols)) + " |"
    rows = ["| " + " | ".join(esc(c) for c in r) + " |" for r in norm[1:]]
    return "\n".join([header, sep] + rows)


def _matrix_to_html(matrix: List[List[str]]) -> str:
    if not matrix:
        return ""
    lines = ["<table>"]
    for idx, row in enumerate(matrix):
        tag = "th" if idx == 0 else "td"
        cells = "".join(f"<{tag}>{html_mod.escape(str(c or ''))}</{tag}>" for c in row)
        lines.append(f"  <tr>{cells}</tr>")
    lines.append("</table>")
    return "\n".join(lines)


def _looks_like_material_json(path: Path) -> bool:
    if path.name.lower() in MANIFEST_JSON_NAMES:
        return True
    if path.name.lower() in SKIP_FILENAMES:
        return False
    try:
        data = read_json(path)
    except Exception:
        return False
    if isinstance(data, dict):
        content_keys = {"paragraphs", "sections", "blocks", "documents", "materials", "text", "full_text", "content", "body", "abstract"}
        return bool(content_keys.intersection(data.keys()))
    if isinstance(data, list) and data and isinstance(data[0], dict):
        return any(k in data[0] for k in ("text", "paragraph_id", "content", "paragraphs", "sections", "path"))
    return False


MANIFEST_INDEX_NAMES = {
    "corpus-manifest.json",
    "manifest.json",
    "materials.json",
    "documents.json",
}
CONTENT_INDICATING_KEYS = (
    "paragraphs",
    "blocks",
    "text",
    "full_text",
    "content",
    "body",
    "sections",
    "abstract",
    "passage",
    "source_text",
    "document_text",
    "manuscript",
    "tables",
    "equations",
    "figures",
    "footnotes",
    "references",
)


def _has_inline_document_content(obj: Any) -> bool:
    """Return True if a JSON structure carries substantive inline prose/tables/sections."""
    if isinstance(obj, dict):
        for ck in CONTENT_INDICATING_KEYS:
            val = obj.get(ck)
            if isinstance(val, str) and len(val.strip()) >= 20:
                return True
            if isinstance(val, list) and len(val) > 0:
                return True
            if isinstance(val, dict) and len(val) > 0:
                return True
        for list_key in ("documents", "materials", "files", "sources", "entries", "items"):
            sub = obj.get(list_key)
            if isinstance(sub, list):
                for item in sub:
                    if isinstance(item, dict) and _has_inline_document_content(item):
                        return True
        return False
    if isinstance(obj, list):
        return any(isinstance(item, dict) and _has_inline_document_content(item) for item in obj)
    return False


def _collect_json_file_refs(obj: Any) -> List[str]:
    """Collect string values that look like corpus file references (PDF or supported non-PDF)."""
    refs: List[str] = []
    valid_exts = NON_PDF_EXTS | {".pdf"}

    def walk(node: Any) -> None:
        if isinstance(node, str):
            s = node.strip()
            low = s.lower()
            if s and any(low.endswith(ext) for ext in valid_exts):
                refs.append(s)
        elif isinstance(node, dict):
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for it in node:
                walk(it)

    walk(obj)
    return refs


def _is_corpus_manifest_index(path: Path, all_discovered_paths: Iterable[Path]) -> bool:
    """Return True if a JSON file is pure corpus index metadata referencing real corpus files.

    Generalizes PDF-only manifest filtering to multi-format and pure-JSON corpora
    (e.g. corpus-manifest.json indexing primary-material.json + secondary-material.json),
    preventing 0-block ghost documents while preserving manifests with inline prose.
    """
    try:
        rp = path.resolve()
    except Exception:
        rp = path
    try:
        data = read_json(rp)
    except Exception:
        return False
    if not isinstance(data, (dict, list)):
        return False

    # If it contains actual prose/paragraphs/sections/abstract/tables, it is NOT an index-only manifest
    if _has_inline_document_content(data):
        return False

    known_paths: set = set()
    known_names: set = set()
    for p in all_discovered_paths:
        try:
            kp = Path(p).resolve()
        except Exception:
            kp = Path(p)
        if kp != rp:
            known_paths.add(kp)
            known_names.add(kp.name.lower())

    refs = _collect_json_file_refs(data)
    resolved_ref_count = 0
    for ref_str in refs:
        cand = Path(ref_str)
        if cand.is_absolute():
            try:
                rc = cand.resolve()
            except Exception:
                rc = cand
            if rc != rp and (rc in known_paths or rc.is_file()):
                resolved_ref_count += 1
        else:
            rel_cand = rp.parent / cand
            try:
                rc = rel_cand.resolve()
            except Exception:
                rc = rel_cand
            if rc != rp and (rc in known_paths or rc.is_file() or cand.name.lower() in known_names):
                resolved_ref_count += 1

    if resolved_ref_count > 0:
        return True

    # Also filter metadata-only manifest files (zero inline prose) when real sibling corpus files exist
    if rp.name.lower() in MANIFEST_INDEX_NAMES and len(known_paths) > 0:
        return True

    return False


def discover_non_pdf_sources(
    case_path: Optional[Path],
    case_data: Optional[Dict[str, Any]],
    pdf_files: Sequence[Path],
) -> List[Dict[str, Any]]:
    """Discover non-PDF scientific files and inline text payloads cleanly."""
    found: List[Dict[str, Any]] = []
    seen_paths: set = set()
    walked_manifests: set = set()
    pdf_resolved = {p.resolve() for p in pdf_files if p.exists()}

    base_dirs: List[Path] = []
    if case_path and case_path.exists():
        base_dirs.append(case_path.parent)
    elif Path("/input").is_dir():
        base_dirs.append(Path("/input"))

    # Pre-scan real candidate corpus files so index manifests can be identified cleanly even on pure-JSON corpora
    all_discovered_paths: set = set(pdf_resolved)
    for bd in base_dirs:
        if not bd.is_dir():
            continue
        for fp in sorted(bd.rglob("*")):
            if not fp.is_file():
                continue
            if any(part.startswith(".") or part == "__pycache__" for part in fp.relative_to(bd).parts):
                continue
            if fp.name.lower() in SKIP_FILENAMES:
                continue
            ext = fp.suffix.lower()
            if ext == ".pdf":
                try:
                    all_discovered_paths.add(fp.resolve())
                except Exception:
                    all_discovered_paths.add(fp)
            elif ext in NON_PDF_EXTS:
                if ext == ".json" and not _looks_like_material_json(fp):
                    continue
                if ext == ".json" and fp.name.lower() in MANIFEST_INDEX_NAMES:
                    try:
                        if not _has_inline_document_content(read_json(fp)):
                            continue
                    except Exception:
                        continue
                try:
                    all_discovered_paths.add(fp.resolve())
                except Exception:
                    all_discovered_paths.add(fp)

    def register_file(p: Path, role: str = "material_file") -> None:
        try:
            rp = p.resolve()
        except Exception:
            rp = p
        if not rp.is_file() or rp in pdf_resolved or str(rp) in seen_paths:
            return
        if rp.name.lower() in SKIP_FILENAMES:
            return
        ext = rp.suffix.lower()
        if ext not in NON_PDF_EXTS:
            return
        if ext == ".json":
            if not _looks_like_material_json(rp):
                return
            if _is_corpus_manifest_index(rp, all_discovered_paths):
                if str(rp) not in walked_manifests:
                    walked_manifests.add(str(rp))
                    try:
                        walk_refs(read_json(rp), extra_dirs=(rp.parent,))
                    except Exception:
                        pass
                return
        seen_paths.add(str(rp))
        all_discovered_paths.add(rp)
        kind = {
            ".xml": "jats_xml",
            ".nxml": "jats_xml",
            ".json": "material_json",
            ".docx": "docx",
            ".md": "markdown",
            ".txt": "text",
            ".tex": "latex",
            ".html": "html",
            ".htm": "html",
        }.get(ext, "text")
        found.append({
            "kind": kind,
            "role": role,
            "name": rp.name,
            "path": str(rp),
            "size_bytes": rp.stat().st_size,
            "sha256": sha256_file(rp),
        })

    def walk_refs(obj: Any, extra_dirs: Sequence[Path] = ()) -> None:
        dirs = list(extra_dirs) + base_dirs
        if isinstance(obj, str):
            low = obj.lower()
            if any(low.endswith(ext) for ext in NON_PDF_EXTS):
                p = Path(obj)
                if p.is_absolute():
                    register_file(p, role="case_referenced")
                else:
                    for bd in dirs:
                        register_file(bd / p, role="case_referenced")
        elif isinstance(obj, dict):
            for v in obj.values():
                walk_refs(v, extra_dirs)
        elif isinstance(obj, list):
            for item in obj:
                walk_refs(item, extra_dirs)

    if isinstance(case_data, dict):
        walk_refs(case_data)

    for bd in base_dirs:
        if not bd.is_dir():
            continue
        # Prioritize standard Harbor material names first
        for mf in (
            "material.json",
            "primary-material.json",
            "secondary-material.json",
            "corpus-manifest.json",
        ):
            mp = bd / mf
            if mp.is_file():
                try:
                    rp_m = mp.resolve()
                except Exception:
                    rp_m = mp
                if str(rp_m) not in walked_manifests:
                    walked_manifests.add(str(rp_m))
                    try:
                        mdata = read_json(mp)
                        walk_refs(mdata, extra_dirs=(mp.parent,))
                    except Exception:
                        pass
                register_file(mp, role="harbor_material")
        for fp in sorted(bd.rglob("*")):
            if fp.is_file():
                # Skip hidden / cache dirs
                if any(part.startswith(".") or part == "__pycache__" for part in fp.relative_to(bd).parts):
                    continue
                register_file(fp, role="discovered_file")

    # Inline text fallback when case.json directly carries scientific content
    if isinstance(case_data, dict):
        primary_inline_keys = (
            "passage", "source_text", "document_text", "manuscript",
            "full_text", "text", "content", "paragraphs", "sections", "abstract",
        )
        aux_inline_keys = ("authors", "keywords", "tables", "equations", "figures", "footnotes", "references")
        inline_payload: Dict[str, Any] = {}
        has_primary_inline = False
        for k in primary_inline_keys:
            val = case_data.get(k)
            if isinstance(val, str) and len(val.strip()) >= 30:
                inline_payload[k] = val
                has_primary_inline = True
            elif isinstance(val, list) and len(val) > 0:
                inline_payload[k] = val
                has_primary_inline = True
            elif isinstance(val, dict) and k == "abstract" and len(val) > 0:
                inline_payload[k] = val
                has_primary_inline = True
        if has_primary_inline and not pdf_files and not found:
            for ak in aux_inline_keys:
                aval = case_data.get(ak)
                if aval:
                    inline_payload[ak] = aval
            found.append({
                "kind": "inline_case",
                "role": "inline_case_json",
                "name": case_path.name if case_path else "case.json",
                "path": str(case_path.resolve()) if case_path and case_path.exists() else None,
                "inline_data": inline_payload,
                "case_title": case_data.get("title") or case_data.get("paper_title"),
            })

    return found


def parse_jats_xml(xml_path: Path, doc_id: str) -> Dict[str, Any]:
    """Parse JATS / PubMed XML cleanly with paragraph_id anchors and page_pdf_index=None."""
    tree = ET.parse(str(xml_path))
    root = tree.getroot()

    title = None
    authors_list: List[str] = []
    affiliations: List[str] = []
    abstract_parts: List[str] = []
    abstract_para_records: List[Tuple[str, str]] = []
    keywords: List[str] = []

    abs_p_counter = 0
    for elem in root.iter():
        tag = _strip_ns(elem.tag).lower()
        if tag == "article-title" and not title:
            title = _xml_inline_text(elem, skip_tags=JATS_EMBEDDED_SKIP_TAGS)
        elif tag == "contrib" and elem.attrib.get("contrib-type", "author") == "author":
            surn = ""
            given = ""
            for ch in elem.iter():
                ct = _strip_ns(ch.tag).lower()
                if ct == "surname" and ch.text:
                    surn = ch.text.strip()
                elif ct == "given-names" and ch.text:
                    given = ch.text.strip()
            nm = f"{given} {surn}".strip()
            if nm:
                authors_list.append(nm)
        elif tag == "aff":
            t = _xml_inline_text(elem, skip_tags=JATS_EMBEDDED_SKIP_TAGS)
            if t and t not in affiliations:
                affiliations.append(t)
        elif tag == "abstract":
            abs_ps = [ch for ch in elem.iter() if _strip_ns(ch.tag).lower() == "p"]
            if abs_ps:
                local_parts: List[str] = []
                for ap in abs_ps:
                    pt = _xml_inline_text(ap, skip_tags=JATS_EMBEDDED_SKIP_TAGS)
                    if pt:
                        abs_p_counter += 1
                        apid = ap.attrib.get("id") or f"abstract_p{abs_p_counter}"
                        local_parts.append(pt)
                        abstract_para_records.append((apid, pt))
                if local_parts:
                    abstract_parts.append(" ".join(local_parts))
            else:
                t = _xml_inline_text(elem, skip_tags=JATS_EMBEDDED_SKIP_TAGS)
                if t:
                    abs_p_counter += 1
                    apid = elem.attrib.get("id") or f"abstract_p{abs_p_counter}"
                    abstract_parts.append(t)
                    abstract_para_records.append((apid, t))
        elif tag == "kwd":
            t = _xml_inline_text(elem)
            if t and t not in keywords:
                keywords.append(t)

    blocks: List[Dict[str, Any]] = []
    sections: List[Dict[str, Any]] = []
    tables: List[Dict[str, Any]] = []
    equations: List[Dict[str, Any]] = []
    figure_captions: List[Dict[str, Any]] = []
    footnotes: List[Dict[str, Any]] = []
    references: List[Dict[str, Any]] = []

    block_counter = 0
    sec_counter = 0
    tbl_counter = 0
    eq_counter = 0
    seen_tbl_elems: set = set()
    seen_fig_elems: set = set()
    seen_eq_elems: set = set()
    seen_fn_elems: set = set()

    def next_bid(prefix: str = "p") -> str:
        nonlocal block_counter
        block_counter += 1
        return f"{doc_id}_{prefix}{block_counter}"

    def add_block(
        text: str,
        role: str,
        paragraph_id: str,
        section_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        bid = next_bid("b")
        blk = {
            "block_id": bid,
            "doc_id": doc_id,
            "paragraph_id": paragraph_id,
            "page_pdf_index": None,
            "printed_page_label": None,
            "location_type": "jats_paragraph_id",
            "bbox": None,
            "column_index": -1,
            "band_index": 0,
            "role": role,
            "section_id": section_id,
            "text": text,
            "features": {"garble": {"garble_count": 0, "garble_ratio": 0.0, "is_garbled": False}},
        }
        blocks.append(blk)
        return blk

    for apid, aptxt in abstract_para_records:
        add_block(aptxt, "abstract", apid, section_id=None)

    def register_disp_formula(df: ET.Element, fallback_pid: str) -> None:
        nonlocal eq_counter
        if id(df) in seen_eq_elems:
            return
        seen_eq_elems.add(id(df))
        eq_lbl = None
        for sub in df:
            if _strip_ns(sub.tag).lower() == "label":
                eq_lbl = _xml_inline_text(sub)
        eq_txt = _xml_inline_text(df, skip_tags={"fn", "label"})
        if not eq_txt:
            eq_txt = _xml_inline_text(df, skip_tags={"fn"})
        if eq_txt:
            eq_counter += 1
            equations.append({
                "equation_id": f"{doc_id}_eq{eq_counter}",
                "doc_id": doc_id,
                "label": eq_lbl,
                "paragraph_id": df.attrib.get("id") or fallback_pid,
                "page_pdf_index": None,
                "printed_page_label": None,
                "location_type": "jats_paragraph_id",
                "bbox": None,
                "expression": eq_txt,
                "symbol_fidelity": "reported",
            })

    def register_table_wrap(tw: ET.Element) -> None:
        nonlocal tbl_counter
        if id(tw) in seen_tbl_elems:
            return
        seen_tbl_elems.add(id(tw))
        tbl_counter += 1
        _extract_jats_table(tw, doc_id, tbl_counter, tables)

    def register_fig(fig: ET.Element) -> None:
        if id(fig) in seen_fig_elems:
            return
        seen_fig_elems.add(id(fig))
        _extract_jats_fig(fig, doc_id, figure_captions)

    def extract_embedded_from_p(p_elem: ET.Element, fallback_pid: str) -> None:
        for sub in p_elem.iter():
            if sub is p_elem:
                continue
            stag = _strip_ns(sub.tag).lower()
            if stag == "disp-formula":
                register_disp_formula(sub, fallback_pid)
            elif stag == "table-wrap":
                register_table_wrap(sub)
            elif stag == "fig":
                register_fig(sub)

    def walk_sec(sec_elem: ET.Element, level: int, parent_id: Optional[str]) -> None:
        nonlocal sec_counter
        sec_counter += 1
        sid = f"{doc_id}_sec{sec_counter}"
        raw_sec_id = sec_elem.attrib.get("id") or f"sec{sec_counter}"
        heading = ""
        for ch in sec_elem:
            if _strip_ns(ch.tag).lower() == "title":
                heading = _xml_inline_text(ch, skip_tags=JATS_EMBEDDED_SKIP_TAGS)
                break
        if not heading:
            heading = raw_sec_id
        sec_block_ids: List[str] = []
        hb = add_block(heading, "heading", f"{raw_sec_id}_title", section_id=sid)
        sec_block_ids.append(hb["block_id"])

        sec_obj = {
            "section_id": sid,
            "doc_id": doc_id,
            "parent_id": parent_id,
            "level": level,
            "number": sec_elem.attrib.get("sec-type") or None,
            "heading": heading,
            "page_pdf_index": None,
            "page_span": [None, None],
            "location_type": "jats_paragraph_id",
            "start_anchor": {
                "doc_id": doc_id,
                "paragraph_id": f"{raw_sec_id}_title",
                "page_pdf_index": None,
                "location_type": "jats_paragraph_id",
                "block_id": hb["block_id"],
                "bbox": None,
            },
            "block_ids": sec_block_ids,
        }
        sections.append(sec_obj)

        p_idx = 0
        for ch in sec_elem:
            ctag = _strip_ns(ch.tag).lower()
            if ctag == "p":
                p_idx += 1
                pid = ch.attrib.get("id") or f"{raw_sec_id}_p{p_idx}"
                txt = _xml_inline_text(ch, skip_tags=JATS_EMBEDDED_SKIP_TAGS)
                if txt:
                    b = add_block(txt, "body", pid, section_id=sid)
                    sec_block_ids.append(b["block_id"])
                extract_embedded_from_p(ch, pid)
            elif ctag == "list":
                for li_idx, li in enumerate(ch, 1):
                    if _strip_ns(li.tag).lower() != "list-item":
                        continue
                    li_ps = [sub for sub in li if _strip_ns(sub.tag).lower() == "p"]
                    if li_ps:
                        for lp in li_ps:
                            p_idx += 1
                            pid = lp.attrib.get("id") or li.attrib.get("id") or f"{raw_sec_id}_li{li_idx}_p{p_idx}"
                            txt = _xml_inline_text(lp, skip_tags=JATS_EMBEDDED_SKIP_TAGS)
                            if txt:
                                b = add_block(txt, "body", pid, section_id=sid)
                                sec_block_ids.append(b["block_id"])
                            extract_embedded_from_p(lp, pid)
                    else:
                        p_idx += 1
                        pid = li.attrib.get("id") or f"{raw_sec_id}_li{li_idx}"
                        txt = _xml_inline_text(li, skip_tags=JATS_EMBEDDED_SKIP_TAGS)
                        if txt:
                            b = add_block(txt, "body", pid, section_id=sid)
                            sec_block_ids.append(b["block_id"])
            elif ctag == "disp-formula":
                register_disp_formula(ch, ch.attrib.get("id") or f"{raw_sec_id}_eq{eq_counter + 1}")
            elif ctag == "table-wrap":
                register_table_wrap(ch)
            elif ctag == "fig":
                register_fig(ch)
            elif ctag == "sec":
                walk_sec(ch, level + 1, sid)

    body = None
    for elem in root.iter():
        if _strip_ns(elem.tag).lower() == "body":
            body = elem
            break

    if body is not None:
        top_p_idx = 0
        for ch in body:
            ctag = _strip_ns(ch.tag).lower()
            if ctag == "sec":
                walk_sec(ch, 1, None)
            elif ctag == "p":
                top_p_idx += 1
                pid = ch.attrib.get("id") or f"body_p{top_p_idx}"
                txt = _xml_inline_text(ch, skip_tags=JATS_EMBEDDED_SKIP_TAGS)
                if txt:
                    add_block(txt, "body", pid)
                extract_embedded_from_p(ch, pid)
            elif ctag == "disp-formula":
                register_disp_formula(ch, ch.attrib.get("id") or f"body_eq{eq_counter + 1}")
            elif ctag == "table-wrap":
                register_table_wrap(ch)
            elif ctag == "fig":
                register_fig(ch)
    else:
        for ch in root:
            if _strip_ns(ch.tag).lower() == "sec":
                walk_sec(ch, 1, None)

    # Catch any floating tables/figs/equations outside <body> (e.g. <floats-group>) plus <fn> and <ref>
    for elem in root.iter():
        etag = _strip_ns(elem.tag).lower()
        if etag == "table-wrap":
            register_table_wrap(elem)
        elif etag == "fig":
            register_fig(elem)
        elif etag == "disp-formula":
            register_disp_formula(elem, elem.attrib.get("id") or f"float_eq{eq_counter + 1}")
        elif etag == "fn":
            if id(elem) in seen_fn_elems:
                continue
            seen_fn_elems.add(id(elem))
            for nested_fn in elem.iter():
                if nested_fn is not elem and _strip_ns(nested_fn.tag).lower() == "fn":
                    seen_fn_elems.add(id(nested_fn))
            t = _xml_inline_text(elem)
            if t:
                nested_p_ids = [
                    sub.attrib["id"]
                    for sub in elem.iter()
                    if _strip_ns(sub.tag).lower() == "p" and sub.attrib.get("id")
                ]
                fn_id = elem.attrib.get("id") or (nested_p_ids[0] if nested_p_ids else f"{doc_id}_fn{len(footnotes)+1}")
                fn_entry: Dict[str, Any] = {
                    "footnote_id": fn_id,
                    "paragraph_id": fn_id,
                    "doc_id": doc_id,
                    "page_pdf_index": None,
                    "printed_page_label": None,
                    "location_type": "jats_paragraph_id",
                    "text": t,
                }
                if nested_p_ids:
                    fn_entry["child_paragraph_ids"] = nested_p_ids
                footnotes.append(fn_entry)
        elif etag == "ref":
            t = _xml_inline_text(elem)
            if t:
                rid = elem.attrib.get("id") or f"{doc_id}_ref{len(references)+1}"
                references.append({
                    "ref_id": rid,
                    "paragraph_id": rid,
                    "doc_id": doc_id,
                    "page_pdf_index": None,
                    "printed_page_label": None,
                    "location_type": "jats_paragraph_id",
                    "text": t,
                })

    return _assemble_non_pdf_parsed(
        doc_id=doc_id,
        source_name=xml_path.name,
        source_path=str(xml_path.resolve()),
        source_kind="jats_xml",
        location_type="jats_paragraph_id",
        metadata={
            "title": title,
            "authors": ", ".join(authors_list) if authors_list else None,
            "affiliations": affiliations,
            "abstract": " ".join(abstract_parts) if abstract_parts else None,
            "keywords": keywords,
        },
        blocks=blocks,
        sections=sections,
        tables=tables,
        equations=equations,
        figure_captions=figure_captions,
        footnotes=footnotes,
        references=references,
    )


def _extract_jats_table(tw: ET.Element, doc_id: str, tbl_counter: int, out: List[Dict[str, Any]]) -> None:
    label = ""
    cap = ""
    cap_p_ids: List[str] = []
    matrix: List[List[str]] = []
    for ch in tw:
        ct = _strip_ns(ch.tag).lower()
        if ct == "label":
            label = _xml_inline_text(ch, skip_tags={"fn"})
        elif ct == "caption":
            cap = _xml_inline_text(ch, skip_tags={"fn"})
            for sub in ch.iter():
                if _strip_ns(sub.tag).lower() == "p" and sub.attrib.get("id"):
                    cap_p_ids.append(sub.attrib["id"])
    for tr in tw.iter():
        if _strip_ns(tr.tag).lower() == "tr":
            row: List[str] = []
            for cell in tr:
                if _strip_ns(cell.tag).lower() in ("th", "td"):
                    row.append(_xml_inline_text(cell, skip_tags={"fn"}))
            if row:
                matrix.append(row)
    full_cap = f"{label}. {cap}".strip(". ").strip() if (label or cap) else None
    tnum = None
    m_num = re.search(r"(\d+)", label or cap or "")
    if m_num:
        tnum = m_num.group(1)
    tbl_pid = tw.attrib.get("id") or (cap_p_ids[0] if cap_p_ids else f"table_wrap_{tbl_counter}")
    entry: Dict[str, Any] = {
        "table_id": f"{doc_id}_t{tbl_counter}",
        "doc_id": doc_id,
        "table_number": tnum,
        "paragraph_id": tbl_pid,
        "page_pdf_index": None,
        "printed_page_label": None,
        "location_type": "jats_paragraph_id",
        "bbox": None,
        "caption": full_cap,
        "row_count": len(matrix),
        "col_count": max((len(r) for r in matrix), default=0),
        "matrix": matrix,
        "markdown": _matrix_to_gfm(matrix),
        "html": _matrix_to_html(matrix),
        "extraction_mode": "xml_structured",
        "requires_visual_or_ocr_verification": False,
    }
    if cap_p_ids:
        entry["caption_paragraph_ids"] = cap_p_ids
    out.append(entry)


def _extract_jats_fig(fig: ET.Element, doc_id: str, out: List[Dict[str, Any]]) -> None:
    label = ""
    cap = ""
    cap_p_ids: List[str] = []
    for ch in fig:
        ct = _strip_ns(ch.tag).lower()
        if ct == "label":
            label = _xml_inline_text(ch, skip_tags={"fn"})
        elif ct == "caption":
            cap = _xml_inline_text(ch, skip_tags={"fn"})
            for sub in ch.iter():
                if _strip_ns(sub.tag).lower() == "p" and sub.attrib.get("id"):
                    cap_p_ids.append(sub.attrib["id"])
    full = f"{label}. {cap}".strip(". ").strip()
    if full:
        fid = fig.attrib.get("id") or (cap_p_ids[0] if cap_p_ids else f"{doc_id}_fig{len(out)+1}")
        entry: Dict[str, Any] = {
            "figure_id": fid,
            "paragraph_id": fid,
            "doc_id": doc_id,
            "page_pdf_index": None,
            "printed_page_label": None,
            "location_type": "jats_paragraph_id",
            "caption": full,
            "text": full,
        }
        if cap_p_ids:
            entry["caption_paragraph_ids"] = cap_p_ids
        out.append(entry)


def parse_material_json(json_path: Path, doc_id: str) -> Dict[str, Any]:
    """Parse Harbor material.json / corpus-manifest.json preserving paragraph_id with page=None."""
    data = read_json(json_path)
    return _parse_structured_material_dict(
        data=data,
        doc_id=doc_id,
        source_name=json_path.name,
        source_path=str(json_path.resolve()),
        source_kind="material_json",
        location_type="material_paragraph_id",
    )


def _parse_structured_material_dict(
    data: Any,
    doc_id: str,
    source_name: str,
    source_path: Optional[str],
    source_kind: str,
    location_type: str,
    fallback_title: Optional[str] = None,
) -> Dict[str, Any]:
    blocks: List[Dict[str, Any]] = []
    sections: List[Dict[str, Any]] = []
    tables: List[Dict[str, Any]] = []
    equations: List[Dict[str, Any]] = []
    figure_captions: List[Dict[str, Any]] = []
    footnotes: List[Dict[str, Any]] = []
    references: List[Dict[str, Any]] = []
    meta: Dict[str, Any] = {
        "title": fallback_title,
        "authors": None,
        "affiliations": [],
        "abstract": None,
        "keywords": [],
    }

    b_idx = 0

    def add_blk(text: str, role: str, pid: str, sec_id: Optional[str] = None) -> Dict[str, Any]:
        nonlocal b_idx
        b_idx += 1
        blk = {
            "block_id": f"{doc_id}_b{b_idx}",
            "doc_id": doc_id,
            "paragraph_id": pid,
            "page_pdf_index": None,
            "printed_page_label": None,
            "location_type": location_type,
            "bbox": None,
            "column_index": -1,
            "band_index": 0,
            "role": role,
            "section_id": sec_id,
            "text": normalize_text(text).strip(),
            "features": {"garble": {"garble_count": 0, "garble_ratio": 0.0, "is_garbled": False}},
        }
        blocks.append(blk)
        return blk

    def ingest_section(
        sec: Dict[str, Any],
        si: int,
        prefix: str,
        level: int = 1,
        parent_id: Optional[str] = None,
    ) -> None:
        sid = f"{doc_id}_{prefix}sec{si}"
        heading = str(sec.get("heading") or sec.get("title") or sec.get("name") or f"Section {si}").strip()
        spid = str(sec.get("section_id") or sec.get("id") or f"{prefix}sec{si}")
        hb = add_blk(heading, "heading", spid, sec_id=sid)
        s_bids = [hb["block_id"]]
        sec_paras = sec.get("paragraphs") or sec.get("blocks")
        if isinstance(sec_paras, list) and len(sec_paras) > 0:
            for pi, p in enumerate(sec_paras, 1):
                if isinstance(p, dict):
                    pt = str(p.get("text") or p.get("content") or "").strip()
                    ppid = str(p.get("paragraph_id") or p.get("id") or f"{spid}_p{pi}")
                else:
                    pt = str(p).strip()
                    ppid = f"{spid}_p{pi}"
                if pt:
                    s_bids.append(add_blk(pt, "body", ppid, sec_id=sid)["block_id"])
        else:
            raw_sec_text = sec.get("text") or sec.get("content") or sec.get("body")
            if isinstance(raw_sec_text, str) and raw_sec_text.strip():
                for pi, para in enumerate([x.strip() for x in re.split(r"\n\s*\n", raw_sec_text.strip()) if x.strip()], 1):
                    s_bids.append(add_blk(para, "body", f"{spid}_p{pi}", sec_id=sid)["block_id"])
        sections.append({
            "section_id": sid,
            "doc_id": doc_id,
            "parent_id": parent_id,
            "level": int(sec.get("level", level) or level),
            "number": sec.get("number"),
            "heading": heading,
            "page_pdf_index": None,
            "page_span": [None, None],
            "location_type": location_type,
            "start_anchor": {
                "doc_id": doc_id,
                "paragraph_id": spid,
                "page_pdf_index": None,
                "location_type": location_type,
                "block_id": hb["block_id"],
                "bbox": None,
            },
            "block_ids": s_bids,
        })
        sub_secs = sec.get("subsections") or sec.get("sections")
        if isinstance(sub_secs, list):
            for ssi, sub_s in enumerate(sub_secs, 1):
                if isinstance(sub_s, dict):
                    ingest_section(sub_s, ssi, prefix=f"{prefix}s{si}_", level=level + 1, parent_id=sid)

    def ingest_obj(obj: Dict[str, Any], prefix: str = "") -> None:
        if not meta["title"] and isinstance(obj.get("title"), str):
            meta["title"] = obj["title"].strip()
        if not meta["authors"] and obj.get("authors"):
            a = obj["authors"]
            meta["authors"] = ", ".join(a) if isinstance(a, list) else str(a)
        if isinstance(obj.get("keywords"), list) and not meta["keywords"]:
            meta["keywords"] = [str(x) for x in obj["keywords"]]

        # Abstract (supports str, dict, or list of paragraphs; preserves BOTH abstract and sections[])
        abs_val = obj.get("abstract")
        if abs_val:
            abs_texts: List[str] = []
            if isinstance(abs_val, str) and abs_val.strip():
                abs_paras = [x.strip() for x in re.split(r"\n\s*\n", abs_val.strip()) if x.strip()]
                for ai, ap in enumerate(abs_paras, 1):
                    apid = f"{prefix}abstract" if len(abs_paras) == 1 else f"{prefix}abstract_p{ai}"
                    add_blk(ap, "abstract", apid)
                    abs_texts.append(ap)
            elif isinstance(abs_val, dict):
                if isinstance(abs_val.get("paragraphs"), list):
                    for ai, ap in enumerate(abs_val["paragraphs"], 1):
                        pt = str(ap.get("text") or ap.get("content") or "").strip() if isinstance(ap, dict) else str(ap).strip()
                        apid = (str(ap.get("paragraph_id") or ap.get("id")) if isinstance(ap, dict) and (ap.get("paragraph_id") or ap.get("id")) else f"{prefix}abstract_p{ai}")
                        if pt:
                            add_blk(pt, "abstract", apid)
                            abs_texts.append(pt)
                else:
                    pt = str(abs_val.get("text") or abs_val.get("content") or "").strip()
                    apid = str(abs_val.get("paragraph_id") or abs_val.get("id") or f"{prefix}abstract")
                    if pt:
                        add_blk(pt, "abstract", apid)
                        abs_texts.append(pt)
            elif isinstance(abs_val, list):
                for ai, ap in enumerate(abs_val, 1):
                    if isinstance(ap, dict):
                        pt = str(ap.get("text") or ap.get("content") or "").strip()
                        apid = str(ap.get("paragraph_id") or ap.get("id") or f"{prefix}abstract_p{ai}")
                    else:
                        pt = str(ap).strip()
                        apid = f"{prefix}abstract_p{ai}"
                    if pt:
                        add_blk(pt, "abstract", apid)
                        abs_texts.append(pt)
            if abs_texts and not meta["abstract"]:
                meta["abstract"] = "\n\n".join(abs_texts)

        # Nested documents inside a corpus manifest
        if isinstance(obj.get("documents"), list):
            for di, subdoc in enumerate(obj["documents"], 1):
                if isinstance(subdoc, dict):
                    ingest_obj(subdoc, prefix=f"{prefix}d{di}_")

        # Sections list
        if isinstance(obj.get("sections"), list):
            for si, sec in enumerate(obj["sections"], 1):
                if isinstance(sec, dict):
                    ingest_section(sec, si, prefix=prefix, level=1, parent_id=None)

        # Top-level paragraphs/blocks
        for pkey in ("paragraphs", "blocks"):
            plist = obj.get(pkey)
            if isinstance(plist, list):
                for pi, p in enumerate(plist, 1):
                    if isinstance(p, dict):
                        pt = str(p.get("text") or p.get("content") or "").strip()
                        ppid = str(p.get("paragraph_id") or p.get("id") or f"{prefix}p{pi}")
                        prole = str(p.get("role") or "body")
                    else:
                        pt = str(p).strip()
                        ppid = f"{prefix}p{pi}"
                        prole = "body"
                    if pt:
                        add_blk(pt, prole, ppid)

        # Top-level plain text fields
        for tkey in ("passage", "source_text", "document_text", "manuscript", "full_text", "text", "content", "body"):
            val = obj.get(tkey)
            if isinstance(val, str) and len(val.strip()) >= 10:
                paras = [x.strip() for x in re.split(r"\n\s*\n", val.strip()) if x.strip()]
                for pi, para in enumerate(paras, 1):
                    add_blk(para, "body", f"{prefix}{tkey}_p{pi}")

        # Tables
        if isinstance(obj.get("tables"), list):
            for ti, t in enumerate(obj["tables"], 1):
                if isinstance(t, dict):
                    mat = t.get("matrix") or t.get("rows") or []
                    if isinstance(mat, list):
                        norm_mat = [[str(c) for c in r] for r in mat if isinstance(r, list)]
                    else:
                        norm_mat = []
                    tables.append({
                        "table_id": str(t.get("table_id") or f"{doc_id}_{prefix}t{ti}"),
                        "doc_id": doc_id,
                        "table_number": t.get("table_number"),
                        "paragraph_id": str(t.get("paragraph_id") or t.get("id") or f"{prefix}table_{ti}"),
                        "page_pdf_index": None,
                        "printed_page_label": None,
                        "location_type": location_type,
                        "bbox": None,
                        "caption": t.get("caption"),
                        "row_count": len(norm_mat),
                        "col_count": max((len(r) for r in norm_mat), default=0),
                        "matrix": norm_mat,
                        "markdown": t.get("markdown") or _matrix_to_gfm(norm_mat),
                        "html": _matrix_to_html(norm_mat),
                        "extraction_mode": "structured_json",
                        "requires_visual_or_ocr_verification": False,
                    })

        # Equations
        if isinstance(obj.get("equations"), list):
            for ei, eq in enumerate(obj["equations"], 1):
                if isinstance(eq, dict):
                    expr = str(eq.get("expression") or eq.get("latex") or eq.get("text") or "").strip()
                    epid = str(eq.get("paragraph_id") or eq.get("id") or f"{prefix}eq_{ei}")
                    elbl = eq.get("label")
                else:
                    expr = str(eq).strip()
                    epid = f"{prefix}eq_{ei}"
                    elbl = None
                if expr:
                    equations.append({
                        "equation_id": (eq.get("equation_id") if isinstance(eq, dict) else None) or f"{doc_id}_{prefix}eq{ei}",
                        "doc_id": doc_id,
                        "label": elbl,
                        "paragraph_id": epid,
                        "page_pdf_index": None,
                        "printed_page_label": None,
                        "location_type": location_type,
                        "bbox": None,
                        "expression": expr,
                        "symbol_fidelity": "reported",
                    })

        # Figures / footnotes / references
        if isinstance(obj.get("figures"), list):
            for fi, f in enumerate(obj["figures"], 1):
                cap = (f.get("caption") or f.get("text")) if isinstance(f, dict) else str(f)
                if cap:
                    fid = (f.get("id") if isinstance(f, dict) else None) or f"{doc_id}_{prefix}fig{fi}"
                    fpid = (f.get("paragraph_id") if isinstance(f, dict) else None) or fid
                    figure_captions.append({
                        "figure_id": fid,
                        "paragraph_id": fpid,
                        "doc_id": doc_id,
                        "page_pdf_index": None,
                        "printed_page_label": None,
                        "location_type": location_type,
                        "caption": str(cap),
                        "text": str(cap),
                    })
        if isinstance(obj.get("footnotes"), list):
            for fni, fn in enumerate(obj["footnotes"], 1):
                ftxt = (fn.get("text") or fn.get("content")) if isinstance(fn, dict) else str(fn)
                if ftxt:
                    fnid = (fn.get("footnote_id") or fn.get("id")) if isinstance(fn, dict) else None
                    fnid = fnid or f"{doc_id}_{prefix}fn{fni}"
                    fnpid = (fn.get("paragraph_id") if isinstance(fn, dict) else None) or fnid
                    footnotes.append({
                        "footnote_id": fnid,
                        "paragraph_id": fnpid,
                        "doc_id": doc_id,
                        "page_pdf_index": None,
                        "printed_page_label": None,
                        "location_type": location_type,
                        "text": str(ftxt),
                    })
        if isinstance(obj.get("references"), list):
            for ri, r in enumerate(obj["references"], 1):
                txt = (r.get("text") or r.get("citation") or json.dumps(r, ensure_ascii=False)) if isinstance(r, dict) else str(r)
                if txt:
                    rid = (r.get("ref_id") or r.get("id")) if isinstance(r, dict) else None
                    rid = rid or f"{doc_id}_{prefix}ref{ri}"
                    references.append({
                        "ref_id": rid,
                        "paragraph_id": rid,
                        "doc_id": doc_id,
                        "page_pdf_index": None,
                        "printed_page_label": None,
                        "location_type": location_type,
                        "text": str(txt),
                    })

    if isinstance(data, dict):
        ingest_obj(data)
    elif isinstance(data, list):
        ingest_obj({"paragraphs": data})

    return _assemble_non_pdf_parsed(
        doc_id=doc_id,
        source_name=source_name,
        source_path=source_path,
        source_kind=source_kind,
        location_type=location_type,
        metadata=meta,
        blocks=blocks,
        sections=sections,
        tables=tables,
        equations=equations,
        figure_captions=figure_captions,
        footnotes=footnotes,
        references=references,
    )


def parse_docx_file(docx_path: Path, doc_id: str) -> Dict[str, Any]:
    """Parse .docx via python-docx or zero-dep stdlib zipfile+XML fallback (page=None)."""
    blocks: List[Dict[str, Any]] = []
    sections: List[Dict[str, Any]] = []
    tables: List[Dict[str, Any]] = []
    title: Optional[str] = None

    p_idx = 0
    s_idx = 0
    t_idx = 0

    try:
        import docx as python_docx  # type: ignore
        doc = python_docx.Document(str(docx_path))
        cur_sec: Optional[Dict[str, Any]] = None
        for p in doc.paragraphs:
            txt = normalize_text(p.text).strip()
            if not txt:
                continue
            p_idx += 1
            pid = f"docx_p{p_idx}"
            style_name = (p.style.name or "").lower() if p.style else ""
            is_heading = style_name.startswith("heading") or style_name == "title"
            if style_name == "title" and not title:
                title = txt
            bid = f"{doc_id}_b{p_idx}"
            blk = {
                "block_id": bid,
                "doc_id": doc_id,
                "paragraph_id": pid,
                "page_pdf_index": None,
                "printed_page_label": None,
                "location_type": "docx_paragraph_index",
                "bbox": None,
                "column_index": -1,
                "band_index": 0,
                "role": "heading" if is_heading else "body",
                "text": txt,
                "features": {"garble": {"garble_count": 0, "garble_ratio": 0.0, "is_garbled": False}},
            }
            blocks.append(blk)
            if is_heading:
                s_idx += 1
                m_lvl = re.search(r"(\d+)", style_name)
                lvl = int(m_lvl.group(1)) if m_lvl else 1
                cur_sec = {
                    "section_id": f"{doc_id}_sec{s_idx}",
                    "doc_id": doc_id,
                    "parent_id": None,
                    "level": lvl,
                    "number": None,
                    "heading": txt,
                    "page_pdf_index": None,
                    "page_span": [None, None],
                    "location_type": "docx_paragraph_index",
                    "start_anchor": {"doc_id": doc_id, "paragraph_id": pid, "page_pdf_index": None, "location_type": "docx_paragraph_index", "block_id": bid, "bbox": None},
                    "block_ids": [bid],
                }
                sections.append(cur_sec)
            elif cur_sec is not None:
                cur_sec["block_ids"].append(bid)

        for tbl in doc.tables:
            t_idx += 1
            mat = [[normalize_text(cell.text).strip() for cell in row.cells] for row in tbl.rows]
            tables.append({
                "table_id": f"{doc_id}_t{t_idx}",
                "doc_id": doc_id,
                "table_number": str(t_idx),
                "paragraph_id": f"docx_table_{t_idx}",
                "page_pdf_index": None,
                "printed_page_label": None,
                "location_type": "docx_paragraph_index",
                "bbox": None,
                "caption": None,
                "row_count": len(mat),
                "col_count": max((len(r) for r in mat), default=0),
                "matrix": mat,
                "markdown": _matrix_to_gfm(mat),
                "html": _matrix_to_html(mat),
                "extraction_mode": "docx_xml",
                "requires_visual_or_ocr_verification": False,
            })
    except Exception:
        # Pure stdlib fallback
        with zipfile.ZipFile(str(docx_path), "r") as zf:
            xml_bytes = zf.read("word/document.xml")
        root = ET.fromstring(xml_bytes)
        for p in root.iter():
            if _strip_ns(p.tag) == "p":
                txt = normalize_text("".join(p.itertext())).strip()
                if not txt:
                    continue
                p_idx += 1
                blocks.append({
                    "block_id": f"{doc_id}_b{p_idx}",
                    "doc_id": doc_id,
                    "paragraph_id": f"docx_p{p_idx}",
                    "page_pdf_index": None,
                    "printed_page_label": None,
                    "location_type": "docx_paragraph_index",
                    "bbox": None,
                    "column_index": -1,
                    "band_index": 0,
                    "role": "body",
                    "text": txt,
                    "features": {"garble": {"garble_count": 0, "garble_ratio": 0.0, "is_garbled": False}},
                })

    if not title and blocks:
        title = blocks[0]["text"][:180]
    return _assemble_non_pdf_parsed(
        doc_id=doc_id,
        source_name=docx_path.name,
        source_path=str(docx_path.resolve()),
        source_kind="docx",
        location_type="docx_paragraph_index",
        metadata={"title": title, "authors": None, "affiliations": [], "abstract": None, "keywords": []},
        blocks=blocks,
        sections=sections,
        tables=tables,
        equations=[],
        figure_captions=[],
        footnotes=[],
        references=[],
    )


def parse_text_or_markdown_file(file_path: Path, doc_id: str, source_kind: str) -> Dict[str, Any]:
    """Parse .md, .txt, .tex, or .html into structured blocks/sections/tables with line_span anchors."""
    raw = file_path.read_text(encoding="utf-8", errors="replace")
    if source_kind == "html":
        raw = re.sub(r"<(script|style)[^>]*>.*?</\1>", "", raw, flags=re.DOTALL | re.IGNORECASE)
        raw = re.sub(r"</?(?:p|div|br|h[1-6]|li|tr)[^>]*>", "\n", raw, flags=re.IGNORECASE)
        raw = html_mod.unescape(re.sub(r"<[^>]+>", " ", raw))

    lines = raw.splitlines()
    blocks: List[Dict[str, Any]] = []
    sections: List[Dict[str, Any]] = []
    tables: List[Dict[str, Any]] = []
    equations: List[Dict[str, Any]] = []
    title: Optional[str] = None

    b_idx = 0
    s_idx = 0
    t_idx = 0
    cur_sec: Optional[Dict[str, Any]] = None

    i = 0
    while i < len(lines):
        ln = lines[i]
        stripped = ln.strip()
        if not stripped:
            i += 1
            continue

        # Markdown / LaTeX heading
        m_md = re.match(r"^(#{1,6})\s+(.+)$", stripped)
        m_tex = re.match(r"^\\(sub)*section\*?\{(.+?)\}", stripped)
        if m_md or m_tex:
            lvl = len(m_md.group(1)) if m_md else (1 + (len(m_tex.group(1) or "") // 3))
            heading = (m_md.group(2) if m_md else m_tex.group(2)).strip()
            b_idx += 1
            s_idx += 1
            bid = f"{doc_id}_b{b_idx}"
            pid = f"line_{i+1}_{i+1}"
            if lvl == 1 and not title:
                title = heading
            blocks.append({
                "block_id": bid,
                "doc_id": doc_id,
                "paragraph_id": pid,
                "line_span": [i + 1, i + 1],
                "page_pdf_index": None,
                "printed_page_label": None,
                "location_type": "line_span",
                "bbox": None,
                "column_index": -1,
                "band_index": 0,
                "role": "heading",
                "text": heading,
                "features": {"garble": {"garble_count": 0, "garble_ratio": 0.0, "is_garbled": False}},
            })
            cur_sec = {
                "section_id": f"{doc_id}_sec{s_idx}",
                "doc_id": doc_id,
                "parent_id": None,
                "level": lvl,
                "number": None,
                "heading": heading,
                "page_pdf_index": None,
                "page_span": [None, None],
                "location_type": "line_span",
                "start_anchor": {"doc_id": doc_id, "line_span": [i + 1, i + 1], "page_pdf_index": None, "location_type": "line_span", "block_id": bid, "bbox": None},
                "block_ids": [bid],
            }
            sections.append(cur_sec)
            i += 1
            continue

        # GFM table block
        if "|" in stripped and i + 1 < len(lines) and re.match(r"^\s*\|?[\s:\-|\+]+\|?\s*$", lines[i + 1]):
            start_ln = i + 1
            t_rows: List[List[str]] = []
            while i < len(lines) and "|" in lines[i]:
                row_str = lines[i].strip().strip("|")
                if not re.match(r"^[\s:\-|]+$", row_str):
                    t_rows.append([c.strip() for c in row_str.split("|")])
                i += 1
            if t_rows:
                t_idx += 1
                tables.append({
                    "table_id": f"{doc_id}_t{t_idx}",
                    "doc_id": doc_id,
                    "table_number": str(t_idx),
                    "paragraph_id": f"line_{start_ln}_{i}",
                    "line_span": [start_ln, i],
                    "page_pdf_index": None,
                    "printed_page_label": None,
                    "location_type": "line_span",
                    "bbox": None,
                    "caption": None,
                    "row_count": len(t_rows),
                    "col_count": max(len(r) for r in t_rows),
                    "matrix": t_rows,
                    "markdown": _matrix_to_gfm(t_rows),
                    "html": _matrix_to_html(t_rows),
                    "extraction_mode": "markdown_table",
                    "requires_visual_or_ocr_verification": False,
                })
            continue

        # Paragraph accumulation
        start_ln = i + 1
        p_lines = [stripped]
        i += 1
        while i < len(lines) and lines[i].strip():
            nxt = lines[i].strip()
            if re.match(r"^(#{1,6})\s+", nxt) or re.match(r"^\\(sub)*section\*?\{", nxt):
                break
            p_lines.append(nxt)
            i += 1
        end_ln = i
        para = normalize_text(" ".join(p_lines)).strip()
        if para:
            b_idx += 1
            bid = f"{doc_id}_b{b_idx}"
            blocks.append({
                "block_id": bid,
                "doc_id": doc_id,
                "paragraph_id": f"line_{start_ln}_{end_ln}",
                "line_span": [start_ln, end_ln],
                "page_pdf_index": None,
                "printed_page_label": None,
                "location_type": "line_span",
                "bbox": None,
                "column_index": -1,
                "band_index": 0,
                "role": "body",
                "text": para,
                "features": {"garble": {"garble_count": 0, "garble_ratio": 0.0, "is_garbled": False}},
            })
            if cur_sec is not None:
                cur_sec["block_ids"].append(bid)

    if not title and blocks:
        title = blocks[0]["text"][:160]
    return _assemble_non_pdf_parsed(
        doc_id=doc_id,
        source_name=file_path.name,
        source_path=str(file_path.resolve()),
        source_kind=source_kind,
        location_type="line_span",
        metadata={"title": title, "authors": None, "affiliations": [], "abstract": None, "keywords": []},
        blocks=blocks,
        sections=sections,
        tables=tables,
        equations=equations,
        figure_captions=[],
        footnotes=[],
        references=[],
    )


def _assemble_non_pdf_parsed(
    doc_id: str,
    source_name: str,
    source_path: Optional[str],
    source_kind: str,
    location_type: str,
    metadata: Dict[str, Any],
    blocks: List[Dict[str, Any]],
    sections: List[Dict[str, Any]],
    tables: List[Dict[str, Any]],
    equations: List[Dict[str, Any]],
    figure_captions: List[Dict[str, Any]],
    footnotes: List[Dict[str, Any]],
    references: List[Dict[str, Any]],
) -> Dict[str, Any]:
    md_lines: List[str] = []
    if metadata.get("title"):
        md_lines.append(f"# {metadata['title']}\n")
    md_lines.append(f"<!-- doc_id={doc_id} source={source_name} kind={source_kind} location_type={location_type} page=null -->\n")
    if metadata.get("authors"):
        md_lines.append(f"**Authors**: {metadata['authors']}\n")
    abs_blocks = [b for b in blocks if b.get("role") == "abstract"]
    if metadata.get("abstract"):
        if abs_blocks:
            a0 = abs_blocks[0].get("paragraph_id") or abs_blocks[0].get("block_id")
            md_lines.append(f"## Abstract `[{doc_id}|{a0}|page=null]`\n\n{metadata['abstract']}\n")
        else:
            md_lines.append(f"## Abstract\n\n{metadata['abstract']}\n")

    for b in blocks:
        if b.get("role") == "abstract":
            continue
        anchor = b.get("paragraph_id") or b.get("block_id")
        if b.get("role") == "heading":
            md_lines.append(f"\n## {b['text']} `[{doc_id}|{anchor}|page=null]`\n")
        else:
            md_lines.append(f"{b['text']} `[{doc_id}|{anchor}|page=null]`\n")

    if tables:
        md_lines.append("\n## Extracted Tables\n")
        for t in tables:
            cap = t.get("caption") or t.get("table_id")
            md_lines.append(f"\n### {cap} `[{doc_id}|{t.get('paragraph_id') or t['table_id']}|page=null]`\n")
            if t.get("markdown"):
                md_lines.append(t["markdown"] + "\n")

    if references:
        md_lines.append("\n## References\n")
        for r in references:
            md_lines.append(f"- {r['text']} `[{doc_id}|{r.get('ref_id')}|page=null]`")

    parsed_doc = {
        "schema_version": "1.1.0",
        "created_at": utc_now_iso(),
        "doc_id": doc_id,
        "source_pdf": {
            "pdf_name": source_name,
            "pdf_path": source_path,
            "source_kind": source_kind,
            "location_type": location_type,
            "backend_used": f"polymorphic_{source_kind}",
            "page_count": 0,
            "has_pdf_pages": False,
        },
        "metadata": metadata,
        "pages": [],
        "blocks": blocks,
        "sections": sections,
        "tables": tables,
        "stitched_tables": [],
        "missing_table_segments": [],
        "equations": equations,
        "figure_captions": figure_captions,
        "table_captions": [],
        "footnotes": footnotes,
        "references": references,
        "running_elements": [],
        "stitched_paragraphs": [],
        "ocr_pages": [],
    }
    return {
        "parsed_document": parsed_doc,
        "parsed_markdown": "\n".join(md_lines).strip() + "\n",
        "tables_document": {
            "schema_version": "1.1.0",
            "backend_used": f"polymorphic_{source_kind}",
            "table_count": len(tables),
            "stitched_table_count": 0,
            "image_only_table_count": 0,
            "tables": tables,
            "stitched_tables": [],
        },
        "triage": {
            "readable": True,
            "source_kind": source_kind,
            "location_type": location_type,
            "pdf_name": source_name,
            "pdf_path": source_path,
            "page_count": 0,
            "has_pdf_pages": False,
            "backend_used": f"polymorphic_{source_kind}",
            "pages": [],
            "summary": {
                "document_class": f"non_pdf_{source_kind}",
                "classification_counts": {},
                "needs_ocr_pages": [],
                "garbled_pages": [],
                "large_document_mode": False,
            },
        },
    }


def parse_non_pdf_source(source_spec: Dict[str, Any], doc_id: str) -> Dict[str, Any]:
    """Dispatch a discovered non-PDF source spec to the appropriate structured parser."""
    kind = source_spec.get("kind", "text")
    if kind == "inline_case":
        return _parse_structured_material_dict(
            data=source_spec.get("inline_data") or {},
            doc_id=doc_id,
            source_name=source_spec.get("name") or "case.json",
            source_path=source_spec.get("path"),
            source_kind="inline_case",
            location_type="inline_case_field",
            fallback_title=source_spec.get("case_title"),
        )
    p = Path(source_spec["path"])
    if kind == "jats_xml":
        return parse_jats_xml(p, doc_id)
    if kind == "material_json":
        return parse_material_json(p, doc_id)
    if kind == "docx":
        return parse_docx_file(p, doc_id)
    return parse_text_or_markdown_file(p, doc_id, source_kind=kind)


def merge_parsed_documents(doc_entries: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Merge multiple parsed documents (multi-PDF and/or non-PDF) into one unified deliverable."""
    if not doc_entries:
        return {}
    if len(doc_entries) == 1:
        only = doc_entries[0]
        pdoc = dict(only["parsed_document"])
        pdoc["documents"] = [only["doc_summary"]]
        return {
            "parsed_document": pdoc,
            "parsed_markdown": only["parsed_markdown"],
            "tables_document": only["tables_document"],
            "documents": [only["doc_summary"]],
        }

    merged_blocks: List[Dict[str, Any]] = []
    merged_sections: List[Dict[str, Any]] = []
    merged_tables: List[Dict[str, Any]] = []
    merged_stitched_tables: List[Dict[str, Any]] = []
    merged_missing_tables: List[Dict[str, Any]] = []
    merged_equations: List[Dict[str, Any]] = []
    merged_fig_caps: List[Dict[str, Any]] = []
    merged_tab_caps: List[Dict[str, Any]] = []
    merged_footnotes: List[Dict[str, Any]] = []
    merged_refs: List[Dict[str, Any]] = []
    merged_running: List[Dict[str, Any]] = []
    merged_stitched_paras: List[Dict[str, Any]] = []
    merged_ocr_pages: List[Dict[str, Any]] = []
    merged_pages: List[Dict[str, Any]] = []
    doc_summaries: List[Dict[str, Any]] = []
    md_parts: List[str] = []

    for entry in doc_entries:
        did = entry["doc_id"]
        pd = entry["parsed_document"]
        doc_summaries.append(entry["doc_summary"])

        def tag_list(items: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
            out = []
            for it in items:
                if isinstance(it, dict):
                    cp = dict(it)
                    cp.setdefault("doc_id", did)
                    out.append(cp)
            return out

        merged_pages.extend(tag_list(pd.get("pages", [])))
        merged_blocks.extend(tag_list(pd.get("blocks", [])))
        merged_sections.extend(tag_list(pd.get("sections", [])))
        merged_tables.extend(tag_list(pd.get("tables", [])))
        merged_stitched_tables.extend(tag_list(pd.get("stitched_tables", [])))
        merged_missing_tables.extend(tag_list(pd.get("missing_table_segments", [])))
        merged_equations.extend(tag_list(pd.get("equations", [])))
        merged_fig_caps.extend(tag_list(pd.get("figure_captions", [])))
        merged_tab_caps.extend(tag_list(pd.get("table_captions", [])))
        merged_footnotes.extend(tag_list(pd.get("footnotes", [])))
        merged_refs.extend(tag_list(pd.get("references", [])))
        merged_running.extend(tag_list(pd.get("running_elements", [])))
        merged_stitched_paras.extend(tag_list(pd.get("stitched_paragraphs", [])))
        merged_ocr_pages.extend(tag_list(pd.get("ocr_pages", [])))

        src_name = entry["doc_summary"].get("name") or did
        md_parts.append(f"<!-- ===== DOCUMENT {did}: {src_name} ===== -->\n" + entry["parsed_markdown"].strip())

    first_pd = doc_entries[0]["parsed_document"]
    merged_doc = {
        "schema_version": "1.1.0",
        "created_at": utc_now_iso(),
        "multi_document": True,
        "document_count": len(doc_entries),
        "documents": doc_summaries,
        "source_pdf": first_pd.get("source_pdf", {}),
        "metadata": first_pd.get("metadata", {}),
        "pages": merged_pages,
        "blocks": merged_blocks,
        "sections": merged_sections,
        "tables": merged_tables,
        "stitched_tables": merged_stitched_tables,
        "missing_table_segments": merged_missing_tables,
        "equations": merged_equations,
        "figure_captions": merged_fig_caps,
        "table_captions": merged_tab_caps,
        "footnotes": merged_footnotes,
        "references": merged_refs,
        "running_elements": merged_running,
        "stitched_paragraphs": merged_stitched_paras,
        "ocr_pages": merged_ocr_pages,
    }
    merged_tables_doc = {
        "schema_version": "1.1.0",
        "backend_used": "multi_document",
        "table_count": len(merged_tables),
        "stitched_table_count": len(merged_stitched_tables),
        "image_only_table_count": sum(1 for t in merged_tables if t.get("extraction_mode") == "image_only"),
        "missing_table_segment_count": len(merged_missing_tables),
        "tables": merged_tables,
        "stitched_tables": merged_stitched_tables,
        "missing_table_segments": merged_missing_tables,
    }
    return {
        "parsed_document": merged_doc,
        "parsed_markdown": "\n\n---\n\n".join(md_parts) + "\n",
        "tables_document": merged_tables_doc,
        "documents": doc_summaries,
    }
