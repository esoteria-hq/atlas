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
  default) or `deepgram-nova-3`. Once set, it chooses for Dictate, Compose, chat recordings and
  meetings together. A later Settings › Speech page lists the same choices.
  `meeting_transcription`, four days old, folds in: while `speech_model` is unset,
  `meeting_transcription: deepgram` still sends meetings to Deepgram, so nobody who chose it moves
  silently. An unknown id is logged and listens locally, since a typo
  should never send audio anywhere or stop the engine.
- **With no setting, everything keeps what it used before.** An engine with `DEEPGRAM_API_KEY`
  and no `speech_model` heard Dictate, Compose and chat recordings through Deepgram before this
  change and keeps doing so, so an upgrade neither switches where that audio goes nor starts a
  700 MB download nobody asked for. Its meetings stay on this computer, as they were: only an
  explicit profile choice (`meeting_transcription: deepgram`, or `speech_model:
  deepgram-nova-3`) sends meeting audio to Deepgram, never a key alone (`meeting_speech_model`).
  With no key, Dictate, Compose and chat recordings are heard locally. (The review round of
  2026-12-08 first let a key alone send meetings to Deepgram too; the re-review caught it.)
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
  engine keeps its own record of what it is downloading; nothing of it is shared by the module.
  The first launch's app connects only after its setup screen's Next, so the download never slows
  that screen. A failed download is tried again after 30 s, twice as long after each failure in a
  row up to an hour, and an hour after one that arrived with the wrong size or checksum (it would
  again); a press skips the wait once between the engine's own tries, so presses can't restart a
  failing 700 MB download every few seconds. A cut download goes on from where it stopped when
  the host sends the rest (an HTTP range); otherwise it starts again. Only a download that fetches
  something logs it, and a failure logs once with its wait. Once the model is there the loop hears half a second of
  silence with it, once per engine: the first run after the download took about 5 s, later ones
  about 0.5 s.
- **A press says what is true while the model isn't there.** Missing, downloading, or failed
  when the press starts another try (within 5 s): the new error code `stt_preparing`, which the
  desktop says as "Speech is still downloading. Try again soon." Failed with its retry still
  waiting, or a computer with no pinned runtime (Windows): `stt_unavailable`, "Speech is down.
  Try again in a moment."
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
  once the microphone gave speech since the tone: 200 ms at 2.5 times the room, the quietest
  50 ms chunk heard since the tone, counted from 1 s after the tone starts. The mic can hear the
  tone itself through the speakers, up to half a second late, and the model heard it as "Full."
  or "Fool."; counted, it kept a press open about 106 s, 3 times in 3. In the Linux container a word heard in silence ("F", "Oh.")
  kept a press open 65 to 86 s, and a quiet room (about 0.006 RMS) with a word heard in it kept
  one open past 5 minutes when any sound counted. The tone sounds with the microphone's first samples
  and the counts start there, not at the key: in the Linux container the first press after
  launch got its first samples 1.3 to 2.0 s after the key.
- **A long take is heard in parts, and only whole.** A take past 20 s is heard in parts cut at
  the user's pauses while they speak, since a whole two-minute take took 4.6 s; each part's text
  goes out as a partial. Once the user lets go, the part in flight and then what is left, in
  parts, are heard each within 30 s (`stt.FINISH_WITHIN`), each saying so when done: a Retry
  sends a whole kept take at once, and two minutes heard in one run didn't fit one 30 s on a slow
  computer. A part that stalls or fails ends the take in `stt_unavailable`, never in the words of
  the parts before it, which the capsule would paste as the whole take. The desktop waits 10 s
  longer than the engine (`FINAL_TEXT_WITHIN_MS`, made from the same number) from the engine's
  last word on the take: its first words alone, typed when a slow take missed an earlier 4 s
  wait, read as a different sentence. While it waits, Esc cancels the take and the engine stops hearing it, and after 3 s
  the capsule says "Still hearing you…".
- **Every take still leaves one line.** `Listened` and `log_listened` move to `atlas/listened.py`
  and name who listened: `Parakeet ... s of audio heard on this computer` or `Deepgram ... s of
  audio sent`. Never the audio or the words.

## Considered options

- **Keep Deepgram for Dictate and Compose and say "add a key".** The user would pay a second
  vendor for a feature their computer can run.
- **Two settings, one for live takes and one for meetings.** No one asked for the split, and a
  Settings page would show the same list twice. Only the defaults differ, to keep what each used.
- **`nemo-speech serve` or `transcribe --live` for streaming partials.** A resident process with
  its own lifecycle and memory; whole-file runs measured fast enough.
- **Download while setup runs, or on the first press.** The first slows the setup screen; the
  second makes the first press wait minutes or fail.

## Consequences

- Local takes don't use `voice.keyterms` or the user's names; Deepgram still does.
- Forget everything during a download stops it, and the next download goes on from its partial
  file if that is still there.
- A loud room (a fan, a café) next to a word misheard in it can still read as speech; a press
  that starts talking with no pause for 12 s ends before a pause shows the room.
- Esoteria's hosted engines also default to local unless their profiles choose Deepgram.
- An older desktop shows `stt_preparing` as "Atlas can't be reached."
- models.yaml's `stt.model` still names Deepgram's model; the `deepgram-nova-3` id only chooses
  Deepgram.
