-- A reply card Atlas drafted in place of one still waiting keeps that one's payload, so the card
-- can say what changed in this revision.
CREATE TABLE card_redrafts (
    card_id TEXT PRIMARY KEY REFERENCES approvals(id) ON DELETE CASCADE,
    redrafted_from TEXT NOT NULL
);
