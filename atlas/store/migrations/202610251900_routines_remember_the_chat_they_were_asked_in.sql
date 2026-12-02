-- The chat the user asked for a routine in, where its runs' findings are told
-- (atlas/store/routine_findings.py); NULL for a routine made anywhere else.
ALTER TABLE routines ADD COLUMN chat_session_id TEXT;
-- Each run's finding, kept once its card comes in front of the user and told in that chat as
-- Atlas's own reply once no run is going there (told_at); `notify` when no notice of its card
-- already tells the user.
CREATE TABLE routine_findings (
    task_id TEXT PRIMARY KEY REFERENCES tasks(id) ON DELETE CASCADE,
    session_id TEXT NOT NULL,
    heading TEXT NOT NULL,
    words TEXT NOT NULL,
    notify INTEGER NOT NULL CHECK (notify IN (0, 1)),
    found_at REAL NOT NULL,
    told_at REAL
);
CREATE INDEX routine_findings_untold ON routine_findings(found_at) WHERE told_at IS NULL;
