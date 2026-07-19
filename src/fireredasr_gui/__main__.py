from __future__ import annotations


def _write_runtime_check(output_path: str) -> int:
    import json
    import subprocess
    import traceback
    from pathlib import Path

    report: dict[str, object] = {"ok": False, "checks": {}}
    checks = report["checks"]
    assert isinstance(checks, dict)
    try:
        import huggingface_hub
        import kaldi_native_fbank
        import kaldiio
        import modelscope
        import peft
        import sentencepiece
        import soundfile
        import torch
        import torchaudio
        import transformers
        from huggingface_hub import snapshot_download as huggingface_snapshot_download
        from modelscope.hub.snapshot_download import snapshot_download as modelscope_snapshot_download
        from transformers.models.bert import BertModel
        from transformers.models.qwen2 import Qwen2ForCausalLM

        from fireredasr_gui.services.audio_preprocessor import AudioPreprocessor
        from fireredasr_gui.services.firered_backend import FireRedBackend

        del huggingface_snapshot_download, modelscope_snapshot_download, BertModel, Qwen2ForCausalLM
        checks["imports"] = {
            "torch": torch.__version__,
            "torchaudio": torchaudio.__version__,
            "transformers": transformers.__version__,
            "modelscope": getattr(modelscope, "__version__", "unknown"),
            "huggingface_hub": huggingface_hub.__version__,
            "peft": peft.__version__,
            "soundfile": soundfile.__version__,
            "sentencepiece": sentencepiece.__version__,
            "kaldiio": getattr(kaldiio, "__version__", "available"),
            "kaldi_native_fbank": getattr(kaldi_native_fbank, "__version__", "available"),
        }
        environment = FireRedBackend.environment_info()
        checks["fireredasr2s"] = environment
        if not environment.get("available"):
            raise RuntimeError(str(environment.get("error") or "FireRedASR2S import failed"))

        ffmpeg = AudioPreprocessor._find_ffmpeg()
        if not ffmpeg:
            raise RuntimeError("bundled ffmpeg was not found")
        ffmpeg_result = subprocess.run(
            [ffmpeg, "-version"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=15,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if ffmpeg_result.returncode != 0:
            raise RuntimeError("bundled ffmpeg failed to start")
        checks["ffmpeg"] = {
            "path": ffmpeg,
            "version": (ffmpeg_result.stdout.splitlines() or ["unknown"])[0],
        }
        report["ok"] = True
    except BaseException as exc:
        report["error"] = str(exc) or exc.__class__.__name__
        report["traceback"] = traceback.format_exc()

    output = Path(output_path).expanduser().resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0 if report["ok"] else 1


def main() -> int:
    import multiprocessing
    import sys

    multiprocessing.freeze_support()
    if "--runtime-check" in sys.argv:
        index = sys.argv.index("--runtime-check")
        output = sys.argv[index + 1] if index + 1 < len(sys.argv) else "RUNTIME-CHECK.json"
        return _write_runtime_check(output)
    try:
        from fireredasr_gui.app import run
    except ModuleNotFoundError as exc:
        if exc.name == "PySide6" or (exc.name and exc.name.startswith("PySide6.")):
            raise SystemExit(
                "未找到 PySide6。请等待共享 .venv 环境准备完成，"
                "再按 GUI/README.md 安装 GUI 依赖。"
            ) from exc
        raise
    return run()


if __name__ == "__main__":
    raise SystemExit(main())
