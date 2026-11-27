#!/usr/bin/env python3
"""Stage 2 Project Inspector: DAG builder, engine/bib selector, static hazard scanner, and baseline invariant recorder."""

import sys

sys.dont_write_bytecode = True

import argparse
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

from common import (
    DEFAULT_INPUT_DIR,
    DEFAULT_WORK_DIR,
    VERBATIM_ENVS,
    batch_kpsewhich,
    extract_all_numeric_tokens,
    extract_brace_group,
    extract_bracket_group,
    extract_macro_calls,
    extract_markdown_table_numbers,
    extract_tabular_numbers,
    find_unescaped_percent,
    get_or_probe_toolchain,
    line_number_at,
    read_json,
    read_text_safe,
    rel_posix,
    strip_latex_comments,
    utc_now_iso,
    write_json,
)

CJK_CHAR_RE = re.compile(r"[\u4e00-\u9fff\u3400-\u4dbf\uf900-\ufaff]")
DISPLAY_MATH_CONTAINERS = {"equation", "equation*", "align", "align*", "gather", "gather*", "multline", "multline*", "flalign", "flalign*"}
MULTI_LINE_OUTER_MATH = {"align", "align*", "gather", "gather*", "multline", "multline*", "flalign", "flalign*"}
FLOAT_ENVS = {"figure", "figure*", "table", "table*", "longtable", "sidewaystable", "sidewaysfigure"}
GRAPHIC_EXTENSIONS = ("", ".pdf", ".png", ".jpg", ".jpeg", ".eps")


def _score_root_candidate(path: Path, rel: str, uncommented: str, explicit_main: Optional[str]) -> int:
    score = 0
    if explicit_main and (rel == explicit_main or path.name == explicit_main):
        score += 100
    stem = path.stem.lower()
    if stem in {"main", "paper", "manuscript", "article", "thesis", "report"}:
        score += 35
    if any(w in stem for w in ("sample", "example", "template_demo", "instruction", "guide")):
        score -= 20
    if "\\begin{document}" in uncommented and "\\end{document}" in uncommented:
        score += 20
    for m in extract_macro_calls(uncommented, ["documentclass"], num_args=1):
        cls_name = m["args"][0].strip()
        if cls_name == "subfiles":
            score -= 40
    inc_calls = extract_macro_calls(uncommented, ["input", "include", "subfile"], num_args=1)
    score += 5 * len(inc_calls)
    if "/" not in rel:
        score += 5
    return score


def resolve_tex_include(base_dir: Path, project_dir: Path, raw_target: str) -> Optional[Path]:
    t = raw_target.strip().strip('"').strip("'")
    if not t:
        return None
    candidates: List[Path] = []
    for root in (base_dir, project_dir):
        candidates.append(root / t)
        if not Path(t).suffix:
            candidates.append(root / f"{t}.tex")
    for c in candidates:
        if c.exists() and c.is_file():
            return c.resolve()
    return None


def parse_colspec_count(colspec: str) -> Optional[int]:
    """Expand *{N}{spec} and count effective tabular columns."""
    s = colspec
    # Expand *{N}{body} iteratively (handle nested multipliers)
    for _ in range(8):
        m = re.search(r"\*\s*\{\s*(\d+)\s*\}\s*\{", s)
        if not m:
            break
        count = int(m.group(1))
        brace_open = m.end() - 1
        inner, after = extract_brace_group(s, brace_open)
        if inner is None:
            return None
        s = s[: m.start()] + (inner * count) + s[after:]

    cols = 0
    i = 0
    n = len(s)
    while i < n:
        ch = s[i]
        if ch.isspace() or ch in "|!":
            if ch == "!" and i + 1 < n and s[i + 1] == "{":
                _, i = extract_brace_group(s, i + 1)
                continue
            i += 1
            continue
        if ch in "@><":
            j = i + 1
            while j < n and s[j].isspace():
                j += 1
            if j < n and s[j] == "{":
                _, i = extract_brace_group(s, j)
                continue
            i += 1
            continue
        if ch in "pmb":
            cols += 1
            j = i + 1
            while j < n and s[j].isspace():
                j += 1
            if j < n and s[j] == "{":
                _, i = extract_brace_group(s, j)
                continue
            i += 1
            continue
        if ch in "wW":
            cols += 1
            j = i + 1
            for _ in range(2):
                while j < n and s[j].isspace():
                    j += 1
                if j < n and s[j] == "{":
                    _, j = extract_brace_group(s, j)
            i = j
            continue
        if ch == "S":
            cols += 1
            j = i + 1
            while j < n and s[j].isspace():
                j += 1
            if j < n and s[j] == "[":
                _, i = extract_bracket_group(s, j)
                continue
            i += 1
            continue
        if ch in "lcrXYLCRdN":
            cols += 1
            i += 1
            continue
        if ch == "{":
            _, i = extract_brace_group(s, i)
            continue
        if ch == "[":
            _, i = extract_bracket_group(s, i)
            continue
        i += 1
    return cols if cols > 0 else None


def _mask_nested_alignment_envs(body: str) -> str:
    """Replace nested tabular/array/matrix/aligned blocks with same-line-count placeholders."""
    nested_pat = re.compile(
        r"\\begin\s*\{\s*(tabular\*?|tabularx|array|matrix|pmatrix|bmatrix|Bmatrix|vmatrix|Vmatrix|aligned|split|cases|subarray)\s*\}(.*?)\\end\s*\{\s*\1\s*\}",
        re.DOTALL,
    )

    def _repl(m: re.Match) -> str:
        newlines = m.group(0).count("\n")
        return "NESTED_ENV_BLOCK" + ("\n" * newlines)

    prev = None
    cur = body
    while prev != cur:
        prev = cur
        cur = nested_pat.sub(_repl, cur)
    return cur


def _split_tabular_rows(masked_body: str, base_line: int) -> List[Tuple[int, str]]:
    """Split outer tabular body by unescaped '\\\\' at brace depth 0, preserving line numbers."""
    rows: List[Tuple[int, str]] = []
    depth = 0
    i = 0
    n = len(masked_body)
    cur_chars: List[str] = []
    cur_start_line = base_line
    cur_line = base_line
    row_started = False

    while i < n:
        ch = masked_body[i]
        if ch == "\n":
            cur_line += 1
            cur_chars.append(ch)
            i += 1
            continue
        if ch == "\\" and i + 1 < n:
            nxt = masked_body[i + 1]
            if nxt == "\\" and depth == 0:
                j = i + 2
                if j < n and masked_body[j] == "*":
                    j += 1
                while j < n and masked_body[j] in " \t":
                    j += 1
                if j < n and masked_body[j] == "[":
                    _, j = extract_bracket_group(masked_body, j)
                rows.append((cur_start_line, "".join(cur_chars)))
                cur_chars = []
                row_started = False
                i = j
                continue
            else:
                if not row_started and not ch.isspace():
                    cur_start_line = cur_line
                    row_started = True
                cur_chars.append(masked_body[i : i + 2])
                i += 2
                continue
        if not row_started and not ch.isspace():
            cur_start_line = cur_line
            row_started = True
        if ch == "{":
            depth += 1
        elif ch == "}" and depth > 0:
            depth -= 1
        cur_chars.append(ch)
        i += 1

    if "".join(cur_chars).strip():
        rows.append((cur_start_line, "".join(cur_chars)))
    return rows


RULE_PREFIX_RE = re.compile(
    r"^\s*(?:"
    r"\\(?:toprule|midrule|bottomrule|hline|morecmidrules|endfirsthead|endhead|endfoot|endlastfoot)(?:\s*\[[^\]]*\])?(?![A-Za-z])"
    r"|\\(?:cline|cmidrule)\s*(?:\([^)]*\))?\s*\{[^}]*\}"
    r"|\\addlinespace(?:\s*\[[^\]]*\])?"
    r"|\\specialrule\s*\{[^}]*\}\s*\{[^}]*\}\s*\{[^}]*\}"
    r"|\\noalign\s*\{[^}]*\}"
    r")",
    re.DOTALL,
)


def check_tabular_environments(rel_file: str, uncommented: str) -> List[Dict[str, Any]]:
    """Check column count parity for every row of tabular/tabular*/tabularx/longtable."""
    hazards: List[Dict[str, Any]] = []
    begin_pat = re.compile(r"\\begin\s*\{\s*(tabular\*?|tabularx|longtable)\s*\}")

    pos = 0
    while True:
        m = begin_pat.search(uncommented, pos)
        if not m:
            break
        env_name = m.group(1)
        end_pat = re.compile(r"\\end\s*\{\s*" + re.escape(env_name) + r"\s*\}")
        m_end = end_pat.search(uncommented, m.end())
        if not m_end:
            pos = m.end()
            continue

        idx = m.end()
        while idx < m_end.start() and uncommented[idx].isspace():
            idx += 1
        if idx < m_end.start() and uncommented[idx] == "[":
            _, idx = extract_bracket_group(uncommented, idx)
        if env_name in ("tabular*", "tabularx"):
            while idx < m_end.start() and uncommented[idx].isspace():
                idx += 1
            if idx < m_end.start() and uncommented[idx] == "{":
                _, idx = extract_brace_group(uncommented, idx)
        while idx < m_end.start() and uncommented[idx].isspace():
            idx += 1
        colspec = None
        if idx < m_end.start() and uncommented[idx] == "{":
            colspec, idx = extract_brace_group(uncommented, idx)

        if colspec is not None:
            declared_cols = parse_colspec_count(colspec)
            if declared_cols:
                body = uncommented[idx : m_end.start()]
                base_line = line_number_at(uncommented, idx)
                masked = _mask_nested_alignment_envs(body)
                rows = _split_tabular_rows(masked, base_line)
                for r_line, r_raw in rows:
                    cleaned = r_raw
                    # Strip leading rule/booktabs/longtable header macros
                    while True:
                        rm = RULE_PREFIX_RE.match(cleaned)
                        if not rm:
                            break
                        cleaned = cleaned[rm.end() :]
                    # Longtable allows \caption{...}\label{...} full-row entries
                    if env_name == "longtable" and re.match(r"^\s*\\caption", cleaned):
                        continue
                    # Also strip trailing rule macros at end of final row without \\
                    cleaned_strip = re.sub(
                        r"(?:\\(?:bottomrule|hline|midrule|toprule)(?:\s*\[[^\]]*\])?\s*)+$",
                        "",
                        cleaned,
                    ).strip()
                    if not cleaned_strip:
                        continue

                    # Count unescaped '&' at depth 0
                    amps = 0
                    d = 0
                    k = 0
                    while k < len(cleaned_strip):
                        c = cleaned_strip[k]
                        if c == "\\":
                            k += 2
                            continue
                        if c == "{":
                            d += 1
                        elif c == "}" and d > 0:
                            d -= 1
                        elif c == "&" and d == 0:
                            amps += 1
                        k += 1

                    # Account for \multicolumn{N}{...}{...}
                    mc_extra = 0
                    for mc in re.finditer(r"\\multicolumn\s*\{\s*(\d+)\s*\}", cleaned_strip):
                        mc_extra += max(0, int(mc.group(1)) - 1)

                    eff_cols = 1 + amps + mc_extra
                    if eff_cols != declared_cols:
                        hazards.append(
                            {
                                "code": "E07_TABULAR_ALIGNMENT_OR_COLSPEC",
                                "severity": "error",
                                "file": rel_file,
                                "line": r_line,
                                "snippet": cleaned_strip.splitlines()[0][:120],
                                "message": (
                                    f"Row in '{env_name}' has {eff_cols} effective column(s), "
                                    f"but column specification '{{{colspec}}}' declares {declared_cols}."
                                ),
                                "suggested_fix": (
                                    "Match '&' cell separators (and \\multicolumn spans) to the declared column count, "
                                    "and check the previous line for an unescaped '%' eating '\\\\' or '&'."
                                ),
                            }
                        )
        pos = m_end.end()
    return hazards


def parse_bib_file(bib_path: Path, rel_bib: str) -> Tuple[Set[str], List[Dict[str, Any]]]:
    """Extract citation keys and syntax hazards from a .bib file."""
    text, _ = read_text_safe(bib_path)
    keys: Set[str] = set()
    hazards: List[Dict[str, Any]] = []

    entry_re = re.compile(r"@([A-Za-z]+)\s*([\{\(])")
    pos = 0
    n = len(text)
    while True:
        m = entry_re.search(text, pos)
        if not m:
            break
        etype = m.group(1).lower()
        open_ch = m.group(2)
        close_ch = "}" if open_ch == "{" else ")"
        line_no = line_number_at(text, m.start())

        # Scan balanced entry block
        depth = 1
        i = m.end()
        while i < n and depth > 0:
            if text[i] == "\\":
                i += 2
                continue
            if text[i] == open_ch:
                depth += 1
            elif text[i] == close_ch:
                depth -= 1
            i += 1
        block = text[m.end() : max(m.end(), i - 1)]
        if depth != 0:
            hazards.append(
                {
                    "code": "E11_BIBLIOGRAPHY_SYNTAX_OR_ENGINE",
                    "severity": "error",
                    "file": rel_bib,
                    "line": line_no,
                    "snippet": text[m.start() : min(n, m.start() + 80)].splitlines()[0],
                    "message": f"Unclosed '@{etype}' entry in '{rel_bib}' (unbalanced '{open_ch}...{close_ch}').",
                    "suggested_fix": f"Balance braces/parentheses in '@{etype}' starting at line {line_no}.",
                }
            )
        if etype not in {"comment", "preamble", "string"}:
            header_match = re.match(r"\s*([^,\s\{\}\(\)]+)\s*(,?)", block)
            if not header_match or header_match.group(2) != ",":
                hazards.append(
                    {
                        "code": "E11_BIBLIOGRAPHY_SYNTAX_OR_ENGINE",
                        "severity": "error",
                        "file": rel_bib,
                        "line": line_no,
                        "snippet": text[m.start() : min(n, m.start() + 80)].splitlines()[0],
                        "message": f"Malformed BibTeX entry header near line {line_no} (missing comma after citation key).",
                        "suggested_fix": "Ensure '@type{citekey,' has a valid key immediately followed by a comma.",
                    }
                )
            if header_match:
                key = header_match.group(1).strip()
                if key in keys:
                    hazards.append(
                        {
                            "code": "E11_BIBLIOGRAPHY_SYNTAX_OR_ENGINE",
                            "severity": "warning",
                            "file": rel_bib,
                            "line": line_no,
                            "snippet": f"@{etype}{{{key},",
                            "message": f"Duplicate BibTeX entry key '{key}' in '{rel_bib}'.",
                            "suggested_fix": f"Deduplicate or rename repeated entry key '{key}'.",
                        }
                    )
                keys.add(key)
        pos = i
    return keys, hazards


def scan_tex_hazards(rel_file: str, raw_text: str, uncommented: str, is_sty_or_cls: bool = False) -> List[Dict[str, Any]]:
    """Run static AST/token hazard checks on a single .tex/.sty/.cls file."""
    hazards: List[Dict[str, Any]] = []
    if is_sty_or_cls:
        return hazards

    raw_lines = raw_text.split("\n")
    in_verb: Optional[str] = None
    begin_re = re.compile(r"\\begin\s*\{\s*([^}]+)\s*\}")

    # 1. Unescaped '%' right after digits (classic '92.4% & ...' bug)
    for idx_zero, rline in enumerate(raw_lines):
        lno = idx_zero + 1
        if in_verb is not None:
            if re.search(r"\\end\s*\{\s*" + re.escape(in_verb) + r"\s*\}", rline):
                in_verb = None
            continue
        pct = find_unescaped_percent(rline)
        active = rline if pct == -1 else rline[:pct]
        for mb in begin_re.finditer(active):
            en = mb.group(1).strip()
            if en in VERBATIM_ENVS and not re.search(r"\\end\s*\{\s*" + re.escape(en) + r"\s*\}", active[mb.end() :]):
                in_verb = en
                break
        if pct > 0 and rline[pct - 1].isdigit():
            tail = rline[pct + 1 :].strip()
            hazards.append(
                {
                    "code": "E08_UNESCAPED_SPECIAL_OR_BRACE",
                    "severity": "error" if any(tok in tail for tok in ("&", "\\\\", "}", "$")) or tail else "warning",
                    "file": rel_file,
                    "line": lno,
                    "snippet": rline.strip()[:120],
                    "message": (
                        f"Unescaped '%' immediately following a digit ('{rline[max(0, pct-4):pct+1]}') "
                        "omits the percent sign and comments out the rest of the line."
                    ),
                    "suggested_fix": "Escape literal percent signs as '\\%' (e.g., '92.4\\%').",
                }
            )

    # 2. Environment stack, nested display math, and float \label before \caption
    token_re = re.compile(
        r"\\(begin|end)\s*\{\s*([^}]+)\s*\}|\\(caption|label)\*?(?![A-Za-z@])"
    )
    env_stack: List[Tuple[str, int, bool]] = []  # (env_name, start_line, seen_caption)
    for tm in token_re.finditer(uncommented):
        lno = line_number_at(uncommented, tm.start())
        if tm.group(1) == "begin":
            ename = tm.group(2).strip()
            # Check illegal nested outer display math (e.g. align inside equation)
            if ename in MULTI_LINE_OUTER_MATH:
                for outer_env, outer_line, _ in reversed(env_stack):
                    if outer_env in DISPLAY_MATH_CONTAINERS:
                        hazards.append(
                            {
                                "code": "E06_ILLEGAL_NESTED_OR_MATH_MODE",
                                "severity": "error",
                                "file": rel_file,
                                "line": lno,
                                "snippet": f"\\begin{{{ename}}} nested inside \\begin{{{outer_env}}} (line {outer_line})",
                                "message": (
                                    f"Outer display-math environment '{ename}' cannot be nested inside '{outer_env}'."
                                ),
                                "suggested_fix": (
                                    f"Replace inner '\\begin{{{ename}}}...\\end{{{ename}}}' with '\\begin{{aligned}}...\\end{{aligned}}' "
                                    f"(or '\\begin{{split}}...\\end{{split}}'), or use standalone '\\begin{{{ename}}}' without outer '{outer_env}'."
                                ),
                            }
                        )
                        break
            env_stack.append((ename, lno, False))
        elif tm.group(1) == "end":
            ename = tm.group(2).strip()
            if not env_stack:
                hazards.append(
                    {
                        "code": "E08_UNESCAPED_SPECIAL_OR_BRACE",
                        "severity": "error",
                        "file": rel_file,
                        "line": lno,
                        "snippet": f"\\end{{{ename}}}",
                        "message": f"Unmatched '\\end{{{ename}}}' with no corresponding '\\begin'.",
                        "suggested_fix": f"Remove stray '\\end{{{ename}}}' or add matching '\\begin{{{ename}}}'.",
                    }
                )
            else:
                top_env, top_line, _ = env_stack[-1]
                if top_env == ename:
                    env_stack.pop()
                else:
                    hazards.append(
                        {
                            "code": "E08_UNESCAPED_SPECIAL_OR_BRACE",
                            "severity": "error",
                            "file": rel_file,
                            "line": lno,
                            "snippet": f"\\begin{{{top_env}}} (line {top_line}) ... \\end{{{ename}}}",
                            "message": f"Environment mismatch: '\\begin{{{top_env}}}' at line {top_line} closed by '\\end{{{ename}}}' at line {lno}.",
                            "suggested_fix": f"Close '{top_env}' with '\\end{{{top_env}}}' before closing '{ename}'.",
                        }
                    )
                    # Recover stack if outer matches
                    for back_idx in range(len(env_stack) - 1, -1, -1):
                        if env_stack[back_idx][0] == ename:
                            del env_stack[back_idx:]
                            break
        elif tm.group(3) == "caption":
            for s_idx in range(len(env_stack) - 1, -1, -1):
                if env_stack[s_idx][0] in FLOAT_ENVS:
                    en, el, _ = env_stack[s_idx]
                    env_stack[s_idx] = (en, el, True)
                    break
        elif tm.group(3) == "label":
            # Extract label key if present
            lbl_calls = extract_macro_calls(uncommented[tm.start() : min(len(uncommented), tm.start() + 120)], ["label"], num_args=1)
            lbl_key = lbl_calls[0]["args"][0].strip() if lbl_calls else "unknown"
            # Ignore labels inside inner equation/subfloat inside a float if equation is on stack above float
            inner_math = False
            for s_idx in range(len(env_stack) - 1, -1, -1):
                if env_stack[s_idx][0] in DISPLAY_MATH_CONTAINERS:
                    inner_math = True
                    break
                if env_stack[s_idx][0] in FLOAT_ENVS:
                    if not env_stack[s_idx][2] and not inner_math:
                        hazards.append(
                            {
                                "code": "E10_FLOAT_LABEL_CAPTION_ORDER",
                                "severity": "error",
                                "file": rel_file,
                                "line": lno,
                                "snippet": f"\\label{{{lbl_key}}} placed before \\caption in {env_stack[s_idx][0]}",
                                "message": (
                                    f"'\\label{{{lbl_key}}}' appears BEFORE '\\caption{{...}}' inside '{env_stack[s_idx][0]}' "
                                    "(started at line "
                                    f"{env_stack[s_idx][1]}); '\\ref{{{lbl_key}}}' will point to the section number instead of the float number!"
                                ),
                                "suggested_fix": f"Move '\\label{{{lbl_key}}}' AFTER '\\caption{{...}}' (or inside '\\caption{{...}}').",
                            }
                        )
                    break

    for unclosed_env, unclosed_line, _ in env_stack:
        hazards.append(
            {
                "code": "E08_UNESCAPED_SPECIAL_OR_BRACE",
                "severity": "error",
                "file": rel_file,
                "line": unclosed_line,
                "snippet": f"\\begin{{{unclosed_env}}}",
                "message": f"Unclosed environment '\\begin{{{unclosed_env}}}' opened at line {unclosed_line}.",
                "suggested_fix": f"Add matching '\\end{{{unclosed_env}}}'.",
            }
        )

    # 3. Brace balance check (outside verbatim)
    clean_no_verb = strip_latex_comments(raw_text, keep_lines=True, blank_verbatim=True)
    brace_stack: List[int] = []
    i = 0
    n_clean = len(clean_no_verb)
    while i < n_clean:
        ch = clean_no_verb[i]
        if ch == "\\":
            i += 2
            continue
        if ch == "{":
            brace_stack.append(line_number_at(clean_no_verb, i))
        elif ch == "}":
            if not brace_stack:
                lno = line_number_at(clean_no_verb, i)
                hazards.append(
                    {
                        "code": "E08_UNESCAPED_SPECIAL_OR_BRACE",
                        "severity": "error",
                        "file": rel_file,
                        "line": lno,
                        "snippet": clean_no_verb.splitlines()[lno - 1].strip()[:100],
                        "message": f"Extra closing brace '}}' at line {lno}.",
                        "suggested_fix": "Remove stray '}' or add the missing opening '{'.",
                    }
                )
            else:
                brace_stack.pop()
        i += 1
    for open_lno in brace_stack[:5]:
        hazards.append(
            {
                "code": "E08_UNESCAPED_SPECIAL_OR_BRACE",
                "severity": "error",
                "file": rel_file,
                "line": open_lno,
                "snippet": clean_no_verb.splitlines()[open_lno - 1].strip()[:100],
                "message": f"Unclosed opening brace '{{' starting at line {open_lno}.",
                "suggested_fix": "Close the brace group with '}'.",
            }
        )

    # 4. \left / \right delimiter balance
    left_count = len(re.findall(r"\\left(?![A-Za-z@])", clean_no_verb))
    right_count = len(re.findall(r"\\right(?![A-Za-z@])", clean_no_verb))
    if left_count != right_count:
        hazards.append(
            {
                "code": "E06_ILLEGAL_NESTED_OR_MATH_MODE",
                "severity": "error",
                "file": rel_file,
                "line": 1,
                "snippet": f"\\left count={left_count}, \\right count={right_count}",
                "message": f"Unbalanced '\\left' ({left_count}) vs '\\right' ({right_count}) math delimiters in '{rel_file}'.",
                "suggested_fix": "Pair every '\\left' with a matching '\\right' (use '\\right.' for an invisible delimiter).",
            }
        )

    # 5. Tabular column parity
    hazards.extend(check_tabular_environments(rel_file, clean_no_verb))

    # 6. Abusive \resizebox shrinking check
    for rb in extract_macro_calls(clean_no_verb, ["resizebox"], num_args=2):
        w_arg = rb["args"][0].strip()
        m_fac = re.match(r"^([0-9]*\.?[0-9]+)\s*\\(?:textwidth|linewidth|columnwidth)$", w_arg)
        if m_fac and float(m_fac.group(1)) < 0.65:
            hazards.append(
                {
                    "code": "E13_LAYOUT_OVERFLOW_OR_RESIZE_ABUSE",
                    "severity": "warning",
                    "file": rel_file,
                    "line": rb["line"],
                    "snippet": f"\\resizebox{{{w_arg}}}{{{rb['args'][1]}}}",
                    "message": (
                        f"Extreme '\\resizebox{{{w_arg}}}' shrinks content below 0.65\\textwidth, causing illegible micro-fonts."
                    ),
                    "suggested_fix": "Use 'tabularx', '\\small'/'\\footnotesize', reduced '\\tabcolsep', or multi-line 'p{...}' columns instead of extreme \\resizebox.",
                }
            )
    return hazards


def extract_invariants_from_tree(root_dir: Path, extra_dirs: Optional[List[Path]] = None) -> Dict[str, Any]:
    """Compute structural & factual invariants from a project/snapshot directory."""
    tex_files = [p for p in sorted(root_dir.rglob("*.tex")) if p.is_file() and "case.json" != p.name]
    cls_files = [p for p in sorted(root_dir.rglob("*.cls")) if p.is_file()]
    bib_files = [p for p in sorted(root_dir.rglob("*.bib")) if p.is_file()]
    md_files = [p for p in sorted(root_dir.rglob("*")) if p.is_file() and p.suffix.lower() in {".md", ".txt"} and p.name != "task.md"]
    if extra_dirs:
        for ed in extra_dirs:
            if ed.exists():
                md_files.extend([p for p in sorted(ed.rglob("*")) if p.is_file() and p.suffix.lower() in {".md", ".txt"} and p.name != "task.md"])

    docclasses: List[Dict[str, Any]] = []
    active_inputs: List[str] = []
    sections: List[str] = []
    eq_count = 0
    eq_labels: List[str] = []
    float_count = 0
    float_labels: List[str] = []
    cite_call_count = 0
    cited_keys: List[str] = []
    uncommented_table_nums: List[str] = []
    raw_numbers: Set[str] = set()

    for tf in tex_files:
        raw, _ = read_text_safe(tf)
        raw_numbers |= extract_all_numeric_tokens(raw)
        uncom = strip_latex_comments(raw, keep_lines=True, blank_verbatim=True)
        rel = rel_posix(tf, root_dir)

        for dc in extract_macro_calls(uncom, ["documentclass"], num_args=1):
            cls_val = dc["args"][0].strip()
            if cls_val != "subfiles":
                docclasses.append({"file": rel, "class": cls_val, "options": dc["opt"] or ""})

        for inc in extract_macro_calls(uncom, ["input", "include", "subfile"], num_args=1):
            active_inputs.append(inc["args"][0].strip())

        for sec in extract_macro_calls(uncom, ["section", "subsection"], num_args=1):
            sections.append(re.sub(r"\s+", " ", sec["args"][0]).strip())

        # Count outer (top-level) display-math blocks so repairing illegal nested align-inside-equation
        # into aligned-inside-equation preserves the true display-math block count (1 -> 1, not 2 -> 1).
        math_depth = 0
        for mm in re.finditer(
            r"\\(begin|end)\s*\{\s*(equation\*?|align\*?|gather\*?|multline\*?|flalign\*?)\s*\}|\\(\[|\])",
            uncom,
        ):
            if mm.group(1) == "begin" or mm.group(3) == "[":
                if math_depth == 0:
                    eq_count += 1
                math_depth += 1
            else:
                math_depth = max(0, math_depth - 1)

        float_count += len(
            re.findall(r"\\begin\s*\{\s*(?:table\*?|figure\*?|longtable)\s*\}", uncom)
        )

        for lbl in extract_macro_calls(uncom, ["label"], num_args=1):
            k = lbl["args"][0].strip()
            if k.startswith(("eq:", "eqn:")):
                eq_labels.append(k)
            elif k.startswith(("tab:", "fig:", "tbl:")):
                float_labels.append(k)

        for cm in extract_macro_calls(
            uncom,
            ["cite", "citet", "citep", "parencite", "textcite", "autocite", "citeauthor", "citeyear"],
            num_args=1,
        ):
            keys_here = [x.strip() for x in cm["args"][0].split(",") if x.strip()]
            cite_call_count += len(keys_here)
            cited_keys.extend(keys_here)

        uncommented_table_nums.extend(extract_tabular_numbers(uncom))

    # Also extract invariants from Markdown/text drafts when migrating/authoring
    md_sections: List[str] = []
    md_table_nums: List[str] = []
    md_eq_blocks = 0
    for mf in md_files:
        mtxt, _ = read_text_safe(mf)
        raw_numbers |= extract_all_numeric_tokens(mtxt)
        md_table_nums.extend(extract_markdown_table_numbers(mtxt))
        for ln in mtxt.splitlines():
            hm = re.match(r"^\s*#{1,3}\s+(.+)$", ln)
            if hm:
                md_sections.append(hm.group(1).strip())
        md_eq_blocks += len(re.findall(r"\$\$.*?\$\$", mtxt, re.DOTALL))

    for bf in bib_files:
        btxt, _ = read_text_safe(bf)
        raw_numbers |= extract_all_numeric_tokens(btxt)

    # Detect custom .cls mandatory macros if local .cls exists
    custom_cls_names = [c.stem for c in cls_files]
    custom_cls_macros: Dict[str, List[str]] = {}
    for cf in cls_files:
        ctxt, _ = read_text_safe(cf)
        req_macros: List[str] = []
        for cand_macro in ("keywords", "affiliation", "institute", "corrauthor", "runningtitle", "funding", "journalname", "papertype"):
            if re.search(r"\\(?:newcommand|def|DeclareRobustCommand)\*?\s*\{?\\" + cand_macro + r"(?![A-Za-z@])", ctxt):
                # Check if .cls checks emptiness / prints error or renders it in \maketitle
                if re.search(r"ClassError|ClassWarning|@maketitle|maketitle", ctxt):
                    req_macros.append(cand_macro)
        custom_cls_macros[cf.stem] = req_macros

    target_class = None
    if docclasses:
        target_class = docclasses[0]["class"]
    elif custom_cls_names:
        target_class = custom_cls_names[0]

    effective_table_nums = sorted(set(uncommented_table_nums) | set(md_table_nums))

    return {
        "computed_at": utc_now_iso(),
        "source_root": root_dir.as_posix(),
        "target_documentclass": target_class,
        "documentclass_declarations": docclasses,
        "local_cls_files": custom_cls_names,
        "custom_cls_macros": custom_cls_macros,
        "active_inputs": sorted(set(active_inputs)),
        "section_count": len(sections) if sections else max(0, len(md_sections) - 1),
        "sections": sections or md_sections,
        "equation_count": eq_count if eq_count > 0 else md_eq_blocks,
        "equation_labels": sorted(set(eq_labels)),
        "float_count": float_count if float_count > 0 else (1 if md_table_nums else 0),
        "float_labels": sorted(set(float_labels)),
        "citation_call_count": cite_call_count,
        "cited_keys": sorted(set(cited_keys)),
        "baseline_uncommented_table_numbers": effective_table_nums,
        "raw_source_numbers": sorted(raw_numbers),
    }


def inspect_project(
    work_dir: Path,
    input_dir: Optional[Path] = None,
    explicit_main: Optional[str] = None,
    simulate_no_compiler: bool = False,
    refresh_baseline: bool = False,
) -> Dict[str, Any]:
    project_dir = work_dir / "project"
    snapshot_dir = work_dir / "original_snapshot"
    materials_dir = work_dir / "materials"

    toolchain = get_or_probe_toolchain(work_dir, simulate_no_compiler=simulate_no_compiler)

    case_data: Dict[str, Any] = {}
    for cand_case in [
        (input_dir / "case.json") if input_dir else None,
        snapshot_dir / "case.json",
    ]:
        if cand_case and cand_case.exists():
            try:
                case_data = read_json(cand_case)
                break
            except Exception:
                pass

    cfg_main = explicit_main or case_data.get("main_tex") or case_data.get("entrypoint")
    all_tex = [p for p in sorted(project_dir.rglob("*.tex")) if p.is_file()] if project_dir.exists() else []
    all_cls = [p for p in sorted(project_dir.rglob("*.cls")) if p.is_file()] if project_dir.exists() else []
    all_sty = [p for p in sorted(project_dir.rglob("*.sty")) if p.is_file()] if project_dir.exists() else []
    all_bst = [p for p in sorted(project_dir.rglob("*.bst")) if p.is_file()] if project_dir.exists() else []
    all_bib = [p for p in sorted(project_dir.rglob("*.bib")) if p.is_file()] if project_dir.exists() else []

    tex_cache: Dict[str, Tuple[Path, str, str]] = {}
    root_candidates: List[Tuple[int, str, Path]] = []
    for tf in all_tex:
        raw, _ = read_text_safe(tf)
        uncom = strip_latex_comments(raw, keep_lines=True)
        rel = rel_posix(tf, project_dir)
        tex_cache[rel] = (tf, raw, uncom)
        if extract_macro_calls(uncom, ["documentclass"], num_args=1):
            sc = _score_root_candidate(tf, rel, uncom, cfg_main)
            root_candidates.append((sc, rel, tf))

    root_candidates.sort(key=lambda x: (-x[0], x[1]))
    main_rel: Optional[str] = root_candidates[0][1] if root_candidates else None
    main_path: Optional[Path] = root_candidates[0][2] if root_candidates else None
    tex_base_dir = main_path.parent if main_path else project_dir

    # Build DAG starting from main_tex (or scan all .tex if no main yet)
    dag_edges: List[Dict[str, Any]] = []
    active_tex_rels: List[str] = []
    hazards: List[Dict[str, Any]] = []
    commented_inputs: List[Dict[str, Any]] = []

    visited: Set[str] = set()

    def _walk(rel_f: str) -> None:
        if rel_f in visited or rel_f not in tex_cache:
            return
        visited.add(rel_f)
        active_tex_rels.append(rel_f)
        fpath, raw, uncom = tex_cache[rel_f]

        # Detect commented-out \input / \include lines
        for idx_z, rline in enumerate(raw.split("\n")):
            pct = find_unescaped_percent(rline)
            if pct != -1:
                comment_part = rline[pct + 1 :]
                for cm_inc in re.finditer(r"\\(input|include|subfile)\s*\{\s*([^}]+)\s*\}", comment_part):
                    commented_inputs.append(
                        {
                            "file": rel_f,
                            "line": idx_z + 1,
                            "macro": cm_inc.group(1),
                            "target": cm_inc.group(2).strip(),
                        }
                    )

        for inc in extract_macro_calls(uncom, ["input", "include", "subfile"], num_args=1):
            target = inc["args"][0].strip()
            resolved = resolve_tex_include(tex_base_dir, project_dir, target)
            if resolved is None:
                dag_edges.append({"from": rel_f, "to": target, "resolved": None, "exists": False, "line": inc["line"]})
                hazards.append(
                    {
                        "code": "E09_MISSING_SUBFILE_OR_GRAPHIC",
                        "severity": "error",
                        "file": rel_f,
                        "line": inc["line"],
                        "snippet": f"\\{inc['macro']}{{{target}}}",
                        "message": f"Included subfile '{target}' not found relative to '{rel_posix(tex_base_dir, project_dir)}'.",
                        "suggested_fix": f"Verify path or create '{target}.tex'.",
                    }
                )
            else:
                child_rel = rel_posix(resolved, project_dir)
                dag_edges.append({"from": rel_f, "to": target, "resolved": child_rel, "exists": True, "line": inc["line"]})
                _walk(child_rel)

    if main_rel:
        _walk(main_rel)
    else:
        for r in sorted(tex_cache.keys()):
            _walk(r)

    # Collect packages, classes, bibliographystyle, bibliographies, graphics, citations, labels, Frontmatter
    used_packages: List[Dict[str, Any]] = []  # ordered by load sequence
    docclass_info: Optional[Dict[str, Any]] = None
    bib_styles: List[str] = []
    bib_resources: List[str] = []
    uses_biblatex = False
    biblatex_backend = "biber"
    has_cjk_chars = False
    cited_occurrences: List[Tuple[str, int, str]] = []
    defined_bibitems: Set[str] = set()
    defined_labels: Dict[str, Tuple[str, int]] = {}
    frontmatter_flags = {
        "has_title": False,
        "has_author": False,
        "has_abstract": False,
        "has_maketitle": False,
        "has_keywords": False,
    }

    # Also inspect local .sty/.cls for \usepackage / \RequirePackage so option clashes across main.tex + myconf.sty are caught!
    def _collect_packages_from(rel_source: str, uncom_src: str, is_local_pkg: bool = False) -> None:
        nonlocal uses_biblatex, biblatex_backend
        for call in extract_macro_calls(uncom_src, ["usepackage", "RequirePackage"], num_args=1):
            opts = (call["opt"] or "").strip()
            for pkg in [p.strip() for p in call["args"][0].split(",") if p.strip()]:
                used_packages.append(
                    {
                        "package": pkg,
                        "options": opts,
                        "file": rel_source,
                        "line": call["line"],
                        "via_local_sty_cls": is_local_pkg,
                    }
                )
                if pkg == "biblatex":
                    uses_biblatex = True
                    if "backend=bibtex" in opts.replace(" ", ""):
                        biblatex_backend = "bibtex"
                # Recursively inspect local .sty if loaded!
                for local_s in all_sty:
                    if local_s.stem == pkg and rel_posix(local_s, project_dir) != rel_source:
                        s_raw, _ = read_text_safe(local_s)
                        s_uncom = strip_latex_comments(s_raw, keep_lines=True)
                        _collect_packages_from(rel_posix(local_s, project_dir), s_uncom, is_local_pkg=True)

    for rel_f in active_tex_rels:
        fpath, raw, uncom = tex_cache[rel_f]
        if CJK_CHAR_RE.search(uncom):
            has_cjk_chars = True

        for dc in extract_macro_calls(uncom, ["documentclass"], num_args=1):
            cls_name = dc["args"][0].strip()
            if docclass_info is None and cls_name != "subfiles":
                docclass_info = {"class": cls_name, "options": (dc["opt"] or "").strip(), "file": rel_f, "line": dc["line"]}
                for local_c in all_cls:
                    if local_c.stem == cls_name:
                        c_raw, _ = read_text_safe(local_c)
                        c_uncom = strip_latex_comments(c_raw, keep_lines=True)
                        _collect_packages_from(rel_posix(local_c, project_dir), c_uncom, is_local_pkg=True)

        _collect_packages_from(rel_f, uncom, is_local_pkg=False)

        for bs in extract_macro_calls(uncom, ["bibliographystyle"], num_args=1):
            bib_styles.append(bs["args"][0].strip())
        for br in extract_macro_calls(uncom, ["bibliography", "addbibresource"], num_args=1):
            for item in [x.strip() for x in br["args"][0].split(",") if x.strip()]:
                bib_resources.append(item)

        for bi in extract_macro_calls(uncom, ["bibitem"], num_args=1):
            defined_bibitems.add(bi["args"][0].strip())

        for lb in extract_macro_calls(uncom, ["label"], num_args=1):
            defined_labels[lb["args"][0].strip()] = (rel_f, lb["line"])

        for ct in extract_macro_calls(
            uncom,
            ["cite", "citet", "citep", "parencite", "textcite", "autocite", "citeauthor", "citeyear"],
            num_args=1,
        ):
            for k in [x.strip() for x in ct["args"][0].split(",") if x.strip()]:
                cited_occurrences.append((rel_f, ct["line"], k))

        # Graphics check
        for gr in extract_macro_calls(uncom, ["includegraphics"], num_args=1):
            g_target = gr["args"][0].strip()
            found_g = False
            for base_cand in (tex_base_dir, project_dir):
                for ext in GRAPHIC_EXTENSIONS:
                    gp = base_cand / f"{g_target}{ext}"
                    if gp.exists() and gp.is_file():
                        found_g = True
                        break
                if found_g:
                    break
            if not found_g:
                hazards.append(
                    {
                        "code": "E09_MISSING_SUBFILE_OR_GRAPHIC",
                        "severity": "error",
                        "file": rel_f,
                        "line": gr["line"],
                        "snippet": f"\\includegraphics{{{g_target}}}",
                        "message": f"Graphic file '{g_target}' not found in project directory.",
                        "suggested_fix": f"Check path/extension of '{g_target}' or include graphic asset.",
                    }
                )

        # Frontmatter presence
        for tcall in extract_macro_calls(uncom, ["title"], num_args=1):
            if tcall["args"][0].strip():
                frontmatter_flags["has_title"] = True
        for acall in extract_macro_calls(uncom, ["author"], num_args=1):
            if acall["args"][0].strip():
                frontmatter_flags["has_author"] = True
        if re.search(r"\\begin\s*\{\s*abstract\s*\}", uncom) or extract_macro_calls(uncom, ["abstract"], num_args=1):
            frontmatter_flags["has_abstract"] = True
        if re.search(r"\\maketitle(?![A-Za-z@])", uncom):
            frontmatter_flags["has_maketitle"] = True
        if re.search(r"\\begin\s*\{\s*keywords\s*\}", uncom) or extract_macro_calls(uncom, ["keywords", "IEEEkeywords"], num_args=1):
            frontmatter_flags["has_keywords"] = True

        # Per-file static AST checks
        hazards.extend(scan_tex_hazards(rel_f, raw, uncom, is_sty_or_cls=False))

    # Package load-order & option clash checks across full ordered load sequence
    pkg_first_seen: Dict[str, Dict[str, Any]] = {}
    pkg_index_order: Dict[str, int] = {}
    for order_idx, p_entry in enumerate(used_packages):
        pname = p_entry["package"]
        popts = set(o.strip() for o in p_entry["options"].split(",") if o.strip())
        if pname not in pkg_index_order:
            pkg_index_order[pname] = order_idx
            pkg_first_seen[pname] = {**p_entry, "opt_set": popts}
        else:
            prev = pkg_first_seen[pname]
            # In LaTeX, loading a package a second time with options not present in the first load triggers Option clash!
            if popts and not popts.issubset(prev["opt_set"]):
                hazards.append(
                    {
                        "code": "E02_PACKAGE_OPTION_CLASH",
                        "severity": "error",
                        "file": p_entry["file"],
                        "line": p_entry["line"],
                        "snippet": f"\\usepackage[{p_entry['options']}]{{{pname}}} vs earlier {prev['file']}:{prev['line']} [{prev['options']}]",
                        "message": (
                            f"Option clash for package '{pname}': loaded at {p_entry['file']}:{p_entry['line']} with "
                            f"[{p_entry['options']}] after already being loaded at {prev['file']}:{prev['line']} with [{prev['options']}]."
                        ),
                        "suggested_fix": (
                            f"Pass merged options via '\\PassOptionsToPackage{{{p_entry['options']}}}{{{pname}}}' before the first load, "
                            f"or consolidate into a single '\\usepackage' declaration."
                        ),
                    }
                )
            prev["opt_set"] |= popts

    if "cleveref" in pkg_index_order and "hyperref" in pkg_index_order:
        if pkg_index_order["cleveref"] < pkg_index_order["hyperref"]:
            c_ent = pkg_first_seen["cleveref"]
            h_ent = pkg_first_seen["hyperref"]
            hazards.append(
                {
                    "code": "E03_PACKAGE_LOAD_ORDER_OR_CONFLICT",
                    "severity": "error",
                    "file": c_ent["file"],
                    "line": c_ent["line"],
                    "snippet": f"cleveref ({c_ent['file']}:{c_ent['line']}) loaded before hyperref ({h_ent['file']}:{h_ent['line']})",
                    "message": "'cleveref' is loaded BEFORE 'hyperref', breaking automatic cross-reference hyperlinks and names.",
                    "suggested_fix": "Load 'hyperref' BEFORE 'cleveref' (order: amsmath -> hyperref -> cleveref).",
                }
            )

    if "algorithm2e" in pkg_index_order and ("algpseudocode" in pkg_index_order or "algorithmic" in pkg_index_order):
        other_alg = "algpseudocode" if "algpseudocode" in pkg_index_order else "algorithmic"
        a_ent = pkg_first_seen["algorithm2e"]
        hazards.append(
            {
                "code": "E03_PACKAGE_LOAD_ORDER_OR_CONFLICT",
                "severity": "error",
                "file": a_ent["file"],
                "line": a_ent["line"],
                "snippet": f"algorithm2e + {other_alg}",
                "message": f"Conflicting algorithm packages 'algorithm2e' and '{other_alg}' loaded together (redefines \\algorithm).",
                "suggested_fix": "Use either 'algorithm' + 'algpseudocode' OR 'algorithm2e' (or pass '[algo2e]' to algorithm2e).",
            }
        )

    # Check .cls / .sty / .bst availability locally + batched kpsewhich
    local_resource_names = {p.name for p in (all_cls + all_sty + all_bst)}
    query_files: List[str] = []
    if docclass_info:
        cname = f"{docclass_info['class']}.cls"
        if cname not in local_resource_names:
            query_files.append(cname)
    for pname in pkg_first_seen:
        sname = f"{pname}.sty"
        if sname not in local_resource_names:
            query_files.append(sname)
    for bstyle in set(bib_styles):
        bname = bstyle if bstyle.endswith(".bst") else f"{bstyle}.bst"
        if bname not in local_resource_names:
            query_files.append(bname)

    kpse_path = toolchain["tools"]["kpsewhich"]["path"] if toolchain["tools"]["kpsewhich"]["available"] else None
    kpse_map = batch_kpsewhich(query_files, kpse_path) if kpse_path else {}

    missing_resources: List[Dict[str, Any]] = []
    if docclass_info:
        cname = f"{docclass_info['class']}.cls"
        if cname not in local_resource_names and kpse_path and not kpse_map.get(cname):
            missing_resources.append({"type": "cls", "name": cname, "file": docclass_info["file"], "line": docclass_info["line"]})
            hazards.append(
                {
                    "code": "E01_MISSING_CLASS_OR_STY",
                    "severity": "error",
                    "file": docclass_info["file"],
                    "line": docclass_info["line"],
                    "snippet": f"\\documentclass{{{docclass_info['class']}}}",
                    "message": f"Document class '{cname}' was not found in the project directory or TeX Live ('kpsewhich').",
                    "suggested_fix": f"Check class name spelling or supply '{cname}' in the project directory; do NOT silently replace a required custom template with bare 'article' without reporting.",
                }
            )
    for pname, pent in pkg_first_seen.items():
        sname = f"{pname}.sty"
        if sname not in local_resource_names and kpse_path and not kpse_map.get(sname):
            missing_resources.append({"type": "sty", "name": sname, "file": pent["file"], "line": pent["line"]})
            hazards.append(
                {
                    "code": "E01_MISSING_CLASS_OR_STY",
                    "severity": "error",
                    "file": pent["file"],
                    "line": pent["line"],
                    "snippet": f"\\usepackage{{{pname}}}",
                    "message": f"Package '{sname}' was not found locally or in TeX Live.",
                    "suggested_fix": f"Replace '{pname}' with an installed standard TeX Live package or include '{sname}'.",
                }
            )

    # Parse .bib files and check cited keys
    bib_keys: Set[str] = set()
    resolved_bib_files: List[str] = []
    referenced_bib_paths: Set[Path] = set()
    for bres in bib_resources:
        b_cand_names = [bres] if bres.endswith(".bib") else [f"{bres}.bib", bres]
        found_bib = None
        for root_b in (tex_base_dir, project_dir):
            for bn in b_cand_names:
                cand_b = root_b / bn
                if cand_b.exists() and cand_b.is_file():
                    found_bib = cand_b.resolve()
                    break
            if found_bib:
                break
        if found_bib:
            referenced_bib_paths.add(found_bib)
            resolved_bib_files.append(rel_posix(found_bib, project_dir))
        else:
            hazards.append(
                {
                    "code": "E11_BIBLIOGRAPHY_SYNTAX_OR_ENGINE",
                    "severity": "error",
                    "file": main_rel or "",
                    "line": 1,
                    "snippet": f"\\bibliography{{{bres}}}",
                    "message": f"Bibliography file '{bres}' referenced in TeX was not found.",
                    "suggested_fix": f"Ensure '{bres}.bib' exists or update '\\bibliography{{...}}'.",
                }
            )
    for bf in set(all_bib) | referenced_bib_paths:
        rel_b = rel_posix(bf, project_dir)
        ks, b_haz = parse_bib_file(bf, rel_b)
        bib_keys |= ks
        hazards.extend(b_haz)

    known_cite_targets = bib_keys | defined_bibitems
    if (bib_resources or all_bib or defined_bibitems) and cited_occurrences:
        seen_missing_cite: Set[Tuple[str, str]] = set()
        for c_file, c_line, c_key in cited_occurrences:
            if c_key != "*" and c_key not in known_cite_targets and (c_file, c_key) not in seen_missing_cite:
                seen_missing_cite.add((c_file, c_key))
                hazards.append(
                    {
                        "code": "E12_UNRESOLVED_CITATION_OR_REF",
                        "severity": "error",
                        "file": c_file,
                        "line": c_line,
                        "snippet": f"\\cite{{{c_key}}}",
                        "message": f"Citation key '{c_key}' is not defined in any .bib file or \\bibitem.",
                        "suggested_fix": f"Check for typos between '\\cite{{{c_key}}}' and .bib entry keys (available keys: {sorted(known_cite_targets)[:10]}).",
                    }
                )

    # Engine & bib tool recommendation
    pkg_names_set = set(pkg_first_seen.keys())
    cls_name_lower = (docclass_info["class"].lower() if docclass_info else "")
    recommended_engine = str(case_data.get("engine") or "").strip().lower()
    if recommended_engine not in {"pdflatex", "xelatex", "lualatex"}:
        if any(k in pkg_names_set for k in ("luacode", "luatexja", "luamplib")):
            recommended_engine = "lualatex"
        elif (
            cls_name_lower in {"ctexart", "ctexrep", "ctexbook", "ctexbeamer"}
            or any(k in pkg_names_set for k in ("ctex", "xeCJK", "fontspec", "unicode-math"))
            or (has_cjk_chars and "CJKutf8" not in pkg_names_set and "CJK" not in pkg_names_set)
        ):
            recommended_engine = "xelatex"
        else:
            recommended_engine = "pdflatex"

    if uses_biblatex:
        recommended_bib_tool = biblatex_backend
    elif bib_resources and not defined_bibitems:
        recommended_bib_tool = "bibtex"
    else:
        recommended_bib_tool = "none"

    # Baseline invariants (always anchored to immutable original_snapshot when available!)
    baseline_path = work_dir / "baseline_invariants.json"
    if not baseline_path.exists() or refresh_baseline:
        inv_source = snapshot_dir if snapshot_dir.exists() else project_dir
        baseline_invariants = extract_invariants_from_tree(inv_source, extra_dirs=[materials_dir])
        write_json(baseline_path, baseline_invariants)
    else:
        baseline_invariants = read_json(baseline_path)

    current_invariants = extract_invariants_from_tree(project_dir, extra_dirs=[materials_dir])

    inspection = {
        "schema_version": "1.0",
        "inspected_at": utc_now_iso(),
        "main_tex": main_rel,
        "tex_workdir": rel_posix(tex_base_dir, project_dir) if tex_base_dir != project_dir else ".",
        "needs_main_tex_creation": main_rel is None,
        "recommended_engine": recommended_engine,
        "recommended_bib_tool": recommended_bib_tool,
        "documentclass": docclass_info,
        "local_classes": [rel_posix(p, project_dir) for p in all_cls],
        "local_styles": [rel_posix(p, project_dir) for p in all_sty],
        "bib_files": [rel_posix(p, project_dir) for p in all_bib],
        "resolved_bib_files": resolved_bib_files,
        "bib_key_count": len(bib_keys),
        "bib_keys": sorted(bib_keys),
        "active_tex_files": active_tex_rels,
        "dag_edges": dag_edges,
        "commented_out_inputs": commented_inputs,
        "packages_in_load_order": used_packages,
        "missing_resources": missing_resources,
        "frontmatter": frontmatter_flags,
        "defined_labels": {k: {"file": v[0], "line": v[1]} for k, v in sorted(defined_labels.items())},
        "static_hazards": hazards,
        "static_hazard_count": len(hazards),
        "current_invariants": current_invariants,
        "baseline_summary": {
            "target_documentclass": baseline_invariants.get("target_documentclass"),
            "section_count": baseline_invariants.get("section_count"),
            "equation_count": baseline_invariants.get("equation_count"),
            "float_count": baseline_invariants.get("float_count"),
            "citation_call_count": baseline_invariants.get("citation_call_count"),
            "table_number_count": len(baseline_invariants.get("baseline_uncommented_table_numbers", [])),
        },
    }
    write_json(work_dir / "project_inspection.json", inspection)
    return inspection


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Inspect LaTeX project DAG, dependencies, engine needs, and static hazards.")
    parser.add_argument("--work-dir", type=Path, default=DEFAULT_WORK_DIR)
    parser.add_argument("--input-dir", type=Path, default=DEFAULT_INPUT_DIR)
    parser.add_argument("--main", type=str, default=None, help="Explicit relative path to main .tex entrypoint")
    parser.add_argument("--simulate-no-compiler", action="store_true")
    parser.add_argument("--refresh-baseline", action="store_true")
    args = parser.parse_args(argv)

    info = inspect_project(
        work_dir=args.work_dir,
        input_dir=args.input_dir,
        explicit_main=args.main,
        simulate_no_compiler=args.simulate_no_compiler,
        refresh_baseline=args.refresh_baseline,
    )
    print(
        f"[inspect] main={info['main_tex']} engine={info['recommended_engine']} "
        f"bib={info['recommended_bib_tool']} active_tex={len(info['active_tex_files'])} "
        f"static_hazards={info['static_hazard_count']}"
    )
    for h in info["static_hazards"][:12]:
        print(f"  - [{h['code']}] {h['file']}:{h['line']} :: {h['message']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
