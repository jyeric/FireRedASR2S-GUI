# FireRedASR2S GUI

FireRedASR2S GUI 是位于上游仓库内部、但采用独立 Git 历史管理的 Windows 桌面子项目。当前版本通过独立推理进程连接本地 FireRedASR2S Python API。

## 当前状态

- GUI 框架：PySide6 / Qt Widgets。
- 当前后端：FireRedASR2S 独立推理进程；直到点击加载时才导入 Torch 并读取模型。
- 模型来源：可以登记和校验本地 AED、LLM、VAD、LID、Punc 目录，也可从 ModelScope 或 Hugging Face 下载官方模型。
- 任务能力：拖拽或批量添加常见音视频、顺序队列、进度、取消、结果编辑、历史与导出。
- 参数能力：覆盖官方 `fireredasr2s_cli.py` 的系统参数，并补充 `speech2text.py` 的 LLM 参数。
- 数据位置：默认使用 `%LOCALAPPDATA%\FireRedASR2S-GUI`，可通过 `FIREREDASR_GUI_DATA_DIR` 覆盖。

没有模型权重时仍可启动 GUI、登记模型、查看历史和配置官方下载；执行转写前必须加载有效的 FireRedASR2S 模型流水线。

## 目录结构

```text
GUI/
├─ src/fireredasr_gui/
│  ├─ domain/          # 配置、模型和任务数据结构
│  ├─ infrastructure/  # SQLite、设置及用户数据路径
│  ├─ services/        # 推理进程、模型下载、校验与导出
│  └─ ui/              # PySide6 主窗口和四个页面
├─ tests/              # 不依赖 PySide6/Torch 的标准库测试
├─ packaging/          # PyInstaller 运行时钩子、版本信息和 spec
├─ build_binary.ps1    # Windows onedir 发布包构建脚本
├─ run_gui.ps1
└─ run_tests.ps1
```

## 共享环境

项目固定复用父目录的 `.venv`：

```powershell
F:\project\fireredasr\.venv\Scripts\python.exe
```

本项目的启动脚本不会运行 pip。PySide6 Essentials 与 Torch、FireRedASR2S 共用父目录 `.venv`；启动脚本会将父仓库与 GUI 源码加入模块路径：

```powershell
.\run_gui.ps1
```

如果 PySide6 尚未安装，脚本只给出错误并退出。当前验证环境为 Python 3.10、PyTorch 2.1.0+cu118、CUDA 可用、PySide6/Qt 6.11.1。

### Windows 二进制发布

正式发布版只保留 FireRedASR2S 本地推理主题，不包含测试后端或模型权重。构建前需要在共享 `.venv` 中准备 PyInstaller，并确保 `ffmpeg` 在 PATH 中：

```powershell
F:\project\fireredasr\.venv\Scripts\python.exe -m pip install "pyinstaller>=6,<7"
.\build_binary.ps1 -DistRoot D:\FireRedASR2S-GUI-Release -WorkRoot D:\FireRedASR2S-GUI-build
```

脚本生成 PyInstaller `onedir` 目录，保留 `FireRedASR2S-GUI.exe` 与 `_internal`；不会把 `pretrained_models`、`.pth.tar` 或 `.safetensors` 打进包。构建末尾会运行 `--runtime-check`，验证 Torch、FireRedASR2S、Qwen2/BERT、ModelScope、Hugging Face 和内置 FFmpeg 均可导入。

如果需要安装向导，可在 onedir 发布目录生成 MSI：

```powershell
.\build_installer.ps1 -ReleaseRoot D:\FireRedASR2S-GUI-Release\FireRedASR2S-GUI -OutputRoot D:\FireRedASR2S-GUI-Installer
```

MSI 与同目录的 `data*.cab` 组成完整安装包；安装程序提供安装目录选择、开始菜单/桌面快捷方式和卸载入口。所有分卷必须保持同目录，`INSTALLER-SHA256.txt` 可用于校验完整性。

## 页面说明

### 模型

软件启动后默认显示模型页。本地模型记录保存在 GUI 的 SQLite 中。添加模型时仅检查官方加载代码所需的文件和目录，不调用 `torch.load`。

官方模型区可选择 ModelScope（中国大陆推荐）或 Hugging Face，并可自定义保存目录。下载在后台进程中进行，界面会持续显示已接收文件数和容量；点击“取消下载”会结束下载进程并清理临时目录。只有目录结构校验通过后，临时目录才会原子改名并自动登记到模型列表，因此中断或损坏的下载不会被识别为可加载模型。该功能复用共享环境中的 `modelscope` / `huggingface_hub` Python API；所选来源缺少对应包时会显示明确提示，不会自动执行 pip。

- AED：`cmvn.ark`、`model.pth.tar`、`dict.txt`、`train_bpe1000.model`
- LLM：AED 公共文件之外，检查 `asr_encoder.pth.tar` 和 `Qwen2-7B-Instruct` 的配置、分词器、权重
- VAD/LID/Punc：按各自官方加载入口检查必要文件

设置中启用 VAD、LID 或 Punc 后，加载流水线时必须选择对应模型。加载完成后，所选流水线会驻留在独立推理进程中，后续任务持续复用。手动卸载、切换或退出时会结束该进程，由操作系统完整回收 Torch 的 RAM、CUDA 上下文和分配器缓存。

当前仓库已具备完整真实测试组合：

- ASR：`pretrained_models/FireRedASR2-AED`
- VAD：`pretrained_models/FireRedVAD/VAD`
- LID：`pretrained_models/FireRedLID`
- Punc：`pretrained_models/FireRedPunc`

在 8 GB 显存设备上，建议 AED 使用半精度并让 LID/Punc 使用 CPU，避免辅助模型与 AED 同时占满显存。

“自动”设备模式在显存低于 12 GB 时会自动把 LID/Punc 放到 CPU，只让 ASR/VAD 使用 GPU；选择明确的 CUDA 模式才会按高级设置尝试把所有已勾选模块放入 GPU。

模型页会突出显示 ASR 精度，可明确选择 FP32、FP16、BF16，或选择“自动半精度”。自动模式与官方实现一致：GPU 支持 BF16 时优先 BF16，否则使用 FP16；CPU 模式会回退到 FP32。精度只改变 ASR 模型的 CUDA 表示，VAD/LID/Punc 和模型加载阶段的 CPU 内存不随之减半。模型页使用响应式纵向滚动布局，在非最大化或最小支持窗口尺寸下会滚动内容，不会再压扁精度说明、模型表格或下载区域。

### 转写任务

支持文件对话框、文件夹递归扫描和拖拽。受支持的扩展名包括 WAV、MP3、FLAC、M4A、AAC、OGG、WMA、MP4、MKV、MOV、AVI 和 WebM。真实后端调用系统 ffmpeg，将输入转换到临时的 16kHz、16-bit、单声道 PCM WAV；临时文件在单项任务结束后清理。

任务按表格顺序串行执行，避免多个模型任务同时争用显存。每当后端完成一个 ASR 句段批次，独立进程会立即通过 IPC 推送部分文本、句段和实际音频位置进度，前端实时刷新；LID、标点和最终格式会在任务完成时替换为完整结果。顶部工具栏提供醒目的“导出选中结果…”按钮，可以把结果导出为 TXT、SRT、ASS、JSON、JSONL 和 TextGrid；实际启用格式由设置页决定，目录选择器默认从设置的输出目录打开。

### 任务历史

任务创建后立即进入 SQLite。程序启动时，数据库中遗留的 `running` 任务会变为 `interrupted`。历史页可以搜索、按状态过滤、查看、删除，或将源文件重新加入当前队列。选中含结果的历史记录后，可查看文本摘要和句段时间轴，也可直接使用 SQLite 中保存的结果再次导出，无需重新转写或依赖源文件仍然存在。

### 设置

基础区直接显示设备、模型类型和 ASR 目录。高级区折叠包含全部参数，并按照 ASR 通用、AED、外部 LM、LLM、模块开关、VAD、LID、Punc 和输入输出分组。AED/LLM 专属字段会随模型类型启用或禁用。设置滚动区与主页面统一使用浅色背景；布尔参数使用带边框、蓝色选中态和白色勾号的高对比度复选框。

## 测试

默认测试包含领域、持久化、真实后端参数映射和离屏 Qt 主窗口/队列测试：

```powershell
.\run_tests.ps1
```

测试覆盖参数默认值与范围、任务状态机、模型目录校验、SQLite 中断恢复、设置持久化、六种导出格式、后端路由和 Qt 界面。实际加载 4.7 GB AED 权重的集成测试默认跳过，需要显式执行：

```powershell
$env:FIREREDASR_RUN_INTEGRATION = "1"
.\run_tests.ps1
```

## 真实后端接入约定

真实实现位于 `FireRedBackend`，遵守以下行为：

1. `load_pipeline` 在后台线程中延迟导入 FireRedASR2S，并让模型常驻内存。
2. `transcribe` 将 `AppConfig` 映射为官方各 Config，统一 AED/LLM 的可空时间戳和置信度。
3. 通过回调报告进度，通过 `Event` 协作取消，不能从工作线程操作 Qt 控件。
4. 不改变现有页面、数据库和任务结果契约。
