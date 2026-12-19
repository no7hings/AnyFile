import os
import shutil
import unittest
import uuid
from pathlib import Path

from anyfile.db import Database

AGENT_ROOT = Path(__file__).resolve().parents[2] / ".agent"
TEST_TMP_ROOT = AGENT_ROOT / "tests"


class FavoriteStorageTests(unittest.TestCase):
    def setUp(self) -> None:
        TEST_TMP_ROOT.mkdir(parents=True, exist_ok=True)
        self.tmp = TEST_TMP_ROOT / f"anyfile-favorites-{os.getpid()}-{uuid.uuid4().hex[:10]}"
        self.tmp.mkdir()
        self.db_path = self.tmp / "favorites.sqlite"
        self.db = Database(self.db_path)
        self.db.sync(
            [
                {
                    "id": "file-1",
                    "root": r"C:\Files",
                    "rel": "video.mp4",
                    "name": "video.mp4",
                    "folder": ".",
                    "ext": ".mp4",
                    "kind": "video",
                    "size": 1024,
                    "mtime": 1_707_000_000.0,
                }
            ]
        )

    def tearDown(self) -> None:
        self.db.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_favorite_can_be_added_and_removed(self) -> None:
        self.assertEqual(set(), self.db.favorite_ids())
        self.assertTrue(self.db.set_favorite("file-1", True))
        self.assertEqual({"file-1"}, self.db.favorite_ids())
        self.assertTrue(self.db.set_favorite("file-1", False))
        self.assertEqual(set(), self.db.favorite_ids())

    def test_favorite_survives_database_reopen(self) -> None:
        self.assertTrue(self.db.set_favorite("file-1", True))
        self.db.close()
        self.db = Database(self.db_path)
        self.assertEqual({"file-1"}, self.db.favorite_ids())

    def test_unknown_file_cannot_be_favorited(self) -> None:
        self.assertFalse(self.db.set_favorite("missing", True))
        self.assertEqual(set(), self.db.favorite_ids())


if __name__ == "__main__":
    unittest.main()
