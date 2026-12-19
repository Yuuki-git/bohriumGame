# Minimal invocation example (synthetic only)

This is an invented toy excerpt for demonstrating the interface. It is not a real paper, a fixed case, a benchmark result, or a precomputed answer. In a real run, use the supplied case and actual paper; read the runtime contract first.

## Synthetic input

Toy excerpt, paragraph `toy-2`: “Equation (1) defines the relation below. In this toy example, `a_i = 4.0 m`, `b_i = 2.0` (dimensionless), and `b_i` is nonzero.”

Complete synthetic MathML equation node:

```xml
<math xmlns="http://www.w3.org/1998/Math/MathML"><msub><mi>Q</mi><mi>i</mi></msub><mo>=</mo><mfrac><msub><mi>a</mi><mi>i</mi></msub><msub><mi>b</mi><mi>i</mi></msub></mfrac></math>
```

## Example call

“Apply Paper Equation Audit to this synthetic excerpt only. Preserve the MathML hierarchy in LaTeX; cite `toy-2` and equation (1); list each symbol and distinguish explicit definition from unknown meaning; show only the direct substitution the stated values allow; check units and report limitations. Mark output as synthetic and do not treat it as a paper or official case.”

## Illustrative output fragment

This fragment demonstrates content and provenance. It is not a full Harbor `result.json`; a real result must preserve the actual case's output contract and case ID.

```json
{
  "parse_status": "ok",
  "case_status": "completed",
  "equation_record": {
    "equation_id": "synthetic-eq-1",
    "source_anchor": "synthetic excerpt toy-2, equation (1); inline MathML node",
    "latex": "Q_i = \\frac{a_i}{b_i}",
    "structure_check": "The MathML contains an indexed Q, equality operator, and fraction with indexed a_i numerator and b_i denominator.",
    "variables": [
      {
        "symbol": "Q_i",
        "meaning": "Left-hand quantity; no further definition in the synthetic excerpt.",
        "unit": "m by dimensional consequence only",
        "evidence_anchor": "equation (1); value is not independently defined",
        "provenance": "context-supported inference"
      },
      {
        "symbol": "a_i",
        "meaning": "4.0 m",
        "unit": "m",
        "evidence_anchor": "synthetic excerpt toy-2",
        "provenance": "explicit in source"
      },
      {
        "symbol": "b_i",
        "meaning": "2.0; dimensionless and nonzero",
        "unit": "dimensionless",
        "evidence_anchor": "synthetic excerpt toy-2",
        "provenance": "explicit in source"
      }
    ],
    "derivation": "From equation (1), substitute the stated values: Q_i = (4.0 m) / 2.0 = 2.0 m. The stated nonzero denominator condition is satisfied.",
    "numeric_check": {
      "status": "checked by displayed arithmetic",
      "substitution": "4.0 m / 2.0 = 2.0 m",
      "unit_check": "m / dimensionless = m"
    },
    "uncertainties": [
      "The excerpt does not give a physical interpretation or domain for Q_i beyond the relation and dimensional consequence."
    ]
  },
  "example_notice": "Synthetic illustration only; not an official case result."
}
```
