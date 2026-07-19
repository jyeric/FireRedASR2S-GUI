from __future__ import annotations

import time
from pathlib import Path
from threading import Event, Lock

from fireredasr_gui.domain.config import AppConfig
from fireredasr_gui.domain.tasks import TaskRecord, TaskResult
from fireredasr_gui.services.backend import BackendError, PartialCallback, PipelineSelection, ProgressCallback


class MockBackend:
    """Deterministic demonstration backend used until FireRedASR is ready."""

    def __init__(self, delay: float = 0.04):
        self._selection: PipelineSelection | None = None
        self._delay = delay
        self._lock = Lock()

    @property
    def backend_name(self) -> str:
        return "演示后端"

    @property
    def loaded_pipeline(self) -> PipelineSelection | None:
        return self._selection

    def load_pipeline(
        self,
        selection: PipelineSelection,
        config: AppConfig,
        progress: ProgressCallback,
        cancel_event: Event,
    ) -> None:
        del config
        with self._lock:
            for value, message in (
                (10, "检查模型配置"),
                (35, "初始化演示后端"),
                (65, "模拟加载 ASR 模型"),
                (85, "模拟加载辅助模块"),
                (100, "模型已在演示后端中就绪"),
            ):
                self._check_cancel(cancel_event)
                time.sleep(self._delay)
                progress(value, message)
            self._selection = selection

    def unload_pipeline(self) -> None:
        with self._lock:
            self._selection = None

    def transcribe(
        self,
        task: TaskRecord,
        config: AppConfig,
        progress: ProgressCallback,
        cancel_event: Event,
        partial: PartialCallback | None = None,
    ) -> TaskResult:
        if self._selection is None:
            raise BackendError("请先在模型页加载 ASR 模型。")
        emitted_partial = False
        for value in range(5, 101, 5):
            self._check_cancel(cancel_event)
            time.sleep(self._delay)
            progress(value, "演示转写处理中")
            if partial and value >= 50 and not emitted_partial:
                partial(TaskResult(
                    text=f"这是 {Path(task.source_path).stem} 的部分演示结果…",
                    sentences=[{
                        "start_ms": 0, "end_ms": 3500,
                        "text": f"这是 {Path(task.source_path).stem} 的部分演示结果…",
                        "asr_confidence": 0.9, "lang": None,
                    }],
                    duration_s=8.0,
                ))
                emitted_partial = True

        stem = Path(task.source_path).stem
        model_name = self._selection.asr.name
        text = f"这是 {stem} 的演示转写结果，当前模型为 {model_name}。"
        duration_s = 8.0
        sentences = [{
            "start_ms": 0,
            "end_ms": 8000,
            "text": text,
            "asr_confidence": 0.98 if self._selection.asr.model_type.value == "aed" else None,
            "lang": "zh mandarin" if config.enable_lid else None,
            "lang_confidence": 0.99 if config.enable_lid else None,
        }]
        words = []
        if config.return_timestamp and self._selection.asr.model_type.value == "aed":
            words = [
                {"start_ms": 0, "end_ms": 1300, "text": "这是"},
                {"start_ms": 1300, "end_ms": 3000, "text": stem},
                {"start_ms": 3000, "end_ms": 8000, "text": "演示结果"},
            ]
        return TaskResult(
            text=text,
            sentences=sentences,
            words=words,
            vad_segments_ms=[[0, 8000]] if config.enable_vad else [],
            duration_s=duration_s,
            language="zh mandarin" if config.enable_lid else None,
            confidence=0.98 if self._selection.asr.model_type.value == "aed" else None,
        )

    def shutdown(self) -> None:
        self.unload_pipeline()

    @staticmethod
    def _check_cancel(cancel_event: Event) -> None:
        if cancel_event.is_set():
            raise BackendError("操作已取消")
