-- Which approval cards expired: a chat's card nobody answered in time, kept apart from the words
-- it tells the model so its Always allow next time reads why it was dismissed
-- (atlas/store/card_expiries.py).
CREATE TABLE card_expiries (
    card_id TEXT PRIMARY KEY REFERENCES approvals(id) ON DELETE CASCADE,
    expired_at REAL NOT NULL
);

-- The cards that expired before this, known then only by those words (`api.expired_cards`).
INSERT INTO card_expiries (card_id, expired_at)
SELECT id, COALESCE(decided_at, created_at) FROM approvals
WHERE status = 'dismissed' AND decided_by IS NULL AND (
    problem LIKE 'Error: % did not run: its approval card expired before anyone answered it.'
    OR problem = 'The request to run this on the user''s computer went unanswered, so nothing ran.'
    OR problem LIKE 'The request to use % on the user''s Mac went unanswered, so nothing ran.'
);
