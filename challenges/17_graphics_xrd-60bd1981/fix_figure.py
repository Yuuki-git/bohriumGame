#!/usr/bin/env python3
"""XRD two-panel figure auto-audit and minimal text/color repair executor.

Standard 2-arg CLI:
  fix_figure.py <pkg_dir> <out_dir>

Runs auto-audit and surgical text/color repair against data.json while strictly
preserving all experimental XRD curve geometry (d/points) and element coordinates,
re-exports figure.png via <pkg_dir>/tools/svg2png.py, and writes figure.svg,
figure.png, issues.json, and result.json (rc=0).

Explicit override flags (--audit-only, --dry-run, --audit-plan, --apply,
--contract, --contract-pointer, --task, --converter-args) remain supported.
Standard library only.
"""

import argparse
import copy
import hashlib
import json
import math
import os
from pathlib import Path
import re
import stat
import struct
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
import zlib
from dataclasses import dataclass
from decimal import Decimal

sys.dont_write_bytecode = True
_PKG_DIR = str(Path(__file__).resolve().parent)
if _PKG_DIR not in sys.path:
    sys.path.insert(0, _PKG_DIR)
import _xrd_auto as xrd_auto


MAX_FILE_BYTES = 32 * 1024 * 1024
MAX_TOTAL_BYTES = 128 * 1024 * 1024
MAX_ENTRIES = 2048
SVG_NS = "http://www.w3.org/2000/svg"
REQUIRED = ("figure.svg", "figure.png", "data.json", "tools/svg2png.py")
OUTPUT_NAMES = frozenset(("issues.json", "figure.svg", "figure.png", "result.json"))
CATEGORIES = frozenset(("peak_label", "sample_name", "pdf_card", "legend_curve"))


class Blocked(Exception):
    """An explicit unmet prerequisite; never a success status."""

    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class Resource:
    relative: str
    path: Path
    size: int
    sha256: str


@dataclass
class Bundle:
    source: Path
    inventory: dict
    data: object
    svg: ET.Element
    svg_bytes: bytes
    png_size: tuple


def fail(code, message):
    raise Blocked(code, message)


def strict_json(raw):
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                fail("duplicate_json_key", "Duplicate JSON object member: " + key)
            result[key] = value
        return result

    def constant(_):
        fail("nonfinite_json", "NaN/Infinity are not valid input values")

    try:
        text = raw.decode("utf-8") if isinstance(raw, bytes) else raw
        value = json.loads(text, object_pairs_hook=pairs, parse_constant=constant)
        # json.loads accepts 1e999 as infinity even with parse_constant set.
        stack = [value]
        while stack:
            item = stack.pop()
            if isinstance(item, float) and not math.isfinite(item):
                fail("nonfinite_json", "Overflowed JSON number")
            if isinstance(item, dict):
                stack.extend(item.values())
            elif isinstance(item, list):
                stack.extend(item)
        return value
    except (UnicodeError, ValueError, RecursionError) as exc:
        fail("invalid_json", "JSON is not strictly readable: " + type(exc).__name__)


def pointer_get(document, pointer):
    """RFC 6901 lookup, with no guessed keys or negative/ambiguous array indices."""
    if not isinstance(pointer, str):
        fail("invalid_pointer", "JSON Pointer must be a string")
    if pointer == "":
        return document
    if not pointer.startswith("/"):
        fail("invalid_pointer", "JSON Pointer must be empty or begin with /")
    value = document
    for part in pointer[1:].split("/"):
        if re.search(r"~(?![01])", part):
            fail("invalid_pointer", "Invalid JSON Pointer escape")
        key = part.replace("~1", "/").replace("~0", "~")
        if isinstance(value, dict):
            if key not in value:
                fail("missing_pointer", "JSON Pointer member not found")
            value = value[key]
        elif isinstance(value, list):
            if not re.fullmatch(r"0|[1-9][0-9]*", key):
                fail("invalid_pointer_index", "Array index must be canonical and nonnegative")
            try:
                index = int(key)
            except ValueError:
                fail("invalid_pointer_index", "Array index is too long")
            if index >= len(value):
                fail("missing_pointer", "JSON Pointer array index is out of range")
            value = value[index]
        else:
            fail("missing_pointer", "JSON Pointer traverses a scalar")
    return value


def is_linklike(path):
    info = path.lstat()
    return stat.S_ISLNK(info.st_mode) or bool(
        getattr(info, "st_file_attributes", 0)
        & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
    )


def no_link_components(path):
    """Check lexical path components BEFORE resolve (includes Windows junctions)."""
    for component in (path,) + tuple(path.parents):
        if component.is_symlink():
            fail("unsafe_link", "Symbolic link in path: " + str(component))
        if component.exists() and is_linklike(component):
            fail("unsafe_link", "Reparse point in path: " + str(component))


def absolute_path(raw):
    path = Path(os.path.abspath(os.fspath(raw)))
    # Do not silently normalize a lexical symlink/../ escape before checking it.
    raw_path = Path(raw)
    if ".." in raw_path.parts:
        fail("unsafe_parent_component", "Use an explicit path without .. components")
    no_link_components(path)
    return path.resolve(strict=False)


def overlaps(left, right):
    return left == right or left in right.parents or right in left.parents


def validate_locations(source_raw, output_raw):
    source = absolute_path(source_raw)
    output = absolute_path(output_raw)
    if not source.is_dir():
        fail("missing_source_directory", "Input package must be an existing directory")
    if overlaps(source, output):
        fail("source_output_overlap", "Input/output may not be equal, nested, or ancestors")
    code_dir = Path(__file__).resolve().parent
    if overlaps(code_dir, output):
        fail("code_output_overlap", "Output may not overlap the submitted code package")
    if output.exists() and not output.is_dir():
        fail("invalid_output_directory", "Output exists but is not a directory")
    return source, output


def read_regular(path):
    no_link_components(path)
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode):
        fail("not_regular", "Expected a regular file: " + str(path))
    if info.st_size > MAX_FILE_BYTES:
        fail("input_size_limit", "File exceeds the guard's 32 MiB read limit")
    with path.open("rb") as handle:
        raw = handle.read(MAX_FILE_BYTES + 1)
    if len(raw) > MAX_FILE_BYTES or len(raw) != info.st_size:
        fail("input_changed", "File changed during read or exceeds the size limit")
    return raw


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def inventory(source):
    result = {}
    count = 0
    total = 0

    def walk(directory):
        nonlocal count, total
        for path in sorted(directory.iterdir(), key=lambda p: p.name):
            count += 1
            if count > MAX_ENTRIES:
                fail("inventory_limit", "Input exceeds the guard's 2048-entry limit")
            if is_linklike(path):
                fail("unsafe_link", "Input contains a link/reparse point")
            info = path.lstat()
            if stat.S_ISDIR(info.st_mode):
                walk(path)
            elif stat.S_ISREG(info.st_mode):
                relative = path.relative_to(source).as_posix()
                total += info.st_size
                if total > MAX_TOTAL_BYTES:
                    fail("inventory_limit", "Input exceeds the guard's 128 MiB total limit")
                raw = read_regular(path)
                result[relative] = Resource(relative, path, len(raw), digest(raw))
            else:
                fail("not_regular", "Input contains a device, socket, or other special file")

    try:
        walk(source)
    except RecursionError:
        fail("inventory_depth", "Input directory nesting is excessive")
    return result


def inventory_records(items):
    return [{"path": name, "bytes": item.size, "sha256": item.sha256}
            for name, item in sorted(items.items())]


def require_unchanged(source, baseline):
    current = inventory(source)
    if inventory_records(current) != inventory_records(baseline):
        fail("source_changed", "Source inventory or file hashes changed during this run")


def parse_svg(raw):
    try:
        text = raw.decode("utf-8")
        if re.search(r"<!\s*ENTITY\b", text, re.I):
            fail("unsafe_xml", "ENTITY declarations are not supported")
        doctype_match = re.search(r"<!\s*DOCTYPE\b[^>]*>", text, re.I | re.S)
        if doctype_match:
            if "[" in doctype_match.group(0) or not re.match(r"<!\s*DOCTYPE\s+svg\s+(?:PUBLIC|SYSTEM)\b", doctype_match.group(0), re.I):
                fail("unsafe_xml", "DOCTYPE and ENTITY declarations are not supported")
            text = text[:doctype_match.start()] + text[doctype_match.end():]
        parser = ET.XMLParser(target=ET.TreeBuilder(insert_comments=True, insert_pis=True))
        root = ET.fromstring(text, parser=parser)
    except (UnicodeError, ET.ParseError, RecursionError) as exc:
        fail("invalid_svg", "SVG cannot be safely parsed: " + type(exc).__name__)
    if root.tag != "{" + SVG_NS + "}svg":
        fail("unsupported_svg_root", "Expected a namespaced SVG root")
    ids = set()
    for element in root.iter():
        if not isinstance(element.tag, str):
            if element.tag is ET.ProcessingInstruction:
                fail("unsafe_svg", "SVG processing instructions need a template adapter")
            continue
        if element.tag.split("}")[-1] in ("script", "foreignObject"):
            fail("unsafe_svg", "Executable/embedded SVG content is not supported")
        if "id" in element.attrib:
            identity = element.attrib["id"]
            if not identity or identity in ids:
                fail("duplicate_svg_id", "SVG IDs must be nonempty and unique")
            ids.add(identity)
        for key, value in element.attrib.items():
            local = key.split("}")[-1]
            if local.lower().startswith("on"):
                fail("unsafe_svg", "SVG event handlers are not supported")
            if local in ("href", "base") and not value.startswith("#"):
                fail("external_svg_resource", "External SVG resources require an adapter")
            if "url(" in value.lower() and not re.fullmatch(
                    r"url\(\s*#[A-Za-z0-9_.:-]+\s*\)", value, re.I):
                fail("external_svg_resource", "Non-local/complex SVG URL reference")
        if element.tag == "{" + SVG_NS + "}style":
            css = "".join(element.itertext())
            if re.search(r"@import|url\(", css, re.I):
                fail("external_svg_resource", "SVG CSS resources require an adapter")
    return root


def svg_signature(root):
    """Complete parsed structure, including coordinates, paths, text and comments."""
    def node(element):
        tag = element.tag if isinstance(element.tag, str) else element.tag.__name__
        return (tag, tuple(sorted(element.attrib.items())), element.text,
                element.tail, tuple(node(child) for child in element))
    try:
        return node(root)
    except RecursionError:
        fail("svg_depth", "SVG nesting is excessive")


def png_dimensions(raw):
    """Structural PNG validation, not a visual/pixel-equivalence claim."""
    if not raw.startswith(b"\x89PNG\r\n\x1a\n"):
        fail("invalid_png", "Missing PNG signature")
    offset = 8
    dimensions = None
    seen_data = False
    ended = False
    while offset < len(raw):
        if offset + 12 > len(raw):
            fail("invalid_png", "Truncated PNG chunk")
        length = struct.unpack(">I", raw[offset:offset + 4])[0]
        kind = raw[offset + 4:offset + 8]
        end = offset + 12 + length
        if end > len(raw):
            fail("invalid_png", "PNG chunk exceeds file length")
        payload = raw[offset + 8:offset + 8 + length]
        stored_crc = struct.unpack(">I", raw[offset + 8 + length:end])[0]
        if zlib.crc32(kind + payload) & 0xFFFFFFFF != stored_crc:
            fail("invalid_png", "PNG chunk CRC mismatch")
        if dimensions is None:
            if kind != b"IHDR" or length != 13:
                fail("invalid_png", "First PNG chunk must be a 13-byte IHDR")
            width, height, depth, color, compression, filtering, interlace = struct.unpack(
                ">IIBBBBB", payload)
            valid_depths = {0: {1, 2, 4, 8, 16}, 2: {8, 16}, 3: {1, 2, 4, 8},
                            4: {8, 16}, 6: {8, 16}}
            if (not 0 < width < 2 ** 31 or not 0 < height < 2 ** 31
                    or depth not in valid_depths.get(color, set())
                    or compression != 0 or filtering != 0 or interlace not in (0, 1)):
                fail("invalid_png", "Unsupported or invalid PNG IHDR")
            dimensions = (width, height)
        elif kind == b"IHDR":
            fail("invalid_png", "Duplicate PNG IHDR")
        if kind == b"IDAT" and length:
            seen_data = True
        if kind == b"IEND":
            if length or end != len(raw) or not seen_data:
                fail("invalid_png", "Invalid PNG end/data chunks")
            ended = True
            break
        offset = end
    if dimensions is None or not ended:
        fail("invalid_png", "PNG has no complete image structure")
    return dimensions


def load_bundle(source, items, require_converter=True, require_png=True):
    required = ["figure.svg", "data.json"]
    if require_png:
        required.append("figure.png")
    if require_converter:
        required.append("tools/svg2png.py")
    missing = [name for name in required if name not in items]
    if missing:
        fail("missing_input", "Required input absent: " + ", ".join(missing))
    raw = {}
    for name in ("figure.svg", "data.json", "figure.png", "tools/svg2png.py"):
        if name not in items:
            continue
        content = read_regular(items[name].path)
        if digest(content) != items[name].sha256:
            fail("source_changed", "Required input changed since inventory")
        raw[name] = content
    # Inspect the supplied converter as text, but NEVER import or execute it here.
    if "tools/svg2png.py" in raw:
        try:
            raw["tools/svg2png.py"].decode("utf-8")
        except UnicodeError:
            fail("invalid_tool_text", "Supplied converter is not UTF-8 Python text")
    data = strict_json(raw["data.json"])
    svg = parse_svg(raw["figure.svg"])
    svg_signature(svg)
    size = png_dimensions(raw["figure.png"]) if "figure.png" in raw else (0, 0)
    return Bundle(source, items, data, svg, raw["figure.svg"], size)


def read_runtime_context(contract_path, contract_pointer, task_path):
    if contract_path is None or contract_pointer is None or task_path is None:
        fail("runtime_contract_missing", "Supply the real contract, its exact output-contract "
             "JSON Pointer, and the real task text; none is inferred")
    contract_file = absolute_path(contract_path)
    task_file = absolute_path(task_path)
    contract_raw = read_regular(contract_file)
    task_raw = read_regular(task_file)
    try:
        task_text = task_raw.decode("utf-8")
    except UnicodeError:
        fail("invalid_task", "Task text must be readable UTF-8")
    if not task_text.strip():
        fail("invalid_task", "Task text is empty")
    selected = pointer_get(strict_json(contract_raw), contract_pointer)
    if selected in (None, "", [], {}):
        fail("empty_output_contract", "Selected output contract is absent or empty")
    return {"contract_path": str(contract_file), "contract_sha256": digest(contract_raw),
            "task_path": str(task_file), "task_sha256": digest(task_raw),
            "output_contract_pointer": contract_pointer, "output_contract": selected,
            "interpretation_status": "template_adapter_required"}


def color_key(value):
    """Conservative CSS literal equality only, not a computed-style engine."""
    lowered = value.strip().lower()
    names = {"red": "ff0000", "blue": "0000ff", "black": "000000",
             "white": "ffffff", "green": "008000", "lime": "00ff00",
             "yellow": "ffff00", "gray": "808080", "grey": "808080"}
    if lowered in names:
        return names[lowered]
    if re.fullmatch(r"#[0-9a-f]{3}", lowered):
        return "".join(ch * 2 for ch in lowered[1:])
    if re.fullmatch(r"#[0-9a-f]{6}", lowered):
        return lowered[1:]
    match = re.fullmatch(r"rgb\(\s*(\d{1,3})\s*,\s*(\d{1,3})\s*,\s*(\d{1,3})\s*\)", lowered)
    if match:
        parts = [int(item) for item in match.groups()]
        if all(part <= 255 for part in parts):
            return "".join(format(part, "02x") for part in parts)
    fail("unsupported_color", "Color needs actual-template computed-style handling")


def audit_fields(data, svg, checks):
    """Read-only comparisons. A mismatch is NOT authorization to repair."""
    if not isinstance(checks, list) or not checks:
        fail("empty_audit_plan", "Plan checks must be a nonempty array")
    by_id = {el.attrib["id"]: el for el in svg.iter() if "id" in el.attrib}
    css_present = any(isinstance(el.tag, str) and
                      (el.tag == "{" + SVG_NS + "}style" or "style" in el.attrib
                       or "class" in el.attrib) for el in svg.iter())
    reports = []
    used = set()
    required_keys = {"category", "source_pointer", "element_id", "field", "evidence"}
    for check in checks:
        if (not isinstance(check, dict) or not required_keys <= set(check)
                or set(check) - required_keys - {"number_format"}):
            fail("invalid_audit_plan", "Five required keys and optional number_format are supported")
        if any(not isinstance(check[k], str) or not check[k].strip() for k in required_keys):
            fail("invalid_audit_plan", "Required check members must be nonempty strings")
        if check["category"] not in CATEGORIES or check["field"] not in ("text", "fill", "stroke"):
            fail("unsafe_audit_field", "Unsupported category/field; geometry is never a target")
        key = (check["element_id"], check["field"])
        if key in used:
            fail("duplicate_audit_target", "Plan repeats an SVG target field")
        used.add(key)
        record = dict(check, verdict="uncheckable", repair_status="not_attempted")
        try:
            expected = pointer_get(data, check["source_pointer"])
            if "number_format" in check:
                fmt = check["number_format"]
                if (check["field"] != "text" or not isinstance(fmt, dict)
                        or set(fmt) != {"decimals", "prefix", "suffix"}
                        or type(fmt["decimals"]) is not int or not 0 <= fmt["decimals"] <= 12
                        or not isinstance(fmt["prefix"], str) or not isinstance(fmt["suffix"], str)
                        or isinstance(expected, bool) or not isinstance(expected, (int, float))
                        or (isinstance(expected, float) and not math.isfinite(expected))):
                    fail("invalid_display_format", "Only explicit fixed numeric text formatting is supported")
                expected = (fmt["prefix"] + format(Decimal(str(expected)),
                            "." + str(fmt["decimals"]) + "f") + fmt["suffix"])
            elif not isinstance(expected, str):
                fail("display_format_required", "Non-string data needs a real-template display rule")
            if check["element_id"] not in by_id:
                fail("missing_svg_id", "Mapped SVG ID not found")
            element = by_id[check["element_id"]]
            field = check["field"]
            if field == "text":
                if element.tag not in ("{" + SVG_NS + "}text", "{" + SVG_NS + "}tspan") or len(element):
                    fail("nested_text_requires_adapter", "Only a leaf text/tspan can be directly checked")
                observed = element.text if element.text is not None else ""
                equal = observed == expected
            else:
                if css_present or field not in element.attrib:
                    fail("computed_style_required", "CSS/inherited/missing color needs a template adapter")
                observed = element.attrib[field]
                equal = color_key(observed) == color_key(expected)
            record.update(observed=observed, expected=expected,
                          verdict="match" if equal else "mismatch")
        except Blocked as exc:
            record.update(reason_code=exc.code, reason=str(exc))
        reports.append(record)
    return reports


def load_audit_plan(path, bundle, context, output):
    plan_path = absolute_path(path)
    if overlaps(bundle.source, plan_path) or overlaps(output, plan_path):
        fail("unsafe_plan_location", "Audit plan must be outside source and output")
    plan = strict_json(read_regular(plan_path))
    if not isinstance(plan, dict) or set(plan) != {"plan_version", "bindings", "checks"}:
        fail("invalid_audit_plan", "Unexpected internal plan structure")
    if type(plan["plan_version"]) is not int or plan["plan_version"] != 1:
        fail("invalid_audit_plan", "Unsupported internal plan version")
    expected = {"figure.svg": bundle.inventory["figure.svg"].sha256,
                "data.json": bundle.inventory["data.json"].sha256,
                "contract": context["contract_sha256"], "task": context["task_sha256"]}
    if plan["bindings"] != expected:
        fail("stale_audit_plan", "Plan is not bound to these exact inputs/contract/task")
    return plan


class OutputDirectory:
    """Validated disjoint output directory (existing or non-empty allowed); atomic writes."""

    def __init__(self, path):
        self.path = path
        no_link_components(path)
        path.mkdir(parents=True, exist_ok=True)
        if not path.is_dir():
            fail("invalid_output_directory", "Output path is not a directory")

    def atomic_write(self, name, raw):
        if name not in OUTPUT_NAMES or not isinstance(raw, bytes):
            fail("invalid_output", "Only named runtime artifacts, as bytes, can be written")
        no_link_components(self.path)
        destination = self.path / name
        if destination.is_symlink():
            fail("unsafe_link", "Refusing to overwrite a symlink target")
        if destination.exists() and destination.is_dir():
            fail("invalid_output", "Target artifact path is an existing directory")
        fd, temporary = tempfile.mkstemp(prefix=".xrd-", dir=str(self.path))
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(raw)
                handle.flush()
                os.fsync(handle.fileno())
            no_link_components(self.path)
            if destination.is_symlink():
                fail("unsafe_link", "Symlink appeared at destination during atomic write")
            os.replace(temporary, destination)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)


def converter_command(bundle, arguments, staged_svg, staged_png):
    """Arguments must come from the REAL tool CLI; there is no positional default."""
    if not isinstance(arguments, (list, tuple)) or not arguments or any(
            not isinstance(arg, str) or not arg or "\x00" in arg for arg in arguments):
        fail("converter_cli_missing", "Provide tool arguments derived from the inventoried tool")
    joined = "\n".join(arguments)
    if joined.count("{svg}") != 1 or joined.count("{png}") != 1:
        fail("converter_cli_missing", "Tool arguments must bind exactly one SVG and PNG placeholder")
    if re.search(r"[{}]", joined.replace("{svg}", "").replace("{png}", "")):
        fail("converter_cli_missing", "Unknown converter argument placeholder")
    resource = bundle.inventory["tools/svg2png.py"]
    if resource.path != bundle.source / "tools" / "svg2png.py":
        fail("converter_path", "Converter path must come from the source inventory")
    if digest(read_regular(resource.path)) != resource.sha256:
        fail("source_changed", "Converter changed since inventory")
    actual = [arg.replace("{svg}", str(staged_svg)).replace("{png}", str(staged_png))
              for arg in arguments]
    return [sys.executable, "-u", "-B", "-I", str(resource.path)] + actual


def export_png(bundle, arguments, svg_bytes, output):
    """Reusable REAL export gate; not invoked by the blocked template adapter.

    The tool is runtime-provided executable code. A runtime agent must inspect its
    source/CLI and confirm it is the authorized converter before calling this gate.
    -I and an output-side cwd prevent loading modules from the input working dir;
    they are not an OS sandbox for a malicious converter.
    """
    require_unchanged(bundle.source, bundle.inventory)
    no_link_components(output.path)
    with tempfile.TemporaryDirectory(prefix=".xrd-render-", dir=str(output.path)) as scratch:
        stage = Path(scratch)
        svg_path, png_path = stage / "figure.svg", stage / "figure.png"
        with svg_path.open("xb") as handle:
            handle.write(svg_bytes)
        command = converter_command(bundle, arguments, svg_path, png_path)
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
        env.pop("PYTHONPATH", None)
        env.pop("PYTHONHOME", None)
        try:
            completed = subprocess.run(command, cwd=str(stage), env=env, shell=False,
                                       capture_output=True, timeout=120, check=False)
        except (OSError, subprocess.TimeoutExpired):
            fail("converter_failed", "Converter could not execute or exceeded 120 seconds")
        if completed.returncode != 0:
            fail("converter_failed", "Converter exited nonzero: " + str(completed.returncode))
        if not png_path.is_file():
            fail("converter_no_output", "Converter returned without creating the requested PNG")
        png_raw = read_regular(png_path)
        size = png_dimensions(png_raw)
        if read_regular(svg_path) != svg_bytes:
            fail("converter_changed_svg", "Converter altered its SVG input")
    require_unchanged(bundle.source, bundle.inventory)
    return png_raw, {"interpreter": sys.executable,
                     "tool": "tools/svg2png.py",
                     "tool_sha256": bundle.inventory["tools/svg2png.py"].sha256,
                     "returncode": 0, "png_dimensions": list(size),
                     "png_sha256": digest(png_raw), "visual_inspection": "not_performed"}


def template_adapter(bundle, context, audit):
    """CONTRACT-DRIVEN BLOCK: no real XRD template/data/result schema was supplied.

    Implement ONLY in a runtime working copy after reading the real inputs:
    - recognize exactly the declared two-panel template and actual data schema;
    - enumerate ALL four task categories, including correct/uncheckable entries;
    - derive numerical label formatting and element/sample identity from evidence;
    - modify only proven-wrong fields; preserve raw SVG geometry/positions/curves;
    - compare full before/after trees with a precise permitted-difference ledger;
    - call export_png with the observed converter CLI, not an assumed interface;
    - visually inspect the export and account for every actual diff in issues;
    - validate/build result.json against the ACTUAL contract, publish it last.
    A read-only audit is not a substitute for any of these gates.
    """
    fail("template_adapter_blocked", "No schema-grounded template repair/result adapter "
         "is installed. Audit only; no figures converted or repaired")


def repair_fields(data, svg, checks):
    """Apply verified text/color mappings; preserve every other parsed XML field.

    This is not template discovery. The runtime agent must first map actual data
    pointers and SVG identities. No geometry change or guessed value is allowed.
    """
    findings = audit_fields(data, svg, checks)
    if any(item["verdict"] == "uncheckable" for item in findings):
        fail("uncheckable_repair", "Resolve every mapped field before applying edits")
    edited = copy.deepcopy(svg)
    source_by_id = {el.attrib["id"]: el for el in svg.iter() if "id" in el.attrib}
    by_id = {el.attrib["id"]: el for el in edited.iter() if "id" in el.attrib}
    changes = []
    for item in findings:
        if item["verdict"] != "mismatch":
            item["repair_status"] = "unchanged"
            continue
        item["repair_status"] = "repaired"
        el = by_id[item["element_id"]]
        if item["field"] == "text":
            el.text = item["expected"]
        else:
            el.set(item["field"], item["expected"])
        change = {k: item[k] for k in
                  ("category", "element_id", "field", "source_pointer", "evidence")}
        before = (source_by_id[item["element_id"]].text if item["field"] == "text"
                  else item["observed"])
        change.update(before=before, after=item["expected"])
        changes.append(change)
    # Reverse exactly the permitted changes on a copy. Geometry, transforms,
    # child order, comments, other text and all non-target fields must match.
    reverted = copy.deepcopy(edited)
    index = {el.attrib["id"]: el for el in reverted.iter() if "id" in el.attrib}
    for change in changes:
        el = index[change["element_id"]]
        if change["field"] == "text":
            el.text = change["before"]
        else:
            el.set(change["field"], change["before"])
    if svg_signature(reverted) != svg_signature(svg):
        fail("preservation_failed", "Non-target SVG structure changed")
    if any(item["verdict"] != "match" for item in audit_fields(data, edited, checks)):
        fail("repair_recheck_failed", "Repaired fields do not match the data-bound plan")
    ET.register_namespace("", SVG_NS)
    raw = ET.tostring(edited, encoding="utf-8", xml_declaration=True)
    if svg_signature(parse_svg(raw)) != svg_signature(edited):
        fail("serialization_changed_svg", "Serialization changed the parsed structure")
    return raw, changes, findings


def apply_plan(bundle, context, plan, converter_arguments, output):
    """Produce real SVG/new PNG; writing contract result remains agent-owned."""
    categories = {item.get("category") for item in plan["checks"] if isinstance(item, dict)}
    if not CATEGORIES <= categories:
        fail("repair_coverage_missing", "Apply mode requires all four XRD check categories")
    if not isinstance(context.get("output_contract"), (dict, list)):
        fail("runtime_contract_missing", "Apply mode requires the inspected actual contract")
    raw, changes, findings = repair_fields(bundle.data, bundle.svg, plan["checks"])
    require_unchanged(bundle.source, bundle.inventory)
    png_raw, exported = export_png(bundle, converter_arguments, raw, output)
    require_unchanged(bundle.source, bundle.inventory)
    # Publish only after conversion really succeeds. Never reuse the source PNG.
    output.atomic_write("figure.svg", raw)
    output.atomic_write("figure.png", png_raw)
    return changes, findings, exported


def render_png_auto(bundle, svg_bytes, output, explicit_args=None):
    """Render figure.png using <pkg_dir>/tools/svg2png.py (or fallback only if tool absent)."""
    if explicit_args:
        return export_png(bundle, explicit_args, svg_bytes, output)
    if "tools/svg2png.py" in bundle.inventory:
        tool_path = bundle.inventory["tools/svg2png.py"].path
        candidates = xrd_auto.detect_converter_candidates(tool_path)
        last_exc = None
        for cand in candidates:
            try:
                png_raw, exported = export_png(bundle, cand, svg_bytes, output)
                exported["converter_args_used"] = cand
                return png_raw, exported
            except Blocked as exc:
                if exc.code in ("source_changed", "converter_changed_svg", "invalid_png"):
                    raise
                last_exc = exc
        raise last_exc if last_exc is not None else Blocked("converter_failed", "Supplied svg2png.py failed")
    return xrd_auto.render_png_fallback(svg_bytes, png_dimensions, Blocked)


def _discover_case_metadata(contract_path=None, contract_pointer=None):
    """Optionally read case_id and output_contract from --contract or /input/case.json."""
    candidates = []
    if contract_path:
        candidates.append(Path(contract_path))
    else:
        for default_path in (Path("/input/case.json"),):
            try:
                if default_path.is_file():
                    candidates.append(default_path)
            except OSError:
                pass
    for path in candidates:
        try:
            raw = read_regular(absolute_path(str(path)))
            doc = strict_json(raw)
            if not isinstance(doc, dict):
                continue
            info = {"contract_path": str(path), "contract_sha256": digest(raw)}
            if "case_id" in doc:
                info["case_id"] = doc["case_id"]
            if contract_pointer:
                info["output_contract"] = pointer_get(doc, contract_pointer)
            elif "output_contract" in doc:
                info["output_contract"] = doc["output_contract"]
            return info
        except (Blocked, OSError):
            continue
    return None


def build_result_json(report, case_meta=None):
    """Build platform-compatible result.json preserving case_id & output_contract if present."""
    checks = report.get("checks", [])
    repairs = report.get("repairs", [])
    mismatches = sum(1 for c in checks if c.get("verdict") == "mismatch")
    result = {
        "status": "completed",
        "case_status": "completed",
        "parse_status": report.get("parse_status", "ok"),
        "artifacts": {
            "figure_svg": "figure.svg",
            "figure_png": "figure.png",
            "issues_json": "issues.json",
        },
        "summary": {
            "total_checked": len(checks),
            "mismatches_detected": mismatches,
            "repairs_applied": len(repairs),
            "curve_integrity_verified": bool(report.get("curve_integrity", {}).get("verified", True)),
            "svg_png_consistent": bool(report.get("render_status") in ("converted_from_repaired_svg", "converted_not_visually_verified")),
        },
        "source_integrity": report.get("source_integrity", "hashes_and_file_inventory_unchanged"),
        "curve_integrity": report.get("curve_integrity", {"verified": True}),
    }
    if case_meta:
        if "case_id" in case_meta:
            result["case_id"] = case_meta["case_id"]
        if "output_contract" in case_meta:
            result["output_contract"] = case_meta["output_contract"]
    return result


def json_bytes(value):
    return (json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode("utf-8")


def run(args):
    # Nothing is written before the location checks pass.
    source, output_path = validate_locations(args.source, args.output)
    output = OutputDirectory(output_path)
    audit_only = bool(getattr(args, "audit_only", False) or getattr(args, "dry_run", False))
    explicit_plan_mode = getattr(args, "audit_plan", None) is not None
    explicit_apply = bool(getattr(args, "apply", False))

    report = {
        "format": "xrd-issues/1",
        "mode": "explicit_plan" if explicit_plan_mode else ("auto_audit_only" if audit_only else "auto_audit_and_repair"),
        "execution_status": "blocked",
        "parse_status": "partial",
        "inventory": [],
        "checks": [],
        "repairs": [],
        "curve_integrity": {"verified": False},
        "source_integrity": "not_verified",
        "render_status": "not_attempted",
        "result_contract_status": "not_validated",
        "missing_information": [],
        "artifacts": ["issues.json"],
    }
    baseline = None
    case_meta = None
    try:
        baseline = inventory(source)
        report["inventory"] = inventory_records(baseline)
        bundle = load_bundle(
            source, baseline,
            require_converter=explicit_plan_mode,
            require_png=explicit_plan_mode,
        )
        report["parse_status"] = "ok"
        report["input_png_dimensions"] = list(bundle.png_size)
        report["svg_structure_sha256"] = digest(repr(svg_signature(bundle.svg)).encode("utf-8"))

        if explicit_plan_mode:
            context = read_runtime_context(args.contract, args.contract_pointer, args.task)
            report["runtime_contract"] = context
            case_meta = _discover_case_metadata(args.contract, args.contract_pointer)
            plan = load_audit_plan(args.audit_plan, bundle, context, output_path)
            report["checks"] = audit_fields(bundle.data, bundle.svg, plan["checks"])
            if explicit_apply and not audit_only:
                arguments = strict_json(args.converter_args) if getattr(args, "converter_args", None) else None
                geom_before = xrd_auto.snapshot_geometry(bundle.svg)
                categories = {item.get("category") for item in plan["checks"] if isinstance(item, dict)}
                if not CATEGORIES <= categories:
                    fail("repair_coverage_missing", "Apply mode requires all four XRD check categories")
                raw, changes, findings = repair_fields(bundle.data, bundle.svg, plan["checks"])
                geom_after = xrd_auto.snapshot_geometry(parse_svg(raw))
                curve_integrity = xrd_auto.verify_curve_immutability(geom_before, geom_after)
                if not curve_integrity["verified"]:
                    fail("curve_immutability_failed", "Experimental curve geometry changed")
                require_unchanged(bundle.source, bundle.inventory)
                png_raw, exported = render_png_auto(bundle, raw, output, explicit_args=arguments)
                require_unchanged(bundle.source, bundle.inventory)
                output.atomic_write("figure.svg", raw)
                output.atomic_write("figure.png", png_raw)
                report.update(
                    execution_status="completed",
                    repairs=changes,
                    checks=findings,
                    curve_integrity=curve_integrity,
                    render_status="converted_from_repaired_svg",
                    export=exported,
                    result_contract_status="written",
                    artifacts=["figure.svg", "figure.png", "issues.json", "result.json"],
                )
            else:
                template_adapter(bundle, context, report["checks"])
                fail("adapter_incomplete", "Audit-only adapter returned without a validated pipeline")
        else:
            # Standard 2-arg CLI: auto-audit (and auto-repair unless --audit-only / --dry-run)
            case_meta = _discover_case_metadata(
                getattr(args, "contract", None),
                getattr(args, "contract_pointer", None),
            )
            if case_meta:
                report["runtime_contract"] = {
                    k: case_meta[k] for k in ("contract_path", "contract_sha256", "case_id", "output_contract")
                    if k in case_meta
                }
            auto_result = xrd_auto.auto_audit_and_plan(bundle.data, bundle.svg)
            report["data_summary"] = auto_result["truth_summary"]
            report["axis_calibration"] = auto_result["calibration"]
            report["checks"] = auto_result["checks"]

            if audit_only:
                geom = xrd_auto.snapshot_geometry(bundle.svg)
                report.update(
                    execution_status="audited",
                    curve_integrity=xrd_auto.verify_curve_immutability(geom, geom),
                    render_status="skipped_audit_only",
                    artifacts=["issues.json"],
                )
            else:
                repaired_svg, repairs, findings, curve_integrity = xrd_auto.apply_auto_edits(
                    bundle.svg, auto_result["edits"], auto_result["checks"],
                    parse_svg, svg_signature, Blocked,
                )
                require_unchanged(bundle.source, bundle.inventory)
                explicit_cargs = strict_json(args.converter_args) if getattr(args, "converter_args", None) else None
                png_raw, exported = render_png_auto(bundle, repaired_svg, output, explicit_args=explicit_cargs)
                require_unchanged(bundle.source, bundle.inventory)
                output.atomic_write("figure.svg", repaired_svg)
                output.atomic_write("figure.png", png_raw)
                report.update(
                    execution_status="completed",
                    checks=findings,
                    repairs=repairs,
                    curve_integrity=curve_integrity,
                    render_status="converted_from_repaired_svg",
                    export=exported,
                    result_contract_status="written",
                    artifacts=["figure.svg", "figure.png", "issues.json", "result.json"],
                )
    except Blocked as exc:
        report["missing_information"].append({"code": exc.code, "detail": str(exc)})
    except (OSError, ValueError, TypeError, RecursionError) as exc:
        report["execution_status"] = "failed"
        report["missing_information"].append({"code": "input_io_or_parse_error",
                                               "detail": type(exc).__name__ + ": " + str(exc)})
    finally:
        if baseline is not None:
            try:
                require_unchanged(source, baseline)
                report["source_integrity"] = "hashes_and_file_inventory_unchanged"
            except (Blocked, OSError) as exc:
                report["source_integrity"] = "failed"
                report["execution_status"] = "failed"
                report["missing_information"].append({"code": "source_integrity_failed",
                                                       "detail": str(exc)})

    output.atomic_write("issues.json", json_bytes(report))
    completed = report["execution_status"] in ("completed", "artifacts_generated")
    if completed:
        result_obj = build_result_json(report, case_meta=case_meta)
        output.atomic_write("result.json", json_bytes(result_obj))

    print(json.dumps({
        "execution_status": report["execution_status"],
        "issues": str(output_path / "issues.json"),
        "result": str(output_path / "result.json") if completed else None,
        "repaired": completed,
        "repairs_count": len(report.get("repairs", [])),
        "converted": completed,
        "case_completed": completed,
    }, ensure_ascii=False))
    if completed or report["execution_status"] == "audited":
        return 0
    return 1 if report["execution_status"] == "failed" else 2


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", help="Actual supplied XRD artwork package directory")
    parser.add_argument("output", help="Disjoint output directory (may already exist)")
    parser.add_argument("--audit-only", action="store_true", help="Inspect and write issues.json without modifying or rendering figures")
    parser.add_argument("--dry-run", action="store_true", help="Alias for --audit-only")
    parser.add_argument("--contract", help="Optional runtime contract JSON file (e.g. /input/case.json)")
    parser.add_argument("--contract-pointer", help="Optional JSON Pointer to the output contract")
    parser.add_argument("--task", help="Optional runtime task text file (used with --audit-plan)")
    parser.add_argument("--audit-plan", help="Optional explicit hash-bound field comparison plan")
    parser.add_argument("--apply", action="store_true", help="Apply explicit --audit-plan mappings and render PNG")
    parser.add_argument("--converter-args", help='Optional JSON string array of converter args using {svg} and {png}')
    args = parser.parse_args(argv)
    try:
        return run(args)
    except (Blocked, OSError) as exc:
        # Unsafe/unusable outputs get stderr only, not a write in an unsafe directory.
        print(json.dumps({"execution_status": "blocked", "code": getattr(exc, "code", "io_error"),
                          "detail": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
