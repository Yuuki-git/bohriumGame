#!/usr/bin/env python3
"""Deterministic auditor for multistep scientific analysis results.

Pure Python 3 standard library. Validates /app/output/result.json against
/app/work/case_profile.json: case_id, full output_contract conformance,
placeholder/template leak absence, parse_status vs case_status consistency,
source-file immutability, artifact existence & format integrity, numeric sanity
& row-count reconciliation, stage provenance anchoring, and uncertainty honesty.

Usage:
  PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/audit_analysis_result.py \
      --profile /app/work/case_profile.json --result /app/output/result.json [--strict]
"""
from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse
import hashlib
import json
import math
import re
from pathlib import Path
from typing import Any

COMPLETED_STATUSES = {"completed", "complete", "success", "succeeded", "done", "passed", "ok"}
FAILED_STATUSES = {"failed", "error", "errored", "corrupt", "missing", "aborted"}
PARTIAL_OR_BLOCKED_STATUSES = {"partial", "blocked", "incomplete", "in_progress", "pending", "degraded", "skipped"}

# Strict placeholder patterns designed to avoid false positives on scientific prose
# (e.g. "<0.001", "[0, 1]", "missing token NA", "baseline model R2=0.81").
PLACEHOLDER_WORD_RE = re.compile(
    r"(?<![A-Za-z0-9_])(?:TBD|TODO|FIXME|TBA|XXX|PLACEHOLDER|UNFILLED|PENDING_FILL)(?![A-Za-z0-9_])",
    re.IGNORECASE,
)
PLACEHOLDER_MUSTACHE_RE = re.compile(r"\{\{[^{}]{1,80}\}\}")
PLACEHOLDER_ANGLE_RE = re.compile(
    r"<\s*(?:TBD|TODO|FIXME|FILL[^<>]{0,40}|INSERT[^<>]{0,40}|YOUR[_\s][^<>]{0,40}|"
    r"REPLACE[^<>]{0,40}|VALUE|NUMBER|METRIC|PATH|FILE(?:NAME)?|CASE_ID|DATE|STRING|RESULT|SUMMARY|TABLE|CHART)\s*>",
    re.IGNORECASE,
)
PLACEHOLDER_BRACKET_RE = re.compile(
    r"\[\s*(?:TBD|TODO|FIXME|FILL[^\]]{0,40}|INSERT[^\]]{0,40}|PLACEHOLDER[^\]]{0,40}|YOUR[_\s][^\]]{0,40})\s*\]",
    re.IGNORECASE,
)
PLACEHOLDER_ZH_RE = re.compile(r"(?:待补充|待填写|待计算|待完善|待填入|占位符|此处填入|请填写)")
PLACEHOLDER_EXACT = {"...", "…", "???", "????", "__tbd__", "__todo__", "__placeholder__"}

NON_FINITE_STRINGS = {"nan", "+nan", "-nan", "inf", "+inf", "-inf", "infinity", "+infinity", "-infinity"}

PVAL_KEY_RE = re.compile(
    r"(?:^|_)(?:p_?val(?:ue)?|q_?val(?:ue)?|fdr|adj_?p|p_?adj(?:usted)?|bonferroni_?p|bh_?p)(?:$|_)",
    re.IGNORECASE,
)
PROB_KEY_RE = re.compile(
    r"(?:^|_)(?:prob(?:ability)?|proportion|missing_rate|null_rate|outlier_rate|"
    r"accuracy|precision|recall|sensitivity|specificity|f1(?:_score)?|roc_auc|pr_auc|auc)(?:$|_)",
    re.IGNORECASE,
)
PCT_KEY_RE = re.compile(r"(?:^|_)(?:pct|percent(?:age)?)$", re.IGNORECASE)
R2_KEY_RE = re.compile(r"(?:^|_)(?:r2|r_?squared|adj_?r2|adjusted_?r_?squared)$", re.IGNORECASE)
CORR_KEY_RE = re.compile(r"(?:^|_)(?:corr(?:elation)?|pearson_?r|spearman_?r(?:ho)?|kendall_?tau)$", re.IGNORECASE)
NONNEG_KEY_RE = re.compile(
    r"(?:^|_)(?:row_?count|n_?rows|col_?count|n_?cols|sample_?size|missing_?count|null_?count|"
    r"duplicate_?count|outlier_?count|stdev|std_?dev|sd|rmse|mae|mse|sse|iqr)$",
    re.IGNORECASE,
)
EXACT_NONNEG_KEYS = {"n", "std", "variance", "var"}
RELATIVE_MODIFIER_RE = re.compile(r"(?:diff|delta|change|log|logit|odds|ratio|error|bias|lift|growth|z_)", re.IGNORECASE)

RAW_ROW_COUNT_KEYS = {"raw_rows", "original_rows", "input_rows", "source_rows", "profiled_rows"}
GENERAL_ROW_COUNT_KEYS = {"row_count", "n_rows", "total_rows"}
FILTER_CONTEXT_RE = re.compile(
    r"(?:clean|filter|subset|dedup|drop|exclud|valid|complete|train|test|split|group|"
    r"stratum|class|after|post|retain|kept|eligib|analytic|analysis_n|final_n)",
    re.IGNORECASE,
)
EXPAND_CONTEXT_RE = re.compile(r"(?:join|merge|combined|concat|stack|bootstrap|resampl|expand|long_format)", re.IGNORECASE)

ARTIFACT_KEY_RE = re.compile(
    r"(?:path|file|artifact|chart|figure|plot|image|preview|report|script|code|table_file|output_file|saved_to)",
    re.IGNORECASE,
)
ARTIFACT_EXTS = {
    ".csv", ".tsv", ".json", ".jsonl", ".md", ".txt", ".png", ".pdf", ".svg",
    ".jpg", ".jpeg", ".py", ".sql", ".html", ".docx", ".pptx", ".xlsx",
}
UNCERTAINTY_KEY_RE = re.compile(
    r"(?:limitation|uncertaint|caveat|assumption|warning|blocker|quality|exception|anomal|missing|risk|note|scope)",
    re.IGNORECASE,
)
RAW_TOKEN_CONTEXT_RE = re.compile(r"(?:missing_token|sentinel|invalid_token|raw_value|non_finite_token)", re.IGNORECASE)


def sha256_file(path: Path) -> str | None:
    h = hashlib.sha256()
    try:
        with path.open("rb") as fh:
            while True:
                chunk = fh.read(65536)
                if not chunk:
                    break
                h.update(chunk)
        return h.hexdigest()
    except OSError:
        return None


def strict_json_load(path: Path) -> tuple[Any, list[str]]:
    errors: list[str] = []
    if not path.is_file():
        return None, [f"File does not exist: {path}"]
    try:
        raw = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        return None, [f"Failed to read UTF-8 file {path}: {exc}"]
    bad_consts: list[str] = []

    def _capture(tok: str) -> float:
        bad_consts.append(tok)
        return float(tok)

    try:
        obj = json.loads(raw, parse_constant=_capture)
    except json.JSONDecodeError as exc:
        return None, [f"Invalid JSON in {path}: {exc}"]
    if bad_consts:
        errors.append(f"Non-standard JSON numeric constant(s) in {path.name}: {sorted(set(bad_consts))}")
    return obj, errors


def check_json_type(value: Any, expected: Any) -> bool:
    if expected is None:
        return True
    if isinstance(expected, list):
        return any(check_json_type(value, t) for t in expected)
    t = str(expected).lower().strip()
    if t in {"any", "unknown", ""}:
        return True
    if t == "null":
        return value is None
    if t in {"string", "str"}:
        return isinstance(value, str)
    if t in {"boolean", "bool"}:
        return isinstance(value, bool)
    if t in {"integer", "int"}:
        return isinstance(value, int) and not isinstance(value, bool)
    if t in {"number", "float"}:
        return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(float(value))
    if t in {"array", "list"}:
        return isinstance(value, list)
    if t in {"object", "dict"}:
        return isinstance(value, dict)
    return True


def validate_against_spec(value: Any, spec: dict[str, Any], path: str, errors: list[str]) -> None:
    if not isinstance(spec, dict):
        return
    if "type" in spec:
        if not check_json_type(value, spec["type"]):
            errors.append(f"Contract type mismatch at {path}: expected {spec['type']}, got {type(value).__name__}")
            return
    if "enum" in spec and isinstance(spec["enum"], list) and spec["enum"]:
        if value not in spec["enum"]:
            errors.append(f"Contract enum violation at {path}: {value!r} not in {spec['enum']}")
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if isinstance(spec.get("minimum"), (int, float)) and value < spec["minimum"]:
            errors.append(f"Contract minimum violation at {path}: {value} < {spec['minimum']}")
        if isinstance(spec.get("maximum"), (int, float)) and value > spec["maximum"]:
            errors.append(f"Contract maximum violation at {path}: {value} > {spec['maximum']}")
    if isinstance(value, str):
        if isinstance(spec.get("minLength"), int) and len(value) < spec["minLength"]:
            errors.append(f"Contract minLength violation at {path}: len={len(value)} < {spec['minLength']}")
    if isinstance(value, list):
        if isinstance(spec.get("minItems"), int) and len(value) < spec["minItems"]:
            errors.append(f"Contract minItems violation at {path}: len={len(value)} < {spec['minItems']}")
        item_spec = spec.get("items")
        if isinstance(item_spec, dict):
            for idx, elem in enumerate(value):
                validate_against_spec(elem, item_spec, f"{path}[{idx}]", errors)
    if isinstance(value, dict):
        req_keys = spec.get("required")
        if isinstance(req_keys, list):
            for rk in req_keys:
                if rk not in value:
                    errors.append(f"Missing required nested contract key: {path}.{rk}")
        props = spec.get("properties")
        if isinstance(props, dict):
            for pk, pspec in props.items():
                if pk in value and isinstance(pspec, dict):
                    validate_against_spec(value[pk], pspec, f"{path}.{pk}", errors)
            if spec.get("additionalProperties") is False:
                extras = sorted(set(value.keys()) - set(props.keys()))
                if extras:
                    errors.append(f"Disallowed extra keys at {path} (additionalProperties=false): {extras}")


def validate_output_contract(result: dict[str, Any], contract: dict[str, Any], errors: list[str]) -> None:
    if not contract or not contract.get("present"):
        return
    req_fields = contract.get("required_fields", [])
    field_specs = contract.get("field_specs", {})
    for rf in req_fields:
        if rf not in result:
            errors.append(f"Missing required output_contract key: $.{rf}")
    for fk, spec in field_specs.items():
        if fk in result and isinstance(spec, dict):
            validate_against_spec(result[fk], spec, f"$.{fk}", errors)
    if contract.get("additional_properties_allowed") is False and field_specs:
        extras = sorted(set(result.keys()) - set(field_specs.keys()))
        if extras:
            errors.append(f"Disallowed top-level keys (additionalProperties=false): {extras}")


def scan_placeholders(obj: Any, path: str, leaks: list[str]) -> None:
    if isinstance(obj, dict):
        for k, v in obj.items():
            scan_placeholders(v, f"{path}.{k}", leaks)
    elif isinstance(obj, list):
        for idx, item in enumerate(obj):
            scan_placeholders(item, f"{path}[{idx}]", leaks)
    elif isinstance(obj, str):
        s = obj.strip()
        if not s:
            return
        if s.lower() in PLACEHOLDER_EXACT:
            leaks.append(f"{path}: exact placeholder token {s!r}")
            return
        for label, rx in (
            ("keyword", PLACEHOLDER_WORD_RE),
            ("mustache", PLACEHOLDER_MUSTACHE_RE),
            ("angle_template", PLACEHOLDER_ANGLE_RE),
            ("bracket_template", PLACEHOLDER_BRACKET_RE),
            ("zh_placeholder", PLACEHOLDER_ZH_RE),
        ):
            m = rx.search(s)
            if m:
                leaks.append(f"{path}: {label} leak {m.group(0)!r}")
                break


def verify_artifact_file(path: Path) -> tuple[bool, str | None]:
    if not path.exists() or not path.is_file():
        return False, "file does not exist"
    try:
        size = path.stat().st_size
    except OSError as exc:
        return False, f"stat failed: {exc}"
    if size <= 0:
        return False, "file is empty (0 bytes)"
    ext = path.suffix.lower()
    try:
        head = path.read_bytes()[:64]
    except OSError as exc:
        return False, f"read failed: {exc}"

    if ext == ".png" and not head.startswith(b"\x89PNG\r\n\x1a\n"):
        return False, "invalid PNG magic header"
    if ext == ".pdf" and not head.startswith(b"%PDF-"):
        return False, "invalid PDF magic header"
    if ext in {".jpg", ".jpeg"} and not head.startswith(b"\xff\xd8\xff"):
        return False, "invalid JPEG magic header"
    if ext == ".svg":
        try:
            txt = path.read_text(encoding="utf-8", errors="replace")
            if "<svg" not in txt.lower():
                return False, "SVG file missing <svg element"
        except OSError as exc:
            return False, f"SVG read failed: {exc}"
    if ext == ".json":
        _, jerrs = strict_json_load(path)
        if jerrs:
            return False, jerrs[0]
    if ext in {".csv", ".tsv", ".md", ".txt", ".py", ".sql"}:
        try:
            txt = path.read_text(encoding="utf-8")
            if not txt.strip():
                return False, "text artifact contains only whitespace"
        except (OSError, UnicodeDecodeError) as exc:
            return False, f"UTF-8 text artifact unreadable: {exc}"
    return True, None


def collect_referenced_paths(obj: Any, path: str, found: list[tuple[str, str, str]]) -> None:
    """Collect (json_path, key_name, raw_path_str) for output/input artifact references."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            if isinstance(v, str):
                s = v.strip()
                if not s or "\n" in s or len(s) > 300:
                    continue
                is_explicit_root = s.startswith("/app/output/") or s.startswith("/input/")
                ext = Path(s).suffix.lower()
                is_key_path = bool(ARTIFACT_KEY_RE.search(k)) and (
                    "/" in s or "\\" in s or ext in ARTIFACT_EXTS
                )
                if is_explicit_root or is_key_path:
                    found.append((f"{path}.{k}", k, s))
            elif isinstance(v, list) and ARTIFACT_KEY_RE.search(k):
                for idx, item in enumerate(v):
                    if isinstance(item, str):
                        s = item.strip()
                        ext = Path(s).suffix.lower()
                        if s and "\n" not in s and len(s) <= 300 and ("/" in s or "\\" in s or ext in ARTIFACT_EXTS):
                            found.append((f"{path}.{k}[{idx}]", k, s))
                    else:
                        collect_referenced_paths(item, f"{path}.{k}[{idx}]", found)
            else:
                collect_referenced_paths(v, f"{path}.{k}", found)
    elif isinstance(obj, list):
        for idx, item in enumerate(obj):
            if isinstance(item, str):
                s = item.strip()
                if s.startswith("/app/output/") or s.startswith("/input/"):
                    found.append((f"{path}[{idx}]", "", s))
            else:
                collect_referenced_paths(item, f"{path}[{idx}]", found)


def build_profile_index(profile: dict[str, Any]) -> dict[str, Any]:
    """Build lookups for input files, table/file row counts, and provenance tokens."""
    inv_by_rel: dict[str, dict[str, Any]] = {}
    inv_by_name: dict[str, dict[str, Any]] = {}
    row_counts_by_name: dict[str, int] = {}
    provenance_tokens: set[str] = set()

    for item in profile.get("inventory", []):
        rel = str(item.get("rel_path", ""))
        name = Path(rel).name
        inv_by_rel[rel.lower()] = item
        inv_by_name[name.lower()] = item
        if rel:
            provenance_tokens.add(rel.lower())
            provenance_tokens.add(name.lower())

    datasets = profile.get("datasets", {})
    for rel, prof in datasets.get("tabular", {}).items():
        if isinstance(prof, dict) and isinstance(prof.get("row_count"), int):
            rc = prof["row_count"]
            p = Path(rel)
            row_counts_by_name[rel.lower()] = rc
            row_counts_by_name[p.name.lower()] = rc
            row_counts_by_name[p.stem.lower()] = rc
            for h in prof.get("headers", []):
                if isinstance(h, str) and len(h.strip()) >= 2:
                    provenance_tokens.add(h.strip().lower())

    for rel, prof in datasets.get("sqlite", {}).items():
        if not isinstance(prof, dict):
            continue
        p = Path(rel)
        for tbl in prof.get("tables", []):
            tname = str(tbl.get("name", ""))
            if tname:
                provenance_tokens.add(tname.lower())
                if isinstance(tbl.get("row_count"), int):
                    row_counts_by_name[tname.lower()] = tbl["row_count"]
                    row_counts_by_name[f"{p.name.lower()}::{tname.lower()}"] = tbl["row_count"]
            for col in tbl.get("columns", []):
                cname = str(col.get("name", "")).strip()
                if len(cname) >= 2:
                    provenance_tokens.add(cname.lower())

    for rel, prof in datasets.get("json", {}).items():
        if not isinstance(prof, dict):
            continue
        tsum = prof.get("tabular_summary")
        if isinstance(tsum, dict) and isinstance(tsum.get("record_count"), int):
            p = Path(rel)
            row_counts_by_name[rel.lower()] = tsum["record_count"]
            row_counts_by_name[p.name.lower()] = tsum["record_count"]
            for k in tsum.get("keys", []):
                if isinstance(k, str) and len(k.strip()) >= 2:
                    provenance_tokens.add(k.strip().lower())

    max_single_rows = max(row_counts_by_name.values()) if row_counts_by_name else None
    return {
        "inv_by_rel": inv_by_rel,
        "inv_by_name": inv_by_name,
        "row_counts_by_name": row_counts_by_name,
        "max_single_rows": max_single_rows,
        "provenance_tokens": provenance_tokens,
    }


def audit_numeric_and_counts(
    obj: Any,
    path: str,
    profile_idx: dict[str, Any],
    errors: list[str],
    warnings: list[str],
) -> None:
    if isinstance(obj, list):
        for idx, item in enumerate(obj):
            if isinstance(item, bool):
                continue
            if isinstance(item, (int, float)):
                if not math.isfinite(float(item)):
                    errors.append(f"Non-finite numeric value at {path}[{idx}]: {item!r}")
            elif isinstance(item, str) and item.strip().lower() in NON_FINITE_STRINGS:
                if not RAW_TOKEN_CONTEXT_RE.search(path):
                    errors.append(f"Non-finite numeric string at {path}[{idx}]: {item!r}")
            else:
                audit_numeric_and_counts(item, f"{path}[{idx}]", profile_idx, errors, warnings)
        return
    if not isinstance(obj, dict):
        return

    # Sibling interval ordering checks.
    interval_pairs = [
        ("min", "max"),
        ("q1", "median"),
        ("median", "q3"),
        ("q1", "q3"),
        ("ci_lower", "ci_upper"),
        ("ci_low", "ci_high"),
        ("lower_ci", "upper_ci"),
        ("lower_bound", "upper_bound"),
        ("lower", "upper"),
        ("p25", "p75"),
    ]
    for lo_k, hi_k in interval_pairs:
        if lo_k in obj and hi_k in obj:
            lo_v, hi_v = obj[lo_k], obj[hi_k]
            if (
                isinstance(lo_v, (int, float))
                and not isinstance(lo_v, bool)
                and isinstance(hi_v, (int, float))
                and not isinstance(hi_v, bool)
                and math.isfinite(float(lo_v))
                and math.isfinite(float(hi_v))
                and float(lo_v) > float(hi_v) + 1e-9
            ):
                errors.append(f"Inverted numeric bounds at {path}: {lo_k}={lo_v} > {hi_k}={hi_v}")

    # Identify if this dict refers to a specific profiled file/table.
    row_map = profile_idx["row_counts_by_name"]
    matched_target: tuple[str, int] | None = None
    for id_key in ("table", "table_name", "dataset", "dataset_name", "source_table", "source_file", "file", "input_file", "source"):
        v = obj.get(id_key)
        if isinstance(v, str):
            norm = v.strip().replace("\\", "/").lower()
            for cand in (norm, norm.removeprefix("/input/"), Path(norm).name, Path(norm).stem):
                if cand in row_map:
                    matched_target = (cand, row_map[cand])
                    break
        if matched_target:
            break

    dict_context_text = path + " " + " ".join(
        f"{k}={v}" for k, v in obj.items() if isinstance(v, (str, bool))
    )
    has_filter_ctx = bool(FILTER_CONTEXT_RE.search(dict_context_text))
    has_expand_ctx = bool(EXPAND_CONTEXT_RE.search(dict_context_text))

    for k, v in obj.items():
        child_path = f"{path}.{k}"
        k_low = k.lower().strip()

        if isinstance(v, str) and v.strip().lower() in NON_FINITE_STRINGS:
            if not RAW_TOKEN_CONTEXT_RE.search(child_path):
                errors.append(f"Non-finite numeric string at {child_path}: {v!r}")
            continue

        if isinstance(v, bool):
            continue

        if isinstance(v, (int, float)):
            fv = float(v)
            if not math.isfinite(fv):
                errors.append(f"Non-finite numeric value at {child_path}: {v!r}")
                continue

            has_rel_mod = bool(RELATIVE_MODIFIER_RE.search(k_low))

            if PVAL_KEY_RE.search(k_low) and not has_rel_mod and "count" not in k_low:
                if fv < 0.0 or fv > 1.0:
                    errors.append(f"Impossible p-value/FDR outside [0, 1] at {child_path}: {fv}")
            elif PROB_KEY_RE.search(k_low) and not has_rel_mod and not PCT_KEY_RE.search(k_low) and "count" not in k_low:
                if fv < 0.0 or fv > 1.0:
                    errors.append(f"Impossible probability/rate/metric outside [0, 1] at {child_path}: {fv}")
            elif PCT_KEY_RE.search(k_low) and not has_rel_mod:
                if fv < 0.0 or fv > 100.0:
                    errors.append(f"Impossible percentage outside [0, 100] at {child_path}: {fv}")
            elif R2_KEY_RE.search(k_low) and not has_rel_mod:
                if fv > 1.0 + 1e-6:
                    errors.append(f"Impossible R-squared > 1 at {child_path}: {fv}")
            elif CORR_KEY_RE.search(k_low) and not has_rel_mod and "p_val" not in k_low and "pvalue" not in k_low:
                if fv < -1.0 - 1e-6 or fv > 1.0 + 1e-6:
                    errors.append(f"Impossible correlation outside [-1, 1] at {child_path}: {fv}")
            elif (NONNEG_KEY_RE.search(k_low) or k_low in EXACT_NONNEG_KEYS) and not has_rel_mod:
                if fv < 0.0:
                    errors.append(f"Impossible negative count/dispersion at {child_path}: {fv}")

            # Row-count reconciliation against profiled sources.
            if matched_target is not None:
                tname, profiled_rc = matched_target
                if k_low in RAW_ROW_COUNT_KEYS and int(round(fv)) != profiled_rc:
                    errors.append(
                        f"Raw row count contradiction at {child_path} for '{tname}': "
                        f"reported {v}, profiled {profiled_rc}"
                    )
                elif k_low in GENERAL_ROW_COUNT_KEYS and int(round(fv)) != profiled_rc:
                    if fv > profiled_rc and not has_expand_ctx:
                        errors.append(
                            f"Row count exceeds profiled source at {child_path} for '{tname}': "
                            f"reported {v} > profiled {profiled_rc} without join/expansion justification"
                        )
                    elif fv < profiled_rc and not has_filter_ctx:
                        warnings.append(
                            f"Row count differs from profiled source at {child_path} for '{tname}': "
                            f"reported {v} vs profiled {profiled_rc} (state filter/cleaning rule explicitly)"
                        )
            continue

        if isinstance(v, (dict, list)):
            audit_numeric_and_counts(v, child_path, profile_idx, errors, warnings)


def check_stage_failures(result: dict[str, Any]) -> list[str]:
    failed_stages: list[str] = []
    for key in ("stages", "stage_ledger", "pipeline_stages", "steps"):
        val = result.get(key)
        items = list(val.values()) if isinstance(val, dict) else (val if isinstance(val, list) else [])
        for idx, item in enumerate(items):
            if not isinstance(item, dict):
                continue
            st = str(item.get("status", "")).strip().lower()
            recovered = bool(item.get("recovered") or item.get("retry_succeeded"))
            optional = bool(item.get("optional") or item.get("requested") is False)
            if st in FAILED_STATUSES and not recovered and not optional:
                sname = item.get("stage_id") or item.get("name") or item.get("stage") or f"{key}[{idx}]"
                failed_stages.append(f"{sname} (status={st})")
    return failed_stages


def has_uncertainty_disclosure(result: dict[str, Any]) -> bool:
    found = False

    def _walk(obj: Any, key_hint: str) -> None:
        nonlocal found
        if found:
            return
        if isinstance(obj, dict):
            for k, v in obj.items():
                if UNCERTAINTY_KEY_RE.search(k):
                    if isinstance(v, str) and v.strip():
                        found = True
                        return
                    if isinstance(v, list) and len(v) > 0:
                        found = True
                        return
                    if isinstance(v, dict) and len(v) > 0:
                        found = True
                        return
                _walk(v, k)
        elif isinstance(obj, list):
            for item in obj:
                _walk(item, key_hint)

    _walk(result, "")
    return found


def count_provenance_matches(result: dict[str, Any], provenance_tokens: set[str], verified_artifacts: int) -> int:
    if not provenance_tokens and verified_artifacts == 0:
        return 0
    blob = json.dumps(result, ensure_ascii=False).lower()
    matches = 0
    for tok in provenance_tokens:
        if len(tok) >= 3 and tok in blob:
            matches += 1
    return matches + verified_artifacts


def audit_result(
    profile_path: Path,
    result_path: Path,
    output_dir: Path | None = None,
    work_dir: Path | None = None,
) -> dict[str, Any]:
    errors: list[str] = []
    warnings: list[str] = []

    profile, p_errs = strict_json_load(profile_path)
    result, r_errs = strict_json_load(result_path)
    errors.extend(p_errs)
    errors.extend(r_errs)

    if not isinstance(profile, dict):
        errors.append("Profile JSON root must be an object.")
        profile = {}
    if not isinstance(result, dict):
        errors.append("Result JSON root must be an object.")
        result = {}

    if output_dir is None:
        output_dir = result_path.parent
    if work_dir is None:
        wdir_str = profile.get("work_dir")
        work_dir = Path(wdir_str) if isinstance(wdir_str, str) and wdir_str else profile_path.parent

    manifest = profile.get("case_manifest", {}) if isinstance(profile.get("case_manifest"), dict) else {}
    contract = manifest.get("output_contract", {}) if isinstance(manifest.get("output_contract"), dict) else {}
    expected_case_id = manifest.get("case_id")
    profile_parse_status = str(profile.get("parse_status", "unknown")).strip().lower()

    # 1. case_id match
    result_case_id = result.get("case_id")
    if result_case_id is None and isinstance(result.get("case"), dict):
        result_case_id = result["case"].get("case_id")
    case_id_match = True
    if expected_case_id is not None:
        if result_case_id is None or str(result_case_id) != str(expected_case_id):
            case_id_match = False
            errors.append(f"case_id mismatch: expected {expected_case_id!r}, got {result_case_id!r}")

    # 2. output_contract conformance
    contract_errors_before = len(errors)
    validate_output_contract(result, contract, errors)
    output_contract_valid = len(errors) == contract_errors_before

    # 3. Placeholder leak scan
    placeholder_leaks: list[str] = []
    scan_placeholders(result, "$", placeholder_leaks)
    for leak in placeholder_leaks:
        errors.append(f"Placeholder leak detected: {leak}")
    no_placeholder_leaks = len(placeholder_leaks) == 0

    # 4. Source immutability check (compare current SHA-256 against profiled SHA-256)
    sources_unchanged = True
    in_dir_str = profile.get("input_dir")
    in_dir = Path(in_dir_str) if isinstance(in_dir_str, str) and in_dir_str else None
    if in_dir is not None and in_dir.is_dir():
        for item in profile.get("inventory", []):
            expected_sha = item.get("sha256")
            abs_p = item.get("abs_path")
            if not expected_sha or not abs_p:
                continue
            p = Path(abs_p)
            if not p.is_file():
                sources_unchanged = False
                errors.append(f"Profiled input file disappeared: {item.get('rel_path')}")
            else:
                cur_sha = sha256_file(p)
                if cur_sha != expected_sha:
                    sources_unchanged = False
                    errors.append(f"Input source file was mutated after profiling: {item.get('rel_path')}")

    # 5. Artifact file & /input reference verification
    profile_idx = build_profile_index(profile)
    ref_paths: list[tuple[str, str, str]] = []
    collect_referenced_paths(result, "$", ref_paths)

    artifacts_checked = 0
    artifacts_failed = 0
    seen_refs: set[tuple[str, str]] = set()
    for jpath, _, raw_p in ref_paths:
        if (jpath, raw_p) in seen_refs:
            continue
        seen_refs.add((jpath, raw_p))
        norm_p = raw_p.replace("\\", "/")

        if norm_p.startswith("/input/"):
            rel_in = norm_p[len("/input/") :].lower()
            if rel_in not in profile_idx["inv_by_rel"] and Path(rel_in).name.lower() not in profile_idx["inv_by_name"]:
                artifacts_failed += 1
                errors.append(f"Referenced input file does not exist in profiled inventory at {jpath}: {raw_p}")
            continue

        # Check if raw_p matches a known profiled input file by relative path or basename.
        if norm_p.lower() in profile_idx["inv_by_rel"] or norm_p.lower() in profile_idx["inv_by_name"]:
            continue

        # Otherwise resolve as output/work artifact.
        candidates: list[Path] = []
        if norm_p.startswith("/app/output/"):
            rel_out = norm_p[len("/app/output/") :]
            candidates.append(output_dir / rel_out)
            candidates.append(Path(raw_p))
        elif norm_p.startswith("/app/work/"):
            rel_wk = norm_p[len("/app/work/") :]
            candidates.append(work_dir / rel_wk)
            candidates.append(Path(raw_p))
        else:
            rp = Path(raw_p)
            if rp.is_absolute():
                candidates.append(rp)
            else:
                candidates.append(output_dir / rp)
                candidates.append(work_dir / rp)
                candidates.append(result_path.parent / rp)

        resolved: Path | None = None
        for cand in candidates:
            if cand.exists():
                resolved = cand
                break

        artifacts_checked += 1
        if resolved is None:
            artifacts_failed += 1
            errors.append(f"Referenced artifact does not exist at {jpath}: {raw_p}")
        else:
            ok_art, art_err = verify_artifact_file(resolved)
            if not ok_art:
                artifacts_failed += 1
                errors.append(f"Referenced artifact invalid at {jpath} ({raw_p}): {art_err}")
            elif resolved.suffix.lower() in {".md", ".txt"} and resolved.parent.resolve() == output_dir.resolve():
                try:
                    rep_txt = resolved.read_text(encoding="utf-8")
                    rep_leaks: list[str] = []
                    scan_placeholders(rep_txt, f"artifact:{resolved.name}", rep_leaks)
                    for lk in rep_leaks:
                        placeholder_leaks.append(lk)
                        errors.append(f"Placeholder leak detected in output report: {lk}")
                    if rep_leaks:
                        no_placeholder_leaks = False
                except OSError:
                    pass

    # Also verify contract-declared required_artifacts if case_status claims completed.
    res_parse_status = str(result.get("parse_status", "")).strip().lower()
    res_case_status = str(
        result.get("case_status")
        or result.get("status")
        or result.get("execution_status")
        or result.get("completion_status")
        or ""
    ).strip().lower()

    if res_case_status in COMPLETED_STATUSES:
        for req_art in contract.get("required_artifacts", []):
            norm_a = str(req_art).replace("\\", "/")
            rel_a = norm_a[len("/app/output/") :] if norm_a.startswith("/app/output/") else norm_a
            cand = Path(req_art) if Path(req_art).is_absolute() and Path(req_art).exists() else (output_dir / rel_a)
            artifacts_checked += 1
            ok_art, art_err = verify_artifact_file(cand)
            if not ok_art:
                artifacts_failed += 1
                errors.append(f"Contract-required artifact missing or invalid ({req_art}): {art_err}")

    artifacts_verified = artifacts_failed == 0

    # 6. Numeric sanity & row-count reconciliation
    num_errors_before = len(errors)
    audit_numeric_and_counts(result, "$", profile_idx, errors, warnings)
    numeric_sanity = len(errors) == num_errors_before

    # 7. parse_status vs case_status consistency
    status_errors_before = len(errors)
    if profile_parse_status == "failed" and res_parse_status in COMPLETED_STATUSES:
        errors.append(
            f"Dishonest parse_status: result claims {res_parse_status!r} while profiled inputs failed (parse_status='failed')"
        )
    if res_case_status in COMPLETED_STATUSES:
        if profile_parse_status == "failed":
            errors.append(
                f"Dishonest case_status={res_case_status!r}: critical input profiling failed (parse_status='failed')"
            )
        if res_parse_status in FAILED_STATUSES:
            errors.append(
                f"Contradictory statuses: case_status={res_case_status!r} cannot coexist with parse_status={res_parse_status!r}"
            )
        failed_stages = check_stage_failures(result)
        if failed_stages:
            errors.append(
                f"Contradictory case_status={res_case_status!r}: unrecovered failed stage(s): {failed_stages}"
            )
        if not no_placeholder_leaks:
            errors.append(f"case_status={res_case_status!r} blocked due to placeholder leaks")
        if not output_contract_valid:
            errors.append(f"case_status={res_case_status!r} blocked due to output_contract violations")
    elif not res_case_status:
        warnings.append("No explicit case_status/status field found in result.json")
    status_consistent = len(errors) == status_errors_before

    # 8. Provenance anchoring
    provenance_matches = count_provenance_matches(
        result,
        profile_idx["provenance_tokens"],
        max(0, artifacts_checked - artifacts_failed),
    )
    provenance_anchored = True
    if res_case_status in COMPLETED_STATUSES and profile.get("inventory") and provenance_matches == 0:
        provenance_anchored = False
        errors.append(
            "Zero provenance anchors found: completed result does not reference any profiled file, table, column, or verified artifact"
        )
    elif res_case_status in COMPLETED_STATUSES and profile.get("inventory") and provenance_matches < 2:
        warnings.append("Sparse provenance anchoring: cite exact source files, tables, columns, and executed scripts")

    # 9. Uncertainty / limitation honesty
    uncertainty_disclosed = has_uncertainty_disclosure(result)
    profile_qflags = profile.get("quality_flags", [])
    profile_blockers = profile.get("blockers", [])
    if not uncertainty_disclosed:
        if profile_parse_status != "ok" or profile_blockers:
            errors.append(
                "Missing uncertainty/blocker disclosure while input profiling reported errors or blockers"
            )
        elif res_case_status in COMPLETED_STATUSES and profile_qflags:
            warnings.append(
                f"Result omits uncertainty/limitation disclosure despite {len(profile_qflags)} profiled data-quality flag(s)"
            )
        elif res_case_status in COMPLETED_STATUSES:
            warnings.append("Consider explicitly documenting analytical assumptions, scope limits, and uncertainty")

    return {
        "ok": len(errors) == 0,
        "case_id": result_case_id if result_case_id is not None else expected_case_id,
        "parse_status_profile": profile_parse_status,
        "parse_status_result": res_parse_status or None,
        "case_status_result": res_case_status or None,
        "verification": {
            "json_valid": len(p_errs) == 0 and len(r_errs) == 0,
            "case_id_match": case_id_match,
            "output_contract_valid": output_contract_valid,
            "no_placeholder_leaks": no_placeholder_leaks,
            "status_consistent": status_consistent,
            "sources_unchanged": sources_unchanged,
            "artifacts_verified": artifacts_verified,
            "numeric_sanity": numeric_sanity,
            "provenance_anchored": provenance_anchored,
            "uncertainty_disclosed": uncertainty_disclosed,
        },
        "counts": {
            "errors": len(errors),
            "warnings": len(warnings),
            "artifacts_checked": artifacts_checked,
            "artifacts_failed": artifacts_failed,
            "provenance_matches": provenance_matches,
        },
        "errors": errors,
        "warnings": warnings,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Audit analysis result.json against case_profile.json and output_contract."
    )
    parser.add_argument("--profile", required=True, help="Path to case_profile.json")
    parser.add_argument("--result", required=True, help="Path to result.json")
    parser.add_argument("--output-dir", default="", help="Base output directory (defaults to result.json parent)")
    parser.add_argument("--work-dir", default="", help="Base work directory (defaults to profile work_dir)")
    parser.add_argument("--report", default="", help="Optional path to save audit JSON report")
    parser.add_argument("--strict", action="store_true", help="Exit 1 if any hard audit errors are found")
    args = parser.parse_args(argv)

    profile_path = Path(args.profile)
    result_path = Path(args.result)
    output_dir = Path(args.output_dir) if args.output_dir else None
    work_dir = Path(args.work_dir) if args.work_dir else None

    report = audit_result(profile_path, result_path, output_dir=output_dir, work_dir=work_dir)
    report["strict"] = bool(args.strict)

    if args.report:
        rp = Path(args.report)
        rp.parent.mkdir(parents=True, exist_ok=True)
        rp.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print(json.dumps(report, ensure_ascii=False, indent=2))
    if args.strict and not report["ok"]:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
