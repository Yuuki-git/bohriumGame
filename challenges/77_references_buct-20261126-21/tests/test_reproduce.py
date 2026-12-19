"""Synthetic-only validator tests. No scientific topic or real paper is used."""
import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT=Path(__file__).resolve().parents[1]/"src"/"reproduce.py"
SPEC=importlib.util.spec_from_file_location("local_search_evidence",SCRIPT)
module=importlib.util.module_from_spec(SPEC);sys.modules[SPEC.name]=module;SPEC.loader.exec_module(module)


def synthetic_payload():
    return {
      "case_id":"SYNTHETIC-ONLY",
      "output_contract":{"opaque":["preserve",1]},
      "topic":"SYNTHETIC TOPIC ONLY",
      "research_question":"SYNTHETIC question about imaginary widgets",
      "scope":"SYNTHETIC scope only",
      "date_range":"SYNTHETIC 2000-2001",
      "selection_criteria":"SYNTHETIC criterion",
      "inventory_status":"complete",
      "searches":[{"database":"SYNTHETIC DB","interface":"SYNTHETIC local mock","query":"SYNTHETIC AND QUERY","date_range":"SYNTHETIC 2000-2001","fields":"title/abstract","status":"executed","executed_at":"SYNTHETIC TIMESTAMP","response_record_ids":["SYNTHETIC-R1"],"execution_evidence":"SYNTHETIC fixture only"}],
      "records":[{"record_id":"SYNTHETIC-R1","bibliographic_text":"SYNTHETIC CITATION ONLY","source_locator":"synthetic/record-1.md","decision":"include","reason":"SYNTHETIC reason only","evidence":[{"quote":"SYNTHETIC quote","locator":"synthetic/record-1.md#p1"}]}]
    }

class SearchEvidenceTests(unittest.TestCase):
    def test_opaque_runtime_context_preserved(self):
        p=synthetic_payload();r=module.validate_payload(p)
        self.assertEqual(r["case_id"],p["case_id"]);self.assertEqual(r["output_contract"],p["output_contract"])
    def test_synthetic_complete_plan_passes_local_structure_only(self):
        report=module.validate_payload(synthetic_payload())
        self.assertEqual(report["status"],"valid_local_structure",report["validation_errors"])
        self.assertFalse(report["case_findings_claimed"])
        self.assertEqual(report["executed_search_count"],1)

    def test_executed_query_requires_actual_provenance_fields(self):
        p=synthetic_payload();del p["searches"][0]["executed_at"]
        codes={x["code"] for x in module.validate_payload(p)["validation_errors"]}
        self.assertIn("executed_query_timestamp_missing",codes)
    def test_planned_query_is_not_execution(self):
        p=synthetic_payload();p["searches"][0]["status"]="planned"
        r=module.validate_payload(p)
        self.assertEqual(r["executed_search_count"],0)
    def test_unsupported_marker_without_ids_downgrades_by_validator_error(self):
        p=synthetic_payload();p["records"][0]["evidence"]=[]
        self.assertIn("screening_evidence_missing",{x["code"] for x in module.validate_payload(p)["validation_errors"]})
    def test_missing_reason_and_locator_are_flagged(self):
        p=synthetic_payload();p["records"][0]["reason"]="";p["records"][0]["source_locator"]="C:/absolute"
        codes={x["code"] for x in module.validate_payload(p)["validation_errors"]}
        self.assertIn("screening_reason_missing",codes);self.assertIn("source_locator_invalid",codes)
    def test_incomplete_inventory_does_not_claim_five_selected_papers(self):
        p=synthetic_payload();p["inventory_status"]="partial";r=module.validate_payload(p)
        self.assertEqual(r["five_paper_target_from_task_description_only"],5)
        self.assertTrue(r["target_count_is_not_case_evidence"])
    def test_writer_is_create_only(self):
        with tempfile.TemporaryDirectory(prefix="synthetic-search-") as d:
            p=Path(d)/"report.json";module.write_new(p,"{}\n")
            with self.assertRaises(FileExistsError):module.write_new(p,"{\"x\":1}\n")
            self.assertEqual(p.read_text(encoding="utf-8"),"{}\n")

if __name__=="__main__":unittest.main(verbosity=2)
