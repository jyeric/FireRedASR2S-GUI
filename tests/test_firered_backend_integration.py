import os
import unittest
from pathlib import Path
from threading import Event

from fireredasr_gui.domain.config import AppConfig
from fireredasr_gui.domain.models import ModelRecord, ModelType
from fireredasr_gui.domain.tasks import TaskRecord
from fireredasr_gui.services.backend import PipelineSelection
from fireredasr_gui.services.process_backend import ProcessFireRedBackend


RUN_INTEGRATION = os.environ.get("FIREREDASR_RUN_INTEGRATION") == "1"


@unittest.skipUnless(RUN_INTEGRATION, "set FIREREDASR_RUN_INTEGRATION=1 to load real weights")
class FireRedBackendIntegrationTests(unittest.TestCase):
    @staticmethod
    def _full_selection(root: Path) -> PipelineSelection:
        return PipelineSelection(
            asr=ModelRecord(
                "FireRedASR2-AED", ModelType.AED,
                str(root / "pretrained_models" / "FireRedASR2-AED"),
            ),
            vad=ModelRecord(
                "FireRedVAD", ModelType.VAD,
                str(root / "pretrained_models" / "FireRedVAD" / "VAD"),
            ),
            lid=ModelRecord(
                "FireRedLID", ModelType.LID,
                str(root / "pretrained_models" / "FireRedLID"),
            ),
            punc=ModelRecord(
                "FireRedPunc", ModelType.PUNC,
                str(root / "pretrained_models" / "FireRedPunc"),
            ),
        )

    def test_fp16_uses_materially_less_asr_cuda_memory_than_fp32(self):
        root = Path(__file__).resolve().parents[2]
        aed_dir = root / "pretrained_models" / "FireRedASR2-AED"
        selection = PipelineSelection(
            asr=ModelRecord("FireRedASR2-AED", ModelType.AED, str(aed_dir)),
        )
        allocated = {}
        backend = ProcessFireRedBackend()
        try:
            for precision in ("fp16", "fp32"):
                config = AppConfig(
                    compute_device="auto",
                    asr_use_gpu=True,
                    asr_use_half=precision != "fp32",
                    asr_precision=precision,
                    enable_vad=False,
                    enable_lid=False,
                    enable_punc=False,
                    return_timestamp=False,
                )
                backend.load_pipeline(selection, config, lambda *_: None, Event())
                allocated[precision] = backend.runtime_info["cuda_allocated_mb"]
                backend.unload_pipeline()
                self.assertFalse(backend.is_worker_alive)
        finally:
            backend.shutdown()

        self.assertGreater(allocated["fp32"], 0)
        self.assertLess(allocated["fp16"], allocated["fp32"] * 0.7, allocated)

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
        backend = ProcessFireRedBackend()
        progress = []
        transcribe_progress = []
        partials = []
        try:
            backend.load_pipeline(selection, config, lambda value, _: progress.append(value), Event())
            self.assertIsNotNone(backend.worker_pid)
            self.assertEqual(backend.runtime_info["precision"], "fp16")
            self.assertGreater(backend.runtime_info.get("cuda_allocated_mb", 0), 0)
            self.assertEqual(backend.runtime_info["devices"]["LID"], "CPU")
            self.assertEqual(backend.runtime_info["devices"]["Punc"], "CPU")
            result = backend.transcribe(
                TaskRecord(str(audio)),
                config,
                lambda value, _: transcribe_progress.append(value),
                Event(),
                partials.append,
            )
            backend.unload_pipeline()
            self.assertFalse(backend.is_worker_alive)
            self.assertIsNone(backend.worker_pid)
        finally:
            backend.shutdown()

        self.assertIn("你好", result.text)
        self.assertGreater(result.duration_s, 0)
        self.assertTrue(result.sentences)
        self.assertEqual(result.language, "zh mandarin")
        self.assertIsNotNone(result.confidence)
        self.assertIn(100, progress)
        self.assertTrue(partials)
        self.assertIn("你好世界", partials[-1].text)
        self.assertTrue(any(20 < value < 95 for value in transcribe_progress), transcribe_progress)

    def test_real_full_pipeline_all_cuda_on_8gb_profile(self):
        root = Path(__file__).resolve().parents[2]
        selection = self._full_selection(root)
        config = AppConfig(
            compute_device="cuda",
            asr_precision="auto",
            asr_use_half=True,
            enable_vad=True,
            enable_lid=True,
            enable_punc=True,
            vad_use_gpu=True,
            lid_use_gpu=True,
            punc_use_gpu=True,
            return_timestamp=True,
        )
        backend = ProcessFireRedBackend()
        try:
            backend.load_pipeline(selection, config, lambda *_: None, Event())
            self.assertEqual(
                backend.runtime_info["devices"],
                {"ASR": "GPU", "VAD": "GPU", "LID": "GPU", "Punc": "GPU"},
            )
            result = backend.transcribe(
                TaskRecord(str(root / "assets" / "hello_zh.wav")),
                config,
                lambda *_: None,
                Event(),
            )
        finally:
            backend.shutdown()

        self.assertIn("你好", result.text)
        self.assertEqual(result.language, "zh mandarin")
        self.assertTrue(result.words)


if __name__ == "__main__":
    unittest.main()
