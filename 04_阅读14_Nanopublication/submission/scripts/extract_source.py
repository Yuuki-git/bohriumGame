#!/usr/bin/env python3
"""Stage 1B: Multi-backend layout-aware scientific document extractor and indexer.

Supports:
- PDF (PyMuPDF 2-column reading order + header/footer stripping + scanned/OCR detection
       -> pdfplumber -> pdftotext -> pypdf)
- JATS / PubMed XML
- Markdown / Plain Text
- Structured JSON
- HTML
- DOCX (python-docx or stdlib zipfile/XML fallback)
- CSV / TSV (tabular evidence rows)
"""

from __future__ import annotations

import argparse
import csv
import html.parser
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
import zipfile
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

sys.dont_write_bytecode = True

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from common import (  # noqa: E402
    NOT_REPORTED,
    SCHEMA_VERSION,
    ensure_dir,
    extract_numeric_tokens,
    import_pymupdf,
    normalize_license_str,
    normalize_whitespace,
    read_json,
    read_text,
    sha256_file,
    slugify_id,
    split_sentences,
    tokenize_words,
    utc_now_iso,
    write_json_atomic,
    write_text_atomic,
)

# Regex patterns for verified bibliographic extraction (strict, never fabricates)
DOI_RE = re.compile(r"\b(10\.\d{4,9}/[-._;()/:A-Za-z0-9]+)", re.IGNORECASE)
ARXIV_RE = re.compile(r"\b(arXiv:\s*\d{4}\.\d{4,5}(?:v\d+)?)\b", re.IGNORECASE)
PMID_RE = re.compile(r"\b(PMID:\s*\d{6,9})\b", re.IGNORECASE)
LICENSE_RE = re.compile(
    r"\b(CC[- ]BY(?:[- ](?:NC|ND|SA)){0,2}(?:[- ]\d\.\d)?|MIT\s+License|Apache[- ]2\.0|GPL[- ]3\.0|CC0(?:[- ]1\.0)?)\b",
    re.IGNORECASE,
)
VERSION_RE = re.compile(r"\b(v\d+(?:\.\d+)?|version\s+\d+(?:\.\d+)?|preprint|accepted\s+manuscript)\b", re.IGNORECASE)
YEAR_CONTEXT_RE = re.compile(
    r"(?:©|\(c\)|copyright|\bpublished\b|\breceived\b|\baccepted\b|\bposted\b|\bpreprint\b|\bvol\.|\bissue\b|\bjournal\b|\bdoi\b)",
    re.IGNORECASE,
)
_BODY_SECTION_HINT_RE = re.compile(
    r"^(?:\d+(?:\.\d+)*\.?\s+)?(?:abstract|summary|introduction|background|related\s+work|literature\s+review|"
    r"methods?|materials?\s+and\s+methods?|experimental|methodology|results?|findings?|experiments?|"
    r"evaluation|ablation|discussion|limitations?|conclusions?|references|bibliography|"
    r"摘要|引言|背景|方法|结果|讨论|局限性|结论|参考文献)\b",
    re.IGNORECASE,
)
_YEAR_NEAR_CONTEXT_RE = re.compile(
    r"(?:©|\(c\)|copyright|\bpublished\b|\breceived\b|\baccepted\b|\bposted\b|\bpreprint\b|\bvol\.|\bissue\b|\bjournal\b|\bdoi\b)"
    r"[^\n]{0,60}?\b((?:19|20)\d{2})\b"
    r"|\b((?:19|20)\d{2})\b[^\n]{0,24}?(?:©|\(c\)|copyright|\bpreprint\b)",
    re.IGNORECASE,
)

# Section heading detector
SECTION_HEADING_RE = re.compile(
    r"^(?:(?:\d+(?:\.\d+)*|[IVXLCM]+)[.)]?\s+)?"
    r"(abstract|summary|introduction|background|related\s+work|literature\s+review|"
    r"methods?|materials?\s+and\s+methods?|experimental(?:\s+section|\s+setup|\s+methods?)?|"
    r"methodology|results?(?:\s+and\s+discussion)?|findings?|experiments?|"
    r"evaluation|ablation(?:\s+study)?|discussion|limitations?|"
    r"conclusions?(?:\s+and\s+future\s+work)?|references|bibliography|"
    r"acknowledg(?:e)?ments?|supplementary(?:\s+information|\s+materials?)?|appendix|"
    r"摘要|引言|背景|方法|实验方法|结果|结果与讨论|讨论|局限性|结论|参考文献)\b[:.\s-]*$",
    re.IGNORECASE,
)

CAPTION_RE = re.compile(
    r"^(?:Fig(?:ure)?\.?|Extended\s+Data\s+Fig(?:ure)?\.?|Supplementary\s+Fig(?:ure)?\.?|Table|Tab\.?|图|表)\s*[S]?\d+[A-Za-z]?\s*[:.\-]",
    re.IGNORECASE,
)

FIG_REF_RE = re.compile(
    r"\b((?:Extended\s+Data\s+|Supplementary\s+)?Fig(?:ure)?\.?\s*[S]?\d+[a-zA-Z]?(?:\s*[-–,]\s*[a-zA-Z])?|图\s*\d+[a-zA-Z]?)",
    re.IGNORECASE,
)
TAB_REF_RE = re.compile(
    r"\b((?:Extended\s+Data\s+|Supplementary\s+)?Tab(?:le)?\.?\s*[S]?\d+[a-zA-Z]?|表\s*\d+[a-zA-Z]?)",
    re.IGNORECASE,
)
EQ_REF_RE = re.compile(r"\b(Eq(?:uation)?\.?\s*\(?\d+\)?|公式\s*\(?\d+\)?)", re.IGNORECASE)
CITE_MARKER_RE = re.compile(
    r"(\[\s*\d+(?:\s*[-,–]\s*\d+)*\s*\]|\([A-Z][A-Za-z\-]+(?:\s+et\s+al\.)?,?\s*(?:19|20)\d{2}[a-z]?\))"
)


def _garbled_ratio(text: str) -> float:
    if not text:
        return 0.0
    bad = sum(1 for ch in text if ch == "\ufffd" or (ord(ch) < 32 and ch not in "\n\r\t"))
    return round(bad / max(len(text), 1), 4)


def _is_reference_section(title: str) -> bool:
    t = title.strip().lower()
    return any(k in t for k in ("references", "bibliography", "参考文献"))


def _clean_doi(raw: str) -> str:
    cleaned = raw.strip().rstrip(".,;)]}")
    cleaned = re.sub(r"^https?://(?:dx\.)?doi\.org/", "", cleaned, flags=re.IGNORECASE)
    if not cleaned.lower().startswith("doi:") and re.match(r"^10\.\d{4,9}/", cleaned):
        return f"doi:{cleaned}"
    return cleaned


def _extract_authors_flexible(raw: Any) -> List[str]:
    """Parse author lists from strings, lists of strings, or structured author dicts."""
    if not raw or raw == NOT_REPORTED:
        return []
    out: List[str] = []
    if isinstance(raw, str):
        out.extend(a.strip() for a in re.split(r";|\band\b|、", raw) if a.strip())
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
    return out


def _extract_year_flexible(raw: Any) -> Optional[int]:
    if isinstance(raw, int) and not isinstance(raw, bool) and 1600 <= raw <= 2100:
        return raw
    if isinstance(raw, dict):
        return _extract_year_flexible(raw.get("year") or raw.get("date"))
    if isinstance(raw, str):
        m = re.search(r"\b((?:19|20)\d{2})\b", raw.strip())
        if m:
            y = int(m.group(1))
            if 1600 <= y <= 2100:
                return y
    return None


def _safe_int_page(val: Any) -> Optional[int]:
    if isinstance(val, int) and not isinstance(val, bool) and val >= 1:
        return val
    return None


def _detect_heading(text: str, is_markdown: bool = False) -> Optional[str]:
    stripped = text.strip()
    if not stripped or len(stripped) > 120:
        return None
    if is_markdown and stripped.startswith("#"):
        return stripped.lstrip("#").strip()
    if SECTION_HEADING_RE.match(stripped):
        return stripped
    # Numbered short heading e.g. "2.1 Catalyst Preparation"
    if re.match(r"^\d+(?:\.\d+){0,2}\s+[A-Z][A-Za-z0-9\s,\-/()]{2,70}$", stripped) and not stripped.endswith("."):
        return stripped
    return None


def _sort_pdf_blocks_layout_aware(
    blocks: List[Tuple[float, float, float, float, str]],
    page_width: float,
    page_height: float,
) -> List[Tuple[float, float, float, float, str]]:
    """Order PDF text blocks cleanly for both single-column and two-column journal pages."""
    if len(blocks) <= 2 or page_width <= 0:
        return sorted(blocks, key=lambda b: (round(b[1], 1), round(b[0], 1)))

    mid_x = page_width / 2.0
    margin = page_width * 0.04

    left_blocks = []
    right_blocks = []
    full_blocks = []
    for b in blocks:
        x0, y0, x1, y1, txt = b
        width = x1 - x0
        if x1 <= mid_x + margin and width < page_width * 0.56:
            left_blocks.append(b)
        elif x0 >= mid_x - margin and width < page_width * 0.56:
            right_blocks.append(b)
        else:
            full_blocks.append(b)

    # Confirm two-column layout only if substantial content exists in both columns
    if len(left_blocks) >= 2 and len(right_blocks) >= 2:
        col_top_y = min(min(b[1] for b in left_blocks), min(b[1] for b in right_blocks))
        col_bot_y = max(max(b[3] for b in left_blocks), max(b[3] for b in right_blocks))
        top_full = [b for b in full_blocks if b[3] <= col_top_y + 18]
        mid_full = [b for b in full_blocks if col_top_y + 18 < b[3] <= col_bot_y - 10]
        bot_full = [b for b in full_blocks if b[3] > col_bot_y - 10]

        ordered: List[Tuple[float, float, float, float, str]] = []
        ordered.extend(sorted(top_full, key=lambda b: (b[1], b[0])))
        if not mid_full:
            ordered.extend(sorted(left_blocks, key=lambda b: (b[1], b[0])))
            ordered.extend(sorted(right_blocks, key=lambda b: (b[1], b[0])))
        else:
            # Segment columns around full-width figures/tables in the middle of the page
            mid_full_sorted = sorted(mid_full, key=lambda b: b[1])
            band_start = -1.0
            for mf in mid_full_sorted:
                l_band = [b for b in left_blocks if band_start <= b[1] < mf[1]]
                r_band = [b for b in right_blocks if band_start <= b[1] < mf[1]]
                ordered.extend(sorted(l_band, key=lambda b: (b[1], b[0])))
                ordered.extend(sorted(r_band, key=lambda b: (b[1], b[0])))
                ordered.append(mf)
                band_start = mf[1]
            l_rem = [b for b in left_blocks if b[1] >= band_start]
            r_rem = [b for b in right_blocks if b[1] >= band_start]
            ordered.extend(sorted(l_rem, key=lambda b: (b[1], b[0])))
            ordered.extend(sorted(r_rem, key=lambda b: (b[1], b[0])))
        ordered.extend(sorted(bot_full, key=lambda b: (b[1], b[0])))
        return ordered

    return sorted(blocks, key=lambda b: (round(b[1], 1), round(b[0], 1)))


def _extract_pdf_pymupdf(
    path: Path, enable_ocr: bool = False
) -> Tuple[List[Dict[str, Any]], Dict[str, Any], Dict[str, Any]]:
    """Primary PDF extractor using PyMuPDF (`import pymupdf`)."""
    pymupdf = import_pymupdf()
    if pymupdf is None:
        raise RuntimeError("pymupdf not installed")

    doc = pymupdf.open(str(path))
    try:
        if doc.is_encrypted:
            if not doc.authenticate(""):
                return (
                    [],
                    {},
                    {
                        "backend": "pymupdf",
                        "extraction_status": "encrypted_pdf",
                        "page_count": len(doc),
                        "scanned_pages": [],
                        "ocr_pages": [],
                        "diagnostics": "PDF is password-encrypted and cannot be decrypted without credentials.",
                    },
                )

        meta = doc.metadata or {}
        page_count = len(doc)

        # Pass 1: collect raw blocks per page & find repeating headers/footers
        raw_pages: List[Dict[str, Any]] = []
        top_lines: Counter[str] = Counter()
        bot_lines: Counter[str] = Counter()
        first_page_max_font_text = ""
        first_page_max_font_size = 0.0

        for page_idx in range(page_count):
            page = doc[page_idx]
            rect = page.rect
            pw, ph = float(rect.width), float(rect.height)
            raw_blocks = page.get_text("blocks") or []
            text_blocks: List[Tuple[float, float, float, float, str]] = []
            for blk in raw_blocks:
                if len(blk) >= 7 and blk[6] != 0:
                    continue  # skip non-text blocks
                txt = normalize_whitespace(str(blk[4]))
                if not txt:
                    continue
                text_blocks.append((float(blk[0]), float(blk[1]), float(blk[2]), float(blk[3]), txt))

            # Inspect page 1 largest font for likely paper title
            if page_idx == 0:
                try:
                    pdict = page.get_text("dict")
                    for b in pdict.get("blocks", []):
                        if b.get("type") != 0:
                            continue
                        for ln in b.get("lines", []):
                            for sp in ln.get("spans", []):
                                sz = float(sp.get("size", 0.0))
                                stxt = normalize_whitespace(sp.get("text", ""))
                                if len(stxt) >= 8 and sz > first_page_max_font_size + 0.4:
                                    first_page_max_font_size = sz
                                    first_page_max_font_text = stxt
                                elif len(stxt) >= 3 and abs(sz - first_page_max_font_size) <= 0.4 and first_page_max_font_text:
                                    if len(first_page_max_font_text) < 220:
                                        first_page_max_font_text = f"{first_page_max_font_text} {stxt}".strip()
                except Exception:
                    pass

            for x0, y0, x1, y1, txt in text_blocks:
                if ph > 0 and y1 <= ph * 0.09 and len(txt) <= 120:
                    top_lines[txt] += 1
                if ph > 0 and y0 >= ph * 0.91 and len(txt) <= 120:
                    bot_lines[txt] += 1

            has_images = bool(page.get_images())
            total_chars = sum(len(b[4]) for b in text_blocks)
            raw_pages.append(
                {
                    "page_num": page_idx + 1,
                    "width": pw,
                    "height": ph,
                    "blocks": text_blocks,
                    "has_images": has_images,
                    "total_chars": total_chars,
                }
            )

        repeating_headers = {t for t, c in top_lines.items() if page_count >= 3 and c >= max(2, int(page_count * 0.35))}
        repeating_footers = {t for t, c in bot_lines.items() if page_count >= 3 and c >= max(2, int(page_count * 0.35))}

        # Optional OCR setup
        pytesseract_mod = None
        pil_image_mod = None
        if enable_ocr:
            try:
                import pytesseract  # type: ignore
                from PIL import Image  # type: ignore

                pytesseract_mod = pytesseract
                pil_image_mod = Image
            except Exception:
                pytesseract_mod = None

        segments: List[Dict[str, Any]] = []
        scanned_pages: List[int] = []
        ocr_pages: List[int] = []

        for rp in raw_pages:
            pnum = rp["page_num"]
            pw, ph = rp["width"], rp["height"]
            filtered = []
            for b in rp["blocks"]:
                x0, y0, x1, y1, txt = b
                if txt in repeating_headers and y1 <= ph * 0.10:
                    continue
                if txt in repeating_footers and y0 >= ph * 0.90:
                    continue
                # Strip standalone page number in top/bottom margin
                if re.fullmatch(r"(?:page\s*)?\d{1,4}", txt, re.IGNORECASE) and (y1 <= ph * 0.09 or y0 >= ph * 0.91):
                    continue
                filtered.append(b)

            if rp["total_chars"] < 60 and rp["has_images"]:
                scanned_pages.append(pnum)
                if pytesseract_mod is not None and pil_image_mod is not None:
                    try:
                        pix = doc[pnum - 1].get_pixmap(dpi=220)
                        mode = "RGB" if pix.n < 4 else "RGBA"
                        img = pil_image_mod.frombytes(mode, [pix.width, pix.height], pix.samples)
                        ocr_text = pytesseract_mod.image_to_string(img)
                        ocr_paras = [normalize_whitespace(p) for p in re.split(r"\n\s*\n", ocr_text) if normalize_whitespace(p)]
                        if ocr_paras:
                            ocr_pages.append(pnum)
                            for op in ocr_paras:
                                segments.append({"page": pnum, "text": op, "extraction_method": "ocr"})
                            continue
                    except Exception:
                        pass

            ordered = _sort_pdf_blocks_layout_aware(filtered, pw, ph)
            for _, _, _, _, txt in ordered:
                segments.append({"page": pnum, "text": txt, "extraction_method": "pdf_text_layer"})

        bib_meta: Dict[str, Any] = {}
        if meta.get("title") and len(str(meta["title"]).strip()) >= 5:
            bib_meta["title"] = normalize_whitespace(str(meta["title"]))
        elif first_page_max_font_text and len(first_page_max_font_text) >= 8:
            bib_meta["title"] = first_page_max_font_text
        if meta.get("author") and len(str(meta["author"]).strip()) >= 2:
            raw_auth = str(meta["author"]).strip()
            parts = [a.strip() for a in re.split(r";|,(?=\s*[A-Z][a-z]+\s+[A-Z])|\band\b", raw_auth) if a.strip()]
            if parts:
                bib_meta["authors"] = parts
        cdate = str(meta.get("creationDate") or meta.get("modDate") or "")
        ym = re.search(r"D:((?:19|20)\d{2})", cdate)
        if ym:
            bib_meta["metadata_year"] = int(ym.group(1))

        total_extracted_chars = sum(len(s["text"]) for s in segments)
        if total_extracted_chars < 80 and scanned_pages and not ocr_pages:
            status = "scanned_or_image_only"
            diag = (
                f"Detected {len(scanned_pages)}/{page_count} image-only page(s) with minimal text layer "
                f"({total_extracted_chars} chars). OCR was not available or produced empty output."
            )
        elif scanned_pages and ocr_pages:
            status = "ocr_partial" if len(ocr_pages) < len(scanned_pages) else "ok_ocr"
            diag = f"OCR recovered text on {len(ocr_pages)}/{len(scanned_pages)} scanned page(s)."
        else:
            status = "ok"
            diag = f"Extracted {len(segments)} layout-ordered text block(s) across {page_count} page(s)."

        return (
            segments,
            bib_meta,
            {
                "backend": "pymupdf",
                "extraction_status": status,
                "page_count": page_count,
                "scanned_pages": scanned_pages,
                "ocr_pages": ocr_pages,
                "diagnostics": diag,
            },
        )
    finally:
        doc.close()


def _extract_pdf_fallbacks(path: Path) -> Tuple[List[Dict[str, Any]], Dict[str, Any], Dict[str, Any]]:
    """Fallback cascade: pdfplumber -> pdftotext -> pypdf."""
    # 1. pdfplumber
    try:
        import pdfplumber  # type: ignore

        segments: List[Dict[str, Any]] = []
        with pdfplumber.open(str(path)) as pdf:
            page_count = len(pdf.pages)
            for idx, page in enumerate(pdf.pages, start=1):
                txt = page.extract_text() or ""
                for para in re.split(r"\n\s*\n", txt):
                    norm = normalize_whitespace(para)
                    if norm:
                        segments.append({"page": idx, "text": norm, "extraction_method": "pdfplumber"})
        return (
            segments,
            {},
            {
                "backend": "pdfplumber",
                "extraction_status": "ok" if segments else "scanned_or_image_only",
                "page_count": page_count,
                "scanned_pages": [],
                "ocr_pages": [],
                "diagnostics": f"pdfplumber extracted {len(segments)} paragraph(s).",
            },
        )
    except Exception:
        pass

    # 2. pdftotext CLI
    try:
        proc = subprocess.run(
            ["pdftotext", "-layout", str(path), "-"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=60,
            check=False,
        )
        if proc.returncode == 0 and proc.stdout.strip():
            pages = proc.stdout.split("\f")
            segments = []
            for idx, ptxt in enumerate(pages, start=1):
                for para in re.split(r"\n\s*\n", ptxt):
                    norm = normalize_whitespace(para)
                    if norm:
                        segments.append({"page": idx, "text": norm, "extraction_method": "pdftotext"})
            return (
                segments,
                {},
                {
                    "backend": "pdftotext",
                    "extraction_status": "ok" if segments else "scanned_or_image_only",
                    "page_count": len(pages),
                    "scanned_pages": [],
                    "ocr_pages": [],
                    "diagnostics": f"pdftotext extracted {len(segments)} paragraph(s).",
                },
            )
    except Exception:
        pass

    # 3. pypdf
    try:
        import pypdf  # type: ignore

        reader = pypdf.PdfReader(str(path))
        if reader.is_encrypted:
            try:
                reader.decrypt("")
            except Exception:
                return (
                    [],
                    {},
                    {
                        "backend": "pypdf",
                        "extraction_status": "encrypted_pdf",
                        "page_count": len(reader.pages),
                        "scanned_pages": [],
                        "ocr_pages": [],
                        "diagnostics": "PDF is encrypted.",
                    },
                )
        segments = []
        for idx, page in enumerate(reader.pages, start=1):
            txt = page.extract_text() or ""
            for para in re.split(r"\n\s*\n", txt):
                norm = normalize_whitespace(para)
                if norm:
                    segments.append({"page": idx, "text": norm, "extraction_method": "pypdf"})
        return (
            segments,
            {},
            {
                "backend": "pypdf",
                "extraction_status": "ok" if segments else "scanned_or_image_only",
                "page_count": len(reader.pages),
                "scanned_pages": [],
                "ocr_pages": [],
                "diagnostics": f"pypdf extracted {len(segments)} paragraph(s).",
            },
        )
    except Exception as exc:
        return (
            [],
            {},
            {
                "backend": "none",
                "extraction_status": "extraction_error",
                "page_count": 0,
                "scanned_pages": [],
                "ocr_pages": [],
                "diagnostics": f"All PDF backends failed: {exc}",
            },
        )


def _extract_jats_xml(path: Path) -> Tuple[List[Dict[str, Any]], Dict[str, Any], Dict[str, Any]]:
    """Extract JATS/PubMed/generic XML preserving inline formulas, sub/sup, tables, floats, and exact IDs."""
    raw = read_text(path)
    root = ET.fromstring(raw)

    def local_tag(elem: ET.Element) -> str:
        return elem.tag.split("}")[-1].lower()

    def _inline_parts(elem: ET.Element) -> List[str]:
        """Render JATS inline markup cleanly without duplicating <alternatives> (MathML + TeX)."""
        lt = local_tag(elem)
        if lt == "alternatives":
            # Prefer <tex-math> inside <alternatives>; else first non-graphic child
            tex_child = next((c for c in elem if local_tag(c) == "tex-math"), None)
            if tex_child is not None:
                return [normalize_whitespace("".join(tex_child.itertext()))]
            for c in elem:
                if local_tag(c) not in ("graphic", "inline-graphic", "media"):
                    return _inline_parts(c)
            return []
        if lt in ("inline-formula", "disp-formula"):
            tex_nodes = [c for c in elem.iter() if local_tag(c) == "tex-math"]
            if tex_nodes:
                t = normalize_whitespace("".join(tex_nodes[0].itertext()))
                if t:
                    return [t]
            alt = next((c for c in elem if local_tag(c) == "alternatives"), None)
            if alt is not None:
                return _inline_parts(alt)
            return [normalize_whitespace("".join(elem.itertext()))]
        if lt in ("graphic", "inline-graphic", "object-id"):
            return []

        parts: List[str] = []
        if elem.text:
            parts.append(elem.text)
        for ch in elem:
            clt = local_tag(ch)
            if clt == "sub":
                sub_t = normalize_whitespace("".join(ch.itertext()))
                if sub_t:
                    parts.append(sub_t)
            elif clt == "sup":
                sup_t = normalize_whitespace("".join(ch.itertext()))
                if sup_t:
                    # Preserve exponent caret when preceded by digits/operators (e.g. 10^-4)
                    prev = "".join(parts)
                    if prev and (prev[-1].isdigit() or prev[-1] in "×*x") and re.fullmatch(r"[-+]?\d+(?:\.\d+)?", sup_t):
                        parts.append(f"^{sup_t}")
                    else:
                        parts.append(sup_t)
            elif clt == "xref" and (ch.attrib.get("ref-type") or "").lower() == "bibr":
                x_t = normalize_whitespace("".join(ch.itertext()))
                if x_t:
                    if not (x_t.startswith("[") or x_t.startswith("(")):
                        parts.append(f"[{x_t}]")
                    else:
                        parts.append(x_t)
            else:
                parts.extend(_inline_parts(ch))
            if ch.tail:
                parts.append(ch.tail)
        return parts

    def full_text(elem: ET.Element) -> str:
        return normalize_whitespace("".join(_inline_parts(elem)))

    bib_meta: Dict[str, Any] = {}
    authors: List[str] = []
    pub_year_candidates: List[Tuple[int, int]] = []
    for elem in root.iter():
        lt = local_tag(elem)
        if lt == "article-title" and "title" not in bib_meta:
            t = full_text(elem)
            if t:
                bib_meta["title"] = t
        elif lt == "journal-title" and "venue" not in bib_meta:
            v = full_text(elem)
            if v:
                bib_meta["venue"] = v
        elif lt == "article-id":
            id_type = (elem.attrib.get("pub-id-type") or "").lower()
            val = normalize_whitespace("".join(elem.itertext()))
            if val and id_type == "doi":
                bib_meta["identifier"] = _clean_doi(val)
            elif val and id_type in ("pmc", "pmcid") and "identifier" not in bib_meta:
                bib_meta["identifier"] = val if val.upper().startswith("PMC") else f"PMC{val}"
            elif val and id_type == "pmid" and "identifier" not in bib_meta:
                bib_meta["identifier"] = f"PMID:{val}"
        elif lt == "pub-date":
            ptype = (elem.attrib.get("pub-type") or elem.attrib.get("date-type") or "").lower()
            prio = 1 if ptype in ("epub", "ppub", "pub", "collection") else 2
            for ch in elem:
                if local_tag(ch) == "year":
                    ytxt = normalize_whitespace("".join(ch.itertext()))
                    if ytxt.isdigit():
                        pub_year_candidates.append((prio, int(ytxt)))
                        break
        elif lt == "contrib" and elem.attrib.get("contrib-type", "author").lower() == "author":
            surname = ""
            given = ""
            string_name = ""
            collab = ""
            for ch in elem.iter():
                clt = local_tag(ch)
                if clt == "surname":
                    surname = normalize_whitespace("".join(ch.itertext()))
                elif clt == "given-names":
                    given = normalize_whitespace("".join(ch.itertext()))
                elif clt == "string-name":
                    string_name = normalize_whitespace("".join(ch.itertext()))
                elif clt == "collab":
                    collab = normalize_whitespace("".join(ch.itertext()))
            name = f"{given} {surname}".strip() if (given or surname) else (string_name or collab or full_text(elem))
            if name and len(name) < 120:
                authors.append(name)
        elif lt == "article-version" and "version" not in bib_meta:
            ver = full_text(elem)
            if ver:
                bib_meta["version"] = ver
        elif lt == "license" and "license" not in bib_meta:
            href = ""
            for attr_k, attr_v in elem.attrib.items():
                if attr_k.lower().endswith("href") and attr_v:
                    href = attr_v
                    break
            if not href:
                for sub in elem.iter():
                    for attr_k, attr_v in sub.attrib.items():
                        if attr_k.lower().endswith("href") and "creativecommons.org" in attr_v.lower():
                            href = attr_v
                            break
                    if href:
                        break
            lic_text = full_text(elem)
            if href and "creativecommons.org" in href.lower():
                bib_meta["license"] = normalize_license_str(href)
            else:
                m = LICENSE_RE.search(lic_text)
                if m:
                    bib_meta["license"] = m.group(1)

    if pub_year_candidates and "year" not in bib_meta:
        pub_year_candidates.sort(key=lambda x: x[0])
        bib_meta["year"] = pub_year_candidates[0][1]

    if authors:
        bib_meta["authors"] = authors

    segments: List[Dict[str, Any]] = []

    def emit_fig_or_table(ch: ET.Element, sec_title: str, sec_xml_id: Optional[str]) -> None:
        lt = local_tag(ch)
        obj_id = ch.attrib.get("id")
        label = ""
        caption = ""
        table_rows: List[str] = []
        for sub in ch:
            slt = local_tag(sub)
            if slt == "label":
                label = full_text(sub)
            elif slt == "caption":
                caption = full_text(sub)
            elif slt == "table":
                for tr in sub.iter():
                    if local_tag(tr) == "tr":
                        cells = [full_text(c) for c in tr if local_tag(c) in ("th", "td")]
                        row_str = " | ".join(c for c in cells if c)
                        if row_str:
                            table_rows.append(row_str)
        combined = f"{label}: {caption}".strip(": ")
        if combined:
            seg_item: Dict[str, Any] = {
                "page": None,
                "section_hint": sec_title,
                "text": combined,
                "extraction_method": "jats_xml",
                "is_caption": True,
            }
            if obj_id:
                seg_item["explicit_paragraph_id"] = f"{obj_id}_caption" if table_rows else obj_id
            if sec_xml_id:
                seg_item["explicit_section_id"] = sec_xml_id
            segments.append(seg_item)
        if table_rows:
            tbl_prefix = label or obj_id or ("Table" if lt == "table-wrap" else "Figure")
            for ridx, rstr in enumerate(table_rows, start=1):
                row_seg: Dict[str, Any] = {
                    "page": None,
                    "section_hint": sec_title,
                    "text": f"[{tbl_prefix} Row {ridx}] {rstr}",
                    "extraction_method": "jats_xml",
                    "is_caption": False,
                }
                if obj_id:
                    row_seg["explicit_paragraph_id"] = f"{obj_id}_row{ridx:02d}"
                if sec_xml_id:
                    row_seg["explicit_section_id"] = sec_xml_id
                segments.append(row_seg)

    def walk_section(node: ET.Element, current_section: str, current_sec_id: Optional[str] = None) -> None:
        sec_title = current_section
        sec_xml_id = node.attrib.get("id") or current_sec_id
        for ch in node:
            lt = local_tag(ch)
            if lt == "title":
                t = full_text(ch)
                if t:
                    sec_title = t
            elif lt == "abstract":
                walk_section(ch, "Abstract", ch.attrib.get("id"))
            elif lt == "sec":
                walk_section(ch, sec_title, ch.attrib.get("id"))
            elif lt == "p":
                # Emit any nested fig/table-wrap inside <p> separately, and extract clean paragraph text
                txt = full_text(ch)
                if txt:
                    seg_item: Dict[str, Any] = {
                        "page": None,
                        "section_hint": sec_title,
                        "text": txt,
                        "extraction_method": "jats_xml",
                    }
                    if ch.attrib.get("id"):
                        seg_item["explicit_paragraph_id"] = ch.attrib["id"].strip()
                    if sec_xml_id:
                        seg_item["explicit_section_id"] = sec_xml_id
                    segments.append(seg_item)
            elif lt in ("fig", "table-wrap"):
                emit_fig_or_table(ch, sec_title, sec_xml_id)
            elif lt in ("boxed-text", "list", "list-item", "app", "app-group"):
                walk_section(ch, sec_title, sec_xml_id)

    body_found = False
    for elem in root.iter():
        lt = local_tag(elem)
        if lt == "abstract":
            walk_section(elem, "Abstract", elem.attrib.get("id"))
        elif lt == "body":
            body_found = True
            walk_section(elem, "Body", elem.attrib.get("id"))
        elif lt == "floats-group":
            walk_section(elem, "Figures and Tables", elem.attrib.get("id"))
        elif lt == "app-group":
            walk_section(elem, "Appendix", elem.attrib.get("id"))

    if not body_found and not segments:
        # Generic XML fallback
        for elem in root.iter():
            if local_tag(elem) in ("p", "paragraph", "text", "claim", "sentence"):
                txt = full_text(elem)
                if txt:
                    seg_item = {"page": None, "section_hint": "Body", "text": txt, "extraction_method": "xml_generic"}
                    if elem.attrib.get("id"):
                        seg_item["explicit_paragraph_id"] = elem.attrib["id"].strip()
                    segments.append(seg_item)

    return (
        segments,
        bib_meta,
        {
            "backend": "xml_etree",
            "extraction_status": "ok" if segments else "empty_document",
            "page_count": None,
            "scanned_pages": [],
            "ocr_pages": [],
            "diagnostics": f"Parsed {len(segments)} XML text segment(s).",
        },
    )


class _SimpleHTMLParser(html.parser.HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self._skip_depth = 0
        self._current_tag: Optional[str] = None
        self._buf: List[str] = []
        self.blocks: List[Tuple[str, str]] = []
        self.meta: Dict[str, List[str]] = {}
        self.title: str = ""
        self._in_title = False

    def handle_starttag(self, tag: str, attrs: List[Tuple[str, Optional[str]]]) -> None:
        t = tag.lower()
        attr_map = {k.lower(): (v or "") for k, v in attrs}
        if t in ("script", "style", "noscript"):
            self._skip_depth += 1
            return
        if t == "title":
            self._in_title = True
        elif t == "meta":
            name = attr_map.get("name", "").lower()
            content = attr_map.get("content", "").strip()
            if name and content:
                self.meta.setdefault(name, []).append(content)
        elif t in ("h1", "h2", "h3", "h4", "p", "li", "figcaption", "tr") and self._skip_depth == 0:
            self._flush()
            self._current_tag = t

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t in ("script", "style", "noscript") and self._skip_depth > 0:
            self._skip_depth -= 1
            return
        if t == "title":
            self._in_title = False
        if t == self._current_tag:
            self._flush()

    def handle_data(self, data: str) -> None:
        if self._skip_depth > 0:
            return
        if self._in_title:
            self.title += data
        elif self._current_tag:
            self._buf.append(data)

    def _flush(self) -> None:
        if self._current_tag and self._buf:
            txt = normalize_whitespace(" ".join(self._buf))
            if txt:
                self.blocks.append((self._current_tag, txt))
        self._buf = []
        self._current_tag = None


def _extract_html(path: Path) -> Tuple[List[Dict[str, Any]], Dict[str, Any], Dict[str, Any]]:
    parser = _SimpleHTMLParser()
    parser.feed(read_text(path))
    parser._flush()

    bib_meta: Dict[str, Any] = {}
    if parser.meta.get("citation_title"):
        bib_meta["title"] = parser.meta["citation_title"][0]
    elif parser.title.strip():
        bib_meta["title"] = normalize_whitespace(parser.title)
    if parser.meta.get("citation_author"):
        bib_meta["authors"] = parser.meta["citation_author"]
    if parser.meta.get("citation_doi"):
        bib_meta["identifier"] = _clean_doi(parser.meta["citation_doi"][0])
    if parser.meta.get("citation_publication_date"):
        ym = re.search(r"\b((?:19|20)\d{2})\b", parser.meta["citation_publication_date"][0])
        if ym:
            bib_meta["year"] = int(ym.group(1))

    segments: List[Dict[str, Any]] = []
    current_sec = "Document"
    for tag, txt in parser.blocks:
        if tag in ("h1", "h2", "h3", "h4"):
            current_sec = txt
            continue
        segments.append(
            {
                "page": None,
                "section_hint": current_sec,
                "text": txt,
                "extraction_method": "html_parser",
                "is_caption": tag == "figcaption",
            }
        )
    return (
        segments,
        bib_meta,
        {
            "backend": "html_parser",
            "extraction_status": "ok" if segments else "empty_document",
            "page_count": None,
            "scanned_pages": [],
            "ocr_pages": [],
            "diagnostics": f"Parsed {len(segments)} HTML block(s).",
        },
    )


def _extract_markdown_or_text(path: Path) -> Tuple[List[Dict[str, Any]], Dict[str, Any], Dict[str, Any]]:
    raw = read_text(path)
    is_md = path.suffix.lower() in (".md", ".markdown")
    bib_meta: Dict[str, Any] = {}

    # Parse optional YAML frontmatter
    body = raw
    fm_match = re.match(r"^---\s*\r?\n(.*?)\r?\n---\s*\r?\n", raw, re.DOTALL)
    if fm_match:
        fm_text = fm_match.group(1)
        body = raw[fm_match.end() :]
        for line in fm_text.splitlines():
            if ":" not in line:
                continue
            k, v = line.split(":", 1)
            k = k.strip().lower()
            v = v.strip().strip("\"'")
            if not v:
                continue
            if k == "title":
                bib_meta["title"] = v
            elif k == "authors":
                bib_meta["authors"] = [a.strip().strip("\"'") for a in re.split(r";|,", v.strip("[]")) if a.strip()]
            elif k == "year" and v.isdigit():
                bib_meta["year"] = int(v)
            elif k in ("doi", "identifier"):
                bib_meta["identifier"] = _clean_doi(v) if k == "doi" else v
            elif k in ("venue", "journal"):
                bib_meta["venue"] = v
            elif k in ("version", "license"):
                bib_meta[k] = v

    segments: List[Dict[str, Any]] = []
    current_sec = "Front Matter"
    # Split on blank lines, preserving heading lines
    raw_chunks = re.split(r"\r?\n\s*\r?\n", body)
    for chunk in raw_chunks:
        lines = [ln.rstrip() for ln in chunk.splitlines() if ln.strip()]
        if not lines:
            continue
        # Handle inline Markdown heading followed directly by text without blank line
        if is_md and lines[0].lstrip().startswith("#"):
            heading = lines[0].lstrip("#").strip()
            if "title" not in bib_meta and lines[0].startswith("# "):
                bib_meta["title"] = heading
            current_sec = heading
            if len(lines) > 1:
                rest = normalize_whitespace("\n".join(lines[1:]))
                if rest:
                    segments.append({"page": None, "section_hint": current_sec, "text": rest, "extraction_method": "text"})
            continue

        joined = normalize_whitespace("\n".join(lines))
        if not joined:
            continue
        # Parse explicit metadata lines in front matter like "Authors: ..." or "DOI: ..."
        if current_sec == "Front Matter" or len(segments) < 4:
            if re.match(r"^(?:Authors?|作者)\s*[:：]", joined, re.IGNORECASE) and "authors" not in bib_meta:
                auth_val = re.sub(r"^(?:Authors?|作者)\s*[:：]\s*", "", joined, flags=re.IGNORECASE)
                parts = [a.strip() for a in re.split(r";|,(?=\s*[A-Z])|、", auth_val) if a.strip()]
                if parts:
                    bib_meta["authors"] = parts
            if re.match(r"^(?:Year|Publication\s+Year|年份)\s*[:：]", joined, re.IGNORECASE) and "year" not in bib_meta:
                ym = re.search(r"\b((?:19|20)\d{2})\b", joined)
                if ym:
                    bib_meta["year"] = int(ym.group(1))
            if re.match(r"^(?:Venue|Journal|期刊)\s*[:：]", joined, re.IGNORECASE) and "venue" not in bib_meta:
                bib_meta["venue"] = re.sub(r"^(?:Venue|Journal|期刊)\s*[:：]\s*", "", joined, flags=re.IGNORECASE).strip()
            if re.match(r"^(?:Version|版本)\s*[:：]", joined, re.IGNORECASE) and "version" not in bib_meta:
                bib_meta["version"] = re.sub(r"^(?:Version|版本)\s*[:：]\s*", "", joined, flags=re.IGNORECASE).strip()

        maybe_heading = _detect_heading(joined, is_markdown=is_md)
        if maybe_heading:
            current_sec = maybe_heading
            continue
        segments.append({"page": None, "section_hint": current_sec, "text": joined, "extraction_method": "text"})

    return (
        segments,
        bib_meta,
        {
            "backend": "markdown_text" if is_md else "plain_text",
            "extraction_status": "ok" if segments else "empty_document",
            "page_count": None,
            "scanned_pages": [],
            "ocr_pages": [],
            "diagnostics": f"Parsed {len(segments)} text paragraph(s).",
        },
    )


def _extract_docx(path: Path) -> Tuple[List[Dict[str, Any]], Dict[str, Any], Dict[str, Any]]:
    """Extract DOCX via python-docx or stdlib zipfile XML."""
    segments: List[Dict[str, Any]] = []
    bib_meta: Dict[str, Any] = {}
    try:
        import docx  # type: ignore

        d = docx.Document(str(path))
        if d.core_properties.title:
            bib_meta["title"] = normalize_whitespace(d.core_properties.title)
        if d.core_properties.author:
            bib_meta["authors"] = [a.strip() for a in d.core_properties.author.split(";") if a.strip()]
        current_sec = "Document"
        for para in d.paragraphs:
            txt = normalize_whitespace(para.text)
            if not txt:
                continue
            style_name = (para.style.name or "").lower() if para.style else ""
            if "heading" in style_name or _detect_heading(txt):
                current_sec = txt
                continue
            segments.append({"page": None, "section_hint": current_sec, "text": txt, "extraction_method": "python_docx"})
        for tidx, tbl in enumerate(d.tables, start=1):
            for ridx, row in enumerate(tbl.rows, start=1):
                cells = [normalize_whitespace(c.text) for c in row.cells]
                line = " | ".join(cells).strip(" |")
                if line:
                    segments.append(
                        {"page": None, "section_hint": f"Table {tidx}", "text": f"[Table {tidx} Row {ridx}] {line}", "extraction_method": "python_docx"}
                    )
        return (
            segments,
            bib_meta,
            {
                "backend": "python_docx",
                "extraction_status": "ok" if segments else "empty_document",
                "page_count": None,
                "scanned_pages": [],
                "ocr_pages": [],
                "diagnostics": f"Extracted {len(segments)} DOCX paragraph/table row(s).",
            },
        )
    except Exception:
        # Pure stdlib zipfile fallback
        with zipfile.ZipFile(str(path), "r") as zf:
            xml_bytes = zf.read("word/document.xml")
        root = ET.fromstring(xml_bytes)
        for p in root.iter():
            if p.tag.endswith("}p"):
                txt = normalize_whitespace("".join(p.itertext()))
                if txt:
                    segments.append({"page": None, "section_hint": "Document", "text": txt, "extraction_method": "docx_zip_xml"})
        return (
            segments,
            bib_meta,
            {
                "backend": "docx_zip_xml",
                "extraction_status": "ok" if segments else "empty_document",
                "page_count": None,
                "scanned_pages": [],
                "ocr_pages": [],
                "diagnostics": f"Extracted {len(segments)} DOCX XML paragraph(s).",
            },
        )


def _extract_json_doc(path: Path) -> Tuple[List[Dict[str, Any]], Dict[str, Any], Dict[str, Any]]:
    """Extract Harbor material.json / primary-material.json / inline case JSON preserving exact paragraph_id and page=None."""
    raw_data = read_json(path)
    bib_meta: Dict[str, Any] = {}
    segments: List[Dict[str, Any]] = []

    # Unwrap single-document wrappers like {"article": {...}} or {"material": {...}}
    data = raw_data
    if isinstance(raw_data, dict):
        for wrap_key in ("article", "paper", "material", "document", "record"):
            if isinstance(raw_data.get(wrap_key), dict) and not any(
                k in raw_data for k in ("sections", "paragraphs", "blocks", "passages", "text", "source_text")
            ):
                merged = dict(raw_data)
                merged.update(raw_data[wrap_key])
                data = merged
                break

    def _collect_meta_dict(m: Dict[str, Any]) -> None:
        for k_src, k_dst in [
            ("title", "title"),
            ("article_title", "title"),
            ("venue", "venue"),
            ("journal", "venue"),
            ("journal_title", "venue"),
            ("version", "version"),
            ("article_version", "version"),
            ("license", "license"),
            ("licence", "license"),
            ("rights", "license"),
        ]:
            val = m.get(k_src)
            if isinstance(val, str) and val.strip() and k_dst not in bib_meta:
                bib_meta[k_dst] = normalize_license_str(val) if k_dst == "license" else normalize_whitespace(val)

        if "authors" not in bib_meta:
            auths = _extract_authors_flexible(m.get("authors") or m.get("creators") or m.get("contributors"))
            if auths:
                bib_meta["authors"] = auths

        if "year" not in bib_meta:
            for yk in ("year", "pub_year", "publication_year", "published_year", "date", "pub_date", "publication_date"):
                yr = _extract_year_flexible(m.get(yk))
                if yr is not None:
                    bib_meta["year"] = yr
                    break

        if "identifier" not in bib_meta:
            for id_k in ("doi", "identifier", "pmcid", "pmc", "pmid", "arxiv_id"):
                val = m.get(id_k)
                if isinstance(val, str) and val.strip() and val.strip().lower() != NOT_REPORTED:
                    s = val.strip()
                    if id_k == "doi":
                        bib_meta["identifier"] = _clean_doi(s)
                    elif id_k == "pmid" and not s.lower().startswith("pmid:"):
                        bib_meta["identifier"] = f"PMID:{s}"
                    elif id_k in ("pmcid", "pmc") and not s.upper().startswith("PMC"):
                        bib_meta["identifier"] = f"PMC{s}"
                    elif id_k == "arxiv_id" and not s.lower().startswith("arxiv:"):
                        bib_meta["identifier"] = f"arXiv:{s}"
                    else:
                        bib_meta["identifier"] = _clean_doi(s)
                    break

    def _emit_para_item(item: Any, default_sec: str, default_sec_id: Optional[str] = None) -> None:
        if isinstance(item, str):
            ptxt = normalize_whitespace(item)
            if ptxt:
                seg: Dict[str, Any] = {
                    "page": None,
                    "section_hint": default_sec,
                    "text": ptxt,
                    "extraction_method": "json",
                }
                if default_sec_id:
                    seg["explicit_section_id"] = default_sec_id
                segments.append(seg)
        elif isinstance(item, dict):
            raw_txt = item.get("text") or item.get("content") or item.get("body") or item.get("passage") or ""
            if isinstance(raw_txt, list):
                raw_txt = " ".join(str(x) for x in raw_txt if x)
            ptxt = normalize_whitespace(str(raw_txt))
            if not ptxt:
                return
            sec_title = str(
                item.get("section_title") or item.get("section") or item.get("heading") or default_sec or "Body"
            )
            sec_id = item.get("section_id") or default_sec_id
            pid = item.get("paragraph_id") or item.get("para_id") or item.get("jats_id") or item.get("id")
            pg = _safe_int_page(item.get("page"))
            is_cap = bool(
                item.get("is_caption")
                or str(item.get("type") or item.get("role") or "").lower() in ("caption", "figure_caption", "table_caption")
            )
            seg = {
                "page": pg,
                "section_hint": sec_title,
                "text": ptxt,
                "extraction_method": "json",
                "is_caption": is_cap,
            }
            if isinstance(pid, str) and pid.strip():
                seg["explicit_paragraph_id"] = pid.strip()
            if isinstance(sec_id, str) and sec_id.strip():
                seg["explicit_section_id"] = sec_id.strip()
            segments.append(seg)

    def _walk_json_sections(sec_list: List[Any], parent_sec: str = "Body") -> None:
        for sec in sec_list:
            if not isinstance(sec, dict):
                _emit_para_item(sec, parent_sec)
                continue
            sec_name = str(sec.get("title") or sec.get("heading") or sec.get("section_title") or sec.get("name") or parent_sec)
            sec_id_val = sec.get("section_id") or sec.get("id")
            sec_id_str = sec_id_val.strip() if isinstance(sec_id_val, str) and sec_id_val.strip() else None

            emitted = False
            for p_key in ("paragraphs", "blocks", "passages", "chunks", "units", "items"):
                if isinstance(sec.get(p_key), list):
                    for p in sec[p_key]:
                        _emit_para_item(p, sec_name, sec_id_str)
                    emitted = True
            if not emitted and isinstance(sec.get("text") or sec.get("content"), str):
                raw_t = str(sec.get("text") or sec.get("content"))
                for para in re.split(r"\n\s*\n", raw_t):
                    _emit_para_item(para, sec_name, sec_id_str)
            for sub_key in ("subsections", "sections", "children"):
                if isinstance(sec.get(sub_key), list):
                    _walk_json_sections(sec[sub_key], parent_sec=sec_name)

    if isinstance(data, dict):
        # Collect metadata from top-level and nested metadata containers (never across files)
        _collect_meta_dict(data)
        for meta_k in ("metadata", "article_meta", "front", "bib", "bibliographic", "header"):
            if isinstance(data.get(meta_k), dict):
                _collect_meta_dict(data[meta_k])

        # 1. Abstract (string or list of strings/dicts)
        abs_val = data.get("abstract")
        if isinstance(abs_val, str) and abs_val.strip():
            segments.append({"page": None, "section_hint": "Abstract", "text": normalize_whitespace(abs_val), "extraction_method": "json"})
        elif isinstance(abs_val, list):
            for a_item in abs_val:
                _emit_para_item(a_item, "Abstract")

        # 2. Structured sections
        if isinstance(data.get("sections"), list) and data["sections"]:
            _walk_json_sections(data["sections"])

        # 3. Flat paragraph/passage/body lists
        for p_key in ("paragraphs", "blocks", "passages", "chunks", "body", "units"):
            pval = data.get(p_key)
            if isinstance(pval, list) and pval:
                for p in pval:
                    _emit_para_item(p, "Body")
                break
            elif isinstance(pval, dict) and isinstance(pval.get("sections"), list):
                _walk_json_sections(pval["sections"])
                break
            elif isinstance(pval, str) and pval.strip() and not segments:
                for para in re.split(r"\n\s*\n", pval):
                    _emit_para_item(para, "Body")
                break

        # 4. Figures / tables / captions arrays if present
        for ft_key, ft_label in [("figures", "Figures"), ("tables", "Tables"), ("captions", "Captions")]:
            ft_list = data.get(ft_key)
            if isinstance(ft_list, list):
                for idx_ft, ft in enumerate(ft_list, start=1):
                    if isinstance(ft, str) and ft.strip():
                        segments.append({"page": None, "section_hint": ft_label, "text": normalize_whitespace(ft), "extraction_method": "json", "is_caption": True})
                    elif isinstance(ft, dict):
                        lbl = str(ft.get("label") or ft.get("figure_id") or ft.get("table_id") or ft.get("id") or f"{ft_label[:-1]} {idx_ft}")
                        cap = normalize_whitespace(str(ft.get("caption") or ft.get("text") or ft.get("title") or ""))
                        if cap:
                            seg = {
                                "page": _safe_int_page(ft.get("page")),
                                "section_hint": ft_label,
                                "text": f"{lbl}: {cap}" if not cap.lower().startswith(lbl.lower()) else cap,
                                "extraction_method": "json",
                                "is_caption": True,
                            }
                            if isinstance(ft.get("id") or ft.get("paragraph_id"), str):
                                seg["explicit_paragraph_id"] = str(ft.get("paragraph_id") or ft.get("id")).strip()
                            segments.append(seg)
                        rows = ft.get("rows") or ft.get("data")
                        if isinstance(rows, list):
                            for ridx, row in enumerate(rows, start=1):
                                if isinstance(row, list):
                                    rtxt = " | ".join(normalize_whitespace(str(c)) for c in row if str(c).strip())
                                elif isinstance(row, dict):
                                    rtxt = "; ".join(f"{k}={normalize_whitespace(str(v))}" for k, v in row.items() if v not in (None, ""))
                                else:
                                    rtxt = normalize_whitespace(str(row))
                                if rtxt:
                                    segments.append(
                                        {"page": _safe_int_page(ft.get("page")), "section_hint": ft_label, "text": f"[{lbl} Row {ridx}] {rtxt}", "extraction_method": "json"}
                                    )

        # 5. Plain text fallback (text / full_text / source_text / passage / content)
        if not segments:
            for t_key in ("source_text", "full_text", "text", "passage", "content"):
                tval = data.get(t_key)
                if isinstance(tval, str) and tval.strip():
                    for para in re.split(r"\n\s*\n", tval):
                        _emit_para_item(para, "Body")
                    break
    elif isinstance(data, list):
        for idx, item in enumerate(data, start=1):
            _emit_para_item(item, f"Record {idx}" if isinstance(item, dict) and not item.get("section") else "Body")

    return (
        segments,
        bib_meta,
        {
            "backend": "json",
            "extraction_status": "ok" if segments else "empty_document",
            "page_count": None,
            "scanned_pages": [],
            "ocr_pages": [],
            "diagnostics": f"Parsed {len(segments)} JSON text segment(s).",
        },
    )


def _extract_csv_tsv(path: Path) -> Tuple[List[Dict[str, Any]], Dict[str, Any], Dict[str, Any]]:
    delim = "\t" if path.suffix.lower() == ".tsv" else ","
    segments: List[Dict[str, Any]] = []
    with path.open("r", encoding="utf-8", errors="replace", newline="") as handle:
        reader = csv.DictReader(handle, delimiter=delim)
        for idx, row in enumerate(reader, start=1):
            parts = [f"{k}={normalize_whitespace(str(v))}" for k, v in row.items() if k and v is not None and str(v).strip()]
            if parts:
                segments.append(
                    {
                        "page": None,
                        "section_hint": "Tabular Data",
                        "text": f"[Row {idx}] " + "; ".join(parts),
                        "extraction_method": "csv_tsv",
                    }
                )
    return (
        segments,
        {},
        {
            "backend": "csv_tsv",
            "extraction_status": "ok" if segments else "empty_document",
            "page_count": None,
            "scanned_pages": [],
            "ocr_pages": [],
            "diagnostics": f"Parsed {len(segments)} tabular row(s).",
        },
    )


def _finalize_provenance(
    doc_entry: Dict[str, Any],
    bib_meta: Dict[str, Any],
    segments: List[Dict[str, Any]],
) -> Tuple[Dict[str, Any], Dict[str, str]]:
    """Combine verified metadata from case.json, file metadata, and front matter — never hallucinating."""
    hint = doc_entry.get("case_bib_hint") or {}
    front_text = "\n".join(s["text"] for s in segments[:8])

    verification: Dict[str, str] = {}

    # Title
    if hint.get("title"):
        title = hint["title"]
        verification["title"] = "case_input"
    elif bib_meta.get("title"):
        title = bib_meta["title"]
        verification["title"] = "document_metadata"
    else:
        title = NOT_REPORTED
        verification["title"] = NOT_REPORTED

    # Authors
    if hint.get("authors"):
        authors: Any = hint["authors"]
        verification["authors"] = "case_input"
    elif bib_meta.get("authors"):
        authors = bib_meta["authors"]
        verification["authors"] = "document_metadata"
    else:
        authors = NOT_REPORTED
        verification["authors"] = NOT_REPORTED

    # Identifier (DOI / arXiv / PMID)
    identifier = NOT_REPORTED
    verification["identifier"] = NOT_REPORTED
    if hint.get("identifier"):
        identifier = hint["identifier"]
        verification["identifier"] = "case_input"
    elif bib_meta.get("identifier"):
        identifier = bib_meta["identifier"]
        verification["identifier"] = "document_metadata"
    else:
        doi_m = DOI_RE.search(front_text)
        arxiv_m = ARXIV_RE.search(front_text)
        pmid_m = PMID_RE.search(front_text)
        if doi_m:
            identifier = _clean_doi(doi_m.group(1))
            verification["identifier"] = "front_matter_regex"
        elif arxiv_m:
            identifier = re.sub(r"\s+", "", arxiv_m.group(1))
            verification["identifier"] = "front_matter_regex"
        elif pmid_m:
            identifier = re.sub(r"\s+", "", pmid_m.group(1))
            verification["identifier"] = "front_matter_regex"

    # Year (strictly verified from case hint, XML pub-date, or explicit copyright/publication context in front matter)
    year: Any = NOT_REPORTED
    verification["year"] = NOT_REPORTED
    if hint.get("year"):
        year = hint["year"]
        verification["year"] = "case_input"
    elif bib_meta.get("year"):
        year = bib_meta["year"]
        verification["year"] = "document_metadata"
    else:
        for seg in segments[:6]:
            sec_hint = str(seg.get("section_hint") or "").strip()
            if sec_hint and _BODY_SECTION_HINT_RE.match(sec_hint):
                continue
            seg_text = seg["text"]
            # Skip obvious body prose blocks in unhinted PDF/text streams (e.g., Abstract/Introduction paragraphs)
            if not sec_hint and _BODY_SECTION_HINT_RE.match(seg_text.strip()) and len(seg_text) > 120:
                continue
            if YEAR_CONTEXT_RE.search(seg_text):
                ym_ctx = _YEAR_NEAR_CONTEXT_RE.search(seg_text)
                if ym_ctx:
                    year = int(ym_ctx.group(1) or ym_ctx.group(2))
                    verification["year"] = "front_matter_context"
                    break
                ym = re.search(r"\b((?:19|20)\d{2})\b", seg_text)
                if ym:
                    year = int(ym.group(1))
                    verification["year"] = "front_matter_context"
                    break
        if year == NOT_REPORTED and bib_meta.get("metadata_year"):
            year = bib_meta["metadata_year"]
            verification["year"] = "pdf_creation_metadata"

    # Venue
    venue = hint.get("venue") or bib_meta.get("venue") or NOT_REPORTED
    verification["venue"] = "case_input" if hint.get("venue") else ("document_metadata" if bib_meta.get("venue") else NOT_REPORTED)

    # Version
    version = hint.get("version") or bib_meta.get("version") or NOT_REPORTED
    if version == NOT_REPORTED:
        vm = VERSION_RE.search(front_text)
        if vm:
            version = vm.group(1).strip()
            verification["version"] = "front_matter_regex"
        else:
            verification["version"] = NOT_REPORTED
    else:
        verification["version"] = "case_input" if hint.get("version") else "document_metadata"

    # License
    license_val = hint.get("license") or bib_meta.get("license") or NOT_REPORTED
    if license_val == NOT_REPORTED:
        tail_text = "\n".join(s["text"] for s in segments[-4:])
        lm = LICENSE_RE.search(front_text + "\n" + tail_text)
        if lm:
            license_val = normalize_license_str(lm.group(1).strip())
            verification["license"] = "document_text_regex"
        else:
            cc_norm = normalize_license_str(front_text + "\n" + tail_text)
            if cc_norm != normalize_whitespace(front_text + "\n" + tail_text):
                license_val = cc_norm
                verification["license"] = "document_url_regex"
            else:
                verification["license"] = NOT_REPORTED
    else:
        license_val = normalize_license_str(str(license_val))
        verification["license"] = "case_input" if hint.get("license") else "document_metadata"

    provenance = {
        "doc_id": doc_entry["doc_id"],
        "title": title,
        "authors": authors,
        "year": year,
        "identifier": identifier,
        "venue": venue,
        "version": version,
        "source_locator": doc_entry["rel_path"],
        "license": license_val,
        "source_sha256": doc_entry.get("sha256", ""),
    }
    if doc_entry.get("source_id"):
        provenance["source_id"] = doc_entry["source_id"]
    return provenance, verification


def extract_document(doc_entry: Dict[str, Any], enable_ocr: bool = False) -> Dict[str, Any]:
    """Extract and index one source document into paragraphs, sentences, and provenance."""
    fpath = Path(doc_entry["abs_path"])
    ext = doc_entry["ext"].lower()

    if not doc_entry.get("readable", True) or not fpath.exists():
        return {
            "doc_id": doc_entry["doc_id"],
            "source_locator": doc_entry["rel_path"],
            "extraction": {
                "backend": "none",
                "extraction_status": "unreadable_or_missing",
                "page_count": None,
                "scanned_pages": [],
                "ocr_pages": [],
                "garbled_ratio": 0.0,
                "diagnostics": "File missing or 0 bytes.",
            },
            "provenance": {
                "doc_id": doc_entry["doc_id"],
                "title": NOT_REPORTED,
                "authors": NOT_REPORTED,
                "year": NOT_REPORTED,
                "identifier": NOT_REPORTED,
                "venue": NOT_REPORTED,
                "version": NOT_REPORTED,
                "source_locator": doc_entry["rel_path"],
                "license": NOT_REPORTED,
                "source_sha256": doc_entry.get("sha256", ""),
            },
            "provenance_verification": {},
            "sections": [],
            "paragraphs": [],
        }

    try:
        if ext == ".pdf":
            try:
                segments, bib_meta, diag = _extract_pdf_pymupdf(fpath, enable_ocr=enable_ocr)
            except Exception:
                segments, bib_meta, diag = _extract_pdf_fallbacks(fpath)
        elif ext in (".xml", ".nxml", ".jats"):
            segments, bib_meta, diag = _extract_jats_xml(fpath)
        elif ext in (".html", ".htm"):
            segments, bib_meta, diag = _extract_html(fpath)
        elif ext == ".docx":
            segments, bib_meta, diag = _extract_docx(fpath)
        elif ext == ".json":
            segments, bib_meta, diag = _extract_json_doc(fpath)
        elif ext in (".csv", ".tsv"):
            segments, bib_meta, diag = _extract_csv_tsv(fpath)
        else:
            segments, bib_meta, diag = _extract_markdown_or_text(fpath)
    except Exception as exc:
        segments, bib_meta = [], {}
        diag = {
            "backend": "error",
            "extraction_status": "extraction_error",
            "page_count": None,
            "scanned_pages": [],
            "ocr_pages": [],
            "diagnostics": f"Extractor raised {type(exc).__name__}: {exc}",
        }

    full_joined = "\n".join(s["text"] for s in segments)
    garbled = _garbled_ratio(full_joined)
    diag["garbled_ratio"] = garbled
    if garbled > 0.25 and diag["extraction_status"] == "ok":
        diag["extraction_status"] = "garbled_text_layer"
        diag["diagnostics"] += f" High garbled character ratio ({garbled:.2%})."

    provenance, prov_verif = _finalize_provenance(doc_entry, bib_meta, segments)

    # Index paragraphs & sections
    paragraphs: List[Dict[str, Any]] = []
    sections_map: Dict[str, Dict[str, Any]] = {}
    section_order: List[str] = []

    current_sec_title = "Front Matter"
    sec_counter = 0
    current_sec_id = "sec_00_front_matter"
    sections_map[current_sec_id] = {
        "section_id": current_sec_id,
        "section_title": current_sec_title,
        "is_reference_section": False,
        "paragraph_ids": [],
    }
    section_order.append(current_sec_id)

    char_cursor = 0
    para_counter = 0
    used_pids: set[str] = set()
    for seg in segments:
        txt = normalize_whitespace(seg["text"])
        if not txt:
            continue

        # Detect heading change
        hint_sec = seg.get("section_hint")
        explicit_sec_id = seg.get("explicit_section_id")
        detected_h = _detect_heading(txt) if not hint_sec else None
        if detected_h and not CAPTION_RE.match(txt):
            sec_counter += 1
            current_sec_title = detected_h
            current_sec_id = f"sec_{sec_counter:02d}_{slugify_id(current_sec_title)}"
            if current_sec_id not in sections_map:
                sections_map[current_sec_id] = {
                    "section_id": current_sec_id,
                    "section_title": current_sec_title,
                    "is_reference_section": _is_reference_section(current_sec_title),
                    "paragraph_ids": [],
                }
                section_order.append(current_sec_id)
            continue

        if (hint_sec and hint_sec != current_sec_title) or (
            explicit_sec_id and explicit_sec_id != current_sec_id and explicit_sec_id not in sections_map
        ):
            sec_counter += 1
            if hint_sec:
                current_sec_title = hint_sec
            current_sec_id = (
                str(explicit_sec_id).strip()
                if isinstance(explicit_sec_id, str) and explicit_sec_id.strip()
                else f"sec_{sec_counter:02d}_{slugify_id(current_sec_title)}"
            )
            if current_sec_id not in sections_map:
                sections_map[current_sec_id] = {
                    "section_id": current_sec_id,
                    "section_title": current_sec_title,
                    "is_reference_section": _is_reference_section(current_sec_title),
                    "paragraph_ids": [],
                }
                section_order.append(current_sec_id)
        elif explicit_sec_id and explicit_sec_id in sections_map:
            current_sec_id = str(explicit_sec_id)
            current_sec_title = sections_map[current_sec_id]["section_title"]

        para_counter += 1
        explicit_pid = seg.get("explicit_paragraph_id")
        if isinstance(explicit_pid, str) and explicit_pid.strip() and explicit_pid.strip() not in used_pids:
            pid = explicit_pid.strip()
        else:
            pid = f"{doc_entry['doc_id']}_p{para_counter:03d}"
            while pid in used_pids:
                para_counter += 1
                pid = f"{doc_entry['doc_id']}_p{para_counter:03d}"
        used_pids.add(pid)

        sents_raw = split_sentences(txt)
        sent_objs = [
            {
                "sentence_id": f"{pid}_s{sidx:02d}",
                "text": stxt,
                "word_count": len(tokenize_words(stxt)),
            }
            for sidx, stxt in enumerate(sents_raw, start=1)
        ]

        is_caption = bool(seg.get("is_caption") or CAPTION_RE.match(txt))
        fig_refs = sorted(set(m.group(1) for m in FIG_REF_RE.finditer(txt)))
        tab_refs = sorted(set(m.group(1) for m in TAB_REF_RE.finditer(txt)))
        eq_refs = sorted(set(m.group(1) for m in EQ_REF_RE.finditer(txt)))
        cites = sorted(set(m.group(1) for m in CITE_MARKER_RE.finditer(txt)))
        nums = extract_numeric_tokens(txt)

        c_start = char_cursor
        c_end = char_cursor + len(txt)
        char_cursor = c_end + 2

        p_obj = {
            "paragraph_id": pid,
            "doc_id": doc_entry["doc_id"],
            "section_id": current_sec_id,
            "section_title": current_sec_title,
            "is_reference_section": sections_map[current_sec_id]["is_reference_section"],
            "page": _safe_int_page(seg.get("page")),  # int ONLY for paginated PDFs, else None
            "char_start": c_start,
            "char_end": c_end,
            "text": txt,
            "word_count": len(tokenize_words(txt)),
            "sentences": sent_objs,
            "is_caption": is_caption,
            "figures_referenced": fig_refs,
            "tables_referenced": tab_refs,
            "equations_referenced": eq_refs,
            "numbers": nums,
            "citation_markers": cites,
            "extraction_method": seg.get("extraction_method", diag["backend"]),
        }
        if isinstance(explicit_pid, str) and explicit_pid.strip():
            p_obj["source_paragraph_id"] = explicit_pid.strip()
        paragraphs.append(p_obj)
        sections_map[current_sec_id]["paragraph_ids"].append(pid)

    sections_list = [sections_map[sid] for sid in section_order if sections_map[sid]["paragraph_ids"]]
    doc_result: Dict[str, Any] = {
        "doc_id": doc_entry["doc_id"],
        "source_locator": doc_entry["rel_path"],
        "extraction": diag,
        "provenance": provenance,
        "provenance_verification": prov_verif,
        "sections": sections_list,
        "paragraphs": paragraphs,
    }
    if doc_entry.get("source_id"):
        doc_result["source_id"] = doc_entry["source_id"]
    return doc_result


def extract_all(work_dir: Path, enable_ocr: bool = False) -> Dict[str, Any]:
    """Run extraction across every document in manifest.json and write source_index.json + section files."""
    manifest_path = work_dir / "manifest.json"
    if not manifest_path.exists():
        raise FileNotFoundError(f"Missing {manifest_path}. Run case_bootstrap.py first.")
    manifest = read_json(manifest_path)

    sections_dir = ensure_dir(work_dir / "sections")
    docs_out: List[Dict[str, Any]] = []
    overview_lines: List[str] = [
        f"# Source Index Overview ({manifest['case_id']})",
        "",
        f"- Generated at: `{utc_now_iso()}`",
        f"- Documents discovered: `{len(manifest.get('documents', []))}`",
        "",
    ]

    for doc_entry in manifest.get("documents", []):
        extracted = extract_document(doc_entry, enable_ocr=enable_ocr)
        docs_out.append(extracted)
        prov = extracted["provenance"]
        ext_info = extracted["extraction"]

        overview_lines.extend(
            [
                f"## {extracted['doc_id']} — `{extracted['source_locator']}`",
                f"- **Extraction**: status=`{ext_info['extraction_status']}`, backend=`{ext_info['backend']}`, "
                f"pages=`{ext_info['page_count']}`, paragraphs=`{len(extracted['paragraphs'])}`, garbled=`{ext_info['garbled_ratio']}`",
                f"- **Title**: {prov['title']}",
                f"- **Authors**: {', '.join(prov['authors']) if isinstance(prov['authors'], list) else prov['authors']}",
                f"- **Year**: {prov['year']} | **Identifier**: `{prov['identifier']}` | **Version**: `{prov['version']}` | **License**: `{prov['license']}`",
                "",
            ]
        )

        # Write token-budgeted per-section reading files
        para_by_id = {p["paragraph_id"]: p for p in extracted["paragraphs"]}
        for sec in extracted["sections"]:
            safe_doc = slugify_id(extracted["doc_id"], max_len=36)
            safe_sec = slugify_id(sec["section_id"], max_len=40)
            sec_file = sections_dir / f"{safe_doc}_{safe_sec}.txt"
            lines = [f"# {extracted['doc_id']} | {sec['section_title']} ({sec['section_id']})", ""]
            for pid in sec["paragraph_ids"]:
                p = para_by_id[pid]
                pg_tag = f"p.{p['page']}" if p["page"] is not None else "unpaginated"
                cap_tag = " [CAPTION]" if p["is_caption"] else ""
                lines.append(f"[{pid} | {pg_tag}{cap_tag}] {p['text']}")
                lines.append("")
            write_text_atomic(sec_file, "\n".join(lines))
            overview_lines.append(
                f"  - `{sec['section_id']}` ({sec['section_title']}): {len(sec['paragraph_ids'])} para(s) -> `sections/{sec_file.name}`"
            )
        overview_lines.append("")

    source_index = {
        "schema_version": SCHEMA_VERSION,
        "case_id": manifest["case_id"],
        "extracted_at": utc_now_iso(),
        "documents": docs_out,
    }
    write_json_atomic(work_dir / "source_index.json", source_index)
    write_text_atomic(work_dir / "source_overview.md", "\n".join(overview_lines) + "\n")
    return source_index


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Extract and index scientific sources into source_index.json.")
    parser.add_argument("--work-dir", type=Path, default=Path("/app/work"), help="Working directory with manifest.json.")
    parser.add_argument("--ocr", action="store_true", help="Attempt OCR on scanned/image-only PDF pages if tesseract is available.")
    args = parser.parse_args(argv)

    idx = extract_all(args.work_dir, enable_ocr=args.ocr)
    total_paras = sum(len(d["paragraphs"]) for d in idx["documents"])
    print(f"[extract] case_id={idx['case_id']} docs={len(idx['documents'])} total_paragraphs={total_paras}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
