---
name: paper-equation-audit
description: "Use when a scientific-paper task requires structure-preserving equation reading, variable definitions with source anchors, auditable derivation, or numeric/unit verification. Prioritize the actual paper and its source representation. Not for inventing equations or predictions from outcomes, completing missing data, or general symbolic math without a source-grounded paper-reading task."
---

# Paper Equation Audit

A source-first workflow for reading equations in papers. The deliverable links each transcription, interpretation, derivation step, and calculation to actual input evidence. A plausible equation is not evidence that the authors reported it.

## Harbor runtime contract

1. Before interpreting the paper, read `/input/case.json` and `/input/task.md`, then inventory and inspect relevant files under `/input`. Identify the exact request, `case_id`, output-contract keys, nested shape, types, and allowed status values. Do not infer the contract from this Skill.
2. Treat the supplied primary paper as authoritative. If `artifacts/publisher-source.xml` is present, inspect it as the article source and use it to verify formula-node context. If `artifacts/source-formulas.xml` is present, use it as an index of source MathML nodes, not a linearized answer or derivation. Resolve its source IDs against the publisher source where available. Inspect a supplied PDF/page image when it is primary evidence or needed to verify equation numbering, layout, or ambiguous glyphs. Reconcile paper identity/version and report conflicts rather than combining versions silently.
3. Save an honest partial result to `/app/output/result.json` early, after deterministic input/contract inventory, and update it as work proceeds. Preserve every field required by the original `output_contract` in its specified location and shape, and include the actual `case_id`. Do not wrap or replace the contract unless it explicitly requires that shape. Add status, evidence, uncertainty, and change information in permitted fields; if the contract is closed, use its intended fields. Never fill an unknown with `""`, `[]`, `0`, a guessed formula, or a made-up status merely to satisfy a placeholder.
4. Keep scratch work under `/app/work`; final case results and requested editable artifacts go under `/app/output`. The submission package contains the Skill and reusable text resources only: never copy official case inputs, answers, whiteboards, or a precomputed `result.json` into it.

## Workflow

### 1. Bound the question and evidence

Create a compact inventory: case ID; exact request; output contract; paper identity/version; readable source files; formula-bearing files; and missing/unreadable materials. Follow the task scope rather than expanding into a full-paper review unnecessarily.

Use anchors another reader can locate: filename plus page and section, equation number, XML element/source ID, figure/table, or a short exact quotation. If PDF and XML page numbering differ, name the representation. Give each important claim its own anchor; a paper-level citation alone is not enough.

### 2. Recover the complete equation structure

For every requested equation, record the original identifier/number and exact source anchor. Transcribe the complete expression into LaTeX or an equivalently structured form, not a flattened verbal line. Preserve nested fraction boundaries, superscripts/subscripts, Greek letters, accents, vectors/matrices, delimiters, operators, function names, units, piecewise rows, punctuation, and equation labels. Keep distinct symbols distinct; do not normalize away an index, sign, prime, transpose, or grouping.

When MathML is supplied, inspect the complete node/subtree and retain its source ID and file. Map structural nodes explicitly (for example `mfrac`, `msub`, `msup`, `msubsup`, `mroot`/`msqrt`, `mover`/`munder`, and table rows/cells); use actual delimiters and operators. Do not rely on a text-only dump that erases nesting. Preserve an exact node snippet when practical; otherwise preserve its file path, stable ID, and enough context to retrieve the full node. Cross-check the reconstruction against publisher-source XML and, where available, the rendered paper. A formula collection is an index, not proof of correct interpretation.

If the source has a visual equation, use available PDF rendering/OCR only as an aid and verify ambiguous symbols against the page. Mark unresolved glyphs explicitly (for example, `l` versus `1`) and state how the ambiguity affects the result. Do not claim image/OCR/render verification unless it actually occurred. If a node is malformed or truncated, preserve what exists and report the gap; never complete it from memory.

### 3. Build an evidence-linked variable table

For every symbol—including indexed, compound, and Greek symbols—record its exact structure; role/definition only as supported by the paper; evidence anchor and short quote or precise location; unit and domain/range or `not reported`; provenance (`explicit in source`, `context-supported inference`, `standard notation only`, or `unknown`); and interpretation-affecting ambiguity.

Distinguish a paper definition from context inference and general domain knowledge. Domain knowledge may explain a convention only when labeled as such; do not present it as the paper's definition. If a symbol is undefined in the supplied evidence, say so rather than guessing its meaning, value, unit, or range.

### 4. Explain derivations in checkable steps

First classify each relationship as (a) explicitly stated by the authors, (b) an algebraic consequence independently derived from source equations, or (c) not derivable from available evidence. Cite the equation/paragraph dependencies for every step.

For each step, show the before-expression, operation or identity, after-expression, and why the transformation is valid. State assumptions, approximations, boundary/initial conditions, domain restrictions, and conditions such as nonzero denominators. Flag omitted intermediate steps rather than implying the paper showed them. Never reverse-engineer a missing model equation from reported outcomes, expected trends, or a later prediction.

### 5. Recalculate only when the inputs exist

A numeric check is eligible only when the actual formula and all needed numeric values (including units and required conditions) are present in the supplied source. Cite each input value at its own anchor. Show unit conversion, substitution, intermediate arithmetic, rounding, result and dimensional check; state the valid range/conditions. Independently recompute with transparent arithmetic or an actually available tool and record what was used. Do not report a calculation as executed when only a symbolic expression was inspected.

If any required datum, formula, prediction, or condition is absent, mark the affected check `not computable` / `insufficient_evidence`, name the exact missing item, and preserve any supported findings separately. Unknown is not zero. A reported metric and its stated conditions can be checked without claiming to have reproduced the underlying model or data.

### 6. Assemble the result and update status

Return the task's requested answer plus equation records with source anchors, variables, derivation, checks, uncertainty, and any requested change record. Each formula record should make it possible to retrace the equation ID/location, source representation and complete LaTeX/structured form, symbol definitions and anchors, dependency equations and derivation steps, and numeric inputs/units/intermediate values/verification outcome—or why no calculation is possible.

Use `parse_status` to describe material readability (`ok`, `partial`, `failed`) and `case_status` to describe contract completion (`completed`, `partial`, `blocked`, `failed`) when the contract permits or calls for them. Readable material with a missing requested equation can be `parse_status: ok` but `case_status: partial`; do not conflate source absence with a parsing failure. A missing formula does not prevent a narrower, explicitly requested fact check from being completed, but it blocks any dependent derivation or recalculation. Explain human handoff points.

Record a short change log in an allowed field: what was initially inventoried, what evidence was added/checked, and what remains unresolved. Do not claim benchmark scores, baseline comparison, time savings, or performance improvement unless a real comparable evaluation was run and its evidence is available. The platform owns the fixed-case evaluation and whiteboard.

## Validation

Before finalizing, check all applicable items and reflect actual results—not intentions—in the output:

1. **Contract:** required original output fields and `case_id` remain present with correct types/shape; final files are in `/app/output`.
2. **Source identity:** paper/version identified; source hierarchy followed; formula-index IDs reconciled with the primary article when possible.
3. **Equation fidelity:** every requested term is accounted for; fractions, indexes, grouping, signs, operators, limits, labels and units match the source. Compare the full MathML subtree and rendered source where available. Resolve any mismatch or record it as uncertain.
4. **Variable traceability:** each symbol has an anchor or is explicitly marked undefined/unreported; provenance labels distinguish source facts from inference.
5. **Derivation audit:** every step has a dependency, operation and validity condition; assumptions and boundaries are explicit; no missing equation has been inferred from outputs.
6. **Calculation audit:** values and units are source-anchored; conversions/intermediates/result are visible; dimensions and conditions are checked; absent inputs are not replaced by zero.
7. **Status and uncertainty:** material readability and task completion are separately represented; partial/blocked reasons and manual follow-up are explicit; no unsupported certainty or execution claim remains.

## Failure modes and degradation

| Symptom | Cause | Action |
|---|---|---|
| Formula index has an ID but no resolvable article node | Partial export, mismatched version, or missing file | Record the ID and failed resolution; inspect the actual paper representation if supplied; otherwise mark reconstruction partial. |
| XML is readable but MathML nesting is incomplete or malformed | Export corruption or clipped node | Preserve the raw fragment and anchor; do not repair by guessing; identify the missing structure. |
| PDF glyph is unclear or OCR conflicts with XML | Scan artifact, glyph ambiguity, or source-version mismatch | Prefer verified primary-source evidence; compare page and XML; retain alternatives and consequences if unresolved. |
| A symbol has no definition/unit/range | The paper does not report it in supplied evidence | Label it `not reported`/`unknown`; do not substitute a conventional meaning. |
| Formula, prediction, or raw values are absent | Snapshot lacks evidence needed for derivation/recalculation | Verify only explicitly reported indicators/conditions with anchors; mark dependent work `insufficient_evidence` and the case `partial` when required. Never infer a formula or fill zero. |
| Numeric result disagrees with the paper | Transcription, unit, rounding, condition, or version mismatch | Recheck source expression and inputs; show both records and discrepancy; do not force agreement. |
| Required parser/render/calculation tool is unavailable | Runtime/tool permission or missing dependency | Continue with readable evidence if safe; do not claim tool output; mark affected check partial and identify the manual step. |
| Time/request budget is running low | Runtime nearing limit | Keep the source inventory and partial contract-shaped result; prioritize equation fidelity, anchors and honest status; defer optional background explanation and secondary checks. |

## Scope and dependencies

No external package, network lookup, or author-specific file is required. Use only supplied paper evidence and tools actually available in the runtime. PDF rendering, OCR, and calculation tools are optional aids, not assumed dependencies. Do not access hidden benchmark answers or whiteboards. `references/audit-record-template.md` is a reusable blank checklist; `examples/minimal-call.md` is a synthetic demonstration only, never a fixed-case answer.
