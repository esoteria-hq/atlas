-- Company lists (atlas/store/company_lists.py): companies Atlas's own lookups found for the rep,
-- kept so the people at them are found next by the list's id, never passing through the model.
-- Times are Unix seconds (REAL); JSON columns hold UTF-8 JSON text.

CREATE TABLE company_lists (
    -- A short random string, cl_ then hex.
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    -- The rep's ask that made it, in their words as the model gave them.
    ask TEXT NOT NULL DEFAULT '',
    -- The search as the data partner was asked it.
    search TEXT NOT NULL DEFAULT '{}',
    -- The session and tool call that made it; a deleted session leaves the list.
    session_id TEXT REFERENCES sessions (id) ON DELETE SET NULL,
    tool_call_id TEXT NOT NULL DEFAULT '',
    created_at REAL NOT NULL
);

CREATE TABLE company_rows (
    list_id TEXT NOT NULL REFERENCES company_lists (id) ON DELETE CASCADE,
    -- Its place in the list, from 1.
    row INTEGER NOT NULL,
    name TEXT NOT NULL,
    -- Its LinkedIn page, which people searches take.
    linkedin TEXT NOT NULL DEFAULT '',
    -- Its web address, as a domain.
    website TEXT NOT NULL DEFAULT '',
    industry TEXT NOT NULL DEFAULT '',
    -- Its employee range, such as '51-200'.
    size TEXT NOT NULL DEFAULT '',
    -- Its headquarters.
    place TEXT NOT NULL DEFAULT '',
    -- How many open jobs matching it posts, when a hiring search found it.
    hiring INTEGER,
    PRIMARY KEY (list_id, row)
);
