"""All citation-like text below is conspicuously synthetic test data."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from reproduce import analyze_payload, normalize_reference_text  # noqa: E402


class ConservativeReferenceHelperTests(unittest.TestCase):
    def test_only_documented_punctuation_and_whitespace_changes(self):
        source = "  SYNTHETIC ONLY — NOT REAL：　alpha，beta．［J］\n gamma  "
        self.assertEqual(
            normalize_reference_text(source),
            "SYNTHETIC ONLY — NOT REAL: alpha,beta.[J] gamma",
        )
        self.assertEqual(normalize_reference_text("SYNTHETIC—ONLY"), "SYNTHETIC—ONLY")

    def test_type_is_unknown_without_explicit_evidence(self):
        report = analyze_payload({"references": ["SYNTHETIC ONLY — NOT REAL: untyped item"]})
        self.assertEqual(
            report["records"][0]["type_assessment"]["status"],
            "unknown_no_recognized_type_evidence",
        )

    def test_type_requires_recognized_marker_or_structured_code(self):
        report = analyze_payload(
            {
                "references": [
                    "SYNTHETIC ONLY — NOT REAL: item [J]",
                    {"text": "SYNTHETIC ONLY — NOT REAL: item", "type_code": "M"},
                    "SYNTHETIC ONLY — NOT REAL: item [J] [M]",
                ]
            }
        )
        self.assertEqual(report["records"][0]["type_assessment"]["category"], "journal_article")
        self.assertEqual(report["records"][1]["type_assessment"]["category"], "monograph")
        self.assertEqual(report["records"][2]["type_assessment"]["status"], "ambiguous_conflicting_codes")

    def test_unknown_empty_explicit_missing_and_conflict_are_distinct(self):
        report = analyze_payload(
            {
                "references": [
                    {
                        "text": "SYNTHETIC ONLY — NOT REAL: field-state test",
                        "fields": {"volume": "", "issue": None, "pages": "p. 1-2", "doi": "10.synthetic/example"},
                        "explicitly_missing_fields": ["doi"],
                    }
                ]
            }
        )
        fields = report["records"][0]["field_status"]
        self.assertEqual(fields["volume"]["status"], "empty")
        self.assertEqual(fields["issue"]["status"], "empty")
        self.assertEqual(fields["pages"]["status"], "present")
        self.assertEqual(fields["doi"]["status"], "conflict_explicitly_missing_and_present")
        self.assertEqual(
            analyze_payload({"references": ["SYNTHETIC ONLY — NOT REAL"]})["records"][0]["field_status"]["doi"]["status"],
            "unknown",
        )
        self.assertEqual(
            analyze_payload(
                {"references": [{"text": "SYNTHETIC ONLY — NOT REAL", "explicitly_missing_fields": ["doi"]}]}
            )["records"][0]["field_status"]["doi"]["status"],
            "explicitly_missing",
        )

    def test_duplicates_are_proposals_not_merges(self):
        report = analyze_payload(
            {
                "references": [
                    "SYNTHETIC ONLY — NOT REAL: Example，record [J]",
                    "SYNTHETIC ONLY — NOT REAL: Example,record [J]",
                    "SYNTHETIC ONLY — NOT REAL: Different synthetic item",
                ]
            }
        )
        self.assertEqual(len(report["duplicate_candidates"]), 1)
        self.assertEqual(report["duplicate_candidates"][0]["positions"], [1, 2])
        self.assertEqual(report["merge_performed"], False)
        self.assertEqual(report["duplicate_candidates"][0]["action"], "review manually; not merged")

    def test_runtime_envelope_is_preserved_and_no_formatted_list_emitted(self):
        contract = {"opaque_runtime_contract": ["preserve", {"exact": True}]}
        report = analyze_payload(
            {"case_id": "opaque-case-value", "output_contract": contract, "references": []}
        )
        self.assertEqual(report["case_id"], "opaque-case-value")
        self.assertEqual(report["output_contract"], contract)
        self.assertIsNone(report["formatted_references"])
        self.assertEqual(report["formatting_status"], "not_emitted_no_verified_runtime_contract_or_formatter")

    def test_empty_reference_list_produces_no_fabricated_records(self):
        report = analyze_payload({"references": []})
        self.assertEqual(report["records"], [])
        self.assertEqual(report["duplicate_candidates"], [])

    def test_output_writer_is_create_only(self):
        import tempfile
        from reproduce import write_new_report
        with tempfile.TemporaryDirectory(prefix="synthetic-reference-output-") as temp:
            output = Path(temp) / "analysis.json"
            write_new_report(output, '{"synthetic":true}\n')
            self.assertEqual(output.read_text(encoding="utf-8"), '{"synthetic":true}\n')
            with self.assertRaises(FileExistsError):
                write_new_report(output, '{"synthetic":false}\n')
            self.assertEqual(output.read_text(encoding="utf-8"), '{"synthetic":true}\n')


if __name__ == "__main__":
    unittest.main()
