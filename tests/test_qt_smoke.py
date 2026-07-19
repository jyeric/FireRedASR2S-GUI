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
from fireredasr_gui.services import BackendRouter, MockBackend, ResultExporter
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
        self.demo_backend = MockBackend(delay=0.001)
        self.backend = BackendRouter(MockBackend(delay=0), self.demo_backend)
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
        seen_text = []
        page.result_edit.textChanged.connect(lambda: seen_text.append(page.result_edit.toPlainText()))
        page.start_queue()
        self.assertTrue(self.wait_until(lambda: next(iter(page.tasks.values())).status == TaskStatus.COMPLETED))
        task = next(iter(page.tasks.values()))
        self.assertIn("qt-smoke", task.result.text)
        self.assertTrue(any("部分演示结果" in text for text in seen_text), seen_text)
        self.assertTrue(self.database.get_task(task.id).result)

    def test_precision_control_is_prominent_and_persisted(self):
        page = self.window.model_page
        fp16_index = page.precision_combo.findData("fp16")
        page.precision_combo.setCurrentIndex(fp16_index)
        self.assertTrue(self.context.config.asr_use_half)
        self.assertEqual(self.context.config.asr_precision, "fp16")
        self.assertTrue(self.context.settings_store.load().asr_use_half)
        self.assertEqual(self.context.settings_store.load().asr_precision, "fp16")
        self.assertIn("FP16", page.precision_hint.text())
        self.window._show_page(3)
        self.assertEqual(self.window.settings_page.controls["asr_precision"].currentData(), "fp16")

    def test_unload_button_clears_loaded_pipeline_and_ui(self):
        page = self.window.model_page
        page.demo_button.click()
        self.assertTrue(self.wait_until(lambda: self.backend.loaded_pipeline is not None))
        self.assertTrue(self.wait_until(page.unload_button.isEnabled))
        page.unload_button.click()
        self.assertTrue(self.wait_until(lambda: self.backend.loaded_pipeline is None))
        self.assertTrue(self.wait_until(lambda: "未加载" in page.pipeline_state.text()))
        self.assertFalse(page.unload_button.isEnabled())


if __name__ == "__main__":
    unittest.main()
