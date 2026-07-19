from __future__ import annotations

import json
import re
from pathlib import Path

from fireredasr_gui.domain.tasks import TaskRecord


class ResultExporter:
    @staticmethod
    def _safe_stem(task: TaskRecord) -> str:
        stem = Path(task.source_path).stem or task.id
        return re.sub(r'[<>:"/\\|?*]+', "_", stem)

    @staticmethod
    def _time_srt(milliseconds: int) -> str:
        hours, remainder = divmod(milliseconds, 3_600_000)
        minutes, remainder = divmod(remainder, 60_000)
        seconds, millis = divmod(remainder, 1000)
        return f"{hours:02d}:{minutes:02d}:{seconds:02d},{millis:03d}"

    def export(self, task: TaskRecord, output_dir: str | Path, formats: set[str]) -> list[Path]:
        if task.result is None:
            raise ValueError("task has no result")
        destination = Path(output_dir)
        destination.mkdir(parents=True, exist_ok=True)
        stem = self._safe_stem(task)
        written: list[Path] = []
        for fmt in sorted(formats):
            method = getattr(self, f"_write_{fmt.lower()}", None)
            if method is None:
                raise ValueError(f"unsupported export format: {fmt}")
            path = method(task, destination, stem)
            written.append(path)
        return written

    def _write_txt(self, task: TaskRecord, directory: Path, stem: str) -> Path:
        path = directory / f"{stem}.txt"
        path.write_text(task.result.text, encoding="utf-8-sig")
        return path

    def _write_json(self, task: TaskRecord, directory: Path, stem: str) -> Path:
        path = directory / f"{stem}.json"
        path.write_text(json.dumps(task.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
        return path

    def _write_jsonl(self, task: TaskRecord, directory: Path, stem: str) -> Path:
        path = directory / "result.jsonl"
        with path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(task.to_dict(), ensure_ascii=False) + "\n")
        return path

    def _write_srt(self, task: TaskRecord, directory: Path, stem: str) -> Path:
        path = directory / f"{stem}.srt"
        blocks: list[str] = []
        for index, sentence in enumerate(task.result.sentences, 1):
            start = self._time_srt(int(sentence.get("start_ms", 0)))
            end = self._time_srt(int(sentence.get("end_ms", 0)))
            blocks.append(f"{index}\n{start} --> {end}\n{sentence.get('text', '')}")
        path.write_text("\n\n".join(blocks) + ("\n" if blocks else ""), encoding="utf-8-sig")
        return path

    def _write_textgrid(self, task: TaskRecord, directory: Path, stem: str) -> Path:
        path = directory / f"{stem}.TextGrid"
        xmax = max(task.result.duration_s, 0.001)
        sentences = task.result.sentences
        lines = [
            'File type = "ooTextFile"',
            'Object class = "TextGrid"',
            "",
            "xmin = 0",
            f"xmax = {xmax:.3f}",
            "tiers? <exists>",
            "size = 1",
            "item []:",
            "    item [1]:",
            '        class = "IntervalTier"',
            '        name = "sentence"',
            "        xmin = 0",
            f"        xmax = {xmax:.3f}",
            f"        intervals: size = {len(sentences)}",
        ]
        for index, sentence in enumerate(sentences, 1):
            text = str(sentence.get("text", "")).replace('"', '""')
            lines.extend([
                f"        intervals [{index}]:",
                f"            xmin = {int(sentence.get('start_ms', 0)) / 1000:.3f}",
                f"            xmax = {int(sentence.get('end_ms', 0)) / 1000:.3f}",
                f'            text = "{text}"',
            ])
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return path
