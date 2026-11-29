#!/usr/bin/env python3
"""Stage 3: Domain terminology mining, case-glossary merge, and glossary locking.

Mines acronym-definition pairs, multi-word technical terms, and chemical/method symbols
across all document sections (Title, Abstract, Body, Captions, Table Headers, Conclusions),
merges any case/user-provided glossary with mandatory priority, and locks finalized
translations into glossary_locked.json for deterministic enforcement.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from common import read_json, read_text, utc_now_iso, write_json, write_text

EN_STOPWORDS: Set[str] = {
    "a", "an", "the", "and", "or", "but", "if", "then", "else", "when", "while", "where",
    "of", "in", "on", "at", "to", "for", "from", "by", "with", "about", "as", "into",
    "like", "through", "after", "over", "between", "out", "against", "during", "without",
    "before", "under", "around", "among", "within", "across", "along", "upon", "per",
    "is", "are", "was", "were", "be", "been", "being", "have", "has", "had", "do", "does",
    "did", "will", "would", "shall", "should", "can", "could", "may", "might", "must",
    "this", "that", "these", "those", "it", "its", "they", "their", "them", "we", "our",
    "us", "he", "she", "his", "her", "which", "who", "whom", "whose", "what", "such",
    "not", "no", "nor", "only", "also", "very", "more", "most", "much", "many", "some",
    "any", "each", "every", "both", "either", "neither", "all", "other", "another", "same",
    "different", "various", "several", "few", "little", "less", "least", "high", "higher",
    "highest", "low", "lower", "lowest", "large", "larger", "small", "smaller", "great",
    "good", "better", "best", "new", "first", "second", "third", "last", "next", "previous",
    "however", "therefore", "thus", "hence", "although", "though", "whereas", "unlike",
    "because", "since", "due", "owing", "using", "used", "use", "based", "shown", "show",
    "shows", "showed", "found", "find", "observed", "observe", "measured", "measure",
    "obtained", "obtain", "reported", "report", "performed", "perform", "conducted",
    "carried", "investigated", "investigate", "studied", "study", "studies", "paper",
    "work", "works", "result", "results", "data", "value", "values", "level", "levels",
    "figure", "fig", "figs", "table", "tab", "equation", "eq", "section", "page", "ref",
    "et", "al", "respectively", "compared", "compare", "comparison", "significant",
    "significantly", "further", "furthermore", "moreover", "addition", "additionally",
    "indicating", "indicated", "indicate", "indicates", "suggesting", "suggested",
    "suggest", "suggests", "confirm", "confirmed", "confirms", "demonstrate", "demonstrated",
    "demonstrates", "exhibit", "exhibited", "exhibits", "exhibiting", "display", "displayed",
    "reveal", "revealed", "reveals", "achieve", "achieved", "achieves", "reach", "reached",
    "increase", "increased", "increases", "increasing", "decrease", "decreased", "decreases",
    "remain", "remained", "remains", "remaining", "well", "still", "even", "just", "here",
    "there", "than", "via", "towards", "toward", "above", "below", "total", "average",
    "mean", "number", "amount", "time", "times", "rate", "rates", "effect", "effects",
    "change", "changes", "process", "processes", "method", "methods", "system", "systems",
    "sample", "samples", "condition", "conditions", "case", "cases", "group", "groups",
    "part", "parts", "order", "range", "type", "types", "form", "forms", "state", "states",
    "present", "current", "recent", "previous", "further", "possible", "likely", "potential",
    "important", "main", "major", "minor", "key", "overall", "general", "specific", "particular",
    "similar", "consistent", "corresponding", "related", "associated", "negligible", "minor",
}

_ACRONYM_DEF_RE = re.compile(
    r"([A-Za-z][A-Za-z0-9\-/]*(?:\s+[A-Za-z][A-Za-z0-9\-/]*){1,6})\s*\(([A-Za-z0-9][A-Za-z0-9\-/]{1,10})\)"
)
_ZH_ACRONYM_DEF_RE = re.compile(
    r"([\u4e00-\u9fff]{2,12})\s*[（\(]([A-Za-z][A-Za-z0-9\-/]{1,10})[）\)]"
)
_CODE_TOKEN_RE = re.compile(
    r"(?<![A-Za-z0-9])([A-Z]{2,6}\d*|[a-z]\-[A-Z][a-z]?\d+[A-Za-z0-9]*|(?:[A-Z][a-z]?\d+){1,4}(?:/[A-Z][a-z]?\d*)*)(?![A-Za-z0-9])"
)


def normalize_term_key(term: str) -> str:
    return re.sub(r"\s+", " ", term.strip()).lower()


def term_matches_text(term: str, text: str) -> bool:
    """Case-insensitive boundary-safe match for Latin terms, exact substring for CJK."""
    t = term.strip()
    if not t or not text:
        return False
    if re.search(r"[\u4e00-\u9fff]", t):
        return t in text
    # Escape and enforce non-alphanumeric boundaries on both sides
    escaped = re.escape(t)
    # Allow optional plural 's' for multi-word or >=4-char English phrases
    plural_opt = r"s?" if (len(t) >= 4 and not t.isupper() and re.search(r"[a-z]$", t)) else ""
    pat = rf"(?<![A-Za-z0-9]){escaped}{plural_opt}(?![A-Za-z0-9])"
    return bool(re.search(pat, text, re.IGNORECASE))


def _trim_phrase_for_acronym(phrase: str, acronym: str) -> Optional[str]:
    """Align the leading words of an acronym definition to the acronym initials."""
    words = phrase.strip().split()
    acr_letters = [c.lower() for c in acronym if c.isalpha()]
    if len(acr_letters) < 2 or not words:
        return None

    # Try matching suffix of `words` whose initials match acronym letters
    best: Optional[str] = None
    for start in range(len(words)):
        sub = words[start:]
        if not sub or sub[0].lower() in EN_STOPWORDS:
            continue
        # Extract initials from hyphen-split subwords
        initials: List[str] = []
        for w in sub:
            for part in re.split(r"[\-/]+", w):
                if part and part[0].isalpha():
                    initials.append(part[0].lower())
        if len(initials) >= len(acr_letters):
            # Check subsequence match starting at sub[0]
            if initials[0] == acr_letters[0]:
                it = iter(initials)
                if all(ch in it for ch in acr_letters):
                    candidate = " ".join(sub)
                    if best is None or len(candidate) < len(best):
                        best = candidate
    if best:
        return best

    # Fallback: if acronym contains digits (chemical/material code like g-C3N4), trim leading stopwords
    if any(c.isdigit() for c in acronym):
        while words and words[0].lower() in EN_STOPWORDS:
            words.pop(0)
        if 2 <= len(words) <= 5:
            return " ".join(words)
    return None


def mine_candidates(units: List[Dict[str, Any]], max_candidates: int = 80) -> List[Dict[str, Any]]:
    """Mine domain terms, acronym-definition pairs, and recurring technical phrases from units."""
    in_scope = [u for u in units if u.get("in_scope", True) and u.get("unit_type") not in ("reference", "image_only")]

    acronym_pairs: Dict[str, Dict[str, Any]] = {}
    ngram_counts: Counter = Counter()
    ngram_display: Dict[str, str] = {}
    code_counts: Counter = Counter()

    for u in in_scope:
        txt = u.get("source_text", "")
        if not txt:
            continue

        # 1. English Acronym definitions: "Photocatalytic Hydrogen Evolution (PHE)"
        for m in _ACRONYM_DEF_RE.finditer(txt):
            raw_phrase, acr = m.group(1), m.group(2)
            # Exclude figure/equation/year/unit tags
            if re.match(r"^(?:19|20)\d{2}[a-z]?$", acr) or acr.lower() in ("fig", "eq", "tab", "ref", "et", "al", "vs", "eg", "ie", "sd", "se", "ci", "hr", "min", "sec", "wt", "vol", "nm", "um", "mm", "cm", "ml", "mg", "kg", "ev", "pa"):
                continue
            if not any(c.isupper() for c in acr):
                continue
            aligned = _trim_phrase_for_acronym(raw_phrase, acr)
            if aligned:
                k = normalize_term_key(aligned)
                if k not in acronym_pairs:
                    acronym_pairs[k] = {
                        "source_term": aligned,
                        "aliases": [acr],
                        "category": "acronym_definition",
                        "do_not_translate": False,
                    }
                elif acr not in acronym_pairs[k]["aliases"]:
                    acronym_pairs[k]["aliases"].append(acr)

        # 2. Chinese Acronym definitions: "光催化析氢（PHE）"
        for m in _ZH_ACRONYM_DEF_RE.finditer(txt):
            zh_phrase, acr = m.group(1), m.group(2)
            k = normalize_term_key(zh_phrase)
            if k not in acronym_pairs:
                acronym_pairs[k] = {
                    "source_term": zh_phrase,
                    "aliases": [acr],
                    "category": "acronym_definition",
                    "do_not_translate": False,
                }

        # 3. English multi-word technical n-grams (2-3 words)
        tokens = re.findall(r"[A-Za-z][A-Za-z0-9\-/]*", txt)
        for n in (3, 2):
            for i in range(len(tokens) - n + 1):
                span = tokens[i : i + n]
                lows = [w.lower() for w in span]
                if lows[0] in EN_STOPWORDS or lows[-1] in EN_STOPWORDS:
                    continue
                if all(w in EN_STOPWORDS for w in lows):
                    continue
                if any(len(w) <= 1 for w in lows):
                    continue
                if any(re.match(r"^\d+$", w) for w in lows):
                    continue
                # Require at least one substantial technical word (>= 5 chars or hyphenated/uppercase)
                if not any(len(w) >= 5 or "-" in w or any(c.isupper() for c in w[1:]) for w in span):
                    continue
                phrase = " ".join(span)
                k = normalize_term_key(phrase)
                ngram_counts[k] += 1
                if k not in ngram_display or (phrase.islower() and not ngram_display[k].islower()):
                    ngram_display[k] = phrase

        # 4. Chemical formulas & recurring uppercase acronyms
        for m in _CODE_TOKEN_RE.finditer(txt):
            tok = m.group(1)
            if tok in ("II", "III", "IV", "VI", "VII", "FIG", "TAB", "EQ", "REF", "USA", "DOI", "URL", "PDF", "ANOVA"):
                continue
            code_counts[tok] += 1

    # Assemble deduplicated candidates
    candidates: Dict[str, Dict[str, Any]] = {}

    for k, entry in acronym_pairs.items():
        candidates[k] = {
            "source_term": entry["source_term"],
            "aliases": entry["aliases"],
            "target_term": "",
            "target_aliases": [],
            "category": entry["category"],
            "origin": "auto_mined",
            "locked": False,
            "do_not_translate": entry["do_not_translate"],
            "notes": "Acronym-definition pair mined from source; confirm unified target translation before body translation.",
        }

    # Add multi-word n-grams occurring >= 2 times (not already covered by an acronym pair)
    existing_keys = list(candidates.keys())
    sorted_ngrams = sorted(ngram_counts.items(), key=lambda kv: (-kv[1], -len(kv[0])))
    for k, cnt in sorted_ngrams:
        if cnt < 2:
            continue
        if k in candidates:
            continue
        # Skip if strictly subsumed by an already accepted longer phrase with same/similar frequency
        subsumed = False
        for ek in list(candidates.keys()):
            if k in ek and k != ek:
                if ngram_counts.get(ek, cnt) >= cnt * 0.7 or ek in acronym_pairs:
                    subsumed = True
                    break
        if subsumed:
            continue
        candidates[k] = {
            "source_term": ngram_display[k],
            "aliases": [],
            "target_term": "",
            "target_aliases": [],
            "category": "technical_phrase",
            "origin": "auto_mined",
            "locked": False,
            "do_not_translate": False,
            "notes": "",
        }
        if len(candidates) >= max_candidates:
            break

    # Add standalone chemical formulas / codes appearing >= 2 times and not already aliases
    known_aliases = {normalize_term_key(a) for e in candidates.values() for a in e.get("aliases", [])}
    for tok, cnt in code_counts.most_common():
        if cnt < 2:
            continue
        tk = normalize_term_key(tok)
        if tk in candidates or tk in known_aliases:
            continue
        is_chem = bool(re.search(r"[A-Za-z]\d", tok))
        candidates[tk] = {
            "source_term": tok,
            "aliases": [],
            "target_term": tok if is_chem else "",
            "target_aliases": [],
            "category": "chemical_or_symbol" if is_chem else "acronym",
            "origin": "auto_mined",
            "locked": False,
            "do_not_translate": is_chem,
            "notes": "Chemical formula / symbol (typically preserved verbatim)." if is_chem else "Recurring acronym.",
        }
        if len(candidates) >= max_candidates:
            break

    return list(candidates.values())


def load_external_glossary_file(path: Path) -> List[Dict[str, Any]]:
    """Load user/case glossary from JSON, CSV, TSV, or Markdown/TXT."""
    suffix = path.suffix.lower()
    entries: List[Dict[str, Any]] = []
    origin = f"case_file:{path.name}"

    if suffix == ".json":
        data = read_json(path)
        if isinstance(data, dict):
            if isinstance(data.get("entries"), list):
                raw_list = data["entries"]
            elif isinstance(data.get("terms"), list):
                raw_list = data["terms"]
            elif isinstance(data.get("glossary"), list):
                raw_list = data["glossary"]
            elif isinstance(data.get("glossary"), dict):
                raw_list = [{"source_term": k, "target_term": v} for k, v in data["glossary"].items()]
            else:
                raw_list = [{"source_term": k, "target_term": v} for k, v in data.items() if isinstance(v, (str, dict))]
        elif isinstance(data, list):
            raw_list = data
        else:
            raw_list = []

        for item in raw_list:
            if isinstance(item, dict):
                src = str(item.get("source_term") or item.get("source") or item.get("term") or item.get("en") or "").strip()
                tgt_val = item.get("target_term") if "target_term" in item else (item.get("target") or item.get("translation") or item.get("zh") or "")
                tgt = str(tgt_val).strip() if isinstance(tgt_val, str) else ""
                if src:
                    entries.append({
                        "source_term": src,
                        "aliases": [str(a).strip() for a in (item.get("aliases") or []) if str(a).strip()],
                        "target_term": tgt,
                        "target_aliases": [str(a).strip() for a in (item.get("target_aliases") or []) if str(a).strip()],
                        "do_not_translate": bool(item.get("do_not_translate", False)),
                        "locked": bool(item.get("locked", True)),
                        "notes": str(item.get("notes", "")),
                        "origin": str(item.get("origin") or origin),
                    })

    elif suffix in (".csv", ".tsv"):
        delim = "\t" if suffix == ".tsv" else ","
        text = read_text(path)
        reader = csv.DictReader(text.splitlines(), delimiter=delim)
        if reader.fieldnames:
            for row in reader:
                norm_row = {str(k).strip().lower(): (v or "").strip() for k, v in row.items() if k}
                src = (
                    norm_row.get("source_term") or norm_row.get("source") or norm_row.get("term")
                    or norm_row.get("en") or norm_row.get("原文") or norm_row.get("术语") or ""
                )
                tgt = (
                    norm_row.get("target_term") or norm_row.get("target") or norm_row.get("translation")
                    or norm_row.get("zh") or norm_row.get("译文") or norm_row.get("目标术语") or ""
                )
                aliases_raw = norm_row.get("aliases", "")
                aliases = [a.strip() for a in re.split(r"[;,|]", aliases_raw) if a.strip()]
                if src:
                    entries.append({
                        "source_term": src,
                        "aliases": aliases,
                        "target_term": tgt,
                        "target_aliases": [],
                        "do_not_translate": norm_row.get("do_not_translate", "").lower() in ("true", "1", "yes"),
                        "locked": True,
                        "notes": norm_row.get("notes", ""),
                        "origin": origin,
                    })

    else:
        # Markdown table or key: value lines
        for line in read_text(path).splitlines():
            s = line.strip()
            if not s or s.startswith("#"):
                continue
            if s.startswith("|") and s.endswith("|"):
                cells = [c.strip() for c in s.strip("|").split("|")]
                if len(cells) >= 2 and not re.match(r"^[:\-\s]+$", cells[0]):
                    if cells[0].lower() in ("source", "source_term", "term", "原文", "术语"):
                        continue
                    entries.append({
                        "source_term": cells[0],
                        "aliases": [],
                        "target_term": cells[1],
                        "target_aliases": [],
                        "do_not_translate": False,
                        "locked": True,
                        "notes": cells[2] if len(cells) >= 3 else "",
                        "origin": origin,
                    })
            else:
                m = re.match(r"^[\-\*•]?\s*([^=:：->→\t]+?)\s*(?:->|→|=>|\t|=|:|：)\s*(.+)$", s)
                if m:
                    entries.append({
                        "source_term": m.group(1).strip(),
                        "aliases": [],
                        "target_term": m.group(2).strip(),
                        "target_aliases": [],
                        "do_not_translate": False,
                        "locked": True,
                        "notes": "",
                        "origin": origin,
                    })

    return entries


def enrich_occurrences(entries: List[Dict[str, Any]], units: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Scan all in-scope units to record exact occurrence unit_ids and section buckets."""
    in_scope = [u for u in units if u.get("in_scope", True) and u.get("unit_type") not in ("reference", "image_only")]
    for idx, entry in enumerate(entries, start=1):
        entry["term_id"] = f"T{idx:03d}"
        patterns = [entry["source_term"]] + list(entry.get("aliases") or [])
        occ_ids: List[str] = []
        buckets: Set[str] = set()
        for u in in_scope:
            txt = u.get("source_text", "")
            if any(term_matches_text(p, txt) for p in patterns if p):
                occ_ids.append(u["unit_id"])
                buckets.add(u.get("section_bucket", "body"))
        entry["occurrences"] = occ_ids
        entry["occurrence_count"] = len(occ_ids)
        entry["section_buckets"] = sorted(buckets)

        is_mandatory = entry.get("origin", "").startswith(("case_", "task_"))
        if is_mandatory:
            entry["priority"] = "mandatory"
        elif len(buckets) >= 2 and any(b in buckets for b in ("title", "abstract", "caption", "table", "conclusion")):
            entry["priority"] = "high"
        elif entry.get("category") == "acronym_definition" or len(occ_ids) >= 3:
            entry["priority"] = "high"
        elif len(occ_ids) >= 2:
            entry["priority"] = "medium"
        else:
            entry["priority"] = "low"

    # Sort mandatory -> high -> medium -> low, then by bucket spread & frequency
    prio_rank = {"mandatory": 0, "high": 1, "medium": 2, "low": 3}
    entries.sort(key=lambda e: (prio_rank.get(e["priority"], 9), -len(e["section_buckets"]), -e["occurrence_count"], e["source_term"].lower()))
    for idx, entry in enumerate(entries, start=1):
        entry["term_id"] = f"T{idx:03d}"
    return entries


def merge_glossary_entries(
    base_entries: List[Dict[str, Any]],
    override_entries: List[Dict[str, Any]],
    lock_overrides: bool = False,
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Merge override/case/LLM glossary entries into base entries, detecting conflicts."""
    by_key: Dict[str, Dict[str, Any]] = {}
    alias_to_key: Dict[str, str] = {}
    conflicts: List[Dict[str, Any]] = []

    def _register(e: Dict[str, Any]) -> None:
        k = normalize_term_key(e["source_term"])
        by_key[k] = dict(e)
        for a in e.get("aliases") or []:
            alias_to_key[normalize_term_key(a)] = k

    for e in base_entries:
        _register(e)

    for ov in override_entries:
        src = ov.get("source_term", "").strip()
        if not src:
            continue
        k = normalize_term_key(src)
        target_key = k if k in by_key else alias_to_key.get(k)
        if target_key is None:
            # Also check if any override alias matches an existing key
            for a in ov.get("aliases") or []:
                ak = normalize_term_key(a)
                if ak in by_key:
                    target_key = ak
                    break
                if ak in alias_to_key:
                    target_key = alias_to_key[ak]
                    break

        if target_key is not None:
            cur = by_key[target_key]
            old_tgt = (cur.get("target_term") or "").strip()
            new_tgt = (ov.get("target_term") or "").strip()
            if old_tgt and new_tgt and old_tgt != new_tgt and cur.get("locked"):
                conflicts.append({
                    "source_term": cur["source_term"],
                    "existing_target": old_tgt,
                    "incoming_target": new_tgt,
                    "incoming_origin": ov.get("origin", "override"),
                    "resolution": "override_applied" if not cur.get("origin", "").startswith(("case_", "task_")) else "kept_case_mandatory",
                })
                if cur.get("origin", "").startswith(("case_", "task_")) and not ov.get("origin", "").startswith(("case_", "task_")):
                    # Never let non-case updates silently overwrite case-provided mandatory glossary
                    continue

            if new_tgt:
                cur["target_term"] = new_tgt
            if ov.get("do_not_translate"):
                cur["do_not_translate"] = True
                if not cur.get("target_term"):
                    cur["target_term"] = cur["source_term"]
            # Merge aliases
            merged_aliases = list(cur.get("aliases") or [])
            if normalize_term_key(src) != normalize_term_key(cur["source_term"]) and src not in merged_aliases:
                merged_aliases.append(src)
            for a in ov.get("aliases") or []:
                if a and a not in merged_aliases and normalize_term_key(a) != normalize_term_key(cur["source_term"]):
                    merged_aliases.append(a)
            cur["aliases"] = merged_aliases

            merged_t_aliases = list(cur.get("target_aliases") or [])
            for ta in ov.get("target_aliases") or []:
                if ta and ta not in merged_t_aliases:
                    merged_t_aliases.append(ta)
            cur["target_aliases"] = merged_t_aliases

            if ov.get("notes"):
                cur["notes"] = ov["notes"]
            if ov.get("origin") and (ov["origin"].startswith(("case_", "task_")) or cur.get("origin") == "auto_mined"):
                cur["origin"] = ov["origin"]
            if lock_overrides or ov.get("locked"):
                if cur.get("target_term") or cur.get("do_not_translate"):
                    cur["locked"] = True
            for a in cur["aliases"]:
                alias_to_key[normalize_term_key(a)] = target_key
        else:
            new_entry = {
                "source_term": src,
                "aliases": list(ov.get("aliases") or []),
                "target_term": (ov.get("target_term") or (src if ov.get("do_not_translate") else "")).strip(),
                "target_aliases": list(ov.get("target_aliases") or []),
                "category": ov.get("category", "domain_term"),
                "origin": ov.get("origin", "manual_update"),
                "locked": bool((lock_overrides or ov.get("locked", False)) and (ov.get("target_term") or ov.get("do_not_translate"))),
                "do_not_translate": bool(ov.get("do_not_translate", False)),
                "notes": str(ov.get("notes", "")),
            }
            _register(new_entry)

    return list(by_key.values()), conflicts


def render_glossary_markdown(glossary_doc: Dict[str, Any]) -> str:
    lines = [
        "# Domain Terminology Glossary",
        "",
        f"- **Direction**: `{glossary_doc.get('translation_direction', 'auto')}`",
        f"- **Status**: `{'LOCKED' if glossary_doc.get('locked') else 'DRAFT_CANDIDATES'}`",
        f"- **Total Entries**: {glossary_doc['stats']['total_entries']} (Locked: {glossary_doc['stats']['locked_entries']}, Mandatory Case Terms: {glossary_doc['stats']['mandatory_entries']})",
        "",
        "| ID | Priority | Locked | Source Term | Aliases | Locked Target Term | Sections Covered | Count | Origin | Notes |",
        "| --- | --- | --- | --- | --- | --- | --- | ---: | --- | --- |",
    ]
    for e in glossary_doc.get("entries", []):
        aliases = ", ".join(e.get("aliases") or []) or "-"
        buckets = ", ".join(e.get("section_buckets") or []) or "-"
        tgt = e.get("target_term") or ("*(verbatim)*" if e.get("do_not_translate") else "*(pending)*")
        notes = (e.get("notes") or "").replace("|", "/").replace("\n", " ")
        lines.append(
            f"| {e['term_id']} | {e['priority']} | {'YES' if e.get('locked') else 'no'} | "
            f"{e['source_term'].replace('|', '/')} | {aliases.replace('|', '/')} | {tgt.replace('|', '/')} | "
            f"{buckets} | {e.get('occurrence_count', 0)} | {e.get('origin', '')} | {notes} |"
        )
    if glossary_doc.get("conflicts"):
        lines.extend(["", "## Detected Conflicts", ""])
        for c in glossary_doc["conflicts"]:
            lines.append(f"- `{c['source_term']}`: `{c['existing_target']}` vs `{c['incoming_target']}` ({c['resolution']})")
    lines.append("")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="Mine, merge, and lock domain terminology glossary.")
    parser.add_argument("--units", type=Path, required=True, help="Input units.json from segment_source.py")
    parser.add_argument("--manifest", type=Path, default=None, help="Optional manifest.json from case_bootstrap.py")
    parser.add_argument("--user-glossary", action="append", default=None, help="Optional user/case glossary file(s)")
    parser.add_argument("--base-glossary", type=Path, default=None, help="Optional existing glossary JSON to update instead of re-mining")
    parser.add_argument("--update-from", type=Path, default=None, help="JSON/CSV/MD glossary updates confirmed by Agent/user")
    parser.add_argument("--lock", action="store_true", help="Lock all entries that have a confirmed target_term")
    parser.add_argument("--max-candidates", type=int, default=80, help="Maximum mined candidate terms")
    parser.add_argument("--out-json", type=Path, required=True, help="Output glossary JSON path")
    parser.add_argument("--out-md", type=Path, default=None, help="Optional Markdown glossary output path")
    args = parser.parse_args()

    units_doc = read_json(args.units)
    units = units_doc.get("units", [])
    manifest = read_json(args.manifest) if (args.manifest and args.manifest.is_file()) else {}

    if args.base_glossary and args.base_glossary.is_file():
        base_doc = read_json(args.base_glossary)
        entries = list(base_doc.get("entries", []))
    else:
        entries = mine_candidates(units, max_candidates=args.max_candidates)

    conflicts: List[Dict[str, Any]] = []

    # Merge inline glossary from manifest (case.json / task.md)
    inline_items = manifest.get("inline_glossary") or []
    if inline_items:
        entries, c1 = merge_glossary_entries(entries, inline_items, lock_overrides=True)
        conflicts.extend(c1)

    # Merge discovered glossary files from manifest + CLI --user-glossary
    ext_files: List[Path] = []
    for gf in manifest.get("glossary_files") or []:
        p = Path(gf["path"])
        if p.is_file():
            ext_files.append(p)
    for ug in args.user_glossary or []:
        p = Path(ug)
        if p.is_file() and p not in ext_files:
            ext_files.append(p)

    for ef in ext_files:
        loaded = load_external_glossary_file(ef)
        entries, c2 = merge_glossary_entries(entries, loaded, lock_overrides=True)
        conflicts.extend(c2)

    # Apply Agent-confirmed updates
    if args.update_from and args.update_from.is_file():
        updates = load_external_glossary_file(args.update_from)
        for u in updates:
            if not u.get("origin", "").startswith(("case_", "task_")):
                u["origin"] = "agent_confirmed"
        entries, c3 = merge_glossary_entries(entries, updates, lock_overrides=args.lock)
        conflicts.extend(c3)

    if args.lock:
        for e in entries:
            if e.get("do_not_translate") and not e.get("target_term"):
                e["target_term"] = e["source_term"]
            if e.get("target_term"):
                e["locked"] = True

    entries = enrich_occurrences(entries, units)

    stats = {
        "total_entries": len(entries),
        "locked_entries": sum(1 for e in entries if e.get("locked")),
        "unlocked_entries": sum(1 for e in entries if not e.get("locked")),
        "mandatory_entries": sum(1 for e in entries if e.get("priority") == "mandatory"),
        "high_priority_entries": sum(1 for e in entries if e.get("priority") == "high"),
        "cross_section_entries": sum(1 for e in entries if len(e.get("section_buckets") or []) >= 2),
        "conflict_count": len(conflicts),
    }

    glossary_doc: Dict[str, Any] = {
        "schema_version": "1.0",
        "created_at": utc_now_iso(),
        "translation_direction": units_doc.get("translation_direction", "auto"),
        "locked": bool(args.lock),
        "stats": stats,
        "conflicts": conflicts,
        "entries": entries,
    }
    write_json(args.out_json, glossary_doc)

    if args.out_md:
        write_text(args.out_md, render_glossary_markdown(glossary_doc))

    print(json.dumps({
        "glossary_json": str(args.out_json),
        "glossary_md": str(args.out_md) if args.out_md else None,
        "locked": glossary_doc["locked"],
        "stats": stats,
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
