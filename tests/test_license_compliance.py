import unittest
from pathlib import Path


class LicenseComplianceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.gui_root = Path(__file__).resolve().parents[1]
        cls.repo_root = cls.gui_root.parent

    def test_gui_and_fireredasr_keep_separate_licenses(self):
        gui_license = (self.gui_root / "LICENSE").read_text(encoding="utf-8")
        fireredasr_license = (self.repo_root / "LICENSE").read_text(
            encoding="utf-8"
        )
        notices = (self.gui_root / "THIRD_PARTY_NOTICES.md").read_text(
            encoding="utf-8"
        )

        self.assertIn("released into the public domain", gui_license)
        self.assertIn("Apache License", fireredasr_license)
        self.assertIn("Modified source: https://github.com/jyeric/FireRedASR2S", notices)
        self.assertIn("License: Apache License 2.0", notices)

    def test_binary_build_copies_required_license_files(self):
        build_script = (self.gui_root / "build_binary.ps1").read_text(
            encoding="utf-8"
        )
        spec = (
            self.gui_root / "packaging" / "FireRedASR2S-GUI.spec"
        ).read_text(encoding="utf-8")

        self.assertIn('"FireRedASR2S-Apache-2.0.txt"', build_script)
        self.assertIn('"THIRD_PARTY_NOTICES.md"', build_script)
        self.assertIn("required_license", spec)
        self.assertIn('"licenses/FireRedASR2S"', spec)

    def test_modified_apache_sources_have_change_notices(self):
        modified_sources = [
            "fireredasr2s/fireredasr2/data/asr_feat.py",
            "fireredasr2s/fireredasr2/models/fireredasr_aed.py",
            "fireredasr2s/fireredasr2/models/module/transformer_decoder.py",
            "fireredasr2s/fireredasr2system.py",
            "fireredasr2s/fireredlid/data/feat.py",
            "fireredasr2s/fireredlid/lid.py",
            "fireredasr2s/fireredlid/models/module/transformer_decoder.py",
            "fireredasr2s/fireredpunc/punc.py",
            "fireredasr2s/fireredvad/core/audio_feat.py",
        ]
        for relative_path in modified_sources:
            with self.subTest(path=relative_path):
                header = (
                    self.repo_root / relative_path
                ).read_text(encoding="utf-8").splitlines()[:5]
                self.assertTrue(
                    any("Modified in 2026 by jyeric" in line for line in header)
                )

        new_source = (
            self.repo_root / "fireredasr2s" / "gpu_fbank.py"
        ).read_text(encoding="utf-8").splitlines()[:5]
        self.assertIn("# SPDX-License-Identifier: Apache-2.0", new_source)


if __name__ == "__main__":
    unittest.main()
