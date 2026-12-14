"""Exercise playback controls and the actual cog with mocked Discord boundaries."""
import asyncio
import importlib.util
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, Mock, patch

from aa_voice.playback import PlaybackSettings


class Group:
    def __init__(self, *args, **kwargs):
        pass

    def command(self, **kwargs):
        return lambda fn: fn


def load_cog(settings, source):
    discord = NS(SlashCommandGroup=Group, Option=lambda *a, **k: None,
                 FFmpegPCMAudio=source)
    modules = {'discord': discord, 'discord.ext': NS(commands=NS(Cog=object)),
               'django.conf': NS(settings=settings), 'django': NS(conf=NS(settings=settings)),
               'aa_voice.config': NS(config=Mock())}
    spec = importlib.util.spec_from_file_location('perf_voice_cog', Path(__file__).resolve().parents[1] / 'aa_voice/cogs/voice.py')
    module = importlib.util.module_from_spec(spec)
    with patch.dict('sys.modules', modules):
        spec.loader.exec_module(module)
    return module.VoiceCog(NS())


class SettingsTests(unittest.TestCase):
    def test_defaults_and_overrides(self):
        defaults = PlaybackSettings.from_settings(NS())
        self.assertEqual(defaults.ffmpeg_options(True), '-af atempo=1.200000')
        self.assertEqual(defaults.ffmpeg_options(False), '-af atempo=1.250000')
        self.assertEqual(defaults.opus_options(), {'application': 'voip', 'bitrate': 48, 'signal_type': 'voice'})
        cfg = PlaybackSettings.from_settings(NS(AA_VOICE_CLIP_SPEED=1, AA_VOICE_SAY_SPEED=1.5,
                                               AA_VOICE_OPUS_BITRATE=32, AA_VOICE_LOG_TIMINGS=False))
        self.assertIsNone(cfg.ffmpeg_options(True))
        self.assertEqual(cfg.ffmpeg_options(False), '-af atempo=1.500000')
        self.assertEqual(cfg.opus_options()['bitrate'], 32)
        self.assertFalse(cfg.log_timings)

    def test_invalid_settings(self):
        for args in ({'clip_speed': float('nan')}, {'say_speed': float('inf')},
                     {'clip_speed': 0.5}, {'say_speed': 2.01}, {'clip_speed': True},
                     {'say_speed': '1.2'}, {'bitrate': 15}, {'bitrate': 129},
                     {'bitrate': 48.0}, {'log_timings': 'false'}):
            with self.subTest(args=args), self.assertRaises(ValueError):
                PlaybackSettings(**args)


class PlaybackTests(unittest.IsolatedAsyncioTestCase):
    async def test_fifo_uses_distinct_tempo_and_logs_without_text(self):
        source = Mock(side_effect=lambda *a, **k: NS(cleanup=Mock()))
        cog = load_cog(NS(DISCORD_GUILD_ID=1), source)
        cog.cache = NS(get=Mock(side_effect=lambda text, permanent: (b'wav', permanent)))
        vc = NS(channel=NS(id=3), is_connected=Mock(return_value=True),
                play=Mock(side_effect=lambda src, after, **kwargs: after(None)))
        ctx = NS(respond=AsyncMock())
        with self.assertLogs('perf_voice_cog', 'INFO') as captured:
            await asyncio.gather(cog.enqueue(ctx, vc, 'private clip', True),
                                 cog.enqueue(ctx, vc, 'private say', False))
            await asyncio.wait_for(cog.queue.join(), 2)
            await cog.worker
        self.assertEqual([c.kwargs['options'] for c in source.call_args_list],
                         ['-af atempo=1.200000', '-af atempo=1.250000'])
        for call in vc.play.call_args_list:
            self.assertEqual(call.kwargs['bitrate'], 48)
            self.assertEqual(call.kwargs['application'], 'voip')
        self.assertEqual(cog.cache.get.call_count, 2)
        lines = '\n'.join(captured.output)
        for metric in ('kind=clip', 'kind=say', 'cache_hit=True', 'cache_hit=False',
                       'queue_ms=', 'prepare_ms=', 'player_submit_ms=', 'total_submit_ms='):
            self.assertIn(metric, lines)
        self.assertNotIn('private', lines)

    async def test_disabled_timings_and_normal_speed(self):
        source = Mock()
        cog = load_cog(NS(DISCORD_GUILD_ID=1, AA_VOICE_LOG_TIMINGS=False,
                          AA_VOICE_SAY_SPEED=1), source)
        vc = NS(play=Mock(side_effect=lambda src, after, **kwargs: after(None)))
        with self.assertNoLogs('perf_voice_cog', 'INFO'):
            await cog.play_audio(vc, b'wav', False, queued_at=0, prepare_start=0,
                                 prepared_at=0, cache_hit=True)
        self.assertIsNone(source.call_args.kwargs['options'])
