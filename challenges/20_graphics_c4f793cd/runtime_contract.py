"""Explicit runtime contract projection with optional jsonschema and pure-stdlib fallback."""
import sys
sys.dont_write_bytecode = True

import math
import re
from pathlib import Path
from stat_core import fields, load_json, pointer, require, sha

_VALID_SCHEMA_TYPES = {'object', 'array', 'string', 'number', 'integer', 'boolean', 'null'}


def _json_equal(a, b):
    """JSON-typed equality (distinguishes bool from int/float)."""
    if type(a) is bool or type(b) is bool:
        return type(a) is type(b) and a == b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return a == b
    if type(a) is not type(b):
        return False
    if isinstance(a, list):
        return len(a) == len(b) and all(_json_equal(x, y) for x, y in zip(a, b))
    if isinstance(a, dict):
        return set(a) == set(b) and all(_json_equal(a[k], b[k]) for k in a)
    return a == b


def _matches_type(value, expected):
    if expected == 'null':
        return value is None
    if expected == 'boolean':
        return type(value) is bool
    if expected == 'integer':
        return isinstance(value, int) and not isinstance(value, bool)
    if expected == 'number':
        return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)
    if expected == 'string':
        return isinstance(value, str)
    if expected == 'array':
        return isinstance(value, list)
    if expected == 'object':
        return isinstance(value, dict)
    return False


def _check_schema_structure(schema):
    if isinstance(schema, bool):
        return
    require(isinstance(schema, dict), 'JSON schema must be an object or boolean')
    if 'type' in schema:
        t = schema['type']
        if isinstance(t, str):
            require(t in _VALID_SCHEMA_TYPES, f'Unknown JSON schema type: {t!r}')
        elif isinstance(t, list) and t:
            require(all(isinstance(x, str) and x in _VALID_SCHEMA_TYPES for x in t),
                    f'Unknown JSON schema type in list: {t!r}')
        else:
            raise ValueError('JSON schema "type" must be a string or nonempty list of strings')
    if 'required' in schema:
        require(isinstance(schema['required'], list) and all(isinstance(x, str) for x in schema['required']),
                'JSON schema "required" must be a list of strings')
    if 'properties' in schema:
        require(isinstance(schema['properties'], dict), 'JSON schema "properties" must be an object')
        for sub in schema['properties'].values():
            _check_schema_structure(sub)
    if 'patternProperties' in schema:
        require(isinstance(schema['patternProperties'], dict), 'JSON schema "patternProperties" must be an object')
        for sub in schema['patternProperties'].values():
            _check_schema_structure(sub)
    if 'additionalProperties' in schema and not isinstance(schema['additionalProperties'], bool):
        _check_schema_structure(schema['additionalProperties'])
    if 'items' in schema:
        it = schema['items']
        if isinstance(it, list):
            for sub in it:
                _check_schema_structure(sub)
        else:
            _check_schema_structure(it)
    for comb in ('allOf', 'anyOf', 'oneOf'):
        if comb in schema:
            require(isinstance(schema[comb], list), f'JSON schema "{comb}" must be a list')
            for sub in schema[comb]:
                _check_schema_structure(sub)
    if 'not' in schema:
        _check_schema_structure(schema['not'])


def _stdlib_iter_errors(instance, schema, root_schema, path='$', seen_refs=frozenset()):
    """Pure-stdlib JSON-Schema subset validator (used when jsonschema is not installed)."""
    if schema is True:
        return []
    if schema is False:
        return [f'{path}: schema disallows all values']
    errors = []
    if '$ref' in schema:
        ref = schema['$ref']
        if not isinstance(ref, str) or not ref.startswith('#'):
            return [f'{path}: only local # $ref supported']
        if ref in seen_refs:
            return [f'{path}: cyclic $ref {ref}']
        try:
            target = root_schema if ref == '#' else pointer(root_schema, ref[1:])
        except (KeyError, IndexError, ValueError, TypeError) as exc:
            return [f'{path}: unresolved $ref {ref}: {exc}']
        errors.extend(_stdlib_iter_errors(instance, target, root_schema, path, seen_refs | {ref}))

    if 'type' in schema:
        expected = schema['type']
        allowed = [expected] if isinstance(expected, str) else list(expected)
        if not any(_matches_type(instance, t) for t in allowed):
            errors.append(f'{path}: expected type {expected!r}, got {type(instance).__name__}')
            return errors

    if 'const' in schema and not _json_equal(instance, schema['const']):
        errors.append(f'{path}: expected const {schema["const"]!r}, got {instance!r}')

    if 'enum' in schema:
        if not any(_json_equal(instance, choice) for choice in schema['enum']):
            errors.append(f'{path}: {instance!r} is not one of {schema["enum"]!r}')

    if isinstance(instance, str):
        if 'minLength' in schema and len(instance) < schema['minLength']:
            errors.append(f'{path}: string length {len(instance)} < minLength {schema["minLength"]}')
        if 'maxLength' in schema and len(instance) > schema['maxLength']:
            errors.append(f'{path}: string length {len(instance)} > maxLength {schema["maxLength"]}')
        if 'pattern' in schema and re.search(schema['pattern'], instance) is None:
            errors.append(f'{path}: string {instance!r} does not match pattern {schema["pattern"]!r}')

    if isinstance(instance, (int, float)) and not isinstance(instance, bool):
        if 'minimum' in schema:
            ex = schema.get('exclusiveMinimum') is True
            if (instance <= schema['minimum']) if ex else (instance < schema['minimum']):
                errors.append(f'{path}: {instance} violates minimum {schema["minimum"]}')
        if 'maximum' in schema:
            ex = schema.get('exclusiveMaximum') is True
            if (instance >= schema['maximum']) if ex else (instance > schema['maximum']):
                errors.append(f'{path}: {instance} violates maximum {schema["maximum"]}')
        if 'exclusiveMinimum' in schema and not isinstance(schema['exclusiveMinimum'], bool):
            if instance <= schema['exclusiveMinimum']:
                errors.append(f'{path}: {instance} <= exclusiveMinimum {schema["exclusiveMinimum"]}')
        if 'exclusiveMaximum' in schema and not isinstance(schema['exclusiveMaximum'], bool):
            if instance >= schema['exclusiveMaximum']:
                errors.append(f'{path}: {instance} >= exclusiveMaximum {schema["exclusiveMaximum"]}')

    if isinstance(instance, list):
        if 'minItems' in schema and len(instance) < schema['minItems']:
            errors.append(f'{path}: array length {len(instance)} < minItems {schema["minItems"]}')
        if 'maxItems' in schema and len(instance) > schema['maxItems']:
            errors.append(f'{path}: array length {len(instance)} > maxItems {schema["maxItems"]}')
        if schema.get('uniqueItems') is True:
            for i in range(len(instance)):
                for j in range(i + 1, len(instance)):
                    if _json_equal(instance[i], instance[j]):
                        errors.append(f'{path}: duplicate array items at [{i}] and [{j}]')
                        break
        if 'items' in schema:
            it = schema['items']
            if isinstance(it, dict) or isinstance(it, bool):
                for idx, item in enumerate(instance):
                    errors.extend(_stdlib_iter_errors(item, it, root_schema, f'{path}[{idx}]', seen_refs))
            elif isinstance(it, list):
                for idx, (item, sub) in enumerate(zip(instance, it)):
                    errors.extend(_stdlib_iter_errors(item, sub, root_schema, f'{path}[{idx}]', seen_refs))

    if isinstance(instance, dict):
        if 'minProperties' in schema and len(instance) < schema['minProperties']:
            errors.append(f'{path}: object has {len(instance)} properties < minProperties {schema["minProperties"]}')
        if 'maxProperties' in schema and len(instance) > schema['maxProperties']:
            errors.append(f'{path}: object has {len(instance)} properties > maxProperties {schema["maxProperties"]}')
        for req_key in schema.get('required', []):
            if req_key not in instance:
                errors.append(f'{path}: missing required property {req_key!r}')
        props = schema.get('properties', {})
        pat_props = schema.get('patternProperties', {})
        matched_keys = set()
        for k, v in instance.items():
            if k in props:
                matched_keys.add(k)
                errors.extend(_stdlib_iter_errors(v, props[k], root_schema, f'{path}.{k}', seen_refs))
            for pat, sub in pat_props.items():
                if re.search(pat, k) is not None:
                    matched_keys.add(k)
                    errors.extend(_stdlib_iter_errors(v, sub, root_schema, f'{path}.{k}', seen_refs))
        if 'additionalProperties' in schema:
            ap = schema['additionalProperties']
            for k, v in instance.items():
                if k not in matched_keys:
                    if ap is False:
                        errors.append(f'{path}: additional property {k!r} is not allowed')
                    elif isinstance(ap, dict):
                        errors.extend(_stdlib_iter_errors(v, ap, root_schema, f'{path}.{k}', seen_refs))

    if 'allOf' in schema:
        for idx, sub in enumerate(schema['allOf']):
            errors.extend(_stdlib_iter_errors(instance, sub, root_schema, f'{path}(allOf[{idx}])', seen_refs))
    if 'anyOf' in schema:
        if not any(not _stdlib_iter_errors(instance, sub, root_schema, path, seen_refs) for sub in schema['anyOf']):
            errors.append(f'{path}: value did not match anyOf schemas')
    if 'oneOf' in schema:
        matches = sum(1 for sub in schema['oneOf'] if not _stdlib_iter_errors(instance, sub, root_schema, path, seen_refs))
        if matches != 1:
            errors.append(f'{path}: value matched {matches} of oneOf schemas (expected 1)')
    if 'not' in schema:
        if not _stdlib_iter_errors(instance, schema['not'], root_schema, path, seen_refs):
            errors.append(f'{path}: value matched forbidden "not" schema')
    return errors


def validate_schema(instance, schema, force_stdlib=False):
    """Validate instance against JSON schema using jsonschema if installed, else pure-stdlib subset."""
    if not force_stdlib:
        try:
            import jsonschema
        except ImportError:
            jsonschema = None
        if jsonschema is not None:
            cls = jsonschema.validators.validator_for(schema)
            cls.check_schema(schema)
            errs = sorted(cls(schema).iter_errors(instance), key=lambda e: str(list(e.path)))
            return [e.message for e in errs]
    _check_schema_structure(schema)
    return _stdlib_iter_errors(instance, schema, schema)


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
            for v in x:
                check_refs(v)
    schema = a['result_schema']
    check_refs(schema)
    errors = validate_schema(result, schema)
    require(not errors, 'Runtime result schema mismatch: ' + '; '.join(errors[:5]))
    return result
