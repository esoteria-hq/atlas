# Speaker bleed is subtracted from the mic, never muted

Supersedes `docs/adr/2026-10-24-speaker-bleed-is-cancelled-from-the-system-channel.md`.

On laptop speakers a meeting's mic hears the far end too, and the server took that speaker bleed
out with WebRTC's echo canceller (AEC3, through LiveKit). AEC3 subtracts what it can predict from
the system channel, then turns the mic down while the far end talks to hide what it missed. On a
meeting that hides the user: when both sides talk at once, the transcript lost the user's words
(ESO-229). Its other settings (the stream delay, a high-pass filter, noise suppression) didn't help.

The server now subtracts the bleed and turns nothing down (`atlas/voice/bleed.py`):

- It first finds how late the system channel's sound reaches the mic: the phase-only
  cross-correlation of each second the far end talks in, summed over the recording, peaks at the
  bleed's delay (3 ms to 480 ms; Bluetooth speakers play a few hundred ms late). With no peak the
  mic heard no bleed (headphones) and is kept exactly as recorded.
- Then a partitioned-block frequency-domain filter, the linear stage of Speex's and WebRTC's
  cancellers, 400 ms long, fed the system channel from 1 ms before that delay, subtracts the bleed
  it explains. (A speaker's sound reaches the mic between two samples and spreads over the samples
  on both sides; started exactly on the delay, the filter can't reach the earlier ones.)
  Two copies learn while the far end talks, one fast and one slow (which still learns while the user
  talks over the far end); the weights subtracted are taken from whichever lately missed less, so a
  stretch of the user talking can't turn into bleed. It goes over the recording twice, the first
  time only learning, so it subtracts from the first second on: the server has the whole recording,
  where a live canceller leaks while it learns.

Measured, the user's side of the transcript (Nova-3 with Atlas's own request and turns), against
AEC3: six short synthetic calls with known scripts (the user talking over the far end 6% to 22% of
the time, speakers at 35% to 90%, 30 to 150 ms late, a room's reflections, the speakers'
distortion, 48 kbps AAC) 9.5% word error against 29.0%; four long recorded calls (Rev's Earnings-21)
with such a leak 18.6% against 32.8%; headphones 9.0% against 12.1%. AEC3 lost every word the user
said on the loudest call. Of twelve recordings, nine came out better, two the same, one worse.

What it leaves: a meeting is recorded as 48 kbps AAC, whose own noise on both channels caps any
subtraction at about 10 dB (the same bleed falls 35 dB from a lossless recording, 13.5 dB from that
AAC; with ffmpeg's encoder, not yet measured with Apple's). Where the far end talks alone, what is
left can still be heard as words, and is transcribed as the user's: on the one worse call, 17% of
the user's side were such words where AEC3 had none. Turning the mic down only where what's left
looks like leftover bleed was tried and doesn't yet tell the two apart well enough (a tenth of each
looks like the other). Recording at a higher bitrate raises the cap (15 to 18 dB at 96 kbps).

The same leftover moves some of the user's lines in time, losing no words: Deepgram times the first
word of a user line 2.6 to 5.3 s early, inside the far end's previous line, so the line joins the
user's previous turn and that turn's time is off. Its root is the one behind the added words.

A recording has one delay, the one most of it was heard at. When the user switches output device
mid-call (laptop speakers to a Bluetooth speaker), the filter isn't moved, and the bleed after the
switch is subtracted only if its new delay falls within the filter's 400 ms from the old one (a
later device can be learned again; an earlier one can't).

It costs time, after the meeting and before Deepgram hears it: measured on one core, an hour of
audio takes about 100 s recorded at 16 kHz (the Mac's rate) and 130 s at 48 kHz (Windows'), where
AEC3 took a few seconds. It reads the recording a piece at a time, so its memory doesn't grow with
the meeting's length. The text checks in `meeting_stt.turns_from` remain the second net. LiveKit,
used only for AEC3, is no longer a dependency; numpy is.

## Considered options

- **AEC3 with its suppression off.** Not offered by LiveKit's Python build, the only one that
  installs as a wheel; a native build is a dependency the server doesn't carry.
- **Speex's echo canceller.** `speex_echo_cancellation` is the same linear filter alone (its
  residual suppression is a separate step, `speex_preprocess`, which could be left off), but its
  Python bindings build against the system's libspeexdsp, a native dependency the server doesn't
  carry.
- **A short filter in each frequency band** (tried first). It models a room's reflections only in
  part, took out 4 to 8 dB of speech bleed, and its leftover added more words than this one.
- **No canceller.** Better than AEC3 with a realistic leak, but the far end's words then reach
  Deepgram on the user's channel.
- **Asking the user to wear headphones.** Still worth suggesting; it fixes nothing for calls
  already recorded on speakers.
