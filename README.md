# AA-Voice 0.1.0a4

Alliance Auth DiscordBot extension for remote Chatterbox speech and cached voice announcements. No separate bot, PyTorch installation, LLM calls, recording or listening.

## Commands

- `/voice join`: join the caller's regular voice channel.
- `/voice say text`: speak up to 180 characters, caching identical requests.
- `/voice play category`: play one of 20 original sayings in 10 categories.
- `/voice stop`: stop playback and discard pending requests.
- `/voice leave`: clear pending work and disconnect.
- `/voice status`: connection and queue status.

One configured guild and bot process. Administrators and explicitly configured Discord role IDs only. Playback and control require the caller to be in the bot's channel. Maximum five queued requests plus one active.

## Prerequisites

Python 3.12+, Alliance Auth and Alliance Auth DiscordBot with PyCord voice support. FFmpeg and libopus0 must be available on the bot host. Known deployment preflight: Alliance Auth 5.7.1, DiscordBot 5.0.1, PyCord 2.8.1, PyNaCl 1.6.2, davey 0.1.5. Do not install discord.py alongside PyCord or upgrade unrelated dependencies. Live Discord playback still requires verification.

Chatterbox must expose its existing speech API through a private loopback tunnel. On the GPU host bind to 127.0.0.1:8000. Use a dedicated SSH account restricted to remote forwarding and 127.0.0.1:18004 on the bot host. Example foreground test:

    ssh -NT -o ExitOnForwardFailure=yes -o ServerAliveInterval=30 -o ServerAliveCountMax=3 -R 127.0.0.1:18004:127.0.0.1:8000 tts-tunnel@HOST

For persistent operation supervise SSH with automatic reconnection. Do not expose Chatterbox publicly; its synthesis endpoint is unauthenticated and local trusted processes can access the tunnel.

On the bot host:

    ss -ltn '( sport = :18004 )'
    curl -fsS http://127.0.0.1:18004/health
    curl -fsS http://127.0.0.1:18004/voices

## Install from Git

Example for an existing Auth deployment with the allianceserver service account. Run as a privileged operator. Adjust paths for other installations. Existing voice dependencies must already be installed. No migrations required.

    git clone https://github.com/p8reit/AA-Voice.git /opt/aa-voice
    chown -R allianceserver:"$(id -gn allianceserver)" /opt/aa-voice
    cd /opt/aa-voice
    PY=/home/allianceserver/venv/auth/bin/python
    sudo -u allianceserver "$PY" -m unittest discover -s tests -v
    sudo -u allianceserver "$PY" -m compileall -q aa_voice
    sudo -u allianceserver "$PY" -m pip install --no-deps --no-build-isolation .
    install -d -m 0700 -o allianceserver -g "$(id -gn allianceserver)" /var/lib/aa-voice
    sudo -u allianceserver "$PY" -m pip check

Requires existing setuptools >=68 and wheel for local builds. To update, run a fast-forward-only git pull as the repository owner, rerun tests and reinstall from the checkout.

## Configuration

Back up the existing Alliance Auth local.py before editing. Add once:

    INSTALLED_APPS = [*INSTALLED_APPS, "aa_voice"]
    AA_VOICE_ROOT = "/var/lib/aa-voice"
    AA_VOICE_TTS_URL = "http://127.0.0.1:18004/v1/audio/speech"
    AA_VOICE_PROFILE = "default"
    AA_VOICE_REVISION = "v1"
    AA_VOICE_TIMEOUT = 30
    AA_VOICE_ROLE_IDS = []

The cog uses the existing DISCORD_GUILD_ID setting. Add numeric Discord FC role IDs only after initial testing. Ensure the bot has View Channel, Connect and Speak in the test voice channel, and Voice States intent. Use an original or authorized cartoon-style reference recording named patrick.wav in the Chatterbox host's data/voices directory. Verify /voices lists it before switching AA_VOICE_PROFILE to patrick. Bump the revision whenever the model, voice reference or synthesis configuration changes, then preload again. Never commit audio references or generated audio.

## Playback performance

Playback settings (defaults shown):

    AA_VOICE_CLIP_SPEED = 1.20
    AA_VOICE_SAY_SPEED = 1.25
    AA_VOICE_OPUS_BITRATE = 48
    AA_VOICE_LOG_TIMINGS = True

Speed is a finite number between 0.75 and 2.0; use 1.0 to disable the FFmpeg
atempo filter. Bitrate is an integer between 16 and 128 kbps. PyCord's
encoder is initialized in voice mode on the first playback of a new voice
client; restart AuthBot and rejoin to apply changed settings. These controls
do not change the TTS payload, existing WAVs, or cache keys. No preload
is required for a playback-speed change.

INFO timing records report queue_ms (enqueue to prepare), prepare_ms (cache
lookup plus any synthesis and HTTP transfer), player_submit_ms (FFmpeg
creation and PyCord play call), and total_submit_ms (enqueue to play call
return). These are not measurements of the first audible packet. Logs include
clip/say, cache hit, configured tempo and encoder bitrate, not announcement
text. Playback remains serialized; GPU prefetch and model changes are not
part of this release.

## Optional dedicated voice UDP ports

Normally leave both settings unset to use native PyCord ephemeral ports. If a provider's inbound firewall drops UDP replies (verified by a fixed-port STUN A/B/A test), use a small explicit range outside the host's automatic ephemeral range:

    AA_VOICE_UDP_PORT_MIN = 62000
    AA_VOICE_UDP_PORT_MAX = 62015

Allow inbound UDP 62000–62015 in the provider firewall and retain all existing security rules. Choose unused ports outside the host ephemeral range; verify with sysctl net.ipv4.ip_local_port_range and ss -lunp. The selected socket binds before Discord IP discovery, including replacement sockets on reconnect. No broad ephemeral allowance or global sysctl change. Prefer stateful OS filtering for unsolicited inbound UDP; do not open a large range. The optional mode accepts 1–16 unprivileged ports, tries the next one if busy, and never falls back to an unapproved port.

This adapter uses PyCord 2.8.1's private VoiceConnectionState._create_socket and public channel.connect(cls=...) extension point. Other PyCord versions are deliberately rejected in fixed-port mode until reviewed and tested. Default behavior remains unchanged when both settings are absent. Check AuthBot stdout for AA-Voice UDP bound to local port and monitor metadata with tcpdump -ni eth0 'udp portrange 62000-62015'. Live Discord handshake, idle persistence, playback, reconnect and port release must be verified on the actual server. If all ports are occupied, socket creation logs an error; the native handshake may time out.

Rollback: remove both settings, restart only AuthBot, remove the provider's dedicated UDP allow rule when no longer needed. Do not change host-wide ephemeral port allocation.

## PyCord 2.8.1 member-disconnect hotfix

In dedicated UDP mode, the custom voice client also guards PyCord's private
`_remove_ssrc` method against the missing audio receiver in playback-only
clients. Without this guard, a member leaving after speaking can crash the
voice websocket poller while the bot appears connected. Both SSRC maps are
cleaned; actual receiver cleanup is retained if a receiver is present.
Playback commands are also rejected during any join/leave transition.
This hotfix applies to the dedicated UDP client only; the unconfigured native
client remains unchanged. Verify with a member speaking, leaving and rejoining
while Patrick stays connected, then play another announcement. This is
separate from UDP discovery failures and does not change synthesis or caching.

## Smoke test

    cd /home/allianceserver/myauth
    PY=/home/allianceserver/venv/auth/bin/python
    sudo -u allianceserver "$PY" manage.py check
    sudo -u allianceserver "$PY" manage.py voice_preload --category hello
    sudo -u allianceserver "$PY" manage.py voice_preload --category hello

The first preload should generate two sayings; the second should report cached. After verification, restart only AuthBot:

    supervisorctl restart authbot
    supervisorctl status authbot
    supervisorctl tail -10000 authbot stderr

Join a test channel, run /voice join, /voice play hello, /voice say with unique text, repeat that exact text and check for cache_hit=True in logs. Confirm audible playback, stop, leave, access restrictions and existing bot commands. Once working, preload all sayings with manage.py voice_preload while the bot is idle. Verify offline cached playback by temporarily stopping the tunnel and then restoring it.

## Cache and limitations

Validated PCM WAV with atomic writes. SHA-256 keys include the full request and revision. Permanent sayings live in library/; dynamic recordings in cache/ have a 128 MiB oldest-written-first cap. No TTL. Old permanent revisions can be cleaned manually when stopped. No text in normal playback logs; restrict storage permissions and avoid sensitive speech. No automatic events, cross-process cache locking, priority scheduling, idle disconnect or admin GUI. Avoid concurrent preload and bot playback. A stopped announcement may finish remote synthesis and be cached but should not play. No model auto-load/unload. No voice recording. A local mock HTTP test and cache regression tests do not prove live Discord interoperability.

## Rollback

Disconnect the bot from voice, restore the settings backup (or remove only the app and AA_VOICE settings), restart authbot, optionally uninstall aa-voice. Keep the audio cache if desired. No changes to existing database schema, Auth core or Chatterbox source.

## Benchmarks

Run `manage.py voice_benchmark --attempts 3` from the Auth virtualenv when
Patrick is idle. This bypasses the recording cache and measures the real
private HTTP speech API, without changing stored clips. See
[GPU qualification](docs/gpu-qualification.md) for isolated conditioning,
precision and Turbo experiments on Gamer.

## Development

    python -m unittest discover -s tests -v
    python -m compileall -q aa_voice

See AGENTS.md for the development contract.
