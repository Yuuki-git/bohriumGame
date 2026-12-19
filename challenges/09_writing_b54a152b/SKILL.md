---
name: evidence-bounded-discussion-drafter
description: Use when a researcher supplies study records, a source-classified discussion outline, and explicit style/length instructions and requests a complete editable discussion section grounded only in those materials. Not for literature search, fabricating or independently verifying results, converting outline questions into asserted study limitations, unsupported hedging, or producing a generic outline instead of the requested discussion.
---

# Evidence-Bounded Discussion Drafter

Draft a complete, editable discussion from the actual study evidence and the user's outline. State findings clearly within their supported conditions. Preserve real design limits, null findings, and author-specified uncertainty, but do not add vague caveats or turn an unverified question into a defect. Use only materials supplied for the current case; do not browse or rely on remembered literature.

## Harbor runtime contract — first action

1. Read `/input/case.json`, `/input/task.md`, and enumerate/read all reachable files under `/input`. Read the actual `environment/resources.yaml` and any declared common task/output files if present. Inspect each actual research record, outline, source-status note, style/length instruction, and required deliverable. Do not infer contents from filenames or expected case labels. Record the exact `case_id`, the complete `output_contract` (all keys, paths, types, literals and enums), and the requested language, form, scope, word range, and output location.
2. Preserve the original contract and `case_id` exactly. Write the real deliverable where the live contract specifies. The discussion body is the primary product: do not substitute an outline, plan, checklist, or commentary for requested prose. If a contract field cannot be filled from the inputs, preserve it and disclose the exact missing evidence instead of inventing a placeholder value. Do not add schema fields that a closed contract forbids.
3. Use `/app/work` for input inventories and claim/evidence notes; use `/app/output` for the actual result and any required deliverable. After deterministic intake, create an honest partial result early when the contract permits, then update it. The platform records model/runtime/trace and performs the A/B evaluation; do not invent those records, scores, or gains.
4. Follow the actual execution budget: at most 64 model requests, 900 seconds, and 16,384 tokens per response. If a source format/tool is unavailable, do not claim to have parsed or rendered it. State the exact limitation and downgrade the result status according to the contract.

## Scope and evidence classes

Before drafting, classify every outline proposition and research-record item by its actual provenance:

- **Established study fact/result:** directly present in the research record or referenced source with a usable anchor.
- **Author interpretation:** a stated interpretation tied to an observation; retain its inferential strength and do not upgrade it to proof.
- **Unverified question/possibility:** an explicit prompt for checking, missing variable, or speculative concern that has not been established as present in the study. It is not a factual limitation.
- **Future recommendation:** a proposed follow-up or future design. Keep it future-facing; do not describe it as an existing defect or completed activity.
- **Actual limitation/design boundary:** explicitly supported by the study design, record, or task materials. Preserve it, with its scope, but do not expand it.
- **Missing/conflicting:** absent, unreadable, or inconsistent evidence. Keep it unresolved and route it to a human; do not guess or average conflicting sources.

“Not reported” does not mean “did not happen,” “not applicable,” or “a known weakness.” An outline can contain a mixture of supported facts, questions, and recommendations. The evidence ledger must preserve those distinctions.

## Workflow

### 1. Inventory and contract extraction

Create `/app/work/input_inventory` with every input path, actual format, readability/parse method, and role. Identify the case's output contract and all task constraints before writing. Record missing, unreadable, contradictory, or unsupported inputs. Do not copy hidden scoring material or any fixed-case answer into this submission package.

**Checkpoint:** every required output and the source of each relevant claim is in the work plan. Save a contract-compatible partial result early if writing will be lengthy.

### 2. Build a claim ledger before prose

For each candidate discussion claim, record:

| Field | What to capture |
|---|---|
| Claim ID | Stable local identifier, not a scientific fact |
| Proposed statement | Faithful short description of what the outline asks to say |
| Source class | One class from the evidence list above |
| Source anchor | File plus page/section/record/table/figure/field actually inspected |
| Supporting detail | Exact source value, condition, population, comparison, direction, denominator, or quote as applicable |
| Boundary | What the evidence does not establish; uncertainty or scope restriction |
| Intended paragraph role | Main finding, interpretation, limitation, implication, or future work |
| Draft disposition | Include, qualify, reframe as open question/future work, or omit with reason |

Do not label a possibility as an observed confounder or deficiency simply because it appears in the outline. If a question is useful but unresolved, either preserve it as an explicit question/future research direction when authorized by the task, or flag it for author confirmation. Do not dilute a supported result with generic “other factors may exist” language absent from the evidence.

### 3. Map the discussion argument

Use the case's requested style and scope; do not impose a universal paragraph template if the task specifies another. Typically, organize the body so that readers can find: (a) the principal supported finding and the conditions it applies to, (b) comparison with the provided evidence or literature only if those sources are actually available and inspected, (c) a bounded interpretation/mechanism where warranted, (d) actual limitations and negative findings, and (e) implications or future work that remain clearly prospective. Each paragraph must advance the task's argument; avoid repeating results at length or adding a defensive disclaimer after every claim.

Retain all required section elements and word range. If the input lacks necessary information for a requested paragraph, write only a source-supported bounded treatment and record the gap; do not fabricate an explanation to satisfy length or symmetry.

### 4. Draft the complete editable discussion

Write the requested body in the specified language, style, and length. Preserve the direction, size, unit, population, timepoint, comparator, and uncertainty of every result. Distinguish observed evidence from interpretation, hypothetical mechanisms, limitations, and recommendations. Keep causal language proportional to design. Do not change a null/negative result into support for the hypothesis, and do not infer a lack of effect from non-significance unless the evidence supports equivalence.

Use only the supplied materials. If references are provided, retain their identities and attach them only to claims they actually support in the supplied evidence. Do not add citations from memory or imply a literature search was performed. Do not embed the private claim ledger or author self-evaluation into the discussion body unless the live task explicitly requests it as an output artifact.

### 5. Re-read the prose against the ledger

Review every sentence and ask:

- Which claim-ledger item supports it?
- Did any value, population, condition, comparison, timepoint, design, or qualifier change?
- Did a question become an asserted limitation, or a proposal become completed work?
- Did prose introduce a mechanism, confounder, citation, or implication not in the source?
- Is a necessary negative finding or actual limitation preserved?
- Is uncertainty specific and evidence-linked, rather than a generic apology or unsupported caveat?
- Does the full discussion satisfy the requested length/style and remain directly editable?

Record evidence mapping, edits/change history, actual verification actions, open questions, and limitations in the runtime contract's allowed fields. If the contract requests only a discussion body, provide the body as required and keep execution metadata in platform/runtime channels rather than adding unauthorized text.

### 6. Finalize status and deliverables

Use `parse_status` for material readability (`ok`, `partial`, `failed`) and `case_status` for task completion (`completed`, `partial`, `blocked`, `failed`) only when supported by the live contract; do not invent fields or enums. A completed status requires the full requested discussion and contract outputs, with no unsupported factual statements. A partial status is appropriate when some sources are unavailable or requested claims cannot be grounded. A blocked status is appropriate when essential material, task identity, or contract is unavailable. Record exact unresolved items and the human decision needed.

## Validation

Before finalizing, check each item and record only actions actually performed:

1. **Input/contract integrity:** exact case ID; complete contract preserved; every input reviewed or listed unreadable; required output locations and types followed.
2. **Discussion completeness:** actual prose body present, in requested language/style/length, and includes all requested components; no outline-only substitution.
3. **Evidence fidelity:** every empirical statement has an actual source anchor or is removed/qualified/flagged; outline provenance is not mistaken for study evidence.
4. **Question/limitation boundary:** unverified questions remain unverified; only evidence-supported limitations are stated as actual limitations; recommendations remain prospective.
5. **Numerical and design fidelity:** all values, units, sample sizes, comparison directions, design features, and negative findings match the supplied evidence.
6. **Citation fidelity:** no invented or uninspected reference; each supplied citation remains attached only to its supported claim.
7. **Argument strength:** no causal upgrade, unsupported mechanism, universal generalization, or generic defensive weakening; conclusions match design and evidence.
8. **Change/status accuracy:** known omissions and unresolved decisions are visible; `parse_status` and `case_status` are distinct if allowed; no fake rendering, A/B gain, or platform score.

## Failure modes and budget degradation

| Symptom | Action |
|---|---|
| Outline contains a concern without evidence it occurred | Keep it as an unverified question/future research item only if authorized; otherwise flag it for confirmation. Never state it as an actual limitation. |
| Research record and outline conflict | Preserve both sources with anchors, avoid choosing silently, and ask the author which account is authoritative. |
| A key result lacks a denominator, unit, or condition | Do not repair from convention; state the specific gap and keep the claim partial or omit it. |
| The source set contains no literature for a requested comparison | Do not cite from memory or search if the case forbids it; write a bounded result-centered discussion and flag the comparison gap. |
| Only part of the input can be parsed | Use available evidence, identify exact files/sections not read, and set a contract-compatible partial/blocked status. |
| Budget is nearly exhausted | Preserve the contract and partial result first; finish the core discussion and highest-risk evidence checks; defer optional stylistic polish. Never invent a complete limitations paragraph or claim unrun checks. |

The platform supplies fixed cases and performs A/B assessment. This package includes no official case outputs, private scoring anchors, or prewritten discussion answers. No internet access is required or authorized by this workflow.