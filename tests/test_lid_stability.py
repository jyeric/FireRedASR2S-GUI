import unittest
from types import SimpleNamespace

import torch

from fireredasr2s.fireredlid.lid import FireRedLid


class _FeatureExtractor:
    def __call__(self, audio, utterance_ids):
        batch_size = len(utterance_ids)
        return (
            torch.zeros(batch_size, 4, 80),
            torch.full((batch_size,), 4, dtype=torch.long),
            [0.04] * batch_size,
            audio,
            utterance_ids,
        )


class _FailingModel:
    def process(self, *args, **kwargs):
        raise FloatingPointError("non-finite test logits")


class LidStabilityTests(unittest.TestCase):
    def test_model_failure_returns_aligned_empty_language_results(self):
        lid = FireRedLid.__new__(FireRedLid)
        lid.feat_extractor = _FeatureExtractor()
        lid.model = _FailingModel()
        lid.tokenizer = None
        lid.config = SimpleNamespace(
            use_gpu=False,
            beam_size=3,
            nbest=1,
            decode_max_len=2,
            softmax_smoothing=1.25,
            aed_length_penalty=0.6,
            eos_penalty=1.0,
        )

        results = lid.process(
            ["a", "b"],
            [(16000, torch.zeros(640)), (16000, torch.zeros(640))],
        )

        self.assertEqual(
            results,
            [
                {"uttid": "a", "lang": "", "confidence": 0.0},
                {"uttid": "b", "lang": "", "confidence": 0.0},
            ],
        )


if __name__ == "__main__":
    unittest.main()
