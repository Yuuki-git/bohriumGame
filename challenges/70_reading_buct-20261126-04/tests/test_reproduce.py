"""Offline source-faithfulness tests; no benchmark service or external source."""
from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "src" / "reproduce.py"
SPEC = importlib.util.spec_from_file_location("local_translation_reproduce", SCRIPT)
reproduce = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = reproduce
assert SPEC.loader is not None
SPEC.loader.exec_module(reproduce)


class LocalTranslationTests(unittest.TestCase):
    def test_result_is_deterministic(self):
        self.assertEqual(reproduce.build_result(), reproduce.build_result())

    def test_source_sentence_is_copied_verbatim_with_local_provenance(self):
        result = reproduce.build_result()
        self.assertEqual(result["source"]["text"], reproduce.SOURCE_TEXT)
        self.assertEqual(
            result["source"]["provenance"],
            [
                "_guides/buct-20261126-04/guide.md",
                "_guides/buct-20261126-04/meta.json",
            ],
        )
        self.assertEqual(
            result["source"]["status"],
            "copied_verbatim_from_public_challenge_guide_and_metadata",
        )

    def test_all_numeric_strings_are_preserved_exactly_once(self):
        translation = reproduce.build_result()["candidate_translation_zh"]
        for token in ("12-week", "240", "5 mg/day", "18.4%", "6.1%", "p<0.001", "9.2%"):
            with self.subTest(token=token):
                self.assertEqual(translation.count(token), 1)

    def test_endpoint_placebo_comparison_and_treatment_arm_ae_scope(self):
        result = reproduce.build_result()
        translation = result["candidate_translation_zh"]
        self.assertIn("主要终点LDL-C降低幅度", translation)
        self.assertIn("治疗组为18.4%", translation)
        self.assertIn("安慰剂组为6.1%（p<0.001）", translation)
        self.assertIn("治疗组中有9.2%发生不良事件", translation)

    def test_missing_placebo_ae_rate_is_flagged_and_not_added(self):
        result = reproduce.build_result()
        note = result["fidelity"]["scope_note"]
        self.assertIn("没有给出安慰剂组不良事件比例", note)
        self.assertIn("未补入安慰剂组不良事件数据", note)
        self.assertNotIn("安慰剂组不良事件比例为", result["candidate_translation_zh"])

    def test_valid_result_passes_validator(self):
        reproduce.validate_result(reproduce.build_result())

    def test_validator_rejects_numeric_drift(self):
        result = reproduce.build_result()
        result["candidate_translation_zh"] = result["candidate_translation_zh"].replace("9.2%", "9.3%")
        with self.assertRaisesRegex(ValueError, "numeric_string_not_preserved_once:9.2%"):
            reproduce.validate_result(result)

    def test_validator_rejects_invented_placebo_ae_rate_note(self):
        result = reproduce.build_result()
        result["fidelity"]["scope_note"] += " 安慰剂组不良事件比例为0%。"
        with self.assertRaisesRegex(ValueError, "placebo_adverse_event_scope_note_mismatch"):
            reproduce.validate_result(result)

    def test_validator_rejects_official_or_score_claims(self):
        result = reproduce.build_result()
        result["official_runtime_case"] = True
        with self.assertRaisesRegex(ValueError, "must_not_claim_official_runtime_case"):
            reproduce.validate_result(result)


if __name__ == "__main__":
    unittest.main(verbosity=2)
