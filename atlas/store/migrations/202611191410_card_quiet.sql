-- A card of Atlas's own work that Atlas chose to bring quietly, with its reason: it lands on Needs
-- you with no ring and counts nothing against the day's limit
-- (.scratch/proactivity-lessons/spec.md, How Atlas reads the lessons). A table of its own beside
-- card_urgency, so the release before, which reads every card_urgency row as urgent, never rings
-- a quiet card. A card is in at most one of the two (`notifications._arrives`).
CREATE TABLE card_quiet (
    task_id TEXT PRIMARY KEY REFERENCES tasks(id) ON DELETE CASCADE,
    reason TEXT NOT NULL,
    at REAL NOT NULL
);
