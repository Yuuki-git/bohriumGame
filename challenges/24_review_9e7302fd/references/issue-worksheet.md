# Issue record worksheet (illustrative, not an output schema)

> Process worksheet only. At runtime follow `/input/case.json`'s literal `output_contract`; remove or map these labels only as that contract permits. Do not send this template as a case result or fill it with guessed evidence.

For each source-supported finding, capture the following before rendering into the required output format:

- Finding ID:
- Runtime-required issue type / category:
- Finding kind: demonstrated error | not reported / insufficient evidence | recommendation (map to the exact allowed value):
- Severity (only an allowed value):
- Confidence or verification state (only if allowed):
- Actual source file and locator (page/section/table/figure/row/paragraph):
- Short exact text or displayed values (or scope checked for an omission):
- Why the evidence supports this concern; applicable task-provided standard, if any:
- Consequence for interpretation, inference, or reproducibility:
- Specific author action:
- Uncertainty / human verification required:

For each required audit facet:

- Facet as stated in task:
- Accessible source scope examined:
- Status in the runtime's exact allowed vocabulary:
- Finding IDs or reason no finding is supported:
- Not checked / unreadable material and reason:

Do not add these lines as JSON keys unless the runtime contract explicitly allows them. Severity expresses consequence, while confidence expresses evidentiary certainty; absence of text alone does not prove a method was not performed.
