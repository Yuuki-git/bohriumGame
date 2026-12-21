"""Read-only runtime inventory and explicit, source-backed JSON contract binding.

Uses jsonschema when installed, and seamlessly falls back to a pure-stdlib
JSON-Schema validator (type, required, enum, const, properties, items,
minimum/maximum, minLength/maxLength, minItems/maxItems, pattern,
additionalProperties, anyOf/oneOf/allOf, local $ref) when jsonschema is absent.
"""
from __future__ import annotations

import copy
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import re
import sys

sys.dont_write_bytecode = True


def exact_json(value, *, indent=2):
    """Serialize Decimal values as exact JSON numbers, never binary floats."""
    strings = set()

    def collect(v):
        if isinstance(v, str):
            strings.add(v)
        elif isinstance(v, dict):
            for k, x in v.items():
                strings.add(str(k))
                collect(x)
        elif isinstance(v, (list, tuple)):
            for x in v:
                collect(x)

    collect(value)
    nonce = "BATTERY_DECIMAL_LITERAL_7B1A"
    while any(nonce in s for s in strings):
        nonce += "X"
    literals = {}

    def mark(v):
        if isinstance(v, Decimal):
            need(v.is_finite(), "Cannot serialize a non-finite Decimal")
            token = nonce + str(len(literals))
            literals[token] = str(v)
            return token
        if isinstance(v, dict):
            return {k: mark(x) for k, x in v.items()}
        if isinstance(v, (list, tuple)):
            return [mark(x) for x in v]
        if type(v).__module__ == "numpy" and hasattr(v, "item"):
            return v.item()
        return v

    rendered = json.dumps(mark(value), ensure_ascii=False, indent=indent, allow_nan=False)
    for token, literal in literals.items():
        rendered = rendered.replace(json.dumps(token), literal)
    return rendered


class Blocked(ValueError):
    pass


def need(condition, message):
    if not condition:
        raise Blocked(message)


def keys(obj, required, optional=(), *, allow_extra=False, ignored_sink=None, prefix=""):
    need(isinstance(obj, dict), "Expected a JSON object")
    missing = sorted(set(required) - set(obj))
    need(not missing, "Missing configuration keys: " + ", ".join(missing))
    extras = sorted(set(obj) - set(required) - set(optional))
    if extras:
        if allow_extra:
            if ignored_sink is not None:
                for k in extras:
                    ignored_sink.append(f"{prefix}.{k}" if prefix else k)
        else:
            raise Blocked("Unsupported configuration keys: " + ", ".join(extras))


def loads(text):
    def pairs(items):
        out = {}
        for k, v in items:
            need(k not in out, "Duplicate JSON key")
            out[k] = v
        return out

    def bad(_):
        raise Blocked("Non-finite JSON number")

    try:
        return json.loads(text, object_pairs_hook=pairs, parse_constant=bad, parse_float=Decimal)
    except (ValueError, TypeError) as e:
        raise Blocked("Invalid JSON: " + str(e)) from e


def read_json(path):
    try:
        return loads(Path(path).read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeError) as e:
        raise Blocked("Cannot read JSON input: " + Path(path).name) from e


def pointer(doc, ptr):
    need(isinstance(ptr, str), "JSON Pointer must be a string")
    if ptr == "":
        return doc
    need(ptr.startswith("/"), "JSON Pointer must start with /")
    current = doc
    for token in ptr[1:].split("/"):
        token = token.replace("~1", "/").replace("~0", "~")
        try:
            if isinstance(current, list):
                need(token.isdigit(), "Array pointer requires a nonnegative index")
                current = current[int(token)]
            else:
                current = current[token]
        except (KeyError, IndexError, TypeError) as e:
            raise Blocked("JSON Pointer not found: " + ptr) from e
    return current


def put(doc, ptr, value):
    need(isinstance(ptr, str) and ptr.startswith("/"), "Result binding must use a non-root JSON Pointer")
    tokens = [s.replace("~1", "/").replace("~0", "~") for s in ptr[1:].split("/")]
    current = doc
    for token in tokens[:-1]:
        if token not in current:
            current[token] = {}
        need(isinstance(current[token], dict), "Result bindings overlap")
        current = current[token]
    need(tokens[-1] not in current, "Duplicate or overlapping result binding")
    current[tokens[-1]] = value


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def inside(path, root):
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False


def clean_path(value):
    need(isinstance(value, str) and value, "Path must be an explicit nonempty string")
    path = Path(value).absolute()
    need(not any(p.is_symlink() for p in (path, *path.parents)), "Symlink paths are unsupported")
    return path.resolve()


# ---------------------------------------------------------------------------
# Pure-stdlib JSON-Schema validator (fallback when jsonschema is unavailable)
# ---------------------------------------------------------------------------

_KNOWN_DIALECTS = (
    "http://json-schema.org/draft-04/schema",
    "http://json-schema.org/draft-06/schema",
    "http://json-schema.org/draft-07/schema",
    "https://json-schema.org/draft/2019-09/schema",
    "https://json-schema.org/draft/2020-12/schema",
)
_VALID_TYPES = frozenset(("object", "array", "string", "number", "integer", "boolean", "null"))


class _SchemaErrorItem:
    def __init__(self, path, message):
        self.path = list(path)
        self.message = message


def _json_equal(a, b) -> bool:
    if isinstance(a, bool) or isinstance(b, bool):
        return type(a) is type(b) and a == b
    if isinstance(a, (int, float, Decimal)) and isinstance(b, (int, float, Decimal)):
        return Decimal(str(a)) == Decimal(str(b))
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(_json_equal(x, y) for x, y in zip(a, b))
    if isinstance(a, dict) and isinstance(b, dict):
        return set(a) == set(b) and all(_json_equal(a[k], b[k]) for k in a)
    return type(a) is type(b) and a == b


def _matches_type(value, expected_type: str) -> bool:
    if expected_type == "null":
        return value is None
    if expected_type == "boolean":
        return isinstance(value, bool)
    if expected_type == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if expected_type == "number":
        return isinstance(value, (int, float, Decimal)) and not isinstance(value, bool)
    if expected_type == "string":
        return isinstance(value, str)
    if expected_type == "array":
        return isinstance(value, list)
    if expected_type == "object":
        return isinstance(value, dict)
    return False


class _StdlibSchemaValidator:
    """Subset JSON-Schema validator using only the Python standard library."""

    def __init__(self, schema: dict):
        self.root = schema
        self._check_schema_node(schema)

    def _check_schema_node(self, node):
        if isinstance(node, bool):
            return
        need(isinstance(node, dict), "Actual result JSON Schema is invalid")
        if "$schema" in node:
            dialect = str(node["$schema"]).rstrip("#")
            need(dialect in _KNOWN_DIALECTS, "Unknown JSON Schema dialect")
        if "type" in node:
            t = node["type"]
            if isinstance(t, str):
                need(t in _VALID_TYPES, "Actual result JSON Schema has invalid type: " + t)
            elif isinstance(t, list) and t and all(isinstance(x, str) and x in _VALID_TYPES for x in t):
                pass
            else:
                raise Blocked("Actual result JSON Schema has invalid type declaration")
        if "required" in node:
            need(isinstance(node["required"], list) and all(isinstance(k, str) for k in node["required"]),
                 "Actual result JSON Schema has invalid required list")
        if "properties" in node:
            need(isinstance(node["properties"], dict), "Actual result JSON Schema has invalid properties")
            for sub in node["properties"].values():
                self._check_schema_node(sub)
        if "items" in node and isinstance(node["items"], (dict, bool)):
            self._check_schema_node(node["items"])
        if "additionalProperties" in node:
            ap = node["additionalProperties"]
            need(isinstance(ap, (bool, dict)), "Actual result JSON Schema has invalid additionalProperties")
            if isinstance(ap, dict):
                self._check_schema_node(ap)
        for kw in ("anyOf", "oneOf", "allOf"):
            if kw in node:
                need(isinstance(node[kw], list) and node[kw], f"Actual result JSON Schema has invalid {kw}")
                for sub in node[kw]:
                    self._check_schema_node(sub)
        for kw in ("$defs", "definitions"):
            if kw in node and isinstance(node[kw], dict):
                for sub in node[kw].values():
                    self._check_schema_node(sub)

    def _resolve_ref(self, ref: str):
        need(isinstance(ref, str) and ref.startswith("#"), "External JSON Schema references are unsupported")
        if ref == "#":
            return self.root
        return pointer(self.root, ref[1:])

    def _validate(self, value, schema, path: list) -> list[_SchemaErrorItem]:
        if isinstance(schema, bool):
            return [] if schema else [_SchemaErrorItem(path, "Schema explicitly rejects value")]
        errors: list[_SchemaErrorItem] = []
        if "$ref" in schema:
            target = self._resolve_ref(schema["$ref"])
            errors.extend(self._validate(value, target, path))
            return errors
        if "type" in schema:
            types = [schema["type"]] if isinstance(schema["type"], str) else schema["type"]
            if not any(_matches_type(value, t) for t in types):
                errors.append(_SchemaErrorItem(path, f"Expected type {schema['type']!r}, got {type(value).__name__}"))
                return errors
        if "const" in schema:
            if not _json_equal(value, schema["const"]):
                errors.append(_SchemaErrorItem(path, f"Expected constant {schema['const']!r}, got {value!r}"))
        if "enum" in schema:
            if not any(_json_equal(value, item) for item in schema["enum"]):
                errors.append(_SchemaErrorItem(path, f"Value {value!r} is not one of {schema['enum']!r}"))
        if isinstance(value, (int, float, Decimal)) and not isinstance(value, bool):
            dv = Decimal(str(value))
            if "minimum" in schema and dv < Decimal(str(schema["minimum"])):
                errors.append(_SchemaErrorItem(path, f"{value} is less than minimum {schema['minimum']}"))
            if "maximum" in schema and dv > Decimal(str(schema["maximum"])):
                errors.append(_SchemaErrorItem(path, f"{value} is greater than maximum {schema['maximum']}"))
            if "exclusiveMinimum" in schema and dv <= Decimal(str(schema["exclusiveMinimum"])):
                errors.append(_SchemaErrorItem(path, f"{value} must be > {schema['exclusiveMinimum']}"))
            if "exclusiveMaximum" in schema and dv >= Decimal(str(schema["exclusiveMaximum"])):
                errors.append(_SchemaErrorItem(path, f"{value} must be < {schema['exclusiveMaximum']}"))
        if isinstance(value, str):
            if "minLength" in schema and len(value) < schema["minLength"]:
                errors.append(_SchemaErrorItem(path, f"String shorter than minLength {schema['minLength']}"))
            if "maxLength" in schema and len(value) > schema["maxLength"]:
                errors.append(_SchemaErrorItem(path, f"String longer than maxLength {schema['maxLength']}"))
            if "pattern" in schema and re.search(schema["pattern"], value) is None:
                errors.append(_SchemaErrorItem(path, f"String does not match pattern {schema['pattern']!r}"))
        if isinstance(value, list):
            if "minItems" in schema and len(value) < schema["minItems"]:
                errors.append(_SchemaErrorItem(path, f"Array has fewer than minItems {schema['minItems']}"))
            if "maxItems" in schema and len(value) > schema["maxItems"]:
                errors.append(_SchemaErrorItem(path, f"Array has more than maxItems {schema['maxItems']}"))
            if "items" in schema and isinstance(schema["items"], (dict, bool)):
                for idx, item in enumerate(value):
                    errors.extend(self._validate(item, schema["items"], path + [idx]))
        if isinstance(value, dict):
            for req in schema.get("required", ()):
                if req not in value:
                    errors.append(_SchemaErrorItem(path, f"'{req}' is a required property"))
            props = schema.get("properties", {})
            for k, sub in props.items():
                if k in value:
                    errors.extend(self._validate(value[k], sub, path + [k]))
            if "additionalProperties" in schema:
                ap = schema["additionalProperties"]
                extra_keys = [k for k in value if k not in props]
                if ap is False and extra_keys:
                    errors.append(_SchemaErrorItem(path, f"Additional properties are not allowed ({extra_keys[0]!r})"))
                elif isinstance(ap, dict):
                    for k in extra_keys:
                        errors.extend(self._validate(value[k], ap, path + [k]))
        if "allOf" in schema:
            for sub in schema["allOf"]:
                errors.extend(self._validate(value, sub, path))
        if "anyOf" in schema:
            if not any(not self._validate(value, sub, path) for sub in schema["anyOf"]):
                errors.append(_SchemaErrorItem(path, "Value did not match any schema in anyOf"))
        if "oneOf" in schema:
            matches = sum(1 for sub in schema["oneOf"] if not self._validate(value, sub, path))
            if matches != 1:
                errors.append(_SchemaErrorItem(path, f"Value matched {matches} schemas in oneOf (expected 1)"))
        return errors

    def iter_errors(self, instance):
        return self._validate(instance, self.root, [])


def build_schema_validator(schema: dict):
    """Build a schema validator using jsonschema if installed, else pure stdlib."""
    def no_remote(node):
        if isinstance(node, dict):
            for ref_key in ("$ref", "$dynamicRef", "$recursiveRef"):
                if ref_key in node:
                    need(isinstance(node[ref_key], str) and node[ref_key].startswith("#"),
                         "External JSON Schema references are unsupported")
            for v in node.values():
                no_remote(v)
        elif isinstance(node, list):
            for v in node:
                no_remote(v)

    no_remote(schema)
    try:
        import jsonschema  # type: ignore
    except ImportError:
        return _StdlibSchemaValidator(schema)

    if "$schema" in schema:
        need(jsonschema.validators.validator_for(schema, default=None) is not None, "Unknown JSON Schema dialect")
    validator_class = jsonschema.validators.validator_for(schema)
    try:
        validator_class.check_schema(schema)
    except jsonschema.exceptions.SchemaError as e:
        raise Blocked("Actual result JSON Schema is invalid") from e
    return validator_class(schema, format_checker=jsonschema.FormatChecker())


class Context:
    def __init__(self, cfg, csv_path, cfg_path, output):
        self.ignored_keys: list[str] = []
        keys(cfg, ["schema_version", "csv", "columns", "identity", "steps", "stages", "completion",
                   "capacity", "mass", "cycles", "retention", "efficiency", "plot", "runtime",
                   "contract", "adaptation"], allow_extra=True, ignored_sink=self.ignored_keys)
        rt = cfg["runtime"]
        keys(rt, ["input_root", "case", "task", "design", "resources_pointer", "resource_bindings"],
             allow_extra=True, ignored_sink=self.ignored_keys, prefix="runtime")
        self.root = clean_path(rt["input_root"])
        self.csv = clean_path(str(csv_path))
        self.cfg_path = clean_path(str(cfg_path))
        self.out = clean_path(str(output))
        self.package = Path(__file__).resolve().parent
        need(self.root.is_dir(), "Input root is not a directory")
        need(not inside(self.out, self.root) and not inside(self.out, self.package),
             "Output directory cannot be inside inputs or the Skill package")
        self.paths = {name: clean_path(rt[name]) for name in ("case", "task", "design")}
        need(all(p.is_file() and inside(p, self.root) for p in [self.csv, *self.paths.values()]),
             "Case/task/design/CSV must be readable files inside input_root")
        need(len(set([self.csv, *self.paths.values()])) == 4, "Case, task, design and CSV must be distinct files")
        need(self.cfg_path not in [self.csv, *self.paths.values()],
             "Use a separate adapter; do not overwrite or repurpose source design")
        self.case = read_json(self.paths["case"])
        need(isinstance(self.case, dict) and "case_id" in self.case,
             "Actual case_id is missing; do not fabricate one")
        self.case_id = copy.deepcopy(self.case["case_id"])
        need(type(self.case_id) in (str, int) and self.case_id != "",
             "Actual case_id must be a nonempty string or integer")
        self.design = read_json(self.paths["design"])
        self.task = self.paths["task"].read_text(encoding="utf-8-sig")
        self.contract_cfg = cfg["contract"]
        cc = self.contract_cfg
        keys(cc, ["source_pointer", "schema_pointer", "figure_pointer", "result_pointer", "fields"],
             allow_extra=True, ignored_sink=self.ignored_keys, prefix="contract")
        self.source = pointer(self.case, cc["source_pointer"])
        need(isinstance(self.source, dict), "This bundled contract adapter requires an object contract")
        self.schema = pointer(self.source, cc["schema_pointer"])
        need(isinstance(self.schema, dict) and self.schema.get("type") == "object",
             "Actual result schema must describe an object; otherwise use a case-specific writer")
        need(pointer(self.source, cc["figure_pointer"]) == "figure.svg", "Contract figure filename is not figure.svg")
        need(pointer(self.source, cc["result_pointer"]) == "result.json", "Contract result filename is not result.json")
        need(isinstance(cc["fields"], dict) and cc["fields"], "Explicit result field bindings are required")
        self.validator = build_schema_validator(self.schema)
        self.inventory = []
        self.snapshots = {}
        # Read all bytes, decode every input text, and parse every JSON, not only named files.
        for path in sorted(self.root.rglob("*")):
            need(not path.is_symlink(), "Input tree contains a symlink")
            if not path.is_file():
                continue
            self._read(path)
        need(bool(self.inventory), "Input tree is empty")
        self._read(self.cfg_path, adapter=True)
        resources = pointer(self.case, rt["resources_pointer"])
        need(isinstance(resources, (dict, list)), "Resources must be an explicitly identified list/object")
        bindings = rt["resource_bindings"]
        need(isinstance(bindings, dict), "resource_bindings must be an object")
        names = [str(i) for i in range(len(resources))] if isinstance(resources, list) else list(resources)
        resource_keys = {rt["resources_pointer"].rstrip("/") + "/" + n.replace("~", "~0").replace("/", "~1") for n in names}
        need(set(bindings) == resource_keys, "Every actual resource needs exactly one explicit binding")
        for ptr, b in bindings.items():
            keys(b, ["paths", "review", "available"], allow_extra=True, ignored_sink=self.ignored_keys, prefix="resource_bindings")
            need(b["available"] is True and isinstance(b["review"], str) and b["review"].strip(),
                 "Resource is unavailable or unreviewed")
            need(isinstance(b["paths"], list), "Resource paths must be an explicit list")
            resource = pointer(self.case, ptr)
            if not b["paths"]:
                need(isinstance(resource, dict) and resource.get("kind") == "tool",
                     "A data resource needs a local readable path, not only a review")
            for name in b["paths"]:
                path = clean_path(name)
                need(path.is_file(), "Resource path is unavailable")
                if path not in self.snapshots:
                    self._read(path)
                need(not inside(self.out, path.parent), "Output directory overlaps a resource directory")
        adaptation = cfg["adaptation"]
        keys(adaptation, ["design_coverage", "evidence"], allow_extra=True, ignored_sink=self.ignored_keys, prefix="adaptation")
        need(isinstance(self.design, dict), "Source design must be an object")
        coverage = adaptation["design_coverage"]
        need(isinstance(coverage, dict) and set(coverage) == set(self.design),
             "design_coverage must account for every source design top-level key")
        need(all(isinstance(v, str) and v.strip() for v in coverage.values()),
             "Empty design interpretation is not evidence")
        known_sections = {"csv", "columns", "identity", "steps", "stages", "completion",
                          "capacity", "mass", "cycles", "retention", "efficiency", "plot"}
        need(isinstance(adaptation["evidence"], dict) and set(adaptation["evidence"]) == known_sections,
             "Evidence must cover every normalized scientific/plot section")
        for evidence in adaptation["evidence"].values():
            keys(evidence, ["source", "pointer", "explanation"], allow_extra=True, ignored_sink=self.ignored_keys)
            need(evidence["source"] in ("design", "case"), "Evidence source must be design or case")
            pointer(self.design if evidence["source"] == "design" else self.case, evidence["pointer"])
            need(isinstance(evidence["explanation"], str) and evidence["explanation"].strip(),
                 "Adaptation explanation is required")
        self.adapter_sha256 = sha(self.cfg_path)
        self.resources_review = copy.deepcopy(bindings)

    def _read(self, path, adapter=False):
        data = path.read_bytes()
        try:
            text = data.decode("utf-8-sig")
        except UnicodeError as e:
            raise Blocked("Binary/non-UTF-8 input requires an explicit case-specific reader: " + path.name) from e
        need(chr(0) not in text, "Binary NUL is unsupported in text input")
        if path.suffix.lower() == ".json":
            loads(text)
        self.snapshots[path] = hashlib.sha256(data).hexdigest()
        self.inventory.append({
            "file": str(path.relative_to(self.root)) if inside(path, self.root) else path.name,
            "bytes": len(data),
            "sha256": self.snapshots[path],
            "role": "adapter" if adapter else "input_or_resource",
        })

    def unchanged(self):
        return all(p.is_file() and sha(p) == h for p, h in self.snapshots.items())

    def bind(self, report):
        if "case_id" in report:
            need(type(report["case_id"]) is type(self.case_id) and report["case_id"] == self.case_id,
                 "Reported case_id does not match the actual case input")
        report = copy.deepcopy(report)
        report["case_id"] = copy.deepcopy(self.case_id)
        result = {}
        for ptr, spec in self.contract_cfg["fields"].items():
            need(isinstance(spec, dict), "Contract field binding must be an object")
            if "report" in spec:
                keys(spec, ["report"], ["values"])
                value = copy.deepcopy(pointer(report, spec["report"]))
                if "values" in spec:
                    need(isinstance(spec["values"], dict) and isinstance(value, (str, int)) and value in spec["values"],
                         "Report value has no real-contract enum binding")
                    value = copy.deepcopy(spec["values"][value])
            else:
                keys(spec, ["source_pointer"])
                value = copy.deepcopy(pointer(self.source, spec["source_pointer"]))
            put(result, ptr, value)
        need(type(result.get("case_id")) is type(self.case_id) and result.get("case_id") == self.case_id,
             "Result must bind the actual case_id exactly, including its type")
        errors = sorted(self.validator.iter_errors(result), key=lambda e: str(list(e.path)))
        need(not errors, "Bound result does not satisfy actual output contract: " + (errors[0].message if errors else ""))
        exact_json(result)
        return result
