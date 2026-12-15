---
name: academic-presentation-organization
description: Turn supplied research papers and study materials into audience- and time-adapted academic talks, with an editable deck, slide-level evidence mapping, nonredundant speaker notes, Q&A preparation, and render/provenance checks. Use when organizing a research presentation from actual source materials; not for paper summarization alone, scientific figure production, or manuscript drafting.
---

# Academic Presentation Organization

Build a talk that serves a stated audience and purpose within the actual time and page constraints. Every scientific claim must be traceable to supplied sources, and the strength of the wording must not exceed the evidence. Deliver an editable presentation and a checkable record of its sources, notes, template, and export status. This Skill organizes research for oral communication; it does not independently validate the science or replace a paper review.

## Invoke and establish the case

Invoke `/academic-presentation-organization` with the source material and, when known, the talk purpose, audience, duration, page limit, and desired template or starting deck. A concise request can use placeholders rather than inventing values: “Organize the supplied materials for [audience] as a [duration]-minute talk, respecting [page limit] and [template/deck, if supplied].” In an evaluation harness, follow its supplied case files instead of asking for or assuming a prewritten case.

For Harbor runs (the harness loads this Skill at `/skills/weekly-skill`):

1. Read `/input/case.json` and `/input/task.md` first, then inspect the actual files and directories provided as research resources. Parse the case and contract; do not infer study contents from filenames, challenge requirements, prior cases, or examples. Process only the current case. Never create or use pre-answer cases, hidden tests, made-up scores, or presumed results from other runs.
2. Extract the exact `case_id`, full `output_contract` value, stated purpose, audience, time allowance, page constraints, required deliverables, and source/inference rules. Treat the case/task as controlling when they are more specific. Record which constraints are stated, derived, missing, or conflicting. Never silently fill a missing value with a guess. If clarification is available and a missing value materially changes the talk, ask; otherwise proceed only with a clearly labeled, conservative operational assumption and preserve the unresolved uncertainty.
3. Use `/app/work` for intermediate work and `/app/output` for deliverables. Create directories only as needed; do not modify the inputs. Keep the editable deck, rendered preview(s), slide evidence map, notes/script, and provenance/QA record in output, using filenames that can be linked from the result manifest. Do not use symlinks or invent unavailable files.

For non-Harbor use, inspect the actual supplied files and workspace, then follow the same source and output discipline at the user’s requested location. Do not assume Harbor paths exist outside that harness.

## Runtime dependencies and Harbor limits

This Skill directory contains no bundled scripts, template assets, or third-party package dependencies. The presentation deck/template, editing and rendering tools, and their versions must come from the actual run environment and supplied resources (including `resources.yaml` when present). Inspect and verify them for each run; do not assume a package is installed, install an unrequested dependency, or invent a version. If a required capability is unavailable, report its impact and mark the result partial or blocked.

For Harbor, stay within the supplied limits: at most 50 UTF-8 text files, 500 KB per file, 2 MB total, and no symlinks; at most 64 model requests, 900 seconds, and 16,384 tokens per response including reasoning. Track time and requests, save genuine partial work before a limit is reached, and return only artifacts actually completed. Preserve the full live `output_contract` and exact `case_id`; if limits or missing inputs prevent completion, report `partial` or `blocked` according to the actual work and contract rather than fabricating outputs.

## Build the talk from evidence

### 1. Read and inventory source material

Open the source files, not just abstracts, summaries, filenames, or extracted snippets when fuller material is available. Identify each item’s type, authorship, date/version if present, relevant location (page, section, figure/table/panel, supplement, or slide), and any access or rendering limitations. For papers, distinguish the authors’ reported results from their interpretation. For data, inspect labels, units, denominators, controls, and relevant methods before restating results. Use a source figure/table only when its meaning and context can be read; do not reconstruct missing values or imply that an unreadable image was inspected.

Create a compact claim-to-slide ledger before drafting for points needed in the main talk or contract-required backup/Q&A preparation. Add optional points only when selected for use, rather than cataloguing every likely question. Capture:

- proposed claim in plain language and its audience relevance;
- exact source file and locator, plus a short quote or faithful paraphrase where useful;
- evidence kind (for example, direct result, author interpretation, background source, or presentation-level inference);
- support/limitations and any uncertainty that changes the claim;
- intended slide or Q&A use.

Reuse this ledger as the slide plan and final evidence map when the output contract permits; do not create separate records that repeat the same claim, source, and caveat. Retain rejected candidate points only when their omission materially affects the talk or explains a consequential choice.

Keep sources distinct. A review’s statement is not a primary result; a correlation is not a causal mechanism; a proposed model is not demonstrated; an absent result is not evidence of absence. Do not add external citations unless the task requests them and they are actually retrieved and verified. Never invent references, page numbers, quotations, data, figures, sample sizes, statistical results, or causal language.

### 2. Set a feasible communication plan

State the talk goal as an observable audience outcome (what listeners should understand, evaluate, or decide), using the case’s purpose rather than imposing a generic “summarize the paper” goal. Describe the audience’s relevant prior knowledge and likely concerns from supplied context. If these are not specified, label any working audience model as an assumption, not a fact.

Translate the stated speaking time and slide/page limit into a feasible, compact plan: record the talk goal, audience/prior-knowledge model (label assumptions), usable speaking minutes after any required Q&A or transitions, main-slide count versus limit, and per-slide purpose, claim, evidence locator, and time allocation whose total fits. Allow more time for dense methods, complex figures, and equations. If the plan does not fit, trim or merge lower-priority material before adding slides; seek clarification only when the conflict would materially change the goal and clarification is available, otherwise disclose the unresolved infeasibility. Do not promise a fixed count when none is set or claim feasibility after cramming. Keep optional backups outside a stated main-talk limit unless the contract says otherwise. Put this plan in a contract-compatible plan, evidence map, or QA/provenance artifact, reusing the same ledger rather than duplicating records; do not add a standalone schema unless the contract requires one. Under tight time/request caps, first produce a minimally complete, source-grounded version of every contract-required artifact, then perform required render/QA checks, and only then spend remaining budget on visual polish or optional backups; optional refinement must not displace a required output.

### 3. Choose a narrative, not a paper outline

Arrange slides around the audience’s question: why the problem matters, what gap or decision motivates the work, what was tested or built, what the evidence shows, how strongly it supports the conclusion, and what remains uncertain or useful next. Close the loop by answering the opening question against the stated talk goal, with the strongest warranted conclusion and its material boundary; do not introduce a new unsupported thesis at the end. Reorder or combine source material when it improves comprehension; do not mechanically reproduce manuscript section order. Include only background and methods needed to understand and judge the central result. Keep limitations visible where they qualify a claim, rather than burying them in a generic closing slide.

Before creating slides, make a slide plan with sequence, purpose, one primary claim, evidence locator(s), intended visual, approximate speaking time, and any transition. Each slide must have one defensible main claim. Supporting details may explain it, but must not introduce a second competing thesis. Use claim-style titles when they can be stated accurately; use neutral descriptive titles when the evidence does not support a stronger conclusion. Remove repeated claims and duplicated figures unless repetition has a clear teaching purpose.

### 4. Match claims and evidence

Use a consistent qualitative strength label in the evidence map, not a fabricated numeric score. For example:

- **Directly shown:** the supplied data or result directly reports the point, with the relevant design and caveats available.
- **Supported interpretation:** a reasonable interpretation made by the source authors, identified as their interpretation.
- **Tentative/inferred:** an implication or synthesis that is not directly tested; label it as a hypothesis or inference and show the reasoning.
- **Not established:** the available materials do not answer the question or cannot support the proposed wording; omit it or state the limit.

Do not label the whole study “strong” or “weak” without explaining which result and design support that judgment. Preserve uncertainty, null findings, conflicting evidence, controls, and important scope boundaries. Use only figures/tables that are present in the source or genuinely created from supplied data with a reproducible mapping. Preserve units, groups, axes, legends, and attribution. If image resolution, formula rendering, or source extraction prevents reliable reading, record the limitation and avoid re-creating uncertain details.

### 5. Write distinct speaker notes and prepare questions

Place concise speaker notes in the editable deck when supported by the real tool. Provide a separate notes/script artifact when required by the task or when the deck cannot retain notes; otherwise treat it as an optional review export under the same required-artifacts-first priority, reusing the notes rather than writing a second script. Notes should add spoken explanation: context, how to read the figure, definitions, transitions, emphasis, caveats, and timing. They must not merely repeat slide text. Align notes with the slide’s claim and source map; mark a proposed explanation as an inference, not as an author-reported fact. Do not invent quotations or scripted data explanations.

Anticipate likely questions from the stated audience and the actual material, especially about design, controls, mechanism, alternative explanations, uncertainty, generalizability, limitations, and next steps. Prepare short answers with exact source locators and a boundary on what the evidence cannot answer. When a useful answer needs detail, create an optional backup slide tied to its source. If the material cannot answer a question, say so; do not manufacture a plausible answer. Keep Q&A prep separate from the main slide sequence and within any supplied page rules.

## Edit the real deck/template and verify the output

Inspect any supplied starting deck and template before editing: record the actual file, slide size/aspect ratio, layouts, theme, typography, notes support, and constraints that materially affect the result. Preserve useful branding and layout conventions. Work on a copy unless explicitly asked to modify the supplied original. Do not claim use of a template, font, renderer, or feature unless it was actually present and used. If the case provides a master/template or starting deck, prioritize that real file. If the task requires one but it is missing or unreadable, record the blocker and mark the run partial or blocked; do not silently fall back to a self-made template. Make a restrained, editable design only when no template/deck is supplied or required, and do not call it an institutional or official template.

Use the actual available presentation software or code library only after confirming it exists and can produce an editable deck. Do not assume a particular package, install unrequested dependencies, or claim that an export succeeded based on a command being issued. If the required editing or rendering capability is unavailable, preserve whatever genuine deliverables can be produced, state the missing dependency/capability and impact, and mark the run partial or blocked rather than fabricating a deck, preview, or success status.

Render the finished deck to the requested preview format, or to a practical PDF/image preview if available. If the case/contract requires PDF or PNG, create it by actually rendering the final editable deck and inspect it against that deck; a draft image or an issued-but-failed export command is not a preview. Inspect the rendered pages against the editable source: slide order and count, clipping/overflow, legibility, alignment, contrast, figure crops, citations/attribution, glyphs, equations, and missing fonts. Check the actual speaker notes and any embedded source labels if the tool allows. Re-render after corrections. A render check establishes presentation/export integrity only; it does not certify scientific validity or talk quality. Record unverified checks as unverified, not passed. If export or rendering fails, keep the error and its effect in the QA record, mark the required artifact incomplete/absent, and do not present a nonexistent preview as an artifact.

Review the finished talk, not just its plan, using the existing ledger in both directions. Each substantive main slide should answer an audience question through its one claim and supporting evidence visible as text, a table, or a figure. Check the decisive values, units and conditions of quantitative claims against the source in the final preview at readable presentation scale; numbers present only in notes or the map do not establish on-slide evidence. Reconcile retained ledger entries to their actual slide, notes, Q&A or backup destinations after cuts/reordering, recording consequential omissions rather than forcing Q&A-only material into the main deck. Correct gaps or stale mappings before passing these checks; re-render if the deck changes.

Maintain provenance sufficient to reproduce review: input filenames and versions when available; source locators used; the deck/template actually used; editing/export tool and version only when observed; fonts and fallback/substitution if observed; render format and status; and any manual or automated modifications. Unknown versions, inaccessible materials, and unavailable inspection methods should be explicitly marked unknown or not checked.

When the actual case/task rubric enumerates coverage elements, check each against the existing deck, evidence map, notes/Q&A, or QA record and identify any gap. Template or rendering criteria belong in QA, not as scientific claims. Report this only in contract-permitted fields or artifacts; do not assume a fixed six-element list or create a separate checklist schema.

## Harbor result and artifact contract

Write a valid JSON manifest to `/app/output/result.json` (create `/app/output/artifacts/` for supporting deliverables as needed). The manifest must preserve the exact supplied `case_id` and the complete original `output_contract` value, including nested fields and types; do not paraphrase, normalize, omit, or replace either. Satisfy the contract’s required output fields and formats using real deliverables. State the main result in an existing contract-permitted field; do not invent a result field or separate schema. Add status, source-to-slide evidence mapping, uncertainties, and QA/provenance only in a way compatible with the contract. Link each listed artifact to its actual output-relative path and state whether it is complete, partial, blocked, or absent. Do not list a planned, failed, or nonexistent file as completed. Validate that the JSON parses, the required contract fields are present, paths resolve to files, and reported statuses match the files and checks actually performed. If the input contract is missing or contradictory, do not invent its structure: report the blocker and preserve all available case metadata exactly.

The minimum useful deliverable set, subject to the actual contract, is:

- an editable presentation file;
- rendered preview(s) of that presentation;
- a per-slide claim/evidence map with exact source locators and qualitative evidence strength;
- nonredundant speaker notes or a talk script;
- a provenance and QA record covering template, fonts, export/render, versions, and unresolved issues.

Keep reported states precise: `complete` means the specified outputs exist and were checked; `partial` means some genuine work exists but one or more required outputs/checks are missing; `blocked` means required inputs or capability prevented meaningful completion. Never claim a quality score, rubric result, software state, template, citation, or successful verification unless it was supplied or observed. A technically valid deck is not evidence that the science or the talk has been independently validated.

## Minimal example (illustrative, not an official case)

The following input/call/output trio is a toy demonstration only. Its study excerpt is invented for illustration; it is not a formal case, an official Harbor example/result, or a fixed `output_contract`. Do not reuse its claim as research evidence.

**Example input:** audience: first-year graduate students with no prior knowledge of the topic; purpose: explain one result and its limitation; duration: 3 minutes; main-talk goal: one slide. Supplied toy source `toy-study.pdf` contains this fictional excerpt: page 4, Results: “In this teaching pilot, the median quiz score was 6 in the intervention group and 4 in the comparison group.” The excerpt gives no sample size, uncertainty interval, or randomization information.

**Example call:** `/academic-presentation-organization` — “Organize the supplied toy material for first-year graduate students as a 3-minute, single-slide talk. Use only source claims that can be located in the supplied file; identify missing design details and do not infer causality.”

**Example output (illustrative outline only; not executed):**
- Audience/time/page plan: use plain-language context and reserve time to explain the comparison; organize the single slide around one claim. The complete source set was not reviewed in this example.
- Slide 1 — Main claim: “The pilot reports a higher median quiz score in the intervention group than in the comparison group.” Planned visible evidence: a two-row comparison of reported median quiz scores (intervention: 6; comparison: 4), labeled as a teaching pilot; the score scale is not supplied. Evidence: `toy-study.pdf`, p. 4, Results. Strength: directly reported comparison, but design details are unavailable. Uncertainty: sample size, randomization, and variability are not stated in the excerpt; do not claim the intervention caused the difference or that it generalizes.
- Speaker note: explain that the reported medians differ, then state that this excerpt alone cannot establish why. Suggested Q&A boundary: “The excerpt does not provide enough design or uncertainty information to answer whether the difference is reliable.”
- Status: not executed; no editable deck, PDF/PNG render, or Harbor `result.json` was produced or checked.
