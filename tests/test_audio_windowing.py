from array import array
import tempfile
import unittest
import wave
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import soundfile as sf

from fireredasr2s.fireredasr2system import FireRedAsr2System


class RecordingAsr:
    def __init__(self):
        self.calls = []

    def transcribe(self, utterance_ids, audio):
        self.calls.append((list(utterance_ids), list(audio)))
        return [
            {"uttid": utterance_id, "text": "x", "confidence": 1.0}
            for utterance_id in utterance_ids
        ]


class EmptyLid:
    def process(self, utterance_ids, audio):
        return []


class BoundaryVad:
    """Report one global 24-40 sample speech segment when fully visible."""

    def detect(self, audio):
        sample_rate, waveform = audio
        analysis_start = int(waveform[0])
        analysis_end = analysis_start + len(waveform)
        speech_start = 24
        speech_end = 40
        if analysis_start <= speech_start and speech_end <= analysis_end:
            timestamps = [
                (
                    (speech_start - analysis_start) / sample_rate,
                    (speech_end - analysis_start) / sample_rate,
                )
            ]
        else:
            timestamps = []
        return {"timestamps": timestamps}, None


class AudioWindowingTests(unittest.TestCase):
    def test_long_audio_is_processed_in_bounded_prefetched_windows(self):
        system = FireRedAsr2System.__new__(FireRedAsr2System)
        system.asr = RecordingAsr()
        system.vad = None
        system.lid = None
        system.punc = None
        system.config = SimpleNamespace(
            enable_vad=False,
            enable_lid=False,
            enable_punc=False,
            vad_config=SimpleNamespace(use_gpu=False),
            asr_config=SimpleNamespace(use_gpu=False, return_timestamp=False),
            lid_config=SimpleNamespace(use_gpu=False),
            asr_batch_size=1,
            punc_batch_size=1,
            audio_window_seconds=0.001,
        )

        with tempfile.TemporaryDirectory() as temporary:
            source = Path(temporary) / "windowed.wav"
            with wave.open(str(source), "wb") as output:
                output.setnchannels(1)
                output.setsampwidth(2)
                output.setframerate(16000)
                output.writeframes(b"\x00\x00" * 40)
            result = system.process(str(source), "long")

        self.assertEqual(len(system.asr.calls), 3)
        self.assertEqual(
            [call[0][0] for call in system.asr.calls],
            ["long_s0_e1", "long_s1_e2", "long_s2_e2"],
        )
        self.assertEqual(result["vad_segments_ms"], [(0, 1), (1, 2), (2, 2)])

    def test_missing_lid_results_do_not_drop_asr_segments(self):
        system = FireRedAsr2System.__new__(FireRedAsr2System)
        system.asr = RecordingAsr()
        system.vad = None
        system.lid = EmptyLid()
        system.punc = None
        system.config = SimpleNamespace(
            enable_vad=False,
            enable_lid=True,
            enable_punc=False,
            vad_config=SimpleNamespace(use_gpu=False),
            asr_config=SimpleNamespace(use_gpu=False, return_timestamp=False),
            lid_config=SimpleNamespace(use_gpu=False),
            asr_batch_size=2,
            punc_batch_size=1,
            audio_window_seconds=0.001,
        )

        with tempfile.TemporaryDirectory() as temporary:
            source = Path(temporary) / "windowed.wav"
            with wave.open(str(source), "wb") as output:
                output.setnchannels(1)
                output.setsampwidth(2)
                output.setframerate(16000)
                output.writeframes(b"\x00\x00" * 40)
            result = system.process(str(source), "long")

        self.assertEqual(len(result["sentences"]), 3)
        self.assertEqual(result["text"], "xxx")
        self.assertTrue(all(item["lang"] is None for item in result["sentences"]))

    def test_sliding_context_transcribes_boundary_speech_once_and_reuses_reads(self):
        system = FireRedAsr2System.__new__(FireRedAsr2System)
        system.asr = RecordingAsr()
        system.vad = BoundaryVad()
        system.lid = None
        system.punc = None
        system.config = SimpleNamespace(
            enable_vad=True,
            enable_lid=False,
            enable_punc=False,
            vad_config=SimpleNamespace(use_gpu=False),
            asr_config=SimpleNamespace(use_gpu=False, return_timestamp=False),
            lid_config=SimpleNamespace(use_gpu=False),
            asr_batch_size=1,
            punc_batch_size=1,
            audio_window_seconds=0.002,
            audio_window_context_seconds=0.001,
        )

        with tempfile.TemporaryDirectory() as temporary:
            source = Path(temporary) / "boundary.wav"
            with wave.open(str(source), "wb") as output:
                output.setnchannels(1)
                output.setsampwidth(2)
                output.setframerate(16000)
                output.writeframes(array("h", range(80)).tobytes())

            read_calls = []
            original_read = sf.read

            def recording_read(*args, **kwargs):
                read_calls.append((kwargs["start"], kwargs["frames"]))
                return original_read(*args, **kwargs)

            with mock.patch(
                "fireredasr2s.fireredasr2system.sf.read",
                side_effect=recording_read,
            ):
                result = system.process(str(source), "boundary")

        self.assertEqual(len(system.asr.calls), 1)
        utterance_ids, audio = system.asr.calls[0]
        self.assertEqual(utterance_ids, ["boundary_s1_e2"])
        self.assertEqual(len(audio[0][1]), 16)
        self.assertEqual(result["vad_segments_ms"], [(1, 2)])
        positive_reads = [
            (start, frames) for start, frames in read_calls if frames > 0
        ]
        self.assertEqual(positive_reads, [(0, 48), (48, 32)])


if __name__ == "__main__":
    unittest.main()
