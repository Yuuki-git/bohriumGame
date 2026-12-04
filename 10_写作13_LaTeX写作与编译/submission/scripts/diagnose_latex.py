#!/usr/bin/env python3
"""Deep Multi-Error LaTeX Diagnostics (V2): full file-stack .log/.blg/.fls + glyph/layout QA + cascade separator."""

import sys

sys.dont_write_bytecode = True

import argparse
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

from common import (
    DEFAULT_WORK_DIR,
    read_json,
    read_text_safe,
    recommend_cjk_substitute,
    rel_posix,
    utc_now_iso,
    write_json,
)

ROOT_CAUSE_DESCRIPTIONS: Dict[str, str] = {
    "E01_MISSING_CLASS_OR_STY": "Missing document class (.cls) or style package (.sty)",
    "E02_PACKAGE_OPTION_CLASH": "Incompatible duplicate package loading / option clash",
    "E03_PACKAGE_LOAD_ORDER_OR_CONFLICT": "Invalid package load order or macro redefinition conflict",
    "E04_ENGINE_OR_FONT_MISMATCH": "TeX engine mismatch (CJK/fontspec), missing font, or missing glyph",
    "E05_UNDEFINED_CONTROL_SEQUENCE": "Undefined macro / control sequence",
    "E06_ILLEGAL_NESTED_OR_MATH_MODE": "Illegal math-mode transition, nested display math, or delimiter mismatch",
    "E07_TABULAR_ALIGNMENT_OR_COLSPEC": "Tabular alignment tab (&) overflow or column-spec error",
    "E08_UNESCAPED_SPECIAL_OR_BRACE": "Unescaped special character (%, _, &, #) or unbalanced brace/environment",
    "E09_MISSING_SUBFILE_OR_GRAPHIC": "Missing \\input/\\include subfile or \\includegraphics asset",
    "E10_FLOAT_LABEL_CAPTION_ORDER": "\\label placed before \\caption inside float (broken cross-reference target)",
    "E11_BIBLIOGRAPHY_SYNTAX_OR_ENGINE": "BibTeX/Biber database syntax error or engine mismatch",
    "E12_UNRESOLVED_CITATION_OR_REF": "Undefined citation key or cross-reference label",
    "E13_LAYOUT_OVERFLOW_OR_RESIZE_ABUSE": "Overfull box overflow, PDF margin clipping, blank page, or extreme \\resizebox",
    "E14_CONVERGENCE_RERUN_NEEDED": "Cross-reference or bibliography labels require an additional TeX pass",
}

FILE_LINE_ERR_RE = re.compile(
    r"^(?P<file>(?:[A-Za-z]:)?[^:\n]*?\.(?:tex|ltx|sty|cls|bbl|bib|def|cfg)):(?P<line>\d+):\s*(?P<msg>.+)$"
)
BANG_ERR_RE = re.compile(r"^!\s*(?P<msg>.+)$")
L_NUM_RE = re.compile(r"^l\.(?P<line>\d+)\s?(?P<snippet>.*)$")

UNDEF_REF_RE = re.compile(
    r"LaTeX Warning: Reference [`']([^']+)' on page (\d+) undefined(?: on input line (\d+))?"
)
UNDEF_CITE_RE = re.compile(
    r"(?:LaTeX|Package natbib) Warning: Citation [`']([^']+)' on page (\d+) undefined(?: on input line (\d+))?"
)
BIBLATEX_CITE_UNDEF_RE = re.compile(r"LaTeX Warning: Citation '([^']+)' on page (\d+) undefined")
MULTIPLY_DEF_LBL_RE = re.compile(r"LaTeX Warning: Label [`']([^']+)' multiply defined")

OVERFULL_HBOX_PARA_RE = re.compile(
    r"Overfull \\hbox \(([0-9.]+)pt too wide\) in (?:paragraph|alignment) at lines (\d+)--(\d+)"
)
OVERFULL_HBOX_LINE_RE = re.compile(
    r"Overfull \\hbox \(([0-9.]+)pt too wide\) detected at line (\d+)"
)
OVERFULL_HBOX_OUT_RE = re.compile(
    r"Overfull \\hbox \(([0-9.]+)pt too wide\) has occurred while \\output is active"
)
OVERFULL_VBOX_RE = re.compile(r"Overfull \\vbox \(([0-9.]+)pt too high\)")
FLOAT_TOO_LARGE_RE = re.compile(r"LaTeX Warning: Float too large for page by ([0-9.]+)pt(?: on input line (\d+))?")
MISSING_CHAR_RE = re.compile(r"Missing character: There is no (.+?) in font ([^!\n]+)!?")
FONT_NOT_FOUND_RE = re.compile(
    r'(?:The font|Font)\s+"?([^"\n]+?)"?\s+(?:cannot be found|not found|not loadable)',
    re.IGNORECASE,
)

RERUN_PATTERNS = [
    re.compile(r"Label\(s\) may have changed\. Rerun to get cross-references right", re.IGNORECASE),
    re.compile(r"Rerun to get (?:cross-references|citations|the bars|outlines|page numbers) (?:right|correct)", re.IGNORECASE),
    re.compile(r"Package rerunfilecheck Warning: File .* has changed", re.IGNORECASE),
    re.compile(r"Table widths have changed\. Rerun LaTeX", re.IGNORECASE),
    re.compile(r"Please \(re\)run Biber on the file", re.IGNORECASE),
    re.compile(r"Citation\(s\) may have changed", re.IGNORECASE),
    re.compile(r"Rerun LaTeX\.", re.IGNORECASE),
]

BIBER_RERUN_RE = re.compile(r"Please \(re\)run Biber on the file", re.IGNORECASE)


def _normalize_reported_path(raw_path: str, project_files_set: Set[str], tex_workdir_rel: str) -> Optional[str]:
    p = raw_path.strip().strip('"').replace("\\", "/")
    while p.startswith("./"):
        p = p[2:]
    if p in project_files_set:
        return p
    if tex_workdir_rel and tex_workdir_rel != ".":
        pref = f"{tex_workdir_rel.rstrip('/')}/{p}"
        if pref in project_files_set:
            return pref
    for known in project_files_set:
        if p.endswith("/" + known) or p == known:
            return known
    return None


def classify_tex_error(
    msg: str,
    context_lines: List[str],
    toolchain: Optional[Dict[str, Any]] = None,
) -> Tuple[str, str, Optional[str]]:
    """Map raw TeX error message + context into (code, suggested_fix, extracted_detail)."""
    m_low = msg.lower()
    joined_ctx = "\n".join([msg] + context_lines)

    # E01: Missing .cls or .sty or file
    m_not_found = re.search(r"File [`']([^']+)' not found", msg)
    if m_not_found:
        fname = m_not_found.group(1)
        if fname.endswith((".cls", ".sty", ".bst", ".def", ".clo")):
            return (
                "E01_MISSING_CLASS_OR_STY",
                f"Verify spelling of '{fname}', supply it in the project directory, or replace with a standard TeX Live package.",
                fname,
            )
        return (
            "E09_MISSING_SUBFILE_OR_GRAPHIC",
            f"Check relative path, \\graphicspath, and extension for '{fname}' from the main .tex directory.",
            fname,
        )

    # E02: Option clash
    m_clash = re.search(r"Option clash for package (\S+?)\.?(?:\s|$)", msg)
    if m_clash:
        pkg = m_clash.group(1).strip(".")
        return (
            "E02_PACKAGE_OPTION_CLASH",
            f"Consolidate '\\usepackage[...]' options for '{pkg}' or place '\\PassOptionsToPackage{{...}}{{{pkg}}}' before any package/style that loads '{pkg}' (or run `autofix`).",
            pkg,
        )

    # E03: Command already defined / package conflict
    if "already defined" in m_low or ("cleveref" in m_low and "hyperref" in m_low):
        return (
            "E03_PACKAGE_LOAD_ORDER_OR_CONFLICT",
            "Resolve conflicting macro definitions or fix package load order (load 'hyperref' before 'cleveref'; avoid loading 'algorithm2e' with 'algpseudocode').",
            None,
        )

    # E04: Engine or font mismatch (including fontspec font-not-found!)
    m_fnf = FONT_NOT_FOUND_RE.search(joined_ctx)
    if m_fnf or any(
        kw in m_low
        for kw in (
            "requires xetex",
            "requires luatex",
            "critical package ctex error",
            "critical package fontspec error",
            "package fontspec error",
            "package ctex error",
            "fontset",
            "unicode character",
            "font ",
            "metric (tfm) file",
            "cannot-use-pdftex",
        )
    ):
        missing_font = m_fnf.group(1).strip() if m_fnf else None
        sub = recommend_cjk_substitute(missing_font, toolchain) if (missing_font and toolchain) else None
        if missing_font and sub:
            fix = (
                f"Font '{missing_font}' is unavailable on this host. Substitute verified installed font '{sub}' "
                f"(or use 'fontset=fandol' for ctex), or run `autofix`."
            )
        elif missing_font:
            fix = f"Font '{missing_font}' is unavailable on this host; replace with an installed font from manifest.json['toolchain']['fonts']."
        else:
            fix = "Compile with 'xelatex' (or 'lualatex') for CJK/fontspec/UTF-8 documents, or substitute a verified installed font from 'fc-list'."
        return ("E04_ENGINE_OR_FONT_MISMATCH", fix, missing_font)

    # E05: Undefined control sequence
    if "undefined control sequence" in m_low:
        undef_macro = None
        for cl in context_lines:
            lm = L_NUM_RE.match(cl)
            if lm:
                macros = re.findall(r"\\[A-Za-z@]+", lm.group("snippet"))
                if macros:
                    undef_macro = macros[-1]
                    break
        fix = (
            f"Define '{undef_macro}' via '\\newcommand' in the preamble, fix the macro spelling, or load the package providing '{undef_macro}'."
            if undef_macro
            else "Define the missing macro in the preamble or load its providing package (e.g., amsmath/amssymb/booktabs/graphicx)."
        )
        return ("E05_UNDEFINED_CONTROL_SEQUENCE", fix, undef_macro)

    # E06: Math mode / nested equation / align
    if any(
        kw in m_low
        for kw in (
            "missing $ inserted",
            "display math should end with $$",
            "bad math environment delimiter",
            "erroneous nesting of equation structures",
            "allowed only in paragraph mode",
            "environment align",
            "extra }, or forgotten $",
            "missing \\right",
            "extra \\right",
            "\\limits is allowed only on operators",
        )
    ):
        if "align" in m_low or "nesting of equation" in m_low or "allowed only in paragraph mode" in m_low:
            return (
                "E06_ILLEGAL_NESTED_OR_MATH_MODE",
                "Do not nest 'align'/'gather' inside 'equation'; use 'aligned' or 'split' inside 'equation', or standalone 'align' (or run `autofix`).",
                None,
            )
        return (
            "E06_ILLEGAL_NESTED_OR_MATH_MODE",
            "Ensure math symbols/subscripts are wrapped in '$...$', balance '\\left...\\right', and avoid blank lines inside math environments.",
            None,
        )

    # E07: Tabular alignment
    if any(
        kw in m_low
        for kw in (
            "extra alignment tab has been changed to \\cr",
            "misplaced alignment tab character &",
            "misplaced \\noalign",
            "misplaced \\omit",
            "illegal character in array arg",
        )
    ):
        return (
            "E07_TABULAR_ALIGNMENT_OR_COLSPEC",
            "Verify row '&' count matches the tabular column specification, escape literal '&' as '\\&', and check the preceding row for an unescaped '%' eating '\\\\'.",
            None,
        )

    # E08: Braces, special chars, runaway args, env mismatch
    if any(
        kw in m_low
        for kw in (
            "runaway argument",
            "file ended while scanning use of",
            "too many }'s",
            "missing } inserted",
            "missing { inserted",
            "macro parameter character #",
            "ended by \\end{",
            "environment ",
        )
    ):
        return (
            "E08_UNESCAPED_SPECIAL_OR_BRACE",
            "Balance '{...}' and '\\begin{...}...\\end{...}', and escape literal '%', '_', '&', '#' as '\\%', '\\_', '\\&', '\\#'.",
            None,
        )

    if "cannot determine size of graphic" in m_low or "unknown graphics extension" in m_low:
        return (
            "E09_MISSING_SUBFILE_OR_GRAPHIC",
            "Provide a valid PDF/PNG/JPG graphic asset compatible with the active TeX engine.",
            None,
        )

    return (
        "E08_UNESCAPED_SPECIAL_OR_BRACE",
        "Inspect the reported file and line context in the TeX log and repair the offending macro or syntax construct.",
        None,
    )


def parse_tex_log(
    log_path: Path,
    project_files_set: Set[str],
    tex_workdir_rel: str = ".",
    default_main: str = "main.tex",
    toolchain: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Parse an entire TeX .log file without stopping at the first error."""
    if not log_path.exists():
        return {
            "exists": False,
            "errors": [],
            "undefined_references": [],
            "undefined_citations": [],
            "multiply_defined_labels": [],
            "missing_characters": [],
            "overfull_hboxes": [],
            "overfull_vboxes": [],
            "float_overflows": [],
            "rerun_needed": False,
            "biber_rerun_needed": False,
            "rerun_reasons": [],
            "loaded_packages": [],
            "documentclass_version": None,
            "engine_banner": None,
        }

    text, _ = read_text_safe(log_path)
    lines = text.split("\n")
    n_lines = len(lines)

    file_stack: List[List[Any]] = [[default_main, 0]]

    def current_project_file() -> str:
        for entry in reversed(file_stack):
            if entry[0] in project_files_set:
                return entry[0]
        return default_main

    def update_file_stack_from_line(ln: str) -> None:
        if L_NUM_RE.match(ln):
            return
        i = 0
        ln_len = len(ln)
        while i < ln_len:
            ch = ln[i]
            if ch == "(":
                m_path = re.match(r'\(\s*"?([^\s\(\)"]+)"?', ln[i:])
                pushed_file = False
                if m_path:
                    cand = m_path.group(1)
                    norm_proj = _normalize_reported_path(cand, project_files_set, tex_workdir_rel)
                    if norm_proj:
                        file_stack.append([norm_proj, 0])
                        pushed_file = True
                    elif re.search(r"\.(?:tex|sty|cls|def|fd|cfg|clo|bbl|mkii|ldf)$", cand, re.IGNORECASE):
                        file_stack.append([cand.replace("\\", "/"), 0])
                        pushed_file = True
                if not pushed_file and file_stack:
                    file_stack[-1][1] += 1
            elif ch == ")":
                if file_stack:
                    if file_stack[-1][1] > 0:
                        file_stack[-1][1] -= 1
                    elif len(file_stack) > 1:
                        file_stack.pop()
            i += 1

    errors: List[Dict[str, Any]] = []
    undef_refs: List[Dict[str, Any]] = []
    undef_cites: List[Dict[str, Any]] = []
    mult_labels: List[str] = []
    missing_chars: List[Dict[str, Any]] = []
    overfull_hboxes: List[Dict[str, Any]] = []
    overfull_vboxes: List[Dict[str, Any]] = []
    float_overflows: List[Dict[str, Any]] = []
    rerun_reasons: List[str] = []
    biber_rerun_needed = False
    loaded_packages: List[Dict[str, str]] = []
    seen_pkgs: Set[str] = set()
    docclass_ver: Optional[str] = None
    engine_banner = lines[0].strip() if lines else None

    idx = 0
    while idx < n_lines:
        ln = lines[idx]
        cur_file_before = current_project_file()

        if ln.startswith("Document Class:"):
            docclass_ver = ln[len("Document Class:") :].strip()
        elif ln.startswith("Package:"):
            pkg_body = ln[len("Package:") :].strip()
            parts = pkg_body.split(None, 1)
            if parts and parts[0] not in seen_pkgs:
                seen_pkgs.add(parts[0])
                loaded_packages.append({"name": parts[0], "version": parts[1] if len(parts) > 1 else ""})

        if BIBER_RERUN_RE.search(ln):
            biber_rerun_needed = True
        for rp in RERUN_PATTERNS:
            if rp.search(ln):
                if ln.strip() not in rerun_reasons:
                    rerun_reasons.append(ln.strip())

        m_ur = UNDEF_REF_RE.search(ln)
        if m_ur:
            undef_refs.append(
                {
                    "label": m_ur.group(1),
                    "page": int(m_ur.group(2)),
                    "line": int(m_ur.group(3)) if m_ur.group(3) else 1,
                    "file": cur_file_before,
                }
            )
        m_uc = UNDEF_CITE_RE.search(ln)
        if m_uc:
            undef_cites.append(
                {
                    "key": m_uc.group(1),
                    "page": int(m_uc.group(2)),
                    "line": int(m_uc.group(3)) if m_uc.group(3) else 1,
                    "file": cur_file_before,
                }
            )
        else:
            m_bc = BIBLATEX_CITE_UNDEF_RE.search(ln)
            if m_bc:
                undef_cites.append(
                    {
                        "key": m_bc.group(1),
                        "page": int(m_bc.group(2)),
                        "line": 1,
                        "file": cur_file_before,
                    }
                )

        m_ml = MULTIPLY_DEF_LBL_RE.search(ln)
        if m_ml and m_ml.group(1) not in mult_labels:
            mult_labels.append(m_ml.group(1))

        # Silent missing-glyph detection (causes blank space or tofu box even with exit 0!)
        m_mc = MISSING_CHAR_RE.search(ln)
        if m_mc:
            missing_chars.append(
                {
                    "char": m_mc.group(1).strip(),
                    "font": m_mc.group(2).strip(),
                    "file": cur_file_before,
                    "raw": ln.strip(),
                }
            )

        # Overfull \hbox (all 3 TeX formats!)
        m_oh_p = OVERFULL_HBOX_PARA_RE.search(ln)
        if m_oh_p:
            overfull_hboxes.append(
                {
                    "pt": float(m_oh_p.group(1)),
                    "line_start": int(m_oh_p.group(2)),
                    "line_end": int(m_oh_p.group(3)),
                    "file": cur_file_before,
                    "raw": ln.strip(),
                }
            )
        else:
            m_oh_l = OVERFULL_HBOX_LINE_RE.search(ln)
            if m_oh_l:
                lno = int(m_oh_l.group(2))
                overfull_hboxes.append(
                    {
                        "pt": float(m_oh_l.group(1)),
                        "line_start": lno,
                        "line_end": lno,
                        "file": cur_file_before,
                        "raw": ln.strip(),
                    }
                )
            else:
                m_oh_o = OVERFULL_HBOX_OUT_RE.search(ln)
                if m_oh_o:
                    overfull_hboxes.append(
                        {
                            "pt": float(m_oh_o.group(1)),
                            "line_start": 1,
                            "line_end": 1,
                            "file": cur_file_before,
                            "raw": ln.strip(),
                        }
                    )

        m_ov = OVERFULL_VBOX_RE.search(ln)
        if m_ov:
            overfull_vboxes.append({"pt": float(m_ov.group(1)), "file": cur_file_before, "raw": ln.strip()})
        m_fl = FLOAT_TOO_LARGE_RE.search(ln)
        if m_fl:
            float_overflows.append(
                {
                    "pt": float(m_fl.group(1)),
                    "line": int(m_fl.group(2)) if m_fl.group(2) else 1,
                    "file": cur_file_before,
                    "raw": ln.strip(),
                }
            )

        m_fle = FILE_LINE_ERR_RE.match(ln)
        m_bang = BANG_ERR_RE.match(ln) if not m_fle else None

        if m_fle or m_bang:
            ctx = lines[idx + 1 : min(n_lines, idx + 10)]
            if m_fle:
                raw_f = m_fle.group("file")
                err_line = int(m_fle.group("line"))
                err_msg = m_fle.group("msg").strip()
                norm_f = _normalize_reported_path(raw_f, project_files_set, tex_workdir_rel)
                macro_origin = None if norm_f else raw_f.replace("\\", "/")
                target_file = norm_f or cur_file_before
            else:
                err_msg = m_bang.group("msg").strip()
                target_file = cur_file_before
                err_line = 1
                macro_origin = None

            snippet = ""
            for cl in ctx:
                lm = L_NUM_RE.match(cl)
                if lm:
                    if macro_origin is not None or m_bang is not None:
                        err_line = int(lm.group("line"))
                    snippet = lm.group("snippet").strip()
                    break

            code, fix, detail = classify_tex_error(err_msg, ctx, toolchain=toolchain)
            is_fatal_noise = any(
                noise in err_msg.lower()
                for noise in ("emergency stop", "fatal error occurred, no output pdf file produced")
            )
            errors.append(
                {
                    "code": code,
                    "severity": "error",
                    "source": "tex_log",
                    "file": target_file,
                    "line": err_line,
                    "snippet": snippet[:140] or err_msg[:140],
                    "message": err_msg + (f" (detail: {detail})" if detail and detail not in err_msg else ""),
                    "suggested_fix": fix,
                    "macro_origin": macro_origin,
                    "is_fatal_tail": is_fatal_noise,
                }
            )

        update_file_stack_from_line(ln)
        idx += 1

    return {
        "exists": True,
        "engine_banner": engine_banner,
        "documentclass_version": docclass_ver,
        "loaded_packages": loaded_packages,
        "errors": errors,
        "undefined_references": undef_refs,
        "undefined_citations": undef_cites,
        "multiply_defined_labels": mult_labels,
        "missing_characters": missing_chars,
        "overfull_hboxes": overfull_hboxes,
        "overfull_vboxes": overfull_vboxes,
        "float_overflows": float_overflows,
        "rerun_needed": len(rerun_reasons) > 0,
        "biber_rerun_needed": biber_rerun_needed,
        "rerun_reasons": rerun_reasons,
    }


def parse_blg_log(blg_path: Path, default_bib: str = "refs.bib") -> Dict[str, Any]:
    """Parse BibTeX or Biber .blg log distinguishing fatal errors vs harmless metadata warnings."""
    if not blg_path.exists():
        return {
            "exists": False,
            "diagnostics": [],
            "missing_entries": [],
            "warnings": [],
            "error_count": 0,
            "warning_count": 0,
            "version": None,
        }

    text, _ = read_text_safe(blg_path)
    lines = text.split("\n")
    version = lines[0].strip() if lines else None
    diags: List[Dict[str, Any]] = []
    missing_entries: List[str] = []
    warnings: List[str] = []
    reported_errors = 0
    reported_warnings = 0

    for idx, ln in enumerate(lines):
        m_err_sum = re.search(r"\(There (?:was|were) (\d+) error message", ln)
        if m_err_sum:
            reported_errors = max(reported_errors, int(m_err_sum.group(1)))
            continue
        m_warn_sum = re.search(r"\(There (?:was|were) (\d+) warning", ln)
        if m_warn_sum:
            reported_warnings = max(reported_warnings, int(m_warn_sum.group(1)))
            continue

        # Missing citekey in BibTeX or Biber
        m_miss = re.search(r'Warning--I didn\'t find a database entry for "([^"]+)"', ln)
        if not m_miss:
            m_miss = re.search(r"WARN - I didn't find a database entry for '([^']+)'", ln)
        if m_miss:
            key = m_miss.group(1)
            if key not in missing_entries:
                missing_entries.append(key)
            diags.append(
                {
                    "code": "E12_UNRESOLVED_CITATION_OR_REF",
                    "severity": "error",
                    "source": "bib_log",
                    "file": default_bib,
                    "line": 1,
                    "snippet": key,
                    "message": f"Bibliography processor did not find a database entry for citation key '{key}'.",
                    "suggested_fix": f"Add '@article{{{key}, ...}}' or fix key typo in '{default_bib}' / '\\cite{{{key}}}'.",
                }
            )
            continue

        # Harmless BibTeX metadata warning (e.g., empty pages / empty journal)
        if ln.startswith("Warning--"):
            warnings.append(ln.strip())
            continue

        # BibTeX syntax error
        m_syn = re.search(r"^(.*?)---line (\d+) of file (\S+)", ln)
        if m_syn:
            prev_line = lines[idx - 1].strip() if idx > 0 else ""
            reason = (m_syn.group(1).strip() or prev_line or "BibTeX syntax error").strip()
            bfile = Path(m_syn.group(3).strip()).name
            bline = int(m_syn.group(2))
            reported_errors += 1
            diags.append(
                {
                    "code": "E11_BIBLIOGRAPHY_SYNTAX_OR_ENGINE",
                    "severity": "error",
                    "source": "bib_log",
                    "file": bfile,
                    "line": bline,
                    "snippet": prev_line[:120],
                    "message": f"BibTeX database error at {bfile}:{bline}: {reason}",
                    "suggested_fix": "Check missing commas between BibTeX fields, balanced braces, and unique citekeys.",
                }
            )
            continue

        # Biber syntax or fatal error
        m_biber = re.search(r"ERROR - BibTeX subsystem: .*?([^/\\,\s]+\.bib).*?line (\d+),\s*(.+)$", ln)
        if m_biber:
            reported_errors += 1
            diags.append(
                {
                    "code": "E11_BIBLIOGRAPHY_SYNTAX_OR_ENGINE",
                    "severity": "error",
                    "source": "bib_log",
                    "file": m_biber.group(1),
                    "line": int(m_biber.group(2)),
                    "snippet": m_biber.group(3)[:120],
                    "message": f"Biber syntax error at {m_biber.group(1)}:{m_biber.group(2)}: {m_biber.group(3)}",
                    "suggested_fix": "Repair syntax in .bib entry near the reported line.",
                }
            )
            continue
        if " ERROR - " in ln:
            reported_errors += 1
            diags.append(
                {
                    "code": "E11_BIBLIOGRAPHY_SYNTAX_OR_ENGINE",
                    "severity": "error",
                    "source": "bib_log",
                    "file": default_bib,
                    "line": 1,
                    "snippet": ln.strip()[:120],
                    "message": f"Biber error: {ln.strip()}",
                    "suggested_fix": "Check .bib path in \\addbibresource{...} and .bib syntax.",
                }
            )
        elif " WARN - " in ln:
            warnings.append(ln.strip())

    return {
        "exists": True,
        "version": version,
        "missing_entries": missing_entries,
        "warnings": warnings[:25],
        "error_count": reported_errors,
        "warning_count": max(reported_warnings, len(warnings)),
        "diagnostics": diags,
    }


def parse_fls_recorder(fls_path: Path) -> List[str]:
    if not fls_path.exists():
        return []
    text, _ = read_text_safe(fls_path)
    inputs: List[str] = []
    seen: Set[str] = set()
    for ln in text.splitlines():
        if ln.startswith("INPUT "):
            p = ln[6:].strip().replace("\\", "/")
            if p not in seen:
                seen.add(p)
                inputs.append(p)
    return inputs


HEURISTIC_STATIC_AST_CODES: Set[str] = {
    "E07_TABULAR_ALIGNMENT_OR_COLSPEC",
    "E08_UNESCAPED_SPECIAL_OR_BRACE",
    "E05_UNDEFINED_CONTROL_SEQUENCE",
}


def merge_and_separate_cascades(
    log_data: Dict[str, Any],
    blg_data: Dict[str, Any],
    static_hazards: List[Dict[str, Any]],
    pdf_layout_qa: Optional[Dict[str, Any]] = None,
    max_overfull_pt: float = 15.0,
    downgrade_heuristic_ast: bool = False,
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Combine static + .log + .blg + PDF layout QA diagnostics and separate primary causes from cascades."""
    combined: List[Dict[str, Any]] = []
    seen_keys: Set[Tuple[str, str, int]] = set()

    for sh in static_hazards:
        sig = (sh["code"], sh["file"], int(sh["line"]))
        if sig not in seen_keys:
            seen_keys.add(sig)
            src_kind = sh.get("source", "static_ast")
            sev = sh.get("severity", "error")
            if (
                downgrade_heuristic_ast
                and src_kind == "static_ast"
                and sh["code"] in HEURISTIC_STATIC_AST_CODES
                and sev == "error"
            ):
                sev = "warning"
            combined.append({**sh, "severity": sev, "source": src_kind, "is_fatal_tail": False})

    for le in log_data.get("errors", []):
        sig = (le["code"], le["file"], int(le["line"]))
        if sig in seen_keys:
            continue
        seen_keys.add(sig)
        combined.append(le)

    # Missing characters from TeX log -> E04 (deduplicate by font)
    missing_chars = log_data.get("missing_characters", [])
    if missing_chars:
        sample = missing_chars[:4]
        chars_desc = ", ".join(f"{mc['char']} in {mc['font']}" for mc in sample)
        combined.append(
            {
                "code": "E04_ENGINE_OR_FONT_MISMATCH",
                "severity": "error",
                "source": "tex_log",
                "file": missing_chars[0]["file"],
                "line": 1,
                "snippet": missing_chars[0]["raw"][:120],
                "message": f"TeX log reported {len(missing_chars)} missing glyph(s) that render blank/tofu: {chars_desc}.",
                "suggested_fix": "Use a Unicode/CJK font covering these glyphs (e.g. xelatex + FandolSong/Noto Serif CJK SC) or replace raw Unicode math symbols with LaTeX commands.",
                "is_fatal_tail": False,
            }
        )

    for bd in blg_data.get("diagnostics", []):
        if bd["code"] == "E12_UNRESOLVED_CITATION_OR_REF":
            if any(
                c["code"] == "E12_UNRESOLVED_CITATION_OR_REF" and bd.get("snippet") and bd["snippet"] in c.get("snippet", "")
                for c in combined
            ):
                continue
        sig = (bd["code"], bd["file"], int(bd["line"]))
        if sig not in seen_keys:
            seen_keys.add(sig)
            combined.append(bd)

    for ur in log_data.get("undefined_references", []):
        sig = ("E12_UNRESOLVED_CITATION_OR_REF", ur["file"], int(ur["line"]))
        if sig not in seen_keys:
            seen_keys.add(sig)
            combined.append(
                {
                    "code": "E12_UNRESOLVED_CITATION_OR_REF",
                    "severity": "error",
                    "source": "tex_log",
                    "file": ur["file"],
                    "line": ur["line"],
                    "snippet": f"\\ref{{{ur['label']}}}",
                    "message": f"Undefined cross-reference '{ur['label']}' on page {ur['page']}.",
                    "suggested_fix": f"Ensure '\\label{{{ur['label']}}}' exists and run a second LaTeX pass.",
                    "is_fatal_tail": False,
                }
            )

    for oh in log_data.get("overfull_hboxes", []):
        if oh["pt"] > max_overfull_pt:
            combined.append(
                {
                    "code": "E13_LAYOUT_OVERFLOW_OR_RESIZE_ABUSE",
                    "severity": "warning",
                    "source": "tex_log",
                    "file": oh["file"],
                    "line": oh["line_start"],
                    "snippet": oh["raw"],
                    "message": f"Overfull \\hbox ({oh['pt']:.1f}pt too wide) at lines {oh['line_start']}--{oh['line_end']}.",
                    "suggested_fix": "Wrap wide tables with 'tabularx'/'p{...}', adjust '\\tabcolsep', break long inline math, or enable 'microtype'.",
                    "is_fatal_tail": False,
                }
            )
    for fo in log_data.get("float_overflows", []):
        combined.append(
            {
                "code": "E13_LAYOUT_OVERFLOW_OR_RESIZE_ABUSE",
                "severity": "warning",
                "source": "tex_log",
                "file": fo["file"],
                "line": fo["line"],
                "snippet": fo["raw"],
                "message": f"Float too large for page by {fo['pt']:.1f}pt.",
                "suggested_fix": "Reduce float height/scale or split across subfigures/longtable.",
                "is_fatal_tail": False,
            }
        )

    # Surface critical PDF visual/geometric QA findings
    if isinstance(pdf_layout_qa, dict):
        for issue in pdf_layout_qa.get("issues", []):
            kind = issue.get("kind", "")
            sev = issue.get("severity", "warning")
            code = "E04_ENGINE_OR_FONT_MISMATCH" if kind == "tofu_glyph" else "E13_LAYOUT_OVERFLOW_OR_RESIZE_ABUSE"
            combined.append(
                {
                    "code": code,
                    "severity": sev,
                    "source": "pdf_visual_qa",
                    "file": f"PDF:page_{issue.get('page', 1)}",
                    "line": int(issue.get("page", 1)),
                    "snippet": str(issue.get("snippet", ""))[:120],
                    "message": str(issue.get("message", "")),
                    "suggested_fix": str(issue.get("suggested_fix", "Inspect rendered PNG preview and adjust table/figure layout.")),
                    "is_fatal_tail": False,
                }
            )

    if log_data.get("rerun_needed"):
        combined.append(
            {
                "code": "E14_CONVERGENCE_RERUN_NEEDED",
                "severity": "warning",
                "source": "tex_log",
                "file": combined[0]["file"] if combined else "main.tex",
                "line": 1,
                "snippet": log_data["rerun_reasons"][0],
                "message": "LaTeX log reports unconverged labels/citations requiring another compilation pass.",
                "suggested_fix": "Run an additional TeX pass until .aux stabilizes and rerun warnings disappear.",
                "is_fatal_tail": False,
            }
        )

    primaries: List[Dict[str, Any]] = []
    cascades: List[Dict[str, Any]] = []
    math_anchors = [
        d for d in combined if d["source"] == "static_ast" and d["code"] == "E06_ILLEGAL_NESTED_OR_MATH_MODE"
    ]

    for idx, item in enumerate(combined, start=1):
        diag = {k: v for k, v in item.items() if k != "is_fatal_tail"}
        diag["id"] = f"D{idx:03d}"
        diag["category_title"] = ROOT_CAUSE_DESCRIPTIONS.get(diag["code"], diag["code"])

        is_cascade = False
        cascade_reason = None

        if item.get("is_fatal_tail") and primaries:
            is_cascade = True
            cascade_reason = f"TeX emergency termination triggered by earlier error {primaries[0]['id']}"
        elif item.get("source") == "tex_log" and item["code"] in {
            "E06_ILLEGAL_NESTED_OR_MATH_MODE",
            "E07_TABULAR_ALIGNMENT_OR_COLSPEC",
            "E08_UNESCAPED_SPECIAL_OR_BRACE",
        }:
            for anchor in math_anchors:
                if anchor["file"] == item["file"] and abs(int(item["line"]) - int(anchor["line"])) <= 8:
                    is_cascade = True
                    cascade_reason = f"Downstream TeX math recovery noise from nested display math at {anchor['file']}:{anchor['line']}"
                    break

        diag["is_cascade"] = is_cascade
        if cascade_reason:
            diag["cascade_reason"] = cascade_reason

        if is_cascade:
            cascades.append(diag)
        else:
            primaries.append(diag)

    return primaries, cascades


def diagnose_project(
    work_dir: Path,
    log_path: Optional[Path] = None,
    blg_path: Optional[Path] = None,
    fls_path: Optional[Path] = None,
    max_overfull_pt: float = 15.0,
    pdf_layout_qa: Optional[Dict[str, Any]] = None,
    clean_tex_build: Optional[bool] = None,
) -> Dict[str, Any]:
    insp_path = work_dir / "project_inspection.json"
    if not insp_path.exists():
        from inspect_project import inspect_project

        inspection = inspect_project(work_dir=work_dir)
    else:
        inspection = read_json(insp_path)

    manifest_path = work_dir / "manifest.json"
    toolchain = read_json(manifest_path).get("toolchain") if manifest_path.exists() else None

    bm_obj: Dict[str, Any] = {}
    bm_path = work_dir / "build_manifest.json"
    if bm_path.exists():
        try:
            bm_obj = read_json(bm_path)
        except Exception:
            bm_obj = {}

    if pdf_layout_qa is None and bm_obj:
        pdf_layout_qa = bm_obj.get("pdf_inspection", {}).get("layout_qa")

    if clean_tex_build is None:
        pdf_insp = bm_obj.get("pdf_inspection", {}) if bm_obj else {}
        clean_tex_build = (
            bool(bm_obj.get("compiler_available", False))
            and bm_obj.get("final_exit_code") == 0
            and bool(pdf_insp.get("exists"))
            and int(pdf_insp.get("page_count", 0)) > 0
        )

    project_dir = work_dir / "project"
    project_files_set: Set[str] = set()
    if project_dir.exists():
        for p in project_dir.rglob("*"):
            if p.is_file():
                project_files_set.add(rel_posix(p, project_dir))

    main_tex = inspection.get("main_tex") or "main.tex"
    jobname = Path(main_tex).stem
    tex_workdir_rel = inspection.get("tex_workdir") or "."
    default_bib = (inspection.get("bib_files") or ["refs.bib"])[0]

    logs_dir = work_dir / "build_logs"
    eff_log = log_path or (logs_dir / f"{jobname}.log")
    eff_blg = blg_path or (logs_dir / f"{jobname}.blg")
    eff_fls = fls_path or (logs_dir / f"{jobname}.fls")

    log_data = parse_tex_log(
        eff_log,
        project_files_set,
        tex_workdir_rel=tex_workdir_rel,
        default_main=main_tex,
        toolchain=toolchain,
    )
    blg_data = parse_blg_log(eff_blg, default_bib=Path(default_bib).name)
    fls_inputs = parse_fls_recorder(eff_fls)

    downgrade_heuristic_ast = bool(clean_tex_build) and log_data.get("exists", False) and len(log_data.get("errors", [])) == 0
    primaries, cascades = merge_and_separate_cascades(
        log_data=log_data,
        blg_data=blg_data,
        static_hazards=inspection.get("static_hazards", []),
        pdf_layout_qa=pdf_layout_qa,
        max_overfull_pt=max_overfull_pt,
        downgrade_heuristic_ast=downgrade_heuristic_ast,
    )

    primary_errors = [d for d in primaries if d["severity"] == "error"]
    primary_warnings = [d for d in primaries if d["severity"] != "error"]

    by_code: Dict[str, int] = {}
    by_file: Dict[str, int] = {}
    for d in primaries:
        by_code[d["code"]] = by_code.get(d["code"], 0) + 1
        by_file[d["file"]] = by_file.get(d["file"], 0) + 1

    report = {
        "schema_version": "2.0",
        "diagnosed_at": utc_now_iso(),
        "main_tex": main_tex,
        "log_parsed": log_data["exists"],
        "blg_parsed": blg_data["exists"],
        "fls_input_count": len(fls_inputs),
        "engine_banner": log_data["engine_banner"],
        "documentclass_version": log_data["documentclass_version"],
        "loaded_packages": log_data["loaded_packages"],
        "bib_processor_version": blg_data["version"],
        "summary": {
            "primary_error_count": len(primary_errors),
            "primary_warning_count": len(primary_warnings),
            "cascade_count": len(cascades),
            "undefined_ref_count": len(log_data["undefined_references"]),
            "undefined_cite_count": len(
                set(x["key"] for x in log_data["undefined_citations"]) | set(blg_data["missing_entries"])
            ),
            "missing_char_count": len(log_data["missing_characters"]),
            "bib_error_count": blg_data["error_count"],
            "bib_warning_count": blg_data["warning_count"],
            "overfull_hbox_count": len(log_data["overfull_hboxes"]),
            "max_overfull_hbox_pt": max((x["pt"] for x in log_data["overfull_hboxes"]), default=0.0),
            "rerun_needed": log_data["rerun_needed"],
            "counts_by_code": by_code,
            "counts_by_file": by_file,
        },
        "primary_diagnostics": primaries,
        "cascade_diagnostics": cascades,
        "undefined_references": log_data["undefined_references"],
        "undefined_citations": log_data["undefined_citations"],
        "multiply_defined_labels": log_data["multiply_defined_labels"],
        "missing_characters": log_data["missing_characters"],
        "bib_missing_entries": blg_data["missing_entries"],
        "bib_warnings": blg_data["warnings"],
        "overfull_hboxes": log_data["overfull_hboxes"],
        "rerun_reasons": log_data["rerun_reasons"],
    }
    write_json(work_dir / "diagnostics.json", report)
    return report


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Parse TeX .log/.blg + static AST + PDF QA to pinpoint root-cause errors.")
    parser.add_argument("--work-dir", type=Path, default=DEFAULT_WORK_DIR)
    parser.add_argument("--log", type=Path, default=None)
    parser.add_argument("--blg", type=Path, default=None)
    parser.add_argument("--max-overfull-pt", type=float, default=15.0)
    args = parser.parse_args(argv)

    rep = diagnose_project(
        work_dir=args.work_dir,
        log_path=args.log,
        blg_path=args.blg,
        max_overfull_pt=args.max_overfull_pt,
    )
    s = rep["summary"]
    print(
        f"[diagnose] primary_errors={s['primary_error_count']} warnings={s['primary_warning_count']} "
        f"cascades={s['cascade_count']} undef_refs={s['undefined_ref_count']} undef_cites={s['undefined_cite_count']} "
        f"missing_chars={s['missing_char_count']}"
    )
    for d in rep["primary_diagnostics"][:15]:
        print(f"  - [{d['id']}][{d['code']}][{d['severity']}] {d['file']}:{d['line']} :: {d['message']}")
        print(f"      Fix: {d['suggested_fix']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
