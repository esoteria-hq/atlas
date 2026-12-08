# Settings › Speech chooses how Atlas hears the user

Status: accepted (2026-12-07; updated 2026-12-08 on top of the local-speech default and voice
detector). Amends `2026-12-07-atlas-hears-the-user-on-their-own-computer-by-default.md`.

A self-hosted user should pay nothing extra to talk to Atlas, and a user who already pays a speech
company should be able to use it. The engine knew one local model and Deepgram, chosen in
config.yaml and read as the engine started.

## Decision

- **One list of speech models, local and cloud, one shape.** `speech_models.CHOICES` holds
  `LocalSpeechModel`s (id, name, pinned weights, English or many languages) and `CloudModel`s
  (id, name, the provider's own model name, and a `SpeechProvider`: its key's name and where the
  user makes one). Settings › Speech lists them from `speech.get`; nothing else names a model.
  `VOICE_DETECTOR` (Silero VAD) and `SPEAKER_LABELS` stay non-selectable `LocalModel` entries in
  `speech_models.LOCAL_MODELS`.
- **Four local models, each measured on this runtime on a Mac's CPU.** Parakeet v3 stays the free
  default (25 European languages). Parakeet v2 (English), Nemotron Speech Streaming English and
  Nemotron 3.5 ASR Streaming (40 and more languages, Hindi and Japanese among them) run through
  the same pinned NeMo-Speech.cpp v0.3.1, all still gated by the Silero voice detector on Dictate
  and Compose takes. On the 11 s `jfk.wav`, warm, each heard it word for word in 0.6 to 1.4 s.
  Left out: Parakeet CTC 1.1B (5 to 6 s, past the desktop's 4 s wait for the text) and Nemotron
  Transcribe 30B (20 GB). NVIDIA publishes v2 only as `.nemo`, so Atlas pins a third party's
  conversion made with the runtime's own converter, by size and SHA-256. From the release to the
  text, through the engine's own take path with the same clip fed at real time, Parakeet v3 took
  a median 1.4 s (1.0 to 2.7) and v2 1.6 s (0.9 to 3.8), six alternating runs each on an Apple M4
  at a load of 6 to 8: no measurable difference.
- **Seven cloud companies, each through its documented REST API, with the user's key.** Deepgram
  Nova-3, OpenAI GPT Transcribe, Groq Whisper Large v3 Turbo, ElevenLabs Scribe v3, AssemblyAI
  Universal, Mistral Voxtral Mini Transcribe and Gemini (`voice.cloud_speech.hear`): one WAV in,
  text out. A refused key raises `SpeechKeyRefused` naming the company; anything else a short
  reason.
- **Keys go in the key file, after the company heard a sample with them.** `provider_keys` is the
  one path: `checked` refuses text that can't be a key, `save` and `remove` edit `keys.env`
  (`key_file.replace`, 0600), `value` reads the key file first and then the engine's environment.
  `speech.save_key` sends Atlas's five-second "ask not" sample with the pasted key and keeps it
  only if the company heard it; saving a Deepgram key on a profile on the local default pins
  Parakeet v3 in `config.yaml` so restarting the engine does not switch to Deepgram before the
  user clicks Use. `speech.test_key` tests the saved key. A key set in the environment shows as
  set outside Settings and can't be removed there. No answer carries a key. Settings › Language,
  Search and Image are built on the same `provider_keys`, provider card and key sheet.
- **A choice holds from the next press, file or meeting, with no restart.** `speech.choose`
  writes `voice: speech_model:`; `voice.chosen_speech` reads it at each press, each file and each
  recording (`ChosenMeetings` keeps `meeting_speech_model()` so an unset choice with a Deepgram
  key still keeps meetings local), keeping one local runtime per model and sharing the engine's
  own `LocalModels` download tracker. Choosing a local model not on disk, or a cloud model
  without its key, is refused with what to do. The chosen local model can't be deleted; removing
  the chosen company's key goes back to Parakeet v3.
- **A refused key is said, never covered.** A press whose company refused the key, or has none,
  fails with `stt_key_refused`, which the capsule says as "Your speech key didn't work." with
  Open Settings, to Settings › Speech. A file or meeting fails with a sentence naming the company
  and Settings › Speech. Atlas never hears it another way instead: the user chose where their
  audio goes.
- **Downloads are the user's to start, stop and delete.** `speech.download` starts one in the
  engine's background and `speech.get` says how far it is; the page reads again every half second
  while one runs. `speech.cancel` stops it, drops its `.partial` file and keeps the background
  loop from starting it again until asked; `speech.delete` removes its weights. Cut downloads
  from network failures still resume from their `.partial` file via HTTP range requests.

## Considered options

- **Seal speech keys in the database, as Settings › Model did.** AGENTS.md puts secrets in the
  engine's environment through the key file; the model's key is the exception that predates it.
- **Fall back to the local model when a key fails.** Quietly sends nothing anywhere, but hears
  the user with a model they didn't choose, and hides a broken key until they notice the words.
- **Stream to every company.** Only Deepgram's stream was built; the others hear the take once a
  second until its first words and then in parts cut at pauses (`voice.whole_takes`), as the
  local models do.
- **Offer every model the runtime can load.** The ones past the desktop's wait, or too big for a
  laptop, would look like a bug.

## Consequences

- Cloud companies answer text only, so a cloud model's file or meeting has its words spread
  evenly over each 30 s part, a sent file is all Speaker 1, and a meeting's speakers come from
  the desktop's speaker timeline.
- `OPENAI_API_KEY` and `GEMINI_API_KEY` are the same names other parts of Atlas read from the
  environment: removing one in Settings › Speech removes the key file's line for them too.
- An older desktop shows `stt_key_refused` as "Atlas can't be reached."
- Local takes still don't use `voice.keyterms`; Deepgram still does, the other companies don't.
