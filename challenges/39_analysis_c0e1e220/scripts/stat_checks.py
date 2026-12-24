#!/usr/bin/env python3
"""Deterministic statistical primitives with pure-stdlib fallbacks & optional scipy acceleration.

Computes exact/reproducible two-group comparisons (Welch t, Mann-Whitney U, Cohen's d,
Hedges' g, Cliff's delta, 95% CI), correlations (Pearson r + Fisher-z 95% CI, Spearman rho),
2x2 contingency tests (Chi-square, exact Fisher hypergeometric p, Odds Ratio, Cramer's V),
and multiple-testing adjustments (Bonferroni, Holm-Bonferroni, Benjamini-Hochberg FDR).

Usage:
  PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/stat_checks.py \
      --test two-group --a 10.2,10.5,9.8 --b 14.8,15.1,14.6
  PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/stat_checks.py \
      --test adjust --pvals 0.01,0.04,0.20
"""
from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse
import csv
import json
import math
import statistics
from pathlib import Path
from typing import Any

try:
    from scipy import stats as _scipy_stats  # type: ignore
except Exception:
    _scipy_stats = None


def _norm_cdf(z: float) -> float:
    return 0.5 * (1.0 + math.erf(z / math.sqrt(2.0)))


def _t_two_sided_p(t_val: float, df: float) -> float:
    if df <= 0 or not math.isfinite(t_val):
        return float("nan")
    if _scipy_stats is not None:
        return float(2.0 * _scipy_stats.t.sf(abs(t_val), df))
    # Regularized incomplete beta via Lentz continued fraction for exact t-distribution CDF
    x = df / (df + t_val * t_val)
    a = df / 2.0
    b = 0.5
    return float(_reg_inc_beta(x, a, b))


def _t_crit_95(df: float) -> float:
    if _scipy_stats is not None and df > 0:
        return float(_scipy_stats.t.ppf(0.975, df))
    # Cornish-Fisher approximation accurate to <1e-3 for df >= 2
    if df <= 1:
        return 12.7062
    z = 1.959963984540054
    return z + (z**3 + z) / (4.0 * df) + (5.0 * z**5 + 16.0 * z**3 + 3.0 * z) / (96.0 * df * df)


def _reg_inc_beta(x: float, a: float, b: float) -> float:
    if x <= 0.0:
        return 0.0
    if x >= 1.0:
        return 1.0
    lbeta = math.lgamma(a) + math.lgamma(b) - math.lgamma(a + b)
    front = math.exp(a * math.log(x) + b * math.log(1.0 - x) - lbeta)
    if x < (a + 1.0) / (a + b + 2.0):
        return front * _betacf(x, a, b) / a
    return 1.0 - front * _betacf(1.0 - x, b, a) / b


def _betacf(x: float, a: float, b: float) -> float:
    eps = 3e-12
    fpmin = 1e-30
    qab, qap, qam = a + b, a + 1.0, a - 1.0
    c = 1.0
    d = 1.0 - qab * x / qap
    if abs(d) < fpmin:
        d = fpmin
    d = 1.0 / d
    h = d
    for m in range(1, 200):
        m2 = 2 * m
        aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        d = 1.0 + aa * d
        c = 1.0 + aa / c
        if abs(d) < fpmin:
            d = fpmin
        if abs(c) < fpmin:
            c = fpmin
        d = 1.0 / d
        h *= d * c
        aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
        d = 1.0 + aa * d
        c = 1.0 + aa / c
        if abs(d) < fpmin:
            d = fpmin
        if abs(c) < fpmin:
            c = fpmin
        d = 1.0 / d
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < eps:
            break
    return h


def _ranks(vals: list[float]) -> list[float]:
    n = len(vals)
    order = sorted(range(n), key=lambda i: vals[i])
    ranks = [0.0] * n
    i = 0
    while i < n:
        j = i
        while j + 1 < n and vals[order[j + 1]] == vals[order[i]]:
            j += 1
        avg_r = 0.5 * (i + j) + 1.0
        for k in range(i, j + 1):
            ranks[order[k]] = avg_r
        i = j + 1
    return ranks


def two_group_compare(a: list[float], b: list[float], label_a: str = "group_a", label_b: str = "group_b") -> dict[str, Any]:
    na, nb = len(a), len(b)
    if na < 2 or nb < 2:
        return {"error": f"Insufficient sample size (n_{label_a}={na}, n_{label_b}={nb}); need >=2 per group."}
    ma, mb = statistics.mean(a), statistics.mean(b)
    va, vb = statistics.variance(a), statistics.variance(b)
    sda, sdb = math.sqrt(va), math.sqrt(vb)
    diff = ma - mb
    se = math.sqrt(va / na + vb / nb)
    if se > 0:
        t_stat = diff / se
        num = (va / na + vb / nb) ** 2
        den = ((va / na) ** 2) / (na - 1) + ((vb / nb) ** 2) / (nb - 1)
        df = num / den if den > 0 else float(na + nb - 2)
        p_welch = _t_two_sided_p(t_stat, df)
        tcrit = _t_crit_95(df)
        ci_low, ci_high = diff - tcrit * se, diff + tcrit * se
    else:
        t_stat, df, p_welch, ci_low, ci_high = 0.0, float(na + nb - 2), 1.0, diff, diff

    # Pooled SD for Cohen's d / Hedges' g
    sp = math.sqrt(((na - 1) * va + (nb - 1) * vb) / (na + nb - 2)) if (na + nb > 2) else 0.0
    cohen_d = (diff / sp) if sp > 0 else None
    j_corr = 1.0 - 3.0 / (4.0 * (na + nb - 2) - 1.0) if (na + nb > 3) else 1.0
    hedges_g = (cohen_d * j_corr) if cohen_d is not None else None

    # Mann-Whitney U & Cliff's delta
    combined = a + b
    rnk = _ranks(combined)
    r_a = sum(rnk[:na])
    u_a = r_a - na * (na + 1) / 2.0
    u_b = na * nb - u_a
    cliff_delta = (2.0 * u_a / (na * nb)) - 1.0
    if _scipy_stats is not None:
        mw = _scipy_stats.mannwhitneyu(a, b, alternative="two-sided")
        p_mw = float(mw.pvalue)
    else:
        mu_u = na * nb / 2.0
        # Tie correction
        counts: dict[float, int] = {}
        for x in combined:
            counts[x] = counts.get(x, 0) + 1
        nt = na + nb
        tie_term = sum(c * c * c - c for c in counts.values() if c > 1)
        var_u = (na * nb / 12.0) * ((nt + 1.0) - tie_term / (nt * (nt - 1.0))) if nt > 1 else 0.0
        if var_u > 0:
            z_u = (abs(u_a - mu_u) - 0.5) / math.sqrt(var_u)
            p_mw = max(0.0, min(1.0, 2.0 * (1.0 - _norm_cdf(max(0.0, z_u)))))
        else:
            p_mw = 1.0

    var_ratio = (max(va, vb) / min(va, vb)) if min(va, vb) > 0 else None
    return {
        "backend": "scipy" if _scipy_stats is not None else "stdlib",
        "direction": f"{label_a} - {label_b}",
        "groups": {
            label_a: {"n": na, "mean": round(ma, 6), "sd": round(sda, 6), "median": round(statistics.median(a), 6)},
            label_b: {"n": nb, "mean": round(mb, 6), "sd": round(sdb, 6), "median": round(statistics.median(b), 6)},
        },
        "mean_diff": round(diff, 6),
        "ci_95_mean_diff": [round(ci_low, 6), round(ci_high, 6)],
        "welch_t": {"t": round(t_stat, 6), "df": round(df, 4), "p_value": round(p_welch, 8)},
        "mann_whitney_u": {"u_stat": round(u_a, 4), "u_alt": round(u_b, 4), "p_value": round(p_mw, 8)},
        "effect_sizes": {
            "cohens_d": round(cohen_d, 6) if cohen_d is not None else None,
            "hedges_g": round(hedges_g, 6) if hedges_g is not None else None,
            "cliffs_delta": round(cliff_delta, 6),
        },
        "variance_ratio": round(var_ratio, 4) if var_ratio is not None else None,
    }


def correlation_check(x: list[float], y: list[float]) -> dict[str, Any]:
    n = min(len(x), len(y))
    if n < 3:
        return {"error": f"Insufficient paired observations (n={n}); need >=3."}
    x, y = x[:n], y[:n]
    mx, my = statistics.mean(x), statistics.mean(y)
    sxx = sum((xi - mx) ** 2 for xi in x)
    syy = sum((yi - my) ** 2 for yi in y)
    sxy = sum((xi - mx) * (yi - my) for xi, yi in zip(x, y))
    if sxx == 0 or syy == 0:
        return {"error": "Zero variance in x or y; correlation undefined."}
    r = max(-1.0, min(1.0, sxy / math.sqrt(sxx * syy)))
    if abs(r) >= 1.0:
        p_pearson = 0.0
        ci_r = [r, r]
    else:
        t_r = r * math.sqrt((n - 2) / (1.0 - r * r))
        p_pearson = _t_two_sided_p(t_r, n - 2)
        if n > 3:
            fz = 0.5 * math.log((1.0 + r) / (1.0 - r))
            se_z = 1.0 / math.sqrt(n - 3)
            ci_r = [round(math.tanh(fz - 1.959964 * se_z), 6), round(math.tanh(fz + 1.959964 * se_z), 6)]
        else:
            ci_r = [None, None]
    rx, ry = _ranks(x), _ranks(y)
    mrx, mry = statistics.mean(rx), statistics.mean(ry)
    srxx = sum((a - mrx) ** 2 for a in rx)
    sryy = sum((b - mry) ** 2 for b in ry)
    srxy = sum((a - mrx) * (b - mry) for a, b in zip(rx, ry))
    rho = max(-1.0, min(1.0, srxy / math.sqrt(srxx * sryy))) if (srxx > 0 and sryy > 0) else 0.0
    p_spearman = 0.0 if abs(rho) >= 1.0 else _t_two_sided_p(rho * math.sqrt((n - 2) / (1.0 - rho * rho)), n - 2)
    return {
        "backend": "scipy" if _scipy_stats is not None else "stdlib",
        "n": n,
        "pearson": {"r": round(r, 6), "r2": round(r * r, 6), "p_value": round(p_pearson, 8), "ci_95": ci_r},
        "spearman": {"rho": round(rho, 6), "p_value": round(p_spearman, 8)},
    }


def _hypergeom_pmf(k: int, r1: int, r2: int, c1: int) -> float:
    n = r1 + r2
    c2 = n - c1
    if k < max(0, c1 - r2) or k > min(r1, c1):
        return 0.0
    log_p = (
        math.lgamma(r1 + 1) - math.lgamma(k + 1) - math.lgamma(r1 - k + 1)
        + math.lgamma(r2 + 1) - math.lgamma(c1 - k + 1) - math.lgamma(r2 - (c1 - k) + 1)
        - (math.lgamma(n + 1) - math.lgamma(c1 + 1) - math.lgamma(c2 + 1))
    )
    return math.exp(log_p)


def contingency_2x2(a: int, b: int, c: int, d: int) -> dict[str, Any]:
    n = a + b + c + d
    if n <= 0 or min(a, b, c, d) < 0:
        return {"error": "Invalid 2x2 counts"}
    r1, r2, c1, c2 = a + b, c + d, a + c, b + d
    exp = [r1 * c1 / n, r1 * c2 / n, r2 * c1 / n, r2 * c2 / n]
    min_exp = min(exp)
    chi2 = sum(((obs - e) ** 2) / e for obs, e in zip((a, b, c, d), exp) if e > 0)
    p_chi2 = math.erfc(math.sqrt(chi2 / 2.0)) if chi2 >= 0 else 1.0
    # Exact two-sided Fisher test (sum of probabilities <= observed)
    p_obs = _hypergeom_pmf(a, r1, r2, c1)
    lo_k = max(0, c1 - r2)
    hi_k = min(r1, c1)
    p_fisher = min(1.0, sum(pmf for k in range(lo_k, hi_k + 1) if (pmf := _hypergeom_pmf(k, r1, r2, c1)) <= p_obs * (1.0 + 1e-12)))
    cramers_v = math.sqrt(chi2 / n) if n > 0 else 0.0
    if b > 0 and c > 0 and a > 0 and d > 0:
        odds_ratio = (a * d) / (b * c)
        se_log = math.sqrt(1.0 / a + 1.0 / b + 1.0 / c + 1.0 / d)
        or_ci = [round(math.exp(math.log(odds_ratio) - 1.959964 * se_log), 6), round(math.exp(math.log(odds_ratio) + 1.959964 * se_log), 6)]
    else:
        odds_ratio = (a * d) / (b * c) if (b * c) > 0 else None
        or_ci = [None, None]
    return {
        "counts": [[a, b], [c, d]],
        "n": n,
        "min_expected_cell": round(min_exp, 4),
        "prefer_fisher_exact": bool(min_exp < 5.0),
        "chi_square": {"chi2": round(chi2, 6), "df": 1, "p_value": round(p_chi2, 8)},
        "fisher_exact": {"p_value": round(p_fisher, 8)},
        "effect_sizes": {
            "odds_ratio": round(odds_ratio, 6) if odds_ratio is not None else None,
            "odds_ratio_ci_95": or_ci,
            "cramers_v": round(cramers_v, 6),
        },
    }


def adjust_pvalues(pvals: list[float]) -> dict[str, Any]:
    m = len(pvals)
    if m == 0:
        return {"error": "No p-values provided"}
    if any(not math.isfinite(p) or p < 0.0 or p > 1.0 for p in pvals):
        return {"error": "All raw p-values must lie in [0, 1]"}
    bonf = [round(min(1.0, p * m), 8) for p in pvals]
    # Holm-Bonferroni
    order = sorted(range(m), key=lambda i: pvals[i])
    holm = [0.0] * m
    running = 0.0
    for rank_idx, orig_idx in enumerate(order):
        adj = min(1.0, max(running, pvals[orig_idx] * (m - rank_idx)))
        running = adj
        holm[orig_idx] = round(adj, 8)
    # Benjamini-Hochberg FDR
    bh = [0.0] * m
    running_bh = 1.0
    for rank_rev in range(m - 1, -1, -1):
        orig_idx = order[rank_rev]
        val = min(running_bh, pvals[orig_idx] * m / (rank_rev + 1))
        running_bh = val
        bh[orig_idx] = round(min(1.0, val), 8)
    return {"m": m, "raw": pvals, "bonferroni": bonf, "holm": holm, "bh_fdr": bh}


def _parse_floats(spec: str) -> list[float]:
    return [float(x.strip()) for x in spec.split(",") if x.strip()]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Deterministic statistical computation helper.")
    ap.add_argument("--test", required=True, choices=["two-group", "corr", "contingency", "adjust"])
    ap.add_argument("--csv", default="", help="Optional CSV file path")
    ap.add_argument("--value-col", default="")
    ap.add_argument("--group-col", default="")
    ap.add_argument("--x-col", default="")
    ap.add_argument("--y-col", default="")
    ap.add_argument("--a", default="")
    ap.add_argument("--b", default="")
    ap.add_argument("--counts", default="", help="2x2 counts as a,b,c,d")
    ap.add_argument("--pvals", default="", help="Comma-separated raw p-values")
    args = ap.parse_args(argv)

    res: dict[str, Any]
    if args.test == "two-group":
        if args.csv and args.value_col and args.group_col:
            groups: dict[str, list[float]] = {}
            with Path(args.csv).open(encoding="utf-8-sig", newline="") as fh:
                for row in csv.DictReader(fh):
                    g = (row.get(args.group_col) or "").strip()
                    v = (row.get(args.value_col) or "").strip()
                    if not g or not v:
                        continue
                    try:
                        fv = float(v)
                        if math.isfinite(fv):
                            groups.setdefault(g, []).append(fv)
                    except ValueError:
                        continue
            keys = sorted(groups.keys())
            if len(keys) != 2:
                res = {"error": f"Expected exactly 2 groups in '{args.group_col}', found {len(keys)}: {keys}"}
            else:
                res = two_group_compare(groups[keys[0]], groups[keys[1]], keys[0], keys[1])
        else:
            res = two_group_compare(_parse_floats(args.a), _parse_floats(args.b))
    elif args.test == "corr":
        if args.csv and args.x_col and args.y_col:
            xs, ys = [], []
            with Path(args.csv).open(encoding="utf-8-sig", newline="") as fh:
                for row in csv.DictReader(fh):
                    try:
                        fx, fy = float(row[args.x_col]), float(row[args.y_col])
                        if math.isfinite(fx) and math.isfinite(fy):
                            xs.append(fx)
                            ys.append(fy)
                    except (ValueError, KeyError, TypeError):
                        continue
            res = correlation_check(xs, ys)
        else:
            res = correlation_check(_parse_floats(args.a), _parse_floats(args.b))
    elif args.test == "contingency":
        parts = [int(x.strip()) for x in args.counts.split(",") if x.strip()]
        if len(parts) != 4:
            res = {"error": "Provide exactly 4 integers in --counts a,b,c,d"}
        else:
            res = contingency_2x2(*parts)
    else:
        res = adjust_pvalues(_parse_floats(args.pvals))

    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 1 if "error" in res else 0


if __name__ == "__main__":
    raise SystemExit(main())
