"""Deterministic biological-unit statistics for S04 (official Topic #229 contract + s04/v1 compatibility)."""
import sys
sys.dont_write_bytecode = True

import csv
import hashlib
import json
import math
import statistics as st
from collections import defaultdict
from pathlib import Path


class Unsupported(ValueError):
    pass


_MISSING_VALUE_TOKENS = frozenset({
    '', 'na', 'n/a', 'nan', 'null', 'none', '-', '--', '.', '..',
    'nd', 'n.d.', 'blq', 'bdl', 'lloq', '<lloq', '<lod', 'lod',
    'missing', '#n/a', '#na', '#value!', '#div/0!', '#num!', '#ref!',
    'inf', '+inf', '-inf', 'infinity', '+infinity', '-infinity',
})

_MISSING_ID_TOKENS = frozenset({
    '', 'na', 'n/a', 'nan', 'null', 'none',
})


def require(ok, message):
    if not ok:
        raise Unsupported(message)


def load_json(path):
    def constant(x):
        raise ValueError('Non-JSON numeric constant: ' + x)

    def pairs(items):
        d = {}
        for k, v in items:
            if k in d:
                raise ValueError('Duplicate JSON key: ' + k)
            d[k] = v
        return d

    return json.loads(
        Path(path).read_text(encoding='utf-8-sig'),
        parse_constant=constant,
        object_pairs_hook=pairs,
    )


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def pointer(data, path):
    if path == '':
        return data
    require(isinstance(path, str) and path.startswith('/'), 'JSON pointer must begin with /')
    for key in path[1:].split('/'):
        key = key.replace('~1', '/').replace('~0', '~')
        data = data[int(key)] if isinstance(data, list) else data[key]
    return data


def fields(obj, required, optional=()):
    require(isinstance(obj, dict), 'Expected an object')
    require(set(required) <= set(obj), 'Missing fields: ' + str(set(required) - set(obj)))
    require(
        set(obj) <= set(required) | set(optional),
        'Unsupported fields: ' + str(set(obj) - set(required) - set(optional)),
    )


def _betacf(a, b, x):
    """Lentz continued fraction for regularized incomplete beta I_x(a, b)."""
    max_iter = 200
    eps = 3.0e-15
    fpmin = 1.0e-300
    qab = a + b
    qap = a + 1.0
    qam = a - 1.0
    c = 1.0
    d = 1.0 - qab * x / qap
    if abs(d) < fpmin:
        d = fpmin
    d = 1.0 / d
    h = d
    for m in range(1, max_iter + 1):
        m2 = 2 * m
        aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        d = 1.0 + aa * d
        if abs(d) < fpmin:
            d = fpmin
        c = 1.0 + aa / c
        if abs(c) < fpmin:
            c = fpmin
        d = 1.0 / d
        h *= d * c
        aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
        d = 1.0 + aa * d
        if abs(d) < fpmin:
            d = fpmin
        c = 1.0 + aa / c
        if abs(c) < fpmin:
            c = fpmin
        d = 1.0 / d
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < eps:
            break
    return h


def _betainc(a, b, x):
    if x <= 0.0:
        return 0.0
    if x >= 1.0:
        return 1.0
    bt = math.exp(
        math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b)
        + a * math.log(x) + b * math.log(1.0 - x)
    )
    if x < (a + 1.0) / (a + b + 2.0):
        return bt * _betacf(a, b, x) / a
    return 1.0 - bt * _betacf(b, a, 1.0 - x) / b


def _student_t_ppf(p, df, force_stdlib=False):
    """Exact Student-t quantile using scipy if available, else pure-stdlib incomplete beta bisection."""
    if not force_stdlib:
        try:
            from scipy.stats import t as _t_dist
            return float(_t_dist.ppf(p, df))
        except ImportError:
            pass
    require(0.0 < p < 1.0 and df >= 1, 'Invalid Student-t quantile parameters')
    if p == 0.5:
        return 0.0
    if p < 0.5:
        return -_student_t_ppf(1.0 - p, df, force_stdlib=True)
    if df == 1:
        return math.tan(math.pi * (p - 0.5))
    if df == 2:
        return (2.0 * p - 1.0) / math.sqrt(2.0 * p * (1.0 - p))
    target = 2.0 * (1.0 - p)
    lo, hi = 0.0, 1.0
    while _betainc(df / 2.0, 0.5, df / (df + hi * hi)) > target:
        hi *= 2.0
    for _ in range(100):
        mid = 0.5 * (lo + hi)
        val = _betainc(df / 2.0, 0.5, df / (df + mid * mid))
        if val > target:
            lo = mid
        else:
            hi = mid
        if hi - lo <= 1e-13 * max(1.0, mid):
            break
    return 0.5 * (lo + hi)


def _linear_quantile(vals, q):
    """Linear-interpolated quantile matching NumPy percentile definition."""
    s = sorted(vals)
    pos = (len(s) - 1) * q
    lo = math.floor(pos)
    hi = math.ceil(pos)
    return s[lo] + (s[hi] - s[lo]) * (pos - lo)


def _read_csv_header_and_rows(raw_path):
    """Read CSV safely with stdlib csv.reader (UTF-8 BOM safe, duplicate-header safe)."""
    with Path(raw_path).open(encoding='utf-8-sig', newline='') as f:
        reader = csv.reader(f)
        header = None
        rows = []
        for rownum, row in enumerate(reader, 1):
            if header is None:
                if not row or all(not c.strip() for c in row):
                    continue
                header = [c.strip() for c in row]
                continue
            if not row or all(not c.strip() for c in row):
                continue
            rows.append((rownum, row))
    return header or [], rows


def _resolve_col_index(col_name, headers):
    """Map column name to first matching index in stripped CSV headers (1D safe)."""
    target = col_name.strip()
    for idx, h in enumerate(headers):
        if h == target:
            return idx
    low = target.lower()
    for idx, h in enumerate(headers):
        if h.lower() == low:
            return idx
    return None


def _match_header_name(col_name, headers):
    if not headers:
        return col_name.strip()
    idx = _resolve_col_index(col_name, headers)
    return headers[idx] if idx is not None else col_name.strip()


def _as_col_list(val):
    if val is None or val is False:
        return []
    if isinstance(val, str):
        s = val.strip()
        return [s] if s else []
    if isinstance(val, list):
        out = []
        for item in val:
            if isinstance(item, str) and item.strip():
                out.append(item.strip())
        return out
    return []


def _iter_non_column_dicts(obj):
    if not isinstance(obj, dict):
        return
    yield obj
    for k in ('design', 'stats', 'statistics', 'analysis', 'summary', 'plot', 'figure', 'labels', 'axes'):
        sub = obj.get(k)
        if isinstance(sub, dict):
            yield sub


def _find_key(obj, aliases, containers):
    for d in containers:
        for k in aliases:
            if k in d and d[k] is not None:
                return d[k], k
    return None, None


def _key_explicitly_null(aliases, containers):
    for d in containers:
        for k in aliases:
            if k in d:
                return d[k] is None or d[k] is False or (isinstance(d[k], str) and not d[k].strip())
    return False


def _pick_header_fallback(headers, candidates, used):
    if not headers:
        return None
    low_map = {}
    for h in headers:
        if h not in used and h.lower() not in low_map:
            low_map[h.lower()] = h
    for cand in candidates:
        if cand in low_map:
            return low_map[cand]
    return None


def _parse_scale(original, containers):
    val, key = _find_key(original, (
        'scale', 'transform', 'transformation', 'analysis_scale', 'y_scale',
        'value_scale', 'scale_type', 'log_transform', 'use_log', 'is_log', 'log',
    ), containers)
    if val is None:
        return 'linear', True
    if isinstance(val, bool):
        if key in ('log_transform', 'use_log', 'is_log', 'log'):
            return ('log10' if val else 'linear'), False
        return 'linear', False
    if isinstance(val, dict):
        inner = val.get('type') or val.get('name') or val.get('scale') or val.get('transform') or val.get('method')
        if inner is not None:
            val = inner
    if isinstance(val, str):
        low = val.strip().lower().replace('-', '_').replace(' ', '_')
        if low in ('linear', 'lin', 'none', 'raw', 'original', 'identity', 'arithmetic', 'false'):
            return 'linear', False
        if low in ('log', 'log10', 'log_10', 'logarithmic', 'geometric', 'base10', 'log10_scale', 'true'):
            return 'log10', False
    raise Unsupported(f'Unsupported scale specification: {val!r}')


def _parse_tech_agg(original, containers):
    val, _ = _find_key(original, (
        'technical_aggregate', 'tech_aggregate', 'tech_agg', 'technical_aggregation',
        'technical_summary', 'tech_summary', 'tech_method', 'replicate_aggregate',
        'replicate_aggregation', 'tech_reducer', 'aggregate', 'aggregation',
    ), containers)
    if val is None:
        return 'mean', True
    if isinstance(val, dict):
        val = val.get('method') or val.get('func') or val.get('type') or val.get('reducer')
    if isinstance(val, str):
        low = val.strip().lower().replace('-', '_').replace(' ', '_')
        if low in ('mean', 'average', 'avg', 'arithmetic_mean', 'geometric_mean'):
            return 'mean', False
        if low in ('median', 'med'):
            return 'median', False
    raise Unsupported(f'Unsupported technical aggregation: {val!r}')


def _parse_error(original, containers):
    val, _ = _find_key(original, (
        'error_bar', 'error', 'error_bars', 'error_type', 'errorbar',
        'uncertainty', 'spread', 'dispersion', 'interval',
    ), containers)
    if val is None:
        return {'type': 'SEM'}, True
    if val is False:
        return {'type': 'none'}, False
    if isinstance(val, str):
        low = val.strip().lower().replace('-', '_').replace(' ', '_')
        if low in ('sd', 'std', 'stdev', 'standard_deviation', '1sd', 'mean_sd', 'gsd'):
            return {'type': 'SD'}, False
        if low in ('sem', 'se', 'stderr', 'standard_error', 'mean_sem', 'gsem'):
            return {'type': 'SEM'}, False
        if low in ('ci95', 'ci', '95ci', '95%_ci', '95_ci', 'ci_95', 't_ci95', 't_ci', '95pct_ci'):
            return {'type': 'CI', 'method': 't', 'level': 0.95}, False
        if low in ('ci90', '90ci', '90%_ci', 'ci_90'):
            return {'type': 'CI', 'method': 't', 'level': 0.90}, False
        if low in ('ci99', '99ci', '99%_ci', 'ci_99'):
            return {'type': 'CI', 'method': 't', 'level': 0.99}, False
        if low in ('z_ci95', 'normal_ci95', 'normal_ci'):
            return {'type': 'CI', 'method': 'normal', 'level': 0.95}, False
        if low in ('iqr', 'interquartile_range', 'q25_q75', 'median_iqr', 'quartiles'):
            return {'type': 'IQR'}, False
        if low in ('none', 'off', 'null', ''):
            return {'type': 'none'}, False
        raise Unsupported(f'Unsupported error_bar type: {val!r}')
    if isinstance(val, dict):
        raw_t = val.get('type') or val.get('kind') or val.get('metric') or val.get('error_type') or val.get('name')
        if raw_t is None and 'level' in val:
            raw_t = 'CI'
        require(isinstance(raw_t, str) and raw_t.strip(), f'Invalid error object: {val!r}')
        base, _ = _parse_error({'error_bar': raw_t}, [{'error_bar': raw_t}])
        if base['type'] == 'CI':
            method = str(val.get('method', val.get('distribution', base['method']))).strip().lower()
            if method in ('t', 'student', 'student_t', 'student-t'):
                method = 't'
            elif method in ('normal', 'z', 'gaussian'):
                method = 'normal'
            else:
                raise Unsupported(f'Unsupported CI method: {method!r}')
            lvl = val.get('level', val.get('confidence', val.get('alpha', base['level'])))
            require(isinstance(lvl, (int, float)) and not isinstance(lvl, bool), 'CI level must be numeric')
            lvl = float(lvl)
            if 1.0 < lvl < 100.0:
                lvl = lvl / 100.0
            require(0.0 < lvl < 1.0, f'CI level must be in (0, 1): {lvl}')
            return {'type': 'CI', 'method': method, 'level': lvl}, False
        return base, False
    raise Unsupported(f'Unsupported error specification: {val!r}')


def _parse_pairing(original, containers):
    raw_pairing = original.get('pairing')
    if raw_pairing is None:
        for d in containers[1:]:
            if 'pairing' in d and d['pairing'] is not None:
                raw_pairing = d['pairing']
                break
    paired_val, _ = _find_key(original, (
        'paired', 'is_paired', 'matched', 'repeated_measures',
        'design_type', 'experiment_design', 'study_design',
    ), containers)
    enabled = None
    blocks = None
    pair_col_in_pairing = None
    if isinstance(raw_pairing, bool):
        enabled = raw_pairing
    elif isinstance(raw_pairing, str):
        low = raw_pairing.strip().lower().replace('-', '_').replace(' ', '_')
        if low in ('paired', 'matched', 'true', 'yes', 'within_subject', 'repeated_measures'):
            enabled = True
        elif low in ('unpaired', 'independent', 'false', 'no', 'none', 'between_subject'):
            enabled = False
    elif isinstance(raw_pairing, dict):
        if isinstance(raw_pairing.get('enabled'), bool):
            enabled = raw_pairing['enabled']
        elif isinstance(raw_pairing.get('paired'), bool):
            enabled = raw_pairing['paired']
        blocks = raw_pairing.get('blocks') or raw_pairing.get('pair_blocks')
        pair_col_in_pairing = (
            raw_pairing.get('column') or raw_pairing.get('columns')
            or raw_pairing.get('pair_col') or raw_pairing.get('key')
        )
        if enabled is None and (blocks or pair_col_in_pairing):
            enabled = True

    if enabled is None and paired_val is not None:
        if isinstance(paired_val, bool):
            enabled = paired_val
        elif isinstance(paired_val, str):
            low = paired_val.strip().lower().replace('-', '_').replace(' ', '_')
            if low in ('paired', 'matched', 'within_subject', 'repeated_measures', 'true', 'yes'):
                enabled = True
            elif low in ('unpaired', 'independent', 'between_subject', 'false', 'no', 'none'):
                enabled = False

    if blocks is None:
        bval, _ = _find_key(original, ('pair_blocks', 'blocks', 'matching_blocks'), containers)
        if isinstance(bval, list):
            blocks = bval
    return enabled, blocks, pair_col_in_pairing


def normalize_organizer_design(original, raw_path=None):
    """Normalize official S04 design.json (and common organizer aliases) into canonical internal design."""
    require(isinstance(original, dict), 'design.json must be a JSON object')
    diagnostics = {'schema_mode': 'official_s04', 'ignored_keys': [], 'inferred_defaults': []}
    containers = list(_iter_non_column_dicts(original))

    known_root = {
        'interface', 'schema', 'version', 'case_id', 'id', 'name', 'title', 'figure_title', 'plot_title', 'chart_title',
        'columns', 'column_map', 'fields', 'mapping', 'variables', 'data', 'design',
        'stats', 'statistics', 'analysis', 'summary', 'plot', 'figure', 'labels', 'axes',
        'group_col', 'group_column', 'group_columns', 'group_cols', 'group', 'condition_col', 'condition_column',
        'condition', 'treatment_col', 'treatment', 'arm_col', 'factor_col', 'x_col', 'x_column', 'x',
        'unit_col', 'subject_col', 'subject_column', 'subject', 'subject_id_col', 'sample_col', 'sample_column',
        'sample', 'sample_id_col', 'bio_rep_col', 'bio_replicate_col', 'biological_replicate_col',
        'biological_id_col', 'bio_id_col', 'bio_col', 'individual_col', 'individual_id_col', 'individual',
        'donor_col', 'animal_col', 'mouse_col', 'patient_col', 'specimen_col', 'independent_unit_col',
        'tech_rep_col', 'tech_replicate_col', 'technical_replicate_col', 'technical_col', 'technical_id_col',
        'tech_id_col', 'tech_col', 'technical', 'replicate_col', 'rep_col', 'well_col', 'assay_rep_col',
        'pair_col', 'pair_column', 'pair_columns', 'pair_id_col', 'pair', 'pairing_col', 'match_col',
        'matched_col', 'block_col', 'subject_pair_col', 'paired_by', 'pair_key',
        'value_col', 'value_column', 'measurement_col', 'measurement_column', 'measure_col',
        'y_col', 'y_column', 'response_col', 'outcome_col', 'signal_col', 'intensity_col',
        'expression_col', 'reading_col', 'metric_col', 'value', 'y',
        'groups', 'group_order', 'conditions', 'condition_order', 'treatments', 'arms', 'categories', 'x_order', 'levels',
        'group_labels', 'condition_labels',
        'paired', 'is_paired', 'pairing', 'matched', 'repeated_measures', 'design_type', 'experiment_design',
        'study_design', 'pair_blocks', 'blocks', 'matching_blocks',
        'scale', 'transform', 'transformation', 'analysis_scale', 'y_scale', 'value_scale', 'scale_type',
        'log_transform', 'use_log', 'is_log', 'log',
        'technical_aggregate', 'tech_aggregate', 'tech_agg', 'technical_aggregation', 'technical_summary',
        'tech_summary', 'tech_method', 'replicate_aggregate', 'replicate_aggregation', 'tech_reducer',
        'aggregate', 'aggregation',
        'error', 'error_bar', 'error_bars', 'error_type', 'errorbar', 'uncertainty', 'spread', 'dispersion', 'interval',
        'invalid', 'missing_policy', 'na_policy', 'invalid_policy',
        'measure', 'y_label', 'ylabel', 'metric', 'measurement', 'measurement_name', 'variable', 'value_label',
        'outcome', 'endpoint', 'unit', 'units', 'y_unit', 'value_unit', 'measurement_unit',
        'unit_name', 'biological_unit', 'bio_unit_name', 'width_cm', 'height_cm',
        'x_label', 'xlabel', 'group_label', 'description',
    }
    for k in sorted(set(original) - known_root):
        diagnostics['ignored_keys'].append(f'/{k}')

    headers = []
    csv_rows = []
    if raw_path is not None and Path(raw_path).is_file():
        headers, csv_rows = _read_csv_header_and_rows(raw_path)

    # 1. Column roles (prioritize official design.json["columns"] = {group, unit, technical, value})
    col_dict = {}
    for ck in ('columns', 'column_map', 'fields', 'mapping', 'variables'):
        if isinstance(original.get(ck), dict):
            col_dict = original[ck]
            break
    col_containers = ([col_dict] if col_dict else []) + containers

    grp_val, _ = _find_key(original, (
        'group', 'group_col', 'group_column', 'group_columns', 'group_cols',
        'condition_col', 'condition_column', 'treatment_col', 'arm_col', 'factor_col',
        'x_col', 'x_column', 'category_col', 'condition', 'treatment', 'x',
    ), col_containers)
    grp_cols = [_match_header_name(c, headers) for c in _as_col_list(grp_val)]

    # Official key is columns.unit! Only look for bare 'unit' inside col_dict (not top-level measurement unit).
    unit_col_val = col_dict.get('unit') if isinstance(col_dict, dict) else None
    if unit_col_val is not None:
        samp_val = unit_col_val
    else:
        samp_val, _ = _find_key(original, (
            'unit_col', 'subject_col', 'subject_column', 'subject_id_col',
            'sample_col', 'sample_column', 'sample_id_col',
            'bio_rep_col', 'bio_replicate_col', 'biological_replicate_col',
            'biological_id_col', 'bio_id_col', 'bio_col',
            'individual_col', 'individual_id_col', 'donor_col', 'animal_col',
            'mouse_col', 'patient_col', 'specimen_col', 'replicate_unit_col',
            'independent_unit_col', 'subject', 'sample', 'individual', 'donor',
        ), col_containers)
    samp_cols = [_match_header_name(c, headers) for c in _as_col_list(samp_val)]

    tech_aliases = (
        'technical', 'tech_rep_col', 'tech_replicate_col', 'technical_replicate_col',
        'technical_col', 'technical_id_col', 'tech_id_col', 'tech_col',
        'replicate_col', 'rep_col', 'well_col', 'assay_rep_col',
        'measurement_id_col', 'subreplicate_col', 'repeat_col',
    )
    tech_explicit_null = _key_explicitly_null(tech_aliases, col_containers)
    tech_val, _ = _find_key(original, tech_aliases, col_containers)
    tech_cols = [_match_header_name(c, headers) for c in _as_col_list(tech_val)]

    val_raw, _ = _find_key(original, (
        'value', 'value_col', 'value_column', 'measurement_col', 'measurement_column', 'measure_col',
        'y_col', 'y_column', 'response_col', 'outcome_col', 'signal_col', 'intensity_col',
        'expression_col', 'reading_col', 'metric_col', 'y',
    ), col_containers)
    val_list = [_match_header_name(c, headers) for c in _as_col_list(val_raw)]
    val_col = val_list[0] if val_list else None

    paired_enabled, raw_blocks, pair_col_in_pairing = _parse_pairing(original, containers)
    pair_val, _ = _find_key(original, (
        'pair', 'pair_col', 'pair_column', 'pair_columns', 'pair_id_col', 'pairing_col',
        'match_col', 'matched_col', 'block_col', 'subject_pair_col', 'paired_by', 'pair_key',
    ), col_containers)
    if pair_val is None and pair_col_in_pairing is not None:
        pair_val = pair_col_in_pairing
    pair_cols = [_match_header_name(c, headers) for c in _as_col_list(pair_val)]

    # Header fallbacks ONLY when omitted (never override explicit technical=null!)
    used_h = set(grp_cols + samp_cols + tech_cols + pair_cols + ([val_col] if val_col else []))
    if not grp_cols:
        h = _pick_header_fallback(headers, ('group', 'condition', 'treatment', 'arm', 'factor', 'category'), used_h)
        if h:
            grp_cols = [h]
            used_h.add(h)
            diagnostics['inferred_defaults'].append(f'columns.group: {h}')
    if not samp_cols:
        h = _pick_header_fallback(headers, (
            'unit', 'subject_id', 'subject', 'sample_id', 'sample', 'bio_rep', 'bio_id',
            'biological_replicate', 'individual_id', 'individual', 'donor_id', 'donor',
            'mouse_id', 'mouse', 'patient_id', 'patient',
        ), used_h)
        if h:
            samp_cols = [h]
            used_h.add(h)
            diagnostics['inferred_defaults'].append(f'columns.unit: {h}')
    if not val_col:
        h = _pick_header_fallback(headers, (
            'value', 'measurement', 'measure', 'response', 'signal', 'expression', 'y', 'reading',
        ), used_h)
        if h:
            val_col = h
            used_h.add(h)
            diagnostics['inferred_defaults'].append(f'columns.value: {h}')

    has_technical = False
    if tech_cols:
        has_technical = True
    elif tech_explicit_null:
        has_technical = False
        tech_cols = ['__row_index__']
    else:
        # Only infer technical column if official columns dict didn't already declare columns without technical
        if not col_dict:
            h = _pick_header_fallback(headers, (
                'tech_rep', 'technical_replicate', 'tech_id', 'technical_id',
                'tech', 'replicate', 'rep', 'well', 'repeat',
            ), used_h)
            if h:
                tech_cols = [h]
                used_h.add(h)
                has_technical = True
                diagnostics['inferred_defaults'].append(f'columns.technical: {h}')
        if not tech_cols:
            has_technical = False
            tech_cols = ['__row_index__']

    require(
        grp_cols and samp_cols and val_col,
        'Could not resolve required group/unit/value columns from design.json and raw.csv',
    )

    if paired_enabled is None:
        paired_enabled = bool(pair_cols)
    if paired_enabled:
        if not pair_cols:
            pair_cols = list(samp_cols)
    else:
        pair_cols = []

    # 2. Target groups (ordered; rows outside groups will be dropped cleanly)
    label_map = {}
    for lk in ('group_labels', 'condition_labels', 'labels'):
        lm = original.get(lk)
        if isinstance(lm, dict):
            for k, v in lm.items():
                if isinstance(v, str) and v.strip():
                    label_map[str(k).strip()] = v.strip()

    raw_groups, _ = _find_key(original, (
        'groups', 'group_order', 'conditions', 'condition_order',
        'treatments', 'arms', 'categories', 'x_order', 'levels',
    ), containers)
    groups_norm = []
    if isinstance(raw_groups, list) and raw_groups:
        for item in raw_groups:
            if isinstance(item, str) and item.strip():
                gval = item.strip()
                groups_norm.append({'id': gval, 'values': [gval], 'label': label_map.get(gval, gval)})
            elif isinstance(item, dict):
                gid = str(item.get('id') or item.get('name') or item.get('key') or item.get('value') or '').strip()
                vals = item.get('values')
                if isinstance(vals, list) and len(vals) == len(grp_cols):
                    vals = [str(x).strip() for x in vals]
                else:
                    v0 = item.get('value', item.get('name', item.get('id', gid)))
                    vals = [str(v0).strip()] if len(grp_cols) == 1 else [str(x).strip() for x in v0]
                if not gid:
                    gid = '_'.join(vals)
                lbl = str(
                    item.get('label') or item.get('display_name') or item.get('title')
                    or label_map.get(gid) or gid
                ).strip()
                groups_norm.append({'id': gid, 'values': vals, 'label': lbl})
            else:
                raise Unsupported(f'Unsupported group entry: {item!r}')
    elif isinstance(raw_groups, dict) and raw_groups:
        for gk, gv in raw_groups.items():
            gks = str(gk).strip()
            lbl = gv.strip() if isinstance(gv, str) and gv.strip() else gks
            groups_norm.append({'id': gks, 'values': [gks], 'label': lbl})
    elif csv_rows and headers:
        grp_idxs = [_resolve_col_index(c, headers) for c in grp_cols]
        require(all(i is not None for i in grp_idxs), f'Missing CSV group columns: {grp_cols}')
        seen_g = []
        for _, r in csv_rows:
            tup = tuple(r[i].strip() if i < len(r) else '' for i in grp_idxs)
            if all(tup) and tup not in seen_g:
                seen_g.append(tup)
        require(seen_g, 'No groups declared in design.json and none found in raw.csv')
        diagnostics['inferred_defaults'].append(f'groups: inferred {[list(t) for t in seen_g]} from raw.csv')
        for tup in seen_g:
            gid = '_'.join(tup) if len(tup) > 1 else tup[0]
            groups_norm.append({'id': gid, 'values': list(tup), 'label': label_map.get(gid, gid)})
    else:
        raise Unsupported('Groups must be declared in design.json or inferable from raw.csv')

    group_ids = [g['id'] for g in groups_norm]
    if paired_enabled:
        if raw_blocks:
            blocks = raw_blocks
        else:
            require(len(group_ids) >= 2, 'Paired design requires at least 2 groups')
            blocks = [list(group_ids)]
    else:
        blocks = []

    # 3. Scale, technical aggregation, error bar, invalid policy
    scale, scale_inf = _parse_scale(original, containers)
    if scale_inf:
        diagnostics['inferred_defaults'].append('scale: linear')
    tech_agg, tech_inf = _parse_tech_agg(original, containers)
    if tech_inf:
        diagnostics['inferred_defaults'].append('technical_aggregate: mean')
    error_spec, err_inf = _parse_error(original, containers)
    if err_inf:
        diagnostics['inferred_defaults'].append('error_bar: SEM')

    inv_raw, _ = _find_key(original, ('invalid', 'missing_policy', 'na_policy', 'invalid_policy'), containers)
    if isinstance(inv_raw, dict):
        inv_m = inv_raw.get('measurement', 'exclude_row')
        inv_i = inv_raw.get('identity', 'exclude_row')
    elif isinstance(inv_raw, str) and inv_raw.strip().lower() in ('reject', 'error', 'strict'):
        inv_m, inv_i = 'reject', 'reject'
    else:
        inv_m, inv_i = 'exclude_row', 'exclude_row'

    # 4. Labels, biological unit_name, physical figure width_cm / height_cm
    y_label_val, _ = _find_key(original, (
        'y_label', 'ylabel', 'measure', 'metric', 'measurement', 'measurement_name',
        'variable', 'value_label', 'outcome', 'endpoint',
    ), containers)
    measure = str(y_label_val).strip() if isinstance(y_label_val, str) and y_label_val.strip() else val_col

    # Never read columns.unit as a measurement unit! Only search non-column dicts.
    unit_val, _ = _find_key(original, ('y_unit', 'value_unit', 'measurement_unit', 'unit', 'units'), containers)
    meas_unit = str(unit_val).strip() if isinstance(unit_val, str) else ''

    # If y_label was explicitly provided, keep it exact; only append meas_unit if measure lacked it.
    explicit_y_label = 'y_label' in original or 'ylabel' in original
    if explicit_y_label:
        y_label_exact = measure
    elif meas_unit and f'({meas_unit})' not in measure:
        y_label_exact = f'{measure} ({meas_unit})'
    else:
        y_label_exact = measure

    unit_name_val, _ = _find_key(original, ('unit_name', 'biological_unit', 'bio_unit_name'), containers)
    unit_name = (
        str(unit_name_val).strip()
        if isinstance(unit_name_val, str) and unit_name_val.strip()
        else 'biological units'
    )

    width_val, _ = _find_key(original, ('width_cm',), containers)
    if width_val is not None:
        require(isinstance(width_val, (int, float)) and not isinstance(width_val, bool), 'width_cm must be numeric')
        width_cm = float(width_val)
        require(math.isfinite(width_cm) and 2.0 <= width_cm <= 40.0, f'Invalid width_cm: {width_cm}')
    else:
        width_cm = 8.3
        diagnostics['inferred_defaults'].append('width_cm: 8.3')

    height_val, _ = _find_key(original, ('height_cm',), containers)
    height_cm = None
    if height_val is not None:
        require(isinstance(height_val, (int, float)) and not isinstance(height_val, bool), 'height_cm must be numeric')
        height_cm = float(height_val)
        require(math.isfinite(height_cm) and 2.0 <= height_cm <= 8.0, f'Invalid height_cm (must be <= 8.0): {height_cm}')

    title_val, _ = _find_key(original, ('title', 'figure_title', 'plot_title', 'chart_title'), containers)
    title = str(title_val).strip() if isinstance(title_val, str) else ''

    xlabel_val, _ = _find_key(original, ('x_label', 'xlabel', 'group_label'), containers)
    x_label = str(xlabel_val).strip() if isinstance(xlabel_val, str) else ''

    normalized = {
        'interface': 's04/v1',
        'columns': {
            'group': grp_cols,
            'sample': samp_cols,
            'technical': tech_cols,
            'pair': pair_cols,
            'value': val_col,
        },
        'groups': groups_norm,
        'pairing': {'enabled': bool(paired_enabled), 'blocks': blocks},
        'scale': scale,
        'technical_aggregate': tech_agg,
        'error': error_spec,
        'invalid': {'measurement': inv_m, 'identity': inv_i},
        'measure': y_label_exact,
        'unit': meas_unit,
        'title': title,
        'unit_name': unit_name,
        'width_cm': width_cm,
        'has_technical': has_technical,
        'drop_undeclared_groups': True,
        'allow_repeated_tech_id': True,
    }
    if height_cm is not None:
        normalized['height_cm'] = height_cm
    if x_label:
        normalized['x_label'] = x_label
    return normalized, diagnostics


def read_design(path, raw_path=None):
    original = load_json(path)
    evidence = {
        'source_sha256': sha(path),
        'original_design': original,
        'adapter': None,
        'schema_mode': 's04/v1',
        'diagnostics': {'ignored_keys': [], 'inferred_defaults': []},
    }
    ap = Path(str(path) + '.adapter.json')
    if isinstance(original, dict) and original.get('interface') == 's04/v1':
        d = dict(original)
        d.setdefault('unit_name', 'biological units')
        d.setdefault('width_cm', 8.3)
        d.setdefault('has_technical', d.get('columns', {}).get('technical') != ['__row_index__'])
        d.setdefault('drop_undeclared_groups', False)
        d.setdefault('allow_repeated_tech_id', False)
    elif ap.is_file():
        a = load_json(ap)
        fields(a, ['interface', 'source_sha256', 'normalized', 'mappings', 'rationale'])
        require(
            a['interface'] == 's04-adapter/v1' and a['source_sha256'] == sha(path),
            'Adapter interface/hash mismatch',
        )
        require(isinstance(a['rationale'], str) and a['rationale'].strip(), 'Adapter needs rationale')
        d = dict(a['normalized'])
        require(isinstance(d, dict) and isinstance(a['mappings'], list), 'Invalid normalized design/mappings')
        targets = set()
        for m in a['mappings']:
            fields(m, ['target', 'sources', 'interpretation'])
            require(m['target'] in d and m['target'] not in targets, 'Invalid/duplicate mapping target')
            require(
                m['sources'] and isinstance(m['interpretation'], str) and m['interpretation'].strip(),
                'Mapping needs design sources and interpretation',
            )
            for src in m['sources']:
                pointer(original, src)
            targets.add(m['target'])
        require(set(d) - {'interface'} <= targets, 'Map every normalized top-level decision explicitly')
        d.setdefault('unit_name', 'biological units')
        d.setdefault('width_cm', 8.3)
        d.setdefault('has_technical', d.get('columns', {}).get('technical') != ['__row_index__'])
        d.setdefault('drop_undeclared_groups', False)
        d.setdefault('allow_repeated_tech_id', False)
        evidence['adapter'] = a
        evidence['adapter_sha256'] = sha(ap)
        evidence['schema_mode'] = 's04-adapter/v1'
    else:
        d, diag = normalize_organizer_design(original, raw_path=raw_path)
        evidence['schema_mode'] = diag['schema_mode']
        evidence['diagnostics'] = diag
    validate_design(d)
    evidence['normalized_design'] = d
    return d, evidence


def validate_design(d):
    fields(
        d,
        ['interface', 'columns', 'groups', 'pairing', 'scale', 'technical_aggregate',
         'error', 'invalid', 'measure', 'unit', 'title'],
        optional=(
            'x_label', 'unit_name', 'width_cm', 'height_cm',
            'has_technical', 'drop_undeclared_groups', 'allow_repeated_tech_id',
        ),
    )
    require(d['interface'] == 's04/v1', 'Unsupported normalized interface')
    c = d['columns']
    fields(c, ['group', 'sample', 'technical', 'pair', 'value'])
    for name in ['group', 'sample', 'technical', 'pair']:
        require(
            isinstance(c[name], list) and all(isinstance(x, str) and x for x in c[name]),
            name + ' columns must be a list of nonempty strings',
        )
        require(len(c[name]) == len(set(c[name])), 'Repeated column role: ' + name)
    require(c['group'] and c['sample'] and c['technical'], 'Group/sample/technical columns required')
    require(isinstance(c['value'], str) and c['value'], 'Value column required')
    require(isinstance(d['groups'], list) and d['groups'], 'Explicit ordered groups required')
    ids, values = [], []
    for g in d['groups']:
        fields(g, ['id', 'values', 'label'])
        require(all(isinstance(g[x], str) and g[x].strip() for x in ['id', 'label']), 'Empty group id/label')
        require(
            isinstance(g['values'], list) and len(g['values']) == len(c['group'])
            and all(isinstance(x, str) for x in g['values']),
            'Group values must match CSV group columns',
        )
        ids.append(g['id'])
        values.append(tuple(g['values']))
    require(len(ids) == len(set(ids)) and len(values) == len(set(values)), 'Duplicate groups')
    p = d['pairing']
    fields(p, ['enabled', 'blocks'])
    require(type(p['enabled']) is bool and isinstance(p['blocks'], list), 'Invalid pairing')
    if p['enabled']:
        require(c['pair'] and p['blocks'], 'Pair columns and blocks required')
        flat = []
        for block in p['blocks']:
            require(
                isinstance(block, list) and len(block) >= 2 and all(x in ids for x in block),
                'Each pairing block needs >=2 declared groups',
            )
            flat += block
        require(len(flat) == len(set(flat)) and set(flat) == set(ids), 'Pair blocks must partition all groups')
    else:
        require(not p['blocks'] and not c['pair'], 'Unpaired design must have empty blocks/pair columns')
    require(d['scale'] in ['linear', 'log10'], 'Unsupported scale')
    require(d['technical_aggregate'] in ['mean', 'median'], 'Unsupported technical aggregation')
    e = d['error']
    require(isinstance(e, dict) and e.get('type') in ['SD', 'SEM', 'CI', 'IQR', 'none'], 'Unsupported error')
    if e['type'] == 'CI':
        fields(e, ['type', 'method', 'level'])
        require(
            e['method'] in ['t', 'normal'] and type(e['level']) in [int, float] and 0 < e['level'] < 1,
            'CI needs explicit t/normal method and level in (0,1)',
        )
    else:
        fields(e, ['type'])
    fields(d['invalid'], ['measurement', 'identity'])
    require(d['invalid']['measurement'] in ['exclude_row', 'reject'], 'Unsupported invalid measurement policy')
    require(d['invalid']['identity'] in ['exclude_row', 'reject'], 'Unsupported missing identity policy')
    for x in ['measure', 'unit', 'title']:
        require(isinstance(d[x], str), x + ' must be a string')
    if 'x_label' in d:
        require(isinstance(d['x_label'], str), 'x_label must be a string')
    if 'unit_name' in d:
        require(isinstance(d['unit_name'], str) and d['unit_name'].strip(), 'unit_name must be nonempty string')
    if 'width_cm' in d:
        require(isinstance(d['width_cm'], (int, float)) and not isinstance(d['width_cm'], bool) and d['width_cm'] > 0, 'width_cm must be positive number')
    require(d['measure'].strip(), 'Y-axis label / measure required')


def _mean_exact(vals):
    return math.fsum(vals) / len(vals)


def _sample_sd_exact(vals, mu):
    return math.sqrt(math.fsum((v - mu) ** 2 for v in vals) / (len(vals) - 1))


def analyze(raw, d):
    """Aggregate raw CSV rows -> biological units -> group summaries (single numerical pool)."""
    c = d['columns']
    implicit_tech = (c['technical'] == ['__row_index__'])
    drop_undeclared = d.get('drop_undeclared_groups', True)
    allow_repeated_tech = d.get('allow_repeated_tech_id', True)

    by_group = {tuple(g['values']): g['id'] for g in d['groups']}
    by_group_stripped = {tuple(x.strip() for x in g['values']): g['id'] for g in d['groups']}

    headers, csv_rows = _read_csv_header_and_rows(raw)
    require(bool(headers), 'CSV header is missing or empty')

    # Map required columns by first matching header index (duplicate-header & extra-column safe!)
    grp_idxs = [_resolve_col_index(col, headers) for col in c['group']]
    samp_idxs = [_resolve_col_index(col, headers) for col in c['sample']]
    tech_idxs = [] if implicit_tech else [_resolve_col_index(col, headers) for col in c['technical']]
    pair_idxs = [_resolve_col_index(col, headers) for col in c['pair']]
    val_idx = _resolve_col_index(c['value'], headers)

    missing_cols = []
    for col, idx in zip(c['group'], grp_idxs):
        if idx is None:
            missing_cols.append(col)
    for col, idx in zip(c['sample'], samp_idxs):
        if idx is None:
            missing_cols.append(col)
    if not implicit_tech:
        for col, idx in zip(c['technical'], tech_idxs):
            if idx is None:
                missing_cols.append(col)
    for col, idx in zip(c['pair'], pair_idxs):
        if idx is None:
            missing_cols.append(col)
    if val_idx is None:
        missing_cols.append(c['value'])
    require(not missing_cols, 'Missing CSV columns: ' + str(missing_cols))

    def get_cell(row, idx):
        return row[idx].strip() if idx < len(row) else ''

    units = {}
    excluded = []
    seen_tech = set()
    count = 0

    for rownum, row in csv_rows:
        count += 1
        gv_raw = tuple(row[i] if i < len(row) else '' for i in grp_idxs)
        gv_stripped = tuple(x.strip() for x in gv_raw)
        if gv_raw in by_group:
            gid = by_group[gv_raw]
        elif gv_stripped in by_group_stripped:
            gid = by_group_stripped[gv_stripped]
        else:
            if drop_undeclared:
                excluded.append({
                    'row': rownum,
                    'reason': 'group_not_in_design',
                    'group_raw': list(gv_stripped),
                })
                continue
            raise Unsupported('Undeclared group at row ' + str(rownum))

        samp_key = tuple(get_cell(row, i) for i in samp_idxs)
        pair_key = tuple(get_cell(row, i) for i in pair_idxs)
        if implicit_tech:
            tech_key = (str(rownum),)
        else:
            tech_key = tuple(get_cell(row, i) for i in tech_idxs)

        bad_samp = any(x.lower() in _MISSING_ID_TOKENS for x in samp_key)
        bad_pair = any(x.lower() in _MISSING_ID_TOKENS for x in pair_key)
        bad_tech = (not implicit_tech) and (not allow_repeated_tech) and any(not x for x in tech_key)
        if bad_samp or bad_pair or bad_tech:
            require(d['invalid']['identity'] == 'exclude_row', 'Missing identity at row ' + str(rownum))
            excluded.append({'row': rownum, 'reason': 'missing_identity', 'group': gid})
            continue

        if not allow_repeated_tech:
            identity = (gid, samp_key, tech_key)
            require(identity not in seen_tech, 'Duplicate technical identity at row ' + str(rownum))
            seen_tech.add(identity)

        unit_key = (gid, samp_key)
        unit = units.setdefault(unit_key, {
            'group': gid,
            'sample': list(samp_key),
            'pair': list(pair_key),
            'rows': [],
            'raw_values': [],
            'analysis_values': [],
        })
        require(unit['pair'] == list(pair_key), 'Sample maps to multiple pairs')

        val_str = get_cell(row, val_idx)
        try:
            if val_str.lower() in _MISSING_VALUE_TOKENS:
                raise ValueError('missing_value')
            value = float(val_str)
            if not math.isfinite(value):
                raise ValueError('nonfinite')
            if d['scale'] == 'log10' and value <= 0.0:
                raise ValueError('nonpositive_log')
        except (ValueError, OverflowError) as exc:
            require(
                d['invalid']['measurement'] == 'exclude_row',
                'Invalid measurement at row ' + str(rownum) + ': ' + str(exc),
            )
            excluded.append({
                'row': rownum,
                'reason': 'invalid_measurement',
                'detail': str(exc),
                'group': gid,
                'sample': list(samp_key),
                'pair': list(pair_key),
                'value': val_str,
            })
            continue

        transformed = math.log10(value) if d['scale'] == 'log10' else value
        unit['rows'].append(rownum)
        unit['raw_values'].append(value)
        unit['analysis_values'].append(transformed)

    reducer = _mean_exact if d['technical_aggregate'] == 'mean' else st.median
    empty_units, candidates = [], []
    for u in units.values():
        if not u['analysis_values']:
            empty_units.append({
                'group': u['group'],
                'sample': u['sample'],
                'pair': u['pair'],
                'reason': 'no_valid_measurement',
            })
            continue
        u['value_analysis'] = reducer(u['analysis_values'])
        candidates.append(u)

    dropped, kept = [], []
    if d['pairing']['enabled']:
        for bi, block in enumerate(d['pairing']['blocks']):
            pairs = defaultdict(dict)
            for u in units.values():
                if u['group'] in block:
                    pk = tuple(u['pair'])
                    require(u['group'] not in pairs[pk], 'Multiple biological samples per pair/condition')
                    pairs[pk][u['group']] = u
            for pk, members in sorted(pairs.items()):
                missing = [g for g in block if g not in members or not members[g]['analysis_values']]
                if missing:
                    dropped.append({
                        'block': bi,
                        'pair': list(pk),
                        'missing_groups': missing,
                        'excluded_units': [
                            {'group': g, 'sample': u['sample'], 'valid_rows': u['rows']}
                            for g, u in members.items()
                        ],
                    })
                else:
                    for g in block:
                        members[g]['block'] = bi
                        kept.append(members[g])
    else:
        kept = candidates

    def back(x):
        y = 10.0 ** x if d['scale'] == 'log10' else x
        require(math.isfinite(y) and (d['scale'] != 'log10' or y > 0.0), 'Unrepresentable back-transform')
        return y

    summaries = []
    for g in d['groups']:
        us = sorted([u for u in kept if u['group'] == g['id']], key=lambda u: tuple(u['sample']))
        for u in us:
            u['value_display'] = back(u['value_analysis'])
        vals = [u['value_analysis'] for u in us]
        n = len(vals)
        center = _mean_exact(vals) if n else None
        sd = _sample_sd_exact(vals, center) if n >= 2 else None
        sem = sd / math.sqrt(n) if sd is not None else None
        error, mult, low, high = None, None, None, None
        kind = d['error']['type']
        if n >= 2:
            if kind == 'SD':
                error, mult = sd, 1.0
                low, high = center - error, center + error
            elif kind == 'SEM':
                error, mult = sem, 1.0
                low, high = center - error, center + error
            elif kind == 'CI':
                level = d['error']['level']
                if d['error']['method'] == 't':
                    mult = _student_t_ppf((1.0 + level) / 2.0, n - 1)
                else:
                    mult = st.NormalDist().inv_cdf((1.0 + level) / 2.0)
                error = mult * sem
                low, high = center - error, center + error
            elif kind == 'IQR':
                low = _linear_quantile(vals, 0.25)
                high = _linear_quantile(vals, 0.75)
                error = high - low
        summaries.append({
            'id': g['id'],
            'label': g['label'],
            'n': n,
            'center_analysis': center,
            'sd_analysis': sd,
            'sem_analysis': sem,
            'error_analysis': error,
            'multiplier': mult,
            'lower_analysis': low,
            'upper_analysis': high,
            'center': back(center) if center is not None else None,
            'lower': back(low) if low is not None else None,
            'upper': back(high) if high is not None else None,
            'samples': us,
        })

    require(any(g['n'] for g in summaries), 'No valid independent biological samples remain')
    for g in summaries:
        for key in ['center_analysis', 'sd_analysis', 'sem_analysis', 'error_analysis', 'lower_analysis', 'upper_analysis']:
            require(g[key] is None or math.isfinite(g[key]), 'Nonfinite statistic: ' + key)

    return {
        'design': d,
        'groups': summaries,
        'excluded_rows': excluded,
        'empty_units': empty_units,
        'dropped_pairs': dropped,
        'raw_rows': count,
        'valid_measurement_rows': sum(len(u['rows']) for u in units.values()),
        'included_measurement_rows': sum(len(u['rows']) for u in kept),
        'independent_units': sum(g['n'] for g in summaries),
        'error_definition': error_definition(d),
    }


def error_definition(d):
    """Describe ONLY the single selected error-bar type (never naming other error types)."""
    k = d['error']['type']
    if k == 'SD':
        return 'SD (sample dispersion with ddof = 1)'
    if k == 'SEM':
        return 'SEM (sample dispersion divided by sqrt(n))'
    if k == 'CI':
        e = d['error']
        pct = f"{100 * e['level']:g}%"
        dist = 'Student t distribution (df = n - 1)' if e['method'] == 't' else 'normal distribution'
        return f'{pct} CI (two-sided {pct} confidence interval using {dist})'
    if k == 'IQR':
        return 'IQR ([Q25, Q75] quartiles)'
    return 'no error bars requested'


def caption(pool):
    """Build exact English caption.txt obeying Topic #229 unique error-bar, unit_name, technical, and geometric rules."""
    d = pool['design']
    err_type = d['error']['type']
    unit_name = d.get('unit_name') or 'biological units'
    has_technical = bool(d.get('has_technical', d['columns']['technical'] != ['__row_index__']))
    is_log = (d['scale'] == 'log10')

    # Single unambiguous error-bar label (NEVER mention any unselected error type!)
    if err_type == 'SD':
        err_phrase = 'SD (standard deviation)'
    elif err_type == 'SEM':
        err_phrase = 'SEM (standard error of the mean)'
    elif err_type == 'CI':
        pct = f"{100 * d['error']['level']:g}%"
        dist = 'Student t distribution, df = n - 1' if d['error']['method'] == 't' else 'normal distribution'
        err_phrase = f'two-sided {pct} CI ({pct} confidence interval, {dist})'
    elif err_type == 'IQR':
        err_phrase = 'IQR ([Q25, Q75])'
    else:
        err_phrase = None

    measure = d['measure']
    meas_unit = d.get('unit') or ''
    if meas_unit and f'({meas_unit})' not in measure:
        y_desc = f'{measure} ({meas_unit})'
    else:
        y_desc = measure

    group_parts = []
    for g in pool['groups']:
        if g['n'] > 0:
            part = f"{g['label']}: n = {g['n']} {unit_name}"
        else:
            part = f"{g['label']}: n = 0 {unit_name}"
        group_parts.append(part)

    sentences = []
    header_prefix = f"{d['title']}: " if d.get('title') else ''
    sentences.append(
        f"{header_prefix}{y_desc} across experimental groups ({'; '.join(group_parts)})."
    )

    if has_technical:
        if is_log:
            sentences.append(
                f"Each point represents one independent biological unit ({unit_name}); "
                f"raw measurements were log10-transformed and technical replicates were aggregated "
                f"by {d['technical_aggregate']} in log10 space per biological unit (geometric mean per unit) "
                f"before computing group summaries (n counts independent {unit_name}, not technical replicates)."
            )
        else:
            sentences.append(
                f"Each point represents one independent biological unit ({unit_name}); "
                f"technical replicates were aggregated by {d['technical_aggregate']} per biological unit "
                f"before computing group summaries (n counts independent {unit_name}, not technical replicates)."
            )
    else:
        if is_log:
            sentences.append(
                f"Each point represents one independent biological unit ({unit_name}); "
                f"measurements were log10-transformed prior to summarization "
                f"(n counts independent {unit_name})."
            )
        else:
            sentences.append(
                f"Each point represents one independent biological unit ({unit_name}) "
                f"(n counts independent {unit_name})."
            )

    if is_log:
        if err_phrase is not None:
            sentences.append(
                f"Horizontal bars indicate the geometric mean and error bars indicate back-transformed "
                f"{err_phrase} computed in log10 space and displayed on a logarithmic y-axis."
            )
        else:
            sentences.append(
                "Horizontal bars indicate the geometric mean displayed on a logarithmic y-axis; no error bars were requested."
            )
    else:
        if err_phrase is not None:
            sentences.append(
                f"Horizontal bars indicate the arithmetic mean and error bars indicate {err_phrase} on the linear scale."
            )
        else:
            sentences.append(
                "Horizontal bars indicate the arithmetic mean on the linear scale; no error bars were requested."
            )

    if any(g['n'] < 2 for g in pool['groups']) and err_phrase is not None:
        sentences.append("Groups with n < 2 omit error bars because dispersion cannot be estimated.")

    if d['pairing']['enabled']:
        n_dropped = len(pool['dropped_pairs'])
        if n_dropped > 0:
            sentences.append(
                f"Paired measurements from the same biological unit ({unit_name}) are connected by lines across groups; "
                f"{n_dropped} incomplete paired {unit_name} missing one or more target groups were excluded from all groups."
            )
        else:
            sentences.append(
                f"Paired measurements from the same biological unit ({unit_name}) are connected by lines across groups; "
                f"all included {unit_name} had complete observations across all target groups."
            )
    else:
        sentences.append(f"Groups represent independent unpaired {unit_name}.")

    invalid_meas = sum(1 for r in pool['excluded_rows'] if r.get('reason') == 'invalid_measurement')
    dropped_groups = sum(1 for r in pool['excluded_rows'] if r.get('reason') == 'group_not_in_design')
    notes = []
    if invalid_meas > 0:
        if is_log:
            notes.append(f"{invalid_meas} missing, nonfinite, or nonpositive observation(s) were excluded without pseudocounts or imputation")
        else:
            notes.append(f"{invalid_meas} missing or nonfinite observation(s) were excluded without imputation")
    if dropped_groups > 0:
        notes.append(f"{dropped_groups} row(s) from groups outside the target design were omitted")
    if notes:
        sentences.append('; '.join(notes).capitalize() + '.')

    return ' '.join(sentences) + '\n'
