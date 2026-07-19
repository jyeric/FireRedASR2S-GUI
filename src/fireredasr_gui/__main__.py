from __future__ import annotations


def main() -> int:
    import multiprocessing

    multiprocessing.freeze_support()
    try:
        from fireredasr_gui.app import run
    except ModuleNotFoundError as exc:
        if exc.name == "PySide6" or (exc.name and exc.name.startswith("PySide6.")):
            raise SystemExit(
                "未找到 PySide6。请等待共享 .venv 环境准备完成，"
                "再按 GUI/README.md 安装 GUI 依赖。"
            ) from exc
        raise
    return run()


if __name__ == "__main__":
    raise SystemExit(main())
