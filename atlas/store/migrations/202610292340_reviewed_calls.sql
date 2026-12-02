-- Each call Auto Review checks as it runs (an action on the cloud computer that could commit
-- something, a Subagent launch, a routine or trigger saved, a skill saved) that ran once Auto
-- Review, one of the user's rules or their Allow on its card let it: its receipt on What Atlas did,
-- and one of Home's Results when it acted outside or saved a routine or skill with nobody deciding
-- it (.scratch/approvals-auto-review/issues/07; store.reviewed_calls).
CREATE TABLE reviewed_calls (
    id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL REFERENCES sessions (id) ON DELETE CASCADE,
    task_id TEXT NOT NULL,
    tool TEXT NOT NULL,
    -- What it was about in the call's own words: the routine's or skill's name, the Subagent's
    -- job; NULL for an action on the cloud computer.
    about TEXT,
    -- The page an action on the cloud computer left the browser on; NULL otherwise.
    url TEXT,
    -- Auto Review with no rule, one of the user's Allow automatically rules (its sentence in
    -- allowed_rule), the user's Allow on this call's own Auto Review card, or their Allow once on
    -- a call of its kind earlier in the turn.
    allowed_by TEXT NOT NULL CHECK (allowed_by IN ('auto_review', 'rule', 'yes', 'allowed_once')),
    allowed_rule TEXT,
    created_at REAL NOT NULL
);

CREATE INDEX reviewed_calls_by_task ON reviewed_calls (task_id, created_at);
