#!/usr/bin/env bash
set -euo pipefail
src=$(cd "$(dirname "$0")" && pwd)
cd /home/allianceserver/myauth
py=/home/allianceserver/venv/auth/bin/python
authpython() { sudo -u allianceserver env DJANGO_SETTINGS_MODULE=myauth.settings.local "$py" "$@"; }
supervisorctl status authbot | grep -w RUNNING
pkg=$(authpython -c 'import aa_voice, pathlib; print(pathlib.Path(aa_voice.__file__).resolve().parent)')
[[ "$pkg" == /home/allianceserver/*/aa_voice ]]
hook="$pkg/auth_hooks.py"
ping="$pkg/cogs/ping.py"
if [[ -e "$ping" || -L "$ping" ]]; then echo "Ping module already present. Stopping."; exit 1; fi
backup=$(mktemp -d /root/patrick-ping.XXXXXXXX)
echo "Backup: $backup"
cp -a "$hook" "$backup/auth_hooks.py"
"$py" - "$hook" "$backup/new.py" <<'PY'
import sys, pathlib, re
source = pathlib.Path(sys.argv[1]).read_text()
edited, count = re.subn(r"""return\s+\[\s*['"]aa_voice\.cogs\.voice['"]\s*,?\s*\]""",
                        'return ["aa_voice.cogs.voice", "aa_voice.cogs.ping"]', source)
if count != 1 or "aa_voice.cogs.ping" in source:
    sys.exit("Unexpected hook layout. No changes made.")
pathlib.Path(sys.argv[2]).write_text(edited)
PY
restarted=0
rollback() {
    trap - EXIT
    cp -a "$backup/auth_hooks.py" "$hook"
    rm -f "$ping"
    echo "Restored prior files."
    if (( restarted )); then supervisorctl restart authbot; fi
}
trap rollback EXIT
install -m 644 -o allianceserver -g "$(id -gn allianceserver)" "$src/aa_voice/cogs/ping.py" "$ping"
cat "$backup/new.py" > "$hook"
authpython manage.py check
authpython - <<'PY'
import django, discord, asyncio
django.setup()
from aa_voice.auth_hooks import register_cogs
from aa_voice.cogs.ping import setup
assert "aa_voice.cogs.ping" in register_cogs()
async def check():
    bot = discord.Bot()
    setup(bot)
    assert bot.pending_application_commands[0].to_dict()["options"][0]["name"] == "ping"
    await bot.close()
asyncio.run(check())
PY
restarted=1
supervisorctl restart authbot
sleep 5
supervisorctl status authbot | grep -w RUNNING
trap - EXIT
echo 'Check /patrick ping in Discord.'
