import tempfile
import unittest
from pathlib import Path
from threading import Event
from unittest.mock import patch

from fireredasr_gui.domain.models import ModelSource, ModelType
from fireredasr_gui.services.model_download import (
    ModelDownloadCancelled,
    ModelDownloadError,
    OfficialModelDownloadService,
    SnapshotApiDownloader,
)
from fireredasr_gui.services.model_service import OFFICIAL_MODEL_CATALOG, ModelValidator, OfficialModel


def _official(model_type: ModelType) -> OfficialModel:
    return next(item for item in OFFICIAL_MODEL_CATALOG if item.model_type == model_type)


def _write_valid_model(root: Path, model: OfficialModel) -> None:
    inference_root = root / model.inference_subdir if model.inference_subdir else root
    for relative in ModelValidator.REQUIRED_FILES[model.model_type]:
        path = inference_root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()
    if model.model_type == ModelType.LLM:
        (inference_root / "Qwen2-7B-Instruct" / "model-00001-of-00001.safetensors").touch()
    elif model.model_type == ModelType.PUNC:
        (inference_root / "chinese-lert-base" / "model.safetensors").touch()


class FakeDownloader:
    source = ModelSource.MODELSCOPE

    def __init__(self, model: OfficialModel, *, fail: bool = False, cancel: bool = False):
        self.model = model
        self.fail = fail
        self.cancel = cancel
        self.calls: list[tuple[str, Path]] = []

    def download(self, repository_id, destination, progress, cancel_event):
        self.calls.append((repository_id, destination))
        self.assert_temporary_destination(destination)
        progress(-1, "fake download")
        if self.fail:
            (destination / "partial.bin").touch()
            raise RuntimeError("fake provider failure")
        _write_valid_model(destination, self.model)
        if self.cancel:
            cancel_event.set()

    @staticmethod
    def assert_temporary_destination(destination: Path) -> None:
        if not destination.name.startswith(".") or ".download-" not in destination.name:
            raise AssertionError(f"not a temporary download directory: {destination}")


class OfficialModelDownloadTests(unittest.TestCase):
    def test_success_uses_temporary_directory_then_atomically_installs(self):
        model = _official(ModelType.AED)
        fake = FakeDownloader(model)
        service = OfficialModelDownloadService({ModelSource.MODELSCOPE: fake})
        progress = []

        with tempfile.TemporaryDirectory() as temp:
            result = service.download(model, ModelSource.MODELSCOPE, temp, lambda *args: progress.append(args), Event())
            final_root = Path(temp) / model.display_name
            self.assertEqual(Path(result.record.path), final_root)
            self.assertTrue(final_root.is_dir())
            self.assertTrue(ModelValidator.validate(model.model_type, result.record.path).valid)
            self.assertEqual(result.record.source, ModelSource.MODELSCOPE)
            self.assertFalse(result.reused_existing)
            self.assertFalse(any(path.name.startswith(".") and ".download-" in path.name for path in Path(temp).iterdir()))

        self.assertEqual(fake.calls[0][0], model.modelscope_id)
        self.assertEqual(progress[-1][0], 100)

    def test_vad_download_registers_the_inference_subdirectory(self):
        model = _official(ModelType.VAD)
        fake = FakeDownloader(model)
        service = OfficialModelDownloadService({ModelSource.MODELSCOPE: fake})

        with tempfile.TemporaryDirectory() as temp:
            result = service.download(model, ModelSource.MODELSCOPE, temp, lambda *_: None, Event())
            expected = Path(temp) / model.display_name / "VAD"
            self.assertEqual(Path(result.record.path), expected)
            self.assertTrue(ModelValidator.validate(ModelType.VAD, expected).valid)

    def test_provider_failure_removes_partial_download(self):
        model = _official(ModelType.AED)
        service = OfficialModelDownloadService({ModelSource.MODELSCOPE: FakeDownloader(model, fail=True)})

        with tempfile.TemporaryDirectory() as temp:
            with self.assertRaisesRegex(ModelDownloadError, "fake provider failure"):
                service.download(model, ModelSource.MODELSCOPE, temp, lambda *_: None, Event())
            self.assertEqual(list(Path(temp).iterdir()), [])

    def test_cancellation_removes_complete_but_uninstalled_temporary_data(self):
        model = _official(ModelType.AED)
        service = OfficialModelDownloadService({ModelSource.MODELSCOPE: FakeDownloader(model, cancel=True)})

        with tempfile.TemporaryDirectory() as temp:
            with self.assertRaises(ModelDownloadCancelled):
                service.download(model, ModelSource.MODELSCOPE, temp, lambda *_: None, Event())
            self.assertEqual(list(Path(temp).iterdir()), [])

    def test_existing_valid_model_is_reused_without_network_call(self):
        model = _official(ModelType.AED)
        fake = FakeDownloader(model)
        service = OfficialModelDownloadService({ModelSource.MODELSCOPE: fake})

        with tempfile.TemporaryDirectory() as temp:
            final_root = Path(temp) / model.display_name
            _write_valid_model(final_root, model)
            result = service.download(model, ModelSource.MODELSCOPE, temp, lambda *_: None, Event())
            self.assertTrue(result.reused_existing)
            self.assertEqual(fake.calls, [])

    def test_existing_invalid_model_is_never_overwritten(self):
        model = _official(ModelType.AED)
        fake = FakeDownloader(model)
        service = OfficialModelDownloadService({ModelSource.MODELSCOPE: fake})

        with tempfile.TemporaryDirectory() as temp:
            final_root = Path(temp) / model.display_name
            final_root.mkdir()
            marker = final_root / "user-file.txt"
            marker.write_text("keep", encoding="utf-8")
            with self.assertRaisesRegex(ModelDownloadError, "已存在且校验未通过"):
                service.download(model, ModelSource.MODELSCOPE, temp, lambda *_: None, Event())
            self.assertEqual(marker.read_text(encoding="utf-8"), "keep")
            self.assertEqual(fake.calls, [])

    def test_missing_provider_dependency_has_an_actionable_error(self):
        downloader = SnapshotApiDownloader(ModelSource.HUGGINGFACE)
        with patch("fireredasr_gui.services.model_download.importlib.util.find_spec", return_value=None):
            with self.assertRaisesRegex(ModelDownloadError, "未安装 huggingface_hub"):
                downloader.download("owner/repo", Path("unused"), lambda *_: None, Event())


if __name__ == "__main__":
    unittest.main()
