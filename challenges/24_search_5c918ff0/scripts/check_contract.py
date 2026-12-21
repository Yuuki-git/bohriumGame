#!/usr/bin/env python3
"""Validate federated literature search merged outputs, provenance, conflicts, conservative dedup, and official contracts."""
import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

sys.dont_write_bytecode = True

LOCAL_TOP_LEVEL_KEYS = (
    "case_id",
    "contract_disclosure",
    "parse_status",
    "case_status",
    "scope",
    "source_runs",
    "records",
    "missing_information",
)

PARSE_STATUSES = {"ok", "partial", "failed"}
CASE_STATUSES = {"completed", "partial", "blocked", "failed"}
CONTRACT_DISCLOSURES = {"official", "non_official_local_interface"}

SOURCE_STATUSES = {
    "ok",
    "empty",
    "rate_limited",
    "timeout",
    "access_denied",
    "schema_changed",
    "not_authorized",
    "not_attempted",
}
RESPONSE_REQUIRED_STATUSES = {"ok", "empty", "schema_changed"}
FAILURE_STATUSES = {
    "rate_limited",
    "timeout",
    "access_denied",
    "schema_changed",
    "not_authorized",
    "not_attempted",
}
IDENTITY_DECISIONS = {
    "single_source",
    "exact_doi_match",
    "manual_review",
    "distinct",
    "doi_conflict",
}

HEX64_RE = re.compile(r"^[0-9a-fA-F]{64}$")
DOI_PREFIX_RE = re.compile(
    r"^(?:https?://(?:dx\.)?doi\.org/|(?:dx\.)?doi\.org/|info:doi/|doi:\s*)",
    re.IGNORECASE,
)
DOI_VALID_RE = re.compile(r"^10\.\d{4,9}/\S+$")
ANGLE_PLACEHOLDER_RE = re.compile(r"^<[A-Za-z0-9_ .:/|'\"-]{1,120}>$")
PIPE_ENUM_RE = re.compile(r"^[A-Za-z0-9_-]+(?:\|[A-Za-z0-9_-]+)+$")
PIPE_PLACEHOLDER_3PLUS_RE = re.compile(r"^[a-z0-9_-]+(?:\|[a-z0-9_-]+){2,}$")
EXACT_PLACEHOLDER_LOWER = {"tbd", "todo", "fixme", "tbd.", "todo.", "xxx", "placeholder"}
PREFIX_PLACEHOLDER_RE = re.compile(r"^(?:todo|tbd|fixme)\s*:", re.IGNORECASE)
TYPE_PLACEHOLDER_EXACT = {"string", "number", "integer", "boolean", "object", "array", "..."}
HEURISTIC_TERMS = ("heuristic", "fuzzy", "title_author_year", "title_match", "similarity", "probable")
UNAUTHORIZED_BASIS_VALUES = {"none", "unauthorized", "not_authorized", "denied", "unapproved"}


def _is_non_empty_str(val) -> bool:
    return isinstance(val, str) and bool(val.strip())


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    return sha256_bytes(Path(path).read_bytes())


def is_valid_sha256(val) -> bool:
    return isinstance(val, str) and bool(HEX64_RE.fullmatch(val.strip()))


def normalize_doi(raw) -> str | None:
    """Normalize a DOI string for exact case-insensitive equality comparison.

    Strips doi.org / dx.doi.org / doi: / info:doi/ prefixes, surrounding whitespace,
    and trailing citation punctuation (.,;), without corrupting internal SICI parentheses.
    Returns canonical lowercase '10.xxxx/...' or None if invalid.
    """
    if not isinstance(raw, str):
        return None
    s = raw.strip()
    if not s:
        return None
    prev = None
    while s != prev:
        prev = s
        s = DOI_PREFIX_RE.sub("", s).strip()
    s = s.rstrip(".,;")
    s = s.strip().lower()
    if not DOI_VALID_RE.fullmatch(s):
        return None
    return s


def values_equal(a, b) -> bool:
    """Type-aware JSON value equality (keeps None, '', 0, and False strictly distinct)."""
    if type(a) is not type(b):
        return False
    if isinstance(a, list):
        return len(a) == len(b) and all(values_equal(x, y) for x, y in zip(a, b))
    if isinstance(a, dict):
        return a.keys() == b.keys() and all(values_equal(a[k], b[k]) for k in a)
    return a == b


def _check_provenance_anchor(obj: dict, path: str, errors: list[str]) -> None:
    sha = obj.get("response_sha256")
    loc = obj.get("response_locator")
    has_sha = False
    if sha is not None:
        if not is_valid_sha256(sha):
            errors.append(f"{path}.response_sha256 must be a 64-character hex SHA-256 digest")
        else:
            has_sha = True
    has_loc = _is_non_empty_str(loc)
    if not has_sha and not has_loc:
        errors.append(f"{path} must provide valid response_sha256 or non-empty response_locator")


def detect_placeholder(value, contract_value=None) -> str | None:
    """Return a reason string if value is an unresolved template placeholder, else None.

    Designed to catch TBD, TODO, <...>, a|b|c, and lowercase 'string' without
    false-positiving real scientific prose or literal tokens like 'STRING', 'TODO-1',
    'p < 0.05 and q > 0.01', or 'regimen A|B'.
    """
    if not isinstance(value, str):
        return None
    s = value.strip()
    if not s:
        return None

    if isinstance(contract_value, str):
        cv = contract_value.strip()
        if PIPE_ENUM_RE.fullmatch(cv):
            allowed = cv.split("|")
            if s == cv:
                return f"unresolved pipe-enum placeholder matching contract template {cv!r}"
            if s not in allowed:
                return f"value {s!r} is not in contract enum {allowed}"
        if cv in TYPE_PLACEHOLDER_EXACT or cv.lower() in EXACT_PLACEHOLDER_LOWER or ANGLE_PLACEHOLDER_RE.fullmatch(cv):
            if s == cv:
                return f"unresolved placeholder matching contract template {cv!r}"

    if s.lower() in EXACT_PLACEHOLDER_LOWER:
        return f"unresolved placeholder token {s!r}"
    if PREFIX_PLACEHOLDER_RE.match(s):
        return f"unresolved placeholder prefix in {s!r}"
    if s in TYPE_PLACEHOLDER_EXACT:
        return f"unresolved type placeholder {s!r}"
    if ANGLE_PLACEHOLDER_RE.fullmatch(s):
        return f"unresolved angle-bracket placeholder {s!r}"
    if PIPE_PLACEHOLDER_3PLUS_RE.fullmatch(s):
        return f"unresolved pipe-delimited enum placeholder {s!r}"
    return None


def _scan_placeholders(obj, path: str, errors: list[str]) -> None:
    if isinstance(obj, str):
        reason = detect_placeholder(obj)
        if reason:
            errors.append(f"{path}: {reason}")
    elif isinstance(obj, list):
        for i, item in enumerate(obj):
            _scan_placeholders(item, f"{path}[{i}]", errors)
    elif isinstance(obj, dict):
        for k, v in obj.items():
            _scan_placeholders(v, f"{path}.{k}" if path else str(k), errors)


def _check_json_schema_node(data, schema: dict, path: str, errors: list[str]) -> None:
    expected_type = schema.get("type")
    if expected_type == "object":
        if not isinstance(data, dict):
            errors.append(f"{path or '<root>'} must be an object per official contract")
            return
        for req_key in schema.get("required", []):
            if req_key not in data:
                errors.append(f"{path or '<root>'} missing required official contract key: {req_key}")
        props = schema.get("properties", {})
        if isinstance(props, dict):
            for k, subschema in props.items():
                if k in data and isinstance(subschema, dict):
                    _check_json_schema_node(data[k], subschema, f"{path}.{k}" if path else k, errors)
    elif expected_type == "array":
        if not isinstance(data, list):
            errors.append(f"{path} must be an array per official contract")
            return
        item_schema = schema.get("items")
        if isinstance(item_schema, dict):
            for i, item in enumerate(data):
                _check_json_schema_node(item, item_schema, f"{path}[{i}]", errors)
    elif expected_type == "string":
        if data is not None and not isinstance(data, str):
            errors.append(f"{path} must be a string per official contract")
    elif expected_type == "integer":
        if data is not None and (not isinstance(data, int) or isinstance(data, bool)):
            errors.append(f"{path} must be an integer per official contract")
    elif expected_type == "number":
        if data is not None and (not isinstance(data, (int, float)) or isinstance(data, bool)):
            errors.append(f"{path} must be a number per official contract")
    elif expected_type == "boolean":
        if data is not None and not isinstance(data, bool):
            errors.append(f"{path} must be a boolean per official contract")

    if "enum" in schema and isinstance(schema["enum"], list):
        if data not in schema["enum"]:
            errors.append(f"{path} value {data!r} not in official contract enum {schema['enum']}")


def _check_template_node(data, template, path: str, errors: list[str]) -> None:
    if isinstance(template, dict):
        if not isinstance(data, dict):
            errors.append(f"{path or '<root>'} must be an object matching official contract")
            return
        for k, tmpl_val in template.items():
            sub_path = f"{path}.{k}" if path else str(k)
            if k not in data:
                errors.append(f"missing official contract key: {sub_path}")
                continue
            _check_template_node(data[k], tmpl_val, sub_path, errors)
    elif isinstance(template, list):
        if not isinstance(data, list):
            errors.append(f"{path} must be a list matching official contract")
            return
        if template and isinstance(template[0], dict):
            for i, item in enumerate(data):
                _check_template_node(item, template[0], f"{path}[{i}]", errors)
        elif template and isinstance(template[0], str):
            for i, item in enumerate(data):
                reason = detect_placeholder(item, template[0])
                if reason:
                    errors.append(f"{path}[{i}]: {reason}")
    elif isinstance(template, str):
        reason = detect_placeholder(data, template)
        if reason:
            errors.append(f"{path}: {reason}")


def validate_official_contract(merged: dict, raw_contract: dict) -> list[str]:
    errors: list[str] = []
    if not isinstance(raw_contract, dict):
        return ["official contract must be a JSON object"]
    if not isinstance(merged, dict):
        return ["merged output must be a JSON object"]

    contract = raw_contract
    expected_case_id = None
    if isinstance(raw_contract.get("output_contract"), dict):
        contract = raw_contract["output_contract"]
        cid = raw_contract.get("case_id")
        if _is_non_empty_str(cid) and detect_placeholder(cid) is None:
            expected_case_id = cid.strip()

    if expected_case_id is not None and "case_id" in merged:
        if merged.get("case_id") != expected_case_id:
            errors.append(
                f"case_id mismatch: output has {merged.get('case_id')!r}, official contract specifies {expected_case_id!r}"
            )

    if contract.get("type") == "object" and isinstance(contract.get("properties"), dict):
        _check_json_schema_node(merged, contract, "", errors)
    else:
        _check_template_node(merged, contract, "", errors)

    if "contract_disclosure" in merged and merged["contract_disclosure"] != "official":
        errors.append("contract_disclosure must be 'official' when validating against an official contract")

    _scan_placeholders(merged, "", errors)
    return errors


def _validate_source_runs(source_runs, errors: list[str]) -> tuple[dict[str, set[str]], list[dict]]:
    source_statuses_by_name: dict[str, set[str]] = {}
    failed_runs: list[dict] = []

    if not isinstance(source_runs, list):
        errors.append("source_runs must be a list")
        return source_statuses_by_name, failed_runs

    for i, run in enumerate(source_runs):
        at = f"source_runs[{i}]"
        if not isinstance(run, dict):
            errors.append(f"{at} must be an object")
            continue

        src = run.get("source")
        if not _is_non_empty_str(src):
            errors.append(f"{at}.source must be a non-empty string")
        auth_basis = run.get("authorization_basis")
        if not _is_non_empty_str(auth_basis):
            errors.append(f"{at}.authorization_basis must be a non-empty string")

        status = run.get("status")
        if status not in SOURCE_STATUSES:
            errors.append(f"{at}.status must be one of {sorted(SOURCE_STATUSES)}")
            continue

        if _is_non_empty_str(src):
            source_statuses_by_name.setdefault(src.strip(), set()).add(status)

        if "query" not in run:
            errors.append(f"{at} missing required key: query")
        elif status not in {"not_authorized", "not_attempted"} and not _is_non_empty_str(run.get("query")):
            errors.append(f"{at}.query must be a non-empty string for status={status!r}")

        has_iter = (
            _is_non_empty_str(run.get("iteration_id"))
            or _is_non_empty_str(run.get("iteration"))
            or (isinstance(run.get("iteration"), int) and not isinstance(run.get("iteration"), bool))
        )
        if not has_iter:
            errors.append(f"{at} must record iteration_id (or iteration)")

        has_page = any(
            k in run and (run[k] is not None or status in {"not_authorized", "not_attempted"})
            for k in ("page", "page_limit", "pagination", "cursor")
        )
        if not has_page:
            errors.append(f"{at} must record page, page_limit, pagination, or cursor info")

        has_time = _is_non_empty_str(run.get("timestamp")) or _is_non_empty_str(run.get("snapshot_version"))
        if not has_time:
            errors.append(f"{at} must record timestamp or snapshot_version")

        if status in RESPONSE_REQUIRED_STATUSES:
            _check_provenance_anchor(run, at, errors)
        elif run.get("response_sha256") is not None and not is_valid_sha256(run.get("response_sha256")):
            errors.append(f"{at}.response_sha256 must be a 64-character hex SHA-256 digest")

        err_val = run.get("error")
        fail_val = run.get("failure_reason")
        exc_val = run.get("exception")
        has_error_detail = any(
            (isinstance(v, str) and v.strip()) or (isinstance(v, (list, dict)) and bool(v))
            for v in (err_val, fail_val, exc_val)
        )
        http_status = run.get("http_status")

        if status == "ok":
            if run.get("authorized") is False:
                errors.append(f"{at} has status='ok' but authorized=false (disguised unauthorized branch)")
            if _is_non_empty_str(auth_basis) and auth_basis.strip().lower() in UNAUTHORIZED_BASIS_VALUES:
                errors.append(f"{at} has status='ok' with unauthorized authorization_basis={auth_basis!r}")
            if isinstance(http_status, int) and not isinstance(http_status, bool) and (http_status < 200 or http_status >= 400):
                errors.append(f"{at} has status='ok' but http_status={http_status} (disguised failure)")
            if has_error_detail:
                errors.append(f"{at} has status='ok' but reports non-empty error/failure_reason/exception")

        if status == "empty":
            rc = run.get("result_count")
            if isinstance(rc, int) and not isinstance(rc, bool) and rc > 0:
                errors.append(f"{at} has status='empty' but result_count={rc}")
            if has_error_detail:
                errors.append(f"{at} has status='empty' but reports non-empty error/failure_reason/exception")

        if status in FAILURE_STATUSES:
            failed_runs.append(run)
            has_reason = any(
                (isinstance(run.get(k), str) and run[k].strip())
                or (isinstance(run.get(k), (list, dict)) and bool(run[k]))
                for k in ("failure_reason", "reason", "error", "limits", "notes")
            )
            if not has_reason:
                errors.append(
                    f"{at} has degraded/failed status={status!r} without failure_reason/reason/error/limits explanation"
                )

    return source_statuses_by_name, failed_runs


def _validate_records(records, source_statuses_by_name: dict[str, set[str]], errors: list[str]) -> None:
    if not isinstance(records, list):
        errors.append("records must be a list")
        return

    seen_record_ids: set[str] = set()
    seen_source_pairs: set[tuple[str, str]] = set()

    for i, rec in enumerate(records):
        at = f"records[{i}]"
        if not isinstance(rec, dict):
            errors.append(f"{at} must be an object")
            continue

        rec_id = rec.get("record_id")
        if not _is_non_empty_str(rec_id):
            errors.append(f"{at}.record_id must be a non-empty string")
        elif rec_id in seen_record_ids:
            errors.append(f"{at}.record_id duplicates earlier record_id: {rec_id}")
        else:
            seen_record_ids.add(rec_id)

        src_recs = rec.get("source_records")
        rec_source_pairs: set[tuple[str, str]] = set()
        if not isinstance(src_recs, list) or not src_recs:
            errors.append(f"{at}.source_records must be a non-empty list")
            src_recs = []
        else:
            for j, sr in enumerate(src_recs):
                sat = f"{at}.source_records[{j}]"
                if not isinstance(sr, dict):
                    errors.append(f"{sat} must be an object")
                    continue
                sname = sr.get("source_name")
                srid = sr.get("source_record_id")
                if not _is_non_empty_str(sname):
                    errors.append(f"{sat}.source_name must be a non-empty string")
                if not _is_non_empty_str(srid):
                    errors.append(f"{sat}.source_record_id must be a non-empty string")
                _check_provenance_anchor(sr, sat, errors)
                if _is_non_empty_str(sname) and _is_non_empty_str(srid):
                    pair = (sname.strip(), srid.strip())
                    if pair in seen_source_pairs:
                        errors.append(f"{sat} duplicates source record {pair} across records")
                    seen_source_pairs.add(pair)
                    rec_source_pairs.add(pair)
                    if source_statuses_by_name and sname.strip() in source_statuses_by_name:
                        st_set = source_statuses_by_name[sname.strip()]
                        if not (st_set & {"ok", "schema_changed"}):
                            errors.append(
                                f"{sat} cites source_name={sname!r} which has no successful source_run (statuses={sorted(st_set)})"
                            )

        conflicts = rec.get("conflicts")
        conflicts_by_field: dict[str, list[dict]] = {}
        if not isinstance(conflicts, list):
            errors.append(f"{at}.conflicts must be a list")
            conflicts = []
        else:
            for j, conf in enumerate(conflicts):
                cat = f"{at}.conflicts[{j}]"
                if not isinstance(conf, dict):
                    errors.append(f"{cat} must be an object")
                    continue
                cfield = conf.get("field")
                if not _is_non_empty_str(cfield):
                    errors.append(f"{cat}.field must be a non-empty string")
                else:
                    conflicts_by_field.setdefault(cfield.strip(), []).append(conf)
                comp = conf.get("competing_values") if "competing_values" in conf else conf.get("values")
                if not isinstance(comp, list) or len(comp) < 2:
                    errors.append(f"{cat}.competing_values must be a list with at least 2 competing entries")
                else:
                    for k, entry in enumerate(comp):
                        eat = f"{cat}.competing_values[{k}]"
                        if not isinstance(entry, dict):
                            errors.append(f"{eat} must be an object")
                            continue
                        if "value" not in entry:
                            errors.append(f"{eat} missing value")
                        if not _is_non_empty_str(entry.get("source_name")):
                            errors.append(f"{eat}.source_name must be a non-empty string")
                        if not _is_non_empty_str(entry.get("source_record_id")):
                            errors.append(f"{eat}.source_record_id must be a non-empty string")
                        _check_provenance_anchor(entry, eat, errors)
                if "selected_value" not in conf:
                    errors.append(f"{cat} missing selected_value (use null if unresolved)")
                res_status = conf.get("resolution_status") or conf.get("resolution_state")
                if not _is_non_empty_str(res_status):
                    errors.append(f"{cat} missing non-empty resolution_status/resolution_state")
                res_reason = conf.get("reason") or conf.get("resolution_reason")
                if not _is_non_empty_str(res_reason):
                    errors.append(f"{cat} missing non-empty reason/resolution_reason")

        fields = rec.get("fields")
        if not isinstance(fields, dict) or not fields:
            errors.append(f"{at}.fields must be a non-empty object mapping canonical fields to provenance entries")
            fields = {}
        else:
            for fname, fobj in fields.items():
                fat = f"{at}.fields.{fname}"
                if not isinstance(fobj, dict):
                    errors.append(f"{fat} must be an object")
                    continue
                for req_key in ("value", "original_value"):
                    if req_key not in fobj:
                        errors.append(f"{fat} missing required key: {req_key}")
                for req_str in ("original_field", "mapping_rule", "source_name", "source_record_id", "selection_reason"):
                    if not _is_non_empty_str(fobj.get(req_str)):
                        errors.append(f"{fat}.{req_str} must be a non-empty string")
                _check_provenance_anchor(fobj, fat, errors)
                sname = fobj.get("source_name")
                srid = fobj.get("source_record_id")
                if _is_non_empty_str(sname) and _is_non_empty_str(srid) and rec_source_pairs:
                    if (sname.strip(), srid.strip()) not in rec_source_pairs:
                        errors.append(
                            f"{fat} cites ({sname}, {srid}) which is not listed in {at}.source_records"
                        )

                if "alternatives" in fobj:
                    alts = fobj["alternatives"]
                    if not isinstance(alts, list):
                        errors.append(f"{fat}.alternatives must be a list")
                    else:
                        for j, alt in enumerate(alts):
                            aat = f"{fat}.alternatives[{j}]"
                            if not isinstance(alt, dict):
                                errors.append(f"{aat} must be an object")
                                continue
                            if "value" not in alt:
                                errors.append(f"{aat} missing value")
                                continue
                            if not _is_non_empty_str(alt.get("source_name")):
                                errors.append(f"{aat}.source_name must be a non-empty string")
                            if not _is_non_empty_str(alt.get("source_record_id")):
                                errors.append(f"{aat}.source_record_id must be a non-empty string")
                            _check_provenance_anchor(alt, aat, errors)

                            if "value" in fobj and not values_equal(alt["value"], fobj["value"]):
                                field_conflicts = conflicts_by_field.get(fname, [])
                                if not field_conflicts:
                                    errors.append(
                                        f"{fat} has disagreeing alternative value without corresponding entry in {at}.conflicts (silent overwrite)"
                                    )
                                else:
                                    preserved = False
                                    for c in field_conflicts:
                                        comp_list = c.get("competing_values") if "competing_values" in c else c.get("values")
                                        if isinstance(comp_list, list) and any(
                                            isinstance(e, dict) and "value" in e and values_equal(e["value"], alt["value"])
                                            for e in comp_list
                                        ):
                                            preserved = True
                                            break
                                    if not preserved:
                                        errors.append(
                                            f"{fat} alternative value {alt['value']!r} is missing from {at}.conflicts competing_values"
                                        )

        identity = rec.get("identity")
        if not isinstance(identity, dict):
            errors.append(f"{at}.identity must be an object")
            continue

        decision = identity.get("decision")
        if decision not in IDENTITY_DECISIONS:
            errors.append(
                f"{at}.identity.decision must be one of {sorted(IDENTITY_DECISIONS)} (got {decision!r})"
            )

        basis_text = " ".join(
            str(identity.get(k, ""))
            for k in ("basis", "match_method", "method")
            if identity.get(k) is not None
        ).lower()
        norm_doi = identity.get("normalized_doi")

        if len(src_recs) > 1:
            if decision != "exact_doi_match":
                errors.append(
                    f"{at} merges {len(src_recs)} source_records with identity.decision={decision!r}; "
                    "only exact normalized DOI equality ('exact_doi_match') may auto-merge"
                )
            if not _is_non_empty_str(norm_doi) or normalize_doi(norm_doi) != norm_doi.strip().lower():
                errors.append(
                    f"{at}.identity.normalized_doi must be a valid canonical normalized DOI when merging multiple source_records"
                )
            if any(term in basis_text for term in HEURISTIC_TERMS):
                errors.append(
                    f"{at}.identity indicates heuristic matching ({basis_text!r}) on an auto-merged record; heuristic pairs must remain manual_review"
                )
            source_dois = identity.get("source_dois") or identity.get("raw_dois")
            if source_dois is not None:
                if not isinstance(source_dois, list) or len(source_dois) < 2:
                    errors.append(f"{at}.identity.source_dois must list DOIs for merged source_records")
                else:
                    for j, dentry in enumerate(source_dois):
                        raw_d = dentry.get("raw_doi") if isinstance(dentry, dict) else dentry
                        nd = normalize_doi(raw_d)
                        if nd is None or (_is_non_empty_str(norm_doi) and nd != norm_doi.strip().lower()):
                            errors.append(
                                f"{at}.identity.source_dois[{j}] ({raw_d!r}) does not normalize to {norm_doi!r}"
                            )
            doi_field = fields.get("doi") if isinstance(fields, dict) else None
            if isinstance(doi_field, dict) and isinstance(doi_field.get("value"), str) and doi_field["value"].strip():
                f_nd = normalize_doi(doi_field["value"])
                if _is_non_empty_str(norm_doi) and f_nd != norm_doi.strip().lower():
                    errors.append(
                        f"{at}.fields.doi ({doi_field['value']!r}) disagrees with identity.normalized_doi ({norm_doi!r})"
                    )
                for alt in doi_field.get("alternatives", []) or []:
                    if isinstance(alt, dict) and isinstance(alt.get("value"), str) and alt["value"].strip():
                        a_nd = normalize_doi(alt["value"])
                        if _is_non_empty_str(norm_doi) and a_nd != norm_doi.strip().lower():
                            errors.append(
                                f"{at} auto-merged records with conflicting DOIs ({norm_doi!r} vs {alt['value']!r})"
                            )
        elif decision == "exact_doi_match":
            if not _is_non_empty_str(norm_doi) or normalize_doi(norm_doi) != norm_doi.strip().lower():
                errors.append(f"{at}.identity.normalized_doi must be a valid normalized DOI for exact_doi_match")
            if any(term in basis_text for term in HEURISTIC_TERMS):
                errors.append(f"{at}.identity cannot claim exact_doi_match with heuristic basis {basis_text!r}")

        if _is_non_empty_str(norm_doi):
            if normalize_doi(norm_doi) != norm_doi.strip().lower():
                errors.append(f"{at}.identity.normalized_doi ({norm_doi!r}) is not a valid canonical normalized DOI")

        candidates = identity.get("manual_review_candidates")
        if candidates is None:
            candidates = identity.get("candidate_matches")
        if candidates is not None:
            if not isinstance(candidates, list):
                errors.append(f"{at}.identity.manual_review_candidates must be a list")
            else:
                for j, cand in enumerate(candidates):
                    cat = f"{at}.identity.manual_review_candidates[{j}]"
                    if not isinstance(cand, dict):
                        errors.append(f"{cat} must be an object")
                        continue
                    if not (_is_non_empty_str(cand.get("candidate_record_id")) or _is_non_empty_str(cand.get("source_record_id"))):
                        errors.append(f"{cat} must identify candidate_record_id or source_record_id")
                    if not (_is_non_empty_str(cand.get("reason")) or _is_non_empty_str(cand.get("basis"))):
                        errors.append(f"{cat} must explain basis or reason")
                    cstatus = cand.get("status")
                    if cstatus is not None and cstatus not in {"manual_review", "doi_conflict"}:
                        errors.append(f"{cat}.status must be 'manual_review' or 'doi_conflict' (got {cstatus!r})")


def validate_merged(data, official_contract=None, strict_local: bool = False) -> list[str]:
    errors: list[str] = []
    if not isinstance(data, dict):
        return ["merged output must be a JSON object"]

    if official_contract is not None:
        errors.extend(validate_official_contract(data, official_contract))

    enforce_local_root = (official_contract is None) or strict_local

    if enforce_local_root:
        for key in LOCAL_TOP_LEVEL_KEYS:
            if key not in data:
                errors.append(f"missing required top-level key: {key}")

    if "case_id" in data:
        if not _is_non_empty_str(data.get("case_id")):
            errors.append("case_id must be a non-empty string")
        else:
            cid_leak = detect_placeholder(data["case_id"])
            if cid_leak:
                errors.append(f"case_id: {cid_leak}")

    if "contract_disclosure" in data:
        if data["contract_disclosure"] not in CONTRACT_DISCLOSURES:
            errors.append(f"contract_disclosure must be one of {sorted(CONTRACT_DISCLOSURES)}")

    parse_status = data.get("parse_status")
    if "parse_status" in data and parse_status not in PARSE_STATUSES:
        errors.append(f"parse_status must be one of {sorted(PARSE_STATUSES)}")

    case_status = data.get("case_status")
    if "case_status" in data and case_status not in CASE_STATUSES:
        errors.append(f"case_status must be one of {sorted(CASE_STATUSES)}")

    if parse_status == "failed" and case_status == "completed":
        errors.append("case_status cannot be 'completed' when parse_status is 'failed'")

    if "scope" in data and not isinstance(data.get("scope"), dict):
        errors.append("scope must be an object")

    missing_info = data.get("missing_information")
    if "missing_information" in data:
        if not isinstance(missing_info, list) or not all(isinstance(x, str) for x in missing_info):
            errors.append("missing_information must be a list of strings")

    source_statuses_by_name: dict[str, set[str]] = {}
    failed_runs: list[dict] = []
    if "source_runs" in data:
        source_statuses_by_name, failed_runs = _validate_source_runs(data["source_runs"], errors)

    if "records" in data:
        _validate_records(data["records"], source_statuses_by_name, errors)

    if case_status == "completed":
        if "source_runs" in data and isinstance(data["source_runs"], list) and not data["source_runs"]:
            errors.append("case_status='completed' requires at least one recorded source_run")
        for run in failed_runs:
            src = run.get("source", "<unknown>")
            st = run.get("status")
            if run.get("critical", True) is not False:
                errors.append(
                    f"case_status cannot be 'completed' while critical source_run {src!r} has status={st!r}; use 'partial', 'blocked', or 'failed'"
                )
            else:
                mi_text = " ".join(missing_info) if isinstance(missing_info, list) else ""
                if not mi_text or (isinstance(src, str) and src.lower() not in mi_text.lower()):
                    errors.append(
                        f"non-critical failed source_run {src!r} ({st}) must be explicitly disclosed in missing_information"
                    )
        if official_contract is None:
            _scan_placeholders(data, "", errors)

    return errors


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("merged", nargs="?", help="UTF-8 JSON merged output file to validate")
    parser.add_argument(
        "--official-contract",
        dest="official_contract",
        default=None,
        help="Optional UTF-8 JSON official contract or case.json containing output_contract",
    )
    parser.add_argument(
        "--strict-local",
        action="store_true",
        help="Enforce all non-official local-interface top-level keys even when --official-contract is supplied",
    )
    parser.add_argument(
        "--normalize-doi",
        dest="normalize_doi_value",
        default=None,
        help="Normalize a single DOI string and print canonical JSON output without reading files",
    )
    args = parser.parse_args(argv)

    if args.normalize_doi_value is not None:
        norm = normalize_doi(args.normalize_doi_value)
        print(
            json.dumps(
                {"raw": args.normalize_doi_value, "normalized_doi": norm, "valid": norm is not None},
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0 if norm is not None else 1

    if not args.merged:
        parser.error("merged JSON file path is required unless --normalize-doi is used")

    try:
        merged_data = json.loads(Path(args.merged).read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        print(f"cannot read merged file: {exc}", file=sys.stderr)
        return 2

    official_contract = None
    if args.official_contract:
        try:
            official_contract = json.loads(Path(args.official_contract).read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError) as exc:
            print(f"cannot read official contract: {exc}", file=sys.stderr)
            return 2

    errors = validate_merged(merged_data, official_contract=official_contract, strict_local=args.strict_local)
    result = {
        "valid": len(errors) == 0,
        "error_count": len(errors),
        "errors": errors,
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
