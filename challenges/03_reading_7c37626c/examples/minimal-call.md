# Minimal invocation example (synthetic only)

This is an invented toy excerpt for demonstrating the deterministic script pipeline and output format. It is not a real paper, a fixed case, a benchmark result, or a precomputed answer. In a real Harbor run, always inspect `/input/case.json`, `/input/task.md`, and the supplied article files.

## Synthetic input

Toy excerpt, paragraph `toy-2`: "Equation (1) defines the relation below. In this toy example, `a_i = 4.0 m`, `b_i = 2.0` (dimensionless), and `b_i` is nonzero."

Complete synthetic MathML node in `artifacts/source-formulas.xml`:

```xml
<formulas>
  <disp-formula id="synthetic-eq-1">
    <label>(1)</label>
    <math xmlns="http://www.w3.org/1998/Math/MathML">
      <msub><mi>Q</mi><mi>i</mi></msub>
      <mo>=</mo>
      <mfrac>
        <msub><mi>a</mi><mi>i</mi></msub>
        <msub><mi>b</mi><mi>i</mi></msub>
      </mfrac>
    </math>
  </disp-formula>
</formulas>
```

## Deterministic 3-step CLI invocation

1. **Extract MathML -> LaTeX and cross-link context**:

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/extract_mathml_formulas.py \
  --input-dir /input \
  --work-dir /app/work \
  --bootstrap-output /app/output/result.json
```

2. **Verify calculation via `/app/work/calc_spec.json`** (missing values MUST be passed as `null`, never `0`):

```json
[
  {
    "check_id": "synthetic-eq-1-check",
    "equation_id": "synthetic-eq-1",
    "expr": "a_i / b_i",
    "variables": {
      "a_i": {"value": 4.0, "unit": "m", "anchor": "synthetic excerpt toy-2"},
      "b_i": {"value": 2.0, "unit": "dimensionless", "anchor": "synthetic excerpt toy-2"}
    },
    "domain_checks": ["b_i != 0"],
    "expected_value": 2.0,
    "expected_unit": "m",
    "tolerance_rel": 0.001
  }
]
```

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/verify_equation_calc.py \
  --spec /app/work/calc_spec.json \
  --out /app/work/calc_report.json
```

3. **Run the strict audit gate before finalizing**:

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/audit_equation_result.py \
  --inventory /app/work/formula_inventory.json \
  --result /app/output/result.json \
  --calc-report /app/work/calc_report.json \
  --strict
```

## Illustrative output fragment (synthetic)

This fragment demonstrates provenance and structure only. A real Harbor `/app/output/result.json` must preserve the actual case's `case_id` and `output_contract`.

```json
{
  "case_id": "synthetic-demo-only",
  "parse_status": "ok",
  "case_status": "completed",
  "equations": [
    {
      "equation_id": "synthetic-eq-1",
      "source_anchor": "synthetic excerpt toy-2, equation (1); artifacts/source-formulas.xml#synthetic-eq-1",
      "latex": "Q_{i} = \\frac{a_{i}}{b_{i}}",
      "variables": [
        {
          "symbol": "Q_{i}",
          "meaning": "Left-hand quantity; physical interpretation not reported in excerpt.",
          "unit": "m (dimensional consequence)",
          "evidence_anchor": "equation (1)",
          "provenance": "context-supported inference"
        },
        {
          "symbol": "a_{i}",
          "meaning": "4.0 m",
          "unit": "m",
          "evidence_anchor": "synthetic excerpt toy-2",
          "provenance": "explicit in source"
        },
        {
          "symbol": "b_{i}",
          "meaning": "2.0; dimensionless and nonzero",
          "unit": "dimensionless",
          "evidence_anchor": "synthetic excerpt toy-2",
          "provenance": "explicit in source"
        }
      ],
      "derivation": [
        {
          "step": 1,
          "before": "Q_{i} = \\frac{a_{i}}{b_{i}}",
          "operation": "Direct substitution of a_i = 4.0 m, b_i = 2.0 (b_i != 0 verified)",
          "after": "Q_{i} = 2.0 m",
          "status": "independently derived"
        }
      ],
      "numeric_check": {
        "check_id": "synthetic-eq-1-check",
        "status": "passed",
        "tool": "verify_equation_calc.py",
        "substituted_expr": "4 / 2",
        "computed_value": 2.0,
        "unit_check": "m / dimensionless = m"
      }
    }
  ],
  "uncertainties": [
    "Physical meaning and domain bounds of Q_i beyond b_i != 0 are not reported."
  ],
  "change_log": [
    "Extracted MathML via extract_mathml_formulas.py; verified arithmetic via verify_equation_calc.py; passed audit_equation_result.py."
  ],
  "example_notice": "Synthetic illustration only; not an official case result."
}
```
