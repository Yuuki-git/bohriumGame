#!/usr/bin/env python3
"""Shared utilities for LaTeX Writing and Compilation Harbor Skill (V2)."""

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
import xml.etree.ElementTree as ET
import zipfile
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

# Known platform-specific CJK font aliases mapped to semantic role (serif / sans / mono / kai)
KNOWN_PLATFORM_CJK_FONTS: Dict[str, str] = {
    "simsun": "serif",
    "nsimsun": "serif",
    "songti sc": "serif",
    "stsong": "serif",
    "stsongti-sc": "serif",
    "simsun-extb": "serif",
    "宋体": "serif",
    "中易宋体": "serif",
    "simhei": "sans",
    "heiti sc": "sans",
    "stheiti": "sans",
    "microsoft yahei": "sans",
    "microsoft yahei ui": "sans",
    "pingfang sc": "sans",
    "hiragino sans gb": "sans",
    "黑体": "sans",
    "微软雅黑": "sans",
    "fangsong": "mono",
    "fangsong_gb2312": "mono",
    "stfangsong": "mono",
    "仿宋": "mono",
    "kaiti": "kai",
    "kaiti_gb2312": "kai",
    "kaiti sc": "kai",
    "stkaiti": "kai",
    "楷体": "kai",
    "adobe song std": "serif",
    "adobe heiti std": "sans",
    "adobe kaiti std": "kai",
    "adobe fangsong std": "mono",
    "fzshusong-z01": "serif",
    "fzhei-b01": "sans",
    "noto serif cjk sc": "serif",
    "noto sans cjk sc": "sans",
    "noto sans mono cjk sc": "mono",
    "source han serif sc": "serif",
    "source han sans sc": "sans",
}

# Preferred cross-platform CJK font candidates ordered by typographic quality on Linux TeX Live containers
PREFERRED_CJK_BY_ROLE: Dict[str, List[str]] = {
    "serif": [
        "Noto Serif CJK SC",
        "Source Han Serif SC",
        "FandolSong",
        "AR PL UMing CN",
        "Songti SC",
        "SimSun",
    ],
    "sans": [
        "Noto Sans CJK SC",
        "Source Han Sans SC",
        "FandolHei",
        "WenQuanYi Micro Hei",
        "WenQuanYi Zen Hei",
        "PingFang SC",
        "Microsoft YaHei",
        "SimHei",
    ],
    "mono": [
        "Noto Sans Mono CJK SC",
        "FandolFang",
        "FandolSong",
        "FangSong",
        "Noto Sans CJK SC",
    ],
    "kai": [
        "FandolKai",
        "AR PL UKai CN",
        "Kaiti SC",
        "KaiTi",
        "Noto Serif CJK SC",
        "FandolSong",
    ],
}

CTEX_FONTSET_REQUIRED_FONTS: Dict[str, List[str]] = {
    "windows": ["SimSun", "SimHei"],
    "windowsnew": ["SimSun", "SimHei"],
    "windowsold": ["SimSun", "SimHei"],
    "mac": ["Songti SC", "Heiti SC"],
    "macnew": ["Songti SC", "Heiti SC"],
    "macold": ["STSong", "STHeiti"],
    "ubuntu": ["Noto Serif CJK SC", "Noto Sans CJK SC"],
    "adobe": ["Adobe Song Std", "Adobe Heiti Std"],
    "founder": ["FZShuSong-Z01", "FZHei-B01"],
    "fandol": ["FandolSong", "FandolHei"],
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


def extract_docx_text(path: Path) -> str:
    """Extract paragraph and table text from a .docx file using only Python stdlib."""
    try:
        with zipfile.ZipFile(path, "r") as zf:
            if "word/document.xml" not in zf.namelist():
                return ""
            xml_bytes = zf.read("word/document.xml")
        root = ET.fromstring(xml_bytes)
        ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
        chunks: List[str] = []
        for elem in root.iter():
            tag = elem.tag.split("}")[-1]
            if tag == "p":
                texts = [t.text for t in elem.findall(".//w:t", ns) if t.text]
                if texts:
                    chunks.append("".join(texts))
        return "\n".join(chunks)
    except Exception:
        return ""


def import_pymupdf_safe() -> Any:
    """Import pymupdf with automatic fallback to legacy fitz module name; return None if unavailable."""
    try:
        import pymupdf

        return pymupdf
    except Exception:
        pass
    try:
        import fitz

        return fitz
    except Exception:
        return None


def extract_pdf_text_safe(path: Path) -> str:
    """Extract plain text from an input PDF using pymupdf/fitz or pypdf when installed."""
    pymupdf_mod = import_pymupdf_safe()
    if pymupdf_mod is not None:
        try:
            doc = pymupdf_mod.open(str(path))
            try:
                return "\n".join((doc[i].get_text("text") or "") for i in range(len(doc)))
            finally:
                doc.close()
        except Exception:
            pass
    try:
        import pypdf

        reader = pypdf.PdfReader(str(path))
        return "\n".join((p.extract_text() or "") for p in reader.pages)
    except Exception:
        return ""


def find_unescaped_percent(line: str) -> int:
    """Return index of first unescaped '%' in a line, or -1 if none.

    Accounts for '\\\\' vs '\\%' and skips \\verb<delim>...<delim> and \\url{...}.
    """
    i = 0
    n = len(line)
    while i < n:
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


def mask_inline_verbatim(text: str) -> str:
    """Replace \\verb*?<d>...<d> and \\lstinline<d>...<d> with spaces of equal length (preserving newlines)."""
    out: List[str] = []
    i = 0
    n = len(text)
    while i < n:
        matched = False
        for cmd in ("\\verb", "\\lstinline"):
            if text.startswith(cmd, i):
                after = i + len(cmd)
                if after < n and not text[after].isalpha():
                    j = after
                    if cmd == "\\verb" and j < n and text[j] == "*":
                        j += 1
                    elif cmd == "\\lstinline" and j < n and text[j] == "[":
                        _, j = extract_bracket_group(text, j)
                    if j < n and not text[j].isspace():
                        delim = text[j]
                        if delim == "{" and cmd == "\\lstinline":
                            _, end_pos = extract_brace_group(text, j)
                            span = text[i:end_pos]
                            out.append(re.sub(r"[^\n]", " ", span))
                            i = end_pos
                            matched = True
                            break
                        end_delim = text.find(delim, j + 1)
                        if end_delim != -1:
                            span = text[i : end_delim + 1]
                            out.append(re.sub(r"[^\n]", " ", span))
                            i = end_delim + 1
                            matched = True
                            break
        if not matched:
            out.append(text[i])
            i += 1
    return "".join(out)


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
            # Also capture trailing optional [...] used by fontspec (\setCJKmainfont{Name}[BoldFont=...])
            post_opt: Optional[str] = None
            scan_j = idx
            while scan_j < n and uncommented_text[scan_j] in " \t":
                scan_j += 1
            if scan_j < n and uncommented_text[scan_j] == "[":
                post_opt, _ = extract_bracket_group(uncommented_text, scan_j)
            results.append(
                {
                    "macro": macro,
                    "opt": opt_arg,
                    "post_opt": post_opt,
                    "args": args,
                    "line": line_no,
                    "offset": start,
                    "end_offset": idx,
                }
            )
    return results


def normalize_num_token(tok: str) -> str:
    t = tok.strip().replace(",", "").lstrip("+")
    if "." in t and "e" not in t.lower():
        if t.startswith("."):
            t = "0" + t
        elif t.startswith("-."):
            t = "-0." + t[2:]
    return t


def canonical_float_key(tok: str) -> str:
    """Return canonical numeric string for equivalence checks (e.g. '92.40' == '92.4', '1,024' == '1024')."""
    t = normalize_num_token(tok)
    try:
        val = float(t)
        if val == 0.0:
            return "0"
        if val.is_integer() and abs(val) < 1e15:
            return str(int(val))
        return f"{val:.10g}"
    except Exception:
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
    num_re = re.compile(r"(?<![A-Za-z0-9_\\:])-?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?:[eE][+-]?\d+)?(?![A-Za-z_])")

    for m in env_re.finditer(uncommented_tex):
        env_name = m.group(1)
        body = m.group(2)
        idx = 0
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

        cell_area = re.sub(r"\\multicolumn\s*\{\s*\d+\s*\}\s*\{[^}]*\}", "", cell_area)
        cell_area = re.sub(r"\\multirow(?:\[[^\]]*\])?\s*\{\s*[\d.*]+\s*\}\s*\{[^}]*\}", "", cell_area)
        cell_area = re.sub(r"\\(?:cmidrule|cline)\s*(?:\([^)]*\))?\s*\{\s*[\d\-]+\s*\}", "", cell_area)
        cell_area = re.sub(r"\\(?:vspace|hspace|addlinespace|rule|setlength)\*?\s*(?:\[[^\]]*\])?(?:\{[^}]*\})+", "", cell_area)
        cell_area = re.sub(r"\\(?:cite|citet|citep|parencite|textcite|ref|eqref|autoref|cref|Cref|label)\*?\s*(?:\[[^\]]*\])?\{[^}]*\}", "", cell_area)
        cell_area = re.sub(r"\\(?:rowcolor|cellcolor)\s*(?:\[[^\]]*\])?\{[^}]*\}", "", cell_area)
        cell_area = re.sub(r"\[[0-9.\-]+(?:pt|mm|cm|em|ex|in)\]", "", cell_area)

        for nm in num_re.finditer(cell_area):
            val = normalize_num_token(nm.group(0))
            if "." in val or "e" in val.lower() or len(val.lstrip("-")) >= 2:
                tokens.append(val)
    return tokens


def extract_markdown_table_numbers(md_text: str) -> List[str]:
    """Extract numeric values from Markdown pipe tables."""
    tokens: List[str] = []
    num_re = re.compile(r"(?<![A-Za-z0-9_])-?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?:[eE][+-]?\d+)?(?![A-Za-z_])")
    for line in md_text.split("\n"):
        s = line.strip()
        if not (s.startswith("|") and s.endswith("|") and "|" in s[1:-1]):
            continue
        if re.fullmatch(r"[\|\s:\-]+", s):
            continue
        for nm in num_re.finditer(s):
            val = normalize_num_token(nm.group(0))
            if "." in val or "e" in val.lower() or len(val.lstrip("-")) >= 2:
                tokens.append(val)
    return tokens


def extract_all_numeric_tokens(text: str) -> Set[str]:
    num_re = re.compile(r"(?<![A-Za-z0-9_])-?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?:[eE][+-]?\d+)?(?![A-Za-z_])")
    out: Set[str] = set()
    for m in num_re.finditer(text):
        norm = normalize_num_token(m.group(0))
        out.add(norm)
        out.add(canonical_float_key(norm))
    return out


def _run_probe_cmd(cmd: List[str], timeout: float = 6.0, env: Optional[Dict[str, str]] = None) -> Tuple[int, str]:
    try:
        proc = subprocess.run(
            cmd,
            env=env,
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


def prepare_tex_runtime_env(
    work_dir: Path,
    toolchain: Optional[Dict[str, Any]] = None,
    stage_dir: Optional[Path] = None,
) -> Dict[str, str]:
    """Build a sandbox-safe environment with writable TEXMFVAR, Fontconfig cache, and TEXINPUTS/BIBINPUTS/BSTINPUTS."""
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

    # Preserve nested project directory resolution for .cls/.sty/.bst/.bib while keeping TeX Live defaults (trailing sep!)
    if stage_dir is not None and stage_dir.exists():
        sep = os.pathsep
        root_str = stage_dir.resolve().as_posix()
        for var_name in ("TEXINPUTS", "BIBINPUTS", "BSTINPUTS"):
            existing = env.get(var_name, "")
            # Leading '.' + recursive stage root '//' + existing + trailing empty entry for default texmf tree
            parts = [".", f"{root_str}//"]
            if existing:
                parts.append(existing.rstrip(sep))
            env[var_name] = sep.join(parts) + sep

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


def _parse_fc_list_families(output: str) -> Set[str]:
    fams: Set[str] = set()
    for raw_line in output.splitlines():
        if raw_line.startswith(("Fontconfig ", "Kpathsea ")):
            continue
        for part in raw_line.split(","):
            fam = part.strip()
            if fam and not fam.lower().startswith("fontconfig error"):
                fams.add(fam)
    return fams


def probe_toolchain(simulate_no_compiler: bool = False, work_dir: Optional[Path] = None) -> Dict[str, Any]:
    """Probe TeX compilers, bibliography processors, makeindex, kpsewhich, CJK fonts, and PDF tools."""
    tex_bins = [
        "pdflatex",
        "xelatex",
        "lualatex",
        "latexmk",
        "bibtex",
        "biber",
        "makeindex",
        "kpsewhich",
        "fc-list",
        "pdftoppm",
    ]
    tools: Dict[str, Dict[str, Any]] = {}

    for name in tex_bins:
        if simulate_no_compiler and name in (
            "pdflatex",
            "xelatex",
            "lualatex",
            "latexmk",
            "bibtex",
            "biber",
            "makeindex",
            "kpsewhich",
        ):
            tools[name] = {"available": False, "path": None, "version": None, "simulated_absent": True}
            continue
        found = shutil.which(name)
        if not found:
            tools[name] = {"available": False, "path": None, "version": None}
            continue
        if name in ("biber", "latexmk", "fc-list", "pdftoppm", "makeindex"):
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

    python_libs: Dict[str, Any] = {}
    pymupdf_mod = import_pymupdf_safe()
    if pymupdf_mod is not None:
        ver = getattr(pymupdf_mod, "__version__", getattr(pymupdf_mod, "VersionBind", "installed"))
        python_libs["pymupdf"] = {"available": True, "version": str(ver)}
    else:
        python_libs["pymupdf"] = {"available": False, "version": None}
    for mod_name, import_name in (("pypdf", "pypdf"), ("Pillow", "PIL")):
        try:
            mod = __import__(import_name)
            ver = getattr(mod, "__version__", "installed")
            python_libs[mod_name] = {"available": True, "version": str(ver)}
        except Exception:
            python_libs[mod_name] = {"available": False, "version": None}

    # Probe bundled TeX Live Fandol OpenType CJK fonts via kpsewhich
    kpse_path = tools["kpsewhich"]["path"] if tools["kpsewhich"]["available"] else None
    fandol_files = [
        "FandolSong-Regular.otf",
        "FandolHei-Regular.otf",
        "FandolKai-Regular.otf",
        "FandolFang-Regular.otf",
    ]
    fandol_map = batch_kpsewhich(fandol_files, kpse_path) if kpse_path else {}
    fandol_available = bool(fandol_map.get("FandolSong-Regular.otf") and fandol_map.get("FandolHei-Regular.otf"))

    # Font discovery via fc-list (with writable fontconfig env so TeX Live OpenType dirs are included!)
    families: Set[str] = set()
    zh_families: Set[str] = set()
    fc_ok = False
    if tools["fc-list"]["available"]:
        fc_env = None
        if work_dir is not None:
            try:
                fc_env = prepare_tex_runtime_env(work_dir, toolchain={"tools": tools})
            except Exception:
                fc_env = None
        rc_all, out_all = _run_probe_cmd([tools["fc-list"]["path"], ":", "family"], timeout=8.0, env=fc_env)
        if rc_all == 0 and out_all:
            families = _parse_fc_list_families(out_all)
            fc_ok = len(families) > 0
        rc_zh, out_zh = _run_probe_cmd([tools["fc-list"]["path"], ":lang=zh", "family"], timeout=8.0, env=fc_env)
        if rc_zh == 0 and out_zh:
            zh_families = _parse_fc_list_families(out_zh)

    if fandol_available:
        for f_name in ("FandolSong", "FandolHei"):
            families.add(f_name)
            zh_families.add(f_name)
        if fandol_map.get("FandolKai-Regular.otf"):
            families.add("FandolKai")
            zh_families.add("FandolKai")
        if fandol_map.get("FandolFang-Regular.otf"):
            families.add("FandolFang")
            zh_families.add("FandolFang")

    fams_lower_map: Dict[str, str] = {f.lower(): f for f in sorted(families)}
    cjk_keywords = (
        "cjk",
        "noto",
        "source han",
        "fandol",
        "simsun",
        "simhei",
        "kaiti",
        "fangsong",
        "yahei",
        "wenquanyi",
        "droid sans fallback",
        "uming",
        "ukai",
        "song",
        "hei",
        "pingfang",
    )
    serif_keywords = (
        "latin modern",
        "tex gyre",
        "times",
        "liberation serif",
        "dejavu serif",
        "palatino",
        "garamond",
        "charter",
        "stix",
        "cambria",
        "computer modern",
    )
    sorted_fams = sorted(families)
    cjk_cands = sorted(zh_families | {f for f in sorted_fams if any(k in f.lower() for k in cjk_keywords)})
    serif_cands = [f for f in sorted_fams if any(k in f.lower() for k in serif_keywords)]

    def _pick_installed(role: str) -> Optional[str]:
        for cand in PREFERRED_CJK_BY_ROLE[role]:
            if cand.lower() in fams_lower_map:
                return fams_lower_map[cand.lower()]
        for zf in sorted(zh_families):
            return zf
        return cjk_cands[0] if cjk_cands else None

    win_cjk_avail = {
        fn: (fn.lower() in fams_lower_map)
        for fn in ("SimSun", "SimHei", "KaiTi", "FangSong", "Microsoft YaHei")
    }
    known_cjk_avail = {fn_low: (fn_low in fams_lower_map) for fn_low in KNOWN_PLATFORM_CJK_FONTS}
    ctex_fontset_avail = {
        fs: all((rf.lower() in fams_lower_map) for rf in reqs)
        for fs, reqs in CTEX_FONTSET_REQUIRED_FONTS.items()
    }
    ubuntu_cjk_avail = ctex_fontset_avail.get("ubuntu", False)
    if fandol_available:
        rec_fontset = "fandol"
    elif ubuntu_cjk_avail:
        rec_fontset = "ubuntu"
    elif win_cjk_avail.get("SimSun") and win_cjk_avail.get("SimHei"):
        rec_fontset = "windows"
    else:
        rec_fontset = "none"

    discovered_fonts: Dict[str, Any] = {
        "available": fc_ok or fandol_available,
        "total_families": len(sorted_fams),
        "fandol_available": fandol_available,
        "zh_families": sorted(zh_families)[:35],
        "cjk_candidates": cjk_cands[:35],
        "serif_candidates": serif_cands[:25],
        "known_cjk_available": known_cjk_avail,
        "ctex_fontset_available": ctex_fontset_avail,
        "cjk_font_plan": {
            "fandol_available": fandol_available,
            "recommended_ctex_fontset": rec_fontset,
            "recommended_cjk_serif": _pick_installed("serif"),
            "recommended_cjk_sans": _pick_installed("sans"),
            "recommended_cjk_mono": _pick_installed("mono"),
            "recommended_cjk_kai": _pick_installed("kai"),
            "windows_cjk_available": win_cjk_avail,
        },
    }

    any_compiler = any(tools[k]["available"] for k in ("pdflatex", "xelatex", "lualatex"))
    return {
        "probed_at": utc_now_iso(),
        "platform": sys.platform,
        "compiler_available": any_compiler,
        "simulate_no_compiler": simulate_no_compiler,
        "python_version": sys.version.split()[0],
        "tools": tools,
        "python_libs": python_libs,
        "fonts": discovered_fonts,
    }


def is_font_installed(
    font_name: str,
    toolchain: Dict[str, Any],
    project_dir: Optional[Path] = None,
    work_dir: Optional[Path] = None,
) -> Optional[bool]:
    """Check whether a requested font family or font filename is available on the host.

    Returns True (verified installed), False (verified missing), or None (font probing unavailable).
    """
    clean = font_name.strip().strip('"').strip("'")
    if not clean:
        return True
    if project_dir is not None:
        for ext in ("", ".otf", ".ttf", ".ttc"):
            if (project_dir / f"{clean}{ext}").exists():
                return True
            if list(project_dir.rglob(f"{Path(clean).name}{ext}")):
                return True
    kpse = toolchain.get("tools", {}).get("kpsewhich", {}).get("path")
    if kpse and clean.lower().endswith((".otf", ".ttf", ".ttc", ".pfb")):
        res = batch_kpsewhich([clean], kpse)
        return bool(res.get(clean))

    fonts_info = toolchain.get("fonts", {})
    if not fonts_info.get("available"):
        return None

    low = clean.lower()
    if low.startswith("fandol") and fonts_info.get("fandol_available"):
        return True

    # O(1) exact lookup against full untruncated fc-list probe for known platform CJK fonts
    known_cjk_avail = fonts_info.get("known_cjk_available", {})
    if low in known_cjk_avail:
        return bool(known_cjk_avail[low])

    known_pool = set()
    for key in ("zh_families", "cjk_candidates", "serif_candidates"):
        for f in fonts_info.get(key, []):
            known_pool.add(f.lower())
    win_map = fonts_info.get("cjk_font_plan", {}).get("windows_cjk_available", {})
    for w_name, w_ok in win_map.items():
        if w_name.lower() == low:
            return bool(w_ok)
    if low in known_pool:
        return True

    if low in KNOWN_PLATFORM_CJK_FONTS:
        return False

    fc_bin = toolchain.get("tools", {}).get("fc-list", {}).get("path")
    if fc_bin:
        fc_env = None
        if work_dir is not None:
            try:
                fc_env = prepare_tex_runtime_env(work_dir, toolchain=toolchain)
            except Exception:
                fc_env = None
        rc, out = _run_probe_cmd([fc_bin, f":family={clean}", "family"], timeout=4.0, env=fc_env)
        if rc == 0:
            return bool(_parse_fc_list_families(out))
    return None


def recommend_cjk_substitute(font_name: str, toolchain: Dict[str, Any]) -> Optional[str]:
    """Return a verified installed CJK substitute matching the semantic role of font_name."""
    plan = toolchain.get("fonts", {}).get("cjk_font_plan", {})
    low = font_name.strip().lower()
    role = KNOWN_PLATFORM_CJK_FONTS.get(low)
    if not role:
        if any(k in low for k in ("hei", "sans", "yahei", "pingfang", "gothic")):
            role = "sans"
        elif any(k in low for k in ("kai", "kaiti")):
            role = "kai"
        elif any(k in low for k in ("fang", "mono")):
            role = "mono"
        else:
            role = "serif"
    return plan.get(f"recommended_cjk_{role}") or plan.get("recommended_cjk_serif")


def get_or_probe_toolchain(work_dir: Optional[Path], simulate_no_compiler: bool = False) -> Dict[str, Any]:
    """Return cached toolchain from work_dir/manifest.json when matching simulate_no_compiler, else probe."""
    if work_dir is not None:
        manifest_path = work_dir / "manifest.json"
        if manifest_path.exists():
            try:
                tc = read_json(manifest_path).get("toolchain")
                if (
                    isinstance(tc, dict)
                    and bool(tc.get("simulate_no_compiler", False)) == bool(simulate_no_compiler)
                    and "cjk_font_plan" in tc.get("fonts", {})
                ):
                    return tc
            except Exception:
                pass
    return probe_toolchain(simulate_no_compiler=simulate_no_compiler, work_dir=work_dir)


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


def resolve_diff_baseline_dir(work_dir: Path, manifest: Optional[Dict[str, Any]] = None) -> Path:
    """Return the original_snapshot baseline directory aligned with work_dir/project (accounting for unwrapped_subdir)."""
    snapshot_dir = work_dir / "original_snapshot"
    if manifest is None:
        m_path = work_dir / "manifest.json"
        if m_path.exists():
            try:
                manifest = read_json(m_path)
            except Exception:
                manifest = {}
        else:
            manifest = {}
    unwrapped = (manifest.get("paths") or {}).get("unwrapped_subdir") if isinstance(manifest, dict) else None
    if isinstance(unwrapped, str) and unwrapped.strip():
        cand = snapshot_dir / unwrapped.strip()
        if cand.exists() and cand.is_dir():
            return cand
    return snapshot_dir


_PLACEHOLDER_SENTINELS: Set[str] = {
    "tbd",
    "todo",
    "fixme",
    "xxx",
    "n/a",
    "none",
    "null",
    "string",
    "str",
    "text",
    "boolean",
    "bool",
    "integer",
    "int",
    "number",
    "float",
    "array",
    "list",
    "object",
    "dict",
    "any",
    "placeholder",
    "unset",
    "pending",
    "unknown",
    "...",
    "…",
    "待定",
    "待补充",
    "待填写",
    "字符串",
    "布尔值",
    "数字",
    "整数",
    "列表",
    "数组",
    "对象",
    "字典",
    "文件路径",
}

_FILE_PATH_LIKE_RE = re.compile(
    r"^[A-Za-z0-9_./\\\-]+\.(?:pdf|tex|bib|md|json|sh|cls|sty|png|jpg|jpeg|eps|svg|csv|txt|log|bst)$",
    re.IGNORECASE,
)
_NUMERIC_LIKE_RE = re.compile(r"^[+-]?\d+(?:[.,]\d+)?%?$")
_PIPE_ENUM_RE = re.compile(r"^[A-Za-z0-9_.\-\s]{1,32}(?:\s*\|\s*[A-Za-z0-9_.\-\s]{1,32}){1,6}$")
_EN_TEMPLATE_DESC_RE = re.compile(
    r"^(?:"
    r"(?:a|an|the|relative|absolute|final|overall|brief|short|concise|optional|json|boolean|string|number|integer|list|array|object|dict|map|path|file\s+path|url|summary|description|status|count|name|names|details|notes|report|records|items|results)\s+"
    r")+(?:of|to|for|on|about|in|from|with|indicating|describing|containing|showing|listing|representing|whether)\b"
    r"|^(?:path\s+to|list\s+of|array\s+of|object\s+(?:of|with|containing)|string\s+(?:of|describing|indicating)|boolean\s+(?:indicating|whether)|summary\s+of|description\s+of|details\s+of|status\s+of|number\s+of|count\s+of|fill\s+in|enter\s+|provide\s+|specify\s+)",
    re.IGNORECASE,
)
_ZH_TEMPLATE_PREFIX_RE = re.compile(r"^(?:请填写|填写|填入|此处填写|待补充|待填写)")
_ZH_TEMPLATE_SUFFIX_RE = re.compile(r"(?:路径|文件路径|列表|数组|字段|说明|摘要|概述|状态|布尔值|字符串|对象|集合|清单|记录)$")
_CJK_ANY_RE = re.compile(r"[\u4e00-\u9fff]")

ALLOWED_EMPTY_LIST_CONTRACT_KEYS: Set[str] = {
    "uncertainties",
    "uncertainty",
    "change_records",
    "warnings",
    "remaining_warnings",
    "manual_review_items",
    "mirrored_outputs",
    "errors_fixed",
    "fixes_applied",
    "repairs",
    "fixed_issues",
    "missing_information",
    "unresolved_placeholders",
    "failed_axes",
    "active_inputs",
}


def _normalize_contract_key(key: str) -> str:
    return re.sub(r"[\s\-]+", "_", key.strip().lower())


def _is_strict_placeholder_value(val: Any) -> bool:
    """Detect unambiguous unfilled/sentinel placeholders without false-firing on real English/Chinese prose."""
    if val is None:
        return True
    if isinstance(val, bool):
        return False
    if isinstance(val, (int, float)):
        return False
    if isinstance(val, list):
        if len(val) == 0:
            return True
        return all(_is_strict_placeholder_value(item) for item in val)
    if isinstance(val, dict):
        if len(val) == 0:
            return True
        return all(_is_strict_placeholder_value(v) for v in val.values())
    if isinstance(val, str):
        s = val.strip()
        if not s:
            return True
        s_low = s.lower()
        if s_low in _PLACEHOLDER_SENTINELS:
            return True
        if re.match(r"^(?:todo|tbd|fixme)\b", s_low):
            return True
        if re.fullmatch(r"<[^>]{1,80}>", s) or re.fullmatch(r"\{\{[^}]{1,80}\}\}", s):
            return True
        if _PIPE_ENUM_RE.fullmatch(s):
            return True
        if _CJK_ANY_RE.search(s) and len(s) <= 40 and _ZH_TEMPLATE_PREFIX_RE.match(s):
            return True
        return False
    return False


def _is_placeholder_value(val: Any) -> bool:
    """Detect unfilled or contract-template placeholder defaults while preserving real literal tokens, paths, and numbers."""
    if isinstance(val, list):
        if len(val) == 0:
            return True
        return all(_is_placeholder_value(item) for item in val)
    if isinstance(val, dict):
        if len(val) == 0:
            return True
        return all(_is_placeholder_value(v) for v in val.values())
    if _is_strict_placeholder_value(val):
        return True
    if isinstance(val, str):
        s = val.strip()
        s_low = s.lower()
        # Explicitly protect real file paths and numeric strings
        if _FILE_PATH_LIKE_RE.fullmatch(s) or _NUMERIC_LIKE_RE.fullmatch(s):
            return False
        # Protect literal non-CJK single tokens (e.g., "preserve-me-exact", "keep-exact-v2")
        if not _CJK_ANY_RE.search(s) and " " not in s and "\t" not in s and "\n" not in s:
            return False
        if len(s) <= 120 and _EN_TEMPLATE_DESC_RE.match(s_low):
            return True
        if _CJK_ANY_RE.search(s) and len(s) <= 24 and not re.search(r"[。！？；:：0-9]", s) and _ZH_TEMPLATE_SUFFIX_RE.search(s):
            return True
        return False
    return False


def _is_leaked_contract_value(val: Any, default_val: Any) -> bool:
    """Return True if val is an unchanged template placeholder or still a strict sentinel placeholder."""
    if default_val is not None and val == default_val and _is_placeholder_value(default_val):
        return True
    return _is_strict_placeholder_value(val)


def _extract_contract_entries(contract: Any) -> List[Tuple[str, Any]]:
    """Extract normalized (key, default_value) declarations from dict, list, or JSON Schema output_contract."""
    entries: List[Tuple[str, Any]] = []
    if isinstance(contract, dict):
        if "properties" in contract and isinstance(contract["properties"], dict):
            for key, prop_spec in contract["properties"].items():
                if isinstance(prop_spec, dict) and "default" in prop_spec:
                    default_v = prop_spec["default"]
                else:
                    p_type = prop_spec.get("type") if isinstance(prop_spec, dict) else None
                    if isinstance(p_type, list):
                        p_type = next((t for t in p_type if t != "null"), None)
                    default_v = [] if p_type == "array" else ({} if p_type == "object" else (False if p_type == "boolean" else None))
                entries.append((key, default_v))
            if isinstance(contract.get("required"), list):
                existing_k = {k for k, _ in entries}
                for req_key in contract["required"]:
                    if isinstance(req_key, str) and req_key not in existing_k:
                        entries.append((req_key, None))
        elif "required_fields" in contract and isinstance(contract["required_fields"], list):
            for key in contract["required_fields"]:
                if isinstance(key, str):
                    entries.append((key, None))
            existing_k = {k for k, _ in entries}
            for k, v in contract.items():
                if k != "required_fields" and k not in existing_k:
                    entries.append((k, v))
        else:
            for key, default_val in contract.items():
                entries.append((key, default_val))
    elif isinstance(contract, list):
        for key in contract:
            if isinstance(key, str):
                entries.append((key, None))
    return entries


def find_contract_placeholder_leaks(payload: Dict[str, Any], output_contract: Any = None) -> List[str]:
    """Return contract-declared keys that still contain missing or unresolved placeholder values."""
    contract = output_contract if output_contract is not None else payload.get("output_contract")
    entries = _extract_contract_entries(contract)
    if not entries:
        return []

    leaks: List[str] = []
    seen: Set[str] = set()

    def _add(k: str) -> None:
        if k not in seen:
            seen.add(k)
            leaks.append(k)

    for key, default_val in entries:
        if key not in payload:
            _add(key)
            continue
        val = payload[key]
        k_norm = _normalize_contract_key(key)
        if isinstance(val, list):
            if len(val) == 0:
                if k_norm not in ALLOWED_EMPTY_LIST_CONTRACT_KEYS:
                    _add(key)
            elif (isinstance(default_val, list) and val == default_val and _is_placeholder_value(default_val)) or any(
                _is_strict_placeholder_value(item) for item in val
            ):
                _add(key)
            continue
        if isinstance(val, dict):
            if len(val) == 0:
                _add(key)
            elif isinstance(default_val, dict) and default_val:
                for sub_k, sub_def in default_val.items():
                    sub_norm = _normalize_contract_key(sub_k)
                    if sub_k not in val:
                        _add(f"{key}.{sub_k}")
                    else:
                        sv = val[sub_k]
                        if isinstance(sv, list):
                            if len(sv) == 0:
                                if sub_norm not in ALLOWED_EMPTY_LIST_CONTRACT_KEYS:
                                    _add(f"{key}.{sub_k}")
                            elif (
                                isinstance(sub_def, list) and sv == sub_def and _is_placeholder_value(sub_def)
                            ) or any(_is_strict_placeholder_value(item) for item in sv):
                                _add(f"{key}.{sub_k}")
                        elif _is_leaked_contract_value(sv, sub_def):
                            _add(f"{key}.{sub_k}")
            elif all(_is_strict_placeholder_value(v) for v in val.values()):
                _add(key)
            continue
        if _is_leaked_contract_value(val, default_val):
            _add(key)
    return leaks


_EXACT_BOOL_AUDIT_KEYS: Set[str] = {
    "audit_clean",
    "audit_passed",
    "verification_passed",
    "verified",
    "compiled_ok",
    "build_passed",
    "compile_success",
    "compilation_passed",
    "passed",
}
_EXACT_BOOL_CONVERGED_KEYS: Set[str] = {
    "converged",
    "build_converged",
    "multi_pass_converged",
}
_EXACT_COUNT_KEYS: Set[str] = {
    "page_count",
    "pdf_pages",
    "pdf_page_count",
    "num_pages",
}
_EXACT_SEMANTIC_KEY_MAP: Dict[str, str] = {
    "compiled_pdf": "compiled_pdf",
    "compiled_pdf_file": "compiled_pdf",
    "pdf_path": "compiled_pdf",
    "pdf_file": "compiled_pdf",
    "pdf_deliverable": "compiled_pdf",
    "output_pdf": "compiled_pdf",
    "rendered_pdf": "compiled_pdf",
    "main_tex": "main_tex",
    "tex_path": "main_tex",
    "manuscript_entry": "main_tex",
    "target_manuscript": "main_tex",
    "target_manuscript_tex": "main_tex",
    "latex_entry": "main_tex",
    "main_source": "main_tex",
    "output_tex": "main_tex",
    "tex_file": "main_tex",
    "clean_source_dir": "clean_source_dir",
    "source_dir": "clean_source_dir",
    "source_tree": "clean_source_dir",
    "latex_src_dir": "clean_source_dir",
    "source_files": "source_files",
    "latex_files": "source_files",
    "tex_files": "source_files",
    "editable_sources": "source_files",
    "previews": "page_previews",
    "page_previews": "page_previews",
    "preview_images": "page_previews",
    "page_images": "page_previews",
    "png_pages": "page_previews",
    "status": "status",
    "case_status": "case_status",
    "parse_status": "parse_status",
    "compilation_status": "compilation_status",
    "build_status": "compilation_status",
    "compile_status": "compilation_status",
    "verification": "verification",
    "verification_report": "verification",
    "verification_status": "verification_status",
    "document_structure": "document_structure",
    "uncertainty": "uncertainty",
    "uncertainties": "uncertainty",
    "missing_information": "missing_information",
    "build_script": "build_script",
    "reproducible_build_script": "build_script",
    "compile_script": "build_script",
    "makefile": "makefile",
    "build_manifest": "build_manifest",
    "reproducibility": "reproducibility",
    "reproducibility_guide": "reproducibility_guide",
    "reproducibility_doc": "reproducibility_guide",
    "change_records": "change_records",
    "audit_report": "audit_report",
    "errors_fixed": "errors_fixed",
    "fixes_applied": "errors_fixed",
    "repairs": "errors_fixed",
    "fixed_issues": "errors_fixed",
    "diagnostics": "diagnostics_summary",
    "diagnostics_summary": "diagnostics_summary",
    "warnings": "warnings",
    "remaining_warnings": "warnings",
    "layout_qa": "layout_qa",
    "pdf_qa": "layout_qa",
    "visual_qa": "layout_qa",
    "engine": "engine",
    "tex_engine": "engine",
    "compiler": "engine",
    "bib_tool": "bib_tool",
    "bibliography_tool": "bib_tool",
    "bib_processor": "bib_tool",
    "summary": "summary",
    "sources": "sources",
    "manual_review_items": "manual_review_items",
    "deliverables": "deliverables",
}


def _infer_semantic_contract_value(key: str, default_val: Any, semantic_pool: Dict[str, Any]) -> Any:
    """Resolve ONLY placeholder/unfilled contract fields via an exact normalized-key whitelist."""
    k = _normalize_contract_key(key)

    # 1. Exact boolean audit / convergence flags (overwrite template default False/None/placeholder)
    if k in _EXACT_BOOL_AUDIT_KEYS:
        if default_val is False or _is_placeholder_value(default_val):
            return bool(semantic_pool.get("overall_passed", False))
        return default_val
    if k in _EXACT_BOOL_CONVERGED_KEYS:
        if default_val is False or _is_placeholder_value(default_val):
            return bool(semantic_pool.get("converged", False))
        return default_val

    # 2. Exact integer count keys (overwrite template default 0/None/placeholder)
    if k in _EXACT_COUNT_KEYS:
        if default_val == 0 or _is_placeholder_value(default_val):
            return int(semantic_pool.get("pdf_page_count", 0))
        return default_val

    # 3. Preserve non-placeholder literal defaults verbatim (e.g. "preserve-me-exact", "keep-exact-v2", explicit paths)
    if not _is_placeholder_value(default_val):
        return default_val

    # 4. Exact changelog alias supporting both list and string types
    if k in {"change_log", "changelog"}:
        if isinstance(default_val, list):
            return semantic_pool.get("change_records", [])
        return semantic_pool.get("change_log", "latex_change_log.md")

    # 5. Exact normalized-key whitelist lookup (no broad substring guessing)
    pool_key = _EXACT_SEMANTIC_KEY_MAP.get(k)
    if pool_key is not None and pool_key in semantic_pool and semantic_pool[pool_key] is not None:
        return semantic_pool[pool_key]

    return default_val


def preserve_output_contract(
    case_data: Optional[Dict[str, Any]],
    payload: Dict[str, Any],
    semantic_pool: Optional[Dict[str, Any]] = None,
    contract_overrides: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Ensure result.json preserves case_id and fills every field declared in case.json output_contract."""
    result: Dict[str, Any] = {}
    case_obj = case_data if isinstance(case_data, dict) else {}
    pool = semantic_pool or {}
    overrides = contract_overrides if isinstance(contract_overrides, dict) else {}

    case_id = (
        payload.get("case_id")
        or case_obj.get("case_id")
        or case_obj.get("id")
        or "unknown_case"
    )
    result["case_id"] = case_id

    contract = case_obj.get("output_contract")
    contract_keys = _extract_contract_entries(contract)

    for key, default_val in contract_keys:
        if key == "case_id":
            continue
        if key in overrides:
            result[key] = overrides[key]
        elif key in payload and payload[key] is not None:
            result[key] = payload[key]
        else:
            result[key] = _infer_semantic_contract_value(key, default_val, pool)

    # Always merge computed payload fields
    for key, val in payload.items():
        if key == "case_id":
            continue
        result[key] = val

    # Apply explicit agent-provided contract overrides on top (preserving case_id)
    for key, val in overrides.items():
        if key == "case_id":
            continue
        result[key] = val

    result.setdefault("status", "partial")
    result.setdefault("case_status", result["status"])
    result.setdefault("sources", [])
    result.setdefault("change_records", [])
    result.setdefault("uncertainties", [])
    result.setdefault("uncertainty", list(result["uncertainties"]))
    result.setdefault("manual_review_items", [])
    if isinstance(contract, (dict, list)):
        result["output_contract"] = contract

    return result
