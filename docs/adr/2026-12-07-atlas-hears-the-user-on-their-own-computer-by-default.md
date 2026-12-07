# Atlas hears the user on their own computer by default

Status: accepted (2026-12-07). Amends
`2026-10-09-deepgram-speech-to-text-through-the-server.md`.

A self-hosted Atlas should cost the user nothing beyond their own model plan. Dictate and Compose
only knew Deepgram, so on a fresh install with no `DEEPGRAM_API_KEY` every Fn or Option+Space
press said "Speech is down". Meetings already ran NVIDIA's Parakeet v3 locally through the pinned
NeMo-Speech.cpp runtime, downloaded on the first recording.

## Decision

- **One setting names the speech model for all listening.** config.yaml's `voice: speech_model:`
  holds a model id from `atlas/speech_models.py`'s `CHOICES`: `parakeet-tdt-0.6b-v3` (the
  default) or `deepgram-nova-3`. It chooses for Dictate, Compose and meetings together. A later
  Settings › Speech page lists the same choices. `meeting_transcription`, four days old, folds in:
  while `speech_model` is unset, `meeting_transcription: deepgram` still reads as Deepgram, so
  nobody who chose it moves silently. An unknown id is logged and listens locally, since a typo
  should never send audio anywhere or stop the engine.
- **A Deepgram key with no setting keeps Deepgram.** An engine with `DEEPGRAM_API_KEY` and neither
  `speech_model` nor `meeting_transcription` set heard Dictate and Compose through Deepgram before
  this change and keeps doing so for all listening (2026-12-08): the key counts as the user's
  choice, so an upgrade neither switches where their audio goes nor starts a 700 MB download
  they didn't ask for. With no key, or `speech_model: parakeet-tdt-0.6b-v3`, Atlas listens
  locally; `meeting_transcription: local` with a key does too.
- **Local models are declared once and installed by one installer.** `speech_models` is data:
  each model's id, name and pinned weights, and the runtime's pins. `local_models` downloads and
  checks any of them into the profile's `models/` folder, says without waiting whether one is on
  disk, and owns what each is doing in this engine (installed, downloading, missing, failed,
  unsupported). Both sit in the base import layer, so chat files and voice memos can use them
  later; a new model (Magpie for voice memos) is one entry. What the first local meetings put in
  `models/meetings/` is moved up, not downloaded again.
- **The engine downloads the chosen model in the background, never behind setup.** Under
  `atlas serve` a loop looks every 5 s and downloads the chosen local model, then the speaker
  labels model chat recordings and meetings use, once an app's Device is on the device line (the
  engine's own Device on a Linux or Docker engine doesn't count) or a press asked for it. Each
  engine keeps its own record of what it is downloading; nothing of it is shared by the module. The first launch's app connects only after its setup
  screen's Next, so the download never slows that screen. A failed download is tried again after
  30 s, or at the next press (review round, 2026-12-08: it was 5 minutes, and a press that asked
  for the retry was told speech was down). Only a download that fetches something logs it. Once the model is there the loop hears half a second of
  silence with it, once per engine: the first run after the download took about 5 s, later ones
  about 0.5 s.
- **A press says what is true while the model isn't there.** Missing, downloading, or failed
  (the press asks for another try, which starts within 5 s): the new error code `stt_preparing`,
  which the desktop says as "Speech is still downloading. Try again soon." A computer with no
  pinned runtime (Windows): `stt_unavailable`, "Speech is down. Try again in a moment."
- **A take is heard as it is spoken.** The runtime hears a WAV in a few hundred milliseconds on
  an idle Mac (5.6 s of speech in 0.25 to 0.5 s, about 1 s cold), so no resident server. Until its
  first words the take is looked at about every second, each look hearing only what came since
  the last one and a second before it, so a busy computer's looks stay short. Those words go out
  as a partial; each look that finds none says how far it has heard (`heard_ms` on an empty
  partial, which older desktops pass over).
- **A tapped press counts its silence by what was heard, not the clock.** The desktop ends a
  tapped press with no words once 4 s past its start tone were heard: by the clock for Deepgram,
  which keeps up with the user, and by the engine's `heard_ms` for a local take, so a computer
  that takes 2 s a look doesn't cut the user off (it did at 5.4 s in the review's simulation).
  Whatever the engine says, the press ends 12 s after its tone without words. Words count only
  once the microphone gave sound since the tone: in the Linux container a word heard in silence
  ("F", "Oh.") kept a press open 65 to 86 s. The tone sounds with the microphone's first samples
  and the counts start there, not at the key: in the Linux container the first press after
  launch got its first samples 1.3 to 2.0 s after the key.
- **A long take is heard in parts, and only whole.** A take past 20 s is heard in parts cut at
  the user's pauses while they speak, since a whole two-minute take took 4.6 s; each part's text
  goes out as a partial. Once the user lets go, the part in flight and the last part have 30 s
  together (`stt.FINISH_WITHIN`). A part that stalls or fails ends the take in `stt_unavailable`,
  never in the words of the parts before it, which the capsule would paste as the whole take. The
  desktop waits 10 s longer than the engine (`FINAL_TEXT_WITHIN_MS`, made from the same number):
  its first words alone, typed when a slow take missed an earlier 4 s wait, read as a different
  sentence. While it waits, Esc cancels the take and the engine stops hearing it, and after 3 s
  the capsule says "Still hearing you…".
- **Every take still leaves one line.** `Listened` and `log_listened` move to `atlas/listened.py`
  and name who listened: `Parakeet ... s of audio heard on this computer` or `Deepgram ... s of
  audio sent`. Never the audio or the words.

## Considered options

- **Keep Deepgram for Dictate and Compose and say "add a key".** The user would pay a second
  vendor for a feature their computer can run.
- **Two settings, one for live takes and one for meetings.** No one asked for the split, and a
  Settings page would show the same list twice.
- **`nemo-speech serve` or `transcribe --live` for streaming partials.** A resident process with
  its own lifecycle and memory; whole-file runs measured fast enough.
- **Download while setup runs, or on the first press.** The first slows the setup screen; the
  second makes the first press wait minutes or fail.

## Consequences

- Local takes don't use `voice.keyterms` or the user's names; Deepgram still does.
- Forget everything during a download stops it, and the next download starts the 700 MB again
  from the beginning.
- On a real Mac's microphone a room is never silent, so a word misheard in room noise still
  counts as words; the 4 s of heard audio and the 12 s cap still end a press with none.
- Esoteria's hosted engines also default to local unless their profiles choose Deepgram.
- An older desktop shows `stt_preparing` as "Atlas can't be reached."
- models.yaml's `stt.model` still names Deepgram's model; the `deepgram-nova-3` id only chooses
  Deepgram.
