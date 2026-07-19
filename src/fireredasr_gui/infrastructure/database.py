from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from fireredasr_gui.domain.models import ModelRecord, ModelSource, ModelType
from fireredasr_gui.domain.tasks import TaskRecord, TaskResult, TaskStatus


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class AppDatabase:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._connection = sqlite3.connect(self.path)
        self._connection.row_factory = sqlite3.Row
        self._migrate()

    def _migrate(self) -> None:
        self._connection.executescript(
            """
            PRAGMA journal_mode=WAL;
            CREATE TABLE IF NOT EXISTS models (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                model_type TEXT NOT NULL,
                path TEXT NOT NULL,
                source TEXT NOT NULL,
                validation_state TEXT NOT NULL,
                validation_message TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS tasks (
                id TEXT PRIMARY KEY,
                source_path TEXT NOT NULL,
                status TEXT NOT NULL,
                progress INTEGER NOT NULL,
                error TEXT NOT NULL,
                result_json TEXT,
                model_snapshot TEXT NOT NULL,
                config_json TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            """
        )
        self._connection.commit()

    def close(self) -> None:
        self._connection.close()

    def save_model(self, model: ModelRecord) -> None:
        model.created_at = model.created_at or _now()
        self._connection.execute(
            """INSERT INTO models
               (id,name,model_type,path,source,validation_state,validation_message,created_at)
               VALUES (?,?,?,?,?,?,?,?)
               ON CONFLICT(id) DO UPDATE SET
               name=excluded.name, model_type=excluded.model_type,
               path=excluded.path, source=excluded.source,
               validation_state=excluded.validation_state,
               validation_message=excluded.validation_message""",
            (
                model.id, model.name, model.model_type.value, model.path,
                model.source.value, model.validation_state,
                model.validation_message, model.created_at,
            ),
        )
        self._connection.commit()

    def list_models(self) -> list[ModelRecord]:
        rows = self._connection.execute("SELECT * FROM models ORDER BY created_at, name").fetchall()
        return [
            ModelRecord(
                id=row["id"], name=row["name"], model_type=ModelType(row["model_type"]),
                path=row["path"], source=ModelSource(row["source"]),
                validation_state=row["validation_state"],
                validation_message=row["validation_message"], created_at=row["created_at"],
            )
            for row in rows
        ]

    def delete_model(self, model_id: str) -> None:
        self._connection.execute("DELETE FROM models WHERE id=?", (model_id,))
        self._connection.commit()

    def save_task(self, task: TaskRecord) -> None:
        now = _now()
        task.created_at = task.created_at or now
        task.updated_at = now
        result_json = json.dumps(task.result.to_dict(), ensure_ascii=False) if task.result else None
        self._connection.execute(
            """INSERT INTO tasks
               (id,source_path,status,progress,error,result_json,model_snapshot,config_json,created_at,updated_at)
               VALUES (?,?,?,?,?,?,?,?,?,?)
               ON CONFLICT(id) DO UPDATE SET
               status=excluded.status, progress=excluded.progress, error=excluded.error,
               result_json=excluded.result_json, model_snapshot=excluded.model_snapshot,
               config_json=excluded.config_json, updated_at=excluded.updated_at""",
            (
                task.id, task.source_path, task.status.value, task.progress, task.error,
                result_json, task.model_snapshot,
                json.dumps(task.config_snapshot, ensure_ascii=False),
                task.created_at, task.updated_at,
            ),
        )
        self._connection.commit()

    def list_tasks(self, limit: int = 1000) -> list[TaskRecord]:
        rows = self._connection.execute(
            "SELECT * FROM tasks ORDER BY updated_at DESC LIMIT ?", (limit,)
        ).fetchall()
        tasks: list[TaskRecord] = []
        for row in rows:
            result_value = json.loads(row["result_json"]) if row["result_json"] else None
            tasks.append(TaskRecord(
                id=row["id"], source_path=row["source_path"],
                status=TaskStatus(row["status"]), progress=row["progress"],
                error=row["error"], result=TaskResult.from_dict(result_value),
                model_snapshot=row["model_snapshot"],
                config_snapshot=json.loads(row["config_json"] or "{}"),
                created_at=row["created_at"], updated_at=row["updated_at"],
            ))
        return tasks

    def get_task(self, task_id: str) -> TaskRecord | None:
        return next((task for task in self.list_tasks() if task.id == task_id), None)

    def mark_running_interrupted(self) -> int:
        cursor = self._connection.execute(
            "UPDATE tasks SET status=?, updated_at=? WHERE status=?",
            (TaskStatus.INTERRUPTED.value, _now(), TaskStatus.RUNNING.value),
        )
        self._connection.commit()
        return cursor.rowcount

    def delete_task(self, task_id: str) -> None:
        self._connection.execute("DELETE FROM tasks WHERE id=?", (task_id,))
        self._connection.commit()
