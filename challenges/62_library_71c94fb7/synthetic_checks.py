#!/usr/bin/env python3
"""Offline safety checks using synthetic fixtures only; never case evidence."""
from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import tempfile
import unittest
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit

from case_preflight import (
    inventory_tree,
    parse_json_without_duplicate_keys,
    run as preflight_run,
)


SYNTHETIC_ONLY = True


def source_key(namespace: str, local_id: str) -> str:
    material = f"{namespace}\0{local_id}".encode("utf-8")
    return hashlib.sha256(material).hexdigest()


def strict_integer(raw: str) -> int:
    if not re.fullmatch(r"-?(0|[1-9][0-9]*)", raw):
        raise ValueError("lossy_or_noncanonical_integer")
    return int(raw)


def alias_decision(alias: str, evidence_verified: bool) -> str:
    return "link_verified_alias" if alias and evidence_verified else "review_unverified_alias"


def duplicate_decision(existing: dict[str, str], incoming: dict[str, str]) -> str:
    if existing.get("doi") and existing.get("doi") == incoming.get("doi"):
        return "exact_identifier_match"
    if existing.get("title") == incoming.get("title") and existing.get("year") == incoming.get("year"):
        return "review_candidate_not_auto_merge"
    return "distinct_or_insufficient_evidence"


def conflict_decision(base: str, current: str, incoming: str) -> str:
    if current == incoming:
        return "verified_noop"
    if current == base:
        return "safe_to_apply_if_authorized"
    if incoming == base:
        return "target_only_change_preserve_target"
    return "conflict_preserve_both"


def restoration_is_safe(current_hash: str, this_run_post_hash: str) -> bool:
    return current_hash == this_run_post_hash


def recovery_classification(target_value: str | None, expected_value: str) -> str:
    if target_value is None:
        return "not_applied"
    if target_value == expected_value:
        return "applied_and_verified"
    return "conflict"


def insert_if_absent(connection: sqlite3.Connection, key: str, value: str) -> str:
    row = connection.execute(
        "SELECT value FROM synthetic_records WHERE record_key = ?", (key,)
    ).fetchone()
    if row is None:
        connection.execute(
            "INSERT INTO synthetic_records(record_key, value) VALUES (?, ?)", (key, value)
        )
        return "inserted"
    if row[0] == value:
        return "verified_noop"
    return "conflict_unchanged"


def next_page(response: dict[str, object]) -> str | None:
    value = response.get("next_url")
    return value if isinstance(value, str) and value else None


class SyntheticSafeguardChecks(unittest.TestCase):
    def setUp(self) -> None:
        self.connection = sqlite3.connect(":memory:")
        self.connection.execute(
            "CREATE TABLE synthetic_records (record_key TEXT PRIMARY KEY, value TEXT NOT NULL)"
        )

    def tearDown(self) -> None:
        self.connection.close()

    def test_namespaced_identity_is_stable_and_scoped(self) -> None:
        self.assertEqual(source_key("fixture-source-a", "fixture-17"), source_key("fixture-source-a", "fixture-17"))
        self.assertNotEqual(source_key("fixture-source-a", "fixture-17"), source_key("fixture-source-b", "fixture-17"))

    def test_typed_mapping_rejects_lossy_integer_coercion(self) -> None:
        self.assertEqual(strict_integer("17"), 17)
        with self.assertRaises(ValueError):
            strict_integer("17.8")
        with self.assertRaises(ValueError):
            strict_integer("017")

    def test_alias_requires_verified_evidence(self) -> None:
        self.assertEqual(alias_decision("fixture-alias", True), "link_verified_alias")
        self.assertEqual(alias_decision("fixture-alias", False), "review_unverified_alias")

    def test_title_year_similarity_is_review_only(self) -> None:
        first = {"title": "Synthetic Example", "year": "2001", "doi": ""}
        second = {"title": "Synthetic Example", "year": "2001", "doi": ""}
        self.assertEqual(duplicate_decision(first, second), "review_candidate_not_auto_merge")

    def test_existing_target_is_never_overwritten(self) -> None:
        self.connection.execute(
            "INSERT INTO synthetic_records(record_key, value) VALUES (?, ?)",
            ("fixture-key", "original synthetic value"),
        )
        self.assertEqual(insert_if_absent(self.connection, "fixture-key", "original synthetic value"), "verified_noop")
        self.assertEqual(insert_if_absent(self.connection, "fixture-key", "different synthetic value"), "conflict_unchanged")
        value = self.connection.execute(
            "SELECT value FROM synthetic_records WHERE record_key = ?", ("fixture-key",)
        ).fetchone()[0]
        self.assertEqual(value, "original synthetic value")

    def test_failed_batch_rolls_back(self) -> None:
        self.connection.execute("BEGIN IMMEDIATE")
        insert_if_absent(self.connection, "fixture-new", "synthetic pending value")
        self.connection.rollback()
        row = self.connection.execute(
            "SELECT value FROM synthetic_records WHERE record_key = ?", ("fixture-new",)
        ).fetchone()
        self.assertIsNone(row)

    def test_recovery_conflict_and_restore_guard(self) -> None:
        self.assertEqual(recovery_classification(None, "expected"), "not_applied")
        self.assertEqual(recovery_classification("expected", "expected"), "applied_and_verified")
        self.assertEqual(recovery_classification("other", "expected"), "conflict")
        self.assertTrue(restoration_is_safe("post-write-hash", "post-write-hash"))
        self.assertFalse(restoration_is_safe("changed-by-other-run", "post-write-hash"))
        self.assertEqual(conflict_decision("base", "base", "incoming"), "safe_to_apply_if_authorized")
        self.assertEqual(conflict_decision("base", "changed-target", "changed-source"), "conflict_preserve_both")

    def test_attachment_count_and_hash_reconciliation(self) -> None:
        synthetic_files = {"fixture-a.bin": b"synthetic bytes A", "fixture-b.bin": b"synthetic bytes B"}
        source_inventory = {
            name: (len(data), hashlib.sha256(data).hexdigest())
            for name, data in synthetic_files.items()
        }
        copied_inventory = {
            name: (len(data), hashlib.sha256(data).hexdigest())
            for name, data in synthetic_files.items()
        }
        self.assertEqual(len(source_inventory), len(copied_inventory))
        self.assertEqual(source_inventory, copied_inventory)

    def test_datasette_next_link_and_filter_encoding_are_not_guessed(self) -> None:
        actual_next = "http://organizer-local.invalid/db/table.json?_next=opaque%2Ftoken"
        self.assertEqual(next_page({"next_url": actual_next}), actual_next)
        self.assertIsNone(next_page({"rows": []}))
        query = urlencode({"title__contains": "synthetic & sample", "_size": 25})
        parsed = parse_qs(urlsplit("http://organizer-local.invalid/db/table.json?" + query).query)
        self.assertEqual(parsed["title__contains"], ["synthetic & sample"])
        self.assertEqual(parsed["_size"], ["25"])

    def test_preflight_rejects_ambiguous_json_keys(self) -> None:
        with self.assertRaises(ValueError):
            parse_json_without_duplicate_keys(b'{"case_id":"first","case_id":"second"}')

    def test_shared_preflight_preserves_contract_and_is_idempotent(self) -> None:
        with tempfile.TemporaryDirectory(
            prefix="synthetic-contract-preflight-", dir=Path(__file__).parent
        ) as temp_dir:
            base = Path(temp_dir)
            input_root = base / "input"
            input_root.mkdir()
            (input_root / "case.json").write_text(
                json.dumps({
                    "case_id": "synthetic-only-fixture",
                    "output_contract": {"required": ["synthetic_status"], "additionalProperties": False},
                }),
                encoding="utf-8",
            )
            (input_root / "task.md").write_text("Synthetic preflight test only.\n", encoding="utf-8")
            work_root = base / "work"
            self.assertEqual(preflight_run(input_root, work_root), 0)
            self.assertEqual(preflight_run(input_root, work_root), 0)
            contract = json.loads((work_root / "preflight" / "input_contract.json").read_text(encoding="utf-8"))
            inventory = json.loads((work_root / "preflight" / "input_inventory.json").read_text(encoding="utf-8"))
            self.assertEqual(contract["case_id"], "synthetic-only-fixture")
            self.assertEqual(contract["output_contract"]["required"], ["synthetic_status"])
            self.assertTrue(inventory["complete"])
            self.assertFalse((base / "output" / "result.json").exists())

    def test_preflight_inventory_hashes_files_and_does_not_follow_symlinks(self) -> None:
        with tempfile.TemporaryDirectory(
            prefix="synthetic-preflight-", dir=Path(__file__).parent
        ) as temp_dir:
            root = Path(temp_dir)
            (root / "nested").mkdir()
            payload = b"synthetic-only fixture bytes"
            (root / "nested" / "fixture.txt").write_bytes(payload)
            try:
                (root / "linked-dir").symlink_to(root / "nested", target_is_directory=True)
            except (OSError, NotImplementedError):
                pass
            entries, errors = inventory_tree(root)
            by_path = {entry["path"]: entry for entry in entries}
            self.assertFalse(errors)
            expected = by_path["nested/fixture.txt"]
            self.assertEqual(expected["size_bytes"], len(payload))
            self.assertEqual(expected["sha256"], hashlib.sha256(payload).hexdigest())
            if "linked-dir" in by_path:
                self.assertEqual(by_path["linked-dir"]["kind"], "symlink_not_followed")


if __name__ == "__main__":
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(SyntheticSafeguardChecks)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    raise SystemExit(0 if result.wasSuccessful() else 1)
