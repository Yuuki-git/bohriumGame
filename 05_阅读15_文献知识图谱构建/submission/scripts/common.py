#!/usr/bin/env python3
"""Shared utilities for the Literature Knowledge Graph Construction skill.

Pure Python standard library core with optional detection for pymupdf/pypdf/lxml/matplotlib.
Resolves all skill paths dynamically relative to this file (never hardcodes host paths).
"""

import sys

sys.dont_write_bytecode = True

import copy
import hashlib
import importlib.util
import json
import math
import os
import re
import unicodedata
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple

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
        "pymupdf": ("pymupdf", "fitz"),
        "pypdf": ("pypdf",),
        "lxml": ("lxml",),
        "matplotlib": ("matplotlib",),
        "PIL": ("PIL",),
        "numpy": ("numpy",),
    }
    available = {}
    for label, mods in optional_pkgs.items():
        available[label] = any(importlib.util.find_spec(m) is not None for m in mods)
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
    """Strip TeX/markup wrappers and common TeX escapes for linearized formula comparison."""
    s = normalize_for_quote_match(text)
    s = re.sub(
        r"</?(?:sub|sup|italic|bold|sc|monospace|inline-formula|disp-formula|tex-math|mml:math|math)[^>]*>",
        "",
        s,
        flags=re.IGNORECASE,
    )
    # Unwrap \mathrm{...}, \text{...}, etc. before stripping braces
    for _ in range(3):
        updated = re.sub(
            r"\\(?:mathrm|text|textrm|textit|mathbf|mathit|operatorname|rm|bf)\s*\{([^{}]*)\}",
            r"\1",
            s,
        )
        if updated == s:
            break
        s = updated
    tex_replacements = (
        (r"\%", "%"),
        (r"\_", "_"),
        (r"\,", " "),
        (r"\;", " "),
        (r"\:", " "),
        (r"\!", ""),
        (r"\quad", " "),
        (r"\qquad", " "),
        (r"\cdot", "·"),
        (r"\times", "×"),
        (r"\pm", "±"),
        (r"\mp", "∓"),
        (r"\leq", "<="),
        (r"\le", "<="),
        (r"\geq", ">="),
        (r"\ge", ">="),
        (r"\approx", "≈"),
        (r"\sim", "~"),
        (r"\degree", "°"),
        (r"\circ", "°"),
    )
    for src, dst in tex_replacements:
        s = s.replace(src, dst)
    s = re.sub(r"\\(?:mathrm|text|textrm|textit|mathbf|mathit|operatorname|left|right)\b", "", s)
    s = s.replace("_{", "").replace("^{", "").replace("{", "").replace("}", "")
    s = s.replace("_", "").replace("^", "").replace("$", "")
    s = re.sub(r"\s+%", "%", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def quote_matches_paragraph(
    quote: str,
    paragraph_text: str,
    xml_annotated_text: Optional[str] = None,
    xml_plain_text: Optional[str] = None,
) -> Tuple[bool, str]:
    """Check whether evidence_quote is grounded verbatim inside the paragraph text.

    Supports exact match, normalized whitespace/punctuation match, XML-verified
    linearized-formula match, and ordered ellipsis spans across paragraph/XML/flattened text.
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

    # Ellipsis-split quotes ("part A ... part B") across paragraph_text, xml_plain_text, and flattened formulas
    if "..." in q_norm or "…" in q_norm:
        raw_parts = [p.strip() for p in re.split(r"\.{3,}|…", q_norm) if len(p.strip()) >= 6]
        if len(raw_parts) >= 2:
            for label, text in candidates:
                t_lower = normalize_for_quote_match(text).lower()
                if t_lower:
                    pos = 0
                    ok = True
                    for part in raw_parts:
                        idx = t_lower.find(part.lower(), pos)
                        if idx < 0:
                            ok = False
                            break
                        pos = idx + len(part)
                    if ok:
                        return True, f"ordered_ellipsis_spans:{label}"

            flat_parts = [normalize_formula_flat(p).lower() for p in raw_parts]
            if all(len(fp) >= 4 for fp in flat_parts):
                for label, text in candidates:
                    t_flat = normalize_formula_flat(text).lower()
                    if not t_flat:
                        continue
                    pos = 0
                    ok = True
                    for fpart in flat_parts:
                        idx = t_flat.find(fpart, pos)
                        if idx < 0:
                            ok = False
                            break
                        pos = idx + len(fpart)
                    if ok:
                        return True, f"ordered_ellipsis_formula:{label}"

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
            if tex_texts or mml_texts:
                chosen = tex_texts[0] if tex_texts else mml_texts[0]
                plain_val = mml_texts[0] if mml_texts else normalize_formula_flat(tex_texts[0])
            else:
                fallback = normalize_whitespace("".join(node.itertext()))
                chosen = fallback
                plain_val = fallback
            plain_parts.append(plain_val or chosen)
            marked_parts.append(f"[{tag}: {chosen}]")
            annotations.append({
                "kind": tag,
                "tex_math": tex_texts[0] if tex_texts else "",
                "fallback_text": plain_val,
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

    # Extract article metadata strictly scoped to <article-meta> (fallback <front>, never <ref-list>/<back>)
    meta: Dict[str, Any] = {
        "doi": None,
        "title": None,
        "authors": [],
        "year": None,
        "journal": None,
        "license": None,
    }
    article_meta = next((e for e in root.iter() if _local_tag(e.tag).lower() == "article-meta"), None)
    front_el = next((e for e in root.iter() if _local_tag(e.tag).lower() == "front"), None)
    meta_scope = article_meta if article_meta is not None else front_el

    if front_el is not None:
        jmeta = next((e for e in front_el.iter() if _local_tag(e.tag).lower() == "journal-meta"), None)
        if jmeta is not None:
            for je in jmeta.iter():
                if _local_tag(je.tag).lower() == "journal-title":
                    jt = normalize_whitespace("".join(je.itertext()))
                    if jt:
                        meta["journal"] = jt
                        break

    if meta_scope is not None:
        pub_years: List[Tuple[int, int]] = []
        for elem in meta_scope.iter():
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
            elif tag == "pub-date":
                ptype = (elem.attrib.get("pub-type") or elem.attrib.get("date-type") or "").lower()
                prio = 0 if ptype in ("epub", "pub", "ppub") else (1 if ptype == "collection" else 2)
                for sub in elem:
                    if _local_tag(sub.tag).lower() == "year":
                        ytxt = normalize_whitespace("".join(sub.itertext()))
                        m_yr = re.search(r"\b((?:19|20)\d{2})\b", ytxt)
                        if m_yr:
                            pub_years.append((prio, int(m_yr.group(1))))
                            break
            elif tag == "license" and not meta["license"]:
                ltype = elem.attrib.get("license-type") or ""
                lhref = next((v for k, v in elem.attrib.items() if k.endswith("href")), "")
                lval = normalize_whitespace(ltype or lhref)
                if lval:
                    meta["license"] = lval
        if pub_years:
            pub_years.sort(key=lambda x: x[0])
            meta["year"] = pub_years[0][1]
    result["metadata"] = meta

    # Walk sections and paragraphs preserving hierarchy (skip <ref-list> and <back>)
    para_counter = 0
    skip_tags = {"ref-list", "back", "journal-meta", "contrib-group", "aff", "author-notes", "funding-group", "permissions", "history"}

    def walk_sections(node: ET.Element, sec_title: str = "", sec_id: str = "") -> None:
        nonlocal para_counter
        tag = _local_tag(node.tag).lower()
        if tag in skip_tags:
            return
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


def find_case_json_path(input_dir: Path, work_dir: Optional[Path] = None) -> Optional[Path]:
    """Locate case.json by reusing bootstrap_manifest.json or recursively scanning depth <= 4."""
    if work_dir is not None:
        bm_path = work_dir / "bootstrap_manifest.json"
        if bm_path.exists():
            try:
                bm = read_json(bm_path)
                cj = (bm.get("discovered_files") or {}).get("case_json")
                if isinstance(cj, dict) and cj.get("path"):
                    cand = Path(cj["path"])
                    if cand.is_file():
                        return cand
            except Exception:
                pass

    if input_dir is not None and input_dir.exists():
        direct = input_dir / "case.json"
        if direct.is_file():
            return direct
        for p in sorted(input_dir.rglob("*")):
            if not p.is_file():
                continue
            try:
                rel_parts = p.relative_to(input_dir).parts
            except ValueError:
                continue
            if len(rel_parts) > 4:
                continue
            if any(part.startswith(".") or part == "__pycache__" for part in rel_parts):
                continue
            if p.name.lower() == "case.json":
                return p
    return None


# =============================================================================
# Two-Tier Output Contract Placeholder Detection & Preservation
# =============================================================================

_BARE_SCHEMA_TYPE_TOKENS = {
    "string",
    "str",
    "number",
    "float",
    "integer",
    "int",
    "boolean",
    "bool",
    "array",
    "list",
    "object",
    "dict",
    "null",
    "any",
}

_STRICT_SENTINEL_EXACT_RE = re.compile(
    r"^(?:tbd|todo|fixme|placeholder|unfilled|xxx|\?{2,}|\.{3,}|待填|待填写|待补充|待补|待完善|待定|占位符)$",
    re.IGNORECASE,
)
_STRICT_SENTINEL_PREFIX_RE = re.compile(
    r"^(?:todo|tbd|fixme)\s*[:：\-].*$",
    re.IGNORECASE,
)
_STRICT_ANGLE_PLACEHOLDER_RE = re.compile(
    r"^<[A-Za-z_\u4e00-\u9fff][A-Za-z0-9_\-\s/|:.\u4e00-\u9fff]{0,79}>$"
)
_STRICT_MUSTACHE_RE = re.compile(r"\{\{[^{}]{1,80}\}\}")
_STRICT_PIPE_CHOICE_RE = re.compile(
    r"^[A-Za-z0-9_\-\u4e00-\u9fff]+(?:\s*\|\s*[A-Za-z0-9_\-\u4e00-\u9fff]+)+$"
)
_STRICT_ZH_PROMPT_RE = re.compile(
    r"^(?:[\[【(（]?\s*(?:请填写|待填写|待补充|待完善|待生成|待确认|请补充|请输入|请在此(?:填写|输入|补充)|此处填写|占位符|待定)"
    r"|[\[【(（]\s*(?:待填|待补|必填|填写处)\s*[\]】)）])"
)
_STRICT_SCAFFOLD_PROMPT_RE = re.compile(
    r"(?:^populate\s+nodes,\s*edges,\s*merge_decisions"
    r"|^early\s+bootstrap\s+checkpoint\b"
    r"|^to\s+be\s+(?:filled|determined|completed|added)\b"
    r"|^replace\s+with\s+(?:your|actual|the)\b"
    r"|^fill\s+in\s+(?:here|the\s+value|your\s+answer)\b"
    r"|^your\s+answer\s+here$)",
    re.IGNORECASE,
)

# Tier-2 descriptive template patterns — ONLY applied to case.json output_contract defaults!
_TEMPLATE_EN_DESC_RE = re.compile(
    r"^(?:(?:brief|short|concise|detailed|final|overall|structured)\s+(?:summary|description|explanation|answer|verdict|analysis|report|list|overview)\b"
    r"|(?:list|array|map|dict(?:ionary)?|summary|description|explanation|path|url|name|number|count)\s+of\b"
    r"|object\s+containing\b"
    r"|(?:enter|provide|write|fill(?:\s+in)?|insert|specify|describe|summarize|explain)\s+(?:a|an|the|your|any|concise|brief|short|detailed|verified)\b"
    r"|one\s+of\s*:|e\.g\.,?\s+|example\s*:|format\s*:|iso[- ]?8601|yyyy[-/]mm[-/]dd)",
    re.IGNORECASE,
)
_TEMPLATE_EN_HINT_RE = re.compile(
    r"(?:\((?:required|optional)\)|\[(?:required|optional)\]|to\s+be\s+filled|replace\s+with|insert\s+here|your\s+answer\s+here)",
    re.IGNORECASE,
)
_TEMPLATE_ZH_DESC_RE = re.compile(
    r"^(?:简要|简述|详细|总结|说明|描述|列出|填写|给出|提供|本任务|最终|核心|主要).{0,50}(?:说明|总结|摘要|结论|答案|列表|路径|结果|内容|判断|分析|依据|理由|信息|字段)$"
)
_TEMPLATE_ZH_HINT_RE = re.compile(
    r"(?:(?:请|待)(?:填写|补充|输入|提供|给出|完善|说明)|示例\s*[:：]|格式\s*[:：]|[（(]必填[）)])"
)


def _is_strict_sentinel_string(s: str) -> bool:
    if not s:
        return False
    if s.lower() in _BARE_SCHEMA_TYPE_TOKENS:
        return True
    if _STRICT_SENTINEL_EXACT_RE.fullmatch(s) or _STRICT_SENTINEL_PREFIX_RE.match(s):
        return True
    if _STRICT_ANGLE_PLACEHOLDER_RE.fullmatch(s) and not re.match(r"^<(?:https?://|urn:|mailto:)", s, re.IGNORECASE):
        return True
    if _STRICT_MUSTACHE_RE.search(s):
        return True
    if _STRICT_PIPE_CHOICE_RE.fullmatch(s):
        return True
    if _STRICT_ZH_PROMPT_RE.match(s):
        return True
    if _STRICT_SCAFFOLD_PROMPT_RE.search(s):
        return True
    return False


def _has_nested_strict_sentinel(val: Any) -> bool:
    """Recursively detect ANY strict sentinel string nested inside list/dict containers."""
    if isinstance(val, str):
        return _is_strict_sentinel_string(val.strip())
    if isinstance(val, list):
        return any(_has_nested_strict_sentinel(item) for item in val)
    if isinstance(val, dict):
        return any(_has_nested_strict_sentinel(v) for v in val.values())
    return False


def is_strict_placeholder_value(val: Any) -> bool:
    """Tier-1 strict placeholder detector (zero false positives on real EN/ZH prose; catches nested TBD via any())."""
    if val is None:
        return True
    if isinstance(val, str):
        s = val.strip()
        return (not s) or _is_strict_sentinel_string(s)
    if isinstance(val, list):
        if len(val) == 0:
            return False
        if any(_has_nested_strict_sentinel(item) for item in val):
            return True
        if any(item is None or (isinstance(item, str) and not item.strip()) for item in val if not isinstance(item, (dict, list))):
            return True
        if all(item is None or (isinstance(item, str) and not item.strip()) for item in val):
            return True
        return False
    if isinstance(val, dict):
        if len(val) == 0:
            return False
        if any(_has_nested_strict_sentinel(v) for v in val.values()):
            return True
        if all(v is None or (isinstance(v, str) and not v.strip()) for v in val.values()):
            return True
        return False
    return False


def is_template_placeholder_value(val: Any) -> bool:
    """Tier-2 descriptive template detector — ONLY for evaluating case.json default template values."""
    if is_strict_placeholder_value(val):
        return True
    if isinstance(val, str):
        s = val.strip()
        if _TEMPLATE_EN_DESC_RE.match(s) or _TEMPLATE_EN_HINT_RE.search(s):
            return True
        if _TEMPLATE_ZH_DESC_RE.match(s) or _TEMPLATE_ZH_HINT_RE.search(s):
            return True
        return False
    if isinstance(val, list):
        return len(val) > 0 and any(is_template_placeholder_value(item) for item in val)
    if isinstance(val, dict):
        return len(val) > 0 and any(is_template_placeholder_value(v) for v in val.values())
    return False


def _extract_field_name_from_item(item: Any) -> Optional[str]:
    if isinstance(item, str) and item.strip():
        return item.strip()
    if isinstance(item, dict):
        for nk in ("name", "key", "field", "field_name"):
            v = item.get(nk)
            if isinstance(v, str) and v.strip():
                return v.strip()
    return None


def extract_contract_specs(raw_contract: Any) -> Tuple[Dict[str, Any], Dict[str, Dict[str, Any]]]:
    """Parse all Harbor output_contract shapes into (template_defaults, field_specs).

    Supports:
      - list[str] and list[dict]
      - dict with required_fields / required_keys / optional_fields / required / properties / fields / schema
      - direct template dict keys (distinguishing literal fixed tokens vs template placeholders)
    """
    defaults: Dict[str, Any] = {}
    specs: Dict[str, Dict[str, Any]] = {}

    if isinstance(raw_contract, list):
        for item in raw_contract:
            fname = _extract_field_name_from_item(item)
            if not fname:
                continue
            if isinstance(item, dict):
                sd = dict(item)
                sd.setdefault("_optional", bool(item.get("optional", False)))
                specs[fname] = sd
                if "const" in item:
                    defaults[fname] = copy.deepcopy(item["const"])
                elif "default" in item:
                    defaults[fname] = copy.deepcopy(item["default"])
                else:
                    defaults.setdefault(fname, None)
            else:
                specs.setdefault(fname, {"_optional": False})
                defaults.setdefault(fname, None)
        return defaults, specs

    if not isinstance(raw_contract, dict):
        return defaults, specs

    looks_like_schema = any(
        k in raw_contract
        for k in ("properties", "required", "required_fields", "required_keys", "fields", "schema", "$schema")
    ) or raw_contract.get("type") == "object"

    schema_meta_keys = {
        "$schema",
        "$id",
        "properties",
        "required",
        "required_fields",
        "required_keys",
        "optional_fields",
        "additionalProperties",
        "fields",
        "schema",
    }
    if looks_like_schema:
        schema_meta_keys.update({"type", "title", "description", "format"})

    # Direct template keys on output_contract itself
    for key, val in raw_contract.items():
        if key not in schema_meta_keys:
            defaults[key] = copy.deepcopy(val)
            specs.setdefault(key, {"_optional": False})

    def _register_schema_dict(schema_obj: Dict[str, Any]) -> None:
        explicit_required: Set[str] = set()
        for list_key in ("required_fields", "required_keys", "required"):
            req_val = schema_obj.get(list_key)
            if isinstance(req_val, list):
                for item in req_val:
                    fname = _extract_field_name_from_item(item)
                    if not fname:
                        continue
                    explicit_required.add(fname)
                    if isinstance(item, dict):
                        sd = dict(item)
                        sd["_optional"] = False
                        specs[fname] = sd
                        if "const" in item:
                            defaults[fname] = copy.deepcopy(item["const"])
                        elif "default" in item:
                            defaults[fname] = copy.deepcopy(item["default"])
                        else:
                            defaults.setdefault(fname, None)
                    else:
                        sd = specs.setdefault(fname, {})
                        sd["_optional"] = False
                        defaults.setdefault(fname, None)
            elif isinstance(req_val, dict):
                for fname, spec in req_val.items():
                    explicit_required.add(fname)
                    if isinstance(spec, dict):
                        sd = dict(spec)
                        sd["_optional"] = False
                        specs[fname] = sd
                        if "const" in sd:
                            defaults[fname] = copy.deepcopy(sd["const"])
                        elif "default" in sd:
                            defaults[fname] = copy.deepcopy(sd["default"])
                        else:
                            defaults.setdefault(fname, None)
                    else:
                        specs[fname] = {"_optional": False}
                        defaults[fname] = copy.deepcopy(spec)

        opt_val = schema_obj.get("optional_fields")
        if isinstance(opt_val, list):
            for item in opt_val:
                fname = _extract_field_name_from_item(item)
                if not fname or fname in specs:
                    continue
                if isinstance(item, dict):
                    sd = dict(item)
                    sd["_optional"] = True
                    specs[fname] = sd
                    defaults.setdefault(fname, copy.deepcopy(item.get("const", item.get("default"))))
                else:
                    specs[fname] = {"_optional": True}
                    defaults.setdefault(fname, None)

        for map_key in ("fields", "properties"):
            fmap = schema_obj.get(map_key)
            if isinstance(fmap, dict):
                for fname, spec in fmap.items():
                    if isinstance(spec, dict) and any(
                        sk in spec for sk in ("type", "properties", "default", "const", "description", "items", "enum")
                    ):
                        sd = dict(spec)
                    elif isinstance(spec, dict):
                        # Nested template dict inside `fields`
                        sd = {"_nested_template": True}
                        defaults[fname] = copy.deepcopy(spec)
                    else:
                        sd = {}
                        defaults[fname] = copy.deepcopy(spec)
                    if explicit_required:
                        sd["_optional"] = fname not in explicit_required and fname not in defaults
                    else:
                        sd.setdefault("_optional", False)
                    specs[fname] = sd
                    if fname not in defaults:
                        if "const" in sd:
                            defaults[fname] = copy.deepcopy(sd["const"])
                        elif "default" in sd:
                            defaults[fname] = copy.deepcopy(sd["default"])
                        elif sd.get("type") == "array":
                            defaults[fname] = []
                        elif sd.get("type") == "object":
                            defaults[fname] = {}
                        else:
                            defaults[fname] = None
            elif isinstance(fmap, list):
                for item in fmap:
                    fname = _extract_field_name_from_item(item)
                    if not fname:
                        continue
                    is_opt = bool(explicit_required) and fname not in explicit_required
                    if isinstance(item, dict):
                        sd = dict(item)
                        sd["_optional"] = is_opt
                        specs[fname] = sd
                        if "const" in item:
                            defaults[fname] = copy.deepcopy(item["const"])
                        elif "default" in item:
                            defaults[fname] = copy.deepcopy(item["default"])
                        else:
                            defaults.setdefault(fname, None)
                    else:
                        sd = specs.setdefault(fname, {})
                        sd["_optional"] = is_opt
                        defaults.setdefault(fname, None)

    _register_schema_dict(raw_contract)
    if isinstance(raw_contract.get("schema"), dict):
        _register_schema_dict(raw_contract["schema"])

    return defaults, specs


def extract_output_contract_skeleton(case_data: Dict[str, Any]) -> Dict[str, Any]:
    """Extract all top-level keys declared by case.json's output_contract."""
    skeleton: Dict[str, Any] = {}
    if not isinstance(case_data, dict):
        return skeleton

    if "case_id" in case_data:
        skeleton["case_id"] = case_data["case_id"]

    oc = case_data.get("output_contract")
    if oc is not None:
        defaults, _ = extract_contract_specs(oc)
        for k, v in defaults.items():
            skeleton[k] = copy.deepcopy(v)

    return skeleton


def preserve_output_contract(
    case_data: Dict[str, Any],
    result_updates: Dict[str, Any],
    existing_result: Optional[Dict[str, Any]] = None,
    contract_answers: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Merge result_updates while preserving literal fixed contract tokens and NEVER
    clobbering existing real answers or --contract-answers with template placeholders.
    """
    merged = extract_output_contract_skeleton(case_data)

    # Preserve non-placeholder existing answers without letting template placeholders overwrite them!
    if isinstance(existing_result, dict):
        for k, v in existing_result.items():
            if k not in merged:
                merged[k] = copy.deepcopy(v)
            else:
                skel_val = merged[k]
                skel_is_replaceable = (
                    skel_val is None
                    or skel_val == []
                    or skel_val == {}
                    or is_template_placeholder_value(skel_val)
                )
                if skel_is_replaceable and v is not None and not is_strict_placeholder_value(v):
                    merged[k] = copy.deepcopy(v)
                elif skel_is_replaceable and skel_val is None and v is not None:
                    merged[k] = copy.deepcopy(v)

    # Apply explicit --contract-answers (user-provided verified answers for custom contract keys)
    if isinstance(contract_answers, dict):
        for k, v in contract_answers.items():
            merged[k] = copy.deepcopy(v)

    # Apply authoritative pipeline result_updates (status/case_status/parse_status/verification/etc.)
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


def find_contract_placeholder_leaks(
    payload: Dict[str, Any],
    output_contract: Any,
) -> List[Dict[str, Any]]:
    """Two-tier output_contract placeholder leak detector (0 false positives on real EN/ZH prose).

    Flags a contract key ONLY when:
      1. Required key is missing from `payload`, OR
      2. Its value in `payload` still equals a Tier-2 template default from `output_contract`, OR
      3. Its value in `payload` matches Tier-1 strict sentinels (including recursive `any(...)` inside list/dict).
    """
    if isinstance(output_contract, dict) and "output_contract" in output_contract and isinstance(
        output_contract.get("output_contract"), (dict, list)
    ):
        output_contract = output_contract["output_contract"]

    if not output_contract or not isinstance(output_contract, (dict, list)):
        return []
    if not isinstance(payload, dict):
        return [{"field": "$root", "reason": "missing_required_field", "value_preview": None}]

    contract_defaults, contract_specs = extract_contract_specs(output_contract)
    leaks: List[Dict[str, Any]] = []

    for key, spec in contract_specs.items():
        is_optional = bool(spec.get("_optional", False)) if isinstance(spec, dict) else False
        if key not in payload:
            if not is_optional:
                leaks.append({"field": key, "reason": "missing_required_field", "value_preview": None})
            continue

        actual = payload[key]
        tmpl = contract_defaults.get(key)

        has_nested_dict_template = isinstance(tmpl, dict) and len(tmpl) > 0
        has_nested_schema_props = isinstance(spec, dict) and isinstance(spec.get("properties"), dict)
        if has_nested_dict_template or has_nested_schema_props:
            if not isinstance(actual, dict):
                if tmpl is not None and actual == tmpl and is_template_placeholder_value(tmpl):
                    leaks.append({"field": key, "reason": "unchanged_template_placeholder", "value_preview": str(actual)[:80]})
                elif is_strict_placeholder_value(actual):
                    leaks.append({"field": key, "reason": "strict_placeholder_value", "value_preview": str(actual)[:80]})
            else:
                sub_contract = tmpl if has_nested_dict_template else spec
                for sub_lk in find_contract_placeholder_leaks(actual, sub_contract):
                    leaks.append({
                        "field": f"{key}.{sub_lk['field']}",
                        "reason": sub_lk["reason"],
                        "value_preview": sub_lk.get("value_preview"),
                    })
            continue

        if tmpl is not None and actual == tmpl and is_template_placeholder_value(tmpl):
            leaks.append({
                "field": key,
                "reason": "unchanged_template_placeholder",
                "value_preview": str(actual)[:80],
            })
            continue

        if is_strict_placeholder_value(actual):
            leaks.append({
                "field": key,
                "reason": "strict_placeholder_value",
                "value_preview": None if actual is None else str(actual)[:80],
            })

    return leaks


# =============================================================================
# Fabricated PDF Page Marker Detection & Lightweight Numeric Traceability
# =============================================================================

_NEGATION_CONTEXT_RE = re.compile(
    r"(?:\b(?:no|not|never|without|avoid|forbid|forbidden|don't|do\s+not|absence\s+of)\b"
    r"(?:\s+\w+){0,3}\s*$"
    r"|(?:无|不含|禁止|不得|切勿|没有|勿(?:用|填|输出))\s*$)",
    re.IGNORECASE,
)


def detect_fabricated_pdf_page_markers(text: str) -> List[str]:
    """Detect fabricated PDF page citations when a corpus bundle has no PDF pages.

    Excludes explicit negation contexts (e.g., 'no pdf_page=1', 'never output page: 1')
    and bibliographic page ranges (e.g., 'p. 1-5').
    """
    if not text:
        return []
    patterns = [
        r"原\s*PDF\s*页",
        r"PDF\s*第\s*\d+\s*页",
        r"\bpdf[_\s-]*page\s*[:=#]?\s*\d+",
        r"\bp\.\s*1\b(?!\s*[-–—]\s*\d+)",
        r"\bpage\s*[:=#]\s*\d+(?!\s*[-–—]\s*\d+)",
        r"第\s*\d+\s*页\s*\(\s*PDF",
    ]
    hits: List[str] = []
    for pat in patterns:
        matched_non_negated = False
        for m in re.finditer(pat, text, flags=re.IGNORECASE):
            window_start = max(0, m.start() - 48)
            prefix = text[window_start : m.start()]
            # Restrict negation lookup to the current clause
            clause_prefix = re.split(r"[.;!?\n。；！？]", prefix)[-1]
            if _NEGATION_CONTEXT_RE.search(clause_prefix):
                continue
            matched_non_negated = True
            break
        if matched_non_negated:
            hits.append(pat)
    return hits


_SCI_POWER_RE = re.compile(
    r"(?<![A-Za-z0-9])([+-]?\d+(?:\.\d+)?)\s*[×xX·⋅*]\s*10\s*(?:\^\s*\{?\s*([+-]?\d+)\s*\}?|([+-]\d+))"
)
_PURE_POWER10_RE = re.compile(r"(?<![A-Za-z0-9.])10\s*\^\s*\{?\s*([+-]?\d+)\s*\}?")
_JATS_LIN_POWER10_RE = re.compile(r"(?<![A-Za-z0-9.])10-([1-9]\d?)\b")
_SCI_ENOT_RE = re.compile(r"(?<![A-Za-z0-9])([+-]?\d+(?:\.\d+)?)[eE]([+-]?\d+)\b")
_PLAIN_NUM_RE = re.compile(r"(?<![A-Za-z0-9_])([+-]?\d+(?:\.\d+)?)(%?)")
_SKIP_NUMBER_SUFFIX_RE = re.compile(r"^(?:st|nd|rd|th|d|D)\b")


def _normalize_numeric_text(text: str) -> str:
    s = unicodedata.normalize("NFKC", str(text or ""))
    s = s.replace("\u2212", "-").replace("\u2013", "-").replace("\u2014", "-")
    s = re.sub(r"(?<=\d),(?=\d{3}\b)", "", s)
    return s


def extract_numeric_tokens(text: str, include_jats_lin_power10: bool = False) -> List[Dict[str, Any]]:
    """Extract numeric measurements from text (ignoring chemical subscripts like CO2/TiO2 and ordinals)."""
    norm = _normalize_numeric_text(text)
    if not norm:
        return []

    found: List[Dict[str, Any]] = []
    occupied: List[Tuple[int, int]] = []

    def is_occupied(start: int, end: int) -> bool:
        return any(not (end <= s or start >= e) for s, e in occupied)

    # 1. Scientific notation with coefficient: a x 10^b or a x 10-b
    for m in _SCI_POWER_RE.finditer(norm):
        if is_occupied(m.start(), m.end()):
            continue
        exp_str = m.group(2) if m.group(2) is not None else m.group(3)
        try:
            val = float(m.group(1)) * (10.0 ** int(exp_str))
            found.append({"raw": m.group(0), "value": val, "decimals": None, "is_percent": False, "is_sci": True})
            occupied.append((m.start(), m.end()))
        except Exception:
            pass

    # 2. Pure power of 10: 10^-3 or 10^{-3}
    for m in _PURE_POWER10_RE.finditer(norm):
        if is_occupied(m.start(), m.end()):
            continue
        try:
            val = 10.0 ** int(m.group(1))
            found.append({"raw": m.group(0), "value": val, "decimals": None, "is_percent": False, "is_sci": True})
            occupied.append((m.start(), m.end()))
        except Exception:
            pass

    # 3. E-notation: 1.5e-3
    for m in _SCI_ENOT_RE.finditer(norm):
        if is_occupied(m.start(), m.end()):
            continue
        try:
            val = float(m.group(0))
            found.append({"raw": m.group(0), "value": val, "decimals": None, "is_percent": False, "is_sci": True})
            occupied.append((m.start(), m.end()))
        except Exception:
            pass

    # 4. Optional JATS-linearized 10-3 (only when scanning source paragraphs)
    if include_jats_lin_power10:
        for m in _JATS_LIN_POWER10_RE.finditer(norm):
            try:
                val = 10.0 ** (-int(m.group(1)))
                found.append({"raw": m.group(0), "value": val, "decimals": None, "is_percent": False, "is_sci": True})
            except Exception:
                pass

    # 5. Plain numbers (skipping chemical subscripts like CO2/TiO2, section IDs, ordinals 1st/2D)
    for m in _PLAIN_NUM_RE.finditer(norm):
        if is_occupied(m.start(), m.end()):
            continue
        # Check trailing suffix (skip 2D, 3D, 1st, 2nd, 3rd, 4th)
        tail = norm[m.end() : m.end() + 4]
        if _SKIP_NUMBER_SUFFIX_RE.match(tail):
            continue
        raw_num = m.group(1)
        # Skip hyphen-attached unit exponents/IDs like "mol L-1" or "sec2-p1"
        if raw_num.startswith("-") and m.start() > 0 and norm[m.start() - 1].isalpha():
            continue
        is_pct = m.group(2) == "%"
        # If '-' was grabbed as a range separator (e.g., "10-20%"), record unsigned positive too
        if raw_num.startswith("-") and m.start() > 0 and norm[m.start() - 1].isdigit():
            raw_num = raw_num[1:]
        try:
            val = float(raw_num)
            decimals = len(raw_num.split(".")[1]) if "." in raw_num else 0
            found.append({"raw": m.group(0), "value": val, "decimals": decimals, "is_percent": is_pct, "is_sci": False})
            if raw_num.startswith("-") and m.start() > 0 and norm[m.start() - 1] not in (" ", "(", "[", "=", ":", ",", "\t"):
                # Also record unsigned magnitude for ranges like "10-20"
                found.append({"raw": raw_num[1:], "value": abs(val), "decimals": decimals, "is_percent": is_pct, "is_sci": False})
        except Exception:
            pass

    return found


def _numeric_matches_candidate(q_tok: Dict[str, Any], cand_tok: Dict[str, Any]) -> bool:
    qv = q_tok["value"]
    cv = cand_tok["value"]
    if math.isclose(qv, cv, rel_tol=1e-6, abs_tol=1e-12):
        return True
    # Rounding equivalence: e.g. 0.82 matching 0.823, or 68 matching 68.1
    q_dec = q_tok.get("decimals")
    c_dec = cand_tok.get("decimals")
    if q_dec is not None and not q_tok.get("is_sci"):
        tol = 0.5 * (10.0 ** (-q_dec)) + 1e-9
        if abs(qv - cv) <= tol and (c_dec is None or c_dec >= q_dec):
            return True
    if q_tok.get("is_sci") or cand_tok.get("is_sci"):
        if math.isclose(qv, cv, rel_tol=0.01, abs_tol=1e-12):
            return True
    # Percentage <-> decimal fraction equivalence (e.g. 68% <-> 0.68)
    if q_tok.get("is_percent") and not cand_tok.get("is_percent"):
        if math.isclose(qv / 100.0, cv, rel_tol=0.005, abs_tol=1e-6):
            return True
    if cand_tok.get("is_percent") and not q_tok.get("is_percent"):
        if math.isclose(qv * 100.0, cv, rel_tol=0.005, abs_tol=1e-6):
            return True
    return False


def verify_quantitative_value_traceability(
    quant_value: Any,
    reference_texts: Sequence[str],
) -> Tuple[bool, List[str], int]:
    """Verify numbers in edge['quantitative_value'] trace back to grounded quotes/paragraphs.

    Returns (all_matched, unmatched_raw_tokens, total_checked_numbers).
    Supports scientific notation, rounding equivalence, Unicode minus, and delta between matched numbers.
    """
    if quant_value is None:
        return True, [], 0
    q_str = str(quant_value).strip()
    if not q_str:
        return True, [], 0

    q_tokens = extract_numeric_tokens(q_str, include_jats_lin_power10=False)
    if not q_tokens:
        return True, [], 0

    cand_tokens: List[Dict[str, Any]] = []
    for txt in reference_texts:
        if not txt:
            continue
        cand_tokens.extend(extract_numeric_tokens(txt, include_jats_lin_power10=True))
        flat = normalize_formula_flat(txt)
        if flat and flat != txt:
            cand_tokens.extend(extract_numeric_tokens(flat, include_jats_lin_power10=True))

    matched_vals: List[float] = []
    unmatched: List[Dict[str, Any]] = []
    for qt in q_tokens:
        if any(_numeric_matches_candidate(qt, ct) for ct in cand_tokens):
            matched_vals.append(qt["value"])
        else:
            unmatched.append(qt)

    # Allow derived difference/ratio between two already-matched numbers in the same quantitative_value
    still_unmatched: List[str] = []
    for qt in unmatched:
        qv = abs(qt["value"])
        is_derived = False
        if len(matched_vals) >= 2:
            for i in range(len(matched_vals)):
                for j in range(i + 1, len(matched_vals)):
                    diff = abs(matched_vals[i] - matched_vals[j])
                    if math.isclose(qv, diff, rel_tol=0.01, abs_tol=0.05):
                        is_derived = True
                        break
                if is_derived:
                    break
        if not is_derived:
            still_unmatched.append(qt["raw"])

    return len(still_unmatched) == 0, still_unmatched, len(q_tokens)
