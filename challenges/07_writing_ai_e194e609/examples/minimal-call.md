# Minimal invocation (interface example only)

This file contains no official case content, manuscript passage, answer, citation, or platform result. Bracketed text is explanatory placeholder and must never be copied as a case answer.

## Runtime inputs

- `/input/case.json` and `/input/task.md` define the actual task and output contract.
- `/input/` contains the real manuscript, supporting evidence, and tools/resources manifest, when supplied.
- The agent must inspect the actual numbered yellow highlights and surrounding context. A text-only excerpt does not prove what was highlighted in the Word file.

## Example request

> Apply the loaded fidelity-preserving rewrite Skill to the targets explicitly numbered and highlighted in this case. Read the original contract and all inputs first. Return one paste-ready replacement and one source-linked fidelity checklist for each assigned E-ID, without editing surrounding unnumbered paragraphs. Preserve facts, citations, study status, evidence relation, and claim strength; if a passage is already clear, keep it and explain why. Follow the exact live output schema.

## Output outline (not JSON / not a result)

- `case_id`: `[copy exact value from actual case]`
- `result`: `[one replacement per assigned E-ID + matching fidelity checklist, in contract-required shape]`
- `evidence`: `[actual manuscript/source anchors inspected for each target]`
- `status`: `[actual contract-allowed value; explain incomplete target/tool/input]`
- `uncertainties`: `[specific unresolved claims, marks, or source conflicts; do not invent a default]`

The actual run may require other fields or a different nesting. Preserve those exactly. Never place this outline, placeholder text, or an official-case answer into the submitted Skill package.