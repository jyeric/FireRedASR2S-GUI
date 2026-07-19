from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from fireredasr_gui.domain.models import ModelType, ValidationResult


@dataclass(frozen=True)
class OfficialModel:
    model_type: ModelType
    display_name: str
    modelscope_id: str
    huggingface_id: str
    inference_subdir: str = ""


OFFICIAL_MODEL_CATALOG: tuple[OfficialModel, ...] = (
    OfficialModel(ModelType.AED, "FireRedASR2-AED", "xukaituo/FireRedASR2-AED", "FireRedTeam/FireRedASR2-AED"),
    OfficialModel(ModelType.LLM, "FireRedASR2-LLM", "xukaituo/FireRedASR2-LLM", "FireRedTeam/FireRedASR2-LLM"),
    OfficialModel(
        ModelType.VAD,
        "FireRedVAD",
        "xukaituo/FireRedVAD",
        "FireRedTeam/FireRedVAD",
        inference_subdir="VAD",
    ),
    OfficialModel(ModelType.LID, "FireRedLID", "xukaituo/FireRedLID", "FireRedTeam/FireRedLID"),
    OfficialModel(ModelType.PUNC, "FireRedPunc", "xukaituo/FireRedPunc", "FireRedTeam/FireRedPunc"),
)


class ModelValidator:
    REQUIRED_FILES: dict[ModelType, tuple[str, ...]] = {
        ModelType.AED: ("cmvn.ark", "model.pth.tar", "dict.txt", "train_bpe1000.model"),
        ModelType.LLM: (
            "cmvn.ark", "model.pth.tar", "asr_encoder.pth.tar",
            "Qwen2-7B-Instruct/config.json", "Qwen2-7B-Instruct/tokenizer_config.json",
        ),
        ModelType.VAD: ("cmvn.ark", "model.pth.tar"),
        ModelType.LID: ("cmvn.ark", "model.pth.tar", "dict.txt"),
        ModelType.PUNC: (
            "model.pth.tar", "chinese-bert-wwm-ext_vocab.txt", "out_dict",
            "chinese-lert-base/config.json", "chinese-lert-base/tokenizer_config.json",
        ),
    }

    @classmethod
    def validate(cls, model_type: ModelType, path: str | Path) -> ValidationResult:
        root = Path(path).expanduser()
        if not root.is_dir():
            return ValidationResult(False, ("模型目录不存在",))
        missing = tuple(relative for relative in cls.REQUIRED_FILES[model_type] if not (root / relative).exists())
        warnings: list[str] = []
        if model_type == ModelType.LLM:
            llm_dir = root / "Qwen2-7B-Instruct"
            has_weight = any(llm_dir.glob("*.safetensors")) or any(llm_dir.glob("pytorch_model*.bin"))
            if not has_weight:
                missing += ("Qwen2-7B-Instruct/*.safetensors 或 pytorch_model*.bin",)
        if model_type == ModelType.PUNC:
            bert_dir = root / "chinese-lert-base"
            has_weight = any(bert_dir.glob("*.safetensors")) or any(bert_dir.glob("pytorch_model*.bin"))
            if not has_weight:
                missing += ("chinese-lert-base 模型权重",)
        if not missing and model_type == ModelType.LLM:
            warnings.append("LLM 模型体积较大；CPU 推理可能非常缓慢")
        return ValidationResult(not missing, missing, tuple(warnings))
