"""Deterministic biological-unit statistics; no plotting and no inferred design."""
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


def read_design(path):
    original = load_json(path)
    evidence = {'source_sha256': sha(path), 'original_design': original, 'adapter': None}
    if isinstance(original, dict) and original.get('interface') == 's04/v1':
        d = original
    else:
        ap = Path(str(path) + '.adapter.json')
        require(ap.is_file(), 'Design requires explicit adapter: ' + ap.name)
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
    validate_design(d)
    evidence['normalized_design'] = d
    return d, evidence


def validate_design(d):
    fields(d, ['interface', 'columns', 'groups', 'pairing', 'scale', 'technical_aggregate',
               'error', 'invalid', 'measure', 'unit', 'title'])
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
    require(isinstance(e, dict) and e.get('type') in ['SD', 'SEM', 'CI', 'none'], 'Unsupported error')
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
    require(d['measure'].strip(), 'Measure label required (unit may be empty for dimensionless data)')


def analyze(raw, d):
    """All exported values/caption/geometry are derived from this one pool."""
    c = d['columns']
    by_group = {tuple(g['values']): g['id'] for g in d['groups']}
    units, excluded, seen = {}, [], set()
    count = 0
    with Path(raw).open(encoding='utf-8-sig', newline='') as f:
        reader = csv.DictReader(f)
        require(reader.fieldnames and len(reader.fieldnames) == len(set(reader.fieldnames)),
                'CSV header missing or duplicated')
        needed = set(sum([c[k] for k in ['group', 'sample', 'technical', 'pair']], []) + [c['value']])
        require(needed <= set(reader.fieldnames), 'Missing CSV columns: ' + str(needed - set(reader.fieldnames)))
        for rownum, row in enumerate(reader, 2):
            count += 1
            require(None not in row and all(v is not None for v in row.values()), 'Ragged CSV row ' + str(rownum))
            gv = tuple(row[k] for k in c['group'])
            require(gv in by_group, 'Undeclared group at row ' + str(rownum))
            gid = by_group[gv]
            keys = {k: tuple(row[x] for x in c[k]) for k in ['sample', 'technical', 'pair']}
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
        error, mult = None, None
        kind = d['error']['type']
        if n >= 2:
            if kind == 'SD':
                error, mult = sd, 1.0
            elif kind == 'SEM':
                error, mult = sem, 1.0
            elif kind == 'CI':
                level = d['error']['level']
                if d['error']['method'] == 't':
                    try:
                        from scipy.stats import t
                    except ImportError as exc:
                        raise Unsupported('Student t CI requires installed scipy') from exc
                    mult = float(t.ppf((1 + level) / 2, n - 1))
                else:
                    mult = st.NormalDist().inv_cdf((1 + level) / 2)
                error = mult * sem
        low = center - error if error is not None else None
        high = center + error if error is not None else None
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
        chunks.append('Each raw measurement is first transformed with log10; technical replicates are aggregated by ' +
                      d['technical_aggregate'] + ' on that scale. The center is 10^mean(z), a geometric mean of the biological-sample values. Error endpoints are 10^(mean(z) +/- error) and are generally asymmetric in original units; the display axis is logarithmic.')
    else:
        chunks.append('Technical replicates are aggregated by ' + d['technical_aggregate'] +
                      ' on the original scale; the center is the arithmetic mean of biological-sample values. Endpoints are mean(z) +/- error on the original scale.')
    chunks.append('Here z_i is one aggregated biological-sample value on the analysis scale. Error definition: ' + pool['error_definition'] + '.')
    if d['error']['type'] != 'none':
        chunks.append('For n < 2 the requested SD, SEM or CI is undefined: no error bar is drawn; for n = 0 no center is drawn.')
    if d['pairing']['enabled']:
        chunks.append(f"Lines join the same pair within each declared condition block; {len(pool['dropped_pairs'])} incomplete pairs were excluded in their entirety within their blocks, including otherwise valid measurements.")
    else:
        chunks.append('The design is unpaired; no connecting lines are drawn.')
    chunks.append(f"Excluded measurement/identity rows: {len(pool['excluded_rows'])}; samples with no valid measurement: {len(pool['empty_units'])}. Invalid-row policy: measurement={d['invalid']['measurement']}, identity={d['invalid']['identity']}. Nonfinite values are invalid; zero and negative measurements are invalid only for log10 analysis. No pseudocounts or imputation were used.")
    unit = d['unit'] or 'dimensionless'
    unit_punctuation = '' if unit.endswith(('.', '!', '?')) else '.'
    chunks.append('Measurement: ' + d['measure'] + '; unit: ' + unit + unit_punctuation + ' No significance tests or p values were added.')
    return '\n'.join(chunks) + '\n'
