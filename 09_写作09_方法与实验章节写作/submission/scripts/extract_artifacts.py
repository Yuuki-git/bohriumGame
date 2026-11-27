#!/usr/bin/env python3
"""Stage 2: Multi-modal ground-truth fact extraction, cross-artifact conflict detection, and gap analysis."""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse
import ast
import configparser
import csv
import io
import json
from pathlib import Path
import re
import tomllib
from typing import Any

from common import (
    atomic_write_json,
    canonicalize_param_key,
    get_param_display_meta,
    load_json,
    parse_scientific_value,
    read_text_resilient,
    utc_now_iso,
    values_scientifically_equal,
)

try:
    import yaml  # type: ignore
except ImportError:  # pragma: no cover
    yaml = None

AUTHORITY_RANK: dict[str, int] = {
    "execution_log": 1,
    "cli_script": 2,
    "config_file": 3,
    "env_spec": 3,
    "code_default": 4,
    "prose_or_draft_note": 5,
}


class FactCollector:
    """Deterministic accumulator for source-grounded facts."""

    def __init__(self) -> None:
        self.facts: list[dict[str, Any]] = []
        self._counter = 0

    def add(
        self,
        *,
        fact_type: str,
        canonical_key: str,
        raw_key: str,
        value: Any,
        unit: str = "-",
        target_scope: str = "global",
        source_file: str,
        locator: str,
        authority_tier: str,
        snippet: str = "",
    ) -> str:
        self._counter += 1
        fact_id = f"FACT_{self._counter:04d}"
        self.facts.append({
            "fact_id": fact_id,
            "fact_type": fact_type,
            "canonical_key": canonical_key,
            "raw_key": raw_key,
            "value": value,
            "unit": unit,
            "target_scope": target_scope,
            "source_file": source_file,
            "locator": locator,
            "authority_tier": authority_tier,
            "snippet": snippet.strip()[:240],
        })
        return fact_id


# ---------------------------------------------------------------------------
# Helper: Extract text from PDF and DOCX resiliently
# ---------------------------------------------------------------------------

def _extract_pdf_text(path: Path) -> tuple[list[tuple[str, str]], str | None]:
    """Return list of (page_locator, text) and optional warning."""
    pages: list[tuple[str, str]] = []
    try:
        import pymupdf  # type: ignore

        doc = pymupdf.open(str(path))
        for idx, page in enumerate(doc, start=1):
            pages.append((f"page_{idx}", page.get_text("text") or ""))
        doc.close()
        return pages, None
    except Exception as first_err:
        try:
            from pypdf import PdfReader  # type: ignore

            reader = PdfReader(str(path))
            for idx, page in enumerate(reader.pages, start=1):
                pages.append((f"page_{idx}", page.extract_text() or ""))
            return pages, None
        except Exception as second_err:
            return [], f"Unreadable PDF ({first_err}; fallback: {second_err})"


def _extract_docx_text(path: Path) -> tuple[list[tuple[str, str]], str | None]:
    """Return list of (section_locator, text) from .docx paragraphs and tables."""
    blocks: list[tuple[str, str]] = []
    try:
        import docx  # type: ignore

        document = docx.Document(str(path))
        for idx, para in enumerate(document.paragraphs, start=1):
            txt = para.text.strip()
            if txt:
                blocks.append((f"para_{idx}", txt))
        for t_idx, table in enumerate(document.tables, start=1):
            for r_idx, row in enumerate(table.rows, start=1):
                cells = [c.text.strip().replace("\n", " ") for c in row.cells]
                if any(cells):
                    blocks.append((f"table_{t_idx}_row_{r_idx}", " | ".join(cells)))
        return blocks, None
    except Exception as exc:
        return [], f"Unreadable DOCX ({exc})"


# ---------------------------------------------------------------------------
# 1. Python AST & Regex Extractor
# ---------------------------------------------------------------------------

def _ast_literal_or_str(node: ast.AST | None, source_text: str) -> tuple[Any, bool]:
    """Extract literal value from AST node; preserve exact source string for floats like 1e-4."""
    if node is None:
        return None, False
    seg = ast.get_source_segment(source_text, node)
    try:
        val = ast.literal_eval(node)
        if isinstance(val, float) and seg and ("e" in seg.lower()):
            return seg.strip(), True
        if isinstance(val, (int, float, str, bool, list, tuple)):
            if isinstance(val, tuple):
                val = list(val)
            return val, True
    except Exception:
        pass
    if seg and len(seg) <= 80:
        return seg.strip(), False
    return None, False


def _extract_python_file(path: Path, rel_file: str, collector: FactCollector, warnings: list[dict[str, str]]) -> None:
    text, _, warn = read_text_resilient(path)
    if text is None:
        warnings.append({"file": rel_file, "reason": warn or "Unreadable Python file"})
        return
    lines = text.splitlines()

    try:
        tree = ast.parse(text, filename=rel_file)
    except SyntaxError as exc:
        warnings.append({"file": rel_file, "reason": f"Python syntax error at line {exc.lineno}: {exc.msg}"})
        _extract_prose_and_kv_lines(lines, rel_file, "code_default", collector)
        return

    # Track top-level functions and classes as candidate method steps
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            doc = ast.get_docstring(node) or ""
            lineno = getattr(node, "lineno", 1)
            collector.add(
                fact_type="pipeline_symbol",
                canonical_key=node.name.lower(),
                raw_key=node.name,
                value=doc.splitlines()[0] if doc else node.name,
                unit="-",
                target_scope="method_pipeline",
                source_file=rel_file,
                locator=f"{rel_file}:{lineno}",
                authority_tier="code_default",
                snippet=lines[lineno - 1] if 1 <= lineno <= len(lines) else node.name,
            )
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                # Inspect default arguments on pipeline/training functions
                args_list = node.args.args
                defaults = node.args.defaults
                offset = len(args_list) - len(defaults)
                for arg_node, def_node in zip(args_list[offset:], defaults):
                    val, is_lit = _ast_literal_or_str(def_node, text)
                    if is_lit and val is not None and arg_node.arg not in ("self", "cls", "device", "verbose"):
                        canon = canonicalize_param_key(arg_node.arg)
                        _, _, def_unit = get_param_display_meta(canon)
                        dline = getattr(def_node, "lineno", lineno)
                        collector.add(
                            fact_type="parameter",
                            canonical_key=canon,
                            raw_key=arg_node.arg,
                            value=val,
                            unit=def_unit,
                            target_scope=f"func:{node.name}",
                            source_file=rel_file,
                            locator=f"{rel_file}:{dline}",
                            authority_tier="code_default",
                            snippet=lines[dline - 1] if 1 <= dline <= len(lines) else "",
                        )

        # Module-level constant assignments (e.g., DEFAULT_LR = 1e-4)
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            var_name = node.targets[0].id
            val, is_lit = _ast_literal_or_str(node.value, text)
            if is_lit and val is not None and not var_name.startswith("_"):
                canon = canonicalize_param_key(var_name)
                if canon != var_name.lower() or var_name.isupper():
                    _, _, def_unit = get_param_display_meta(canon)
                    lineno = getattr(node, "lineno", 1)
                    collector.add(
                        fact_type="parameter",
                        canonical_key=canon,
                        raw_key=var_name,
                        value=val,
                        unit=def_unit,
                        target_scope="global",
                        source_file=rel_file,
                        locator=f"{rel_file}:{lineno}",
                        authority_tier="code_default",
                        snippet=lines[lineno - 1] if 1 <= lineno <= len(lines) else "",
                    )

    # Walk all calls for argparse, seeds, optimizers, schedulers, losses, dataloaders
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef):
            for stmt in node.body:
                if isinstance(stmt, ast.AnnAssign) and isinstance(stmt.target, ast.Name) and stmt.value is not None:
                    val, is_lit = _ast_literal_or_str(stmt.value, text)
                    if is_lit and val is not None:
                        canon = canonicalize_param_key(stmt.target.id)
                        _, _, def_unit = get_param_display_meta(canon)
                        sline = getattr(stmt, "lineno", 1)
                        collector.add(
                            fact_type="parameter",
                            canonical_key=canon,
                            raw_key=stmt.target.id,
                            value=val,
                            unit=def_unit,
                            target_scope="global",
                            source_file=rel_file,
                            locator=f"{rel_file}:{sline}",
                            authority_tier="code_default",
                            snippet=lines[sline - 1] if 1 <= sline <= len(lines) else "",
                        )

        if not isinstance(node, ast.Call):
            continue
        func_seg = ast.get_source_segment(text, node.func) or ""
        func_leaf = func_seg.split(".")[-1]
        lineno = getattr(node, "lineno", 1)
        snip = lines[lineno - 1] if 1 <= lineno <= len(lines) else func_seg

        # 1) argparse.add_argument("--lr", default=1e-4, ...)
        if func_leaf == "add_argument" and node.args:
            flag_names = []
            for a in node.args:
                v, ok = _ast_literal_or_str(a, text)
                if ok and isinstance(v, str) and v.startswith("-"):
                    flag_names.append(v)
            kw_map = {kw.arg: kw.value for kw in node.keywords if kw.arg}
            if flag_names and "default" in kw_map:
                def_val, is_lit = _ast_literal_or_str(kw_map["default"], text)
                if is_lit and def_val is not None:
                    primary_flag = sorted(flag_names, key=len)[-1]
                    canon = canonicalize_param_key(primary_flag)
                    if primary_flag.lstrip("-").lower() not in ("config", "output", "output-dir", "data-dir", "device"):
                        _, _, def_unit = get_param_display_meta(canon)
                        collector.add(
                            fact_type="parameter",
                            canonical_key=canon,
                            raw_key=primary_flag,
                            value=def_val,
                            unit=def_unit,
                            target_scope="global",
                            source_file=rel_file,
                            locator=f"{rel_file}:{lineno}",
                            authority_tier="code_default",
                            snippet=snip,
                        )

        # 2) Seed calls
        if func_leaf in ("manual_seed", "manual_seed_all", "seed", "seed_everything", "set_seed"):
            if node.args:
                s_val, is_lit = _ast_literal_or_str(node.args[0], text)
                if is_lit and isinstance(s_val, int):
                    collector.add(
                        fact_type="parameter",
                        canonical_key="random_seed",
                        raw_key=func_seg,
                        value=s_val,
                        unit="-",
                        target_scope="global",
                        source_file=rel_file,
                        locator=f"{rel_file}:{lineno}",
                        authority_tier="code_default",
                        snippet=snip,
                    )
                else:
                    collector.add(
                        fact_type="seed_mechanism",
                        canonical_key="seed_call",
                        raw_key=func_seg,
                        value=str(s_val or "dynamic_seed_arg"),
                        unit="-",
                        target_scope="global",
                        source_file=rel_file,
                        locator=f"{rel_file}:{lineno}",
                        authority_tier="code_default",
                        snippet=snip,
                    )

        # 3) Optimizers & Schedulers & Loss functions
        if func_leaf in ("AdamW", "Adam", "SGD", "RMSprop", "Adagrad", "Lion"):
            collector.add(
                fact_type="parameter",
                canonical_key="optimizer",
                raw_key="optimizer",
                value=func_leaf,
                unit="-",
                target_scope="training",
                source_file=rel_file,
                locator=f"{rel_file}:{lineno}",
                authority_tier="code_default",
                snippet=snip,
            )
            for kw in node.keywords:
                if kw.arg in ("lr", "weight_decay", "betas", "eps", "momentum"):
                    kv, is_lit = _ast_literal_or_str(kw.value, text)
                    if is_lit and kv is not None:
                        canon = canonicalize_param_key(kw.arg)
                        _, _, def_unit = get_param_display_meta(canon)
                        collector.add(
                            fact_type="parameter",
                            canonical_key=canon,
                            raw_key=f"{func_leaf}.{kw.arg}",
                            value=kv,
                            unit=def_unit,
                            target_scope="global",
                            source_file=rel_file,
                            locator=f"{rel_file}:{lineno}",
                            authority_tier="code_default",
                            snippet=snip,
                        )

        if func_leaf in (
            "CosineAnnealingLR", "CosineAnnealingWarmRestarts", "OneCycleLR",
            "StepLR", "MultiStepLR", "LinearLR", "ReduceLROnPlateau",
        ):
            collector.add(
                fact_type="parameter",
                canonical_key="scheduler",
                raw_key="scheduler",
                value=func_leaf,
                unit="-",
                target_scope="training",
                source_file=rel_file,
                locator=f"{rel_file}:{lineno}",
                authority_tier="code_default",
                snippet=snip,
            )
            for kw in node.keywords:
                if kw.arg:
                    kv, is_lit = _ast_literal_or_str(kw.value, text)
                    if is_lit and kv is not None:
                        canon = canonicalize_param_key(kw.arg)
                        _, _, def_unit = get_param_display_meta(canon)
                        collector.add(
                            fact_type="parameter",
                            canonical_key=canon,
                            raw_key=f"{func_leaf}.{kw.arg}",
                            value=kv,
                            unit=def_unit,
                            target_scope="scheduler",
                            source_file=rel_file,
                            locator=f"{rel_file}:{lineno}",
                            authority_tier="code_default",
                            snippet=snip,
                        )

        if func_leaf.endswith("Loss") or func_leaf in ("cross_entropy", "mse_loss", "l1_loss", "binary_cross_entropy_with_logits"):
            collector.add(
                fact_type="component",
                canonical_key="loss_function",
                raw_key="loss_function",
                value=func_leaf,
                unit="-",
                target_scope="training",
                source_file=rel_file,
                locator=f"{rel_file}:{lineno}",
                authority_tier="code_default",
                snippet=snip,
            )

        if func_leaf == "DataLoader":
            kw_dict = {kw.arg: _ast_literal_or_str(kw.value, text) for kw in node.keywords if kw.arg}
            shuffle_val = kw_dict.get("shuffle", (None, False))[0]
            loader_scope = "training_loader" if shuffle_val is True else "eval_loader"
            collector.add(
                fact_type="regime_evidence",
                canonical_key="dataloader",
                raw_key="DataLoader",
                value=f"DataLoader(shuffle={shuffle_val})",
                unit="-",
                target_scope=loader_scope,
                source_file=rel_file,
                locator=f"{rel_file}:{lineno}",
                authority_tier="code_default",
                snippet=snip,
            )


# ---------------------------------------------------------------------------
# 2. Shell / CLI Script Extractor
# ---------------------------------------------------------------------------

_CLI_CMD_RE = re.compile(r"^\s*(?:CUDA_VISIBLE_DEVICES=\S+\s+)?(?:python3?|torchrun|accelerate|bash|sh|Rscript)\b.*$")
_CLI_FLAG_KV_RE = re.compile(r"(--[A-Za-z0-9_\-]+)(?:\s+|=)([^\s\\;|&\"']+)")


def _extract_cli_script(path: Path, rel_file: str, collector: FactCollector, warnings: list[dict[str, str]]) -> None:
    text, _, warn = read_text_resilient(path)
    if text is None:
        warnings.append({"file": rel_file, "reason": warn or "Unreadable CLI script"})
        return
    lines = text.splitlines()
    for idx, line in enumerate(lines, start=1):
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if _CLI_CMD_RE.match(stripped):
            collector.add(
                fact_type="cli_command",
                canonical_key="execution_command",
                raw_key="cli_command",
                value=stripped.rstrip("\\").strip(),
                unit="-",
                target_scope="reproducibility",
                source_file=rel_file,
                locator=f"{rel_file}:{idx}",
                authority_tier="cli_script",
                snippet=stripped,
            )
        for m in _CLI_FLAG_KV_RE.finditer(stripped):
            flag, raw_v = m.group(1), m.group(2)
            if raw_v.startswith("-"):
                continue
            canon = canonicalize_param_key(flag)
            if flag.lstrip("-").lower() in ("config", "output", "output-dir", "data-dir", "log-dir"):
                continue
            _, _, def_unit = get_param_display_meta(canon)
            collector.add(
                fact_type="parameter",
                canonical_key=canon,
                raw_key=flag,
                value=raw_v,
                unit=def_unit,
                target_scope="global",
                source_file=rel_file,
                locator=f"{rel_file}:{idx}",
                authority_tier="cli_script",
                snippet=stripped,
            )


# ---------------------------------------------------------------------------
# 3. Structured Config Extractor (YAML / JSON / TOML / INI / .env)
# ---------------------------------------------------------------------------

def _find_key_line(lines: list[str], leaf_key: str) -> int:
    pat = re.compile(rf"^\s*[\"']?{re.escape(leaf_key)}[\"']?\s*[:=]")
    for idx, ln in enumerate(lines, start=1):
        if pat.search(ln):
            return idx
    return 1


def _walk_mapping(
    obj: Any,
    prefix: str,
    lines: list[str],
    rel_file: str,
    collector: FactCollector,
) -> None:
    if isinstance(obj, dict):
        for k, v in obj.items():
            key_str = str(k)
            next_prefix = f"{prefix}.{key_str}" if prefix else key_str
            _walk_mapping(v, next_prefix, lines, rel_file, collector)
    elif isinstance(obj, (int, float, str, bool)) or (
        isinstance(obj, list) and obj and all(isinstance(x, (int, float, str)) for x in obj) and len(obj) <= 10
    ):
        leaf = prefix.split(".")[-1]
        lineno = _find_key_line(lines, leaf)
        canon = canonicalize_param_key(prefix)
        # Skip descriptive metadata fields that are not scientific parameters
        if leaf.lower() in ("name", "description", "author", "license", "output_dir", "save_dir", "log_dir", "path"):
            if "dataset" in prefix.lower() and leaf.lower() == "name":
                collector.add(
                    fact_type="dataset_stat",
                    canonical_key="dataset_name",
                    raw_key=prefix,
                    value=obj,
                    unit="-",
                    target_scope="dataset",
                    source_file=rel_file,
                    locator=f"{rel_file}:{lineno}#{prefix}",
                    authority_tier="config_file",
                    snippet=lines[lineno - 1] if 1 <= lineno <= len(lines) else f"{prefix}={obj}",
                )
            elif "version" in leaf.lower() and "dataset" in prefix.lower():
                collector.add(
                    fact_type="dataset_stat",
                    canonical_key="dataset_version",
                    raw_key=prefix,
                    value=obj,
                    unit="-",
                    target_scope="dataset",
                    source_file=rel_file,
                    locator=f"{rel_file}:{lineno}#{prefix}",
                    authority_tier="config_file",
                    snippet=lines[lineno - 1] if 1 <= lineno <= len(lines) else f"{prefix}={obj}",
                )
            return

        # Extract raw scalar string from line if exponential float (e.g., 1e-4)
        line_text = lines[lineno - 1] if 1 <= lineno <= len(lines) else ""
        val_out: Any = obj
        if isinstance(obj, float) and line_text:
            m_exp = re.search(r"[:=]\s*([+-]?\d+(?:\.\d+)?[eE][+-]?\d+)\b", line_text)
            if m_exp:
                val_out = m_exp.group(1)

        _, _, def_unit = get_param_display_meta(canon)
        scope = "global"
        top_section = prefix.split(".")[0].lower() if "." in prefix else ""
        if top_section in ("eval", "val", "validation", "test") and canon not in ("learning_rate", "batch_size", "random_seed"):
            scope = top_section
        elif "baseline" in prefix.lower():
            scope = f"baseline:{prefix.split('.')[0]}"

        collector.add(
            fact_type="parameter",
            canonical_key=canon,
            raw_key=prefix,
            value=val_out,
            unit=def_unit,
            target_scope=scope,
            source_file=rel_file,
            locator=f"{rel_file}:{lineno}#{prefix}",
            authority_tier="config_file",
            snippet=line_text or f"{prefix}: {val_out}",
        )


def _extract_config_file(path: Path, rel_file: str, collector: FactCollector, warnings: list[dict[str, str]]) -> None:
    text, _, warn = read_text_resilient(path)
    if text is None:
        warnings.append({"file": rel_file, "reason": warn or "Unreadable config file"})
        return
    lines = text.splitlines()
    suffix = path.suffix.lower()
    name_lower = path.name.lower()

    parsed: Any = None
    parse_err: str | None = None
    try:
        if suffix in (".yaml", ".yml"):
            if yaml is not None:
                parsed = yaml.safe_load(text)
            else:
                parse_err = "PyYAML unavailable; used line fallback"
        elif suffix == ".json":
            parsed = json.loads(text)
        elif suffix == ".toml":
            parsed = tomllib.loads(text)
        elif suffix in (".ini", ".cfg", ".conf"):
            cp = configparser.ConfigParser()
            cp.read_string(text)
            parsed = {sec: dict(cp.items(sec)) for sec in cp.sections()}
        elif name_lower == ".env" or suffix == ".env":
            env_map: dict[str, str] = {}
            for ln in lines:
                s = ln.strip()
                if s and not s.startswith("#") and "=" in s:
                    k, v = s.split("=", 1)
                    env_map[k.strip()] = v.strip().strip("'\"")
            parsed = env_map
    except Exception as exc:
        parse_err = f"Malformed config syntax in {rel_file}: {exc}"
        warnings.append({"file": rel_file, "reason": parse_err})

    if isinstance(parsed, dict):
        _walk_mapping(parsed, "", lines, rel_file, collector)
    else:
        _extract_prose_and_kv_lines(lines, rel_file, "config_file", collector)


# ---------------------------------------------------------------------------
# 4. Environment Specification Extractor
# ---------------------------------------------------------------------------

_REQ_PIN_RE = re.compile(r"^\s*([A-Za-z0-9_\-\.]+)\s*(==|>=|~=|<=)\s*([^\s;#]+)")


def _extract_env_spec(path: Path, rel_file: str, collector: FactCollector, warnings: list[dict[str, str]]) -> None:
    text, _, warn = read_text_resilient(path)
    if text is None:
        warnings.append({"file": rel_file, "reason": warn or "Unreadable env spec"})
        return
    lines = text.splitlines()
    name_lower = path.name.lower()

    if name_lower == "dockerfile":
        for idx, ln in enumerate(lines, start=1):
            m_from = re.match(r"^\s*FROM\s+(\S+)", ln, re.IGNORECASE)
            if m_from:
                collector.add(
                    fact_type="software_version",
                    canonical_key="container_base_image",
                    raw_key="FROM",
                    value=m_from.group(1),
                    unit="-",
                    target_scope="environment",
                    source_file=rel_file,
                    locator=f"{rel_file}:{idx}",
                    authority_tier="env_spec",
                    snippet=ln,
                )
        return

    for idx, ln in enumerate(lines, start=1):
        stripped = ln.strip().lstrip("-").strip()
        if not stripped or stripped.startswith("#"):
            continue
        m = _REQ_PIN_RE.match(stripped)
        if m:
            pkg, op, ver = m.group(1), m.group(2), m.group(3)
            collector.add(
                fact_type="software_version",
                canonical_key=f"pkg:{pkg.lower()}",
                raw_key=pkg,
                value=f"{op}{ver}" if op != "==" else ver,
                unit="-",
                target_scope="environment",
                source_file=rel_file,
                locator=f"{rel_file}:{idx}",
                authority_tier="env_spec",
                snippet=ln,
            )
        else:
            m_conda = re.match(r"^([A-Za-z0-9_\-\.]+)=([0-9][A-Za-z0-9_\.\+\-]*)$", stripped)
            if m_conda:
                pkg, ver = m_conda.group(1), m_conda.group(2)
                collector.add(
                    fact_type="software_version",
                    canonical_key=f"pkg:{pkg.lower()}",
                    raw_key=pkg,
                    value=ver,
                    unit="-",
                    target_scope="environment",
                    source_file=rel_file,
                    locator=f"{rel_file}:{idx}",
                    authority_tier="env_spec",
                    snippet=ln,
                )


# ---------------------------------------------------------------------------
# 5. Execution Log, CSV/TSV/JSONL & Prose/Protocol Extractor
# ---------------------------------------------------------------------------

_GPU_RE = re.compile(
    r"((?:\d+\s*[x×]\s*)?(?:NVIDIA|Tesla|GeForce|RTX|GTX|A100|H100|V100|L40S?|A6000)[A-Za-z0-9\-\s]*(?:\d+\s*GB)?)",
    re.IGNORECASE,
)
_CPU_RE = re.compile(r"((?:Intel\s+Xeon|AMD\s+EPYC|Apple\s+M[1-4])[A-Za-z0-9\-\s@\.]+)", re.IGNORECASE)
_SW_VER_RE = re.compile(
    r"\b(PyTorch|Python|CUDA|cuDNN|TensorFlow|JAX|scikit-learn|NumPy|SciPy|LAMMPS|GROMACS|VASP)\s*[:=vV]?\s*(\d+\.\d+(?:\.\d+)?(?:\+[A-Za-z0-9\.]+)?)",
    re.IGNORECASE,
)
_MULTI_SEED_RE = re.compile(
    r"(?:(\d+)\s*seeds?\s*[:=]?\s*[\[\(]?\s*(\d+(?:\s*,\s*\d+)+)\s*[\]\)]?|seeds?\s*[:=]\s*[\[\(]\s*(\d+(?:\s*,\s*\d+)+)\s*[\]\)])",
    re.IGNORECASE,
)
_SPLIT_COUNTS_RE = re.compile(
    r"\btrain(?:ing)?\s*(?:samples|size|set|count)?\s*[:=]\s*(\d+)\b.*?\bval(?:idation)?\s*(?:samples|size|set|count)?\s*[:=]\s*(\d+)\b.*?\btest(?:ing)?\s*(?:samples|size|set|count)?\s*[:=]\s*(\d+)\b",
    re.IGNORECASE,
)
_INLINE_KV_RE = re.compile(
    r"\b(lr|learning_rate|batch_size|bs|epochs|num_epochs|weight_decay|wd|dropout|warmup_steps|hidden_dim|num_layers|num_heads|seed|random_seed|optimizer|scheduler|patience|grad_clip)\s*[:=]\s*([+-]?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?|[A-Za-z0-9_\-]+)",
    re.IGNORECASE,
)

# Wet-lab & physical measurement patterns (EN & ZH)
_WET_STAGE_PREFIX_RE = re.compile(
    r"(水热|煅烧|退火|干燥|孵育|培养|反应|离心|搅拌|预热|hydrothermal|calcination|annealing|drying|incubation|reaction|centrifugation|stirring)",
    re.IGNORECASE,
)
_TEMP_VAL_RE = re.compile(r"([+-]?\d+(?:\.\d+)?)\s*(°C|℃|K)\b")
_DURATION_VAL_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(h|hr|hrs|hours|min|mins|minutes|小时|分钟)\b", re.IGNORECASE)
_CONC_VAL_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(mol/L|mmol/L|mM|μM|µM|uM|mg/mL|g/L|wt%)\b")
_RPM_VAL_RE = re.compile(r"(\d{2,6})\s*(rpm|r/min|r·min\^-1)\b", re.IGNORECASE)
_PH_VAL_RE = re.compile(r"\bpH\s*(?:值|为|=|:)?\s*(\d+(?:\.\d+)?)\b", re.IGNORECASE)
_REPLICATE_RE = re.compile(
    r"(?:\bn\s*=\s*(\d+)\b|(?:平行样|重复实验|独立重复|生物学重复|技术重复)\s*(\d+)\s*(?:次|组|份)|(\d+)\s*(?:independent\s+runs|biological\s+replicates|technical\s+replicates|replicates))",
    re.IGNORECASE,
)
_INSTRUMENT_ZH_RE = re.compile(
    r"([\u4e00-\u9fffA-Za-z0-9\-]{2,20}?(?:分光光度计|衍射仪|显微镜|马弗炉|管式炉|干燥箱|离心机|反应釜|色谱仪|质谱仪|电化学工作站|光谱仪|分析仪|pH计))(?:\s*[\(（]([^\)）]{2,40})[\)）])?"
)
_REAGENT_ZH_RE = re.compile(
    r"([\u4e00-\u9fffA-Za-z0-9\(\)·\-]{2,24})\s*[\(（]([^\)）]*(?:分析纯|优级纯|化学纯|AR|GR|CP|\d{2}(?:\.\d+)?%|Sigma|Aladdin|阿拉丁|麦克林|国药)[^\)）]*)[\)）]"
)


def _extract_prose_and_kv_lines(
    lines: list[str],
    rel_file: str,
    tier: str,
    collector: FactCollector,
    loc_prefix: str = "",
) -> None:
    single_seeds_seen: list[tuple[int, str]] = []
    multi_seed_recorded = False

    for idx, line in enumerate(lines, start=1):
        s = line.strip()
        if not s:
            continue
        loc = f"{rel_file}:{loc_prefix}{idx}" if not loc_prefix else f"{rel_file}:{loc_prefix}_L{idx}"

        # Hardware GPU / CPU
        for m_gpu in _GPU_RE.finditer(s):
            collector.add(
                fact_type="hardware",
                canonical_key="gpu_hardware",
                raw_key="gpu",
                value=re.sub(r"\s+", " ", m_gpu.group(1)).strip(),
                unit="-",
                target_scope="compute_environment",
                source_file=rel_file,
                locator=loc,
                authority_tier=tier,
                snippet=s,
            )
        for m_cpu in _CPU_RE.finditer(s):
            collector.add(
                fact_type="hardware",
                canonical_key="cpu_hardware",
                raw_key="cpu",
                value=re.sub(r"\s+", " ", m_cpu.group(1)).strip(),
                unit="-",
                target_scope="compute_environment",
                source_file=rel_file,
                locator=loc,
                authority_tier=tier,
                snippet=s,
            )

        # Software versions
        for m_sw in _SW_VER_RE.finditer(s):
            sw_name, sw_ver = m_sw.group(1), m_sw.group(2)
            collector.add(
                fact_type="software_version",
                canonical_key=f"pkg:{sw_name.lower()}",
                raw_key=sw_name,
                value=sw_ver,
                unit="-",
                target_scope="environment",
                source_file=rel_file,
                locator=loc,
                authority_tier=tier,
                snippet=s,
            )

        # Multi-seed line (e.g., "3 seeds: 11, 22, 33")
        m_ms = _MULTI_SEED_RE.search(s)
        if m_ms:
            multi_seed_recorded = True
            rep_str = m_ms.group(1)
            seed_csv = m_ms.group(2) or m_ms.group(3)
            seed_list = [int(x.strip()) for x in seed_csv.split(",") if x.strip().isdigit()]
            collector.add(
                fact_type="parameter",
                canonical_key="random_seed",
                raw_key="seeds",
                value=seed_list,
                unit="-",
                target_scope="global",
                source_file=rel_file,
                locator=loc,
                authority_tier=tier,
                snippet=s,
            )
            collector.add(
                fact_type="parameter",
                canonical_key="sample_size",
                raw_key="repeat_runs",
                value=int(rep_str) if rep_str and rep_str.isdigit() else len(seed_list),
                unit="runs",
                target_scope="evaluation",
                source_file=rel_file,
                locator=loc,
                authority_tier=tier,
                snippet=s,
            )

        # Split sample counts (train=..., val=..., test=...)
        m_sc = _SPLIT_COUNTS_RE.search(s)
        if m_sc:
            tr_n, va_n, te_n = int(m_sc.group(1)), int(m_sc.group(2)), int(m_sc.group(3))
            collector.add(
                fact_type="dataset_stat",
                canonical_key="split_counts",
                raw_key="train_val_test_counts",
                value=f"train={tr_n}, val={va_n}, test={te_n}",
                unit="samples",
                target_scope="dataset",
                source_file=rel_file,
                locator=loc,
                authority_tier=tier,
                snippet=s,
            )

        # Inline hyperparameter key=value pairs (avoid per-step training loss spam after epoch 1)
        is_metric_tick = bool(re.search(r"\b(step|epoch)\s*[:=]?\s*\d+\s*[/|]", s, re.IGNORECASE)) and "loss" in s.lower()
        for m_kv in _INLINE_KV_RE.finditer(s):
            rk, rv = m_kv.group(1), m_kv.group(2)
            canon = canonicalize_param_key(rk)
            if is_metric_tick and canon in ("learning_rate", "epochs"):
                continue
            if canon == "random_seed" and rv.isdigit():
                single_seeds_seen.append((int(rv), loc))
                continue
            _, _, def_unit = get_param_display_meta(canon)
            collector.add(
                fact_type="parameter",
                canonical_key=canon,
                raw_key=rk,
                value=rv,
                unit=def_unit,
                target_scope="global",
                source_file=rel_file,
                locator=loc,
                authority_tier=tier,
                snippet=s,
            )

        # Wet-lab & physical conditions with stage-aware scoping
        stage_match = _WET_STAGE_PREFIX_RE.search(s)
        stage_scope = f"stage:{stage_match.group(1).lower()}" if stage_match else f"line_{idx}"

        for m_t in _TEMP_VAL_RE.finditer(s):
            collector.add(
                fact_type="parameter",
                canonical_key="temperature",
                raw_key="temperature",
                value=float(m_t.group(1)) if "." in m_t.group(1) else int(m_t.group(1)),
                unit=m_t.group(2),
                target_scope=stage_scope,
                source_file=rel_file,
                locator=loc,
                authority_tier=tier,
                snippet=s,
            )

        for m_d in _DURATION_VAL_RE.finditer(s):
            collector.add(
                fact_type="parameter",
                canonical_key="duration",
                raw_key="duration",
                value=float(m_d.group(1)) if "." in m_d.group(1) else int(m_d.group(1)),
                unit=m_d.group(2),
                target_scope=stage_scope,
                source_file=rel_file,
                locator=loc,
                authority_tier=tier,
                snippet=s,
            )

        for m_c in _CONC_VAL_RE.finditer(s):
            collector.add(
                fact_type="parameter",
                canonical_key="concentration",
                raw_key="concentration",
                value=float(m_c.group(1)) if "." in m_c.group(1) else int(m_c.group(1)),
                unit=m_c.group(2),
                target_scope=stage_scope,
                source_file=rel_file,
                locator=loc,
                authority_tier=tier,
                snippet=s,
            )

        for m_r in _RPM_VAL_RE.finditer(s):
            collector.add(
                fact_type="parameter",
                canonical_key="rotation_speed",
                raw_key="rotation_speed",
                value=int(m_r.group(1)),
                unit=m_r.group(2),
                target_scope=stage_scope,
                source_file=rel_file,
                locator=loc,
                authority_tier=tier,
                snippet=s,
            )

        for m_p in _PH_VAL_RE.finditer(s):
            collector.add(
                fact_type="parameter",
                canonical_key="ph",
                raw_key="pH",
                value=float(m_p.group(1)),
                unit="-",
                target_scope=stage_scope,
                source_file=rel_file,
                locator=loc,
                authority_tier=tier,
                snippet=s,
            )

        for m_rep in _REPLICATE_RE.finditer(s):
            rep_n = next((g for g in m_rep.groups() if g is not None), None)
            if rep_n and rep_n.isdigit():
                collector.add(
                    fact_type="parameter",
                    canonical_key="sample_size",
                    raw_key="replicates",
                    value=int(rep_n),
                    unit="replicates",
                    target_scope="evaluation",
                    source_file=rel_file,
                    locator=loc,
                    authority_tier=tier,
                    snippet=s,
                )

        # Wet-lab instruments & reagents (Chinese / bilingual)
        for m_inst in _INSTRUMENT_ZH_RE.finditer(s):
            inst_name = m_inst.group(1).strip()
            inst_model = (m_inst.group(2) or "").strip()
            collector.add(
                fact_type="instrument",
                canonical_key=f"instrument:{inst_name}",
                raw_key=inst_name,
                value=f"{inst_name} ({inst_model})" if inst_model else inst_name,
                unit="has_model" if inst_model else "missing_model",
                target_scope="instrument_environment",
                source_file=rel_file,
                locator=loc,
                authority_tier=tier,
                snippet=s,
            )

        for m_reag in _REAGENT_ZH_RE.finditer(s):
            r_name, r_spec = m_reag.group(1).strip(), m_reag.group(2).strip()
            collector.add(
                fact_type="reagent",
                canonical_key=f"reagent:{r_name}",
                raw_key=r_name,
                value=f"{r_name} ({r_spec})",
                unit="-",
                target_scope="materials",
                source_file=rel_file,
                locator=loc,
                authority_tier=tier,
                snippet=s,
            )

    # Consolidate per-file single seed lines if not already captured by a multi-seed list
    if single_seeds_seen and not multi_seed_recorded:
        unique_seeds: list[int] = []
        first_loc = single_seeds_seen[0][1]
        for sv, _ in single_seeds_seen:
            if sv not in unique_seeds:
                unique_seeds.append(sv)
        collector.add(
            fact_type="parameter",
            canonical_key="random_seed",
            raw_key="seed",
            value=unique_seeds[0] if len(unique_seeds) == 1 else unique_seeds,
            unit="-",
            target_scope="global",
            source_file=rel_file,
            locator=first_loc,
            authority_tier=tier,
            snippet=f"Observed seed(s): {unique_seeds}",
        )
        if len(unique_seeds) > 1:
            collector.add(
                fact_type="parameter",
                canonical_key="sample_size",
                raw_key="repeat_runs",
                value=len(unique_seeds),
                unit="runs",
                target_scope="evaluation",
                source_file=rel_file,
                locator=first_loc,
                authority_tier=tier,
                snippet=f"Observed {len(unique_seeds)} distinct seed runs: {unique_seeds}",
            )


def _extract_table_file(path: Path, rel_file: str, collector: FactCollector, warnings: list[dict[str, str]]) -> None:
    text, _, warn = read_text_resilient(path)
    if text is None:
        warnings.append({"file": rel_file, "reason": warn or "Unreadable table file"})
        return
    suffix = path.suffix.lower()
    lines = text.splitlines()

    if suffix == ".jsonl":
        for idx, ln in enumerate(lines[:500], start=1):
            s = ln.strip()
            if not s:
                continue
            try:
                row = json.loads(s)
                if isinstance(row, dict):
                    for k, v in row.items():
                        if isinstance(v, (int, float, str, bool)):
                            canon = canonicalize_param_key(k)
                            if canon in ("learning_rate", "batch_size", "epochs", "random_seed", "optimizer", "scheduler"):
                                _, _, def_unit = get_param_display_meta(canon)
                                collector.add(
                                    fact_type="parameter",
                                    canonical_key=canon,
                                    raw_key=k,
                                    value=v,
                                    unit=def_unit,
                                    target_scope="global",
                                    source_file=rel_file,
                                    locator=f"{rel_file}:{idx}#{k}",
                                    authority_tier="execution_log",
                                    snippet=s[:200],
                                )
            except json.JSONDecodeError:
                continue
        return

    delim = "\t" if suffix == ".tsv" else ","
    reader = csv.reader(io.StringIO(text), delimiter=delim)
    rows = list(reader)
    if not rows:
        return
    headers = [h.strip() for h in rows[0]]
    collector.add(
        fact_type="result_table_schema",
        canonical_key="table_columns",
        raw_key="columns",
        value=headers,
        unit="-",
        target_scope="evaluation",
        source_file=rel_file,
        locator=f"{rel_file}:1",
        authority_tier="execution_log",
        snippet=" | ".join(headers),
    )
    for r_idx, row in enumerate(rows[1:50], start=2):
        if not row or not row[0].strip():
            continue
        row_label = row[0].strip()
        collector.add(
            fact_type="baseline_or_condition_row",
            canonical_key=f"row:{row_label.lower()}",
            raw_key=row_label,
            value=" | ".join(f"{h}={v.strip()}" for h, v in zip(headers, row) if h),
            unit="-",
            target_scope="baselines_and_controls",
            source_file=rel_file,
            locator=f"{rel_file}:{r_idx}",
            authority_tier="execution_log",
            snippet=" | ".join(row),
        )


# ---------------------------------------------------------------------------
# Cross-Artifact Reconciliation & Gap Analysis Engine
# ---------------------------------------------------------------------------

def _reconcile_conflicts(facts: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Group parameter facts by (canonical_key, scope_bucket) and detect genuine conflicts."""
    grouped: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for f in facts:
        if f["fact_type"] != "parameter":
            continue
        scope = f["target_scope"]
        # Collapse function/training/global scopes for primary ML hyperparameters so cross-file checks trigger
        if scope.startswith("func:") or scope in ("training", "scheduler"):
            scope_bucket = "global"
        else:
            scope_bucket = scope
        grouped.setdefault((f["canonical_key"], scope_bucket), []).append(f)

    reconciled_parameters: list[dict[str, Any]] = []
    conflicts: list[dict[str, Any]] = []
    conflict_counter = 0

    for (canon_key, scope_bucket), items in grouped.items():
        # Deduplicate identical observations within the same file & value
        ordered = sorted(items, key=lambda x: (AUTHORITY_RANK.get(x["authority_tier"], 9), x["source_file"]))
        winner = ordered[0]

        # Partition into equivalence clusters using scientific equivalence
        clusters: list[list[dict[str, Any]]] = []
        for obs in ordered:
            placed = False
            for cluster in clusters:
                rep = cluster[0]
                if values_scientifically_equal(obs["value"], rep["value"], obs["unit"], rep["unit"]):
                    cluster.append(obs)
                    placed = True
                    break
            if not placed:
                clusters.append([obs])

        conflict_id = None
        if len(clusters) > 1:
            # Check tiers involved across distinct value clusters
            tiers_per_cluster = [{c["authority_tier"] for c in cl} for cl in clusters]
            all_tiers = set().union(*tiers_per_cluster)
            non_code_clusters = [
                cl for cl in clusters if any(c["authority_tier"] != "code_default" for c in cl)
            ]

            conflict_counter += 1
            conflict_id = f"CONF_{conflict_counter:03d}"

            if len(non_code_clusters) > 1:
                severity = "high"
                requires_confirm = True
                reason = (
                    f"Active artifacts disagree on '{canon_key}' (scope='{scope_bucket}'): "
                    + " vs ".join(
                        f"{cl[0]['value']} ({cl[0]['source_file']} [{cl[0]['authority_tier']}], locator {cl[0]['locator']})"
                        for cl in clusters
                    )
                )
            else:
                severity = "medium"
                requires_confirm = True
                reason = (
                    f"Code default for '{canon_key}' differs from runtime/config override: "
                    + " vs ".join(
                        f"{cl[0]['value']} ({cl[0]['source_file']} [{cl[0]['authority_tier']}], locator {cl[0]['locator']})"
                        for cl in clusters
                    )
                )

            conflicts.append({
                "conflict_id": conflict_id,
                "canonical_key": canon_key,
                "target_scope": scope_bucket,
                "severity": severity,
                "requires_author_confirmation": requires_confirm,
                "precedence_winner": {
                    "value": winner["value"],
                    "unit": winner["unit"],
                    "fact_id": winner["fact_id"],
                    "source_file": winner["source_file"],
                    "locator": winner["locator"],
                    "authority_tier": winner["authority_tier"],
                },
                "conflicting_observations": [
                    {
                        "value": cl[0]["value"],
                        "unit": cl[0]["unit"],
                        "fact_id": cl[0]["fact_id"],
                        "source_file": cl[0]["source_file"],
                        "locator": cl[0]["locator"],
                        "authority_tier": cl[0]["authority_tier"],
                    }
                    for cl in clusters
                ],
                "involved_tiers": sorted(all_tiers),
                "description": reason,
                "question_for_author": (
                    f"Please confirm the authoritative value of '{canon_key}' used for the reported results: "
                    f"'{winner['value']}' ({winner['locator']}) vs alternative value(s) "
                    + ", ".join(f"'{cl[0]['value']}' ({cl[0]['locator']})" for cl in clusters[1:])
                    + ", and clarify whether non-winning configs/defaults should be updated."
                ),
            })

        reconciled_parameters.append({
            "canonical_key": canon_key,
            "target_scope": scope_bucket,
            "winning_fact_id": winner["fact_id"],
            "value": winner["value"],
            "unit": winner["unit"],
            "source_locator": winner["locator"],
            "authority_tier": winner["authority_tier"],
            "all_locators": list(dict.fromkeys(obs["locator"] for obs in ordered)),
            "conflict_id": conflict_id,
        })

    return reconciled_parameters, conflicts


def _detect_missing_gaps(
    domain_profile: str,
    language: str,
    facts: list[dict[str, Any]],
    extraction_warnings: list[dict[str, str]],
) -> list[dict[str, Any]]:
    """Identify domain-appropriate missing reproducibility slots."""
    gaps: list[dict[str, Any]] = []
    gap_counter = 0

    def add_gap(slot: str, severity: str, desc_en: str, desc_zh: str, q_en: str, q_zh: str, category: str = "missing_reproducibility_slot") -> None:
        nonlocal gap_counter
        gap_counter += 1
        gid = f"GAP_{gap_counter:03d}"
        is_zh = language == "zh"
        desc = desc_zh if is_zh else desc_en
        question = q_zh if is_zh else q_en
        tag_body = question if len(question) <= 90 else (desc[:85] + "...")
        gaps.append({
            "gap_id": gid,
            "slot": slot,
            "category": category,
            "severity": severity,
            "description": desc,
            "question_for_author": question,
            "placeholder_tag": f"[AUTHOR_CONFIRM: {gid} - {tag_body}]",
        })

    canon_keys = {f["canonical_key"] for f in facts}
    fact_types = {f["fact_type"] for f in facts}
    all_snippets = "\n".join(f.get("snippet", "") + " " + str(f.get("value", "")) for f in facts).lower()

    if domain_profile in ("computational_ml", "simulation_modeling", "hybrid"):
        if "random_seed" not in canon_keys and domain_profile != "simulation_modeling":
            add_gap(
                "random_seed",
                "critical",
                "No explicit random seed value was found across code, config, or log artifacts.",
                "代码、配置文件与运行日志中均未检索到明确的随机种子数值。",
                "Specify exact random seed(s) used for dataset splitting, weight initialization, and training runs.",
                "请补充数据集划分、参数初始化及模型训练所使用的具体随机种子数值。",
            )
        if "sample_size" not in canon_keys:
            add_gap(
                "repeat_runs",
                "high",
                "Number of independent repeat runs / cross-validation folds is not explicitly recorded.",
                "未检索到独立重复运行次数或交叉验证折数记录。",
                "Confirm how many independent runs/seeds were executed and whether mean ± SD or median/IQR is reported.",
                "请确认实验独立重复运行次数，以及统计汇总方式（如均值±标准差）。",
            )
        has_ds_version = "dataset_version" in canon_keys or bool(
            re.search(r"\b(v\d+\.\d+|release\s+\d{4}|doi:|10\.\d{4,9}/|huggingface\.co/|zenodo)\b", all_snippets)
        )
        if not has_ds_version:
            add_gap(
                "dataset_version",
                "high",
                "Dataset release version, snapshot date, checksum, or persistent accession URL/DOI is absent.",
                "缺少数据集的具体发布版本号、快照日期、校验和或持久访问链接/DOI。",
                "Provide exact dataset version/release tag, download source or DOI, and filtering snapshot criteria.",
                "请补充所用数据集的确切版本号/发布标签、获取来源或 DOI。",
            )
        if "split_ratio" not in canon_keys and "split_counts" not in canon_keys:
            add_gap(
                "split_protocol",
                "high",
                "Exact train/validation/test split counts or proportions were not extracted from artifacts.",
                "未从材料中检索到确切的训练/验证/测试集样本数或划分比例。",
                "Specify exact sample counts and ratios for train, validation, and test splits plus stratification/leakage guards.",
                "请补充训练集、验证集与测试集的确切样本数量、划分比例及防数据泄露策略。",
            )
        if "hardware" not in fact_types:
            add_gap(
                "hardware_spec",
                "medium",
                "Compute hardware specification (GPU/CPU model, device count, VRAM/RAM) is missing.",
                "缺少计算硬件配置信息（GPU/CPU 型号、卡数及显存/内存容量）。",
                "Confirm GPU/CPU hardware model, number of devices, and memory per device.",
                "请补充实验运行的 GPU/CPU 具体型号、设备数量及显存/内存容量。",
            )
        if "software_version" not in fact_types:
            add_gap(
                "software_version",
                "medium",
                "Runtime software/framework versions (Python, PyTorch/TensorFlow, CUDA) are missing.",
                "缺少运行环境与核心依赖库版本号（如 Python、深度学习框架、CUDA 版本）。",
                "Provide exact Python, core framework, and CUDA/driver versions.",
                "请补充 Python、核心计算框架及 CUDA/驱动的确切版本号。",
            )
        has_budget_parity = bool(
            re.search(r"\b(same\s+budget|matched\s+hyperparameter|equal\s+epochs|identical\s+splits|同预算|相同训练轮数)\b", all_snippets)
        )
        if not has_budget_parity:
            add_gap(
                "baseline_budget_parity",
                "high",
                "Baseline comparison hyperparameter tuning budget and compute parity are not explicitly documented.",
                "未明确说明各对比基线是否采用同等超参数搜索预算、相同数据划分或直接引用原论文数值。",
                "Clarify for each baseline whether it was re-trained under matched compute/tuning budget on identical splits or cited from literature.",
                "请说明各基线方法是在相同数据划分与同等调参预算下重新训练，还是直接引用原文献结果。",
                category="unverified_baseline_parity",
            )

    if domain_profile in ("wet_lab_experimental", "hybrid"):
        inst_facts = [f for f in facts if f["fact_type"] == "instrument"]
        missing_model_insts = [f["raw_key"] for f in inst_facts if f.get("unit") == "missing_model"]
        if not inst_facts or missing_model_insts:
            inst_list_str = "、".join(dict.fromkeys(missing_model_insts)) if missing_model_insts else "关键实验与表征仪器"
            add_gap(
                "instrument_model",
                "high",
                f"Instrument manufacturer and exact model number missing for: {', '.join(dict.fromkeys(missing_model_insts)) or 'key characterization/reaction apparatus'}.",
                f"以下仪器缺少生产厂家与具体型号说明：{inst_list_str}。",
                "Provide exact instrument model numbers, manufacturers, and calibration/measurement settings.",
                f"请补充{inst_list_str}的具体型号、生产厂家及关键测试参数。",
            )
        reag_facts = [f for f in facts if f["fact_type"] == "reagent"]
        has_lot = bool(re.search(r"(批号|货号|cat\.?\s*no|lot\s*no)", all_snippets))
        if not reag_facts or not has_lot:
            add_gap(
                "reagent_lot_or_grade",
                "medium",
                "Reagent catalog/lot numbers or purity grades are incomplete.",
                "部分化学试剂或耗材缺少具体货号/批号（Lot/Cat. No.）或纯度规格说明。",
                "Confirm reagent suppliers, purity grades, and catalog/lot numbers for critical precursors.",
                "请补充关键前驱体与化学试剂的生产厂家、纯度等级及货号/批号。",
            )
        if "sample_size" not in canon_keys:
            add_gap(
                "replicate_count",
                "high",
                "Independent parallel sample / biological replicate count (n) is missing.",
                "未明确说明平行样数量或独立重复实验次数（n）。",
                "Specify exact number of independent replicates (n) and statistical dispersion metric (mean ± SD).",
                "请补充每组实验的独立平行样/重复次数（n）及误差棒统计口径（如均值±标准差）。",
            )
        has_control = bool(re.search(r"(对照|空白组|control\s+group|blank\s+control|vehicle\s+control|商业\s*基准|对比样)", all_snippets))
        if not has_control:
            add_gap(
                "control_group_spec",
                "high",
                "Blank/negative/positive reference control group conditions are not explicitly specified.",
                "未明确给出空白对照、阴性/阳性对照或基准对比样品的同等测试条件。",
                "Clarify control/reference sample preparation and confirm identical testing conditions.",
                "请补充对照样品/参比样品的制备来源及是否在同一批次条件下测试。",
                category="unverified_baseline_parity",
            )

    for warn in extraction_warnings:
        add_gap(
            f"corrupted_input:{warn['file']}",
            "high",
            f"Input artifact '{warn['file']}' had read/parse issues: {warn['reason']}",
            f"输入材料 '{warn['file']}' 存在读取或解析异常：{warn['reason']}",
            f"Verify integrity/encoding of '{warn['file']}' and confirm whether any parameters inside were omitted.",
            f"请核查文件 '{warn['file']}' 是否损坏或编码异常，并确认其中是否包含未提取的实验参数。",
            category="corrupted_or_unreadable_input",
        )

    return gaps


def run_extraction(input_dir: Path, work_dir: Path) -> tuple[dict[str, Any], dict[str, Any]]:
    """Run multi-modal extraction and conflict/gap analysis."""
    input_dir = input_dir.resolve()
    work_dir = work_dir.resolve()
    manifest_path = work_dir / "manifest.json"
    if not manifest_path.exists():
        raise FileNotFoundError(f"manifest.json not found at {manifest_path}; run case_bootstrap.py first.")

    manifest = load_json(manifest_path)
    collector = FactCollector()
    extraction_warnings: list[dict[str, str]] = list(manifest.get("bootstrap_warnings") or [])

    for entry in manifest.get("files", []):
        rel_file = entry["relative_path"]
        cat = entry["category"]
        if cat == "meta_contract":
            continue
        full_path = input_dir / rel_file
        if not entry.get("readable", True):
            continue

        suffix = full_path.suffix.lower()
        if cat == "code" and suffix == ".py":
            _extract_python_file(full_path, rel_file, collector, extraction_warnings)
        elif cat == "code":
            txt, _, warn = read_text_resilient(full_path)
            if txt is not None:
                _extract_prose_and_kv_lines(txt.splitlines(), rel_file, "code_default", collector)
            elif warn:
                extraction_warnings.append({"file": rel_file, "reason": warn})
        elif cat == "cli_script":
            _extract_cli_script(full_path, rel_file, collector, extraction_warnings)
        elif cat == "config":
            _extract_config_file(full_path, rel_file, collector, extraction_warnings)
        elif cat == "env_spec":
            _extract_env_spec(full_path, rel_file, collector, extraction_warnings)
        elif cat == "log_or_table":
            if suffix in (".csv", ".tsv", ".jsonl"):
                _extract_table_file(full_path, rel_file, collector, extraction_warnings)
            else:
                txt, _, warn = read_text_resilient(full_path)
                if txt is not None:
                    _extract_prose_and_kv_lines(txt.splitlines(), rel_file, "execution_log", collector)
                elif warn:
                    extraction_warnings.append({"file": rel_file, "reason": warn})
        elif cat == "protocol_or_doc":
            if suffix == ".pdf":
                pages, warn = _extract_pdf_text(full_path)
                if warn:
                    extraction_warnings.append({"file": rel_file, "reason": warn})
                for ploc, ptxt in pages:
                    _extract_prose_and_kv_lines(ptxt.splitlines(), rel_file, "prose_or_draft_note", collector, loc_prefix=ploc)
            elif suffix == ".docx":
                blocks, warn = _extract_docx_text(full_path)
                if warn:
                    extraction_warnings.append({"file": rel_file, "reason": warn})
                lines = [b[1] for b in blocks]
                _extract_prose_and_kv_lines(lines, rel_file, "prose_or_draft_note", collector)
            else:
                txt, _, warn = read_text_resilient(full_path)
                if txt is not None:
                    _extract_prose_and_kv_lines(txt.splitlines(), rel_file, "prose_or_draft_note", collector)
                elif warn:
                    extraction_warnings.append({"file": rel_file, "reason": warn})

    reconciled_params, conflicts = _reconcile_conflicts(collector.facts)
    gaps = _detect_missing_gaps(
        manifest.get("domain_profile", "computational_ml"),
        manifest.get("language", "en"),
        collector.facts,
        extraction_warnings,
    )

    extracted_payload = {
        "schema_version": "1.0.0",
        "generated_at": utc_now_iso(),
        "case_id": manifest["case_id"],
        "domain_profile": manifest["domain_profile"],
        "total_facts": len(collector.facts),
        "reconciled_parameters": reconciled_params,
        "facts": collector.facts,
    }
    conflicts_and_gaps = {
        "schema_version": "1.0.0",
        "generated_at": utc_now_iso(),
        "case_id": manifest["case_id"],
        "conflict_count": len(conflicts),
        "unresolved_confirmation_conflict_count": sum(1 for c in conflicts if c["requires_author_confirmation"]),
        "gap_count": len(gaps),
        "conflicts": conflicts,
        "missing_gaps": gaps,
        "extraction_warnings": extraction_warnings,
    }

    atomic_write_json(work_dir / "extracted_facts.json", extracted_payload)
    atomic_write_json(work_dir / "conflicts_and_gaps.json", conflicts_and_gaps)
    return extracted_payload, conflicts_and_gaps


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Extract ground-truth facts, conflicts, and reproducibility gaps.")
    parser.add_argument("--input-dir", required=True, type=Path, help="Input directory (/input)")
    parser.add_argument("--work-dir", required=True, type=Path, help="Working directory (/app/work)")
    args = parser.parse_args(argv)

    extracted, cg = run_extraction(args.input_dir, args.work_dir)
    print(
        f"[extract] facts={extracted['total_facts']} reconciled_params={len(extracted['reconciled_parameters'])} "
        f"conflicts={cg['conflict_count']} gaps={cg['gap_count']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
