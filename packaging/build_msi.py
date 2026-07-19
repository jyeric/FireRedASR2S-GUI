from __future__ import annotations

import argparse
import hashlib
import uuid
from pathlib import Path

import msilib
import msilib.schema
from msilib import Feature, add_data, init_database
from msilib import sequence, text


PRODUCT_CODE = "{B3B9DA31-4B1D-4EF0-8A52-5F9C0A6B7D20}"
PRODUCT_VERSION = "0.6.0"
PRODUCT_NAME = "FireRedASR2S GUI"
MANUFACTURER = "FireRedASR2S"
CAB_LIMIT = 1_500_000_000
MSI_IDENTIFIER_LIMIT = 72
COMPONENT_NAMESPACE = uuid.UUID("C4755EA2-49A2-48D6-843D-C53DE4FD07AE")

# ``build_binary.ps1`` creates an onedir tree, but release archives are often
# kept next to that tree for distribution.  They are not application files and
# must not be recursively embedded in the MSI (some are several gigabytes).
_DISTRIBUTION_SUFFIXES = (".tar", ".tar.gz", ".zip", ".7z", ".rar", ".msi")


def _is_packaging_artifact(path: Path) -> bool:
    """Return whether *path* is a distribution archive/sidecar.

    Model files are deliberately handled by the explicit weight checks in
    :func:`build`; silently skipping a model would make a misleading installer.
    This filter only removes archives that can be safely regenerated from the
    onedir tree.
    """

    name = path.name.casefold()
    if name.startswith("fireredasr2s-gui."):
        return name.endswith(_DISTRIBUTION_SUFFIXES) or ".tar.gz." in name
    if name.startswith("data") and name.endswith(".cab"):
        return name[4:-4].isdigit()
    return name in {"installer-sha256.txt", "installer-info.txt"}


def _msi_id(value: str) -> str:
    """Create a stable MSI identifier without exceeding the 72-char limit."""

    logical = msilib.make_id(value)
    if len(logical) <= MSI_IDENTIFIER_LIMIT:
        return logical
    digest = hashlib.sha1(value.encode("utf-8")).hexdigest()[:12]
    head = logical[: MSI_IDENTIFIER_LIMIT - len(digest) - 1]
    return f"{head}.{digest}"


def _component_guid(relative: Path) -> str:
    value = relative.as_posix() if relative.as_posix() != "." else "root"
    return "{" + str(uuid.uuid5(COMPONENT_NAMESPACE, value)).upper() + "}"


class SplitCab:
    """Create external cabinets with contiguous MSI file sequences."""

    def __init__(self, output: Path, limit: int = CAB_LIMIT):
        self.output = output
        self.limit = limit
        self.parts: list[dict] = []
        self.current: dict | None = None
        self.global_sequence = 0
        self.filenames: set[str] = set()

    def _new_part(self) -> dict:
        part = {"files": [], "size": 0, "last_sequence": self.global_sequence}
        self.parts.append(part)
        self.current = part
        return part

    def gen_id(self, file: str) -> str:
        base = _msi_id(file)
        logical = base
        suffix = 1
        while logical in self.filenames:
            marker = f".{suffix}"
            logical = f"{base[: MSI_IDENTIFIER_LIMIT - len(marker)]}{marker}"
            suffix += 1
        self.filenames.add(logical)
        return logical

    def append(self, full: str, file: str, logical: str | None):
        source = Path(full)
        if source.is_dir():
            return None
        size = source.stat().st_size
        if self.current is None or (
            self.current["files"] and self.current["size"] + size > self.limit
        ):
            self._new_part()
        if not logical:
            logical = self.gen_id(file)
        self.global_sequence += 1
        self.current["files"].append((str(source), logical))
        self.current["size"] += size
        self.current["last_sequence"] = self.global_sequence
        return self.global_sequence, logical

    def commit(self, database) -> None:
        for index, part in enumerate(self.parts, 1):
            cabinet_name = f"data{index:02d}.cab"
            cabinet_path = self.output / cabinet_name
            if cabinet_path.exists():
                cabinet_path.unlink()
            print(f"Creating {cabinet_name}: {len(part['files'])} files")
            msilib.FCICreate(str(cabinet_path), part["files"])
            add_data(
                database,
                "Media",
                [(index, part["last_sequence"], None, cabinet_name, None, None)],
            )
            database.Commit()


class _WizardDialog(msilib.Dialog):
    """Small, consistent wrapper for standard Windows Installer dialogs."""

    def __init__(self, *args):
        super().__init__(*args)
        self.line("BottomLine", 0, self.h - 36, self.w, 0)

    def heading(self, value: str) -> None:
        self.text(
            "Title",
            15,
            10,
            self.w - 30,
            40,
            0x30003,
            rf"{{\DlgFontBold10}}{value}",
        )

    def back(self, value: str, next_control: str | None, *, enabled: bool = True):
        return self.pushbutton(
            "Back",
            180,
            self.h - 27,
            56,
            17,
            3 if enabled else 1,
            value,
            next_control,
        )

    def next(self, value: str, next_control: str | None, *, enabled: bool = True):
        return self.pushbutton(
            "Next",
            236,
            self.h - 27,
            56,
            17,
            3 if enabled else 1,
            value,
            next_control,
        )

    def cancel(self, value: str, next_control: str | None, *, enabled: bool = True):
        return self.pushbutton(
            "Cancel",
            304,
            self.h - 27,
            56,
            17,
            3 if enabled else 1,
            value,
            next_control,
        )


def _add_installer_ui(database) -> None:
    """Add a compact install-directory/progress/uninstall wizard."""

    x = y = 50
    width, height = 370, 300
    modal, modeless = 3, 1
    title = "[ProductName] 安装程序"

    add_data(
        database,
        "Property",
        [
            ("DefaultUIFont", "DlgFont8"),
            ("ErrorDialog", "ErrorDlg"),
            ("Progress1", "正在安装"),
            ("Progress2", "安装"),
            ("MaintenanceForm_Action", "Repair"),
        ],
    )
    add_data(
        database,
        "TextStyle",
        [
            ("DlgFont8", "Tahoma", 9, None, 0),
            ("DlgFontBold8", "Tahoma", 8, None, 1),
            ("DlgFontBold10", "Tahoma", 10, None, 1),
        ],
    )
    add_data(database, "ActionText", text.ActionText)
    add_data(database, "UIText", text.UIText)
    add_data(
        database,
        "InstallUISequence",
        [
            ("WelcomeDlg", "NOT Installed", 1230),
            (
                "MaintenanceTypeDlg",
                "Installed AND NOT RESUME AND NOT Preselected",
                1250,
            ),
            ("ProgressDlg", None, 1280),
        ],
    )

    fatal = _WizardDialog(
        database,
        "FatalError",
        x,
        y,
        width,
        height,
        modal,
        title,
        "Finish",
        "Finish",
        "Finish",
    )
    fatal.heading("安装未完成")
    fatal.text(
        "Description",
        20,
        75,
        330,
        80,
        3,
        "安装程序遇到错误，系统未完成修改。请关闭占用文件的程序后重试。",
    )
    fatal.back("上一步", "Finish", enabled=False)
    fatal.cancel("取消", "Finish", enabled=False)
    fatal.next("完成", "Cancel").event("EndDialog", "Exit")

    user_exit = _WizardDialog(
        database,
        "UserExit",
        x,
        y,
        width,
        height,
        modal,
        title,
        "Finish",
        "Finish",
        "Finish",
    )
    user_exit.heading("安装已取消")
    user_exit.text(
        "Description",
        20,
        75,
        330,
        80,
        3,
        "FireRedASR2S GUI 未安装。稍后可以重新运行此安装程序。",
    )
    user_exit.back("上一步", "Finish", enabled=False)
    user_exit.cancel("取消", "Finish", enabled=False)
    user_exit.next("完成", "Cancel").event("EndDialog", "Exit")

    exit_dialog = _WizardDialog(
        database,
        "ExitDialog",
        x,
        y,
        width,
        height,
        modal,
        title,
        "Finish",
        "Finish",
        "Finish",
    )
    exit_dialog.heading("安装程序已完成")
    exit_dialog.text(
        "Description",
        20,
        75,
        330,
        80,
        3,
        "FireRedASR2S GUI 的安装操作已经完成。",
    )
    exit_dialog.back("上一步", "Finish", enabled=False)
    exit_dialog.cancel("取消", "Finish", enabled=False)
    exit_dialog.next("完成", "Cancel").event("EndDialog", "Return")

    error = msilib.Dialog(
        database,
        "ErrorDlg",
        50,
        10,
        330,
        101,
        65543,
        title,
        "ErrorText",
        None,
        None,
    )
    error.text("ErrorText", 50, 9, 270, 48, 3, "")
    error.pushbutton("N", 120, 72, 81, 21, 3, "否", None).event(
        "EndDialog", "ErrorNo"
    )
    error.pushbutton("Y", 240, 72, 81, 21, 3, "是", None).event(
        "EndDialog", "ErrorYes"
    )
    error.pushbutton("A", 0, 72, 81, 21, 3, "中止", None).event(
        "EndDialog", "ErrorAbort"
    )
    error.pushbutton("C", 42, 72, 81, 21, 3, "取消", None).event(
        "EndDialog", "ErrorCancel"
    )
    error.pushbutton("I", 81, 72, 81, 21, 3, "忽略", None).event(
        "EndDialog", "ErrorIgnore"
    )
    error.pushbutton("O", 159, 72, 81, 21, 3, "确定", None).event(
        "EndDialog", "ErrorOk"
    )
    error.pushbutton("R", 198, 72, 81, 21, 3, "重试", None).event(
        "EndDialog", "ErrorRetry"
    )

    cancel = msilib.Dialog(
        database,
        "CancelDlg",
        50,
        10,
        260,
        85,
        3,
        title,
        "No",
        "No",
        "No",
    )
    cancel.text("Text", 30, 15, 210, 30, 3, "确定要取消当前操作吗？")
    cancel.pushbutton("Yes", 72, 57, 56, 17, 3, "是", "No").event(
        "EndDialog", "Exit"
    )
    cancel.pushbutton("No", 132, 57, 56, 17, 3, "否", "Yes").event(
        "EndDialog", "Return"
    )

    costing = msilib.Dialog(
        database,
        "WaitForCostingDlg",
        50,
        10,
        260,
        85,
        modal,
        title,
        "Return",
        "Return",
        "Return",
    )
    costing.text("Text", 30, 15, 210, 30, 3, "正在计算所需磁盘空间，请稍候。")
    costing.pushbutton("Return", 102, 57, 56, 17, 3, "返回", None).event(
        "EndDialog", "Exit"
    )

    in_use = _WizardDialog(
        database,
        "FilesInUse",
        x,
        y,
        width,
        height,
        19,
        title,
        "Retry",
        "Retry",
        "Retry",
    )
    in_use.heading("文件正在使用")
    in_use.text(
        "Description",
        20,
        55,
        330,
        45,
        3,
        "请关闭下列程序，然后重试；也可以忽略并继续或退出安装。",
    )
    in_use.control(
        "List",
        "ListBox",
        20,
        105,
        330,
        115,
        7,
        "FileInUseProcess",
        None,
        None,
        None,
    )
    in_use.back("退出", "Ignore").event("EndDialog", "Exit")
    in_use.next("忽略", "Retry").event("EndDialog", "Ignore")
    in_use.cancel("重试", "Back").event("EndDialog", "Retry")

    welcome = _WizardDialog(
        database,
        "WelcomeDlg",
        x,
        y,
        width,
        height,
        modal,
        title,
        "Next",
        "Next",
        "Cancel",
    )
    welcome.heading("安装 [ProductName]")
    welcome.text(
        "Description",
        20,
        70,
        330,
        100,
        3,
        "安装内容包含图形界面、推理运行库和 FFmpeg，不包含模型权重。继续安装需要管理员权限。",
    )
    welcome.back("上一步", None, enabled=False)
    welcome.next("下一步", "Cancel").event("NewDialog", "InstallDirDlg")
    welcome.cancel("取消", "Back").event("SpawnDialog", "CancelDlg")

    install_dir = _WizardDialog(
        database,
        "InstallDirDlg",
        x,
        y,
        width,
        height,
        modal,
        title,
        "PathEdit",
        "Next",
        "Cancel",
    )
    install_dir.heading("选择安装目录")
    install_dir.text(
        "Description",
        20,
        65,
        330,
        35,
        3,
        "输入 FireRedASR2S GUI 的安装位置。完整安装约需 5 GB 空间。",
    )
    install_dir.control(
        "PathEdit",
        "PathEdit",
        20,
        110,
        330,
        18,
        3,
        "APPDIR",
        None,
        "Next",
        None,
    )
    install_dir.back("上一步", "Next").event("NewDialog", "WelcomeDlg")
    next_button = install_dir.next("安装", "Cancel")
    next_button.event("SetTargetPath", "APPDIR", ordering=1)
    next_button.event("SpawnWaitDialog", "WaitForCostingDlg", ordering=2)
    next_button.event("EndDialog", "Return", ordering=3)
    install_dir.cancel("取消", "PathEdit").event("SpawnDialog", "CancelDlg")

    progress = _WizardDialog(
        database,
        "ProgressDlg",
        x,
        y,
        width,
        height,
        modeless,
        title,
        "Cancel",
        "Cancel",
        "Cancel",
    )
    progress.heading("[Progress1] [ProductName]")
    progress.text(
        "Description",
        35,
        70,
        300,
        35,
        3,
        "正在[Progress2]程序文件，请稍候。",
    )
    action_text = progress.text("ActionText", 35, 115, 300, 20, 3, "准备中...")
    action_text.mapping("ActionText", "Text")
    progress_bar = progress.control(
        "ProgressBar",
        "ProgressBar",
        35,
        145,
        300,
        10,
        65537,
        None,
        "进度",
        None,
        None,
    )
    progress_bar.mapping("SetProgress", "Progress")
    progress.back("上一步", "Next", enabled=False)
    progress.next("下一步", "Cancel", enabled=False)
    progress.cancel("取消", "Back").event("SpawnDialog", "CancelDlg")

    maintenance = _WizardDialog(
        database,
        "MaintenanceTypeDlg",
        x,
        y,
        width,
        height,
        modal,
        title,
        "RepairRadioGroup",
        "Next",
        "Cancel",
    )
    maintenance.heading("维护 [ProductName]")
    maintenance.text(
        "Description", 20, 65, 330, 35, 3, "请选择修复现有安装或卸载程序。"
    )
    options = maintenance.radiogroup(
        "RepairRadioGroup",
        20,
        110,
        300,
        55,
        3,
        "MaintenanceForm_Action",
        "",
        "Next",
    )
    options.add("Repair", 0, 0, 200, 17, "修复", "Repair")
    options.add("Remove", 0, 25, 200, 17, "卸载", "Remove")
    maintenance.back("上一步", None, enabled=False)
    finish = maintenance.next("执行", "Cancel")
    finish.event("[REINSTALL]", "ALL", 'MaintenanceForm_Action="Repair"', 1)
    finish.event("[Progress1]", "正在修复", 'MaintenanceForm_Action="Repair"', 2)
    finish.event("[Progress2]", "修复", 'MaintenanceForm_Action="Repair"', 3)
    finish.event("Reinstall", "ALL", 'MaintenanceForm_Action="Repair"', 4)
    finish.event("[REMOVE]", "ALL", 'MaintenanceForm_Action="Remove"', 5)
    finish.event("[Progress1]", "正在卸载", 'MaintenanceForm_Action="Remove"', 6)
    finish.event("[Progress2]", "卸载", 'MaintenanceForm_Action="Remove"', 7)
    finish.event("Remove", "ALL", 'MaintenanceForm_Action="Remove"', 8)
    finish.event("EndDialog", "Return", ordering=9)
    maintenance.cancel("取消", "RepairRadioGroup").event(
        "SpawnDialog", "CancelDlg"
    )


def _directory_id(relative: Path) -> str:
    return _msi_id("DIR_" + relative.as_posix().replace("/", "_"))


def _add_tree(directory, source: Path, feature: Feature, relative: Path, exe_key: list[str]) -> None:
    directory.absolute = str(source)
    is_release_root = relative == Path()
    files = sorted(
        (
            path
            for path in source.iterdir()
            if path.is_file()
            and not (is_release_root and _is_packaging_artifact(path))
        ),
        key=lambda path: path.name.casefold(),
    )
    executable = source / "FireRedASR2S-GUI.exe"
    if executable in files:
        files.remove(executable)
        files.insert(0, executable)
    if files:
        relative_name = relative.as_posix() if relative.as_posix() != "." else "root"
        directory.start_component(
            _msi_id("CMP_" + relative_name.replace("/", "_")),
            feature,
            0,
            keyfile=files[0].name,
            uuid=_component_guid(relative),
        )
        for file in files:
            key = directory.add_file(file.name)
            if file.name == "FireRedASR2S-GUI.exe":
                exe_key.append(key)

    for child in sorted(
        (path for path in source.iterdir() if path.is_dir()),
        key=lambda path: path.name.casefold(),
    ):
        child_relative = relative / child.name
        child_dir = msilib.Directory(
            directory.db,
            directory.cab,
            directory,
            child.name,
            _directory_id(child_relative),
            child.name,
        )
        _add_tree(child_dir, child, feature, child_relative, exe_key)


def build(source: Path, output: Path) -> Path:
    source = source.resolve()
    output = output.resolve()
    if output == source or source in output.parents:
        raise ValueError("安装包输出目录不能位于发布目录内部")
    executable = source / "FireRedASR2S-GUI.exe"
    if not executable.is_file():
        raise FileNotFoundError(f"发布目录缺少 {executable}")
    if any(path.is_file() for path in source.rglob("*.pth.tar")):
        raise RuntimeError("拒绝打包包含 .pth.tar 权重的目录")
    if any(path.is_file() for path in source.rglob("*.safetensors")):
        raise RuntimeError("拒绝打包包含 .safetensors 权重的目录")
    if any(
        path.is_dir() and path.name.casefold() == "pretrained_models"
        for path in source.rglob("*")
    ):
        raise RuntimeError("拒绝打包包含 pretrained_models 权重目录的发布包")

    excluded = [
        path
        for path in source.iterdir()
        if path.is_file() and _is_packaging_artifact(path)
    ]
    if excluded:
        print(f"Ignoring {len(excluded)} distribution archive/sidecar files")

    output.mkdir(parents=True, exist_ok=True)
    msi_path = output / f"FireRedASR2S-GUI-{PRODUCT_VERSION}.msi"
    if msi_path.exists():
        msi_path.unlink()
    for cabinet in output.glob("data*.cab"):
        cabinet.unlink()

    msilib._directories.clear()
    database = init_database(
        str(msi_path),
        msilib.schema,
        PRODUCT_NAME,
        PRODUCT_CODE,
        PRODUCT_VERSION,
        MANUFACTURER,
    )
    msilib.add_tables(database, sequence)
    add_data(
        database,
        "Property",
        [
            ("ARPCONTACT", "FireRedASR2S"),
            ("ARPCOMMENTS", "FireRedASR2S 本地语音转写 GUI"),
            ("ARPNOMODIFY", "1"),
            ("ARPNOREPAIR", "1"),
            ("ALLUSERS", "1"),
            ("SecureCustomProperties", "APPDIR"),
            ("UpgradeCode", "{79E52738-54C6-4CB2-997D-817B10601A48}"),
        ],
    )
    add_data(
        database,
        "CustomAction",
        [("SetARPInstallLocation", 51, "ARPINSTALLLOCATION", "[APPDIR]")],
    )
    add_data(
        database,
        "InstallExecuteSequence",
        [("SetARPInstallLocation", "NOT Installed", 1101)],
    )
    _add_installer_ui(database)

    cab = SplitCab(output)
    root = msilib.Directory(database, cab, None, str(source), "TARGETDIR", "SourceDir")
    program_files = msilib.Directory(
        database, cab, root, ".", "ProgramFiles64Folder", "ProgramFiles64Folder"
    )
    app_dir = msilib.Directory(database, cab, program_files, ".", "APPDIR", "FireRedASR2S")
    feature = Feature(
        database,
        "MainFeature",
        PRODUCT_NAME,
        "FireRedASR2S GUI、推理运行库和 FFmpeg",
        1,
        1,
        directory="APPDIR",
    )
    feature.set_current()
    exe_key: list[str] = []
    _add_tree(app_dir, source, feature, Path(), exe_key)
    if not exe_key or not app_dir.component:
        raise RuntimeError("无法为安装包定位主程序组件")

    start_menu = msilib.Directory(database, cab, root, ".", "ProgramMenuFolder", "ProgramMenuFolder")
    start_menu_app = msilib.Directory(database, cab, start_menu, ".", "StartMenuApp", "FireRedASR2S GUI")
    desktop = msilib.Directory(database, cab, root, ".", "DesktopFolder", "DesktopFolder")
    desktop_app = msilib.Directory(database, cab, desktop, ".", "DesktopApp", "DesktopApp")
    del start_menu_app, desktop_app

    add_data(
        database,
        "Shortcut",
        [
            (
                "StartMenuShortcut",
                "StartMenuApp",
                "FireRedASR2S GUI",
                app_dir.component,
                f"[#${exe_key[0]}]".replace("$", ""),
                None,
                "启动 FireRedASR2S GUI",
                None,
                None,
                None,
                1,
                "APPDIR",
            ),
            (
                "DesktopShortcut",
                "DesktopFolder",
                "FireRedASR2S GUI",
                app_dir.component,
                f"[#${exe_key[0]}]".replace("$", ""),
                None,
                "启动 FireRedASR2S GUI",
                None,
                None,
                None,
                1,
                "APPDIR",
            ),
        ],
    )
    database.Commit()
    cab.commit(database)
    database.Commit()
    database.Close()
    return msi_path


def main() -> int:
    parser = argparse.ArgumentParser(description="Build FireRedASR2S GUI MSI installer")
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    build(args.source, args.output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
