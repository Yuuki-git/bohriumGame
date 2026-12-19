"""Synthetic-only checks for package structure and examples; no case assets or renders."""
from __future__ import annotations

import json
import re
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class PackageTests(unittest.TestCase):
    def test_skill_frontmatter_and_required_sections(self) -> None:
        text = (ROOT / "SKILL.md").read_text(encoding="utf-8")
        parts = text.split("---", 2)
        self.assertGreaterEqual(len(parts), 3)
        frontmatter = parts[1]
        self.assertRegex(frontmatter, r"(?m)^name:\s*[a-z0-9-]+\s*$")
        self.assertRegex(frontmatter, r"(?m)^description:\s*\".+\"\s*$")
        description = re.search(r'(?m)^description:\s*"(.*)"\s*$', frontmatter)
        self.assertIsNotNone(description)
        self.assertIn("Use for", description.group(1))
        self.assertIn("Not for", description.group(1))
        for heading in ("## Workflow", "## Validation", "## Failure modes"):
            self.assertIn(heading, text)
        self.assertIn("/input/case.json", text)
        self.assertIn("/app/output/result.json", text)
        self.assertIn("<available_image_edit_tool>", text)
        self.assertIn("do not mark the case completed", text)
        self.assertIn("overall partial/blocked", text)

    def test_submission_has_all_three_required_sections(self) -> None:
        text = (ROOT / "SUBMISSION.md").read_text(encoding="utf-8")
        for heading in ("# 好任务", "# 好作品", "# 好效果"):
            self.assertIn(heading, text)
        self.assertIn("尚未在 Harbor 运行时执行真实案例", text)

    def test_reusable_config_template_is_explicitly_unresolved(self) -> None:
        template = json.loads(
            (ROOT / "references" / "reusable-style-config.template.json").read_text(
                encoding="utf-8"
            )
        )
        self.assertIn("Template only", template["_template_notice"])
        self.assertTrue(template["case_id"].startswith("<copy exact"))
        self.assertEqual(template["asset_to_stage"][0]["mapping_status"], "unresolved")
        self.assertEqual(template["asset_to_stage"][0]["confidence"], "unresolved")
        self.assertIn("science_invariants", template["style_lock"])

    def test_synthetic_svg_xml_structure_only(self) -> None:
        # Synthetic fixture for parser sanity only; it is not a scientific figure or render.
        synthetic_svg = (
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 20 20">'
            '<g id="synthetic-object"><circle cx="10" cy="10" r="3"/></g>'
            '</svg>'
        )
        root = ET.fromstring(synthetic_svg)
        self.assertEqual(root.tag, "{http://www.w3.org/2000/svg}svg")
        group = root.find("{http://www.w3.org/2000/svg}g")
        self.assertIsNotNone(group)
        self.assertEqual(group.attrib["id"], "synthetic-object")

    def test_synthetic_contract_copy_preserves_case_id_and_contract(self) -> None:
        # A synthetic in-memory example checks the intended invariant, not a real case.
        source = {
            "case_id": "SYNTHETIC_ONLY",
            "output_contract": {
                "required_artifacts": ["figure.svg"],
                "status_enum": ["completed", "partial", "blocked"],
            },
        }
        result = {
            "case_id": source["case_id"],
            "output_contract": source["output_contract"],
            "status": "partial",
        }
        self.assertEqual(result["case_id"], source["case_id"])
        self.assertEqual(result["output_contract"], source["output_contract"])
        self.assertIn(result["status"], source["output_contract"]["status_enum"])


if __name__ == "__main__":
    unittest.main()
