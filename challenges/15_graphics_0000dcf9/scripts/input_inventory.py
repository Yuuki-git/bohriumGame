#!/usr/bin/env python3
"""Create a deterministic, read-only SHA-256 inventory of an input directory."""

import argparse
import hashlib
import json
import os
import stat
import sys
import tempfile
from pathlib import Path

CHUNK_SIZE = 1024 * 1024


def _entry_path(path: Path, root: Path) -> str:
    return path.relative_to(root).as_posix()


def _hash_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(CHUNK_SIZE), b""):
            digest.update(chunk)
    return digest.hexdigest()


def inventory(root_path):
    """Return file hashes without following symlinks or modifying the input."""
    supplied_root = Path(root_path)
    if supplied_root.is_symlink():
        raise ValueError("input root must not be a symlink directory")
    root = supplied_root.resolve()
    if not root.exists() or not root.is_dir():
        raise ValueError("input root must be an existing, non-symlink directory")

    entries = []
    unreadable = []
    for current, directories, filenames in os.walk(str(root), topdown=True, followlinks=False):
        current_path = Path(current)
        kept_directories = []
        for name in sorted(directories):
            path = current_path / name
            rel = _entry_path(path, root)
            try:
                is_link = path.is_symlink()
            except OSError:
                is_link = False
            if is_link:
                entries.append({"path": rel, "kind": "symlink", "status": "not_followed"})
                unreadable.append(rel)
            else:
                kept_directories.append(name)
        directories[:] = kept_directories

        for name in sorted(filenames):
            path = current_path / name
            rel = _entry_path(path, root)
            try:
                if path.is_symlink():
                    entries.append({"path": rel, "kind": "symlink", "status": "not_followed"})
                    unreadable.append(rel)
                    continue
                file_stat = path.stat(follow_symlinks=False)
                if not stat.S_ISREG(file_stat.st_mode):
                    entries.append({"path": rel, "kind": "unsupported", "status": "not_read"})
                    unreadable.append(rel)
                    continue
                entries.append({
                    "path": rel,
                    "kind": "file",
                    "size_bytes": file_stat.st_size,
                    "sha256": _hash_file(path),
                    "status": "hashed",
                })
            except OSError as exc:
                entries.append({"path": rel, "kind": "file", "status": "read_failed", "error": type(exc).__name__})
                unreadable.append(rel)

    entries.sort(key=lambda item: item["path"])
    return {
        "schema_version": "1.0",
        "inventory_status": "ok" if not unreadable else "partial",
        "entries": entries,
        "unreadable_or_unfollowed": unreadable,
    }


def _is_inside(path: Path, directory: Path) -> bool:
    try:
        path.resolve().relative_to(directory.resolve())
        return True
    except ValueError:
        return False


def write_json(out_path, data):
    output = Path(out_path).resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(prefix=".input-inventory-", suffix=".tmp", dir=str(output.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            json.dump(data, handle, ensure_ascii=False, indent=2, sort_keys=True)
            handle.write("\n")
        os.replace(temp_name, str(output))
    except Exception:
        try:
            os.unlink(temp_name)
        except OSError:
            pass
        raise


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True, help="Input directory to inventory")
    parser.add_argument("--out", required=True, help="JSON destination outside the input directory")
    args = parser.parse_args(argv)

    try:
        # Preserve the supplied path until inventory() checks for a symlink.
        # Resolving it here would silently erase that boundary before validation.
        root = Path(args.root)
        output = Path(args.out).resolve()
        if _is_inside(output, root):
            raise ValueError("output must be outside the input directory")
        result = inventory(root)
        write_json(output, result)
    except (OSError, ValueError) as exc:
        print("input inventory failed: {}".format(exc), file=sys.stderr)
        return 2

    print("{}: {} file entries; status={}".format(output, len(result["entries"]), result["inventory_status"]))
    return 0 if result["inventory_status"] == "ok" else 2


if __name__ == "__main__":
    raise SystemExit(main())
