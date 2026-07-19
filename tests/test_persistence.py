import json
import tempfile
import unittest
from pathlib import Path

from fireredasr_gui.domain.config import AppConfig
from fireredasr_gui.domain.models import ModelRecord, ModelType
from fireredasr_gui.domain.tasks import TaskRecord, TaskResult, TaskStatus
from fireredasr_gui.infrastructure.database import AppDatabase
from fireredasr_gui.infrastructure.settings_store import SettingsStore


class PersistenceTests(unittest.TestCase):
    def test_settings_round_trip_and_corrupt_fallback(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "settings.json"
            store = SettingsStore(path)
            store.save(AppConfig(beam_size=9, asr_type="llm"))
            loaded = store.load()
            self.assertEqual(loaded.beam_size, 9)
            self.assertEqual(loaded.asr_type, "llm")
            path.write_text("not-json", encoding="utf-8")
            self.assertEqual(store.load(), AppConfig())

    def test_database_models_tasks_and_interrupted_recovery(self):
        with tempfile.TemporaryDirectory() as temp:
            database = AppDatabase(Path(temp) / "test.sqlite3")
            model = ModelRecord("AED test", ModelType.AED, "C:/models/aed")
            database.save_model(model)
            self.assertEqual(database.list_models()[0].id, model.id)

            task = TaskRecord("C:/audio.wav")
            task.transition(TaskStatus.RUNNING)
            database.save_task(task)
            self.assertEqual(database.mark_running_interrupted(), 1)
            restored = database.get_task(task.id)
            self.assertEqual(restored.status, TaskStatus.INTERRUPTED)

            restored.transition(TaskStatus.QUEUED)
            restored.transition(TaskStatus.RUNNING)
            restored.result = TaskResult(text="测试", duration_s=1.0)
            restored.transition(TaskStatus.COMPLETED)
            database.save_task(restored)
            completed = database.get_task(task.id)
            self.assertEqual(completed.result.text, "测试")
            database.close()


if __name__ == "__main__":
    unittest.main()
