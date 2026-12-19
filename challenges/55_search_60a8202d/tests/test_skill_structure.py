"""Synthetic-only structural checks; no papers, case data, or network calls."""
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]


def read(relative_path: str) -> str:
    return (ROOT / relative_path).read_text(encoding="utf-8")


def test_frontmatter_and_runtime_contract():
    text = read("SKILL.md")
    assert text.startswith("---\nname: citation-reference-tracing\n")
    assert re.search(r"\ndescription:\s+>-", text[:1000])
    for required in (
        "/input/case.json",
        "/input/task.md",
        "every item under `/input`",
        "complete official `output_contract`",
        "exact `case_id`",
        "/app/work",
        "/app/output/result.json",
        "honest partial",
    ):
        assert required in text, required


def test_edge_direction_and_traversal_are_distinct():
    text = read("SKILL.md")
    for required in (
        "citing item → cited target",
        "Backward/reference traversal",
        "Forward/citing traversal",
        "direction-unknown",
        "stored edge",
        "source semantics",
    ):
        assert required.lower() in text.lower(), required


def test_related_signals_and_identity_are_conservative():
    text = read("SKILL.md")
    for required in (
        "co-citation",
        "bibliographic coupling",
        "not a citation edge",
        "Exact equality",
        "Similar titles",
        "version",
        "field-level conflicts",
    ):
        assert required.lower() in text.lower(), required
    assert "Do not prioritize by citation counts" in text
    assert "An incomplete graph is not exhaustive" in text


def test_ledger_is_blank_and_captures_edge_evidence():
    text = read("references/citation-tracing-ledger.md")
    assert "blank, non-official" in text
    for required in (
        "## E. Directed citation-edge ledger",
        "## F. Identity and version links",
        "## G. Related-work signals (not citation edges)",
        "## H. Expansion and explainable paths",
        "## I. Field-level conflicts, coverage, and local states",
        "citing item → cited target",
        "Source/response ID",
        "Evidence locator",
    ):
        assert required in text, required
    assert "SYNTHETIC-" not in text
    assert "actual edge]" in text


def test_submission_uses_only_synthetic_example_and_disclaims_evaluation():
    text = read("SUBMISSION.md")
    assert "合成结构演示" in text
    assert "SYNTHETIC-A" in text and "SYNTHETIC-B" in text
    assert "不对应任何真实论文" in text
    assert "不是 result.json 模板" in text
    assert "未运行平台固定案例" in text
    assert "不声称" in text


if __name__ == "__main__":
    checks = (
        test_frontmatter_and_runtime_contract,
        test_edge_direction_and_traversal_are_distinct,
        test_related_signals_and_identity_are_conservative,
        test_ledger_is_blank_and_captures_edge_evidence,
        test_submission_uses_only_synthetic_example_and_disclaims_evaluation,
    )
    for check in checks:
        check()
    print("5 synthetic-only structural checks passed")
