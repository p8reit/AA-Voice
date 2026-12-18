"""Guild-only text announcements, independent of voice playback."""
import discord
from discord.ext import commands
from django.conf import settings


class PatrickPing(commands.Cog):
    patrick = discord.SlashCommandGroup(
        "patrick", "Patrick announcements", guild_ids=[int(settings.DISCORD_GUILD_ID)]
    )

    @patrick.command(name="ping", description="Send a message or ping to a text channel")
    async def ping(
        self, ctx,
        channel: discord.Option(discord.TextChannel, "Destination channel"),
        message: discord.Option(str, "Announcement text", min_length=1, max_length=1900),
        audience: discord.Option(str, "Optional broadcast", choices=["here", "everyone"], default=None),
        role: discord.Option(discord.Role, "Optional role instead of a broadcast", default=None),
    ):
        async def reply(text):
            await ctx.respond(text, ephemeral=True)

        guild = ctx.guild
        if (not guild or guild.id != int(settings.DISCORD_GUILD_ID)
                or not isinstance(channel, discord.TextChannel) or channel.guild.id != guild.id):
            return await reply("Select a text channel in this server.")
        author = ctx.author
        roles = {int(r) for r in getattr(settings, "AA_VOICE_ROLE_IDS", [])}
        if not (author.guild_permissions.administrator or any(r.id in roles for r in author.roles)):
            return await reply("Only Patrick operators can send announcements.")
        if audience and role:
            return await reply("Choose either a role or a broadcast.")
        if audience not in (None, "here", "everyone"):
            return await reply("Invalid broadcast.")
        if role and (role.guild.id != guild.id or role.is_default()):
            return await reply("Select a regular role in this server.")
        message = message.strip()
        if not message or len(message) > 1900:
            return await reply("Enter 1 to 1900 characters.")
        if "@everyone" in message or "@here" in message:
            return await reply("Use the audience option for @here or @everyone.")
        for name, member in (("You", author), ("Patrick", guild.me)):
            perms = channel.permissions_for(member)
            if not (perms.view_channel and perms.send_messages):
                return await reply(f"{name} need permission to view and send in that channel.")
            if (audience or (role and not role.mentionable)) and not perms.mention_everyone:
                return await reply(f"{name} need Mention Everyone permission there for this ping.")

        prefix = f"@{audience} " if audience else (f"{role.mention} " if role else "")
        mentions = discord.AllowedMentions(
            everyone=bool(audience), roles=[role] if role else False,
            users=False, replied_user=False,
        )
        await ctx.defer(ephemeral=True)
        try:
            sent = await channel.send(
                f"{prefix}{message}\n— <@{author.id}>", allowed_mentions=mentions,
            )
        except discord.Forbidden:
            return await reply("Discord denied Patrick access to that channel.")
        except discord.HTTPException:
            return await reply("Delivery could not be confirmed. Check the channel before retrying.")
        await reply(f"Posted in {channel.mention} · {sent.jump_url}")


def setup(bot):
    bot.add_cog(PatrickPing())
