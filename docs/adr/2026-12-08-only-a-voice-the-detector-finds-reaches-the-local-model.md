# Only a voice the detector finds reaches the local model

Status: accepted (2026-12-08). Amends
`2026-12-07-atlas-hears-the-user-on-their-own-computer-by-default.md`: its tapped press rules and
its looks up to 8 s, for an engine that hears takes on this computer.

In the Linux container after that change, the local model still made words out of no voice: a
tapped press with only the start tone got "Yeah.", "The" or "It's a" in about 1 in 10 to 20
presses, and with loud clicks near the microphone in 1 to 3 of 6. The word held the press open
until the next tap pasted it. A TV, or a loud room that dips, looked like a voice arriving and held
a silent press to the 12 s cap. "Um" just before 4 s, a 300 to 500 ms pause and a sentence lost the
sentence, as the desktop took the pause for the voice being over; and the engine stopped saying how
far it had heard after 8 s.

## Decision

- **A voice detector decides what the local model hears.** Silero VAD v6.2 (MIT, 2.3 MB ONNX,
  run with ONNX Runtime on one thread) judges each 32 ms of a Dictate or Compose take as it
  arrives (`voice.voice_detector`). A voice starts at a likelihood of 0.4, ends under 0.25, and
  lasts at least two windows. The model hears each voice with 0.3 s around it, everything else
  silenced, and a look with no voice in its stretch doesn't run the model at all. On the
  container's 85 recorded presses, as the microphone heard them, every word went over 0.4, loud
  clicks reached 0.5 for one window only, and a room's noise 0.07; as the app sends them, words at
  a normal level score 0.99.
- **The detector is a local model like the others.** It is one entry in `speech_models`
  (`VOICE_DETECTOR`), pinned by size and checksum, downloaded by the shared installer right after
  the chosen speech model, before the speaker labels one; the warm-up loads it too.
- **Without the detector, a press is heard as before it.** While its file is missing (asked for
  at the press), downloading, or won't load (a file of the right size that isn't the model, or
  ONNX Runtime failing, logged once per reason), the model hears the whole take, and empty
  partials leave out `voice_checked`, so the desktop keeps its loudness rules: a blocked host for
  a 2.3 MB file must not turn off Dictate and Compose while Parakeet is on disk.
- **The engine says how far nothing is left to make out.** `heard_ms` on an empty partial is now
  how far the take holds no voice the model hasn't heard to its end with no words, 0.7 s behind
  the detector (its likelihood rises up to 0.2 s late, and a sentence begun 4.3 s after the tone
  must still keep the press open). A voice is over after a second with none, so "um", a pause and a
  sentence are one voice, and the count stays at its start until the model has heard all of it.
  The engine looks and reports until 20 s, the start of the parts, not 8 s. These partials carry
  `voice_checked: true`.
- **With `voice_checked`, the desktop trusts the engine.** A tapped press ends without words once
  `heard_ms` passes 4 s after the tone, with no loudness rule of its own: a loud room or clicks no
  longer hold it open, and only a voice the detector found, or words, keeps it. The 12 s and 10
  minute caps stay.
- **The start tone is still faded for every engine.** Sent unfaded, the tone as the browser's
  echo cancelling passes it scored 0.45 to 0.53, as likely a voice as a soft "Okay" said over it
  (0.40 to 0.97), and 3 of 7 tone-only presses pasted "Four.", "Sure." or "F". With the fade, the
  detector judges what it leaves.
- **Deepgram is unchanged.** A press heard by Deepgram, or by an older engine, keeps the loudness
  rules of the earlier decision.

In the container with this change: 10 tone-only presses and 6 with loud clicks ended in 4.8 s
with "Didn't catch that." and never ran the model; 3 in a loud room that dips every 2 s did too.
"Okay", "Call mom" and "Please." (at 0.3 s) at the tap pasted right in 9 of 9; the 4.3 s pause,
"Uh" at 1 s then a sentence at 3.9 s, and "Uh" just before 4 s with a 300, 400 or 500 ms pause
before the sentence pasted the whole sentence in 12 of 12. With echo cancelling off, a soft "Okay"
pasted right in 3 of 3 and the tone alone in 0 of 3.

## Considered options

- **Tune the loudness rules further.** Each new room or click pattern needed a new rule, and
  every rule so far lost some words in some room. A detector trained on speech is one standard
  part instead.
- **Send the start tone unfaded and let the detector reject it.** Tried first: the detector
  can't tell the echo-cancelled tone from a soft word (above).
- **WebRTC VAD.** Smaller, but an older detector built on loudness and pitch, the kind of judgment
  that already failed here, and a native package to build per platform; not measured.
- **Run the detector in the desktop.** The engine is what runs the model and knows what it has
  heard; the desktop would need its own copy of the model and runtime on every platform.

## Consequences

- A soft "Okay" (-42 dBFS over a -60 dBFS room) said with the tone, echo cancelling on, is still
  mostly lost: its first syllable falls on the tone's burst and is faded with it. In 6 container
  presses 1 pasted "Okay.", 2 "Like" and 3 said "Didn't catch that." (before: 1 right, 5 wrong).
- A voice the detector misses is not heard.
- A TV's speech is a voice, so it keeps a tapped press open and can be pasted, as before.
- Until the 2.3 MB detector arrives after upgrading (or if its host is blocked), presses are heard
  as before it.
- A tapped press that heard nothing ends about 0.3 s later than before (the 0.7 s hold).
- Deepgram takes and older engines still use the loudness rules, so a loud room can hold their
  tapped press to the 12 s cap.
- The engine depends on ONNX Runtime (MIT) to run the detector.
