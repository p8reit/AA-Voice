# GPU latency qualification (Gamer)

This is an experiment, not a production model change. The pinned image has
Chatterbox 0.1.6 and PyTorch 2.6.0+cu124. The live GPU was reported as an RTX
4060 (8 GiB), with FP32 weights. No GPU is available to the development
sandbox. Do not load a second model alongside the running service.

## Baseline from RackNerd

After installing the performance branch into the Auth venv, while the bot is
idle:

    cd /home/allianceserver/myauth
    sudo -u allianceserver /home/allianceserver/venv/auth/bin/python manage.py voice_benchmark --attempts 3

The command bypasses the local WAV cache and reports individual HTTP timing,
audio duration, real-time factor and medians as JSON. It makes real synthesis
requests; do not run it during active fleet voice use. It does not write cache
files or change model configuration.

## Measured RackNerd baseline (2026-12-14)

Operator reported successful deployment of AA-Voice 0.1.0a4 and live new
sayings, with profile patrick_v2 and cache revision v3. Three uncached HTTP
requests per case (9/9 successful):

| Case | Median HTTP seconds | Median audio seconds | Median RTF |
| --- | ---: | ---: | ---: |
| Short | 2.534247 | 1.80 | 1.473399 |
| Medium | 3.842842 | 3.20 | 1.200888 |
| Long | 9.822459 | 8.40 | 1.169340 |

These are end-to-end API measurements, not isolated GPU times. Medians of
duration, latency and individual RTF ratios are computed separately.

A second remote test held the reference, temperature and exaggeration fixed,
with seeds 1001–1003, testing CFG 0.50, 0.25 and 0.00 in that fixed order
within each trial. Reported medians:

| Case | CFG | Success | Latency (s) | Audio (s) | RTF |
| --- | ---: | ---: | ---: | ---: | ---: |
| Short | 0.50 | 3/3 | 2.921 | 2.120 | 1.397 |
| Short | 0.25 | 3/3 | 2.604 | 1.800 | 1.408 |
| Medium | 0.50 | 3/3 | 4.346 | 3.360 | 1.324 |
| Medium | 0.25 | 3/3 | 5.500 | 4.200 | 1.263 |
| Short | 0.00 | 0/3 | — | — | — |
| Medium | 0.00 | 0/3 | — | — | — |

Decision: retain CFG 0.50. Reduced guidance did not consistently improve
latency or RTF; disabling guidance failed every request. Underlying HTTP
status/body was not captured, and fixed trial order and small sample size
limit causal conclusions. No change to synthesis settings or cache revision.
Do not repeat failing CFG=0 requests just for performance testing.

Gamer is currently inaccessible to the operator. Continue measuring cached
and uncached playback stages from RackNerd; isolated model qualification
remains blocked by lack of host access. Do not add concurrent playback
or prefetch until the audio-player teardown lifecycle is hardened and tested.

## Isolated GPU tests

Copy tools/benchmark_gpu.py to Gamer (or clone the performance branch into a
separate checkout there). Check the actual voice profile via /voices; use the
corresponding reference WAV in /voices. Verify the compose project and image
match the existing Gamer service before stopping anything.

Use a controlled maintenance window: stop only the Chatterbox service, run
one disposable container at a time using the existing image (no build, no
dependency changes, no service ports), then start the original service and
check health and a synthesis request. Cached announcements remain usable while
the TTS service is stopped. The /voices mount stays read-only. Model downloads
may use the existing model volume; Turbo may need a separate model download or
Hugging Face access. Do not upgrade production dependencies to make it work.

Example from the existing compose checkout on Gamer, assuming the script is
available at /root/benchmark_gpu.py, the selected voice is patrick_v2 and the
existing project is aa-voice-tts:

    cd /root/services/chatterbox-tts
    docker compose -p aa-voice-tts -f docker-compose.yml -f docker-compose.gpu.yml ps
    docker compose -p aa-voice-tts -f docker-compose.yml -f docker-compose.gpu.yml stop chatterbox

For each variant, execute the following, substituting flags:

    docker compose -p aa-voice-tts -f docker-compose.yml -f docker-compose.gpu.yml run --rm --no-deps -T --entrypoint python3 chatterbox - --reference /voices/patrick_v2.wav --precision native < /root/benchmark_gpu.py

Variants, each a fresh process:

- Original, native defaults.
- Original, native defaults plus --cache-conditioning.
- Original, --precision fp32 (explicit TF32 disabled).
- Original, --precision tf32 --cache-conditioning.
- Original, --precision fp16 --cache-conditioning.
- Original, --precision bf16 --cache-conditioning.
- Turbo, --model turbo --precision native (only if import and model download work).
- Turbo, --model turbo --precision native --cache-conditioning (only if supported).

Restore service even if experiments fail:

    docker compose -p aa-voice-tts -f docker-compose.yml -f docker-compose.gpu.yml start chatterbox
    curl -fsS http://127.0.0.1:8000/health

The script reports GPU synchronized generation time, validation/encoding time,
audio duration, RTF and peak allocated/reserved CUDA memory. Model loading and
one warmup are reported/excluded separately. The same reference, texts and
seed schedule are used; Turbo deliberately uses different CFG/exaggeration
controls where supported. Optional --save-dir requires a separate writable
bind mount to audition samples. No automatic selection is made on speed alone.

## Candidate promotion

First qualify native vs cached conditioning for the same original model,
then compare explicit FP32 vs TF32 using identical conditioning settings.
Compare FP16/BF16 only after native and TF32; autocast may cause unsupported
operations or broken audio. Verify all generated WAVs using existing server
validation, listen for intelligibility and voice similarity, and require
successful runs with VRAM headroom. Report failures rather than silently
falling back. If Turbo is unavailable in the pinned image, qualify a separate
image later; do not change the shared podcast server to accommodate it.

For a future production cache, start with one last-used reference only,
under the existing model lock; identify it by model instance, resolved path,
file identity/mtime/size and conditioning parameters (including exaggeration).
Keep the built-in voice conditioning separately; clear state on unload/reload
and failure. Requalify A/B/A reference changes, default voice restoration,
reference replacement and concurrent requests. Do not enable cached mode
until the exact installed package is verified. Do not use a global mutable
conditioning cache outside the lock.

Changing the synthesis model or conditioning/precision policy requires a new
AA_VOICE_REVISION and rebuilt voice library only after acceptance. Tempo-only
changes do not. Prefetch and streaming remain separate work after playback
lifecycle hardening and measured inference bottlenecks.

## Turbo qualification result (2026-12-14)

Gamer RTX 4060, Chatterbox 0.1.6 / Torch 2.6.0+cu124, native precision,
isolated Turbo model with reference audio: nine successful trials.

| Case | Median generation + validation/encode (s) | Median audio (s) | Median RTF | Median peak reserved MiB |
| --- | ---: | ---: | ---: | ---: |
| Short | 1.12986 | 2.16 | 0.49555 | 4482 |
| Medium | 1.69092 | 3.16 | 0.51352 | 4558 |
| Long | 3.90336 | 6.96 | 0.51632 | 4742 |

First model load including download was 405 seconds. Original service was
restored and synthesis ready. Remote standard baseline and local Turbo
benchmark are different measurement boundaries; not a controlled speedup
comparison. Voice similarity, cached startup and live Discord remain gates.

### Isolated model selection

tools/prepare_chatterbox_model.py creates a separate read-only server overlay
and Compose override from the exact installed upstream server source.
It refuses unexpected source anchors and never edits the upstream checkout.
Only add the override to Patrick's aa-voice-tts project, never the podcast
project. CHATTERBOX_MODEL defaults to standard; turbo uses the qualified
public generate signature with CFG and exaggeration zero where supported.
Advanced generation mode is rejected for Turbo. Existing API model field
remains chatterbox; /health exposes model_variant. No dependencies, model
weights, voice references, firewall or tunnel changes.

Run generator tests using python3 -m unittest discover -s tests -p
'test_model_overlay.py' -v. Validate the overlay with Compose config before
recreating the service. Use the existing image and model volume; never run
two GPU models concurrently. Omit the third Compose file and force-recreate
the original service to roll back. Use a distinct AA_VOICE_REVISION for
Turbo after audition and API checks, and rebuild the library. Restore the old
revision if reverting. No automatic model fallback.
