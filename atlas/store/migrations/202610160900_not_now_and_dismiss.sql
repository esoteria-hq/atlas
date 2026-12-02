-- Card attention (`.scratch/card-system/spec.md` decision 11): Not now sets an approval card aside
-- until the next 8am in the rep's time zone, as it does an Atlas card (`execution_attention`);
-- Dismiss removes either for good, kept here so What Atlas did can bring it back; and an Atlas
-- card remembers when it last came in front of the rep, since an untouched result leaves Home
-- three days later.
CREATE TABLE approval_attention (
    card_id TEXT PRIMARY KEY REFERENCES approvals(id) ON DELETE CASCADE,
    until_at REAL NOT NULL
);
CREATE TABLE card_dismissals (
    card_id TEXT PRIMARY KEY,
    card TEXT NOT NULL CHECK (card IN ('atlas', 'approval')),
    heading TEXT NOT NULL,
    dismissed_at REAL NOT NULL,
    -- The Atlas card whose Dismiss took this approval card with it; null when it was dismissed
    -- on its own.
    with_card TEXT
);
ALTER TABLE execution_cards ADD COLUMN shown_at REAL;
UPDATE execution_cards SET shown_at = scheduled_at WHERE visible = 1;
