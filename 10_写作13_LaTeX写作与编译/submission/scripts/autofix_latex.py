#!/usr/bin/env python3
"""Safe, Deterministic, Opt-In Mechanical Pre-Flight LaTeX Auto-Fixer (V2).

Repairs only unambiguous, non-destructive mechanical hazards with full unified-diff logging:
  F01: Move \\label{...} placed before \\caption{...} inside floats to after \\caption{...}
  F02: Reorder \\usepackage{cleveref} after \\usepackage{hyperref} (and \\hypersetup)
  F03: Resolve package option clashes (e.g. xcolor) via \\PassOptionsToPackage
  F04: Escape raw unescaped '%' immediately following digits in prose & table cells
  F05: Convert nested \\begin{align|gather} inside \\begin{equation} into aligned/gathered
  F06: Substitute unavailable Windows/macOS CJK fonts & ctex fontsets with verified host fonts
"""

import sys

sys.dont_write_bytecode = True

import argparse
import difflib
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from common import (
    CTEX_FONTSET_REQUIRED_FONTS,
    DEFAULT_INPUT_DIR,
    DEFAULT_WORK_DIR,
    VERBATIM_ENVS,
    extract_brace_group,
    extract_bracket_group,
    find_unescaped_percent,
    get_or_probe_toolchain,
    is_font_installed,
    read_text_safe,
    recommend_cjk_substitute,
    rel_posix,
    utc_now_iso,
    write_json,
    write_utf8,
)
from inspect_project import CJK_FONT_SETTERS, inspect_project


def _fix_f01_float_label_caption_order(text: str, rel_file: str) -> Tuple[str, List[Dict[str, Any]]]:
    """Move \\label{...} occurring before \\caption[...]{...} inside table/figure floats."""
    fixes: List[Dict[str, Any]] = []
    float_pat = re.compile(
        r"(\\begin\s*\{\s*(table\*?|figure\*?|sidewaystable|sidewaysfigure)\s*\})(.*?)(\\end\s*\{\s*\2\s*\})",
        re.DOTALL,
    )

    def _repl_float(m: re.Match) -> str:
        beg, env_name, body, end = m.group(1), m.group(2), m.group(3), m.group(4)
        # Skip floats containing subfigure/subtable/equation before caption to avoid touching inner labels
        m_cap = re.search(r"\\caption\*?\s*(?:\[[^\]]*\])?\s*\{", body)
        if not m_cap:
            return m.group(0)
        cap_brace_idx = body.find("{", m_cap.start())
        cap_inner, cap_end_idx = extract_brace_group(body, cap_brace_idx)
        if cap_inner is None:
            return m.group(0)

        before_cap = body[: m_cap.start()]
        if re.search(r"\\begin\s*\{\s*(?:equation\*?|align\*?|subfigure|subtable)\s*\}", before_cap):
            return m.group(0)

        # Find standalone \label{...} lines or tokens before \caption
        lbl_pat = re.compile(r"(?m)^([ \t]*)\\label\s*\{\s*([^}]+)\s*\}[ \t]*\n?")
        labels_found = list(lbl_pat.finditer(before_cap))
        if not labels_found:
            return m.group(0)

        # Preserve line indentation from \caption line
        cap_line_start = body.rfind("\n", 0, m_cap.start()) + 1
        cap_indent_m = re.match(r"[ \t]*", body[cap_line_start : m_cap.start()])
        cap_indent = cap_indent_m.group(0) if cap_indent_m else "  "

        moved_strs: List[str] = []
        for lm in labels_found:
            key = lm.group(2).strip()
            moved_strs.append(f"\n{cap_indent}\\label{{{key}}}")
            line_no = text.count("\n", 0, m.start() + len(beg) + lm.start()) + 1
            fixes.append(
                {
                    "rule_id": "F01_FLOAT_LABEL_AFTER_CAPTION",
                    "file": rel_file,
                    "line": line_no,
                    "before": f"\\label{{{key}}} (before \\caption in {env_name})",
                    "after": f"\\label{{{key}}} (moved immediately after \\caption)",
                    "reason": "LaTeX binds \\label to the section counter if placed before \\caption inside a float.",
                }
            )

        new_before = lbl_pat.sub("", before_cap)
        new_body = new_before + body[m_cap.start() : cap_end_idx] + "".join(moved_strs) + body[cap_end_idx:]
        return beg + new_body + end

    new_text = float_pat.sub(_repl_float, text)
    return new_text, fixes


def _fix_f02_cleveref_after_hyperref(text: str, rel_file: str) -> Tuple[str, List[Dict[str, Any]]]:
    """Move \\usepackage[...]{cleveref} immediately after \\usepackage[...]{hyperref} (and \\hypersetup)."""
    fixes: List[Dict[str, Any]] = []
    lines = text.split("\n")

    c_idx: Optional[int] = None
    h_idx: Optional[int] = None
    for idx, ln in enumerate(lines):
        pct = find_unescaped_percent(ln)
        active = ln if pct == -1 else ln[:pct]
        if c_idx is None and re.search(r"\\usepackage(?:\s*\[[^\]]*\])?\s*\{\s*cleveref\s*\}", active):
            c_idx = idx
        if h_idx is None and re.search(r"\\usepackage(?:\s*\[[^\]]*\])?\s*\{\s*hyperref\s*\}", active):
            h_idx = idx

    if c_idx is not None and h_idx is not None and c_idx < h_idx:
        cleveref_line = lines[c_idx]
        # Only move cleanly if cleveref is the sole \usepackage on that line
        if cleveref_line.count("\\usepackage") == 1:
            # Find end of optional \hypersetup{...} block right after hyperref
            insert_after = h_idx
            if insert_after + 1 < len(lines) and "\\hypersetup" in lines[insert_after + 1]:
                brace_depth = 0
                j = insert_after + 1
                while j < len(lines):
                    brace_depth += lines[j].count("{") - lines[j].count("}")
                    insert_after = j
                    if brace_depth <= 0:
                        break
                    j += 1

            del lines[c_idx]
            # Because c_idx < h_idx <= insert_after, deleting c_idx shifts insert_after down by 1
            lines.insert(insert_after, cleveref_line)
            fixes.append(
                {
                    "rule_id": "F02_CLEVEREF_AFTER_HYPERREF",
                    "file": rel_file,
                    "line": c_idx + 1,
                    "before": cleveref_line.strip(),
                    "after": f"Moved after hyperref (line {insert_after + 1})",
                    "reason": "cleveref must be loaded AFTER hyperref so smart cross-references link and name targets correctly.",
                }
            )
            return "\n".join(lines), fixes
    return text, fixes


def _fix_f03_package_option_clashes(
    text: str,
    rel_file: str,
    inspection: Dict[str, Any],
) -> Tuple[str, List[Dict[str, Any]]]:
    """Fix E02_PACKAGE_OPTION_CLASH in rel_file via \\PassOptionsToPackage and deduplication."""
    fixes: List[Dict[str, Any]] = []
    clashes = [
        h
        for h in inspection.get("static_hazards", [])
        if h.get("code") == "E02_PACKAGE_OPTION_CLASH" and h.get("file") == rel_file
    ]
    if not clashes:
        return text, fixes

    # Group all options seen for each clashing package across the entire project load sequence
    pkg_all_opts: Dict[str, List[str]] = {}
    for pe in inspection.get("packages_in_load_order", []):
        p = pe["package"]
        opts = [o.strip() for o in pe.get("options", "").split(",") if o.strip()]
        pkg_all_opts.setdefault(p, [])
        for o in opts:
            if o not in pkg_all_opts[p]:
                pkg_all_opts[p].append(o)

    clashing_pkgs: List[str] = []
    for ch in clashes:
        m_p = re.search(r"Option clash for package '([^']+)'", ch.get("message", ""))
        if m_p and m_p.group(1) not in clashing_pkgs:
            clashing_pkgs.append(m_p.group(1))

    if not clashing_pkgs:
        return text, fixes

    lines = text.split("\n")
    pass_lines_to_prepend: List[str] = []

    for pkg in clashing_pkgs:
        merged_opts = ",".join(pkg_all_opts.get(pkg, []))
        if not merged_opts:
            continue
        pass_stmt = f"\\PassOptionsToPackage{{{merged_opts}}}{{{pkg}}}"
        already_passed = any(
            re.search(r"\\PassOptionsToPackage\s*\{[^}]*\}\s*\{\s*" + re.escape(pkg) + r"\s*\}", ln)
            for ln in lines
        )
        # Strip conflicting [opts] from the later \usepackage[opts]{pkg} line(s) in rel_file
        pat_use = re.compile(r"^([ \t]*)\\usepackage\s*\[([^\]]+)\]\s*\{\s*" + re.escape(pkg) + r"\s*\}(.*)$")
        modified_pkg = False
        for idx, ln in enumerate(lines):
            pct = find_unescaped_percent(ln)
            active = ln if pct == -1 else ln[:pct]
            m_u = pat_use.match(active)
            if m_u:
                comment_tail = "" if pct == -1 else ln[pct:]
                before_ln = ln.strip()
                # Replace with bare \usepackage{pkg} (safe whether earlier load was local .sty or same file)
                lines[idx] = f"{m_u.group(1)}\\usepackage{{{pkg}}}{m_u.group(3)}{comment_tail}"
                modified_pkg = True
                fixes.append(
                    {
                        "rule_id": "F03_PACKAGE_OPTION_CLASH",
                        "file": rel_file,
                        "line": idx + 1,
                        "before": before_ln,
                        "after": f"{pass_stmt} + \\usepackage{{{pkg}}}",
                        "reason": f"Merged conflicting options [{merged_opts}] for '{pkg}' via \\PassOptionsToPackage.",
                    }
                )
        if modified_pkg and not already_passed:
            pass_lines_to_prepend.append(pass_stmt)

    if pass_lines_to_prepend:
        # Insert immediately before \documentclass (or at top of file)
        insert_idx = 0
        for idx, ln in enumerate(lines):
            if "\\documentclass" in ln and not ln.lstrip().startswith("%"):
                insert_idx = idx
                break
        for offset, ps in enumerate(pass_lines_to_prepend):
            lines.insert(insert_idx + offset, ps)

    return "\n".join(lines), fixes


def _fix_f04_unescaped_percent_after_digit(text: str, rel_file: str) -> Tuple[str, List[Dict[str, Any]]]:
    """Escape raw '%' right after digits ('92.4% & ...') outside verbatim/URL/macro defs."""
    fixes: List[Dict[str, Any]] = []
    lines = text.split("\n")
    in_verb: Optional[str] = None
    begin_re = re.compile(r"\\begin\s*\{\s*([^}]+)\s*\}")

    for idx, rline in enumerate(lines):
        if in_verb is not None:
            if re.search(r"\\end\s*\{\s*" + re.escape(in_verb) + r"\s*\}", rline):
                in_verb = None
            continue
        # Skip low-level TeX macro definitions
        if re.match(r"^\s*\\(?:ifnum|ifdim|def|edef|gdef|xdef|newcommand|renewcommand|count|dimen)", rline):
            continue

        cur_line = rline
        changed_here = False
        # Loop in case a table row has two unescaped '92.4% & 85.1%' occurrences!
        for _ in range(6):
            pct = find_unescaped_percent(cur_line)
            if pct > 0 and cur_line[pct - 1].isdigit():
                tail = cur_line[pct + 1 :]
                # Confirm it's a literal percent sign (tabular '&'/'\\' or prose continuation or bare EOL percent)
                tail_s = tail.strip()
                # Avoid rewriting if tail explicitly begins with a TeX comment marker like '% NOTE:' or '% TODO'
                if tail_s.upper().startswith(("TODO", "FIXME", "NOTE:", "COMMENT:")):
                    break
                cur_line = cur_line[:pct] + "\\%" + cur_line[pct + 1 :]
                changed_here = True
            else:
                break

        active_after = cur_line if find_unescaped_percent(cur_line) == -1 else cur_line[: find_unescaped_percent(cur_line)]
        for mb in begin_re.finditer(active_after):
            en = mb.group(1).strip()
            if en in VERBATIM_ENVS and not re.search(r"\\end\s*\{\s*" + re.escape(en) + r"\s*\}", active_after[mb.end() :]):
                in_verb = en
                break

        if changed_here:
            fixes.append(
                {
                    "rule_id": "F04_UNESCAPED_PERCENT_AFTER_DIGIT",
                    "file": rel_file,
                    "line": idx + 1,
                    "before": rline.strip()[:120],
                    "after": cur_line.strip()[:120],
                    "reason": "Unescaped '%' after a digit comments out the remainder of the line and drops the percent sign.",
                }
            )
            lines[idx] = cur_line

    return "\n".join(lines), fixes


def _fix_f05_nested_align_in_equation(text: str, rel_file: str) -> Tuple[str, List[Dict[str, Any]]]:
    """Convert illegal inner \\begin{align|gather} inside \\begin{equation} into aligned/gathered."""
    fixes: List[Dict[str, Any]] = []
    eq_pat = re.compile(
        r"(\\begin\s*\{\s*(equation\*?)\s*\})(.*?)(\\end\s*\{\s*\2\s*\})",
        re.DOTALL,
    )
    inner_pat = re.compile(
        r"\\begin\s*\{\s*(align\*?|gather\*?)\s*\}(.*?)\\end\s*\{\s*\1\s*\}",
        re.DOTALL,
    )

    def _repl_eq(m: re.Match) -> str:
        beg, outer_env, body, end = m.group(1), m.group(2), m.group(3), m.group(4)

        def _repl_inner(im: re.Match) -> str:
            inner_env = im.group(1)
            replacement_env = "aligned" if inner_env.startswith("align") else "gathered"
            lno = text.count("\n", 0, m.start() + len(beg) + im.start()) + 1
            fixes.append(
                {
                    "rule_id": "F05_NESTED_ALIGN_IN_EQUATION",
                    "file": rel_file,
                    "line": lno,
                    "before": f"\\begin{{{inner_env}}}...\\end{{{inner_env}}} inside {outer_env}",
                    "after": f"\\begin{{{replacement_env}}}...\\end{{{replacement_env}}} inside {outer_env}",
                    "reason": f"Outer display environment '{inner_env}' cannot be nested inside '{outer_env}'; '{replacement_env}' preserves alignment and single equation numbering.",
                }
            )
            return f"\\begin{{{replacement_env}}}{im.group(2)}\\end{{{replacement_env}}}"

        new_body = inner_pat.sub(_repl_inner, body)
        return beg + new_body + end

    new_text = eq_pat.sub(_repl_eq, text)
    return new_text, fixes


def _fix_f06_unavailable_cjk_fonts(
    text: str,
    rel_file: str,
    toolchain: Dict[str, Any],
    project_dir: Path,
    work_dir: Optional[Path] = None,
) -> Tuple[str, List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Replace unavailable Windows/macOS CJK font names and ctex fontsets with verified host fonts."""
    fixes: List[Dict[str, Any]] = []
    substitutions: List[Dict[str, Any]] = []

    if not toolchain.get("fonts", {}).get("available"):
        return text, fixes, substitutions

    fplan = toolchain.get("fonts", {}).get("cjk_font_plan", {})
    rec_fs = fplan.get("recommended_ctex_fontset") or "fandol"

    lines = text.split("\n")
    # 1. Fix ctex fontset=windows|mac|ubuntu|adobe|founder when required fonts are missing
    fs_pat = re.compile(r"(\\(?:documentclass|usepackage)\s*\[[^\]]*?\bfontset\s*=\s*)([A-Za-z0-9_]+)([^\]]*\]\s*\{(?:ctex(?:art|rep|book|beamer)?)\})")
    for idx, ln in enumerate(lines):
        pct = find_unescaped_percent(ln)
        active = ln if pct == -1 else ln[:pct]
        m_fs = fs_pat.search(active)
        if m_fs:
            fs_val = m_fs.group(2).strip().lower()
            req_fonts = CTEX_FONTSET_REQUIRED_FONTS.get(fs_val, [])
            missing_fs = [rf for rf in req_fonts if is_font_installed(rf, toolchain, project_dir=project_dir, work_dir=work_dir) is False]
            if missing_fs and rec_fs != fs_val:
                new_ln = ln[: m_fs.start(2)] + rec_fs + ln[m_fs.end(2) :]
                fixes.append(
                    {
                        "rule_id": "F06_UNAVAILABLE_CJK_FONT_FALLBACK",
                        "file": rel_file,
                        "line": idx + 1,
                        "before": ln.strip(),
                        "after": new_ln.strip(),
                        "reason": f"CTeX 'fontset={fs_val}' requires unavailable font(s) {missing_fs}; switched to verified host 'fontset={rec_fs}'.",
                    }
                )
                substitutions.append(
                    {
                        "file": rel_file,
                        "line": idx + 1,
                        "original": f"fontset={fs_val}",
                        "substitute": f"fontset={rec_fs}",
                        "reason": f"Host lacks {missing_fs}; substituted TeX Live verified fontset '{rec_fs}'.",
                    }
                )
                lines[idx] = new_ln

    # 2. Fix explicit \setCJKmainfont{SimSun}, \setCJKsansfont{SimHei}, \setCJKmonofont{FangSong}, etc.
    cjk_setter_pat = re.compile(
        r"(\\(?:setCJKmainfont|setCJKsansfont|setCJKmonofont)(?:\s*\[[^\]]*\])?\s*\{\s*)([^}]+?)(\s*\})"
    )
    for idx, ln in enumerate(lines):
        pct = find_unescaped_percent(ln)
        active = ln if pct == -1 else ln[:pct]
        m_cs = cjk_setter_pat.search(active)
        if not m_cs:
            continue
        orig_font = m_cs.group(2).strip()
        if not orig_font or orig_font.startswith("\\"):
            continue
        if is_font_installed(orig_font, toolchain, project_dir=project_dir, work_dir=work_dir) is False:
            sub = recommend_cjk_substitute(orig_font, toolchain)
            if sub and sub.lower() != orig_font.lower():
                new_ln = ln[: m_cs.start(2)] + sub + ln[m_cs.end(2) :]
                fixes.append(
                    {
                        "rule_id": "F06_UNAVAILABLE_CJK_FONT_FALLBACK",
                        "file": rel_file,
                        "line": idx + 1,
                        "before": ln.strip(),
                        "after": new_ln.strip(),
                        "reason": f"CJK font '{orig_font}' is not installed on this host; substituted verified installed font '{sub}'.",
                    }
                )
                substitutions.append(
                    {
                        "file": rel_file,
                        "line": idx + 1,
                        "original": orig_font,
                        "substitute": sub,
                        "reason": f"Requested font '{orig_font}' absent on host (fc-list/kpsewhich); substituted '{sub}'.",
                    }
                )
                lines[idx] = new_ln

    return "\n".join(lines), fixes, substitutions


def autofix_project(
    work_dir: Path,
    input_dir: Optional[Path] = None,
    dry_run: bool = False,
    allow_font_fix: bool = True,
    simulate_no_compiler: bool = False,
) -> Dict[str, Any]:
    """Run deterministic safe pre-flight fixes across active .tex files and emit autofix_report.json."""
    project_dir = work_dir / "project"
    toolchain = get_or_probe_toolchain(work_dir, simulate_no_compiler=simulate_no_compiler)
    inspection = inspect_project(
        work_dir=work_dir,
        input_dir=input_dir,
        simulate_no_compiler=simulate_no_compiler,
    )

    all_fixes: List[Dict[str, Any]] = []
    all_font_subs: List[Dict[str, Any]] = []
    file_diffs: List[Dict[str, Any]] = []

    active_tex_files = inspection.get("active_tex_files", [])
    for rel_f in active_tex_files:
        fpath = project_dir / rel_f
        if not fpath.exists() or not fpath.is_file():
            continue
        orig_text, _ = read_text_safe(fpath)
        cur_text = orig_text

        cur_text, f1 = _fix_f01_float_label_caption_order(cur_text, rel_f)
        all_fixes.extend(f1)

        cur_text, f2 = _fix_f02_cleveref_after_hyperref(cur_text, rel_f)
        all_fixes.extend(f2)

        cur_text, f3 = _fix_f03_package_option_clashes(cur_text, rel_f, inspection)
        all_fixes.extend(f3)

        cur_text, f4 = _fix_f04_unescaped_percent_after_digit(cur_text, rel_f)
        all_fixes.extend(f4)

        cur_text, f5 = _fix_f05_nested_align_in_equation(cur_text, rel_f)
        all_fixes.extend(f5)

        if allow_font_fix:
            cur_text, f6, subs6 = _fix_f06_unavailable_cjk_fonts(cur_text, rel_f, toolchain, project_dir, work_dir=work_dir)
            all_fixes.extend(f6)
            all_font_subs.extend(subs6)

        if cur_text != orig_text:
            udiff = "\n".join(
                difflib.unified_diff(
                    orig_text.splitlines(),
                    cur_text.splitlines(),
                    fromfile=f"a/{rel_f}",
                    tofile=f"b/{rel_f}",
                    lineterm="",
                )
            )
            file_diffs.append({"file": rel_f, "diff": udiff})
            if not dry_run:
                write_utf8(fpath, cur_text)

    # Re-inspect after applying fixes so project_inspection.json stays fresh
    post_inspection = (
        inspect_project(work_dir=work_dir, input_dir=input_dir, simulate_no_compiler=simulate_no_compiler)
        if (all_fixes and not dry_run)
        else inspection
    )

    report = {
        "schema_version": "2.0",
        "applied_at": utc_now_iso(),
        "dry_run": dry_run,
        "total_fixes": len(all_fixes),
        "modified_files": [d["file"] for d in file_diffs],
        "fixes": all_fixes,
        "font_substitutions": all_font_subs,
        "remaining_static_hazard_count": post_inspection.get("static_hazard_count", 0),
        "file_diffs": file_diffs,
    }
    write_json(work_dir / "autofix_report.json", report)
    return report


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Apply deterministic safe pre-flight LaTeX fixes with unified-diff logging.")
    parser.add_argument("--work-dir", type=Path, default=DEFAULT_WORK_DIR)
    parser.add_argument("--input-dir", type=Path, default=DEFAULT_INPUT_DIR)
    parser.add_argument("--dry-run", action="store_true", help="Report fixes without modifying project files")
    parser.add_argument("--no-font-fix", action="store_true", help="Skip automatic unavailable CJK font substitution")
    parser.add_argument("--simulate-no-compiler", action="store_true")
    args = parser.parse_args(argv)

    rep = autofix_project(
        work_dir=args.work_dir,
        input_dir=args.input_dir,
        dry_run=args.dry_run,
        allow_font_fix=not args.no_font_fix,
        simulate_no_compiler=args.simulate_no_compiler,
    )
    print(
        f"[autofix] dry_run={rep['dry_run']} fixes={rep['total_fixes']} "
        f"modified_files={len(rep['modified_files'])} remaining_static_hazards={rep['remaining_static_hazard_count']}"
    )
    for fx in rep["fixes"][:15]:
        print(f"  - [{fx['rule_id']}] {fx['file']}:{fx['line']} :: {fx['before']} -> {fx['after']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
