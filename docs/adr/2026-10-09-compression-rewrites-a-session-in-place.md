# Compression rewrites a session in place

When a session's next request would carry 250K input tokens, Atlas summarizes the middle of its
history inside the same session: older messages are marked compacted (kept, searchable and still
shown to the rep, no longer sent), the summary and the recent tail become the active history, and
the system prompt is rebuilt there, picking up memory written since the session started. This is
Hermes's current default (`compression.in_place`). We did not take its older design, which ended
the session and continued in a child session on every compression: one conversation then spans
many ids, and Hermes had to teach listing, resume, search, delete and locking to follow the chain.
The trigger is 250K rather than Hermes's half of the window (about 525K on gpt-6-luna) because a
gpt-6-luna request with more than 272K input tokens bills 2× input and 1.5× output, and
long-context recall drops past 512K.

Task-continuity extension: `docs/adr/2026-10-11-task-checkpoints-preserve-authorized-work.md`.
Summary coverage is task-visible: an older resumable task can resend originals for which it has
no applicable summary, even if a newer task already compacted them. Shared session identity,
original message IDs and the applicable-summary-first ordering remain unchanged.
