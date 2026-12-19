import copy
import json
import subprocess
import sys
import unittest
from pathlib import Path

PACKAGE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PACKAGE))

from validate_methods import REQUIRED_FIELDS, SCHEMA_VERSION, validate  # noqa: E402


class ValidateMethodsTests(unittest.TestCase):
    def blank_document(self):
        return {
            "schema_version": SCHEMA_VERSION,
            "challenge_id": "buct-20261126-07",
            "case_id": None,
            "output_contract": None,
            "sources": [],
            "claims": [],
        }

    def add_claim(self, document, claim_id, section, field, statement, source_id, text, quote, kind, relation="direct"):
        if not any(source["source_id"] == source_id for source in document["sources"]):
            document["sources"].append({"source_id": source_id, "source_kind": kind, "text": text})
        start = text.index(quote)
        document["claims"].append({
            "claim_id": claim_id,
            "section": section,
            "field": field,
            "statement": statement,
            "evidence": [{
                "source_id": source_id,
                "start": start,
                "end": start + len(quote),
                "quote": quote,
                "relation": relation,
            }],
        })

    def test_blank_template_is_blocked_and_todo_is_not_evidence(self):
        template_path = PACKAGE / "templates" / "methods_input.template.json"
        document = json.loads(template_path.read_text(encoding="utf-8"))
        report = validate(document)
        self.assertEqual(report["overall_status"], "BLOCKED")
        self.assertEqual({name: state["status"] for name, state in report["sections"].items()}, {
            "design": "BLOCKED", "statistics": "BLOCKED", "ethics": "BLOCKED"
        })
        self.assertEqual(report["errors"], [])
        self.assertEqual(report["identity"]["case_id"], None)
        self.assertEqual(report["identity"]["output_contract"], None)

        document["claims"] = [{
            "claim_id": "TODO-design",
            "section": "design",
            "field": "study_design",
            "statement": "TODO: wait for a source",
            "evidence": [],
        }]
        self.assertEqual(validate(document)["sections"]["design"]["status"], "BLOCKED")

    def test_direct_synthetic_spans_can_cover_each_section(self):
        # Synthetic structure-only fixture; these are not BUCT study facts.
        document = self.blank_document()
        source_by_section = {
            "design": ("protocol_record", "Synthetic protocol fact"),
            "statistics": ("analysis_plan", "Synthetic analysis-plan fact"),
            "ethics": ("ethics_record", "Synthetic ethics-record fact"),
        }
        for section, fields in REQUIRED_FIELDS.items():
            kind, prefix = source_by_section[section]
            source_id = f"synthetic-{section}"
            phrases = []
            for field in fields:
                phrase = f"{prefix}: {field} is documented."
                phrases.append(phrase)
            source_text = "\n".join(phrases)
            document["sources"].append({"source_id": source_id, "source_kind": kind, "text": source_text})
            for index, field in enumerate(fields):
                quote = phrases[index]
                start = source_text.index(quote)
                document["claims"].append({
                    "claim_id": f"synthetic-{section}-{field}",
                    "section": section,
                    "field": field,
                    "statement": f"Synthetic claim for {field}.",
                    "evidence": [{
                        "source_id": source_id,
                        "start": start,
                        "end": start + len(quote),
                        "quote": quote,
                        "relation": "direct",
                    }],
                })
        report = validate(document)
        self.assertEqual(report["overall_status"], "COMPLETE")
        self.assertTrue(all(item["status"] == "COMPLETE" for item in report["sections"].values()))
        self.assertEqual(report["errors"], [])
        self.assertTrue(report["evidence_coverage_only"])
        self.assertIn("does not generate a Methods paragraph", report["warning"])

    def test_results_only_counts_tests_and_groups_never_support_methods(self):
        document = self.blank_document()
        source_text = "Synthetic result-only text: 3 comparator groups; 2 statistical tests; n=120."
        document["sources"].append({"source_id": "synthetic-results", "source_kind": "results_only", "text": source_text})
        attempts = [
            ("design", "study_design", "A designed comparison was conducted."),
            ("statistics", "tests_and_comparisons", "Two tests were used."),
            ("ethics", "review_determination", "Ethics approval was obtained."),
        ]
        for index, (section, field, statement) in enumerate(attempts):
            document["claims"].append({
                "claim_id": f"result-inference-{index}",
                "section": section,
                "field": field,
                "statement": statement,
                "evidence": [{
                    "source_id": "synthetic-results",
                    "start": 0,
                    "end": len(source_text),
                    "quote": source_text,
                    "relation": "direct",
                }],
            })
        report = validate(document)
        self.assertEqual(report["overall_status"], "BLOCKED")
        for section in ("design", "statistics", "ethics"):
            self.assertEqual(report["sections"][section]["status"], "BLOCKED")
        self.assertEqual(sum(error["code"] == "source_kind_not_eligible" for error in report["errors"]), 3)
        self.assertEqual(report["claim_evidence_map"], document["claims"])

    def test_count_only_evidence_can_only_support_sample_size(self):
        document = self.blank_document()
        count = "n=120"
        self.add_claim(document, "count-size", "design", "target_sample_size", "The target sample size was 120.", "synthetic-count", count, count, "sample_count_only")
        self.add_claim(document, "count-design", "design", "study_design", "The study was randomized.", "synthetic-count", count, count, "sample_count_only")
        self.add_claim(document, "count-statistics", "statistics", "tests_and_comparisons", "A specified test was used.", "synthetic-count", count, count, "sample_count_only")
        self.add_claim(document, "count-ethics", "ethics", "consent_or_waiver", "Participants provided consent.", "synthetic-count", count, count, "sample_count_only")
        report = validate(document)
        self.assertIn("target_sample_size", report["sections"]["design"]["supported_fields"])
        self.assertEqual(report["sections"]["design"]["status"], "PARTIAL")
        self.assertEqual(report["sections"]["statistics"]["status"], "BLOCKED")
        self.assertEqual(report["sections"]["ethics"]["status"], "BLOCKED")
        self.assertEqual(sum(error["code"] == "sample_count_overreach" for error in report["errors"]), 3)

    def test_group_and_test_counts_alone_are_not_method_details(self):
        document = self.blank_document()
        self.add_claim(document, "bare-test-count", "statistics", "tests_and_comparisons", "Two tests were used.", "synthetic-plan", "2 statistical tests", "2 statistical tests", "analysis_plan")
        self.add_claim(document, "bare-group-count", "design", "groups_and_procedures", "Three comparator groups were used.", "synthetic-protocol", "3 comparator groups", "3 comparator groups", "protocol_record")
        report = validate(document)
        self.assertEqual(report["sections"]["statistics"]["status"], "BLOCKED")
        self.assertEqual(report["sections"]["design"]["status"], "BLOCKED")
        self.assertEqual(sum(error["code"] == "count_quote_overreach" for error in report["errors"]), 2)

    def test_placeholder_sources_and_malformed_types_do_not_crash_or_support_claims(self):
        document = self.blank_document()
        document["sources"].append({"source_id": "bad-source", "source_kind": {"unexpected": True}, "text": "TODO: paste source"})
        document["claims"].append({
            "claim_id": "bad-source-claim",
            "section": "design",
            "field": "study_design",
            "statement": "The study design was specified.",
            "evidence": [{"source_id": "bad-source", "start": 0, "end": 4, "quote": "TODO", "relation": "direct"}],
        })
        document["claims"].append({"claim_id": "bad-types", "section": [], "field": [], "statement": 17, "evidence": []})
        report = validate(document)
        codes = {error["code"] for error in report["errors"]}
        self.assertIn("source_kind_invalid", codes)
        self.assertIn("source_text_missing", codes)
        self.assertIn("source_invalid", codes)
        self.assertIn("section_invalid", codes)
        self.assertEqual(report["sections"]["design"]["status"], "BLOCKED")

    def test_mismatched_offsets_and_inferred_relation_are_rejected(self):
        document = self.blank_document()
        source_text = "Protocol states prospective design."
        self.add_claim(document, "wrong-offset", "design", "study_design", "The design was prospective.", "synthetic-protocol", source_text, "states prospective", "protocol_record")
        claim = document["claims"][0]
        claim["evidence"][0]["start"] += 1
        claim["evidence"][0]["relation"] = "inferred"
        report = validate(document)
        codes = {error["code"] for error in report["errors"]}
        self.assertIn("span_not_exact", codes)
        self.assertNotIn("study_design", report["sections"]["design"]["supported_fields"])
        self.assertEqual(report["sections"]["design"]["status"], "BLOCKED")

    def test_result_only_source_cannot_even_back_a_sample_size_field(self):
        document = self.blank_document()
        text = "Synthetic result note reports n=120."
        document["sources"].append({"source_id": "synthetic-result", "source_kind": "results_only", "text": text})
        quote = "n=120"
        start = text.index(quote)
        document["claims"].append({
            "claim_id": "result-sample-count",
            "section": "design",
            "field": "target_sample_size",
            "statement": "The target sample size was 120.",
            "evidence": [{"source_id": "synthetic-result", "start": start, "end": start + len(quote), "quote": quote, "relation": "direct"}],
        })
        report = validate(document)
        self.assertIn("source_kind_not_eligible", {error["code"] for error in report["errors"]})
        self.assertEqual(report["sections"]["design"]["status"], "BLOCKED")

    def test_cli_reports_blank_template_as_blocked_without_error_exit(self):
        completed = subprocess.run(
            [sys.executable, "-u", "-B", str(PACKAGE / "validate_methods.py"), "--input", str(PACKAGE / "templates" / "methods_input.template.json")],
            check=False,
            capture_output=True,
            text=True,
        )
        self.assertEqual(completed.returncode, 0, completed.stderr)
        report = json.loads(completed.stdout)
        self.assertEqual(report["overall_status"], "BLOCKED")
        self.assertEqual(report["sections"]["design"]["status"], "BLOCKED")


if __name__ == "__main__":
    unittest.main(verbosity=2)
