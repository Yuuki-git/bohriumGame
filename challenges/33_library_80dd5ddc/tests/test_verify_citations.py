#!/usr/bin/env python3
"""Synthetic-only tests for literal evidence-anchor validation."""
from __future__ import annotations

import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("verify_citations", ROOT / "scripts" / "verify_citations.py")
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class CitationVerificationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.source = self.root / "evidence.txt"
        self.source.write_text("synthetic header\nExact synthetic result quote.\nsynthetic footer\n", encoding="utf-8")
        self.digest = hashlib.sha256(self.source.read_bytes()).hexdigest()
        self.ledger = {
            "case_id": "SYNTHETIC-ONLY",
            "sources": [{"source_id": "SYN-S1", "path": "evidence.txt", "sha256": self.digest}],
            "claims": [{"claim_id": "SYN-C1", "text": "Synthetic claim.", "evidence_ids": [
                {"evidence_id": "SYN-E1", "source_id": "SYN-S1", "start_line": 2,
                 "end_line": 2, "quote": "Exact synthetic result quote."}
            ]}],
        }

    def tearDown(self):
        self.temp.cleanup()

    def test_valid_synthetic_quote_hash_and_line_range(self):
        report = MODULE.validate(self.ledger, self.root)
        self.assertEqual(report["case_id"], "SYNTHETIC-ONLY")
        self.assertTrue(report["verified_evidence_anchors"][0]["literal_quote_match"])
        self.assertFalse(report["semantic_entailment_independently_verified"])

    def test_stale_sha256_rejected(self):
        self.ledger["sources"][0]["sha256"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "SHA-256 mismatch"):
            MODULE.validate(self.ledger, self.root)

    def test_quote_outside_anchored_lines_rejected(self):
        self.ledger["claims"][0]["evidence_ids"][0]["quote"] = "synthetic footer"
        with self.assertRaisesRegex(ValueError, "quote not found"):
            MODULE.validate(self.ledger, self.root)

    def test_zero_or_reversed_line_range_rejected(self):
        ref = self.ledger["claims"][0]["evidence_ids"][0]
        ref["start_line"], ref["end_line"] = 0, 1
        with self.assertRaisesRegex(ValueError, "one-based inclusive"):
            MODULE.validate(self.ledger, self.root)
        ref["start_line"], ref["end_line"] = 3, 2
        with self.assertRaisesRegex(ValueError, "one-based inclusive"):
            MODULE.validate(self.ledger, self.root)

    def test_path_traversal_and_unknown_source_rejected(self):
        self.ledger["sources"][0]["path"] = "../outside.txt"
        with self.assertRaisesRegex(ValueError, "stay relative"):
            MODULE.validate(self.ledger, self.root)
        self.ledger["sources"][0]["path"] = "evidence.txt"
        self.ledger["claims"][0]["evidence_ids"][0]["source_id"] = "UNKNOWN"
        with self.assertRaisesRegex(ValueError, "unknown source_id"):
            MODULE.validate(self.ledger, self.root)
        self.ledger["claims"][0]["evidence_ids"][0]["source_id"] = ["SYN-S1"]
        with self.assertRaisesRegex(ValueError, "nonempty source_id"):
            MODULE.validate(self.ledger, self.root)

    def test_duplicate_evidence_and_empty_claim_are_rejected(self):
        refs = self.ledger["claims"][0]["evidence_ids"]
        refs.append(dict(refs[0]))
        with self.assertRaisesRegex(ValueError, "duplicate evidence references"):
            MODULE.validate(self.ledger, self.root)
        self.ledger["claims"][0]["evidence_ids"] = []
        with self.assertRaisesRegex(ValueError, "at least one evidence"):
            MODULE.validate(self.ledger, self.root)

    def test_duplicate_json_key_rejected(self):
        with self.assertRaisesRegex(ValueError, "duplicate JSON key"):
            json.loads('{"case_id":"a","case_id":"b"}', object_pairs_hook=MODULE.unique_object)

    def test_symlink_source_rejected_when_supported(self):
        target = self.root / "target.txt"
        target.write_text("synthetic target\n", encoding="utf-8")
        alias = self.root / "alias.txt"
        try:
            alias.symlink_to(target)
        except (OSError, NotImplementedError):
            self.skipTest("symlink creation unavailable")
        self.ledger["sources"][0]["path"] = "alias.txt"
        self.ledger["sources"][0]["sha256"] = hashlib.sha256(target.read_bytes()).hexdigest()
        with self.assertRaisesRegex(ValueError, "symlink or reparse"):
            MODULE.validate(self.ledger, self.root)


if __name__ == "__main__":
    unittest.main(verbosity=2)
