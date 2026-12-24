#!/usr/bin/env python3
"""Deterministic SVG figure-series inventory, style/asset harmonizer, and preview helper.

Pure Python 3 standard library (with optional pymupdf/fitz or cairosvg PNG preview).
Supports BOTH inspection (--mode inspect) and deterministic SVG style/terminology/asset
harmonization (--mode harmonize) across multi-figure SVG series driven by supplied
style.json, assets_map.json, and terms.csv—without altering scientific object counts,
panel order, layout orientation, or connector directions.

Usage:
  PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/harmonize_svg_series.py \
      --mode inspect --input-dir /input --work-dir /app/work
  PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/harmonize_svg_series.py \
      --mode harmonize --input-dir /input --work-dir /app/work --output-dir /app/output
"""
from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse
import csv
import datetime
import hashlib
import json
import re
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

SVG_NS = "http://www.w3.org/2000/svg"
ET.register_namespace("", SVG_NS)

HEX_RE = re.compile(r"#[0-9a-fA-F]{3,8}\b")


def utc_now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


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


def _parse_style(style_str: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for part in (style_str or "").split(";"):
        if ":" in part:
            k, v = part.split(":", 1)
            k, v = k.strip().lower(), v.strip()
            if k:
                out[k] = v
    return out


def _format_style(style_map: dict[str, str]) -> str:
    return "; ".join(f"{k}: {v}" for k, v in style_map.items() if v != "")


def inspect_svg_file(path: Path) -> dict[str, Any]:
    try:
        tree = ET.parse(path)
        root = tree.getroot()
    except Exception as exc:
        return {"parse_status": "error", "error": f"{type(exc).__name__}: {exc}"}

    group_ids: list[str] = []
    texts: list[str] = []
    fonts: set[str] = set()
    font_sizes: set[str] = set()
    fills: set[str] = set()
    strokes: set[str] = set()
    stroke_widths: set[str] = set()
    shape_counts: dict[str, int] = {}

    for el in root.iter():
        lt = _local(el.tag)
        if lt in ("rect", "circle", "ellipse", "polygon", "polyline", "path", "line"):
            shape_counts[lt] = shape_counts.get(lt, 0) + 1
        if lt == "g" and el.attrib.get("id"):
            group_ids.append(el.attrib["id"])
        st = _parse_style(el.attrib.get("style", ""))
        ff = el.attrib.get("font-family") or st.get("font-family")
        fs = el.attrib.get("font-size") or st.get("font-size")
        fl = el.attrib.get("fill") or st.get("fill")
        sk = el.attrib.get("stroke") or st.get("stroke")
        sw = el.attrib.get("stroke-width") or st.get("stroke-width")
        if ff:
            fonts.add(ff)
        if fs:
            font_sizes.add(fs)
        if fl and fl.lower() != "none":
            fills.add(fl.lower())
        if sk and sk.lower() != "none":
            strokes.add(sk.lower())
        if sw:
            stroke_widths.add(sw)
        if lt == "text":
            txt = "".join(el.itertext()).strip()
            if txt:
                texts.append(txt)

    return {
        "parse_status": "ok",
        "width": root.attrib.get("width"),
        "height": root.attrib.get("height"),
        "viewBox": root.attrib.get("viewBox"),
        "group_ids": group_ids,
        "shape_counts": shape_counts,
        "text_count": len(texts),
        "texts": texts[:60],
        "fonts": sorted(fonts),
        "font_sizes": sorted(font_sizes),
        "fills": sorted(fills),
        "strokes": sorted(strokes),
        "stroke_widths": sorted(stroke_widths),
    }


def _load_terms_map(path: Path) -> dict[str, str]:
    mapping: dict[str, str] = {}
    try:
        rows = list(csv.DictReader(path.read_text(encoding="utf-8-sig").splitlines()))
    except Exception:
        return mapping
    for row in rows:
        low = {str(k or "").strip().lower(): (v or "").strip() for k, v in row.items()}
        src = low.get("source") or low.get("raw") or low.get("alias") or low.get("variant") or low.get("old") or low.get("from")
        tgt = low.get("canonical") or low.get("target") or low.get("standard") or low.get("preferred") or low.get("new") or low.get("to")
        if src and tgt and src != tgt:
            mapping[src] = tgt
    return mapping


def render_svg_preview_png(svg_path: Path, png_path: Path, dpi: int = 200) -> dict[str, Any]:
    """Render an editable SVG to a real PNG preview if pymupdf/fitz or cairosvg is available."""
    try:
        import cairosvg  # type: ignore
        cairosvg.svg2png(url=str(svg_path), write_to=str(png_path), dpi=dpi)
        return {"rendered": True, "tool": "cairosvg", "path": str(png_path)}
    except Exception:
        pass
    fitz_mod = None
    try:
        import pymupdf as fitz_mod  # type: ignore
    except Exception:
        try:
            import fitz as fitz_mod  # type: ignore
        except Exception:
            fitz_mod = None
    if fitz_mod is not None:
        try:
            doc = fitz_mod.open(str(svg_path))
            pdf_bytes = doc.convert_to_pdf()
            doc.close()
            pdf_doc = fitz_mod.open("pdf", pdf_bytes)
            pix = pdf_doc[0].get_pixmap(dpi=dpi)
            pix.save(str(png_path))
            pdf_doc.close()
            return {"rendered": True, "tool": "pymupdf", "path": str(png_path), "width_px": pix.width, "height_px": pix.height}
        except Exception as exc:
            return {"rendered": False, "tool": "pymupdf", "error": str(exc)}
    return {"rendered": False, "tool": None, "error": "No SVG rasterizer (cairosvg/pymupdf) installed"}


def inspect_series(input_dir: Path, work_dir: Path) -> dict[str, Any]:
    work_dir.mkdir(parents=True, exist_ok=True)
    inventory: list[dict[str, Any]] = []
    svgs: dict[str, Any] = {}
    style_files: dict[str, Any] = {}
    assets_maps: dict[str, Any] = {}
    terms_maps: dict[str, dict[str, str]] = {}
    case_data: dict[str, Any] = {}
    task_md = ""
    input_errors: list[str] = []

    if not input_dir.is_dir():
        input_errors.append(f"Input directory does not exist: {input_dir}")
    else:
        for p in sorted(input_dir.rglob("*")):
            if not p.is_file() or p.is_symlink():
                continue
            rel = p.relative_to(input_dir).as_posix()
            ext = p.suffix.lower()
            lname = p.name.lower()
            rec: dict[str, Any] = {"rel_path": rel, "size_bytes": p.stat().st_size, "sha256": sha256_file(p), "ext": ext}
            if lname == "case.json":
                try:
                    case_data = json.loads(p.read_text(encoding="utf-8-sig"))
                    rec["role"] = "case_metadata"
                except Exception as exc:
                    input_errors.append(f"{rel}: {exc}")
            elif lname == "task.md":
                task_md = p.read_text(encoding="utf-8-sig", errors="replace")
                rec["role"] = "task_prompt"
            elif ext == ".svg":
                info = inspect_svg_file(p)
                svgs[rel] = info
                rec["role"] = "series_svg" if "series" in lname or "fig" in lname or "panel" in lname else "asset_or_svg"
                if info.get("parse_status") != "ok":
                    input_errors.append(f"{rel}: {info.get('error')}")
            elif ext == ".json" and "style" in lname:
                try:
                    style_files[rel] = json.loads(p.read_text(encoding="utf-8-sig"))
                    rec["role"] = "style_config"
                except Exception as exc:
                    input_errors.append(f"{rel}: {exc}")
            elif ext == ".json" and ("asset" in lname or "map" in lname):
                try:
                    assets_maps[rel] = json.loads(p.read_text(encoding="utf-8-sig"))
                    rec["role"] = "assets_map"
                except Exception as exc:
                    input_errors.append(f"{rel}: {exc}")
            elif ext == ".csv" and "term" in lname:
                terms_maps[rel] = _load_terms_map(p)
                rec["role"] = "terms_map"
            inventory.append(rec)

    parse_status = "failed" if (input_errors and not svgs) else ("partial" if input_errors else "ok")
    inv_obj = {
        "schema_version": "1.0",
        "generated_at_utc": utc_now(),
        "input_dir": str(input_dir.resolve()),
        "work_dir": str(work_dir.resolve()),
        "case_id": case_data.get("case_id"),
        "output_contract": case_data.get("output_contract"),
        "task_md_excerpt": task_md[:1500],
        "parse_status": parse_status,
        "inventory": inventory,
        "svgs": svgs,
        "style_configs": style_files,
        "assets_maps": assets_maps,
        "terms_maps": terms_maps,
        "input_errors": input_errors,
    }
    (work_dir / "series_inventory.json").write_text(json.dumps(inv_obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return inv_obj


def harmonize_svg_tree(
    svg_path: Path,
    style_cfg: dict[str, Any],
    terms_map: dict[str, str],
) -> tuple[ET.ElementTree, dict[str, Any]]:
    """Apply confirmed style_cfg (font, palette, stroke_width, background) and terms_map cleanly."""
    tree = ET.parse(svg_path)
    root = tree.getroot()

    # Extract standard style tokens gracefully from flat or nested style.json shapes
    font_family = style_cfg.get("font_family") or (style_cfg.get("typography") or {}).get("font_family")
    font_size = style_cfg.get("font_size") or (style_cfg.get("typography") or {}).get("font_size")
    stroke_width = style_cfg.get("stroke_width") or (style_cfg.get("lines") or {}).get("stroke_width")
    color_map = style_cfg.get("color_map") or style_cfg.get("palette_map") or {}
    palette = style_cfg.get("palette") or {}
    primary_stroke = style_cfg.get("stroke_color") or (palette.get("stroke") if isinstance(palette, dict) else None)
    text_color = style_cfg.get("text_color") or (palette.get("text") if isinstance(palette, dict) else None)

    norm_cmap = {str(k).lower(): str(v) for k, v in color_map.items()} if isinstance(color_map, dict) else {}
    changes = {"font_updates": 0, "color_updates": 0, "stroke_updates": 0, "term_updates": 0}

    for el in root.iter():
        lt = _local(el.tag)
        st = _parse_style(el.attrib.get("style", ""))
        style_touched = False

        if lt in ("text", "tspan"):
            if font_family:
                if "font-family" in st or "style" in el.attrib:
                    st["font-family"] = str(font_family)
                    style_touched = True
                el.attrib["font-family"] = str(font_family)
                changes["font_updates"] += 1
            if font_size and lt == "text":
                fs_str = str(font_size) if str(font_size).endswith(("px", "pt")) else f"{font_size}pt"
                if "font-size" in st:
                    st["font-size"] = fs_str
                    style_touched = True
                el.attrib["font-size"] = fs_str
            if text_color and lt == "text":
                if "fill" in st:
                    st["fill"] = str(text_color)
                    style_touched = True
                el.attrib["fill"] = str(text_color)
            if terms_map and el.text:
                new_t = el.text
                for src_term, can_term in terms_map.items():
                    if src_term in new_t:
                        new_t = new_t.replace(src_term, can_term)
                if new_t != el.text:
                    el.text = new_t
                    changes["term_updates"] += 1

        if lt in ("rect", "circle", "ellipse", "polygon", "polyline", "path", "line"):
            for attr in ("fill", "stroke"):
                cur = el.attrib.get(attr) or st.get(attr)
                if cur and cur.lower() in norm_cmap:
                    rep = norm_cmap[cur.lower()]
                    if attr in st:
                        st[attr] = rep
                        style_touched = True
                    el.attrib[attr] = rep
                    changes["color_updates"] += 1
            if primary_stroke and (el.attrib.get("stroke") or st.get("stroke")) not in (None, "none"):
                if "stroke" not in el.attrib or el.attrib["stroke"].lower() not in norm_cmap.values():
                    if not norm_cmap:
                        el.attrib["stroke"] = str(primary_stroke)
                        if "stroke" in st:
                            st["stroke"] = str(primary_stroke)
                            style_touched = True
                        changes["color_updates"] += 1
            if stroke_width is not None and (el.attrib.get("stroke") or st.get("stroke")) not in (None, "none"):
                sw_s = str(stroke_width)
                el.attrib["stroke-width"] = sw_s
                if "stroke-width" in st:
                    st["stroke-width"] = sw_s
                    style_touched = True
                changes["stroke_updates"] += 1

        if style_touched:
            el.attrib["style"] = _format_style(st)

    return tree, changes


def run_harmonize(input_dir: Path, work_dir: Path, output_dir: Path, render_png: bool = True) -> dict[str, Any]:
    inv = inspect_series(input_dir, work_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    style_cfg = next(iter(inv["style_configs"].values()), {})
    terms_map: dict[str, str] = {}
    for tm in inv["terms_maps"].values():
        terms_map.update(tm)

    outputs: list[dict[str, Any]] = []
    for rel, sinfo in inv["svgs"].items():
        if sinfo.get("parse_status") != "ok":
            continue
        # Only harmonize series/panel SVGs (keep standalone icon asset SVGs as reference assets)
        role = next((r.get("role") for r in inv["inventory"] if r["rel_path"] == rel), "series_svg")
        if role != "series_svg" and len(inv["svgs"]) > 1 and any(r.get("role") == "series_svg" for r in inv["inventory"]):
            continue
        src_p = input_dir / rel
        tree, changes = harmonize_svg_tree(src_p, style_cfg, terms_map)
        out_svg = output_dir / Path(rel).name
        tree.write(out_svg, encoding="utf-8", xml_declaration=True)
        preview = render_svg_preview_png(out_svg, output_dir / (out_svg.stem + ".png")) if render_png else {"rendered": False}
        outputs.append({
            "source_rel_path": rel,
            "output_svg": str(out_svg),
            "changes": changes,
            "preview": preview,
        })

    # Write locked reusable style config copy
    locked_cfg = {
        "case_id": inv["case_id"],
        "generated_at_utc": utc_now(),
        "style_rules": style_cfg,
        "assets_maps": inv["assets_maps"],
        "terms_applied": terms_map,
        "series_outputs": outputs,
    }
    cfg_path = output_dir / "reusable_style_config.json"
    cfg_path.write_text(json.dumps(locked_cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {"ok": True, "inventory_path": str(work_dir / "series_inventory.json"), "config_path": str(cfg_path), "outputs": outputs}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Inspect and deterministically harmonize SVG figure series.")
    ap.add_argument("--mode", required=True, choices=["inspect", "harmonize"])
    ap.add_argument("--input-dir", required=True)
    ap.add_argument("--work-dir", required=True)
    ap.add_argument("--output-dir", default="")
    ap.add_argument("--no-png", action="store_true")
    args = ap.parse_args(argv)

    if args.mode == "inspect":
        inv = inspect_series(Path(args.input_dir), Path(args.work_dir))
        print(json.dumps({
            "ok": True,
            "inventory_path": str(Path(args.work_dir).resolve() / "series_inventory.json"),
            "case_id": inv["case_id"],
            "parse_status": inv["parse_status"],
            "svg_count": len(inv["svgs"]),
            "style_config_count": len(inv["style_configs"]),
            "assets_map_count": len(inv["assets_maps"]),
            "terms_map_count": len(inv["terms_maps"]),
            "input_error_count": len(inv["input_errors"]),
        }, ensure_ascii=False, indent=2))
        return 0

    if not args.output_dir:
        print(json.dumps({"ok": False, "error": "--output-dir is required in harmonize mode"}))
        return 2
    res = run_harmonize(Path(args.input_dir), Path(args.work_dir), Path(args.output_dir), render_png=not args.no_png)
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
