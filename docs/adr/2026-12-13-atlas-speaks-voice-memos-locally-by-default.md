# Atlas speaks voice memos locally by default with Kokoro-82M ONNX

Status: accepted (2026-12-13). Amends `2026-11-04-atlas-speaks-voice-memos-with-deepgram-aura-2.md`.

A self-hosted user already talks to Atlas for free on their own computer (`2026-12-07-settings-speech-chooses-how-atlas-hears-the-user.md`), yet voice memos still required a paid `DEEPGRAM_API_KEY` and refused to play without one.

## Decision

- **Local Kokoro-82M ONNX is the free, private default for self-hosted profiles.** `atlas/tts_models.py` pins the `kokoro-v1.0.fp16.onnx` weights (177 MB; the int8 file, 92 MB, until 2026-12-25), `voices-v1.0.bin` (28 MB), and `hexgrad/misaki` US/UK English lexicons (12.6 MB total) by exact byte size and SHA-256. `atlas/local_tts.py` downloads them into `models/tts/kokoro-82m-onnx/`, phonemizes English text in pure Python (no GPL `espeak-ng`), runs CPU inference via Atlas's existing `onnxruntime` + `numpy`, and encodes to MP3 via bundled PyAV (`av`). It runs identically on macOS, Linux, Windows, and Docker with zero new runtime dependencies.
- **Prefetch on first voice memo, zero startup bloat.** Atlas does not download Kokoro weights on fresh startup; instead it starts a silent background prefetch the first time Atlas sends a `voice_memo: true` message (or when segments are queried), and downloads on demand if Play is pressed before prefetch completes. Users can also download, cancel, or delete the weights in Settings › Models › Audio.
- **The larger weights, because the int8 file is slower than speech on many computers (2026-12-25).** Its `ConvInteger` steps run on about one core. The file named `fp16` keeps 8-bit weights in part of the model and 32-bit floats in the rest, and makes the same speech about three times as fast. A profile that has the int8 file keeps speaking with it, offline too, until the next memo or Read aloud has fetched and checked the new one; the int8 file goes once the new one has loaded. The full `kokoro-v1.0.onnx` (326 MB) is no faster and was not worth the download.
- **Optional OpenAI-compatible local TTS server (`voice.tts_server`).** `atlas/integrations/tts_server.py` connects to any local server implementing `POST /v1/audio/speech` (such as Voicebox, Qwen3-TTS, mlx-audio, or Kokoro-FastAPI), validated via a short audio probe before saving. Its optional API key is kept in `keys.env` under `TTS_SERVER_API_KEY`.
- **Deepgram Aura-2 stays supported without breaking existing profiles.** Profiles with `DEEPGRAM_API_KEY` and no explicit `voice.tts_model` keep Deepgram Aura-2 automatically; saving a Deepgram STT key on a profile using the local TTS default pins `voice.tts_model: kokoro-82m-onnx` so restarts do not silently switch to paid cloud TTS. Local and local-server memos cost $0 and skip `allowances.reserve()`, while keeping length-only trace records (`paid_calls`).
- **Settings › Models › Audio (`Voice memos` section).** Users pick between Kokoro 82M (with 8 curated US/UK voices), a configured local TTS server, and Deepgram Aura-2 (with its 6 voices when a Deepgram key is present).

## Considered options

- **Bundling Voicebox / PyTorch / MLX Qwen3-TTS directly in Atlas:** adds 2–4 GB of runtime dependencies and breaks cross-platform CPU installs; supporting Voicebox and Qwen3-TTS through the standard `/v1/audio/speech` local server bridge gives power users voice cloning and 23 languages with zero default bloat.
- **`kokoro-onnx` or `misaki[en]` with `espeak-ng`:** pulls in GPLv3 `espeak-ng` and `phonemizer`, conflicting with Atlas's default Apache-2.0 install policy (the same boundary that keeps GPLv2 `pillow-heif` optional). Pure-Python lookup over Apache-2.0 `misaki` gold/silver lexicons plus deterministic fallback rules stays 100% Apache-2.0.
- **Live voice calls:** still out of scope per existing founder decision.
