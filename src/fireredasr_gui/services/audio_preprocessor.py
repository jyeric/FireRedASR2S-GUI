from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path
from threading import Event
from typing import Iterator

from fireredasr_gui.services.backend import BackendError


class AudioPreprocessor:
    """Convert GUI audio/video inputs to FireRedASR's required PCM WAV."""

    def __init__(self, ffmpeg_path: str | None = None):
        self.ffmpeg_path = ffmpeg_path or self._find_ffmpeg()

    @staticmethod
    def _find_ffmpeg() -> str | None:
        candidates: list[Path] = []
        bundle_root = getattr(sys, "_MEIPASS", None)
        if bundle_root:
            candidates.append(Path(bundle_root) / "ffmpeg.exe")
        executable_dir = Path(sys.executable).resolve().parent
        candidates.extend((
            executable_dir / "ffmpeg.exe",
            executable_dir / "_internal" / "ffmpeg.exe",
        ))
        for candidate in candidates:
            if candidate.is_file():
                return str(candidate)
        return shutil.which("ffmpeg")

    @contextmanager
    def prepare(self, source: Path, cancel_event: Event) -> Iterator[Path]:
        if not self.ffmpeg_path:
            raise BackendError("未找到 ffmpeg，无法转换输入音视频。")
        with tempfile.TemporaryDirectory(prefix="fireredasr-gui-") as temporary:
            output = Path(temporary) / "audio-16k-mono.wav"
            command = [
                self.ffmpeg_path,
                "-hide_banner",
                "-loglevel", "error",
                "-nostdin",
                "-y",
                "-i", str(source),
                "-vn",
                "-ar", "16000",
                "-ac", "1",
                "-acodec", "pcm_s16le",
                str(output),
            ]
            process = subprocess.Popen(
                command,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            while process.poll() is None:
                if cancel_event.is_set():
                    process.terminate()
                    try:
                        process.wait(timeout=3)
                    except subprocess.TimeoutExpired:
                        process.kill()
                    raise BackendError("音频转换已取消")
                time.sleep(0.05)
            _, stderr = process.communicate()
            if process.returncode != 0 or not output.is_file():
                detail = (stderr or "ffmpeg 未生成输出文件").strip()
                raise BackendError(f"音视频转换失败：{detail}")
            yield output


class PassthroughAudioPreprocessor:
    """Test adapter that preserves an already valid input path."""

    @contextmanager
    def prepare(self, source: Path, cancel_event: Event) -> Iterator[Path]:
        if cancel_event.is_set():
            raise BackendError("操作已取消")
        yield source
