import json
import tempfile
import unittest
from pathlib import Path

from fireredasr_gui.domain.config import AppConfig
from fireredasr_gui.domain.tasks import TaskRecord, TaskResult, TaskStatus
from fireredasr_gui.services.exporter import ResultExporter


class ExporterTests(unittest.TestCase):
    def _task(self) -> TaskRecord:
        task = TaskRecord("hello:world.wav")
        task.transition(TaskStatus.RUNNING)
        task.result = TaskResult(
            text="你好，世界。",
            duration_s=2.0,
            sentences=[{"start_ms": 100, "end_ms": 1800, "text": "你好，世界。"}],
        )
        task.transition(TaskStatus.COMPLETED)
        return task

    def test_all_supported_formats(self):
        with tempfile.TemporaryDirectory() as temp:
            paths = ResultExporter().export(
                self._task(), temp, {"txt", "srt", "ass", "json", "jsonl", "textgrid"}
            )
            self.assertEqual(len(paths), 6)
            self.assertTrue(all(path.exists() for path in paths))
            srt = next(path for path in paths if path.suffix == ".srt").read_text(encoding="utf-8-sig")
            self.assertIn("00:00:00,100 --> 00:00:01,800", srt)
            ass = next(path for path in paths if path.suffix == ".ass").read_text(encoding="utf-8-sig")
            self.assertIn("[V4+ Styles]", ass)
            self.assertIn("Dialogue: 0,0:00:00.10,0:00:01.80", ass)
            self.assertIn("你好，世界。", ass)
            payload = json.loads(next(path for path in paths if path.suffix == ".json").read_text(encoding="utf-8"))
            self.assertEqual(payload["result"]["text"], "你好，世界。")

    def test_export_requires_result(self):
        with tempfile.TemporaryDirectory() as temp:
            with self.assertRaises(ValueError):
                ResultExporter().export(TaskRecord("missing.wav"), temp, {"txt"})

    def test_enabled_formats_follow_config(self):
        config = AppConfig(
            write_txt=False,
            write_srt=False,
            write_ass=True,
            write_json=True,
            write_jsonl=False,
            write_textgrid=False,
        )
        self.assertEqual(ResultExporter.enabled_formats(config), {"ass", "json"})


if __name__ == "__main__":
    unittest.main()
