#!/usr/bin/env python3
"""Synthetic unit tests for Ch38 Topic & Novelty Assessment toolkit."""
from __future__ import annotations

import json
import pathlib
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import intake_topic_packet as itp  # noqa: E402
import audit_topic_assessment as ata  # noqa: E402


class TopicToolkitTests(unittest.TestCase):
    def _make_case(self, tmp: pathlib.Path) -> pathlib.Path:
        inp = tmp / "input"
        inp.mkdir()
        (inp / "case.json").write_text(json.dumps({
            "case_id": "synth-topic-001",
            "output_contract": {
                "case_id": "synth-topic-001",
                "parse_status": "ok|partial|failed",
                "case_status": "completed|partial|blocked|failed",
                "closest_works": [],
                "novelty_claims": [],
                "feasibility_dependencies": [],
                "summary": "Brief assessment summary",
            },
        }, indent=2), encoding="utf-8")
        (inp / "task.md").write_text("Evaluate research novelty and feasibility bounded by supplied packet.", encoding="utf-8")
        (inp / "proposal.md").write_text(
            "We propose method M to potentially improve metric Y on population P under low-temperature conditions.\n"
            "Dataset access permission may be available from partner lab; GPU cluster compute required.\n",
            encoding="utf-8",
        )
        (inp / "prior_abstract.md").write_text(
            "Title: Study of method M on population Q.\nAbstract: Method M was evaluated on group Q and reported Y.\n",
            encoding="utf-8",
        )
        return inp

    def test_intake_classifies_roles_evidence_depth_and_qualifiers(self):
        with tempfile.TemporaryDirectory() as td:
            inp = self._make_case(pathlib.Path(td))
            intake = itp.inspect_topic_packet(inp)
            self.assertEqual(intake["parse_status"], "ok")
            self.assertEqual(intake["contract"]["case_id"], "synth-topic-001")
            by_rel = {r["rel_path"]: r for r in intake["inventory"]}
            self.assertEqual(by_rel["proposal.md"]["role"], "proposal")
            self.assertEqual(by_rel["prior_abstract.md"]["evidence_depth"], "abstract_or_metadata_only")
            prop_cues = intake["cues_by_file"]["proposal.md"]
            self.assertTrue(any("potentially" in [q.lower() for q in c["qualifiers"]] for c in prop_cues["claim_cues"]))
            self.assertTrue(len(prop_cues["feasibility_cues"]) >= 1)
            early = itp.build_early_partial_result(intake)
            self.assertEqual(early["case_status"], "partial")

    def test_auditor_accepts_bounded_assessment_with_negated_disclaimer(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = pathlib.Path(td)
            inp = self._make_case(tmp)
            intake = itp.inspect_topic_packet(inp)
            clean = {
                "case_id": "synth-topic-001",
                "parse_status": "ok",
                "case_status": "completed",
                "closest_works": [
                    {
                        "work_id": "W1",
                        "source_file": "prior_abstract.md",
                        "locator": "prior_abstract.md line 2",
                        "comparability": "partially comparable",
                        "note": "Abstract only; full-text methods unverified.",
                    }
                ],
                "novelty_claims": [
                    {
                        "claim": "Applying method M to population P",
                        "contribution_type": "application transfer",
                        "disposition": "potentially distinct on population P within supplied finite packet; does not prove globally first status",
                    }
                ],
                "feasibility_dependencies": [
                    {
                        "premise": "Partner dataset access permission",
                        "status": "user assertion",
                        "locator": "proposal.md line 2",
                        "verification_step": "Obtain written data-use agreement from partner lab before project kickoff.",
                    }
                ],
                "summary": "Bounded assessment within supplied finite packet; key uncertainty is abstract-only prior work and unverified dataset rights.",
            }
            rep = ata.audit_topic_result(intake, clean, output_dir=tmp)
            self.assertTrue(rep["passed"], msg=json.dumps(rep, indent=2))

    def test_auditor_blocks_global_overclaim_phantom_source_and_unverified_feasibility(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = pathlib.Path(td)
            inp = self._make_case(tmp)
            intake = itp.inspect_topic_packet(inp)
            bad = {
                "case_id": "synth-topic-001",
                "parse_status": "ok",
                "case_status": "completed",
                "closest_works": [
                    {"work_id": "W99", "source_file": "nonexistent.pdf", "locator": "nonexistent.pdf page 5"}
                ],
                "novelty_claims": [
                    {"claim": "Method M", "contribution_type": "method", "disposition": "This is globally first and proves no prior work exists."}
                ],
                "feasibility_dependencies": [
                    {"premise": "GPU access", "status": "confirmed", "locator": ""},
                    {"premise": "Ethics IRB", "status": "assumption", "verification_step": ""},
                ],
                "summary": "TBD",
            }
            rep = ata.audit_topic_result(intake, bad, output_dir=tmp)
            self.assertFalse(rep["passed"])
            joined = json.dumps(rep["errors"])
            self.assertIn("placeholder leaks", joined)
            self.assertIn("overclaim", joined)
            self.assertIn("nonexistent.pdf", joined)
            self.assertIn("without a source locator", joined)
            self.assertIn("missing concrete verification_step", joined)


if __name__ == "__main__":
    unittest.main(verbosity=2)
