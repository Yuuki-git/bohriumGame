<!-- [ILLUSTRATIVE EXAMPLE ONLY — NOT A FORMAL CASE OUTPUT] -->
# Illustrative Study on Layout-Faithful Scientific Document Parsing

**Authors:** A. Researcher, B. Collaborator  
**Affiliations:** Department of Computational Science, Example University  
**Source:** `sample_paper.pdf` (3 pages, backend: `pymupdf`)

## Abstract `[p1|p1_b4]`

This illustrative output demonstrates how `parsed_document.md` preserves exact page and block provenance anchors (`[p{page}|{block_id}]`), superscript/subscript notation, equations, tables, footnotes, and references.

## 1 Introduction `[p1|p1_b5]`

Scientific papers frequently combine full-width title headers with multi-column prose `[p1|p1_b6]`. *(continues -> `p1_b7`)*

continuing cleanly from the bottom of column 0 to the top of column 1 without interleaving `[p1|p1_b7]`. *(continued from `p1_b6`)*

$$ E = α_{0} x^{2} + β_{1} H_{2}O $$ (1) `[p1|p1_b8]`

## Extracted Tables Registry

### Stitched Table 2 (Pages 2-3, segments: p2_t2, p3_t1)
*Table 2. Illustrative cross-page parameter summary.*

| Sample | Temperature (K) | Yield (%) |
| --- | --- | --- |
| S-1 | 300 | 91.2 |
| S-2 | 350 | 94.6 |

## Footnotes

- `p1_fn1` (p1): * Corresponding author: researcher@example.edu

## References `[p3|p3_b8]`

- [1] Doe, J. et al. Structured PDF Layout Analysis. *Example Journal*, 2024. `[p3|p3_b9]`
