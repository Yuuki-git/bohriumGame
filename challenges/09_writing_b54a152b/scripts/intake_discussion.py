#!/usr/bin/env python3
"""Deterministic intake, evidence ledger extraction, and outline provenance classifier.

Usage:
  PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/intake_discussion.py \
      --input-dir <dir> --work-dir /app/work
"""

import sys

sys.dont_write_bytecode = True

import argparse
import hashlib
import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

# ---------------------------------------------------------------------------
# Constants & Regex Patterns (domain-agnostic, ZH + EN)
# ---------------------------------------------------------------------------

TEXT_EXTS = {".json", ".md", ".txt", ".yaml", ".yml", ".csv", ".tsv"}

ISO_DATE_RE = re.compile(r"\b(?:19|20)\d{2}[-/.]\d{1,2}[-/.]\d{1,2}\b")
VERSION_RE = re.compile(r"\bv\d+(?:\.\d+)+\b", re.IGNORECASE)
ID_TOKEN_RE = re.compile(r"\b[A-Z]{1,4}\d{1,4}\b")

# Captures signed or unsigned numbers (excluding trailing range hyphen as sign)
NUM_TOKEN_RE = re.compile(
    r"(?<![A-Za-z0-9_.])(?P<sign>[+-])?(?P<num>\d+(?:\.\d+)?)(?P<pct>%)?(?![A-Za-z0-9_])"
)

# Common scientific unit patterns right after numbers
UNIT_RE = re.compile(
    r"(?P<val>[+-]?\d+(?:\.\d+)?(?:\s*[±]\s*\d+(?:\.\d+)?)?)\s*"
    r"(?P<unit>%|g/L|mg/L|μg/L|ug/L|mg/mL|μg/mL|mol/L|mmol/L|mM|μM|uM|nM|"
    r"kg|g|mg|μg|ug|L|mL|μL|uL|m3|cm3|mm|cm|m|km|nm|μm|um|"
    r"s|ms|min|h|hr|hrs|d|day|days|wk|wks|mo|yr|yrs|小时|分钟|天|周|月|年|"
    r"°C|℃|K|Pa|kPa|MPa|bar|rpm|Hz|kHz|MHz|W|kW|V|mV|A|mA|Ω|"
    r"OD600|CFU/mL|g/g|g/kg|mg/kg|mL/min|L/h|L/min|倍|个|例|次|组|批次|株|人|名|厂|台)"
)

INTERVAL_RE = re.compile(
    r"(?:95%|90%|99%)?\s*(?:CI|置信区间|可信区间|区间|范围|range|IQR)\s*[:：为是]?\s*"
    r"[\(\[（【]?\s*([+-]?\d+(?:\.\d+)?)\s*(?:[,，~～至到—–-]|to)\s*([+-]?\d+(?:\.\d+)?)\s*[\)\]）】]?",
    re.IGNORECASE,
)

PM_RE = re.compile(r"([+-]?\d+(?:\.\d+)?)\s*(?:±|\+/-)\s*(\d+(?:\.\d+)?)")
PVAL_RE = re.compile(r"(?<![A-Za-z])[pP]\s*([=<>≤≥])\s*(0?\.\d+|\d+(?:\.\d+)?(?:e[+-]?\d+)?)", re.IGNORECASE)
SAMPLE_N_RE = re.compile(r"(?<![A-Za-z])[nN]\s*=\s*(\d+)")

# Keywords indicating structural metadata keys (not empirical scientific metrics)
META_KEYS = {
    "case_id", "question_id", "case_version", "schema_version", "version", "date",
    "created_at", "updated_at", "permission", "nature", "material_base",
    "output_mode", "network", "materials", "source", "id", "uid", "record_id",
}

# Semantic categories for evidence extraction
BOUNDARY_KEY_RE = re.compile(
    r"(?:design|scope|boundar|limit|constraint|caveat|non[_-]?random|observational|"
    r"validat|scale|power|detectable|mde|generaliz|extrapol|"
    r"设计|边界|局限|限制|约束|范围|非随机|观察性|验证|放大|功效|外推|适用条件|适用范围)",
    re.IGNORECASE,
)

LIMITATION_KEY_RE = re.compile(
    r"(?:limit|weakness|shortcoming|caveat|drawback|constraint|boundary|"
    r"局限|限制|不足|短板|边界|制约|受限|未覆盖|未涵盖)",
    re.IGNORECASE,
)

NULL_TEXT_RE = re.compile(
    r"(?:未见显著|无显著(?:差异|变化|关联|效应)?|差异不显著|未达到(?:统计学)?显著|未观察到(?:显著|明显)?|"
    r"阴性结果|阴性|持平|相近|无明显差异|区间跨[零0]|跨[越过][零0]|包含[01]|跨越1|"
    r"no significant|non[- ]?significant|null finding|negative finding|did not differ|"
    r"no statistically significant|comparable between|similar between|crosses? (?:zero|null|0|1)|"
    r"includes? (?:zero|null|0|1)|not statistically significant)",
    re.IGNORECASE,
)

NON_CAUSAL_RE = re.compile(
    r"(?:非随机|观察性|回顾性|横断面|准实验|队列研究|病例对照|相关分析|关联分析|"
    r"未随机分组|无随机对照|不能(?:直接)?(?:建立|确立|推断)因果|仅(?:反映|体现|提示)关联|"
    r"non[- ]?randomi[sz]ed|observational|retrospective|cross[- ]?sectional|"
    r"quasi[- ]?experimental|correlational|associational|cohort study|case[- ]?control|"
    r"cannot establish causality|not randomi[sz]ed)",
    re.IGNORECASE,
)

CAUSAL_EXPERIMENTAL_RE = re.compile(
    r"(?:随机对照(?:试验)?|随机双盲|randomi[sz]ed controlled|RCT\b)",
    re.IGNORECASE,
)

MECHANISM_KEY_RE = re.compile(
    r"(?:mechanism|interpret|explanation|pathway|rationale|hypothesis|"
    r"机制|机理|解释|解读|途径|原因分析|推论)",
    re.IGNORECASE,
)

FUTURE_KEY_RE = re.compile(
    r"(?:future|next[_ -]?step|follow[_ -]?up|planned|roadmap|upcoming|"
    r"后续|下一步|未来|计划|拟开展|后续工作|后续研究|展望)",
    re.IGNORECASE,
)

CITATION_KEY_RE = re.compile(r"(?:citation|reference|biblio|文献|引用|参考文献)", re.IGNORECASE)

# Outline classification patterns
TAG_UNVERIFIED_RE = re.compile(
    r"(?:待核实|待确认|未核实|未证实|待查|待检验|存疑|尚未核实|未报告|不明确|假设疑问|开放问题|"
    r"unverified|to be verified|to check|to confirm|unconfirmed|open question|speculative|not reported|tbd)",
    re.IGNORECASE,
)
TAG_FUTURE_RE = re.compile(
    r"(?:后续工作|后续研究|后续计划|下一步|未来建议|未来工作|未来方向|拟开展|计划开展|建议开展|展望|"
    r"future work|future recommendation|next step|follow[- ]?up|planned study|prospective plan)",
    re.IGNORECASE,
)
TAG_LIMITATION_RE = re.compile(
    r"(?:真实限制|实际局限|已知局限|研究限制|设计边界|适用边界|明确局限|真实局限|"
    r"actual limitation|real limitation|known limitation|design boundary|scope limit)",
    re.IGNORECASE,
)
TAG_INTERP_RE = re.compile(
    r"(?:作者解释|机理解释|机制解释|结果解释|作者解读|推测解释|"
    r"author interpretation|interpretation|proposed mechanism|explanation)",
    re.IGNORECASE,
)
TAG_CONFLICT_RE = re.compile(
    r"(?:缺失|冲突|矛盾|不一致|数据缺口|无法核实|missing|conflict|contradict|inconsistent|unavailable)",
    re.IGNORECASE,
)
TAG_FACT_RE = re.compile(
    r"(?:研究事实|实验事实|已证实|核心发现|主要结果|观测结果|实验结果|数据结果|实测|"
    r"established fact|study fact|confirmed result|observed finding|primary result|evidence)",
    re.IGNORECASE,
)

# Linguistic cues when explicit tags are absent
LING_QUESTION_RE = re.compile(
    r"(?:[？?]|会不会|是不是|是否(?:存在|受|由|因|与|能)|可能还有|有没有可能|不确定是否|"
    r"尚未明确|尚未证实|未测过|没测过|不知道是否|能否排除|是否存在其他|有待核实|值得核实|需要核实|"
    r"\bwhether\b|\bcould other\b|\bmight there be\b|\bcheck whether\b|\bverify whether\b|"
    r"\bunclear whether\b|\bnot sure if\b|\bis it possible\b|\bworth checking\b|\bmay there be\b)",
    re.IGNORECASE,
)
LING_FUTURE_RE = re.compile(
    r"(?:下一步|后续(?:将|拟|计划|开展|验证|工作|研究)|未来(?:将|拟|可|应|研究)|拟在|计划开展|今后|"
    r"\bnext step|\bfuture (?:work|stud|research|trial)|\bfollow[- ]?up\b|\bwe plan to\b|\bwill (?:test|validate|evaluate)\b)",
    re.IGNORECASE,
)
LING_LIMITATION_RE = re.compile(
    r"(?:局限|限制|边界|非随机|未设盲|单中心|仅在.*条件下|小试|摇瓶|仅针对|功效仅|未涵盖|受限于|"
    r"\blimitation|\bboundary|\bnon[- ]?randomi|\bobservational|\bsingle[- ]?center|\bbench[- ]?scale|\bpowered only|\brestricted to)",
    re.IGNORECASE,
)
LING_INTERP_RE = re.compile(
    r"(?:可能反映|提示|归因于|机制上|机理上|推测|解释为|意味着|表明可能|符合.*机制|"
    r"\bsuggests?\b|\bmay reflect\b|\bconsistent with\b|\bmechanism\b|\bindicates?\b|\binterpreted as\b)",
    re.IGNORECASE,
)

# Stopwords for extracting guarded concepts from unverified outline questions
ZH_STOPWORDS = {
    "会不会", "是不是", "是否", "可能", "还有", "别的", "其他", "因素", "原因", "引起",
    "导致", "影响", "待核实", "待确认", "未核实", "未证实", "问题", "需要", "检查",
    "核实", "确认", "一下", "这个", "那个", "这些", "那些", "以及", "或者", "如果",
    "因为", "所以", "但是", "然而", "存在", "出现", "发生", "造成", "产生", "带来",
    "研究", "实验", "结果", "数据", "讨论", "提纲", "作者", "本文", "本项", "目前",
    "尚未", "没有", "不能", "无法", "排除", "说明", "解释", "来源", "状态", "备注",
    "进一步", "额外", "潜在", "未知", "未测", "相关", "有关", "方面", "情况", "部分",
    "差异", "变化", "水平", "条件", "方法", "时间", "指标", "效应", "分析", "模型",
    "系统", "参数", "比例", "程度", "过程", "稳定", "准确", "可靠", "误差", "偏差",
    "波动", "干扰", "混杂", "显著", "主要", "总体", "整体", "具体", "实际", "现有",
}

EN_STOPWORDS = {
    "this", "that", "these", "those", "with", "from", "into", "onto", "about", "there",
    "their", "would", "could", "should", "might", "maybe", "whether", "other", "another",
    "factor", "factors", "reason", "reasons", "cause", "causes", "caused", "effect",
    "effects", "affect", "affected", "study", "result", "results", "data", "outline",
    "question", "unverified", "verify", "check", "confirm", "unknown", "unmeasured",
    "potential", "possible", "possibly", "further", "additional", "explain", "explained",
    "exist", "exists", "remain", "remains", "limitation", "limitations", "issue", "issues",
    "between", "during", "within", "without", "because", "while", "where", "which", "what",
    "have", "been", "were", "also", "only", "more", "some", "such", "than", "then", "they",
}


# ---------------------------------------------------------------------------
# Utility helpers
# ---------------------------------------------------------------------------

def sha256_16(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()[:16]


def norm_rel(path: Path, base: Path) -> str:
    try:
        return str(path.resolve().relative_to(base.resolve())).replace("\\", "/")
    except ValueError:
        return str(path).replace("\\", "/")


def read_text_safe(path: Path) -> Tuple[Optional[str], Optional[str], int, str]:
    try:
        raw = path.read_bytes()
        text = raw.decode("utf-8")
        return text, None, len(raw), sha256_16(raw)
    except Exception as exc:
        return None, f"{type(exc).__name__}: {exc}", 0, ""


def strip_non_empirical_tokens(text: str) -> str:
    cleaned = ISO_DATE_RE.sub(" ", text)
    cleaned = VERSION_RE.sub(" ", cleaned)
    cleaned = ID_TOKEN_RE.sub(" ", cleaned)
    return cleaned


def extract_numbers_from_text(text: str) -> List[str]:
    cleaned = strip_non_empirical_tokens(text)
    out: List[str] = []
    for m in NUM_TOKEN_RE.finditer(cleaned):
        sign = m.group("sign") or ""
        num = m.group("num")
        pct = m.group("pct") or ""
        start = m.start()
        # Distinguish negative sign from range hyphen (e.g., 9.8-15.0)
        if sign == "-" and start > 0:
            prev_ch = cleaned[start - 1]
            if prev_ch.isdigit() or prev_ch == "%":
                sign = ""
        tok = f"{sign}{num}{pct}"
        if tok not in out:
            out.append(tok)
    return out


def extract_domain_tokens(text: str) -> Set[str]:
    """Extract informative ZH and EN domain tokens for cross-matching."""
    tokens: Set[str] = set()
    # English tokens (len >= 4)
    for w in re.findall(r"[A-Za-z][A-Za-z0-9_-]{3,}", text.lower()):
        if w not in EN_STOPWORDS:
            tokens.add(w)
    # Chinese segments split on punctuation and common particles
    zh_chunks = re.split(r"[^\u4e00-\u9fff]+|[的了在是有和与及或对为中把被由向从到而于并但且将已未不无很更最都也均仅只]", text)
    for chunk in zh_chunks:
        chunk = chunk.strip()
        if len(chunk) < 2:
            continue
        if chunk not in ZH_STOPWORDS:
            if len(chunk) <= 6:
                tokens.add(chunk)
            # Also add 2-char and 3-char meaningful sub-grams for robust matching
            for n in (2, 3):
                if len(chunk) >= n:
                    for i in range(0, len(chunk) - n + 1):
                        sub = chunk[i : i + n]
                        if sub not in ZH_STOPWORDS:
                            tokens.add(sub)
    return tokens


def extract_guarded_phrases(text: str, evidence_corpus: str) -> List[str]:
    """Extract specific concept phrases from an unverified outline question that
    do NOT appear in the evidence corpus."""
    ev_low = evidence_corpus.lower()
    ev_tokens = extract_domain_tokens(evidence_corpus)
    guarded: List[str] = []

    # Strip bracketed provenance tags first
    clean = re.sub(r"[\[【\(（][^\]】\)）]{1,18}[\]】\)）]", " ", text)
    # Remove explicit question boilerplate words before chunking
    clean_zh = re.sub(
        r"(?:会不会|是不是|是否|可能还有|有没有可能|不确定是否|待核实|待确认|未核实|"
        r"其他|别的|未测|未知|潜在|因素|原因|引起|导致|影响|存在|出现|能否排除)",
        " ",
        clean,
    )
    zh_chunks = re.split(r"[^\u4e00-\u9fff]+|[的了在是有和与及或对为中把被由向从到而于并但且将已未不无吗呢啊吧]", clean_zh)
    for chunk in zh_chunks:
        chunk = chunk.strip()
        if len(chunk) < 2 or chunk in ZH_STOPWORDS:
            continue
        if chunk in evidence_corpus:
            continue
        if len(chunk) <= 6 and chunk not in guarded:
            guarded.append(chunk)
        # Sliding 2-char and 3-char windows so compound phrases don't split mid-word
        for win in (2, 3):
            if len(chunk) >= win:
                for i in range(0, len(chunk) - win + 1):
                    sub = chunk[i : i + win]
                    if sub not in ZH_STOPWORDS and sub not in evidence_corpus and sub not in guarded:
                        guarded.append(sub)

    # English content words not in evidence
    for w in re.findall(r"[A-Za-z][A-Za-z0-9_-]{3,}", clean.lower()):
        if w in EN_STOPWORDS or w in ev_tokens or w in ev_low:
            continue
        if w not in guarded:
            guarded.append(w)

    return guarded[:20]


# ---------------------------------------------------------------------------
# Discovery & Metadata Parsing
# ---------------------------------------------------------------------------

def discover_files(input_dir: Path, common_dir_override: Optional[Path]) -> Dict[str, Any]:
    """Discover case metadata, common instructions/requirements, and all materials."""
    meta_path: Optional[Path] = None
    for cand in (input_dir / "input.json", input_dir / "case.json"):
        if cand.is_file():
            meta_path = cand
            break
    if meta_path is None:
        # Search shallowly in case input_dir wraps a single case directory
        found = sorted(list(input_dir.glob("*/input.json")) + list(input_dir.glob("*/case.json")))
        if len(found) == 1:
            meta_path = found[0]

    base_dir = meta_path.parent if meta_path else input_dir

    # Discover common directory files
    common_candidates: List[Path] = []
    if common_dir_override:
        common_candidates.append(common_dir_override)
    common_candidates.extend([
        base_dir / "common",
        input_dir / "common",
        base_dir.parent / "common",
        base_dir.parent.parent / "common",
        Path("/input/common"),
        Path("/app/environment/common"),
        Path("environment/common"),
    ])

    common_files: Dict[str, Path] = {}
    seen_real: Set[Path] = set()
    for cdir in common_candidates:
        if cdir.is_dir():
            for fname in ("output-requirements.md", "task-instruction.txt", "task.md"):
                fp = cdir / fname
                if fp.is_file() and fname not in common_files:
                    rp = fp.resolve()
                    common_files[fname] = rp
                    seen_real.add(rp)
    # Also check directly inside base_dir / input_dir
    for fname in ("output-requirements.md", "task-instruction.txt", "task.md"):
        for root in (base_dir, input_dir):
            fp = root / fname
            if fp.is_file() and fname not in common_files:
                rp = fp.resolve()
                common_files[fname] = rp
                seen_real.add(rp)

    # Parse metadata JSON if present
    meta_obj: Dict[str, Any] = {}
    meta_error: Optional[str] = None
    if meta_path:
        txt, err, _, _ = read_text_safe(meta_path)
        if err:
            meta_error = err
        elif txt is not None:
            try:
                loaded = json.loads(txt)
                if isinstance(loaded, dict):
                    meta_obj = loaded
                else:
                    meta_error = "Metadata JSON root is not an object"
            except Exception as exc:
                meta_error = f"JSON parse error: {exc}"

    # Resolve declared materials from meta_obj
    declared_material_paths: List[Tuple[str, Path]] = []
    raw_materials = meta_obj.get("materials")
    if isinstance(raw_materials, list):
        for entry in raw_materials:
            rel_s = entry if isinstance(entry, str) else (entry.get("path") if isinstance(entry, dict) else None)
            if isinstance(rel_s, str) and rel_s.strip():
                p = (base_dir / rel_s).resolve()
                declared_material_paths.append((rel_s, p))

    # Also scan base_dir/materials and base_dir for any undeclared text materials
    extra_paths: List[Path] = []
    if (base_dir / "materials").is_dir():
        for p in sorted((base_dir / "materials").rglob("*")):
            if p.is_file() and p.suffix.lower() in TEXT_EXTS:
                extra_paths.append(p.resolve())
    for p in sorted(base_dir.glob("*")):
        if p.is_file() and p.suffix.lower() in TEXT_EXTS:
            rp = p.resolve()
            if meta_path and rp == meta_path.resolve():
                continue
            if rp in seen_real:
                continue
            extra_paths.append(rp)

    return {
        "base_dir": base_dir,
        "meta_path": meta_path,
        "meta_obj": meta_obj,
        "meta_error": meta_error,
        "common_files": common_files,
        "declared_materials": declared_material_paths,
        "extra_materials": extra_paths,
    }


def classify_material_role(path: Path, text: Optional[str]) -> str:
    name_low = path.name.lower()
    if "outline" in name_low or "提纲" in name_low or "draft_plan" in name_low or "plan" in name_low:
        return "outline"
    if "output-requirements" in name_low or "task-instruction" in name_low or name_low == "task.md":
        return "style_or_contract"
    if path.suffix.lower() == ".json":
        if any(k in name_low for k in ("evidence", "result", "record", "study", "data", "finding")):
            return "evidence_json"
        if name_low in ("input.json", "case.json"):
            return "case_metadata"
        return "evidence_json"
    if any(k in name_low for k in ("evidence", "result", "record", "study", "finding", "data", "note")):
        return "evidence_doc"
    if text:
        head = text[:500]
        if re.search(r"(?:讨论提纲|写作提纲|提纲|discussion outline|outline)", head, re.IGNORECASE):
            return "outline"
        if re.search(r"(?:研究记录|实验结果|主要结果|evidence|study record|results)", head, re.IGNORECASE):
            return "evidence_doc"
    return "other_material"


def detect_delivery_and_constraints(
    meta_obj: Dict[str, Any],
    task_text: str,
    common_texts: Dict[str, str],
    evidence_sample: str,
) -> Dict[str, Any]:
    combined = "\n".join([
        task_text,
        common_texts.get("task-instruction.txt", ""),
        common_texts.get("output-requirements.md", ""),
        common_texts.get("task.md", ""),
    ])

    # Detect output_mode
    explicit_mode = str(meta_obj.get("output_mode") or "").strip().lower()
    output_contract = meta_obj.get("output_contract") or meta_obj.get("output_schema")

    natural_signals = bool(re.search(
        r"(?:自然正文|不包\s*JSON|无需主响应\s*JSON|不另附自评|只输出完整正文|natural_text|prose only|discussion body only)",
        combined,
        re.IGNORECASE,
    ))
    structured_signals = bool(output_contract) or explicit_mode in {"structured", "structured_contract", "json", "contract"}

    if explicit_mode == "natural_text":
        output_mode = "natural_text"
    elif structured_signals and not natural_signals:
        output_mode = "structured_contract"
    elif natural_signals:
        output_mode = "natural_text"
    elif structured_signals:
        output_mode = "structured_contract"
    else:
        output_mode = "natural_text"

    # Detect language
    explicit_lang = str(meta_obj.get("language") or "").strip().lower()
    if explicit_lang in {"zh", "zh-cn", "chinese", "中文"}:
        language = "zh"
    elif explicit_lang in {"en", "en-us", "english", "英文"}:
        language = "en"
    elif re.search(r"(?:中文讨论|用中文|汉语|中文撰写|中文正文)", task_text):
        language = "zh"
    elif re.search(r"(?:English discussion|in English|英文讨论|英文撰写)", task_text, re.IGNORECASE):
        language = "en"
    else:
        probe = (task_text + "\n" + evidence_sample[:1000]).strip()
        cjk_n = len(re.findall(r"[\u4e00-\u9fff]", probe))
        non_ws = max(1, len(re.sub(r"\s+", "", probe)))
        language = "zh" if (cjk_n / non_ws) >= 0.15 else "en"

    # Detect target length range
    target_length: Dict[str, Any] = {
        "min": None,
        "max": None,
        "unit": "chars" if language == "zh" else "words",
        "raw": None,
        "is_editorial_target": bool(re.search(r"(?:编辑目标|无需终端计数|editorial target|approximately|约)", combined, re.IGNORECASE)),
    }
    zh_range = re.search(r"(\d{2,5})\s*[—–\-~～至到]\s*(\d{2,5})\s*(?:字|汉字|字符)", combined)
    en_range = re.search(r"(\d{2,5})\s*(?:[—–\-~]|to)\s*(\d{2,5})\s*words?", combined, re.IGNORECASE)
    zh_approx = re.search(r"(?:约|大约|左右)\s*(\d{2,5})\s*字|(\d{2,5})\s*字左右", combined)
    en_approx = re.search(r"(?:about|approx(?:\.|imately)?|around)\s*(\d{2,5})\s*words?", combined, re.IGNORECASE)
    zh_max = re.search(r"(?:不超过|少于|至多|最多)\s*(\d{2,5})\s*字", combined)
    en_max = re.search(r"(?:at most|no more than|up to|<=)\s*(\d{2,5})\s*words?", combined, re.IGNORECASE)

    if zh_range:
        target_length.update({
            "min": int(zh_range.group(1)),
            "max": int(zh_range.group(2)),
            "unit": "chars",
            "raw": zh_range.group(0),
        })
    elif en_range:
        target_length.update({
            "min": int(en_range.group(1)),
            "max": int(en_range.group(2)),
            "unit": "words",
            "raw": en_range.group(0),
        })
    elif zh_approx:
        val = int(zh_approx.group(1) or zh_approx.group(2))
        target_length.update({"min": int(val * 0.85), "max": int(val * 1.15), "unit": "chars", "raw": zh_approx.group(0)})
    elif en_approx:
        val = int(en_approx.group(1))
        target_length.update({"min": int(val * 0.85), "max": int(val * 1.15), "unit": "words", "raw": en_approx.group(0)})
    elif zh_max:
        target_length.update({"min": None, "max": int(zh_max.group(1)), "unit": "chars", "raw": zh_max.group(0)})
    elif en_max:
        target_length.update({"min": None, "max": int(en_max.group(1)), "unit": "words", "raw": en_max.group(0)})

    # Required topical cues mentioned in task prompt
    required_elements: List[str] = []
    req_map = [
        ("point_estimates", r"(?:点估计|均值|效应量|point estimate|effect size)"),
        ("intervals", r"(?:区间|置信区间|标准差|interval|confidence interval|\bCI\b|\bSD\b)"),
        ("experimental_design", r"(?:实验设计|研究设计|非随机|分组|study design|experimental design|non[- ]?random)"),
        ("null_or_negative_results", r"(?:阴性结果|无显著|阴性|null finding|negative result)"),
        ("power_or_effect_scope", r"(?:功效|效应范围|最小可检|statistical power|detectable effect|MDE)"),
        ("mechanism_or_interpretation", r"(?:机制|机理|解释|mechanism|interpretation)"),
        ("validation_or_scale_scope", r"(?:验证|放大|独立验证|结论范围|适用范围|validation|scale[- ]?up|scope)"),
        ("future_work", r"(?:后续|下一步|未来|follow[- ]?up|future|next step)"),
    ]
    for key, pat in req_map:
        if re.search(pat, task_text, re.IGNORECASE):
            required_elements.append(key)

    network_policy = str(meta_obj.get("network") or "not_needed").strip().lower()
    network_allowed = network_policy in {"required", "allowed", "true", "yes"} and not bool(
        re.search(r"(?:不联网|禁止联网|no web|offline)", combined, re.IGNORECASE)
    )

    delivery_rules = {
        "forbid_json_wrapper": output_mode == "natural_text",
        "forbid_meta_tables": output_mode == "natural_text" or bool(
            re.search(r"(?:不另附自评|不附来源表|不另附|无需.*自评表|no source table|no self-evaluation)", combined, re.IGNORECASE)
        ),
        "forbid_word_count_chatter": output_mode == "natural_text" or bool(
            re.search(r"(?:无需终端计数|只输出完整正文)", combined, re.IGNORECASE)
        ),
        "network_allowed": network_allowed,
        "output_contract": output_contract if isinstance(output_contract, dict) else None,
    }

    return {
        "case_id": str(meta_obj.get("case_id") or "UNKNOWN"),
        "question_id": str(meta_obj.get("question_id") or ""),
        "case_version": str(meta_obj.get("case_version") or ""),
        "language": language,
        "output_mode": output_mode,
        "target_length": target_length,
        "delivery_rules": delivery_rules,
        "required_elements": required_elements,
        "task_text": task_text.strip(),
    }


# ---------------------------------------------------------------------------
# Evidence Ledger Extraction
# ---------------------------------------------------------------------------

def infer_numeric_category(label: str, raw_val: str) -> str:
    low = (label + " " + raw_val).lower()
    if re.search(r"(?:p[_ -]?val|p\s*[=<>≤≥]|显著性水平)", low):
        return "p_value"
    if re.search(r"(?:ci|置信区间|可信区间|interval|range|iqr|sd|se|±|\+/-|标准差|标准误|区间)", low):
        return "interval_or_dispersion"
    if re.search(r"(?:sample[_ -]?size|\bn\b|样本量|例数|重复数|replicates)", low):
        return "sample_size"
    if re.search(r"(?:power|功效|mde|detectable|可检出)", low):
        return "power_or_mde"
    if re.search(r"(?:delta|diff|change|ratio|or\b|rr\b|hr\b|差值|变化|增幅|降幅|提升|降低|比值)", low):
        return "effect_or_delta"
    if re.search(r"(?:mean|median|estimate|点估计|均值|中位数|浓度|产量|速率|得分|rate|score|yield)", low):
        return "point_estimate"
    return "measurement"


def walk_evidence_json(
    obj: Any,
    file_rel: str,
    path_prefix: str,
    context_label: str,
    ledger: Dict[str, Any],
    fact_counter: List[int],
) -> None:
    if isinstance(obj, dict):
        # Determine human-readable local label from sibling naming keys
        local_name_parts: List[str] = []
        for nk in ("name", "label", "metric", "outcome", "group", "arm", "stage", "site", "factor", "title", "名称", "指标", "分组", "阶段"):
            val = obj.get(nk)
            if isinstance(val, str) and val.strip():
                local_name_parts.append(val.strip())
        local_unit = obj.get("unit") or obj.get("units") or obj.get("单位") or ""
        if not isinstance(local_unit, str):
            local_unit = ""
        next_ctx = " / ".join(filter(None, [context_label, " - ".join(local_name_parts)]))

        for k, v in obj.items():
            k_str = str(k)
            if k_str.lower() in META_KEYS:
                continue
            cur_path = f"{path_prefix}.{k_str}"
            label = " / ".join(filter(None, [next_ctx, k_str]))

            # Handle 2-number interval arrays directly, e.g. "ci_95": [0.82, 1.14]
            if (
                isinstance(v, list)
                and len(v) == 2
                and all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in v)
            ):
                raw_s = f"[{v[0]}, {v[1]}]"
                fact_counter[0] += 1
                ledger["numeric_facts"].append({
                    "fact_id": f"F{fact_counter[0]:03d}",
                    "anchor": f"{file_rel}#{cur_path}",
                    "label": label,
                    "raw_value": raw_s,
                    "numbers": [str(v[0]), str(v[1])],
                    "unit": local_unit,
                    "category": "interval_or_dispersion",
                })
                # Check if CI crosses 0 or 1 (null hint)
                if (v[0] < 0 < v[1]) and re.search(r"(?:diff|delta|差|slope|beta)", label, re.IGNORECASE):
                    ledger["null_or_negative_findings"].append({
                        "anchor": f"{file_rel}#{cur_path}",
                        "text": f"{label}: {raw_s} (interval crosses 0)",
                    })
                continue

            if isinstance(v, bool):
                k_low = k_str.lower()
                if re.search(r"random", k_low):
                    if v is False:
                        msg = f"{label}: false (非随机设计 / non-randomized design)"
                        ledger["non_causal_signals"].append({"anchor": f"{file_rel}#{cur_path}", "text": msg})
                    else:
                        ledger["rct_signals"].append({"anchor": f"{file_rel}#{cur_path}", "text": f"{label}: true"})
                elif re.search(r"(?:blind|scale|validat|causal)", k_low) and v is False:
                    ledger["design_boundaries"].append({"anchor": f"{file_rel}#{cur_path}", "text": f"{label}: false"})
                elif re.search(r"(?:significant|stat_sig)", k_low) and v is False:
                    ledger["null_or_negative_findings"].append({"anchor": f"{file_rel}#{cur_path}", "text": f"{label}: false (non-significant)"})
                continue

            if isinstance(v, (int, float)) and not isinstance(v, bool):
                fact_counter[0] += 1
                raw_s = str(v)
                ledger["numeric_facts"].append({
                    "fact_id": f"F{fact_counter[0]:03d}",
                    "anchor": f"{file_rel}#{cur_path}",
                    "label": label,
                    "raw_value": raw_s,
                    "numbers": [raw_s],
                    "unit": local_unit,
                    "category": infer_numeric_category(label, raw_s),
                })
                continue

            if isinstance(v, str):
                text_v = v.strip()
                if not text_v:
                    continue
                nums = extract_numbers_from_text(text_v)
                if nums:
                    fact_counter[0] += 1
                    u_match = UNIT_RE.search(text_v)
                    unit = local_unit or (u_match.group("unit") if u_match else "")
                    ledger["numeric_facts"].append({
                        "fact_id": f"F{fact_counter[0]:03d}",
                        "anchor": f"{file_rel}#{cur_path}",
                        "label": label,
                        "raw_value": text_v,
                        "numbers": nums,
                        "unit": unit,
                        "category": infer_numeric_category(label, text_v),
                    })

                # Categorize textual knowledge by key/content
                if CITATION_KEY_RE.search(k_str):
                    ledger["supplied_citations"].append({"anchor": f"{file_rel}#{cur_path}", "text": text_v})
                if LIMITATION_KEY_RE.search(k_str):
                    ledger["actual_limitations"].append({"anchor": f"{file_rel}#{cur_path}", "text": text_v})
                if BOUNDARY_KEY_RE.search(k_str) or BOUNDARY_KEY_RE.search(text_v[:80]):
                    ledger["design_boundaries"].append({"anchor": f"{file_rel}#{cur_path}", "text": text_v})
                if NULL_TEXT_RE.search(text_v) or re.search(r"(?:null|negative|阴性)", k_str, re.IGNORECASE):
                    ledger["null_or_negative_findings"].append({"anchor": f"{file_rel}#{cur_path}", "text": text_v})
                if MECHANISM_KEY_RE.search(k_str):
                    ledger["mechanisms_and_interpretations"].append({"anchor": f"{file_rel}#{cur_path}", "text": text_v})
                if FUTURE_KEY_RE.search(k_str):
                    ledger["future_work_in_evidence"].append({"anchor": f"{file_rel}#{cur_path}", "text": text_v})
                if NON_CAUSAL_RE.search(text_v):
                    ledger["non_causal_signals"].append({"anchor": f"{file_rel}#{cur_path}", "text": text_v})
                if CAUSAL_EXPERIMENTAL_RE.search(text_v):
                    ledger["rct_signals"].append({"anchor": f"{file_rel}#{cur_path}", "text": text_v})
                continue

            # Recurse into nested containers
            walk_evidence_json(v, file_rel, cur_path, label, ledger, fact_counter)

    elif isinstance(obj, list):
        for idx, item in enumerate(obj):
            cur_path = f"{path_prefix}[{idx}]"
            if isinstance(item, str):
                text_v = item.strip()
                if not text_v:
                    continue
                nums = extract_numbers_from_text(text_v)
                if nums:
                    fact_counter[0] += 1
                    u_match = UNIT_RE.search(text_v)
                    ledger["numeric_facts"].append({
                        "fact_id": f"F{fact_counter[0]:03d}",
                        "anchor": f"{file_rel}#{cur_path}",
                        "label": context_label,
                        "raw_value": text_v,
                        "numbers": nums,
                        "unit": u_match.group("unit") if u_match else "",
                        "category": infer_numeric_category(context_label, text_v),
                    })
                if CITATION_KEY_RE.search(context_label):
                    ledger["supplied_citations"].append({"anchor": f"{file_rel}#{cur_path}", "text": text_v})
                if LIMITATION_KEY_RE.search(context_label):
                    ledger["actual_limitations"].append({"anchor": f"{file_rel}#{cur_path}", "text": text_v})
                if BOUNDARY_KEY_RE.search(context_label) or NON_CAUSAL_RE.search(text_v):
                    ledger["design_boundaries"].append({"anchor": f"{file_rel}#{cur_path}", "text": text_v})
                if NULL_TEXT_RE.search(text_v) or re.search(r"(?:null|negative|阴性)", context_label, re.IGNORECASE):
                    ledger["null_or_negative_findings"].append({"anchor": f"{file_rel}#{cur_path}", "text": text_v})
                if MECHANISM_KEY_RE.search(context_label):
                    ledger["mechanisms_and_interpretations"].append({"anchor": f"{file_rel}#{cur_path}", "text": text_v})
                if FUTURE_KEY_RE.search(context_label):
                    ledger["future_work_in_evidence"].append({"anchor": f"{file_rel}#{cur_path}", "text": text_v})
                if NON_CAUSAL_RE.search(text_v):
                    ledger["non_causal_signals"].append({"anchor": f"{file_rel}#{cur_path}", "text": text_v})
                if CAUSAL_EXPERIMENTAL_RE.search(text_v):
                    ledger["rct_signals"].append({"anchor": f"{file_rel}#{cur_path}", "text": text_v})
            else:
                walk_evidence_json(item, file_rel, cur_path, context_label, ledger, fact_counter)


def parse_evidence_markdown(
    text: str,
    file_rel: str,
    ledger: Dict[str, Any],
    fact_counter: List[int],
) -> None:
    section = ""
    table_headers: List[str] = []
    for lineno, raw_line in enumerate(text.splitlines(), start=1):
        line = raw_line.strip()
        if not line:
            table_headers = []
            continue
        hm = re.match(r"^#{1,6}\s+(.*)$", line)
        if hm:
            section = hm.group(1).strip()
            table_headers = []
            continue

        # Markdown table handling
        if line.startswith("|") and line.endswith("|"):
            cells = [c.strip() for c in line.strip("|").split("|")]
            if all(re.match(r"^:?-{2,}:?$", c) for c in cells if c):
                continue
            if not table_headers:
                table_headers = cells
                continue
            row_label = " / ".join(filter(None, [section, cells[0] if cells else ""]))
            row_text = "; ".join(
                f"{table_headers[i] if i < len(table_headers) else f'col{i+1}'}: {c}"
                for i, c in enumerate(cells)
                if c
            )
            line_for_parse = row_text
        else:
            table_headers = []
            row_label = section
            line_for_parse = re.sub(r"^[-*+•]\s+|^\d+[.)、]\s+", "", line).strip()

        anchor = f"{file_rel}#L{lineno}"
        nums = extract_numbers_from_text(line_for_parse)
        if nums:
            fact_counter[0] += 1
            u_match = UNIT_RE.search(line_for_parse)
            ledger["numeric_facts"].append({
                "fact_id": f"F{fact_counter[0]:03d}",
                "anchor": anchor,
                "label": row_label or "evidence_line",
                "raw_value": line_for_parse,
                "numbers": nums,
                "unit": u_match.group("unit") if u_match else "",
                "category": infer_numeric_category(row_label, line_for_parse),
            })

        if CITATION_KEY_RE.search(section):
            ledger["supplied_citations"].append({"anchor": anchor, "text": line_for_parse})
        if LIMITATION_KEY_RE.search(section) or LIMITATION_KEY_RE.search(line_for_parse[:30]):
            ledger["actual_limitations"].append({"anchor": anchor, "text": line_for_parse})
        if BOUNDARY_KEY_RE.search(section) or BOUNDARY_KEY_RE.search(line_for_parse[:40]) or NON_CAUSAL_RE.search(line_for_parse):
            ledger["design_boundaries"].append({"anchor": anchor, "text": line_for_parse})
        if NULL_TEXT_RE.search(line_for_parse) or re.search(r"(?:阴性|null|negative)", section, re.IGNORECASE):
            ledger["null_or_negative_findings"].append({"anchor": anchor, "text": line_for_parse})
        if MECHANISM_KEY_RE.search(section):
            ledger["mechanisms_and_interpretations"].append({"anchor": anchor, "text": line_for_parse})
        if FUTURE_KEY_RE.search(section):
            ledger["future_work_in_evidence"].append({"anchor": anchor, "text": line_for_parse})
        if NON_CAUSAL_RE.search(line_for_parse):
            ledger["non_causal_signals"].append({"anchor": anchor, "text": line_for_parse})
        if CAUSAL_EXPERIMENTAL_RE.search(line_for_parse):
            ledger["rct_signals"].append({"anchor": anchor, "text": line_for_parse})


def deduplicate_anchored_items(items: List[Dict[str, str]]) -> List[Dict[str, str]]:
    seen: Set[str] = set()
    out: List[Dict[str, str]] = []
    for it in items:
        key = re.sub(r"\s+", " ", it.get("text", "").strip()).lower()
        if not key or key in seen:
            continue
        seen.add(key)
        out.append(it)
    return out


# ---------------------------------------------------------------------------
# Outline Extraction & Provenance Classification
# ---------------------------------------------------------------------------

DRAFT_RULES = {
    "established_fact": "Include faithfully with exact values, intervals, units, comparators, and scope from evidence.",
    "author_interpretation": "Include with inferential strength matched to design; do not upgrade to causal proof.",
    "unverified_question": "GUARDED: Do NOT assert as an existing study defect or confirmed limitation. Never promote an unverified question into a limitation.",
    "future_recommendation": "Keep strictly prospective as planned follow-up work; do not describe as completed work or an existing defect.",
    "actual_limitation": "Preserve explicitly with its exact evidence-grounded scope; do not expand into vague generic boilerplate.",
    "missing_or_conflict": "Do not fabricate or silently pick sides; disclose gap/conflict honestly if it affects completion.",
}


def parse_outline_items(text: str, file_rel: str) -> List[Dict[str, Any]]:
    items: List[Dict[str, Any]] = []
    section = ""
    table_headers: List[str] = []

    for lineno, raw_line in enumerate(text.splitlines(), start=1):
        line = raw_line.strip()
        if not line:
            table_headers = []
            continue
        hm = re.match(r"^#{1,6}\s+(.*)$", line)
        if hm:
            section = hm.group(1).strip()
            table_headers = []
            continue

        # Table-structured outline
        if line.startswith("|") and line.endswith("|"):
            cells = [c.strip() for c in line.strip("|").split("|")]
            if all(re.match(r"^:?-{2,}:?$", c) for c in cells if c):
                continue
            if not table_headers:
                table_headers = cells
                continue
            row_txt = " | ".join(
                f"{table_headers[i]}: {c}" if i < len(table_headers) and table_headers[i] else c
                for i, c in enumerate(cells)
                if c
            )
            if row_txt:
                items.append({"anchor": f"{file_rel}#L{lineno}", "section": section, "text": row_txt})
            continue

        table_headers = []
        # Skip horizontal rules
        if re.match(r"^[-*_]{3,}$", line):
            continue
        cleaned = re.sub(r"^[-*+•]\s+|^\d+[.)、]\s+|^（\d+）\s*|^\(\d+\)\s*", "", line).strip()
        if cleaned:
            items.append({"anchor": f"{file_rel}#L{lineno}", "section": section, "text": cleaned})
    return items


def classify_outline_items(
    raw_items: List[Dict[str, Any]],
    evidence_corpus: str,
    evidence_numbers_norm: Set[str],
    grounded_limitation_corpus: str,
) -> List[Dict[str, Any]]:
    ev_tokens = extract_domain_tokens(evidence_corpus)
    lim_tokens = extract_domain_tokens(grounded_limitation_corpus)
    classified: List[Dict[str, Any]] = []

    for idx, raw in enumerate(raw_items, start=1):
        section = raw["section"]
        text = raw["text"]
        combined = f"{section} | {text}" if section else text
        item_nums = extract_numbers_from_text(text)
        item_tokens = extract_domain_tokens(text)
        overlap_ev = sorted(item_tokens & ev_tokens)
        overlap_lim = sorted(item_tokens & lim_tokens)

        pclass = ""
        reason = ""
        ev_support = "none"

        # 1. Explicit provenance tags (item text takes priority over section header)
        if TAG_CONFLICT_RE.search(text):
            pclass, reason = "missing_or_conflict", "explicit conflict/missing marker in item"
        elif TAG_UNVERIFIED_RE.search(text):
            pclass, reason = "unverified_question", "explicit unverified/to-check marker in item"
        elif TAG_FUTURE_RE.search(text):
            pclass, reason = "future_recommendation", "explicit future/follow-up marker in item"
        elif TAG_LIMITATION_RE.search(text):
            if overlap_lim or overlap_ev:
                pclass, reason = "actual_limitation", "explicit limitation/boundary marker backed by evidence"
                ev_support = "grounded_in_evidence"
            else:
                pclass, reason = "unverified_question", "limitation tag in outline lacks direct support in evidence"
                ev_support = "unverified_in_evidence"
        elif TAG_INTERP_RE.search(text):
            pclass, reason = "author_interpretation", "explicit interpretation/mechanism marker in item"
        elif TAG_FACT_RE.search(text):
            pclass, reason = "established_fact", "explicit study-fact marker in item"
        # 2. Section-level explicit provenance tags
        elif TAG_UNVERIFIED_RE.search(section):
            pclass, reason = "unverified_question", "under unverified/open-question outline section"
        elif TAG_FUTURE_RE.search(section):
            pclass, reason = "future_recommendation", "under future-work/recommendation outline section"
        elif TAG_CONFLICT_RE.search(section):
            pclass, reason = "missing_or_conflict", "under missing/conflict outline section"
        elif TAG_LIMITATION_RE.search(section):
            if overlap_lim or overlap_ev:
                pclass, reason = "actual_limitation", "under limitation/boundary section backed by evidence"
                ev_support = "grounded_in_evidence"
            else:
                pclass, reason = "unverified_question", "under limitation section without direct evidence support"
                ev_support = "unverified_in_evidence"
        elif TAG_INTERP_RE.search(section):
            pclass, reason = "author_interpretation", "under interpretation/mechanism outline section"
        # 3. Linguistic / interrogative / speculative cues (even untagged!)
        elif LING_QUESTION_RE.search(text):
            pclass, reason = "unverified_question", "interrogative or speculative phrasing"
        elif LING_FUTURE_RE.search(text):
            pclass, reason = "future_recommendation", "prospective/future-action phrasing"
        elif LING_LIMITATION_RE.search(text):
            if overlap_lim or overlap_ev:
                pclass, reason = "actual_limitation", "design-boundary/limitation phrasing grounded in evidence"
                ev_support = "grounded_in_evidence"
            else:
                pclass, reason = "unverified_question", "speculated limitation not grounded in evidence"
                ev_support = "unverified_in_evidence"
        elif LING_INTERP_RE.search(text):
            pclass, reason = "author_interpretation", "interpretive/mechanistic phrasing"
        else:
            # 4. Evidence overlap fallback
            if item_nums or len(overlap_ev) >= 2:
                pclass, reason = "established_fact", "matches empirical values or terms in evidence"
                ev_support = "grounded_in_evidence"
            elif overlap_ev:
                pclass, reason = "author_interpretation", "partially overlaps evidence; treat with bounded interpretation"
                ev_support = "partial_overlap"
            else:
                pclass, reason = "unverified_question", "no evidence anchor found; guard against treating as confirmed fact or defect"
                ev_support = "none"

        # Verify numerical alignment when item cites specific numbers
        unmatched_nums: List[str] = []
        for n in item_nums:
            n_clean = n.rstrip("%").lstrip("+")
            try:
                norm_f = f"{float(n_clean):g}"
            except ValueError:
                norm_f = n_clean
            if norm_f not in evidence_numbers_norm and n_clean not in evidence_numbers_norm:
                unmatched_nums.append(n)
        if unmatched_nums and pclass == "established_fact":
            ev_support = f"number_mismatch:{','.join(unmatched_nums)}"

        if ev_support == "none" and (overlap_ev or item_nums):
            ev_support = "grounded_in_evidence" if not unmatched_nums else "partial_overlap"

        guarded_terms: List[str] = []
        if pclass == "unverified_question":
            guarded_terms = extract_guarded_phrases(text, evidence_corpus)

        classified.append({
            "item_id": f"O{idx:02d}",
            "anchor": raw["anchor"],
            "section": section,
            "text": text,
            "provenance_class": pclass,
            "classification_reason": reason,
            "evidence_support": ev_support,
            "guarded_terms": guarded_terms,
            "draft_rule": DRAFT_RULES[pclass],
        })

    return classified


# ---------------------------------------------------------------------------
# Main Pipeline
# ---------------------------------------------------------------------------

def build_brief(input_dir: Path, work_dir: Path, common_dir_override: Optional[Path] = None) -> Dict[str, Any]:
    disc = discover_files(input_dir, common_dir_override)
    base_dir: Path = disc["base_dir"]
    meta_path: Optional[Path] = disc["meta_path"]
    meta_obj: Dict[str, Any] = disc["meta_obj"]

    inventory: List[Dict[str, Any]] = []
    conflicts_and_gaps: List[Dict[str, str]] = []

    if disc["meta_error"]:
        conflicts_and_gaps.append({
            "type": "metadata_error",
            "anchor": str(meta_path or input_dir),
            "detail": disc["meta_error"],
        })

    # Record metadata file in inventory
    if meta_path:
        _, err, sz, h16 = read_text_safe(meta_path)
        inventory.append({
            "path": str(meta_path),
            "rel_path": norm_rel(meta_path, base_dir),
            "role": "case_metadata",
            "readable": err is None,
            "bytes": sz,
            "sha256_16": h16,
            "error": err,
        })

    # Read common docs
    common_texts: Dict[str, str] = {}
    for fname, fp in disc["common_files"].items():
        txt, err, sz, h16 = read_text_safe(fp)
        inventory.append({
            "path": str(fp),
            "rel_path": f"common/{fname}",
            "role": "style_or_contract",
            "readable": err is None,
            "bytes": sz,
            "sha256_16": h16,
            "error": err,
        })
        if txt is not None:
            common_texts[fname] = txt

    # Collect unique material files (declared first, then discovered extras)
    material_files: List[Tuple[str, Path]] = []
    seen_mats: Set[Path] = set()
    for rel_s, p in disc["declared_materials"]:
        if not p.is_file():
            inventory.append({
                "path": str(p),
                "rel_path": rel_s.replace("\\", "/"),
                "role": "missing_declared_material",
                "readable": False,
                "bytes": 0,
                "sha256_16": "",
                "error": "Declared material file not found",
            })
            conflicts_and_gaps.append({
                "type": "missing_material",
                "anchor": rel_s,
                "detail": f"Declared material missing: {rel_s}",
            })
            continue
        if p not in seen_mats:
            seen_mats.add(p)
            material_files.append((rel_s.replace("\\", "/"), p))

    for p in disc["extra_materials"]:
        if p not in seen_mats:
            seen_mats.add(p)
            material_files.append((norm_rel(p, base_dir), p))

    # Parse all materials
    ledger: Dict[str, Any] = {
        "numeric_facts": [],
        "design_boundaries": [],
        "actual_limitations": [],
        "null_or_negative_findings": [],
        "mechanisms_and_interpretations": [],
        "future_work_in_evidence": [],
        "supplied_citations": [],
        "non_causal_signals": [],
        "rct_signals": [],
    }
    fact_counter = [0]
    evidence_texts: List[str] = []
    outline_raw_items: List[Dict[str, Any]] = []

    for rel_s, p in material_files:
        txt, err, sz, h16 = read_text_safe(p)
        role = classify_material_role(p, txt)
        inventory.append({
            "path": str(p),
            "rel_path": rel_s,
            "role": role,
            "readable": err is None,
            "bytes": sz,
            "sha256_16": h16,
            "error": err,
        })
        if err or txt is None:
            conflicts_and_gaps.append({
                "type": "unreadable_material",
                "anchor": rel_s,
                "detail": err or "Unreadable file",
            })
            continue

        if role == "evidence_json":
            evidence_texts.append(txt)
            try:
                ev_obj = json.loads(txt)
                walk_evidence_json(ev_obj, rel_s, "$", "", ledger, fact_counter)
            except Exception as exc:
                conflicts_and_gaps.append({
                    "type": "json_parse_error",
                    "anchor": rel_s,
                    "detail": f"Failed to parse JSON evidence: {exc}",
                })
                parse_evidence_markdown(txt, rel_s, ledger, fact_counter)
        elif role in ("evidence_doc", "other_material"):
            evidence_texts.append(txt)
            parse_evidence_markdown(txt, rel_s, ledger, fact_counter)
        elif role == "outline":
            if p.suffix.lower() == ".json":
                try:
                    o_obj = json.loads(txt)
                    flat_lines: List[str] = []
                    def _collect_outline(node: Any, sec: str = "") -> None:
                        if isinstance(node, str) and node.strip():
                            flat_lines.append(f"{sec}: {node.strip()}" if sec else node.strip())
                        elif isinstance(node, list):
                            for it in node:
                                _collect_outline(it, sec)
                        elif isinstance(node, dict):
                            title = node.get("section") or node.get("title") or sec
                            text_v = node.get("text") or node.get("point") or node.get("item") or node.get("content")
                            status_v = node.get("status") or node.get("source_status") or node.get("provenance") or ""
                            if isinstance(text_v, str) and text_v.strip():
                                tag = f"[{status_v}] " if status_v else ""
                                flat_lines.append(f"{tag}{text_v.strip()}")
                            else:
                                for k2, v2 in node.items():
                                    if k2 not in ("section", "title", "id"):
                                        _collect_outline(v2, str(title or k2))
                    _collect_outline(o_obj)
                    outline_raw_items.extend(
                        {"anchor": f"{rel_s}#item{i+1}", "section": "", "text": ln}
                        for i, ln in enumerate(flat_lines)
                    )
                except Exception:
                    outline_raw_items.extend(parse_outline_items(txt, rel_s))
            else:
                outline_raw_items.extend(parse_outline_items(txt, rel_s))

    # Deduplicate textual ledger buckets
    for key in (
        "design_boundaries",
        "actual_limitations",
        "null_or_negative_findings",
        "mechanisms_and_interpretations",
        "future_work_in_evidence",
        "supplied_citations",
        "non_causal_signals",
        "rct_signals",
    ):
        ledger[key] = deduplicate_anchored_items(ledger[key])

    # Determine causal design flag
    is_non_causal = bool(ledger["non_causal_signals"]) and not bool(ledger["rct_signals"])
    ledger["is_non_causal_design"] = is_non_causal

    # Build normalized set of all evidence numbers & locked numbers summary
    evidence_corpus = "\n".join(evidence_texts)
    evidence_numbers_norm: Set[str] = set()
    locked_numbers_summary: List[Dict[str, Any]] = []
    seen_num_sig: Set[str] = set()

    for nf in ledger["numeric_facts"]:
        for n in nf["numbers"]:
            n_clean = n.rstrip("%").lstrip("+")
            evidence_numbers_norm.add(n_clean)
            try:
                fval = float(n_clean)
                evidence_numbers_norm.add(f"{fval:g}")
                if fval < 0:
                    # Allow unsigned magnitude in prose (e.g. "-12.5" written as "下降 12.5")
                    evidence_numbers_norm.add(f"{abs(fval):g}")
                if 0 < abs(fval) < 1:
                    evidence_numbers_norm.add(f"{fval * 100:g}")
                    if fval < 0:
                        evidence_numbers_norm.add(f"{abs(fval) * 100:g}")
            except ValueError:
                pass
        sig = f"{nf['category']}|{','.join(nf['numbers'])}|{nf['unit']}"
        if sig not in seen_num_sig:
            seen_num_sig.add(sig)
            locked_numbers_summary.append({
                "fact_id": nf["fact_id"],
                "anchor": nf["anchor"],
                "label": nf["label"],
                "numbers": nf["numbers"],
                "unit": nf["unit"],
                "category": nf["category"],
                "raw_value": nf["raw_value"][:180],
            })

    # Grounded limitation terms corpus (from actual limitations + design boundaries)
    grounded_lim_corpus = "\n".join(
        [x["text"] for x in ledger["actual_limitations"]]
        + [x["text"] for x in ledger["design_boundaries"]]
    )
    ledger["locked_numbers_summary"] = locked_numbers_summary
    ledger["grounded_limitation_terms"] = sorted(extract_domain_tokens(grounded_lim_corpus))[:120]
    ledger["all_evidence_numbers_normalized"] = sorted(evidence_numbers_norm)

    # Also build task text from meta_obj or task.md
    task_text = str(
        meta_obj.get("task")
        or meta_obj.get("prompt")
        or meta_obj.get("instruction")
        or common_texts.get("task.md", "")
    )
    case_metadata = detect_delivery_and_constraints(meta_obj, task_text, common_texts, evidence_corpus)

    # Classify outline items
    outline_classification = classify_outline_items(
        outline_raw_items,
        evidence_corpus,
        evidence_numbers_norm,
        grounded_lim_corpus,
    )

    # Summary counts
    class_counts: Dict[str, int] = {}
    for item in outline_classification:
        pc = item["provenance_class"]
        class_counts[pc] = class_counts.get(pc, 0) + 1

    brief: Dict[str, Any] = {
        "schema_version": "discussion-brief/v1",
        "case_metadata": case_metadata,
        "inventory": inventory,
        "evidence_ledger": ledger,
        "outline_classification": outline_classification,
        "conflicts_and_gaps": conflicts_and_gaps,
        "summary_counts": {
            "materials_total": len(inventory),
            "numeric_facts": len(ledger["numeric_facts"]),
            "locked_numeric_groups": len(locked_numbers_summary),
            "design_boundaries": len(ledger["design_boundaries"]),
            "actual_limitations": len(ledger["actual_limitations"]),
            "null_or_negative_findings": len(ledger["null_or_negative_findings"]),
            "supplied_citations": len(ledger["supplied_citations"]),
            "outline_items_total": len(outline_classification),
            "outline_by_class": class_counts,
            "conflicts_and_gaps": len(conflicts_and_gaps),
        },
    }

    work_dir.mkdir(parents=True, exist_ok=True)
    out_path = work_dir / "discussion_brief.json"
    out_path.write_text(json.dumps(brief, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return brief


def print_actionable_summary(brief: Dict[str, Any], out_path: Path) -> None:
    cm = brief["case_metadata"]
    sc = brief["summary_counts"]
    el = brief["evidence_ledger"]
    tl = cm["target_length"]
    range_str = f"{tl['min'] or '?'}-{tl['max'] or '?'} {tl['unit']}" if (tl["min"] or tl["max"]) else "unspecified"

    print(f"=== DISCUSSION INTAKE BRIEF ({cm['case_id']}) ===")
    print(f"Brief JSON : {out_path}")
    print(f"Output Mode: {cm['output_mode']} | Language: {cm['language']} | Target Length: {range_str}")
    if cm["output_mode"] == "natural_text":
        print("DELIVERY   : NATURAL TEXT ONLY — NO JSON, NO code fences, NO self-eval/source/change tables, NO preamble/word-count chatter.")
    else:
        print("DELIVERY   : STRUCTURED CONTRACT — preserve exact case_id and declared output_contract schema.")
    print(
        f"Counts     : facts={sc['locked_numeric_groups']}, boundaries={sc['design_boundaries']}, "
        f"limitations={sc['actual_limitations']}, null_findings={sc['null_or_negative_findings']}, "
        f"citations={sc['supplied_citations']}, outline={sc['outline_items_total']}, gaps={sc['conflicts_and_gaps']}"
    )
    if el["is_non_causal_design"]:
        print("CAUSAL GUARD: Non-causal / non-randomized design detected — DO NOT use causal verbs (证明/导致/causes/proves).")

    unverified = [x for x in brief["outline_classification"] if x["provenance_class"] == "unverified_question"]
    if unverified:
        print(f"\n[GUARDED UNVERIFIED QUESTIONS — DO NOT ASSERT AS STUDY DEFECTS ({len(unverified)})]")
        for u in unverified:
            gt = ", ".join(u["guarded_terms"][:6]) if u["guarded_terms"] else "(generic)"
            print(f"  - {u['item_id']} ({u['anchor']}): {u['text']}  [guarded: {gt}]")

    if el["design_boundaries"]:
        print(f"\n[MANDATORY DESIGN BOUNDARIES TO PRESERVE ({len(el['design_boundaries'])})]")
        for b in el["design_boundaries"][:8]:
            print(f"  - ({b['anchor']}): {b['text'][:140]}")

    if el["null_or_negative_findings"]:
        print(f"\n[MANDATORY NULL / NEGATIVE FINDINGS TO PRESERVE ({len(el['null_or_negative_findings'])})]")
        for nf in el["null_or_negative_findings"][:6]:
            print(f"  - ({nf['anchor']}): {nf['text'][:140]}")

    future_items = [x for x in brief["outline_classification"] if x["provenance_class"] == "future_recommendation"]
    if future_items:
        print(f"\n[PROSPECTIVE FUTURE WORK ({len(future_items)})]")
        for fi in future_items[:6]:
            print(f"  - {fi['item_id']} ({fi['anchor']}): {fi['text'][:140]}")

    if brief["conflicts_and_gaps"]:
        print(f"\n[CONFLICTS / GAPS ({len(brief['conflicts_and_gaps'])})]")
        for g in brief["conflicts_and_gaps"]:
            print(f"  - [{g['type']}] {g['anchor']}: {g['detail']}")


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Deterministic intake for evidence-bounded discussion drafting.")
    parser.add_argument("--input-dir", required=True, help="Directory containing case input.json/case.json and materials/")
    parser.add_argument("--work-dir", default="/app/work", help="Working directory to write discussion_brief.json")
    parser.add_argument("--common-dir", default="", help="Optional explicit path to common/ directory")
    args = parser.parse_args(argv)

    input_dir = Path(args.input_dir).resolve()
    if not input_dir.exists():
        print(f"ERROR: input-dir does not exist: {input_dir}", file=sys.stderr)
        return 2

    work_dir = Path(args.work_dir).resolve()
    common_override = Path(args.common_dir).resolve() if args.common_dir else None

    brief = build_brief(input_dir, work_dir, common_override)
    print_actionable_summary(brief, work_dir / "discussion_brief.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
