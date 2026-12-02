-- Each live session's event numbering, kept so it outlives the engine process
-- (atlas/store/event_numbers.py). `epoch` names the numbering; numbers up to `reserved_through`
-- may have been given; `closed_at` is the last number given when the engine closed the session
-- cleanly, and NULL while an engine may still be giving numbers.
CREATE TABLE event_numbers (
    session_id TEXT PRIMARY KEY,
    epoch TEXT NOT NULL,
    reserved_through INTEGER NOT NULL,
    closed_at INTEGER
);
