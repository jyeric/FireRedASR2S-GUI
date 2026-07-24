import sys
import unittest
from pathlib import Path

import kaldiio

from fireredasr_gui.__main__ import _check_kaldiio_binary_matrix


class RuntimeCheckTests(unittest.TestCase):
    def test_kaldiio_reads_binary_double_matrix(self):
        result = _check_kaldiio_binary_matrix(kaldiio)

        self.assertEqual(result["format"], "DM")
        self.assertEqual(result["shape"], [2, 2])
        self.assertEqual(result["dtype"], "float64")

    def test_pyinstaller_disables_python_optimization(self):
        gui_root = Path(__file__).resolve().parents[1]
        spec = (gui_root / "packaging" / "FireRedASR2S-GUI.spec").read_text(encoding="utf-8")

        self.assertIn("optimize=0,", spec)
        self.assertNotIn("optimize=1,", spec)
        self.assertEqual(sys.flags.optimize, 0)


if __name__ == "__main__":
    unittest.main()
