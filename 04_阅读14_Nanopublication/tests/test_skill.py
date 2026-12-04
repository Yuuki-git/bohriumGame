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

import audit_nanopubs  # noqa: E402
import case_bootstrap  # noqa: E402
import common  # noqa: E402
import export_nanopubs  # noqa: E402
import extract_source  # noqa: E402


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

    assert len(files) == 25, f"Expected exact 25 files in submission/, found {len(files)}"
    assert total_bytes <= 2 * 1024 * 1024, f"Submission exceeds 2 MB limit: {total_bytes} bytes"

    # Also verify zero __pycache__, zero .pyc, and zero symlinks anywhere under 04_阅读14_Nanopublication/
    for root, dirs, filenames in os.walk(CHALLENGE_DIR):
        assert "__pycache__" not in dirs, f"Found forbidden __pycache__ under {root}"
        for d in dirs:
            dp = Path(root) / d
            assert not dp.is_symlink(), f"Forbidden symlink directory: {dp}"
        for fn in filenames:
            fp = Path(root) / fn
            assert not fp.is_symlink(), f"Forbidden symlink file: {fp}"
            assert not fn.endswith(".pyc"), f"Forbidden bytecode file: {fp}"

    # Validate SKILL.md YAML frontmatter, size (~9-12 KB), required sections, and negative triggers
    skill_md_path = SUBMISSION_DIR / "SKILL.md"
    skill_md_bytes = skill_md_path.stat().st_size
    assert 9 * 1024 <= skill_md_bytes <= 12 * 1024, (
        f"SKILL.md size {skill_md_bytes} bytes is outside 9-12 KB target range!"
    )
    skill_md = skill_md_path.read_text(encoding="utf-8")
    fm = re.match(r"^---\s*\r?\n(.*?)\r?\n---\s*\r?\n", skill_md, re.DOTALL)
    assert fm, "SKILL.md missing valid YAML frontmatter!"
    fm_body = fm.group(1)
    assert re.search(r"^name:\s*nanopublication-builder\s*$", fm_body, re.MULTILINE), "SKILL.md frontmatter missing name!"
    assert re.search(r"^description:\s*\S+", fm_body, re.MULTILINE), "SKILL.md frontmatter missing description!"
    assert "Do NOT trigger for" in fm_body, "SKILL.md frontmatter missing negative-trigger boundaries!"
    for required_heading in (
        "## Budget & Execution Discipline (64 requests / 900s / 16384 tokens)",
        "## Workflow",
        "## Validation",
        "## Failure Modes & 900s Degradation Order",
    ):
        assert required_heading in skill_md, f"SKILL.md missing required heading: {required_heading}"
    for py_match in re.finditer(r"python3?\s+[^\n`]+", skill_md):
        snippet = skill_md[max(0, py_match.start() - 30) : py_match.end()]
        assert "PYTHONDONTWRITEBYTECODE=1 python3 -B" in snippet, f"SKILL.md python command missing -B/env: {snippet}"

    # Validate GITHUB_URL.txt presence and reading-04-v3 branch content
    gh_path = SUBMISSION_DIR / "GITHUB_URL.txt"
    assert gh_path.is_file(), "Missing GITHUB_URL.txt!"
    gh_lines = [ln.strip() for ln in gh_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    assert gh_lines[0] == "https://github.com/Yuuki-git/bohriumGame/tree/reading-04-v3/04_%E9%98%85%E8%AF%BB14_Nanopublication/submission"
    assert gh_lines[1] == "SKILL.md"

    # Validate all files use Harbor-supported extensions & JSON files parse cleanly
    allowed_exts = {".md", ".py", ".json", ".txt", ".yaml", ".yml", ".csv"}
    for fp in files:
        assert fp.suffix.lower() in allowed_exts, f"Unsupported Skill resource extension: {fp}"
        if fp.suffix == ".json":
            json.loads(fp.read_text(encoding="utf-8"))

    metrics = {
        "file_count": len(files),
        "skill_md_bytes": skill_md_bytes,
        "total_bytes": total_bytes,
        "total_kb": round(total_bytes / 1024, 2),
        "max_file_kb": round(max_file_bytes / 1024, 2),
        "symlinks": 0,
        "pycache_count": 0,
        "utf8_valid": True,
    }
    print(f"  [PASS] Harbor compliance verified: {metrics}")
    return metrics


def test_harbor_polymorphic_inputs_and_workbench() -> None:
    print("[TEST 8] Harbor corpus-manifest.json + primary/secondary material.json + rich JATS XML + inline case.json")
    with tempfile.TemporaryDirectory() as td:
        td_path = Path(td)
        inp, wrk, out = td_path / "input", td_path / "work", td_path / "output"
        inp.mkdir(); wrk.mkdir(); out.mkdir()

        # 1. corpus-manifest.json pointing to primary & secondary material JSONs + rich JATS XML
        corpus_manifest = {
            "corpus_id": "harbor_multi_01",
            "materials": [
                {
                    "source_id": "paper_primary",
                    "path": "primary-material.json",
                    "role": "primary",
                    "title": "Oral Drug X Lowers Systolic Blood Pressure in Older Adults",
                    "authors": [{"given_names": "Elena", "surname": "Vargas"}, {"full_name": "Kenji Sato"}],
                    "year": 2025,
                    "doi": "https://doi.org/10.5555/cardio.2025.001",
                    "journal": "Journal of Clinical Trials",
                    "version": "v2.0",
                    "license": "https://creativecommons.org/licenses/by/4.0/",
                },
                {
                    "source_id": "paper_secondary",
                    "path": "secondary-material.json",
                    "role": "secondary",
                    "title": "Retrospective Cohort Replication Without DOI",
                },
                {
                    "source_id": "jats_rich",
                    "path": "rich_jats.nxml",
                },
            ],
        }
        (inp / "corpus-manifest.json").write_text(json.dumps(corpus_manifest, indent=2), encoding="utf-8")

        # 2. primary-material.json with explicit JATS paragraph_id "p-1" & "p-2" (no PDF page!)
        primary_mat = {
            "source_id": "paper_primary",
            "sections": [
                {
                    "section_id": "sec-results",
                    "title": "Results",
                    "paragraphs": [
                        {
                            "paragraph_id": "p-1",
                            "text": (
                                "In this randomized controlled trial (n = 240), Drug X reduced systolic blood pressure by 8.4 mmHg "
                                "compared with placebo in patients aged >=65 years with Stage II hypertension and elevated IL-6 biomarkers "
                                "over 12 weeks (95% CI: 6.1–10.7 mmHg; p < .001)."
                            ),
                        },
                        {
                            "paragraph_id": "p-2",
                            "text": "However, a key limitation is that follow-up was restricted to 12 weeks in outpatient clinics.",
                        },
                    ],
                }
            ],
        }
        (inp / "primary-material.json").write_text(json.dumps(primary_mat, indent=2), encoding="utf-8")

        # 3. secondary-material.json ALSO using paragraph_id "p-1" (must NOT collide with paper_primary's "p-1", and must NOT leak paper_primary's DOI!)
        secondary_mat = {
            "source_id": "paper_secondary",
            "paragraphs": [
                {
                    "paragraph_id": "p-1",
                    "section": "Results",
                    "text": "In an observational registry (n = 850), baseline serum potassium was associated with arrhythmia risk (OR = 1.35, p = 0.02).",
                }
            ],
        }
        (inp / "secondary-material.json").write_text(json.dumps(secondary_mat, indent=2), encoding="utf-8")

        # 4. Rich JATS XML with <sub>/<sup>/<inline-formula><alternatives>/<table-wrap>/<floats-group> and exact XML id
        rich_jats = """<?xml version="1.0" encoding="UTF-8"?>
<article xmlns:xlink="http://www.w3.org/1999/xlink">
  <front>
    <article-meta>
      <article-id pub-id-type="doi">10.5555/jats.rich.2024.77</article-id>
      <title-group><article-title>Catalytic CO<sub>2</sub> Reduction Kinetics</article-title></title-group>
      <contrib-group>
        <contrib contrib-type="author"><string-name>Nadia Chen</string-name></contrib>
      </contrib-group>
      <pub-date pub-type="epub"><year>2024</year></pub-date>
      <permissions><license xlink:href="https://creativecommons.org/licenses/by/4.0/"><license-p>Open Access</license-p></license></permissions>
    </article-meta>
  </front>
  <body>
    <sec id="s-res">
      <title>Results</title>
      <p id="jats-p1">Electrochemical CO<sub>2</sub> reduction achieved Faradaic efficiency of 93.4% at p &lt; 10<sup>-4</sup> with rate <inline-formula><alternatives><tex-math>k = 4.2 s^-1</tex-math><mml:math xmlns:mml="http://www.w3.org/1998/Math/MathML"><mml:mi>k</mml:mi><mml:mo>=</mml:mo><mml:mn>4.2</mml:mn></mml:math></alternatives></inline-formula> (Table 1).</p>
      <table-wrap id="tab1">
        <label>Table 1</label>
        <caption><p>Catalyst efficiency benchmarks across potentials.</p></caption>
        <table>
          <thead><tr><th>Catalyst</th><th>FE (%)</th></tr></thead>
          <tbody><tr><td>Cu-Ag</td><td>93.4</td></tr></tbody>
        </table>
      </table-wrap>
    </sec>
  </body>
  <floats-group>
    <fig id="fig1">
      <label>Figure 1</label>
      <caption><p>In situ spectroscopy confirms stable Cu-Ag surface over 48 h.</p></caption>
    </fig>
  </floats-group>
</article>
"""
        (inp / "rich_jats.nxml").write_text(rich_jats, encoding="utf-8")

        # 5. Inline passage directly inside case.json (plus custom output_contract!)
        case_json = {
            "case_id": "test_harbor_poly_08",
            "source_text": "Inline pilot note: Annealing at 350 K increased film conductivity by 19% relative to untreated control (n = 8 samples).",
            "output_contract": {
                "required_fields": ["case_id", "status", "nanopublications", "sources", "uncertainty", "change_records"],
            },
        }
        (inp / "case.json").write_text(json.dumps(case_json, indent=2), encoding="utf-8")
        (inp / "task.md").write_text("Extract Nanopublications from all corpus materials.", encoding="utf-8")

        run_cli(["prepare", "--input-dir", str(inp), "--work-dir", str(wrk), "--output-dir", str(out)], expect_rc=0)

        manifest = json.loads((wrk / "manifest.json").read_text(encoding="utf-8"))
        assert "corpus-manifest.json" in manifest.get("corpus_manifests_parsed", [])
        src_idx = json.loads((wrk / "source_index.json").read_text(encoding="utf-8"))
        docs_by_id = {d["doc_id"]: d for d in src_idx["documents"]}

        # corpus-manifest.json MUST NOT appear as a raw source document!
        assert all("corpus-manifest.json" not in d["source_locator"] for d in src_idx["documents"])
        assert "paper_primary" in docs_by_id
        assert "paper_secondary" in docs_by_id
        assert "jats_rich" in docs_by_id
        assert len(src_idx["documents"]) == 4  # 3 manifest files + 1 inline case.json passage

        # Verify exact metadata isolation (zero cross-paper leakage!)
        p1_doc = docs_by_id["paper_primary"]
        p2_doc = docs_by_id["paper_secondary"]
        assert p1_doc["provenance"]["identifier"] == "doi:10.5555/cardio.2025.001"
        assert p1_doc["provenance"]["authors"] == ["Elena Vargas", "Kenji Sato"]
        assert p1_doc["provenance"]["license"] == "CC-BY-4.0"
        assert p2_doc["provenance"]["identifier"] == "not_reported"
        assert p2_doc["provenance"]["authors"] == "not_reported"
        assert p2_doc["provenance"]["year"] == "not_reported"
        assert p2_doc["provenance"]["license"] == "not_reported"

        # Verify exact paragraph_id preservation AND page: None across all unpaginated docs!
        assert p1_doc["paragraphs"][0]["paragraph_id"] == "p-1"
        assert p2_doc["paragraphs"][0]["paragraph_id"] == "p-1"
        for d in src_idx["documents"]:
            for p in d["paragraphs"]:
                assert p["page"] is None, f"Fabricated page {p['page']} on unpaginated {d['doc_id']}!"

        # Verify rich JATS XML sub/sup/alternatives/table/floats-group extraction
        jats_doc = docs_by_id["jats_rich"]
        assert jats_doc["provenance"]["license"] == "CC-BY-4.0"
        assert jats_doc["provenance"]["authors"] == ["Nadia Chen"]
        jats_p1 = [p for p in jats_doc["paragraphs"] if p["paragraph_id"] == "jats-p1"][0]
        assert "CO2" in jats_p1["text"]
        assert "10^-4" in jats_p1["text"]
        assert "k = 4.2 s^-1" in jats_p1["text"]
        assert jats_p1["text"].count("4.2") == 1, f"Duplicate MathML+TeX alternatives leaked: {jats_p1['text']}"
        jats_all_text = "\n".join(p["text"] for p in jats_doc["paragraphs"])
        assert "Cu-Ag | 93.4" in jats_all_text, "JATS <table-wrap> table row was not extracted!"
        assert "Figure 1:" in jats_all_text, "JATS <floats-group> figure caption was not extracted!"

        # Verify claim_workbench.md exists, is concise, and includes Results + Limitations + 28-predicate reference
        wb_path = wrk / "claim_workbench.md"
        assert wb_path.is_file()
        wb_text = wb_path.read_text(encoding="utf-8")
        assert "Controlled Predicate Quick-Reference" in wb_text
        assert "paper_primary" in wb_text and "p-1" in wb_text and "page=null" in wb_text
        assert "LIMIT" in wb_text or "limitation" in wb_text.lower()
        print("  [PASS] Harbor corpus-manifest, material.json, rich JATS XML, inline case.json, zero leakage & claim_workbench.md verified!")


def test_normalize_draft_calibrated_audit_and_partial_export() -> None:
    print("[TEST 9] normalize-draft (snap-quotes + predicate aliases + Trusty URIs) + calibrated audit + --allow-partial")
    with tempfile.TemporaryDirectory() as td:
        td_path = Path(td)
        inp, wrk, out = td_path / "input", td_path / "work", td_path / "output"
        inp.mkdir(); wrk.mkdir(); out.mkdir()

        mat = {
            "source_id": "clin_trial_01",
            "title": "Randomized Evaluation of Drug X in Older Stage II Hypertensive Adults",
            "authors": ["Maria Lopez", "David Park"],
            "year": 2025,
            "doi": "10.5555/clin.2025.009",
            "version": "v1.0",
            "license": "CC-BY-4.0",
            "sections": [
                {
                    "section_id": "sec_results",
                    "title": "Results",
                    "paragraphs": [
                        {
                            "paragraph_id": "res-p1",
                            "text": (
                                "In a double-blind randomized controlled trial (n = 240), Drug X reduced systolic blood pressure by 8.4 mmHg "
                                "compared with placebo in patients aged >=65 years with Stage II hypertension and elevated IL-6 biomarkers "
                                "over 12 weeks (95% CI: 6.1–10.7 mmHg; p < .001, Figure 1)."
                            ),
                        },
                        {
                            "paragraph_id": "res-p2",
                            "text": (
                                "In an observational baseline analysis, serum ferritin was linked to arterial stiffness (r = 0.41, p = 0.004)."
                            ),
                        },
                    ],
                }
            ],
        }
        (inp / "material.json").write_text(json.dumps(mat, indent=2), encoding="utf-8")
        (inp / "case.json").write_text(json.dumps({"case_id": "test_norm_audit_09"}), encoding="utf-8")

        run_cli(["prepare", "--input-dir", str(inp), "--work-dir", str(wrk), "--output-dir", str(out)], expect_rc=0)
        src_idx = json.loads((wrk / "source_index.json").read_text(encoding="utf-8"))
        prov = src_idx["documents"][0]["provenance"]

        # Draft with:
        # 1. Long single-clause conditional assertion (~50 words, statistical parenthetical with ';', Stage 2 vs Stage II, IL-6, .001 vs 0.001)
        #    + trivial dash/double-space quote drift (ASCII '-' instead of en-dash '–', double space) + predicate alias 'reduces' + missing figure_id!
        # 2. Predicate alias 'linked_to' -> 'associated_with' + omitted provenance (backfilled from registry)
        draft = {
            "schema_version": "1.0.0",
            "case_id": "test_norm_audit_09",
            "provenance_registry": {"clin_trial_01": prov},
            "nanopublications": [
                {
                    "assertion_id": "N001",
                    "assertion": {
                        "assertion_text": (
                            "Drug X reduces systolic blood pressure by 8.4 mmHg compared with placebo in patients aged >=65 years "
                            "with Stage 2 hypertension and elevated IL-6 biomarkers over 12 weeks in the randomized controlled trial "
                            "(95% CI: 6.1-10.7 mmHg; p < 0.001; n = 240)."
                        ),
                        "subject": "Drug X",
                        "predicate": "reduces",  # alias -> decreases
                        "object": "systolic blood pressure",
                        "polarity": "positive",
                        "conditions_and_scope": "Patients aged >=65 years with Stage II hypertension and elevated IL-6 over 12 weeks (n = 240)",
                        "quantitative_values": [
                            {"metric": "systolic blood pressure change", "value": "-8.4", "unit": "mmHg", "uncertainty_or_ci": "6.1-10.7", "p_value": "p < 0.001", "sample_size": "n = 240"}
                        ],
                    },
                    "evidence": {
                        "doc_id": "clin_trial_01",
                        "paragraph_id": "res-p1",
                        # Intentionally omits section_id, page, figure_id; has double space & ASCII '-' instead of '–'
                        "evidence_span": (
                            "In a double-blind randomized controlled trial (n = 240),  Drug X reduced systolic blood pressure by 8.4 mmHg "
                            "compared with placebo in patients aged >=65 years with Stage II hypertension and elevated IL-6 biomarkers "
                            "over 12 weeks (95% CI: 6.1-10.7 mmHg; p < .001, Figure 1)."
                        ),
                        "evidence_type": "direct_evidence",
                        "confidence": "high",
                        "confidence_rationale": "Double-blind randomized controlled trial (n = 240, p < 0.001).",
                    },
                    "provenance": {},
                },
                {
                    "assertion_id": "N002",
                    "assertion": {
                        "assertion_text": "Baseline serum ferritin is associated with arterial stiffness (r = 0.41, p = 0.004).",
                        "subject": "baseline serum ferritin",
                        "predicate": "linked_to",  # alias -> associated_with
                        "object": "arterial stiffness",
                        "polarity": "positive",
                        "conditions_and_scope": "Observational baseline analysis",
                        "quantitative_values": [{"metric": "correlation r", "value": "0.41", "p_value": "p = 0.004"}],
                    },
                    "evidence": {
                        "doc_id": "clin_trial_01",
                        "paragraph_id": "res-p2",
                        "evidence_span": "In an observational baseline analysis, serum ferritin was linked to arterial stiffness (r = 0.41, p = 0.004).",
                        "evidence_type": "direct_evidence",
                        "confidence": "medium",
                        "confidence_rationale": "Observational baseline correlation (r = 0.41); associative predicate preserves evidence tier.",
                    },
                    "provenance": {},
                },
            ],
            "uncertainty": [],
            "change_records": [],
        }
        (wrk / "nanopubs_draft.json").write_text(json.dumps(draft, indent=2), encoding="utf-8")

        # Run snap-quotes alias CLI
        run_cli(["snap-quotes", "--work-dir", str(wrk)], expect_rc=0)
        normed = json.loads((wrk / "nanopubs_draft.json").read_text(encoding="utf-8"))
        n1, n2 = normed["nanopublications"]
        assert n1["assertion"]["predicate"] == "decreases"
        assert n2["assertion"]["predicate"] == "associated_with"
        assert "6.1\u201310.7" in n1["evidence"]["evidence_span"] or "6.1-10.7" in n1["evidence"]["evidence_span"]
        assert n1["evidence"]["evidence_span"] in src_idx["documents"][0]["paragraphs"][0]["text"]
        assert n1["evidence"]["figure_id"] == "Figure 1"
        assert n1["evidence"]["page"] is None
        assert n1["nanopub_id"].startswith("urn:nanopub:sha256:")
        assert n2["nanopub_id"].startswith("urn:nanopub:sha256:")
        actions = {c["action"] for c in normed["change_records"]}
        assert "snap_quote" in actions and "normalize_predicate" in actions

        # Strict audit MUST PASS (exit 0) on the long conditional single-clause assertion!
        run_cli(["audit", "--work-dir", str(wrk), "--strict"], expect_rc=0)
        rep = json.loads((wrk / "audit_report.json").read_text(encoding="utf-8"))
        assert rep["passed"] is True and rep["summary"]["error_count"] == 0

        # Verify that a fabricated quote AND a wrong number are NEVER silently snapped, and >65-word assertion still triggers ATOM_TOO_LONG
        bad_draft = json.loads(json.dumps(normed))
        bad_draft["nanopublications"].append(
            {
                "assertion_id": "N_BAD_SNAP",
                "assertion": {
                    "assertion_text": (
                        "Drug X reduces systolic blood pressure by 99.9 mmHg "
                        + " ".join(f"extra_condition_{i}" for i in range(62))
                        + " in clinical testing."
                    ),
                    "subject": "Drug X",
                    "predicate": "magically_cures",
                    "object": "systolic blood pressure",
                    "polarity": "positive",
                    "conditions_and_scope": "test",
                    "quantitative_values": [],
                },
                "evidence": {
                    "doc_id": "clin_trial_01",
                    "section_id": "sec_results",
                    "page": None,
                    "paragraph_id": "res-p1",
                    "evidence_span": "Completely paraphrased non-verbatim sentence claiming 55.5 mmHg reduction.",
                    "evidence_type": "direct_evidence",
                    "confidence": "high",
                    "confidence_rationale": "Testing anti-hallucination snap guard.",
                },
                "provenance": prov,
            }
        )
        # Also verify a 1-digit numeric typo inside an otherwise 99.5%-identical quote is NOT silently overwritten!
        corrupted_num_span = src_idx["documents"][0]["paragraphs"][0]["text"].replace("8.4 mmHg", "9.4 mmHg")
        bad_draft["nanopublications"].append(
            {
                "assertion_id": "N_BAD_NUM_SNAP",
                "assertion": {
                    "assertion_text": "Drug X reduces systolic blood pressure by 9.4 mmHg compared with placebo.",
                    "subject": "Drug X",
                    "predicate": "decreases",
                    "object": "systolic blood pressure",
                    "polarity": "positive",
                    "conditions_and_scope": "Patients aged >=65 years over 12 weeks",
                    "quantitative_values": [{"metric": "SBP change", "value": "9.4", "unit": "mmHg"}],
                },
                "evidence": {
                    "doc_id": "clin_trial_01",
                    "section_id": "sec_results",
                    "page": None,
                    "paragraph_id": "res-p1",
                    "evidence_span": corrupted_num_span,
                    "evidence_type": "direct_evidence",
                    "confidence": "high",
                    "confidence_rationale": "Testing numeric anti-corruption guard during quote snapping.",
                },
                "provenance": prov,
            }
        )
        (wrk / "nanopubs_draft.json").write_text(json.dumps(bad_draft, indent=2), encoding="utf-8")
        run_cli(["normalize-draft", "--work-dir", str(wrk)], expect_rc=0)
        after_bad_norm = json.loads((wrk / "nanopubs_draft.json").read_text(encoding="utf-8"))
        num_snap_item = [x for x in after_bad_norm["nanopublications"] if x["assertion_id"] == "N_BAD_NUM_SNAP"][0]
        assert "9.4 mmHg" in num_snap_item["evidence"]["evidence_span"], "Quote-snap must NEVER silently overwrite a wrong number!"

        run_cli(["audit", "--work-dir", str(wrk), "--strict"], expect_rc=1)
        bad_rep = json.loads((wrk / "audit_report.json").read_text(encoding="utf-8"))
        bad_codes = {f["code"] for f in bad_rep["findings"]}
        assert {"ATOM_TOO_LONG", "PRED_UNKNOWN_VOCABULARY", "EVID_SPAN_NOT_GROUNDED", "EVID_NUMERIC_CONFLICT"}.issubset(bad_codes), f"Got codes: {sorted(bad_codes)}"

        # Verify --allow-partial exports honestly with status="partial" even with unresolved audit errors
        run_cli(["export", "--work-dir", str(wrk), "--output-dir", str(out), "--allow-partial"], expect_rc=0)
        partial_res = json.loads((out / "result.json").read_text(encoding="utf-8"))
        assert partial_res["status"] == "partial"
        assert (out / "nanopubs.trig").is_file() and (out / "nanopubs.jsonld").is_file()
        print("  [PASS] snap-quotes, predicate alias normalization, calibrated audit, anti-hallucination guard, and --allow-partial verified!")


def test_contract_automapping_custom_mirrors_and_w3c_fidelity() -> None:
    print("[TEST 10-11] Custom output_contract auto-mapping + --contract-values + filename mirroring + W3C TriG/JSON-LD 1.1 fidelity")
    with tempfile.TemporaryDirectory() as td:
        td_path = Path(td)
        inp, wrk, out = td_path / "input", td_path / "work", td_path / "output"
        inp.mkdir(); wrk.mkdir(); out.mkdir()

        (inp / "paper.md").write_text(
            "---\n"
            "title: Graphene Passivation Improves Battery Cycle Life\n"
            "authors: [Mei Lin, Omar Farid]\n"
            "year: 2025\n"
            "doi: 10.5555/batt.2025.314\n"
            "version: v1.0\n"
            "license: CC-BY-4.0\n"
            "---\n\n"
            "# Results\n\n"
            "In controlled coin-cell cycling (n = 30 cells), graphene passivation increased capacity retention from 78.2% to 92.6% after 500 cycles (p < 0.001, Table 1).\n",
            encoding="utf-8",
        )
        case_json = {
            "case_id": "test_contract_w3c_10",
            "files": ["paper.md"],
            "output_files": ["custom_claims.trig", "custom_graph.jsonld"],
            "output_contract": {
                "type": "object",
                "required": [
                    "case_id",
                    "status",
                    "nanopublications",
                    "assertions",
                    "claims",
                    "evidence_bindings",
                    "provenance",
                    "trig_path",
                    "jsonld_path",
                    "audit_summary",
                    "dedup_log",
                    "summary",
                    "deliverables",
                    "sources",
                    "uncertainty",
                    "change_records",
                    "custom_verdict",
                    "unmapped_custom_note",
                ],
                "properties": {
                    "case_id": {"type": "string"},
                    "status": {"type": "string"},
                    "nanopublications": {"type": "array"},
                    "assertions": {"type": "array"},
                    "claims": {"type": "array"},
                    "evidence_bindings": {"type": "array"},
                    "provenance": {"type": "object"},
                    "trig_path": {"type": "string"},
                    "jsonld_path": {"type": "string"},
                    "audit_summary": {"type": "object"},
                    "dedup_log": {"type": "array"},
                    "summary": {"type": "string"},
                    "deliverables": {"type": "array"},
                    "sources": {"type": "array"},
                    "uncertainty": {"type": "array"},
                    "change_records": {"type": "array"},
                    "custom_verdict": {"type": "string"},
                    "unmapped_custom_note": {"type": "string"},
                },
            },
        }
        (inp / "case.json").write_text(json.dumps(case_json, indent=2), encoding="utf-8")
        (inp / "task.md").write_text(
            "Extract Nanopublications and also save `/app/output/executive_trace.md` and `output/claims_flat.csv`.",
            encoding="utf-8",
        )

        run_cli(["prepare", "--input-dir", str(inp), "--work-dir", str(wrk), "--output-dir", str(out)], expect_rc=0)
        src_idx = json.loads((wrk / "source_index.json").read_text(encoding="utf-8"))
        p0 = src_idx["documents"][0]["paragraphs"][0]
        prov = src_idx["documents"][0]["provenance"]

        draft = {
            "schema_version": "1.0.0",
            "case_id": "test_contract_w3c_10",
            "provenance_registry": {"doc01": prov},
            "nanopublications": [
                {
                    "assertion_id": "B001",
                    "assertion": {
                        "assertion_text": "Graphene passivation increases battery capacity retention from 78.2% to 92.6% after 500 cycles.",
                        "subject": "graphene passivation",
                        "predicate": "increases",
                        "object": "battery capacity retention",
                        "polarity": "positive",
                        "conditions_and_scope": "Controlled coin-cell cycling after 500 cycles (n = 30 cells)",
                        "quantitative_values": [
                            {"metric": "capacity retention", "value": "92.6%", "comparator_or_baseline": "78.2%", "p_value": "p < 0.001", "sample_size": "n = 30 cells"}
                        ],
                    },
                    "evidence": {
                        "doc_id": "doc01",
                        "section_id": p0["section_id"],
                        "section_title": p0["section_title"],
                        "page": None,
                        "paragraph_id": p0["paragraph_id"],
                        "table_id": "Table 1",
                        "evidence_span": p0["text"],
                        "evidence_type": "direct_evidence",
                        "confidence": "high",
                        "confidence_rationale": "Controlled coin-cell cycling comparison (n = 30, p < 0.001, Table 1).",
                    },
                    "provenance": prov,
                }
            ],
            "uncertainty": [],
            "change_records": [],
        }
        (wrk / "nanopubs_draft.json").write_text(json.dumps(draft, indent=2), encoding="utf-8")
        cv_file = wrk / "contract_values.json"
        # First supply ONLY custom_verdict (leaving unmapped_custom_note unfilled):
        # exact-key contract preservation must NOT silently fabricate arbitrary custom fields!
        cv_file.write_text(json.dumps({"custom_verdict": "SUPPORTED_BY_DIRECT_COIN_CELL_DATA"}), encoding="utf-8")

        run_cli(["audit", "--work-dir", str(wrk), "--strict"], expect_rc=0)
        run_cli(
            ["export", "--work-dir", str(wrk), "--output-dir", str(out), "--contract-values", str(cv_file)],
            expect_rc=1,
        )
        leaked_res = json.loads((out / "result.json").read_text(encoding="utf-8"))
        assert "unmapped_custom_note" not in leaked_res, "Arbitrary custom field must NEVER be silently fabricated!"
        assert leaked_res["status"] == "partial" and leaked_res["case_status"] == "partial"
        assert leaked_res["verification"]["status"] == "fail"
        assert leaked_res["verification"]["checks"]["output_contract_integrity"]["status"] == "fail"
        assert leaked_res["audit_summary"]["passed"] is False

        # Now supply BOTH custom fields via --contract-values -> strict export MUST PASS (exit 0)!
        cv_file.write_text(
            json.dumps(
                {
                    "custom_verdict": "SUPPORTED_BY_DIRECT_COIN_CELL_DATA",
                    "unmapped_custom_note": "Direct coin-cell testing (n = 30) shows +14.4 percentage-point retention gain after 500 cycles.",
                }
            ),
            encoding="utf-8",
        )
        run_cli(
            ["export", "--work-dir", str(wrk), "--output-dir", str(out), "--strict", "--contract-values", str(cv_file)],
            expect_rc=0,
        )

        # 1. Verify exact-key canonical mirroring + explicit contract_values + 8-item verification ledger
        res = json.loads((out / "result.json").read_text(encoding="utf-8"))
        for req_k in case_json["output_contract"]["required"]:
            assert req_k in res and res[req_k] is not None, f"Contract field '{req_k}' is missing or null!"
        assert res["status"] == "completed" and res["case_status"] == "completed" and res["parse_status"] == "ok"
        assert res["verification"]["status"] == "pass" and res["verification"]["total_checks"] == 8
        assert res["custom_verdict"] == "SUPPORTED_BY_DIRECT_COIN_CELL_DATA"
        assert "14.4 percentage-point" in res["unmapped_custom_note"]
        assert isinstance(res["provenance"], dict) and "doc01" in res["provenance"]
        assert isinstance(res["deliverables"], list) and "nanopubs.trig" in res["deliverables"]
        assert res["trig_path"] == "nanopubs.trig"
        assert res["jsonld_path"] == "nanopubs.jsonld"
        assert len(res["assertions"]) == 1 and len(res["evidence_bindings"]) == 1

        # 2. Verify explicit filename mirroring from case.json & task.md
        for mirrored_name in ("custom_claims.trig", "custom_graph.jsonld", "executive_trace.md", "claims_flat.csv"):
            assert (out / mirrored_name).is_file(), f"Requested output filename not mirrored: {mirrored_name}"

        # 3. Verify upgraded W3C TriG 1.1 fidelity (nanopub-py / CiTO / PAV / PROV / NPX)
        trig = (out / "nanopubs.trig").read_text(encoding="utf-8")
        assert not export_nanopubs.validate_trig_syntax(trig, expected_nanopub_count=1)
        for token in (
            "@prefix cito: <http://purl.org/spar/cito/> .",
            "@prefix npx: <http://purl.org/nanopub/x/> .",
            "np:Nanopublication",
            "np:hasAssertion",
            "np:hasProvenance",
            "np:hasPublicationInfo",
            "prov:wasDerivedFrom",
            "cito:citesAsEvidence <https://doi.org/10.5555/batt.2025.314>",
            "pav:authoredBy \"Mei Lin\"",
            "dcterms:created ",
            "dcterms:license <https://creativecommons.org/licenses/by/4.0/>",
            "npx:introduces ",
            "rdfs:comment ",
        ):
            assert token in trig, f"Missing W3C TriG 1.1 standard element: {token}"

        # 4. Verify upgraded W3C JSON-LD 1.1 4-named-@graph framing
        jsonld = json.loads((out / "nanopubs.jsonld").read_text(encoding="utf-8"))
        assert jsonld["@context"]["@version"] == 1.1
        assert jsonld["@context"]["cito"] == "http://purl.org/spar/cito/"
        assert jsonld["@context"]["npx"] == "http://purl.org/nanopub/x/"
        entry = jsonld["@graph"][0]
        for gkey in ("np:hasHead", "np:hasAssertion", "np:hasProvenance", "np:hasPublicationInfo"):
            assert gkey in entry and isinstance(entry[gkey].get("@graph"), list) and len(entry[gkey]["@graph"]) >= 1
        prov_graph = entry["np:hasProvenance"]["@graph"]
        assert any("cito:citesAsEvidence" in node for node in prov_graph)
        assert any("pav:authoredBy" in node for node in prov_graph)
        pub_graph = entry["np:hasPublicationInfo"]["@graph"]
        assert any("dcterms:created" in node and "npx:introduces" in node for node in pub_graph)
        print("  [PASS] Contract auto-mapping, --contract-values, filename mirroring, and W3C TriG/JSON-LD 1.1 fidelity verified!")


def test_year_context_re_no_historical_fabrication() -> None:
    print("[TEST 12] YEAR_CONTEXT_RE ignores historical intro years while extracting genuine front-matter publication years")
    # 1. Direct regex checks
    assert extract_source.YEAR_CONTEXT_RE.search("Since 1998, researchers have studied single-atom catalysts.") is None
    assert extract_source.YEAR_CONTEXT_RE.search("Earlier experiments in 1995 and 2001 explored Pt nanoparticles.") is None
    for genuine_ctx in (
        "© 2024 Nature Portfolio",
        "(c) 2023 The Authors",
        "Copyright 2022 Elsevier",
        "Published: 15 March 2024",
        "Received 10 Jan 2024; Accepted 20 Feb 2024",
        "Posted as preprint 2024",
        "Journal of Synthetic Materials, Vol. 18, Issue 4 (2024)",
        "doi:10.5555/synth.cat.2025.001",
    ):
        assert extract_source.YEAR_CONTEXT_RE.search(genuine_ctx) is not None, f"Failed to match genuine context: {genuine_ctx}"

    # 2. End-to-end extraction checks
    with tempfile.TemporaryDirectory() as td:
        td_path = Path(td)
        inp, wrk, out = td_path / "in", td_path / "work", td_path / "out"
        inp.mkdir(); wrk.mkdir(); out.mkdir()

        (inp / "historical_intro.md").write_text(
            "# Catalyst Stability Review\n\n"
            "## Introduction\n\n"
            "Since 1998, researchers have studied single-atom catalysts extensively.\n\n"
            "## Results\n\n"
            "Catalyst A increased conversion by 25%.\n",
            encoding="utf-8",
        )
        (inp / "plain_historical.txt").write_text(
            "Since 1998, researchers have studied single-atom catalysts extensively.\n\n"
            "Catalyst A increased conversion by 25%.\n",
            encoding="utf-8",
        )
        (inp / "front_copyright.md").write_text(
            "# Fluorinated Perovskites\n\n"
            "Copyright © 2023 Energy Materials Press | Published 2023\n\n"
            "## Introduction\n\n"
            "Since 1998, solar absorbers were investigated.\n",
            encoding="utf-8",
        )
        (inp / "front_journal_doi.txt").write_text(
            "Journal of Catalysis, Vol. 14, Issue 2 (2024) | doi:10.5555/jcat.2024.77\n\n"
            "Since 1998, researchers have studied low-temperature CO oxidation.\n",
            encoding="utf-8",
        )
        (inp / "case.json").write_text(json.dumps({"case_id": "test_year_reg_12"}), encoding="utf-8")

        run_cli(["prepare", "--input-dir", str(inp), "--work-dir", str(wrk), "--output-dir", str(out)], expect_rc=0)
        src_idx = json.loads((wrk / "source_index.json").read_text(encoding="utf-8"))
        by_loc = {d["source_locator"]: d["provenance"] for d in src_idx["documents"]}

        assert by_loc["historical_intro.md"]["year"] == "not_reported", f"False year: {by_loc['historical_intro.md']}"
        assert by_loc["plain_historical.txt"]["year"] == "not_reported", f"False year: {by_loc['plain_historical.txt']}"
        assert by_loc["front_copyright.md"]["year"] == 2023
        assert by_loc["front_journal_doi.txt"]["year"] == 2024
        print("  [PASS] Historical introduction years ignored; genuine front-matter copyright/publication years extracted!")


def test_bootstrap_short_materials_not_fake_inline() -> None:
    print("[TEST 13] case_bootstrap ignores short single-line list descriptions when real files or paths exist")
    with tempfile.TemporaryDirectory() as td:
        td_path = Path(td)

        # Case A: input_dir has a real file + case.json has short single-line strings in materials/documents/inputs
        inp_a, wrk_a, out_a = td_path / "in_a", td_path / "wrk_a", td_path / "out_a"
        inp_a.mkdir(); wrk_a.mkdir(); out_a.mkdir()
        (inp_a / "real_paper.md").write_text("# Results\n\nCatalyst X improved yield by 18%.\n", encoding="utf-8")
        (inp_a / "case.json").write_text(
            json.dumps(
                {
                    "case_id": "test_short_mat_a",
                    "materials": [
                        "Primary paper on single-atom Pt/CeO2 catalysis",
                        "Supplementary reaction rate summary note",
                    ],
                    "documents": ["Short plain descriptor under 120 chars"],
                    "inputs": ["Another short single-line input description"],
                }
            ),
            encoding="utf-8",
        )
        run_cli(["bootstrap", "--input-dir", str(inp_a), "--work-dir", str(wrk_a), "--output-dir", str(out_a)], expect_rc=0)
        man_a = json.loads((wrk_a / "manifest.json").read_text(encoding="utf-8"))
        assert len(man_a["documents"]) == 1, f"Fake inline docs created: {[d['rel_path'] for d in man_a['documents']]}"
        assert man_a["documents"][0]["rel_path"] == "real_paper.md"
        assert man_a["missing_declared_files"] == [], f"Chemical formula falsely parsed as path: {man_a['missing_declared_files']}"

        # Case B: no files on disk yet, but case.json declares a file path + short description in materials
        inp_b, wrk_b, out_b = td_path / "in_b", td_path / "wrk_b", td_path / "out_b"
        inp_b.mkdir(); wrk_b.mkdir(); out_b.mkdir()
        (inp_b / "case.json").write_text(
            json.dumps(
                {
                    "case_id": "test_short_mat_b",
                    "files": ["missing_study.pdf"],
                    "materials": ["Short descriptive label for missing study"],
                }
            ),
            encoding="utf-8",
        )
        run_cli(["bootstrap", "--input-dir", str(inp_b), "--work-dir", str(wrk_b), "--output-dir", str(out_b)], expect_rc=0)
        man_b = json.loads((wrk_b / "manifest.json").read_text(encoding="utf-8"))
        assert len(man_b["documents"]) == 0
        assert man_b["missing_declared_files"] == ["missing_study.pdf"]
        res_b = json.loads((out_b / "result.json").read_text(encoding="utf-8"))
        assert res_b["parse_status"] == "failed"
        assert res_b["case_status"] == "unverifiable"
        assert any(m["category"] == "missing_declared_file" and m["target"] == "missing_study.pdf" for m in res_b["missing_information"])

        # Case C: real file exists + materials contains 1 short label (skip), 1 >=120 char passage (keep), 1 multi-line passage (keep)
        inp_c, wrk_c, out_c = td_path / "in_c", td_path / "wrk_c", td_path / "out_c"
        inp_c.mkdir(); wrk_c.mkdir(); out_c.mkdir()
        (inp_c / "real_paper.md").write_text("# Results\n\nCatalyst X improved yield by 18%.\n", encoding="utf-8")
        long_inline = (
            "In controlled laboratory flow testing (n = 36 trials), single-atom Ni/TiO2 increased hydrogen evolution "
            "rate by 3.4-fold relative to bare TiO2 under simulated sunlight (p < 0.001)."
        )
        multiline_inline = "Title: Pilot Alloy Study\nAnnealing at 500 K improved hardness by 22% (n = 12)."
        (inp_c / "case.json").write_text(
            json.dumps(
                {
                    "case_id": "test_short_mat_c",
                    "materials": [
                        "Short single-line label to ignore",
                        long_inline,
                        multiline_inline,
                    ],
                }
            ),
            encoding="utf-8",
        )
        run_cli(["bootstrap", "--input-dir", str(inp_c), "--work-dir", str(wrk_c), "--output-dir", str(out_c)], expect_rc=0)
        man_c = json.loads((wrk_c / "manifest.json").read_text(encoding="utf-8"))
        rels_c = [d["rel_path"] for d in man_c["documents"]]
        assert len(rels_c) == 3, f"Expected 1 real file + 2 genuine inline passages, got: {rels_c}"
        assert "case.json#materials[1]" not in rels_c
        assert "case.json#materials[2]" in rels_c and "case.json#materials[3]" in rels_c

        # Case D: inline-only case (zero real files, zero declared paths) still supports short single-line passage
        inp_d, wrk_d, out_d = td_path / "in_d", td_path / "wrk_d", td_path / "out_d"
        inp_d.mkdir(); wrk_d.mkdir(); out_d.mkdir()
        (inp_d / "case.json").write_text(
            json.dumps(
                {
                    "case_id": "test_short_mat_d",
                    "materials": ["Drug Y lowered blood pressure by 12 mmHg in 40 patients (p = 0.002)."],
                }
            ),
            encoding="utf-8",
        )
        run_cli(["bootstrap", "--input-dir", str(inp_d), "--work-dir", str(wrk_d), "--output-dir", str(out_d)], expect_rc=0)
        man_d = json.loads((wrk_d / "manifest.json").read_text(encoding="utf-8"))
        assert len(man_d["documents"]) == 1 and man_d["documents"][0]["rel_path"] == "case.json#materials[1]"
        print("  [PASS] Short descriptive strings suppressed when real files/paths exist; genuine inline passages preserved!")


def test_numeric_ranges_ordinals_and_scientific_notation() -> None:
    print("[TEST 14] extract_numeric_tokens + _num_equivalent: hyphenated ranges, 2D/3D/ordinals, scientific notation")
    # 1. Hyphenated numeric ranges must NOT drop the second bound
    toks_range = common.extract_numeric_tokens("Catalyst A increased yield by 10-20% (95% CI: 6.1–10.7 mmHg).")
    assert "10" in toks_range and "20%" in toks_range, f"Range second bound dropped: {toks_range}"
    assert "6.1" in toks_range and "10.7" in toks_range, f"CI upper bound dropped: {toks_range}"

    # 2. Exclude non-quantitative dimensional (2D, 3D) and ordinal (1st, 2nd, 3rd, 4th) tokens
    toks_dim_ord = common.extract_numeric_tokens(
        "2D sheets and 3D scaffolds in the 1st, 2nd, 3rd, and 4th cycles achieved 42% gain."
    )
    assert toks_dim_ord == ["42%"], f"Dimensional/ordinal tokens leaked into numeric list: {toks_dim_ord}"

    # 3. Scientific notation parsing & equivalence
    sci_text = "Values: 1.5 × 10^-3, 1.5 x 10^-3, 1.5 × 10^{-3}, 1.5×10⁻³, 10^-4, 10^{-4}, 10⁻⁴."
    toks_sci = common.extract_numeric_tokens(sci_text)
    assert toks_sci == ["1.5e-3", "1.5e-3", "1.5e-3", "1.5e-3", "1e-4", "1e-4", "1e-4"], f"Sci tokens: {toks_sci}"

    for variant in ("1.5 × 10^-3", "1.5 x 10^-3", "1.5 × 10^{-3}", "1.5×10⁻³", "1.5e-3", "0.0015"):
        assert audit_nanopubs._num_equivalent(variant, {"1.5e-3"}, "p = 1.5e-3"), f"Failed equiv for {variant}"
        assert audit_nanopubs._num_equivalent("1.5e-3", {variant}, f"p = {variant}"), f"Failed reverse equiv for {variant}"
    for variant in ("10^-4", "10^{-4}", "10⁻⁴", "1e-4", "0.0001"):
        assert audit_nanopubs._num_equivalent(variant, {"1e-4"}, "p < 1e-4"), f"Failed equiv for {variant}"
        assert audit_nanopubs._num_equivalent("1e-4", {variant}, f"p < {variant}"), f"Failed reverse equiv for {variant}"

    # Precision guard: tiny exponents must NOT falsely equate
    assert not audit_nanopubs._num_equivalent("1e-8", {"1e-9"}, "p = 1e-9")
    assert not audit_nanopubs._num_equivalent("1.5e-3", {"1.5e-4"}, "p = 1.5e-4")
    assert not audit_nanopubs._num_equivalent("30%", {"10", "20%"}, "gain of 10-20%")

    # 4. End-to-end strict audit test with ranges, 3D/2nd, and scientific notation
    with tempfile.TemporaryDirectory() as td:
        td_path = Path(td)
        inp, wrk, out = td_path / "in", td_path / "work", td_path / "out"
        inp.mkdir(); wrk.mkdir(); out.mkdir()

        (inp / "sci_paper.md").write_text(
            "---\n"
            "title: Three-Dimensional Catalyst Scaffolds\n"
            "authors: [Lin Zhou]\n"
            "year: 2025\n"
            "doi: 10.5555/sci.2025.042\n"
            "version: v1.0\n"
            "license: CC-BY-4.0\n"
            "---\n\n"
            "# Results\n\n"
            "In controlled testing of 3D scaffolds during the 2nd trial, catalyst A increased yield by 10-20% "
            "(p = 1.5 × 10^-3, error floor 10⁻⁴).\n",
            encoding="utf-8",
        )
        (inp / "case.json").write_text(json.dumps({"case_id": "test_num_14"}), encoding="utf-8")
        run_cli(["prepare", "--input-dir", str(inp), "--work-dir", str(wrk), "--output-dir", str(out)], expect_rc=0)
        src_idx = json.loads((wrk / "source_index.json").read_text(encoding="utf-8"))
        p0 = src_idx["documents"][0]["paragraphs"][0]
        prov = src_idx["documents"][0]["provenance"]

        good_draft = {
            "schema_version": "1.0.0",
            "case_id": "test_num_14",
            "provenance_registry": {"doc01": prov},
            "nanopublications": [
                {
                    "assertion_id": "S001",
                    "assertion": {
                        "assertion_text": "Catalyst A increases yield by 10% to 20% in three-dimensional scaffolds during the second trial (p = 1.5e-3, floor 1e-4).",
                        "subject": "catalyst A",
                        "predicate": "increases",
                        "object": "reaction yield",
                        "polarity": "positive",
                        "conditions_and_scope": "3D scaffolds during the 2nd trial",
                        "quantitative_values": [
                            {"metric": "yield increase", "value": "10-20%", "p_value": "p = 1.5e-3"},
                            {"metric": "error floor", "value": "1e-4"},
                        ],
                    },
                    "evidence": {
                        "doc_id": "doc01",
                        "section_id": p0["section_id"],
                        "page": None,
                        "paragraph_id": p0["paragraph_id"],
                        "evidence_span": p0["text"],
                        "evidence_type": "direct_evidence",
                        "confidence": "high",
                        "confidence_rationale": "Controlled catalytic experiment with exact range and scientific p-value.",
                    },
                    "provenance": prov,
                }
            ],
            "uncertainty": [],
            "change_records": [],
        }
        (wrk / "nanopubs_draft.json").write_text(json.dumps(good_draft, indent=2), encoding="utf-8")
        run_cli(["audit", "--work-dir", str(wrk), "--strict"], expect_rc=0)

        # Now corrupt upper bound 20% -> 30%: auditor MUST catch EVID_NUMERIC_CONFLICT!
        bad_draft = json.loads(json.dumps(good_draft))
        bad_draft["nanopublications"][0]["assertion"]["assertion_text"] = (
            "Catalyst A increases yield by 10-30% in 3D scaffolds (p = 1.5e-3)."
        )
        bad_draft["nanopublications"][0]["assertion"]["quantitative_values"][0]["value"] = "10-30%"
        (wrk / "nanopubs_draft.json").write_text(json.dumps(bad_draft, indent=2), encoding="utf-8")
        run_cli(["audit", "--work-dir", str(wrk), "--strict"], expect_rc=1)
        bad_rep = json.loads((wrk / "audit_report.json").read_text(encoding="utf-8"))
        assert any(f["code"] == "EVID_NUMERIC_CONFLICT" for f in bad_rep["findings"])
        print("  [PASS] Hyphenated ranges, 2D/3D/ordinals exclusion, and scientific notation equivalence verified!")


def test_state_decoupling_structure_ledger_and_placeholder_leak_gate() -> None:
    print("[TEST 15] State decoupling + document_structure + 8-item verification ledger + 3 contract shapes + placeholder leak gate")
    with tempfile.TemporaryDirectory() as td:
        td_path = Path(td)
        inp, wrk, out = td_path / "in", td_path / "work", td_path / "out"
        inp.mkdir(); wrk.mkdir(); out.mkdir()

        (inp / "study.md").write_text(
            "---\n"
            "title: Solid-State Electrolyte Interphase Stabilization\n"
            "authors: [Wei Chen, Sara Novak]\n"
            "year: 2025\n"
            "doi: 10.5555/sse.2025.901\n"
            "version: v1.0\n"
            "license: CC-BY-4.0\n"
            "---\n\n"
            "# Results\n\n"
            "Controlled cell cycling (n = 20 cells) showed LiF coating increased critical current density by 38% (p < 0.001, Fig. 2, Table 1, Eq. (1)) [1].\n\n"
            "# References\n\n"
            "[1] Prior Solid-State Battery Study, 2022.\n",
            encoding="utf-8",
        )

        # Shape 1: Flat template dict with literal token, pipe-choice, Chinese prompt, English template desc, nested dict
        dict_contract = {
            "literal_token": "preserve-me-exact",
            "status": "completed|partial|failed",
            "summary": "Brief summary of extracted scientific claims",
            "nanopublications": [],
            "document_structure": [],
            "verification": {},
            "custom_choice": "yes|no|uncertain",
            "custom_zh": "请填写主要实验结论与定量依据",
            "custom_en": "Provide a concise summary of the experimental evidence and limitations.",
            "nested_assessment": {
                "verdict": "supported|refuted|uncertain",
                "rationale": "TBD",
            },
        }
        (inp / "case.json").write_text(
            json.dumps({"case_id": "test_gate_15", "files": ["study.md"], "output_contract": dict_contract}, indent=2),
            encoding="utf-8",
        )
        (inp / "task.md").write_text("Extract Nanopublications and fill all contract fields.", encoding="utf-8")

        # 1. Bootstrap checkpoint MUST decouple parse_status vs case_status and NEVER emit completed!
        run_cli(["prepare", "--input-dir", str(inp), "--work-dir", str(wrk), "--output-dir", str(out)], expect_rc=0)
        early = json.loads((out / "result.json").read_text(encoding="utf-8"))
        assert early["parse_status"] == "ok"
        assert early["case_status"] != "completed" and early["case_status"] == "partial"
        assert early["literal_token"] == "preserve-me-exact"
        assert any(m["category"] == "unfilled_contract_field" for m in early["missing_information"])

        src_idx = json.loads((wrk / "source_index.json").read_text(encoding="utf-8"))
        p0 = src_idx["documents"][0]["paragraphs"][0]
        prov = src_idx["documents"][0]["provenance"]
        clean_draft = {
            "schema_version": "1.0.0",
            "case_id": "test_gate_15",
            "provenance_registry": {"doc01": prov},
            "nanopublications": [
                {
                    "assertion_id": "G001",
                    "assertion": {
                        "assertion_text": "LiF coating increases critical current density by 38% in controlled cell cycling.",
                        "subject": "LiF coating",
                        "predicate": "increases",
                        "object": "critical current density",
                        "polarity": "positive",
                        "conditions_and_scope": "Controlled solid-state cell cycling (n = 20 cells)",
                        "quantitative_values": [{"metric": "critical current density increase", "value": "38%", "p_value": "p < 0.001", "sample_size": "n = 20 cells"}],
                    },
                    "evidence": {
                        "doc_id": "doc01",
                        "section_id": p0["section_id"],
                        "page": None,
                        "paragraph_id": p0["paragraph_id"],
                        "figure_id": "Fig. 2",
                        "table_id": "Table 1",
                        "equation_id": "Eq. (1)",
                        "evidence_span": p0["text"],
                        "evidence_type": "direct_evidence",
                        "confidence": "high",
                        "confidence_rationale": "Controlled cell cycling experiment (n = 20, p < 0.001).",
                    },
                    "provenance": prov,
                }
            ],
            "uncertainty": [],
            "change_records": [],
        }
        (wrk / "nanopubs_draft.json").write_text(json.dumps(clean_draft, indent=2), encoding="utf-8")
        run_cli(["audit", "--work-dir", str(wrk), "--strict"], expect_rc=0)

        # 2. Unfilled contract placeholders -> default export, --strict, AND --strict --allow-partial MUST ALL exit 1!
        for flags in (
            ["export", "--work-dir", str(wrk), "--output-dir", str(out)],
            ["export", "--work-dir", str(wrk), "--output-dir", str(out), "--strict"],
            ["export", "--work-dir", str(wrk), "--output-dir", str(out), "--strict", "--allow-partial"],
        ):
            proc_fail = run_cli(flags, expect_rc=1)
            assert "status=partial" in proc_fail.stdout
            fail_res = json.loads((out / "result.json").read_text(encoding="utf-8"))
            assert fail_res["status"] == "partial" and fail_res["case_status"] == "partial"
            assert fail_res["parse_status"] == "ok"
            assert fail_res["audit_summary"]["passed"] is False
            assert fail_res["verification"]["status"] == "fail"
            assert fail_res["verification"]["total_checks"] == 8
            oci = fail_res["verification"]["checks"]["output_contract_integrity"]
            assert oci["status"] == "fail"
            assert {"custom_choice", "custom_zh", "custom_en", "nested_assessment.verdict", "nested_assessment.rationale"}.issubset(
                set(oci["leaked_fields"])
            )
            assert "literal_token" not in oci["leaked_fields"]
            assert any(u["category"] == "output_contract_placeholder_leak" for u in fail_res["uncertainty"])
            assert any(m["category"] == "unfilled_contract_field" for m in fail_res["missing_information"])

        # 3. Unfilled contract placeholders with --allow-partial (without --strict) -> exits 0 with honest partial status!
        proc_part = run_cli(["export", "--work-dir", str(wrk), "--output-dir", str(out), "--allow-partial"], expect_rc=0)
        assert "status=partial" in proc_part.stdout
        part_res = json.loads((out / "result.json").read_text(encoding="utf-8"))
        assert part_res["status"] == "partial" and part_res["case_status"] == "partial"
        assert part_res["verification"]["status"] == "fail" and part_res["audit_summary"]["passed"] is False

        # 4. Supply real Chinese & English prose via --contract-values -> 0 leaks, 0 false positives, exit 0 under --strict!
        cv_good = wrk / "cv_good.json"
        cv_good.write_text(
            json.dumps(
                {
                    "custom_choice": "yes",
                    "custom_zh": "本研究通过受控电池循环实验（n = 20）证实，LiF界面涂层使临界电流密度提升了38%（p < 0.001），结果具有直接实验证据支撑。",
                    "custom_en": "Controlled solid-state cell cycling (n = 20 cells) directly demonstrates that LiF interphase coating increases critical current density by 38% (p < 0.001, Fig. 2, Table 1).",
                    "nested_assessment": {
                        "verdict": "supported",
                        "rationale": "Direct controlled cycling evidence with statistical significance (p < 0.001) and zero audit defects.",
                    },
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        run_cli(
            ["export", "--work-dir", str(wrk), "--output-dir", str(out), "--strict", "--contract-values", str(cv_good)],
            expect_rc=0,
        )
        ok_res = json.loads((out / "result.json").read_text(encoding="utf-8"))
        assert ok_res["status"] == "completed" and ok_res["case_status"] == "completed" and ok_res["parse_status"] == "ok"
        assert ok_res["literal_token"] == "preserve-me-exact"
        assert ok_res["audit_summary"]["passed"] is True
        assert ok_res["verification"]["status"] == "pass"
        assert ok_res["verification"]["total_checks"] == 8 and ok_res["verification"]["passed_checks"] == 8
        expected_8_checks = {
            "atomicity",
            "predicate_direction",
            "evidence_grounding",
            "evidence_discipline",
            "provenance",
            "deduplication",
            "serialization",
            "output_contract_integrity",
        }
        assert set(ok_res["verification"]["checks"].keys()) == expected_8_checks
        assert all(v["status"] == "pass" for v in ok_res["verification"]["checks"].values())

        # Verify compact top-level document_structure
        ds = ok_res["document_structure"]
        assert isinstance(ds, list) and len(ds) == 1
        d0 = ds[0]
        for dk in (
            "doc_id",
            "source_locator",
            "title",
            "authors",
            "year",
            "identifier",
            "page_count",
            "paragraph_count",
            "sections",
            "figures",
            "tables",
            "equations",
            "citation_marker_count",
            "has_references_section",
        ):
            assert dk in d0, f"document_structure missing key: {dk}"
        assert d0["has_references_section"] is True
        assert d0["citation_marker_count"] >= 1
        assert len(d0["figures"]) >= 1 and len(d0["tables"]) >= 1 and len(d0["equations"]) >= 1
        s0 = d0["sections"][0]
        for sk in ("section_id", "section_title", "start_page", "end_page", "paragraph_count", "is_reference_section"):
            assert sk in s0, f"document_structure.sections[0] missing key: {sk}"

        # 5. Shape 2: list output_contract
        list_contract = ["summary", "nanopublications", "custom_zh_answer", "custom_en_answer"]
        list_payload = common.preserve_output_contract(
            {"case_id": "list_case", "output_contract": list_contract},
            {"summary": "Done.", "nanopublications": [], "status": "completed"},
        )
        list_leaks = common.find_contract_placeholder_leaks(list_payload, list_contract)
        assert {lk["field"] for lk in list_leaks} == {"custom_zh_answer", "custom_en_answer"}
        list_filled = common.preserve_output_contract(
            {"case_id": "list_case", "output_contract": list_contract},
            {"summary": "Done.", "nanopublications": [], "status": "completed"},
            contract_values={
                "custom_zh_answer": "实验结论清晰，所有关键数据均可在原文段落中逐字回溯。",
                "custom_en_answer": "All quantitative assertions are verbatim grounded with zero placeholder leaks.",
            },
        )
        assert common.find_contract_placeholder_leaks(list_filled, list_contract) == []

        # 6. Shape 3: JSON Schema properties object without explicit `required` + literal `const`
        props_contract = {
            "properties": {
                "summary": {"type": "string"},
                "custom_finding": {"type": "string"},
                "immutable_marker": {"type": "string", "const": "preserve-me-exact"},
            }
        }
        props_missing = common.preserve_output_contract(
            {"case_id": "props_case", "output_contract": props_contract},
            {"summary": "Done.", "nanopublications": [], "status": "completed"},
        )
        assert props_missing["immutable_marker"] == "preserve-me-exact"
        assert [lk["field"] for lk in common.find_contract_placeholder_leaks(props_missing, props_contract)] == ["custom_finding"]
        props_ok = common.preserve_output_contract(
            {"case_id": "props_case", "output_contract": props_contract},
            {"summary": "Done.", "nanopublications": [], "status": "completed"},
            contract_values={"custom_finding": "LiF coating increases critical current density by 38% (p < 0.001)."},
        )
        assert common.find_contract_placeholder_leaks(props_ok, props_contract) == []
        print("  [PASS] State decoupling, document_structure, 8-item verification ledger, all 3 contract shapes & placeholder gate verified!")


def main() -> int:
    test_pdf_pipeline_and_fault_injection()
    test_scanned_pdf_edge_case()
    test_jats_xml_and_missing_metadata_json()
    test_bundled_20_examples()
    test_harbor_polymorphic_inputs_and_workbench()
    test_normalize_draft_calibrated_audit_and_partial_export()
    test_contract_automapping_custom_mirrors_and_w3c_fidelity()
    test_year_context_re_no_historical_fabrication()
    test_bootstrap_short_materials_not_fake_inline()
    test_numeric_ranges_ordinals_and_scientific_notation()
    test_state_decoupling_structure_ledger_and_placeholder_leak_gate()
    metrics = test_harbor_compliance()
    print("\n=== ALL TESTS PASSED (100%) ===")
    print(json.dumps(metrics, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
