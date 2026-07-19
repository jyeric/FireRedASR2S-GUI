from __future__ import annotations

import importlib.util
import multiprocessing
import os
import re
import shutil
import traceback
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from multiprocessing.connection import Connection
from pathlib import Path
from threading import Event
from typing import Protocol
from uuid import uuid4

from fireredasr_gui.domain.models import ModelRecord, ModelSource
from fireredasr_gui.services.model_service import ModelValidator, OfficialModel


DownloadProgress = Callable[[int, str], None]


class ModelDownloadError(RuntimeError):
    """A user-visible official-model download failure."""


class ModelDownloadCancelled(ModelDownloadError):
    """Raised when the user cancels an in-flight download."""


class ModelDownloader(Protocol):
    source: ModelSource

    def download(
        self,
        repository_id: str,
        destination: Path,
        progress: DownloadProgress,
        cancel_event: Event,
    ) -> None: ...


@dataclass(frozen=True)
class DownloadedModel:
    record: ModelRecord
    reused_existing: bool = False


_PROVIDER_LABELS = {
    ModelSource.MODELSCOPE: "ModelScope",
    ModelSource.HUGGINGFACE: "Hugging Face",
}

_PROVIDER_MODULES = {
    ModelSource.MODELSCOPE: "modelscope",
    ModelSource.HUGGINGFACE: "huggingface_hub",
}


def _snapshot_download_process(
    source_value: str,
    repository_id: str,
    destination: str,
    connection: Connection,
) -> None:
    """Run a provider API in a disposable process so Cancel can stop I/O."""

    try:
        source = ModelSource(source_value)
        if source == ModelSource.MODELSCOPE:
            from modelscope.hub.snapshot_download import snapshot_download

            snapshot_download(model_id=repository_id, local_dir=destination)
        elif source == ModelSource.HUGGINGFACE:
            from huggingface_hub import snapshot_download

            snapshot_download(repo_id=repository_id, local_dir=destination)
        else:  # Defensive: only remote sources are accepted by the parent.
            raise ValueError(f"不支持的模型来源：{source.value}")
        connection.send(("ok", ""))
    except BaseException as exc:  # Process boundary: only send serializable text.
        connection.send(("error", str(exc).strip() or exc.__class__.__name__, traceback.format_exc()))
    finally:
        connection.close()


def _directory_stats(root: Path) -> tuple[int, int]:
    file_count = 0
    total_bytes = 0
    try:
        paths = root.rglob("*")
        for path in paths:
            try:
                if path.is_file():
                    file_count += 1
                    total_bytes += path.stat().st_size
            except OSError:
                continue
    except OSError:
        pass
    return file_count, total_bytes


def _format_bytes(size: int) -> str:
    value = float(size)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if value < 1024 or unit == "TB":
            return f"{value:.1f} {unit}" if unit != "B" else f"{int(value)} B"
        value /= 1024
    return f"{size} B"


class SnapshotApiDownloader:
    """Download a repository with the provider's installed Python API.

    Provider APIs do not expose a shared byte-total callback. The UI therefore
    uses an indeterminate progress bar while this class reports received bytes
    and file counts. Validation/install phases resume determinate percentages.
    """

    def __init__(self, source: ModelSource):
        if source not in _PROVIDER_MODULES:
            raise ValueError(f"不支持的下载来源：{source.value}")
        self.source = source

    def _ensure_dependency(self) -> None:
        module = _PROVIDER_MODULES[self.source]
        try:
            available = importlib.util.find_spec(module) is not None
        except (ImportError, ValueError):
            available = False
        if not available:
            label = _PROVIDER_LABELS[self.source]
            raise ModelDownloadError(
                f"当前共享 Python 环境未安装 {module}，无法使用 {label} 下载。"
                f"请先安装 {module} 后重试。"
            )

    def download(
        self,
        repository_id: str,
        destination: Path,
        progress: DownloadProgress,
        cancel_event: Event,
    ) -> None:
        self._ensure_dependency()
        if cancel_event.is_set():
            raise ModelDownloadCancelled("模型下载已取消。")

        context = multiprocessing.get_context("spawn")
        receiver, sender = context.Pipe(duplex=False)
        process = context.Process(
            target=_snapshot_download_process,
            args=(self.source.value, repository_id, str(destination), sender),
            name=f"OfficialModelDownload-{self.source.value}",
            daemon=True,
        )
        process.start()
        sender.close()
        label = _PROVIDER_LABELS[self.source]
        progress(-1, f"正在连接 {label}：{repository_id}")
        previous_stats = (-1, -1)
        response: tuple[str, str, str] | tuple[str, str] | None = None

        try:
            while True:
                if cancel_event.is_set():
                    if process.is_alive():
                        process.terminate()
                    process.join(timeout=5)
                    if process.is_alive():
                        process.kill()
                        process.join(timeout=2)
                    raise ModelDownloadCancelled("模型下载已取消，临时文件已清理。")

                if receiver.poll(0.15):
                    try:
                        response = receiver.recv()
                    except EOFError:
                        response = None
                    break

                stats = _directory_stats(destination)
                if stats != previous_stats:
                    files, received = stats
                    progress(-1, f"正在从 {label} 下载 · {files} 个文件 · 已接收 {_format_bytes(received)}")
                    previous_stats = stats

                if not process.is_alive():
                    if receiver.poll(0.2):
                        try:
                            response = receiver.recv()
                        except EOFError:
                            response = None
                    break
        finally:
            receiver.close()
            if process.is_alive():
                process.terminate()
            process.join(timeout=5)

        if not response:
            raise ModelDownloadError(f"{label} 下载进程意外退出（退出码 {process.exitcode}）。")
        if response[0] == "error":
            raise ModelDownloadError(f"{label} 下载失败：{response[1]}")


class OfficialModelDownloadService:
    def __init__(self, downloaders: Mapping[ModelSource, ModelDownloader] | None = None):
        self.downloaders: dict[ModelSource, ModelDownloader] = dict(downloaders or {
            ModelSource.MODELSCOPE: SnapshotApiDownloader(ModelSource.MODELSCOPE),
            ModelSource.HUGGINGFACE: SnapshotApiDownloader(ModelSource.HUGGINGFACE),
        })

    @staticmethod
    def _folder_name(model: OfficialModel) -> str:
        safe = re.sub(r"[^A-Za-z0-9._-]+", "-", model.display_name).strip(".-")
        if not safe:
            raise ModelDownloadError("官方模型名称无法转换为安全的目标目录名。")
        return safe

    @staticmethod
    def _record(
        model: OfficialModel,
        source: ModelSource,
        installed_root: Path,
        validation_message: str,
    ) -> ModelRecord:
        inference_path = installed_root / model.inference_subdir if model.inference_subdir else installed_root
        return ModelRecord(
            name=model.display_name,
            model_type=model.model_type,
            path=str(inference_path),
            source=source,
            validation_state="valid",
            validation_message=validation_message,
        )

    def download(
        self,
        model: OfficialModel,
        source: ModelSource,
        destination_root: str | Path,
        progress: DownloadProgress,
        cancel_event: Event,
    ) -> DownloadedModel:
        if source not in (ModelSource.MODELSCOPE, ModelSource.HUGGINGFACE):
            raise ModelDownloadError("官方模型只能从 ModelScope 或 Hugging Face 下载。")
        downloader = self.downloaders.get(source)
        if downloader is None:
            raise ModelDownloadError(f"未配置 {_PROVIDER_LABELS[source]} 下载器。")
        if cancel_event.is_set():
            raise ModelDownloadCancelled("模型下载已取消。")

        repository_id = model.modelscope_id if source == ModelSource.MODELSCOPE else model.huggingface_id
        raw_destination = str(destination_root).strip()
        if not raw_destination:
            raise ModelDownloadError("请选择模型保存目录。")
        root = Path(raw_destination).expanduser()
        try:
            root.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise ModelDownloadError(f"无法创建模型保存目录：{root}（{exc}）") from exc
        if not root.is_dir():
            raise ModelDownloadError(f"模型保存位置不是目录：{root}")

        final_root = root / self._folder_name(model)
        final_inference_path = final_root / model.inference_subdir if model.inference_subdir else final_root
        if final_root.exists():
            validation = ModelValidator.validate(model.model_type, final_inference_path)
            if validation.valid:
                progress(100, "目标目录中的模型已存在并通过校验")
                return DownloadedModel(
                    self._record(model, source, final_root, validation.message),
                    reused_existing=True,
                )
            raise ModelDownloadError(
                f"目标目录已存在且校验未通过：{final_root}\n{validation.message}\n"
                "请移走该目录，或选择其他保存目录后重试。"
            )

        temporary_root = root / f".{final_root.name}.download-{uuid4().hex}.tmp"
        installed = False
        try:
            temporary_root.mkdir()
            progress(0, f"准备下载 {model.display_name}")
            downloader.download(repository_id, temporary_root, progress, cancel_event)
            if cancel_event.is_set():
                raise ModelDownloadCancelled("模型下载已取消，临时文件已清理。")

            progress(90, "下载完成，正在校验模型目录")
            temporary_inference_path = (
                temporary_root / model.inference_subdir if model.inference_subdir else temporary_root
            )
            validation = ModelValidator.validate(model.model_type, temporary_inference_path)
            if not validation.valid:
                raise ModelDownloadError(f"下载内容未通过目录校验：{validation.message}")
            if cancel_event.is_set():
                raise ModelDownloadCancelled("模型下载已取消，临时文件已清理。")

            progress(96, "校验通过，正在安装到目标目录")
            if final_root.exists():
                raise ModelDownloadError(f"安装前目标目录被其他程序创建：{final_root}")
            os.replace(temporary_root, final_root)
            installed = True
            record = self._record(model, source, final_root, validation.message)
            progress(100, f"{model.display_name} 下载并校验完成")
            return DownloadedModel(record)
        except ModelDownloadError:
            raise
        except OSError as exc:
            raise ModelDownloadError(f"模型文件安装失败：{exc}") from exc
        except Exception as exc:
            raise ModelDownloadError(f"模型下载失败：{str(exc).strip() or exc.__class__.__name__}") from exc
        finally:
            if not installed and temporary_root.exists():
                shutil.rmtree(temporary_root, ignore_errors=True)
