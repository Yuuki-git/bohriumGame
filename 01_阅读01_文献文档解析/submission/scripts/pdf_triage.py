#!/usr/bin/env python3
"""Step 2: PDF Triage & Per-Page Diagnostics.

Inspects encryption/permissions, corruption, page count, dimensions, text coverage,
vector/image density, PUA/CID garble ratio, and column layout hypothesis.
Classifies every page into:
  - born_digital
  - hybrid_needs_ocr
  - scanned_image_only
  - garbled_font
  - empty_or_blocked
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

from _common import (
    analyze_garble,
    bbox_area,
    detect_backends,
    import_optional,
    import_pymupdf,
    parse_page_spec,
    sha256_file,
    utc_now_iso,
    write_json_atomic,
)


def _estimate_columns_from_boxes(boxes: List[List[float]], page_width: float) -> str:
    """Quick column layout hypothesis from body text line bounding boxes."""
    if len(boxes) < 6 or page_width <= 0:
        return "single_column"
    mid = page_width / 2.0
    left_only = 0
    right_only = 0
    spanning = 0
    for b in boxes:
        x0, y0, x1, y1 = b
        w = x1 - x0
        if w < 15:
            continue
        if x1 <= mid + 8:
            left_only += 1
        elif x0 >= mid - 8:
            right_only += 1
        elif x0 < mid - 20 and x1 > mid + 20:
            spanning += 1
    if left_only >= 4 and right_only >= 4:
        if spanning >= 2:
            return "mixed_span_two_column"
        return "two_column"
    # Check 3-column hypothesis
    t1 = page_width / 3.0
    t2 = 2.0 * page_width / 3.0
    c1 = sum(1 for b in boxes if b[2] <= t1 + 10)
    c2 = sum(1 for b in boxes if b[0] >= t1 - 10 and b[2] <= t2 + 10)
    c3 = sum(1 for b in boxes if b[0] >= t2 - 10)
    if c1 >= 3 and c2 >= 3 and c3 >= 3:
        return "three_column"
    return "single_column"


def _classify_page(
    char_count: int,
    text_coverage: float,
    image_coverage: float,
    image_count: int,
    garble_info: Dict[str, Any],
) -> str:
    if garble_info["is_garbled"]:
        return "garbled_font"
    if char_count < 30 and (image_coverage >= 0.30 or image_count >= 1):
        return "scanned_image_only"
    if char_count < 15 and image_count == 0:
        return "empty_or_blocked"
    if char_count < 250 and image_coverage >= 0.45:
        return "hybrid_needs_ocr"
    return "born_digital"


def _triage_with_pymupdf(pdf_path: Path, page_spec: Optional[str]) -> Dict[str, Any]:
    pymupdf = import_pymupdf()
    try:
        doc = pymupdf.open(str(pdf_path))
    except Exception as exc:
        return {
            "readable": False,
            "encrypted": False,
            "needs_password": False,
            "error": f"PyMuPDF failed to open PDF: {exc}",
            "backend_used": "pymupdf",
            "page_count": 0,
            "pages": [],
        }

    try:
        is_encrypted = bool(getattr(doc, "is_encrypted", False))
        needs_pass = bool(getattr(doc, "needs_pass", False))
        if needs_pass:
            # Try empty password (some PDFs have owner-only permissions lock)
            auth_ok = False
            try:
                auth_ok = bool(doc.authenticate(""))
            except Exception:
                auth_ok = False
            if not auth_ok:
                return {
                    "readable": False,
                    "encrypted": True,
                    "needs_password": True,
                    "error": "PDF is password-encrypted and cannot be opened without user password.",
                    "backend_used": "pymupdf",
                    "page_count": len(doc) if hasattr(doc, "__len__") else 0,
                    "pages": [],
                }

        total_pages = len(doc)
        selected = parse_page_spec(page_spec, total_pages)
        metadata = doc.metadata or {}
        pages_out: List[Dict[str, Any]] = []

        for pno in selected:
            page = doc[pno - 1]
            rect = page.rect
            pw, ph = float(rect.width), float(rect.height)
            page_area = max(1.0, pw * ph)

            try:
                page_label = page.get_label() or None
            except Exception:
                page_label = None

            raw_dict = page.get_text("dict")
            all_text_parts: List[str] = []
            line_boxes: List[List[float]] = []
            text_area = 0.0
            fonts_seen = set()

            for blk in raw_dict.get("blocks", []):
                if blk.get("type") != 0:
                    continue
                for ln in blk.get("lines", []):
                    lb = ln.get("bbox")
                    if lb:
                        line_boxes.append([float(v) for v in lb])
                        text_area += bbox_area(lb)
                    for sp in ln.get("spans", []):
                        txt = sp.get("text", "")
                        if txt:
                            all_text_parts.append(txt)
                        if sp.get("font"):
                            fonts_seen.add(sp["font"])

            full_text = "\n".join(all_text_parts)
            char_count = len(re.sub(r"\s+", "", full_text))
            word_count = len(full_text.split())
            garble = analyze_garble(full_text)

            # Image coverage
            image_infos = page.get_image_info(xrefs=False) if hasattr(page, "get_image_info") else []
            image_area = 0.0
            for img in image_infos:
                ib = img.get("bbox")
                if ib:
                    image_area += bbox_area(ib)
            image_count = len(image_infos) if image_infos else len(page.get_images(full=False))
            image_cov = min(1.0, image_area / page_area)
            text_cov = min(1.0, text_area / page_area)

            drawings_count = 0
            try:
                drawings_count = len(page.get_drawings())
            except Exception:
                drawings_count = 0

            # Exclude extreme top/bottom 10% for column hypothesis
            body_boxes = [b for b in line_boxes if b[1] > ph * 0.10 and b[3] < ph * 0.90]
            col_hyp = _estimate_columns_from_boxes(body_boxes, pw)
            page_class = _classify_page(char_count, text_cov, image_cov, image_count, garble)

            pages_out.append({
                "page_pdf_index": pno,
                "printed_page_label": page_label,
                "width": round(pw, 2),
                "height": round(ph, 2),
                "rotation": int(getattr(page, "rotation", 0)),
                "char_count": char_count,
                "word_count": word_count,
                "text_coverage": round(text_cov, 4),
                "image_count": image_count,
                "image_coverage": round(image_cov, 4),
                "vector_drawing_count": drawings_count,
                "font_count": len(fonts_seen),
                "garble": garble,
                "column_hypothesis": col_hyp,
                "classification": page_class,
            })

        return {
            "readable": True,
            "encrypted": is_encrypted,
            "needs_password": False,
            "error": None,
            "backend_used": "pymupdf",
            "page_count": total_pages,
            "selected_pages": selected,
            "pdf_metadata": {k: v for k, v in metadata.items() if v},
            "pages": pages_out,
        }
    finally:
        doc.close()


def _triage_with_pypdf(pdf_path: Path, page_spec: Optional[str]) -> Dict[str, Any]:
    pypdf = import_optional("pypdf")
    if pypdf is None:
        return {
            "readable": False,
            "encrypted": False,
            "needs_password": False,
            "error": "Neither pymupdf nor pypdf is installed.",
            "backend_used": "none",
            "page_count": 0,
            "pages": [],
        }
    try:
        reader = pypdf.PdfReader(str(pdf_path))
    except Exception as exc:
        return {
            "readable": False,
            "encrypted": False,
            "needs_password": False,
            "error": f"pypdf failed to open PDF: {exc}",
            "backend_used": "pypdf",
            "page_count": 0,
            "pages": [],
        }

    is_encrypted = bool(reader.is_encrypted)
    if is_encrypted:
        try:
            res = reader.decrypt("")
            if not res:
                return {
                    "readable": False,
                    "encrypted": True,
                    "needs_password": True,
                    "error": "PDF is encrypted and requires a password.",
                    "backend_used": "pypdf",
                    "page_count": 0,
                    "pages": [],
                }
        except Exception as exc:
            return {
                "readable": False,
                "encrypted": True,
                "needs_password": True,
                "error": f"PDF is encrypted: {exc}",
                "backend_used": "pypdf",
                "page_count": 0,
                "pages": [],
            }

    total_pages = len(reader.pages)
    selected = parse_page_spec(page_spec, total_pages)
    pages_out: List[Dict[str, Any]] = []
    for pno in selected:
        pg = reader.pages[pno - 1]
        box = pg.mediabox
        pw, ph = float(box.width), float(box.height)
        try:
            txt = pg.extract_text() or ""
        except Exception:
            txt = ""
        char_count = len(re.sub(r"\s+", "", txt))
        garble = analyze_garble(txt)
        try:
            img_count = len(pg.images)
        except Exception:
            img_count = 0
        img_cov = 0.8 if (char_count < 30 and img_count > 0) else 0.0
        pclass = _classify_page(char_count, 0.2 if char_count >= 30 else 0.0, img_cov, img_count, garble)
        pages_out.append({
            "page_pdf_index": pno,
            "printed_page_label": None,
            "width": round(pw, 2),
            "height": round(ph, 2),
            "rotation": int(getattr(pg, "rotation", 0) or 0),
            "char_count": char_count,
            "word_count": len(txt.split()),
            "text_coverage": None,
            "image_count": img_count,
            "image_coverage": img_cov,
            "vector_drawing_count": None,
            "font_count": None,
            "garble": garble,
            "column_hypothesis": "unknown_pypdf_fallback",
            "classification": pclass,
        })

    return {
        "readable": True,
        "encrypted": is_encrypted,
        "needs_password": False,
        "error": None,
        "backend_used": "pypdf",
        "page_count": total_pages,
        "selected_pages": selected,
        "pdf_metadata": {},
        "pages": pages_out,
    }


def _triage_with_poppler(pdf_path: Path, page_spec: Optional[str], backends: Dict[str, Any]) -> Dict[str, Any]:
    pdfinfo_bin = backends["cli_tools"].get("pdfinfo")
    pdftotext_bin = backends["cli_tools"].get("pdftotext")
    if not pdfinfo_bin:
        return _triage_with_pypdf(pdf_path, page_spec)
    proc = subprocess.run([pdfinfo_bin, str(pdf_path)], capture_output=True, text=True, timeout=30, check=False)
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout).strip()
        is_enc = "password" in err.lower() or "encrypt" in err.lower()
        return {
            "readable": False,
            "encrypted": is_enc,
            "needs_password": is_enc,
            "error": f"pdfinfo error: {err}",
            "backend_used": "poppler",
            "page_count": 0,
            "pages": [],
        }
    m_pages = re.search(r"Pages:\s+(\d+)", proc.stdout)
    total_pages = int(m_pages.group(1)) if m_pages else 0
    m_size = re.search(r"Page size:\s+([\d.]+)\s+x\s+([\d.]+)", proc.stdout)
    pw = float(m_size.group(1)) if m_size else 595.0
    ph = float(m_size.group(2)) if m_size else 842.0
    selected = parse_page_spec(page_spec, total_pages)
    pages_out: List[Dict[str, Any]] = []
    for pno in selected:
        txt = ""
        if pdftotext_bin:
            p2 = subprocess.run(
                [pdftotext_bin, "-f", str(pno), "-l", str(pno), str(pdf_path), "-"],
                capture_output=True,
                text=True,
                timeout=30,
                check=False,
            )
            if p2.returncode == 0:
                txt = p2.stdout
        char_count = len(re.sub(r"\s+", "", txt))
        garble = analyze_garble(txt)
        pclass = "garbled_font" if garble["is_garbled"] else ("scanned_image_only" if char_count < 30 else "born_digital")
        pages_out.append({
            "page_pdf_index": pno,
            "printed_page_label": None,
            "width": round(pw, 2),
            "height": round(ph, 2),
            "rotation": 0,
            "char_count": char_count,
            "word_count": len(txt.split()),
            "text_coverage": None,
            "image_count": None,
            "image_coverage": None,
            "vector_drawing_count": None,
            "font_count": None,
            "garble": garble,
            "column_hypothesis": "unknown_poppler_triage",
            "classification": pclass,
        })
    return {
        "readable": True,
        "encrypted": False,
        "needs_password": False,
        "error": None,
        "backend_used": "poppler",
        "page_count": total_pages,
        "selected_pages": selected,
        "pdf_metadata": {},
        "pages": pages_out,
    }


def _extract_secondary_chars(
    pdf_path: Path,
    check_pages: List[int],
    primary_backend: str,
    backends: Dict[str, Any],
) -> Tuple[Optional[str], Optional[int], Optional[str]]:
    """Extract non-whitespace character count using a secondary local PDF text backend."""
    candidates: List[str] = []
    if primary_backend != "pymupdf" and backends["python_libs"].get("pymupdf"):
        candidates.append("pymupdf")
    if primary_backend != "poppler" and backends["cli_tools"].get("pdftotext"):
        candidates.append("pdftotext")
    if primary_backend != "pdfplumber" and backends["python_libs"].get("pdfplumber"):
        candidates.append("pdfplumber")
    if primary_backend != "pypdf" and backends["python_libs"].get("pypdf"):
        candidates.append("pypdf")

    if not candidates:
        return None, None, None

    last_err: Optional[str] = None
    for cand in candidates:
        try:
            if cand == "pymupdf":
                pymupdf = import_pymupdf()
                doc = pymupdf.open(str(pdf_path))
                try:
                    if doc.needs_pass and not doc.authenticate(""):
                        continue
                    parts = [doc[p - 1].get_text("text") or "" for p in check_pages if 1 <= p <= len(doc)]
                    return "pymupdf", len(re.sub(r"\s+", "", "".join(parts))), None
                finally:
                    doc.close()
            elif cand == "pdftotext":
                bin_path = backends["cli_tools"]["pdftotext"]
                is_contig = check_pages == list(range(check_pages[0], check_pages[-1] + 1))
                ranges = [(check_pages[0], check_pages[-1])] if is_contig else [(p, p) for p in check_pages]
                chunks: List[str] = []
                ok = True
                for p_lo, p_hi in ranges:
                    proc = subprocess.run(
                        [bin_path, "-enc", "UTF-8", "-f", str(p_lo), "-l", str(p_hi), str(pdf_path), "-"],
                        capture_output=True,
                        timeout=25,
                        check=False,
                    )
                    if proc.returncode != 0:
                        proc = subprocess.run(
                            [bin_path, "-f", str(p_lo), "-l", str(p_hi), str(pdf_path), "-"],
                            capture_output=True,
                            timeout=25,
                            check=False,
                        )
                    if proc.returncode != 0:
                        ok = False
                        last_err = proc.stderr.decode("utf-8", errors="replace").strip()[:200]
                        break
                    chunks.append(proc.stdout.decode("utf-8", errors="replace"))
                if ok:
                    return "pdftotext", len(re.sub(r"\s+", "", "".join(chunks))), None
            elif cand == "pdfplumber":
                pdfplumber = import_optional("pdfplumber")
                with pdfplumber.open(str(pdf_path)) as pdf:
                    parts = [
                        (pdf.pages[p - 1].extract_text() or "")
                        for p in check_pages
                        if 1 <= p <= len(pdf.pages)
                    ]
                    return "pdfplumber", len(re.sub(r"\s+", "", "".join(parts))), None
            elif cand == "pypdf":
                pypdf = import_optional("pypdf")
                reader = pypdf.PdfReader(str(pdf_path))
                if reader.is_encrypted and not reader.decrypt(""):
                    continue
                parts = [
                    (reader.pages[p - 1].extract_text() or "")
                    for p in check_pages
                    if 1 <= p <= len(reader.pages)
                ]
                return "pypdf", len(re.sub(r"\s+", "", "".join(parts))), None
        except Exception as exc:
            last_err = f"{cand}: {exc}"
            continue
    return None, None, last_err


def _run_cross_engine_sanity_check(
    pdf_path: Path,
    pages: List[Dict[str, Any]],
    primary_backend: str,
    doc_class: str,
    backends: Dict[str, Any],
) -> Dict[str, Any]:
    """Compare non-whitespace char count against a secondary local PDF backend on non-scanned PDFs."""
    if doc_class in ("scanned_image_only", "empty_document", "encrypted_blocked", "corrupted_or_unreadable"):
        return {
            "status": "skipped",
            "primary_backend": primary_backend,
            "secondary_backend": None,
            "primary_chars": 0,
            "secondary_chars": None,
            "ratio": None,
            "threshold": 0.90,
            "discrepancy": False,
            "detail": f"Cross-engine sanity check skipped for document_class={doc_class}.",
        }

    # Check up to first 10 non-scanned selected pages to keep check lightweight
    digital_pages = [
        p for p in pages
        if p.get("classification") not in ("scanned_image_only", "empty_or_blocked")
    ][:10]
    if not digital_pages:
        return {
            "status": "skipped",
            "primary_backend": primary_backend,
            "secondary_backend": None,
            "primary_chars": 0,
            "secondary_chars": None,
            "ratio": None,
            "threshold": 0.90,
            "discrepancy": False,
            "detail": "No non-scanned pages available for cross-engine sanity check.",
        }

    check_page_nums = [int(p["page_pdf_index"]) for p in digital_pages]
    primary_chars = sum(int(p.get("char_count") or 0) for p in digital_pages)
    if primary_chars < 40:
        return {
            "status": "skipped",
            "primary_backend": primary_backend,
            "secondary_backend": None,
            "primary_chars": primary_chars,
            "secondary_chars": None,
            "ratio": None,
            "threshold": 0.90,
            "discrepancy": False,
            "detail": f"Skipped cross-engine sanity check due to low digital text ({primary_chars} chars).",
        }

    sec_name, sec_chars, sec_err = _extract_secondary_chars(pdf_path, check_page_nums, primary_backend, backends)
    if sec_name is None or sec_chars is None:
        note = f"single_backend_only: only {primary_backend} succeeded"
        if sec_err:
            note += f" (secondary error: {sec_err})"
        return {
            "status": "single_backend_only",
            "primary_backend": primary_backend,
            "secondary_backend": None,
            "primary_chars": primary_chars,
            "secondary_chars": None,
            "pages_checked": check_page_nums,
            "ratio": None,
            "threshold": 0.90,
            "discrepancy": False,
            "detail": note + ".",
        }

    max_c = max(primary_chars, sec_chars)
    min_c = min(primary_chars, sec_chars)
    ratio = round(min_c / max_c, 4) if max_c > 0 else 1.0
    discrepancy = ratio < 0.90
    status = "cross_engine_discrepancy" if discrepancy else "ok"
    return {
        "status": status,
        "primary_backend": primary_backend,
        "secondary_backend": sec_name,
        "primary_chars": primary_chars,
        "secondary_chars": sec_chars,
        "pages_checked": check_page_nums,
        "ratio": ratio,
        "threshold": 0.90,
        "discrepancy": discrepancy,
        "detail": (
            f"{status}: {primary_backend}={primary_chars} vs {sec_name}={sec_chars} "
            f"non-whitespace chars across {len(check_page_nums)} page(s) (ratio={ratio:.4f}, threshold=0.90)."
        ),
    }


def run_triage(
    pdf_path: Path,
    out_path: Path,
    page_spec: Optional[str] = None,
    force_backend: str = "auto",
) -> Dict[str, Any]:
    ts = utc_now_iso()
    backends = detect_backends()

    if not pdf_path.is_file():
        report = {
            "schema_version": "1.0.0",
            "created_at": ts,
            "pdf_path": str(pdf_path),
            "readable": False,
            "encrypted": False,
            "needs_password": False,
            "error": f"File not found: {pdf_path}",
            "backend_used": "none",
            "page_count": 0,
            "pages": [],
            "summary": {"document_class": "unreadable_or_missing"},
        }
        write_json_atomic(out_path, report)
        return report

    if force_backend == "pymupdf" or (force_backend == "auto" and backends["python_libs"]["pymupdf"]):
        raw = _triage_with_pymupdf(pdf_path, page_spec)
    elif force_backend == "poppler" or (force_backend == "auto" and backends["cli_tools"]["pdfinfo"]):
        raw = _triage_with_poppler(pdf_path, page_spec, backends)
    else:
        raw = _triage_with_pypdf(pdf_path, page_spec)

    pages = raw.get("pages", [])
    counts: Dict[str, int] = {}
    ocr_pages: List[int] = []
    garbled_pages: List[int] = []
    col_counts: Dict[str, int] = {}

    for p in pages:
        cls = p["classification"]
        counts[cls] = counts.get(cls, 0) + 1
        if cls in ("scanned_image_only", "hybrid_needs_ocr"):
            ocr_pages.append(p["page_pdf_index"])
        if cls == "garbled_font":
            garbled_pages.append(p["page_pdf_index"])
        ch = p.get("column_hypothesis", "unknown")
        col_counts[ch] = col_counts.get(ch, 0) + 1

    if not raw.get("readable"):
        doc_class = "encrypted_blocked" if raw.get("needs_password") else "corrupted_or_unreadable"
    elif len(pages) == 0:
        doc_class = "empty_document"
    elif counts.get("scanned_image_only", 0) == len(pages):
        doc_class = "scanned_image_only"
    elif counts.get("garbled_font", 0) >= max(1, len(pages) // 2):
        doc_class = "garbled_font"
    elif ocr_pages or garbled_pages:
        doc_class = "mixed_digital_and_ocr"
    else:
        doc_class = "born_digital"

    cross_engine = _run_cross_engine_sanity_check(
        pdf_path=pdf_path,
        pages=pages,
        primary_backend=str(raw.get("backend_used") or "none"),
        doc_class=doc_class,
        backends=backends,
    ) if raw.get("readable") else {
        "status": "skipped",
        "primary_backend": str(raw.get("backend_used") or "none"),
        "secondary_backend": None,
        "primary_chars": 0,
        "secondary_chars": None,
        "ratio": None,
        "threshold": 0.90,
        "discrepancy": False,
        "detail": "Skipped cross-engine sanity check because PDF is unreadable.",
    }

    report = {
        "schema_version": "1.0.0",
        "created_at": ts,
        "pdf_path": str(pdf_path.resolve()),
        "pdf_name": pdf_path.name,
        "size_bytes": pdf_path.stat().st_size,
        "sha256": sha256_file(pdf_path),
        **raw,
        "cross_engine_sanity": cross_engine,
        "summary": {
            "document_class": doc_class,
            "classification_counts": counts,
            "column_hypothesis_counts": col_counts,
            "needs_ocr_pages": sorted(set(ocr_pages)),
            "garbled_pages": sorted(set(garbled_pages)),
            "large_document_mode": raw.get("page_count", 0) > 40,
            "ocr_available": backends["ocr_available"],
            "render_available": backends["render_available"],
            "cross_engine_status": cross_engine["status"],
            "cross_engine_ratio": cross_engine["ratio"],
        },
    }
    write_json_atomic(out_path, report)
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="Triage PDF pages for layout, garble, and OCR needs.")
    parser.add_argument("--pdf", required=True, help="Path to PDF file")
    parser.add_argument("--out", required=True, help="Output triage JSON path")
    parser.add_argument("--pages", default=None, help="Optional 1-based page range, e.g. 1-5,8")
    parser.add_argument("--force-backend", default="auto", choices=["auto", "pymupdf", "poppler", "pypdf"])
    args = parser.parse_args()

    rep = run_triage(Path(args.pdf), Path(args.out), page_spec=args.pages, force_backend=args.force_backend)
    print(
        f"[triage] readable={rep['readable']} pages={rep['page_count']} "
        f"class={rep['summary']['document_class']} ocr_pages={rep['summary'].get('needs_ocr_pages', [])}"
    )
    return 0 if rep["readable"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
