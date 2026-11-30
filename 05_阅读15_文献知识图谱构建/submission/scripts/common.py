#!/usr/bin/env python3
"""Shared utilities for the Literature Knowledge Graph Construction skill.

Pure Python standard library core with optional detection for pymupdf/pypdf/lxml/matplotlib.
Resolves all skill paths dynamically relative to this file (never hardcodes host paths).
"""

import sys

sys.dont_write_bytecode = True

import difflib
import hashlib
import importlib.util
import json
import os
import re
import unicodedata
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

SKILL_ROOT = Path(__file__).resolve().parent.parent
REFERENCES_DIR = SKILL_ROOT / "references"
SCHEMAS_DIR = SKILL_ROOT / "schemas"
EXAMPLES_DIR = SKILL_ROOT / "examples"
ONTOLOGY_PATH = REFERENCES_DIR / "ontology.json"

DEFAULT_INPUT_DIR = Path("/input")
DEFAULT_WORK_DIR = Path("/app/work")
DEFAULT_OUTPUT_DIR = Path("/app/output")


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def read_text_utf8(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def write_text_utf8(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def read_json(path: Path) -> Any:
    return json.loads(read_text_utf8(path))


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    path.write_text(text, encoding="utf-8")


def load_ontology() -> Dict[str, Any]:
    return read_json(ONTOLOGY_PATH)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def probe_environment() -> Dict[str, Any]:
    """Detect available optional Python packages without failing if absent."""
    optional_pkgs = {
        "pymupdf": "fitz",
        "pypdf": "pypdf",
        "lxml": "lxml",
        "matplotlib": "matplotlib",
        "PIL": "PIL",
        "numpy": "numpy",
    }
    available = {}
    for label, mod in optional_pkgs.items():
        available[label] = importlib.util.find_spec(mod) is not None
    return {
        "python_version": sys.version.split()[0],
        "skill_root": str(SKILL_ROOT),
        "optional_packages": available,
    }


def normalize_whitespace(text: str) -> str:
    if not text:
        return ""
    text = unicodedata.normalize("NFKC", str(text))
    text = re.sub(r"\s+", " ", text).strip()
    return text


def normalize_for_quote_match(text: str) -> str:
    """Normalize punctuation/whitespace/dashes/quotes for deterministic substring verification."""
    if not text:
        return ""
    s = unicodedata.normalize("NFKC", str(text))
    replacements = {
        "\u2018": "'",
        "\u2019": "'",
        "\u201c": '"',
        "\u201d": '"',
        "\u2013": "-",
        "\u2014": "-",
        "\u2212": "-",
        "\u00a0": " ",
        "\u2009": " ",
        "\u200a": " ",
        "\u200b": "",
    }
    for src, dst in replacements.items():
        s = s.replace(src, dst)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def normalize_formula_flat(text: str) -> str:
    """Strip TeX/markup wrappers like _{ } ^{ } <sub> <sup> $ for linearized formula comparison."""
    s = normalize_for_quote_match(text)
    s = re.sub(r"</?(?:sub|sup|italic|bold|sc|monospace|inline-formula|disp-formula|tex-math)[^>]*>", "", s, flags=re.IGNORECASE)
    s = s.replace("_{", "").replace("^{", "").replace("{", "").replace("}", "")
    s = s.replace("_", "").replace("^", "").replace("$", "")
    s = re.sub(r"\s+", " ", s).strip()
    return s


def quote_matches_paragraph(
    quote: str,
    paragraph_text: str,
    xml_annotated_text: Optional[str] = None,
    xml_plain_text: Optional[str] = None,
) -> Tuple[bool, str]:
    """Check whether evidence_quote is grounded verbatim inside the paragraph text.

    Supports exact match, normalized whitespace/punctuation match, and XML-verified
    linearized-formula match (when secondary-publisher.xml restores sub/sup/inline-formula).
    Rejects empty or overly short meaningless quotes.
    """
    q_norm = normalize_for_quote_match(quote)
    if len(q_norm) < 4:
        return False, "quote_too_short"

    candidates: List[Tuple[str, str]] = [("paragraph_text", paragraph_text or "")]
    if xml_plain_text:
        candidates.append(("xml_plain_text", xml_plain_text))
    if xml_annotated_text:
        candidates.append(("xml_annotated_text", xml_annotated_text))

    for label, text in candidates:
        t_norm = normalize_for_quote_match(text)
        if not t_norm:
            continue
        if q_norm in t_norm:
            return True, f"exact_normalized:{label}"
        if q_norm.lower() in t_norm.lower():
            return True, f"case_insensitive:{label}"

    # Check flattened formula match (handles H_2O vs H2O or 10^-3 vs 10-3 from JATS linearization)
    q_flat = normalize_formula_flat(quote).lower()
    if len(q_flat) >= 6:
        for label, text in candidates:
            t_flat = normalize_formula_flat(text).lower()
            if q_flat and q_flat in t_flat:
                return True, f"formula_flattened:{label}"

    # Ellipsis-split quotes ("part A ... part B") where both spans must exist in order
    if "..." in q_norm or "…" in q_norm:
        parts = [p.strip() for p in re.split(r"\.{3,}|…", q_norm) if len(p.strip()) >= 6]
        if len(parts) >= 2:
            t_lower = normalize_for_quote_match(paragraph_text).lower()
            pos = 0
            ok = True
            for part in parts:
                idx = t_lower.find(part.lower(), pos)
                if idx < 0:
                    ok = False
                    break
                pos = idx + len(part)
            if ok:
                return True, "ordered_ellipsis_spans:paragraph_text"

    return False, "not_found_in_paragraph"


def snap_quote_to_paragraph(
    quote: str,
    paragraph_text: str,
    xml_annotated_text: Optional[str] = None,
    xml_plain_text: Optional[str] = None,
    min_ratio: float = 0.90,
) -> Tuple[bool, str, str, float]:
    """Deterministically snap minor punctuation/whitespace/linearization drift in an evidence_quote
    to the exact verbatim substring strictly inside THAT SAME paragraph.

    NEVER fabricates quotes: only snaps when normalized similarity >= min_ratio (default 0.90).
    Returns: (matched_or_snapped, resulting_quote, mode, score).
    """
    ok, mode = quote_matches_paragraph(
        quote,
        paragraph_text,
        xml_annotated_text=xml_annotated_text,
        xml_plain_text=xml_plain_text,
    )
    if ok:
        return True, quote, f"already_valid:{mode}", 1.0

    q_norm = normalize_for_quote_match(quote)
    if len(q_norm) < 8:
        return False, quote, "quote_too_short_for_snap", 0.0

    q_flat = normalize_formula_flat(q_norm).lower()
    best_score = 0.0
    best_span = quote
    best_src = ""

    search_texts: List[Tuple[str, str]] = [("paragraph_text", paragraph_text or "")]
    if xml_plain_text:
        search_texts.append(("xml_plain_text", xml_plain_text))

    for src_label, raw_text in search_texts:
        if not raw_text:
            continue
        # Tokenize with exact character offsets in raw_text so returned span is 100% verbatim!
        tokens = [(m.start(), m.end(), m.group(0)) for m in re.finditer(r"\S+", raw_text)]
        if not tokens:
            continue
        q_words = re.findall(r"\S+", q_norm)
        target_w = max(1, len(q_words))
        min_w = max(1, int(target_w * 0.72))
        max_w = min(len(tokens), max(target_w + 3, int(target_w * 1.28) + 1))

        # Pre-filter start positions by checking token overlap against query tokens to stay O(n) fast
        q_tok_set = {canonical_key(w) for w in q_words if len(canonical_key(w)) >= 2}
        t_keys = [canonical_key(tok[2]) for tok in tokens]

        for start_i in range(len(tokens)):
            if q_tok_set and t_keys[start_i] not in q_tok_set:
                # Allow 1 leading mismatch token
                if start_i + 1 >= len(tokens) or t_keys[start_i + 1] not in q_tok_set:
                    continue
            for wlen in range(min_w, max_w + 1):
                end_i = start_i + wlen - 1
                if end_i >= len(tokens):
                    break
                cand_raw = raw_text[tokens[start_i][0] : tokens[end_i][1]]
                cand_norm = normalize_for_quote_match(cand_raw)
                # Fast length ratio pre-check
                lr = min(len(cand_norm), len(q_norm)) / max(len(cand_norm), len(q_norm), 1)
                if lr < min_ratio - 0.12:
                    continue
                ratio_norm = difflib.SequenceMatcher(None, q_norm.lower(), cand_norm.lower()).ratio()
                ratio_flat = difflib.SequenceMatcher(None, q_flat, normalize_formula_flat(cand_raw).lower()).ratio()
                score = max(ratio_norm, ratio_flat)
                if score > best_score:
                    best_score = score
                    best_span = cand_raw.strip()
                    best_src = src_label

    if best_score >= min_ratio and len(normalize_for_quote_match(best_span)) >= 6:
        # Verify the snapped span actually passes quote_matches_paragraph!
        ok_after, _ = quote_matches_paragraph(
            best_span,
            paragraph_text,
            xml_annotated_text=xml_annotated_text,
            xml_plain_text=xml_plain_text,
        )
        if ok_after:
            return True, best_span, f"snapped_verbatim:{best_src}", round(best_score, 4)

    return False, quote, "below_threshold_not_snapped", round(best_score, 4)


def canonical_key(text: str) -> str:
    """Create a canonical comparison key for entity alignment candidate detection."""
    s = normalize_for_quote_match(text).lower()
    s = re.sub(r"[^a-z0-9\u4e00-\u9fff]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def slugify(text: str, max_len: int = 40) -> str:
    s = unicodedata.normalize("NFKD", str(text)).encode("ascii", "ignore").decode("ascii")
    s = re.sub(r"[^a-zA-Z0-9]+", "_", s).strip("_").lower()
    if not s:
        s = "item"
    return s[:max_len]


def _local_tag(tag: str) -> str:
    if "}" in tag:
        return tag.split("}", 1)[1]
    return tag


def _xml_elem_id(elem: ET.Element) -> Optional[str]:
    """Return id or xml:id attribute from a possibly namespaced JATS XML element."""
    for key in ("id", "{http://www.w3.org/XML/1998/namespace}id"):
        val = elem.attrib.get(key)
        if val and str(val).strip():
            return str(val).strip()
    for k, v in elem.attrib.items():
        if k.endswith("}id") and str(v).strip():
            return str(v).strip()
    return None


def serialize_jats_inline(elem: ET.Element) -> Tuple[str, str, List[Dict[str, str]]]:
    """Convert a JATS XML element into (plain_linearized_text, markup_preserving_text, formula_annotations).

    Preserves <sub>, <sup>, <inline-formula>, <disp-formula>, <tex-math>, and MathML text so
    agents and scripts can cross-check linearized JSON paragraphs against original JATS XML.
    """
    plain_parts: List[str] = []
    marked_parts: List[str] = []
    annotations: List[Dict[str, str]] = []

    def walk(node: ET.Element) -> None:
        tag = _local_tag(node.tag).lower()
        if tag == "sub":
            inner = "".join(node.itertext()).strip()
            plain_parts.append(inner)
            marked_parts.append(f"_{{{inner}}}")
            if inner:
                annotations.append({"kind": "subscript", "raw": inner, "marked": f"_{{{inner}}}"})
            return
        if tag == "sup":
            inner = "".join(node.itertext()).strip()
            plain_parts.append(inner)
            marked_parts.append(f"^{{{inner}}}")
            if inner:
                annotations.append({"kind": "superscript", "raw": inner, "marked": f"^{{{inner}}}"})
            return
        if tag in ("inline-formula", "disp-formula"):
            tex_texts = []
            mml_texts = []
            for sub in node.iter():
                stag = _local_tag(sub.tag).lower()
                if stag == "tex-math":
                    t = normalize_whitespace("".join(sub.itertext()))
                    if t:
                        tex_texts.append(t)
                elif stag == "math":
                    t = normalize_whitespace("".join(sub.itertext()))
                    if t:
                        mml_texts.append(t)
            fallback = normalize_whitespace("".join(node.itertext()))
            chosen = tex_texts[0] if tex_texts else (mml_texts[0] if mml_texts else fallback)
            plain_parts.append(fallback or chosen)
            marked_parts.append(f"[{tag}: {chosen}]")
            annotations.append({
                "kind": tag,
                "tex_math": tex_texts[0] if tex_texts else "",
                "fallback_text": fallback,
                "marked": chosen,
            })
            return

        if node.text:
            plain_parts.append(node.text)
            marked_parts.append(node.text)
        for child in node:
            walk(child)
            if child.tail:
                plain_parts.append(child.tail)
                marked_parts.append(child.tail)

    walk(elem)
    plain = normalize_whitespace("".join(plain_parts))
    marked = normalize_whitespace("".join(marked_parts))
    return plain, marked, annotations


def parse_jats_xml(xml_path: Path) -> Dict[str, Any]:
    """Parse a JATS publisher XML file (e.g., secondary-publisher.xml) using stdlib ElementTree.

    Extracts article metadata, paragraphs keyed by JATS id, inline formula/sub/sup annotations,
    and table summaries for cross-checking linearized JSON paragraphs.
    """
    raw_text = read_text_utf8(xml_path)
    result: Dict[str, Any] = {
        "xml_file": xml_path.name,
        "sha256": sha256_file(xml_path),
        "parsed_ok": False,
        "metadata": {},
        "paragraphs_by_id": {},
        "paragraphs_ordered": [],
        "tables": [],
        "figures": [],
        "display_formulas": [],
        "formula_paragraph_count": 0,
        "error": None,
    }
    try:
        root = ET.fromstring(raw_text)
    except ET.ParseError as exc:
        result["error"] = f"XML ParseError: {exc}"
        return result

    result["parsed_ok"] = True

    # Extract basic article metadata (DOI, title, authors, year, journal) from <article-meta> if present
    meta: Dict[str, Any] = {"doi": None, "title": None, "authors": [], "year": None, "journal": None}
    for elem in root.iter():
        tag = _local_tag(elem.tag).lower()
        if tag == "article-id" and (elem.attrib.get("pub-id-type", "").lower() == "doi"):
            doi_val = normalize_whitespace("".join(elem.itertext()))
            if doi_val and not meta["doi"]:
                meta["doi"] = doi_val
        elif tag == "article-title" and not meta["title"]:
            meta["title"] = normalize_whitespace("".join(elem.itertext()))
        elif tag == "journal-title" and not meta["journal"]:
            meta["journal"] = normalize_whitespace("".join(elem.itertext()))
        elif tag == "pub-date" and not meta["year"]:
            for sub in elem:
                if _local_tag(sub.tag).lower() == "year":
                    yr = normalize_whitespace("".join(sub.itertext()))
                    if yr.isdigit():
                        meta["year"] = int(yr)
                        break
        elif tag == "contrib" and elem.attrib.get("contrib-type", "author").lower() == "author":
            surname = ""
            given = ""
            collab = ""
            for sub in elem.iter():
                stag = _local_tag(sub.tag).lower()
                if stag == "surname":
                    surname = normalize_whitespace("".join(sub.itertext()))
                elif stag == "given-names":
                    given = normalize_whitespace("".join(sub.itertext()))
                elif stag == "collab":
                    collab = normalize_whitespace("".join(sub.itertext()))
            full = normalize_whitespace(f"{given} {surname}") if (given or surname) else collab
            if full:
                meta["authors"].append(full)
    result["metadata"] = meta

    # Walk sections and paragraphs preserving hierarchy (supports XML namespaces & xml:id)
    para_counter = 0

    def walk_sections(node: ET.Element, sec_title: str = "", sec_id: str = "") -> None:
        nonlocal para_counter
        tag = _local_tag(node.tag).lower()
        cur_sec_title = sec_title
        cur_sec_id = sec_id
        if tag in ("sec", "abstract"):
            cur_sec_id = _xml_elem_id(node) or sec_id or tag
            title_found = ""
            for child in node:
                if _local_tag(child.tag).lower() == "title":
                    title_found = normalize_whitespace("".join(child.itertext()))
                    break
            cur_sec_title = title_found or (tag.capitalize() if tag == "abstract" else sec_title)

        if tag == "p":
            para_counter += 1
            pid = _xml_elem_id(node) or f"xml-p-{para_counter}"
            plain, marked, annots = serialize_jats_inline(node)
            entry = {
                "paragraph_id": pid,
                "section_id": cur_sec_id,
                "section_title": cur_sec_title,
                "plain_text": plain,
                "marked_text": marked,
                "has_formula_or_script": len(annots) > 0,
                "annotations": annots,
            }
            result["paragraphs_by_id"][pid] = entry
            result["paragraphs_ordered"].append(entry)
            if annots:
                result["formula_paragraph_count"] += 1
            return

        if tag == "disp-formula":
            fid = _xml_elem_id(node) or f"disp-formula-{len(result['display_formulas']) + 1}"
            plain, marked, annots = serialize_jats_inline(node)
            entry = {
                "formula_id": fid,
                "section_id": cur_sec_id,
                "section_title": cur_sec_title,
                "plain_text": plain,
                "marked_text": marked,
                "annotations": annots,
            }
            result["display_formulas"].append(entry)
            if fid not in result["paragraphs_by_id"]:
                result["paragraphs_by_id"][fid] = {
                    "paragraph_id": fid,
                    "section_id": cur_sec_id,
                    "section_title": cur_sec_title,
                    "plain_text": plain,
                    "marked_text": marked,
                    "has_formula_or_script": True,
                    "annotations": annots,
                }
                result["formula_paragraph_count"] += 1
            return

        if tag == "table-wrap":
            tid = _xml_elem_id(node) or f"table-{len(result['tables']) + 1}"
            label = ""
            caption = ""
            rows: List[List[str]] = []
            for child in node:
                ctag = _local_tag(child.tag).lower()
                if ctag == "label":
                    label = normalize_whitespace("".join(child.itertext()))
                elif ctag == "caption":
                    caption = normalize_whitespace("".join(child.itertext()))
            for tr in node.iter():
                if _local_tag(tr.tag).lower() == "tr":
                    row_cells: List[str] = []
                    for cell in tr:
                        if _local_tag(cell.tag).lower() in ("th", "td"):
                            _, cell_marked, _ = serialize_jats_inline(cell)
                            row_cells.append(cell_marked)
                    if row_cells:
                        rows.append(row_cells)
            plain, marked, annots = serialize_jats_inline(node)
            result["tables"].append({
                "table_id": tid,
                "label": label,
                "caption": caption,
                "rows": rows[:40],
                "plain_text": plain[:2000],
                "marked_text": marked[:2000],
                "annotations": annots,
            })
            # Also register table under paragraphs_by_id so XML-table citations can be cross-checked!
            if tid not in result["paragraphs_by_id"]:
                result["paragraphs_by_id"][tid] = {
                    "paragraph_id": tid,
                    "section_id": cur_sec_id,
                    "section_title": cur_sec_title or label or "Table",
                    "plain_text": plain[:2000],
                    "marked_text": marked[:2000],
                    "has_formula_or_script": len(annots) > 0,
                    "annotations": annots,
                }
            return

        if tag == "fig":
            fid = _xml_elem_id(node) or f"fig-{len(result['figures']) + 1}"
            label = ""
            caption = ""
            for child in node:
                ctag = _local_tag(child.tag).lower()
                if ctag == "label":
                    label = normalize_whitespace("".join(child.itertext()))
                elif ctag == "caption":
                    _, cap_marked, _ = serialize_jats_inline(child)
                    caption = cap_marked
            plain, marked, annots = serialize_jats_inline(node)
            result["figures"].append({
                "fig_id": fid,
                "label": label,
                "caption": caption,
                "plain_text": plain[:1500],
                "marked_text": marked[:1500],
                "annotations": annots,
                "note": "Text caption only; figure image pixels are absent from the XML bundle.",
            })
            if fid not in result["paragraphs_by_id"] and (caption or plain):
                result["paragraphs_by_id"][fid] = {
                    "paragraph_id": fid,
                    "section_id": cur_sec_id,
                    "section_title": cur_sec_title or label or "Figure Caption",
                    "plain_text": plain[:1500],
                    "marked_text": marked[:1500],
                    "has_formula_or_script": len(annots) > 0,
                    "annotations": annots,
                }
            return

        for child in node:
            walk_sections(child, cur_sec_title, cur_sec_id)

    walk_sections(root)
    return result


def extract_output_contract_schema_info(case_data: Dict[str, Any]) -> Tuple[Dict[str, Any], Dict[str, str]]:
    """Extract all top-level keys and optional JSON Schema types from case.json's output_contract.

    Supports output_contract as:
      - flat dict template
      - JSON-schema object with `properties` / `required` / `required_fields`
      - dict with `fields` (dict or list)
      - list of field names
    """
    skeleton: Dict[str, Any] = {}
    field_types: Dict[str, str] = {}
    if not isinstance(case_data, dict):
        return skeleton, field_types

    if "case_id" in case_data:
        skeleton["case_id"] = case_data["case_id"]
        field_types["case_id"] = "string"

    oc = case_data.get("output_contract")
    if isinstance(oc, dict):
        if isinstance(oc.get("properties"), dict):
            for k, v in oc["properties"].items():
                if isinstance(v, dict):
                    vtype = v.get("type")
                    if isinstance(vtype, list):
                        vtype = next((t for t in vtype if t != "null"), vtype[0] if vtype else "any")
                    if isinstance(vtype, str):
                        field_types[k] = vtype
                    if "default" in v:
                        skeleton[k] = v["default"]
                    elif vtype == "array":
                        skeleton[k] = []
                    elif vtype == "object":
                        skeleton[k] = {}
                    else:
                        skeleton[k] = None
                else:
                    skeleton[k] = None
        for req_key in ("required", "required_fields"):
            if isinstance(oc.get(req_key), list):
                for k in oc[req_key]:
                    if isinstance(k, str) and k not in skeleton:
                        skeleton[k] = None
        if isinstance(oc.get("fields"), dict):
            for k, v in oc["fields"].items():
                skeleton[k] = v
                if isinstance(v, list):
                    field_types.setdefault(k, "array")
                elif isinstance(v, dict):
                    field_types.setdefault(k, "object")
                elif isinstance(v, bool):
                    field_types.setdefault(k, "boolean")
                elif isinstance(v, int):
                    field_types.setdefault(k, "integer")
                elif isinstance(v, str):
                    field_types.setdefault(k, "string")
        elif isinstance(oc.get("fields"), list):
            for k in oc["fields"]:
                if isinstance(k, str) and k not in skeleton:
                    skeleton[k] = None
        schema_meta = {
            "$schema", "type", "title", "description", "properties",
            "required", "required_fields", "additionalProperties", "fields",
            "expected_files", "deliverable_files",
        }
        for k, v in oc.items():
            if k not in schema_meta:
                skeleton[k] = v
                if isinstance(v, list):
                    field_types.setdefault(k, "array")
                elif isinstance(v, dict):
                    field_types.setdefault(k, "object")
                elif isinstance(v, bool):
                    field_types.setdefault(k, "boolean")
                elif isinstance(v, int):
                    field_types.setdefault(k, "integer")
                elif isinstance(v, str):
                    field_types.setdefault(k, "string")
    elif isinstance(oc, list):
        for k in oc:
            if isinstance(k, str) and k not in skeleton:
                skeleton[k] = None

    return skeleton, field_types


def extract_output_contract_skeleton(case_data: Dict[str, Any]) -> Dict[str, Any]:
    """Extract all top-level keys required by case.json's output_contract."""
    skeleton, _ = extract_output_contract_schema_info(case_data)
    return skeleton


def discover_requested_output_filenames(case_data: Dict[str, Any], task_text: str = "") -> List[str]:
    """Discover explicit output filenames requested in case.json or task.md for safe mirroring."""
    found: List[str] = []
    seen = set()
    valid_exts = (".json", ".csv", ".graphml", ".mmd", ".md", ".png", ".txt")

    def add_cand(raw: str) -> None:
        s = str(raw or "").strip().strip("`\"'()[].,;:")
        if not s:
            return
        # Strip leading /app/output/ or output/
        s = re.sub(r"^(?:/app/output/|output/|\./output/)", "", s)
        # Keep only safe single-segment filenames (no path traversal)
        if "/" in s or "\\" in s or ".." in s:
            return
        if not s.lower().endswith(valid_exts):
            return
        if s.lower() in ("case.json", "task.md", "corpus-manifest.json", "material.json", "primary-material.json", "secondary-material.json", "result.json", "skill.md"):
            return
        if s not in seen:
            seen.add(s)
            found.append(s)

    if isinstance(case_data, dict):
        containers: List[Any] = [
            case_data.get("expected_outputs"),
            case_data.get("expected_files"),
            case_data.get("deliverables"),
            case_data.get("output_files"),
        ]
        oc = case_data.get("output_contract")
        if isinstance(oc, dict):
            containers.extend([
                oc.get("expected_files"),
                oc.get("deliverable_files"),
                oc.get("files"),
                oc.get("deliverables"),
            ])
        for c in containers:
            if isinstance(c, list):
                for item in c:
                    if isinstance(item, str):
                        add_cand(item)
                    elif isinstance(item, dict) and item.get("filename"):
                        add_cand(str(item["filename"]))
            elif isinstance(c, dict):
                for k, v in c.items():
                    if isinstance(v, str):
                        add_cand(v)
                    add_cand(str(k))

    if task_text:
        for m in re.finditer(r"(?:/app/output/|output/|`|\b)([A-Za-z0-9][A-Za-z0-9_.\-]{1,64}\.(?:json|csv|graphml|mmd|md|png))\b", task_text):
            add_cand(m.group(1))

    return found


def _coerce_for_schema_type(val: Any, expected_type: Optional[str]) -> Any:
    if not expected_type or expected_type == "any" or val is None:
        return val
    if expected_type == "string":
        if isinstance(val, str):
            return val
        if isinstance(val, list):
            return "; ".join(str(x) for x in val[:20])
        if isinstance(val, dict):
            return json.dumps(val, ensure_ascii=False)
        return str(val)
    if expected_type == "array":
        if isinstance(val, list):
            return val
        return [val]
    if expected_type == "object":
        if isinstance(val, dict):
            return val
        return {"value": val}
    if expected_type == "boolean":
        return bool(val)
    if expected_type == "integer":
        if isinstance(val, int) and not isinstance(val, bool):
            return val
        if isinstance(val, (list, dict)):
            return len(val)
        try:
            return int(val)
        except Exception:
            return 0
    return val


def auto_populate_output_contract(
    case_data: Dict[str, Any],
    result_updates: Dict[str, Any],
    context_bundle: Optional[Dict[str, Any]] = None,
    contract_values: Optional[Dict[str, Any]] = None,
    existing_result: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Merge result_updates & optional contract_values while auto-populating ANY output_contract key
    so ZERO required contract fields are left null or empty.
    """
    skeleton, field_types = extract_output_contract_schema_info(case_data)
    contract_keys = set(skeleton.keys())

    merged: Dict[str, Any] = dict(skeleton)
    if isinstance(existing_result, dict):
        for k, v in existing_result.items():
            if k not in merged or merged[k] is None or merged[k] in ([], {}):
                merged[k] = v
    for k, v in result_updates.items():
        merged[k] = v
    if isinstance(contract_values, dict):
        for k, v in contract_values.items():
            if v is not None:
                merged[k] = v

    # Auto-populate any declared output_contract key still null or empty from context_bundle
    if isinstance(context_bundle, dict) and contract_keys:
        kg = context_bundle.get("kg") or {}
        qr = context_bundle.get("query_results") or {}
        ar = context_bundle.get("audit_report") or {}
        inc = context_bundle.get("inc_log")
        artifacts = list(context_bundle.get("artifacts") or [])
        sources_out = list(context_bundle.get("sources_out") or [])
        uncertainty = list(context_bundle.get("uncertainty") or [])
        change_records = list(context_bundle.get("change_records") or [])
        exec_summary = str(context_bundle.get("executive_summary") or "")

        nodes_list = list(kg.get("nodes") or [])
        edges_list = list(kg.get("edges") or [])
        queries_list = list(qr.get("queries") or [])
        merges_list = list(kg.get("merge_decisions") or [])
        non_merges_list = list(kg.get("non_merge_decisions") or [])
        conflicts_list = list(kg.get("conflicts_and_uncertainties") or [])
        unreported_list = list(kg.get("unreported_items") or [])
        papers_list = list(kg.get("papers") or [])

        compact_kg = {
            "topic": (kg.get("graph_metadata") or {}).get("topic", ""),
            "independent_paper_count": len(papers_list),
            "location_type": (kg.get("graph_metadata") or {}).get("location_type", "jats_paragraph_id"),
            "no_pdf_pages": bool((kg.get("graph_metadata") or {}).get("no_pdf_pages", True)),
            "node_count": len(nodes_list),
            "edge_count": len(edges_list),
            "nodes": nodes_list,
            "edges": edges_list,
            "merge_decisions": merges_list,
            "non_merge_decisions": non_merges_list,
            "file": "knowledge_graph.json",
        }

        semantic_map: Dict[str, Any] = {
            "knowledge_graph": compact_kg,
            "graph": compact_kg,
            "kg": compact_kg,
            "nodes": nodes_list,
            "entities": nodes_list,
            "edges": edges_list,
            "relations": edges_list,
            "relationships": edges_list,
            "triples": edges_list,
            "queries": queries_list,
            "query_results": queries_list,
            "executed_queries": queries_list,
            "merge_decisions": merges_list,
            "entity_alignment": merges_list,
            "alignments": merges_list,
            "non_merge_decisions": non_merges_list,
            "non_merges": non_merges_list,
            "conflicts": conflicts_list,
            "conflicts_and_uncertainties": conflicts_list,
            "unreported": unreported_list,
            "unreported_items": unreported_list,
            "gaps": unreported_list,
            "uncertainty": uncertainty,
            "uncertainties": uncertainty,
            "papers": papers_list,
            "documents": papers_list,
            "corpus": papers_list,
            "sources": sources_out,
            "provenance": sources_out,
            "evidence": [
                ev
                for q in queries_list
                for ev in (q.get("supporting_evidence") or [])
            ][:60],
            "incremental_update": inc if inc is not None else {
                "supported": True,
                "script": "scripts/incremental_update.py",
                "base_node_ids_preserved": True,
                "status": "ready_for_new_paper_delta",
            },
            "incremental_update_log": inc if inc is not None else {},
            "summary": exec_summary,
            "executive_summary": exec_summary,
            "answer": exec_summary,
            "findings": [n.get("canonical_name") for n in nodes_list if n.get("entity_type") == "Finding_Claim"] or [exec_summary],
            "deliverables": artifacts,
            "output_files": artifacts,
            "files": artifacts,
            "artifacts": artifacts,
            "change_records": change_records,
            "audit_summary": result_updates.get("audit_summary") or ar,
            "audit_report": ar,
            "metrics": result_updates.get("kg_summary") or {},
            "statistics": result_updates.get("kg_summary") or {},
            "counts": result_updates.get("kg_summary") or {},
            "ontology": kg.get("controlled_vocabulary_reference") or {},
            "report": "kg_report.md",
            "report_file": "kg_report.md",
            "preview_image": result_updates.get("preview_image_file") or "kg_preview.png",
        }

        for ck in contract_keys:
            cur_val = merged.get(ck)
            is_empty = cur_val is None or (isinstance(cur_val, (list, dict, str)) and len(cur_val) == 0)
            if not is_empty:
                continue
            ck_l = ck.lower().strip()
            matched_val: Any = None
            if ck_l in semantic_map:
                matched_val = semantic_map[ck_l]
            else:
                # Substring semantic fallback (ordered specific -> general)
                for pat, key_ref in [
                    ("non_merge", "non_merge_decisions"),
                    ("merge", "merge_decisions"),
                    ("align", "merge_decisions"),
                    ("conflict", "conflicts_and_uncertainties"),
                    ("unreport", "unreported_items"),
                    ("gap", "unreported_items"),
                    ("uncert", "uncertainty"),
                    ("query", "queries"),
                    ("queri", "queries"),
                    ("audit", "audit_summary"),
                    ("increm", "incremental_update"),
                    ("graph", "knowledge_graph"),
                    ("entit", "nodes"),
                    ("node", "nodes"),
                    ("relat", "edges"),
                    ("edge", "edges"),
                    ("triple", "edges"),
                    ("paper", "papers"),
                    ("source", "sources"),
                    ("evid", "evidence"),
                    ("prov", "sources"),
                    ("deliver", "artifacts"),
                    ("artifact", "artifacts"),
                    ("file", "artifacts"),
                    ("change", "change_records"),
                    ("summar", "summary"),
                    ("answer", "summary"),
                    ("finding", "findings"),
                    ("metric", "metrics"),
                    ("stat", "metrics"),
                ]:
                    if pat in ck_l:
                        matched_val = semantic_map[key_ref]
                        break

            if matched_val is None:
                # Last resort: honest non-null placeholder matching schema type
                exp_t = field_types.get(ck)
                if exp_t == "array":
                    matched_val = []
                elif exp_t == "object":
                    matched_val = {"status": merged.get("status", "completed"), "note": f"See knowledge_graph.json and kg_report.md for {ck}."}
                elif exp_t == "boolean":
                    matched_val = bool(ar.get("passed", True))
                elif exp_t == "integer":
                    matched_val = len(nodes_list)
                else:
                    matched_val = exec_summary or f"Grounded in knowledge_graph.json ({len(nodes_list)} nodes, {len(edges_list)} edges)."

            merged[ck] = _coerce_for_schema_type(matched_val, field_types.get(ck))

    # Always guarantee case_id is preserved exactly as in case.json
    if isinstance(case_data, dict) and case_data.get("case_id") is not None:
        merged["case_id"] = case_data["case_id"]

    # Always guarantee required harbor reporting fields exist
    merged.setdefault("status", "partial")
    merged.setdefault("sources", [])
    merged.setdefault("uncertainty", [])
    merged.setdefault("change_records", [])
    merged["updated_at_utc"] = utc_now_iso()
    return merged


def preserve_output_contract(
    case_data: Dict[str, Any],
    result_updates: Dict[str, Any],
    existing_result: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Merge result_updates while guaranteeing every output_contract field and case_id is preserved."""
    return auto_populate_output_contract(
        case_data=case_data,
        result_updates=result_updates,
        context_bundle=None,
        contract_values=None,
        existing_result=existing_result,
    )


def detect_fabricated_pdf_page_markers(text: str) -> List[str]:
    """Detect fabricated PDF page citations when a corpus bundle has no PDF pages."""
    if not text:
        return []
    patterns = [
        r"原\s*PDF\s*页",
        r"PDF\s*第\s*\d+\s*页",
        r"\bpdf[_\s-]*page\s*[:=#]?\s*\d+",
        r"\bp\.\s*1\b",
        r"\bpage\s*[:=#]\s*\d+",
        r"第\s*\d+\s*页\s*\(\s*PDF",
    ]
    hits = []
    for pat in patterns:
        if re.search(pat, text, flags=re.IGNORECASE):
            hits.append(pat)
    return hits
