#!/usr/bin/env python3
"""Synthetic-only regression tests for paper_case intake, extraction, and audit_manuscript."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import json
import os
import subprocess
import tempfile
import unittest
import zipfile
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPT_DIR))

from audit_manuscript import run_audit  # noqa: E402
from paper_case import IntakeError, run_intake  # noqa: E402


def _write_synthetic_docx(path: Path) -> None:
    """Create a minimal valid synthetic OOXML .docx archive using stdlib zipfile."""
    document_xml = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
  <w:body>
    <w:p>
      <w:pPr><w:pStyle w:val="Heading1"/></w:pPr>
      <w:r><w:t>Synthetic Cohort Notes</w:t></w:r>
    </w:p>
    <w:p>
      <w:r><w:t>Cohort size was n = 128 with mean concentration 42.3 ± 3.1 mg/L (p = 0.003; 95% CI: 1.12–2.45) [1].</w:t></w:r>
    </w:p>
    <w:p>
      <w:r><w:t>Prior synthetic benchmark reported lower accuracy (Smith et al., 2021) with DOI 10.1000/synthetic.001.</w:t></w:r>
    </w:p>
    <w:tbl>
      <w:tr>
        <w:tc><w:p><w:r><w:t>Group</w:t></w:r></w:p></w:tc>
        <w:tc><w:p><w:r><w:t>Response</w:t></w:r></w:p></w:tc>
      </w:tr>
      <w:tr>
        <w:tc><w:p><w:r><w:t>Treated</w:t></w:r></w:p></w:tc>
        <w:tc><w:p><w:r><w:t>87.6%</w:t></w:r></w:p></w:tc>
      </w:tr>
      <w:tr>
        <w:tc><w:p><w:r><w:t>Control</w:t></w:r></w:p></w:tc>
        <w:tc><w:p><w:r><w:t>54.2%</w:t></w:r></w:p></w:tc>
      </w:tr>
    </w:tbl>
  </w:body>
</w:document>
"""
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("word/document.xml", document_xml)


def _write_synthetic_xlsx(path: Path) -> None:
    """Create a minimal valid synthetic OOXML .xlsx archive using stdlib zipfile."""
    workbook_xml = """<?xml version="1.0" encoding="UTF-8"?>
<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
  <sheets><sheet name="Metrics" sheetId="1"/></sheets>
</workbook>"""
    shared_xml = """<?xml version="1.0" encoding="UTF-8"?>
<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" count="2" uniqueCount="2">
  <si><t>Metric</t></si>
  <si><t>AUC</t></si>
</sst>"""
    sheet1_xml = """<?xml version="1.0" encoding="UTF-8"?>
<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
  <sheetData>
    <row r="1"><c r="A1" t="s"><v>0</v></c><c r="B1" t="inlineStr"><is><t>Value</t></is></c></row>
    <row r="2"><c r="A2" t="s"><v>1</v></c><c r="B2"><v>0.914</v></c></row>
  </sheetData>
</worksheet>"""
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("xl/workbook.xml", workbook_xml)
        zf.writestr("xl/sharedStrings.xml", shared_xml)
        zf.writestr("xl/worksheets/sheet1.xml", sheet1_xml)


class IntakeTests(unittest.TestCase):
    def make_case(self, root: Path, payload: str = "") -> tuple[Path, Path]:
        (root / "notes").mkdir(parents=True)
        case_file = root / "case.json"
        task_file = root / "task.md"
        case_file.write_text(payload, encoding="utf-8")
        task_file.write_text("Synthetic test task; no scientific facts.", encoding="utf-8")
        (root / "notes" / "record.txt").write_text("SYNTHETIC PLACEHOLDER ONLY", encoding="utf-8")
        return case_file, task_file

    def run_case(self, root: Path, payload: str):
        case_file, task_file = self.make_case(root, payload)
        work = root.parent / "work"
        output = root.parent / "output"
        inventory, result = run_intake(root, case_file, task_file, work, output)
        return inventory, result, work, output

    def test_preserves_nested_contract_and_leaves_partial_skeleton(self):
        with tempfile.TemporaryDirectory(prefix="paper_case_synthetic_") as temp:
            base = Path(temp)
            root = base / "input"
            root.mkdir()
            contract = {
                "files": [{"path": "draft.md", "type": "text/markdown", "required": True}],
                "status_enum": ["completed", "partial", "blocked"],
                "opaque": {"literal": "DO_NOT_NORMALIZE", "number": 0},
            }
            payload = json.dumps({"case_id": "SYNTHETIC-ONLY-01", "output_contract": contract}, ensure_ascii=False)
            inventory, result, work, output = self.run_case(root, payload)
            self.assertEqual(result["case_id"], "SYNTHETIC-ONLY-01")
            self.assertEqual(result["output_contract"], contract)
            self.assertEqual(result["parse_status"], "partial")
            self.assertEqual(result["case_status"], "partial")
            self.assertEqual(result["contract_answers"], {})
            self.assertIn("reference_map", result)
            self.assertEqual(len(inventory["files"]), 3)
            self.assertTrue((work / "input_inventory.json").is_file())
            self.assertTrue((work / "materials_digest.json").is_file())
            self.assertTrue((output / "result.json").is_file())
            reread = json.loads((output / "result.json").read_text(encoding="utf-8"))
            self.assertEqual(reread["output_contract"], contract)
            self.assertFalse(any("answer" in key.lower() for key in result["contract_answers"]))

    def test_missing_identity_and_contract_are_not_fabricated(self):
        with tempfile.TemporaryDirectory(prefix="paper_case_synthetic_") as temp:
            base = Path(temp)
            root = base / "input"
            root.mkdir()
            inventory, result, _, _ = self.run_case(root, '{"topic":"synthetic placeholder"}')
            self.assertNotIn("case_id", result)
            self.assertNotIn("output_contract", result)
            self.assertEqual(result["case_status"], "partial")
            missing = {item["item"] for item in result["missing_information"]}
            self.assertEqual(missing, {"case_id", "output_contract"})
            self.assertTrue(any(item["path"] == "task.md" for item in inventory["files"]))

    def test_duplicate_json_keys_are_rejected(self):
        with tempfile.TemporaryDirectory(prefix="paper_case_synthetic_") as temp:
            base = Path(temp)
            root = base / "input"
            root.mkdir()
            case_file, task_file = self.make_case(root, '{"case_id":"A","case_id":"B"}')
            with self.assertRaises(IntakeError):
                run_intake(root, case_file, task_file, base / "work", base / "output")
            self.assertFalse((base / "output" / "result.json").exists())

    def test_case_path_outside_input_is_rejected(self):
        with tempfile.TemporaryDirectory(prefix="paper_case_synthetic_") as temp:
            base = Path(temp)
            root = base / "input"
            root.mkdir()
            _, task_file = self.make_case(root, '{"case_id":"SYNTHETIC-ONLY"}')
            outside = base / "case.json"
            outside.write_text('{"case_id":"OUTSIDE"}', encoding="utf-8")
            with self.assertRaises(IntakeError):
                run_intake(root, outside, task_file, base / "work", base / "output")


class MaterialExtractionTests(unittest.TestCase):
    def test_extracts_md_json_csv_tsv_docx_xlsx_and_locked_ledger(self):
        with tempfile.TemporaryDirectory(prefix="paper_extract_synthetic_") as temp:
            base = Path(temp)
            root = base / "input"
            (root / "data").mkdir(parents=True)
            (root / "docs").mkdir(parents=True)

            contract = {
                "case_id": "原样保留",
                "deliverable": "可编辑的目标文稿/结构化产物",
                "evidence_map": "关键论断到来源定位的映射",
            }
            (root / "case.json").write_text(
                json.dumps({"case_id": "SYN-EXTRACT-01", "output_contract": contract}, ensure_ascii=False),
                encoding="utf-8",
            )
            (root / "task.md").write_text(
                "# Synthetic Task\nDraft Abstract, Methods, Results, Discussion, and References in English.\n",
                encoding="utf-8",
            )
            (root / "data" / "metrics.csv").write_text(
                "group,n,accuracy,delta_ms\ntreated,64,91.5%,14.2\ncontrol,64,78.0%,22.8\n",
                encoding="utf-8",
            )
            (root / "data" / "extra.tsv").write_text(
                "id\tscore\nS1\t0.842\nS2\t0.791\n",
                encoding="utf-8",
            )
            (root / "data" / "meta.json").write_text(
                json.dumps({"experiment": "SYN-1", "threshold": 0.05, "doi": "10.1000/synthetic.json"}),
                encoding="utf-8",
            )
            (root / "docs" / "notes.md").write_text(
                "# Experiment Log\n## Assay\nSamples below <LOD were excluded. Result: p < 0.001, 95% CI [1, 4], n = 64.\n"
                "| Arm | Value |\n| --- | --- |\n| A | 12.5 |\n",
                encoding="utf-8",
            )
            _write_synthetic_docx(root / "docs" / "report.docx")
            _write_synthetic_xlsx(root / "data" / "summary.xlsx")
            # Binary image + invalid PDF must never be falsely marked parsed
            (root / "docs" / "fig1.png").write_bytes(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR")
            (root / "docs" / "broken.pdf").write_bytes(b"NOT_A_REAL_PDF_BYTES")

            work = base / "work"
            output = base / "output"
            _, result = run_intake(root, root / "case.json", root / "task.md", work, output)
            digest = json.loads((work / "materials_digest.json").read_text(encoding="utf-8"))

            by_path = {m["path"]: m for m in digest["materials"]}
            # CSV check
            csv_m = by_path["data/metrics.csv"]
            self.assertEqual(csv_m["parse_method"], "utf8_csv")
            self.assertEqual(csv_m["parse_status"], "parsed")
            self.assertEqual(csv_m["details"]["row_count"], 2)
            self.assertEqual(csv_m["details"]["col_count"], 4)
            self.assertEqual(csv_m["details"]["headers"], ["group", "n", "accuracy", "delta_ms"])
            self.assertEqual(csv_m["details"]["numeric_column_stats"]["delta_ms"]["max"], "22.8")

            # TSV check
            self.assertEqual(by_path["data/extra.tsv"]["parse_method"], "utf8_tsv")
            self.assertEqual(by_path["data/extra.tsv"]["details"]["row_count"], 2)

            # JSON check
            self.assertEqual(by_path["data/meta.json"]["parse_method"], "utf8_json")
            self.assertIn("experiment", by_path["data/meta.json"]["details"]["top_level_keys"])

            # MD check
            self.assertEqual(by_path["docs/notes.md"]["parse_method"], "utf8_markdown")
            self.assertEqual(len(by_path["docs/notes.md"]["details"]["headings"]), 2)
            self.assertEqual(by_path["docs/notes.md"]["details"]["tables_detected"], 1)

            # DOCX check
            docx_m = by_path["docs/report.docx"]
            self.assertEqual(docx_m["parse_method"], "stdlib_docx_xml")
            self.assertEqual(docx_m["parse_status"], "parsed")
            self.assertEqual(docx_m["details"]["paragraph_count"], 3)
            self.assertEqual(docx_m["details"]["table_count"], 1)

            # XLSX check
            xlsx_m = by_path["data/summary.xlsx"]
            self.assertEqual(xlsx_m["parse_method"], "stdlib_xlsx_xml")
            self.assertEqual(xlsx_m["parse_status"], "parsed")

            # Binary PNG & broken PDF MUST NOT falsely claim parsed
            self.assertEqual(by_path["docs/fig1.png"]["parse_status"], "unparsed_binary")
            self.assertNotEqual(by_path["docs/broken.pdf"]["parse_status"], "parsed")
            self.assertTrue(any(item["item"] == "unparsed_input_materials" for item in result["missing_information"]))

            # Locked ledger checks
            ledger = digest["locked_ledger"]
            all_nums = set(ledger["all_locked_number_values"])
            for expected in ("128", "42.3", "3.1", "0.003", "1.12", "2.45", "87.6", "91.5", "0.914", "0.842"):
                self.assertIn(expected, all_nums, f"Missing locked number {expected}")

            # Anchored DOCX number & citation checks
            num_locs = {n["location"] for n in ledger["numbers_with_context"]}
            self.assertTrue(any(loc.startswith("docs/report.docx:p2") for loc in num_locs))
            self.assertTrue(any(loc.startswith("docs/report.docx:table1:r2c2") for loc in num_locs))
            self.assertTrue(any(loc.startswith("data/metrics.csv:row2:accuracy") for loc in num_locs))

            self.assertIn("10.1000/synthetic.001", ledger["dois_found"])
            self.assertIn("10.1000/synthetic.json", ledger["dois_found"])
            cite_kinds = {c["kind"] for c in ledger["citations_found"]}
            self.assertTrue({"doi", "numeric_cite", "author_year_cite"}.issubset(cite_kinds))
            # Verify 95% CI [1, 4] was NOT misread as numeric citation [1, 4]
            self.assertFalse(
                any(c["kind"] == "numeric_cite" and c["normalized"] == [1, 4] for c in ledger["citations_found"])
            )


class AuditManuscriptTests(unittest.TestCase):
    def _build_fixture(self, temp_dir: Path, contract: dict | list, case_id: str = "SYN-AUDIT-01"):
        root = temp_dir / "input"
        (root / "data").mkdir(parents=True)
        (root / "case.json").write_text(
            json.dumps({"case_id": case_id, "output_contract": contract}, ensure_ascii=False),
            encoding="utf-8",
        )
        (root / "task.md").write_text(
            "Write a complete synthetic report with Abstract, Methods, Results, Discussion, and References.\n",
            encoding="utf-8",
        )
        (root / "data" / "results.csv").write_text(
            "arm,n,score,p_value\ntreated,128,87.6%,0.003\ncontrol,128,54.2%,0.003\n",
            encoding="utf-8",
        )
        (root / "data" / "notes.md").write_text(
            "Mean concentration was 42.3 ± 3.1 mg/L (95% CI: 1.12–2.45; p < 0.001). "
            "Values below <LOD were flagged. Ref: Smith et al., 2021, DOI 10.1000/synthetic.ref1.\n",
            encoding="utf-8",
        )
        work = temp_dir / "work"
        output = temp_dir / "output"
        run_intake(root, root / "case.json", root / "task.md", work, output)
        return work / "materials_digest.json", output

    def _clean_manuscript(self) -> str:
        return (
            "# Synthetic Evaluation Study\n\n"
            "## Abstract\n"
            "In this synthetic cohort (n = 128 per arm), the treated arm reached 87.6% compared with 54.2% "
            "in the control arm (p = 0.003), with mean concentration 42.3 ± 3.1 mg/L (95% CI: 1.12–2.45) [1].\n\n"
            "## Methods\n"
            "Records from the supplied CSV and notes were compiled verbatim without extrapolation. "
            "Values below <LOD were flagged, and comparisons satisfied x<y and z>w for threshold checks. "
            "Ethics approval identifier: [作者确认：原材料未提供伦理审批编号].\n\n"
            "## Results\n"
            "Table 1 summarizes arm-level metrics and Figure 1 illustrates the concentration distribution. "
            "The treated arm achieved 87.6% versus 54.2% in control (p < 0.001; 95% CI: 1.12–2.45) [1].\n\n"
            "**Table 1.** Synthetic arm summary.\n\n"
            "| Arm | n | Score |\n| --- | --- | --- |\n| Treated | 128 | 87.6% |\n| Control | 128 | 54.2% |\n\n"
            "**Figure 1.** Concentration summary across synthetic cohorts (mean 42.3 ± 3.1 mg/L).\n\n"
            "## Discussion\n"
            "Observed differences remain descriptive and align with the supplied synthetic record [1]. "
            "Competing interests statement: [Author confirmation: competing interests not provided in source materials].\n\n"
            "## References\n"
            "[1] Smith A, et al. Synthetic benchmark report. J Synth Sci. 2021. DOI: 10.1000/synthetic.ref1.\n"
        )

    def test_clean_manuscript_passes_strict_and_preserves_literal_tokens(self):
        with tempfile.TemporaryDirectory(prefix="paper_audit_clean_") as temp:
            base = Path(temp)
            contract = {
                "type": "object",
                "required": ["case_id", "deliverable", "evidence_map"],
                "properties": {
                    "case_id": {"type": "string"},
                    "deliverable": {"type": "string", "description": "Editable manuscript path"},
                    "evidence_map": {"type": "array"},
                    "opaque": {"type": "object", "literal": "DO_NOT_NORMALIZE"},
                },
            }
            # Include "TBD" inside literal case_id to verify literal case_id preservation!
            digest_path, output = self._build_fixture(base, contract, case_id="CASE-TBD-01")
            ms_path = output / "draft.md"
            ms_path.write_text(self._clean_manuscript(), encoding="utf-8")

            result = {
                "case_id": "CASE-TBD-01",
                "output_contract": contract,
                "parse_status": "ok",
                "case_status": "completed",
                "status_note": "Drafted and audited against materials_digest.json.",
                "deliverable": "draft.md",
                "deliverables": {"manuscript": "draft.md"},
                "contract_answers": {"case_id": "CASE-TBD-01", "deliverable": "draft.md"},
                "evidence_map": [
                    {
                        "claim_id": "C1",
                        "location": "Results",
                        "class": "measurement",
                        "source_anchor": "data/results.csv:row2:score",
                        "quote": "87.6%",
                        "transformation": "none",
                        "state": "supported",
                    }
                ],
                "reference_map": [
                    {
                        "citation_id": "[1]",
                        "linked_claims": ["C1"],
                        "source_anchor": "data/notes.md:L1",
                        "metadata_status": "source_reported",
                        "support_status": "not_assessed",
                        "accessed_in_run": False,
                    }
                ],
                "change_log": [],
                "human_confirmation_items": [{"item": "ethics_id", "reason": "absent from materials"}],
                "missing_information": [],
                "verification_ledger": [
                    {
                        "check": "pdf_visual_preview",
                        "status": "not_run",
                        "scope": "Markdown-only deliverable",
                        "evidence": "Not requested by contract",
                        "limitation": "No visual render performed",
                    }
                ],
            }
            res_path = output / "result.json"
            res_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")

            report = run_audit(digest_path, res_path, ms_path)
            self.assertTrue(report["strict_passed"], report)
            self.assertEqual(report["hard_error_count"], 0, report["hard_errors"])
            self.assertEqual(report["warning_count"], 0, report["warnings"])

    def test_placeholder_leak_and_template_description_fail_strict(self):
        with tempfile.TemporaryDirectory(prefix="paper_audit_leak_") as temp:
            base = Path(temp)
            contract = {
                "case_id": "原样保留",
                "deliverable": "可编辑的目标文稿/结构化产物",
                "evidence_map": "关键论断到来源定位的映射",
            }
            digest_path, output = self._build_fixture(base, contract)
            ms_path = output / "draft.md"
            ms_path.write_text(
                self._clean_manuscript() + "\nJournal target: <insert_journal>. Pending value: TBD.\n...\n",
                encoding="utf-8",
            )
            result = {
                "case_id": "SYN-AUDIT-01",
                "output_contract": contract,
                "parse_status": "ok",
                "case_status": "completed",
                "status_note": "Intake-only draft. Forgot to replace.",
                "deliverable": "可编辑的目标文稿/结构化产物",
                "evidence_map": [{"claim_id": "C1", "note": "TODO fill quote"}],
                "reference_map": [{"citation_id": "[1]", "accessed_in_run": False}],
                "change_log": [],
                "human_confirmation_items": [],
                "missing_information": [],
                "verification_ledger": [],
            }
            res_path = output / "result.json"
            res_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")

            report = run_audit(digest_path, res_path, ms_path)
            self.assertFalse(report["strict_passed"])
            codes = [e["code"] for e in report["hard_errors"]]
            self.assertGreaterEqual(codes.count("placeholder_leak"), 4)

    def test_dangling_numeric_and_author_year_citations_fail(self):
        with tempfile.TemporaryDirectory(prefix="paper_audit_cite_") as temp:
            base = Path(temp)
            contract = ["case_id", "deliverable"]
            digest_path, output = self._build_fixture(base, contract)
            ms_path = output / "draft.md"
            ms_path.write_text(
                self._clean_manuscript().replace(
                    "align with the supplied synthetic record [1].",
                    "align with the supplied synthetic record [1, 99] and prior work (Ghost, 2099).",
                ),
                encoding="utf-8",
            )
            result = {
                "case_id": "SYN-AUDIT-01",
                "output_contract": contract,
                "parse_status": "ok",
                "case_status": "completed",
                "deliverable": "draft.md",
                "evidence_map": [{"claim_id": "C1"}],
                "reference_map": [{"citation_id": "[1]", "accessed_in_run": False}],
                "verification_ledger": [],
            }
            res_path = output / "result.json"
            res_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")

            report = run_audit(digest_path, res_path, ms_path)
            self.assertFalse(report["strict_passed"])
            dangling = [e for e in report["hard_errors"] if e["code"] == "dangling_citation"]
            details = " ".join(e["detail"] for e in dangling)
            self.assertIn("[99]", details)
            self.assertIn("Ghost, 2099", details)

    def test_missing_contract_key_and_case_id_mismatch_fail(self):
        with tempfile.TemporaryDirectory(prefix="paper_audit_contract_") as temp:
            base = Path(temp)
            contract = {"case_id": "keep", "deliverable": "draft", "preserved_facts": "facts"}
            digest_path, output = self._build_fixture(base, contract)
            ms_path = output / "draft.md"
            ms_path.write_text(self._clean_manuscript(), encoding="utf-8")
            result = {
                "case_id": "WRONG-ID",
                "output_contract": {"case_id": "reshaped"},
                "parse_status": "ok",
                "case_status": "completed",
                "deliverable": "draft.md",
                "evidence_map": [{"claim_id": "C1"}],
                "reference_map": [{"citation_id": "[1]"}],
            }
            res_path = output / "result.json"
            res_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")

            report = run_audit(digest_path, res_path, ms_path)
            codes = {e["code"] for e in report["hard_errors"]}
            self.assertIn("missing_case_id", codes)
            self.assertIn("missing_contract_key", codes)

    def test_unanchored_numbers_boilerplate_fig_mismatch_and_dishonest_render_claim(self):
        with tempfile.TemporaryDirectory(prefix="paper_audit_warn_") as temp:
            base = Path(temp)
            contract = ["case_id", "deliverable"]
            digest_path, output = self._build_fixture(base, contract)
            ms_path = output / "draft.md"
            ms_path.write_text(
                "# Synthetic Study\n\n"
                "## Abstract\n"
                "Invented cohort achieved 99.9% accuracy (p = 0.00001) as shown in Figure 2 [1].\n\n"
                "## Methods\n"
                "The authors declare no competing interests.\n\n"
                "## References\n"
                "[1] Smith A. 2021. DOI: 10.1000/invented.doi.\n"
                "[2] Unused reference entry 2022.\n",
                encoding="utf-8",
            )
            result = {
                "case_id": "SYN-AUDIT-01",
                "output_contract": contract,
                "parse_status": "ok",
                "case_status": "completed",
                "deliverable": "draft.md",
                "evidence_map": [{"claim_id": "C1"}],
                "reference_map": [
                    {"citation_id": "[1]", "accessed_in_run": False, "support_status": "verified"}
                ],
                "verification_ledger": [
                    {
                        "check": "docx_pdf_visual_qa",
                        "status": "pass",
                        "scope": "all pages",
                        "evidence": "libreoffice unavailable; skipped rendering",
                    }
                ],
            }
            res_path = output / "result.json"
            res_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")

            report = run_audit(digest_path, res_path, ms_path)
            hard_codes = {e["code"] for e in report["hard_errors"]}
            warn_codes = {w["code"] for w in report["warnings"]}
            self.assertIn("dishonest_verification_claim", hard_codes)
            self.assertIn("unanchored_number", warn_codes)
            self.assertIn("unverified_boilerplate_declaration", warn_codes)
            self.assertIn("unmatched_fig_table_ref", warn_codes)
            self.assertIn("unused_reference", warn_codes)
            self.assertIn("unanchored_doi", warn_codes)
            self.assertIn("missing_requested_section", warn_codes)

    def test_empty_manuscript_fails_and_graceful_blocked_passes(self):
        with tempfile.TemporaryDirectory(prefix="paper_audit_empty_") as temp:
            base = Path(temp)
            contract = ["case_id", "deliverable"]
            digest_path, output = self._build_fixture(base, contract)

            # Explicit empty manuscript fails --strict
            empty_ms = output / "empty.md"
            empty_ms.write_text("   \n", encoding="utf-8")
            result = {
                "case_id": "SYN-AUDIT-01",
                "output_contract": contract,
                "parse_status": "partial",
                "case_status": "partial",
                "deliverable": "empty.md",
                "missing_information": [{"item": "raw_table", "reason": "unreadable"}],
            }
            res_path = output / "result.json"
            res_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
            rep_empty = run_audit(digest_path, res_path, empty_ms)
            self.assertFalse(rep_empty["strict_passed"])
            self.assertIn("empty_manuscript", {e["code"] for e in rep_empty["hard_errors"]})

            # Documented blocked case without manuscript passes gracefully
            blocked_result = {
                "case_id": "SYN-AUDIT-01",
                "output_contract": contract,
                "parse_status": "failed",
                "case_status": "blocked",
                "status_note": "Essential source dataset unreadable; blocked faithfully.",
                "deliverable": None,
                "missing_information": [{"item": "essential_source", "reason": "corrupted archive"}],
            }
            res_path.write_text(json.dumps(blocked_result, ensure_ascii=False, indent=2), encoding="utf-8")
            rep_blocked = run_audit(digest_path, res_path, None)
            self.assertTrue(rep_blocked["strict_passed"], rep_blocked)
            self.assertEqual(rep_blocked["checks"]["manuscript_completeness"]["status"], "not_run")

    def test_cli_end_to_end_strict_exit_codes(self):
        with tempfile.TemporaryDirectory(prefix="paper_cli_e2e_") as temp:
            base = Path(temp)
            root = base / "input"
            (root / "data").mkdir(parents=True)
            contract = ["case_id", "deliverable"]
            (root / "case.json").write_text(
                json.dumps({"case_id": "SYN-CLI-01", "output_contract": contract}),
                encoding="utf-8",
            )
            (root / "task.md").write_text("Draft Abstract and Results with References.\n", encoding="utf-8")
            (root / "data" / "vals.csv").write_text("k,v\na,12.5\n", encoding="utf-8")
            work = base / "work"
            output = base / "output"

            env = dict(os.environ)
            env["PYTHONDONTWRITEBYTECODE"] = "1"
            p1 = subprocess.run(
                [
                    sys.executable, "-u", "-B", str(SCRIPT_DIR / "paper_case.py"),
                    "--input-root", str(root),
                    "--case", str(root / "case.json"),
                    "--task", str(root / "task.md"),
                    "--work", str(work),
                    "--output", str(output),
                ],
                capture_output=True, text=True, encoding="utf-8", env=env, timeout=30,
            )
            self.assertEqual(p1.returncode, 0, p1.stderr)
            out1 = json.loads(p1.stdout)
            self.assertEqual(out1["parse_status"], "partial")
            self.assertTrue((work / "materials_digest.json").is_file())

            # Write clean draft & result -> audit --strict exits 0
            draft = output / "draft.md"
            draft.write_text(
                "# Synthetic CLI Draft\n\n## Abstract\nObserved metric was 12.5 in the synthetic table [1].\n\n"
                "## Results\nValue 12.5 matched the supplied CSV row verbatim [1].\n\n"
                "## References\n[1] Synthetic ref 2021.\n",
                encoding="utf-8",
            )
            (output / "result.json").write_text(
                json.dumps({
                    "case_id": "SYN-CLI-01",
                    "output_contract": contract,
                    "parse_status": "ok",
                    "case_status": "completed",
                    "deliverable": "draft.md",
                    "evidence_map": [{"claim_id": "C1", "source_anchor": "data/vals.csv:row2:v"}],
                    "reference_map": [{"citation_id": "[1]", "accessed_in_run": False}],
                    "verification_ledger": [],
                }),
                encoding="utf-8",
            )
            p2 = subprocess.run(
                [
                    sys.executable, "-u", "-B", str(SCRIPT_DIR / "audit_manuscript.py"),
                    "--digest", str(work / "materials_digest.json"),
                    "--manuscript", str(draft),
                    "--result", str(output / "result.json"),
                    "--report", str(work / "audit_report.json"),
                    "--strict",
                ],
                capture_output=True, text=True, encoding="utf-8", env=env, timeout=30,
            )
            self.assertEqual(p2.returncode, 0, p2.stdout + p2.stderr)
            self.assertTrue((work / "audit_report.json").is_file())

            # Inject dangling citation in body -> audit --strict exits 1
            draft.write_text(
                draft.read_text(encoding="utf-8").replace(
                    "verbatim [1].",
                    "verbatim [1] and broken ref [77].",
                ),
                encoding="utf-8",
            )
            p3 = subprocess.run(
                [
                    sys.executable, "-u", "-B", str(SCRIPT_DIR / "audit_manuscript.py"),
                    "--digest", str(work / "materials_digest.json"),
                    "--manuscript", str(draft),
                    "--result", str(output / "result.json"),
                    "--strict",
                ],
                capture_output=True, text=True, encoding="utf-8", env=env, timeout=30,
            )
            self.assertEqual(p3.returncode, 1, p3.stdout)


if __name__ == "__main__":
    unittest.main(verbosity=2)
