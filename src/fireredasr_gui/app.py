from __future__ import annotations

import logging
import os
import sys
from dataclasses import dataclass

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

from fireredasr_gui.domain.config import AppConfig
from fireredasr_gui.infrastructure import AppDatabase, AppPaths, SettingsStore
from fireredasr_gui.services.backend import InferenceBackend
from fireredasr_gui.services.exporter import ResultExporter
from fireredasr_gui.services.process_backend import ProcessFireRedBackend
from fireredasr_gui.ui.main_window import MainWindow
from fireredasr_gui.ui.styles import APP_STYLE


@dataclass
class AppContext:
    paths: AppPaths
    database: AppDatabase
    settings_store: SettingsStore
    config: AppConfig
    backend: InferenceBackend
    exporter: ResultExporter


def build_context() -> AppContext:
    paths = AppPaths.discover()
    paths.ensure()
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        handlers=[logging.FileHandler(paths.log_dir / "gui.log", encoding="utf-8")],
    )
    database = AppDatabase(paths.database_path)
    database.mark_running_interrupted()
    store = SettingsStore(paths.settings_path)
    config = store.load()
    if not config.output_dir or config.output_dir == "output":
        config.output_dir = str(paths.export_dir)
    backend = ProcessFireRedBackend()
    return AppContext(paths, database, store, config, backend, ResultExporter())


def run() -> int:
    application = QApplication.instance() or QApplication(sys.argv)
    application.setApplicationName("FireRedASR2S GUI")
    application.setOrganizationName("FireRedTeam")
    application.setStyle("Fusion")
    application.setStyleSheet(APP_STYLE)

    context = build_context()
    window = MainWindow(context)
    window.show()
    smoke_exit_ms = os.environ.get("FIREREDASR_GUI_SMOKE_EXIT_MS")
    if smoke_exit_ms and smoke_exit_ms.isdigit():
        QTimer.singleShot(int(smoke_exit_ms), application.quit)
    exit_code = application.exec()
    context.backend.shutdown()
    context.database.close()
    return exit_code
