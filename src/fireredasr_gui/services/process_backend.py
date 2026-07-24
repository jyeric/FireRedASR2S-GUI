from __future__ import annotations

import multiprocessing
import os
import traceback
from multiprocessing.connection import Connection
from threading import Event, RLock
from typing import Any

from fireredasr_gui.domain.config import AppConfig
from fireredasr_gui.domain.tasks import TaskRecord, TaskResult
from fireredasr_gui.services.backend import BackendError, PartialCallback, PipelineSelection, ProgressCallback


def _runtime_info(backend, config: AppConfig) -> dict[str, Any]:
    info: dict[str, Any] = {
        "pid": os.getpid(),
        "precision": backend._effective_precision(config) if hasattr(backend, "_effective_precision") else "test",
    }
    if not hasattr(backend, "_effective_precision"):
        return info
    try:
        import torch
        if torch.cuda.is_available():
            info.update({
                "cuda_allocated_mb": round(torch.cuda.memory_allocated() / 1024 / 1024, 1),
                "cuda_reserved_mb": round(torch.cuda.memory_reserved() / 1024 / 1024, 1),
            })
    except ImportError:
        pass
    system = getattr(backend, "_system", None)
    system_config = getattr(system, "config", None)
    if system_config is not None:
        info["devices"] = {
            "ASR": "GPU" if system_config.asr_config.use_gpu else "CPU",
            "VAD": "GPU" if system_config.enable_vad and system_config.vad_config.use_gpu else "CPU",
            "LID": "GPU" if system_config.enable_lid and system_config.lid_config.use_gpu else "CPU",
            "Punc": "GPU" if system_config.enable_punc and system_config.punc_config.use_gpu else "CPU",
        }
    return info


def _backend_worker(connection: Connection, engine_kind: str, cancel_event) -> None:
    """Top-level spawn target; all model objects live only in this process."""

    if engine_kind == "real":
        from fireredasr_gui.services.firered_backend import FireRedBackend
        backend = FireRedBackend()
    elif engine_kind == "test":
        from fireredasr_gui.services.mock_backend import MockBackend
        backend = MockBackend(delay=0.01)
    else:
        connection.send(("error", f"unknown engine kind: {engine_kind}", ""))
        connection.close()
        return

    def progress(value: int, message: str) -> None:
        connection.send(("progress", value, message))

    def partial(result: TaskResult) -> None:
        connection.send(("partial", result))

    try:
        while True:
            try:
                command, payload = connection.recv()
            except EOFError:
                break
            try:
                if command == "load":
                    selection, config = payload
                    backend.load_pipeline(selection, config, progress, cancel_event)
                    connection.send(("result", _runtime_info(backend, config)))
                elif command == "transcribe":
                    task, config = payload
                    result = backend.transcribe(
                        task, config, progress, cancel_event, partial
                    )
                    connection.send(("result", result))
                elif command == "shutdown":
                    backend.shutdown()
                    connection.send(("result", True))
                    break
                else:
                    raise BackendError(f"未知后端命令：{command}")
            except BaseException as exc:
                detail = "" if isinstance(exc, BackendError) else traceback.format_exc()
                connection.send(("error", str(exc) or exc.__class__.__name__, detail))
    finally:
        try:
            backend.shutdown()
        finally:
            connection.close()


class ProcessFireRedBackend:
    """FireRed backend hosted in a disposable spawn process.

    Ending the worker is the only cross-platform way to guarantee that Torch
    checkpoint heaps, CUDA contexts, and allocator caches return to the OS.
    """

    def __init__(self, engine_kind: str = "real"):
        self.engine_kind = engine_kind
        self._context = multiprocessing.get_context("spawn")
        self._process: multiprocessing.Process | None = None
        self._connection: Connection | None = None
        self._selection: PipelineSelection | None = None
        self._runtime_info: dict[str, Any] = {}
        self._worker_cancel = None
        self._lock = RLock()

    @property
    def backend_name(self) -> str:
        return "FireRedASR2S · 独立进程" if self.engine_kind == "real" else "测试进程后端"

    @property
    def loaded_pipeline(self) -> PipelineSelection | None:
        return self._selection

    @property
    def worker_pid(self) -> int | None:
        return self._process.pid if self._process and self._process.is_alive() else None

    @property
    def runtime_info(self) -> dict[str, Any]:
        return dict(self._runtime_info)

    @property
    def is_worker_alive(self) -> bool:
        return bool(self._process and self._process.is_alive())

    def _start_worker(self) -> None:
        parent, child = self._context.Pipe(duplex=True)
        worker_cancel = self._context.Event()
        process = self._context.Process(
            target=_backend_worker,
            args=(child, self.engine_kind, worker_cancel),
            name="FireRedASR2S-Inference",
            daemon=True,
        )
        process.start()
        child.close()
        self._connection = parent
        self._process = process
        self._worker_cancel = worker_cancel

    def _request(
        self,
        command: str,
        payload: Any,
        progress: ProgressCallback,
        cancel_event: Event,
        partial: PartialCallback | None = None,
    ) -> Any:
        if not self._process or not self._connection:
            raise BackendError("推理进程未启动。")
        if cancel_event.is_set():
            raise BackendError("操作已取消。")
        self._worker_cancel.clear()
        self._connection.send((command, payload))
        cancellation_sent = False
        while True:
            if cancel_event.is_set() and not cancellation_sent:
                # Cancel only the active audio operation.  The process and its
                # resident model remain available until explicit unloading.
                self._worker_cancel.set()
                cancellation_sent = True
            if self._connection.poll(0.1):
                message = self._connection.recv()
                kind = message[0]
                if kind == "progress":
                    progress(int(message[1]), str(message[2]))
                elif kind == "partial":
                    if partial is not None:
                        partial(message[1])
                elif kind == "result":
                    return message[1]
                elif kind == "error":
                    detail = str(message[2]).strip()
                    raise BackendError(str(message[1]) + (f"\n{detail}" if detail else ""))
            if not self._process.is_alive():
                exit_code = self._process.exitcode
                self._stop_worker(force=False)
                raise BackendError(f"推理进程意外退出，退出码：{exit_code}")

    def load_pipeline(
        self,
        selection: PipelineSelection,
        config: AppConfig,
        progress: ProgressCallback,
        cancel_event: Event,
    ) -> None:
        with self._lock:
            # A fresh process also guarantees that switching models cannot
            # inherit allocator caches from the previous checkpoint.
            self._stop_worker(force=True)
            self._start_worker()
            try:
                info = self._request("load", (selection, config), progress, cancel_event)
            except Exception:
                self._stop_worker(force=True)
                raise
            self._selection = selection
            self._runtime_info = dict(info or {})

    def transcribe(
        self,
        task: TaskRecord,
        config: AppConfig,
        progress: ProgressCallback,
        cancel_event: Event,
        partial: PartialCallback | None = None,
    ) -> TaskResult:
        with self._lock:
            if self._selection is None:
                raise BackendError("请先加载真实 FireRedASR2S 流水线。")
            result = self._request("transcribe", (task, config), progress, cancel_event, partial)
            if not isinstance(result, TaskResult):
                raise BackendError("推理进程返回了无效结果。")
            return result

    def unload_pipeline(self) -> None:
        with self._lock:
            if self._process and self._connection and self._process.is_alive():
                try:
                    self._connection.send(("shutdown", None))
                    if self._connection.poll(5.0):
                        self._connection.recv()
                except (BrokenPipeError, EOFError, OSError):
                    pass
            # Terminate even after graceful cleanup: process exit is the
            # memory-release boundary promised by the UI.
            self._stop_worker(force=True)

    def _stop_worker(self, force: bool) -> None:
        process = self._process
        connection = self._connection
        self._process = None
        self._connection = None
        self._worker_cancel = None
        self._selection = None
        self._runtime_info = {}
        if connection is not None:
            try:
                connection.close()
            except OSError:
                pass
        if process is None:
            return
        if process.is_alive() and force:
            process.terminate()
        process.join(timeout=5)
        if process.is_alive():
            process.kill()
            process.join(timeout=5)
        try:
            process.close()
        except ValueError:
            pass

    def shutdown(self) -> None:
        self.unload_pipeline()
