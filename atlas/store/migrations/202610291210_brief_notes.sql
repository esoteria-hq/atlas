-- The user's notes on their built-in briefs, which every later run of that brief reads after its
-- skill, and which meetings get a pre- or post-meeting brief.
CREATE TABLE brief_notes (
    id TEXT PRIMARY KEY,
    brief TEXT NOT NULL CHECK (brief IN ('morning', 'pre', 'post')),
    text TEXT NOT NULL,
    at REAL NOT NULL,
    -- The chat the user asked in; null once the user corrected it on What Atlas knows.
    session_id TEXT,
    said TEXT NOT NULL CHECK (said IN ('chat', 'corrected'))
);
CREATE INDEX brief_notes_by_brief ON brief_notes (brief, at);
CREATE TABLE brief_meetings (
    brief TEXT PRIMARY KEY CHECK (brief IN ('pre', 'post')),
    meetings TEXT NOT NULL CHECK (meetings IN ('all', 'external')),
    at REAL NOT NULL
);
