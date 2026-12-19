# Conservative graph reconciliation helper

This package addresses benchmark `buct-20261126-17`, whose complete local guide says: “给定一张已有图谱与一段新材料，找出可新增的节点与边，并标出与现有图谱冲突的条目，给出冲突原因。” The full guide and `meta.json` were read. Task metadata lists an ARM manifest, README, `src/reproduce.py`, execution log/results, characterization and trace artifacts. The authoring workspace supplies no case runtime, actual `case_id` or `output_contract`, observed graph, new source text, proposal records, ARM schema or native trace.

**No case-level additions, conflicts, or answer are claimed.** `characterization.json` is blocked. Templates are empty shapes, tests use invented synthetic-only in-memory fixtures, and no synthetic answer or fake trace is shipped. `arm_manifest.json` is explicitly a local manifest, not an asserted ARM-compatible schema. No network or Git operation is used.

## What the helper does

`src/reconcile.py` (launched through the metadata-compatible `src/reproduce.py`) validates a caller-supplied proposal ledger only against explicit observed graph node/edge records. It does not extract proposals from prose, use external knowledge, normalize/case-fold labels, infer ontology rules, merge aliases, or write to the graph.

Node classifications:

- `exact_identity` only when an explicit observed node ID exists and its literal label agrees;
- `alias_candidate` when literal label/alias strings overlap but no exact observed ID was supplied;
- `conflict` when an explicitly referenced observed node ID has a different literal label;
- `addition_candidate` when no literal alias overlap or exact-ID reference exists; this is only a candidate, never an insertion;
- `unresolved` for missing exact evidence, invalid spans, or a missing referenced ID.

Edges are `already_present` only for an exact observed triple or exact observed edge-ID/triple match. A differing target is a `conflict` only when an observed edge with the same source and predicate explicitly says `"functional_source": true`; otherwise no exclusivity is assumed. Edges involving unresolved/alias-only endpoints stay `unresolved`. Edges referring to a proposed new node remain candidates and are not graph mutations.

Every proposal needs at least one exact evidence span with `sentence` and Unicode-code-point `start_char`. The helper verifies `source_text[start_char:start_char + len(sentence)] == sentence`, preserves the exact sentence string and reports offsets. It does not decide whether a supplied substring is linguistically a complete sentence; that remains a reviewer task.

## Runtime input and output

Use actual case files under a read-only input root. The case JSON must contain the actual `case_id` and full `output_contract`; the helper copies both into its result without reconstructing, shortening or replacing the contract. No template value substitutes for runtime data.

Observed graph JSON shape:

```json
{
  "nodes": [{"id": "<observed-id>", "label": "<literal label>", "aliases": ["<explicit alias>"]}],
  "edges": [{
    "id": "<optional observed-edge-id>", "source": "<observed-node-id>",
    "predicate": "<literal predicate>", "target": "<observed-node-id>",
    "functional_source": false
  }]
}
```

`functional_source` must be explicitly `true` in an observed edge record to permit the narrow functional-conflict check. It is never inferred from a predicate name or domain convention. Omit it or set `false` unless the source graph explicitly records the constraint.

Proposal ledger format is shown by the blank JSON files in `templates/`. Each edge endpoint is exactly one of `{"observed_node_id":"..."}` or `{"proposal_node_id":"..."}`. Proposal IDs are local ledger references, not graph IDs. An exact edge may optionally carry `observed_edge_id`.

Run against external runtime inputs, for example:

```text
PYTHONDONTWRITEBYTECODE=1 python -u -B <package>/src/reproduce.py \
  --input-root <read-only-input-directory> \
  --case-json case.json \
  --graph-json graph.json \
  --source-text new-material.txt \
  --ledger-json proposed-ledger.json \
  --output <new-absolute-path-outside-input-root>/result.json
```

The helper inventories every regular file under the declared input root and stores relative paths, byte sizes and SHA-256 hashes, plus each input role. It rejects path traversal, absolute input references, symlinks/junctions/reparse points and non-regular input files; it rechecks the inventory before writing to catch input changes during processing. It rejects an output inside the input root, an existing output, reparse components, and (on Windows) network/device paths or alternate data streams. The output parent directory must already exist. Output is create-only; input files are read-only. The result preserves the actual `case_id`, complete `output_contract`, input inventory and provenance, exact evidence spans, reasoned classifications, and `graph_mutated: false`.

The actual `output_contract` is not available at authoring time. This helper preserves the full contract in its result but does not claim to satisfy an unknown contract's delivery paths or schema. A real runtime adapter must validate against the actual contract before submission.

## Offline checks

From this package directory:

```text
PYTHONDONTWRITEBYTECODE=1 python -u -B -m unittest discover -s tests -v
```

Tests use synthetic-only in-memory and temporary-file fixtures. They check exact ID vs alias vs addition distinction, explicit conflicts, unresolved evidence/endpoints, exact evidence retention, contract preservation and path safety. They are not benchmark results, do not invoke an official runtime/scorer, and do not produce execution logs or traces.

`execution/run.log` contains only an authoring-time blocker notice; it is not a case execution log. No native `trace/trace.jsonl` is present because no native session occurred; `trace/README.md` explains why. `execution/results/README.md` records why no case output exists. The manifest and characterization leave official runtime, score and native trace unavailable/unclaimed.
