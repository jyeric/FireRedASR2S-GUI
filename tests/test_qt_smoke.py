import os
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QThreadPool
from PySide6.QtWidgets import QApplication

from fireredasr_gui.domain.config import AppConfig, PARAMETER_SPECS
from fireredasr_gui.domain.tasks import TaskStatus
from fireredasr_gui.infrastructure import AppDatabase, AppPaths, SettingsStore
from fireredasr_gui.services import MockBackend, ResultExporter
from fireredasr_gui.ui.main_window import MainWindow


class QtSmokeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        root = Path(self.temporary.name)
        paths = AppPaths(
            data_dir=root,
            database_path=root / "history.sqlite3",
            settings_path=root / "settings.json",
            log_dir=root / "logs",
            export_dir=root / "output",
        )
        paths.ensure()
        self.database = AppDatabase(paths.database_path)
        self.backend = MockBackend(delay=0.001)
        self.context = SimpleNamespace(
            paths=paths,
            database=self.database,
            settings_store=SettingsStore(paths.settings_path),
            config=AppConfig(enable_vad=False, enable_lid=False, enable_punc=False),
            backend=self.backend,
            exporter=ResultExporter(),
        )
        self.window = MainWindow(self.context)
        self.window.show()
        self.app.processEvents()

    def tearDown(self):
        QThreadPool.globalInstance().waitForDone(3000)
        for _ in range(3):
            self.app.processEvents()
        self.window.close()
        self.window.deleteLater()
        self.app.processEvents()
        self.backend.shutdown()
        self.database.close()
        self.temporary.cleanup()

    def wait_until(self, predicate, timeout=3.0):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            self.app.processEvents()
            if predicate():
                return True
            time.sleep(0.005)
        self.app.processEvents()
        return bool(predicate())

    def test_window_starts_on_model_page_with_all_parameter_controls(self):
        self.assertTrue(self.window.isVisible())
        self.assertEqual(self.window.pages.currentIndex(), 0)
        self.assertEqual(set(self.window.settings_page.controls), {spec.key for spec in PARAMETER_SPECS})
        self.assertEqual(self.window.windowTitle(), "FireRedASR2S GUI")

    def test_demo_load_and_queue_end_to_end(self):
        self.window.model_page.demo_button.click()
        self.assertTrue(self.wait_until(
            lambda: "界面演示 AED" in self.window.transcription_page.model_badge.text()
        ))

        source = Path(self.temporary.name) / "qt-smoke.wav"
        source.touch()
        page = self.window.transcription_page
        page.add_files([source])
        self.assertEqual(len(page.tasks), 1)
        page.start_queue()
        self.assertTrue(self.wait_until(lambda: next(iter(page.tasks.values())).status == TaskStatus.COMPLETED))
        task = next(iter(page.tasks.values()))
        self.assertIn("qt-smoke", task.result.text)
        self.assertTrue(self.database.get_task(task.id).result)


if __name__ == "__main__":
    unittest.main()
