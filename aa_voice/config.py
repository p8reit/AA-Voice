from pathlib import Path
from django.conf import settings
from .audio import Config


def config():
    return Config(root=Path(getattr(settings, "AA_VOICE_ROOT", "/var/lib/aa-voice")),
                  url=getattr(settings, "AA_VOICE_TTS_URL", "http://127.0.0.1:18004/v1/audio/speech"),
                  voice=getattr(settings, "AA_VOICE_PROFILE", "patrick"),
                  revision=getattr(settings, "AA_VOICE_REVISION", "v1"),
                  timeout=int(getattr(settings, "AA_VOICE_TIMEOUT", 30)))
