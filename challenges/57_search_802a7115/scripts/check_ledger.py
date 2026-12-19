#!/usr/bin/env python3
"""Offline structural checks for the bilingual evidence ledger; not a source validator."""

import argparse
import csv
import json
import sys
from pathlib import Path

REQUIRED_COLUMNS = {
    "question_id", "question_language", "question_exact",
    "question_counterpart_language", "question_counterpart_exact",
    "counterpart_provenance", "work_id", "view_id", "source_locator",
    "source_or_publisher_as_shown", "doi_printed", "version_as_shown",
    "author_attribution_as_shown", "translator_attribution_as_shown",
    "body_class", "body_language", "body_language_confidence",
    "abstract_language", "content_present", "body_passage_exact",
    "body_passage_language", "body_passage_locator", "evidence_view_type",
    "evidence_alignment", "relevance_decision", "duplicate_of_view_id",
    "duplicate_comparison_method", "limitations_or_conflicts",
}
LANGUAGES = {"pt", "en"}
CONFIDENCE = {"high", "medium", "low", "not_assessed"}
BODY_CLASSES = {
    "original_full_body", "publisher_full_translation", "english_abstract_only",
    "exact_duplicate", "partial_or_metadata_only", "unresolved",
    "translation_unverified",
}
ALIGNMENTS = {
    "supported_by_full_body", "abstract_only_support", "metadata_only",
    "uncertain_match", "not_supported",
}
EXPLICIT_UNKNOWN = {"not stated", "unavailable", "unknown", "not observed", "not applicable", "n/a"}


def _present(value):
    return bool((value or "").strip())


def _explicit(value):
    return _present(value) and (value or "").strip().lower() in EXPLICIT_UNKNOWN


def validate_ledger(path):
    """Return a list of structural errors. An empty header-only template is valid."""
    errors = []
    try:
        with Path(path).open("r", encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle)
            columns = reader.fieldnames or []
            if not columns:
                return ["CSV has no header row"]
            missing = sorted(REQUIRED_COLUMNS - set(columns))
            if missing:
                errors.append("Missing required columns: " + ", ".join(missing))
                return errors
            rows = list(reader)
    except (OSError, UnicodeError, csv.Error) as exc:
        return [f"Cannot read ledger CSV: {type(exc).__name__}: {exc}"]

    view_work = {}
    view_source = {}
    for index, row in enumerate(rows, start=2):
        prefix = f"row {index}"
        if None in row:
            errors.append(f"{prefix}: more values than header columns")
            continue
        for key in ("question_id", "question_exact", "work_id", "view_id", "source_locator"):
            if not _present(row.get(key)):
                errors.append(f"{prefix}: {key} is required")
        for key in ("source_or_publisher_as_shown", "doi_printed", "version_as_shown",
                    "author_attribution_as_shown", "translator_attribution_as_shown"):
            if not _present(row.get(key)):
                errors.append(f"{prefix}: {key} must have an observed value or explicit unavailable marker")
        if row.get("question_language", "").strip() not in LANGUAGES:
            errors.append(f"{prefix}: question_language must be pt or en")
        if row.get("question_counterpart_language", "").strip() not in LANGUAGES:
            errors.append(f"{prefix}: question_counterpart_language must be pt or en")
        if row.get("question_language", "").strip() == row.get("question_counterpart_language", "").strip():
            errors.append(f"{prefix}: question and counterpart languages must differ")
        if not _present(row.get("question_counterpart_exact")):
            errors.append(f"{prefix}: counterpart wording must be present or explicitly unavailable")
        elif not _explicit(row.get("question_counterpart_exact")) and not _present(row.get("counterpart_provenance")):
            errors.append(f"{prefix}: counterpart_provenance is required for supplied/translated wording")

        body_class = (row.get("body_class") or "").strip()
        if body_class not in BODY_CLASSES:
            errors.append(f"{prefix}: invalid or missing body_class")
        confidence = (row.get("body_language_confidence") or "").strip()
        if confidence not in CONFIDENCE:
            errors.append(f"{prefix}: body_language_confidence must be high, medium, low, or not_assessed")
        body_language = (row.get("body_language") or "").strip()
        if body_language and body_language not in LANGUAGES | {"mixed", "unknown", "not observed"}:
            errors.append(f"{prefix}: body_language must be pt, en, mixed, unknown, or not observed")
        if body_class == "original_full_body" and body_language not in LANGUAGES:
            errors.append(f"{prefix}: original full body needs an observed pt/en body language")
        if body_class == "english_abstract_only":
            if row.get("abstract_language", "").strip() != "en":
                errors.append(f"{prefix}: english_abstract_only requires abstract_language=en")
            if body_language not in {"", "unknown", "not observed"}:
                errors.append(f"{prefix}: abstract-only view cannot claim an observed full-body language")
            if row.get("evidence_alignment", "").strip() == "supported_by_full_body":
                errors.append(f"{prefix}: abstract-only evidence cannot support a full-body claim")
        if not _present(row.get("content_present")):
            errors.append(f"{prefix}: content_present must describe observed content or explicitly say unavailable")
        if not _present(row.get("evidence_view_type")):
            errors.append(f"{prefix}: evidence_view_type is required")
        if (row.get("evidence_alignment") or "").strip() not in ALIGNMENTS:
            errors.append(f"{prefix}: invalid or missing evidence_alignment")
        if not _present(row.get("relevance_decision")):
            errors.append(f"{prefix}: relevance_decision is required")
        if _present(row.get("body_passage_exact")) and not _present(row.get("body_passage_locator")):
            errors.append(f"{prefix}: quoted body passage needs a locator")
        if _present(row.get("body_passage_exact")) and row.get("body_passage_language", "").strip() not in LANGUAGES:
            errors.append(f"{prefix}: quoted passage language must be pt or en")

        view_id, work_id = (row.get("view_id") or "").strip(), (row.get("work_id") or "").strip()
        if view_id and work_id:
            if view_id in view_work and view_work[view_id] != work_id:
                errors.append(f"{prefix}: view_id {view_id!r} maps to multiple works")
            if view_id in view_source and view_source[view_id] != row.get("source_locator", "").strip():
                errors.append(f"{prefix}: repeated view_id has conflicting source locator")
            view_work[view_id] = work_id
            view_source[view_id] = row.get("source_locator", "").strip()
        if body_class == "exact_duplicate":
            target = (row.get("duplicate_of_view_id") or "").strip()
            if not target:
                errors.append(f"{prefix}: exact duplicate needs duplicate_of_view_id")
            if not _present(row.get("duplicate_comparison_method")):
                errors.append(f"{prefix}: exact duplicate needs comparison method")

    # Resolve duplicate links after gathering all rows; multiple question rows may reuse each view.
    for index, row in enumerate(rows, start=2):
        if (row.get("body_class") or "").strip() != "exact_duplicate":
            continue
        target = (row.get("duplicate_of_view_id") or "").strip()
        source = (row.get("view_id") or "").strip()
        if target and target not in view_work:
            errors.append(f"row {index}: duplicate target {target!r} is not represented in ledger")
        elif target and source in view_work and view_work.get(source) != view_work.get(target):
            errors.append(f"row {index}: duplicate and target must share a work_id")
    return errors


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv_path", help="Path to a bilingual evidence-ledger CSV")
    args = parser.parse_args(argv)
    errors = validate_ledger(args.csv_path)
    print(json.dumps({"ok": not errors, "errors": errors}, ensure_ascii=False, indent=2))
    return 0 if not errors else 1


if __name__ == "__main__":
    sys.exit(main())
