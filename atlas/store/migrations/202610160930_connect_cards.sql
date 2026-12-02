-- A Connect card in a chat (`.scratch/card-system/spec.md` decision 14): Atlas asks the rep to
-- connect the connector a request needs; it waits until they connect it or say Not now, either of
-- which is their reply and carries the chat on.
CREATE TABLE connect_cards (
    id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    tool_call_id TEXT NOT NULL,
    -- A provider id, such as hubspot.
    connector TEXT NOT NULL,
    -- Atlas's words for what it needs it for.
    why TEXT NOT NULL,
    state TEXT NOT NULL DEFAULT 'waiting' CHECK (state IN ('waiting', 'connected', 'not_now')),
    asked_at REAL NOT NULL,
    settled_at REAL,
    UNIQUE (session_id, tool_call_id)
);
