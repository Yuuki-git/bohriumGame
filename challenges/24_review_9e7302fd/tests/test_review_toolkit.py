#!/usr/bin/env python3
"""Synthetic unit tests for Research Methods & Statistics Review toolkit scripts."""
from __future__ import annotations

import json
import pathlib
import sys
import tempfile
import unittest
import zipfile

sys.dont_write_bytecode = True

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import extract_review_packet as erp  # noqa: E402
import audit_review_result as arr  # noqa: E402


def _make_minimal_docx(path: pathlib.Path, paragraphs: list[str]) -> None:
    ns = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    body = "".join(f"<w:p><w:r><w:t>{p}</w:t></w:r></w:p>" for p in paragraphs)
    xml = f'<?xml version="1.0" encoding="UTF-8"?><w:document xmlns:w="{ns}"><w:body>{body}</w:body></w:document>'
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("word/document.xml", xml)


class ReviewToolkitTests(unittest.TestCase):
    def _build_synthetic_case(self, tmp: pathlib.Path) -> pathlib.Path:
        inp = tmp / "input"
        inp.mkdir()
        (inp / "case.json").write_text(json.dumps({
            "case_id": "synth-review-001",
            "output_contract": {
                "case_id": "synth-review-001",
                "parse_status": "ok|partial|failed",
                "case_status": "completed|partial|blocked|failed",
                "findings": [],
                "facet_coverage": {},
                "summary": "Brief summary of audit",
            },
        }, indent=2), encoding="utf-8")
        (inp / "task.md").write_text(
            "Audit study design, variable definitions, statistical methods, sample size/power, and results reporting.",
            encoding="utf-8",
        )
        (inp / "manuscript.md").write_text(
            "# Abstract\nWe enrolled N = 120 patients across two clinics. Outcome differed (p = 0.03, 95% CI [1.1, 4.2]).\n"
            "# Methods\nGroups were compared using Student's t-test and logistic regression. Sample size was N = 115.\n"
            "# Results\nEvents occurred in 24/115 (20.9%) vs 10/110 (9.1%), t(113) = 2.18, p = 0.031.\n",
            encoding="utf-8",
        )
        _make_minimal_docx(inp / "supplement.docx", ["Table S1: Subgroup analysis N = 110, p = 0.048."])
        return inp

    def test_intake_indexes_printed_cues_without_reanalysis(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = pathlib.Path(td)
            inp = self._build_synthetic_case(tmp)
            intake = erp.inspect_input_dir(inp)
            self.assertEqual(intake["parse_status"], "ok")
            self.assertEqual(intake["contract"]["case_id"], "synth-review-001")
            self.assertTrue(intake["reconciliation_candidates"]["no_reanalysis_performed"])
            self.assertGreaterEqual(intake["reconciliation_candidates"]["distinct_N_count"], 2)
            self.assertIn("manuscript.md", intake["printed_cues_by_file"])
            self.assertIn("supplement.docx", intake["printed_cues_by_file"])
            # Early partial checkpoint should never claim completed
            early = erp.build_early_partial_result(intake)
            self.assertEqual(early["case_id"], "synth-review-001")
            self.assertEqual(early["parse_status"], "ok")
            self.assertEqual(early["case_status"], "partial")

    def test_auditor_accepts_grounded_clean_result(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = pathlib.Path(td)
            inp = self._build_synthetic_case(tmp)
            intake = erp.inspect_input_dir(inp)
            clean_result = {
                "case_id": "synth-review-001",
                "parse_status": "ok",
                "case_status": "completed",
                "facet_coverage": {
                    "study_design": "reviewed_no_finding",
                    "variable_definitions": "insufficient_evidence",
                    "statistical_methods": "finding",
                    "sample_size_power": "insufficient_evidence",
                    "results_reporting": "finding",
                },
                "findings": [
                    {
                        "id": "F1",
                        "source_file": "manuscript.md",
                        "location": "manuscript.md Abstract vs Methods",
                        "evidence": "Abstract prints 'N = 120 patients' whereas Methods prints 'Sample size was N = 115'.",
                        "finding_kind": "error",
                        "category": "results_reporting",
                        "severity": "medium",
                        "rationale": "Printed total sample size differs between Abstract and Methods, limiting denominator traceability.",
                        "action": "Reconcile the enrolled vs analyzed participant flow and state exact exclusions.",
                    },
                    {
                        "id": "F2",
                        "source_file": "manuscript.md",
                        "location": "manuscript.md Methods",
                        "evidence": "Checked Methods and supplement.docx; no power calculation parameters were reported.",
                        "finding_kind": "unreported_or_insufficient_evidence",
                        "category": "sample_size_power",
                        "severity": "low",
                        "rationale": "Power rationale is not reported in the supplied material; this does not imply none was done.",
                        "action": "Report prespecified sample-size justification or clarify that sample size was convenience-based.",
                    },
                ],
                "summary": "Two traceable findings identified across manuscript.md and supplement.docx covering all five core facets.",
            }
            rep = arr.audit_result(intake, clean_result, output_dir=tmp)
            self.assertTrue(rep["passed"], msg=json.dumps(rep, indent=2))
            self.assertEqual(rep["error_count"], 0)

    def test_auditor_catches_reanalysis_editorial_fallacy_and_placeholders(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = pathlib.Path(td)
            inp = self._build_synthetic_case(tmp)
            intake = erp.inspect_input_dir(inp)
            bad_result = {
                "case_id": "wrong-id",
                "parse_status": "ok",
                "case_status": "completed",
                "facet_coverage": {"study_design": "TBD"},
                "findings": [
                    {
                        "id": "B1",
                        "source_file": "ghost.pdf",
                        "location": "ghost.pdf page 99",
                        "evidence": "Not reported.",
                        "finding_kind": "unreported_or_insufficient_evidence",
                        "category": "sample_size_power",
                        "severity": "high",
                        "rationale": "This proves that the authors did not perform a power check, and we recalculated p-value = 0.08.",
                        "action": "Recommend rejection of this manuscript.",
                    },
                    {
                        "id": "B2",
                        "source_file": "manuscript.md",
                        "location": "manuscript.md Methods",
                        "evidence": "Student's t-test used.",
                        "finding_kind": "recommendation",
                        "category": "statistical_methods",
                        "severity": "high",
                        "rationale": "Optional sensitivity check could help.",
                        "action": "Consider adding a sensitivity analysis.",
                    },
                ],
                "summary": "Brief summary of audit",
            }
            rep = arr.audit_result(intake, bad_result, output_dir=tmp)
            self.assertFalse(rep["passed"])
            joined = json.dumps(rep["errors"])
            self.assertIn("case_id mismatch", joined)
            self.assertIn("placeholder leaks", joined)
            self.assertIn("ghost.pdf", joined)
            self.assertIn("pure recommendation cannot be assigned 'high'", joined)
            self.assertIn("reanalysis", joined)
            self.assertIn("editorial accept/reject", joined)
            self.assertIn("was not performed", joined)

    def test_auditor_detects_input_tampering(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = pathlib.Path(td)
            inp = self._build_synthetic_case(tmp)
            intake = erp.inspect_input_dir(inp)
            (inp / "manuscript.md").write_text("tampered", encoding="utf-8")
            rep = arr.audit_result(intake, {
                "case_id": "synth-review-001", "parse_status": "ok", "case_status": "partial",
                "findings": [], "facet_coverage": {"study_design": "reviewed"}, "summary": "Partial check.",
            })
            self.assertFalse(rep["passed"])
            self.assertEqual(rep["checks"]["source_immutability"]["status"], "fail")


if __name__ == "__main__":
    unittest.main(verbosity=2)
