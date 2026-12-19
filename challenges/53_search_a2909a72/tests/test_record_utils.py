import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.record_utils import (
    normalize_doi,
    normalize_title,
    rank_candidates,
    same_work_support,
    score_relevance,
)


class RecordUtilityTests(unittest.TestCase):
    def test_doi_prefix_case_and_punctuation_normalize(self):
        self.assertEqual(
            normalize_doi("https://doi.org/10.5555/Fictional.42."),
            "10.5555/fictional.42",
        )
        self.assertEqual(normalize_doi(" DOI: 10.5555/FICTIONAL.42 "), "10.5555/fictional.42")

    def test_invalid_or_missing_doi_is_not_an_identity(self):
        self.assertIsNone(normalize_doi(None))
        self.assertIsNone(normalize_doi("not-a-doi"))
        self.assertIsNone(normalize_doi("10.12/no-registrant-digits"))

    def test_title_normalization_is_unicode_and_spacing_aware(self):
        self.assertEqual(
            normalize_title("  A—Synthetic:   TEST! " ),
            "a synthetic test",
        )
        self.assertEqual(normalize_title("α-β study"), "α β study")

    def test_shared_doi_is_positive_pairwise_identity_support(self):
        left = {"doi": "https://doi.org/10.5555/DEMO.1", "title": "First title"}
        right = {"DOI": "doi:10.5555/demo.1", "title": "Different source title"}
        self.assertTrue(same_work_support(left, right))

    def test_title_author_year_fallback_requires_all_three_fields(self):
        left = {
            "title": "A fictional method for a synthetic task",
            "authors": ["Example, Ada", "Other, Bo"],
            "year": 2024,
        }
        right = {
            "title": "A Fictional Method for a Synthetic Task!",
            "author": "Example, Ada; Other, Bo",
            "publication_year": "2024-02-01",
        }
        self.assertTrue(same_work_support(left, right))
        self.assertFalse(same_work_support(left, {"title": left["title"], "year": 2024}))

    def test_conflicting_dois_prevent_title_fallback(self):
        left = {
            "doi": "10.5555/version-a",
            "title": "A repeated synthetic title",
            "authors": ["Example, Ada"],
            "year": 2024,
        }
        right = {
            "doi": "10.5555/version-b",
            "title": "A repeated synthetic title",
            "authors": ["Example, Ada"],
            "year": 2024,
        }
        self.assertFalse(same_work_support(left, right))

    def test_fallback_rejects_author_or_year_conflict(self):
        base = {"title": "A synthetic paper", "authors": ["Example, Ada"], "year": 2024}
        other_author = {"title": base["title"], "authors": ["Sample, Bea"], "year": 2024}
        other_year = {"title": base["title"], "authors": base["authors"], "year": 2025}
        self.assertFalse(same_work_support(base, other_author))
        self.assertFalse(same_work_support(base, other_year))

    def test_score_uses_only_four_explicit_judgments(self):
        self.assertEqual(
            score_relevance(
                {
                    "topic_match": 2,
                    "question_fit": 1,
                    "context_match": 2,
                    "study_type_fit": 0,
                }
            ),
            5,
        )
        with self.assertRaises(ValueError):
            score_relevance({"topic_match": 2})
        with self.assertRaises(ValueError):
            score_relevance(
                {
                    "topic_match": True,
                    "question_fit": 1,
                    "context_match": 1,
                    "study_type_fit": 1,
                }
            )

    def test_ranking_is_stable_for_ties_and_does_not_mutate_records(self):
        first = {"id": "synthetic-A", "review_score": 4, "citation_count": 999}
        second = {"id": "synthetic-B", "review_score": 4, "citation_count": 0}
        third = {"id": "synthetic-C", "review_score": 7}
        original = [first, second, third]
        self.assertEqual([row["id"] for row in rank_candidates(original)], ["synthetic-C", "synthetic-A", "synthetic-B"])
        self.assertEqual(original, [first, second, third])
        with self.assertRaises(ValueError):
            rank_candidates([{"review_score": 9}])


if __name__ == "__main__":
    unittest.main()
