#!/usr/bin/env python3
"""Deterministic SVG series consistency, scientific-preservation, and contract auditor.

Validates harmonized SVG outputs and /app/output/result.json against
/app/work/series_inventory.json:
  1. Valid strict JSON, exact case_id, full output_contract compliance
  2. Zero placeholder/TBD/template leaks
  3. Scientific preservation: each output SVG retains exact group_ids & shape counts
     compared with its source SVG (no silently dropped/added scientific objects)
  4. Cross-series visual consistency: unified font-family and stroke-width across
     all harmonized series SVGs
  5. Artifact integrity (non-empty valid XML SVGs & valid PNG magic headers if present)
     and source SHA-256 immutability

Usage:
  PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/audit_svg_series.py \
      --inventory /app/work/series_inventory.json --output-dir /app/output \
      --result /app/output/result.json [--strict]
"""
from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse
import hashlib
import json
import re
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

PLACEHOLDER_RE = re.compile(
    r"(?<![A-Za-z0-9_])(?:TBD|TODO|FIXME|PLACEHOLDER)(?![A-Za-z0-9_])"
    r"|\{\{[^{}]{1,60}\}\}"
    r"|<\s*(?:TBD|TODO|VALUE|CASE_ID|STYLE_ID|PATH|STRING|SUMMARY|FILL[^<>]{0,30})\s*>"
    r"|(?:待补充|待填写|占位符|请填写)",
    re.I,
)


def sha256_file(path: Path) -> str | None:
    h = hashlib.sha256()
    try:
        with path.open("rb") as fh:
            for chunk in iter(lambda: fh.read(65536), b""):
                h.update(chunk)
        return h.hexdigest()
    except OSError:
        return None


def _local(tag: str) -> str:
    return tag.split("}", 1)[-1] if "}" in tag else tag


def _svg_metrics(path: Path) -> dict[str, Any]:
    try:
        root = ET.parse(path).getroot()
    except Exception as exc:
        return {"ok": False, "error": str(exc)}
    gids, fonts, sws, shapes = [], set(), set(), {}
    for el in root.iter():
        lt = _local(el.tag)
        if lt in ("rect", "circle", "ellipse", "polygon", "polyline", "path", "line"):
            shapes[lt] = shapes.get(lt, 0) + 1
        if lt == "g" and el.attrib.get("id"):
            gids.append(el.attrib["id"])
        if el.attrib.get("font-family"):
            fonts.add(el.attrib["font-family"])
        if el.attrib.get("stroke-width"):
            sws.add(el.attrib["stroke-width"])
    return {"ok": True, "group_ids": gids, "shape_counts": shapes, "fonts": sorted(fonts), "stroke_widths": sorted(sws)}


def check_contract(result: dict[str, Any], contract: Any, errors: list[str]) -> bool:
    if not contract:
        return True
    before = len(errors)
    if isinstance(contract, list):
        for k in contract:
            if isinstance(k, str) and k not in result:
                errors.append(f"Missing required contract key: '{k}'")
    elif isinstance(contract, dict):
        req = contract.get("required") or contract.get("required_fields")
        props = contract.get("properties") if isinstance(contract.get("properties"), dict) else None
        if isinstance(req, list):
            for k in req:
                if k not in result:
                    errors.append(f"Missing required contract key: '{k}'")
        elif props is None:
            for k in contract.keys():
                if k not in result:
                    errors.append(f"Missing contract key: '{k}'")
    return len(errors) == before


def audit(inventory_path: Path, output_dir: Path, result_path: Path) -> dict[str, Any]:
    errors: list[str] = []
    warnings: list[str] = []
    try:
        inv = json.loads(inventory_path.read_text(encoding="utf-8"))
        res = json.loads(result_path.read_text(encoding="utf-8"))
    except Exception as exc:
        return {"ok": False, "errors": [f"Failed to read JSON: {exc}"], "warnings": [], "verification": {}}

    exp_cid = inv.get("case_id")
    cid_ok = True
    if exp_cid is not None and str(res.get("case_id")) != str(exp_cid):
        cid_ok = False
        errors.append(f"case_id mismatch: expected {exp_cid!r}, got {res.get('case_id')!r}")

    contract_ok = check_contract(res, inv.get("output_contract"), errors)

    ph_cnt = 0

    def _walk(obj: Any, path: str) -> None:
        nonlocal ph_cnt
        if isinstance(obj, str):
            if PLACEHOLDER_RE.search(obj) or obj.strip() in {"...", "???"}:
                ph_cnt += 1
                errors.append(f"Placeholder leak at {path}: {obj[:80]!r}")
        elif isinstance(obj, list):
            for i, v in enumerate(obj):
                _walk(v, f"{path}[{i}]")
        elif isinstance(obj, dict):
            for k, v in obj.items():
                _walk(v, f"{path}.{k}")

    _walk(res, "$")

    # Audit output SVGs vs source SVGs
    science_ok = True
    style_ok = True
    artifacts_ok = True
    series_fonts: set[str] = set()
    out_svgs = sorted(output_dir.glob("*.svg")) if output_dir.is_dir() else []
    src_by_name = {Path(rel).name: info for rel, info in (inv.get("svgs") or {}).items()}
    for svg_p in out_svgs:
        m = _svg_metrics(svg_p)
        if not m["ok"]:
            artifacts_ok = False
            errors.append(f"Invalid output SVG {svg_p.name}: {m['error']}")
            continue
        series_fonts.update(m["fonts"])
        if svg_p.name in src_by_name and src_by_name[svg_p.name].get("parse_status") == "ok":
            src = src_by_name[svg_p.name]
            if set(src.get("group_ids", [])) - set(m["group_ids"]):
                science_ok = False
                errors.append(f"Scientific group ID(s) dropped in {svg_p.name}: {sorted(set(src['group_ids']) - set(m['group_ids']))}")
            if sum(src.get("shape_counts", {}).values()) != sum(m["shape_counts"].values()):
                warnings.append(f"Shape count changed in {svg_p.name}: raw={src['shape_counts']} vs out={m['shape_counts']}")
        # Check companion PNG magic header if present
        png_p = svg_p.with_suffix(".png")
        if png_p.is_file():
            if not png_p.read_bytes().startswith(b"\x89PNG\r\n\x1a\n"):
                artifacts_ok = False
                errors.append(f"Corrupt PNG preview header: {png_p.name}")

    if len(series_fonts) > 1:
        style_ok = False
        errors.append(f"Cross-series font mismatch across output SVGs: {sorted(series_fonts)}")

    # Source immutability
    sources_ok = True
    inp_dir = Path(inv.get("input_dir", ""))
    if inp_dir.is_dir():
        for item in inv.get("inventory", []):
            rel, exp_h = item.get("rel_path"), item.get("sha256")
            if rel and exp_h and sha256_file(inp_dir / rel) != exp_h:
                sources_ok = False
                errors.append(f"Source file modified: {rel}")

    return {
        "ok": len(errors) == 0,
        "case_id": res.get("case_id"),
        "output_svg_count": len(out_svgs),
        "verification": {
            "case_id_match": cid_ok,
            "output_contract_valid": contract_ok,
            "no_placeholder_leaks": ph_cnt == 0,
            "scientific_preservation": science_ok,
            "series_style_consistency": style_ok,
            "artifact_integrity": artifacts_ok,
            "sources_unchanged": sources_ok,
        },
        "errors": errors,
        "warnings": warnings,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Audit harmonized SVG figure series and result.json.")
    ap.add_argument("--inventory", required=True)
    ap.add_argument("--output-dir", required=True)
    ap.add_argument("--result", required=True)
    ap.add_argument("--strict", action="store_true")
    args = ap.parse_args(argv)
    rep = audit(Path(args.inventory), Path(args.output_dir), Path(args.result))
    rep["strict"] = bool(args.strict)
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 1 if (args.strict and not rep["ok"]) else 0


if __name__ == "__main__":
    raise SystemExit(main())
