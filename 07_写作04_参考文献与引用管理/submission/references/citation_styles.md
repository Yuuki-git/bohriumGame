# Supported Citation & Bibliography Styles

This reference specifies exact deterministic formatting rules implemented in `scripts/sync_and_format.py` and verified by `scripts/audit_citations.py`.

## 1. GB/T 7714—2015 (`gbt7714_numeric` & `gbt7714_author_year`)

### Document Type Indicators (文献类型标识)
| Canonical Type | Code | Typical Source |
| --- | --- | --- |
| `journal_article` | `[J]` / `[J/OL]` | Periodical / journal paper (`[J/OL]` for online-only) |
| `conference_paper` | `[C]//` | Conference proceedings (`//` before proceedings title) |
| `book` / `book_chapter` | `[M]` / `[M]//` | Monograph (`[M]`) or analytic book chapter (`[M]//`) |
| `thesis` | `[D]` | Master's / Doctoral dissertation |
| `report` | `[R]` | Technical or research report |
| `standard` | `[S]` | Technical standard |
| `patent` | `[P]` | Patent document |
| `preprint` / `webpage` | `[EB/OL]` | arXiv/bioRxiv preprint or online electronic resource |
| `newspaper` | `[N]` | Newspaper article |
| `other` | `[Z]` | Unclassified document |

### Author & Punctuation Rules
- **Author limit**: List up to 3 authors. If more than 3 authors exist:
  - Chinese records: append `, 等` (e.g., `张伟, 李明, 王芳, 等.`).
  - English records: append `, et al.` (e.g., `SMITH J A, LEE K, CHEN M, et al.` / author-year `SMITH J A, LEE K, CHEN M, et al., 2022.`).
  - Never use `等` on English records or `et al` on Chinese records.
- **Name format**:
  - Chinese authors: full name with no comma or space (`张伟`).
  - Western authors: uppercase surname followed by space and uppercase initials without periods (`SMITH J A`).
- **Punctuation**: Uniform half-width ASCII bibliographic separators (`. `, `, `, `: `) across both Chinese and English records per GB/T 7714—2015 §4.5.
- **In-text numbering**:
  - `gbt7714_numeric`: `[1]`, `[1, 2]`, `[1-3]`, `[1-3, 5]` (or superscript `^[1-3]` / native Word superscript).
  - `gbt7714_author_year`: `(张伟等, 2023)`, `(Smith et al., 2020)`, multi-citation separated by `; `.

### Templates
- **Journal (Numeric)**: `[1] 作者. 题名[J]. 刊名, 出版年, 卷(期): 起止页码. DOI: 10.xxxx/....`
- **Journal (Author-Year)**: `作者, 出版年. 题名[J]. 刊名, 卷(期): 起止页码. DOI: 10.xxxx/....`
- **Conference**: `[2] 作者. 题名[C]//会议录名称. 出版地: 出版者, 出版年: 起止页码.`
- **Preprint/Online**: `[3] 作者. 题名[EB/OL]. arXiv:2305.12345. (2023). https://arxiv.org/abs/2305.12345.`

## 2. APA 7th Edition (`apa7`)
- **In-text**: Parenthetical `(Smith, 2020)`, `(Smith & Lee, 2020)`, `(Smith et al., 2020)`; multiple citations sorted alphabetically separated by `; `. Same-author-same-year disambiguated automatically as `2023a`, `2023b`.
- **Authors**: `Surname, F. M.`; up to 20 authors (`&` before final author; >20 lists first 19, `...`, final author).
- **Journal**: `Smith, J. A., & Lee, K. (2022). Article title. *Journal Name*, *14*(3), 112–125. https://doi.org/10.xxxx/...`
- **Page ranges**: En-dash (`–`).
- **DOI**: Full URL form `https://doi.org/...`.
- **Ordering**: Alphabetical by first author surname, then year ascending.

## 3. IEEE (`ieee`)
- **In-text**: Sequential numeric `[1]`, `[1], [2]`, `[1]–[3]`, `[1]–[3], [5]` (strict order of first appearance).
- **Authors**: `F. M. Surname`; up to 6 authors (`and` before final); >6 uses `F. M. First *et al.*`.
- **Journal**: `[1] J. A. Smith and K. Lee, "Article title," *Journal Name*, vol. 14, no. 3, pp. 112–125, 2022, doi: 10.xxxx/...`
- **Conference**: `[2] J. A. Smith, "Title," in *Proc. Conf.*, 2022, pp. 10–18, doi: ...`

## 4. Nature (`nature`)
- **In-text**: Superscript sequential numeric `<sup>1</sup>`, `<sup>1,2</sup>`, `<sup>1–3</sup>` (or `[1–3]` if bracket notation forced).
- **Authors**: `Surname, F. M.`; up to 5 authors (`&` before last); >5 uses `First *et al.*`.
- **Journal**: `1. Smith, J. A. & Lee, K. Article title. *Nature* **14**, 112–125 (2022). https://doi.org/10.xxxx/...`

## 5. Vancouver / ICMJE (`vancouver`)
- **In-text**: Sequential numeric `[1]`, `[1, 2]`, `[1-3]` (strict order of first appearance).
- **Authors**: `Surname FM` (no periods after initials); up to 6 authors; >6 uses first 6 + `, et al`.
- **Journal**: `1. Smith JA, Lee K. Article title. Journal Name. 2022;14(3):112-125. doi:10.xxxx/...`
