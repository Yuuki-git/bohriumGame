"""Synthetic-only arithmetic checks; no challenge-case records or answers."""


def coverage(known, confirmed):
    if not known:
        return None
    return len(known & confirmed) / len(known)


def main():
    # Synthetic IDs only. Unassessed and ambiguous records remain in the denominator.
    known = {"SYN-A", "SYN-B", "SYN-C"}
    baseline = {"SYN-A"}
    unassessed = {"SYN-B"}
    ambiguous = {"SYN-C"}

    assert len(known) == 3
    assert coverage(known, baseline) == 1 / 3
    assert unassessed <= known and ambiguous <= known

    # Re-querying an already matched work produces no measured benefit.
    repeated_response = {"SYN-A"}
    repeated_new = (repeated_response & known) - baseline
    assert repeated_new == set()
    assert coverage(known, baseline | repeated_response) == 1 / 3

    # Only a newly evidenced, definite known-set match earns incremental gain.
    supplementary_response = {"SYN-A", "SYN-C"}
    new = (supplementary_response & known) - baseline
    assert new == {"SYN-C"}
    assert coverage(known, baseline | new) == 2 / 3
    assert len(known) == 3  # Supplementary retrieval never changes the denominator.

    # An empty known set has no defined coverage percentage.
    assert coverage(set(), set()) is None
    print("Synthetic coverage invariants: PASS")


if __name__ == "__main__":
    main()
