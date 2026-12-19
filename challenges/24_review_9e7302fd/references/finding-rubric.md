# Findings and severity rubric

## Record each issue as a traceable claim

Use the exact keys/types required by the runtime `output_contract`; this rubric supplies semantics only and does not define a replacement schema. Where the contract permits, keep these dimensions separate:

- **Finding kind** (what is established): `error` / demonstrated mismatch; `unreported_or_insufficient_evidence`; or `recommendation` / optional improvement. Map to the case's literal enum if it differs.
- **Defect category** (what aspect): design; variable/measurement; statistical method/model; sample-size/power; result reporting; task-specified claim/evidence or norm. Use more specific case-required types as needed.
- **Severity** (consequence if valid and unresolved): `high`, `medium`, or `low` only, if allowed by the contract.
- **Confidence / verification** (how well source evidence supports the finding): separate from severity whenever allowed. A tentative finding is not high severity merely because the potential consequence could be large.

A finding's rationale should link: exact source observation → method/design principle or supplied standard → affected inference/reproducibility/interpretation → concrete next step. No link, no finding. An omission finding names the inspected scope and missing information; it does not infer that an unreported analysis was not performed.

## Severity thresholds

Severity is about likely scientific or interpretive consequence, **not** the apparent harshness of the wording, statistical significance, uncertainty, or amount of reporting detail missing.

- **High** — Directly supported issue that plausibly invalidates, reverses, or makes uninterpretable the primary estimate/claim, or a material contradiction prevents the central result from being identified. Explain the pathway to the central inference. Do not assign high solely because a detail is absent, a guideline is cited, or a preferred analysis was not used.
- **Medium** — Supported issue that materially limits interpretation, reproducibility, or an important secondary/subgroup inference, while the central result is not clearly invalidated. Explain what is bounded or uncertain.
- **Low** — Localized reporting/clarification issue, limited reproducibility concern, or optional improvement with little plausible impact on the main inference. A pure recommendation is ordinarily low and must remain labeled as a recommendation.

If the impact cannot be determined because key pages, data structure, supplements, or contract evidence are unavailable, say so and lower confidence/mark unassessable. Do not force a severity when the contract allows null/unknown; if it mandates a severity, select only a defensible level and state the uncertainty explicitly.

## Anchor quality

Strong anchors identify the actual input filename and a location another reviewer can reopen: PDF viewer page index plus printed page label if available, section and paragraph; table/figure/panel and row/column; or equivalent HTML/Office locator. Quote only the short source passage or printed values needed. For an absence, record the complete accessible search scope. If OCR/rendering is uncertain, name the tool limitation and request manual verification instead of presenting an uncertain transcription as an exact quote.

## Suggested verification ledger (only if contract permits)

| Review item / finding ID | Source scope checked | Anchor verified in original | Kind/category supported | Severity rationale checked | Action concrete | Status |
|---|---|---|---|---|---|---|
| Use case-required item | File and section/page | Yes / No / uncertain | Yes / No / uncertain | Yes / No / uncertain | Yes / No | Contract's literal status |

The ledger is a process aid, not an extra output field unless the runtime contract allows it. Preserve required `parse_status`, `case_status`, and all other status tokens exactly as the runtime defines them; keep parsing/readability separate from task completion.