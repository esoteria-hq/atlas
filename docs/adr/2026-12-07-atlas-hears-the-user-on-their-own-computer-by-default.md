# Atlas hears the user on their own computer by default

Status: accepted (2026-12-07). Amends
`2026-10-09-deepgram-speech-to-text-through-the-server.md`. Amended by
`2026-12-08-only-a-voice-the-detector-finds-reaches-the-local-model.md` (on this computer, a voice
detector decides what the model hears and when a tapped press ends) and
`2026-12-07-settings-speech-chooses-how-atlas-hears-the-user.md` (Settings › Speech chooses the
model live without a restart).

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
  again). A press starts a try once 30 s have passed since the last, however long the wait, so
  its "try again in a moment" is true and presses can't restart a failing 700 MB download every
  few seconds; after a wrong copy a press cuts the hour short only once, as each try is a whole
  download, and when that try comes out wrong too, presses until the hour is up get the new error
  code `stt_download_broken`, "The speech download broke. Atlas retries later." A cut download goes on from where it stopped when the host sends the rest (an HTTP
  range): each local model's partial file is kept across the others' installs, since the loop
  installs the chosen model and the speaker labels one at a time. A partial file the host won't go
  on from (416, or any other 4xx), or that comes out wrong, is dropped and the file fetched whole
  at once; a host busy for now (408, 429) fails the try like a network failure and keeps the
  file. Only a whole copy that comes out wrong waits the hour. At each start the engine deletes the
  partial files of the models neither Dictate nor meetings hear with any more, so switching to
  Deepgram mid-download doesn't keep up to 700 MB. Only a download that fetches
  something logs it, and a failure logs once with its wait. Once the model is there the loop hears half a second of
  silence with it, once per engine: the first run after the download took about 5 s, later ones
  about 0.5 s.
- **A press says what is true while the model isn't there.** Missing, downloading, or failed
  when the press starts another try (within 5 s): the new error code `stt_preparing`, which the
  desktop says as "Speech is still downloading. Try again soon." Failed within 30 s of the last
  try, which the press asks to repeat once those 30 s are up: `stt_download_failed`, "The speech
  download stopped. Check the connection." (in the container, a cut network said "Speech is
  down", which pointed nowhere). A computer with no pinned runtime (Windows): `stt_unavailable`,
  "Speech is down. Try again in a moment." The website says the desktop's words for the three
  download codes.
- **A take is heard as it is spoken.** The runtime hears a WAV in a few hundred milliseconds on
  an idle Mac (5.6 s of speech in 0.25 to 0.5 s, about 1 s cold), so no resident server. Until its
  first words the take is looked at about every second, each look hearing only what came since
  the last one and a second before it, so a busy computer's looks stay short. Those words go out
  as a partial; each look that finds none says how far it has heard (`heard_ms` on an empty
  partial, which older desktops pass over).
- **A tapped press counts its silence by what was heard, not the clock.** The desktop ends a
  tapped press with no words once 4 s past its start tone were heard: by the clock for Deepgram,
  which keeps up with the user, and by the engine's `heard_ms` for a local take, so a computer
  that takes 2 s a look doesn't cut the user off (it did at 5.4 s in the review's simulation). A
  local take also ends 12 s after its tone without words, however little the engine has heard;
  on Deepgram the clock's 4 s ends it first. Neither ends it while a voice is arriving (100 ms of
  the last 300 ms 12 dB over the press's quiet, the loudness 10% of its time since the tone is
  under, and over -50 dBFS; one silent chunk once let a steady loud room run to 12 s), unless it
  has been loud for over 3 s without a dip with no room heard before it, and an engine on this
  computer has heard a second past its start with no words, which is the room (after a microphone
  that gave digital silence at first, a loud room would otherwise look like a voice; judging the
  room without that silence made a voice in a noise-suppressed room the room; and a sentence after
  a 4.3 s pause went 3.55 s without a dip, ending 1 of 6 container presses under load): someone who
  paused 4 s to think and has just begun speaking lost the sentence in 2 of 6 container presses, as
  the engine hadn't made out its first words yet. The press looks again every 300 ms until the words
  come or the voice is over, and in 100 ms when only the last chunk was loud (a voice begun just
  before the check); the 12 s cap still ends it. A voice is over not at its first pause but once an
  engine on this computer has heard past it with no words, or, on the clock, after a second of
  quiet: a sentence begun about 4 s after the tone with a 400 ms pause in its first second ended at
  that pause, a quarter second before the engine's look that heard its words. Only a voice
  loud for 200 ms of 300 counts so; a click lasts 150 ms at most, and loud clicks every second or
  so otherwise held a press to the 12 s cap behind a lagging engine. The tone sounds with the
  microphone's first samples and the counts start there, not at the key: in the Linux container the
  first press after launch got its first samples 1.3 to 2.0 s after the key.
- **The start tone heard back is taken out before any engine hears it, and any word counts.**
  The microphone can hear the tone through the speakers, and in the container the model heard
  it as a word ("Full.", "Sure.", "Four.") in about half of all presses: a tapped press that heard
  nothing stayed open, a double tap pasted the word, and a word said over the tone came out
  "Please do not know." So the desktop holds the microphone's first 1.2 s after the tone and, in
  its first 0.4 s only, fades out what is quieter than -51 dBFS and any sound starting there
  whose loud part lasts under 80 ms (`withoutToneEcho`), up to 30 ms past where it was within
  20 dB of its loudest as heard (its echo in the room with it); what follows is judged on its
  own, so soft speech after a short loud sound stays. After 0.4 s everything is kept as the
  microphone gave it, and the 100 ms of quiet before a kept sound is kept too (a soft /s/). A
  sound's loud part is how many of its 10 ms frames, with the tone's notes and their 2nd and 3rd
  harmonics notched out, are still within 30 dB of its loudest moment and keep at least a tenth
  of their sound over the room (a word loses at most 12 dB, the tone more than 20), and as heard
  are 6 dB over the room (the moment's quietest tenth) and over -70 dBFS: counted so, the clean
  or distorted tone is 0 to 20 ms loud in any room under the floor, at any speaker volume, a burst
  of up to 70 ms wherever it starts at most 60 ms (with the room's echo too), and the container's
  bursts at most 60 ms. A word loses at most 12 dB (an "oh" whose overtones fall on both notes), so
  an 80 ms first syllable at a normal level ("o" of "okay", cut off by the stop of its /k/) is kept;
  a soft one (-48 dBFS) is lost but the rest of the word kept, some at -42 dBFS are lost, and a
  reduced 60 to 70 ms first syllable ("a-" of "again") said within 0.4 s of the tone is lost. A 120
  ms limit measured within 20 dB dropped even the "o" of "okay"; measuring from a sound's first loud
  frame to its last let a burst's broadband edges count and kept most 65 and 70 ms bursts that
  didn't start on a frame. The echo cancelling lets a burst of the tone through, 40 to 70 ms long
  from 90 to 120 ms after it plays, then a residue about -62 dBFS; a soft voice is about -42 dBFS,
  and a user answering the tone hasn't begun speaking by 0.4 s. Nothing is notched in what the
  engine hears while the browser says echo cancelling is on: notching cut 7 to 11 dB from 450 to
  1000 Hz, where open vowels ("OK", "Not now") carry most of their sound. When it says it is off
  (`getSettings`, sent with the mic's first samples), the whole tone comes back, so the tone's notes
  are notched out of the first 0.8 s too (the tone up to half a second late, as the 1.2 s allows),
  at some cost to vowels near them, as a pasted "Full." is worse; that notch is narrower than the
  measuring one, which still takes a pure note out whole. Without the notes' check, the whole tone
  while echo cancelling is still settling on a fresh stream is faded by the loud part, as are a 100
  ms burst with the room's echo of it. The moment goes back to the microphone's own audio over its
  first and last 20 ms, so it meets the audio around it with no jump; a press let go inside it sends
  what it held, cleaned, before asking for its words, and a sound reaching that end is judged like
  any other. Each press logs its early sounds by start, length, level and whether they were kept,
  never the audio, so real speakers' numbers can tune this. A check for the tone's two pure notes
  was tried and left out: a voice at 264 Hz saying "OK", "So" or "Call mom" looked as pure as the
  tone for 110 to 200 ms, and the tone in a noisy room didn't look pure at all. Re-heard by the real
  model with an earlier version of this cleaning (a notch, -45 dBFS, 80 ms anywhere), none of the
  verifier's 7 tone words survived in its 90 saved looks, no word appeared, and every "Please." was
  kept; in the container afterwards, 6 tone-only presses ended with nothing pasted and 8 presses of
  "Please." in the first second pasted it. The rule now fades every tone burst in those looks and
  keeps every word whole. With the tone gone, any word keeps a tapped press open, whatever the room
  or the voice's level: losing what the user said is worse than a press held open. Two loudness
  checks and then a rule on word times came first and lost words (2026-12-08): sound since the tone
  counted any room as speech; 2.5 times the room's quietest moment dropped speech with no pause, or
  a voice under 2.5 times a noisy room; and a word ending within 1 s of the tone was taken for the
  tone, which dropped "Please." said at once.
- **A tapped press that heard no words says so.** It ends with "Didn't catch that." (or, while
  the key is still being taught, how to speak) instead of vanishing.
- **Filler alone is no words.** In the container, loud clicks with nobody speaking (typing close
  to the microphone, peaks -16 to -10 dBFS) came back "Uh" in 6 of 7 presses, which held the press
  open until a tap and pasted "Uh" (or "Oh"). So "uh", "um", "hmm", "mm", "ah", "er" and "oh"
  alone keep no tapped press open, and a Dictate or Compose take whose whole text is filler types
  nothing and says "Didn't catch that."; words with filler among them are typed as heard. The
  desktop checks every partial and final text, from either engine (Deepgram already leaves
  filler out), and the local engine's first look counts filler alone as no words, so it goes on
  looking each second and saying how far it has heard: a click heard as "Um." no longer stops it
  making out the sentence after. Both read one list (`voice.stt.FILLER`, in the desktop's
  contract as `FILLER`).
- **The local model hears a long quiet as a pause.** Handed "Please." and 11 s of quiet in one
  run, the model pasted "Please, you can see that we'll see."; so every local Dictate and Compose
  take has each stretch quieter than -60 dBFS for over a second cut to half a second. No word is
  that quiet that long. Meetings, voice notes and uploaded recordings are heard as they are.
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
- A word the model makes out of room noise keeps a tapped press open until the user taps again;
  none was seen in the container, where the tone was every phantom the verifier found.
- The microphone's first 1.2 s after the tone reach the engine 1.2 s late, so the first partial
  of a tapped press comes about a second later than before.
- A sound starting within 0.4 s of the tone whose loud part lasts under 80 ms, or anything
  quieter than -51 dBFS there, is faded out with the tone's echo; a syllable that short and that
  early, or a voice that quiet, is lost.
- With echo cancelling off, vowels near the tone's notes said in the first 0.8 s lose some of
  their sound. Echo cancelling on but letting through 80 ms or more of loud sound that isn't the
  tone's notes or their harmonics (the container's bursts measured at most 60 ms) would reach the
  engine.
- An older desktop shows `stt_download_broken` and `stt_download_failed` as "Atlas can't be
  reached."
- Esoteria's hosted engines also default to local unless their profiles choose Deepgram.
- An older desktop shows `stt_preparing` as "Atlas can't be reached."
- models.yaml's `stt.model` still names Deepgram's model; the `deepgram-nova-3` id only chooses
  Deepgram.
