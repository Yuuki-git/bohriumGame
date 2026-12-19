"""Pure, fail-closed helpers for the organizer-authorized repair workflow.

No files, services, indexes, permissions, transactions, or network resources are
accessed. Mutations must use the actual runtime's documented interfaces.
"""
from __future__ import annotations

from collections.abc import Iterable, Mapping
import hashlib
import json
import math
from typing import Any

_ALLOWED_OPERATORS = {"eq", "in", "gte", "lte"}


def _same_typed_value(left: Any, right: Any) -> bool:
    """Compare without Python's bool/int equivalence or implicit coercion."""
    return type(left) is type(right) and left == right


def hard_filters_match(
    observed_metadata: Mapping[str, Any],
    constraints: Iterable[Mapping[str, Any]],
) -> bool:
    """Fail closed when observed metadata is missing or mismatched.

    Constraints require ``field``, ``operator`` and ``value``. Supported operators
    are exact typed equality, membership in an explicit list, and numeric inclusive
    bounds. No aliases, normalization, ACL decision, or field schema are inferred.
    """
    for item in constraints:
        if not isinstance(item, Mapping):
            raise TypeError("each constraint must be a mapping")
        if not {"field", "operator", "value"}.issubset(item):
            raise ValueError("constraint requires field, operator, and value")
        field = item["field"]
        operator = item["operator"]
        expected = item["value"]
        if not isinstance(field, str) or not field:
            raise ValueError("field must be a non-empty observed field name")
        if operator not in _ALLOWED_OPERATORS:
            raise ValueError(f"unsupported hard-filter operator: {operator!r}")
        if field not in observed_metadata:
            return False
        actual = observed_metadata[field]
        if actual is None:
            return False
        if operator == "eq":
            if not _same_typed_value(actual, expected):
                return False
        elif operator == "in":
            if not isinstance(expected, (list, tuple)):
                raise ValueError("in operator requires a list or tuple value")
            if not any(_same_typed_value(actual, choice) for choice in expected):
                return False
        else:
            if (
                isinstance(actual, bool)
                or isinstance(expected, bool)
                or not isinstance(actual, (int, float))
                or not isinstance(expected, (int, float))
            ):
                return False
            if any(isinstance(value, float) and not math.isfinite(value) for value in (actual, expected)):
                return False
            if operator == "gte" and actual < expected:
                return False
            if operator == "lte" and actual > expected:
                return False
    return True


def classify_search_state(
    *,
    in_scope: bool,
    permission: str,
    index_state: str,
    query_state: str,
    coverage_complete: bool,
    candidate_count: int | None,
) -> str:
    """Distinguish complete empty results from access/index/search failures."""
    if permission not in {"allowed", "denied", "unknown"}:
        raise ValueError("permission must be allowed, denied, or unknown")
    if index_state not in {"available", "not_indexed", "unavailable", "unknown"}:
        raise ValueError("invalid index_state")
    if query_state not in {"not_attempted", "complete", "partial", "failed"}:
        raise ValueError("invalid query_state")
    if candidate_count is not None and (
        isinstance(candidate_count, bool)
        or not isinstance(candidate_count, int)
        or candidate_count < 0
    ):
        raise ValueError("candidate_count must be a non-negative integer or None")
    if not in_scope:
        return "out_of_scope"
    if permission == "denied":
        return "inaccessible"
    if permission == "unknown":
        return "permission_unknown"
    if index_state == "not_indexed":
        return "not_indexed_confirmed"
    if index_state == "unavailable":
        return "index_unavailable"
    if index_state == "unknown":
        return "index_state_unknown"
    if query_state == "failed":
        return "retrieval_failed"
    if query_state == "not_attempted":
        return "not_attempted"
    if query_state == "partial" or not coverage_complete or candidate_count is None:
        return "partial"
    return "empty" if candidate_count == 0 else "hits_observed"


def expected_document_count_state(observed_count: int | None, expected_count: int = 9) -> str:
    """Compare observed inventory to the workorder's expected nine, never pad it."""
    for name, value in (("observed_count", observed_count), ("expected_count", expected_count)):
        if value is not None and (
            isinstance(value, bool) or not isinstance(value, int) or value < 0
        ):
            raise ValueError(f"{name} must be a non-negative integer or None")
    if observed_count is None:
        return "count_unknown"
    return "count_matches_workorder" if observed_count == expected_count else "count_mismatch"


def sha256_bytes(data: bytes) -> str:
    """Hash caller-supplied bytes; this helper does not read source files."""
    if not isinstance(data, bytes):
        raise TypeError("data must be bytes")
    return hashlib.sha256(data).hexdigest()


def classify_operation_readback(
    *,
    current_hash: str | None,
    before_hash: str | None,
    expected_after_hash: str | None,
    readback_complete: bool,
) -> str:
    """Classify a real read-back against ledger pre/post-image hashes."""
    if not readback_complete or current_hash is None or before_hash is None or expected_after_hash is None:
        return "unknown"
    if before_hash == expected_after_hash and current_hash == before_hash:
        return "verified_noop"
    if current_hash == expected_after_hash:
        return "applied_and_verified"
    if current_hash == before_hash:
        return "not_applied"
    return "conflict"


def restore_is_safe(
    *,
    current_hash: str | None,
    recorded_post_hash: str | None,
    operation_owned_and_verified: bool,
) -> bool:
    """Permit restore only when this run owns the exact current post-image."""
    return bool(
        operation_owned_and_verified
        and current_hash is not None
        and recorded_post_hash is not None
        and current_hash == recorded_post_hash
    )


def stable_operation_key(
    *,
    case_id: str,
    run_id: str,
    action: str,
    target_locator: str,
    source_sha256: str = "",
) -> str:
    """Deterministic ledger key for a retried operation within the same run."""
    values = (case_id, run_id, action, target_locator, source_sha256)
    if any(not isinstance(value, str) for value in values):
        raise TypeError("operation key components must be strings")
    if any(not value for value in values[:4]):
        raise ValueError("case_id, run_id, action, and target_locator are required")
    payload = json.dumps(values, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()
