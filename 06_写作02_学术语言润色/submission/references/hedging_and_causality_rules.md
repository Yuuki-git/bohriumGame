# Epistemic Hedging Strength, Causality & Scope Preservation Rules

One of the most damaging failure modes of naive LLM academic polishing is **semantic claim inflation or deflation**: smoothing a cautious sentence into an overconfident claim, converting correlation into causation, or silently dropping a limiting condition.

This skill enforces deterministic verification across three semantic safety axes.

---

## 1. Five-Tier Epistemic / Hedging Strength Scale

Every claim-bearing sentence is scored on a 5-tier scale (`0` = purely descriptive / procedural statement with no epistemic marker; `1`–`5` = escalating claim strength):

| Tier | Label | English Markers (Representative) | Chinese Markers (Representative) |
| --- | --- | --- | --- |
| **1** | `speculative` | `might`, `could potentially`, `may possibly`, `it is plausible that`, `speculate`, `hypothesize`, `tentatively`, `raises the possibility` | `可能暗示`, `或许`, `推测`, `假设`, `存在……可能性`, `初步猜测` |
| **2** | `tentative` | `may`, `could`, `appear to`, `seem to`, `suggest`, `tend to`, `likely`, `probably`, `potentially`, `consistent with`, `point toward` | `可能`, `似乎`, `倾向于`, `提示`, `在一定程度上表明`, `较可能`, `与……相符` |
| **3** | `moderate` | `indicate`, `imply`, `support`, `provide evidence for`, `reflect`, `point to`, `is compatible with`, `substantially`, `generally` | `表明`, `显示`, `反映`, `支持`, `提供了……证据`, `总体上`, `普遍` |
| **4** | `strong` | `demonstrate`, `establish`, `confirm`, `verify`, `reveal`, `show that`, `validate`, `substantially outperform`, `clearly show` | `证实`, `验证`, `确证`, `明确显示`, `充分表明`, `揭示了` |
| **5** | `absolute` | `prove`, `conclusively prove`, `definitively`, `undoubtedly`, `unquestionably`, `always`, `never fails`, `guarantee`, `certainly`, `beyond doubt` | `绝对证明`, `确凿无疑`, `毫无疑问`, `必然`, `完全证明`, `彻底证实`, `总是` |

### Hard Conservation Rules
1. **ZERO Unauthorized Strengthening (`HEDGING_UPGRADED` — CRITICAL)**:
   - Polishing MUST NEVER increase a sentence's epistemic tier (e.g., `Tier 1/2 -> Tier 3/4/5`, or `Tier 3 -> Tier 4/5`, or `Tier 4 -> Tier 5`).
   - Bad example: `"These observations may suggest a synergistic effect."` (Tier 2) -> `"These observations demonstrate a synergistic effect."` (Tier 4). **REJECTED.**
   - Good example: `"These observations may suggest a synergistic effect."` (Tier 2) -> `"These observations suggest a potential synergistic effect."` (Tier 2). **ACCEPTED.**
2. **ZERO Unauthorized Weakening (`HEDGING_WEAKENED` — CRITICAL)**:
   - Polishing MUST NEVER degrade an established result into vague speculation (e.g., `Tier 4 -> Tier 1/2` or dropping >= 2 tiers).
   - Bad example: `"XRD patterns confirmed the pure crystalline phase."` (Tier 4) -> `"XRD patterns might indicate a pure crystalline phase."` (Tier 1/2). **REJECTED.**
3. **Permitted Hype Calibration Exception (`Tier 5 -> Tier 4`)**:
   - Only when the original sentence contains overt promotional/over-absolutist hype (`obviously proves`, `undoubtedly guarantees`, `绝对证明`), softening `Tier 5 -> Tier 4` is permitted **if and only if** `edit_types` includes `hype_removal` or `tone_calibration` AND `needs_author_confirmation` is set to `true` with an explicit rationale.

---

## 2. Causality vs. Correlation Guard

Statistical association and mechanistic causation are scientifically distinct.

- **Correlational / Associative Cues**:
  - EN: `associated with`, `correlated with`, `linked to`, `related to`, `co-occurs with`, `accompanied by`, `tracks with`, `covariates with`, `in parallel with`
  - ZH: `与……相关`, `呈正相关`, `呈负相关`, `关联`, `伴随`, `共现`
- **Causal / Mechanistic Cues**:
  - EN: `causes`, `caused by`, `drives`, `driven by`, `leads to`, `induces`, `triggers`, `results in`, `produces`, `determines`, `provokes`, `gives rise to`, `directly governs`
  - ZH: `导致`, `引起`, `诱发`, `驱动`, `造成`, `决定`, `引发`, `促使`

### Hard Conservation Rules
- **ZERO Correlation-to-Causation Upgrade (`CAUSALITY_UPGRADE` — CRITICAL)**:
  - If the original sentence expresses correlation without causal markers, the polished sentence MUST NOT introduce causal verbs.
  - Bad: `"Higher temperature was positively associated with yield."` -> `"Higher temperature drove higher yield."` **REJECTED.**
- **ZERO Causation-to-Correlation Downgrade (`CAUSALITY_DOWNGRADE` — ERROR)**:
  - If the original sentence reports a validated causal mechanism (`"Acid treatment induced pore collapse"`), do not water it down to `"Acid treatment was associated with pore collapse"`.

---

## 3. Negation, Scope, Condition & Quantifier Conservation

Every logical boundary that restricts when a claim holds MUST survive intact:

- **Negation / Statistical Nullity**: `not`, `no`, `never`, `neither`, `nor`, `without`, `failed to`, `did not significantly`, `not statistically significant`, `lack of`, `absence of` / `不`, `未`, `无`, `并非`, `没有显著`, `不显著`.
  - Flipping polarity or silently dropping `not` / `did not significantly` triggers `NEGATION_POLARITY_DRIFT` (CRITICAL).
- **Restrictive Scope & Conditions**: `only`, `solely`, `exclusively`, `unless`, `except`, `provided that`, `subject to`, `under [condition]`, `within [range]` / `仅`, `只`, `除非`, `除了`, `在……条件下`.
  - Dropping `only` in `"The catalyst remained stable only under dry argon"` -> `"The catalyst remained stable under dry argon"` expands the scientific claim illegally and triggers `SCOPE_CONDITION_DROPPED` (CRITICAL).
- **Quantifiers**: `all`, `none`, `some`, `most`, `few`, `at least`, `at most`, `up to`, `exceeding` / `所有`, `部分`, `多数`, `少数`, `至少`, `至多`.
  - Do not silently convert `"some samples"` into `"all samples"` or `"at least 3 cycles"` into `"3 cycles"`.

---

## 4. Quantitative, Citation & Formula Invariants (100% Verbatim Conservation)

The following tokens are **immutable scientific facts** and MUST NEVER be altered during language polishing:
1. Numeric values, decimals, scientific notation, ranges, and uncertainties (`24.5 ± 0.8`, `1.2 × 10^-4`, `95% CI: 0.14–0.38`).
2. Statistical metrics (`p = 0.032`, `p < 0.001`, `R^2 = 0.994`, `n = 18`).
3. Physical/chemical units (`mW cm^-2`, `mg L^-1`, `°C`, `MPa`, `kV`). Standardizing formatting spacing is permitted only if unit semantics are 100% identical.
4. Citation markers (`[1, 2]`, `[3-5]`, `\cite{wang2023}`, `(Smith et al., 2021)`).
5. Figure, table, equation, scheme, and section cross-references (`Fig. 2a`, `Table S1`, `Eq. (4)`, `\ref{fig:xrd}`).
6. Inline and display mathematical expressions (`$...$`, `$$...$$`, `\(...\)`, `\[...\]`, `\begin{equation}...\end{equation}`).
