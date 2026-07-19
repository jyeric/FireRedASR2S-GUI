from __future__ import annotations

import json
import re
from pathlib import Path

from fireredasr_gui.domain.config import AppConfig
from fireredasr_gui.domain.tasks import TaskRecord


class ResultExporter:
    @staticmethod
    def enabled_formats(config: AppConfig) -> set[str]:
        return {
            name
            for name, enabled in (
                ("txt", config.write_txt),
                ("srt", config.write_srt),
                ("ass", config.write_ass),
                ("json", config.write_json),
                ("jsonl", config.write_jsonl),
                ("textgrid", config.write_textgrid),
            )
            if enabled
        }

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

    @staticmethod
    def _time_ass(milliseconds: int) -> str:
        hours, remainder = divmod(milliseconds, 3_600_000)
        minutes, remainder = divmod(remainder, 60_000)
        seconds, millis = divmod(remainder, 1000)
        centiseconds = millis // 10
        return f"{hours}:{minutes:02d}:{seconds:02d}.{centiseconds:02d}"

    @staticmethod
    def _escape_ass_text(value: object) -> str:
        text = str(value)
        text = text.replace("\\", r"\\")
        text = text.replace("{", r"\{").replace("}", r"\}")
        return text.replace("\r\n", r"\N").replace("\r", r"\N").replace("\n", r"\N")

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

    def _write_ass(self, task: TaskRecord, directory: Path, stem: str) -> Path:
        path = directory / f"{stem}.ass"
        lines = [
            "[Script Info]",
            f"Title: {stem}",
            "ScriptType: v4.00+",
            "WrapStyle: 0",
            "ScaledBorderAndShadow: yes",
            "PlayResX: 1920",
            "PlayResY: 1080",
            "",
            "[V4+ Styles]",
            "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
            "Style: Default,Microsoft YaHei UI,52,&H00FFFFFF,&H000000FF,&H00000000,&H64000000,0,0,0,0,100,100,0,0,1,2,1,2,60,60,40,1",
            "",
            "[Events]",
            "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
        ]
        for sentence in task.result.sentences:
            start = self._time_ass(int(sentence.get("start_ms", 0)))
            end = self._time_ass(int(sentence.get("end_ms", 0)))
            text = self._escape_ass_text(sentence.get("text", ""))
            lines.append(f"Dialogue: 0,{start},{end},Default,,0,0,0,,{text}")
        path.write_text("\n".join(lines) + "\n", encoding="utf-8-sig")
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
