import unittest
from threading import Event

from fireredasr_gui.domain.config import AppConfig
from fireredasr_gui.domain.models import ModelRecord, ModelType
from fireredasr_gui.domain.tasks import TaskRecord
from fireredasr_gui.services.backend import BackendError, PipelineSelection
from fireredasr_gui.services.mock_backend import MockBackend


class MockBackendTests(unittest.TestCase):
    def test_loaded_pipeline_is_reused_for_multiple_tasks(self):
        backend = MockBackend(delay=0)
        model = ModelRecord("Demo AED", ModelType.AED, "C:/models/aed")
        selection = PipelineSelection(model)
        progress_values = []
        backend.load_pipeline(selection, AppConfig(), lambda value, _: progress_values.append(value), Event())
        first = backend.transcribe(TaskRecord("first.wav"), AppConfig(enable_vad=False), lambda *_: None, Event())
        second = backend.transcribe(TaskRecord("second.wav"), AppConfig(), lambda *_: None, Event())
        self.assertIs(backend.loaded_pipeline, selection)
        self.assertIn("first", first.text)
        self.assertIn("second", second.text)
        self.assertEqual(progress_values[-1], 100)

    def test_transcribe_requires_loaded_pipeline(self):
        backend = MockBackend(delay=0)
        with self.assertRaises(BackendError):
            backend.transcribe(TaskRecord("first.wav"), AppConfig(), lambda *_: None, Event())

    def test_load_can_be_canceled(self):
        backend = MockBackend(delay=0)
        canceled = Event()
        canceled.set()
        with self.assertRaises(BackendError):
            backend.load_pipeline(
                PipelineSelection(ModelRecord("Demo", ModelType.AED, "C:/models/aed")),
                AppConfig(), lambda *_: None, canceled,
            )


if __name__ == "__main__":
    unittest.main()
