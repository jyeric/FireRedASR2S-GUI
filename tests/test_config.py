import unittest
from dataclasses import fields

from fireredasr_gui.domain.config import AppConfig, PARAMETER_SPECS


class AppConfigTests(unittest.TestCase):
    def test_every_parameter_spec_maps_to_config_field(self):
        config_fields = {field.name for field in fields(AppConfig)}
        keys = [spec.key for spec in PARAMETER_SPECS]
        self.assertEqual(len(keys), len(set(keys)))
        self.assertTrue(set(keys).issubset(config_fields))

    def test_official_system_defaults(self):
        config = AppConfig()
        self.assertEqual(config.asr_type, "aed")
        self.assertEqual(config.beam_size, 3)
        self.assertEqual(config.softmax_smoothing, 1.25)
        self.assertEqual(config.aed_length_penalty, 0.6)
        self.assertEqual(config.speech_threshold, 0.2)
        self.assertEqual(config.merge_silence_frame, 50)
        self.assertTrue(config.write_srt)
        self.assertTrue(config.write_ass)
        self.assertTrue(config.write_textgrid)

    def test_unknown_settings_are_ignored(self):
        config = AppConfig.from_dict({"beam_size": 7, "future_option": True})
        self.assertEqual(config.beam_size, 7)
        self.assertFalse(hasattr(config, "future_option"))

    def test_legacy_half_setting_migrates_to_auto_precision(self):
        config = AppConfig.from_dict({"asr_use_half": True})
        self.assertEqual(config.asr_precision, "auto")

    def test_cpu_sync_disables_gpu_and_half(self):
        config = AppConfig(compute_device="cpu", asr_use_half=True)
        config.sync_device_flags()
        self.assertFalse(config.asr_use_gpu)
        self.assertFalse(config.vad_use_gpu)
        self.assertFalse(config.lid_use_gpu)
        self.assertFalse(config.punc_use_gpu)
        self.assertFalse(config.asr_use_half)

    def test_validation_rejects_invalid_values(self):
        config = AppConfig(speech_threshold=2.0, asr_batch_size=0)
        errors = config.validate()
        self.assertTrue(any("speech_threshold" in error for error in errors))
        self.assertTrue(any("asr_batch_size" in error for error in errors))
        self.assertTrue(AppConfig(asr_precision="invalid").validate())


if __name__ == "__main__":
    unittest.main()
