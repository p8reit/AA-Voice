"""Test our connection handling with mocked Discord/Django boundaries."""
import asyncio
import importlib.util
import logging
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, Mock, patch


class Group:
    def __init__(self, *args, **kwargs):
        pass

    def command(self, **kwargs):
        return lambda fn: fn


class Channel:
    pass


def load_cog():
    settings = NS(DISCORD_GUILD_ID=1, AA_VOICE_ROLE_IDS=[])
    discord = NS(SlashCommandGroup=Group, VoiceChannel=Channel, Option=lambda *a, **k: None)
    modules = {'discord': discord, 'discord.ext': NS(commands=NS(Cog=object)),
               'django': NS(conf=NS(settings=settings)), 'django.conf': NS(settings=settings),
               'aa_voice.config': NS(config=Mock())}
    spec = importlib.util.spec_from_file_location('test_voice_cog', Path(__file__).resolve().parents[1] / 'aa_voice/cogs/voice.py')
    module = importlib.util.module_from_spec(spec)
    with patch.dict('sys.modules', modules):
        spec.loader.exec_module(module)
    return module.VoiceCog


class VoiceTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.cog = load_cog()(NS(intents=NS(voice_states=True)))
        self.cog.cache.get = Mock(return_value=(b"cached", True))
        self.cog.play_audio = AsyncMock()
        self.channel = Channel()
        self.channel.id = 2
        self.channel.permissions_for = Mock(return_value=NS(view_channel=True, connect=True, speak=True))
        self.vc = NS(channel=self.channel, is_connected=Mock(return_value=True),
                     is_playing=Mock(return_value=False), disconnect=AsyncMock())
        self.channel.connect = AsyncMock(return_value=self.vc)
        self.ctx = NS(guild=NS(id=1, me=object(), voice_client=None),
                      author=NS(voice=NS(channel=self.channel), guild_permissions=NS(administrator=True)),
                      respond=AsyncMock(), defer=AsyncMock(),
                      interaction=NS(edit_original_response=AsyncMock()))

    async def test_join_enables_native_reconnect(self):
        await self.cog.join(self.ctx)
        self.channel.connect.assert_awaited_once_with(timeout=60, reconnect=True)
        self.ctx.interaction.edit_original_response.assert_awaited_once_with(content='Patrick joined. Use /voice play or /voice say.')
        self.vc.disconnect.assert_not_awaited()

    async def test_join_uses_configured_client(self):
        cls = object()
        with patch.dict(self.cog.join.__globals__, {"voice_client_class": Mock(return_value=cls)}):
            await self.cog.join(self.ctx)
        self.channel.connect.assert_awaited_once_with(timeout=60, reconnect=True, cls=cls)

    async def test_join_timeout_finishes_deferred_response(self):
        self.channel.connect.side_effect = asyncio.TimeoutError
        with self.assertLogs('test_voice_cog', logging.ERROR):
            await self.cog.join(self.ctx)
        self.assertIn('timed out', self.ctx.interaction.edit_original_response.call_args.kwargs['content'])

    async def test_permission_failure_does_not_connect(self):
        self.channel.permissions_for.return_value.speak = False
        await self.cog.join(self.ctx)
        self.channel.connect.assert_not_awaited()
        self.assertIn('permissions', self.ctx.respond.call_args.args[0])

    async def test_pending_join_explained(self):
        async with self.cog.connection_lock:
            await self.cog.say(self.ctx, 'hello')
        self.assertIn('still connecting', self.ctx.respond.call_args.args[0])

    async def test_leave_can_cancel_unready_connection(self):
        self.ctx.guild.voice_client = self.vc
        self.vc.is_connected.return_value = False
        await self.cog.leave(self.ctx)
        self.vc.disconnect.assert_awaited_once_with(force=True)
        self.ctx.interaction.edit_original_response.assert_awaited_once_with(content='Patrick disconnected.')

    async def test_play_rejected_during_disconnect_even_if_connected(self):
        self.ctx.guild.voice_client = self.vc
        self.vc.is_connected.return_value = True
        async with self.cog.connection_lock:
            await self.cog.say(self.ctx, 'hello')
        self.assertTrue(self.cog.queue.empty())
        self.assertIsNone(self.cog.worker)
        self.assertIn('disconnecting', self.ctx.respond.call_args.args[0])

    async def test_join_plays_cached_greeting(self):
        await self.cog.join(self.ctx)
        self.cog.play_audio.assert_awaited_once_with(self.vc, b"cached")
        self.assertEqual(self.cog.cache.get.call_args.args[1:], (False, True))

    async def test_existing_connection_does_not_greet(self):
        self.ctx.guild.voice_client = self.vc
        await self.cog.join(self.ctx)
        self.cog.play_audio.assert_not_awaited()

    async def test_leave_plays_before_disconnect(self):
        self.ctx.guild.voice_client = self.vc
        async def playback(vc, data):
            self.vc.disconnect.assert_not_awaited()
        self.cog.play_audio.side_effect = playback
        await self.cog.leave(self.ctx)
        self.cog.play_audio.assert_awaited_once()
        self.vc.disconnect.assert_awaited_once_with(force=True)

    async def test_leave_disconnects_on_playback_failure(self):
        self.ctx.guild.voice_client = self.vc
        self.cog.play_audio.side_effect = RuntimeError("failed")
        await self.cog.leave(self.ctx)
        self.vc.disconnect.assert_awaited_once_with(force=True)

    async def test_missing_cached_greeting_skips_playback(self):
        self.cog.cache.get.side_effect = OSError("missing")
        await self.cog.join(self.ctx)
        self.cog.play_audio.assert_not_awaited()
        self.assertIn("Patrick joined", self.ctx.interaction.edit_original_response.call_args.kwargs["content"])

    async def test_ask_queues_known_response(self):
        self.ctx.guild.voice_client = self.vc
        with patch("aa_voice.conversation.lookup", return_value=[(1, "Hello!")]), patch("aa_voice.conversation.selected") as selected:
            await self.cog.ask(self.ctx, "hello")
            await self.cog.queue.join()
            selected.assert_called_once_with(1, 1)
        self.cog.play_audio.assert_awaited_once_with(self.vc, b"cached")
        self.assertEqual(self.cog.cache.get.call_args.args, ("Hello!", False))

    async def test_unknown_question_does_not_generate(self):
        self.ctx.guild.voice_client = self.vc
        with patch("aa_voice.conversation.lookup", return_value=[]):
            await self.cog.ask(self.ctx, "unknown")
        self.cog.cache.get.assert_not_called()
        self.assertIsNone(self.cog.worker)

    async def test_teach_requires_administrator(self):
        self.ctx.author.guild_permissions.administrator = False
        self.cog.authorized = AsyncMock(return_value=True)
        with patch("aa_voice.conversation.teach") as teach:
            await self.cog.teach(self.ctx, "question", "answer")
        teach.assert_not_called()

    async def test_ask_rejects_channel_change_during_lookup(self):
        self.ctx.guild.voice_client = self.vc
        def lookup(*args):
            self.cog.epoch += 1
            return [(1, "Hello!")]
        with patch("aa_voice.conversation.lookup", side_effect=lookup):
            await self.cog.ask(self.ctx, "hello")
        self.assertTrue(self.cog.queue.empty())
        self.assertIsNone(self.cog.worker)
