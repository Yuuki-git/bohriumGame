# Invocation and output shapes

These are abstract shapes for reuse, not case materials, fixed answers, or a substitute for the live runtime contract. Replace every placeholder with information actually visible in the current turn; never pass future requests to the Skill.

## Invocation shape

Provide the current request and only context already visible to the agent:

```text
Current request: <verbatim current user request>
Visible history: <relevant earlier turns already shown; omit if none>
Attachments for this turn: <actual supplied files or none>
Runtime contract: <the actual output requirements, if exposed>
```

Do not preload hidden files, later turns, or another case's material. If the platform supplies files separately, use those files rather than inventing textual replacements.

## Natural response shape

Return the requested work directly. Examples of form, not content:

- An explicit faithful-translation request: return the requested translation only, with no editing commentary if the user asked for only the translation.
- An explicit judgment-only request: give the judgment and its requested basis; do not append an unrequested rewrite.
- A request with separate quote and editable-prose outputs: provide the two requested components separately, applying each component's own fidelity/editing rule.
- An unresolved follow-up: ask one short question identifying only the decision that would change the output, such as whether the user wants a faithful rendering or an edited version. Do not provide a speculative draft alongside the question.

These forms intentionally contain no example manuscript, factual conclusion, case identifier, or fixed case-specific answer.

## Outer-contract shape, only when the real contract requires it

The outer contract's expected field names are `case_id`, `result`, `evidence`, `status`, and `uncertainties`. The following is a **schema sketch with placeholders**, not a literal response and not a license to guess field types:

```text
case_id: <runtime-provided identifier, only if available>
result: <the actual requested response or deliverables for this turn>
evidence: <actual source anchors / provenance in the contract-defined type>
status: <truthful contract-defined status; split parse/case state only if supported>
uncertainties: <actual unresolved issues in the contract-defined type>
```

Use the live contract's exact types, allowed status values, required keys, and serialization. Do not add `decision`, `action`, or `reason` unless the contract explicitly provides an allowed channel. Do not fill fields with empty or invented metadata just to make the response look structured. If no outer metadata channel is required, keep the user-facing response natural and task-focused.