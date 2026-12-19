import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

from anyfile.library import _explorer_target, _windows_explorer_open


@unittest.skipUnless(sys.platform == "win32", "Windows explorer behavior")
class WindowsExplorerOpenTest(unittest.TestCase):
    def test_target_is_file_url_and_decodes_non_ascii(self):
        target = _explorer_target(Path(r"F:\.data\y\水菜丽\a b,c=d.mp4"))
        self.assertEqual(
            "file:///F:/.data/y/水菜丽/a%20b%2Cc%3Dd.mp4",
            target,
        )

    def test_target_keeps_literal_percent_encoded(self):
        target = _explorer_target(Path(r"C:\Temp\percent%file.txt"))
        self.assertIn("percent%25file.txt", target)

    def test_explorer_exit_code_one_is_success(self):
        class Process:
            def __init__(self):
                self.timeout = None

            def wait(self, timeout=None):
                self.timeout = timeout
                return 1

        process = Process()
        with patch("anyfile.library.subprocess.Popen", return_value=process) as popen:
            self.assertTrue(
                _windows_explorer_open(Path(r"F:\.data\y\sample.mp4"), select=True)
            )
        args = popen.call_args.args[0]
        self.assertEqual("explorer.exe", args[0])
        self.assertEqual("/select,", args[1])
        self.assertTrue(args[2].startswith("file:///F:/.data/y/"))
        self.assertEqual(10, process.timeout)

    def test_explorer_other_errors_are_failures(self):
        class Process:
            def wait(self, timeout=None):
                return 2

        with patch("anyfile.library.subprocess.Popen", return_value=Process()):
            self.assertFalse(
                _windows_explorer_open(Path(r"F:\.data\y\sample.mp4"))
            )

    def test_startup_timeout_counts_as_handoff(self):
        class Process:
            def wait(self, timeout=None):
                raise subprocess.TimeoutExpired(["explorer.exe"], timeout)

        with patch("anyfile.library.subprocess.Popen", return_value=Process()):
            self.assertTrue(
                _windows_explorer_open(Path(r"F:\.data\y\sample.mp4"))
            )


if __name__ == "__main__":
    unittest.main()
