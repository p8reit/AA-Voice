"""Stdlib-only Chatterbox client and bounded persistent WAV cache."""
import hashlib
import io
import json
import os
import tempfile
import urllib.request
import wave
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

MAX_TEXT = 180
MAX_WAV = 16 * 1024 * 1024


class AudioError(RuntimeError):
    pass


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def validate_wav(data):
    if not 44 <= len(data) <= MAX_WAV:
        raise AudioError("Invalid audio size")
    try:
        with wave.open(io.BytesIO(data), "rb") as wav:
            channels, width, rate, frames = (wav.getnchannels(), wav.getsampwidth(),
                                             wav.getframerate(), wav.getnframes())
            if not (channels in (1, 2) and width in (1, 2, 3, 4)
                    and 8000 <= rate <= 48000 and 0.1 <= frames / rate <= 60):
                raise AudioError("Invalid audio parameters")
            if len(wav.readframes(frames)) != frames * channels * width:
                raise AudioError("Truncated audio")
    except (wave.Error, EOFError, ValueError) as exc:
        raise AudioError("Invalid WAV response") from exc
    return data


@dataclass(frozen=True)
class Config:
    root: Path
    url: str = "http://127.0.0.1:18004/v1/audio/speech"
    voice: str = "patrick"
    revision: str = "v1"
    timeout: int = 30
    max_cache_bytes: int = 128 * 1024 * 1024

    def __post_init__(self):
        url = urlsplit(self.url)
        if (url.scheme != "http" or url.hostname != "127.0.0.1" or url.username
                or url.password or url.path != "/v1/audio/speech" or url.query or url.fragment):
            raise ValueError("Use a loopback HTTP tunnel to Chatterbox /v1/audio/speech")
        if not 1 <= self.timeout <= 120 or self.max_cache_bytes < MAX_WAV:
            raise ValueError("Invalid timeout or cache budget")

    def request(self, text):
        text = text.strip()
        if not 1 <= len(text) <= MAX_TEXT:
            raise AudioError(f"Text must contain 1–{MAX_TEXT} characters")
        return {"model": "chatterbox", "input": text, "voice": self.voice,
                "response_format": "wav", "speed": 1.0,
                "exaggeration": 0.5, "cfg_weight": 0.5, "temperature": 0.8}


def synthesize(config, payload):
    request = urllib.request.Request(config.url, data=json.dumps(payload).encode(),
                                     headers={"Content-Type": "application/json"}, method="POST")
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
    try:
        with opener.open(request, timeout=config.timeout) as response:
            if response.headers.get_content_type() not in ("audio/wav", "audio/x-wav"):
                raise AudioError("TTS returned unexpected media type")
            return validate_wav(response.read(MAX_WAV + 1))
    except (OSError, TimeoutError) as exc:
        raise AudioError("Chatterbox is unavailable or rejected the request") from exc


class Cache:
    def __init__(self, config, fetch=synthesize):
        self.config, self.fetch = config, fetch

    def key(self, payload):
        return hashlib.sha256(json.dumps([self.config.revision, payload], sort_keys=True,
                                         ensure_ascii=False).encode()).hexdigest() + ".wav"

    def get(self, text, permanent=False, cache_only=False):
        payload = self.config.request(text)
        name = self.key(payload)
        library = self.config.root / "library" / name
        dynamic = self.config.root / "cache" / name
        for path in (library, dynamic):
            try:
                with path.open("rb") as stream:
                    data = validate_wav(stream.read(MAX_WAV + 1))
            except FileNotFoundError:
                continue
            except AudioError:
                path.unlink(missing_ok=True)
                continue
            if permanent and path == dynamic:
                self._write(library, data)
            return data, True
        if cache_only:
            raise AudioError("Saying has not been preloaded")
        data = validate_wav(self.fetch(self.config, payload))
        if permanent:
            self._write(library, data)
        else:
            self._prune(dynamic.parent, len(data))
            self._write(dynamic, data)
        return data, False

    def _prune(self, directory, incoming):
        if not directory.exists():
            return
        files = sorted(directory.glob("*.wav"), key=lambda p: p.stat().st_mtime)
        size = sum(p.stat().st_size for p in files)
        for path in files:
            if size + incoming <= self.config.max_cache_bytes:
                break
            size -= path.stat().st_size
            path.unlink()

    @staticmethod
    def _write(path, data):
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        fd, name = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
        try:
            with os.fdopen(fd, "wb") as stream:
                stream.write(data)
            os.replace(name, path)
        finally:
            Path(name).unlink(missing_ok=True)
