# Meeting transcripts

How a meeting's transcript keeps short replies and labels its speakers. Moved from `atlas/AGENTS.md`. A code path in it that doesn't start at the repo root (`store/vault.py`, `api/rounds.py`) is under `atlas/`.

## Meeting transcript overlap

`voice.meeting_stt.turns_from` retains short microphone replies while the far end speaks. Timing
alone never establishes echo: keep uncertain one-to-four-word bursts. Waveform bleed cancellation
and the matching duplicate-phrase filter remain independent of this preservation rule.
Local speaker labels require exactly one speaker overlapping at least half the word; weak, absent
or ambiguous local evidence remains Unknown speaker. Provider IDs are used only without a local
timeline and are never assumed to match local IDs. Missing provider IDs stay unknown; the dedicated
microphone channel remains You.
