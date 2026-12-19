#!/usr/bin/env python3
"""Conservative local extraction candidates from an actually supplied PDF.

This runner uses only an already-installed PyMuPDF import. It does not install
packages, call a network service, infer symbol meanings, score the benchmark,
or create a native harness trace.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import platform
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

CHALLENGE_ID = "buct-20261126-03"
PIPELINE_VERSION = "1.0.0"
TASK_EXPECTED_DISPLAY_EQUATION_COUNT = 12  # Task-description target only; never used to synthesize candidates.
ROOT = Path(__file__).resolve().parents[1]
RESULTS_DIR = ROOT / "execution" / "results"
RESULT_PATH = RESULTS_DIR / "reproduction.json"
CHARACTERIZATION_PATH = ROOT / "characterization.json"
RUN_LOG_PATH = ROOT / "execution" / "run.log"
MANIFEST_PATH = ROOT / "arm_manifest.json"

# These patterns are deliberately high-precision heuristics, not a math parser.
MATH_OPERATOR_RE = re.compile(r"(?:=|≈|≠|≤|≥|∝|±|×|÷|·|⋅|∗|∑|∏|∫|√|∂|∇|→|←|↔|⇒|⇔|∈|∉|⊂|⊆|∩|∪|\+|−|\-|\*|/|\^|\\(?:frac|sum|prod|int|sqrt|partial|cdot|times|leq|geq|neq|infty)\b)")
RELATION_RE = re.compile(r"(?:=|≈|≠|≤|≥|∝|∈|∉|⊂|⊆|→|←|↔|⇒|⇔|\\(?:leq|geq|neq)\b)")
LABEL_RE = re.compile(r"(?P<label>\(\s*\d+[a-z]?\s*\)|\[\s*\d+\s*\])\.?$", re.IGNORECASE)
STANDALONE_LABEL_RE = re.compile(r"^\s*(?P<label>\(\s*\d+[a-z]?\s*\)|\[\s*\d+\s*\])\.?\s*$", re.IGNORECASE)
PROSE_WORDS = {
    "and", "are", "as", "at", "be", "because", "by", "can", "denote", "denotes",
    "defined", "equation", "for", "from", "given", "hence", "if", "in", "is", "it",
    "let", "may", "note", "of", "on", "or", "obtained", "our", "shown", "that",
    "the", "then", "therefore", "these", "this", "to", "we", "where", "which", "with",
}
FUNCTION_WORDS = {
    "arg", "cos", "det", "diag", "div", "exp", "grad", "inf", "lim", "ln", "log",
    "max", "min", "rank", "sin", "sign", "sup", "tan", "tr", "curl",
}
LATEX_OPERATORS = {"frac", "sum", "prod", "int", "sqrt", "partial", "cdot", "times", "leq", "geq", "neq", "infty"}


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
        raise RuntimeError("PyMuPDF (import name: pymupdf) is unavailable; no install or network fallback was attempted.") from exc
    return {
        "name": "PyMuPDF",
        "import_name": "pymupdf",
        "version": str(getattr(pymupdf, "__version__", "unknown")),
        "module_version": str(getattr(pymupdf, "VersionBind", "unknown")),
        "capabilities_used": ["PDF page metadata", "dict text blocks", "line/span text and geometry"],
        "ocr_used": False,
        "table_or_math_recognition_used": False,
    }


def finite_bbox(value: Any) -> list[float] | None:
    try:
        values = [float(item) for item in value[:4]]
    except (TypeError, ValueError, IndexError):
        return None
    if len(values) != 4 or not all(math.isfinite(item) for item in values):
        return None
    return [round(item, 3) for item in values]


def block_id(physical_page: int, parser_index: int) -> str:
    return f"p{physical_page:02d}-b{parser_index:03d}"


def line_id(physical_page: int, parser_index: int, line_index: int) -> str:
    return f"{block_id(physical_page, parser_index)}-l{line_index:03d}"


def _span_text_with_geometry(spans: list[dict[str, Any]]) -> str:
    parts: list[str] = []
    previous: dict[str, Any] | None = None
    for span in spans:
        text = str(span.get("text", ""))
        if not text:
            continue
        if previous is not None and parts:
            previous_box = finite_bbox(previous.get("bbox"))
            current_box = finite_bbox(span.get("bbox"))
            try:
                size = max(float(previous.get("size", 0) or 0), float(span.get("size", 0) or 0), 1.0)
            except (TypeError, ValueError):
                size = 1.0
            if previous_box and current_box:
                gap = current_box[0] - previous_box[2]
                prev_text = str(previous.get("text", ""))
                if gap > size * 0.18 and prev_text[-1:].isalnum() and text[:1].isalnum():
                    parts.append(" ")
        parts.append(text)
        previous = span
    return "".join(parts).strip()


def extract_text_block(raw_block: dict[str, Any], physical_page: int, parser_index: int) -> dict[str, Any]:
    raw_lines = raw_block.get("lines", [])
    lines: list[dict[str, Any]] = []
    all_sizes: list[float] = []
    all_fonts: list[str] = []
    for line_index, raw_line in enumerate(raw_lines):
        spans = raw_line.get("spans", [])
        text = _span_text_with_geometry(spans)
        sizes, fonts = [], []
        for span in spans:
            if span.get("font"):
                fonts.append(str(span["font"]))
            try:
                size = float(span.get("size"))
                if math.isfinite(size) and size > 0:
                    sizes.append(round(size, 3))
            except (TypeError, ValueError):
                pass
        all_sizes.extend(sizes)
        all_fonts.extend(fonts)
        lines.append({
            "line_id": line_id(physical_page, parser_index, line_index),
            "line_index": line_index,
            "text": text,
            "bbox_points": finite_bbox(raw_line.get("bbox")),
            "font_sizes_points": sizes,
            "font_names": sorted(set(fonts)),
            "text_sha256": sha256_bytes(text.encode("utf-8")),
        })
    block_text = "\n".join(line["text"] for line in lines if line["text"]).strip()
    return {
        "block_id": block_id(physical_page, parser_index),
        "parser_index": parser_index,
        "kind": "text",
        "bbox_points": finite_bbox(raw_block.get("bbox")),
        "text": block_text,
        "text_sha256": sha256_bytes(block_text.encode("utf-8")),
        "lines": lines,
    }


def _alpha_tokens(text: str) -> list[str]:
    return re.findall(r"\\[A-Za-z]+|[A-Za-z]+|[\u0370-\u03ff\u1f00-\u1fff]", text)


def formula_line_candidate(text: str) -> tuple[bool, list[str]]:
    """Return an equation-like parser-line candidate; not a display-equation decision."""
    clean = " ".join(text.split())
    if not clean or len(clean) > 1200:
        return False, ["empty_or_overlong_line"]
    if STANDALONE_LABEL_RE.fullmatch(clean):
        return False, ["standalone_label_not_formula"]
    tokens = _alpha_tokens(clean)
    lowered = {token.lstrip("\\").lower() for token in tokens}
    if lowered & PROSE_WORDS:
        return False, ["prose_word_heuristic"]
    has_operator = bool(MATH_OPERATOR_RE.search(clean))
    has_relation = bool(RELATION_RE.search(clean))
    if not has_operator:
        return False, ["no_supported_math_operator"]
    if not tokens:
        return False, ["no_textual_symbol_token"]
    if has_relation:
        return True, ["relation_operator_and_textual_symbol"]
    non_operator_tokens = [token for token in tokens if token.lstrip("\\").lower() not in LATEX_OPERATORS]
    if len(non_operator_tokens) >= 2:
        return True, ["arithmetic_operator_and_multiple_textual_symbols"]
    return False, ["operator_without_enough_symbol_evidence"]


def _bbox_union(boxes: list[list[float]]) -> list[float] | None:
    if not boxes:
        return None
    return [round(min(box[0] for box in boxes), 3), round(min(box[1] for box in boxes), 3),
            round(max(box[2] for box in boxes), 3), round(max(box[3] for box in boxes), 3)]


def _strip_inline_label(text: str) -> tuple[str, str | None]:
    match = LABEL_RE.search(text.strip())
    if not match:
        return text.strip(), None
    return text.strip()[:match.start()].rstrip(), match.group("label").strip()


def _symbol_matches(formula_text: str) -> list[tuple[str, int]]:
    """Lexical symbol candidates from parser text only; no semantic interpretation."""
    token_re = re.compile(r"\\[A-Za-z]+|[A-Za-z]+(?:[_^][A-Za-z0-9]+)?|[\u0370-\u03ff\u1f00-\u1fff]")
    found = []
    for match in token_re.finditer(formula_text):
        token = match.group(0)
        normalized = token.lstrip("\\").lower()
        if normalized in FUNCTION_WORDS or normalized in LATEX_OPERATORS:
            continue
        found.append((token, match.start()))
    return found


def _make_line_formula_candidates(page_lines: list[dict[str, Any]], physical_page: int, page_label: str | None) -> list[dict[str, Any]]:
    candidates: list[dict[str, Any]] = []
    for line in page_lines:
        accepted, evidence = formula_line_candidate(line["text"])
        if not accepted:
            continue
        formula_text, inline_label = _strip_inline_label(line["text"])
        if not formula_text:
            continue
        candidates.append({
            "candidate_id": None,
            "candidate_kind": "equation_like_parser_line",
            "formula_text": formula_text,
            "source_text": line["text"],
            "equation_number": inline_label,
            "equation_number_status": "parser_text_candidate" if inline_label else "missing_not_observed_on_candidate_line",
            "page": {"physical_page": physical_page, "pdf_page_label": page_label,
                     "printed_page_number": None, "printed_page_number_status": "not_visually_verified"},
            "position": {"block_id": line["block_id"], "line_id": line["line_id"],
                         "parser_block_index": line["parser_index"], "line_index": line["line_index"],
                         "bbox_points": line["bbox_points"],
                         "position_order_basis": "physical page then native parser block and line sequence; not verified semantic reading order"},
            "source_text_sha256": sha256_bytes(line["text"].encode("utf-8")),
            "evidence": evidence,
            "formula_structure_status": "linear_parser_text_only; superscripts_subscripts_fractions_and_alignment_not_reconstructed",
            "display_status": "unverified_line_candidate_not_proven_display_equation",
            "verification_status": "candidate_not_human_verified",
        })
    return candidates


def _attach_separate_number_labels(candidates: list[dict[str, Any]], label_lines: list[dict[str, Any]], physical_page: int) -> None:
    """Attach only a distinct label on the same page with direct right-side geometry support."""
    for label_line in label_lines:
        label_match = STANDALONE_LABEL_RE.fullmatch(label_line["text"])
        label_box = label_line.get("bbox_points")
        if not label_match or not label_box:
            continue
        possible = []
        label_center_y = (label_box[1] + label_box[3]) / 2
        for candidate in candidates:
            if candidate["page"]["physical_page"] != physical_page or candidate["equation_number"] is not None:
                continue
            formula_box = candidate["position"].get("bbox_points")
            if not formula_box:
                continue
            formula_center_y = (formula_box[1] + formula_box[3]) / 2
            tolerance = max((formula_box[3] - formula_box[1]) * 0.75, (label_box[3] - label_box[1]) * 1.5, 2.0)
            if abs(label_center_y - formula_center_y) <= tolerance and label_box[0] >= formula_box[0] + 0.40 * (formula_box[2] - formula_box[0]):
                possible.append((abs(label_center_y - formula_center_y), candidate))
        if len(possible) == 1:
            _, candidate = possible[0]
            candidate["equation_number"] = label_match.group("label").strip()
            candidate["equation_number_status"] = "same_page_right_aligned_parser_line_candidate"
            candidate["number_position"] = {"block_id": label_line["block_id"], "line_id": label_line["line_id"],
                                             "parser_block_index": label_line["parser_index"], "line_index": label_line["line_index"],
                                             "bbox_points": label_box}
        elif len(possible) > 1:
            for _, candidate in possible:
                candidate["equation_number_status"] = "ambiguous_nearby_label_not_assigned"


def _occurrence_position(candidate: dict[str, Any], text_offset: int) -> dict[str, Any]:
    pos = candidate["position"]
    return {"physical_page": candidate["page"]["physical_page"],
            "pdf_page_label": candidate["page"]["pdf_page_label"],
            "block_id": pos["block_id"], "line_id": pos["line_id"],
            "parser_block_index": pos["parser_block_index"], "line_index": pos["line_index"],
            "text_offset_in_formula_candidate": text_offset,
            "bbox_points": pos["bbox_points"],
            "order_basis": "native parser block/line sequence; natural reading order is not guaranteed"}


def build_symbol_table(candidates: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """List direct lexical tokens; every meaning remains explicitly unknown."""
    grouped: dict[str, list[dict[str, Any]]] = {}
    for candidate in candidates:
        for token, offset in _symbol_matches(candidate["formula_text"]):
            grouped.setdefault(token, []).append({
                "candidate_id": candidate["candidate_id"],
                "position": _occurrence_position(candidate, offset),
            })
    def order_key(occurrence: dict[str, Any]) -> tuple[int, int, int, int]:
        pos = occurrence["position"]
        return (pos["physical_page"], pos["parser_block_index"], pos["line_index"], pos["text_offset_in_formula_candidate"])
    rows = []
    for symbol, occurrences in grouped.items():
        occurrences.sort(key=order_key)
        rows.append({"symbol": symbol,
                     "meaning": None,
                     "meaning_status": "unknown_not_inferred_from_formula_or_task_description",
                     "first_occurrence_position": occurrences[0]["position"],
                     "occurrences": occurrences})
    rows.sort(key=lambda row: order_key({"position": row["first_occurrence_position"]}))
    return rows


def extract_pdf(pdf_path: Path) -> tuple[dict[str, Any], dict[str, Any]]:
    import pymupdf  # type: ignore

    raw = pdf_path.read_bytes()
    if not raw:
        raise ValueError("Supplied PDF is empty.")
    input_hash = sha256_bytes(raw)
    document = pymupdf.open(stream=raw, filetype="pdf")
    try:
        if getattr(document, "is_encrypted", False) and not document.authenticate(""):
            raise ValueError("PDF is encrypted and does not accept an empty password.")
        page_records, blocks, line_records, formula_candidates, warnings = [], [], [], [], []
        for page_index in range(len(document)):
            page = document[page_index]
            physical_page = page_index + 1
            try:
                label_value = page.get_label() if hasattr(page, "get_label") else None
                page_label = str(label_value) if label_value not in (None, "") else None
            except Exception:
                page_label = None
            try:
                raw_blocks = page.get_text("dict", sort=False).get("blocks", [])
            except Exception as exc:
                warnings.append({"physical_page": physical_page, "status": "page_text_failed", "error": f"{type(exc).__name__}: {exc}"})
                raw_blocks = []
            page_lines: list[dict[str, Any]] = []
            page_block_records = []
            for parser_index, raw_block in enumerate(raw_blocks):
                if raw_block.get("type") == 0:
                    record = extract_text_block(raw_block, physical_page, parser_index)
                    for line in record["lines"]:
                        page_lines.append({"block_id": record["block_id"], "parser_index": parser_index, **line})
                    page_block_records.append(record)
                else:
                    record = {"block_id": block_id(physical_page, parser_index), "parser_index": parser_index,
                              "kind": "non_text", "parser_block_type": raw_block.get("type"),
                              "bbox_points": finite_bbox(raw_block.get("bbox")), "text": None,
                              "text_status": "not_text_extracted; no OCR attempted"}
                    page_block_records.append(record)
                blocks.append({"physical_page": physical_page, "pdf_page_label": page_label, **record})
            for line in page_lines:
                line_records.append({"physical_page": physical_page, "pdf_page_label": page_label, **line})
            page_candidates = _make_line_formula_candidates(page_lines, physical_page, page_label)
            labels = [line for line in page_lines if STANDALONE_LABEL_RE.fullmatch(line["text"])]
            _attach_separate_number_labels(page_candidates, labels, physical_page)
            for candidate in page_candidates:
                candidate["candidate_id"] = f"eq-p{physical_page:02d}-c{len(formula_candidates) + 1:03d}"
                formula_candidates.append(candidate)
            try:
                rect = page.rect
                width, height = round(float(rect.width), 3), round(float(rect.height), 3)
            except Exception:
                width = height = None
            page_records.append({
                "physical_page": physical_page,
                "pdf_page_label": page_label,
                "printed_page_number": None,
                "printed_page_number_status": "not_visually_verified",
                "page_width_points": width,
                "page_height_points": height,
                "parser_block_ids_native_order": [record["block_id"] for record in page_block_records],
                "text_line_ids_native_order": [line["line_id"] for line in page_lines],
                "has_extractable_text": any(line["text"] for line in page_lines),
                "non_text_block_count_not_ocr_processed": sum(record["kind"] == "non_text" for record in page_block_records),
            })
        for index, candidate in enumerate(formula_candidates, start=1):
            candidate["candidate_id"] = f"eq-p{candidate['page']['physical_page']:02d}-c{index:03d}"
        symbol_table = build_symbol_table(formula_candidates)
        any_text = any(page["has_extractable_text"] for page in page_records)
        parse_status = "ok" if any_text and not warnings else ("partial" if any_text or warnings else "failed")
        formula_status = "candidate_not_verified" if formula_candidates else "missing"
        symbol_status = "candidate_not_verified" if symbol_table else "missing_no_direct_symbol_tokens_from_formula_candidates"
        result = {
            "schema_version": "local-reproduction-result/1.0",
            "challenge_id": CHALLENGE_ID,
            "pipeline_version": PIPELINE_VERSION,
            "scope": "local parser candidates only; not official benchmark completion",
            "parse_status": parse_status,
            "case_status": "partial",
            "score": None,
            "input": {"file_name": pdf_path.name, "size_bytes": len(raw), "sha256": input_hash, "physical_page_count": len(page_records)},
            "runtime": {"python_version": sys.version.split()[0], "platform": platform.platform(),
                        "parser": parser_runtime(), "script_sha256": sha256_file(Path(__file__).resolve()),
                        "network_used": False, "package_install_attempted": False},
            "page_number_policy": {"physical_page": "1-based PDF page index", "pdf_page_label": "PDF metadata only; not visually verified as printed folio",
                                   "printed_page_number": "null unless a human separately verifies the visible page"},
            "task_target": {"display_equation_count": TASK_EXPECTED_DISPLAY_EQUATION_COUNT,
                            "source": "task description only; not an extracted result or gold answer",
                            "use": "context for human coverage review only; never used to create candidates"},
            "formula_extraction": {"status": formula_status,
                                   "candidate_count": len(formula_candidates),
                                   "count_comparison": "not_comparable_to_display_equation_target_until_human_review_of_line_segmentation_and_display_status",
                                   "candidate_segmentation": "one equation-like parser line per candidate; line breaks are not automatically joined into equations",
                                   "items": formula_candidates,
                                   "missing_reason": None if formula_candidates else "No equation-like lines directly supported by extracted parser text; this does not establish that the PDF contains no formulas."},
            "symbol_table": {"status": symbol_status,
                             "meaning_policy": "Every meaning is left unknown; no definitions are inferred from the task description, surrounding prose, or general domain knowledge.",
                             "position_policy": "first position is earliest occurrence in physical page then native parser block/line sequence; this sequence may not match natural reading order, especially in multi-column layouts.",
                             "items": symbol_table,
                             "missing_reason": None if symbol_table else "No lexical symbol tokens were recovered from formula candidates."},
            "physical_pages": page_records,
            "parser_blocks": blocks,
            "parser_lines": line_records,
            "parser_warnings": warnings,
            "coverage_limits": [
                "Only PyMuPDF text/geometry and PDF metadata were used; no network, package installation, OCR, image recognition, or external service was used.",
                "Equation-like parser lines are candidates, not verified display equations; inline math can be missed and prose can still create a false candidate.",
                "A parser line is not necessarily a complete formula; multi-line equations are not reconstructed and one equation may create several candidates.",
                "PyMuPDF text extraction may omit or flatten equation layout, superscripts, subscripts, fractions, matrices, accents, or glyphs; no mathematical structure is reconstructed.",
                "Only directly extracted equation-number text on a candidate line or a uniquely geometry-aligned right-side label is reported; other numbers remain missing.",
                "Image-only or non-text PDF blocks are recorded but not OCR processed; missing text is not treated as evidence of absent equations.",
                "Symbol rows are lexical candidates from extracted formula text; all meanings remain explicitly unknown and do not establish complete symbol coverage.",
                "Block and line identifiers depend on the exact PDF bytes, PyMuPDF version, and native parser block sequence.",
                "PDF page labels are kept separate from printed page numbers, which are not visually verified.",
            ],
            "native_trace": {"status": "not_generated", "reason": "This standalone parser cannot produce a genuine native agent/harness trace."},
            "verification": {"input_hash_recorded": True, "source_block_and_line_provenance_recorded": True,
                             "no_symbol_meanings_inferred": all(row["meaning"] is None for row in symbol_table),
                             "no_score_claimed": True, "no_native_trace_claimed": True},
        }
        runtime = {"python_version": sys.version.split()[0], "platform": platform.platform(),
                   "parser": parser_runtime(), "input_sha256": input_hash, "input_size_bytes": len(raw),
                   "script_sha256": sha256_file(Path(__file__).resolve())}
        return result, runtime
    finally:
        document.close()


def manifest_base() -> dict[str, Any]:
    return {
        "manifest_kind": "local_reproduction_manifest",
        "schema_version": "local-manifest/1.0",
        "challenge_id": CHALLENGE_ID,
        "platform_arm_schema_status": "not_found_in_inspected_local_repository_docs_or_tooling",
        "platform_native_compatibility": "unverified; transparent local inventory only, not a platform-validated ARM manifest",
        "requested_artifacts_from_metadata": ["arm_manifest.json", "README.md", "src/reproduce.py", "execution/run.log",
                                               "execution/results/", "characterization.json", "trace/trace.jsonl"],
        "authoring_time_status": "blocked_no_case_pdf_or_runtime_manifest_or_ARM_schema",
        "runtime_status": "not_run_authoring_time",
        "runtime_input": None,
        "runtime_versions": None,
        "generated_outputs": [],
        "self_hash_policy": "excluded_by_design",
        "trace_status": "missing_no_genuine_native_trace_available; runner_never_writes_trace/trace.jsonl",
    }


def write_runtime_outputs(result: dict[str, Any], runtime: dict[str, Any]) -> None:
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    write_json(RESULT_PATH, result)
    extraction = {"formula_extraction": result["formula_extraction"]["status"],
                  "symbol_table": result["symbol_table"]["status"]}
    characterization = {
        "schema_version": "local-characterization/1.0",
        "challenge_id": CHALLENGE_ID,
        "status": "runtime_partial",
        "score": None,
        "runtime_extraction_status": result["parse_status"],
        "runtime_input_inventory": result["input"],
        "runtime_versions": runtime,
        "extraction_status": extraction,
        "trace": {"status": "missing_not_generated", "reason": "A genuine native trace must come from the actual agent/harness session."},
        "limitations": result["coverage_limits"],
    }
    write_json(CHARACTERIZATION_PATH, characterization)
    started = datetime.now(timezone.utc).isoformat(timespec="seconds")
    log_lines = [
        "LOCAL PDF CANDIDATE EXTRACTION (not an official Playground/ARM execution log)",
        f"started_utc={started}",
        f"input_name={result['input']['file_name']}",
        f"input_sha256={result['input']['sha256']}",
        f"input_bytes={result['input']['size_bytes']}",
        f"physical_pages={result['input']['physical_page_count']}",
        f"parser={runtime['parser']['name']} {runtime['parser']['version']}",
        f"parse_status={result['parse_status']}",
        f"equation_like_line_candidates={result['formula_extraction']['candidate_count']}",
        f"formula_candidate_status={result['formula_extraction']['status']}",
        f"symbol_table_status={result['symbol_table']['status']}",
        f"result={RESULT_PATH.relative_to(ROOT).as_posix()}",
        "case_status=partial; no paper facts human-verified by this runner",
        "native_trace=not_generated",
        "score=not_evaluated",
        "",
    ]
    RUN_LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    RUN_LOG_PATH.write_text("\n".join(log_lines), encoding="utf-8")
    generated = []
    for output_path in (RESULT_PATH, CHARACTERIZATION_PATH, RUN_LOG_PATH):
        generated.append({"path": output_path.relative_to(ROOT).as_posix(), "size_bytes": output_path.stat().st_size,
                          "sha256": sha256_file(output_path)})
    manifest = manifest_base()
    manifest.update({"runtime_status": "runtime_partial", "runtime_input": result["input"],
                     "runtime_versions": runtime, "generated_outputs": generated})
    write_json(MANIFEST_PATH, manifest)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Extract source-anchored equation and symbol candidates from a supplied PDF.")
    parser.add_argument("--pdf", required=True, help="Path to the actual paper PDF supplied for this local run")
    args = parser.parse_args(argv)
    pdf_path = Path(args.pdf).expanduser().resolve()
    if not pdf_path.is_file():
        parser.error(f"PDF not found: {pdf_path}")
    try:
        result, runtime = extract_pdf(pdf_path)
        write_runtime_outputs(result, runtime)
    except Exception as exc:
        print(f"Local run failed without writing paper extraction claims: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    print(json.dumps({"parse_status": result["parse_status"], "case_status": result["case_status"],
                      "input_sha256": result["input"]["sha256"], "result_path": RESULT_PATH.as_posix(),
                      "formula_line_candidates": result["formula_extraction"]["candidate_count"],
                      "score": None, "native_trace": "not_generated"}, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
