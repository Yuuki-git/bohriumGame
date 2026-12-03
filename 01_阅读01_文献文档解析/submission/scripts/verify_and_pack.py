#!/usr/bin/env python3
"""Step 7: Deterministic Self-Audit, Contract Resolution & Non-Blocking Harbor Packer (V3).

Audits parsed outputs for:
- Anchor validity (PDF page+bbox OR non-PDF location_type+paragraph_id/line_span with page=null)
- Reading-order sanity (multi-column band monotonicity)
- Running header/footer leakage into body prose
- Unmapped CID/PUA/replacement glyph counts & locations
- OCR / scanned / image-only pages and raster tables
- Structural coverage (title, authors, abstract, sections, tables, equations, captions, footnotes, refs)
- Zero output_contract placeholder/null leakage & compact result.json enforcement (< 60 KB)

NEVER blocks export on non-fatal warnings; always writes valid /app/output/result.json,
audit_report.json, audit_report.md, and any requested mirrored deliverable filenames.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import re
import shutil
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

from _common import (
    compact_result_payload,
    discover_requested_output_files,
    extract_contract_field_specs,
    find_contract_placeholder_leaks,
    normalize_text,
    preserve_output_contract,
    read_json,
    utc_now_iso,
    write_json_atomic,
    write_text_atomic,
)
from structure_builder import build_document_structure
from table_extractor import is_likely_table_caption

NON_PDF_LOCATION_TYPES = {
    "jats_paragraph_id",
    "material_paragraph_id",
    "docx_paragraph_index",
    "line_span",
    "inline_case_field",
}

CASE_TO_LEGACY_STATUS = {
    "complete": "completed",
    "incomplete": "partial",
    "blocked": "blocked",
    "failed": "failed",
}

# Case-sensitive scientific units ordered longest-first for magnitude-aware numeric grounding
_UNITS_ORDERED = [
    "mS/cm", "S/cm", "S/m", "mAh/g", "Wh/kg", "W/kg", "mW/cm2", "mA/cm2", "mW/cm²", "mA/cm²",
    "mg/mL", "mg/ml", "μg/mL", "µg/mL", "ug/mL", "g/L", "g/l", "mol/L", "mmol/L", "g/cm3", "g/cm³",
    "kg/m3", "kg/m³", "mV/s", "V/s", "K/min", "°C/min", "℃/min", "km/h", "m/s",
    "wt%", "vol%", "at%", "mol%", "%", "ppm", "ppb",
    "GPa", "MPa", "kPa", "mPa", "μPa", "µPa", "uPa", "Pa", "bar", "mbar", "atm", "Torr", "mmHg", "psi",
    "THz", "GHz", "MHz", "kHz", "mHz", "Hz",
    "TeV", "GeV", "MeV", "keV", "meV", "eV",
    "GW", "MW", "kW", "mW", "μW", "µW", "uW", "nW", "W",
    "GJ", "MJ", "kJ", "mJ", "μJ", "µJ", "uJ", "J", "kcal", "cal",
    "kV", "mV", "μV", "µV", "uV", "V",
    "kA", "mA", "μA", "µA", "uA", "nA", "pA", "A",
    "MN", "kN", "mN", "μN", "µN", "uN", "N",
    "MΩ", "kΩ", "mΩ", "Ω", "ohm",
    "mF", "μF", "µF", "uF", "nF", "pF", "F",
    "mH", "μH", "µH", "uH", "H",
    "mT", "μT", "µT", "T",
    "km", "cm", "mm", "μm", "µm", "um", "nm", "pm", "fm", "m",
    "kg", "mg", "μg", "µg", "ug", "ng", "pg", "fg", "g",
    "mL", "ml", "μL", "µL", "uL", "ul", "dL", "nL", "L",
    "mmol", "μmol", "µmol", "umol", "nmol", "pmol", "mol",
    "mM", "μM", "µM", "uM", "nM", "pM", "M",
    "MDa", "kDa", "Da",
    "hrs", "hr", "mins", "min", "secs", "sec", "ms", "μs", "µs", "us", "ns", "ps", "fs", "h", "s",
    "°C", "℃", "°F", "℉", "K",
    "rpm", "dpi", "pt", "px",
]
_UNIT_ALT = "|".join(re.escape(u) for u in _UNITS_ORDERED)
QUANTITY_RE = re.compile(
    r"(?<![A-Za-z0-9_.\-])"
    r"(?P<num>[+-]?\d+(?:,\d{3})*(?:\.\d+)?(?:[eE][+-]?\d+)?)"
    r"(?:\s*(?P<unit>(?:" + _UNIT_ALT + r"))(?![A-Za-z0-9_]))?"
)
_ANCHOR_STRIP_RE = re.compile(r"\[[^\]\n]{1,140}\|[^\]\n]{1,140}\]")
_CITE_BRACKET_RE = re.compile(r"\[\s*\d{1,4}(?:\s*[-–,]\s*\d{1,4})*\s*\]")
_STRUCT_LOC_RE = re.compile(
    r"\b(?:Table|Tab\.|Figure|Fig\.|Section|Sec\.|Eq\.?|Equation|Page|Pages|p\.|pp\.|Doc|Document|Chapter|Step|Line|Lines)\s*"
    r"\(?\s*[A-Za-z]?\d+(?:[.\-]\d+)*\s*\)?",
    re.IGNORECASE,
)
_ISO_DATE_RE = re.compile(r"\b\d{4}-\d{2}-\d{2}(?:T\d{2}:\d{2}:\d{2}Z?)?\b")
_INTERNAL_ID_RE = re.compile(r"\b(?:p\d+_b\d+|p\d+_t\d+|doc\d+|sec_\d+|eq_\d+|ref_\d+|mat_p\d+|p-m\d+|D\d+-)\b")

_SI_PREFIX_MULT = {
    "f": 1e-15, "p": 1e-12, "n": 1e-9, "μ": 1e-6, "m": 1e-3,
    "c": 1e-2, "d": 1e-1, "": 1.0, "k": 1e3, "M": 1e6, "G": 1e9, "T": 1e12,
}
_SI_BASE_SET = {
    "Pa", "Hz", "eV", "mol", "g", "m", "s", "A", "V", "W", "J", "N", "L", "S", "T", "F", "H", "Ω", "Da", "M", "bar",
}
_TIME_UNIT_SCALE = {
    "fs": 1e-15, "ps": 1e-12, "ns": 1e-9, "μs": 1e-6, "ms": 1e-3,
    "s": 1.0, "sec": 1.0, "secs": 1.0,
    "min": 60.0, "mins": 60.0, "h": 3600.0, "hr": 3600.0, "hrs": 3600.0,
}
_NON_CLAIM_SCALAR_SUFFIXES = (
    "_count", "_id", "_ids", "_version", "_tag", "_path", "_file", "_score", "_index", "_status", "_timestamp",
)
_ANSWER_LIKE_KEYS = {
    "answer", "answers", "reading_answer", "qa", "qa_results", "response", "responses",
    "claim", "claims", "finding", "findings", "key_findings", "value", "values",
    "measurement", "measurements", "result", "results", "explanation", "rationale",
    "parameter", "parameters", "conclusion", "conclusions", "summary_answer",
}
_NON_CLAIM_ENVELOPE_KEYS = {
    "case_id", "output_contract", "status", "parse_status", "case_status", "status_reason",
    "generated_at", "summary", "documents", "parsed_result", "document_structure",
    "sources", "uncertainty", "missing_information", "change_records", "audit_summary",
    "verification", "artifacts", "deliverables", "sections", "tables", "stitched_tables",
    "equations", "figures", "figure_captions", "table_captions", "footnotes", "references",
    "running_elements", "blocks", "pages", "triage", "ocr", "parsed_text", "full_text",
    "markdown", "document_markdown", "metadata", "title", "authors", "affiliations",
    "abstract", "keywords",
}


def _canonicalize_unit(raw_unit: Optional[str]) -> Tuple[Optional[str], float]:
    """Map a unit string to (canonical_dimension, multiplier) preserving strict SI prefix case."""
    if not raw_unit:
        return None, 1.0
    u = raw_unit.strip()
    if not u:
        return None, 1.0
    # Normalize micro symbol variants and temperature symbols (preserve case of m vs M, k vs K, etc.)
    u = u.replace("µ", "μ").replace("℃", "°C").replace("℉", "°F")
    u = u.replace("cm2", "cm²").replace("cm3", "cm³").replace("m3", "m³")
    u = u.replace("/ml", "/mL").replace("/l", "/L")
    if u in ("ml",):
        u = "mL"
    elif u in ("ul", "μl", "uL"):
        u = "μL"
    elif u.startswith("u") and len(u) >= 2 and u[1:] in _SI_BASE_SET:
        u = "μ" + u[1:]
    if u == "ohm":
        u = "Ω"

    if u in _TIME_UNIT_SCALE:
        return "dim:s", _TIME_UNIT_SCALE[u]
    if u == "kcal":
        return "dim:cal", 1e3
    if u == "cal":
        return "dim:cal", 1.0
    if u == "ppm":
        return "dim:ppm_ppb", 1e-6
    if u == "ppb":
        return "dim:ppm_ppb", 1e-9
    if u in ("%", "wt%", "vol%", "at%", "mol%", "°C", "°F", "K", "atm", "Torr", "mmHg", "psi", "rpm", "dpi", "pt", "px"):
        return f"unit:{u}", 1.0
    if "/" in u:
        return f"compound:{u}", 1.0
    if u in _SI_BASE_SET:
        return f"dim:{u}", 1.0
    if len(u) >= 2 and u[0] in _SI_PREFIX_MULT and u[1:] in _SI_BASE_SET:
        return f"dim:{u[1:]}", _SI_PREFIX_MULT[u[0]]
    return f"unit:{u}", 1.0


def _extract_quantities(text: str) -> List[Dict[str, Any]]:
    """Extract numeric quantities with optional case-sensitive scientific units after stripping locators."""
    if not text:
        return []
    cleaned = _ANCHOR_STRIP_RE.sub(" ", text)
    cleaned = _CITE_BRACKET_RE.sub(" ", cleaned)
    cleaned = _STRUCT_LOC_RE.sub(" ", cleaned)
    cleaned = _ISO_DATE_RE.sub(" ", cleaned)
    cleaned = _INTERNAL_ID_RE.sub(" ", cleaned)

    quantities: List[Dict[str, Any]] = []
    for m in QUANTITY_RE.finditer(cleaned):
        num_s = m.group("num")
        unit_s = m.group("unit")
        try:
            val = float(num_s.replace(",", ""))
        except ValueError:
            continue
        dim, mult = _canonicalize_unit(unit_s)
        quantities.append({
            "raw": (f"{num_s} {unit_s}" if unit_s else num_s).strip(),
            "value": val,
            "unit": unit_s,
            "dim": dim,
            "scaled": val * mult,
        })
    return quantities


def _quantity_matches_pool(q: Dict[str, Any], pool: List[Dict[str, Any]], rel_tol: float = 1e-3) -> bool:
    """Return True if quantity q matches any target quantity with unit & magnitude fidelity."""
    q_dim = q.get("dim")
    q_scaled = float(q["scaled"])
    q_val = float(q["value"])
    for cand in pool:
        if q_dim is not None:
            # Unit-bearing claim MUST match same dimension AND scaled magnitude (e.g. 50 kPa != 50 MPa!)
            if cand.get("dim") != q_dim:
                continue
            c_scaled = float(cand["scaled"])
            denom = max(1e-12, abs(q_scaled), abs(c_scaled))
            if abs(q_scaled - c_scaled) / denom <= rel_tol:
                return True
        else:
            # Unitless numeric claim matches any occurrence of the same numeric value
            c_val = float(cand["value"])
            denom = max(1e-12, abs(q_val), abs(c_val))
            if abs(q_val - c_val) / denom <= rel_tol:
                return True
    return False


def _norm_quote_str(s: str, strip_script_braces: bool = False) -> str:
    t = normalize_text(s or "")
    t = t.replace("\u2018", "'").replace("\u2019", "'").replace("\u201c", '"').replace("\u201d", '"')
    t = t.replace("\u2013", "-").replace("\u2014", "-").replace("\u2212", "-")
    if strip_script_braces:
        t = re.sub(r"[_^]\{([^}]*)\}", r"\1", t)
    t = re.sub(r"\s+", " ", t).strip().lower()
    return t


_HEADER_UNIT_RE = re.compile(
    r"(?:[\(\[\{]\s*(?P<u1>" + _UNIT_ALT + r")\s*[\)\]\}]|/\s*(?P<u2>" + _UNIT_ALT + r")(?![A-Za-z0-9_]))"
)


def _extract_header_unit(header_text: str) -> Optional[str]:
    """Extract an explicit unit declared in a table column header like 'Latency (ms)' or 'FE (%)'."""
    if not header_text:
        return None
    m = _HEADER_UNIT_RE.search(header_text)
    if not m:
        return None
    return m.group("u1") or m.group("u2")


def _index_table_with_header_units(tbl: Dict[str, Any], add_fn: Any) -> None:
    """Index table caption, cells, footnotes, and column-header-unit paired cell values."""
    p = tbl.get("page_pdf_index")
    add_fn(tbl.get("caption"), p)
    mat = tbl.get("matrix") or []
    hdr_rows = max(1, min(int(tbl.get("header_rows") or 1), len(mat))) if mat else 0
    col_units: Dict[int, str] = {}
    if mat and hdr_rows > 0:
        ncols = max((len(r) for r in mat[:hdr_rows] if isinstance(r, list)), default=0)
        for c in range(ncols):
            hdr_joined = " ".join(
                str(mat[r][c] or "")
                for r in range(hdr_rows)
                if isinstance(mat[r], list) and c < len(mat[r])
            )
            u = _extract_header_unit(hdr_joined)
            if u:
                col_units[c] = u
    for r_idx, row in enumerate(mat):
        if not isinstance(row, list):
            continue
        add_fn(" ".join(str(c or "") for c in row), p)
        if r_idx >= hdr_rows and col_units:
            paired = [
                f"{str(row[c]).strip()} {col_units[c]}"
                for c in range(len(row))
                if c in col_units and str(row[c] or "").strip()
            ]
            if paired:
                add_fn(" ; ".join(paired), p)
    for fn in tbl.get("footnotes") or []:
        if isinstance(fn, dict):
            add_fn(fn.get("text"), p)


def _build_source_text_index(
    parsed: Optional[Dict[str, Any]],
    tables_doc: Optional[Dict[str, Any]] = None,
    ocr_doc: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Collect raw (case-preserved) and quote-normalized text by page and document-wide."""
    all_parts: List[str] = []
    by_page_parts: Dict[int, List[str]] = {}

    def add(txt: Optional[str], page: Optional[int] = None) -> None:
        if not txt or not isinstance(txt, str):
            return
        s = txt.strip()
        if not s:
            return
        all_parts.append(s)
        if isinstance(page, int):
            by_page_parts.setdefault(page, []).append(s)

    if isinstance(parsed, dict):
        meta = parsed.get("metadata") if isinstance(parsed.get("metadata"), dict) else {}
        add(meta.get("title"), 1 if parsed.get("pages") else None)
        add(meta.get("authors"), 1 if parsed.get("pages") else None)
        add(meta.get("abstract"), 1 if parsed.get("pages") else None)
        for aff in meta.get("affiliations") or []:
            if isinstance(aff, dict):
                add(aff.get("text"), aff.get("page_pdf_index"))
        for b in parsed.get("blocks") or []:
            if isinstance(b, dict):
                add(b.get("text"), b.get("page_pdf_index"))
                add(b.get("raw_text"), b.get("page_pdf_index"))
        for eq in parsed.get("equations") or []:
            if isinstance(eq, dict):
                add(eq.get("expression"), eq.get("page_pdf_index"))
                add(eq.get("raw_text"), eq.get("page_pdf_index"))
        for coll in ("figure_captions", "table_captions", "footnotes", "references"):
            for it in parsed.get(coll) or []:
                if isinstance(it, dict):
                    add(it.get("text") or it.get("caption") or it.get("raw_text"), it.get("page_pdf_index"))
        for t in parsed.get("tables") or []:
            if isinstance(t, dict):
                _index_table_with_header_units(t, add)
        for st in parsed.get("stitched_tables") or []:
            if isinstance(st, dict):
                _index_table_with_header_units(st, add)
        for op in parsed.get("ocr_pages") or []:
            if isinstance(op, dict):
                add(op.get("text"), op.get("page_pdf_index"))

    if isinstance(tables_doc, dict):
        for t in tables_doc.get("tables") or []:
            if isinstance(t, dict):
                _index_table_with_header_units(t, add)
    if isinstance(ocr_doc, dict):
        for op in ocr_doc.get("pages") or []:
            if isinstance(op, dict):
                add(op.get("text"), op.get("page_pdf_index"))

    full_raw = "\n".join(all_parts)
    page_raw = {p: "\n".join(ps) for p, ps in by_page_parts.items()}
    return {
        "full_raw": full_raw,
        "full_norm": _norm_quote_str(full_raw, strip_script_braces=False),
        "full_norm_flat": _norm_quote_str(full_raw, strip_script_braces=True),
        "full_quantities": _extract_quantities(full_raw),
        "page_raw": page_raw,
        "page_norm": {p: _norm_quote_str(s, strip_script_braces=False) for p, s in page_raw.items()},
        "page_norm_flat": {p: _norm_quote_str(s, strip_script_braces=True) for p, s in page_raw.items()},
        "page_quantities": {p: _extract_quantities(s) for p, s in page_raw.items()},
    }


def _collect_claim_items(
    packed: Dict[str, Any],
    explicit_keys: Sequence[str],
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Collect verbatim quote items and numeric claim items from custom/patched contract values."""
    quotes: List[Dict[str, Any]] = []
    numeric_claims: List[Dict[str, Any]] = []

    inspect_keys = set(explicit_keys)
    for k in packed:
        if k not in _NON_CLAIM_ENVELOPE_KEYS:
            inspect_keys.add(k)
    # Also inspect evidence / answers if explicitly supplied in contract_values
    for k in explicit_keys:
        if k in packed:
            inspect_keys.add(k)

    def walk(node: Any, key_name: str, in_explicit: bool, inherited_quote: Optional[str], inherited_page: Optional[int]) -> None:
        kl = key_name.lower()
        if isinstance(node, dict):
            q_txt = None
            for qk in ("quote", "verbatim_quote", "excerpt", "source_quote"):
                if isinstance(node.get(qk), str) and node[qk].strip():
                    q_txt = node[qk].strip()
                    break
            p_val = node.get("page") if isinstance(node.get("page"), int) else (
                node.get("page_pdf_index") if isinstance(node.get("page_pdf_index"), int) else inherited_page
            )
            if q_txt is not None:
                quotes.append({"field": key_name, "quote": q_txt, "page": p_val})

            # Structured {value: 50, unit: "kPa"} pair
            if "value" in node and "unit" in node and isinstance(node.get("unit"), str) and node["unit"].strip():
                val_raw = node.get("value")
                if isinstance(val_raw, (int, float)) and not isinstance(val_raw, bool):
                    combo = f"{val_raw} {node['unit'].strip()}"
                    for qty in _extract_quantities(combo):
                        numeric_claims.append({
                            "field": key_name,
                            "quantity": qty,
                            "quote": q_txt or inherited_quote,
                            "page": p_val,
                        })
                elif isinstance(val_raw, str) and val_raw.strip():
                    combo = f"{val_raw.strip()} {node['unit'].strip()}"
                    for qty in _extract_quantities(combo):
                        numeric_claims.append({
                            "field": key_name,
                            "quantity": qty,
                            "quote": q_txt or inherited_quote,
                            "page": p_val,
                        })

            for sk, sv in node.items():
                if sk in ("quote", "verbatim_quote", "excerpt", "source_quote", "unit", "page", "page_pdf_index", "bbox", "doc_id", "block_id", "paragraph_id", "location_type", "kind", "id"):
                    continue
                if sk == "value" and "unit" in node and isinstance(node.get("unit"), str) and node["unit"].strip():
                    continue
                walk(sv, f"{key_name}.{sk}" if key_name else sk, in_explicit, q_txt or inherited_quote, p_val)

        elif isinstance(node, list):
            for idx, item in enumerate(node):
                walk(item, f"{key_name}[{idx}]", in_explicit, inherited_quote, inherited_page)

        elif isinstance(node, str) and node.strip():
            # Check whether this string should undergo numeric grounding
            base_k = kl.split(".")[-1].split("[")[0]
            if base_k.endswith(_NON_CLAIM_SCALAR_SUFFIXES) and not any(q.get("unit") for q in _extract_quantities(node)):
                return
            qs = _extract_quantities(node)
            if not qs:
                return
            is_answer_context = (
                in_explicit
                or base_k in _ANSWER_LIKE_KEYS
                or inherited_quote is not None
                or any(q.get("unit") is not None for q in qs)
            )
            if is_answer_context:
                for q in qs:
                    # For non-answer custom keys that aren't explicitly patched, only require unit-bearing quantities
                    if not in_explicit and base_k not in _ANSWER_LIKE_KEYS and inherited_quote is None and q.get("unit") is None:
                        continue
                    numeric_claims.append({
                        "field": key_name,
                        "quantity": q,
                        "quote": inherited_quote,
                        "page": inherited_page,
                    })

    for k in sorted(inspect_keys):
        if k not in packed:
            continue
        # Skip auto-mapped evidence anchors generated by pipeline unless explicitly provided via contract_values
        if k in ("evidence", "evidence_locations", "anchors", "quotes") and k not in explicit_keys:
            continue
        walk(packed[k], k, k in explicit_keys, None, None)

    return quotes, numeric_claims


def _run_grounding_checks(
    packed: Dict[str, Any],
    explicit_keys: Sequence[str],
    source_index: Dict[str, Any],
    has_pdf_pages: bool,
    page_count: int,
) -> Tuple[Dict[str, str], Dict[str, str]]:
    """Run verbatim_quote_grounding and unit/magnitude-aware numeric_grounding checks."""
    quotes, numeric_claims = _collect_claim_items(packed, explicit_keys)

    # 1. Verbatim quote grounding
    if not quotes:
        quote_check = {
            "status": "pass",
            "detail": "No external verbatim quote claims supplied to verify.",
        }
    else:
        bad_quotes: List[str] = []
        for qitem in quotes:
            q_raw = qitem["quote"]
            q_norm = _norm_quote_str(q_raw, strip_script_braces=False)
            q_flat = _norm_quote_str(q_raw, strip_script_braces=True)
            p = qitem.get("page")
            if not q_norm:
                continue
            matched = False
            if isinstance(p, int) and has_pdf_pages:
                if 1 <= p <= max(1, page_count):
                    p_norm = source_index["page_norm"].get(p, "")
                    p_flat = source_index["page_norm_flat"].get(p, "")
                    if q_norm in p_norm or q_flat in p_flat:
                        matched = True
                if not matched:
                    in_doc = (q_norm in source_index["full_norm"]) or (q_flat in source_index["full_norm_flat"])
                    if in_doc:
                        bad_quotes.append(f"{qitem['field']}: quote not found on cited page {p} (exists elsewhere)")
                    else:
                        bad_quotes.append(f"{qitem['field']}: quote {q_raw[:60]!r} not found in source text")
            else:
                if q_norm in source_index["full_norm"] or q_flat in source_index["full_norm_flat"]:
                    matched = True
                else:
                    bad_quotes.append(f"{qitem['field']}: quote {q_raw[:60]!r} not found in source text")
        if bad_quotes:
            quote_check = {
                "status": "fail",
                "detail": f"{len(bad_quotes)}/{len(quotes)} verbatim quote(s) failed grounding: " + "; ".join(bad_quotes[:3]),
            }
        else:
            quote_check = {
                "status": "pass",
                "detail": f"Verified {len(quotes)}/{len(quotes)} verbatim quote(s) against normalized source text.",
            }

    # 2. Unit & magnitude-aware numeric grounding
    if not numeric_claims:
        num_check = {
            "status": "pass",
            "detail": "No external numeric/unit claims supplied to verify.",
        }
    else:
        bad_nums: List[str] = []
        for nc in numeric_claims:
            qty = nc["quantity"]
            cited_q = nc.get("quote")
            p = nc.get("page")
            pool = _extract_quantities(cited_q) if cited_q else []
            matched = _quantity_matches_pool(qty, pool) if pool else False
            if not matched and not cited_q:
                if isinstance(p, int) and p in source_index["page_quantities"]:
                    matched = _quantity_matches_pool(qty, source_index["page_quantities"][p])
                if not matched:
                    matched = _quantity_matches_pool(qty, source_index["full_quantities"])
            elif not matched and cited_q:
                # Cited quote was provided but did NOT contain the claimed quantity/unit!
                matched = False
            if not matched:
                bad_nums.append(f"{nc['field']}={qty['raw']!r}")
        if bad_nums:
            num_check = {
                "status": "fail",
                "detail": (
                    f"{len(bad_nums)}/{len(numeric_claims)} numeric/unit claim(s) failed unit-aware grounding: "
                    + ", ".join(bad_nums[:5])
                ),
            }
        else:
            num_check = {
                "status": "pass",
                "detail": f"Verified {len(numeric_claims)}/{len(numeric_claims)} numeric/unit claim(s) with unit/magnitude fidelity.",
            }

    return quote_check, num_check


def audit_parsed_document(
    triage: Dict[str, Any],
    parsed: Optional[Dict[str, Any]],
    tables_doc: Optional[Dict[str, Any]],
    ocr_doc: Optional[Dict[str, Any]],
) -> Dict[str, Any]:
    checks: List[Dict[str, Any]] = []
    uncertainties: List[Dict[str, Any]] = []
    missing_information: List[Dict[str, Any]] = []

    if not triage.get("readable") or parsed is None:
        cat = "encrypted_or_blocked"
        detail = triage.get("error") or "Target document could not be read or parsed."
        uncertainties.append({
            "category": cat,
            "page": None,
            "bbox": None,
            "detail": detail,
            "artifact_path": triage.get("pdf_path"),
        })
        missing_information.append({
            "field_or_item": triage.get("pdf_name") or "input_document",
            "reason": "parse_failed" if triage.get("pdf_path") else "not_present",
            "page": None,
            "detail": detail,
        })
        checks.append({
            "check": "document_readability",
            "pillar": "核得回",
            "severity": "error",
            "status": "fail",
            "detail": detail,
        })
        return {
            "parse_status": "failed",
            "has_blocking_parse_issue": True,
            "overall_status": "blocked",
            "checks": checks,
            "metrics": {
                "readable": False,
                "page_count": triage.get("page_count", 0),
                "bad_anchors": 0,
                "fake_non_pdf_pages": 0,
                "missing_table_segments": 0,
                "ragged_tables": 0,
                "incoherent_stitched_tables": 0,
            },
            "uncertainties": uncertainties,
            "missing_information": missing_information,
        }

    # Record any partially unreadable documents in a multi-doc corpus
    for bad_doc in triage.get("unreadable_documents", []) or []:
        detail_bad = f"Document {bad_doc.get('name')} could not be read: {bad_doc.get('error')}"
        uncertainties.append({
            "category": "encrypted_or_blocked",
            "page": None,
            "bbox": None,
            "detail": detail_bad,
            "artifact_path": bad_doc.get("path"),
        })
        missing_information.append({
            "field_or_item": bad_doc.get("name") or bad_doc.get("doc_id") or "secondary_document",
            "reason": "parse_failed",
            "page": None,
            "detail": detail_bad,
        })

    has_pdf_pages = triage.get("has_pdf_pages", True)
    page_count = max(1, int(triage.get("page_count", 0))) if has_pdf_pages else 0
    # Per-document page bounds for multi-PDF corpora
    doc_page_counts: Dict[str, int] = {}
    for d in triage.get("documents", []) or []:
        if isinstance(d, dict) and d.get("doc_id") and d.get("source_kind") == "pdf":
            doc_page_counts[str(d["doc_id"])] = max(1, int(d.get("page_count") or 0))

    blocks = parsed.get("blocks", [])
    pages = parsed.get("pages", [])
    sections = parsed.get("sections", [])
    tables = parsed.get("tables", [])
    stitched_tables = parsed.get("stitched_tables", [])
    equations = parsed.get("equations", [])
    running_elements = parsed.get("running_elements", [])

    def _page_upper(item: Dict[str, Any]) -> int:
        did = item.get("doc_id")
        if did and str(did) in doc_page_counts:
            return doc_page_counts[str(did)]
        return page_count

    # 1. Anchor validity & zero fake page fabrication audit (核得回)
    bad_anchors = 0
    fake_non_pdf_pages = 0
    total_anchors = 0
    geom_expected = any(p.get("geometry_available") for p in pages)
    for b in blocks:
        total_anchors += 1
        loc_type = b.get("location_type")
        p = b.get("page_pdf_index")
        bb = b.get("bbox")
        if loc_type in NON_PDF_LOCATION_TYPES:
            if p is not None:
                fake_non_pdf_pages += 1
                bad_anchors += 1
            elif not (b.get("paragraph_id") or b.get("line_span") or b.get("block_id")):
                bad_anchors += 1
        else:
            pmax = _page_upper(b)
            if not isinstance(p, int) or p < 1 or (pmax > 0 and p > pmax):
                bad_anchors += 1
            elif geom_expected and (not isinstance(bb, list) or len(bb) != 4 or bb[2] < bb[0] or bb[3] < bb[1]):
                bad_anchors += 1
    for t in tables:
        total_anchors += 1
        loc_type = t.get("location_type")
        p = t.get("page_pdf_index")
        bb = t.get("bbox")
        if loc_type in NON_PDF_LOCATION_TYPES:
            if p is not None:
                fake_non_pdf_pages += 1
                bad_anchors += 1
            elif not (t.get("paragraph_id") or t.get("line_span") or t.get("table_id")):
                bad_anchors += 1
        else:
            pmax = _page_upper(t)
            if not isinstance(p, int) or p < 1 or (pmax > 0 and p > pmax) or not isinstance(bb, list) or len(bb) != 4:
                bad_anchors += 1
    for eq in equations:
        total_anchors += 1
        loc_type = eq.get("location_type")
        p = eq.get("page_pdf_index")
        if loc_type in NON_PDF_LOCATION_TYPES:
            if p is not None:
                fake_non_pdf_pages += 1
                bad_anchors += 1
            elif not (eq.get("paragraph_id") or eq.get("line_span") or eq.get("equation_id")):
                bad_anchors += 1
        else:
            pmax = _page_upper(eq)
            if not isinstance(p, int) or p < 1 or (pmax > 0 and p > pmax):
                bad_anchors += 1
    for s in sections:
        total_anchors += 1
        loc_type = s.get("location_type")
        sa = s.get("start_anchor") if isinstance(s.get("start_anchor"), dict) else {}
        if loc_type in NON_PDF_LOCATION_TYPES:
            ps = s.get("page_span")
            if (
                s.get("page_pdf_index") is not None
                or sa.get("page_pdf_index") is not None
                or (isinstance(ps, list) and any(x is not None for x in ps))
            ):
                fake_non_pdf_pages += 1
                bad_anchors += 1
        else:
            pmax = _page_upper(s)
            p = sa.get("page_pdf_index")
            if not isinstance(p, int) or p < 1 or (pmax > 0 and p > pmax):
                bad_anchors += 1
    for coll_name in ("figure_captions", "footnotes", "references"):
        for item in parsed.get(coll_name, []) or []:
            if isinstance(item, dict) and item.get("location_type") in NON_PDF_LOCATION_TYPES:
                total_anchors += 1
                if item.get("page_pdf_index") is not None:
                    fake_non_pdf_pages += 1
                    bad_anchors += 1
            elif isinstance(item, dict) and isinstance(item.get("page_pdf_index"), int):
                total_anchors += 1
                pmax = _page_upper(item)
                p = item["page_pdf_index"]
                if p < 1 or (pmax > 0 and p > pmax):
                    bad_anchors += 1

    if bad_anchors > 0:
        missing_information.append({
            "field_or_item": "anchors",
            "reason": "parse_failed",
            "page": None,
            "detail": f"{bad_anchors} invalid anchors detected (fake_non_pdf_pages={fake_non_pdf_pages}).",
        })

    checks.append({
        "check": "anchor_validity",
        "pillar": "核得回",
        "severity": "error" if bad_anchors > 0 else "info",
        "status": "pass" if bad_anchors == 0 else "fail",
        "detail": (
            f"{total_anchors - bad_anchors}/{total_anchors} anchors valid "
            f"(bad={bad_anchors}, fake_non_pdf_pages={fake_non_pdf_pages})."
        ),
    })

    # 2. Reading-order column interleaving check (排得对)
    interleave_violations = 0
    by_page_band: Dict[Any, List[Dict[str, Any]]] = {}
    for b in blocks:
        if b.get("column_index", -1) >= 0 and b.get("page_pdf_index") is not None:
            by_page_band.setdefault((b.get("doc_id", "doc1"), b["page_pdf_index"], b.get("band_index", 0)), []).append(b)
    for _, blist in by_page_band.items():
        cols_seen = [b["column_index"] for b in blist]
        for i in range(1, len(cols_seen)):
            if cols_seen[i] < cols_seen[i - 1]:
                interleave_violations += 1
    checks.append({
        "check": "reading_order_column_monotonicity",
        "pillar": "排得对",
        "severity": "warning" if interleave_violations > 0 else "info",
        "status": "pass" if interleave_violations == 0 else "warn",
        "detail": f"Column monotonicity violations across multi-column bands: {interleave_violations}.",
    })

    # 3. Running header/footer leakage check (提得全)
    running_sigs = set()
    for r in running_elements:
        t = r.get("text", "").strip()
        if len(t) >= 8:
            running_sigs.add(re.sub(r"\d+", "<N>", t.lower()))
    leaked_running = 0
    for b in blocks:
        if b.get("role") == "body":
            bt = re.sub(r"\d+", "<N>", b.get("text", "").strip().lower())
            if bt in running_sigs:
                leaked_running += 1
    checks.append({
        "check": "running_header_footer_separation",
        "pillar": "提得全",
        "severity": "warning" if leaked_running > 0 else "info",
        "status": "pass" if leaked_running == 0 else "warn",
        "detail": f"Separated {len(running_elements)} running elements; exact leakage into body={leaked_running}.",
    })

    # 4. Garbled glyph audit (拆得清 / 核得回)
    garbled_blocks = [b for b in blocks if b.get("features", {}).get("garble", {}).get("is_garbled")]
    total_garble_chars = sum(b.get("features", {}).get("garble", {}).get("garble_count", 0) for b in blocks)
    for gb in garbled_blocks:
        gb_detail = (
            f"Block {gb['block_id']} contains {gb['features']['garble']['garble_count']} "
            f"unmapped/PUA/CID/replacement characters (ratio={gb['features']['garble']['garble_ratio']})."
        )
        uncertainties.append({
            "category": "garbled_glyph",
            "page": gb.get("page_pdf_index"),
            "bbox": gb.get("bbox"),
            "detail": gb_detail,
            "artifact_path": None,
        })
        missing_information.append({
            "field_or_item": gb["block_id"],
            "reason": "parse_failed",
            "page": gb.get("page_pdf_index"),
            "detail": gb_detail,
        })
    checks.append({
        "check": "glyph_encoding_fidelity",
        "pillar": "拆得清",
        "severity": "warning" if garbled_blocks else "info",
        "status": "pass" if not garbled_blocks else "warn",
        "detail": f"Garbled blocks={len(garbled_blocks)}, total unmapped glyphs={total_garble_chars}.",
    })

    # 5. OCR / scanned / image-only pages audit (提得全 / 核得回)
    ocr_pages = (ocr_doc or {}).get("pages", [])
    unresolved_image_pages = 0
    low_conf_ocr_pages = 0
    for op in ocr_pages:
        st = op.get("status")
        if st == "image_only":
            unresolved_image_pages += 1
            op_detail = op.get("reason") or "Scanned/image-only page without usable OCR text; inspect rendered PNG."
            uncertainties.append({
                "category": "image_only",
                "page": op.get("page_pdf_index"),
                "bbox": None,
                "detail": op_detail,
                "artifact_path": op.get("render_path"),
            })
            missing_information.append({
                "field_or_item": f"page_{op.get('page_pdf_index')}",
                "reason": "image_only",
                "page": op.get("page_pdf_index"),
                "detail": op_detail,
            })
        elif st == "ocr_low_confidence":
            low_conf_ocr_pages += 1
            uncertainties.append({
                "category": "ocr_low_confidence",
                "page": op.get("page_pdf_index"),
                "bbox": None,
                "detail": f"OCR mean confidence is low ({op.get('mean_confidence')}%).",
                "artifact_path": op.get("render_path"),
            })
    processed_ocr_set = {op.get("page_pdf_index") for op in ocr_pages}
    for pno in triage.get("summary", {}).get("needs_ocr_pages", []):
        if pno not in processed_ocr_set:
            unresolved_image_pages += 1
            p_detail = f"Page {pno} triaged as scanned/hybrid image-only and was not OCR-processed."
            uncertainties.append({
                "category": "image_only",
                "page": pno,
                "bbox": None,
                "detail": p_detail,
                "artifact_path": None,
            })
            missing_information.append({
                "field_or_item": f"page_{pno}",
                "reason": "image_only",
                "page": pno,
                "detail": p_detail,
            })

    checks.append({
        "check": "ocr_and_scanned_page_handling",
        "pillar": "提得全",
        "severity": "warning" if (unresolved_image_pages > 0 or low_conf_ocr_pages > 0) else "info",
        "status": "pass" if (unresolved_image_pages == 0 and low_conf_ocr_pages == 0) else "warn",
        "detail": f"OCR pages={len(ocr_pages)}, unresolved_image_only={unresolved_image_pages}, low_conf={low_conf_ocr_pages}.",
    })

    # 6. Table integrity, raster table check & captioned-table completeness (拆得清)
    image_only_tables = [t for t in tables if t.get("extraction_mode") == "image_only"]
    for it in image_only_tables:
        it_detail = f"Table {it['table_id']} ({it.get('caption') or 'unnumbered'}) is raster/image-only; cell values not fabricated."
        uncertainties.append({
            "category": "image_only",
            "page": it.get("page_pdf_index"),
            "bbox": it.get("bbox"),
            "detail": it_detail,
            "artifact_path": it.get("crop_path"),
        })
        missing_information.append({
            "field_or_item": it["table_id"],
            "reason": "image_only",
            "page": it.get("page_pdf_index"),
            "detail": it_detail,
        })

    # Collect missing captioned table segments from tables_doc / parsed_doc + backup caption cross-check
    missing_table_segments: List[Dict[str, Any]] = list(
        (tables_doc or {}).get("missing_table_segments")
        or parsed.get("missing_table_segments")
        or []
    )
    known_missing_cids = {m.get("caption_block_id") for m in missing_table_segments if isinstance(m, dict)}
    linked_cap_ids = {t.get("caption_block_id") for t in tables if isinstance(t, dict) and t.get("caption_block_id")}
    extracted_page_nums = {
        (t.get("page_pdf_index"), str(t.get("table_number")))
        for t in tables
        if isinstance(t, dict) and t.get("table_number") is not None
    }
    for tc in parsed.get("table_captions") or []:
        if not isinstance(tc, dict):
            continue
        cbid = tc.get("block_id")
        if cbid in linked_cap_ids or cbid in known_missing_cids:
            continue
        if not is_likely_table_caption(tc.get("text", "")):
            continue
        pno = tc.get("page_pdf_index")
        tnum = tc.get("table_number")
        if tnum is not None and (pno, str(tnum)) in extracted_page_nums:
            continue
        missing_table_segments.append({
            "caption_block_id": cbid,
            "table_number": tnum,
            "page_pdf_index": pno,
            "bbox": tc.get("bbox"),
            "caption": tc.get("text"),
            "reason": "missing_table_segment",
            "detail": (
                f"Captioned table '{str(tc.get('text') or '')[:140]}' on page {pno} "
                f"has no extracted vector, booktabs, or image-only table segment."
            ),
        })
        known_missing_cids.add(cbid)

    for ms in missing_table_segments:
        ms_detail = ms.get("detail") or f"Captioned table {ms.get('caption') or ms.get('table_number')} has no extracted table segment."
        uncertainties.append({
            "category": "missing_table_segment",
            "page": ms.get("page_pdf_index"),
            "bbox": ms.get("bbox"),
            "detail": ms_detail,
            "artifact_path": None,
        })
        missing_information.append({
            "field_or_item": f"table_{ms.get('table_number') or ms.get('caption_block_id') or 'unknown'}",
            "reason": "parse_failed",
            "page": ms.get("page_pdf_index"),
            "detail": ms_detail,
        })

    ragged_tables = sum(
        1 for t in tables
        if t.get("matrix") and len({len(r) for r in t["matrix"]}) > 1
    )
    incoherent_stitched_tables = 0
    for st in stitched_tables:
        if not isinstance(st, dict):
            incoherent_stitched_tables += 1
            continue
        segs = st.get("segment_ids") or []
        ps = st.get("page_span") or []
        mat = st.get("matrix") or []
        bad_ps = not (isinstance(ps, list) and len(ps) == 2 and all(isinstance(x, int) for x in ps) and ps[1] > ps[0])
        bad_mat = (not mat) or len(mat) < 2 or len({len(r) for r in mat}) > 1
        if len(segs) < 2 or bad_ps or bad_mat:
            incoherent_stitched_tables += 1

    checks.append({
        "check": "table_integrity",
        "pillar": "拆得清",
        "severity": "error" if (ragged_tables > 0 or incoherent_stitched_tables > 0) else (
            "warning" if (image_only_tables or missing_table_segments) else "info"
        ),
        "status": "fail" if (ragged_tables > 0 or incoherent_stitched_tables > 0) else (
            "warn" if (image_only_tables or missing_table_segments) else "pass"
        ),
        "detail": (
            f"Tables={len(tables)}, stitched={len(stitched_tables)}, "
            f"image_only={len(image_only_tables)}, missing_segments={len(missing_table_segments)}, "
            f"ragged={ragged_tables}, incoherent_stitched={incoherent_stitched_tables}."
        ),
    })

    # 7. Cross-engine text extraction sanity check (提得全 / 核得回)
    cross_sanity = triage.get("cross_engine_sanity") if isinstance(triage.get("cross_engine_sanity"), dict) else None
    if cross_sanity and cross_sanity.get("discrepancy"):
        uncertainties.append({
            "category": "cross_engine_discrepancy",
            "page": None,
            "bbox": None,
            "detail": cross_sanity.get("detail") or "Secondary PDF backend character count diverged (< 0.90 ratio).",
            "artifact_path": None,
        })
        checks.append({
            "check": "cross_engine_sanity",
            "pillar": "核得回",
            "severity": "warning",
            "status": "warn",
            "detail": cross_sanity.get("detail") or "cross_engine_discrepancy detected.",
        })
    elif cross_sanity:
        checks.append({
            "check": "cross_engine_sanity",
            "pillar": "核得回",
            "severity": "info",
            "status": "pass",
            "detail": cross_sanity.get("detail") or f"Cross-engine sanity: {cross_sanity.get('status')}.",
        })
    else:
        checks.append({
            "check": "cross_engine_sanity",
            "pillar": "核得回",
            "severity": "info",
            "status": "pass",
            "detail": "Cross-engine sanity check not applicable (non-PDF source).",
        })

    # 8. Structural element coverage summary (提得全 / 拆得清)
    meta = parsed.get("metadata", {})
    coverage = {
        "title": "reported" if meta.get("title") else "not_present",
        "authors": "reported" if meta.get("authors") else "not_present",
        "abstract": "reported" if meta.get("abstract") else "not_present",
        "sections": "reported" if len(sections) > 0 else "not_present",
        "tables": "reported" if len(tables) > 0 else "not_present",
        "equations": "reported" if len(equations) > 0 else "not_present",
        "figure_captions": "reported" if len(parsed.get("figure_captions", [])) > 0 else "not_present",
        "footnotes": "reported" if len(parsed.get("footnotes", [])) > 0 else "not_present",
        "references": "reported" if len(parsed.get("references", [])) > 0 else "not_present",
        "running_elements": "reported" if len(running_elements) > 0 else "not_present",
    }
    checks.append({
        "check": "structural_coverage",
        "pillar": "拆得清",
        "severity": "info",
        "status": "pass",
        "detail": ", ".join(f"{k}={v}" for k, v in coverage.items()),
    })

    is_pypdf_fallback = parsed.get("source_pdf", {}).get("backend_used") == "pypdf"
    if is_pypdf_fallback:
        uncertainties.append({
            "category": "backend_fallback",
            "page": None,
            "bbox": None,
            "detail": "Fell back to pypdf plain-text extractor; bounding boxes and multi-column geometry are unavailable.",
            "artifact_path": None,
        })

    empty_doc = len(blocks) == 0 and not any(op.get("text") for op in ocr_pages) and len(tables) == 0
    has_blocking_parse_issue = (
        bad_anchors > 0
        or fake_non_pdf_pages > 0
        or unresolved_image_pages > 0
        or len(image_only_tables) > 0
        or len(garbled_blocks) > 0
        or len(missing_table_segments) > 0
        or ragged_tables > 0
        or incoherent_stitched_tables > 0
        or bool(triage.get("unreadable_documents"))
        or empty_doc
    )
    if empty_doc:
        missing_information.append({
            "field_or_item": "document_content",
            "reason": "not_present",
            "page": None,
            "detail": "No text blocks, OCR text, or tables were extracted from the input source.",
        })

    if has_blocking_parse_issue or is_pypdf_fallback:
        parse_status = "partial"
    else:
        parse_status = "ok"

    overall = "partial" if has_blocking_parse_issue else "completed"

    return {
        "parse_status": parse_status,
        "has_blocking_parse_issue": has_blocking_parse_issue,
        "overall_status": overall,
        "checks": checks,
        "coverage": coverage,
        "metrics": {
            "readable": True,
            "page_count": int(triage.get("page_count", 0)),
            "document_count": len(parsed.get("documents", [])) or 1,
            "block_count": len(blocks),
            "section_count": len(sections),
            "table_count": len(tables),
            "stitched_table_count": len(stitched_tables),
            "missing_table_segments": len(missing_table_segments),
            "ragged_tables": ragged_tables,
            "incoherent_stitched_tables": incoherent_stitched_tables,
            "equation_count": len(equations),
            "figure_caption_count": len(parsed.get("figure_captions", [])),
            "footnote_count": len(parsed.get("footnotes", [])),
            "reference_count": len(parsed.get("references", [])),
            "running_element_count": len(running_elements),
            "stitched_paragraph_count": len(parsed.get("stitched_paragraphs", [])),
            "bad_anchors": bad_anchors,
            "fake_non_pdf_pages": fake_non_pdf_pages,
            "interleave_violations": interleave_violations,
            "leaked_running": leaked_running,
            "garbled_block_count": len(garbled_blocks),
            "unresolved_image_pages": unresolved_image_pages,
            "image_only_tables": len(image_only_tables),
        },
        "uncertainties": uncertainties,
        "missing_information": missing_information,
    }


def _copy_if_exists(src: Optional[Path], dst: Path) -> Optional[Path]:
    if src and src.is_file():
        dst.parent.mkdir(parents=True, exist_ok=True)
        if src.resolve() != dst.resolve():
            shutil.copy2(src, dst)
        return dst
    return None


def _tables_to_csv_text(tables_doc: Optional[Dict[str, Any]]) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf)
    tables = (tables_doc or {}).get("tables") or []
    if not tables:
        writer.writerow(["status", "detail"])
        writer.writerow(["not_present", "No structured tables extracted from input sources."])
        return buf.getvalue()
    for idx, t in enumerate(tables):
        if idx > 0:
            writer.writerow([])
        cap = t.get("caption") or t.get("table_id") or f"Table {idx+1}"
        writer.writerow([f"# {cap}"])
        for row in t.get("matrix") or []:
            writer.writerow([str(c) for c in row])
    return buf.getvalue()


def _tables_to_html_text(tables_doc: Optional[Dict[str, Any]], parsed_md: str) -> str:
    tables = (tables_doc or {}).get("tables") or []
    parts = ["<!DOCTYPE html><html><head><meta charset='utf-8'><title>Parsed Document</title></head><body>"]
    if tables:
        for t in tables:
            cap = t.get("caption") or t.get("table_id") or "Table"
            parts.append(f"<h3>{cap}</h3>")
            if t.get("html"):
                parts.append(t["html"])
    else:
        parts.append(f"<pre>{parsed_md}</pre>")
    parts.append("</body></html>")
    return "\n".join(parts) + "\n"


def _mirror_requested_outputs(
    requested_files: List[str],
    output_dir: Path,
    parsed_src: Path,
    parsed_md_src: Path,
    tables_src: Path,
    tables_doc: Optional[Dict[str, Any]],
    parsed_md_text: str,
    artifacts: List[Dict[str, Any]],
) -> List[str]:
    """Mirror task.md / case.json requested output filenames automatically under output_dir."""
    mirrored: List[str] = []
    existing_paths = {a["path"] for a in artifacts}
    standard_names = {
        "result.json",
        "parsed_document.json",
        "parsed_document.md",
        "tables.json",
        "triage_report.json",
        "audit_report.json",
        "audit_report.md",
    }

    for rel in requested_files:
        if rel in standard_names:
            continue
        dst = output_dir / rel
        if dst.exists():
            if rel not in existing_paths:
                artifacts.append({
                    "path": rel,
                    "type": "task_requested_deliverable",
                    "size_bytes": dst.stat().st_size,
                    "description": f"Task-requested deliverable ({rel})",
                })
                existing_paths.add(rel)
            continue

        ext = dst.suffix.lower()
        low_name = dst.name.lower()
        written = False
        if ext == ".md" and parsed_md_src.is_file():
            _copy_if_exists(parsed_md_src, dst)
            written = True
        elif ext == ".txt":
            write_text_atomic(dst, parsed_md_text or "No text extracted.\n")
            written = True
        elif ext == ".json":
            if "table" in low_name and tables_src.is_file():
                _copy_if_exists(tables_src, dst)
                written = True
            elif parsed_src.is_file():
                _copy_if_exists(parsed_src, dst)
                written = True
        elif ext == ".csv":
            write_text_atomic(dst, _tables_to_csv_text(tables_doc))
            written = True
        elif ext == ".html":
            write_text_atomic(dst, _tables_to_html_text(tables_doc, parsed_md_text))
            written = True

        if written and dst.is_file():
            mirrored.append(rel)
            artifacts.append({
                "path": rel,
                "type": "task_requested_mirror",
                "size_bytes": dst.stat().st_size,
                "description": f"Auto-mirrored deliverable requested by task/case ({rel})",
            })
            existing_paths.add(rel)

    return mirrored


def _finalize_verification_and_status(
    case_data: Dict[str, Any],
    packed: Dict[str, Any],
    audit: Dict[str, Any],
    triage: Dict[str, Any],
    parsed: Optional[Dict[str, Any]],
    tables_doc: Optional[Dict[str, Any]],
    ocr_doc: Optional[Dict[str, Any]],
    explicit_keys: Sequence[str],
) -> Tuple[Dict[str, Dict[str, str]], List[Dict[str, Any]], str, str, str, str, List[str]]:
    """Run all deterministic verification checks and machine-decide parse_status / case_status / status.

    Returns (verification_dict, missing_information, parse_status, case_status, legacy_status, status_reason, leaks).
    """
    readable = bool(triage.get("readable")) and parsed is not None
    parse_status = str(audit.get("parse_status") or ("ok" if readable else "failed"))
    has_blocking_parse_issue = bool(audit.get("has_blocking_parse_issue", not readable))
    metrics = audit.get("metrics") if isinstance(audit.get("metrics"), dict) else {}

    # Combine parse-stage missing items with currently unresolved required output_contract fields
    base_missing = [
        dict(m) for m in (audit.get("missing_information") or [])
        if isinstance(m, dict)
    ]
    pending_fields: List[str] = []
    if isinstance(packed.get("audit_summary"), dict):
        raw_pf = packed["audit_summary"].get("pending_contract_fields")
        if isinstance(raw_pf, list):
            pending_fields = [str(x) for x in raw_pf]

    orig_contract = case_data.get("output_contract") if isinstance(case_data, dict) else None
    field_specs: Dict[str, Dict[str, Any]] = {}
    if orig_contract is not None:
        _, field_specs = extract_contract_field_specs(orig_contract)

    # Identify unresolved required contract fields
    unresolved_required = [
        f for f in pending_fields
        if f in field_specs and field_specs[f].get("required", True)
    ]
    missing_declared_keys = [
        k for k in field_specs
        if k not in ("case_id", "output_contract") and k not in packed
    ]

    missing_information: List[Dict[str, Any]] = list(base_missing)
    existing_missing_fields = {m.get("field_or_item") for m in missing_information if isinstance(m, dict)}
    for uf in unresolved_required:
        if uf not in existing_missing_fields:
            missing_information.append({
                "field_or_item": uf,
                "reason": "not_reported",
                "page": None,
                "detail": (
                    f"Required output_contract field '{uf}' could not be auto-mapped from parsed structure "
                    f"and requires explicit task extraction via --contract-values."
                ),
            })
            existing_missing_fields.add(uf)
    for mk in missing_declared_keys:
        if mk not in existing_missing_fields:
            missing_information.append({
                "field_or_item": mk,
                "reason": "not_present",
                "page": None,
                "detail": f"Declared output_contract field '{mk}' is missing from result.json.",
            })
            existing_missing_fields.add(mk)

    # 1. required_fields
    req_errs: List[str] = []
    for req_k in ("case_id", "sources", "uncertainty", "change_records", "artifacts"):
        if req_k not in packed:
            req_errs.append(f"missing {req_k}")
    if isinstance(case_data, dict) and "case_id" in case_data and packed.get("case_id") != case_data["case_id"]:
        req_errs.append("case_id mismatch")
    if orig_contract is not None:
        if "output_contract" not in packed:
            req_errs.append("missing output_contract")
        elif packed.get("output_contract") != orig_contract:
            req_errs.append("output_contract modified")
    chk_required_fields = {
        "status": "pass" if not req_errs else "fail",
        "detail": "All Harbor required envelope fields, case_id, and unmodified output_contract verified."
        if not req_errs
        else "Required field error(s): " + "; ".join(req_errs),
    }

    # 2. contract_coverage
    if orig_contract is None:
        chk_contract_coverage = {
            "status": "pass",
            "detail": "No custom output_contract declared; standard Harbor envelope satisfied.",
        }
    elif missing_declared_keys or unresolved_required:
        parts = []
        if missing_declared_keys:
            parts.append(f"missing={missing_declared_keys}")
        if unresolved_required:
            parts.append(f"unresolved_required={unresolved_required}")
        chk_contract_coverage = {
            "status": "fail",
            "detail": "Incomplete output_contract coverage: " + ", ".join(parts) + ".",
        }
    else:
        chk_contract_coverage = {
            "status": "pass",
            "detail": f"All {len(field_specs)} declared output_contract field(s) populated.",
        }

    # 3. placeholder_leak_free
    leaks = find_contract_placeholder_leaks(case_data, packed)
    chk_placeholder_leak_free = {
        "status": "pass" if not leaks else "fail",
        "detail": "Zero leaked schema placeholders or nulls across all output_contract fields."
        if not leaks
        else f"{len(leaks)} placeholder leak(s): " + "; ".join(leaks[:3]),
    }

    # 4. page_range_validity
    bad_anchors = int(metrics.get("bad_anchors", 0))
    fake_non_pdf_pages = int(metrics.get("fake_non_pdf_pages", 0))
    if not readable:
        chk_page_range_validity = {
            "status": "fail",
            "detail": "Document unreadable; page range could not be verified.",
        }
    elif bad_anchors > 0 or fake_non_pdf_pages > 0:
        chk_page_range_validity = {
            "status": "fail",
            "detail": f"Anchor/page range violations: bad_anchors={bad_anchors}, fake_non_pdf_pages={fake_non_pdf_pages}.",
        }
    else:
        chk_page_range_validity = {
            "status": "pass",
            "detail": (
                f"All PDF pages within 1..{int(triage.get('page_count', 0))} and non-PDF page_pdf_index=null verified."
                if triage.get("has_pdf_pages", True)
                else "All non-PDF locations verified with page_pdf_index=null (0 fake pages)."
            ),
        }

    # 5 & 6. verbatim_quote_grounding & unit/magnitude-aware numeric_grounding
    if readable:
        source_index = _build_source_text_index(parsed, tables_doc, ocr_doc)
        chk_quote_grounding, chk_numeric_grounding = _run_grounding_checks(
            packed=packed,
            explicit_keys=explicit_keys,
            source_index=source_index,
            has_pdf_pages=bool(triage.get("has_pdf_pages", True)),
            page_count=int(triage.get("page_count", 0)),
        )
    else:
        chk_quote_grounding = {
            "status": "pass",
            "detail": "No source text available (blocked input); no unverified quotes accepted.",
        }
        chk_numeric_grounding = {
            "status": "pass",
            "detail": "No source text available (blocked input); no unverified numeric claims accepted.",
        }

    # 7. table_structure_consistency
    ragged_tables = int(metrics.get("ragged_tables", 0))
    incoherent_stitched = int(metrics.get("incoherent_stitched_tables", 0))
    missing_tbl_segs = int(metrics.get("missing_table_segments", 0))
    img_only_tbls = int(metrics.get("image_only_tables", 0))
    tbl_cnt = int(metrics.get("table_count", 0))
    stitched_cnt = int(metrics.get("stitched_table_count", 0))
    if not readable:
        chk_table_consistency = {
            "status": "fail",
            "detail": "Document unreadable; tables could not be extracted or verified.",
        }
    elif ragged_tables > 0 or incoherent_stitched > 0:
        chk_table_consistency = {
            "status": "fail",
            "detail": f"Table structure error: ragged={ragged_tables}, incoherent_stitched={incoherent_stitched}.",
        }
    elif missing_tbl_segs > 0 or img_only_tbls > 0:
        chk_table_consistency = {
            "status": "warn",
            "detail": (
                f"Tables={tbl_cnt}, stitched={stitched_cnt}, missing_table_segments={missing_tbl_segs}, "
                f"image_only={img_only_tbls} (flagged honestly in uncertainty & missing_information)."
            ),
        }
    else:
        chk_table_consistency = {
            "status": "pass",
            "detail": (
                f"Tables={tbl_cnt}, stitched={stitched_cnt}, 0 ragged, 0 missing captioned segments, "
                f"0 incoherent cross-page merges."
            ),
        }

    # 8. missing_info_declared
    expected_gap_count = (
        (0 if readable else 1)
        + int(metrics.get("unresolved_image_pages", 0))
        + img_only_tbls
        + int(metrics.get("garbled_block_count", 0))
        + missing_tbl_segs
        + len(unresolved_required)
        + len(missing_declared_keys)
    )
    unc_list = packed.get("uncertainty") if isinstance(packed.get("uncertainty"), list) else []
    declared_ok = (expected_gap_count == 0) or (len(missing_information) > 0)
    chk_missing_info = {
        "status": "pass" if declared_ok else "fail",
        "detail": (
            f"All detected gaps explicitly declared ({len(missing_information)} missing_information, "
            f"{len(unc_list)} uncertainty item(s))."
            if declared_ok
            else f"Detected {expected_gap_count} gap(s) not declared in missing_information."
        ),
    }

    # 9. cross_engine_sanity
    cross_sanity = triage.get("cross_engine_sanity") if isinstance(triage.get("cross_engine_sanity"), dict) else None
    if cross_sanity and cross_sanity.get("discrepancy"):
        chk_cross_engine = {
            "status": "warn",
            "detail": cross_sanity.get("detail") or "cross_engine_discrepancy detected (< 0.90 ratio).",
        }
    elif cross_sanity:
        chk_cross_engine = {
            "status": "pass",
            "detail": cross_sanity.get("detail") or str(cross_sanity.get("status") or "ok"),
        }
    else:
        chk_cross_engine = {
            "status": "pass",
            "detail": "Cross-engine PDF sanity check skipped (non-PDF source).",
        }

    verification: Dict[str, Dict[str, str]] = {
        "required_fields": chk_required_fields,
        "contract_coverage": chk_contract_coverage,
        "placeholder_leak_free": chk_placeholder_leak_free,
        "page_range_validity": chk_page_range_validity,
        "verbatim_quote_grounding": chk_quote_grounding,
        "numeric_grounding": chk_numeric_grounding,
        "table_structure_consistency": chk_table_consistency,
        "missing_info_declared": chk_missing_info,
        "cross_engine_sanity": chk_cross_engine,
    }

    # Machine-decide case_status strictly from deterministic verification (never hardcoded optimistic!)
    has_audit_error = any(
        isinstance(c, dict) and c.get("severity") == "error" and c.get("status") == "fail"
        for c in (audit.get("checks") or [])
    )
    has_verif_fail = any(v.get("status") == "fail" for v in verification.values())

    if not readable:
        parse_status = "failed"
        case_status = "blocked"
        legacy_status = CASE_TO_LEGACY_STATUS[case_status]
        reason = triage.get("error") or "Input document is encrypted, corrupted, missing, or unreadable."
    elif (
        not has_blocking_parse_issue
        and not has_audit_error
        and not has_verif_fail
        and not leaks
        and not unresolved_required
        and not missing_declared_keys
    ):
        case_status = "complete"
        legacy_status = CASE_TO_LEGACY_STATUS[case_status]
        reason = (
            "All input documents parsed cleanly with verified anchors, zero placeholder leaks, "
            "full output_contract satisfaction, and passing grounding checks."
        )
    else:
        case_status = "incomplete"
        legacy_status = CASE_TO_LEGACY_STATUS[case_status]
        reasons: List[str] = []
        if has_blocking_parse_issue:
            cats = sorted({u.get("category", "unknown") for u in unc_list if isinstance(u, dict)})
            reasons.append(f"parse_issues={cats}")
        if unresolved_required:
            reasons.append(f"unresolved_required_fields={unresolved_required}")
        if leaks:
            reasons.append(f"placeholder_leaks={len(leaks)}")
        if chk_quote_grounding["status"] == "fail":
            reasons.append("verbatim_quote_grounding=fail")
        if chk_numeric_grounding["status"] == "fail":
            reasons.append("numeric_grounding=fail")
        if chk_table_consistency["status"] != "pass":
            reasons.append(f"table_structure_consistency={chk_table_consistency['status']}")
        reason = "Incomplete result: " + ("; ".join(reasons) if reasons else "verification requirements not fully met.")

    return verification, missing_information, parse_status, case_status, legacy_status, reason, leaks


def _render_audit_markdown(
    case_id: str,
    audit: Dict[str, Any],
    leaks: List[str],
    result_bytes: int,
    compacted: bool,
    mirrored: List[str],
    parse_status: str = "partial",
    case_status: str = "incomplete",
    verification: Optional[Dict[str, Dict[str, str]]] = None,
    missing_information: Optional[List[Dict[str, Any]]] = None,
) -> str:
    lines = [
        f"# Self-Audit Report — `{case_id}`",
        "",
        f"- **Parse Status**: `{parse_status}` | **Case Status**: `{case_status}` | **Legacy Status**: `{CASE_TO_LEGACY_STATUS.get(case_status, audit.get('overall_status'))}`",
        f"- **Contract Placeholder Leaks**: `{len(leaks)}`",
        f"- **Compact `result.json` Size**: `{result_bytes} bytes` (`compacted={compacted}`)",
    ]
    if mirrored:
        lines.append(f"- **Auto-Mirrored Requested Files**: `{', '.join(mirrored)}`")
    if isinstance(verification, dict) and verification:
        lines.extend([
            "",
            "## Deterministic Verification Checks",
            "",
            "| Check | Status | Detail |",
            "| --- | --- | --- |",
        ])
        for vkey, vobj in verification.items():
            lines.append(f"| `{vkey}` | `{vobj.get('status')}` | {vobj.get('detail')} |")
    lines.extend([
        "",
        "## Four-Pillar Verification Matrix (`提得全 / 排得对 / 拆得清 / 核得回`)",
        "",
        "| Pillar | Check | Severity | Status | Detail |",
        "| --- | --- | --- | --- | --- |",
    ])
    for chk in audit.get("checks", []):
        lines.append(
            f"| {chk.get('pillar', '-')} | `{chk['check']}` | {chk.get('severity', 'info')} | "
            f"`{chk['status']}` | {chk['detail']} |"
        )
    if leaks:
        lines.extend(["", "## Contract Placeholder Diagnostics (ERROR)", ""])
        for lk in leaks:
            lines.append(f"- {lk}")
    if missing_information:
        lines.extend(["", "## Missing Information", ""])
        for mi in missing_information[:25]:
            lines.append(
                f"- **`{mi.get('field_or_item')}`** (`reason={mi.get('reason')}`, page={mi.get('page')}): {mi.get('detail')}"
            )
    unc = audit.get("uncertainties") or []
    if unc:
        lines.extend(["", "## Honest Uncertainties & Boundaries", ""])
        for u in unc[:25]:
            lines.append(f"- **[{u.get('category')}]** (page={u.get('page')}): {u.get('detail')}")
    return "\n".join(lines) + "\n"


def run_verify_and_pack(
    case_path: Optional[Path],
    work_dir: Path,
    output_dir: Path,
    change_records: Optional[List[Dict[str, Any]]] = None,
    task_path: Optional[Path] = None,
    contract_values_path: Optional[Path] = None,
    contract_values_dict: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    ts = utc_now_iso()
    output_dir.mkdir(parents=True, exist_ok=True)

    case_data: Dict[str, Any] = {}
    if case_path and case_path.is_file():
        loaded = read_json(case_path)
        if isinstance(loaded, dict):
            case_data = loaded

    if task_path is None and case_path and (case_path.parent / "task.md").is_file():
        task_path = case_path.parent / "task.md"
    task_text = ""
    if task_path and task_path.is_file():
        try:
            task_text = task_path.read_text(encoding="utf-8", errors="replace")
        except Exception:
            task_text = ""

    explicit_contract_values: Dict[str, Any] = {}
    if contract_values_path and contract_values_path.is_file():
        loaded_cv = read_json(contract_values_path)
        if isinstance(loaded_cv, dict):
            explicit_contract_values.update(loaded_cv)
    if isinstance(contract_values_dict, dict):
        explicit_contract_values.update(contract_values_dict)

    manifest_path = work_dir / "bootstrap_manifest.json"
    manifest = read_json(manifest_path) if manifest_path.is_file() else {}

    triage_path = work_dir / "triage" / "triage_report.json"
    triage = read_json(triage_path) if triage_path.is_file() else {"readable": False, "error": "Triage report missing."}

    parsed_src = work_dir / "structure" / "parsed_document.json"
    parsed_md_src = work_dir / "structure" / "parsed_document.md"
    tables_src = work_dir / "tables" / "tables.json"
    ocr_src = work_dir / "ocr" / "ocr_results.json"

    parsed = read_json(parsed_src) if parsed_src.is_file() else None
    parsed_md_text = parsed_md_src.read_text(encoding="utf-8") if parsed_md_src.is_file() else ""
    tables_doc = read_json(tables_src) if tables_src.is_file() else None
    ocr_doc = read_json(ocr_src) if ocr_src.is_file() else None

    audit = audit_parsed_document(triage, parsed, tables_doc, ocr_doc)
    audit_report = {
        "schema_version": "1.1.0",
        "created_at": ts,
        **audit,
    }
    write_json_atomic(work_dir / "audit" / "audit_report.json", audit_report)
    write_json_atomic(output_dir / "audit_report.json", audit_report)

    artifacts: List[Dict[str, Any]] = []
    for src, rel_name, kind, desc in [
        (parsed_src, "parsed_document.json", "structured_json", "Complete structured document with deterministic provenance anchors"),
        (parsed_md_src, "parsed_document.md", "markdown", "Clean provenance-anchored Markdown representation"),
        (tables_src, "tables.json", "tables_json", "Extracted & cross-page stitched tables (JSON/HTML/Markdown)"),
        (triage_path, "triage_report.json", "triage_json", "Per-page / per-document diagnostics and classification"),
        (output_dir / "audit_report.json", "audit_report.json", "audit_json", "Deterministic self-audit checks and metrics"),
    ]:
        dst = _copy_if_exists(src, output_dir / rel_name)
        if dst:
            artifacts.append({
                "path": rel_name,
                "type": kind,
                "size_bytes": dst.stat().st_size,
                "description": desc,
            })

    # Copy rendered PNG crops/page previews into output_dir/previews/
    crops_src_dir = work_dir / "crops"
    if crops_src_dir.is_dir():
        for png in sorted(crops_src_dir.glob("*.png")):
            if png.name.endswith("_ocr_prep.png") or "_col" in png.name:
                continue
            rel = f"previews/{png.name}"
            dst = _copy_if_exists(png, output_dir / rel)
            if dst:
                artifacts.append({
                    "path": rel,
                    "type": "image_preview_png",
                    "size_bytes": dst.stat().st_size,
                    "description": f"Rendered PNG preview/crop ({png.name})",
                })

    # Auto-mirror any explicit deliverable filenames requested by case.json / task.md
    requested_files = discover_requested_output_files(case_data, task_text)
    mirrored_files = _mirror_requested_outputs(
        requested_files=requested_files,
        output_dir=output_dir,
        parsed_src=parsed_src,
        parsed_md_src=parsed_md_src,
        tables_src=tables_src,
        tables_doc=tables_doc,
        parsed_md_text=parsed_md_text,
        artifacts=artifacts,
    )

    # Build sources record (supporting multi-PDF + non-PDF polymorphic corpora)
    sources: List[Dict[str, Any]] = []
    if triage.get("documents"):
        for d in triage["documents"]:
            sources.append({
                "type": "pdf_input" if d.get("source_kind") == "pdf" else f"non_pdf_{d.get('source_kind', 'material')}",
                "doc_id": d.get("doc_id"),
                "name": d.get("name"),
                "path": d.get("path"),
                "sha256": d.get("sha256"),
                "size_bytes": d.get("size_bytes"),
                "page_count": d.get("page_count"),
                "location_type": d.get("location_type"),
                "document_class": d.get("document_class"),
                "extraction_backend": d.get("extraction_backend"),
            })
    elif triage.get("pdf_path"):
        sources.append({
            "type": "pdf_input" if triage.get("has_pdf_pages", True) else f"non_pdf_{triage.get('source_kind', 'material')}",
            "name": triage.get("pdf_name") or Path(triage["pdf_path"]).name,
            "path": triage.get("pdf_path"),
            "sha256": triage.get("sha256"),
            "size_bytes": triage.get("size_bytes"),
            "page_count": triage.get("page_count"),
            "location_type": triage.get("location_type", "pdf_page_bbox"),
            "document_class": triage.get("summary", {}).get("document_class"),
            "extraction_backend": (parsed or {}).get("source_pdf", {}).get("backend_used") or triage.get("backend_used"),
            "page_classifications": [
                {"page_pdf_index": p["page_pdf_index"], "classification": p["classification"]}
                for p in triage.get("pages", [])
            ],
        })
    elif manifest.get("pdf_files") or manifest.get("non_pdf_sources"):
        for pf in manifest.get("pdf_files", []):
            sources.append({"type": "pdf_input", **pf})
        for ns in manifest.get("non_pdf_sources", []):
            sources.append({"type": f"non_pdf_{ns.get('kind', 'material')}", "name": ns.get("name"), "path": ns.get("path")})

    documents_index = triage.get("documents") or (parsed or {}).get("documents") or []
    if not documents_index and parsed is not None and triage.get("readable"):
        documents_index = [
            {
                "doc_id": parsed.get("doc_id") or "doc1",
                "name": triage.get("pdf_name") or (Path(triage["pdf_path"]).name if triage.get("pdf_path") else "document"),
                "path": triage.get("pdf_path"),
                "sha256": triage.get("sha256"),
                "size_bytes": triage.get("size_bytes"),
                "source_kind": "pdf" if triage.get("has_pdf_pages", True) else triage.get("source_kind", "material"),
                "location_type": triage.get("location_type", "pdf_page_bbox"),
                "readable": True,
                "page_count": triage.get("page_count", 0),
                "document_class": triage.get("summary", {}).get("document_class"),
                "extraction_backend": parsed.get("source_pdf", {}).get("backend_used") or triage.get("backend_used"),
                "title": parsed.get("metadata", {}).get("title"),
                "section_count": len(parsed.get("sections", [])),
                "table_count": len(parsed.get("tables", [])),
                "equation_count": len(parsed.get("equations", [])),
            }
        ]

    summary_obj: Dict[str, Any] = {
        "document_class": triage.get("summary", {}).get("document_class"),
        "document_count": len(documents_index) or len(sources),
        "page_count": triage.get("page_count", 0),
        "title": (parsed or {}).get("metadata", {}).get("title"),
        "authors": (parsed or {}).get("metadata", {}).get("authors"),
        "metrics": audit.get("metrics", {}),
        "coverage": audit.get("coverage", {}),
    }

    parsed_result_index: Dict[str, Any] = {}
    if parsed is not None:
        parsed_result_index = {
            "metadata": parsed.get("metadata"),
            "documents": documents_index,
            "sections": [
                {
                    "section_id": s["section_id"],
                    "doc_id": s.get("doc_id"),
                    "parent_id": s.get("parent_id"),
                    "level": s["level"],
                    "number": s.get("number"),
                    "heading": s["heading"],
                    "page_span": s.get("page_span"),
                    "location_type": s.get("location_type", "pdf_page_bbox"),
                    "start_anchor": s.get("start_anchor"),
                    "block_count": len(s.get("block_ids", [])),
                }
                for s in parsed.get("sections", [])
            ],
            "tables_summary": [
                {
                    "table_id": t["table_id"],
                    "doc_id": t.get("doc_id"),
                    "table_number": t.get("table_number"),
                    "page_pdf_index": t.get("page_pdf_index"),
                    "location_type": t.get("location_type", "pdf_page_bbox"),
                    "bbox": t.get("bbox"),
                    "caption": t.get("caption"),
                    "row_count": t.get("row_count"),
                    "col_count": t.get("col_count"),
                    "extraction_mode": t.get("extraction_mode"),
                    "requires_visual_or_ocr_verification": t.get("requires_visual_or_ocr_verification"),
                }
                for t in parsed.get("tables", [])
            ],
            "stitched_tables_summary": [
                {
                    "stitched_table_id": st["stitched_table_id"],
                    "table_number": st.get("table_number"),
                    "page_span": st["page_span"],
                    "segment_ids": st["segment_ids"],
                    "row_count": st["row_count"],
                    "col_count": st["col_count"],
                }
                for st in parsed.get("stitched_tables", [])
            ],
            "equations_summary": [
                {
                    "equation_id": eq["equation_id"],
                    "doc_id": eq.get("doc_id"),
                    "label": eq.get("label"),
                    "page_pdf_index": eq.get("page_pdf_index"),
                    "location_type": eq.get("location_type", "pdf_page_bbox"),
                    "bbox": eq.get("bbox"),
                    "expression": eq["expression"],
                    "symbol_fidelity": eq.get("symbol_fidelity", "reported"),
                }
                for eq in parsed.get("equations", [])
            ],
            "figure_captions": parsed.get("figure_captions", []),
            "footnotes_count": len(parsed.get("footnotes", [])),
            "references_count": len(parsed.get("references", [])),
            "running_elements_count": len(parsed.get("running_elements", [])),
            "full_document_json": "parsed_document.json",
            "full_document_markdown": "parsed_document.md",
        }

    prior_changes: List[Dict[str, Any]] = []
    existing_res_path = output_dir / "result.json"
    if existing_res_path.is_file():
        try:
            prev_res = read_json(existing_res_path)
            if isinstance(prev_res.get("change_records"), list):
                prior_changes = list(prev_res["change_records"])
        except Exception:
            pass
    document_structure = build_document_structure(parsed)
    all_changes = prior_changes + (change_records or []) + [
        {
            "timestamp": ts,
            "stage": "verify_and_pack",
            "action": f"Ran deterministic audit (parse_status={audit['parse_status']}) and packed compact Harbor result.json.",
            "details": {
                "checks_passed": sum(1 for c in audit["checks"] if c["status"] == "pass"),
                "checks_total": len(audit["checks"]),
                "uncertainty_count": len(audit["uncertainties"]),
                "artifact_count": len(artifacts),
                "mirrored_files": mirrored_files,
                "explicit_contract_overrides": sorted(explicit_contract_values.keys()),
            },
        }
    ]

    prelim_parse_status = str(audit.get("parse_status", "partial"))
    prelim_status = str(audit.get("overall_status", "partial"))
    prelim_case_status = (
        "blocked" if prelim_status == "blocked"
        else ("complete" if prelim_status == "completed" else "incomplete")
    )
    case_id = case_data.get("case_id") or manifest.get("case_id") or "unknown_case"
    payload: Dict[str, Any] = {
        "case_id": case_id,
        "parse_status": prelim_parse_status,
        "case_status": prelim_case_status,
        "status": prelim_status,
        "status_reason": "Pending final deterministic verification.",
        "generated_at": ts,
        "summary": summary_obj,
        "documents": documents_index,
        "document_structure": document_structure,
        "parsed_result": parsed_result_index,
        "sources": sources,
        "uncertainty": audit["uncertainties"],
        "missing_information": list(audit.get("missing_information") or []),
        "verification": {},
        "change_records": all_changes,
        "audit_summary": {
            "overall_status": prelim_status,
            "parse_status": prelim_parse_status,
            "case_status": prelim_case_status,
            "checks": audit["checks"],
            "metrics": audit.get("metrics", {}),
        },
        "artifacts": artifacts,
    }

    auto_ctx = {
        "parsed_doc": parsed,
        "tables_doc": tables_doc,
        "triage": triage,
        "ocr_doc": ocr_doc,
        "parsed_md": parsed_md_text,
    }
    packed = preserve_output_contract(
        case_data,
        payload,
        contract_values=explicit_contract_values,
        auto_map_context=auto_ctx,
    )

    verification, missing_information, final_parse_status, final_case_status, final_status, final_reason, leaks = (
        _finalize_verification_and_status(
            case_data=case_data,
            packed=packed,
            audit=audit,
            triage=triage,
            parsed=parsed,
            tables_doc=tables_doc,
            ocr_doc=ocr_doc,
            explicit_keys=list(explicit_contract_values.keys()),
        )
    )
    packed["parse_status"] = final_parse_status
    packed["case_status"] = final_case_status
    packed["status"] = final_status
    packed["status_reason"] = final_reason
    if isinstance(packed.get("verification"), dict) or "verification" not in packed:
        packed["verification"] = verification
    if isinstance(packed.get("missing_information"), list) or "missing_information" not in packed:
        packed["missing_information"] = missing_information
    if isinstance(packed.get("audit_summary"), dict):
        packed["audit_summary"]["overall_status"] = final_status
        packed["audit_summary"]["parse_status"] = final_parse_status
        packed["audit_summary"]["case_status"] = final_case_status

    # Persist finalized audit report JSON with verification & decoupled statuses
    audit_report["parse_status"] = final_parse_status
    audit_report["case_status"] = final_case_status
    audit_report["overall_status"] = final_status
    audit_report["verification"] = verification
    audit_report["missing_information"] = missing_information
    write_json_atomic(work_dir / "audit" / "audit_report.json", audit_report)
    write_json_atomic(output_dir / "audit_report.json", audit_report)

    packed, was_compacted, res_bytes = compact_result_payload(
        packed,
        max_bytes=58000,
        protected_keys=list(explicit_contract_values.keys()),
    )

    audit_md_text = _render_audit_markdown(
        case_id=case_id,
        audit=audit,
        leaks=leaks,
        result_bytes=res_bytes,
        compacted=was_compacted,
        mirrored=mirrored_files,
        parse_status=final_parse_status,
        case_status=final_case_status,
        verification=verification,
        missing_information=missing_information,
    )
    audit_md_path = output_dir / "audit_report.md"
    write_text_atomic(audit_md_path, audit_md_text)
    if not any(a["path"] == "audit_report.md" for a in packed.get("artifacts", [])):
        packed.setdefault("artifacts", []).append({
            "path": "audit_report.md",
            "type": "audit_markdown",
            "size_bytes": audit_md_path.stat().st_size,
            "description": "Four-pillar self-audit summary (提得全/排得对/拆得清/核得回)",
        })
        packed, was_compacted_2, res_bytes_2 = compact_result_payload(
            packed,
            max_bytes=58000,
            protected_keys=list(explicit_contract_values.keys()),
        )
        if was_compacted_2 or res_bytes_2 != res_bytes:
            was_compacted = was_compacted or was_compacted_2
            res_bytes = res_bytes_2
            audit_md_text = _render_audit_markdown(
                case_id=case_id,
                audit=audit,
                leaks=leaks,
                result_bytes=res_bytes,
                compacted=was_compacted,
                mirrored=mirrored_files,
                parse_status=final_parse_status,
                case_status=final_case_status,
                verification=verification,
                missing_information=missing_information,
            )
            write_text_atomic(audit_md_path, audit_md_text)

    write_json_atomic(output_dir / "result.json", packed)
    return packed


def patch_existing_result(
    case_path: Optional[Path],
    result_path: Path,
    contract_values_path: Path,
) -> Dict[str, Any]:
    """Sparsely patch bespoke output_contract / Q&A answers into an existing result.json and re-verify."""
    existing = read_json(result_path)
    if not isinstance(existing, dict):
        raise ValueError(f"Existing result.json is not an object: {result_path}")
    case_data = read_json(case_path) if (case_path and case_path.is_file()) else {}
    if not isinstance(case_data, dict):
        case_data = {}
    patch_vals = read_json(contract_values_path)
    if not isinstance(patch_vals, dict):
        raise ValueError(f"Contract values file must be a JSON object: {contract_values_path}")

    # Collect previously overridden keys + new patch keys for deterministic grounding back-verification
    prior_explicit_keys: set = set(patch_vals.keys())
    for cr in existing.get("change_records") or []:
        if isinstance(cr, dict) and isinstance(cr.get("details"), dict):
            for list_k in ("explicit_contract_overrides", "fields"):
                vals = cr["details"].get(list_k)
                if isinstance(vals, list):
                    for item in vals:
                        if isinstance(item, str):
                            prior_explicit_keys.add(item)

    ts = utc_now_iso()
    existing.setdefault("change_records", []).append({
        "timestamp": ts,
        "stage": "patch_contract_values",
        "action": f"Applied sparse contract override fields: {sorted(patch_vals.keys())}.",
        "details": {"fields": sorted(patch_vals.keys())},
    })
    packed = preserve_output_contract(
        case_data,
        existing,
        contract_values=patch_vals,
        preserve_existing_resolution=True,
    )

    # Load sibling parsed outputs in output_dir to re-run full deterministic verification & status decision
    out_dir = result_path.parent
    triage_p = out_dir / "triage_report.json"
    parsed_p = out_dir / "parsed_document.json"
    tables_p = out_dir / "tables.json"
    audit_p = out_dir / "audit_report.json"

    triage = read_json(triage_p) if triage_p.is_file() else {"readable": existing.get("parse_status") != "failed"}
    parsed = read_json(parsed_p) if parsed_p.is_file() else None
    tables_doc = read_json(tables_p) if tables_p.is_file() else None
    if parsed is not None and isinstance(triage, dict):
        audit = audit_parsed_document(triage, parsed, tables_doc, None)
    elif audit_p.is_file():
        audit = read_json(audit_p)
    else:
        audit = {
            "parse_status": existing.get("parse_status", "ok"),
            "has_blocking_parse_issue": existing.get("parse_status") in ("failed",),
            "overall_status": existing.get("status", "partial"),
            "checks": (existing.get("audit_summary") or {}).get("checks", []) if isinstance(existing.get("audit_summary"), dict) else [],
            "metrics": (existing.get("audit_summary") or {}).get("metrics", {}) if isinstance(existing.get("audit_summary"), dict) else {},
            "uncertainties": existing.get("uncertainty") or [],
            "missing_information": [
                m for m in (existing.get("missing_information") or [])
                if isinstance(m, dict) and m.get("reason") != "not_reported"
            ],
        }

    verification, missing_information, final_parse_status, final_case_status, final_status, final_reason, leaks = (
        _finalize_verification_and_status(
            case_data=case_data,
            packed=packed,
            audit=audit,
            triage=triage if isinstance(triage, dict) else {"readable": False},
            parsed=parsed,
            tables_doc=tables_doc,
            ocr_doc=None,
            explicit_keys=sorted(prior_explicit_keys),
        )
    )
    packed["parse_status"] = final_parse_status
    packed["case_status"] = final_case_status
    packed["status"] = final_status
    packed["status_reason"] = final_reason
    if isinstance(packed.get("verification"), dict) or "verification" not in packed:
        packed["verification"] = verification
    if isinstance(packed.get("missing_information"), list) or "missing_information" not in packed:
        packed["missing_information"] = missing_information
    if isinstance(packed.get("audit_summary"), dict):
        packed["audit_summary"]["overall_status"] = final_status
        packed["audit_summary"]["parse_status"] = final_parse_status
        packed["audit_summary"]["case_status"] = final_case_status

    packed, was_compacted, res_bytes = compact_result_payload(
        packed,
        max_bytes=58000,
        protected_keys=list(patch_vals.keys()),
    )
    if (out_dir / "audit_report.md").is_file():
        audit_md_text = _render_audit_markdown(
            case_id=str(packed.get("case_id", "unknown_case")),
            audit=audit,
            leaks=leaks,
            result_bytes=res_bytes,
            compacted=was_compacted,
            mirrored=[],
            parse_status=final_parse_status,
            case_status=final_case_status,
            verification=verification,
            missing_information=missing_information,
        )
        write_text_atomic(out_dir / "audit_report.md", audit_md_text)
    write_json_atomic(result_path, packed)
    return packed


def validate_existing_result(case_path: Optional[Path], result_path: Path) -> Tuple[bool, List[str]]:
    """Validate that an existing /app/output/result.json satisfies Harbor contract invariants."""
    errors: List[str] = []
    if not result_path.is_file():
        return False, [f"Result file not found: {result_path}"]
    res = read_json(result_path)
    if not isinstance(res, dict):
        return False, ["result.json root is not a JSON object."]

    for req_key in ("case_id", "status", "parse_status", "case_status", "sources", "uncertainty", "missing_information", "change_records"):
        if req_key not in res:
            errors.append(f"Missing required field: {req_key}")

    if res.get("status") not in ("completed", "partial", "blocked", "failed"):
        errors.append(f"Invalid status value: {res.get('status')}")
    if res.get("parse_status") not in ("ok", "partial", "failed"):
        errors.append(f"Invalid parse_status value: {res.get('parse_status')}")
    if res.get("case_status") not in ("complete", "incomplete", "blocked", "failed"):
        errors.append(f"Invalid case_status value: {res.get('case_status')}")
    elif CASE_TO_LEGACY_STATUS.get(res.get("case_status")) != res.get("status"):
        errors.append(
            f"Unsynchronized status/case_status: case_status={res.get('case_status')!r} "
            f"expects status={CASE_TO_LEGACY_STATUS.get(res.get('case_status'))!r}, got {res.get('status')!r}"
        )

    if case_path and case_path.is_file():
        case_data = read_json(case_path)
        if isinstance(case_data, dict):
            if "case_id" in case_data and res.get("case_id") != case_data["case_id"]:
                errors.append(f"case_id mismatch: expected {case_data['case_id']}, got {res.get('case_id')}")
            if "output_contract" in case_data:
                if "output_contract" not in res:
                    errors.append("Missing original output_contract field.")
                elif res["output_contract"] != case_data["output_contract"]:
                    errors.append("output_contract differs from original case.json output_contract.")
                _, specs = extract_contract_field_specs(case_data["output_contract"])
                for k in specs:
                    if k not in res:
                        errors.append(f"Missing required/declared output_contract key at top level: {k}")
                errors.extend(find_contract_placeholder_leaks(case_data, res))

    return len(errors) == 0, errors


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify parsed outputs and pack Harbor result.json (V3).")
    parser.add_argument("--case", default=None, help="Path to case.json")
    parser.add_argument("--task", default=None, help="Path to task.md")
    parser.add_argument("--work-dir", default="/app/work", help="Working directory")
    parser.add_argument("--output-dir", default="/app/output", help="Output directory")
    parser.add_argument("--contract-values", default=None, help="JSON file with explicit top-level contract values")
    parser.add_argument("--patch-existing", action="store_true", help="Patch --contract-values directly onto existing output_dir/result.json")
    parser.add_argument("--validate-only", action="store_true", help="Only validate existing output_dir/result.json")
    args = parser.parse_args()

    case_p = Path(args.case) if args.case else (Path("/input/case.json") if Path("/input/case.json").is_file() else None)
    task_p = Path(args.task) if args.task else (case_p.parent / "task.md" if case_p and (case_p.parent / "task.md").is_file() else None)
    out_dir = Path(args.output_dir)

    if args.validate_only:
        ok, errs = validate_existing_result(case_p, out_dir / "result.json")
        if ok:
            print("[validate] PASS: result.json satisfies Harbor output_contract, decoupled statuses, zero placeholder leaks, and required fields.")
            return 0
        for e in errs:
            print(f"[validate] FAIL: {e}", file=sys.stderr)
        return 1

    if args.patch_existing:
        if not args.contract_values:
            print("[patch] ERROR: --patch-existing requires --contract-values <json_file>.", file=sys.stderr)
            return 1
        packed = patch_existing_result(case_p, out_dir / "result.json", Path(args.contract_values))
        print(
            f"[patch] OK case_id={packed['case_id']} parse_status={packed.get('parse_status')} "
            f"case_status={packed.get('case_status')} status={packed['status']}"
        )
        return 0

    packed = run_verify_and_pack(
        case_path=case_p,
        task_path=task_p,
        work_dir=Path(args.work_dir),
        output_dir=out_dir,
        contract_values_path=Path(args.contract_values) if args.contract_values else None,
    )
    print(
        f"[pack] case_id={packed['case_id']} parse_status={packed.get('parse_status')} "
        f"case_status={packed.get('case_status')} status={packed['status']} "
        f"uncertainties={len(packed['uncertainty'])} artifacts={len(packed['artifacts'])}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
