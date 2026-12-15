# AA-Voice development contract

Keep AuthBot extension isolated; do not modify Alliance Auth core or Patch Notes rendering or deployment configuration. No additional runtime dependencies without need. Never commit credentials, generated audio or reference recordings. Test using `python -m unittest discover -s tests -v`. Distinguish mocked and live Discord/GPU checks. Keep commands restricted to a configured guild and authorized roles. Keep the TTS endpoint on a private loopback tunnel. Cache revision must change when the voice reference or model changes. Update tests and README when command or API behavior changes.

## 2026-12-13: provider UDP workaround

The provider firewall's UDP return handling was isolated by a STUN A/B/A test at local UDP 62000 (0/3, 3/3, 0/3 with the allow rule removed/added/removed). Do not diagnose this as TTS or DAVE failure: Discord previously timed out at IP discovery. Retain provider firewall; optional AA-Voice-only 62000–62015 binding uses a custom PyCord 2.8.1 state. Review the private socket creation hook before upgrading PyCord. Never modify site-packages or the global ephemeral port range. Live Discord acceptance is outstanding.

## 2026-12-14: voice poller crash

Production traceback identifies PyCord 2.8.1 VoiceClient._remove_ssrc line 320: a playback-only client has a MISSING receiver; client_disconnect raises AttributeError and ends _poll_ws. Guard receiver cleanup in the existing dedicated UDP subclass, preserve both SSRC map removals, and reject playback during connection changes. Keep the hotfix independent of synthesis/performance changes. Live member-disconnect regression required.

## 2026-12-15: social and memory increments

Social MVP commit 6cca6f0 passed 32 tests and user-reported live acceptance; merged at a235f38. PyCord 2.8.1 start_recording explicitly warns DAVE reception is broken; do not change production voice dependencies. Persistent memory MVP is exact-match, administrator-taught shared responses only, with no raw transcript collection. Run migrations and isolated database checks before live acceptance. Keep queued speech authorization and connection epoch validation across asynchronous lookups. Dynamic WAV cache remains bounded; selection counts are queue counts, not completed playback.
