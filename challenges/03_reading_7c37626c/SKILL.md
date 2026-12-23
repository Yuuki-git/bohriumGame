---
name: paper-equation-audit
description: "Use for scientific-paper tasks requiring structure-preserving equation parsing from MathML/XML or paper sources (fractions, nested sub/superscripts, roots, accents, matrices, piecewise cases), source-anchored variable definitions, checkable step-by-step derivations, or deterministic numerical/unit/symbolic verification. Handles both publisher-XML/MathML formula cases and honest missing-formula snapshots. Do NOT use to invent equations from outputs, replace missing inputs with zero, or run ungrounded symbolic math detached from paper evidence."
---

# Paper Equation Audit

Deterministic, script-backed workflow for parsing, cross-linking, explaining, and verifying paper equations without flattening MathML or doing error-prone mental arithmetic. Every LaTeX expression, symbol definition, derivation step, and numerical check must trace to actual `/input` evidence.

## Harbor Runtime Contract

1. **Bytecode off**: always run scripts via `PYTHONDONTWRITEBYTECODE=1 python3 -B` from `/skills/weekly-skill/scripts/`.
2. **Authoritative inputs**: read `/input/case.json`, `/input/task.md`, and `/input` materials via `extract_mathml_formulas.py` first. Never infer `case_id` or `output_contract` from this Skill or synthetic examples.
3. **Source hierarchy**:
   - `artifacts/publisher-source.xml` (or full article XML) is authoritative for section context, `<label>` numbers, and variable definitions.
   - `artifacts/source-formulas.xml` is a derived index of actual source MathML nodes preserving `<mfrac>`, `<msub>`, `<msup>`, `<msubsup>`, `<msqrt>`, `<mroot>`, `<mover>`, `<munder>`, `<munderover>`, `<mfenced>`, `<mtable>`, and source IDs—NOT a linearized answer. Always cross-link its IDs to `publisher-source.xml`.
   - Use supplied PDFs/images only as supplementary visual checks; never claim PDF/OCR inspection unless executed.
4. **Output contract**: scratch files go under `/app/work/`; final deliverables go to `/app/output/result.json` with exact `case_id` and every `output_contract` key, type, and nested shape preserved. Never fill unknowns with `0`, `""`, or guessed equations.

## Workflow

Run these steps in strict order. Do not manually flatten MathML or perform multi-step arithmetic mentally.

### Step 1: Deterministic Inventory, MathML Extraction & Early Bootstrap

Run the extractor first to inventory `/input`, extract `case_id` and `output_contract`, recursively convert Presentation MathML to exact LaTeX, cross-link `source-formulas.xml` IDs to `publisher-source.xml` (section title, `<label>`, preceding/following paragraphs, symbol seeds), and write an honest early partial skeleton at `/app/output/result.json`:

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/extract_mathml_formulas.py \
  --input-dir /input \
  --work-dir /app/work \
  --bootstrap-output /app/output/result.json
```

Read `/app/work/formula_inventory.json`, `/input/case.json`, and `/input/task.md`. Check `has_formula_nodes`, `missing_formula_branch`, `pdf_files`, `paper_metadata`, and `summary`.

### Step 2: Route by Evidence Availability

- **Branch A (`has_formula_nodes == true`)**:
  1. Inspect each relevant formula in `formula_inventory.json["formulas"]`: `formula_id`, `equation_label`, `latex`, `structure_tags`, `symbols`, `reconciliation` (`exact_id`, `mathml_fingerprint`, `container_id`, or `unmatched`), `parent_section_title`, `preceding_paragraph`, `following_paragraph`, `xml_path`, and `candidate_context_mentions`.
  2. Cross-check `latex` against `annotation_tex` (if present) and `raw_mathml`. Preserve every fraction, index, limit, delimiter, prime, accent, matrix, and piecewise row. If `diagnostics` flags a malformed node, keep the raw fragment and report the gap without guessing.
  3. Build an **evidence-linked variable table** for every symbol (including indexed, compound, and Greek symbols): exact symbol, source-supported definition, unit (`not reported` if absent), domain/range (`not reported` if absent), source anchor (file + section + equation/XML ID or quote), provenance (`explicit in source` | `context-supported inference` | `standard notation only` | `unknown`), and ambiguity. Never present domain convention as an author definition.

- **Branch B (`missing_formula_branch == true`)**:
  1. If `pdf_files` is non-empty, inspect the PDF directly to confirm whether visual equations exist or are genuinely absent.
  2. When the paper snapshot genuinely lacks formula representations, per-item predictions, or recomputable raw data:
     - Report `parse_status: "ok"` (material IS readable—never conflate missing formulas with a parse failure).
     - Report `case_status: "partial"` (or the contract's allowed partial/insufficient status).
     - Verify **only** explicitly reported indicators and conditions with source anchors.
     - Mark dependent derivations and recalculations `not_computable` / `insufficient_evidence`, naming each exact missing item.
     - **Hard ban**: NEVER reverse-engineer formulas from outputs or replace missing values with `0`.

### Step 3: Auditable Step-by-Step Derivations

For each requested derivation or relationship:
1. Classify as `(a) author-stated`, `(b) independently derived from source equations`, or `(c) blocked / not derivable (insufficient_evidence)`.
2. Record checkable steps (`before_expr` -> `operation_or_identity` -> `after_expr`) citing equation/paragraph dependencies.
3. State all assumptions, approximations, boundary/initial conditions, domain restrictions (e.g., nonzero denominators, Kelvin temperature), and author-omitted steps.

### Step 4: Deterministic Numerical, Unit & Symbolic Verification

For every computable numeric check, unit conversion, or algebraic derivation equivalence check, write `/app/work/calc_spec.json` and execute:

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/verify_equation_calc.py \
  --spec /app/work/calc_spec.json \
  --out /app/work/calc_report.json
```

Each item in `calc_spec.json` accepts `check_id`, `equation_id`, `expr` (Python math using `**`), `variables` (`{name: {"value": <num_or_null>, "unit": "...", "anchor": "..."}}`), optional `unit_conversions`, `domain_checks`, `expected_value`, `expected_unit`, `expected_anchor`, `tolerance_rel`, and optional `symbolic_lhs`/`symbolic_rhs`.
- Missing or `null` variables strictly emit `status: "not_computable"`, `reason: "insufficient_evidence"`, and `missing_variables`—never `0`.
- On `discrepancy`, recheck transcription, units, rounding, `sign_mismatch`, and `order_of_magnitude_log10_ratio`; report both values transparently without forcing agreement.
- Cite `sympy` ONLY when `symbolic_check.engine == "sympy"`.

### Step 5: Assemble `/app/output/result.json` & Run Strict Audit Gate

Write final `/app/output/result.json` preserving exact `case_id`, all `output_contract` fields/types, separate `parse_status` and `case_status`, full equation records (ID, anchor, LaTeX, variable table, derivation steps, calc outcome or `insufficient_evidence`), uncertainties, human handoff notes, and a concise `change_log`.

Then run the mandatory audit gate (omit `--calc-report` if no numeric/symbolic spec was run):

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/audit_equation_result.py \
  --inventory /app/work/formula_inventory.json \
  --result /app/output/result.json \
  --calc-report /app/work/calc_report.json \
  --strict
```

Fix every reported error or warning and re-run until exit code `0`.

## Validation

Confirm all applicable gates before finalizing:

1. **Contract & cleanliness**: `audit_equation_result.py --strict` exits `0`; exact `case_id` and `output_contract` keys/types/enums match; zero placeholders (`TBD`, `TODO`, `<...>`, synthetic tokens).
2. **Equation fidelity**: MathML `<mfrac>`, `<msub>`, `<msup>`, `<msubsup>`, `<msqrt>`, `<mroot>`, `<mover>`, `<munder>`, `<munderover>`, `<mfenced>`, and `<mtable>` are preserved in LaTeX; source IDs reconciled with `publisher-source.xml` or marked `unmatched`.
3. **Variable provenance**: every symbol has an anchor or explicit `not reported`/`unknown` plus provenance label.
4. **Calculation honesty**: numeric checks come from `verify_equation_calc.py` with anchored inputs, units, intermediates, and discrepancies preserved; missing inputs/formulas remain `not_computable` / `insufficient_evidence`.
5. **Status separation**: readable missing-formula cases report `parse_status: "ok"` and `case_status: "partial"`.

## Failure Modes & 900s Degradation Order

| Symptom | Cause | Action |
|---|---|---|
| Source formula ID unresolved in publisher XML | Partial export or ID mismatch | Check `reconciliation.method` (`mathml_fingerprint`/`container_id`); if still `unmatched`, record gap and verify via PDF/text. |
| Malformed XML or clipped MathML node | Corrupted export | Inspect `xml_diagnostics`/`diagnostics`; retain raw fragment and anchor; never guess missing tokens. |
| `missing_formula_branch: true` | Snapshot omits formulas/raw data | Confirm against any PDF; keep `parse_status: "ok"`, `case_status: "partial"`; verify anchored reported metrics only; mark dependent work `insufficient_evidence`. |
| Missing variable or unit | Omitted by paper | Pass `value: null` to `verify_equation_calc.py`; preserve `not_computable`; never fill `0`. |
| Computed value disagrees with paper | Sign, unit, rounding, or transcription error | Inspect `sign_mismatch` & `order_of_magnitude_log10_ratio`; report both values honestly. |
| `sympy_not_installed` | Optional package absent | Never claim SymPy ran; provide step-by-step manual algebraic justification. |

### 900s / 64-Request Degradation Order

- **0–120s**: Run `extract_mathml_formulas.py --bootstrap-output /app/output/result.json` so a valid, contract-shaped early partial result exists on disk.
- **120–600s**: Complete LaTeX checks, variable provenance tables, derivation steps, and `verify_equation_calc.py` for requested equations.
- **600–780s**: Write full `/app/output/result.json` and pass `audit_equation_result.py --strict`.
- **>780s or <8 requests left**: Stop optional commentary; preserve verified equations, anchors, calc outcomes, honest `partial` status + handoff notes, and pass `audit_equation_result.py` before exit.

## Resources & Scope

- `scripts/extract_mathml_formulas.py`: pure-stdlib MathML->LaTeX parser, entity normalizer, publisher-XML cross-linker, symbol seeder, early bootstrapper.
- `scripts/verify_equation_calc.py`: AST-whitelisted numeric/unit/domain evaluator with strict missing-variable guard and optional SymPy checker.
- `scripts/audit_equation_result.py`: final contract, placeholder, structural-fidelity, status-separation, and anti-fabrication gate.
- `references/audit-record-template.md`: blank reusable audit checklist.
- `examples/minimal-call.md`: synthetic end-to-end CLI demonstration (never an official case answer).
