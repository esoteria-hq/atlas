-- An Atlas card may carry Atlas's estimate of its worth with the reason, which never counts
-- toward the Month line.
CREATE TABLE card_estimates (
    task_id TEXT PRIMARY KEY REFERENCES tasks(id) ON DELETE CASCADE,
    amount_cents INTEGER NOT NULL CHECK (amount_cents > 0),
    currency TEXT NOT NULL,
    reason TEXT NOT NULL
);
