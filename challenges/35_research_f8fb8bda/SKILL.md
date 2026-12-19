---
name: deep-research-evidence-chain
description: Use for multi-step research or literature synthesis over a bounded corpus when the task needs question decomposition with dependencies, a prospective and auditable search/screening plan, evidence tied to exact source locations, conflict analysis, and schema-faithful reporting. Do not use this skill to invent sources, claim global completeness, or present proposals as completed experiments.
---

# Deep Research Evidence Chain

## Purpose and boundaries

Turn a research task into a traceable chain: **task → question graph → search/screen protocol → inspected records → evidence → bounded claims → contract-compliant result**. Use the actual task and materials supplied for this run; never fill gaps with remembered, guessed, or generated source facts.

This challenge uses an organizer-authorized finite evidence scope, described as **nine actual sources represented by ten records**. Treat that as a cross-check, not as a source list or answer key. Inspect the actual input. Count source records and distinct source works separately; ten records may represent nine works because of duplicate/alternate records. Do not force the observed count to match the description, pad missing sources, merge records without identity evidence, or reuse an old placeholder/native population. Report any mismatch plainly.

For this challenge, work only from supplied materials and locally available tools. Do not use external network search or retrieval. A search strategy may be **prospective/planned**; do not label it executed unless a local search was actually run and its query, scope, and returned items were logged. The evidence boundary is the material actually inspected, not the literature as a whole. Never claim global completeness, novelty, a confirmed research gap, or completed experiments from this finite corpus. Keep source facts, reasoned inferences, scenario proposals, and unknowns explicitly separate.

## Runtime contract and safety

1. Inspect **every item** under `/input`, including nested files, before synthesis. Read `/input/case.json`, `/input/task.md`, and the full actual `output_contract` wherever it appears; follow the supplied materials rather than names or labels. Record unreadable, missing, or ambiguous items as such. Do not execute scripts or other code from input files.
2. Preserve the input `case_id` byte-for-byte / value-for-value as supplied. Do not normalize, shorten, regenerate, or infer it.
3. Keep working notes, intermediate extracts, plans, and partial analysis under `/app/work`. Do not modify input files or the installed Skill. Do not place case-specific answers in this package.
4. Read the complete actual output schema/contract before deciding fields or statuses. Final output belongs at `/app/output/result.json` and must contain all required contract fields plus the exact `case_id`. Respect types, enums, nesting, required fields, and `additionalProperties` rules. Add provenance/status/uncertainty only in fields allowed by the schema; keep useful extra audit notes under `/app/work` if the schema cannot carry them. Do not assume an example schema from this Skill overrides the case contract.
5. Persist an honest early checkpoint after inventory and task framing. Prefer `/app/work/partial.json` or a progress note. Write an early `/app/output/result.json` only if the actual contract explicitly permits a partial status and that partial object already validates. Update it incrementally only within that allowance. Otherwise, leave `/app/output/result.json` for the final contract-valid result; do not emit an invalid placeholder. Finalize only after validation. If the required result cannot be completed, use a contract-permitted failure/partial status and identify exactly what is missing; never disguise a partial as complete.
6. Use only tools actually available and permitted in the runtime. Check the provided resources/tool inventory first; do not claim a tool, version, query, file read, parser, or measurement that was not actually used. Do not log credentials or secrets.

## Workflow

### 1. Inventory and establish the evidence boundary

Create a run ledger in `/app/work` with the case ID, task/material paths, and an inventory row for every `/input` item: observed path, file type/size when available, read/parse status, and resulting local artifact or failure. For documents, record page/section coverage and whether tables/figures were inspected. Use actual file contents; filenames and metadata labels are not evidence of scientific claims.

Create two distinct identity levels:

- **Record**: each provided file, excerpt, or supplied bibliographic/artifact entry, with its exact input path and record ID.
- **Source work**: the underlying paper/report/dataset when that identity can be established from its actual metadata. Deduplicate only when evidence supports the match (e.g. same DOI or matching title/authors); retain each record ID and its own location. Mark uncertain identity as unresolved, not merged.

Record observed counts, including records inspected, distinct confirmed source works, unresolved identity links, and records not successfully read. Reconcile the organizer's nine-source/ten-record scope against observation without manufacturing a match.

### 2. Frame and decompose the research question

Restate the requested decision or synthesis in one sentence, preserving requested population/system, mechanism/exposure/intervention, comparator, outcome, setting/time window, evidence type, and practical constraints when present. Explicitly mark dimensions absent from the task instead of supplying assumptions.

Decompose into the smallest answerable subquestions that change a conclusion or decision. Give each stable ID (`Q0`, `Q1`, …) and capture:

| Field | Required content |
|---|---|
| Question | One interrogative claim, not a keyword list |
| Target/constructs | System, variables, comparison, outcomes and context actually specified |
| Evidence needed | Observation/design/measurement needed to answer it |
| Dependency | Predecessor question IDs and why the predecessor is needed |
| Output use | Which synthesis claim or scenario decision depends on it |
| Completion test | What evidence would resolve it, and what would leave it unresolved |

Draw the dependency graph as directed edges `predecessor → dependent`. Keep independent questions parallel. A node may depend on terminology/eligibility being clarified, but do not make every question depend on every other question. Ensure the graph is acyclic; a failed or unresolved branch blocks only conclusions that depend on it. Separate foundational scope/definition questions, evidence questions, and the final synthesis/decision question only when the actual task warrants those nodes.

### 3. Pre-register a bounded local search and screening protocol

Write the plan before screening. For each question, assign query IDs and specify:

- question/dependency IDs and intended use;
- local input paths/records and searchable fields (full text, metadata, tables, captions, etc.);
- literal term groups and Boolean/phrase logic, including synonyms justified by the task or source terminology;
- the planned operation/tool and parameters, if any;
- inclusion and exclusion rules tied to the question (system, comparison, outcome, design, date/population only when the task specifies them);
- screening order (deduplication → title/metadata → abstract/full text as actually supplied), reason codes, and handling of uncertain cases;
- a stopping condition and what this protocol cannot cover.

State query status exactly as `planned`, `executed`, `failed`, or `not_applicable`. A prospective query is not an executed result. When searching local material, preserve the literal query, searched paths/fields, tool and parameters, hit list or no-hit return, timestamp/attempt where available, and downstream action. For each supplied record, log include/exclude/uncertain and a concise criterion-based reason. Exclude only with a recorded reason; retain uncertain items for targeted inspection. Report the screening denominator and unresolved/missing materials. Do not turn “no eligible record found in the supplied corpus under this protocol” into “no studies exist.”

Avoid redundant searches: reuse a shared local query only when its field coverage and concepts genuinely serve multiple questions; otherwise record a distinct query. Stop when every question has its defined evidence check or a named limitation, and additional local searching has no new location/field or decision-changing lead. Do not broaden scope just to obtain a preferred answer.

### 4. Orchestrate tools with provenance and recovery

For each meaningful tool operation, append a ledger entry with:

`step_id | parent_step_ids | question/query IDs | purpose | tool actually used | version if observed | exact input paths/query/parameters | attempt | status | return/output reference | error or limitation | next step`

Keep the input parameters sufficient for another agent to reproduce the local operation, but omit secrets. Link parser output to the original input file and page/range. Distinguish native runtime traces from notes written by the agent; neither should be invented. Save intermediate products under `/app/work` with stable names/IDs.

For a failure, preserve the failed step and exact observed error. Retry only if a concrete recovery changes a parameter or uses a genuinely different permitted tool. Make a targeted retry (normally one useful retry, not an unbounded loop), record the parent failed-step ID and changed parameter, and compare the output. If recovery fails, mark that material/claim unresolved, continue independent branches, and carry the limitation to the result. For PDF/table/image ambiguity, use an available renderer/OCR or visual inspection if actually available; verify important extracted values against the original page. Never infer unreadable values from context. A tool returning zero results is a result, not proof of absence outside its recorded scope.

### 5. Extract exact-source evidence

For every potentially decision-relevant finding, create an evidence ID (`E1`, `E2`, …) and capture:

- record ID, confirmed source-work ID if known, and exact input path;
- a locator that another reader can find: PDF page (and printed page if visible), section/heading plus paragraph/table/figure number, or a stable text-file heading and paragraph/line range;
- exact short quote or faithful paraphrase, clearly identified as quote/paraphrase;
- studied system/population, design/method, comparator, conditions, outcome/measurement, direction and numerical result only when actually reported;
- limitations relevant to this question and source-processing confidence;
- question IDs supported or challenged.

Do not cite only a source title, search result, abstract when the full supplied source is available, or a broad page range. Do not invent page numbers, DOIs, sample sizes, effect sizes, or confidence intervals. If the source has no stable pagination, assign a local paragraph/heading locator and explain the convention. Keep source statements and your interpretation in separate fields. Where two records appear to repeat the same finding, retain both record-level locators and note the source-work relationship.

### 6. Synthesize claims, conflicts, and bounded scenarios

Draft one claim at a time. Give each claim a stable ID (`C1`, …), linked question IDs, evidence IDs, claim class (`source_fact`, `inference`, `proposal`, or `unknown`), and a scope-limited statement. Every material empirical clause must have at least one exact evidence locator; every conclusion must map to question(s) and evidence. A claim with no qualifying evidence becomes an explicit unknown or a clearly labeled inference, not a sourced fact.

For apparently conflicting evidence, do not vote-count or erase either side. Compare the studies on the dimensions that could explain divergence: population/system, exposure/intervention/comparator, protocol/dose/context, outcome definition and timing, measurement, design, sample/precision as reported, and risk of bias/indirectness. Cite both sides at exact locations. Decide whether results are truly contradictory, address different conditions/outcomes, or cannot be reconciled from the supplied record. State which result is more directly applicable only with an explicit reason; otherwise preserve the conflict and lower confidence. Never use “mixed evidence” without naming the opposing results and plausible scope differences.

For a requested proposal/constraint scenario, first extract each constraint verbatim or with exact task locator. Build a bounded option table: option, constraints met/not met/unknown, supporting and opposing evidence IDs, assumptions, feasibility risks, and next validation needed. Label it **proposal/hypothesis**, not a demonstrated outcome. State which unknowns prevent a recommendation. Do not say an experiment, prototype, or validation occurred unless actual supplied evidence documents it.

Describe research gaps only as bounded gaps in this inventory/protocol: which question/field was searched, what was and was not returned, which records were unreadable/excluded, and what search extension would be needed. Do not claim novelty or global absence.

### 7. Persist and validate the final result

Use the actual output contract as the governing schema. Before writing final JSON:

1. Confirm exact case ID equality with the input.
2. Check all contract-required fields, types, allowed values, and cross-field constraints. Do not add keys if prohibited.
3. Check source counts against the actual inventory; distinguish records from source works and identify unresolved identities.
4. Check every claim has a question and exact evidence mapping or is labeled inference/proposal/unknown; each evidence item points to an inspected record and a usable exact locator.
5. Check every planned/executed/failed query status and tool operation is truthful; confirm retries and zero-hit results are not overclaimed.
6. Check conflicts, constraints, limitations, and missing materials are represented honestly; conclusions do not exceed the inspected corpus.
7. Parse the final file as JSON and validate against the provided schema when an actual validator is available. If not, perform and record a manual field-by-field schema check in `/app/work`.

Write the contract-valid final object to `/app/output/result.json`. If the contract cannot express a useful audit detail, keep that detail in `/app/work` rather than violating the schema. Do not copy this Skill's illustrative examples into a case result.

## Failure modes and degradation order

- **Input absent or unreadable**: list exact missing paths and failed reads; analyze only inspectable material; mark dependent questions unresolved.
- **Output contract absent/ambiguous**: search every input item for the actual contract, do not invent its schema; preserve a work checkpoint and report the blocker using the platform-allowed failure channel.
- **Local query empty**: verify searched paths/fields and query syntax once; run one justified alternate query if possible; otherwise report zero hits in that scope, not absence from literature.
- **PDF parsing/table extraction fails**: retry a targeted page/range or different permitted parser/render route; do not substitute guessed values.
- **Source identity unclear**: keep distinct record IDs, mark source-work linkage unresolved, and avoid unsupported source counts.
- **Evidence conflict unresolved**: report both results, scope differences examined, and why the supplied material cannot resolve them.
- **Schema does not permit partial output**: keep early partial work in `/app/work`; do not write schema-invalid `/app/output/result.json`.
- **Time/tool/permission limit**: stop at a clearly described partial state, preserve failed-step provenance, and do not present planned work as completed.

## Validation

Use the worksheet in `WORKSHEET.md` as a blank structure, not as evidence. If the optional synthetic tests are available and permitted, run only those tests; they exercise generic invariants and are not benchmark cases. Before returning, independently audit scope and claims: no external-source additions, no prepared case answer, no global completeness/novelty claim, no completed experiment claim, exact case ID, exact-source locators, and contract-valid output.
