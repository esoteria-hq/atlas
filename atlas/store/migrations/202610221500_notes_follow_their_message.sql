-- The Task note is written once into the conversation, after the message it follows (a run's
-- start, a compaction's summary, a request Atlas makes), and sent right after that message on
-- every later call as it was written (docs/adr/2026-10-22-the-conversation-is-written-once.md).
-- A note may instead be news the newest tool result carries (cards the user decided, Subagents'
-- changes). Never shown to the user and never searched; it goes with its message.
CREATE TABLE message_notes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    message_id INTEGER NOT NULL REFERENCES messages(id) ON DELETE CASCADE,
    note TEXT NOT NULL,
    created_at REAL NOT NULL
);
CREATE INDEX message_notes_by_message ON message_notes (message_id, id);
