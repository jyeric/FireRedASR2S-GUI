from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any
from uuid import uuid4


class TaskStatus(str, Enum):
    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELED = "canceled"
    INTERRUPTED = "interrupted"


ALLOWED_TRANSITIONS: dict[TaskStatus, set[TaskStatus]] = {
    TaskStatus.QUEUED: {TaskStatus.RUNNING, TaskStatus.CANCELED},
    TaskStatus.RUNNING: {TaskStatus.COMPLETED, TaskStatus.FAILED, TaskStatus.CANCELED, TaskStatus.INTERRUPTED},
    TaskStatus.COMPLETED: set(),
    TaskStatus.FAILED: {TaskStatus.QUEUED},
    TaskStatus.CANCELED: {TaskStatus.QUEUED},
    TaskStatus.INTERRUPTED: {TaskStatus.QUEUED},
}


@dataclass
class TaskResult:
    text: str = ""
    sentences: list[dict[str, Any]] = field(default_factory=list)
    words: list[dict[str, Any]] = field(default_factory=list)
    vad_segments_ms: list[list[int]] = field(default_factory=list)
    duration_s: float = 0.0
    language: str | None = None
    confidence: float | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, value: dict[str, Any] | None) -> "TaskResult | None":
        return cls(**value) if value else None


@dataclass
class TaskRecord:
    source_path: str
    id: str = field(default_factory=lambda: uuid4().hex)
    status: TaskStatus = TaskStatus.QUEUED
    progress: int = 0
    error: str = ""
    result: TaskResult | None = None
    model_snapshot: str = ""
    config_snapshot: dict[str, Any] = field(default_factory=dict)
    created_at: str = ""
    updated_at: str = ""

    @property
    def name(self) -> str:
        return Path(self.source_path).name

    def transition(self, target: TaskStatus) -> None:
        if target not in ALLOWED_TRANSITIONS[self.status]:
            raise ValueError(f"invalid task transition: {self.status.value} -> {target.value}")
        self.status = target
        if target == TaskStatus.QUEUED:
            self.progress = 0
            self.error = ""
            self.result = None
        elif target == TaskStatus.COMPLETED:
            self.progress = 100

    def to_dict(self) -> dict[str, Any]:
        value = asdict(self)
        value["status"] = self.status.value
        return value
