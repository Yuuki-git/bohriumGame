#!/usr/bin/env python3
"""Chemical formula subscript classification and SVG <text>/<tspan> reader/writer.

Handles:
- IUPAC 118-element chemical formula detection (including decimals like CoS1.097,
  LiNi0.5Mn1.5O4, parentheses like (NH4)2SO4 / Na3V2(PO4)3, hydrates like CuSO4·5H2O,
  polytype/greek prefixes like 1T-MoS2 / α-Fe2O3 / g-C3N4, and composites like TiO2/g-C3N4).
- Strict non-subscript exclusion for PDF/JCPDS/ICDD card numbers, temperatures/units,
  and sample numbering series (e.g. S1/S2/S3, N1/N2/N3, P25, ZIF-8, NCM811).
- Reading plain <text>, <tspan dy=...>, baseline-shift, Unicode subscripts, AND
  Matplotlib mathtext out-of-order per-character <tspan x="..." y="..."> groups.
- Writing reading-order <tspan x="..." y="..."> layouts measured via PyMuPDF so
  start/middle/end alignment and subscripts render identically in SVG and PNG.
"""
from __future__ import annotations

import math
import re
import sys
from lxml import etree

sys.dont_write_bytecode = True

SVG_NS = "http://www.w3.org/2000/svg"
SVG_PREFIX = "{" + SVG_NS + "}"

ELEMENTS: frozenset[str] = frozenset((
    "H", "He", "Li", "Be", "B", "C", "N", "O", "F", "Ne",
    "Na", "Mg", "Al", "Si", "P", "S", "Cl", "Ar", "K", "Ca",
    "Sc", "Ti", "V", "Cr", "Mn", "Fe", "Co", "Ni", "Cu", "Zn",
    "Ga", "Ge", "As", "Se", "Br", "Kr", "Rb", "Sr", "Y", "Zr",
    "Nb", "Mo", "Tc", "Ru", "Rh", "Pd", "Ag", "Cd", "In", "Sn",
    "Sb", "Te", "I", "Xe", "Cs", "Ba", "La", "Ce", "Pr", "Nd",
    "Pm", "Sm", "Eu", "Gd", "Tb", "Dy", "Ho", "Er", "Tm", "Yb",
    "Lu", "Hf", "Ta", "W", "Re", "Os", "Ir", "Pt", "Au", "Hg",
    "Tl", "Pb", "Bi", "Po", "At", "Rn", "Fr", "Ra", "Ac", "Th",
    "Pa", "U", "Np", "Pu", "Am", "Cm", "Bk", "Cf", "Es", "Fm",
    "Md", "No", "Lr", "Rf", "Db", "Sg", "Bh", "Hs", "Mt", "Ds",
    "Rg", "Cn", "Nh", "Fl", "Mc", "Lv", "Ts", "Og",
))

# Single-element homonuclear gases / allotropes that are valid chemical formulas
SINGLE_ELEMENT_FORMULAS: frozenset[str] = frozenset((
    "H2", "N2", "O2", "O3", "F2", "Cl2", "Br2", "I2", "S8", "P4", "C60", "C70",
))

UNICODE_SUB_MAP = str.maketrans("₀₁₂₃₄₅₆₇₈₉", "0123456789")
UNICODE_SUB_CHARS = frozenset("₀₁₂₃₄₅₆₇₈₉")

# Polytype / phase prefix before a hyphen, e.g. α-Fe2O3, g-C3N4, 1T-MoS2, 2H-MoS2
PHASE_PREFIX_RE = re.compile(
    r"^(?:[αβγδεζηθκλμω]|alpha|beta|gamma|delta|g|c|t|m|h|o|r|w|z|a|n|p|\d+[THRCW])-$"
)

# Card / database identifier tokens whose numbers are NEVER subscripts
CARD_TOKEN_RE = re.compile(
    r"^(?:PDF|JCPDS|ICDD|COD|ICSD|CCDC|No\.?|Card)[#:\s-]*\d",
    re.IGNORECASE,
)
CARD_NUMBER_ONLY_RE = re.compile(r"^#?\d{2}-\d{3,4}(?:-\d{4})?$")

# Non-formula sample codes / MOFs / commercial designations
NON_FORMULA_CODES: frozenset[str] = frozenset((
    "P25", "NCM111", "NCM523", "NCM622", "NCM811", "NCA80", "NCA85",
    "LFP", "LCO", "LMO", "LTO", "SBA15", "MCM41", "ZIF8", "ZIF67",
    "UIO66", "MIL101", "HKUST1", "MOF5", "C18", "C8",
))


def local_tag(tag) -> str:
    if not isinstance(tag, str):
        return ""
    return tag.rsplit("}", 1)[-1]


def normalize_plain_text(s: str) -> str:
    """Normalize non-breaking spaces, dot/minus variants, and Unicode subscripts for comparison."""
    s = s.replace("\xa0", " ").replace("\u2009", " ").replace("\u202f", " ")
    s = s.replace("\u2212", "-").replace("\u2013", "-")
    s = s.replace("\u22c5", "·").replace("\u2022", "·")
    s = s.translate(UNICODE_SUB_MAP)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def parse_inline_style(style_str: str) -> list[tuple[str, str]]:
    pairs: list[tuple[str, str]] = []
    if not style_str:
        return pairs
    for chunk in style_str.split(";"):
        chunk = chunk.strip()
        if not chunk or ":" not in chunk:
            continue
        k, v = chunk.split(":", 1)
        pairs.append((k.strip().lower(), v.strip()))
    return pairs


def serialize_inline_style(pairs: list[tuple[str, str]]) -> str:
    return "; ".join(f"{k}: {v}" for k, v in pairs)


def get_style_prop(el, prop: str) -> str | None:
    if "style" in el.attrib:
        for k, v in reversed(parse_inline_style(el.attrib["style"])):
            if k == prop:
                return v
    if prop in el.attrib:
        return el.attrib[prop]
    return None


def set_style_prop(el, prop: str, value: str | None) -> None:
    """Update or insert a CSS property in inline style (or attribute if no style)."""
    if "style" in el.attrib:
        pairs = parse_inline_style(el.attrib["style"])
        found = False
        new_pairs: list[tuple[str, str]] = []
        for k, v in pairs:
            if k == prop:
                if value is not None and not found:
                    new_pairs.append((k, value))
                    found = True
            else:
                new_pairs.append((k, v))
        if value is not None and not found:
            new_pairs.append((prop, value))
        el.set("style", serialize_inline_style(new_pairs))
        if prop in el.attrib:
            del el.attrib[prop]
    else:
        if value is None:
            el.attrib.pop(prop, None)
        else:
            el.set(prop, value)


def parse_css_length(raw: str | None, pt_per_unit: float = 1.0, base_fs_pt: float = 7.0) -> float | None:
    if not raw:
        return None
    m = re.match(r"^\s*([-+]?(?:\d+\.?\d*|\.\d+))\s*(px|pt|em|%)?\s*$", raw, re.I)
    if not m:
        return None
    val = float(m.group(1))
    unit = (m.group(2) or "").lower()
    if unit == "pt":
        return val
    if unit in ("px", ""):
        return val * pt_per_unit
    if unit == "em":
        return val * base_fs_pt
    if unit == "%":
        return (val / 100.0) * base_fs_pt
    return None


def parse_transform_matrix(expr: str) -> tuple[float, float, float, float, float, float]:
    mat = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)
    if not expr:
        return mat

    def mul(m1, m2):
        a1, b1, c1, d1, e1, f1 = m1
        a2, b2, c2, d2, e2, f2 = m2
        return (
            a1 * a2 + c1 * b2,
            b1 * a2 + d1 * b2,
            a1 * c2 + c1 * d2,
            b1 * c2 + d1 * d2,
            a1 * e2 + c1 * f2 + e1,
            b1 * e2 + d1 * f2 + f1,
        )

    for m in re.finditer(r"(translate|scale|rotate|matrix)\s*\(([^)]*)\)", expr):
        kind = m.group(1)
        nums = [float(x) for x in re.findall(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?", m.group(2))]
        if kind == "translate" and nums:
            tx = nums[0]
            ty = nums[1] if len(nums) > 1 else 0.0
            step = (1.0, 0.0, 0.0, 1.0, tx, ty)
        elif kind == "scale" and nums:
            sx = nums[0]
            sy = nums[1] if len(nums) > 1 else sx
            step = (sx, 0.0, 0.0, sy, 0.0, 0.0)
        elif kind == "rotate" and nums:
            ang = math.radians(nums[0])
            ca, sa = math.cos(ang), math.sin(ang)
            if len(nums) >= 3:
                cx, cy = nums[1], nums[2]
                step = mul((1.0, 0.0, 0.0, 1.0, cx, cy), mul((ca, sa, -sa, ca, 0.0, 0.0), (1.0, 0.0, 0.0, 1.0, -cx, -cy)))
            else:
                step = (ca, sa, -sa, ca, 0.0, 0.0)
        elif kind == "matrix" and len(nums) >= 6:
            step = tuple(nums[:6])
        else:
            continue
        mat = mul(mat, step)
    return mat


def apply_matrix(m: tuple[float, float, float, float, float, float], x: float, y: float) -> tuple[float, float]:
    a, b, c, d, e, f = m
    return a * x + c * y + e, b * x + d * y + f


def matrix_scale_y(m: tuple[float, float, float, float, float, float]) -> float:
    return math.hypot(m[2], m[3])


def detect_series_prefixes(all_sample_names: list[str] | None) -> set[str]:
    """Identify sample-numbering prefixes like S1/S2/S3, N1/N2/N3, NC/NC2/NC5."""
    if not all_sample_names:
        return set()
    by_prefix: dict[str, set[int]] = {}
    bare_tokens: set[str] = set()
    for name in all_sample_names:
        for tok in re.split(r"[\s/@+,()-]+", name.strip()):
            if re.fullmatch(r"[A-Za-z]{1,4}", tok):
                bare_tokens.add(tok)
            m = re.fullmatch(r"([A-Za-z]{1,4})(\d+)", tok)
            if m:
                by_prefix.setdefault(m.group(1), set()).add(int(m.group(2)))
    series: set[str] = set()
    for pref, nums in by_prefix.items():
        if len(nums) >= 2 and (1 in nums or 0 in nums or pref in bare_tokens):
            series.add(pref)
    return series


def _is_valid_stoich_number(num_str: str, at_token_end: bool) -> bool:
    """True if num_str is a realistic chemical stoichiometric count."""
    if "." in num_str:
        try:
            val = float(num_str)
            return 0.0 < val < 100.0
        except ValueError:
            return False
    # Integer stoichiometry: standalone '1' is never written as subscript in formulas
    try:
        ival = int(num_str)
    except ValueError:
        return False
    if ival <= 1:
        return False
    # Avoid turning trailing annealing temperatures like ZnO500 into ZnO_500
    if at_token_end and ival >= 100:
        return False
    return ival < 200


def _parse_single_formula_piece(piece: str, series_prefixes: set[str]) -> list[bool] | None:
    """Try parsing piece as a complete chemical formula.

    Returns a list of per-character is_sub booleans if piece IS a valid chemical
    formula containing at least one numeric stoichiometric subscript, else None.
    """
    if not piece or not any(ch.isdigit() for ch in piece):
        return None
    if piece.upper() in NON_FORMULA_CODES:
        return None
    if CARD_TOKEN_RE.match(piece) or CARD_NUMBER_ONLY_RE.match(piece):
        return None

    # Check series prefixes like S2, N2, NC2 when S1/N1/NC1 exists in sample list
    m_ser = re.fullmatch(r"([A-Za-z]{1,4})(\d+)", piece)
    if m_ser and m_ser.group(1) in series_prefixes:
        return None

    # Handle hydrate dot-separated parts recursively: e.g. CuSO4·5H2O
    for sep in ("·", "•", "⋅"):
        if sep in piece:
            parts = piece.split(sep)
            flags: list[bool] = []
            any_sub = False
            for idx, part in enumerate(parts):
                if idx > 0:
                    flags.append(False)  # the dot separator
                # Optional leading integer multiplier on hydrate part (e.g. 5H2O)
                lead = re.match(r"^(\d+(?:\.\d+)?)(?=[A-Z(])", part)
                lead_len = len(lead.group(1)) if lead else 0
                body = part[lead_len:]
                sub_part = _parse_single_formula_piece(body, series_prefixes)
                if sub_part is None:
                    # Could be element-only part like CuO·H2O where CuO has no digits
                    if _is_element_only_formula(body):
                        flags.extend([False] * len(part))
                    else:
                        return None
                else:
                    flags.extend([False] * lead_len)
                    flags.extend(sub_part)
                    any_sub = True
            return flags if any_sub else None

    # Handle common hybrid perovskite organic-cation prefixes: MAPbI3, FAPbI3, MAPbBr3, FAPbBr3
    for org_pref in ("MA", "FA"):
        if piece.startswith(org_pref) and len(piece) > 2 and piece[2].isupper():
            tail_res = _parse_single_formula_piece(piece[2:], series_prefixes)
            if tail_res is not None:
                return [False, False] + tail_res

    # Handle optional MXene termination suffix Tx (e.g. Ti3C2Tx) or oxygen deficiency -δ / -x
    suffix_len = 0
    if piece.endswith("Tx") and len(piece) > 2:
        suffix_len = 2
    core = piece[:-suffix_len] if suffix_len else piece

    # Single-element whitelist (H2, O2, N2, O3, S8, C60, ...)
    if core in SINGLE_ELEMENT_FORMULAS:
        flags = [ch.isdigit() for ch in core] + [False] * suffix_len
        return flags

    # Full deterministic IUPAC element + parenthesis + stoichiometry parse
    # Supports solid-solution commas inside parens (e.g. Cu2ZnSn(S,Se)4, (Fe,Ni)3O4)
    # and hybrid-perovskite organic cations MA/FA (e.g. MAPbI3, FA0.85MA0.15PbI3).
    pos = 0
    n = len(core)
    flags = [False] * n
    elem_count = 0
    iupac_elem_count = 0
    paren_depth = 0
    last_was_atom_or_close = False
    has_sub = False

    while pos < n:
        ch = core[pos]
        if ch in "([":
            paren_depth += 1
            last_was_atom_or_close = False
            pos += 1
            continue
        if ch in ")]":
            if paren_depth <= 0:
                return None
            paren_depth -= 1
            last_was_atom_or_close = True
            pos += 1
            continue
        if ch == "," and paren_depth > 0:
            last_was_atom_or_close = False
            pos += 1
            continue
        if ch.isupper():
            # Hybrid perovskite organic-cation tokens MA / FA when followed by digit, paren, comma, or element
            if pos + 1 < n and core[pos:pos + 2] in ("MA", "FA"):
                nxt = core[pos + 2] if pos + 2 < n else ""
                if not nxt or nxt.isdigit() or nxt.isupper() or nxt in "(),":
                    elem_count += 1
                    last_was_atom_or_close = True
                    pos += 2
                    continue
            # Greedy 2-letter IUPAC element if followed by lowercase
            if pos + 1 < n and core[pos + 1].islower():
                sym = core[pos:pos + 2]
                if sym in ELEMENTS:
                    elem_count += 1
                    iupac_elem_count += 1
                    last_was_atom_or_close = True
                    pos += 2
                    continue
                return None
            sym = core[pos]
            if sym in ELEMENTS:
                elem_count += 1
                iupac_elem_count += 1
                last_was_atom_or_close = True
                pos += 1
                continue
            return None
        if ch.isdigit() and last_was_atom_or_close:
            m_num = re.match(r"\d+(?:\.\d+)?", core[pos:])
            num_str = m_num.group(0)
            end_pos = pos + len(num_str)
            if not _is_valid_stoich_number(num_str, end_pos == n):
                return None
            for k in range(pos, end_pos):
                flags[k] = True
            has_sub = True
            last_was_atom_or_close = False
            pos = end_pos
            continue
        return None

    if paren_depth != 0:
        return None
    if not has_sub:
        return None
    # Require >= 2 element occurrences and >= 1 real IUPAC element
    if elem_count < 2 or iupac_elem_count < 1:
        return None
    if suffix_len:
        flags.extend([False] * suffix_len)
    return flags


def _is_element_only_formula(piece: str) -> bool:
    """Check if piece is a digit-free valid chemical formula like CuO, ZnO, NiO."""
    if not piece:
        return False
    pos = 0
    n = len(piece)
    elems = 0
    while pos < n:
        ch = piece[pos]
        if ch in "()[]":
            pos += 1
            continue
        if ch.isupper():
            if pos + 1 < n and piece[pos + 1].islower():
                if piece[pos:pos + 2] in ELEMENTS:
                    elems += 1
                    pos += 2
                    continue
                return False
            if ch in ELEMENTS:
                elems += 1
                pos += 1
                continue
            return False
        return False
    return elems >= 1


def _classify_hyphen_token(tok: str, series_prefixes: set[str]) -> list[bool]:
    """Classify a non-whitespace token that may contain hyphens (e.g. α-Fe2O3, TiO2-400, Cu2O-CuO)."""
    if CARD_TOKEN_RE.match(tok) or CARD_NUMBER_ONLY_RE.match(tok):
        return [False] * len(tok)

    # First try parsing the whole token directly (if no hyphen)
    if "-" not in tok:
        res = _parse_single_formula_piece(tok, series_prefixes)
        return res if res is not None else [False] * len(tok)

    # Handle oxygen/cation non-stoichiometry like La0.7Sr0.3MnO3-δ or CoS2-x
    m_def = re.match(r"^(.+?)-([δx])$", tok)
    if m_def:
        base_res = _parse_single_formula_piece(m_def.group(1), series_prefixes)
        if base_res is not None:
            return base_res + [False, False]

    # Handle internal non-stoichiometric deficiency like Cu2-xS, Li1-xCoO2, Fe1-xS, NixCo1-xO
    m_mid_def = re.match(r"^([A-Za-z0-9.()]+?)-([δxy])([A-Z][A-Za-z0-9.()]*)$", tok)
    if m_mid_def:
        left_p, var_c, right_p = m_mid_def.group(1), m_mid_def.group(2), m_mid_def.group(3)
        joined = left_p + right_p
        # Allow standalone '1' right before '-x'/'-δ' (e.g. Li1-xCoO2 -> Li + 1-x + CoO2)
        m_l1 = re.match(r"^([A-Z][a-z]?)1$", left_p)
        if m_l1 and (_parse_single_formula_piece(right_p, series_prefixes) is not None or _is_element_only_formula(right_p)):
            r_flags = _parse_single_formula_piece(right_p, series_prefixes) or [False] * len(right_p)
            return [False] * len(m_l1.group(1)) + [True, False, False] + r_flags
        joined_res = _parse_single_formula_piece(joined, series_prefixes)
        if joined_res is not None:
            return joined_res[:len(left_p)] + [False, False] + joined_res[len(left_p):]

    # Handle single-atom metal-nitrogen coordination like Fe-N4, Co-N4, Ni-N4, Fe-N4-C
    parts = tok.split("-")
    flags: list[bool] = []
    for idx, part in enumerate(parts):
        if idx > 0:
            flags.append(False)
        res = _parse_single_formula_piece(part, series_prefixes)
        if res is not None:
            flags.extend(res)
        elif idx > 0 and re.fullmatch(r"N[2-6]", part) and parts[idx - 1] in ELEMENTS:
            flags.extend([False] + [True] * (len(part) - 1))
        else:
            flags.extend([False] * len(part))
    return flags


def expected_subscript_flags(text: str, all_sample_names: list[str] | None = None) -> list[bool]:
    """Return per-character boolean subscript mask for a sample/card label string.

    Guarantees len(flags) == len(text).
    - Chemical formulas get stoichiometric numbers marked True.
    - Card numbers (PDF#71-2194, JCPDS 71-2194, etc.), temperatures, and sample
      series indices are guaranteed False.
    """
    norm = text.replace("\xa0", " ").replace("\u2212", "-").translate(UNICODE_SUB_MAP)
    series_prefixes = detect_series_prefixes(all_sample_names)
    flags = [False] * len(norm)

    # First, mark protected card-number spans so nothing inside them is ever subscripted
    protected = [False] * len(norm)
    for m in re.finditer(
        r"(?:PDF|JCPDS|ICDD|COD|ICSD)\s*(?:No\.?\s*)?[#:\-]?\s*\d[\d-]*|\b\d{2}-\d{3,4}(?:-\d{4})?\b",
        norm,
        re.IGNORECASE,
    ):
        for k in range(m.start(), m.end()):
            protected[k] = True

    # Tokenize by whitespace and composite delimiters (/ @ + ; : % _),
    # splitting on commas ONLY outside parentheses so Cu2ZnSn(S,Se)4 stays intact!
    token_spans: list[tuple[int, int]] = []
    p_depth = 0
    cur_start: int | None = None
    for idx_c, ch_c in enumerate(norm):
        if ch_c in "([":
            if cur_start is None:
                cur_start = idx_c
            p_depth += 1
        elif ch_c in ")]":
            if cur_start is None:
                cur_start = idx_c
            p_depth = max(0, p_depth - 1)
        elif ch_c.isspace() or ch_c in "/@+;: %_" or (ch_c == "," and p_depth == 0):
            if cur_start is not None:
                token_spans.append((cur_start, idx_c))
                cur_start = None
        else:
            if cur_start is None:
                cur_start = idx_c
    if cur_start is not None:
        token_spans.append((cur_start, len(norm)))

    for start, end in token_spans:
        if all(protected[k] for k in range(start, end)):
            continue
        tok = norm[start:end]
        # If part of the token overlaps a protected card span (e.g. In2O3-PDF#71-2194),
        # only classify the unprotected prefix/sub-segments.
        if any(protected[k] for k in range(start, end)):
            sub_start = start
            while sub_start < end:
                if protected[sub_start]:
                    sub_start += 1
                    continue
                sub_end = sub_start
                while sub_end < end and not protected[sub_end]:
                    sub_end += 1
                seg_str = norm[sub_start:sub_end].strip("-")
                if seg_str:
                    off = norm[sub_start:sub_end].find(seg_str)
                    sub_mask = _classify_hyphen_token(seg_str, series_prefixes)
                    for k_i, val in enumerate(sub_mask):
                        flags[sub_start + off + k_i] = val
                sub_start = sub_end
            continue
        # Strip outer wrapping parens if not followed by stoichiometry, e.g. "(In2O3)"
        l_strip = 0
        r_strip = 0
        while l_strip < len(tok) and tok[l_strip] == "(" and tok.endswith(")"):
            depth = 0
            closes_at_end = True
            for ci, ch in enumerate(tok[l_strip:]):
                if ch == "(":
                    depth += 1
                elif ch == ")":
                    depth -= 1
                    if depth == 0 and ci < len(tok[l_strip:]) - 1:
                        closes_at_end = False
                        break
            if closes_at_end and depth == 0:
                l_strip += 1
                r_strip += 1
                tok = tok[:-1]
            else:
                break
        inner = norm[start + l_strip:end - r_strip]
        # Handle trailing non-formula parenthetical stuck onto formula, e.g. Co9S8(400°C)
        m_tail_p = re.match(r"^(.+?)(\([^()]+\))$", inner)
        if m_tail_p and _parse_single_formula_piece(inner, series_prefixes) is None:
            head_mask = _classify_hyphen_token(m_tail_p.group(1), series_prefixes)
            tail_inner = m_tail_p.group(2)[1:-1]
            tail_mask = _classify_hyphen_token(tail_inner, series_prefixes)
            sub_mask = head_mask + [False] + tail_mask + [False]
        else:
            sub_mask = _classify_hyphen_token(inner, series_prefixes)
        for offset, val in enumerate(sub_mask):
            flags[start + l_strip + offset] = val

    return flags


def format_formula_display(text: str, flags: list[bool]) -> str:
    """Human-readable representation for issues.json (e.g., In₂O₃ PDF#71-2194)."""
    ascii_to_sub = str.maketrans("0123456789", "₀₁₂₃₄₅₆₇₈₉")
    out = []
    for ch, is_sub in zip(text, flags):
        if is_sub and ch in "0123456789":
            out.append(ch.translate(ascii_to_sub))
        else:
            out.append(ch)
    return "".join(out)


def extract_group_text_info(g_el, pt_per_unit: float = 1.0) -> dict | None:
    """Extract logical text, per-char subscript flags, font sizes, color, anchor, and transform."""
    eid = g_el.attrib.get("id", "")
    texts = [el for el in g_el.iter() if local_tag(el.tag) == "text"]
    if not texts:
        return None
    text_el = texts[0]

    # Build ancestor chain from g_el down to text_el
    chain = []
    cur = text_el
    while cur is not None:
        chain.append(cur)
        if cur is g_el:
            break
        cur = cur.getparent()
    chain.reverse()

    # Compose transform matrix inside g_el (from g_el to text_el)
    mat = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)
    rotation_deg = 0.0
    has_mathtext_wrapper = len(chain) > 2
    for node in chain:
        tr = node.attrib.get("transform", "")
        if tr:
            m_rot = re.search(r"rotate\s*\(\s*([-+]?(?:\d+\.?\d*|\.\d+))", tr)
            if m_rot:
                rotation_deg = float(m_rot.group(1))
            mat_step = parse_transform_matrix(tr)
            # multiply
            a1, b1, c1, d1, e1, f1 = mat
            a2, b2, c2, d2, e2, f2 = mat_step
            mat = (
                a1 * a2 + c1 * b2,
                b1 * a2 + d1 * b2,
                a1 * c2 + c1 * d2,
                b1 * c2 + d1 * d2,
                a1 * e2 + c1 * f2 + e1,
                b1 * e2 + d1 * f2 + f1,
            )

    scale_y = matrix_scale_y(mat)
    eff_pt_per_unit = pt_per_unit * (scale_y if scale_y > 1e-6 else 1.0)

    def inherit_prop(node, prop: str) -> str | None:
        p = node
        while p is not None:
            v = get_style_prop(p, prop)
            if v is not None and v.strip().lower() != "inherit":
                return v.strip()
            if p is g_el:
                break
            p = p.getparent()
        return None

    base_fs_str = inherit_prop(text_el, "font-size")
    base_fs_pt = parse_css_length(base_fs_str, eff_pt_per_unit)
    font_family_raw = inherit_prop(text_el, "font-family") or "Arial"
    font_family = font_family_raw.strip().strip("'\"")
    font_weight = inherit_prop(text_el, "font-weight")
    font_style = inherit_prop(text_el, "font-style")
    text_anchor = inherit_prop(text_el, "text-anchor") or "start"
    fill_raw = inherit_prop(text_el, "fill")

    def _first_float(val: str | None, default: float = 0.0) -> float:
        if not val:
            return default
        m_f = re.search(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?", val)
        return float(m_f.group(0)) if m_f else default

    # Collect text runs with coordinates and font sizes
    tspans = [c for c in text_el if local_tag(c.tag) == "tspan"]
    explicit_pos_tspans = bool(tspans) and all("x" in ts.attrib for ts in tspans) and not (text_el.text and text_el.text.strip())

    char_records: list[dict] = []

    if explicit_pos_tspans:
        # Matplotlib mathtext or our explicit-position <tspan x="..." y="...">!
        # Sort tspans by x (reading order) so Matplotlib's out-of-order subscripts are reordered accurately.
        span_entries = []
        for idx, ts in enumerate(tspans):
            t_txt = "".join(ts.itertext())
            if not t_txt:
                continue
            sx = _first_float(ts.attrib.get("x"), 0.0)
            sy = _first_float(ts.attrib.get("y", text_el.attrib.get("y")), 0.0)
            wx, wy = apply_matrix(mat, sx, sy)
            fs_s = get_style_prop(ts, "font-size") or base_fs_str
            fs_pt = parse_css_length(fs_s, eff_pt_per_unit, base_fs_pt or 7.0) or base_fs_pt or 7.0
            ts_fill = get_style_prop(ts, "fill") or fill_raw
            bs = (get_style_prop(ts, "baseline-shift") or "").lower()
            span_entries.append({
                "idx": idx,
                "text": t_txt,
                "lx": sx,
                "ly": sy,
                "wx": wx,
                "wy": wy,
                "fs_pt": fs_pt,
                "fill": ts_fill,
                "bs": bs,
            })
        # Sort by local x (handles rotated text too because local x is reading direction)
        span_entries.sort(key=lambda r: (r["lx"], r["idx"]))
        if span_entries and not fill_raw:
            fill_raw = span_entries[0]["fill"]
        if span_entries:
            # Determine normal baseline y and normal font size (max font size among spans)
            max_fs = max(r["fs_pt"] for r in span_entries)
            normal_ys = [r["ly"] for r in span_entries if r["fs_pt"] >= max_fs * 0.92]
            base_ly = sorted(normal_ys)[len(normal_ys) // 2] if normal_ys else span_entries[0]["ly"]
            for r in span_entries:
                is_sub = (
                    (r["fs_pt"] < max_fs * 0.85 and r["ly"] > base_ly + 0.25)
                    or r["bs"] == "sub"
                    or (r["ly"] > base_ly + 0.45 and r["fs_pt"] <= max_fs * 0.9)
                )
                is_sup = (
                    (r["fs_pt"] < max_fs * 0.85 and r["ly"] < base_ly - 0.25)
                    or r["bs"] == "super"
                    or (r["ly"] < base_ly - 0.45 and r["fs_pt"] <= max_fs * 0.9)
                )
                for ch in r["text"]:
                    ch_sub = is_sub or (ch in UNICODE_SUB_CHARS)
                    char_records.append({
                        "ch": ch.translate(UNICODE_SUB_MAP),
                        "is_sub": ch_sub,
                        "is_sup": is_sup and not ch_sub,
                        "fs_pt": r["fs_pt"],
                        "ly": r["ly"],
                    })
        # Anchor coords for explicit-pos text
        if has_mathtext_wrapper:
            ax, ay = apply_matrix(mat, 0.0, base_ly if span_entries else 0.0)
        else:
            tx = _first_float(text_el.attrib.get("x"), span_entries[0]["lx"] if span_entries else 0.0)
            ty = _first_float(text_el.attrib.get("y"), base_ly if span_entries else 0.0)
            ax, ay = apply_matrix(mat, tx, ty)
    else:
        # Standard <text> (possibly with relative dy / baseline-shift <tspan>s)
        tx = _first_float(text_el.attrib.get("x"), 0.0)
        ty = _first_float(text_el.attrib.get("y"), 0.0)
        ax, ay = apply_matrix(mat, tx, ty)
        cur_dy = 0.0
        cur_base_fs = base_fs_pt or 7.0

        def add_chunk(chunk_text: str, fs_pt: float, dy_val: float, bs_val: str):
            for ch in chunk_text:
                is_sub = (
                    ch in UNICODE_SUB_CHARS
                    or bs_val == "sub"
                    or (dy_val > 0.35)
                    or (fs_pt < cur_base_fs * 0.82 and dy_val > 0.1)
                )
                is_sup = (
                    bs_val == "super"
                    or (dy_val < -0.35 and fs_pt < cur_base_fs * 0.9)
                    or (fs_pt < cur_base_fs * 0.82 and dy_val < -0.1)
                )
                char_records.append({
                    "ch": ch.translate(UNICODE_SUB_MAP),
                    "is_sub": is_sub,
                    "is_sup": is_sup and not is_sub,
                    "fs_pt": fs_pt,
                    "ly": ty + dy_val,
                })

        if text_el.text:
            add_chunk(text_el.text, cur_base_fs, 0.0, "")
        for child in text_el:
            if local_tag(child.tag) == "tspan":
                dy_attr = child.attrib.get("dy")
                if dy_attr is not None:
                    dy_len = parse_css_length(dy_attr, eff_pt_per_unit, cur_base_fs)
                    if dy_len is not None:
                        cur_dy += dy_len
                if "y" in child.attrib:
                    cur_dy = _first_float(child.attrib.get("y"), ty) - ty
                fs_s = get_style_prop(child, "font-size")
                fs_pt = parse_css_length(fs_s, eff_pt_per_unit, cur_base_fs) if fs_s else cur_base_fs
                bs = (get_style_prop(child, "baseline-shift") or "").lower()
                c_txt = "".join(child.itertext())
                if c_txt:
                    add_chunk(c_txt, fs_pt, cur_dy, bs)
            if child.tail:
                # tail returns to parent <text> style, keeping cumulative dy per SVG spec
                add_chunk(child.tail, cur_base_fs, cur_dy, "")

    raw_text = "".join(r["ch"] for r in char_records)
    # Strip leading/trailing whitespace records consistently
    while char_records and char_records[0]["ch"] in (" ", "\t", "\n", "\r", "\xa0"):
        char_records.pop(0)
    while char_records and char_records[-1]["ch"] in (" ", "\t", "\n", "\r", "\xa0"):
        char_records.pop()

    # Collapse spaces in char_records identically to normalize_plain_text
    norm_records: list[dict] = []
    prev_space = False
    for r in char_records:
        ch = " " if r["ch"] in ("\xa0", "\u2009", "\u202f", "\t", "\n", "\r") else r["ch"]
        if ch in ("\u2212", "\u2013"):
            ch = "-"
        elif ch in ("\u22c5", "\u2022"):
            ch = "·"
        if ch == " ":
            if prev_space:
                continue
            prev_space = True
        else:
            prev_space = False
        nr = dict(r)
        nr["ch"] = ch
        norm_records.append(nr)

    norm_text = "".join(r["ch"] for r in norm_records)
    sub_flags = [r["is_sub"] for r in norm_records]
    non_sub_sizes = [
        r["fs_pt"] for r in norm_records
        if not r["is_sub"] and not r.get("is_sup") and r["ch"].strip()
    ]
    if not non_sub_sizes:
        non_sub_sizes = [base_fs_pt or 7.0]
    non_sub_sizes_sorted = sorted(non_sub_sizes)
    modal_base_fs = non_sub_sizes_sorted[len(non_sub_sizes_sorted) // 2]

    # Infer logical alignment for mathtext wrappers (Matplotlib converts all anchors to translate+start)
    if has_mathtext_wrapper or explicit_pos_tspans:
        if eid.startswith("name-"):
            logical_anchor = "end"
        elif eid.startswith(("plabel-", "xtick-", "xlabel-", "ylabel-")):
            logical_anchor = "middle"
        else:
            logical_anchor = "start"
    else:
        logical_anchor = text_anchor

    return {
        "id": eid,
        "g_el": g_el,
        "text_el": text_el,
        "raw_text": raw_text,
        "text": norm_text,
        "sub_flags": sub_flags,
        "char_records": norm_records,
        "base_font_size_pt": modal_base_fs,
        "non_sub_sizes_pt": non_sub_sizes,
        "font_family": font_family,
        "font_weight": font_weight,
        "font_style": font_style,
        "text_anchor": text_anchor,
        "logical_anchor": logical_anchor,
        "fill": fill_raw,
        "anchor_x": ax,
        "anchor_y": ay,
        "rotation_deg": rotation_deg,
        "has_mathtext_wrapper": has_mathtext_wrapper,
        "explicit_pos_tspans": explicit_pos_tspans,
    }


def _group_runs(text: str, sub_flags: list[bool]) -> list[tuple[str, bool]]:
    runs: list[tuple[str, bool]] = []
    for ch, is_sub in zip(text, sub_flags):
        if runs and runs[-1][1] == is_sub:
            runs[-1] = (runs[-1][0] + ch, is_sub)
        else:
            runs.append((ch, is_sub))
    return runs


def rewrite_group_text(
    g_el,
    expected_text: str,
    sub_flags: list[bool],
    font_size_pt: float,
    font_family: str,
    fill: str | None,
    anchor_x: float,
    anchor_y: float,
    anchor: str,
    rotation_deg: float,
    width_measurer,
    font_weight: str | None = None,
    font_style: str | None = None,
) -> None:
    """Replace the text content inside <g id="..."> cleanly, preserving g_el's id.

    - Without subscripts: writes a clean single Matplotlib-style <text>.
    - With subscripts: writes reading-order <tspan x="..." y="..."> with exact
      PyMuPDF-measured advance widths so start/middle/end alignment and PNG
      rendering are pixel-perfect.
    """
    # Clear existing children inside g_el (keep g_el itself and its id!)
    for child in list(g_el):
        g_el.remove(child)
    g_el.text = "\n    "

    fill_norm = None
    if fill and fill.strip().lower() not in ("", "none", "#000", "#000000", "black"):
        fill_norm = fill.strip()

    extra_font_style: list[str] = []
    if font_weight and font_weight.strip().lower() not in ("normal", "400", ""):
        extra_font_style.append(f"font-weight: {font_weight.strip()}")
    if font_style and font_style.strip().lower() not in ("normal", ""):
        extra_font_style.append(f"font-style: {font_style.strip()}")

    fs_str = f"{font_size_pt:g}px"
    has_sub = any(sub_flags)

    if not has_sub:
        style_parts = extra_font_style + [
            f"font-size: {fs_str}",
            f"font-family: '{font_family}'",
            f"text-anchor: {anchor}",
        ]
        if fill_norm:
            style_parts.append(f"fill: {fill_norm}")
        t_el = etree.SubElement(g_el, SVG_PREFIX + "text")
        t_el.set("style", "; ".join(style_parts))
        t_el.set("x", f"{anchor_x:.6f}".rstrip("0").rstrip(".") or "0")
        t_el.set("y", f"{anchor_y:.6f}".rstrip("0").rstrip(".") or "0")
        rot_str = f"{rotation_deg:g}" if abs(rotation_deg) > 1e-6 else "-0"
        t_el.set(
            "transform",
            f"rotate({rot_str} {t_el.attrib['x']} {t_el.attrib['y']})",
        )
        t_el.text = expected_text
        t_el.tail = "\n   "
        return

    # Subscripted text: build reading-order <tspan x="..." y="..."> with exact advances
    runs = _group_runs(expected_text, sub_flags)
    sub_fs = round(font_size_pt * 0.7, 2)
    sub_dy = round(font_size_pt * 0.16, 3)

    queries = [(r_txt, font_family, sub_fs if is_sub else font_size_pt) for r_txt, is_sub in runs]
    widths = width_measurer.measure_many(queries)
    total_w = sum(widths)

    if anchor == "end":
        x_left = anchor_x - total_w
    elif anchor == "middle":
        x_left = anchor_x - 0.5 * total_w
    else:
        x_left = anchor_x

    style_parts = extra_font_style + [
        f"font-size: {fs_str}",
        f"font-family: '{font_family}'",
        "text-anchor: start",
    ]
    if fill_norm:
        style_parts.append(f"fill: {fill_norm}")

    t_el = etree.SubElement(g_el, SVG_PREFIX + "text")
    t_el.set("style", "; ".join(style_parts))
    t_el.set("x", f"{x_left:.6f}".rstrip("0").rstrip(".") or "0")
    t_el.set("y", f"{anchor_y:.6f}".rstrip("0").rstrip(".") or "0")
    if abs(rotation_deg) > 1e-6:
        t_el.set("transform", f"rotate({rotation_deg:g} {anchor_x:.6f} {anchor_y:.6f})")

    cx = x_left
    for (r_txt, is_sub), w in zip(runs, widths):
        r_fs = sub_fs if is_sub else font_size_pt
        cy = anchor_y + sub_dy if is_sub else anchor_y
        ts_style = extra_font_style + [f"font-size: {r_fs:g}px", f"font-family: '{font_family}'"]
        if fill_norm:
            ts_style.append(f"fill: {fill_norm}")
        ts = etree.SubElement(t_el, SVG_PREFIX + "tspan")
        ts.set("x", f"{cx:.6f}".rstrip("0").rstrip(".") or "0")
        ts.set("y", f"{cy:.6f}".rstrip("0").rstrip(".") or "0")
        ts.set("style", "; ".join(ts_style))
        if r_txt.startswith(" ") or r_txt.endswith(" "):
            ts.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
        ts.text = r_txt
        cx += w
    t_el.tail = "\n   "


def shift_group_position(g_el, dx: float, dy: float) -> None:
    """Shift a text <g> cleanly by (dx, dy) in root SVG coordinates, preserving rotation pivots."""
    if abs(dx) < 1e-6 and abs(dy) < 1e-6:
        return

    # Check if there is an inner mathtext wrapper <g transform="translate(...)">
    inner_gs = [c for c in g_el if local_tag(c.tag) == "g"]
    if inner_gs and "transform" in inner_gs[0].attrib and "translate" in inner_gs[0].attrib["transform"]:
        tr = inner_gs[0].attrib["transform"]

        def repl_trans(m):
            nums = [float(x) for x in re.findall(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?", m.group(1))]
            tx = (nums[0] if nums else 0.0) + dx
            ty = (nums[1] if len(nums) > 1 else 0.0) + dy
            return f"translate({tx:.6f} {ty:.6f})"

        new_tr = re.sub(r"translate\s*\(([^)]*)\)", repl_trans, tr, count=1)
        inner_gs[0].set("transform", new_tr)
        return

    def _fmt(v: float) -> str:
        s = f"{v:.6f}".rstrip("0").rstrip(".")
        return s if s and s != "-0" else "0"

    for el in g_el.iter():
        tag = local_tag(el.tag)
        if tag == "text":
            if "x" in el.attrib:
                el.set("x", _fmt(float(el.attrib["x"]) + dx))
            if "y" in el.attrib:
                el.set("y", _fmt(float(el.attrib["y"]) + dy))
            if "transform" in el.attrib:
                tr = el.attrib["transform"]
                m_rot = re.match(
                    r"^\s*rotate\s*\(\s*([-+]?(?:\d+\.?\d*|\.\d+))\s+([-+]?(?:\d+\.?\d*|\.\d+))\s+([-+]?(?:\d+\.?\d*|\.\d+))\s*\)\s*$",
                    tr,
                )
                if m_rot:
                    ang_s = m_rot.group(1)
                    cx = float(m_rot.group(2)) + dx
                    cy = float(m_rot.group(3)) + dy
                    el.set("transform", f"rotate({ang_s} {_fmt(cx)} {_fmt(cy)})")
                elif "translate" in tr:
                    def repl_t(m):
                        nums = [float(x) for x in re.findall(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?", m.group(1))]
                        tx = (nums[0] if nums else 0.0) + dx
                        ty = (nums[1] if len(nums) > 1 else 0.0) + dy
                        return f"translate({_fmt(tx)} {_fmt(ty)})"
                    el.set("transform", re.sub(r"translate\s*\(([^)]*)\)", repl_t, tr, count=1))
        elif tag == "tspan":
            if "x" in el.attrib:
                el.set("x", _fmt(float(el.attrib["x"]) + dx))
            if "y" in el.attrib:
                el.set("y", _fmt(float(el.attrib["y"]) + dy))
