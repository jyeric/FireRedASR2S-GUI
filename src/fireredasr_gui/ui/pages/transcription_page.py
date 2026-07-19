from __future__ import annotations

from pathlib import Path
from threading import Event

from PySide6.QtCore import Qt, QThreadPool, QTimer, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from fireredasr_gui.domain.config import AppConfig
from fireredasr_gui.domain.tasks import TaskRecord, TaskResult, TaskStatus
from fireredasr_gui.infrastructure.database import AppDatabase
from fireredasr_gui.services.backend import InferenceBackend
from fireredasr_gui.services.exporter import ResultExporter
from fireredasr_gui.ui.workers import OperationWorker


SUPPORTED_EXTENSIONS = {
    ".wav", ".mp3", ".flac", ".m4a", ".aac", ".ogg", ".wma",
    ".mp4", ".mkv", ".mov", ".avi", ".webm",
}

STATUS_LABELS = {
    TaskStatus.QUEUED: "等待中",
    TaskStatus.RUNNING: "处理中",
    TaskStatus.COMPLETED: "已完成",
    TaskStatus.FAILED: "失败",
    TaskStatus.CANCELED: "已取消",
    TaskStatus.INTERRUPTED: "已中断",
}


class TranscriptionPage(QWidget):
    history_changed = Signal()
    processing_changed = Signal(bool)

    def __init__(
        self,
        database: AppDatabase,
        backend: InferenceBackend,
        config: AppConfig,
        exporter: ResultExporter,
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self.database = database
        self.backend = backend
        self.config = config
        self.exporter = exporter
        self.tasks: dict[str, TaskRecord] = {}
        self.thread_pool = QThreadPool.globalInstance()
        self.cancel_event = Event()
        self._current_task_id: str | None = None
        self._active_worker: OperationWorker | None = None
        self._updating_text = False
        self.setAcceptDrops(True)
        self._build_ui()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        title_row = QHBoxLayout()
        heading = QVBoxLayout()
        title = QLabel("转写任务")
        title.setObjectName("pageTitle")
        description = QLabel("拖入音视频或添加文件夹，队列将顺序复用模型页中已加载的流水线。")
        description.setObjectName("pageDescription")
        heading.addWidget(title)
        heading.addWidget(description)
        title_row.addLayout(heading, 1)
        self.model_badge = QLabel("当前模型：未加载")
        self.model_badge.setStyleSheet("background:#e2e8f0; border-radius:10px; padding:6px 12px;")
        title_row.addWidget(self.model_badge)
        root.addLayout(title_row)

        toolbar = QHBoxLayout()
        add_files = QPushButton("添加文件")
        add_files.setObjectName("primary")
        add_files.clicked.connect(self._choose_files)
        add_folder = QPushButton("添加文件夹")
        add_folder.clicked.connect(self._choose_folder)
        move_up = QPushButton("上移")
        move_up.clicked.connect(lambda: self._move_selected(-1))
        move_down = QPushButton("下移")
        move_down.clicked.connect(lambda: self._move_selected(1))
        self.start_button = QPushButton("开始队列")
        self.start_button.setObjectName("primary")
        self.start_button.clicked.connect(self.start_queue)
        cancel = QPushButton("取消选中")
        cancel.clicked.connect(self.cancel_selected)
        clear = QPushButton("清理已结束")
        clear.clicked.connect(self._clear_finished)
        for button in (add_files, add_folder, move_up, move_down):
            toolbar.addWidget(button)
        toolbar.addStretch(1)
        toolbar.addWidget(self.start_button)
        toolbar.addWidget(cancel)
        toolbar.addWidget(clear)
        root.addLayout(toolbar)

        splitter = QSplitter(Qt.Orientation.Vertical)
        self.task_table = QTableWidget(0, 5)
        self.task_table.setHorizontalHeaderLabels(["文件", "状态", "进度", "模型", "错误"])
        self.task_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.task_table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.task_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.task_table.setAlternatingRowColors(True)
        self.task_table.itemSelectionChanged.connect(self._show_selected_result)
        header = self.task_table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
        splitter.addWidget(self.task_table)

        result_panel = QWidget()
        result_layout = QVBoxLayout(result_panel)
        result_toolbar = QHBoxLayout()
        result_toolbar.addWidget(QLabel("识别文本（可编辑）"))
        result_toolbar.addStretch(1)
        self.export_button = QPushButton("导出选中结果")
        self.export_button.setEnabled(False)
        self.export_button.clicked.connect(self._export_selected)
        result_toolbar.addWidget(self.export_button)
        result_layout.addLayout(result_toolbar)
        self.result_edit = QTextEdit()
        self.result_edit.setPlaceholderText("任务完成后在这里显示转写结果。演示模式输出的是占位文本。")
        self.result_edit.textChanged.connect(self._save_text_edit)
        result_layout.addWidget(self.result_edit, 1)
        self.sentence_table = QTableWidget(0, 4)
        self.sentence_table.setHorizontalHeaderLabels(["开始", "结束", "文本", "语言 / 置信度"])
        self.sentence_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.sentence_table.setMaximumHeight(180)
        self.sentence_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        result_layout.addWidget(self.sentence_table)
        splitter.addWidget(result_panel)
        splitter.setSizes([390, 280])
        root.addWidget(splitter, 1)

        status_row = QHBoxLayout()
        self.overall_progress = QProgressBar()
        self.overall_progress.setRange(0, 100)
        self.overall_progress.setValue(0)
        self.queue_status = QLabel("队列为空")
        status_row.addWidget(self.overall_progress, 1)
        status_row.addWidget(self.queue_status)
        root.addLayout(status_row)

    def set_pipeline_name(self, name: str) -> None:
        self.model_badge.setText(f"当前模型：{name}")

    def dragEnterEvent(self, event) -> None:  # noqa: N802 - Qt API
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event) -> None:  # noqa: N802 - Qt API
        paths = [Path(url.toLocalFile()) for url in event.mimeData().urls()]
        files: list[Path] = []
        for path in paths:
            if path.is_dir():
                files.extend(self._files_in_folder(path))
            elif path.suffix.lower() in SUPPORTED_EXTENSIONS:
                files.append(path)
        self.add_files(files)
        event.acceptProposedAction()

    def _choose_files(self) -> None:
        patterns = " ".join(f"*{suffix}" for suffix in sorted(SUPPORTED_EXTENSIONS))
        paths, _ = QFileDialog.getOpenFileNames(self, "选择音视频", "", f"音视频文件 ({patterns});;所有文件 (*)")
        self.add_files([Path(path) for path in paths])

    def _choose_folder(self) -> None:
        path = QFileDialog.getExistingDirectory(self, "选择文件夹")
        if path:
            self.add_files(self._files_in_folder(Path(path)))

    @staticmethod
    def _files_in_folder(folder: Path) -> list[Path]:
        return sorted(path for path in folder.rglob("*") if path.is_file() and path.suffix.lower() in SUPPORTED_EXTENSIONS)

    def add_files(self, paths: list[Path]) -> None:
        existing = {Path(task.source_path).resolve() for task in self.tasks.values()}
        added = 0
        for path in paths:
            try:
                resolved = path.resolve()
            except OSError:
                continue
            if not path.is_file() or resolved in existing or path.suffix.lower() not in SUPPORTED_EXTENSIONS:
                continue
            task = TaskRecord(source_path=str(resolved), config_snapshot=self.config.to_dict())
            self.tasks[task.id] = task
            existing.add(resolved)
            self.database.save_task(task)
            self._append_task_row(task)
            added += 1
        self._update_queue_summary()
        if paths and not added:
            self.queue_status.setText("没有新增受支持的文件")
        if added:
            self.history_changed.emit()

    def enqueue_existing_path(self, source_path: str) -> None:
        path = Path(source_path)
        if not path.is_file():
            QMessageBox.warning(self, "源文件不存在", f"无法重新加入队列：\n{source_path}")
            return
        task = TaskRecord(source_path=str(path.resolve()), config_snapshot=self.config.to_dict())
        self.tasks[task.id] = task
        self.database.save_task(task)
        self._append_task_row(task)
        self._update_queue_summary()
        self.history_changed.emit()

    def _append_task_row(self, task: TaskRecord) -> None:
        row = self.task_table.rowCount()
        self.task_table.insertRow(row)
        name = QTableWidgetItem(task.name)
        name.setData(Qt.ItemDataRole.UserRole, task.id)
        name.setToolTip(task.source_path)
        self.task_table.setItem(row, 0, name)
        self.task_table.setItem(row, 1, QTableWidgetItem(STATUS_LABELS[task.status]))
        progress = QProgressBar()
        progress.setRange(0, 100)
        progress.setValue(task.progress)
        self.task_table.setCellWidget(row, 2, progress)
        self.task_table.setItem(row, 3, QTableWidgetItem(task.model_snapshot or "—"))
        self.task_table.setItem(row, 4, QTableWidgetItem(task.error))

    def _row_task_id(self, row: int) -> str | None:
        item = self.task_table.item(row, 0)
        return item.data(Qt.ItemDataRole.UserRole) if item else None

    def _selected_task(self) -> TaskRecord | None:
        row = self.task_table.currentRow()
        task_id = self._row_task_id(row) if row >= 0 else None
        return self.tasks.get(task_id) if task_id else None

    def _update_task_row(self, task: TaskRecord) -> None:
        for row in range(self.task_table.rowCount()):
            if self._row_task_id(row) != task.id:
                continue
            self.task_table.item(row, 1).setText(STATUS_LABELS[task.status])
            progress = self.task_table.cellWidget(row, 2)
            if isinstance(progress, QProgressBar):
                progress.setValue(task.progress)
            self.task_table.item(row, 3).setText(task.model_snapshot or "—")
            self.task_table.item(row, 4).setText(task.error)
            break

    def _move_selected(self, offset: int) -> None:
        row = self.task_table.currentRow()
        target = row + offset
        if row < 0 or target < 0 or target >= self.task_table.rowCount() or self._current_task_id:
            return
        ids = [self._row_task_id(index) for index in range(self.task_table.rowCount())]
        ids[row], ids[target] = ids[target], ids[row]
        self.task_table.setRowCount(0)
        for task_id in ids:
            if task_id and task_id in self.tasks:
                self._append_task_row(self.tasks[task_id])
        self.task_table.selectRow(target)

    def start_queue(self) -> None:
        if self._current_task_id:
            return
        if not self.backend.loaded_pipeline:
            QMessageBox.warning(self, "尚未加载模型", "请先在模型页加载一个有效的流水线。")
            return
        self.start_button.setEnabled(False)
        self.processing_changed.emit(True)
        self._start_next()

    def _start_next(self) -> None:
        next_task: TaskRecord | None = None
        next_row = -1
        for row in range(self.task_table.rowCount()):
            task_id = self._row_task_id(row)
            task = self.tasks.get(task_id) if task_id else None
            if task and task.status == TaskStatus.QUEUED:
                next_task = task
                next_row = row
                break
        if next_task is None:
            self._current_task_id = None
            self._active_worker = None
            self.start_button.setEnabled(True)
            self.processing_changed.emit(False)
            self._update_queue_summary()
            self.history_changed.emit()
            return

        task = next_task
        task.transition(TaskStatus.RUNNING)
        task.model_snapshot = self.backend.loaded_pipeline.display_name if self.backend.loaded_pipeline else ""
        task.config_snapshot = self.config.to_dict()
        task_config = AppConfig.from_dict(task.config_snapshot)
        self.database.save_task(task)
        self._current_task_id = task.id
        if next_row >= 0:
            self.task_table.selectRow(next_row)
        self.cancel_event = Event()
        self._update_task_row(task)

        worker: OperationWorker | None = None

        def operation(progress):
            assert worker is not None
            return self.backend.transcribe(
                task,
                task_config,
                progress,
                self.cancel_event,
                lambda result: worker.signals.partial.emit(result),
            )

        worker = OperationWorker(operation)
        worker.signals.progress.connect(lambda value, message, task_id=task.id: self._on_task_progress(task_id, value, message))
        worker.signals.partial.connect(lambda result, task_id=task.id: self._on_task_partial(task_id, result))
        worker.signals.result.connect(lambda result, task_id=task.id: self._on_task_result(task_id, result))
        worker.signals.error.connect(lambda message, task_id=task.id: self._on_task_error(task_id, message))
        worker.signals.finished.connect(self._on_task_finished)
        self._active_worker = worker
        self.thread_pool.start(worker)

    def _on_task_progress(self, task_id: str, value: int, message: str) -> None:
        task = self.tasks.get(task_id)
        if not task or task.status != TaskStatus.RUNNING:
            return
        task.progress = value
        self._update_task_row(task)
        self.queue_status.setText(f"{task.name} · {message}")
        self._update_overall_progress()

    def _on_task_result(self, task_id: str, result: TaskResult) -> None:
        task = self.tasks.get(task_id)
        if not task or task.status != TaskStatus.RUNNING:
            return
        task.result = result
        task.transition(TaskStatus.COMPLETED)
        self.database.save_task(task)
        self._update_task_row(task)
        if self._selected_task() and self._selected_task().id == task.id:
            self._show_selected_result()

    def _on_task_partial(self, task_id: str, result: TaskResult) -> None:
        task = self.tasks.get(task_id)
        if not task or task.status != TaskStatus.RUNNING:
            return
        task.result = result
        if self._selected_task() and self._selected_task().id == task.id:
            self._show_selected_result()

    def _on_task_error(self, task_id: str, message: str) -> None:
        task = self.tasks.get(task_id)
        if not task or task.status != TaskStatus.RUNNING:
            return
        target = TaskStatus.CANCELED if self.cancel_event.is_set() else TaskStatus.FAILED
        task.transition(target)
        task.error = message
        self.database.save_task(task)
        self._update_task_row(task)

    def _on_task_finished(self) -> None:
        self._current_task_id = None
        self._active_worker = None
        self.history_changed.emit()
        self._update_queue_summary()
        QTimer.singleShot(0, self._start_next)

    def cancel_selected(self) -> None:
        task = self._selected_task()
        if task is None and self._current_task_id:
            task = self.tasks.get(self._current_task_id)
        if not task:
            return
        if task.id == self._current_task_id and task.status == TaskStatus.RUNNING:
            self.cancel_event.set()
            self.queue_status.setText(f"正在取消 {task.name}…")
        elif task.status == TaskStatus.QUEUED:
            task.transition(TaskStatus.CANCELED)
            task.error = "用户取消"
            self.database.save_task(task)
            self._update_task_row(task)
            self.history_changed.emit()

    def _clear_finished(self) -> None:
        if self._current_task_id:
            return
        keep_ids: list[str] = []
        for row in range(self.task_table.rowCount()):
            task_id = self._row_task_id(row)
            task = self.tasks.get(task_id) if task_id else None
            if task and task.status in {TaskStatus.QUEUED, TaskStatus.RUNNING}:
                keep_ids.append(task.id)
        self.task_table.setRowCount(0)
        old = self.tasks
        self.tasks = {task_id: old[task_id] for task_id in keep_ids}
        for task_id in keep_ids:
            self._append_task_row(self.tasks[task_id])
        self._update_queue_summary()

    def _show_selected_result(self) -> None:
        task = self._selected_task()
        self._updating_text = True
        self.result_edit.setPlainText(task.result.text if task and task.result else "")
        self._updating_text = False
        self.export_button.setEnabled(bool(task and task.result and task.status == TaskStatus.COMPLETED))
        sentences = task.result.sentences if task and task.result else []
        self.sentence_table.setRowCount(len(sentences))
        for row, sentence in enumerate(sentences):
            start = int(sentence.get("start_ms", 0)) / 1000
            end = int(sentence.get("end_ms", 0)) / 1000
            confidence = sentence.get("asr_confidence")
            language = sentence.get("lang") or "—"
            info = language if confidence is None else f"{language} / {confidence:.3f}"
            for column, value in enumerate((f"{start:.3f}s", f"{end:.3f}s", sentence.get("text", ""), info)):
                self.sentence_table.setItem(row, column, QTableWidgetItem(str(value)))

    def _save_text_edit(self) -> None:
        if self._updating_text:
            return
        task = self._selected_task()
        if task and task.result:
            task.result.text = self.result_edit.toPlainText()
            self.database.save_task(task)
            self.history_changed.emit()

    def _export_selected(self) -> None:
        task = self._selected_task()
        if not task or not task.result:
            return
        output_dir = QFileDialog.getExistingDirectory(self, "选择导出目录", self.config.output_dir)
        if not output_dir:
            return
        formats = {
            name for name, enabled in (
                ("txt", self.config.write_txt),
                ("srt", self.config.write_srt),
                ("ass", self.config.write_ass),
                ("json", self.config.write_json),
                ("jsonl", self.config.write_jsonl),
                ("textgrid", self.config.write_textgrid),
            ) if enabled
        }
        if not formats:
            QMessageBox.warning(self, "没有导出格式", "请在设置页至少启用一种导出格式。")
            return
        try:
            paths = self.exporter.export(task, output_dir, formats)
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, "导出失败", str(exc))
            return
        QMessageBox.information(self, "导出完成", "已写入：\n" + "\n".join(str(path) for path in paths))

    def _update_overall_progress(self) -> None:
        if not self.tasks:
            self.overall_progress.setValue(0)
            return
        self.overall_progress.setValue(round(sum(task.progress for task in self.tasks.values()) / len(self.tasks)))

    def _update_queue_summary(self) -> None:
        self._update_overall_progress()
        counts = {status: 0 for status in TaskStatus}
        for task in self.tasks.values():
            counts[task.status] += 1
        if not self.tasks:
            self.queue_status.setText("队列为空")
        else:
            self.queue_status.setText(
                f"等待 {counts[TaskStatus.QUEUED]} · 完成 {counts[TaskStatus.COMPLETED]} · "
                f"失败 {counts[TaskStatus.FAILED]} · 取消 {counts[TaskStatus.CANCELED]}"
            )
