import os
import tempfile
import threading
import time
import unittest
from pathlib import Path
from threading import Event

from fireredasr_gui.domain.config import AppConfig
from fireredasr_gui.domain.models import ModelRecord, ModelType
from fireredasr_gui.domain.tasks import TaskRecord
from fireredasr_gui.services.backend import BackendError, PipelineSelection
from fireredasr_gui.services.process_backend import ProcessFireRedBackend


class ProcessBackendTests(unittest.TestCase):
    def setUp(self):
        self.backend = ProcessFireRedBackend(engine_kind="test")
        self.config = AppConfig(enable_vad=False, enable_lid=False, enable_punc=False)
        self.selection = PipelineSelection(ModelRecord("Process AED", ModelType.AED, "C:/model/aed"))

    def tearDown(self):
        self.backend.shutdown()

    def test_load_transcribe_and_unload_ends_worker(self):
        progress = []
        self.backend.load_pipeline(
            self.selection, self.config,
            lambda value, _: progress.append(value), Event(),
        )
        pid = self.backend.worker_pid
        self.assertIsNotNone(pid)
        self.assertNotEqual(pid, os.getpid())
        self.assertTrue(self.backend.is_worker_alive)
        self.assertEqual(self.backend.runtime_info["pid"], pid)

        with tempfile.TemporaryDirectory() as temporary:
            source = Path(temporary) / "process.wav"
            source.touch()
            partials = []
            result = self.backend.transcribe(
                TaskRecord(str(source)), self.config, lambda *_: None, Event(), partials.append
            )
        self.assertIn("process", result.text)
        self.assertTrue(partials)
        self.assertIn("部分测试结果", partials[0].text)
        self.assertIn(100, progress)

        self.backend.unload_pipeline()
        self.assertFalse(self.backend.is_worker_alive)
        self.assertIsNone(self.backend.worker_pid)
        self.assertIsNone(self.backend.loaded_pipeline)

    def test_cancel_terminates_worker(self):
        canceled = Event()
        canceled.set()
        with self.assertRaises(BackendError):
            self.backend.load_pipeline(self.selection, self.config, lambda *_: None, canceled)
        self.assertFalse(self.backend.is_worker_alive)

    def test_cancel_transcription_keeps_loaded_model_worker(self):
        self.backend.load_pipeline(
            self.selection, self.config, lambda *_: None, Event()
        )
        original_pid = self.backend.worker_pid
        canceled = Event()
        errors = []

        with tempfile.TemporaryDirectory() as temporary:
            source = Path(temporary) / "cancel.wav"
            source.touch()

            def transcribe():
                try:
                    self.backend.transcribe(
                        TaskRecord(str(source)), self.config,
                        lambda *_: None, canceled,
                    )
                except BackendError as exc:
                    errors.append(str(exc))

            thread = threading.Thread(target=transcribe)
            thread.start()
            time.sleep(0.04)
            canceled.set()
            thread.join(timeout=5)

        self.assertFalse(thread.is_alive())
        self.assertTrue(errors)
        self.assertTrue(self.backend.is_worker_alive)
        self.assertEqual(self.backend.worker_pid, original_pid)
        self.assertEqual(self.backend.loaded_pipeline, self.selection)
        with tempfile.TemporaryDirectory() as temporary:
            source = Path(temporary) / "retry.wav"
            source.touch()
            result = self.backend.transcribe(
                TaskRecord(str(source)), self.config,
                lambda *_: None, Event(),
            )
        self.assertIn("retry", result.text)


if __name__ == "__main__":
    unittest.main()
