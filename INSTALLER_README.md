# FireRedASR2S GUI Windows 安装包

双击 `FireRedASR2S-GUI-0.6.0.msi`，按向导选择安装目录并确认管理员权限。安装程序会创建开始菜单和桌面快捷方式；可以从 Windows“已安装的应用”中卸载。

安装包由 MSI 与同目录的 `data*.cab` 分卷共同组成。安装前必须完整解压，并保持这些文件在同一目录。`INSTALLER-SHA256.txt` 包含每个安装文件的 SHA256 校验值。

安装包包含 GUI、FireRedASR2S 推理代码、CUDA 版 PyTorch、PySide6、官方下载组件和 FFmpeg，但不包含模型权重。安装完成后，请在模型页登记本地模型或下载官方模型。

用户设置、任务历史、日志和默认输出位于 `%LOCALAPPDATA%\FireRedASR2S-GUI`。卸载程序不会删除这些用户数据。

GUI 自身使用 The Unlicense；安装包内的修改版 FireRedASR2S 继续使用
Apache License 2.0。安装后的 `LICENSE`、`THIRD_PARTY_NOTICES.md` 和
`licenses` 目录包含相应许可与归属信息。
