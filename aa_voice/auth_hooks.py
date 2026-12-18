from allianceauth import hooks


@hooks.register("discord_cogs_hook")
def register_cogs():
    return ["aa_voice.cogs.voice", "aa_voice.cogs.ping"]
