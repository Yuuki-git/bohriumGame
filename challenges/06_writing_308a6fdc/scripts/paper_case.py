#!/usr/bin/env python3
"""Deterministic intake, material extraction, and locked ledger builder.

Standard library only (optional pymupdf/pypdf/pdftotext used read-only if installed).
This script never executes or imports content from /input and never follows symlinks.
Semantic judgment, manuscript drafting, and final status decisions remain the writing
agent's responsibility.
"""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import argparse
import csv
import hashlib
import importlib.util
import io
import json
import os
import re
import shutil
import subprocess
import tempfile
import xml.etree.ElementTree as ET
import zipfile
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

MAX_EXCERPT_CHARS = 20000
MAX_CSV_SAMPLE_ROWS = 25
MAX_LEDGER_NUMBERS = 2000
MAX_LEDGER_CITATIONS = 1000
MAX_XML_MEMBER_BYTES = 50 * 1024 * 1024

TEXT_EXTENSIONS = {
    ".md", ".markdown", ".txt", ".json", ".csv", ".tsv", ".bib", ".tex",
    ".yaml", ".yml", ".xml", ".html", ".htm", ".ini", ".cfg", ".log",
    ".py", ".r", ".sh", ".rst", ".org", ".ris", ".enw",
}
IMAGE_EXTENSIONS = {
    ".png", ".jpg", ".jpeg", ".gif", ".bmp", ".tif", ".tiff", ".webp", ".ico",
}

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
X_NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"

# Deterministic numerical & statistical patterns (anchored to exact file:location)
RE_CI = re.compile(
    r"(?:(?P<pct>\d{1,2}(?:\.\d+)?%)\s*)?(?:CI|置信区间)\s*[:：=]?\s*[\[\(]?\s*"
    r"(?P<lo>[+-]?\d[\d,]*(?:\.\d+)?)\s*(?:[-–—~～]|,\s*|，\s*|to\s+|至)\s*"
    r"(?P<hi>[+-]?\d[\d,]*(?:\.\d+)?)\s*[\]\)]?",
    re.IGNORECASE,
)
RE_MEAN_SD = re.compile(
    r"(?P<mean>[+-]?\d[\d,]*(?:\.\d+)?)\s*(?:±|\+/-)\s*(?P<sd>\d[\d,]*(?:\.\d+)?)"
    r"(?:\s*(?P<unit>%|mg/L|µg/mL|μg/mL|ug/mL|mg/mL|mg/kg|g/L|mol/L|mmol/L|µM|μM|mM|nM|pM|"
    r"kg|mg|µg|μg|ng|pg|km|cm|mm|µm|μm|nm|mL|µL|μL|L|ms|min|hrs?|h|s|days?|weeks?|months?|years?|"
    r"°C|℃|K|Hz|kHz|MHz|GHz|kPa|MPa|Pa|mmHg|mV|V|mA|W|kW|J|kJ|kcal|eV|rpm)(?![A-Za-z]))?"
)
RE_PVAL = re.compile(
    r"(?<![A-Za-z0-9_])[pP]\s*(?:<=|>=|<|>|=|≤|≥)\s*(?P<val>\d*\.?\d+(?:[eE][+-]?\d+)?)"
)
RE_SAMPLE_N = re.compile(
    r"(?<![A-Za-z0-9_])[nN]\s*=\s*(?P<val>\d[\d,]*)(?!\.\d)"
)
RE_STAT_METRIC = re.compile(
    r"(?<![A-Za-z0-9_])(?P<metric>AUROC|AUPRC|AUC|RMSE|MAE|MSE|R2|R\^2|R²|F1|OR|HR|RR|IRR|"
    r"SD|SE|SEM|IQR|SMD|ICC|chi2|χ2|χ²|r|t|F|z|Z)\s*(?:<=|>=|<|>|=|≤|≥)\s*"
    r"(?P<val>[+-]?\d[\d,]*(?:\.\d+)?(?:[eE][+-]?\d+)?)"
)
RE_PERCENT = re.compile(r"(?P<val>[+-]?\d[\d,]*(?:\.\d+)?)\s*%")
RE_QTY_UNIT = re.compile(
    r"(?P<val>[+-]?\d[\d,]*(?:\.\d+)?(?:[eE][+-]?\d+)?)\s*"
    r"(?P<unit>mg/L|µg/mL|μg/mL|ug/mL|mg/mL|mg/kg|g/L|mol/L|mmol/L|µM|μM|mM|nM|pM|"
    r"kg|mg|µg|μg|ng|pg|km|cm|mm|µm|μm|nm|mL|µL|μL|L|ms|min|hrs?|h|s|days?|weeks?|months?|years?|"
    r"°C|℃|K|Hz|kHz|MHz|GHz|kPa|MPa|Pa|mmHg|mV|V|mA|W|kW|J|kJ|kcal|eV|rpm|fold|"
    r"倍|天|周|月|年|小时|分钟|秒|例|名|人|组|次)(?![A-Za-z])"
)
RE_BARE_NUMBER = re.compile(r"(?<![A-Za-z0-9_./\-])(?P<val>[+-]?\d[\d,]*(?:\.\d+)?(?:[eE][+-]?\d+)?)(?![A-Za-z0-9_./])")
RE_CELL_NUMBER = re.compile(r"^\s*([+-]?\d[\d,]*(?:\.\d+)?(?:[eE][+-]?\d+)?)\s*(%?)\s*$")

# Citation patterns
RE_DOI = re.compile(r"\b(10\.\d{4,9}/[^\s\"'<>\]\)\}]+)", re.IGNORECASE)
RE_ARXIV = re.compile(r"\b(arXiv:\d{4}\.\d{4,5}(?:v\d+)?)\b", re.IGNORECASE)
RE_PMID = re.compile(r"\b(PMID\s*[:：]?\s*\d{6,9})\b", re.IGNORECASE)
RE_NUMERIC_CITE = re.compile(
    r"(?<!\!)\[(\d+(?:\s*[-–—]\s*\d+)?(?:\s*[,;，]\s*\d+(?:\s*[-–—]\s*\d+)?)*)\](?!\()"
)
RE_AUTHOR_YEAR_EN = re.compile(
    r"\(([A-Z][A-Za-z'\-]+(?:\s+(?:et\s+al\.|(?:&|and)\s+[A-Z][A-Za-z'\-]+))?,\s*(?:19|20)\d{2}[a-z]?"
    r"(?:;\s*[A-Z][A-Za-z'\-]+(?:\s+(?:et\s+al\.|(?:&|and)\s+[A-Z][A-Za-z'\-]+))?,\s*(?:19|20)\d{2}[a-z]?)*)\)"
)
RE_AUTHOR_YEAR_ZH = re.compile(
    r"[（\(]([\u4e00-\u9fff]{2,4}(?:等)?[,，]\s*(?:19|20)\d{2}[a-z]?)[）\)]"
)
RE_FIG_TABLE = re.compile(
    r"(?:\b(?P<en_kind>Figures?|Figs?\.|Tables?)\s*(?P<en_id>S?\d+[A-Za-z]?)\b|"
    r"(?P<zh_kind>图|表)\s*(?P<zh_id>S?\d+[A-Za-z]?))"
)

SECTION_KEYWORDS: list[tuple[str, list[str]]] = [
    ("title", ["title", "标题", "题目"]),
    ("abstract", ["abstract", "摘要"]),
    ("keywords", ["keywords", "key words", "关键词"]),
    ("introduction", ["introduction", "background", "引言", "前言", "背景"]),
    ("methods", ["methods", "materials and methods", "methodology", "实验方法", "材料与方法", "方法"]),
    ("results", ["results", "findings", "实验结果", "结果"]),
    ("discussion", ["discussion", "讨论"]),
    ("conclusion", ["conclusion", "conclusions", "结论", "总结"]),
    ("references", ["references", "bibliography", "参考文献"]),
    ("declarations", [
        "data availability", "ethics", "competing interests", "conflict of interest",
        "funding", "author contributions", "acknowledgments", "acknowledgements",
        "数据可用性", "数据可得性", "伦理", "利益冲突", "资助", "基金", "作者贡献", "致谢", "声明",
    ]),
]


class IntakeError(Exception):
    """Raised when the actual case/task cannot be safely read."""


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise IntakeError(f"Duplicate JSON key: {key}")
        result[key] = value
    return result


def _reject_constant(value: str) -> None:
    raise IntakeError(f"Non-standard JSON constant: {value}")


def _json_load(path: Path) -> Any:
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        raise IntakeError(f"Cannot read UTF-8 JSON at {path.name}: {exc}") from exc
    try:
        return json.loads(
            text,
            object_pairs_hook=_unique_object,
            parse_constant=_reject_constant,
        )
    except (json.JSONDecodeError, IntakeError) as exc:
        raise IntakeError(f"Invalid case JSON: {exc}") from exc


def _require_child_file(path: Path, root: Path, label: str) -> Path:
    try:
        candidate = path if path.is_absolute() else root / path
        candidate = Path(os.path.abspath(candidate))
        relative = candidate.relative_to(root)
        cursor = root
        for part in relative.parts:
            cursor = cursor / part
            if cursor.is_symlink():
                raise IntakeError(f"{label} path must not traverse a symlink")
        resolved = candidate.resolve(strict=True)
        resolved.relative_to(root)
    except IntakeError:
        raise
    except (OSError, ValueError) as exc:
        raise IntakeError(f"{label} must be an existing file inside the input root") from exc
    if not resolved.is_file():
        raise IntakeError(f"{label} must be a regular file")
    return resolved


def _atomic_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.is_symlink():
        raise IntakeError(f"Refusing to overwrite symlink: {path.name}")
    tmp_name = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", newline="\n", dir=path.parent,
            prefix=f".{path.name}.", suffix=".tmp", delete=False,
        ) as handle:
            tmp_name = handle.name
            json.dump(data, handle, ensure_ascii=False, indent=2, allow_nan=False)
            handle.write("\n")
        os.replace(tmp_name, path)
    except (OSError, TypeError, ValueError) as exc:
        if tmp_name:
            try:
                Path(tmp_name).unlink(missing_ok=True)
            except OSError:
                pass
        raise IntakeError(f"Cannot write {path.name}: {exc}") from exc


def _normalize_num(raw: str) -> str | None:
    cleaned = raw.strip().replace(",", "")
    if not cleaned:
        return None
    try:
        dec = Decimal(cleaned)
    except InvalidOperation:
        return None
    if not dec.is_finite():
        return None
    norm = format(dec.normalize(), "f") if abs(dec) < Decimal("1e12") and (dec == 0 or abs(dec) >= Decimal("1e-6")) else str(dec.normalize())
    if "." in norm:
        norm = norm.rstrip("0").rstrip(".")
    if norm == "-0":
        norm = "0"
    return norm


def _snippet(text: str, start: int, end: int, radius: int = 45) -> str:
    lo = max(0, start - radius)
    hi = min(len(text), end + radius)
    frag = re.sub(r"\s+", " ", text[lo:hi]).strip()
    return frag[:140]


def _expand_numeric_cite(inner: str) -> list[int]:
    out: list[int] = []
    for part in re.split(r"[,;，]", inner):
        part = part.strip()
        if not part:
            continue
        rng = re.split(r"[-–—]", part)
        if len(rng) == 2 and rng[0].strip().isdigit() and rng[1].strip().isdigit():
            a, b = int(rng[0].strip()), int(rng[1].strip())
            if 0 < a <= b and (b - a) <= 50:
                out.extend(range(a, b + 1))
        elif part.isdigit():
            out.append(int(part))
    return sorted(set(out))


def _strip_doi_tail(raw_doi: str) -> str:
    return raw_doi.rstrip(".,;:)]}>\"'").lower()


def _detect_pdf_parser() -> str:
    for mod_name, label in (
        ("pymupdf", "pymupdf"),
        ("fitz", "pymupdf"),
        ("pypdf", "pypdf"),
        ("PyPDF2", "PyPDF2"),
    ):
        try:
            if importlib.util.find_spec(mod_name) is not None:
                return label
        except Exception:
            continue
    if shutil.which("pdftotext"):
        return "pdftotext"
    return "none"


def _parse_pdf(path: Path) -> tuple[str, str, str, list[tuple[str, str]], dict[str, Any]]:
    """Return (parse_method, parse_status, parse_note, anchored_lines, meta)."""
    fitz_mod = None
    try:
        import pymupdf as fitz_mod  # type: ignore
    except ImportError:
        try:
            import fitz as fitz_mod  # type: ignore
        except ImportError:
            fitz_mod = None
    if fitz_mod is not None:
        try:
            doc = fitz_mod.open(str(path))
            try:
                page_count = len(doc)
                lines: list[tuple[str, str]] = []
                pages_preview: list[dict[str, Any]] = []
                total_chars = 0
                for p_idx in range(page_count):
                    text = doc[p_idx].get_text("text") or ""
                    total_chars += len(text.strip())
                    pages_preview.append({"page": p_idx + 1, "char_count": len(text.strip())})
                    for l_idx, line in enumerate(text.splitlines(), 1):
                        if line.strip():
                            lines.append((f"p{p_idx + 1}:L{l_idx}", line))
                if total_chars == 0:
                    return (
                        "pymupdf",
                        "empty_text_or_scanned",
                        "PDF yielded no selectable text via pymupdf; likely scanned/image-only and requires OCR or visual inspection.",
                        [],
                        {"page_count": page_count, "pages": pages_preview},
                    )
                return (
                    "pymupdf",
                    "parsed",
                    "",
                    lines,
                    {"page_count": page_count, "char_count": total_chars, "pages": pages_preview[:50]},
                )
            finally:
                doc.close()
        except Exception as exc:
            return ("pymupdf", "error", f"pymupdf failed: {exc}", [], {})

    for mod_name in ("pypdf", "PyPDF2"):
        try:
            mod = __import__(mod_name)
            reader = mod.PdfReader(str(path))
            page_count = len(reader.pages)
            lines = []
            pages_preview = []
            total_chars = 0
            for p_idx, page in enumerate(reader.pages):
                text = page.extract_text() or ""
                total_chars += len(text.strip())
                pages_preview.append({"page": p_idx + 1, "char_count": len(text.strip())})
                for l_idx, line in enumerate(text.splitlines(), 1):
                    if line.strip():
                        lines.append((f"p{p_idx + 1}:L{l_idx}", line))
            if total_chars == 0:
                return (
                    mod_name,
                    "empty_text_or_scanned",
                    f"PDF yielded no selectable text via {mod_name}; likely scanned/image-only and requires OCR or visual inspection.",
                    [],
                    {"page_count": page_count, "pages": pages_preview},
                )
            return (
                mod_name,
                "parsed",
                "",
                lines,
                {"page_count": page_count, "char_count": total_chars, "pages": pages_preview[:50]},
            )
        except ImportError:
            continue
        except Exception as exc:
            return (mod_name, "error", f"{mod_name} failed: {exc}", [], {})

    pdftotext_bin = shutil.which("pdftotext")
    if pdftotext_bin:
        try:
            proc = subprocess.run(
                [pdftotext_bin, str(path), "-"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=30,
            )
            if proc.returncode != 0:
                return ("pdftotext", "error", f"pdftotext exited {proc.returncode}: {proc.stderr.strip()[:200]}", [], {})
            raw_pages = proc.stdout.split("\f")
            if raw_pages and not raw_pages[-1].strip():
                raw_pages = raw_pages[:-1]
            lines = []
            total_chars = 0
            pages_preview = []
            for p_idx, ptxt in enumerate(raw_pages, 1):
                total_chars += len(ptxt.strip())
                pages_preview.append({"page": p_idx, "char_count": len(ptxt.strip())})
                for l_idx, line in enumerate(ptxt.splitlines(), 1):
                    if line.strip():
                        lines.append((f"p{p_idx}:L{l_idx}", line))
            if total_chars == 0:
                return (
                    "pdftotext",
                    "empty_text_or_scanned",
                    "PDF yielded no selectable text via pdftotext; likely scanned/image-only and requires OCR or visual inspection.",
                    [],
                    {"page_count": len(raw_pages), "pages": pages_preview},
                )
            return (
                "pdftotext",
                "parsed",
                "",
                lines,
                {"page_count": len(raw_pages), "char_count": total_chars, "pages": pages_preview[:50]},
            )
        except Exception as exc:
            return ("pdftotext", "error", f"pdftotext failed: {exc}", [], {})

    return (
        "none",
        "unparsed_no_parser",
        "No PDF parser (pymupdf, pypdf, PyPDF2, or pdftotext) is available in this runtime; inspect using declared PDF/OCR tools.",
        [],
        {},
    )


def _xml_local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1] if "}" in tag else tag


def _docx_paragraph_text(p_elem: ET.Element) -> tuple[str, str]:
    style = ""
    parts: list[str] = []
    for elem in p_elem.iter():
        lname = _xml_local(elem.tag)
        if lname == "pStyle":
            for k, v in elem.attrib.items():
                if _xml_local(k) == "val":
                    style = v
        elif lname == "t" and elem.text:
            parts.append(elem.text)
        elif lname == "tab":
            parts.append("\t")
        elif lname in {"br", "cr"}:
            parts.append("\n")
    return "".join(parts).strip(), style


def _parse_docx(path: Path) -> tuple[str, str, str, list[tuple[str, str]], dict[str, Any]]:
    try:
        with zipfile.ZipFile(path, "r") as zf:
            names = set(zf.namelist())
            if "word/document.xml" not in names:
                return ("stdlib_docx_xml", "error", "DOCX archive missing word/document.xml", [], {})
            info = zf.getinfo("word/document.xml")
            if info.file_size > MAX_XML_MEMBER_BYTES:
                return ("stdlib_docx_xml", "error", f"word/document.xml exceeds {MAX_XML_MEMBER_BYTES} byte safety cap", [], {})
            doc_xml = zf.read("word/document.xml")
            root = ET.fromstring(doc_xml)

            body = None
            for child in root:
                if _xml_local(child.tag) == "body":
                    body = child
                    break
            if body is None:
                return ("stdlib_docx_xml", "error", "word/document.xml missing w:body", [], {})

            paragraphs: list[dict[str, Any]] = []
            tables: list[dict[str, Any]] = []
            anchored_lines: list[tuple[str, str]] = []
            p_idx = 0
            t_idx = 0

            for child in body:
                lname = _xml_local(child.tag)
                if lname == "p":
                    text, style = _docx_paragraph_text(child)
                    if text:
                        p_idx += 1
                        paragraphs.append({"index": p_idx, "style": style, "text": text})
                        anchored_lines.append((f"p{p_idx}", text))
                elif lname == "tbl":
                    t_idx += 1
                    rows: list[list[str]] = []
                    for tr in child:
                        if _xml_local(tr.tag) != "tr":
                            continue
                        row_cells: list[str] = []
                        for tc in tr:
                            if _xml_local(tc.tag) != "tc":
                                continue
                            cell_ps = []
                            for cp in tc:
                                if _xml_local(cp.tag) == "p":
                                    ptxt, _ = _docx_paragraph_text(cp)
                                    if ptxt:
                                        cell_ps.append(ptxt)
                            row_cells.append(" / ".join(cell_ps))
                        if row_cells:
                            rows.append(row_cells)
                    max_cols = max((len(r) for r in rows), default=0)
                    tables.append({
                        "table_index": t_idx,
                        "row_count": len(rows),
                        "col_count": max_cols,
                        "rows": rows[:MAX_CSV_SAMPLE_ROWS],
                        "all_rows_included": len(rows) <= MAX_CSV_SAMPLE_ROWS,
                    })
                    for r_i, r_cells in enumerate(rows, 1):
                        for c_i, c_val in enumerate(r_cells, 1):
                            if c_val.strip():
                                anchored_lines.append((f"table{t_idx}:r{r_i}c{c_i}", c_val))

            # Optional footnotes/endnotes
            extra_notes = 0
            for note_member, prefix in (("word/footnotes.xml", "fn"), ("word/endnotes.xml", "en")):
                if note_member in names and zf.getinfo(note_member).file_size <= MAX_XML_MEMBER_BYTES:
                    try:
                        nroot = ET.fromstring(zf.read(note_member))
                        n_i = 0
                        for elem in nroot.iter():
                            if _xml_local(elem.tag) == "p":
                                ptxt, _ = _docx_paragraph_text(elem)
                                if ptxt:
                                    n_i += 1
                                    extra_notes += 1
                                    anchored_lines.append((f"{prefix}{n_i}", ptxt))
                    except ET.ParseError:
                        pass

            full_text = "\n".join(text for _, text in anchored_lines)
            truncated = len(full_text) > MAX_EXCERPT_CHARS
            meta = {
                "paragraph_count": len(paragraphs),
                "table_count": len(tables),
                "note_paragraph_count": extra_notes,
                "headings": [p for p in paragraphs if "heading" in p["style"].lower() or "title" in p["style"].lower()][:50],
                "tables": tables[:20],
                "excerpt": full_text[:MAX_EXCERPT_CHARS],
                "excerpt_truncated": truncated,
            }
            return ("stdlib_docx_xml", "parsed", "", anchored_lines, meta)
    except (zipfile.BadZipFile, ET.ParseError, OSError, KeyError) as exc:
        return ("stdlib_docx_xml", "error", f"Failed to parse DOCX XML: {exc}", [], {})


def _parse_xlsx(path: Path) -> tuple[str, str, str, list[tuple[str, str]], dict[str, Any]]:
    try:
        with zipfile.ZipFile(path, "r") as zf:
            names = set(zf.namelist())
            shared_strings: list[str] = []
            if "xl/sharedStrings.xml" in names and zf.getinfo("xl/sharedStrings.xml").file_size <= MAX_XML_MEMBER_BYTES:
                sroot = ET.fromstring(zf.read("xl/sharedStrings.xml"))
                for si in sroot:
                    if _xml_local(si.tag) == "si":
                        chunks = [e.text for e in si.iter() if _xml_local(e.tag) == "t" and e.text]
                        shared_strings.append("".join(chunks))

            sheet_names: list[str] = []
            if "xl/workbook.xml" in names and zf.getinfo("xl/workbook.xml").file_size <= MAX_XML_MEMBER_BYTES:
                wb = ET.fromstring(zf.read("xl/workbook.xml"))
                for elem in wb.iter():
                    if _xml_local(elem.tag) == "sheet" and "name" in elem.attrib:
                        sheet_names.append(elem.attrib["name"])

            sheet_files = sorted(n for n in names if re.match(r"^xl/worksheets/sheet\d+\.xml$", n))
            if not sheet_files:
                return ("stdlib_xlsx_xml", "error", "XLSX archive has no worksheet XML files", [], {})

            sheets_meta: list[dict[str, Any]] = []
            anchored_lines: list[tuple[str, str]] = []
            for idx, sfile in enumerate(sheet_files):
                if zf.getinfo(sfile).file_size > MAX_XML_MEMBER_BYTES:
                    sheets_meta.append({"sheet": sheet_names[idx] if idx < len(sheet_names) else f"sheet{idx + 1}", "status": "skipped_oversize"})
                    continue
                sname = sheet_names[idx] if idx < len(sheet_names) else f"sheet{idx + 1}"
                sroot = ET.fromstring(zf.read(sfile))
                rows: list[list[str]] = []
                for elem in sroot.iter():
                    if _xml_local(elem.tag) != "row":
                        continue
                    row_vals: list[str] = []
                    for c_elem in elem:
                        if _xml_local(c_elem.tag) != "c":
                            continue
                        ref = c_elem.attrib.get("r", "")
                        ctype = c_elem.attrib.get("t", "")
                        val = ""
                        if ctype == "inlineStr":
                            val = "".join(e.text for e in c_elem.iter() if _xml_local(e.tag) == "t" and e.text)
                        else:
                            for sub in c_elem:
                                if _xml_local(sub.tag) == "v" and sub.text is not None:
                                    if ctype == "s" and sub.text.isdigit():
                                        si_idx = int(sub.text)
                                        val = shared_strings[si_idx] if 0 <= si_idx < len(shared_strings) else sub.text
                                    else:
                                        val = sub.text
                                    break
                        val = val.strip()
                        row_vals.append(val)
                        if val:
                            anchored_lines.append((f"{sname}!{ref or len(row_vals)}", val))
                    if any(row_vals):
                        rows.append(row_vals)
                headers = rows[0] if rows else []
                sheets_meta.append({
                    "sheet": sname,
                    "row_count": max(0, len(rows) - 1),
                    "col_count": max((len(r) for r in rows), default=0),
                    "headers": headers,
                    "sample_rows": rows[1:MAX_CSV_SAMPLE_ROWS + 1],
                    "all_rows_included": len(rows) - 1 <= MAX_CSV_SAMPLE_ROWS,
                })
            return ("stdlib_xlsx_xml", "parsed", "", anchored_lines, {"sheet_count": len(sheets_meta), "sheets": sheets_meta})
    except (zipfile.BadZipFile, ET.ParseError, OSError, KeyError) as exc:
        return ("stdlib_xlsx_xml", "error", f"Failed to parse XLSX XML: {exc}", [], {})


def _parse_csv_tsv(text: str, delimiter: str) -> tuple[list[tuple[str, str]], dict[str, Any]]:
    cleaned = text.lstrip("\ufeff")
    reader = csv.reader(io.StringIO(cleaned), delimiter=delimiter)
    all_rows = [row for row in reader if any(cell.strip() for cell in row)]
    if not all_rows:
        return [], {"row_count": 0, "col_count": 0, "headers": [], "sample_rows": [], "numeric_column_stats": {}}

    headers = [h.strip() for h in all_rows[0]]
    data_rows = all_rows[1:]
    col_count = max(len(headers), max((len(r) for r in data_rows), default=0))
    col_nums: dict[str, list[Decimal]] = {}
    anchored: list[tuple[str, str]] = []

    for r_i, row in enumerate(data_rows, start=2):
        for c_i, cell in enumerate(row):
            cell_s = cell.strip()
            if not cell_s:
                continue
            col_label = headers[c_i] if c_i < len(headers) and headers[c_i] else f"col{c_i + 1}"
            anchored.append((f"row{r_i}:{col_label}", cell_s))
            m = RE_CELL_NUMBER.match(cell_s)
            if m:
                try:
                    val = Decimal(m.group(1).replace(",", ""))
                    if val.is_finite():
                        col_nums.setdefault(col_label, []).append(val)
                except InvalidOperation:
                    pass

    stats: dict[str, dict[str, Any]] = {}
    for col, vals in col_nums.items():
        if vals:
            stats[col] = {
                "count": len(vals),
                "min": str(min(vals)),
                "max": str(max(vals)),
            }

    sample = [
        {"row": idx, "cells": row}
        for idx, row in enumerate(data_rows[:MAX_CSV_SAMPLE_ROWS], start=2)
    ]
    meta = {
        "row_count": len(data_rows),
        "col_count": col_count,
        "headers": headers,
        "numeric_column_stats": stats,
        "sample_rows": sample,
        "all_rows_included": len(data_rows) <= MAX_CSV_SAMPLE_ROWS,
    }
    return anchored, meta


def _parse_markdown(text: str) -> tuple[list[tuple[str, str]], dict[str, Any]]:
    lines = text.splitlines()
    headings: list[dict[str, Any]] = []
    anchored: list[tuple[str, str]] = []
    table_blocks = 0
    in_table = False
    for idx, line in enumerate(lines, 1):
        stripped = line.strip()
        if stripped:
            anchored.append((f"L{idx}", line))
        hm = re.match(r"^(#{1,6})\s+(.+?)\s*#*$", stripped)
        if hm:
            headings.append({"line": idx, "level": len(hm.group(1)), "text": hm.group(2).strip()})
        if stripped.startswith("|") and stripped.endswith("|") and stripped.count("|") >= 2:
            if not in_table:
                table_blocks += 1
                in_table = True
        else:
            in_table = False
    meta = {
        "line_count": len(lines),
        "char_count": len(text),
        "headings": headings[:100],
        "tables_detected": table_blocks,
        "excerpt": text[:MAX_EXCERPT_CHARS],
        "excerpt_truncated": len(text) > MAX_EXCERPT_CHARS,
    }
    return anchored, meta


def _flatten_json_values(obj: Any, prefix: str = "") -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            sub = f"{prefix}.{k}" if prefix else str(k)
            out.extend(_flatten_json_values(v, sub))
    elif isinstance(obj, list):
        for idx, v in enumerate(obj):
            sub = f"{prefix}[{idx}]"
            out.extend(_flatten_json_values(v, sub))
    elif obj is not None:
        out.append((prefix or "$", str(obj)))
    return out


def _parse_json_material(text: str) -> tuple[list[tuple[str, str]], dict[str, Any], str]:
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError as exc:
        anchored = [(f"L{i}", ln) for i, ln in enumerate(text.splitlines(), 1) if ln.strip()]
        return anchored, {"json_error": str(exc), "excerpt": text[:MAX_EXCERPT_CHARS]}, "error"
    flattened = _flatten_json_values(parsed)
    meta: dict[str, Any] = {
        "top_level_type": type(parsed).__name__,
        "key_paths_sample": [loc for loc, _ in flattened[:80]],
        "excerpt": text[:MAX_EXCERPT_CHARS],
        "excerpt_truncated": len(text) > MAX_EXCERPT_CHARS,
    }
    if isinstance(parsed, dict):
        meta["top_level_keys"] = list(parsed.keys())
    elif isinstance(parsed, list):
        meta["item_count"] = len(parsed)
    return flattened, meta, "parsed"


def _parse_bibtex(text: str) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    for m in re.finditer(r"@(\w+)\s*\{\s*([^,\s]+)\s*,", text):
        etype, key = m.group(1).lower(), m.group(2).strip()
        if etype in {"comment", "preamble", "string"}:
            continue
        start = m.end()
        # Scan bounded chunk until next '@' entry
        nxt = text.find("\n@", start)
        block = text[start:nxt] if nxt != -1 else text[start:]
        entry: dict[str, Any] = {"type": etype, "key": key}
        for field in ("title", "author", "year", "journal", "booktitle", "doi", "volume", "pages"):
            fm = re.search(rf"\b{field}\s*=\s*(?:\{{([^}}]+)\}}|\"([^\"]+)\"|(\d+))", block, re.IGNORECASE)
            if fm:
                val = next(g for g in fm.groups() if g is not None).strip()
                entry[field] = re.sub(r"\s+", " ", val)
        entries.append(entry)
    return entries


def _analyze_contract(case_data: dict[str, Any]) -> dict[str, Any]:
    if "output_contract" not in case_data:
        return {"present": False, "kind": "missing", "required_keys": [], "template_descriptions": {}, "declared_deliverables": []}
    contract = case_data["output_contract"]
    summary: dict[str, Any] = {
        "present": True,
        "kind": "scalar",
        "required_keys": [],
        "optional_keys": [],
        "property_types": {},
        "template_descriptions": {},
        "declared_deliverables": [],
        "status_enum": None,
        "literal_tokens": [],
    }
    if isinstance(contract, dict):
        # Collect literal strings inside opaque/nested metadata so auditor never flags them
        for loc, val in _flatten_json_values(contract):
            if len(val) <= 64 and not re.search(r"[\u4e00-\u9fff]", val):
                summary["literal_tokens"].append(val)
        if isinstance(contract.get("properties"), dict):
            summary["kind"] = "json_schema"
            props = contract["properties"]
            req = contract.get("required")
            if isinstance(req, list):
                summary["required_keys"] = [str(k) for k in req]
                summary["optional_keys"] = [k for k in props.keys() if k not in summary["required_keys"]]
            else:
                summary["required_keys"] = list(props.keys())
            for k, spec in props.items():
                if isinstance(spec, dict):
                    if "type" in spec:
                        summary["property_types"][k] = spec["type"]
                    if isinstance(spec.get("description"), str) and spec["description"].strip():
                        summary["template_descriptions"][k] = spec["description"].strip()
        elif isinstance(contract.get("files"), list) or isinstance(contract.get("deliverables"), list):
            summary["kind"] = "deliverables_spec"
            raw_list = contract.get("files") if isinstance(contract.get("files"), list) else contract.get("deliverables")
            for item in raw_list:
                if isinstance(item, dict) and "path" in item:
                    summary["declared_deliverables"].append({
                        "path": str(item["path"]),
                        "type": str(item.get("type", "")),
                        "required": bool(item.get("required", True)),
                    })
                elif isinstance(item, str):
                    summary["declared_deliverables"].append({"path": item, "type": "", "required": True})
            if isinstance(contract.get("status_enum"), list):
                summary["status_enum"] = [str(s) for s in contract["status_enum"]]
            if isinstance(contract.get("required_fields"), list):
                summary["required_keys"] = [str(k) for k in contract["required_fields"]]
        else:
            summary["kind"] = "field_description_map"
            summary["required_keys"] = list(contract.keys())
            for k, v in contract.items():
                if isinstance(v, str) and v.strip():
                    summary["template_descriptions"][k] = v.strip()
            if isinstance(contract.get("status_enum"), list):
                summary["status_enum"] = [str(s) for s in contract["status_enum"]]
    elif isinstance(contract, list):
        summary["kind"] = "list_contract"
        for item in contract:
            if isinstance(item, str):
                summary["required_keys"].append(item)
            elif isinstance(item, dict):
                if "path" in item:
                    summary["declared_deliverables"].append({
                        "path": str(item["path"]),
                        "type": str(item.get("type", "")),
                        "required": bool(item.get("required", True)),
                    })
                for key_field in ("field", "name", "key"):
                    if key_field in item:
                        if item.get("required", True):
                            summary["required_keys"].append(str(item[key_field]))
                        else:
                            summary["optional_keys"].append(str(item[key_field]))
                        if isinstance(item.get("description"), str):
                            summary["template_descriptions"][str(item[key_field])] = item["description"].strip()
                        break
    summary["literal_tokens"] = sorted(set(summary["literal_tokens"]))[:200]
    return summary


def _analyze_task(task_text: str) -> dict[str, Any]:
    lines = task_text.splitlines()
    cjk_count = len(re.findall(r"[\u4e00-\u9fff]", task_text))
    latin_words = len(re.findall(r"\b[A-Za-z]{2,}\b", task_text))
    if cjk_count > 20 and latin_words > 20:
        lang = "bilingual"
    elif cjk_count >= latin_words and cjk_count > 0:
        lang = "zh"
    elif latin_words > 0:
        lang = "en"
    else:
        lang = "unknown"

    headings: list[dict[str, Any]] = []
    requested_sections: dict[str, list[dict[str, Any]]] = {}
    length_constraints: list[dict[str, Any]] = []
    citation_style_hints: list[dict[str, Any]] = []
    deliverable_mentions: set[str] = set()

    for idx, line in enumerate(lines, 1):
        stripped = line.strip()
        if not stripped:
            continue
        hm = re.match(r"^(#{1,6})\s+(.+?)\s*#*$", stripped)
        if hm:
            headings.append({"line": idx, "level": len(hm.group(1)), "text": hm.group(2).strip()})
        low = stripped.lower()
        for sec_id, kws in SECTION_KEYWORDS:
            for kw in kws:
                if (re.search(rf"\b{re.escape(kw)}\b", low) if kw.isascii() else kw in stripped):
                    requested_sections.setdefault(sec_id, []).append({"line": idx, "matched": kw, "context": stripped[:140]})
                    break
        if re.search(r"(\d[\d,]*\s*(?:words?|chars?|characters?|pages?|字|词|页))", stripped, re.IGNORECASE):
            length_constraints.append({"line": idx, "context": stripped[:140]})
        if re.search(r"\b(APA|MLA|IEEE|Nature|Vancouver|Chicago|Harvard|GB/T\s*7714|numbered|author-year)\b|引用格式|参考文献格式", stripped, re.IGNORECASE):
            citation_style_hints.append({"line": idx, "context": stripped[:140]})
        for fm in re.finditer(r"\b([A-Za-z0-9_\-]+\.(?:md|docx|pdf|tex|json|txt|csv))\b", stripped):
            deliverable_mentions.add(fm.group(1))

    return {
        "language_hint": lang,
        "char_count": len(task_text),
        "line_count": len(lines),
        "headings": headings[:50],
        "requested_sections": sorted(requested_sections.keys()),
        "requested_section_evidence": requested_sections,
        "length_constraints": length_constraints[:20],
        "citation_style_hints": citation_style_hints[:20],
        "deliverable_mentions": sorted(deliverable_mentions),
    }


def _extract_ledger_from_lines(
    rel_path: str,
    source_role: str,
    anchored_lines: list[tuple[str, str]],
    numbers_out: list[dict[str, Any]],
    all_num_values: set[str],
    citations_out: list[dict[str, Any]],
    fig_tables_out: list[dict[str, Any]],
    literal_tokens: set[str],
) -> None:
    for loc_suffix, line in anchored_lines:
        if not line or not line.strip():
            continue
        location = f"{rel_path}:{loc_suffix}"
        # Preserve scientific literal tokens like <LOD, <LOQ, <0.01, N/A
        for lt in re.findall(r"(?:<(?:LOD|LOQ|LLOD|LLOQ|MDL|\d+(?:\.\d+)?)|\bN/A\b|\bNA\b)", line, re.IGNORECASE):
            literal_tokens.add(lt)

        # Table/CSV single numeric cell fast path
        cell_m = RE_CELL_NUMBER.match(line)
        if cell_m and (":row" in location or ":r" in location or "!" in location):
            norm = _normalize_num(cell_m.group(1))
            if norm is not None:
                all_num_values.add(norm)
                if len(numbers_out) < MAX_LEDGER_NUMBERS:
                    numbers_out.append({
                        "id": f"NUM-{len(numbers_out) + 1:04d}",
                        "raw": line.strip(),
                        "normalized_numbers": [norm],
                        "kind": "percent" if cell_m.group(2) == "%" else "table_cell_number",
                        "unit": cell_m.group(2) or "",
                        "location": location,
                        "context": line.strip()[:140],
                        "source_role": source_role,
                    })
            continue

        covered_spans: list[tuple[int, int]] = []

        def _overlaps(s: int, e: int) -> bool:
            return any(not (e <= cs or s >= ce) for cs, ce in covered_spans)

        def _add_num(kind: str, raw: str, vals: list[str], unit: str, s: int, e: int) -> None:
            norms = [n for n in (_normalize_num(v) for v in vals) if n is not None]
            if not norms:
                return
            for n in norms:
                all_num_values.add(n)
            covered_spans.append((s, e))
            if len(numbers_out) < MAX_LEDGER_NUMBERS:
                numbers_out.append({
                    "id": f"NUM-{len(numbers_out) + 1:04d}",
                    "raw": raw.strip(),
                    "normalized_numbers": norms,
                    "kind": kind,
                    "unit": unit,
                    "location": location,
                    "context": _snippet(line, s, e),
                    "source_role": source_role,
                })

        for m in RE_CI.finditer(line):
            if not _overlaps(m.start(), m.end()):
                vals = [m.group("lo"), m.group("hi")]
                if m.group("pct"):
                    pct_n = _normalize_num(m.group("pct").rstrip("%"))
                    if pct_n:
                        all_num_values.add(pct_n)
                _add_num("ci", m.group(0), vals, "", m.start(), m.end())

        for m in RE_MEAN_SD.finditer(line):
            if not _overlaps(m.start(), m.end()):
                _add_num("mean_sd", m.group(0), [m.group("mean"), m.group("sd")], m.group("unit") or "", m.start(), m.end())

        for m in RE_PVAL.finditer(line):
            if not _overlaps(m.start(), m.end()):
                _add_num("p_value", m.group(0), [m.group("val")], "", m.start(), m.end())

        for m in RE_SAMPLE_N.finditer(line):
            if not _overlaps(m.start(), m.end()):
                _add_num("sample_size", m.group(0), [m.group("val")], "", m.start(), m.end())

        for m in RE_STAT_METRIC.finditer(line):
            if not _overlaps(m.start(), m.end()):
                _add_num("stat_metric", m.group(0), [m.group("val")], m.group("metric"), m.start(), m.end())

        for m in RE_PERCENT.finditer(line):
            if not _overlaps(m.start(), m.end()):
                _add_num("percent", m.group(0), [m.group("val")], "%", m.start(), m.end())

        for m in RE_QTY_UNIT.finditer(line):
            if not _overlaps(m.start(), m.end()):
                _add_num("quantity_with_unit", m.group(0), [m.group("val")], m.group("unit"), m.start(), m.end())

        for m in RE_BARE_NUMBER.finditer(line):
            if _overlaps(m.start(), m.end()):
                continue
            raw_v = m.group("val")
            norm = _normalize_num(raw_v)
            if norm is None:
                continue
            all_num_values.add(norm)
            # Register decimals or larger quantities in detailed ledger too
            if ("." in raw_v or "e" in raw_v.lower() or abs(Decimal(raw_v.replace(",", ""))) >= 10) and not re.fullmatch(r"(?:19|20)\d{2}", raw_v):
                _add_num("number", raw_v, [raw_v], "", m.start(), m.end())

        # Citations
        def _add_cite(kind: str, raw: str, normalized: Any, s: int, e: int) -> None:
            if len(citations_out) < MAX_LEDGER_CITATIONS:
                citations_out.append({
                    "id": f"CIT-{len(citations_out) + 1:04d}",
                    "kind": kind,
                    "raw": raw,
                    "normalized": normalized,
                    "location": location,
                    "context": _snippet(line, s, e),
                    "source_role": source_role,
                })

        for m in RE_DOI.finditer(line):
            cleaned = _strip_doi_tail(m.group(1))
            _add_cite("doi", m.group(1).rstrip(".,;:)]}>\"'"), cleaned, m.start(), m.end())
        for m in RE_ARXIV.finditer(line):
            _add_cite("pmid_arxiv", m.group(1), m.group(1).lower(), m.start(), m.end())
        for m in RE_PMID.finditer(line):
            _add_cite("pmid_arxiv", m.group(1), re.sub(r"\s+", "", m.group(1)).upper(), m.start(), m.end())
        cite_line = RE_CI.sub("", line)
        for m in RE_NUMERIC_CITE.finditer(cite_line):
            nums = _expand_numeric_cite(m.group(1))
            if nums:
                _add_cite("numeric_cite", m.group(0), nums, m.start(), m.end())
        for m in RE_AUTHOR_YEAR_EN.finditer(line):
            _add_cite("author_year_cite", m.group(0), m.group(1), m.start(), m.end())
        for m in RE_AUTHOR_YEAR_ZH.finditer(line):
            _add_cite("author_year_cite", m.group(0), m.group(1), m.start(), m.end())

        # Figures / Tables
        for m in RE_FIG_TABLE.finditer(line):
            if m.group("en_kind"):
                k = "Figure" if m.group("en_kind").lower().startswith("fig") else "Table"
                label = f"{k} {m.group('en_id')}"
            else:
                k = "Figure" if m.group("zh_kind") == "图" else "Table"
                label = f"{k} {m.group('zh_id')}"
            if len(fig_tables_out) < 500:
                fig_tables_out.append({
                    "label": label,
                    "location": location,
                    "context": _snippet(line, m.start(), m.end()),
                    "source_role": source_role,
                })


def _inventory(root: Path) -> dict[str, Any]:
    entries: list[dict[str, Any]] = []
    errors: list[dict[str, str]] = []
    for current, dirnames, filenames in os.walk(root, topdown=True, followlinks=False):
        base = Path(current)
        kept_dirs: list[str] = []
        for dirname in sorted(dirnames):
            item = base / dirname
            rel = item.relative_to(root).as_posix()
            if item.is_symlink():
                entries.append({"path": rel, "kind": "symlink_directory", "followed": False})
            else:
                kept_dirs.append(dirname)
        dirnames[:] = kept_dirs
        for filename in sorted(filenames):
            item = base / filename
            rel = item.relative_to(root).as_posix()
            if item.is_symlink():
                entries.append({"path": rel, "kind": "symlink_file", "followed": False})
                continue
            try:
                raw = item.read_bytes()
                try:
                    decoded = raw.decode("utf-8")
                    is_utf8_text = "\x00" not in decoded
                except UnicodeDecodeError:
                    is_utf8_text = False
                entries.append({
                    "path": rel,
                    "kind": "regular_file",
                    "ext": item.suffix.lower(),
                    "size_bytes": len(raw),
                    "sha256": hashlib.sha256(raw).hexdigest(),
                    "utf8_text_candidate": is_utf8_text,
                })
            except OSError as exc:
                errors.append({"path": rel, "error": str(exc)})
                entries.append({"path": rel, "kind": "unreadable_file"})
    entries.sort(key=lambda row: row["path"])
    return {
        "input_root": str(root),
        "inventory_scope": "all reachable regular files under input root; symlink targets are not followed",
        "files": entries,
        "read_errors": errors,
    }


def _build_materials_digest(
    root: Path,
    inventory: dict[str, Any],
    case_rel: str,
    task_rel: str,
    case_data: dict[str, Any],
    task_text: str,
) -> dict[str, Any]:
    materials: list[dict[str, Any]] = []
    numbers_out: list[dict[str, Any]] = []
    all_num_values: set[str] = set()
    citations_out: list[dict[str, Any]] = []
    fig_tables_out: list[dict[str, Any]] = []
    literal_tokens: set[str] = set()

    contract_summary = _analyze_contract(case_data)
    for tok in contract_summary.get("literal_tokens", []):
        literal_tokens.add(tok)

    parsed_count = 0
    unparsed_paths: list[str] = []
    error_paths: list[str] = []

    for row in inventory["files"]:
        rel = row["path"]
        kind = row["kind"]
        if kind != "regular_file":
            materials.append({
                "path": rel,
                "kind": kind,
                "parse_method": "none",
                "parse_status": "skipped_non_regular",
                "parse_note": f"Entry kind is {kind}; not read or followed.",
            })
            if kind == "unreadable_file":
                error_paths.append(rel)
            continue

        file_path = root / rel
        ext = row.get("ext", file_path.suffix.lower())
        if rel == case_rel:
            role = "case_metadata"
        elif rel == task_rel:
            role = "task_instruction"
        else:
            role = "research_material"

        parse_method = "none"
        parse_status = "unparsed_binary"
        parse_note = ""
        meta: dict[str, Any] = {}
        anchored_lines: list[tuple[str, str]] = []

        if ext == ".docx":
            parse_method, parse_status, parse_note, anchored_lines, meta = _parse_docx(file_path)
        elif ext == ".xlsx":
            parse_method, parse_status, parse_note, anchored_lines, meta = _parse_xlsx(file_path)
        elif ext == ".pdf":
            parse_method, parse_status, parse_note, anchored_lines, meta = _parse_pdf(file_path)
        elif ext in IMAGE_EXTENSIONS:
            parse_method = "none"
            parse_status = "unparsed_binary"
            parse_note = "Raster image file not visually inspected during intake; use visual/OCR tools before describing figure values."
        elif row.get("utf8_text_candidate"):
            try:
                text = file_path.read_text(encoding="utf-8")
            except (OSError, UnicodeError) as exc:
                parse_method = "utf8_text"
                parse_status = "error"
                parse_note = f"UTF-8 read failed: {exc}"
            else:
                if ext == ".json":
                    parse_method = "utf8_json"
                    anchored_lines, meta, parse_status = _parse_json_material(text)
                    if parse_status == "error":
                        parse_note = meta.get("json_error", "Invalid JSON")
                elif ext in {".csv", ".tsv"}:
                    parse_method = "utf8_csv" if ext == ".csv" else "utf8_tsv"
                    anchored_lines, meta = _parse_csv_tsv(text, "," if ext == ".csv" else "\t")
                    parse_status = "parsed"
                elif ext in {".md", ".markdown"}:
                    parse_method = "utf8_markdown"
                    anchored_lines, meta = _parse_markdown(text)
                    parse_status = "parsed"
                elif ext == ".bib":
                    parse_method = "utf8_bibtex"
                    anchored_lines = [(f"L{i}", ln) for i, ln in enumerate(text.splitlines(), 1) if ln.strip()]
                    bib_entries = _parse_bibtex(text)
                    meta = {
                        "entry_count": len(bib_entries),
                        "entries": bib_entries[:100],
                        "excerpt": text[:MAX_EXCERPT_CHARS],
                        "excerpt_truncated": len(text) > MAX_EXCERPT_CHARS,
                    }
                    parse_status = "parsed"
                    for be in bib_entries:
                        if len(citations_out) < MAX_LEDGER_CITATIONS:
                            citations_out.append({
                                "id": f"CIT-{len(citations_out) + 1:04d}",
                                "kind": "bib_entry",
                                "raw": f"@{be['type']}{{{be['key']}}}",
                                "normalized": be["key"],
                                "location": f"{rel}:bib:{be['key']}",
                                "context": f"{be.get('author', '')} ({be.get('year', '')}) {be.get('title', '')}".strip()[:140],
                                "source_role": role,
                            })
                elif ext == ".svg":
                    parse_method = "utf8_svg_xml"
                    try:
                        sroot = ET.fromstring(text)
                        svg_texts = [e.text.strip() for e in sroot.iter() if _xml_local(e.tag) in {"text", "tspan", "title"} and e.text and e.text.strip()]
                        anchored_lines = [(f"svg_text_{i}", t) for i, t in enumerate(svg_texts, 1)]
                        meta = {"text_node_count": len(svg_texts), "text_nodes": svg_texts[:200]}
                        parse_status = "parsed"
                    except ET.ParseError as exc:
                        parse_status = "error"
                        parse_note = f"SVG XML parse error: {exc}"
                else:
                    parse_method = "utf8_text"
                    lines = text.splitlines()
                    anchored_lines = [(f"L{i}", ln) for i, ln in enumerate(lines, 1) if ln.strip()]
                    meta = {
                        "line_count": len(lines),
                        "char_count": len(text),
                        "excerpt": text[:MAX_EXCERPT_CHARS],
                        "excerpt_truncated": len(text) > MAX_EXCERPT_CHARS,
                    }
                    parse_status = "parsed"
        else:
            parse_method = "none"
            parse_status = "unparsed_binary"
            parse_note = f"Binary or non-UTF-8 file ({ext or 'no extension'}) has no built-in intake parser; use declared container tools."

        if parse_status == "parsed":
            parsed_count += 1
            if anchored_lines:
                _extract_ledger_from_lines(
                    rel, role, anchored_lines,
                    numbers_out, all_num_values, citations_out, fig_tables_out, literal_tokens,
                )
        elif parse_status == "error":
            error_paths.append(rel)
        else:
            unparsed_paths.append(rel)

        materials.append({
            "path": rel,
            "ext": ext,
            "size_bytes": row.get("size_bytes", 0),
            "sha256": row.get("sha256", ""),
            "role_hint": role,
            "parse_method": parse_method,
            "parse_status": parse_status,
            "parse_note": parse_note,
            "details": meta,
        })

    dois = sorted({c["normalized"] for c in citations_out if c["kind"] == "doi"})
    return {
        "schema_version": "materials-digest/v1",
        "input_root": str(root),
        "case_id_present": "case_id" in case_data,
        "original_case_id": case_data.get("case_id"),
        "output_contract_present": "output_contract" in case_data,
        "original_output_contract": case_data.get("output_contract"),
        "contract_summary": contract_summary,
        "task_analysis": _analyze_task(task_text),
        "materials": materials,
        "locked_ledger": {
            "numbers_with_context": numbers_out,
            "all_locked_number_values": sorted(all_num_values),
            "citations_found": citations_out,
            "dois_found": dois,
            "figures_and_tables": fig_tables_out,
            "literal_tokens": sorted(literal_tokens),
        },
        "summary": {
            "total_entries": len(materials),
            "parsed_files": parsed_count,
            "unparsed_files": len(unparsed_paths),
            "error_files": len(error_paths),
            "unparsed_paths": unparsed_paths,
            "error_paths": error_paths,
            "available_pdf_parser": _detect_pdf_parser(),
            "locked_number_count": len(numbers_out),
            "distinct_number_values": len(all_num_values),
            "locked_citation_count": len(citations_out),
            "doi_count": len(dois),
        },
    }


def run_intake(
    input_root: Path,
    case_path: Path,
    task_path: Path,
    work_dir: Path,
    output_dir: Path,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Inventory actual inputs, extract structured materials digest, and write partial result.json."""
    try:
        root = input_root.resolve(strict=True)
    except OSError as exc:
        raise IntakeError(f"Input root is unavailable: {exc}") from exc
    if not root.is_dir():
        raise IntakeError("Input root is not a directory")

    case_file = _require_child_file(case_path, root, "case.json")
    task_file = _require_child_file(task_path, root, "task.md")
    case_data = _json_load(case_file)
    if not isinstance(case_data, dict):
        raise IntakeError("case.json top level must be a JSON object")

    inventory = _inventory(root)
    case_rel = case_file.relative_to(root).as_posix()
    task_rel = task_file.relative_to(root).as_posix()
    inventory["case_file"] = case_rel
    inventory["task_file"] = task_rel
    inventory["intake_errors"] = []

    task_text = ""
    try:
        task_text = task_file.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        inventory["read_errors"].append({
            "path": task_rel,
            "error": f"task.md is not readable as UTF-8 text: {exc}",
        })
    for required in (case_file, task_file):
        rel = required.relative_to(root).as_posix()
        if not any(row["path"] == rel and row["kind"] == "regular_file" for row in inventory["files"]):
            inventory["intake_errors"].append({
                "path": rel,
                "error": "required input missing from readable inventory",
            })

    digest = _build_materials_digest(root, inventory, case_rel, task_rel, case_data, task_text)

    result: dict[str, Any] = {
        "parse_status": "partial",
        "case_status": "partial",
        "status_note": "Intake-only draft. Inspect /app/work/materials_digest.json and all raw materials, draft the contracted deliverables, audit with audit_manuscript.py, then replace these provisional statuses.",
        "deliverables": {},
        "contract_answers": {},
        "evidence_map": [],
        "reference_map": [],
        "change_log": [],
        "human_confirmation_items": [],
        "verification_ledger": [],
        "missing_information": [],
        "input_inventory": "../work/input_inventory.json",
        "materials_digest": "../work/materials_digest.json",
    }
    if "case_id" in case_data:
        result["case_id"] = case_data["case_id"]
    else:
        result["missing_information"].append({
            "item": "case_id",
            "reason": "case.json does not contain the exact case_id field",
            "action": "Do not infer or fabricate an identifier; report the contract/input gap.",
        })
    if "output_contract" in case_data:
        # Preserve the parsed JSON value and its nested structure without normalization.
        result["output_contract"] = case_data["output_contract"]
    else:
        result["missing_information"].append({
            "item": "output_contract",
            "reason": "case.json does not contain the exact output_contract field",
            "action": "Do not invent a substitute contract; inspect task.md and report the gap.",
        })
    if inventory["read_errors"] or inventory["intake_errors"]:
        result["missing_information"].append({
            "item": "input_inventory_readability",
            "reason": "One or more input files could not be read as bytes.",
            "paths": [row["path"] for row in inventory["read_errors"] + inventory["intake_errors"]],
            "action": "Inspect the listed paths with an available format-specific tool; otherwise mark parsing partial or failed.",
        })
    unparsed_or_err = digest["summary"]["unparsed_paths"] + digest["summary"]["error_paths"]
    if unparsed_or_err:
        result["missing_information"].append({
            "item": "unparsed_input_materials",
            "reason": "One or more material files were not parsed during intake (binary, image, scanned PDF, missing parser, or parse error).",
            "paths": unparsed_or_err,
            "action": "Inspect listed files with declared container tools (PDF/OCR/visual) before citing them, or keep parse_status partial.",
        })

    _atomic_json(work_dir / "input_inventory.json", inventory)
    _atomic_json(work_dir / "materials_digest.json", digest)
    _atomic_json(output_dir / "result.json", result)
    return inventory, result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Inventory research-writing inputs, extract materials digest + locked ledger, and create a partial result skeleton."
    )
    parser.add_argument("--input-root", type=Path, default=Path("/input"))
    parser.add_argument("--case", type=Path, default=Path("/input/case.json"))
    parser.add_argument("--task", type=Path, default=Path("/input/task.md"))
    parser.add_argument("--work", type=Path, default=Path("/app/work"))
    parser.add_argument("--output", type=Path, default=Path("/app/output"))
    args = parser.parse_args(argv)
    try:
        inventory, result = run_intake(args.input_root, args.case, args.task, args.work, args.output)
    except IntakeError as exc:
        print(f"INTAKE FAILED: {exc}")
        return 2
    digest_path = args.work / "materials_digest.json"
    digest = json.loads(digest_path.read_text(encoding="utf-8"))
    summary = digest["summary"]
    print(json.dumps({
        "inventory_file_count": len(inventory["files"]),
        "inventory_read_errors": len(inventory["read_errors"]),
        "intake_errors": len(inventory["intake_errors"]),
        "parsed_files": summary["parsed_files"],
        "unparsed_files": summary["unparsed_files"],
        "error_files": summary["error_files"],
        "locked_number_count": summary["locked_number_count"],
        "locked_citation_count": summary["locked_citation_count"],
        "available_pdf_parser": summary["available_pdf_parser"],
        "materials_digest": str(digest_path),
        "result_json": str(args.output / "result.json"),
        "parse_status": result["parse_status"],
        "case_status": result["case_status"],
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
