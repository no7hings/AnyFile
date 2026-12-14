import re
import unittest

from anyfile.desktop_theme import QSS, QSS_LIGHT_MAP, themed_qss


class LightThemeTest(unittest.TestCase):
    def test_light_qss_has_no_merged_color_tokens(self):
        light = themed_qss(QSS, "light")
        invalid = re.findall(r"#[0-9a-fA-F]{9}", light)
        self.assertEqual([], invalid)
        self.assertNotIn("#111114fff", light)

    def test_light_button_uses_light_background(self):
        light = themed_qss(QSS, "light")
        self.assertIn(
            "QPushButton { min-height: 26px; background: #ffffff;",
            light,
        )
        self.assertIn(
            "QPushButton#primary { background: #6a559e; border-color: #5f4a8c; color: #ffffff;",
            light,
        )

    def test_light_button_disabled_primary_is_readable(self):
        light = themed_qss(QSS, "light")
        self.assertIn(
            "QPushButton#primary:disabled { background: #e6e0f4; border-color: #d9d9e2; color: #6b6b74;",
            light,
        )

    def test_light_map_replacement_does_not_reprocess_results(self):
        # #262626 maps to #ffffff; the #ffffff key must not rewrite that result again.
        self.assertEqual("#ffffff", QSS_LIGHT_MAP.get("#262626"))
        self.assertEqual("#111114", QSS_LIGHT_MAP.get("#ffffff"))


if __name__ == "__main__":
    unittest.main()
