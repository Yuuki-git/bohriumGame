#!/usr/bin/env python3
"""Shared utilities, scientific numeric equivalence, and Harbor contract helpers."""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import copy
import datetime as dt
import importlib.util
import json
import math
import os
from pathlib import Path
import re
import shutil
import tempfile
from typing import Any

SKILL_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = SKILL_ROOT / "scripts"
SCHEMAS_DIR = SKILL_ROOT / "schemas"
REFERENCES_DIR = SKILL_ROOT / "references"


def utc_now_iso() -> str:
    """Return ISO-8601 UTC timestamp."""
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()


def rel_posix(path: Path, base: Path) -> str:
    """Return clean POSIX relative path if inside base, else filename or POSIX path."""
    try:
        return path.resolve().relative_to(base.resolve()).as_posix()
    except ValueError:
        return path.as_posix()


def atomic_write_text(path: Path, content: str) -> None:
    """Atomically write UTF-8 text with LF newlines across Windows and Linux."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".tmp_", suffix=path.suffix, dir=str(path.parent))
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(content)
        os.replace(str(tmp_path), str(path))
    except Exception:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise


def atomic_write_json(path: Path, payload: Any) -> None:
    """Atomically serialize JSON with UTF-8 encoding and trailing newline."""
    rendered = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    atomic_write_text(path, rendered)


def load_json(path: Path) -> Any:
    """Load JSON file using UTF-8 (with BOM tolerance)."""
    text = path.read_text(encoding="utf-8-sig")
    return json.loads(text)


def read_text_resilient(path: Path, max_bytes: int = 4 * 1024 * 1024) -> tuple[str | None, str, str | None]:
    """Read text file resiliently across encodings, flagging binary/corrupted inputs.

    Returns (decoded_text_or_none, encoding_used, warning_message_or_none).
    """
    try:
        raw = path.read_bytes()
    except OSError as exc:
        return None, "unreadable", f"OS read error: {exc}"

    truncated_note = None
    if len(raw) > max_bytes:
        raw = raw[:max_bytes]
        truncated_note = f"Truncated to first {max_bytes} bytes"

    if b"\x00" in raw[:8192]:
        null_ratio = raw[:8192].count(0) / max(1, len(raw[:8192]))
        if null_ratio > 0.02:
            return None, "binary", "Null bytes detected; file appears binary or corrupted"

    for enc in ("utf-8-sig", "utf-8", "gb18030", "latin-1"):
        try:
            decoded = raw.decode(enc)
            note = truncated_note
            if enc not in ("utf-8-sig", "utf-8"):
                enc_note = f"Decoded using fallback encoding '{enc}'"
                note = f"{enc_note}; {note}" if note else enc_note
            return decoded, enc, note
        except UnicodeDecodeError:
            continue

    return None, "unreadable", "Failed all text decoding fallbacks"


def probe_runtime_environment() -> dict[str, Any]:
    """Probe available Python modules and external rendering binaries."""
    modules = {}
    for mod in ("pymupdf", "fitz", "pypdf", "docx", "yaml", "tomllib", "matplotlib", "PIL"):
        modules[mod] = importlib.util.find_spec(mod) is not None

    binaries = {}
    for cmd in ("xelatex", "pdflatex", "soffice", "libreoffice"):
        found = shutil.which(cmd)
        binaries[cmd] = Path(found).name if found else None

    return {
        "python_version": sys.version.split()[0],
        "platform": sys.platform,
        "modules": modules,
        "binaries": binaries,
    }


# ---------------------------------------------------------------------------
# Canonical Parameter Alias & Metadata Registry
# ---------------------------------------------------------------------------

CANONICAL_PARAM_SPECS: dict[str, dict[str, Any]] = {
    "learning_rate": {
        "aliases": [
            "lr", "learning_rate", "base_lr", "init_lr", "initial_lr", "max_lr",
            "peak_lr", "eta", "step_size", "学习率", "初始学习率",
        ],
        "name_en": "Learning rate",
        "name_zh": "学习率",
        "symbol": "\\eta",
        "default_unit": "dimensionless",
    },
    "batch_size": {
        "aliases": [
            "batch_size", "bs", "bsz", "train_batch_size", "mini_batch_size",
            "per_device_train_batch_size", "micro_batch_size", "批大小", "批次大小", "训练批大小",
        ],
        "name_en": "Batch size",
        "name_zh": "训练批大小",
        "symbol": "B",
        "default_unit": "samples",
    },
    "eval_batch_size": {
        "aliases": [
            "eval_batch_size", "val_batch_size", "test_batch_size", "per_device_eval_batch_size",
            "验证批大小", "测试批大小",
        ],
        "name_en": "Evaluation batch size",
        "name_zh": "评估批大小",
        "symbol": "B_{\\text{eval}}",
        "default_unit": "samples",
    },
    "epochs": {
        "aliases": [
            "epochs", "num_epochs", "max_epochs", "n_epochs", "train_epochs", "num_train_epochs",
            "训练轮数", "迭代轮数",
        ],
        "name_en": "Training epochs",
        "name_zh": "训练轮数",
        "symbol": "E",
        "default_unit": "epochs",
    },
    "max_steps": {
        "aliases": [
            "max_steps", "num_train_steps", "total_steps", "n_steps", "max_iter", "iterations",
            "最大步数", "训练步数",
        ],
        "name_en": "Maximum training steps",
        "name_zh": "最大训练步数",
        "symbol": "T_{\\max}",
        "default_unit": "steps",
    },
    "weight_decay": {
        "aliases": ["weight_decay", "wd", "l2_reg", "l2_decay", "权重衰减"],
        "name_en": "Weight decay",
        "name_zh": "权重衰减系数",
        "symbol": "\\lambda",
        "default_unit": "dimensionless",
    },
    "warmup_steps": {
        "aliases": ["warmup_steps", "num_warmup_steps", "warmup_epochs", "warmup_ratio", "预热步数"],
        "name_en": "Warmup schedule",
        "name_zh": "学习率预热",
        "symbol": "T_{\\text{warm}}",
        "default_unit": "steps",
    },
    "dropout": {
        "aliases": ["dropout", "dropout_rate", "drop_prob", "p_drop", "attn_dropout", "丢弃率"],
        "name_en": "Dropout probability",
        "name_zh": "Dropout 概率",
        "symbol": "p_{\\text{drop}}",
        "default_unit": "dimensionless",
    },
    "hidden_dim": {
        "aliases": [
            "hidden_dim", "hidden_size", "d_model", "embed_dim", "embedding_dim", "n_embd",
            "隐藏层维度", "特征维度",
        ],
        "name_en": "Hidden dimension",
        "name_zh": "隐藏层维度",
        "symbol": "d",
        "default_unit": "channels",
    },
    "num_layers": {
        "aliases": ["num_layers", "n_layers", "depth", "num_hidden_layers", "层数", "网络层数"],
        "name_en": "Number of layers",
        "name_zh": "模型层数",
        "symbol": "L",
        "default_unit": "layers",
    },
    "num_heads": {
        "aliases": ["num_heads", "n_heads", "num_attention_heads", "注意力头数"],
        "name_en": "Attention heads",
        "name_zh": "注意力头数",
        "symbol": "H",
        "default_unit": "heads",
    },
    "optimizer": {
        "aliases": ["optimizer", "opt", "optim", "optimizer_name", "优化器"],
        "name_en": "Optimizer",
        "name_zh": "优化器",
        "symbol": "\\mathcal{O}",
        "default_unit": "-",
    },
    "scheduler": {
        "aliases": ["scheduler", "lr_scheduler", "sched", "lr_schedule", "学习率调度器"],
        "name_en": "Learning rate scheduler",
        "name_zh": "学习率调度策略",
        "symbol": "\\mathcal{S}",
        "default_unit": "-",
    },
    "grad_clip": {
        "aliases": ["grad_clip", "max_grad_norm", "clip_grad", "gradient_clip_val", "梯度裁剪"],
        "name_en": "Gradient clipping norm",
        "name_zh": "梯度裁剪阈值",
        "symbol": "g_{\\max}",
        "default_unit": "dimensionless",
    },
    "patience": {
        "aliases": ["patience", "early_stopping_patience", "es_patience", "早停耐心值"],
        "name_en": "Early stopping patience",
        "name_zh": "早停耐心轮数",
        "symbol": "P",
        "default_unit": "epochs",
    },
    "random_seed": {
        "aliases": ["seed", "random_seed", "seeds", "manual_seed", "rng_seed", "随机种子"],
        "name_en": "Random seed(s)",
        "name_zh": "随机种子",
        "symbol": "s",
        "default_unit": "-",
    },
    "split_ratio": {
        "aliases": ["split_ratio", "train_val_test_split", "data_split", "split", "划分比例"],
        "name_en": "Dataset split ratio",
        "name_zh": "数据集划分比例",
        "symbol": "r_{\\text{split}}",
        "default_unit": "ratio",
    },
    "temperature": {
        "aliases": [
            "temperature", "temp", "reaction_temp", "calcination_temp", "incubation_temp",
            "sintering_temp", "反应温度", "煅烧温度", "培养温度", "孵育温度", "水热温度", "干燥温度",
        ],
        "name_en": "Temperature",
        "name_zh": "温度",
        "symbol": "T",
        "default_unit": "°C",
    },
    "duration": {
        "aliases": [
            "duration", "reaction_time", "incubation_time", "holding_time", "calcination_time",
            "centrifugation_time", "反应时间", "孵育时间", "保温时间", "煅烧时间", "离心时间", "水热时间", "处理时间",
        ],
        "name_en": "Duration",
        "name_zh": "持续时间",
        "symbol": "t",
        "default_unit": "h",
    },
    "concentration": {
        "aliases": ["concentration", "molarity", "conc", "dosage", "浓度", "摩尔浓度", "给药浓度"],
        "name_en": "Concentration",
        "name_zh": "浓度",
        "symbol": "c",
        "default_unit": "mM",
    },
    "ph": {
        "aliases": ["ph", "buffer_ph", "reaction_ph", "酸碱度", "pH值"],
        "name_en": "pH",
        "name_zh": "pH 值",
        "symbol": "\\text{pH}",
        "default_unit": "-",
    },
    "rotation_speed": {
        "aliases": [
            "rpm", "rotation_speed", "stirring_speed", "centrifuge_speed",
            "转速", "搅拌转速", "离心转速",
        ],
        "name_en": "Rotation / centrifugation speed",
        "name_zh": "转速",
        "symbol": "\\omega",
        "default_unit": "rpm",
    },
    "sample_size": {
        "aliases": [
            "sample_size", "n_samples", "replicates", "n_replicates", "num_repeats",
            "样本量", "重复次数", "生物学重复", "平行样数",
        ],
        "name_en": "Replicate / sample count",
        "name_zh": "样本量/重复次数",
        "symbol": "n",
        "default_unit": "replicates",
    },
}

_ALIAS_TO_CANONICAL: dict[str, str] = {}
for _canon, _spec in CANONICAL_PARAM_SPECS.items():
    _ALIAS_TO_CANONICAL[_canon] = _canon
    for _alias in _spec["aliases"]:
        _ALIAS_TO_CANONICAL[_alias.lower().replace("-", "_").strip()] = _canon


def canonicalize_param_key(raw_key: str) -> str:
    """Normalize a raw parameter key or path into its canonical key."""
    cleaned = raw_key.strip()
    leaf = cleaned.split(".")[-1].split("/")[-1]
    norm_leaf = re.sub(r"^[-]+", "", leaf).lower().replace("-", "_").strip()
    if norm_leaf in _ALIAS_TO_CANONICAL:
        return _ALIAS_TO_CANONICAL[norm_leaf]
    norm_full = re.sub(r"^[-]+", "", cleaned).lower().replace(".", "_").replace("-", "_").strip()
    if norm_full in _ALIAS_TO_CANONICAL:
        return _ALIAS_TO_CANONICAL[norm_full]
    # Suffix match for scoped keys like model.dropout or optimizer.lr
    for alias, canon in _ALIAS_TO_CANONICAL.items():
        if len(alias) >= 3 and norm_leaf.endswith("_" + alias):
            return canon
    return norm_leaf or norm_full


def get_param_display_meta(canonical_key: str, language: str = "en") -> tuple[str, str, str]:
    """Return (display_name, symbol, default_unit) for a canonical parameter key."""
    spec = CANONICAL_PARAM_SPECS.get(canonical_key)
    if spec:
        name = spec["name_zh"] if language == "zh" else spec["name_en"]
        return name, spec["symbol"], spec["default_unit"]
    pretty = canonical_key.replace("_", " ").strip()
    pretty = pretty[:1].upper() + pretty[1:] if pretty else canonical_key
    return pretty, f"\\text{{{canonical_key}}}", "-"


# ---------------------------------------------------------------------------
# Scientific Numeric & Unit Equivalence Parser
# ---------------------------------------------------------------------------

_UNIT_CONVERSIONS: dict[str, tuple[str, float, float]] = {
    # unit_token_lower: (dimension, scale, offset) -> base = (val + offset) * scale
    "s": ("time", 1.0, 0.0),
    "sec": ("time", 1.0, 0.0),
    "secs": ("time", 1.0, 0.0),
    "second": ("time", 1.0, 0.0),
    "seconds": ("time", 1.0, 0.0),
    "秒": ("time", 1.0, 0.0),
    "ms": ("time", 1e-3, 0.0),
    "毫秒": ("time", 1e-3, 0.0),
    "min": ("time", 60.0, 0.0),
    "mins": ("time", 60.0, 0.0),
    "minute": ("time", 60.0, 0.0),
    "minutes": ("time", 60.0, 0.0),
    "分钟": ("time", 60.0, 0.0),
    "h": ("time", 3600.0, 0.0),
    "hr": ("time", 3600.0, 0.0),
    "hrs": ("time", 3600.0, 0.0),
    "hour": ("time", 3600.0, 0.0),
    "hours": ("time", 3600.0, 0.0),
    "小时": ("time", 3600.0, 0.0),
    "d": ("time", 86400.0, 0.0),
    "day": ("time", 86400.0, 0.0),
    "days": ("time", 86400.0, 0.0),
    "天": ("time", 86400.0, 0.0),
    "°c": ("temp_c", 1.0, 0.0),
    "℃": ("temp_c", 1.0, 0.0),
    "degc": ("temp_c", 1.0, 0.0),
    "celsius": ("temp_c", 1.0, 0.0),
    "k": ("temp_c", 1.0, -273.15),
    "kelvin": ("temp_c", 1.0, -273.15),
    "m": ("molar", 1.0, 0.0),
    "mol/l": ("molar", 1.0, 0.0),
    "mol·l^-1": ("molar", 1.0, 0.0),
    "mm": ("molar", 1e-3, 0.0),
    "mmol/l": ("molar", 1e-3, 0.0),
    "um": ("molar", 1e-6, 0.0),
    "μm": ("molar", 1e-6, 0.0),
    "µm": ("molar", 1e-6, 0.0),
    "umol/l": ("molar", 1e-6, 0.0),
    "nm": ("molar", 1e-9, 0.0),
    "l": ("volume", 1.0, 0.0),
    "ml": ("volume", 1e-3, 0.0),
    "ul": ("volume", 1e-6, 0.0),
    "μl": ("volume", 1e-6, 0.0),
    "µl": ("volume", 1e-6, 0.0),
    "kg": ("mass", 1e3, 0.0),
    "g": ("mass", 1.0, 0.0),
    "mg": ("mass", 1e-3, 0.0),
    "ug": ("mass", 1e-6, 0.0),
    "μg": ("mass", 1e-6, 0.0),
    "µg": ("mass", 1e-6, 0.0),
    "rpm": ("rpm", 1.0, 0.0),
    "r/min": ("rpm", 1.0, 0.0),
    "r·min^-1": ("rpm", 1.0, 0.0),
    "gb": ("memory_gb", 1.0, 0.0),
    "gib": ("memory_gb", 1.0, 0.0),
    "mb": ("memory_gb", 1e-3, 0.0),
}

_SCI_LATEX_RE = re.compile(
    r"^\s*([+-]?\d+(?:\.\d+)?)\s*(?:[×xX\*]|\\times|\\cdot)?\s*10\s*\^\s*\{?\s*([+-]?\d+)\s*\}?\s*(.*)$"
)
_POW10_ONLY_RE = re.compile(r"^\s*10\s*\^\s*\{?\s*([+-]?\d+)\s*\}?\s*(.*)$")
_NUM_WITH_UNIT_RE = re.compile(
    r"^\s*([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)\s*(%|°[cC]|℃|[A-Za-zμµ·/\^\-0-9\u4e00-\u9fff]{0,16})\s*$"
)
_RATIO_SPLIT_RE = re.compile(
    r"^\s*(\d+(?:\.\d+)?)\s*%?\s*(?:/|:)\s*(\d+(?:\.\d+)?)\s*%?(?:\s*(?:/|:)\s*(\d+(?:\.\d+)?)\s*%?)?\s*$"
)
_INT_LIST_RE = re.compile(r"^\s*[\[\(]?\s*(\d+(?:\s*,\s*\d+)+)\s*[\]\)]?\s*$")


def _normalize_unit_token(unit: str) -> tuple[str | None, float, float]:
    if not unit:
        return None, 1.0, 0.0
    raw = unit.strip()
    if raw in ("-", "dimensionless", "none", "n/a", "samples", "epochs", "steps", "layers", "heads", "channels", "ratio", "replicates"):
        return None, 1.0, 0.0
    # Preserve case distinction between M (mol/L) and mM (mmol/L)
    if raw == "M":
        return "molar", 1.0, 0.0
    if raw == "mM":
        return "molar", 1e-3, 0.0
    key = raw.lower().replace(" ", "")
    if key in _UNIT_CONVERSIONS:
        return _UNIT_CONVERSIONS[key]
    return raw.lower(), 1.0, 0.0


def parse_scientific_value(raw: Any, explicit_unit: str = "") -> dict[str, Any]:
    """Parse scalar numbers, scientific LaTeX, split ratios, seed lists, booleans, or strings."""
    if isinstance(raw, bool):
        return {"kind": "bool", "value": raw, "raw": str(raw)}
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        fval = float(raw)
        dim, scale, offset = _normalize_unit_token(explicit_unit)
        return {
            "kind": "number",
            "value": fval,
            "unit_dim": dim,
            "base_value": (fval + offset) * scale if dim else fval,
            "raw": str(raw),
        }
    if isinstance(raw, (list, tuple)):
        try:
            nums = [float(x) for x in raw]
            return {"kind": "list_num", "values": sorted(nums), "raw": str(raw)}
        except (TypeError, ValueError):
            return {"kind": "list_str", "values": [str(x).strip().lower() for x in raw], "raw": str(raw)}

    text = str(raw).strip()
    if text.lower() in ("true", "false"):
        return {"kind": "bool", "value": text.lower() == "true", "raw": text}

    # Seed/integer list e.g. "[11, 22, 33]" or "11, 22, 33"
    m_list = _INT_LIST_RE.match(text)
    if m_list:
        vals = sorted(float(tok.strip()) for tok in m_list.group(1).split(","))
        return {"kind": "list_num", "values": vals, "raw": text}

    # Split ratio e.g. "80/10/10", "0.8/0.1/0.1", "8:1:1"
    m_ratio = _RATIO_SPLIT_RE.match(text)
    if m_ratio:
        parts = [float(g) for g in m_ratio.groups() if g is not None]
        total = sum(parts)
        norm = [p / total for p in parts] if total > 0 else parts
        return {"kind": "ratio", "parts": parts, "normalized": norm, "raw": text}

    # Clean LaTeX math wrappers $...$
    stripped = text.strip("$").strip()
    if stripped.lower().startswith("ph ") or stripped.lower().startswith("ph="):
        ph_tail = re.sub(r"^(?i)ph[\s=:]+", "", stripped)
        try:
            fval = float(ph_tail)
            return {"kind": "number", "value": fval, "unit_dim": "ph", "base_value": fval, "raw": text}
        except ValueError:
            pass

    m_pow = _POW10_ONLY_RE.match(stripped)
    if m_pow:
        exp = int(m_pow.group(1))
        tail_unit = m_pow.group(2).strip() or explicit_unit
        fval = 10.0 ** exp
        dim, scale, offset = _normalize_unit_token(tail_unit)
        return {
            "kind": "number",
            "value": fval,
            "unit_dim": dim,
            "base_value": (fval + offset) * scale if dim else fval,
            "raw": text,
        }

    m_sci = _SCI_LATEX_RE.match(stripped)
    if m_sci:
        mantissa = float(m_sci.group(1))
        exp = int(m_sci.group(2))
        tail_unit = m_sci.group(3).strip() or explicit_unit
        fval = mantissa * (10.0 ** exp)
        dim, scale, offset = _normalize_unit_token(tail_unit)
        return {
            "kind": "number",
            "value": fval,
            "unit_dim": dim,
            "base_value": (fval + offset) * scale if dim else fval,
            "raw": text,
        }

    m_num = _NUM_WITH_UNIT_RE.match(stripped)
    if m_num:
        fval = float(m_num.group(1))
        inline_u = m_num.group(2).strip()
        if inline_u == "%":
            return {
                "kind": "percentage",
                "value": fval,
                "fraction": fval / 100.0,
                "raw": text,
            }
        unit_tok = inline_u or explicit_unit
        dim, scale, offset = _normalize_unit_token(unit_tok)
        return {
            "kind": "number",
            "value": fval,
            "unit_dim": dim,
            "base_value": (fval + offset) * scale if dim else fval,
            "raw": text,
        }

    norm_str = re.sub(r"\s+", " ", text).strip().lower()
    return {"kind": "string", "value": norm_str, "raw": text}


_SCHEDULER_OPTIMIZER_SYNONYMS: dict[str, str] = {
    "adamw": "adamw",
    "torch.optim.adamw": "adamw",
    "adam": "adam",
    "torch.optim.adam": "adam",
    "sgd": "sgd",
    "torch.optim.sgd": "sgd",
    "cosine": "cosine",
    "cosineannealinglr": "cosine",
    "cosine_annealing": "cosine",
    "cosine_with_warmup": "cosine",
    "linear": "linear",
    "linearlr": "linear",
    "steplr": "step",
}


def values_scientifically_equal(
    v1: Any,
    v2: Any,
    u1: str = "",
    u2: str = "",
    rel_tol: float = 1e-5,
) -> bool:
    """Compare two parameter values under scientific, ratio, unit, and synonym equivalence."""
    p1 = parse_scientific_value(v1, u1)
    p2 = parse_scientific_value(v2, u2)

    if p1["kind"] == "bool" and p2["kind"] == "bool":
        return p1["value"] == p2["value"]

    if p1["kind"] == "ratio" and p2["kind"] == "ratio":
        if len(p1["normalized"]) != len(p2["normalized"]):
            return False
        return all(
            math.isclose(a, b, rel_tol=1e-3, abs_tol=1e-3)
            for a, b in zip(p1["normalized"], p2["normalized"])
        )

    if p1["kind"] == "list_num" and p2["kind"] == "list_num":
        if len(p1["values"]) != len(p2["values"]):
            return False
        return all(math.isclose(a, b, rel_tol=rel_tol, abs_tol=1e-9) for a, b in zip(p1["values"], p2["values"]))

    # Percentage vs number (e.g., 10% dropout vs 0.1 dropout)
    if p1["kind"] == "percentage" and p2["kind"] == "percentage":
        return math.isclose(p1["value"], p2["value"], rel_tol=rel_tol, abs_tol=1e-9)
    if p1["kind"] == "percentage" and p2["kind"] == "number":
        return math.isclose(p1["fraction"], p2["value"], rel_tol=rel_tol, abs_tol=1e-9) or math.isclose(
            p1["value"], p2["value"], rel_tol=rel_tol, abs_tol=1e-9
        )
    if p2["kind"] == "percentage" and p1["kind"] == "number":
        return math.isclose(p2["fraction"], p1["value"], rel_tol=rel_tol, abs_tol=1e-9) or math.isclose(
            p2["value"], p1["value"], rel_tol=rel_tol, abs_tol=1e-9
        )

    if p1["kind"] == "number" and p2["kind"] == "number":
        d1, d2 = p1.get("unit_dim"), p2.get("unit_dim")
        if d1 and d2:
            if d1 != d2:
                return False
            return math.isclose(p1["base_value"], p2["base_value"], rel_tol=rel_tol, abs_tol=1e-12)
        return math.isclose(p1["value"], p2["value"], rel_tol=rel_tol, abs_tol=1e-12)

    s1 = str(p1.get("value", p1["raw"])).strip().lower()
    s2 = str(p2.get("value", p2["raw"])).strip().lower()
    c1 = _SCHEDULER_OPTIMIZER_SYNONYMS.get(s1, s1)
    c2 = _SCHEDULER_OPTIMIZER_SYNONYMS.get(s2, s2)
    return c1 == c2


# ---------------------------------------------------------------------------
# Harbor Result Contract Preservation
# ---------------------------------------------------------------------------

def preserve_output_contract(case_data: dict[str, Any], result_payload: dict[str, Any]) -> dict[str, Any]:
    """Ensure result.json retains case_id and 100% of original output_contract fields."""
    merged: dict[str, Any] = {}
    case_id = str(case_data.get("case_id") or result_payload.get("case_id") or "unknown_case")
    original_contract = copy.deepcopy(case_data.get("output_contract") or {})

    merged["case_id"] = case_id
    merged["status"] = result_payload.get("status", "partial")
    merged["output_contract"] = original_contract

    # Mirror any default/custom top-level fields declared inside output_contract.required_top_level_fields
    req_top = original_contract.get("required_top_level_fields")
    if isinstance(req_top, list):
        for field_name in req_top:
            if isinstance(field_name, str) and field_name not in merged and field_name not in result_payload:
                merged[field_name] = original_contract.get(field_name)

    # Also preserve passthrough metadata inside output_contract if requested
    for k, v in result_payload.items():
        if k in ("case_id", "output_contract"):
            continue
        merged[k] = v

    return merged
