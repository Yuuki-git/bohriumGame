#!/usr/bin/env python3
"""Shared utilities for the Literature Knowledge Graph Construction skill.

Pure Python standard library core with optional detection for pymupdf/pypdf/lxml/matplotlib.
Resolves all skill paths dynamically relative to this file (never hardcodes host paths).
"""

import sys

sys.dont_write_bytecode = True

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
        "formula_paragraph_count": 0,
        "error": None,
    }
    try:
        root = ET.fromstring(raw_text)
    except ET.ParseError as exc:
        result["error"] = f"XML ParseError: {exc}"
        return result

    result["parsed_ok"] = True

    # Extract basic article metadata (DOI, title, authors) from <article-meta> if present
    meta: Dict[str, Any] = {"doi": None, "title": None, "authors": []}
    for elem in root.iter():
        tag = _local_tag(elem.tag).lower()
        if tag == "article-id" and (elem.attrib.get("pub-id-type", "").lower() == "doi"):
            doi_val = normalize_whitespace("".join(elem.itertext()))
            if doi_val and not meta["doi"]:
                meta["doi"] = doi_val
        elif tag == "article-title" and not meta["title"]:
            meta["title"] = normalize_whitespace("".join(elem.itertext()))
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

    # Walk sections and paragraphs preserving hierarchy
    para_counter = 0

    def walk_sections(node: ET.Element, sec_title: str = "", sec_id: str = "") -> None:
        nonlocal para_counter
        tag = _local_tag(node.tag).lower()
        cur_sec_title = sec_title
        cur_sec_id = sec_id
        if tag in ("sec", "abstract"):
            cur_sec_id = node.attrib.get("id", sec_id or tag)
            title_found = ""
            for child in node:
                if _local_tag(child.tag).lower() == "title":
                    title_found = normalize_whitespace("".join(child.itertext()))
                    break
            cur_sec_title = title_found or (tag.capitalize() if tag == "abstract" else sec_title)

        if tag == "p":
            para_counter += 1
            pid = (
                node.attrib.get("id")
                or node.attrib.get("{http://www.w3.org/XML/1998/namespace}id")
                or f"xml-p-{para_counter}"
            )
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

        if tag == "table-wrap":
            tid = node.attrib.get("id") or f"table-{len(result['tables']) + 1}"
            label = ""
            caption = ""
            for child in node:
                ctag = _local_tag(child.tag).lower()
                if ctag == "label":
                    label = normalize_whitespace("".join(child.itertext()))
                elif ctag == "caption":
                    caption = normalize_whitespace("".join(child.itertext()))
            plain, marked, annots = serialize_jats_inline(node)
            result["tables"].append({
                "table_id": tid,
                "label": label,
                "caption": caption,
                "plain_text": plain[:1500],
                "marked_text": marked[:1500],
                "annotations": annots,
            })
            return

        for child in node:
            walk_sections(child, cur_sec_title, cur_sec_id)

    walk_sections(root)
    return result


def extract_output_contract_skeleton(case_data: Dict[str, Any]) -> Dict[str, Any]:
    """Extract all top-level keys required by case.json's output_contract.

    Handles output_contract specified as a dict template, a JSON-schema-like object
    with `properties` / `required`, or a list of required field names.
    """
    skeleton: Dict[str, Any] = {}
    if not isinstance(case_data, dict):
        return skeleton

    if "case_id" in case_data:
        skeleton["case_id"] = case_data["case_id"]

    oc = case_data.get("output_contract")
    if isinstance(oc, dict):
        # If output_contract looks like a JSON schema with 'properties'
        if isinstance(oc.get("properties"), dict):
            for k, v in oc["properties"].items():
                if isinstance(v, dict) and "default" in v:
                    skeleton[k] = v["default"]
                elif isinstance(v, dict) and v.get("type") == "array":
                    skeleton[k] = []
                elif isinstance(v, dict) and v.get("type") == "object":
                    skeleton[k] = {}
                else:
                    skeleton[k] = None
        if isinstance(oc.get("required"), list):
            for k in oc["required"]:
                if isinstance(k, str) and k not in skeleton:
                    skeleton[k] = None
        if isinstance(oc.get("fields"), dict):
            for k, v in oc["fields"].items():
                skeleton[k] = v
        elif isinstance(oc.get("fields"), list):
            for k in oc["fields"]:
                if isinstance(k, str) and k not in skeleton:
                    skeleton[k] = None
        # Also copy direct template keys that aren't pure schema meta-keywords
        schema_meta = {"$schema", "type", "title", "description", "properties", "required", "additionalProperties", "fields"}
        for k, v in oc.items():
            if k not in schema_meta:
                skeleton[k] = v
    elif isinstance(oc, list):
        for k in oc:
            if isinstance(k, str) and k not in skeleton:
                skeleton[k] = None

    return skeleton


def preserve_output_contract(
    case_data: Dict[str, Any],
    result_updates: Dict[str, Any],
    existing_result: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Merge result_updates while guaranteeing every output_contract field and case_id is preserved."""
    merged = extract_output_contract_skeleton(case_data)
    if isinstance(existing_result, dict):
        for k, v in existing_result.items():
            if k not in merged or merged[k] is None:
                merged[k] = v
    for k, v in result_updates.items():
        merged[k] = v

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
