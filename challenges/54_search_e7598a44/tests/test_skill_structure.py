"""Local structural checks only; no source data, search, or network access."""
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]


def read(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8")


def test_skill_frontmatter_and_runtime_contract():
    text = read("SKILL.md")
    assert text.startswith("---\nname: research-question-search-audit\n")
    assert re.search(r"\ndescription:\s+>-", text[:1200])
    for required in (
        "/input/case.json",
        "/input/task.md",
        "every item under `/input`",
        "complete official `output_contract`",
        "`case_id`",
        "/app/work",
        "/app/output/result.json",
        "save an honest partial early",
    ):
        assert required in text, required


def test_skill_covers_search_and_evidence_audit():
    text = read("SKILL.md")
    for required in (
        "nine",
        "Crossref / Europe PMC / publisher",
        "multilingual equivalents",
        "dependency-aware retrieval plan",
        "actual request and response",
        "newly present locally",
        "Stop",
        "Escalate",
        "global completeness/recall",
    ):
        assert required.lower() in text.lower(), required


def test_worksheet_is_blank_and_non_official():
    text = read("references/search-audit-ledger.md")
    assert "blank, non-official" in text
    for heading in (
        "## A. Case and contract gate",
        "## B. Complete input inventory",
        "## C. Question decomposition and retrieval plan",
        "## D. Term and variant ledger",
        "## E. Query iteration history",
        "## F. Response, source record, and evidence map",
        "## G. Reference evidence",
        "## H. Organizer-local import-state comparison",
        "## I. Stop, quality, escalation, and change log",
    ):
        assert heading in text, heading
    assert "[actual" in text
    assert "SYNTH-" not in text


def test_submission_disclaims_case_answers_and_unrun_evaluation():
    text = read("SUBMISSION.md")
    assert "合成调用示例" in text
    assert "非题目案例" in text
    assert "未运行平台固定案例" in text
    assert "不声称" in text


if __name__ == "__main__":
    for check in (
        test_skill_frontmatter_and_runtime_contract,
        test_skill_covers_search_and_evidence_audit,
        test_worksheet_is_blank_and_non_official,
        test_submission_disclaims_case_answers_and_unrun_evaluation,
    ):
        check()
    print("4 structural checks passed")
