"""Pure helpers for traceable scholarly-search records.

No network access, provider assumptions, or embedded literature data.
"""

import re
import unicodedata
from collections.abc import Mapping, Sequence

_DOI_PREFIX = re.compile(r"^(?:doi\s*:\s*|https?://(?:dx\.)?doi\.org/)", re.IGNORECASE)
_DOI_SHAPE = re.compile(r"10\.\d{4,9}/\S+", re.IGNORECASE)
_SCORE_FIELDS = (
    "topic_match",
    "question_fit",
    "context_match",
    "study_type_fit",
)
_IDENTIFIER_FIELDS = ("doi", "pmid", "pmcid")


def normalize_doi(value):
    """Normalize a DOI string; return None when it is absent or malformed."""
    if value is None:
        return None
    text = unicodedata.normalize("NFKC", str(value)).strip()
    text = _DOI_PREFIX.sub("", text).strip().rstrip(".,; ")
    if not _DOI_SHAPE.fullmatch(text):
        return None
    return text.casefold()


def normalize_title(value):
    """Case-fold and collapse punctuation/spacing for cautious title matching."""
    if value is None:
        return ""
    text = unicodedata.normalize("NFKC", str(value)).casefold()
    chars = [char if char.isalnum() else " " for char in text]
    return " ".join("".join(chars).split())


def _field(record, name):
    """Read common capitalization variants without changing the source record."""
    for key, value in record.items():
        if str(key).casefold() == name:
            return value
    return None


def _normalize_identifier(field, value):
    if value is None:
        return None
    text = unicodedata.normalize("NFKC", str(value)).strip()
    if not text:
        return None
    if field == "doi":
        return normalize_doi(text)
    text = text.casefold()
    if field == "pmid":
        text = re.sub(r"^pmid\s*:\s*", "", text)
        return text if text.isdigit() else None
    if field == "pmcid":
        text = re.sub(r"^pmc\s*", "", text)
        return "pmc" + text if text.isdigit() else None
    return None


def _identifier(record, field):
    aliases = {
        "doi": ("doi",),
        "pmid": ("pmid", "pubmed_id"),
        "pmcid": ("pmcid",),
    }
    for alias in aliases[field]:
        value = _field(record, alias)
        normalized = _normalize_identifier(field, value)
        if normalized:
            return normalized
    return None


def _first_author(record):
    authors = _field(record, "authors")
    if authors is None:
        authors = _field(record, "author")
    if isinstance(authors, str):
        first = re.split(r"\s*;\s*|\s*\|\s*", authors, maxsplit=1)[0]
    elif isinstance(authors, Sequence) and not isinstance(authors, (bytes, bytearray)):
        if not authors:
            return ""
        first = authors[0]
        if isinstance(first, Mapping):
            first = first.get("name") or " ".join(
                part for part in (first.get("given"), first.get("family")) if part
            )
        elif not isinstance(first, str):
            return ""
    else:
        return ""
    return normalize_title(first)


def _year(record):
    value = _field(record, "publication_year")
    if value is None:
        value = _field(record, "year")
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value if 1000 <= value <= 3000 else None
    match = re.match(r"^\s*(\d{4})(?:\D|$)", str(value))
    return int(match.group(1)) if match else None


def same_work_support(left, right):
    """Return conservative pairwise identity support, not a final merge decision.

    A shared exact DOI/PMID/PMCID is positive identity evidence. If both records
    supply different values for the same identifier type, they are not matched.
    Otherwise, title + lead author + year must all match exactly after
    normalization. Missing fallback fields never count as a match.
    """
    if not isinstance(left, Mapping) or not isinstance(right, Mapping):
        raise TypeError("records must be mappings")

    left_ids = {field: _identifier(left, field) for field in _IDENTIFIER_FIELDS}
    right_ids = {field: _identifier(right, field) for field in _IDENTIFIER_FIELDS}
    if any(left_ids[field] and left_ids[field] == right_ids[field] for field in _IDENTIFIER_FIELDS):
        return True
    if any(
        left_ids[field] and right_ids[field] and left_ids[field] != right_ids[field]
        for field in _IDENTIFIER_FIELDS
    ):
        return False

    left_title = normalize_title(_field(left, "title"))
    right_title = normalize_title(_field(right, "title"))
    left_author = _first_author(left)
    right_author = _first_author(right)
    left_year = _year(left)
    right_year = _year(right)
    return bool(
        left_title
        and left_title == right_title
        and left_author
        and left_author == right_author
        and left_year is not None
        and left_year == right_year
    )


def score_relevance(dimensions):
    """Sum four explicit 0–2 human judgments; never infer them from metadata."""
    if not isinstance(dimensions, Mapping) or set(dimensions) != set(_SCORE_FIELDS):
        raise ValueError("provide exactly the four documented relevance dimensions")
    values = []
    for field in _SCORE_FIELDS:
        value = dimensions[field]
        if isinstance(value, bool) or not isinstance(value, int) or value not in (0, 1, 2):
            raise ValueError("each relevance dimension must be an explicit integer 0, 1, or 2")
        values.append(value)
    return sum(values)


def rank_candidates(records):
    """Stable-sort records by preassigned review_score; preserve ties and inputs."""
    if isinstance(records, (str, bytes)):
        raise TypeError("records must be a sequence of record mappings")
    ranked = list(records)
    for record in ranked:
        if not isinstance(record, Mapping):
            raise TypeError("each record must be a mapping")
        score = record.get("review_score")
        if isinstance(score, bool) or not isinstance(score, int) or not 0 <= score <= 8:
            raise ValueError("review_score must be an explicit integer from 0 to 8")
    return sorted(ranked, key=lambda record: -record["review_score"])
