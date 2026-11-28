#!/usr/bin/env python3
"""Comprehensive end-to-end automated test suite & Harbor compliance audit
for Challenge 04: Nanopublication Builder Skill.

Run with:
    PYTHONDONTWRITEBYTECODE=1 python -B tests/test_skill.py
"""

from __future__ import annotations

import csv
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, List

sys.dont_write_bytecode = True

CHALLENGE_DIR = Path(__file__).resolve().parent.parent
SUBMISSION_DIR = CHALLENGE_DIR / "submission"
SCRIPTS_DIR = SUBMISSION_DIR / "scripts"
WORKFLOW_CLI = SCRIPTS_DIR / "nanopub_workflow.py"

if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import export_nanopubs  # noqa: E402


def run_cli(args: List[str], expect_rc: int = 0) -> subprocess.CompletedProcess:
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    proc = subprocess.run(
        [sys.executable, "-B", str(WORKFLOW_CLI)] + args,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
        check=False,
    )
    if proc.returncode != expect_rc:
        raise AssertionError(
            f"CLI {' '.join(args)} returned {proc.returncode}, expected {expect_rc}.\n"
            f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
        )
    return proc


def create_two_column_pdf(pdf_path: Path) -> None:
    """Synthesize a realistic 3-page 2-column scientific PDF with running headers/footers."""
    import pymupdf  # type: ignore

    doc = pymupdf.open()
    doc.set_metadata(
        {
            "title": "Single-Atom Platinum Catalysts Enhance Low-Temperature CO Oxidation Durability",
            "author": "Alice Zhang; Robert Kim",
            "creationDate": "D:20240515120000Z",
        }
    )

    page_w, page_h = 595, 842
    left_rect_top = pymupdf.Rect(42, 165, 285, 420)
    left_rect_bot = pymupdf.Rect(42, 430, 285, 760)
    right_rect_top = pymupdf.Rect(310, 165, 553, 420)
    right_rect_bot = pymupdf.Rect(310, 430, 553, 760)

    # Page 1
    p1 = doc.new_page(width=page_w, height=page_h)
    p1.insert_text((42, 32), "Journal of Synthetic Catalysis | Vol. 18 (2024)", fontsize=8)
    p1.insert_text((275, 815), "Page 1", fontsize=8)
    p1.insert_textbox(
        pymupdf.Rect(42, 55, 553, 105),
        "Single-Atom Platinum Catalysts Enhance Low-Temperature CO Oxidation Durability",
        fontsize=14,
    )
    p1.insert_textbox(
        pymupdf.Rect(42, 110, 553, 155),
        "Alice Zhang, Robert Kim | Published 2024 | doi:10.5555/synth.cat.2024.0881 | License: CC-BY-4.0 | v1.0",
        fontsize=9,
    )
    p1.insert_textbox(
        left_rect_top,
        "Abstract\n\n"
        "Single-atom Pt/CeO2 catalysts achieve high carbon monoxide conversion at low temperature. "
        "Randomized catalytic testing shows Pt/CeO2 increases CO conversion by 42% at 120 C compared with nanoparticle Pt/Al2O3.",
        fontsize=9.5,
    )
    p1.insert_textbox(
        left_rect_bot,
        "1. Introduction\n\n"
        "Previous studies by Smith et al. (2021) reported that conventional Pt nanoparticles suffer rapid sintering above 200 C [1]. "
        "Left-column order marker ALPHA_LEFT_FIRST confirms column reading order.",
        fontsize=9.5,
    )
    p1.insert_textbox(
        right_rect_top,
        "2. Results\n\n"
        "In controlled catalytic flow-reactor testing (n = 24 runs), single-atom Pt/CeO2 increased CO conversion by 42% relative to Pt/Al2O3 at 120 C (p < 0.001, Figure 2). "
        "Simultaneously, Pt/CeO2 reduced activation energy from 74 kJ/mol to 46 kJ/mol. "
        "Right-column order marker BETA_RIGHT_SECOND follows left column.",
        fontsize=9.5,
    )
    p1.insert_textbox(
        right_rect_bot,
        "Under dry nitrogen aging at 250 C, single-atom Pt/CeO2 maintained stable activity for 1,250 h without sintering. "
        "However, adding 5% water vapor at 120 C had no significant effect on CO conversion rate compared with dry feed (p = 0.74, n = 12 runs).",
        fontsize=9.5,
    )

    # Page 2
    p2 = doc.new_page(width=page_w, height=page_h)
    p2.insert_text((42, 32), "Journal of Synthetic Catalysis | Vol. 18 (2024)", fontsize=8)
    p2.insert_text((275, 815), "Page 2", fontsize=8)
    p2.insert_textbox(
        pymupdf.Rect(42, 70, 285, 360),
        "In an observational cross-sectional synthesis log of 90 historical catalyst batches, higher calcination humidity was associated with larger particle dispersion variance (r = 0.64, p < 0.001).",
        fontsize=9.5,
    )
    p2.insert_textbox(
        pymupdf.Rect(310, 70, 553, 360),
        "3. Discussion\n\n"
        "We hypothesize that oxygen vacancy anchoring might prevent Pt dimer formation over 10,000 h, although this remains to be tested directly.",
        fontsize=9.5,
    )

    # Page 3 (ensures >=3 pages so repeating header/footer detector triggers cleanly!)
    p3 = doc.new_page(width=page_w, height=page_h)
    p3.insert_text((42, 32), "Journal of Synthetic Catalysis | Vol. 18 (2024)", fontsize=8)
    p3.insert_text((275, 815), "Page 3", fontsize=8)
    p3.insert_textbox(
        pymupdf.Rect(42, 70, 553, 240),
        "4. Conclusions\n\n"
        "Single-atom Pt/CeO2 improves low-temperature CO oxidation durability while remaining insensitive to 5% water vapor at 120 C.",
        fontsize=9.5,
    )

    doc.save(str(pdf_path))
    doc.close()


def create_scanned_image_only_pdf(pdf_path: Path) -> None:
    """Generate a real image-only PDF with zero text layer."""
    import pymupdf  # type: ignore
    from PIL import Image, ImageDraw  # type: ignore

    img = Image.new("RGB", (600, 800), color=(245, 245, 245))
    draw = ImageDraw.Draw(img)
    draw.rectangle([40, 40, 560, 120], outline=(80, 80, 80), width=2)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    png_bytes = buf.getvalue()

    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    page.insert_image(pymupdf.Rect(40, 40, 555, 800), stream=png_bytes)
    doc.save(str(pdf_path))
    doc.close()


def test_pdf_pipeline_and_fault_injection() -> None:
    print("[TEST 1-3] Two-column PDF prepare + 7-defect fault injection + clean export + determinism")
    with tempfile.TemporaryDirectory() as td:
        td_path = Path(td)
        inp, wrk, out = td_path / "input", td_path / "work", td_path / "output"
        inp.mkdir()
        wrk.mkdir()
        out.mkdir()

        pdf_file = inp / "catalyst_paper.pdf"
        create_two_column_pdf(pdf_file)

        case_json = {
            "case_id": "test_pdf_2col_01",
            "files": ["catalyst_paper.pdf"],
            "output_contract": {
                "custom_harbor_tag": "preserve_me_v1",
                "required_fields": ["case_id", "status", "summary", "nanopublications", "sources", "uncertainty", "change_records", "answer"],
            },
        }
        (inp / "case.json").write_text(json.dumps(case_json, indent=2), encoding="utf-8")
        (inp / "task.md").write_text("Extract atomic Nanopublications from catalyst_paper.pdf.", encoding="utf-8")

        # 1. Run Turn-1 prepare
        run_cli(["prepare", "--input-dir", str(inp), "--work-dir", str(wrk), "--output-dir", str(out)], expect_rc=0)

        # Verify early partial checkpoint preserves case_id & output_contract fields
        early_res = json.loads((out / "result.json").read_text(encoding="utf-8"))
        assert early_res["case_id"] == "test_pdf_2col_01"
        assert early_res["status"] == "partial"
        assert early_res["custom_harbor_tag"] == "preserve_me_v1"
        assert "output_contract" in early_res

        # Verify 2-column extraction order & header/footer stripping
        src_idx = json.loads((wrk / "source_index.json").read_text(encoding="utf-8"))
        doc01 = src_idx["documents"][0]
        assert doc01["extraction"]["extraction_status"] == "ok"
        assert doc01["provenance"]["identifier"] == "doi:10.5555/synth.cat.2024.0881"
        assert doc01["provenance"]["year"] == 2024
        assert doc01["provenance"]["license"] == "CC-BY-4.0"

        all_paras = doc01["paragraphs"]
        joined_text = "\n".join(p["text"] for p in all_paras)
        assert "Journal of Synthetic Catalysis | Vol. 18 (2024)" not in joined_text, "Running header was not stripped!"
        assert joined_text.index("ALPHA_LEFT_FIRST") < joined_text.index("BETA_RIGHT_SECOND"), "2-column reading order failed!"

        # Locate exact paragraphs for fault injection & clean testing
        def find_para(needle: str) -> Dict[str, Any]:
            for p in all_paras:
                if needle in p["text"]:
                    return p
            raise AssertionError(f"Could not find paragraph containing: {needle}")

        p_abs = find_para("Randomized catalytic testing shows Pt/CeO2 increases CO conversion by 42%")
        p_res1 = find_para("In controlled catalytic flow-reactor testing")
        p_res2 = find_para("adding 5% water vapor at 120 C had no significant effect")
        p_intro = find_para("Smith et al. (2021)")
        p_obs = find_para("observational cross-sectional synthesis log")
        prov_good = doc01["provenance"]

        # 2. FAULT INJECTION: Inject ALL 7+ distinct defect classes!
        faulty_draft = {
            "schema_version": "1.0.0",
            "case_id": "test_pdf_2col_01",
            "provenance_registry": {"doc01": prov_good},
            "nanopublications": [
                # Defect 1: Multi-sentence paragraph dump (>80% of multi-sentence paragraph)
                {
                    "assertion_id": "BAD_01_DUMP",
                    "assertion": {
                        "assertion_text": p_res1["text"],
                        "subject": "single-atom Pt/CeO2",
                        "predicate": "increases",
                        "object": "CO conversion",
                        "polarity": "positive",
                        "conditions_and_scope": "120 C",
                        "quantitative_values": [],
                    },
                    "evidence": {
                        "doc_id": "doc01",
                        "section_id": p_res1["section_id"],
                        "page": p_res1["page"],
                        "paragraph_id": p_res1["paragraph_id"],
                        "evidence_span": p_res1["text"],
                        "evidence_type": "direct_evidence",
                        "confidence": "high",
                        "confidence_rationale": "Controlled flow reactor testing with n = 24 runs.",
                    },
                    "provenance": prov_good,
                },
                # Defect 2: Unknown non-vocabulary predicate
                {
                    "assertion_id": "BAD_02_PRED",
                    "assertion": {
                        "assertion_text": "Single-atom Pt/CeO2 magically boosts CO conversion by 42% at 120 C.",
                        "subject": "single-atom Pt/CeO2",
                        "predicate": "magically_boosts",
                        "object": "CO conversion",
                        "polarity": "positive",
                        "conditions_and_scope": "120 C",
                        "quantitative_values": [],
                    },
                    "evidence": {
                        "doc_id": "doc01",
                        "section_id": p_res1["section_id"],
                        "page": p_res1["page"],
                        "paragraph_id": p_res1["paragraph_id"],
                        "figure_id": "Figure 2",
                        "evidence_span": "In controlled catalytic flow-reactor testing (n = 24 runs), single-atom Pt/CeO2 increased CO conversion by 42% relative to Pt/Al2O3 at 120 C (p < 0.001, Figure 2).",
                        "evidence_type": "direct_evidence",
                        "confidence": "high",
                        "confidence_rationale": "Controlled flow reactor testing with n = 24 runs.",
                    },
                    "provenance": prov_good,
                },
                # Defect 3: Causal over-claim from observational correlation
                {
                    "assertion_id": "BAD_03_CAUSAL",
                    "assertion": {
                        "assertion_text": "Higher calcination humidity causes larger particle dispersion variance (r = 0.64).",
                        "subject": "calcination humidity",
                        "predicate": "causes",
                        "object": "larger particle dispersion variance",
                        "polarity": "positive",
                        "conditions_and_scope": "90 historical catalyst batches",
                        "quantitative_values": [{"metric": "r", "value": "0.64"}],
                    },
                    "evidence": {
                        "doc_id": "doc01",
                        "section_id": p_obs["section_id"],
                        "page": p_obs["page"],
                        "paragraph_id": p_obs["paragraph_id"],
                        "evidence_span": p_obs["text"],
                        "evidence_type": "direct_evidence",
                        "confidence": "medium",
                        "confidence_rationale": "Observational correlation across 90 historical batches.",
                    },
                    "provenance": prov_good,
                },
                # Defect 4a: Fabricated paragraph_id
                {
                    "assertion_id": "BAD_04A_PARA",
                    "assertion": {
                        "assertion_text": "Pt/CeO2 reduces activation energy from 74 kJ/mol to 46 kJ/mol.",
                        "subject": "Pt/CeO2",
                        "predicate": "decreases",
                        "object": "activation energy",
                        "polarity": "positive",
                        "conditions_and_scope": "CO oxidation",
                        "quantitative_values": [],
                    },
                    "evidence": {
                        "doc_id": "doc01",
                        "section_id": p_res1["section_id"],
                        "page": 1,
                        "paragraph_id": "doc01_p999",
                        "evidence_span": "Simultaneously, Pt/CeO2 reduced activation energy from 74 kJ/mol to 46 kJ/mol.",
                        "evidence_type": "direct_evidence",
                        "confidence": "high",
                        "confidence_rationale": "Activation energy measurement from flow reactor.",
                    },
                    "provenance": prov_good,
                },
                # Defect 4b: Real paragraph_id but paraphrased/ungrounded evidence_span
                {
                    "assertion_id": "BAD_04B_SPAN",
                    "assertion": {
                        "assertion_text": "Pt/CeO2 lowers activation energy to 46 kJ/mol.",
                        "subject": "Pt/CeO2",
                        "predicate": "decreases",
                        "object": "activation energy",
                        "polarity": "positive",
                        "conditions_and_scope": "CO oxidation",
                        "quantitative_values": [],
                    },
                    "evidence": {
                        "doc_id": "doc01",
                        "section_id": p_res1["section_id"],
                        "page": p_res1["page"],
                        "paragraph_id": p_res1["paragraph_id"],
                        "evidence_span": "Fabricated quote claiming activation energy dropped dramatically to 46 kJ/mol.",
                        "evidence_type": "direct_evidence",
                        "confidence": "high",
                        "confidence_rationale": "Activation energy measurement from flow reactor.",
                    },
                    "provenance": prov_good,
                },
                # Defect 5: Numeric conflict (82% in assertion vs 42% in verbatim evidence)
                {
                    "assertion_id": "BAD_05_NUMERIC",
                    "assertion": {
                        "assertion_text": "Single-atom Pt/CeO2 increases CO conversion by 82% relative to Pt/Al2O3 at 120 C.",
                        "subject": "single-atom Pt/CeO2",
                        "predicate": "increases",
                        "object": "CO conversion",
                        "polarity": "positive",
                        "conditions_and_scope": "120 C flow reactor",
                        "quantitative_values": [{"metric": "CO conversion gain", "value": "82%"}],
                    },
                    "evidence": {
                        "doc_id": "doc01",
                        "section_id": p_res1["section_id"],
                        "page": p_res1["page"],
                        "paragraph_id": p_res1["paragraph_id"],
                        "figure_id": "Figure 2",
                        "evidence_span": "In controlled catalytic flow-reactor testing (n = 24 runs), single-atom Pt/CeO2 increased CO conversion by 42% relative to Pt/Al2O3 at 120 C (p < 0.001, Figure 2).",
                        "evidence_type": "direct_evidence",
                        "confidence": "high",
                        "confidence_rationale": "Controlled catalytic testing in Figure 2.",
                    },
                    "provenance": prov_good,
                },
                # Defect 6: Exact duplicate pair (Abstract + Results)
                {
                    "assertion_id": "BAD_06A_DUP_ABS",
                    "assertion": {
                        "assertion_text": "Single-atom Pt/CeO2 increases CO conversion by 42% at 120 C.",
                        "subject": "single-atom Pt/CeO2",
                        "predicate": "increases",
                        "object": "CO conversion",
                        "polarity": "positive",
                        "conditions_and_scope": "120 C relative to Pt/Al2O3",
                        "quantitative_values": [{"metric": "CO conversion gain", "value": "42%"}],
                    },
                    "evidence": {
                        "doc_id": "doc01",
                        "section_id": p_abs["section_id"],
                        "page": p_abs["page"],
                        "paragraph_id": p_abs["paragraph_id"],
                        "evidence_span": "Randomized catalytic testing shows Pt/CeO2 increases CO conversion by 42% at 120 C compared with nanoparticle Pt/Al2O3.",
                        "evidence_type": "direct_evidence",
                        "confidence": "high",
                        "confidence_rationale": "Stated in Abstract.",
                    },
                    "provenance": prov_good,
                },
                {
                    "assertion_id": "BAD_06B_DUP_RES",
                    "assertion": {
                        "assertion_text": "Single-atom Pt/CeO2 increases CO conversion by 42% at 120 C.",
                        "subject": "single-atom Pt/CeO2",
                        "predicate": "increases",
                        "object": "CO conversion",
                        "polarity": "positive",
                        "conditions_and_scope": "120 C relative to Pt/Al2O3",
                        "quantitative_values": [{"metric": "CO conversion gain", "value": "42%"}],
                    },
                    "evidence": {
                        "doc_id": "doc01",
                        "section_id": p_res1["section_id"],
                        "page": p_res1["page"],
                        "paragraph_id": p_res1["paragraph_id"],
                        "figure_id": "Figure 2",
                        "evidence_span": "In controlled catalytic flow-reactor testing (n = 24 runs), single-atom Pt/CeO2 increased CO conversion by 42% relative to Pt/Al2O3 at 120 C (p < 0.001, Figure 2).",
                        "evidence_type": "direct_evidence",
                        "confidence": "high",
                        "confidence_rationale": "Controlled catalytic testing in Results with n = 24 runs.",
                    },
                    "provenance": prov_good,
                },
                # Defect 7: Missing provenance fields (empty strings) + fabricated DOI
                {
                    "assertion_id": "BAD_07_PROV",
                    "assertion": {
                        "assertion_text": "Single-atom Pt/CeO2 maintains stable activity for 1,250 h under dry nitrogen aging at 250 C.",
                        "subject": "single-atom Pt/CeO2",
                        "predicate": "measured_as",
                        "object": "1,250 h stable activity",
                        "polarity": "positive",
                        "conditions_and_scope": "Dry nitrogen aging at 250 C",
                        "quantitative_values": [{"metric": "stable duration", "value": "1250", "unit": "h"}],
                    },
                    "evidence": {
                        "doc_id": "doc01",
                        "section_id": p_res2["section_id"],
                        "page": p_res2["page"],
                        "paragraph_id": p_res2["paragraph_id"],
                        "evidence_span": "Under dry nitrogen aging at 250 C, single-atom Pt/CeO2 maintained stable activity for 1,250 h without sintering.",
                        "evidence_type": "direct_evidence",
                        "confidence": "high",
                        "confidence_rationale": "Direct long-term thermal aging experiment.",
                    },
                    "provenance": {
                        "doc_id": "doc01",
                        "title": "",
                        "authors": [],
                        "year": 2024,
                        "identifier": "doi:10.9999/fabricated.hallucinated.doi",
                        "version": "",
                        "source_locator": "catalyst_paper.pdf",
                        "license": "",
                    },
                },
                # Bonus Defect 8: Cited prior work misclassified as direct_evidence
                {
                    "assertion_id": "BAD_08_CITED",
                    "assertion": {
                        "assertion_text": "Conventional Pt nanoparticles exhibit rapid sintering above 200 C.",
                        "subject": "conventional Pt nanoparticles",
                        "predicate": "exhibits_property",
                        "object": "rapid sintering above 200 C",
                        "polarity": "negative",
                        "conditions_and_scope": "Above 200 C",
                        "quantitative_values": [],
                    },
                    "evidence": {
                        "doc_id": "doc01",
                        "section_id": p_intro["section_id"],
                        "page": p_intro["page"],
                        "paragraph_id": p_intro["paragraph_id"],
                        "evidence_span": "Previous studies by Smith et al. (2021) reported that conventional Pt nanoparticles suffer rapid sintering above 200 C [1].",
                        "evidence_type": "direct_evidence",
                        "confidence": "high",
                        "confidence_rationale": "Reported in Introduction.",
                    },
                    "provenance": prov_good,
                },
                # Bonus Defect 9: Polarity flip on null result
                {
                    "assertion_id": "BAD_09_NULL_FLIP",
                    "assertion": {
                        "assertion_text": "Adding 5% water vapor increases CO conversion rate at 120 C.",
                        "subject": "5% water vapor addition",
                        "predicate": "increases",
                        "object": "CO conversion rate",
                        "polarity": "positive",
                        "conditions_and_scope": "120 C compared with dry feed",
                        "quantitative_values": [],
                    },
                    "evidence": {
                        "doc_id": "doc01",
                        "section_id": p_res2["section_id"],
                        "page": p_res2["page"],
                        "paragraph_id": p_res2["paragraph_id"],
                        "evidence_span": "However, adding 5% water vapor at 120 C had no significant effect on CO conversion rate compared with dry feed (p = 0.74, n = 12 runs).",
                        "evidence_type": "direct_evidence",
                        "confidence": "high",
                        "confidence_rationale": "Controlled moisture test with n = 12 runs.",
                    },
                    "provenance": prov_good,
                },
            ],
            "uncertainty": [],
            "change_records": [],
        }
        (wrk / "nanopubs_draft.json").write_text(json.dumps(faulty_draft, indent=2), encoding="utf-8")

        # Assert strict audit exits 1 and catches EVERY injected defect class!
        run_cli(["audit", "--work-dir", str(wrk), "--strict"], expect_rc=1)
        audit_rep = json.loads((wrk / "audit_report.json").read_text(encoding="utf-8"))
        assert audit_rep["passed"] is False
        found_codes = {f["code"] for f in audit_rep["findings"]}
        expected_codes = {
            "ATOM_MULTI_SENTENCE",
            "ATOM_PARAGRAPH_DUMP",
            "PRED_UNKNOWN_VOCABULARY",
            "PRED_CAUSAL_UPGRADE",
            "EVID_PARAGRAPH_NOT_FOUND",
            "EVID_SPAN_NOT_GROUNDED",
            "EVID_NUMERIC_CONFLICT",
            "DUP_EXACT",
            "PROV_MISSING_FIELD",
            "PROV_FABRICATED_METADATA",
            "TYPE_CITED_WORK_AS_DIRECT",
            "PRED_POLARITY_CONFLICT",
        }
        missing = expected_codes - found_codes
        assert not missing, f"Auditor missed defect code(s): {missing}. Found: {sorted(found_codes)}"
        print(f"  [PASS] Fault injection caught all {len(expected_codes)} distinct defect codes!")

        # Assert export refuses dirty draft when --allow-partial is NOT set
        run_cli(["export", "--work-dir", str(wrk), "--output-dir", str(out)], expect_rc=1)

        # Verify dedupe helper collapses BAD_06A_DUP_ABS into BAD_06B_DUP_RES (Results beats Abstract!)
        run_cli(["dedupe", "--work-dir", str(wrk)], expect_rc=0)
        deduped = json.loads((wrk / "nanopubs_draft.json").read_text(encoding="utf-8"))
        deduped_ids = [n["assertion_id"] for n in deduped["nanopublications"]]
        assert "BAD_06B_DUP_RES" in deduped_ids and "BAD_06A_DUP_ABS" not in deduped_ids
        keeper = [n for n in deduped["nanopublications"] if n["assertion_id"] == "BAD_06B_DUP_RES"][0]
        assert "BAD_06A_DUP_ABS" in keeper.get("merge_history", [])
        print("  [PASS] Deterministic dedupe preserved Results record over Abstract duplicate!")

        # 3. Clean grounded Nanopublications -> strict audit (exit 0) -> full export + determinism
        clean_draft = {
            "schema_version": "1.0.0",
            "case_id": "test_pdf_2col_01",
            "provenance_registry": {"doc01": prov_good},
            "nanopublications": [
                {
                    "assertion_id": "C001",
                    "assertion": {
                        "assertion_text": "Single-atom Pt/CeO2 increases CO conversion by 42% relative to Pt/Al2O3 at 120 C.",
                        "subject": "single-atom Pt/CeO2",
                        "predicate": "increases",
                        "object": "CO conversion relative to Pt/Al2O3",
                        "polarity": "positive",
                        "conditions_and_scope": "Controlled catalytic flow-reactor testing at 120 C (n = 24 runs)",
                        "quantitative_values": [{"metric": "CO conversion increase", "value": "42%", "p_value": "p < 0.001", "sample_size": "n = 24 runs"}],
                    },
                    "evidence": {
                        "doc_id": "doc01",
                        "section_id": p_res1["section_id"],
                        "section_title": p_res1["section_title"],
                        "page": p_res1["page"],
                        "paragraph_id": p_res1["paragraph_id"],
                        "figure_id": "Figure 2",
                        "table_id": None,
                        "equation_id": None,
                        "evidence_span": "In controlled catalytic flow-reactor testing (n = 24 runs), single-atom Pt/CeO2 increased CO conversion by 42% relative to Pt/Al2O3 at 120 C (p < 0.001, Figure 2).",
                        "evidence_type": "direct_evidence",
                        "confidence": "high",
                        "confidence_rationale": "Direct controlled flow-reactor comparison (n = 24, p < 0.001) anchored to Figure 2.",
                    },
                    "provenance": prov_good,
                    "merge_history": ["ABSTRACT_CO_CONVERSION"],
                },
                {
                    "assertion_id": "C002",
                    "assertion": {
                        "assertion_text": "Single-atom Pt/CeO2 decreases CO oxidation activation energy from 74 kJ/mol to 46 kJ/mol.",
                        "subject": "single-atom Pt/CeO2",
                        "predicate": "decreases",
                        "object": "CO oxidation activation energy",
                        "polarity": "positive",
                        "conditions_and_scope": "Controlled catalytic flow-reactor testing",
                        "quantitative_values": [{"metric": "activation energy", "value": "46", "unit": "kJ/mol", "comparator_or_baseline": "74 kJ/mol"}],
                    },
                    "evidence": {
                        "doc_id": "doc01",
                        "section_id": p_res1["section_id"],
                        "section_title": p_res1["section_title"],
                        "page": p_res1["page"],
                        "paragraph_id": p_res1["paragraph_id"],
                        "evidence_span": "Simultaneously, Pt/CeO2 reduced activation energy from 74 kJ/mol to 46 kJ/mol.",
                        "evidence_type": "direct_evidence",
                        "confidence": "high",
                        "confidence_rationale": "Direct kinetic activation-energy measurement in Results.",
                    },
                    "provenance": prov_good,
                },
                {
                    "assertion_id": "C003",
                    "assertion": {
                        "assertion_text": "Adding 5% water vapor at 120 C has no significant effect on CO conversion rate over Pt/CeO2.",
                        "subject": "5% water vapor addition",
                        "predicate": "has_no_significant_effect_on",
                        "object": "CO conversion rate",
                        "polarity": "null_no_effect",
                        "conditions_and_scope": "120 C compared with dry feed (n = 12 runs)",
                        "quantitative_values": [{"metric": "CO conversion comparison", "value": "no significant effect", "p_value": "p = 0.74", "sample_size": "n = 12 runs"}],
                    },
                    "evidence": {
                        "doc_id": "doc01",
                        "section_id": p_res2["section_id"],
                        "section_title": p_res2["section_title"],
                        "page": p_res2["page"],
                        "paragraph_id": p_res2["paragraph_id"],
                        "evidence_span": "However, adding 5% water vapor at 120 C had no significant effect on CO conversion rate compared with dry feed (p = 0.74, n = 12 runs).",
                        "evidence_type": "direct_evidence",
                        "confidence": "high",
                        "confidence_rationale": "Direct controlled null moisture test (p = 0.74, n = 12).",
                    },
                    "provenance": prov_good,
                },
                {
                    "assertion_id": "C004",
                    "assertion": {
                        "assertion_text": "Higher calcination humidity is associated with larger particle dispersion variance (r = 0.64).",
                        "subject": "calcination humidity",
                        "predicate": "associated_with",
                        "object": "larger particle dispersion variance",
                        "polarity": "positive",
                        "conditions_and_scope": "Observational cross-sectional synthesis log of 90 historical batches",
                        "quantitative_values": [{"metric": "correlation r", "value": "0.64", "p_value": "p < 0.001", "sample_size": "90 batches"}],
                    },
                    "evidence": {
                        "doc_id": "doc01",
                        "section_id": p_obs["section_id"],
                        "section_title": p_obs["section_title"],
                        "page": p_obs["page"],
                        "paragraph_id": p_obs["paragraph_id"],
                        "evidence_span": p_obs["text"],
                        "evidence_type": "direct_evidence",
                        "confidence": "medium",
                        "confidence_rationale": "Observational correlation (r = 0.64, n = 90); associative predicate prevents causal over-claiming.",
                    },
                    "provenance": prov_good,
                },
            ],
            "uncertainty": [],
            "change_records": [
                {"action": "repair_audit_defects", "target": "C001-C004", "reason": "Repaired injected defects and verified grounding."}
            ],
        }
        (wrk / "nanopubs_draft.json").write_text(json.dumps(clean_draft, indent=2), encoding="utf-8")

        run_cli(["audit", "--work-dir", str(wrk), "--strict"], expect_rc=0)
        run_cli(["export", "--work-dir", str(wrk), "--output-dir", str(out)], expect_rc=0)

        # Verify all exported formats
        trig_text = (out / "nanopubs.trig").read_text(encoding="utf-8")
        trig_errs = export_nanopubs.validate_trig_syntax(trig_text, expected_nanopub_count=4)
        assert not trig_errs, f"TriG validation errors: {trig_errs}"
        assert '^^xsd:integer' in trig_text, "PDF integer page literal missing in TriG!"
        assert '"2024"^^xsd:gYear' in trig_text

        jsonld = json.loads((out / "nanopubs.jsonld").read_text(encoding="utf-8"))
        assert len(jsonld["@graph"]) == 4
        assert "@context" in jsonld

        jsonl_lines = [json.loads(ln) for ln in (out / "nanopubs.jsonl").read_text(encoding="utf-8").splitlines() if ln.strip()]
        assert len(jsonl_lines) == 4

        csv_rows = list(csv.DictReader(io.StringIO((out / "nanopubs_table.csv").read_text(encoding="utf-8-sig"))))
        assert len(csv_rows) == 4
        assert csv_rows[0]["page"] == "1"

        md_text = (out / "nanopubs_report.md").read_text(encoding="utf-8")
        assert "C001" in md_text and "urn:nanopub:sha256:" in md_text

        final_res = json.loads((out / "result.json").read_text(encoding="utf-8"))
        assert final_res["status"] == "completed"
        assert final_res["case_id"] == "test_pdf_2col_01"
        assert final_res["custom_harbor_tag"] == "preserve_me_v1"
        assert final_res["answer"]  # preserved contract required_field auto-populated!
        ids_run1 = [n["nanopub_id"] for n in final_res["nanopublications"]]

        # Re-run export to confirm deterministic Trusty SHA-256 nanopub_id!
        run_cli(["export", "--work-dir", str(wrk), "--output-dir", str(out)], expect_rc=0)
        ids_run2 = [n["nanopub_id"] for n in json.loads((out / "result.json").read_text(encoding="utf-8"))["nanopublications"]]
        assert ids_run1 == ids_run2, "Trusty SHA-256 nanopub_ids are not deterministic!"
        print("  [PASS] Clean audit, 5-format export, output_contract preservation, and deterministic URIs verified!")


def test_scanned_pdf_edge_case() -> None:
    print("[TEST 4] Scanned image-only PDF graceful degradation")
    with tempfile.TemporaryDirectory() as td:
        td_path = Path(td)
        inp, wrk, out = td_path / "input", td_path / "work", td_path / "output"
        inp.mkdir(); wrk.mkdir(); out.mkdir()

        create_scanned_image_only_pdf(inp / "scanned_only.pdf")
        (inp / "case.json").write_text(json.dumps({"case_id": "test_scanned_01"}), encoding="utf-8")
        (inp / "task.md").write_text("Extract assertions from scanned_only.pdf.", encoding="utf-8")

        run_cli(["prepare", "--input-dir", str(inp), "--work-dir", str(wrk), "--output-dir", str(out)], expect_rc=0)
        src_idx = json.loads((wrk / "source_index.json").read_text(encoding="utf-8"))
        assert src_idx["documents"][0]["extraction"]["extraction_status"] == "scanned_or_image_only"

        run_cli(["export", "--work-dir", str(wrk), "--output-dir", str(out), "--allow-partial"], expect_rc=0)
        res = json.loads((out / "result.json").read_text(encoding="utf-8"))
        assert res["status"] == "unverifiable"
        assert len(res["nanopublications"]) == 0
        assert any(u["category"] == "scanned_or_image_only" for u in res["uncertainty"])
        print("  [PASS] Scanned PDF detected and handled honestly with status='unverifiable'!")


def test_jats_xml_and_missing_metadata_json() -> None:
    print("[TEST 5] JATS XML + unstructured JSON missing metadata ('not_reported') + unpaginated page guard")
    with tempfile.TemporaryDirectory() as td:
        td_path = Path(td)
        inp, wrk, out = td_path / "input", td_path / "work", td_path / "output"
        inp.mkdir(); wrk.mkdir(); out.mkdir()

        jats_xml = """<?xml version="1.0" encoding="UTF-8"?>
<article>
  <front>
    <article-meta>
      <article-id pub-id-type="doi">10.5555/jats.demo.2023.101</article-id>
      <title-group><article-title>Crispr Knockdown of Kinase Z Suppresses Tumor Proliferation</article-title></title-group>
      <contrib-group>
        <contrib contrib-type="author"><name><surname>Patel</surname><given-names>Maya</given-names></name></contrib>
      </contrib-group>
      <pub-date><year>2023</year></pub-date>
      <permissions><license>CC-BY-4.0</license></permissions>
    </article-meta>
  </front>
  <body>
    <sec>
      <title>Results</title>
      <p>CRISPR knockdown of Kinase Z inhibited tumor cell proliferation by 58% in xenograft assays (p &lt; 0.001, n = 16 mice).</p>
    </sec>
  </body>
</article>
"""
        (inp / "paper_jats.xml").write_text(jats_xml, encoding="utf-8")
        (inp / "anonymous_note.json").write_text(
            json.dumps({"text": "Pilot assay yielded 31% solubility gain at 25 C."}), encoding="utf-8"
        )
        (inp / "case.json").write_text(json.dumps({"case_id": "test_jats_json_01"}), encoding="utf-8")

        run_cli(["prepare", "--input-dir", str(inp), "--work-dir", str(wrk), "--output-dir", str(out)], expect_rc=0)
        src_idx = json.loads((wrk / "source_index.json").read_text(encoding="utf-8"))
        by_loc = {d["source_locator"]: d for d in src_idx["documents"]}

        jats_doc = by_loc["paper_jats.xml"]
        assert jats_doc["provenance"]["identifier"] == "doi:10.5555/jats.demo.2023.101"
        assert jats_doc["provenance"]["year"] == 2023
        assert jats_doc["provenance"]["authors"] == ["Maya Patel"]
        assert jats_doc["paragraphs"][0]["page"] is None

        anon_doc = by_loc["anonymous_note.json"]
        assert anon_doc["provenance"]["identifier"] == "not_reported"
        assert anon_doc["provenance"]["authors"] == "not_reported"
        assert anon_doc["provenance"]["year"] == "not_reported"
        assert anon_doc["provenance"]["license"] == "not_reported"

        # Verify fabricated page number on unpaginated JATS XML triggers EVID_PAGE_MISMATCH!
        p0 = jats_doc["paragraphs"][0]
        bad_page_draft = {
            "schema_version": "1.0.0",
            "case_id": "test_jats_json_01",
            "provenance_registry": {jats_doc["doc_id"]: jats_doc["provenance"]},
            "nanopublications": [
                {
                    "assertion_id": "J001",
                    "assertion": {
                        "assertion_text": "CRISPR knockdown of Kinase Z inhibits tumor cell proliferation by 58% in xenograft assays.",
                        "subject": "CRISPR knockdown of Kinase Z",
                        "predicate": "inhibits",
                        "object": "tumor cell proliferation",
                        "polarity": "positive",
                        "conditions_and_scope": "Xenograft assays (n = 16 mice)",
                        "quantitative_values": [{"metric": "proliferation inhibition", "value": "58%", "p_value": "p < 0.001"}],
                    },
                    "evidence": {
                        "doc_id": jats_doc["doc_id"],
                        "section_id": p0["section_id"],
                        "page": 1,  # FABRICATED page for unpaginated XML!
                        "paragraph_id": p0["paragraph_id"],
                        "evidence_span": p0["text"],
                        "evidence_type": "direct_evidence",
                        "confidence": "high",
                        "confidence_rationale": "Direct CRISPR knockdown xenograft experiment.",
                    },
                    "provenance": jats_doc["provenance"],
                }
            ],
            "uncertainty": [],
            "change_records": [],
        }
        (wrk / "nanopubs_draft.json").write_text(json.dumps(bad_page_draft, indent=2), encoding="utf-8")
        run_cli(["audit", "--work-dir", str(wrk), "--strict"], expect_rc=1)
        rep = json.loads((wrk / "audit_report.json").read_text(encoding="utf-8"))
        assert any(f["code"] == "EVID_PAGE_MISMATCH" for f in rep["findings"])
        print("  [PASS] JATS XML metadata, anonymous 'not_reported' honesty, and unpaginated page guard verified!")


def test_bundled_20_examples() -> None:
    print("[TEST 6] Bundled 20 synthetic Nanopublication examples integrity check")
    ex_dir = SUBMISSION_DIR / "examples"
    with tempfile.TemporaryDirectory() as td:
        td_path = Path(td)
        inp, wrk, out = td_path / "in", td_path / "work", td_path / "out"
        inp.mkdir(); wrk.mkdir(); out.mkdir()
        shutil.copy(ex_dir / "example_case.json", inp / "case.json")
        shutil.copy(ex_dir / "example_task.md", inp / "task.md")
        shutil.copy(ex_dir / "example_source.md", inp / "example_source.md")
        run_cli(["prepare", "--input-dir", str(inp), "--work-dir", str(wrk), "--output-dir", str(out)], expect_rc=0)
        shutil.copy(ex_dir / "example_nanopubs_20.json", wrk / "nanopubs_draft.json")
        run_cli(["audit", "--work-dir", str(wrk), "--strict"], expect_rc=0)
        rep = json.loads((wrk / "audit_report.json").read_text(encoding="utf-8"))
        assert rep["summary"]["total_nanopubs"] == 20
        assert rep["summary"]["error_count"] == 0
        assert rep["summary"]["warning_count"] == 0

    trig_errs = export_nanopubs.validate_trig_syntax(
        (ex_dir / "example_nanopubs_trig.txt").read_text(encoding="utf-8"), expected_nanopub_count=20
    )
    assert not trig_errs, f"Bundled example_nanopubs_trig.txt invalid: {trig_errs}"
    json.loads((ex_dir / "example_nanopubs_jsonld.json").read_text(encoding="utf-8"))
    print("  [PASS] All 20 bundled synthetic examples pass strict audit (0 errors, 0 warnings) & TriG validation!")


def test_harbor_compliance() -> Dict[str, Any]:
    print("[TEST 7] Strict Harbor submission/ compliance audit")
    files: List[Path] = []
    total_bytes = 0
    max_file_bytes = 0
    forbidden_patterns = [
        re.compile(r"d:\\GAME", re.IGNORECASE),
        re.compile(r"d:/GAME", re.IGNORECASE),
        re.compile(r"C:\\Users", re.IGNORECASE),
        re.compile(r"/app/submission", re.IGNORECASE),
    ]

    for root, dirs, filenames in os.walk(SUBMISSION_DIR):
        assert "__pycache__" not in dirs, f"Found forbidden __pycache__ under {root}"
        for d in dirs:
            dp = Path(root) / d
            assert not dp.is_symlink(), f"Forbidden symlink directory: {dp}"
        for fn in filenames:
            fp = Path(root) / fn
            assert not fp.is_symlink(), f"Forbidden symlink file: {fp}"
            assert not fn.endswith(".pyc"), f"Forbidden bytecode file: {fp}"
            raw = fp.read_bytes()
            assert b"\x00" not in raw, f"Binary NUL byte detected in {fp}"
            try:
                text = raw.decode("utf-8")
            except UnicodeDecodeError as exc:
                raise AssertionError(f"Non-UTF-8 file in submission: {fp}: {exc}") from exc
            sz = len(raw)
            assert sz <= 500 * 1024, f"File exceeds 500 KB limit: {fp} ({sz} bytes)"
            total_bytes += sz
            max_file_bytes = max(max_file_bytes, sz)
            for pat in forbidden_patterns:
                if pat.search(text):
                    raise AssertionError(f"Forbidden hardcoded local/submission path ({pat.pattern}) found in {fp}")
            files.append(fp)

    assert len(files) <= 50, f"Too many files in submission/: {len(files)} > 50"
    assert total_bytes <= 2 * 1024 * 1024, f"Submission exceeds 2 MB limit: {total_bytes} bytes"

    # Validate SKILL.md YAML frontmatter
    skill_md = (SUBMISSION_DIR / "SKILL.md").read_text(encoding="utf-8")
    fm = re.match(r"^---\s*\r?\n(.*?)\r?\n---\s*\r?\n", skill_md, re.DOTALL)
    assert fm, "SKILL.md missing valid YAML frontmatter!"
    fm_body = fm.group(1)
    assert re.search(r"^name:\s*nanopublication-builder\s*$", fm_body, re.MULTILINE), "SKILL.md frontmatter missing name!"
    assert re.search(r"^description:\s*\S+", fm_body, re.MULTILINE), "SKILL.md frontmatter missing description!"

    # Validate GITHUB_URL.txt presence
    assert (SUBMISSION_DIR / "GITHUB_URL.txt").is_file(), "Missing GITHUB_URL.txt!"

    # Validate all files use Harbor-supported extensions & JSON files parse cleanly
    allowed_exts = {".md", ".py", ".json", ".txt", ".yaml", ".yml", ".csv"}
    for fp in files:
        assert fp.suffix.lower() in allowed_exts, f"Unsupported Skill resource extension: {fp}"
        if fp.suffix == ".json":
            json.loads(fp.read_text(encoding="utf-8"))

    metrics = {
        "file_count": len(files),
        "total_bytes": total_bytes,
        "total_kb": round(total_bytes / 1024, 2),
        "max_file_kb": round(max_file_bytes / 1024, 2),
        "symlinks": 0,
        "pycache_count": 0,
        "utf8_valid": True,
    }
    print(f"  [PASS] Harbor compliance verified: {metrics}")
    return metrics


def main() -> int:
    test_pdf_pipeline_and_fault_injection()
    test_scanned_pdf_edge_case()
    test_jats_xml_and_missing_metadata_json()
    test_bundled_20_examples()
    metrics = test_harbor_compliance()
    print("\n=== ALL TESTS PASSED (100%) ===")
    print(json.dumps(metrics, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
