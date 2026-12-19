# Local Chinese abstract translation reproduction

This package contains a clearly labeled **local draft answer** for benchmark `buct-20261126-04`. The only source is the short English sentence already published in `_guides/buct-20261126-04/guide.md` and `meta.json`. This is not a Skill, a separate official runtime case, or a judged/scored result.

## Candidate translation

> 我们报告了一项为期12-week的随机试验，共有240名参与者接受5 mg/day的化合物X治疗。主要终点LDL-C降低幅度在治疗组为18.4%，安慰剂组为6.1%（p<0.001）。治疗组中有9.2%发生不良事件。

The numeric strings and units are preserved verbatim: `12-week`, `240`, `5 mg/day`, `18.4%`, `6.1%`, `p<0.001`, and `9.2%`. Terminology is consistent (`compound X` → `化合物X`; `LDL-C` retained; `placebo` → `安慰剂`; `adverse events` → `不良事件`). The source gives an adverse-event rate only for the treatment arm; it assigns **no placebo adverse-event rate**, and none is added. That scope is separately recorded in `execution/results/translation.json`.

## Local reproduction

The helper uses only the Python standard library and does not access the network or install dependencies. From this package directory:

```powershell
$env:PYTHONDONTWRITEBYTECODE="1"
python -u -B src/reproduce.py
python -u -B src/reproduce.py --validate
python -u -B src/reproduce.py --help
python -u -B tests/test_reproduce.py
```

The default command deterministically writes `execution/results/translation.json` and records the actual local invocation in `execution/run.log`, `characterization.json`, `arm_manifest.json`, and a local event log at `trace/trace.jsonl`. The result content is deterministic; timestamps and the run ID in execution records reflect the actual local run. `--validate` checks the saved result without rewriting execution records.

Tests are offline and exercise synthetic in-memory result objects, exact source/numeric preservation, endpoint and AE scope, and rejection of numeric drift or an invented placebo AE rate. They do not call an official harness or scorer.

## Artifact and trace status

The manifest uses an explicitly local schema label. The inspected repository examples/tools document Skill submission and native trace validation, but do not define an official ARM manifest schema or a native trace convention for this non-Skill task. The local `trace/trace.jsonl` records actual invocations of this helper in the package-local schema `local-translation-run/v1`; it is **not** a native/official harness trace and must not be represented as one. See `trace/README.md`. `score` remains `null`; no judgment or benchmark completion is claimed.
