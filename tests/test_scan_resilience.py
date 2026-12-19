import unittest

from anyfile.library import _file_time_text


class ScanTimeResilienceTest(unittest.TestCase):
    def test_out_of_range_mtime_does_not_raise(self):
        # A real file in the test library has an mtime around year 28500.
        self.assertEqual("", _file_time_text(836705903057.6312))

    def test_normal_mtime_is_formatted(self):
        text = _file_time_text(1_707_000_000)
        self.assertRegex(text, r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}$")


if __name__ == "__main__":
    unittest.main()
