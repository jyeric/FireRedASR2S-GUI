# FireRedASR2S GUI Windows 二进制版

运行 `FireRedASR2S-GUI.exe` 即可启动。请保留 EXE 与 `_internal` 目录的相对位置，不要只复制 EXE。

发布包包含 GUI、FireRedASR2S 推理代码、CUDA 版 PyTorch、PySide6、官方下载组件和 FFmpeg 运行库，不会修改系统 Python，也不依赖源码仓库。模型权重不包含在发布包中；请在模型页登记本地模型，或使用官方下载功能获取模型。

用户设置、任务历史、日志和默认输出位于：

```text
%LOCALAPPDATA%\FireRedASR2S-GUI
```

使用 CUDA 推理仍需要兼容当前 PyTorch CUDA 版本的 NVIDIA 驱动。首次加载大型模型可能需要较长时间和较高内存峰值。

GUI 自身使用 The Unlicense；修改版 FireRedASR2S 继续使用 Apache License 2.0。
GUI 许可证位于发布目录的 `LICENSE`，第三方声明位于
`THIRD_PARTY_NOTICES.md`，FireRedASR2S 的完整许可证位于
`licenses\FireRedASR2S-Apache-2.0.txt`。FFmpeg 等组件的许可文本位于
`_internal\licenses`。
