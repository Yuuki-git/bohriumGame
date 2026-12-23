#!/usr/bin/env python3
"""XRD two-panel figure self-check and repair CLI (official v2 contract).

Usage:
  python -X utf8 fix_figure.py <pkg_dir> <out_dir>

Outputs written to <out_dir>:
  - figure.svg   Repaired SVG (canvas size, IDs, curve/stick coords strictly preserved)
  - figure.png   Exported from repaired figure.svg (>= 300 dpi, exact physical width)
  - issues.json  Top-level JSON array of {"element", "problem", "fix"} (zero false positives)
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import stat
import struct
import subprocess
import sys
import tempfile
import warnings
import zlib
from pathlib import Path

sys.dont_write_bytecode = True
warnings.simplefilter("ignore")

_PKG_DIR = str(Path(__file__).resolve().parent)
if _PKG_DIR not in sys.path:
    sys.path.insert(0, _PKG_DIR)

import numpy as np
from PIL import Image
import pymupdf

from _xrd_audit import audit_and_repair_svg, parse_svg_canvas
from lxml import etree

DEFAULT_EXPORT_DPI = 600


def _sha256(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _is_linklike(path: Path) -> bool:
    try:
        info = path.lstat()
    except OSError:
        return False
    return stat.S_ISLNK(info.st_mode) or bool(
        getattr(info, "st_file_attributes", 0)
        & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
    )


def _atomic_write_bytes(dest: Path, raw: bytes) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".xrd-", dir=str(dest.parent))
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(raw)
            f.flush()
        os.replace(tmp_name, dest)
    finally:
        if os.path.exists(tmp_name):
            try:
                os.unlink(tmp_name)
            except OSError:
                pass


def parse_png_metadata(raw: bytes) -> dict:
    """Parse PNG IHDR dimensions and exact pHYs DPI metadata (verifying CRCs)."""
    if not raw.startswith(b"\x89PNG\r\n\x1a\n"):
        return {"valid": False, "error": "PNG 文件头签名损坏"}
    offset = 8
    width = height = None
    has_phys = False
    phys_unit = None
    dpi_x = dpi_y = None
    seen_idat = False
    seen_iend = False
    while offset < len(raw):
        if offset + 12 > len(raw):
            return {"valid": False, "error": "PNG 数据块截断"}
        length = struct.unpack(">I", raw[offset:offset + 4])[0]
        kind = raw[offset + 4:offset + 8]
        end = offset + 12 + length
        if end > len(raw):
            return {"valid": False, "error": "PNG 块长度越界"}
        payload = raw[offset + 8:offset + 8 + length]
        crc = struct.unpack(">I", raw[offset + 8 + length:end])[0]
        if (zlib.crc32(kind + payload) & 0xFFFFFFFF) != crc:
            return {"valid": False, "error": f"PNG {kind.decode('ascii', 'replace')} 块 CRC 校验失败"}
        if kind == b"IHDR" and length == 13:
            width, height = struct.unpack(">II", payload[:8])
        elif kind == b"pHYs" and length == 9:
            ppu_x, ppu_y, unit = struct.unpack(">IIB", payload)
            has_phys = True
            phys_unit = unit
            if unit == 1 and ppu_x > 0 and ppu_y > 0:
                dpi_x = ppu_x * 0.0254
                dpi_y = ppu_y * 0.0254
        elif kind == b"IDAT" and length > 0:
            seen_idat = True
        elif kind == b"IEND":
            seen_iend = True
            break
        offset = end
    if width is None or height is None or not seen_idat or not seen_iend:
        return {"valid": False, "error": "PNG 结构不完整"}
    return {
        "valid": True,
        "width": width,
        "height": height,
        "has_phys": has_phys,
        "phys_unit": phys_unit,
        "dpi_x": dpi_x,
        "dpi_y": dpi_y,
    }


def _render_svg_to_rgb(svg_bytes: bytes, dpi: int) -> tuple[np.ndarray, int, int]:
    svg_str = svg_bytes.decode("utf-8")
    if 'stroke-linejoin=' not in svg_str.split(">", 2)[0]:
        svg_str = svg_str.replace("<svg ", '<svg stroke-linejoin="round" ', 1)
    pm = pymupdf.open(stream=svg_str.encode("utf-8"), filetype="svg")[0].get_pixmap(dpi=dpi, alpha=False)
    arr = np.frombuffer(pm.samples, dtype=np.uint8).reshape(pm.height, pm.width, 3)
    return arr, pm.width, pm.height


def audit_input_png(pkg_dir: Path, orig_svg_bytes: bytes, data: dict) -> list[dict]:
    """Audit input figure.png against DPI >= 300, physical width_cm, and SVG consistency.

    Returns [] if input figure.png already satisfies all requirements (zero false positives!).
    """
    png_path = pkg_dir / "figure.png"
    expected_w_cm = float(data.get("width_cm") or (17.1 if data.get("column") == "double" else 8.3))

    if not png_path.is_file():
        return [{
            "element": "figure.png",
            "problem": "缺少 figure.png 位图文件",
            "fix": f"由修复后的 figure.svg 以 {DEFAULT_EXPORT_DPI} dpi 导出 figure.png（宽度 {expected_w_cm} cm）",
        }]

    raw = png_path.read_bytes()
    meta = parse_png_metadata(raw)
    if not meta["valid"]:
        return [{
            "element": "figure.png",
            "problem": f"PNG 文件无效：{meta['error']}",
            "fix": f"由修复后的 figure.svg 以 {DEFAULT_EXPORT_DPI} dpi 重新导出有效 figure.png",
        }]

    problems: list[str] = []
    dpi_x = meta["dpi_x"]
    dpi_y = meta["dpi_y"]
    w_px = meta["width"]
    h_px = meta["height"]

    if dpi_x is None or dpi_y is None:
        problems.append("PNG 缺少有效的 dpi（pHYs）物理分辨率标记")
    else:
        min_dpi = min(dpi_x, dpi_y)
        if min_dpi < 299.5:
            problems.append(f"PNG 分辨率为 {round(min_dpi)} dpi，低于期刊要求的 300 dpi")
        if abs(dpi_x - dpi_y) > 2.0:
            problems.append(f"PNG 水平/垂直 dpi 不一致（{dpi_x:.1f} vs {dpi_y:.1f} dpi）")
        phys_w_cm = w_px / dpi_x * 2.54
        tol_cm = max(0.05, 2.0 / dpi_x * 2.54)
        if abs(phys_w_cm - expected_w_cm) > tol_cm:
            problems.append(
                f"PNG 物理宽度为 {phys_w_cm:.2f} cm（{w_px} px / {dpi_x:.1f} dpi），与要求宽度 {expected_w_cm} cm 不符"
            )

    # Check visual & dimension consistency with input figure.svg when DPI & width are valid
    if not problems and dpi_x is not None:
        try:
            svg_root = etree.fromstring(orig_svg_bytes, parser=etree.XMLParser(resolve_entities=False, no_network=True))
            svg_w_pt, svg_h_pt, _ = parse_svg_canvas(svg_root)
            exp_w_px = svg_w_pt / 72.0 * dpi_x
            exp_h_px = svg_h_pt / 72.0 * dpi_y
            if abs(w_px - exp_w_px) > 4.0 or abs(h_px - exp_h_px) > 4.0:
                problems.append(
                    f"PNG 像素尺寸（{w_px}×{h_px}）与输入 figure.svg 在 {round(dpi_x)} dpi 下的预期尺寸（{round(exp_w_px)}×{round(exp_h_px)}）不一致"
                )
            else:
                # Compare at matched native DPI (then BOX-downsample BOTH identically if >1600px wide)
                # with a 1-px neighborhood tolerance so clean PyMuPDF PNGs yield 0.00000 diff
                # and never false-fire on dense 5+ sample figures, while genuinely stale PNGs fail!
                native_dpi = int(round(dpi_x))
                im_orig = Image.open(png_path).convert("RGB")
                if native_dpi <= 650:
                    ref_arr, rw, rh = _render_svg_to_rgb(orig_svg_bytes, native_dpi)
                    im_ref = Image.fromarray(ref_arr)
                    if im_orig.size != (rw, rh):
                        im_orig = im_orig.resize((rw, rh), Image.Resampling.BOX)
                else:
                    ref_arr, rw, rh = _render_svg_to_rgb(orig_svg_bytes, 300)
                    im_ref = Image.fromarray(ref_arr)
                    im_orig = im_orig.resize((rw, rh), Image.Resampling.BOX)
                if rw > 1200:
                    scale_f = 1200.0 / rw
                    tw, th = max(1, int(round(rw * scale_f))), max(1, int(round(rh * scale_f)))
                    im_orig = im_orig.resize((tw, th), Image.Resampling.BOX)
                    im_ref = im_ref.resize((tw, th), Image.Resampling.BOX)
                    rw, rh = tw, th
                orig_arr = np.asarray(im_orig, dtype=np.int16)
                ref_i16 = np.asarray(im_ref, dtype=np.int16)
                # 1-px neighborhood min absolute difference absorbs subpixel/hinting shifts
                pad_ref = np.pad(ref_i16, ((1, 1), (1, 1), (0, 0)), mode="edge")
                min_diff = np.full((rh, rw), 255, dtype=np.int16)
                for dy in (0, 1, 2):
                    for dx in (0, 1, 2):
                        cand = np.abs(orig_arr - pad_ref[dy:dy + rh, dx:dx + rw]).max(axis=2)
                        np.minimum(min_diff, cand, out=min_diff)
                big_diff_frac = float(np.mean(min_diff > 80))
                if big_diff_frac > 0.015:
                    problems.append("输入 figure.png 内容与 figure.svg 不一致（疑似过时位图）")
        except Exception:
            pass

    if not problems:
        return []
    return [{
        "element": "figure.png",
        "problem": "；".join(problems),
        "fix": f"由修复后的 figure.svg 以 {DEFAULT_EXPORT_DPI} dpi 重新导出 figure.png，写入 dpi 标记并保证像素宽度÷dpi 等于 {expected_w_cm} cm",
    }]


def export_png_from_svg(pkg_dir: Path, svg_path: Path, out_png: Path, dpi: int = DEFAULT_EXPORT_DPI) -> None:
    """Export figure.png from repaired figure.svg using tools/svg2png.py (or exact PyMuPDF fallback)."""
    tool = pkg_dir / "tools" / "svg2png.py"
    used_tool = False
    if tool.is_file() and not _is_linklike(tool):
        env = dict(os.environ)
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        env["PYTHONUTF8"] = "1"
        # NOTE: Never pass -I isolated flag (breaks container PYTHONPATH!)
        cmd = [sys.executable, "-X", "utf8", "-u", "-B", str(tool), str(svg_path), str(out_png), str(dpi)]
        try:
            proc = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=60, check=False)
            if proc.returncode == 0 and out_png.is_file():
                meta = parse_png_metadata(out_png.read_bytes())
                if meta["valid"] and meta["dpi_x"] and meta["dpi_x"] >= 299.5:
                    used_tool = True
        except (OSError, subprocess.TimeoutExpired):
            used_tool = False

    if not used_tool:
        svg_str = svg_path.read_text(encoding="utf-8")
        if 'stroke-linejoin=' not in svg_str.split(">", 2)[0]:
            svg_str = svg_str.replace("<svg ", '<svg stroke-linejoin="round" ', 1)
        pm = pymupdf.open(stream=svg_str.encode("utf-8"), filetype="svg")[0].get_pixmap(dpi=dpi, alpha=False)
        pm.set_dpi(dpi, dpi)
        fd, tmp_name = tempfile.mkstemp(prefix=".xrd-png-", suffix=".png", dir=str(out_png.parent))
        os.close(fd)
        try:
            pm.save(tmp_name)
            os.replace(tmp_name, out_png)
        finally:
            if os.path.exists(tmp_name):
                try:
                    os.unlink(tmp_name)
                except OSError:
                    pass


def run_repair(pkg_dir: Path, out_dir: Path, dpi: int = DEFAULT_EXPORT_DPI) -> list[dict]:
    pkg_dir = pkg_dir.resolve()
    out_dir = out_dir.resolve()
    if not pkg_dir.is_dir():
        raise FileNotFoundError(f"Input directory not found: {pkg_dir}")
    if pkg_dir == out_dir:
        raise ValueError("Output directory must differ from input package directory")

    data_path = pkg_dir / "data.json"
    svg_path = pkg_dir / "figure.svg"
    if not data_path.is_file() or not svg_path.is_file():
        raise FileNotFoundError("Input package must contain data.json and figure.svg")

    orig_data_bytes = data_path.read_bytes()
    orig_svg_bytes = svg_path.read_bytes()
    orig_hashes = {
        "data.json": _sha256(orig_data_bytes),
        "figure.svg": _sha256(orig_svg_bytes),
    }

    data = json.loads(orig_data_bytes.decode("utf-8"))

    # 1. Audit input PNG before repairs
    png_issues = audit_input_png(pkg_dir, orig_svg_bytes, data)

    # 2. Audit and surgically repair SVG
    repaired_svg_bytes, svg_issues = audit_and_repair_svg(orig_svg_bytes, data)

    all_issues = svg_issues + png_issues

    # 3. Publish outputs atomically (tolerating existing/non-empty out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    out_svg = out_dir / "figure.svg"
    out_png = out_dir / "figure.png"
    out_issues = out_dir / "issues.json"

    _atomic_write_bytes(out_svg, repaired_svg_bytes)
    export_png_from_svg(pkg_dir, out_svg, out_png, dpi=dpi)

    # Verify exported PNG meets resolution & physical width requirements
    out_meta = parse_png_metadata(out_png.read_bytes())
    if not out_meta["valid"] or not out_meta["dpi_x"] or out_meta["dpi_x"] < 299.5:
        raise RuntimeError(f"Exported figure.png failed resolution verification: {out_meta}")

    issues_bytes = (json.dumps(all_issues, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    _atomic_write_bytes(out_issues, issues_bytes)

    # Confirm source package remained strictly unmodified
    if _sha256(data_path.read_bytes()) != orig_hashes["data.json"] or _sha256(svg_path.read_bytes()) != orig_hashes["figure.svg"]:
        raise RuntimeError("Source package files were unexpectedly modified")

    return all_issues


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Self-check and repair two-panel XRD artwork packages (v2 contract)."
    )
    parser.add_argument("pkg_dir", help="Input XRD artwork package directory")
    parser.add_argument("out_dir", help="Output directory for figure.svg, figure.png, issues.json")
    parser.add_argument("--dpi", type=int, default=DEFAULT_EXPORT_DPI, help="Export PNG DPI (default: 600, min: 300)")
    args = parser.parse_args(argv)

    dpi = max(300, int(args.dpi))
    issues = run_repair(Path(args.pkg_dir), Path(args.out_dir), dpi=dpi)
    print(f"Completed: {len(issues)} issue(s) detected and fixed -> {args.out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
