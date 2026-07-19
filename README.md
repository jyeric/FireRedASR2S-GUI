# FireRedASR2S GUI

FireRedASR2S GUI 是位于上游仓库内部、但采用独立 Git 历史管理的 Windows 桌面子项目。当前版本专注图形界面、配置、模型目录管理、任务队列、历史记录和导出流程，不读取或下载模型权重。

## 当前状态

- GUI 框架：PySide6 / Qt Widgets。
- 当前后端：明确标记的演示后端，不导入 Torch 或 FireRedASR2S。
- 模型来源：可以登记和校验本地 AED、LLM、VAD、LID、Punc 目录；下载入口仅展示官方目录，按钮保持禁用。
- 任务能力：拖拽或批量添加常见音视频、顺序队列、进度、取消、结果编辑、历史与导出。
- 参数能力：覆盖官方 `fireredasr2s_cli.py` 的系统参数，并补充 `speech2text.py` 的 LLM 参数。
- 数据位置：默认使用 `%LOCALAPPDATA%\FireRedASR2S-GUI`，可通过 `FIREREDASR_GUI_DATA_DIR` 覆盖。

演示后端会输出占位文本，不能用来评价识别效果。没有任何权重时，可以在模型页点击“启动无权重演示”体验完整队列。真实 FireRedASR 后端将在共享环境和模型准备完成后，通过 `InferenceBackend` 协议接入。

## 目录结构

```text
GUI/
├─ src/fireredasr_gui/
│  ├─ domain/          # 配置、模型和任务数据结构
│  ├─ infrastructure/  # SQLite、设置及用户数据路径
│  ├─ services/        # 后端协议、演示后端、校验与导出
│  └─ ui/              # PySide6 主窗口和四个页面
├─ tests/              # 不依赖 PySide6/Torch 的标准库测试
├─ run_gui.ps1
└─ run_tests.ps1
```

## 共享环境

项目固定复用父目录的 `.venv`：

```powershell
F:\project\fireredasr\.venv\Scripts\python.exe
```

本项目的启动脚本不会运行 pip，也不会修改 FireRedASR2S 的依赖。环境准备进程安装 PySide6 后，从 `GUI` 目录启动：

```powershell
.\run_gui.ps1
```

如果 PySide6 尚未安装，脚本只给出错误并退出。当前共享环境为 Python 3.10，GUI 的最低版本也设为 Python 3.10。

## 页面说明

### 模型

软件启动后默认显示模型页。本地模型记录保存在 GUI 的 SQLite 中。添加模型时仅检查官方加载代码所需的文件和目录，不调用 `torch.load`。

- AED：`cmvn.ark`、`model.pth.tar`、`dict.txt`、`train_bpe1000.model`
- LLM：AED 公共文件之外，检查 `asr_encoder.pth.tar` 和 `Qwen2-7B-Instruct` 的配置、分词器、权重
- VAD/LID/Punc：按各自官方加载入口检查必要文件

设置中启用 VAD、LID 或 Punc 后，加载流水线时必须选择对应模型。演示加载完成后，所选流水线会驻留在后端对象中，后续任务持续复用，直到手动卸载、切换或退出。

### 转写任务

支持文件对话框、文件夹递归扫描和拖拽。受支持的界面扩展名包括 WAV、MP3、FLAC、M4A、AAC、OGG、WMA、MP4、MKV、MOV、AVI 和 WebM。真实后端接入前不会进行 ffmpeg 转码。

任务按表格顺序串行执行，避免未来多个模型任务同时争用显存。结果可以编辑并导出 TXT、SRT、JSON、JSONL 和 TextGrid；实际启用格式由设置页决定。

### 任务历史

任务创建后立即进入 SQLite。程序启动时，数据库中遗留的 `running` 任务会变为 `interrupted`。历史页可以搜索、按状态过滤、查看、删除，或将源文件重新加入当前队列。

### 设置

基础区直接显示设备、模型类型和 ASR 目录。高级区折叠包含全部参数，并按照 ASR 通用、AED、外部 LM、LLM、模块开关、VAD、LID、Punc 和输入输出分组。AED/LLM 专属字段会随模型类型启用或禁用。

## 测试

领域和服务测试只使用 Python 标准库，因此在 PySide6 和 Torch 尚未准备好时也能运行：

```powershell
.\run_tests.ps1
```

测试覆盖参数默认值与范围、任务状态机、模型目录校验、SQLite 中断恢复、设置持久化，以及五种结果导出格式。Qt 界面冒烟测试需要先由共享环境安装 PySide6。

## 真实后端接入约定

真实实现应新增 `InferenceBackend` 实现，保持以下行为：

1. `load_pipeline` 在后台线程中延迟导入 FireRedASR2S，并让模型常驻内存。
2. `transcribe` 将 `AppConfig` 映射为官方各 Config，统一 AED/LLM 的可空时间戳和置信度。
3. 通过回调报告进度，通过 `Event` 协作取消，不能从工作线程操作 Qt 控件。
4. 不改变现有页面、数据库和任务结果契约。
