"""Conservative JSON-Schema subset and explicit evidence-bound result mapping."""
from __future__ import annotations
import re
import sys
sys.dont_write_bytecode = True
from artwork_common import Invalid, read_json

UNSUPPORTED = {"$ref", "$dynamicRef", "oneOf", "anyOf", "allOf", "not", "patternProperties", "if", "then", "else", "dependencies"}

def find_schema(contract):
    if not isinstance(contract, dict):
        return None
    candidates=[]
    out=contract.get("output_contract")
    if isinstance(out, dict):
        candidates.extend([out.get("result_schema"),out.get("result_json_schema"),out.get("result_json"),out.get("result")])
    candidates.extend([contract.get("result_schema"),contract.get("result_json_schema")])
    candidates.append(contract)
    for value in candidates:
        if isinstance(value,dict) and ("properties" in value or value.get("type")=="object"):
            return value
    return None

def _tokens(path):
    if not isinstance(path,str) or not path.startswith("/"):
        raise Invalid("result binding target must be a JSON Pointer")
    return [p.replace("~1","/").replace("~0","~") for p in path[1:].split("/")]

def _case_get(case,path):
    obj=case
    for bit in path.split("."):
        if isinstance(obj,dict) and bit in obj:
            obj=obj[bit]
        elif isinstance(obj,list) and bit.isdigit() and int(bit)<len(obj):
            obj=obj[int(bit)]
        else:
            raise Invalid("case evidence is absent: " + path)
    return obj

def _schema_node(schema, tokens):
    """Return the schema node addressed by a JSON Pointer, when available."""
    node = schema
    for token in tokens:
        if not isinstance(node, dict):
            return None
        if isinstance(node.get("properties"), dict) and token in node["properties"]:
            node = node["properties"][token]
        elif token.isdigit() and isinstance(node.get("items"), dict):
            node = node["items"]
        else:
            return None
    return node


def _enum_alias(value, schema):
    """Use the contract's spelling for the two internal contract states.

    The local result uses ``not-provided``.  Platform contracts commonly spell
    the same state with an underscore or with ``validated``.  Only an explicit
    enum on the target field can select an alias; otherwise the local spelling
    is retained and the normal schema validator remains authoritative.
    """
    enum = schema.get("enum") if isinstance(schema, dict) else None
    if not isinstance(enum, list) or value in enum:
        return value
    aliases = {
        "not-provided": ("not_provided", "not-validated", "not_validated", "unverified", "unknown"),
        "verified": ("validated", "valid"),
    }
    for candidate in aliases.get(value, ()):
        if candidate in enum:
            return candidate
    return value


def source_value(source, case, report, evidence, target_schema=None):
    if not isinstance(source,str):
        raise Invalid("result binding source must be a string")
    if source.startswith("case."):
        return _case_get(case,source[5:])
    if source.startswith("report."):
        return _case_get(report,source[7:])
    if source.startswith("evidence."):
        return _case_get(evidence,source[9:])
    if source == "derived.parse_status":
        return "ok" if evidence.get("source_executed") and evidence.get("file_exported") else "partial"
    if source == "derived.case_status":
        return "completed" if evidence.get("checks_pass") and evidence.get("contract_valid") else ("blocked" if not evidence.get("source_executed") else "partial")
    if source == "derived.contract_status":
        return _enum_alias("verified" if evidence.get("contract_valid") else "not-provided", target_schema)
    if source.startswith("constant:"):
        value=source[9:]
        try:
            return read_json_value(value)
        except Exception:
            return value
    raise Invalid("unsupported result source: " + source)

def read_json_value(value):
    import json
    return json.loads(value)

def apply_bindings(bindings, case, report, evidence, schema=None):
    if isinstance(bindings,dict):
        bindings=[{"target":"/"+key,"source":value} for key,value in bindings.items()]
    if not isinstance(bindings,list):
        raise Invalid("result map must be a binding list")
    result={}
    for row in bindings:
        if not isinstance(row,dict) or set(row)!={"target","source"}:
            raise Invalid("each result binding requires target and source")
        tokens=_tokens(row["target"])
        if tokens==[""] or not tokens:
            raise Invalid("binding the result root is not supported")
        node=result
        for index,part in enumerate(tokens):
            last=index==len(tokens)-1
            if isinstance(node,list):
                if not part.isdigit() or (len(part)>1 and part.startswith("0")):
                    raise Invalid("array targets require canonical nonnegative indices")
                slot=int(part)
                if slot>10000:
                    raise Invalid("array target index exceeds limit")
                while len(node)<=slot:
                    node.append(None)
                if last:
                    if node[slot] is not None:
                        raise Invalid("duplicate or overlapping result target")
                    node[slot]=source_value(row["source"],case,report,evidence,_schema_node(schema,tokens))
                else:
                    if node[slot] is None:
                        node[slot]=[] if tokens[index+1].isdigit() else {}
                    if not isinstance(node[slot],(dict,list)):
                        raise Invalid("overlapping target bindings")
                    node=node[slot]
            elif isinstance(node,dict):
                if last:
                    if part in node:
                        raise Invalid("duplicate result target")
                    node[part]=source_value(row["source"],case,report,evidence,_schema_node(schema,tokens))
                else:
                    if part not in node:
                        node[part]=[] if tokens[index+1].isdigit() else {}
                    if not isinstance(node[part],(dict,list)):
                        raise Invalid("overlapping target bindings")
                    node=node[part]
            else:
                raise Invalid("overlapping target bindings")
    return result

def validate_schema(value,schema,path="$",depth=0):
    if depth>40:
        raise Invalid("schema nesting exceeds limit")
    if not isinstance(schema,dict):
        raise Invalid("schema node must be an object")
    unsupported=UNSUPPORTED.intersection(schema)
    if unsupported:
        raise Invalid("unsupported JSON Schema feature(s): " + ", ".join(sorted(unsupported)))
    if "const" in schema and value!=schema["const"]:
        raise Invalid(path+" does not match const")
    if "enum" in schema and value not in schema["enum"]:
        raise Invalid(path+" is outside enum")
    typ=schema.get("type")
    types=typ if isinstance(typ,list) else [typ] if typ else []
    def is_type(t):
        return {"object":lambda: isinstance(value,dict), "array":lambda: isinstance(value,list),
                "string":lambda: isinstance(value,str), "boolean":lambda: type(value) is bool,
                "integer":lambda: type(value) is int, "number":lambda: type(value) in (int,float),
                "null":lambda: value is None}.get(t,lambda: False)()
    if types and not any(is_type(t) for t in types):
        raise Invalid(path+" has wrong type; expected "+str(typ))
    if isinstance(value,dict):
        props=schema.get("properties",{})
        if not isinstance(props,dict):
            raise Invalid(path+" schema properties must be an object")
        missing=set(schema.get("required",[]))-set(value)
        if missing:
            raise Invalid(path+" missing required key(s): "+", ".join(sorted(missing)))
        extra=set(value)-set(props)
        if schema.get("additionalProperties") is False and extra:
            raise Invalid(path+" has additional key(s): "+", ".join(sorted(extra)))
        for k,v in value.items():
            if k in props:
                validate_schema(v,props[k],path+"/"+k,depth+1)
            elif isinstance(schema.get("additionalProperties"),dict):
                validate_schema(v,schema["additionalProperties"],path+"/"+k,depth+1)
    if isinstance(value,list):
        for i,item in enumerate(value):
            if isinstance(schema.get("items"),dict):
                validate_schema(item,schema["items"],path+"/"+str(i),depth+1)
        if len(value)<schema.get("minItems",0) or len(value)>schema.get("maxItems",float("inf")):
            raise Invalid(path+" array length violates limits")
    if isinstance(value,str):
        if len(value)<schema.get("minLength",0) or len(value)>schema.get("maxLength",float("inf")):
            raise Invalid(path+" string length violates limits")
        if "pattern" in schema and not re.search(schema["pattern"],value):
            raise Invalid(path+" string does not match pattern")
    if type(value) in (int,float):
        for key,op in (("minimum",lambda a,b:a>=b),("exclusiveMinimum",lambda a,b:a>b),
                       ("maximum",lambda a,b:a<=b),("exclusiveMaximum",lambda a,b:a<b)):
            if key in schema and not op(value,schema[key]):
                raise Invalid(path+" violates "+key)
    return True
