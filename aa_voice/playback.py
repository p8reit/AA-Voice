"""Playback-only controls: never change synthesis requests or WAV cache keys."""
import math
from dataclasses import dataclass


@dataclass(frozen=True)
class PlaybackSettings:
    clip_speed: float = 1.20
    say_speed: float = 1.25
    bitrate: int = 48
    log_timings: bool = True

    def __post_init__(self):
        for name in ('clip_speed', 'say_speed'):
            value = getattr(self, name)
            if (type(value) not in (float, int) or not math.isfinite(value)
                    or not 0.75 <= value <= 2.0):
                raise ValueError(f'AA-Voice {name} must be a finite number from 0.75 to 2.0')
        if type(self.bitrate) is not int or not 16 <= self.bitrate <= 128:
            raise ValueError('AA_VOICE_OPUS_BITRATE must be an integer from 16 to 128 kbps')
        if type(self.log_timings) is not bool:
            raise ValueError('AA_VOICE_LOG_TIMINGS must be a boolean')

    @classmethod
    def from_settings(cls, settings):
        return cls(
            clip_speed=getattr(settings, 'AA_VOICE_CLIP_SPEED', 1.20),
            say_speed=getattr(settings, 'AA_VOICE_SAY_SPEED', 1.25),
            bitrate=getattr(settings, 'AA_VOICE_OPUS_BITRATE', 48),
            log_timings=getattr(settings, 'AA_VOICE_LOG_TIMINGS', True),
        )

    def speed(self, permanent):
        return self.clip_speed if permanent else self.say_speed

    def ffmpeg_options(self, permanent):
        speed = self.speed(permanent)
        return None if speed == 1.0 else f'-af atempo={speed:.6f}'

    def opus_options(self):
        return {'application': 'voip', 'bitrate': self.bitrate, 'signal_type': 'voice'}
