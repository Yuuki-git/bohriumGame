#!/usr/bin/env python3
"""Create and validate a local draft translation from the public challenge text.

This is a local helper, not an official benchmark runtime, scorer, or ARM client.
It uses only Python's standard library and performs no network access.
"""
from __future__ import annotations

import argparse
import json
import platform
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

CHALLENGE_ID = "buct-20261126-04"
ROOT = Path(__file__).resolve().parents[1]
RESULT_PATH = ROOT / "execution" / "results" / "translation.json"
RUN_LOG_PATH = ROOT / "execution" / "run.log"
CHARACTERIZATION_PATH = ROOT / "characterization.json"
MANIFEST_PATH = ROOT / "arm_manifest.json"
TRACE_PATH = ROOT / "trace" / "trace.jsonl"

SOURCE_TEXT = (
    "We report a 12-week randomized trial of 240 participants receiving 5 mg/day "
    "of compound X. The primary endpoint, LDL-C reduction, reached 18.4% versus "
    "6.1% in placebo (p<0.001). Adverse events occurred in 9.2% of the treatment arm."
)

TRANSLATION_ZH = (
    "我们报告了一项为期12-week的随机试验，共有240名参与者接受5 mg/day的化合物X治疗。"
    "主要终点LDL-C降低幅度在治疗组为18.4%，安慰剂组为6.1%（p<0.001）。"
    "治疗组中有9.2%发生不良事件。"
)

EXACT_NUMERIC_STRINGS = (
    "12-week",
    "240",
    "5 mg/day",
    "18.4%",
    "6.1%",
    "p<0.001",
    "9.2%",
)

SCOPE_NOTE = (
    "原文只报告治疗组不良事件比例为9.2%，没有给出安慰剂组不良事件比例；"
    "译文未补入安慰剂组不良事件数据。"
)

SOURCE_PATHS = [
    "_guides/buct-20261126-04/guide.md",
    "_guides/buct-20261126-04/meta.json",
]
REQUESTED_ARTIFACTS = [
    "arm_manifest.json",
    "README.md",
    "src/reproduce.py",
    "execution/run.log",
    "execution/results/",
    "characterization.json",
    "trace/trace.jsonl",
]


def build_result() -> dict[str, Any]:
    """Return a stable, source-grounded local candidate translation record."""
    return {
        "schema_version": "local-translation-result/1.0",
        "challenge_id": CHALLENGE_ID,
        "record_kind": "local_draft_translation",
        "official_runtime_case": False,
        "judged_or_scored": False,
        "score": None,
        "source": {
            "text": SOURCE_TEXT,
            "provenance": SOURCE_PATHS,
            "status": "copied_verbatim_from_public_challenge_guide_and_metadata",
        },
        "candidate_translation_zh": TRANSLATION_ZH,
        "terminology": {
            "compound X": "化合物X",
            "LDL-C": "LDL-C",
            "placebo": "安慰剂",
            "adverse events": "不良事件",
        },
        "fidelity": {
            "exact_numeric_strings": list(EXACT_NUMERIC_STRINGS),
            "all_exact_numeric_strings_present_once": True,
            "no_external_sources_used": True,
            "scope_note": SCOPE_NOTE,
        },
        "provenance_notice": (
            "This is a local draft answer grounded only in the sentence supplied in the public guide/meta; "
            "it is not a separate official runtime case or a judged/scored result."
        ),
    }


def validate_result(result: Any) -> None:
    """Raise ValueError unless result matches source and fidelity constraints."""
    issues: list[str] = []
    if not isinstance(result, dict):
        raise ValueError("result_must_be_a_JSON_object")
    source = result.get("source")
    if not isinstance(source, dict) or source.get("text") != SOURCE_TEXT:
        issues.append("source_sentence_not_verbatim")
    if not isinstance(source, dict) or source.get("provenance") != SOURCE_PATHS:
        issues.append("source_provenance_mismatch")
    translation = result.get("candidate_translation_zh")
    if not isinstance(translation, str):
        issues.append("candidate_translation_missing")
        translation = ""
    for token in EXACT_NUMERIC_STRINGS:
        if translation.count(token) != 1:
            issues.append(f"numeric_string_not_preserved_once:{token}")
    if translation != TRANSLATION_ZH:
        issues.append("candidate_translation_differs_from_reviewed_local_draft")
    if result.get("record_kind") != "local_draft_translation":
        issues.append("record_kind_must_be_local_draft_translation")
    if result.get("official_runtime_case") is not False:
        issues.append("must_not_claim_official_runtime_case")
    if result.get("judged_or_scored") is not False or result.get("score") is not None:
        issues.append("must_not_claim_judgment_or_score")
    fidelity = result.get("fidelity")
    if not isinstance(fidelity, dict):
        issues.append("fidelity_record_missing")
    else:
        if fidelity.get("exact_numeric_strings") != list(EXACT_NUMERIC_STRINGS):
            issues.append("fidelity_numeric_string_list_mismatch")
        if fidelity.get("all_exact_numeric_strings_present_once") is not True:
            issues.append("numeric_string_check_not_marked_passed")
        if fidelity.get("no_external_sources_used") is not True:
            issues.append("external_source_policy_mismatch")
        if fidelity.get("scope_note") != SCOPE_NOTE:
            issues.append("placebo_adverse_event_scope_note_mismatch")
    if issues:
        raise ValueError("; ".join(issues))


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def write_local_run_records(result: dict[str, Any], run_id: str, started: str, command: list[str]) -> None:
    """Record this actual local invocation; these records are not native traces."""
    relative_result = RESULT_PATH.relative_to(ROOT).as_posix()
    events = [
        {
            "trace_schema": "local-translation-run/v1",
            "run_id": run_id,
            "sequence": 1,
            "timestamp": started,
            "event": "run_started",
            "data": {"command": command, "official_native_trace": False},
        },
        {
            "trace_schema": "local-translation-run/v1",
            "run_id": run_id,
            "sequence": 2,
            "timestamp": utc_now(),
            "event": "result_validated_and_written",
            "data": {
                "result_path": relative_result,
                "exact_numeric_strings_preserved": list(EXACT_NUMERIC_STRINGS),
                "score": None,
                "official_native_trace": False,
            },
        },
        {
            "trace_schema": "local-translation-run/v1",
            "run_id": run_id,
            "sequence": 3,
            "timestamp": utc_now(),
            "event": "run_finished",
            "data": {
                "status": "local_draft_written",
                "judged_or_scored": False,
                "official_native_trace": False,
            },
        },
    ]
    TRACE_PATH.parent.mkdir(parents=True, exist_ok=True)
    TRACE_PATH.write_text(
        "".join(json.dumps(event, ensure_ascii=False, sort_keys=True) + "\n" for event in events),
        encoding="utf-8",
    )

    RUN_LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    RUN_LOG_PATH.write_text(
        "LOCAL TRANSLATION REPRODUCTION — NOT AN OFFICIAL BENCHMARK/ARM RUN\n"
        f"challenge_id={CHALLENGE_ID}\n"
        f"run_id={run_id}\n"
        f"started_utc={started}\n"
        f"command={json.dumps(command, ensure_ascii=False)}\n"
        f"result={relative_result}\n"
        "validation=passed\n"
        "case_status=local_draft_only\n"
        "score=not_evaluated\n"
        "native_trace=not_generated\n"
        "trace_file=trace/trace.jsonl (local runner events only; not a native/official trace)\n",
        encoding="utf-8",
    )

    CHARACTERIZATION_PATH.write_text(
        json.dumps(
            {
                "schema_version": "local-characterization/1.0",
                "challenge_id": CHALLENGE_ID,
                "status": "local_draft_prepared_not_official",
                "runtime_execution": "local_helper_invocation_only",
                "source": {"text_available_in_public_guide_and_meta": True, "external_sources_used": False},
                "translation_validation": "passed_exact_numeric_strings_and_local_scope_rules",
                "placebo_adverse_event_rate": "not_reported_in_source_not_added",
                "official_runtime_case": False,
                "judged_or_scored": False,
                "score": None,
                "native_trace": {"status": "not_generated", "reason": "No official harness session was run."},
                "local_event_log": {"path": "trace/trace.jsonl", "schema": "local-translation-run/v1", "official": False},
            },
            ensure_ascii=False,
            indent=2,
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )

    MANIFEST_PATH.write_text(
        json.dumps(
            {
                "manifest_kind": "local_reproduction_manifest",
                "schema_version": "local-manifest/1.0",
                "challenge_id": CHALLENGE_ID,
                "task_source": SOURCE_PATHS,
                "deliverable_kind": "local translation reproduction package; not a Skill or official platform submission",
                "platform_arm_schema_status": "no_official_schema_found_in_inspected_local_repository_docs_or_tooling",
                "platform_native_compatibility": "unverified_and_not_claimed",
                "requested_artifacts_from_metadata": REQUESTED_ARTIFACTS,
                "runtime_status": "local_helper_invoked",
                "runtime_input": "public challenge sentence embedded verbatim in source and result",
                "generated_outputs": [
                    "execution/results/translation.json",
                    "execution/run.log",
                    "characterization.json",
                    "trace/trace.jsonl",
                ],
                "trace_status": "local_events_only_not_an_official_or_native_harness_trace",
                "official_runtime_case": False,
                "judged_or_scored": False,
                "score": None,
                "self_hash_policy": "excluded_by_design",
            },
            ensure_ascii=False,
            indent=2,
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Write or validate a local draft translation from the public challenge sentence."
    )
    parser.add_argument(
        "--validate",
        action="store_true",
        help="validate execution/results/translation.json without writing run records",
    )
    args = parser.parse_args(argv)
    if args.validate:
        if not RESULT_PATH.is_file():
            parser.error(f"result file not found: {RESULT_PATH}")
        try:
            loaded = json.loads(RESULT_PATH.read_text(encoding="utf-8"))
            validate_result(loaded)
        except (OSError, json.JSONDecodeError, ValueError) as exc:
            print(f"Validation failed: {type(exc).__name__}: {exc}", file=sys.stderr)
            return 1
        print(json.dumps({"validation": "passed", "result": RESULT_PATH.as_posix(), "score": None}))
        return 0

    result = build_result()
    try:
        validate_result(result)
        write_json(RESULT_PATH, result)
        started = utc_now()
        run_id = uuid.uuid4().hex
        write_local_run_records(result, run_id, started, [sys.executable, *sys.argv])
    except (OSError, ValueError) as exc:
        print(f"Local reproduction failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    print(
        json.dumps(
            {
                "status": "local_draft_written",
                "result": RESULT_PATH.as_posix(),
                "validation": "passed",
                "official_runtime_case": False,
                "judged_or_scored": False,
                "score": None,
            },
            ensure_ascii=False,
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
