from __future__ import annotations

import os
import shutil
import unittest
import uuid
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPointF, QSettings, Qt
from PySide6.QtWidgets import QApplication, QWidget

from desktop import CirclePlayButton, PlayerWindow

AGENT_ROOT = Path(__file__).resolve().parents[2] / ".agent"
TEST_TMP_ROOT = AGENT_ROOT / "tests"


class PlayerUiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        TEST_TMP_ROOT.mkdir(parents=True, exist_ok=True)
        self.tmp = TEST_TMP_ROOT / f"anyfile-ui-{os.getpid()}-{uuid.uuid4().hex[:10]}"
        self.tmp.mkdir()
        self.settings = QSettings(str(self.tmp / "settings.ini"), QSettings.IniFormat)
        self.parent = QWidget()
        self.parent._settings = lambda: self.settings
        self.item = {
            "id": "ui-test",
            "name": "UI Test",
            "kind": "video",
            "path": "",
            "stream": "",
            "hasPrev": False,
            "hasNext": False,
            "queue": [],
        }
        self.player = PlayerWindow("http://127.0.0.1:1", self.item, self.parent)
        self.player.resize(900, 600)
        self.player.show()
        self.app.processEvents()

    def tearDown(self) -> None:
        self.player.close()
        self.player.deleteLater()
        self.parent.close()
        self.parent.deleteLater()
        self.app.processEvents()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_space_and_f_shortcuts_exist(self) -> None:
        self.assertEqual(self.player.play_shortcut.key(), Qt.Key_Space)
        self.assertEqual(self.player.maximize_shortcut.key(), Qt.Key_F)

    def test_f_maximizes_without_fullscreen(self) -> None:
        self.player.toggle_maximized()
        self.app.processEvents()
        self.assertTrue(self.player.isMaximized())
        self.assertFalse(self.player._fullscreen)
        self.player.toggle_maximized()
        self.app.processEvents()
        self.assertFalse(self.player.isMaximized())

    def test_fullscreen_resets_and_restores_zoom(self) -> None:
        self.player._video_zoom = 2.0
        self.player._video_pan.setX(50)
        self.player._video_pan.setY(20)
        self.player._layout_video_surface()
        self.player.set_fullscreen(True)
        self.app.processEvents()
        self.assertEqual(self.player._video_zoom, 1.0)
        self.assertEqual(self.player._video_pan, QPointF(0, 0))
        self.player.set_fullscreen(False)
        self.app.processEvents()
        self.assertEqual(self.player._video_zoom, 2.0)
        self.assertEqual(self.player._video_pan, QPointF(50, 20))

    def test_circle_button_has_fixed_size(self) -> None:
        button = CirclePlayButton()
        self.assertEqual(button.width(), 58)
        self.assertEqual(button.height(), 58)
        button.deleteLater()


if __name__ == "__main__":
    unittest.main()
