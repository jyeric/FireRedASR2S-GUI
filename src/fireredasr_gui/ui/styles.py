from pathlib import Path


_CHECK_ICON = (Path(__file__).resolve().parent / "assets" / "check.svg").as_posix()


APP_STYLE = r"""
QMainWindow { background: #f5f7fb; }
QWidget { color: #172033; font-family: "Microsoft YaHei UI"; font-size: 13px; }
QWidget#appRoot, QWidget#pageContainer, QStackedWidget#pageStack { background: #f5f7fb; }
QWidget#modelScrollContent, QWidget#settingsContent { background: #f5f7fb; }
QLabel, QCheckBox, QRadioButton { background: transparent; }
QFrame#sidebar { background: #111827; border: none; }
QLabel#brand { color: white; font-size: 20px; font-weight: 700; padding: 18px 14px; }
QLabel#subtle { color: #64748b; }
QLabel#pageTitle { font-size: 25px; font-weight: 700; color: #111827; }
QLabel#pageDescription { color: #64748b; font-size: 13px; }
QPushButton { background: white; border: 1px solid #d8deea; border-radius: 6px; padding: 7px 13px; }
QPushButton:hover { border-color: #3b82f6; color: #1d4ed8; }
QPushButton:disabled { color: #94a3b8; background: #f1f5f9; }
QPushButton#primary { background: #2563eb; color: white; border-color: #2563eb; font-weight: 600; }
QPushButton#primary:hover { background: #1d4ed8; }
QPushButton#danger { color: #dc2626; }
QPushButton#nav { text-align: left; color: #cbd5e1; background: transparent; border: none; padding: 11px 16px; font-size: 14px; }
QPushButton#nav:hover { background: #1f2937; color: white; }
QPushButton#nav:checked { background: #2563eb; color: white; font-weight: 600; }
QGroupBox { background: white; border: 1px solid #e2e8f0; border-radius: 8px; margin-top: 14px; padding: 14px; font-weight: 600; }
QGroupBox::title { subcontrol-origin: margin; left: 12px; padding: 0 6px; }
QWidget#precisionPanel { background: #eff6ff; border: 1px solid #60a5fa; border-radius: 7px; }
QComboBox#precisionCombo { background: white; color: #172033; border: 1px solid #3b82f6; font-weight: 600; }
QLabel#precisionHint { color: #1d4ed8; border: none; background: transparent; }
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QTextEdit { background: white; border: 1px solid #cbd5e1; border-radius: 5px; padding: 6px; selection-background-color: #2563eb; }
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus, QTextEdit:focus { border-color: #2563eb; }
QLineEdit:disabled, QComboBox:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled, QTextEdit:disabled { background: #f1f5f9; color: #94a3b8; border-color: #e2e8f0; }
QCheckBox { color: #334155; spacing: 8px; }
QCheckBox::indicator { width: 18px; height: 18px; background: white; border: 2px solid #64748b; border-radius: 4px; }
QCheckBox::indicator:hover { border-color: #2563eb; }
QCheckBox::indicator:checked { background: #2563eb; border-color: #2563eb; image: url("__CHECK_ICON__"); }
QCheckBox::indicator:disabled { background: #e2e8f0; border-color: #cbd5e1; }
QCheckBox::indicator:checked:disabled { background: #93c5fd; border-color: #93c5fd; image: url("__CHECK_ICON__"); }
QTableWidget { background: white; border: 1px solid #e2e8f0; border-radius: 7px; gridline-color: #eef2f7; alternate-background-color: #f8fafc; }
QHeaderView::section { background: #eef2f7; color: #334155; border: none; border-bottom: 1px solid #dbe3ef; padding: 8px; font-weight: 600; }
QTableCornerButton::section { background: #eef2f7; border: none; border-bottom: 1px solid #dbe3ef; }
QProgressBar { background: #e2e8f0; border: none; border-radius: 5px; text-align: center; min-height: 17px; }
QProgressBar::chunk { background: #3b82f6; border-radius: 5px; }
QToolButton { background: transparent; border: none; color: #1d4ed8; font-weight: 600; padding: 8px 0; }
QScrollArea, QScrollArea#modelScroll, QScrollArea#settingsScroll, QWidget#qt_scrollarea_viewport { border: none; background: #f5f7fb; }
QScrollBar:vertical { background: #eef2f7; width: 10px; margin: 0; border: none; }
QScrollBar::handle:vertical { background: #cbd5e1; min-height: 28px; border-radius: 5px; }
QScrollBar::handle:vertical:hover { background: #94a3b8; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: transparent; }
QScrollBar:horizontal { background: #eef2f7; height: 10px; margin: 0; border: none; }
QScrollBar::handle:horizontal { background: #cbd5e1; min-width: 28px; border-radius: 5px; }
QScrollBar::handle:horizontal:hover { background: #94a3b8; }
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0; }
QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal { background: transparent; }
QStatusBar { background: white; border-top: 1px solid #e2e8f0; }
""".replace("__CHECK_ICON__", _CHECK_ICON)
