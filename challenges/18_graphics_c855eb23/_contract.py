"""Read-only runtime inventory and explicit, source-backed JSON contract binding."""
from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path


def exact_json(value, *, indent=2):
    """Serialize Decimal values as exact JSON numbers, never binary floats."""
    from decimal import Decimal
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


def keys(obj, required, optional=()):
    need(isinstance(obj, dict), "Expected a JSON object")
    need(set(required) <= set(obj), "Missing configuration keys: " + ", ".join(sorted(set(required) - set(obj))))
    need(set(obj) <= set(required) | set(optional), "Unsupported configuration keys: " + ", ".join(sorted(set(obj) - set(required) - set(optional))))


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
        from decimal import Decimal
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


class Context:
    def __init__(self, cfg, csv_path, cfg_path, output):
        keys(cfg, ["schema_version", "csv", "columns", "identity", "steps", "stages", "completion", "capacity", "mass", "cycles", "retention", "efficiency", "plot", "runtime", "contract", "adaptation"])
        rt = cfg["runtime"]
        keys(rt, ["input_root", "case", "task", "design", "resources_pointer", "resource_bindings"])
        self.root = clean_path(rt["input_root"])
        self.csv = clean_path(str(csv_path))
        self.cfg_path = clean_path(str(cfg_path))
        self.out = clean_path(str(output))
        self.package = Path(__file__).resolve().parent
        need(self.root.is_dir(), "Input root is not a directory")
        need(not inside(self.out, self.root) and not inside(self.out, self.package), "Output directory cannot be inside inputs or the Skill package")
        self.paths = {name: clean_path(rt[name]) for name in ("case", "task", "design")}
        need(all(p.is_file() and inside(p, self.root) for p in [self.csv, *self.paths.values()]), "Case/task/design/CSV must be readable files inside input_root")
        need(len(set([self.csv, *self.paths.values()])) == 4, "Case, task, design and CSV must be distinct files")
        need(self.cfg_path not in [self.csv, *self.paths.values()], "Use a separate adapter; do not overwrite or repurpose source design")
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
        keys(cc, ["source_pointer", "schema_pointer", "figure_pointer", "result_pointer", "fields"])
        self.source = pointer(self.case, cc["source_pointer"])
        need(isinstance(self.source, dict), "This bundled contract adapter requires an object contract")
        self.schema = pointer(self.source, cc["schema_pointer"])
        need(isinstance(self.schema, dict) and self.schema.get("type") == "object", "Actual result schema must describe an object; otherwise use a case-specific writer")
        need(pointer(self.source, cc["figure_pointer"]) == "figure.svg", "Contract figure filename is not figure.svg")
        need(pointer(self.source, cc["result_pointer"]) == "result.json", "Contract result filename is not result.json")
        need(isinstance(cc["fields"], dict) and cc["fields"], "Explicit result field bindings are required")
        try:
            import jsonschema
        except ImportError as e:
            raise Blocked("jsonschema is unavailable; cannot validate the real output contract") from e
        def no_remote(node):
            if isinstance(node, dict):
                for ref_key in ("$ref", "$dynamicRef", "$recursiveRef"):
                    if ref_key in node:
                        need(isinstance(node[ref_key], str) and node[ref_key].startswith("#"), "External JSON Schema references are unsupported")
                for v in node.values():
                    no_remote(v)
            elif isinstance(node, list):
                for v in node:
                    no_remote(v)
        no_remote(self.schema)
        if "$schema" in self.schema:
            need(jsonschema.validators.validator_for(self.schema, default=None) is not None, "Unknown JSON Schema dialect")
        self.validator_class = jsonschema.validators.validator_for(self.schema)
        try:
            self.validator_class.check_schema(self.schema)
        except jsonschema.exceptions.SchemaError as e:
            raise Blocked("Actual result JSON Schema is invalid") from e
        self.validator = self.validator_class(self.schema, format_checker=jsonschema.FormatChecker())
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
            keys(b, ["paths", "review", "available"])
            need(b["available"] is True and isinstance(b["review"], str) and b["review"].strip(), "Resource is unavailable or unreviewed")
            need(isinstance(b["paths"], list), "Resource paths must be an explicit list")
            resource = pointer(self.case, ptr)
            if not b["paths"]:
                need(isinstance(resource, dict) and resource.get("kind") == "tool", "A data resource needs a local readable path, not only a review")
            for name in b["paths"]:
                path = clean_path(name)
                need(path.is_file(), "Resource path is unavailable")
                if path not in self.snapshots:
                    self._read(path)
                need(not inside(self.out, path.parent), "Output directory overlaps a resource directory")
        adaptation = cfg["adaptation"]
        keys(adaptation, ["design_coverage", "evidence"])
        need(isinstance(self.design, dict), "Source design must be an object")
        coverage = adaptation["design_coverage"]
        need(isinstance(coverage, dict) and set(coverage) == set(self.design), "design_coverage must account for every source design top-level key")
        need(all(isinstance(v, str) and v.strip() for v in coverage.values()), "Empty design interpretation is not evidence")
        required = set(cfg) - {"runtime", "contract", "adaptation", "schema_version"}
        need(isinstance(adaptation["evidence"], dict) and set(adaptation["evidence"]) == required, "Evidence must cover every normalized scientific/plot section")
        for evidence in adaptation["evidence"].values():
            keys(evidence, ["source", "pointer", "explanation"])
            need(evidence["source"] in ("design", "case"), "Evidence source must be design or case")
            pointer(self.design if evidence["source"] == "design" else self.case, evidence["pointer"])
            need(isinstance(evidence["explanation"], str) and evidence["explanation"].strip(), "Adaptation explanation is required")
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
        self.inventory.append({"file": str(path.relative_to(self.root)) if inside(path, self.root) else path.name, "bytes": len(data), "sha256": self.snapshots[path], "role": "adapter" if adapter else "input_or_resource"})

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
                    need(isinstance(spec["values"], dict) and isinstance(value, (str, int)) and value in spec["values"], "Report value has no real-contract enum binding")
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
