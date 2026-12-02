# Lasting preferences reach ongoing work

Atlas keeps its two-file memory but expands USER.md to 4,000 characters and instructs foreground
runs to save explicit lasting preferences immediately. Each model request compares a sanitized
current snapshot with its frozen snapshot and appends only changed stores, including deletion
markers, without rewriting the cached prefix or conversation history. Background additions are
fenced by the snapshot revision, so an older review cannot resurrect a preference the rep changed;
this deliberately trades a small request delta for timely memory and supersedes the cap/freshness
parts of `2026-10-09-memory-is-hermes-memory.md`.

Amended by `docs/adr/2026-10-15-the-task-note-goes-after-the-history.md`: the changed stores were
appended to `instructions`, which sits ahead of the history, so a memory change did uncache the
history on every later call. They now travel in the Task note after the history.
