"""Offline synthetic unit tests only; no paper, PDF, or benchmark answers."""

import importlib.util
import sys
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "src" / "reproduce.py"
SPEC = importlib.util.spec_from_file_location("local_formula_reproduce", SCRIPT)
reproduce = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = reproduce
SPEC.loader.exec_module(reproduce)


class SyntheticIdentifierTests(unittest.TestCase):
    def test_physical_page_block_and_line_ids(self):
        self.assertEqual(reproduce.block_id(7, 12), "p07-b012")
        self.assertEqual(reproduce.line_id(7, 12, 3), "p07-b012-l003")

    def test_relation_formula_line_candidate(self):
        accepted, evidence = reproduce.formula_line_candidate("x = y + z")
        self.assertTrue(accepted)
        self.assertIn("relation_operator_and_textual_symbol", evidence)

    def test_arithmetic_expression_candidate_without_relation(self):
        accepted, evidence = reproduce.formula_line_candidate("a + b")
        self.assertTrue(accepted)
        self.assertIn("arithmetic_operator_and_multiple_textual_symbols", evidence)

    def test_prose_line_is_not_candidate(self):
        accepted, evidence = reproduce.formula_line_candidate("We use x = y in this equation.")
        self.assertFalse(accepted)
        self.assertIn("prose_word_heuristic", evidence)

    def test_standalone_label_is_not_formula(self):
        accepted, evidence = reproduce.formula_line_candidate("(12)")
        self.assertFalse(accepted)
        self.assertIn("standalone_label_not_formula", evidence)

    def test_inline_equation_label_is_directly_preserved(self):
        formula, label = reproduce._strip_inline_label("x = y + z (12)")
        self.assertEqual(formula, "x = y + z")
        self.assertEqual(label, "(12)")

    def test_separate_right_side_label_needs_geometry_match(self):
        candidate = {
            "candidate_id": "synthetic-candidate",
            "page": {"physical_page": 1},
            "equation_number": None,
            "equation_number_status": "missing_not_observed_on_candidate_line",
            "position": {"bbox_points": [40.0, 100.0, 250.0, 120.0]},
        }
        label = {"text": "(4)", "block_id": "p01-b001", "line_id": "p01-b001-l000",
                 "parser_index": 1, "line_index": 0, "bbox_points": [500.0, 102.0, 525.0, 120.0]}
        reproduce._attach_separate_number_labels([candidate], [label], 1)
        self.assertEqual(candidate["equation_number"], "(4)")
        self.assertEqual(candidate["equation_number_status"], "same_page_right_aligned_parser_line_candidate")


class SyntheticSymbolTableTests(unittest.TestCase):
    @staticmethod
    def candidate(candidate_id, text, parser_index, line_index=0):
        return {
            "candidate_id": candidate_id,
            "formula_text": text,
            "page": {"physical_page": 1, "pdf_page_label": "iv"},
            "position": {"block_id": f"p01-b{parser_index:03d}",
                         "line_id": f"p01-b{parser_index:03d}-l{line_index:03d}",
                         "parser_block_index": parser_index, "line_index": line_index,
                         "bbox_points": [10.0, 20.0, 100.0, 40.0]},
        }

    def test_lexical_symbols_have_unknown_meanings_and_first_position(self):
        candidates = [
            self.candidate("eq-later", "y = x", parser_index=5),
            self.candidate("eq-earlier", "x = α", parser_index=2),
        ]
        rows = reproduce.build_symbol_table(candidates)
        by_symbol = {row["symbol"]: row for row in rows}
        self.assertEqual(set(by_symbol), {"x", "y", "α"})
        self.assertIsNone(by_symbol["x"]["meaning"])
        self.assertEqual(by_symbol["x"]["meaning_status"], "unknown_not_inferred_from_formula_or_task_description")
        self.assertEqual(by_symbol["x"]["first_occurrence_position"]["block_id"], "p01-b002")
        self.assertEqual(by_symbol["x"]["first_occurrence_position"]["pdf_page_label"], "iv")
        self.assertEqual(by_symbol["α"]["first_occurrence_position"]["line_id"], "p01-b002-l000")

    def test_tex_function_word_is_not_reported_as_a_symbol(self):
        self.assertEqual(reproduce._symbol_matches(r"\sin(x) + \alpha"), [("x", 5), (r"\alpha", 10)])

    def test_empty_candidate_list_has_no_invented_symbols(self):
        self.assertEqual(reproduce.build_symbol_table([]), [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
