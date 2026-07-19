from __future__ import annotations

from dataclasses import dataclass
from threading import Event
from typing import Callable, Protocol, runtime_checkable

from fireredasr_gui.domain.config import AppConfig
from fireredasr_gui.domain.models import ModelRecord
from fireredasr_gui.domain.tasks import TaskRecord, TaskResult


ProgressCallback = Callable[[int, str], None]
PartialCallback = Callable[[TaskResult], None]


class BackendError(RuntimeError):
    """An error suitable for display in the GUI."""


@dataclass(frozen=True)
class PipelineSelection:
    asr: ModelRecord
    vad: ModelRecord | None = None
    lid: ModelRecord | None = None
    punc: ModelRecord | None = None

    @property
    def display_name(self) -> str:
        return f"{self.asr.name} ({self.asr.model_type.value.upper()})"


@runtime_checkable
class InferenceBackend(Protocol):
    @property
    def backend_name(self) -> str: ...

    @property
    def loaded_pipeline(self) -> PipelineSelection | None: ...

    def load_pipeline(
        self,
        selection: PipelineSelection,
        config: AppConfig,
        progress: ProgressCallback,
        cancel_event: Event,
    ) -> None: ...

    def unload_pipeline(self) -> None: ...

    def transcribe(
        self,
        task: TaskRecord,
        config: AppConfig,
        progress: ProgressCallback,
        cancel_event: Event,
        partial: PartialCallback | None = None,
    ) -> TaskResult: ...

    def shutdown(self) -> None: ...
