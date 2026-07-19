from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any
from uuid import uuid4


class ModelType(str, Enum):
    AED = "aed"
    LLM = "llm"
    VAD = "vad"
    LID = "lid"
    PUNC = "punc"


class ModelSource(str, Enum):
    LOCAL = "local"
    MODELSCOPE = "modelscope"
    HUGGINGFACE = "huggingface"


@dataclass(frozen=True)
class ValidationResult:
    valid: bool
    missing: tuple[str, ...] = ()
    warnings: tuple[str, ...] = ()

    @property
    def message(self) -> str:
        if self.valid:
            return "目录结构校验通过" if not self.warnings else "；".join(self.warnings)
        return "缺少文件：" + "、".join(self.missing)


@dataclass
class ModelRecord:
    name: str
    model_type: ModelType
    path: str
    source: ModelSource = ModelSource.LOCAL
    id: str = field(default_factory=lambda: uuid4().hex)
    validation_state: str = "unchecked"
    validation_message: str = "尚未校验"
    created_at: str = ""

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["model_type"] = self.model_type.value
        data["source"] = self.source.value
        return data

    @classmethod
    def from_dict(cls, value: dict[str, Any]) -> "ModelRecord":
        data = dict(value)
        data["model_type"] = ModelType(data["model_type"])
        data["source"] = ModelSource(data.get("source", "local"))
        return cls(**data)

    @property
    def display_path(self) -> str:
        try:
            return str(Path(self.path).resolve())
        except OSError:
            return self.path
