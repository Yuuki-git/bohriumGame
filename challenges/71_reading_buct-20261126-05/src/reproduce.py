#!/usr/bin/env python3
"""Build a local draft/coverage record for the supplied short Methods sentence.

This is a deterministic, offline helper. It does not submit to or emulate an
official benchmark runtime, judge a translation, assign a score, or generate a
native execution trace.
"""

from __future__ import annotations

import argparse
import json
import platform
import re
import sys
from pathlib import Path
from typing import Any

CHALLENGE_ID = "buct-20261126-05"
SOURCE_PROVENANCE = "_guides/buct-20261126-05/guide.md and meta.json"
SOURCE_SENTENCE = (
    "Samples were lyophilized for 48 h and then redissolved in 0.1 M PBS "
    "(pH 7.4). Spectra were acquired on a Bruker Avance III 600 MHz "
    "spectrometer at 298 K, with 64 scans per sample."
)
LOCAL_DRAFT_ZH = (
    "样品被冻干 48 h，随后被重新溶解于 0.1 M PBS（pH 7.4）中。"
    "光谱在 298 K 下使用 Bruker Avance III 600 MHz 光谱仪进行采集；"
    "每个样品均进行 64 次扫描。"
)

# This guard is finite and documented as a diagnostic, not a complete
# open-vocabulary detector of unsupported procedures.
SELECTED_EXTRA_PROCEDURE_MARKERS = (
    "离心", "过滤", "涡旋", "超声", "孵育", "洗涤", "清洗", "搅拌",
    "加热", "称重", "抽提", "萃取", "透析", "浓缩", "混合", "振荡",
)
SELECTED_HUMAN_AGENT_MARKERS = (
    "研究人员", "实验人员", "实验者", "操作人员", "操作者", "我们", "作者",
)


def _normalize(text: str) -> str:
    """Normalize spacing and common full-width punctuation for rule checks."""
    return (
        text.replace("　", " ")
        .replace("（", "(")
        .replace("）", ")")
        .replace("＝", "=")
    )


def _near(first: re.Match[str] | None, second: re.Match[str] | None, limit: int) -> bool:
    return first is not None and second is not None and abs(first.start() - second.start()) <= limit


def audit_translation(text: str) -> dict[str, Any]:
    """Check required source facts with transparent, clause-local heuristics.

    The rules pair quantities with nearby concepts, enforce the reported step
    order, and test selected voice/agency cues. Passing is not a guarantee of
    general translation correctness or an official benchmark judgment.
    """
    if not isinstance(text, str):
        raise TypeError("translation must be a string")

    normalized = _normalize(text)
    sentences = [part.strip() for part in re.split(r"[。！？!?]+", normalized) if part.strip()]
    prep = sentences[0] if sentences else ""
    measurement = sentences[1] if len(sentences) > 1 else ""

    sample = re.search(r"样品|样本", prep)
    lyophilize = re.search(r"冻干|冷冻干燥", prep)
    duration = re.search(r"48\s*(?:h(?![A-Za-z])|小时)", prep, re.IGNORECASE)
    redissolve = re.search(r"重新溶解|再次溶解|再溶解|复溶", prep)
    pbs = re.search(r"PBS", prep, re.IGNORECASE)
    concentration = re.search(r"0\.1\s*M(?![A-Za-z])", prep, re.IGNORECASE)
    ph = re.search(r"pH\s*=?\s*7\.4\b", prep, re.IGNORECASE)

    sequence_text = ""
    if lyophilize and redissolve and lyophilize.end() <= redissolve.start():
        sequence_text = prep[lyophilize.end() : redissolve.start()]
    sequence_marker = re.search(
        r"随后|然后|之后|过后|后(?=[，,\s]*再)|后(?=[，,\s]*$)|，\s*再",
        sequence_text,
    )
    ordered_preparation = bool(
        sample
        and lyophilize
        and redissolve
        and sample.start() < lyophilize.start()
        and lyophilize.start() < redissolve.start()
        and sequence_marker
    )

    pbs_relation = False
    if redissolve and pbs and concentration and ph:
        dissolving_context = prep[redissolve.start() : pbs.end()]
        has_solvent_relation = bool(re.search(r"于|在|入|到", dissolving_context))
        pbs_relation = (
            redissolve.start() < pbs.start()
            and pbs.start() - redissolve.start() <= 70
            and _near(pbs, concentration, 28)
            and _near(pbs, ph, 38)
            and has_solvent_relation
        )

    sample_passive = bool(
        re.search(r"(?:样品|样本).{0,12}(?:被|经).{0,10}(?:冻干|冷冻干燥)", prep)
    )
    explicit_redissolve_passive = bool(
        re.search(r"(?:被|经).{0,10}(?:重新|再次|再)?(?:溶解|复溶)", prep)
    )
    # A topicalized sample can carry passive/agentless continuity through the
    # coordinated subsequent step only when the source order is explicit.
    continued_patient_topic = bool(sample_passive and sequence_marker and ordered_preparation)
    redissolve_passive = explicit_redissolve_passive or continued_patient_topic

    spectra = re.search(r"光谱|谱图", measurement)
    acquisition = re.search(r"采集|获取", measurement)
    passive_acquisition = bool(
        spectra
        and acquisition
        and spectra.start() < acquisition.start()
        and acquisition.start() - spectra.end() <= 70
        and re.search(
            r"(?:光谱|谱图).{0,70}(?:进行采集|被.{0,12}采集|采集|获取)",
            measurement,
        )
    )

    model = re.search(r"Bruker\s+Avance\s+III", measurement, re.IGNORECASE)
    frequency = re.search(r"600\s*MHz(?![A-Za-z])", measurement, re.IGNORECASE)
    instrument_type = re.search(r"光谱仪|波谱仪|spectrometer", measurement, re.IGNORECASE)
    instrument_and_frequency = bool(
        model and frequency and instrument_type and _near(model, frequency, 38)
    )
    temperature = re.search(r"298\s*(?:K(?![A-Za-z])|开尔文)", measurement, re.IGNORECASE)

    scan_count = re.search(
        r"64\s*(?:次\s*(?:扫描|遍)|scans?|遍)|扫描次数.{0,10}64\s*次",
        measurement,
        re.IGNORECASE,
    )
    per_sample = re.search(
        r"每(?:个|份)\s*样品|各(?:个|份)\s*样品|per\s+sample|each\s+sample",
        measurement,
        re.IGNORECASE,
    )
    scans_per_sample = bool(scan_count and per_sample and _near(scan_count, per_sample, 48))

    no_named_human_agent = not any(marker in normalized for marker in SELECTED_HUMAN_AGENT_MARKERS)
    extra_procedure_markers = [
        marker for marker in SELECTED_EXTRA_PROCEDURE_MARKERS if marker in normalized
    ]
    no_selected_extra_procedure = not extra_procedure_markers
    passive_semantics = bool(
        sample_passive
        and redissolve_passive
        and passive_acquisition
        and no_named_human_agent
    )

    checks = {
        "sample_and_lyophilization": bool(sample and lyophilize and sample.start() < lyophilize.start()),
        "lyophilized_for_48_hours": bool(lyophilize and duration and 0 <= duration.start() - lyophilize.end() <= 20),
        "redissolved_after_lyophilization": ordered_preparation,
        "redissolved_in_0.1_M_PBS": pbs_relation,
        "PBS_at_pH_7.4": bool(pbs and ph and _near(pbs, ph, 38)),
        "spectra_acquired": bool(spectra and acquisition and spectra.start() < acquisition.start()),
        "Bruker_Avance_III_600_MHz_spectrometer": instrument_and_frequency,
        "acquisition_at_298_K": temperature is not None,
        "64_scans_per_sample": scans_per_sample,
        "passive_voice_semantics_and_unspecified_human_agency_preserved": passive_semantics,
        "no_selected_unsupported_procedure_added": no_selected_extra_procedure,
    }
    return {
        "status": "passed" if all(checks.values()) else "failed",
        "checks": {name: "pass" if passed else "fail" for name, passed in checks.items()},
        "selected_extra_procedure_markers_found": extra_procedure_markers,
        "selected_human_agent_markers_found": [
            marker for marker in SELECTED_HUMAN_AGENT_MARKERS if marker in normalized
        ],
        "method": (
            "Deterministic offline lexical/structural checklist: Chinese and English aliases, "
            "quantity-to-concept proximity, clause locality, operation ordering, passive/agentless "
            "voice cues, and a finite selected-marker guard. This is not a full semantic judge."
        ),
        "limitations": [
            "A passing checklist is not proof of general Chinese semantic equivalence.",
            "The selected extra-procedure and human-agent marker lists are finite and cannot detect every possible unsupported addition.",
            "The source facts and draft were also reviewed directly; no official judge, runtime, or score is represented.",
        ],
    }


def build_result() -> dict[str, Any]:
    audit = audit_translation(LOCAL_DRAFT_ZH)
    return {
        "result_schema": "buct-local-translation-draft/v1",
        "challenge_id": CHALLENGE_ID,
        "status": "local_draft_only",
        "source": {
            "sentence": SOURCE_SENTENCE,
            "provenance": SOURCE_PROVENANCE,
        },
        "draft_answer_zh": LOCAL_DRAFT_ZH,
        "local_check": audit,
        "official_runtime_case_claimed": False,
        "official_judgment_claimed": False,
        "score": None,
        "native_trace_generated": False,
        "note": "This result is grounded only in the supplied local source sentence; it is not an official runtime answer or judged/scored result.",
    }


def _characterization(result: dict[str, Any]) -> dict[str, Any]:
    return {
        "schema_version": "local-characterization/1.0",
        "challenge_id": CHALLENGE_ID,
        "status": "local_draft_only",
        "source_provenance": SOURCE_PROVENANCE,
        "local_draft_validation_status": result["local_check"]["status"],
        "validation_scope": result["local_check"]["method"],
        "python_version": platform.python_version(),
        "external_sources_or_network_used": False,
        "official_runtime_case_claimed": False,
        "official_judgment_claimed": False,
        "score": None,
        "trace": {
            "path": None,
            "status": "not_generated",
            "reason": "No genuine native agent/harness trace or official trace schema is available; no trace was fabricated.",
        },
    }


def _write_local_outputs(result: dict[str, Any]) -> None:
    package_root = Path(__file__).resolve().parents[1]
    results_dir = package_root / "execution" / "results"
    results_dir.mkdir(parents=True, exist_ok=True)
    (results_dir / "local_draft_result.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    (package_root / "characterization.json").write_text(
        json.dumps(_characterization(result), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    local_status = result["local_check"]["status"]
    run_log = (
        "LOCAL DRAFT VALIDATION — NOT AN OFFICIAL BENCHMARK RUNTIME\n\n"
        f"Challenge: {CHALLENGE_ID}\n"
        "Invocation: PYTHONDONTWRITEBYTECODE=1 python -u -B src/reproduce.py --write-results\n"
        f"Local checklist status: {local_status}\n"
        f"Source: {SOURCE_PROVENANCE}\n"
        "Official runtime case: not claimed\n"
        "Official judgment or score: not claimed\n"
        "Native trace: not generated; trace/trace.jsonl intentionally absent\n"
    )
    (package_root / "execution" / "run.log").write_text(run_log, encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Emit a clearly labeled local draft/check; never an official runtime or score."
    )
    parser.add_argument(
        "--write-results",
        action="store_true",
        help="write the local result, characterization, and run log within this package",
    )
    args = parser.parse_args(argv)
    result = build_result()
    if args.write_results:
        _write_local_outputs(result)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["local_check"]["status"] == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
