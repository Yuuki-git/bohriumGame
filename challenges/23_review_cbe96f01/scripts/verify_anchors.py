#!/usr/bin/env python3
"""Verify literal anchors in a local UTF-8 evidence ledger; no semantic judgment."""
from __future__ import annotations
import argparse
import hashlib
import json
import os
from pathlib import Path


def unique(pairs):
    out = {}
    for key, value in pairs:
        if key in out:
            raise ValueError(f"duplicate JSON key: {key}")
        out[key] = value
    return out


def regular_inside(path: Path, root: Path) -> Path:
    if path.is_symlink():
        raise ValueError(f"symlink forbidden: {path}")
    resolved = path.resolve(strict=True)
    resolved.relative_to(root.resolve(strict=True))
    if not resolved.is_file():
        raise ValueError(f"not a regular file: {path}")
    return resolved


def verify(ledger: dict, root: Path) -> dict:
    if not isinstance(ledger, dict):
        raise ValueError("ledger root must be an object")
    case_id = ledger.get("case_id")
    if isinstance(case_id, bool) or not isinstance(case_id, (str, int)) or case_id == "":
        raise ValueError("case_id must preserve the actual nonempty string/integer ID")
    expected = ledger.get("expected_claim_ids")
    if not isinstance(expected, list) or any(not isinstance(x, str) or not x for x in expected):
        raise ValueError("expected_claim_ids must be nonempty strings")
    if len(set(expected)) != len(expected):
        raise ValueError("expected_claim_ids contains duplicates")
    evidence = ledger.get("evidence")
    claims = ledger.get("claims")
    if not isinstance(evidence, list) or not isinstance(claims, list):
        raise ValueError("evidence and claims must be arrays")
    evidence_by_id, claim_by_id = {}, {}
    checked = []
    for record in evidence:
        if not isinstance(record, dict):
            raise ValueError("evidence records must be objects")
        for key in ("id", "file", "sha256", "start_line", "end_line", "quote"):
            if key not in record:
                raise ValueError(f"evidence record missing {key}")
        if not isinstance(record["id"], str) or not record["id"] or record["id"] in evidence_by_id:
            raise ValueError("evidence IDs must be unique nonempty strings")
        if not isinstance(record["file"], str) or not record["file"]:
            raise ValueError("evidence file must be nonempty text")
        start, end = record["start_line"], record["end_line"]
        if type(start) is not int or type(end) is not int or start < 1 or end < start:
            raise ValueError(f"invalid one-based inclusive line range for {record['id']}")
        if not isinstance(record["quote"], str) or not record["quote"]:
            raise ValueError(f"empty quote for {record['id']}")
        path = regular_inside(root / record["file"], root)
        raw = path.read_bytes()
        text = raw.decode("utf-8")
        digest = hashlib.sha256(raw).hexdigest()
        if record["sha256"] != digest:
            raise ValueError(f"source SHA-256 changed for {record['id']}")
        lines = text.splitlines()
        if end > len(lines):
            raise ValueError(f"line range exceeds source for {record['id']}")
        span = "\n".join(lines[start-1:end])
        if record["quote"] not in span:
            raise ValueError(f"quote does not occur verbatim in anchored lines for {record['id']}")
        evidence_by_id[record["id"]] = record
        checked.append({"id":record["id"],"file":record["file"],"sha256":digest,
                        "start_line":start,"end_line":end,"literal_quote_match":True})
    allowed = {"fully_supported","partially_supported","not_supported","unable_to_determine"}
    for claim in claims:
        if not isinstance(claim, dict) or not isinstance(claim.get("id"), str) or not claim["id"]:
            raise ValueError("claim needs a nonempty id")
        if claim["id"] in claim_by_id:
            raise ValueError(f"duplicate claim ID {claim['id']}")
        refs = claim.get("evidence_ids")
        if not isinstance(refs, list) or not refs or not set(refs) <= set(evidence_by_id):
            raise ValueError(f"claim {claim['id']} has missing/unresolved evidence references")
        if claim.get("verdict") not in allowed:
            raise ValueError(f"claim {claim['id']} uses an unsupported local verdict")
        claim_by_id[claim["id"]] = claim
    if set(claim_by_id) != set(expected):
        raise ValueError(f"claim coverage mismatch: missing={sorted(set(expected)-set(claim_by_id))}, extra={sorted(set(claim_by_id)-set(expected))}")
    return {"case_id":case_id,"scope":"literal_anchor_integrity_only","evidence_records":len(checked),
            "claims":len(claims),"anchors":checked,
            "semantic_support_independently_verified":False,
            "note":"Passing confirms byte hashes, line ranges, and literal quote containment only; it does not verify the source document, quote relevance, verdict, severity, or official output contract."}


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ledger", type=Path)
    parser.add_argument("--root", type=Path, required=True)
    args=parser.parse_args(argv)
    try:
        root=args.root.resolve(strict=True)
        ledger_path=regular_inside(args.ledger, root)
        data=json.loads(ledger_path.read_text(encoding="utf-8"),object_pairs_hook=unique)
        report=verify(data,root)
    except (OSError,UnicodeError,json.JSONDecodeError,ValueError) as exc:
        print(json.dumps({"ok":False,"error":str(exc)},ensure_ascii=False))
        return 2
    print(json.dumps({"ok":True,**report},ensure_ascii=False,indent=2))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
