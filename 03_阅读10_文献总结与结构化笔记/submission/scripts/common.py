#!/usr/bin/env python3
"""Shared utilities for the literature-structured-notes Harbor Skill.

Provides cross-platform (Linux/Windows) UTF-8 I/O, environment probing,
text/number normalization, anchor and citation helpers, and Harbor
result.json contract preservation.
"""

from __future__ import annotations

import hashlib
import json
import os
import platform
import re
import shutil
import sys
import unicodedata

sys.dont_write_bytecode = True
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

SKILL_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = Path(__file__).resolve().parent
SCHEMAS_DIR = SKILL_ROOT / "schemas"
REFERENCES_DIR = SKILL_ROOT / "references"

SUPPORTED_DOC_EXTENSIONS = {
    ".pdf",
    ".xml",
    ".nxml",
    ".md",
    ".markdown",
    ".txt",
    ".html",
    ".htm",
    ".docx",
    ".tex",
    ".json",
}

LIGATURE_MAP = {
    "\ufb00": "ff",
    "\ufb01": "fi",
    "\ufb02": "fl",
    "\ufb03": "ffi",
    "\ufb04": "ffl",
    "\ufb05": "st",
    "\ufb06": "st",
    "\u00a0": " ",
    "\u200b": "",
    "\u200c": "",
    "\u200d": "",
    "\ufeff": "",
    "\u00ad": "",
    "\u2010": "-",
    "\u2011": "-",
    "\u2012": "-",
    "\u2013": "-",
    "\u2014": "-",
    "\u2212": "-",
    "\u2018": "'",
    "\u2019": "'",
    "\u201c": '"',
    "\u201d": '"',
    "\u00b7": " ",
    "\u2022": " ",
    "\uff08": "(",
    "\uff09": ")",
    "\uff0c": ",",
    "\uff1a": ":",
    "\uff1b": ";",
    "\u3002": ".",
    "\uff05": "%",
}

LIGATURE_TRANSLATION = str.maketrans(LIGATURE_MAP)

KNOWN_HYPHEN_PREFIXES = {
    "anti", "auto", "bio", "co", "counter", "cross", "de", "e", "eco", "electro",
    "ex", "extra", "full", "half", "high", "in", "inter", "intra", "large",
    "long", "low", "macro", "meta", "micro", "mid", "mini", "multi", "nano",
    "neo", "non", "off", "on", "one", "open", "out", "over", "photo", "poly",
    "post", "pre", "pseudo", "quasi", "re", "real", "self", "semi", "short",
    "single", "small", "solid", "state", "sub", "super", "thermo", "three",
    "time", "trans", "two", "ultra", "un", "under", "well", "wide", "zero",
}

CONTRACT_SCHEMA_META_KEYS = {
    "$schema",
    "$id",
    "title",
    "description",
    "type",
    "properties",
    "required",
    "required_fields",
    "required_top_level_fields",
    "optional_fields",
    "additionalProperties",
    "definitions",
    "$defs",
    "schema",
    "required_files",
    "deliverable_files",
    "expected_files",
    "output_files",
}

CONTRACT_LITERAL_TAG_KEYS = {
    "format",
    "output_format",
    "schema_version",
    "version",
    "deliverable_version",
    "contract_version",
    "contract_id",
    "schema_tag",
    "custom_eval_tag",
    "custom_evaluator_tag",
}

SCHEMA_TYPE_TOKENS: Dict[str, Optional[str]] = {
    "string": "string",
    "str": "string",
    "text": "string",
    "markdown": "string",
    "md": "string",
    "array": "array",
    "list": "array",
    "array<object>": "array",
    "array<string>": "array",
    "list[object]": "array",
    "list[dict]": "array",
    "list[string]": "array",
    "object[]": "array",
    "string[]": "array",
    "object": "object",
    "dict": "object",
    "map": "object",
    "json": "object",
    "record": "object",
    "number": "number",
    "float": "number",
    "integer": "integer",
    "int": "integer",
    "boolean": "boolean",
    "bool": "boolean",
    "any": None,
    "null": None,
    "none": None,
    "tbd": None,
    "todo": None,
    "placeholder": None,
}

KNOWN_NOTES_CONTRACT_KEYS = {
    "summary", "overview", "digest", "executive_summary", "paper_summary",
    "structured_notes", "notes", "note_card", "paper_card", "card",
    "sections", "section_summaries", "section_digest", "outline", "headings",
    "conditions", "condition_boundaries", "validity_conditions", "premises", "boundaries",
    "knowledge_items", "knowledge", "concepts", "key_points", "takeaways", "findings",
    "answers", "task_answers", "task_specific_answers", "qa", "responses",
    "evidence", "evidence_anchors", "anchors", "provenance", "citations",
    "uncertainty", "uncertainties", "limitations", "unreported", "conflicts", "warnings",
    "sources", "source_files", "documents",
    "verification", "verification_summary", "audit", "audit_summary",
    "notes_markdown", "markdown", "notes_markdown_path", "markdown_path", "notes_path",
    "artifacts", "deliverables", "output_files", "change_records",
}

REAL_STATUS_VALUES = {"completed", "partial", "blocked", "failed", "cannot_determine", "ok", "pass", "fail"}

SINGLE_WORD_PLACEHOLDER_NOUNS: Dict[str, str] = {
    "files": "array",
    "items": "array",
    "entries": "array",
    "records": "array",
    "notes": "array",
    "sections": "array",
    "tables": "array",
    "quotes": "array",
    "citations": "array",
    "gaps": "array",
    "conflicts": "array",
    "parameters": "array",
    "paths": "array",
    "path": "string",
    "file": "string",
    "text": "string",
    "markdown": "string",
    "json": "object",
}

PIPE_ENUM_PLACEHOLDER_RE = re.compile(r"^[a-zA-Z0-9_-]+(?:\s*\|\s*[a-zA-Z0-9_-]+)+$")
_PLUS_TOKEN_RE = re.compile(r"^[a-z][a-z0-9_-]{1,35}$")
_SCALAR_OR_BOOL_KEY_RE = re.compile(
    r"^(?:is|has|can|should|was|were|are|num|count|total)_|"
    r"_(?:score|ratio|rate|flag|passed|valid|count|free|corrupted|errors)$"
)

ZH_SCHEMA_DESC_RE = re.compile(
    r"(?:章节|摘要|笔记|卡片|知识|条件|边界|前提|局限|证据|锚点|定位|来源|答案|回答|问题|"
    r"结论|方法|结果|列表|数组|对象|字典|字符串|文本|布尔|数量|待填|待补|必填|可选|说明|描述|总结|核验|审计)"
)
EN_SCHEMA_DESC_RE = re.compile(
    r"^(?:a |an |the )?(?:list|array|object|dict|map|string|text|summary|structured|markdown|json|"
    r"boolean|number|integer|section|paper|note|knowledge|condition|answer|evidence|anchor|source|limitation|"
    r"item|missing|unreported|extracted|method|parameter|table|figure|quote|citation|deliverable|artifact|"
    r"file|gap|conflict|finding|conclusion|verdict|claim|metric|step|draft|report|audit|verification|"
    r"brief|concise|detailed|short|full|complete)s?\b",
    re.IGNORECASE,
)
_EN_SCHEMA_PHRASE_RE = re.compile(
    r"\b(?:not reported|missing items?|unreported items?|with steps|with sources?|with anchors?|"
    r"with provenance|with page|with quotes?|with citations?|with evidence|with rationale|"
    r"must include|should contain|to be filled|for each|per section|if any|if applicable)\b",
    re.IGNORECASE,
)


def _is_plus_field_spec(text: str) -> bool:
    """Detect Harbor plus-joined field specs like 'source_id + paragraph_id + quote'."""
    if "+" not in text or not re.search(r"\s\+\s", text):
        return False
    parts = [p.strip() for p in re.split(r"\s*\+\s*", text)]
    if len(parts) < 2:
        return False
    return all(bool(_PLUS_TOKEN_RE.match(p)) for p in parts)


def _norm_schema_type(raw_type: Any) -> Optional[str]:
    if isinstance(raw_type, list):
        non_null = [t for t in raw_type if isinstance(t, str) and t.lower() != "null"]
        raw_type = non_null[0] if non_null else None
    if isinstance(raw_type, str):
        return SCHEMA_TYPE_TOKENS.get(raw_type.strip().lower(), raw_type.strip().lower())
    return None


def _infer_type_from_desc(desc: str) -> Optional[str]:
    s = desc.strip()
    sl = s.lower()
    if sl in SCHEMA_TYPE_TOKENS:
        return SCHEMA_TYPE_TOKENS[sl]
    if sl in SINGLE_WORD_PLACEHOLDER_NOUNS:
        return SINGLE_WORD_PLACEHOLDER_NOUNS[sl]
    if PIPE_ENUM_PLACEHOLDER_RE.match(s):
        return "string"
    if _is_plus_field_spec(s):
        return "array"
    if re.match(
        r"^(?:a |an |the )?(?:summary|text|markdown|draft|methods?\s+section|section|report|verdict|description|explanation)\b",
        sl,
    ):
        return "string"
    if re.search(
        r"(?:列表|数组|清单|条目|\barray\b|\blist\b|\[\]|"
        r"\b(?:items|entries|records|files|paths|parameters|gaps|conflicts|quotes|citations|anchors|findings|limitations|sections|tables|sources)\b)",
        sl,
    ):
        return "array"
    if re.search(r"(?:对象|字典|映射|卡片|\bobject\b|\bdict\b|\bmap\b)", sl):
        return "object"
    if re.search(r"(?:布尔|是否|\bboolean\b|\bbool\b)", sl):
        return "boolean"
    if re.search(r"(?:数量|个数|\binteger\b|\bcount\b)", sl):
        return "integer"
    if re.search(r"(?:\bnumber\b|\bfloat\b|\bratio\b|\bscore\b)", sl):
        return "number"
    if re.search(r"(?:字符串|文本|摘要|总结|草稿|章节|markdown|\bstring\b|\btext\b|\bsummary\b|\bdraft\b|\bsection\b|\bverdict\b|\bpath\b)", sl):
        return "string"
    return None


def inspect_contract_placeholder(key: str, val: Any) -> Tuple[bool, Optional[str]]:
    """Detect whether an output_contract value is a schema placeholder vs a literal tag."""
    k_low = key.strip().lower()
    if key in CONTRACT_SCHEMA_META_KEYS or k_low in CONTRACT_SCHEMA_META_KEYS:
        return False, None
    if val is None:
        return True, None
    if isinstance(val, bool):
        return False, "boolean"
    if isinstance(val, (int, float)):
        return False, "number"
    if isinstance(val, dict):
        if not val:
            return True, "object"
        schema_prop_keys = {
            "type", "description", "items", "properties", "required", "enum", "default",
            "title", "nullable", "format", "minLength", "maxLength", "minimum", "maximum",
            "exclusiveMinimum", "exclusiveMaximum", "minItems", "maxItems", "uniqueItems",
            "additionalProperties", "pattern", "examples", "example", "const", "$ref",
            "anyOf", "oneOf", "allOf", "$defs", "definitions",
        }
        if ("type" in val or "$ref" in val or "anyOf" in val or "oneOf" in val) and set(val.keys()).issubset(schema_prop_keys):
            return True, _norm_schema_type(val.get("type"))
        if all(inspect_contract_placeholder(sk, sv)[0] for sk, sv in val.items()):
            return True, "object"
        return False, None
    if isinstance(val, list):
        if not val:
            return True, "array"
        if len(val) == 1:
            item = val[0]
            if isinstance(item, str):
                il = item.strip().lower()
                if il in SCHEMA_TYPE_TOKENS or inspect_contract_placeholder(key, item)[0]:
                    return True, "array"
            elif isinstance(item, dict) and item and all(
                inspect_contract_placeholder(sk, sv)[0] for sk, sv in item.items()
            ):
                return True, "array"
        elif all(isinstance(x, str) and x.strip().lower() in SCHEMA_TYPE_TOKENS for x in val):
            return True, "array"
        return False, None
    if isinstance(val, str):
        s = val.strip()
        sl = s.lower()
        if not s:
            return True, "string"
        if k_low in CONTRACT_LITERAL_TAG_KEYS:
            if sl in ("string", "str", "tbd", "todo", "placeholder", "待填写", "待补充"):
                return True, "string"
            return False, None
        if sl in REAL_STATUS_VALUES:
            return False, "string"
        if sl in SCHEMA_TYPE_TOKENS:
            return True, SCHEMA_TYPE_TOKENS[sl]
        if sl in SINGLE_WORD_PLACEHOLDER_NOUNS:
            return True, SINGLE_WORD_PLACEHOLDER_NOUNS[sl]
        if PIPE_ENUM_PLACEHOLDER_RE.match(s):
            return True, "string"
        if _is_plus_field_spec(s):
            return True, "array"
        if (
            (s.startswith("<") and s.endswith(">"))
            or (s.startswith("[") and s.endswith("]") and len(s) <= 40)
            or re.match(r"^(?:todo|tbd|fill\s+in|to\s+be\s+filled|placeholder|待填写|待补充)\b", sl)
        ):
            return True, _infer_type_from_desc(s)
        if re.search(r"[\u4e00-\u9fff]", s) and len(s) <= 80:
            if ZH_SCHEMA_DESC_RE.search(s) and not re.search(r"[=\[\]{}]|。", s):
                return True, _infer_type_from_desc(s)
        if " " in s and len(s) <= 140:
            looks_like_real_prose = (
                s.endswith((".", "!", "?"))
                or bool(re.search(r"[=\[\]{};]|https?://|\d", s))
                or len(s.split()) > 16
            )
            if not looks_like_real_prose and (EN_SCHEMA_DESC_RE.match(s) or _EN_SCHEMA_PHRASE_RE.search(s)):
                return True, _infer_type_from_desc(s)
    return False, None


def coerce_to_contract_type(value: Any, expected_type: Optional[str]) -> Any:
    if expected_type is None:
        return value
    et = expected_type.lower()
    if et == "array":
        if isinstance(value, list):
            return value
        if value in (None, ""):
            return []
        if isinstance(value, dict):
            return [value] if value else []
        return [value]
    if et == "object":
        if isinstance(value, dict):
            return value
        if isinstance(value, list):
            return {"items": value, "count": len(value)}
        if isinstance(value, str):
            return {"text": value} if value else {}
        return {} if value is None else {"value": value}
    if et == "string":
        if isinstance(value, str):
            return value[:12000]
        if value is None:
            return ""
        return json.dumps(value, ensure_ascii=False)[:12000]
    if et == "integer":
        if isinstance(value, bool):
            return int(value)
        if isinstance(value, (int, float)):
            return int(value)
        if isinstance(value, str):
            try:
                return int(float(value.strip()))
            except ValueError:
                pass
        if isinstance(value, (list, dict)):
            return len(value)
        return 0
    if et == "number":
        if isinstance(value, bool):
            return int(value)
        if isinstance(value, (int, float)):
            return value
        if isinstance(value, str):
            s = value.strip()
            try:
                f = float(s)
                return int(f) if (f.is_integer() and "." not in s and "e" not in s.lower()) else f
            except ValueError:
                pass
        if isinstance(value, (list, dict)):
            return len(value)
        return 0
    if et == "boolean":
        if isinstance(value, bool):
            return value
        if isinstance(value, str):
            low = value.strip().lower()
            if low in {"false", "0", "no", "n", "off", "null", "none", ""}:
                return False
            if low in {"true", "1", "yes", "y", "on"}:
                return True
        return bool(value)
    return value


def _default_for_type(expected_type: Optional[str]) -> Any:
    if expected_type == "array":
        return []
    if expected_type == "object":
        return {}
    if expected_type == "boolean":
        return False
    if expected_type in ("integer", "number"):
        return 0
    return ""


def discover_requested_output_files(case_data: Optional[Dict[str, Any]], task_text: str = "") -> List[str]:
    """Discover explicit output filenames requested under /app/output/ from case.json or task.md."""
    found: List[str] = []
    seen = set()
    allowed = {".md", ".json", ".jsonl", ".csv", ".txt"}

    def add_cand(raw: str) -> None:
        s = raw.strip().strip("`'\"()[]<>.,;:")
        if s.startswith("/app/output/"):
            s = s[len("/app/output/"):]
        elif s.startswith("output/"):
            s = s[len("output/"):]
        s = s.lstrip("/")
        if not s or ".." in s or ":" in s or s.startswith("~"):
            return
        p = Path(s)
        if p.suffix.lower() not in allowed:
            return
        norm = p.as_posix()
        if norm not in seen:
            seen.add(norm)
            found.append(norm)

    def walk(obj: Any) -> None:
        if isinstance(obj, str):
            if "/app/output/" in obj or Path(obj).suffix.lower() in allowed:
                add_cand(obj)
        elif isinstance(obj, list):
            for x in obj:
                walk(x)
        elif isinstance(obj, dict):
            for k, v in obj.items():
                if any(tok in k.lower() for tok in ("file", "deliverable", "output", "path", "artifact")):
                    walk(v)

    if isinstance(case_data, dict):
        oc = case_data.get("output_contract")
        if isinstance(oc, dict):
            for fk in ("required_files", "deliverable_files", "expected_files", "output_files", "deliverables"):
                if fk in oc:
                    walk(oc[fk])
        for tk in ("expected_outputs", "deliverables", "output_files", "required_files"):
            if tk in case_data:
                walk(case_data[tk])

    if task_text:
        for m in re.finditer(r"/app/output/([A-Za-z0-9_.\-/]+\.(?:md|json|jsonl|csv|txt))", task_text):
            add_cand(m.group(1))
        for line in task_text.splitlines():
            if re.search(r"(?:输出|写入|保存|生成|交付|deliver|write|save|output|produce|export)", line, re.IGNORECASE):
                for m in re.finditer(r"`([A-Za-z0-9_.\-/]+\.(?:md|json|jsonl|csv|txt))`", line):
                    cand = m.group(1)
                    if not cand.startswith("input/") and cand not in ("case.json", "task.md"):
                        add_cand(cand)
    return found


def _slim_value_preserving_type(val: Any, max_str: int, max_list: int, depth: int = 0) -> Any:
    """Recursively shrink strings/lists while strictly preserving JSON types and non-null values."""
    if isinstance(val, str):
        if len(val) <= max_str:
            return val
        suffix = "... [see structured_notes.md]"
        cut = max(0, max_str - len(suffix))
        return (val[:cut].rstrip() + suffix) if cut >= 24 else val[:max_str]
    if isinstance(val, list):
        trimmed = val[:max_list]
        if depth >= 3:
            return [
                _slim_value_preserving_type(x, max(80, max_str // 2), max(1, max_list // 2), depth + 1)
                if isinstance(x, (str, list, dict))
                else x
                for x in trimmed
            ]
        return [_slim_value_preserving_type(x, max_str, max_list, depth + 1) for x in trimmed]
    if isinstance(val, dict):
        if depth >= 3:
            out_d: Dict[str, Any] = {}
            for dk, dv in list(val.items())[:12]:
                if isinstance(dv, str):
                    out_d[dk] = _slim_value_preserving_type(dv, min(max_str, 160), 2, depth + 1)
                elif isinstance(dv, (int, float, bool)) or dv is None:
                    out_d[dk] = dv
                elif isinstance(dv, list):
                    out_d[dk] = [_slim_value_preserving_type(x, 120, 2, depth + 1) for x in dv[:2]]
                elif isinstance(dv, dict):
                    out_d[dk] = {"keys": list(dv.keys())[:8], "count": len(dv)}
            return out_d
        return {dk: _slim_value_preserving_type(dv, max_str, max_list, depth + 1) for dk, dv in val.items()}
    return val


def _summarize_bulky_dict(v: Dict[str, Any], max_str: int = 200) -> Dict[str, Any]:
    """Compact an oversized dict while keeping dict type, key inventory, and file pointers."""
    if "paper_card" in v and "section_summaries" in v:
        return {
            "metadata": v.get("metadata") if isinstance(v.get("metadata"), dict) else {},
            "paper_card_keys": list((v.get("paper_card") or {}).keys())[:25],
            "section_count": len(v.get("section_summaries") or []),
            "condition_boundaries_count": len(v.get("condition_boundaries") or []),
            "knowledge_items_count": len(v.get("knowledge_items") or []),
            "full_file": "structured_notes.json",
            "markdown_file": "structured_notes.md",
        }
    compact_d: Dict[str, Any] = {
        "compacted": True,
        "key_count": len(v),
        "keys_preview": list(v.keys())[:20],
        "full_file": "structured_notes.json",
        "markdown_file": "structured_notes.md",
    }
    # Preserve a few concise scalar summaries if present
    kept = 0
    for dk, dv in v.items():
        if dk in compact_d or kept >= 5:
            continue
        if isinstance(dv, (int, float, bool)):
            compact_d[dk] = dv
            kept += 1
        elif isinstance(dv, str) and dv:
            compact_d[dk] = _slim_value_preserving_type(dv, max_str, 2)
            kept += 1
    return compact_d


def compact_result_payload(
    packed: Dict[str, Any],
    max_bytes: int = 58000,
    protected_keys: Optional[Sequence[str]] = None,
) -> Tuple[Dict[str, Any], bool, int]:
    """Keep /app/output/result.json strictly compact (< 60 KB) while keeping all contract fields intact."""
    def _sz(obj: Any) -> int:
        return len((json.dumps(obj, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))

    cur = _sz(packed)
    if cur <= max_bytes:
        return packed, False, cur

    core_immutable = {
        "case_id", "output_contract", "status", "preserved_contract_fields",
    }
    protected = set(protected_keys or ()) | core_immutable | {
        "partial_limits", "sources", "uncertainty", "change_records",
        "verification_summary", "artifacts", "structured_notes_summary",
    }
    comp = json.loads(json.dumps(packed, ensure_ascii=False))

    # Stage 1: compact bulky embedded structured_notes / long markdown strings
    for k, v in list(comp.items()):
        if k in protected:
            continue
        if isinstance(v, str) and len(v) > 4000:
            comp[k] = v[:4000].rstrip() + "\n\n[Truncated for compact result.json; full text in structured_notes.md]"
        elif k in ("structured_notes", "notes") and isinstance(v, dict) and _sz(v) > 15000:
            comp[k] = _summarize_bulky_dict(v)

    if _sz(comp) <= max_bytes:
        return comp, True, _sz(comp)

    # Stage 2: cap long lists, strings, and bulky dicts on non-protected keys
    for k, v in list(comp.items()):
        if k in protected:
            continue
        if isinstance(v, list) and len(v) > 15:
            comp[k] = v[:15]
        elif isinstance(v, str) and len(v) > 1800:
            comp[k] = v[:1800].rstrip() + "\n[Truncated; see structured_notes.md]"
        elif isinstance(v, dict) and _sz(v) > 12000:
            comp[k] = _slim_value_preserving_type(v, max_str=300, max_list=5)

    if _sz(comp) <= max_bytes:
        return comp, True, _sz(comp)

    # Stage 3a: progressive type-preserving shrink across non-protected keys (largest first)
    for max_list, max_str, dict_limit in ((10, 800, 6000), (5, 400, 3000), (3, 200, 1500), (1, 120, 600)):
        if _sz(comp) <= max_bytes:
            break
        ranked = sorted(
            [k for k in comp if k not in protected],
            key=lambda k: _sz(comp[k]),
            reverse=True,
        )
        for k in ranked:
            if _sz(comp) <= max_bytes:
                break
            v = comp[k]
            if isinstance(v, dict) and _sz(v) > dict_limit:
                comp[k] = _summarize_bulky_dict(v, max_str=max_str)
                if _sz(comp[k]) > dict_limit:
                    comp[k] = {"compacted": True, "key_count": len(v), "full_file": "structured_notes.json"}
            elif isinstance(v, list):
                comp[k] = _slim_value_preserving_type(v, max_str=max_str, max_list=max_list)
            elif isinstance(v, str) and len(v) > max_str:
                comp[k] = _slim_value_preserving_type(v, max_str=max_str, max_list=max_list)

    if _sz(comp) <= max_bytes:
        return comp, True, _sz(comp)

    # Stage 3b: shrink bulky auxiliary lists & oversized protected/override keys while preserving types
    if isinstance(comp.get("uncertainty"), list) and len(comp["uncertainty"]) > 15:
        comp["uncertainty"] = _slim_value_preserving_type(comp["uncertainty"], max_str=200, max_list=15)
    if isinstance(comp.get("change_records"), list) and len(comp["change_records"]) > 8:
        comp["change_records"] = comp["change_records"][-8:]
    if isinstance(comp.get("partial_limits"), list) and len(comp["partial_limits"]) > 10:
        comp["partial_limits"] = _slim_value_preserving_type(comp["partial_limits"], max_str=200, max_list=10)

    if _sz(comp) <= max_bytes:
        return comp, True, _sz(comp)

    # Progressively shrink any remaining large keys (except core_immutable) while preserving exact JSON types
    for max_list, max_str, dict_limit in ((8, 1000, 4000), (3, 300, 1500), (1, 120, 400), (0, 60, 150)):
        if _sz(comp) <= max_bytes:
            break
        ranked = sorted(
            [k for k in comp if k not in core_immutable],
            key=lambda k: _sz(comp[k]),
            reverse=True,
        )
        for k in ranked:
            if _sz(comp) <= max_bytes:
                break
            v = comp[k]
            if isinstance(v, dict) and _sz(v) > dict_limit:
                if max_list == 0:
                    comp[k] = {"full_file": "structured_notes.json"}
                else:
                    comp[k] = _summarize_bulky_dict(v, max_str=max_str)
            elif isinstance(v, list):
                if max_list == 0:
                    comp[k] = [] if k not in ("artifacts", "sources") else comp[k][:2]
                else:
                    comp[k] = _slim_value_preserving_type(v, max_str=max_str, max_list=max_list)
            elif isinstance(v, str) and len(v) > max_str:
                comp[k] = _slim_value_preserving_type(v, max_str=max_str, max_list=max_list)

    return comp, True, _sz(comp)


def _get_raw_contract_spec(oc: Any, defaults: Dict[str, Any], fname: str) -> Any:
    raw_spec = defaults.get(fname)
    if isinstance(oc, dict):
        if isinstance(oc.get("properties"), dict) and fname in oc["properties"]:
            return oc["properties"][fname]
        if (
            isinstance(oc.get("schema"), dict)
            and isinstance(oc["schema"].get("properties"), dict)
            and fname in oc["schema"]["properties"]
        ):
            return oc["schema"]["properties"][fname]
        if fname in oc:
            return oc[fname]
    return raw_spec


def _align_pipe_enum_value(raw_spec: str, candidate: Any) -> Any:
    """Align a semantic string candidate to a pipe-delimited enum spec (e.g. pass|partial|fail) when clear."""
    if not isinstance(candidate, str):
        return candidate
    options = [opt.strip() for opt in raw_spec.split("|") if opt.strip()]
    if not options:
        return candidate
    cand_low = candidate.strip().lower()
    for opt in options:
        if opt.lower() == cand_low:
            return opt
    groups = (
        {"supported", "completed", "pass", "passed", "ok", "yes", "true", "verified"},
        {"uncertain", "partial", "cannot_determine", "inconclusive", "mixed", "unknown"},
        {"unsupported", "failed", "fail", "no", "false", "rejected", "blocked"},
    )
    for grp in groups:
        if cand_low in grp:
            for opt in options:
                if opt.lower() in grp:
                    return opt
    return candidate


def find_contract_placeholder_leaks(case_data: Dict[str, Any], result_dict: Dict[str, Any]) -> List[str]:
    """Detect any contract field still holding a raw placeholder string, template, schema dict, or null."""
    leaks: List[str] = []
    if not isinstance(case_data, dict):
        return leaks
    defaults, fields = extract_contract_defaults(case_data)
    oc = case_data.get("output_contract")
    for fname in fields:
        if fname in ("case_id", "output_contract"):
            continue
        raw_spec = _get_raw_contract_spec(oc, defaults, fname)
        is_ph, _ = inspect_contract_placeholder(fname, raw_spec)
        if not is_ph:
            continue
        if fname not in result_dict:
            leaks.append(f"Missing contract field: {fname}")
            continue
        val = result_dict[fname]
        if val is None:
            leaks.append(f"Contract field '{fname}' is null")
            continue
        if isinstance(val, str):
            if val.strip():
                if isinstance(raw_spec, str) and val.strip() == raw_spec.strip():
                    leaks.append(f"Contract field '{fname}' leaked placeholder string: {val!r}")
                elif inspect_contract_placeholder(fname, val)[0]:
                    leaks.append(f"Contract field '{fname}' leaked placeholder value: {val!r}")
        elif isinstance(val, list):
            if val and inspect_contract_placeholder(fname, val)[0]:
                leaks.append(f"Contract field '{fname}' leaked placeholder array template: {val!r}")
        elif isinstance(val, dict):
            if val and inspect_contract_placeholder(fname, val)[0]:
                leaks.append(f"Contract field '{fname}' leaked placeholder object template: {val!r}")
    return leaks

REPORTING_STATUSES = {"reported", "not_reported", "cannot_determine"}
VERIFICATION_MODES = {"machine_checkable", "human_review_required"}


def utc_now_iso() -> str:
    """Return current UTC ISO-8601 timestamp."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def ensure_dir(path: Path) -> Path:
    """Create directory and parents if missing."""
    path.mkdir(parents=True, exist_ok=True)
    return path


def read_text_utf8(path: Path) -> str:
    """Read text file cleanly as UTF-8 with BOM and fallback tolerance."""
    raw = path.read_bytes()
    for enc in ("utf-8-sig", "utf-8", "gb18030", "latin-1"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def write_text_utf8(path: Path, text: str) -> None:
    """Write text as UTF-8 with LF newlines."""
    ensure_dir(path.parent)
    with path.open("w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)


def read_json(path: Path) -> Any:
    """Read JSON file as UTF-8."""
    return json.loads(read_text_utf8(path))


def write_json(path: Path, data: Any) -> None:
    """Write formatted UTF-8 JSON file."""
    ensure_dir(path.parent)
    text = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    write_text_utf8(path, text)


def sha256_file(path: Path) -> str:
    """Compute SHA-256 hex digest of a file."""
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def import_pymupdf() -> Optional[Any]:
    """Import pymupdf without triggering fitz deprecation warning."""
    try:
        import pymupdf  # type: ignore

        return pymupdf
    except Exception:
        try:
            import warnings

            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                import fitz as pymupdf  # type: ignore

            return pymupdf
        except Exception:
            return None


def probe_environment() -> Dict[str, Any]:
    """Probe available PDF/DOCX/OCR/rendering backends."""
    pymupdf_mod = import_pymupdf()

    def _has_module(name: str) -> bool:
        try:
            __import__(name)
            return True
        except Exception:
            return False

    pdf_backends: List[str] = []
    if pymupdf_mod is not None:
        pdf_backends.append("pymupdf")
    if _has_module("pdfplumber"):
        pdf_backends.append("pdfplumber")
    if shutil.which("pdftotext"):
        pdf_backends.append("pdftotext")
    if _has_module("pypdf"):
        pdf_backends.append("pypdf")

    ocr_backends: List[str] = []
    if _has_module("pytesseract") and shutil.which("tesseract"):
        ocr_backends.append("pytesseract")
    elif shutil.which("tesseract"):
        ocr_backends.append("tesseract_cli")

    render_backends: List[str] = []
    if pymupdf_mod is not None:
        render_backends.append("pymupdf")
    if shutil.which("pdftoppm"):
        render_backends.append("pdftoppm")

    docx_backends: List[str] = []
    if _has_module("docx"):
        docx_backends.append("python-docx")
    docx_backends.append("stdlib_zip_xml")

    return {
        "python_version": sys.version.split()[0],
        "platform": platform.system(),
        "skill_root": str(SKILL_ROOT),
        "pdf_backends": pdf_backends,
        "ocr_backends": ocr_backends,
        "render_backends": render_backends,
        "docx_backends": docx_backends,
        "html_backends": ["stdlib_html_parser"],
        "has_yaml": _has_module("yaml"),
        "has_pil": _has_module("PIL"),
    }


def normalize_text(text: str) -> str:
    """Normalize ligatures, special dashes/quotes, and whitespace."""
    if not text:
        return ""
    s = unicodedata.normalize("NFKC", text)
    s = s.translate(LIGATURE_TRANSLATION)
    s = re.sub(r"[ \t\r\f\v]+", " ", s)
    s = re.sub(r"\n{3,}", "\n\n", s)
    return s.strip()


def normalize_for_quote_match(text: str) -> str:
    """Aggressive normalization for verbatim quote matching tolerant to PDF artifacts."""
    if not text:
        return ""
    s = normalize_text(text).lower()
    # Join broken line-wrap hyphens when surrounded by letters
    s = re.sub(r"([a-z])-\s+([a-z])", r"\1\2", s)
    # Normalize spaces around common punctuation
    s = re.sub(r"\s+", " ", s)
    # Strip outer quotes / brackets sometimes added around quotes
    s = s.strip(" \"'`[]()")
    return s


def strip_punct_spaces(text: str) -> str:
    """Keep only alphanumeric and CJK characters for fallback substring checks."""
    s = normalize_for_quote_match(text)
    return re.sub(r"[^0-9a-z\u4e00-\u9fff]+", "", s)


def tokenize_multilingual(text: str) -> List[str]:
    """Tokenize English words, numbers, and CJK characters/bigrams."""
    s = normalize_for_quote_match(text)
    tokens: List[str] = []
    for match in re.finditer(r"[a-z0-9]+(?:[._/-][a-z0-9]+)*|[\u4e00-\u9fff]+", s):
        tok = match.group(0)
        if re.match(r"^[\u4e00-\u9fff]+$", tok):
            if len(tok) == 1:
                tokens.append(tok)
            else:
                # Emit individual CJK chars so short CJK snippets match reliably
                tokens.extend(list(tok))
        else:
            tokens.append(tok)
    return tokens


def repair_hyphenation(lines: Sequence[str]) -> str:
    """Join wrapped PDF lines while repairing cross-line hyphenation cleanly."""
    if not lines:
        return ""
    cleaned = [normalize_text(line) for line in lines if normalize_text(line)]
    if not cleaned:
        return ""
    out = cleaned[0]
    for nxt in cleaned[1:]:
        m_end = re.search(r"([A-Za-z]+)-$", out)
        m_start = re.match(r"^([a-z][A-Za-z]*)", nxt)
        if m_end and m_start:
            prefix = m_end.group(1).lower()
            if prefix in KNOWN_HYPHEN_PREFIXES:
                out = out + nxt
            else:
                out = out[:-1] + nxt
        elif out and nxt and _is_cjk(out[-1]) and _is_cjk(nxt[0]):
            out = out + nxt
        else:
            out = out + " " + nxt
    return re.sub(r"\s+", " ", out).strip()


def _is_cjk(ch: str) -> bool:
    code = ord(ch)
    return (0x4E00 <= code <= 0x9FFF) or (0x3400 <= code <= 0x4DBF)


def estimate_tokens(text: str) -> int:
    """Rough conservative token estimate for English + Chinese text."""
    if not text:
        return 0
    cjk_count = sum(1 for ch in text if _is_cjk(ch))
    other_count = len(text) - cjk_count
    return int(cjk_count * 1.1 + other_count / 3.6) + 1


# Regex patterns for scientific references, numbers, and acronyms
RE_FIG_REF = re.compile(
    r"\b(?:Fig(?:ure|s)?\.?\s*\d+[A-Za-z]?|Extended\s+Data\s+Fig\.?\s*\d+[A-Za-z]?|"
    r"Supplementary\s+Fig(?:ure)?\.?\s*\d+[A-Za-z]?)|(?:图\s*\d+[A-Za-z]?)",
    re.IGNORECASE,
)
RE_TABLE_REF = re.compile(
    r"\b(?:Table\s*\d+[A-Za-z]?|Supplementary\s+Table\s*\d+[A-Za-z]?)|(?:表\s*\d+[A-Za-z]?)",
    re.IGNORECASE,
)
RE_EQ_REF = re.compile(
    r"\b(?:Eq(?:uation|s)?\.?\s*\(?\d+[A-Za-z]?\)?)|(?:(?:公式|式)\s*\(?\d+[A-Za-z]?\)?)",
    re.IGNORECASE,
)
RE_CITATION = re.compile(
    r"\[(?:\d+(?:\s*[-–,]\s*\d+)*)\]|"
    r"\([A-Z][A-Za-z\-]+(?:\s+et\s+al\.?)?,?\s*(?:19|20)\d{2}[a-z]?(?:;\s*[A-Z][A-Za-z\-]+(?:\s+et\s+al\.?)?,?\s*(?:19|20)\d{2}[a-z]?)*\)"
)

_UNIT_SYMBOLS = (
    "%", "‰", "ppm", "ppb", "wt%", "mol%", "at%", "K", "°C", "C", "A", "mA", "μA", "uA",
    "V", "mV", "kV", "S", "mS", "μS", "uS", "m", "cm", "mm", "um", "μm", "nm", "km",
    "s", "ms", "us", "μs", "ns", "ps", "min", "h", "kg", "g", "mg", "μg", "ug",
    "L", "mL", "μL", "uL", "M", "mM", "μM", "uM", "mol", "mmol", "μmol", "umol",
    "Pa", "mPa", "hPa", "kPa", "MPa", "GPa", "eV", "meV", "keV", "MeV",
    "Hz", "mHz", "kHz", "MHz", "GHz", "W", "mW", "kW", "J", "kJ", "Wh", "Ah", "mAh",
)
_UNIT_SYMBOL = "(?:" + "|".join(re.escape(u) for u in sorted(_UNIT_SYMBOLS, key=len, reverse=True)) + ")"
# Distinguish a compact range (1 MHz-1 Hz) from a product (mS cm-1).
_UNIT_POWER = r"(?:\^[+-]?\d+|[+-]\d+|[23])"
_NUMBER_UNIT = (
    rf"{_UNIT_SYMBOL}(?:\^[+-]?\d+|[23])?"
    rf"(?:[ \t]*/[ \t]*{_UNIT_SYMBOL}{_UNIT_POWER}?|[ \t]+{_UNIT_SYMBOL}{_UNIT_POWER})*"
)
RE_NUMBER_TOKEN = re.compile(
    r"(?<![A-Za-z0-9_.])"
    r"([-+]?(?:\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?|\.\d+))"
    r"(?:\s*(?:[x×*]\s*10\^?\s*([-+]?\d+)|[eE]([-+]?\d+)))?"
    rf"\s*({_NUMBER_UNIT})?"
    r"(?![A-Za-z0-9_])"
)
_SHARED_UNIT_CONNECTOR = re.compile(r"[ \t]*(?:±|\+/-|-|~|to)[ \t]*", re.IGNORECASE)
_TABLE_HEADER_UNIT = re.compile(rf"\(\s*({_NUMBER_UNIT})\s*\)\s*$")

RE_ACRONYM_EN = re.compile(
    r"\b([A-Z][A-Za-z0-9\-]+(?:\s+(?:[A-Za-z0-9\-]+)){1,6})\s*\(([A-Z][A-Z0-9\-]{1,10})\)"
)
RE_ACRONYM_ZH = re.compile(
    r"([\u4e00-\u9fffA-Za-z0-9\-]{2,20})\s*[（(]([A-Z][A-Z0-9\-]{1,10})[）)]"
)

ACRONYM_STOPWORDS = {
    "FIG", "FIGS", "EQ", "EQS", "TAB", "SEC", "REF", "REFS", "NO", "ET", "AL",
    "USA", "UK", "EU", "CN", "II", "III", "IV", "VI", "VII", "VIII", "IX", "XI",
}


def extract_refs(text: str) -> Dict[str, List[str]]:
    """Extract normalized figure, table, equation, and citation references."""
    norm = normalize_text(text)

    def _dedup(items: Iterable[str]) -> List[str]:
        seen = set()
        out = []
        for item in items:
            clean = re.sub(r"\s+", " ", item.strip())
            key = clean.lower()
            if clean and key not in seen:
                seen.add(key)
                out.append(clean)
        return out

    return {
        "figure_refs": _dedup(m.group(0) for m in RE_FIG_REF.finditer(norm)),
        "table_refs": _dedup(m.group(0) for m in RE_TABLE_REF.finditer(norm)),
        "equation_refs": _dedup(m.group(0) for m in RE_EQ_REF.finditer(norm)),
        "citations": _dedup(m.group(0) for m in RE_CITATION.finditer(norm)),
    }


def parse_numeric_value(raw_num: str, exp1: Optional[str], exp2: Optional[str]) -> Optional[float]:
    """Parse numeric token string into float."""
    try:
        base = float(raw_num.replace(",", ""))
        exp = exp1 if exp1 is not None else exp2
        if exp is not None:
            return base * (10.0 ** int(exp))
        return base
    except Exception:
        return None


def extract_numbers(text: str, ignore_structural_labels: bool = False) -> List[Dict[str, Any]]:
    """Extract numeric tokens with normalized values and optional units."""
    norm = normalize_text(text)
    masked = norm
    if ignore_structural_labels:
        # Mask out structural references like Fig. 1, Table 2, Section 3.1, p. 4, [12], (2023)
        masked = re.sub(
            r"\b(?:Fig(?:ure|s)?|Table|Tab|Eq(?:uation|s)?|Sec(?:tion)?|Section|Chapter|Appendix|Page|p|pp)\.?\s*\(?\d+(?:\.\d+)*[A-Za-z]?\)?",
            " ",
            masked,
            flags=re.IGNORECASE,
        )
        masked = re.sub(r"(?:图|表|公式|式|第)\s*\d+(?:\.\d+)*[章节条]?", " ", masked)
        masked = re.sub(r"\[(?:\d+(?:\s*[-,]\s*\d+)*)\]", " ", masked)
        masked = re.sub(r"\bp\d+_b\d+\b", " ", masked)
        masked = re.sub(r"\bsec_\d+\b", " ", masked)
        masked = re.sub(r"\b(?:d\d+_)?p\d+_b\d+\b", " ", masked)

    results: List[Dict[str, Any]] = []
    previous_end = 0
    for m in RE_NUMBER_TOKEN.finditer(masked):
        raw_num, exp1, exp2, unit = m.group(1), m.group(2), m.group(3), m.group(4) or ""
        val = parse_numeric_value(raw_num, exp1, exp2)
        if val is None:
            continue
        raw_full = m.group(0).strip()
        # In "4.8 ± 0.2 mS cm-1" and "25-60 °C", the ending unit applies
        # to both quantities. The raw token still reflects the source text.
        if results and not results[-1]["unit"] and unit and _SHARED_UNIT_CONNECTOR.fullmatch(masked[previous_end:m.start()]):
            results[-1].update(unit=unit, is_percent=unit == "%", has_decimal_or_unit=True)
        results.append(
            {
                "raw": raw_full,
                "value": val,
                "unit": unit,
                "is_percent": unit == "%",
                "has_decimal_or_unit": ("." in raw_num) or bool(unit) or (exp1 is not None) or (exp2 is not None),
            }
        )
        previous_end = m.end()
    return results


def extract_table_numbers(text: str) -> List[Dict[str, Any]]:
    """Recover units declared in the headers of a flattened JATS table."""
    caption_and_header, *rows = normalize_text(text).split(" ; ")
    if not rows or " | " not in caption_and_header:
        return extract_numbers(text, ignore_structural_labels=True)
    # Table captions and headers share a line. Column delimiters are kept by the indexer.
    header = caption_and_header.split(" - ", 1)[-1]
    header_units = [_TABLE_HEADER_UNIT.search(cell) for cell in header.split(" | ")]
    results = extract_numbers(caption_and_header, ignore_structural_labels=True)
    for row in rows:
        cells = row.split(" | ")
        if len(cells) != len(header_units):
            results.extend(extract_numbers(row, ignore_structural_labels=True))
            continue
        for cell, header_unit in zip(cells, header_units):
            numbers = extract_numbers(cell, ignore_structural_labels=True)
            if header_unit and len(numbers) == 1 and not numbers[0]["unit"] and numbers[0]["raw"] == cell.strip():
                unit = header_unit.group(1)
                numbers[0].update(unit=unit, is_percent=unit == "%", has_decimal_or_unit=True)
            results.extend(numbers)
    return results


def extract_acronyms_from_text(text: str) -> List[Tuple[str, str]]:
    """Extract (acronym, expansion) pairs from English or Chinese scientific text."""
    norm = normalize_text(text)
    pairs: List[Tuple[str, str]] = []
    seen = set()

    for m in RE_ACRONYM_EN.finditer(norm):
        expansion = m.group(1).strip()
        acr = m.group(2).strip()
        if acr.upper() in ACRONYM_STOPWORDS or len(acr) < 2:
            continue
        # Basic sanity: at least half of uppercase letters in acronym should appear in expansion words
        words = [w for w in re.split(r"[\s\-]+", expansion) if w]
        if len(words) < 2 or len(words) > 8:
            continue
        initials = "".join(w[0].upper() for w in words if w and w[0].isalnum())
        acr_alpha = "".join(ch for ch in acr if ch.isalpha())
        if not acr_alpha:
            continue
        matches = sum(1 for ch in acr_alpha if ch in initials or ch.lower() in expansion.lower())
        if matches >= max(2, int(len(acr_alpha) * 0.6)):
            # Trim leading stopwords from expansion
            trimmed = _trim_expansion_to_acronym(words, acr_alpha)
            key = (acr.upper(), trimmed.lower())
            if key not in seen:
                seen.add(key)
                pairs.append((acr, trimmed))

    for m in RE_ACRONYM_ZH.finditer(norm):
        expansion = m.group(1).strip()
        acr = m.group(2).strip()
        if acr.upper() in ACRONYM_STOPWORDS or len(acr) < 2:
            continue
        key = (acr.upper(), expansion.lower())
        if key not in seen:
            seen.add(key)
            pairs.append((acr, expansion))

    return pairs


def _trim_expansion_to_acronym(words: List[str], acr_alpha: str) -> str:
    """Trim leading unrelated words before the acronym's first letter match."""
    first_ch = acr_alpha[0].upper()
    for idx in range(len(words) - 1, -1, -1):
        # Find earliest word close to right size starting with first_ch
        if words[idx][0].upper() == first_ch and (len(words) - idx) >= len(acr_alpha) - 1:
            candidate = words[idx:]
            if len(candidate) <= len(acr_alpha) + 3:
                return " ".join(candidate)
    return " ".join(words)


def extract_contract_defaults(case_data: Dict[str, Any]) -> Tuple[Dict[str, Any], List[str]]:
    """Extract all required/template output_contract fields from case.json.

    Returns (defaults_map, field_names) so result.json preserves every original
    output_contract field regardless of whether output_contract is written as
    a flat template dict, a {required_fields: [...]} spec, or a JSON Schema.
    """
    defaults: Dict[str, Any] = {}
    field_names: List[str] = []

    def _add(k: str, v: Any) -> None:
        if k not in defaults:
            defaults[k] = v
            field_names.append(k)

    if not isinstance(case_data, dict):
        return defaults, field_names

    if "case_id" in case_data:
        _add("case_id", case_data["case_id"])

    oc = case_data.get("output_contract")
    if isinstance(oc, dict):
        # JSON Schema style: {"properties": {...}, "required": [...]}
        props = oc.get("properties")
        if isinstance(props, dict):
            for k, spec in props.items():
                default_val: Any = None
                if isinstance(spec, dict):
                    if "default" in spec:
                        default_val = spec["default"]
                    else:
                        t = spec.get("type")
                        if t == "array":
                            default_val = []
                        elif t == "object":
                            default_val = {}
                        elif t == "string":
                            default_val = ""
                        elif t == "boolean":
                            default_val = False
                _add(k, default_val)

        # Explicit fields dict or list
        fields = oc.get("fields")
        if isinstance(fields, dict):
            for k, v in fields.items():
                _add(k, v)
        elif isinstance(fields, list):
            for k in fields:
                if isinstance(k, str):
                    _add(k, None)

        for list_key in ("required", "required_fields", "required_top_level_fields", "optional_fields"):
            items = oc.get(list_key)
            if isinstance(items, list):
                for k in items:
                    if isinstance(k, str):
                        _add(k, None)

        if isinstance(oc.get("schema"), dict):
            sprops = oc["schema"].get("properties")
            if isinstance(sprops, dict):
                for k, spec in sprops.items():
                    _add(k, spec)
            for list_key in ("required", "required_fields", "required_top_level_fields"):
                items = oc["schema"].get(list_key)
                if isinstance(items, list):
                    for k in items:
                        if isinstance(k, str):
                            _add(k, None)

        # Direct template keys in output_contract
        for k, v in oc.items():
            if k not in CONTRACT_SCHEMA_META_KEYS and k not in {"fields"}:
                _add(k, v)
    elif isinstance(oc, list):
        for k in oc:
            if isinstance(k, str):
                _add(k, None)

    return defaults, field_names


def merge_contract_result(
    case_data: Dict[str, Any],
    existing_result: Optional[Dict[str, Any]],
    updates: Dict[str, Any],
    change_record: Optional[Dict[str, Any]] = None,
    auto_alias_pool: Optional[Dict[str, Any]] = None,
    contract_values: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Build or update result.json preserving all output_contract fields with ZERO placeholder/null leaks."""
    defaults, contract_fields = extract_contract_defaults(case_data)
    explicit_vals = contract_values if isinstance(contract_values, dict) else {}
    alias_pool = auto_alias_pool if isinstance(auto_alias_pool, dict) else {}
    oc = case_data.get("output_contract") if isinstance(case_data, dict) else None
    result: Dict[str, Any] = {}

    # 1. Seed non-placeholder literal tags from defaults; typed empty defaults for placeholders
    field_expected_types: Dict[str, Optional[str]] = {}
    field_is_placeholder: Dict[str, bool] = {}
    field_raw_specs: Dict[str, Any] = {}
    seeded_defaults: set[str] = set()
    for k, v in defaults.items():
        raw_spec = _get_raw_contract_spec(oc, defaults, k)
        is_ph, exp_t = inspect_contract_placeholder(k, raw_spec)
        field_is_placeholder[k] = is_ph
        field_expected_types[k] = exp_t
        field_raw_specs[k] = raw_spec
        if not is_ph:
            result[k] = v
        else:
            result[k] = _default_for_type(exp_t)
            seeded_defaults.add(k)

    # 2. Preserve previously recorded non-placeholder values
    if isinstance(existing_result, dict):
        for k, v in existing_result.items():
            if k == "output_contract":
                continue
            is_ph_prev, _ = inspect_contract_placeholder(k, v)
            if k in field_is_placeholder and field_is_placeholder[k]:
                if v is None or is_ph_prev:
                    continue
                if k in seeded_defaults:
                    seeded_val = result.get(k)
                    if type(v) is type(seeded_val) and v == seeded_val:
                        # Still holds only the early-checkpoint typed empty default (e.g. False / 0 / "" / [] / {})
                        continue
                    seeded_defaults.discard(k)
            result[k] = v

    # 3. Apply new updates (do not clobber existing real values with None)
    for k, v in updates.items():
        if v is None and k in result and result[k] not in (None, "", [], {}):
            continue
        result[k] = v
        if v not in (None, "", [], {}):
            seeded_defaults.discard(k)

    # 4. Resolve every declared output_contract key via explicit override -> semantic alias -> guarded fuzzy -> typed non-null default
    for fname in contract_fields:
        if fname in ("case_id", "output_contract"):
            continue
        exp_t = field_expected_types.get(fname)
        is_ph = field_is_placeholder.get(fname, False)

        if fname in explicit_vals:
            result[fname] = coerce_to_contract_type(explicit_vals[fname], exp_t)
            seeded_defaults.discard(fname)
            continue
        if not is_ph:
            continue

        cur_val = result.get(fname)
        cur_is_ph, _ = inspect_contract_placeholder(fname, cur_val)
        if fname not in seeded_defaults and cur_val not in (None, "", [], {}) and not cur_is_ph:
            if exp_t is not None:
                result[fname] = coerce_to_contract_type(cur_val, exp_t)
            continue

        norm_k = re.sub(r"[^a-z0-9]+", "_", fname.strip().lower()).strip("_")
        if norm_k in alias_pool and alias_pool[norm_k] is not None:
            raw_cand = alias_pool[norm_k]
            raw_spec = field_raw_specs.get(fname)
            if isinstance(raw_spec, str) and PIPE_ENUM_PLACEHOLDER_RE.match(raw_spec.strip()):
                raw_cand = _align_pipe_enum_value(raw_spec, raw_cand)
            result[fname] = coerce_to_contract_type(raw_cand, exp_t)
            seeded_defaults.discard(fname)
            continue

        # Scalar / Boolean Fuzzy-Match Ban:
        # Never fuzzy-match scalar/boolean keys to collection/dict objects!
        is_scalar_or_bool = (
            exp_t in ("boolean", "integer", "number")
            or bool(_SCALAR_OR_BOOL_KEY_RE.search(norm_k))
        )
        if not is_scalar_or_bool:
            fuzzy_val = None
            for tok, pkey in (
                ("paper_card", "paper_card"),
                ("card", "paper_card"),
                ("section", "section_summaries"),
                ("outline", "section_summaries"),
                ("condition", "condition_boundaries"),
                ("boundar", "condition_boundaries"),
                ("premise", "condition_boundaries"),
                ("knowledge", "knowledge_items"),
                ("concept", "knowledge_items"),
                ("answer", "answers"),
                ("question", "answers"),
                ("evidence_location", "evidence_locations"),
                ("evidence", "evidence_anchors"),
                ("anchor", "evidence_anchors"),
                ("provenance", "evidence_anchors"),
                ("deliverable", "deliverables"),
                ("artifact", "artifacts"),
                ("unreported", "unreported"),
                ("gap", "gaps"),
                ("conflict", "conflicts"),
                ("uncertain", "uncertainty"),
                ("limitation", "uncertainty"),
                ("verdict", "verdict"),
                ("markdown", "notes_markdown"),
                ("summary", "summary"),
                ("digest", "summary"),
                ("note", "structured_notes"),
                ("source", "sources"),
                ("verif", "verification_summary"),
                ("audit", "verification_summary"),
            ):
                if tok in norm_k and pkey in alias_pool and alias_pool[pkey] is not None:
                    fuzzy_val = alias_pool[pkey]
                    break
            if fuzzy_val is not None:
                raw_spec = field_raw_specs.get(fname)
                if isinstance(raw_spec, str) and PIPE_ENUM_PLACEHOLDER_RE.match(raw_spec.strip()):
                    fuzzy_val = _align_pipe_enum_value(raw_spec, fuzzy_val)
                result[fname] = coerce_to_contract_type(fuzzy_val, exp_t)
                seeded_defaults.discard(fname)
                continue

        # Fallback: non-null typed default (never null, never leaked description string)
        if result.get(fname) is None or inspect_contract_placeholder(fname, result.get(fname))[0]:
            result[fname] = _default_for_type(exp_t)

    # 5. Apply any additional explicit --contract-values keys not already coerced in Step 4
    contract_fields_set = set(contract_fields)
    for ek, ev in explicit_vals.items():
        if ek not in ("case_id", "output_contract") and ek not in contract_fields_set:
            result[ek] = ev

    # Ensure core Harbor contract fields always exist
    if "case_id" not in result or not result["case_id"]:
        result["case_id"] = case_data.get("case_id", "standalone_case")
    result.setdefault("status", "partial")
    result.setdefault("sources", [])
    result.setdefault("uncertainty", [])
    result.setdefault("change_records", [])

    # Preserve exact unmodified original output_contract object
    if isinstance(case_data, dict) and "output_contract" in case_data:
        result["output_contract"] = json.loads(json.dumps(case_data["output_contract"], ensure_ascii=False))
    if contract_fields:
        result["preserved_contract_fields"] = contract_fields

    if change_record is not None:
        records = list(result.get("change_records") or [])
        records.append(change_record)
        result["change_records"] = records

    return result
