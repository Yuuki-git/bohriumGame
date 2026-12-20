#!/usr/bin/env python3
"""Export trusted Python matplotlib make_figure() and report measured artifacts."""
import argparse, ast, importlib.util, json, os, re, subprocess, sys, tempfile
from pathlib import Path
if __package__ in (None, ""): sys.path.insert(0, str(Path(__file__).resolve().parent))
from artwork_common import Invalid, check, no_links, normalize, read_json, safe_name, sha256, summarize, within, write_json
from file_probe import ProbeError, inspect as probe_file

VERSION="1.0.0"
BLOCK_MODULES={"os","sys","subprocess","socket","ssl","urllib","http","requests","httpx","aiohttp","ftplib","ctypes","multiprocessing","threading","importlib","builtins","pickle","shelve","webbrowser","shutil","tempfile","pathlib"}
BLOCK_CALLS={"eval","exec","compile","__import__","system","popen","spawn","fork","remove","unlink","rmtree","write_text","write_bytes","chmod","chown"}

def audit_source(path):
    raw=path.read_bytes()
    if len(raw)>2_000_000: raise Invalid("source exceeds 2 MB")
    try: tree=ast.parse(raw.decode("utf-8-sig"),filename=path.name)
    except (UnicodeDecodeError,SyntaxError) as e: raise Invalid("source must be valid UTF-8 Python: "+str(e))
    funcs=[n for n in tree.body if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef)) and n.name=="make_figure"]
    if len(funcs)!=1 or isinstance(funcs[0],ast.AsyncFunctionDef): raise Invalid("source must define exactly one synchronous make_figure()")
    fn=funcs[0]
    if fn.args.args or fn.args.posonlyargs or fn.args.kwonlyargs or fn.args.vararg or fn.args.kwarg: raise Invalid("make_figure() must take no arguments")
    for node in tree.body:
        if not isinstance(node,(ast.Import,ast.ImportFrom,ast.FunctionDef,ast.AsyncFunctionDef,ast.ClassDef,ast.Assign,ast.AnnAssign,ast.Expr,ast.If)):
            raise Invalid("top-level executable construct refused: "+type(node).__name__)
        if isinstance(node,ast.Expr) and not isinstance(node.value,ast.Constant):
            # Permit benign matplotlib configuration calls (e.g. matplotlib.use('Agg'), plt.rcParams.update(...)).
            allowed_expr=False
            if isinstance(node.value,ast.Call):
                fn_node=node.value.func
                if isinstance(fn_node,ast.Attribute) and fn_node.attr in {"use","update","filterwarnings","seed","rc","set_theme","style"}:
                    allowed_expr=True
            if not allowed_expr:
                raise Invalid("top-level expressions refused")
        if isinstance(node,(ast.Assign,ast.AnnAssign)) and getattr(node,"value",None) is not None:
            # Allow literal and safe arithmetic/numpy/matplotlib constant expressions; dangerous calls/imports are checked below.
            pass
    imports=[]
    for node in ast.walk(tree):
        if isinstance(node,(ast.Import,ast.ImportFrom)):
            names=[a.name.split('.')[0] for a in node.names] if isinstance(node,ast.Import) else [str(node.module or '').split('.')[0]]
            blocked=set(names)&BLOCK_MODULES
            if blocked: raise Invalid("restricted import(s): "+", ".join(sorted(blocked)))
            imports.extend(names)
        if isinstance(node,ast.Call):
            name=node.func.id if isinstance(node.func,ast.Name) else node.func.attr if isinstance(node.func,ast.Attribute) else ""
            if name in BLOCK_CALLS: raise Invalid("restricted call: "+name)
            if name=="open" and len(node.args)>1 and isinstance(node.args[1],ast.Constant) and isinstance(node.args[1].value,str) and any(c in node.args[1].value for c in "wax+"):
                raise Invalid("opening files for write refused")
    return {"sha256":sha256(path),"bytes":len(raw),"make_figure_line":fn.lineno,"imports":sorted(set(imports))}

def _write_partial(out,report,result):
    summarize(report)
    try:
        write_json(out/"preflight.json",report)
        write_json(out/"result.json",result)
    except Exception: pass

def _run_worker(source,target,spec):
    with tempfile.TemporaryDirectory(prefix="artwork-export-") as tmp:
        tmp=Path(tmp); spec_path=tmp/"spec.json"
        spec_path.write_text(json.dumps(spec,ensure_ascii=False),encoding="utf-8")
        worker=Path(__file__).with_name("export_worker.py").resolve()
        env={k:v for k,v in os.environ.items() if k.upper() in ("PATH","SYSTEMROOT","WINDIR","TEMP","TMP")}
        env.update({"MPLCONFIGDIR":str(tmp/"mplconfig"),"MPLBACKEND":"Agg","PYTHONDONTWRITEBYTECODE":"1","PYTHONNOUSERSITE":"1","HOME":str(tmp),"USERPROFILE":str(tmp)})
        proc=subprocess.run([sys.executable,"-I","-B",str(worker),str(source),str(target),str(spec_path)],cwd=tmp,env=env,capture_output=True,text=True,encoding="utf-8",errors="replace",timeout=120)
        lines=[x for x in proc.stdout.splitlines() if x.strip()]
        try: data=json.loads(lines[-1]) if lines else {}
        except json.JSONDecodeError: data={}
        if proc.returncode or not data.get("ok"):
            raise Invalid("worker failed: "+str(data.get("error_type","WorkerError"))+" "+str(data.get("error","no structured result")))
        return data

def _render_pdf(path,qa,stem):
    import fitz
    doc=fitz.open(str(path))
    if doc.page_count!=1: raise Invalid("expected exactly one PDF page")
    page=doc[0]; preview=qa/(stem+"-page-1.png")
    page.get_pixmap(matrix=fitz.Matrix(1,1),alpha=False).save(str(preview))
    return doc,page,preview

def _binding(schema,bindings,contract,report,evidence):
    if bindings is None: return None
    from contract_adapter import apply_bindings, validate_schema
    result=apply_bindings(bindings,contract,report,evidence,schema)
    if schema is None: raise Invalid("result map supplied but no result schema found in real contract")
    validate_schema(result,schema)
    return result

def measure(path,spec,worker,report):
    import math, shutil
    from PIL import Image
    probe=probe_file(path); report["file_probe"]=probe
    size=path.stat().st_size; report["artifact"]={"file_name":path.name,"bytes":size,"sha256":sha256(path),"format":probe["format"]}
    def add(name,required,measured,passed,method,reason=None,status=None):
        report["checks"][name]=check(required,measured,passed,method,reason,status)
    add("format",spec["format"],probe["format"],probe["format"]==spec["format"],"file signature and structural probe")
    ext={"TIFF":(".tif",".tiff"),"PDF":(".pdf",),"EPS":(".eps",)}[spec["format"]]
    add("extension",ext,path.suffix.lower() in ext,path.suffix.lower() in ext,"output basename extension")
    lim=spec["file_size"]
    add("file_size",lim,size,lim.get("min_bytes",0)<=size<=lim.get("max_bytes",float("inf")),"actual filesystem byte length")
    qa=path.parent/".qa"; qa.mkdir()
    render={"performed":False,"pages":0,"previews":[],"review_status":"not-assessed"}
    dims=None; dpi=None; colors=None; compression=None; alpha=None; fonts=[]; line=None
    if spec["format"]=="TIFF":
        with Image.open(path) as im:
            im.load(); pixels=list(im.size); mode=im.mode; tags=im.tag_v2
            def rat(v): return float(v[0])/float(v[1]) if isinstance(v,tuple) else float(v)
            xr,yr,unit=tags.get(282),tags.get(283),tags.get(296)
            dx=rat(xr) if xr is not None else None; dy=rat(yr) if yr is not None else None
            fact=25.4 if unit==2 else 10.0 if unit==3 else None
            dims={"width_mm":pixels[0]*fact/dx if fact and dx else None,"height_mm":pixels[1]*fact/dy if fact and dy else None,"pixel_width":pixels[0],"pixel_height":pixels[1]}
            dpi={"x":dx,"y":dy,"resolution_unit":unit,"pixel_width":pixels[0],"pixel_height":pixels[1]}
            cmap={1:"none",2:"ccitt",3:"group3",4:"group4",5:"lzw",6:"jpeg",7:"jpeg",8:"deflate",32946:"deflate",32773:"packbits",34925:"lzma"}
            compression=cmap.get(tags.get(259),"unknown")
            alpha_ext=im.getchannel("A").getextrema() if "A" in im.getbands() else None
            alpha={"alpha_channel":"A" in im.getbands(),"alpha_extrema":alpha_ext,"has_nonopaque_pixels":bool(alpha_ext and alpha_ext[0]<255)}
            preview=qa/(path.stem+"-page-1.png"); im.save(preview,format="PNG")
            render={"performed":True,"renderer":"Pillow","pages":1,"previews":[".qa/"+preview.name],"preview_sha256":sha256(preview),"review_status":"not-assessed"}
        tol=max(.5,spec["dpi"]*.001)
        add("deep_read_and_render",True,{"readable":True,"rendered":True,"pixel_size":pixels,"mode":mode},True,"Pillow opened, loaded every TIFF pixel and encoded actual preview")
        dp=dims["width_mm"] is not None and dims["height_mm"] is not None and abs(dims["width_mm"]-spec["width_mm"])<=max(.05,12.7/spec["dpi"]) and abs(dims["height_mm"]-spec["height_mm"])<=max(.05,12.7/spec["dpi"])
        add("dimensions",{"width_mm":spec["width_mm"],"height_mm":spec["height_mm"]},dims,dp,"TIFF decoded pixel dimensions and resolution tags")
        add("resolution_dpi",spec["dpi"],dpi,dx is not None and dy is not None and unit==2 and abs(dx-spec["dpi"])<=tol and abs(dy-spec["dpi"])<=tol,"actual TIFF IFD X/YResolution and ResolutionUnit tags")
        colors={"sample_mode":mode,"bits_per_sample":tags.get(258),"samples_per_pixel":tags.get(277)}
        add("color_mode",spec["color_mode"],colors,mode==spec["color_mode"],"Pillow decoded actual sample mode")
        add("compression",spec["compression"],compression,spec["compression"] is None or compression==spec["compression"],"TIFF Compression IFD tag 259")
        if spec["transparency"] is None: treq="unconstrained"; tp=True
        elif spec["transparency"]=="preserve": treq="non-opaque alpha retained"; tp=alpha["has_nonopaque_pixels"]
        else: treq="no non-opaque pixels"; tp=not alpha["has_nonopaque_pixels"]
        add("transparency",treq,alpha,tp,"Pillow decoded alpha channel and values")
        linevals=worker["linewidths_after"]; line={"minimum_matplotlib_artist_linewidth_pt":min(linevals) if linevals else None,"artist_count":len(linevals),"effective_min_raster_stroke_px":min(linevals)*spec["dpi"]/72 if linevals else None}
        lp=spec["min_linewidth_pt"] is None or (linevals and min(linevals)+1e-8>=spec["min_linewidth_pt"])
        add("line_width_pt",spec["min_linewidth_pt"],line,lp,"Matplotlib artist stroke widths rendered into this exact raster at target DPI; TIFF stores no vector strokes")
        embed=worker["embedded_images"]; ip=all(min(x["effective_dpi_x"],x["effective_dpi_y"])+1e-6>=spec["min_image_dpi"] for x in embed)
        add("embedded_image_resolution",spec["min_image_dpi"],embed,ip,"source image pixel samples / final Agg placement; no interpolation")
        add("font_embedding",spec["font"].get("embedded"),{"status":"not applicable: TIFF glyphs are raster pixels"},spec["font"].get("embedded") is not True,"Pillow decoded raster; TIFF does not contain font programs",None if spec["font"].get("embedded") is not True else "TIFF cannot embed font programs","not-assessable" if spec["font"].get("embedded") is True else None)
        fontok=(spec["font"].get("family") is None or spec["font"]["family"].casefold() in {x.casefold() for x in worker["font_families"]})
        add("font_family",spec["font"].get("family"),{"resolved_families":worker["font_families"]},fontok,"Matplotlib font manager resolved the source artists used for the rendered raster")
        if "min_size_pt" in spec["font"]:
            add("font_min_size_pt",spec["font"]["min_size_pt"],"not measurable after rasterization",False,"TIFF contains glyph pixels, not font-size metadata",status="not-assessable")
    elif spec["format"]=="PDF":
        import fitz
        doc,page,preview=_render_pdf(path,qa,path.stem)
        dims={"width_mm":page.rect.width*25.4/72,"height_mm":page.rect.height*25.4/72,"page_size_pt":[page.rect.width,page.rect.height]}
        render={"performed":True,"renderer":"PyMuPDF "+fitz.VersionBind,"pages":doc.page_count,"previews":[".qa/"+preview.name],"preview_sha256":sha256(preview),"review_status":"not-assessed"}
        add("deep_read_and_render",True,{"readable":True,"rendered":True,"pages":doc.page_count,"preview_sha256":sha256(preview)},True,"PyMuPDF reopened actual PDF, decoded content and rendered page")
        add("dimensions",{"width_mm":spec["width_mm"],"height_mm":spec["height_mm"]},dims,doc.page_count==1 and abs(dims["width_mm"]-spec["width_mm"])<.05 and abs(dims["height_mm"]-spec["height_mm"])<.05,"PDF page MediaBox parsed from actual file")
        images=[]
        for item in page.get_images(full=True):
            for rect in page.get_image_rects(item[0]):
                if rect.width and rect.height: images.append({"pixel_width":item[2],"pixel_height":item[3],"effective_dpi_x":item[2]*72/rect.width,"effective_dpi_y":item[3]*72/rect.height})
        add("resolution_dpi",spec["min_image_dpi"],{"vector_content":"resolution-independent","embedded_image_placements":images},all(min(x["effective_dpi_x"],x["effective_dpi_y"])>=spec["min_image_dpi"] for x in images),"PDF embedded images measured via actual page transforms; vector content is scale-independent")
        resources={"DeviceRGB":0,"DeviceGray":0,"DeviceCMYK":0,"rgb_ops":0,"gray_ops":0,"cmyk_ops":0}; filters=0
        pats={"DeviceRGB":r"/DeviceRGB\b","DeviceGray":r"/DeviceGray\b","DeviceCMYK":r"/DeviceCMYK\b",
              "rgb_ops":r"(?<![\w.])[-+]?(?:\d*\.\d+|\d+)(?:\s+[-+]?(?:\d*\.\d+|\d+)){2}\s+(?:RG|rg)\b",
              "gray_ops":r"(?<![\w.])[-+]?(?:\d*\.\d+|\d+)\s+(?:G|g)\b",
              "cmyk_ops":r"(?<![\w.])[-+]?(?:\d*\.\d+|\d+)(?:\s+[-+]?(?:\d*\.\d+|\d+)){3}\s+(?:K|k)\b"}
        for xref in range(1,doc.xref_length()):
            try:
                obj=doc.xref_object(xref,compressed=False); stream=doc.xref_stream(xref)
                raw=obj+"\n"+(stream or b"").decode("latin1","ignore")
                for key,pat in pats.items(): resources[key]+=len(re.findall(pat,raw))
                if any(x in obj for x in ("/FlateDecode","/LZWDecode","/DCTDecode","/JPXDecode","/CCITTFaxDecode")): filters+=1
            except Exception: pass
        colors=resources
        if spec["color_mode"]=="RGB": colorpass=not colors["DeviceCMYK"] and not colors["cmyk_ops"]
        elif spec["color_mode"]=="L": colorpass=not any(colors[k] for k in ("DeviceRGB","rgb_ops","DeviceCMYK","cmyk_ops"))
        else: colorpass=False
        add("color_mode",spec["color_mode"],colors,colorpass,"parsed PDF resource dictionaries/content streams; not an ICC proof")
        compression={"compressed_stream_objects":filters,"image_placements":images}
        cp=spec["compression"] is None or (spec["compression"]=="deflate" and filters>0) or (spec["compression"]=="none" and filters==0)
        add("compression",spec["compression"],compression,cp,"actual PDF indirect-object filters and image placements")
        fonts=[]
        for item in page.get_fonts(full=True):
            try:
                base,ext,typ,data=doc.extract_font(item[0])
                fonts.append({"basefont":item[3],"subtype":item[2],"encoding":item[4],"embedded_program_bytes":len(data or b""),"embedded":bool(data)})
            except Exception: fonts.append({"basefont":item[3],"subtype":item[2],"embedded_program_bytes":0,"embedded":False})
        fre=spec["font"]; names={re.sub(r"^[A-Z]{6}\+","",x["basefont"]).casefold() for x in fonts}; expected=fre.get("family")
        fok=expected is None or expected.casefold() in names or (expected.casefold() in {x.casefold() for x in worker["font_families"]} and any(expected.casefold() in n for n in names))
        eok=fre.get("embedded") is None or bool(fonts) and all(x["embedded"] for x in fonts)==fre["embedded"]
        tok=fre.get("font_type") is None or (all((fre.get("font_type")==42 and "Type3" not in x["subtype"]) or (fre.get("font_type")==3 and "Type3" in x["subtype"]) for x in fonts) if fonts else False)
        add("font_family",expected,{"resolved_families":worker["font_families"],"pdf_font_resources":fonts},fok,"Matplotlib font resolution and PDF resource names")
        add("font_embedding",fre.get("embedded"),fonts,eok,"PyMuPDF extract_font returned program bytes from actual PDF")
        add("font_type",fre.get("font_type"),[x["subtype"] for x in fonts],tok,"PDF Font resource subtype")
        alpha_info={"nonopaque_graphics_state_objects":0,"transparency_groups_or_soft_masks":0}
        for xref in range(1,doc.xref_length()):
            obj=doc.xref_object(xref,compressed=False)
            if re.search(r"/(?:ca|CA)\s+(?:0(?:\.\d+)?|\.\d+)(?:\s|/|>>)",obj): alpha_info["nonopaque_graphics_state_objects"]+=1
            if "/SMask" in obj or "/Transparency" in obj: alpha_info["transparency_groups_or_soft_masks"]+=1
        alpha_info["has_transparency"]=any(alpha_info.values())
        if spec["transparency"] is None: treq="unconstrained"; tp=True
        elif spec["transparency"]=="preserve": treq="transparency objects retained"; tp=alpha_info["has_transparency"]
        else: treq="no parsed transparency resources"; tp=not alpha_info["has_transparency"]
        add("transparency",treq,alpha_info,tp,"PDF ExtGState alpha, soft masks and transparency resources")
        widths=[float(d["width"]) for d in page.get_drawings() if d.get("width") is not None and d.get("items")]
        line={"minimum_pdf_path_width_pt":min(widths) if widths else None,"stroked_path_count":len(widths)}
        lp=spec["min_linewidth_pt"] is None or bool(widths) and min(widths)+1e-5>=spec["min_linewidth_pt"]
        add("line_width_pt",spec["min_linewidth_pt"],line,lp,"PyMuPDF parsed stroke widths from actual vector paths")
        if "min_size_pt" in fre:
            sizes=[s.get("size",0) for b in page.get_text("dict")["blocks"] for l in b.get("lines",[]) for s in l.get("spans",[])]
            add("font_min_size_pt",fre["min_size_pt"],{"minimum_extracted_text_span_pt":min(sizes) if sizes else None},bool(sizes) and min(sizes)>=fre["min_size_pt"],"Actual PDF text-layer span sizes")
        doc.close()
    else:
        import shutil
        raw=path.read_bytes()[:min(size,2_000_000)].decode("latin1","replace"); bb=probe["bounding_box_points"]
        dims={"width_mm":(bb[2]-bb[0])*25.4/72,"height_mm":(bb[3]-bb[1])*25.4/72,"bounding_box_points":bb}
        dp=abs(dims["width_mm"]-spec["width_mm"])<.2 and abs(dims["height_mm"]-spec["height_mm"])<.2
        add("dimensions",{"width_mm":spec["width_mm"],"height_mm":spec["height_mm"]},dims,dp,"EPS BoundingBox points converted to physical dimensions")
        interpreter=shutil.which("gswin64c") or shutil.which("gs")
        add("deep_read_and_render",True,{"structural_read":True,"rendered":False,"interpreter_available":bool(interpreter)},False,"EPS DSC structure only; no PostScript render was run","Rendered readability is unverified","not-assessable")
        images=worker["embedded_images"]
        add("resolution_dpi",spec["min_image_dpi"],{"vector_content":"resolution-independent","embedded_images":images},all(min(x["effective_dpi_x"],x["effective_dpi_y"])>=spec["min_image_dpi"] for x in images),"source image pixels divided by final Agg placement; no interpolation")
        colors={"rgbcolor_commands":len(re.findall(r"setrgbcolor\b",raw)),"cmykcolor_commands":len(re.findall(r"setcmykcolor\b",raw)),"setgray_commands":len(re.findall(r"setgray\b",raw))}
        cp=(spec["color_mode"]=="RGB" and not colors["cmykcolor_commands"]) or (spec["color_mode"]=="L" and not colors["rgbcolor_commands"] and not colors["cmykcolor_commands"])
        add("color_mode",spec["color_mode"],colors,cp,"PostScript color operators in actual EPS; not an ICC proof")
        compression={"document_stream_compression":"ASCII PostScript"}
        add("compression",spec["compression"],compression,spec["compression"] in (None,"none"),"EPS document syntax")
        fre=spec["font"]; family=worker["font_families"]
        fok=fre.get("family") is None or fre["family"].casefold() in {x.casefold() for x in family}
        add("font_family",fre.get("family"),family,fok,"Matplotlib resolved font family; EPS engine interpretation not inspected")
        add("font_embedding",fre.get("embedded"),"not-assessable; no PostScript font parser",fre.get("embedded") is not True,"No interpreter inspected EPS font resources",status="not-assessable" if fre.get("embedded") is True else None)
        widths=[float(x) for x in re.findall(r"(?<![\w.])([-+]?(?:\d*\.\d+|\d+))\s+setlinewidth\b",raw)]
        line={"minimum_eps_setlinewidth_pt":min(widths) if widths else None,"stroke_width_command_count":len(widths)}
        lp=spec["min_linewidth_pt"] is None or bool(widths) and min(widths)+1e-5>=spec["min_linewidth_pt"]
        add("line_width_pt",spec["min_linewidth_pt"],line,lp,"Actual EPS setlinewidth operators")
        alpha={"alpha_operators_present":bool(re.search(r"(?:setopacityalpha|setalpha)\b",raw)),"eps_supports_alpha":False}
        if spec["transparency"] is None: treq="unconstrained"; tp=True
        elif spec["transparency"] in ("flatten","opaque"): treq="opaque EPS"; tp=not alpha["alpha_operators_present"]
        else: treq="preserved transparency"; tp=False
        add("transparency",treq,alpha,tp,"EPS does not encode alpha transparency")
        if "min_size_pt" in fre:
            add("font_min_size_pt",fre["min_size_pt"],"not-assessable: EPS text metrics unavailable",False,"No PostScript interpreter/text parser",status="not-assessable")
    add("source_glyph_warnings",[],worker["glyph_warnings"],not worker["glyph_warnings"],"warnings captured from actual matplotlib execution")
    outside=sum(1 for item in worker["text_bounds"] if not item["within_canvas"])
    add("canvas_text_bounds","visible text fits canvas",{"visible_text_count":len(worker["text_bounds"]),"outside_count":outside},outside==0,"Agg renderer text bboxes vs final canvas; not overlap or glyph clipping test")
    report["rendering"]=render
    report["measurement"]={"dimensions":dims,"resolution":dpi,"color":colors,"compression":compression,"transparency":alpha,"fonts":fonts,"line_width":line}
    return probe


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("requirements"); p.add_argument("plot_script"); p.add_argument("output_dir")
    p.add_argument("--contract"); p.add_argument("--result-map")
    args=p.parse_args(); out=Path(args.output_dir).absolute(); source=Path(args.plot_script).absolute(); reqpath=Path(args.requirements).absolute()
    report={"schema_version":"preflight-v1","all_pass":False,"checks":{},"failed_checks":[],"artifact":None,"visual_review":{"status":"not-assessed","pass":False}}
    result={"schema":"local_result_v1","parse_status":"partial","case_status":"blocked","contract_status":"not-provided","verification":{"status":"partial"},"missing_information":[]}
    can_write=False
    try:
        for path in (out,source,reqpath): no_links(path)
        if not source.is_file() or not reqpath.is_file(): raise Invalid("requirements and plotting source must be existing files")
        out.mkdir(parents=True,exist_ok=True)
        if not out.is_dir(): raise Invalid("output_dir must be a directory")
        no_links(out)
        if any((out/n).exists() for n in ("preflight.json","result.json")) or (out/".qa").exists(): raise Invalid("refusing to overwrite existing preflight/result/.qa")
        if within(out,source.parent) or within(source,out) or within(out,reqpath.parent) or within(reqpath,out): raise Invalid("output dir must be separate from input source and requirements")
        spec=normalize(read_json(reqpath)); target=out/spec["file_name"]; no_links(target)
        if target.exists() or any((out/n).exists() for n in ("preflight.json","result.json")) or (out/".qa").exists(): raise Invalid("refusing to overwrite existing output/preflight/result/.qa")
        source_info=audit_source(source)
        report["input_evidence"]={"requirements_sha256":sha256(reqpath),"source_sha256":source_info["sha256"],"requirements_file":reqpath.name,"source_file":source.name,"source_bytes":source_info["bytes"],"source_audit":source_info}
        report["checks"]["requirements"]=check(None,{"status":"normalized","fields":sorted(spec)},True,"strict JSON parse, alias consistency, safety bounds and no unknown keys")
        report["checks"]["source_audit"]=check("make_figure() source",{"sha256":source_info["sha256"],"bytes":source_info["bytes"],"definition_line":source_info["make_figure_line"],"imports":source_info["imports"]},True,"UTF-8 AST, signature, top-level constructs and restricted imports/calls; this is not a sandbox or manual security guarantee")
        if args.contract:
            contract_path=Path(args.contract).absolute(); no_links(contract_path)
            if not contract_path.is_file() or within(out,contract_path.parent) or within(contract_path,out): raise Invalid("contract must be separate existing file")
            contract=read_json(contract_path); report["contract"]={"provided":True,"sha256":sha256(contract_path),"source_file":contract_path.name}
            result["contract_status"]="not-verified"
            from contract_adapter import find_schema
            schema=find_schema(contract)
        else:
            contract={}; schema=None; report["contract"]={"provided":False,"status":"not-provided","reason":"official output_contract schema was not supplied"}
            result["contract_status"]="not-provided"
        if args.result_map:
            map_path=Path(args.result_map).absolute(); no_links(map_path)
            if not map_path.is_file() or within(out,map_path.parent) or within(map_path,out): raise Invalid("result map must be a separate file")
            bindings=read_json(map_path)
            if not args.contract: raise Invalid("--result-map requires a real --contract schema")
        else: bindings=None
        if spec["icc_profile"]:
            profile=Path(spec["icc_profile"]).absolute(); no_links(profile)
            if not profile.is_file() or within(out,profile.parent) or within(profile,out): raise Invalid("ICC profile must be separate from output")
            profile_bytes=profile.read_bytes()
            if len(profile_bytes)>8_000_000: raise Invalid("ICC profile exceeds 8 MB")
        else: profile_bytes=None
        if spec["color_mode"]=="CMYK" and spec["format"]!="TIFF": raise Invalid("verified PDF/EPS CMYK vector output is unsupported")
        if spec["format"] in ("PDF","EPS") and spec["color_mode"] not in ("RGB","L"):
            raise Invalid("PDF/EPS color mode supports measured RGB or grayscale only")
        if spec["transparency"]=="preserve" and spec["format"]=="EPS": raise Invalid("EPS cannot preserve alpha transparency")
        if spec["font"].get("embedded") is True and spec["format"]=="TIFF": raise Invalid("raster TIFF cannot embed fonts")
        if spec["transparency"]=="preserve" and spec["format"]=="TIFF" and spec["color_mode"]!="RGBA": raise Invalid("preserved TIFF alpha requires RGBA mode")
        if spec["format"]=="PDF" and not importlib.util.find_spec("fitz"): raise Invalid("PDF read/render requires PyMuPDF; package missing")
        worker_spec={"format":spec["format"],"width_mm":spec["width_mm"],"height_mm":spec["height_mm"],"dpi":spec["dpi"],"layout":spec["layout"],
                     "font_family":spec["font"].get("family"),"min_linewidth_pt":spec["min_linewidth_pt"],"pdf_font_type":spec["font"].get("font_type",42),
                     "ps_font_type":spec["font"].get("font_type",42),"pdf_compression":0 if spec["compression"]=="none" else 6,
                     "transparency":spec["transparency"],"color_mode":spec["color_mode"],"background":spec["background"],
                     "tiff_compression":{"none":"raw","lzw":"tiff_lzw","deflate":"tiff_adobe_deflate","packbits":"packbits"}.get(spec["compression"],"raw"),
                     "icc_profile_path":str(profile) if profile_bytes else None,"icc_profile_bytes":profile_bytes.hex() if profile_bytes else None}
        report["checks"]["source_execution"]=check("one Figure from make_figure()","not started",False,"isolated subprocess pending","source execution not yet run","not-assessable")
        report["checks"]["artifact_file"]=check(spec["file_name"],"not created",False,"filesystem pending","export not yet run","not-assessable")
        report["checks"]["result_contract"]=check("real output_contract","not evaluated",False,"runtime schema pending","no complete runtime result was validated yet","not-assessable")
        can_write=True
        _write_partial(out,report,result)
        worker=_run_worker(source,target,worker_spec)
        if not target.is_file() or target.stat().st_size==0: raise Invalid("export did not create a nonempty file")
        report["checks"]["source_execution"]=check("make_figure() returns one matplotlib Figure",{"axes":worker["figure_axes"],"matplotlib":worker["matplotlib_version"],"source_sha256":source_info["sha256"]},True,"Python -I -B worker executed input make_figure() and returned Figure")
        report["checks"]["artifact_file"]=check(spec["file_name"],{"name":target.name,"bytes":target.stat().st_size,"sha256":sha256(target)},target.name==spec["file_name"],"filesystem stat and SHA-256 of exported file")
        probe=measure(target,spec,worker,report)
        report["artifact"].update({"file_name":target.name,"bytes":target.stat().st_size,"sha256":sha256(target),"format":probe["format"]})
        report["input_evidence"]["source_executed"]="make_figure() called once in a clean isolated Python subprocess"
        report["input_evidence"]["worker_version"]=VERSION
        report["checks"]["manual_visual_review"]=check("actual final-size preview opened and all panels reviewed","not recorded",False,"requires a hash-bound review record","No human visual review has been supplied","not-assessable")
        if schema is not None and bindings is not None:
            evidence={"source_executed":True,"file_exported":True,"checks_pass":all(x["pass"] for k,x in report["checks"].items() if k!="result_contract"),"contract_valid":True,
                      "outputs":[{"file_name":target.name,"format":spec["format"],"sha256":sha256(target),"bytes":target.stat().st_size}],"all_pass":False,"failed_checks":[]}
            try:
                mapped=_binding(schema,bindings,contract,report,evidence)
                report["checks"]["result_contract"]=check("real result schema and all required evidence-bound fields",{"validated":True,"fields":sorted(mapped)},True,"runtime JSON Schema subset; explicit source bindings; no unknown defaults")
                result=mapped; result_valid=True
            except (Invalid,ValueError,TypeError) as exc:
                report["checks"]["result_contract"]=check("real result schema","invalid",False,"runtime schema adapter",str(exc))
                result_valid=False
        else:
            result_valid=False
            why="official output_contract/schema was not supplied" if not args.contract else "result schema unavailable or explicit --result-map missing"
            report["checks"]["result_contract"]=check("all actual output_contract fields","not validated",False,"no invented result schema",why,"not-assessable")
        if not result_valid:
            contract_status="not-provided" if not args.contract else ("schema-not-found" if schema is None else "not-verified")
            why=("Official output_contract/result schema was not supplied; this local schema is not the platform contract." if not args.contract
                 else "The supplied output_contract could not be fully validated with an evidence-bound result mapping.")
            result={"schema":"local_result_v1","parse_status":"ok","case_status":"partial","contract_status":contract_status,
                    "outputs":[{"file_name":target.name,"format":spec["format"],"sha256":sha256(target),"bytes":target.stat().st_size}],
                    "verification":{"status":"partial","all_pass":False,"failed_checks":[]},"missing_information":[why]}
        report["visual_review"]={"status":"not-assessed","pass":False,"required_action":"Open each path in rendering.previews at final physical size and register panel review with verify_artwork.py"}
        summarize(report)
        if isinstance(result,dict) and result.get("schema")=="local_result_v1":
            result["verification"]["all_pass"]=report["all_pass"]
            result["verification"]["failed_checks"]=report["failed_checks"]
            result["verification"]["preflight_sha256"]=None
        result_path=out/"result.json"
        if isinstance(result,dict) and result.get("schema")=="local_result_v1":
            result["verification"]["preflight_sha256"]=sha256(out/"preflight.json") if (out/"preflight.json").exists() else None
        write_json(out/"preflight.json",report); write_json(result_path,result)
        print(json.dumps({"artifact":target.name,"all_pass":report["all_pass"],"failed_checks":report["failed_checks"],"preview_files":report["rendering"]["previews"]},ensure_ascii=False))
        return 0 if report["all_pass"] else 2
    except (Invalid,OSError,ValueError,TypeError,KeyError,subprocess.TimeoutExpired) as exc:
        reason=type(exc).__name__+": "+str(exc)
        report["fatal_error"]={"type":type(exc).__name__,"reason":reason[:800]}
        report["checks"]["execution"]=check("real export and measured output",None,False,"runtime","blocked: "+reason[:700],"blocked")
        result.setdefault("missing_information",[]).append(reason[:800]); result["case_status"]="blocked"
        result["verification"]={"status":"blocked","all_pass":False}
        if can_write: _write_partial(out,report,result)
        print(json.dumps({"error":reason[:800],"all_pass":False},ensure_ascii=False),file=sys.stderr)
        return 2
    except Exception as exc:
        reason=type(exc).__name__+": "+str(exc)
        report["fatal_error"]={"type":type(exc).__name__,"reason":reason[:800]}
        report["checks"]["execution"]=check("real export and measured output",None,False,"runtime","unexpected blocker: "+reason[:700],"blocked")
        result.setdefault("missing_information",[]).append(reason[:800]); result["case_status"]="blocked"
        result["verification"]={"status":"blocked","all_pass":False}
        if can_write: _write_partial(out,report,result)
        print(json.dumps({"error":reason[:800],"all_pass":False},ensure_ascii=False),file=sys.stderr)
        return 2

if __name__=="__main__": raise SystemExit(main())
