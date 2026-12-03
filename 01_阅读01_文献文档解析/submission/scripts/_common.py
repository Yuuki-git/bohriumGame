#!/usr/bin/env python3
"""Shared utilities for the Literature Document Parsing skill.

Provides backend discovery, path resolution, atomic JSON I/O, Unicode/math
text normalization, garble/PUA detection, geometry helpers, and Harbor
contract preservation utilities.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

sys.dont_write_bytecode = True

SKILL_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = Path(__file__).resolve().parent
SCHEMAS_DIR = SKILL_ROOT / "schemas"
REFERENCES_DIR = SKILL_ROOT / "references"

# Standard ligatures and typography replacements that preserve exact scientific meaning
LIGATURE_MAP = {
    "\ufb00": "ff",
    "\ufb01": "fi",
    "\ufb02": "fl",
    "\ufb03": "ffi",
    "\ufb04": "ffl",
    "\ufb05": "st",
    "\ufb06": "st",
    "\u00a0": " ",
    "\u2009": " ",
    "\u200a": " ",
    "\u202f": " ",
    "\ufeff": "",
    "\u00ad": "-",  # preserve soft hyphen as '-' so compound words & line-break dehyphenation work
}

# Common legacy PDF Symbol font codepoint mappings when font name indicates Symbol
SYMBOL_FONT_MAP = {
    "a": "α", "b": "β", "g": "γ", "d": "δ", "e": "ε", "z": "ζ",
    "h": "η", "q": "θ", "i": "ι", "k": "κ", "l": "λ", "m": "μ",
    "n": "ν", "x": "ξ", "p": "π", "r": "ρ", "s": "σ", "t": "τ",
    "u": "υ", "f": "φ", "c": "χ", "y": "ψ", "w": "ω",
    "G": "Γ", "D": "Δ", "Q": "Θ", "L": "Λ", "X": "Ξ", "P": "Π",
    "S": "Σ", "F": "Φ", "Y": "Ψ", "W": "Ω",
    "\u00b1": "±", "\u00b4": "×", "\u00b8": "÷", "\u00b9": "≠",
    "\u00a3": "≤", "\u00b3": "≥", "\u00bb": "≈", "\u00a5": "∞",
    "\u00b6": "∂", "\u00d1": "∇", "\u00e5": "∑", "\u00f2": "∫",
    "\u00d6": "√", "\u00ae": "→", "\u00ac": "←", "\u00ab": "↔",
}

CID_PATTERN = re.compile(r"\(cid:\d+\)")
CONTROL_CHAR_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
MATH_SYMBOL_RE = re.compile(
    r"[α-ωΑ-Ω∀∂∃∅∇∈∉∋∏∑−√∝∞∠∧∨∩∪∫∬∮≈≠≡≤≥≪≫⊂⊃⊆⊇⊕⊗⊥⋅±×÷→←↔⇒⇔]"
)
GREEK_RE = re.compile(r"[α-ωΑ-Ω]")


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def import_pymupdf() -> Any:
    """Import pymupdf cleanly without triggering deprecated fitz warnings."""
    try:
        import pymupdf  # type: ignore
        return pymupdf
    except ImportError:
        try:
            import fitz  # type: ignore
            return fitz
        except ImportError:
            return None


def import_optional(module_name: str) -> Any:
    try:
        return __import__(module_name)
    except Exception:
        return None


def detect_backends(resources_yaml: Optional[Path] = None) -> Dict[str, Any]:
    """Probe available Python libraries, CLI tools, and optional resources.yaml."""
    pymupdf = import_pymupdf()
    pdfplumber = import_optional("pdfplumber")
    pypdf = import_optional("pypdf")
    pil = import_optional("PIL")
    numpy = import_optional("numpy")
    pytesseract = import_optional("pytesseract")
    yaml_mod = import_optional("yaml")

    cli_tools = {}
    for cmd in ("pdftotext", "pdftohtml", "pdftoppm", "pdfinfo", "tesseract", "gs"):
        found = shutil.which(cmd)
        cli_tools[cmd] = found

    tesseract_langs: List[str] = []
    if cli_tools["tesseract"]:
        try:
            proc = subprocess.run(
                [cli_tools["tesseract"], "--list-langs"],
                capture_output=True,
                text=True,
                timeout=10,
                check=False,
            )
            lines = (proc.stdout + "\n" + proc.stderr).splitlines()
            for line in lines:
                line = line.strip()
                if line and not line.lower().startswith("list of available"):
                    if re.match(r"^[a-zA-Z0-9_-]{2,20}$", line):
                        tesseract_langs.append(line)
        except Exception:
            pass

    resources_info: Dict[str, Any] = {"found": False, "path": None}
    candidate_paths: List[Path] = []
    if resources_yaml:
        candidate_paths.append(resources_yaml)
    candidate_paths.extend([
        Path("/environment/resources.yaml"),
        Path("environment/resources.yaml"),
        SKILL_ROOT.parent / "environment" / "resources.yaml",
    ])
    for rp in candidate_paths:
        if rp.is_file():
            resources_info["found"] = True
            resources_info["path"] = str(rp)
            try:
                raw = rp.read_text(encoding="utf-8")
                if yaml_mod is not None:
                    parsed = yaml_mod.safe_load(raw)
                    resources_info["keys"] = list(parsed.keys()) if isinstance(parsed, dict) else []
                else:
                    resources_info["line_count"] = len(raw.splitlines())
            except Exception as exc:
                resources_info["parse_error"] = str(exc)
            break

    python_libs = {
        "pymupdf": getattr(pymupdf, "__version__", None) if pymupdf else None,
        "pdfplumber": getattr(pdfplumber, "__version__", None) if pdfplumber else None,
        "pypdf": getattr(pypdf, "__version__", None) if pypdf else None,
        "PIL": getattr(pil, "__version__", None) if pil else None,
        "numpy": getattr(numpy, "__version__", None) if numpy else None,
        "pytesseract": getattr(pytesseract, "__version__", None) if pytesseract else None,
    }

    extraction_order: List[str] = []
    if pymupdf:
        extraction_order.append("pymupdf")
    if pdfplumber:
        extraction_order.append("pdfplumber")
    if cli_tools["pdftohtml"] or cli_tools["pdftotext"]:
        extraction_order.append("poppler")
    if pypdf:
        extraction_order.append("pypdf")

    ocr_available = bool(cli_tools["tesseract"] or pytesseract)
    render_available = bool(pymupdf or cli_tools["pdftoppm"])

    return {
        "python_version": sys.version.split()[0],
        "platform": sys.platform,
        "python_libs": python_libs,
        "cli_tools": cli_tools,
        "tesseract_langs": tesseract_langs,
        "extraction_order": extraction_order,
        "recommended_backend": extraction_order[0] if extraction_order else "none",
        "ocr_available": ocr_available,
        "render_available": render_available,
        "resources_yaml": resources_info,
    }


def read_json(path: Path) -> Any:
    with path.open("r", encoding="utf-8") as fh:
        return json.load(fh)


def write_json_atomic(path: Path, data: Any) -> None:
    """Write UTF-8 JSON atomically via temp file in same directory."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=2)
            fh.write("\n")
        os.replace(tmp_name, path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def write_text_atomic(path: Path, text: str) -> None:
    """Write UTF-8 text atomically."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
        os.replace(tmp_name, path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        while True:
            chunk = fh.read(65536)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def normalize_text(text: str, font_name: str = "") -> str:
    """Normalize ligatures, spaces, and optional Symbol-font characters without fabricating text."""
    if not text:
        return ""
    if font_name and "symbol" in font_name.lower() and "math" not in font_name.lower():
        mapped = []
        for ch in text:
            mapped.append(SYMBOL_FONT_MAP.get(ch, ch))
        text = "".join(mapped)
    for src, dst in LIGATURE_MAP.items():
        if src in text:
            text = text.replace(src, dst)
    text = CONTROL_CHAR_RE.sub("", text)
    # Collapse horizontal runs of spaces while keeping newlines intact
    text = re.sub(r"[ \t]+", " ", text)
    return text


def analyze_garble(text: str) -> Dict[str, Any]:
    """Detect replacement chars, PUA glyphs, CID tokens, and suspicious encoding noise."""
    if not text:
        return {
            "total_chars": 0,
            "replacement_chars": 0,
            "pua_chars": 0,
            "cid_tokens": 0,
            "control_chars": 0,
            "garble_count": 0,
            "garble_ratio": 0.0,
            "is_garbled": False,
        }
    non_ws = [c for c in text if not c.isspace()]
    total = len(non_ws)
    replacement = sum(1 for c in non_ws if c == "\ufffd")
    pua = sum(1 for c in non_ws if 0xE000 <= ord(c) <= 0xF8FF)
    cid_matches = CID_PATTERN.findall(text)
    cid_count = len(cid_matches)
    ctrl = len(CONTROL_CHAR_RE.findall(text))
    garble_count = replacement + pua + cid_count + ctrl
    ratio = (garble_count / total) if total > 0 else 0.0
    is_garbled = (garble_count >= 5 and ratio >= 0.04) or ratio >= 0.08 or cid_count >= 3
    return {
        "total_chars": total,
        "replacement_chars": replacement,
        "pua_chars": pua,
        "cid_tokens": cid_count,
        "control_chars": ctrl,
        "garble_count": garble_count,
        "garble_ratio": round(ratio, 4),
        "is_garbled": is_garbled,
    }


def round_bbox(bbox: Sequence[float], digits: int = 2) -> List[float]:
    return [round(float(v), digits) for v in bbox[:4]]


def bbox_area(bbox: Sequence[float]) -> float:
    return max(0.0, float(bbox[2]) - float(bbox[0])) * max(0.0, float(bbox[3]) - float(bbox[1]))


def bbox_intersection_area(a: Sequence[float], b: Sequence[float]) -> float:
    x0 = max(float(a[0]), float(b[0]))
    y0 = max(float(a[1]), float(b[1]))
    x1 = min(float(a[2]), float(b[2]))
    y1 = min(float(a[3]), float(b[3]))
    if x1 <= x0 or y1 <= y0:
        return 0.0
    return (x1 - x0) * (y1 - y0)


def bbox_overlap_ratio(inner: Sequence[float], outer: Sequence[float]) -> float:
    area = bbox_area(inner)
    if area <= 1e-6:
        return 0.0
    return bbox_intersection_area(inner, outer) / area


def bbox_union(boxes: Iterable[Sequence[float]]) -> List[float]:
    xs0, ys0, xs1, ys1 = [], [], [], []
    for b in boxes:
        xs0.append(float(b[0]))
        ys0.append(float(b[1]))
        xs1.append(float(b[2]))
        ys1.append(float(b[3]))
    if not xs0:
        return [0.0, 0.0, 0.0, 0.0]
    return round_bbox([min(xs0), min(ys0), max(xs1), max(ys1)])


def parse_page_spec(page_spec: Optional[str], total_pages: int) -> List[int]:
    """Parse 1-based page specification like '1-3,5,8-10' into sorted unique 1-based indices."""
    if not page_spec or page_spec.strip().lower() in ("all", "*"):
        return list(range(1, total_pages + 1))
    selected = set()
    for part in page_spec.split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            a_str, b_str = part.split("-", 1)
            a = int(a_str.strip()) if a_str.strip() else 1
            b = int(b_str.strip()) if b_str.strip() else total_pages
            for p in range(max(1, a), min(total_pages, b) + 1):
                selected.add(p)
        else:
            p = int(part)
            if 1 <= p <= total_pages:
                selected.add(p)
    return sorted(selected)


def discover_input_pdfs(
    explicit_pdf: Optional[Path],
    case_path: Optional[Path],
    case_data: Optional[Dict[str, Any]],
) -> List[Path]:
    """Find PDF files from explicit CLI path, case.json, manifest files, or /input directory."""
    candidates: List[Path] = []
    seen = set()

    def add_if_pdf(p: Path) -> None:
        try:
            rp = p.resolve()
        except Exception:
            rp = p
        if rp.is_file() and rp.suffix.lower() == ".pdf" and str(rp) not in seen:
            seen.add(str(rp))
            candidates.append(rp)

    if explicit_pdf:
        add_if_pdf(explicit_pdf)
        if not candidates and explicit_pdf.exists():
            # Keep non-pdf explicit file if passed (e.g. corrupt test file)
            candidates.append(explicit_pdf.resolve())
            seen.add(str(explicit_pdf.resolve()))

    base_dirs: List[Path] = []
    if case_path and case_path.exists():
        base_dirs.append(case_path.parent)
    if Path("/input").is_dir() and (not base_dirs or Path("/input").resolve() != base_dirs[0].resolve()):
        if case_path is None:
            base_dirs.append(Path("/input"))

    def walk_obj(obj: Any, extra_dirs: Sequence[Path] = ()) -> None:
        search_dirs = list(extra_dirs) + base_dirs
        if isinstance(obj, str):
            if obj.lower().endswith(".pdf"):
                p = Path(obj)
                if p.is_absolute():
                    add_if_pdf(p)
                else:
                    for bd in search_dirs:
                        add_if_pdf(bd / p)
        elif isinstance(obj, dict):
            for v in obj.values():
                walk_obj(v, extra_dirs)
        elif isinstance(obj, list):
            for item in obj:
                walk_obj(item, extra_dirs)

    if case_data:
        walk_obj(case_data)

    # Also check corpus-manifest.json / material.json for referenced PDFs
    for bd in base_dirs:
        if bd.is_dir():
            for mf_name in ("corpus-manifest.json", "material.json", "primary-material.json", "secondary-material.json"):
                mf = bd / mf_name
                if mf.is_file():
                    try:
                        mf_data = read_json(mf)
                        walk_obj(mf_data, extra_dirs=(mf.parent,))
                    except Exception:
                        pass

    # Scan case directory for any PDFs not listed explicitly
    for bd in base_dirs:
        if bd.is_dir():
            for p in sorted(bd.rglob("*.pdf")):
                add_if_pdf(p)

    return candidates


# ---------------------------------------------------------------------------
# V3 Output Contract Handling: Placeholder Detection, Semantic Auto-Mapping,
# Type Coercion, Filename Discovery, and Compact Result Enforcement
# ---------------------------------------------------------------------------

CONTRACT_DIRECTIVE_KEYS = {
    "required_fields",
    "required_top_level_fields",
    "required",
    "required_files",
    "deliverable_files",
    "expected_files",
    "output_files",
    "properties",
    "fields",
    "schema",
    "$schema",
    "$id",
    "additionalProperties",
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
    "custom_evaluator_tag",
}

JSON_SCHEMA_PROPERTY_KEYS = {
    "type",
    "description",
    "items",
    "properties",
    "required",
    "enum",
    "default",
    "format",
    "title",
    "nullable",
    "minItems",
    "maxItems",
    "minimum",
    "maximum",
    "additionalProperties",
    "example",
    "examples",
}

SCHEMA_TYPE_TOKENS: Dict[str, Optional[str]] = {
    "string": "string",
    "str": "string",
    "text": "string",
    "markdown": "string",
    "md": "string",
    "html": "string",
    "plain_text": "string",
    "plaintext": "string",
    "array": "array",
    "list": "array",
    "array<object>": "array",
    "array<string>": "array",
    "array<dict>": "array",
    "list[object]": "array",
    "list[dict]": "array",
    "list[string]": "array",
    "list[str]": "array",
    "object[]": "array",
    "string[]": "array",
    "str[]": "array",
    "object": "object",
    "dict": "object",
    "map": "object",
    "json": "object",
    "json_object": "object",
    "record": "object",
    "mapping": "object",
    "number": "number",
    "float": "number",
    "double": "number",
    "numeric": "number",
    "integer": "integer",
    "int": "integer",
    "boolean": "boolean",
    "bool": "boolean",
    "any": None,
    "null": None,
    "none": None,
    "tbd": None,
    "todo": None,
    "n/a": None,
    "placeholder": None,
    "required": None,
    "optional": None,
}

# Single-word collection/type nouns treated as placeholders on non-literal-tag contract keys
SINGLE_WORD_COLLECTION_TYPES: Dict[str, str] = {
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
    "anchors": "array",
    "locations": "array",
    "sources": "array",
    "references": "array",
    "equations": "array",
    "formulas": "array",
    "figures": "array",
    "footnotes": "array",
    "artifacts": "array",
    "deliverables": "array",
    "warnings": "array",
    "limitations": "array",
    "findings": "array",
    "documents": "array",
    "paragraphs": "array",
    "blocks": "array",
    "path": "string",
    "file": "string",
    "text": "string",
    "markdown": "string",
    "json": "object",
}

PIPE_ENUM_RE = re.compile(r"^[a-zA-Z0-9_-]+(?:\s*\|\s*[a-zA-Z0-9_-]+)+$")
PLUS_TOKEN_RE = re.compile(r"^[a-z][a-z0-9_-]{1,35}$")
PLURAL_COLLECTION_NOUN_RE = re.compile(
    r"\b(?:items|gaps|parameters|locations|files|entries|records|notes|sections|tables|"
    r"quotes|citations|conflicts|paths|anchors|sources|references|equations|formulas|"
    r"figures|footnotes|artifacts|deliverables|warnings|limitations|findings|documents|"
    r"paragraphs|blocks|steps|issues|errors|questions|answers)\b",
    re.IGNORECASE,
)
EN_SCHEMA_NOUN_RE = re.compile(
    r"\b(?:list|array|object|dict|map|string|text|summary|outline|structure|section|table|"
    r"equation|formula|figure|caption|footnote|reference|citation|metadata|markdown|json|"
    r"parameter|item|entry|record|note|quote|gap|conflict|path|file|artifact|deliverable|"
    r"answer|finding|evidence|anchor|location|result|output|report|data|field|document|"
    r"block|paragraph|page|step|limitation|uncertainty|warning|verdict|status|draft)s?\b",
    re.IGNORECASE,
)
EN_SCHEMA_PHRASE_RE = re.compile(
    r"(?:\bnot reported\b|\bnot stated\b|\bnot specified\b|\bmissing\b|\bunreported\b|"
    r"\bwith steps\b|\bwith sources\b|\bwith provenance\b|\bwith page\b|\bwith quotes\b|"
    r"\bwith citations\b|\bwith anchors\b|\bwith locations\b|\bwith evidence\b|"
    r"\bwith captions\b|\bwith rationale\b|\bmust include\b|\bshould contain\b|"
    r"\bto be filled\b|\bfor each\b|\bextracted\b)",
    re.IGNORECASE,
)
EN_NARRATIVE_VERB_RE = re.compile(
    r"\b(?:is|are|was|were|has|have|had|cannot|could|did|does|appears|shows|reports|found|measured|observed)\b",
    re.IGNORECASE,
)

KNOWN_SEMANTIC_CONTRACT_KEYS = {
    "sections", "section_tree", "headings", "outline", "toc", "table_of_contents",
    "chapters", "document_structure", "structure",
    "tables", "extracted_tables", "table_list", "tables_summary",
    "stitched_tables", "continued_tables", "cross_page_tables", "merged_tables",
    "equations", "formulas", "math", "display_equations", "equations_summary",
    "figures", "figure_captions", "captions", "figs", "table_captions",
    "footnotes", "notes", "references", "bibliography", "citations", "refs",
    "running_elements", "headers_footers", "running_headers",
    "metadata", "bibliographic_metadata", "doc_metadata", "paper_metadata", "front_matter",
    "title", "paper_title", "document_title", "authors", "author_list",
    "affiliations", "abstract", "keywords",
    "blocks", "paragraphs", "text_blocks", "reading_order", "content_blocks",
    "parsed_text", "full_text", "text", "extracted_text", "body_text", "content",
    "markdown", "parsed_markdown", "document_markdown",
    "pages", "page_info", "page_layout", "page_diagnostics",
    "triage", "triage_report", "pdf_triage", "ocr", "ocr_pages", "ocr_results",
    "documents", "docs", "parsed_documents", "corpus",
    "parsed_result", "result", "extraction", "parsed_document", "parse_result",
    "answers", "qa", "qa_results", "responses", "findings", "key_findings", "extracted_fields",
    "evidence", "anchors", "provenance", "citation_anchors", "locations",
    "evidence_locations", "evidence_anchors", "source_locations", "quote_locations", "quotes",
    "sources", "source_files", "inputs", "input_files",
    "uncertainty", "uncertainties", "unreported", "unreported_items",
    "missing", "missing_items", "missing_information", "limitations", "warnings", "gaps", "manual_review_items",
    "audit", "audit_summary", "audit_report", "quality_checks", "verification", "self_check",
    "deliverables", "artifacts", "output_files", "files",
    "summary", "overview", "executive_summary", "status", "parse_status", "case_status", "verdict", "overall_verdict", "audit_verdict",
    "change_records", "changelog",
    "page_count", "num_pages", "total_pages", "pages_count",
    "table_count", "num_tables", "total_tables", "tables_count",
    "stitched_table_count", "continued_table_count", "merged_table_count",
    "section_count", "num_sections", "total_sections", "sections_count",
    "equation_count", "num_equations", "total_equations", "equations_count", "formula_count",
    "document_count", "num_documents", "total_documents", "doc_count", "documents_count",
    "figure_count", "figure_caption_count", "num_figures",
    "footnote_count", "num_footnotes",
    "reference_count", "num_references", "citation_count",
    "block_count", "paragraph_count", "num_blocks", "running_element_count",
    "readable", "is_readable", "document_readable", "pdf_readable",
    "has_pdf_pages", "document_class",
}

ZH_SCHEMA_DESC_RE = re.compile(
    r"(?:章节|结构|目录|表格|公式|图表|题注|脚注|参考|文献|元数据|标题|作者|摘要|正文|全文|段落|"
    r"页码|页数|定位|证据|来源|答案|回答|问题|解析|提取|结果|总结|概要|不确定|未报告|缺失|局限|"
    r"审计|核验|校验|检查|文件|产物|清单|列表|数组|对象|字典|字符串|文本|布尔|是否|可读|数量|个数|"
    r"计数|整数|数字|数值|待填|待补|必填|可选|说明|描述|内容|状态|记录)"
)

EN_SCHEMA_DESC_RE = re.compile(
    r"^(?:a |an |the )?(?:list|array|object|dict|map|string|text|summary|structured|extracted|"
    r"parsed|full|complete|markdown|json|boolean|number|integer|count|table|section|answer|"
    r"evidence|source|uncertainty|unreported|missing|omitted|deliverable|artifact|output|path|file|"
    r"metadata|citation|reference|item|entry|record|note|quote|gap|conflict|parameter|method|"
    r"draft|verdict|status|location|anchor|figure|equation|formula|footnote|finding|limitation)s?\b",
    re.IGNORECASE,
)


def _normalize_schema_type(raw_type: Any) -> Optional[str]:
    if isinstance(raw_type, list):
        non_null = [t for t in raw_type if isinstance(t, str) and t.lower() != "null"]
        raw_type = non_null[0] if non_null else None
    if isinstance(raw_type, str):
        return SCHEMA_TYPE_TOKENS.get(raw_type.strip().lower(), raw_type.strip().lower())
    return None


def _is_plus_field_spec(s: str) -> bool:
    """Detect plus-joined field specs like 'source_id + paragraph_id + quote'."""
    if " + " not in s or len(s) > 140 or re.search(r"[.!?;=]", s):
        return False
    parts = [p.strip() for p in re.split(r"\s+\+\s+", s)]
    if len(parts) < 2:
        return False
    if not all(PLUS_TOKEN_RE.match(p) for p in parts):
        return False
    if not any(p.islower() or "_" in p for p in parts):
        return False
    return True


def _infer_type_from_description(desc: str) -> Optional[str]:
    sl = desc.strip().lower()
    if sl in SCHEMA_TYPE_TOKENS:
        return SCHEMA_TYPE_TOKENS[sl]
    if sl in SINGLE_WORD_COLLECTION_TYPES:
        return SINGLE_WORD_COLLECTION_TYPES[sl]
    if re.search(r"(?:列表|数组|清单|条目|集合|\barray\b|\blist\b|\[\])", sl):
        return "array"
    if re.search(r"(?:对象|字典|映射|\bobject\b|\bdict\b|\bmap\b|\bjson object\b)", sl):
        return "object"
    if re.search(r"(?:布尔|是否|\bboolean\b|\bbool\b)", sl):
        return "boolean"
    if re.search(r"(?:数量|个数|页数|计数|\binteger\b|\bcount\b)", sl):
        return "integer"
    if re.search(r"(?:\bnumber\b|\bfloat\b|\bscore\b|\bratio\b)", sl):
        return "number"
    if re.search(r"(?:字符串|全文|正文|文本|markdown|\bstring\b|\bplain text\b)", sl):
        return "string"
    return None


def _infer_english_phrase_type(desc: str) -> str:
    """Infer 'array' vs 'string' (or explicit type) for a short descriptive English schema phrase."""
    inferred = _infer_type_from_description(desc)
    if inferred is not None:
        return inferred
    sl = desc.strip().lower()
    head = re.split(r"\b(?:with|for|from|in|of|per|by)\b", sl, maxsplit=1)[0].strip()
    if PLURAL_COLLECTION_NOUN_RE.search(head):
        return "array"
    return "string"


def inspect_contract_placeholder(key: str, val: Any) -> Tuple[bool, Optional[str]]:
    """Determine if a contract field value is a schema placeholder/description rather than a literal tag.

    Detects all 5 Harbor flat-contract placeholder classes:
    (a) Pipe-delimited enums: 'supported|unsupported|uncertain', 'pass|partial|fail' -> (True, 'string')
    (b) Single-word collection/type nouns on non-literal-tag keys: 'files', 'items', 'path', 'json', etc.
    (c) Plus-joined field specs: 'source_id + paragraph_id + quote' -> (True, 'array')
    (d) Short descriptive English/Chinese phrases: 'items not reported', 'methods section with steps', '章节结构'
    (e) Array/object template placeholders: [], ['string'], [{'item': 'string', 'source': 'string'}], {}

    Returns (is_placeholder, expected_type).
    """
    k_low = key.strip().lower()
    if key in CONTRACT_DIRECTIVE_KEYS or k_low in CONTRACT_DIRECTIVE_KEYS:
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
        # JSON Schema property descriptor dict
        if "type" in val and set(val.keys()).issubset(JSON_SCHEMA_PROPERTY_KEYS):
            return True, _normalize_schema_type(val.get("type"))
        # Dict whose values are all placeholders (e.g. {"q1": "string"})
        if all(inspect_contract_placeholder(subk, v)[0] for subk, v in val.items()):
            return True, "object"
        return False, None

    if isinstance(val, list):
        if not val:
            return True, "array"
        if len(val) == 1:
            item = val[0]
            if isinstance(item, str):
                it_low = item.strip().lower()
                if (
                    it_low in SCHEMA_TYPE_TOKENS
                    or it_low in SINGLE_WORD_COLLECTION_TYPES
                    or inspect_contract_placeholder(key, item)[0]
                ):
                    return True, "array"
            if isinstance(item, dict) and item and all(
                inspect_contract_placeholder(subk, v)[0]
                for subk, v in item.items()
            ):
                return True, "array"
        return False, None

    if isinstance(val, str):
        s = val.strip()
        sl = s.lower()
        if not s:
            return True, "string"

        # Preserve literal metadata tags like format="json", deliverable_version="v2-test", contract_id="c1"
        if k_low in CONTRACT_LITERAL_TAG_KEYS:
            if sl in ("string", "str", "tbd", "todo", "placeholder", "待填写", "待补充") or PIPE_ENUM_RE.match(s):
                return True, "string"
            return False, None

        if sl in (
            "completed", "partial", "blocked", "failed", "cannot_determine",
            "ok", "pass", "fail", "supported", "unsupported", "uncertain",
        ):
            return False, "string"

        # (a) Pipe-delimited enum placeholders (e.g. 'supported|unsupported|uncertain', 'pass|partial|fail')
        if PIPE_ENUM_RE.match(s):
            return True, "string"

        # (b) Schema type tokens & single-word collection/type nouns on non-literal-tag keys
        if sl in SCHEMA_TYPE_TOKENS:
            return True, SCHEMA_TYPE_TOKENS[sl]
        if sl in SINGLE_WORD_COLLECTION_TYPES:
            return True, SINGLE_WORD_COLLECTION_TYPES[sl]

        # (c) Plus-joined field specs (e.g. 'source_id + paragraph_id + quote')
        if _is_plus_field_spec(s):
            return True, "array"

        # Bracketed/angle placeholders or explicit TODO markers
        if (s.startswith("<") and s.endswith(">")) or (s.startswith("[") and s.endswith("]") and len(s) <= 40):
            return True, _infer_type_from_description(s[1:-1])
        if re.match(r"^(?:todo|tbd|fill\s+in|to\s+be\s+filled|placeholder|待填写|待补充)\b", sl):
            return True, _infer_type_from_description(s)

        # (d-zh) Chinese schema descriptions
        if re.search(r"[\u4e00-\u9fff]", s) and len(s) <= 80:
            if ZH_SCHEMA_DESC_RE.search(s):
                return True, _infer_type_from_description(s)

        # (d-en) Short descriptive English phrases (avoid misfiring on anchored/narrative prose)
        if " " in s and len(s) <= 140 and not re.search(r"\[[^\]]*\|[^\]]*\]", s):
            is_directive_phrase = bool(
                re.search(r"(?:\bmust include\b|\bshould contain\b|\bto be filled\b|\bfor each\b)", sl)
            )
            has_narrative_verb = bool(EN_NARRATIVE_VERB_RE.search(s))
            if is_directive_phrase:
                return True, _infer_english_phrase_type(s)
            if not has_narrative_verb and len(s.split()) <= 14:
                if EN_SCHEMA_PHRASE_RE.search(s):
                    return True, _infer_english_phrase_type(s)
                if EN_SCHEMA_DESC_RE.match(s):
                    words = s.split()
                    is_title_case_non_schema = (
                        len(words) >= 2
                        and all(w[:1].isupper() for w in words if w and w[0].isalpha())
                        and not EN_SCHEMA_NOUN_RE.search(" ".join(words[1:]))
                    )
                    if not is_title_case_non_schema:
                        return True, _infer_english_phrase_type(s)

    return False, None


def extract_contract_field_specs(orig_contract: Any) -> Tuple[bool, Dict[str, Dict[str, Any]]]:
    """Parse flat description dicts, list contracts, required_fields lists, and JSON Schema properties uniformly.

    Returns (is_json_schema_envelope, field_specs_dict).
    """
    specs: Dict[str, Dict[str, Any]] = {}
    if isinstance(orig_contract, list):
        for item in orig_contract:
            if isinstance(item, str):
                fname = item.strip()
                if fname and fname not in ("case_id", "output_contract") and fname not in specs:
                    specs[fname] = {
                        "source": "list_contract",
                        "raw_spec": None,
                        "is_placeholder": True,
                        "expected_type": None,
                        "required": True,
                    }
        return False, specs
    if not isinstance(orig_contract, dict):
        return False, specs

    is_json_schema = bool(
        isinstance(orig_contract.get("properties"), dict)
        and (orig_contract.get("type") == "object" or "$schema" in orig_contract)
    )

    required_set: set = set()
    for req_key in ("required_fields", "required_top_level_fields", "required"):
        req_val = orig_contract.get(req_key)
        if isinstance(req_val, list):
            for item in req_val:
                if isinstance(item, str) and item.strip():
                    required_set.add(item.strip())
    if isinstance(orig_contract.get("schema"), dict):
        for req_key in ("required_fields", "required_top_level_fields", "required"):
            req_val = orig_contract["schema"].get(req_key)
            if isinstance(req_val, list):
                for item in req_val:
                    if isinstance(item, str) and item.strip():
                        required_set.add(item.strip())

    # 1) JSON Schema properties (top-level or nested under schema.properties)
    prop_sources: List[Dict[str, Any]] = []
    if isinstance(orig_contract.get("properties"), dict):
        prop_sources.append(orig_contract["properties"])
    if isinstance(orig_contract.get("schema"), dict) and isinstance(orig_contract["schema"].get("properties"), dict):
        prop_sources.append(orig_contract["schema"]["properties"])
    if isinstance(orig_contract.get("fields"), dict):
        prop_sources.append(orig_contract["fields"])

    for props in prop_sources:
        for fname, fspec in props.items():
            if fname in ("case_id", "output_contract"):
                continue
            is_ph, exp_t = inspect_contract_placeholder(fname, fspec)
            if isinstance(fspec, dict) and "type" in fspec:
                is_ph = True
                exp_t = _normalize_schema_type(fspec.get("type"))
            specs[fname] = {
                "source": "properties",
                "raw_spec": fspec,
                "is_placeholder": is_ph,
                "expected_type": exp_t,
                "required": fname in required_set or True,
            }

    # 2) Direct keys on flat output_contract dict (skip JSON Schema structural keywords when JSON Schema)
    schema_envelope_skip = {"type", "title", "description", "$schema", "$id", "properties", "required", "additionalProperties", "schema"}
    for k, v in orig_contract.items():
        if k in ("case_id", "output_contract"):
            continue
        if is_json_schema and k in schema_envelope_skip:
            continue
        if k in CONTRACT_DIRECTIVE_KEYS:
            # Keep directive keys mirrored as literal metadata when flat contract (backward compat)
            if not is_json_schema and k not in specs:
                specs[k] = {
                    "source": "directive",
                    "raw_spec": v,
                    "is_placeholder": False,
                    "expected_type": None,
                    "required": False,
                }
            continue
        is_ph, exp_t = inspect_contract_placeholder(k, v)
        if k not in specs:
            specs[k] = {
                "source": "flat",
                "raw_spec": v,
                "is_placeholder": is_ph,
                "expected_type": exp_t,
                "required": k in required_set or is_ph,
            }

    # 3) Lists in required_fields / required_top_level_fields / required / fields
    for list_key in ("required_fields", "required_top_level_fields", "required", "fields"):
        val = orig_contract.get(list_key)
        if isinstance(val, list):
            for fname in val:
                if isinstance(fname, str) and fname not in ("case_id", "output_contract") and fname not in specs:
                    specs[fname] = {
                        "source": list_key,
                        "raw_spec": None,
                        "is_placeholder": True,
                        "expected_type": None,
                        "required": True,
                    }

    return is_json_schema, specs


def _format_value_as_string(value: Any, max_chars: int = 12000) -> str:
    if isinstance(value, str):
        out = value
    elif value is None:
        out = ""
    elif isinstance(value, list):
        if all(isinstance(x, str) for x in value):
            out = "; ".join(value)
        elif value and isinstance(value[0], dict) and "heading" in value[0]:
            lines = []
            for s in value:
                indent = "  " * max(0, int(s.get("level", 1)) - 1)
                num = f"{s['number']} " if s.get("number") else ""
                ps = s.get("page_span")
                pnote = f" (p.{ps[0]}-{ps[1]})" if isinstance(ps, list) and len(ps) == 2 and ps[0] is not None else ""
                lines.append(f"{indent}{num}{s.get('heading', '')}{pnote}")
            out = "\n".join(lines)
        else:
            out = json.dumps(value, ensure_ascii=False)
    elif isinstance(value, dict):
        if "page_count" in value and "metrics" in value:
            title = value.get("title") or "Untitled Document"
            m = value.get("metrics") or {}
            out = (
                f"{title} — {value.get('document_class', 'document')}, "
                f"{value.get('page_count', 0)} pages, {m.get('section_count', 0)} sections, "
                f"{m.get('table_count', 0)} tables, {m.get('equation_count', 0)} equations, "
                f"{m.get('reference_count', 0)} references."
            )
        else:
            out = json.dumps(value, ensure_ascii=False)
    else:
        out = str(value)
    if len(out) > max_chars:
        out = out[:max_chars].rstrip() + "\n\n[Truncated for compact result.json; full text in parsed_document.md]"
    return out


def coerce_to_contract_type(value: Any, expected_type: Optional[str]) -> Any:
    """Coerce a resolved value cleanly to match the declared contract type."""
    if expected_type is None:
        return value
    et = expected_type.lower()
    if et == "array":
        if isinstance(value, list):
            return value
        if value is None or value == "":
            return []
        if isinstance(value, str):
            if ";" in value or "," in value:
                parts = [p.strip() for p in re.split(r"[;,；]", value) if p.strip()]
                if len(parts) > 1 and all(len(p) <= 120 for p in parts):
                    return parts
            return [value]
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
        if value is None:
            return {}
        return {"value": value}
    if et == "string":
        return _format_value_as_string(value)
    if et == "integer":
        if isinstance(value, bool):
            return int(value)
        if isinstance(value, int):
            return value
        if isinstance(value, float):
            return int(value)
        if isinstance(value, (list, dict)):
            return len(value)
        if isinstance(value, str):
            s = value.strip()
            if not s:
                return 0
            try:
                return int(s)
            except ValueError:
                try:
                    return int(float(s))
                except ValueError:
                    return 0
        try:
            return int(value)
        except Exception:
            return 0
    if et == "number":
        if isinstance(value, bool):
            return int(value)
        if isinstance(value, (int, float)):
            return value
        if isinstance(value, (list, dict)):
            return len(value)
        if isinstance(value, str):
            s = value.strip()
            if not s:
                return 0
            try:
                f = float(s)
                return int(f) if f.is_integer() and "." not in s else f
            except ValueError:
                return 0
        try:
            return float(value)
        except Exception:
            return 0
    if et == "boolean":
        if isinstance(value, bool):
            return value
        if isinstance(value, str):
            sl = value.strip().lower()
            if sl in ("false", "0", "no", "n", "off", "null", "none", ""):
                return False
            if sl in ("true", "1", "yes", "y", "on"):
                return True
        return bool(value)
    return value


def _default_for_expected_type(expected_type: Optional[str]) -> Any:
    if expected_type == "array":
        return []
    if expected_type == "object":
        return {}
    if expected_type == "boolean":
        return False
    if expected_type in ("integer", "number"):
        return 0
    return ""


def build_semantic_alias_pool(
    payload: Dict[str, Any],
    auto_map_context: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Build a normalized-key semantic pool from parsed results for contract auto-mapping."""
    ctx = auto_map_context or {}
    parsed_res = payload.get("parsed_result") if isinstance(payload.get("parsed_result"), dict) else {}
    parsed_doc = ctx.get("parsed_doc") if isinstance(ctx.get("parsed_doc"), dict) else {}
    tables_doc = ctx.get("tables_doc") if isinstance(ctx.get("tables_doc"), dict) else {}
    triage = ctx.get("triage") if isinstance(ctx.get("triage"), dict) else {}
    ocr_doc = ctx.get("ocr_doc") if isinstance(ctx.get("ocr_doc"), dict) else {}
    parsed_md = ctx.get("parsed_md") if isinstance(ctx.get("parsed_md"), str) else ""

    meta = parsed_res.get("metadata") or parsed_doc.get("metadata") or {}
    sections = parsed_res.get("sections") or parsed_doc.get("sections") or []
    tables_raw = tables_doc.get("tables") or parsed_doc.get("tables") or parsed_res.get("tables_summary") or []
    compact_tables = []
    for t in tables_raw[:30]:
        if isinstance(t, dict):
            entry = {
                "table_id": t.get("table_id"),
                "table_number": t.get("table_number"),
                "doc_id": t.get("doc_id"),
                "page_pdf_index": t.get("page_pdf_index"),
                "location_type": t.get("location_type"),
                "bbox": t.get("bbox"),
                "caption": t.get("caption"),
                "row_count": t.get("row_count"),
                "col_count": t.get("col_count"),
                "extraction_mode": t.get("extraction_mode"),
            }
            if t.get("matrix") and len(t["matrix"]) <= 25:
                entry["matrix"] = t["matrix"]
            elif t.get("markdown"):
                entry["markdown"] = t["markdown"][:2000]
            compact_tables.append({k: v for k, v in entry.items() if v is not None or k == "page_pdf_index"})

    stitched_tables = tables_doc.get("stitched_tables") or parsed_doc.get("stitched_tables") or parsed_res.get("stitched_tables_summary") or []
    equations = parsed_res.get("equations_summary") or parsed_doc.get("equations") or []
    fig_caps = parsed_doc.get("figure_captions") or parsed_res.get("figure_captions") or []
    tab_caps = parsed_doc.get("table_captions") or []
    footnotes = parsed_doc.get("footnotes") or []
    references = parsed_doc.get("references") or []
    running_elements = parsed_doc.get("running_elements") or []
    blocks_full = parsed_doc.get("blocks") or []
    compact_blocks = [
        {
            "block_id": b.get("block_id"),
            "doc_id": b.get("doc_id"),
            "page_pdf_index": b.get("page_pdf_index"),
            "location_type": b.get("location_type"),
            "paragraph_id": b.get("paragraph_id"),
            "line_span": b.get("line_span"),
            "role": b.get("role"),
            "text": (b.get("text") or "")[:400],
        }
        for b in blocks_full[:40]
        if isinstance(b, dict)
    ]
    compact_blocks = [{k: v for k, v in cb.items() if v is not None or k == "page_pdf_index"} for cb in compact_blocks]

    pages = parsed_doc.get("pages") or triage.get("pages") or []
    ocr_pages = ocr_doc.get("pages") or parsed_doc.get("ocr_pages") or []
    documents = payload.get("documents") or parsed_doc.get("documents") or parsed_res.get("documents") or []
    summary_obj = payload.get("summary") if isinstance(payload.get("summary"), dict) else {}
    sources = payload.get("sources") or []
    uncertainty = payload.get("uncertainty") or []
    audit_summary = payload.get("audit_summary") if isinstance(payload.get("audit_summary"), dict) else {}
    artifacts = payload.get("artifacts") or []
    change_records = payload.get("change_records") or []

    # Concise evidence anchors across parsed structure
    evidence_anchors: List[Dict[str, Any]] = []
    for s in sections[:20]:
        if isinstance(s, dict):
            evidence_anchors.append({
                "kind": "section",
                "id": s.get("section_id"),
                "label": s.get("heading"),
                "doc_id": s.get("doc_id"),
                "anchor": s.get("start_anchor"),
            })
    for t in compact_tables[:15]:
        evidence_anchors.append({
            "kind": "table",
            "id": t.get("table_id"),
            "label": t.get("caption") or f"Table {t.get('table_number') or ''}".strip(),
            "doc_id": t.get("doc_id"),
            "page_pdf_index": t.get("page_pdf_index"),
            "location_type": t.get("location_type"),
            "bbox": t.get("bbox"),
        })
    for eq in equations[:15]:
        if isinstance(eq, dict):
            evidence_anchors.append({
                "kind": "equation",
                "id": eq.get("equation_id"),
                "label": eq.get("label") or eq.get("equation_id"),
                "doc_id": eq.get("doc_id"),
                "page_pdf_index": eq.get("page_pdf_index"),
                "bbox": eq.get("bbox"),
            })
    if not evidence_anchors and compact_blocks:
        for cb in compact_blocks[:15]:
            evidence_anchors.append({
                "kind": "block",
                "id": cb.get("block_id"),
                "doc_id": cb.get("doc_id"),
                "paragraph_id": cb.get("paragraph_id"),
                "page_pdf_index": cb.get("page_pdf_index"),
                "location_type": cb.get("location_type"),
                "quote": (cb.get("text") or "")[:160],
            })

    bounded_md = parsed_md
    if len(bounded_md) > 12000:
        bounded_md = bounded_md[:12000].rstrip() + "\n\n[Truncated for compact result.json; full text in parsed_document.md]"

    audit_metrics = audit_summary.get("metrics") if isinstance(audit_summary.get("metrics"), dict) else {}
    summary_metrics = summary_obj.get("metrics") if isinstance(summary_obj.get("metrics"), dict) else {}

    if isinstance(audit_metrics.get("readable"), bool):
        readable_val = audit_metrics["readable"]
    elif isinstance(summary_metrics.get("readable"), bool):
        readable_val = summary_metrics["readable"]
    elif isinstance(triage.get("readable"), bool):
        readable_val = triage["readable"]
    else:
        readable_val = payload.get("status") in ("completed", "partial")

    def _first_int(*candidates: Any, default: int = 0) -> int:
        for cand in candidates:
            if isinstance(cand, int) and not isinstance(cand, bool):
                return cand
        return default

    page_count_val = _first_int(
        audit_metrics.get("page_count"),
        summary_obj.get("page_count"),
        summary_metrics.get("page_count"),
        triage.get("page_count"),
        default=len(pages),
    )
    table_count_val = _first_int(
        audit_metrics.get("table_count"),
        summary_metrics.get("table_count"),
        default=len(tables_raw),
    )
    stitched_table_count_val = _first_int(
        audit_metrics.get("stitched_table_count"),
        summary_metrics.get("stitched_table_count"),
        default=len(stitched_tables),
    )
    section_count_val = _first_int(
        audit_metrics.get("section_count"),
        summary_metrics.get("section_count"),
        default=len(sections),
    )
    equation_count_val = _first_int(
        audit_metrics.get("equation_count"),
        summary_metrics.get("equation_count"),
        default=len(equations),
    )
    document_count_val = _first_int(
        summary_obj.get("document_count"),
        audit_metrics.get("document_count"),
        summary_metrics.get("document_count"),
        default=(len(documents) if documents else len(sources)),
    )
    figure_count_val = _first_int(
        audit_metrics.get("figure_caption_count"),
        summary_metrics.get("figure_caption_count"),
        default=len(fig_caps),
    )
    footnote_count_val = _first_int(
        audit_metrics.get("footnote_count"),
        summary_metrics.get("footnote_count"),
        default=len(footnotes),
    )
    reference_count_val = _first_int(
        audit_metrics.get("reference_count"),
        summary_metrics.get("reference_count"),
        default=len(references),
    )
    block_count_val = _first_int(
        audit_metrics.get("block_count"),
        summary_metrics.get("block_count"),
        default=len(blocks_full),
    )
    running_element_count_val = _first_int(
        audit_metrics.get("running_element_count"),
        summary_metrics.get("running_element_count"),
        default=len(running_elements),
    )
    has_pdf_pages_val = bool(triage.get("has_pdf_pages", page_count_val > 0))
    document_class_val = str(
        summary_obj.get("document_class")
        or (triage.get("summary") or {}).get("document_class")
        or ""
    )

    answers_digest = {
        "title": meta.get("title"),
        "document_count": document_count_val,
        "section_count": section_count_val,
        "table_count": table_count_val,
        "equation_count": equation_count_val,
        "reference_count": reference_count_val,
        "full_document_markdown": "parsed_document.md",
        "full_document_json": "parsed_document.json",
    }

    pool: Dict[str, Any] = {}

    def register(aliases: Sequence[str], val: Any) -> None:
        for a in aliases:
            pool[a] = val

    doc_struct = payload.get("document_structure") if isinstance(payload.get("document_structure"), dict) else {}
    verif_obj = payload.get("verification") if isinstance(payload.get("verification"), dict) else {}
    missing_info = payload.get("missing_information") if isinstance(payload.get("missing_information"), list) else []

    register(("sections", "section_tree", "headings", "outline", "toc", "table_of_contents", "chapters", "structure"), sections)
    register(("document_structure",), doc_struct if doc_struct else sections)
    register(("tables", "extracted_tables", "table_list", "tables_summary"), compact_tables)
    register(("stitched_tables", "continued_tables", "cross_page_tables", "merged_tables"), stitched_tables)
    register(("equations", "formulas", "math", "display_equations", "equations_summary"), equations[:30])
    register(("figures", "figure_captions", "figs"), fig_caps[:30])
    register(("table_captions",), tab_caps[:30])
    register(("captions",), (fig_caps + tab_caps)[:40])
    register(("footnotes", "notes"), footnotes[:40])
    register(("references", "bibliography", "citations", "refs"), references[:60])
    register(("running_elements", "headers_footers", "running_headers"), running_elements[:40])
    register(("metadata", "bibliographic_metadata", "doc_metadata", "paper_metadata", "front_matter"), meta)
    register(("title", "paper_title", "document_title"), meta.get("title") or "")
    register(("authors", "author_list"), meta.get("authors") or "")
    register(("affiliations",), meta.get("affiliations") or [])
    register(("abstract",), meta.get("abstract") or "")
    register(("keywords",), meta.get("keywords") or [])
    register(("blocks", "paragraphs", "text_blocks", "reading_order", "content_blocks"), compact_blocks)
    register(("parsed_text", "full_text", "text", "extracted_text", "body_text", "content", "markdown", "parsed_markdown", "document_markdown"), bounded_md)
    register(("pages", "page_info", "page_layout", "page_diagnostics"), pages[:60])
    register(("triage", "triage_report", "pdf_triage"), triage.get("summary") or triage)
    register(("ocr", "ocr_pages", "ocr_results"), ocr_pages[:40])
    register(("documents", "docs", "parsed_documents", "corpus"), documents)
    register(("parsed_result", "result", "extraction", "parsed_document", "parse_result"), parsed_res)
    register(("answers", "qa", "qa_results", "responses", "findings", "key_findings", "extracted_fields"), answers_digest)
    register(("evidence", "anchors", "provenance", "citation_anchors", "locations", "evidence_locations", "evidence_anchors", "source_locations", "quote_locations", "quotes"), evidence_anchors)
    register(("sources", "source_files", "inputs", "input_files"), sources)
    register(("uncertainty", "uncertainties", "unreported", "unreported_items", "missing", "missing_items", "limitations", "warnings", "gaps", "manual_review_items"), uncertainty)
    register(("missing_information",), missing_info)
    register(("audit", "audit_summary", "audit_report", "quality_checks", "self_check"), audit_summary)
    register(("verification",), verif_obj if verif_obj else audit_summary)
    register(("deliverables", "artifacts", "output_files", "files"), artifacts)
    register(("summary", "overview", "executive_summary"), summary_obj)
    register(("status", "verdict", "overall_verdict", "audit_verdict"), payload.get("status", "partial"))
    register(("parse_status",), payload.get("parse_status", "partial"))
    register(("case_status",), payload.get("case_status", "incomplete"))
    register(("change_records", "changelog"), change_records)
    # Crisp scalar & boolean aliases (prevent accidental fuzzy coercion of dicts/lists)
    register(("readable", "is_readable", "document_readable", "pdf_readable"), readable_val)
    register(("page_count", "num_pages", "total_pages", "pages_count"), page_count_val)
    register(("table_count", "num_tables", "total_tables", "tables_count"), table_count_val)
    register(("stitched_table_count", "continued_table_count", "merged_table_count"), stitched_table_count_val)
    register(("section_count", "num_sections", "total_sections", "sections_count"), section_count_val)
    register(("equation_count", "num_equations", "total_equations", "equations_count", "formula_count"), equation_count_val)
    register(("document_count", "num_documents", "total_documents", "doc_count", "documents_count"), document_count_val)
    register(("figure_count", "figure_caption_count", "num_figures"), figure_count_val)
    register(("footnote_count", "num_footnotes"), footnote_count_val)
    register(("reference_count", "num_references", "citation_count"), reference_count_val)
    register(("block_count", "paragraph_count", "num_blocks"), block_count_val)
    register(("running_element_count",), running_element_count_val)
    register(("has_pdf_pages",), has_pdf_pages_val)
    register(("document_class",), document_class_val)
    return pool


SCALAR_KEY_PREFIXES = ("is_", "has_", "can_", "should_", "was_", "were_", "are_", "num_", "total_", "count_")
SCALAR_KEY_SUFFIXES = (
    "_count", "_num", "_total", "_flag", "_bool", "_enabled", "_valid",
    "_verified", "_readable", "_failed", "_corrupted", "_passed", "_free",
    "_errors", "_score", "_ratio", "_rate", "_id", "_name", "_path",
    "_exists", "_present", "_available", "_status",
)
CORE_ENVELOPE_KEYS = {
    "status", "parse_status", "case_status", "status_reason", "generated_at",
    "sources", "uncertainty", "missing_information", "change_records",
    "audit_summary", "document_structure", "verification", "artifacts",
    "parsed_result", "documents", "summary",
}


def _is_scalar_like_key(norm_key: str) -> bool:
    return norm_key.startswith(SCALAR_KEY_PREFIXES) or norm_key.endswith(SCALAR_KEY_SUFFIXES)


def _resolve_pipe_enum_value(raw_spec: Any, candidate: Any) -> Any:
    """Map status-like alias values cleanly onto pipe-delimited enum options without fabricating claims."""
    if not (isinstance(raw_spec, str) and PIPE_ENUM_RE.match(raw_spec.strip())):
        return candidate
    opts = [o.strip() for o in raw_spec.split("|") if o.strip()]
    opt_map = {o.lower(): o for o in opts}
    cand_s = str(candidate).strip().lower() if candidate is not None else ""
    if cand_s in opt_map:
        return opt_map[cand_s]
    if cand_s == "completed":
        for pref in ("pass", "passed", "ok", "complete", "completed"):
            if pref in opt_map:
                return opt_map[pref]
    if cand_s in ("blocked", "failed"):
        for pref in ("fail", "failed", "blocked", "error"):
            if pref in opt_map:
                return opt_map[pref]
    for honest_fallback in ("uncertain", "partial", "unknown", "cannot_determine", "pending"):
        if honest_fallback in opt_map:
            return opt_map[honest_fallback]
    return candidate


def preserve_output_contract(
    case_data: Optional[Dict[str, Any]],
    payload: Dict[str, Any],
    contract_values: Optional[Dict[str, Any]] = None,
    auto_map_context: Optional[Dict[str, Any]] = None,
    preserve_existing_resolution: bool = False,
) -> Dict[str, Any]:
    """Merge payload while preserving case_id and EVERY original output_contract field.

    V3 guarantees:
    - Exact unmodified original `output_contract` preserved under `merged["output_contract"]`.
    - Handles flat description dicts, required_fields/required_top_level_fields/required lists,
      and JSON Schema `properties`/`fields` uniformly.
    - Detects placeholder type/description strings and replaces them with real structured
      data via semantic alias auto-mapping + type-aware coercion + explicit `contract_values`.
    - Never leaks raw schema type strings ("string", "array", "object", "章节结构", etc.)
      or `null` onto top-level contract keys.
    """
    merged: Dict[str, Any] = {}
    case_data = case_data or {}
    explicit_values = contract_values if isinstance(contract_values, dict) else {}

    # 1. Preserve case_id verbatim
    if "case_id" in case_data:
        merged["case_id"] = case_data["case_id"]
    else:
        merged["case_id"] = payload.get("case_id", "unknown_case")

    orig_contract = case_data.get("output_contract")
    if orig_contract is not None:
        merged["output_contract"] = json.loads(json.dumps(orig_contract))

    # 2. Overlay core pipeline payload first
    for k, v in payload.items():
        if k == "output_contract":
            continue
        if k == "case_id" and "case_id" in case_data:
            continue
        merged[k] = v

    # 3. Resolve all declared output_contract fields cleanly
    alias_pool = build_semantic_alias_pool(payload, auto_map_context=auto_map_context)
    pending_custom_fields: List[str] = []
    handled_contract_keys: set = set()
    prior_pending: set = set()
    if preserve_existing_resolution and isinstance(payload.get("audit_summary"), dict):
        prior_pending = {
            str(x) for x in (payload["audit_summary"].get("pending_contract_fields") or [])
        }

    if orig_contract is not None:
        _, field_specs = extract_contract_field_specs(orig_contract)
        for fname, spec in field_specs.items():
            if fname in ("case_id", "output_contract"):
                continue
            handled_contract_keys.add(fname)
            expected_type = spec.get("expected_type")
            is_placeholder = bool(spec.get("is_placeholder"))

            # Priority 1: explicit --contract-values override
            if fname in explicit_values:
                merged[fname] = coerce_to_contract_type(explicit_values[fname], expected_type)
                continue

            # During --patch-existing: preserve prior resolution/pending state accurately
            if preserve_existing_resolution and fname in merged and merged[fname] is not None:
                if fname in prior_pending:
                    pending_custom_fields.append(fname)
                    continue
                is_still_ph, _ = inspect_contract_placeholder(fname, merged[fname])
                # Empty coerced values ("" / [] / {}) previously resolved via explicit values stay resolved
                if not is_still_ph or merged[fname] in ("", [], {}):
                    if expected_type is not None:
                        merged[fname] = coerce_to_contract_type(merged[fname], expected_type)
                    continue

            # Priority 2: non-placeholder literal tag/directive from output_contract itself
            if not is_placeholder and fname not in merged:
                merged[fname] = json.loads(json.dumps(spec["raw_spec"]))
                continue

            # Priority 3: already present real payload value (coerce if schema requested specific type)
            if fname in merged and merged[fname] is not None:
                is_still_ph, _ = inspect_contract_placeholder(fname, merged[fname])
                if not is_still_ph:
                    if expected_type is not None:
                        merged[fname] = coerce_to_contract_type(merged[fname], expected_type)
                    continue

            # Priority 4: exact semantic alias auto-mapping pool (includes crisp scalar/boolean aliases)
            norm_key = re.sub(r"[^a-z0-9]+", "_", fname.strip().lower()).strip("_")
            if norm_key in alias_pool:
                mapped_val = alias_pool[norm_key]
                if isinstance(spec.get("raw_spec"), str) and PIPE_ENUM_RE.match(spec["raw_spec"].strip()):
                    mapped_val = _resolve_pipe_enum_value(spec["raw_spec"], mapped_val)
                merged[fname] = coerce_to_contract_type(mapped_val, expected_type)
                continue

            # Priority 5: fuzzy substring match against high-signal semantic families
            # Guard: NEVER fuzzy-match dicts/lists onto scalar/boolean/integer/number fields!
            fuzzy_hit = None
            allow_fuzzy = (
                expected_type not in ("boolean", "integer", "number")
                and not _is_scalar_like_key(norm_key)
            )
            if allow_fuzzy:
                for token, pool_key in (
                    ("section", "sections"),
                    ("heading", "sections"),
                    ("outline", "sections"),
                    ("stitched_table", "stitched_tables"),
                    ("table", "tables"),
                    ("equation", "equations"),
                    ("formula", "equations"),
                    ("figure", "figure_captions"),
                    ("caption", "captions"),
                    ("footnote", "footnotes"),
                    ("reference", "references"),
                    ("biblio", "references"),
                    ("metadata", "metadata"),
                    ("abstract", "abstract"),
                    ("markdown", "markdown"),
                    ("parsed_text", "parsed_text"),
                    ("full_text", "full_text"),
                    ("uncertain", "uncertainty"),
                    ("unreport", "uncertainty"),
                    ("evidence", "evidence"),
                    ("anchor", "evidence"),
                    ("source", "sources"),
                    ("audit", "audit_summary"),
                    ("artifact", "artifacts"),
                    ("deliverable", "artifacts"),
                    ("summary", "summary"),
                    ("document", "documents"),
                ):
                    if token in norm_key and pool_key in alias_pool:
                        cand = alias_pool[pool_key]
                        if expected_type in ("boolean", "integer", "number") and isinstance(cand, (dict, list, str)):
                            continue
                        fuzzy_hit = cand
                        break
            if fuzzy_hit is not None:
                merged[fname] = coerce_to_contract_type(fuzzy_hit, expected_type)
                continue

            # Priority 6: unmapped bespoke custom field -> never leak placeholder string or null!
            pending_custom_fields.append(fname)
            merged[fname] = _default_for_expected_type(expected_type)

    # 4. Apply extra explicit --contract-values keys NOT already handled/coerced by field_specs
    for ek, ev in explicit_values.items():
        if ek in ("case_id", "output_contract") or ek in handled_contract_keys:
            continue
        if ek in CORE_ENVELOPE_KEYS:
            if ek not in merged or merged[ek] in ("", None, [], {}):
                merged[ek] = ev
        else:
            if ev is not None or ek not in merged:
                merged[ek] = ev

    # Track unpopulated custom contract fields in audit_summary (and clear once resolved!)
    if isinstance(merged.get("audit_summary"), dict):
        if pending_custom_fields:
            merged["audit_summary"]["pending_contract_fields"] = sorted(set(pending_custom_fields))
        else:
            merged["audit_summary"].pop("pending_contract_fields", None)

    # 5. Re-guarantee original output_contract object was never mutated or dropped
    if orig_contract is not None:
        merged["output_contract"] = json.loads(json.dumps(orig_contract))

    return merged


def find_contract_placeholder_leaks(
    case_data: Optional[Dict[str, Any]],
    result_dict: Dict[str, Any],
) -> List[str]:
    """Detect any top-level contract field still holding a leaked placeholder description or null.

    Reuses `inspect_contract_placeholder` so merger and validator stay 100% aligned across
    all 5 Harbor flat-contract placeholder classes, list contracts, and JSON Schema contracts.
    """
    leaks: List[str] = []
    if not isinstance(case_data, dict):
        return leaks
    orig_contract = case_data.get("output_contract")
    if not isinstance(orig_contract, (dict, list)):
        return leaks

    _, field_specs = extract_contract_field_specs(orig_contract)
    for fname, spec in field_specs.items():
        if fname in ("case_id", "output_contract") or not spec.get("is_placeholder"):
            continue
        if fname not in result_dict:
            leaks.append(f"Missing contract field: {fname}")
            continue
        val = result_dict[fname]
        if val is None:
            leaks.append(f"Contract field '{fname}' is null")
            continue
        raw_spec = spec.get("raw_spec")
        if isinstance(raw_spec, str) and isinstance(val, str) and raw_spec.strip() and val.strip() == raw_spec.strip():
            leaks.append(f"Contract field '{fname}' leaked raw placeholder string: {val!r}")
            continue
        if isinstance(raw_spec, list) and raw_spec and val == raw_spec:
            leaks.append(f"Contract field '{fname}' leaked raw array template: {val!r}")
            continue
        if isinstance(raw_spec, dict) and raw_spec and val == raw_spec:
            leaks.append(f"Contract field '{fname}' leaked raw object template: {val!r}")
            continue
        # Empty typed defaults ("", [], {}) are valid resolved empty values, not leaked placeholders
        if val in ("", [], {}):
            continue
        if isinstance(val, (str, list, dict)):
            is_ph, _ = inspect_contract_placeholder(fname, val)
            if is_ph:
                leaks.append(f"Contract field '{fname}' contains leaked placeholder value: {val!r}")
    return leaks


def discover_requested_output_files(
    case_data: Optional[Dict[str, Any]],
    task_text: str = "",
) -> List[str]:
    """Discover explicit deliverable filenames requested in case.json or task.md under /app/output/."""
    found: List[str] = []
    seen = set()
    allowed_exts = {".md", ".json", ".txt", ".csv", ".html"}

    def add_candidate(raw: str) -> None:
        s = raw.strip().strip("`'\"()[]<>.,;:")
        if not s:
            return
        if s.startswith("/app/output/"):
            s = s[len("/app/output/"):]
        elif s.startswith("output/"):
            s = s[len("output/"):]
        s = s.lstrip("/")
        if not s or ".." in s or ":" in s or s.startswith("~"):
            return
        p = Path(s)
        if p.suffix.lower() not in allowed_exts:
            return
        norm = p.as_posix()
        if norm not in seen:
            seen.add(norm)
            found.append(norm)

    def walk_file_refs(obj: Any) -> None:
        if isinstance(obj, str):
            if "/app/output/" in obj or Path(obj).suffix.lower() in allowed_exts:
                add_candidate(obj)
        elif isinstance(obj, list):
            for item in obj:
                walk_file_refs(item)
        elif isinstance(obj, dict):
            for k, v in obj.items():
                kl = k.lower()
                if any(tok in kl for tok in ("file", "deliverable", "output", "path", "artifact")):
                    walk_file_refs(v)

    if isinstance(case_data, dict):
        oc = case_data.get("output_contract")
        if isinstance(oc, dict):
            for fk in ("required_files", "deliverable_files", "expected_files", "output_files", "deliverables"):
                if fk in oc:
                    walk_file_refs(oc[fk])
        for topk in ("expected_outputs", "deliverables", "output_files", "required_files"):
            if topk in case_data:
                walk_file_refs(case_data[topk])

    if task_text:
        for m in re.finditer(r"/app/output/([A-Za-z0-9_.\-/]+\.(?:md|json|txt|csv|html))", task_text):
            add_candidate(m.group(1))
        for line in task_text.splitlines():
            if re.search(r"(?:输出|写入|保存|生成|交付|deliver|write|save|output|produce|export)", line, re.IGNORECASE):
                for m in re.finditer(r"`([A-Za-z0-9_.\-/]+\.(?:md|json|txt|csv|html))`", line):
                    cand = m.group(1)
                    if not cand.startswith("input/") and cand not in ("case.json", "task.md"):
                        add_candidate(cand)

    return found


def _compact_nested_obj(
    val: Any,
    max_str: int,
    max_list: int,
    drop_bulky_keys: bool = False,
    depth: int = 0,
) -> Any:
    """Recursively bound nested strings, lists, and dicts for compact result.json."""
    if isinstance(val, str):
        if len(val) > max_str:
            return val[:max_str].rstrip() + " [Truncated; see parsed_document.json]"
        return val
    if isinstance(val, list):
        sliced = val[:max_list]
        if depth >= 4:
            return [
                (x[:max_str].rstrip() + " [Truncated]" if isinstance(x, str) and len(x) > max_str else x)
                for x in sliced
            ]
        return [_compact_nested_obj(x, max_str, max_list, drop_bulky_keys, depth + 1) for x in sliced]
    if isinstance(val, dict):
        if depth >= 4:
            return {"truncated": True, "full_details": "parsed_document.json"}
        out: Dict[str, Any] = {}
        max_keys = max(6, max_list * 2) if drop_bulky_keys else len(val)
        kept_count = 0
        omitted_keys = 0
        for dk, dv in val.items():
            if drop_bulky_keys and dk in ("html", "page_classifications", "raw_text"):
                continue
            if drop_bulky_keys and kept_count >= max_keys:
                omitted_keys += 1
                continue
            if drop_bulky_keys and dk == "matrix" and isinstance(dv, list) and len(dv) > 8:
                out["matrix"] = dv[:8]
                out["matrix_truncated"] = True
                kept_count += 1
                continue
            out[dk] = _compact_nested_obj(dv, max_str, max_list, drop_bulky_keys, depth + 1)
            kept_count += 1
        if omitted_keys > 0:
            out["_truncated_keys"] = omitted_keys
        return out
    return val


def compact_result_payload(
    packed: Dict[str, Any],
    max_bytes: int = 58000,
    protected_keys: Optional[Sequence[str]] = None,
) -> Tuple[Dict[str, Any], bool, int]:
    """Keep /app/output/result.json strictly compact (< 60 KB) while preserving all core contract keys."""
    def byte_len(obj: Any) -> int:
        return len((json.dumps(obj, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))

    cur_bytes = byte_len(packed)
    if cur_bytes <= max_bytes:
        return packed, False, cur_bytes

    immutable = {"case_id", "output_contract", "status", "parse_status", "case_status"}
    protected = set(protected_keys or ()) | immutable | {
        "status_reason",
        "generated_at",
        "sources",
        "uncertainty",
        "missing_information",
        "change_records",
        "audit_summary",
        "document_structure",
        "verification",
        "artifacts",
    }
    compacted = json.loads(json.dumps(packed))

    # Stage 1: gentle trim on non-protected long strings & bulky table HTML/matrices
    for k, v in list(compacted.items()):
        if k in protected:
            continue
        if isinstance(v, str) and len(v) > 4000:
            compacted[k] = v[:4000].rstrip() + "\n\n[Truncated for compact result.json; full text in parsed_document.md]"
        elif isinstance(v, list):
            new_list = []
            for item in v:
                if isinstance(item, dict):
                    cp = dict(item)
                    cp.pop("html", None)
                    if isinstance(cp.get("markdown"), str) and len(cp["markdown"]) > 1000:
                        cp["markdown"] = cp["markdown"][:1000].rstrip() + " [Truncated]"
                    if isinstance(cp.get("matrix"), list) and len(cp["matrix"]) > 10:
                        cp["matrix"] = cp["matrix"][:10]
                        cp["matrix_truncated"] = True
                    new_list.append(cp)
                else:
                    new_list.append(item)
            compacted[k] = new_list

    if byte_len(compacted) <= max_bytes:
        return compacted, True, byte_len(compacted)

    # Stage 2: moderate trim on non-protected lists/dicts & parsed_result sublists
    for k, v in list(compacted.items()):
        if k in protected or k == "parsed_result":
            continue
        if isinstance(v, list):
            compacted[k] = _compact_nested_obj(v, max_str=1200, max_list=12, drop_bulky_keys=True)
        elif isinstance(v, dict):
            compacted[k] = _compact_nested_obj(v, max_str=1500, max_list=12, drop_bulky_keys=True)

    pr = compacted.get("parsed_result")
    if isinstance(pr, dict):
        if isinstance(pr.get("metadata"), dict) and isinstance(pr["metadata"].get("abstract"), str):
            if len(pr["metadata"]["abstract"]) > 1500:
                pr["metadata"]["abstract"] = pr["metadata"]["abstract"][:1500].rstrip() + " [Truncated]"
        for subk, limit in (
            ("figure_captions", 12),
            ("equations_summary", 12),
            ("tables_summary", 12),
            ("sections", 20),
            ("documents", 20),
        ):
            if isinstance(pr.get(subk), list):
                if len(pr[subk]) > limit:
                    pr[subk] = pr[subk][:limit]
                    pr[f"{subk}_truncated"] = True
                pr[subk] = _compact_nested_obj(pr[subk], max_str=500, max_list=limit, drop_bulky_keys=True)

    if byte_len(compacted) <= max_bytes:
        return compacted, True, byte_len(compacted)

    # Stage 3: aggressive trim on non-protected strings/lists/dicts + parsed_result digest
    for k, v in list(compacted.items()):
        if k in protected or k == "parsed_result":
            continue
        if isinstance(v, str) and len(v) > 1000:
            compacted[k] = v[:1000].rstrip() + "\n[Truncated; see parsed_document.md]"
        elif isinstance(v, list):
            compacted[k] = _compact_nested_obj(v, max_str=300, max_list=5, drop_bulky_keys=True)
            for item in compacted[k]:
                if isinstance(item, dict):
                    item.pop("matrix", None)
                    item.pop("markdown", None)
        elif isinstance(v, dict):
            compacted[k] = _compact_nested_obj(v, max_str=300, max_list=5, drop_bulky_keys=True)

    if isinstance(pr, dict):
        meta_pr = pr.get("metadata") if isinstance(pr.get("metadata"), dict) else {}
        compacted["parsed_result"] = {
            "metadata": _compact_nested_obj(meta_pr, max_str=400, max_list=6, drop_bulky_keys=True),
            "sections": [
                {
                    "section_id": s.get("section_id"),
                    "heading": str(s.get("heading", ""))[:140],
                    "level": s.get("level"),
                    "page_span": s.get("page_span"),
                }
                for s in (pr.get("sections") or [])[:8]
                if isinstance(s, dict)
            ],
            "tables_summary": _compact_nested_obj((pr.get("tables_summary") or [])[:5], max_str=200, max_list=5, drop_bulky_keys=True),
            "equations_summary": _compact_nested_obj((pr.get("equations_summary") or [])[:5], max_str=200, max_list=5, drop_bulky_keys=True),
            "full_document_json": pr.get("full_document_json", "parsed_document.json"),
            "full_document_markdown": pr.get("full_document_markdown", "parsed_document.md"),
            "compacted": True,
        }

    if byte_len(compacted) <= max_bytes:
        return compacted, True, byte_len(compacted)

    # Stage 4: bound bulky Harbor envelope lists while keeping every required schema key valid
    if isinstance(compacted.get("sources"), list):
        clean_sources = []
        for s in compacted["sources"][:20]:
            if isinstance(s, dict):
                cp = dict(s)
                cp.pop("page_classifications", None)
                clean_sources.append(_compact_nested_obj(cp, max_str=240, max_list=5, drop_bulky_keys=True))
            else:
                clean_sources.append(s)
        compacted["sources"] = clean_sources

    if isinstance(compacted.get("change_records"), list) and len(compacted["change_records"]) > 8:
        crs = compacted["change_records"]
        omitted = len(crs) - 7
        trimmed_crs = crs[:2] + [
            {
                "timestamp": crs[-1].get("timestamp", "") if isinstance(crs[-1], dict) else "",
                "stage": "compaction_summary",
                "action": f"Omitted {omitted} intermediate change_records for compact result.json.",
                "details": {"omitted_count": omitted},
            }
        ] + crs[-5:]
        compacted["change_records"] = _compact_nested_obj(trimmed_crs, max_str=240, max_list=5, drop_bulky_keys=True)

    if isinstance(compacted.get("artifacts"), list) and len(compacted["artifacts"]) > 20:
        core_arts = [a for a in compacted["artifacts"] if isinstance(a, dict) and a.get("type") != "image_preview_png"]
        preview_arts = [a for a in compacted["artifacts"] if isinstance(a, dict) and a.get("type") == "image_preview_png"]
        kept = core_arts[:12] + preview_arts[:8]
        omitted_a = len(compacted["artifacts"]) - len(kept)
        if omitted_a > 0:
            kept.append({
                "path": "previews/",
                "type": "summary_note",
                "size_bytes": 0,
                "description": f"{omitted_a} additional artifact entries omitted for compact result.json.",
            })
        compacted["artifacts"] = _compact_nested_obj(kept, max_str=200, max_list=5, drop_bulky_keys=True)

    if isinstance(compacted.get("uncertainty"), list) and len(compacted["uncertainty"]) > 18:
        uncs = compacted["uncertainty"]
        omitted_u = len(uncs) - 17
        first_cat = uncs[17].get("category", "not_present") if isinstance(uncs[17], dict) else "not_present"
        kept_u = [_compact_nested_obj(u, max_str=200, max_list=4, drop_bulky_keys=True) for u in uncs[:17]]
        kept_u.append({
            "category": first_cat,
            "page": None,
            "bbox": None,
            "detail": f"{omitted_u} additional uncertainty items omitted for compact result.json; see audit_report.json.",
            "artifact_path": "audit_report.json",
        })
        compacted["uncertainty"] = kept_u

    if isinstance(compacted.get("audit_summary"), dict) and isinstance(compacted["audit_summary"].get("checks"), list):
        compacted["audit_summary"]["checks"] = _compact_nested_obj(
            compacted["audit_summary"]["checks"][:12], max_str=160, max_list=5, drop_bulky_keys=True
        )

    if byte_len(compacted) <= max_bytes:
        return compacted, True, byte_len(compacted)

    # Stage 5: iterative greedy shrink of largest non-immutable key until <= max_bytes
    exhausted: set = set()
    for _ in range(400):
        cur_sz = byte_len(compacted)
        if cur_sz <= max_bytes:
            break

        def pick_largest(keys: Sequence[str]) -> Optional[str]:
            best_k = None
            best_sz = 180
            for k in keys:
                if k in immutable or k in exhausted:
                    continue
                ksz = byte_len({k: compacted[k]})
                if ksz > best_sz:
                    best_sz = ksz
                    best_k = k
            return best_k

        non_prot = [k for k in compacted if k not in protected]
        prot_shrinkable = [k for k in compacted if k in protected and k not in immutable]
        target_k = pick_largest(non_prot) or pick_largest(prot_shrinkable)
        if target_k is None:
            break

        old_val = compacted[target_k]
        old_sz = byte_len({target_k: old_val})
        new_val = old_val

        if isinstance(old_val, str):
            if len(old_val) > 80:
                cut = max(40, len(old_val) // 2)
                cand = old_val[:cut].rstrip() + "... [Truncated; see parsed_document.md]"
                if byte_len({target_k: cand}) < old_sz:
                    new_val = cand
        elif isinstance(old_val, list):
            if len(old_val) > 1:
                new_val = old_val[: max(1, len(old_val) // 2)]
            elif len(old_val) == 1:
                shrunk_item = _compact_nested_obj(old_val[0], max_str=80, max_list=1, drop_bulky_keys=True, depth=2)
                if byte_len({target_k: [shrunk_item]}) < old_sz:
                    new_val = [shrunk_item]
                elif target_k not in ("sources", "change_records"):
                    new_val = []
        elif isinstance(old_val, dict):
            if target_k == "parsed_result":
                new_val = {
                    "full_document_json": "parsed_document.json",
                    "full_document_markdown": "parsed_document.md",
                    "compacted": True,
                }
            elif target_k == "audit_summary":
                slim_audit: Dict[str, Any] = {
                    "overall_status": old_val.get("overall_status"),
                    "metrics": old_val.get("metrics", {}),
                    "full_report": "audit_report.json",
                }
                if old_val.get("pending_contract_fields"):
                    slim_audit["pending_contract_fields"] = old_val["pending_contract_fields"]
                new_val = slim_audit
            else:
                # Shrink oversized dict rapidly (halve key count first, then shrink largest subkey)
                if len(old_val) > 4:
                    items = list(old_val.items())[: max(2, len(old_val) // 2)]
                    cp_d = dict(items)
                    cp_d["truncated"] = True
                    new_val = cp_d
                elif old_val:
                    sub_largest = max(old_val.keys(), key=lambda sk: byte_len({sk: old_val[sk]}))
                    sub_v = old_val[sub_largest]
                    cp_d = dict(old_val)
                    if isinstance(sub_v, str) and len(sub_v) > 80:
                        cp_d[sub_largest] = sub_v[: max(40, len(sub_v) // 2)].rstrip() + "... [Truncated]"
                    elif isinstance(sub_v, list) and len(sub_v) > 1:
                        cp_d[sub_largest] = sub_v[: max(1, len(sub_v) // 2)]
                    elif len(cp_d) > 2:
                        cp_d.pop(sub_largest, None)
                        cp_d["truncated"] = True
                    else:
                        cp_d = {"truncated": True, "full_details": "parsed_document.json"}
                    new_val = cp_d

        if byte_len({target_k: new_val}) < old_sz:
            compacted[target_k] = new_val
        else:
            exhausted.add(target_k)

    sz = byte_len(compacted)
    return compacted, True, sz


def should_dehyphenate(left: str, right: str) -> bool:
    """Decide whether an end-of-line hyphen is a line-break split vs a true compound word."""
    if not left.endswith("-") or len(left) < 3 or not right:
        return False
    # Do not join if left ends with double hyphen or space-hyphen
    if left.endswith("--") or left.endswith(" -"):
        return False
    m_left = re.search(r"([A-Za-z]{2,})-$", left)
    m_right = re.match(r"^([a-z]{2,})", right)
    if not m_left or not m_right:
        return False
    prefix = m_left.group(1).lower()
    # Keep common hyphenated scientific prefixes when clearly standalone compounds
    keep_hyphen_prefixes = {
        "self", "non", "pre", "post", "sub", "anti", "co", "re", "cross",
        "multi", "high", "low", "well", "long", "short", "two", "three",
        "single", "double", "full", "half", "real", "time", "state", "end",
        "in", "out", "up", "down", "x", "y", "z", "n",
    }
    if prefix in keep_hyphen_prefixes:
        return False
    return True


def join_lines_cleanly(lines: Sequence[str]) -> str:
    """Join wrapped lines inside a paragraph with conservative de-hyphenation."""
    if not lines:
        return ""
    out = lines[0].rstrip()
    for nxt in lines[1:]:
        nxt_s = nxt.strip()
        if not nxt_s:
            continue
        if should_dehyphenate(out, nxt_s):
            out = out[:-1] + nxt_s
        else:
            # Avoid extra space between adjacent CJK characters
            if out and nxt_s and _is_cjk(out[-1]) and _is_cjk(nxt_s[0]):
                out = out + nxt_s
            else:
                out = out + " " + nxt_s
    return out


def _is_cjk(ch: str) -> bool:
    cp = ord(ch)
    return (
        0x4E00 <= cp <= 0x9FFF
        or 0x3400 <= cp <= 0x4DBF
        or 0x3000 <= cp <= 0x303F
        or 0xFF00 <= cp <= 0xFFEF
    )
