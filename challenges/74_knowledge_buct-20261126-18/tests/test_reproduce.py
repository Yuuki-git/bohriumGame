"""Offline tests over explicitly synthetic graph data; no case graph or gold answers."""
from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "src" / "reproduce.py"
SPEC = importlib.util.spec_from_file_location("local_synthetic_graph_helper", SCRIPT)
assert SPEC is not None and SPEC.loader is not None
helper = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = helper
SPEC.loader.exec_module(helper)


# This intentionally tiny fixture is synthetic test data, not benchmark content.
SYNTHETIC_GRAPH = {
    "nodes": [
        {"id": "synthetic-A", "label": "Synthetic alpha"},
        {"id": "synthetic-B", "label": "Synthetic beta"},
        {"id": "synthetic-C", "label": "Synthetic gamma"},
        {"id": "synthetic-D", "label": "Synthetic delta"},
        {"id": "synthetic-E", "label": "Synthetic epsilon"},
    ],
    "edges": [
        {"id": "synthetic-eAB", "source": "synthetic-A", "target": "synthetic-B", "relation": "links"},
        {"id": "synthetic-eBC", "source": "synthetic-B", "target": "synthetic-C", "relation": "contains"},
        {"id": "synthetic-eAC", "source": "synthetic-A", "target": "synthetic-C", "relation": "jumps_to"},
        {"id": "synthetic-eCD", "source": "synthetic-C", "target": "synthetic-D", "relation": "supports"},
        {"id": "synthetic-eBD", "source": "synthetic-B", "target": "synthetic-D", "relation": "routes_to"},
        {"id": "synthetic-eDA", "source": "synthetic-D", "target": "synthetic-A", "relation": "returns_to"},
    ],
}


class SyntheticGraphHelperTests(unittest.TestCase):
    def test_validates_and_enumerates_only_bounded_directed_simple_paths(self):
        report = helper.analyze_payload(SYNTHETIC_GRAPH, max_hops=2, max_paths=100)
        self.assertEqual(report["status"], "local_analysis_ready")
        self.assertEqual(report["node_count"], 5)
        self.assertEqual(report["edge_count"], 6)
        self.assertFalse(report["path_enumeration_truncated"])
        self.assertTrue(report["enumerated_paths"])
        for path in report["enumerated_paths"]:
            self.assertGreaterEqual(len(path["edges"]), 1)
            self.assertLessEqual(len(path["edges"]), 2)
            self.assertEqual(len(path["node_ids"]), len(path["edges"]) + 1)
            self.assertEqual(len(set(path["node_ids"])), len(path["node_ids"]))
            for index, edge in enumerate(path["edges"]):
                self.assertEqual(edge["source"], path["node_ids"][index])
                self.assertEqual(edge["target"], path["node_ids"][index + 1])

    def test_every_question_candidate_has_a_matching_support_path_and_answer(self):
        report = helper.analyze_payload(SYNTHETIC_GRAPH, max_hops=3, max_paths=100)
        self.assertEqual(len(report["candidate_questions"]), len(report["enumerated_paths"]))
        for candidate, path in zip(report["candidate_questions"], report["enumerated_paths"]):
            support = candidate["support_path"]
            self.assertEqual(support["node_ids"], path["node_ids"])
            self.assertEqual(support["edges"], path["edges"])
            self.assertEqual(candidate["answer_candidate"]["node_id"], path["node_ids"][-1])
            self.assertIn(path["node_ids"][0], candidate["question_candidate"])
            for edge in path["edges"]:
                self.assertIn(edge["id"], candidate["question_candidate"])
            self.assertEqual(
                candidate["review_status"],
                "machine_path_supported_candidate_requires_human_wording_review",
            )

    def test_path_cap_is_reported_and_never_claimed_complete(self):
        report = helper.analyze_payload(SYNTHETIC_GRAPH, max_hops=3, max_paths=2)
        self.assertEqual(len(report["enumerated_paths"]), 2)
        self.assertEqual(len(report["candidate_questions"]), 2)
        self.assertTrue(report["path_enumeration_truncated"])

    def test_one_edge_bound_yields_only_actual_edges(self):
        report = helper.analyze_payload(SYNTHETIC_GRAPH, max_hops=1, max_paths=100)
        self.assertEqual(len(report["enumerated_paths"]), len(SYNTHETIC_GRAPH["edges"]))
        self.assertEqual({tuple(path["node_ids"]) for path in report["enumerated_paths"]}, {
            (edge["source"], edge["target"]) for edge in SYNTHETIC_GRAPH["edges"]
        })

    def test_duplicate_node_ids_are_rejected(self):
        payload = {"nodes": [{"id": "same"}, {"id": "same"}], "edges": []}
        report = helper.analyze_payload(payload)
        self.assertEqual(report["status"], "invalid_local_input")
        self.assertIn("duplicate_node_id", {error["code"] for error in report["validation_errors"]})

    def test_duplicate_edge_ids_are_rejected(self):
        payload = {
            "nodes": [{"id": "left"}, {"id": "right"}],
            "edges": [
                {"id": "same-edge", "source": "left", "target": "right", "relation": "links"},
                {"id": "same-edge", "source": "right", "target": "left", "relation": "links"},
            ],
        }
        report = helper.analyze_payload(payload)
        self.assertIn("duplicate_edge_id", {error["code"] for error in report["validation_errors"]})

    def test_dangling_edge_endpoint_is_rejected(self):
        payload = {
            "nodes": [{"id": "present"}],
            "edges": [{"id": "edge", "source": "present", "target": "missing", "relation": "links"}],
        }
        report = helper.analyze_payload(payload)
        self.assertIn("edge_reference_unknown_node", {error["code"] for error in report["validation_errors"]})

    def test_missing_or_blank_ids_and_relations_are_rejected(self):
        payload = {
            "nodes": [{"id": "  "}, {"id": "ok"}],
            "edges": [{"id": "", "source": "ok", "target": "ok", "relation": " "}],
        }
        report = helper.analyze_payload(payload)
        codes = {error["code"] for error in report["validation_errors"]}
        self.assertIn("node_id_required", codes)
        self.assertIn("edge_id_required", codes)
        self.assertIn("edge_relation_required", codes)

    def test_local_case_context_fields_are_preserved_opaque(self):
        payload = {
            **SYNTHETIC_GRAPH,
            "case_id": "synthetic-case-context-only",
            "output_contract": {"opaque": ["synthetic", 9], "nested": {"keep": True}},
        }
        report = helper.analyze_payload(payload)
        self.assertEqual(report["case_id"], payload["case_id"])
        self.assertEqual(report["output_contract"], payload["output_contract"])

    def test_present_null_case_context_fields_remain_present(self):
        payload = {**SYNTHETIC_GRAPH, "case_id": None, "output_contract": None}
        report = helper.analyze_payload(payload)
        self.assertIn("case_id", report)
        self.assertIsNone(report["case_id"])
        self.assertIn("output_contract", report)
        self.assertIsNone(report["output_contract"])

    def test_absent_path_without_closed_world_condition_is_unknown(self):
        result = helper.assess_pair(SYNTHETIC_GRAPH, "synthetic-A", "synthetic-E", max_hops=4)
        self.assertEqual(result["status"], "unknown_no_path_observed_closed_world_condition_missing")
        self.assertFalse(result["explicit_closed_world_condition_present"])
        self.assertIn("not evidence of unanswerability", result["conclusion_limit"])

    def test_found_path_is_positive_evidence_without_completeness_assertion(self):
        result = helper.assess_pair(SYNTHETIC_GRAPH, "synthetic-A", "synthetic-D", max_hops=2)
        self.assertEqual(result["status"], "path_found")
        self.assertEqual(result["support_path"]["node_ids"][0], "synthetic-A")
        self.assertEqual(result["support_path"]["node_ids"][-1], "synthetic-D")
        self.assertFalse(result["explicit_closed_world_condition_present"])

    def test_closed_world_negative_is_limited_to_complete_scope_and_sufficient_bound(self):
        payload = {
            **SYNTHETIC_GRAPH,
            "closed_world_completeness": {
                "complete": True,
                "scope": "synthetic fixture: all nodes and directed edges relevant to these test queries are present",
            },
        }
        result = helper.assess_pair(payload, "synthetic-A", "synthetic-E", max_hops=4)
        self.assertEqual(result["status"], "no_path_under_caller_asserted_closed_world_scope")
        self.assertTrue(result["explicit_closed_world_condition_present"])
        self.assertIn("synthetic fixture", result["caller_declared_scope"])
        self.assertIn("not arbitrary semantic questions", result["conclusion_limit"])

    def test_even_declared_complete_graph_needs_a_bound_covering_all_simple_paths(self):
        payload = {
            **SYNTHETIC_GRAPH,
            "closed_world_completeness": {"complete": True, "scope": "synthetic complete graph"},
        }
        result = helper.assess_pair(payload, "synthetic-A", "synthetic-E", max_hops=1)
        self.assertEqual(result["status"], "unknown_bound_may_exclude_longer_path")

    def test_incomplete_or_malformed_completeness_does_not_authorize_negative_claims(self):
        payload = {**SYNTHETIC_GRAPH, "closed_world_completeness": {"complete": False, "scope": "partial synthetic graph"}}
        self.assertEqual(
            helper.assess_pair(payload, "synthetic-A", "synthetic-E", 4)["status"],
            "unknown_no_path_observed_closed_world_condition_missing",
        )
        malformed = {**SYNTHETIC_GRAPH, "closed_world_completeness": {"complete": 1, "scope": "not boolean"}}
        report = helper.analyze_payload(malformed)
        self.assertEqual(report["status"], "invalid_local_input")
        self.assertIn("closed_world_complete_must_be_boolean", {error["code"] for error in report["validation_errors"]})
        missing_scope = {**SYNTHETIC_GRAPH, "closed_world_completeness": {"complete": True}}
        missing_scope_report = helper.analyze_payload(missing_scope)
        self.assertIn(
            "closed_world_scope_required_for_complete_assertion",
            {error["code"] for error in missing_scope_report["validation_errors"]},
        )

    def test_unknown_pair_endpoints_are_rejected(self):
        result = helper.assess_pair(SYNTHETIC_GRAPH, "not-a-node", "synthetic-A")
        self.assertEqual(result["status"], "invalid_query")
        self.assertIn("query_source_unknown_node", {error["code"] for error in result["validation_errors"]})

    def test_blank_runtime_template_is_not_mistaken_for_case_graph(self):
        report = helper.analyze_payload({"case_id": None, "output_contract": None, "nodes": None, "edges": None})
        self.assertEqual(report["status"], "invalid_local_input")
        self.assertEqual(report["candidate_questions"], [])
        self.assertIn("nodes_list_required", {error["code"] for error in report["validation_errors"]})

    def test_invalid_bounds_are_rejected(self):
        self.assertIn(
            "max_hops_invalid",
            {error["code"] for error in helper.analyze_payload(SYNTHETIC_GRAPH, max_hops=True)["validation_errors"]},
        )
        self.assertIn(
            "max_paths_invalid",
            {error["code"] for error in helper.analyze_payload(SYNTHETIC_GRAPH, max_paths=0)["validation_errors"]},
        )
        self.assertIn(
            "max_hops_invalid",
            {error["code"] for error in helper.analyze_payload(SYNTHETIC_GRAPH, max_hops=helper.HARD_MAX_HOPS + 1)["validation_errors"]},
        )
        self.assertIn(
            "max_paths_invalid",
            {error["code"] for error in helper.analyze_payload(SYNTHETIC_GRAPH, max_paths=helper.HARD_MAX_PATHS + 1)["validation_errors"]},
        )
        pair = helper.assess_pair(SYNTHETIC_GRAPH, "synthetic-A", "synthetic-D", max_hops=helper.HARD_MAX_HOPS + 1)
        self.assertEqual(pair["status"], "invalid_local_input")
        self.assertIn("max_hops_invalid", {error["code"] for error in pair["validation_errors"]})

    def test_output_creation_is_new_only(self):
        import tempfile
        with tempfile.TemporaryDirectory(prefix="synthetic-output-") as temp:
            output = Path(temp) / "report.json"
            helper._write_new_output(output, '{"status":"synthetic"}\n')
            self.assertEqual(output.read_text(encoding="utf-8"), '{"status":"synthetic"}\n')
            with self.assertRaises(FileExistsError):
                helper._write_new_output(output, '{"status":"overwrite"}\n')
            self.assertEqual(output.read_text(encoding="utf-8"), '{"status":"synthetic"}\n')


if __name__ == "__main__":
    unittest.main(verbosity=2)
