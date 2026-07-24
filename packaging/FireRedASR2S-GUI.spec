from __future__ import annotations

import os
import shutil
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_submodules


SPEC_DIR = Path(SPECPATH).resolve()
if SPEC_DIR.is_file():
    SPEC_DIR = SPEC_DIR.parent
GUI_ROOT = SPEC_DIR.parent
REPO_ROOT = GUI_ROOT.parent
SRC_ROOT = GUI_ROOT / "src"


def firered_module(name: str) -> bool:
    excluded_parts = (".bin.", ".speech2text", ".speech2lang", ".add_punc", ".fireredasr2s_cli")
    return not any(part in name for part in excluded_parts)


ffmpeg_value = os.environ.get("FIREREDASR_GUI_FFMPEG") or shutil.which("ffmpeg")
if not ffmpeg_value:
    raise SystemExit("未找到 ffmpeg；请设置 FIREREDASR_GUI_FFMPEG 后重新打包。")
ffmpeg_path = Path(ffmpeg_value).resolve()
if not ffmpeg_path.is_file():
    raise SystemExit(f"ffmpeg 不存在：{ffmpeg_path}")

ffmpeg_binaries = [(str(ffmpeg_path), ".")]
for pattern in ("avcodec-*.dll", "avdevice-*.dll", "avfilter-*.dll", "avformat-*.dll", "avutil-*.dll", "swresample-*.dll", "swscale-*.dll"):
    ffmpeg_binaries.extend((str(path), ".") for path in ffmpeg_path.parent.glob(pattern))

datas = collect_data_files("fireredasr_gui")
gui_license = GUI_ROOT / "LICENSE"
fireredasr_license = REPO_ROOT / "LICENSE"
third_party_notices = GUI_ROOT / "THIRD_PARTY_NOTICES.md"
for required_license in (gui_license, fireredasr_license, third_party_notices):
    if not required_license.is_file():
        raise SystemExit(f"Required license file is missing: {required_license}")
datas.extend([
    (str(gui_license), "licenses/FireRedASR2S-GUI"),
    (str(fireredasr_license), "licenses/FireRedASR2S"),
    (str(third_party_notices), "licenses"),
])
ffmpeg_license = ffmpeg_path.parent.parent / "LICENSE.txt"
if ffmpeg_license.is_file():
    datas.append((str(ffmpeg_license), "licenses"))

hiddenimports = [
    "fireredasr2s",
    "huggingface_hub",
    "modelscope.hub.snapshot_download",
    "peft",
    "sentencepiece",
    "soundfile",
    "textgrid",
    "torchaudio",
]
hiddenimports += collect_submodules("fireredasr2s", filter=firered_module)
hiddenimports += collect_submodules("transformers.models.bert")
hiddenimports += collect_submodules("transformers.models.qwen2")
hiddenimports += collect_submodules("peft")

a = Analysis(
    [str(SRC_ROOT / "fireredasr_gui" / "__main__.py")],
    pathex=[str(SRC_ROOT), str(REPO_ROOT)],
    binaries=ffmpeg_binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[str(GUI_ROOT / "packaging" / "runtime_hook.py")],
    excludes=[
        "IPython",
        "PySide6.QtQml",
        "PySide6.QtQuick",
        "cv2",
        "flax",
        "jax",
        "keras",
        "matplotlib",
        "notebook",
        "onnx",
        "pandas",
        "pytest",
        "scipy",
        "sklearn",
        "tensorflow",
        "tkinter",
        "torchvision",
        "fireredasr_gui.services.mock_backend",
    ],
    noarchive=False,
    # kaldiio 2.18.0 consumes parts of the binary matrix header inside
    # assert expressions. Python optimization removes those reads and makes
    # valid cmvn.ark files fail with "Unexpected format: \0BDM".
    optimize=0,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="FireRedASR2S-GUI",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    version=str(GUI_ROOT / "packaging" / "version_info.txt"),
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="FireRedASR2S-GUI",
)
