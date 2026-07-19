from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSplitter,
    QTabWidget,
    QTableWidget,
    QTableWidgetItem,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from fireredasr_gui.domain.config import AppConfig
from fireredasr_gui.domain.tasks import TaskRecord, TaskStatus
from fireredasr_gui.infrastructure.database import AppDatabase
from fireredasr_gui.services.exporter import ResultExporter
from fireredasr_gui.ui.pages.transcription_page import STATUS_LABELS


class HistoryPage(QWidget):
    requeue_requested = Signal(str)

    def __init__(
        self,
        database: AppDatabase,
        config: AppConfig,
        exporter: ResultExporter,
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self.database = database
        self.config = config
        self.exporter = exporter
        self._tasks: dict[str, TaskRecord] = {}
        self._build_ui()
        self.refresh()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        title = QLabel("任务历史")
        title.setObjectName("pageTitle")
        description = QLabel("历史和结果保存在 GUI 自己的 SQLite 中；意外退出的运行任务会标记为已中断。")
        description.setObjectName("pageDescription")
        root.addWidget(title)
        root.addWidget(description)

        filters = QHBoxLayout()
        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("按文件名、路径或模型搜索")
        self.search_edit.textChanged.connect(self.refresh)
        self.status_filter = QComboBox()
        self.status_filter.addItem("全部状态", None)
        for status, label in STATUS_LABELS.items():
            self.status_filter.addItem(label, status.value)
        self.status_filter.currentIndexChanged.connect(self.refresh)
        refresh_button = QPushButton("刷新")
        refresh_button.clicked.connect(self.refresh)
        self.export_button = QPushButton("导出选中结果…")
        self.export_button.setObjectName("primary")
        self.export_button.setEnabled(False)
        self.export_button.setToolTip("直接使用 SQLite 中保存的结果和时间轴进行导出。")
        self.export_button.clicked.connect(self._export_selected)
        requeue = QPushButton("重新加入队列")
        requeue.clicked.connect(self._requeue)
        delete = QPushButton("删除历史")
        delete.setObjectName("danger")
        delete.clicked.connect(self._delete)
        filters.addWidget(self.search_edit, 1)
        filters.addWidget(self.status_filter)
        filters.addWidget(refresh_button)
        filters.addWidget(self.export_button)
        filters.addWidget(requeue)
        filters.addWidget(delete)
        root.addLayout(filters)

        splitter = QSplitter(Qt.Orientation.Vertical)
        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(["更新时间", "文件", "状态", "模型", "进度", "错误"])
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.itemSelectionChanged.connect(self._show_detail)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(5, QHeaderView.ResizeMode.Stretch)
        splitter.addWidget(self.table)

        detail_widget = QWidget()
        detail_layout = QVBoxLayout(detail_widget)
        detail_layout.addWidget(QLabel("结果详情"))
        detail_tabs = QTabWidget()
        self.detail = QTextEdit()
        self.detail.setReadOnly(True)
        self.detail.setPlaceholderText("选择一条历史记录查看结果。")
        detail_tabs.addTab(self.detail, "文本与摘要")

        self.timeline_table = QTableWidget(0, 4)
        self.timeline_table.setHorizontalHeaderLabels(["开始", "结束", "句段文本", "语言 / 置信度"])
        self.timeline_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.timeline_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        timeline_header = self.timeline_table.horizontalHeader()
        timeline_header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        timeline_header.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        timeline_header.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        timeline_header.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        detail_tabs.addTab(self.timeline_table, "句段时间轴")
        detail_layout.addWidget(detail_tabs)
        splitter.addWidget(detail_widget)
        splitter.setSizes([450, 220])
        root.addWidget(splitter, 1)

    def refresh(self) -> None:
        self.export_button.setEnabled(False)
        query = self.search_edit.text().strip().lower() if hasattr(self, "search_edit") else ""
        status_value = self.status_filter.currentData() if hasattr(self, "status_filter") else None
        tasks = self.database.list_tasks()
        filtered: list[TaskRecord] = []
        for task in tasks:
            haystack = f"{task.name} {task.source_path} {task.model_snapshot}".lower()
            if query and query not in haystack:
                continue
            if status_value and task.status.value != status_value:
                continue
            filtered.append(task)
        self._tasks = {task.id: task for task in filtered}
        self.table.setRowCount(len(filtered))
        for row, task in enumerate(filtered):
            updated = task.updated_at.replace("T", " ").replace("+00:00", " UTC")
            first = QTableWidgetItem(updated)
            first.setData(Qt.ItemDataRole.UserRole, task.id)
            values = (
                first,
                QTableWidgetItem(task.name),
                QTableWidgetItem(STATUS_LABELS[task.status]),
                QTableWidgetItem(task.model_snapshot or "—"),
                QTableWidgetItem(f"{task.progress}%"),
                QTableWidgetItem(task.error),
            )
            for column, item in enumerate(values):
                item.setToolTip(task.source_path if column == 1 else item.text())
                self.table.setItem(row, column, item)

    def _selected(self) -> TaskRecord | None:
        row = self.table.currentRow()
        if row < 0:
            return None
        task_id = self.table.item(row, 0).data(Qt.ItemDataRole.UserRole)
        return self._tasks.get(task_id)

    def _show_detail(self) -> None:
        task = self._selected()
        self.export_button.setEnabled(bool(task and task.result))
        if not task:
            self.detail.clear()
            self.timeline_table.setRowCount(0)
            return
        result = task.result
        result_text = result.text if result else "（无结果）"
        result_summary = ""
        if result:
            result_summary = (
                f"时长：{result.duration_s:.3f} 秒\n"
                f"句段：{len(result.sentences)} 条 · 词级时间戳：{len(result.words)} 条 · "
                f"VAD 分段：{len(result.vad_segments_ms)} 条\n"
            )
        detail = (
            f"源文件：{task.source_path}\n"
            f"状态：{STATUS_LABELS[task.status]}\n"
            f"模型：{task.model_snapshot or '—'}\n"
            f"错误：{task.error or '—'}\n"
            f"{result_summary}\n"
            f"{result_text}"
        )
        self.detail.setPlainText(detail)
        self._show_timeline(task)

    @staticmethod
    def _time_label(milliseconds: int) -> str:
        hours, remainder = divmod(max(0, milliseconds), 3_600_000)
        minutes, remainder = divmod(remainder, 60_000)
        seconds, millis = divmod(remainder, 1000)
        return f"{hours:02d}:{minutes:02d}:{seconds:02d}.{millis:03d}"

    def _show_timeline(self, task: TaskRecord) -> None:
        sentences = task.result.sentences if task.result else []
        self.timeline_table.setUpdatesEnabled(False)
        try:
            self.timeline_table.setRowCount(len(sentences))
            for row, sentence in enumerate(sentences):
                confidence = sentence.get("asr_confidence")
                language = sentence.get("lang") or "—"
                if confidence is None:
                    info = language
                else:
                    try:
                        confidence_text = f"{float(confidence):.3f}"
                    except (TypeError, ValueError):
                        confidence_text = str(confidence)
                    info = f"{language} / {confidence_text}"
                values = (
                    self._time_label(int(sentence.get("start_ms", 0))),
                    self._time_label(int(sentence.get("end_ms", 0))),
                    str(sentence.get("text", "")),
                    info,
                )
                for column, value in enumerate(values):
                    self.timeline_table.setItem(row, column, QTableWidgetItem(value))
        finally:
            self.timeline_table.setUpdatesEnabled(True)

    def _export_selected(self) -> None:
        task = self._selected()
        if not task or not task.result:
            return
        output_dir = QFileDialog.getExistingDirectory(self, "选择导出目录", self.config.output_dir)
        if not output_dir:
            return
        formats = self.exporter.enabled_formats(self.config)
        if not formats:
            QMessageBox.warning(self, "没有导出格式", "请在设置页至少启用一种导出格式。")
            return
        try:
            paths = self.exporter.export(task, output_dir, formats)
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, "导出失败", str(exc))
            return
        QMessageBox.information(self, "导出完成", "已写入：\n" + "\n".join(str(path) for path in paths))

    def _requeue(self) -> None:
        task = self._selected()
        if task:
            self.requeue_requested.emit(task.source_path)

    def _delete(self) -> None:
        task = self._selected()
        if not task:
            return
        if QMessageBox.question(self, "删除历史", f"确定删除 {task.name} 的历史记录吗？\n不会删除源文件。") != QMessageBox.StandardButton.Yes:
            return
        self.database.delete_task(task.id)
        self.refresh()
