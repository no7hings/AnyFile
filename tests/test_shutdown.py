import os
import shutil
import sys
import threading
import time
import unittest
import uuid
from pathlib import Path

from anyfile.library import Library

AGENT_ROOT = Path(__file__).resolve().parents[2] / ".agent"
TEST_TMP_ROOT = AGENT_ROOT / "tests"


class ShutdownTests(unittest.TestCase):
    def setUp(self) -> None:
        TEST_TMP_ROOT.mkdir(parents=True, exist_ok=True)
        self.tmp = TEST_TMP_ROOT / f"anyfile-shutdown-{os.getpid()}-{uuid.uuid4().hex[:10]}"
        self.tmp.mkdir()
        self.root = self.tmp / "root"
        self.root.mkdir()
        self.library = Library(self.root, data_dir=self.tmp / "data", seed_root=False)

    def tearDown(self) -> None:
        try:
            self.library.close()
        except Exception:
            pass
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_close_kills_running_media_subprocess(self) -> None:
        result: dict = {}

        def run_child() -> None:
            try:
                result["value"] = self.library._run_child(
                    [sys.executable, "-c", "import time; time.sleep(30)"],
                    timeout=60,
                )
            except Exception as exc:  # noqa: BLE001
                result["error"] = exc

        worker = threading.Thread(target=run_child, daemon=True)
        worker.start()
        deadline = time.monotonic() + 5
        while not self.library._active_processes and time.monotonic() < deadline:
            time.sleep(0.02)
        self.assertTrue(self.library._active_processes)
        process = next(iter(self.library._active_processes))

        self.library.close()
        worker.join(timeout=5)

        self.assertFalse(worker.is_alive())
        self.assertIsNotNone(process.poll())
        self.assertIn("value", result)
        self.assertNotIn("error", result)


if __name__ == "__main__":
    unittest.main()
