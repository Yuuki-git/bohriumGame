# Usage & Invocation Examples (Schema-Neutral)

These examples illustrate how to run the deterministic workflow on any new discussion-drafting case. They contain no official case content, hidden answers, or domain-specific templates.

## Example 1: Standard `natural_text` Case (End-to-End CLI + Drafting Flow)

1. **Run deterministic intake** on the case input directory:
   ```bash
   PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/intake_discussion.py \
     --input-dir /input \
     --work-dir /app/work
   ```
   Review stdout and `/app/work/discussion_brief.json` to confirm:
   - `output_mode` (`natural_text` vs `structured_contract`), language (`zh`/`en`), and editorial length target.
   - Locked numeric estimates, intervals, units, design boundaries, and null findings.
   - Guarded `unverified_question` items from the outline that must not be turned into asserted defects.

2. **Read raw materials and draft pure prose** to `/app/work/draft.txt` following the four-part narrative flow (findings & conditions -> bounded interpretation -> real boundaries & null findings -> prospective follow-up), omitting all JSON wrappers, tables, word-count chatter, and unanchored defensive boilerplate.

3. **Run deterministic R1–R4 audit**:
   ```bash
   PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/audit_discussion.py \
     --brief /app/work/discussion_brief.json \
     --draft /app/work/draft.txt \
     --json-out /app/work/audit_report.json
   ```
   Fix every reported `ERROR` in `/app/work/draft.txt` and re-run until `status` is `PASS`.

4. **Deliver the final response**:
   - When `output_mode == "natural_text"`, output **ONLY** the audited text from `/app/work/draft.txt` directly as the main response — nothing before it and nothing after it.

## Example 2: `structured_contract` Case (Reusable Adaptation)

If a case declares an explicit JSON `output_contract` (e.g., required keys `case_id` and `discussion_text` without a natural-text override):
1. Run `intake_discussion.py` — it automatically sets `output_mode = "structured_contract"` and records `output_contract`.
2. Write the JSON deliverable matching the exact contract schema to `/app/work/draft.txt` (or the declared output path).
3. Run `audit_discussion.py` — it validates JSON structure, `case_id`, and required keys, and runs the full R1–R4 prose audit on the embedded discussion text.
4. Deliver the validated artifact at the exact contract destination.
