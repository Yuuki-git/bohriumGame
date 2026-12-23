#!/usr/bin/env python3
"""Deterministic MathML formula extractor and publisher-XML cross-linker.

Run with:
  PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/extract_mathml_formulas.py \
      --input-dir /input --work-dir /app/work [--bootstrap-output /app/output/result.json]

Pure Python standard library only. Never writes bytecode.
"""

import sys

sys.dont_write_bytecode = True

import argparse
import hashlib
import html.entities
import json
import os
import re
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


XML_BUILTIN_ENTITIES = {"amp", "lt", "gt", "quot", "apos"}

MATHML_NS = "http://www.w3.org/1998/Math/MathML"
XML_ID_ATTR = "{http://www.w3.org/XML/1998/namespace}id"

# Unicode -> LaTeX mapping for Greek letters, mathematical symbols, and operators
UNICODE_TO_LATEX: Dict[str, str] = {
    # Lowercase Greek
    "\u03b1": r"\alpha",
    "\u03b2": r"\beta",
    "\u03b3": r"\gamma",
    "\u03b4": r"\delta",
    "\u03b5": r"\epsilon",
    "\u03f5": r"\varepsilon",
    "\u03b6": r"\zeta",
    "\u03b7": r"\eta",
    "\u03b8": r"\theta",
    "\u03d1": r"\vartheta",
    "\u03b9": r"\iota",
    "\u03ba": r"\kappa",
    "\u03f0": r"\varkappa",
    "\u03bb": r"\lambda",
    "\u03bc": r"\mu",
    "\u00b5": r"\mu",
    "\u03bd": r"\nu",
    "\u03be": r"\xi",
    "\u03c0": r"\pi",
    "\u03d6": r"\varpi",
    "\u03c1": r"\rho",
    "\u03f1": r"\varrho",
    "\u03c3": r"\sigma",
    "\u03c2": r"\varsigma",
    "\u03c4": r"\tau",
    "\u03c5": r"\upsilon",
    "\u03c6": r"\phi",
    "\u03d5": r"\varphi",
    "\u03c7": r"\chi",
    "\u03c8": r"\psi",
    "\u03c9": r"\omega",
    # Uppercase Greek
    "\u0393": r"\Gamma",
    "\u0394": r"\Delta",
    "\u0398": r"\Theta",
    "\u039b": r"\Lambda",
    "\u039e": r"\Xi",
    "\u03a0": r"\Pi",
    "\u03a3": r"\Sigma",
    "\u03a5": r"\Upsilon",
    "\u03a6": r"\Phi",
    "\u03a8": r"\Psi",
    "\u03a9": r"\Omega",
    # Common Math Italic Greek (Mathematical Alphanumeric Symbols block)
    "\U0001d6fc": r"\alpha",
    "\U0001d6fd": r"\beta",
    "\U0001d6fe": r"\gamma",
    "\U0001d6ff": r"\delta",
    "\U0001d700": r"\epsilon",
    "\U0001d701": r"\zeta",
    "\U0001d702": r"\eta",
    "\U0001d703": r"\theta",
    "\U0001d704": r"\iota",
    "\U0001d705": r"\kappa",
    "\U0001d706": r"\lambda",
    "\U0001d707": r"\mu",
    "\U0001d708": r"\nu",
    "\U0001d709": r"\xi",
    "\U0001d70b": r"\pi",
    "\U0001d70c": r"\rho",
    "\U0001d70e": r"\sigma",
    "\U0001d70f": r"\tau",
    "\U0001d710": r"\upsilon",
    "\U0001d711": r"\phi",
    "\U0001d712": r"\chi",
    "\U0001d713": r"\psi",
    "\U0001d714": r"\omega",
    "\U0001d716": r"\varepsilon",
    "\U0001d717": r"\vartheta",
    "\U0001d719": r"\varphi",
    "\U0001d71a": r"\varrho",
    # Special math symbols & letterlikes
    "\u210f": r"\hbar",
    "\u2113": r"\ell",
    "\u211d": r"\mathbb{R}",
    "\u2115": r"\mathbb{N}",
    "\u2124": r"\mathbb{Z}",
    "\u211a": r"\mathbb{Q}",
    "\u2102": r"\mathbb{C}",
    "\U0001d53c": r"\mathbb{E}",
    "\u2119": r"\mathbb{P}",
    "\u221e": r"\infty",
    "\u2202": r"\partial",
    "\u2207": r"\nabla",
    "\u2205": r"\emptyset",
    "\u00b0": r"^{\circ}",
    "\u2218": r"\circ",
    "\u2032": "'",
    "\u2033": "''",
    "\u2034": "'''",
    "\u212b": r"\mathrm{\AA}",
    "\u00c5": r"\mathrm{\AA}",
    # Operators & relations
    "\u2212": "-",
    "\u2013": "-",
    "\u2014": "-",
    "\u00d7": r"\times",
    "\u00b7": r"\cdot",
    "\u22c5": r"\cdot",
    "\u2219": r"\cdot",
    "\u00f7": r"\div",
    "\u00b1": r"\pm",
    "\u2213": r"\mp",
    "\u2264": r"\le",
    "\u2a7d": r"\le",
    "\u2265": r"\ge",
    "\u2a7e": r"\ge",
    "\u2260": r"\neq",
    "\u2248": r"\approx",
    "\u2243": r"\simeq",
    "\u2261": r"\equiv",
    "\u2245": r"\cong",
    "\u223c": r"\sim",
    "\u221d": r"\propto",
    "\u226a": r"\ll",
    "\u226b": r"\gg",
    "\u2208": r"\in",
    "\u2209": r"\notin",
    "\u220b": r"\ni",
    "\u2282": r"\subset",
    "\u2283": r"\supset",
    "\u2286": r"\subseteq",
    "\u2287": r"\supseteq",
    "\u222a": r"\cup",
    "\u2229": r"\cap",
    "\u22c3": r"\bigcup",
    "\u22c2": r"\bigcap",
    "\u2227": r"\land",
    "\u2228": r"\lor",
    "\u00ac": r"\neg",
    "\u2200": r"\forall",
    "\u2203": r"\exists",
    "\u2192": r"\to",
    "\u2190": r"\leftarrow",
    "\u2194": r"\leftrightarrow",
    "\u21d2": r"\Rightarrow",
    "\u21d0": r"\Leftarrow",
    "\u21d4": r"\Leftrightarrow",
    "\u21a6": r"\mapsto",
    "\u2191": r"\uparrow",
    "\u2193": r"\downarrow",
    "\u2211": r"\sum",
    "\u220f": r"\prod",
    "\u2210": r"\coprod",
    "\u222b": r"\int",
    "\u222c": r"\iint",
    "\u222d": r"\iiint",
    "\u222e": r"\oint",
    "\u221a": r"\sqrt",
    "\u2295": r"\oplus",
    "\u2297": r"\otimes",
    "\u2299": r"\odot",
    "\u22a5": r"\perp",
    "\u2225": r"\parallel",
    "\u2220": r"\angle",
    "\u2217": r"\ast",
    "\u2020": r"\dagger",
    "\u2021": r"\ddagger",
    "\u2026": r"\ldots",
    "\u22ef": r"\cdots",
    "\u22ee": r"\vdots",
    "\u22f1": r"\ddots",
    "\u27e8": r"\langle",
    "\u27e9": r"\rangle",
    "\u2329": r"\langle",
    "\u232a": r"\rangle",
    "\u2308": r"\lceil",
    "\u2309": r"\rceil",
    "\u230a": r"\lfloor",
    "\u230b": r"\rfloor",
    "\u2016": r"\|",
    "\u2223": "|",
    # Invisible MathML operators
    "\u2061": "",  # FunctionApplication
    "\u2062": "",  # InvisibleTimes
    "\u2063": "",  # InvisibleSeparator
    "\u2064": "",  # InvisiblePlus
    "\u200b": "",  # ZWSP
}

KNOWN_FUNCTIONS = {
    "sin", "cos", "tan", "cot", "sec", "csc",
    "arcsin", "arccos", "arctan", "sinh", "cosh", "tanh", "coth",
    "exp", "log", "ln", "lg", "lim", "limsup", "liminf",
    "max", "min", "sup", "inf", "arg", "det", "dim", "gcd",
    "ker", "deg", "Pr", "Re", "Im", "mod",
}

OPERATORNAME_FUNCTIONS = {
    "argmax", "argmin", "diag", "tr", "Tr", "var", "Var", "cov", "Cov",
    "std", "sign", "sgn", "erf", "erfc", "rank", "span", "supp", "logit",
    "softmax", "sigmoid", "RMSE", "MAE", "MSE", "AUC", "AUROC", "IQR", "SD", "SE",
}

LIMIT_OPERATORS = {
    r"\sum", r"\prod", r"\coprod", r"\int", r"\iint", r"\iiint", r"\oint",
    r"\bigcup", r"\bigcap", r"\bigoplus", r"\bigotimes",
    r"\lim", r"\limsup", r"\liminf", r"\max", r"\min", r"\sup", r"\inf",
    r"\operatorname{argmax}", r"\operatorname{argmin}",
}

OVER_ACCENT_MAP = {
    "\u00af": "bar",   # macron
    "\u203e": "bar",   # overline
    "\u02c9": "bar",   # modifier macron
    "\u0304": "bar",   # combining macron
    "\u0305": "bar",   # combining overline
    "_": "bar",
    "-": "bar",
    "\u2212": "bar",
    "\u2013": "bar",
    "\u2014": "bar",
    "^": "hat",
    "\u02c6": "hat",
    "\u0302": "hat",
    "~": "tilde",
    "\u02dc": "tilde",
    "\u0303": "tilde",
    "\u223c": "tilde",
    "\u2192": "vec",
    "\u20d7": "vec",
    r"\to": "vec",
    ".": "dot",
    "\u02d9": "dot",
    "\u0307": "dot",
    "\u00b7": "dot",
    "\u22c5": "dot",
    "\u00a8": "ddot",
    "\u0308": "ddot",
    "..": "ddot",
    "\u02d8": "breve",
    "\u0306": "breve",
    "\u23de": "overbrace",
}

FORMULA_WRAPPER_TAGS = {
    "disp-formula", "inline-formula", "formula", "equation",
    "display", "inlineequation", "disp-formula-group", "math-formula",
    "formula-item", "eq", "eqn",
}

SECTION_TAGS = {"sec", "section", "div", "body", "app", "abstract", "back"}
PARAGRAPH_TAGS = {"p", "para", "simple-para", "caption", "note", "list-item", "td", "th"}
TITLE_TAGS = {"title", "section-title", "heading", "head", "label"}
ID_ATTR_KEYS = (
    "id", XML_ID_ATTR, "source-id", "source_id", "formula-id", "formula_id",
    "ref-id", "orig-id", "orig_id", "mml-id", "node-id", "node_id", "name",
)


def local_name(tag: Any) -> str:
    if not isinstance(tag, str):
        return ""
    if "}" in tag:
        return tag.rsplit("}", 1)[1]
    if ":" in tag:
        return tag.rsplit(":", 1)[1]
    return tag


def norm_ws(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def elem_text_clean(elem: Optional[ET.Element]) -> str:
    if elem is None:
        return ""
    return norm_ws("".join(elem.itertext()))


def replace_named_xml_entities(raw_xml: str) -> Tuple[str, int]:
    """Convert non-builtin HTML/MathML named entities to numeric XML character refs."""
    count = 0

    def _sub(match: re.Match) -> str:
        nonlocal count
        name = match.group(1)
        if name in XML_BUILTIN_ENTITIES:
            return match.group(0)
        val = html.entities.html5.get(name + ";")
        if val is None:
            cp = html.entities.name2codepoint.get(name)
            if cp is not None:
                val = chr(cp)
        if val is None:
            return match.group(0)
        count += 1
        return "".join(f"&#x{ord(ch):X};" for ch in val)

    fixed = re.sub(r"&([A-Za-z][A-Za-z0-9]+);", _sub, raw_xml)
    return fixed, count


def parse_xml_safe(path: Path) -> Tuple[Optional[ET.Element], Dict[str, Any]]:
    diag: Dict[str, Any] = {
        "path": str(path),
        "parsed": False,
        "entity_normalized": False,
        "entities_replaced": 0,
        "error": None,
    }
    try:
        raw = path.read_text(encoding="utf-8", errors="replace")
    except Exception as exc:
        diag["error"] = f"read_error: {exc}"
        return None, diag

    try:
        root = ET.fromstring(raw)
        diag["parsed"] = True
        return root, diag
    except ET.ParseError as exc1:
        fixed, n_rep = replace_named_xml_entities(raw)
        if n_rep > 0:
            try:
                root = ET.fromstring(fixed)
                diag["parsed"] = True
                diag["entity_normalized"] = True
                diag["entities_replaced"] = n_rep
                return root, diag
            except ET.ParseError as exc2:
                diag["error"] = f"xml_parse_error_after_entity_fix: {exc2}"
                return None, diag
        diag["error"] = f"xml_parse_error: {exc1}"
        return None, diag


def map_unicode_chars(text: str, is_operator: bool = False) -> str:
    if not text:
        return ""
    out: List[str] = []
    for ch in text:
        if ch in UNICODE_TO_LATEX:
            rep = UNICODE_TO_LATEX[ch]
            if rep:
                out.append(rep)
        elif ch in ("\u00a0", "\u2009", "\u200a", "\u202f", "\u205f"):
            out.append(" ")
        elif is_operator and ch == "{":
            out.append(r"\{")
        elif is_operator and ch == "}":
            out.append(r"\}")
        elif is_operator and ch == "%":
            out.append(r"\%")
        else:
            out.append(ch)
    return join_latex_tokens(out) if len(out) > 1 else (out[0] if out else "")


def join_latex_tokens(tokens: List[str]) -> str:
    """Join LaTeX fragments safely without fusing control sequences with letters."""
    res = ""
    for raw in tokens:
        tok = raw.strip()
        if not tok:
            continue
        if not res:
            res = tok
            continue
        # Prevent \alpha + x -> \alphax or \le + 0 -> \le0
        ends_cmd = bool(re.search(r"\\[A-Za-z]+$", res))
        starts_alnum = bool(re.match(r"^[A-Za-z0-9]", tok))
        need_space = False
        if ends_cmd and starts_alnum:
            need_space = True
        elif res[-1] in "=<>+-,;":
            need_space = True
        elif tok[0] in "=<>+-" and res[-1] not in "([{,":
            need_space = True
        elif res.endswith(r"\times") or res.endswith(r"\cdot") or res.endswith(r"\pm") or res.endswith(r"\in"):
            need_space = True
        elif tok.startswith((r"\times", r"\cdot", r"\pm", r"\le", r"\ge", r"\neq", r"\approx", r"\equiv", r"\sim", r"\to", r"\in", r"\subset", r"\cup", r"\cap")):
            need_space = True
        elif res[-1].isalnum() and tok[0].isalpha() and tok.startswith("\\"):
            need_space = False
        res = f"{res} {tok}" if need_space else f"{res}{tok}"
    return res


def apply_mathvariant(tex: str, variant: Optional[str]) -> str:
    if not tex or not variant:
        return tex
    v = variant.strip().lower()
    if v in ("bold", "bold-sans-serif"):
        if tex.startswith("\\"):
            return f"\\boldsymbol{{{tex}}}"
        return f"\\mathbf{{{tex}}}"
    if v == "bold-italic":
        return f"\\boldsymbol{{{tex}}}"
    if v == "double-struck":
        return f"\\mathbb{{{tex}}}"
    if v in ("script", "bold-script"):
        return f"\\mathcal{{{tex}}}"
    if v in ("fraktur", "bold-fraktur"):
        return f"\\mathfrak{{{tex}}}"
    if v == "sans-serif":
        return f"\\mathsf{{{tex}}}"
    if v == "monospace":
        return f"\\mathtt{{{tex}}}"
    if v == "normal":
        if tex.startswith("\\") or tex.isdigit():
            return tex
        return f"\\mathrm{{{tex}}}"
    return tex


def is_simple_base(tex: str) -> bool:
    if not tex:
        return True
    if len(tex) == 1 and tex.isalnum():
        return True
    if re.fullmatch(r"\\[A-Za-z]+", tex):
        return True
    return False


def wrap_base(tex: str) -> str:
    return tex if is_simple_base(tex) else f"{{{tex}}}"


def map_fence_delim(delim: str) -> str:
    d = (delim or "").strip()
    if not d:
        return "."
    mapping = {
        "(": "(",
        ")": ")",
        "[": "[",
        "]": "]",
        "{": r"\{",
        "}": r"\}",
        "|": "|",
        "\u2223": "|",
        "\u2016": r"\|",
        "\u2225": r"\|",
        "\u27e8": r"\langle",
        "\u27e9": r"\rangle",
        "\u2329": r"\langle",
        "\u232a": r"\rangle",
        "\u2308": r"\lceil",
        "\u2309": r"\rceil",
        "\u230a": r"\lfloor",
        "\u230b": r"\rfloor",
        "/": "/",
        "\\": r"\backslash",
    }
    return mapping.get(d, map_unicode_chars(d, is_operator=True) or ".")


def escape_latex_text(txt: str) -> str:
    for src, dst in (("\\", r"\textbackslash{}"), ("{", r"\{"), ("}", r"\}"),
                     ("%", r"\%"), ("#", r"\#"), ("&", r"\&"), ("$", r"\$"), ("_", r"\_")):
        txt = txt.replace(src, dst)
    return txt


def element_children(elem: ET.Element) -> List[ET.Element]:
    return [c for c in list(elem) if isinstance(c.tag, str)]


def convert_content_mathml(elem: ET.Element, diags: List[str]) -> str:
    """Fallback converter for Content MathML nodes (apply, ci, cn, etc.)."""
    tag = local_name(elem.tag)
    if tag == "ci":
        return map_unicode_chars(norm_ws("".join(elem.itertext())))
    if tag == "cn":
        return map_unicode_chars(norm_ws("".join(elem.itertext())))
    if tag == "apply":
        kids = element_children(elem)
        if not kids:
            return ""
        op = local_name(kids[0].tag)
        args = [mathml_to_latex(k, diags) for k in kids[1:]]
        binary_ops = {
            "eq": " = ", "neq": r" \neq ", "lt": " < ", "leq": r" \le ",
            "gt": " > ", "geq": r" \ge ", "plus": " + ", "times": r" \cdot ",
        }
        if op in binary_ops:
            return binary_ops[op].join(args)
        if op == "minus":
            return f"-{args[0]}" if len(args) == 1 else " - ".join(args)
        if op == "divide" and len(args) == 2:
            return f"\\frac{{{args[0]}}}{{{args[1]}}}"
        if op == "power" and len(args) == 2:
            return f"{wrap_base(args[0])}^{{{args[1]}}}"
        if op == "root" and args:
            return f"\\sqrt{{{args[-1]}}}"
        fn_name = f"\\{op}" if op in KNOWN_FUNCTIONS else op
        return f"{fn_name}({', '.join(args)})"
    return join_latex_tokens([mathml_to_latex(c, diags) for c in element_children(elem)])


def convert_mtable(elem: ET.Element, diags: List[str], variant: Optional[str], env: str = "matrix") -> str:
    rows_tex: List[str] = []
    for row in element_children(elem):
        rtag = local_name(row.tag)
        if rtag not in ("mtr", "mlabeledtr"):
            continue
        cells = element_children(row)
        if rtag == "mlabeledtr" and cells:
            # First cell is label in MathML mlabeledtr
            label_tex = mathml_to_latex(cells[0], diags, variant)
            body_cells = [mathml_to_latex(c, diags, variant) for c in cells[1:]]
            row_str = " & ".join(body_cells)
            if label_tex:
                row_str = f"{row_str} \\tag{{{label_tex}}}"
            rows_tex.append(row_str)
        else:
            body_cells = [mathml_to_latex(c, diags, variant) for c in cells]
            rows_tex.append(" & ".join(body_cells))
    body = r" \\ ".join(rows_tex)
    return f"\\begin{{{env}}} {body} \\end{{{env}}}"


def mathml_to_latex(elem: ET.Element, diags: Optional[List[str]] = None, inherited_variant: Optional[str] = None) -> str:
    """Recursively convert Presentation (and basic Content) MathML to exact LaTeX."""
    if diags is None:
        diags = []
    tag = local_name(elem.tag)
    variant = elem.attrib.get("mathvariant") or inherited_variant
    kids = element_children(elem)

    if tag in ("math", "mpadded", "merror", "maction", "mtd"):
        return join_latex_tokens([mathml_to_latex(c, diags, variant) for c in kids])

    if tag == "semantics":
        pres_kids = [c for c in kids if local_name(c.tag) not in ("annotation", "annotation-xml")]
        if pres_kids:
            return join_latex_tokens([mathml_to_latex(c, diags, variant) for c in pres_kids])
        for c in kids:
            if local_name(c.tag) == "annotation":
                enc = (c.attrib.get("encoding") or "").lower()
                if "tex" in enc or "latex" in enc:
                    return norm_ws("".join(c.itertext()))
        return ""

    if tag == "mstyle":
        return join_latex_tokens([mathml_to_latex(c, diags, variant) for c in kids])

    if tag == "menclose":
        inner = join_latex_tokens([mathml_to_latex(c, diags, variant) for c in kids])
        notation = (elem.attrib.get("notation") or "").lower()
        if "radical" in notation:
            return f"\\sqrt{{{inner}}}"
        if "box" in notation:
            return f"\\boxed{{{inner}}}"
        if "top" in notation:
            return f"\\overline{{{inner}}}"
        if "bottom" in notation:
            return f"\\underline{{{inner}}}"
        if "strike" in notation:
            return f"\\cancel{{{inner}}}"
        return inner

    if tag == "mphantom":
        return ""

    if tag == "mspace":
        w = (elem.attrib.get("width") or "").lower()
        if "thick" in w:
            return r"\;"
        if "medium" in w:
            return r"\:"
        if "thin" in w:
            return r"\,"
        return r"\,"

    if tag == "mrow":
        # Detect piecewise cases pattern: <mrow><mo>{</mo><mtable>...</mtable></mrow>
        if (
            len(kids) == 2
            and local_name(kids[0].tag) == "mo"
            and norm_ws("".join(kids[0].itertext())) == "{"
            and local_name(kids[1].tag) == "mtable"
        ):
            return convert_mtable(kids[1], diags, variant, env="cases")
        # Detect delimited matrix pattern: <mrow><mo>(</mo><mtable>...</mtable><mo>)</mo></mrow>
        if (
            len(kids) == 3
            and local_name(kids[0].tag) == "mo"
            and local_name(kids[1].tag) == "mtable"
            and local_name(kids[2].tag) == "mo"
        ):
            op_l = norm_ws("".join(kids[0].itertext()))
            op_r = norm_ws("".join(kids[2].itertext()))
            env_map = {("(", ")"): "pmatrix", ("[", "]"): "bmatrix", ("{", "}"): "Bmatrix", ("|", "|"): "vmatrix", ("\u2016", "\u2016"): "Vmatrix"}
            if (op_l, op_r) in env_map:
                return convert_mtable(kids[1], diags, variant, env=env_map[(op_l, op_r)])
        return join_latex_tokens([mathml_to_latex(c, diags, variant) for c in kids])

    if tag == "mi":
        raw = norm_ws("".join(elem.itertext()))
        if not raw:
            return ""
        if raw in KNOWN_FUNCTIONS:
            return f"\\{raw}"
        if raw in OPERATORNAME_FUNCTIONS:
            return f"\\operatorname{{{raw}}}"
        mapped = map_unicode_chars(raw, is_operator=False)
        if len(raw) > 1 and raw.isalpha() and not mapped.startswith("\\"):
            if variant and variant.lower() != "italic":
                return apply_mathvariant(mapped, variant)
            return f"\\mathrm{{{mapped}}}"
        return apply_mathvariant(mapped, variant)

    if tag == "mn":
        raw = norm_ws("".join(elem.itertext()))
        mapped = map_unicode_chars(raw, is_operator=False)
        if variant and variant.lower() in ("bold", "bold-italic"):
            return apply_mathvariant(mapped, variant)
        return mapped

    if tag == "mo":
        raw = norm_ws("".join(elem.itertext()))
        if not raw:
            return ""
        if raw in KNOWN_FUNCTIONS:
            return f"\\{raw}"
        if raw in OPERATORNAME_FUNCTIONS:
            return f"\\operatorname{{{raw}}}"
        return map_unicode_chars(raw, is_operator=True)

    if tag == "mtext":
        raw = "".join(elem.itertext())
        cleaned = norm_ws(raw)
        if not cleaned:
            return r"\ " if raw else ""
        return f"\\text{{{escape_latex_text(cleaned)}}}"

    if tag == "mfrac":
        if len(kids) != 2:
            diags.append(f"malformed_mfrac: expected 2 children, got {len(kids)}")
            parts = [mathml_to_latex(c, diags, variant) for c in kids]
            return f"\\frac{{{parts[0] if parts else ''}}}{{{parts[1] if len(parts) > 1 else ''}}}"
        num = mathml_to_latex(kids[0], diags, variant)
        den = mathml_to_latex(kids[1], diags, variant)
        lt = (elem.attrib.get("linethickness") or "").strip().lower()
        if lt in ("0", "0pt", "0px", "0em"):
            return f"\\binom{{{num}}}{{{den}}}"
        return f"\\frac{{{num}}}{{{den}}}"

    if tag == "msub":
        if len(kids) != 2:
            diags.append(f"malformed_msub: expected 2 children, got {len(kids)}")
        base = mathml_to_latex(kids[0], diags, variant) if kids else ""
        sub = mathml_to_latex(kids[1], diags, variant) if len(kids) > 1 else ""
        return f"{wrap_base(base)}_{{{sub}}}"

    if tag == "msup":
        if len(kids) != 2:
            diags.append(f"malformed_msup: expected 2 children, got {len(kids)}")
        base = mathml_to_latex(kids[0], diags, variant) if kids else ""
        sup = mathml_to_latex(kids[1], diags, variant) if len(kids) > 1 else ""
        if sup in ("'", "''", "'''"):
            return f"{wrap_base(base)}{sup}"
        return f"{wrap_base(base)}^{{{sup}}}"

    if tag == "msubsup":
        if len(kids) != 3:
            diags.append(f"malformed_msubsup: expected 3 children, got {len(kids)}")
        base = mathml_to_latex(kids[0], diags, variant) if kids else ""
        sub = mathml_to_latex(kids[1], diags, variant) if len(kids) > 1 else ""
        sup = mathml_to_latex(kids[2], diags, variant) if len(kids) > 2 else ""
        return f"{wrap_base(base)}_{{{sub}}}^{{{sup}}}"

    if tag == "mmultiscripts":
        if not kids:
            return ""
        base = mathml_to_latex(kids[0], diags, variant)
        post_pairs: List[Tuple[str, str]] = []
        pre_pairs: List[Tuple[str, str]] = []
        target = post_pairs
        i = 1
        while i < len(kids):
            if local_name(kids[i].tag) == "mprescripts":
                target = pre_pairs
                i += 1
                continue
            sub_t = "" if local_name(kids[i].tag) == "none" else mathml_to_latex(kids[i], diags, variant)
            sup_t = ""
            if i + 1 < len(kids) and local_name(kids[i + 1].tag) != "mprescripts":
                sup_t = "" if local_name(kids[i + 1].tag) == "none" else mathml_to_latex(kids[i + 1], diags, variant)
                i += 2
            else:
                i += 1
            target.append((sub_t, sup_t))
        pre_sub = " ".join(s for s, _ in pre_pairs if s)
        pre_sup = " ".join(p for _, p in pre_pairs if p)
        post_sub = " ".join(s for s, _ in post_pairs if s)
        post_sup = " ".join(p for _, p in post_pairs if p)
        prefix = ""
        if pre_sub or pre_sup:
            prefix = "{}"
            if pre_sub:
                prefix += f"_{{{pre_sub}}}"
            if pre_sup:
                prefix += f"^{{{pre_sup}}}"
        out = f"{prefix}{wrap_base(base)}"
        if post_sub:
            out += f"_{{{post_sub}}}"
        if post_sup:
            out += f"^{{{post_sup}}}"
        return out

    if tag == "msqrt":
        inner = join_latex_tokens([mathml_to_latex(c, diags, variant) for c in kids])
        return f"\\sqrt{{{inner}}}"

    if tag == "mroot":
        if len(kids) != 2:
            diags.append(f"malformed_mroot: expected 2 children, got {len(kids)}")
        base = mathml_to_latex(kids[0], diags, variant) if kids else ""
        idx = mathml_to_latex(kids[1], diags, variant) if len(kids) > 1 else ""
        return f"\\sqrt[{idx}]{{{base}}}"

    if tag == "mover":
        if len(kids) != 2:
            diags.append(f"malformed_mover: expected 2 children, got {len(kids)}")
        base = mathml_to_latex(kids[0], diags, variant) if kids else ""
        over_raw = norm_ws("".join(kids[1].itertext())) if len(kids) > 1 else ""
        over_tex = mathml_to_latex(kids[1], diags, variant) if len(kids) > 1 else ""
        accent = OVER_ACCENT_MAP.get(over_raw) or OVER_ACCENT_MAP.get(over_tex)
        single = len(base) == 1 or bool(re.fullmatch(r"\\[A-Za-z]+", base))
        if accent == "bar":
            return f"\\bar{{{base}}}" if single else f"\\overline{{{base}}}"
        if accent == "hat":
            return f"\\hat{{{base}}}" if single else f"\\widehat{{{base}}}"
        if accent == "tilde":
            return f"\\tilde{{{base}}}" if single else f"\\widetilde{{{base}}}"
        if accent == "vec":
            return f"\\vec{{{base}}}" if single else f"\\overrightarrow{{{base}}}"
        if accent == "dot":
            return f"\\dot{{{base}}}"
        if accent == "ddot":
            return f"\\ddot{{{base}}}"
        if accent == "breve":
            return f"\\breve{{{base}}}"
        if accent == "overbrace":
            return f"\\overbrace{{{base}}}"
        return f"\\overset{{{over_tex}}}{{{base}}}"

    if tag == "munder":
        if len(kids) != 2:
            diags.append(f"malformed_munder: expected 2 children, got {len(kids)}")
        base = mathml_to_latex(kids[0], diags, variant) if kids else ""
        under_raw = norm_ws("".join(kids[1].itertext())) if len(kids) > 1 else ""
        under_tex = mathml_to_latex(kids[1], diags, variant) if len(kids) > 1 else ""
        if base in LIMIT_OPERATORS:
            return f"{base}_{{{under_tex}}}"
        if under_raw in ("_", "\u0332", "\u00af", "\u203e"):
            return f"\\underline{{{base}}}"
        if under_raw == "\u23df":
            return f"\\underbrace{{{base}}}"
        return f"\\underset{{{under_tex}}}{{{base}}}"

    if tag == "munderover":
        if len(kids) != 3:
            diags.append(f"malformed_munderover: expected 3 children, got {len(kids)}")
        base = mathml_to_latex(kids[0], diags, variant) if kids else ""
        under = mathml_to_latex(kids[1], diags, variant) if len(kids) > 1 else ""
        over = mathml_to_latex(kids[2], diags, variant) if len(kids) > 2 else ""
        if base in LIMIT_OPERATORS:
            return f"{base}_{{{under}}}^{{{over}}}"
        return f"\\overset{{{over}}}{{\\underset{{{under}}}{{{base}}}}}"

    if tag == "mfenced":
        open_d = elem.attrib.get("open", "(")
        close_d = elem.attrib.get("close", ")")
        seps_raw = re.sub(r"\s+", "", elem.attrib.get("separators", ","))
        # Piecewise cases: <mfenced open="{" close=""><mtable>...</mtable></mfenced>
        if open_d.strip() == "{" and close_d.strip() == "" and len(kids) == 1 and local_name(kids[0].tag) == "mtable":
            return convert_mtable(kids[0], diags, variant, env="cases")
        parts: List[str] = []
        for idx, c in enumerate(kids):
            parts.append(mathml_to_latex(c, diags, variant))
            if idx < len(kids) - 1 and seps_raw:
                sep_ch = seps_raw[min(idx, len(seps_raw) - 1)]
                parts.append(map_unicode_chars(sep_ch, is_operator=True) + " ")
        inner = "".join(parts)
        return f"\\left{map_fence_delim(open_d)} {inner} \\right{map_fence_delim(close_d)}"

    if tag == "mtable":
        return convert_mtable(elem, diags, variant, env="matrix")

    if tag in ("apply", "ci", "cn"):
        return convert_content_mathml(elem, diags)

    # Fallback for any unrecognized wrapper node
    if kids:
        return join_latex_tokens([mathml_to_latex(c, diags, variant) for c in kids])
    return map_unicode_chars(norm_ws("".join(elem.itertext())))


def mathml_fingerprint(elem: ET.Element) -> str:
    """Canonical structural fingerprint ignoring namespaces and whitespace."""
    tokens: List[str] = []

    def _walk(node: ET.Element) -> None:
        t = local_name(node.tag)
        if not t or t in ("annotation", "annotation-xml"):
            return
        tokens.append(f"<{t}>")
        if node.text and norm_ws(node.text):
            tokens.append(norm_ws(node.text))
        for ch in element_children(node):
            _walk(ch)
        tokens.append(f"</{t}>")

    _walk(elem)
    return hashlib.sha256("".join(tokens).encode("utf-8")).hexdigest()[:16]


def collect_structure_tags(elem: ET.Element) -> List[str]:
    tags = set()
    for node in elem.iter():
        t = local_name(node.tag)
        if t in ("mfrac", "msub", "msup", "msubsup", "mmultiscripts", "msqrt", "mroot",
                 "mover", "munder", "munderover", "mfenced", "mtable", "semantics"):
            tags.add(t)
    return sorted(tags)


def extract_symbols_from_mathml(elem: ET.Element) -> List[str]:
    """Extract distinct atomic, indexed, and accented symbols to seed variable tables."""
    seen: List[str] = []

    def _add(sym: str) -> None:
        s = sym.strip()
        if not s:
            return
        if s in KNOWN_FUNCTIONS or s in OPERATORNAME_FUNCTIONS:
            return
        if s.startswith("\\") and s[1:] in KNOWN_FUNCTIONS:
            return
        if s.startswith(r"\operatorname{"):
            return
        if re.fullmatch(r"[0-9.\-+]+", s):
            return
        if s not in seen:
            seen.append(s)

    def _walk(node: ET.Element) -> None:
        tag = local_name(node.tag)
        if tag in ("annotation", "annotation-xml", "mtext", "mspace", "mphantom", "mn", "mo"):
            return
        if tag in ("msub", "msubsup", "mover", "mmultiscripts"):
            kids = element_children(node)
            if kids and local_name(kids[0].tag) in ("mi", "mover", "msub", "mstyle"):
                tex = mathml_to_latex(node)
                if len(tex) <= 48 and not tex.startswith(tuple(LIMIT_OPERATORS)):
                    _add(tex)
                    # Also walk index expressions if they contain variables
                    for extra in kids[1:]:
                        _walk(extra)
                    return
        if tag == "msup":
            kids = element_children(node)
            # Only treat prime or degree/star superscripts as part of symbol name; otherwise walk base & exponent separately
            if len(kids) == 2 and local_name(kids[0].tag) in ("mi", "msub", "mover"):
                sup_raw = norm_ws("".join(kids[1].itertext()))
                if sup_raw in ("'", "''", "\u2032", "\u2033", "*", "\u2217", "\u2218", "\u00b0", "T", "\u22a4", "0", "+", "-"):
                    tex = mathml_to_latex(node)
                    if len(tex) <= 48:
                        _add(tex)
                        return
        if tag == "mi":
            raw = norm_ws("".join(node.itertext()))
            if raw and raw not in KNOWN_FUNCTIONS and raw not in OPERATORNAME_FUNCTIONS:
                _add(mathml_to_latex(node))
            return
        for ch in element_children(node):
            _walk(ch)

    _walk(elem)
    return seen


def extract_annotation_tex(math_elem: ET.Element) -> Optional[str]:
    for node in math_elem.iter():
        if local_name(node.tag) == "annotation":
            enc = (node.attrib.get("encoding") or "").lower()
            if "tex" in enc or "latex" in enc:
                txt = norm_ws("".join(node.itertext()))
                if txt:
                    return txt
    alt = norm_ws(math_elem.attrib.get("alttext") or "")
    return alt or None


def get_elem_ids(elem: ET.Element) -> List[str]:
    ids: List[str] = []
    for k in ID_ATTR_KEYS:
        val = elem.attrib.get(k)
        if val and val.strip() and val.strip() not in ids:
            ids.append(val.strip())
    return ids


def serialize_snippet(elem: ET.Element, max_chars: int = 3500) -> Tuple[str, bool]:
    raw = ET.tostring(elem, encoding="unicode")
    raw = re.sub(r"\s+", " ", raw).strip()
    if len(raw) > max_chars:
        return raw[:max_chars] + "... [truncated]", True
    return raw, False


def build_parent_map(root: ET.Element) -> Dict[ET.Element, ET.Element]:
    return {child: parent for parent in root.iter() for child in parent}


def compute_xml_path(elem: ET.Element, parent_map: Dict[ET.Element, ET.Element]) -> str:
    parts: List[str] = []
    cur: Optional[ET.Element] = elem
    while cur is not None:
        tag = local_name(cur.tag) or "node"
        ids = get_elem_ids(cur)
        parent = parent_map.get(cur)
        if ids:
            parts.append(f"{tag}[@id='{ids[0]}']")
        elif parent is not None:
            same = [c for c in element_children(parent) if local_name(c.tag) == tag]
            idx = same.index(cur) + 1 if cur in same else 1
            parts.append(f"{tag}[{idx}]" if len(same) > 1 else tag)
        else:
            parts.append(tag)
        cur = parent
    return "/" + "/".join(reversed(parts))


def extract_publisher_metadata(root: ET.Element) -> Dict[str, Any]:
    meta: Dict[str, Any] = {
        "root_tag": local_name(root.tag),
        "title": None,
        "doi": None,
        "journal": None,
        "year": None,
        "pmid": None,
        "pmcid": None,
    }
    for node in root.iter():
        t = local_name(node.tag)
        if not meta["title"] and t in ("article-title", "title") and elem_text_clean(node):
            meta["title"] = elem_text_clean(node)[:400]
        elif not meta["journal"] and t in ("journal-title", "publicationname"):
            meta["journal"] = elem_text_clean(node)[:200]
        elif t in ("article-id", "doi", "idno"):
            id_type = (node.attrib.get("pub-id-type") or node.attrib.get("type") or t).lower()
            val = elem_text_clean(node)
            if not val:
                continue
            if "doi" in id_type and not meta["doi"]:
                meta["doi"] = val
            elif id_type == "pmid" and not meta["pmid"]:
                meta["pmid"] = val
            elif id_type in ("pmc", "pmcid") and not meta["pmcid"]:
                meta["pmcid"] = val
        elif not meta["year"] and t in ("year", "publicationyear"):
            val = elem_text_clean(node)
            if re.fullmatch(r"(19|20)\d{2}", val):
                meta["year"] = val
    return meta


def find_context_in_publisher(
    target_elem: ET.Element,
    parent_map: Dict[ET.Element, ET.Element],
    max_para_chars: int = 1200,
) -> Dict[str, Any]:
    """Extract section heading, equation label, and surrounding paragraph text."""
    # Walk up to wrapper (disp-formula / inline-formula / equation) if target is <math>
    wrapper = target_elem
    cur = target_elem
    for _ in range(4):
        p = parent_map.get(cur)
        if p is None:
            break
        if local_name(p.tag).lower() in FORMULA_WRAPPER_TAGS:
            wrapper = p
            break
        cur = p

    # Equation label from wrapper or siblings
    eq_label = None
    for child in element_children(wrapper):
        if local_name(child.tag).lower() in ("label", "equationnumber", "num", "tag"):
            txt = elem_text_clean(child)
            if txt:
                eq_label = txt
                break

    # Walk up to find enclosing paragraph and enclosing section
    enclosing_para: Optional[ET.Element] = None
    enclosing_sec: Optional[ET.Element] = None
    walk: Optional[ET.Element] = wrapper
    while walk is not None:
        t = local_name(walk.tag).lower()
        if enclosing_para is None and t in PARAGRAPH_TAGS:
            enclosing_para = walk
        if enclosing_sec is None and t in SECTION_TAGS:
            enclosing_sec = walk
            break
        walk = parent_map.get(walk)

    sec_title = None
    sec_id = None
    if enclosing_sec is not None:
        sec_ids = get_elem_ids(enclosing_sec)
        sec_id = sec_ids[0] if sec_ids else None
        for ch in element_children(enclosing_sec):
            if local_name(ch.tag).lower() in ("title", "section-title", "heading", "head"):
                sec_title = elem_text_clean(ch)[:300]
                break

    # Extract preceding and following text relative to wrapper/enclosing_para
    preceding_parts: List[str] = []
    following_parts: List[str] = []

    anchor_block = enclosing_para if enclosing_para is not None else wrapper
    block_parent = parent_map.get(anchor_block)
    if block_parent is not None:
        siblings = element_children(block_parent)
        try:
            idx = siblings.index(anchor_block)
        except ValueError:
            idx = -1
        if idx > 0:
            for prev_sib in reversed(siblings[max(0, idx - 2):idx]):
                if local_name(prev_sib.tag).lower() in PARAGRAPH_TAGS or local_name(prev_sib.tag).lower() in TITLE_TAGS:
                    txt = elem_text_clean(prev_sib)
                    if txt:
                        preceding_parts.insert(0, txt)
                        break
        if idx >= 0 and idx + 1 < len(siblings):
            for next_sib in siblings[idx + 1:min(len(siblings), idx + 3)]:
                if local_name(next_sib.tag).lower() in PARAGRAPH_TAGS:
                    txt = elem_text_clean(next_sib)
                    if txt:
                        following_parts.append(txt)
                        break

    # If formula is inside a paragraph, also capture text before & after wrapper within that paragraph
    if enclosing_para is not None:
        before_chunks: List[str] = []
        after_chunks: List[str] = []
        seen_wrapper = False
        if enclosing_para.text:
            before_chunks.append(enclosing_para.text)
        for ch in element_children(enclosing_para):
            if ch is wrapper or wrapper in list(ch.iter()):
                seen_wrapper = True
                if ch.tail:
                    after_chunks.append(ch.tail)
                continue
            txt_c = "".join(ch.itertext())
            if not seen_wrapper:
                before_chunks.append(txt_c)
                if ch.tail:
                    before_chunks.append(ch.tail)
            else:
                after_chunks.append(txt_c)
                if ch.tail:
                    after_chunks.append(ch.tail)
        b_txt = norm_ws(" ".join(before_chunks))
        a_txt = norm_ws(" ".join(after_chunks))
        if b_txt:
            preceding_parts.append(b_txt)
        if a_txt:
            following_parts.insert(0, a_txt)

    prec_text = norm_ws(" ".join(preceding_parts))
    foll_text = norm_ws(" ".join(following_parts))
    if len(prec_text) > max_para_chars:
        prec_text = "..." + prec_text[-max_para_chars:]
    if len(foll_text) > max_para_chars:
        foll_text = foll_text[:max_para_chars] + "..."

    wtag = local_name(wrapper.tag).lower()
    display_attr = (target_elem.attrib.get("display") or "").lower()
    if "inline" in wtag or display_attr == "inline":
        kind = "inline"
    elif "disp" in wtag or "equation" in wtag or display_attr == "block":
        kind = "display"
    else:
        kind = "unknown"

    return {
        "wrapper_tag": local_name(wrapper.tag),
        "wrapper_ids": get_elem_ids(wrapper),
        "equation_label": eq_label,
        "formula_kind": kind,
        "parent_section_id": sec_id,
        "parent_section_title": sec_title,
        "preceding_paragraph": prec_text,
        "following_paragraph": foll_text,
        "xml_path": compute_xml_path(wrapper, parent_map),
    }


def extract_formulas_from_xml_root(root: ET.Element, rel_path: str) -> List[Dict[str, Any]]:
    parent_map = build_parent_map(root)
    records: List[Dict[str, Any]] = []
    seen_math_elems = set()

    # 1. Walk all <math> nodes
    for idx, node in enumerate(root.iter(), start=1):
        if local_name(node.tag) != "math":
            continue
        seen_math_elems.add(node)
        diags: List[str] = []
        latex = mathml_to_latex(node, diags)
        fp = mathml_fingerprint(node)
        struct_tags = collect_structure_tags(node)
        symbols = extract_symbols_from_mathml(node)
        ann_tex = extract_annotation_tex(node)
        ctx = find_context_in_publisher(node, parent_map)
        node_ids = get_elem_ids(node)
        all_ids = []
        for cid in ctx["wrapper_ids"] + node_ids:
            if cid not in all_ids:
                all_ids.append(cid)
        primary_id = all_ids[0] if all_ids else f"math-{len(records) + 1}"
        snippet, trunc = serialize_snippet(node)

        # Also check sibling <tex-math> in wrapper
        wrapper_tex = None
        parent = parent_map.get(node)
        for cand_p in [parent, parent_map.get(parent) if parent is not None else None]:
            if cand_p is not None and local_name(cand_p.tag).lower() in FORMULA_WRAPPER_TAGS | {"alternatives"}:
                for ch in element_children(cand_p):
                    if local_name(ch.tag).lower() == "tex-math":
                        t = elem_text_clean(ch)
                        if t:
                            wrapper_tex = t
                            break

        records.append({
            "formula_id": primary_id,
            "all_ids": all_ids,
            "source_file": rel_path,
            "representation": "mathml",
            "equation_label": ctx["equation_label"],
            "formula_kind": ctx["formula_kind"],
            "latex": latex,
            "annotation_tex": ann_tex or wrapper_tex,
            "structure_tags": struct_tags,
            "symbols": symbols,
            "fingerprint": fp,
            "parent_section_id": ctx["parent_section_id"],
            "parent_section_title": ctx["parent_section_title"],
            "preceding_paragraph": ctx["preceding_paragraph"],
            "following_paragraph": ctx["following_paragraph"],
            "xml_path": ctx["xml_path"],
            "raw_mathml": snippet,
            "raw_mathml_truncated": trunc,
            "diagnostics": diags,
        })

    # 2. Also capture standalone <tex-math> formula wrappers that lack <math>
    for node in root.iter():
        if local_name(node.tag).lower() != "tex-math":
            continue
        parent = parent_map.get(node)
        has_math_sib = False
        for cand_p in [parent, parent_map.get(parent) if parent is not None else None]:
            if cand_p is not None:
                for sub in cand_p.iter():
                    if sub in seen_math_elems:
                        has_math_sib = True
                        break
        if has_math_sib:
            continue
        tex = elem_text_clean(node)
        if not tex:
            continue
        ctx = find_context_in_publisher(node, parent_map)
        all_ids = ctx["wrapper_ids"] + get_elem_ids(node)
        primary_id = all_ids[0] if all_ids else f"texmath-{len(records) + 1}"
        records.append({
            "formula_id": primary_id,
            "all_ids": all_ids,
            "source_file": rel_path,
            "representation": "tex-math",
            "equation_label": ctx["equation_label"],
            "formula_kind": ctx["formula_kind"],
            "latex": tex,
            "annotation_tex": tex,
            "structure_tags": [],
            "symbols": [],
            "fingerprint": hashlib.sha256(tex.encode("utf-8")).hexdigest()[:16],
            "parent_section_id": ctx["parent_section_id"],
            "parent_section_title": ctx["parent_section_title"],
            "preceding_paragraph": ctx["preceding_paragraph"],
            "following_paragraph": ctx["following_paragraph"],
            "xml_path": ctx["xml_path"],
            "raw_mathml": None,
            "raw_mathml_truncated": False,
            "diagnostics": [],
        })

    return records


def reconcile_formulas(
    source_formulas: List[Dict[str, Any]],
    publisher_formulas: List[Dict[str, Any]],
    publisher_root: Optional[ET.Element],
    publisher_rel_path: Optional[str],
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Reconcile source-formulas.xml records against publisher-source.xml."""
    pub_by_id: Dict[str, Dict[str, Any]] = {}
    pub_by_fp: Dict[str, List[Dict[str, Any]]] = {}
    for pf in publisher_formulas:
        for cid in pf["all_ids"]:
            pub_by_id.setdefault(cid, pf)
        pub_by_fp.setdefault(pf["fingerprint"], []).append(pf)

    # Also index all publisher elements by ID in case a formula ID points to a non-math container
    pub_elem_by_id: Dict[str, ET.Element] = {}
    pub_parent_map: Dict[ET.Element, ET.Element] = {}
    if publisher_root is not None:
        pub_parent_map = build_parent_map(publisher_root)
        for el in publisher_root.iter():
            for cid in get_elem_ids(el):
                pub_elem_by_id.setdefault(cid, el)

    reconciled: List[Dict[str, Any]] = []
    matched_pub_ids = set()

    for sf in source_formulas:
        rec = dict(sf)
        rec["reconciliation"] = {
            "status": "unmatched",
            "method": None,
            "publisher_file": publisher_rel_path,
            "publisher_xml_path": None,
            "matched_id": None,
        }

        matched_pf: Optional[Dict[str, Any]] = None
        for cid in sf["all_ids"]:
            if cid in pub_by_id:
                matched_pf = pub_by_id[cid]
                rec["reconciliation"]["status"] = "matched"
                rec["reconciliation"]["method"] = "exact_id"
                rec["reconciliation"]["matched_id"] = cid
                break

        if matched_pf is None and sf["fingerprint"] in pub_by_fp:
            cands = pub_by_fp[sf["fingerprint"]]
            matched_pf = cands[0]
            rec["reconciliation"]["status"] = "matched"
            rec["reconciliation"]["method"] = "mathml_fingerprint"
            rec["reconciliation"]["matched_id"] = matched_pf["formula_id"]
            if len(cands) > 1:
                rec["reconciliation"]["note"] = f"{len(cands)} identical MathML occurrences in publisher XML; linked first occurrence"

        if matched_pf is not None:
            matched_pub_ids.add(id(matched_pf))
            rec["reconciliation"]["publisher_xml_path"] = matched_pf["xml_path"]
            for field in ("equation_label", "parent_section_id", "parent_section_title",
                          "preceding_paragraph", "following_paragraph"):
                if matched_pf.get(field) and not rec.get(field):
                    rec[field] = matched_pf[field]
            if matched_pf.get("formula_kind") and rec.get("formula_kind") == "unknown":
                rec["formula_kind"] = matched_pf["formula_kind"]
            if matched_pf.get("latex") and matched_pf["latex"] != rec["latex"]:
                rec["reconciliation"]["latex_diff_with_publisher"] = matched_pf["latex"]
        elif publisher_root is not None:
            # Check if ID exists anywhere in publisher XML (e.g., wrapper without nested mathml)
            for cid in sf["all_ids"]:
                if cid in pub_elem_by_id:
                    ctx = find_context_in_publisher(pub_elem_by_id[cid], pub_parent_map)
                    rec["reconciliation"]["status"] = "matched_container"
                    rec["reconciliation"]["method"] = "container_id"
                    rec["reconciliation"]["matched_id"] = cid
                    rec["reconciliation"]["publisher_xml_path"] = ctx["xml_path"]
                    for field in ("equation_label", "parent_section_id", "parent_section_title",
                                  "preceding_paragraph", "following_paragraph"):
                        if ctx.get(field) and not rec.get(field):
                            rec[field] = ctx[field]
                    break

        reconciled.append(rec)

    extra_publisher = [pf for pf in publisher_formulas if id(pf) not in matched_pub_ids]
    return reconciled, extra_publisher


def extract_candidate_definitions(formula: Dict[str, Any]) -> Dict[str, List[str]]:
    """Extract candidate context sentences near the formula that mention extracted symbols."""
    ctx_text = " ".join(
        t for t in [formula.get("preceding_paragraph") or "", formula.get("following_paragraph") or ""] if t
    )
    if not ctx_text:
        return {}
    sentences = [s.strip() for s in re.split(r"(?<=[.;:])\s+", ctx_text) if s.strip()]
    hints: Dict[str, List[str]] = {}
    for sym in formula.get("symbols", []):
        # Build a clean literal token (strip \mathrm, braces) for simple text matching
        bare = re.sub(r"\\(mathrm|mathbf|boldsymbol|bar|hat|tilde|vec)\{([^}]+)\}", r"\2", sym)
        bare_no_braces = bare.replace("{", "").replace("}", "")
        base_token = bare_no_braces.split("_")[0].split("^")[0].strip()
        matched_sents: List[str] = []
        for s in sentences:
            if bare_no_braces and bare_no_braces in s:
                matched_sents.append(s[:300])
            elif len(base_token) >= 2 and base_token.isalpha() and re.search(rf"\b{re.escape(base_token)}\b", s):
                matched_sents.append(s[:300])
            if len(matched_sents) >= 2:
                break
        if matched_sents:
            hints[sym] = matched_sents
    return hints


def scan_text_latex_candidates(path: Path, rel_path: str) -> List[Dict[str, Any]]:
    """Scan non-XML text/markdown/tex files for explicit LaTeX display equations."""
    try:
        txt = path.read_text(encoding="utf-8", errors="replace")
    except Exception:
        return []
    hits: List[Dict[str, Any]] = []
    patterns = [
        ("env_equation", re.compile(r"\\begin\{(?:equation|align|eqnarray|gather)\*?\}(.*?)\\end\{(?:equation|align|eqnarray|gather)\*?\}", re.S)),
        ("display_dollar", re.compile(r"\$\$(.+?)\$\$", re.S)),
        ("display_bracket", re.compile(r"\\\[(.+?)\\\]", re.S)),
    ]
    for kind, pat in patterns:
        for idx, m in enumerate(pat.finditer(txt), start=1):
            expr = norm_ws(m.group(1))
            if expr and len(expr) >= 3:
                hits.append({
                    "source_file": rel_path,
                    "kind": kind,
                    "index": idx,
                    "latex": expr[:1000],
                })
    return hits


def read_case_and_contract(input_dir: Path) -> Tuple[Optional[str], Any, Dict[str, Any], str]:
    case_id: Optional[str] = None
    output_contract: Any = None
    case_data: Dict[str, Any] = {}
    task_md_text = ""

    case_json_path = input_dir / "case.json"
    if case_json_path.is_file():
        try:
            parsed = json.loads(case_json_path.read_text(encoding="utf-8", errors="replace"))
            if isinstance(parsed, dict):
                case_data = parsed
                for k in ("case_id", "id", "caseId"):
                    if parsed.get(k):
                        case_id = str(parsed[k])
                        break
                for k in ("output_contract", "outputContract", "output_schema", "contract"):
                    if k in parsed and parsed[k] is not None:
                        output_contract = parsed[k]
                        break
        except Exception as exc:
            case_data = {"_parse_error": str(exc)}

    task_md_path = input_dir / "task.md"
    if task_md_path.is_file():
        try:
            task_md_text = task_md_path.read_text(encoding="utf-8", errors="replace")
        except Exception:
            task_md_text = ""

    return case_id, output_contract, case_data, task_md_text


def classify_file(rel: str, suffix: str) -> str:
    low = rel.lower()
    name = Path(low).name
    if name == "case.json":
        return "case_metadata"
    if name == "task.md":
        return "task_prompt"
    if name == "source-formulas.xml" or ("formula" in name and suffix == ".xml"):
        return "source_formulas_xml"
    if name == "publisher-source.xml" or suffix in (".nxml",):
        return "publisher_source_xml"
    if suffix in (".xml", ".mml", ".xhtml"):
        return "other_xml"
    if suffix == ".pdf":
        return "pdf"
    if suffix in (".md", ".txt", ".tex", ".rst", ".csv", ".tsv"):
        return "text_or_data"
    if suffix == ".json":
        return "json_data"
    if suffix in (".png", ".jpg", ".jpeg", ".tif", ".tiff", ".webp"):
        return "image"
    return "other"


def build_honest_bootstrap_skeleton(inventory: Dict[str, Any]) -> Dict[str, Any]:
    """Build an honest early partial result skeleton preserving output_contract & case_id."""
    contract = inventory.get("output_contract")
    case_id = inventory.get("case_id")
    parse_status = inventory.get("recommended_parse_status", "ok")
    missing_branch = bool(inventory.get("missing_formula_branch", False))

    def _empty_for_schema(spec: Any) -> Any:
        if isinstance(spec, dict):
            if "enum" in spec and isinstance(spec["enum"], list):
                for pref in ("partial", "insufficient_evidence", "ok", "blocked"):
                    if pref in spec["enum"]:
                        return pref
                return spec["enum"][0] if spec["enum"] else None
            stype = spec.get("type")
            if stype == "object" or "properties" in spec:
                props = spec.get("properties") if isinstance(spec.get("properties"), dict) else {}
                obj = {}
                for k, v in props.items():
                    obj[k] = _empty_for_schema(v)
                return obj
            if stype == "array":
                return []
            if stype == "boolean":
                return None
            if stype in ("number", "integer"):
                return None
            if stype == "string":
                return None
            # Dict-template style (not JSON Schema)
            return {k: _empty_for_schema(v) for k, v in spec.items()}
        if isinstance(spec, list):
            return []
        return None

    skeleton: Dict[str, Any] = {}
    if isinstance(contract, dict):
        if "properties" in contract and isinstance(contract["properties"], dict):
            for k, v in contract["properties"].items():
                skeleton[k] = _empty_for_schema(v)
        else:
            for k, v in contract.items():
                skeleton[k] = _empty_for_schema(v)
    elif isinstance(contract, list):
        for k in contract:
            if isinstance(k, str):
                skeleton[k] = None

    if case_id is not None:
        skeleton["case_id"] = case_id
    if "parse_status" in skeleton or not contract:
        skeleton["parse_status"] = parse_status
    if "case_status" in skeleton or not contract:
        skeleton["case_status"] = "partial"

    note = (
        "Bootstrap skeleton from deterministic input inventory. "
        + (
            "No MathML or formula nodes detected in supplied sources; verify only explicitly reported indicators with anchors and mark missing-formula derivations/recalculations insufficient_evidence."
            if missing_branch
            else f"Detected {inventory['summary']['total_formulas_indexed']} formula record(s); pending variable provenance, derivation audit, and numerical verification."
        )
    )
    if "change_log" in skeleton and isinstance(skeleton["change_log"], list):
        skeleton["change_log"].append(note)
    elif not contract or not (isinstance(contract, dict) and contract.get("additionalProperties") is False):
        skeleton.setdefault("status_note", note)
        skeleton.setdefault("change_log", [note])

    return skeleton


def run_extraction(input_dir: Path, work_dir: Path, bootstrap_output: Optional[Path] = None) -> Dict[str, Any]:
    work_dir.mkdir(parents=True, exist_ok=True)
    case_id, output_contract, case_data, task_md = read_case_and_contract(input_dir)

    file_inventory: List[Dict[str, Any]] = []
    source_formulas_files: List[Tuple[Path, str]] = []
    publisher_xml_files: List[Tuple[Path, str]] = []
    other_xml_files: List[Tuple[Path, str]] = []
    text_latex_candidates: List[Dict[str, Any]] = []

    if input_dir.is_dir():
        for p in sorted(input_dir.rglob("*")):
            if not p.is_file() or p.is_symlink():
                continue
            rel = str(p.relative_to(input_dir)).replace("\\", "/")
            suffix = p.suffix.lower()
            role = classify_file(rel, suffix)
            sz = p.stat().st_size
            readable_text = suffix in (".json", ".md", ".txt", ".xml", ".nxml", ".mml", ".xhtml", ".html", ".tex", ".csv", ".tsv", ".yaml", ".yml")
            file_inventory.append({
                "path": rel,
                "size_bytes": sz,
                "extension": suffix,
                "role": role,
                "readable_as_text": readable_text,
            })
            if role == "source_formulas_xml":
                source_formulas_files.append((p, rel))
            elif role == "publisher_source_xml":
                publisher_xml_files.append((p, rel))
            elif role == "other_xml":
                other_xml_files.append((p, rel))
            elif role in ("text_or_data",) and Path(rel).name.lower() != "task.md":
                text_latex_candidates.extend(scan_text_latex_candidates(p, rel))

    xml_diagnostics: List[Dict[str, Any]] = []
    source_formula_records: List[Dict[str, Any]] = []
    publisher_formula_records: List[Dict[str, Any]] = []
    other_xml_formula_records: List[Dict[str, Any]] = []
    publisher_meta: Dict[str, Any] = {}
    primary_pub_root: Optional[ET.Element] = None
    primary_pub_rel: Optional[str] = None

    for p, rel in source_formulas_files:
        root, diag = parse_xml_safe(p)
        diag["role"] = "source_formulas_xml"
        diag["rel_path"] = rel
        xml_diagnostics.append(diag)
        if root is not None:
            source_formula_records.extend(extract_formulas_from_xml_root(root, rel))

    for p, rel in publisher_xml_files:
        root, diag = parse_xml_safe(p)
        diag["role"] = "publisher_source_xml"
        diag["rel_path"] = rel
        xml_diagnostics.append(diag)
        if root is not None:
            if primary_pub_root is None:
                primary_pub_root = root
                primary_pub_rel = rel
                publisher_meta = extract_publisher_metadata(root)
            publisher_formula_records.extend(extract_formulas_from_xml_root(root, rel))

    for p, rel in other_xml_files:
        root, diag = parse_xml_safe(p)
        diag["role"] = "other_xml"
        diag["rel_path"] = rel
        xml_diagnostics.append(diag)
        if root is not None:
            recs = extract_formulas_from_xml_root(root, rel)
            is_article_root = local_name(root.tag).lower() in (
                "article", "tei", "publisher", "document", "full-text-retrieval-response", "book"
            )
            if primary_pub_root is None and (recs or is_article_root):
                primary_pub_root = root
                primary_pub_rel = rel
                publisher_meta = extract_publisher_metadata(root)
                publisher_formula_records.extend(recs)
            else:
                other_xml_formula_records.extend(recs)

    if source_formula_records:
        reconciled, extra_pub = reconcile_formulas(
            source_formula_records,
            publisher_formula_records,
            primary_pub_root,
            primary_pub_rel,
        )
        all_formulas = reconciled + extra_pub + other_xml_formula_records
    else:
        all_formulas = publisher_formula_records + other_xml_formula_records

    for f in all_formulas:
        f["candidate_context_mentions"] = extract_candidate_definitions(f)

    has_formula_nodes = len(all_formulas) > 0
    has_text_latex = len(text_latex_candidates) > 0
    pdf_files = [fi["path"] for fi in file_inventory if fi["role"] == "pdf"]
    missing_formula_branch = (not has_formula_nodes) and (not has_text_latex)

    any_xml_failed = any(not d["parsed"] for d in xml_diagnostics)
    any_readable_primary = any(
        fi["role"] not in ("case_metadata", "task_prompt")
        for fi in file_inventory
    )
    if not file_inventory:
        rec_parse = "failed"
    elif any_xml_failed:
        rec_parse = "partial"
    elif any_readable_primary or case_data or task_md:
        rec_parse = "ok"
    else:
        rec_parse = "partial"

    rec_case = "partial" if missing_formula_branch else "in_progress"

    inventory: Dict[str, Any] = {
        "case_id": case_id,
        "input_dir": str(input_dir),
        "output_contract": output_contract,
        "paper_metadata": publisher_meta,
        "task_excerpt": task_md[:800] if task_md else None,
        "files": file_inventory,
        "pdf_files": pdf_files,
        "has_pdf_files": len(pdf_files) > 0,
        "xml_diagnostics": xml_diagnostics,
        "has_formula_nodes": has_formula_nodes,
        "missing_formula_branch": missing_formula_branch,
        "recommended_parse_status": rec_parse,
        "recommended_case_status": rec_case,
        "missing_formula_guidance": (
            "No MathML or explicit LaTeX formula representation was detected in the supplied readable XML/text sources. "
            + ("PDF file(s) are present — inspect them directly with PDF tools to confirm whether equations appear visually or are genuinely absent. " if pdf_files else "")
            + "If the paper snapshot genuinely lacks formula representations, per-item predictions, or recomputable raw data: "
            "preserve parse_status='ok' (material is readable) and report case_status='partial' (or the contract's allowed partial/insufficient status). "
            "Verify ONLY explicitly reported metrics and conditions with source anchors; mark any missing-formula derivation or recalculation as insufficient_evidence / not_computable. "
            "NEVER reverse-engineer equations from reported outputs or replace missing values with 0."
            if missing_formula_branch
            else None
        ),
        "summary": {
            "total_files": len(file_inventory),
            "source_formulas_xml_count": len(source_formula_records),
            "publisher_xml_formula_count": len(publisher_formula_records),
            "other_xml_formula_count": len(other_xml_formula_records),
            "text_latex_candidate_count": len(text_latex_candidates),
            "total_formulas_indexed": len(all_formulas),
            "reconciled_count": sum(
                1 for f in all_formulas if (f.get("reconciliation") or {}).get("status") in ("matched", "matched_container")
            ),
            "unmatched_source_formula_count": sum(
                1 for f in all_formulas if (f.get("reconciliation") or {}).get("status") == "unmatched"
            ),
        },
        "formulas": all_formulas,
        "text_latex_candidates": text_latex_candidates,
    }

    inv_path = work_dir / "formula_inventory.json"
    inv_path.write_text(json.dumps(inventory, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    if bootstrap_output is not None:
        if bootstrap_output.exists() and bootstrap_output.stat().st_size > 0:
            inventory["bootstrap_output_action"] = f"preserved_existing:{bootstrap_output}"
        else:
            bootstrap_output.parent.mkdir(parents=True, exist_ok=True)
            skel = build_honest_bootstrap_skeleton(inventory)
            bootstrap_output.write_text(json.dumps(skel, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            inventory["bootstrap_output_action"] = f"created:{bootstrap_output}"
        inv_path.write_text(json.dumps(inventory, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    return inventory


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Extract Presentation MathML -> LaTeX and cross-link source-formulas.xml to publisher-source.xml."
    )
    parser.add_argument("--input-dir", required=True, help="Path to case input directory (e.g., /input)")
    parser.add_argument("--work-dir", required=True, help="Path to scratch work directory (e.g., /app/work)")
    parser.add_argument(
        "--bootstrap-output",
        nargs="?",
        const="/app/output/result.json",
        default=None,
        help="Optional path to create an honest early partial skeleton JSON (defaults to /app/output/result.json; never clobbers existing files)",
    )
    args = parser.parse_args()

    inv = run_extraction(
        input_dir=Path(args.input_dir),
        work_dir=Path(args.work_dir),
        bootstrap_output=Path(args.bootstrap_output) if args.bootstrap_output else None,
    )
    compact = {
        "case_id": inv["case_id"],
        "has_formula_nodes": inv["has_formula_nodes"],
        "missing_formula_branch": inv["missing_formula_branch"],
        "recommended_parse_status": inv["recommended_parse_status"],
        "recommended_case_status": inv["recommended_case_status"],
        "summary": inv["summary"],
        "inventory_path": str(Path(args.work_dir) / "formula_inventory.json"),
    }
    if "bootstrap_output_action" in inv:
        compact["bootstrap_output_action"] = inv["bootstrap_output_action"]
    print(json.dumps(compact, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
