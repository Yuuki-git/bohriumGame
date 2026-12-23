"""Matplotlib figure loader, technical remediator, text-to-outline exporter, and TIFF/PDF/EPS writer."""
from __future__ import annotations

import contextlib
import importlib.util
import io
import math
import sys
import warnings
from io import BytesIO
from pathlib import Path

sys.dont_write_bytecode = True


def _bg_rgb_float(bg):
    if bg == "white" or not bg:
        return (1.0, 1.0, 1.0)
    if bg == "black":
        return (0.0, 0.0, 0.0)
    if isinstance(bg, str) and len(bg) == 7 and bg.startswith("#"):
        b = bytes.fromhex(bg[1:])
        return (b[0] / 255.0, b[1] / 255.0, b[2] / 255.0)
    return (1.0, 1.0, 1.0)


def _is_none_color(c):
    if c is None:
        return True
    if isinstance(c, str) and c.strip().lower() in ("none", ""):
        return True
    if hasattr(c, "__len__") and len(c) == 0:
        return True
    return False


def _flatten_rgba(c, bg_rgb, extra_alpha, mcolors):
    if _is_none_color(c):
        return "none"
    r, g, b, a = mcolors.to_rgba(c)
    if extra_alpha is not None:
        a = a * float(extra_alpha)
    if a <= 1e-6:
        return "none"
    if a >= 1.0 - 1e-6:
        return (float(r), float(g), float(b), 1.0)
    return (
        float(a * r + (1.0 - a) * bg_rgb[0]),
        float(a * g + (1.0 - a) * bg_rgb[1]),
        float(a * b + (1.0 - a) * bg_rgb[2]),
        1.0,
    )


def _flatten_cmap(cmap, alpha_mult, bg_rgb, mcolors):
    import numpy as np

    a_mult = 1.0 if alpha_mult is None else float(alpha_mult)
    lut = cmap(np.linspace(0.0, 1.0, 256))
    a = np.clip(lut[:, 3:4] * a_mult, 0.0, 1.0)
    bg = np.array(bg_rgb, dtype=float).reshape(1, 3)
    rgb = a * lut[:, :3] + (1.0 - a) * bg
    out = np.concatenate([np.clip(rgb, 0.0, 1.0), np.ones((256, 1), dtype=float)], axis=1)
    new_cmap = mcolors.ListedColormap(out, name=(getattr(cmap, "name", "cmap") + "_opaque"))
    for kind, setter in (("get_bad", "set_bad"), ("get_under", "set_under"), ("get_over", "set_over")):
        try:
            col = getattr(cmap, kind)()
            flat = _flatten_rgba(col, bg_rgb, a_mult, mcolors)
            if flat == "none":
                flat = (bg_rgb[0], bg_rgb[1], bg_rgb[2], 1.0)
            getattr(new_cmap, setter)(flat)
        except Exception:
            pass
    return new_cmap


def _to_gray_rgba(c, mcolors):
    if _is_none_color(c):
        return "none"
    r, g, b, a = mcolors.to_rgba(c)
    if a <= 1e-6:
        return "none"
    y = 0.299 * r + 0.587 * g + 0.114 * b
    return (float(y), float(y), float(y), float(a))


def _flatten_figure_transparency(fig, bg_rgb, mcolors):
    """Composite all semi-transparent artists against bg_rgb into opaque RGB vectors/images."""
    import numpy as np
    from matplotlib.collections import Collection
    from matplotlib.image import AxesImage
    from matplotlib.lines import Line2D
    from matplotlib.patches import Patch
    from matplotlib.text import Annotation, Text

    # Ensure figure background is opaque white
    try:
        fig.patch.set_alpha(None)
        fig.patch.set_facecolor((bg_rgb[0], bg_rgb[1], bg_rgb[2], 1.0))
        fig.patch.set_edgecolor("none")
    except Exception:
        pass

    # Collect all artists including Annotation arrow patches and Legend frames
    artists = list(fig.findobj())
    extra = []
    for a in artists:
        if isinstance(a, Annotation) and getattr(a, "arrow_patch", None) is not None:
            extra.append(a.arrow_patch)
        if hasattr(a, "get_bbox_patch") and callable(a.get_bbox_patch):
            bp = a.get_bbox_patch()
            if bp is not None:
                extra.append(bp)
        if hasattr(a, "get_frame") and callable(a.get_frame):
            try:
                fr = a.get_frame()
                if fr is not None:
                    extra.append(fr)
            except Exception:
                pass
    seen = set()
    all_artists = []
    for a in artists + extra:
        if id(a) not in seen:
            seen.add(id(a))
            all_artists.append(a)

    # First pass: figure out which AxesImage/ScalarMappable have alpha so colorbars stay matched
    for artist in all_artists:
        if artist is fig.patch:
            continue
        a_alpha = artist.get_alpha() if callable(getattr(artist, "get_alpha", None)) else None
        if isinstance(a_alpha, (list, tuple, np.ndarray)):
            try:
                a_alpha_scalar = float(np.mean(a_alpha))
            except Exception:
                a_alpha_scalar = None
        else:
            a_alpha_scalar = float(a_alpha) if a_alpha is not None else None

        if isinstance(artist, AxesImage):
            try:
                arr = artist.get_array()
                if arr is None:
                    artist.set_alpha(None)
                    continue
                arr_np = np.asarray(arr)
                is_direct_rgb_or_rgba = arr_np.ndim == 3 and arr_np.shape[2] in (3, 4)
                if is_direct_rgb_or_rgba:
                    arr_f = arr_np.astype(float)
                    if np.issubdtype(arr_np.dtype, np.integer) or arr_f.max() > 1.0:
                        arr_f = arr_f / 255.0
                    rgb = arr_f[..., :3]
                    if arr_np.shape[2] == 4:
                        alpha_arr = arr_f[..., 3:4]
                    else:
                        alpha_arr = np.ones(arr_np.shape[:2] + (1,), dtype=float)
                    if a_alpha is not None:
                        if np.ndim(a_alpha) == 2:
                            alpha_arr = alpha_arr * np.asarray(a_alpha, dtype=float)[..., None]
                        else:
                            alpha_arr = alpha_arr * float(a_alpha)
                    bg = np.array(bg_rgb, dtype=float).reshape(1, 1, 3)
                    flat_rgb = np.clip(alpha_arr * rgb + (1.0 - alpha_arr) * bg, 0.0, 1.0)
                    artist.set_alpha(None)
                    artist.set_data(flat_rgb)
                else:
                    # Colormapped scalar image: flatten colormap LUT + bad/under/over and clear alpha
                    cmap = artist.get_cmap()
                    has_cmap_alpha = bool(np.any(cmap(np.linspace(0, 1, 256))[:, 3] < 0.9999))
                    has_bad_alpha = False
                    try:
                        has_bad_alpha = float(cmap.get_bad()[3]) < 0.9999
                    except Exception:
                        pass
                    if (a_alpha_scalar is not None and a_alpha_scalar < 0.9999) or has_cmap_alpha or has_bad_alpha:
                        new_cmap = _flatten_cmap(cmap, a_alpha_scalar, bg_rgb, mcolors)
                        artist.set_alpha(None)
                        artist.set_cmap(new_cmap)
                    elif a_alpha is not None:
                        artist.set_alpha(None)
            except Exception:
                try:
                    artist.set_alpha(None)
                except Exception:
                    pass

        elif isinstance(artist, Line2D):
            try:
                c = artist.get_color()
                mfc = artist.get_markerfacecolor()
                mec = artist.get_markeredgecolor()
                if a_alpha is not None:
                    artist.set_alpha(None)
                if not _is_none_color(c):
                    artist.set_color(_flatten_rgba(c, bg_rgb, a_alpha_scalar, mcolors))
                if not _is_none_color(mfc):
                    artist.set_markerfacecolor(_flatten_rgba(mfc, bg_rgb, a_alpha_scalar, mcolors))
                if not _is_none_color(mec):
                    artist.set_markeredgecolor(_flatten_rgba(mec, bg_rgb, a_alpha_scalar, mcolors))
            except Exception:
                pass

        elif isinstance(artist, Patch):
            try:
                # Note: get_facecolor()/get_edgecolor() already incorporate patch alpha in matplotlib!
                fc = tuple(artist.get_facecolor())
                ec = tuple(artist.get_edgecolor())
                if a_alpha is not None:
                    artist.set_alpha(None)
                if len(fc) >= 4 and fc[3] <= 1e-6:
                    artist.set_facecolor("none")
                else:
                    artist.set_facecolor(_flatten_rgba(fc, bg_rgb, None, mcolors))
                if len(ec) >= 4 and ec[3] <= 1e-6:
                    artist.set_edgecolor("none")
                else:
                    artist.set_edgecolor(_flatten_rgba(ec, bg_rgb, None, mcolors))
            except Exception:
                pass

        elif isinstance(artist, Collection):
            try:
                # If colormapped (e.g., QuadMesh / colorbar solids / colormapped scatter), flatten cmap too!
                arr = artist.get_array() if callable(getattr(artist, "get_array", None)) else None
                if arr is not None and len(np.atleast_1d(arr)) > 0 and callable(getattr(artist, "get_cmap", None)):
                    cmap = artist.get_cmap()
                    if cmap is not None:
                        has_cmap_alpha = bool(np.any(cmap(np.linspace(0, 1, 256))[:, 3] < 0.9999))
                        if (a_alpha_scalar is not None and a_alpha_scalar < 0.9999) or has_cmap_alpha:
                            new_cmap = _flatten_cmap(cmap, a_alpha_scalar, bg_rgb, mcolors)
                            artist.set_alpha(None)
                            artist.set_cmap(new_cmap)
                            a_alpha = None
                            a_alpha_scalar = None

                fcs = np.array(artist.get_facecolors(), copy=True)
                ecs = np.array(artist.get_edgecolors(), copy=True)
                if a_alpha is not None:
                    artist.set_alpha(None)

                if len(fcs) > 0:
                    if np.all(fcs[:, 3] <= 1e-6):
                        artist.set_facecolors("none")
                    else:
                        new_fcs = []
                        for fc in fcs:
                            flat = _flatten_rgba(tuple(fc), bg_rgb, None, mcolors)
                            if flat == "none":
                                new_fcs.append((bg_rgb[0], bg_rgb[1], bg_rgb[2], 1.0))
                            else:
                                new_fcs.append(flat)
                        artist.set_facecolors(np.array(new_fcs, dtype=float))

                if len(ecs) > 0:
                    if np.all(ecs[:, 3] <= 1e-6):
                        artist.set_edgecolors("none")
                    else:
                        new_ecs = []
                        for ec in ecs:
                            flat = _flatten_rgba(tuple(ec), bg_rgb, None, mcolors)
                            if flat == "none":
                                new_ecs.append((bg_rgb[0], bg_rgb[1], bg_rgb[2], 1.0))
                            else:
                                new_ecs.append(flat)
                        artist.set_edgecolors(np.array(new_ecs, dtype=float))
            except Exception:
                pass

        elif isinstance(artist, Text):
            try:
                c = artist.get_color()
                if a_alpha is not None:
                    artist.set_alpha(None)
                if not _is_none_color(c):
                    artist.set_color(_flatten_rgba(c, bg_rgb, a_alpha_scalar, mcolors))
            except Exception:
                pass

        else:
            if a_alpha is not None:
                try:
                    artist.set_alpha(None)
                except Exception:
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
                        getattr(artist, setter)(_to_gray_rgba(c, mcolors))
                except Exception:
                    pass
        elif isinstance(artist, Patch):
            try:
                fc = artist.get_facecolor()
                ec = artist.get_edgecolor()
                if not _is_none_color(fc) and fc[3] > 1e-6:
                    artist.set_facecolor(_to_gray_rgba(fc, mcolors))
                if not _is_none_color(ec) and ec[3] > 1e-6:
                    artist.set_edgecolor(_to_gray_rgba(ec, mcolors))
            except Exception:
                pass
        elif isinstance(artist, Collection):
            try:
                fcs = artist.get_facecolors()
                if len(fcs) > 0 and not np.all(fcs[:, 3] <= 1e-6):
                    artist.set_facecolors(np.array([_to_gray_rgba(tuple(fc), mcolors) for fc in fcs]))
                ecs = artist.get_edgecolors()
                if len(ecs) > 0 and not np.all(ecs[:, 3] <= 1e-6):
                    artist.set_edgecolors(np.array([_to_gray_rgba(tuple(ec), mcolors) for ec in ecs]))
            except Exception:
                pass
        elif isinstance(artist, Text):
            try:
                c = artist.get_color()
                if not _is_none_color(c):
                    artist.set_color(_to_gray_rgba(c, mcolors))
            except Exception:
                pass
        elif isinstance(artist, AxesImage):
            try:
                artist.set_cmap("gray")
            except Exception:
                pass


def _enforce_min_linewidth(fig, min_lw, mpl):
    """Raise every visible stroked line/tick/spine/edge/arrow/hatch to >= min_lw + safety margin."""
    import numpy as np
    from matplotlib.collections import Collection
    from matplotlib.lines import Line2D
    from matplotlib.patches import Patch
    from matplotlib.text import Annotation

    if not min_lw or min_lw <= 0:
        return

    # Small margin prevents IEEE-754 float32 truncation (e.g. 0.7 -> 0.699999988) in PDF/PyMuPDF
    floor_lw = round(float(min_lw) + 0.005, 4)

    for rk in (
        "lines.linewidth",
        "lines.markeredgewidth",
        "axes.linewidth",
        "xtick.major.width",
        "ytick.major.width",
        "xtick.minor.width",
        "ytick.minor.width",
        "grid.linewidth",
        "patch.linewidth",
        "hatch.linewidth",
    ):
        try:
            if float(mpl.rcParams.get(rk, floor_lw)) < floor_lw:
                mpl.rcParams[rk] = floor_lw
        except Exception:
            pass

    # Persist tick widths via tick_params so Matplotlib won't reset them during savefig()
    for ax in fig.axes:
        for axis_obj, axis_name in ((ax.xaxis, "x"), (ax.yaxis, "y")):
            for which, kw_attr in (("major", "_major_tick_kw"), ("minor", "_minor_tick_kw")):
                try:
                    kw = getattr(axis_obj, kw_attr, {})
                    cur_w = kw.get("width")
                    if cur_w is None:
                        default_k = f"{axis_name}tick.{which}.width"
                        cur_w = float(mpl.rcParams.get(default_k, floor_lw))
                    if float(cur_w) < floor_lw:
                        ax.tick_params(axis=axis_name, which=which, width=floor_lw)
                except Exception:
                    pass

    candidates = list(fig.findobj())
    for ax in fig.axes:
        candidates.extend(ax.xaxis.get_ticklines())
        candidates.extend(ax.yaxis.get_ticklines())
        candidates.extend(ax.xaxis.get_gridlines())
        candidates.extend(ax.yaxis.get_gridlines())
        candidates.extend(ax.spines.values())
        for leg in [ax.get_legend()]:
            if leg is not None:
                candidates.append(leg.get_frame())
                candidates.extend(leg.get_lines())
                candidates.extend(leg.get_patches())
    for leg in getattr(fig, "legends", []):
        candidates.append(leg.get_frame())
        candidates.extend(leg.get_lines())
        candidates.extend(leg.get_patches())
    for a in list(candidates):
        if isinstance(a, Annotation) and getattr(a, "arrow_patch", None) is not None:
            candidates.append(a.arrow_patch)
        if hasattr(a, "get_bbox_patch") and callable(a.get_bbox_patch):
            bp = a.get_bbox_patch()
            if bp is not None:
                candidates.append(bp)

    seen = set()
    for artist in candidates:
        if id(artist) in seen:
            continue
        seen.add(id(artist))
        if artist is fig.patch:
            continue
        try:
            if isinstance(artist, Line2D):
                # Main line stroke
                ls = artist.get_linestyle()
                lw = float(artist.get_linewidth())
                if ls not in ("none", "None", "", " ") and lw > 0 and lw < floor_lw:
                    artist.set_linewidth(floor_lw)
                # Marker / tick / errorbar-cap edge stroke
                mk = artist.get_marker()
                mec = artist.get_markeredgecolor()
                mew = float(artist.get_markeredgewidth())
                if mk not in (None, "", "None", "none", " ") and not _is_none_color(mec) and mew > 0 and mew < floor_lw:
                    artist.set_markeredgewidth(floor_lw)
            elif isinstance(artist, Patch):
                ec = artist.get_edgecolor()
                has_edge = (not _is_none_color(ec)) and (len(ec) < 4 or float(ec[3]) > 1e-6)
                lw = float(artist.get_linewidth())
                if has_edge and lw > 0:
                    if lw < floor_lw:
                        artist.set_linewidth(floor_lw)
                elif not has_edge or lw <= 0:
                    # Ensure truly unstroked patches don't emit hairline strokes
                    artist.set_edgecolor("none")
                    artist.set_linewidth(0.0)
            elif isinstance(artist, Collection):
                ecs = np.asarray(artist.get_edgecolors())
                has_edge = len(ecs) > 0 and bool(np.any(ecs[:, 3] > 1e-6))
                lws = [float(v) for v in artist.get_linewidths()]
                if has_edge and any(v > 0 for v in lws):
                    new_lws = [max(v, floor_lw) if v > 0 else v for v in lws]
                    if new_lws != lws:
                        artist.set_linewidths(new_lws)
                elif not has_edge:
                    artist.set_edgecolors("none")
                    artist.set_linewidths([0.0])
            elif callable(getattr(artist, "get_linewidths", None)) and callable(getattr(artist, "set_linewidths", None)):
                vals = [float(v) for v in artist.get_linewidths()]
                new_vals = [max(v, floor_lw) if v > 0 else v for v in vals]
                if new_vals != vals:
                    artist.set_linewidths(new_vals)
            elif callable(getattr(artist, "get_linewidth", None)) and callable(getattr(artist, "set_linewidth", None)):
                val = artist.get_linewidth()
                if isinstance(val, (list, tuple)):
                    vals = [float(v) for v in val]
                    new_vals = [max(v, floor_lw) if v > 0 else v for v in vals]
                    if new_vals != vals:
                        artist.set_linewidth(new_vals)
                elif val is not None:
                    v = float(val)
                    if 0 < v < floor_lw:
                        artist.set_linewidth(floor_lw)
        except Exception:
            pass


def _prepare_embedded_images_for_vector(fig, mpl):
    """Ensure imshow/raster images resample cleanly to export DPI in PDF/EPS."""
    from matplotlib.image import AxesImage

    mpl.rcParams["image.composite_image"] = True
    mpl.rcParams["image.resample"] = True
    for im in fig.findobj(match=lambda a: isinstance(a, AxesImage)):
        try:
            interp = im.get_interpolation()
            if interp in (None, "none", "None"):
                im.set_interpolation("nearest")
            im.set_resample(True)
        except Exception:
            pass


def _scale_figure_fonts(fig, scale_factor, min_font_pt=None, target_family=None):
    """Scale text artists and axis tick label sizes cleanly while preserving hierarchy."""
    from matplotlib.text import Text

    floor_pt = float(min_font_pt) if min_font_pt is not None else 5.5

    # First scale persistent tick label sizes via tick_params so redraws preserve them
    if scale_factor < 0.999 or min_font_pt is not None:
        for ax in fig.axes:
            for axis_obj, axis_name in ((ax.xaxis, "x"), (ax.yaxis, "y")):
                for which, kw_attr in (("major", "_major_tick_kw"), ("minor", "_minor_tick_kw")):
                    try:
                        ticks = axis_obj.get_major_ticks() if which == "major" else axis_obj.get_minor_ticks()
                        cur_sizes = [float(t.label1.get_fontsize()) for t in ticks if t.label1.get_text()]
                        kw = getattr(axis_obj, kw_attr, {})
                        base_fs = float(kw["labelsize"]) if "labelsize" in kw and isinstance(kw["labelsize"], (int, float)) else (cur_sizes[0] if cur_sizes else 10.0)
                        new_fs = max(floor_pt, min(base_fs, base_fs * scale_factor)) if scale_factor < 1.0 else max(floor_pt, base_fs)
                        if abs(new_fs - base_fs) > 0.05:
                            ax.tick_params(axis=axis_name, which=which, labelsize=new_fs)
                    except Exception:
                        pass

    for text in fig.findobj(match=lambda a: isinstance(a, Text)):
        try:
            if target_family:
                text.set_fontfamily(target_family)
            fs = float(text.get_fontsize())
            if scale_factor < 0.999:
                new_fs = max(min(fs, floor_pt) if min_font_pt is None else floor_pt, fs * scale_factor)
            elif min_font_pt is not None and fs < floor_pt:
                new_fs = floor_pt
            else:
                new_fs = fs
            if abs(new_fs - fs) > 0.02:
                text.set_fontsize(new_fs)
        except Exception:
            pass


def _measure_content_bounds(fig, renderer, cw, ch):
    """Return list of visible text/legend bounding boxes in display pixels."""
    from matplotlib.legend import Legend
    from matplotlib.text import Text

    bounds = []
    for text in fig.findobj(match=lambda a: isinstance(a, Text)):
        if not text.get_visible() or not str(text.get_text()).strip():
            continue
        try:
            bb = text.get_window_extent(renderer)
            if bb.width <= 0 and bb.height <= 0:
                continue
            bounds.append({
                "kind": "text",
                "text": str(text.get_text())[:40],
                "bbox": [float(bb.x0), float(bb.y0), float(bb.x1), float(bb.y1)],
                "within_canvas": bb.x0 >= -0.5 and bb.y0 >= -0.5 and bb.x1 <= cw + 0.5 and bb.y1 <= ch + 0.5,
            })
        except Exception:
            pass
    for leg in fig.findobj(match=lambda a: isinstance(a, Legend)):
        if not leg.get_visible():
            continue
        try:
            bb = leg.get_window_extent(renderer)
            if bb.width <= 0 and bb.height <= 0:
                continue
            bounds.append({
                "kind": "legend",
                "text": "<legend>",
                "bbox": [float(bb.x0), float(bb.y0), float(bb.x1), float(bb.y1)],
                "within_canvas": bb.x0 >= -0.5 and bb.y0 >= -0.5 and bb.x1 <= cw + 0.5 and bb.y1 <= ch + 0.5,
            })
        except Exception:
            pass
    return bounds


def _all_within_pad(bounds, cw, ch, pad_px=1.0):
    return all(
        b["bbox"][0] >= pad_px
        and b["bbox"][1] >= pad_px
        and b["bbox"][2] <= cw - pad_px
        and b["bbox"][3] <= ch - pad_px
        for b in bounds
    )


def _overhang_fractions(bounds, cw, ch, pad_px=2.0):
    over_l = max((pad_px - b["bbox"][0] for b in bounds), default=0.0) / max(1.0, cw)
    over_r = max((b["bbox"][2] - (cw - pad_px) for b in bounds), default=0.0) / max(1.0, cw)
    over_b = max((pad_px - b["bbox"][1] for b in bounds), default=0.0) / max(1.0, ch)
    over_t = max((b["bbox"][3] - (ch - pad_px) for b in bounds), default=0.0) / max(1.0, ch)
    return max(0.0, over_l), max(0.0, over_r), max(0.0, over_b), max(0.0, over_t)


def _affine_pull_axes_in(fig, over_l, over_r, over_b, over_t):
    """Pull all axes positions inward by the exact overhang fractions without altering figsize."""
    if not fig.axes:
        return False
    boxes = [ax.get_position() for ax in fig.axes]
    min_x = min(b.x0 for b in boxes)
    max_x = max(b.x1 for b in boxes)
    min_y = min(b.y0 for b in boxes)
    max_y = max(b.y1 for b in boxes)
    span_x = max(0.05, max_x - min_x)
    span_y = max(0.05, max_y - min_y)

    new_min_x = min(0.45, min_x + over_l * 1.08 + (0.008 if over_l > 0 else 0.0))
    new_max_x = max(new_min_x + 0.20, max_x - over_r * 1.08 - (0.008 if over_r > 0 else 0.0))
    new_min_y = min(0.45, min_y + over_b * 1.08 + (0.008 if over_b > 0 else 0.0))
    new_max_y = max(new_min_y + 0.20, max_y - over_t * 1.08 - (0.008 if over_t > 0 else 0.0))

    sx = (new_max_x - new_min_x) / span_x
    sy = (new_max_y - new_min_y) / span_y
    if abs(sx - 1.0) < 1e-4 and abs(sy - 1.0) < 1e-4 and abs(new_min_x - min_x) < 1e-4 and abs(new_min_y - min_y) < 1e-4:
        return False

    for ax, b in zip(fig.axes, boxes):
        nx0 = new_min_x + (b.x0 - min_x) * sx
        ny0 = new_min_y + (b.y0 - min_y) * sy
        nw = max(0.01, b.width * sx)
        nh = max(0.01, b.height * sy)
        ax.set_position([nx0, ny0, nw, nh])
    return True


def _refit_layout_preserve_size(fig, w_in, h_in, eval_dpi, was_shrunk, min_font_pt=None):
    """Refit layout so zero text/legend/label clips outside exact (w_in, h_in) canvas."""
    from matplotlib.backends.backend_agg import FigureCanvasAgg

    FigureCanvasAgg(fig)
    fig.set_size_inches(w_in, h_in, forward=True)
    fig.set_dpi(eval_dpi)

    def _draw_and_check():
        fig.set_size_inches(w_in, h_in, forward=True)
        fig.canvas.draw()
        r = fig.canvas.get_renderer()
        cw, ch = fig.canvas.get_width_height()
        b = _measure_content_bounds(fig, r, cw, ch)
        return r, cw, ch, b

    # If the figure was shrunk significantly, recompute layout cleanly first!
    if was_shrunk and fig.axes:
        engine = fig.get_layout_engine()
        if engine is None or type(engine).__name__ == "TightLayoutEngine":
            try:
                has_sup = any(t.get_visible() and str(t.get_text()).strip() for t in fig.texts)
                if has_sup:
                    fig.set_layout_engine("constrained")
                else:
                    fig.tight_layout(pad=0.5)
            except Exception:
                pass
        elif type(engine).__name__ == "ConstrainedLayoutEngine":
            pass

    renderer, cw, ch, bounds = _draw_and_check()
    if _all_within_pad(bounds, cw, ch, pad_px=1.0):
        return renderer, cw, ch, bounds

    # Tier 1: try constrained layout
    try:
        fig.set_layout_engine("constrained")
        renderer, cw, ch, bounds = _draw_and_check()
        if _all_within_pad(bounds, cw, ch, pad_px=1.0):
            return renderer, cw, ch, bounds
    except Exception:
        pass

    # Tier 2: try tight_layout
    try:
        fig.set_layout_engine(None)
        fig.tight_layout(pad=0.45)
        renderer, cw, ch, bounds = _draw_and_check()
        if _all_within_pad(bounds, cw, ch, pad_px=1.0):
            return renderer, cw, ch, bounds
    except Exception:
        pass

    # Tier 3: disable layout engine and iteratively pull axes inward using exact pixel overhang
    try:
        from matplotlib.text import Text
        fig.set_layout_engine(None)
        for attempt in range(8):
            renderer, cw, ch, bounds = _draw_and_check()
            if _all_within_pad(bounds, cw, ch, pad_px=1.0):
                return renderer, cw, ch, bounds
            # Shrink any single text element wider than 95% of canvas width or taller than 95% of canvas height
            shrunk_single = False
            for t in fig.findobj(match=lambda a: isinstance(a, Text)):
                if not t.get_visible() or not str(t.get_text()).strip():
                    continue
                try:
                    tbb = t.get_window_extent(renderer)
                    ratio = 1.0
                    if tbb.width > 0.95 * cw:
                        ratio = min(ratio, (0.93 * cw) / tbb.width)
                    if tbb.height > 0.95 * ch:
                        ratio = min(ratio, (0.93 * ch) / tbb.height)
                    if ratio < 0.98:
                        cur_fs = float(t.get_fontsize())
                        floor = float(min_font_pt) if min_font_pt is not None else 4.8
                        new_fs = max(floor, cur_fs * ratio)
                        if new_fs < cur_fs - 0.05:
                            t.set_fontsize(new_fs)
                            shrunk_single = True
                except Exception:
                    pass
            if shrunk_single:
                continue
            ol, or_, ob, ot = _overhang_fractions(bounds, cw, ch, pad_px=2.0)
            moved = _affine_pull_axes_in(fig, ol, or_, ob, ot)
            # Also pull overhanging figure-level texts inward (suptitle, supxlabel, supylabel)
            for ft in fig.texts:
                if not ft.get_visible() or not str(ft.get_text()).strip():
                    continue
                try:
                    bb = ft.get_window_extent(renderer)
                    fx, fy = ft.get_position()
                    if bb.y1 > ch - 1.5:
                        fy = max(0.05, fy - (bb.y1 - (ch - 2.0)) / max(1.0, ch))
                    if bb.y0 < 1.5:
                        fy = min(0.95, fy + (2.0 - bb.y0) / max(1.0, ch))
                    if bb.x0 < 1.5:
                        fx = min(0.95, fx + (2.0 - bb.x0) / max(1.0, cw))
                    if bb.x1 > cw - 1.5:
                        fx = max(0.05, fx - (bb.x1 - (cw - 2.0)) / max(1.0, cw))
                    ft.set_position((fx, fy))
                except Exception:
                    pass
            if not moved:
                # If margins are tight and text is simply too wide for narrow column, nudge font size down slightly
                _scale_figure_fonts(fig, 0.90, min_font_pt=min_font_pt if min_font_pt is not None else 4.8)
    except Exception:
        pass

    return _draw_and_check()


@contextlib.contextmanager
def _vector_export_context(must_flatten=False, bg_rgb=(1.0, 1.0, 1.0), min_lw=None, outline_fonts=False):
    """Stage-2 PDF/EPS renderer safeguards for outline text, zero-alpha/zero-SMask flattening, and min stroke floor."""
    import numpy as np
    from matplotlib.backends import backend_pdf, backend_ps
    from matplotlib.path import Path as MplPath
    from matplotlib.textpath import TextToPath
    from matplotlib.transforms import Affine2D

    floor_lw = round(float(min_lw) + 0.005, 4) if (min_lw is not None and float(min_lw) > 0) else None
    t2p = TextToPath() if outline_fonts else None

    orig_pdf_dt = backend_pdf.RendererPdf.draw_text
    orig_pdf_dm = backend_pdf.RendererPdf.draw_mathtext
    orig_ps_dt = backend_ps.RendererPS.draw_text
    orig_ps_dm = backend_ps.RendererPS.draw_mathtext

    orig_pdf_check_gc = backend_pdf.RendererPdf.check_gc
    orig_pdf_alpha_state = backend_pdf.PdfFile.alphaState
    orig_pdf_draw_image = backend_pdf.RendererPdf.draw_image

    orig_pdf_draw_path = backend_pdf.RendererPdf.draw_path
    orig_pdf_draw_markers = backend_pdf.RendererPdf.draw_markers
    orig_pdf_dpc = backend_pdf.RendererPdf.draw_path_collection

    orig_ps_draw_path = backend_ps.RendererPS.draw_path
    orig_ps_draw_markers = backend_ps.RendererPS.draw_markers
    orig_ps_dpc = backend_ps.RendererPS.draw_path_collection

    def _flat_rgba_tuple(col, extra_a=None):
        if col is None:
            return None
        if len(col) < 4:
            r, g, b, a = float(col[0]), float(col[1]), float(col[2]), 1.0
        else:
            r, g, b, a = float(col[0]), float(col[1]), float(col[2]), float(col[3])
        if extra_a is not None:
            a = a * float(extra_a)
        if a <= 1e-6:
            return (0.0, 0.0, 0.0, 0.0)
        if a >= 1.0 - 1e-6:
            return (r, g, b, 1.0)
        return (
            a * r + (1.0 - a) * bg_rgb[0],
            a * g + (1.0 - a) * bg_rgb[1],
            a * b + (1.0 - a) * bg_rgb[2],
            1.0,
        )

    def _flat_color_array(arr):
        if arr is None or len(arr) == 0:
            return arr
        a_np = np.asarray(arr, dtype=float)
        if a_np.ndim != 2 or a_np.shape[1] != 4:
            return arr
        if np.all(a_np[:, 3] <= 1e-6):
            return np.empty((0, 4), dtype=float)
        if np.all(a_np[:, 3] >= 1.0 - 1e-6):
            return arr
        out = a_np.copy()
        alpha = np.clip(out[:, 3:4], 0.0, 1.0)
        bg = np.array(bg_rgb, dtype=float).reshape(1, 3)
        out[:, :3] = alpha * out[:, :3] + (1.0 - alpha) * bg
        out[:, 3] = 1.0
        return out

    def _draw_as_outline(self, gc, x, y, s, prop, angle, ismath=False, mtext=None):
        if not s or not str(s).strip():
            return
        features = mtext.get_fontfeatures() if mtext is not None and hasattr(mtext, "get_fontfeatures") else None
        language = mtext.get_language() if mtext is not None and hasattr(mtext, "get_language") else None
        try:
            verts, codes = t2p.get_text_path(prop, s, ismath=ismath, features=features, language=language)
        except TypeError:
            verts, codes = t2p.get_text_path(prop, s, ismath=ismath)
        if len(verts) == 0:
            return
        path = MplPath(verts, codes, closed=False)
        scale = prop.get_size_in_points() / t2p.FONT_SCALE * self.points_to_pixels(1.0)
        tr = Affine2D().scale(scale, scale).rotate_deg(angle).translate(x, y)
        gc2 = self.new_gc()
        gc2.copy_properties(gc)
        gc2.set_linewidth(0.0)
        rgb = gc.get_rgb()
        if must_flatten:
            rgb = _flat_rgba_tuple(rgb, gc.get_alpha() if gc.get_forced_alpha() else None)
            if rgb is None or rgb[3] <= 1e-6:
                gc2.restore()
                return
            gc2.set_alpha(1.0)
        self.draw_path(gc2, path, tr, rgbFace=rgb)
        gc2.restore()

    def _draw_mathtext_outline(self, gc, x, y, s, prop, angle):
        _draw_as_outline(self, gc, x, y, s, prop, angle, ismath=True, mtext=None)

    def _pdf_alpha_state_opaque(self, alpha):
        # All visible colors are composited to opaque; unstroked/unfilled paths skip paint via stroke()/fill()
        return orig_pdf_alpha_state(self, (1.0, 1.0))

    def _pdf_check_gc_opaque(self, gc, fillcolor=None):
        extra_a = gc._alpha if getattr(gc, "_forced_alpha", False) else None
        if extra_a is not None and 1e-6 < float(extra_a) < 1.0 - 1e-6:
            if gc.get_rgb() is not None:
                gc.set_foreground(_flat_rgba_tuple(gc.get_rgb(), extra_a), isRGBA=True)
            if fillcolor is not None:
                fillcolor = _flat_rgba_tuple(fillcolor, extra_a)
            gc.set_alpha(1.0)
        else:
            rgb = gc.get_rgb()
            if rgb is not None and len(rgb) >= 4 and 1e-6 < float(rgb[3]) < 1.0 - 1e-6:
                gc.set_foreground(_flat_rgba_tuple(rgb), isRGBA=True)
            if fillcolor is not None and len(fillcolor) >= 4 and 1e-6 < float(fillcolor[3]) < 1.0 - 1e-6:
                fillcolor = _flat_rgba_tuple(fillcolor)
        return orig_pdf_check_gc(self, gc, fillcolor)

    def _pdf_draw_image_opaque(self, gc, x, y, im, transform=None):
        if im is not None and im.ndim == 3 and im.shape[2] == 4 and np.any(im[..., 3] < 255):
            a = im[..., 3:4].astype(np.float32) / 255.0
            bg255 = np.array([c * 255.0 for c in bg_rgb], dtype=np.float32).reshape(1, 1, 3)
            rgb = np.clip(np.round(a * im[..., :3].astype(np.float32) + (1.0 - a) * bg255), 0, 255).astype(np.uint8)
            opaque_a = np.full(im.shape[:2] + (1,), 255, dtype=np.uint8)
            im = np.concatenate([rgb, opaque_a], axis=2)
        gc.set_alpha(1.0)
        return orig_pdf_draw_image(self, gc, x, y, im, transform=transform)

    def _bump_gc_lw(gc):
        if floor_lw is None:
            return None
        lw = float(gc.get_linewidth())
        if 0.0 < lw < floor_lw:
            rgb = gc.get_rgb()
            if rgb is None or len(rgb) < 4 or float(rgb[3]) > 1e-6:
                gc.set_linewidth(floor_lw)
                return lw
        return None

    def _wrap_draw_path(orig_fn):
        def _wrapped(self, gc, path, transform, rgbFace=None):
            old_lw = _bump_gc_lw(gc)
            try:
                return orig_fn(self, gc, path, transform, rgbFace=rgbFace)
            finally:
                if old_lw is not None:
                    gc.set_linewidth(old_lw)
        return _wrapped

    def _wrap_draw_markers(orig_fn):
        def _wrapped(self, gc, marker_path, marker_trans, path, trans, rgbFace=None):
            old_lw = _bump_gc_lw(gc)
            try:
                return orig_fn(self, gc, marker_path, marker_trans, path, trans, rgbFace=rgbFace)
            finally:
                if old_lw is not None:
                    gc.set_linewidth(old_lw)
        return _wrapped

    def _wrap_dpc(orig_fn):
        def _wrapped(self, gc, master_transform, paths, all_transforms, offsets, offset_trans,
                     facecolors, edgecolors, linewidths, *rest, **kwargs):
            if must_flatten:
                facecolors = _flat_color_array(facecolors)
                edgecolors = _flat_color_array(edgecolors)
            if floor_lw is not None and linewidths is not None and len(linewidths) > 0:
                has_edge = edgecolors is not None and len(edgecolors) > 0
                if has_edge:
                    linewidths = [max(float(w), floor_lw) if float(w) > 0 else float(w) for w in linewidths]
            return orig_fn(self, gc, master_transform, paths, all_transforms, offsets, offset_trans,
                           facecolors, edgecolors, linewidths, *rest, **kwargs)
        return _wrapped

    try:
        if outline_fonts:
            backend_pdf.RendererPdf.draw_text = _draw_as_outline
            backend_pdf.RendererPdf.draw_mathtext = _draw_mathtext_outline
            backend_ps.RendererPS.draw_text = _draw_as_outline
            backend_ps.RendererPS.draw_mathtext = _draw_mathtext_outline
        if must_flatten:
            backend_pdf.PdfFile.alphaState = _pdf_alpha_state_opaque
            backend_pdf.RendererPdf.check_gc = _pdf_check_gc_opaque
            backend_pdf.RendererPdf.draw_image = _pdf_draw_image_opaque
        if floor_lw is not None or must_flatten:
            backend_pdf.RendererPdf.draw_path = _wrap_draw_path(orig_pdf_draw_path)
            backend_pdf.RendererPdf.draw_markers = _wrap_draw_markers(orig_pdf_draw_markers)
            backend_pdf.RendererPdf.draw_path_collection = _wrap_dpc(orig_pdf_dpc)
            backend_ps.RendererPS.draw_path = _wrap_draw_path(orig_ps_draw_path)
            backend_ps.RendererPS.draw_markers = _wrap_draw_markers(orig_ps_draw_markers)
            backend_ps.RendererPS.draw_path_collection = _wrap_dpc(orig_ps_dpc)
        yield
    finally:
        backend_pdf.RendererPdf.draw_text = orig_pdf_dt
        backend_pdf.RendererPdf.draw_mathtext = orig_pdf_dm
        backend_ps.RendererPS.draw_text = orig_ps_dt
        backend_ps.RendererPS.draw_mathtext = orig_ps_dm
        backend_pdf.PdfFile.alphaState = orig_pdf_alpha_state
        backend_pdf.RendererPdf.check_gc = orig_pdf_check_gc
        backend_pdf.RendererPdf.draw_image = orig_pdf_draw_image
        backend_pdf.RendererPdf.draw_path = orig_pdf_draw_path
        backend_pdf.RendererPdf.draw_markers = orig_pdf_draw_markers
        backend_pdf.RendererPdf.draw_path_collection = orig_pdf_dpc
        backend_ps.RendererPS.draw_path = orig_ps_draw_path
        backend_ps.RendererPS.draw_markers = orig_ps_draw_markers
        backend_ps.RendererPS.draw_path_collection = orig_ps_dpc


def _save_tiff(fig, target, spec, bg_rgb):
    from PIL import Image, ImageCms

    dpi = float(spec["dpi"])
    transparent_save = bool(spec["transparency_allowed"] and spec["color_mode"] == "RGBA")
    stream = BytesIO()
    fig.savefig(
        stream,
        format="png",
        dpi=dpi,
        bbox_inches=None,
        facecolor="none" if transparent_save else spec.get("background", "white"),
        edgecolor="none",
        transparent=transparent_save,
    )
    stream.seek(0)
    with Image.open(stream) as im:
        rgba = im.convert("RGBA")

    if not spec["transparency_allowed"] or spec["color_mode"] != "RGBA":
        bg_255 = tuple(int(round(c * 255)) for c in bg_rgb)
        matte = Image.new("RGBA", rgba.size, bg_255 + (255,))
        matte.alpha_composite(rgba)
        rgba = matte

    cm = spec["color_mode"]
    if cm == "RGBA" and spec["transparency_allowed"]:
        final_im = rgba
    elif cm == "RGB":
        final_im = rgba.convert("RGB")
    elif cm == "Grayscale":
        final_im = rgba.convert("L")
    elif cm == "CMYK":
        if spec.get("icc_profile"):
            src_prof = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB"))
            dst_prof = ImageCms.getOpenProfile(spec["icc_profile"])
            final_im = ImageCms.profileToProfile(rgba.convert("RGB"), src_prof, dst_prof, outputMode="CMYK")
        else:
            final_im = rgba.convert("CMYK")
    else:
        final_im = rgba.convert("RGB")

    comp_map = {
        "LZW": "tiff_lzw",
        "DEFLATE": "tiff_adobe_deflate",
        "PackBits": "packbits",
        "none": "raw",
        None: "raw",
    }
    pil_comp = comp_map.get(spec["compression"], "raw")
    save_kwargs = {
        "format": "TIFF",
        "dpi": (dpi, dpi),
        "compression": pil_comp,
    }
    if spec.get("icc_profile"):
        save_kwargs["icc_profile"] = Path(spec["icc_profile"]).read_bytes()

    final_im.save(str(target), **save_kwargs)

    # If compression is unconstrained (null) and uncompressed file exceeds max_file_size_mb,
    # apply lossless LZW automatically (explicitly allowed when compression is null).
    max_mb = spec.get("max_file_size_mb")
    if spec["compression"] is None and max_mb is not None:
        if target.stat().st_size > max_mb * 1_048_576.0:
            save_kwargs["compression"] = "tiff_lzw"
            final_im.save(str(target), **save_kwargs)

    return {"pixel_size": list(final_im.size), "mode": final_im.mode}


def render_and_export(source_path, target_path, spec):
    """Load plot script, invoke make_figure(), remediate to spec, and export target_path."""
    import matplotlib as mpl

    mpl.use("Agg", force=True)
    import matplotlib.pyplot as plt
    from matplotlib import colors as mcolors
    from matplotlib.figure import Figure

    source_path = Path(source_path).resolve()
    target_path = Path(target_path).resolve()

    # Preserve matplotlib rcParams around loading arbitrary user script
    saved_rc = mpl.rcParams.copy()
    added_sys_path = False
    src_dir = str(source_path.parent)
    if src_dir not in sys.path:
        sys.path.insert(0, src_dir)
        added_sys_path = True

    fig = None
    try:
        # Execute user plotting script cleanly (without triggering if __name__ == '__main__')
        mod_name = "_artwork_user_plot_script"
        mod_spec = importlib.util.spec_from_file_location(mod_name, str(source_path))
        if mod_spec is None or mod_spec.loader is None:
            raise RuntimeError("cannot load plotting script: " + str(source_path))
        mod = importlib.util.module_from_spec(mod_spec)

        with warnings.catch_warnings(record=True) as caught, \
                contextlib.redirect_stdout(io.StringIO()):
            warnings.simplefilter("always")
            mod_spec.loader.exec_module(mod)
            fn = getattr(mod, "make_figure", None)
            if not callable(fn):
                raise TypeError("plotting script must define callable make_figure()")
            fig = fn()
            if not isinstance(fig, Figure):
                raise TypeError("make_figure() must return a matplotlib.figure.Figure")

            # CRITICAL: override any hazardous savefig/font rcParams mutated by the user script at import time!
            mpl.rcParams["savefig.bbox"] = "standard"
            mpl.rcParams["savefig.pad_inches"] = 0.0
            mpl.rcParams["savefig.edgecolor"] = "none"
            mpl.rcParams["text.usetex"] = False
            mpl.rcParams["pdf.fonttype"] = 42
            mpl.rcParams["ps.fonttype"] = 42
            mpl.rcParams["pdf.use14corefonts"] = False
            mpl.rcParams["ps.useafm"] = False
            mpl.rcParams["pdf.compression"] = 6
            if not spec["transparency_allowed"]:
                mpl.rcParams["savefig.transparent"] = False
                mpl.rcParams["savefig.facecolor"] = spec.get("background", "white")

            # 1. Target physical size (preserving aspect ratio under max_height_mm)
            orig_w_in, orig_h_in = [float(v) for v in fig.get_size_inches()]
            aspect = (orig_h_in / orig_w_in) if orig_w_in > 0 else 0.75

            if spec["width_mm"] is not None:
                target_w_mm = float(spec["width_mm"])
                if spec["height_mm"] is not None:
                    target_h_mm = float(spec["height_mm"])
                else:
                    target_h_mm = target_w_mm * aspect
                    if spec["max_height_mm"] is not None and target_h_mm > float(spec["max_height_mm"]):
                        target_h_mm = float(spec["max_height_mm"])
            elif spec["height_mm"] is not None:
                target_h_mm = float(spec["height_mm"])
                target_w_mm = target_h_mm / max(aspect, 1e-4)
            else:
                target_w_mm = orig_w_in * 25.4
                target_h_mm = orig_h_in * 25.4
                if spec["max_height_mm"] is not None and target_h_mm > float(spec["max_height_mm"]):
                    target_h_mm = float(spec["max_height_mm"])

            dpi = float(spec["dpi"])
            if spec["format"] == "TIFF":
                w_px = max(1, int(round(target_w_mm / 25.4 * dpi)))
                h_px = max(1, int(round(target_h_mm / 25.4 * dpi)))
                if spec["max_height_mm"] is not None and (h_px / dpi * 25.4) > float(spec["max_height_mm"]):
                    h_px = max(1, int(math.floor(float(spec["max_height_mm"]) / 25.4 * dpi)))
                w_in = w_px / dpi
                h_in = h_px / dpi
            else:
                w_in = target_w_mm / 25.4
                h_in = target_h_mm / 25.4

            # 2. Gentle font scaling when shrinking onto single-column canvas
            scale_ratio = min(w_in / max(orig_w_in, 1e-6), h_in / max(orig_h_in, 1e-6))
            was_shrunk = scale_ratio < 0.92
            if was_shrunk:
                font_scale = max(0.65, min(1.0, scale_ratio ** 0.45))
            else:
                font_scale = 1.0
            if font_scale < 0.999 or spec["min_font_size_pt"] is not None or spec["font_family"]:
                _scale_figure_fonts(
                    fig,
                    font_scale,
                    min_font_pt=spec["min_font_size_pt"],
                    target_family=spec["font_family"],
                )

            # 3. Realize artists on exact canvas and refit layout to prevent any edge clipping
            eval_dpi = min(150.0, dpi)
            renderer, cw, ch, text_bounds = _refit_layout_preserve_size(
                fig,
                w_in,
                h_in,
                eval_dpi=eval_dpi,
                was_shrunk=was_shrunk,
                min_font_pt=spec["min_font_size_pt"],
            )

            # 4. Enforce minimum line widths (lines, spines, ticks, errorbar caps, bars, contours, legend frame)
            if spec["min_line_width_pt"] is not None:
                _enforce_min_linewidth(fig, spec["min_line_width_pt"], mpl)

            # 5. Flatten vector transparency when disallowed for PDF/EPS (TIFF composites natively onto white via Agg)
            bg_rgb = _bg_rgb_float(spec.get("background", "white"))
            must_flatten = (not spec["transparency_allowed"]) or (spec["format"] == "EPS")
            if must_flatten and spec["format"] in ("PDF", "EPS"):
                _flatten_figure_transparency(fig, bg_rgb, mcolors)

            # 6. Grayscale conversion if explicitly requested for PDF/EPS
            if spec["format"] in ("PDF", "EPS") and spec["color_mode_required"] == "Grayscale":
                _convert_figure_grayscale(fig, mcolors)

            # 7. Ensure embedded images (imshow / colorbars) resample cleanly at >= target DPI
            if spec["format"] in ("PDF", "EPS"):
                _prepare_embedded_images_for_vector(fig, mpl)

            # 8. Final draw check on exact physical canvas (after any linewidth/font adjustments)
            fig.set_size_inches(w_in, h_in, forward=True)
            fig.canvas.draw()
            renderer = fig.canvas.get_renderer()
            cw, ch = fig.canvas.get_width_height()
            text_bounds = _measure_content_bounds(fig, renderer, cw, ch)
            visible_text_count = sum(1 for b in text_bounds if b["kind"] == "text")

            # 9. Export to target file
            if spec["format"] == "TIFF":
                fig.set_dpi(dpi)
                tiff_meta = _save_tiff(fig, target_path, spec, bg_rgb)
                export_meta = tiff_meta
            else:
                # Slight DPI safety margin guarantees embedded bitmaps measure >= req_dpi after rounding
                save_dpi = int(math.ceil(dpi * 1.02))
                mpl.rcParams["savefig.dpi"] = save_dpi
                fig.set_dpi(save_dpi)
                fmt_lower = spec["format"].lower()
                save_kw = {
                    "format": fmt_lower,
                    "dpi": save_dpi,
                    "bbox_inches": None,
                    "facecolor": spec.get("background", "white") if must_flatten else fig.get_facecolor(),
                    "edgecolor": "none",
                    "transparent": False if must_flatten else None,
                }
                with _vector_export_context(
                    must_flatten=must_flatten,
                    bg_rgb=bg_rgb,
                    min_lw=spec["min_line_width_pt"],
                    outline_fonts=(spec["fonts"] == "outline"),
                ):
                    fig.savefig(str(target_path), **save_kw)
                export_meta = {"save_dpi": save_dpi}

            return {
                "ok": True,
                "orig_size_in": [round(orig_w_in, 4), round(orig_h_in, 4)],
                "target_size_mm": [round(w_in * 25.4, 3), round(h_in * 25.4, 3)],
                "visible_text_count": visible_text_count,
                "outside_count": sum(1 for b in text_bounds if not b["within_canvas"]),
                "warning_count": len(caught),
                "export_meta": export_meta,
            }
    finally:
        if fig is not None:
            try:
                plt.close(fig)
            except Exception:
                pass
        try:
            plt.close("all")
        except Exception:
            pass
        try:
            mpl.rcParams.update(saved_rc)
        except Exception:
            pass
        if added_sys_path:
            try:
                sys.path.remove(src_dir)
            except ValueError:
                pass
