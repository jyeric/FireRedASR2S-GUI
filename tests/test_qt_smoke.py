import os
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt, QThreadPool
from PySide6.QtWidgets import QApplication, QStyle, QStyleOptionButton

from fireredasr_gui.domain.config import AppConfig, PARAMETER_SPECS
from fireredasr_gui.domain.models import ModelRecord, ModelType
from fireredasr_gui.domain.tasks import TaskRecord, TaskResult, TaskStatus
from fireredasr_gui.infrastructure import AppDatabase, AppPaths, SettingsStore
from fireredasr_gui.services import ResultExporter
from fireredasr_gui.services.mock_backend import MockBackend
from fireredasr_gui.services.model_service import ModelValidator
from fireredasr_gui.ui.main_window import MainWindow
from fireredasr_gui.ui.styles import APP_STYLE, _CHECK_ICON


class QtSmokeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setStyle("Fusion")

    def setUp(self):
        self.previous_stylesheet = self.app.styleSheet()
        self.app.setStyleSheet(APP_STYLE)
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
            config=AppConfig(
                enable_vad=False,
                enable_lid=False,
                enable_punc=False,
                output_dir=str(paths.export_dir),
            ),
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
        self.app.setStyleSheet(self.previous_stylesheet)

    def wait_until(self, predicate, timeout=3.0):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            self.app.processEvents()
            if predicate():
                return True
            time.sleep(0.005)
        self.app.processEvents()
        return bool(predicate())

    def load_test_pipeline(self) -> ModelRecord:
        model_root = Path(self.temporary.name) / "test-aed"
        for relative in ModelValidator.REQUIRED_FILES[ModelType.AED]:
            path = model_root / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.touch()
        model = ModelRecord(
            "测试 AED",
            ModelType.AED,
            str(model_root),
            validation_state="valid",
            validation_message="目录结构校验通过",
        )
        self.database.save_model(model)
        page = self.window.model_page
        page.refresh_models()
        page.pipeline_combos["asr"].setCurrentIndex(
            page.pipeline_combos["asr"].findData(model.id)
        )
        page.load_button.click()
        self.assertTrue(self.wait_until(lambda: self.backend.loaded_pipeline is not None))
        return model

    def test_window_starts_on_model_page_with_all_parameter_controls(self):
        self.assertTrue(self.window.isVisible())
        self.assertEqual(self.window.pages.currentIndex(), 0)
        self.assertEqual(set(self.window.settings_page.controls), {spec.key for spec in PARAMETER_SPECS})
        self.assertEqual(self.window.windowTitle(), "FireRedASR2S GUI")

    def test_model_page_scrolls_instead_of_compressing_precision_controls(self):
        self.window.resize(1000, 700)
        self.window._show_page(0)
        self.app.processEvents()
        page = self.window.model_page

        self.assertGreater(page.model_scroll.verticalScrollBar().maximum(), 0)
        self.assertEqual(
            page.model_scroll.horizontalScrollBarPolicy(),
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff,
        )
        self.assertGreaterEqual(page.precision_panel.height(), 84)
        self.assertLess(
            page.precision_combo.geometry().bottom(),
            page.precision_hint.geometry().top(),
        )
        self.assertGreaterEqual(page.model_table.height(), 170)
        self.assertEqual(page.catalog_table.height(), 190)

    def test_settings_background_and_checkbox_have_explicit_styles(self):
        self.window.resize(1000, 700)
        self.window._show_page(3)
        page = self.window.settings_page
        page.advanced_toggle.setChecked(True)
        self.app.processEvents()

        self.assertEqual(page.settings_content.objectName(), "settingsContent")
        self.assertTrue(page.settings_content.testAttribute(Qt.WidgetAttribute.WA_StyledBackground))
        checkbox = page.controls["asr_use_gpu"]
        option = QStyleOptionButton()
        checkbox.initStyleOption(option)
        indicator = checkbox.style().subElementRect(
            QStyle.SubElement.SE_CheckBoxIndicator,
            option,
            checkbox,
        )
        self.assertGreaterEqual(indicator.width(), 18)
        self.assertGreaterEqual(indicator.height(), 18)
        self.assertTrue(Path(_CHECK_ICON).is_file())
        self.assertIn(_CHECK_ICON, APP_STYLE)

    def test_load_and_queue_end_to_end(self):
        self.load_test_pipeline()
        self.assertTrue(self.wait_until(
            lambda: "测试 AED" in self.window.transcription_page.model_badge.text()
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
        self.assertTrue(any("部分测试结果" in text for text in seen_text), seen_text)
        self.assertTrue(self.database.get_task(task.id).result)
        self.assertTrue(page.export_button.isEnabled())
        self.assertEqual(page.export_button.objectName(), "primary")
        self.assertIn("导出", page.export_button.text())

        export_dir = Path(self.temporary.name) / "transcription-export"
        export_dir.mkdir()
        with (
            patch(
                "fireredasr_gui.ui.pages.transcription_page.QFileDialog.getExistingDirectory",
                return_value=str(export_dir),
            ),
            patch("fireredasr_gui.ui.pages.transcription_page.QMessageBox.information"),
        ):
            page.export_button.click()
        self.assertTrue((export_dir / "qt-smoke.ass").is_file())
        self.assertTrue((export_dir / "qt-smoke.json").is_file())

    def test_history_shows_timeline_and_exports_saved_result(self):
        source = Path(self.temporary.name) / "saved-history.wav"
        source.touch()
        task = TaskRecord(str(source))
        task.transition(TaskStatus.RUNNING)
        task.result = TaskResult(
            text="历史结果。",
            duration_s=2.5,
            sentences=[{
                "start_ms": 120,
                "end_ms": 2180,
                "text": "历史结果。",
                "asr_confidence": 0.91,
                "lang": "zh mandarin",
            }],
            words=[{"start_ms": 120, "end_ms": 500, "text": "历史"}],
            vad_segments_ms=[[120, 2180]],
        )
        task.transition(TaskStatus.COMPLETED)
        self.database.save_task(task)

        page = self.window.history_page
        page.refresh()
        page.table.selectRow(0)
        self.app.processEvents()
        self.assertTrue(page.export_button.isEnabled())
        self.assertEqual(page.export_button.objectName(), "primary")
        self.assertEqual(page.timeline_table.rowCount(), 1)
        self.assertEqual(page.timeline_table.item(0, 0).text(), "00:00:00.120")
        self.assertEqual(page.timeline_table.item(0, 1).text(), "00:00:02.180")
        self.assertIn("句段：1 条", page.detail.toPlainText())

        export_dir = Path(self.temporary.name) / "history-export"
        export_dir.mkdir()
        with (
            patch(
                "fireredasr_gui.ui.pages.history_page.QFileDialog.getExistingDirectory",
                return_value=str(export_dir),
            ),
            patch("fireredasr_gui.ui.pages.history_page.QMessageBox.information"),
        ):
            page.export_button.click()
        self.assertTrue((export_dir / "saved-history.ass").is_file())
        self.assertTrue((export_dir / "saved-history.json").is_file())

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
        self.load_test_pipeline()
        self.assertTrue(self.wait_until(page.unload_button.isEnabled))
        page.unload_button.click()
        self.assertTrue(self.wait_until(lambda: self.backend.loaded_pipeline is None))
        self.assertTrue(self.wait_until(lambda: "未加载" in page.pipeline_state.text()))
        self.assertFalse(page.unload_button.isEnabled())


if __name__ == "__main__":
    unittest.main()
