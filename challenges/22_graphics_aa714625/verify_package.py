#!/usr/bin/env python3
"""Check package text-only, UTF-8, size, symlink, bytecode, and required-file rules."""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.dont_write_bytecode = True
if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent))
from artwork_common import no_links

ALLOWED = {".md", ".py", ".json", ".txt", ".yaml", ".yml", ".toml", ".csv", ".tex", ".sh", ".js", ".html", ".css", ".svg", ""}


def main():
    root = Path(sys.argv[1]).absolute() if len(sys.argv) > 1 else Path(__file__).resolve().parent
    required = (
        "SKILL.md",
        "SUBMISSION.md",
        "docs/USAGE.md",
        "export_artwork.py",
        "artwork_common.py",
        "artwork_remediate.py",
        "artwork_preflight.py",
        "file_probe.py",
        "contract_adapter.py",
        "verify_artwork.py",
        "verify_package.py",
        "tests/test_synthetic.py",
        "tests/test_file_probes.py",
    )
    errors = []
    files = []
    total = 0
    try:
        no_links(root)
        for path in root.rglob("*"):
            if path.is_symlink() or (hasattr(path, "is_junction") and path.is_junction()):
                errors.append("symlink: " + str(path.relative_to(root)))
                continue
            if path.name == "__pycache__":
                errors.append("pycache: " + str(path.relative_to(root)))
                continue
            if path.is_dir():
                continue
            rel = path.relative_to(root)
            files.append(str(rel))
            size = path.stat().st_size
            total += size
            if path.suffix.lower() not in ALLOWED:
                errors.append("forbidden extension: " + str(rel))
            if size > 500_000:
                errors.append("file over 500 KB: " + str(rel))
            try:
                path.read_text(encoding="utf-8")
            except Exception:
                errors.append("not UTF-8 text: " + str(rel))
            if path.name in ("result.json", "preflight.json") or path.suffix.lower() in (".pdf", ".png", ".tif", ".tiff", ".eps", ".pyc", ".log"):
                errors.append("runtime/binary/bytecode artifact in package: " + str(rel))
        if len(files) > 50:
            errors.append("package exceeds 50 files")
        if total > 2_000_000:
            errors.append("package exceeds 2 MB")
        for name in required:
            if not (root / name).is_file():
                errors.append("required file missing: " + name)
        usage = (root / "docs/USAGE.md").read_text(encoding="utf-8") if (root / "docs/USAGE.md").exists() else ""
        if len(usage.strip()) < 300:
            errors.append("docs/USAGE.md is empty or too short")
        skill = (root / "SKILL.md").read_text(encoding="utf-8") if (root / "SKILL.md").exists() else ""
        if not skill.startswith("---\n") or "name:" not in skill[:500] or "description:" not in skill[:1000]:
            errors.append("SKILL.md missing YAML name/description frontmatter")
    except Exception as exc:
        errors.append(type(exc).__name__ + ": " + str(exc))
    print(json.dumps({"root": str(root), "file_count": len(files), "text_bytes": total, "errors": errors, "pass": not errors}, ensure_ascii=False))
    return 0 if not errors else 2


if __name__ == "__main__":
    raise SystemExit(main())
