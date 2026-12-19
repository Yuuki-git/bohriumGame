"""Offline synthetic-only tests; fixtures are not benchmark inputs or outputs."""
from __future__ import annotations
import copy
import sys
import unittest
from pathlib import Path

PACKAGE_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PACKAGE_ROOT))
from src.reconcile import ReconcileError, reconcile, safe_relative_input  # noqa: E402

class ReconcileSyntheticTests(unittest.TestCase):
    def setUp(self) -> None:
        self.source = "Synthetic sentence one. Synthetic sentence two."
        self.case = {"case_id": "SYNTHETIC-ONLY-NOT-A-CASE",
                     "output_contract": {"required_files": ["synthetic-result.json"],
                                         "status_values": ["synthetic-only"], "nested": {"keep": True}}}
        self.graph = {
            "nodes": [{"id": "n1", "label": "Synthetic Alpha", "aliases": ["Alpha alias"]},
                      {"id": "n2", "label": "Synthetic Beta", "aliases": []},
                      {"id": "n3", "label": "Synthetic Gamma", "aliases": []}],
            "edges": [{"id": "e1", "source": "n1", "predicate": "synthetic_relation",
                       "target": "n2", "functional_source": True},
                      {"id": "e2", "source": "n2", "predicate": "other_synthetic_relation", "target": "n3"}]}
        self.ledger = {"schema_version": "local-graph-proposals/1.0", "nodes": [], "edges": []}

    @staticmethod
    def evidence(sentence: str, start: int) -> list[dict[str, object]]:
        return [{"sentence": sentence, "start_char": start}]

    def run_report(self):
        return reconcile(self.case, self.graph, self.source, self.ledger)

    def test_exact_identity_alias_candidate_and_addition_are_separate(self) -> None:
        self.ledger["nodes"] = [
            {"proposal_id": "node-exact", "label": "Synthetic Alpha", "observed_node_id": "n1",
             "evidence": self.evidence("Synthetic sentence one.", 0)},
            {"proposal_id": "node-alias", "label": "Alpha alias",
             "evidence": self.evidence("Synthetic sentence two.", 24)},
            {"proposal_id": "node-new", "label": "Synthetic Delta",
             "evidence": self.evidence("Synthetic sentence one.", 0)}]
        results = self.run_report()["reconciliation"]["nodes"]
        self.assertEqual([r["classification"] for r in results], ["exact_identity", "alias_candidate", "addition_candidate"])
        self.assertEqual(results[1]["alias_candidate_node_ids"], ["n1"])
        self.assertEqual(results[0]["evidence"][0]["sentence"], "Synthetic sentence one.")
        self.assertTrue(results[0]["evidence"][0]["verified_exact_source_span"])

    def test_same_node_id_with_different_literal_label_is_conflict(self) -> None:
        self.ledger["nodes"] = [{"proposal_id": "node-id-conflict", "label": "Different Synthetic Name",
                                  "observed_node_id": "n1", "evidence": self.evidence("Synthetic sentence one.", 0)}]
        result = self.run_report()["reconciliation"]["nodes"][0]
        self.assertEqual(result["classification"], "conflict")
        self.assertIn("same_observed_node_id_has_different_literal_label", result["reasons"])
        self.assertEqual(result["observed_node_record"]["label"], "Synthetic Alpha")

    def test_missing_or_inexact_evidence_forces_unresolved(self) -> None:
        self.ledger["nodes"] = [
            {"proposal_id": "node-no-evidence", "label": "Unseen Synthetic", "evidence": []},
            {"proposal_id": "node-wrong-span", "label": "Another Synthetic",
             "evidence": self.evidence("Synthetic sentence one.", 1)}]
        results = self.run_report()["reconciliation"]["nodes"]
        self.assertEqual([r["classification"] for r in results], ["unresolved", "unresolved"])
        self.assertTrue(any("evidence_missing" in reason for reason in results[0]["reasons"]))
        self.assertFalse(results[1]["evidence"][0]["verified_exact_source_span"])

    def test_exact_existing_edge_and_explicit_functional_conflict(self) -> None:
        self.ledger["edges"] = [
            {"proposal_id": "edge-existing", "source": {"observed_node_id": "n1"},
             "predicate": "synthetic_relation", "target": {"observed_node_id": "n2"},
             "evidence": self.evidence("Synthetic sentence one.", 0)},
            {"proposal_id": "edge-conflict", "source": {"observed_node_id": "n1"},
             "predicate": "synthetic_relation", "target": {"observed_node_id": "n3"},
             "evidence": self.evidence("Synthetic sentence two.", 24)}]
        results = self.run_report()["reconciliation"]["edges"]
        self.assertEqual([r["classification"] for r in results], ["already_present", "conflict"])
        self.assertIn("different_target_for_same_source_and_predicate_explicitly_marked_functional", results[1]["reasons"])
        self.assertEqual(results[1]["conflicting_observed_edge_ids"], ["e1"])
        self.assertTrue(results[1]["conflicting_observed_edge_records"][0]["functional_source"])

    def test_nonfunctional_parallel_relation_is_not_called_a_conflict(self) -> None:
        self.ledger["edges"] = [{"proposal_id": "edge-unconstrained", "source": {"observed_node_id": "n2"},
                                  "predicate": "other_synthetic_relation", "target": {"observed_node_id": "n1"},
                                  "evidence": self.evidence("Synthetic sentence one.", 0)}]
        self.assertEqual(self.run_report()["reconciliation"]["edges"][0]["classification"], "addition_candidate")

    def test_alias_endpoint_makes_edge_unresolved_not_auto_merged(self) -> None:
        self.ledger["nodes"] = [{"proposal_id": "node-alias", "label": "Alpha alias",
                                  "evidence": self.evidence("Synthetic sentence one.", 0)}]
        self.ledger["edges"] = [{"proposal_id": "edge-alias-endpoint",
                                  "source": {"proposal_node_id": "node-alias"},
                                  "predicate": "synthetic_relation", "target": {"observed_node_id": "n2"},
                                  "evidence": self.evidence("Synthetic sentence two.", 24)}]
        result = self.run_report()["reconciliation"]["edges"][0]
        self.assertEqual(result["classification"], "unresolved")
        self.assertEqual(result["source_endpoint"]["state"], "unresolved")
        self.assertEqual(result["source_endpoint"]["alias_candidate_node_ids"], ["n1"])

    def test_edge_referencing_proposed_new_node_is_candidate_only(self) -> None:
        self.ledger["nodes"] = [{"proposal_id": "node-new", "label": "Synthetic Delta",
                                  "evidence": self.evidence("Synthetic sentence one.", 0)}]
        self.ledger["edges"] = [{"proposal_id": "edge-new-node", "source": {"observed_node_id": "n1"},
                                  "predicate": "synthetic_relation", "target": {"proposal_node_id": "node-new"},
                                  "evidence": self.evidence("Synthetic sentence two.", 24)}]
        result = self.run_report()["reconciliation"]["edges"][0]
        self.assertEqual(result["classification"], "addition_candidate")
        self.assertEqual(result["target_endpoint"]["state"], "proposed_addition")

    def test_full_case_id_and_output_contract_are_preserved(self) -> None:
        contract = copy.deepcopy(self.case["output_contract"])
        result = self.run_report()
        self.assertEqual(result["case_id"], "SYNTHETIC-ONLY-NOT-A-CASE")
        self.assertEqual(result["output_contract"], contract)
        self.assertFalse(result["observed_graph"]["graph_mutated"])
        self.assertTrue(result["policy"]["no_auto_merge"])

    def test_case_contract_is_required_not_synthesized(self) -> None:
        with self.assertRaisesRegex(ReconcileError, "actual_case_id_and_full_output_contract"):
            reconcile({"case_id": "synthetic"}, self.graph, self.source, self.ledger)

    def test_graph_duplicates_and_dangling_edges_are_rejected(self) -> None:
        duplicate = {"nodes": [{"id": "n", "label": "A"}, {"id": "n", "label": "B"}], "edges": []}
        with self.assertRaisesRegex(ReconcileError, "duplicate_observed_node_id"):
            reconcile(self.case, duplicate, self.source, self.ledger)
        dangling = {"nodes": [{"id": "n", "label": "A"}],
                    "edges": [{"source": "n", "predicate": "p", "target": "missing"}]}
        with self.assertRaisesRegex(ReconcileError, "dangling_node_reference"):
            reconcile(self.case, dangling, self.source, self.ledger)

    def test_unsafe_input_paths_are_rejected(self) -> None:
        for value in ("../case.json", "C:\case.json", "\\server\share\case.json", "folder/file:stream"):
            with self.subTest(value=value), self.assertRaises(ReconcileError):
                safe_relative_input(value)
        self.assertEqual(safe_relative_input("nested/case.json").as_posix(), "nested/case.json")

if __name__ == "__main__":
    unittest.main(verbosity=2)
