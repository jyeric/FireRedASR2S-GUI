from __future__ import annotations

import os
import sys
from pathlib import Path


os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")
os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")

if getattr(sys, "frozen", False):
    bundle_root = Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    os.environ["PATH"] = str(bundle_root) + os.pathsep + os.environ.get("PATH", "")
    if hasattr(os, "add_dll_directory"):
        for directory in (bundle_root, bundle_root / "torch" / "lib", bundle_root / "PySide6"):
            if directory.is_dir():
                try:
                    os.add_dll_directory(str(directory))
                except OSError:
                    pass
