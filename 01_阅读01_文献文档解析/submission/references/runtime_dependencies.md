# Runtime Dependencies & Multi-Backend Fallback Hierarchy

All scripts under `/skills/weekly-skill/scripts/` require only **Python 3.9+ standard library** to launch and automatically discover the strongest installed backends at runtime. No hardcoded OS paths or external network calls are used.

## 1. Backend Fallback Order

### PDF Text, Geometry & Layout Extraction (`pdf_triage.py`, `layout_extractor.py`)

| Priority | Backend | Type | Geometry / BBox | Fonts & Super/Subscripts | Vector Rules & Images | Notes |
| --- | --- | --- | --- | --- | --- | --- |
| 1 (Primary) | `pymupdf` (`import pymupdf`) | Python | Exact span bboxes | Full flags, size, origin baseline | `get_drawings()`, `get_image_info()` | Fastest & highest fidelity; compatible with PyMuPDF 1.23–2.0+ |
| 2 | `pdfplumber` | Python | Word bboxes | Font name & size | `page.lines` | Automatic fallback if PyMuPDF missing |
| 3 | `poppler` (`pdftohtml -xml` / `pdftotext -bbox-layout` + `pdfinfo`) | CLI | Line/word bboxes | Fontspec size & bold/italic | No vector rules | Cross-platform Linux/Windows CLI fallback |
| 4 (Degraded) | `pypdf` | Python | Unavailable (`null`) | Unavailable | Image count only | Emits explicit `backend_fallback` uncertainty item |

### Complex Table Extraction (`table_extractor.py`)

| Priority | Backend | Capabilities |
| --- | --- | --- |
| 1 (Primary) | `pymupdf` (`find_tables()` + custom booktabs rule-projection detector) | Ruled tables, stroke-column pruning, booktabs three-line tables, rowspan/colspan inference, raster table cropping |
| 2 | `pdfplumber` (`find_tables()`) | Ruled/stream table fallback |
| 3 | Graceful degradation | Reports `error` in `tables.json` without crashing pipeline |

### Page Rendering & OCR Fallback (`ocr_fallback.py`)

| Capability | Priority 1 | Priority 2 | Degraded Mode |
| --- | --- | --- | --- |
| High-DPI PNG Rendering (300 DPI) | `pymupdf` (`get_pixmap`) | `pdftoppm -png -r 300` | Marks `render_failed` honestly |
| Image Preprocessing | `Pillow` (`PIL`) + `numpy` (autocontrast, Otsu, 2-col split) | `Pillow` grayscale/autocontrast | Raw PNG passed to OCR |
| Optical Character Recognition | `tesseract` CLI (`--oem 3 --psm 6 tsv`) | `pytesseract` (`image_to_data`) | Saves 300-DPI PNG preview; marks `status: "image_only"`, `ocr_status: "ocr_unavailable"` |

## 2. Harbor Container Resource Alignment

Harbor evaluation containers expose `environment/resources.yaml` (checked automatically by `case_bootstrap.py`) with pinned tools including:
- `scientific-python` (`python3`, `numpy`, `scipy`, `pandas`, `pyyaml`, `pillow`)
- `pdf-text-tool` (`pymupdf` / `pdfplumber` / `pypdf` / `pdftotext` / `pdftohtml` / `pdfinfo`)
- `pdf-render-tool` (`pymupdf` / `pdftoppm`)
- `ocr-tool` (`tesseract` / `pytesseract`)

## 3. Bytecode & Read-Only Skill Directory Safety

Every Python script sets `sys.dont_write_bytecode = True` before importing local modules so executing `/skills/weekly-skill/scripts/*.py` never attempts to create `__pycache__` inside a read-only skill mount or pollute the submission directory.
