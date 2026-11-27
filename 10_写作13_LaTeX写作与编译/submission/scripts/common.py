#!/usr/bin/env python3
"""Shared utilities for LaTeX Writing and Compilation Harbor Skill."""

import sys

sys.dont_write_bytecode = True

import difflib
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

SKILL_ROOT = Path(__file__).resolve().parent.parent

DEFAULT_INPUT_DIR = Path(os.environ.get("HARBOR_INPUT_DIR", "/input"))
DEFAULT_WORK_DIR = Path(os.environ.get("HARBOR_WORK_DIR", "/app/work"))
DEFAULT_OUTPUT_DIR = Path(os.environ.get("HARBOR_OUTPUT_DIR", "/app/output"))

TEX_AUX_EXTENSIONS: Set[str] = {
    ".aux",
    ".bbl",
    ".bcf",
    ".blg",
    ".fdb_latexmk",
    ".fls",
    ".glg",
    ".glo",
    ".gls",
    ".idx",
    ".ilg",
    ".ind",
    ".lof",
    ".log",
    ".lot",
    ".nav",
    ".out",
    ".run.xml",
    ".snm",
    ".synctex",
    ".synctex.gz",
    ".toc",
    ".vrb",
    ".xdv",
}

TEXT_SOURCE_EXTENSIONS: Set[str] = {
    ".tex",
    ".ltx",
    ".cls",
    ".sty",
    ".bst",
    ".bib",
    ".bbx",
    ".cbx",
    ".cfg",
    ".def",
    ".fd",
    ".clo",
    ".md",
    ".txt",
    ".json",
    ".yaml",
    ".yml",
    ".csv",
    ".tsv",
}

VERBATIM_ENVS: Set[str] = {
    "verbatim",
    "verbatim*",
    "lstlisting",
    "minted",
    "Verbatim",
    "BVerbatim",
    "LVerbatim",
    "filecontents",
    "filecontents*",
}


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def read_text_safe(path: Path) -> Tuple[str, str]:
    """Read text file safely across UTF-8, UTF-8-BOM, GB18030, and Latin-1."""
    raw = path.read_bytes()
    for enc in ("utf-8-sig", "utf-8", "gb18030", "latin-1"):
        try:
            text = raw.decode(enc)
            used = "utf-8" if enc == "utf-8-sig" and not raw.startswith(b"\xef\xbb\xbf") else enc
            return text.replace("\r\n", "\n").replace("\r", "\n"), used
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace").replace("\r\n", "\n").replace("\r", "\n"), "utf-8-replace"


def write_utf8(path: Path, content: str) -> None:
    """Write deterministic LF-normalized UTF-8 text."""
    path.parent.mkdir(parents=True, exist_ok=True)
    normalized = content.replace("\r\n", "\n").replace("\r", "\n")
    path.write_text(normalized, encoding="utf-8", newline="\n")


def write_json(path: Path, data: Any) -> None:
    write_utf8(path, json.dumps(data, ensure_ascii=False, indent=2) + "\n")


def read_json(path: Path) -> Any:
    text, _ = read_text_safe(path)
    return json.loads(text)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def is_aux_artifact(path: Path) -> bool:
    name_lower = path.name.lower()
    if name_lower.endswith(".synctex.gz") or name_lower.endswith(".run.xml"):
        return True
    return path.suffix.lower() in TEX_AUX_EXTENSIONS


def rel_posix(path: Path, base: Path) -> str:
    try:
        return path.resolve().relative_to(base.resolve()).as_posix()
    except ValueError:
        return path.as_posix()


def find_unescaped_percent(line: str) -> int:
    """Return index of first unescaped '%' in a line, or -1 if none.

    Accounts for '\\\\' vs '\\%' and skips \\verb<delim>...<delim> and \\url{...}.
    """
    i = 0
    n = len(line)
    while i < n:
        # Skip \verb*<char>...<char> or \verb<char>...<char>
        if line.startswith("\\verb", i) and (i + 5 < n) and not line[i + 5].isalpha():
            j = i + 5
            if j < n and line[j] == "*":
                j += 1
            if j < n:
                delim = line[j]
                end_delim = line.find(delim, j + 1)
                if end_delim != -1:
                    i = end_delim + 1
                    continue
        # Skip \url{...} and \href{...} first brace arg (URLs often contain %)
        for url_cmd in ("\\url{", "\\nolinkurl{", "\\href{"):
            if line.startswith(url_cmd, i):
                depth = 1
                j = i + len(url_cmd)
                while j < n and depth > 0:
                    if line[j] == "{" and (j == 0 or line[j - 1] != "\\"):
                        depth += 1
                    elif line[j] == "}" and (j == 0 or line[j - 1] != "\\"):
                        depth -= 1
                    j += 1
                i = j
                break
        else:
            ch = line[i]
            if ch == "%":
                backslashes = 0
                k = i - 1
                while k >= 0 and line[k] == "\\":
                    backslashes += 1
                    k -= 1
                if backslashes % 2 == 0:
                    return i
            i += 1
    return -1


def strip_latex_comments(text: str, keep_lines: bool = True, blank_verbatim: bool = False) -> str:
    """Strip LaTeX comments while preserving exact 1-based line numbers."""
    lines = text.split("\n")
    out_lines: List[str] = []
    in_verbatim: Optional[str] = None

    begin_re = re.compile(r"\\begin\s*\{\s*([^}]+)\s*\}")

    for line in lines:
        if in_verbatim is not None:
            end_pat = re.compile(r"\\end\s*\{\s*" + re.escape(in_verbatim) + r"\s*\}")
            m_end = end_pat.search(line)
            if m_end:
                in_verbatim = None
                out_lines.append("" if blank_verbatim else line)
            else:
                out_lines.append("" if blank_verbatim else line)
            continue

        pct = find_unescaped_percent(line)
        active = line if pct == -1 else line[:pct]

        for m_beg in begin_re.finditer(active):
            env_name = m_beg.group(1).strip()
            if env_name in VERBATIM_ENVS:
                end_pat = re.compile(r"\\end\s*\{\s*" + re.escape(env_name) + r"\s*\}")
                if not end_pat.search(active[m_beg.end() :]):
                    in_verbatim = env_name
                    break

        if keep_lines or active.strip():
            out_lines.append(active)
    return "\n".join(out_lines)


def line_number_at(text: str, offset: int) -> int:
    return text.count("\n", 0, max(0, offset)) + 1


def extract_brace_group(text: str, open_brace_idx: int) -> Tuple[Optional[str], int]:
    """Given index of '{', return (inner_content, index_after_closing_brace)."""
    if open_brace_idx >= len(text) or text[open_brace_idx] != "{":
        return None, open_brace_idx
    depth = 0
    i = open_brace_idx
    n = len(text)
    while i < n:
        ch = text[i]
        if ch == "\\":
            i += 2
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return text[open_brace_idx + 1 : i], i + 1
        i += 1
    return None, n


def extract_bracket_group(text: str, open_bracket_idx: int) -> Tuple[Optional[str], int]:
    """Given index of '[', return (inner_content, index_after_closing_bracket)."""
    if open_bracket_idx >= len(text) or text[open_bracket_idx] != "[":
        return None, open_bracket_idx
    depth = 0
    i = open_bracket_idx
    n = len(text)
    while i < n:
        ch = text[i]
        if ch == "\\":
            i += 2
            continue
        if ch == "[":
            depth += 1
        elif ch == "]":
            depth -= 1
            if depth == 0:
                return text[open_bracket_idx + 1 : i], i + 1
        i += 1
    return None, n


def extract_macro_calls(
    uncommented_text: str,
    macro_names: List[str],
    num_args: int = 1,
) -> List[Dict[str, Any]]:
    """Extract macro calls with optional [...] and required {...} arguments."""
    if not macro_names:
        return []
    escaped = "|".join(re.escape(m) for m in sorted(macro_names, key=len, reverse=True))
    pattern = re.compile(r"\\(" + escaped + r")(?![A-Za-z@])")
    results: List[Dict[str, Any]] = []
    n = len(uncommented_text)

    for match in pattern.finditer(uncommented_text):
        macro = match.group(1)
        start = match.start()
        line_no = line_number_at(uncommented_text, start)
        idx = match.end()
        if idx < n and uncommented_text[idx] == "*":
            macro = macro + "*"
            idx += 1

        while idx < n and uncommented_text[idx].isspace():
            idx += 1
        opt_arg: Optional[str] = None
        if idx < n and uncommented_text[idx] == "[":
            opt_arg, idx = extract_bracket_group(uncommented_text, idx)

        args: List[str] = []
        ok = True
        for _ in range(num_args):
            while idx < n and uncommented_text[idx].isspace():
                idx += 1
            if idx < n and uncommented_text[idx] == "{":
                arg_val, idx = extract_brace_group(uncommented_text, idx)
                if arg_val is None:
                    ok = False
                    break
                args.append(arg_val)
            else:
                ok = False
                break
        if ok:
            results.append(
                {
                    "macro": macro,
                    "opt": opt_arg,
                    "args": args,
                    "line": line_no,
                    "offset": start,
                }
            )
    return results


def normalize_num_token(tok: str) -> str:
    t = tok.strip().lstrip("+")
    if "." in t and "e" not in t.lower():
        # Preserve meaningful decimal representation while normalizing leading +.5 -> 0.5
        if t.startswith("."):
            t = "0" + t
        elif t.startswith("-."):
            t = "-0." + t[2:]
    return t


def extract_tabular_numbers(uncommented_tex: str) -> List[str]:
    """Extract domain numeric values inside tabular/longtable/tabularx cells.

    Excludes structural numbers in \\begin{tabular}{p{3cm}}, \\multicolumn{2},
    \\multirow{2}, \\cmidrule{2-4}, \\cline{2-4}, \\rule{...}{...}, and \\cite{...}.
    """
    env_re = re.compile(
        r"\\begin\s*\{\s*(tabular\*?|tabularx|longtable|tabu)\s*\}(.*?)\\end\s*\{\s*\1\s*\}",
        re.DOTALL,
    )
    tokens: List[str] = []
    num_re = re.compile(r"(?<![A-Za-z0-9_\\:])-?(?:\d+\.\d+|\d+)(?:[eE][+-]?\d+)?(?![A-Za-z_])")

    for m in env_re.finditer(uncommented_tex):
        env_name = m.group(1)
        body = m.group(2)
        idx = 0
        # Strip width & colspec brace groups at start of tabular/tabular*/tabularx/longtable
        while idx < len(body) and body[idx].isspace():
            idx += 1
        if idx < len(body) and body[idx] == "[":
            _, idx = extract_bracket_group(body, idx)
        expected_braces = 2 if env_name in ("tabular*", "tabularx") else 1
        for _ in range(expected_braces):
            while idx < len(body) and body[idx].isspace():
                idx += 1
            if idx < len(body) and body[idx] == "{":
                _, idx = extract_brace_group(body, idx)
        cell_area = body[idx:]

        # Remove structural macros whose numeric args are layout spans, not scientific data
        cell_area = re.sub(r"\\multicolumn\s*\{\s*\d+\s*\}\s*\{[^}]*\}", "", cell_area)
        cell_area = re.sub(r"\\multirow(?:\[[^\]]*\])?\s*\{\s*[\d.*]+\s*\}\s*\{[^}]*\}", "", cell_area)
        cell_area = re.sub(r"\\(?:cmidrule|cline)\s*(?:\([^)]*\))?\s*\{\s*[\d\-]+\s*\}", "", cell_area)
        cell_area = re.sub(r"\\(?:vspace|hspace|addlinespace|rule|setlength)\*?\s*(?:\[[^\]]*\])?(?:\{[^}]*\})+", "", cell_area)
        cell_area = re.sub(r"\\(?:cite|citet|citep|parencite|textcite|ref|eqref|autoref|cref|Cref|label)\*?\s*(?:\[[^\]]*\])?\{[^}]*\}", "", cell_area)
        cell_area = re.sub(r"\[[0-9.\-]+(?:pt|mm|cm|em|ex|in)\]", "", cell_area)

        for nm in num_re.finditer(cell_area):
            val = normalize_num_token(nm.group(0))
            if "." in val or "e" in val.lower() or len(val.lstrip("-")) >= 2:
                tokens.append(val)
    return tokens


def extract_markdown_table_numbers(md_text: str) -> List[str]:
    """Extract numeric values from Markdown pipe tables."""
    tokens: List[str] = []
    num_re = re.compile(r"(?<![A-Za-z0-9_])-?(?:\d+\.\d+|\d+)(?:[eE][+-]?\d+)?(?![A-Za-z_])")
    for line in md_text.split("\n"):
        s = line.strip()
        if not (s.startswith("|") and s.endswith("|") and "|" in s[1:-1]):
            continue
        # Skip separator row |---|---|
        if re.fullmatch(r"[\|\s:\-]+", s):
            continue
        for nm in num_re.finditer(s):
            val = normalize_num_token(nm.group(0))
            if "." in val or "e" in val.lower() or len(val.lstrip("-")) >= 2:
                tokens.append(val)
    return tokens


def extract_all_numeric_tokens(text: str) -> Set[str]:
    num_re = re.compile(r"(?<![A-Za-z0-9_])-?(?:\d+\.\d+|\d+)(?:[eE][+-]?\d+)?(?![A-Za-z_])")
    return {normalize_num_token(m.group(0)) for m in num_re.finditer(text)}


def _run_probe_cmd(cmd: List[str], timeout: float = 6.0) -> Tuple[int, str]:
    try:
        proc = subprocess.run(
            cmd,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=timeout,
            check=False,
        )
        out = proc.stdout.decode("utf-8", errors="replace").strip()
        return proc.returncode, out
    except subprocess.TimeoutExpired:
        return 124, "timeout_during_version_probe"
    except Exception as exc:
        return 127, str(exc)


def probe_toolchain(simulate_no_compiler: bool = False) -> Dict[str, Any]:
    """Probe TeX compilers, bibliography processors, kpsewhich, fonts, and PDF tools."""
    tex_bins = [
        "pdflatex",
        "xelatex",
        "lualatex",
        "latexmk",
        "bibtex",
        "biber",
        "kpsewhich",
        "fc-list",
        "pdftoppm",
    ]
    tools: Dict[str, Dict[str, Any]] = {}

    for name in tex_bins:
        if simulate_no_compiler and name in ("pdflatex", "xelatex", "lualatex", "latexmk", "bibtex", "biber", "kpsewhich"):
            tools[name] = {"available": False, "path": None, "version": None, "simulated_absent": True}
            continue
        found = shutil.which(name)
        if not found:
            tools[name] = {"available": False, "path": None, "version": None}
            continue
        # Defer slow Perl PAR archive extraction on 'biber --version' and 'latexmk --version' during fast probe
        if name in ("biber", "latexmk", "fc-list", "pdftoppm"):
            tools[name] = {
                "available": True,
                "path": Path(found).as_posix(),
                "version": f"{name} (on PATH: {Path(found).name})",
            }
            continue
        rc, out = _run_probe_cmd([found, "--version"], timeout=5.0)
        first_line = out.splitlines()[0].strip() if out else ""
        tools[name] = {
            "available": True,
            "path": Path(found).as_posix(),
            "version": first_line or f"{name} (detected)",
        }

    # Python libraries probe
    python_libs: Dict[str, Any] = {}
    for mod_name, import_name in (("pymupdf", "pymupdf"), ("pypdf", "pypdf"), ("Pillow", "PIL")):
        try:
            mod = __import__(import_name)
            ver = getattr(mod, "__version__", "installed")
            python_libs[mod_name] = {"available": True, "version": str(ver)}
        except Exception:
            python_libs[mod_name] = {"available": False, "version": None}

    # Font discovery sample via fc-list
    discovered_fonts: Dict[str, Any] = {"available": False, "total_families": 0, "cjk_candidates": [], "serif_candidates": []}
    if tools["fc-list"]["available"]:
        rc, out = _run_probe_cmd([tools["fc-list"]["path"], ":", "family"], timeout=6.0)
        if rc == 0 and out:
            families: Set[str] = set()
            for raw_line in out.splitlines():
                for part in raw_line.split(","):
                    fam = part.strip()
                    if fam:
                        families.add(fam)
            cjk_keywords = ("cjk", "noto", "source han", "fandol", "simsun", "simhei", "kaiti", "fangsong", "yahei", "wenquanyi", "droid sans fallback", "song", "hei")
            serif_keywords = ("latin modern", "tex gyre", "times", "liberation serif", "dejavu serif", "palatino", "garamond", "charter", "stix", "cambria")
            sorted_fams = sorted(families)
            discovered_fonts = {
                "available": True,
                "total_families": len(sorted_fams),
                "cjk_candidates": [f for f in sorted_fams if any(k in f.lower() for k in cjk_keywords)][:25],
                "serif_candidates": [f for f in sorted_fams if any(k in f.lower() for k in serif_keywords)][:25],
            }

    any_compiler = any(tools[k]["available"] for k in ("pdflatex", "xelatex", "lualatex"))
    return {
        "probed_at": utc_now_iso(),
        "compiler_available": any_compiler,
        "simulate_no_compiler": simulate_no_compiler,
        "python_version": sys.version.split()[0],
        "tools": tools,
        "python_libs": python_libs,
        "fonts": discovered_fonts,
    }


def get_or_probe_toolchain(work_dir: Optional[Path], simulate_no_compiler: bool = False) -> Dict[str, Any]:
    """Return cached toolchain from work_dir/manifest.json when matching simulate_no_compiler, else probe."""
    if work_dir is not None:
        manifest_path = work_dir / "manifest.json"
        if manifest_path.exists():
            try:
                tc = read_json(manifest_path).get("toolchain")
                if isinstance(tc, dict) and bool(tc.get("simulate_no_compiler", False)) == bool(simulate_no_compiler):
                    return tc
            except Exception:
                pass
    return probe_toolchain(simulate_no_compiler=simulate_no_compiler)


def prepare_tex_runtime_env(work_dir: Path, toolchain: Optional[Dict[str, Any]] = None) -> Dict[str, str]:
    """Build a sandbox-safe environment with writable TEXMFVAR and Fontconfig cache.

    Prevents 'texmf-var/fonts/cache does not exist' and read-only container cache failures
    in xelatex/lualatex/pdflatex while exposing TeX Live OpenType/TrueType fonts to Fontconfig.
    """
    env = os.environ.copy()
    cache_root = work_dir / ".texcache"
    texmfvar = cache_root / "texmfvar"
    fccache = cache_root / "fontconfig"
    texmfvar.mkdir(parents=True, exist_ok=True)
    fccache.mkdir(parents=True, exist_ok=True)
    env["TEXMFVAR"] = texmfvar.as_posix()

    fc_conf = cache_root / "fonts.conf"
    if not fc_conf.exists():
        kpse_bin = None
        if toolchain and toolchain.get("tools", {}).get("kpsewhich", {}).get("available"):
            kpse_bin = toolchain["tools"]["kpsewhich"]["path"]
        else:
            kpse_bin = shutil.which("kpsewhich")

        texmfdist = ""
        if kpse_bin:
            rc, out = _run_probe_cmd([kpse_bin, "-var-value=TEXMFDIST"], timeout=5.0)
            if rc == 0 and out:
                texmfdist = out.splitlines()[0].strip().replace("\\", "/")

        dir_entries: List[str] = []
        if texmfdist:
            dir_entries.append(f"  <dir>{texmfdist}/fonts/opentype</dir>")
            dir_entries.append(f"  <dir>{texmfdist}/fonts/truetype</dir>")
        for sys_font_dir in ("/usr/share/fonts", "/usr/local/share/fonts", "C:/Windows/Fonts"):
            if Path(sys_font_dir).exists():
                dir_entries.append(f"  <dir>{sys_font_dir}</dir>")

        shared_fccache = Path(tempfile.gettempdir()) / "latex_skill_fontconfig_cache"
        try:
            shared_fccache.mkdir(parents=True, exist_ok=True)
            shared_cache_xml = f"  <cachedir>{shared_fccache.as_posix()}</cachedir>\n"
        except Exception:
            shared_cache_xml = ""

        conf_xml = (
            '<?xml version="1.0"?>\n'
            "<fontconfig>\n"
            '  <include ignore_missing="yes">/etc/fonts/fonts.conf</include>\n'
            + ("\n".join(dir_entries) + "\n" if dir_entries else "")
            + shared_cache_xml
            + f"  <cachedir>{fccache.as_posix()}</cachedir>\n"
            "</fontconfig>\n"
        )
        write_utf8(fc_conf, conf_xml)

    if not env.get("FONTCONFIG_FILE"):
        env["FONTCONFIG_FILE"] = str(fc_conf)
    return env


def batch_kpsewhich(filenames: List[str], kpsewhich_path: Optional[str]) -> Dict[str, Optional[str]]:
    """Resolve multiple TeX resource filenames via a single batched kpsewhich call."""
    unique = [f for f in dict.fromkeys(filenames) if f]
    if not unique or not kpsewhich_path:
        return {f: None for f in unique}

    resolved: Dict[str, Optional[str]] = {f: None for f in unique}
    try:
        proc = subprocess.run(
            [kpsewhich_path, *unique],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=15.0,
            check=False,
        )
        lines = [ln.strip() for ln in proc.stdout.decode("utf-8", errors="replace").splitlines() if ln.strip()]
        # Map returned paths back by basename (case-insensitive fallback)
        by_basename: Dict[str, str] = {}
        for ln in lines:
            p = Path(ln)
            by_basename[p.name] = p.as_posix()
            by_basename[p.name.lower()] = p.as_posix()
        for f in unique:
            target = Path(f).name
            resolved[f] = by_basename.get(target) or by_basename.get(target.lower())
    except Exception:
        pass
    return resolved


def compute_unified_diffs(original_dir: Path, current_dir: Path) -> List[Dict[str, Any]]:
    """Compute file-by-file change summary and unified diffs between original snapshot and project."""
    changes: List[Dict[str, Any]] = []
    orig_files: Dict[str, Path] = {}
    curr_files: Dict[str, Path] = {}

    if original_dir.exists():
        for p in sorted(original_dir.rglob("*")):
            if p.is_file() and not is_aux_artifact(p):
                orig_files[rel_posix(p, original_dir)] = p
    if current_dir.exists():
        for p in sorted(current_dir.rglob("*")):
            if p.is_file() and not is_aux_artifact(p):
                curr_files[rel_posix(p, current_dir)] = p

    all_rels = sorted(set(orig_files.keys()) | set(curr_files.keys()))
    for rel in all_rels:
        op = orig_files.get(rel)
        cp = curr_files.get(rel)
        suffix = Path(rel).suffix.lower()
        is_text = suffix in TEXT_SOURCE_EXTENSIONS
        if op and not cp:
            changes.append({"file": rel, "action": "deleted", "added_lines": 0, "removed_lines": 0, "diff": ""})
        elif cp and not op:
            if is_text:
                ctext, _ = read_text_safe(cp)
                line_cnt = len(ctext.splitlines())
                diff_lines = list(
                    difflib.unified_diff(
                        [],
                        ctext.splitlines(),
                        fromfile=f"a/{rel}",
                        tofile=f"b/{rel}",
                        lineterm="",
                    )
                )
                changes.append(
                    {
                        "file": rel,
                        "action": "added",
                        "added_lines": line_cnt,
                        "removed_lines": 0,
                        "diff": "\n".join(diff_lines[:200]),
                    }
                )
            else:
                changes.append({"file": rel, "action": "added_binary", "added_lines": 0, "removed_lines": 0, "diff": ""})
        elif op and cp:
            if sha256_file(op) == sha256_file(cp):
                continue
            if is_text:
                otext, _ = read_text_safe(op)
                ctext, _ = read_text_safe(cp)
                diff_lines = list(
                    difflib.unified_diff(
                        otext.splitlines(),
                        ctext.splitlines(),
                        fromfile=f"a/{rel}",
                        tofile=f"b/{rel}",
                        lineterm="",
                    )
                )
                added = sum(1 for ln in diff_lines if ln.startswith("+") and not ln.startswith("+++"))
                removed = sum(1 for ln in diff_lines if ln.startswith("-") and not ln.startswith("---"))
                changes.append(
                    {
                        "file": rel,
                        "action": "modified",
                        "added_lines": added,
                        "removed_lines": removed,
                        "diff": "\n".join(diff_lines[:300]),
                    }
                )
            else:
                changes.append({"file": rel, "action": "modified_binary", "added_lines": 0, "removed_lines": 0, "diff": ""})
    return changes


def preserve_output_contract(case_data: Optional[Dict[str, Any]], payload: Dict[str, Any]) -> Dict[str, Any]:
    """Ensure result.json preserves case_id and every field declared in case.json output_contract."""
    result: Dict[str, Any] = {}
    case_obj = case_data if isinstance(case_data, dict) else {}

    case_id = (
        payload.get("case_id")
        or case_obj.get("case_id")
        or case_obj.get("id")
        or "unknown_case"
    )
    result["case_id"] = case_id

    contract = case_obj.get("output_contract")
    if isinstance(contract, dict):
        # Handle JSON-Schema style output_contract or flat template dict
        if "properties" in contract and isinstance(contract["properties"], dict):
            for key, prop_spec in contract["properties"].items():
                if key in payload:
                    result[key] = payload[key]
                elif isinstance(prop_spec, dict) and "default" in prop_spec:
                    result[key] = prop_spec["default"]
                else:
                    p_type = prop_spec.get("type") if isinstance(prop_spec, dict) else None
                    result[key] = [] if p_type == "array" else ({} if p_type == "object" else None)
            if isinstance(contract.get("required"), list):
                for req_key in contract["required"]:
                    if req_key not in result:
                        result[req_key] = payload.get(req_key)
        elif "required_fields" in contract and isinstance(contract["required_fields"], list):
            for key in contract["required_fields"]:
                result[key] = payload.get(key)
            for k, v in contract.items():
                if k != "required_fields" and k not in result:
                    result[k] = payload.get(k, v)
        else:
            for key, default_val in contract.items():
                result[key] = payload.get(key, default_val)
    elif isinstance(contract, list):
        for key in contract:
            if isinstance(key, str):
                result[key] = payload.get(key)

    # Always merge payload fields (overwriting None placeholders with actual computed values)
    for key, val in payload.items():
        if key == "case_id":
            continue
        result[key] = val

    # Guarantee required Harbor auditability keys exist
    result.setdefault("status", "partial")
    result.setdefault("sources", [])
    result.setdefault("change_records", [])
    result.setdefault("uncertainties", [])
    result.setdefault("manual_review_items", [])
    if isinstance(contract, (dict, list)):
        result["output_contract"] = contract

    return result
