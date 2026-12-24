---
name: evidence-grounded-experimental-result-interpretation
description: Interpret supplied experimental measurements, multi-sheet workbooks, curves, and device logs as source-linked trends, candidate anomalies, evidence-ranked cause hypotheses, and runnable verification checks via deterministic QC screening and strict contract auditing. Use for bounded experimental result interpretation; not for inventing wet-lab data, unsupported causal claims, silent outlier deletion, or replacing domain/safety review.
---

# Evidence-Grounded Experimental Result Interpretation

Turn supplied measurements, traces, workbooks, and logs into a reproducible five-part interpretation: (1) source-linked trends; (2) localized candidate anomalies; (3) evidence-ranked cause candidates (supporting + contrary/missing evidence); (4) executable verification checks; and (5) clearly **proposed** conditional follow-up experiments. Correlation, coincidence, or a single abnormal trace **does not establish mechanism or causation**.

## Runtime contract

1. **Read actual inputs first**: read `/input/case.json`, `/input/task.md`, and every supplied table, curve/trace, workbook (`.xlsx`), MATLAB script, sample/batch map, device log, threshold note, and `output_contract`. Preserve exact `case_id` and full `output_contract` (all nested fields, types, enums, and artifacts).
2. **Respect concrete dataset modalities**: actual organizer inputs may include `197 raw bending traces` + original sample workbook/MATLAB, a `5-split/2-estimator Iris` computational experiment, or an alternative `Cefixime` 12-sheet primary workbook + paper. Keep case modalities strictly separate—computational folds/estimators are **not wet-lab replicates**, and 12 workbook sheets are not 12 independent experiments unless the source says so. Never cross-use files or invent wet measurements, causes, or replicates.
3. **Read-only `/input` & zero bytecode**: treat `/input` as strictly read-only, place intermediate files in `/app/work`, write final outputs to `/app/output/result.json`, and run Python with `PYTHONDONTWRITEBYTECODE=1 python3 -B`.
4. **Budget discipline**: within 64 requests / 900 seconds / 16,384 tokens, run deterministic screening in Step 1, save an honest early checkpoint (`partial`/`blocked`, never `"completed"` prematurely), and run strict auditing before finishing.

## Workflow

### Step 1 — Deterministic QC Screening, Workbook Profiling & Early Checkpoint

Immediately run the deterministic screener over `/input`:

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/screen_experiment.py \
  --input-dir /input --work-dir /app/work --init-output /app/output/result.json
```

1. Inspect `/app/work/experiment_screen.json` covering all CSV/TSV, JSON, and multi-sheet `.xlsx` files, SHA-256 hashes, duplicate sample IDs, `<LOD`/`ND`/`OVR`/`NaN` censored/saturated values, per-group mean/SD/CV%, modified Z-score (MAD) & Tukey `1.5*IQR` outlier candidates, monotonic run-order drift (Spearman `rho`), and raw-vs-without-flagged sensitivity deltas.
2. If critical inputs are missing or corrupt (`parse_status="failed"`), keep `case_status="blocked"`, report exact blockers, and jump to Step 5.
3. Build a source map tying each measurement to file/sheet/row/cell/trace ID, batch/channel/timepoint, controls, and original units; keep unmapped traces unresolved rather than matching by row order.

### Step 2 — Validate Thresholds, Controls & Preserve Raw vs Sensitivity Views

1. Use task-supplied QC limits and baselines first; if thresholds are absent or conflicting, **do not invent a numeric cutoff**—label statistical flags (IQR/MAD) explicitly as review candidates rather than invalid samples.
2. Preserve raw values and report raw vs sensitivity-excluding-flagged metrics side-by-side; never silently delete outliers or recode `<LOD`/saturated bounds to `0`.
3. State exact window, baseline/control, direction, magnitude, units, and method for every trend claim.

### Step 3 — Rank Differential Cause Candidates & Design Executable Checks

Use `references/result-interpretation-ledger.md` as a working aid in `/app/work` (never replacing `output_contract`):
1. Consider competing categories from supplied evidence only: (a) instrument/calibration/saturation artifact, (b) sample/batch/protocol deviation, (c) logging/unit/encoding error, and (d) genuine physical/biological or stochastic variability.
2. For each candidate record supporting evidence + locator, contrary/missing diagnostic evidence, discriminating signature, bounded qualitative priority, and whether verification is non-destructive or needs remeasurement/approval. Never collapse multiple candidates into a single "proven" cause.
3. Specify concrete verification actions (exact file/sheet/row/log field to inspect, calibration check, batch/control check) and clearly label all follow-up experiment suggestions as **proposed** and conditional on safety/ethics/resource approval.

### Step 4 — Assemble Contract-Compliant Five-Part Output

Deliver in the exact `output_contract` shape (covering Trend, Anomalies, Cause candidates, Verification, and Proposed next experiments as permitted) with exact `case_id`, source/sheet/row locators, raw-vs-sensitivity disclosure, honest `parse_status` vs `case_status`, and explicit uninspected-file/uncertainty notes.

### Step 5 — Strict Deterministic Audit

Run the strict auditor and resolve every hard error until `"ok": true`:

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/audit_interpretation.py \
  --screen /app/work/experiment_screen.json --result /app/output/result.json --strict
```

## Minimal Synthetic Example

**Synthetic input (illustrative only):** `/input/case.json` (`case_id="SYN-EXP-001"`), `/input/assay.csv` containing sample `SYN-04` (batch `B1`, value `8.1 unit-X`, supplied upper QC limit `7.5 unit-X`) and one `<LOD` blank reading.
**Execution:** `screen_experiment.py` flags `SYN-04` and `<LOD` with raw-vs-sensitivity summary -> report `0.6 unit-X` threshold exceedance, rank calibration drift vs batch prep vs variability with missing-log evidence noted, propose a calibration check before remeasurement -> `audit_interpretation.py --strict` exits `0` with `"ok": true`.

## Validation checklist

- [ ] `screen_experiment.py` ran cleanly; all supplied files, workbook sheets, SHA-256 hashes, censored tokens, and candidate anomalies are captured in `/app/work/experiment_screen.json`.
- [ ] Units, baselines, controls, and supplied thresholds are preserved; no invented numeric cutoffs or silent outlier deletions.
- [ ] Wet vs computational experiments, replicates vs CV folds, and workbook sheets vs independent experiments are never conflated.
- [ ] Every high-severity screened anomaly is accounted for with exact locators; cause candidates include supporting AND contrary/missing evidence; follow-up steps are explicitly marked **proposed**.
- [ ] `audit_interpretation.py --strict` exits `0` with `"ok": true`, `0` errors, zero placeholder leaks, unchanged source hashes, exact `case_id`/`output_contract`, and honest `parse_status` vs `case_status`.

## Failure modes & 900s Degradation Order

| Situation | Required Deterministic Handling |
|---|---|
| Missing/corrupt CSV, JSON, or `.xlsx` workbook | Log exact file/error, set `parse_status="partial"`/`"failed"` (`case_status="blocked"` if core inputs fail), never fabricate rows or claim `"completed"`. |
| Sample/batch mapping ambiguous | Preserve record IDs and mark attribution unresolved; do not map by proximity. |
| Units or QC threshold missing | Retain raw values and unit ambiguity; do not invent a numeric cutoff. |
| `<LOD` / saturation / overrange readings | Flag as censored/limited; never replace with `0` or treat display cap as true concentration. |
| Missing controls or replicates | Disclose comparison limits; keep anomaly flags descriptive and avoid causal attribution. |
| Budget running low (`< 180s` or `< 8` reqs) | **Tier 1**: keep screening inventory + primary trends + localized high-severity anomalies; **Tier 2**: keep top 2–3 competing causes + concrete checks, list uninspected sheets/traces under `limitations` with honest `case_status="partial"`; **Tier 3**: run `audit_interpretation.py --strict` before exit. |

## Scope Limits

Anomaly screening flags review candidates; it does not prove sample invalidity or mechanism. Cause attribution and follow-up experiments require human experimental, statistical, and safety review.
