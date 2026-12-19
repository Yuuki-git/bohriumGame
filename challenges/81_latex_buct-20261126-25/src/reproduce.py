#!/usr/bin/env python3
"""Read-only static LaTeX reference/label diagnostics; never repairs source."""
from __future__ import annotations
import argparse, hashlib, json, os, re, stat, sys
from collections import defaultdict
from pathlib import Path
from typing import Any

CHALLENGE_ID = "buct-20261126-25"
MAX_INPUT_BYTES = 2 * 1024 * 1024
LABEL = re.compile(r"\\label\s*\{([^{}]+)\}")
REF = re.compile(r"\\(?:ref|eqref|autoref|cref|Cref)\s*\{([^{}]+)\}")
BEGIN = re.compile(r"\\begin\s*\{([^{}]+)\}")
END = re.compile(r"\\end\s*\{([^{}]+)\}")
MATH_ENV_PREFIXES = ("align", "equation", "gather", "multline", "flalign", "eqnarray", "math", "displaymath")

def _loc(text: str, offset: int) -> dict[str, int]:
    line = text.count("\n", 0, offset) + 1
    last = text.rfind("\n", 0, offset)
    return {"line": line, "column": offset - last}

def analyze(source: str) -> dict[str, Any]:
    labels: dict[str, list[dict[str, Any]]] = defaultdict(list)
    refs: list[dict[str, Any]] = []
    diagnostics: list[dict[str, Any]] = []
    for match in LABEL.finditer(source):
        labels[match.group(1)].append({"key": match.group(1), **_loc(source, match.start())})
    for match in REF.finditer(source):
        command = re.match(r"\\[A-Za-z]+", match.group(0))
        refs.append({"key": match.group(1), "command": command.group(0) if command else None,
                     **_loc(source, match.start())})
    for key, occurrences in labels.items():
        if len(occurrences) > 1:
            diagnostics.append({"kind": "duplicate_label", "key": key, "locations": occurrences,
                                "severity": "error", "automatic_fix": "not_attempted"})
    for ref in refs:
        if ref["key"] not in labels:
            diagnostics.append({"kind": "undefined_reference", "key": ref["key"],
                                "location": {"line": ref["line"], "column": ref["column"]},
                                "severity": "error", "automatic_fix": "not_attempted"})
    env_stack: list[tuple[str, int]] = []
    for line_number, line in enumerate(source.splitlines(), 1):
        code = re.split(r"(?<!\\)%", line, maxsplit=1)[0]
        for match in BEGIN.finditer(code):
            env_stack.append((match.group(1), line_number))
        in_math = any(any(name.startswith(prefix) for prefix in MATH_ENV_PREFIXES) for name, _ in env_stack)
        if "&" in code and not in_math:
            diagnostics.append({"kind": "alignment_tab_outside_detected_math_environment", "line": line_number,
                                "severity": "review", "automatic_fix": "not_attempted",
                                "note": "Heuristic only; macros and custom environments may change meaning."})
        for match in END.finditer(code):
            name = match.group(1)
            found = next((i for i in range(len(env_stack)-1, -1, -1) if env_stack[i][0] == name), None)
            if found is None:
                diagnostics.append({"kind": "unmatched_end_environment", "environment": name,
                                    "line": line_number, "severity": "error", "automatic_fix": "not_attempted"})
            else:
                env_stack = env_stack[:found]
    for name, line_number in env_stack:
        diagnostics.append({"kind": "unclosed_begin_environment", "environment": name,
                            "line": line_number, "severity": "error", "automatic_fix": "not_attempted"})
    return {"label_occurrences": sum(map(len, labels.values()), 0), "unique_label_count": len(labels),
            "labels": dict(labels), "reference_occurrences": len(refs), "references": refs,
            "diagnostics": diagnostics, "repair_policy": "diagnostics_only_no_source_rewrite_or_renumbering",
            "scope_note": "No TeX compiler or semantic mathematics validator was run."}

def validate(payload: Any) -> dict[str, Any]:
    errors: list[str] = []
    if not isinstance(payload, dict):
        return {"schema_version": "local-latex-reference-report/1.0", "challenge_id": CHALLENGE_ID,
                "status": "invalid_local_input", "errors": ["top_level_object_required"]}
    source = payload.get("source_latex")
    if not isinstance(source, str) or not source.strip():
        errors.append("source_latex_missing")
    report = {"schema_version": "local-latex-reference-report/1.0", "challenge_id": CHALLENGE_ID,
              "status": "valid_local_analysis" if not errors else "invalid_local_input",
              "case_findings_claimed": False, "score": None, "errors": errors}
    for key in ("case_id", "output_contract"):
        if key in payload:
            report[key] = payload[key]
    if not errors:
        data = source.encode("utf-8")
        report["input"] = {"sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data)}
        report["analysis"] = analyze(source)
    return report

def _no_reparse(path: Path) -> None:
    absolute = Path(os.path.abspath(str(path)))
    current = Path(absolute.anchor)
    for part in absolute.parts[1:]:
        current = current / part
        try:
            info = current.lstat()
        except FileNotFoundError:
            continue
        if stat.S_ISLNK(info.st_mode) or (getattr(info, "st_file_attributes", 0) & 0x400):
            raise ValueError(f"symlink_or_reparse_component:{current}")

def write_new(path: Path, text: str) -> None:
    output = Path(os.path.abspath(str(path)))
    if not output.parent.is_dir():
        raise ValueError("output_parent_must_already_exist")
    _no_reparse(output.parent); _no_reparse(output)
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    descriptor = os.open(output, flags, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as stream:
        stream.write(text)

def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True)
    parser.add_argument("--output")
    args = parser.parse_args(argv)
    try:
        input_path = Path(args.input).expanduser(); _no_reparse(input_path); input_path = input_path.resolve(strict=True)
        if input_path.stat().st_size > MAX_INPUT_BYTES:
            raise ValueError("input_exceeds_2MiB_limit")
        payload = json.loads(input_path.read_text(encoding="utf-8"))
        report = validate(payload)
        rendered = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
        if args.output:
            output = Path(args.output).expanduser()
            if output.resolve(strict=False) == input_path:
                raise ValueError("refusing_to_overwrite_input")
            write_new(output, rendered)
        else:
            sys.stdout.write(rendered)
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as exc:
        print(f"error: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2
    return 0 if report["status"] == "valid_local_analysis" else 2

if __name__ == "__main__":
    raise SystemExit(main())
