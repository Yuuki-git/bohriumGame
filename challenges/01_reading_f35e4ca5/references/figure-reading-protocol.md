# Figure-reading protocol

Use this reference when extracting image-derived values or making figure/table claims. It specifies a method, not a substitute for the case's `output_contract`. The case contract always determines the final schema.

## 1. Evidence map

For each source, preserve enough context for another reader to find it:

| Source | Minimum anchor |
|---|---|
| Image | Exact input filename; printed figure number if present; panel label; visible region or visual cue (axis, legend item, plotted feature). Record pixel coordinates only when the viewer/tool exposes a reliable coordinate frame. |
| Caption | Exact source filename and printed/PDF page; figure/caption number; a short exact phrase or sentence span. |
| Body text | Filename, printed page and/or section/paragraph, and a short exact phrase. Include the figure/table callout associated with the claim. |
| Table | Filename, printed/PDF page, table number/title, row label, column/header path, cell, and relevant footnote. Preserve merged/multi-level headings and units. |
| Missing item | The source's actual reference to it and the inventory showing that no corresponding pixels/data file were supplied. Do not claim a search beyond the files actually inspected. |

Keep separate evidence records for what is visible, what is stated by authors, and what is inferred. A body-text explanation may support a scientific interpretation, but it cannot prove that a pixel had a particular value. If sources disagree, show each source and its value independently.

## 2. Axis classification and calibration

Record axes for every panel independently unless a shared axis is explicitly shown. Capture title, printed unit, scale, direction, displayed range, major/minor ticks, labels, baseline breaks, and whether a second axis is present. Note whether tick labels are values, categories, dates, or powers of ten. Never infer a missing unit from the field or neighboring panels.

For a numeric axis with readable ticks, let `p` be the pixel coordinate along the axis (x increases to the right; y normally increases down the image). Record each calibration anchor as `(p_i, v_i)` with its literal tick label and unit. If the coordinate tool uses a different origin/direction, record that convention.

- **Linear axis:** fit `v = m p + b` to at least two tick anchors; prefer three or more distributed anchors and a least-squares fit when reliable. Predict at point coordinate `p*` using `v* = m p* + b`. A negative `m` on image y coordinates is normal. Check that intermediate tick residuals are small and that the displayed range has no break.
- **Logarithmic axis:** confirm log scaling from tick labels and spacing, not appearance alone. For base `B`, fit `log_B(v) = m p + b`, then recover `v* = B^(m p* + b)`. Values must be positive. Identify the base only when labels or source evidence supports it; otherwise report the base/scale as unknown. Do not interpolate in raw value space on a log axis.
- **Other or uncertain scale:** use the stated transform only if visible ticks/source support it. For categorical axes, report categories in plotted order; do not assign numeric distances between categories. For broken, reversed, clipped, or dual axes, report the break/direction/assignment and calibrate each uninterrupted axis segment separately only if sufficient anchors exist.

Do not extend a calibration beyond the visible tick range or through a hidden break. If the figure is rasterized or perspective-distorted, disclose that; do not use a simple linear pixel map unless distortion is negligible or corrected by an available, documented method.

## 3. Precision and uncertainty

The extracted point is an estimate of the plotted mark, not the hidden source data. If pixel coordinates are available, document how the point center/line center was chosen. Choose a pixel-position uncertainty `u_p` based on visible line width, anti-aliasing, overlap, and viewer resolution; do not present a universal pixel tolerance as if measured. Estimate calibration residual `e_fit` in the transformed axis space from the tick anchors. A conservative transformed-axis uncertainty is at least `|m| u_p + e_fit`; for a linear axis this is in the displayed units. Report an interval or rounded uncertainty consistent with that bound. If uncertainty cannot be estimated from the available view, state that it is unquantified and lower the precision; do not imply exactness.

For a base-10 log axis, if `s = log10(v)`, transformed uncertainty `u_s` implies an interval `[10^(s-u_s), 10^(s+u_s)]` (asymmetric in value space). Report the transformed uncertainty and/or interval where useful and contract-compatible. Keep more digits internally only as needed to compute; round reported values to precision supported by image resolution and tick calibration.

When pixels are visually interpretable but no reliable coordinate extraction is available, describe the direction/range qualitatively rather than inventing numeric coordinates. If a plotted point lies between ticks, label it `digitized estimate`. If a source table provides the value, label that number `directly reported` and cite the table separately from the visual estimate.

## 4. Element-specific reading

- **Series and legends:** map each visual style to exactly one label only when visible evidence supports the pairing. Record color/marker/line style and any uncertainty from grayscale printing, color overlap, or legend ambiguity. State an unresolved mapping explicitly.
- **Points, curves, bars, and peaks:** distinguish measured marks from fitted/smoothed curves, model lines, baselines, and annotations. Read data only from the plot area, not from legend exemplars. Do not infer unsampled values as measured observations. For peak position/height, state the axis and whether it is a visual estimate or directly printed value.
- **Error bars:** record which mark carries an error bar and its visible extent; state the statistic only if the source defines it. Do not convert an error-bar length into a confidence interval or standard deviation without that definition.
- **Significance:** preserve exact symbols, brackets/connectors, panel and compared groups. Cite the legend/caption/method that defines the symbols. Do not infer `p` thresholds, test, correction, sample size, or direction from a star alone.
- **Scale bars and microscopy:** capture the scale bar's displayed length/unit, panel, endpoints, and whether it is unobscured. For a specimen measure `L_px` and scale bar `S_px`, calculate `L = (L_px/S_px) S` only if the pixels and bar can be measured on the same undistorted image region. State both pixel measurements and propagate measurement uncertainty when available. Never identify a biological object or claim physical size from an unlabeled/uncalibrated bar.
- **Panels and annotations:** preserve printed panel labels and map every claim to its own panel. Separate labels, arrows, boxes, scale bars, and insets from data marks. Do not transfer a legend, unit, or scale to another panel unless the source establishes sharing.

## 5. Tables and cross-source checks

Inventory every table present in the supplied case files. Read all cells and footnotes that are legible; preserve blank, censored, `NA`, and not-reported entries as they appear. Retain original row/column order, headers, units, superscripts, symbols, and footnote markers. Mark any illegible cell with its location; do not fill it from a figure or neighboring row. If the task asks a particular question, prioritize the relevant cells but still record the inventory and whether the full table was readable.

Use the figure caption to identify panel meaning, conditions, sample definitions, error-bar legend, and symbols only to the extent it actually states them. Use body text for authors' reported interpretation and context, anchored to the exact figure/table callout. Check that conditions, groups, units, and timepoints match before associating a table row with a plotted series. If they do not clearly match, leave the relation unresolved.

For a discrepancy, retain at least: source A and value/claim; source B and value/claim; whether units, rounding, panel, condition, or sample differs; and the unresolved point. Do not silently correct transcription using outside knowledge. Arithmetic/unit conversions should show the operation and source units; preserve original values.

## 6. Suggested structured fields (use only when permitted)

This is a content checklist, not a mandated JSON schema. Map it to the exact output contract; omit a field if adding it would violate a strict schema, and place required information in the contract's corresponding field instead.

- **Case/source:** `case_id`; inspected input files; source document; visual inspection/rendering status.
- **Figure/panel:** image file; figure number; panel label; plot type; visible elements and missing/ambiguous regions.
- **Axes:** title, exact unit, scale/transform/base, direction, range, tick anchors and calibration quality; axis/series assignment for dual axes.
- **Series/observations:** legend label/style; values or qualitative trend; units; direct/digitized/interpretation class; precision and uncertainty; panel/region anchor.
- **Statistics/scale:** error-bar geometry and defined type; literal significance marks and source definition; scale bar and conversion evidence.
- **Tables:** file/page/table; headers; requested/full cell extraction; footnotes; unreadable cells.
- **Evidence/limits:** source anchors for each claim, cross-source checks or conflicts, missing input, unknown/not-reported items, manual follow-up.
- **State/checks:** contract-compatible parse/case status and per-item verification with reasons.

## 7. Final self-check

Before returning, trace every key numerical claim back to the original image or cell, and every interpretation back to the caption/body. Re-read units, signs, axis direction, scale transform, panel label, and significant-symbol bracket. Confirm no reading was taken from a legend sample or annotation. State which image/table/source could not be read and why. Report no quality score or baseline gain unless the platform actually produced that comparison.