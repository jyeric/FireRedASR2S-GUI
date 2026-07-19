import tempfile
import unittest
from pathlib import Path
from threading import Event
from types import SimpleNamespace
from unittest.mock import patch

import torch

from fireredasr_gui.domain.config import AppConfig
from fireredasr_gui.domain.models import ModelRecord, ModelType
from fireredasr_gui.domain.tasks import TaskRecord
from fireredasr_gui.services.backend import PipelineSelection
from fireredasr_gui.services.backend_router import BackendRouter
from fireredasr_gui.services.audio_preprocessor import PassthroughAudioPreprocessor
from fireredasr_gui.services.firered_backend import FireRedBackend
from fireredasr_gui.services.mock_backend import MockBackend


class FakeSystem:
    def __init__(self, config):
        self.config = config
        self.calls = 0

    def process(self, source_path, utterance_id):
        self.calls += 1
        return {
            "uttid": utterance_id,
            "text": "真实后端适配结果",
            "sentences": [{
                "start_ms": 100,
                "end_ms": 900,
                "text": "真实后端适配结果",
                "asr_confidence": 0.9,
                "lang": "zh mandarin",
            }],
            "words": [{"start_ms": 100, "end_ms": 300, "text": "真实"}],
            "vad_segments_ms": [(100, 900)],
            "dur_s": 1.0,
            "wav_path": source_path,
        }


class FakeLlmAsr:
    def transcribe(self, *args, **kwargs):
        return [{"uttid": "llm", "text": "hello"}]


class FakeLlmSystem:
    def __init__(self):
        self.asr = FakeLlmAsr()


class FakePrecisionSystem:
    def __init__(self):
        self.asr = SimpleNamespace(
            config=SimpleNamespace(use_gpu=True, use_half=True),
            model=torch.nn.Linear(2, 2),
            elm=None,
            feat_extractor=lambda *_args, **_kwargs: (
                torch.ones(1, 2), torch.ones(1, dtype=torch.long), [], [], []
            ),
        )


class FireRedBackendTests(unittest.TestCase):
    def _selection(self):
        return PipelineSelection(ModelRecord("Test AED", ModelType.AED, "C:/model/aed"))

    def test_official_config_mapping_and_normalization(self):
        systems = []

        def factory(config):
            system = FakeSystem(config)
            systems.append(system)
            return system

        backend = FireRedBackend(system_factory=factory, audio_preprocessor=PassthroughAudioPreprocessor())
        config = AppConfig(
            compute_device="cpu",
            asr_use_gpu=True,
            asr_use_half=True,
            enable_vad=False,
            enable_lid=False,
            enable_punc=False,
            beam_size=7,
            repetition_penalty=2.5,
        )
        progress = []
        backend.load_pipeline(
            self._selection(), config,
            lambda value, message: progress.append((value, message)), Event(),
        )
        mapped = systems[0].config
        self.assertEqual(mapped.asr_type, "aed")
        self.assertEqual(mapped.asr_config.beam_size, 7)
        self.assertEqual(mapped.asr_config.repetition_penalty, 2.5)
        self.assertFalse(mapped.asr_config.use_gpu)
        self.assertFalse(mapped.asr_config.use_half)
        self.assertFalse(mapped.enable_vad)
        self.assertEqual(progress[-1][0], 100)

        with tempfile.TemporaryDirectory() as temp:
            audio = Path(temp) / "input.wav"
            audio.touch()
            task = TaskRecord(str(audio))
            result = backend.transcribe(task, config, lambda *_: None, Event())
        self.assertEqual(result.text, "真实后端适配结果")
        self.assertEqual(result.confidence, 0.9)
        self.assertEqual(result.language, "zh mandarin")
        self.assertEqual(result.vad_segments_ms, [[100, 900]])
        self.assertEqual(systems[0].calls, 1)
        backend.unload_pipeline()
        self.assertIsNone(backend.loaded_pipeline)

    def test_router_keeps_demo_and_real_backends_separate(self):
        real = FireRedBackend(system_factory=FakeSystem, audio_preprocessor=PassthroughAudioPreprocessor())
        demo = MockBackend(delay=0)
        router = BackendRouter(real, demo)
        config = AppConfig(enable_vad=False, enable_lid=False, enable_punc=False)
        demo_selection = PipelineSelection(ModelRecord("Demo", ModelType.AED, "<demo>"))
        router.load_pipeline(demo_selection, config, lambda *_: None, Event())
        self.assertEqual(router.backend_name, "演示后端")
        self.assertIs(router.loaded_pipeline, demo_selection)

        real_selection = self._selection()
        router.load_pipeline(real_selection, config, lambda *_: None, Event())
        self.assertEqual(router.backend_name, "FireRedASR2S")
        self.assertIs(router.loaded_pipeline, real_selection)
        self.assertIsNone(demo.loaded_pipeline)
        router.shutdown()

    def test_llm_mapping_disables_timestamp_and_adds_nullable_confidence(self):
        selection = PipelineSelection(ModelRecord("Test LLM", ModelType.LLM, "C:/model/llm"))
        config = AppConfig(
            compute_device="cpu",
            asr_type="llm",
            return_timestamp=True,
            enable_vad=False,
            enable_lid=False,
            enable_punc=False,
        )
        mapped = FireRedBackend.build_system_config(selection, config)
        self.assertFalse(mapped.asr_config.return_timestamp)
        system = FakeLlmSystem()
        FireRedBackend._apply_system_compatibility(system, selection)
        result = system.asr.transcribe([], [])
        self.assertIn("confidence", result[0])
        self.assertIsNone(result[0]["confidence"])

    def test_exact_precision_casts_model_and_features(self):
        for precision, expected_dtype in (("fp16", torch.float16), ("bf16", torch.bfloat16)):
            with self.subTest(precision=precision):
                system = FakePrecisionSystem()
                config = AppConfig(asr_precision=precision, asr_use_half=True)
                FireRedBackend._apply_requested_precision(system, config)
                self.assertEqual(system.asr.model.weight.dtype, expected_dtype)
                self.assertFalse(system.asr.config.use_half)
                features = system.asr.feat_extractor([], [])[0]
                self.assertEqual(features.dtype, expected_dtype)
                self.assertEqual(system.asr.gui_precision, precision)

    def test_auto_device_keeps_large_aux_models_off_8gb_gpu(self):
        selection = self._selection()
        config = AppConfig(compute_device="auto", lid_use_gpu=True, punc_use_gpu=True)
        properties = SimpleNamespace(total_memory=8 * 1024**3)
        with patch("torch.cuda.is_available", return_value=True), patch(
            "torch.cuda.get_device_properties", return_value=properties
        ):
            mapped = FireRedBackend.build_system_config(selection, config)
        self.assertTrue(mapped.asr_config.use_gpu)
        self.assertTrue(mapped.vad_config.use_gpu)
        self.assertFalse(mapped.lid_config.use_gpu)
        self.assertFalse(mapped.punc_config.use_gpu)

    def test_partial_result_accumulates_asr_segments(self):
        results = [
            {"uttid": "file_s100_e500", "text": "你好", "confidence": 0.8, "timestamp": [["你", 0.0, 0.2]]},
            {"uttid": "file_s700_e1200", "text": "世界", "confidence": 1.0},
        ]
        partial = FireRedBackend._partial_from_asr_results(results, 2.0)
        self.assertEqual(partial.text, "你好世界")
        self.assertEqual(len(partial.sentences), 2)
        self.assertEqual(partial.vad_segments_ms, [[100, 500], [700, 1200]])
        self.assertEqual(partial.words[0]["start_ms"], 100)
        self.assertAlmostEqual(partial.confidence, 0.9)


if __name__ == "__main__":
    unittest.main()
