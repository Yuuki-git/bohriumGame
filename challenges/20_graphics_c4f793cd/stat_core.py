"""Deterministic biological-unit statistics; supports s04/v1, hash-bound adapters, and plain organizer design.json."""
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
    return json.loads(Path(path).read_text(encoding='utf-8-sig'),
                      parse_constant=constant, object_pairs_hook=pairs)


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
    require(set(obj) <= set(required) | set(optional),
            'Unsupported fields (do not silently ignore): ' + str(set(obj) - set(required) - set(optional)))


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
    bt = math.exp(math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b) + a * math.log(x) + b * math.log(1.0 - x))
    if x < (a + 1.0) / (a + b + 2.0):
        return bt * _betacf(a, b, x) / a
    return 1.0 - bt * _betacf(b, a, 1.0 - x) / b


def _student_t_ppf(p, df):
    """Exact Student-t quantile using scipy if available, else pure-stdlib incomplete beta bisection."""
    try:
        from scipy.stats import t
        return float(t.ppf(p, df))
    except ImportError:
        pass
    require(0.0 < p < 1.0 and df >= 1, 'Invalid Student-t quantile parameters')
    if p == 0.5:
        return 0.0
    if p < 0.5:
        return -_student_t_ppf(1.0 - p, df)
    # For t > 0: CDF(t) = 1 - 0.5 * I_{df/(df+t^2)}(df/2, 1/2)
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


def _iter_design_dicts(obj):
    if not isinstance(obj, dict):
        return
    yield obj
    for k in ('design', 'columns', 'column_map', 'fields', 'mapping', 'schema', 'variables', 'data',
              'stats', 'statistics', 'analysis', 'summary', 'plot', 'figure', 'labels', 'axes'):
        sub = obj.get(k)
        if isinstance(sub, dict):
            yield sub


def _find_key(obj, aliases, containers=None):
    dicts = containers if containers is not None else list(_iter_design_dicts(obj))
    for d in dicts:
        for k in aliases:
            if k in d and d[k] is not None:
                return d[k], k
    return None, None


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


def _match_csv_col(col_name, headers):
    if not headers:
        return col_name
    if col_name in headers:
        return col_name
    low = col_name.strip().lower()
    for h in headers:
        if h.strip().lower() == low:
            return h
    return col_name


def _match_csv_cols(cols, headers):
    return [_match_csv_col(c, headers) for c in cols]


def _pick_header_fallback(headers, candidates, used):
    if not headers:
        return None
    low_map = {h.strip().lower(): h for h in headers if h not in used}
    for cand in candidates:
        if cand in low_map:
            return low_map[cand]
    return None


def _parse_organizer_scale(original, containers):
    val, key = _find_key(original, (
        'scale', 'transform', 'transformation', 'analysis_scale', 'y_scale', 'value_scale',
        'scale_type', 'log_transform', 'use_log', 'is_log', 'log',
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
        if low in ('log10', 'log', 'log_10', 'logarithmic', 'geometric', 'base10', 'log10_scale', 'true'):
            return 'log10', False
    raise Unsupported(f'Unsupported scale/transform specification: {val!r}')


def _parse_organizer_tech_agg(original, containers):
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


def _parse_organizer_error(original, containers):
    val, _ = _find_key(original, (
        'error', 'error_bar', 'error_bars', 'error_type', 'errorbar',
        'uncertainty', 'spread', 'dispersion', 'interval',
    ), containers)
    if val is None:
        return {'type': 'SD'}, True
    if val is False:
        return {'type': 'none'}, False
    if isinstance(val, str):
        low = val.strip().lower().replace('-', '_').replace(' ', '_')
        if low in ('sd', 'std', 'stdev', 'standard_deviation', '1sd', 'mean_sd', 'gsd'):
            return {'type': 'SD'}, False
        if low in ('sem', 'se', 'stderr', 'standard_error', 'mean_sem', 'gsem'):
            return {'type': 'SEM'}, False
        if low in ('iqr', 'interquartile_range', 'q25_q75', 'median_iqr', 'quartiles'):
            return {'type': 'IQR'}, False
        if low in ('none', 'off', 'null', ''):
            return {'type': 'none'}, False
        if low in ('ci', 'ci95', '95ci', '95%_ci', '95_ci', 'ci_95', 't_ci95', 't_ci', '95pct_ci'):
            return {'type': 'CI', 'method': 't', 'level': 0.95}, False
        if low in ('ci90', '90ci', '90%_ci', 'ci_90'):
            return {'type': 'CI', 'method': 't', 'level': 0.90}, False
        if low in ('ci99', '99ci', '99%_ci', 'ci_99'):
            return {'type': 'CI', 'method': 't', 'level': 0.99}, False
        if low in ('z_ci95', 'normal_ci95', 'normal_ci'):
            return {'type': 'CI', 'method': 'normal', 'level': 0.95}, False
        raise Unsupported(f'Unsupported error bar type: {val!r}')
    if isinstance(val, dict):
        raw_t = val.get('type') or val.get('kind') or val.get('metric') or val.get('error_type') or val.get('name')
        if raw_t is None and 'level' in val:
            raw_t = 'CI'
        require(isinstance(raw_t, str) and raw_t.strip(), f'Invalid error object: {val!r}')
        base, _ = _parse_organizer_error({'error': raw_t}, [{'error': raw_t}])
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


def _parse_organizer_pairing(original, containers):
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
        pair_col_in_pairing = (raw_pairing.get('column') or raw_pairing.get('columns')
                               or raw_pairing.get('pair_col') or raw_pairing.get('key'))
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
    """Normalize plain real organizer design.json directly into canonical s04/v1 without needing an adapter sidecar."""
    require(isinstance(original, dict), 'design.json must be a JSON object')
    diagnostics = {'schema_mode': 'organizer_auto', 'ignored_keys': [], 'inferred_defaults': []}
    containers = list(_iter_design_dicts(original))

    known_root = {
        'interface', 'schema', 'version', 'case_id', 'id', 'name', 'title', 'figure_title', 'plot_title', 'chart_title',
        'columns', 'column_map', 'fields', 'mapping', 'variables', 'data', 'design',
        'stats', 'statistics', 'analysis', 'summary', 'plot', 'figure', 'labels', 'axes',
        'group_col', 'group_column', 'group_columns', 'group_cols', 'group', 'condition_col', 'condition_column',
        'condition', 'treatment_col', 'treatment', 'arm_col', 'factor_col', 'x_col', 'x_column', 'x',
        'subject_col', 'subject_column', 'subject', 'subject_id_col', 'sample_col', 'sample_column', 'sample',
        'sample_id_col', 'bio_rep_col', 'bio_replicate_col', 'biological_replicate_col', 'biological_id_col',
        'bio_id_col', 'bio_col', 'individual_col', 'individual_id_col', 'individual', 'unit_col', 'donor_col',
        'animal_col', 'mouse_col', 'patient_col', 'specimen_col', 'independent_unit_col',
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
        'x_label', 'xlabel', 'group_label', 'description',
    }
    for k in sorted(set(original) - known_root):
        diagnostics['ignored_keys'].append(f'/{k}')

    headers = []
    csv_rows = []
    if raw_path is not None and Path(raw_path).is_file():
        with Path(raw_path).open(encoding='utf-8-sig', newline='') as f:
            reader = csv.DictReader(f)
            headers = list(reader.fieldnames or [])
            for r in reader:
                csv_rows.append(r)

    # 1. Column roles
    col_dict = original.get('columns') if isinstance(original.get('columns'), dict) else {}
    col_containers = ([col_dict] if col_dict else []) + containers

    grp_val, _ = _find_key(original, (
        'group_col', 'group_column', 'group_columns', 'group_cols', 'condition_col', 'condition_column',
        'treatment_col', 'arm_col', 'factor_col', 'x_col', 'x_column', 'category_col', 'group', 'condition', 'treatment', 'x',
    ), col_containers)
    grp_cols = _match_csv_cols(_as_col_list(grp_val), headers)

    samp_val, _ = _find_key(original, (
        'subject_col', 'subject_column', 'subject_id_col', 'sample_col', 'sample_column', 'sample_id_col',
        'bio_rep_col', 'bio_replicate_col', 'biological_replicate_col', 'biological_id_col', 'bio_id_col',
        'bio_col', 'individual_col', 'individual_id_col', 'unit_col', 'donor_col', 'animal_col',
        'mouse_col', 'patient_col', 'specimen_col', 'replicate_unit_col', 'independent_unit_col',
        'subject', 'sample', 'individual', 'donor',
    ), col_containers)
    samp_cols = _match_csv_cols(_as_col_list(samp_val), headers)

    tech_val, _ = _find_key(original, (
        'tech_rep_col', 'tech_replicate_col', 'technical_replicate_col', 'technical_col', 'technical_id_col',
        'tech_id_col', 'tech_col', 'replicate_col', 'rep_col', 'well_col', 'assay_rep_col',
        'measurement_id_col', 'subreplicate_col', 'repeat_col', 'technical',
    ), col_containers)
    tech_cols = _match_csv_cols(_as_col_list(tech_val), headers)

    val_raw, _ = _find_key(original, (
        'value_col', 'value_column', 'measurement_col', 'measurement_column', 'measure_col',
        'y_col', 'y_column', 'response_col', 'outcome_col', 'signal_col', 'intensity_col',
        'expression_col', 'reading_col', 'metric_col', 'value', 'y',
    ), col_containers)
    val_list = _match_csv_cols(_as_col_list(val_raw), headers)
    val_col = val_list[0] if val_list else None

    paired_enabled, raw_blocks, pair_col_in_pairing = _parse_organizer_pairing(original, containers)
    pair_val, _ = _find_key(original, (
        'pair_col', 'pair_column', 'pair_columns', 'pair_id_col', 'pairing_col',
        'match_col', 'matched_col', 'block_col', 'subject_pair_col', 'paired_by', 'pair_key', 'pair',
    ), col_containers)
    if pair_val is None and pair_col_in_pairing is not None:
        pair_val = pair_col_in_pairing
    pair_cols = _match_csv_cols(_as_col_list(pair_val), headers)

    # Fallback header matching against raw.csv if any essential column was omitted
    used_h = set(grp_cols + samp_cols + tech_cols + pair_cols + ([val_col] if val_col else []))
    if not grp_cols:
        h = _pick_header_fallback(headers, ('group', 'condition', 'treatment', 'arm', 'factor', 'category'), used_h)
        if h:
            grp_cols = [h]; used_h.add(h)
            diagnostics['inferred_defaults'].append(f'columns.group: {h}')
    if not samp_cols:
        h = _pick_header_fallback(headers, (
            'subject_id', 'subject', 'sample_id', 'sample', 'bio_rep', 'bio_id',
            'biological_replicate', 'individual_id', 'individual', 'donor_id', 'donor', 'mouse_id', 'mouse', 'patient_id',
        ), used_h)
        if h:
            samp_cols = [h]; used_h.add(h)
            diagnostics['inferred_defaults'].append(f'columns.sample: {h}')
    if not val_col:
        h = _pick_header_fallback(headers, ('value', 'measurement', 'measure', 'response', 'signal', 'expression', 'y', 'reading'), used_h)
        if h:
            val_col = h; used_h.add(h)
            diagnostics['inferred_defaults'].append(f'columns.value: {h}')
    if not tech_cols:
        h = _pick_header_fallback(headers, (
            'tech_rep', 'technical_replicate', 'tech_id', 'technical_id', 'tech', 'replicate', 'rep', 'well', 'repeat',
        ), used_h)
        if h:
            tech_cols = [h]; used_h.add(h)
            diagnostics['inferred_defaults'].append(f'columns.technical: {h}')
        else:
            tech_cols = ['__row_index__']
            diagnostics['inferred_defaults'].append('columns.technical: row-index technical measurement ID')

    require(grp_cols and samp_cols and val_col,
            'Could not resolve required group/sample/value columns from design.json and raw.csv')

    # Resolve pairing enabled & pair columns
    if paired_enabled is None:
        paired_enabled = bool(pair_cols)
    if paired_enabled:
        if not pair_cols:
            pair_cols = list(samp_cols)
            diagnostics['inferred_defaults'].append(f'columns.pair: defaulted to subject column {pair_cols}')
    else:
        pair_cols = []

    # 2. Groups
    label_map = {}
    for lk in ('group_labels', 'condition_labels', 'labels'):
        lm = original.get(lk)
        if isinstance(lm, dict):
            for k, v in lm.items():
                if isinstance(v, str) and v.strip():
                    label_map[str(k)] = v.strip()

    raw_groups, _ = _find_key(original, (
        'groups', 'group_order', 'conditions', 'condition_order',
        'treatments', 'arms', 'categories', 'x_order', 'levels',
    ), containers)
    groups_norm = []
    if isinstance(raw_groups, list) and raw_groups:
        for item in raw_groups:
            if isinstance(item, str) and item.strip():
                gval = item
                groups_norm.append({'id': gval, 'values': [gval], 'label': label_map.get(gval, gval)})
            elif isinstance(item, dict):
                gid = str(item.get('id') or item.get('name') or item.get('key') or item.get('value') or '').strip()
                vals = item.get('values')
                if isinstance(vals, list) and len(vals) == len(grp_cols):
                    vals = [str(x) for x in vals]
                else:
                    v0 = item.get('value', item.get('name', item.get('id', gid)))
                    vals = [str(v0)] if len(grp_cols) == 1 else list(v0)
                if not gid:
                    gid = '_'.join(vals)
                lbl = str(item.get('label') or item.get('display_name') or item.get('title')
                          or label_map.get(gid) or gid).strip()
                groups_norm.append({'id': gid, 'values': vals, 'label': lbl})
            else:
                raise Unsupported(f'Unsupported group entry: {item!r}')
    elif isinstance(raw_groups, dict) and raw_groups:
        for gk, gv in raw_groups.items():
            lbl = gv if isinstance(gv, str) and gv.strip() else str(gk)
            groups_norm.append({'id': str(gk), 'values': [str(gk)], 'label': lbl})
    elif csv_rows:
        seen_g = []
        for r in csv_rows:
            if all(k in r and r[k] is not None for k in grp_cols):
                tup = tuple(r[k] for k in grp_cols)
                if any(x.strip() for x in tup) and tup not in seen_g:
                    seen_g.append(tup)
        require(seen_g, 'No groups declared in design.json and none found in raw.csv')
        diagnostics['inferred_defaults'].append(f'groups: inferred order {[list(t) for t in seen_g]} from raw.csv')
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
            diagnostics['inferred_defaults'].append(f'pairing.blocks: {blocks}')
    else:
        blocks = []

    # 3. Scale, tech aggregation, error, invalid policy
    scale, scale_inf = _parse_organizer_scale(original, containers)
    if scale_inf:
        diagnostics['inferred_defaults'].append('scale: linear')
    tech_agg, tech_inf = _parse_organizer_tech_agg(original, containers)
    if tech_inf:
        diagnostics['inferred_defaults'].append('technical_aggregate: mean')
    error_spec, err_inf = _parse_organizer_error(original, containers)
    if err_inf:
        diagnostics['inferred_defaults'].append('error: SD')

    inv_raw, _ = _find_key(original, ('invalid', 'missing_policy', 'na_policy', 'invalid_policy'), containers)
    if isinstance(inv_raw, dict):
        inv_m = inv_raw.get('measurement', 'exclude_row')
        inv_i = inv_raw.get('identity', 'exclude_row')
    elif isinstance(inv_raw, str) and inv_raw.strip().lower() in ('reject', 'error', 'strict'):
        inv_m, inv_i = 'reject', 'reject'
    else:
        inv_m, inv_i = 'exclude_row', 'exclude_row'
        diagnostics['inferred_defaults'].append('invalid: exclude_row')

    # 4. Labels
    measure_val, _ = _find_key(original, (
        'measure', 'y_label', 'ylabel', 'metric', 'measurement', 'measurement_name',
        'variable', 'value_label', 'outcome', 'endpoint',
    ), containers)
    measure = str(measure_val).strip() if isinstance(measure_val, str) and measure_val.strip() else val_col

    unit_val, _ = _find_key(original, ('unit', 'units', 'y_unit', 'value_unit', 'measurement_unit'), containers)
    unit = str(unit_val).strip() if isinstance(unit_val, str) else ''

    title_val, _ = _find_key(original, ('title', 'figure_title', 'plot_title', 'chart_title', 'name'), containers)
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
        'measure': measure,
        'unit': unit,
        'title': title,
    }
    if x_label:
        normalized['x_label'] = x_label
    return normalized, diagnostics


def read_design(path, raw_path=None):
    original = load_json(path)
    evidence = {'source_sha256': sha(path), 'original_design': original, 'adapter': None,
                'schema_mode': 's04/v1', 'diagnostics': {'ignored_keys': [], 'inferred_defaults': []}}
    ap = Path(str(path) + '.adapter.json')
    if isinstance(original, dict) and original.get('interface') == 's04/v1':
        d = original
    elif ap.is_file():
        a = load_json(ap)
        fields(a, ['interface', 'source_sha256', 'normalized', 'mappings', 'rationale'])
        require(a['interface'] == 's04-adapter/v1' and a['source_sha256'] == sha(path),
                'Adapter interface/hash mismatch')
        require(isinstance(a['rationale'], str) and a['rationale'].strip(), 'Adapter needs rationale')
        d = a['normalized']
        require(isinstance(d, dict) and isinstance(a['mappings'], list), 'Invalid normalized design/mappings')
        targets = set()
        for m in a['mappings']:
            fields(m, ['target', 'sources', 'interpretation'])
            require(m['target'] in d and m['target'] not in targets, 'Invalid/duplicate mapping target')
            require(m['sources'] and isinstance(m['interpretation'], str) and m['interpretation'].strip(),
                    'Mapping needs design sources and interpretation')
            for src in m['sources']:
                pointer(original, src)
            targets.add(m['target'])
        require(set(d) - {'interface'} <= targets, 'Map every normalized top-level decision explicitly')
        evidence['adapter'] = a
        evidence['adapter_sha256'] = sha(ap)
        evidence['schema_mode'] = 's04-adapter/v1'
    else:
        d, diag = normalize_organizer_design(original, raw_path=raw_path)
        evidence['schema_mode'] = 'organizer_auto'
        evidence['diagnostics'] = diag
    validate_design(d)
    evidence['normalized_design'] = d
    return d, evidence


def validate_design(d):
    fields(d, ['interface', 'columns', 'groups', 'pairing', 'scale', 'technical_aggregate',
               'error', 'invalid', 'measure', 'unit', 'title'], optional=('x_label',))
    require(d['interface'] == 's04/v1', 'Unsupported normalized interface')
    c = d['columns']
    fields(c, ['group', 'sample', 'technical', 'pair', 'value'])
    for name in ['group', 'sample', 'technical', 'pair']:
        require(isinstance(c[name], list) and all(isinstance(x, str) and x for x in c[name]),
                name + ' columns must be a list of nonempty strings')
        require(len(c[name]) == len(set(c[name])), 'Repeated column role: ' + name)
    require(c['group'] and c['sample'] and c['technical'], 'Group/sample/technical columns required')
    require(isinstance(c['value'], str) and c['value'], 'Value column required')
    require(isinstance(d['groups'], list) and d['groups'], 'Explicit ordered groups required')
    ids, values = [], []
    for g in d['groups']:
        fields(g, ['id', 'values', 'label'])
        require(all(isinstance(g[x], str) and g[x].strip() for x in ['id', 'label']), 'Empty group id/label')
        require(isinstance(g['values'], list) and len(g['values']) == len(c['group']) and
                all(isinstance(x, str) for x in g['values']), 'Group values must match CSV strings exactly')
        ids.append(g['id']); values.append(tuple(g['values']))
    require(len(ids) == len(set(ids)) and len(values) == len(set(values)), 'Duplicate groups')
    p = d['pairing']
    fields(p, ['enabled', 'blocks'])
    require(type(p['enabled']) is bool and isinstance(p['blocks'], list), 'Invalid pairing')
    if p['enabled']:
        require(c['pair'] and p['blocks'], 'Pair columns and blocks required')
        flat = []
        for block in p['blocks']:
            require(isinstance(block, list) and len(block) >= 2 and all(x in ids for x in block),
                    'Each pairing block needs >=2 declared groups')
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
        require(e['method'] in ['t', 'normal'] and type(e['level']) in [int, float] and
                0 < e['level'] < 1, 'CI needs explicit t/normal method and level in (0,1)')
    else:
        fields(e, ['type'])
    fields(d['invalid'], ['measurement', 'identity'])
    require(d['invalid']['measurement'] in ['exclude_row', 'reject'], 'Unsupported invalid measurement policy')
    require(d['invalid']['identity'] in ['exclude_row', 'reject'], 'Unsupported missing identity policy')
    for x in ['measure', 'unit', 'title']:
        require(isinstance(d[x], str), x + ' must be a string')
    if 'x_label' in d:
        require(isinstance(d['x_label'], str), 'x_label must be a string')
    require(d['measure'].strip(), 'Measure label required (unit may be empty for dimensionless data)')


def analyze(raw, d):
    """All exported values/caption/geometry are derived from this one pool."""
    c = d['columns']
    implicit_tech = (c['technical'] == ['__row_index__'])
    by_group = {tuple(g['values']): g['id'] for g in d['groups']}
    by_group_stripped = {tuple(x.strip() for x in g['values']): g['id'] for g in d['groups']}
    units, excluded, seen = {}, [], set()
    count = 0
    with Path(raw).open(encoding='utf-8-sig', newline='') as f:
        reader = csv.DictReader(f)
        require(reader.fieldnames and len(reader.fieldnames) == len(set(reader.fieldnames)),
                'CSV header missing or duplicated')
        tech_needed = [] if implicit_tech else c['technical']
        needed = set(c['group'] + c['sample'] + tech_needed + c['pair'] + [c['value']])
        require(needed <= set(reader.fieldnames), 'Missing CSV columns: ' + str(needed - set(reader.fieldnames)))
        for rownum, row in enumerate(reader, 2):
            count += 1
            require(None not in row and all(v is not None for v in row.values()), 'Ragged CSV row ' + str(rownum))
            gv = tuple(row[k] for k in c['group'])
            if gv in by_group:
                gid = by_group[gv]
            elif tuple(x.strip() for x in gv) in by_group_stripped:
                gid = by_group_stripped[tuple(x.strip() for x in gv)]
            else:
                raise Unsupported('Undeclared group at row ' + str(rownum))
            keys = {
                'sample': tuple(row[x] for x in c['sample']),
                'technical': (str(rownum),) if implicit_tech else tuple(row[x] for x in c['technical']),
                'pair': tuple(row[x] for x in c['pair']),
            }
            bad_id = any(not x.strip() for key in keys.values() for x in key)
            if bad_id:
                require(d['invalid']['identity'] == 'exclude_row', 'Missing identity at row ' + str(rownum))
                excluded.append({'row': rownum, 'reason': 'missing_identity'}); continue
            identity = (gid, keys['sample'], keys['technical'])
            require(identity not in seen, 'Duplicate technical identity at row ' + str(rownum))
            seen.add(identity)
            key = (gid, keys['sample'])
            unit = units.setdefault(key, {'group': gid, 'sample': list(keys['sample']),
                                         'pair': list(keys['pair']), 'rows': [], 'raw_values': [], 'analysis_values': []})
            require(unit['pair'] == list(keys['pair']), 'Sample maps to multiple pairs')
            try:
                value = float(row[c['value']])
                require(math.isfinite(value), 'nonfinite')
                require(d['scale'] != 'log10' or value > 0, 'nonpositive_log')
            except (ValueError, OverflowError) as exc:
                require(d['invalid']['measurement'] == 'exclude_row',
                        'Invalid measurement at row ' + str(rownum) + ': ' + str(exc))
                excluded.append({'row': rownum, 'reason': 'invalid_measurement', 'detail': str(exc),
                                 'group': gid, 'sample': list(keys['sample']), 'pair': list(keys['pair']),
                                 'value': row[c['value']]})
                continue
            transformed = math.log10(value) if d['scale'] == 'log10' else value
            unit['rows'].append(rownum); unit['raw_values'].append(value); unit['analysis_values'].append(transformed)
    reducer = st.mean if d['technical_aggregate'] == 'mean' else st.median
    empty_units, candidates = [], []
    for u in units.values():
        if not u['analysis_values']:
            empty_units.append({'group': u['group'], 'sample': u['sample'], 'pair': u['pair'], 'reason': 'no_valid_measurement'})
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
                    dropped.append({'block': bi, 'pair': list(pk), 'missing_groups': missing,
                                    'excluded_units': [{'group': g, 'sample': u['sample'], 'valid_rows': u['rows']}
                                                       for g, u in members.items()]})
                else:
                    for g in block:
                        members[g]['block'] = bi
                        kept.append(members[g])
    else:
        kept = candidates
    def back(x):
        y = 10.0 ** x if d['scale'] == 'log10' else x
        require(math.isfinite(y) and (d['scale'] != 'log10' or y > 0), 'Unrepresentable back-transform')
        return y
    summaries = []
    for g in d['groups']:
        us = sorted([u for u in kept if u['group'] == g['id']], key=lambda u: tuple(u['sample']))
        for u in us:
            u['value_display'] = back(u['value_analysis'])
        vals = [u['value_analysis'] for u in us]
        n = len(vals)
        center = st.mean(vals) if n else None
        sd = st.stdev(vals) if n >= 2 else None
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
                    mult = _student_t_ppf((1 + level) / 2, n - 1)
                else:
                    mult = st.NormalDist().inv_cdf((1 + level) / 2)
                error = mult * sem
                low, high = center - error, center + error
            elif kind == 'IQR':
                low = _linear_quantile(vals, 0.25)
                high = _linear_quantile(vals, 0.75)
                error = high - low
        summaries.append({'id': g['id'], 'label': g['label'], 'n': n, 'center_analysis': center,
                          'sd_analysis': sd, 'sem_analysis': sem, 'error_analysis': error,
                          'multiplier': mult, 'lower_analysis': low, 'upper_analysis': high,
                          'center': back(center) if center is not None else None,
                          'lower': back(low) if low is not None else None,
                          'upper': back(high) if high is not None else None,
                          'samples': us})
    require(any(g['n'] for g in summaries), 'No valid independent biological samples remain')
    for g in summaries:
        for key in ['center_analysis', 'sd_analysis', 'sem_analysis', 'error_analysis', 'lower_analysis', 'upper_analysis']:
            require(g[key] is None or math.isfinite(g[key]), 'Nonfinite statistic: ' + key)
    return {'design': d, 'groups': summaries, 'excluded_rows': excluded,
            'empty_units': empty_units, 'dropped_pairs': dropped, 'raw_rows': count,
            'valid_measurement_rows': sum(len(u['rows']) for u in units.values()),
            'included_measurement_rows': sum(len(u['rows']) for u in kept),
            'independent_units': sum(g['n'] for g in summaries),
            'error_definition': error_definition(d)}


def error_definition(d):
    k = d['error']['type']
    formula = {'SD': 'sample SD s = sqrt(sum((z_i - mean(z))^2)/(n - 1))',
               'SEM': 'SEM = s/sqrt(n), with sample SD s = sqrt(sum((z_i - mean(z))^2)/(n - 1))',
               'IQR': 'interquartile range [Q25, Q75] (linear-interpolated 25th and 75th percentiles of z_i)',
               'none': 'no error bars requested'}
    if k == 'CI':
        e = d['error']
        method = 'Student t quantile with df = n - 1' if e['method'] == 't' else 'standard normal quantile'
        return (f"{100*e['level']:g}% two-sided CI: mean(z) +/- q*s/sqrt(n); "
                f"q is the {method} at (1 + {e['level']:g})/2; "
                's = sqrt(sum((z_i - mean(z))^2)/(n - 1))')
    return formula[k]


def caption(pool):
    d = pool['design']
    err_type = d['error']['type']
    chunks = [d['title'] + '.' if d['title'] else 'Biological sample measurements.',
              'Each circle represents one independent biological sample after technical-replicate aggregation; n counts biological samples, not measurement rows.']
    chunks.append('Sample sizes and displayed summaries (original units): ' + '; '.join(
        f"{g['label']}: n = {g['n']}, center = {g['center']:.12g}" +
        (f", endpoints = [{g['lower']:.12g}, {g['upper']:.12g}]" if g['lower'] is not None else ', error interval unavailable or not requested')
        if g['n'] else f"{g['label']}: n = 0, center and error interval unavailable"
        for g in pool['groups']) + '.')
    counts = [len(u['rows']) for g in pool['groups'] for u in g['samples']]
    chunks.append(f"Included samples have {min(counts)}-{max(counts)} valid technical measurements per sample; counts are retained individually in numerical_pool.json.")
    if d['scale'] == 'log10':
        ep_desc = 'Error endpoints are [10^Q25, 10^Q75]' if err_type == 'IQR' else 'Error endpoints are 10^(mean(z) +/- error)'
        chunks.append('Each raw measurement is first transformed with log10; technical replicates are aggregated by ' +
                      d['technical_aggregate'] + ' on that scale. The center is 10^mean(z), a geometric mean of the biological-sample values. ' +
                      ep_desc + ' and are generally asymmetric in original units; the display axis is logarithmic.')
    else:
        ep_desc = 'Endpoints are [Q25, Q75] (interquartile range)' if err_type == 'IQR' else 'Endpoints are mean(z) +/- error'
        chunks.append('Technical replicates are aggregated by ' + d['technical_aggregate'] +
                      ' on the original scale; the center is the arithmetic mean of biological-sample values. ' +
                      ep_desc + ' on the original scale.')
    chunks.append('Here z_i is one aggregated biological-sample value on the analysis scale. Error definition: ' + pool['error_definition'] + '.')
    if err_type != 'none':
        chunks.append('For n < 2 the requested SD, SEM, CI or IQR is undefined: no error bar is drawn; for n = 0 no center is drawn.')
    if d['pairing']['enabled']:
        chunks.append(f"Lines join the same pair within each declared condition block; {len(pool['dropped_pairs'])} incomplete pairs were excluded in their entirety within their blocks, including otherwise valid measurements.")
    else:
        chunks.append('The design is unpaired; no connecting lines are drawn.')
    chunks.append(f"Excluded measurement/identity rows: {len(pool['excluded_rows'])}; samples with no valid measurement: {len(pool['empty_units'])}. Invalid-row policy: measurement={d['invalid']['measurement']}, identity={d['invalid']['identity']}. Nonfinite values are invalid; zero and negative measurements are invalid only for log10 analysis. No pseudocounts or imputation were used.")
    unit = d['unit'] or 'dimensionless'
    unit_punctuation = '' if unit.endswith(('.', '!', '?')) else '.'
    chunks.append('Measurement: ' + d['measure'] + '; unit: ' + unit + unit_punctuation + ' No significance tests or p values were added.')
    return '\n'.join(chunks) + '\n'
