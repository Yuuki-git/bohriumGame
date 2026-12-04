#!/usr/bin/env python3
"""Stage 1: Case bootstrap, input discovery, and early honest result.json checkpoint.

Reads /input/case.json and /input/task.md (or custom standalone paths), discovers
actual source documents, extracts custom instructions/questions/language preferences,
probes available runtime backends, writes /app/work/bootstrap_manifest.json, and
initializes an honest partial /app/output/result.json preserving all original
output_contract fields and case_id.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

sys.dont_write_bytecode = True

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from common import (  # noqa: E402
    SUPPORTED_DOC_EXTENSIONS,
    ensure_dir,
    extract_contract_spec,
    merge_contract_result,
    probe_environment,
    read_json,
    read_text_utf8,
    sha256_file,
    utc_now_iso,
    write_json,
)

RESERVED_INPUT_NAMES = {
    "case.json",
    "task.md",
    "prompt.md",
    "instructions.md",
    "readme.md",
    "rubric.json",
    "schema.json",
    "metadata.json",
    "result.json",
    "output_contract.json",
    "contract.json",
    "eval_rubric.json",
    "grading_rubric.json",
}

NON_SOURCE_PATH_KEYS = {
    "output_contract",
    "output_path",
    "result_path",
    "output_dir",
    "work_dir",
    "output_files",
    "expected_outputs",
    "deliverables",
    "schema_path",
    "rubric_path",
}

_GENERIC_WORKFLOW_RE = re.compile(
    r"(?:/app/(?:output|work)|result\.json|structured_notes|paper_card|paper\s+card|"
    r"knowledge_items|knowledge\s+items|condition_boundaries|notes_draft|verification_report|"
    r"example_case\.json|reporting_status|not_reported|cannot_determine|verification_mode|"
    r"native\s+section\s+structure|provenance\s+anchors?|verbatim\s+quotes?|"
    r"\b(?:jsonl|csv|yaml|markdown|json\s+schema|output\s+format|output\s+file|save\s+to|write\s+to|export\s+to)\b|"
    r"输出格式|结构化笔记|保存至|导出到|原文结构|逐字引用|锚点|核验|校验)",
    re.IGNORECASE,
)

_QUESTION_HEADING_RE = re.compile(
    r"^#{1,6}\s+.*(?:questions?|focus\s+questions?|specific\s+questions?|queries|问题|重点问题|核心问题)",
    re.IGNORECASE,
)

_SPECIFIC_CONTENT_Q_RE = re.compile(
    r"^(?:what|how|why|which|when|where|under\s+what|whether|determine\s+whether|does|do|did|is|are|can|could|should)\b|"
    r"^(?:请回答|分析.*(?:原因|机制|条件|差异)|说明.*(?:条件|机制|原因|边界))",
    re.IGNORECASE,
)


def _is_generic_workflow_instruction(text: str) -> bool:
    """Return True if a task bullet looks like a generic formatting/pipeline directive rather than a content question."""
    if "?" in text or "？" in text:
        return False
    return bool(_GENERIC_WORKFLOW_RE.search(text))


def _collect_paths_from_obj(obj: Any, base_dir: Path, found: List[Path]) -> None:
    """Recursively collect candidate file paths mentioned in case.json."""
    if isinstance(obj, str):
        s = obj.strip()
        if not s or len(s) > 512 or "\n" in s:
            return
        cand = Path(s)
        if not cand.is_absolute():
            cand = base_dir / cand
        if cand.exists() and cand.is_file():
            found.append(cand.resolve())
    elif isinstance(obj, list):
        for item in obj:
            _collect_paths_from_obj(item, base_dir, found)
    elif isinstance(obj, dict):
        for k, v in obj.items():
            # Avoid descending into output_contract defaults or output/result/schema path keys
            if str(k).strip().lower() in NON_SOURCE_PATH_KEYS:
                continue
            _collect_paths_from_obj(v, base_dir, found)


def discover_source_files(
    input_dir: Optional[Path],
    case_data: Dict[str, Any],
    explicit_sources: Sequence[Path],
) -> List[Path]:
    """Discover actual input source documents deterministically without duplicates."""
    ordered: List[Path] = []
    seen = set()

    def _add(p: Path) -> None:
        rp = p.resolve()
        if rp in seen or not rp.exists() or not rp.is_file():
            return
        low_name = rp.name.lower()
        if low_name in RESERVED_INPUT_NAMES or low_name.endswith(".schema.json"):
            return
        if rp.suffix.lower() not in SUPPORTED_DOC_EXTENSIONS:
            return
        seen.add(rp)
        ordered.append(rp)

    for p in explicit_sources:
        _add(p)

    if input_dir and input_dir.exists():
        # Priority 1: files explicitly referenced inside case.json
        referenced: List[Path] = []
        _collect_paths_from_obj(case_data, input_dir, referenced)
        for p in referenced:
            _add(p)

        # Priority 2: recursive scan of input_dir sorted deterministically
        all_candidates = sorted(
            (p for p in input_dir.rglob("*") if p.is_file()),
            key=lambda x: (0 if x.suffix.lower() == ".pdf" else 1, str(x).lower()),
        )
        for p in all_candidates:
            _add(p)

    return ordered


def detect_output_language(case_data: Dict[str, Any], task_text: str) -> str:
    """Detect requested output language from case.json and task.md."""
    combined = json.dumps(case_data, ensure_ascii=False) + "\n" + task_text
    low = combined.lower()

    if any(k in combined for k in ("中英对照", "中英文对照", "双语")) or "bilingual" in low:
        return "bilingual"
    if any(k in low for k in ("in english", "english only", "respond in english", "output in english")):
        return "en"
    if any(k in combined for k in ("用中文", "中文输出", "中文笔记", "中文回答", "中文总结")):
        return "zh"

    cjk_chars = len(re.findall(r"[\u4e00-\u9fff]", task_text))
    ascii_letters = len(re.findall(r"[A-Za-z]", task_text))
    if cjk_chars >= 12 and cjk_chars * 2 >= ascii_letters:
        return "zh"
    if ascii_letters > 20 and cjk_chars < 5:
        return "en"
    return "zh_en_adaptive"


def extract_task_questions(case_data: Dict[str, Any], task_text: str) -> List[Dict[str, str]]:
    """Extract explicit substantive questions from case.json and task.md without injecting workflow boilerplate."""
    questions: List[Dict[str, str]] = []
    seen = set()

    def _add(q_text: str, source: str) -> None:
        clean = re.sub(r"\s+", " ", q_text.strip())
        if len(clean) < 5:
            return
        key = clean.lower()
        if key not in seen:
            seen.add(key)
            questions.append(
                {
                    "question_id": f"q{len(questions) + 1:02d}",
                    "question": clean,
                    "source": source,
                }
            )

    for key in ("questions", "focus_questions"):
        val = case_data.get(key)
        if isinstance(val, list):
            for item in val:
                if isinstance(item, str):
                    _add(item, f"case.json:{key}")
                elif isinstance(item, dict):
                    txt = item.get("question") or item.get("text") or item.get("prompt") or item.get("description")
                    if isinstance(txt, str):
                        _add(txt, f"case.json:{key}")
        elif isinstance(val, str):
            _add(val, f"case.json:{key}")

    for key in ("tasks", "prompts", "subtasks"):
        val = case_data.get(key)
        if isinstance(val, list):
            for item in val:
                txt = item if isinstance(item, str) else (
                    (item.get("question") or item.get("text") or item.get("prompt") or item.get("description"))
                    if isinstance(item, dict) else None
                )
                if isinstance(txt, str) and not _is_generic_workflow_instruction(txt):
                    if ("?" in txt) or ("？" in txt) or _SPECIFIC_CONTENT_Q_RE.match(txt.strip()):
                        _add(txt, f"case.json:{key}")
        elif isinstance(val, str) and not _is_generic_workflow_instruction(val):
            if ("?" in val) or ("？" in val):
                _add(val, f"case.json:{key}")

    # Parse explicit '?' questions or items under a dedicated Questions heading in task.md
    in_question_section = False
    for line in task_text.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        if stripped.startswith("#"):
            in_question_section = bool(_QUESTION_HEADING_RE.match(stripped))
            continue
        m_num = re.match(r"^(?:\d+[\.\)）、]|[-*•])\s+(.+)$", stripped)
        if m_num:
            body = m_num.group(1).strip()
            if ("?" in body) or ("？" in body):
                _add(body, "task.md")
            elif not _is_generic_workflow_instruction(body):
                if in_question_section or _SPECIFIC_CONTENT_Q_RE.match(body):
                    _add(body, "task.md")
        elif stripped.endswith("?") or stripped.endswith("？"):
            _add(stripped, "task.md")

    return questions


def extract_custom_fields(case_data: Dict[str, Any]) -> List[str]:
    """Extract any case-specified custom Paper Card fields."""
    fields: List[str] = []
    seen = set()
    for key in ("custom_fields", "required_note_fields", "extra_fields", "fields_to_extract"):
        val = case_data.get(key)
        if isinstance(val, list):
            for item in val:
                if isinstance(item, str) and item.strip():
                    f = item.strip()
                    if f not in seen:
                        seen.add(f)
                        fields.append(f)
                elif isinstance(item, dict) and isinstance(item.get("name"), str):
                    f = item["name"].strip()
                    if f and f not in seen:
                        seen.add(f)
                        fields.append(f)
    return fields


def run_bootstrap(
    input_dir: Optional[Path],
    work_dir: Path,
    output_dir: Path,
    case_file: Optional[Path] = None,
    task_file: Optional[Path] = None,
    explicit_sources: Sequence[Path] = (),
) -> Dict[str, Any]:
    """Execute Stage 1 bootstrap and write manifest + early non-completed result.json checkpoint."""
    ensure_dir(work_dir)
    ensure_dir(output_dir)

    resolved_case_file = case_file or (input_dir / "case.json" if input_dir else None)
    resolved_task_file = task_file or (input_dir / "task.md" if input_dir else None)

    case_data: Dict[str, Any] = {}
    case_file_present = False
    case_parse_error: Optional[str] = None
    if resolved_case_file and resolved_case_file.exists():
        case_file_present = True
        try:
            loaded = read_json(resolved_case_file)
            if isinstance(loaded, dict):
                case_data = loaded
            else:
                case_parse_error = (
                    f"Case file '{resolved_case_file.name}' must be a JSON object, got {type(loaded).__name__}."
                )
        except Exception as exc:
            case_parse_error = f"Failed to parse malformed JSON in '{resolved_case_file.name}': {exc}"

    task_text = ""
    task_file_present = False
    if resolved_task_file and resolved_task_file.exists():
        task_text = read_text_utf8(resolved_task_file)
        task_file_present = True

    source_paths = discover_source_files(input_dir, case_data, explicit_sources)

    case_id = str(case_data.get("case_id") or "").strip()
    if not case_id:
        if source_paths:
            case_id = source_paths[0].stem
        elif input_dir:
            case_id = input_dir.name
        else:
            case_id = "standalone_case"

    source_entries: List[Dict[str, Any]] = []
    for idx, sp in enumerate(source_paths, start=1):
        source_entries.append(
            {
                "doc_id": f"d{idx}" if len(source_paths) > 1 else "d1",
                "filename": sp.name,
                "path": str(sp),
                "extension": sp.suffix.lower(),
                "is_paginated": sp.suffix.lower() == ".pdf",
                "size_bytes": sp.stat().st_size,
                "sha256": sha256_file(sp),
            }
        )

    env_info = probe_environment()
    output_language = detect_output_language(case_data, task_text)
    task_questions = extract_task_questions(case_data, task_text)
    custom_fields = extract_custom_fields(case_data)
    contract_spec = extract_contract_spec(case_data)
    contract_fields = contract_spec["field_names"]
    required_contract_fields = contract_spec["required_fields"]
    optional_contract_fields = contract_spec["optional_fields"]

    # Decoupled Topic #108 states — bootstrap is NEVER 'completed'
    missing_information: List[Dict[str, str]] = []
    early_uncertainty: List[Dict[str, Any]] = []

    if case_parse_error:
        parse_status = "failed"
        case_status = "blocked"
        early_status = "failed"
        missing_information.append(
            {
                "field": "case.json",
                "reason_code": "parse_failed",
                "detail": case_parse_error,
            }
        )
        early_uncertainty.append(
            {
                "category": "malformed_case_json",
                "description": case_parse_error,
                "impact": "Cannot reliably load case_id or output_contract from malformed case.json.",
            }
        )
        if not source_entries:
            missing_information.append(
                {
                    "field": "sources",
                    "reason_code": "missing_input",
                    "detail": "No supported source documents (.pdf/.md/.txt/.html/.docx/.tex/.json) were found in input directory.",
                }
            )
    elif not source_entries:
        parse_status = "failed"
        case_status = "blocked"
        early_status = "failed"
        missing_information.append(
            {
                "field": "sources",
                "reason_code": "missing_input",
                "detail": "No supported source documents (.pdf/.md/.txt/.html/.docx/.tex/.json) were found in input directory.",
            }
        )
        early_uncertainty.append(
            {
                "category": "missing_input",
                "description": "No supported source documents (.pdf/.md/.txt/.html/.docx/.tex/.json) were found in input directory.",
                "impact": "Cannot extract paper structure or author grounded notes until source material is supplied.",
            }
        )
    else:
        parse_status = "ok"
        case_status = "partial"
        early_status = "partial"
        early_uncertainty.append(
            {
                "category": "in_progress_checkpoint",
                "description": "Early bootstrap checkpoint written before indexing, note authoring, and grounding verification.",
                "impact": "Final structured notes and verification metrics are pending subsequent workflow stages.",
            }
        )
        bootstrap_auto_fields = {"case_id", "status", "case_status", "parse_status", "sources", "uncertainty", "missing_information", "change_records"}
        literal_tokens = contract_spec["literal_tokens"]
        for req_f in required_contract_fields:
            if req_f not in bootstrap_auto_fields and req_f not in literal_tokens:
                missing_information.append(
                    {
                        "field": req_f,
                        "reason_code": "pending_authoring",
                        "detail": f"Required output_contract field '{req_f}' has not been authored/verified yet (bootstrap stage).",
                    }
                )

    manifest = {
        "schema_version": "1.1.0",
        "bootstrapped_at": utc_now_iso(),
        "case_id": case_id,
        "input_dir": str(input_dir) if input_dir else None,
        "work_dir": str(work_dir),
        "output_dir": str(output_dir),
        "case_file": str(resolved_case_file) if case_file_present else None,
        "case_parse_error": case_parse_error,
        "task_file": str(resolved_task_file) if task_file_present else None,
        "case_data": case_data,
        "task_text": task_text,
        "output_language": output_language,
        "task_questions": task_questions,
        "custom_fields": custom_fields,
        "contract_fields": contract_fields,
        "required_contract_fields": required_contract_fields,
        "optional_contract_fields": optional_contract_fields,
        "parse_status": parse_status,
        "case_status": case_status,
        "source_files": source_entries,
        "environment": env_info,
    }

    manifest_path = work_dir / "bootstrap_manifest.json"
    write_json(manifest_path, manifest)

    # Write early honest non-completed checkpoint to /app/output/result.json
    result_path = output_dir / "result.json"
    existing_result: Optional[Dict[str, Any]] = None
    if result_path.exists():
        try:
            loaded_res = read_json(result_path)
            if isinstance(loaded_res, dict):
                existing_result = loaded_res
        except Exception:
            existing_result = None

    early_result = merge_contract_result(
        case_data=case_data,
        existing_result=existing_result,
        updates={
            "case_id": case_id,
            "parse_status": parse_status,
            "case_status": case_status,
            "status": early_status,
            "sources": source_entries,
            "uncertainty": early_uncertainty,
            "missing_information": missing_information,
        },
        change_record={
            "timestamp": utc_now_iso(),
            "stage": "bootstrap",
            "action": (
                f"Bootstrap blocked by malformed case.json ({case_parse_error})"
                if case_parse_error
                else f"Discovered {len(source_entries)} source document(s) and initialized early non-completed result checkpoint."
            ),
            "artifacts": [str(manifest_path), str(result_path)],
        },
    )
    write_json(result_path, early_result)

    return {
        "case_id": case_id,
        "manifest_path": str(manifest_path),
        "result_path": str(result_path),
        "source_count": len(source_entries),
        "output_language": output_language,
        "task_questions_count": len(task_questions),
        "custom_fields": custom_fields,
        "contract_fields": contract_fields,
        "required_contract_fields": required_contract_fields,
        "optional_contract_fields": optional_contract_fields,
        "pdf_backends": env_info["pdf_backends"],
        "ocr_backends": env_info["ocr_backends"],
        "parse_status": parse_status,
        "case_status": case_status,
        "status": early_status,
        "case_parse_error": case_parse_error,
    }


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Stage 1: Case bootstrap and early checkpoint.")
    parser.add_argument("--input-dir", type=Path, default=Path("/input"), help="Input directory containing case.json, task.md, and source files.")
    parser.add_argument("--work-dir", type=Path, default=Path("/app/work"), help="Working directory.")
    parser.add_argument("--output-dir", type=Path, default=Path("/app/output"), help="Final output directory.")
    parser.add_argument("--case-file", type=Path, default=None, help="Optional explicit case.json path.")
    parser.add_argument("--task-file", type=Path, default=None, help="Optional explicit task.md path.")
    parser.add_argument("--source", type=Path, action="append", default=[], help="Optional explicit source document path(s).")
    args = parser.parse_args(argv)

    input_dir = args.input_dir if args.input_dir.exists() else None
    summary = run_bootstrap(
        input_dir=input_dir,
        work_dir=args.work_dir,
        output_dir=args.output_dir,
        case_file=args.case_file,
        task_file=args.task_file,
        explicit_sources=args.source,
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
