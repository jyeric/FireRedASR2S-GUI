import tempfile
import unittest
from pathlib import Path

from fireredasr_gui.domain.models import ModelType
from fireredasr_gui.services.model_service import ModelValidator


class ModelValidatorTests(unittest.TestCase):
    def _touch_all(self, root: Path, relatives: tuple[str, ...]) -> None:
        for relative in relatives:
            path = root / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.touch()

    def test_missing_directory_is_invalid(self):
        result = ModelValidator.validate(ModelType.AED, "path-that-does-not-exist")
        self.assertFalse(result.valid)

    def test_valid_aed_structure(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            self._touch_all(root, ModelValidator.REQUIRED_FILES[ModelType.AED])
            result = ModelValidator.validate(ModelType.AED, root)
            self.assertTrue(result.valid, result.message)

    def test_llm_requires_nested_weight(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            self._touch_all(root, ModelValidator.REQUIRED_FILES[ModelType.LLM])
            result = ModelValidator.validate(ModelType.LLM, root)
            self.assertFalse(result.valid)
            (root / "Qwen2-7B-Instruct" / "model-00001-of-00001.safetensors").touch()
            result = ModelValidator.validate(ModelType.LLM, root)
            self.assertTrue(result.valid, result.message)


if __name__ == "__main__":
    unittest.main()
