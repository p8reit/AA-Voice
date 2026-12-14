"""Uncached HTTP benchmark; never writes to the production WAV cache."""
import io
import statistics
import time
import wave

from .audio import synthesize, validate_wav

CASES = {
    'short': 'Jump! Jump! Jump!',
    'medium': 'Everybody get in fleet and warp to the gate.',
    'long': 'Okay lads! Hostiles are coming through the gate. Anchor up, follow your fleet commander, and get ready to engage.',
}


def measure(cfg, text, fetch=synthesize):
    payload = cfg.request(text)
    start = time.perf_counter()
    data = validate_wav(fetch(cfg, payload))
    elapsed = time.perf_counter() - start
    with wave.open(io.BytesIO(data), 'rb') as wav:
        duration = wav.getnframes() / wav.getframerate()
    return {'seconds': round(elapsed, 6), 'audio_seconds': round(duration, 6),
            'rtf': round(elapsed / duration, 6), 'bytes': len(data)}


def summarize(samples):
    return {key: round(statistics.median(s[key] for s in samples), 6)
            for key in ('seconds', 'audio_seconds', 'rtf')}
