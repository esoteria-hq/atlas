# Speech-to-text is Deepgram Nova-3, streamed through the server

Status: amended (2026-12-07) by
`2026-12-07-atlas-hears-the-user-on-their-own-computer-by-default.md`: Dictate, Compose and
meetings are heard by a local model unless the user chooses Deepgram.

Dictate, Compose and orb voice transcribe with Deepgram Nova-3 on its streaming v1 Listen
endpoint, replacing the OpenAI transcription the repo structure spec first named, because we hold
a Deepgram subscription and old Atlas shipped and tuned exactly this path. Audio goes desktop →
gateway → `atlas serve` → Deepgram, never straight from the desktop with a short-lived Deepgram
token: the direct path saves one hop at the end of a take, but the server path keeps the
desktop free of keys (docs/adr/2026-10-09-ec2-server-mode-one-rep-per-profile.md), gives every
voice surface one route, and lets the server add the rep's custom vocabulary and save each take.
Every request, live takes and meeting recordings alike, sends `mip_opt_out=true`, so Deepgram never
keeps Atlas audio to train its models (old Atlas ADR-1769).

## Considered options

- **Deepgram Flux.** Rejected: it speaks the v2 protocol and its value is end-of-turn detection,
  which Dictate gets from the rep letting go of the key (old Atlas ADR-181).
- **Direct desktop → Deepgram with a temporary token.** Rejected for the reasons above; revisit
  only if measured latency for reps far from the server's region is poor.
