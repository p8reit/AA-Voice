"""Run in isolation with python -m tests.check_ping or PYTHONPATH=. python tests/check_ping.py."""
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import discord
from django.conf import settings

settings.configure(DISCORD_GUILD_ID=123, AA_VOICE_ROLE_IDS=[7])
from aa_voice.cogs.ping import PatrickPing, setup


class PingTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.ctx = Mock(respond=AsyncMock(), defer=AsyncMock())
        self.ctx.guild.id = 123
        self.ctx.author.guild_permissions.administrator = False
        self.ctx.author.roles = [SimpleNamespace(id=7)]
        self.channel = Mock(spec=discord.TextChannel)
        self.channel.guild = self.ctx.guild
        self.channel.send = AsyncMock()
        self.role = Mock(id=42, guild=self.ctx.guild, mentionable=True, mention="<@&42>")
        self.role.is_default.return_value = False
        self.channel.permissions_for.return_value.mention_everyone = False

    async def invoke(self, message="Form up", audience=None, role=None):
        await PatrickPing.ping.callback(PatrickPing(), self.ctx, self.channel, message, audience, role)
        self.assertTrue(self.ctx.respond.await_args.kwargs["ephemeral"])

    async def test_registration(self):
        bot = discord.Bot()
        setup(bot)
        group = bot.pending_application_commands[0]
        self.assertEqual(group.guild_ids, [123])
        self.assertEqual(group.to_dict()["options"][0]["name"], "ping")
        await bot.close()

    async def test_plain(self):
        await self.invoke("<@123> <@&42>")
        self.assertEqual(self.channel.send.await_args.args[0], "<@123> <@&42>")
        self.assertEqual(self.channel.send.await_args.kwargs["allowed_mentions"].to_dict(), {"parse": []})

    async def test_role(self):
        await self.invoke(role=self.role)
        self.assertEqual(self.channel.send.await_args.args[0], "<@&42> Form up")
        self.assertEqual(self.channel.send.await_args.kwargs["allowed_mentions"].to_dict(),
                         {"roles": [42], "parse": []})

    async def test_broadcast(self):
        self.channel.permissions_for.return_value.mention_everyone = True
        for target in ("here", "everyone"):
            await self.invoke(audience=target)
            sent = self.channel.send.await_args
            self.assertEqual(sent.args[0], f"@{target} Form up")
            self.assertEqual(sent.kwargs["allowed_mentions"].to_dict(), {"parse": ["everyone"]})

    async def test_rejections(self):
        await self.invoke(" ")
        await self.invoke(audience="everyone")
        await self.invoke(audience="here", role=self.role)
        self.role.mentionable = False
        await self.invoke(role=self.role)
        self.channel.permissions_for.return_value.mention_everyone = True
        await self.invoke("@everyone", audience="here")
        self.channel.permissions_for.return_value.send_messages = False
        await self.invoke()
        self.channel.permissions_for.return_value.send_messages = True
        self.ctx.author.roles = []
        await self.invoke()
        self.ctx.author.guild_permissions.administrator = True
        self.channel.guild = SimpleNamespace(id=999)
        await self.invoke()
        self.channel.send.assert_not_awaited()


if __name__ == "__main__":
    unittest.main()
