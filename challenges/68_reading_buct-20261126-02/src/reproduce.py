#!/usr/bin/env python3
"""Bounded, provenance-first reproduction runner for a supplied scanned PDF.

The runner does not infer semantic paper sections or bibliography entries from OCR.
Such coverage requires an externally supplied human review.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import math
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path, PureWindowsPath
from typing import Any, BinaryIO

PACKAGE_ROOT = Path(os.path.abspath(__file__)).parent.parent
RESULTS_ROOT = PACKAGE_ROOT / "execution" / "results"
TRACE_PATH = PACKAGE_ROOT / "trace" / "trace.jsonl"
RUN_LOG_PATH = PACKAGE_ROOT / "execution" / "run.log"
MAX_PDF_BYTES = 100 * 1024 * 1024
MAX_PAGE_COUNT = 500
MAX_TOOL_OUTPUT_BYTES = 2 * 1024 * 1024
MAX_STDERR_BYTES = 256 * 1024
MAX_PAGE_IMAGE_BYTES = 25 * 1024 * 1024
MAX_RUN_OUTPUT_BYTES = 256 * 1024 * 1024
MAX_VERSION_OUTPUT_BYTES = 16 * 1024
MAX_MANIFEST_BYTES = 10 * 1024 * 1024
MAX_WALL_CLOCK_SECONDS = 900.0
ALLOWED_TOOLS = {
    "pdfinfo": {"aliases": ("pdfinfo",), "version_args": ("-v",)},
    "pdftotext": {"aliases": ("pdftotext",), "version_args": ("-v",)},
    "pdftoppm": {"aliases": ("pdftoppm",), "version_args": ("-v",)},
    "tesseract": {"aliases": ("tesseract",), "version_args": ("--version",)},
    "unpaper": {"aliases": ("unpaper",), "version_args": ("--version",)},
    "mutool": {"aliases": ("mutool",), "version_args": ("-v",)},
}
TARGETS = {
    "title": {"requested_count": 1},
    "abstract": {"requested_count": 1},
    "section_body": {"requested_count": 5},
    "reference_entry": {"requested_count": None},
}


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def write_json(path: Path, value: Any) -> None:
    target = _safe_package_output_path(path)
    temp = _safe_package_output_path(target.with_name(target.name + ".tmp"))
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temp.replace(target)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def resolve_tools(case: dict[str, Any] | None) -> dict[str, dict[str, Any]]:
    """Resolve only fixed allowlisted executable names from PATH; case data cannot supply a path."""
    declared = (case or {}).get("tools")
    if declared is not None:
        if not isinstance(declared, list) or any(not isinstance(name, str) for name in declared):
            raise ValueError("case manifest 'tools' must be a list of allowlisted tool names, never executable paths")
        unknown = sorted(set(declared) - set(ALLOWED_TOOLS))
        if unknown:
            raise ValueError("unsupported declared tool name(s): " + ", ".join(unknown))
        allowed = set(declared)
    else:
        allowed = set(ALLOWED_TOOLS)
    result: dict[str, dict[str, Any]] = {}
    for name, spec in ALLOWED_TOOLS.items():
        executable = None
        if name in allowed:
            executable = next((found for alias in spec["aliases"] if (found := shutil.which(alias))), None)
        result[name] = {
            "executable": executable,
            "source": "PATH" if executable else None,
            "version": None,
            "version_error": None,
        }
    return result


def _is_reparse_point(path: Path) -> bool:
    try:
        info = path.lstat()
    except FileNotFoundError:
        return False
    attributes = getattr(info, "st_file_attributes", 0)
    return stat.S_ISLNK(info.st_mode) or bool(attributes & 0x400)  # FILE_ATTRIBUTE_REPARSE_POINT


def _assert_no_reparse_components(path: Path) -> None:
    """Reject symlinks/junctions/reparse points in every existing absolute component."""
    absolute = Path(os.path.abspath(str(path)))
    current = Path(absolute.anchor)
    for part in absolute.parts[1:]:
        current = current / part
        if _is_reparse_point(current):
            raise ValueError(f"symlink/reparse component is not permitted: {current}")


def _input_case_path(manifest_path: Path, raw_path: str) -> Path:
    """Resolve a case input only within the manifest directory, rejecting escape paths."""
    if not isinstance(raw_path, str) or not raw_path or "\x00" in raw_path:
        raise ValueError("case input path must be a non-empty relative path string")
    windows_path = PureWindowsPath(raw_path)
    normalized_parts = tuple(part for part in windows_path.parts if part not in {"", "."})
    if (Path(raw_path).is_absolute() or windows_path.is_absolute() or windows_path.drive
            or not normalized_parts or any(part == ".." or part.rstrip(" .") in {".", ".."} or ":" in part for part in normalized_parts)):
        raise ValueError("absolute paths, traversal, alternate streams, and empty input paths are not permitted")
    root_unresolved = Path(os.path.abspath(str(manifest_path.parent)))
    _assert_no_reparse_components(root_unresolved)
    root = root_unresolved.resolve(strict=True)
    candidate = root_unresolved.joinpath(*normalized_parts)
    _assert_no_reparse_components(candidate)
    resolved = candidate.resolve(strict=True)
    if not resolved.is_relative_to(root):
        raise ValueError("case input resolves outside the case-manifest directory")
    return resolved


def _prepare_output_dir(path: Path) -> Path:
    """Create a directory one safe component at a time below the package root."""
    _assert_no_reparse_components(PACKAGE_ROOT)
    absolute = Path(os.path.abspath(str(path)))
    if not absolute.is_relative_to(PACKAGE_ROOT):
        raise ValueError(f"output directory is outside the package: {absolute}")
    current = PACKAGE_ROOT
    for part in absolute.relative_to(PACKAGE_ROOT).parts:
        current = current / part
        if _is_reparse_point(current):
            raise ValueError(f"output directory contains a symlink/reparse component: {current}")
        if not current.exists():
            current.mkdir()
        if not current.is_dir() or _is_reparse_point(current):
            raise ValueError(f"output directory is not a plain directory: {current}")
    resolved = absolute.resolve(strict=True)
    if not resolved.is_relative_to(PACKAGE_ROOT):
        raise ValueError(f"resolved output directory escapes the package: {resolved}")
    return resolved


def _safe_package_output_path(path: Path) -> Path:
    """Ensure output parent and existing file are ordinary in-package paths."""
    parent = _prepare_output_dir(path.parent)
    target = parent / path.name
    if _is_reparse_point(target):
        raise ValueError(f"output file is a symlink/reparse point: {target}")
    if target.exists() and not target.resolve(strict=True).is_relative_to(PACKAGE_ROOT):
        raise ValueError(f"resolved output file escapes the package: {target}")
    return target


def remaining_timeout(tool_timeout: float, deadline: float, now: float | None = None) -> float:
    """Return the tool timeout capped by the remaining run-wide monotonic budget."""
    current = time.monotonic() if now is None else now
    return max(0.0, min(float(tool_timeout), deadline - current))


def not_attempted_page_records(first_page: int, page_count: int, reason: str) -> list[dict[str, Any]]:
    """Create explicit gap records for all pages left after a run-wide stop."""
    return [{
        "page": page, "status": "not_attempted",
        "text_layer_assessed": False, "text_layer_has_nonwhitespace": None,
        "ocr_word_count": None, "ocr_mean_confidence": None,
        "extracted_text_path": None, "rendered_page_path": None,
        "fallback_path": ["not attempted due to whole-run wall-clock cap"],
        "attempts": [{"tool": "pipeline", "page": page, "status": "not_attempted", "error": reason}],
    } for page in range(first_page, page_count + 1)]


def _run_to_temp(argv: list[str], timeout: float, byte_limit: int, deadline: float) -> dict[str, Any]:
    """Run without a shell; enforce both the per-tool and run-wide deadlines."""
    started = utc_now()
    start_clock = time.monotonic()
    effective_timeout = remaining_timeout(timeout, deadline, now=start_clock)
    deadline_limited = deadline - start_clock <= timeout
    if effective_timeout <= 0 or time.monotonic() >= deadline:
        return {
            "started_at": started, "finished_at": utc_now(), "elapsed_seconds": 0.0,
            "returncode": None, "process_error": "whole-run wall-clock deadline reached before tool start",
            "stdout": b"", "stdout_bytes": 0, "stdout_over_limit": False,
            "stderr_tail": "", "stderr_bytes": 0, "process_started": False,
            "effective_timeout_seconds": max(0.0, effective_timeout), "whole_run_deadline_reached": True,
        }

    process: subprocess.Popen[bytes] | None = None
    process_error: str | None = None
    deadline_reached = False
    process_started = False
    with tempfile.TemporaryFile() as stdout_tmp, tempfile.TemporaryFile() as stderr_tmp:
        try:
            process = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=stdout_tmp, stderr=stderr_tmp, shell=False)
            process_started = True
            while True:
                now = time.monotonic()
                if now >= deadline:
                    deadline_reached = True
                    process_error = "whole-run wall-clock deadline reached"
                    if process.poll() is None:
                        process.kill()
                    break
                if now - start_clock >= effective_timeout:
                    if deadline_limited:
                        deadline_reached = True
                        process_error = "whole-run wall-clock deadline reached"
                    else:
                        process_error = f"timeout after {timeout} seconds"
                    if process.poll() is None:
                        process.kill()
                    break
                if process.poll() is not None:
                    break
                stdout_size = os.fstat(stdout_tmp.fileno()).st_size
                stderr_size = os.fstat(stderr_tmp.fileno()).st_size
                if stdout_size > byte_limit:
                    process_error = f"stdout exceeded bounded capture limit ({byte_limit} bytes)"
                    process.kill()
                    break
                if stderr_size > MAX_STDERR_BYTES:
                    process_error = f"stderr exceeded bounded capture limit ({MAX_STDERR_BYTES} bytes)"
                    process.kill()
                    break
                sleep_for = min(0.02, max(0.001, effective_timeout - (now - start_clock)))
                time.sleep(sleep_for)
            returncode: int | None = process.wait()
        except OSError as exc:
            returncode = None
            process_error = f"{type(exc).__name__}: {exc}"
        finally:
            if process is not None and process.poll() is None:
                process.kill()
                process.wait()
        finished_clock = time.monotonic()
        if finished_clock >= deadline and process_error is None:
            deadline_reached = True
            process_error = "whole-run wall-clock deadline reached while observing tool completion"
        elapsed = round(finished_clock - start_clock, 3)
        stdout_size, stderr_size = os.fstat(stdout_tmp.fileno()).st_size, os.fstat(stderr_tmp.fileno()).st_size
        stdout_tmp.seek(0)
        stderr_tmp.seek(max(0, stderr_size - 8192))
        stdout = stdout_tmp.read(byte_limit + 1)
        stderr = stderr_tmp.read(8192).decode("utf-8", errors="replace")
        overflow = stdout_size > byte_limit
        return {
            "started_at": started,
            "finished_at": utc_now(),
            "elapsed_seconds": elapsed,
            "returncode": returncode,
            "process_error": process_error,
            "stdout": b"" if overflow else stdout,
            "stdout_bytes": stdout_size,
            "stdout_over_limit": overflow,
            "stderr_tail": stderr,
            "stderr_bytes": stderr_size,
            "process_started": process_started,
            "effective_timeout_seconds": effective_timeout,
            "whole_run_deadline_reached": deadline_reached,
        }


def _version_probe(tool: str, info: dict[str, Any], timeout: int, deadline: float) -> bool:
    if not info.get("executable"):
        return False
    probe = _run_to_temp([info["executable"], *ALLOWED_TOOLS[tool]["version_args"]], timeout, MAX_VERSION_OUTPUT_BYTES, deadline)
    info["version_probe_attempted"] = probe["process_started"]
    info["version_probe_timeout_seconds"] = probe["effective_timeout_seconds"]
    text = (probe["stdout"].decode("utf-8", errors="replace") + "\n" + probe["stderr_tail"]).strip()
    info["version"] = text[:1000] if text else None
    if probe["process_error"] or probe["returncode"] not in (0, 1):
        info["version_error"] = probe["process_error"] or f"version probe exit code {probe['returncode']}"
    return probe["whole_run_deadline_reached"]


def parse_page_count(text: str) -> int | None:
    match = re.search(r"(?mi)^\s*Pages\s*:\s*(\d+)\s*$", text)
    if not match:
        return None
    count = int(match.group(1))
    return count if count > 0 else None


def classify_page_status(
    has_layer_text: bool, ocr_has_text: bool, ocr_succeeded_empty: bool, any_attempt_failed: bool,
) -> str:
    """Pure state classifier; an OCR-empty page is unresolved, not confirmed blank."""
    if has_layer_text:
        return "text_layer_text"
    if ocr_has_text:
        return "ocr_text"
    if ocr_succeeded_empty:
        return "unreadable_or_blank_unresolved"
    if any_attempt_failed:
        return "assessment_failed"
    return "not_attempted"


_TRACE_COUNTER: dict[str, int] = {}


def _emit(trace_file: BinaryIO, log_file: BinaryIO, run_id: str, sequence: int, event: str, data: dict[str, Any]) -> None:
    sequence = _TRACE_COUNTER.get(run_id, 0) + 1
    _TRACE_COUNTER[run_id] = sequence
    record = {
        "trace_schema": "buct-local-execution-event/v1",
        "run_id": run_id,
        "sequence": sequence,
        "timestamp": utc_now(),
        "event": event,
        "data": data,
    }
    trace_file.write((json.dumps(record, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8"))
    trace_file.flush()
    log_file.write((f"{record['timestamp']} [{event}] {json.dumps(data, ensure_ascii=False, sort_keys=True)}\n").encode("utf-8"))
    log_file.flush()


def _attempt_record(
    tool: str, page: int | None, info: dict[str, Any] | None, status: str,
    argv: list[str] | None = None, result: dict[str, Any] | None = None,
    outputs: list[str] | None = None, error: str | None = None,
) -> dict[str, Any]:
    result = result or {}
    record: dict[str, Any] = {
        "tool": tool, "page": page, "status": status, "argv": argv,
        "version": (info or {}).get("version"), "tool_source": (info or {}).get("source"),
        "started_at": result.get("started_at"), "finished_at": result.get("finished_at"),
        "elapsed_seconds": result.get("elapsed_seconds"), "returncode": result.get("returncode"),
        "effective_timeout_seconds": result.get("effective_timeout_seconds"),
        "process_started": result.get("process_started"),
        "whole_run_deadline_reached": result.get("whole_run_deadline_reached", False),
        "stdout_bytes": result.get("stdout_bytes"), "expected_outputs": outputs or [], "outputs": [],
        "error": error or result.get("process_error"),
    }
    if result.get("stderr_tail"):
        record["stderr_tail"] = result["stderr_tail"]
    return record


def _blocked_attempt(
    trace_file: BinaryIO, log_file: BinaryIO, run_id: str, sequence: int,
    attempts: list[dict[str, Any]], page: int | None, tool: str, reason: str,
) -> None:
    attempts.append(_attempt_record(tool, page, None, "not_attempted", error=reason))
    _emit(trace_file, log_file, run_id, sequence, "tool_not_attempted", {"page": page, "tool": tool, "reason": reason})


def _run_tool(
    trace_file: BinaryIO, log_file: BinaryIO, run_id: str, sequence: int,
    attempts: list[dict[str, Any]], page: int | None, tool: str,
    info: dict[str, Any], args: list[str], timeout: int, deadline: float,
    outputs: list[str] | None = None, byte_limit: int = MAX_TOOL_OUTPUT_BYTES,
) -> tuple[dict[str, Any], dict[str, Any]]:
    argv = [info["executable"], *args]
    if remaining_timeout(timeout, deadline) <= 0:
        reason = "whole-run wall-clock deadline reached before tool start"
        result = {
            "started_at": None, "finished_at": utc_now(), "elapsed_seconds": 0.0,
            "returncode": None, "process_error": reason, "stdout": b"", "stdout_bytes": 0,
            "stdout_over_limit": False, "stderr_tail": "", "stderr_bytes": 0,
            "process_started": False, "effective_timeout_seconds": 0.0,
            "whole_run_deadline_reached": True,
        }
        attempt = _attempt_record(tool, page, info, "not_attempted", argv, result, outputs, reason)
        attempts.append(attempt)
        _emit(trace_file, log_file, run_id, sequence, "tool_not_attempted", {"page": page, "tool": tool, "reason": reason})
        return result, attempt
    _emit(trace_file, log_file, run_id, sequence, "tool_attempt_started", {
        "page": page, "tool": tool, "argv": argv, "version": info.get("version"),
    })
    result = _run_to_temp(argv, timeout, byte_limit, deadline)
    error = f"stdout exceeded bounded capture limit ({byte_limit} bytes)" if result["stdout_over_limit"] else result["process_error"]
    if result["returncode"] not in (0, None) and not error:
        error = f"exit code {result['returncode']}"
    if not result["process_started"]:
        status = "not_attempted"
    else:
        status = "succeeded" if result["returncode"] == 0 and not result["stdout_over_limit"] and not error else "failed"
    attempt = _attempt_record(tool, page, info, status, argv, result, outputs, error)
    attempts.append(attempt)
    _emit(trace_file, log_file, run_id, sequence, "tool_attempt_finished", {
        "page": page, "tool": tool, "status": status, "returncode": result["returncode"],
        "elapsed_seconds": result["elapsed_seconds"], "effective_timeout_seconds": result["effective_timeout_seconds"],
        "whole_run_deadline_reached": result["whole_run_deadline_reached"],
        "stdout_bytes": result["stdout_bytes"], "expected_outputs": outputs or [], "outputs": [], "error": error,
    })
    return result, attempt


def _validate_case(case: Any) -> dict[str, Any]:
    if not isinstance(case, dict):
        raise ValueError("case manifest root must be a JSON object")
    if not isinstance(case.get("pdf_path"), str) or not case["pdf_path"].strip():
        raise ValueError("case manifest requires a non-empty 'pdf_path'")
    dpi = case.get("render_dpi", 300)
    if not isinstance(dpi, int) or isinstance(dpi, bool) or not 72 <= dpi <= 600:
        raise ValueError("render_dpi must be an integer from 72 through 600")
    timeout = case.get("tool_timeout_seconds", 45)
    if not isinstance(timeout, int) or isinstance(timeout, bool) or not 1 <= timeout <= 120:
        raise ValueError("tool_timeout_seconds must be an integer from 1 through 120")
    wall_cap = case.get("wall_clock_cap_seconds", MAX_WALL_CLOCK_SECONDS)
    if (not isinstance(wall_cap, (int, float)) or isinstance(wall_cap, bool)
            or not math.isfinite(wall_cap) or not 0 < wall_cap <= MAX_WALL_CLOCK_SECONDS):
        raise ValueError(f"wall_clock_cap_seconds must be positive and no greater than {MAX_WALL_CLOCK_SECONDS:g}")
    thresholds = case.get("thresholds")
    if thresholds is not None:
        if not isinstance(thresholds, dict):
            raise ValueError("thresholds must be a JSON object")
        confidence_min = thresholds.get("ocr_page_mean_confidence_min")
        if confidence_min is not None and (not isinstance(confidence_min, (int, float)) or isinstance(confidence_min, bool) or not 0 <= confidence_min <= 100):
            raise ValueError("thresholds.ocr_page_mean_confidence_min must be from 0 through 100")
        unknown = sorted(set(thresholds) - {"ocr_page_mean_confidence_min"})
        if unknown:
            raise ValueError("unsupported threshold key(s): " + ", ".join(unknown))
    if not isinstance(case.get("deskew", {}), dict) or not isinstance(case.get("deskew", {}).get("enabled", False), bool):
        raise ValueError("deskew must be an object with an optional boolean 'enabled'")
    review_path = case.get("coverage_review_path")
    if review_path is not None and (not isinstance(review_path, str) or not review_path.strip()):
        raise ValueError("coverage_review_path must be a non-empty path string when supplied")
    return case


def _read_tesseract_tsv(data: bytes) -> tuple[str, float | None, int]:
    rows = csv.DictReader(io.StringIO(data.decode("utf-8", errors="replace")), delimiter="\t")
    words: list[str] = []
    confidences: list[float] = []
    for row in rows:
        word = (row.get("text") or "").strip()
        if not word:
            continue
        words.append(word)
        try:
            confidence = float(row.get("conf", ""))
            if confidence >= 0:
                confidences.append(confidence)
        except (TypeError, ValueError):
            pass
    mean = sum(confidences) / len(confidences) if confidences else None
    return " ".join(words), mean, len(words)


def load_coverage_review(path: Path | None) -> dict[str, Any] | None:
    if path is None:
        return None
    if not path.is_file():
        raise ValueError(f"coverage review file does not exist: {path}")
    if path.stat().st_size > MAX_MANIFEST_BYTES:
        raise ValueError(f"coverage review exceeds {MAX_MANIFEST_BYTES} bytes")
    review = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(review, dict) or not isinstance(review.get("items", []), list):
        raise ValueError("coverage review must be an object with an 'items' array")
    if "complete" in review and not isinstance(review["complete"], bool):
        raise ValueError("coverage review 'complete' must be boolean")
    reference_count = review.get("expected_reference_entries")
    if reference_count is not None and (not isinstance(reference_count, int) or isinstance(reference_count, bool) or reference_count < 0):
        raise ValueError("expected_reference_entries must be a non-negative integer or null")
    for pos, item in enumerate(review.get("items", [])):
        if not isinstance(item, dict) or item.get("kind") not in TARGETS:
            raise ValueError(f"coverage review items[{pos}] must have a supported kind")
        if item.get("status") not in {"found", "missing", "unreadable", "not_attempted"}:
            raise ValueError(f"coverage review items[{pos}] has unsupported status")
        if not isinstance(item.get("index"), int) or isinstance(item.get("index"), bool) or item["index"] < 1:
            raise ValueError(f"coverage review items[{pos}] requires a positive integer index")
        if item["status"] == "found":
            if not isinstance(item.get("text"), str) or not item["text"].strip():
                raise ValueError(f"coverage review items[{pos}] found item requires actual extracted text")
            pages = item.get("pages")
            if not isinstance(pages, list) or not pages or any(not isinstance(n, int) or isinstance(n, bool) or n < 1 for n in pages):
                raise ValueError(f"coverage review items[{pos}] found item requires positive integer page anchors")
    page_reviews = review.get("page_reviews", [])
    if not isinstance(page_reviews, list):
        raise ValueError("coverage review page_reviews must be an array")
    for item in page_reviews:
        page = item.get("page") if isinstance(item, dict) else None
        if not isinstance(item, dict) or not isinstance(page, int) or isinstance(page, bool) or page < 1 or item.get("status") not in {"blank_confirmed", "unreadable_confirmed"}:
            raise ValueError("page_reviews entries require a positive page and blank_confirmed/unreadable_confirmed status")
    if review.get("complete"):
        if reference_count is None:
            raise ValueError("a complete review requires expected_reference_entries")
        required = {
            "title": {1}, "abstract": {1}, "section_body": set(range(1, 6)),
            "reference_entry": set(range(1, reference_count + 1)),
        }
        for kind, indexes in required.items():
            observed = [item["index"] for item in review.get("items", []) if item["kind"] == kind]
            if len(observed) != len(set(observed)) or set(observed) != indexes:
                raise ValueError(f"complete coverage review must provide exactly the requested {kind} indexes")
    return review


def coverage_report(review: dict[str, Any] | None) -> dict[str, Any]:
    result: dict[str, Any] = {"human_review_required": True, "items": []}
    if review is None:
        result["status"] = "not_assessed_no_human_review"
        for kind, spec in TARGETS.items():
            result["items"].append({
                "kind": kind, "requested_count": spec["requested_count"], "found_count": None,
                "missing_count": None, "unreadable_count": None, "not_attempted_count": None,
                "status": "not_assessed",
            })
        return result
    source_items = review.get("items", [])
    result.update({
        "status": "human_review_complete_as_declared" if review.get("complete") else "human_review_partial_as_declared",
        "review_source": "case_manifest.coverage_review_path",
        "reviewed_by": review.get("reviewed_by"),
        "reviewed_at": review.get("reviewed_at"),
        "complete": review.get("complete", False),
        "human_review_required": False,
    })
    for kind, spec in TARGETS.items():
        subset = [item for item in source_items if item["kind"] == kind]
        expected = review.get("expected_reference_entries") if kind == "reference_entry" else spec["requested_count"]
        assessed = bool(subset) or bool(review.get("complete"))
        counts = {
            status: (sum(1 for item in subset if item["status"] == status) if assessed else None)
            for status in ("found", "missing", "unreadable", "not_attempted")
        }
        unresolved = None
        if expected is not None and assessed:
            unresolved = max(0, expected - sum(counts[s] or 0 for s in counts))
        result["items"].append({
            "kind": kind, "requested_count": expected,
            "found_count": counts["found"], "missing_count": counts["missing"],
            "unreadable_count": counts["unreadable"], "not_attempted_count": counts["not_attempted"],
            "unassessed_count": unresolved, "status": "reviewed" if assessed else "not_assessed",
        })
    result["review_items"] = source_items
    result["page_reviews"] = review.get("page_reviews", [])
    return result


def _page_extraction(
    page: int, pdf: Path, run_dir: Path, case: dict[str, Any], tools: dict[str, dict[str, Any]],
    trace_file: BinaryIO, log_file: BinaryIO, run_id: str, sequence: int, timeout: int, deadline: float,
) -> dict[str, Any]:
    attempts: list[dict[str, Any]] = []
    page_dir = _prepare_output_dir(run_dir / "pages")
    stem = f"page-{page:04d}"
    text_file = page_dir / f"{stem}.text.txt"
    text_tool = "pdftotext" if tools["pdftotext"]["executable"] else ("mutool" if tools["mutool"]["executable"] else None)
    text_value = ""
    text_assessed = False
    if text_tool == "pdftotext":
        args = ["-f", str(page), "-l", str(page), "-enc", "UTF-8", str(pdf), "-"]
        result, _ = _run_tool(trace_file, log_file, run_id, sequence, attempts, page, text_tool, tools[text_tool], args, timeout, deadline, [text_file.relative_to(PACKAGE_ROOT).as_posix()])
        text_assessed = result["returncode"] == 0 and not result["stdout_over_limit"]
        if text_assessed:
            text_value = result["stdout"].decode("utf-8", errors="replace")
            _safe_package_output_path(text_file).write_text(text_value, encoding="utf-8")
    elif text_tool == "mutool":
        args = ["draw", "-F", "txt", "-o", "-", str(pdf), str(page)]
        result, _ = _run_tool(trace_file, log_file, run_id, sequence, attempts, page, text_tool, tools[text_tool], args, timeout, deadline, [text_file.relative_to(PACKAGE_ROOT).as_posix()])
        text_assessed = result["returncode"] == 0 and not result["stdout_over_limit"]
        if text_assessed:
            text_value = result["stdout"].decode("utf-8", errors="replace")
            _safe_package_output_path(text_file).write_text(text_value, encoding="utf-8")
    else:
        _blocked_attempt(trace_file, log_file, run_id, sequence, attempts, page, "text_extractor", "no installed or case-declared pdftotext/mutool")

    has_text = bool(text_value.strip())
    renderer = "pdftoppm" if tools["pdftoppm"]["executable"] else ("mutool" if tools["mutool"]["executable"] else None)
    rendered: Path | None = None
    ocr_text, confidence, word_count = "", None, 0
    fallback: list[str] = []
    if not has_text:
        fallback.append("no_usable_page_text_extracted")
        image = page_dir / f"{stem}.png"
        if renderer:
            dpi = case.get("render_dpi", 300)
            args = (["-f", str(page), "-l", str(page), "-singlefile", "-r", str(dpi), "-png", str(pdf), str(page_dir / stem)]
                    if renderer == "pdftoppm" else ["draw", "-F", "png", "-r", str(dpi), "-o", str(image), str(pdf), str(page)])
            result, attempt = _run_tool(trace_file, log_file, run_id, sequence, attempts, page, renderer, tools[renderer], args, timeout, deadline, [image.relative_to(PACKAGE_ROOT).as_posix()])
            if result["returncode"] == 0 and image.is_file() and 0 < image.stat().st_size <= MAX_PAGE_IMAGE_BYTES:
                rendered = image
                attempt["outputs"] = [image.relative_to(PACKAGE_ROOT).as_posix()]
            else:
                if image.is_file() and image.stat().st_size > MAX_PAGE_IMAGE_BYTES:
                    image.unlink()
                    attempt["error"] = f"rendered page exceeds hard per-image bound ({MAX_PAGE_IMAGE_BYTES} bytes)"
                else:
                    attempt["error"] = attempt.get("error") or "renderer returned no non-empty page image"
                fallback.append("page_render_failed_or_exceeded_image_bound")
        else:
            _blocked_attempt(trace_file, log_file, run_id, sequence, attempts, page, "renderer", "no installed or case-declared pdftoppm/mutool")
            fallback.append("renderer_unavailable")

        if rendered is not None:
            if case.get("deskew", {}).get("enabled", False):
                if tools["unpaper"]["executable"]:
                    deskewed = page_dir / f"{stem}.deskew.png"
                    args = [str(rendered), str(deskewed)]
                    result, attempt = _run_tool(trace_file, log_file, run_id, sequence, attempts, page, "unpaper", tools["unpaper"], args, timeout, deadline, [deskewed.relative_to(PACKAGE_ROOT).as_posix()])
                    if result["returncode"] == 0 and deskewed.is_file() and 0 < deskewed.stat().st_size <= MAX_PAGE_IMAGE_BYTES:
                        rendered = deskewed
                        attempt["outputs"] = [deskewed.relative_to(PACKAGE_ROOT).as_posix()]
                    else:
                        if deskewed.is_file() and deskewed.stat().st_size > MAX_PAGE_IMAGE_BYTES:
                            deskewed.unlink()
                            attempt["error"] = f"deskewed image exceeds hard per-image bound ({MAX_PAGE_IMAGE_BYTES} bytes); original render retained"
                        else:
                            attempt["error"] = attempt.get("error") or "no deskewed output; original render retained"
                        fallback.append("deskew_failed_or_exceeded_image_bound_original_render_retained")
                else:
                    _blocked_attempt(trace_file, log_file, run_id, sequence, attempts, page, "unpaper", "case requested deskew but unpaper is neither installed nor declared")
                    fallback.append("deskew_blocked_no_tool")
            else:
                attempts.append(_attempt_record("unpaper", page, tools.get("unpaper"), "not_requested", error="deskew.enabled is false or absent"))
                _emit(trace_file, log_file, run_id, sequence, "deskew_not_requested", {"page": page})
                fallback.append("deskew_not_requested")

            if tools["tesseract"]["executable"]:
                tsv_path = page_dir / f"{stem}.ocr.tsv"
                args = [str(rendered), "stdout", "tsv"]
                result, attempt = _run_tool(trace_file, log_file, run_id, sequence, attempts, page, "tesseract", tools["tesseract"], args, timeout, deadline, [tsv_path.relative_to(PACKAGE_ROOT).as_posix()])
                if result["returncode"] == 0 and not result["stdout_over_limit"]:
                    _safe_package_output_path(tsv_path).write_bytes(result["stdout"])
                    ocr_text, confidence, word_count = _read_tesseract_tsv(result["stdout"])
                    ocr_txt = page_dir / f"{stem}.ocr.txt"
                    _safe_package_output_path(ocr_txt).write_text(ocr_text, encoding="utf-8")
                    attempt["outputs"] = [tsv_path.relative_to(PACKAGE_ROOT).as_posix(), ocr_txt.relative_to(PACKAGE_ROOT).as_posix()]
                else:
                    fallback.append("ocr_failed")
            else:
                _blocked_attempt(trace_file, log_file, run_id, sequence, attempts, page, "tesseract", "no installed or case-declared OCR executable")
                fallback.append("ocr_blocked_no_tool")
    else:
        for name in ("renderer", "tesseract", "unpaper"):
            attempts.append(_attempt_record(name, page, None, "not_needed", error="non-empty text-layer extraction"))
        _emit(trace_file, log_file, run_id, sequence, "fallback_not_needed", {"page": page, "reason": "non-empty text-layer extraction"})

    for attempt in attempts:
        expected = attempt.pop("expected_outputs", [])
        actual = [path for path in expected if (PACKAGE_ROOT / path).is_file()]
        attempt["outputs"] = actual
        if actual:
            _emit(trace_file, log_file, run_id, sequence, "tool_outputs_verified", {
                "page": page, "tool": attempt["tool"], "outputs": actual,
            })
    ocr_succeeded_empty = rendered is not None and any(
        a["tool"] == "tesseract" and a["status"] == "succeeded" for a in attempts
    ) and not ocr_text.strip()
    status = classify_page_status(
        has_text, bool(ocr_text.strip()), ocr_succeeded_empty,
        any(a["status"] == "failed" for a in attempts),
    )
    if status == "text_layer_text":
        text_path = text_file.relative_to(PACKAGE_ROOT).as_posix()
    elif status == "ocr_text":
        text_path = (page_dir / f"{stem}.ocr.txt").relative_to(PACKAGE_ROOT).as_posix()
    else:
        text_path = None
    page_record: dict[str, Any] = {
        "page": page, "status": status,
        "text_layer_assessed": text_assessed,
        "text_layer_has_nonwhitespace": has_text if text_assessed else None,
        "ocr_word_count": word_count if rendered is not None and tools["tesseract"]["executable"] else None,
        "ocr_mean_confidence": confidence,
        "ocr_confidence_interpretation": "Tesseract word confidence; diagnostic only, not a calibrated accuracy estimate" if confidence is not None else None,
        "extracted_text_path": text_path,
        "rendered_page_path": rendered.relative_to(PACKAGE_ROOT).as_posix() if rendered else None,
        "fallback_path": fallback,
        "attempts": attempts,
    }
    threshold = (case.get("thresholds") or {}).get("ocr_page_mean_confidence_min")
    if threshold is not None:
        page_record["configured_ocr_confidence_threshold"] = threshold
        page_record["configured_threshold_result"] = ("not_evaluable_no_word_confidence" if confidence is None else ("pass" if confidence >= threshold else "below_configured_threshold"))
    return page_record


def _build_coverage_review(review: dict[str, Any] | None, page_count: int | None) -> tuple[dict[str, Any] | None, dict[int, dict[str, Any]]]:
    if review is None:
        return None, {}
    manual: dict[int, dict[str, Any]] = {}
    for item in review.get("page_reviews", []):
        page = item["page"]
        if page < 1 or (page_count is not None and page > page_count):
            raise ValueError(f"coverage review page {page} outside actual PDF page range")
        manual[page] = item
    for item in review.get("items", []):
        for page in item.get("pages", []):
            if page_count is not None and page > page_count:
                raise ValueError(f"coverage review page anchor {page} outside actual PDF page range")
    return review, manual


def _build_report(
    run_id: str, case_manifest: Path | None, pdf: Path | None, case: dict[str, Any] | None,
    tools: dict[str, dict[str, Any]], page_count: int | None, text_status: str,
    pages: list[dict[str, Any]], review: dict[str, Any] | None, fallback: list[str],
    errors: list[str], run_dir: Path, page_inventory_limited: bool = False,
    wall_clock_cap_seconds: float = MAX_WALL_CLOCK_SECONDS, wall_clock_deadline_reached: bool = False,
) -> dict[str, Any]:
    if page_count is None or page_inventory_limited:
        gaps = None
        gap_note = "unknown: no per-page inventory was completed"
    else:
        gaps = [
            {"page": item["page"], "status": item["status"], "manual_disposition": item.get("manual_disposition"), "reason": "no machine-extracted text on this page"}
            for item in pages if item["status"] not in {"text_layer_text", "ocr_text"}
        ]
        gap_note = "exact page numbers observed from the actual PDF; review blank/unreadable disposition separately"
    if case is None:
        state = "blocked_no_case_manifest" if not errors else "blocked_invalid_case_manifest"
    elif pdf is None or page_count is None:
        state = "blocked_input_or_page_inventory"
    elif wall_clock_deadline_reached:
        state = "partial_wall_clock_cap_reached"
    elif page_inventory_limited:
        state = "partial_page_inventory_exceeded_safety_bound"
    elif gaps:
        state = "partial_page_coverage"
    elif review is None:
        state = "raw_pages_available_semantic_coverage_unassessed"
    elif not review.get("complete", False):
        state = "partial_human_review"
    else:
        state = "human_review_complete_as_declared"
    if case is None:
        input_info: dict[str, Any] = {"status": "not_provided", "case_manifest": None, "pdf": None}
    elif pdf is None:
        input_info = {"status": "missing_or_invalid_pdf", "case_manifest": str(case_manifest), "pdf": None}
    else:
        input_info = {
            "status": "inspected", "case_manifest": str(case_manifest), "pdf_path": str(pdf),
            "pdf_bytes": pdf.stat().st_size, "pdf_sha256": sha256_file(pdf),
        }
    report: dict[str, Any] = {
        "report_schema": "buct-paper-reproduction-report/v1",
        "run_id": run_id,
        "created_at": utc_now(),
        "case_status": state,
        "input": input_info,
        "page_count": page_count,
        "text_layer_status": text_status,
        "tool_inventory": tools,
        "pages": pages,
        "coverage": coverage_report(review),
        "page_gaps": gaps,
        "page_gaps_note": gap_note,
        "wall_clock_budget": {
            "configured_cap_seconds": wall_clock_cap_seconds,
            "hard_max_seconds": MAX_WALL_CLOCK_SECONDS,
            "deadline_reached": wall_clock_deadline_reached,
        },
        "fallback_path_used": fallback,
        "human_review_limitations": [
            "OCR confidence is a tool-reported diagnostic, not a probability of correct transcription.",
            "The runner does not identify title, abstract, section boundaries, or references from raw page text.",
            "Human-supplied semantic text and coverage labels are not independently verified against the scanned page.",
            "Skew, header interference, tables, equations, and reference formatting can cause OCR omissions or merges; visually review page images and output text.",
            "An OCR-empty page is unresolved blank-or-unreadable unless a reviewer classifies it; a page with no attempted OCR remains not_attempted.",
        ],
        "errors": errors,
        "run_output_directory": run_dir.relative_to(PACKAGE_ROOT).as_posix(),
    }
    if case and case.get("thresholds"):
        report["thresholds"] = case["thresholds"]
    if review is not None:
        semantic_path = run_dir / "semantic_extraction.json"
        write_json(semantic_path, {
            "source": "case-supplied human review; not generated by OCR segmentation",
            "reviewed_by": review.get("reviewed_by"),
            "reviewed_at": review.get("reviewed_at"),
            "transcription_verification": "not independently checked against the page image by this script",
            "items": review.get("items", []),
        })
        report["coverage"]["semantic_extraction_path"] = semantic_path.relative_to(PACKAGE_ROOT).as_posix()
    return report


def reproduce(case_manifest: Path | None) -> int:
    run_started_clock = time.monotonic()
    run_id = uuid.uuid4().hex
    run_dir = RESULTS_ROOT / "runs" / run_id
    if run_dir.exists():
        raise FileExistsError(f"run output directory already exists: {run_dir}")
    _prepare_output_dir(run_dir)
    log_path = _safe_package_output_path(RUN_LOG_PATH)
    trace_path = _safe_package_output_path(TRACE_PATH)
    errors: list[str] = []
    pages: list[dict[str, Any]] = []
    case: dict[str, Any] | None = None
    pdf: Path | None = None
    page_count: int | None = None
    text_status = "not_assessed_no_input"
    fallback: list[str] = []
    review: dict[str, Any] | None = None
    tools: dict[str, dict[str, Any]] = {}
    limited = False
    with log_path.open("ab") as log_file, trace_path.open("ab") as trace_file:
        _emit(trace_file, log_file, run_id, 1, "run_started", {
            "runner": "src/reproduce.py", "case_manifest": str(case_manifest) if case_manifest else None,
            "case_manifest_supplied": bool(case_manifest), "official_harness_trace": False,
        })
        if case_manifest is not None:
            case_manifest = Path(os.path.abspath(str(case_manifest.expanduser())))
            try:
                _assert_no_reparse_components(case_manifest)
                if not case_manifest.is_file():
                    raise ValueError(f"case manifest does not exist: {case_manifest}")
                if case_manifest.stat().st_size > MAX_MANIFEST_BYTES:
                    raise ValueError(f"case manifest exceeds {MAX_MANIFEST_BYTES} bytes")
                case = _validate_case(json.loads(case_manifest.read_text(encoding="utf-8")))
                tools = resolve_tools(case)
            except (OSError, json.JSONDecodeError, ValueError) as exc:
                errors.append(f"input_configuration_error: {type(exc).__name__}: {exc}")
                fallback.append("case manifest missing or invalid; no case PDF processing performed")
                _emit(trace_file, log_file, run_id, 2, "configuration_blocked", {"error": errors[-1]})
        else:
            tools = resolve_tools(None)
            fallback.append("no case manifest supplied; no case PDF processing performed")

        timeout = (case or {}).get("tool_timeout_seconds", 45)
        wall_cap = float((case or {}).get("wall_clock_cap_seconds", MAX_WALL_CLOCK_SECONDS))
        deadline = run_started_clock + wall_cap
        deadline_reached = False
        if case is not None:
            try:
                pdf = _input_case_path(case_manifest, case["pdf_path"])
                if not pdf.is_file():
                    raise ValueError(f"PDF input does not exist: {pdf}")
                if pdf.stat().st_size > MAX_PDF_BYTES:
                    raise ValueError(f"PDF exceeds hard size bound of {MAX_PDF_BYTES} bytes")
                with pdf.open("rb") as handle:
                    if b"%PDF-" not in handle.read(1024):
                        raise ValueError("input does not contain a PDF signature in its first 1024 bytes")
            except (OSError, ValueError) as exc:
                errors.append(f"pdf_input_error: {type(exc).__name__}: {exc}")
                fallback.append("PDF validation blocked; no page inventory or extraction attempted")
                pdf = None

        if case is not None and pdf is not None:
            count_attempts: list[dict[str, Any]] = []
            counter = "pdfinfo" if tools["pdfinfo"]["executable"] else ("mutool" if tools["mutool"]["executable"] else None)
            if counter:
                args = [str(pdf)] if counter == "pdfinfo" else ["info", str(pdf)]
                result, _ = _run_tool(trace_file, log_file, run_id, 20, count_attempts, None, counter, tools[counter], args, timeout, deadline)
                deadline_reached = deadline_reached or result["whole_run_deadline_reached"]
                parsed = result["stdout"].decode("utf-8", errors="replace") + "\n" + result["stderr_tail"]
                if result["returncode"] == 0:
                    page_count = parse_page_count(parsed)
                if page_count is None:
                    errors.append(f"page_count_unavailable: {counter} produced no parseable positive Pages field")
            else:
                errors.append("page_count_unavailable: no installed or case-declared pdfinfo/mutool")
                _blocked_attempt(trace_file, log_file, run_id, 20, count_attempts, None, "page_counter", errors[-1])
            if page_count is None:
                text_status = "not_assessed_page_count_unavailable"
                fallback.append("page count could not be verified; per-page processing stopped")
            elif page_count > MAX_PAGE_COUNT:
                limited = True
                text_status = "not_assessed_page_count_exceeded_safety_bound"
                errors.append(f"page_count_exceeds_safety_bound: {page_count} > {MAX_PAGE_COUNT}")
                fallback.append("verified page count exceeded hard safety bound; per-page processing stopped")
            else:
                for index, (name, info) in enumerate(tools.items(), start=3):
                    if time.monotonic() >= deadline:
                        deadline_reached = True
                        info["version_probe_skipped"] = True
                        _emit(trace_file, log_file, run_id, index, "tool_inventory_not_attempted", {
                            "tool": name, "reason": "whole-run wall-clock deadline reached",
                        })
                        continue
                    probe_hit_deadline = _version_probe(name, info, timeout, deadline)
                    deadline_reached = deadline_reached or probe_hit_deadline
                    _emit(trace_file, log_file, run_id, index, "tool_inventory_checked", {"tool": name, **info})
                extractor_available = bool(tools["pdftotext"]["executable"] or tools["mutool"]["executable"])
                if not extractor_available:
                    fallback.append("text-layer test unavailable; attempting raster/OCR fallback where tools permit")
                for page in range(1, page_count + 1):
                    if time.monotonic() >= deadline:
                        deadline_reached = True
                        reason = "whole-run wall-clock deadline reached before page start"
                        fallback.append("whole-run wall-clock cap reached; remaining pages were not_attempted")
                        remaining_records = not_attempted_page_records(page, page_count, reason)
                        pages.extend(remaining_records)
                        for page_record in remaining_records:
                            _emit(trace_file, log_file, run_id, 80 + page_record["page"], "page_not_attempted", {
                                "page": page_record["page"], "reason": reason,
                            })
                        break
                    page_record = _page_extraction(page, pdf, run_dir, case, tools, trace_file, log_file, run_id, 30 + page, timeout, deadline)
                    pages.append(page_record)
                    deadline_reached = deadline_reached or any(attempt.get("whole_run_deadline_reached", False) for attempt in page_record["attempts"])
                    output_bytes = sum(path.stat().st_size for path in run_dir.rglob("*") if path.is_file())
                    if output_bytes > MAX_RUN_OUTPUT_BYTES:
                        fallback.append(f"run output exceeded hard {MAX_RUN_OUTPUT_BYTES}-byte bound; later pages were not attempted")
                        for remaining in range(page + 1, page_count + 1):
                            reason = "hard run output bound reached before this page"
                            pages.append({
                                "page": remaining, "status": "not_attempted",
                                "text_layer_assessed": False, "text_layer_has_nonwhitespace": None,
                                "ocr_word_count": None, "ocr_mean_confidence": None,
                                "extracted_text_path": None, "rendered_page_path": None,
                                "fallback_path": ["not attempted due to run output safety bound"],
                                "attempts": [{"tool": "pipeline", "page": remaining, "status": "not_attempted", "error": reason}],
                            })
                            _emit(trace_file, log_file, run_id, 80 + remaining, "page_not_attempted", {"page": remaining, "reason": reason})
                        break
                readable = [p for p in pages if p["text_layer_assessed"] and p["text_layer_has_nonwhitespace"]]
                assessed = [p for p in pages if p["text_layer_assessed"]]
                if len(readable) == page_count:
                    text_status = "present_all_pages"
                    fallback.append("text-layer extraction used; raster/OCR fallback not needed")
                elif readable:
                    text_status = "partial_some_pages"
                    fallback.append("page-level text extraction used where available; raster/OCR fallback attempted on empty pages where tools permitted")
                elif assessed:
                    text_status = "absent_no_nonwhitespace_text"
                    fallback.append("no non-whitespace text layer observed; renderer/OCR fallback evaluated page by page and actual attempts or blocks recorded")
                else:
                    text_status = "unavailable_no_text_extractor"
                    fallback.append("text layer could not be assessed; renderer/OCR fallback evaluated page by page and actual attempts or blocks recorded")
                if not tools["tesseract"]["executable"] and any(p["status"] == "not_attempted" for p in pages):
                    fallback.append("OCR blocked for pages without text because tesseract was unavailable")
                if case.get("deskew", {}).get("enabled") and not tools["unpaper"]["executable"]:
                    fallback.append("deskew requested but no installed or case-declared unpaper tool was available")
                if not case.get("deskew", {}).get("enabled"):
                    fallback.append("deskew was not requested; no deskew tool was attempted")

                if not deadline_reached and time.monotonic() >= deadline:
                    deadline_reached = True
                if deadline_reached:
                    fallback.append("whole-run wall-clock cap reached; semantic coverage review not attempted")
                elif case.get("coverage_review_path"):
                    try:
                        review_path = _input_case_path(case_manifest, case["coverage_review_path"])
                        review = load_coverage_review(review_path)
                        review, page_reviews = _build_coverage_review(review, page_count)
                        for page_item in pages:
                            page_item["manual_disposition"] = page_reviews.get(page_item["page"])
                    except (OSError, json.JSONDecodeError, ValueError) as exc:
                        errors.append(f"coverage_review_error: {type(exc).__name__}: {exc}")
                        review = None
                if review is None:
                    fallback.append("semantic title/abstract/section/reference coverage not assessed without valid human review")
        elif case is None:
            text_status = "not_assessed_no_input"
        else:
            text_status = "not_assessed_pdf_input_invalid"

        report = _build_report(
            run_id, case_manifest, pdf, case, tools, page_count, text_status, pages,
            review, fallback, errors, run_dir, limited, wall_cap, deadline_reached,
        )
        report_path = RESULTS_ROOT / "run_report.json"
        write_json(report_path, report)
        _emit(trace_file, log_file, run_id, 100, "run_finished", {
            "case_status": report["case_status"], "report_path": report_path.relative_to(PACKAGE_ROOT).as_posix(),
            "page_count": page_count, "page_gap_count": len(report["page_gaps"]) if isinstance(report["page_gaps"], list) else None,
            "error_count": len(errors),
            "wall_clock_cap_seconds": wall_cap,
            "whole_run_deadline_reached": deadline_reached,
        })
    return 0 if case is not None and pdf is not None and page_count is not None and not limited and not deadline_reached else 2
    

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run a bounded scanned-PDF reproduction without installing dependencies.")
    parser.add_argument("--case-manifest", type=Path, help="External case JSON containing pdf_path; omitted means an honest blocked run")
    args = parser.parse_args(argv)
    return reproduce(args.case_manifest)


if __name__ == "__main__":
    raise SystemExit(main())
