-- A notice for a card Atlas brought unasked counts toward the user's daily limit
-- (.scratch/proactivity/spec.md); a card with a stated urgent reason may ring past it.
ALTER TABLE task_notifications ADD COLUMN unasked INTEGER NOT NULL DEFAULT 0;
CREATE TABLE card_urgency (
    task_id TEXT PRIMARY KEY REFERENCES tasks(id) ON DELETE CASCADE,
    reason TEXT NOT NULL,
    at REAL NOT NULL
);
