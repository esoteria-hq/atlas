-- Approval cards: actions Atlas proposed that wait for, or were decided by, the rep
-- (docs/adr/2026-10-09-proposing-never-blocks-a-run.md). Times are Unix seconds (REAL); JSON
-- columns hold UTF-8 JSON text.

CREATE TABLE approvals (
    id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL REFERENCES sessions (id) ON DELETE CASCADE,
    -- The tool call that proposed it, so the card sits in the reply beside that step.
    tool_call_id TEXT NOT NULL,
    -- The connection it acts in, and that account's address when it was proposed.
    connection_id TEXT NOT NULL,
    account TEXT NOT NULL,
    kind TEXT NOT NULL
        CHECK (kind IN ('email.send', 'calendar.change', 'google.request', 'microsoft.request')),
    -- Exactly what the card shows and what is done on Approve.
    payload TEXT NOT NULL,
    -- What Atlas proposed, kept when the rep edited it before approving; NULL otherwise.
    proposed_payload TEXT,
    -- One line in plain words, such as "Email to priya@acme.com: Contract".
    summary TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending', 'dismissed', 'sending', 'sent', 'failed', 'unknown')),
    -- Why it failed, or why Atlas can't tell whether it went, in the rep's words.
    problem TEXT,
    -- The provider's id for what was done, such as the sent message's.
    result_id TEXT,
    created_at REAL NOT NULL,
    decided_at REAL,
    -- When its outcome went to the model with the session's next rep message.
    reported_at REAL
);

CREATE INDEX approvals_by_session ON approvals (session_id, tool_call_id);
