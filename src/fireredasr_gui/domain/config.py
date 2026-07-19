from __future__ import annotations

from dataclasses import asdict, dataclass, fields
from typing import Any, Literal


ParameterKind = Literal["bool", "int", "float", "str", "choice", "path"]


@dataclass(frozen=True)
class ParameterSpec:
    key: str
    label: str
    section: str
    kind: ParameterKind
    description: str
    minimum: float | None = None
    maximum: float | None = None
    decimals: int = 3
    choices: tuple[tuple[str, str], ...] = ()
    applies_to: tuple[str, ...] = ()


@dataclass
class AppConfig:
    # Basic / ASR common options
    compute_device: str = "auto"
    asr_type: str = "aed"
    asr_model_dir: str = ""
    asr_use_gpu: bool = True
    asr_use_half: bool = False
    asr_precision: str = "fp32"
    asr_batch_size: int = 1
    beam_size: int = 3
    decode_max_len: int = 0

    # FireRedASR2-AED options
    nbest: int = 1
    softmax_smoothing: float = 1.25
    aed_length_penalty: float = 0.6
    eos_penalty: float = 1.0
    return_timestamp: bool = True
    elm_dir: str = ""
    elm_weight: float = 0.0

    # FireRedASR2-LLM options
    decode_min_len: int = 0
    repetition_penalty: float = 1.0
    llm_length_penalty: float = 0.0
    temperature: float = 1.0

    # Module switches
    enable_vad: bool = True
    enable_lid: bool = True
    enable_punc: bool = True

    # VAD options
    vad_model_dir: str = ""
    vad_use_gpu: bool = True
    vad_chunk_max_frame: int = 30000
    smooth_window_size: int = 5
    speech_threshold: float = 0.2
    min_speech_frame: int = 20
    max_speech_frame: int = 1000
    min_silence_frame: int = 10
    merge_silence_frame: int = 50
    extend_speech_frame: int = 10

    # LID options
    lid_model_dir: str = ""
    lid_use_gpu: bool = True

    # Punctuation options
    punc_model_dir: str = ""
    punc_use_gpu: bool = True
    punc_batch_size: int = 1
    punc_with_timestamp: bool = True
    punc_sentence_max_length: int = -1

    # Input/output options
    sort_wav_by_dur: bool = False
    output_dir: str = "output"
    write_textgrid: bool = True
    write_srt: bool = True
    write_ass: bool = True
    write_txt: bool = True
    write_json: bool = True
    write_jsonl: bool = True
    save_segment: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, value: dict[str, Any]) -> "AppConfig":
        allowed = {field.name for field in fields(cls)}
        data = {key: item for key, item in value.items() if key in allowed}
        if "asr_precision" not in data and data.get("asr_use_half"):
            data["asr_precision"] = "auto"
        return cls(**data)

    def validate(self) -> list[str]:
        errors: list[str] = []
        if self.compute_device not in {"auto", "cpu", "cuda"}:
            errors.append("compute_device must be auto, cpu, or cuda")
        if self.asr_type not in {"aed", "llm"}:
            errors.append("asr_type must be aed or llm")
        if self.asr_precision not in {"auto", "fp32", "fp16", "bf16"}:
            errors.append("asr_precision must be auto, fp32, fp16, or bf16")
        for spec in PARAMETER_SPECS:
            value = getattr(self, spec.key)
            if spec.minimum is not None and isinstance(value, (int, float)) and value < spec.minimum:
                errors.append(f"{spec.key} must be >= {spec.minimum}")
            if spec.maximum is not None and isinstance(value, (int, float)) and value > spec.maximum:
                errors.append(f"{spec.key} must be <= {spec.maximum}")
        return errors

    def sync_device_flags(self) -> None:
        if self.compute_device == "cpu":
            self.asr_use_gpu = False
            self.vad_use_gpu = False
            self.lid_use_gpu = False
            self.punc_use_gpu = False
            self.asr_use_half = False
        elif self.compute_device == "cuda":
            self.asr_use_gpu = True
            self.vad_use_gpu = True
            self.lid_use_gpu = True
            self.punc_use_gpu = True

    def sync_precision_flag(self) -> None:
        self.asr_use_half = self.asr_precision != "fp32"


def _spec(
    key: str,
    label: str,
    section: str,
    kind: ParameterKind,
    description: str,
    minimum: float | None = None,
    maximum: float | None = None,
    *,
    decimals: int = 3,
    choices: tuple[tuple[str, str], ...] = (),
    applies_to: tuple[str, ...] = (),
) -> ParameterSpec:
    return ParameterSpec(
        key, label, section, kind, description, minimum, maximum,
        decimals, choices, applies_to,
    )


# Defaults follow fireredasr2s_cli.py. LLM-only options come from the official
# speech2text.py interface where the system CLI does not expose them.
PARAMETER_SPECS: tuple[ParameterSpec, ...] = (
    _spec("compute_device", "计算设备", "基础", "choice", "自动选择、CPU 或 NVIDIA CUDA。", choices=(("auto", "自动"), ("cpu", "CPU"), ("cuda", "CUDA"))),
    _spec("asr_type", "ASR 模型类型", "基础", "choice", "选择 FireRedASR2-AED 或 FireRedASR2-LLM。", choices=(("aed", "AED"), ("llm", "LLM"))),
    _spec("asr_model_dir", "ASR 模型目录", "基础", "path", "符合所选 FireRedASR2 类型的本地目录。"),
    _spec("asr_use_gpu", "ASR 使用 GPU", "ASR 通用", "bool", "对应 --asr_use_gpu。"),
    _spec("asr_precision", "ASR 推理精度", "ASR 通用", "choice", "指定自动半精度、FP32、FP16 或 BF16；CPU 总是使用 FP32。", choices=(("auto", "自动半精度"), ("fp32", "FP32"), ("fp16", "FP16"), ("bf16", "BF16"))),
    _spec("asr_batch_size", "ASR 批大小", "ASR 通用", "int", "对应 --asr_batch_size。", 1, 1024),
    _spec("beam_size", "Beam Size", "ASR 通用", "int", "束搜索大小。", 1, 100),
    _spec("decode_max_len", "最大解码长度", "ASR 通用", "int", "0 表示使用模型默认策略。", 0, 100000),
    _spec("nbest", "N-best", "AED", "int", "AED 候选数量。", 1, 100, applies_to=("aed",)),
    _spec("softmax_smoothing", "Softmax Smoothing", "AED", "float", "AED softmax 平滑参数。", 0.0, 100.0, applies_to=("aed",)),
    _spec("aed_length_penalty", "AED 长度惩罚", "AED", "float", "AED beam search 长度惩罚。", -100.0, 100.0, applies_to=("aed",)),
    _spec("eos_penalty", "EOS 惩罚", "AED", "float", "AED 结束符惩罚。", -100.0, 100.0, applies_to=("aed",)),
    _spec("return_timestamp", "返回时间戳", "AED", "bool", "返回词级时间戳。", applies_to=("aed",)),
    _spec("elm_dir", "外部 LM 目录", "AED 外部 LM", "path", "可选的 LSTM 外部语言模型目录。", applies_to=("aed",)),
    _spec("elm_weight", "外部 LM 权重", "AED 外部 LM", "float", "外部语言模型融合权重。", -100.0, 100.0, applies_to=("aed",)),
    _spec("decode_min_len", "最小解码长度", "LLM", "int", "LLM 最小生成长度。", 0, 100000, applies_to=("llm",)),
    _spec("repetition_penalty", "重复惩罚", "LLM", "float", "LLM repetition penalty。", 0.01, 100.0, applies_to=("llm",)),
    _spec("llm_length_penalty", "LLM 长度惩罚", "LLM", "float", "LLM generation 长度惩罚。", -100.0, 100.0, applies_to=("llm",)),
    _spec("temperature", "Temperature", "LLM", "float", "LLM 生成温度。", 0.01, 100.0, applies_to=("llm",)),
    _spec("enable_vad", "启用 VAD", "模块开关", "bool", "在 ASR 前进行语音活动检测。"),
    _spec("enable_lid", "启用 LID", "模块开关", "bool", "输出语言识别结果。"),
    _spec("enable_punc", "启用标点", "模块开关", "bool", "对识别文本恢复标点。"),
    _spec("vad_model_dir", "VAD 模型目录", "VAD", "path", "FireRedVAD/VAD 本地目录。"),
    _spec("vad_use_gpu", "VAD 使用 GPU", "VAD", "bool", "对应 --vad_use_gpu。"),
    _spec("vad_chunk_max_frame", "VAD 最大分块帧数", "VAD", "int", "长音频特征的最大处理块。", 1, 10000000),
    _spec("smooth_window_size", "平滑窗口", "VAD", "int", "VAD 概率平滑窗口。", 1, 10000),
    _spec("speech_threshold", "语音阈值", "VAD", "float", "判定语音的概率阈值。", 0.0, 1.0),
    _spec("min_speech_frame", "最短语音帧", "VAD", "int", "保留语音段的最小帧数。", 1, 10000000),
    _spec("max_speech_frame", "最长语音帧", "VAD", "int", "单段语音最大帧数。", 1, 10000000),
    _spec("min_silence_frame", "最短静音帧", "VAD", "int", "切分语音所需的最短静音。", 0, 10000000),
    _spec("merge_silence_frame", "合并静音帧", "VAD", "int", "间隔较短时合并相邻语音段。", 0, 10000000),
    _spec("extend_speech_frame", "语音扩展帧", "VAD", "int", "向语音段两侧扩展的帧数。", 0, 10000000),
    _spec("lid_model_dir", "LID 模型目录", "LID", "path", "FireRedLID 本地目录。"),
    _spec("lid_use_gpu", "LID 使用 GPU", "LID", "bool", "对应 --lid_use_gpu。"),
    _spec("punc_model_dir", "标点模型目录", "Punc", "path", "FireRedPunc 本地目录。"),
    _spec("punc_use_gpu", "标点使用 GPU", "Punc", "bool", "对应 --punc_use_gpu。"),
    _spec("punc_batch_size", "标点批大小", "Punc", "int", "对应 --punc_batch_size。", 1, 100000),
    _spec("punc_with_timestamp", "标点使用时间戳", "Punc", "bool", "对应 --punc_with_timestamp。"),
    _spec("punc_sentence_max_length", "标点最大句长", "Punc", "int", "-1 表示不限制。", -1, 10000000),
    _spec("sort_wav_by_dur", "按时长排序", "输入输出", "bool", "批处理前按音频时长排序。"),
    _spec("output_dir", "默认输出目录", "输入输出", "path", "任务导出的默认目录。"),
    _spec("write_txt", "导出 TXT", "输入输出", "bool", "默认写入纯文本。"),
    _spec("write_srt", "导出 SRT", "输入输出", "bool", "默认写入字幕文件。"),
    _spec("write_ass", "导出 ASS", "输入输出", "bool", "默认写入带样式的 ASS 字幕文件。"),
    _spec("write_json", "导出 JSON", "输入输出", "bool", "默认写入单任务 JSON。"),
    _spec("write_jsonl", "导出 JSONL", "输入输出", "bool", "默认追加批量 JSONL。"),
    _spec("write_textgrid", "导出 TextGrid", "输入输出", "bool", "默认写入 Praat TextGrid。"),
    _spec("save_segment", "保存 VAD 分段", "输入输出", "bool", "真实后端接入后保存分段音频。"),
)
