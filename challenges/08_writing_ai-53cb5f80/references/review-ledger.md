# Working review ledger (blank template)

Use this only as an internal working checklist under `/app/work`. It is not an output contract, a candidate list, a scoring key, or a case answer. Populate it from the current runtime input; do not copy a prior case's IDs or decisions. The final deliverable must follow the exact `output_contract` found at runtime.

| Field | Record for each supplied candidate |
|---|---|
| Candidate ID | Exact ID from the supplied list; do not normalize it |
| Manuscript source | Exact filename/version and available heading/page/paragraph anchor |
| Source match | Whether candidate text and anchor were located in the actual manuscript; note any mismatch |
| Author scope | In-range / locked / unclear, with source of instruction |
| Observed feature | Neutral description of the visible form; not an AI-authorship claim |
| Context read | Paragraph plus relevant method/results/discussion/limitations/ethics/theory context |
| Contextual function | The role the wording performs in this study or proposal |
| Verbatim basis | Minimal exact source excerpt or stable cue; never paraphrase it as a quotation |
| Decision basis | Why this is or is not a demonstrated editing problem in this context |
| Binary verdict | Exactly one runtime-permitted binary value; no third label |
| Handling direction | Minimal non-rewriting action; state what must remain protected |
| Uncertainty | Missing, conflicting, unreadable, or unverified information and its effect |
| Check state | Evidence actually checked; do not mark a check passed without doing it |

## Evidence discipline

Keep source text, author instructions, candidate metadata, and analyst reasoning in separate notes. Record only locations exposed by the source or actual tool. A formal-pattern hit is not semantic evidence. A direction such as “review only the repeated signpost while retaining the distinction and qualification” is allowed; replacement sentences, rephrased clauses, or instructions to weaken a boundary are not.

## Case-context prompts

- Medical review: population, clinical setting, intervention/exposure, outcome, study type, strength and limitations of evidence, and clinical applicability.
- Ecology: actual result and exceptions, methods, distinct measurement sources, stated limitations, and the difference between observational association and causal management prescription.
- Sociology proposal: research proposition, ethics and participant protections, theoretical definitions, planned method order, evidence source, and inference/value boundary.



## Optional structural validator

Run it from the package root only after the output has been written. Pass the exact runtime case ID, the candidate IDs copied from the input inventory, and the actual contract's path and field names; do not assume the default nested list path matches a new contract.

```sh
PYTHONDONTWRITEBYTECODE=1 python -u -B scripts/validate_output.py /app/output/result.json --expected-case CASE_ID --expected-ids CANDIDATE_ID_A CANDIDATE_ID_B --items-path result.ACTUAL_ARRAY_PATH --id-key ACTUAL_ID_KEY --verdict-key ACTUAL_VERDICT_KEY
```

The check confirms JSON readability, the required outer fields, case ID, candidate coverage, and the two permitted verdict strings. It does not validate every runtime `output_contract` detail, establish that a quote is true, or determine whether a candidate is an editing problem. Run no Python command without both `PYTHONDONTWRITEBYTECODE=1` and `-B`.
