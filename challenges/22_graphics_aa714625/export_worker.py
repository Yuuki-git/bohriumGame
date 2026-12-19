"""Selected-backend-only Figure loader, renderer and Pillow TIFF writer."""
import contextlib, io, json, re, sys, warnings, importlib.util
from pathlib import Path

def main():
    source, output, spec_path = map(Path, sys.argv[1:4])
    spec = json.loads(spec_path.read_text(encoding="utf-8"))
    import matplotlib as mpl
    mpl.use("Agg", force=True)
    import matplotlib.pyplot as plt
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.figure import Figure
    from matplotlib import font_manager
    from matplotlib.ft2font import FT2Font
    from io import BytesIO
    mpl.rcParams.update({"pdf.fonttype": spec["pdf_font_type"], "ps.fonttype": spec["ps_font_type"],
                         "pdf.use14corefonts": False, "pdf.compression": spec["pdf_compression"],
                         "savefig.dpi": spec["dpi"], "figure.dpi": spec["dpi"]})
    ms = importlib.util.spec_from_file_location("provided_plot", str(source.resolve()))
    if ms is None or ms.loader is None: raise RuntimeError("cannot load source module")
    mod = importlib.util.module_from_spec(ms)
    with warnings.catch_warnings(record=True) as caught, contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        warnings.simplefilter("always")
        ms.loader.exec_module(mod)
        fn = getattr(mod, "make_figure", None)
        if not callable(fn): raise TypeError("source must define callable make_figure()")
        fig = fn()
        if not isinstance(fig, Figure): raise TypeError("make_figure() must return one matplotlib Figure")
        fig.set_size_inches(round(spec["width_mm"] / 25.4 * spec["dpi"]) / spec["dpi"], round(spec["height_mm"] / 25.4 * spec["dpi"]) / spec["dpi"], forward=True)
        if spec["layout"] == "constrained": fig.set_layout_engine("constrained")
        if spec["font_family"]:
            for text in fig.findobj(match=lambda a: hasattr(a, "set_fontfamily") and hasattr(a, "get_text")):
                text.set_fontfamily(spec["font_family"])
        initial, linewidth_after, seen = [], [], set()
        for artist in fig.findobj(match=lambda a: callable(getattr(a, "get_linewidth", None))):
            if id(artist) in seen: continue
            seen.add(id(artist))
            try:
                val = artist.get_linewidth()
                if isinstance(val, (list, tuple)):
                    vals = [float(v) for v in val]; initial.extend(vals)
                    vals2 = [max(v, spec["min_linewidth_pt"]) for v in vals] if spec["min_linewidth_pt"] else vals
                    if vals != vals2 and callable(getattr(artist, "set_linewidth", None)): artist.set_linewidth(vals2)
                    linewidth_after.extend(vals2)
                else:
                    val = float(val); initial.append(val)
                    new = max(val, spec["min_linewidth_pt"]) if spec["min_linewidth_pt"] else val
                    if new != val: artist.set_linewidth(new)
                    linewidth_after.append(new)
            except (TypeError, ValueError, RuntimeError): pass
        FigureCanvasAgg(fig); fig.set_dpi(spec["dpi"]); fig.canvas.draw()
        renderer = fig.canvas.get_renderer(); cw, ch = fig.canvas.get_width_height()
        text_bounds, families, fonts, glyphs = [], set(), [], []
        for text in fig.findobj(match=lambda a: hasattr(a, "get_fontproperties") and hasattr(a, "get_text")):
            if not text.get_visible(): continue
            try:
                bbox = text.get_window_extent(renderer); v = [float(bbox.x0), float(bbox.y0), float(bbox.x1), float(bbox.y1)]
                text_bounds.append({"within_canvas":v[0]>=-.5 and v[1]>=-.5 and v[2]<=cw+.5 and v[3]<=ch+.5})
                fp = text.get_fontproperties(); family = FT2Font(font_manager.findfont(fp, fallback_to_default=True)).family_name
                families.add(family); fonts.append({"family":family,"requested_family":fp.get_family()})
            except Exception: pass
        for warning in caught:
            m = re.search(r"Glyph\s+(\d+)", str(warning.message))
            if m: glyphs.append(int(m.group(1)))
            elif "glyph" in str(warning.message).lower(): glyphs.append(-1)
        images = []
        for image in fig.findobj(match=lambda a: hasattr(a, "get_array") and callable(getattr(a, "get_extent", None))):
            try:
                arr = image.get_array(); box = image.get_window_extent(renderer); shape = list(arr.shape)
                if len(shape)>=2 and box.width>0 and box.height>0:
                    images.append({"shape":shape,"effective_dpi_x":float(shape[1]*spec["dpi"]/box.width),"effective_dpi_y":float(shape[0]*spec["dpi"]/box.height)})
            except Exception: pass
        image_size = image_mode = alpha = None
        pillow_version = None
        if spec["format"] == "TIFF":
            from PIL import Image, ImageCms
            pillow_version = Image.__version__
            stream = BytesIO(); fig.savefig(stream, format="png", dpi=spec["dpi"], transparent=spec["transparency"]=="preserve"); stream.seek(0)
            with Image.open(stream) as im: rgba = im.convert("RGBA")
            if spec["transparency"] in ("flatten", "opaque") or spec["color_mode"]!="RGBA":
                bg=spec["background"]
                color=(255,255,255) if bg=="white" else (0,0,0) if bg=="black" else tuple(bytes.fromhex(bg[1:]))
                matte=Image.new("RGBA",rgba.size,color+(255,)); matte.alpha_composite(rgba); rgba=matte
            if spec["color_mode"]=="RGBA": final_image=rgba
            elif spec["color_mode"]=="RGB": final_image=rgba.convert("RGB")
            elif spec["color_mode"]=="L": final_image=rgba.convert("L")
            else:
                if spec.get("icc_profile_path"):
                    src=ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")); dst=ImageCms.getOpenProfile(spec["icc_profile_path"])
                    final_image=ImageCms.profileToProfile(rgba.convert("RGB"),src,dst,outputMode="CMYK")
                else: final_image=rgba.convert("CMYK")
            kwargs={"format":"TIFF","dpi":(spec["dpi"],spec["dpi"]),"compression":spec["tiff_compression"]}
            if spec.get("icc_profile_bytes"): kwargs["icc_profile"]=bytes.fromhex(spec["icc_profile_bytes"])
            final_image.save(str(output),**kwargs); image_size=list(final_image.size); image_mode=final_image.mode
            alpha=final_image.getchannel("A").getextrema() if "A" in final_image.getbands() else None
        else:
            trans=True if spec["transparency"]=="preserve" else False if spec["transparency"] in ("flatten","opaque") else None
            fig.savefig(str(output), format=spec["format"], dpi=spec["dpi"], bbox_inches=None, transparent=trans)
        return {"ok":True,"format":spec["format"],"canvas_px":list(fig.canvas.get_width_height()),"canvas_inches":[float(v) for v in fig.get_size_inches()],
                "dpi":float(fig.dpi),"font_families":sorted(families),"font_records":fonts,"text_bounds":text_bounds,"glyph_warnings":sorted(set(glyphs)),
                "linewidths_before":initial,"linewidths_after":linewidth_after,"embedded_images":images,"figure_image_size":image_size,"figure_image_mode":image_mode,
                "figure_alpha_extrema":alpha,"matplotlib_version":mpl.__version__,"pillow_version":pillow_version,"figure_axes":len(fig.axes),
                "visible_text_count":len(text_bounds),"figure_artists":len(fig.findobj())}

try:
    print(json.dumps(main(), ensure_ascii=False, allow_nan=False))
except BaseException as exc:
    message = re.sub(r"(?i)\b[A-Z]:\\[^\s]+", "<local path>", str(exc))
    message = re.sub(r"(?<!\w)/(?:[^/\s]+/)+[^/\s]+", "<local path>", message)
    print(json.dumps({"ok":False,"error_type":type(exc).__name__,"error":message[:600]},ensure_ascii=False))
    sys.exit(3)
