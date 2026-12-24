#!/usr/bin/env python3
"""Deterministic contract, source-immutability, exported-chart readability, and plotting-hygiene auditor for Ch42.

Pure Python stdlib: parses PNG IHDR/pHYs, SVG XML, and PDF headers without external dependencies.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import pathlib
import re
import struct
import sys
import xml.etree.ElementTree as ET
from typing import Any, Dict, List, Optional

sys.dont_write_bytecode = True

STRICT_PLACEHOLDER_PATTERNS = [
    re.compile(r"^\s*$"),
    re.compile(r"^(?:tbd|todo|fixme|placeholder|string|null|none|\.\.\.)\s*$", re.IGNORECASE),
    re.compile(r"^<[^>]{1,80}>$"),
    re.compile(r"^\{\{[^}]{1,80}\}\}$"),
    re.compile(r"^(?:请填写|待补充|待填写|此处填写).*$"),
    re.compile(r"^[a-z_]+\|[a-z_]+(?:\|[a-z_]+)*$"),
]

DUAL_AXIS_CODE_RE = re.compile(r"\.\s*twinx\s*\(|\.\s*twiny\s*\(|sec\.axis\s*=", re.IGNORECASE)
RAINBOW_CMAP_RE = re.compile(r"['\"](?:jet|rainbow|hsv|gist_rainbow|nipy_spectral)['\"]", re.IGNORECASE)


def sha256_file(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def is_strict_placeholder(val: Any) -> bool:
    if val is None:
        return True
    if isinstance(val, str):
        return any(p.match(val.strip()) for p in STRICT_PLACEHOLDER_PATTERNS)
    if isinstance(val, list):
        return any(is_strict_placeholder(x) for x in val)
    if isinstance(val, dict):
        if not val:
            return False
        return any(is_strict_placeholder(v) for v in val.values())
    return False


def find_placeholder_leaks(result: Dict[str, Any], contract: Dict[str, Any]) -> List[str]:
    leaks: List[str] = []
    allow_empty = {"missing_information", "uncertainties", "uncertainty", "warnings", "limitations", "filters"}
    oc = contract.get("output_contract")
    keys = set(contract.get("required_keys") or []) | set(result.keys())
    for k in sorted(keys):
        if "." in k or k == "output_contract" or k not in result:
            continue
        val = result[k]
        if isinstance(val, list) and not val and k in allow_empty:
            continue
        if isinstance(oc, dict) and k in oc and isinstance(oc[k], str) and val == oc[k]:
            if is_strict_placeholder(val) or re.match(r"^(?:describe|list|provide|summary of|brief|path to)\b", val.strip(), re.I):
                leaks.append(k)
                continue
        if is_strict_placeholder(val):
            leaks.append(k)
    return leaks


def inspect_png(path: pathlib.Path) -> Dict[str, Any]:
    data = path.read_bytes()
    if len(data) < 33 or data[:8] != b"\x89PNG\r\n\x1a\n":
        return {"valid": False, "format": "png", "error": "invalid PNG signature"}
    width, height = struct.unpack(">II", data[16:24])
    dpi_x = dpi_y = None
    pos = 8
    while pos + 12 <= len(data):
        length = struct.unpack(">I", data[pos:pos + 4])[0]
        ctype = data[pos + 4:pos + 8]
        chunk = data[pos + 8:pos + 8 + length]
        if ctype == b"pHYs" and len(chunk) == 9:
            px, py, unit = struct.unpack(">IIB", chunk)
            if unit == 1:  # pixels per meter
                dpi_x = round(px * 0.0254, 1)
                dpi_y = round(py * 0.0254, 1)
        pos += 12 + length
    return {
        "valid": width > 0 and height > 0,
        "format": "png",
        "size_bytes": len(data),
        "width_px": width,
        "height_px": height,
        "dpi_x": dpi_x,
        "dpi_y": dpi_y,
    }


def inspect_svg(path: pathlib.Path) -> Dict[str, Any]:
    raw = path.read_text(encoding="utf-8", errors="replace")
    try:
        root = ET.fromstring(raw)
    except Exception as exc:
        return {"valid": False, "format": "svg", "error": f"malformed SVG XML: {exc}"}
    tag = root.tag.split("}")[-1]
    if tag != "svg":
        return {"valid": False, "format": "svg", "error": f"unexpected root tag {tag!r}"}
    texts = ["".join(el.itertext()).strip() for el in root.iter() if el.tag.split("}")[-1] == "text"]
    texts = [t for t in texts if t]
    primitives = sum(1 for el in root.iter() if el.tag.split("}")[-1] in {"path", "rect", "circle", "ellipse", "line", "polyline", "polygon"})
    tofu = any(("\ufffd" in t or "\u25a1" in t) for t in texts)
    return {
        "valid": primitives > 0 or len(texts) > 0,
        "format": "svg",
        "size_bytes": path.stat().st_size,
        "width": root.attrib.get("width"),
        "height": root.attrib.get("height"),
        "viewBox": root.attrib.get("viewBox"),
        "primitive_count": primitives,
        "text_label_count": len(texts),
        "has_replacement_or_tofu_glyph": tofu,
    }


def inspect_pdf(path: pathlib.Path) -> Dict[str, Any]:
    data = path.read_bytes()
    if not data.startswith(b"%PDF-") or b"%%EOF" not in data[-2048:]:
        return {"valid": False, "format": "pdf", "error": "invalid PDF header or missing %%EOF"}
    mb = re.search(rb"/MediaBox\s*\[\s*([-0-9.]+)\s+([-0-9.]+)\s+([-0-9.]+)\s+([-0-9.]+)\s*\]", data)
    box = [float(x) for x in mb.groups()] if mb else None
    return {
        "valid": len(data) > 200,
        "format": "pdf",
        "size_bytes": len(data),
        "media_box_pt": box,
    }


def inspect_artifact_file(path: pathlib.Path) -> Dict[str, Any]:
    if not path.exists():
        return {"valid": False, "exists": False, "error": f"file does not exist: {path}"}
    if path.stat().st_size == 0:
        return {"valid": False, "exists": True, "error": "empty 0-byte artifact"}
    ext = path.suffix.lower()
    if ext == ".png":
        return {"exists": True, **inspect_png(path)}
    if ext == ".svg":
        return {"exists": True, **inspect_svg(path)}
    if ext == ".pdf":
        return {"exists": True, **inspect_pdf(path)}
    return {"exists": True, "valid": True, "format": ext.lstrip(".") or "unknown", "size_bytes": path.stat().st_size}


def inspect_plot_code(path: pathlib.Path) -> Dict[str, Any]:
    if not path.exists():
        return {"exists": False, "warnings": [f"plot code missing: {path}"]}
    txt = path.read_text(encoding="utf-8", errors="replace")
    warns: List[str] = []
    if DUAL_AXIS_CODE_RE.search(txt):
        warns.append("plot source uses dual axis (twinx/twiny/sec.axis); verify against no-dual-y-axis policy")
    if RAINBOW_CMAP_RE.search(txt):
        warns.append("plot source uses rainbow colormap (jet/rainbow/hsv); switch to perceptually uniform palette")
    return {"exists": True, "size_bytes": len(txt.encode("utf-8")), "warnings": warns}


def audit_chart_deliverables(
    profile: Dict[str, Any],
    result: Dict[str, Any],
    output_dir: pathlib.Path,
    chart_files: List[pathlib.Path],
    code_files: List[pathlib.Path],
) -> Dict[str, Any]:
    errors: List[Dict[str, Any]] = []
    warnings: List[Dict[str, Any]] = []
    checks: Dict[str, Any] = {}
    contract = profile.get("contract") or {}

    # 1. Contract & placeholder integrity
    c_errs: List[str] = []
    expected_cid = contract.get("case_id")
    if expected_cid is not None and result.get("case_id") != expected_cid:
        c_errs.append(f"case_id mismatch: expected {expected_cid!r}, got {result.get('case_id')!r}")
    for rk in contract.get("required_keys") or []:
        if "." in rk:
            cur: Any = result
            miss = False
            for part in rk.split("."):
                if isinstance(cur, dict) and part in cur:
                    cur = cur[part]
                else:
                    miss = True
                    break
            if miss:
                c_errs.append(f"missing required nested key: {rk}")
        elif rk not in result:
            c_errs.append(f"missing required key: {rk}")
    for fpath, allowed in (contract.get("allowed_enums") or {}).items():
        if "." not in fpath and fpath in result and result[fpath] is not None:
            if str(result[fpath]) not in allowed:
                c_errs.append(f"enum violation on {fpath}: {result[fpath]!r} not in {allowed}")
    leaks = find_placeholder_leaks(result, contract)
    if leaks:
        c_errs.append(f"placeholder leaks in keys: {leaks}")
    for rf in contract.get("required_files") or []:
        p = pathlib.Path(rf)
        target = p if p.is_absolute() else (output_dir / p)
        if not target.exists():
            c_errs.append(f"missing required output file: {rf}")
    for m in c_errs:
        errors.append({"check": "contract_integrity", "message": m})
    checks["contract_integrity"] = {"status": "pass" if not c_errs else "fail", "placeholder_leaks": leaks}

    # 2. Source immutability
    imm_errs: List[str] = []
    inp = pathlib.Path(profile.get("input_dir") or "")
    if inp.exists():
        for rec in profile.get("inventory") or []:
            p = inp / rec["rel_path"]
            if not p.exists():
                imm_errs.append(f"input file missing: {rec['rel_path']}")
            elif sha256_file(p) != rec["sha256"]:
                imm_errs.append(f"input file modified: {rec['rel_path']}")
    for m in imm_errs:
        errors.append({"check": "source_immutability", "message": m})
    checks["source_immutability"] = {"status": "pass" if not imm_errs else "fail"}

    # 3. Exported figure inspection
    art_reports: Dict[str, Any] = {}
    art_errs: List[str] = []
    min_dpi = (profile.get("export_hints") or {}).get("mentioned_dpi")
    for cf in chart_files:
        info = inspect_artifact_file(cf)
        art_reports[cf.name] = info
        if not info.get("valid"):
            art_errs.append(f"invalid figure artifact {cf.name}: {info.get('error', 'empty or corrupt')}")
        if info.get("has_replacement_or_tofu_glyph"):
            art_errs.append(f"SVG {cf.name} contains replacement/tofu missing-glyph characters")
        if min_dpi and info.get("format") == "png" and info.get("dpi_x") and info["dpi_x"] < min_dpi - 1:
            warnings.append({"check": "artifact_export", "message": f"PNG {cf.name} DPI ({info['dpi_x']}) below task hint ({min_dpi})"})
    for m in art_errs:
        errors.append({"check": "artifact_export", "message": m})
    checks["artifact_export"] = {"status": "pass" if not art_errs else "fail", "artifacts": art_reports}

    # 4. Plot source hygiene
    code_reports: Dict[str, Any] = {}
    for pf in code_files:
        cr = inspect_plot_code(pf)
        code_reports[pf.name] = cr
        for w in cr.get("warnings") or []:
            warnings.append({"check": "plot_code_hygiene", "message": f"{pf.name}: {w}"})
    checks["plot_code_hygiene"] = {"status": "pass" if not any(c.get("warnings") for c in code_reports.values()) else "warn", "scripts": code_reports}

    # 5. Status coherence (render/parse/case)
    st_errs: List[str] = []
    cs = str(result.get("case_status") or result.get("status") or "").lower()
    rs = str(result.get("render_status") or "").lower()
    if rs in {"failed", "not_started"} and cs == "completed":
        st_errs.append(f"status contradiction: render_status={rs!r} with case_status='completed'")
    if art_errs and cs == "completed":
        st_errs.append("status contradiction: invalid/missing figure artifacts with case_status='completed'")
    if leaks and cs == "completed":
        st_errs.append("status contradiction: placeholder leaks with case_status='completed'")
    for m in st_errs:
        errors.append({"check": "status_coherence", "message": m})
    checks["status_coherence"] = {"status": "pass" if not st_errs else "fail", "case_status": cs, "render_status": rs}

    return {
        "passed": len(errors) == 0,
        "error_count": len(errors),
        "warning_count": len(warnings),
        "checks": checks,
        "errors": errors,
        "warnings": warnings,
    }


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Deterministic chart artifact & contract auditor for Ch42.")
    parser.add_argument("--profile", required=True, help="Path to plot_data_profile.json")
    parser.add_argument("--result", required=True, help="Path to /app/output/result.json")
    parser.add_argument("--chart", action="append", default=[], help="Exported chart file path(s) to reopen and validate")
    parser.add_argument("--code", action="append", default=[], help="Editable plotting script path(s) to check")
    parser.add_argument("--output-dir", help="Output directory for required_files (defaults to --result parent)")
    parser.add_argument("--out", help="Optional path to save audit JSON")
    parser.add_argument("--strict", action="store_true", help="Exit 1 if any error is found")
    args = parser.parse_args(argv)

    profile = json.loads(pathlib.Path(args.profile).read_text(encoding="utf-8"))
    res_p = pathlib.Path(args.result)
    try:
        result = json.loads(res_p.read_text(encoding="utf-8"))
    except Exception as exc:
        print(json.dumps({"passed": False, "error_count": 1, "errors": [{"check": "json_parse", "message": str(exc)}]}, indent=2))
        return 1 if args.strict else 0

    out_dir = pathlib.Path(args.output_dir) if args.output_dir else res_p.parent
    charts = [pathlib.Path(c) for c in args.chart]
    codes = [pathlib.Path(c) for c in args.code]
    report = audit_chart_deliverables(profile, result, out_dir, charts, codes)
    txt = json.dumps(report, ensure_ascii=False, indent=2)
    if args.out:
        op = pathlib.Path(args.out)
        op.parent.mkdir(parents=True, exist_ok=True)
        op.write_text(txt, encoding="utf-8")
    else:
        print(txt)
    return 0 if (report["passed"] or not args.strict) else 1


if __name__ == "__main__":
    raise SystemExit(main())
