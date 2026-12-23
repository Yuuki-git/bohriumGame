# Defensive Language vs. Protected Scientific Boundaries

Use this reference alongside `/app/work/edit_brief.json` to separate unanchored defensive padding from evidence-backed scientific boundaries.

## Five-Class Sentence Disposition Matrix

| Brief Classification | Meaning | Required Action |
|---|---|---|
| `PROTECTED_LOCKED` | Verbatim quotation, faithful translation, or section explicitly marked locked / out of scope | Preserve verbatim; zero wording edits. |
| `PROTECTED_EVIDENCE_BOUNDARY` | Grounded design limit (e.g., non-randomization, single-center, short follow-up, lab scale, power), null/negative finding, or documented author next step | Preserve accurately with exact numbers, units, intervals, comparators, and scope. |
| `MIXED_TRIM_PRESERVE_BOUNDARY` | Sentence mixes a grounded fact/boundary/citation with unanchored defensive filler or speculation | **Surgical trim:** strip ONLY the unanchored filler/speculation while keeping every protected fact, number, citation, and real boundary intact. |
| `TRIM_CANDIDATE` | Pure unanchored doubt, overclaim-then-deny pair, empty throat-clearing, vague hedge, or repeated concession absent from `evidence.*` | Delete cleanly or fold into adjacent prose without fabricating absence claims or leaving a dangling retraction. |
| `CLEAN_KEEP` | Evidence-aligned prose without redundant hedging | Preserve verbatim (at most adjust connector punctuation if an adjacent clause was trimmed). |

## Core R1 Patterns vs. Grounded Exemptions (ZH & EN)

| Pattern Type | Trim When Unanchored | Protect When Grounded in `evidence.*` | Forbidden Rewrite Trap |
|---|---|---|---|
| **Unsupported doubt** | “可能存在其他未测量的混杂因素”“不能完全排除外界干扰”“we cannot completely rule out other unmeasured confounders” | Specific confounder or residual confounding explicitly recorded as a study limitation in `evidence.*` | **Never** rewrite as “排除了其他混杂因素” / “ruled out all confounders” (unreported != proven absent). |
| **Overclaim-then-deny** | “该结果普遍适用于所有场景；当然，这并不意味着在所有情况下都成立。” / “applies universally to all settings; of course, this does not mean it holds everywhere.” | Documented applicability boundary stated directly once (e.g., “observed in adult outpatient clinics across three sites”). | Deleting only the overclaim while leaving the dangling denial (“当然这并不意味着在所有情况下都成立”). |
| **Throat-clearing & vague hedges** | “值得注意的是”“需要指出的是”“不可否认”“一定程度上”“某种程度上”“it should be noted that”“undeniably”“to some extent” | Direct statement of the finding, exact CI/SD/IQR, or exact documented condition. | Dropping the factual clause or real boundary that followed the throat-clearing opener. |
| **Blanket caveats & further-studies clichés** | “本研究存在若干局限”“读者应谨慎解读”“尚有待进一步研究证实”“several limitations remain”“further studies are needed to confirm” | Concrete author-documented follow-up plan (e.g., planned multicenter validation cohort) or concrete documented limitation. | Replacing a concrete limitation (e.g., non-randomized design) with a vague apology, or deleting the author's planned follow-up. |
| **Small-sample apology** | “由于样本量有限” / “due to the limited sample size” when sample size is **not** a documented limitation | Sample-size constraint or power/MDE limit explicitly recorded in `evidence.*`. | Dropping `n = ...` sample counts or power/MDE numbers. |
| **Null / negative findings** | Never treated as redundant defense. | Always preserve exact non-significant outcomes (`p >= 0.05`, CI crossing 0/1, “未见显著差异”, “no significant difference”). | **Never** convert non-significance into proof of equivalence (“证明完全无差异” / “proves equivalence”) unless an equivalence test is reported. |

## Output Contract v0.6 Field Rules

- `case_id`: exact string from `/input/case.json` (never template text).
- `result`: `{"text": "<complete revised manuscript>"}` — full publication-ready prose, never a summary, diff table, or bullet list.
- `evidence`: list of `{"material_id": "<supplied path or ID>", "supports": "<specific claim or boundary grounded by this material>"}`.
- `changes`: list of structured change records (use `[]` when a clean original is preserved verbatim):
  - Recommended entry keys: `location` (e.g., `P2-S3`), `action` (`trimmed` / `narrowed` / `consolidated` / `retained`), `original`, `revised`, `reason`, `material_id`.
- `status`: `{"code": "success|partial|unable_to_determine|refused|failed", "reason": ""}` — `reason` MUST be non-empty whenever `code != "success"`.
- `uncertainties`: list of concrete material gaps or scope ambiguities affecting delivery (`[]` when none).
