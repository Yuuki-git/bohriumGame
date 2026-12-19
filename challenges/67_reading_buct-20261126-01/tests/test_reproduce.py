"""Synthetic scalar/block unit tests only; contains no paper data or answers."""

import importlib.util
import sys
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "src" / "reproduce.py"
SPEC = importlib.util.spec_from_file_location("local_reproduce", SCRIPT)
reproduce = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = reproduce
SPEC.loader.exec_module(reproduce)


def block(block_id, bbox, kind="text", parser_index=0):
    return {"block_id": block_id, "bbox": bbox, "kind": kind, "parser_index": parser_index}


class SyntheticGeometryTests(unittest.TestCase):
    def test_assigns_stable_physical_page_ids(self):
        self.assertEqual(reproduce.block_id(7, 12), "p07-b012")
        self.assertEqual(reproduce.block_id(123, 1004), "p123-b1004")

    def test_double_column_order_requires_geometry_evidence(self):
        fixture = [
            block("p01-b000", [40, 10, 270, 30], parser_index=0),
            block("p01-b001", [320, 10, 550, 30], parser_index=1),
            block("p01-b002", [40, 50, 270, 70], parser_index=2),
            block("p01-b003", [320, 50, 550, 70], parser_index=3),
        ]
        result = reproduce.geometry_order(fixture, 600)
        self.assertEqual(result["status"], "geometry_supported_two_column")
        self.assertEqual(result["ordered_block_ids"], ["p01-b000", "p01-b002", "p01-b001", "p01-b003"])

    def test_ambiguous_center_block_suppresses_inferred_order(self):
        fixture = [
            block("p01-b000", [40, 10, 270, 30], parser_index=0),
            block("p01-b001", [320, 10, 550, 30], parser_index=1),
            block("p01-b002", [40, 50, 270, 70], parser_index=2),
            block("p01-b003", [320, 50, 550, 70], parser_index=3),
            block("p01-b004", [285, 80, 315, 100], parser_index=4),
        ]
        result = reproduce.geometry_order(fixture, 600)
        self.assertEqual(result["status"], "unresolved_cross_gutter_blocks")
        self.assertIsNone(result["ordered_block_ids"])

    def test_single_column_geometry(self):
        fixture = [
            block("p01-b000", [40, 10, 550, 30], parser_index=0),
            block("p01-b001", [42, 40, 548, 60], parser_index=1),
            block("p01-b002", [41, 70, 549, 90], parser_index=2),
        ]
        self.assertEqual(reproduce.geometry_order(fixture, 600)["status"], "geometry_supported_single_column")


class SyntheticTextTests(unittest.TestCase):
    def test_extracts_sentence_candidate(self):
        sentence, status = reproduce.first_sentence("A sample sentence. A second sentence.")
        self.assertEqual(sentence, "A sample sentence.")
        self.assertEqual(status, "punctuation_boundary_candidate")

    def test_does_not_treat_common_abbreviation_as_sentence_end(self):
        sentence, _ = reproduce.first_sentence("This uses e.g. a test value. More follows.")
        self.assertEqual(sentence, "This uses e.g. a test value.")

    def test_unterminated_text_is_missing(self):
        sentence, status = reproduce.first_sentence("Text without a clear sentence boundary")
        self.assertIsNone(sentence)
        self.assertEqual(status, "no_unambiguous_sentence_terminator")

    def test_heading_requires_explicit_or_typographic_evidence(self):
        accepted, evidence = reproduce.heading_candidate("2. Methods", [10.0], 10.0, ["Regular"])
        self.assertTrue(accepted)
        self.assertIn("numbered-heading-pattern", evidence)
        rejected, _ = reproduce.heading_candidate("A long ordinary paragraph continues.", [10.0], 10.0, ["Regular"])
        self.assertFalse(rejected)

    def test_formula_number_requires_visible_equation_operator(self):
        fixture = {"block_id": "p07-b012", "text": "x = y + z (3)"}
        result = reproduce.formula_candidates(fixture, 7, None)
        self.assertEqual(result[0]["number"], "(3)")
        self.assertEqual(result[0]["locator"]["block_ids"], ["p07-b012"])
        not_formula = {"block_id": "p07-b013", "text": "See reference (3)"}
        self.assertEqual(reproduce.formula_candidates(not_formula, 7, None), [])

    def test_locator_keeps_pdf_label_separate_from_printed_page(self):
        found = reproduce.locator(7, "iv", ["p07-b012"])
        self.assertEqual(found["physical_page"], 7)
        self.assertEqual(found["pdf_page_label"], "iv")
        self.assertIsNone(found["printed_page_number"])
        self.assertEqual(found["block_ids"], ["p07-b012"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
