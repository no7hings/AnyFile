from __future__ import annotations

import os
import shutil
import time
import unittest
import uuid
import zipfile
from pathlib import Path

from anyfile import origin_allowed
from anyfile.db import Database
from anyfile.documents import extract_document
from anyfile.library import Library


AGENT_ROOT = Path(__file__).resolve().parents[2] / ".agent"
TEST_TMP_ROOT = AGENT_ROOT / "tests"


class TempDirCase(unittest.TestCase):
    def setUp(self) -> None:
        TEST_TMP_ROOT.mkdir(parents=True, exist_ok=True)
        self.tmp = TEST_TMP_ROOT / f"anyfile-tests-{os.getpid()}-{uuid.uuid4().hex[:10]}"
        self.tmp.mkdir()

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)


class OriginGuardTests(unittest.TestCase):
    def test_native_client_without_origin_is_allowed(self) -> None:
        self.assertTrue(origin_allowed(None, "127.0.0.1:8848", None))

    def test_same_origin_is_allowed(self) -> None:
        self.assertTrue(
            origin_allowed("http://127.0.0.1:8848", "127.0.0.1:8848", "same-origin")
        )

    def test_cross_site_and_other_origin_are_rejected(self) -> None:
        self.assertFalse(origin_allowed(None, "127.0.0.1:8848", "cross-site"))
        self.assertFalse(
            origin_allowed("http://127.0.0.1:9000", "127.0.0.1:8848", None)
        )
        self.assertFalse(origin_allowed("null", "127.0.0.1:8848", None))


class DocumentSafetyTests(TempDirCase):
    def test_binary_text_is_rejected(self) -> None:
        path = self.tmp / "binary.txt"
        path.write_bytes(b"hello\x00world")
        with self.assertRaises(ValueError):
            extract_document(path, "txt")

    def test_oversized_zip_entry_is_rejected(self) -> None:
        path = self.tmp / "large.docx"
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr(
                "word/document.xml",
                b"<root>" + b"x" * (17 * 1024 * 1024) + b"</root>",
            )
        with self.assertRaises(ValueError):
            extract_document(path, "docx")


class DedupeTests(TempDirCase):
    def test_large_files_with_same_head_and_tail_are_verified_by_full_hash(self) -> None:
        class FakeDB:
            def __init__(self, root: Path) -> None:
                self.root = root

            def roots(self):
                return [{"path": str(self.root), "dedupe": 1}]

        root = self.tmp
        size = 17 * 1024 * 1024
        head = b"H" * (1024 * 1024)
        tail = b"T" * (1024 * 1024)
        first = root / "first.bin"
        second = root / "second.bin"
        for path, middle in ((first, b"A"), (second, b"B")):
            with path.open("wb") as handle:
                handle.write(head)
                handle.seek(size - len(tail) - 1)
                handle.write(middle)
                handle.write(tail)

        library = object.__new__(Library)
        library.db = FakeDB(root)
        library._signature_cache = {}

        def entry(path: Path) -> dict:
            return {
                "id": path.name,
                "path": str(path),
                "size": path.stat().st_size,
                "mtime": path.stat().st_mtime,
                "root": str(root),
            }

        self.assertEqual(
            library._content_signature(entry(first)),
            library._content_signature(entry(second)),
        )
        self.assertEqual(len(library._dedupe_items([entry(first), entry(second)])), 2)


class DatabaseHistoryTests(TempDirCase):
    def test_transaction_rolls_back_all_writes(self) -> None:
        db = Database(self.tmp / "transaction.sqlite")
        try:
            with self.assertRaises(RuntimeError):
                with db.transaction():
                    db.add_tag("RollbackTag")
                    db.add_tag_group("RollbackGroup")
                    raise RuntimeError("force rollback")
            self.assertEqual(db.tags(), [])
            self.assertEqual(db.tag_groups(), [])
        finally:
            db._conn.close()

    def test_stale_ui_command_is_expired(self) -> None:
        db = Database(self.tmp / "commands.sqlite")
        try:
            command_id = db.enqueue_ui_command("refresh", {})
            self.assertEqual(db.claim_ui_command()["id"], command_id)
            with db._lock, db._conn:
                db._conn.execute(
                    "UPDATE ui_commands SET updated_at = ? WHERE id = ?",
                    (time.time() - 60, command_id),
                )
            self.assertIsNone(db.claim_ui_command())
            self.assertEqual(db.ui_command_status(command_id)["status"], "error")
        finally:
            db._conn.close()

    def test_prune_history_keeps_recent_rows(self) -> None:
        db = Database(self.tmp / "db.sqlite")
        try:
            for _ in range(10):
                db.bump_revision()
            db.prune_history(keep_changes=3)
            with db._lock:
                count = db._conn.execute("SELECT COUNT(*) FROM change_log").fetchone()[0]
            self.assertLessEqual(count, 4)
        finally:
            db._conn.close()


if __name__ == "__main__":
    unittest.main()
