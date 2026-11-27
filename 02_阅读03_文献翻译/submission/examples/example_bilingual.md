<!-- [ILLUSTRATIVE EXAMPLE ONLY — NOT A FORMAL CASE OUTPUT] -->
# Bilingual Aligned Scientific Translation (Illustrative Excerpt)

> **Notice**: `[ILLUSTRATIVE EXAMPLE ONLY — NOT A FORMAL CASE OUTPUT]`

## Section: Title

### `U0001_TITLE01` · `title` · Page 1, Line 2

**Source (`en`, 1 sent.)**

> Visible-Light Photocatalytic Hydrogen Evolution over Defective g-C3N4 Nanosheets

**Translation (`zh`, 1 sent.)**

缺陷型 g-C3N4 纳米片的可见光光催化析氢研究

- **Locked Glossary Applied**: `photocatalytic hydrogen evolution` -> `光催化析氢`
- **Translation Rationale**: Enforced mandatory locked term `光催化析氢` and preserved chemical formula `g-C3N4` verbatim.

---

## Section: Abstract

### `U0003_ABS01` · `abstract` · Page 1, Line 6

**Source (`en`, 2 sent.)**

> Visible-light photocatalytic hydrogen evolution (PHE) over ultrathin graphitic carbon nitride (g-C3N4) nanosheets achieved an evolution rate of 12.4 ± 0.3 mmol g^-1 h^-1 (p < 0.01) [1, 2]. However, the pristine catalyst did not exhibit statistically significant activity under dark conditions, and stable performance was maintained only under anaerobic conditions.

**Translation (`zh`, 2 sent.)**

超薄石墨相氮化碳（g-C3N4）纳米片在可见光下的光催化析氢（PHE）速率达到 12.4 ± 0.3 mmol g^-1 h^-1（p < 0.01）[1, 2]。然而，原始催化剂在黑暗条件下未表现出具有统计学意义的活性，且仅在厌氧条件下才能维持稳定性能。

- **Locked Glossary Applied**: `photocatalytic hydrogen evolution` -> `光催化析氢`; `graphitic carbon nitride` -> `石墨相氮化碳`
- **Protected Tokens Checked**: `p_values=['p<0.01']`; `uncertainties=['12.4±0.3']`; `citations=['[1, 2]']`; `units=['mmol g^-1 h^-1']`
- **Translation Rationale**: Preserved contrast (`然而`), statistical negation (`未表现出具有统计学意义的`), exclusive scope (`仅在厌氧条件下`), exact uncertainty/unit/p-value, and citation `[1, 2]`.
