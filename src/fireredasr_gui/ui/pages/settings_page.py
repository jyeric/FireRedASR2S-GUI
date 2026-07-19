from __future__ import annotations

from collections import defaultdict
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from fireredasr_gui.domain.config import AppConfig, PARAMETER_SPECS, ParameterSpec
from fireredasr_gui.infrastructure.settings_store import SettingsStore


class PathEditor(QWidget):
    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        self.edit = QLineEdit()
        browse = QPushButton("浏览…")
        browse.clicked.connect(self._browse)
        layout.addWidget(self.edit, 1)
        layout.addWidget(browse)

    def _browse(self) -> None:
        initial = self.edit.text() or str(Path.home())
        selected = QFileDialog.getExistingDirectory(self, "选择目录", initial)
        if selected:
            self.edit.setText(selected)

    def value(self) -> str:
        return self.edit.text().strip()

    def set_value(self, value: str) -> None:
        self.edit.setText(value)


class SettingsPage(QWidget):
    saved = Signal(object)

    def __init__(self, config: AppConfig, store: SettingsStore, parent: QWidget | None = None):
        super().__init__(parent)
        self.config = config
        self.store = store
        self.controls: dict[str, QWidget] = {}
        self.advanced_groups: list[QGroupBox] = []
        self._build_ui()
        self._load_config(config)

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        title = QLabel("设置")
        title.setObjectName("pageTitle")
        description = QLabel("基础选项直接显示；展开高级参数可编辑官方命令行提供的完整配置。")
        description.setObjectName("pageDescription")
        root.addWidget(title)
        root.addWidget(description)

        self.settings_scroll = QScrollArea()
        self.settings_scroll.setObjectName("settingsScroll")
        self.settings_scroll.setWidgetResizable(True)
        self.settings_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.settings_content = QWidget()
        self.settings_content.setObjectName("settingsContent")
        self.settings_content.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.content_layout = QVBoxLayout(self.settings_content)
        self.content_layout.setContentsMargins(2, 4, 8, 8)

        grouped: dict[str, list[ParameterSpec]] = defaultdict(list)
        for spec in PARAMETER_SPECS:
            grouped[spec.section].append(spec)

        basic_group = self._make_group("基础", grouped.pop("基础"))
        self.content_layout.addWidget(basic_group)

        self.advanced_toggle = QToolButton()
        self.advanced_toggle.setText("▶ 展开全部高级参数")
        self.advanced_toggle.setCheckable(True)
        self.advanced_toggle.toggled.connect(self._toggle_advanced)
        self.content_layout.addWidget(self.advanced_toggle)

        section_order = ["ASR 通用", "AED", "AED 外部 LM", "LLM", "模块开关", "VAD", "LID", "Punc", "输入输出"]
        for section in section_order:
            group = self._make_group(section, grouped[section])
            group.setVisible(False)
            self.advanced_groups.append(group)
            self.content_layout.addWidget(group)
        self.content_layout.addStretch(1)
        self.settings_scroll.setWidget(self.settings_content)
        root.addWidget(self.settings_scroll, 1)

        buttons = QHBoxLayout()
        reset = QPushButton("恢复官方默认值")
        reset.clicked.connect(self._reset)
        save = QPushButton("保存设置")
        save.setObjectName("primary")
        save.clicked.connect(self._save)
        buttons.addStretch(1)
        buttons.addWidget(reset)
        buttons.addWidget(save)
        root.addLayout(buttons)

    def _make_group(self, title: str, specs: list[ParameterSpec]) -> QGroupBox:
        group = QGroupBox(title)
        form = QFormLayout(group)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        for spec in specs:
            control = self._make_control(spec)
            control.setToolTip(f"{spec.key}\n{spec.description}")
            label = QLabel(spec.label)
            label.setToolTip(f"{spec.key}\n{spec.description}")
            form.addRow(label, control)
            self.controls[spec.key] = control
        return group

    def _make_control(self, spec: ParameterSpec) -> QWidget:
        if spec.kind == "bool":
            return QCheckBox(spec.description)
        if spec.kind == "int":
            control = QSpinBox()
            control.setRange(int(spec.minimum if spec.minimum is not None else -2_000_000_000), int(spec.maximum if spec.maximum is not None else 2_000_000_000))
            return control
        if spec.kind == "float":
            control = QDoubleSpinBox()
            control.setDecimals(spec.decimals)
            control.setRange(spec.minimum if spec.minimum is not None else -1e9, spec.maximum if spec.maximum is not None else 1e9)
            control.setSingleStep(0.1)
            return control
        if spec.kind == "choice":
            control = QComboBox()
            for value, label in spec.choices:
                control.addItem(label, value)
            if spec.key == "asr_type":
                control.currentIndexChanged.connect(self._update_applicability)
            elif spec.key == "compute_device":
                control.currentIndexChanged.connect(self._apply_compute_device)
            return control
        if spec.kind == "path":
            return PathEditor()
        return QLineEdit()

    def _toggle_advanced(self, visible: bool) -> None:
        self.advanced_toggle.setText("▼ 收起高级参数" if visible else "▶ 展开全部高级参数")
        for group in self.advanced_groups:
            group.setVisible(visible)

    def _control_value(self, control: QWidget):
        if isinstance(control, QCheckBox):
            return control.isChecked()
        if isinstance(control, (QSpinBox, QDoubleSpinBox)):
            return control.value()
        if isinstance(control, QComboBox):
            return control.currentData()
        if isinstance(control, PathEditor):
            return control.value()
        if isinstance(control, QLineEdit):
            return control.text()
        raise TypeError(type(control).__name__)

    def _set_control_value(self, control: QWidget, value) -> None:
        if isinstance(control, QCheckBox):
            control.setChecked(bool(value))
        elif isinstance(control, (QSpinBox, QDoubleSpinBox)):
            control.setValue(value)
        elif isinstance(control, QComboBox):
            index = control.findData(value)
            if index >= 0:
                control.setCurrentIndex(index)
        elif isinstance(control, PathEditor):
            control.set_value(str(value))
        elif isinstance(control, QLineEdit):
            control.setText(str(value))

    def _load_config(self, config: AppConfig) -> None:
        for key, control in self.controls.items():
            self._set_control_value(control, getattr(config, key))
        self._update_applicability()
        self._apply_compute_device()

    def refresh_from_config(self) -> None:
        self._load_config(self.config)

    def _read_config(self) -> AppConfig:
        payload = self.config.to_dict()
        for key, control in self.controls.items():
            payload[key] = self._control_value(control)
        config = AppConfig.from_dict(payload)
        config.sync_precision_flag()
        return config

    def _apply_compute_device(self) -> None:
        device_control = self.controls.get("compute_device")
        if not isinstance(device_control, QComboBox):
            return
        device = device_control.currentData()
        gpu_keys = ("asr_use_gpu", "vad_use_gpu", "lid_use_gpu", "punc_use_gpu")
        if device in {"cpu", "cuda"}:
            enabled = device == "cuda"
            for key in gpu_keys:
                control = self.controls.get(key)
                if isinstance(control, QCheckBox):
                    control.setChecked(enabled)
        if device == "cpu":
            precision = self.controls.get("asr_precision")
            if isinstance(precision, QComboBox):
                fp32_index = precision.findData("fp32")
                if fp32_index >= 0:
                    precision.setCurrentIndex(fp32_index)

    def _update_applicability(self) -> None:
        asr_control = self.controls.get("asr_type")
        if not isinstance(asr_control, QComboBox):
            return
        asr_type = str(asr_control.currentData())
        for spec in PARAMETER_SPECS:
            if spec.applies_to:
                self.controls[spec.key].setEnabled(asr_type in spec.applies_to)

    def _reset(self) -> None:
        if QMessageBox.question(self, "恢复默认值", "确定恢复官方默认参数吗？") == QMessageBox.StandardButton.Yes:
            self._load_config(AppConfig())

    def _save(self) -> None:
        new_config = self._read_config()
        errors = new_config.validate()
        if errors:
            QMessageBox.warning(self, "参数无效", "\n".join(errors))
            return
        for key, value in new_config.to_dict().items():
            setattr(self.config, key, value)
        self._load_config(self.config)
        self.store.save(self.config)
        self.saved.emit(self.config)
        QMessageBox.information(self, "设置", "设置已保存。下一次加载模型或任务将使用新参数。")
