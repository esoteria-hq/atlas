-- Prospect lists: people Atlas found for the rep to reach, one row each with what was learned
-- about them (.scratch/campaign-connectors/spec.md, Prospect lists). Rows aren't Rolodex people.
-- Times are Unix seconds (REAL); JSON columns hold UTF-8 JSON text.

CREATE TABLE prospect_lists (
    -- A short random string, pl_ then hex.
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    -- The rep's ask that made it, in their words as the model gave them.
    ask TEXT NOT NULL DEFAULT '',
    -- Where its people came from ('apollo'), and the search as that app was asked it.
    source TEXT NOT NULL CHECK (source IN ('apollo')),
    search TEXT NOT NULL DEFAULT '{}',
    -- The session and tool call that made it; a deleted session leaves the list.
    session_id TEXT REFERENCES sessions (id) ON DELETE SET NULL,
    tool_call_id TEXT NOT NULL DEFAULT '',
    created_at REAL NOT NULL
);

CREATE TABLE prospect_rows (
    list_id TEXT NOT NULL REFERENCES prospect_lists (id) ON DELETE CASCADE,
    -- Its place in the list, from 1, as the rep and the model refer to it.
    row INTEGER NOT NULL,
    name TEXT NOT NULL,
    title TEXT NOT NULL DEFAULT '',
    company TEXT NOT NULL DEFAULT '',
    -- The company's web address, as a domain.
    website TEXT NOT NULL DEFAULT '',
    place TEXT NOT NULL DEFAULT '',
    linkedin TEXT NOT NULL DEFAULT '',
    apollo_id TEXT NOT NULL DEFAULT '',
    email TEXT NOT NULL DEFAULT '',
    -- The app's word on the email ('verified', 'unavailable', ...).
    email_status TEXT NOT NULL DEFAULT '',
    -- Looked up only when the rep asks.
    phone TEXT NOT NULL DEFAULT '',
    -- What research answered about the row, why, and where the answer came from.
    research_answer TEXT,
    research_why TEXT,
    research_source TEXT,
    -- Kept (1) or dropped (0) by the rep's word.
    kept INTEGER NOT NULL DEFAULT 1 CHECK (kept IN (0, 1)),
    -- The CRM record once the row was added to the rep's CRM.
    crm_link TEXT,
    PRIMARY KEY (list_id, row)
);
