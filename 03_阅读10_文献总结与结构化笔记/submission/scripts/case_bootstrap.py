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
    discover_requested_output_files,
    ensure_dir,
    extract_contract_defaults,
    merge_contract_result,
    probe_environment,
    read_json,
    read_text_utf8,
    sha256_file,
    utc_now_iso,
    write_json,
)

RESERVED_INPUT_NAMES = {"case.json", "task.md", "prompt.md", "instructions.md", "result.json"}


def _is_pure_manifest_json(path: Path, all_discovered: set) -> bool:
    """Return True if path is a pointer-only manifest JSON whose target material files are already discovered."""
    if path.suffix.lower() != ".json":
        return False
    other_files = {p for p in all_discovered if p != path}
    if not other_files:
        return False
    try:
        data = read_json(path)
    except Exception:
        return False
    if not isinstance(data, dict):
        return False
    content_keys = (
        "paragraphs", "blocks", "text", "full_text", "content", "body", "sections",
        "passage", "manuscript", "source_text", "document_text",
    )
    for tk in content_keys:
        val = data.get(tk)
        if isinstance(val, str) and len(val.strip()) >= 20:
            return False
        if isinstance(val, list) and len(val) > 0:
            return False
    for list_key in ("documents", "materials", "files", "sources", "entries"):
        lst = data.get(list_key)
        if isinstance(lst, list):
            for item in lst:
                if isinstance(item, dict) and any(
                    (isinstance(item.get(ck), str) and len(item[ck].strip()) >= 20)
                    or (isinstance(item.get(ck), list) and len(item[ck]) > 0)
                    for ck in content_keys
                ):
                    return False

    ref_paths: List[Path] = []
    _collect_paths_from_obj(data, path.parent, ref_paths)
    if any(rp in other_files for rp in ref_paths):
        return True
    if path.name.lower() == "corpus-manifest.json":
        return True
    non_json_others = {p for p in other_files if p.suffix.lower() != ".json"}
    if isinstance(data.get("documents"), list) and non_json_others:
        return True
    return False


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
            # Avoid descending into output_contract defaults
            if k in {"output_contract"}:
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
        if rp.name.lower() in RESERVED_INPUT_NAMES:
            return
        if rp.suffix.lower() not in SUPPORTED_DOC_EXTENSIONS:
            return
        seen.add(rp)
        ordered.append(rp)

    for p in explicit_sources:
        _add(p)

    if input_dir and input_dir.exists():
        # Priority 1: files explicitly referenced inside case.json & corpus-manifest.json
        referenced: List[Path] = []
        _collect_paths_from_obj(case_data, input_dir, referenced)
        for mf_name in ("corpus-manifest.json", "material.json", "primary-material.json", "secondary-material.json"):
            mf_path = input_dir / mf_name
            if mf_path.is_file():
                try:
                    _collect_paths_from_obj(read_json(mf_path), mf_path.parent, referenced)
                except Exception:
                    pass
        for p in referenced:
            _add(p)

        # Priority 2: recursive scan of input_dir sorted deterministically
        all_candidates = sorted(
            (p for p in input_dir.rglob("*") if p.is_file()),
            key=lambda x: (0 if x.suffix.lower() == ".pdf" else (1 if x.suffix.lower() in {".xml", ".nxml"} else 2), str(x).lower()),
        )
        for p in all_candidates:
            _add(p)

    # Filter out pure pointer-only manifest JSONs when their target material files (incl. pure-JSON corpora) are already included
    if len(ordered) > 1:
        all_discovered = set(ordered)
        filtered = [p for p in ordered if not _is_pure_manifest_json(p, all_discovered)]
        if filtered:
            ordered = filtered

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
    """Extract explicit questions or requirements from case.json and task.md."""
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

    for key in ("questions", "focus_questions", "tasks", "prompts", "subtasks"):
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

    # Parse numbered questions or explicit '?' lines in task.md
    for line in task_text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        m_num = re.match(r"^(?:\d+[\.\)）、]|[-*•])\s+(.+)$", stripped)
        if m_num:
            body = m_num.group(1).strip()
            if ("?" in body) or ("？" in body) or any(
                kw in body.lower()
                for kw in ("summarize", "extract", "identify", "compare", "list", "explain", "verify", "总结", "提取", "梳理", "核验", "列出", "对比", "回答", "分析")
            ):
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
    """Execute Stage 1 bootstrap and write manifest + early partial result.json."""
    ensure_dir(work_dir)
    ensure_dir(output_dir)

    resolved_case_file = case_file or (input_dir / "case.json" if input_dir else None)
    resolved_task_file = task_file or (input_dir / "task.md" if input_dir else None)

    case_data: Dict[str, Any] = {}
    case_file_present = False
    case_load_error: Optional[str] = None
    if resolved_case_file and resolved_case_file.exists():
        try:
            loaded = read_json(resolved_case_file)
            if isinstance(loaded, dict):
                case_data = loaded
                case_file_present = True
            else:
                case_load_error = (
                    f"case.json ('{resolved_case_file.name}') parsed as {type(loaded).__name__} "
                    f"instead of a JSON object; falling back to empty case metadata."
                )
        except Exception as exc:
            case_load_error = (
                f"Failed to parse case.json ('{resolved_case_file.name}'): {exc}; "
                f"falling back to empty case metadata."
            )

    task_text = ""
    task_file_present = False
    if resolved_task_file and resolved_task_file.exists():
        task_text = read_text_utf8(resolved_task_file)
        task_file_present = True

    source_paths = discover_source_files(input_dir, case_data, explicit_sources)

    # Fallback: materialize inline text/paragraphs from case.json if no external document files exist
    if not source_paths and isinstance(case_data, dict):
        inline_keys = ("passage", "source_text", "document_text", "manuscript", "full_text", "text", "content", "body", "paragraphs", "sections")
        inline_obj: Dict[str, Any] = {}
        for ik in inline_keys:
            val = case_data.get(ik)
            if isinstance(val, str) and len(val.strip()) >= 30:
                inline_obj[ik] = val
            elif isinstance(val, list) and len(val) > 0:
                inline_obj[ik] = val
        if inline_obj:
            if case_data.get("title"):
                inline_obj["title"] = case_data["title"]
            if case_data.get("authors"):
                inline_obj["authors"] = case_data["authors"]
            if case_data.get("abstract"):
                inline_obj["abstract"] = case_data["abstract"]
            inline_obj["_inline_case_source"] = True
            inline_path = work_dir / "inline_case_source.json"
            write_json(inline_path, inline_obj)
            source_paths = [inline_path]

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
                "size_bytes": sp.stat().st_size,
                "sha256": sha256_file(sp),
            }
        )

    env_info = probe_environment()
    output_language = detect_output_language(case_data, task_text)
    task_questions = extract_task_questions(case_data, task_text)
    custom_fields = extract_custom_fields(case_data)
    _, contract_fields = extract_contract_defaults(case_data)
    requested_output_files = discover_requested_output_files(case_data, task_text)

    manifest = {
        "schema_version": "1.1.0",
        "bootstrapped_at": utc_now_iso(),
        "case_id": case_id,
        "input_dir": str(input_dir) if input_dir else None,
        "work_dir": str(work_dir),
        "output_dir": str(output_dir),
        "case_file": str(resolved_case_file) if case_file_present else None,
        "case_load_error": case_load_error,
        "task_file": str(resolved_task_file) if task_file_present else None,
        "case_data": case_data,
        "task_text": task_text,
        "output_language": output_language,
        "task_questions": task_questions,
        "custom_fields": custom_fields,
        "contract_fields": contract_fields,
        "requested_output_files": requested_output_files,
        "source_files": source_entries,
        "environment": env_info,
    }

    manifest_path = work_dir / "bootstrap_manifest.json"
    write_json(manifest_path, manifest)

    # Write early honest partial checkpoint to /app/output/result.json
    result_path = output_dir / "result.json"
    existing_result = None
    if result_path.exists():
        try:
            loaded_prev = read_json(result_path)
            if isinstance(loaded_prev, dict):
                existing_result = loaded_prev
        except Exception:
            existing_result = None

    if not source_entries:
        early_status = "failed"
        early_uncertainty = [
            {
                "category": "missing_input",
                "description": "No supported source documents (.pdf/.xml/.nxml/.md/.txt/.html/.docx/.tex/.json) were found in input directory.",
                "impact": "Cannot extract paper structure or author grounded notes until source material is supplied.",
            }
        ]
    else:
        early_status = "partial"
        early_uncertainty = [
            {
                "category": "in_progress_checkpoint",
                "description": "Early bootstrap checkpoint written before indexing, note authoring, and grounding verification.",
                "impact": "Final structured notes and verification metrics are pending subsequent workflow stages.",
            }
        ]
    if case_load_error:
        early_uncertainty.append(
            {
                "category": "corrupt_case_json",
                "description": case_load_error,
                "impact": "Could not load output_contract or task metadata from case.json; continuing with discovered source documents and task.md.",
            }
        )

    early_result = merge_contract_result(
        case_data=case_data,
        existing_result=existing_result,
        updates={
            "case_id": case_id,
            "status": early_status,
            "sources": source_entries,
            "uncertainty": early_uncertainty,
        },
        change_record={
            "timestamp": utc_now_iso(),
            "stage": "bootstrap",
            "action": f"Discovered {len(source_entries)} source document(s) and initialized early honest result checkpoint.",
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
        "pdf_backends": env_info["pdf_backends"],
        "ocr_backends": env_info["ocr_backends"],
        "status": early_status,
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
