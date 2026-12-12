from __future__ import annotations

import os
import shutil
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

from anyfile.spaces import SpaceManager

AGENT_ROOT = Path(__file__).resolve().parents[2] / ".agent"
TEST_TMP_ROOT = AGENT_ROOT / "tests"


class SpaceManagerTests(unittest.TestCase):
    def setUp(self) -> None:
        TEST_TMP_ROOT.mkdir(parents=True, exist_ok=True)
        self.tmp = TEST_TMP_ROOT / f"anyfile-spaces-{os.getpid()}-{uuid.uuid4().hex[:10]}"
        self.tmp.mkdir()
        self.root = self.tmp / "root"
        self.root.mkdir()
        (self.root / "hello.txt").write_text("hello", encoding="utf-8")
        self.data = self.tmp / "data"

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_spaces_use_separate_databases(self) -> None:
        with patch("anyfile.spaces.ensure_data_dir", return_value=self.data):
            manager = SpaceManager(initial_root=self.root)
            try:
                self.assertEqual(len(manager.scan()), 1)
                space = manager.create_space("电影")
                manager.activate(space["id"])
                self.assertEqual(manager.scan(), [])
                self.assertEqual(manager.db.tags(), [])
                self.assertEqual(manager.active_name(), "电影")
                manager.activate("default")
                self.assertEqual(len(manager.scan()), 1)
                self.assertTrue((self.data / "spaces" / space["id"] / "anyfile.db").is_file())

                manager.activate(space["id"])
                with self.assertRaises(ValueError):
                    manager.add_root(self.root)
            finally:
                manager.close()

    def test_rename_delete_and_default_protection(self) -> None:
        with patch("anyfile.spaces.ensure_data_dir", return_value=self.data):
            manager = SpaceManager(initial_root=self.root)
            try:
                space = manager.create_space("临时空间")
                manager.rename_space(space["id"], "改名空间")
                manager.activate(space["id"])
                result = manager.delete_space(space["id"])
                self.assertEqual(result["active"], "default")
                self.assertFalse(
                    (self.data / "spaces" / space["id"]).exists()
                )
                self.assertTrue(any((self.data / "spaces-trash").iterdir()))
                with self.assertRaises(ValueError):
                    manager.delete_space("default")
            finally:
                manager.close()

    def test_duplicate_space_name_is_rejected(self) -> None:
        with patch("anyfile.spaces.ensure_data_dir", return_value=self.data):
            manager = SpaceManager(initial_root=self.root)
            try:
                manager.create_space("工作")
                with self.assertRaises(ValueError):
                    manager.create_space("工作")
            finally:
                manager.close()


if __name__ == "__main__":
    unittest.main()
