from __future__ import annotations

from threading import Event

from fireredasr_gui.domain.config import AppConfig
from fireredasr_gui.domain.tasks import TaskRecord, TaskResult
from fireredasr_gui.services.backend import BackendError, InferenceBackend, PartialCallback, PipelineSelection, ProgressCallback


class BackendRouter:
    """Routes synthetic demo selections to MockBackend and real paths to FireRed."""

    def __init__(self, real_backend: InferenceBackend, demo_backend: InferenceBackend):
        self.real_backend = real_backend
        self.demo_backend = demo_backend
        self._active: InferenceBackend | None = None

    @property
    def backend_name(self) -> str:
        return self._active.backend_name if self._active else "FireRedASR2S / 演示"

    @property
    def loaded_pipeline(self) -> PipelineSelection | None:
        return self._active.loaded_pipeline if self._active else None

    @property
    def worker_pid(self) -> int | None:
        return getattr(self._active, "worker_pid", None) if self._active else None

    @property
    def runtime_info(self) -> dict:
        return dict(getattr(self._active, "runtime_info", {})) if self._active else {}

    def load_pipeline(
        self,
        selection: PipelineSelection,
        config: AppConfig,
        progress: ProgressCallback,
        cancel_event: Event,
    ) -> None:
        target = self.demo_backend if selection.asr.path == "<demo>" else self.real_backend
        if self._active and self._active is not target:
            self._active.unload_pipeline()
        target.load_pipeline(selection, config, progress, cancel_event)
        self._active = target

    def transcribe(
        self,
        task: TaskRecord,
        config: AppConfig,
        progress: ProgressCallback,
        cancel_event: Event,
        partial: PartialCallback | None = None,
    ) -> TaskResult:
        if self._active is None:
            raise BackendError("请先在模型页加载流水线。")
        return self._active.transcribe(task, config, progress, cancel_event, partial)

    def unload_pipeline(self) -> None:
        if self._active:
            self._active.unload_pipeline()
        self._active = None

    def shutdown(self) -> None:
        self.real_backend.shutdown()
        self.demo_backend.shutdown()
        self._active = None
