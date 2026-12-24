#!/usr/bin/env python3
"""Deterministic multi-paper corpus inventory and text extraction toolkit.

Pure Python 3 standard library with optional graceful PDF fallbacks
(pymupdf/fitz -> pypdf/PyPDF2 -> pdftotext CLI). Never writes bytecode.

Usage:
  PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/ingest_papers.py \
      --input-dir /input --work-dir /app/work
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import html as html_lib
from html.parser import HTMLParser
import io
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from typing import Any
import xml.etree.ElementTree as ET

sys.dont_write_bytecode = True

SCHEMA_VERSION = "1.0.0"

CONTROL_EXACT_NAMES = {
    "case.json": "case_metadata",
    "task.md": "task_prompt",
    "prompt.md": "task_prompt",
    "instructions.md": "task_prompt",
    "comparison-workorder.json": "workorder",
    "workorder.json": "workorder",
    "resources.yaml": "environment",
    "resources.yml": "environment",
    "environment.yaml": "environment",
    "environment.yml": "environment",
    "output_contract.json": "contract_metadata",
    "schema.json": "contract_metadata",
}

TEXT_EXTS = {".md", ".markdown", ".txt", ".rst", ".tex", ".text"}
JSON_EXTS = {".json"}
HTML_EXTS = {".html", ".htm", ".xhtml"}
XML_EXTS = {".xml", ".jats", ".tei", ".nxml"}
CSV_EXTS = {".csv", ".tsv"}
PDF_EXTS = {".pdf"}
YAML_EXTS = {".yaml", ".yml"}

DOI_RE = re.compile(r"\b(10\.\d{4,9}/[-._;()/:A-Za-z0-9]+)\b")
YEAR_RE = re.compile(r"\b((?:19|20)\d{2})\b")

CAPTION_RE = re.compile(
    r"^\s*(?:"
    r"(Table|Tab\.?|Figure|Fig\.?|Supplementary\s+(?:Table|Figure))\s*([A-Za-z]?\d+[a-z]?)"
    r"|"
    r"(表|图|附表|附图)\s*([A-Za-z]?\d+[a-z]?)"
    r")\s*[:：.\-–—]?\s*(.*)$",
    re.IGNORECASE,
)

INLINE_PARA_ID_RES = [
    re.compile(r"^\s*<!--\s*(?:paragraph_id|para_id|pid)\s*[:=]\s*([A-Za-z0-9_.:/-]+)\s*-->\s*(.*)$", re.IGNORECASE),
    re.compile(r"^\s*\[((?:para|par|paragraph|p|sec)[-_:.]?\d+[A-Za-z0-9_.:-]*)\]\s+(.*)$", re.IGNORECASE),
    re.compile(r"^\s*(?:paragraph_id|para_id)\s*[:=]\s*([A-Za-z0-9_.:/-]+)\s*[|\t-]+\s*(.*)$", re.IGNORECASE),
]

UNIT_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("%", re.compile(r"(?<!\w)(?:\d+(?:\.\d+)?)\s*(?:wt\.?|vol\.?|at\.?)?%")),
    ("mg/L", re.compile(r"\bmg\s*(?:/|·|\s)\s*L(?:-1|⁻¹)?\b")),
    ("ug/L", re.compile(r"\b(?:ug|μg|µg)\s*(?:/|·|\s)\s*L(?:-1|⁻¹)?\b")),
    ("mg/g", re.compile(r"\bmg\s*(?:/|·|\s)\s*g(?:-1|⁻¹)?\b")),
    ("mmol/g", re.compile(r"\bmmol\s*(?:/|·|\s)\s*g(?:-1|⁻¹)?\b")),
    ("mM", re.compile(r"\b\d+(?:\.\d+)?\s*mM\b")),
    ("uM", re.compile(r"\b\d+(?:\.\d+)?\s*(?:uM|μM|µM)\b")),
    ("mol/L", re.compile(r"\bmol\s*(?:/|·|\s)\s*L(?:-1|⁻¹)?\b")),
    ("g/L", re.compile(r"\bg\s*(?:/|·|\s)\s*L(?:-1|⁻¹)?\b")),
    ("ppm", re.compile(r"\b\d+(?:\.\d+)?\s*ppm\b", re.IGNORECASE)),
    ("ppb", re.compile(r"\b\d+(?:\.\d+)?\s*ppb\b", re.IGNORECASE)),
    ("degC", re.compile(r"(?:\d+(?:\.\d+)?)\s*(?:°C|℃|deg\s*C)\b")),
    ("K", re.compile(r"\b\d+(?:\.\d+)?\s*K\b")),
    ("pH", re.compile(r"\bpH\s*(?:=|of|at|~|≈)?\s*\d+(?:\.\d+)?\b")),
    ("min-1", re.compile(r"\bmin(?:\^-1|-1|⁻¹)\b")),
    ("s-1", re.compile(r"\bs(?:\^-1|-1|⁻¹)\b")),
    ("min", re.compile(r"\b\d+(?:\.\d+)?\s*min(?:s|utes?)?\b")),
    ("h", re.compile(r"\b\d+(?:\.\d+)?\s*(?:h|hr|hrs|hours?)\b")),
    ("ms", re.compile(r"\b\d+(?:\.\d+)?\s*ms\b")),
    ("s", re.compile(r"\b\d+(?:\.\d+)?\s*(?:s|sec|secs|seconds?)\b")),
    ("nm", re.compile(r"\b\d+(?:\.\d+)?\s*nm\b")),
    ("um", re.compile(r"\b\d+(?:\.\d+)?\s*(?:um|μm|µm)\b")),
    ("m2/g", re.compile(r"\bm(?:\^2|2|²)\s*(?:/|·|\s)\s*g(?:-1|⁻¹)?\b")),
    ("kJ/mol", re.compile(r"\bkJ\s*(?:/|·|\s)\s*mol(?:-1|⁻¹)?\b")),
    ("eV", re.compile(r"\b\d+(?:\.\d+)?\s*eV\b")),
    ("mW/cm2", re.compile(r"\bmW\s*/\s*cm(?:\^2|2|²)\b")),
    ("W", re.compile(r"\b\d+(?:\.\d+)?\s*(?:W|mW|kW)\b")),
    ("GPU-hours", re.compile(r"\bGPU[- ]?hours?\b", re.IGNORECASE)),
    ("FLOPs", re.compile(r"\b(?:[GMTP]?FLOPs?)\b")),
    ("USD", re.compile(r"(?:\$\s*\d+(?:,\d{3})*(?:\.\d+)?|\b\d+(?:\.\d+)?\s*(?:USD|dollars?)\b)", re.IGNORECASE)),
    ("CNY", re.compile(r"\b\d+(?:\.\d+)?\s*(?:CNY|RMB)\b", re.IGNORECASE)),
    ("tokens", re.compile(r"\b\d+(?:\.\d+)?\s*[KMB]?\s*tokens?\b", re.IGNORECASE)),
    ("epochs", re.compile(r"\b\d+\s*epochs?\b", re.IGNORECASE)),
]

METRIC_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("accuracy", re.compile(r"\b(?:accuracy|acc\.?|准确率|正确率)\b", re.IGNORECASE)),
    ("F1", re.compile(r"\b(?:macro[- ]?F1|micro[- ]?F1|weighted[- ]?F1|F1[- ]?score|F1)\b", re.IGNORECASE)),
    ("precision", re.compile(r"\b(?:precision|精确率)\b", re.IGNORECASE)),
    ("recall", re.compile(r"\b(?:recall|sensitivity|召回率|灵敏度)\b", re.IGNORECASE)),
    ("AUC", re.compile(r"\b(?:AUROC|AUPRC|ROC[- ]?AUC|AUC)\b", re.IGNORECASE)),
    ("RMSE", re.compile(r"\bRMSE\b")),
    ("MAE", re.compile(r"\bMAE\b")),
    ("MSE", re.compile(r"\bMSE\b")),
    ("R2", re.compile(r"\bR(?:\^2|2|²)\b")),
    ("BLEU", re.compile(r"\bBLEU(?:-\d+)?\b")),
    ("ROUGE", re.compile(r"\bROUGE(?:-[12L])?\b")),
    ("mAP", re.compile(r"\bmAP(?:@\d+(?:\.\d+)?)?\b")),
    ("IoU", re.compile(r"\b(?:mIoU|IoU|Dice)\b")),
    ("pass@k", re.compile(r"\bpass@\d+\b", re.IGNORECASE)),
    ("removal_efficiency", re.compile(r"\b(?:removal\s+(?:efficiency|rate)|degradation\s+(?:efficiency|rate)|去除率|降解率)\b", re.IGNORECASE)),
    ("adsorption_capacity", re.compile(r"\b(?:adsorption\s+capacity|q_?max|q_?e|吸附量|吸附容量)\b", re.IGNORECASE)),
    ("rate_constant", re.compile(r"\b(?:k_?obs|rate\s+constant|速率常数)\b", re.IGNORECASE)),
    ("yield_or_selectivity", re.compile(r"\b(?:yield|selectivity|conversion|Faradaic\s+efficiency|产率|选择性|转化率)\b", re.IGNORECASE)),
    ("effect_size", re.compile(r"\b(?:hazard\s+ratio|odds\s+ratio|risk\s+ratio|Cohen'?s\s+d|Hedges'?\s+g|HR|OR|RR)\b")),
    ("latency_or_throughput", re.compile(r"\b(?:latency|throughput|speedup|runtime|wall[- ]?clock)\b", re.IGNORECASE)),
    ("p_value_or_CI", re.compile(r"(?:\bp\s*[<≤=]\s*0?\.\d+\b|\b95%\s*CI\b|±)")),
]

NUM_RE = re.compile(r"\b\d+(?:\.\d+)?\b")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def decode_text_bytes(raw: bytes) -> tuple[str, str, list[str]]:
    notes: list[str] = []
    for enc in ("utf-8-sig", "utf-8"):
        try:
            return raw.decode(enc), enc, notes
        except UnicodeDecodeError:
            pass
    for enc in ("gb18030", "cp1252", "latin-1"):
        try:
            txt = raw.decode(enc)
            notes.append(f"Decoded using fallback encoding {enc}")
            return txt, enc, notes
        except UnicodeDecodeError:
            continue
    notes.append("Decoded with utf-8 replacement characters")
    return raw.decode("utf-8", errors="replace"), "utf-8-replace", notes


def safe_slug(text: str, max_len: int = 48) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", text.strip()).strip("._-")
    if not cleaned:
        cleaned = "doc"
    return cleaned[:max_len]


def normalize_title(title: str) -> str:
    low = re.sub(r"[^a-z0-9\u4e00-\u9fff]+", " ", title.lower()).strip()
    return re.sub(r"\s+", " ", low)


def title_jaccard(t1: str, t2: str) -> float:
    toks1 = set(normalize_title(t1).split())
    toks2 = set(normalize_title(t2).split())
    if not toks1 or not toks2:
        return 0.0
    return len(toks1 & toks2) / len(toks1 | toks2)


def classify_file_role(rel_path: str, path: Path) -> str:
    low_name = path.name.lower()
    low_rel = rel_path.lower().replace("\\", "/")
    if low_name in CONTROL_EXACT_NAMES:
        # Only root-level or environment/ control files are control files
        parts = low_rel.split("/")
        if len(parts) == 1 or (len(parts) == 2 and parts[0] in {"environment", "meta", "config"}):
            return CONTROL_EXACT_NAMES[low_name]
    if "workorder" in low_name and path.suffix.lower() == ".json":
        return "workorder"
    ext = path.suffix.lower()
    if ext in PDF_EXTS | TEXT_EXTS | JSON_EXTS | HTML_EXTS | XML_EXTS | CSV_EXTS:
        return "corpus_candidate"
    if ext in YAML_EXTS:
        if "resource" in low_name or "env" in low_name:
            return "environment"
        return "auxiliary_text"
    return "binary_or_other"


def summarize_output_contract(contract: Any) -> dict[str, Any]:
    """Produce a compact deterministic summary of case.json output_contract."""
    summary: dict[str, Any] = {
        "present": contract is not None,
        "contract_style": "none",
        "required_top_level_keys": [],
        "additional_properties_forbidden": False,
        "properties_types": {},
        "enums": {},
    }
    if contract is None:
        return summary
    if isinstance(contract, list):
        summary["contract_style"] = "key_list"
        summary["required_top_level_keys"] = [str(x) for x in contract if isinstance(x, str)]
        return summary
    if not isinstance(contract, dict):
        summary["contract_style"] = "primitive"
        return summary

    # Unwrap nested schema wrapper if present
    schema = contract
    for wrapper in ("result_schema", "json_schema", "schema"):
        if isinstance(contract.get(wrapper), dict):
            schema = contract[wrapper]
            break

    if isinstance(schema.get("properties"), dict) or isinstance(schema.get("required"), list):
        summary["contract_style"] = "json_schema"
        req = schema.get("required", [])
        if isinstance(req, list):
            summary["required_top_level_keys"] = [str(x) for x in req if isinstance(x, str)]
        if schema.get("additionalProperties") is False:
            summary["additional_properties_forbidden"] = True
        props = schema.get("properties", {})
        if isinstance(props, dict):
            for k, v in props.items():
                if isinstance(v, dict):
                    if "type" in v:
                        summary["properties_types"][k] = v["type"]
                    if isinstance(v.get("enum"), list):
                        summary["enums"][k] = v["enum"]
        return summary

    if isinstance(schema.get("required_fields"), list) or isinstance(schema.get("required_keys"), list):
        summary["contract_style"] = "field_spec"
        req = schema.get("required_fields") or schema.get("required_keys") or []
        summary["required_top_level_keys"] = [str(x) for x in req if isinstance(x, str)]
        fields = schema.get("fields")
        if isinstance(fields, dict):
            for k, v in fields.items():
                summary["properties_types"][k] = v.get("type", "any") if isinstance(v, dict) else str(v)
        return summary

    # Direct key -> type/template mapping
    summary["contract_style"] = "template_dict"
    summary["required_top_level_keys"] = list(schema.keys())
    for k, v in schema.items():
        if isinstance(v, str):
            summary["properties_types"][k] = v
        elif isinstance(v, list):
            summary["properties_types"][k] = "array"
        elif isinstance(v, dict):
            summary["properties_types"][k] = "object"
        elif isinstance(v, bool):
            summary["properties_types"][k] = "boolean"
        elif isinstance(v, (int, float)):
            summary["properties_types"][k] = "number"
    return summary


def parse_environment_tools(path: Path) -> list[str]:
    """Lightweight stdlib parser for environment/resources.yaml tool names."""
    try:
        text, _, _ = decode_text_bytes(path.read_bytes())
    except OSError:
        return []
    tools: list[str] = []
    for line in text.splitlines():
        m = re.match(r"^\s*(?:-\s*)?(?:name|tool)\s*:\s*[\"']?([^\"'#\n]+)[\"']?", line)
        if m:
            val = m.group(1).strip()
            if val and val not in tools:
                tools.append(val)
    return tools


class _SimpleHTMLDocParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.title: str = ""
        self.doi: str = ""
        self.year: str = ""
        self.paragraphs: list[dict[str, Any]] = []
        self.headings: list[dict[str, Any]] = []
        self._skip_depth = 0
        self._in_title = False
        self._block_tag: str | None = None
        self._block_id: str | None = None
        self._block_buf: list[str] = []
        self._current_section = ""
        self._derived_idx = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        attr_map = {k.lower(): (v or "") for k, v in attrs}
        if t in {"script", "style", "noscript"}:
            self._skip_depth += 1
            return
        if t == "meta":
            name = attr_map.get("name", "").lower()
            content = attr_map.get("content", "").strip()
            if name in {"citation_doi", "dc.identifier"} and not self.doi:
                m = DOI_RE.search(content)
                if m:
                    self.doi = m.group(1).rstrip(".,;)")
            elif name in {"citation_title", "dc.title"} and content and not self.title:
                self.title = content
            elif name in {"citation_publication_date", "citation_date", "dc.date"} and not self.year:
                m = YEAR_RE.search(content)
                if m:
                    self.year = m.group(1)
            return
        if self._skip_depth > 0:
            return
        if t == "title":
            self._in_title = True
            return
        if t in {"h1", "h2", "h3", "h4", "h5", "h6", "p", "li", "figcaption", "caption", "tr", "blockquote"}:
            self._flush_block()
            self._block_tag = t
            self._block_id = (
                attr_map.get("data-paragraph-id")
                or attr_map.get("paragraph_id")
                or attr_map.get("id")
                or None
            )
            self._block_buf = []

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t in {"script", "style", "noscript"}:
            self._skip_depth = max(0, self._skip_depth - 1)
            return
        if t == "title":
            self._in_title = False
            return
        if t == self._block_tag:
            self._flush_block()

    def handle_data(self, data: str) -> None:
        if self._skip_depth > 0:
            return
        if self._in_title and not self.title:
            cleaned = re.sub(r"\s+", " ", data).strip()
            if cleaned:
                self.title = cleaned
        if self._block_tag is not None:
            self._block_buf.append(data)

    def _flush_block(self) -> None:
        if self._block_tag is None:
            return
        text = re.sub(r"\s+", " ", "".join(self._block_buf)).strip()
        tag = self._block_tag
        native_id = self._block_id.strip() if self._block_id else None
        self._block_tag = None
        self._block_id = None
        self._block_buf = []
        if not text:
            return
        if tag.startswith("h") and len(tag) == 2 and tag[1].isdigit():
            self._current_section = text
            self.headings.append(
                {
                    "heading": text,
                    "level": int(tag[1]),
                    "page": None,
                    "line": None,
                    "paragraph_id": native_id,
                }
            )
            if not self.title and tag == "h1":
                self.title = text
            return
        if native_id:
            pid = native_id
            is_native = True
        else:
            self._derived_idx += 1
            pid = f"derived:p{self._derived_idx:04d}"
            is_native = False
        self.paragraphs.append(
            {
                "paragraph_id": pid,
                "is_native_id": is_native,
                "page": None,
                "line_start": None,
                "line_end": None,
                "section": self._current_section,
                "text": text,
            }
        )


def parse_markdown_or_text(text: str) -> dict[str, Any]:
    """Parse Markdown/TXT/LaTeX into structured paragraphs, headings, and frontmatter."""
    lines = text.splitlines()
    frontmatter: dict[str, str] = {}
    start_idx = 0
    if lines and lines[0].strip() == "---":
        for i in range(1, min(len(lines), 60)):
            if lines[i].strip() == "---":
                for fline in lines[1:i]:
                    m = re.match(r"^\s*([A-Za-z0-9_-]+)\s*:\s*(.+?)\s*$", fline)
                    if m:
                        frontmatter[m.group(1).lower()] = m.group(2).strip().strip("\"'")
                start_idx = i + 1
                break

    headings: list[dict[str, Any]] = []
    paragraphs: list[dict[str, Any]] = []
    current_section = ""
    buf: list[str] = []
    buf_start = start_idx + 1
    pending_native_id: str | None = None
    derived_counter = 0
    in_table = False

    def flush_buf(end_line: int) -> None:
        nonlocal buf, pending_native_id, derived_counter
        if not buf:
            return
        joined = "\n".join(buf).strip()
        buf = []
        if not joined:
            pending_native_id = None
            return
        pid = pending_native_id
        is_native = False
        if pid:
            is_native = True
        else:
            # Check first line for inline native paragraph_id marker
            first_line = joined.splitlines()[0]
            rest_lines = joined.splitlines()[1:]
            for rx in INLINE_PARA_ID_RES:
                mm = rx.match(first_line)
                if mm:
                    pid = mm.group(1).strip()
                    is_native = True
                    remainder = mm.group(2).strip()
                    joined = "\n".join(([remainder] if remainder else []) + rest_lines).strip()
                    break
        if not pid:
            derived_counter += 1
            pid = f"derived:p{derived_counter:04d}"
        pending_native_id = None
        if not joined:
            return
        paragraphs.append(
            {
                "paragraph_id": pid,
                "is_native_id": is_native,
                "page": None,
                "line_start": buf_start,
                "line_end": end_line,
                "section": current_section,
                "text": joined,
            }
        )

    for idx in range(start_idx, len(lines)):
        lineno = idx + 1
        raw_line = lines[idx]
        stripped = raw_line.strip()

        # Pure HTML comment carrying paragraph_id for next block
        m_comment = re.match(
            r"^<!--\s*(?:paragraph_id|para_id|pid)\s*[:=]\s*([A-Za-z0-9_.:/-]+)\s*-->$",
            stripped,
            re.IGNORECASE,
        )
        if m_comment:
            flush_buf(lineno - 1)
            pending_native_id = m_comment.group(1).strip()
            buf_start = lineno + 1
            continue

        # Markdown heading
        m_md_h = re.match(r"^(#{1,6})\s+(.+?)\s*#*$", stripped)
        m_tex_h = re.match(r"^\\((?:sub){0,2}section)\*?\{(.+?)\}", stripped)
        if m_md_h or m_tex_h:
            flush_buf(lineno - 1)
            in_table = False
            if m_md_h:
                level = len(m_md_h.group(1))
                htext = m_md_h.group(2).strip()
            else:
                sec_cmd = m_tex_h.group(1)  # type: ignore[union-attr]
                level = 1 + sec_cmd.count("sub")
                htext = m_tex_h.group(2).strip()  # type: ignore[union-attr]
            current_section = htext
            headings.append(
                {
                    "heading": htext,
                    "level": level,
                    "page": None,
                    "line": lineno,
                    "paragraph_id": None,
                }
            )
            continue

        # Blank line separates paragraphs
        if not stripped:
            flush_buf(lineno - 1)
            in_table = False
            continue

        # Keep pipe tables together as one coherent block
        is_table_line = stripped.startswith("|") and stripped.count("|") >= 2
        if is_table_line and not in_table and buf:
            flush_buf(lineno - 1)
            buf_start = lineno
            in_table = True
        elif not is_table_line and in_table:
            flush_buf(lineno - 1)
            buf_start = lineno
            in_table = False

        # Inline native paragraph marker starts a new paragraph even without blank line
        if buf and not in_table:
            if any(rx.match(stripped) for rx in INLINE_PARA_ID_RES):
                flush_buf(lineno - 1)
                buf_start = lineno

        if not buf:
            buf_start = lineno
            in_table = is_table_line
        buf.append(raw_line.rstrip())

    flush_buf(len(lines))

    return {
        "frontmatter": frontmatter,
        "headings": headings,
        "paragraphs": paragraphs,
        "page_count": None,
    }


def parse_xml_document(raw: bytes) -> tuple[dict[str, Any], str, list[str]]:
    text, _, notes = decode_text_bytes(raw)
    try:
        root = ET.fromstring(text)
    except ET.ParseError as exc:
        notes.append(f"XML parse error ({exc}); falling back to HTML parser")
        return parse_html_document(raw, extra_notes=notes)

    def local_tag(tag: str) -> str:
        return tag.split("}", 1)[-1].lower() if "}" in tag else tag.lower()

    title = ""
    doi = ""
    year = ""
    source_doc_id = ""
    headings: list[dict[str, Any]] = []
    paragraphs: list[dict[str, Any]] = []
    derived_idx = 0

    for attr_name in ("id", "doc_id", "document_id", "source_document_id"):
        if root.attrib.get(attr_name):
            source_doc_id = root.attrib[attr_name].strip()
            break

    def walk(elem: ET.Element, current_section: str) -> None:
        nonlocal title, doi, year, source_doc_id, derived_idx
        tag = local_tag(elem.tag)
        full_text = re.sub(r"\s+", " ", "".join(elem.itertext())).strip()

        if tag in {"article-title", "title"} and full_text and not title:
            title = full_text
            return
        if tag in {"article-id", "idno"}:
            id_type = (elem.attrib.get("pub-id-type") or elem.attrib.get("type") or "").lower()
            if id_type == "doi" and full_text and not doi:
                doi = full_text.rstrip(".,;)")
            elif not source_doc_id and id_type in {"doc", "document", "pmid", "pmcid"}:
                source_doc_id = full_text
            return
        if tag == "year" and full_text and not year:
            m = YEAR_RE.search(full_text)
            if m:
                year = m.group(1)
            return

        if tag in {"sec", "section", "div"}:
            sec_title = current_section
            for child in elem:
                if local_tag(child.tag) in {"title", "head", "label"}:
                    ct = re.sub(r"\s+", " ", "".join(child.itertext())).strip()
                    if ct:
                        sec_title = ct
                        headings.append(
                            {"heading": ct, "level": 2, "page": None, "line": None, "paragraph_id": None}
                        )
                        break
            for child in elem:
                if local_tag(child.tag) not in {"title", "head"}:
                    walk(child, sec_title)
            return

        if tag in {"p", "paragraph", "caption", "table-wrap", "fig"}:
            if not full_text:
                return
            native_id = (
                elem.attrib.get("paragraph_id")
                or elem.attrib.get("para_id")
                or elem.attrib.get("id")
                or elem.attrib.get("{http://www.w3.org/XML/1998/namespace}id")
            )
            if native_id:
                pid = native_id.strip()
                is_native = True
            else:
                derived_idx += 1
                pid = f"derived:p{derived_idx:04d}"
                is_native = False
            paragraphs.append(
                {
                    "paragraph_id": pid,
                    "is_native_id": is_native,
                    "page": None,
                    "line_start": None,
                    "line_end": None,
                    "section": current_section,
                    "text": full_text,
                }
            )
            return

        for child in elem:
            walk(child, current_section)

    walk(root, "")
    if not paragraphs:
        flat = re.sub(r"\s+", " ", "".join(root.itertext())).strip()
        if flat:
            paragraphs.append(
                {
                    "paragraph_id": "derived:p0001",
                    "is_native_id": False,
                    "page": None,
                    "line_start": None,
                    "line_end": None,
                    "section": "",
                    "text": flat,
                }
            )

    return (
        {
            "frontmatter": {"title": title, "doi": doi, "year": year, "source_document_id": source_doc_id},
            "headings": headings,
            "paragraphs": paragraphs,
            "page_count": None,
        },
        "xml_etree",
        notes,
    )


def parse_html_document(raw: bytes, extra_notes: list[str] | None = None) -> tuple[dict[str, Any], str, list[str]]:
    text, _, notes = decode_text_bytes(raw)
    if extra_notes:
        notes = list(extra_notes) + notes
    parser = _SimpleHTMLDocParser()
    parser.feed(text)
    parser.close()
    parser._flush_block()
    return (
        {
            "frontmatter": {"title": parser.title, "doi": parser.doi, "year": parser.year},
            "headings": parser.headings,
            "paragraphs": parser.paragraphs,
            "page_count": None,
        },
        "html_parser",
        notes,
    )


def parse_csv_document(raw: bytes, delimiter: str = ",") -> tuple[dict[str, Any], str, list[str]]:
    text, _, notes = decode_text_bytes(raw)
    reader = csv.reader(io.StringIO(text), delimiter=delimiter)
    rows = list(reader)
    if not rows:
        notes.append("Empty CSV/TSV file")
        return {"frontmatter": {}, "headings": [], "paragraphs": [], "page_count": None}, "csv_stdlib", notes

    header = [c.strip() for c in rows[0]]
    paragraphs: list[dict[str, Any]] = [
        {
            "paragraph_id": "derived:row0001",
            "is_native_id": False,
            "page": None,
            "line_start": 1,
            "line_end": 1,
            "section": "header",
            "text": " | ".join(header),
        }
    ]
    for ridx, row in enumerate(rows[1:], start=2):
        pairs = []
        for cidx, cell in enumerate(row):
            col = header[cidx] if cidx < len(header) and header[cidx] else f"col_{cidx + 1}"
            pairs.append(f"{col}={cell.strip()}")
        paragraphs.append(
            {
                "paragraph_id": f"derived:row{ridx:04d}",
                "is_native_id": False,
                "page": None,
                "line_start": ridx,
                "line_end": ridx,
                "section": "data_rows",
                "text": " | ".join(pairs),
            }
        )
    return (
        {
            "frontmatter": {},
            "headings": [{"heading": f"Table ({len(rows) - 1} rows, {len(header)} cols)", "level": 1, "page": None, "line": 1, "paragraph_id": "derived:row0001"}],
            "paragraphs": paragraphs,
            "page_count": None,
        },
        "csv_stdlib",
        notes,
    )


def parse_pdf_document(path: Path) -> tuple[dict[str, Any], str, str, list[str]]:
    """Parse PDF with fitz -> pypdf/PyPDF2 -> pdftotext fallback chain."""
    notes: list[str] = []
    try:
        head = path.read_bytes()[:1024]
    except OSError as exc:
        return {"frontmatter": {}, "headings": [], "paragraphs": [], "page_count": 0}, "failed", "none", [f"Read error: {exc}"]

    if not head or b"%PDF-" not in head:
        return (
            {"frontmatter": {}, "headings": [], "paragraphs": [], "page_count": 0},
            "failed",
            "header_check",
            ["Invalid or corrupt PDF: missing %PDF- header"],
        )

    pages_text: list[str] | None = None
    method = "none"
    extractor_errors: list[str] = []
    pdf_meta: dict[str, str] = {}

    # 1. PyMuPDF (fitz)
    try:
        import fitz  # type: ignore

        try:
            doc = fitz.open(str(path))
            meta = doc.metadata or {}
            if isinstance(meta, dict):
                if meta.get("title"):
                    pdf_meta["title"] = str(meta["title"]).strip()
            pages_text = [page.get_text("text") or "" for page in doc]
            doc.close()
            method = "pymupdf"
        except Exception as exc:
            extractor_errors.append(f"pymupdf error: {exc}")
    except ImportError:
        pass

    # 2. pypdf / PyPDF2
    if pages_text is None:
        for mod_name in ("pypdf", "PyPDF2"):
            try:
                mod = __import__(mod_name)
                try:
                    reader = mod.PdfReader(str(path))
                    if getattr(reader, "metadata", None):
                        tval = getattr(reader.metadata, "title", None)
                        if tval:
                            pdf_meta["title"] = str(tval).strip()
                    pages_text = [(pg.extract_text() or "") for pg in reader.pages]
                    method = mod_name
                    break
                except Exception as exc:
                    extractor_errors.append(f"{mod_name} error: {exc}")
            except ImportError:
                continue

    # 3. pdftotext CLI
    if pages_text is None:
        pdftotext_bin = shutil.which("pdftotext")
        if pdftotext_bin:
            for extra_args in (["-layout"], []):
                try:
                    proc = subprocess.run(
                        [pdftotext_bin, *extra_args, str(path), "-"],
                        capture_output=True,
                        timeout=60,
                        check=False,
                    )
                    if proc.returncode == 0:
                        raw_out, _, _ = decode_text_bytes(proc.stdout)
                        pages_text = raw_out.split("\x0c")
                        if pages_text and not pages_text[-1].strip() and len(pages_text) > 1:
                            pages_text = pages_text[:-1]
                        method = "pdftotext"
                        break
                    else:
                        err_txt = proc.stderr.decode("utf-8", errors="replace").strip()
                        extractor_errors.append(f"pdftotext rc={proc.returncode}: {err_txt[:160]}")
                except Exception as exc:
                    extractor_errors.append(f"pdftotext error: {exc}")

    if pages_text is None:
        if not extractor_errors:
            extractor_errors.append("No PDF extraction backend installed (fitz/pypdf/pdftotext unavailable)")
        return (
            {"frontmatter": pdf_meta, "headings": [], "paragraphs": [], "page_count": 0},
            "failed",
            method,
            extractor_errors,
        )

    notes.extend(extractor_errors)
    page_count = len(pages_text)
    paragraphs: list[dict[str, Any]] = []
    headings: list[dict[str, Any]] = []
    non_empty_pages = 0
    total_non_ws = 0
    current_section = ""

    for pnum, ptext in enumerate(pages_text, start=1):
        stripped_page = ptext.strip()
        if stripped_page:
            non_empty_pages += 1
        total_non_ws += len(re.sub(r"\s+", "", stripped_page))
        # Segment page into paragraphs on blank lines
        blocks = [b.strip() for b in re.split(r"\n\s*\n", ptext) if b.strip()]
        p_idx = 0
        for blk in blocks:
            first = blk.splitlines()[0].strip()
            # Heuristic section heading detection on short numbered/caps lines
            if len(blk.splitlines()) == 1 and len(first) <= 90 and re.match(
                r"^(?:\d+(?:\.\d+)*\.?\s+[A-Z\u4e00-\u9fff]|[A-Z][A-Z\s-]{3,40}|Abstract|Introduction|Methods?|Materials?\s+and\s+Methods?|Results?|Discussion|Conclusion|References)\b",
                first,
            ):
                current_section = first
                headings.append(
                    {"heading": first, "level": 2, "page": pnum, "line": None, "paragraph_id": None}
                )
            p_idx += 1
            paragraphs.append(
                {
                    "paragraph_id": f"derived:page{pnum:02d}:p{p_idx:04d}",
                    "is_native_id": False,
                    "page": pnum,
                    "line_start": None,
                    "line_end": None,
                    "section": current_section,
                    "text": blk,
                }
            )

    if page_count == 0 or total_non_ws == 0:
        notes.append("PDF extracted 0 text characters (suspected scanned/image-only or corrupt stream)")
        parse_status = "failed"
    elif total_non_ws < 40 or (page_count >= 2 and non_empty_pages < page_count * 0.5):
        notes.append(
            f"Low PDF text coverage ({non_empty_pages}/{page_count} non-empty pages, {total_non_ws} chars); "
            "suspected scanned pages or unextractable figures/tables"
        )
        parse_status = "partial"
    else:
        parse_status = "ok"

    return (
        {
            "frontmatter": pdf_meta,
            "headings": headings,
            "paragraphs": paragraphs,
            "page_count": page_count,
        },
        parse_status,
        method,
        notes,
    )


def extract_json_single_doc(obj: dict[str, Any]) -> dict[str, Any]:
    """Extract structured paragraphs and metadata from a JSON document object."""
    frontmatter: dict[str, str] = {}
    for k in ("source_document_id", "document_id", "doc_id", "paper_id", "id"):
        if isinstance(obj.get(k), (str, int)) and str(obj[k]).strip():
            frontmatter["source_document_id"] = str(obj[k]).strip()
            break
    for tk in ("title", "paper_title", "article_title", "name"):
        if isinstance(obj.get(tk), str) and obj[tk].strip():
            frontmatter["title"] = obj[tk].strip()
            break
    for dk in ("doi", "DOI"):
        if isinstance(obj.get(dk), str) and obj[dk].strip():
            frontmatter["doi"] = obj[dk].strip()
            break
    for yk in ("year", "publication_year", "pub_year", "date"):
        val = obj.get(yk)
        if val is not None:
            m = YEAR_RE.search(str(val))
            if m:
                frontmatter["year"] = m.group(1)
                break

    headings: list[dict[str, Any]] = []
    paragraphs: list[dict[str, Any]] = []
    derived_idx = 0

    def add_para(text: str, native_id: str | None = None, section: str = "", page: int | None = None) -> None:
        nonlocal derived_idx
        clean = text.strip()
        if not clean:
            return
        if native_id:
            pid = str(native_id).strip()
            is_native = True
        else:
            derived_idx += 1
            pid = f"derived:p{derived_idx:04d}"
            is_native = False
        paragraphs.append(
            {
                "paragraph_id": pid,
                "is_native_id": is_native,
                "page": page,
                "line_start": None,
                "line_end": None,
                "section": section,
                "text": clean,
            }
        )

    def ingest_para_list(items: list[Any], default_section: str = "") -> None:
        for item in items:
            if isinstance(item, str):
                add_para(item, section=default_section)
            elif isinstance(item, dict):
                nid = None
                for id_key in ("paragraph_id", "para_id", "pid", "block_id", "chunk_id", "id"):
                    if isinstance(item.get(id_key), (str, int)) and str(item[id_key]).strip():
                        nid = str(item[id_key]).strip()
                        break
                sec = str(item.get("section") or item.get("section_title") or item.get("heading") or default_section)
                page_val = item.get("page") if isinstance(item.get("page"), int) else None
                txt = item.get("text") or item.get("content") or item.get("body") or ""
                if isinstance(txt, list):
                    txt = "\n".join(str(x) for x in txt)
                add_para(str(txt), native_id=nid, section=sec, page=page_val)

    # Abstract field if standalone
    if isinstance(obj.get("abstract"), str) and obj["abstract"].strip():
        add_para(obj["abstract"], native_id=obj.get("abstract_paragraph_id"), section="Abstract")

    # Paragraphs / blocks / chunks list
    for list_key in ("paragraphs", "blocks", "chunks", "passages"):
        if isinstance(obj.get(list_key), list):
            ingest_para_list(obj[list_key])

    # Sections list
    if isinstance(obj.get("sections"), list):
        for sec in obj["sections"]:
            if isinstance(sec, dict):
                sec_name = str(sec.get("title") or sec.get("heading") or sec.get("name") or sec.get("section") or "")
                if sec_name:
                    headings.append({"heading": sec_name, "level": 2, "page": sec.get("page") if isinstance(sec.get("page"), int) else None, "line": None, "paragraph_id": None})
                if isinstance(sec.get("paragraphs"), list):
                    ingest_para_list(sec["paragraphs"], default_section=sec_name)
                elif isinstance(sec.get("text") or sec.get("content"), str):
                    nid = sec.get("paragraph_id") or sec.get("id")
                    add_para(str(sec.get("text") or sec.get("content")), native_id=str(nid) if nid else None, section=sec_name, page=sec.get("page") if isinstance(sec.get("page"), int) else None)

    # Pages list
    if isinstance(obj.get("pages"), list):
        for idx, pg in enumerate(obj["pages"], start=1):
            if isinstance(pg, str):
                add_para(pg, page=idx)
            elif isinstance(pg, dict):
                pnum = pg.get("page") if isinstance(pg.get("page"), int) else idx
                if isinstance(pg.get("paragraphs"), list):
                    ingest_para_list(pg["paragraphs"])
                elif isinstance(pg.get("text") or pg.get("content"), str):
                    add_para(str(pg.get("text") or pg.get("content")), native_id=pg.get("paragraph_id"), page=pnum)

    # Tables list
    if isinstance(obj.get("tables"), list):
        for tidx, tbl in enumerate(obj["tables"], start=1):
            if isinstance(tbl, dict):
                tid = tbl.get("paragraph_id") or tbl.get("table_id") or tbl.get("id")
                cap = str(tbl.get("caption") or tbl.get("title") or f"Table {tidx}")
                rows = tbl.get("rows") or tbl.get("data")
                body = cap
                if isinstance(rows, list):
                    row_lines = []
                    for r in rows:
                        if isinstance(r, list):
                            row_lines.append(" | ".join(str(c) for c in r))
                        elif isinstance(r, dict):
                            row_lines.append(" | ".join(f"{k}={v}" for k, v in r.items()))
                        else:
                            row_lines.append(str(r))
                    body = cap + "\n" + "\n".join(row_lines)
                elif isinstance(tbl.get("text") or tbl.get("markdown"), str):
                    body = cap + "\n" + str(tbl.get("text") or tbl.get("markdown"))
                add_para(body, native_id=str(tid) if tid else None, section="Tables", page=tbl.get("page") if isinstance(tbl.get("page"), int) else None)

    # Fallback flat text/content/body
    if not paragraphs:
        for fk in ("text", "content", "body", "full_text"):
            if isinstance(obj.get(fk), str) and obj[fk].strip():
                md_parsed = parse_markdown_or_text(obj[fk])
                headings.extend(md_parsed["headings"])
                paragraphs.extend(md_parsed["paragraphs"])
                break

    # Final fallback: serialize non-empty scalar fields
    if not paragraphs:
        add_para(json.dumps(obj, ensure_ascii=False, indent=2), section="json_payload")

    return {
        "frontmatter": frontmatter,
        "headings": headings,
        "paragraphs": paragraphs,
        "page_count": None,
    }


def is_doc_like_dict(item: Any) -> bool:
    if not isinstance(item, dict):
        return False
    text_keys = {"paragraphs", "sections", "pages", "blocks", "passages", "text", "content", "body", "full_text", "abstract"}
    return any(k in item for k in text_keys)


def extract_metadata_and_signals(
    parsed: dict[str, Any],
    fallback_stem: str,
    max_snippets: int = 60,
) -> dict[str, Any]:
    fm = parsed.get("frontmatter", {}) or {}
    headings = parsed.get("headings", []) or []
    paragraphs = parsed.get("paragraphs", []) or []

    full_text = "\n\n".join(p["text"] for p in paragraphs)
    first_chunk = full_text[:2500]

    # Title
    title = fm.get("title", "").strip()
    if not title and headings:
        for h in headings:
            if h.get("level") == 1 and h.get("heading"):
                title = str(h["heading"]).strip()
                break
        if not title:
            title = str(headings[0].get("heading", "")).strip()
    if not title and paragraphs:
        first_line = paragraphs[0]["text"].splitlines()[0].strip()
        if 6 <= len(first_line) <= 220:
            title = first_line
    if not title:
        title = fallback_stem

    # DOI
    doi = fm.get("doi", "").strip()
    if not doi:
        m_doi = DOI_RE.search(first_chunk) or DOI_RE.search(full_text)
        if m_doi:
            doi = m_doi.group(1).rstrip(".,;)]")

    # Year
    year = fm.get("year", "").strip()
    if not year:
        m_yr = YEAR_RE.search(first_chunk)
        if m_yr:
            year = m_yr.group(1)

    # Captions & quantitative snippets
    captions: list[dict[str, Any]] = []
    snippets: list[dict[str, Any]] = []
    unit_set: set[str] = set()
    metric_set: set[str] = set()

    for p in paragraphs:
        pid = p["paragraph_id"]
        page = p.get("page")
        line_start = p.get("line_start")
        sec = p.get("section", "")
        text = p["text"]

        for offset, line in enumerate(text.splitlines()):
            ls = line.strip()
            if not ls:
                continue
            m_cap = CAPTION_RE.match(ls)
            if m_cap:
                raw_kind = (m_cap.group(1) or m_cap.group(3) or "").lower()
                kind = "table" if ("tab" in raw_kind or "表" in raw_kind) else "figure"
                label = f"{(m_cap.group(1) or m_cap.group(3)).strip()} {(m_cap.group(2) or m_cap.group(4)).strip()}"
                captions.append(
                    {
                        "kind": kind,
                        "label": label,
                        "caption": ls[:240],
                        "page": page,
                        "line": (line_start + offset) if isinstance(line_start, int) else None,
                        "paragraph_id": pid,
                    }
                )

        matched_units = [uname for uname, rx in UNIT_PATTERNS if rx.search(text)]
        matched_metrics = [mname for mname, rx in METRIC_PATTERNS if rx.search(text)]
        unit_set.update(matched_units)
        metric_set.update(matched_metrics)

        if (matched_units or matched_metrics) and NUM_RE.search(text):
            if len(snippets) < max_snippets:
                compact = re.sub(r"\s+", " ", text).strip()
                snippets.append(
                    {
                        "paragraph_id": pid,
                        "page": page,
                        "line_start": line_start,
                        "section": sec,
                        "units": matched_units,
                        "metrics": matched_metrics,
                        "snippet": compact[:240],
                    }
                )

    return {
        "metadata": {
            "title": title,
            "doi": doi or None,
            "year": year or None,
        },
        "table_and_figure_captions": captions[:80],
        "quantitative_snippets": snippets,
        "unit_inventory": sorted(unit_set),
        "metric_inventory": sorted(metric_set),
    }


def write_extracted_text(
    out_path: Path,
    paper_id: str,
    source_document_id: str,
    rel_path: str,
    parse_status: str,
    paragraphs: list[dict[str, Any]],
) -> tuple[int, int]:
    lines: list[str] = [
        f"=== PAPER {paper_id} | source_document_id: {source_document_id} | rel_path: {rel_path} | parse_status: {parse_status} ===",
        "",
    ]
    total_chars = 0
    total_words = 0
    for p in paragraphs:
        id_kind = "native" if p.get("is_native_id") else "derived"
        loc_parts = [f"paragraph_id={p['paragraph_id']} ({id_kind})"]
        if p.get("page") is not None:
            loc_parts.append(f"page={p['page']}")
        if p.get("section"):
            loc_parts.append(f"section={p['section']}")
        if p.get("line_start") is not None:
            if p.get("line_end") is not None and p["line_end"] != p["line_start"]:
                loc_parts.append(f"lines={p['line_start']}-{p['line_end']}")
            else:
                loc_parts.append(f"line={p['line_start']}")
        lines.append("[" + " | ".join(loc_parts) + "]")
        lines.append(p["text"])
        lines.append("")
        total_chars += len(p["text"])
        total_words += len(p["text"].split())

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("\n".join(lines), encoding="utf-8")
    return total_chars, total_words


def detect_duplicates(papers: list[dict[str, Any]]) -> list[dict[str, Any]]:
    candidates: list[dict[str, Any]] = []
    seen_pairs: set[tuple[str, str, str]] = set()

    for i in range(len(papers)):
        for j in range(i + 1, len(papers)):
            p1, p2 = papers[i], papers[j]
            pid1, pid2 = p1["paper_id"], p2["paper_id"]
            # 1. Exact SHA-256 duplicate (only for non-embedded distinct files or identical content hashes)
            h1, h2 = p1.get("content_sha256"), p2.get("content_sha256")
            if h1 and h2 and h1 == h2:
                key = (pid1, pid2, "exact_sha256")
                if key not in seen_pairs:
                    seen_pairs.add(key)
                    candidates.append(
                        {
                            "paper_ids": [pid1, pid2],
                            "source_document_ids": [p1["source_document_id"], p2["source_document_id"]],
                            "reason": "exact_sha256",
                            "same_content_hash": True,
                            "detail": f"Identical SHA-256 ({h1[:12]}...)",
                        }
                    )
                continue

            # 2. Matching DOI
            d1 = (p1.get("metadata", {}).get("doi") or "").lower().strip()
            d2 = (p2.get("metadata", {}).get("doi") or "").lower().strip()
            if d1 and d2 and d1 == d2:
                key = (pid1, pid2, "matching_doi")
                if key not in seen_pairs:
                    seen_pairs.add(key)
                    candidates.append(
                        {
                            "paper_ids": [pid1, pid2],
                            "source_document_ids": [p1["source_document_id"], p2["source_document_id"]],
                            "reason": "matching_doi_possible_version",
                            "same_content_hash": False,
                            "detail": f"Same DOI ({d1}) with differing file content; check for preprint/version duplicate",
                        }
                    )
                continue

            # 3. Near-identical title
            t1 = (p1.get("metadata", {}).get("title") or "").strip()
            t2 = (p2.get("metadata", {}).get("title") or "").strip()
            nt1, nt2 = normalize_title(t1), normalize_title(t2)
            if nt1 and nt2 and len(nt1.split()) >= 4 and len(nt2.split()) >= 4:
                sim = title_jaccard(t1, t2)
                if nt1 == nt2 or sim >= 0.85:
                    key = (pid1, pid2, "similar_title")
                    if key not in seen_pairs:
                        seen_pairs.add(key)
                        candidates.append(
                            {
                                "paper_ids": [pid1, pid2],
                                "source_document_ids": [p1["source_document_id"], p2["source_document_id"]],
                                "reason": "matching_title_possible_version",
                                "same_content_hash": False,
                                "title_jaccard": round(sim, 3),
                                "detail": f"High title similarity ({sim:.2f}): '{t1[:80]}' vs '{t2[:80]}'",
                            }
                        )

    return candidates


def ingest_corpus(input_dir: Path, work_dir: Path) -> dict[str, Any]:
    work_dir.mkdir(parents=True, exist_ok=True)
    extracted_dir = work_dir / "extracted"
    extracted_dir.mkdir(parents=True, exist_ok=True)

    warnings: list[str] = []
    inventory: list[dict[str, Any]] = []

    case_data: dict[str, Any] | None = None
    case_path_rel: str | None = None
    task_md_rel: str | None = None
    task_md_text: str = ""
    workorder_data: dict[str, Any] | None = None
    workorder_rel: str | None = None
    env_tools: list[str] = []
    corpus_files: list[tuple[str, Path]] = []

    if not input_dir.exists() or not input_dir.is_dir():
        raise FileNotFoundError(f"Input directory does not exist: {input_dir}")

    all_paths = sorted(p for p in input_dir.rglob("*") if p.is_file() and not p.is_symlink())
    for p in all_paths:
        rel = str(p.relative_to(input_dir)).replace("\\", "/")
        role = classify_file_role(rel, p)
        try:
            fsize = p.stat().st_size
            fsha = sha256_file(p)
            readable = True
        except OSError as exc:
            fsize = 0
            fsha = ""
            readable = False
            warnings.append(f"Cannot read file {rel}: {exc}")

        inv_entry = {
            "rel_path": rel,
            "size_bytes": fsize,
            "sha256": fsha,
            "ext": p.suffix.lower(),
            "role": role,
            "readable": readable,
        }
        inventory.append(inv_entry)

        if not readable:
            continue

        if role == "case_metadata" and case_data is None:
            case_path_rel = rel
            try:
                raw_txt, _, _ = decode_text_bytes(p.read_bytes())
                parsed_case = json.loads(raw_txt)
                if isinstance(parsed_case, dict):
                    case_data = parsed_case
                else:
                    warnings.append(f"{rel} is valid JSON but not an object")
            except Exception as exc:
                warnings.append(f"Failed to parse {rel}: {exc}")
        elif role == "task_prompt" and task_md_rel is None:
            task_md_rel = rel
            task_md_text, _, _ = decode_text_bytes(p.read_bytes())
        elif role == "workorder" and workorder_data is None:
            workorder_rel = rel
            try:
                raw_txt, _, _ = decode_text_bytes(p.read_bytes())
                parsed_wo = json.loads(raw_txt)
                if isinstance(parsed_wo, dict):
                    workorder_data = parsed_wo
                else:
                    warnings.append(f"{rel} is valid JSON but not an object")
            except Exception as exc:
                warnings.append(f"Failed to parse {rel}: {exc}")
        elif role == "environment":
            env_tools.extend(parse_environment_tools(p))
        elif role == "corpus_candidate":
            corpus_files.append((rel, p))

    # Build path/name -> source_document_id map from workorder & case.json
    workorder_id_map: dict[str, str] = {}
    embedded_workorder_docs: list[dict[str, Any]] = []
    for ctrl_obj in (workorder_data, case_data):
        if not isinstance(ctrl_obj, dict):
            continue
        for list_k in ("documents", "papers", "corpus", "corpus_documents", "source_documents"):
            items = ctrl_obj.get(list_k)
            if isinstance(items, list):
                for item in items:
                    if isinstance(item, dict):
                        sid = (
                            item.get("source_document_id")
                            or item.get("document_id")
                            or item.get("doc_id")
                            or item.get("id")
                        )
                        fpath = item.get("path") or item.get("file") or item.get("filename") or item.get("rel_path")
                        if sid and fpath:
                            norm_fp = str(fpath).replace("\\", "/").lstrip("./")
                            workorder_id_map[norm_fp.lower()] = str(sid).strip()
                            workorder_id_map[Path(norm_fp).name.lower()] = str(sid).strip()
                        elif is_doc_like_dict(item):
                            embedded_workorder_docs.append(item)

    # Raw paper candidates before assigning P01..PNN
    raw_papers: list[dict[str, Any]] = []

    for rel, path in corpus_files:
        ext = path.suffix.lower()
        file_sha = sha256_file(path)

        if ext in PDF_EXTS:
            parsed, parse_status, method, pnotes = parse_pdf_document(path)
            raw_papers.append(
                {
                    "rel_path": rel,
                    "format": "pdf",
                    "file_sha256": file_sha,
                    "content_sha256": file_sha,
                    "parse_status": parse_status,
                    "parse_method": method,
                    "parse_notes": pnotes,
                    "parsed": parsed,
                    "stem": path.stem,
                }
            )
        elif ext in JSON_EXTS:
            raw_bytes = path.read_bytes()
            txt, _, dnotes = decode_text_bytes(raw_bytes)
            try:
                obj = json.loads(txt)
            except Exception as exc:
                raw_papers.append(
                    {
                        "rel_path": rel,
                        "format": "json",
                        "file_sha256": file_sha,
                        "content_sha256": file_sha,
                        "parse_status": "failed",
                        "parse_method": "json_stdlib",
                        "parse_notes": dnotes + [f"Invalid JSON: {exc}"],
                        "parsed": {"frontmatter": {}, "headings": [], "paragraphs": [], "page_count": None},
                        "stem": path.stem,
                    }
                )
                continue

            # Check whether this JSON bundles multiple corpus papers
            bundled: list[dict[str, Any]] | None = None
            if isinstance(obj, list) and obj and all(is_doc_like_dict(x) for x in obj):
                bundled = obj
            elif isinstance(obj, dict):
                for bk in ("documents", "papers", "corpus", "articles"):
                    if isinstance(obj.get(bk), list) and obj[bk] and all(is_doc_like_dict(x) for x in obj[bk]):
                        bundled = obj[bk]
                        break

            if bundled is not None:
                for bidx, doc_obj in enumerate(bundled, start=1):
                    parsed = extract_json_single_doc(doc_obj)
                    doc_hash = sha256_bytes(json.dumps(doc_obj, sort_keys=True, ensure_ascii=False).encode("utf-8"))
                    raw_papers.append(
                        {
                            "rel_path": f"{rel}#doc[{bidx}]",
                            "format": "json_bundled",
                            "file_sha256": file_sha,
                            "content_sha256": doc_hash,
                            "parse_status": "ok" if parsed["paragraphs"] else "partial",
                            "parse_method": "json_stdlib",
                            "parse_notes": list(dnotes),
                            "parsed": parsed,
                            "stem": f"{path.stem}_{bidx}",
                        }
                    )
            elif isinstance(obj, dict):
                parsed = extract_json_single_doc(obj)
                raw_papers.append(
                    {
                        "rel_path": rel,
                        "format": "json",
                        "file_sha256": file_sha,
                        "content_sha256": file_sha,
                        "parse_status": "ok" if parsed["paragraphs"] else "partial",
                        "parse_method": "json_stdlib",
                        "parse_notes": list(dnotes),
                        "parsed": parsed,
                        "stem": path.stem,
                    }
                )
            else:
                parsed = {
                    "frontmatter": {},
                    "headings": [],
                    "paragraphs": [
                        {
                            "paragraph_id": "derived:p0001",
                            "is_native_id": False,
                            "page": None,
                            "line_start": 1,
                            "line_end": None,
                            "section": "",
                            "text": json.dumps(obj, ensure_ascii=False, indent=2),
                        }
                    ],
                    "page_count": None,
                }
                raw_papers.append(
                    {
                        "rel_path": rel,
                        "format": "json",
                        "file_sha256": file_sha,
                        "content_sha256": file_sha,
                        "parse_status": "ok",
                        "parse_method": "json_stdlib",
                        "parse_notes": list(dnotes),
                        "parsed": parsed,
                        "stem": path.stem,
                    }
                )
        elif ext in XML_EXTS:
            parsed, method, pnotes = parse_xml_document(path.read_bytes())
            raw_papers.append(
                {
                    "rel_path": rel,
                    "format": "xml",
                    "file_sha256": file_sha,
                    "content_sha256": file_sha,
                    "parse_status": "ok" if parsed["paragraphs"] else "partial",
                    "parse_method": method,
                    "parse_notes": pnotes,
                    "parsed": parsed,
                    "stem": path.stem,
                }
            )
        elif ext in HTML_EXTS:
            parsed, method, pnotes = parse_html_document(path.read_bytes())
            raw_papers.append(
                {
                    "rel_path": rel,
                    "format": "html",
                    "file_sha256": file_sha,
                    "content_sha256": file_sha,
                    "parse_status": "ok" if parsed["paragraphs"] else "partial",
                    "parse_method": method,
                    "parse_notes": pnotes,
                    "parsed": parsed,
                    "stem": path.stem,
                }
            )
        elif ext in CSV_EXTS:
            delim = "\t" if ext == ".tsv" else ","
            parsed, method, pnotes = parse_csv_document(path.read_bytes(), delimiter=delim)
            raw_papers.append(
                {
                    "rel_path": rel,
                    "format": ext.lstrip("."),
                    "file_sha256": file_sha,
                    "content_sha256": file_sha,
                    "parse_status": "ok" if parsed["paragraphs"] else "partial",
                    "parse_method": method,
                    "parse_notes": pnotes,
                    "parsed": parsed,
                    "stem": path.stem,
                }
            )
        elif ext in TEXT_EXTS:
            txt, _, dnotes = decode_text_bytes(path.read_bytes())
            parsed = parse_markdown_or_text(txt)
            raw_papers.append(
                {
                    "rel_path": rel,
                    "format": ext.lstrip("."),
                    "file_sha256": file_sha,
                    "content_sha256": file_sha,
                    "parse_status": "ok" if parsed["paragraphs"] else "partial",
                    "parse_method": "text_stdlib",
                    "parse_notes": dnotes + ([] if parsed["paragraphs"] else ["Empty text document"]),
                    "parsed": parsed,
                    "stem": path.stem,
                }
            )

    # If no standalone corpus files existed, check embedded documents in workorder/case.json
    if not raw_papers and embedded_workorder_docs:
        for idx, doc_obj in enumerate(embedded_workorder_docs, start=1):
            parsed = extract_json_single_doc(doc_obj)
            doc_hash = sha256_bytes(json.dumps(doc_obj, sort_keys=True, ensure_ascii=False).encode("utf-8"))
            raw_papers.append(
                {
                    "rel_path": f"{workorder_rel or case_path_rel or 'embedded'}#doc[{idx}]",
                    "format": "json_embedded",
                    "file_sha256": doc_hash,
                    "content_sha256": doc_hash,
                    "parse_status": "ok" if parsed["paragraphs"] else "partial",
                    "parse_method": "json_embedded",
                    "parse_notes": [],
                    "parsed": parsed,
                    "stem": f"doc_{idx}",
                }
            )

    # Assign stable P01..PNN IDs & write extracted/*.txt
    papers_out: list[dict[str, Any]] = []
    for idx, rp in enumerate(raw_papers, start=1):
        paper_id = f"P{idx:02d}"
        parsed = rp["parsed"]
        fm = parsed.get("frontmatter", {}) or {}
        rel = rp["rel_path"]
        base_name = Path(rel.split("#", 1)[0]).name.lower()

        if rel.lower() in workorder_id_map:
            source_doc_id = workorder_id_map[rel.lower()]
            sid_origin = "workorder"
        elif base_name in workorder_id_map and "#" not in rel:
            source_doc_id = workorder_id_map[base_name]
            sid_origin = "workorder"
        elif fm.get("source_document_id"):
            source_doc_id = fm["source_document_id"]
            sid_origin = "document_metadata"
        elif fm.get("document_id"):
            source_doc_id = fm["document_id"]
            sid_origin = "document_metadata"
        else:
            source_doc_id = rp["stem"]
            sid_origin = "filename"

        paragraphs = parsed.get("paragraphs", []) or []
        native_count = sum(1 for p in paragraphs if p.get("is_native_id"))
        if not paragraphs:
            para_id_source = "none"
        elif native_count == len(paragraphs):
            para_id_source = "native"
        elif native_count > 0:
            para_id_source = "mixed"
        else:
            para_id_source = "derived"

        extracted_name = f"{paper_id}_{safe_slug(source_doc_id)}.txt"
        extracted_path = extracted_dir / extracted_name
        char_count, word_count = write_extracted_text(
            extracted_path,
            paper_id=paper_id,
            source_document_id=source_doc_id,
            rel_path=rel,
            parse_status=rp["parse_status"],
            paragraphs=paragraphs,
        )

        signals = extract_metadata_and_signals(parsed, fallback_stem=rp["stem"])
        valid_pids = [p["paragraph_id"] for p in paragraphs]

        papers_out.append(
            {
                "paper_id": paper_id,
                "source_document_id": source_doc_id,
                "source_document_id_origin": sid_origin,
                "rel_path": rel,
                "format": rp["format"],
                "file_sha256": rp["file_sha256"],
                "content_sha256": rp["content_sha256"],
                "parse_status": rp["parse_status"],
                "parse_method": rp["parse_method"],
                "parse_notes": rp["parse_notes"],
                "paragraph_id_source": para_id_source,
                "page_count": parsed.get("page_count"),
                "paragraph_count": len(paragraphs),
                "char_count": char_count,
                "word_count": word_count,
                "extracted_txt_path": str(extracted_path),
                "metadata": signals["metadata"],
                "section_headings": parsed.get("headings", [])[:80],
                "table_and_figure_captions": signals["table_and_figure_captions"],
                "quantitative_snippets": signals["quantitative_snippets"],
                "unit_inventory": signals["unit_inventory"],
                "metric_inventory": signals["metric_inventory"],
                "valid_paragraph_ids": valid_pids,
            }
        )

    duplicates = detect_duplicates(papers_out)

    # Compute overall parse_status honestly
    if not papers_out:
        overall_parse_status = "failed"
        warnings.append("No corpus papers discovered under input directory")
    else:
        statuses = [p["parse_status"] for p in papers_out]
        if all(s == "ok" for s in statuses):
            overall_parse_status = "ok"
        elif all(s == "failed" for s in statuses):
            overall_parse_status = "failed"
        else:
            overall_parse_status = "partial"

    case_id = None
    output_contract = None
    if isinstance(case_data, dict):
        if case_data.get("case_id") is not None:
            case_id = str(case_data["case_id"])
        output_contract = case_data.get("output_contract")
    if case_id is None and isinstance(workorder_data, dict) and workorder_data.get("case_id") is not None:
        case_id = str(workorder_data["case_id"])

    workorder_summary: dict[str, Any] = {"present": workorder_data is not None}
    if isinstance(workorder_data, dict):
        for wk in (
            "research_question",
            "question",
            "task",
            "requested_fields",
            "common_fields",
            "comparability_dimensions",
            "required_dimensions",
            "synthesis_type",
            "output_format",
            "exclusions",
            "budget_definition",
        ):
            if wk in workorder_data:
                workorder_summary[wk] = workorder_data[wk]
        workorder_summary["top_level_keys"] = sorted(workorder_data.keys())

    manifest: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "input_dir": str(input_dir),
        "work_dir": str(work_dir),
        "case_id": case_id,
        "case_json_path": case_path_rel,
        "task_md_path": task_md_rel,
        "task_md_excerpt": task_md_text[:1500] if task_md_text else None,
        "workorder_path": workorder_rel,
        "workorder_summary": workorder_summary,
        "output_contract": output_contract,
        "output_contract_summary": summarize_output_contract(output_contract),
        "environment_tools": sorted(set(env_tools)),
        "overall_parse_status": overall_parse_status,
        "paper_counts": {
            "total": len(papers_out),
            "ok": sum(1 for p in papers_out if p["parse_status"] == "ok"),
            "partial": sum(1 for p in papers_out if p["parse_status"] == "partial"),
            "failed": sum(1 for p in papers_out if p["parse_status"] == "failed"),
        },
        "inventory": inventory,
        "papers": papers_out,
        "duplicate_candidates": duplicates,
        "warnings": warnings,
    }

    manifest_path = work_dir / "corpus_manifest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Inventory and extract multi-paper research corpus into a structured manifest."
    )
    parser.add_argument("--input-dir", required=True, help="Path to mounted input directory (e.g., /input)")
    parser.add_argument("--work-dir", required=True, help="Path to runtime working directory (e.g., /app/work)")
    args = parser.parse_args()

    input_dir = Path(args.input_dir).resolve()
    work_dir = Path(args.work_dir).resolve()

    try:
        manifest = ingest_corpus(input_dir, work_dir)
    except Exception as exc:
        err_obj = {"ok": False, "error": str(exc)}
        print(json.dumps(err_obj, ensure_ascii=False, indent=2))
        return 1

    compact_summary = {
        "ok": True,
        "manifest_path": str(work_dir / "corpus_manifest.json"),
        "case_id": manifest["case_id"],
        "overall_parse_status": manifest["overall_parse_status"],
        "paper_counts": manifest["paper_counts"],
        "papers": [
            {
                "paper_id": p["paper_id"],
                "source_document_id": p["source_document_id"],
                "rel_path": p["rel_path"],
                "format": p["format"],
                "parse_status": p["parse_status"],
                "paragraph_id_source": p["paragraph_id_source"],
                "paragraph_count": p["paragraph_count"],
                "extracted_txt_path": p["extracted_txt_path"],
            }
            for p in manifest["papers"]
        ],
        "duplicate_candidates": manifest["duplicate_candidates"],
        "warnings": manifest["warnings"],
    }
    print(json.dumps(compact_summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
