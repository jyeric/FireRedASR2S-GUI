from __future__ import annotations

import traceback
from collections.abc import Callable

from PySide6.QtCore import QObject, QRunnable, Signal, Slot


class WorkerSignals(QObject):
    progress = Signal(int, str)
    partial = Signal(object)
    result = Signal(object)
    error = Signal(str)
    finished = Signal()


class OperationWorker(QRunnable):
    def __init__(self, operation: Callable[[Callable[[int, str], None]], object]):
        super().__init__()
        self.operation = operation
        self.signals = WorkerSignals()

    @Slot()
    def run(self) -> None:
        try:
            result = self.operation(self.signals.progress.emit)
            self.signals.result.emit(result)
        except Exception as exc:  # UI boundary: convert failures to a visible message
            message = str(exc).strip() or exc.__class__.__name__
            traceback.print_exc()
            self.signals.error.emit(message)
        finally:
            self.signals.finished.emit()
