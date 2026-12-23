#!/usr/bin/env python3
"""Deterministic equation calculation & symbolic derivation verifier.

Run with:
  PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/verify_equation_calc.py \
      --spec /app/work/calc_spec.json --out /app/work/calc_report.json

Pure Python stdlib (ast, math, decimal) with optional SymPy symbolic equivalence checking.
NEVER substitutes 0 for missing/unknown variables.
"""

import sys

sys.dont_write_bytecode = True

import argparse
import ast
import json
import math
import operator
import re
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple


SAFE_CONSTANTS: Dict[str, float] = {
    "pi": math.pi,
    "e": math.e,
    "tau": math.tau,
}

SAFE_FUNCTIONS: Dict[str, Any] = {
    "sqrt": math.sqrt,
    "exp": math.exp,
    "log": math.log,
    "ln": math.log,
    "log10": math.log10,
    "log2": math.log2,
    "log1p": math.log1p,
    "expm1": math.expm1,
    "sin": math.sin,
    "cos": math.cos,
    "tan": math.tan,
    "asin": math.asin,
    "acos": math.acos,
    "atan": math.atan,
    "atan2": math.atan2,
    "sinh": math.sinh,
    "cosh": math.cosh,
    "tanh": math.tanh,
    "asinh": math.asinh,
    "acosh": math.acosh,
    "atanh": math.atanh,
    "abs": abs,
    "fabs": math.fabs,
    "pow": pow,
    "floor": math.floor,
    "ceil": math.ceil,
    "round": round,
    "min": min,
    "max": max,
    "erf": math.erf,
    "erfc": math.erfc,
    "gamma": math.gamma,
    "lgamma": math.lgamma,
    "hypot": math.hypot,
    "degrees": math.degrees,
    "radians": math.radians,
}

BIN_OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}

UNARY_OPS = {
    ast.UAdd: operator.pos,
    ast.USub: operator.neg,
    ast.Not: operator.not_,
}

CMP_OPS = {
    ast.Eq: operator.eq,
    ast.NotEq: operator.ne,
    ast.Lt: operator.lt,
    ast.LtE: operator.le,
    ast.Gt: operator.gt,
    ast.GtE: operator.ge,
}

MISSING_SENTINELS = {
    "", "none", "null", "unknown", "missing", "not reported", "unreported",
    "n/a", "na", "tbd", "todo", "?", "not_reported", "insufficient_evidence",
}


class UnsafeExpressionError(ValueError):
    """Raised when an expression uses disallowed AST constructs."""


def extract_ast_identifiers(expr: str) -> Tuple[ast.Expression, List[str]]:
    tree = ast.parse(expr, mode="eval")
    identifiers: List[str] = []
    seen: Set[str] = set()

    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            if not isinstance(node.func, ast.Name) or node.func.id not in SAFE_FUNCTIONS:
                raise UnsafeExpressionError(
                    f"Disallowed function call: {ast.dump(node.func)}"
                )
            if node.keywords:
                raise UnsafeExpressionError("Keyword arguments are not permitted in math expressions")
        elif isinstance(node, ast.Attribute):
            raise UnsafeExpressionError("Attribute access is not permitted in math expressions")
        elif isinstance(node, ast.Subscript):
            raise UnsafeExpressionError("Subscript access is not permitted in math expressions")
        elif isinstance(node, (ast.Lambda, ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)):
            raise UnsafeExpressionError("Comprehensions/lambdas are not permitted")
        elif isinstance(node, ast.Name):
            if node.id.startswith("__"):
                raise UnsafeExpressionError(f"Dunder identifier forbidden: {node.id}")
            if node.id not in SAFE_FUNCTIONS and node.id not in SAFE_CONSTANTS:
                if node.id not in seen:
                    seen.add(node.id)
                    identifiers.append(node.id)
    return tree, identifiers


def safe_eval_ast(node: ast.AST, env: Dict[str, float]) -> Any:
    if isinstance(node, ast.Expression):
        return safe_eval_ast(node.body, env)
    if isinstance(node, ast.Constant):
        if isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
            return float(node.value)
        if isinstance(node.value, bool):
            return node.value
        raise UnsafeExpressionError(f"Unsupported constant type: {type(node.value).__name__}")
    if isinstance(node, ast.Name):
        if node.id in env:
            return env[node.id]
        if node.id in SAFE_CONSTANTS:
            return SAFE_CONSTANTS[node.id]
        raise KeyError(f"Undefined identifier: {node.id}")
    if isinstance(node, ast.UnaryOp):
        op_fn = UNARY_OPS.get(type(node.op))
        if op_fn is None:
            raise UnsafeExpressionError(f"Unsupported unary op: {type(node.op).__name__}")
        return op_fn(safe_eval_ast(node.operand, env))
    if isinstance(node, ast.BinOp):
        op_fn = BIN_OPS.get(type(node.op))
        if op_fn is None:
            hint = " (use ** for exponentiation, not ^)" if isinstance(node.op, ast.BitXor) else ""
            raise UnsafeExpressionError(f"Unsupported binary op: {type(node.op).__name__}{hint}")
        left = safe_eval_ast(node.left, env)
        right = safe_eval_ast(node.right, env)
        if isinstance(node.op, ast.Pow) and abs(right) > 10000:
            raise OverflowError(f"Exponent magnitude {right} exceeds safe limit 10000")
        return op_fn(left, right)
    if isinstance(node, ast.Call):
        if not isinstance(node.func, ast.Name) or node.func.id not in SAFE_FUNCTIONS:
            raise UnsafeExpressionError("Disallowed function call")
        fn = SAFE_FUNCTIONS[node.func.id]
        args = [safe_eval_ast(a, env) for a in node.args]
        return fn(*args)
    if isinstance(node, ast.Compare):
        left = safe_eval_ast(node.left, env)
        for op, comp in zip(node.ops, node.comparators):
            op_fn = CMP_OPS.get(type(op))
            if op_fn is None:
                raise UnsafeExpressionError(f"Unsupported comparison op: {type(op).__name__}")
            right = safe_eval_ast(comp, env)
            if not op_fn(left, right):
                return False
            left = right
        return True
    if isinstance(node, ast.BoolOp):
        if isinstance(node.op, ast.And):
            return all(bool(safe_eval_ast(v, env)) for v in node.values)
        if isinstance(node.op, ast.Or):
            return any(bool(safe_eval_ast(v, env)) for v in node.values)
        raise UnsafeExpressionError(f"Unsupported bool op: {type(node.op).__name__}")
    if isinstance(node, ast.IfExp):
        cond = safe_eval_ast(node.test, env)
        return safe_eval_ast(node.body if cond else node.orelse, env)
    raise UnsafeExpressionError(f"Unsupported AST node: {type(node).__name__}")


def try_exact_decimal(node: ast.AST, env_dec: Dict[str, Decimal]) -> Optional[Decimal]:
    """Compute exact Decimal value for pure arithmetic expressions without transcendentals."""
    try:
        if isinstance(node, ast.Expression):
            return try_exact_decimal(node.body, env_dec)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
            return Decimal(str(node.value))
        if isinstance(node, ast.Name):
            return env_dec.get(node.id)
        if isinstance(node, ast.UnaryOp):
            val = try_exact_decimal(node.operand, env_dec)
            if val is None:
                return None
            if isinstance(node.op, ast.UAdd):
                return +val
            if isinstance(node.op, ast.USub):
                return -val
            return None
        if isinstance(node, ast.BinOp):
            lv = try_exact_decimal(node.left, env_dec)
            rv = try_exact_decimal(node.right, env_dec)
            if lv is None or rv is None:
                return None
            if isinstance(node.op, ast.Add):
                return lv + rv
            if isinstance(node.op, ast.Sub):
                return lv - rv
            if isinstance(node.op, ast.Mult):
                return lv * rv
            if isinstance(node.op, ast.Div):
                return None if rv == 0 else lv / rv
            if isinstance(node.op, ast.Pow) and rv == int(rv) and abs(int(rv)) <= 200:
                return lv ** int(rv)
        return None
    except (InvalidOperation, ArithmeticError, ValueError):
        return None


def parse_numeric_value(raw: Any) -> Tuple[Optional[float], Optional[Decimal], Optional[str]]:
    if raw is None or isinstance(raw, bool):
        return None, None, "value_is_null"
    if isinstance(raw, (int, float)):
        if math.isnan(raw) or math.isinf(raw):
            return None, None, "non_finite_value"
        return float(raw), Decimal(str(raw)), None
    if isinstance(raw, str):
        s = raw.strip()
        if s.lower() in MISSING_SENTINELS:
            return None, None, f"missing_sentinel:{s}"
        try:
            f = float(s)
            if math.isnan(f) or math.isinf(f):
                return None, None, "non_finite_value"
            return f, Decimal(s), None
        except (ValueError, InvalidOperation):
            return None, None, f"non_numeric_string:{s}"
    return None, None, f"unsupported_type:{type(raw).__name__}"


def substitute_expr_readable(expr: str, values: Dict[str, float]) -> str:
    """Replace variable names in expr with their numeric values for audit logging."""
    def _rep(match: re.Match) -> str:
        tok = match.group(0)
        if tok in values:
            v = values[tok]
            return f"({v:g})" if v < 0 else f"{v:g}"
        return tok

    return re.sub(r"\b[A-Za-z_][A-Za-z0-9_]*\b", _rep, expr)


def extract_intermediate_values(tree: ast.Expression, expr: str, env: Dict[str, float]) -> List[Dict[str, Any]]:
    """Compute top-level subexpression intermediate values for transparent audit."""
    steps: List[Dict[str, Any]] = []
    body = tree.body

    def _seg(node: ast.AST) -> str:
        if hasattr(ast, "unparse"):
            try:
                return ast.unparse(node)
            except Exception:
                pass
        return ast.dump(node)

    if isinstance(body, ast.BinOp):
        for role, child in (("left_operand", body.left), ("right_operand", body.right)):
            if not isinstance(child, (ast.Constant, ast.Name)):
                try:
                    val = safe_eval_ast(child, env)
                    if isinstance(val, (int, float)):
                        steps.append({
                            "role": "numerator" if isinstance(body.op, ast.Div) and role == "left_operand"
                            else ("denominator" if isinstance(body.op, ast.Div) and role == "right_operand" else role),
                            "subexpr": _seg(child),
                            "value": float(val),
                        })
                except Exception:
                    pass
    elif isinstance(body, ast.Call):
        for idx, arg in enumerate(body.args, start=1):
            if not isinstance(arg, (ast.Constant, ast.Name)):
                try:
                    val = safe_eval_ast(arg, env)
                    if isinstance(val, (int, float)):
                        steps.append({
                            "role": f"arg_{idx}",
                            "subexpr": _seg(arg),
                            "value": float(val),
                        })
                except Exception:
                    pass
    return steps


def run_symbolic_equivalence(lhs_str: str, rhs_str: str) -> Dict[str, Any]:
    """Check algebraic equivalence lhs == rhs using optional SymPy."""
    try:
        import sympy  # type: ignore
    except ImportError:
        return {
            "engine": "unavailable",
            "status": "sympy_not_installed",
            "equivalent": None,
            "note": "SymPy is not installed in this Python environment; symbolic equivalence was not executed.",
        }

    try:
        _, lhs_ids = extract_ast_identifiers(lhs_str)
        _, rhs_ids = extract_ast_identifiers(rhs_str)
        sym_locals: Dict[str, Any] = {
            name: sympy.Symbol(name, real=True) for name in sorted(set(lhs_ids + rhs_ids))
        }
        sym_locals.update({
            "pi": sympy.pi, "e": sympy.E, "sqrt": sympy.sqrt, "exp": sympy.exp,
            "log": sympy.log, "ln": sympy.log, "sin": sympy.sin, "cos": sympy.cos,
            "tan": sympy.tan, "asin": sympy.asin, "acos": sympy.acos, "atan": sympy.atan,
            "sinh": sympy.sinh, "cosh": sympy.cosh, "tanh": sympy.tanh, "abs": sympy.Abs,
            "erf": sympy.erf, "erfc": sympy.erfc, "gamma": sympy.gamma,
        })
        lhs = sympy.sympify(lhs_str, locals=sym_locals)
        rhs = sympy.sympify(rhs_str, locals=sym_locals)
        diff = sympy.simplify(lhs - rhs)
        if diff != 0:
            diff_exp = sympy.simplify(sympy.expand(lhs - rhs))
            if diff_exp == 0:
                diff = diff_exp
            else:
                diff_trig = sympy.simplify(sympy.trigsimp(lhs - rhs))
                if diff_trig == 0:
                    diff = diff_trig
        is_eq = bool(diff == 0)
        return {
            "engine": "sympy",
            "sympy_version": getattr(sympy, "__version__", "unknown"),
            "status": "equivalent" if is_eq else "not_equivalent",
            "equivalent": is_eq,
            "lhs": str(lhs),
            "rhs": str(rhs),
            "simplified_difference": str(diff),
        }
    except Exception as exc:
        return {
            "engine": "sympy",
            "status": "symbolic_parse_error",
            "equivalent": None,
            "error": str(exc),
        }


def evaluate_check_item(item: Dict[str, Any], index: int) -> Dict[str, Any]:
    check_id = str(item.get("check_id") or item.get("id") or f"check-{index}")
    equation_id = item.get("equation_id")
    description = item.get("description") or ""
    expr = item.get("expr")
    raw_vars = item.get("variables") if isinstance(item.get("variables"), dict) else {}
    unit_convs_in = item.get("unit_conversions") if isinstance(item.get("unit_conversions"), list) else []
    expected_raw = item.get("expected_value")
    expected_unit = item.get("expected_unit")
    expected_anchor = item.get("expected_anchor")
    tol_rel = float(item.get("tolerance_rel", 1e-3))
    tol_abs = float(item.get("tolerance_abs", 1e-9))
    domain_checks_in = item.get("domain_checks") if isinstance(item.get("domain_checks"), list) else []
    symbolic_lhs = item.get("symbolic_lhs")
    symbolic_rhs = item.get("symbolic_rhs")

    result: Dict[str, Any] = {
        "check_id": check_id,
        "equation_id": equation_id,
        "description": description,
        "expr": expr,
        "status": "not_computable",
        "reason": None,
        "missing_variables": [],
        "variable_audit": {},
        "unit_conversions": [],
        "substituted_expr": None,
        "intermediate_values": [],
        "computed_value": None,
        "exact_decimal": None,
        "expected_value": expected_raw,
        "expected_unit": expected_unit,
        "expected_anchor": expected_anchor,
        "comparison": None,
        "dimensional_check": None,
        "domain_checks": [],
        "symbolic_check": None,
        "warnings": [],
    }

    # Optional symbolic equivalence check runs even if numeric variables are absent
    if symbolic_lhs and symbolic_rhs:
        result["symbolic_check"] = run_symbolic_equivalence(str(symbolic_lhs), str(symbolic_rhs))

    # If no numerical expression supplied
    if not expr or not isinstance(expr, str) or not expr.strip():
        if result["symbolic_check"] is not None:
            sc = result["symbolic_check"]
            result["status"] = "symbolic_only_" + str(sc.get("status", "checked"))
            result["reason"] = "symbolic_check_only_no_numeric_expr"
            return result
        result["status"] = "not_computable"
        result["reason"] = "insufficient_evidence"
        result["warnings"].append("Missing mathematical expression; cannot evaluate numerically.")
        return result

    try:
        tree, req_vars = extract_ast_identifiers(expr)
    except (SyntaxError, UnsafeExpressionError) as exc:
        result["status"] = "expression_error"
        result["reason"] = str(exc)
        return result

    env: Dict[str, float] = {}
    env_dec: Dict[str, Decimal] = {}
    missing_vars: List[str] = []
    unit_map: Dict[str, str] = {}
    unit_gaps: List[str] = []

    # Process explicit unit conversions first
    converted_values: Dict[str, Tuple[float, Decimal, str]] = {}
    for conv in unit_convs_in:
        if not isinstance(conv, dict):
            continue
        c_var = conv.get("var")
        c_expr = conv.get("expr")
        c_from_val = conv.get("from_value")
        if c_from_val is None and c_var and c_var in raw_vars:
            rv = raw_vars[c_var]
            c_from_val = rv.get("value") if isinstance(rv, dict) else rv
        c_from_unit = conv.get("from_unit")
        c_to_unit = conv.get("to_unit")
        c_note = conv.get("note") or ""
        if c_expr and isinstance(c_expr, str):
            try:
                c_tree, c_ids = extract_ast_identifiers(c_expr)
                c_env: Dict[str, float] = {}
                if c_var and c_from_val is not None:
                    fv, _, err = parse_numeric_value(c_from_val)
                    if fv is not None:
                        c_env[c_var] = fv
                        c_env["x"] = fv
                        c_env["value"] = fv
                if all(cid in c_env for cid in c_ids):
                    c_val = float(safe_eval_ast(c_tree, c_env))
                    result["unit_conversions"].append({
                        "var": c_var,
                        "from_value": c_from_val,
                        "from_unit": c_from_unit,
                        "to_value": c_val,
                        "to_unit": c_to_unit,
                        "expr": c_expr,
                        "note": c_note,
                    })
                    if c_var:
                        converted_values[str(c_var)] = (c_val, Decimal(str(c_val)), str(c_to_unit or ""))
            except Exception as exc:
                result["warnings"].append(f"Unit conversion error for {c_var}: {exc}")

    # Audit every required variable — NEVER replace missing with 0
    for vname in req_vars:
        if vname not in raw_vars:
            if vname in converted_values:
                fv, dv, u = converted_values[vname]
                env[vname] = fv
                env_dec[vname] = dv
                unit_map[vname] = u or "not reported"
                result["variable_audit"][vname] = {
                    "value": fv,
                    "unit": u or "not reported",
                    "anchor": "derived via unit_conversions",
                    "status": "available_converted",
                }
                continue
            missing_vars.append(vname)
            result["variable_audit"][vname] = {
                "value": None,
                "unit": "not reported",
                "anchor": None,
                "status": "missing",
            }
            continue

        entry = raw_vars[vname]
        if isinstance(entry, dict):
            raw_val = entry.get("value")
            unit = entry.get("unit")
            anchor = entry.get("anchor") or entry.get("evidence_anchor")
        else:
            raw_val = entry
            unit = None
            anchor = None

        fv, dv, err = parse_numeric_value(raw_val)
        if fv is None:
            missing_vars.append(vname)
            result["variable_audit"][vname] = {
                "value": None,
                "raw_value": raw_val,
                "unit": unit or "not reported",
                "anchor": anchor,
                "status": "missing",
                "missing_reason": err,
            }
            continue

        if vname in converted_values and entry is not None:
            # Use converted value if variable's unit matches conversion's from_unit or explicit apply=True
            cfv, cdv, cu = converted_values[vname]
            conv_entry = next((c for c in unit_convs_in if isinstance(c, dict) and c.get("var") == vname), None)
            if conv_entry and (conv_entry.get("apply", True) and (not unit or unit == conv_entry.get("from_unit"))):
                fv, dv = cfv, cdv
                if cu:
                    unit = cu

        env[vname] = fv
        if dv is not None:
            env_dec[vname] = dv
        unit_str = str(unit).strip() if unit else "not reported"
        unit_map[vname] = unit_str
        if unit_str.lower() in ("not reported", "unknown", ""):
            unit_gaps.append(vname)
        if not anchor:
            result["warnings"].append(f"Variable '{vname}' has no explicit source anchor.")
        result["variable_audit"][vname] = {
            "value": fv,
            "unit": unit_str,
            "anchor": anchor,
            "status": "available",
        }

    # Check if any required variable is missing -> strictly not_computable / insufficient_evidence
    if missing_vars:
        result["status"] = "not_computable"
        result["reason"] = "insufficient_evidence"
        result["missing_variables"] = missing_vars
        result["dimensional_check"] = {
            "status": "blocked_missing_inputs",
            "input_units": unit_map,
            "expected_unit": expected_unit or "not reported",
            "unit_gaps": unit_gaps,
        }
        return result

    # Evaluate domain / boundary conditions before main computation
    for dcheck in domain_checks_in:
        if not isinstance(dcheck, str) or not dcheck.strip():
            continue
        try:
            dtree, dids = extract_ast_identifiers(dcheck)
            if all(did in env for did in dids):
                ok = bool(safe_eval_ast(dtree, env))
                result["domain_checks"].append({"condition": dcheck, "satisfied": ok})
                if not ok:
                    result["warnings"].append(f"Domain condition violated: {dcheck}")
            else:
                result["domain_checks"].append({"condition": dcheck, "satisfied": None, "note": "unreferenced_variable"})
        except Exception as exc:
            result["domain_checks"].append({"condition": dcheck, "satisfied": None, "error": str(exc)})

    result["substituted_expr"] = substitute_expr_readable(expr, env)
    result["intermediate_values"] = extract_intermediate_values(tree, expr, env)

    # Evaluate main expression
    try:
        computed = float(safe_eval_ast(tree, env))
    except ZeroDivisionError as exc:
        result["status"] = "domain_error"
        result["reason"] = f"zero_division: {exc}"
        return result
    except (ValueError, OverflowError, ArithmeticError) as exc:
        result["status"] = "arithmetic_error"
        result["reason"] = str(exc)
        return result

    if math.isnan(computed) or math.isinf(computed):
        result["status"] = "arithmetic_error"
        result["reason"] = f"non_finite_result:{computed}"
        return result

    result["computed_value"] = computed
    exact_d = try_exact_decimal(tree, env_dec)
    if exact_d is not None:
        result["exact_decimal"] = format(exact_d.normalize(), "f") if exact_d != 0 else "0"

    # Dimensional consistency summary
    result["dimensional_check"] = {
        "status": "units_recorded" if not unit_gaps else "partial_missing_units",
        "input_units": unit_map,
        "expected_unit": expected_unit or "not reported",
        "unit_gaps": unit_gaps,
        "conversions_applied": len(result["unit_conversions"]),
    }

    # Compare against expected_value if provided
    exp_f, _, exp_err = parse_numeric_value(expected_raw) if expected_raw is not None else (None, None, None)
    if exp_f is not None:
        abs_diff = abs(computed - exp_f)
        rel_diff = (abs_diff / abs(exp_f)) if exp_f != 0 else (0.0 if abs_diff == 0 else None)
        sign_mismatch = (computed != 0 and exp_f != 0) and ((computed > 0) != (exp_f > 0))
        oom_log10 = None
        if computed != 0 and exp_f != 0:
            oom_log10 = round(math.log10(abs(computed / exp_f)), 4)

        within_tol = (abs_diff <= tol_abs) or (rel_diff is not None and rel_diff <= tol_rel)
        result["comparison"] = {
            "expected_value": exp_f,
            "computed_value": computed,
            "abs_diff": abs_diff,
            "rel_diff": rel_diff,
            "tolerance_rel": tol_rel,
            "tolerance_abs": tol_abs,
            "within_tolerance": within_tol,
            "sign_mismatch": sign_mismatch,
            "order_of_magnitude_log10_ratio": oom_log10,
        }
        if within_tol:
            result["status"] = "passed"
            result["reason"] = "matched_within_tolerance"
        else:
            result["status"] = "discrepancy"
            reasons = ["outside_tolerance"]
            if sign_mismatch:
                reasons.append("sign_mismatch")
            if oom_log10 is not None and abs(oom_log10) >= 0.8:
                reasons.append(f"order_of_magnitude_shift_10^{oom_log10}")
            result["reason"] = "; ".join(reasons)
    else:
        result["status"] = "computed_no_expected"
        result["reason"] = "computed_without_expected_target" if exp_err is None else f"expected_unusable:{exp_err}"

    return result


def run_verification(spec_path: Path, out_path: Path) -> Dict[str, Any]:
    raw = json.loads(spec_path.read_text(encoding="utf-8"))
    if isinstance(raw, list):
        items = raw
    elif isinstance(raw, dict):
        items = raw.get("checks") or raw.get("items") or raw.get("equations") or []
    else:
        raise ValueError("calc_spec.json must be a JSON list or an object containing 'checks'/'items'")

    results = [evaluate_check_item(it, idx) for idx, it in enumerate(items, start=1) if isinstance(it, dict)]

    counts: Dict[str, int] = {}
    for r in results:
        st = r["status"]
        counts[st] = counts.get(st, 0) + 1

    report: Dict[str, Any] = {
        "spec_path": str(spec_path),
        "total_checks": len(results),
        "status_counts": counts,
        "has_discrepancy": counts.get("discrepancy", 0) > 0,
        "has_not_computable": counts.get("not_computable", 0) > 0,
        "results": results,
    }

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify numerical calculations and symbolic derivations safely.")
    parser.add_argument("--spec", required=True, help="Path to calc_spec.json")
    parser.add_argument("--out", required=True, help="Path to output calc_report.json")
    args = parser.parse_args()

    report = run_verification(Path(args.spec), Path(args.out))
    print(json.dumps({
        "out": args.out,
        "total_checks": report["total_checks"],
        "status_counts": report["status_counts"],
        "has_discrepancy": report["has_discrepancy"],
        "has_not_computable": report["has_not_computable"],
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
