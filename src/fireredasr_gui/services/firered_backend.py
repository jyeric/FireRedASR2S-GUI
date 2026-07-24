from __future__ import annotations

import gc
import re
import wave
from pathlib import Path
from threading import Event, RLock
from typing import Any, Callable

from fireredasr_gui.domain.config import AppConfig
from fireredasr_gui.domain.tasks import TaskRecord, TaskResult
from fireredasr_gui.services.backend import BackendError, PartialCallback, PipelineSelection, ProgressCallback
from fireredasr_gui.services.audio_preprocessor import AudioPreprocessor


SystemFactory = Callable[[Any], Any]


class FireRedBackend:
    """Real FireRedASR2S backend with imports deferred until model loading."""

    def __init__(self, system_factory: SystemFactory | None = None, audio_preprocessor=None):
        self._system_factory = system_factory
        self._audio_preprocessor = audio_preprocessor or AudioPreprocessor()
        self._system: Any | None = None
        self._selection: PipelineSelection | None = None
        self._operation_lock = RLock()

    @property
    def backend_name(self) -> str:
        return "FireRedASR2S"

    @property
    def loaded_pipeline(self) -> PipelineSelection | None:
        return self._selection

    @staticmethod
    def environment_info() -> dict[str, Any]:
        try:
            import torch
            import fireredasr2s
        except ImportError as exc:
            return {"available": False, "error": str(exc)}
        return {
            "available": True,
            "torch_version": torch.__version__,
            "fireredasr2s_version": getattr(fireredasr2s, "__version__", "unknown"),
            "cuda_available": torch.cuda.is_available(),
            "cuda_version": torch.version.cuda,
            "gpu_name": torch.cuda.get_device_name(0) if torch.cuda.is_available() else None,
        }

    @staticmethod
    def _check_cancel(cancel_event: Event) -> None:
        if cancel_event.is_set():
            raise BackendError("操作已取消")

    @staticmethod
    def _use_gpu(requested: bool, compute_device: str, cuda_available: bool) -> bool:
        if compute_device == "cpu":
            return False
        return requested and cuda_available

    @staticmethod
    def _effective_precision(config: AppConfig) -> str:
        # Preserve settings written by GUI 0.2.0, which only had use_half.
        if config.asr_precision == "fp32" and config.asr_use_half:
            return "auto"
        return config.asr_precision

    @classmethod
    def build_system_config(cls, selection: PipelineSelection, config: AppConfig):
        """Map the GUI schema to the official FireRedASR2S config objects."""

        try:
            import torch
            from fireredasr2s import FireRedAsr2SystemConfig
            from fireredasr2s.fireredasr2 import FireRedAsr2Config
            from fireredasr2s.fireredlid import FireRedLidConfig
            from fireredasr2s.fireredpunc import FireRedPuncConfig
            from fireredasr2s.fireredvad import FireRedVadConfig
        except ImportError as exc:
            raise BackendError(f"FireRedASR2S 环境不可用：{exc}") from exc

        cuda_available = torch.cuda.is_available()
        if config.compute_device == "cuda" and not cuda_available:
            raise BackendError("设置要求 CUDA，但当前 PyTorch 未检测到可用的 NVIDIA GPU。")

        asr_gpu = cls._use_gpu(config.asr_use_gpu, config.compute_device, cuda_available)
        vad_gpu = cls._use_gpu(config.vad_use_gpu, config.compute_device, cuda_available)
        lid_gpu = cls._use_gpu(config.lid_use_gpu, config.compute_device, cuda_available)
        punc_gpu = cls._use_gpu(config.punc_use_gpu, config.compute_device, cuda_available)

        total_vram = (
            torch.cuda.get_device_properties(0).total_memory
            if cuda_available else 0
        )

        # LID alone is ~3.3 GB in FP32. In automatic mode, keep large
        # auxiliary models on CPU on sub-12-GB GPUs so ASR precision has a
        # predictable effect and the full pipeline does not OOM.
        if config.compute_device == "auto" and cuda_available:
            if total_vram < 12 * 1024**3:
                lid_gpu = False
                punc_gpu = False

        precision = cls._effective_precision(config)
        if precision == "bf16" and asr_gpu and not torch.cuda.is_bf16_supported():
            raise BackendError("当前 GPU/PyTorch 不支持 BF16，请选择 FP16、FP32 或自动。")

        # Explicit CUDA mode can keep all selected modules resident on an
        # 8-GB device only if the large auxiliary checkpoints do not remain
        # in FP32. Reduced ASR precision also opts auxiliaries into FP16.
        auxiliary_half = bool(
            cuda_available
            and (precision != "fp32" or total_vram < 12 * 1024**3)
        )

        asr_config = FireRedAsr2Config(
            use_gpu=asr_gpu,
            use_half=precision != "fp32" and asr_gpu,
            beam_size=config.beam_size,
            nbest=config.nbest,
            decode_max_len=config.decode_max_len,
            softmax_smoothing=config.softmax_smoothing,
            aed_length_penalty=config.aed_length_penalty,
            eos_penalty=config.eos_penalty,
            # The released LLM decoder does not emit word timestamps.
            return_timestamp=config.return_timestamp and selection.asr.model_type.value == "aed",
            decode_min_len=config.decode_min_len,
            repetition_penalty=config.repetition_penalty,
            llm_length_penalty=config.llm_length_penalty,
            temperature=config.temperature,
            elm_dir=config.elm_dir,
            elm_weight=config.elm_weight,
        )
        vad_config = FireRedVadConfig(
            use_gpu=vad_gpu,
            smooth_window_size=config.smooth_window_size,
            speech_threshold=config.speech_threshold,
            min_speech_frame=config.min_speech_frame,
            max_speech_frame=config.max_speech_frame,
            min_silence_frame=config.min_silence_frame,
            merge_silence_frame=config.merge_silence_frame,
            extend_speech_frame=config.extend_speech_frame,
            chunk_max_frame=config.vad_chunk_max_frame,
        )
        lid_config = FireRedLidConfig(
            use_gpu=lid_gpu,
            use_half=lid_gpu and auxiliary_half,
        )
        punc_config = FireRedPuncConfig(
            use_gpu=punc_gpu,
            use_half=punc_gpu and auxiliary_half,
            sentence_max_length=config.punc_sentence_max_length,
        )
        return FireRedAsr2SystemConfig(
            vad_model_dir=selection.vad.path if selection.vad else config.vad_model_dir,
            lid_model_dir=selection.lid.path if selection.lid else config.lid_model_dir,
            asr_type=selection.asr.model_type.value,
            asr_model_dir=selection.asr.path,
            punc_model_dir=selection.punc.path if selection.punc else config.punc_model_dir,
            vad_config=vad_config,
            lid_config=lid_config,
            asr_config=asr_config,
            punc_config=punc_config,
            asr_batch_size=config.asr_batch_size,
            punc_batch_size=config.punc_batch_size,
            enable_vad=config.enable_vad,
            enable_lid=config.enable_lid,
            enable_punc=config.enable_punc,
        )

    def load_pipeline(
        self,
        selection: PipelineSelection,
        config: AppConfig,
        progress: ProgressCallback,
        cancel_event: Event,
    ) -> None:
        with self._operation_lock:
            self._check_cancel(cancel_event)
            progress(5, "检查 FireRedASR2S 环境")
            info = self.environment_info()
            if not info.get("available"):
                raise BackendError(str(info.get("error", "FireRedASR2S 环境不可用")))
            self._check_cancel(cancel_event)
            progress(15, "映射官方推理参数")
            system_config = self.build_system_config(selection, config)
            self._check_cancel(cancel_event)

            # Release the previous model before constructing another one so a
            # model switch never requires both full checkpoints in VRAM.
            self._release_system()
            progress(25, "加载模型权重（首次加载可能需要几十秒）")
            try:
                if self._system_factory is not None:
                    system = self._system_factory(system_config)
                else:
                    from fireredasr2s import FireRedAsr2System
                    system = FireRedAsr2System(system_config)
                self._apply_system_compatibility(system, selection)
                self._apply_requested_precision(system, config)
            except Exception as exc:
                self._release_system()
                raise BackendError(f"模型加载失败：{exc}") from exc
            self._system = system
            self._selection = selection
            if cancel_event.is_set():
                self._release_system()
                raise BackendError("操作已取消")
            progress(100, "真实 FireRedASR2S 流水线已就绪")

    @staticmethod
    def _apply_system_compatibility(system: Any, selection: PipelineSelection) -> None:
        """Normalize released LLM output for the all-in-one system formatter.

        FireRedASR2-LLM intentionally emits neither word timestamps nor ASR
        confidence, while FireRedAsr2System currently indexes ``confidence``.
        The adapter supplies a nullable value without modifying upstream code.
        """

        if selection.asr.model_type.value != "llm" or not hasattr(system, "asr"):
            return
        original = system.asr.transcribe

        def transcribe_with_nullable_confidence(*args, **kwargs):
            results = original(*args, **kwargs)
            for result in results:
                result.setdefault("confidence", None)
            return results

        system.asr.transcribe = transcribe_with_nullable_confidence

    @classmethod
    def _apply_requested_precision(cls, system: Any, config: AppConfig) -> None:
        """Force exact FP16/BF16 when requested instead of upstream auto mode."""

        precision = cls._effective_precision(config)
        if precision not in {"fp16", "bf16"} or not hasattr(system, "asr"):
            return
        if not getattr(system.asr.config, "use_gpu", False):
            return

        import torch

        dtype = torch.float16 if precision == "fp16" else torch.bfloat16
        model = getattr(system.asr, "model", None)
        if model is not None:
            model.to(dtype=dtype)
        external_lm = getattr(system.asr, "elm", None)
        if external_lm is not None:
            external_lm.to(dtype=dtype)

        original_extractor = system.asr.feat_extractor

        def typed_feature_extractor(*args, **kwargs):
            values = list(original_extractor(*args, **kwargs))
            if values and values[0] is not None:
                values[0] = values[0].to(dtype=dtype)
            return tuple(values)

        system.asr.feat_extractor = typed_feature_extractor
        # Features are now cast explicitly, so disable upstream's automatic
        # BF16-first branch in FireRedAsr2.transcribe.
        system.asr.config.use_half = False
        system.asr.gui_precision = precision

    def transcribe(
        self,
        task: TaskRecord,
        config: AppConfig,
        progress: ProgressCallback,
        cancel_event: Event,
        partial: PartialCallback | None = None,
    ) -> TaskResult:
        del config  # The loaded system already owns an immutable config snapshot.
        with self._operation_lock:
            if self._system is None or self._selection is None:
                raise BackendError("请先加载真实 FireRedASR2S 流水线。")
            source = Path(task.source_path)
            if not source.is_file():
                raise BackendError(f"源文件不存在：{source}")
            self._check_cancel(cancel_event)
            progress(5, "转换为 16kHz 单声道 WAV")
            try:
                with self._audio_preprocessor.prepare(source, cancel_event) as prepared:
                    self._check_cancel(cancel_event)
                    progress(15, "开始 FireRedASR2S 推理")
                    duration_s = self._wav_duration(prepared)
                    if not hasattr(self._system, "asr"):
                        raw = self._system.process(str(prepared), task.id)
                        progress(88, "ASR 后端已输出结果")
                        if partial is not None:
                            partial(self.normalize_result(raw))
                        original_transcribe = None
                    else:
                        original_transcribe = self._system.asr.transcribe
                    asr_results: list[dict[str, Any]] = []

                    def transcribe_with_updates(batch_uttid, batch_wav):
                        self._check_cancel(cancel_event)
                        results = original_transcribe(batch_uttid, batch_wav)
                        asr_results.extend(results)
                        update = self._partial_from_asr_results(asr_results, duration_s)
                        if partial is not None:
                            partial(update)
                        furthest_ms = max((item[1] for item in update.vad_segments_ms), default=0)
                        ratio = min(furthest_ms / max(duration_s * 1000, 1), 1.0)
                        percent = min(88, 20 + round(68 * ratio))
                        latest = next((item.get("text", "") for item in reversed(results) if item.get("text")), "")
                        progress(percent, f"已输出 {len(update.sentences)} 个语音段" + (f"：{latest}" if latest else ""))
                        return results

                    if original_transcribe is not None:
                        self._system.asr.transcribe = transcribe_with_updates
                        try:
                            raw = self._system.process(str(prepared), task.id)
                        finally:
                            self._system.asr.transcribe = original_transcribe
            except Exception as exc:
                if isinstance(exc, BackendError):
                    raise
                raise BackendError(f"转写失败：{exc}") from exc
            self._check_cancel(cancel_event)
            progress(95, "整理识别结果")
            result = self.normalize_result(raw)
            progress(100, "转写完成")
            return result

    @staticmethod
    def _wav_duration(path: Path) -> float:
        try:
            with wave.open(str(path), "rb") as audio:
                return audio.getnframes() / max(audio.getframerate(), 1)
        except (OSError, EOFError, wave.Error):
            return 0.0

    @staticmethod
    def _partial_from_asr_results(results: list[dict[str, Any]], duration_s: float) -> TaskResult:
        sentences: list[dict[str, Any]] = []
        words: list[dict[str, Any]] = []
        vad_segments: list[list[int]] = []
        texts: list[str] = []
        confidences: list[float] = []
        for result in results:
            text = str(result.get("text") or "").strip()
            if not text or re.search(r"(<blank>)|(<sil>)", text):
                continue
            match = re.search(r"_s(\d+)_e(\d+)$", str(result.get("uttid") or ""))
            if match:
                start_ms, end_ms = int(match.group(1)), int(match.group(2))
            else:
                start_ms, end_ms = 0, int(duration_s * 1000)
            confidence = result.get("confidence")
            sentence = {
                "start_ms": start_ms,
                "end_ms": end_ms,
                "text": text,
                "asr_confidence": confidence,
                "lang": None,
                "lang_confidence": None,
            }
            sentences.append(sentence)
            vad_segments.append([start_ms, end_ms])
            texts.append(text)
            if confidence is not None:
                confidences.append(float(confidence))
            for token, start_s, end_s in result.get("timestamp") or []:
                words.append({
                    "start_ms": start_ms + int(float(start_s) * 1000),
                    "end_ms": start_ms + int(float(end_s) * 1000),
                    "text": str(token),
                })
        return TaskResult(
            text="".join(texts),
            sentences=sentences,
            words=words,
            vad_segments_ms=vad_segments,
            duration_s=duration_s,
            confidence=(sum(confidences) / len(confidences)) if confidences else None,
        )

    @staticmethod
    def normalize_result(raw: dict[str, Any]) -> TaskResult:
        sentences = list(raw.get("sentences") or [])
        words = list(raw.get("words") or [])
        confidence_values = [
            sentence.get("asr_confidence")
            for sentence in sentences
            if sentence.get("asr_confidence") is not None
        ]
        languages = [sentence.get("lang") for sentence in sentences if sentence.get("lang")]
        vad_segments = [list(segment) for segment in (raw.get("vad_segments_ms") or [])]
        return TaskResult(
            text=str(raw.get("text") or ""),
            sentences=sentences,
            words=words,
            vad_segments_ms=vad_segments,
            duration_s=float(raw.get("dur_s") or 0.0),
            language=languages[0] if languages else None,
            confidence=(sum(confidence_values) / len(confidence_values)) if confidence_values else None,
        )

    def unload_pipeline(self) -> None:
        with self._operation_lock:
            self._release_system()

    def _release_system(self) -> None:
        self._system = None
        self._selection = None
        gc.collect()
        try:
            import torch
            if torch.cuda.is_available():
                torch.cuda.empty_cache()
        except ImportError:
            pass

    def shutdown(self) -> None:
        self.unload_pipeline()
