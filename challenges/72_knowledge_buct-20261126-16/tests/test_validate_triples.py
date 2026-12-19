"""Offline tests with explicitly synthetic text only; no case data or gold triples."""
from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "src" / "validate_triples.py"
SPEC = importlib.util.spec_from_file_location("local_validate_synthetic_triples", SCRIPT)
assert SPEC is not None and SPEC.loader is not None
validator = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = validator
SPEC.loader.exec_module(validator)


SYNTHETIC_SENTENCE = "Synthetic widget uses synthetic model."


def synthetic_payload(relation: str = "使用") -> dict:
    head = "Synthetic widget"
    tail = "synthetic model"
    return {
        "case_id": "synthetic-case-only",
        "output_contract": {"synthetic": True, "opaque": ["keep", 7]},
        "source_text": SYNTHETIC_SENTENCE,
        "triples": [
            {
                "head": head,
                "relation": relation,
                "tail": tail,
                "evidence": SYNTHETIC_SENTENCE,
                "head_span": {"start": SYNTHETIC_SENTENCE.index(head), "end": SYNTHETIC_SENTENCE.index(head) + len(head)},
                "tail_span": {"start": SYNTHETIC_SENTENCE.index(tail), "end": SYNTHETIC_SENTENCE.index(tail) + len(tail)},
                "evidence_span": {"start": 0, "end": len(SYNTHETIC_SENTENCE)},
            }
        ],
    }


class SyntheticTripleValidationTests(unittest.TestCase):
    def test_exact_synthetic_spans_enum_and_evidence_pass(self):
        report = validator.validate_payload(synthetic_payload())
        self.assertEqual(report["status"], "valid_local_input")
        self.assertEqual(report["triple_count"], 1)
        self.assertEqual(report["validation_errors"], [])
        self.assertEqual(report["sentence_completeness"], "not_machine_verified; caller must supply the complete original sentence verbatim")

    def test_runtime_context_is_preserved_without_interpreting_contract(self):
        payload = synthetic_payload()
        report = validator.validate_payload(payload)
        self.assertEqual(report["case_id"], payload["case_id"])
        self.assertEqual(report["output_contract"], payload["output_contract"])
        self.assertEqual(report["output_contract_status"], "preserved_opaque_not_interpreted")

    def test_present_null_runtime_fields_remain_present(self):
        payload = {
            "case_id": None,
            "output_contract": None,
            "source_text": SYNTHETIC_SENTENCE,
            "triples": [],
        }
        report = validator.validate_payload(payload)
        self.assertIn("case_id", report)
        self.assertIsNone(report["case_id"])
        self.assertIn("output_contract", report)
        self.assertIsNone(report["output_contract"])

    def test_non_enum_relation_is_rejected(self):
        report = validator.validate_payload(synthetic_payload("uses"))
        self.assertIn("relation_not_allowed", {item["code"] for item in report["validation_errors"]})

    def test_modified_evidence_is_not_accepted_as_verbatim(self):
        payload = synthetic_payload()
        payload["triples"][0]["evidence"] = "Synthetic widget uses  synthetic model."
        report = validator.validate_payload(payload)
        codes = {item["code"] for item in report["validation_errors"]}
        self.assertIn("span_text_mismatch", codes)
        self.assertIn("evidence_not_verbatim_in_source", codes)

    def test_entity_must_have_an_exact_valid_source_span(self):
        payload = synthetic_payload()
        payload["triples"][0]["head_span"]["start"] += 1
        report = validator.validate_payload(payload)
        self.assertIn("span_text_mismatch", {item["code"] for item in report["validation_errors"]})

    def test_entity_spans_must_be_inside_that_evidence_span(self):
        source = "Synthetic widget uses synthetic model. Another synthetic model exists."
        payload = synthetic_payload()
        payload["source_text"] = source
        triple = payload["triples"][0]
        triple["evidence"] = SYNTHETIC_SENTENCE
        triple["evidence_span"] = {"start": 0, "end": len(SYNTHETIC_SENTENCE)}
        # The synthetic tail text remains exact source text, but its selected span is outside the evidence sentence.
        later_tail = "synthetic model"
        later_start = source.rindex(later_tail)
        triple["tail_span"] = {"start": later_start, "end": later_start + len(later_tail)}
        report = validator.validate_payload(payload)
        self.assertIn("entity_span_outside_evidence", {item["code"] for item in report["validation_errors"]})

    def test_python_unicode_code_point_offsets_are_checked_exactly(self):
        source = "仿真设备使用仿真模型。"
        head, tail = "仿真设备", "仿真模型"
        payload = {
            "source_text": source,
            "triples": [{
                "head": head,
                "relation": "使用",
                "tail": tail,
                "evidence": source,
                "head_span": {"start": 0, "end": len(head)},
                "tail_span": {"start": source.index(tail), "end": source.index(tail) + len(tail)},
                "evidence_span": {"start": 0, "end": len(source)},
            }],
        }
        self.assertEqual(validator.validate_payload(payload)["status"], "valid_local_input")

    def test_bool_is_not_accepted_as_an_integer_offset(self):
        payload = synthetic_payload()
        payload["triples"][0]["head_span"]["start"] = False
        report = validator.validate_payload(payload)
        self.assertIn("span_offsets_must_be_integers", {item["code"] for item in report["validation_errors"]})

    def test_empty_triple_list_is_only_a_mechanically_valid_list(self):
        report = validator.validate_payload({"source_text": SYNTHETIC_SENTENCE, "triples": []})
        self.assertEqual(report["status"], "valid_local_input")
        self.assertEqual(report["triple_count"], 0)
        self.assertEqual(report["relation_semantics_and_exhaustiveness"], "not_machine_verified; human review required")

    def test_empty_source_and_non_object_input_are_rejected(self):
        empty = validator.validate_payload({"source_text": "", "triples": []})
        self.assertIn("source_text_empty", {item["code"] for item in empty["validation_errors"]})
        non_object = validator.validate_payload(["synthetic", "not", "an", "object"])
        self.assertEqual(non_object["status"], "invalid_local_input")
        self.assertIn("top_level_object_required", {item["code"] for item in non_object["validation_errors"]})


if __name__ == "__main__":
    unittest.main(verbosity=2)
