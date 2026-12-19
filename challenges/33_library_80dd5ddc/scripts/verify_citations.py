#!/usr/bin/env python3
"""Check literal citation anchors; does not judge claim entailment or truth."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import stat
import sys
from pathlib import Path


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON key: {key}")
        result[key] = value
    return result


def _regular_inside(root: Path, rel: str) -> Path:
    if not isinstance(rel, str) or not rel or "\\" in rel or "\x00" in rel:
        raise ValueError("source path must be a nonempty POSIX-relative path")
    relative = Path(rel)
    if relative.is_absolute() or any(part in ("", ".", "..") for part in rel.split("/")):
        raise ValueError("source path must stay relative to the declared root")
    current = root
    for part in relative.parts:
        current = current / part
        st = current.lstat()
        attrs = getattr(st, "st_file_attributes", 0)
        if stat.S_ISLNK(st.st_mode) or attrs & 0x0400:
            raise ValueError("symlink or reparse point in source path")
    resolved = current.resolve(strict=True)
    resolved.relative_to(root.resolve(strict=True))
    if not resolved.is_file():
        raise ValueError("source is not a regular file")
    return resolved


def validate(ledger: dict, root: Path) -> dict:
    if not isinstance(ledger, dict):
        raise ValueError("ledger root must be an object")
    case_id = ledger.get("case_id")
    if isinstance(case_id, bool) or not isinstance(case_id, (str, int)) or case_id == "":
        raise ValueError("case_id must preserve the actual nonempty string/integer ID")
    claims = ledger.get("claims")
    sources = ledger.get("sources")
    if not isinstance(claims, list) or not isinstance(sources, list):
        raise ValueError("claims and sources must be arrays")
    source_by_id = {}
    for source in sources:
        if not isinstance(source, dict):
            raise ValueError("source entries must be objects")
        sid, path = source.get("source_id"), source.get("path")
        if not isinstance(sid, str) or not sid or sid in source_by_id:
            raise ValueError("source_id values must be unique nonempty strings")
        if not isinstance(path, str) or not path:
            raise ValueError(f"source {sid} needs a relative path")
        source_by_id[sid] = source
    checked = []
    claim_ids = set()
    for claim in claims:
        if not isinstance(claim, dict):
            raise ValueError("claim entries must be objects")
        claim_id, text, refs = claim.get("claim_id"), claim.get("text"), claim.get("evidence_ids")
        if not isinstance(claim_id, str) or not claim_id or claim_id in claim_ids:
            raise ValueError("claim_id values must be unique nonempty strings")
        claim_ids.add(claim_id)
        if not isinstance(text, str) or not text.strip():
            raise ValueError(f"claim {claim_id} needs nonempty text")
        if not isinstance(refs, list) or not refs:
            raise ValueError(f"claim {claim_id} needs at least one evidence reference")
        evidence_ids = []
        for ref in refs:
            if not isinstance(ref, dict):
                raise ValueError(f"claim {claim_id} evidence entries must be objects")
            evidence_id = ref.get("evidence_id")
            if not isinstance(evidence_id, str) or not evidence_id:
                raise ValueError(f"claim {claim_id} evidence needs an evidence_id")
            evidence_ids.append(evidence_id)
        if len(set(evidence_ids)) != len(evidence_ids):
            raise ValueError(f"claim {claim_id} has duplicate evidence references")
        for ref in refs:
            eid, sid = ref.get("evidence_id"), ref.get("source_id")
            start, end, quote = ref.get("start_line"), ref.get("end_line"), ref.get("quote")
            if not isinstance(eid, str) or not eid:
                raise ValueError(f"claim {claim_id} evidence needs an evidence_id")
            if not isinstance(sid, str) or not sid:
                raise ValueError(f"claim {claim_id} evidence {eid} needs a nonempty source_id")
            if sid not in source_by_id:
                raise ValueError(f"claim {claim_id} refers to unknown source_id {sid!r}")
            if type(start) is not int or type(end) is not int or start < 1 or end < start:
                raise ValueError(f"claim {claim_id} evidence {eid} needs a valid one-based inclusive line range")
            if not isinstance(quote, str) or not quote.strip():
                raise ValueError(f"claim {claim_id} evidence {eid} needs a nonempty quote")
            source = source_by_id[sid]
            path = _regular_inside(root, source["path"])
            raw = path.read_bytes()
            digest = hashlib.sha256(raw).hexdigest()
            if source.get("sha256") != digest:
                raise ValueError(f"source SHA-256 mismatch for {sid}")
            text_source = raw.decode("utf-8")
            lines = text_source.splitlines()
            if end > len(lines):
                raise ValueError(f"claim {claim_id} evidence {eid} line range exceeds source")
            span = "\n".join(lines[start - 1:end])
            if quote not in span:
                raise ValueError(f"claim {claim_id} evidence {eid} quote not found in anchored lines")
            checked.append({"claim_id": claim_id, "evidence_id": eid, "source_id": sid,
                            "path": source["path"], "sha256": digest,
                            "start_line": start, "end_line": end,
                            "literal_quote_match": True})
    return {"case_id": case_id, "claims": len(claims), "sources": len(sources),
            "verified_evidence_anchors": checked,
            "semantic_entailment_independently_verified": False,
            "scope": "literal_quote_hash_line_range_and_path_integrity_only"}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ledger", type=Path, help="JSON ledger with claim/evidence anchors")
    parser.add_argument("--root", type=Path, required=True, help="root for relative source paths")
    args = parser.parse_args(argv)
    try:
        root = args.root.resolve(strict=True)
        if not root.is_dir() or args.root.is_symlink():
            raise ValueError("root must be a real directory, not a symlink")
        ledger_path = args.ledger.resolve(strict=True)
        if args.ledger.is_symlink():
            raise ValueError("ledger must not be a symlink")
        data = json.loads(ledger_path.read_text(encoding="utf-8"), object_pairs_hook=unique_object)
        report = validate(data, root)
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError, RecursionError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False))
        return 2
    print(json.dumps({"ok": True, **report}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
