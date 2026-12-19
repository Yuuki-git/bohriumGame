"""Synthetic-only structure checks; no case papers, source calls, or expected answers."""
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SKILL = (ROOT / "SKILL.md").read_text(encoding="utf-8")
TEMPLATE = (ROOT / "references" / "trace-ledger-template.md").read_text(encoding="utf-8")


def test_skill_runtime_and_workflows_are_present():
    for phrase in (
        "name: source-bounded-literature-tracking",
        "output_contract",
        "every item under `/input`",
        "/app/work",
        "/app/output/result.json",
        "Crossref",
        "Europe PMC",
        "organizer-local",
        "reference graph",
        "## Workflow",
        "## Validation",
        "## Failure modes",
    ):
        assert phrase.lower() in SKILL.lower(), phrase


def test_template_keeps_provenance_and_local_scope():
    for phrase in (
        "not the case's `output_contract`",
        "Exact query/request",
        "response locator",
        "citing record → cited target",
        "Prior snapshot/state ID",
        "Safe conclusion (local only)",
        "Do not calculate or report citation counts",
    ):
        assert phrase.lower() in TEMPLATE.lower(), phrase


def test_synthetic_graph_and_import_delta_do_not_claim_global_novelty():
    # Names and values below are invented test tokens, not literature records.
    before = {"SYN-DOC-A": {"local_state": "seen"}}
    after = {
        "SYN-DOC-A": {"local_state": "seen"},
        "SYN-DOC-B": {"local_state": "imported"},
    }
    synthetic_edges = [
        {"citing": "SYN-DOC-A", "cited": "SYN-DOC-B", "locator": "synthetic edge"}
    ]

    assert all(edge["citing"] in after and edge["cited"] in after for edge in synthetic_edges)
    assert all(edge["locator"] for edge in synthetic_edges)
    local_additions = set(after) - set(before)
    assert local_additions == {"SYN-DOC-B"}
    # Local appearance establishes only local snapshot presence, not publication novelty.
    assert "globally_new" not in after["SYN-DOC-B"]
