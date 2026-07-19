from __future__ import annotations

from pathlib import Path
from threading import Event

from PySide6.QtCore import Qt, QThreadPool, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from fireredasr_gui.domain.config import AppConfig
from fireredasr_gui.domain.models import ModelRecord, ModelSource, ModelType
from fireredasr_gui.infrastructure.database import AppDatabase
from fireredasr_gui.infrastructure.settings_store import SettingsStore
from fireredasr_gui.services.backend import InferenceBackend, PipelineSelection
from fireredasr_gui.services.model_service import OFFICIAL_MODEL_CATALOG, ModelValidator
from fireredasr_gui.ui.workers import OperationWorker


TYPE_LABELS = {
    ModelType.AED: "ASR · AED",
    ModelType.LLM: "ASR · LLM",
    ModelType.VAD: "VAD",
    ModelType.LID: "LID",
    ModelType.PUNC: "Punc",
}


class AddModelDialog(QDialog):
    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setWindowTitle("添加本地模型")
        self.setMinimumWidth(540)
        layout = QFormLayout(self)
        self.name_edit = QLineEdit()
        self.type_combo = QComboBox()
        for model_type, label in TYPE_LABELS.items():
            self.type_combo.addItem(label, model_type.value)
        path_row = QWidget()
        path_layout = QHBoxLayout(path_row)
        path_layout.setContentsMargins(0, 0, 0, 0)
        self.path_edit = QLineEdit()
        browse = QPushButton("浏览…")
        browse.clicked.connect(self._browse)
        path_layout.addWidget(self.path_edit, 1)
        path_layout.addWidget(browse)
        layout.addRow("显示名称", self.name_edit)
        layout.addRow("模型类型", self.type_combo)
        layout.addRow("本地目录", path_row)
        note = QLabel("仅登记目录并校验文件名，本轮不会读取或下载权重。")
        note.setWordWrap(True)
        note.setObjectName("subtle")
        layout.addRow(note)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel | QDialogButtonBox.StandardButton.Save)
        buttons.accepted.connect(self._accept_if_valid)
        buttons.rejected.connect(self.reject)
        layout.addRow(buttons)

    def _browse(self) -> None:
        path = QFileDialog.getExistingDirectory(self, "选择模型目录", self.path_edit.text() or str(Path.home()))
        if path:
            self.path_edit.setText(path)
            if not self.name_edit.text():
                self.name_edit.setText(Path(path).name)

    def _accept_if_valid(self) -> None:
        if not self.name_edit.text().strip() or not self.path_edit.text().strip():
            QMessageBox.warning(self, "信息不完整", "请输入显示名称并选择模型目录。")
            return
        self.accept()

    def record(self) -> ModelRecord:
        return ModelRecord(
            name=self.name_edit.text().strip(),
            model_type=ModelType(self.type_combo.currentData()),
            path=self.path_edit.text().strip(),
            source=ModelSource.LOCAL,
        )


class ModelPage(QWidget):
    pipeline_changed = Signal(str)

    def __init__(
        self,
        database: AppDatabase,
        backend: InferenceBackend,
        config: AppConfig,
        settings_store: SettingsStore,
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self.database = database
        self.backend = backend
        self.config = config
        self.settings_store = settings_store
        self.thread_pool = QThreadPool.globalInstance()
        self.cancel_event = Event()
        self._active_worker: OperationWorker | None = None
        self._task_busy = False
        self.pipeline_combos: dict[ModelType | str, QComboBox] = {}
        self._build_ui()
        self.refresh_models()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        title = QLabel("模型")
        title.setObjectName("pageTitle")
        description = QLabel("登记本地 FireRedASR2S 兼容模型；真实模型会加载权重并持续复用，也可使用无权重演示体验界面。")
        description.setObjectName("pageDescription")
        description.setWordWrap(True)
        root.addWidget(title)
        root.addWidget(description)

        toolbar = QHBoxLayout()
        add = QPushButton("添加本地模型")
        add.setObjectName("primary")
        add.clicked.connect(self._add_model)
        revalidate = QPushButton("重新校验")
        revalidate.clicked.connect(self._revalidate_selected)
        self.remove_button = QPushButton("移除记录")
        self.remove_button.setObjectName("danger")
        self.remove_button.clicked.connect(self._remove_selected)
        toolbar.addWidget(add)
        toolbar.addWidget(revalidate)
        toolbar.addWidget(self.remove_button)
        toolbar.addStretch(1)
        root.addLayout(toolbar)

        self.model_table = QTableWidget(0, 5)
        self.model_table.setHorizontalHeaderLabels(["名称", "类型", "目录", "来源", "校验状态"])
        self.model_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.model_table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.model_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.model_table.setAlternatingRowColors(True)
        header = self.model_table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        root.addWidget(self.model_table, 1)

        pipeline_group = QGroupBox("当前流水线")
        form = QFormLayout(pipeline_group)
        for key, label in (("asr", "ASR 模型"), (ModelType.VAD, "VAD 模型"), (ModelType.LID, "LID 模型"), (ModelType.PUNC, "Punc 模型")):
            combo = QComboBox()
            self.pipeline_combos[key] = combo
            form.addRow(label, combo)

        precision_panel = QWidget()
        precision_layout = QVBoxLayout(precision_panel)
        precision_layout.setContentsMargins(10, 8, 10, 8)
        precision_layout.setSpacing(4)
        precision_panel.setObjectName("precisionPanel")
        self.precision_combo = QComboBox()
        self.precision_combo.addItem("自动半精度 · BF16 优先，否则 FP16", "auto")
        self.precision_combo.addItem("FP32 · 全精度（显存占用最高）", "fp32")
        self.precision_combo.addItem("FP16 · 明确使用 16 位浮点", "fp16")
        self.precision_combo.addItem("BF16 · 明确使用 Brain Float 16", "bf16")
        self.precision_combo.setObjectName("precisionCombo")
        self.precision_hint = QLabel()
        self.precision_hint.setWordWrap(True)
        self.precision_hint.setObjectName("precisionHint")
        precision_layout.addWidget(self.precision_combo)
        precision_layout.addWidget(self.precision_hint)
        self.precision_combo.currentIndexChanged.connect(self._on_precision_changed)
        form.addRow("ASR 推理精度（重要）", precision_panel)
        self.refresh_precision_from_config()

        controls = QHBoxLayout()
        self.load_button = QPushButton("加载所选流水线")
        self.load_button.setObjectName("primary")
        self.load_button.clicked.connect(self._load_pipeline)
        self.demo_button = QPushButton("启动无权重演示")
        self.demo_button.setToolTip("不读取任何模型文件，仅用于体验完整 GUI 流程。")
        self.demo_button.clicked.connect(self._load_demo_pipeline)
        self.cancel_button = QPushButton("取消加载")
        self.cancel_button.setEnabled(False)
        self.cancel_button.clicked.connect(self.cancel_event.set)
        self.unload_button = QPushButton("卸载当前模型")
        self.unload_button.setEnabled(False)
        self.unload_button.clicked.connect(self._unload_pipeline)
        self.pipeline_state = QLabel(f"后端：{self.backend.backend_name} · 未加载")
        controls.addWidget(self.load_button)
        controls.addWidget(self.demo_button)
        controls.addWidget(self.cancel_button)
        controls.addWidget(self.unload_button)
        controls.addWidget(self.pipeline_state, 1)
        form.addRow(controls)
        self.load_progress = QProgressBar()
        self.load_progress.setRange(0, 100)
        self.load_progress.setValue(0)
        form.addRow("加载进度", self.load_progress)
        root.addWidget(pipeline_group)

        download_group = QGroupBox("官方模型下载（后端预留）")
        download_layout = QVBoxLayout(download_group)
        catalog = QTableWidget(len(OFFICIAL_MODEL_CATALOG), 4)
        catalog.setHorizontalHeaderLabels(["模型", "类型", "ModelScope", "Hugging Face"])
        catalog.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        catalog.setMaximumHeight(190)
        for row, item in enumerate(OFFICIAL_MODEL_CATALOG):
            values = (item.display_name, TYPE_LABELS[item.model_type], item.modelscope_id, item.huggingface_id)
            for column, value in enumerate(values):
                catalog.setItem(row, column, QTableWidgetItem(value))
        catalog.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        download_layout.addWidget(catalog)
        download_button = QPushButton("下载功能尚未接入（本轮不访问网络）")
        download_button.setEnabled(False)
        download_layout.addWidget(download_button)
        root.addWidget(download_group)

    def refresh_models(self) -> None:
        models = self.database.list_models()
        self.model_table.setRowCount(len(models))
        for row, model in enumerate(models):
            name_item = QTableWidgetItem(model.name)
            name_item.setData(Qt.ItemDataRole.UserRole, model.id)
            values = [
                name_item,
                QTableWidgetItem(TYPE_LABELS[model.model_type]),
                QTableWidgetItem(model.display_path),
                QTableWidgetItem("本地目录"),
                QTableWidgetItem(model.validation_message),
            ]
            for column, item in enumerate(values):
                item.setToolTip(model.validation_message if column == 4 else item.text())
                self.model_table.setItem(row, column, item)
        self._refresh_pipeline_combos(models)

    def _refresh_pipeline_combos(self, models: list[ModelRecord]) -> None:
        selected = {key: combo.currentData() for key, combo in self.pipeline_combos.items()}
        for key, combo in self.pipeline_combos.items():
            combo.clear()
            if key != "asr":
                combo.addItem("不选择", None)
            allowed = {ModelType.AED, ModelType.LLM} if key == "asr" else {key}
            for model in models:
                if model.model_type in allowed:
                    combo.addItem(f"{model.name} · {TYPE_LABELS[model.model_type]}", model.id)
            old_index = combo.findData(selected.get(key))
            if old_index >= 0:
                combo.setCurrentIndex(old_index)

    def _selected_table_model(self) -> ModelRecord | None:
        row = self.model_table.currentRow()
        if row < 0:
            return None
        model_id = self.model_table.item(row, 0).data(Qt.ItemDataRole.UserRole)
        return next((model for model in self.database.list_models() if model.id == model_id), None)

    def _add_model(self) -> None:
        dialog = AddModelDialog(self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        model = dialog.record()
        validation = ModelValidator.validate(model.model_type, model.path)
        model.validation_state = "valid" if validation.valid else "invalid"
        model.validation_message = validation.message
        self.database.save_model(model)
        self.refresh_models()
        if validation.valid:
            QMessageBox.information(self, "模型", validation.message)
        else:
            QMessageBox.warning(self, "目录校验未通过", validation.message + "\n记录仍已保存，可补齐文件后重新校验。")

    def _revalidate_selected(self) -> None:
        model = self._selected_table_model()
        if not model:
            QMessageBox.information(self, "模型", "请先选择一条模型记录。")
            return
        result = ModelValidator.validate(model.model_type, model.path)
        model.validation_state = "valid" if result.valid else "invalid"
        model.validation_message = result.message
        self.database.save_model(model)
        self.refresh_models()
        QMessageBox.information(self, "校验结果", result.message) if result.valid else QMessageBox.warning(self, "校验结果", result.message)

    def _remove_selected(self) -> None:
        model = self._selected_table_model()
        if not model:
            return
        if QMessageBox.question(self, "移除模型", f"仅移除记录，不删除磁盘文件。\n\n{model.name}") != QMessageBox.StandardButton.Yes:
            return
        if self.backend.loaded_pipeline:
            loaded_ids = {
                item.id
                for item in (
                    self.backend.loaded_pipeline.asr,
                    self.backend.loaded_pipeline.vad,
                    self.backend.loaded_pipeline.lid,
                    self.backend.loaded_pipeline.punc,
                )
                if item is not None
            }
            if model.id in loaded_ids:
                QMessageBox.information(self, "模型正在使用", "请先点击“卸载当前模型”，再移除这条记录。")
                return
        self.database.delete_model(model.id)
        self.refresh_models()

    def _pipeline_selection(self) -> PipelineSelection:
        models = {model.id: model for model in self.database.list_models()}
        asr_id = self.pipeline_combos["asr"].currentData()
        if not asr_id or asr_id not in models:
            raise ValueError("请先选择 AED 或 LLM 模型。")
        asr = models[asr_id]
        optional: dict[ModelType, ModelRecord | None] = {}
        enabled = {ModelType.VAD: self.config.enable_vad, ModelType.LID: self.config.enable_lid, ModelType.PUNC: self.config.enable_punc}
        for model_type in (ModelType.VAD, ModelType.LID, ModelType.PUNC):
            model_id = self.pipeline_combos[model_type].currentData()
            optional[model_type] = models.get(model_id) if model_id else None
            if enabled[model_type] and optional[model_type] is None:
                raise ValueError(f"设置中已启用 {TYPE_LABELS[model_type]}，请为其选择模型或先关闭模块。")
        selection = PipelineSelection(asr, optional[ModelType.VAD], optional[ModelType.LID], optional[ModelType.PUNC])
        for model in (selection.asr, selection.vad, selection.lid, selection.punc):
            if model:
                validation = ModelValidator.validate(model.model_type, model.path)
                if not validation.valid:
                    raise ValueError(f"{model.name}：{validation.message}")
        return selection

    def _load_pipeline(self) -> None:
        try:
            selection = self._pipeline_selection()
        except ValueError as exc:
            QMessageBox.warning(self, "无法加载", str(exc))
            return
        self._begin_load(selection, persist_paths=True)

    def _load_demo_pipeline(self) -> None:
        selection = PipelineSelection(
            ModelRecord("界面演示 AED", ModelType.AED, "<demo>")
        )
        self._begin_load(selection, persist_paths=False)

    def _begin_load(self, selection: PipelineSelection, persist_paths: bool) -> None:
        self.config.asr_type = selection.asr.model_type.value
        if persist_paths:
            self.config.asr_model_dir = selection.asr.path
            self.config.vad_model_dir = selection.vad.path if selection.vad else ""
            self.config.lid_model_dir = selection.lid.path if selection.lid else ""
            self.config.punc_model_dir = selection.punc.path if selection.punc else ""
            self.settings_store.save(self.config)
        self.cancel_event = Event()
        self.load_button.setEnabled(False)
        self.demo_button.setEnabled(False)
        self.unload_button.setEnabled(False)
        self.cancel_button.setEnabled(True)
        self.load_progress.setValue(0)

        def operation(progress):
            self.backend.load_pipeline(selection, self.config, progress, self.cancel_event)
            return selection

        worker = OperationWorker(operation)
        worker.signals.progress.connect(self._on_load_progress)
        worker.signals.result.connect(self._on_loaded)
        worker.signals.error.connect(lambda message: QMessageBox.warning(self, "模型加载失败", message))
        worker.signals.finished.connect(self._on_load_finished)
        self._active_worker = worker
        self.thread_pool.start(worker)

    def _on_load_progress(self, value: int, message: str) -> None:
        self.load_progress.setRange(0, 100)
        self.load_progress.setValue(value)
        self.load_progress.setFormat(f"{value}% · {message}")

    def _on_loaded(self, selection: PipelineSelection) -> None:
        runtime = getattr(self.backend, "runtime_info", {})
        details = [f"后端：{self.backend.backend_name}", f"已加载 {selection.display_name}"]
        if runtime.get("precision") and runtime.get("precision") != "mock":
            details.append(str(runtime["precision"]).upper())
        if runtime.get("cuda_allocated_mb") is not None:
            details.append(f"CUDA 已分配 {runtime['cuda_allocated_mb']} MB")
        if runtime.get("pid"):
            details.append(f"PID {runtime['pid']}")
        if runtime.get("devices"):
            placement = ", ".join(f"{name}:{device}" for name, device in runtime["devices"].items())
            details.append(placement)
        self.pipeline_state.setText(" · ".join(details))
        self.pipeline_changed.emit(selection.display_name)

    def _on_load_finished(self) -> None:
        self.load_button.setEnabled(not self._task_busy)
        self.demo_button.setEnabled(not self._task_busy)
        self.unload_button.setEnabled(not self._task_busy and self.backend.loaded_pipeline is not None)
        self.cancel_button.setEnabled(False)
        self._active_worker = None

    def _unload_pipeline(self) -> None:
        if self._task_busy or self._active_worker is not None:
            return
        if self.backend.loaded_pipeline is None:
            self._apply_unloaded_state()
            return
        self.load_button.setEnabled(False)
        self.demo_button.setEnabled(False)
        self.unload_button.setEnabled(False)
        self.pipeline_state.setText("正在卸载模型并释放内存/显存…")
        self.load_progress.setRange(0, 0)
        self.load_progress.setFormat("正在卸载…")

        def operation(progress):
            del progress
            self.backend.unload_pipeline()
            return True

        worker = OperationWorker(operation)
        worker.signals.result.connect(lambda _: self._apply_unloaded_state())
        worker.signals.error.connect(self._on_unload_error)
        worker.signals.finished.connect(self._on_unload_finished)
        self._active_worker = worker
        self.thread_pool.start(worker)

    def _apply_unloaded_state(self) -> None:
        self.load_progress.setRange(0, 100)
        self.load_progress.setValue(0)
        self.load_progress.setFormat("已卸载")
        self.pipeline_state.setText(f"后端：{self.backend.backend_name} · 未加载 · 推理进程已结束，内存/显存已释放")
        self.pipeline_changed.emit("未加载")

    def _on_unload_error(self, message: str) -> None:
        self.load_progress.setRange(0, 100)
        self.pipeline_state.setText("卸载失败")
        QMessageBox.warning(self, "模型卸载失败", message)

    def _on_unload_finished(self) -> None:
        self._active_worker = None
        self.load_button.setEnabled(not self._task_busy)
        self.demo_button.setEnabled(not self._task_busy)
        self.unload_button.setEnabled(not self._task_busy and self.backend.loaded_pipeline is not None)

    def refresh_precision_from_config(self) -> None:
        self.precision_combo.blockSignals(True)
        precision = self.config.asr_precision
        if precision == "fp32" and self.config.asr_use_half:
            precision = "auto"
        index = self.precision_combo.findData(precision)
        self.precision_combo.setCurrentIndex(max(index, 0))
        self.precision_combo.blockSignals(False)
        self._update_precision_hint()

    def _on_precision_changed(self) -> None:
        self.config.asr_precision = str(self.precision_combo.currentData())
        self.config.sync_precision_flag()
        self.settings_store.save(self.config)
        self._update_precision_hint()

    def _update_precision_hint(self) -> None:
        precision = str(self.precision_combo.currentData())
        if self.config.compute_device == "cpu" and precision != "fp32":
            text = "当前为 CPU 模式，后端会回退到 FP32；精确半精度仅用于 CUDA。"
        elif precision == "auto":
            text = "自动模式沿用官方策略：GPU 支持 BF16 时使用 BF16，否则使用 FP16。"
        elif precision == "fp16":
            text = "强制 ASR 模型和声学特征使用 FP16；降低的是 ASR CUDA 显存，不会减半辅助模型或加载峰值 RAM。"
        elif precision == "bf16":
            text = "强制 ASR 使用 BF16；不支持 BF16 的 GPU 会报错，辅助模型和加载峰值 RAM 不受此选项影响。"
        else:
            text = "FP32 精度最高，但 AED/LLM 会占用更多显存。8 GB 显存建议选择半精度。"
        self.precision_hint.setText(text)

    def set_task_busy(self, busy: bool) -> None:
        self._task_busy = busy
        loading = self._active_worker is not None
        self.load_button.setEnabled(not busy and not loading)
        self.demo_button.setEnabled(not busy and not loading)
        self.unload_button.setEnabled(not busy and not loading and self.backend.loaded_pipeline is not None)
        self.remove_button.setEnabled(not busy)
