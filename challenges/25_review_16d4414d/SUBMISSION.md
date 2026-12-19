# Submission — Paper Argument and Cross-Section Consistency Audit

## 好任务
This Skill targets a common review failure: a paper can read smoothly while its conclusions exceed its evidence, a method does not answer a promised question, or abstract/body/table claims disagree. It turns review into a source-grounded, reproducible claim–evidence check with precise anchors and actionable revisions. It does not try to maximize the number of findings; unsupported allegations make review less useful.

## 好作品
Load `SKILL.md` for a manuscript-review task involving claims, evidence, reasoning, and section consistency. At runtime it requires the agent to inspect `/input/case.json`, `/input/task.md`, and every supplied input file, preserve the complete actual `output_contract` and `case_id`, and write an early honest partial result before updating it. The workflow distinguishes author claims, attributed claims, and explicit hypotheticals; matches claims to same-target evidence; checks inference and applicable cross-section alignments; validates anchors; and reports severity, impact, confidence, uncertainty, verification status, and concrete suggestions within the contract schema. It avoids default web research and explicitly handles unreadable, missing, truncated, and inaccessible evidence.

The Skill is intended for source-based scientific argument review, not language editing, plagiarism or misconduct judgments, reference formatting, raw-data/statistical reanalysis, or submission strategy. Case-specific facets and exact contract enums take precedence over its general checklist. Suggested fields are used only where the actual contract permits them.

## 好效果
No official fixed-case run, baseline comparison, A/B evaluation, or platform result was available or performed while authoring this package. Therefore no quality or efficiency gain is claimed. The package includes a synthetic illustration only; it is not an official case or result. The platform's actual three cases and comparison should be used to measure effectiveness.

The challenge awards a GitHub bonus, but this workspace task did not authorize publishing or pushing. No `GITHUB_URL.txt` is supplied, and no GitHub URL is claimed.
