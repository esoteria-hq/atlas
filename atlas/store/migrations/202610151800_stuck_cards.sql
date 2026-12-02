-- Why an Atlas card's work can't go on, in plain words, and the fix the engine can carry out
-- (Connect with its connector, Take over, Try again, Apply a routine change): one row per card
-- while it is stuck. `stuck_task_id` is the work that got stuck (the card's own or one of its
-- helpers').
CREATE TABLE stuck_cards (
    task_id TEXT PRIMARY KEY REFERENCES tasks(id) ON DELETE CASCADE,
    stuck_task_id TEXT NOT NULL,
    reason TEXT NOT NULL,
    fix TEXT NOT NULL CHECK (fix IN ('connect', 'take_over', 'try_again', 'apply')),
    stuck_at REAL NOT NULL,
    -- The connector Connect opens (a provider id, such as hubspot); null for any other fix.
    connector TEXT,
    -- Whether the card's message is the words Atlas wrote for this stuck card (proactive_result
    -- with a stuck reason): once the rep's fix or Stop takes the card off, those words leave with
    -- it, so they never come back as a result (`.scratch/card-system/spec.md` decision 5). An
    -- engine-made stuck card leaves the card's message as it was.
    said INTEGER NOT NULL DEFAULT 0
);
