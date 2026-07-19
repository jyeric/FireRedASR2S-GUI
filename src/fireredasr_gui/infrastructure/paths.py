from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class AppPaths:
    data_dir: Path
    database_path: Path
    settings_path: Path
    log_dir: Path
    export_dir: Path

    @classmethod
    def discover(cls) -> "AppPaths":
        override = os.environ.get("FIREREDASR_GUI_DATA_DIR")
        if override:
            root = Path(override)
        elif os.name == "nt" and os.environ.get("LOCALAPPDATA"):
            root = Path(os.environ["LOCALAPPDATA"]) / "FireRedASR2S-GUI"
        else:
            root = Path.home() / ".local" / "share" / "fireredasr2s-gui"
        return cls(
            data_dir=root,
            database_path=root / "history.sqlite3",
            settings_path=root / "settings.json",
            log_dir=root / "logs",
            export_dir=root / "output",
        )

    def ensure(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.log_dir.mkdir(parents=True, exist_ok=True)
        self.export_dir.mkdir(parents=True, exist_ok=True)
