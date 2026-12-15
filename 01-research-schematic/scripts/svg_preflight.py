#!/usr/bin/env python3
"""Read-only SVG preflight, Python 3.8+ standard library; emits JSON to stdout.

Checks XML/root/viewBox, IDs, literal href/url references, declared dimensions,
and an optional source SHA-256 guard. Does not render, execute SVG, fetch assets,
change files, or verify scientific content, visibility, geometry, fonts or exports.
The JSON is a diagnostic report, NOT a replacement for a case output_contract.
"""

import argparse
from collections import Counter
import hashlib
import json
import math
from pathlib import Path
import re
import sys
from urllib.parse import unquote
import xml.etree.ElementTree as ET

SVG = "http://www.w3.org/2000/svg"
URL = re.compile(r"url\(\s*(?:([\"'])(.*?)\1|([^)]*?))\s*\)", re.I | re.S)
IMPORT = re.compile(r"@import\s+([\"'])(.*?)\1", re.I | re.S)
NUMBER = re.compile(r"([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)\s*([a-zA-Z%]*)")
# viewBox uses four ASCII SVG numbers separated by comma-wsp, not Python floats.
VIEWBOX_NUMBER = r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?"
COMMA_WSP = r"(?:[ \t\r\n]+,?[ \t\r\n]*|,[ \t\r\n]*)"
VIEWBOX = re.compile(
    r"[ \t\r\n]*(" + VIEWBOX_NUMBER + r")"
    + (COMMA_WSP + "(" + VIEWBOX_NUMBER + ")") * 3
    + r"[ \t\r\n]*"
)
URL_ATTRIBUTES = {"style", "fill", "stroke", "filter", "clip-path", "mask", "marker", "marker-start", "marker-mid", "marker-end", "cursor", "color-profile"}
VECTORS = {"path", "rect", "circle", "ellipse", "line", "polyline", "polygon"}


class UnsupportedDTD(ValueError):
    pass


class InlineTreeBuilder(ET.TreeBuilder):
    def doctype(self, name, pubid, system):
        raise UnsupportedDTD("DOCTYPE declarations are not supported by this static preflight.")


def audit_svg(data, expected_sha256=None):
    """Return structural diagnostics for SVG bytes without modifying them."""
    digest = hashlib.sha256(data).hexdigest()
    report = {
        "status": "not_checked",
        "source_sha256": digest,
        "sha256_matches_expected": None if expected_sha256 is None else digest == expected_sha256.lower(),
        "errors": [],
        "warnings": [],
        "not_checked": ["scientific accuracy", "visible coverage/editability", "layout/clipping", "fonts/color", "PDF/PNG content or provenance"],
    }

    def issue(level, code, detail):
        report[level].append({"code": code, "detail": detail})

    def finish():
        report["status"] = "errors_found" if report["errors"] else "no_structural_errors_detected"
        return report

    if report["sha256_matches_expected"] is False:
        issue("errors", "source_changed", "SVG bytes differ from the expected SHA-256; exports need a source-revision review.")
    # Reject actual DTDs before entity expansion, including non-UTF-8 XML.
    # A comment mentioning DOCTYPE is not a declaration.
    try:
        root = ET.fromstring(data, parser=ET.XMLParser(target=InlineTreeBuilder()))
    except UnsupportedDTD as exc:
        issue("errors", "doctype_or_entity", str(exc))
        return finish()
    except (ET.ParseError, ValueError, LookupError) as exc:
        issue("errors", "xml_parse", str(exc))
        return finish()
    if root.tag != "{" + SVG + "}svg":
        issue("errors", "svg_root", "Expected an svg root in the SVG namespace.")

    canvas = {key: root.get(key) for key in ("viewBox", "width", "height")}
    report["declared_canvas"] = canvas
    match = VIEWBOX.fullmatch(canvas["viewBox"] or "")
    try:
        box = [float(match.group(index)) for index in (1, 2, 3, 4)] if match else []
        if len(box) != 4 or not all(math.isfinite(value) for value in box) or box[2] <= 0 or box[3] <= 0:
            raise ValueError
    except (OverflowError, ValueError):
        issue("errors", "viewbox", "Provide four finite viewBox numbers with positive width and height, separated by SVG comma-wsp.")
    for key in ("width", "height"):
        value = canvas[key]
        match = NUMBER.fullmatch(value.strip()) if value else None
        if match is None:
            issue("warnings", "dimension_unverified", key + " is missing or not a simple length; resolve the requested physical size separately.")
        elif not math.isfinite(float(match.group(1))) or float(match.group(1)) <= 0:
            issue("errors", "dimension_nonpositive", key + " must be finite and positive.")
        elif match.group(2).lower() not in ("", "px", "pt", "pc", "mm", "cm", "in"):
            issue("warnings", "dimension_unverified", key + " uses a relative/unknown unit; its absolute size is not verified.")

    elements = list(root.iter())
    ids = Counter(element.get("id") for element in elements if element.get("id") is not None)
    for identifier, count in sorted(ids.items()):
        if not identifier or count > 1:
            issue("errors", "element_id", repr(identifier) + " is empty or occurs " + str(count) + " times.")

    references = []

    def resource(value, location):
        value = value.strip()
        if value.startswith("#"):
            references.append((unquote(value[1:]), location))
        elif value.lower().startswith("data:"):
            issue("warnings", "embedded_resource", location + " embeds data; its contents/editability are not audited.")
        elif value:
            issue("errors", "external_resource", location + " uses a nonlocal resource; inspect the original attribute.")
        else:
            issue("errors", "empty_resource", location + " has an empty resource reference.")

    for element in elements:
        tag = element.tag.rsplit("}", 1)[-1]
        location = tag + ("#" + element.get("id") if element.get("id") else "")
        for key, value in element.attrib.items():
            if key in ("href", "{http://www.w3.org/1999/xlink}href"):
                if value.strip().startswith("#") or (element.tag.startswith("{" + SVG + "}") and tag != "a"):
                    resource(value, location + "/href")
            if key.rsplit("}", 1)[-1].lower() in URL_ATTRIBUTES:
                for match in URL.finditer(value):
                    resource(match.group(2) if match.group(1) else match.group(3), location + "/" + key)
        if element.tag == "{" + SVG + "}style":
            css = "".join(element.itertext())
            for match in URL.finditer(css):
                resource(match.group(2) if match.group(1) else match.group(3), location + "/CSS")
            if IMPORT.search(css):
                issue("errors", "imported_stylesheet", location + " imports another stylesheet; inspect the original CSS.")
            issue("warnings", "css_scope", "Stylesheet selectors, visibility, CSS escapes and computed styles require renderer inspection.")
        if element.tag == "{" + SVG + "}foreignObject":
            issue("warnings", "foreign_object", location + " may render differently across SVG/PDF/PNG tools.")
        if element.tag == "{" + SVG + "}script" or any(key.lower().startswith("on") for key in element.attrib):
            issue("warnings", "active_content", location + " has active content; inspect/remove it before rendering untrusted input.")
    for identifier, location in references:
        if not identifier or identifier not in ids:
            issue("errors", "unresolved_reference", location + " refers to missing #" + identifier)

    counts = Counter(element.tag[len(SVG) + 2:] for element in elements if element.tag.startswith("{" + SVG + "}"))
    report["element_counts"] = {
        "ids": len(ids),
        "local_references": len(references),
        "text": counts["text"],
        "vector_shapes": sum(counts[tag] for tag in VECTORS),
        "images": counts["image"],
    }
    if not counts["text"]:
        issue("warnings", "no_native_text", "No SVG text elements found; check whether labels were flattened or converted to paths.")
    if counts["image"]:
        issue("warnings", "image_content", "Image elements exist; counts cannot establish object-level editability or rule out a raster wrapper.")
    issue("warnings", "static_scope", "Literal references and element counts are not rendered visibility or full CSS/XML/SVG validation; external XML stylesheet instructions are not audited.")
    return finish()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("svg", type=Path, help="Actual SVG to inspect (read only)")
    parser.add_argument("--expect-sha256", help="Digest recorded immediately before exports; fail if the SVG changed")
    args = parser.parse_args(argv)
    if args.expect_sha256 is not None and re.fullmatch(r"[0-9a-fA-F]{64}", args.expect_sha256) is None:
        parser.error("--expect-sha256 must be a 64-character hexadecimal SHA-256")
    try:
        report = audit_svg(args.svg.read_bytes(), args.expect_sha256)
    except OSError as exc:
        report = {"status": "unreadable", "errors": [{"code": "input_read", "detail": str(exc)}]}
    report["source_path"] = str(args.svg)
    print(json.dumps(report, indent=2, ensure_ascii=True))
    return 1 if report["errors"] else 0


if __name__ == "__main__":
    sys.exit(main())
