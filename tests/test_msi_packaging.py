from __future__ import annotations

import importlib.util
import tempfile
import unittest
from pathlib import Path

import msilib


MODULE_PATH = Path(__file__).parents[1] / "packaging" / "build_msi.py"
SPEC = importlib.util.spec_from_file_location("fireredasr_gui_build_msi", MODULE_PATH)
assert SPEC and SPEC.loader
build_msi = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(build_msi)


def _column(database, table: str, column: str) -> list[str]:
    view = database.OpenView(f"SELECT `{column}` FROM `{table}`")
    view.Execute(None)
    values: list[str] = []
    while True:
        record = view.Fetch()
        if record is None:
            break
        values.append(record.GetString(1))
    view.Close()
    return values


class MsiPackagingTests(unittest.TestCase):
    def test_ids_are_stable_unique_and_fit_the_msi_schema(self):
        first = build_msi._msi_id("DIR_" + "long_segment_" * 10)
        second = build_msi._msi_id("DIR_" + "long_segment_" * 9 + "other")

        self.assertEqual(first, build_msi._msi_id("DIR_" + "long_segment_" * 10))
        self.assertNotEqual(first, second)
        self.assertLessEqual(len(first), build_msi.MSI_IDENTIFIER_LIMIT)
        self.assertLessEqual(len(second), build_msi.MSI_IDENTIFIER_LIMIT)

        cab = build_msi.SplitCab(Path.cwd())
        duplicate_a = cab.gen_id("x" * 90 + ".dll")
        duplicate_b = cab.gen_id("x" * 90 + ".dll")
        self.assertNotEqual(duplicate_a, duplicate_b)
        self.assertLessEqual(len(duplicate_b), build_msi.MSI_IDENTIFIER_LIMIT)

    def test_builds_external_cab_wizard_and_excludes_release_archives(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "release"
            output = root / "installer"
            nested = source / ("segment_" * 5) / ("nested_" * 5)
            nested.mkdir(parents=True)
            (source / "FireRedASR2S-GUI.exe").write_bytes(b"exe")
            (source / "README.md").write_text("readme", encoding="utf-8")
            (nested / ("long_library_name_" * 5 + ".dll")).write_bytes(b"dll")
            (nested / "base_library.zip").write_bytes(b"stdlib")
            (source / "FireRedASR2S-GUI.tar").write_bytes(b"archive")
            (source / "FireRedASR2S-GUI.tar.gz.001").write_bytes(b"archive")
            (source / "data99.cab").write_bytes(b"archive")

            msi_path = build_msi.build(source, output)

            self.assertTrue(msi_path.is_file())
            self.assertTrue((output / "data01.cab").is_file())
            database = msilib.OpenDatabase(str(msi_path), msilib.MSIDBOPEN_READONLY)
            try:
                file_names = _column(database, "File", "FileName")
                self.assertTrue(any("FireRedASR2S-GUI.exe" in name for name in file_names))
                self.assertTrue(any("base_library.zip" in name for name in file_names))
                self.assertFalse(any(".tar" in name.casefold() for name in file_names))
                self.assertFalse(any("data99.cab" in name.casefold() for name in file_names))
                self.assertEqual(_column(database, "Media", "Cabinet"), ["data01.cab"])

                dialogs = set(_column(database, "Dialog", "Dialog"))
                self.assertIn("WelcomeDlg", dialogs)
                self.assertIn("InstallDirDlg", dialogs)
                self.assertIn("ProgressDlg", dialogs)
                self.assertEqual(len(_column(database, "Shortcut", "Shortcut")), 2)

                for table, column in (
                    ("Directory", "Directory"),
                    ("Component", "Component"),
                    ("File", "File"),
                ):
                    self.assertTrue(
                        all(
                            len(value) <= build_msi.MSI_IDENTIFIER_LIMIT
                            for value in _column(database, table, column)
                        )
                    )
            finally:
                database.Close()

    def test_rejects_model_weights(self):
        for weight_name in ("model.pth.tar", "model.safetensors"):
            with self.subTest(weight_name=weight_name), tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                source = root / "release"
                source.mkdir()
                (source / "FireRedASR2S-GUI.exe").write_bytes(b"exe")
                (source / weight_name).write_bytes(b"weight")

                with self.assertRaises(RuntimeError):
                    build_msi.build(source, root / "installer")

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "release"
            (source / "pretrained_models").mkdir(parents=True)
            (source / "FireRedASR2S-GUI.exe").write_bytes(b"exe")
            with self.assertRaises(RuntimeError):
                build_msi.build(source, root / "installer")

    def test_rejects_output_inside_release_tree(self):
        with tempfile.TemporaryDirectory() as temporary:
            source = Path(temporary) / "release"
            source.mkdir()
            (source / "FireRedASR2S-GUI.exe").write_bytes(b"exe")

            with self.assertRaises(ValueError):
                build_msi.build(source, source / "installer")


if __name__ == "__main__":
    unittest.main()
