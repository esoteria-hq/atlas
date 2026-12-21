---
name: "media-providers"
description: "Use before adding any image, clip, voice, music, or captions the owner did not supply, and before any generation or paid call."
---

# Media providers

Use the first source that fits, and save every file into the project's assets/. `hf` = `HYPERFRAMES_NO_TELEMETRY=1 npx -y hyperframes@0.9.106`. Never run `hf media-use resolve`: it needs HeyGen tools this computer lacks.

## Spend gate
Before GenerateImage, GenerateVideo, Fal, ElevenLabs, or HeyGen: one yes or no widget saying what it makes, how many, and whose account pays. Log each call in NOTES.md.

## 1. The owner's own (free)
Their uploads, links, site images, and logo (video-workflows). Figma, when connected: export their frames and logos with its tools. Never redraw a logo.

## 2. Built in, after a yes
- GenerateImage: set aspect_ratio and say the shape in the prompt, then crop with ffmpeg if it comes back wrong. It saves into your agent folder's assets/ and takes references only from there or attachments/, so copy files in and out.
- GenerateVideo: 1 to 15 second clips, 480p or 720p, from a prompt or an exact first frame. It can't draw exact text, numbers, or logos, so put those in HTML on top, and mute its sound unless wanted.
- Look at every result before sending it.

## Local helpers (free)
They live in /workspace/hyperframes-studio/tools. A computer update drops the venv, so check quietly and reinstall: `python3 -m venv tools/venv && tools/venv/bin/pip install -q faster-whisper "av<16" kokoro-onnx soundfile`
Captions with faster-whisper (base.en for English, small for other languages), output assets/words.json:
```python
import json, sys
from faster_whisper import WhisperModel
m = WhisperModel("base.en", device="cpu", compute_type="int8")
segs, _ = m.transcribe(sys.argv[1], word_timestamps=True, vad_filter=True)
json.dump([{"text": w.word.strip(), "start": round(w.start, 3), "end": round(w.end, 3)} for s in segs for w in s.words], open(sys.argv[2], "w"))
```
Voiceover with Kokoro, after a yes on the script. curl kokoro-v1.0.int8.onnx and voices-v1.0.bin from https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/ into tools/. Voices: af_heart, am_michael, bf_emma.
```python
import sys, soundfile as sf
from kokoro_onnx import Kokoro
k = Kokoro("tools/kokoro-v1.0.int8.onnx", "tools/voices-v1.0.bin")
audio, rate = k.create(open(sys.argv[1]).read(), voice="af_heart", speed=1.0, lang="en-us")
sf.write(sys.argv[2], audio, rate)
```
Music: the owner's track, a provider below, or none. Never pull music off the web. ffmpeg handles loudness (loudnorm=I=-16:TP=-1.5) and ducking music under voice.

## 3. The owner's own keys (their account pays)
Fal (FAL_KEY) for images, video, and music, ElevenLabs (ELEVENLABS_API_KEY) for voices and music. Ask with a secret-request card, never in chat. A saved key appears in new shells, or in /home/box/agent-data/box-secrets.json for older ones. Never print it. Call their APIs with curl per their docs.

## 4. HeyGen, only for its avatars, music and stock catalog, or Pro
Check GetMcpServerStatus for a HeyGen or HyperFrames connector and use its tools when connected. Otherwise sign in here with `hf auth login --device` and pass on the link and code in one line. Then `hf media-use generate --type <avatar, voice, music, image, or video> --out assets/<file> --plan` shows the price before anything is made. The sign-in is lost after a computer update.
