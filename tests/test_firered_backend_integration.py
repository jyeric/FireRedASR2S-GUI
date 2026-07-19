import os
import unittest
from pathlib import Path
from threading import Event

from fireredasr_gui.domain.config import AppConfig
from fireredasr_gui.domain.models import ModelRecord, ModelType
from fireredasr_gui.domain.tasks import TaskRecord
from fireredasr_gui.services.backend import PipelineSelection
from fireredasr_gui.services.firered_backend import FireRedBackend


RUN_INTEGRATION = os.environ.get("FIREREDASR_RUN_INTEGRATION") == "1"


@unittest.skipUnless(RUN_INTEGRATION, "set FIREREDASR_RUN_INTEGRATION=1 to load real weights")
class FireRedBackendIntegrationTests(unittest.TestCase):
    def test_real_full_pipeline_transcription(self):
        root = Path(__file__).resolve().parents[2]
        aed_dir = root / "pretrained_models" / "FireRedASR2-AED"
        vad_dir = root / "pretrained_models" / "FireRedVAD" / "VAD"
        lid_dir = root / "pretrained_models" / "FireRedLID"
        punc_dir = root / "pretrained_models" / "FireRedPunc"
        audio = root / "assets" / "hello_zh.wav"
        for required in (
            aed_dir / "model.pth.tar",
            vad_dir / "model.pth.tar",
            lid_dir / "model.pth.tar",
            punc_dir / "model.pth.tar",
            punc_dir / "chinese-lert-base" / "pytorch_model.bin",
            audio,
        ):
            self.assertTrue(required.is_file(), required)

        selection = PipelineSelection(
            asr=ModelRecord("FireRedASR2-AED", ModelType.AED, str(aed_dir)),
            vad=ModelRecord("FireRedVAD", ModelType.VAD, str(vad_dir)),
            lid=ModelRecord("FireRedLID", ModelType.LID, str(lid_dir)),
            punc=ModelRecord("FireRedPunc", ModelType.PUNC, str(punc_dir)),
        )
        config = AppConfig(
            compute_device="auto",
            asr_use_gpu=True,
            asr_use_half=True,
            asr_precision="fp16",
            vad_use_gpu=True,
            lid_use_gpu=False,
            punc_use_gpu=False,
            enable_vad=True,
            enable_lid=True,
            enable_punc=True,
            return_timestamp=False,
        )
        backend = FireRedBackend()
        progress = []
        try:
            backend.load_pipeline(selection, config, lambda value, _: progress.append(value), Event())
            self.assertEqual(backend._system.asr.gui_precision, "fp16")
            result = backend.transcribe(TaskRecord(str(audio)), config, lambda value, _: progress.append(value), Event())
        finally:
            backend.shutdown()

        self.assertIn("你好", result.text)
        self.assertGreater(result.duration_s, 0)
        self.assertTrue(result.sentences)
        self.assertEqual(result.language, "zh mandarin")
        self.assertIsNotNone(result.confidence)
        self.assertIn(100, progress)


if __name__ == "__main__":
    unittest.main()
