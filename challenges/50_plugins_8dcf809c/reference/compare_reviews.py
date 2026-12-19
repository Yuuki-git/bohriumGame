"""Protocol-neutral, in-memory comparison core; not a Science Space adapter."""

from collections.abc import Mapping

_ALLOWED_DECISIONS = frozenset({"include", "exclude", "uncertain"})


def _require_mapping(value, where):
    if not isinstance(value, Mapping):
        raise ValueError(f"{where} must be a mapping")
    return value


def _format_keys(keys):
    """Format arbitrary mapping keys without assuming mutually comparable types."""
    ordered = sorted(keys, key=lambda key: (type(key).__name__, repr(key)))
    return ", ".join(repr(key) for key in ordered)


def _require_keys(value, required, optional=(), where="object"):
    keys = set(value)
    required = set(required)
    allowed = required | set(optional)
    missing = required - keys
    extra = keys - allowed
    if missing:
        raise ValueError(f"{where} is missing required field(s): {_format_keys(missing)}")
    if extra:
        raise ValueError(f"{where} has unknown field(s): {_format_keys(extra)}")


def _require_nonempty_string(value, where):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{where} must be a non-empty string")
    return value


def compare_reviews(payload):
    """Compare exactly two independent review sets without resolving conflicts.

    The accepted mapping and returned report are described in
    ``ADAPTER_CONTRACT.md``. This function has no file, network, client, or
    persistence side effects and does not authenticate reviewer labels.
    """
    payload = _require_mapping(payload, "payload")
    _require_keys(
        payload,
        required=("task_id", "record_ids", "reviewers"),
        where="payload",
    )
    task_id = _require_nonempty_string(payload["task_id"], "task_id")

    record_ids = payload["record_ids"]
    if not isinstance(record_ids, list):
        raise ValueError("record_ids must be a list")
    universe = set()
    for index, record_id in enumerate(record_ids):
        record_id = _require_nonempty_string(record_id, f"record_ids[{index}]")
        if record_id in universe:
            raise ValueError(f"duplicate record ID in record_ids: {record_id!r}")
        universe.add(record_id)

    reviewers = payload["reviewers"]
    if not isinstance(reviewers, list) or len(reviewers) != 2:
        raise ValueError("reviewers must be a list containing exactly two reviewers")

    by_reviewer = {}
    for reviewer_index, raw_reviewer in enumerate(reviewers):
        reviewer = _require_mapping(raw_reviewer, f"reviewers[{reviewer_index}]")
        _require_keys(
            reviewer,
            required=("reviewer_id", "decisions"),
            where=f"reviewers[{reviewer_index}]",
        )
        reviewer_id = _require_nonempty_string(
            reviewer["reviewer_id"], f"reviewers[{reviewer_index}].reviewer_id"
        )
        if reviewer_id in by_reviewer:
            raise ValueError(f"reviewer_id values must be distinct: {reviewer_id!r}")

        decisions = reviewer["decisions"]
        if not isinstance(decisions, list):
            raise ValueError(f"decisions for reviewer {reviewer_id!r} must be a list")
        indexed_decisions = {}
        for decision_index, raw_decision in enumerate(decisions):
            where = f"reviewers[{reviewer_index}].decisions[{decision_index}]"
            decision = _require_mapping(raw_decision, where)
            _require_keys(
                decision,
                required=("record_id", "decision"),
                optional=("rationale",),
                where=where,
            )
            record_id = _require_nonempty_string(
                decision["record_id"], f"{where}.record_id"
            )
            if record_id not in universe:
                raise ValueError(f"{where}.record_id is not in record_ids: {record_id!r}")
            if record_id in indexed_decisions:
                raise ValueError(
                    f"reviewer {reviewer_id!r} has duplicate decision for {record_id!r}"
                )

            choice = decision["decision"]
            if not isinstance(choice, str) or choice not in _ALLOWED_DECISIONS:
                raise ValueError(
                    f"{where}.decision must be one of: "
                    f"{', '.join(sorted(_ALLOWED_DECISIONS))}"
                )
            if "rationale" in decision and not isinstance(decision["rationale"], str):
                raise ValueError(f"{where}.rationale must be a string when supplied")

            normalized = {"decision": choice}
            if "rationale" in decision:
                normalized["rationale"] = decision["rationale"]
            indexed_decisions[record_id] = normalized

        by_reviewer[reviewer_id] = indexed_decisions

    reviewer_ids = sorted(by_reviewer)
    items = []
    counts = {
        "agreement": 0,
        "disagreement": 0,
        "missing_review": 0,
        "unreviewed_by_both": 0,
    }

    for record_id in sorted(universe):
        reviews = {
            reviewer_id: by_reviewer[reviewer_id].get(record_id)
            for reviewer_id in reviewer_ids
        }
        present = [review for review in reviews.values() if review is not None]
        if len(present) == 0:
            status = "unreviewed_by_both"
        elif len(present) == 1:
            status = "missing_review"
        elif present[0]["decision"] == present[1]["decision"]:
            status = "agreement"
        else:
            status = "disagreement"
        counts[status] += 1
        items.append({"record_id": record_id, "status": status, "reviews": reviews})

    return {
        "task_id": task_id,
        "reviewer_ids": reviewer_ids,
        "items": items,
        "summary": counts,
    }
