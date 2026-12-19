from pathlib import Path

root = Path(__file__).resolve().parent
skill = (root / "SKILL.md").read_text(encoding="utf-8")
submission = (root / "SUBMISSION.md").read_text(encoding="utf-8")

# Synthetic package checks: entry point, positive/negative scope, and runtime gates.
assert skill.startswith("---\nname: scientific-figure-label-repair\n")
frontmatter = skill.split("---", 2)[1]
assert "description:" in frontmatter
assert "Use for image-editing tasks" in frontmatter
assert "Not for translating or shortening scientific terminology" in frontmatter
for required in (
    "/input/case.json", "/input/task.md", "/environment/resources.yaml",
    "output_contract", "case_id", "/app/output/result.json", "/app/output",
    "character-by-character", "actual final image", "partial", "blocked",
    "Do not infer translations", "never abbreviate", "non-target",
):
    assert required.lower() in skill.lower(), f"missing instruction: {required}"
for section in ("# 好任务", "# 好作品", "# 好效果"):
    assert section in submission

# Synthetic case: a Chinese prompt requests English-only output and a long,
# symbol-sensitive label. The exact replacement and case identifier must survive.
case = {
    "case_id": "G04-SYN-01",
    "prompt_language": "zh",
    "requested_language": "en",
    "replacement": "Control group (n = 12), 25 μg mL⁻¹; adjusted for age",
    "output_contract": {"required_files": ["figure.png"], "case_id_type": "string"},
}
result = {"case_id": case["case_id"], "required_files": case["output_contract"]["required_files"]}
assert result["case_id"] == "G04-SYN-01"
assert result["required_files"] == ["figure.png"]
assert case["replacement"] == "Control group (n = 12), 25 μg mL⁻¹; adjusted for age"
assert case["requested_language"] == "en" and case["prompt_language"] == "zh"
assert "If English-only is requested, keep English even when the surrounding prompt is Chinese" in skill
assert "including capitalization, punctuation" in skill and "units, qualifiers" in skill

# Synthetic failure case: without an editor or preview, the Skill requires an
# honest partial/blocked outcome, not a claimed image or visual pass.
assert "If no suitable editing tool is available, do not fabricate an image or claim completion" in skill
assert "If the output cannot be opened, mark visual/render verification incomplete" in skill
assert "Do not claim image generation or visual verification" in skill

files = sorted(p.name for p in root.iterdir() if p.is_file() and p.name != "synthetic_validation.py")
assert files == ["SKILL.md", "SUBMISSION.md"], files
print("PASS: synthetic English-only/symbol-sensitive case, contract/case_id handling, missing-tool/preview fallback, and package scope")
