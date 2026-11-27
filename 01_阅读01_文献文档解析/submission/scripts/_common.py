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
    """Find PDF files from explicit CLI path, case.json references, or /input directory."""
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
    if Path("/input").is_dir():
        base_dirs.append(Path("/input"))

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
            for v in obj.values():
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


def preserve_output_contract(
    case_data: Optional[Dict[str, Any]],
    payload: Dict[str, Any],
) -> Dict[str, Any]:
    """Merge payload while preserving case_id and EVERY original output_contract field."""
    merged: Dict[str, Any] = {}
    case_data = case_data or {}

    # Preserve case_id
    if "case_id" in case_data:
        merged["case_id"] = case_data["case_id"]
    else:
        merged["case_id"] = payload.get("case_id", "unknown_case")

    # Preserve original output_contract intact
    orig_contract = case_data.get("output_contract")
    if orig_contract is not None:
        merged["output_contract"] = json.loads(json.dumps(orig_contract))
        # Also mirror any declared top-level contract keys without clobbering core keys
        if isinstance(orig_contract, dict):
            # 1) Direct key-value fields on output_contract itself
            for k, v in orig_contract.items():
                if k not in ("case_id", "output_contract") and k not in merged:
                    merged[k] = json.loads(json.dumps(v))
            # 2) Declared required_fields / fields lists or dicts
            for list_key in ("required_fields", "fields"):
                val = orig_contract.get(list_key)
                if isinstance(val, list):
                    for field_name in val:
                        if isinstance(field_name, str) and field_name not in merged:
                            merged[field_name] = None
                elif isinstance(val, dict):
                    for field_name, default_val in val.items():
                        if field_name not in merged:
                            merged[field_name] = json.loads(json.dumps(default_val))

    # Overlay pipeline payload fields
    for k, v in payload.items():
        if k == "output_contract":
            continue
        if k == "case_id" and "case_id" in case_data:
            continue
        merged[k] = v

    # Re-guarantee original output_contract object was never mutated or dropped
    if orig_contract is not None:
        merged["output_contract"] = json.loads(json.dumps(orig_contract))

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
