# Speaker bleed is cancelled from the system channel on the server

Superseded by `2026-11-19-speaker-bleed-is-subtracted-never-muted.md`: WebRTC's canceller turned the
user's mic down while the far end talked, losing the user's words in crosstalk; the bleed is now
subtracted and nothing is turned down.

On laptop speakers the microphone hears the far end too (speaker bleed), so a meeting's mic channel carried the
other side's words and the transcript said "You" said them. Matching words after transcription
(old Atlas's text dedupe, kept here as `_echo_positions` and `_bleed_positions`) only catches the
shapes it was tuned for: a two-word "What's up?" heard 0.3 s late slipped through both on
2026-10-23. Before Deepgram hears a meeting, the server now runs WebRTC's echo canceller (AEC3,
through LiveKit's Python build) over the stored stereo recording, with its system channel, the
exact sound the speakers played, as the reference, and sends Deepgram the result as 16 kHz stereo
FLAC with every sample at its original time. This reverses old Atlas's "full acoustic echo
cancellation is deliberately not adopted", whose reason was carrying a native WebRTC helper in
the desktop; on the server it is one wheel. A recording the canceller can't read is heard as it
was, and the text checks stay as a second net. In a synthetic test the echo fell by ~46 dB (real
voices) and ~22 dB (speech-shaped noise) while the user's own voice moved under 1 dB; an hour of
audio cancels in a few seconds.

## Considered options

- **Apple's voice processing on the Mac's mic.** Rejected: nothing shows it cancels another app's
  playback (Chrome playing Meet), it turns other audio down by about 8 dB even at its lowest
  ducking setting, so the call gets quieter, it fails with an AirPods mic and built-in speakers,
  and it would leave Windows without a fix.
- **WebRTC in the native helper, during the call.** Rejected for now: a native dependency in two
  helpers and a desktop release for each change, where the server already holds both channels;
  revisit if live transcription during a call needs a clean mic.
- **Loosening the word matching.** Rejected: it trades missed echo for deleted real words, and each
  new shape of echo needs another rule.
