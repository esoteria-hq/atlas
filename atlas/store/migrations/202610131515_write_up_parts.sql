-- A meeting's write-up in parts (.scratch/brand-v5/spec.md, Meetings): read from the finished
-- write-up and its transcript by one model call, kept beside the write-up's Markdown. A reading
-- that failed is kept as failed, so it isn't asked again; its write-up shows as words.
CREATE TABLE write_up_parts (
    write_up_id TEXT PRIMARY KEY REFERENCES briefs (id) ON DELETE CASCADE,
    state TEXT NOT NULL CHECK (state IN ('ready', 'failed')),
    summary TEXT NOT NULL DEFAULT '',
    -- JSON lists of strings: what was decided, what could go wrong.
    decisions TEXT NOT NULL DEFAULT '[]',
    risks TEXT NOT NULL DEFAULT '[]',
    -- JSON list of {section, line}: what the transcript doesn't back, taken out.
    unbacked TEXT NOT NULL DEFAULT '[]',
    created_at REAL NOT NULL
);

-- What was promised in a meeting, the rep's, theirs or no one's for sure, each with the words it
-- was said in; the meeting's page shows its own. `commitment_id` is the promise in the Rolodex,
-- when Atlas knew whom it was made with.
CREATE TABLE meeting_promises (
    write_up_id TEXT NOT NULL REFERENCES briefs (id) ON DELETE CASCADE,
    position INTEGER NOT NULL,
    meeting_id TEXT NOT NULL REFERENCES meetings (id) ON DELETE CASCADE,
    whose TEXT NOT NULL CHECK (whose IN ('rep', 'theirs', 'unclear')),
    -- Who the other side of it is, as the write-up names them.
    who TEXT NOT NULL DEFAULT '',
    task TEXT NOT NULL,
    quote TEXT NOT NULL,
    -- As said: a YYYY-MM-DD day, or the words ("next week").
    due TEXT,
    doer TEXT CHECK (doer IN ('atlas', 'you')),
    needs TEXT,
    commitment_id TEXT REFERENCES commitments (id),
    PRIMARY KEY (write_up_id, position)
);

CREATE INDEX meeting_promises_by_meeting ON meeting_promises (meeting_id);
