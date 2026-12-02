-- Why Atlas withdrew a chat card itself, kept as structure beside the words it told the model
-- (atlas/store/card_outcomes.py): how long an expired card waited, and the cards the user's new
-- message cancelled. Only adds: the release before still writes and reads card_expiries as it
-- did, leaving `waited` empty.
ALTER TABLE card_expiries ADD COLUMN waited REAL;

-- The cards that expired before this, their wait known then only by their words
-- (`api.expired_cards`): 30 minutes for a card raised with nobody waiting, 10 for one on the
-- user's Mac (`api.chat_approvals`).
UPDATE card_expiries SET waited = (
    SELECT CASE
        WHEN problem LIKE 'Error: % did not run: its approval card expired before anyone answered it.'
            THEN 1800
        WHEN problem = 'The request to run this on the user''s computer went unanswered, so nothing ran.'
            OR problem LIKE 'The request to use % on the user''s Mac went unanswered, so nothing ran.'
            THEN 600
    END
    FROM approvals WHERE approvals.id = card_expiries.card_id
);

CREATE TABLE card_cancellations (
    card_id TEXT PRIMARY KEY REFERENCES approvals(id) ON DELETE CASCADE,
    cancelled_at REAL NOT NULL
);

-- The cards cancelled before this, known then only by those words (`api.chat_approvals`).
INSERT INTO card_cancellations (card_id, cancelled_at)
SELECT id, COALESCE(decided_at, created_at) FROM approvals
WHERE status = 'dismissed' AND decided_by IS NULL
    AND problem LIKE 'Error: % did not run: its approval card was interrupted by the user''s new message before anyone answered it.';
