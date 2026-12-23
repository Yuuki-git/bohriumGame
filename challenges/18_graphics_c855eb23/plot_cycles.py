"""plot_cycles.py <data.csv> <request.json> <output_dir>

Generates a Nature-ready two-panel battery electrochemistry figure (`figure.svg`
plus `figure.png` preview) from multi-instrument cycler CSV data and a JSON
request specification.

CLI contract:
    python -X utf8 plot_cycles.py <data.csv> <request.json> <output_dir>
"""
from __future__ import annotations

import os
from pathlib import Path
import sys
import tempfile

sys.dont_write_bytecode = True

_PKG_DIR = str(Path(__file__).resolve().parent)
if _PKG_DIR not in sys.path:
    sys.path.insert(0, _PKG_DIR)

from _layout import render_figure
from _parser import ParseError, load_request, parse_battery_csv


def _atomic_write_bytes(dest: Path, payload: bytes) -> None:
    """Atomically write bytes to `dest` via a sibling temp file + os.replace."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.is_symlink():
        raise OSError(f"Refusing to overwrite symlink: {dest}")
    if dest.exists() and dest.is_dir():
        raise OSError(f"Target path is a directory: {dest}")
    fd, tmp_name = tempfile.mkstemp(prefix=".plot-cycles-", dir=str(dest.parent))
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_name, dest)
    finally:
        if os.path.exists(tmp_name):
            try:
                os.unlink(tmp_name)
            except OSError:
                pass


def run(csv_arg: str, req_arg: str, out_arg: str) -> int:
    csv_path = Path(csv_arg).expanduser().resolve()
    req_path = Path(req_arg).expanduser().resolve()
    out_dir = Path(out_arg).expanduser().resolve()

    if out_dir.exists() and not out_dir.is_dir():
        raise ParseError(f"Output path exists and is not a directory: {out_dir}")
    out_dir.mkdir(parents=True, exist_ok=True)

    req = load_request(req_path)
    data = parse_battery_csv(csv_path, req)

    stage = Path(tempfile.mkdtemp(prefix=".plot-cycles-stage-", dir=str(out_dir)))
    try:
        svg_stage = stage / "figure.svg"
        png_stage = stage / "figure.png"
        render_figure(data, req, svg_stage, png_stage)
        _atomic_write_bytes(out_dir / "figure.svg", svg_stage.read_bytes())
        _atomic_write_bytes(out_dir / "figure.png", png_stage.read_bytes())
    finally:
        if stage.exists():
            for p in stage.iterdir():
                try:
                    p.unlink()
                except OSError:
                    pass
            try:
                stage.rmdir()
            except OSError:
                pass
    return 0


def main(argv: list[str]) -> int:
    if len(argv) != 4:
        print(
            "Usage: plot_cycles.py <data.csv> <request.json> <output_dir>",
            file=sys.stderr,
        )
        return 2
    try:
        return run(argv[1], argv[2], argv[3])
    except ParseError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    except Exception as exc:
        print(f"ERROR: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
