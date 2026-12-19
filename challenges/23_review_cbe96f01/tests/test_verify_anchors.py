#!/usr/bin/env python3
"""Synthetic anchor-helper tests; all evidence exists in temporary fixtures."""
from __future__ import annotations
import hashlib
import importlib.util
from pathlib import Path
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location("verify_anchors",ROOT/"scripts"/"verify_anchors.py")
module=importlib.util.module_from_spec(spec); spec.loader.exec_module(module)

class AnchorTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.root=Path(self.temp.name)
        self.source=self.root/"source.txt"
        self.source.write_text("synthetic source line one\nExact synthetic quote.\nsynthetic line three\n",encoding="utf-8")
        self.record={"id":"SYNTH-E1","file":"source.txt","sha256":hashlib.sha256(self.source.read_bytes()).hexdigest(),"start_line":2,"end_line":2,"quote":"Exact synthetic quote."}
        self.ledger={"case_id":"SYNTHETIC-ONLY","expected_claim_ids":["SYNTH-C1"],"evidence":[self.record],"claims":[{"id":"SYNTH-C1","evidence_ids":["SYNTH-E1"],"verdict":"unable_to_determine"}]}
    def tearDown(self): self.temp.cleanup()
    def test_exact_synthetic_anchor(self):
        out=module.verify(self.ledger,self.root)
        self.assertTrue(out["anchors"][0]["literal_quote_match"])
        self.assertFalse(out["semantic_support_independently_verified"])
    def test_stale_sha256_rejected(self):
        self.ledger["evidence"][0]["sha256"]="0"*64
        with self.assertRaisesRegex(ValueError,"SHA-256 changed"):
            module.verify(self.ledger,self.root)
    def test_quote_outside_line_rejected(self):
        self.ledger["evidence"][0]["quote"]="synthetic source line one"
        with self.assertRaisesRegex(ValueError,"does not occur"):
            module.verify(self.ledger,self.root)
    def test_missing_claim_coverage_rejected(self):
        self.ledger["claims"]=[]
        with self.assertRaisesRegex(ValueError,"coverage mismatch"):
            module.verify(self.ledger,self.root)
    def test_symlink_evidence_rejected_when_supported(self):
        alias=self.root/"alias.txt"
        try: alias.symlink_to(self.source)
        except (OSError,NotImplementedError): self.skipTest("symlink creation unavailable")
        self.ledger["evidence"][0]["file"]="alias.txt"
        self.ledger["evidence"][0]["sha256"]=hashlib.sha256(self.source.read_bytes()).hexdigest()
        with self.assertRaisesRegex(ValueError,"symlink forbidden"):
            module.verify(self.ledger,self.root)

if __name__=="__main__": unittest.main(verbosity=2)
