#!/usr/bin/env python3
"""Deterministic intake, asset verification, and literal table extractor for scientific figure cases.

Run with:
  PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/intake_figure_case.py \
      --input-dir /input --work-dir /app/work [--bootstrap-output /app/output/result.json]

Pure Python standard library with optional PIL.Image for richer image metadata/decode checks.
Never writes bytecode, never follows symlinks, never fabricates missing pixels or zero-fills cells.
"""

import sys

sys.dont_write_bytecode = True

import argparse
import hashlib
import json
import os
import re
import struct
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

try:
    from PIL import Image as PILImage  # type: ignore
except Exception:
    PILImage = None


IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".webp", ".bmp", ".gif", ".svg"}
TABLE_DATA_EXTS = {".csv", ".tsv", ".xlsx", ".xls"}
XML_HTML_EXTS = {".xml", ".html", ".htm", ".xhtml"}

MISSING_CELL_TOKENS = {
    "", "-", "--", "---", "—", "–", "−", "na", "n/a", "n.a.", "nd", "n.d.",
    "nr", "n.r.", "none", "null", "nan", "not reported", "not available",
    "unreported", "missing", "absent", "nil", "n/r", "n/d", "...", "…",
}

NUMERIC_TOKEN_RE = re.compile(
    r"(?<![A-Za-z0-9_])[-+]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?:[eE][-+]?\d+)?%?"
)

UNIT_BRACKET_RE = re.compile(
    r"(?:\(([^()]{1,32})\)|\[([^\[\]]{1,32})\]|/\s*([A-Za-z°µμΩ%][A-Za-z0-9°µμΩ%^*/·\-\.]{0,18}))"
)

KNOWN_UNIT_HINTS = {
    "mm", "cm", "m", "km", "um", "µm", "μm", "nm", "pm", "in", "inch",
    "pa", "kpa", "mpa", "gpa", "bar", "atm", "psi", "torr",
    "n", "kn", "mn", "gf", "kgf", "lbf",
    "g", "mg", "ug", "µg", "μg", "kg", "ng", "wt%", "at%", "vol%", "%",
    "s", "ms", "us", "µs", "μs", "ns", "min", "h", "hr", "hrs", "d", "day", "days",
    "k", "°c", "c", "°f", "f",
    "v", "mv", "kv", "a", "ma", "ua", "µa", "μa", "w", "mw", "kw", "j", "kj", "mj",
    "ev", "kev", "mev", "hz", "khz", "mhz", "ghz", "ohm", "ω", "Ω",
    "l", "ml", "ul", "µl", "μl", "mol", "mmol", "umol", "m/s", "mm/s", "mm/min",
    "g/cm3", "g/cm^3", "kg/m3", "kg/m^3", "mol/l", "mg/ml", "ug/ml", "rpm", "deg", "°", "rad",
}

FIG_SINGLE_RE = re.compile(
    r"\b(?:(?:Supplementary|Extended\s+Data)\s+)?(?:Figs?\.?|Figures?)\s*(S?\d+)([A-Za-z]?)\b"
    r"|\b(S\d+)\s*Fig\.?\b"
    r"|(?:附图|图)\s*(S?\d+)([A-Za-z]?)",
    re.IGNORECASE,
)

FIG_RANGE_RE = re.compile(
    r"\b(?:Figs?\.?|Figures?)\s*(\d+)\s*[-–—]\s*(\d+)\b",
    re.IGNORECASE,
)

FIG_PAIR_RE = re.compile(
    r"\b(?:Figs?\.?|Figures?)\s*(\d+)\s*(?:and|&|,)\s*(\d+)\b",
    re.IGNORECASE,
)

FIG_CAPTION_START_RE = re.compile(
    r"^\s*(?:(?:Supplementary|Extended\s+Data)\s+)?(?:Fig(?:ure)?\.?\s*S?\d+|S\d+\s*Fig\.?|(?:附图|图)\s*S?\d+)\s*[\.:：\-\s]",
    re.IGNORECASE,
)

TABLE_LABEL_RE = re.compile(
    r"\b(?:(?:Supplementary|Extended\s+Data)\s+)?Table\s*(S?\d+|[IVXLCDM]+)\b"
    r"|\b(S\d+)\s*Table\b"
    r"|(?:附表|表)\s*(S?\d+)",
    re.IGNORECASE,
)

TABLE_CAPTION_START_RE = re.compile(
    r"^\s*(?:(?:Supplementary|Extended\s+Data)\s+)?(?:Table\s*(?:S?\d+|[IVXLCDM]+)|S\d+\s*Table|(?:附表|表)\s*S?\d+)\s*[\.:：\-\s]",
    re.IGNORECASE,
)

FILENAME_FIG_RE = re.compile(
    r"(?:fig(?:ure)?|img|plate)[_\-\s]*(s?\d+)([a-z]?)(?![a-z0-9])"
    r"|(?<![a-z0-9])(s\d+)[_\-\s]*fig(?![a-z0-9])",
    re.IGNORECASE,
)

FOOTNOTE_LINE_RE = re.compile(
    r"^\s*(?:\*+|†+|‡+|§+|¶+|[a-f]\s*[\)\.]|Note[s]?\s*:|Abbreviation[s]?\s*:|注\s*[:：])",
    re.IGNORECASE,
)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def rel_posix(path: Path, root: Path) -> str:
    return path.relative_to(root).as_posix()


def normalize_cell_missing(raw: Any) -> Tuple[str, bool]:
    if raw is None:
        return "", True
    s = str(raw).strip()
    low = s.lower()
    if low in MISSING_CELL_TOKENS:
        return s, True
    if re.fullmatch(r"[-–—−]+", s):
        return s, True
    return s, False


def parse_numeric_value(raw: str) -> Optional[float]:
    s = raw.strip()
    is_pct = s.endswith("%")
    core = s[:-1] if is_pct else s
    core = core.replace(",", "")
    try:
        return float(core)
    except ValueError:
        return None


def extract_numeric_tokens(text: str) -> List[Dict[str, Any]]:
    tokens: List[Dict[str, Any]] = []
    for m in NUMERIC_TOKEN_RE.finditer(text):
        raw = m.group(0)
        start, end = m.start(), m.end()
        # Skip tokens embedded in hyphenated IDs like C01-P003 or DOI prefixes
        prev_ch = text[start - 1] if start > 0 else ""
        next_ch = text[end] if end < len(text) else ""
        if prev_ch in ("/",) and next_ch in (".", "/"):
            continue
        fval = parse_numeric_value(raw)
        if fval is None:
            continue
        tokens.append({
            "raw": raw,
            "float_value": fval,
            "is_percent": raw.endswith("%"),
        })
    return tokens


def extract_unit_annotations(text: str) -> List[str]:
    found: List[str] = []
    seen: Set[str] = set()
    for m in UNIT_BRACKET_RE.finditer(text):
        cand = (m.group(1) or m.group(2) or m.group(3) or "").strip()
        if not cand or len(cand) > 32:
            continue
        low = cand.lower().replace(" ", "")
        # Accept known unit tokens or compound units with slash/power/symbol
        is_unit = (
            low in KNOWN_UNIT_HINTS
            or any(sym in cand for sym in ("%", "°", "µ", "μ", "Ω", "^", "·", "/"))
            or any(part in KNOWN_UNIT_HINTS for part in re.split(r"[\s/·\*\-]+", low) if part)
        )
        if is_unit and cand not in seen:
            seen.add(cand)
            found.append(cand)
    return found


def inspect_image_stdlib(path: Path) -> Dict[str, Any]:
    """Pure-stdlib image header reader (fallback when PIL is unavailable)."""
    info: Dict[str, Any] = {
        "inspector_backend": "stdlib_header",
        "format": None,
        "width": None,
        "height": None,
        "mode": None,
        "dpi": None,
        "n_frames": 1,
        "pixel_decode_ok": None,
        "header_valid": False,
        "error": None,
    }
    try:
        data = path.read_bytes()
    except OSError as exc:
        info["error"] = str(exc)
        return info

    if len(data) < 8:
        info["error"] = "File too small to be a valid image"
        return info

    # PNG
    if data.startswith(b"\x89PNG\r\n\x1a\n") and len(data) >= 33:
        chunk_type = data[12:16]
        if chunk_type != b"IHDR":
            info["error"] = "PNG missing IHDR chunk"
            return info
        w, h, bit_depth, color_type = struct.unpack(">IIBB", data[16:26])
        color_map = {0: "L", 2: "RGB", 3: "P", 4: "LA", 6: "RGBA"}
        info.update({
            "format": "PNG",
            "width": w,
            "height": h,
            "mode": color_map.get(color_type, f"PNG_color_{color_type}"),
            "bit_depth": bit_depth,
            "header_valid": w > 0 and h > 0 and (b"IEND" in data),
        })
        # Check pHYs chunk for DPI
        pos = 8
        while pos + 8 <= len(data):
            clen = struct.unpack(">I", data[pos:pos + 4])[0]
            ctype = data[pos + 4:pos + 8]
            cdata_start = pos + 8
            cdata_end = cdata_start + clen
            if ctype == b"pHYs" and clen == 9 and cdata_end <= len(data):
                ppu_x, ppu_y, unit_spec = struct.unpack(">IIB", data[cdata_start:cdata_end])
                if unit_spec == 1 and ppu_x > 0 and ppu_y > 0:
                    info["dpi"] = [round(ppu_x * 0.0254, 2), round(ppu_y * 0.0254, 2)]
                break
            if ctype == b"IEND":
                break
            pos = cdata_end + 4
        if not info["header_valid"]:
            info["error"] = "PNG appears truncated (missing IEND or invalid dimensions)"
        return info

    # GIF
    if data[:6] in (b"GIF87a", b"GIF89a") and len(data) >= 10:
        w, h = struct.unpack("<HH", data[6:10])
        info.update({
            "format": "GIF",
            "width": w,
            "height": h,
            "mode": "P",
            "header_valid": w > 0 and h > 0,
        })
        return info

    # BMP
    if data[:2] == b"BM" and len(data) >= 30:
        w, h = struct.unpack("<ii", data[18:26])
        bpp = struct.unpack("<H", data[28:30])[0]
        info.update({
            "format": "BMP",
            "width": abs(w),
            "height": abs(h),
            "mode": f"BMP_{bpp}bpp",
            "header_valid": abs(w) > 0 and abs(h) > 0,
        })
        return info

    # JPEG
    if data[:2] == b"\xff\xd8":
        info["format"] = "JPEG"
        pos = 2
        while pos + 4 <= len(data):
            if data[pos] != 0xFF:
                pos += 1
                continue
            while pos < len(data) and data[pos] == 0xFF:
                pos += 1
            if pos >= len(data):
                break
            marker = data[pos]
            pos += 1
            if marker in (0xD8, 0xD9, 0x01) or (0xD0 <= marker <= 0xD7):
                continue
            if pos + 2 > len(data):
                break
            seg_len = struct.unpack(">H", data[pos:pos + 2])[0]
            if seg_len < 2 or pos + seg_len > len(data):
                break
            seg = data[pos + 2:pos + seg_len]
            if marker == 0xE0 and len(seg) >= 12 and seg[:5] == b"JFIF\x00":
                units = seg[7]
                xd, yd = struct.unpack(">HH", seg[8:12])
                if units == 1 and xd > 0 and yd > 0:
                    info["dpi"] = [xd, yd]
                elif units == 2 and xd > 0 and yd > 0:
                    info["dpi"] = [round(xd * 2.54, 2), round(yd * 2.54, 2)]
            if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                if len(seg) >= 6:
                    h, w, comps = struct.unpack(">HHB", seg[1:6])
                    mode_map = {1: "L", 3: "RGB", 4: "CMYK"}
                    info.update({
                        "width": w,
                        "height": h,
                        "mode": mode_map.get(comps, f"JPEG_{comps}ch"),
                        "header_valid": w > 0 and h > 0,
                    })
                    break
            pos += seg_len
        if not info["header_valid"]:
            info["error"] = "Could not parse JPEG SOF frame dimensions"
        return info

    # WebP
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP" and len(data) >= 30:
        chunk = data[12:16]
        info["format"] = "WEBP"
        if chunk == b"VP8X" and len(data) >= 30:
            w = 1 + int.from_bytes(data[24:27], "little")
            h = 1 + int.from_bytes(data[27:30], "little")
            info.update({"width": w, "height": h, "mode": "RGBA", "header_valid": True})
        elif chunk == b"VP8 " and len(data) >= 30:
            w, h = struct.unpack("<HH", data[26:30])
            info.update({"width": w & 0x3FFF, "height": h & 0x3FFF, "mode": "RGB", "header_valid": True})
        elif chunk == b"VP8L" and len(data) >= 25:
            bits = struct.unpack("<I", data[21:25])[0]
            w = (bits & 0x3FFF) + 1
            h = ((bits >> 14) & 0x3FFF) + 1
            info.update({"width": w, "height": h, "mode": "RGBA", "header_valid": True})
        return info

    # TIFF
    if data[:4] in (b"II\x2a\x00", b"MM\x00\x2a") and len(data) >= 8:
        endian = "<" if data[:2] == b"II" else ">"
        info["format"] = "TIFF"
        ifd_off = struct.unpack(endian + "I", data[4:8])[0]
        if ifd_off + 2 <= len(data):
            n_entries = struct.unpack(endian + "H", data[ifd_off:ifd_off + 2])[0]
            w = h = None
            for i in range(n_entries):
                eoff = ifd_off + 2 + i * 12
                if eoff + 12 > len(data):
                    break
                tag, typ, cnt = struct.unpack(endian + "HHI", data[eoff:eoff + 8])
                if tag in (256, 257):
                    val = (
                        struct.unpack(endian + "H", data[eoff + 8:eoff + 10])[0]
                        if typ == 3
                        else struct.unpack(endian + "I", data[eoff + 8:eoff + 12])[0]
                    )
                    if tag == 256:
                        w = val
                    else:
                        h = val
            if w and h:
                info.update({"width": w, "height": h, "header_valid": True})
        return info

    # SVG (text)
    if path.suffix.lower() == ".svg":
        try:
            txt = data.decode("utf-8", errors="replace")
            if "<svg" in txt.lower():
                info["format"] = "SVG"
                info["header_valid"] = True
                m_vb = re.search(r'viewBox\s*=\s*["\']([^"\']+)["\']', txt, re.I)
                if m_vb:
                    parts = re.split(r"[\s,]+", m_vb.group(1).strip())
                    if len(parts) == 4:
                        info["width"] = float(parts[2])
                        info["height"] = float(parts[3])
                return info
        except Exception as exc:
            info["error"] = str(exc)
            return info

    info["error"] = "Unrecognized or corrupted image header"
    return info


def inspect_image_metadata(path: Path) -> Dict[str, Any]:
    if path.suffix.lower() == ".svg" or PILImage is None:
        return inspect_image_stdlib(path)

    info: Dict[str, Any] = {
        "inspector_backend": "PIL",
        "format": None,
        "width": None,
        "height": None,
        "mode": None,
        "dpi": None,
        "n_frames": 1,
        "pixel_decode_ok": False,
        "header_valid": False,
        "error": None,
    }
    try:
        with PILImage.open(path) as im:
            info["format"] = im.format
            info["width"], info["height"] = im.size
            info["mode"] = im.mode
            dpi = im.info.get("dpi")
            if isinstance(dpi, (tuple, list)) and len(dpi) >= 2:
                info["dpi"] = [round(float(dpi[0]), 2), round(float(dpi[1]), 2)]
            info["n_frames"] = int(getattr(im, "n_frames", 1))
            im.load()
            info["pixel_decode_ok"] = True
            info["header_valid"] = bool(info["width"] and info["height"])
    except Exception as exc:
        info["error"] = f"{type(exc).__name__}: {exc}"
    return info


def extract_filename_figure_hints(file_path: str) -> List[str]:
    base = Path(file_path).stem
    hints: List[str] = []
    for m in FILENAME_FIG_RE.finditer(base):
        num = m.group(1) or m.group(3)
        if not num:
            continue
        canon = f"Fig {num.upper()}"
        if canon not in hints:
            hints.append(canon)
    return hints


def inventory_input_tree(input_dir: Path) -> Tuple[List[Dict[str, Any]], List[str], bool]:
    entries: List[Dict[str, Any]] = []
    issues: List[str] = []
    complete = True

    if not input_dir.exists() or not input_dir.is_dir() or input_dir.is_symlink():
        return entries, [f"Input directory missing, not a directory, or symlink: {input_dir}"], False

    def onerror(exc: OSError) -> None:
        nonlocal complete
        complete = False
        issues.append(f"Directory traversal error: {exc}")

    for current, dirnames, filenames in os.walk(str(input_dir), topdown=True, followlinks=False, onerror=onerror):
        cur = Path(current)
        safe_dirs = []
        for dname in sorted(dirnames):
            dp = cur / dname
            rel = rel_posix(dp, input_dir)
            if dp.is_symlink():
                entries.append({"path": rel, "kind": "symlink_dir", "followed": False})
                issues.append(f"Symlink directory not followed: {rel}")
                complete = False
            else:
                safe_dirs.append(dname)
        dirnames[:] = safe_dirs

        for fname in sorted(filenames):
            fp = cur / fname
            rel = rel_posix(fp, input_dir)
            if fp.is_symlink():
                entries.append({"path": rel, "kind": "symlink_file", "followed": False})
                issues.append(f"Symlink file not read: {rel}")
                complete = False
                continue
            try:
                st = fp.stat()
                if not fp.is_file():
                    entries.append({"path": rel, "kind": "non_regular", "size_bytes": st.st_size})
                    issues.append(f"Non-regular file skipped: {rel}")
                    complete = False
                    continue
                ext = fp.suffix.lower()
                low_name = fname.lower()
                if low_name == "case.json":
                    cat = "case_metadata"
                elif low_name == "task.md":
                    cat = "task_doc"
                elif low_name in ("organizer-supplied-scope.json", "organizer_supplied_scope.json"):
                    cat = "scope_doc"
                elif low_name == "material.json":
                    cat = "material_json"
                elif ext in IMAGE_EXTS:
                    cat = "image"
                elif ext == ".pdf":
                    cat = "pdf"
                elif ext in TABLE_DATA_EXTS:
                    cat = "table_data"
                elif ext in XML_HTML_EXTS:
                    cat = "xml_html"
                elif ext in (".json", ".yaml", ".yml", ".md", ".txt"):
                    cat = "text_or_data"
                else:
                    cat = "other"
                entries.append({
                    "path": rel,
                    "kind": "file",
                    "category": cat,
                    "ext": ext,
                    "size_bytes": st.st_size,
                    "sha256": sha256_file(fp),
                    "readable": True,
                })
            except OSError as exc:
                entries.append({"path": rel, "kind": "file", "readable": False, "error": str(exc)})
                issues.append(f"Unreadable file {rel}: {exc}")
                complete = False

    entries.sort(key=lambda e: e["path"])
    return entries, issues, complete


def parse_contract_metadata(contract: Any) -> Dict[str, Any]:
    meta: Dict[str, Any] = {
        "present": contract is not None,
        "style": "unknown",
        "required_top_level_keys": [],
        "allowed_status_values": [],
        "claim_required_fields": [],
    }
    if contract is None:
        return meta

    if isinstance(contract, list):
        meta["style"] = "key_list"
        meta["required_top_level_keys"] = [str(k) for k in contract if isinstance(k, str)]
        return meta

    if not isinstance(contract, dict):
        return meta

    is_schema = (
        ("properties" in contract and isinstance(contract["properties"], dict))
        or ("required" in contract and isinstance(contract["required"], list))
        or (contract.get("type") == "object")
    )
    if is_schema:
        meta["style"] = "json_schema"
        req = contract.get("required")
        if isinstance(req, list):
            meta["required_top_level_keys"] = [str(k) for k in req]
        props = contract.get("properties") if isinstance(contract.get("properties"), dict) else {}
        if not meta["required_top_level_keys"]:
            meta["required_top_level_keys"] = list(props.keys())
        for sk in ("status", "case_status"):
            if isinstance(props.get(sk), dict) and isinstance(props[sk].get("enum"), list):
                meta["allowed_status_values"] = [str(v) for v in props[sk]["enum"]]
                break
        claims_prop = props.get("claims")
        if isinstance(claims_prop, dict) and isinstance(claims_prop.get("items"), dict):
            creq = claims_prop["items"].get("required")
            if isinstance(creq, list):
                meta["claim_required_fields"] = [str(x) for x in creq]
        return meta

    # Dict-template contract (e.g. Harbor Reading 02)
    meta["style"] = "dict_template"
    meta["required_top_level_keys"] = list(contract.keys())
    for sk in ("status", "case_status"):
        sval = contract.get(sk)
        if isinstance(sval, str) and "|" in sval:
            toks = [t.strip() for t in sval.split("|") if t.strip()]
            if len(toks) >= 2 and all(re.fullmatch(r"[A-Za-z0-9_\-]+", t) for t in toks):
                meta["allowed_status_values"] = toks
                break
    cval = contract.get("claims")
    if isinstance(cval, str):
        req_fields = []
        for field in ("kind", "evidence", "source_id", "location"):
            if re.search(rf"\b{field}\b", cval):
                req_fields.append(field)
        if req_fields:
            meta["claim_required_fields"] = req_fields
    return meta


def normalize_required_images(raw_list: Any) -> List[Dict[str, Any]]:
    items: List[Dict[str, Any]] = []
    if not isinstance(raw_list, list):
        return items
    for entry in raw_list:
        if isinstance(entry, str) and entry.strip():
            items.append({"file": entry.strip().replace("\\", "/"), "expected_sha256": None, "raw_entry": entry})
        elif isinstance(entry, dict):
            fpath = entry.get("file") or entry.get("path") or entry.get("filename") or entry.get("relpath")
            if isinstance(fpath, str) and fpath.strip():
                sha = entry.get("sha256") or entry.get("expected_sha256")
                items.append({
                    "file": fpath.strip().replace("\\", "/"),
                    "expected_sha256": str(sha).strip().lower() if sha else None,
                    "raw_entry": entry,
                })
    return items


def load_scope(input_dir: Path, entries: List[Dict[str, Any]], case_data: Dict[str, Any]) -> Tuple[Dict[str, Any], List[str]]:
    scope_issues: List[str] = []
    case_scope = case_data.get("organizer_supplied_scope")
    if not isinstance(case_scope, dict):
        case_scope = None

    # Find standalone organizer-supplied-scope.json
    scope_candidates = [
        e["path"] for e in entries
        if e.get("kind") == "file" and e.get("category") == "scope_doc" and e.get("readable")
    ]
    # Prefer root file if multiple
    scope_candidates.sort(key=lambda p: (p.count("/"), p))
    file_scope: Optional[Dict[str, Any]] = None
    file_scope_path: Optional[str] = None
    if scope_candidates:
        file_scope_path = scope_candidates[0]
        try:
            parsed = json.loads((input_dir / file_scope_path).read_text(encoding="utf-8"))
            if isinstance(parsed, dict):
                if (
                    isinstance(parsed.get("organizer_supplied_scope"), dict)
                    and "required_actual_image_files" not in parsed
                    and "required_literal_source_table_ids" not in parsed
                ):
                    file_scope = parsed["organizer_supplied_scope"]
                else:
                    file_scope = parsed
            else:
                scope_issues.append(f"Standalone scope file {file_scope_path} is not a JSON object")
        except Exception as exc:
            scope_issues.append(f"Could not parse {file_scope_path}: {exc}")

    merged: Dict[str, Any] = {}
    sources: List[str] = []
    if case_scope:
        merged.update(case_scope)
        sources.append("case.json:organizer_supplied_scope")
    if file_scope:
        # Reconcile differences if both exist
        if case_scope:
            for k in ("required_actual_image_files", "required_literal_source_table_ids"):
                if k in case_scope and k in file_scope and case_scope[k] != file_scope[k]:
                    scope_issues.append(
                        f"Scope field {k!r} differs between case.json and {file_scope_path}; using standalone file override."
                    )
        merged.update(file_scope)
        sources.append(str(file_scope_path))

    req_imgs = normalize_required_images(merged.get("required_actual_image_files"))
    raw_tids = merged.get("required_literal_source_table_ids")
    req_tids = [str(x).strip() for x in raw_tids if str(x).strip()] if isinstance(raw_tids, list) else []

    scope_obj = {
        "present": bool(merged),
        "sources": sources,
        "id": merged.get("id"),
        "authority": merged.get("authority"),
        "actual_scientific_domain": merged.get("actual_scientific_domain") or case_data.get("domain"),
        "required_actual_image_files": req_imgs,
        "required_literal_source_table_ids": req_tids,
        "task": merged.get("task"),
        "unprovided_objects": merged.get("unprovided_objects"),
        "completion": merged.get("completion"),
        "source_fidelity": merged.get("source_fidelity"),
        "scope_rules": {
            "unprovided_figures_do_not_downgrade_answered": True,
            "forbid_reconstructing_unprovided_figures": True,
            "forbid_zero_filling_missing_cells": True,
            "missing_unit_is_not_dimensionless": True,
            "preserve_literal_table_numbers_and_headers": True,
        },
        "raw": merged,
    }
    return scope_obj, scope_issues


class _SimpleHTMLTableParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.in_caption = False
        self.in_cell = False
        self.cell_is_header = False
        self.caption_parts: List[str] = []
        self.current_row: List[Tuple[str, bool]] = []
        self.current_cell_parts: List[str] = []
        self.rows: List[List[Tuple[str, bool]]] = []

    def handle_starttag(self, tag: str, attrs: List[Tuple[str, Optional[str]]]) -> None:
        t = tag.lower()
        if t == "caption":
            self.in_caption = True
        elif t == "tr":
            self.current_row = []
        elif t in ("th", "td"):
            self.in_cell = True
            self.cell_is_header = (t == "th")
            self.current_cell_parts = []

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t == "caption":
            self.in_caption = False
        elif t in ("th", "td") and self.in_cell:
            txt = "".join(self.current_cell_parts).strip()
            self.current_row.append((txt, self.cell_is_header))
            self.in_cell = False
        elif t == "tr" and self.current_row:
            self.rows.append(self.current_row)
            self.current_row = []

    def handle_data(self, data: str) -> None:
        if self.in_caption:
            self.caption_parts.append(data)
        elif self.in_cell:
            self.current_cell_parts.append(data)


def _split_markdown_row(line: str) -> List[str]:
    s = line.strip()
    if s.startswith("|"):
        s = s[1:]
    if s.endswith("|"):
        s = s[:-1]
    return [c.strip() for c in s.split("|")]


def _is_markdown_sep(line: str) -> bool:
    s = line.strip().strip("|").strip()
    if not s:
        return False
    cells = [c.strip() for c in s.split("|")]
    return all(bool(re.fullmatch(r":?-{2,}:?", c)) for c in cells)


def parse_literal_table(record: Dict[str, Any], is_required: bool) -> Dict[str, Any]:
    raw_text = record["raw_text"]
    raw_struct = record.get("raw_structured") or {}
    lines = [ln.rstrip("\r") for ln in raw_text.splitlines()]
    non_empty_lines = [ln for ln in lines if ln.strip()]

    caption: Optional[str] = raw_struct.get("caption") or raw_struct.get("title")
    footnotes: List[str] = []
    if isinstance(raw_struct.get("footnotes"), list):
        footnotes.extend(str(x).strip() for x in raw_struct["footnotes"] if str(x).strip())
    elif isinstance(raw_struct.get("footnotes"), str) and raw_struct["footnotes"].strip():
        footnotes.append(raw_struct["footnotes"].strip())
    if isinstance(raw_struct.get("notes"), str) and raw_struct["notes"].strip():
        footnotes.append(raw_struct["notes"].strip())

    headers: List[str] = []
    parsed_rows: List[List[str]] = []
    parse_format = "raw_text_lines"

    # 1. Structured JSON table
    struct_headers = raw_struct.get("headers") or raw_struct.get("columns")
    struct_rows = raw_struct.get("rows") or raw_struct.get("data") or raw_struct.get("cells")
    if isinstance(struct_rows, list) and struct_rows:
        parse_format = "structured_json"
        if isinstance(struct_headers, list):
            headers = [str(h).strip() for h in struct_headers]
        if isinstance(struct_rows[0], dict):
            if not headers:
                seen_k: List[str] = []
                for r in struct_rows:
                    if isinstance(r, dict):
                        for k in r.keys():
                            if str(k) not in seen_k:
                                seen_k.append(str(k))
                headers = seen_k
            for r in struct_rows:
                if isinstance(r, dict):
                    parsed_rows.append(["" if r.get(h) is None else str(r.get(h)) for h in headers])
        elif isinstance(struct_rows[0], list):
            for r in struct_rows:
                if isinstance(r, list):
                    parsed_rows.append(["" if c is None else str(c) for c in r])
            if not headers and parsed_rows:
                headers = parsed_rows[0]
                parsed_rows = parsed_rows[1:]

    # 2. HTML table
    html_src = raw_struct.get("html") or raw_struct.get("table_html") or (raw_text if "<table" in raw_text.lower() else "")
    if not parsed_rows and html_src and "<tr" in html_src.lower():
        hp = _SimpleHTMLTableParser()
        try:
            hp.feed(html_src)
            if hp.rows:
                parse_format = "html_table"
                if not caption and hp.caption_parts:
                    caption = " ".join("".join(hp.caption_parts).split())
                first_is_hdr = all(is_h for _, is_h in hp.rows[0]) or len(hp.rows) > 1
                if first_is_hdr:
                    headers = [c for c, _ in hp.rows[0]]
                    parsed_rows = [[c for c, _ in r] for r in hp.rows[1:]]
                else:
                    parsed_rows = [[c for c, _ in r] for r in hp.rows]
        except Exception:
            pass

    # 3. Markdown pipe table
    if not parsed_rows:
        md_start = None
        for idx in range(len(non_empty_lines) - 1):
            if "|" in non_empty_lines[idx] and _is_markdown_sep(non_empty_lines[idx + 1]):
                md_start = idx
                break
        if md_start is not None:
            parse_format = "markdown_pipe"
            if not caption and md_start > 0:
                caption = " ".join(ln.strip() for ln in non_empty_lines[:md_start])
            headers = _split_markdown_row(non_empty_lines[md_start])
            end_idx = md_start + 2
            while end_idx < len(non_empty_lines) and "|" in non_empty_lines[end_idx]:
                parsed_rows.append(_split_markdown_row(non_empty_lines[end_idx]))
                end_idx += 1
            for tail in non_empty_lines[end_idx:]:
                if tail.strip():
                    footnotes.append(tail.strip())

    # 3b. Plain pipe-separated table (without markdown dashed separator)
    if not parsed_rows:
        pipe_indices = [i for i, ln in enumerate(non_empty_lines) if ln.count("|") >= 1 and not _is_markdown_sep(ln)]
        if len(pipe_indices) >= 2:
            # Verify at least two lines have consistent >= 2 pipe columns
            pipe_cols = [(i, _split_markdown_row(non_empty_lines[i])) for i in pipe_indices]
            multi_pipe = [(i, cols) for i, cols in pipe_cols if len(cols) >= 2]
            if len(multi_pipe) >= 2:
                parse_format = "pipe_delimited"
                first_p = multi_pipe[0][0]
                last_p = multi_pipe[-1][0]
                if not caption and first_p > 0:
                    caption = " ".join(ln.strip() for ln in non_empty_lines[:first_p])
                headers = multi_pipe[0][1]
                for _, cols in multi_pipe[1:]:
                    parsed_rows.append(cols)
                for tail in non_empty_lines[last_p + 1:]:
                    if tail.strip():
                        footnotes.append(tail.strip())

    # 4. Tab-separated table
    if not parsed_rows:
        tab_indices = [i for i, ln in enumerate(non_empty_lines) if "\t" in ln]
        if len(tab_indices) >= 2:
            parse_format = "tsv"
            first_t = tab_indices[0]
            last_t = tab_indices[-1]
            if not caption and first_t > 0:
                caption = " ".join(ln.strip() for ln in non_empty_lines[:first_t])
            headers = [c.strip() for c in non_empty_lines[first_t].split("\t")]
            for i in tab_indices[1:]:
                parsed_rows.append([c.strip() for c in non_empty_lines[i].split("\t")])
            for tail in non_empty_lines[last_t + 1:]:
                if tail.strip():
                    footnotes.append(tail.strip())

    # 5. Multi-space columnar table
    if not parsed_rows:
        col_lines = [(i, re.split(r"\s{2,}", ln.strip())) for i, ln in enumerate(non_empty_lines)]
        multi_idx = [i for i, cols in col_lines if len(cols) >= 2]
        if len(multi_idx) >= 2:
            parse_format = "aligned_columns"
            first_m = multi_idx[0]
            last_m = multi_idx[-1]
            if not caption and first_m > 0:
                caption = " ".join(ln.strip() for ln in non_empty_lines[:first_m])
            headers = [c.strip() for c in col_lines[first_m][1]]
            for i in multi_idx[1:]:
                parsed_rows.append([c.strip() for c in col_lines[i][1]])
            for tail in non_empty_lines[last_m + 1:]:
                if tail.strip():
                    footnotes.append(tail.strip())

    # 6. Raw text lines fallback
    if not parsed_rows and non_empty_lines:
        if not caption and TABLE_CAPTION_START_RE.match(non_empty_lines[0]):
            caption = non_empty_lines[0].strip()
        for ln in non_empty_lines[1:]:
            if FOOTNOTE_LINE_RE.match(ln) and ln.strip() not in footnotes:
                footnotes.append(ln.strip())

    # Detect table label
    table_label = record.get("label")
    if not table_label:
        m_lbl = TABLE_LABEL_RE.search(caption or raw_text[:200])
        if m_lbl:
            num = m_lbl.group(1) or m_lbl.group(2) or m_lbl.group(3)
            if num:
                table_label = f"Table {num}"

    # Build structured cell records, missing_cells, and verbatim numeric tokens
    structured_rows: List[Dict[str, Any]] = []
    missing_cells: List[Dict[str, Any]] = []
    cell_numeric_tokens: List[Dict[str, Any]] = []

    for r_idx, row in enumerate(parsed_rows):
        row_label = row[0].strip() if row else ""
        cells_out: List[Dict[str, Any]] = []
        width = max(len(headers), len(row))
        for c_idx in range(width):
            raw_val = row[c_idx] if c_idx < len(row) else ""
            col_hdr = headers[c_idx] if c_idx < len(headers) else f"col_{c_idx}"
            val_str, is_missing = normalize_cell_missing(raw_val)
            cell_nums = [] if is_missing else extract_numeric_tokens(val_str)
            cells_out.append({
                "column_index": c_idx,
                "column_header": col_hdr,
                "raw": val_str,
                "is_missing": is_missing,
                "numeric_tokens": [t["raw"] for t in cell_nums],
            })
            if is_missing:
                missing_cells.append({
                    "row_index": r_idx,
                    "row_label": row_label,
                    "column_index": c_idx,
                    "column_header": col_hdr,
                    "raw_value": val_str,
                    "rule": "PRESERVE_AS_MISSING_NEVER_ZERO",
                })
            else:
                for tok in cell_nums:
                    cell_numeric_tokens.append({
                        "raw": tok["raw"],
                        "float_value": tok["float_value"],
                        "is_percent": tok["is_percent"],
                        "row_index": r_idx,
                        "row_label": row_label,
                        "column_index": c_idx,
                        "column_header": col_hdr,
                    })
        structured_rows.append({
            "row_index": r_idx,
            "row_label": row_label,
            "cells": cells_out,
        })

    # Units and columns without explicit units
    unit_source_text = " ; ".join([caption or ""] + headers)
    unit_annotations = extract_unit_annotations(unit_source_text)
    columns_without_explicit_unit: List[str] = []
    for c_idx, hdr in enumerate(headers):
        if c_idx == 0:
            # First column is often sample/group name; still check if numeric values populate it
            col_has_nums = any(
                c_idx < len(r["cells"]) and bool(r["cells"][c_idx]["numeric_tokens"])
                for r in structured_rows
            )
            if not col_has_nums:
                continue
        if not extract_unit_annotations(hdr):
            col_has_nums = any(
                c_idx < len(r["cells"]) and bool(r["cells"][c_idx]["numeric_tokens"])
                for r in structured_rows
            )
            if col_has_nums:
                columns_without_explicit_unit.append(hdr)

    raw_numeric_tokens = extract_numeric_tokens(raw_text)

    return {
        "table_id": record["paragraph_id"],
        "paragraph_id": record["paragraph_id"],
        "source_id": record["paragraph_id"],
        "is_required": is_required,
        "table_label": table_label,
        "source_document_id": record.get("source_document_id"),
        "section": record.get("section"),
        "page": record.get("page"),
        "parse_format": parse_format,
        "caption": caption,
        "headers": headers,
        "row_count": len(structured_rows),
        "column_count": len(headers) if headers else (max((len(r["cells"]) for r in structured_rows), default=0)),
        "unit_annotations": unit_annotations,
        "columns_without_explicit_unit": columns_without_explicit_unit,
        "unit_warning": (
            "Columns without explicit header units must NOT be assumed dimensionless; check caption/footnotes."
            if columns_without_explicit_unit
            else None
        ),
        "rows": structured_rows,
        "missing_cells": missing_cells,
        "footnotes": footnotes,
        "cell_numeric_tokens": cell_numeric_tokens,
        "raw_numeric_tokens": raw_numeric_tokens,
        "raw_text": raw_text,
        "body_mentions": [],
    }


def _record_from_item(item: Dict[str, Any], default_doc_id: Optional[str], seq_idx: int, forced_kind: Optional[str] = None) -> Dict[str, Any]:
    pid = (
        item.get("paragraph_id") or item.get("table_id") or item.get("figure_id")
        or item.get("block_id") or item.get("chunk_id") or item.get("id")
        or item.get("source_id") or item.get("pid")
    )
    id_is_derived = False
    if not pid or not str(pid).strip():
        pid = f"derived:item_{seq_idx:04d}"
        id_is_derived = True
    else:
        pid = str(pid).strip()

    kind = str(
        forced_kind or item.get("type") or item.get("kind") or item.get("block_type")
        or item.get("role") or item.get("element_type") or "paragraph"
    ).strip().lower()

    raw_text = ""
    for tk in ("text", "content", "body", "raw_text", "markdown", "value"):
        v = item.get(tk)
        if isinstance(v, str) and v:
            raw_text = v
            break

    raw_structured: Dict[str, Any] = {}
    for sk in ("headers", "columns", "rows", "data", "cells", "caption", "title", "footnotes", "notes", "html", "table_html"):
        if sk in item and item[sk] is not None:
            raw_structured[sk] = item[sk]

    # Synthesize lossless raw_text only if text field was absent but structured table/caption exists
    if not raw_text and raw_structured:
        parts: List[str] = []
        if isinstance(raw_structured.get("caption"), str):
            parts.append(raw_structured["caption"])
        elif isinstance(raw_structured.get("title"), str):
            parts.append(raw_structured["title"])
        hdrs = raw_structured.get("headers") or raw_structured.get("columns")
        if isinstance(hdrs, list):
            parts.append("\t".join(str(x) for x in hdrs))
        rows = raw_structured.get("rows") or raw_structured.get("data") or raw_structured.get("cells")
        if isinstance(rows, list):
            for r in rows:
                if isinstance(r, list):
                    parts.append("\t".join("" if x is None else str(x) for x in r))
                elif isinstance(r, dict):
                    keys = hdrs if isinstance(hdrs, list) else list(r.keys())
                    parts.append("\t".join("" if r.get(k) is None else str(r.get(k)) for k in keys))
        if isinstance(raw_structured.get("footnotes"), list):
            parts.extend(str(f) for f in raw_structured["footnotes"])
        raw_text = "\n".join(parts)

    page = item.get("page") or item.get("printed_page") or item.get("page_number") or item.get("pdf_page")
    section = item.get("section") or item.get("section_title") or item.get("heading")
    doc_id = item.get("source_document_id") or item.get("paper_id") or item.get("document_id") or default_doc_id
    label = item.get("label") or item.get("table_label") or item.get("figure_label")

    return {
        "paragraph_id": pid,
        "id_is_derived": id_is_derived,
        "kind": kind,
        "source_document_id": doc_id,
        "section": section,
        "page": page,
        "label": label,
        "raw_text": raw_text,
        "raw_structured": raw_structured,
    }


def load_material_records(input_dir: Path, entries: List[Dict[str, Any]], case_data: Dict[str, Any]) -> Tuple[List[Dict[str, Any]], Optional[str], List[str]]:
    issues: List[str] = []
    default_doc_id = None
    if isinstance(case_data.get("source"), dict):
        default_doc_id = case_data["source"].get("paper_id") or case_data["source"].get("id")

    mat_candidates = [
        e["path"] for e in entries
        if e.get("kind") == "file" and e.get("category") == "material_json" and e.get("readable")
    ]
    mat_candidates.sort(key=lambda p: (p.count("/"), p))
    if not mat_candidates:
        return [], None, issues

    mat_rel = mat_candidates[0]
    try:
        data = json.loads((input_dir / mat_rel).read_text(encoding="utf-8"))
    except Exception as exc:
        issues.append(f"Failed to parse {mat_rel}: {exc}")
        return [], mat_rel, issues

    records: List[Dict[str, Any]] = []
    seen_ids: Set[str] = set()
    seq = 1

    def add_item(item: Any, doc_id: Optional[str], forced_kind: Optional[str] = None) -> None:
        nonlocal seq
        if not isinstance(item, dict):
            return
        rec = _record_from_item(item, doc_id, seq, forced_kind=forced_kind)
        seq += 1
        pid = rec["paragraph_id"]
        if pid in seen_ids:
            return
        seen_ids.add(pid)
        records.append(rec)

    def walk_container(obj: Any, doc_id: Optional[str]) -> None:
        if isinstance(obj, list):
            for el in obj:
                add_item(el, doc_id)
            return
        if not isinstance(obj, dict):
            return
        cur_doc = obj.get("paper_id") or obj.get("document_id") or obj.get("source_document_id") or doc_id
        matched_collection = False
        for key, fkind in (
            ("paragraphs", None),
            ("blocks", None),
            ("items", None),
            ("chunks", None),
            ("content", None),
            ("tables", "table"),
            ("figures", "figure"),
        ):
            val = obj.get(key)
            if isinstance(val, list):
                matched_collection = True
                for el in val:
                    add_item(el, cur_doc, forced_kind=fkind)
        for nested_key in ("documents", "sections"):
            nval = obj.get(nested_key)
            if isinstance(nval, list):
                matched_collection = True
                for sub in nval:
                    if isinstance(sub, dict):
                        sec_title = sub.get("title") or sub.get("section") or sub.get("heading")
                        if any(k in sub for k in ("paragraphs", "blocks", "tables", "figures", "items")):
                            before = len(records)
                            walk_container(sub, cur_doc)
                            if sec_title:
                                for r in records[before:]:
                                    if not r.get("section"):
                                        r["section"] = sec_title
                        else:
                            add_item(sub, cur_doc)
        # Fallback: dict keyed directly by paragraph_id
        if not matched_collection:
            dict_vals = [v for v in obj.values() if isinstance(v, dict)]
            if dict_vals and any(("text" in v or "content" in v or "rows" in v) for v in dict_vals):
                for k, v in obj.items():
                    if isinstance(v, dict):
                        v_copy = dict(v)
                        v_copy.setdefault("paragraph_id", str(k))
                        add_item(v_copy, cur_doc)

    walk_container(data, default_doc_id)
    return records, mat_rel, issues


def is_table_like_record(rec: Dict[str, Any]) -> bool:
    if rec["kind"] in ("table", "source_table", "table_block", "literal_table"):
        return True
    rs = rec.get("raw_structured") or {}
    if rs.get("rows") or rs.get("cells") or rs.get("table_html"):
        return True
    txt = rec["raw_text"]
    if not txt:
        return False
    if "<table" in txt.lower() and "<tr" in txt.lower():
        return True
    lines = [ln for ln in txt.splitlines() if ln.strip()]
    if len(lines) >= 2:
        for i in range(len(lines) - 1):
            if "|" in lines[i] and _is_markdown_sep(lines[i + 1]):
                return True
        if sum(1 for ln in lines if ln.count("|") >= 2) >= 2:
            return True
        if sum(1 for ln in lines if "\t" in ln) >= 2:
            return True
    if TABLE_CAPTION_START_RE.match(txt) and len(lines) >= 2:
        return True
    return False


def extract_figure_mentions(text: str) -> List[Tuple[str, str]]:
    """Return list of (canonical_base_fig, matched_variant), e.g. [('Fig 2', 'Fig 2a')]."""
    found: List[Tuple[str, str]] = []
    seen: Set[Tuple[str, str]] = set()

    def add(base_num: str, variant: str) -> None:
        canon = f"Fig {base_num.upper()}"
        pair = (canon, variant.strip())
        if pair not in seen:
            seen.add(pair)
            found.append(pair)

    for m in FIG_RANGE_RE.finditer(text):
        a, b = int(m.group(1)), int(m.group(2))
        if 0 < a < b and (b - a) <= 20:
            for n in range(a, b + 1):
                add(str(n), f"Fig {n}")

    for m in FIG_PAIR_RE.finditer(text):
        add(m.group(1), f"Fig {m.group(1)}")
        add(m.group(2), f"Fig {m.group(2)}")

    for m in FIG_SINGLE_RE.finditer(text):
        if m.group(1):
            num, sub = m.group(1), m.group(2) or ""
            add(num, f"Fig {num.upper()}{sub}")
        elif m.group(3):
            num = m.group(3)
            add(num, f"{num.upper()} Fig")
        elif m.group(4):
            num, sub = m.group(4), m.group(5) or ""
            add(num, f"Fig {num.upper()}{sub}")

    return found


def build_bootstrap_skeleton(digest: Dict[str, Any]) -> Dict[str, Any]:
    """Create an honest early partial skeleton conforming to output_contract."""
    contract = digest.get("output_contract")
    cmeta = digest.get("output_contract_meta") or {}
    allowed_statuses = cmeta.get("allowed_status_values") or [
        "answered", "partial", "insufficient_evidence", "input_error"
    ]
    init_status = "partial" if "partial" in allowed_statuses else allowed_statuses[0]

    unprovided_notes = [
        f"{u['figure_label']} is referenced in paper text/captions ({', '.join(u['caption_paragraph_ids'] or u['body_mention_paragraph_ids'])}) without supplied pixel files; listed as unprovided gap and must not be reconstructed."
        for u in digest.get("cited_but_unprovided_figures", [])
    ]

    base: Dict[str, Any] = {
        "case_id": digest.get("case_id"),
        "status": init_status,
        "result": {
            "bootstrap_only": True,
            "visual_inspection_performed": False,
            "required_images_pending_visual_inspection": [
                img["file"] for img in digest.get("required_actual_images", [])
            ],
            "required_tables_extracted_pending_review": [
                t["table_id"] for t in digest.get("extracted_tables", []) if t.get("is_required")
            ],
            "unprovided_figures_gap": [
                u["figure_label"] for u in digest.get("cited_but_unprovided_figures", [])
            ],
        },
        "claims": [],
        "uncertainties": unprovided_notes + [
            "Early intake bootstrap only: visual inspection of supplied required images and full claim assembly have not yet completed."
        ],
    }

    if isinstance(contract, dict) and not cmeta.get("style") == "json_schema":
        for k in contract.keys():
            if k not in base:
                base[k] = None
    elif isinstance(contract, list):
        for k in contract:
            if isinstance(k, str) and k not in base:
                base[k] = None

    return base


def build_digest(input_dir: Path, work_dir: Path, digest_name: str = "figure_case_digest.json") -> Tuple[Path, Dict[str, Any]]:
    entries, tree_issues, tree_complete = inventory_input_tree(input_dir)
    entry_by_path = {e["path"]: e for e in entries if e.get("kind") == "file"}
    input_issues: List[str] = list(tree_issues)

    # 1. Read case.json
    case_data: Dict[str, Any] = {}
    case_path = input_dir / "case.json"
    if not case_path.is_file() or case_path.is_symlink():
        input_issues.append("case.json is missing, unreadable, or a symlink")
    else:
        try:
            parsed_case = json.loads(case_path.read_text(encoding="utf-8"))
            if isinstance(parsed_case, dict):
                case_data = parsed_case
            else:
                input_issues.append("case.json root is not a JSON object")
        except Exception as exc:
            input_issues.append(f"Failed to parse case.json: {exc}")

    case_id = case_data.get("case_id")
    if not case_id or not str(case_id).strip():
        input_issues.append("case.json missing non-empty case_id")

    output_contract = case_data.get("output_contract")
    contract_meta = parse_contract_metadata(output_contract)
    if not contract_meta["present"]:
        input_issues.append("case.json missing output_contract")

    # 2. Read task.md
    task_md_info: Dict[str, Any] = {"present": False, "char_count": 0, "line_count": 0, "preview": ""}
    task_path = input_dir / "task.md"
    if task_path.is_file() and not task_path.is_symlink():
        try:
            task_txt = task_path.read_text(encoding="utf-8")
            task_md_info = {
                "present": True,
                "char_count": len(task_txt),
                "line_count": len(task_txt.splitlines()),
                "preview": task_txt[:600],
            }
        except Exception as exc:
            input_issues.append(f"Failed to read task.md: {exc}")
    else:
        input_issues.append("task.md is missing or unreadable")

    # 3. Load organizer_supplied_scope
    scope, scope_issues = load_scope(input_dir, entries, case_data)
    input_issues.extend(scope_issues)

    # 4. Verify required actual image files & other supplied images
    required_images_out: List[Dict[str, Any]] = []
    matched_image_paths: Set[str] = set()
    supplied_figure_to_files: Dict[str, List[str]] = {}

    def verify_one_image(rel_req: str, expected_sha: Optional[str], is_required: bool) -> Dict[str, Any]:
        norm_req = rel_req.lstrip("./").replace("\\", "/")
        resolved_rel: Optional[str] = None
        path_mismatch = False

        if norm_req in entry_by_path:
            resolved_rel = norm_req
        else:
            # Case-insensitive or basename fallback
            low_map = {p.lower(): p for p in entry_by_path}
            if norm_req.lower() in low_map:
                resolved_rel = low_map[norm_req.lower()]
                path_mismatch = True
            else:
                bname = Path(norm_req).name.lower()
                bmatches = [p for p in entry_by_path if Path(p).name.lower() == bname]
                if len(bmatches) == 1:
                    resolved_rel = bmatches[0]
                    path_mismatch = True

        rec: Dict[str, Any] = {
            "file": norm_req,
            "resolved_path": resolved_rel,
            "path_mismatch": path_mismatch,
            "is_required": is_required,
            "exists": False,
            "readable": False,
            "size_bytes": None,
            "expected_sha256": expected_sha,
            "actual_sha256": None,
            "sha256_match": None,
            "format": None,
            "width": None,
            "height": None,
            "mode": None,
            "dpi": None,
            "n_frames": None,
            "aspect_ratio": None,
            "pixel_decode_ok": None,
            "inspector_backend": None,
            "figure_key_hints": extract_filename_figure_hints(resolved_rel or norm_req),
            "visual_inspection_performed": False,
            "visual_inspection_note": (
                "Programmatic file/hash/metadata check only; agent MUST visually inspect image pixels before making visual claims."
            ),
            "status": "missing",
            "error": None,
        }

        if not resolved_rel:
            rec["error"] = f"Image file not found under input directory: {norm_req}"
            if is_required:
                input_issues.append(f"Required image missing: {norm_req}")
            return rec

        matched_image_paths.add(resolved_rel)
        fe = entry_by_path[resolved_rel]
        full_p = input_dir / resolved_rel
        rec["exists"] = True
        rec["size_bytes"] = fe.get("size_bytes")
        rec["actual_sha256"] = fe.get("sha256")
        if expected_sha:
            rec["sha256_match"] = (str(rec["actual_sha256"]).lower() == expected_sha.lower())
            if not rec["sha256_match"]:
                input_issues.append(
                    f"SHA-256 mismatch for {norm_req}: expected {expected_sha}, got {rec['actual_sha256']}"
                )

        if not fe.get("readable"):
            rec["status"] = "unreadable"
            rec["error"] = fe.get("error") or "File unreadable"
            if is_required:
                input_issues.append(f"Required image unreadable: {norm_req}")
            return rec

        meta = inspect_image_metadata(full_p)
        rec.update({
            "format": meta.get("format"),
            "width": meta.get("width"),
            "height": meta.get("height"),
            "mode": meta.get("mode"),
            "dpi": meta.get("dpi"),
            "n_frames": meta.get("n_frames"),
            "pixel_decode_ok": meta.get("pixel_decode_ok"),
            "inspector_backend": meta.get("inspector_backend"),
            "error": meta.get("error"),
        })
        if rec["width"] and rec["height"]:
            rec["aspect_ratio"] = round(float(rec["width"]) / float(rec["height"]), 4)

        decode_ok = (meta.get("pixel_decode_ok") is True) or (
            meta.get("pixel_decode_ok") is None and meta.get("header_valid") is True
        )
        rec["readable"] = decode_ok

        if not decode_ok:
            rec["status"] = "unreadable"
            if is_required:
                input_issues.append(f"Required image failed decode/header check ({norm_req}): {meta.get('error')}")
        elif rec["sha256_match"] is False:
            rec["status"] = "sha256_mismatch"
        else:
            rec["status"] = "ok"

        for fk in rec["figure_key_hints"]:
            supplied_figure_to_files.setdefault(fk, [])
            if resolved_rel not in supplied_figure_to_files[fk]:
                supplied_figure_to_files[fk].append(resolved_rel)

        return rec

    for req_img in scope["required_actual_image_files"]:
        required_images_out.append(verify_one_image(req_img["file"], req_img.get("expected_sha256"), is_required=True))

    other_images_out: List[Dict[str, Any]] = []
    for e in entries:
        if e.get("kind") == "file" and e.get("category") == "image" and e["path"] not in matched_image_paths:
            other_images_out.append(verify_one_image(e["path"], None, is_required=False))

    # 5. Load material.json and extract literal source tables
    records, material_rel, mat_issues = load_material_records(input_dir, entries, case_data)
    input_issues.extend(mat_issues)

    rec_by_id = {r["paragraph_id"]: r for r in records}
    req_table_ids: List[str] = list(scope["required_literal_source_table_ids"])
    req_table_set = set(req_table_ids)

    extracted_tables: List[Dict[str, Any]] = []
    missing_required_table_ids: List[str] = []
    extracted_table_ids: Set[str] = set()

    # First extract all required literal source tables in declared order
    for tid in req_table_ids:
        if tid in rec_by_id:
            extracted_tables.append(parse_literal_table(rec_by_id[tid], is_required=True))
            extracted_table_ids.add(tid)
        else:
            missing_required_table_ids.append(tid)
            input_issues.append(f"Required literal source table ID not found in material.json: {tid}")

    # Then extract any additional table-like blocks in material.json
    for rec in records:
        if rec["paragraph_id"] not in extracted_table_ids and is_table_like_record(rec):
            extracted_tables.append(parse_literal_table(rec, is_required=False))
            extracted_table_ids.add(rec["paragraph_id"])

    # Attach body-text mentions to each extracted table
    for tbl in extracted_tables:
        lbl = tbl.get("table_label")
        if not lbl:
            continue
        pat = re.compile(rf"\b{re.escape(lbl)}\b", re.IGNORECASE)
        for rec in records:
            if rec["paragraph_id"] == tbl["paragraph_id"]:
                continue
            if pat.search(rec["raw_text"]):
                tbl["body_mentions"].append({
                    "paragraph_id": rec["paragraph_id"],
                    "section": rec.get("section"),
                    "excerpt": rec["raw_text"][:240],
                })

    # 6. Separate figure captions/mentions: supplied vs cited_but_unprovided_figures
    fig_buckets: Dict[str, Dict[str, Any]] = {}
    for rec in records:
        txt = rec["raw_text"]
        if not txt:
            continue
        mentions = extract_figure_mentions(txt)
        if not mentions:
            continue
        is_cap = (
            rec["kind"] in ("figure", "caption", "figure_caption", "fig_caption")
            or bool(FIG_CAPTION_START_RE.match(txt))
        )
        # If paragraph starts with a specific figure caption (e.g. "Fig 2. ..."), only mark THAT leading figure as caption
        leading_fig: Optional[str] = None
        if FIG_CAPTION_START_RE.match(txt):
            lead_m = extract_figure_mentions(txt[:40])
            if lead_m:
                leading_fig = lead_m[0][0]

        for canon_fig, variant in mentions:
            b = fig_buckets.setdefault(canon_fig, {
                "figure_label": canon_fig,
                "mentioned_variants": [],
                "caption_paragraphs": [],
                "body_mentions": [],
                "_seen_cap": set(),
                "_seen_body": set(),
            })
            if variant not in b["mentioned_variants"]:
                b["mentioned_variants"].append(variant)
            treat_as_caption = (leading_fig == canon_fig) if leading_fig else is_cap
            pid = rec["paragraph_id"]
            if treat_as_caption:
                if pid not in b["_seen_cap"]:
                    b["_seen_cap"].add(pid)
                    b["caption_paragraphs"].append({
                        "paragraph_id": pid,
                        "section": rec.get("section"),
                        "page": rec.get("page"),
                        "text": txt,
                    })
            else:
                if pid not in b["_seen_body"] and pid not in b["_seen_cap"]:
                    b["_seen_body"].add(pid)
                    b["body_mentions"].append({
                        "paragraph_id": pid,
                        "section": rec.get("section"),
                        "page": rec.get("page"),
                        "excerpt": txt[:280],
                    })

    supplied_figure_context: List[Dict[str, Any]] = []
    cited_but_unprovided_figures: List[Dict[str, Any]] = []

    def _fig_sort_key(fk: str) -> Tuple[int, int, str]:
        m = re.search(r"(S?)(\d+)", fk, re.I)
        if m:
            return (1 if m.group(1) else 0, int(m.group(2)), fk)
        return (2, 0, fk)

    for fk in sorted(fig_buckets.keys(), key=_fig_sort_key):
        b = fig_buckets[fk]
        matched_files = supplied_figure_to_files.get(fk, [])
        clean_entry = {
            "figure_label": b["figure_label"],
            "mentioned_variants": b["mentioned_variants"],
            "caption_paragraph_ids": [c["paragraph_id"] for c in b["caption_paragraphs"]],
            "body_mention_paragraph_ids": [m["paragraph_id"] for m in b["body_mentions"]],
        }
        if matched_files:
            supplied_figure_context.append({
                **clean_entry,
                "supplied_image_files": matched_files,
                "pixels_supplied": True,
                "caption_paragraphs": b["caption_paragraphs"],
                "body_mentions": b["body_mentions"],
            })
        else:
            cited_but_unprovided_figures.append({
                **clean_entry,
                "pixels_supplied": False,
                "must_not_reconstruct": True,
                "does_not_downgrade_answered_status": True,
                "caption_excerpts": [
                    {"paragraph_id": c["paragraph_id"], "excerpt": c["text"][:300]}
                    for c in b["caption_paragraphs"]
                ],
                "note": (
                    "Cited in text/captions only; no pixel file supplied. Record as unprovided gap; "
                    "NEVER reconstruct points/axes/error bars and NEVER downgrade status from 'answered' to 'partial'."
                ),
            })

    # 7. Collect all valid source_ids for deterministic anchor auditing
    valid_source_ids: List[str] = []
    seen_sids: Set[str] = set()

    def add_sid(val: Optional[str]) -> None:
        if val and str(val).strip():
            s = str(val).strip()
            if s not in seen_sids:
                seen_sids.add(s)
                valid_source_ids.append(s)

    for rec in records:
        add_sid(rec["paragraph_id"])
        add_sid(rec.get("source_document_id"))
    for img in required_images_out + other_images_out:
        add_sid(img["file"])
        if img.get("resolved_path"):
            add_sid(img["resolved_path"])
            add_sid(Path(img["resolved_path"]).name)
        add_sid(Path(img["file"]).name)
    for e in entries:
        if e.get("kind") == "file":
            add_sid(e["path"])
    if isinstance(case_data.get("source"), dict):
        add_sid(case_data["source"].get("paper_id"))
        add_sid(case_data["source"].get("doi"))
    add_sid(scope.get("id"))

    # 8. Summarize intake health & status guidance
    req_images_ok = all(img["status"] == "ok" for img in required_images_out)
    req_tables_ok = len(missing_required_table_ids) == 0
    has_required_failures = (not req_images_ok) or (not req_tables_ok) or (not case_id) or (not contract_meta["present"])

    if has_required_failures:
        status_guidance = (
            "Intake detected missing/unreadable/SHA-mismatched required assets or contract errors. "
            "Do NOT claim status='answered'; report honest 'input_error' or 'partial' documenting exact asset failures."
        )
    else:
        status_guidance = (
            "All required supplied images and literal source tables passed deterministic intake verification. "
            "After visually inspecting every required image and auditing all literal tables, claims, and uncertainties, "
            "set status='answered' (do NOT downgrade to 'partial' merely because cited_but_unprovided_figures exist)."
        )

    digest: Dict[str, Any] = {
        "digest_version": "scientific-figure-intake/v2",
        "input_dir": str(input_dir),
        "case_id": case_id,
        "topic_id": case_data.get("topic_id"),
        "topic_title": case_data.get("topic_title"),
        "domain": scope.get("actual_scientific_domain") or case_data.get("domain"),
        "case_input_version": case_data.get("case_input_version"),
        "material_version": case_data.get("material_version"),
        "source_paper": case_data.get("source") if isinstance(case_data.get("source"), dict) else {},
        "task_instruction": case_data.get("task_instruction"),
        "task_md": task_md_info,
        "output_contract": output_contract,
        "output_contract_meta": contract_meta,
        "organizer_supplied_scope": scope,
        "material_json_path": material_rel,
        "material_paragraph_count": len(records),
        "required_actual_images": required_images_out,
        "other_supplied_images": other_images_out,
        "required_literal_source_table_ids": req_table_ids,
        "missing_required_table_ids": missing_required_table_ids,
        "extracted_tables": extracted_tables,
        "supplied_figure_context": supplied_figure_context,
        "cited_but_unprovided_figures": cited_but_unprovided_figures,
        "valid_source_ids": valid_source_ids,
        "file_inventory": entries,
        "intake_health": {
            "inventory_complete": tree_complete,
            "required_images_total": len(required_images_out),
            "required_images_ok": sum(1 for i in required_images_out if i["status"] == "ok"),
            "all_required_images_ok": req_images_ok,
            "required_tables_total": len(req_table_ids),
            "required_tables_found": len(req_table_ids) - len(missing_required_table_ids),
            "all_required_tables_found": req_tables_ok,
            "extra_tables_extracted": sum(1 for t in extracted_tables if not t["is_required"]),
            "cited_unprovided_figure_count": len(cited_but_unprovided_figures),
            "has_required_failures": has_required_failures,
            "input_issues": input_issues,
            "status_guidance": status_guidance,
        },
    }

    work_dir.mkdir(parents=True, exist_ok=True)
    digest_path = work_dir / digest_name
    digest_path.write_text(json.dumps(digest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return digest_path, digest


def print_checklist(digest_path: Path, digest: Dict[str, Any]) -> None:
    health = digest["intake_health"]
    cmeta = digest["output_contract_meta"]
    print(f"=== FIGURE CASE INTAKE DIGEST ===")
    print(f"Digest written : {digest_path}")
    print(f"Case ID        : {digest.get('case_id')} | Domain: {digest.get('domain')}")
    print(f"Contract keys  : {cmeta.get('required_top_level_keys')} | Status enum: {cmeta.get('allowed_status_values')}")
    print(f"Claim fields   : {cmeta.get('claim_required_fields') or ['kind', 'evidence', 'source_id', 'location']}")
    print("")
    print(f"[Required Actual Images: {health['required_images_ok']}/{health['required_images_total']} OK]")
    for img in digest["required_actual_images"]:
        dims = f"{img['width']}x{img['height']}" if img["width"] and img["height"] else "unknown"
        sha_st = "match" if img["sha256_match"] is True else ("MISMATCH" if img["sha256_match"] is False else "unchecked")
        print(
            f"  - {img['file']} | status={img['status']} | {img['format']} {dims} mode={img['mode']} "
            f"dpi={img['dpi']} | sha256={sha_st} | visual_inspected=False (ACTION: inspect pixels!)"
        )
    if digest["other_supplied_images"]:
        print(f"[Other Supplied Images: {len(digest['other_supplied_images'])}]")
        for img in digest["other_supplied_images"]:
            print(f"  - {img['file']} | status={img['status']} | {img['format']} {img['width']}x{img['height']}")
    print("")
    print(f"[Literal Source Tables: {health['required_tables_found']}/{health['required_tables_total']} required, +{health['extra_tables_extracted']} extra]")
    for tbl in digest["extracted_tables"]:
        req_tag = "REQUIRED" if tbl["is_required"] else "extra"
        print(
            f"  - {tbl['table_id']} ({req_tag}) | label={tbl['table_label']} | fmt={tbl['parse_format']} | "
            f"rows={tbl['row_count']} cols={tbl['column_count']} | missing_cells={len(tbl['missing_cells'])} | "
            f"units={tbl['unit_annotations']}"
        )
    if digest["missing_required_table_ids"]:
        print(f"  ! MISSING REQUIRED TABLE IDS: {digest['missing_required_table_ids']}")
    print("")
    if digest["supplied_figure_context"]:
        print("[Supplied Figure Captions & Mentions]")
        for sc in digest["supplied_figure_context"]:
            print(
                f"  - {sc['figure_label']} -> {sc['supplied_image_files']} | "
                f"captions={sc['caption_paragraph_ids']} | body_mentions={sc['body_mention_paragraph_ids']}"
            )
    if digest["cited_but_unprovided_figures"]:
        print(f"[Cited-But-Unprovided Figures (GAP ONLY - DO NOT RECONSTRUCT, DO NOT DOWNGRADE 'answered'): {len(digest['cited_but_unprovided_figures'])}]")
        for uf in digest["cited_but_unprovided_figures"]:
            print(
                f"  - {uf['figure_label']} | captions={uf['caption_paragraph_ids']} | "
                f"body_mentions={uf['body_mention_paragraph_ids']}"
            )
    if health["input_issues"]:
        print("")
        print("[Input Issues]")
        for iss in health["input_issues"]:
            print(f"  ! {iss}")
    print("")
    print(f"Status Guidance: {health['status_guidance']}")


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Intake scientific figure case, verify assets, and extract literal source tables.")
    parser.add_argument("--input-dir", required=True, help="Path to /input directory")
    parser.add_argument("--work-dir", required=True, help="Path to /app/work directory")
    parser.add_argument("--digest-name", default="figure_case_digest.json", help="Output digest filename inside work-dir")
    parser.add_argument(
        "--bootstrap-output",
        default=None,
        help="Optional path (e.g. /app/output/result.json) to write an honest early partial skeleton if absent",
    )
    args = parser.parse_args(argv)

    digest_path, digest = build_digest(Path(args.input_dir), Path(args.work_dir), digest_name=args.digest_name)

    if args.bootstrap_output:
        out_p = Path(args.bootstrap_output)
        should_write = not out_p.exists()
        if not should_write:
            try:
                existing = json.loads(out_p.read_text(encoding="utf-8"))
                if isinstance(existing, dict) and isinstance(existing.get("result"), dict) and existing["result"].get("bootstrap_only"):
                    should_write = True
            except Exception:
                should_write = False
        if should_write:
            out_p.parent.mkdir(parents=True, exist_ok=True)
            skeleton = build_bootstrap_skeleton(digest)
            out_p.write_text(json.dumps(skeleton, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print_checklist(digest_path, digest)
    return 0 if not digest["intake_health"]["has_required_failures"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
