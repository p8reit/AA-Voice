import io
import tempfile
import unittest
import wave
from pathlib import Path
from unittest.mock import Mock

from aa_voice.audio import AudioError, Config
from aa_voice.benchmark import CASES, measure, summarize


class BenchmarkTests(unittest.TestCase):
    def test_uncached_measurement_does_not_write_files(self):
        buffer = io.BytesIO()
        with wave.open(buffer, 'wb') as wav:
            wav.setparams((1, 2, 24000, 0, 'NONE', 'not compressed'))
            wav.writeframes(b'\x00\x00' * 12000)
        fetch = Mock(return_value=buffer.getvalue())
        with tempfile.TemporaryDirectory() as tmp:
            cfg = Config(root=Path(tmp))
            sample = measure(cfg, CASES['short'], fetch)
            self.assertEqual(sample['audio_seconds'], 0.5)
            self.assertEqual(sample['bytes'], len(buffer.getvalue()))
            self.assertGreaterEqual(sample['rtf'], 0)
            fetch.assert_called_once_with(cfg, cfg.request(CASES['short']))
            self.assertEqual(list(Path(tmp).iterdir()), [])
            with self.assertRaises(AudioError):
                measure(cfg, CASES['short'], Mock(return_value=b'bad'))

    def test_summary(self):
        self.assertEqual(summarize([{'seconds': 1, 'audio_seconds': 2, 'rtf': .5},
                                    {'seconds': 3, 'audio_seconds': 2, 'rtf': 1.5}]),
                         {'seconds': 2, 'audio_seconds': 2, 'rtf': 1})
