# Compression's summary sorts ahead of the tail; the tail keeps its ids

Compression stores its summary as a new `user` row flagged `summary`, and the model's history
(`active_messages`) puts the active summary first, then the other active messages by id. The
messages of the recent tail stay where they are, with their ids. Hermes instead re-inserts the
tail after the summary as fresh rows and hides the originals; we did not, because Atlas's ids are
part of the wire: `prompt.submit` answers with the rep's message id, the desktop edits by it,
`session_search` scrolls by it, and a compression mid-run would have changed the id of the very
message the run was answering. The cost is one ordering rule to keep: an edit in the tail
deactivates "everything after it by id" except the summary, which stands for messages before
it, and every read the rep or `session_search` sees leaves `summary = 1` rows out.

Task-continuity extension: `docs/adr/2026-10-11-task-checkpoints-preserve-authorized-work.md`.
Summary coverage is task-visible: an older resumable task can resend originals for which it has
no applicable summary, even if a newer task already compacted them. Shared session identity,
original message IDs and the applicable-summary-first ordering remain unchanged.
