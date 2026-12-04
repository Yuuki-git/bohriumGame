#!/usr/bin/env python3
"""Stage 1: Case discovery, artifact classification, domain/language detection, and early partial result.json."""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse
from pathlib import Path
import re
from typing import Any

from common import (
    BINARY_CONTAINER_SUFFIXES,
    INLINE_BODY_KEYS,
    atomic_write_json,
    build_document_structure,
    build_verification,
    extract_explicit_output_filenames,
    input_parse_status,
    load_json,
    preserve_output_contract,
    probe_runtime_environment,
    read_text_resilient,
    rel_posix,
    utc_now_iso,
)

_ML_CUES = (
    "torch", "pytorch", "tensorflow", "keras", "jax", "sklearn", "scikit-learn",
    "dataloader", "argparse", "adamw", "learning_rate", "batch_size", "epochs",
    "checkpoint", "cuda", "nvidia", "transformer", "resnet", "cross_entropy",
    "深度学习", "神经网络", "学习率", "批大小", "训练集", "验证集", "测试集",
)
_WETLAB_CUES = (
    "reagent", "molarity", "mmol/l", "mol/l", "centrifug", "incubat", "pipette",
    "autoclave", "calcination", "hydrothermal", "titration", "supernatant", "pbs",
    "assay", "spectrophotometer", "xrd", "sem", "tem", "ftir", "western blot",
    "试剂", "溶液", "离心", "孵育", "水热", "煅烧", "滴定", "上清液", "缓冲液",
    "分析纯", "去离子水", "干燥箱", "马弗炉", "紫外分光", "对照组", "平行样",
)
_SIM_CUES = (
    "lammps", "gromacs", "vasp", "gaussian", "ansys", "comsol", "openfoam",
    "timestep", "thermostat", "barostat", "molecular dynamics", "monte carlo",
    "finite element", "pseudopotential", "k-point", "分子动力学", "有限元", "第一性原理",
)


_STRUCTURED_MATERIAL_NAMES = frozenset({
    "material.json",
    "primary-material.json",
    "secondary-material.json",
    "corpus-manifest.json",
    "corpus_manifest.json",
    "materials.json",
})


def _classify_file(path: Path, rel_path: str) -> str:
    name_lower = path.name.lower()
    suffix = path.suffix.lower()

    if name_lower in ("case.json", "task.md", "resources.yaml") or rel_path.endswith("environment/resources.yaml"):
        return "meta_contract"
    if name_lower in _STRUCTURED_MATERIAL_NAMES or (
        suffix == ".json" and any(k in name_lower for k in ("material", "corpus", "manifest", "passage"))
    ):
        return "structured_material"
    if suffix in (".xml", ".nxml"):
        return "jats_xml"
    if name_lower in (
        "requirements.txt", "environment.yml", "environment.yaml",
        "pyproject.toml", "dockerfile", "pipfile",
    ) or (name_lower.startswith("requirements") and suffix == ".txt"):
        return "env_spec"
    if suffix in (".py", ".r", ".jl", ".m", ".cpp", ".cu"):
        return "code"
    if suffix in (".sh", ".bash", ".zsh", ".bat", ".ps1", ".slurm") or name_lower == "makefile":
        return "cli_script"
    if suffix in (".yaml", ".yml", ".json", ".toml", ".ini", ".cfg", ".conf") or name_lower == ".env" or suffix == ".env":
        return "config"
    if suffix in (".log", ".jsonl", ".csv", ".tsv") or (
        suffix == ".txt" and any(k in name_lower for k in ("log", "stdout", "stderr", "metrics", "result"))
    ):
        return "log_or_table"
    if suffix in (".md", ".txt", ".tex", ".docx", ".pdf", ".html", ".htm"):
        return "protocol_or_doc"
    return "other"


def _detect_language(case_data: dict[str, Any], task_text: str, corpus_sample: str) -> str:
    raw_contract = case_data.get("output_contract")
    contract = raw_contract if isinstance(raw_contract, dict) else {}
    explicit = str(
        contract.get("language")
        or case_data.get("language")
        or contract.get("lang")
        or ""
    ).strip().lower()
    if explicit in ("zh", "zh-cn", "chinese", "中文"):
        return "zh"
    if explicit in ("en", "en-us", "english", "英文"):
        return "en"
    if explicit in ("bilingual", "zh-en", "双语", "中英双语"):
        return "bilingual"

    combined_prompt = f"{task_text}\n{case_data.get('title', '')}\n{case_data.get('description', '')}"
    if re.search(r"(双语|中英对照|bilingual)", combined_prompt, re.IGNORECASE):
        return "bilingual"
    if re.search(r"(用英文|英文撰写|write\s+in\s+english|english\s+manuscript)", combined_prompt, re.IGNORECASE):
        return "en"
    if re.search(r"(用中文|中文撰写|中文方法|撰写中文)", combined_prompt):
        return "zh"

    cjk_chars = len(re.findall(r"[\u4e00-\u9fff]", combined_prompt or corpus_sample[:4000]))
    latin_words = len(re.findall(r"[A-Za-z]{3,}", combined_prompt or corpus_sample[:4000]))
    if cjk_chars > 25 and cjk_chars >= latin_words * 0.35:
        return "zh"
    return "en"


def _detect_formats(case_data: dict[str, Any], task_text: str, explicit_files: list[str] | None = None) -> list[str]:
    raw_contract = case_data.get("output_contract")
    contract = raw_contract if isinstance(raw_contract, dict) else {}
    formats: list[str] = []

    raw_fmt = contract.get("format") or contract.get("formats") or case_data.get("format")
    if isinstance(raw_fmt, str):
        tokens = [t.strip().lower().lstrip(".") for t in re.split(r"[,;/\s]+", raw_fmt) if t.strip()]
    elif isinstance(raw_fmt, list):
        tokens = [str(t).strip().lower().lstrip(".") for t in raw_fmt]
    else:
        tokens = []

    for tok in tokens:
        if tok in ("md", "markdown") and "md" not in formats:
            formats.append("md")
        elif tok in ("tex", "latex") and "tex" not in formats:
            formats.append("tex")
        elif tok in ("docx", "word") and "docx" not in formats:
            formats.append("docx")

    # Inspect target filename hints in output_contract and task.md
    for fname in (explicit_files or []):
        low = fname.lower()
        for ext in ("md", "tex", "docx"):
            if low.endswith(f".{ext}") and ext not in formats:
                formats.append(ext)

    if re.search(r"\b(\.docx|word\s+document|word文档|docx格式)\b", task_text, re.IGNORECASE) and "docx" not in formats:
        formats.append("docx")
    if re.search(r"\b(\.tex|latex)\b", task_text, re.IGNORECASE) and "tex" not in formats:
        formats.append("tex")
    if not formats:
        formats.append("md")
    return formats


def _collect_inline_case_text(case_data: dict[str, Any], has_source_files: bool) -> str:
    """Gather inline text passages/protocols/materials embedded directly inside case.json."""
    chunks: list[str] = []
    skip_keys = {"case_id", "output_contract", "language", "lang", "domain", "domain_profile",
                 "format", "formats", "title", "description"}

    def _walk(obj: Any, depth: int = 0) -> None:
        if depth > 6 or len(chunks) > 80:
            return
        if isinstance(obj, str):
            if obj.strip():
                chunks.append(obj.strip()[:2000])
        elif isinstance(obj, list):
            for item in obj[:40]:
                _walk(item, depth + 1)
        elif isinstance(obj, dict):
            for k, v in obj.items():
                if depth == 0 and (k in skip_keys or (has_source_files and k not in INLINE_BODY_KEYS)):
                    continue
                _walk(v, depth + 1)

    _walk(case_data, 0)
    return "\n".join(chunks)[:12000]


def _detect_domain_profile(case_data: dict[str, Any], inventory: list[dict[str, Any]], corpus: str) -> str:
    explicit = str(case_data.get("domain_profile") or case_data.get("domain") or "").strip().lower()
    if explicit in ("computational_ml", "wet_lab_experimental", "simulation_modeling", "hybrid"):
        return explicit

    lower_corpus = corpus.lower()
    has_code = any(item["category"] == "code" for item in inventory)
    ml_hits = sum(1 for cue in _ML_CUES if cue in lower_corpus)
    wet_hits = sum(1 for cue in _WETLAB_CUES if cue in lower_corpus)
    sim_hits = sum(1 for cue in _SIM_CUES if cue in lower_corpus)

    if wet_hits >= 3 and (ml_hits >= 3 or has_code):
        return "hybrid"
    if wet_hits >= 2 and wet_hits > ml_hits and not has_code:
        return "wet_lab_experimental"
    if sim_hits >= 3 and sim_hits > ml_hits and sim_hits >= wet_hits:
        return "simulation_modeling"
    if wet_hits >= 4 and wet_hits > ml_hits * 2:
        return "wet_lab_experimental"
    return "computational_ml"


def run_bootstrap(input_dir: Path, work_dir: Path, output_dir: Path) -> dict[str, Any]:
    """Scan input directory, build manifest.json, and emit early partial result.json."""
    input_dir = input_dir.resolve()
    work_dir = work_dir.resolve()
    output_dir = output_dir.resolve()
    work_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)

    case_path = input_dir / "case.json"
    case_data: dict[str, Any] = {}
    bootstrap_warnings: list[dict[str, str]] = []
    if case_path.exists():
        try:
            case_data = load_json(case_path)
            if not isinstance(case_data, dict):
                case_data = {}
                bootstrap_warnings.append({"file": "case.json", "reason": "Expected a JSON object."})
        except Exception as exc:
            bootstrap_warnings.append({
                "file": "case.json",
                "reason": f"Malformed JSON in case.json: {exc}",
            })
    else:
        bootstrap_warnings.append({
            "file": "case.json",
            "reason": "case.json not found in input directory; using inferred defaults.",
        })

    task_path = input_dir / "task.md"
    task_text = ""
    if task_path.exists():
        decoded, _, warn = read_text_resilient(task_path)
        task_text = decoded or ""
        if warn:
            bootstrap_warnings.append({"file": "task.md", "reason": warn})

    inventory: list[dict[str, Any]] = []
    corpus_chunks: list[str] = [task_text]

    if input_dir.exists():
        all_paths = sorted(p for p in input_dir.rglob("*") if p.is_file())
    else:
        all_paths = []
        bootstrap_warnings.append({
            "file": str(input_dir),
            "reason": "Input directory does not exist.",
        })

    for file_path in all_paths:
        rel = rel_posix(file_path, input_dir)
        cat = _classify_file(file_path, rel)
        size_bytes = file_path.stat().st_size
        readable = True
        encoding_used = "binary_container"
        note = None
        line_count: int | None = None

        if file_path.suffix.lower() not in BINARY_CONTAINER_SUFFIXES:
            decoded, encoding_used, warn = read_text_resilient(file_path, max_bytes=512 * 1024)
            if decoded is None:
                readable = False
                cat = "unreadable"
                note = warn
                bootstrap_warnings.append({"file": rel, "reason": warn or "Unreadable file"})
            else:
                if not warn or "Truncated" not in warn:
                    line_count = len(decoded.splitlines())
                if warn:
                    note = warn
                if cat != "meta_contract":
                    corpus_chunks.append(decoded[:8000])

        inventory.append({
            "relative_path": rel,
            "source_path": str(file_path.resolve()),
            "category": cat,
            "size_bytes": size_bytes,
            "line_count": line_count,
            "readable": readable,
            "encoding": encoding_used,
            "note": note,
        })

    has_source_files = any(item["category"] != "meta_contract" for item in inventory)
    inline_case_txt = _collect_inline_case_text(case_data, has_source_files)
    if inline_case_txt:
        corpus_chunks.append(inline_case_txt)

    combined_corpus = "\n".join(corpus_chunks)
    case_id = str(case_data.get("case_id") or input_dir.name or "case_001")
    input_names = {f["relative_path"] for f in inventory}
    explicit_output_files = extract_explicit_output_filenames(case_data, task_text, excluded_names=input_names)
    language = _detect_language(case_data, task_text, combined_corpus)
    formats = _detect_formats(case_data, task_text, explicit_output_files)
    domain_profile = _detect_domain_profile(case_data, inventory, combined_corpus)
    runtime_env = probe_runtime_environment()
    indexed_sources = [
        f["relative_path"] for f in inventory if f["readable"] and f["category"] != "meta_contract"
    ]
    if inline_case_txt:
        indexed_sources.append("case.json")
    if not has_source_files and task_text.strip():
        indexed_sources.append("task.md")
    parse_status = input_parse_status(bool(indexed_sources), bootstrap_warnings)
    case_status = "partial" if parse_status != "failed" else "blocked"
    missing_information = [f"{item['file']}: {item['reason']}" for item in bootstrap_warnings]
    if not indexed_sources:
        missing_information.append("No readable source materials or inline material were available.")

    manifest = {
        "schema_version": "1.0.0",
        "generated_at": utc_now_iso(),
        "case_id": case_id,
        "parse_status": parse_status,
        "input_dir": str(input_dir),
        "domain_profile": domain_profile,
        "language": language,
        "requested_formats": formats,
        "explicit_output_filenames": explicit_output_files,
        "case_metadata": case_data,
        "task_instructions": task_text,
        "runtime_environment": runtime_env,
        "files": inventory,
        "bootstrap_warnings": bootstrap_warnings,
    }
    atomic_write_json(work_dir / "manifest.json", manifest)

    # Save immediate honest partial result.json checkpoint under output_dir
    partial_result = preserve_output_contract(
        case_data,
        {
            "case_id": case_id,
            "status": case_status,
            "case_status": case_status,
            "parse_status": parse_status,
            "missing_information": missing_information,
            "document_structure": build_document_structure(indexed_sources),
            "verification": build_verification(),
            "summary": (
                "Stage 1 bootstrap completed: inventoried input files and initialized workspace. "
                "Fact extraction, 6-pillar authoring, and verification pending."
            ),
            "deliverables": [],
            "sources_and_provenance": {
                "input_files_read": indexed_sources,
                "total_extracted_facts": 0,
                "ledger_path": "",
            },
            "uncertainty": bootstrap_warnings,
            "manual_review_items": bootstrap_warnings,
            "uncertainties_and_gaps": bootstrap_warnings,
            "conflicts": [],
            "change_records": [
                {
                    "timestamp": utc_now_iso(),
                    "stage": "bootstrap",
                    "detail": f"Detected domain='{domain_profile}', language='{language}', formats={formats}.",
                }
            ],
            "audit_summary": {"passed": False, "stage": "bootstrap_partial_checkpoint"},
            "audit_passed": False,
        },
    )
    atomic_write_json(output_dir / "result.json", partial_result)
    return manifest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Bootstrap Methods & Experiments case workspace.")
    parser.add_argument("--input-dir", required=True, type=Path, help="Input case directory (/input)")
    parser.add_argument("--work-dir", required=True, type=Path, help="Working directory (/app/work)")
    parser.add_argument("--output-dir", required=True, type=Path, help="Output directory (/app/output)")
    args = parser.parse_args(argv)

    manifest = run_bootstrap(args.input_dir, args.work_dir, args.output_dir)
    print(
        f"[bootstrap] case_id={manifest['case_id']} domain={manifest['domain_profile']} "
        f"lang={manifest['language']} formats={manifest['requested_formats']} "
        f"files={len(manifest['files'])}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
