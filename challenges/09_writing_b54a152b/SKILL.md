---
name: evidence-bounded-discussion-drafter
description: Drafts complete, directly editable scientific discussion prose strictly grounded in supplied study records and source-classified outlines while preventing unsupported defensive hedging and unverified-question-to-defect drift. Use when given research records (JSON/Markdown), a discussion outline, and style/length instructions to draft a Chinese or English discussion in natural-text or structured-contract mode. Not for web literature search, fabricating citations or results, converting outline questions into asserted limitations, adding generic caveats, or substituting an outline, JSON wrapper, or meta-table for requested prose.
---

# Evidence-Bounded Discussion Drafter

Draft a complete, editable scientific discussion strictly from the supplied study records and outline. State findings clearly within their supported conditions, retain real design boundaries, null findings, and evidence-backed limitations, and prevent unsupported defensive hedging or promotion of unverified outline questions into study defects. Use only supplied case materials; do not browse the web or cite unprovided external literature.

## Purpose & Delivery Mode Detection

Check the delivery mode before drafting:

1. **Natural-Text Mode (`output_mode == "natural_text"` or `output-requirements.md` specifies plain discussion prose / no JSON / no self-eval or source tables):**
   - Your **final main response** MUST contain **ONLY** the complete, directly editable discussion prose.
   - **Forbidden in the main response:** JSON wrappers (`{...}`), Markdown code fences (` ``` `), Harbor status keys (`case_id`, `parse_status`, `case_status`), assistant preambles ("以下是起草的正文："), word-count announcements ("共420字"), appended self-evaluation sections, source/evidence tables, claim ledgers, or change logs.
   - Keep all working artifacts (`discussion_brief.json`, `draft.txt`, `audit_report.json`) strictly inside `/app/work/`.
   - Treat word/character ranges (e.g., `350—500字`) as editorial targets — do not run repetitive terminal word-count loops or print counts.
2. **Structured-Contract Mode (only when an explicit `output_contract` / schema / destination is declared without a natural-text override):**
   - Preserve exact `case_id`, schema keys, enums, and declared path without adding forbidden keys; keep the embedded prose clean.
3. **Default when unspecified:** `natural_text` (pure discussion prose only).

## Workflow

Execute these four steps in order. Always run Python scripts with `PYTHONDONTWRITEBYTECODE=1 python3 -B` so zero bytecode files are created.

### Step 1: Deterministic Intake (`intake_discussion.py`)

Locate the active case input directory (e.g., `/input` or the case folder declared in the task prompt / `environment/resources.yaml`) and run:

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/intake_discussion.py \
  --input-dir <case_input_dir> \
  --work-dir /app/work
```

This writes `/app/work/discussion_brief.json` (file inventory with SHA-256 hashes, `output_mode`, language, editorial length target, locked empirical numeric facts, mandatory design boundaries, null findings, actual limitations, supplied citations, source-classified outline items, and gaps) and prints an actionable brief.

Always read the raw supplied `evidence.*` and `outline.*` files directly after intake so comparators, units, conditions, and author intent are captured verbatim.

### Step 2: Classify Outline Provenance & Lock Boundaries (in `/app/work`)

Verify every item in `discussion_brief.json -> outline_classification` against the raw records (see [claim-ledger.md](references/claim-ledger.md)):

| Provenance Class | Rule | Drafting Action |
|---|---|---|
| `established_fact` | Verified in `evidence.*` | Include with exact values, intervals, units, comparators, and conditions |
| `author_interpretation` | Stated mechanism/explanation tied to data | Match inferential strength to design; never upgrade to causal proof |
| `unverified_question` | Speculative prompt ("会不会/是否/可能还有/check whether") or outline concern absent from `evidence.*` | **GUARDED:** Never assert as an existing defect, confounder, or limitation |
| `future_recommendation` | Proposed next step or validation | Keep strictly prospective; never write as completed work or present defect |
| `actual_limitation` | Design boundary or shortcoming backed by `evidence.*` | Preserve explicitly with exact scope; never expand into vague boilerplate |
| `missing_or_conflict` | Missing/unreadable file or unresolved conflict | Do not guess or average; disclose the concrete gap honestly |

Critical R1–R3 locks:
- **Prevent defensive boilerplate (R1):** Never add unanchored caveats (`值得注意的是`, `需要指出的是`, `不可否认`, `一定程度上`, `某种程度上`, `可能存在其他未测因素`, `尚有待进一步研究证实`, `由于样本量有限`, `本研究存在若干局限`, `it should be noted that`, `to some extent`, `other unmeasured factors may`, `further studies are needed to confirm`, `due to limited sample size`, `several limitations remain`) unless that exact limitation is documented in `evidence.*`.
- **Protect real boundaries & null results (R2):** Never drop documented design boundaries (non-randomized design, observational scope, scale-up/validation scope, statistical power / detectable effect range) or null/negative findings. Never turn non-significance into proof of equivalence unless an equivalence test is reported.
- **Lock facts & inferential strength (R3):** Preserve exact point estimates, intervals (CI/SD/IQR/range), units, sample sizes, directions, and comparators. On non-randomized/observational designs, avoid causal verbs (`证明`, `证实`, `导致`, `引起`, `proves`, `causes`). Never invent external citations.

### Step 3: Draft Clean Prose to `/app/work/draft.txt`

Write cohesive, directly editable discussion prose in the requested language and editorial length range, saving the exact clean text to `/app/work/draft.txt`:

1. **Primary findings & conditions:** Open directly with observed results (exact estimates, intervals, units, comparators, conditions) — zero throat-clearing.
2. **Bounded interpretation/mechanism:** Explain only evidence-supported mechanisms with design-proportional language.
3. **Real boundaries & null findings:** State documented design limits, validation/scale bounds, power/effect ranges, and null findings concisely and specifically — no apologetic padding and no promoted unverified questions.
4. **Prospective follow-up:** Close by connecting real boundaries to the author's planned next steps in future-facing language.

### Step 4: Deterministic Audit (`audit_discussion.py`) & Final Delivery

Run the R1–R4 auditor on `/app/work/draft.txt`:

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/audit_discussion.py \
  --brief /app/work/discussion_brief.json \
  --draft /app/work/draft.txt \
  --json-out /app/work/audit_report.json
```

Inspect `/app/work/audit_report.json` and stdout:
- Fix every `ERROR` (R1 unanchored hedging / promoted unverified question; R2 missing boundary / null finding / equivalence fallacy; R3 unanchored number / missing intervals / causal escalation / unsupplied citation; R4 JSON/code-fence/table/chatter/outline leakage or severe length mismatch) and review `WARN` items.
- Re-run `audit_discussion.py` after edits until `status` is `PASS` (or justified `PASS_WITH_WARNINGS`).
- **Final Delivery:**
  - In `natural_text` mode: emit **ONLY** the audited text from `/app/work/draft.txt` as your final main response — nothing before or after it.
  - In `structured_contract` mode: write the exact contract artifact with verified `case_id` and audited prose.

## Validation

Confirm before final delivery (recording only checks actually executed in `/app/work/audit_report.json`):

1. **R1 Defensive-hedging prevention:** Zero unanchored boilerplate; zero `unverified_question` items promoted into study defects; zero prospective plans written as completed work.
2. **R2 Necessary information & boundaries:** All documented design boundaries, validation/scale bounds, power/effect ranges, actual limitations, and null findings retained accurately.
3. **R3 Fact & inferential fidelity:** All values, intervals, units, sample sizes, and directions match `evidence.*`; no fabricated numbers, causal escalation, or unsupplied citations.
4. **R4 Delivery cleanliness:** Cohesive, editable prose matching language and editorial range; in `natural_text` mode, zero JSON, code fences, meta-tables, or chatter.
5. **Reproducibility:** `/app/work/discussion_brief.json`, `/app/work/draft.txt`, and `/app/work/audit_report.json` saved cleanly with hashes and honest verdicts.

## Failure Modes & 900s Degradation Order

| Failure Mode | Required Action |
|---|---|
| Outline concern absent from `evidence.*` | Keep as `unverified_question`; never assert as a study limitation or confounder. |
| Record vs. outline numeric/factual conflict | Anchor to `evidence.*`; disclose unresolved conflicts honestly instead of guessing. |
| Missing, unreadable, or empty material | Record in `conflicts_and_gaps`; draft only supported scope and state exact gap without fabricating evidence. |
| No external literature supplied | Stay strictly within supplied materials; never browse or cite from memory. |
| Unexpected input schema breaks script | Inspect raw files directly, apply the six-class provenance and R1–R4 audit rules manually in `/app/work`, and deliver clean output matching `output_mode`. |

**900s / 64-turn Degradation Order:**
1. **Tier 1 (Mandatory):** Run `intake_discussion.py` (or read raw `input.json`, `evidence.*`, `outline.md`) and lock numbers, intervals, design boundaries, null findings, and `unverified_question` guards.
2. **Tier 2 (Mandatory):** Draft complete, clean prose to `/app/work/draft.txt` honoring `output_mode` and every core boundary.
3. **Tier 3 (Mandatory):** Run `audit_discussion.py` once and resolve all `ERROR`-level R1–R4 findings before responding.
4. **Tier 4 (Deferrable):** Minor stylistic polishing. Never skip boundary locks or emit JSON/meta-tables in `natural_text` mode under budget pressure.
