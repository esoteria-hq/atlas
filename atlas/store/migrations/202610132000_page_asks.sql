-- The conversation each person's page and each document keeps for its ask box
-- (atlas/store/page_asks.py): one hidden session per page, never an ordinary chat. A meeting keeps
-- its own on meetings.chat_session_id.
CREATE TABLE page_asks (
    kind TEXT NOT NULL CHECK (kind IN ('person', 'document')),
    page_id TEXT NOT NULL,
    session_id TEXT NOT NULL UNIQUE REFERENCES sessions(id) ON DELETE CASCADE,
    PRIMARY KEY (kind, page_id)
);
