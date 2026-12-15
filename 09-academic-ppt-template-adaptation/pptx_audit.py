#!/usr/bin/env python3
"""Read-only OOXML audit for PowerPoint .pptx/.potx files.

Uses only the Python standard library. It never extracts or changes the input.
The report exposes presentation order, slide layouts, masters/themes, placeholders,
shape geometry, text/font hints, chart/image relationships, notes presence, and
basic off-canvas geometry. It cannot determine rendered text overflow or visual
quality; render every slide and inspect it separately.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import posixpath
import sys
import zipfile
from pathlib import Path
from typing import Any
import xml.etree.ElementTree as ET

EMU_PER_INCH = 914400.0
NS = {
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
    "c": "http://schemas.openxmlformats.org/drawingml/2006/chart",
    "p": "http://schemas.openxmlformats.org/presentationml/2006/main",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    "rel": "http://schemas.openxmlformats.org/package/2006/relationships",
}
REL_BASE = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/"


def q(ns: str, tag: str) -> str:
    return f"{{{NS[ns]}}}{tag}"


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def read_xml(zf: zipfile.ZipFile, name: str) -> ET.Element | None:
    try:
        return ET.fromstring(zf.read(name))
    except (KeyError, ET.ParseError, OSError):
        return None


def rels_part(part: str) -> str:
    folder, filename = posixpath.split(part)
    return posixpath.join(folder, "_rels", filename + ".rels")


def read_rels(zf: zipfile.ZipFile, owner: str) -> dict[str, dict[str, str]]:
    root = read_xml(zf, rels_part(owner))
    if root is None:
        return {}
    result: dict[str, dict[str, str]] = {}
    for rel in root.findall("rel:Relationship", NS):
        rid = rel.get("Id")
        target = rel.get("Target")
        if not rid or target is None:
            continue
        if rel.get("TargetMode") == "External":
            resolved = target
        elif target.startswith("/"):
            resolved = target.lstrip("/")
        else:
            resolved = posixpath.normpath(posixpath.join(posixpath.dirname(owner), target))
        result[rid] = {
            "target": target,
            "resolved": resolved,
            "type": rel.get("Type", "").removeprefix(REL_BASE),
            "external": rel.get("TargetMode") == "External",
        }
    return result


def inches(value: str | None) -> float | None:
    try:
        return round(int(value) / EMU_PER_INCH, 3) if value is not None else None
    except (TypeError, ValueError):
        return None


def local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def c_nv_pr(element: ET.Element) -> ET.Element | None:
    return next((node for node in element.iter() if local_name(node.tag) == "cNvPr"), None)


def placeholder(element: ET.Element) -> dict[str, Any] | None:
    node = next((node for node in element.iter() if local_name(node.tag) == "ph"), None)
    if node is None:
        return None
    return {"type": node.get("type", "obj"), "idx": node.get("idx", "0")}


def shape_transform(element: ET.Element) -> dict[str, float | None] | None:
    xfrm = None
    for candidate in element.iter():
        if local_name(candidate.tag) == "xfrm" and local_name(candidate.tag).startswith("xfrm"):
            xfrm = candidate
            break
    if xfrm is None:
        return None
    off = next((n for n in xfrm if local_name(n.tag) == "off"), None)
    ext = next((n for n in xfrm if local_name(n.tag) == "ext"), None)
    if off is None or ext is None:
        return None
    return {
        "x": inches(off.get("x")),
        "y": inches(off.get("y")),
        "width": inches(ext.get("cx")),
        "height": inches(ext.get("cy")),
    }


def shape_text(element: ET.Element) -> tuple[str, list[dict[str, Any]]]:
    paragraphs: list[str] = []
    fonts: list[dict[str, Any]] = []
    # A normal shape has one txBody; a table graphicFrame has one per cell.
    text_bodies = [node for node in element.iter() if local_name(node.tag) == "txBody"]
    if not text_bodies:
        return "", fonts
    for tx_body in text_bodies:
        for para in (n for n in tx_body.iter() if local_name(n.tag) == "p"):
            parts: list[str] = []
            for node in para.iter():
                tag = local_name(node.tag)
                if tag == "t" and node.text:
                    parts.append(node.text)
                elif tag == "br":
                    parts.append("\n")
                elif tag == "tab":
                    parts.append("\t")
                if tag in {"rPr", "defRPr", "endParaRPr"}:
                    latin = next((x for x in node if local_name(x.tag) == "latin"), None)
                    east_asia = next((x for x in node if local_name(x.tag) == "ea"), None)
                    solid = next((x for x in node if local_name(x.tag) == "solidFill"), None)
                    color = None
                    if solid is not None and len(solid):
                        color_node = solid[0]
                        color = {"kind": local_name(color_node.tag), "value": color_node.get("val")}
                    record = {
                        "size_pt": round(int(node.get("sz")) / 100, 2) if node.get("sz", "").isdigit() else None,
                        "bold": node.get("b"),
                        "italic": node.get("i"),
                        "latin": latin.get("typeface") if latin is not None else None,
                        "east_asia": east_asia.get("typeface") if east_asia is not None else None,
                        "color": color,
                    }
                    if any(v is not None for v in record.values()) and record not in fonts:
                        fonts.append(record)
            text = "".join(parts)
            if text:
                paragraphs.append(text)
    return "\n".join(paragraphs), fonts


def image_dimensions(data: bytes) -> tuple[int, int] | None:
    # PNG and JPEG dimensions, without loading or decoding image content.
    if data.startswith(b"\x89PNG\r\n\x1a\n") and len(data) >= 24:
        return int.from_bytes(data[16:20], "big"), int.from_bytes(data[20:24], "big")
    if data.startswith(b"\xff\xd8"):
        i = 2
        while i + 4 < len(data):
            if data[i] != 0xFF:
                i += 1
                continue
            marker = data[i + 1]
            i += 2
            if marker in {0xD8, 0xD9} or 0xD0 <= marker <= 0xD7:
                continue
            if i + 2 > len(data):
                break
            length = int.from_bytes(data[i:i + 2], "big")
            if length < 2 or i + length > len(data):
                break
            if marker in {0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF} and length >= 7:
                return int.from_bytes(data[i + 5:i + 7], "big"), int.from_bytes(data[i + 3:i + 5], "big")
            i += length
    return None


def element_media_refs(element: ET.Element, rels: dict[str, dict[str, str]]) -> list[dict[str, Any]]:
    refs: list[dict[str, Any]] = []
    for node in element.iter():
        for attr in (q("r", "embed"), q("r", "link"), q("r", "id")):
            rid = node.get(attr)
            if not rid or rid not in rels:
                continue
            rel = rels[rid]
            if rel["type"] in {"image", "chart", "oleObject", "package", "diagramData", "diagramDrawing", "video", "media"}:
                item = {"type": rel["type"], "target": rel["resolved"], "external": rel["external"]}
                if item not in refs:
                    refs.append(item)
    return refs


def placeholder_inventory(root: ET.Element) -> list[dict[str, Any]]:
    result = []
    tree = root.find("p:cSld/p:spTree", NS)
    if tree is None:
        tree = root.find("p:cSld/p:spTree", NS)
    if tree is None:
        return result
    for element in list(tree):
        ph = placeholder(element)
        if ph is None:
            continue
        nv = c_nv_pr(element)
        text, _ = shape_text(element)
        result.append({
            "name": nv.get("name") if nv is not None else None,
            **ph,
            "text": text[:2000],
        })
    return result


def theme_data(zf: zipfile.ZipFile, theme_part: str | None) -> dict[str, Any] | None:
    if not theme_part:
        return None
    root = read_xml(zf, theme_part)
    if root is None:
        return {"part": theme_part, "error": "theme XML missing or unreadable"}
    major = root.find("a:themeElements/a:fontScheme/a:majorFont", NS)
    minor = root.find("a:themeElements/a:fontScheme/a:minorFont", NS)

    def fonts(scheme: ET.Element | None) -> dict[str, str | None] | None:
        if scheme is None:
            return None
        return {kind: (scheme.find(f"a:{tag}", NS).get("typeface") if scheme.find(f"a:{tag}", NS) is not None else None)
                for kind, tag in (("latin", "latin"), ("east_asia", "ea"), ("complex", "cs"))}

    colors: dict[str, str | None] = {}
    clr = root.find("a:themeElements/a:clrScheme", NS)
    if clr is not None:
        for entry in list(clr):
            value = next(iter(entry), None)
            colors[local_name(entry.tag)] = (value.get("val") or value.get("lastClr")) if value is not None else None
    return {"part": theme_part, "name": root.get("name"), "major_fonts": fonts(major), "minor_fonts": fonts(minor), "colors": colors}


def get_masters_and_layouts(zf: zipfile.ZipFile, pres_rels: dict[str, dict[str, str]]) -> list[dict[str, Any]]:
    result = []
    master_parts = [r["resolved"] for r in pres_rels.values() if r["type"] == "slideMaster" and not r["external"]]
    for master_part in master_parts:
        master = read_xml(zf, master_part)
        master_rels = read_rels(zf, master_part)
        theme_part = next((r["resolved"] for r in master_rels.values() if r["type"] == "theme" and not r["external"]), None)
        layouts = []
        for rel in master_rels.values():
            if rel["type"] != "slideLayout" or rel["external"]:
                continue
            layout = read_xml(zf, rel["resolved"])
            csld = layout.find("p:cSld", NS) if layout is not None else None
            layouts.append({
                "part": rel["resolved"],
                "name": csld.get("name") if csld is not None else None,
                "placeholders": placeholder_inventory(layout) if layout is not None else [],
            })
        result.append({
            "part": master_part,
            "placeholders": placeholder_inventory(master) if master is not None else [],
            "layouts": layouts,
            "theme": theme_data(zf, theme_part),
        })
    return result


def chart_summary(zf: zipfile.ZipFile, part: str) -> dict[str, Any]:
    root = read_xml(zf, part)
    if root is None:
        return {"part": part, "error": "chart XML missing or unreadable"}
    series = []
    for ser in root.findall(".//c:ser", NS):
        name = None
        for path in ("c:tx/c:strRef/c:strCache/c:pt/c:v", "c:tx/c:strRef/c:strCache/c:pt/c:v", "c:tx/c:v"):
            value = ser.find(path, NS)
            if value is not None and value.text:
                name = value.text
                break
        categories = ser.findall(".//c:cat//c:pt", NS)
        values = ser.findall(".//c:val//c:pt", NS)
        series.append({"name": name, "cached_category_points": len(categories), "cached_value_points": len(values)})
    chart_types = sorted({local_name(n.tag) for n in root.iter() if local_name(n.tag).endswith("Chart")})
    return {"part": part, "chart_types": chart_types, "series": series}


def audit(path: Path) -> dict[str, Any]:
    report: dict[str, Any] = {
        "path": str(path.resolve()),
        "sha256": sha256_file(path),
        "file_bytes": path.stat().st_size,
        "format": path.suffix.lower(),
        "slides": [],
        "masters": [],
        "findings": [],
        "limitations": [
            "Read-only structural audit; it does not render slides or determine text overflow, visual hierarchy, or legibility.",
            "Image pixel dimensions are reported only for PNG/JPEG; all shape positions are reported from explicit OOXML geometry and may omit inherited placeholder geometry.",
            "A notes relationship indicates notes are present, not that notes are semantically complete or exported to a slide-only PDF.",
        ],
    }
    with zipfile.ZipFile(path, "r") as zf:
        bad_member = zf.testzip()
        if bad_member:
            raise ValueError(f"Corrupt ZIP member: {bad_member}")
        names = set(zf.namelist())
        pres = read_xml(zf, "ppt/presentation.xml")
        if pres is None:
            raise ValueError("Not a readable OOXML PowerPoint presentation/template")
        pres_rels = read_rels(zf, "ppt/presentation.xml")
        size = pres.find("p:sldSz", NS)
        if size is not None:
            report["slide_size"] = {
                "width_in": inches(size.get("cx")),
                "height_in": inches(size.get("cy")),
                "orientation": size.get("type"),
            }
        else:
            report["findings"].append("presentation.xml has no explicit slide size")
        report["masters"] = get_masters_and_layouts(zf, pres_rels)
        slide_ids = pres.findall("p:sldIdLst/p:sldId", NS)
        for index, slide_id in enumerate(slide_ids, 1):
            rid = slide_id.get(q("r", "id"))
            rel = pres_rels.get(rid or "")
            if rel is None or rel["external"]:
                report["findings"].append(f"Slide {index}: missing or external presentation relationship {rid}")
                continue
            part = rel["resolved"]
            root = read_xml(zf, part)
            if root is None:
                report["findings"].append(f"Slide {index}: missing/unreadable XML {part}")
                continue
            slide_rels = read_rels(zf, part)
            layout_rel = next((x for x in slide_rels.values() if x["type"] == "slideLayout" and not x["external"]), None)
            layout_root = read_xml(zf, layout_rel["resolved"]) if layout_rel else None
            layout_name = None
            if layout_root is not None:
                csld = layout_root.find("p:cSld", NS)
                layout_name = csld.get("name") if csld is not None else None
            notes_rel = next((x for x in slide_rels.values() if x["type"] == "notesSlide" and not x["external"]), None)
            notes_text = ""
            if notes_rel and notes_rel["resolved"] in names:
                notes_root = read_xml(zf, notes_rel["resolved"])
                if notes_root is not None:
                    note_parts = []
                    for shape in notes_root.findall(".//p:sp", NS):
                        ph = placeholder(shape)
                        if ph and ph["type"] in {"slidenum", "sldNum", "dt", "hdr", "ftr", "sldImg"}:
                            continue
                        text, _ = shape_text(shape)
                        if text:
                            note_parts.append(text)
                    notes_text = "\n".join(note_parts)
            tree = root.find("p:cSld/p:spTree", NS)
            shapes = []
            if tree is not None:
                for element in list(tree):
                    kind = local_name(element.tag)
                    if kind in {"nvGrpSpPr", "grpSpPr"}:
                        continue
                    nv = c_nv_pr(element)
                    transform = shape_transform(element)
                    text, fonts = shape_text(element)
                    media = element_media_refs(element, slide_rels)
                    shape = {
                        "kind": kind,
                        "name": nv.get("name") if nv is not None else None,
                        "id": nv.get("id") if nv is not None else None,
                        "placeholder": placeholder(element),
                        "geometry_in": transform,
                        "text": text[:4000],
                        "text_truncated": len(text) > 4000,
                        "font_hints": fonts,
                        "relationships": media,
                    }
                    if transform and report.get("slide_size"):
                        sw = report["slide_size"].get("width_in")
                        sh = report["slide_size"].get("height_in")
                        x, y, w, h = (transform.get(k) for k in ("x", "y", "width", "height"))
                        if all(isinstance(v, (float, int)) for v in (x, y, w, h, sw, sh)) and (x < -0.01 or y < -0.01 or x + w > sw + 0.01 or y + h > sh + 0.01):
                            shape["off_canvas_geometry"] = True
                            report["findings"].append(f"Slide {index}: shape {shape['name'] or shape['id']} geometry extends beyond slide bounds")
                    for ref in media:
                        target = ref["target"]
                        if ref["external"]:
                            report["findings"].append(f"Slide {index}: external {ref['type']} link {target}")
                        elif ref["type"] == "image" and target in names:
                            try:
                                dims = image_dimensions(zf.read(target))
                                if dims:
                                    ref["pixel_width"], ref["pixel_height"] = dims
                            except (KeyError, OSError):
                                report["findings"].append(f"Slide {index}: missing image part {target}")
                        elif ref["type"] == "chart" and target in names:
                            ref["chart_summary"] = chart_summary(zf, target)
                        elif not ref["external"] and target not in names:
                            report["findings"].append(f"Slide {index}: missing {ref['type']} part {target}")
                    shapes.append(shape)
            report["slides"].append({
                "index": index,
                "part": part,
                "layout_part": layout_rel["resolved"] if layout_rel else None,
                "layout_name": layout_name,
                "has_notes": bool(notes_rel),
                "notes_characters": len(notes_text),
                "notes_text": notes_text[:4000],
                "notes_truncated": len(notes_text) > 4000,
                "shapes": shapes,
            })
        report["slide_count"] = len(report["slides"])
        report["master_count"] = len(report["masters"])
        report["layout_count"] = sum(len(master["layouts"]) for master in report["masters"])
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="Read-only structural audit of a PPTX/POTX template or deck")
    parser.add_argument("files", nargs="+", help="PowerPoint .pptx or .potx file paths")
    parser.add_argument("--out", help="Optional new JSON output file (must not exist); otherwise print to stdout")
    args = parser.parse_args()
    reports = []
    try:
        destination = Path(args.out) if args.out else None
        if destination is not None:
            resolved_destination = destination.resolve()
            for raw in args.files:
                source = Path(raw)
                same_path = resolved_destination == source.resolve()
                same_file = destination.exists() and source.exists() and destination.samefile(source)
                if same_path or same_file:
                    raise ValueError(f"--out must not overwrite an input file: {source}")
            if destination.exists() or destination.is_symlink():
                raise FileExistsError(f"--out already exists; choose a new path: {destination}")
        for raw in args.files:
            path = Path(raw)
            if not path.is_file():
                raise FileNotFoundError(f"Input does not exist or is not a file: {path}")
            if path.suffix.lower() not in {".pptx", ".potx"}:
                raise ValueError(f"Unsupported extension {path.suffix!r}; only .pptx and .potx are accepted")
            reports.append(audit(path))
        payload: Any = reports[0] if len(reports) == 1 else {"files": reports}
        encoded = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
        if destination is not None:
            destination.parent.mkdir(parents=True, exist_ok=True)
            with destination.open("x", encoding="utf-8") as stream:
                stream.write(encoded)
        else:
            sys.stdout.write(encoded)
        return 0
    except (OSError, zipfile.BadZipFile, ValueError) as exc:
        print(f"pptx_audit: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
