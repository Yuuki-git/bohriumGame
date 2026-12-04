#!/usr/bin/env python3
"""Step 6: Targeted OCR & High-DPI Page/Crop Render Fallback.

Processes scanned, hybrid low-text, and garbled-font pages (plus raster table crops):
- Renders at 300 DPI via pymupdf or pdftoppm
- Applies PIL + numpy preprocessing (grayscale, autocontrast, denoise, Otsu binarization)
- Detects 2-column vertical gutter on scanned images to OCR left/right columns separately
- Executes tesseract CLI (TSV mode for word-level confidence) or pytesseract
- Degrades gracefully when no OCR engine is installed: saves clean PNG renders/crops and
  emits honest status="image_only" / ocr_status="ocr_unavailable" (never fabricates text)
"""

from __future__ import annotations

import argparse
import csv
import io
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

from _common import (
    detect_backends,
    import_optional,
    import_pymupdf,
    normalize_text,
    safe_read_json,
    utc_now_iso,
    write_json_atomic,
)


def _render_page_png(pdf_path: Path, page_no: int, out_png: Path, dpi: int, backends: Dict[str, Any]) -> bool:
    out_png.parent.mkdir(parents=True, exist_ok=True)
    pymupdf = import_pymupdf()
    if pymupdf is not None:
        try:
            doc = pymupdf.open(str(pdf_path))
            try:
                if doc.needs_pass and not doc.authenticate(""):
                    return False
                page = doc[page_no - 1]
                pix = page.get_pixmap(dpi=dpi)
                pix.save(str(out_png))
                return out_png.is_file()
            finally:
                doc.close()
        except Exception:
            pass

    pdftoppm = backends["cli_tools"].get("pdftoppm")
    if pdftoppm:
        prefix = out_png.with_suffix("")
        proc = subprocess.run(
            [pdftoppm, "-png", "-r", str(dpi), "-f", str(page_no), "-l", str(page_no), "-singlefile", str(pdf_path), str(prefix)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=60,
            check=False,
        )
        if proc.returncode == 0 and out_png.is_file():
            return True
    return False


def _otsu_threshold(gray_arr: Any) -> int:
    """Compute Otsu threshold purely in numpy without OpenCV."""
    import numpy as np  # type: ignore

    hist, _ = np.histogram(gray_arr.ravel(), bins=256, range=(0, 256))
    total = gray_arr.size
    if total == 0:
        return 128
    sum_total = float(np.dot(np.arange(256), hist))
    sum_b = 0.0
    w_b = 0.0
    max_var = -1.0
    thresh = 128
    for i in range(256):
        w_b += hist[i]
        if w_b == 0:
            continue
        w_f = total - w_b
        if w_f == 0:
            break
        sum_b += i * hist[i]
        m_b = sum_b / w_b
        m_f = (sum_total - sum_b) / w_f
        var_between = w_b * w_f * (m_b - m_f) ** 2
        if var_between > max_var:
            max_var = var_between
            thresh = i
    return int(thresh)


def _preprocess_image_and_detect_split(src_png: Path, enhanced_png: Path) -> Dict[str, Any]:
    """Preprocess image for OCR and check for a clean central 2-column gutter."""
    pil_mod = import_optional("PIL")
    np_mod = import_optional("numpy")
    info: Dict[str, Any] = {
        "preprocessed": False,
        "enhanced_path": str(src_png),
        "split_x": None,
        "width_px": None,
        "height_px": None,
    }
    if pil_mod is None:
        return info

    from PIL import Image, ImageFilter, ImageOps  # type: ignore

    with Image.open(src_png) as img:
        w, h = img.size
        info["width_px"] = w
        info["height_px"] = h
        gray = ImageOps.grayscale(img)
        gray = ImageOps.autocontrast(gray, cutoff=1)
        gray = gray.filter(ImageFilter.SHARPEN)

        if np_mod is not None:
            arr = np_mod.array(gray)
            thr = _otsu_threshold(arr)
            # Keep soft binarization: pixels clearly dark stay dark, background turns white
            bin_arr = np_mod.where(arr > min(245, thr + 12), 255, arr).astype("uint8")
            out_img = Image.fromarray(bin_arr)

            # Vertical projection on middle 70% height to detect a clean 2-column whitespace gutter
            y0, y1 = int(h * 0.15), int(h * 0.85)
            ink = (bin_arr[y0:y1, :] < 200).astype("int32")
            col_ink = ink.sum(axis=0)
            mid_lo, mid_hi = int(w * 0.42), int(w * 0.58)
            if mid_hi > mid_lo:
                mid_slice = col_ink[mid_lo:mid_hi]
                min_ink = int(mid_slice.min())
                # Require near-zero ink band >= 1.5% of page width and substantial ink on both halves
                left_ink = int(col_ink[int(w * 0.10):mid_lo].sum())
                right_ink = int(col_ink[mid_hi:int(w * 0.90)].sum())
                zero_mask = mid_slice <= max(2, int((y1 - y0) * 0.005))
                if left_ink > 500 and right_ink > 500 and zero_mask.sum() >= max(12, int(w * 0.015)):
                    idxs = np_mod.where(zero_mask)[0]
                    info["split_x"] = int(mid_lo + int(idxs.mean()))
        else:
            out_img = gray

        enhanced_png.parent.mkdir(parents=True, exist_ok=True)
        out_img.save(str(enhanced_png))
        info["preprocessed"] = True
        info["enhanced_path"] = str(enhanced_png)
    return info


def _run_tesseract_tsv(image_path: Path, lang: str, tesseract_bin: Optional[str]) -> Dict[str, Any]:
    """Run Tesseract in TSV mode and return text + word-level confidence metrics."""
    if tesseract_bin:
        cmd = [tesseract_bin, str(image_path), "stdout", "-l", lang, "--oem", "3", "--psm", "6", "tsv"]
        proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120, check=False)
        if proc.returncode != 0 and "+" in lang:
            # Retry with eng only if secondary language pack missing
            cmd = [tesseract_bin, str(image_path), "stdout", "-l", "eng", "--oem", "3", "--psm", "6", "tsv"]
            proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120, check=False)
        if proc.returncode != 0:
            return {"ok": False, "error": (proc.stderr or proc.stdout).strip()[:300]}
        tsv_text = proc.stdout
        reader = csv.DictReader(io.StringIO(tsv_text), delimiter="\t")
        lines_map: Dict[Tuple[str, str, str], List[str]] = {}
        confs: List[float] = []
        word_count = 0
        for row in reader:
            txt = (row.get("text") or "").strip()
            conf_s = row.get("conf", "-1")
            try:
                conf = float(conf_s)
            except Exception:
                conf = -1.0
            if txt and conf >= 0:
                key = (row.get("block_num", "0"), row.get("par_num", "0"), row.get("line_num", "0"))
                lines_map.setdefault(key, []).append(txt)
                confs.append(conf)
                word_count += 1
        out_lines = [normalize_text(" ".join(ws)) for ws in lines_map.values() if ws]
        mean_conf = round(sum(confs) / len(confs), 2) if confs else 0.0
        return {
            "ok": True,
            "engine": "tesseract_cli",
            "text": "\n".join(out_lines),
            "word_count": word_count,
            "mean_confidence": mean_conf,
            "low_conf_word_ratio": round(sum(1 for c in confs if c < 65.0) / max(1, len(confs)), 4),
        }

    pytesseract = import_optional("pytesseract")
    pil_mod = import_optional("PIL")
    if pytesseract is not None and pil_mod is not None:
        from PIL import Image  # type: ignore

        try:
            with Image.open(image_path) as im:
                data = pytesseract.image_to_data(im, lang=lang, output_type=pytesseract.Output.DICT)
            lines_map2: Dict[Tuple[int, int, int], List[str]] = {}
            confs2: List[float] = []
            for i, txt in enumerate(data.get("text", [])):
                t = (txt or "").strip()
                try:
                    c = float(data["conf"][i])
                except Exception:
                    c = -1.0
                if t and c >= 0:
                    key = (int(data["block_num"][i]), int(data["par_num"][i]), int(data["line_num"][i]))
                    lines_map2.setdefault(key, []).append(t)
                    confs2.append(c)
            out_lines2 = [normalize_text(" ".join(ws)) for ws in lines_map2.values() if ws]
            mean_conf2 = round(sum(confs2) / len(confs2), 2) if confs2 else 0.0
            return {
                "ok": True,
                "engine": "pytesseract",
                "text": "\n".join(out_lines2),
                "word_count": len(confs2),
                "mean_confidence": mean_conf2,
                "low_conf_word_ratio": round(sum(1 for c in confs2 if c < 65.0) / max(1, len(confs2)), 4),
            }
        except Exception as exc:
            return {"ok": False, "error": str(exc)[:300]}

    return {"ok": False, "error": "ocr_unavailable"}


def run_ocr_fallback(
    pdf_path: Path,
    triage_path: Path,
    out_path: Path,
    crops_dir: Path,
    dpi: int = 300,
    lang: str = "eng",
    explicit_pages: Optional[List[int]] = None,
    enable_ocr: bool = True,
) -> Dict[str, Any]:
    ts = utc_now_iso()
    backends = detect_backends()
    loaded_triage, triage_err = safe_read_json(triage_path)
    triage = loaded_triage if isinstance(loaded_triage, dict) else {"readable": False, "error": triage_err or "Missing triage report."}
    crops_dir.mkdir(parents=True, exist_ok=True)

    if not triage.get("readable"):
        res = {
            "schema_version": "1.0.0",
            "created_at": ts,
            "ocr_available": backends["ocr_available"],
            "render_available": backends["render_available"],
            "pages_requested": [],
            "pages": [],
            "note": "Skipped OCR because PDF is unreadable or encrypted.",
        }
        write_json_atomic(out_path, res)
        return res

    if explicit_pages is not None:
        target_pages = sorted(set(explicit_pages))
    else:
        summary = triage.get("summary", {})
        target_pages = sorted(set(summary.get("needs_ocr_pages", []) + summary.get("garbled_pages", [])))

    # Pick language pack intelligently if Chinese + English traineddata available
    avail_langs = set(backends.get("tesseract_langs", []))
    effective_lang = lang
    if lang == "auto":
        if "chi_sim" in avail_langs and "eng" in avail_langs:
            effective_lang = "eng+chi_sim"
        else:
            effective_lang = "eng"

    tesseract_bin = backends["cli_tools"].get("tesseract")
    pages_out: List[Dict[str, Any]] = []

    for pno in target_pages:
        raw_png = crops_dir / f"page_{pno}_render_{dpi}dpi.png"
        enh_png = crops_dir / f"page_{pno}_ocr_prep.png"
        rendered = _render_page_png(pdf_path, pno, raw_png, dpi=dpi, backends=backends)

        if not rendered:
            pages_out.append({
                "page_pdf_index": pno,
                "status": "image_only",
                "ocr_status": "render_failed",
                "reason": "Failed to render PDF page to PNG.",
                "render_path": None,
                "mean_confidence": None,
                "text": "",
            })
            continue

        prep = _preprocess_image_and_detect_split(raw_png, enh_png)

        if not enable_ocr or not backends["ocr_available"]:
            pages_out.append({
                "page_pdf_index": pno,
                "status": "image_only",
                "ocr_status": "ocr_unavailable" if not backends["ocr_available"] else "ocr_disabled",
                "reason": (
                    "Tesseract/pytesseract not installed in current runtime; high-DPI page PNG rendered for manual or vision inspection."
                    if not backends["ocr_available"]
                    else "OCR disabled by CLI flag; page rendered to PNG."
                ),
                "render_path": str(raw_png),
                "enhanced_path": prep["enhanced_path"],
                "detected_column_split_x": prep["split_x"],
                "mean_confidence": None,
                "word_count": 0,
                "text": "",
            })
            continue

        # Run OCR — splitting into left/right column images if a clean 2-column gutter was detected
        if prep["split_x"] and import_optional("PIL") is not None:
            from PIL import Image  # type: ignore

            sx = prep["split_x"]
            left_png = crops_dir / f"page_{pno}_col0.png"
            right_png = crops_dir / f"page_{pno}_col1.png"
            with Image.open(prep["enhanced_path"]) as im:
                w, h = im.size
                im.crop((0, 0, sx, h)).save(str(left_png))
                im.crop((sx, 0, w, h)).save(str(right_png))
            r_left = _run_tesseract_tsv(left_png, effective_lang, tesseract_bin)
            r_right = _run_tesseract_tsv(right_png, effective_lang, tesseract_bin)
            if r_left.get("ok") and r_right.get("ok"):
                combined_txt = (r_left["text"].strip() + "\n\n" + r_right["text"].strip()).strip()
                w_tot = r_left["word_count"] + r_right["word_count"]
                m_conf = (
                    round(
                        (r_left["mean_confidence"] * r_left["word_count"] + r_right["mean_confidence"] * r_right["word_count"])
                        / max(1, w_tot),
                        2,
                    )
                    if w_tot > 0
                    else 0.0
                )
                ocr_res = {
                    "ok": True,
                    "engine": r_left["engine"] + "+2col_split",
                    "text": combined_txt,
                    "word_count": w_tot,
                    "mean_confidence": m_conf,
                }
            else:
                ocr_res = _run_tesseract_tsv(Path(prep["enhanced_path"]), effective_lang, tesseract_bin)
        else:
            ocr_res = _run_tesseract_tsv(Path(prep["enhanced_path"]), effective_lang, tesseract_bin)

        if not ocr_res.get("ok"):
            pages_out.append({
                "page_pdf_index": pno,
                "status": "image_only",
                "ocr_status": "ocr_error",
                "reason": ocr_res.get("error", "OCR execution failed"),
                "render_path": str(raw_png),
                "enhanced_path": prep["enhanced_path"],
                "mean_confidence": None,
                "word_count": 0,
                "text": "",
            })
        else:
            conf = float(ocr_res["mean_confidence"])
            wc = int(ocr_res["word_count"])
            if wc == 0:
                status = "image_only"
            elif conf >= 75.0:
                status = "reported"
            else:
                status = "ocr_low_confidence"
            pages_out.append({
                "page_pdf_index": pno,
                "status": status,
                "ocr_status": "completed",
                "engine": ocr_res["engine"],
                "render_path": str(raw_png),
                "enhanced_path": prep["enhanced_path"],
                "detected_column_split_x": prep["split_x"],
                "mean_confidence": conf,
                "word_count": wc,
                "text": ocr_res["text"],
            })

    result = {
        "schema_version": "1.0.0",
        "created_at": ts,
        "pdf_path": str(pdf_path.resolve()) if pdf_path.exists() else str(pdf_path),
        "ocr_available": backends["ocr_available"],
        "render_available": backends["render_available"],
        "dpi": dpi,
        "language": effective_lang,
        "pages_requested": target_pages,
        "pages": pages_out,
    }
    write_json_atomic(out_path, result)
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description="Run targeted OCR and high-DPI rendering fallback.")
    parser.add_argument("--pdf", required=True, help="Path to PDF file")
    parser.add_argument("--triage", required=True, help="Path to triage_report.json")
    parser.add_argument("--out", required=True, help="Output ocr_results.json path")
    parser.add_argument("--crops-dir", required=True, help="Directory for rendered PNGs")
    parser.add_argument("--dpi", type=int, default=300, help="Render DPI (default: 300)")
    parser.add_argument("--lang", default="auto", help="Tesseract language spec (default: auto)")
    parser.add_argument("--pages", default=None, help="Optional comma-separated explicit 1-based page list")
    parser.add_argument("--render-only", action="store_true", help="Render PNGs without running Tesseract")
    args = parser.parse_args()

    exp = [int(p.strip()) for p in args.pages.split(",") if p.strip()] if args.pages else None
    res = run_ocr_fallback(
        pdf_path=Path(args.pdf),
        triage_path=Path(args.triage),
        out_path=Path(args.out),
        crops_dir=Path(args.crops_dir),
        dpi=args.dpi,
        lang=args.lang,
        explicit_pages=exp,
        enable_ocr=not args.render_only,
    )
    print(f"[ocr] requested={res['pages_requested']} ocr_available={res['ocr_available']} processed={len(res['pages'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
