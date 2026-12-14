import io
import tempfile
import unittest
import wave
from pathlib import Path
from unittest.mock import Mock
from dataclasses import replace
from aa_voice.audio import Config, Cache, AudioError, validate_wav, MAX_WAV
from aa_voice.sayings import SAYINGS


def wav_bytes():
    stream = io.BytesIO()
    with wave.open(stream, 'wb') as f:
        f.setparams((1, 2, 24000, 0, 'NONE', 'not compressed'))
        f.writeframes(b'\x01\x00' * 4800)
    return stream.getvalue()


class CacheTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.config = Config(Path(self.tmp.name))
        self.fetch = Mock(return_value=wav_bytes())
        self.cache = Cache(self.config, self.fetch)

    def test_api_contract(self):
        self.cache.get(' hello ')
        cfg, payload = self.fetch.call_args.args
        self.assertEqual(payload['input'], 'hello')
        self.assertEqual(payload['voice'], 'patrick')
        self.assertEqual(payload['response_format'], 'wav')
        self.assertEqual(cfg.url, 'http://127.0.0.1:18004/v1/audio/speech')

    def test_persistence_offline(self):
        data, hit = self.cache.get('hello')
        self.assertFalse(hit)
        offline = Cache(self.config, Mock(side_effect=AudioError('offline')))
        self.assertEqual(offline.get('hello'), (data, True))

    def test_permanent_and_promotion(self):
        self.cache.get('hello')
        self.assertTrue(self.cache.get('hello', permanent=True)[1])
        self.assertEqual(len(list((self.config.root/'library').glob('*.wav'))), 1)
        self.fetch.assert_called_once()

    def test_revision_and_voice_change(self):
        for cfg in (self.config, replace(self.config, revision='v2'), replace(self.config, voice='default')):
            Cache(cfg, self.fetch).get('hello')
        self.assertEqual(self.fetch.call_count, 3)

    def test_bad_audio_not_cached(self):
        self.fetch.return_value = b'not audio'
        with self.assertRaises(AudioError):
            self.cache.get('hello')
        self.assertFalse(list(self.config.root.rglob('*.wav')))

    def test_corrupt_cache_regenerated(self):
        self.cache.get('hello')
        next(self.config.root.rglob('*.wav')).write_bytes(b'bad')
        self.assertFalse(self.cache.get('hello')[1])
        self.assertEqual(self.fetch.call_count, 2)

    def test_invalid_input(self):
        for text in (' ', 'x'*181):
            with self.assertRaises(AudioError): self.cache.get(text)
        self.fetch.assert_not_called()

    def test_cache_only(self):
        with self.assertRaises(AudioError): self.cache.get('hello', cache_only=True)
        self.fetch.assert_not_called()

    def test_truncated_audio(self):
        with self.assertRaises(AudioError): validate_wav(wav_bytes()[:-4])

    def test_prune_preserves_library(self):
        self.cache.get('permanent', permanent=True)
        d = self.config.root/'cache'
        d.mkdir()
        with (d/'old.wav').open('wb') as f: f.truncate(MAX_WAV)
        c = Cache(replace(self.config, max_cache_bytes=MAX_WAV), self.fetch)
        c.get('new')
        self.assertFalse((d/'old.wav').exists())
        self.assertEqual(len(list((self.config.root/'library').glob('*.wav'))), 1)

    def test_reject_public_url(self):
        with self.assertRaises(ValueError): replace(self.config, url='http://example.com/v1/audio/speech')

    def test_library_lengths(self):
        self.assertEqual(sum(map(len, SAYINGS.values())), 20)
        for phrases in SAYINGS.values():
            for phrase in phrases: self.config.request(phrase)


if __name__ == '__main__': unittest.main()
