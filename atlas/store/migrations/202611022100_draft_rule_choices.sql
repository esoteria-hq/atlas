-- A draft card's Allow these recipients, chosen with the user's Send: the rule it carries, kept
-- until that send settles, then added to Allow automatically or dropped
-- (.scratch/card-parity/issues/07-draft-card.md).
CREATE TABLE draft_rule_choices (
    card_id TEXT PRIMARY KEY REFERENCES approvals(id) ON DELETE CASCADE,
    rule TEXT NOT NULL,
    outcome TEXT NOT NULL CHECK (outcome IN ('on_send', 'added', 'not_sent', 'not_saved')),
    chosen_at REAL NOT NULL
);
