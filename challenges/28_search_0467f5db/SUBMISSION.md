# Submission: Search Coverage Audit

## 好任务

Search result volume does not show whether a search recovered the literature it was expected to find. This Skill addresses the narrower, testable problem: compare actual supplied search evidence with an independently grounded finite reference set, keep a fixed denominator, show each record's match state, and explain omissions at the level of the query, field, source response, filter, or identity evidence. Missing or inaccessible evidence is kept visible rather than treated as irrelevance.

## 好作品

`SKILL.md` is the reusable runtime procedure. It requires inspection of every actual `/input` item and the actual `output_contract`, uses `/app/work` for evidence ledgers, and writes a contract-valid early partial and final `/app/output/result.json` when the schema allows. It explicitly handles the challenge's attributed source documents, supplied Crossref / Europe PMC / publisher responses, retained reference graph, recorded query/reference/iteration/quality workflows, and organizer-local incremental-import states without promoting local evidence into live or global claims.

`references/coverage-ledger-template.md` is a blank, reusable worksheet for scope, known-set provenance, per-record matching, miss attribution, and iteration gains. `tests/test_coverage_invariants.py` checks only synthetic set arithmetic; it contains no official case answers or source data.

## 好效果

No official fixed case was run in this package-authoring environment, and no benchmark result or improvement is claimed. The test is a synthetic arithmetic guard: the known-set denominator remains fixed, unresolved/unassessed records are not dropped, and a supplementary response earns a gain only when it evidences a newly matched known-set ID. The platform's actual fixed-case runs and comparison determine any measured quality or efficiency gain. No live network search was performed.
