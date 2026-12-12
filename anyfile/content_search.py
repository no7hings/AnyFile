"""当前空间文档内容搜索：后台任务、进度和带上下文的匹配结果。"""

from __future__ import annotations

import threading
import time
import uuid
from pathlib import Path
from typing import Callable

from .documents import DOCUMENT_EXTENSIONS, extract_document


DEFAULT_CONTEXT_LINES = 5
DEFAULT_MAX_RESULTS = 100
DEFAULT_MAX_SNIPPETS = 5
MAX_QUERY_LENGTH = 200


def _find_line_matches(line: str, needle: str) -> list[int]:
    positions: list[int] = []
    start = 0
    while True:
        index = line.find(needle, start)
        if index < 0:
            return positions
        positions.append(index)
        start = index + max(1, len(needle))


def find_content_matches(
    text: str,
    query: str,
    *,
    case_sensitive: bool = False,
    context_lines: int = DEFAULT_CONTEXT_LINES,
    max_snippets: int = DEFAULT_MAX_SNIPPETS,
) -> tuple[list[dict], int]:
    """返回 (片段列表, 总匹配次数)；每个片段包含匹配行前后 context_lines 行。"""
    if not text or not query:
        return [], 0
    lines = text.splitlines()
    if not lines:
        return [], 0
    context_lines = max(1, min(20, int(context_lines)))
    max_snippets = max(1, min(50, int(max_snippets)))
    if case_sensitive:
        needle = query
        haystack = lines
    else:
        needle = query.casefold()
        haystack = [line.casefold() for line in lines]

    match_count = 0
    match_lines: list[int] = []
    for index, line in enumerate(haystack):
        positions = _find_line_matches(line, needle)
        if positions:
            match_count += len(positions)
            match_lines.append(index)
    if not match_lines:
        return [], 0

    ranges: list[tuple[int, int]] = []
    for index in match_lines:
        start = max(0, index - context_lines)
        end = min(len(lines), index + context_lines + 1)
        if ranges and start <= ranges[-1][1]:
            ranges[-1] = (ranges[-1][0], max(ranges[-1][1], end))
        else:
            ranges.append((start, end))
    snippets = []
    for start, end in ranges[:max_snippets]:
        matched = {
            index for index in match_lines if start <= index < end
        }
        snippets.append(
            {
                "start_line": start + 1,
                "end_line": end,
                "lines": [
                    {
                        "number": index + 1,
                        "text": lines[index],
                        "match": index in matched,
                    }
                    for index in range(start, end)
                ],
            }
        )
    return snippets, match_count


class ContentSearchManager:
    """管理当前空间的内容搜索任务；任务完成后结果才可读取。"""

    def __init__(self, library_getter: Callable[[], object]):
        self._library_getter = library_getter
        self._jobs: dict[str, dict] = {}
        self._lock = threading.RLock()

    def start(
        self,
        query: str,
        *,
        case_sensitive: bool = False,
        max_results: int = DEFAULT_MAX_RESULTS,
    ) -> dict:
        query = str(query or "").strip()
        if not query:
            raise ValueError("请输入要搜索的内容")
        if len(query) > MAX_QUERY_LENGTH:
            raise ValueError(f"搜索内容不能超过 {MAX_QUERY_LENGTH} 个字符")
        max_results = max(1, min(200, int(max_results)))
        job_id = uuid.uuid4().hex
        job = {
            "id": job_id,
            "query": query,
            "case_sensitive": bool(case_sensitive),
            "status": "queued",
            "phase": "queued",
            "total_files": 0,
            "processed": 0,
            "matched_files": 0,
            "match_count": 0,
            "percent": 0,
            "results": [],
            "error": "",
            "truncated": False,
            "started_at": time.time(),
            "finished_at": 0.0,
            "_cancel": threading.Event(),
            "_max_results": max_results,
        }
        with self._lock:
            self._prune_locked()
            self._jobs[job_id] = job
        thread = threading.Thread(
            target=self._run,
            args=(job_id, job),
            name=f"content-search-{job_id[:8]}",
            daemon=True,
        )
        thread.start()
        return self.snapshot(job_id)

    def snapshot(self, job_id: str, *, include_results: bool = True) -> dict:
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None:
                raise KeyError(job_id)
            return self._snapshot_locked(job, include_results)

    def cancel(self, job_id: str) -> dict:
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None:
                raise KeyError(job_id)
            job["_cancel"].set()
            if job["status"] in {"queued", "running"}:
                job["status"] = "cancelling"
            return self._snapshot_locked(job, False)

    def cancel_all(self) -> None:
        with self._lock:
            for job in self._jobs.values():
                job["_cancel"].set()
                if job["status"] in {"queued", "running"}:
                    job["status"] = "cancelling"

    def _snapshot_locked(self, job: dict, include_results: bool) -> dict:
        return {
            "id": job["id"],
            "query": job["query"],
            "case_sensitive": job["case_sensitive"],
            "status": job["status"],
            "phase": job["phase"],
            "total_files": job["total_files"],
            "processed": job["processed"],
            "matched_files": job["matched_files"],
            "match_count": job["match_count"],
            "percent": job["percent"],
            "error": job["error"],
            "truncated": job["truncated"],
            "results": (
                list(job["results"])
                if include_results and job["status"] in {"done", "cancelled"}
                else []
            ),
            "started_at": job["started_at"],
            "finished_at": job["finished_at"],
        }

    def _prune_locked(self) -> None:
        if len(self._jobs) < 12:
            return
        finished = sorted(
            (
                (job["finished_at"], job_id)
                for job_id, job in self._jobs.items()
                if job["status"] in {"done", "error", "cancelled"}
            ),
            key=lambda item: item[0],
        )
        for _, job_id in finished[: max(1, len(self._jobs) - 8)]:
            self._jobs.pop(job_id, None)

    def _run(self, job_id: str, job: dict) -> None:
        try:
            library = self._library_getter()
            if library is None:
                raise RuntimeError("当前没有可用空间")
            with self._lock:
                if job["_cancel"].is_set():
                    self._finish(job, "cancelled")
                    return
                job["status"] = "running"
                job["phase"] = "scanning"

            items = library.scan()
            documents = [
                item
                for item in items
                if str(item.get("ext") or "").lower().lstrip(".")
                in DOCUMENT_EXTENSIONS
                and not item.get("is_dir")
            ]
            total = len(documents)
            with self._lock:
                job["total_files"] = total
                job["phase"] = "searching"
                if total == 0:
                    self._finish(job, "done")
                    return

            for index, item in enumerate(documents, 1):
                with self._lock:
                    if job["_cancel"].is_set():
                        self._finish(job, "cancelled")
                        return
                path = Path(item["path"])
                ext = str(item.get("ext") or "").lower().lstrip(".")
                try:
                    if not path.is_file():
                        continue
                    document = extract_document(path, ext)
                    text = str(document.get("text") or "")
                    snippets, count = find_content_matches(
                        text,
                        job["query"],
                        case_sensitive=job["case_sensitive"],
                    )
                except Exception:
                    snippets, count = [], 0
                if snippets:
                    with self._lock:
                        if len(job["results"]) >= job["_max_results"]:
                            job["truncated"] = True
                            job["processed"] = index
                            job["percent"] = 100
                            self._finish(job, "done")
                            return
                        job["results"].append(
                            {
                                "file_id": item.get("id", ""),
                                "name": item.get("name", path.name),
                                "path": str(path),
                                "folder": item.get("folder", ""),
                                "ext": ext,
                                "size": int(item.get("size") or 0),
                                "mtime": float(item.get("mtime") or 0),
                                "mtime_text": item.get("mtime_text", ""),
                                "match_count": count,
                                "snippets": snippets,
                            }
                        )
                        job["matched_files"] = len(job["results"])
                        job["match_count"] += count
                with self._lock:
                    job["processed"] = index
                    job["percent"] = int(index * 100 / max(1, total))
            with self._lock:
                job["percent"] = 100
                self._finish(job, "done")
        except Exception as exc:  # noqa: BLE001
            with self._lock:
                job["error"] = str(exc)
                self._finish(job, "error")

    def _finish(self, job: dict, status: str) -> None:
        job["status"] = status
        job["phase"] = status
        job["finished_at"] = time.time()
        if status != "done":
            job["percent"] = min(100, int(job.get("percent") or 0))
