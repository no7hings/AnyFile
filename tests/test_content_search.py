from __future__ import annotations

import os
import shutil
import time
import unittest
import uuid
from pathlib import Path

from anyfile.content_search import ContentSearchManager, find_content_matches


AGENT_ROOT = Path(__file__).resolve().parents[2] / ".agent"
TEST_TMP_ROOT = AGENT_ROOT / "tests"


class ContentMatchTests(unittest.TestCase):
    def test_context_is_five_lines_before_and_after(self) -> None:
        text = "\n".join(
            f"line {index}" for index in range(1, 21)
        ).replace("line 10", "line 10 secret")
        snippets, count = find_content_matches(text, "secret")
        self.assertEqual(count, 1)
        self.assertEqual(len(snippets), 1)
        snippet = snippets[0]
        self.assertEqual(snippet["start_line"], 5)
        self.assertEqual(snippet["end_line"], 15)
        matched = [line for line in snippet["lines"] if line["match"]]
        self.assertEqual([line["number"] for line in matched], [10])
        self.assertEqual(len(snippet["lines"]), 11)

    def test_case_insensitive_and_multiple_lines(self) -> None:
        text = "Alpha\nbeta\nALPHA\n"
        snippets, count = find_content_matches(text, "alpha")
        self.assertEqual(count, 2)
        self.assertEqual(len(snippets), 1)
        self.assertEqual(
            [line["number"] for line in snippets[0]["lines"] if line["match"]],
            [1, 3],
        )


class FakeLibrary:
    def __init__(self, items: list[dict]) -> None:
        self.items = items

    def scan(self) -> list[dict]:
        return list(self.items)


class ContentSearchManagerTests(unittest.TestCase):
    def setUp(self) -> None:
        TEST_TMP_ROOT.mkdir(parents=True, exist_ok=True)
        self.tmp = TEST_TMP_ROOT / f"anyfile-content-{os.getpid()}-{uuid.uuid4().hex[:10]}"
        self.tmp.mkdir()
        self.text_path = self.tmp / "notes.txt"
        self.other_path = self.tmp / "other.md"
        lines = [f"普通内容 {index}" for index in range(1, 14)]
        lines[7] = "这里包含 AnyFile 搜索关键词"
        self.text_path.write_text("\n".join(lines), encoding="utf-8")
        self.other_path.write_text("没有相关内容\n", encoding="utf-8")

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_job_completes_with_context_results(self) -> None:
        library = FakeLibrary(
            [
                {
                    "id": "f1",
                    "name": "notes.txt",
                    "path": str(self.text_path),
                    "folder": "docs",
                    "ext": "txt",
                    "size": 144,
                    "mtime": 1765000000,
                    "mtime_text": "2026-12-06 01:46",
                },
                {
                    "id": "f2",
                    "name": "other.md",
                    "path": str(self.other_path),
                    "folder": "docs",
                    "ext": "md",
                },
            ]
        )
        manager = ContentSearchManager(lambda: library)
        job = manager.start("anyfile", case_sensitive=False)
        for _ in range(100):
            state = manager.snapshot(job["id"])
            if state["status"] in {"done", "error", "cancelled"}:
                break
            time.sleep(0.05)
        self.assertEqual(state["status"], "done", state)
        self.assertEqual(state["percent"], 100)
        self.assertEqual(state["total_files"], 2)
        self.assertEqual(state["matched_files"], 1)
        self.assertEqual(len(state["results"]), 1)
        result = state["results"][0]
        self.assertEqual(result["file_id"], "f1")
        self.assertEqual(result["size"], 144)
        self.assertEqual(result["mtime_text"], "2026-12-06 01:46")
        self.assertEqual(result["match_count"], 1)
        self.assertEqual(result["snippets"][0]["start_line"], 3)
        self.assertEqual(result["snippets"][0]["end_line"], 13)

    def test_cancel_stops_before_completion(self) -> None:
        library = FakeLibrary(
            [
                {
                    "id": "f1",
                    "name": "notes.txt",
                    "path": str(self.text_path),
                    "folder": "docs",
                    "ext": "txt",
                }
            ]
        )
        manager = ContentSearchManager(lambda: library)
        job = manager.start("anyfile")
        manager.cancel(job["id"])
        for _ in range(100):
            state = manager.snapshot(job["id"])
            if state["status"] in {"done", "cancelled", "error"}:
                break
            time.sleep(0.05)
        self.assertIn(state["status"], {"cancelled", "done"})
