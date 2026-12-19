#!/usr/bin/env python3
"""Read-only inventory and SHA-256 duplicate grouping for a research-file tree."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import stat
import sys
from pathlib import Path

CHUNK_SIZE = 1024 * 1024
FILE_ATTRIBUTE_REPARSE_POINT = 0x0400


def is_link_or_reparse(st: os.stat_result) -> bool:
    attrs = getattr(st, "st_file_attributes", 0)
    return stat.S_ISLNK(st.st_mode) or bool(attrs & FILE_ATTRIBUTE_REPARSE_POINT)


def _safe_root(raw: str) -> Path:
    candidate = Path(raw)
    if not candidate.is_absolute():
        candidate = Path.cwd() / candidate
    candidate = Path(os.path.abspath(os.fspath(candidate)))
    current = Path(candidate.anchor)
    try:
        root_stat = current.lstat()
        if is_link_or_reparse(root_stat):
            raise ValueError("root path contains a symlink or reparse point")
        for part in candidate.parts[1:]:
            current = current / part
            root_stat = current.lstat()
            if is_link_or_reparse(root_stat):
                raise ValueError("root path contains a symlink or reparse point")
    except OSError as exc:
        raise ValueError(f"cannot inspect root: {type(exc).__name__}") from None
    if not stat.S_ISDIR(root_stat.st_mode):
        raise ValueError("root must be a directory")
    return candidate


def _digest_file(path: Path, observed: os.stat_result) -> tuple[str, int, bool]:
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(path, flags)
    try:
        opened = os.fstat(fd)
        if not stat.S_ISREG(opened.st_mode):
            raise OSError("file type changed before open")
        if getattr(observed, "st_ino", 0) and getattr(opened, "st_ino", 0):
            if (observed.st_dev, observed.st_ino) != (opened.st_dev, opened.st_ino):
                raise OSError("file identity changed before open")
        digest = hashlib.sha256()
        byte_count = 0
        with os.fdopen(fd, "rb", closefd=False) as stream:
            while True:
                chunk = stream.read(CHUNK_SIZE)
                if not chunk:
                    break
                digest.update(chunk)
                byte_count += len(chunk)
        after = os.fstat(fd)
        changed = (byte_count != observed.st_size or
                   after.st_size != opened.st_size or
                   getattr(after, "st_mtime_ns", None) != getattr(opened, "st_mtime_ns", None))
        return digest.hexdigest(), byte_count, changed
    finally:
        os.close(fd)


def inventory(root_path: str) -> dict:
    root = _safe_root(root_path)
    records = []
    errors = []
    stack = [root]

    while stack:
        directory = stack.pop()
        try:
            with os.scandir(directory) as iterator:
                entries = sorted(iterator, key=lambda item: (item.name.casefold(), item.name))
        except OSError as exc:
            rel = directory.relative_to(root).as_posix()
            errors.append({"path": "." if rel == "." else rel,
                           "error": type(exc).__name__})
            continue

        child_dirs = []
        for entry in entries:
            path = Path(entry.path)
            rel = path.relative_to(root).as_posix()
            try:
                st = entry.stat(follow_symlinks=False)
            except OSError as exc:
                records.append({"path": rel, "kind": "unreadable", "status": "error",
                                "error": type(exc).__name__})
                continue

            if is_link_or_reparse(st):
                records.append({"path": rel, "kind": "link_or_reparse_point",
                                "status": "not_followed"})
            elif stat.S_ISDIR(st.st_mode):
                records.append({"path": rel, "kind": "directory", "status": "listed"})
                child_dirs.append(path)
            elif stat.S_ISREG(st.st_mode):
                row = {"path": rel, "kind": "file", "status": "hashed",
                       "size_bytes": st.st_size,
                       "mtime_ns": getattr(st, "st_mtime_ns", None)}
                try:
                    digest, byte_count, changed = _digest_file(path, st)
                    row["size_bytes"] = byte_count
                    row["sha256"] = digest
                    if changed:
                        row["status"] = "unstable_during_read"
                        row["error"] = "size_or_mtime_changed_during_hash"
                except OSError as exc:
                    row["status"] = "error"
                    row["error"] = type(exc).__name__
                records.append(row)
            else:
                records.append({"path": rel, "kind": "special", "status": "not_read"})

        # Reverse push preserves ascending depth-first traversal; final sorting is explicit too.
        stack.extend(reversed(child_dirs))

    records.sort(key=lambda row: (row["path"].casefold(), row["path"]))
    errors.sort(key=lambda row: row["path"])
    groups = {}
    for row in records:
        if row.get("kind") == "file" and row.get("status") == "hashed" and row.get("sha256"):
            groups.setdefault((row["size_bytes"], row["sha256"]), []).append(row["path"])
    duplicates = [
        {"size_bytes": size, "sha256": digest, "paths": sorted(paths, key=lambda p: (p.casefold(), p))}
        for (size, digest), paths in groups.items() if len(paths) > 1
    ]
    duplicates.sort(key=lambda group: (group["sha256"], group["size_bytes"]))
    counts = {
        "records": len(records),
        "regular_files": sum(row.get("kind") == "file" for row in records),
        "hashed_files": sum(row.get("kind") == "file" and row.get("status") == "hashed" for row in records),
        "unstable_files": sum(row.get("status") == "unstable_during_read" for row in records),
        "unreadable_or_error_records": sum(row.get("status") == "error" for row in records) + len(errors),
        "link_or_reparse_points_not_followed": sum(row.get("kind") == "link_or_reparse_point" for row in records),
        "special_records_not_read": sum(row.get("kind") == "special" for row in records),
        "exact_duplicate_groups": len(duplicates),
    }
    return {"scope": root.name or ".", "read_only": True, "records": records,
            "directory_errors": errors, "exact_byte_duplicate_groups": duplicates,
            "summary": counts,
            "limitations": ["SHA-256 proves byte identity only, not semantic identity or version order.",
                            "Filesystem timestamps are not publication or experimental dates.",
                            "No file content was interpreted or executed."]}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True, help="explicit research-file directory to inventory")
    args = parser.parse_args(argv)
    try:
        result = inventory(args.root)
    except (OSError, ValueError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False))
        return 2
    is_ok = (result["summary"]["unreadable_or_error_records"] == 0 and
             result["summary"]["unstable_files"] == 0)
    print(json.dumps({"ok": is_ok, **result}, ensure_ascii=False,
                     sort_keys=True, allow_nan=False))
    return 0 if is_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
