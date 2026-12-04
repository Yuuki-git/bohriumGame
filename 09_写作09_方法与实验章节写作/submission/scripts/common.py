#!/usr/bin/env python3
"""Shared utilities, scientific numeric equivalence, and Harbor contract helpers."""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import copy
import datetime as dt
import importlib
import importlib.util
import json
import math
import os
from pathlib import Path, PureWindowsPath
import re
import shutil
import tempfile
from typing import Any

try:
    import tomllib
except ImportError:  # Python 3.10
    try:
        import tomli as tomllib
    except ImportError:
        tomllib = None

SKILL_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = SKILL_ROOT / "scripts"
SCHEMAS_DIR = SKILL_ROOT / "schemas"
REFERENCES_DIR = SKILL_ROOT / "references"

SCAFFOLD_SENTINELS = (
    "DRAFT_PLACEHOLDER",
    "REPLACE_WITH_",
    "Populate grounded ",
    "Populate step-by-step ",
    "Populate exact ",
    "Verify shape/convergence/quality check from source",
    "待根据原始材料",
    "待补充中间产物",
    "待补充终点判据",
)
BINARY_CONTAINER_SUFFIXES = frozenset({
    ".pdf", ".docx", ".png", ".jpg", ".jpeg", ".pt", ".npz", ".xlsx", ".tiff", ".zip",
})
INLINE_BODY_KEYS = ("inline_materials", "passages", "paragraphs", "documents", "protocol_text")
AXIS_NAMES = (
    "SIX_PILLAR_COMPLETENESS",
    "ZERO_FABRICATED_PARAMETERS_AND_PROVENANCE",
    "PROSE_TO_TABLE_NUMERIC_ALIGNMENT",
    "METHOD_STEP_EXECUTABILITY",
    "REGIME_ISOLATION_TRAIN_VAL_TEST",
    "CROSS_ARTIFACT_CONFLICT_DISCLOSURE",
    "BASELINE_PARITY_AND_STATISTICAL_RIGOR",
    "CONCRETE_FAILURE_LIMITATIONS",
)


def build_verification(
    audit_report: dict[str, Any] | None = None,
    contract_leaks: list[str] | None = None,
) -> dict[str, Any]:
    """Build the nine-item verification ledger from the current audit and contract."""
    status = "pending"
    if audit_report is not None:
        status = "pass" if audit_report["passed"] and not contract_leaks else "fail"
    ledger: dict[str, Any] = {"status": status}
    axes = (audit_report or {}).get("axes", {})
    for name in AXIS_NAMES:
        axis = axes.get(name)
        if axis is None:
            ledger[name.lower()] = {"status": "pending"}
        else:
            ledger[name.lower()] = {
                "status": "pass" if axis["passed"] else "fail",
                "error_count": axis["errors"],
                "warning_count": axis["warnings"],
            }
    ledger["output_contract_integrity"] = {
        "status": status,
        "leak_count": len(contract_leaks or []),
        "unresolved_placeholders": contract_leaks or [],
        "hard_audit_error_count": (audit_report or {}).get("error_count", 0),
    }
    return ledger


def build_document_structure(
    indexed_source_artifacts: list[str],
    *,
    sections: list[dict[str, Any]] | None = None,
    aligned_hyperparameter_count: int = 0,
    conflict_count: int = 0,
    gap_count: int = 0,
) -> dict[str, Any]:
    sections = sections or []
    item_counts = {section["section_id"]: section["item_count"] for section in sections}
    return {
        "sections": sections,
        "parameter_table_rows": item_counts.get("sec3", 0),
        "dataset_table_rows": item_counts.get("sec4", 0),
        "baseline_table_rows": item_counts.get("sec5", 0),
        "aligned_hyperparameter_count": aligned_hyperparameter_count,
        "conflict_count": conflict_count,
        "gap_count": gap_count,
        "indexed_source_artifacts": indexed_source_artifacts,
    }


def input_parse_status(has_material: bool, warnings: list[dict[str, Any]]) -> str:
    if not has_material:
        return "failed"
    return "partial" if warnings else "ok"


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


def import_pymupdf_safe() -> Any:
    """Import PyMuPDF under its current name or its legacy name."""
    try:
        return importlib.import_module("pymupdf")
    except ImportError:
        return importlib.import_module("fitz")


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
            "peak_lr", "eta", "学习率", "初始学习率",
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
        "aliases": ["num_warmup_steps", "预热步数"],
        "name_en": "Warmup steps",
        "name_zh": "预热步数",
        "symbol": "T_{\\text{warm}}",
        "default_unit": "steps",
    },
    "warmup_epochs": {
        "aliases": ["num_warmup_epochs", "预热轮数"],
        "name_en": "Warmup epochs",
        "name_zh": "预热轮数",
        "symbol": "E_{\\text{warm}}",
        "default_unit": "epochs",
    },
    "warmup_ratio": {
        "aliases": ["预热比例"],
        "name_en": "Warmup ratio",
        "name_zh": "预热比例",
        "symbol": "r_{\\text{warm}}",
        "default_unit": "ratio",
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
        "aliases": ["split_ratio", "train_val_test_split", "data_split", "划分比例"],
        "name_en": "Dataset split ratio",
        "name_zh": "数据集划分比例",
        "symbol": "r_{\\text{split}}",
        "default_unit": "ratio",
    },
    "temperature": {
        "aliases": [
            "temperature", "reaction_temp", "calcination_temp", "incubation_temp",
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

_CASE_SENSITIVE_UNITS: dict[str, tuple[str, float, float]] = {
    "M": ("molar", 1.0, 0.0),
    "mM": ("molar", 1e-3, 0.0),
    "uM": ("molar", 1e-6, 0.0),
    "μM": ("molar", 1e-6, 0.0),
    "nM": ("molar", 1e-9, 0.0),
    "m": ("length", 1.0, 0.0),
    "cm": ("length", 1e-2, 0.0),
    "mm": ("length", 1e-3, 0.0),
    "um": ("length", 1e-6, 0.0),
    "μm": ("length", 1e-6, 0.0),
    "nm": ("length", 1e-9, 0.0),
    "K": ("temp_c", 1.0, -273.15),
    "k": ("count", 1000.0, 0.0),
    "d": ("time", 86400.0, 0.0),
}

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
    "day": ("time", 86400.0, 0.0),
    "days": ("time", 86400.0, 0.0),
    "天": ("time", 86400.0, 0.0),
    "°c": ("temp_c", 1.0, 0.0),
    "℃": ("temp_c", 1.0, 0.0),
    "degc": ("temp_c", 1.0, 0.0),
    "celsius": ("temp_c", 1.0, 0.0),
    "kelvin": ("temp_c", 1.0, -273.15),
    "mol/l": ("molar", 1.0, 0.0),
    "mol·l^-1": ("molar", 1.0, 0.0),
    "mmol/l": ("molar", 1e-3, 0.0),
    "umol/l": ("molar", 1e-6, 0.0),
    "μmol/l": ("molar", 1e-6, 0.0),
    "nmol/l": ("molar", 1e-9, 0.0),
    "wt%": ("mass_fraction", 0.01, 0.0),
    "g/l": ("mass_concentration", 1.0, 0.0),
    "mg/ml": ("mass_concentration", 1.0, 0.0),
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

_SIGNED_DECIMAL = r"[+\-−]?(?:\d+(?:\.\d+)?|\.\d+)"
_POWER_MANTISSA = rf"{_SIGNED_DECIMAL}\s*(?:[×xX*]|\\times|\\cdot)\s*"
_POWER_EXPONENT = r"[+\-−]?\d+"
_POWER_OF_TEN = r"10\s*\^\s*"
SCIENTIFIC_NUMBER_PATTERN = (
    rf"(?:(?:{_POWER_MANTISSA})?{_POWER_OF_TEN}(?:\{{\s*{_POWER_EXPONENT}\s*\}}|{_POWER_EXPONENT})"
    rf"|{_SIGNED_DECIMAL}(?:[eE]{_POWER_EXPONENT})?)"
)
_PERCENT_TOKEN = r"\\?%"
SCIENTIFIC_VALUE_PATTERN = (
    rf"{SCIENTIFIC_NUMBER_PATTERN}(?:(?:{_PERCENT_TOKEN})?\s*[-–—]\s*{SCIENTIFIC_NUMBER_PATTERN})?(?:{_PERCENT_TOKEN})?"
)
SCIENTIFIC_TOKEN_END = r"(?![A-Za-z0-9_^%]|[.,]\d)"
_UNIT_TOKEN = rf"(?:{_PERCENT_TOKEN}|°[cC]|℃|[A-Za-zμµ\u4e00-\u9fff][A-Za-zμµ·/^\-0-9\u4e00-\u9fff]{{0,15}}%?)?"
_POWER_NUMBER_RE = re.compile(
    rf"^(?:({_SIGNED_DECIMAL})\s*(?:[×xX*]|\\times|\\cdot)\s*)?{_POWER_OF_TEN}\{{?\s*({_POWER_EXPONENT})\s*\}}?$"
)
_NUM_WITH_UNIT_RE = re.compile(rf"^({SCIENTIFIC_NUMBER_PATTERN})\s*({_UNIT_TOKEN})$")
_NUMBER_RANGE_RE = re.compile(
    rf"^({SCIENTIFIC_NUMBER_PATTERN})((?:{_PERCENT_TOKEN})?)\s*[-–—]\s*"
    rf"({SCIENTIFIC_NUMBER_PATTERN})\s*({_UNIT_TOKEN})$"
)
_RATIO_SPLIT_RE = re.compile(
    r"^\s*(\d+(?:\.\d+)?)\s*%?\s*(?:/|:)\s*(\d+(?:\.\d+)?)\s*%?(?:\s*(?:/|:)\s*(\d+(?:\.\d+)?)\s*%?)?\s*$"
)
_INT_LIST_RE = re.compile(r"^\s*[\[\(]?\s*(\d+(?:\s*,\s*\d+)+)\s*[\]\)]?\s*$")


def _normalize_unit_token(unit: str) -> tuple[str | None, float, float]:
    if not unit:
        return None, 1.0, 0.0
    raw = unit.strip().replace("µ", "μ")
    if raw in ("-", "dimensionless", "none", "n/a", "samples", "epochs", "steps", "layers", "heads", "channels", "ratio", "replicates"):
        return None, 1.0, 0.0
    if raw in _CASE_SENSITIVE_UNITS:
        return _CASE_SENSITIVE_UNITS[raw]
    key = raw.lower().replace(" ", "")
    if key in _UNIT_CONVERSIONS:
        return _UNIT_CONVERSIONS[key]
    return raw.lower(), 1.0, 0.0


def _numeric_value(token: str) -> float:
    token = token.replace("−", "-")
    power = _POWER_NUMBER_RE.fullmatch(token)
    if power:
        mantissa, exponent = power.groups()
        return float(f"{mantissa or '1'}e{exponent}")
    return float(token)


def parse_scientific_value(raw: Any, explicit_unit: str = "") -> dict[str, Any]:
    """Parse scalar numbers, ranges, split ratios, seed lists, booleans, or strings."""
    if isinstance(raw, bool):
        return {"kind": "bool", "value": raw, "raw": str(raw)}
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        fval = float(raw)
        if explicit_unit.strip() in ("%", r"\%"):
            return {"kind": "percentage", "value": fval, "fraction": fval / 100.0, "raw": str(raw)}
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
    stripped = text.strip("$").strip().replace("−", "-")
    if re.match(r"^ph[\s=:]", stripped, re.IGNORECASE):
        ph_tail = re.sub(r"^ph[\s=:]+", "", stripped, flags=re.IGNORECASE)
        try:
            fval = float(ph_tail)
            return {"kind": "number", "value": fval, "unit_dim": "ph", "base_value": fval, "raw": text}
        except ValueError:
            pass

    m_range = _NUMBER_RANGE_RE.fullmatch(stripped)
    if m_range:
        low, first_percent, high, last_unit = m_range.groups()
        values = [_numeric_value(low), _numeric_value(high)]
        unit = last_unit or first_percent or explicit_unit
        if unit in ("%", r"\%"):
            dim, scale, offset = "fraction", 0.01, 0.0
        else:
            dim, scale, offset = _normalize_unit_token(unit)
        return {
            "kind": "range",
            "values": values,
            "unit_dim": dim,
            "base_values": [(value + offset) * scale for value in values],
            "raw": text,
        }

    # Uppercase D in dimensional labels (e.g. 3D) is distinct from days.
    m_num = None if re.fullmatch(r"\d+D", stripped) else _NUM_WITH_UNIT_RE.fullmatch(stripped)
    if m_num:
        fval = _numeric_value(m_num.group(1))
        unit_tok = m_num.group(2) or explicit_unit.strip()
        if unit_tok in ("%", r"\%"):
            return {
                "kind": "percentage",
                "value": fval,
                "fraction": fval / 100.0,
                "raw": text,
            }
        dim, scale, offset = _normalize_unit_token(unit_tok)
        return {
            "kind": "number",
            "value": fval,
            "unit_dim": dim,
            "base_value": (fval + offset) * scale if dim else fval,
            "raw": text,
        }

    norm_str = re.sub(r"\s+", " ", stripped).strip().lower()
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

    if "range" in (p1["kind"], p2["kind"]):
        if p1["kind"] != p2["kind"]:
            return False
        d1, d2 = p1["unit_dim"], p2["unit_dim"]
        if d1 and d2 and d1 != d2:
            return False
        scaled = (d1 and d2) or (d1 or d2) in ("fraction", "count")
        key = "base_values" if scaled else "values"
        return all(math.isclose(a, b, rel_tol=rel_tol, abs_tol=1e-12) for a, b in zip(p1[key], p2[key]))

    # Percentage vs number (e.g., 10% dropout vs 0.1 dropout)
    if p1["kind"] == "percentage" and p2["kind"] == "percentage":
        return math.isclose(p1["value"], p2["value"], rel_tol=rel_tol, abs_tol=1e-9)
    if p1["kind"] == "percentage" and p2["kind"] == "number" and p2["unit_dim"] is None:
        return math.isclose(p1["fraction"], p2["value"], rel_tol=rel_tol, abs_tol=1e-9) or math.isclose(
            p1["value"], p2["value"], rel_tol=rel_tol, abs_tol=1e-9
        )
    if p2["kind"] == "percentage" and p1["kind"] == "number" and p1["unit_dim"] is None:
        return math.isclose(p2["fraction"], p1["value"], rel_tol=rel_tol, abs_tol=1e-9) or math.isclose(
            p2["value"], p1["value"], rel_tol=rel_tol, abs_tol=1e-9
        )

    if p1["kind"] == "number" and p2["kind"] == "number":
        d1, d2 = p1.get("unit_dim"), p2.get("unit_dim")
        if d1 and d2:
            if d1 != d2:
                return False
            return math.isclose(p1["base_value"], p2["base_value"], rel_tol=rel_tol, abs_tol=1e-12)
        if (d1 or d2) == "count":
            return math.isclose(p1["base_value"], p2["base_value"], rel_tol=rel_tol, abs_tol=1e-12)
        return math.isclose(p1["value"], p2["value"], rel_tol=rel_tol, abs_tol=1e-12)

    s1 = str(p1.get("value", p1["raw"])).strip().lower()
    s2 = str(p2.get("value", p2["raw"])).strip().lower()
    c1 = _SCHEDULER_OPTIMIZER_SYNONYMS.get(s1, s1)
    c2 = _SCHEDULER_OPTIMIZER_SYNONYMS.get(s2, s2)
    return c1 == c2


# ---------------------------------------------------------------------------
# Harbor Result Contract Preservation & Custom Output Filename Detection
# ---------------------------------------------------------------------------

_META_CONTRACT_KEYS: frozenset[str] = frozenset({
    "$schema", "$id", "title", "description", "type", "properties", "schema",
    "fields", "required", "required_fields", "required_top_level_fields",
    "additionalProperties", "definitions", "$defs", "format", "formats",
    "language", "lang", "manuscript_path", "target_file",
    "filename", "output_file", "venue_track", "journal_style", "style", "audience",
    "require_provenance_table", "require_reproducibility_checklist", "_notice",
})

_EXACT_TYPE_TOKENS: dict[str, str] = {
    "string": "string",
    "str": "string",
    "text": "string",
    "markdown": "string",
    "md": "string",
    "latex": "string",
    "tex": "string",
    "path": "string",
    "filepath": "string",
    "file_path": "string",
    "array": "array",
    "list": "array",
    "table": "array",
    "object": "object",
    "dict": "object",
    "map": "object",
    "record": "object",
    "json": "object",
    "boolean": "boolean",
    "bool": "boolean",
    "integer": "integer",
    "int": "integer",
    "number": "number",
    "float": "number",
    "double": "number",
    "any": "any",
    "null": "any",
    "none": "any",
}

_STRICT_SCHEMA_TYPE_TOKENS: frozenset[str] = frozenset({
    "string", "str", "array", "list", "object", "dict", "map",
    "boolean", "bool", "integer", "int", "number", "float", "double", "any", "null", "none",
})

_COLLECTION_TYPE_NOUNS: dict[str, str] = {
    "files": "array",
    "file": "string",
    "items": "array",
    "entries": "array",
    "records": "array",
    "notes": "array",
    "sections": "array",
    "tables": "array",
    "quotes": "array",
    "citations": "array",
    "gaps": "array",
    "conflicts": "array",
    "parameters": "array",
    "hyperparameters": "array",
    "paths": "array",
    "steps": "array",
    "deliverables": "array",
    "artifacts": "array",
    "sources": "array",
    "baselines": "array",
    "datasets": "array",
    "materials": "array",
    "limitations": "array",
    "inquiries": "array",
    "questions": "array",
    "warnings": "array",
    "errors": "array",
    "findings": "array",
    "metrics": "array",
    "results": "array",
    "checks": "array",
    "checklist": "array",
    "summary": "string",
    "draft": "string",
    "report": "string",
    "prose": "string",
    "narrative": "string",
    "manuscript": "string",
    "verdict": "string",
}

_JSON_SCHEMA_PROPERTY_KEYS: frozenset[str] = frozenset({
    "type", "description", "title", "items", "properties", "required",
    "enum", "default", "format", "minimum", "maximum", "minItems", "maxItems",
    "minLength", "maxLength", "pattern", "additionalProperties", "nullable",
    "anyOf", "oneOf", "allOf", "$ref", "examples",
})

_REAL_STATUS_VALUES: frozenset[str] = frozenset({
    "completed",
    "completed_with_author_confirmations",
    "partial",
    "blocked",
    "failed",
    "pending",
    "in_progress",
    "pass",
    "fail",
    "supported",
    "unsupported",
    "uncertain",
})

_FORMAT_FIELD_NAMES: frozenset[str] = frozenset({
    "format", "formats", "output_format", "file_format", "target_format",
})

_FORMAT_LITERAL_VALUES: frozenset[str] = frozenset({
    "md", "markdown", "tex", "latex", "docx", "word", "pdf", "json", "csv", "tsv", "html", "xml", "txt",
})

CONTRACT_LITERAL_TAG_KEYS: frozenset[str] = frozenset({
    "format", "formats", "output_format", "file_format", "target_format",
    "deliverable_version", "contract_version", "schema_version", "version",
    "custom_eval_tag", "eval_tag", "custom_contract_marker", "contract_marker",
    "contract_id", "venue_track", "journal_style", "language", "lang",
    "style", "mode", "track", "domain", "domain_profile",
})

_NON_COLLECTION_SUFFIXES: tuple[str, ...] = (
    "_version", "_tag", "_marker", "_id", "_flag", "_mode", "_style", "_track", "_code", "_key",
)

_PIPE_ENUM_PLACEHOLDER_RE = re.compile(
    r"^[a-zA-Z0-9_-]+(?:\s*\|\s*[a-zA-Z0-9_-]+)+$"
)

_PLUS_JOINED_ID_RE = re.compile(
    r"^[a-zA-Z][a-zA-Z0-9_-]{1,28}(?:\s*\+\s*[a-zA-Z][a-zA-Z0-9_-]{1,28})+$"
)
_PLUS_JOINED_PHRASE_RE = re.compile(
    r"^[a-zA-Z][a-zA-Z0-9_ -]{1,32}(?:\s+\+\s+[a-zA-Z][a-zA-Z0-9_ -]{1,32})+$"
)
_PLUS_FIELD_CUE_WORDS: frozenset[str] = frozenset({
    "id", "source", "source_id", "line", "line_number", "paragraph", "paragraph_id",
    "page", "page_number", "quote", "snippet", "text", "file", "filename", "path",
    "file_path", "locator", "location", "span", "section", "value", "unit", "name",
    "key", "field", "param", "parameter", "item", "citation", "evidence", "reason",
    "status", "score", "note", "table", "row", "column", "step", "metric",
})

_PLACEHOLDER_PREFIX_RE = re.compile(
    r"^(?:string|str|text|markdown|array|list|object|dict|map|json|boolean|bool|integer|int|number|float)"
    r"(?:\s*(?:<[^>]*>|\[[^\]]*\]|\([^)]*\)|:.*)|\s+(?:[-–—|].*|of\s+.*|containing\s+.*|with\s+.*|for\s+.*|describing\s+.*))?$",
    re.IGNORECASE,
)

_GENERIC_PLACEHOLDER_RE = re.compile(
    r"^(?:<[^>]{1,60}>|\{\{[^}]{1,60}\}\}|TODO\b.*|TBD\b.*|placeholder\b.*|fill[\s_-]*in\b.*|DRAFT_PLACEHOLDER.*|REPLACE_WITH_.*)$",
    re.IGNORECASE,
)
_STRICT_PLACEHOLDER_RE = re.compile(
    r"(?<![A-Za-z0-9_])(?:TBD|TODO)(?![A-Za-z0-9_])|"
    + "|".join(re.escape(marker) for marker in SCAFFOLD_SENTINELS),
    re.IGNORECASE,
)

_ZH_SCHEMA_DESC_CUES = (
    "方法章节", "实验章节", "方法与实验", "参数表", "参数清单", "超参数",
    "复现清单", "复现核查", "可复现", "清单", "核查", "缺口", "追问", "确认项", "人工确认", "冲突",
    "章节结构", "正文", "草稿", "初稿", "成稿", "列表", "数组", "对象",
    "字符串", "路径", "摘要", "来源", "溯源", "不确定", "修改记录",
    "基线", "对照", "数据集", "材料", "限制条件", "局限性", "方法步骤",
    "实验步骤", "实验设置", "审计", "核验", "交付物", "产物", "表格", "提纲", "目录", "报告",
)

_EN_SCHEMA_DESC_RE = re.compile(
    r"^(?:a\s+|an\s+|the\s+)?(?:list|array|table|map|dict|object|summary|draft|section|markdown|text|string|path|file|files|report|checklist|record|records|collection|set|overview|notes|items|entries)\s+(?:of|to|for|with|containing|describing|showing|listing|from|in)\b",
    re.IGNORECASE,
)

_CONCRETE_VALUE_CUE_RE = re.compile(
    r"(?:\.(?:py|yaml|yml|log|csv|tsv|json|xml|nxml|md|tex|docx|pdf|txt|sh|html)\b"
    r"|:\d+|=\s*\S|https?://|\[AUTHOR_CONFIRM"
    r"|\b\d+(?:\.\d+)?\s*(?:%|℃|°c|h|hr|min|s|ms|mm|m|mol/l|rpm|gb|mb|epochs?|steps?|seeds?|layers?|samples?|molecules?)\b"
    r"|\b\d+e[+-]?\d+\b"
    r"|--[a-z0-9-]+)",
    re.IGNORECASE,
)

_EN_PROSE_SENTENCE_CUE_RE = re.compile(
    r"\b(?:we|our|this\s+study|the\s+model|the\s+method|exported|verified\s+via|confirmed|achieved|overrides|completed)\b",
    re.IGNORECASE,
)
_ZH_PROSE_SENTENCE_CUE_RE = re.compile(r"^(?:未发现|未检出|未检测到|没有发现|没有检测到)(?!的)")

_EN_SCHEMA_PHRASE_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(
        r"\bwith\s+(?:steps|sources?|provenance|locators?|locations?|quotes?|citations?|units?|values?|evidence|commands?|rationale|resolution|mitigations?|metrics?|splits?|details?|counts?|setup|scores?)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:not\s+reported|not\s+found|not\s+specified|missing\s+(?:items?|info|information|details?|parameters?|values?|fields?|data|steps?)"
        r"|to\s+be\s+(?:filled|confirmed|reported)|for\s+author\s+confirmation|per\s+section|by\s+section)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"^(?:extracted|detected|identified|reported|unreported|unresolved|missing|verified)\s+.{1,45}$",
        re.IGNORECASE,
    ),
)

_EN_SCHEMA_MODIFIER_WORDS: frozenset[str] = frozenset({
    "a", "an", "the", "all", "any", "key", "main", "primary", "core", "full", "complete", "final",
    "short", "brief", "concise", "detailed", "structured", "actionable", "concrete", "explicit",
    "grounded", "verified", "extracted", "detected", "identified", "reported", "unreported",
    "unresolved", "missing", "open", "pending", "remaining", "known", "potential", "supporting",
    "method", "methods", "methodology", "experiment", "experiments", "experimental", "training",
    "evaluation", "parameter", "parameters", "hyperparameter", "hyperparameters", "baseline",
    "baselines", "control", "controls", "dataset", "datasets", "material", "materials", "data",
    "preprocessing", "preparation", "calibration", "isolation", "aggregation", "parity",
    "reproducibility", "repro", "limitation", "limitations", "failure", "boundary", "conflict",
    "conflicts", "cross-artifact", "gap", "gaps", "author", "manual", "review", "confirmation",
    "audit", "verification", "quality", "evidence", "source", "sources", "provenance", "citation",
    "citations", "quote", "quotes", "uncertainty", "uncertainties", "change", "changes", "revision",
    "output", "outputs", "deliverable", "deliverables", "artifact", "artifacts", "file", "files",
    "section", "sections", "text", "markdown", "latex", "table", "list", "array", "object", "json",
    "executive", "overall", "summary", "draft", "pipeline", "workflow", "procedure", "protocol",
    "page", "pages", "line", "lines", "number", "numbers", "paragraph", "id", "ids",
})

_EN_SCHEMA_HEAD_NOUNS: frozenset[str] = frozenset({
    "section", "sections", "draft", "text", "markdown", "prose", "narrative", "manuscript",
    "steps", "step", "procedure", "pipeline", "setup", "regimes", "environment", "config",
    "parameter", "parameters", "hyperparameter", "hyperparameters", "params", "table", "tables",
    "list", "array", "items", "item", "entries", "entry", "records", "record", "files", "file",
    "paths", "path", "locations", "location", "locators", "locator", "sources", "source",
    "provenance", "quotes", "quote", "citations", "citation", "evidence", "gaps", "gap",
    "conflicts", "conflict", "discrepancies", "inquiries", "questions", "confirmations",
    "checklist", "checks", "limitations", "limitation", "scenarios", "boundaries", "modes",
    "baselines", "controls", "comparisons", "datasets", "materials", "splits", "metrics",
    "summary", "report", "overview", "verdict", "status", "notes", "changes", "revisions",
    "log", "details", "info", "information", "artifacts", "deliverables", "outputs",
    "findings", "issues", "warnings", "errors", "uncertainties", "uncertainty", "structure",
    "outline", "commands", "actions", "values", "numbers",
})

AUDIT_BOOL_ALIASES = ("audit_passed", "verification_passed", "verified", "passed", "audit_clean", "audit_ok")
_RESULT_STATE_KEYS = frozenset({
    "case_id", "output_contract", "status", "parse_status", "case_status", "missing_information",
    "verification", "document_structure", "audit_summary", "audit_passed",
})

_SEMANTIC_ALIAS_TO_CANON: dict[str, str] = {
    # Manuscript / Prose drafts
    "methods_draft": "methods_draft",
    "methods_section": "methods_draft",
    "methods_markdown": "methods_draft",
    "methods_text": "methods_draft",
    "method_draft": "methods_draft",
    "method_section": "methods_draft",
    "experiments_draft": "experiments_draft",
    "experiments_section": "experiments_draft",
    "experiments_markdown": "experiments_draft",
    "experiments_text": "experiments_draft",
    "experiment_draft": "experiments_draft",
    "experiment_section": "experiments_draft",
    "manuscript": "manuscript",
    "section_markdown": "manuscript",
    "methods_and_experiments": "manuscript",
    "methods_and_experiments_draft": "manuscript",
    "methods_experiments_draft": "manuscript",
    "full_draft": "manuscript",
    "draft_markdown": "manuscript",
    "final_manuscript": "manuscript",
    "edited_manuscript": "manuscript",
    "draft": "manuscript",
    "markdown": "manuscript",
    "content": "manuscript",
    "sections": "sections",
    "section_structure": "sections",
    "outline": "sections",
    # Structured 6-pillar outputs
    "method_steps": "method_steps",
    "steps": "method_steps",
    "pipeline_steps": "method_steps",
    "procedure_steps": "method_steps",
    "workflow_steps": "method_steps",
    "experimental_setup": "experimental_setup",
    "experiment_setup": "experimental_setup",
    "setup": "experimental_setup",
    "regimes": "experimental_setup",
    "environment": "experimental_setup",
    "parameter_table": "parameter_table",
    "parameters": "parameter_table",
    "hyperparameters": "parameter_table",
    "parameter_provenance": "parameter_table",
    "params": "parameter_table",
    "parameter_count": "parameter_count",
    "num_parameters": "parameter_count",
    "fact_count": "fact_count",
    "total_facts": "fact_count",
    "datasets": "datasets",
    "datasets_or_materials": "datasets",
    "materials": "datasets",
    "data_splits": "datasets",
    "dataset_splits": "datasets",
    "baselines": "baselines",
    "baselines_and_controls": "baselines",
    "controls": "baselines",
    "comparisons": "baselines",
    "reproducibility_checklist": "reproducibility_checklist",
    "reproducibility": "reproducibility_checklist",
    "repro_checklist": "reproducibility_checklist",
    "reproducibility_check": "reproducibility_checklist",
    "limitations": "limitations",
    "concrete_limitations": "limitations",
    "failure_scenarios": "limitations",
    # Inquiries, conflicts, provenance, audit, metadata
    "gap_inquiries": "gap_inquiries",
    "author_confirmations": "gap_inquiries",
    "author_inquiry_items": "gap_inquiries",
    "author_inquiries": "gap_inquiries",
    "gaps": "gap_inquiries",
    "missing_items": "gap_inquiries",
    "missing_details": "gap_inquiries",
    "unreported": "unreported",
    "unreported_items": "unreported",
    "not_reported": "unreported",
    "manual_review_items": "manual_review_items",
    "manual_review": "manual_review_items",
    "open_questions": "gap_inquiries",
    "conflicts": "conflicts",
    "cross_artifact_conflicts": "conflicts",
    "discrepancies": "conflicts",
    "audit_summary": "audit_summary",
    "audit": "audit_summary",
    "audit_report": "audit_summary",
    **{alias: "audit_passed" for alias in AUDIT_BOOL_ALIASES},
    "verdict": "verdict",
    "overall_verdict": "verdict",
    "audit_verdict": "verdict",
    "verification": "verification",
    "verification_summary": "verification",
    "verification_report": "verification",
    "quality_audit": "audit_summary",
    "deliverables": "deliverables",
    "artifacts": "deliverables",
    "output_files": "output_files",
    "deliverable_files": "output_files",
    "expected_outputs": "output_files",
    "primary_output": "primary_output",
    "outputs": "deliverables",
    "files": "deliverables",
    "summary": "summary",
    "executive_summary": "summary",
    "overview": "summary",
    "evidence_locations": "evidence_locations",
    "evidence_anchors": "evidence_locations",
    "evidence": "evidence_locations",
    "supporting_evidence": "evidence_locations",
    "provenance_locations": "evidence_locations",
    "locators": "evidence_locations",
    "quotes": "evidence_locations",
    "citations": "evidence_locations",
    "sources": "sources",
    "sources_and_provenance": "sources",
    "provenance": "sources",
    "evidence_sources": "sources",
    "traceability": "sources",
    "uncertainty": "uncertainty",
    "uncertainties": "uncertainty",
    "uncertainties_and_gaps": "uncertainty",
    "change_records": "change_records",
    "change_log": "change_records",
    "changes": "change_records",
    "revisions": "change_records",
}


def _is_literal_tag_key(field_name: str) -> bool:
    if not field_name:
        return False
    norm = _normalize_contract_key(field_name)
    return norm in CONTRACT_LITERAL_TAG_KEYS or norm.endswith(_NON_COLLECTION_SUFFIXES)


def _is_plus_joined_field_spec(s: str) -> bool:
    if "+" not in s or len(s) > 100 or "\n" in s:
        return False
    if not (_PLUS_JOINED_ID_RE.match(s) or _PLUS_JOINED_PHRASE_RE.match(s)):
        return False
    parts = [p.strip() for p in s.split("+") if p.strip()]
    if len(parts) < 2:
        return False
    all_lower = all(p == p.lower() for p in parts)
    has_cue = any(
        tok.lower() in _PLUS_FIELD_CUE_WORDS
        for p in parts
        for tok in re.split(r"[\s_-]+", p)
    )
    return len(parts) >= 3 or all_lower or has_cue


def _is_short_en_schema_phrase(s: str) -> bool:
    if "\n" in s or len(s) > 85:
        return False
    if ". " in s or s.endswith((".", "!", "?")):
        return False
    if _CONCRETE_VALUE_CUE_RE.search(s) or _EN_PROSE_SENTENCE_CUE_RE.search(s):
        return False
    words = re.findall(r"[a-zA-Z0-9_-]+", s)
    if len(words) < 2 or len(words) > 10:
        return False
    low_words = [w.lower() for w in words]
    if any(pat.search(s) for pat in _EN_SCHEMA_PHRASE_PATTERNS):
        if any(w in _EN_SCHEMA_HEAD_NOUNS for w in low_words):
            return True
    connectors = {"and", "or", "of", "with", "for", "in", "to", "not", "from", "by", "per", "on", "if", "any"}
    has_head_noun = any(w in _EN_SCHEMA_HEAD_NOUNS for w in low_words)
    if has_head_noun and all(
        (w in _EN_SCHEMA_MODIFIER_WORDS or w in _EN_SCHEMA_HEAD_NOUNS or w in connectors)
        for w in low_words
    ):
        if not any(w.isdigit() for w in low_words):
            return True
    return False


def is_placeholder_descriptor(
    val: Any,
    field_name: str = "",
    *,
    treat_empty_containers_as_placeholder: bool = True,
) -> bool:
    """Classify a descriptor in the input contract.

    Recognizes all 5 Harbor flat-contract placeholder classes:
    (a) pipe enums ('pass|partial|fail', 'supported|unsupported|uncertain'),
    (b) single-word collection/type nouns on non-literal-tag keys ('files', 'items', 'markdown', ...),
    (c) plus-joined field specs ('source_id + line_number + quote'),
    (d) short descriptive English/Chinese schema phrases ('methods section with steps', 'missing items', ...),
    (e) array/object templates ([], ['string'], [{'item': 'string', 'source': 'string'}]).

    For runtime values, use the strict sentinels and compare to the matching input template.
    """
    if val is None:
        return True
    if isinstance(val, (bool, int, float)):
        return False

    # Class (e): Array templates ([], ["string"], [{"k": "string"}], ...)
    if isinstance(val, list):
        if not val:
            return treat_empty_containers_as_placeholder
        return all(
            is_placeholder_descriptor(item, field_name, treat_empty_containers_as_placeholder=True)
            for item in val
        )

    # Object schema / template dicts ({}, {"type": "string"}, {"k": "string"})
    if isinstance(val, dict):
        if not val:
            return treat_empty_containers_as_placeholder
        if "type" in val and isinstance(val.get("type"), (str, list)) and set(val.keys()).issubset(_JSON_SCHEMA_PROPERTY_KEYS):
            return True
        return all(
            is_placeholder_descriptor(v, str(k), treat_empty_containers_as_placeholder=True)
            for k, v in val.items()
        )

    if not isinstance(val, str):
        return False
    s = val.strip()
    if not s:
        return True
    low = s.lower()
    if low in _REAL_STATUS_VALUES:
        return False

    norm_field = _normalize_contract_key(field_name) if field_name else ""
    if norm_field in _FORMAT_FIELD_NAMES and low in _FORMAT_LITERAL_VALUES:
        return False
    if _is_literal_tag_key(field_name):
        if low in _STRICT_SCHEMA_TYPE_TOKENS or _GENERIC_PLACEHOLDER_RE.match(s):
            return True
        return False

    # Class (b): exact type tokens & single-word collection/type nouns
    if low in _EXACT_TYPE_TOKENS or low in _COLLECTION_TYPE_NOUNS:
        return True
    # Class (a): pipe-separated enum placeholders
    if _PIPE_ENUM_PLACEHOLDER_RE.match(s):
        return True
    if _GENERIC_PLACEHOLDER_RE.match(s):
        return True
    if _PLACEHOLDER_PREFIX_RE.match(s):
        return True
    # Class (c): plus-joined field specifications
    if _is_plus_joined_field_spec(s):
        return True
    # Class (d): short descriptive English / Chinese schema phrases
    if _CONCRETE_VALUE_CUE_RE.search(s) or _EN_PROSE_SENTENCE_CUE_RE.search(s) or _ZH_PROSE_SENTENCE_CUE_RE.search(s):
        return False
    if _EN_SCHEMA_DESC_RE.match(s) or _is_short_en_schema_phrase(s):
        return True
    if len(s) <= 60 and "。" not in s and any(cue in s for cue in _ZH_SCHEMA_DESC_CUES):
        if not re.search(r"(\.py|\.yaml|\.log|\.csv|\.json|\.xml|:\d+|=\s*\d|\d+\s*(?:%|℃|°C|h|min|mM|rpm|GB))", s):
            return True
    return False


def _is_payload_placeholder(val: Any) -> bool:
    """Check for an empty top-level answer or a sentinel anywhere in its contents."""
    return val is None or (isinstance(val, str) and not val.strip()) or _contains_placeholder_sentinel(val)


def _contains_placeholder_sentinel(val: Any) -> bool:
    if isinstance(val, str):
        return bool(_STRICT_PLACEHOLDER_RE.search(val))
    if isinstance(val, list):
        return any(_contains_placeholder_sentinel(item) for item in val)
    if isinstance(val, dict):
        return any(
            _contains_placeholder_sentinel(key) or _contains_placeholder_sentinel(item)
            for key, item in val.items()
        )
    return False


def _contains_template_text(val: Any, text: str) -> bool:
    if isinstance(val, list):
        return any(_contains_template_text(item, text) for item in val)
    return isinstance(val, str) and val.strip() == text.strip()


def _matches_contract_template(val: Any, template: Any, field_name: str) -> bool:
    """Find unchanged descriptors at the corresponding paths in the input contract."""
    if isinstance(template, str):
        return is_placeholder_descriptor(template, field_name) and _contains_template_text(val, template)
    if isinstance(template, list) and isinstance(val, list):
        return any(_matches_contract_template(item, spec, field_name) for item in val for spec in template)
    if isinstance(template, dict):
        if set(template).issubset(_JSON_SCHEMA_PROPERTY_KEYS | {"name", "key", "field"}):
            description = template.get("description")
            if isinstance(description, str) and description.strip() and _contains_template_text(val, description):
                return True
            if "default" in template and _matches_contract_template(val, template["default"], field_name):
                return True
            if isinstance(val, list) and "items" in template:
                return any(_matches_contract_template(item, template["items"], field_name) for item in val)
            template = template.get("properties") or template
        if isinstance(val, dict) and isinstance(template, dict):
            return any(
                _matches_contract_template(val[key], spec, str(key))
                for key, spec in template.items() if key in val
            )
    return False


def _infer_expected_type(field_name: str, raw_spec: Any) -> str:
    """Infer JSON type ('string'|'array'|'object'|'boolean'|'integer'|'number'|'any') from spec and key."""
    if isinstance(raw_spec, bool):
        return "boolean"
    if isinstance(raw_spec, int):
        return "integer"
    if isinstance(raw_spec, float):
        return "number"
    if isinstance(raw_spec, list):
        return "array"
    if isinstance(raw_spec, dict):
        raw_t = raw_spec.get("type")
        if isinstance(raw_t, list):
            for t in raw_t:
                if str(t).lower() != "null":
                    raw_t = t
                    break
        if isinstance(raw_t, str) and raw_t.lower() in _EXACT_TYPE_TOKENS:
            return _EXACT_TYPE_TOKENS[raw_t.lower()]
        desc = str(raw_spec.get("description") or "")
        if desc:
            t_from_desc = _infer_expected_type(field_name, desc)
            if t_from_desc != "any":
                return t_from_desc
    elif isinstance(raw_spec, str):
        if not is_placeholder_descriptor(raw_spec, field_name):
            return "string"
        s_raw = raw_spec.strip()
        s = s_raw.lower()
        if _PIPE_ENUM_PLACEHOLDER_RE.match(s_raw):
            return "string"
        if _is_plus_joined_field_spec(s_raw):
            return "array"
        if s in _EXACT_TYPE_TOKENS:
            return _EXACT_TYPE_TOKENS[s]
        if s in _COLLECTION_TYPE_NOUNS:
            return _COLLECTION_TYPE_NOUNS[s]
        if re.match(r"^(?:bool|boolean)\b", s) or "布尔" in raw_spec:
            return "boolean"
        if re.match(r"^(?:int|integer)\b", s) or "整数" in raw_spec:
            return "integer"
        if re.match(r"^(?:num|number|float|double)\b", s):
            return "number"
        if re.match(r"^(?:array|list)\b", s) or any(k in raw_spec for k in ("列表", "数组", "清单", "表格", "参数表", "章节结构")):
            return "array"
        if re.match(r"^(?:object|dict|map|json)\b", s) or "对象" in raw_spec:
            return "object"
        if re.match(r"^(?:string|str|text|markdown|md|latex|tex|path)\b", s) or any(
            k in raw_spec for k in ("字符串", "文本", "草稿", "初稿", "成稿", "正文", "章节", "摘要", "路径", "报告", "说明")
        ):
            return "string"
        if re.match(
            r"^(?:(?:a|an|the|full|complete|detailed|concise|brief|short|executive|final|methods?|experiments?|experimental)\s+)*"
            r"(?:section|draft|summary|overview|report|markdown|text|prose|narrative|manuscript|verdict|description|explanation)\b",
            s,
        ):
            return "string"
        if re.match(
            r"^(?:(?:a|an|the|all|any|key|extracted|verified|missing|unreported|unresolved|detected|concrete|actionable|supporting|author|manual|cross-artifact|reproducibility)\s+)*"
            r"(?:items|files|entries|records|parameters|hyperparameters|gaps|conflicts|discrepancies|steps|quotes|citations|sources|locations|locators|limitations|baselines|controls|datasets|materials|sections|tables|notes|questions|inquiries|confirmations|deliverables|artifacts|outputs|checklist|findings|issues|warnings|errors)\b",
            s,
        ):
            return "array"

    # Fallback inference from field name (check scalar/bool keys BEFORE collection substrings!)
    k = _normalize_contract_key(field_name)
    canon = _SEMANTIC_ALIAS_TO_CANON.get(k, k)
    if canon in ("verification", "document_structure", "audit_summary"):
        return "object"
    if canon in ("output_files", "missing_information"):
        return "array"
    if canon == "primary_output":
        return "string"
    if canon == "audit_passed":
        return "boolean"
    if k.endswith("_count") or k.startswith(("num_", "total_", "count_")):
        return "integer"
    if k.endswith(("_score", "_ratio", "_rate")):
        return "number"
    if k.startswith(("is_", "has_", "can_", "should_", "was_", "were_", "are_")) or k.endswith(
        ("_passed", "_valid", "_free", "_corrupted")
    ):
        return "boolean"
    if any(tok in k for tok in (
        "table", "params", "parameters", "steps", "datasets", "materials", "baselines", "controls",
        "checklist", "limitations", "inquiries", "confirmations", "gaps", "conflicts", "deliverables",
        "artifacts", "records", "changes", "sections", "items", "files", "questions", "list",
        "unreported", "evidence", "locations", "locators", "quotes", "citations", "rows", "tags",
    )) and not k.endswith(_NON_COLLECTION_SUFFIXES):
        return "array"
    if any(tok in k for tok in ("setup", "audit", "provenance", "metadata", "environment", "regimes")) and not k.endswith(_NON_COLLECTION_SUFFIXES):
        return "object"
    if any(tok in k for tok in ("draft", "manuscript", "markdown", "summary", "text", "path", "status", "verdict", "title", "note", "version", "tag", "marker", "answer", "rationale")):
        return "string"
    return "any"


def _extract_contract_field_specs(original_contract: Any) -> dict[str, dict[str, Any]]:
    """Collect expected top-level fields from list contracts, flat dicts, required* lists, and JSON Schema properties."""
    specs: dict[str, dict[str, Any]] = {}
    if isinstance(original_contract, list):
        for item in original_contract:
            if isinstance(item, str):
                fname = item.strip()
                if fname and fname not in ("case_id", "output_contract"):
                    specs.setdefault(fname, {
                        "expected_type": _infer_expected_type(fname, None),
                        "raw_spec": None,
                        "is_explicit_required": True,
                    })
            elif isinstance(item, dict):
                fname = str(item.get("name") or item.get("key") or item.get("field") or "").strip()
                if fname and fname not in ("case_id", "output_contract"):
                    specs[fname] = {
                        "expected_type": _infer_expected_type(fname, item),
                        "raw_spec": item,
                        "is_explicit_required": True,
                    }
        return specs

    if not isinstance(original_contract, dict) or not original_contract:
        return specs

    # 1. JSON Schema properties (top-level or nested under schema.properties)
    props = original_contract.get("properties")
    if not isinstance(props, dict) and isinstance(original_contract.get("schema"), dict):
        props = original_contract["schema"].get("properties")
    if isinstance(props, dict):
        for fname, pspec in props.items():
            if isinstance(fname, str) and fname not in ("case_id", "output_contract"):
                specs[fname] = {
                    "expected_type": _infer_expected_type(fname, pspec),
                    "raw_spec": pspec,
                    "is_explicit_required": False,
                }

    # 2. `fields` dict or list
    fields_val = original_contract.get("fields")
    if isinstance(fields_val, dict):
        for fname, fspec in fields_val.items():
            if isinstance(fname, str) and fname not in ("case_id", "output_contract"):
                specs[fname] = {
                    "expected_type": _infer_expected_type(fname, fspec),
                    "raw_spec": fspec,
                    "is_explicit_required": True,
                }
    elif isinstance(fields_val, list):
        for item in fields_val:
            if isinstance(item, str) and item not in ("case_id", "output_contract"):
                specs.setdefault(item, {
                    "expected_type": _infer_expected_type(item, None),
                    "raw_spec": None,
                    "is_explicit_required": True,
                })
            elif isinstance(item, dict):
                fname = str(item.get("name") or item.get("key") or item.get("field") or "").strip()
                if fname and fname not in ("case_id", "output_contract"):
                    specs[fname] = {
                        "expected_type": _infer_expected_type(fname, item),
                        "raw_spec": item,
                        "is_explicit_required": True,
                    }

    # 3. required_top_level_fields / required_fields / required
    req_lists = []
    for rk in ("required_top_level_fields", "required_fields", "required"):
        rv = original_contract.get(rk)
        if isinstance(rv, list):
            req_lists.extend(rv)
    if isinstance(original_contract.get("schema"), dict) and isinstance(original_contract["schema"].get("required"), list):
        req_lists.extend(original_contract["schema"]["required"])

    for fname in req_lists:
        if not isinstance(fname, str) or fname in ("case_id", "output_contract"):
            continue
        if fname in specs:
            specs[fname]["is_explicit_required"] = True
        else:
            raw_v = original_contract.get(fname)
            specs[fname] = {
                "expected_type": _infer_expected_type(fname, raw_v),
                "raw_spec": raw_v,
                "is_explicit_required": True,
            }

    # 4. Flat description dict keys
    non_meta_items = [
        (k, v)
        for k, v in original_contract.items()
        if isinstance(k, str) and k not in _META_CONTRACT_KEYS and k not in ("case_id", "output_contract")
    ]
    for fname, raw_v in non_meta_items:
        if fname in specs:
            continue
        specs[fname] = {
            "expected_type": _infer_expected_type(fname, raw_v),
            "raw_spec": raw_v,
            "is_explicit_required": True,
        }

    return specs


def _normalize_contract_key(key: str) -> str:
    return re.sub(r"[\W_]+", "_", key.strip().lower()).strip("_")


def _lookup_semantic_value(
    field_name: str,
    semantic_pool: dict[str, Any],
) -> tuple[bool, Any]:
    """Resolve only exact keys and explicitly registered aliases."""
    if field_name in semantic_pool:
        return True, semantic_pool[field_name]
    norm = _normalize_contract_key(field_name)
    if norm in semantic_pool:
        return True, semantic_pool[norm]
    canon = _SEMANTIC_ALIAS_TO_CANON.get(norm)
    if canon and canon in semantic_pool:
        return True, semantic_pool[canon]
    return False, None


def _coerce_to_contract_type(value: Any, expected_type: str) -> Any:
    """Coerce a resolved domain value into the exact JSON type expected by output_contract."""
    if expected_type in ("any", ""):
        return value

    if expected_type == "string":
        if isinstance(value, str):
            return value
        if value is None:
            return ""
        if isinstance(value, list):
            parts = []
            for item in value:
                if isinstance(item, dict):
                    parts.append("; ".join(f"{k}: {v}" for k, v in item.items() if v not in ("", None, [])))
                else:
                    parts.append(str(item))
            return "\n".join(p for p in parts if p)
        if isinstance(value, dict):
            return json.dumps(value, ensure_ascii=False)
        return str(value)

    if expected_type == "array":
        if isinstance(value, list):
            return value
        if value is None:
            return []
        if isinstance(value, dict):
            # Smart list projections for known structured dicts
            if "input_files_read" in value and isinstance(value["input_files_read"], list):
                return list(value["input_files_read"])
            if "execution_commands" in value or "execution_order" in value:
                items_out: list[str] = []
                for k in ("code_and_config_version", "environment_setup", "data_acquisition_and_prep"):
                    if value.get(k):
                        items_out.append(f"{k}: {value[k]}")
                for cmd in value.get("execution_commands", []):
                    if isinstance(cmd, dict):
                        items_out.append(f"[{cmd.get('stage', 'run')}] {cmd.get('command_or_action', '')}")
                for step in value.get("execution_order", []):
                    items_out.append(str(step))
                return items_out
            if "items" in value and isinstance(value["items"], list):
                return list(value["items"])
            return [{"key": k, "value": v} for k, v in value.items()]
        if isinstance(value, str):
            lines = [ln.strip() for ln in value.splitlines() if ln.strip()]
            return lines if lines else []
        return [value]

    if expected_type == "object":
        if isinstance(value, dict):
            return value
        if value is None:
            return {}
        if isinstance(value, list):
            return {"count": len(value), "items": value}
        return {"value": value}

    if expected_type == "boolean":
        if isinstance(value, bool):
            return value
        if isinstance(value, (int, float)):
            return bool(value)
        if isinstance(value, str):
            sl = value.strip().lower()
            if sl in ("true", "1", "yes", "on", "pass", "passed"):
                return True
            if sl in ("false", "0", "no", "off", "fail", "failed"):
                return False
        return None

    if expected_type == "integer":
        if isinstance(value, bool):
            return int(value)
        if isinstance(value, int):
            return value
        if isinstance(value, float):
            return int(value)
        if isinstance(value, (list, dict)):
            return len(value)
        try:
            return int(float(str(value).strip()))
        except (ValueError, OverflowError):
            return None

    if expected_type == "number":
        if isinstance(value, bool):
            return float(int(value))
        if isinstance(value, (int, float)):
            return float(value)
        if isinstance(value, (list, dict)):
            return float(len(value))
        try:
            return float(str(value).strip())
        except (ValueError, OverflowError):
            return None

    return value


def _trim_nested_strings(obj: Any, cap: int) -> Any:
    if isinstance(obj, str):
        return obj if len(obj) <= cap else obj[:cap].rstrip() + "..."
    if isinstance(obj, list):
        return [_trim_nested_strings(x, cap) for x in obj]
    if isinstance(obj, dict):
        return {k: _trim_nested_strings(v, cap) for k, v in obj.items()}
    return obj


def _enforce_compact_result_json(merged: dict[str, Any], max_bytes: int = 58 * 1024) -> dict[str, Any]:
    """Compact optional data up to the budget allowed by the contract and result state."""
    def _byte_len(obj: Any) -> int:
        return len((json.dumps(obj, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))

    if _byte_len(merged) <= max_bytes:
        return merged

    original_contract = merged.get("output_contract")
    protected = _RESULT_STATE_KEYS | {"deliverables"} | _extract_contract_field_specs(original_contract).keys()
    if isinstance(original_contract, dict):
        protected |= original_contract.keys()
    protected_size = _byte_len({key: value for key, value in merged.items() if key in protected})
    if protected_size >= max_bytes:
        # When protected fields exceed the target on their own, budget the remaining data separately.
        max_bytes += protected_size
        if _byte_len(merged) <= max_bytes:
            return merged
    out = copy.deepcopy(merged)
    # Pass 1: cap long top-level string fields (> 4000 chars) with clean pointer to sibling manuscript file
    for cap in (4000, 1800, 800, 320):
        if _byte_len(out) <= max_bytes:
            return out
        for k, v in list(out.items()):
            if k in protected:
                continue
            if isinstance(v, str) and len(v) > cap:
                out[k] = v[:cap].rstrip() + "\n\n[Compacted in result.json; see sibling deliverable files in /app/output/]"

    # Pass 2: trim overly verbose list items while preserving structure and count
    for max_items in (25, 12, 6):
        if _byte_len(out) <= max_bytes:
            return out
        for k, v in list(out.items()):
            if k in protected:
                continue
            if isinstance(v, list) and len(v) > max_items:
                out[k] = v[:max_items]

    # Pass 3: compact nested string fields inside dicts/lists while keeping all top-level keys intact
    for nested_cap in (240, 120, 64):
        if _byte_len(out) <= max_bytes:
            return out
        for k, v in list(out.items()):
            if k in protected:
                continue
            if isinstance(v, (dict, list)):
                out[k] = _trim_nested_strings(v, nested_cap)

    # Pass 4: aggressive list truncation if still over budget
    for max_items in (3, 1):
        if _byte_len(out) <= max_bytes:
            return out
        for k, v in list(out.items()):
            if k in protected:
                continue
            if isinstance(v, list) and len(v) > max_items:
                out[k] = v[:max_items]

    # Pass 5: hard ceiling fallback (cap remaining top-level strings & large dicts while preserving immutable keys)
    for tight_cap in (120, 48, 16):
        if _byte_len(out) <= max_bytes:
            return out
        for k, v in list(out.items()):
            if k in protected:
                continue
            if isinstance(v, str) and len(v) > tight_cap:
                out[k] = v[:tight_cap].rstrip() + "..."
            elif isinstance(v, dict) and len(v) > 12:
                kept = dict(list(v.items())[:12])
                kept["_compacted_total_keys"] = len(v)
                out[k] = kept

    return out


def _align_verdict_to_pipe_enum(verdict_val: str, raw_spec: Any) -> str:
    """Align an auto-mapped verdict token ('pass'|'partial'|'fail') with a pipe-enum contract spec if applicable."""
    if not isinstance(raw_spec, str) or not _PIPE_ENUM_PLACEHOLDER_RE.match(raw_spec.strip()):
        return verdict_val
    options = [opt.strip() for opt in raw_spec.split("|") if opt.strip()]
    low_map = {o.lower(): o for o in options}
    v_low = str(verdict_val).strip().lower()
    if v_low in low_map:
        return low_map[v_low]
    synonym_groups = {
        "pass": ("pass", "passed", "supported", "verified", "ok", "yes", "complete", "completed"),
        "partial": ("partial", "uncertain", "incomplete", "needs_review", "warning", "unknown"),
        "fail": ("fail", "failed", "unsupported", "rejected", "no", "error"),
    }
    for syns in synonym_groups.values():
        if v_low in syns:
            for cand in syns:
                if cand in low_map:
                    return low_map[cand]
    return verdict_val


def preserve_output_contract(
    case_data: dict[str, Any],
    result_payload: dict[str, Any],
    contract_values: dict[str, Any] | None = None,
    semantic_pool: dict[str, Any] | None = None,
    max_result_bytes: int = 58 * 1024,
) -> dict[str, Any]:
    """Preserve the input contract and mark fields that still need grounded answers."""
    merged: dict[str, Any] = {}
    case_data = case_data if isinstance(case_data, dict) else {}
    case_id = str(case_data.get("case_id") or result_payload.get("case_id") or "unknown_case")
    raw_oc = case_data.get("output_contract")
    original_contract: Any = copy.deepcopy(raw_oc) if raw_oc is not None else {}

    merged["case_id"] = case_id
    merged["status"] = result_payload.get("status", "partial")
    merged["output_contract"] = original_contract

    # Copy canonical result payload fields first
    for k, v in result_payload.items():
        if k in ("case_id", "output_contract"):
            continue
        merged[k] = copy.deepcopy(v)

    _status_val = str(merged.get("status") or "partial").strip().lower()
    _audit_ok = bool((merged.get("audit_summary") or {}).get("passed", False))
    _default_verdict = (
        "pass"
        if (_audit_ok or _status_val in ("completed", "completed_with_author_confirmations"))
        else ("fail" if _status_val == "failed" else "partial")
    )

    # Build combined semantic pool from explicit semantic_pool + result_payload canonical keys
    pool: dict[str, Any] = {
        "summary": merged.get("summary", ""),
        "deliverables": merged.get("deliverables", []),
        "artifacts": merged.get("deliverables", []),
        "sources": merged.get("sources_and_provenance", {}),
        "sources_and_provenance": merged.get("sources_and_provenance", {}),
        "uncertainty": merged.get("uncertainty", merged.get("uncertainties_and_gaps", [])),
        "uncertainties_and_gaps": merged.get("uncertainties_and_gaps", []),
        "gap_inquiries": merged.get("uncertainties_and_gaps", []),
        "unreported": merged.get("uncertainties_and_gaps", merged.get("uncertainty", [])),
        "manual_review_items": merged.get("manual_review_items", merged.get("uncertainties_and_gaps", [])),
        "conflicts": merged.get("conflicts", []),
        "change_records": merged.get("change_records", []),
        "audit_summary": merged.get("audit_summary", {}),
        "audit_passed": _audit_ok,
        "verdict": _default_verdict,
    }
    if isinstance(semantic_pool, dict):
        for sk, sv in semantic_pool.items():
            pool[sk] = copy.deepcopy(sv)
    pool.update({key: merged[key] for key in _RESULT_STATE_KEYS if key in merged})

    # Ensure evidence_locations has a clean grounded fallback if not explicitly passed in semantic_pool
    if "evidence_locations" not in pool:
        derived_ev: list[dict[str, Any]] = []
        pt_rows = pool.get("parameter_table")
        if isinstance(pt_rows, list):
            for row in pt_rows[:30]:
                if isinstance(row, dict) and row.get("source_locator"):
                    loc = str(row["source_locator"])
                    derived_ev.append({
                        "source_id": loc.split(":", 1)[0].split("#", 1)[0],
                        "locator": loc,
                        "quote": f"{row.get('name', row.get('canonical_key', ''))}={row.get('value', '')}".strip(),
                    })
        if not derived_ev and isinstance(pool.get("sources"), dict):
            for src_path in (pool["sources"].get("input_files_read") or [])[:30]:
                derived_ev.append({"source_id": str(src_path), "locator": str(src_path), "quote": ""})
        pool["evidence_locations"] = derived_ev

    override_map = contract_values if isinstance(contract_values, dict) else {}
    field_specs = _extract_contract_field_specs(original_contract)
    for fname, spec in field_specs.items():
        if fname in _RESULT_STATE_KEYS and fname in merged:
            continue
        expected_type = spec["expected_type"]
        raw_spec = spec["raw_spec"]

        # Priority 1: Explicit --contract-values override
        if fname in override_map:
            override = copy.deepcopy(override_map[fname])
            merged[fname] = override if _is_payload_placeholder(override) else _coerce_to_contract_type(override, expected_type)
            continue

        # Priority 2: Already populated cleanly in result_payload (non-null, non-placeholder)
        if (
            fname in result_payload
            and not _is_payload_placeholder(result_payload[fname])
            and not _matches_contract_template(result_payload[fname], raw_spec, fname)
        ):
            merged[fname] = _coerce_to_contract_type(merged[fname], expected_type)
            continue

        # Stable tags and concrete literal defaults precede automatic mapping.
        is_ph_spec = is_placeholder_descriptor(raw_spec, fname) or _contains_placeholder_sentinel(raw_spec)
        canon = _SEMANTIC_ALIAS_TO_CANON.get(_normalize_contract_key(fname))
        if not is_ph_spec:
            is_strict_literal = (
                _is_literal_tag_key(fname)
                or isinstance(raw_spec, (bool, int, float))
                or (isinstance(raw_spec, str) and raw_spec.strip().lower() in _REAL_STATUS_VALUES)
                or (isinstance(raw_spec, list) and canon != "output_files")
            )
            if is_strict_literal:
                merged[fname] = copy.deepcopy(raw_spec)
                continue

        found, sem_val = _lookup_semantic_value(fname, pool)
        if found and sem_val is not None:
            if _normalize_contract_key(fname) in ("verdict", "overall_verdict", "audit_verdict") and isinstance(sem_val, str):
                sem_val = _align_verdict_to_pipe_enum(sem_val, raw_spec)
            merged[fname] = _coerce_to_contract_type(copy.deepcopy(sem_val), expected_type)
            continue

        # Retain literal strings supplied in flat contracts.
        if raw_spec is not None and not isinstance(raw_spec, dict) and not is_ph_spec:
            merged[fname] = copy.deepcopy(raw_spec)
            continue

        # An unanswered field stays visible as null until it has a grounded value.
        merged.setdefault(fname, None)

    # Apply any additional keys provided via --contract-values even if not listed in output_contract
    for ok, ov in override_map.items():
        if ok in _RESULT_STATE_KEYS or ok in field_specs or ov is None:
            continue
        merged[ok] = copy.deepcopy(ov)

    pending_fields = sorted(fname for fname in field_specs if merged.get(fname) is None)
    if pending_fields and "audit_summary" not in merged:
        merged["audit_summary"] = {}
    if isinstance(merged.get("audit_summary"), dict):
        if pending_fields:
            merged["audit_summary"]["pending_contract_fields"] = pending_fields
        else:
            merged["audit_summary"].pop("pending_contract_fields", None)

    return _enforce_compact_result_json(merged, max_bytes=max_result_bytes)


def find_contract_placeholder_leaks(
    case_data: dict[str, Any] | None,
    result_dict: dict[str, Any],
) -> list[str]:
    """Locate missing answers, strict sentinels, and unchanged templates in contract fields."""
    leaks: list[str] = []
    if not isinstance(case_data, dict) or not isinstance(result_dict, dict):
        return leaks
    orig_contract = case_data.get("output_contract")
    if orig_contract is None:
        return leaks

    field_specs = _extract_contract_field_specs(orig_contract)
    for fname, spec in field_specs.items():
        if fname not in result_dict:
            leaks.append(f"Missing contract field: {fname}")
            continue
        val = result_dict[fname]
        if val is None:
            leaks.append(f"Contract field '{fname}' is unanswered")
        elif _is_payload_placeholder(val):
            leaks.append(f"Contract field '{fname}' is blank or contains a placeholder sentinel")
        elif _matches_contract_template(val, spec["raw_spec"], fname):
            leaks.append(f"Contract field '{fname}' still contains an input template")
    return leaks


def synchronize_audit_aliases(case_data: dict[str, Any], result: dict[str, Any]) -> None:
    """Keep requested audit aliases consistent with the final verification result."""
    specs = _extract_contract_field_specs(case_data.get("output_contract"))
    values = {
        "audit_passed": result["audit_summary"]["passed"],
        "audit_summary": result["audit_summary"],
        "verification": result["verification"],
        "output_contract_integrity": result["verification"]["output_contract_integrity"],
        "verification_status": result["verification"]["status"],
    }
    for field in result:
        norm = _normalize_contract_key(field)
        canon = _SEMANTIC_ALIAS_TO_CANON.get(norm, norm)
        spec = specs.get(field, {})
        if norm in AUDIT_BOOL_ALIASES:
            result[field] = values["audit_passed"]
        elif field not in _RESULT_STATE_KEYS and canon in values:
            result[field] = _coerce_to_contract_type(values[canon], spec.get("expected_type", "any"))
        elif canon == "verdict" and not values["audit_passed"]:
            result[field] = _align_verdict_to_pipe_enum("fail", spec.get("raw_spec"))


_OUTPUT_FILE_EXTS = (".md", ".tex", ".docx", ".csv", ".json")
_IGNORED_FILENAMES = frozenset({
    "result.json", "case.json", "task.md", "manifest.json", "resources.yaml",
    "material.json", "primary-material.json", "secondary-material.json",
    "corpus-manifest.json", "extracted_facts.json", "conflicts_and_gaps.json",
    "methods_experiments_draft.json", "contract_values.json",
})
_TASK_FILENAME_RE = re.compile(
    r"(?<![A-Za-z0-9_./-])(?:/app/output/|output/)([A-Za-z0-9_\-\u4e00-\u9fff./\\]+?\.(?:md|tex|docx|csv|json))(?![A-Za-z0-9_./\\-])"
    r"|[`\"'「《]([^`\"'「《」》\r\n]+?\.(?:md|tex|docx|csv|json))[`\"'」》]",
    re.IGNORECASE,
)
_TASK_OUTPUT_INTENT_RE = re.compile(
    r"(output|save|write|export|deliver|generate|create|produce|target|file|输出|保存|写入|生成|交付|产出|导出|文件)",
    re.IGNORECASE,
)


def normalize_output_path(candidate: str) -> str | None:
    """Return a portable, relative deliverable path rooted under the output directory."""
    raw = candidate.strip().strip("`\"'()[]").replace("\\", "/").removeprefix("/app/output/")
    if not raw or len(raw) > 120 or re.search(r'[\x00-\x1f:<>|*?"]', raw):
        return None
    parts = raw.removeprefix("./").split("/")
    if any(
        not part or part.startswith(".") or part.endswith((" ", ".")) or PureWindowsPath(part).is_reserved()
        for part in parts
    ):
        return None
    normalized = "/".join(parts)
    if Path(normalized).suffix.lower() not in _OUTPUT_FILE_EXTS:
        return None
    return normalized


def extract_explicit_output_filenames(
    case_data: dict[str, Any],
    task_text: str = "",
    excluded_names: set[str] | None = None,
) -> list[str]:
    """Discover explicit deliverable filenames declared in case.json or task.md."""
    excluded = {n.lower() for n in _IGNORED_FILENAMES}
    if excluded_names:
        excluded.update(n.lower() for n in excluded_names)

    found: list[str] = []

    def _register(candidate: str) -> None:
        name = normalize_output_path(candidate)
        if name and name.lower() not in excluded and name not in found:
            found.append(name)

    def _walk_case(obj: Any, key_hint: str = "") -> None:
        if isinstance(obj, dict):
            for k, v in obj.items():
                kl = str(k).lower()
                if kl in ("materials", "artifacts", "inputs", "input_files", "source_files", "files", "$schema", "$id"):
                    continue
                _walk_case(v, kl)
        elif isinstance(obj, list):
            for item in obj:
                _walk_case(item, key_hint)
        elif isinstance(obj, str):
            if any(h in key_hint for h in ("output", "manuscript", "target", "file", "deliver", "export", "path", "draft")) or "/" in obj:
                if any(obj.lower().strip().endswith(ext) for ext in _OUTPUT_FILE_EXTS):
                    _register(obj)

    contract = case_data.get("output_contract")
    _walk_case(contract, "output")
    for top_k in ("primary_output", "manuscript_path", "target_file", "filename", "output_file", "output_files",
                  "deliverable_files", "expected_outputs"):
        _walk_case(case_data.get(top_k), top_k)

    # Scan task.md lines with explicit /app/output/ path or output-intent cues
    for line in (task_text or "").splitlines():
        for m in _TASK_FILENAME_RE.finditer(line):
            direct_path, quoted_name = m.group(1), m.group(2)
            if direct_path:
                _register(direct_path)
            elif quoted_name and _TASK_OUTPUT_INTENT_RE.search(line):
                _register(quoted_name)

    return found
