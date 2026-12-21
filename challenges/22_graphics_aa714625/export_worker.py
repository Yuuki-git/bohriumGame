"""Isolated matplotlib Figure loader, auto-remediator, renderer and exporter."""
import contextlib
import importlib.util
import io
import json
import re
import sys
import warnings
from io import BytesIO
from pathlib import Path

sys.dont_write_bytecode = True


def _bg_rgb_float(bg):
    if bg == "white":
        return (1.0, 1.0, 1.0)
    if bg == "black":
        return (0.0, 0.0, 0.0)
    b = bytes.fromhex(bg[1:])
    return (b[0] / 255.0, b[1] / 255.0, b[2] / 255.0)


def _is_none_color(c):
    if c is None:
        return True
    if isinstance(c, str) and c.strip().lower() in ("none", ""):
        return True
    if hasattr(c, "__len__") and len(c) == 0:
        return True
    return False


def _flatten_single_color(c, bg_rgb, extra_alpha, mcolors):
    if _is_none_color(c):
        return c
    r, g, b, a = mcolors.to_rgba(c)
    if extra_alpha is not None:
        a = a * float(extra_alpha)
    if a <= 0.0:
        return "none"
    if a >= 1.0:
        return (r, g, b, 1.0)
    return (
        a * r + (1.0 - a) * bg_rgb[0],
        a * g + (1.0 - a) * bg_rgb[1],
        a * b + (1.0 - a) * bg_rgb[2],
        1.0,
    )


def _to_gray_single_color(c, mcolors):
    if _is_none_color(c):
        return c
    r, g, b, a = mcolors.to_rgba(c)
    y = 0.299 * r + 0.587 * g + 0.114 * b
    return (y, y, y, a)


def _flatten_figure_alpha(fig, bg_rgb, mcolors):
    import numpy as np
    from matplotlib.collections import Collection
    from matplotlib.lines import Line2D
    from matplotlib.patches import Patch
    from matplotlib.text import Text

    for artist in fig.findobj():
        a_alpha = artist.get_alpha() if callable(getattr(artist, "get_alpha", None)) else None
        if isinstance(artist, Line2D):
            try:
                c = artist.get_color()
                mfc = artist.get_markerfacecolor()
                mec = artist.get_markeredgecolor()
                if a_alpha is not None:
                    artist.set_alpha(None)
                if not _is_none_color(c):
                    artist.set_color(_flatten_single_color(c, bg_rgb, a_alpha, mcolors))
                if not _is_none_color(mfc):
                    artist.set_markerfacecolor(_flatten_single_color(mfc, bg_rgb, a_alpha, mcolors))
                if not _is_none_color(mec):
                    artist.set_markeredgecolor(_flatten_single_color(mec, bg_rgb, a_alpha, mcolors))
            except Exception:
                pass
        elif isinstance(artist, Patch):
            try:
                fc = tuple(artist.get_facecolor())
                ec = tuple(artist.get_edgecolor())
                if a_alpha is not None:
                    artist.set_alpha(None)
                if fc[3] <= 0:
                    artist.set_facecolor("none")
                else:
                    artist.set_facecolor(_flatten_single_color(fc, bg_rgb, None, mcolors))
                if ec[3] <= 0:
                    artist.set_edgecolor("none")
                else:
                    artist.set_edgecolor(_flatten_single_color(ec, bg_rgb, None, mcolors))
            except Exception:
                pass
        elif isinstance(artist, Collection):
            try:
                fcs = np.array(artist.get_facecolors(), copy=True)
                ecs = np.array(artist.get_edgecolors(), copy=True)
                if a_alpha is not None:
                    artist.set_alpha(None)
                if len(fcs) > 0:
                    if np.all(fcs[:, 3] <= 0):
                        artist.set_facecolors("none")
                    else:
                        new_fcs = []
                        for fc in fcs:
                            flat = _flatten_single_color(tuple(fc), bg_rgb, None, mcolors)
                            new_fcs.append((0.0, 0.0, 0.0, 0.0) if flat == "none" else flat)
                        artist.set_facecolors(np.array(new_fcs))
                if len(ecs) > 0:
                    if np.all(ecs[:, 3] <= 0):
                        artist.set_edgecolors("none")
                    else:
                        new_ecs = []
                        for ec in ecs:
                            flat = _flatten_single_color(tuple(ec), bg_rgb, None, mcolors)
                            new_ecs.append((0.0, 0.0, 0.0, 0.0) if flat == "none" else flat)
                        artist.set_edgecolors(np.array(new_ecs))
            except Exception:
                pass
        elif isinstance(artist, Text):
            try:
                c = artist.get_color()
                if a_alpha is not None:
                    artist.set_alpha(None)
                if not _is_none_color(c):
                    artist.set_color(_flatten_single_color(c, bg_rgb, a_alpha, mcolors))
                bp = artist.get_bbox_patch()
                if bp is not None:
                    fc = tuple(bp.get_facecolor())
                    ec = tuple(bp.get_edgecolor())
                    if bp.get_alpha() is not None:
                        bp.set_alpha(None)
                    if fc[3] <= 0:
                        bp.set_facecolor("none")
                    else:
                        bp.set_facecolor(_flatten_single_color(fc, bg_rgb, None, mcolors))
                    if ec[3] <= 0:
                        bp.set_edgecolor("none")
                    else:
                        bp.set_edgecolor(_flatten_single_color(ec, bg_rgb, None, mcolors))
            except Exception:
                pass
        else:
            if a_alpha is not None and float(a_alpha) < 1.0:
                try:
                    artist.set_alpha(1.0)
                except Exception:
                    pass


def _convert_figure_grayscale(fig, mcolors):
    import numpy as np
    from matplotlib.collections import Collection
    from matplotlib.image import AxesImage
    from matplotlib.lines import Line2D
    from matplotlib.patches import Patch
    from matplotlib.text import Text

    for artist in fig.findobj():
        if isinstance(artist, Line2D):
            for getter, setter in (
                ("get_color", "set_color"),
                ("get_markerfacecolor", "set_markerfacecolor"),
                ("get_markeredgecolor", "set_markeredgecolor"),
            ):
                try:
                    c = getattr(artist, getter)()
                    if not _is_none_color(c):
                        getattr(artist, setter)(_to_gray_single_color(c, mcolors))
                except Exception:
                    pass
        elif isinstance(artist, Patch):
            try:
                fc = artist.get_facecolor()
                ec = artist.get_edgecolor()
                if not _is_none_color(fc) and fc[3] > 0:
                    artist.set_facecolor(_to_gray_single_color(fc, mcolors))
                if not _is_none_color(ec) and ec[3] > 0:
                    artist.set_edgecolor(_to_gray_single_color(ec, mcolors))
            except Exception:
                pass
        elif isinstance(artist, Collection):
            try:
                fcs = artist.get_facecolors()
                if len(fcs) > 0:
                    artist.set_facecolors(np.array([_to_gray_single_color(tuple(fc), mcolors) for fc in fcs]))
                ecs = artist.get_edgecolors()
                if len(ecs) > 0:
                    artist.set_edgecolors(np.array([_to_gray_single_color(tuple(ec), mcolors) for ec in ecs]))
            except Exception:
                pass
        elif isinstance(artist, Text):
            try:
                c = artist.get_color()
                if not _is_none_color(c):
                    artist.set_color(_to_gray_single_color(c, mcolors))
            except Exception:
                pass
        elif isinstance(artist, AxesImage):
            try:
                artist.set_cmap("gray")
            except Exception:
                pass


def _pick_target_font(requested_families, font_manager, FT2Font):
    if not requested_families:
        return None
    installed = {f.name.casefold(): f.name for f in font_manager.fontManager.ttflist}
    generics = {"sans-serif", "serif", "monospace", "cursive", "fantasy"}
    for fam in requested_families:
        low = fam.strip().casefold()
        if low in generics:
            return low
        if low in installed:
            return installed[low]
    # Try matplotlib lookup on first family (even if it resolves via alias like Helvetica -> Nimbus Sans / DejaVu Sans)
    return requested_families[0]


def _measure_text_bounds(fig, renderer, cw, ch):
    bounds = []
    for text in fig.findobj(match=lambda a: hasattr(a, "get_fontproperties") and hasattr(a, "get_text")):
        if not text.get_visible() or not str(text.get_text()).strip():
            continue
        try:
            bbox = text.get_window_extent(renderer)
            if bbox.width <= 0 and bbox.height <= 0:
                continue
            v = [float(bbox.x0), float(bbox.y0), float(bbox.x1), float(bbox.y1)]
            bounds.append({
                "text": str(text.get_text())[:40],
                "bbox": v,
                "within_canvas": v[0] >= -0.5 and v[1] >= -0.5 and v[2] <= cw + 0.5 and v[3] <= ch + 0.5,
            })
        except Exception:
            pass
    return bounds


def _remediate_edge_clipping(fig, dpi, layout_mode):
    from matplotlib.backends.backend_agg import FigureCanvasAgg

    FigureCanvasAgg(fig)
    fig.set_dpi(dpi)
    if layout_mode == "constrained":
        try:
            fig.set_layout_engine("constrained")
        except Exception:
            pass
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    cw, ch = fig.canvas.get_width_height()
    bounds = _measure_text_bounds(fig, renderer, cw, ch)
    if layout_mode == "preserve" or all(b["within_canvas"] for b in bounds):
        return renderer, cw, ch, bounds

    # Attempt 1: constrained layout (preserves exact figure size_inches!)
    try:
        if fig.get_layout_engine() is None:
            fig.set_layout_engine("constrained")
            fig.canvas.draw()
            renderer = fig.canvas.get_renderer()
            cw, ch = fig.canvas.get_width_height()
            bounds = _measure_text_bounds(fig, renderer, cw, ch)
            if all(b["within_canvas"] for b in bounds):
                return renderer, cw, ch, bounds
    except Exception:
        pass

    # Attempt 2: iterative subplot margin adjustment keeping exact figure size_inches
    if fig.axes:
        try:
            fig.set_layout_engine(None)
            left = fig.subplotpars.left
            right = fig.subplotpars.right
            bottom = fig.subplotpars.bottom
            top = fig.subplotpars.top
            for _ in range(5):
                fig.canvas.draw()
                renderer = fig.canvas.get_renderer()
                cw, ch = fig.canvas.get_width_height()
                bounds = _measure_text_bounds(fig, renderer, cw, ch)
                if all(b["within_canvas"] for b in bounds):
                    return renderer, cw, ch, bounds
                over_l = max((0.0 - b["bbox"][0] for b in bounds), default=0.0) / max(1.0, cw)
                over_r = max((b["bbox"][2] - cw for b in bounds), default=0.0) / max(1.0, cw)
                over_b = max((0.0 - b["bbox"][1] for b in bounds), default=0.0) / max(1.0, ch)
                over_t = max((b["bbox"][3] - ch for b in bounds), default=0.0) / max(1.0, ch)
                changed = False
                if over_l > 0:
                    nl = min(right - 0.15, left + over_l + 0.02)
                    if nl > left + 1e-4:
                        left = nl
                        changed = True
                if over_r > 0:
                    nr = max(left + 0.15, right - over_r - 0.02)
                    if nr < right - 1e-4:
                        right = nr
                        changed = True
                if over_b > 0:
                    nb = min(top - 0.15, bottom + over_b + 0.02)
                    if nb > bottom + 1e-4:
                        bottom = nb
                        changed = True
                if over_t > 0:
                    nt = max(bottom + 0.15, top - over_t - 0.02)
                    if nt < top - 1e-4:
                        top = nt
                        changed = True
                if not changed:
                    break
                fig.subplots_adjust(left=left, right=right, bottom=bottom, top=top)
        except Exception:
            pass

    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    cw, ch = fig.canvas.get_width_height()
    bounds = _measure_text_bounds(fig, renderer, cw, ch)
    return renderer, cw, ch, bounds


def main():
    source, output, spec_path = map(Path, sys.argv[1:4])
    spec = json.loads(spec_path.read_text(encoding="utf-8"))
    import matplotlib as mpl
    mpl.use("Agg", force=True)
    from matplotlib import colors as mcolors
    from matplotlib import font_manager
    from matplotlib.figure import Figure
    from matplotlib.ft2font import FT2Font

    target_font = _pick_target_font(spec.get("font_families") or ([spec["font_family"]] if spec.get("font_family") else []),
                                    font_manager, FT2Font)
    rc_updates = {
        "pdf.fonttype": spec["pdf_font_type"],
        "ps.fonttype": spec["ps_font_type"],
        "pdf.use14corefonts": False,
        "pdf.compression": spec["pdf_compression"],
        "savefig.dpi": spec["dpi"],
        "figure.dpi": spec["dpi"],
    }
    if target_font:
        rc_updates["font.family"] = target_font
    if spec.get("min_linewidth_pt"):
        mlw = float(spec["min_linewidth_pt"])
        for rk in ("lines.linewidth", "axes.linewidth", "xtick.major.width", "ytick.major.width",
                   "xtick.minor.width", "ytick.minor.width", "grid.linewidth", "patch.linewidth"):
            if mpl.rcParams.get(rk, mlw) < mlw:
                rc_updates[rk] = mlw
    mpl.rcParams.update(rc_updates)

    ms = importlib.util.spec_from_file_location("provided_plot", str(source.resolve()))
    if ms is None or ms.loader is None:
        raise RuntimeError("cannot load source module")
    mod = importlib.util.module_from_spec(ms)

    with warnings.catch_warnings(record=True) as caught, \
            contextlib.redirect_stdout(io.StringIO()), \
            contextlib.redirect_stderr(io.StringIO()):
        warnings.simplefilter("always")
        ms.loader.exec_module(mod)
        fn = getattr(mod, "make_figure", None)
        if not callable(fn):
            raise TypeError("source must define callable make_figure()")
        fig = fn()
        if not isinstance(fig, Figure):
            raise TypeError("make_figure() must return one matplotlib Figure")

        # 1. Exact physical size
        if spec.get("width_mm") is not None and spec.get("height_mm") is not None:
            if spec["format"] == "TIFF":
                w_in = round(spec["width_mm"] / 25.4 * spec["dpi"]) / spec["dpi"]
                h_in = round(spec["height_mm"] / 25.4 * spec["dpi"]) / spec["dpi"]
            else:
                w_in = spec["width_mm"] / 25.4
                h_in = spec["height_mm"] / 25.4
            fig.set_size_inches(w_in, h_in, forward=True)

        # 2. Font family & minimum font size remediation
        min_font_pt = spec.get("min_font_size_pt")
        for text in fig.findobj(match=lambda a: hasattr(a, "set_fontfamily") and hasattr(a, "get_text")):
            if target_font:
                text.set_fontfamily(target_font)
            if min_font_pt is not None and hasattr(text, "get_fontsize") and hasattr(text, "set_fontsize"):
                try:
                    if float(text.get_fontsize()) < float(min_font_pt):
                        text.set_fontsize(float(min_font_pt))
                except Exception:
                    pass

        # 3. Minimum line width floor remediation (only on positive/stroked artists)
        min_lw = spec.get("min_linewidth_pt")
        initial, linewidth_after, seen = [], [], set()
        candidates = list(fig.findobj(match=lambda a: callable(getattr(a, "get_linewidth", None)) or callable(getattr(a, "get_linewidths", None))))
        for ax in fig.axes:
            candidates.extend(ax.xaxis.get_ticklines())
            candidates.extend(ax.yaxis.get_ticklines())
            candidates.extend(ax.xaxis.get_gridlines())
            candidates.extend(ax.yaxis.get_gridlines())
            candidates.extend(ax.spines.values())
        for artist in candidates:
            if id(artist) in seen:
                continue
            seen.add(id(artist))
            try:
                if callable(getattr(artist, "get_linewidths", None)) and callable(getattr(artist, "set_linewidths", None)):
                    vals = [float(v) for v in artist.get_linewidths()]
                    pos = [v for v in vals if v > 0]
                    initial.extend(pos)
                    if min_lw:
                        vals2 = [max(v, min_lw) if v > 0 else v for v in vals]
                        if vals != vals2:
                            artist.set_linewidths(vals2)
                        linewidth_after.extend([v for v in vals2 if v > 0])
                    else:
                        linewidth_after.extend(pos)
                elif callable(getattr(artist, "get_linewidth", None)):
                    val = artist.get_linewidth()
                    if isinstance(val, (list, tuple)):
                        vals = [float(v) for v in val]
                        pos = [v for v in vals if v > 0]
                        initial.extend(pos)
                        if min_lw:
                            vals2 = [max(v, min_lw) if v > 0 else v for v in vals]
                            if vals != vals2 and callable(getattr(artist, "set_linewidth", None)):
                                artist.set_linewidth(vals2)
                            linewidth_after.extend([v for v in vals2 if v > 0])
                        else:
                            linewidth_after.extend(pos)
                    else:
                        v = float(val)
                        if v > 0:
                            initial.append(v)
                            new = max(v, min_lw) if min_lw else v
                            if new != v and callable(getattr(artist, "set_linewidth", None)):
                                artist.set_linewidth(new)
                            linewidth_after.append(new)
            except (TypeError, ValueError, RuntimeError):
                pass

        # 4. Transparency flattening (for flatten/opaque or EPS)
        bg_rgb = _bg_rgb_float(spec.get("background", "white"))
        if spec.get("transparency") in ("flatten", "opaque") or (spec["format"] == "EPS" and spec.get("transparency") != "preserve"):
            _flatten_figure_alpha(fig, bg_rgb, mcolors)

        # 5. Grayscale remediation for vector PDF/EPS
        if spec["format"] in ("PDF", "EPS") and spec["color_mode"] == "L":
            _convert_figure_grayscale(fig, mcolors)

        # 6. Draw & remediate edge clipping preserving exact physical figure size
        renderer, cw, ch, text_bounds = _remediate_edge_clipping(fig, spec["dpi"], spec.get("layout", "auto"))

        families, fonts, text_font_sizes, glyphs = set(), [], [], []
        for text in fig.findobj(match=lambda a: hasattr(a, "get_fontproperties") and hasattr(a, "get_text")):
            if not text.get_visible() or not str(text.get_text()).strip():
                continue
            try:
                fp = text.get_fontproperties()
                family = FT2Font(font_manager.findfont(fp, fallback_to_default=True)).family_name
                families.add(family)
                fs = float(text.get_fontsize())
                text_font_sizes.append(fs)
                fonts.append({"family": family, "requested_family": fp.get_family(), "size_pt": fs})
            except Exception:
                pass
        for warning in caught:
            m = re.search(r"Glyph\s+(\d+)", str(warning.message))
            if m:
                glyphs.append(int(m.group(1)))
            elif "glyph" in str(warning.message).lower():
                glyphs.append(-1)

        images = []
        for image in fig.findobj(match=lambda a: hasattr(a, "get_array") and callable(getattr(a, "get_extent", None))):
            try:
                arr = image.get_array()
                box = image.get_window_extent(renderer)
                shape = list(arr.shape)
                if len(shape) >= 2 and box.width > 0 and box.height > 0:
                    images.append({
                        "shape": shape,
                        "effective_dpi_x": float(shape[1] * spec["dpi"] / box.width),
                        "effective_dpi_y": float(shape[0] * spec["dpi"] / box.height),
                    })
            except Exception:
                pass

        image_size = image_mode = alpha = pillow_version = None
        if spec["format"] == "TIFF":
            from PIL import Image, ImageCms
            pillow_version = Image.__version__
            stream = BytesIO()
            fig.savefig(stream, format="png", dpi=spec["dpi"], transparent=(spec.get("transparency") == "preserve"))
            stream.seek(0)
            with Image.open(stream) as im:
                rgba = im.convert("RGBA")
            if spec.get("transparency") in ("flatten", "opaque") or spec["color_mode"] != "RGBA":
                bg = spec.get("background", "white")
                color = (255, 255, 255) if bg == "white" else (0, 0, 0) if bg == "black" else tuple(bytes.fromhex(bg[1:]))
                matte = Image.new("RGBA", rgba.size, color + (255,))
                matte.alpha_composite(rgba)
                rgba = matte
            if spec["color_mode"] == "RGBA":
                final_image = rgba
            elif spec["color_mode"] == "RGB":
                final_image = rgba.convert("RGB")
            elif spec["color_mode"] == "L":
                final_image = rgba.convert("L")
            else:
                if spec.get("icc_profile_path"):
                    src = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB"))
                    dst = ImageCms.getOpenProfile(spec["icc_profile_path"])
                    final_image = ImageCms.profileToProfile(rgba.convert("RGB"), src, dst, outputMode="CMYK")
                else:
                    final_image = rgba.convert("CMYK")
            kwargs = {
                "format": "TIFF",
                "dpi": (spec["dpi"], spec["dpi"]),
                "compression": spec["tiff_compression"],
            }
            if spec.get("icc_profile_bytes"):
                kwargs["icc_profile"] = bytes.fromhex(spec["icc_profile_bytes"])
            final_image.save(str(output), **kwargs)
            image_size = list(final_image.size)
            image_mode = final_image.mode
            alpha = final_image.getchannel("A").getextrema() if "A" in final_image.getbands() else None
        else:
            trans = True if spec.get("transparency") == "preserve" else (False if spec.get("transparency") in ("flatten", "opaque") else None)
            fig.savefig(str(output), format=spec["format"].lower(), dpi=spec["dpi"], bbox_inches=None, transparent=trans)

        return {
            "ok": True,
            "format": spec["format"],
            "canvas_px": [int(cw), int(ch)],
            "canvas_inches": [float(v) for v in fig.get_size_inches()],
            "dpi": float(fig.dpi),
            "font_families": sorted(families),
            "font_records": fonts,
            "text_font_sizes": text_font_sizes,
            "text_bounds": [{"within_canvas": b["within_canvas"]} for b in text_bounds],
            "glyph_warnings": sorted(set(glyphs)),
            "linewidths_before": initial,
            "linewidths_after": linewidth_after,
            "embedded_images": images,
            "figure_image_size": image_size,
            "figure_image_mode": image_mode,
            "figure_alpha_extrema": alpha,
            "matplotlib_version": mpl.__version__,
            "pillow_version": pillow_version,
            "figure_axes": len(fig.axes),
            "visible_text_count": len(text_bounds),
            "figure_artists": len(fig.findobj()),
        }


try:
    print(json.dumps(main(), ensure_ascii=False, allow_nan=False))
except BaseException as exc:
    message = re.sub(r"(?i)\b[A-Z]:\\[^\s]+", "<local path>", str(exc))
    message = re.sub(r"(?<!\w)/(?:[^/\s]+/)+[^/\s]+", "<local path>", message)
    print(json.dumps({"ok": False, "error_type": type(exc).__name__, "error": message[:600]}, ensure_ascii=False))
    sys.exit(3)
