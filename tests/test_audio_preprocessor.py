import shutil
import tempfile
import unittest
import wave
from pathlib import Path
from threading import Event

from fireredasr_gui.services.audio_preprocessor import AudioPreprocessor


@unittest.skipUnless(shutil.which("ffmpeg"), "ffmpeg is required")
class AudioPreprocessorTests(unittest.TestCase):
    def test_converts_stereo_8k_wav_to_required_format(self):
        with tempfile.TemporaryDirectory() as temporary:
            source = Path(temporary) / "stereo-8k.wav"
            with wave.open(str(source), "wb") as output:
                output.setnchannels(2)
                output.setsampwidth(2)
                output.setframerate(8000)
                output.writeframes(b"\x00\x00\x00\x00" * 800)

            preprocessor = AudioPreprocessor()
            with preprocessor.prepare(source, Event()) as converted:
                self.assertTrue(converted.is_file())
                with wave.open(str(converted), "rb") as audio:
                    self.assertEqual(audio.getnchannels(), 1)
                    self.assertEqual(audio.getsampwidth(), 2)
                    self.assertEqual(audio.getframerate(), 16000)
            self.assertFalse(converted.exists())


if __name__ == "__main__":
    unittest.main()
