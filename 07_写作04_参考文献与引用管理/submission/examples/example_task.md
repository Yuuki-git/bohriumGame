# [ILLUSTRATIVE EXAMPLE ONLY — NOT A FORMAL CASE OUTPUT]

## Task Description
1. Deduplicate the provided reference library (`example_library.bib`), upgrading any arXiv preprint to its formally published journal version while recording preprint provenance.
2. Clean up `example_manuscript.md`:
   - Reorder out-of-order numeric citations (`[2]` appearing before `[1]`) into continuous `1..N` order of first appearance.
   - Insert a claim-level citation supporting the reported benchmark accuracy (`93.4%`) at the exact claim clause.
   - Remove the dangling reference `[99]` that does not exist in the input library.
3. Format the synchronized bibliography according to **GB/T 7714—2015 (Sequential Numeric)** and emit `.bib`, `.ris`, `.csl.json`, a deduplication/sync diff report, and a claim-to-reference alignment ledger.
