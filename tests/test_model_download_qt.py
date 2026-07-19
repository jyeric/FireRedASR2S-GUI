import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QThreadPool
from PySide6.QtWidgets import QApplication

from fireredasr_gui.domain.config import AppConfig
from fireredasr_gui.domain.models import ModelSource, ModelType
from fireredasr_gui.infrastructure.database import AppDatabase
from fireredasr_gui.infrastructure.settings_store import SettingsStore
from fireredasr_gui.services.mock_backend import MockBackend
from fireredasr_gui.services.model_download import OfficialModelDownloadService
from fireredasr_gui.services.model_service import ModelValidator
from fireredasr_gui.ui.pages.model_page import ModelPage


class FakeQtDownloader:
    source = ModelSource.MODELSCOPE

    def __init__(self):
        self.called = False

    def download(self, repository_id, destination, progress, cancel_event):
        del repository_id
        self.called = True
        progress(-1, "正在接收测试文件")
        for relative in ModelValidator.REQUIRED_FILES[ModelType.AED]:
            path = destination / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.touch()
        if cancel_event.is_set():
            raise RuntimeError("unexpected cancellation")


class OfficialModelDownloadQtTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        root = Path(self.temporary.name)
        self.database = AppDatabase(root / "history.sqlite3")
        self.fake = FakeQtDownloader()
        service = OfficialModelDownloadService({ModelSource.MODELSCOPE: self.fake})
        self.page = ModelPage(
            self.database,
            MockBackend(delay=0),
            AppConfig(enable_vad=False, enable_lid=False, enable_punc=False),
            SettingsStore(root / "settings.json"),
            download_service=service,
        )
        self.download_root = root / "downloaded-models"
        self.page.download_target_edit.setText(str(self.download_root))
        self.page.show()
        self.info_patch = patch("PySide6.QtWidgets.QMessageBox.information", return_value=None)
        self.warning_patch = patch("PySide6.QtWidgets.QMessageBox.warning", return_value=None)
        self.info_patch.start()
        self.warning_patch.start()
        self.app.processEvents()

    def tearDown(self):
        QThreadPool.globalInstance().waitForDone(3000)
        for _ in range(3):
            self.app.processEvents()
        self.info_patch.stop()
        self.warning_patch.stop()
        self.page.close()
        self.page.deleteLater()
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

    def test_download_button_runs_in_background_and_registers_valid_model(self):
        self.page.catalog_table.selectRow(0)
        self.page.download_button.click()
        self.assertTrue(self.wait_until(lambda: len(self.database.list_models()) == 1))
        self.assertTrue(self.wait_until(self.page.download_button.isEnabled))

        record = self.database.list_models()[0]
        self.assertTrue(self.fake.called)
        self.assertEqual(record.name, "FireRedASR2-AED")
        self.assertEqual(record.source, ModelSource.MODELSCOPE)
        self.assertEqual(record.validation_state, "valid")
        self.assertTrue(ModelValidator.validate(record.model_type, record.path).valid)
        self.assertEqual(self.page.download_progress.value(), 100)
        self.assertIn("登记完成", self.page.download_status.text())


if __name__ == "__main__":
    unittest.main()
