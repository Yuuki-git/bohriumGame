#!/usr/bin/env python3
"""Independent standard-library manifest/hash/report verifier and review registrar."""
import argparse, json, sys
from pathlib import Path
if __package__ in (None, ""): sys.path.insert(0, str(Path(__file__).resolve().parent))
from artwork_common import Invalid, check, no_links, read_json, sha256, summarize, write_json
from file_probe import ProbeError, inspect as probe_file

def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument("output_dir"); p.add_argument("--visual",help="hash-bound human review JSON")
    p.add_argument("--contract"); p.add_argument("--result-map"); a=p.parse_args(); out=Path(a.output_dir).absolute()
    try:
        no_links(out); report=read_json(out/"preflight.json"); result=read_json(out/"result.json")
        checks=report.get("checks")
        if not isinstance(checks,dict) or not checks: raise Invalid("preflight checks must be a nonempty object")
        for name,item in checks.items():
            if not isinstance(item,dict) or not all(k in item for k in ("required","measured","pass")) or type(item["pass"]) is not bool:
                raise Invalid("malformed check: "+str(name))
        artifact=report.get("artifact")
        if artifact:
            name=artifact.get("file_name")
            if not isinstance(name,str) or Path(name).name!=name: raise Invalid("unsafe artifact name in manifest")
            path=out/name; no_links(path)
            if not path.is_file(): raise Invalid("manifest artifact missing")
            observed={"file_name":path.name,"bytes":path.stat().st_size,"sha256":sha256(path)}
            if observed["bytes"]!=artifact.get("bytes") or observed["sha256"]!=artifact.get("sha256"):
                raise Invalid("artifact file changed since preflight")
            measured_probe=probe_file(path)
            if measured_probe.get("format")!=report.get("file_probe",{}).get("format"):
                raise Invalid("artifact format signature disagrees with its preflight manifest")
            if checks.get("format",{}).get("measured")!=measured_probe.get("format"):
                raise Invalid("format check disagrees with independently probed artifact")
            if checks.get("file_size",{}).get("measured")!=observed["bytes"]:
                raise Invalid("file-size check disagrees with actual artifact byte count")
            if "sha256" in report.get("input_evidence",{}) and not report["input_evidence"].get("source_sha256"):
                raise Invalid("missing source digest")
        if a.visual:
            visual_path=Path(a.visual).absolute(); no_links(visual_path)
            if not visual_path.is_file() or visual_path.parent==out: raise Invalid("visual review must be a separate existing file")
            review=read_json(visual_path)
            if not artifact: raise Invalid("cannot review without a measured artifact")
            if review.get("artifact_sha256")!=artifact.get("sha256"): raise Invalid("visual review is bound to a different output file")
            previews=report.get("rendering",{}).get("previews",[])
            preview_hashes={}
            for rel in previews:
                path=out/rel; no_links(path)
                if not path.is_file(): raise Invalid("rendered preview missing: "+rel)
                preview_hashes[rel]=sha256(path)
            if review.get("preview_sha256s")!=preview_hashes: raise Invalid("visual review preview hashes do not match current previews")
            panels=review.get("panels")
            if not isinstance(panels,list) or not panels: raise Invalid("visual review requires nonempty panel-by-panel records")
            for i,panel in enumerate(panels):
                if not isinstance(panel,dict) or panel.get("reviewed") is not True or panel.get("complete") is not True:
                    raise Invalid("panel "+str(i)+" is not explicitly reviewed and complete")
                if not all(k in panel for k in ("panel","text","edge_clearance","clipping","overlap")):
                    raise Invalid("panel review requires panel/text/edge_clearance/clipping/overlap fields")
                if any(panel[k] not in ("pass","none","clear","no") for k in ("text","edge_clearance","clipping","overlap")):
                    raise Invalid("panel "+str(i)+" has a failed or ambiguous visual finding")
            report["visual_review"]={"status":"human-reviewed","pass":True,"review_file":Path(a.visual).name,
                "artifact_sha256":artifact["sha256"],"preview_sha256s":preview_hashes,"panel_count":len(panels),"reviewed_at":review.get("reviewed_at")}
            report["checks"]["manual_visual_review"]=check("every final-size panel reviewed against exact artifact and preview hashes",{"panel_count":len(panels),"artifact_sha256":artifact["sha256"],"preview_sha256s":preview_hashes},True,"reviewer-provided human checklist cross-checked against current files; not machine-vision proof")
        for name,item in checks.items():
            if name in ("artifact_file",):
                item["measured"]={"file_name":artifact["file_name"],"bytes":artifact["bytes"],"sha256":artifact["sha256"]}
                item["pass"]=True
            if name=="result_contract" and a.contract and a.result_map:
                pass
        contract={}; schema=None; bindings=None
        if a.contract:
            cp=Path(a.contract).absolute(); no_links(cp)
            if not cp.is_file() or cp.parent==out: raise Invalid("contract must be outside output directory")
            contract=read_json(cp)
            from contract_adapter import find_schema
            schema=find_schema(contract)
        if a.result_map:
            mp=Path(a.result_map).absolute(); no_links(mp)
            if not mp.is_file() or mp.parent==out: raise Invalid("result map must be outside output directory")
            bindings=read_json(mp)
        summarize(report)
        if schema is not None and bindings is not None:
            from contract_adapter import apply_bindings, validate_schema
            evidence={"source_executed":checks.get("source_execution",{}).get("pass") is True,
                      "file_exported":bool(artifact),
                      "checks_pass":all(x.get("pass") is True for k,x in checks.items() if k!="result_contract"),
                      "contract_valid":True,"outputs":[artifact] if artifact else [],"all_pass":report["all_pass"],"failed_checks":report["failed_checks"]}
            try:
                mapped=apply_bindings(bindings,contract,report,evidence,schema); validate_schema(mapped,schema)
                report["checks"]["result_contract"]=check("real contract schema; every required field explicitly bound",{"validated":True,"fields":sorted(mapped)},True,"explicit evidence bindings and supported schema validation")
                report["contract"]={**report.get("contract",{}),"status":"verified","schema_fields":sorted(schema.get("properties",{}))}
                result=mapped
            except Exception as exc:
                report["checks"]["result_contract"]=check("real contract schema","invalid",False,"explicit evidence-bound runtime adapter",str(exc)[:500])
                if result.get("schema")!="local_result_v1": result={"schema":"local_result_v1","parse_status":"ok","case_status":"partial","contract_status":"failed","missing_information":["Official result mapping failed: "+str(exc)[:400]]}
        else:
            why="official output_contract was not supplied" if not a.contract else "schema not discovered or result-map not provided"
            report["checks"]["result_contract"]=check("actual output_contract fields","not validated",False,"no invented schema",why,"not-assessable")
            report["contract"]={**report.get("contract",{}),"status":"not-provided" if not a.contract else "not-validated"}
        summarize(report)
        if isinstance(result,dict) and result.get("schema")=="local_result_v1":
            result.update({"case_status":"completed" if report["all_pass"] else "partial","contract_status":"verified" if report["checks"]["result_contract"]["pass"] else report.get("contract",{}).get("status","not-provided"),
                "outputs":[artifact] if artifact else [],"verification":{"status":"complete" if report["all_pass"] else "partial","all_pass":report["all_pass"],"failed_checks":report["failed_checks"]}})
        if isinstance(result,dict) and result.get("verification") is not None and isinstance(result["verification"],dict):
            result["verification"].update({"all_pass":report["all_pass"],"failed_checks":report["failed_checks"]})
        write_json(out/"preflight.json",report); write_json(out/"result.json",result)
        print(json.dumps({"artifact":artifact.get("file_name") if artifact else None,"all_pass":report["all_pass"],"failed_checks":report["failed_checks"],"visual_review":report.get("visual_review",{}).get("status")},ensure_ascii=False))
        return 0 if report["all_pass"] else 2
    except Exception as exc:
        print(json.dumps({"error":type(exc).__name__+": "+str(exc)[:600]},ensure_ascii=False),file=sys.stderr)
        return 2

if __name__=="__main__": raise SystemExit(main())
