from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QStackedWidget,
    QStatusBar,
    QVBoxLayout,
    QWidget,
)

from fireredasr_gui.ui.pages import HistoryPage, ModelPage, SettingsPage, TranscriptionPage

if TYPE_CHECKING:
    from fireredasr_gui.app import AppContext


class MainWindow(QMainWindow):
    def __init__(self, context: "AppContext"):
        super().__init__()
        self.context = context
        self.setWindowTitle("FireRedASR2S GUI")
        self.resize(1280, 850)
        self.setMinimumSize(1000, 700)
        self._build_ui()
        self._connect_pages()

    def _build_ui(self) -> None:
        central = QWidget()
        central.setObjectName("appRoot")
        layout = QHBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        sidebar = QFrame()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(210)
        sidebar_layout = QVBoxLayout(sidebar)
        sidebar_layout.setContentsMargins(10, 8, 10, 14)
        brand = QLabel("FireRedASR2S\nGUI")
        brand.setObjectName("brand")
        sidebar_layout.addWidget(brand)

        self.navigation = QButtonGroup(self)
        self.navigation.setExclusive(True)
        nav_items = (("模型", 0), ("转写任务", 1), ("任务历史", 2), ("设置", 3))
        for label, index in nav_items:
            button = QPushButton(label)
            button.setObjectName("nav")
            button.setCheckable(True)
            button.clicked.connect(lambda checked=False, page=index: self._show_page(page))
            self.navigation.addButton(button, index)
            sidebar_layout.addWidget(button)
            if index == 0:
                button.setChecked(True)
        sidebar_layout.addStretch(1)
        mode = QLabel("双后端\nFireRedASR2S / 无权重演示")
        mode.setStyleSheet("color:#94a3b8; padding:10px; line-height:1.5;")
        mode.setWordWrap(True)
        sidebar_layout.addWidget(mode)

        self.pages = QStackedWidget()
        self.pages.setObjectName("pageStack")
        self.model_page = ModelPage(
            self.context.database,
            self.context.backend,
            self.context.config,
            self.context.settings_store,
        )
        self.transcription_page = TranscriptionPage(
            self.context.database,
            self.context.backend,
            self.context.config,
            self.context.exporter,
        )
        self.history_page = HistoryPage(
            self.context.database,
            self.context.config,
            self.context.exporter,
        )
        self.settings_page = SettingsPage(self.context.config, self.context.settings_store)
        for page in (self.model_page, self.transcription_page, self.history_page, self.settings_page):
            wrapper = QWidget()
            wrapper.setObjectName("pageContainer")
            wrapper_layout = QVBoxLayout(wrapper)
            wrapper_layout.setContentsMargins(24, 20, 24, 18)
            wrapper_layout.addWidget(page)
            self.pages.addWidget(wrapper)

        layout.addWidget(sidebar)
        layout.addWidget(self.pages, 1)
        self.setCentralWidget(central)

        status = QStatusBar()
        status.showMessage(f"后端：{self.context.backend.backend_name} · 数据目录：{self.context.paths.data_dir}")
        self.setStatusBar(status)

    def _connect_pages(self) -> None:
        self.model_page.pipeline_changed.connect(self.transcription_page.set_pipeline_name)
        self.transcription_page.processing_changed.connect(self.model_page.set_task_busy)
        self.transcription_page.history_changed.connect(self.history_page.refresh)
        self.history_page.requeue_requested.connect(self._requeue_from_history)
        self.settings_page.saved.connect(self._on_settings_saved)

    def _on_settings_saved(self, _config) -> None:
        self.model_page.refresh_precision_from_config()
        self.statusBar().showMessage("设置已保存", 3000)

    def _show_page(self, index: int) -> None:
        self.pages.setCurrentIndex(index)
        button = self.navigation.button(index)
        if button:
            button.setChecked(True)
        if index == 2:
            self.history_page.refresh()
        elif index == 3:
            self.settings_page.refresh_from_config()

    def _requeue_from_history(self, source_path: str) -> None:
        self.transcription_page.enqueue_existing_path(source_path)
        self._show_page(1)

    def closeEvent(self, event) -> None:  # noqa: N802 - Qt API
        if self.transcription_page._current_task_id:
            answer = QMessageBox.question(
                self,
                "退出程序",
                "当前任务仍在运行。退出会取消任务，并在历史中保留当前状态。确定退出吗？",
            )
            if answer != QMessageBox.StandardButton.Yes:
                event.ignore()
                return
            self.transcription_page.cancel_event.set()
        self.context.settings_store.save(self.context.config)
        event.accept()
