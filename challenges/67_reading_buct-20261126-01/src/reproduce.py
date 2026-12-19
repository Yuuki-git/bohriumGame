#!/usr/bin/env python3
"""Conservative, deterministic PDF inventory and extraction pipeline.

Reads a user-supplied PDF using the installed PyMuPDF parser. It never
fabricates a native ARM trace, benchmark score, or paper fact.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import platform
import re
import statistics
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

CHALLENGE_ID = "buct-20261126-01"
PIPELINE_VERSION = "1.0.0"
ROOT = Path(__file__).resolve().parents[1]
RESULTS_DIR = ROOT / "execution" / "results"
RESULT_PATH = RESULTS_DIR / "reproduction.json"
CHARACTERIZATION_PATH = ROOT / "characterization.json"
RUN_LOG_PATH = ROOT / "execution" / "run.log"
MANIFEST_PATH = ROOT / "arm_manifest.json"


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def parser_runtime() -> dict[str, Any]:
    try:
        import pymupdf  # type: ignore
    except ImportError as exc:
        raise RuntimeError("PyMuPDF (import name: pymupdf) is not installed; no package install was attempted.") from exc
    return {
        "name": "PyMuPDF",
        "import_name": "pymupdf",
        "version": str(getattr(pymupdf, "__version__", "unknown")),
        "module_version": str(getattr(pymupdf, "VersionBind", "unknown")),
        "capabilities": {
            "dict_text_blocks": True,
            "page_labels": hasattr(pymupdf.Page, "get_label"),
            "table_detection": hasattr(pymupdf.Page, "find_tables"),
            "ocr_used": False,
        },
    }


def finite_bbox(value: Any) -> list[float] | None:
    try:
        vals = [float(x) for x in value[:4]]
    except (TypeError, ValueError, IndexError):
        return None
    if len(vals) != 4 or not all(math.isfinite(x) for x in vals):
        return None
    return [round(x, 3) for x in vals]


def span_line_text(line: dict[str, Any]) -> str:
    """Rebuild one parser line, adding spaces only when geometry shows a gap."""
    parts: list[str] = []
    previous: dict[str, Any] | None = None
    for span in line.get("spans", []):
        text = str(span.get("text", ""))
        if not text:
            continue
        if previous is not None and parts:
            prev_text = str(previous.get("text", ""))
            prev_box = finite_bbox(previous.get("bbox"))
            cur_box = finite_bbox(span.get("bbox"))
            size = max(float(previous.get("size", 0) or 0), float(span.get("size", 0) or 0), 1.0)
            if prev_box and cur_box:
                gap = cur_box[0] - prev_box[2]
                if gap > size * 0.18 and prev_text[-1:].isalnum() and text[:1].isalnum():
                    parts.append(" ")
        parts.append(text)
        previous = span
    return "".join(parts)


def extract_block_text(block: dict[str, Any]) -> tuple[str, int, list[float], list[str], list[float]]:
    lines = block.get("lines", [])
    line_texts = [span_line_text(line) for line in lines]
    text = "\n".join(t for t in line_texts if t).strip()
    font_names: list[str] = []
    font_sizes: list[float] = []
    for line in lines:
        for span in line.get("spans", []):
            if span.get("font"):
                font_names.append(str(span["font"]))
            try:
                size = float(span.get("size"))
                if math.isfinite(size) and size > 0:
                    font_sizes.append(round(size, 3))
            except (TypeError, ValueError):
                pass
    bbox = finite_bbox(block.get("bbox")) or [0.0, 0.0, 0.0, 0.0]
    return text, len(line_texts), font_sizes, font_names, bbox


def block_id(physical_page: int, parser_index: int) -> str:
    return f"p{physical_page:02d}-b{parser_index:03d}"


def geometry_order(blocks: list[dict[str, Any]], page_width: float) -> dict[str, Any]:
    """Order only when geometry supports a single- or two-column interpretation."""
    native_ids = [b["block_id"] for b in blocks]
    text_blocks = [b for b in blocks if b.get("kind") == "text" and b.get("bbox")]
    if not text_blocks or page_width <= 0:
        return {"status": "unresolved_insufficient_geometry", "ordered_block_ids": None, "evidence": []}
    narrow = [b for b in text_blocks if 0 < b["bbox"][2] - b["bbox"][0] <= 0.62 * page_width]
    left = [b for b in narrow if (b["bbox"][0] + b["bbox"][2]) / 2 <= 0.48 * page_width]
    right = [b for b in narrow if (b["bbox"][0] + b["bbox"][2]) / 2 >= 0.52 * page_width]
    gutter = None
    if left and right:
        gutter = statistics.median(b["bbox"][0] for b in right) - statistics.median(b["bbox"][2] for b in left)
    two_column = len(left) >= 2 and len(right) >= 2 and gutter is not None and gutter >= 0.035 * page_width
    if two_column:
        barriers, unknown = [], []
        for item in blocks:
            x0, _y0, x1, _y1 = item["bbox"]
            center = (x0 + x1) / 2
            width = x1 - x0
            if width >= 0.70 * page_width or (x0 < 0.45 * page_width and x1 > 0.55 * page_width):
                barriers.append(item)
            elif center <= 0.48 * page_width or center >= 0.52 * page_width:
                pass
            else:
                unknown.append(item)
        evidence = [
            f"narrow text blocks left={len(left)}, right={len(right)}",
            f"median gutter gap={round(gutter, 3)} points ({round(gutter / page_width, 4)} of page width)",
            "within each vertical band, left column precedes right column",
        ]
        if unknown:
            return {"status": "unresolved_cross_gutter_blocks", "ordered_block_ids": None, "native_block_ids": native_ids,
                    "evidence": evidence + [f"{len(unknown)} block(s) occupy the uncertain center zone"]}
        barriers.sort(key=lambda b: (b["bbox"][1], b["bbox"][0], b["parser_index"]))
        ordered: list[str] = []
        for band in range(len(barriers) + 1):
            lower = barriers[band - 1]["bbox"][3] if band else float("-inf")
            upper = barriers[band]["bbox"][1] if band < len(barriers) else float("inf")
            band_items = [b for b in blocks if b not in barriers and lower <= b["bbox"][1] < upper]
            left_band = [b for b in band_items if (b["bbox"][0] + b["bbox"][2]) / 2 <= 0.48 * page_width]
            right_band = [b for b in band_items if (b["bbox"][0] + b["bbox"][2]) / 2 >= 0.52 * page_width]
            other = [b for b in band_items if b not in left_band and b not in right_band]
            if other:
                return {"status": "unresolved_cross_gutter_blocks", "ordered_block_ids": None, "native_block_ids": native_ids,
                        "evidence": evidence + ["a non-barrier block cannot be assigned to a column"]}
            for group in (left_band, right_band):
                group.sort(key=lambda b: (b["bbox"][1], b["bbox"][0], b["parser_index"]))
                ordered.extend(b["block_id"] for b in group)
            if band < len(barriers):
                ordered.append(barriers[band]["block_id"])
        if len(ordered) != len(blocks) or len(set(ordered)) != len(blocks):
            return {"status": "unresolved_block_assignment", "ordered_block_ids": None, "native_block_ids": native_ids,
                    "evidence": evidence + ["not every parser block received exactly one geometric position"]}
        return {"status": "geometry_supported_two_column", "ordered_block_ids": ordered, "evidence": evidence}

    left_edges = [b["bbox"][0] for b in text_blocks]
    widths = [b["bbox"][2] - b["bbox"][0] for b in text_blocks]
    aligned = max(left_edges) - min(left_edges) <= 0.08 * page_width if len(left_edges) >= 2 else False
    broad_count = sum(1 for width in widths if width >= 0.50 * page_width)
    broad = broad_count >= max(1, math.ceil(0.60 * len(widths)))
    if aligned and broad:
        sorted_blocks = sorted(blocks, key=lambda b: (b["bbox"][1], b["bbox"][0], b["parser_index"]))
        return {"status": "geometry_supported_single_column", "ordered_block_ids": [b["block_id"] for b in sorted_blocks],
                "evidence": [f"left-edge spread={round(max(left_edges) - min(left_edges), 3)} points",
                             f"{broad_count}/{len(widths)} text blocks span at least half the page width"]}
    return {"status": "unresolved_layout", "ordered_block_ids": None, "native_block_ids": native_ids,
            "evidence": [f"left/right narrow block counts={len(left)}/{len(right)}",
                         f"single-column alignment test={bool(aligned)}; broad-block test={bool(broad)}"]}


_HEADING_NUMBER = re.compile(r"^(?:(?:\d+(?:\.\d+)*\.?|[IVXLCDM]+\.)\s+)[A-Z0-9][^.!?]{0,140}$")
_ABBREVIATIONS = {"e.g", "i.e", "etc", "fig", "figs", "eq", "eqs", "ref", "refs", "dr", "prof", "vs", "no", "inc", "al"}


def heading_candidate(text: str, font_sizes: list[float], median_page_font: float, font_names: list[str]) -> tuple[bool, list[str]]:
    clean = " ".join(text.split())
    evidence: list[str] = []
    if not clean or len(clean) > 150 or len(clean.split()) > 18:
        return False, evidence
    if _HEADING_NUMBER.match(clean):
        evidence.append("numbered-heading-pattern")
    if any(any(marker in name.lower() for marker in ("bold", "demi", "black")) for name in font_names):
        evidence.append("bold-font-name")
    if font_sizes and median_page_font > 0 and max(font_sizes) >= median_page_font * 1.20:
        evidence.append("font-size-above-page-median")
    if evidence and len(clean.split()) <= 14 and clean[-1:] not in ".!?;:,":
        return True, evidence
    return False, evidence


def first_sentence(text: str) -> tuple[str | None, str]:
    """Extract a conservative punctuation-delimited first-sentence candidate."""
    clean = " ".join(text.split())
    if not clean:
        return None, "empty_text"
    for match in re.finditer(r"[.!?](?:[\"'’”\)\]]*)?(?=\s|$)", clean):
        pos = match.start()
        if clean[pos] == ".":
            if pos > 0 and pos + 1 < len(clean) and clean[pos - 1].isdigit() and clean[pos + 1].isdigit():
                continue
            token_match = re.search(r"([A-Za-z]+(?:\.[A-Za-z]+)*)\.$", clean[:pos + 1])
            if token_match:
                token = token_match.group(1).lower().rstrip(".")
                if token in _ABBREVIATIONS or (len(token) == 1 and token.isalpha()):
                    continue
        candidate = clean[:match.end()].strip()
        if candidate:
            return candidate, "punctuation_boundary_candidate"
    return None, "no_unambiguous_sentence_terminator"


def locator(physical_page: int, page_label: str | None, block_ids: list[str]) -> dict[str, Any]:
    return {"physical_page": physical_page, "pdf_page_label": page_label, "printed_page_number": None,
            "printed_page_number_status": "missing_not_visually_validated", "block_ids": block_ids,
            "anchor_status": "anchored" if block_ids else "missing_parser_block_anchor"}


def detect_page_tables(page: Any, physical_page: int, page_label: str | None, blocks: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], str | None]:
    try:
        finder = page.find_tables()
        found = list(getattr(finder, "tables", []) or [])
    except Exception as exc:
        return [], f"{type(exc).__name__}: {exc}"
    records = []
    for index, table in enumerate(found, 1):
        bbox = finite_bbox(getattr(table, "bbox", None))
        anchors = []
        if bbox:
            for item in blocks:
                box = item.get("bbox")
                if box and min(bbox[2], box[2]) > max(bbox[0], box[0]) and min(bbox[3], box[3]) > max(bbox[1], box[1]):
                    anchors.append(item["block_id"])
        try:
            rows = int(table.row_count)
            if rows < 0:
                rows = None
        except (TypeError, ValueError, AttributeError):
            rows = None
        try:
            cols = int(table.col_count)
            if cols < 0:
                cols = None
        except (TypeError, ValueError, AttributeError):
            cols = None
        records.append({"candidate_id": f"table-p{physical_page:02d}-c{index:02d}", "page_segment_only": True,
                        "parser_reported_row_count": rows, "parser_reported_column_count": cols, "bbox_points": bbox,
                        "locator": locator(physical_page, page_label, anchors), "verification_status": "parser_candidate_unverified"})
    return records, None


def formula_candidates(item: dict[str, Any], physical_page: int, page_label: str | None) -> list[dict[str, Any]]:
    results = []
    label_pattern = re.compile(r"(?P<label>\(\s*\d+[a-z]?\s*\)|\[\s*\d+\s*\])\s*$", re.IGNORECASE)
    operators = re.compile(r"[=<>±×÷∑∫√∂∇≈≠≤≥∝∞]|\\(?:frac|sum|int|sqrt|partial)\b")
    prose = re.compile(r"\b(?:which|where|because|therefore|denotes|shown|calculated|equation)\b", re.IGNORECASE)
    for line in str(item.get("text", "")).splitlines():
        clean = " ".join(line.split())
        match = label_pattern.search(clean)
        if not match:
            continue
        body = clean[:match.start()].strip()
        if not body or len(body.split()) > 18 or prose.search(body) or not operators.search(body):
            continue
        results.append({"number": match.group("label"), "status": "candidate_not_verified",
                        "locator": locator(physical_page, page_label, [item["block_id"]]),
                        "evidence": "equation-like operator plus a trailing parenthesized/bracketed integer label in one parser line"})
    return results


def detect_pdf(pdf_path: Path) -> tuple[dict[str, Any], dict[str, Any]]:
    import pymupdf  # type: ignore

    raw = pdf_path.read_bytes()
    if not raw:
        raise ValueError("The supplied PDF file is empty.")
    input_sha = sha256_bytes(raw)
    document = pymupdf.open(stream=raw, filetype="pdf")
    try:
        if document.is_encrypted and not document.authenticate(""):
            raise ValueError("The supplied PDF is encrypted and does not accept an empty password.")
        pages, all_blocks, paragraphs, sections, formulas, tables, warnings = [], [], [], [], [], [], []
        for page_index in range(len(document)):
            page = document[page_index]
            physical_page = page_index + 1
            try:
                value = page.get_label() if hasattr(page, "get_label") else None
                page_label = str(value) if value not in (None, "") else None
            except Exception:
                page_label = None
            try:
                raw_blocks = page.get_text("dict", sort=False).get("blocks", [])
            except Exception as exc:
                warnings.append({"physical_page": physical_page, "status": "page_text_failed", "message": f"{type(exc).__name__}: {exc}"})
                raw_blocks = []
            page_blocks, page_font_sizes = [], []
            for parser_index, raw_block in enumerate(raw_blocks):
                bid = block_id(physical_page, parser_index)
                if raw_block.get("type") == 0:
                    text, line_count, sizes, names, bbox = extract_block_text(raw_block)
                    page_font_sizes.extend(sizes)
                    record = {"block_id": bid, "parser_index": parser_index, "kind": "text", "bbox": bbox,
                              "line_count": line_count, "text": text, "text_sha256": sha256_bytes(text.encode("utf-8")),
                              "font_sizes": sizes, "font_names": sorted(set(names))}
                else:
                    record = {"block_id": bid, "parser_index": parser_index, "kind": "non_text",
                              "parser_block_type": raw_block.get("type"), "bbox": finite_bbox(raw_block.get("bbox")),
                              "text": None, "text_status": "missing_non_text_block_not_ocr_processed"}
                page_blocks.append(record)
                all_blocks.append({"physical_page": physical_page, "pdf_page_label": page_label, **record})
            median_font = statistics.median(page_font_sizes) if page_font_sizes else 0.0
            for item in page_blocks:
                if item["kind"] != "text" or not item["text"]:
                    continue
                is_heading, evidence = heading_candidate(item["text"], item["font_sizes"], median_font, item["font_names"])
                if is_heading:
                    sections.append({"title": " ".join(item["text"].split()), "status": "candidate_not_verified",
                                     "locator": locator(physical_page, page_label, [item["block_id"]]), "evidence": evidence})
                else:
                    normalized = " ".join(item["text"].split())
                    if len(normalized) >= 40 and (item["line_count"] >= 2 or re.search(r"[.!?]", normalized)):
                        sentence, reason = first_sentence(item["text"])
                        paragraphs.append({"first_sentence": sentence, "status": "candidate_not_verified" if sentence else "missing",
                                           "missing_reason": None if sentence else reason,
                                           "paragraph_segmentation_status": "one_parser_text_block_treated_as_one_candidate; block may merge or split paragraphs",
                                           "source_text_sha256": item["text_sha256"], "locator": locator(physical_page, page_label, [item["block_id"]])})
                formulas.extend(formula_candidates(item, physical_page, page_label))
            page_tables, table_error = detect_page_tables(page, physical_page, page_label, page_blocks)
            tables.extend(page_tables)
            if table_error:
                warnings.append({"physical_page": physical_page, "status": "table_detection_failed", "message": table_error})
            page_rect = page.rect
            order = geometry_order(page_blocks, float(page_rect.width))
            pages.append({"physical_page": physical_page, "pdf_page_label": page_label, "printed_page_number": None,
                          "printed_page_number_status": "missing_not_visually_validated", "page_width_points": round(float(page_rect.width), 3),
                          "page_height_points": round(float(page_rect.height), 3),
                          "parser_block_ids_in_native_order": [b["block_id"] for b in page_blocks], "reading_order": order,
                          "page_has_extracted_text": any(b["kind"] == "text" and b["text"] for b in page_blocks)})

        possible_continuations = []
        for first in tables:
            p1 = first["locator"]["physical_page"]
            for second in tables:
                p2 = second["locator"]["physical_page"]
                if p2 != p1 + 1:
                    continue
                cols_a, cols_b = first["parser_reported_column_count"], second["parser_reported_column_count"]
                box_a, box_b = first["bbox_points"], second["bbox_points"]
                if cols_a is None or cols_a != cols_b or not box_a or not box_b:
                    continue
                width = max(float(pages[p1 - 1]["page_width_points"]), 1.0)
                if abs(box_a[0] - box_b[0]) <= 0.06 * width and abs(box_a[2] - box_b[2]) <= 0.06 * width:
                    possible_continuations.append({"candidate_ids": [first["candidate_id"], second["candidate_id"]],
                                                   "status": "possible_adjacent_page_continuation_unresolved",
                                                   "evidence": "adjacent physical pages and similar parser-reported column count/horizontal bounds; not proof of same table"})
        parse_status = "ok" if any(page["page_has_extracted_text"] for page in pages) and not warnings else "partial"
        if not any(page["page_has_extracted_text"] for page in pages):
            parse_status = "failed"
        result = {
            "schema_version": "local-reproduction-result/1.0", "challenge_id": CHALLENGE_ID, "pipeline_version": PIPELINE_VERSION,
            "parse_status": parse_status, "case_status": "partial", "score": None,
            "input": {"file_name": pdf_path.name, "size_bytes": len(raw), "sha256": input_sha, "page_count": len(pages)},
            "parser": parser_runtime(),
            "page_number_policy": {"physical_page": "1-based PDF page index; used in stable block IDs",
                                   "pdf_page_label": "PDF page-label metadata only, not visually verified printed folio",
                                   "printed_page_number": "null unless manually/visually verified; no OCR or visual rendering was performed"},
            "requested_extractions": {
                "section_titles": {"expected_count_from_benchmark_text": 6, "status": "missing" if not sections else "candidate_not_verified",
                                    "detected_candidates": sections, "count_assessment": "unverified_candidate_count" if sections else "missing"},
                "paragraph_first_sentences": {"status": "candidate_not_verified" if paragraphs else "missing",
                                               "paragraph_segmentation_policy": "one sufficiently long parser text block is a paragraph candidate; not a guaranteed paragraph boundary",
                                               "items": paragraphs},
                "table_dimensions": {"expected_cross_page_table_count_from_benchmark_text": 1, "status": "unresolved_cross_page_aggregation",
                                     "row_count": {"value": None, "status": "missing", "reason": "Page-local parser counts cannot be summed safely across an unverified multi-page table."},
                                     "column_count": {"value": None, "status": "missing", "reason": "A page-local grid candidate does not establish the complete cross-page table structure."},
                                     "page_segment_candidates": tables, "possible_continuations": possible_continuations,
                                     "table_detection_errors": [w for w in warnings if w["status"] == "table_detection_failed"]},
                "formula_numbers": {"expected_formula_count_from_benchmark_text": 2, "status": "missing" if not formulas else "candidate_not_verified",
                                    "items": formulas,
                                    "policy": "Only a trailing printed integer label in the same parser line as an equation-like operator is reported as a candidate; no labels are synthesized."}},
            "physical_pages": pages, "parser_blocks": all_blocks, "parser_warnings": warnings,
            "coverage_limits": ["No OCR, visual rendering, external service, or extracted answer layer was used.",
                                "A parser block ID is stable only for the same PDF bytes, PyMuPDF version, and raw parser block sequence.",
                                "Detected headings, paragraphs, formula labels, and page-local table grids are candidates until human source review.",
                                "Cross-page table row/column totals remain missing unless a human independently establishes table boundaries and continuation.",
                                "PDF page labels are not asserted to be visually printed page numbers."],
            "native_trace": {"status": "not_generated", "reason": "A local PDF parser cannot truthfully synthesize an official native session trace."},
            "verification": {"input_pdf_hash_recorded": True,
                             "physical_page_block_ids_unique": len({b["block_id"] for b in all_blocks}) == len(all_blocks),
                             "reading_order_supported_only_when_geometry_passes": True,
                             "cross_page_table_counts_not_inferred": True, "no_score_or_official_trace_claimed": True}}
        runtime = {"python_version": sys.version.split()[0], "platform": platform.platform(), "parser": parser_runtime(),
                   "script_sha256": sha256_file(Path(__file__).resolve()), "input_sha256": input_sha, "input_size_bytes": len(raw)}
        return result, runtime
    finally:
        document.close()


def manifest_base() -> dict[str, Any]:
    return {"manifest_kind": "local_reproduction_manifest", "schema_version": "local-manifest/1.0", "challenge_id": CHALLENGE_ID,
            "platform_arm_schema_status": "not_found_in_local_repository_docs_or_tooling",
            "platform_native_compatibility": "unverified; this manifest is a transparent local inventory, not a claimed platform-validated ARM manifest",
            "requested_artifacts_from_metadata": ["arm_manifest.json", "README.md", "src/reproduce.py", "execution/run.log",
                                                   "execution/results/", "characterization.json", "trace/trace.jsonl"],
            "self_hash_policy": "excluded_by_design", "runtime_status": "blocked_authoring_time_no_case_pdf_or_runtime_manifest",
            "runtime_input": None, "runtime_versions": None, "generated_outputs": [],
            "trace_status": "not_generated_no_genuine_native_trace_available"}


def write_runtime_outputs(result: dict[str, Any], runtime: dict[str, Any]) -> None:
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    write_json(RESULT_PATH, result)
    characterization = {"schema_version": "local-characterization/1.0", "challenge_id": CHALLENGE_ID,
                         "status": "runtime_partial", "score": None, "runtime_input_inventory": result["input"],
                         "runtime_versions": runtime, "parse_status": result["parse_status"], "case_status": result["case_status"],
                         "extraction_status": {key: value["status"] for key, value in result["requested_extractions"].items()},
                         "trace": {"status": "not_generated", "reason": "Native trace must come from the actual agent/harness session, not this parser."},
                         "limitations": result["coverage_limits"]}
    write_json(CHARACTERIZATION_PATH, characterization)
    RUN_LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    started = datetime.now(timezone.utc).isoformat(timespec="seconds")
    RUN_LOG_PATH.write_text("\n".join(["LOCAL PDF REPRODUCTION RUN (not an official Playground/ARM execution log)",
                                      f"started_utc={started}", f"input_name={result['input']['file_name']}",
                                      f"input_sha256={result['input']['sha256']}", f"input_bytes={result['input']['size_bytes']}",
                                      f"parser={runtime['parser']['name']} {runtime['parser']['version']}",
                                      f"physical_pages={result['input']['page_count']}", f"parse_status={result['parse_status']}",
                                      f"case_status={result['case_status']}", f"result={RESULT_PATH.relative_to(ROOT).as_posix()}",
                                      "native_trace=not_generated", "score=not_evaluated", ""]), encoding="utf-8")
    generated = [{"path": path.relative_to(ROOT).as_posix(), "size_bytes": path.stat().st_size, "sha256": sha256_file(path)}
                 for path in (RESULT_PATH, CHARACTERIZATION_PATH, RUN_LOG_PATH)]
    manifest = manifest_base()
    manifest.update({"runtime_status": "runtime_partial", "runtime_input": result["input"],
                     "runtime_versions": runtime, "generated_outputs": generated})
    write_json(MANIFEST_PATH, manifest)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Extract conservative, source-anchored candidates from a supplied research PDF.")
    parser.add_argument("--pdf", required=True, help="Path to the actual PDF supplied for this reproduction run")
    args = parser.parse_args(argv)
    pdf_path = Path(args.pdf).expanduser().resolve()
    if not pdf_path.is_file():
        parser.error(f"PDF not found: {pdf_path}")
    try:
        result, runtime = detect_pdf(pdf_path)
        write_runtime_outputs(result, runtime)
    except Exception as exc:
        print(f"Runtime failed without producing paper extraction claims: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    print(json.dumps({"parse_status": result["parse_status"], "case_status": result["case_status"],
                      "input_sha256": result["input"]["sha256"], "result_path": RESULT_PATH.as_posix(),
                      "score": None, "native_trace": "not_generated"}, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
