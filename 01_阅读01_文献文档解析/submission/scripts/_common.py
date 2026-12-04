#!/usr/bin/env python3
"""Shared utilities for the Literature Document Parsing skill.

Provides backend discovery, path resolution, atomic JSON I/O, Unicode/math
text normalization, garble/PUA detection, geometry helpers, and Harbor
contract preservation utilities.
"""

from __future__ import annotations

import copy
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple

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

# Common Symbol / Wingdings PUA bullet glyphs mapped to standard Unicode bullets
BULLET_PUA_MAP = {
    "\uf0b7": "•",
    "\uf0a7": "•",
    "\uf0d8": "•",
    "\uf0fc": "•",
    "\uf06e": "•",
    "\uf076": "•",
    "\uf0a8": "•",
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
                encoding="utf-8",
                errors="replace",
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
        "pymupdf": (getattr(pymupdf, "__version__", None) or "installed") if pymupdf else None,
        "pdfplumber": (getattr(pdfplumber, "__version__", None) or "installed") if pdfplumber else None,
        "pypdf": (getattr(pypdf, "__version__", None) or "installed") if pypdf else None,
        "PIL": (getattr(pil, "__version__", None) or "installed") if pil else None,
        "numpy": (getattr(numpy, "__version__", None) or "installed") if numpy else None,
        "pytesseract": (getattr(pytesseract, "__version__", None) or "installed") if pytesseract else None,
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


def safe_read_json(path: Optional[Path]) -> Tuple[Any, Optional[str]]:
    """Safely read a JSON file, returning (data, error_message) without raising."""
    if path is None or not path.is_file():
        return None, None
    try:
        return read_json(path), None
    except Exception as exc:
        return None, f"Failed to parse JSON {path.name}: {exc}"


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


def normalize_pua_bullets(text: str) -> str:
    """Normalize common Symbol/Wingdings PUA bullet glyphs to standard Unicode bullets."""
    if not text:
        return ""
    for src, dst in BULLET_PUA_MAP.items():
        if src in text:
            text = text.replace(src, dst)
    return text


def normalize_text(text: str, font_name: str = "") -> str:
    """Normalize ligatures, PUA bullets, spaces, and optional Symbol-font characters without fabricating text."""
    if not text:
        return ""
    text = normalize_pua_bullets(text)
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
    text = normalize_pua_bullets(text)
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


def _resolve_input_base_dirs(
    explicit_pdf: Optional[Path],
    case_path: Optional[Path],
) -> List[Path]:
    """Return candidate input directories without leaking /input into non-/input cases."""
    base_dirs: List[Path] = []
    seen: Set[str] = set()

    def _add(d: Path) -> None:
        try:
            rd = d.resolve()
        except Exception:
            rd = d
        key = str(rd)
        if rd.is_dir() and key not in seen:
            seen.add(key)
            base_dirs.append(rd)

    if case_path and (case_path.exists() or case_path.parent.is_dir()):
        _add(case_path.parent)
    if explicit_pdf and (explicit_pdf.exists() or explicit_pdf.parent.is_dir()):
        _add(explicit_pdf.parent)

    input_root = Path("/input")
    if input_root.is_dir():
        allow_input_scan = False
        if explicit_pdf is None and case_path is None:
            allow_input_scan = True
        elif case_path is not None:
            try:
                cp = case_path.resolve()
                ir = input_root.resolve()
                allow_input_scan = (cp.parent == ir or ir in cp.parents)
            except Exception:
                allow_input_scan = False
        if allow_input_scan:
            _add(input_root)
    return base_dirs


def discover_input_pdfs(
    explicit_pdf: Optional[Path],
    case_path: Optional[Path],
    case_data: Optional[Dict[str, Any]],
) -> List[Path]:
    """Find PDF files from explicit CLI path, case.json (excluding output_contract), or case directory."""
    candidates: List[Path] = []
    seen: Set[str] = set()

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
            rp = explicit_pdf.resolve()
            candidates.append(rp)
            seen.add(str(rp))

    base_dirs = _resolve_input_base_dirs(explicit_pdf, case_path)

    def walk_obj(obj: Any) -> None:
        if isinstance(obj, str):
            if obj.lower().endswith(".pdf"):
                p = Path(obj)
                if p.is_absolute():
                    add_if_pdf(p)
                else:
                    for bd in base_dirs:
                        add_if_pdf(bd / p)
        elif isinstance(obj, dict):
            for k, v in obj.items():
                if k == "output_contract":
                    continue
                walk_obj(v)
        elif isinstance(obj, list):
            for item in obj:
                walk_obj(item)

    if case_data:
        walk_obj(case_data)

    # Scan case directory for any PDFs not listed explicitly
    for bd in base_dirs:
        if bd.is_dir():
            for p in sorted(bd.rglob("*.pdf")):
                add_if_pdf(p)

    return candidates


NON_PDF_DOC_SUFFIXES = {".md", ".txt", ".xml", ".json", ".html", ".htm"}
_META_FILENAMES = {"case.json", "task.md", "result.json", "audit_report.json", "triage_report.json"}


def discover_non_pdf_inputs(
    case_path: Optional[Path],
    case_data: Optional[Dict[str, Any]],
    pdf_files: Sequence[Path],
) -> List[Path]:
    """Discover non-PDF literature documents (.md/.txt/.xml/.json/.html) excluding output_contract & meta files."""
    candidates: List[Path] = []
    seen: Set[str] = set()
    pdf_set = {str(p.resolve()) for p in pdf_files if p.exists()}
    case_resolved = str(case_path.resolve()) if case_path and case_path.exists() else None

    def add_if_doc(p: Path) -> None:
        try:
            rp = p.resolve()
        except Exception:
            rp = p
        s = str(rp)
        if (
            rp.is_file()
            and rp.suffix.lower() in NON_PDF_DOC_SUFFIXES
            and rp.name.lower() not in _META_FILENAMES
            and s != case_resolved
            and s not in pdf_set
            and s not in seen
        ):
            seen.add(s)
            candidates.append(rp)

    base_dirs = _resolve_input_base_dirs(None, case_path)

    def walk_obj(obj: Any) -> None:
        if isinstance(obj, str):
            low = obj.lower()
            if any(low.endswith(ext) for ext in NON_PDF_DOC_SUFFIXES):
                p = Path(obj)
                if p.is_absolute():
                    add_if_doc(p)
                else:
                    for bd in base_dirs:
                        add_if_doc(bd / p)
        elif isinstance(obj, dict):
            for k, v in obj.items():
                if k == "output_contract":
                    continue
                walk_obj(v)
        elif isinstance(obj, list):
            for item in obj:
                walk_obj(item)

    if case_data:
        walk_obj(case_data)
    for bd in base_dirs:
        if bd.is_dir():
            for fp in sorted(bd.iterdir()):
                add_if_doc(fp)
    return candidates


def extract_non_pdf_document(input_path: Path) -> Tuple[Dict[str, Any], Dict[str, Any], Dict[str, Any]]:
    """Lightweight extraction for non-PDF text/MD/JATS XML/JSON inputs with strict page=None."""
    ts = utc_now_iso()
    suffix = input_path.suffix.lower()
    raw_text = input_path.read_text(encoding="utf-8", errors="replace")

    title: Optional[str] = None
    authors: Optional[str] = None
    abstract: Optional[str] = None
    blocks: List[Dict[str, Any]] = []
    sections: List[Dict[str, Any]] = []
    tables: List[Dict[str, Any]] = []
    figure_captions: List[Dict[str, Any]] = []
    references: List[Dict[str, Any]] = []

    def _add_block(text: str, role: str = "body") -> Dict[str, Any]:
        bid = f"np_b{len(blocks) + 1}"
        norm = normalize_text(text).strip()
        blk = {
            "block_id": bid,
            "page_pdf_index": None,
            "printed_page_label": None,
            "band_index": 0,
            "column_index": 0,
            "is_spanning": True,
            "role": role,
            "bbox": None,
            "line_count": max(1, len(norm.splitlines())),
            "text": norm,
            "raw_text": text,
            "font_stats": {"avg_size": 10.0, "max_size": 10.0, "min_size": 10.0, "bold_ratio": 0.0, "italic_ratio": 0.0, "dominant_font": ""},
            "features": {
                "has_script": False,
                "has_math_symbols": bool(MATH_SYMBOL_RE.search(norm)),
                "has_greek": bool(GREEK_RE.search(norm)),
                "equation_number_hint": None,
                "garble": analyze_garble(norm),
            },
            "continued_from": None,
            "continued_to": None,
            "provenance": {"backend": f"non_pdf_{suffix.lstrip('.')}", "geometry_available": False, "status": "reported"},
        }
        blocks.append(blk)
        return blk

    def _start_sec(heading: str, level: int, bid: str, is_ref: bool = False) -> Dict[str, Any]:
        sec = {
            "section_id": f"sec_{len(sections) + 1}",
            "parent_id": None,
            "level": max(1, min(4, level)),
            "number": None,
            "heading": heading.strip(),
            "is_references": is_ref,
            "page_span": None,
            "start_anchor": {"page_pdf_index": None, "block_id": bid, "bbox": None},
            "block_ids": [],
        }
        sections.append(sec)
        return sec

    parse_error: Optional[str] = None
    if suffix == ".xml":
        try:
            root = ET.fromstring(raw_text)
        except Exception as exc:
            parse_error = f"Malformed XML input {input_path.name}: {exc}"
            root = None
        if root is not None:
            t_el = root.find(".//article-title")
            if t_el is not None:
                title = normalize_text("".join(t_el.itertext())).strip() or None
            author_names: List[str] = []
            for c in root.findall(".//contrib"):
                sn = c.findtext(".//surname") or ""
                gn = c.findtext(".//given-names") or ""
                nm = f"{gn} {sn}".strip()
                if nm:
                    author_names.append(nm)
            if author_names:
                authors = "; ".join(author_names)
            abs_el = root.find(".//abstract")
            if abs_el is not None:
                abstract = normalize_text(" ".join("".join(p.itertext()).strip() for p in abs_el.findall(".//p")) or "".join(abs_el.itertext())).strip() or None
            for sec_el in root.findall(".//body//sec"):
                h_el = sec_el.find("title")
                h_txt = normalize_text("".join(h_el.itertext())).strip() if h_el is not None else "Section"
                h_blk = _add_block(h_txt, role="heading")
                sec = _start_sec(h_txt, 1, h_blk["block_id"])
                for p_el in sec_el.findall("p"):
                    pt = normalize_text("".join(p_el.itertext())).strip()
                    if pt:
                        pb = _add_block(pt, role="body")
                        sec["block_ids"].append(pb["block_id"])
            for f_el in root.findall(".//fig"):
                cap = normalize_text("".join(f_el.itertext())).strip()
                if cap:
                    fb = _add_block(cap, role="figure_caption")
                    figure_captions.append({
                        "caption_id": f"fig_cap_{len(figure_captions) + 1}",
                        "figure_number": f_el.attrib.get("id"),
                        "page_pdf_index": None,
                        "printed_page_label": None,
                        "block_id": fb["block_id"],
                        "bbox": None,
                        "text": cap,
                    })
            for r_el in root.findall(".//ref-list//ref"):
                rt = normalize_text(" ".join("".join(r_el.itertext()).split())).strip()
                if rt:
                    rb = _add_block(rt, role="reference")
                    references.append({
                        "ref_id": f"ref_{len(references) + 1}",
                        "marker": r_el.attrib.get("id") or f"[{len(references) + 1}]",
                        "raw_text": rt,
                        "page_pdf_index": None,
                        "block_ids": [rb["block_id"]],
                        "bbox": None,
                    })
            if not blocks:
                plain = normalize_text(" ".join("".join(root.itertext()).split())).strip()
                if plain:
                    b0 = _add_block(plain, role="body")
                    s0 = _start_sec("Document Body", 1, b0["block_id"])
                    s0["block_ids"].append(b0["block_id"])
    elif suffix == ".json":
        try:
            jobj = json.loads(raw_text)
        except Exception as exc:
            parse_error = f"Malformed JSON input {input_path.name}: {exc}"
            jobj = None
        if isinstance(jobj, dict):
            title = jobj.get("title") if isinstance(jobj.get("title"), str) else None
            auth = jobj.get("authors")
            if isinstance(auth, list):
                authors = "; ".join(str(a) for a in auth if a)
            elif isinstance(auth, str):
                authors = auth
            abstract = jobj.get("abstract") if isinstance(jobj.get("abstract"), str) else None
            raw_secs = jobj.get("sections") if isinstance(jobj.get("sections"), list) else []
            for s_item in raw_secs:
                if isinstance(s_item, dict):
                    hd = str(s_item.get("heading") or s_item.get("title") or "Section")
                    hb = _add_block(hd, role="heading")
                    sec = _start_sec(hd, int(s_item.get("level", 1) or 1), hb["block_id"])
                    body_val = s_item.get("paragraphs") or s_item.get("content") or s_item.get("text") or ""
                    if isinstance(body_val, list):
                        for p in body_val:
                            pt = p.get("text", "") if isinstance(p, dict) else str(p)
                            if pt.strip():
                                pb = _add_block(pt.strip(), role="body")
                                sec["block_ids"].append(pb["block_id"])
                    elif isinstance(body_val, str) and body_val.strip():
                        pb = _add_block(body_val.strip(), role="body")
                        sec["block_ids"].append(pb["block_id"])
            if not blocks:
                fallback_txt = jobj.get("text") or jobj.get("content") or jobj.get("full_text")
                if isinstance(fallback_txt, str) and fallback_txt.strip():
                    b0 = _add_block(fallback_txt.strip(), role="body")
                    s0 = _start_sec("Document Body", 1, b0["block_id"])
                    s0["block_ids"].append(b0["block_id"])
        if not blocks and parse_error is None:
            b0 = _add_block(raw_text[:8000], role="body")
            s0 = _start_sec("Document Body", 1, b0["block_id"])
            s0["block_ids"].append(b0["block_id"])
    else:
        # Markdown / Plain text / HTML fallback
        text_body = re.sub(r"<[^>]+>", " ", raw_text) if suffix in (".html", ".htm") else raw_text
        cur_sec: Optional[Dict[str, Any]] = None
        para_buf: List[str] = []

        def _flush_para() -> None:
            nonlocal cur_sec
            if not para_buf:
                return
            pt = "\n".join(para_buf).strip()
            para_buf.clear()
            if not pt:
                return
            pb = _add_block(pt, role="body")
            if cur_sec is None:
                cur_sec = _start_sec("Document Body", 1, pb["block_id"])
            cur_sec["block_ids"].append(pb["block_id"])

        for ln in text_body.splitlines():
            s = ln.strip()
            m_h = re.match(r"^(#{1,4})\s+(.+)$", s)
            if m_h:
                _flush_para()
                lvl = len(m_h.group(1))
                hd = m_h.group(2).strip()
                if lvl == 1 and title is None:
                    title = hd
                    _add_block(hd, role="heading")
                else:
                    hb = _add_block(hd, role="heading")
                    is_ref = bool(re.match(r"^(?:references|bibliography|参考文献)\b", hd, re.IGNORECASE))
                    cur_sec = _start_sec(hd, max(1, lvl - 1), hb["block_id"], is_ref=is_ref)
            elif not s:
                _flush_para()
            else:
                para_buf.append(s)
        _flush_para()

    triage_doc = {
        "schema_version": "1.0.0",
        "created_at": ts,
        "pdf_path": str(input_path.resolve()),
        "pdf_name": input_path.name,
        "source_format": "non_pdf_text",
        "size_bytes": input_path.stat().st_size,
        "sha256": sha256_file(input_path),
        "readable": len(blocks) > 0 and parse_error is None,
        "encrypted": False,
        "needs_password": False,
        "error": parse_error or (None if blocks else f"No extractable text found in {input_path.name}"),
        "backend_used": f"non_pdf_{suffix.lstrip('.')}",
        "page_count": 0,
        "selected_pages": [],
        "pdf_metadata": {},
        "pages": [],
        "summary": {
            "document_class": "non_pdf_text",
            "classification_counts": {},
            "column_hypothesis_counts": {},
            "needs_ocr_pages": [],
            "garbled_pages": [],
            "large_document_mode": False,
            "ocr_available": False,
            "render_available": False,
        },
    }
    tables_doc = {
        "schema_version": "1.0.0",
        "created_at": ts,
        "pdf_path": str(input_path.resolve()),
        "backend_used": f"non_pdf_{suffix.lstrip('.')}",
        "error": None,
        "table_count": len(tables),
        "stitched_table_count": 0,
        "image_only_table_count": 0,
        "tables": tables,
        "stitched_tables": [],
    }
    parsed_doc = {
        "schema_version": "1.0.0",
        "created_at": ts,
        "source_pdf": {
            "name": input_path.name,
            "path": str(input_path.resolve()),
            "sha256": sha256_file(input_path),
            "source_format": "non_pdf_text",
            "page_count": 0,
            "document_class": "non_pdf_text",
            "backend_used": f"non_pdf_{suffix.lstrip('.')}",
            "body_font_size": None,
        },
        "metadata": {
            "title": title,
            "title_anchors": [],
            "authors": authors,
            "author_anchors": [],
            "affiliations": [],
            "abstract": abstract,
            "abstract_anchors": [],
            "keywords": [],
            "pdf_embedded_metadata": {},
        },
        "pages": [],
        "sections": sections,
        "blocks": blocks,
        "stitched_paragraphs": [],
        "tables": tables,
        "stitched_tables": [],
        "equations": [],
        "inline_math_index": [],
        "figure_captions": figure_captions,
        "table_captions": [],
        "footnotes": [],
        "running_elements": [],
        "references": references,
        "ocr_pages": [],
    }
    return triage_doc, parsed_doc, tables_doc


# ---------------------------------------------------------------------------
# Two-Tier Placeholder Detection & Harbor Output Contract Preservation
# ---------------------------------------------------------------------------

_BARE_SCHEMA_TYPE_TOKENS = {
    "string", "str", "number", "int", "integer", "float", "boolean", "bool",
    "object", "dict", "array", "list", "null", "none", "any", "date", "datetime",
    "uri", "url", "path",
}
_STRICT_SENTINEL_EXACT_RE = re.compile(
    r"^(?:tbd|todo|fixme|placeholder|unfilled|xxx|\?{2,}|\.{3,})$",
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
    r"^(?:[\[【(（]?\s*(?:请填写|待填写|待填|待补充|待补|待完善|待生成|待确认|请补充|请输入|请在此(?:填写|输入|补充)|此处填写|占位符|待定)"
    r"|[\[【(（]\s*(?:待填|待补|必填|填写处)\s*[\]】)）])"
)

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

_CANONICAL_PIPELINE_KEYS = {
    "case_id", "output_contract", "status", "case_status", "parse_status",
    "status_reason", "generated_at", "summary", "parsed_result",
    "document_structure", "verification", "audit_summary", "sources",
    "uncertainty", "missing_information", "change_records", "artifacts",
    "verification_passed", "verified", "passed", "audit_passed",
}
_PROTECTED_STATE_KEYS = {"case_id", "output_contract", "status", "case_status", "parse_status"}
_SCHEMA_META_KEYS = {
    "$schema", "$id", "type", "title", "description", "properties",
    "required", "additionalProperties", "definitions", "$defs",
}


def _is_strict_placeholder_value(val: Any) -> bool:
    """Tier-1 strict placeholder detector (uses any(...) on lists/dicts; 0 false positives on real prose)."""
    if val is None:
        return True
    if isinstance(val, bool):
        return False
    if isinstance(val, (int, float)):
        return False
    if isinstance(val, str):
        s = val.strip()
        if not s:
            return True
        if s.lower() in _BARE_SCHEMA_TYPE_TOKENS:
            return True
        if _STRICT_SENTINEL_EXACT_RE.fullmatch(s) or _STRICT_SENTINEL_PREFIX_RE.match(s):
            return True
        if _STRICT_ANGLE_PLACEHOLDER_RE.fullmatch(s) and not re.match(r"^<(?:https?://|urn:)", s, re.IGNORECASE):
            return True
        if _STRICT_MUSTACHE_RE.search(s):
            return True
        if _STRICT_PIPE_CHOICE_RE.fullmatch(s):
            return True
        if _STRICT_ZH_PROMPT_RE.match(s):
            return True
        return False
    if isinstance(val, list):
        return len(val) > 0 and any(_is_strict_placeholder_value(item) for item in val)
    if isinstance(val, dict):
        return len(val) > 0 and any(_is_strict_placeholder_value(v) for v in val.values())
    return False


def _is_placeholder_value(val: Any) -> bool:
    """Tier-2 template placeholder detector (used ONLY on case.json output_contract defaults)."""
    if _is_strict_placeholder_value(val):
        return True
    if isinstance(val, str):
        s = val.strip()
        if _TEMPLATE_EN_DESC_RE.match(s) or _TEMPLATE_EN_HINT_RE.search(s):
            return True
        if _TEMPLATE_ZH_DESC_RE.match(s) or _TEMPLATE_ZH_HINT_RE.search(s):
            return True
        return False
    if isinstance(val, list):
        return len(val) > 0 and any(_is_placeholder_value(item) for item in val)
    if isinstance(val, dict):
        return len(val) > 0 and any(_is_placeholder_value(v) for v in val.values())
    return False


def _extract_contract_specs(
    orig_contract: Any,
) -> Tuple[Dict[str, Any], Dict[str, Dict[str, Any]], Set[str], Dict[str, Any], bool]:
    """Parse dict, list-of-str, list-of-dict, or JSON Schema output_contract definitions.

    Returns: (defaults, specs, literal_keys, flat_meta_mirrors, is_schema_mode)
    """
    defaults: Dict[str, Any] = {}
    specs: Dict[str, Dict[str, Any]] = {}
    literal_keys: Set[str] = set()
    flat_meta_mirrors: Dict[str, Any] = {}
    is_schema_mode = False

    def _register_list_items(items: List[Any]) -> None:
        for item in items:
            if isinstance(item, str) and item.strip():
                fname = item.strip()
                if fname not in ("case_id", "output_contract"):
                    defaults.setdefault(fname, None)
                    specs.setdefault(fname, {"required": True, "type": None})
            elif isinstance(item, dict):
                fname = item.get("name") or item.get("field") or item.get("key") or item.get("id")
                if isinstance(fname, str) and fname.strip():
                    fname = fname.strip()
                    if fname in ("case_id", "output_contract"):
                        continue
                    is_req = bool(item.get("required", True))
                    if "const" in item:
                        dval = copy.deepcopy(item["const"])
                    elif "default" in item:
                        dval = copy.deepcopy(item["default"])
                    elif "value" in item:
                        dval = copy.deepcopy(item["value"])
                    else:
                        dval = None
                    defaults[fname] = dval
                    specs[fname] = {"required": is_req, "type": item.get("type")}
                    if dval is not None and not _is_placeholder_value(dval):
                        literal_keys.add(fname)

    if isinstance(orig_contract, list):
        _register_list_items(orig_contract)
        return defaults, specs, literal_keys, flat_meta_mirrors, False

    if isinstance(orig_contract, dict):
        if isinstance(orig_contract.get("properties"), dict):
            is_schema_mode = True
            props = orig_contract["properties"]
            req_raw = orig_contract.get("required")
            req_set = set(req_raw) if isinstance(req_raw, list) else set(props.keys())
            for fname, fschema in props.items():
                if fname in ("case_id", "output_contract"):
                    continue
                is_req = fname in req_set
                ftype = fschema.get("type") if isinstance(fschema, dict) else None
                dval = None
                if isinstance(fschema, dict) and "const" in fschema:
                    dval = copy.deepcopy(fschema["const"])
                elif isinstance(fschema, dict) and "default" in fschema:
                    dval = copy.deepcopy(fschema["default"])
                defaults[fname] = dval
                specs[fname] = {"required": is_req, "type": ftype}
                if dval is not None and not _is_placeholder_value(dval):
                    literal_keys.add(fname)
            if isinstance(req_raw, list):
                for fname in req_raw:
                    if isinstance(fname, str) and fname not in specs and fname not in ("case_id", "output_contract"):
                        defaults[fname] = None
                        specs[fname] = {"required": True, "type": None}
            return defaults, specs, literal_keys, flat_meta_mirrors, True

        # Flat dict contract (optionally containing required_fields / fields / required declarations)
        for k, v in orig_contract.items():
            if k in ("case_id", "output_contract"):
                continue
            if k in ("required_fields", "fields", "required"):
                flat_meta_mirrors[k] = copy.deepcopy(v)
                if isinstance(v, list):
                    _register_list_items(v)
                elif isinstance(v, dict):
                    for fk, fv in v.items():
                        if fk in ("case_id", "output_contract"):
                            continue
                        defaults[fk] = copy.deepcopy(fv)
                        specs[fk] = {"required": True, "type": None}
                        if fv is not None and not _is_placeholder_value(fv):
                            literal_keys.add(fk)
            else:
                defaults[k] = copy.deepcopy(v)
                specs[k] = {"required": True, "type": None}
                if v is not None and not _is_placeholder_value(v):
                    literal_keys.add(k)

    return defaults, specs, literal_keys, flat_meta_mirrors, is_schema_mode


def _check_nested_dict_leaks(actual: Dict[str, Any], default_dict: Dict[str, Any], prefix: str) -> List[Dict[str, Any]]:
    leaks: List[Dict[str, Any]] = []
    for sub_k, sub_def in default_dict.items():
        path = f"{prefix}.{sub_k}"
        if sub_k not in actual:
            leaks.append({"field": path, "reason": "missing_required_field", "value_preview": "None"})
            continue
        sub_val = actual[sub_k]
        if isinstance(sub_def, dict) and isinstance(sub_val, dict) and sub_def:
            if sub_val == sub_def and _is_placeholder_value(sub_def):
                leaks.append({"field": path, "reason": "unchanged_template_placeholder", "value_preview": str(sub_val)[:80]})
            else:
                leaks.extend(_check_nested_dict_leaks(sub_val, sub_def, path))
        elif (sub_def is not None and sub_val == sub_def and _is_placeholder_value(sub_def)) or _is_strict_placeholder_value(sub_val):
            reason = (
                "unchanged_template_placeholder"
                if (sub_def is not None and sub_val == sub_def and _is_placeholder_value(sub_def))
                else "strict_placeholder_value"
            )
            leaks.append({"field": path, "reason": reason, "value_preview": str(sub_val)[:80]})
    return leaks


def find_contract_placeholder_leaks(
    result: Dict[str, Any],
    orig_contract: Any,
) -> List[Dict[str, Any]]:
    """Two-tier contract placeholder leak detector with zero false positives on real prose."""
    if orig_contract is None:
        return []
    defaults, specs, _literal_keys, _meta, _is_schema = _extract_contract_specs(orig_contract)
    leaks: List[Dict[str, Any]] = []

    for key, spec in specs.items():
        is_req = bool(spec.get("required", True))
        if key not in result:
            if is_req:
                leaks.append({"field": key, "reason": "missing_required_field", "value_preview": "None"})
            continue

        val = result[key]
        default_val = defaults.get(key)

        if not is_req and val is None:
            continue

        # Canonical pipeline-owned structured objects may legitimately carry internal schema nulls (e.g. parent_id=None)
        if key in _CANONICAL_PIPELINE_KEYS:
            if val is None or (isinstance(val, str) and _is_strict_placeholder_value(val)):
                leaks.append({"field": key, "reason": "strict_placeholder_value", "value_preview": str(val)[:80]})
            continue

        if isinstance(default_val, dict) and isinstance(val, dict) and default_val:
            if val == default_val and _is_placeholder_value(default_val):
                leaks.append({"field": key, "reason": "unchanged_template_placeholder", "value_preview": str(val)[:80]})
            else:
                sub_leaks = _check_nested_dict_leaks(val, default_val, key)
                if sub_leaks:
                    leaks.extend(sub_leaks)
                elif _is_strict_placeholder_value(val):
                    leaks.append({"field": key, "reason": "strict_placeholder_value", "value_preview": str(val)[:80]})
            continue

        if isinstance(default_val, list) and default_val and isinstance(default_val[0], dict) and isinstance(val, list):
            if val == default_val and _is_placeholder_value(default_val):
                leaks.append({"field": key, "reason": "unchanged_template_placeholder", "value_preview": str(val)[:80]})
            else:
                for idx_el, elem in enumerate(val):
                    if isinstance(elem, dict):
                        leaks.extend(_check_nested_dict_leaks(elem, default_val[0], f"{key}[{idx_el}]"))
                    elif _is_strict_placeholder_value(elem):
                        leaks.append({"field": f"{key}[{idx_el}]", "reason": "strict_placeholder_value", "value_preview": str(elem)[:80]})
            continue

        if default_val is not None and val == default_val and _is_placeholder_value(default_val):
            leaks.append({"field": key, "reason": "unchanged_template_placeholder", "value_preview": str(val)[:80]})
        elif _is_strict_placeholder_value(val):
            leaks.append({"field": key, "reason": "strict_placeholder_value", "value_preview": str(val)[:80]})

    return leaks


def preserve_output_contract(
    case_data: Optional[Dict[str, Any]],
    payload: Dict[str, Any],
    contract_values: Optional[Dict[str, Any]] = None,
    existing_result: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Merge payload while preserving case_id, literal contract tokens, agent-filled values, and schema fidelity.

    - Supports dict, list-of-str, list-of-dict, JSON Schema properties/required, required_fields/fields.
    - Preserves literal constant tokens verbatim and never lets pipeline payload overwrite them.
    - Never treats template placeholders (TBD/TODO/string/a|b/<...>/待补充/template descriptions) as valid answers.
    - Preserves non-placeholder Agent-filled answers from existing_result (when case_id matches) and applies contract_values.
    """
    merged: Dict[str, Any] = {}
    case_data = case_data or {}
    contract_values = contract_values or {}

    target_case_id = case_data["case_id"] if "case_id" in case_data else payload.get("case_id", "unknown_case")
    merged["case_id"] = target_case_id

    # Filter existing_result to same case_id only (prevent cross-case contamination)
    valid_existing: Dict[str, Any] = {}
    if isinstance(existing_result, dict) and existing_result.get("case_id") == target_case_id:
        valid_existing = existing_result

    orig_contract = case_data.get("output_contract")
    defaults, specs, literal_keys, flat_meta_mirrors, is_schema_mode = _extract_contract_specs(orig_contract)

    if orig_contract is not None:
        merged["output_contract"] = copy.deepcopy(orig_contract)

    # 1) Mirror flat-dict meta declarations (e.g. required_fields, fields) for backward compatibility
    for mk, mv in flat_meta_mirrors.items():
        if mk not in merged:
            merged[mk] = copy.deepcopy(mv)

    # 2) Seed contract fields: preserve literal constants verbatim; leave placeholders unfilled (None)
    for fname, spec in specs.items():
        dval = defaults.get(fname)
        if fname in literal_keys:
            merged[fname] = copy.deepcopy(dval)
        elif spec.get("required", True):
            merged[fname] = None

    # 3) Inherit previously filled non-placeholder custom values from existing_result (same case_id)
    for k, prev_val in valid_existing.items():
        if k in _CANONICAL_PIPELINE_KEYS or k in flat_meta_mirrors or k in literal_keys:
            continue
        dval = defaults.get(k)
        is_leaked = (
            (dval is not None and prev_val == dval and _is_placeholder_value(dval))
            or _is_strict_placeholder_value(prev_val)
        )
        if not is_leaked:
            merged[k] = copy.deepcopy(prev_val)

    # 4) Overlay pipeline payload fields — NEVER overwriting literal constant contract tokens
    for k, v in payload.items():
        if k == "output_contract":
            continue
        if k == "case_id" and "case_id" in case_data:
            continue
        if k in literal_keys and k not in _PROTECTED_STATE_KEYS:
            continue
        merged[k] = v

    # 5) Exact canonical mirror for whitelisted structural keys if declared in contract and still unfilled
    doc_struct = payload.get("document_structure") if isinstance(payload.get("document_structure"), dict) else {}
    canonical_mirrors: Dict[str, Any] = {
        "title": doc_struct.get("title"),
        "authors": doc_struct.get("authors"),
        "abstract": doc_struct.get("abstract"),
        "sections": doc_struct.get("sections") if doc_struct.get("sections") else None,
        "tables": doc_struct.get("tables") if "tables" in doc_struct and payload.get("parsed_result") else None,
        "figures": doc_struct.get("figures") if "figures" in doc_struct and payload.get("parsed_result") else None,
        "equations": doc_struct.get("equations") if "equations" in doc_struct and payload.get("parsed_result") else None,
        "footnotes": doc_struct.get("footnotes") if "footnotes" in doc_struct and payload.get("parsed_result") else None,
    }
    for fname in specs:
        if fname in literal_keys or fname in contract_values:
            continue
        if fname in canonical_mirrors and canonical_mirrors[fname] is not None:
            cur = merged.get(fname)
            if cur is None or _is_strict_placeholder_value(cur):
                merged[fname] = copy.deepcopy(canonical_mirrors[fname])

    # 6) Apply explicit --contract-values overrides (agent-supplied real answers)
    for k, v in contract_values.items():
        if k == "output_contract":
            continue
        if k == "case_id" and "case_id" in case_data:
            continue
        merged[k] = copy.deepcopy(v)

    # 7) Re-guarantee original output_contract & case_id intact
    if orig_contract is not None:
        merged["output_contract"] = copy.deepcopy(orig_contract)
    if "case_id" in case_data:
        merged["case_id"] = case_data["case_id"]

    return merged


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
