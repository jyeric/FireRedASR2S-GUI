import unittest
import gc
from pathlib import Path
from unittest import mock

import numpy as np
import soundfile as sf
import torch

from fireredasr2s.fireredasr2.data.asr_feat import KaldifeatFbank
from fireredasr2s.fireredlid.data.feat import KaldifeatFbank as LidKaldifeatFbank
from fireredasr2s import gpu_fbank
from fireredasr2s.gpu_fbank import fbank_from_torch_audio


class GpuFbankTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root = Path(__file__).resolve().parents[2]
        cls.waveform, cls.sample_rate = sf.read(
            root / "assets" / "hello_zh.wav", dtype="int16"
        )
        cls.native = KaldifeatFbank(
            num_mel_bins=80, frame_length=25, frame_shift=10, dither=0.0
        )((cls.sample_rate, cls.waveform))

    def setUp(self):
        with gpu_fbank._CACHE_LOCK:
            gpu_fbank._CONSTANT_CACHE.clear()
            gpu_fbank._RAW_FBANK_CACHE.clear()

    def test_torch_fbank_matches_native_cpu_path(self):
        actual = fbank_from_torch_audio(
            torch.from_numpy(self.waveform), self.sample_rate
        ).numpy()
        self.assertEqual(actual.shape, self.native.shape)
        np.testing.assert_allclose(actual, self.native, atol=5e-4, rtol=1e-5)

    @unittest.skipUnless(torch.cuda.is_available(), "CUDA is required")
    def test_torch_fbank_stays_on_cuda_and_matches_native_path(self):
        actual = fbank_from_torch_audio(
            torch.from_numpy(self.waveform).cuda(), self.sample_rate
        )
        self.assertEqual(actual.device.type, "cuda")
        self.assertEqual(tuple(actual.shape), self.native.shape)
        np.testing.assert_allclose(
            actual.cpu().numpy(), self.native, atol=5e-4, rtol=1e-5
        )

    def test_short_waveform_returns_empty_feature_matrix(self):
        actual = fbank_from_torch_audio(
            torch.zeros(10, dtype=torch.int16), self.sample_rate
        )
        self.assertEqual(tuple(actual.shape), (0, 80))

    def test_reuses_raw_fbank_for_asr_and_lid_on_same_audio_tensor(self):
        waveform = torch.from_numpy(self.waveform)
        asr_fbank = KaldifeatFbank(
            num_mel_bins=80, frame_length=25, frame_shift=10, dither=0.0
        )
        lid_fbank = LidKaldifeatFbank(
            num_mel_bins=80, frame_length=25, frame_shift=10, dither=0.0
        )
        with mock.patch.object(
            gpu_fbank, "_compute_fbank", wraps=gpu_fbank._compute_fbank
        ) as compute:
            asr_result = asr_fbank((self.sample_rate, waveform))
            lid_result = lid_fbank((self.sample_rate, waveform))

        self.assertEqual(compute.call_count, 1)
        self.assertIs(asr_result, lid_result)

    def test_reuses_window_and_mel_constants_across_audio_tensors(self):
        with mock.patch.object(
            gpu_fbank.torchaudio.compliance.kaldi,
            "get_mel_banks",
            wraps=gpu_fbank.torchaudio.compliance.kaldi.get_mel_banks,
        ) as get_mel_banks:
            first = fbank_from_torch_audio(
                torch.from_numpy(self.waveform.copy()), self.sample_rate
            )
            second = fbank_from_torch_audio(
                torch.from_numpy(self.waveform.copy()), self.sample_rate
            )

        self.assertEqual(get_mel_banks.call_count, 1)
        torch.testing.assert_close(first, second, rtol=0, atol=0)

    def test_raw_fbank_cache_follows_audio_tensor_lifetime(self):
        waveform = torch.from_numpy(self.waveform.copy())
        fbank_from_torch_audio(waveform, self.sample_rate)
        self.assertEqual(len(gpu_fbank._RAW_FBANK_CACHE), 1)

        del waveform
        gc.collect()

        self.assertEqual(len(gpu_fbank._RAW_FBANK_CACHE), 0)


if __name__ == "__main__":
    unittest.main()
