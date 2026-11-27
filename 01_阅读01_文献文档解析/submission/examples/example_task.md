<!-- [ILLUSTRATIVE EXAMPLE ONLY — NOT A FORMAL CASE OUTPUT] -->
# Example Task: Two-Column Scientific Paper Structural Parsing

Parse the provided scientific PDF (`sample_paper.pdf`) into a verifiable, structured representation:

1. Extract full reading-order prose across all columns and pages without interleaving columns or mixing running headers/footers into body text.
2. Identify title, authors, affiliations, abstract, hierarchical sections, figure/table captions, display equations (preserving Greek letters and superscripts/subscripts), footnotes, and references.
3. Reconstruct all tables (including any cross-page continued tables) into structured JSON, HTML, and Markdown formats.
4. Anchor every extracted item to its source PDF page index, block ID, and bounding box.
5. Report any unreadable, garbled, or image-only regions explicitly under `uncertainty` rather than guessing missing text.
6. Write all outputs to `/app/output/`, preserving `case_id` and all original `output_contract` fields in `/app/output/result.json`.
