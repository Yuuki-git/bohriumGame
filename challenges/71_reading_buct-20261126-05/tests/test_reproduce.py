"""Offline source-faithfulness checks over local text fixtures only."""

import importlib.util
import sys
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "src" / "reproduce.py"
SPEC = importlib.util.spec_from_file_location("local_translation_reproduce", SCRIPT)
reproduce = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = reproduce
SPEC.loader.exec_module(reproduce)


class LocalDraftFaithfulnessTests(unittest.TestCase):
    def test_fixed_draft_covers_every_required_fact(self):
        result = reproduce.build_result()
        self.assertEqual(result["status"], "local_draft_only")
        self.assertEqual(result["local_check"]["status"], "passed")
        self.assertTrue(all(value == "pass" for value in result["local_check"]["checks"].values()))
        self.assertFalse(result["official_runtime_case_claimed"])
        self.assertFalse(result["official_judgment_claimed"])
        self.assertIsNone(result["score"])
        self.assertFalse(result["native_trace_generated"])

    def test_aliases_and_spacing_do_not_require_one_exact_chinese_string(self):
        alternative = (
            "样品经冷冻干燥 48小时后，再溶解于浓度为 0.1 M 的 PBS（pH=7.4）中。"
            "光谱在298 K下使用Bruker Avance III 600 MHz 波谱仪进行采集；"
            "每份样品扫描64遍。"
        )
        audit = reproduce.audit_translation(alternative)
        self.assertEqual(audit["status"], "passed", audit["checks"])

    def test_missing_or_changed_quantities_and_procedures_fail(self):
        draft = reproduce.LOCAL_DRAFT_ZH
        mutations = {
            "duration": draft.replace("48 h", "24 h", 1),
            "concentration": draft.replace("0.1 M", "0.2 M", 1),
            "pH": draft.replace("pH 7.4", "pH 7.3", 1),
            "temperature": draft.replace("298 K", "300 K", 1),
            "frequency": draft.replace("600 MHz", "400 MHz", 1),
            "scans": draft.replace("64 次扫描", "63 次扫描", 1),
            "lyophilization": draft.replace("冻干", "处理", 1),
            "redissolution": draft.replace("重新溶解", "重新处理", 1),
            "PBS": draft.replace("PBS", "缓冲液", 1),
        }
        for label, mutated in mutations.items():
            with self.subTest(label=label):
                self.assertEqual(reproduce.audit_translation(mutated)["status"], "failed")

    def test_order_requires_a_then_relation_not_simultaneity(self):
        simultaneous = reproduce.LOCAL_DRAFT_ZH.replace("随后被重新溶解", "同时被重新溶解", 1)
        audit = reproduce.audit_translation(simultaneous)
        self.assertEqual(audit["checks"]["redissolved_after_lyophilization"], "fail")

    def test_passive_voice_and_unspecified_human_agency_are_checked(self):
        active = reproduce.LOCAL_DRAFT_ZH.replace("样品被冻干", "研究人员将样品冻干", 1)
        audit = reproduce.audit_translation(active)
        self.assertEqual(audit["checks"]["passive_voice_semantics_and_unspecified_human_agency_preserved"], "fail")
        self.assertIn("研究人员", audit["selected_human_agent_markers_found"])

    def test_selected_added_procedure_is_flagged(self):
        augmented = reproduce.LOCAL_DRAFT_ZH.replace("中。", "中，并离心 10 min。", 1)
        audit = reproduce.audit_translation(augmented)
        self.assertEqual(audit["checks"]["no_selected_unsupported_procedure_added"], "fail")
        self.assertIn("离心", audit["selected_extra_procedure_markers_found"])

    def test_passive_markers_are_not_required_to_match_only_one_phrase(self):
        paraphrase = (
            "样品经冷冻干燥 48 小时后，再被复溶于 0.1 M PBS（pH 7.4）中。"
            "光谱在 298 K 下由 Bruker Avance III 600 MHz 光谱仪采集；"
            "每个样品扫描 64 遍。"
        )
        audit = reproduce.audit_translation(paraphrase)
        self.assertEqual(audit["checks"]["passive_voice_semantics_and_unspecified_human_agency_preserved"], "pass")
        self.assertEqual(audit["status"], "passed", audit["checks"])

    def test_check_method_and_limitations_are_disclosed(self):
        audit = reproduce.audit_translation(reproduce.LOCAL_DRAFT_ZH)
        self.assertIn("clause locality", audit["method"])
        self.assertTrue(any("finite" in item for item in audit["limitations"]))


if __name__ == "__main__":
    unittest.main(verbosity=2)
