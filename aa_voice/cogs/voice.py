"""AuthBot voice cog. One configured guild, one bounded playback queue."""
import asyncio
import io
import logging
import random

import discord
from discord.ext import commands
from django.conf import settings

from aa_voice.audio import AudioError, Cache, MAX_TEXT
from aa_voice.config import config
from aa_voice.sayings import SAYINGS
from aa_voice.udp import voice_client_class

log = logging.getLogger(__name__)


class VoiceCog(commands.Cog):
    voice = discord.SlashCommandGroup("voice", "Patrick voice announcements",
                                     guild_ids=[int(settings.DISCORD_GUILD_ID)])

    def __init__(self, bot):
        self.bot = bot
        self.cache = Cache(config())
        self.queue = asyncio.Queue(maxsize=5)
        self.worker = None
        self.epoch = 0
        self.connection_lock = asyncio.Lock()
        self.last = {}
        self.playback_lock = asyncio.Lock()

    async def authorized(self, ctx):
        roles = {int(x) for x in getattr(settings, "AA_VOICE_ROLE_IDS", [])}
        allowed = (ctx.guild is not None and ctx.guild.id == int(settings.DISCORD_GUILD_ID)
                   and (ctx.author.guild_permissions.administrator
                        or any(r.id in roles for r in ctx.author.roles)))
        if not allowed:
            await ctx.respond("Voice commands are restricted.", ephemeral=True)
        return allowed

    async def same_channel(self, ctx):
        vc = ctx.guild.voice_client
        state = ctx.author.voice
        if self.connection_lock.locked():
            await ctx.respond("Patrick is still connecting or disconnecting. Try again once the connection change completes.", ephemeral=True)
            return None
        if vc and not vc.is_connected() and state and state.channel == vc.channel:
            await ctx.respond("Patrick is not fully connected yet. Check /voice status or use /voice leave.", ephemeral=True)
            return None
        if not vc or not vc.is_connected() or not state or state.channel != vc.channel:
            await ctx.respond("Join Patrick's voice channel first.", ephemeral=True)
            return None
        return vc

    def clear(self, vc):
        self.epoch += 1
        while not self.queue.empty():
            self.queue.get_nowait()
            self.queue.task_done()
        if vc and vc.is_playing():
            vc.stop()

    def cog_unload(self):
        self.epoch += 1
        if self.worker and not self.worker.done():
            self.worker.cancel()

    @voice.command(name="join", description="Join your current voice channel")
    async def join(self, ctx):
        if not await self.authorized(ctx):
            return
        state = ctx.author.voice
        if not state or not isinstance(state.channel, discord.VoiceChannel):
            return await ctx.respond("Join a regular voice channel first.", ephemeral=True)
        channel = state.channel
        if not self.bot.intents.voice_states:
            return await ctx.respond("AuthBot voice-state intent is disabled.", ephemeral=True)
        permissions = channel.permissions_for(ctx.guild.me)
        if not (permissions.view_channel and permissions.connect and permissions.speak):
            return await ctx.respond("Patrick needs View Channel, Connect and Speak permissions.", ephemeral=True)
        if self.connection_lock.locked():
            return await ctx.respond("A voice connection change is already in progress.", ephemeral=True)
        await ctx.defer(ephemeral=True)
        async with self.connection_lock:
            vc = ctx.guild.voice_client
            if vc and vc.is_connected():
                message = ("Already here!" if vc.channel == channel
                           else "Patrick is already in another channel; leave there first.")
            elif vc is not None:
                message = "Patrick has a pending voice connection. Use /voice leave before retrying."
            elif not ctx.author.voice or ctx.author.voice.channel != channel:
                message = "Your voice channel changed; try again."
            else:
                try:
                    log.info("AA-Voice connecting to channel %s", channel.id)
                    cls = voice_client_class(
                        getattr(settings, "AA_VOICE_UDP_PORT_MIN", None),
                        getattr(settings, "AA_VOICE_UDP_PORT_MAX", None),
                    )
                    kwargs = {"cls": cls} if cls is not None else {}
                    vc = await channel.connect(timeout=60, reconnect=True, **kwargs)
                    if vc.is_connected():
                        message = "Patrick joined. Use /voice play or /voice say."
                        if getattr(settings, "AA_VOICE_AUTO_GREETING", True):
                            await self.social_play(vc, "hello")
                    else:
                        message = "Patrick is not fully connected. Check /voice status or use /voice leave."
                except (ValueError, RuntimeError):
                    log.exception("AA-Voice voice configuration or runtime error")
                    message = "Voice configuration or runtime error. Check AuthBot logs."
                except asyncio.TimeoutError:
                    log.exception("AA-Voice connection timed out")
                    message = "Voice handshake timed out. Check the AuthBot voice connection logs."
                except Exception:
                    log.exception("AA-Voice connection failed")
                    message = "Voice connection failed; check permissions and PyCord voice support."
        await ctx.interaction.edit_original_response(content=message)

    @voice.command(name="leave", description="Clear the queue and disconnect Patrick")
    async def leave(self, ctx):
        if not await self.authorized(ctx):
            return
        vc = ctx.guild.voice_client
        state = ctx.author.voice
        if not vc or not state or state.channel != vc.channel:
            return await ctx.respond("Join Patrick's voice channel first.", ephemeral=True)
        await ctx.defer(ephemeral=True)
        async with self.connection_lock:
            if ctx.guild.voice_client is not vc:
                return await ctx.interaction.edit_original_response(content="Patrick is already disconnected.")
            self.clear(vc)
            try:
                if vc.is_connected() and getattr(settings, "AA_VOICE_AUTO_FAREWELL", True):
                    await self.social_play(vc, "goodbye")
                await vc.disconnect(force=True)
                message = "Patrick disconnected."
            except Exception:
                log.exception("AA-Voice disconnect failed")
                message = "Disconnect failed; contact an administrator."
        await ctx.interaction.edit_original_response(content=message)

    @voice.command(name="stop", description="Stop playback and clear pending announcements")
    async def stop(self, ctx):
        if not await self.authorized(ctx):
            return
        vc = await self.same_channel(ctx)
        if vc is not None:
            self.clear(vc)
            await ctx.respond("Stopped. Pending announcements discarded.", ephemeral=True)

    @voice.command(name="say", description="Speak up to 180 characters using the audio cache")
    async def say(self, ctx, text: discord.Option(str, description="Text to speak")):
        if not await self.authorized(ctx):
            return
        vc = await self.same_channel(ctx)
        if vc is None:
            return
        if not 1 <= len(text.strip()) <= MAX_TEXT:
            return await ctx.respond(f"Use 1–{MAX_TEXT} characters.", ephemeral=True)
        await self.enqueue(ctx, vc, text.strip(), False)

    @voice.command(name="play", description="Play a random preloaded saying")
    async def play(self, ctx, category: discord.Option(str, choices=list(SAYINGS))):
        if not await self.authorized(ctx):
            return
        vc = await self.same_channel(ctx)
        if vc is None:
            return
        if category not in SAYINGS:
            return await ctx.respond("Unknown category.", ephemeral=True)
        choices = [x for x in SAYINGS[category] if x != self.last.get(category)] or SAYINGS[category]
        text = random.choice(choices)
        if await self.enqueue(ctx, vc, text, True):
            self.last[category] = text

    @voice.command(name="status", description="Show voice connection and queue status")
    async def status(self, ctx):
        if not await self.authorized(ctx):
            return
        vc = ctx.guild.voice_client
        connected = bool(vc and vc.is_connected())
        await ctx.respond(f"Connected: {connected}; pending: {self.queue.qsize()}; "
                          f"connecting/changing: {self.connection_lock.locked()}; "
                          f"working: {bool(self.worker and not self.worker.done())}.", ephemeral=True)

    async def social_play(self, vc, category):
        """Best-effort cached speech during an explicit connection transition."""
        channel_id, epoch = vc.channel.id, self.epoch
        choices = list(SAYINGS[category])
        random.shuffle(choices)
        choices.sort(key=lambda text: text == self.last.get(category))
        try:
            async with asyncio.timeout(10):
                async with self.playback_lock:
                    for text in choices:
                        try:
                            data, _ = await asyncio.to_thread(self.cache.get, text, False, True)
                        except (AudioError, OSError):
                            continue
                        if not self.still_valid(vc, channel_id, epoch):
                            return
                        await self.play_audio(vc, data)
                        self.last[category] = text
                        return
        except Exception as exc:
            log.warning("AA-Voice social playback skipped (%s)", type(exc).__name__)

    async def enqueue(self, ctx, vc, text, permanent):
        if self.queue.full():
            await ctx.respond("Queue is full. Try again shortly.", ephemeral=True)
            return False
        self.queue.put_nowait((ctx, vc, vc.channel.id, self.epoch, text, permanent))
        if not self.worker or self.worker.done():
            self.worker = asyncio.create_task(self.run_queue())
        await ctx.respond("Announcement queued.", ephemeral=True)
        return True

    def still_valid(self, vc, channel_id, epoch):
        return (epoch == self.epoch and vc.is_connected() and vc.channel is not None
                and vc.channel.id == channel_id)

    async def run_queue(self):
        while not self.queue.empty():
            ctx, vc, channel_id, epoch, text, permanent = self.queue.get_nowait()
            try:
                if not self.still_valid(vc, channel_id, epoch):
                    continue
                data, hit = await asyncio.to_thread(self.cache.get, text, permanent)
                if not self.still_valid(vc, channel_id, epoch):
                    continue
                async with self.playback_lock:
                    if not self.still_valid(vc, channel_id, epoch):
                        continue
                    await self.play_audio(vc, data)
                log.info("AA-Voice playback completed (cache_hit=%s)", hit)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                log.warning("AA-Voice announcement failed (%s)", type(exc).__name__)
                if self.still_valid(vc, channel_id, epoch):
                    try:
                        await ctx.followup.send("Announcement failed. Check TTS connectivity, "
                                                "voice profile, or voice playback logs.", ephemeral=True)
                    except Exception:
                        log.warning("AA-Voice could not report announcement failure")
            finally:
                self.queue.task_done()

    async def play_audio(self, vc, data):
        loop = asyncio.get_running_loop()
        finished = loop.create_future()

        def resolve(error):
            if not finished.done():
                if error:
                    finished.set_exception(AudioError("Discord playback failed"))
                else:
                    finished.set_result(None)

        def after(error):
            if not loop.is_closed():
                loop.call_soon_threadsafe(resolve, error)

        source = discord.FFmpegPCMAudio(io.BytesIO(data), pipe=True)
        try:
            vc.play(source, after=after)
        except Exception:
            source.cleanup()
            raise
        try:
            await asyncio.wait_for(finished, timeout=75)
        except (asyncio.TimeoutError, asyncio.CancelledError):
            vc.stop()
            raise


def setup(bot):
    bot.add_cog(VoiceCog(bot))
