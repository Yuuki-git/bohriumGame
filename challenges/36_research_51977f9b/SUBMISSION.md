# Submission: Auditable systematic-review workflow

## 好任务 — the problem this addresses

A literature review is not reproducible if its search is only a keyword, eligibility rules shift during screening, exclusions lack reasons, appraisal has no item-level basis, or the final claims cannot be traced to source locations. This Skill provides a consistent audit trail from a structured research question through prospective protocol, search strategy, record/full-text screening, appropriate appraisal, evidence extraction, and bounded synthesis. It is especially useful where the evidence set is finite, mixed-design, partly inaccessible, or intended to inform a bounded proposal rather than establish a global conclusion.

## 好作品 — how to use it

Load `SKILL.md` as the task Skill and provide the actual case files and question. The Skill instructs the agent to inspect every `/input` item and the full live `output_contract`, preserve the exact `case_id`, work under `/app/work`, checkpoint an honest partial and final contract-compliant `/app/output/result.json`, and put any permitted supporting editable ledgers under `/app/output`.

The workflow structures the question using a suitable framework, freezes versioned eligibility criteria before screening, records a database-specific search protocol separately from execution, tracks every record through title/abstract and full-text decisions with coded reasons, evaluates each included design using an appropriate appraisal approach, and anchors each material claim to exact source locations. It retains conflicts, unresolved items, gaps, amendments, and failure/stop states. `references/review-ledger.md` is a blank reusable planning and audit template, not a populated case answer. The Skill includes a clearly synthetic-only minimal invocation illustration.

The operating boundary is supplied evidence plus authorized, locally available tools. It does not make external network requests by default, claim a planned search was run, infer global completeness or novelty from a finite packet, import old placeholder populations, or represent a proposed scenario as an experiment. The official output schema always comes from the live case, never this package's template.

## 好效果 — evidence and comparison status

This package supplies a workflow, reusable blank ledger, and synthetic structural tests. The tests do not contain organizer answers or source records. No official fixed case was run during package authoring; therefore there is no measured comparison against a baseline agent, no claimed accuracy/efficiency gain, and no benchmark score. Any such assessment must come from the platform's actual same-input evaluation and traces. The preflight and local structural tests validate package shape and guidance coverage only; they do not prove domain correctness, retrieval completeness, or real-case performance.
