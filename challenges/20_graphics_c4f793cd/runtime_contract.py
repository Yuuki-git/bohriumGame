"""Explicit runtime contract projection; no hardcoded official case keys."""
from pathlib import Path
from stat_core import fields, load_json, pointer, require, sha


def read_runtime(design_path, raw_path):
    p = Path(str(design_path) + '.runtime.json')
    if not p.exists():
        return None
    a = load_json(p)
    fields(a, ['interface', 'case', 'task', 'inputs', 'resources', 'case_id_pointer',
               'output_contract_pointer', 'result_schema', 'schema_explanation',
               'status_map', 'result_template'])
    require(a['interface'] == 's04-runtime/v1', 'Unsupported runtime adapter version')
    base = p.resolve().parent
    def resolve(x):
        q = Path(x)
        q = q if q.is_absolute() else base / q
        require(q.is_file(), 'Missing runtime input/resource: ' + str(q))
        return q.resolve()
    case_path, task_path = resolve(a['case']), resolve(a['task'])
    case = load_json(case_path)
    case_id = pointer(case, a['case_id_pointer'])
    require(isinstance(case_id, str) and case_id.strip(), 'Runtime case_id must resolve to nonempty string')
    contract = pointer(case, a['output_contract_pointer'])
    require(isinstance(contract, (dict, list, str)) and contract, 'Empty output_contract')
    require(isinstance(a['inputs'], list) and a['inputs'], 'Runtime must inventory all input files')
    require(isinstance(a['resources'], list), 'Runtime resources must be an explicit list')
    inputs, resources = [resolve(x) for x in a['inputs']], [resolve(x) for x in a['resources']]
    must_include = {Path(raw_path).resolve(), Path(design_path).resolve(), case_path, task_path}
    require(must_include <= set(inputs), 'Runtime inventory must include case, task, raw and original design')
    # The complete case input directory is inventoried, not just selected material.
    discovered = {q.resolve() for q in case_path.parent.rglob('*') if q.is_file()}
    require(discovered <= set(inputs) | set(resources) | {p.resolve(), Path(str(design_path) + '.adapter.json').resolve()},
            'Runtime inventory omits files under the case directory')
    require(isinstance(a['schema_explanation'], str) and a['schema_explanation'].strip(),
            'Explain how the explicit validation schema follows the actual contract')
    require(isinstance(a['result_schema'], dict) and a['result_schema'], 'An explicit result validation schema is required')
    require(set(a['status_map']) == {'completed', 'partial', 'blocked', 'failed'}, 'Map all local statuses explicitly')
    require(all(isinstance(x, str) and x for x in a['status_map'].values()), 'Empty runtime status mapping')
    def evidence(q):
        return {'path': str(q), 'sha256': sha(q)}
    return {'case_id': case_id, 'case': case, 'case_source': evidence(case_path),
            'task': task_path.read_text(encoding='utf-8-sig'), 'task_source': evidence(task_path),
            'inputs': [evidence(q) for q in inputs], 'resources': [evidence(q) for q in resources],
            'output_contract': contract, 'adapter': a, 'adapter_source': evidence(p)}


def project_result(report, runtime):
    if runtime is None:
        return report
    a = runtime['adapter']
    report['runtime_status'] = a['status_map'][report['case_status']]
    def project(x):
        if isinstance(x, dict):
            if set(x) == {'$report'}:
                return pointer(report, x['$report'])
            return {k: project(v) for k, v in x.items()}
        if isinstance(x, list):
            return [project(v) for v in x]
        return x
    result = project(a['result_template'])
    require(isinstance(result, dict), 'Runtime result must be an object')
    # No HTTP/file refs: validating a result must never fetch network resources.
    def check_refs(x):
        if isinstance(x, dict):
            for k, v in x.items():
                if k in ['$ref', '$dynamicRef', '$recursiveRef']:
                    require(isinstance(v, str) and v.startswith('#'), 'Only local schema refs supported')
                check_refs(v)
        elif isinstance(x, list):
            for v in x: check_refs(v)
    schema = a['result_schema']
    check_refs(schema)
    try:
        import jsonschema
    except ImportError as exc:
        raise ValueError('Runtime schema validation requires already installed jsonschema') from exc
    cls = jsonschema.validators.validator_for(schema)
    cls.check_schema(schema)
    errors = sorted(cls(schema).iter_errors(result), key=lambda e: str(list(e.path)))
    require(not errors, 'Runtime result schema mismatch: ' + '; '.join(e.message for e in errors[:5]))
    return result
