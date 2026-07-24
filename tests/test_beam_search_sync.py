import copy
import unittest
from unittest import mock

import torch
import torch.nn as nn

from fireredasr2s.fireredlid.models.module import transformer_decoder as lid_decoder_module
from fireredasr2s.fireredasr2.models.module.transformer_decoder import (
    TransformerDecoder as AsrTransformerDecoder,
)
from fireredasr2s.fireredlid.models.module.transformer_decoder import (
    TransformerDecoder as LidTransformerDecoder,
)


class _ZeroPositionEncoding(nn.Module):
    def forward(self, token_ids):
        return torch.zeros(*token_ids.shape, 4, device=token_ids.device)


class _HalfProjection(nn.Module):
    def forward(self, inputs):
        logits = torch.zeros(
            inputs.size(0), 5, device=inputs.device, dtype=torch.float16
        )
        logits[:, 2] = 4.0
        return logits


class BeamSearchSyncTests(unittest.TestCase):
    @staticmethod
    def _decoder(decoder_type):
        decoder = decoder_type(
            sos_id=1,
            eos_id=2,
            pad_id=0,
            odim=5,
            n_layers=0,
            n_head=1,
            d_model=4,
            residual_dropout=0.0,
        )
        decoder.positional_encoding = _ZeroPositionEncoding()
        decoder.tgt_word_prj = nn.Linear(4, 5, bias=False)
        with torch.no_grad():
            decoder.tgt_word_emb.weight.zero_()
            decoder.tgt_word_emb.weight[1] = torch.tensor([1.0, -1.0, 1.0, -1.0])
            decoder.tgt_word_emb.weight[2] = torch.tensor([1.0, -1.0, 1.0, -1.0])
            decoder.tgt_word_prj.weight.zero_()
            decoder.tgt_word_prj.weight[2] = torch.tensor([1.0, -1.0, 1.0, -1.0])
        return decoder.eval()

    def test_batched_finish_checks_preserve_hypotheses_and_confidence(self):
        for decoder_type in (AsrTransformerDecoder, LidTransformerDecoder):
            with self.subTest(decoder=decoder_type.__module__):
                check_every_token = self._decoder(decoder_type)
                check_every_token.finished_check_interval = 1
                check_every_four = copy.deepcopy(check_every_token)
                check_every_four.finished_check_interval = 4
                encoder_outputs = torch.zeros(2, 8, 4)
                source_masks = torch.ones(2, 1, 8, dtype=torch.uint8)

                baseline = check_every_token.batch_beam_search(
                    encoder_outputs, source_masks, beam_size=3, nbest=1
                )
                optimized = check_every_four.batch_beam_search(
                    encoder_outputs, source_masks, beam_size=3, nbest=1
                )

                for expected_batch, actual_batch in zip(baseline, optimized):
                    self.assertEqual(len(expected_batch), len(actual_batch))
                    for expected, actual in zip(expected_batch, actual_batch):
                        torch.testing.assert_close(
                            expected["yseq"], actual["yseq"], rtol=0, atol=0
                        )
                        torch.testing.assert_close(
                            expected["confidence"],
                            actual["confidence"],
                            rtol=0,
                            atol=0,
                            equal_nan=True,
                        )

    def test_decoders_use_immediate_finish_checks(self):
        self.assertEqual(self._decoder(LidTransformerDecoder).finished_check_interval, 1)
        self.assertEqual(self._decoder(AsrTransformerDecoder).finished_check_interval, 1)

    def test_lid_normalizes_half_precision_logits_in_float32(self):
        decoder = self._decoder(LidTransformerDecoder)
        decoder.tgt_word_prj = _HalfProjection()
        seen_dtypes = []
        original = torch.nn.functional.log_softmax

        def record_dtype(values, *args, **kwargs):
            seen_dtypes.append(values.dtype)
            return original(values, *args, **kwargs)

        with mock.patch.object(
            lid_decoder_module.F, "log_softmax", side_effect=record_dtype
        ):
            decoder.batch_beam_search(
                torch.zeros(1, 2, 4),
                torch.ones(1, 1, 2, dtype=torch.uint8),
                beam_size=1,
                nbest=1,
            )

        self.assertEqual(seen_dtypes, [torch.float32])


if __name__ == "__main__":
    unittest.main()
