# Multi-Format Bibliographic Field Crosswalk

Pure-Python parsers in `scripts/parse_and_dedup_library.py` and exporters in `scripts/sync_and_format.py` map all supported bibliographic formats to the unified canonical schema (`schemas/library_canonical.schema.json`).

| Canonical Field | BibTeX (`.bib`) | RIS (`.ris`) | EndNote (`.enw`) | CNKI Refworks (`.txt`) | CNKI E-Study (`.txt`) | CSL-JSON (`.json`) |
| --- | --- | --- | --- | --- | --- | --- |
| `ref_type` | `@article`, `@inproceedings`, `@book`, `@phdthesis`, `@misc`, ... | `TY` (`JOUR`, `CPAPER`, `BOOK`, `THES`, `ELEC`, ...) | `%0` (`Journal Article`, `Conference Paper`, ...) | `RT` (`Journal Article`, `Dissertation`, ...) | `SrcDatabase-来源库` | `type` (`article-journal`, `paper-conference`, ...) |
| `original_key` | `@type{citekey,` | `ID`, `AN` | `%F`, `%M` | `ID` | auto | `id` |
| `title` | `title` | `TI`, `T1` | `%T` | `T1` | `Title-题名` | `title` |
| `alt_title` | `alt_title`, `title_en`, `title_zh`, `title_cn`, `origtitle` | `TT`, `ST` | `%!`, `%Q` | `T2`, `TT`, `ET` | `Title-英文题名` | `title-short`, `translated-title` |
| `authors` | `author` (split on brace-aware ` and `) | repeated `AU`, `A1` | repeated `%A` | `A1` (`;` separated) | `Author-作者` | `author` (`[{family, given}]`) |
| `venue` | `journal`, `journaltitle`, `booktitle`, `school` | `JF`, `JO`, `JA`, `T2` | `%J`, `%B` | `JF`, `JO` | `Source-文献来源` | `container-title` |
| `year` | `year`, `date` | `PY`, `Y1`, `DA` | `%D` | `YR` | `PubTime-发表时间` | `issued.date-parts[0][0]` |
| `volume` | `volume` | `VL` | `%V` | `VO` | `Volume-卷` | `volume` |
| `issue` | `number`, `issue` | `IS` | `%N` | `IS` | `Period-期` | `issue` |
| `pages` | `pages` (`--` normalized to `-`) | `SP`–`EP` | `%P` | `OP` | `Page-页` | `page` |
| `publisher` | `publisher`, `school`, `institution` | `PB` | `%I` | `PB` | — | `publisher` |
| `place` | `address`, `location` | `CY` | `%C` | — | — | `publisher-place` |
| `doi` | `doi` | `DO` | `%R` | `DO` | `DOI` | `DOI` |
| `arxiv_id` | `eprint` (+ `archivePrefix={arXiv}`), `url`, `doi` | `UR`, `DO`, `N1` | `%U`, `%R`, `%Z` | `NO`, `LK` | `DOI` | `arxiv`, `URL` |
| `url` | `url` | `UR`, `L1` | `%U` | `LK` | — | `URL` |
| `abstract` | `abstract` | `AB`, `N2` | `%X` | `AB` | `Summary-摘要` | `abstract` |
| `keywords` | `keywords` | repeated `KW` | `%K` | `K1` | `Keyword-关键词` | — |
| `language` | `language`, `langid` | `LA` | `%G` | `LA` | auto-detected | `language` |

## Additional Supported Inputs
- **PubMed MEDLINE / `.nbib`**: Parsed natively with 6-space multi-line continuations (`PMID`, `TI`, `TT`, `FAU`/`AU`, `JT`/`TA`, `DP`, `VI`, `IP`, `PG`, `AID`/`LID` DOI extraction, `AB`, `MH`/`OT`, `LA`, `PT`, `PB`, `PL`, `IS`).
- **CNKI NoteFirst XML (`.net` / `.txt`)**: Parsed natively via `xml.etree.ElementTree` (`<Bibliography>`, `<Title Lang="...">`, `<Author>`, `<Media>`, `<Year>`, `<Volume>`, `<Issue>`, `<Pages>`, `<DOI>`, `<Abstract>`).
- **CSV / TSV (`.csv` / `.tsv`)**: Flexible bilingual header aliases (`title`/`题名`, `authors`/`作者`, `venue`/`期刊`, `year`/`年份`, `volume`/`卷`, `issue`/`期`, `pages`/`页码`, `doi`, `abstract`/`摘要`).
- **Formatted / Unstructured Reference Lists (`.txt` / `.md` / embedded manuscript `References` section / inline `case.json` or `material.json`)**: Multi-line wrapped reference re-joining and AnyStyle/GROBID-inspired heuristic parsing across GB/T 7714 (`[J]`/`[J/OL]`/`[C]//`/`[M]//`/`[D]`/`[R]`/`[S]`/`[P]`/`[EB/OL]`), plain & italicized APA 7th, IEEE, Nature, Vancouver, and unmarked Chinese journal formats.
