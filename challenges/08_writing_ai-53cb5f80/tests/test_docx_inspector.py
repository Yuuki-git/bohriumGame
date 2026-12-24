#!/usr/bin/env python3
"""Synthetic OOXML DOCX inspector and intake-validation unit tests for Ch08."""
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

import inspect_docx_candidates as idc  # noqa: E402
import validate_output as vo  # noqa: E402


def _build_synthetic_docx(path: pathlib.Path) -> None:
    ns = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    doc_xml = f'''<?xml version="1.0" encoding="UTF-8"?>
<w:document xmlns:w="{ns}">
  <w:body>
    <w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr><w:r><w:t>1. Methods</w:t></w:r></w:p>
    <w:p>
      <w:commentRangeStart w:id="1"/>
      <w:r><w:rPr><w:highlight w:val="yellow"/></w:rPr><w:t>Firstly, participants were screened sequentially.</w:t></w:r>
      <w:commentRangeEnd w:id="1"/>
      <w:r><w:commentReference w:id="1"/></w:r>
    </w:p>
    <w:p><w:r><w:t>Locked ethics statement: do not edit participant consent text.</w:t></w:r></w:p>
  </w:body>
</w:document>'''
    comments_xml = f'''<?xml version="1.0" encoding="UTF-8"?>
<w:comments xmlns:w="{ns}">
  <w:comment w:id="1" w:author="Script"><w:p><w:r><w:t>C01: sequential marker candidate</w:t></w:r></w:p></w:comment>
</w:comments>'''
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("word/document.xml", doc_xml)
        zf.writestr("word/comments.xml", comments_xml)


class DocxInspectorTests(unittest.TestCase):
    def test_parses_highlights_comments_lock_cues_and_validates_intake(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = pathlib.Path(td)
            inp = tmp / "input"
            inp.mkdir()
            (inp / "case.json").write_text(json.dumps({
                "case_id": "SYNTH-08",
                "output_contract": {
                    "case_id": "SYNTH-08",
                    "result": {"candidate_judgments": []},
                    "evidence": [],
                    "status": "complete|partial",
                    "uncertainties": [],
                },
            }), encoding="utf-8")
            (inp / "task.md").write_text("Evaluate supplied candidates without rewriting.", encoding="utf-8")
            _build_synthetic_docx(inp / "manuscript.docx")
            (inp / "candidates.json").write_text(json.dumps({
                "candidates": [
                    {"candidate_id": "C01", "text": "Firstly, participants were screened sequentially."},
                    {"candidate_id": "C02", "text": "Locked ethics statement: do not edit participant consent text.", "locked": True},
                ]
            }), encoding="utf-8")

            intake = idc.inspect_triage_case(inp)
            self.assertEqual(intake["parse_status"], "ok")
            self.assertEqual(intake["candidate_ids"], ["C01", "C02"])
            ds = intake["docx_summaries"]["manuscript.docx"]
            self.assertEqual(ds["comment_count"], 1)
            self.assertEqual(ds["highlight_span_count"], 1)
            by_id = {c["candidate_id"]: c for c in intake["candidates"]}
            self.assertEqual(by_id["C01"]["section"], "1. Methods")
            self.assertTrue(by_id["C01"]["has_highlight_in_para"])
            self.assertTrue(by_id["C02"]["has_lock_cue"])

            clean_payload = {
                "case_id": "SYNTH-08",
                "result": {
                    "candidate_judgments": [
                        {"candidate_id": "C01", "verdict": "应保留", "handling_direction": "Keep method sequence marker; no change recommended."},
                        {"candidate_id": "C02", "verdict": "应保留", "handling_direction": "Locked ethics text; retain unchanged."},
                    ]
                },
                "evidence": [{"file": "manuscript.docx", "para": 2}],
                "status": "complete",
                "uncertainties": [],
            }
            self.assertEqual(vo.validate_with_intake(clean_payload, intake, "result.candidate_judgments"), [])

            # Catch rewrite prose leak + placeholder leak
            bad_payload = json.loads(json.dumps(clean_payload))
            bad_payload["result"]["candidate_judgments"][0]["handling_direction"] = '建议改写为：“首先对受试者进行了顺序筛选测试研究。”'
            bad_payload["uncertainties"] = ["TBD"]
            errs = vo.validate_with_intake(bad_payload, intake, "result.candidate_judgments")
            self.assertTrue(any("rewrite prose" in e for e in errs), errs)
            self.assertTrue(any("placeholder leak" in e for e in errs), errs)


if __name__ == "__main__":
    unittest.main(verbosity=2)
