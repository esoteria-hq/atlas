-- Acting on a meeting's write-up (.scratch/brand-v5/issues/16-write-up-actions.md).
-- A rewrite is a write-up of its own that names the one it replaced; Undo marks the rewrite stale,
-- so the one it replaced is the meeting's newest again.
ALTER TABLE briefs ADD COLUMN replaces TEXT REFERENCES briefs (id) ON DELETE SET NULL;

-- The task Atlas runs for one of the rep's promises, once the rep asked it to (Tell Atlas).
ALTER TABLE meeting_promises ADD COLUMN task_id TEXT REFERENCES tasks (id) ON DELETE SET NULL;

-- The rep's thumbs up or down on a write-up, and what was off in their words; the next write-up
-- Atlas writes is told the newest of them.
CREATE TABLE write_up_verdicts (
    write_up_id TEXT PRIMARY KEY REFERENCES briefs (id) ON DELETE CASCADE,
    verdict TEXT NOT NULL CHECK (verdict IN ('up', 'down')),
    note TEXT,
    at REAL NOT NULL
);
CREATE INDEX write_up_verdicts_by_time ON write_up_verdicts (at);
